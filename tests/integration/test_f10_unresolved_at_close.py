"""F-10 pre-Round-2B characterization: unresolved swing at invalidation close.

Fixture provenance: t61-t76 intentionally use corrected OHLC values rather
than the original construction-report table. Trace verification exposed
intervening closes that invalidated the controlling HL before t84. The
corrected candles preserve the t57 controlling HL and t78 target while
keeping the required invalidation at the t84 close. The CI-verified fixture
is canonical.


End-to-end H1 candles establish an UPTREND with a controlling HL at t57.
A later HIGH at t78 is confirmed before the invalidation boundary but remains
unresolved under the admission rules. The episode then closes at t84 before
any evidence capable of resolving that HIGH is confirmed.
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
            opened = BASE + timedelta(hours=int(row["t"]))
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
                    source="F-10-unresolved-at-close",
                )
            )
    return candles


def test_f10_pre_fix_unresolved_swing_at_episode_close(capsys):
    candles = read_candles(FIXTURES / "f10_t0_t84.csv")
    assert len(candles) == 85
    assert [c.timestamp_open for c in candles] == sorted(
        c.timestamp_open for c in candles
    )

    engine = H1MarketStructureEngine()
    boundary_candle = candles[84]
    boundary = boundary_candle.timestamp_close
    controlling_origin = BASE + timedelta(hours=57)
    target_origin = BASE + timedelta(hours=78)
    target_confirmation = BASE + timedelta(hours=83)

    # Confirm the established pre-boundary UPTREND and its controlling HL.
    before_boundary = engine.evaluate(
        candles=candles[:84],
        evaluation_cutoff=candles[83].timestamp_close,
    )
    assert before_boundary.regime is Regime.UPTREND
    assert before_boundary.controlling_level is not None
    assert before_boundary.controlling_level.kind is SwingKind.LOW
    assert before_boundary.controlling_level.timestamp == controlling_origin
    assert before_boundary.controlling_level.price == Decimal("1.139434")

    eligible = engine._eligible_candles(candles, boundary)
    candidate_events = []
    candidates = engine._candidates(eligible, candidate_events)
    confirmation_events = []
    confirmed = engine._confirm_candidates(
        eligible, candidates, confirmation_events
    )

    target = next(
        item for item in confirmed if item.swing.timestamp == target_origin
    )
    assert target.swing.kind is SwingKind.HIGH
    assert target.swing.price == Decimal("1.157393")
    assert target.confirmed_at == target_confirmation
    assert target.confirmed_at < boundary

    # The target is confirmed but not admitted. Its LH classification and
    # HL supporting swing form the unresolved (LH, HL) pair under Amendment 07.
    admission = engine._meaningful_swings(confirmed)
    records = {
        record.swing_timestamp: record
        for record in admission.ledger.classification
    }
    target_record = records[target_origin]
    assert target_record.classification is SwingClassification.LH
    assert target_record.reference_timestamp == BASE + timedelta(hours=49)
    assert target_record.supporting_opposite_swing is not None
    assert target_record.supporting_opposite_swing.timestamp == controlling_origin

    unresolved = {
        item.swing.timestamp: item for item in admission.ledger.unresolved
    }
    assert target_origin in unresolved
    assert target_origin not in {
        item.swing.timestamp for item in admission.ledger.admitted
    }
    assert target_origin not in {
        item.swing.timestamp for item in admission.ledger.excluded
    }

    # No later confirmation occurs between target confirmation and the
    # invalidation boundary. The target therefore remains unresolved at close.
    later_confirmed = [
        item for item in confirmed
        if target.confirmed_at < item.confirmed_at <= boundary
    ]
    assert later_confirmed == []

    meaningful = list(admission.ledger.admitted)
    labels = engine._relationship_labels(meaningful)
    established_uptrend, pre_fix_control = engine._trend_status(
        "UP", meaningful, labels
    )
    assert established_uptrend is True
    assert pre_fix_control is not None
    assert pre_fix_control.timestamp == controlling_origin
    assert pre_fix_control.price == Decimal("1.139434")

    assert boundary_candle.close == Decimal("1.136188")
    assert boundary_candle.close < pre_fix_control.price
    first_invalidation = engine._first_invalidation_timestamp(
        eligible, pre_fix_control
    )
    assert first_invalidation == boundary

    # Post-fix replay preserves the unresolved HIGH in Episode A's terminal
    # snapshot and does not carry it into Episode B.
    replay = engine._replay(eligible=eligible, confirmed=confirmed)
    assert len(replay.ledger.episodes) == 2
    episode_a, episode_b = replay.ledger.episodes
    assert episode_a.episode_start is None
    assert episode_a.unresolved_at_close
    assert any(item.swing.timestamp == target_origin for item in episode_a.unresolved_at_close)
    assert all(item.swing.timestamp != target_origin for item in episode_b.unresolved)
    assert episode_b.episode_start == boundary

    state = engine.evaluate(candles=candles, evaluation_cutoff=boundary)
    assert state.regime is Regime.TRANSITION
    assert "UPTREND_INVALIDATED" in state.structural_events

    print("\nF-10 UNRESOLVED-AT-CLOSE — PRE-FIX RUNTIME TRACE")
    print(
        "controlling HL:",
        pre_fix_control.timestamp.isoformat(),
        pre_fix_control.price,
    )
    print(
        "target HIGH:",
        target.swing.timestamp.isoformat(),
        target.swing.price,
        "confirmed_at=",
        target.confirmed_at.isoformat(),
        "classification=",
        target_record.classification.value,
        "support=",
        target_record.supporting_opposite_swing.timestamp.isoformat(),
        "outcome=UNRESOLVED",
    )
    print(
        "Episode A invalidation:",
        boundary.isoformat(),
        "breaking_close=",
        boundary_candle.close,
    )
    print(
        "pre-fix whole-history ledger:",
        "episode_start=",
        admission.ledger.episode_start,
        "admitted=",
        len(admission.ledger.admitted),
        "unresolved=",
        len(admission.ledger.unresolved),
        "excluded=",
        len(admission.ledger.excluded),
    )
    print(
        "pre-fix public regime:",
        state.regime.value,
        "controlling=",
        state.controlling_level,
    )
    print(
        "declared post-fix: target HIGH is retained in Episode A's unresolved "
        "and unresolved-at-close collections; it is not copied into Episode B's "
        "unresolved collection; no later confirmation resolves it before the "
        "Episode A boundary."
    )

    captured = capsys.readouterr()
    assert "F-10 UNRESOLVED-AT-CLOSE — PRE-FIX RUNTIME TRACE" in captured.out
    assert "outcome=UNRESOLVED" in captured.out
    assert "declared post-fix:" in captured.out
    print(captured.out)
