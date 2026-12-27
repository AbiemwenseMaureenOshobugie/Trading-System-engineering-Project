"""MS-0.32 Scope A chronological H1 cutoff-availability scan.

Uses the existing H1 engine without modifying it. Export timezone is UTC,
explicitly user-confirmed in the committed real-data replay validation.
"""
from __future__ import annotations
import hashlib, json
from bisect import bisect_left, bisect_right
from datetime import datetime, timezone
from pathlib import Path
from trading_system.backtest.local import HistoricalCSVAdapter
from trading_system.domain import Regime, SwingKind, Timeframe
from trading_system.strategy.market_structure import H1MarketStructureEngine

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "replay" / "eurusd"
H1_PATH, M15_PATH = DATA / "EURUSD60.csv", DATA / "EURUSD15.csv"
UTC = timezone.utc

def stamp(value):
    return value.isoformat(sep=" ") if value else None

def metadata(path):
    raw = path.read_bytes()
    lines = raw.splitlines()
    return {"path": str(path.relative_to(ROOT)), "sha256": hashlib.sha256(raw).hexdigest(),
            "bytes": len(raw), "rows": len(lines), "first_row": lines[0].decode(),
            "last_row": lines[-1].decode()}

def snapshot(engine, candles, confirmed, closes, cutoff):
    visible = candles[:bisect_right(closes, cutoff)]
    n = bisect_right([x.confirmed_at for x in confirmed], cutoff)
    admission = engine._replay(eligible=visible, confirmed=confirmed[:n])
    events = []
    regime, control, upper, lower = engine._episode_state(admission.ledger.admitted, visible, events)
    if regime is Regime.UNCLEAR and any(ep.episode_start is not None for ep in admission.ledger.episodes[1:]):
        regime = Regime.TRANSITION
    return {"cutoff": cutoff, "regime": regime, "controlling": control,
            "admission": admission, "upper": upper, "lower": lower,
            "structural_events": events,
            "range_breakout": any(e.startswith("RANGE_BREAKOUT_") for e in events)}

def locate_range_breakouts(engine, candles, closes, base):
    additions = []
    for left, right in zip(base, base[1:]):
        if left["regime"] is not Regime.RANGE:
            continue
        li, ri = bisect_right(closes, left["cutoff"]) - 1, bisect_left(closes, right["cutoff"]) - 1
        if ri <= li:
            continue
        admitted = left["admission"].ledger.admitted
        def state(i):
            return engine._episode_state(admitted, candles[:i + 1], [])[0]
        if state(ri) is not Regime.TRANSITION:
            continue
        lo, hi = li + 1, ri
        while lo < hi:
            mid = (lo + hi) // 2
            if state(mid) is Regime.TRANSITION: hi = mid
            else: lo = mid + 1
        additions.append({"cutoff": closes[lo], "regime": Regime.TRANSITION,
                          "controlling": None, "admission": left["admission"],
                          "upper": left["upper"], "lower": left["lower"],
                          "structural_events": ["RANGE_BREAKOUT_CONFIRMED_WITHIN_STABLE_ADMISSION_INTERVAL"],
                          "range_breakout": True})
    return additions

def evidence_for(admission):
    records = {r.swing_timestamp: r for r in admission.ledger.classification}
    result = []
    for item in admission.ledger.admitted:
        record = records.get(item.swing.timestamp)
        supporting = record.supporting_opposite_swing if record else None
        result.append({"swing_timestamp": stamp(item.swing.timestamp),
                       "confirmed_at": stamp(item.confirmed_at), "kind": item.swing.kind.value,
                       "price": str(item.swing.price),
                       "classification": record.classification.value if record and record.classification else None,
                       "reference_timestamp": stamp(record.reference_timestamp) if record else None,
                       "supporting_opposite_swing_timestamp": stamp(supporting.timestamp) if supporting else None,
                       "bootstrap": record.is_bootstrap if record else None})
    return result

def main():
    end_limit = datetime(2026, 10, 10, tzinfo=UTC)
    h1 = HistoricalCSVAdapter.load(path=H1_PATH, symbol="EURUSD", timeframe=Timeframe.H1,
                                   start=None, end=end_limit, timestamp_timezone=UTC)
    m15 = HistoricalCSVAdapter.load(path=M15_PATH, symbol="EURUSD", timeframe=Timeframe.M15,
                                    start=None, end=end_limit, timestamp_timezone=UTC)
    closes = [c.timestamp_close for c in h1]
    shared_end = min(h1[-1].timestamp_close, m15[-1].timestamp_close)
    m15_first_close = m15[0].timestamp_close
    shared_i = bisect_left(closes, m15_first_close)
    shared_start = closes[shared_i]
    if shared_start > shared_end:
        raise RuntimeError("No shared completed H1/M15 coverage")
    engine = H1MarketStructureEngine()
    candidates = engine._candidates(h1, [])
    confirmed = sorted(engine._confirm_candidates(h1, candidates, []),
                       key=lambda x: (x.confirmed_at, x.swing.timestamp))
    full = engine._replay(eligible=h1, confirmed=confirmed)
    cutoffs = {closes[0], shared_start, shared_end, *(x.confirmed_at for x in confirmed),
               *(ep.episode_start for ep in full.ledger.episodes if ep.episode_start is not None)}
    base = [snapshot(engine, h1, confirmed, closes, c) for c in sorted(x for x in cutoffs if x <= shared_end)]
    extra = locate_range_breakouts(engine, h1, closes, base)
    by_cutoff = {x["cutoff"]: x for x in base + extra}
    snapshots = [by_cutoff[k] for k in sorted(by_cutoff)]
    transitions, periods = [], []
    active, previous = None, None
    regime_start = regime_end = None
    for item in snapshots:
        cutoff, regime = item["cutoff"], item["regime"]
        name = regime.value
        if cutoff == shared_start: regime_start = name
        if cutoff == shared_end: regime_end = name
        if name != previous:
            episode_boundary = any(ep.episode_start == cutoff for ep in item["admission"].ledger.episodes)
            transitions.append({"timestamp": stamp(cutoff), "from": previous, "to": name,
                                "reason": "episode_invalidation" if episode_boundary else
                                          "range_breakout_follow_through" if item["range_breakout"] else
                                          "confirmed_swing_structural_update",
                                "structural_events": item["structural_events"]})
        if regime in (Regime.UPTREND, Regime.DOWNTREND):
            if active is None or active["regime"] != name:
                if active is not None:
                    active["invalidated_or_transitioned"] = stamp(cutoff)
                    active["termination_regime"] = name
                    periods.append(active)
                active = {"established": stamp(cutoff), "regime": name,
                          "controlling_swing": ({"timestamp": stamp(item["controlling"].timestamp),
                                                "kind": item["controlling"].kind.value,
                                                "price": str(item["controlling"].price)}
                                               if item["controlling"] else None),
                          "meaningful_high_count": sum(x.swing.kind is SwingKind.HIGH for x in item["admission"].ledger.admitted),
                          "meaningful_low_count": sum(x.swing.kind is SwingKind.LOW for x in item["admission"].ledger.admitted),
                          "admitted_structural_evidence": evidence_for(item["admission"]),
                          "invalidated_or_transitioned": None, "termination_regime": None}
        elif active is not None:
            active["invalidated_or_transitioned"] = stamp(cutoff)
            active["termination_regime"] = name
            periods.append(active)
            active = None
        previous = name
    if active is not None:
        active["termination_regime"] = "OPEN_AT_SHARED_COVERAGE_END"
        periods.append(active)
    shared_periods = []
    for p in periods:
        start = datetime.fromisoformat(p["established"])
        end = datetime.fromisoformat(p["invalidated_or_transitioned"]) if p["invalidated_or_transitioned"] else None
        if start <= shared_end and (end is None or end >= shared_start):
            shared_periods.append(p)
    start_state = next(x for x in snapshots if x["cutoff"] == shared_start)
    end_state = next(x for x in snapshots if x["cutoff"] == shared_end)
    report = {
      "scan": "MS-0.32 Scope A — H1 chronological cutoff availability",
      "method": "Existing H1 candidate/confirmation pass; existing _replay for admission and episode invalidation; prefix replay at confirmed-swing and episode-boundary cutoffs; binary search within stable-admission intervals for the two-close range-breakout transition.",
      "source_timestamp_basis": "UTC — export timezone explicitly user-confirmed in the committed real-data replay validation.",
      "warm_up": "All committed H1 history from 2010-09-28 is structural warm-up; only directional periods intersecting shared H1/M15 coverage are reported; no pre-window trades.",
      "shared_coverage": {"start": stamp(shared_start), "end": stamp(shared_end),
                          "m15_first_completed_close": stamp(m15_first_close),
                          "h1_rows_loaded": len(h1), "m15_rows_loaded": len(m15),
                          "h1_rows_in_shared_period": sum(c.timestamp_close >= shared_start and c.timestamp_close <= shared_end for c in h1)},
      "data": [metadata(H1_PATH), metadata(M15_PATH)],
      "structural_counts": {"candidate_swings": len(candidates), "confirmed_swings": len(confirmed),
                            "confirmed_before_shared_start": sum(x.confirmed_at < shared_start for x in confirmed),
                            "confirmed_during_shared_period": sum(shared_start <= x.confirmed_at <= shared_end for x in confirmed),
                            "episodes": len(full.ledger.episodes),
                            "meaningful_swings_in_final_episode": len(full.ledger.admitted),
                            "event_cutoffs_and_breakouts_evaluated": len(snapshots)},
      "regime_at_shared_start": regime_start, "regime_at_shared_end": regime_end,
      "shared_start_structural_events": start_state["structural_events"],
      "shared_end_structural_events": end_state["structural_events"],
      "final_episode_admitted_meaningful_swing_evidence": evidence_for(full),
      "directional_periods_intersecting_shared_coverage": shared_periods,
      "regime_transitions": transitions, "usable_directional_periods_exist": bool(shared_periods)}
    output = ROOT / "ms032_h1_cutoff_availability.json"
    output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print("MS032_H1_CUTOFF_AVAILABILITY=" + json.dumps(report, sort_keys=True))

if __name__ == "__main__":
    main()
