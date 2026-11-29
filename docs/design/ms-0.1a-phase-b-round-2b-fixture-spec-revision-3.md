# MS-0.1A Phase B Round 2B — Fixture Specification

**Revision:** 3  
**Status:** Approved; frozen as the Revision 3 baseline, subject to the expressly approved Revision 3.1 amendment.  
**Date:** 2026-11-29  
**Authority:** Frozen Phase B design in PR #58; canonical MS-0.1A specification; Amendments 07 and 08.  
**Scope:** The eleven Round 2B fixtures, their construction method, the defect or regression each covers, and expected post-fix outcomes.

This is a separate fixture specification. It does not amend the frozen Phase B design, the canonical market-structure specification, or Amendments 07/08. It does not authorize engine changes, test-code changes, or Round 2B implementation.

## Revision 3 changes

Every fixture now declares one of two methods:

- **End-to-end candles:** chronological H1 candles are passed through the actual candidate-identification and confirmation lifecycle.
- **Admission-layer chronology:** explicit `_Confirmed` records are passed through the actual admission/replay layer. This is allowed only where the required confirmation-time ordering cannot be produced by one chronological H1 candle series under the current confirmation lifecycle.

F-6 uses admission-layer chronology because its `timestamp_open` / `confirmed_at` inversion cannot be generated end-to-end by the current single-active-candidate/single-opposing-candidate lifecycle.

F-9 also uses admission-layer chronology. This follows from Amendment 07 §A: a support swing must have `confirmed_at` strictly between the same-kind reference and the candidate. For a candidate to move from unresolved to admitted after new support becomes admitted, that support must already lie inside the candidate's earlier confirmation-time interval. Under the current chronological confirmation lifecycle, later-confirmed evidence cannot be inserted into that earlier interval. If the support is confirmed before the candidate, it is available when the candidate is evaluated; if confirmed after the candidate, it is ineligible. F-9 therefore needs an explicit ordering fixture rather than a purported end-to-end candle sequence.

The other nine fixtures remain end-to-end candle fixtures.

---

## 1. Fixture families and methods

| ID | Fixture | Type | Method | Frozen-design / amendment reference |
|---|---|---|---|---|
| F-1 | Valid UPTREND invalidation sequence | Defect-exposing | End-to-end candles | Design: “Valid UPTREND invalidation sequence” |
| F-2 | Valid DOWNTREND invalidation sequence | Defect-exposing | End-to-end candles | Design: “Valid DOWNTREND invalidation sequence” |
| F-3 | Wick-only non-invalidation | Regression guard | End-to-end candles | Design: “Wick-only non-invalidation variant” |
| F-4 | Same-close confirmation and invalidation | Defect-exposing | End-to-end candles | Design §D4–D5; Amendment 08 §D4–D5 |
| F-5 | Swing confirmed after boundary, originating before it | Defect-exposing | End-to-end candles | Design §E2–E3; Amendment 08 §E |
| F-6 | Divergent `timestamp_open` vs `confirmed_at` ordering (R2B-16) | Defect-exposing | **Admission-layer chronology** | Design 2026-11-01 known-defect entry; audit §7 |
| F-7 | Replacement-episode bootstrap and independent regime establishment | Defect-exposing | End-to-end candles | Design §F1–F3; Amendment 08 §F |
| F-8 | Repeated invalidation | Defect-exposing | End-to-end candles | Design §G; Amendment 08 §G |
| F-9 | Reconsidered-admitted | Defect-exposing | **Admission-layer chronology** | Design: “Reconsidered-admitted”; §5.3; Amendment 07 §A; Amendment 08 §D–H |
| F-10 | Unresolved-at-close | Defect-exposing | End-to-end candles | Design: “Unresolved-at-close”; §5.3, §10 |
| F-11 | Excluded-not-reinstated | Regression guard | End-to-end candles | Design: “Excluded-not-reinstated”; §5.3 |

**F-11 classification.** F-11 remains a regression guard. The pre-Round-2B implementation has no episode/reconsideration path capable of reinstating an excluded swing. It does not expose a pre-fix defect; it guards against a Round 2B regression in which reconsideration is applied to excluded swings. It must pass both pre-fix and post-fix.

---

## 2. Common fixture construction rules

These rules apply unless a fixture explicitly overrides them.

**R-1 — Candle source.** End-to-end fixtures use explicit H1 candles. No fixture depends on EUR/USD CSVs in `data/replay/eurusd/`; those are for the Priority 3 workflow replay. Fixture candles are small, fixed, literal data in the eventual test module.

**R-2 — Timestamp base.** End-to-end fixtures use a fixed synthetic date (`2020-01-06`, a Monday) and integer-hour offsets. No fixture depends on real market hours, weekends, or session policy.

**R-3 — Explicit confirmation time.** Every `_Confirmed` constructed in an admission-layer fixture must set `confirmed_at` explicitly. The implicit helper pattern that derives `confirmed_at` from the originating candle's own close is prohibited.

Each admission-layer record must identify:
- its originating candidate candle;
- its left, middle, and right H1 candles, sufficient to establish a valid three-candle candidate;
- the opposing-candidate and breaking-close evidence required by `_confirm_candidates()`;
- an explicit `confirmed_at` equal to the close timestamp of a completed candle that could have confirmed that candidate under the engine's confirmation rule.

An admission-layer record is invalid if its `confirmed_at` precedes the close of the right-hand candle needed to establish its three-candle candidate. It must not use reversed or overlapping candle intervals, non-timezone-aware timestamps, or a confirmation timestamp the confirmation rule could never produce.

**R-4 — Method is part of the fixture.** Every fixture states its method in the summary table and fixture heading. The method may not be changed silently during implementation.

**R-5 — Defect-exposure claim.** Each defect-exposing fixture states the pre-Round-2B behaviour it is expected to expose and the post-fix behaviour it requires. A fixture whose pre-fix and post-fix outcomes are identical is a regression guard, not a defect-exposing fixture.

**R-6 — Chronological candle construction.** End-to-end fixtures construct candles in chronological order. A fixture may not construct a candle whose timestamp is earlier than a previously constructed candle in the same series.

**R-7 — Invalidation count.** F-1 through F-7 and F-9 through F-11 exercise exactly one invalidation boundary. F-8 is the only fixture exercising more than one.

**R-8 — Admission-layer scope.** F-6 and F-9 may construct `_Confirmed` records directly and invoke the actual admission/replay layer. They must not bypass the code under test by constructing expected `_AdmissionLedger` or `_AdmissionResult` objects directly. Their purpose is to test ordering and admission semantics with individually valid confirmation records, not to claim that the pair of records can arise from one chronological candle stream.

**R-9 — Record-level validity.** For F-6 and F-9, every `_Confirmed` record must be individually compatible with the confirmation rule and retain traceable originating-candle and confirmation-time evidence. The only intentionally non-end-to-end property is the cross-record ordering inversion required by the test.

---

## 3. Fixture specifications

The fixture descriptions fix the required sequence and expected behaviour, not arbitrary OHLC values. Exact values are chosen during fixture construction and reviewed before implementation.

### F-1 — Valid UPTREND invalidation sequence

**Type:** Defect-exposing.  
**Method:** End-to-end candles.  
**Candles:** H1 only. Establish a valid UPTREND, admit at least one HIGH and one LOW, then produce a completed close below the controlling LOW on which the episode relies.  
**Confirmation structure:** The breaking candle is completed. Any swing confirmed at that close has `confirmed_at` equal to the breaking candle's `timestamp_close`.

**Defect exposed:** The pre-Round-2B whole-history admission/classification path can allow a swing confirmed at the invalidation close to affect the structural state used to decide that same invalidation. Construct the fixture so this changes an observable pre-fix outcome.

**Post-fix expected:**
- Invalidation is decided against the episode's pre-close state.
- The replacement episode starts strictly after the invalidation confirmation timestamp.
- A swing confirmed at the breaking close is assigned to the closing episode as audit-only, if applicable.
- It is not admitted into either episode's active structural sequence.

A fixture that changes only bookkeeping but leaves the invalidation decision identical does not expose the intended defect and must be revised.

### F-2 — Valid DOWNTREND invalidation sequence

**Type:** Defect-exposing.  
**Method:** End-to-end candles.  
**Candles:** H1 only. Mirror the structural purpose of F-1 for a valid DOWNTREND: establish the regime, admit the required meaningful swings, then produce a completed close above the controlling HIGH.

**Defect exposed:** The same pre-close ordering defect as F-1, tested independently in the bearish direction.

**Post-fix expected:**
- Invalidation is decided against pre-close DOWNTREND state.
- The replacement episode starts strictly after the invalidation confirmation timestamp.
- Same-close confirmations are audit-only and cannot affect the invalidation decision or become active evidence in the replacement episode.

F-2 must be constructed independently, not merely by mechanically sign-flipping F-1's values.

### F-3 — Wick-only non-invalidation

**Type:** Regression guard.  
**Method:** End-to-end candles.  
**Candles:** H1 only. A wick penetrates the controlling level, but the completed candle close does not invalidate it.

**Defect exposed:** None against pre-Round-2B. The existing close-based rule already rejects wick-only invalidation. This fixture guards against a Round 2B change that accidentally treats a wick as an invalidation.

**Post-fix expected:**
- No invalidation occurs.
- No replacement episode is created.
- The established regime remains governed by the close-based rule.
- Behaviour is identical pre-fix and post-fix.

### F-4 — Same-close confirmation and invalidation

**Type:** Defect-exposing.  
**Method:** End-to-end candles.  
**Candles:** H1 only. The breaking candle both (a) invalidates the controlling level by its close and (b) is the candle whose close confirms a swing.

**Confirmation structure:** The confirming swing's `confirmed_at` is exactly the breaking candle's `timestamp_close`.

**Defect exposed:** The pre-Round-2B whole-history path can admit the same-close confirmation before evaluating invalidation. Amendment 08 requires invalidation to use pre-close episode state and requires the same-close confirmation to be assigned to the closing episode as audit-only.

**Post-fix expected:**
- The closing episode's `assigned_at_close` ledger field contains the same-close `_Confirmed`.
- The record is not in the closing episode's active `admitted` collection.
- It is not in the replacement episode's active `admitted` collection.
- The invalidation decision is identical to the decision made against pre-close state without the same-close confirmation influencing it.

The final assertion is essential: this fixture tests ordering, not merely the existence of an audit field.

### F-5 — Swing confirmed after boundary, originating before it

**Type:** Defect-exposing.  
**Method:** End-to-end candles.  
**Candles:** H1 only. A swing's originating middle candle belongs to the history before the invalidation boundary, but its confirmation close occurs after that boundary.

**Confirmation structure:** `timestamp_open < episode boundary < confirmed_at`.

**Defect exposed:** Pre-Round-2B processing by originating timestamp can make the swing available to the closing episode before the candle that confirms it. Amendment 08 makes episode membership depend on `confirmed_at`.

**Post-fix expected:**
- The swing is not admitted, unresolved, or assigned-at-close in Episode A.
- It is considered only in the episode whose boundary rules admit its confirmation time (Episode B in this fixture).
- Its Episode B outcome follows the ordinary admission rules; this fixture does not prescribe whether it is admitted, unresolved, or excluded beyond its exclusion from Episode A.

### F-6 — Divergent `timestamp_open` vs `confirmed_at` ordering (R2B-16)

**Type:** Defect-exposing.  
**Method:** **Admission-layer chronology.**

**Required records:** Two `_Confirmed` records, S1 and S2, with:
- `S1.swing.timestamp_open < S2.swing.timestamp_open`;
- `S1.confirmed_at > S2.confirmed_at`.

Choose candidate kinds, source zones, same-kind reference(s), and eligible supporting evidence so that processing by `timestamp_open` versus `confirmed_at` changes an observable result: admission, supporting-swing selection, or classification. A mere difference in list order is insufficient.

**Why end-to-end candles are not permitted:** The current `_confirm_candidates()` lifecycle maintains one active candidate and one opposing candidate. When a swing is confirmed, both are cleared. For a chronological H1 candle sequence, a later-origin candidate cannot independently overtake an earlier active candidate in the confirmed output: same-kind candidates replace the active candidate, while an opposite-kind candidate becomes the opposing candidate rather than a second active confirmation. The resulting confirmed swings preserve originating-candidate order and confirmation order. The required inversion cannot be produced by a valid single chronological H1 candle series under this lifecycle.

**Admission-layer validity constraints:**
- Each `_Confirmed` must be individually realizable under the actual confirmation rule from a valid H1 candle sequence.
- Each record must retain its originating candidate candle and an explicit `confirmed_at`.
- `confirmed_at` must be later than the close of the right-hand candle required to establish the candidate.
- `confirmed_at` must be the close of a completed candle that could break the relevant opposing extreme.
- No malformed or overlapping candle intervals may be used.
- The fixture must not construct `_AdmissionLedger` or `_AdmissionResult` directly.

The pair is intentionally not claimed to be jointly generatable from one chronological H1 candle stream. The method is declared openly so the fixture does not misrepresent what it proves.

**Defect exposed:** A path that orders internal structural processing by `timestamp_open` rather than `confirmed_at` processes S1 before S2, contrary to the frozen confirmation-time ordering.

**Post-fix expected:** The admission/replay layer processes S2 before S1. The observable admission/classification/support result matches confirmation-time order. If pre-fix and post-fix outcomes are identical, the fixture does not expose R2B-16 and must be redesigned.

### F-7 — Replacement-episode bootstrap and independent regime establishment

**Type:** Defect-exposing.  
**Method:** End-to-end candles.  
**Candles:** H1 only. Establish UPTREND, invalidate it, then provide post-invalidation evidence sufficient to establish DOWNTREND (or a separately specified valid RANGE) using only the replacement episode's evidence.

**Confirmation structure:** At least one confirmation is strictly after the boundary. F-4 separately covers same-close assignment; F-7's primary contrast is prior-episode versus strictly post-boundary evidence.

**Defect exposed:** The pre-Round-2B whole-history path can allow pre-boundary swings to influence classification and establishment after invalidation. The frozen contract requires an independent replacement episode.

**Post-fix expected:**
- The replacement episode has its own real `episode_start` value, not `None`.
- Its first confirmed HIGH and first confirmed LOW are treated as its own Phase 1 bootstrap observations.
- Prior-episode swings remain historical/auditable but cannot serve as same-kind references, opposite-kind support, or regime-establishment evidence in the replacement episode.
- Any replacement regime is established solely from admitted evidence in the replacement episode.

### F-8 — Repeated invalidation

**Type:** Defect-exposing.  
**Method:** End-to-end candles.  
**Candles:** H1 only. Establish at least three distinct episodes, for example UPTREND → invalidation → DOWNTREND → invalidation → replacement episode.

**Confirmation structure:** Each invalidation boundary has its own controlling level and completed breaking candle. Confirmation timing is determined by the actual engine from the chronological candle sequence.

**Defect exposed:** The pre-Round-2B engine has no episode-local replay model and cannot represent repeated invalidation as a sequence of independent structural episodes.

**Post-fix expected:**
- At least three episodes have distinct `episode_start` values.
- Each episode has its own local admitted, unresolved, and excluded records.
- No swing is admitted into more than one episode.
- Prior-episode evidence does not contaminate later episode references, supporting evidence, bootstrap, or regime establishment.
- Replay output is deterministic for the same eligible candle sequence and cutoff.

### F-9 — Reconsidered-admitted

**Type:** Defect-exposing.  
**Method:** **Admission-layer chronology.**

**Required scenario:** A candidate swing C is initially unresolved. A supporting opposite-kind swing X, which satisfies Amendment 07's strict interval relative to C's same-kind reference R and C, becomes admitted through the replay's reconsideration mechanism. Admission of X then changes C's final outcome to admitted.

**Why end-to-end candles are not sufficient:** Amendment 07 §A requires:
`R.confirmed_at < X.confirmed_at < C.confirmed_at`.

For C to be unresolved first and then admitted because X becomes available as admitted support, X must become admitted after C's initial evaluation while still having a `confirmed_at` strictly earlier than C. Under the existing one-active-candidate/one-opposing-candidate confirmation lifecycle, chronological H1 candles cannot produce that later-origin/earlier-confirmed ordering. If X is confirmed in the ordinary chronological stream before C, its admission outcome and eligible supporting evidence are available before C is evaluated. If X is confirmed after C, it violates the strict upper bound and cannot support C. A finite supporting-evidence chain does not remove this constraint: each support's own eligible support must also be confirmed strictly before that support.

Therefore, the late-admitted support needed to demonstrate F-9 cannot be represented honestly as a single chronological end-to-end candle sequence under the current confirmation lifecycle. The fixture uses admission-layer chronology for this specific ordering condition.

**Admission-layer validity constraints:**
- Every `_Confirmed` record must be individually valid under the confirmation rule and carry explicit originating-candle and confirmation-time evidence.
- X must satisfy the strict Amendment 07 interval relative to R and C.
- The record set must make the ordering inversion explicit; it must not use malformed candle intervals or impossible individual confirmation records.
- The fixture must call the actual admission/replay layer, not construct expected ledger output directly.

**Defect exposed:** The pre-Round-2B ordering path can process C before later-origin X, leaving C unresolved and then requiring reconsideration when X is admitted. The frozen replay contract must preserve confirmation-time ordering and bounded reconsideration; it must not silently treat later-confirmed evidence as support.

**Post-fix expected:**
- C's final state is consistent with confirmation-time-ordered evidence and Amendment 07's strict support interval.
- The replay ledger records reconsideration only if the actual ordered replay reaches a state that triggers a pass under §5.3. The fixture must not hard-code a reconsideration event merely because legacy origin-time ordering would have produced one.
- Each unresolved swing is reconsidered at most once per pass, in chronological order.
- Outcomes within a pass do not recursively trigger another pass.
- Excluded swings are never reinstated.

**Review caveat:** F-9 is an admission-layer chronology construction, not an end-to-end market-history example. The fixture author must verify that the supplied records produce the asserted result through the actual `_replay` / `_admit_one` implementation. Reviewers can independently check record-level confirmation validity, the strict support interval, and the frozen ordering contract; they should not be asked to infer a single candle series the current confirmation lifecycle cannot generate.

### F-10 — Unresolved-at-close

**Type:** Defect-exposing.  
**Method:** End-to-end candles.  
**Candles:** H1 only. A swing remains unresolved within Episode A, and the episode closes by invalidation before evidence that could resolve it is confirmed within Episode A.

**Confirmation structure:** No resolving evidence is confirmed before the boundary.

**Defect exposed:** The pre-Round-2B whole-history model does not represent a swing as unresolved at the point an episode closes. It cannot preserve the episode-local terminal snapshot required by the frozen design.

**Post-fix expected:**
- At Episode A's close, the swing appears in Episode A's `unresolved` collection and is represented as unresolved-at-close in the episode ledger.
- It is not copied into Episode B's `unresolved` collection.
- This fixture does not decide whether any distinct later swing in Episode B may be reconsidered.

### F-11 — Excluded-not-reinstated

**Type:** Regression guard.  
**Method:** End-to-end candles.  
**Candles:** H1 only. A swing is excluded within an episode. Later evidence in the same episode would tempt a naive reconsideration implementation to reinstate it.

**Confirmation structure:** The later evidence is confirmed strictly within the same episode.

**Defect exposed:** None against pre-Round-2B. The existing single-pass path has no reconsideration mechanism that can reinstate the excluded swing. F-11 guards against a Round 2B regression in which reconsideration is applied to excluded swings.

**Post-fix expected:**
- The swing remains excluded.
- It is not added to the admitted collection during later reconsideration.
- The ledger records no reinstatement.
- Behaviour remains unchanged pre-fix and post-fix.

---

## 4. `check_fixtures_r2b.py` validation contract

The validation script is a later implementation artifact, not part of this document-only Revision 3 deliverable.

For each fixture, the script must:

1. Read the fixture's declared method.
2. For **end-to-end candles**, construct the literal chronological candle sequence and run the actual public engine evaluation path.
3. For **admission-layer chronology**, construct explicit, individually valid `_Confirmed` records and call the actual admission/replay layer. It must not bypass the code under test by constructing expected `_AdmissionLedger` or `_AdmissionResult` objects.
4. Run against the pre-Round-2B engine and assert the declared pre-fix characterization outcome.
5. Run against the post-fix engine and assert the declared post-fix outcome.
6. Report method, pre-fix result, post-fix result, and pass/fail separately for every fixture.

The pre-fix run is a **characterization test**, not an acceptance test. For defect-exposing fixtures, it confirms the defect is present. For regression guards, it confirms unchanged behaviour. The post-fix run must show defect-exposing fixtures changing to the required result and regression guards remaining unchanged.

The script must not claim that F-6 or F-9 are end-to-end candle tests. Its output must preserve their admission-layer method labels.

---

## 5. Open items deferred to fixture construction and review

These items are not silently decided by Revision 3:

- **OHLC values:** Exact H1 candle values are chosen during fixture construction and reviewed before implementation. This specification fixes structural sequences and expected behaviour, not arbitrary numeric values.
- **Admission-layer record values:** F-6 and F-9 require explicit `_Confirmed` records. Candidate candles, right-hand candles, opposing candidates, breaking candles, and `confirmed_at` values must be supplied and reviewed as evidence for each record.
- **Helper shape:** The helper that constructs explicit `_Confirmed` records is a code artifact for the later fixture-building step.
- **F-9 replay assertion:** The fixture author must verify the precise ledger outcome against the implementation. It must not assert a reconsideration event if corrected confirmation-time replay processes support before the candidate and therefore does not need a reconsideration pass.
- **F-11 classification:** Revision 3 retains F-11 as a regression guard.
- **Design-document hygiene:** Older header/reference metadata in the Phase B design document may be corrected separately if required. This fixture specification does not amend that design document.

---

## 6. What this specification does not do

- It does not modify the frozen Phase B design document.
- It does not modify the canonical MS-0.1A specification or Amendments 07/08.
- It does not modify the engine.
- It does not modify tests or add fixture code.
- It does not write `check_fixtures_r2b.py`.
- It does not decide deferred OHLC values.
- It does not implement Round 2B.
- It does not claim F-6 or F-9 can be generated from one chronological H1 candle series.

It is a reviewable Revision 3 fixture contract only.

---

## 7. Review checklist

For each fixture, review:

1. Is the declared method correct and justified?
2. For end-to-end fixtures, is the candle-sequence description sufficient to construct a valid chronological H1 sequence?
3. For F-6 and F-9, is every `_Confirmed` record individually valid under the actual confirmation rule, with explicit and traceable `confirmed_at`?
4. Does each defect-exposing fixture produce a different observable pre-fix and post-fix outcome?
5. Does each regression guard remain unchanged?
6. Is each expected post-fix outcome consistent with the frozen design and Amendments 07/08?
7. For F-9, does the actual admission/replay implementation produce the expected final outcome without asserting an unsupported reconsideration event?

**Approval record (2026-11-29):** Revision 3 is approved. It remains in force except where the approved Revision 3.1 amendment expressly replaces or clarifies it. Revision 3 plus Revision 3.1 constitutes the approved fixture-specification contract. No engine or test changes are authorized by this document.

---

## Supersession note — Revision 3.2

**Added 2026-11-29.** The original F-1 and F-2 wording above is retained as part of the historical Revision 3 record. The F-1 and F-2 confirmation-structure, defect-description, and post-fix provisions identified in the [Revision 3.2 amendment](ms-0.1a-phase-b-round-2b-fixture-spec-amendment-3-2.md) are superseded by that amendment. Revision 3.1 remains in force for F-9 and F-11. The operative fixture contract is Revision 3 together with the scoped Revision 3.1 and Revision 3.2 amendments.
