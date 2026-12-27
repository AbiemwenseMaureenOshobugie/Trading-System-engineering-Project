"""F-4 same-close confirmation/invalidation pre-Round-2B trace.

This is a pre-fix characterization of the Round 2A engine. The post-fix
assigned_at_close assertions remain declared expectations until Round 2B exists.
"""

import csv
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from trading_system.domain import (
    MarketCandle, Regime, SwingClassification, SwingKind, Timeframe,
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
            candles.append(MarketCandle(
                symbol="EURUSD", timeframe=Timeframe.H1,
                timestamp_open=opened, timestamp_close=opened + timedelta(hours=1),
                open=Decimal(row["open"]), high=Decimal(row["high"]),
                low=Decimal(row["low"]), close=Decimal(row["close"]),
                source="F-4-same-close-confirmation-invalidation",
            ))
    return candles


def test_f4_same_close_confirmation_is_not_used_for_invalidation(capsys):
    backbone = read_candles(FIXTURES / "f4_t0_t40_backbone.csv")
    tail = read_candles(FIXTURES / "f4_t41_t44_tail.csv")
    candles = backbone + tail
    assert len(backbone) == 41
    assert len(tail) == 4
    assert [c.timestamp_open for c in candles] == sorted(c.timestamp_open for c in candles)

    engine = H1MarketStructureEngine()
    pre_boundary = backbone + tail[:3]
    pre_state = engine.evaluate(
        candles=pre_boundary, evaluation_cutoff=pre_boundary[-1].timestamp_close,
    )
    assert pre_state.regime is Regime.UPTREND
    assert pre_state.controlling_level is not None
    assert pre_state.controlling_level.kind is SwingKind.LOW
    assert pre_state.controlling_level.timestamp == backbone[36].timestamp_open
    assert pre_state.controlling_level.price == Decimal("1.09940")

    eligible = engine._eligible_candles(candles, candles[-1].timestamp_close)
    candidate_events = []
    candidates = engine._candidates(eligible, candidate_events)
    confirmation_events = []
    confirmed = engine._confirm_candidates(eligible, candidates, confirmation_events)

    boundary_candle = tail[-1]
    boundary = boundary_candle.timestamp_close
    same_close = [
        item for item in confirmed if item.confirmed_at == boundary
    ]
    assert len(same_close) == 1
    h_new = same_close[0]
    assert h_new.swing.kind is SwingKind.HIGH
    assert h_new.swing.timestamp == tail[0].timestamp_open
    assert h_new.swing.price == Decimal("1.10300")

    admission = engine._meaningful_swings(confirmed)
    meaningful = list(admission.ledger.admitted)
    h_new_admitted = next(
        item for item in meaningful if item.swing.timestamp == h_new.swing.timestamp
    )
    records = {r.swing_timestamp: r for r in admission.ledger.classification}
    h_new_record = records[h_new.swing.timestamp]
    assert h_new_record.classification is SwingClassification.HH
    assert h_new_record.supporting_opposite_swing is not None
    assert h_new_record.supporting_opposite_swing.timestamp == backbone[36].timestamp_open

    labels = engine._relationship_labels(meaningful)
    up, control_with = engine._trend_status("UP", meaningful, labels)
    without_same_close = [
        item for item in meaningful if item.swing.timestamp != h_new.swing.timestamp
    ]
    labels_without = engine._relationship_labels(without_same_close)
    up_without, control_without = engine._trend_status("UP", without_same_close, labels_without)
    assert up and up_without
    assert control_with is not None and control_without is not None
    assert control_with.kind is control_without.kind is SwingKind.LOW
    assert control_with.timestamp == control_without.timestamp == backbone[36].timestamp_open
    assert control_with.price == control_without.price == Decimal("1.09940")

    first_invalidation = engine._first_invalidation_timestamp(eligible, control_with)
    first_invalidation_without = engine._first_invalidation_timestamp(eligible, control_without)
    assert boundary_candle.close == Decimal("1.09880")
    assert boundary_candle.close < Decimal("1.09940")
    assert first_invalidation == first_invalidation_without == boundary

    replay = engine._replay(eligible=eligible, confirmed=confirmed)
    assert len(replay.ledger.episodes) == 2
    closing_episode, replacement_episode = replay.ledger.episodes
    assert h_new in closing_episode.assigned_at_close
    assert h_new not in closing_episode.admitted
    assert h_new not in closing_episode.unresolved
    assert h_new not in closing_episode.excluded
    assert h_new not in replacement_episode.admitted
    assert h_new not in replacement_episode.unresolved
    assert h_new not in replacement_episode.excluded

    state = engine.evaluate(candles=candles, evaluation_cutoff=boundary)
    assert state.regime is Regime.TRANSITION
    assert "UPTREND_INVALIDATED" in state.structural_events

    print("\nF-4 PRE-FIX RUNTIME TRACE")
    print("same-close swing:", h_new.swing.kind.value, h_new.swing.timestamp.isoformat(),
          h_new.swing.price, "confirmed_at", h_new.confirmed_at.isoformat())
    print("pre-fix admitted:", h_new_admitted.swing.timestamp.isoformat())
    print("classification:", h_new_record.classification.value, "support=L5")
    print("control with same-close swing:", control_with.kind.value, control_with.price)
    print("control without same-close swing:", control_without.kind.value, control_without.price)
    print("B:", boundary.isoformat(), "close", boundary_candle.close)
    print("first invalidation with/without same-close swing:", first_invalidation, first_invalidation_without)
    print("public outcome:", state.regime.value, "UPTREND_INVALIDATED")
    print("declared post-fix expectation: same-close swing in closing episode assigned_at_close only; not admitted to either episode; same L5 invalidation at B")

    captured = capsys.readouterr()
    assert "F-4 PRE-FIX RUNTIME TRACE" in captured.out
    print(captured.out)
