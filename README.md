# Trading research (paper-only)

Research, backtests and the **frozen forward paper tests**, split out of the production
repository on 15 November 2026 with full Git
history (`git filter-repo` of `honest-test/`, `all-index-month/` and the root one-offs). Published at
<https://github.com/hkedia08/trading-research>. Only historical snapshots of the India and U.S. V2 forward
ledgers are checked in; the current forward ledgers, the V4 and LV ledgers and the data caches stay local (see below).
**No broker connection and no real orders, ever.**

**Cleanup, 21 November 2026:** removed the Day-1 root scratch files (fictional `demo.py`, the
`check_nifty_*` one-month Nifty examples and their CSV/JSON outputs), the early `all-index-month/` study,
the ignored third-party `backtesting.py/` clone, and the three superseded V1 forward versions (India
`20261107T152756-16d19d8bf6e3`, U.S. `20261107T160425-e3822d333a08` and `20261108T173610-b1b054388c6f`;
none ever recorded a fill; `superseded.json` keeps their record). Everything tracked is recoverable from
Git history at `26298e8` (the commit before the cleanup). The 45 official NSE index reports that the `honest-test/all-index-ml` and
trend-model studies use were moved into `honest-test/all-index-ml/source/` (bytes and SHA-256 unchanged).

The production system never imports this repository. This repository imports the production package
`trading_system` from [hkedia08/trading-desk](https://github.com/hkedia08/trading-desk) (installed
editable from a local checkout into `.venv`).

## Layout

| Path | What |
|---|---|
| `honest-test/` | research modules, studies and results; the frozen forward runners and their ledgers (same relative layout as before the split, so frozen code hashes and relative paths are unchanged) |
| `honest-test/india-forward/` | India V2 forward ledgers (runner `india_forward_paper.py`, run through `india_forward_v2_guard.py`) |
| `honest-test/us-forward/` | U.S. V2 forward ledgers (runner `us_forward_paper.py`) |
| `honest-test/india-forward-v4/` | India V4 forward ledgers (runner `india_forward_v4_paper.py`) |
| `honest-test/india-forward-lv/` | India low-volatility (LV) factor forward ledgers (runner `india_forward_lv_paper.py`; approved 16 Nov 2026) |
| `honest-test/forward_amendment_pins.json` | approved amendment pins (destination fingerprints) |
| `tests/parity/` | production-port parity tests: `trading_system.strategies` vs the frozen research runners |
| `tests/data/` | offline research data tests (survivorship Tiingo fill) |
| `scripts/` | `ci.py`, `check_forward_integrity.py`, `verify_split.py` |

The repository tracks only historical snapshots of the India V2 and U.S. V2 ledgers (`active.json`,
`manifest.json`, `ledger.sqlite`, `state.json`, CSVs, archived freeze code and early reports, from before the
14 November 2026 approved amendments). In the author's working folder the current files of those ledgers
(including archived amendment code) and the whole V4 and LV ledgers are intentionally **uncommitted
working-tree files**; never `git add`, reset, clean or reformat them. Calendars/error snapshots and data caches
are ignored.

## Setup

`scripts\ci.py --install` installs `trading_system` editable with the pins from the production
`requirements.lock`. It expects the production checkout at `..\paper-trading-demo`; set
`TS_PRODUCTION_REPO` to use another path, such as a fresh clone of `trading-desk`:

```powershell
git clone https://github.com/hkedia08/trading-desk.git
git clone https://github.com/hkedia08/trading-research.git
cd trading-research
$env:TS_PRODUCTION_REPO = "..\trading-desk"
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe scripts\ci.py --install --public-snapshot   # install + offline checks
```

In a fresh clone, use `--public-snapshot` (also accepted without `--install`). Everything runs offline:
ruff, the parity/data tests, the honest-test tests and the integrity gate in its **public-snapshot mode**.
That mode checks the two tracked V2 snapshots (archived code against their manifests, SQLite integrity,
and current code equal to the next approved pinned amendment) and V4's source hashes against its approved
pin. It prints the V4 and LV ledgers as `UNAVAILABLE` (live-only, **not verified**), and it fails on any
missing, partial or corrupt tracked ledger. It is not the live gate: without the flag, `ci.py` and
`check_forward_integrity.py` require the live ledgers and fail in a fresh clone. The forward runners need
the live ledgers and network data, so don't run them from a fresh clone.

## Forward runners (idempotent; run every 6 hours on the author's machine)

Run from this folder (`-B`: never write bytecode next to the frozen code):

```powershell
cd <path-to>\trading-research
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
.\.venv\Scripts\python.exe scripts\ci.py --public-snapshot        # the same for a fresh public clone (see Setup)
.\.venv\Scripts\python.exe -B scripts\check_forward_integrity.py  # read-only: frozen fingerprints vs manifests/pins
.\.venv\Scripts\python.exe -B scripts\verify_split.py --root . --ledgers-only   # ledger byte manifest (used for the 15 Nov 2026 split)
```

The production dashboard (`python -m trading_system ui`) shows these forward tests read-only from
this folder, and the production daily backup includes the forward-ledger folders.

---

# Research notes

The single local working folder for the Indian and U.S. research is
`trading-research/`, published at <https://github.com/hkedia08/trading-research>. `.gitignore`
excludes local Python environments, caches and secret configuration.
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

## Longer-term model comparison

The separate `honest-test\compare_trend_model.py` evaluates a fixed 200-session
trend filter against the original 5/20 crossover and buy-and-hold across the
25 indexes of the removed Day-1 one-month study using cached official 2019–2026 history. It uses next-open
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
