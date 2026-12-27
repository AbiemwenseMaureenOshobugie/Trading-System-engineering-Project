"""MS-0.32 Scope A: chronological H1 directional-regime availability scan.

Uses the existing H1 engine without changing it. Source timestamps are naive;
their export timezone is unverified. A zero-offset timezone is attached only
as a computational container required by MarketCandle, and report timestamps
are emitted as source-clock values (not asserted UTC).
"""
from __future__ import annotations

import hashlib
import json
from bisect import bisect_left, bisect_right
from datetime import datetime, timezone
from pathlib import Path

from trading_system.backtest.local import HistoricalCSVAdapter
from trading_system.domain import Regime, SwingKind, Timeframe
from trading_system.strategy.market_structure import H1MarketStructureEngine

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "replay" / "eurusd"
H1_PATH = DATA / "EURUSD60.csv"
M15_PATH = DATA / "EURUSD15.csv"
SOURCE_CLOCK = timezone.utc


def stamp(value):
    return value.replace(tzinfo=None).isoformat(sep=" ") if value else None


def metadata(path):
    raw = path.read_bytes()
    lines = raw.splitlines()
    return {
        "path": str(path.relative_to(ROOT)),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "bytes": len(raw),
        "rows": len(lines),
        "first_row": lines[0].decode("utf-8"),
        "last_row": lines[-1].decode("utf-8"),
    }


def snapshot(engine, candles, confirmed, closes, cutoff):
    n_candles = bisect_right(closes, cutoff)
    visible = candles[:n_candles]
    n_confirmed = bisect_right([x.confirmed_at for x in confirmed], cutoff)
    admission = engine._replay(
        eligible=visible, confirmed=confirmed[:n_confirmed]
    )
    events = []
    regime, controlling, upper, lower = engine._episode_state(
        admission.ledger.admitted, visible, events
    )
    if regime is Regime.UNCLEAR and any(
        ep.episode_start is not None for ep in admission.ledger.episodes[1:]
    ):
        regime = Regime.TRANSITION
    return {
        "cutoff": cutoff,
        "regime": regime,
        "controlling": controlling,
        "admission": admission,
        "upper": upper,
        "lower": lower,
        "range_breakout": False,
    }


def locate_range_breakouts(engine, candles, closes, base_snapshots):
    """Find the first follow-through close inside stable-admission intervals."""
    additions = []
    for left, right in zip(base_snapshots, base_snapshots[1:]):
        if left["regime"] is not Regime.RANGE:
            continue
        left_i = bisect_right(closes, left["cutoff"]) - 1
        right_i = bisect_left(closes, right["cutoff"]) - 1
        if right_i <= left_i:
            continue
        admitted = left["admission"].ledger.admitted

        def regime_at(index):
            return engine._episode_state(admitted, candles[: index + 1], [])[0]

        if regime_at(right_i) is not Regime.TRANSITION:
            continue
        lo, hi = left_i + 1, right_i
        while lo < hi:
            mid = (lo + hi) // 2
            if regime_at(mid) is Regime.TRANSITION:
                hi = mid
            else:
                lo = mid + 1
        cutoff = closes[lo]
        additions.append({
            "cutoff": cutoff,
            "regime": Regime.TRANSITION,
            "controlling": None,
            "admission": left["admission"],
            "upper": left["upper"],
            "lower": left["lower"],
            "structural_events": ["RANGE_BREAKOUT_CONFIRMED_WITHIN_STABLE_ADMISSION_INTERVAL"],\n            "range_breakout": True,
        })
    return additions


def evidence_for(admission):
    records = {r.swing_timestamp: r for r in admission.ledger.classification}
    output = []
    for item in admission.ledger.admitted:
        record = records.get(item.swing.timestamp)
        supporting = record.supporting_opposite_swing if record else None
        output.append({
            "swing_timestamp": stamp(item.swing.timestamp),
            "confirmed_at": stamp(item.confirmed_at),
            "kind": item.swing.kind.value,
            "price": str(item.swing.price),
            "classification": (
                record.classification.value
                if record and record.classification else None
            ),
            "reference_timestamp": stamp(record.reference_timestamp) if record else None,
            "supporting_opposite_swing_timestamp": (
                stamp(supporting.timestamp) if supporting else None
            ),
            "bootstrap": record.is_bootstrap if record else None,
        })
    return output


def main():
    end_limit = datetime(2026, 10, 10, 0, 0, tzinfo=SOURCE_CLOCK)
    h1 = HistoricalCSVAdapter.load(
        path=H1_PATH, symbol="EURUSD", timeframe=Timeframe.H1,
        start=None, end=end_limit, timestamp_timezone=SOURCE_CLOCK,
    )
    m15 = HistoricalCSVAdapter.load(
        path=M15_PATH, symbol="EURUSD", timeframe=Timeframe.M15,
        start=None, end=end_limit, timestamp_timezone=SOURCE_CLOCK,
    )
    h1_close = [c.timestamp_close for c in h1]
    shared_end = min(h1[-1].timestamp_close, m15[-1].timestamp_close)
    m15_start_close = m15[0].timestamp_close
    shared_start_i = bisect_left(h1_close, m15_start_close)
    shared_start = h1_close[shared_start_i]
    if shared_start > shared_end:
        raise RuntimeError("H1 and M15 files have no shared completed-candle coverage")
    h1_shared = tuple(c for c in h1 if c.timestamp_close <= shared_end)

    engine = H1MarketStructureEngine()
    candidates = engine._candidates(h1, [])
    confirmed = sorted(
        engine._confirm_candidates(h1, candidates, []),
        key=lambda x: (x.confirmed_at, x.swing.timestamp),
    )
    full_replay = engine._replay(eligible=h1, confirmed=confirmed)

    cutoffs = {
        h1_close[0], shared_start, shared_end,
        *(x.confirmed_at for x in confirmed),
        *(
            ep.episode_start for ep in full_replay.ledger.episodes
            if ep.episode_start is not None
        ),
    }
    base = [
        snapshot(engine, h1, confirmed, h1_close, cutoff)
        for cutoff in sorted(c for c in cutoffs if c <= shared_end)
    ]
    # Between confirmed-swing/invalidation events, only the existing
    # two-close range-breakout path can change RANGE to TRANSITION.
    breakouts = locate_range_breakouts(engine, h1, h1_close, base)
    all_snapshots = sorted(
        base + breakouts, key=lambda x: x["cutoff"]
    )
    # Deduplicate an event cutoff if it coincides with another recorded event.
    deduped = {}
    for item in all_snapshots:
        deduped[item["cutoff"]] = item
    all_snapshots = [deduped[k] for k in sorted(deduped)]

    transitions = []
    periods = []
    active = None
    previous = None
    regime_at_start = None
    regime_at_end = None

    for item in all_snapshots:
        cutoff, regime = item["cutoff"], item["regime"]
        name = regime.value
        if cutoff == shared_start:
            regime_at_start = name
        if cutoff == shared_end:
            regime_at_end = name

        if name != previous:
            is_episode_boundary = any(
                ep.episode_start == cutoff
                for ep in item["admission"].ledger.episodes
            )
            transitions.append({
                "timestamp": stamp(cutoff),
                "from": previous,
                "to": name,
                "reason": (
                    "episode_invalidation" if is_episode_boundary
                    else "range_breakout_follow_through" if item["range_breakout"]
                    else "confirmed_swing_structural_update"
                ),
            })

        if regime in (Regime.UPTREND, Regime.DOWNTREND):
            if active is None or active["regime"] != name:
                if active is not None:
                    active["invalidated_or_transitioned"] = stamp(cutoff)
                    active["termination_regime"] = name
                    periods.append(active)
                active = {
                    "established": stamp(cutoff),
                    "regime": name,
                    "controlling_swing": (
                        {
                            "timestamp": stamp(item["controlling"].timestamp),
                            "kind": item["controlling"].kind.value,
                            "price": str(item["controlling"].price),
                        } if item["controlling"] else None
                    ),
                    "meaningful_high_count": sum(
                        x.swing.kind is SwingKind.HIGH
                        for x in item["admission"].ledger.admitted
                    ),
                    "meaningful_low_count": sum(
                        x.swing.kind is SwingKind.LOW
                        for x in item["admission"].ledger.admitted
                    ),
                    "admitted_structural_evidence": evidence_for(item["admission"]),
                    "invalidated_or_transitioned": None,
                    "termination_regime": None,
                }
        elif active is not None:
            active["invalidated_or_transitioned"] = stamp(cutoff)
            active["termination_regime"] = name
            periods.append(active)
            active = None
        previous = name

    if active is not None:
        active["termination_regime"] = "OPEN_AT_SHARED_COVERAGE_END"
        periods.append(active)

    # Keep only established directional intervals that intersect the common
    # H1/M15 coverage. An interval may have been established during H1-only warm-up.
    shared_periods = []
    for period in periods:
        established = datetime.fromisoformat(period["established"]).replace(tzinfo=SOURCE_CLOCK)
        ended = (
            datetime.fromisoformat(period["invalidated_or_transitioned"]).replace(tzinfo=SOURCE_CLOCK)
            if period["invalidated_or_transitioned"] else None
        )
        if established <= shared_end and (ended is None or ended >= shared_start):
            shared_periods.append(period)

    report = {
        "scan": "MS-0.32 Scope A — H1 chronological cutoff availability",
        "method": (
            "existing H1 candidate/confirmation pass; existing _replay for "
            "admission and invalidation episodes; prefix replay at every confirmed "
            "swing and episode boundary; binary search through stable-admission "
            "intervals for the engine's two-close range-breakout transition"
        ),
        "source_timestamp_basis": (
            "naive dataset source clock; export timezone unverified; zero-offset "
            "tzinfo is only an engine compatibility container; timestamps are "
            "not asserted UTC"
        ),
        "warm_up": (
            "all 100,000 committed H1 rows are visible as structural history; "
            "directional periods are reported only when intersecting shared "
            "H1/M15 coverage; no pre-window trades are created"
        ),
        "shared_coverage": {
            "start": stamp(shared_start),
            "end": stamp(shared_end),
            "m15_first_completed_close": stamp(m15_start_close),
            "h1_rows_loaded": len(h1),
            "m15_rows_loaded": len(m15),
            "h1_rows_in_shared_period": len(h1_shared) - shared_start_i,
        },
        "data": [metadata(H1_PATH), metadata(M15_PATH)],
        "structural_counts": {
            "candidate_swings": len(candidates),
            "confirmed_swings": len(confirmed),
            "confirmed_before_shared_start": sum(x.confirmed_at < shared_start for x in confirmed),
            "confirmed_during_shared_period": sum(shared_start <= x.confirmed_at <= shared_end for x in confirmed),
            "episodes": len(full_replay.ledger.episodes),
            "meaningful_swings_in_final_episode": len(full_replay.ledger.admitted),
            "event_cutoffs_and_breakouts_evaluated": len(all_snapshots),
        },
        "regime_at_shared_start": regime_at_start,
        "regime_at_shared_end": regime_at_end,\n        "shared_start_structural_events": next((x["structural_events"] for x in all_snapshots if x["cutoff"] == shared_start), []),\n        "shared_end_structural_events": next((x["structural_events"] for x in all_snapshots if x["cutoff"] == shared_end), []),\n        "final_episode_admitted_meaningful_swing_evidence": evidence_for(full_replay),
        "directional_periods_intersecting_shared_coverage": shared_periods,
        "regime_transitions": transitions,
        "usable_directional_periods_exist": bool(shared_periods),
    }
    output = ROOT / "ms032_h1_cutoff_availability.json"
    output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print("MS032_H1_CUTOFF_AVAILABILITY=" + json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
