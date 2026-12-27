"""F-7 complete Episode B pre-Round-2B characterization.

This is an end-to-end H1 candle fixture. It records the whole-history
contamination across Episode B's first HIGH and first LOW, then verifies
that the later B-only LH/LL sequence is sufficient for a bearish regime
under the pre-Round-2B implementation. The post-fix declaration is recorded
as the required contract but is not asserted until Round 2B exists.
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
                    source="F-7-complete-episode-b",
                )
            )
    return result


def test_f7_complete_episode_b_pre_fix_contamination_and_downtrend(capsys):
    backbone = read_candles(FIXTURES / "f1_t0_t41_backbone.csv")
    tail = read_candles(FIXTURES / "f7_t42_t84_tail.csv")
    candles = backbone + tail
    assert [c.timestamp_open for c in candles] == sorted(c.timestamp_open for c in candles)

    engine = H1MarketStructureEngine()
    boundary_candle = next(
        c for c in tail
        if c.timestamp_open == BASE + timedelta(hours=49)
    )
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

    # Episode A's H6 is confirmed before the invalidation boundary. The
    # replacement Episode B's first HIGH is confirmed strictly afterwards.
    origins = {item.swing.timestamp: item for item in confirmed}
    h6_origin = BASE + timedelta(hours=43)
    h6 = origins[h6_origin]
    assert h6.swing.kind is SwingKind.HIGH
    assert h6.swing.price == Decimal("1.10240")
    assert h6.confirmed_at == BASE + timedelta(hours=48)
    assert BASE + timedelta(hours=47) not in origins
    assert BASE + timedelta(hours=48) not in origins

    admission = engine._meaningful_swings(confirmed)
    meaningful = list(admission.ledger.admitted)
    labels = engine._relationship_labels(meaningful)
    up, up_control = engine._trend_status("UP", meaningful, labels)
    down, down_control = engine._trend_status("DOWN", meaningful, labels)

    assert up is True
    assert up_control is not None
    assert up_control.kind is SwingKind.LOW
    assert up_control.timestamp == l5.timestamp_open
    assert up_control.price == Decimal("1.09940")

    first_invalidation = engine._first_invalidation_timestamp(eligible, up_control)
    assert boundary_candle.close == Decimal("1.09920")
    assert boundary_candle.close < up_control.price
    assert first_invalidation == boundary

    records = {r.swing_timestamp: r for r in admission.ledger.classification}
    admitted_by_ts = {x.swing.timestamp: x for x in admission.ledger.admitted}

    b_highs = sorted(
        (x for x in confirmed
         if x.swing.kind is SwingKind.HIGH
         and x.swing.timestamp > boundary
         and x.confirmed_at > boundary),
        key=lambda x: x.swing.timestamp,
    )
    b_lows = sorted(
        (x for x in confirmed
         if x.swing.kind is SwingKind.LOW
         and x.swing.timestamp > boundary
         and x.confirmed_at > boundary),
        key=lambda x: x.swing.timestamp,
    )

    assert [(x.swing.timestamp, x.swing.price) for x in b_highs] == [
        (BASE + timedelta(hours=53), Decimal("1.10180")),
        (BASE + timedelta(hours=66), Decimal("1.10070")),
        (BASE + timedelta(hours=74), Decimal("1.10010")),
    ]
    assert [(x.swing.timestamp, x.swing.price) for x in b_lows] == [
        (BASE + timedelta(hours=60), Decimal("1.09750")),
        (BASE + timedelta(hours=71), Decimal("1.09650")),
        (BASE + timedelta(hours=80), Decimal("1.09500")),
    ]

    first_b_high, second_b_high, third_b_high = b_highs
    first_b_low, second_b_low, third_b_low = b_lows

    # Whole-history contamination: the first B HIGH is compared with A's H6,
    # and the first B LOW is compared with A's L5.
    first_high_record = records[first_b_high.swing.timestamp]
    assert first_high_record.classification is SwingClassification.LH
    assert first_high_record.reference_timestamp == h6.swing.timestamp
    assert first_high_record.is_bootstrap is False

    first_low_record = records[first_b_low.swing.timestamp]
    assert first_low_record.classification is SwingClassification.LL
    assert first_low_record.reference_timestamp == l5.timestamp_open
    assert first_low_record.is_bootstrap is False

    # Whole-history contamination persists through the later B swings:
    # unresolved first/later B HIGHs keep Episode A's H6 as their reference;
    # excluded first/later B LOWs keep Episode A's L5 as their reference.
    unresolved_by_ts = {x.swing.timestamp: x for x in admission.ledger.unresolved}
    excluded_by_ts = {x.swing.timestamp: x for x in admission.ledger.excluded}

    assert first_b_high.swing.timestamp in unresolved_by_ts
    assert first_high_record.supporting_opposite_swing is None
    assert first_b_low.swing.timestamp in excluded_by_ts
    assert first_low_record.supporting_opposite_swing == h6.swing

    for swing in (first_b_high, second_b_high, third_b_high):
        record = records[swing.swing.timestamp]
        assert record.classification is SwingClassification.LH
        assert record.reference_timestamp == h6.swing.timestamp
        assert record.supporting_opposite_swing is None
        assert swing.swing.timestamp in unresolved_by_ts
        assert swing.swing.timestamp not in admitted_by_ts

    for swing in (first_b_low, second_b_low, third_b_low):
        record = records[swing.swing.timestamp]
        assert record.classification is SwingClassification.LL
        assert record.reference_timestamp == l5.timestamp_open
        assert record.supporting_opposite_swing == h6.swing
        assert swing.swing.timestamp in excluded_by_ts
        assert swing.swing.timestamp not in admitted_by_ts

    # With the replacement swings unresolved/excluded, the pre-fix whole-
    # history pass cannot establish a DOWNTREND from Episode B.
    assert down is False
    assert down_control is None

    # Post-fix replay closes Episode A at B and independently bootstraps
    # Episode B. Its two later LH and two later LL relationships establish the
    # replacement DOWNTREND without using Episode A references or support.
    replay = engine._replay(eligible=eligible, confirmed=confirmed)
    assert len(replay.ledger.episodes) == 2
    episode_a, episode_b = replay.ledger.episodes
    assert episode_a.episode_start is None
    assert episode_b.episode_start == boundary
    episode_b_admitted = {
        item.swing.timestamp: item for item in episode_b.admitted
    }
    assert {
        first_b_high.swing.timestamp,
        first_b_low.swing.timestamp,
        second_b_high.swing.timestamp,
        third_b_high.swing.timestamp,
        second_b_low.swing.timestamp,
        third_b_low.swing.timestamp,
    }.issubset(episode_b_admitted)
    assert episode_b.unresolved == ()
    assert episode_b.excluded == ()

    post_records = {
        record.swing_timestamp: record for record in replay.ledger.classification
    }
    assert post_records[first_b_high.swing.timestamp].is_bootstrap is True
    assert post_records[first_b_high.swing.timestamp].classification is None
    assert post_records[first_b_low.swing.timestamp].is_bootstrap is True
    assert post_records[first_b_low.swing.timestamp].classification is None
    assert post_records[second_b_high.swing.timestamp].classification is SwingClassification.LH
    assert post_records[second_b_low.swing.timestamp].classification is SwingClassification.LL
    assert post_records[third_b_high.swing.timestamp].classification is SwingClassification.LH
    assert post_records[third_b_low.swing.timestamp].classification is SwingClassification.LL

    state = engine.evaluate(
        candles=candles,
        evaluation_cutoff=candles[-1].timestamp_close,
    )
    assert state.regime is Regime.DOWNTREND
    assert state.controlling_level is not None
    assert state.controlling_level.kind is SwingKind.HIGH
    assert state.controlling_level.timestamp == third_b_high.swing.timestamp
    assert state.controlling_level.price == Decimal("1.10010")
    assert {item.timestamp for item in state.meaningful_highs} == {
        first_b_high.swing.timestamp,
        second_b_high.swing.timestamp,
        third_b_high.swing.timestamp,
    }
    assert {item.timestamp for item in state.meaningful_lows} == {
        first_b_low.swing.timestamp,
        second_b_low.swing.timestamp,
        third_b_low.swing.timestamp,
    }
    assert "DOWNTREND_INVALIDATED" not in state.structural_events

    print("\nF-7 COMPLETE EPISODE B — PRE-FIX RUNTIME TRACE")
    print("Episode A controlling HL:", up_control.timestamp.isoformat(), up_control.price)
    print("Episode A first invalidation:", first_invalidation.isoformat())
    print("H6:", h6.swing.timestamp.isoformat(), h6.swing.price,
          "confirmed_at", h6.confirmed_at.isoformat())
    print("Episode B first HIGH:", first_b_high.swing.timestamp.isoformat(),
          first_b_high.swing.price, "confirmed_at", first_b_high.confirmed_at.isoformat(),
          "classification", first_high_record.classification.value,
          "reference=Episode A H6", "support=None", "outcome=UNRESOLVED")
    print("Episode B first LOW:", first_b_low.swing.timestamp.isoformat(),
          first_b_low.swing.price, "confirmed_at", first_b_low.confirmed_at.isoformat(),
          "classification", first_low_record.classification.value,
          "reference=Episode A L5",
          "support=Episode A H6", "outcome=EXCLUDED")
    for swing in (second_b_high, third_b_high, second_b_low, third_b_low):
        record = records[swing.swing.timestamp]
        support = record.supporting_opposite_swing
        outcome = (
            "UNRESOLVED" if swing.swing.timestamp in unresolved_by_ts
            else "EXCLUDED" if swing.swing.timestamp in excluded_by_ts
            else "ADMITTED"
        )
        print(
            "Episode B", swing.swing.kind.value, swing.swing.timestamp.isoformat(),
            swing.swing.price, "confirmed_at", swing.confirmed_at.isoformat(),
            "classification", record.classification.value,
            "reference", record.reference_timestamp.isoformat(),
            "support", None if support is None else
            (support.kind.value, support.timestamp.isoformat(), str(support.price)),
            "outcome", outcome,
        )
    print("pre-fix _trend_status(DOWN):", down, "controlling=", down_control)
    print("pre-fix final regime:", state.regime.value, "controlling=", state.controlling_level)
    print(
        "declared post-fix: Episode B has its own episode_start; first B HIGH "
        "and first B LOW are Phase 1 bootstraps with no same-kind reference; "
        "the two later LH and two later LL relationships are admitted using "
        "Episode B-only references/support; Episode A evidence does not support "
        "or establish Episode B; final controlling LH is Episode B's latest LH"
    )

    captured = capsys.readouterr()
    assert "F-7 COMPLETE EPISODE B — PRE-FIX RUNTIME TRACE" in captured.out
    assert "declared post-fix:" in captured.out
    print(captured.out)
