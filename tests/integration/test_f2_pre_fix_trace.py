"""End-to-end F-2 pre-Round-2B characterization trace.

The fixture is independently constructed for the bearish direction. It is
not produced by mechanically reflecting F-1's OHLC values.
"""

import csv
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from trading_system.domain import (
    MarketCandle,
    Regime,
    SwingClassification,
    SwingKind,
    Timeframe,
)
from trading_system.strategy.market_structure import H1MarketStructureEngine

FIXTURES = Path(__file__).parents[1] / "fixtures"
BASE = datetime(2020, 1, 6, 0, 0, tzinfo=timezone.utc)


def read_candles(path: Path) -> list[MarketCandle]:
    candles = []
    with path.open(newline="", encoding="utf-8") as stream:
        for row in csv.DictReader(stream):
            index = int(row["t"])
            opened = BASE + timedelta(hours=index)
            candles.append(
                MarketCandle(
                    symbol="EURUSD",
                    timeframe=Timeframe.H1,
                    timestamp_open=opened,
                    timestamp_close=opened + timedelta(hours=1),
                    open=Decimal(row["open"]),
                    high=Decimal(row["high"]),
                    low=Decimal(row["low"]),
                    close=Decimal(row["close"]),
                    source="F-2-independent-bearish-fixture",
                )
            )
    return candles


def test_f2_pre_fix_end_to_end_invalidation_trace(capsys):
    backbone = read_candles(FIXTURES / "f2_t0_t72_backbone.csv")
    tail = read_candles(FIXTURES / "f2_t73_t76_tail.csv")
    candles = backbone + tail

    assert [c.timestamp_open for c in candles] == sorted(c.timestamp_open for c in candles)
    assert len(backbone) == 73
    assert len(tail) == 4

    engine = H1MarketStructureEngine()
    h_old = backbone[51].timestamp_open
    h_new = backbone[71].timestamp_open
    boundary = tail[0].timestamp_close
    h_new_confirmation = tail[-1].timestamp_close

    # Before B, H8 is the established DOWNTREND's controlling HIGH.
    backbone_state = engine.evaluate(
        candles=backbone,
        evaluation_cutoff=backbone[-1].timestamp_close,
    )
    assert backbone_state.regime is Regime.DOWNTREND
    assert backbone_state.controlling_level is not None
    assert backbone_state.controlling_level.kind is SwingKind.HIGH
    assert backbone_state.controlling_level.timestamp == h_old
    assert backbone_state.controlling_level.price == Decimal("1.103000")

    # Run the actual baseline candidate-identification, confirmation, admission,
    # classification, controlling-level selection, and invalidation methods.
    eligible = engine._eligible_candles(candles, candles[-1].timestamp_close)
    candidate_events = []
    candidates = engine._candidates(eligible, candidate_events)
    confirmation_events = []
    confirmed = engine._confirm_candidates(eligible, candidates, confirmation_events)
    admission = engine._meaningful_swings(confirmed)
    meaningful = list(admission.ledger.admitted)
    labels = engine._relationship_labels(meaningful)
    established_downtrend, pre_fix_control = engine._trend_status(
        "DOWN", meaningful, labels
    )
    first_invalidation = engine._first_invalidation_timestamp(eligible, pre_fix_control)

    assert established_downtrend is True
    assert pre_fix_control is not None
    assert pre_fix_control.kind is SwingKind.HIGH
    assert pre_fix_control.timestamp == h_new
    assert pre_fix_control.price == Decimal("1.099000")

    by_origin = {item.swing.timestamp: item for item in confirmed}
    h8 = by_origin[h_old]
    l9 = by_origin[backbone[61].timestamp_open]
    h_new_confirmed = by_origin[h_new]

    assert h8.swing.kind is SwingKind.HIGH
    assert h8.swing.price == Decimal("1.103000")
    assert h8.confirmed_at == backbone[57].timestamp_close
    assert l9.swing.kind is SwingKind.LOW
    assert l9.swing.price == Decimal("1.091000")
    assert l9.confirmed_at == backbone[67].timestamp_close
    assert h_new_confirmed.swing.kind is SwingKind.HIGH
    assert h_new_confirmed.swing.price == Decimal("1.099000")
    assert h_new_confirmed.confirmed_at == h_new_confirmation

    records = {record.swing_timestamp: record for record in admission.ledger.classification}
    h8_record = records[h_old]
    l9_record = records[backbone[61].timestamp_open]
    h_new_record = records[h_new]

    assert h8_record.classification is SwingClassification.LH
    assert h8_record.supporting_opposite_swing is not None
    assert h8_record.supporting_opposite_swing.timestamp == backbone[41].timestamp_open

    assert l9_record.classification is SwingClassification.LL
    assert l9_record.reference_timestamp == backbone[41].timestamp_open
    assert l9_record.supporting_opposite_swing is not None
    assert l9_record.supporting_opposite_swing.timestamp == h_old

    assert h_new_record.classification is SwingClassification.LH
    assert h_new_record.reference_timestamp == h_old
    assert h_new_record.supporting_opposite_swing is not None
    assert h_new_record.supporting_opposite_swing.timestamp == l9.swing.timestamp

    boundary_candle = tail[0]
    assert boundary_candle.close == Decimal("1.100000")
    assert Decimal("1.099000") < boundary_candle.close < Decimal("1.103000")
    assert h_old < h_new < boundary < h_new_confirmation
    assert all(
        candle.close <= Decimal("1.103000")
        for candle in candles
        if h_old < candle.timestamp_close < boundary
    )
    assert first_invalidation == boundary

    # Post-fix replay checks B before admitting H_new, whose confirmation is
    # later than B. H8 therefore remains controlling at B; H_new is processed
    # only after the boundary close and becomes the later controlling LH.
    state = engine.evaluate(candles=candles, evaluation_cutoff=candles[-1].timestamp_close)
    assert state.regime is Regime.DOWNTREND
    assert state.controlling_level is not None
    assert state.controlling_level.kind is SwingKind.HIGH
    assert state.controlling_level.timestamp == h_new
    assert state.controlling_level.price == Decimal("1.099000")
    assert "DOWNTREND_INVALIDATED" not in state.structural_events

    print("\nF-2 PRE-FIX RUNTIME TRACE")
    print("confirmed:", [
        (item.swing.kind.value, item.swing.timestamp.isoformat(), str(item.swing.price),
         item.confirmed_at.isoformat())
        for item in confirmed
    ])
    print("H8:", h8_record.classification.value, "support=L6")
    print("L9:", l9_record.classification.value, "support=H8")
    print("H_new:", h_new_record.classification.value, "support=L9")
    print("pre-fix controlling LH:", pre_fix_control.timestamp.isoformat(), pre_fix_control.price)
    print("first invalidation:", first_invalidation.isoformat(), "B=t73")
    print("public engine outcome:", state.regime.value, "DOWNTREND_INVALIDATED")
    print("declared post-fix expectation: B does not invalidate; H8 remains controlling at B")

    captured = capsys.readouterr()
    assert "F-2 PRE-FIX RUNTIME TRACE" in captured.out
    print(captured.out)
