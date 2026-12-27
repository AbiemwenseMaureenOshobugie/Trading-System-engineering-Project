"""Individually valid admission-layer records for Round 2B fixtures.

F-6 and F-9 deliberately use separate confirmation evidence streams. Each
record is validated against the actual candidate/confirmation lifecycle, but
the records are not represented as one jointly generatable candle history.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from trading_system.domain import MarketCandle, SwingKind, Timeframe
from trading_system.strategy.market_structure import H1MarketStructureEngine
from trading_system.strategy.market_structure.engine import _Candidate, _Confirmed

UTC = timezone.utc
_BASE = datetime(2020, 1, 6, tzinfo=UTC)


@dataclass(frozen=True, slots=True)
class AdmissionRecord:
    """One _Confirmed record plus the candle evidence that validates it."""

    fixture_id: str
    candles: tuple[MarketCandle, ...]
    candidate: _Candidate
    confirmed: _Confirmed
    opposing_candidate: _Candidate
    breaking_candle: MarketCandle


def _candle(
    start: datetime, open_: str, high: str, low: str, close: str
) -> MarketCandle:
    return MarketCandle(
        symbol="EURUSD",
        timeframe=Timeframe.H1,
        timestamp_open=start,
        timestamp_close=start + timedelta(hours=1),
        open=Decimal(open_),
        high=Decimal(high),
        low=Decimal(low),
        close=Decimal(close),
    )


def make_record(
    *,
    fixture_id: str,
    kind: SwingKind,
    price: str,
    opposing_price: str,
    origin_at: datetime,
    gap_hours: int,
) -> AdmissionRecord:
    """Build and validate one _Confirmed from a literal synthetic H1 stream.

    gap_hours delays formation of the opposing candidate, allowing different
    records to have an origin-time order that differs from confirmation-time
    order without inventing a confirmation timestamp.
    """
    if origin_at.tzinfo is None:
        raise ValueError("origin_at must be timezone-aware")
    if gap_hours < 0:
        raise ValueError("gap_hours must be non-negative")

    p = Decimal(price)
    q = Decimal(opposing_price)
    start = origin_at - timedelta(hours=1)
    bars: list[MarketCandle] = []

    if kind is SwingKind.HIGH:
        bars.extend((
            _candle(start,     str(p-Decimal("0.004")), str(p-Decimal("0.002")), str(p-Decimal("0.010")), str(p-Decimal("0.004"))),
            _candle(start+timedelta(hours=1), str(p-Decimal("0.001")), str(p), str(p-Decimal("0.005")), str(p-Decimal("0.002"))),
            _candle(start+timedelta(hours=2), str(p-Decimal("0.003")), str(p-Decimal("0.001")), str(p-Decimal("0.008")), str(p-Decimal("0.004"))),
        ))
    else:
        bars.extend((
            _candle(start,     str(p+Decimal("0.004")), str(p+Decimal("0.010")), str(p+Decimal("0.002")), str(p+Decimal("0.005"))),
            _candle(start+timedelta(hours=1), str(p+Decimal("0.003")), str(p+Decimal("0.006")), str(p), str(p+Decimal("0.002"))),
            _candle(start+timedelta(hours=2), str(p+Decimal("0.004")), str(p+Decimal("0.008")), str(p+Decimal("0.001")), str(p+Decimal("0.005"))),
        ))

    midpoint = (p + q) / Decimal("2")
    for offset in range(gap_hours):
        t = start + timedelta(hours=3+offset)
        bars.append(_candle(
            t, str(midpoint), str(midpoint+Decimal("0.005")),
            str(midpoint-Decimal("0.005")), str(midpoint),
        ))

    opposing_start = start + timedelta(hours=3+gap_hours)
    if kind is SwingKind.HIGH:
        # A HIGH candidate is confirmed by a later close below an opposing LOW.
        bars.extend((
            _candle(opposing_start, str(q+Decimal("0.008")), str(q+Decimal("0.009")), str(q+Decimal("0.008")), str(q+Decimal("0.0085"))),
            _candle(opposing_start+timedelta(hours=1), str(q+Decimal("0.008")), str(q+Decimal("0.009")), str(q), str(q+Decimal("0.007"))),
            _candle(opposing_start+timedelta(hours=2), str(q+Decimal("0.006")), str(q+Decimal("0.009")), str(q+Decimal("0.005")), str(q+Decimal("0.007"))),
            _candle(opposing_start+timedelta(hours=3), str(q+Decimal("0.001")), str(q+Decimal("0.004")), str(q-Decimal("0.004")), str(q-Decimal("0.002"))),
        ))
        opposing_kind = SwingKind.LOW
    else:
        # A LOW candidate is confirmed by a later close above an opposing HIGH.
        bars.extend((
            _candle(opposing_start, str(q-Decimal("0.009")), str(q-Decimal("0.008")), str(q-Decimal("0.010")), str(q-Decimal("0.009"))),
            _candle(opposing_start+timedelta(hours=1), str(q-Decimal("0.008")), str(q), str(q-Decimal("0.009")), str(q-Decimal("0.007"))),
            _candle(opposing_start+timedelta(hours=2), str(q-Decimal("0.006")), str(q-Decimal("0.005")), str(q-Decimal("0.009")), str(q-Decimal("0.007"))),
            _candle(opposing_start+timedelta(hours=3), str(q-Decimal("0.001")), str(q+Decimal("0.004")), str(q-Decimal("0.004")), str(q+Decimal("0.002"))),
        ))
        opposing_kind = SwingKind.HIGH

    engine = H1MarketStructureEngine()
    candidates = engine._candidates(bars, [])
    candidate = next(
        (x for x in candidates if x.kind is kind and x.candle.timestamp_open == origin_at),
        None,
    )
    opposing = next(
        (x for x in candidates if x.kind is opposing_kind and x.candle.timestamp_open == opposing_start+timedelta(hours=1)),
        None,
    )
    if candidate is None or opposing is None:
        raise AssertionError(
            f"{fixture_id}: expected candidate/opposing pivots were not detected; "
            f"candidates={[(x.kind.name, x.candle.timestamp_open) for x in candidates]}"
        )

    events: list[str] = []
    confirmed = engine._confirm_candidates(bars, candidates, events)
    matches = [x for x in confirmed if x.candidate.candle.timestamp_open == origin_at]
    if len(matches) != 1:
        raise AssertionError(
            f"{fixture_id}: expected exactly one confirmation for {origin_at}; "
            f"confirmed={[(x.swing.timestamp, x.confirmed_at) for x in confirmed]}, "
            f"events={events}"
        )
    record = matches[0]
    expected_break = bars[-1]
    if record.confirmed_at != expected_break.timestamp_close:
        raise AssertionError(f"{fixture_id}: confirmation timestamp does not match break close")
    return AdmissionRecord(
        fixture_id=fixture_id,
        candles=tuple(bars),
        candidate=candidate,
        confirmed=record,
        opposing_candidate=opposing,
        breaking_candle=expected_break,
    )


def build_f6_records() -> tuple[AdmissionRecord, AdmissionRecord]:
    """F-6: S1 opens before S2, but S1 confirms after S2."""
    return (
        make_record(
            fixture_id="F-6:S1", kind=SwingKind.HIGH, price="1.1100",
            opposing_price="1.0900", origin_at=_BASE, gap_hours=6,
        ),
        make_record(
            fixture_id="F-6:S2", kind=SwingKind.HIGH, price="1.1200",
            opposing_price="1.1000", origin_at=_BASE+timedelta(hours=2), gap_hours=0,
        ),
    )


def build_f9_records() -> tuple[AdmissionRecord, AdmissionRecord, AdmissionRecord]:
    """F-9: origin order R,C,X; corrected confirmation order R,X,C."""
    return (
        make_record(
            fixture_id="F-9:R", kind=SwingKind.HIGH, price="1.0800",
            opposing_price="1.0500", origin_at=_BASE, gap_hours=0,
        ),
        make_record(
            fixture_id="F-9:X", kind=SwingKind.LOW, price="1.0600",
            opposing_price="1.0750", origin_at=_BASE+timedelta(hours=2), gap_hours=2,
        ),
        make_record(
            fixture_id="F-9:C", kind=SwingKind.HIGH, price="1.0700",
            opposing_price="1.0400", origin_at=_BASE+timedelta(hours=1), gap_hours=7,
        ),
    )


__all__ = ["AdmissionRecord", "build_f6_records", "build_f9_records", "make_record"]
