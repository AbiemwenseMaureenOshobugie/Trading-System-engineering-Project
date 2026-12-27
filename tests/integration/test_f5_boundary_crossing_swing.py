"""F-5 pre-Round-2B characterization: origin before boundary, confirmation after."""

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
                    source="F-5-boundary-crossing-swing",
                )
            )
    return candles


def test_f5_pre_fix_origin_order_includes_post_boundary_confirmation(capsys):
    # Reuse the persisted, verbatim t0-t41 backbone; F-5 has its own new tail.
    backbone = read_candles(FIXTURES / "f1_t0_t41_backbone.csv")
    tail = read_candles(FIXTURES / "f5_t42_t50_tail.csv")
    candles = backbone + tail

    assert len(backbone) == 42
    assert len(tail) == 9
    assert [c.timestamp_open for c in candles] == sorted(
        c.timestamp_open for c in candles
    )

    engine = H1MarketStructureEngine()
    l_old = backbone[36]
    boundary_candle = tail[7]  # t49
    crossing_origin = tail[3]  # t45
    confirmation_candle = tail[8]  # t50
    boundary = boundary_candle.timestamp_close

    # The original backbone is an established UPTREND controlled by L5.
    backbone_state = engine.evaluate(
        candles=backbone,
        evaluation_cutoff=backbone[-1].timestamp_close,
    )
    assert backbone_state.regime is Regime.UPTREND
    assert backbone_state.controlling_level is not None
    assert backbone_state.controlling_level.kind is SwingKind.LOW
    assert backbone_state.controlling_level.timestamp == l_old.timestamp_open
    assert backbone_state.controlling_level.price == Decimal("1.09940")

    eligible = engine._eligible_candles(candles, candles[-1].timestamp_close)
    candidate_events = []
    candidates = engine._candidates(eligible, candidate_events)
    confirmation_events = []
    confirmed = engine._confirm_candidates(
        eligible, candidates, confirmation_events
    )

    by_origin = {item.swing.timestamp: item for item in confirmed}
    crossing = by_origin[crossing_origin.timestamp_open]
    assert crossing.swing.kind is SwingKind.HIGH
    assert crossing.swing.price == Decimal("1.10300")
    assert crossing.confirmed_at == confirmation_candle.timestamp_close

    # F-5's defining timestamp relationship: origin < boundary < confirmation.
    assert crossing.swing.timestamp < boundary < crossing.confirmed_at

    # The candidate is a valid HIGH, not a dual candidate. The LOW at t47
    # supplies the opposing extreme that is broken by t50's completed close.
    assert crossing_origin.high > tail[2].high
    assert crossing_origin.high > tail[4].high
    assert not (
        crossing_origin.low < tail[2].low
        and crossing_origin.low < tail[4].low
    )
    assert tail[5].low < tail[4].low
    assert tail[5].low < tail[6].low
    assert confirmation_candle.close < tail[5].low
    assert boundary_candle.close > tail[5].low

    # The pre-fix whole-history admission path orders by swing origin. It
    # therefore admits the crossing HIGH into its single-episode collection,
    # even though that HIGH is not confirmed until after B.
    admission = engine._meaningful_swings(confirmed)
    admitted = list(admission.ledger.admitted)
    crossing_admitted = next(
        item for item in admitted
        if item.swing.timestamp == crossing.swing.timestamp
    )
    records = {
        record.swing_timestamp: record
        for record in admission.ledger.classification
    }
    crossing_record = records[crossing.swing.timestamp]
    assert crossing_record.classification is SwingClassification.HH
    assert crossing_record.supporting_opposite_swing is not None
    assert crossing_record.supporting_opposite_swing.timestamp == l_old.timestamp_open

    labels = engine._relationship_labels(admitted)
    established_uptrend, pre_fix_control = engine._trend_status(
        "UP", admitted, labels
    )
    assert established_uptrend is True
    assert pre_fix_control is not None
    assert pre_fix_control.kind is SwingKind.LOW
    assert pre_fix_control.timestamp == l_old.timestamp_open
    assert pre_fix_control.price == Decimal("1.09940")

    # No completed close after L5's confirmation and before B invalidates L5.
    assert all(
        candle.close >= Decimal("1.09940")
        for candle in candles
        if l_old.timestamp_close < candle.timestamp_close < boundary
    )
    assert boundary_candle.close == Decimal("1.09920")
    assert boundary_candle.close < Decimal("1.09940")
    first_invalidation = engine._first_invalidation_timestamp(
        eligible, pre_fix_control
    )
    assert first_invalidation == boundary

    # Post-fix: the crossing swing is confirmed strictly after B. It belongs
    # to Episode B as that episode's first HIGH bootstrap, not Episode A.
    replay = engine._replay(eligible=eligible, confirmed=confirmed)
    assert len(replay.ledger.episodes) == 2
    episode_a, episode_b = replay.ledger.episodes
    assert crossing not in episode_a.admitted
    assert crossing not in episode_a.unresolved
    assert crossing not in episode_a.excluded
    assert crossing not in episode_a.assigned_at_close
    assert crossing in episode_b.admitted
    crossing_post_record = next(
        record for record in replay.ledger.classification
        if record.swing_timestamp == crossing.swing.timestamp
    )
    assert crossing_post_record.is_bootstrap is True
    assert crossing_post_record.classification is None

    state = engine.evaluate(
        candles=candles,
        evaluation_cutoff=candles[-1].timestamp_close,
    )
    assert state.regime is Regime.TRANSITION
    assert "UPTREND_INVALIDATED" in state.structural_events
    assert crossing.swing in state.confirmed_swings
    assert crossing.swing in state.meaningful_highs

    print("\nF-5 PRE-FIX RUNTIME TRACE")
    print(
        "crossing swing:",
        crossing.swing.kind.value,
        crossing.swing.timestamp.isoformat(),
        crossing.swing.price,
        "confirmed_at",
        crossing.confirmed_at.isoformat(),
    )
    print(
        "pre-fix whole-history admission:",
        crossing_admitted.swing.timestamp.isoformat(),
        crossing_record.classification.value,
        "support=L5",
    )
    print(
        "pre-fix controlling level:",
        pre_fix_control.kind.value,
        pre_fix_control.timestamp.isoformat(),
        pre_fix_control.price,
    )
    print(
        "B:",
        boundary.isoformat(),
        "close",
        boundary_candle.close,
    )
    print(
        "first invalidation:",
        first_invalidation.isoformat(),
        "public outcome",
        state.regime.value,
        "UPTREND_INVALIDATED",
    )
    print(
        "declared post-fix expectation: crossing swing absent from Episode A "
        "admitted/unresolved/assigned_at_close; Episode B receives it as its "
        "first confirmed HIGH bootstrap observation (admitted, classification unresolved)",
    )

    captured = capsys.readouterr()
    assert "F-5 PRE-FIX RUNTIME TRACE" in captured.out
    print(captured.out)
