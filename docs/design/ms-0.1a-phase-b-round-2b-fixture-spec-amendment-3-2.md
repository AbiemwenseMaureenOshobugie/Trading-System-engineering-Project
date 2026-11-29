# MS-0.1A Phase B Round 2B — Fixture Specification
## Revision 3.2 Amendment

**Status:** Approved amendment to the frozen Revision 3 fixture specification.  
**Date:** 2026-11-29  
**Authority:** Approved Revision 3 fixture specification; approved Revision 3.1 amendment; frozen Phase B design in PR #58; canonical MS-0.1A specification; Amendments 07 and 08.  
**Scope:** Correct the F-1 and F-2 confirmation-time construction and expected-behaviour provisions only.

This is a document-only amendment. Revision 3 remains intact as the historical baseline. Revision 3.1 remains in force without change. All Revision 3 provisions remain operative except the exact F-1 and F-2 passages expressly superseded below.

This amendment does not change the fixture inventory, fixture methods, the Phase B design, the canonical MS-0.1A specification, Amendments 07/08, engine code, test code, or the requirements for F-3 through F-11. It does not authorize fixture construction until the documentation correction is merged.

---

## 1. F-1 — Valid UPTREND invalidation sequence

### Exact Revision 3 wording superseded

In Revision 3, §3, F-1, this confirmation-structure sentence is superseded:

> The breaking candle is completed. Any swing confirmed at that close has `confirmed_at` equal to the breaking candle's `timestamp_close`.

The following F-1 post-fix expectation is also superseded:

> A swing confirmed at the breaking close is assigned to the closing episode as audit-only, if applicable.

The F-1 defect statement is superseded only to the extent that it describes the defect as depending on a swing confirmed at the invalidation close.

### Corrected requirements

F-1 remains a defect-exposing, end-to-end H1 candle fixture for the bullish invalidation path.

1. Establish a valid UPTREND and the controlling LOW on which the episode relies.
2. Construct a completed H1 invalidation-boundary candle and identify its close timestamp as boundary (B).
3. The invalidation decision must be evaluated using the episode state available strictly before (B). A swing whose `confirmed_at` is later than (B) must not influence the state used to decide invalidation at (B), even if its originating candidate candle is earlier than (B).
4. The fixture must expose an observable difference between the pre-Round-2B origin-time/whole-history behaviour and the corrected confirmation-time/episode behaviour. A difference limited to bookkeeping is insufficient.
5. The post-fix assertion must state the actual invalidation outcome produced from the pre-boundary episode state. If that state does not establish invalidation, no replacement episode is created at (B). If it does establish invalidation, the replacement episode starts strictly after (B).
6. Any swing confirmed after (B) is considered only under the applicable post-boundary episode rules. It is not retroactively available to the invalidation decision at (B).

**Illustrative construction hint — not a mandatory fixture design:** F-1 may use a later-origin, later-confirmed higher low (HL): its origin is later than the prior meaningful low, but its confirmation occurs strictly after (B). For example, the boundary close may lie below that HL's price while remaining above the previously confirmed controlling LOW. A pre-fix path that admits by origin time may let the later-confirmed HL affect the boundary decision; the corrected path must not. This example illustrates the timing distinction only. The fixture author is not required to use this exact HL construction or exact price relationship, provided the end-to-end candles are individually valid and expose the required observable pre-fix/post-fix difference.

### Explicit exclusions

F-1 must not:
- require or construct a swing with `confirmed_at == B);
- assert same-close confirmation handling;
- assert an `assigned_at_close` ledger entry;
- assert that a same-close confirmation is audit-only.

Those semantics are covered by F-4, not F-1.

---

## 2. F-2 — Valid DOWNTREND invalidation sequence

### Exact Revision 3 wording superseded

In Revision 3, §3, F-2, this post-fix expectation is superseded:

> Same-close confirmations are audit-only and cannot affect the invalidation decision or become active evidence in the replacement episode.

The F-2 defect statement is superseded only to the extent that it describes the defect as depending on a swing confirmed at the invalidation close.

### Corrected requirements

F-2 remains a defect-exposing, end-to-end H1 candle fixture for the bearish invalidation path.

1. Establish a valid DOWNTREND and the controlling HIGH on which the episode relies.
2. Construct a completed H1 invalidation-boundary candle and identify its close timestamp as boundary (B).
3. The invalidation decision must be evaluated using the episode state available strictly before (B). A swing whose `confirmed_at` is later than (B) must not influence the state used to decide invalidation at (B), even if its originating candidate candle is earlier than (B).
4. The fixture must independently expose the confirmation-time ordering defect in the bearish direction. It must not be produced merely by mechanically sign-flipping F-1's candle values.
5. The post-fix assertion must state the actual invalidation outcome produced from the pre-boundary episode state. If that state does not establish invalidation, no replacement episode is created at (B). If it does establish invalidation, the replacement episode starts strictly after (B).
6. Any swing confirmed after (B) is considered only under the applicable post-boundary episode rules. It is not retroactively available to the invalidation decision at (B).

### Explicit exclusions

F-2 must not:
- require or construct a swing with `confirmed_at == B);
- assert same-close confirmation handling;
- assert an `assigned_at_close` ledger entry;
- assert that a same-close confirmation is audit-only.

Those semantics are covered by F-4, not F-2.

---

## 3. F-4 remains the same-close fixture

F-4 retains its Revision 3 same-close purpose and assertions, including the same-close `_Confirmed` record, the closing episode's `assigned_at_close` audit ledger, and exclusion from active admission. Revision 3.2 does not weaken, duplicate, or move those requirements.

The separation is intentional:

- **F-1 and F-2:** invalidation decisions use pre-boundary state; later-confirmed evidence cannot affect the earlier boundary decision.
- **F-4:** a confirmation occurring at exactly the invalidation close is assigned to the closing episode as audit-only and is not active evidence.

---

## 4. Change control

Revision 3.2 supersedes only the F-1 and F-2 passages identified in §§1–2 above. The fixture inventory, end-to-end methods, F-3 through F-11, common construction rules, validation contract, and review checklist remain unchanged except where a direct conflict with the corrected F-1/F-2 provisions would otherwise arise.

Revision 3.1 remains authoritative for its F-9 and F-11 changes. No F-9 or F-11 provision is changed by Revision 3.2.

Revision 3 remains an immutable historical record of its original wording. The operative fixture specification is Revision 3 together with the expressly scoped Revision 3.1 and Revision 3.2 amendments.

**Approval record (2026-11-29):** Revision 3.2 is approved and frozen as the amendment correcting F-1 and F-2. No engine or test changes are authorized by this document.
