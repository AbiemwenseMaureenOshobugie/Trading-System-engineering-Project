# F-1 — Pre-Round-2B Runtime Trace

**Fixture status:** Pre-fix characterization passed on the actual end-to-end H1 candle path.  
**Specification:** MS-0.1A Phase B Round 2B, Fixture Specification Revision 3.3.  
**Baseline commit requested:** `896c31578999585e78bbc6c5746690b84a50e647`.  
**Revision 3.3 main:** `5583adab2fa720b11b622734327c9f38d8601563`.  
**Engine source blob at both commits:** `f623781f3f718f59a33eb9e634cb16884b339df2` (byte-identical).

## Saved fixture inputs

- `tests/fixtures/f1_t0_t41_backbone.csv` — the 42 original rows, preserved verbatim.
- `tests/fixtures/f1_t42_t52_tail.csv` — the 11-row extension below.
- Timestamp base: `2020-01-06T00:00:00Z`, one hour per row.
- Timeframe: H1; all timestamps timezone-aware.

## F-1 tail

| t | Open | High | Low | Close |
|---:|---:|---:|---:|---:|
| 42 | 1.10210 | 1.10220 | 1.10120 | 1.10210 |
| 43 | 1.10215 | 1.10240 | 1.10110 | 1.10220 |
| 44 | 1.10120 | 1.10180 | 1.10080 | 1.10150 |
| 45 | 1.10100 | 1.10150 | 1.10050 | 1.10110 |
| 46 | 1.10080 | 1.10100 | 1.10070 | 1.10080 |
| 47 | 1.10030 | 1.10090 | 1.09960 | 1.10020 |
| 48 | 1.10020 | 1.10100 | 1.10000 | 1.10050 |
| 49 | 1.10000 | 1.10100 | 1.09945 | 1.09950 |
| 50 | 1.10150 | 1.10250 | 1.09930 | 1.10200 |
| 51 | 1.10180 | 1.10200 | 1.09920 | 1.10190 |
| 52 | 1.10260 | 1.10300 | 1.10000 | 1.10280 |

## Confirmed swing sequence from the actual engine

| Swing | Origin (UTC) | Price | Confirmed at (UTC) |
|---|---|---:|---|
| H0 | 2020-01-06 01:00 | 1.10100 | 2020-01-06 07:00 |
| L1 | 2020-01-06 08:00 | 1.09800 | 2020-01-06 14:00 |
| H2 | 2020-01-06 15:00 | 1.10160 | 2020-01-06 21:00 |
| L3 | 2020-01-06 22:00 | 1.09900 | 2020-01-07 04:00 |
| H4 | 2020-01-07 05:00 | 1.10200 | 2020-01-07 11:00 |
| L5 | 2020-01-07 12:00 | 1.09940 | 2020-01-07 18:00 |
| H6 | 2020-01-07 19:00 | 1.10240 | 2020-01-08 00:00 |
| L_new | 2020-01-07 23:00 | 1.09960 | 2020-01-08 05:00 |

## Revision 3.3 construction checks

1. **Timestamp ordering — pass**

   `L_old.origin` (t36, 2020-01-07 12:00)  
   < `L_new.origin` (t47, 2020-01-07 23:00)  
   < `B.timestamp_close` (t49, 2020-01-08 02:00)  
   < `L_new.confirmed_at` (t52, 2020-01-08 05:00).

2. **Strict price ordering — pass**

   `L_old.price = 1.09940 < B.close = 1.09950 < L_new.price = 1.09960`.

3. **Admissible HL support — pass**

   - H6 is confirmed at 2020-01-08 00:00, before L_new is confirmed.
   - H6 is admitted and classified HH, supported by L5.
   - L_new is classified HL against L5 and selects H6 as its admitted supporting HIGH.
   - The L_new admission pair is `(HL, HH)`, not `(LL, HH)`.

4. **No earlier invalidation of L_old — pass**

   No completed candle close after L5's confirmation at 2020-01-07 18:00 and before B closes below 1.09940. B is the first close that tests the divergence.

## Pre-fix runtime trace

The CI test ran the actual baseline candidate identification, confirmation, admission, classification, controlling-level selection, invalidation scan, and public `H1MarketStructureEngine.evaluate()`.

- At t41, the backbone alone evaluates to UPTREND with L5 (LOW 1.09940) controlling.
- With the completed t0–t52 history, pre-Round-2B whole-history admission includes L_new by origin-time ordering.
- Pre-fix controlling HL: L_new at 1.09960 (origin 2020-01-07 23:00).
- First invalidation close: B at 2020-01-08 02:00, close 1.09950.
- Public engine result: `TRANSITION`, with `UPTREND_INVALIDATED`.

The test is a pre-fix characterization. It does not represent the corrected engine as implemented or executed.

## Declared post-fix expectation — not yet runtime-verified

At B, L_new has not yet been confirmed (its confirmation is 2020-01-08 05:00). Under confirmation-time chronological replay, L5 remains controlling at B. Since B closes at 1.09950, strictly above L5's 1.09940, B does not invalidate the UPTREND and does not create a replacement episode.

After L_new is confirmed at t52, it can be admitted as HL with H6 (HH) as its supporting HIGH. This post-fix outcome remains an expectation to be verified when Round 2B is implemented.

## Runtime validation

GitHub Actions run `46290662073` completed successfully on PR #66 after the fixture geometry correction. The full test workflow passed, including the F-1 characterization test. No post-fix runtime result is claimed.
