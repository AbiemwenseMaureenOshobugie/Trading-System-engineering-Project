# MS-0.1A Phase B Round 2B — Fixture Specification
## Revision 3.3 Amendment

**Status:** Approved document-only amendment.  
**Date:** 2026-11-29  
**Authority:** Approved Revision 3 fixture specification; approved Revision 3.1 and Revision 3.2 amendments; frozen Phase B design in PR #58; canonical MS-0.1A specification; Amendments 07 and 08.  
**Scope:** Clarify the F-1 construction hint only.

This amendment changes no fixture purpose, method, expected behaviour, implementation requirement, or other fixture provision. Revision 3 remains the historical baseline. Revisions 3.1 and 3.2 remain in force without change except for the single F-1 hint expressly superseded below.

---

## 1. F-1 — Replace the illustrative construction hint

### Exact Revision 3.2 wording superseded

In Revision 3.2, §1, the paragraph beginning **“Illustrative construction hint — not a mandatory fixture design”** is superseded in full.

### Corrected F-1 construction conditions

F-1 remains a distinct, defect-exposing, end-to-end H1 candle fixture. Its purpose is to expose an observable difference in the invalidation decision between the pre-Round-2B origin-time/whole-history behaviour and the corrected confirmation-time/chronological-episode behaviour.

Let:

- `L_old` be the previously admitted controlling LOW in the established UPTREND episode;
- `L_new` be a later-origin LOW candidate that is confirmed and admitted as a higher low (HL);
- `B` be the completed H1 invalidation-boundary candle, with `B.close` denoting its closing price and `B.timestamp_close` its boundary timestamp.

The construction must satisfy **all** of the following:

1. **Timestamp ordering:**  
   `L_old.origin < L_new.origin < B.timestamp_close < L_new.confirmed_at`.  
   Thus, `L_new` originates after `L_old` and before the boundary, but becomes confirmed strictly after the boundary.

2. **Strict price ordering:**  
   `L_old.price < B.close < L_new.price`.  
   The boundary close is strictly above the old controlling LOW and strictly below the later HL's price.

3. **Admissible HL support:**  
   `L_new` must be classified as `HL` relative to `L_old`. Its selected supporting HIGH must itself be admitted before `L_new` is confirmed and must classify as `HH` when `L_new` is classified. The resulting admission pair is `(HL, HH)`, which Amendment 07 permits. An `(LL, HH)` construction does not satisfy this condition.

4. **No earlier invalidation of the old controlling LOW:**  
   No completed H1 candle close after `L_old` becomes controlling and before `B` may close below `L_old.price`. The boundary candle at `B` must be the first close in the fixture that tests the stated divergence.

### Required observable divergence

Given those conditions:

- **Pre-Round-2B:** Whole-history admission can include `L_new`; its later origin allows it to become the selected controlling HL. Because `L_new.origin < B.timestamp_close`, the pre-fix invalidation scan evaluates `B` against `L_new`. Since `B.close < L_new.price`, the pre-fix path invalidates at `B`.
- **Corrected chronological replay:** At `B`, `L_new.confirmed_at > B.timestamp_close`, so `L_new` is not yet available to the pre-close episode state. `L_old` remains controlling. Since `B.close > L_old.price`, `B` does not invalidate the established UPTREND and no replacement episode is created at `B`.

The fixture must demonstrate this difference through the actual end-to-end H1 candle path and the resulting invalidation outcome. A difference limited to admission bookkeeping is insufficient.

### Explicit separation from other fixtures

F-1 remains separate and must not be merged into or reclassified as:

- **F-4:** same-close confirmation, where `confirmed_at == B.timestamp_close`, including `assigned_at_close` handling.
- **F-5:** episode membership for a swing whose originating candle precedes the boundary while its confirmation occurs after it.

F-1 specifically tests whether later-confirmed, earlier-origin evidence changes the **invalidation outcome at B** under the pre-fix whole-history path. Its strictly-later confirmation condition excludes F-4's same-close case; its required observable invalidation divergence distinguishes it from F-5's episode-membership assertion.

---

## 2. Change control

This amendment supersedes only the F-1 illustrative construction hint identified in §1. It does not change the F-1 fixture purpose, defect-exposing classification, end-to-end method, expected post-fix behaviour, explicit exclusions, or any other Revision 3 / Revision 3.1 / Revision 3.2 provision.

No F-1 candle values, code changes, or test changes are authorized by this document. Fixture construction remains deferred until this amendment is reviewed and merged.

**Review status:** Proposed Revision 3.3; awaiting approval.
