# F-5 — Boundary-Crossing Swing Membership

**Fixture type:** Defect-exposing pre-Round-2B characterization.  
**Method:** End-to-end H1 candles.  
**Baseline commit:** `896c31578999585e78bbc6c5746690b84a50e647`.  
**Revision 3.3 main:** `5583adab2fa720b11b622734327c9f38d8601563`.  
**Engine source blob:** `f623781f3f718f59a33eb9e634cb16884b339df2`.

## Saved inputs

- `tests/fixtures/f1_t0_t41_backbone.csv` — the exact 42-row t0–t41 backbone supplied for F-1 and reused unchanged here.
- `tests/fixtures/f5_t42_t50_tail.csv` — this fixture's new nine-row tail; it does not extend or modify the separate 58-row dataset.
- Timestamp base: `2020-01-06T00:00:00Z`, one hour per row.
- Timeframe: H1; timestamps are timezone-aware.

## F-5 tail

| t | Open | High | Low | Close |
|---:|---:|---:|---:|---:|
| 42 | 1.10210 | 1.10215 | 1.10090 | 1.10150 |
| 43 | 1.10150 | 1.10180 | 1.10080 | 1.10120 |
| 44 | 1.10120 | 1.10170 | 1.10070 | 1.10110 |
| 45 | 1.10200 | 1.10300 | 1.10060 | 1.10250 |
| 46 | 1.10250 | 1.10260 | 1.10050 | 1.10100 |
| 47 | 1.10000 | 1.10080 | 1.09890 | 1.09950 |
| 48 | 1.09980 | 1.10070 | 1.09960 | 1.10000 |
| 49 | 1.10000 | 1.10060 | 1.09900 | 1.09920 |
| 50 | 1.09920 | 1.10010 | 1.09870 | 1.09880 |

## Confirmed swings

The original backbone's confirmed sequence remains:

| Swing | Origin (UTC) | Engine price | Confirmed at (UTC) |
|---|---|---:|---|
| H0 | 2020-01-06 01:00 | 1.10100 | 2020-01-06 07:00 |
| L1 | 2020-01-06 08:00 | 1.09800 | 2020-01-06 14:00 |
| H2 | 2020-01-06 15:00 | 1.10160 | 2020-01-06 21:00 |
| L3 | 2020-01-06 22:00 | 1.09900 | 2020-01-07 04:00 |
| H4 | 2020-01-07 05:00 | 1.10200 | 2020-01-07 11:00 |
| L5 | 2020-01-07 12:00 | 1.09940 | 2020-01-07 18:00 |
| H_new | 2020-01-07 21:00 (t45) | 1.10300 | 2020-01-08 03:00 (t50 close) |

The actual engine swing price for H_new is the candle's high, 1.10300.

## Construction checks

1. **Valid HIGH candidate, not dual — pass.**  
   t45 High 1.10300 is strictly above t44 High 1.10170 and t46 High 1.10260. Its Low 1.10060 is not strictly below both adjacent lows (t44 1.10070 and t46 1.10050), so t45 is not a dual candidate.

2. **Valid opposing LOW candidate — pass.**  
   t47 Low 1.09890 is strictly below t46 Low 1.10050 and t48 Low 1.09960. It supplies the opposing extreme that t50's close breaks to confirm H_new.

3. **Boundary-crossing confirmation — pass.**  
   H_new origin is t45, 2020-01-07 21:00 UTC. Boundary B is t49 close, 2020-01-08 02:00 UTC. H_new is confirmed by t50 close, 2020-01-08 03:00 UTC. Therefore:
   `H_new.origin < B.timestamp_close < H_new.confirmed_at`.

4. **No earlier invalidation of L5 — pass.**  
   No completed candle close after L5's confirmation and before B is below 1.09940. The t47 close is 1.09950; t48 close is 1.10000. B is the first close below L5.

5. **No invalidation-decision divergence — pass.**  
   H_new is a HIGH. Under the pre-fix whole-history admission path it is admitted as HH, supported by L5, but it does not replace the UPTREND's controlling LOW. L5 remains controlling both with and without H_new. B invalidates L5 in either case.

## Pre-fix runtime trace

The integration test executes the actual baseline candidate-identification, confirmation, admission, classification, controlling-level selection, invalidation scan, and public `H1MarketStructureEngine.evaluate()`.

- Backbone-only state at t41: `UPTREND`, controlling LOW L5 at 1.09940.
- Confirmed boundary-crossing swing: H_new, origin t45 at 1.10300, confirmed at t50 close.
- Pre-fix whole-history admission includes H_new in the single-episode admitted collection because the legacy admission path orders confirmed swings by origin timestamp.
- H_new classification: `HH`; selected support: L5 (HL).
- Pre-fix controlling HL: L5, LOW 1.09940.
- Boundary B: t49 close at 2020-01-08 02:00 UTC, close 1.09920.
- First invalidation: B.
- Public baseline outcome on the complete t0–t50 history: `TRANSITION`, event `UPTREND_INVALIDATED`.

This is a pre-fix characterization. The baseline engine has no episode-local ledger, so “Episode A” here refers to the legacy single-episode whole-history admitted collection used by the pre-fix path.

## Declared post-fix expectation — not runtime-verified

Under Amendment 07 §F3 and Amendment 08 §§E–F:

1. Episode A closes at B.
2. H_new has `confirmed_at > B.timestamp_close`; it is not a member of Episode A.
3. H_new is absent from Episode A's `admitted`, `unresolved`, and `assigned_at_close` collections. The `assigned_at_close` exclusion is explicit because H_new is strictly later-confirmed, not same-close.
4. H_new belongs to Episode B by confirmation-time membership.
5. H_new is Episode B's first confirmed HIGH. Under the ordinary Phase 1 bootstrap rule, it is admitted as a bootstrap HIGH, with classification unresolved and no supporting opposite-kind swing yet.
6. This is a membership distinction, not an invalidation-decision distinction: B invalidates the UPTREND in both the pre-fix characterization and the declared corrected replay.

Round 2B is not implemented on the baseline. The Episode B bootstrap outcome is a declared expectation, not a runtime result.
