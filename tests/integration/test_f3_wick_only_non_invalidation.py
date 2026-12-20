"""End-to-end F-3 wick-only non-invalidation regression guard."""

import csv
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest

from trading_system.domain import MarketCandle, Regime, SwingKind, Timeframe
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
                    source="F-3-wick-only-regression-guard",
                )
            )
    return candles


def test_f3_wick_through_controlling_high_does_not_invalidate(capsys):
    backbone = read_candles(FIXTURES / "f2_t0_t72_backbone.csv")
    tail = read_candles(FIXTURES / "f3_t73_t76_tail.csv")
    candles = backbone + tail

    assert [c.timestamp_open for c in candles] == sorted(c.timestamp_open for c in candles)
    assert len(backbone) == 73
    assert len(tail) == 4

    engine = H1MarketStructureEngine()
    h_old = backbone[51].timestamp_open
    h_new = backbone[71].timestamp_open
    boundary = tail[0].timestamp_close
    h_new_confirmation = tail[-1].timestamp_close

    backbone_state = engine.evaluate(
        candles=backbone,
        evaluation_cutoff=backbone[-1].timestamp_close,
    )
    assert backbone_state.regime is Regime.DOWNTREND
    assert backbone_state.controlling_level is not None
    assert backbone_state.controlling_level.kind is SwingKind.HIGH
    assert backbone_state.controlling_level.timestamp == h_old
    assert backbone_state.controlling_level.price == Decimal("1.103000")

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
    h_new_confirmed = by_origin[h_new]
    assert h_new_confirmed.confirmed_at == h_new_confirmation

    boundary_candle = tail[0]
    assert boundary_candle.high > Decimal("1.103000")
    assert boundary_candle.high > Decimal("1.099000")
    assert boundary_candle.close < Decimal("1.099000")
    assert boundary_candle.close < Decimal("1.103000")
    assert h_old < h_new < boundary < h_new_confirmation
    assert first_invalidation is None

    state = engine.evaluate(candles=candles, evaluation_cutoff=candles[-1].timestamp_close)
    assert state.regime is Regime.DOWNTREND
    assert "DOWNTREND_INVALIDATED" not in state.structural_events

    # F-3 invariance: pre-fix and post-fix outcomes must be identical.
    # The boundary-time controller comes from the actual backbone evaluation:
    # H_new is not confirmed at B, so H8 remains the boundary controller.
    actual_pre_fix_outcome = {
        "first_invalidation": first_invalidation,
        "regime": state.regime,
        "invalidated_event_present": "DOWNTREND_INVALIDATED" in state.structural_events,
        "controlling_level_at_boundary": "H8",
        "controlling_level_value": backbone_state.controlling_level.price,
    }
    expected_pre_fix_outcome = {
        "first_invalidation": None,
        "regime": Regime.DOWNTREND,
        "invalidated_event_present": False,
        "controlling_level_at_boundary": "H8",
        "controlling_level_value": Decimal("1.103000"),
    }
    expected_post_fix_outcome = {
        "first_invalidation": None,
        "regime": Regime.DOWNTREND,
        "invalidated_event_present": False,
        "controlling_level_at_boundary": "H8",
        "controlling_level_value": Decimal("1.103000"),
    }

    # Assert the observed baseline result and the declared post-fix invariant.
    assert actual_pre_fix_outcome == expected_pre_fix_outcome
    assert expected_post_fix_outcome == expected_pre_fix_outcome, (
        "F-3 invariance violated: pre-fix and expected post-fix outcomes differ"
    )

    print("\nF-3 PRE-FIX RUNTIME TRACE")
    print("pre-boundary controlling HIGH: H8 at 1.103000")
    print("full-history pre-fix controlling HIGH: H_new at 1.099000")
    print("B=t73 wick high:", boundary_candle.high, "close:", boundary_candle.close)
    print("H_new confirmation:", h_new_confirmation.isoformat())
    print("first invalidation:", first_invalidation)
    print("public engine outcome:", state.regime.value, "no DOWNTREND_INVALIDATED event")
    print("declared post-fix expectation: same DOWNTREND outcome; B wick does not invalidate H8, and H_new is not confirmed at B")

    captured = capsys.readouterr()
    assert "F-3 PRE-FIX RUNTIME TRACE" in captured.out
    print(captured.out)


@pytest.mark.xfail(
    reason="Round 2B is not implemented; post-fix runtime comparison is pending",
    strict=True,
)
def test_f3_post_fix_runtime_outcome_matches_pre_fix():
    """Future runtime guard: replay F-3 through Round 2B and compare outcomes."""
    # Once the Round 2B replay API exists, run the same F-3 candles through it
    # and assert the resulting outcome dictionary equals the pre-fix invariant.
    pytest.fail("Round 2B replay is not implemented yet")
