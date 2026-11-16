# Trading research (paper-only)

Research, backtests and the three **frozen forward paper tests**, split out of the production
repository `C:\Users\harshkedia\Downloads\paper-trading-demo` on 15 November 2026 with full Git
history (`git filter-repo` of `honest-test/`, `all-index-month/` and the root one-offs). Local Git
repository, no remote; nothing is uploaded. **No broker connection and no real orders, ever.**

The production system never imports this repository. This repository imports the production package
`trading_system` (installed editable from the production checkout into `.venv`).

## Layout

| Path | What |
|---|---|
| `honest-test/` | research modules, studies and results; the frozen forward runners and their ledgers (same relative layout as before the split, so frozen code hashes and relative paths are unchanged) |
| `honest-test/india-forward/` | India V2 forward ledgers (runner `india_forward_paper.py`, run through `india_forward_v2_guard.py`) |
| `honest-test/us-forward/` | U.S. V2 forward ledgers (runner `us_forward_paper.py`) |
| `honest-test/india-forward-v4/` | India V4 forward ledgers (runner `india_forward_v4_paper.py`) |
| `honest-test/india-forward-lv/` | India low-volatility (LV) factor forward ledgers (runner `india_forward_lv_paper.py`; approved 16 Nov 2026) |
| `honest-test/forward_amendment_pins.json` | approved amendment pins (destination fingerprints) |
| `all-index-month/`, `*.py`/`*.csv`/`*.json` at the root | the early one-off index studies and the fictional `demo.py` |
| `backtesting.py/` | independent clone of Backtesting.py (AGPL-3.0, ignored by Git) |
| `tests/parity/` | production-port parity tests: `trading_system.strategies` vs the frozen research runners |
| `tests/data/` | offline research data tests (survivorship Tiingo fill) |
| `scripts/` | `ci.py`, `check_forward_integrity.py`, `verify_split.py` |

Many forward-ledger files (`ledger.sqlite`, `state.json`, `manifest.json`, CSVs, reports, archived
amendment code, the whole V4 ledger) are intentionally **uncommitted working-tree files**; never
`git add`, reset, clean or reformat them. Calendars/error snapshots and data caches are ignored.

## Setup

```powershell
cd C:\Users\harshkedia\Downloads\trading-research
C:\Users\harshkedia\AppData\Local\Programs\Python\Python312-arm64\python.exe -m venv .venv
.\.venv\Scripts\python.exe scripts\ci.py --install   # pins from the production requirements.lock; editable trading_system
```

## Forward runners (idempotent; the session automation runs them every 6 hours)

Run from this folder (`-B`: never write bytecode next to the frozen code):

```powershell
cd C:\Users\harshkedia\Downloads\trading-research
.\.venv\Scripts\python.exe -B .\honest-test\india_forward_v2_guard.py   # India V2
.\.venv\Scripts\python.exe -B .\honest-test\us_forward_paper.py         # U.S. V2
.\.venv\Scripts\python.exe -B .\honest-test\india_forward_v4_paper.py   # India V4
.\.venv\Scripts\python.exe -B .\honest-test\india_forward_lv_paper.py   # India LV factor (first run freezes it)
```

Each prints JSON with `status` `skip`, `already_recorded`, `waiting_for_data` (nothing written) or
`updated`. A run verifies the frozen config+code fingerprint (content hashes by file name, not paths)
and refuses to touch a ledger if the code changed without a pinned, approved amendment. Never use
`--freeze`/`--new-version` without explicit approval: no refreeze or reset of the forward tests.

## Checks

```powershell
.\.venv\Scripts\python.exe scripts\ci.py                          # ruff + integrity + parity/data tests + honest-test tests
.\.venv\Scripts\python.exe -B scripts\check_forward_integrity.py  # read-only: frozen fingerprints vs manifests/pins
.\.venv\Scripts\python.exe -B scripts\verify_split.py --root . --ledgers-only   # ledger byte manifest (used for the 15 Nov 2026 split)
```

The production dashboard (`python -m trading_system ui`) shows these forward tests read-only from
this folder, and the production daily backup includes the three forward-ledger folders.

---

# Research notes

The single local working folder for the Indian and U.S. research is
`C:\Users\harshkedia\Downloads\trading-research`. It has a local Git
repository with no remote. `.gitignore` excludes local Python environments, caches, secret
configuration, and the independent nested `backtesting.py` clone.
Saved market data and experiment results remain eligible for version control.

The Indian examples are described below, with longer-term experiments, the
daily Nifty 50/SPY/QQQ paper-signal runner, and the whole-U.S.-market
common-stock breadth scanner in `honest-test\README.md`. U.S. snapshots and
reports are in `honest-test\us-market-experiment`; see the U.S. section there
for their contents and reproduction limitations. This is paper-only research:
no broker connection or real trades are involved.

The Indian main-board NSE breadth scanner and three Indian momentum
experiments are `honest-test\india_market_scan.py` and
`honest-test\india_momentum.py`. They use public NSE universe/bhavcopy
snapshots, free `.NS` histories, sourced Indian delivery/ETF charges and
explicit data-quality exclusions. Outputs are separate in
`honest-test\india-market-scan` and `honest-test\india-momentum`.
See `honest-test\README.md` for the fixed designs, sources, limitations and
commands. The existing Nifty 50 daily signal and forward ledger are unchanged.

The corrected-calendar Indian comparison covers July 2023 through
5 November 2026. Adjusted-proxy returns after estimated trading costs are
145.76% for buffered stock momentum, 48.88% for core/satellite and 72.00%
for ETF dual momentum, versus NIFTYBEES 30.72%. The stock portfolio's
32.47% drawdown and current-listing survivorship bias prevent claims of a
proven edge. Unreliable earlier LIQUIDBEES liquidity blocks a trustworthy
longer ETF test. Both price bases, official price-index references, annual
metrics and separate tax sensitivities are preserved in the Indian reports.
The 6 November daily scan found 892 eligible names: 477 BUY and 415 CASH,
with eight missing latest-bhavcopy symbols explicitly reported.

The forward observation runner is `honest-test\india_forward_paper.py`.
It freezes the adjusted-basis stock and ETF designs plus a NIFTYBEES
benchmark into separate versioned INR10 lakh paper accounts, then records
only future pre-signaled next-open fills and daily marks. Run it daily after
close; the session automation is scheduled for 19:00 IST. Config/code hashes,
idempotent ledgers and daily reports live in `honest-test\india-forward`.
The automation runs V2 via `honest-test\india_forward_v2_guard.py`, which
exits 0 with `waiting_for_data` (writing nothing) when the bhavcopy or
provider closes aren't published yet; frozen hashes are unchanged.
See the forward-test section in `honest-test\README.md` for initialization,
calendar handling (including 8 November Muhurat), commands and limitations.

The U.S. counterpart is `honest-test\us_forward_paper.py`, with frozen
ETF dual-momentum, 80% SPY / 20% stock-momentum and SPY benchmark accounts
of USD100,000 each. Its first pending common fill is 9 November 2026.
The same 19:00 IST automation now runs both markets; U.S. processing uses
the latest completed New York session with DST/holiday/early-close handling.
Reports and versioned idempotent ledgers are in `honest-test\us-forward`.
Missing-data limitations and the frozen SHA-256 are documented in the
research README; no broker or real orders are involved.

## Fictional trading experiment

This folder contains a clone of [Backtesting.py](https://github.com/kernc/backtesting.py)
at commit `ca2e2611621e472542ba90f7243a1fa06a7d7108` (AGPL-3.0) and a separate
`demo.py` script. The script generates fictional prices for one fictional stock;
it does not connect to a broker, place orders, or use real market data.

The moving-average strategy buys when the five-day average crosses above the
20-day average and sells when it crosses below. Signals use closing prices, with
trades filled at the following simulated opening price. The final position is
sold at the final simulated opening price. A buy-and-hold comparison uses the
same starting observation period, whole-share sizing, and fees.

Each buy and sell costs an assumed 0.05% of its value. This does not model taxes,
slippage, the bid-ask spread, dividends, or actual Indian exchange holidays.
The results illustrate mechanics only; they are not a forecast or investment advice.

Run from this folder in PowerShell:

```powershell
.\.venv\Scripts\python.exe -B demo.py
```

The local environment reuses this computer's installed NumPy and pandas and
contains Bokeh. Running the script overwrites the generated CSV and JSON files:
the fictional prices, each strategy's trade ledger, and the result summary.

## Real Nifty 50 example

`check_nifty_2026_11_05.py` applies the same crossover rule to Nifty 50 index
history, using the saved Yahoo Finance history and NSE daily index reports.
The NSE reports verify the signal, entry, and 4–5 November values. The test
starts on 1 September 2026 and keeps the position open at the end rather than
artificially closing it on 5 November. Run it from this folder:

```powershell
.\.venv\Scripts\python.exe -B check_nifty_2026_11_05.py
```

Its output is a historical illustration, not a directional forecast. Nifty 50
is an index, not a directly purchasable security; actual index-tracking products
can have different prices, tracking differences, fees, taxes, and slippage.

To see the same rule across the fully completed sessions of 2–5 November:

```powershell
.\.venv\Scripts\python.exe -B .\check_nifty_week_2026_11_02.py
```

The weekly CSV and JSON show the close-to-close index changes, whether a new
signal occurred, and the continuously marked-to-market simulated position.
They exclude 6 November because the session had not opened at the time of this
check.

To compare the strategy with buy-and-hold over one month:

```powershell
.\.venv\Scripts\python.exe -B .\check_nifty_month_2026_11_05.py
```

The one-month test measures the 6 October opening through the 5 November close,
while earlier history is used only to warm up the moving averages. Both
simulations start with the same cash, enter at the next opening price, and
include the same per-side fee assumption.

## All 25 previously explored indexes

```powershell
.\.venv\Scripts\python.exe -B .\collect_index_month_data.py
.\.venv\Scripts\python.exe -B .\compare_all_index_month.py
```

The `all-index-month` folder contains the full comparison, trade ledger, daily
equity, explicit coverage, source URLs and checksums, and methodology summary.
The universe is the 25 indexes in the earlier index workbook, not every Indian
or worldwide index. All 25 have complete data for the required 45 sessions:
24 NSE indexes from official daily reports and Sensex from BSE's official CSV.
The BSE snapshot was saved with PowerShell because its server rejected the
Python HTTP client; cached sources let the comparison rerun without downloads.

The signal rule remains unchanged. Each test begins in cash, with indicators
warmed up using September data. Orders generated from the 5 October close
onward fill at the next trading session's open. Open end-of-window positions
are valued at the 5 November close less an estimated exit fee; this valuation
is not recorded as a genuine sell signal.

The primary comparison uses full-capital fractional notional exposure, so the
arbitrary index point level does not change the amount of unused cash.
Separate whole-unit columns preserve the assumptions of the earlier examples.
Both methods pay 0.05% on each side; cash earns no interest. These are separate
theoretical index accounts, not actual ETF trades or a combined portfolio.
Taxes, slippage, bid-ask spreads, fund fees, and tracking differences are not
included. The indexes overlap heavily, and a single month does not establish
statistical significance or a reliable trading advantage.

## Longer-term model comparison

The separate `honest-test\compare_trend_model.py` evaluates a fixed 200-session
trend filter against the original 5/20 crossover and buy-and-hold across the
same 25 indexes using cached official 2019–2026 history. It uses next-open
fills, cash-funded fractional positions, and an assumed 0.05% fee on each side.
The evaluation period has already been inspected and is not a fresh holdout.
As of 6 November 2026, the latest official close available is 5 November;
`honest-test\trend-model-comparison\latest_signals.csv` records the resulting
paper-only next-open actions, not executed or measured trades. See
`honest-test\README.md` for methodology, limitations, and results.

The fixed six-rule chronological comparison is `honest-test\walkforward_strategy_experiment.py`;
it reports early, later, and combined periods without parameter tuning. Its
historical results are exploratory and do not establish an edge.

The whole-U.S.-market scanner and the separate fixed-rule, 12–1 momentum
portfolio evaluation are documented in `honest-test\README.md`. The latter
compares a monthly top-decile, inverse-volatility paper portfolio with
buy-and-hold SPY and an equal-weight liquid universe, with next-open fills,
liquidity-scaled costs, walk-forward summaries, and an append-only paper
ledger. The safety-rule retest compares a recoverable 21-session/monthly
SPY-regime drawdown stop with the same portfolio without that stop; it counts
the legacy permanent-lock specification in its three-trial DSR. Corporate-
action and equal-weight accounting findings are in the accompanying data
audit and README. Its historical universe is survivorship-biased because free Yahoo
history does not include today's delisted stocks; results are exploratory,
not evidence of an edge or a recommendation.

`honest-test\survivorship_bias.py` now measures that bias with free point-in-time
data (four new counted trials, 78 in total; nothing frozen was changed). Over
1 Dec 2022 - 5 Nov 2026 the Indian buffered top-30 momentum returned 120.20% on an
official-archive universe including later-delisted names versus 119.41% on
survivors only (negligible bias: the liquidity filter rarely admits names that
later delist). The U.S. top-50 momentum restricted to point-in-time S&P 500
members returned 79.02% versus 160.33% when back-testing today's members - about
81 percentage points of survivorship/look-ahead bias (about 3% of historical
members still lack free prices). Details in `honest-test\README.md`.

`honest-test\momentum_improvements.py` separately evaluates four pre-specified
improvement designs: buffered top-50 momentum among the 500 most liquid
eligible stocks, that portfolio with only a SPY regime overlay, ETF dual
momentum, and an 80% SPY / 20% stock-momentum core/satellite portfolio.
It reports SPY and RSP benchmarks on consistent dividend-adjusted-proxy
and price-only bases, plus a longer ETF window. Outputs and source provenance
are in `honest-test\momentum-improvements`; methodology and limitations are
in `honest-test\README.md`. These experiments do not replace the forward
paper strategy or connect to a broker.

The frozen comparison through 5 November 2026 counts 11 inspected trials.
Liquidity/quality filtering and buffering improve the earlier stock results,
but do not establish an edge over SPY: the 80/20 portfolio's adjusted return
is only 0.77 percentage points higher, with worse Sharpe and drawdown.
The ETF design's 2008–2026 window demonstrates a lower-return/lower-drawdown
tradeoff, not a superior forecast. Both price bases and annual accounting
are saved separately. Run from this folder:

```powershell
.\.venv\Scripts\python.exe -B .\honest-test\momentum_improvements.py
```
