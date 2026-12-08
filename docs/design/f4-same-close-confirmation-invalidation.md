# F-4 — Same-Close Confirmation and Invalidation

**Fixture type:** Defect-exposing pre-Round-2B characterization.  
**Method:** End-to-end H1 candles.  
**Baseline engine:** `896c31578999585e78bbc6c5746690b84a50e647`.  
**Revision 3.3 main:** `5583adab2fa720b11b622734327c9f38d8601563`.  
**Engine source blob:** `f623781f3f718f59a33eb9e634cb16884b339df2`.

## Saved inputs

- `tests/fixtures/f4_t0_t40_backbone.csv`
- `tests/fixtures/f4_t41_t44_tail.csv`
- Timestamp base: `2020-01-06T00:00:00Z`, one hour per row.
- Timeframe: H1.

## F-4 tail

| t | Open | High | Low | Close |
|---:|---:|---:|---:|---:|
| 41 | 1.102300 | 1.103000 | 1.101100 | 1.102500 |
| 42 | 1.102200 | 1.102600 | 1.099000 | 1.100500 |
| 43 | 1.100500 | 1.102000 | 1.100000 | 1.100200 |
| 44 | 1.100200 | 1.100500 | 1.098500 | 1.098800 |

## Confirmed same-close swing

The actual baseline engine confirms one swing at B's close:

- Kind: HIGH
- Origin: t41, `2020-01-07T17:00:00Z`
- Price: `1.103000`
- Confirmation: `2020-01-07T21:00:00Z`
- Boundary B: t44, `2020-01-07T21:00:00Z`

Therefore `confirmed_at == B.timestamp_close`.

The swing is admitted by the pre-fix whole-history path and classified HH, supported by L5. It is not the controlling level for an UPTREND; the controlling level remains L5, the LOW at `1.099400`.

## Pre-fix runtime trace

The integration test executes the actual baseline candidate-identification, confirmation, admission, classification, controlling-level selection, invalidation scan, and public `H1MarketStructureEngine.evaluate()`.

- Pre-boundary regime: UPTREND.
- Pre-boundary controlling LOW: L5 at `1.099400`.
- Same-close HIGH is present in the pre-fix admitted collection.
- Same-close HIGH classification: HH; supporting opposite swing: L5.
- Controlling LOW with same-close HIGH: L5 at `1.099400`.
- Controlling LOW with same-close HIGH removed: L5 at `1.099400`.
- Boundary B close: `1.098800`, strictly below L5.
- First invalidation with or without the same-close HIGH: B at `2020-01-07T21:00:00Z`.
- Public baseline outcome: `TRANSITION`, event `UPTREND_INVALIDATED`.

This establishes the F-4 distinction: pre-fix admission includes the same-close swing, but that swing does not change the controlling LOW or the invalidation decision.

## Declared post-fix expectation — not runtime-verified

Under Amendment 08 §D:

1. Evaluate B's invalidation first against the pre-close episode state. L5 remains controlling; B closes below L5, so the UPTREND is invalidated.
2. Record the same-close HIGH in the closing episode's `assigned_at_close` ledger.
3. Do not include it in the closing episode's `admitted` collection.
4. Do not include it in the replacement episode's `admitted` collection.
5. Preserve the same invalidation decision at B.

Round 2B is not implemented on the baseline. The post-fix behaviour above is a declared expectation, not a runtime result.

## Validation

GitHub Actions run [48150088850](https://github.com/AbiemwenseMaureenOshobugie/Trading-System-engineering-Project/actions/runs/48150088850) passed: **344 passed, 1 skipped**.
