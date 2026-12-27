"""F-11 pre-Round-2B regression guard: excluded swings are not reinstated.

Method: end-to-end H1 candles. The post-boundary Episode B portion contains
an excluded LOW, a separate unresolved HIGH, and later confirmed evidence.
The current pre-fix engine has no reconsideration pass; this test asserts the
excluded-not-admitted invariant and reports the frozen post-fix expectation
separately rather than claiming that post-fix behaviour already exists.
"""

import csv
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from trading_system.domain import (
    MarketCandle,
    SwingClassification,
    SwingKind,
    Timeframe,
)
from trading_system.strategy.market_structure import H1MarketStructureEngine

FIXTURES = Path(__file__).parents[1] / "fixtures"
BASE = datetime(2020, 1, 6, 0, 0, tzinfo=timezone.utc)


def read_candles(path: Path) -> list[MarketCandle]:
    result = []
    with path.open(newline="", encoding="utf-8") as stream:
        for row in csv.DictReader(stream):
            opened = BASE + timedelta(hours=int(row["t"]))
            result.append(
                MarketCandle(
                    symbol="EURUSD",
                    timeframe=Timeframe.H1,
                    timestamp_open=opened,
                    timestamp_close=opened + timedelta(hours=1),
                    open=Decimal(row["open"]),
                    high=Decimal(row["high"]),
                    low=Decimal(row["low"]),
                    close=Decimal(row["close"]),
                    source="F-11-excluded-not-reinstated",
                )
            )
    return result


def test_f11_excluded_swing_is_not_reinstated(capsys):
    candles = read_candles(FIXTURES / "f11_t0_t84.csv")
    assert len(candles) == 101
    assert [c.timestamp_open for c in candles] == sorted(
        c.timestamp_open for c in candles
    )

    engine = H1MarketStructureEngine()
    boundary = candles[49].timestamp_close
    eligible = engine._eligible_candles(candles, candles[-1].timestamp_close)
    candidate_events = []
    candidates = engine._candidates(eligible, candidate_events)
    confirmation_events = []
    confirmed = engine._confirm_candidates(
        eligible, candidates, confirmation_events
    )
    admission = engine._meaningful_swings(confirmed)

    excluded_by_ts = {
        item.swing.timestamp: item for item in admission.ledger.excluded
    }
    unresolved_by_ts = {
        item.swing.timestamp: item for item in admission.ledger.unresolved
    }
    admitted_by_ts = {
        item.swing.timestamp: item for item in admission.ledger.admitted
    }
    records = {
        record.swing_timestamp: record
        for record in admission.ledger.classification
    }

    excluded_origin = BASE + timedelta(hours=71)
    unresolved_origin = BASE + timedelta(hours=74)
    later_evidence_origin = BASE + timedelta(hours=80)
    new_admitted_origin = BASE + timedelta(hours=96)
    supporting_low_origin = BASE + timedelta(hours=90)

    confirmed_by_origin = {item.swing.timestamp: item for item in confirmed}
    excluded = excluded_by_ts[excluded_origin]
    unresolved = unresolved_by_ts[unresolved_origin]
    later_evidence = confirmed_by_origin[later_evidence_origin]

    # Temporary F-11 diagnostic: expose the actual confirmation/admission
    # ledgers before the t96 admission assertion can stop the test.
    def _swing_rows(items):
        return [
            (
                item.swing.kind.value,
                item.swing.timestamp.isoformat(),
                str(item.swing.price),
                item.confirmed_at.isoformat(),
            )
            for item in items
        ]

    with capsys.disabled():
        print("\\nF-11 DIAGNOSTIC — BEFORE t96 ADMISSION ASSERTION")
        print(
            "CANDIDATES t85-t100:",
            [
                (x.kind.value, x.candle.timestamp_open.isoformat(), str(x.extreme))
                for x in candidates
                if x.candle.timestamp_open >= BASE + timedelta(hours=85)
            ],
        )
        print("CONFIRMATION EVENTS:", confirmation_events)
        print("CONFIRMED:", _swing_rows(confirmed))
        print("ADMITTED:", _swing_rows(admission.ledger.admitted))
        print("UNRESOLVED:", _swing_rows(admission.ledger.unresolved))
        print("EXCLUDED:", _swing_rows(admission.ledger.excluded))
        print("ADMISSION EVENTS:", admission.events)
        t100 = next(c for c in candles if c.timestamp_open == BASE + timedelta(hours=100))
        print(
            "T100 CANDLE:",
            {
                "open": str(t100.open),
                "high": str(t100.high),
                "low": str(t100.low),
                "close": str(t100.close),
            },
        )

    assert new_admitted_origin in admitted_by_ts, {
        "confirmed": [
            (x.swing.kind.value, x.swing.timestamp.isoformat(), str(x.swing.price), x.confirmed_at.isoformat())
            for x in confirmed
        ],
        "admitted": [(x.swing.kind.value, x.swing.timestamp.isoformat(), str(x.swing.price)) for x in admission.ledger.admitted],
        "unresolved": [(x.swing.kind.value, x.swing.timestamp.isoformat(), str(x.swing.price)) for x in admission.ledger.unresolved],
        "excluded": [(x.swing.kind.value, x.swing.timestamp.isoformat(), str(x.swing.price)) for x in admission.ledger.excluded],
        "candidate_events": candidate_events,
        "confirmation_events": confirmation_events,
        "admission_events": admission.events,
    }
    new_admitted = admitted_by_ts[new_admitted_origin]
    new_record = records[new_admitted_origin]
    supporting_low = admitted_by_ts[supporting_low_origin]
    supporting_low_record = records[supporting_low_origin]
    supporting_low_confirmed = confirmed_by_origin[supporting_low_origin]

    # t90 must become the active LOW after the t86 HIGH candidate is removed.
    # The t92 HIGH then supplies the opposing extreme; t94 closes above it.
    assert supporting_low_confirmed.confirmed_at == BASE + timedelta(hours=95)
    assert supporting_low_confirmed.swing.price == Decimal("1.09950")
    assert any(
        event == f"SWING_CONFIRMED:{supporting_low_origin.isoformat()}"
        for event in confirmation_events
    )

    t100 = next(c for c in candles if c.timestamp_open == BASE + timedelta(hours=100))
    assert t100.low == Decimal("1.09950")
    assert t100.close == Decimal("1.09980")
    assert t100.close < Decimal("1.10000")  # below the t98 opposing LOW

    assert excluded.swing.kind is SwingKind.LOW
    assert records[excluded_origin].classification is SwingClassification.LL
    assert records[excluded_origin].supporting_opposite_swing is not None
    assert records[excluded_origin].supporting_opposite_swing.kind is SwingKind.HIGH

    assert unresolved.swing.kind is SwingKind.HIGH
    assert unresolved_origin not in admitted_by_ts
    assert unresolved_origin not in excluded_by_ts

    assert later_evidence.swing.kind is SwingKind.LOW
    assert later_evidence.confirmed_at > excluded.confirmed_at
    assert later_evidence.confirmed_at > unresolved.confirmed_at
    assert later_evidence_origin not in admitted_by_ts
    assert later_evidence_origin in excluded_by_ts

    assert excluded_origin not in admitted_by_ts
    assert new_admitted.swing.kind is SwingKind.HIGH
    assert new_record.classification is SwingClassification.HH
    assert new_record.reference_timestamp is not None
    assert new_record.supporting_opposite_swing is not None
    assert new_record.supporting_opposite_swing.kind is SwingKind.LOW
    assert new_record.supporting_opposite_swing.timestamp == supporting_low_origin
    assert supporting_low.swing.kind is SwingKind.LOW
    assert supporting_low_record.classification is SwingClassification.HL
    assert supporting_low_record.supporting_opposite_swing is not None
    assert supporting_low_record.supporting_opposite_swing.kind is SwingKind.HIGH
    assert new_admitted.confirmed_at > later_evidence.confirmed_at
    assert unresolved_origin in unresolved_by_ts
    assert later_evidence_origin not in admitted_by_ts
    assert sum(
        item.swing.timestamp == excluded_origin
        for item in admission.ledger.admitted
    ) == 0

    # Post-fix: the newly admitted LOW triggers one explicit pass over the
    # unresolved HIGH. Excluded LOWs are not members of that pass and remain
    # excluded; no excluded swing is reinstated.
    passes = admission.ledger.reconsideration_passes
    assert any(
        item.trigger_timestamp == supporting_low_confirmed.confirmed_at
        and unresolved_origin in item.reprocessed_timestamps
        for item in passes
    )
    assert excluded_origin in excluded_by_ts
    assert later_evidence_origin in excluded_by_ts
    assert excluded_origin not in admitted_by_ts
    assert later_evidence_origin not in admitted_by_ts
    assert all(
        excluded_origin not in item.reprocessed_timestamps
        and later_evidence_origin not in item.reprocessed_timestamps
        for item in passes
    )
    assert any(
        event.startswith("ADMISSION_RECONSIDERATION_PASS:")
        for event in admission.events
    )

    boundary_candle = candles[49]
    assert boundary_candle.timestamp_close == boundary
    assert boundary_candle.close == Decimal("1.09920")

    print("\nF-11 EXCLUDED-NOT-REINSTATED — PRE-FIX REGRESSION TRACE")
    print("Episode A invalidation boundary:", boundary.isoformat())
    print(
        "excluded LOW:",
        excluded.swing.timestamp.isoformat(),
        excluded.swing.price,
        "confirmed_at=",
        excluded.confirmed_at.isoformat(),
        "classification=",
        records[excluded_origin].classification.value,
        "outcome=EXCLUDED",
    )
    print(
        "separate unresolved HIGH:",
        unresolved.swing.timestamp.isoformat(),
        unresolved.swing.price,
        "confirmed_at=",
        unresolved.confirmed_at.isoformat(),
        "outcome=UNRESOLVED",
    )
    print(
        "later confirmed LOW evidence:",
        later_evidence.swing.timestamp.isoformat(),
        later_evidence.swing.price,
        "confirmed_at=",
        later_evidence.confirmed_at.isoformat(),
        "pre-fix outcome=EXCLUDED",
    )
    print(
        "later admitted HIGH:",
        new_admitted.swing.timestamp.isoformat(),
        new_admitted.swing.price,
        "confirmed_at=",
        new_admitted.confirmed_at.isoformat(),
        "classification=",
        new_record.classification.value,
        "reference=",
        new_record.reference_timestamp.isoformat(),
        "support=",
        new_record.supporting_opposite_swing.timestamp.isoformat(),
        "outcome=ADMITTED",
    )
    print(
        "supporting admitted LOW:",
        supporting_low.swing.timestamp.isoformat(),
        supporting_low.swing.price,
        "classification=",
        supporting_low_record.classification.value,
        "support=",
        supporting_low_record.supporting_opposite_swing.timestamp.isoformat(),
        "outcome=ADMITTED",
    )
    print(
        "pre-fix ledger:",
        "admitted=", len(admission.ledger.admitted),
        "unresolved=", len(admission.ledger.unresolved),
        "excluded=", len(admission.ledger.excluded),
        "episode_start=", admission.ledger.episode_start,
    )
    print(
        "declared post-fix: t_new admission triggers the reconsideration pass under §5.3; "
        "the unresolved HIGH is processed; the excluded LOW remains excluded "
        "and is not added to admitted; the ledger records the pass and does "
        "not record reinstatement of the excluded LOW. These are post-fix "
        "expectations, not assertions against the pre-Round-2B engine."
    )

    captured = capsys.readouterr()
    assert "F-11 EXCLUDED-NOT-REINSTATED — PRE-FIX REGRESSION TRACE" in captured.out
    assert "outcome=EXCLUDED" in captured.out
    assert "outcome=UNRESOLVED" in captured.out
    assert "outcome=ADMITTED" in captured.out
    assert "t_new admission triggers the reconsideration pass under §5.3" in captured.out
    assert "declared post-fix:" in captured.out
    print(captured.out)
