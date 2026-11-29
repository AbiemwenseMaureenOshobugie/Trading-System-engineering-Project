# F-3 — Wick-Only Non-Invalidation Runtime Trace

**Fixture status:** Regression guard.  
**Method:** End-to-end H1 candles.  
**Baseline engine:** `896c31578999585e78bbc6c5746690b84a50e647`.  
**Revision 3.3 main:** `5583adab2fa720b11b622734327c9f38d8601563`.  
**Engine source blob at both baselines:** `f623781f3f718f59a33eb9e634cb16884b339df2`.

## Saved fixture inputs

- Shared bearish structural backbone: `tests/fixtures/f2_t0_t72_backbone.csv`.
- F-3 wick-only tail: `tests/fixtures/f3_t73_t76_tail.csv`.
- Timestamp base: `2020-01-06T00:00:00Z`, one hour per row.
- Timeframe: H1.

F-3 reuses the established bearish backbone to isolate the wick-only boundary condition. Its tail is distinct from F-2's defect-exposing close-through tail.

## F-3 tail: t73–t76

| t | Open | High | Low | Close |
|---:|---:|---:|---:|---:|
| 73 | 1.095510 | 1.104000 | 1.095310 | 1.098500 |
| 74 | 1.090300 | 1.105000 | 1.090000 | 1.090300 |
| 75 | 1.095250 | 1.106000 | 1.095050 | 1.095250 |
| 76 | 1.095120 | 1.107000 | 1.088800 | 1.089000 |

B at t73 wicks above both:
- pre-fix full-history controlling HIGH H_new = 1.099000;
- pre-boundary controlling HIGH H8 = 1.103000.

But B closes at 1.098500, below both levels. H_new is confirmed only at t76.

## Pre-fix runtime trace

The integration test runs the actual baseline candidate identification, confirmation, admission, classification, controlling-level selection, invalidation scan, and public `H1MarketStructureEngine.evaluate()`.

- Backbone-only state through t72: DOWNTREND, controlling HIGH H8 at 1.103000.
- Full-history pre-fix controlling HIGH: H_new at 1.099000, originating t71 and confirmed at t76.
- B at t73 has a wick high of 1.104000, above both H8 and H_new.
- B closes at 1.098500, below both H8 and H_new.
- No completed close crosses the pre-fix controlling HIGH.
- First invalidation: none.
- Public engine outcome: `DOWNTREND`, without `DOWNTREND_INVALIDATED`.

This is the pre-fix runtime result against the byte-identical baseline engine.

## Declared post-fix expectation — not yet runtime-verified

At B, H_new has not yet been confirmed, so confirmation-time replay retains H8 at 1.103000 as controlling. B closes at 1.098500, below H8; its wick alone does not invalidate the DOWNTREND. H_new is later confirmed at t76, where the completed close is 1.089000, also below H_new at 1.099000. Therefore the expected post-fix result is the same: DOWNTREND, no invalidation, and no replacement episode.

The post-fix result is a declared expectation, not a runtime claim. Round 2B is not yet implemented.

## Runtime validation

GitHub Actions run [46296456364](https://github.com/AbiemwenseMaureenOshobugie/Trading-System-engineering-Project/actions/runs/46296456364) passed. The full test suite reported **343 passed, 1 skipped**. The F-3 pre-fix characterization confirms wick-only penetration does not invalidate the established DOWNTREND.
