"""End-to-end F-1 pre-Round-2B characterization trace.

The market-structure engine blob is byte-identical at:
- requested baseline: 896c31578999585e78bbc6c5746690b84a50e647
- Revision 3.3 main: 5583adab2fa720b11b622734327c9f38d8601563

Engine blob SHA at both commits:
f623781f3f718f59a33eb9e634cb16884b339df2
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
                    source="F-1-fixed-fixture",
                )
            )
    return candles


def test_f1_pre_fix_end_to_end_invalidation_trace(capsys):
    backbone = read_candles(FIXTURES / "f1_t0_t41_backbone.csv")
    tail = read_candles(FIXTURES / "f1_t42_t52_tail.csv")
    candles = backbone + tail

    assert [c.timestamp_open for c in candles] == sorted(c.timestamp_open for c in candles)
    assert len(backbone) == 42
    assert len(tail) == 11

    engine = H1MarketStructureEngine()
    l_old = backbone[36].timestamp_open
    l_new = tail[5].timestamp_open
    boundary = tail[7].timestamp_close
    l_new_confirmation = tail[-1].timestamp_close

    # Baseline backbone: L5 is the established UPTREND's controlling HL.
    backbone_state = engine.evaluate(
        candles=backbone,
        evaluation_cutoff=backbone[-1].timestamp_close,
    )
    assert backbone_state.regime is Regime.UPTREND
    assert backbone_state.controlling_level is not None
    assert backbone_state.controlling_level.kind is SwingKind.LOW
    assert backbone_state.controlling_level.timestamp == l_old
    assert backbone_state.controlling_level.price == Decimal("1.09940")

    # Run the actual baseline candidate, confirmation, admission, classification,
    # and invalidation methods over the complete chronological H1 candle stream.
    eligible = engine._eligible_candles(candles, candles[-1].timestamp_close)
    candidate_events = []
    candidates = engine._candidates(eligible, candidate_events)
    confirmation_events = []
    confirmed = engine._confirm_candidates(eligible, candidates, confirmation_events)
    admission = engine._meaningful_swings(confirmed)
    meaningful = list(admission.ledger.admitted)
    labels = engine._relationship_labels(meaningful)
    established_uptrend, pre_fix_control = engine._trend_status("UP", meaningful, labels)
    first_invalidation = engine._first_invalidation_timestamp(eligible, pre_fix_control)

    assert established_uptrend is True
    assert pre_fix_control is not None
    assert pre_fix_control.kind is SwingKind.LOW
    assert pre_fix_control.timestamp == l_new, (
        f"pre-fix control mismatch; confirmed={[(x.swing.kind.value, x.swing.timestamp.isoformat(), str(x.swing.price), x.confirmed_at.isoformat()) for x in confirmed]}; "
        f"admitted={[(x.swing.kind.value, x.swing.timestamp.isoformat(), str(x.swing.price)) for x in meaningful]}; "
        f"records={[(x.swing_timestamp.isoformat(), x.swing_kind.value, x.classification.value if x.classification else None, x.supporting_opposite_swing.timestamp.isoformat() if x.supporting_opposite_swing else None) for x in admission.ledger.classification]}; "
        f"events={admission.events}"
    )
    assert pre_fix_control.price == Decimal("1.09960")

    by_origin = {item.swing.timestamp: item for item in confirmed}
    h6 = by_origin[tail[1].timestamp_open]
    l_new_confirmed = by_origin[l_new]
    assert h6.swing.kind is SwingKind.HIGH
    assert h6.swing.price == Decimal("1.10240")
    assert h6.confirmed_at == tail[5].timestamp_close
    assert l_new_confirmed.confirmed_at == l_new_confirmation
    assert h6.confirmed_at < l_new_confirmed.confirmed_at

    records = {record.swing_timestamp: record for record in admission.ledger.classification}
    h6_record = records[h6.swing.timestamp]
    l_new_record = records[l_new]
    assert h6_record.classification is SwingClassification.HH
    assert h6_record.supporting_opposite_swing is not None
    assert h6_record.supporting_opposite_swing.timestamp == backbone[36].timestamp_open
    assert l_new_record.classification is SwingClassification.HL
    assert l_new_record.reference_timestamp == backbone[36].timestamp_open
    assert l_new_record.supporting_opposite_swing is not None
    assert l_new_record.supporting_opposite_swing.timestamp == h6.swing.timestamp

    boundary_candle = tail[7]
    assert boundary_candle.close == Decimal("1.09950")
    assert Decimal("1.09940") < boundary_candle.close < Decimal("1.09960")
    assert l_old < l_new < boundary < l_new_confirmation
    assert first_invalidation == boundary
    assert all(
        candle.close >= Decimal("1.09940")
        for candle in candles
        if backbone[41].timestamp_close < candle.timestamp_close < boundary
    )

    # Post-fix replay checks invalidation at B using the pre-close episode
    # state. L_new is not confirmed until after B, so it cannot replace L5
    # before the boundary decision. It is admitted later in the same episode.
    state = engine.evaluate(candles=candles, evaluation_cutoff=candles[-1].timestamp_close)
    assert state.regime is Regime.UPTREND
    assert state.controlling_level is not None
    assert state.controlling_level.kind is SwingKind.LOW
    assert state.controlling_level.timestamp == l_new
    assert state.controlling_level.price == Decimal("1.09960")
    assert "UPTREND_INVALIDATED" not in state.structural_events

    print("\nF-1 PRE-FIX RUNTIME TRACE")
    print("confirmed:", [
        (item.swing.kind.value, item.swing.timestamp.isoformat(), str(item.swing.price),
         item.confirmed_at.isoformat())
        for item in confirmed
    ])
    print("H6:", h6_record.classification.value, "support=L5")
    print("L_new:", l_new_record.classification.value, "support=H6")
    print("pre-fix controlling HL:", pre_fix_control.timestamp.isoformat(), pre_fix_control.price)
    print("first invalidation:", first_invalidation.isoformat(), "B=t49")
    print("public engine outcome:", state.regime.value, "UPTREND_INVALIDATED")
    print("declared post-fix expectation: B does not invalidate; L5 remains controlling at B")

    captured = capsys.readouterr()
    assert "F-1 PRE-FIX RUNTIME TRACE" in captured.out
    print(captured.out)
