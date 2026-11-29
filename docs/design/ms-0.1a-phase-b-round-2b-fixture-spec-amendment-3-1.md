# MS-0.1A Phase B Round 2B — Fixture Specification
## Revision 3.1 Amendment

**Status:** Approved; frozen amendment to the approved Revision 3 fixture specification.  
**Date:** 2026-11-29  
**Authority:** Approved Revision 3 fixture specification; frozen Phase B design in PR #58; canonical MS-0.1A specification; Amendments 07 and 08.  
**Scope:** F-9 classification, name and expected behaviour; F-11 post-fix expected behaviour; corresponding validation and review-checklist wording.

This is a document-only amendment. It does not replace Revision 3 or rewrite unchanged sections. All Revision 3 provisions remain in force except where this amendment expressly replaces or clarifies them.

No engine changes, test-code changes, fixture construction, or Round 2B implementation are authorised by this amendment.

## 1. F-9 classification and fixture inventory

Replace the F-9 row in the Revision 3 fixture inventory with:

| ID | Fixture | Type | Method | Frozen-design / amendment reference |
|---|---|---|---|---|
| F-9 | Admitted-under-corrected-ordering | Post-fix acceptance only | Admission-layer chronology | Original design item: “Reconsidered-admitted”; §5.3; Amendment 07 §A; Amendment 08 §D–H |

### F-9 reclassification rationale

The original F-9 requirement was classified as defect-exposing and required a pre-fix transition:

`C unresolved → reconsidered → admitted`

The pinned pre-Round-2B implementation does not contain a reconsideration pass. It therefore cannot produce that transition.

There is also a confirmation-time constraint. Amendment 07 requires supporting evidence X to satisfy:

`R.confirmed_at < X.confirmed_at < C.confirmed_at`

Under the current chronological confirmation lifecycle, when X is eligible to support C, X is processed before C. The corrected replay can therefore admit C directly when it is evaluated.

F-9 is consequently reclassified as a post-fix acceptance fixture only. Its purpose is to verify that confirmation-time ordering makes the supporting evidence available before C is evaluated and that C is admitted directly.

F-9 no longer asserts that the pre-fix implementation performs a reconsideration transition.

### Construction method preservation

F-9 remains an admission-layer chronology fixture. Its method is not changed.

The other ten fixture classifications and all eleven construction-method declarations remain unchanged:

| ID | Fixture method |
|---|---|
| F-1 | End-to-end candles |
| F-2 | End-to-end candles |
| F-3 | End-to-end candles |
| F-4 | End-to-end candles |
| F-5 | End-to-end candles |
| F-6 | Admission-layer chronology |
| F-7 | End-to-end candles |
| F-8 | End-to-end candles |
| F-9 | Admission-layer chronology |
| F-10 | End-to-end candles |
| F-11 | End-to-end candles |

## 2. Replacement F-9 fixture specification

Replace the existing F-9 — Reconsidered-admitted section in Revision 3 with the following.

### F-9 — Admitted-under-corrected-ordering

**Type:** Post-fix acceptance only.  
**Method:** Admission-layer chronology.

**Required records:** Construct a same-kind reference swing R, a supporting opposite-kind swing X, and candidate swing C such that:

`R.confirmed_at < X.confirmed_at < C.confirmed_at`

The records must be individually valid under the confirmation rule and must retain explicit originating-candle and confirmation-time evidence.

**Required post-fix behaviour:**

1. The corrected replay processes records in `confirmed_at` order.
2. X is processed before C.
3. X is admitted under the applicable admission rules.
4. X is available as eligible supporting evidence when C is evaluated.
5. C is admitted directly on its evaluation under the corrected ordering.

**Expected post-fix outcome:** C is in the admitted collection after its first evaluation under confirmation-time ordering.

**Reconsideration:** F-9 does not assert a reconsideration event. It does not require or expect C to pass through an unresolved-to-reconsidered-to-admitted transition.

**Pre-fix execution:** A pre-fix run is not required for F-9. The fixture is not a pre-fix characterization test and must not be reported as one.

**Admission-layer validity constraints:**

- Every `_Confirmed` record must be individually valid under the actual confirmation rule.
- Each record must retain its originating candidate candle and explicit `confirmed_at`.
- `confirmed_at` must be later than the close of the right-hand candle required to establish the candidate.
- X must satisfy the strict Amendment 07 interval relative to R and C.
- The fixture must use the actual admission/replay implementation.
- It must not construct expected `_AdmissionLedger` or `_AdmissionResult` objects directly.
- It must not use malformed or overlapping candle intervals or impossible individual confirmation records.

**Disposition:** If the supplied records do not produce direct admission of C under the actual post-fix implementation, stop and report the trace for review. Do not silently change the expected outcome or reintroduce a reconsideration assertion.

## 3. Replacement F-11 post-fix expected outcome

Retain F-11's existing classification:

- **Type:** Regression guard.
- **Method:** End-to-end candles.

Retain its existing purpose: an excluded swing must not be reinstated by a later reconsideration pass.

Replace its Post-fix expected list with:

### Post-fix expected

1. A reconsideration pass runs under the frozen §5.3 rules.
2. The pass processes the unresolved swing included in the fixture.
3. The excluded swing remains excluded.
4. The excluded swing is not added to the admitted collection during the reconsideration pass.
5. The ledger records the reconsideration pass.
6. The ledger does not record reinstatement of the excluded swing.

The fixture must distinguish the unresolved swing being processed from the separate excluded swing whose status must be preserved.

### F-11 classification clarification

F-11 remains a regression guard for its original invariant: excluded swings must not be reinstated.

The post-fix reconsideration-pass assertions additionally verify that the new reconsideration mechanism operates without violating that invariant.

The pre-fix run continues to verify that the excluded swing is not admitted. It does not require a reconsideration-pass event, because the pre-Round-2B implementation has no reconsideration mechanism.

The post-fix run must verify both that a reconsideration pass occurs and that the excluded swing remains excluded.

## 4. Replacement validation-contract provisions

Retain the existing `check_fixtures_r2b.py` validation contract, with these F-9 and F-11 exceptions.

### F-9 validation

- Run F-9 against the post-fix engine only.
- Do not require a pre-fix characterization result.
- Assert that X is processed before C under `confirmed_at` ordering.
- Assert that C is admitted directly under the corrected ordering.
- Do not assert a reconsideration event.

### F-11 validation

**Pre-fix characterization:**

- Verify that the excluded swing is not admitted.
- Do not require a reconsideration-pass event.

**Post-fix acceptance:**

- Verify that a reconsideration pass runs.
- Verify that the unresolved swing is processed.
- Verify that the excluded swing remains excluded and is not reinstated.
- Verify that the ledger records the reconsideration pass.

### Reporting

The validation output must distinguish:

- defect-exposing pre-fix characterization;
- post-fix acceptance;
- regression-guard assertions;
- post-fix acceptance-only fixtures.

F-9 must be labelled post-fix acceptance only. It must not be represented as a fixture that passed pre-fix characterization.

F-11 must remain labelled regression guard, with its post-fix reconsideration-pass assertions reported separately from its excluded-not-reinstated invariant.

## 5. Replacement open-item provision for F-9

Replace the existing F-9 replay-assertion item in Revision 3's open-items section with:

> F-9 post-fix acceptance: Verify that the actual confirmation-time-ordered replay processes X before C, admits X under the applicable rules, and admits C directly on its evaluation. No pre-fix run is required, and no reconsideration event is asserted. If the actual implementation does not produce this result, stop and return the trace for review rather than changing the expected outcome during construction.

All other Revision 3 open items remain unchanged, including the construction-time verification obligations for F-6 and F-10.

## 6. Review checklist

Retain the Revision 3 review checklist, with item 7 replaced by:

> For F-9, does the post-fix admission/replay implementation process X before C under confirmation-time ordering and admit C directly, without asserting a reconsideration event?

All other checklist items remain unchanged.

## 7. Change-control statement

Revision 3.1 changes only:

- F-9's classification from defect-exposing to post-fix acceptance only.
- F-9's name from “Reconsidered-admitted” to “Admitted-under-corrected-ordering”.
- F-9's expected behaviour and validation requirements.
- F-11's post-fix expected outcome to include reconsideration-pass processing and ledger assertions while preserving the excluded-not-reinstated invariant.

The existing fixture inventory, construction-method declarations, common construction rules, F-1 through F-8 and F-10 specifications, and unchanged review-checklist items remain as approved in Revision 3.

This amendment does not modify the frozen Phase B design, the canonical MS-0.1A specification, Amendments 07/08, the engine, or test code.

**Approval record (2026-11-29):** Revision 3.1 is approved and frozen as the amendment to Revision 3. Revision 3 plus Revision 3.1 is the approved fixture-specification contract. No fixture construction or implementation is authorized by these documents until the separate fixture-construction step begins under this approved contract.
