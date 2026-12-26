"""F-7 pre-Round-2B trace: replacement-episode bootstrap contamination.

This first characterization slice isolates the primary approved observable:
the first post-boundary HIGH is classified against Episode A's H6 by the
whole-history admission pass. It does not claim that the full Episode B
LH/LL sequence or post-fix replay is implemented.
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
                    source="F-7-replacement-episode",
                )
            )
    return result


def test_f7_first_replacement_high_uses_episode_a_reference_pre_fix(capsys):
    backbone = read_candles(FIXTURES / "f1_t0_t41_backbone.csv")
    tail = read_candles(FIXTURES / "f7_t42_t60_tail.csv")
    candles = backbone + tail
    assert [c.timestamp_open for c in candles] == sorted(c.timestamp_open for c in candles)

    engine = H1MarketStructureEngine()
    boundary_candle = next(c for c in tail if c.timestamp_open == BASE + timedelta(hours=49))
    boundary = boundary_candle.timestamp_close
    l5 = backbone[36]

    baseline = engine.evaluate(
        candles=backbone,
        evaluation_cutoff=backbone[-1].timestamp_close,
    )
    assert baseline.regime is Regime.UPTREND
    assert baseline.controlling_level is not None
    assert baseline.controlling_level.kind is SwingKind.LOW
    assert baseline.controlling_level.timestamp == l5.timestamp_open
    assert baseline.controlling_level.price == Decimal("1.09940")

    eligible = engine._eligible_candles(candles, candles[-1].timestamp_close)
    candidate_events = []
    candidates = engine._candidates(eligible, candidate_events)
    confirmation_events = []
    confirmed = engine._confirm_candidates(eligible, candidates, confirmation_events)

    # The t47 low is deliberately not a local LOW candidate. H6 at t43 is
    # confirmed at t47; no origin-before-boundary LOW is carried into B.
    origins = {item.swing.timestamp: item for item in confirmed}
    h6_origin = BASE + timedelta(hours=43)
    h6 = origins[h6_origin]
    assert h6.swing.kind is SwingKind.HIGH
    assert h6.swing.price == Decimal("1.10240")
    assert h6.confirmed_at == BASE + timedelta(hours=48)
    assert BASE + timedelta(hours=47) not in origins
    # t48 is also deliberately not a HIGH candidate: otherwise it remains
    # active across the boundary and blocks the fresh t53 HIGH candidate.
    assert BASE + timedelta(hours=48) not in origins

    admission = engine._meaningful_swings(confirmed)
    meaningful = list(admission.ledger.admitted)
    labels = engine._relationship_labels(meaningful)
    up, control = engine._trend_status("UP", meaningful, labels)
    assert up is True
    assert control is not None
    assert control.kind is SwingKind.LOW
    assert control.timestamp == l5.timestamp_open
    assert control.price == Decimal("1.09940")

    first_invalidation = engine._first_invalidation_timestamp(eligible, control)
    assert boundary_candle.close == Decimal("1.09920")
    assert boundary_candle.close < control.price
    assert first_invalidation == boundary

    records = {r.swing_timestamp: r for r in admission.ledger.classification}
    replacement_highs = [
        item for item in confirmed
        if item.swing.kind is SwingKind.HIGH
        and item.swing.timestamp > boundary
        and item.confirmed_at > boundary
    ]
    assert replacement_highs, (
        "No confirmed Episode B HIGH; confirmed="
        f"{[(x.swing.kind.value, x.swing.timestamp.isoformat(), str(x.swing.price), x.confirmed_at.isoformat()) for x in confirmed]}"
    )
    first_b_high = min(replacement_highs, key=lambda x: x.confirmed_at)
    high_record = records[first_b_high.swing.timestamp]
    h6_candle = next(c for c in candles if c.timestamp_open == h6.swing.timestamp)
    h6_zone_floor = max(h6_candle.open, h6_candle.close)
    assert first_b_high.swing.timestamp == BASE + timedelta(hours=53)
    assert first_b_high.swing.price == Decimal("1.10180")
    # The Episode B HIGH zone must sit wholly below H6's zone; otherwise
    # the engine correctly labels the overlap EQ_HIGH rather than LH.
    assert first_b_high.swing.price < h6_zone_floor
    assert high_record.classification is SwingClassification.LH
    assert high_record.reference_timestamp == h6.swing.timestamp

    support = high_record.supporting_opposite_swing
    down, down_control = engine._trend_status("DOWN", meaningful, labels)

    print("\nF-7 PRE-FIX RUNTIME TRACE")
    print("Episode A controlling HL:", control.timestamp.isoformat(), control.price)
    print("boundary B:", boundary.isoformat(), "close", boundary_candle.close)
    print("Episode A first invalidation:", first_invalidation.isoformat())
    print("H6:", h6.swing.timestamp.isoformat(), h6.swing.price,
          "zone_floor", h6_zone_floor, "confirmed_at", h6.confirmed_at.isoformat())
    print("Episode B first HIGH:", first_b_high.swing.timestamp.isoformat(),
          first_b_high.swing.price, "confirmed_at", first_b_high.confirmed_at.isoformat())
    print("pre-fix first HIGH classification:", high_record.classification.value,
          "reference=Episode A H6", high_record.reference_timestamp.isoformat())
    print("pre-fix supporting opposite swing:",
          None if support is None else
          (support.kind.value, support.timestamp.isoformat(), str(support.price)))
    print("pre-fix _trend_status(DOWN):", down,
          "controlling=", None if down_control is None else
          (down_control.timestamp.isoformat(), str(down_control.price)))
    print("declared post-fix: first Episode B HIGH is a Phase 1 bootstrap with no same-kind reference; full B-only LH/LL replay remains outstanding")

    captured = capsys.readouterr()
    assert "F-7 PRE-FIX RUNTIME TRACE" in captured.out
    print(captured.out)
