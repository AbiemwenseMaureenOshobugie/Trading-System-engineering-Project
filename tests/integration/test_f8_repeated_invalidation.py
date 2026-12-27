"""F-8 repeated-invalidation end-to-end pre-fix characterization.

The fixture carries the accepted F-7 Episode A/B sequence forward, then
introduces a second completed invalidation and a third, independently
structured replacement episode. This test characterizes the pre-Round-2B
single-history engine; post-fix episode-local assertions are declared in
the trace and will be added when the Round 2B replay implementation exists.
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
                    source="F-8-repeated-invalidation",
                )
            )
    return result


def test_f8_repeated_invalidation_pre_fix_characterization(capsys):
    backbone = read_candles(FIXTURES / "f1_t0_t41_backbone.csv")
    episode_b_tail = read_candles(FIXTURES / "f7_t42_t84_tail.csv")
    episode_c_tail = read_candles(FIXTURES / "f8_t85_t125_tail.csv")
    candles = backbone + episode_b_tail + episode_c_tail

    timestamps = [c.timestamp_open for c in candles]
    assert timestamps == sorted(timestamps)
    assert len(timestamps) == len(set(timestamps))
    assert all(c.timeframe is Timeframe.H1 for c in candles)

    engine = H1MarketStructureEngine()

    # Episode A: establish the original UPTREND and identify its controlling
    # LOW from the actual pre-fix engine.
    baseline = engine.evaluate(
        candles=backbone,
        evaluation_cutoff=backbone[-1].timestamp_close,
    )
    assert baseline.regime is Regime.UPTREND
    assert baseline.controlling_level is not None
    assert baseline.controlling_level.kind is SwingKind.LOW
    assert baseline.controlling_level.timestamp == backbone[36].timestamp_open
    assert baseline.controlling_level.price == Decimal("1.09940")

    boundary_a_candle = next(
        c for c in candles
        if c.timestamp_open == BASE + timedelta(hours=49)
    )
    boundary_a = boundary_a_candle.timestamp_close
    assert boundary_a_candle.close < baseline.controlling_level.price

    eligible = engine._eligible_candles(candles, candles[-1].timestamp_close)
    candidate_events = []
    candidates = engine._candidates(eligible, candidate_events)
    confirmation_events = []
    confirmed = engine._confirm_candidates(
        eligible, candidates, confirmation_events
    )

    boundary_b_candle = next(
        c for c in episode_c_tail
        if c.timestamp_open == BASE + timedelta(hours=85)
    )
    boundary_b = boundary_b_candle.timestamp_close

    # Episode B's expected local DOWNTREND is defined by its own confirmed
    # post-boundary swings. Its final LH is the second controlling level.
    # Confirmation-time bounds keep Episode C out of Episode B.
    episode_b_highs = sorted(
        (
            item for item in confirmed
            if item.swing.kind is SwingKind.HIGH
            and item.swing.timestamp > boundary_a
            and item.confirmed_at > boundary_a
            and item.confirmed_at < boundary_b
        ),
        key=lambda item: item.swing.timestamp,
    )
    episode_b_lows = sorted(
        (
            item for item in confirmed
            if item.swing.kind is SwingKind.LOW
            and item.swing.timestamp > boundary_a
            and item.confirmed_at > boundary_a
            and item.confirmed_at < boundary_b
        ),
        key=lambda item: item.swing.timestamp,
    )
    assert [(x.swing.timestamp, x.swing.price) for x in episode_b_highs] == [
        (BASE + timedelta(hours=53), Decimal("1.10180")),
        (BASE + timedelta(hours=66), Decimal("1.10070")),
        (BASE + timedelta(hours=74), Decimal("1.10010")),
    ]
    assert [(x.swing.timestamp, x.swing.price) for x in episode_b_lows] == [
        (BASE + timedelta(hours=60), Decimal("1.09750")),
        (BASE + timedelta(hours=71), Decimal("1.09650")),
        (BASE + timedelta(hours=80), Decimal("1.09500")),
    ]

    second_control = episode_b_highs[-1].swing
    assert second_control.kind is SwingKind.HIGH
    assert second_control.price == Decimal("1.10010")

    assert boundary_b_candle.close > second_control.price

    # Episode C: the actual candidate/confirmation lifecycle must produce
    # the following post-boundary swings and completed-candle confirmations.
    episode_c_confirmed = sorted(
        (
            item for item in confirmed
            if item.confirmed_at > boundary_b
        ),
        key=lambda item: item.swing.timestamp,
    )
    expected_c = [
        (SwingKind.LOW, 86, "1.0800", 90),
        (SwingKind.HIGH, 91, "1.1090", 96),
        (SwingKind.LOW, 97, "1.0900", 102),
        (SwingKind.HIGH, 103, "1.1130", 108),
        (SwingKind.LOW, 109, "1.0950", 114),
        (SwingKind.HIGH, 115, "1.1170", 120),
        (SwingKind.LOW, 121, "1.0995", 126),
    ]
    actual_c = [
        (
            item.swing.kind,
            int((item.swing.timestamp - BASE).total_seconds() // 3600),
            str(item.swing.price),
            int((item.confirmed_at - BASE).total_seconds() // 3600),
        )
        for item in episode_c_confirmed
    ]
    assert actual_c == expected_c

    # The pre-fix admission layer returns one whole-history ledger, not
    # episode-local ledgers. This is the central F-8 characterization.
    admission = engine._meaningful_swings(confirmed)
    ledger = admission.ledger
    assert ledger.episode_start is None
    classified_timestamps = {
        record.swing_timestamp for record in ledger.classification
    }
    outcome_timestamps = {
        item.swing.timestamp
        for item in (
            ledger.admitted + ledger.unresolved + ledger.excluded
        )
    }
    assert classified_timestamps == outcome_timestamps

    replay = engine._replay(eligible=eligible, confirmed=confirmed)
    assert len(replay.ledger.episodes) == 3
    episode_a, episode_b, episode_c = replay.ledger.episodes
    assert episode_a.episode_start is None
    assert episode_b.episode_start == boundary_a
    assert episode_c.episode_start == boundary_b

    episode_b_admitted = list(episode_b.admitted)
    episode_c_admitted = list(episode_c.admitted)
    labels_b = engine._relationship_labels(episode_b_admitted)
    labels_c = engine._relationship_labels(episode_c_admitted)
    down_b, control_b = engine._trend_status("DOWN", episode_b_admitted, labels_b)
    up_c, control_c = engine._trend_status("UP", episode_c_admitted, labels_c)
    assert down_b is True and control_b is not None
    if not up_c or control_c is None:
        with capsys.disabled():
            print("\\nF-8 POST-FIX EPISODE C ADMISSION TRACE")
            for item in episode_c.admitted:
                print("ADMITTED", item.swing.kind.value, item.swing.timestamp.isoformat(), item.swing.price, "confirmed_at", item.confirmed_at.isoformat())
            for item in episode_c.unresolved:
                print("UNRESOLVED", item.swing.kind.value, item.swing.timestamp.isoformat(), item.swing.price, "confirmed_at", item.confirmed_at.isoformat())
            for item in episode_c.excluded:
                print("EXCLUDED", item.swing.kind.value, item.swing.timestamp.isoformat(), item.swing.price, "confirmed_at", item.confirmed_at.isoformat())
            for record in episode_c.classification:
                print("CLASSIFICATION", record.swing_timestamp.isoformat(), record.swing_kind.value, None if record.classification is None else record.classification.value, "reference", record.reference_timestamp, "support", record.supporting_opposite_swing)
    assert up_c is True and control_c is not None, {
        "episode_c_admitted": [
            (
                item.swing.kind.value,
                item.swing.timestamp.isoformat(),
                str(item.swing.price),
                item.confirmed_at.isoformat(),
            )
            for item in episode_c.admitted
        ],
        "episode_c_unresolved": [
            (
                item.swing.kind.value,
                item.swing.timestamp.isoformat(),
                str(item.swing.price),
                item.confirmed_at.isoformat(),
            )
            for item in episode_c.unresolved
        ],
        "episode_c_excluded": [
            (
                item.swing.kind.value,
                item.swing.timestamp.isoformat(),
                str(item.swing.price),
                item.confirmed_at.isoformat(),
            )
            for item in episode_c.excluded
        ],
        "episode_c_classification": [
            (
                record.swing_timestamp.isoformat(),
                record.swing_kind.value,
                None if record.classification is None else record.classification.value,
                None if record.reference_timestamp is None else record.reference_timestamp.isoformat(),
                None if record.supporting_opposite_swing is None else record.supporting_opposite_swing.timestamp.isoformat(),
            )
            for record in episode_c.classification
        ],
    }
    assert not (
        {item.swing.timestamp for item in episode_a.admitted}
        & {item.swing.timestamp for item in episode_b.admitted}
    )
    assert not (
        {item.swing.timestamp for item in episode_b.admitted}
        & {item.swing.timestamp for item in episode_c.admitted}
    )

    state = engine.evaluate(
        candles=candles,
        evaluation_cutoff=candles[-1].timestamp_close,
    )
    assert state.regime is Regime.UPTREND

    # The public pre-fix whole-history path retains t109 as its controlling
    # LOW. The actual immutable ClassificationRecords explain why t121 does
    # not replace it: t109 is HL, while the overlapping t121 zone is EQ_LOW.
    classification_by_timestamp = {
        record.swing_timestamp: record
        for record in state.classification_records
    }
    t109 = BASE + timedelta(hours=109)
    t121 = BASE + timedelta(hours=121)

    assert t109 in classification_by_timestamp
    assert (
        classification_by_timestamp[t109].classification
        is SwingClassification.HL
    )
    assert t121 in classification_by_timestamp
    assert (
        classification_by_timestamp[t121].classification
        is SwingClassification.EQ_LOW
    )

    assert state.controlling_level is not None
    assert state.controlling_level.kind is SwingKind.LOW
    assert state.controlling_level.timestamp == t109
    assert state.controlling_level.price == Decimal("1.0950")

    print("\nF-8 REPEATED INVALIDATION — PRE-FIX RUNTIME TRACE")
    print(
        "Episode A UPTREND control:",
        baseline.controlling_level.timestamp.isoformat(),
        baseline.controlling_level.price,
    )
    print(
        "Episode A invalidation:",
        boundary_a.isoformat(),
        "breaking_close=",
        boundary_a_candle.close,
    )
    print(
        "Episode B expected DOWNTREND control:",
        second_control.timestamp.isoformat(),
        second_control.price,
    )
    print(
        "Episode B invalidation:",
        boundary_b.isoformat(),
        "breaking_close=",
        boundary_b_candle.close,
    )
    for item in episode_c_confirmed:
        print(
            "Episode C confirmed:",
            item.swing.kind.value,
            item.swing.timestamp.isoformat(),
            item.swing.price,
            "confirmed_at=",
            item.confirmed_at.isoformat(),
        )
    print(
        "pre-fix admission ledger:",
        "one whole-history ledger",
        "episode_start=",
        ledger.episode_start,
        "admitted=",
        len(ledger.admitted),
        "unresolved=",
        len(ledger.unresolved),
        "excluded=",
        len(ledger.excluded),
    )
    print(
        "pre-fix final regime:",
        state.regime.value,
        "controlling=",
        state.controlling_level,
    )
    print(
        "declared post-fix: three distinct episodes; Episode A is the original "
        "UPTREND ending at boundary A; Episode B starts after boundary A, "
        "bootstraps from its own first HIGH/LOW and establishes DOWNTREND before "
        "boundary B; Episode C starts after boundary B, bootstraps from its own "
        "first LOW/HIGH and establishes UPTREND from its own HH/HL progression. "
        "Each episode retains local admitted/unresolved/excluded records; no "
        "swing is admitted into more than one episode; prior-episode evidence "
        "cannot support later-episode admission or regime establishment; "
        "identical candle prefix and cutoff must replay deterministically."
    )

    captured = capsys.readouterr()
    assert "F-8 REPEATED INVALIDATION — PRE-FIX RUNTIME TRACE" in captured.out
    assert "Episode A invalidation:" in captured.out
    assert "Episode B invalidation:" in captured.out
    assert "pre-fix admission ledger: one whole-history ledger" in captured.out
    assert "declared post-fix: three distinct episodes" in captured.out
    print(captured.out)
