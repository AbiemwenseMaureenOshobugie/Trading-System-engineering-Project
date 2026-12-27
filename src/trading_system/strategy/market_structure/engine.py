"""Deterministic MS-0.1A H1 market-structure engine."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Sequence

from trading_system.application.ports import H1MarketStructurePort
from trading_system.domain import (
    ClassificationRecord,
    MarketCandle,
    MarketStructureState,
    PriceZone,
    Regime,
    SwingClassification,
    SwingKind,
    SwingPoint,
    Timeframe,
)

STRUCTURE_VERSION = "MS-0.1A"


@dataclass(frozen=True, slots=True)
class _Candidate:
    index: int
    kind: SwingKind
    candle: MarketCandle

    @property
    def extreme(self) -> Decimal:
        return self.candle.high if self.kind is SwingKind.HIGH else self.candle.low

    @property
    def zone(self) -> PriceZone:
        if self.kind is SwingKind.HIGH:
            return PriceZone(max(self.candle.open, self.candle.close), self.candle.high)
        return PriceZone(self.candle.low, min(self.candle.open, self.candle.close))

    @property
    def swing(self) -> SwingPoint:
        return SwingPoint(self.candle.timestamp_open, self.extreme, self.kind)


@dataclass(frozen=True, slots=True)
class _Confirmed:
    candidate: _Candidate
    confirmed_at: datetime

    @property
    def swing(self) -> SwingPoint:
        return self.candidate.swing

    @property
    def zone(self) -> PriceZone:
        return self.candidate.zone

@dataclass(frozen=True, slots=True)
class _AdmissionLedger:
    """Internal immutable ledger of admission outcomes per evaluation.

    Round 1: unresolved and excluded are always empty. Round 2 populates them
    when the admission gate is enforced. classification is a tuple ordered
    by swing_timestamp (immutable, per Amendment 02).
    """

    admitted: tuple[_Confirmed, ...]
    unresolved: tuple[_Confirmed, ...]
    excluded: tuple[_Confirmed, ...]
    classification: tuple[ClassificationRecord, ...]
    episode_start: datetime | None
    assigned_at_close: tuple[_Confirmed, ...] = ()
    unresolved_at_close: tuple[_Confirmed, ...] = ()
    episodes: tuple["_EpisodeLedger", ...] = ()
    reconsideration_passes: tuple["_ReconsiderationPass", ...] = ()


@dataclass(frozen=True, slots=True)
class _ReconsiderationPass:
    """Audit evidence for one non-recursive unresolved-swing pass."""

    trigger_timestamp: datetime
    reprocessed_timestamps: tuple[datetime, ...]
    outcomes: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class _EpisodeLedger:
    """Immutable admission snapshot for one structural episode."""

    episode_start: datetime | None
    admitted: tuple[_Confirmed, ...]
    unresolved: tuple[_Confirmed, ...]
    excluded: tuple[_Confirmed, ...]
    classification: tuple[ClassificationRecord, ...]
    assigned_at_close: tuple[_Confirmed, ...]
    unresolved_at_close: tuple[_Confirmed, ...]
    reconsideration_passes: tuple[_ReconsiderationPass, ...]


@dataclass(frozen=True, slots=True)
class _AdmissionResult:
    """Internal return value of the chronological admission replay."""

    ledger: _AdmissionLedger
    events: tuple[str, ...]

class H1MarketStructureEngine(H1MarketStructurePort):
    """Evaluate the frozen MS-0.1A contract without AI/ML or side effects."""

    def evaluate(
        self,
        *,
        candles: Sequence[MarketCandle],
        evaluation_cutoff: datetime,
    ) -> MarketStructureState:
        if evaluation_cutoff.tzinfo is None:
            raise ValueError("evaluation_cutoff must be timezone-aware")

        eligible = self._eligible_candles(candles, evaluation_cutoff)
        events: list[str] = []
        if not eligible:
            return self._state(
                Regime.UNCLEAR, (), (), None, None, None,
                ("INITIAL_UNCLEAR_INSUFFICIENT_HISTORY",), evaluation_cutoff,
            )

        candidates = self._candidates(eligible, events)
        confirmed = self._confirm_candidates(eligible, candidates, events)
        admission = self._replay(eligible=eligible, confirmed=confirmed)
        events.extend(admission.events)

        meaningful = list(admission.ledger.admitted)
        regime, controlling, upper, lower = self._episode_state(
            meaningful, eligible, events
        )
        if regime is Regime.UNCLEAR and any(
            episode.episode_start is not None for episode in admission.ledger.episodes[1:]
        ):
            regime = Regime.TRANSITION

        highs = tuple(x.swing for x in meaningful if x.swing.kind is SwingKind.HIGH)
        lows = tuple(x.swing for x in meaningful if x.swing.kind is SwingKind.LOW)
        confirmed_swings = tuple(x.swing for x in confirmed)
        excluded_swings = tuple(
            item.swing for item in sorted(
                admission.ledger.excluded, key=lambda item: item.swing.timestamp
            )
        )
        return self._state(
            regime, highs, lows, controlling, upper, lower, events, evaluation_cutoff,
            classification_records=admission.ledger.classification,
            confirmed_swings=confirmed_swings,
            excluded_swings=excluded_swings,
        )

    @staticmethod
    def _eligible_candles(
        candles: Sequence[MarketCandle], cutoff: datetime
    ) -> list[MarketCandle]:
        eligible = [
            c for c in candles
            if c.timeframe is Timeframe.H1 and c.timestamp_close <= cutoff
        ]
        return sorted(eligible, key=lambda c: c.timestamp_open)

    @staticmethod
    def _candidates(
        candles: Sequence[MarketCandle], events: list[str]
    ) -> list[_Candidate]:
        result: list[_Candidate] = []
        for i in range(1, len(candles) - 1):
            left, middle, right = candles[i - 1], candles[i], candles[i + 1]
            high = middle.high > left.high and middle.high > right.high
            low = middle.low < left.low and middle.low < right.low
            if high and low:
                events.append(f"DUAL_CANDIDATE_REJECTED:{middle.timestamp_open.isoformat()}")
            elif high:
                result.append(_Candidate(i, SwingKind.HIGH, middle))
            elif low:
                result.append(_Candidate(i, SwingKind.LOW, middle))
        return result

    @staticmethod
    def _confirm_candidates(
        candles: Sequence[MarketCandle],
        candidates: Sequence[_Candidate],
        events: list[str],
    ) -> list[_Confirmed]:
        """Replay the single active candidate/opposing-swing lifecycle."""
        confirmed: list[_Confirmed] = []
        active: _Candidate | None = None
        opposing: _Candidate | None = None
        by_index = {candidate.index: candidate for candidate in candidates}

        for i, candle in enumerate(candles):
            candidate = by_index.get(i - 1)
            if candidate is not None:
                if active is None:
                    active, opposing = candidate, None
                elif opposing is None:
                    if candidate.kind is active.kind:
                        active = candidate
                        events.append(f"CANDIDATE_REPLACED:{candidate.candle.timestamp_open.isoformat()}")
                    else:
                        opposing = candidate
                        events.append(f"OPPOSING_SWING_FORMED:{candidate.candle.timestamp_open.isoformat()}")
                elif candidate.kind is opposing.kind:
                    replaces = (
                        candidate.kind is SwingKind.LOW and candidate.extreme < opposing.extreme
                    ) or (
                        candidate.kind is SwingKind.HIGH and candidate.extreme > opposing.extreme
                    )
                    if replaces:
                        old_ts = opposing.candle.timestamp_open.isoformat()
                        new_ts = candidate.candle.timestamp_open.isoformat()
                        opposing = candidate
                        events.append(f"OPPOSING_SWING_UPDATED:{old_ts}:{new_ts}")

            if active is None or opposing is None:
                continue
            broken = (
                active.kind is SwingKind.HIGH and candle.close < opposing.extreme
            ) or (
                active.kind is SwingKind.LOW and candle.close > opposing.extreme
            )
            if broken:
                confirmed.append(_Confirmed(active, candle.timestamp_close))
                events.append(f"SWING_CONFIRMED:{active.candle.timestamp_open.isoformat()}")
                active = opposing = None

        return confirmed

    def _meaningful_swings(
        self,
        confirmed: Sequence[_Confirmed],
    ) -> _AdmissionResult:
        """Run admission replay without candle-driven episode boundaries.

        Admission-layer fixtures use this entry point with independently
        validated confirmation records. Public evaluation calls _replay with
        eligible candles so invalidation and same-close ordering are enforced.
        """
        return self._replay(eligible=(), confirmed=confirmed)

    def _replay(
        self,
        *,
        eligible: Sequence[MarketCandle],
        confirmed: Sequence[_Confirmed],
    ) -> _AdmissionResult:
        """Replay confirmed swings and invalidations in completed-close order."""
        admitted: list[_Confirmed] = []
        unresolved: list[_Confirmed] = []
        excluded: list[_Confirmed] = []
        assigned_at_close: list[_Confirmed] = []
        unresolved_at_close: list[_Confirmed] = []
        classification_by_ts: dict[datetime, ClassificationRecord] = {}
        seen_kinds: set[SwingKind] = set()
        episode_start: datetime | None = None
        episode_ledgers: list[_EpisodeLedger] = []
        reconsideration_passes: list[_ReconsiderationPass] = []
        local_events: list[str] = []
        processed: set[tuple[datetime, datetime]] = set()
        current_regime = Regime.UNCLEAR
        current_controlling: SwingPoint | None = None

        by_close: dict[datetime, list[_Confirmed]] = {}
        for item in confirmed:
            by_close.setdefault(item.confirmed_at, []).append(item)
        for items in by_close.values():
            items.sort(key=lambda item: item.swing.timestamp)

        def freeze_episode() -> _EpisodeLedger:
            return _EpisodeLedger(
                episode_start=episode_start,
                admitted=tuple(admitted),
                unresolved=tuple(unresolved),
                excluded=tuple(excluded),
                classification=tuple(sorted(
                    classification_by_ts.values(),
                    key=lambda record: record.swing_timestamp,
                )),
                assigned_at_close=tuple(assigned_at_close),
                unresolved_at_close=tuple(unresolved_at_close),
                reconsideration_passes=tuple(reconsideration_passes),
            )

        def apply_outcome(
            item: _Confirmed,
            outcome: str,
            record: ClassificationRecord | None,
        ) -> None:
            if record is not None:
                classification_by_ts[item.swing.timestamp] = record
            if outcome == "admitted":
                if item not in admitted:
                    admitted.append(item)
                seen_kinds.add(item.swing.kind)
            elif outcome == "unresolved":
                if item not in unresolved:
                    unresolved.append(item)
            elif outcome == "excluded":
                if item not in excluded:
                    excluded.append(item)
            else:
                raise ValueError(f"unknown admission outcome: {outcome}")

        def reconsider(trigger: _Confirmed) -> None:
            """Run one chronological pass over unresolved swings; never recurse."""
            if not unresolved:
                return
            pending = sorted(
                unresolved, key=lambda item: (item.confirmed_at, item.swing.timestamp)
            )
            reprocessed: list[datetime] = []
            outcomes: list[str] = []
            for prior in pending:
                outcome, record, _trigger, _event = self._admit_one(
                    prior,
                    admitted=admitted,
                    seen_kinds=seen_kinds,
                    existing_record=classification_by_ts.get(prior.swing.timestamp),
                    classification_by_ts=classification_by_ts,
                )
                reprocessed.append(prior.swing.timestamp)
                outcomes.append(outcome)
                if outcome != "unresolved":
                    unresolved.remove(prior)
                    apply_outcome(prior, outcome, record)
                elif record is not None:
                    classification_by_ts[prior.swing.timestamp] = record
            reconsideration_passes.append(
                _ReconsiderationPass(
                    trigger_timestamp=trigger.confirmed_at,
                    reprocessed_timestamps=tuple(reprocessed),
                    outcomes=tuple(outcomes),
                )
            )
            local_events.append(
                "ADMISSION_RECONSIDERATION_PASS:"
                + trigger.confirmed_at.isoformat()
                + ":"
                + ",".join(
                    f"{timestamp.isoformat()}={outcome}"
                    for timestamp, outcome in zip(reprocessed, outcomes)
                )
            )

        if eligible:
            for index, candle in enumerate(eligible):
                close = candle.timestamp_close
                at_close = by_close.get(close, [])

                # Invalidation is decided from state accumulated strictly
                # before this close. Same-close confirmations are not visible.
                regime = current_regime
                controlling = current_controlling
                invalidated = (
                    regime is Regime.UPTREND
                    and controlling is not None
                    and controlling.kind is SwingKind.LOW
                    and candle.close < controlling.price
                ) or (
                    regime is Regime.DOWNTREND
                    and controlling is not None
                    and controlling.kind is SwingKind.HIGH
                    and candle.close > controlling.price
                )

                if invalidated:
                    local_events.append(
                        "UPTREND_INVALIDATED"
                        if regime is Regime.UPTREND
                        else "DOWNTREND_INVALIDATED"
                    )
                    # Amendment 08 §D: same-close confirmations are assigned
                    # to the closing episode for audit only.
                    assigned_at_close.extend(at_close)
                    unresolved_at_close.extend(unresolved)
                    episode_ledgers.append(freeze_episode())

                    admitted = []
                    unresolved = []
                    excluded = []
                    assigned_at_close = []
                    unresolved_at_close = []
                    classification_by_ts = {}
                    seen_kinds = set()
                    reconsideration_passes = []
                    current_regime = Regime.UNCLEAR
                    current_controlling = None
                    episode_start = close
                    processed.update(
                        (item.confirmed_at, item.swing.timestamp)
                        for item in at_close
                    )
                    continue

                for item in at_close:
                    processed.add((item.confirmed_at, item.swing.timestamp))
                    had_unresolved = bool(unresolved)
                    outcome, record, reconsideration_trigger, event = self._admit_one(
                        item,
                        admitted=admitted,
                        seen_kinds=seen_kinds,
                        existing_record=None,
                        classification_by_ts=classification_by_ts,
                    )
                    apply_outcome(item, outcome, record)
                    if event is not None:
                        local_events.append(event)
                    if outcome == "admitted" and had_unresolved and reconsideration_trigger:
                        reconsider(item)

                if at_close:
                    current_regime, current_controlling, _, _ = self._episode_state(
                        admitted, eligible[:index + 1], []
                    )

        # F-6/F-9 admission-layer records are independently validated streams;
        # they are replayed by their real confirmation timestamps.
        unprocessed = [
            item for item in confirmed
            if (item.confirmed_at, item.swing.timestamp) not in processed
        ]
        unprocessed.sort(key=lambda item: (item.confirmed_at, item.swing.timestamp))
        for item in unprocessed:
            had_unresolved = bool(unresolved)
            outcome, record, reconsideration_trigger, event = self._admit_one(
                item,
                admitted=admitted,
                seen_kinds=seen_kinds,
                existing_record=None,
                classification_by_ts=classification_by_ts,
            )
            apply_outcome(item, outcome, record)
            if event is not None:
                local_events.append(event)
            if outcome == "admitted" and had_unresolved and reconsideration_trigger:
                reconsider(item)

        active = freeze_episode()
        episode_ledgers.append(active)
        ledger = _AdmissionLedger(
            admitted=active.admitted,
            unresolved=active.unresolved,
            excluded=active.excluded,
            classification=tuple(sorted(
                (
                    record
                    for episode in episode_ledgers
                    for record in episode.classification
                ),
                key=lambda record: record.swing_timestamp,
            )),
            episode_start=active.episode_start,
            assigned_at_close=tuple(
                item for episode in episode_ledgers for item in episode.assigned_at_close
            ),
            unresolved_at_close=tuple(
                item for episode in episode_ledgers for item in episode.unresolved_at_close
            ),
            episodes=tuple(episode_ledgers),
            reconsideration_passes=tuple(
                item for episode in episode_ledgers
                for item in episode.reconsideration_passes
            ),
        )
        return _AdmissionResult(ledger=ledger, events=tuple(local_events))

    def _admit_one(
        self,
        item: _Confirmed,
        *,
        admitted: Sequence[_Confirmed],
        seen_kinds: set[SwingKind],
        existing_record: ClassificationRecord | None,
        classification_by_ts: dict[datetime, ClassificationRecord],
    ) -> tuple[str, ClassificationRecord | None, bool, str | None]:
        """Evaluate one confirmed swing without mutating episode collections."""
        kind = item.swing.kind
        ts = item.swing.timestamp

        if kind not in seen_kinds and not any(
            prior.swing.kind is kind for prior in admitted
        ):
            record = ClassificationRecord(
                swing_timestamp=ts,
                swing_kind=kind,
                swing_price=item.swing.price,
                classification=None,
                reference_timestamp=None,
                is_bootstrap=True,
                supporting_opposite_swing=None,
            )
            return "admitted", record, True, f"SWING_MEANINGFUL_PHASE1:{ts.isoformat()}"

        same_kind = [
            prior for prior in admitted
            if prior.swing.kind is kind and prior.confirmed_at < item.confirmed_at
        ]
        if not same_kind:
            record = ClassificationRecord(
                swing_timestamp=ts,
                swing_kind=kind,
                swing_price=item.swing.price,
                classification=None,
                reference_timestamp=None,
                is_bootstrap=False,
                supporting_opposite_swing=None,
            )
            return (
                "unresolved", record, False,
                f"SWING_CONFIRMED_UNRESOLVED:{ts.isoformat()}:conflict",
            )

        reference = max(
            same_kind, key=lambda prior: (prior.confirmed_at, prior.swing.timestamp)
        )
        if existing_record is not None and existing_record.classification is not None:
            candidate_class = existing_record.classification
            reference_timestamp = existing_record.reference_timestamp
        else:
            candidate_class = self._classify_swing(item, reference)
            reference_timestamp = reference.swing.timestamp

        support_candidates = [
            prior for prior in admitted
            if prior.swing.kind is not kind
            and reference.confirmed_at < prior.confirmed_at < item.confirmed_at
        ]
        supporting = (
            max(
                support_candidates,
                key=lambda prior: (prior.confirmed_at, prior.swing.timestamp),
            )
            if support_candidates else None
        )
        record = ClassificationRecord(
            swing_timestamp=ts,
            swing_kind=kind,
            swing_price=item.swing.price,
            classification=candidate_class,
            reference_timestamp=reference_timestamp,
            is_bootstrap=False,
            supporting_opposite_swing=(
                supporting.swing if supporting is not None else None
            ),
        )

        if supporting is None:
            return (
                "unresolved", record, False,
                f"SWING_CONFIRMED_UNRESOLVED:{ts.isoformat()}:incomplete",
            )

        support_record = classification_by_ts.get(supporting.swing.timestamp)
        support_class = (
            support_record.classification if support_record is not None else None
        )
        if support_class is None:
            if candidate_class in (
                SwingClassification.HH,
                SwingClassification.LH,
                SwingClassification.HL,
                SwingClassification.LL,
            ):
                return "admitted", record, True, f"SWING_MEANINGFUL:{ts.isoformat()}"
            return (
                "unresolved", record, False,
                f"SWING_CONFIRMED_UNRESOLVED:{ts.isoformat()}:bootstrap_equality",
            )

        if candidate_class in (
            SwingClassification.EQ_HIGH, SwingClassification.EQ_LOW
        ) or support_class in (
            SwingClassification.EQ_HIGH, SwingClassification.EQ_LOW
        ):
            return (
                "unresolved", record, False,
                f"SWING_CONFIRMED_UNRESOLVED:{ts.isoformat()}:eq_classified",
            )

        pair = (candidate_class, support_class)
        if pair in (
            (SwingClassification.HH, SwingClassification.HL),
            (SwingClassification.LH, SwingClassification.LL),
            (SwingClassification.HL, SwingClassification.HH),
            (SwingClassification.LL, SwingClassification.LH),
        ):
            return "admitted", record, True, f"SWING_MEANINGFUL:{ts.isoformat()}"
        if pair in (
            (SwingClassification.HH, SwingClassification.LL),
            (SwingClassification.LL, SwingClassification.HH),
        ):
            return (
                "excluded", record, False,
                f"SWING_EXCLUDED:{ts.isoformat()}:non_extending_incompatible",
            )
        return (
            "unresolved", record, False,
            f"SWING_CONFIRMED_UNRESOLVED:{ts.isoformat()}:conflict",
        )

    def _classify_swing(
        self, item: _Confirmed, reference: _Confirmed
    ) -> SwingClassification:
        if item.swing.kind is SwingKind.HIGH:
            if self._overlap(item.zone, reference.zone):
                return SwingClassification.EQ_HIGH
            return (
                SwingClassification.HH
                if item.swing.price > reference.swing.price
                else SwingClassification.LH
            )
        if self._overlap(item.zone, reference.zone):
            return SwingClassification.EQ_LOW
        return (
            SwingClassification.HL
            if item.swing.price > reference.swing.price
            else SwingClassification.LL
        )

    def _episode_state(
        self,
        admitted: Sequence[_Confirmed],
        candles: Sequence[MarketCandle],
        events: list[str],
    ) -> tuple[Regime, SwingPoint | None, PriceZone | None, PriceZone | None]:
        """Classify one episode from admitted evidence only, without look-ahead."""
        labels = self._relationship_labels(admitted)
        highs = [item for item in admitted if item.swing.kind is SwingKind.HIGH]
        lows = [item for item in admitted if item.swing.kind is SwingKind.LOW]
        upper, lower = self._bounding_pair(highs, lows)

        if upper is not None and lower is not None:
            upper_reactions, lower_reactions = self._range_reactions(
                admitted, upper, lower
            )
            if self._alternates(upper_reactions, lower_reactions):
                breakout = (
                    None
                    if self._has_established_trend(labels)
                    else self._range_breakout(candles, admitted, upper, lower)
                )
                if breakout is not None:
                    return Regime.TRANSITION, None, upper, lower
                if not self._has_established_trend(labels):
                    return Regime.RANGE, None, upper, lower

        up, up_control = self._trend_status("UP", admitted, labels)
        if up:
            return Regime.UPTREND, up_control, upper, lower
        down, down_control = self._trend_status("DOWN", admitted, labels)
        if down:
            return Regime.DOWNTREND, down_control, upper, lower
        return Regime.UNCLEAR, None, upper, lower

    @staticmethod
    def _overlap(a: PriceZone, b: PriceZone) -> bool:
        return a.lower <= b.upper and b.lower <= a.upper

    def _relationship_labels(self, meaningful: Sequence[_Confirmed]) -> dict[datetime, str]:
        labels: dict[datetime, str] = {}
        prior_high: _Confirmed | None = None
        prior_low: _Confirmed | None = None
        for item in sorted(meaningful, key=lambda x: (x.confirmed_at, x.swing.timestamp)):
            if item.swing.kind is SwingKind.HIGH:
                if prior_high is not None:
                    labels[item.swing.timestamp] = (
                        "EQ_HIGH" if self._overlap(item.zone, prior_high.zone)
                        else "HH" if item.swing.price > prior_high.swing.price
                        else "LH"
                    )
                prior_high = item
            else:
                if prior_low is not None:
                    labels[item.swing.timestamp] = (
                        "EQ_LOW" if self._overlap(item.zone, prior_low.zone)
                        else "HL" if item.swing.price > prior_low.swing.price
                        else "LL"
                    )
                prior_low = item
        return labels

    def _classify(
        self,
        eligible: Sequence[MarketCandle],
        meaningful: Sequence[_Confirmed],
        labels: dict[datetime, str],
        events: list[str],
    ) -> tuple[Regime, SwingPoint | None, PriceZone | None, PriceZone | None]:
        highs = [x for x in meaningful if x.swing.kind is SwingKind.HIGH]
        lows = [x for x in meaningful if x.swing.kind is SwingKind.LOW]
        upper, lower = self._bounding_pair(highs, lows)

        if upper is not None and lower is not None:
            upper_reactions, lower_reactions = self._range_reactions(meaningful, upper, lower)
            if self._alternates(upper_reactions, lower_reactions):
                events.extend(("RANGE_BOUNDARIES_SELECTED", "RANGE_ALTERNATING_REACTIONS_CONFIRMED"))
                breakout = (
                    None
                    if self._has_established_trend(labels)
                    else self._range_breakout(eligible, meaningful, upper, lower)
                )
                if breakout is not None:
                    events.append(f"RANGE_BREAKOUT_{breakout}")
                    return Regime.TRANSITION, None, upper, lower
                if not self._has_established_trend(labels):
                    return Regime.RANGE, None, upper, lower

        up, up_control = self._trend_status("UP", meaningful, labels)
        if up:
            invalidation_ts = self._first_invalidation_timestamp(eligible, up_control)
            if invalidation_ts is not None:
                events.append("UPTREND_INVALIDATED")
                episode_meaningful = [
                    x for x in meaningful if x.swing.timestamp >= invalidation_ts
                ]
                episode_labels = self._relationship_labels(episode_meaningful)
                down2, down_control2 = self._trend_status("DOWN", episode_meaningful, episode_labels)
                if down2 and self._first_invalidation_timestamp(eligible, down_control2) is None:
                    events.append("DOWNTREND_ESTABLISHED")
                    return Regime.DOWNTREND, down_control2, upper, lower
                return Regime.TRANSITION, None, upper, lower
            events.append("UPTREND_ESTABLISHED")
            return Regime.UPTREND, up_control, upper, lower

        down, down_control = self._trend_status("DOWN", meaningful, labels)
        if down:
            invalidation_ts = self._first_invalidation_timestamp(eligible, down_control)
            if invalidation_ts is not None:
                events.append("DOWNTREND_INVALIDATED")
                episode_meaningful = [
                    x for x in meaningful if x.swing.timestamp >= invalidation_ts
                ]
                episode_labels = self._relationship_labels(episode_meaningful)
                up2, up_control2 = self._trend_status("UP", episode_meaningful, episode_labels)
                if up2 and self._first_invalidation_timestamp(eligible, up_control2) is None:
                    events.append("UPTREND_ESTABLISHED")
                    return Regime.UPTREND, up_control2, upper, lower
                return Regime.TRANSITION, None, upper, lower
            events.append("DOWNTREND_ESTABLISHED")
            return Regime.DOWNTREND, down_control, upper, lower

        return Regime.UNCLEAR, None, upper, lower

    @staticmethod
    def _trend_status(
        direction: str,
        meaningful: Sequence[_Confirmed],
        labels: dict[datetime, str],
    ) -> tuple[bool, SwingPoint | None]:
        first, second = ("HH", "HL") if direction == "UP" else ("LH", "LL")
        firsts = [x for x in meaningful if labels.get(x.swing.timestamp) == first]
        seconds = [x for x in meaningful if labels.get(x.swing.timestamp) == second]
        if len(firsts) < 2 or len(seconds) < 2:
            return False, None
        controlling = seconds[-1] if direction == "UP" else firsts[-1]
        return True, controlling.swing

    @staticmethod
    def _invalidated(candles: Sequence[MarketCandle], controlling: SwingPoint | None) -> bool:
        if controlling is None:
            return False
        for candle in candles:
            if candle.timestamp_close <= controlling.timestamp:
                continue
            if controlling.kind is SwingKind.LOW and candle.close < controlling.price:
                return True
            if controlling.kind is SwingKind.HIGH and candle.close > controlling.price:
                return True
        return False

    @staticmethod
    def _first_invalidation_timestamp(
        candles: Sequence[MarketCandle], controlling: SwingPoint | None
    ) -> datetime | None:
        if controlling is None:
            return None
        for candle in candles:
            if candle.timestamp_close <= controlling.timestamp:
                continue
            if controlling.kind is SwingKind.LOW and candle.close < controlling.price:
                return candle.timestamp_close
            if controlling.kind is SwingKind.HIGH and candle.close > controlling.price:
                return candle.timestamp_close
        return None

    @staticmethod
    def _has_established_trend(labels: dict[datetime, str]) -> bool:
        return (
            sum(v == "HH" for v in labels.values()) >= 2
            and sum(v == "HL" for v in labels.values()) >= 2
        ) or (
            sum(v == "LH" for v in labels.values()) >= 2
            and sum(v == "LL" for v in labels.values()) >= 2
        )

    @staticmethod
    def _bounding_pair(
        highs: Sequence[_Confirmed], lows: Sequence[_Confirmed]
    ) -> tuple[PriceZone | None, PriceZone | None]:
        if not highs or not lows:
            return None, None
        upper = max(highs, key=lambda x: (x.zone.upper, x.zone.lower, x.swing.timestamp)).zone
        lower = min(lows, key=lambda x: (x.zone.lower, x.zone.upper, x.swing.timestamp)).zone
        return upper, lower

    def _range_reactions(
        self,
        meaningful: Sequence[_Confirmed],
        upper: PriceZone,
        lower: PriceZone,
    ) -> tuple[list[datetime], list[datetime]]:
        upper_reactions: list[datetime] = []
        lower_reactions: list[datetime] = []
        for item in sorted(meaningful, key=lambda x: x.swing.timestamp):
            if item.swing.kind is SwingKind.HIGH and self._overlap(item.zone, upper):
                upper_reactions.append(item.swing.timestamp)
            elif item.swing.kind is SwingKind.LOW and self._overlap(item.zone, lower):
                lower_reactions.append(item.swing.timestamp)
        return upper_reactions, lower_reactions

    @staticmethod
    def _alternates(upper: Sequence[datetime], lower: Sequence[datetime]) -> bool:
        sequence = sorted(
            [(t, "U") for t in upper] + [(t, "L") for t in lower],
            key=lambda x: x[0],
        )
        if len(sequence) < 2:
            return False
        previous = sequence[0][1]
        switches = 0
        for _, side in sequence[1:]:
            if side != previous:
                switches += 1
                previous = side
        return switches >= 1

    @staticmethod
    def _range_breakout(
        candles: Sequence[MarketCandle],
        meaningful: Sequence[_Confirmed],
        upper: PriceZone,
        lower: PriceZone,
    ) -> str | None:
        reactions = [
            item.swing.timestamp
            for item in meaningful
            if (
                item.swing.kind is SwingKind.HIGH
                and H1MarketStructureEngine._overlap(item.zone, upper)
            ) or (
                item.swing.kind is SwingKind.LOW
                and H1MarketStructureEngine._overlap(item.zone, lower)
            )
        ]
        if not reactions:
            return None
        start = max(reactions)
        later = [candle for candle in candles if candle.timestamp_close > start]
        for index, candle in enumerate(later):
            if candle.close >= upper.upper:
                direction = "UP"
            elif candle.close <= lower.lower:
                direction = "DOWN"
            else:
                continue
            if index + 1 == len(later):
                return None
            follow_close = later[index + 1].close
            if direction == "UP" and follow_close >= upper.upper:
                return "UP"
            if direction == "DOWN" and follow_close <= lower.lower:
                return "DOWN"
        return None

    @staticmethod
    def _state(
        regime: Regime,
        highs: tuple[SwingPoint, ...],
        lows: tuple[SwingPoint, ...],
        controlling: SwingPoint | None,
        upper: PriceZone | None,
        lower: PriceZone | None,
        events: Sequence[str],
        evaluated_at: datetime,
        classification_records: tuple[ClassificationRecord, ...] = (),
        confirmed_swings: tuple[SwingPoint, ...] = (),
        excluded_swings: tuple[SwingPoint, ...] = (),
    ) -> MarketStructureState:
        return MarketStructureState(
            regime=regime,
            structure_version=STRUCTURE_VERSION,
            meaningful_highs=highs,
            meaningful_lows=lows,
            controlling_level=controlling,
            range_upper_boundary=upper,
            range_lower_boundary=lower,
            structural_events=tuple(events),
            evaluated_at=evaluated_at,
            classification_records=classification_records,
            confirmed_swings=confirmed_swings,
            excluded_swings=excluded_swings,
        )


__all__ = ["H1MarketStructureEngine", "STRUCTURE_VERSION"]
