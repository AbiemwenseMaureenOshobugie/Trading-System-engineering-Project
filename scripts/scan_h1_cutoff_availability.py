"""Chronological H1 directional-regime availability scan for MS-0.32 Scope A.

This is an investigation utility, not a strategy engine or methodology change.
It calls the existing H1 engine's candidate, confirmation, admission-replay,
and episode-classification methods. It evaluates only structural event cutoffs
plus the shared-coverage boundary; directional state cannot change between
those events except at the engine's recorded episode invalidation close.

The source CSV timestamps are naive and their export timezone is not verified.
A named zero-offset tzinfo is attached solely because MarketCandle requires
aware datetimes. All report timestamps are stripped back to source-clock form.
No UTC interpretation is asserted.
"""
from __future__ import annotations

import hashlib
import json
from bisect import bisect_right
from datetime import datetime, timedelta, timezone
from pathlib import Path

from trading_system.backtest.local import HistoricalCSVAdapter
from trading_system.domain import Regime, SwingKind, Timeframe
from trading_system.strategy.market_structure import H1MarketStructureEngine

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "replay" / "eurusd"
H1_PATH = DATA / "EURUSD60.csv"
M15_PATH = DATA / "EURUSD15.csv"
# Computational timezone container only; source timezone remains unverified.
SOURCE_CLOCK = timezone(timedelta(0), "SOURCE_CLOCK_UNVERIFIED")
SHARED_COVERAGE_START = datetime(2022, 10, 6, 0, 0, tzinfo=SOURCE_CLOCK)


def source_time(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.replace(tzinfo=None).isoformat(sep=" ")


def file_metadata(path: Path) -> dict[str, object]:
    raw = path.read_bytes()
    first = raw.splitlines()[0].decode("utf-8")
    last = raw.splitlines()[-1].decode("utf-8")
    return {
        "path": str(path.relative_to(ROOT)),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "bytes": len(raw),
        "rows": len(raw.splitlines()),
        "first_row": first,
        "last_row": last,
    }


def evaluate_event_cutoff(engine, candles, confirmed, closes, cutoff):
    candle_end = bisect_right(closes, cutoff)
    visible_candles = candles[:candle_end]
    confirmed_end = bisect_right(
        [item.confirmed_at for item in confirmed], cutoff
    )
    visible_confirmed = confirmed[:confirmed_end]
    admission = engine._replay(
        eligible=visible_candles,
        confirmed=visible_confirmed,
    )
    regime, controlling, upper, lower = engine._episode_state(
        admission.ledger.admitted, visible_candles, []
    )
    if regime is Regime.UNCLEAR and any(
        episode.episode_start is not None
        for episode in admission.ledger.episodes[1:]
    ):
        regime = Regime.TRANSITION
    return regime, controlling, admission, upper, lower


def main() -> None:
    h1_all = HistoricalCSVAdapter.load(
        path=H1_PATH,
        symbol="EURUSD",
        timeframe=Timeframe.H1,
        start=None,
        end=datetime(2026, 10, 10, 0, 0, tzinfo=SOURCE_CLOCK),
        timestamp_timezone=SOURCE_CLOCK,
    )
    m15_all = HistoricalCSVAdapter.load(
        path=M15_PATH,
        symbol="EURUSD",
        timeframe=Timeframe.M15,
        start=None,
        end=datetime(2026, 10, 10, 0, 0, tzinfo=SOURCE_CLOCK),
        timestamp_timezone=SOURCE_CLOCK,
    )
    shared_start = max(
        SHARED_COVERAGE_START,
        h1_all[0].timestamp_close,
        m15_all[0].timestamp_close,
    )
    shared_end = min(h1_all[-1].timestamp_close, m15_all[-1].timestamp_close)
    h1 = tuple(c for c in h1_all if c.timestamp_close <= shared_end)
    closes = [c.timestamp_close for c in h1]

    engine = H1MarketStructureEngine()
    candidate_events: list[str] = []
    candidates = engine._candidates(h1, candidate_events)
    confirmed_events: list[str] = []
    confirmed = engine._confirm_candidates(h1, candidates, confirmed_events)
    confirmed = sorted(
        confirmed, key=lambda item: (item.confirmed_at, item.swing.timestamp)
    )

    # One complete replay supplies the engine's exact episode boundaries.
    full_admission = engine._replay(eligible=h1, confirmed=confirmed)
    event_cutoffs = {
        shared_start,
        *(
            item.confirmed_at for item in confirmed
            if shared_start <= item.confirmed_at <= shared_end
        ),
        *(
            episode.episode_start
            for episode in full_admission.ledger.episodes
            if episode.episode_start is not None
            and shared_start <= episode.episode_start <= shared_end
        ),
    }
    ordered_cutoffs = sorted(event_cutoffs)

    snapshots = []
    for cutoff in ordered_cutoffs:
        regime, controlling, admission, upper, lower = evaluate_event_cutoff(
            engine, h1, confirmed, closes, cutoff
        )
        snapshots.append({
            "cutoff": cutoff,
            "regime": regime,
            "controlling": controlling,
            "admission": admission,
            "upper": upper,
            "lower": lower,
        })

    periods: list[dict[str, object]] = []
    transitions: list[dict[str, object]] = []
    active: dict[str, object] | None = None
    previous_regime = None

    for snapshot in snapshots:
        cutoff = snapshot["cutoff"]
        regime = snapshot["regime"]
        admission = snapshot["admission"]
        regime_name = regime.value

        if regime_name != previous_regime:
            transitions.append({
                "timestamp": source_time(cutoff),
                "from": previous_regime,
                "to": regime_name,
                "reason": (
                    "episode_invalidation"
                    if any(
                        episode.episode_start == cutoff
                        for episode in admission.ledger.episodes
                    )
                    else "structural_event_cutoff"
                ),
            })

        if regime in (Regime.UPTREND, Regime.DOWNTREND):
            if active is None or active["regime"] != regime_name:
                if active is not None:
                    active["invalidated_or_transitioned"] = source_time(cutoff)
                    active["termination_regime"] = regime_name
                    periods.append(active)
                records = {
                    record.swing_timestamp: record
                    for record in admission.ledger.classification
                }
                evidence = []
                for item in admission.ledger.admitted:
                    record = records.get(item.swing.timestamp)
                    evidence.append({
                        "swing_timestamp": source_time(item.swing.timestamp),
                        "confirmed_at": source_time(item.confirmed_at),
                        "kind": item.swing.kind.value,
                        "price": str(item.swing.price),
                        "classification": (
                            record.classification.value
                            if record and record.classification else None
                        ),
                        "reference_timestamp": (
                            source_time(record.reference_timestamp)
                            if record else None
                        ),
                        "supporting_opposite_swing": (
                            record.supporting_opposite_swing.timestamp.isoformat(sep=" ")
                            if record and record.supporting_opposite_swing else None
                        ),
                        "bootstrap": record.is_bootstrap if record else None,
                    })
                active = {
                    "established": source_time(cutoff),
                    "regime": regime_name,
                    "controlling_swing": (
                        {
                            "timestamp": source_time(snapshot["controlling"].timestamp),
                            "kind": snapshot["controlling"].kind.value,
                            "price": str(snapshot["controlling"].price),
                        } if snapshot["controlling"] else None
                    ),
                    "meaningful_high_count": sum(
                        x.swing.kind is SwingKind.HIGH
                        for x in admission.ledger.admitted
                    ),
                    "meaningful_low_count": sum(
                        x.swing.kind is SwingKind.LOW
                        for x in admission.ledger.admitted
                    ),
                    "admitted_structural_evidence": evidence,
                    "invalidated_or_transitioned": None,
                    "termination_regime": None,
                }
        elif active is not None:
            active["invalidated_or_transitioned"] = source_time(cutoff)
            active["termination_regime"] = regime_name
            periods.append(active)
            active = None
        previous_regime = regime_name

    if active is not None:
        active["invalidated_or_transitioned"] = None
        active["termination_regime"] = "OPEN_AT_SHARED_COVERAGE_END"
        periods.append(active)

    report = {
        "scan": "MS-0.32 Scope A — H1 chronological cutoff availability",
        "method": (
            "single full-history candidate/confirmation pass; existing _replay "
            "for exact episode boundaries; prefix _replay at each confirmed-swing "
            "and episode-boundary cutoff; existing _episode_state for regime"
        ),
        "source_timestamp_basis": (
            "naive dataset source clock; timezone/export offset unverified; "
            "zero-offset tzinfo attached only as an engine compatibility container; "
            "reported timestamps are source-clock values, not asserted UTC"
        ),
        "warm_up": (
            "all committed H1 history from the first H1 row is retained as "
            "structural warm-up; no pre-shared-period evaluation or trades"
        ),
        "shared_coverage": {
            "start": source_time(shared_start),
            "end": source_time(shared_end),
            "h1_rows_loaded": len(h1_all),
            "m15_rows_loaded": len(m15_all),
            "h1_rows_through_shared_end": len(h1),
            "h1_rows_in_shared_period": sum(
                c.timestamp_close >= shared_start for c in h1
            ),
        },
        "data": [file_metadata(H1_PATH), file_metadata(M15_PATH)],
        "structural_counts": {
            "candidate_swings": len(candidates),
            "confirmed_swings": len(confirmed),
            "meaningful_swings_in_final_episode": len(full_admission.ledger.admitted),
            "episodes": len(full_admission.ledger.episodes),
            "event_cutoffs_evaluated": len(ordered_cutoffs),
        },
        "directional_periods": periods,
        "regime_transitions": transitions,
        "usable_directional_periods_exist": bool(periods),
    }
    output = ROOT / "ms032_h1_cutoff_availability.json"
    output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print("MS032_H1_CUTOFF_AVAILABILITY=" + json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
