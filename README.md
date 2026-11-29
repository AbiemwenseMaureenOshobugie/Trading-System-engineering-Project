# ASTER — AI-Assisted, Governed Forex Trading System

ASTER is a deterministic, auditable Forex decision-support system built around a documented price-action methodology. Its architecture separates market-data handling, strategy qualification, risk, governance, decisions, execution, position/exit management, journaling, and analytics.

> **The trading system governs the AI. The AI does not own the trading system.**

This README describes the repository as it exists on `main`, not the eventual target architecture.

## Repository status

**Audit baseline:** `main` at `810228fa0e4fa588215656e6866ba8800af96945`  
**Audit date:** 29 November 2026  
**Python:** 3.11 or later  
**Package version:** 0.1.0

### Current engineering focus — MS-0.1A Phase B, Round 2B

The H1 Market Structure Engine has completed Phase B Round 2A. The Round 2B design and fixture contract are now frozen in the repository:

- [Phase B admission model and Round 2B design](docs/design/ms-0.1a-phase-b-admission-model.md)
- [Amendment 07 — admission and supporting evidence](docs/strategy/ms-0.1a-clarification-amendment-07.md)
- [Amendment 08 — chronological episode replay](docs/strategy/ms-0.1a-clarification-amendment-08.md)
- [Round 2B fixture specification, Revision 3](docs/design/ms-0.1a-phase-b-round-2b-fixture-spec-revision-3.md)
- [Round 2B fixture specification, Revision 3.1 amendment](docs/design/ms-0.1a-phase-b-round-2b-fixture-spec-amendment-3-1.md)

**Important implementation boundary:** the frozen Round 2B design and fixture specification are documentation contracts. They are not evidence that Round 2B has been implemented. The code currently on `main` remains the Round 2A implementation.

The Round 2A implementation includes typed swing classifications, immutable classification records, supporting-opposite-swing selection, bootstrap support, directional admission pairs, unresolved outcomes, and the narrow exclusion event. It does not yet implement the full Round 2B replay contract.

Known Round 2A gaps recorded by the repository include:

- confirmed swings are admitted in originating-swing timestamp order rather than `confirmed_at` order;
- the engine still evaluates one episode rather than replaying multiple invalidation-delimited episodes;
- there is no episode-local reconsideration/replay pass;
- `MarketStructureState` does not yet expose the excluded-swing collection required by the later phase;
- the same-close assignment ledger required by the frozen replay design is not implemented.

These are active implementation gaps, not changes to the trading methodology. Round 2B must conform to the frozen design and Amendments 07/08.

The approved fixture contract contains eleven fixtures (F-1 to F-11). F-6 and F-9 use admission-layer chronology; the other fixtures use end-to-end H1 candles. Under Revision 3.1, F-9 is a **post-fix acceptance** fixture: it verifies that supporting evidence is processed before the candidate and that the candidate is admitted directly. It does not assert a pre-fix reconsideration transition. F-11 verifies that a reconsideration pass does not reinstate an excluded swing.

The intended sequence is: construct and validate the fixtures, review the pre-fix characterization evidence, then implement Round 2B in a separate controlled change. The fixture specification does not itself authorize engine changes.

### Other milestone status

| Area | Repository state |
|---|---|
| Deterministic strategy pipeline | Implemented components exist for H1 structure, Key-Level detection/selection, M15 confirmation, setup classification, Risk, Governance, and Decision. |
| Observation and runtime orchestration | Observation, lifecycle, runtime-control, and application-composition components are present. |
| Paper execution and exits | Paper execution, exit management, journal, and performance-analysis components are present. |
| Historical replay | The MS-0.11 replay contract and EUR/USD replay data are present. The MS-0.31 real historical replay wiring document is an **implementation candidate**; it requires CI and a bounded runtime replay before merge. |
| Market data | A Twelve Data adapter is present. The runtime composition is designed to fail closed when required dependencies or credentials are missing. |
| Live execution boundary | MS-0.27 deployment/runtime controls, MS-0.28 live authorization, MS-0.29 broker-neutral contracts, and the MS-0.30 MT5 adapter are represented in specifications and code. This does **not** mean the system is production-ready or that live trading is enabled. |

### Runtime readiness — read this before attempting startup

The application composition root requires a history-window resolver and an observation qualification-context provider. The current `src/trading_system/__main__.py` passes `None` for both dependencies. The composition root treats missing dependencies as a composition gap and fails closed.

Consequently, the current `python -m trading_system` entry point is **not yet a successful, fully wired runtime launch**. Do not interpret the presence of the MT5 adapter or live-execution contracts as permission or readiness to submit real-money orders.

Live submission remains subject to independent decision, risk, governance, runtime authorization, and single-use live authorization controls. Unknown broker outcomes must be reconciled; they are not permission to retry automatically.

## System boundaries

The intended application flow is:

```text
Market Data
    ↓
Validation and Normalization
    ↓
H1 Market Structure
    ↓
Key-Level Detection and Governing Key-Level Selection
    ↓
M15 Confirmation
    ↓
Setup Classification
    ↓
Risk ───────────────┐
Session Policy ─────┼→ Governance → Decision
                    │
                    └──────────────────────────
Decision → Authorized Execution → Position / Exit
         → Journal → Performance Analytics
```

The exact runtime orchestration is defined by the milestone contracts. Session Policy supplies temporal eligibility to Governance; it is not a downstream execution stage.

AI/ML is bounded and advisory. It cannot create or override deterministic strategy qualification, risk approval, governance authorization, or execution authority.

## Repository layout

The main Python package is under `src/trading_system/`:

- `domain/` — canonical immutable domain models and enums.
- `application/` — application ports and the composition root.
- `strategy/` — market structure, Key Levels, confirmation, and setup classification.
- `risk/`, `governance/`, `decision/` — independent qualification and authorization layers.
- `execution/` — paper execution and broker-neutral execution contracts.
- `observation/` — observation orchestration and lifecycle.
- `adapters/` — external market-data and broker adapters, including Twelve Data and MT5.
- `runtime/` — runtime configuration, control, audit, and deployment boundaries.
- `analytics/` — journal/performance analysis.

Tests are under `tests/` and are configured through `pyproject.toml`. Specifications, amendments, design decisions, and validation records are under `docs/`.

## Setup

Create and activate a virtual environment, then install the project in editable mode:

```bash
python -m venv .venv
# Windows PowerShell:
.venv\\Scripts\\Activate.ps1
# macOS / Linux:
source .venv/bin/activate

python -m pip install --upgrade pip
python -m pip install -e .
```

The MetaTrader 5 Python package is an optional dependency:

```bash
python -m pip install -e ".[mt5]"
```

## Tests

Run the repository test suite from the project root:

```bash
python -m pytest
```

A passing unit-test suite is necessary but does not by itself establish historical replay correctness, profitability, operational readiness, or permission to trade live. For a release or milestone claim, record the exact commit tested and the CI result for that commit.

**Audit note:** this README audit inspected repository code, specifications, pull-request records, and the current `main` baseline. It did not execute the test suite or a bounded runtime replay. No current test-pass count or CI-green claim is therefore made here.

## Market-data configuration

The runtime configuration currently defaults to:

- Instruments: `EURUSD,GBPUSD`
- Operational timezone: `UTC`
- Market-data provider: `twelve_data`
- Credential reference: `env:TWELVE_DATA_API_KEY`
- Observation database: `sqlite://.aster/observations.sqlite3`

Relevant environment variables read by the entry point include:

- `ASTER_RUNTIME_ID`
- `ASTER_INSTRUMENTS`
- `ASTER_TIMEZONE`
- `ASTER_DATA_PROVIDER`
- `ASTER_CREDENTIAL_REF`
- `ASTER_DATA_ENDPOINT`
- `ASTER_OBSERVATION_DB`

The Twelve Data adapter expects its credential to be resolved through the configured credential resolver. Supplying a credential does not fill the currently missing history-window and qualification-context dependencies described above.

## Historical EUR/USD replay data

The repository includes H1 and M15 EUR/USD BID candle files under `data/replay/eurusd/`:

- `EURUSD60.csv` — H1, 28 September 2010 to 9 October 2026.
- `EURUSD15.csv` — M15, 6 October 2022 to 9 October 2026.

The files are tab-separated and headerless, with fields:

`timestamp | open | high | low | close | volume`

The M15 file starts later than the H1 file. A replay evaluation window must lie within their shared coverage; earlier H1 data may be used for structural warm-up only. The stored timestamps do not carry an explicit timezone offset. The caller must verify the export timezone and provide it explicitly; the data must not be silently assumed to be UTC.

See [the replay-data README](data/replay/eurusd/README.md) and [the historical replay data audit](docs/validation/historical-replay-data-audit.md) before using these files.

## Key specifications and design records

### Strategy and decision pipeline

- [MS-0.1A — H1 Market Structure](docs/strategy/ms-0.1a-market-structure-spec.md)
- [MS-0.2 — Key-Level Detection](docs/strategy/ms-0.2-key-level-spec.md)
- [MS-0.3 — M15 Confirmation](docs/strategy/ms-0.3-confirmation-spec.md)
- [MS-0.4 — Risk and Trade Qualification](docs/strategy/ms-0.4-risk-and-trade-qualification.md)
- [MS-0.5 — Governance](docs/strategy/ms-0.5-governance-engine-spec.md)
- [MS-0.6 — Decision Engine](docs/strategy/ms-0.6-decision-engine-spec.md)
- [MS-0.7 — Execution Contract](docs/strategy/ms-0.7-execution-contract.md)
- [MS-0.8 — Session Policy](docs/strategy/ms-0.8-session-policy-spec.md)
- [MS-0.11 — Historical Replay Contract](docs/strategy/ms-0.11-backtest-historical-replay-contract.md)

### Runtime, data, and execution

- [MS-0.13 — Live Market Data Adapter](docs/strategy/ms-0.13-live-market-data-adapter.md)
- [MS-0.20 — Application Composition](docs/strategy/ms-0.20-application-composition-contract.md)
- [MS-0.27 — Production Deployment](docs/strategy/ms-0.27-production-deployment.md)
- [MS-0.28 — Live Execution Contract](docs/strategy/ms-0.28-live-execution-contract.md)
- [MS-0.29 — Live Broker Adapter Contract](docs/strategy/ms-0.29-live-broker-adapter-contract.md)
- [MS-0.30 — MT5 Concrete Adapter](docs/strategy/ms-0.30-mt5-concrete-adapter.md)
- [MS-0.31 — Real Historical Replay Wiring (implementation candidate)](docs/strategy/ms-0.31-real-historical-replay-wiring.md)

### Market-structure Phase B

- [Phase B admission model](docs/design/ms-0.1a-phase-b-admission-model.md)
- [Phase B transition table](docs/design/ms-0.1a-phase-b-transition-table.md)
- [Phase B test inventory](docs/design/ms-0.1a-phase-b-test-list.md)
- [Round 2B fixture specification — Revision 3](docs/design/ms-0.1a-phase-b-round-2b-fixture-spec-revision-3.md)
- [Round 2B fixture specification — Revision 3.1 amendment](docs/design/ms-0.1a-phase-b-round-2b-fixture-spec-amendment-3-1.md)
- [Amendment 07](docs/strategy/ms-0.1a-clarification-amendment-07.md)
- [Amendment 08](docs/strategy/ms-0.1a-clarification-amendment-08.md)

## Engineering principles

1. The personal Forex handbook is the source of truth for trading methodology.
2. Frozen decisions are not silently changed during implementation.
3. Unresolved methodology questions remain explicitly marked as pending.
4. Deterministic rules govern strategy qualification.
5. Risk and Governance remain independent control layers.
6. AI cannot bypass Risk, Governance, or execution authorization.
7. Strategy signal prices/timestamps remain distinct from broker execution prices/timestamps.
8. Every material decision must be explainable and auditable.
9. Historical evaluation must prevent look-ahead bias, leakage, and use of future information.
10. Unresolved and excluded structural evidence must retain their distinct semantics.
11. Changes are delivered in coherent, reviewable batches.
12. A contract being documented or an adapter being implemented does not establish production readiness.

## Development discipline

Freeze the contract before implementation. Build fixtures against the actual repository implementation. Review pre-fix characterization before changing engine behavior. Keep methodology changes, implementation changes, and runtime/infrastructure decisions separate. Do not claim a milestone complete until its acceptance criteria, regression suite, and required runtime validation have been demonstrated on the exact commit.
