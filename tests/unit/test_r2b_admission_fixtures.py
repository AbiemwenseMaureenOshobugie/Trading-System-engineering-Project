"""Record-level and pinned-pre-fix traces for Round 2B admission fixtures."""

from trading_system.domain import SwingClassification, SwingKind
from trading_system.strategy.market_structure import H1MarketStructureEngine

from tests.fixtures.r2b.admission_layer import build_f6_records, build_f9_records


def _assert_record_is_individually_valid(record) -> None:
    engine = H1MarketStructureEngine()
    candidates = engine._candidates(record.candles, [])
    events: list[str] = []
    confirmed = engine._confirm_candidates(record.candles, candidates, events)
    matches = [
        item for item in confirmed
        if item.candidate.candle.timestamp_open == record.candidate.candle.timestamp_open
    ]
    assert len(matches) == 1
    assert matches[0] == record.confirmed
    assert record.confirmed.confirmed_at == record.breaking_candle.timestamp_close
    assert record.confirmed.confirmed_at > record.candles[record.candidate.index+1].timestamp_close


def test_f6_records_are_valid_and_expose_origin_vs_confirmation_order() -> None:
    s1, s2 = build_f6_records()
    for record in (s1, s2):
        _assert_record_is_individually_valid(record)

    assert s1.confirmed.swing.timestamp < s2.confirmed.swing.timestamp
    assert s2.confirmed.confirmed_at < s1.confirmed.confirmed_at

    # Characterization against the pinned pre-Round-2B engine: it orders by
    # SwingPoint.timestamp (the originating candle), so S1 is the bootstrap
    # reference and S2 is classified HH. The corrected confirmation-time
    # replay must reverse that relationship; that post-fix assertion belongs
    # in the Round 2B acceptance harness after the replay implementation lands.
    result = H1MarketStructureEngine()._meaningful_swings(
        (s1.confirmed, s2.confirmed)
    )
    by_ts = {item.swing_timestamp: item for item in result.ledger.classification}
    s1_record = by_ts[s1.confirmed.swing.timestamp]
    s2_record = by_ts[s2.confirmed.swing.timestamp]

    assert s1_record.is_bootstrap is True
    assert s2_record.classification is SwingClassification.HH
    assert s2_record.reference_timestamp == s1.confirmed.swing.timestamp
    assert s2.confirmed in result.ledger.unresolved


def test_f9_records_are_individually_valid_and_match_frozen_order_contract() -> None:
    reference, support, candidate = build_f9_records()
    for record in (reference, support, candidate):
        _assert_record_is_individually_valid(record)

    # Revision 3.1: F-9 is post-fix acceptance only. This test verifies
    # record-level validity and the frozen strict interval; it deliberately
    # does not characterize pre-fix behaviour or claim a post-fix runtime
    # result before the confirmation-time replay implementation is present.
    assert reference.confirmed.confirmed_at < support.confirmed.confirmed_at
    assert support.confirmed.confirmed_at < candidate.confirmed.confirmed_at
    assert reference.confirmed.swing.timestamp < candidate.confirmed.swing.timestamp
    assert candidate.confirmed.swing.timestamp < support.confirmed.swing.timestamp
    assert reference.confirmed.swing.kind is SwingKind.HIGH
    assert support.confirmed.swing.kind is SwingKind.LOW
    assert candidate.confirmed.swing.kind is SwingKind.HIGH
    assert candidate.confirmed.swing.price < reference.confirmed.swing.price
