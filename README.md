# Trading research (paper only)

Paper-only research into one question: **can a simple, rules-based strategy beat just holding a
broad index fund (NIFTYBEES in India, SPY in the U.S.) after realistic trading costs and taxes?**

Since 9 November 2026, each research round has fixed its rules, data, holdout window and pass/fail test in a
pre-registration committed before any performance was computed. The earlier studies were exploratory. Every
inspected variant is counted in a deflated Sharpe ratio (DSR), and failures are reported as fully as successes.
**No broker connection and no real orders, ever.** Nothing here is investment advice.

## What the research found

**No pre-registered round has found a strategy that passes its own test.** By the last round (16 November 2026)
the DSR counted 118 trials, including the earlier exploratory ones.

**Pre-registered rounds**

| Study | Question | Result |
|---|---|---|
| [U.S. price-only strategies](honest-test/us-strategy-research/README.md) (9 Nov 2026) | Can a price-only strategy beat holding SPY? | **No.** None of the 3 pre-registered finalists beat SPY on the 2023–2026 holdout, and none reached DSR > 0.9. |
| [U.S. SEC fundamentals](honest-test/us-sec-research/README.md) (10 Nov 2026) | Do SEC-filing profitability, quality and earnings-drift signals help? | **Still no.** None beat SPY or matched it with materially lower drawdown (101 trials). |
| [India momentum v2](honest-test/india-momentum-v2-research/README.md) (11–12 Nov 2026) | Do crash filters or volatility targeting improve stock momentum after tax? | **No variant passes.** On the 2006–2022 holdout the baseline earned 9.6%/yr after tax versus 10.5% for NIFTYBEES, with a −73% drawdown. Crash filters cut drawdowns but cost return. |
| [Intraday, India and U.S.](honest-test/intraday-research/README.md) (13 Nov 2026) | Do simple intraday rules survive costs? | **No.** 0 of 8 pass. Costs exceed the gross edge of every rule but one, and that one trailed holding SPY. |
| [India factors](honest-test/india-factors-research/README.md) (16 Nov 2026) | Do low volatility, value, quality or a combination work? | **None passes** (every DSR < 0.90). Low volatility is the most robust: 12.3%/yr after tax versus 10.5% for NIFTYBEES over 2006–2022, with a −47% versus −60% drawdown, but DSR 0.68. |

**Earlier exploratory studies** (some specified in the research log before evaluation; most use windows that had
already been inspected)

| Study | Question | Result |
|---|---|---|
| [Survivorship bias](honest-test/README.md#survivorship-bias-measurement-8-november-2026-four-new-trials) (8 Nov 2026) | How much does testing on today's listings flatter momentum? | **A lot in the U.S.:** 79% with point-in-time S&P 500 members versus 160% with today's members (Dec 2022 – Nov 2026). Negligible in India. |
| [Earlier momentum and trend studies](honest-test/README.md) (up to 8 Nov 2026) | Index timing, trend filters, momentum portfolios | **Exploratory; no proven edge.** For example, 80% SPY / 20% momentum beat SPY by only 0.77 percentage points, with worse Sharpe and drawdown. |

**Limitations.**
- The data are free (Yahoo, NSE archives, SEC filings), and prices are dividend-adjusted proxies. Paper accounts
  use fractional units, so their fills are not executable broker trades.
- Only the stated holdout windows are fresh: several earlier windows had already been inspected.
- The early studies use current-listing universes, which have the survivorship bias measured above.
- Free Indian intraday history is short (about 3 years of hourly bars), so a "fail" there means "no large edge".
- The later Indian studies model capital-gains tax at current rates. The U.S. studies model no taxes.
- A forward paper test can observe a strategy for months, but it cannot prove an edge.
- **AI assistance:** the research was carried out with an AI assistant. The India momentum v2, intraday and India
  factors pre-registrations name it and the separate AI model that reviewed the results. Approvals of
  forward-test amendments are recorded in
  [`honest-test/forward_amendment_pins.json`](honest-test/forward_amendment_pins.json).

## Forward paper tests: four runners, two public snapshots

Four frozen runners observe pre-registered designs forward in time. Each runner refuses to touch its ledger if its
config or code changed without a pinned, approved amendment.

| Forward test | Runner (`honest-test/`) | Paper accounts | In this repository |
|---|---|---|---|
| India V2 | `india_forward_paper.py`, run through `india_forward_v2_guard.py` | buffered top-30 stock momentum, ETF dual momentum, NIFTYBEES buy-and-hold; INR 10 lakh each | historical snapshot `v2-20261108T172659-0f688cf31e0a` (frozen 8 Nov 2026) |
| U.S. V2 | `us_forward_paper.py` | ETF dual momentum, 80% SPY / 20% stock momentum, SPY buy-and-hold; USD 100,000 each | historical snapshot `20261108T181106-6633ad399979` (frozen 8 Nov 2026) |
| India V4 | `india_forward_v4_paper.py` | V4 (Nifty SMA200 regime filter + 20% volatility target), V0 momentum control, NIFTYBEES | not published |
| India LV | `india_forward_lv_paper.py` | low-volatility top 30, V0 momentum control, NIFTYBEES | not published |

The two V2 snapshots are **freeze-time records**: frozen config and code, manifest and initial targets. They
contain no daily marks or fills, so they say nothing about forward performance. Both V2 runners were amended after
these snapshots (approved 14 November 2026). The current V2 ledgers and the V4 and LV ledgers are **private live
ledgers** on the author's machine. They are not published, and no forward results are reported here. Designs and
rules: [India V2](honest-test/README.md#frozen-indian-forward-paper-test),
[U.S. V2](honest-test/README.md#frozen-us-forward-paper-test),
[India V4](honest-test/README.md#frozen-india-v4-forward-paper-test-12-november-2026-no-new-backtest-trials),
[India LV](honest-test/README.md#lv-forward-paper-test-approved-16-november-2026).

## Relation to Trading Desk

[hkedia08/trading-desk](https://github.com/hkedia08/trading-desk) is the main application (package
`trading_system`). This research was split out of it on 15 November 2026, with its Git history. Trading Desk never
imports this repository. This repository imports `trading_system`, and `tests/parity/` checks that Trading Desk's
strategy ports match the frozen research runners. On the author's machine, Trading Desk's dashboard shows the
forward tests read-only from a local checkout of this repository.

## Quickstart (fresh public clone, offline checks)

```powershell
git clone https://github.com/hkedia08/trading-desk.git
git clone https://github.com/hkedia08/trading-research.git
cd trading-research
$env:TS_PRODUCTION_REPO = "..\trading-desk"
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe scripts\ci.py --install --public-snapshot   # install + offline checks
```

This installs `trading_system` with Trading Desk's pinned requirements, then runs offline checks: ruff, the
parity/data tests, the research tests, and the forward-test integrity gate in **public-snapshot mode**. That mode
verifies the two tracked V2 snapshots and checks V4's source hashes against its approved pin. It prints the V4
and LV ledgers as `UNAVAILABLE` (**not verified**). The summary line ends with
`(public snapshot: live-only ledgers not verified)`. Tested on Windows with Python 3.12; other platforms are
untested. Details are under [Setup](#setup).

## Layout

| Path | What |
|---|---|
| `honest-test/` | research modules, studies and results; the frozen forward runners and their ledgers (same relative layout as before the split, so frozen code hashes and relative paths are unchanged) |
| `honest-test/india-forward/` | India V2 forward ledger: tracked historical snapshot only (runner `india_forward_paper.py`, run through `india_forward_v2_guard.py`) |
| `honest-test/us-forward/` | U.S. V2 forward ledger: tracked historical snapshot only (runner `us_forward_paper.py`) |
| `honest-test/india-forward-v4/` | India V4 forward ledger: private, not in the repository (runner `india_forward_v4_paper.py`) |
| `honest-test/india-forward-lv/` | India low-volatility (LV) factor forward ledger: private, not in the repository (runner `india_forward_lv_paper.py`; approved 16 Nov 2026) |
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
`TS_PRODUCTION_REPO` to use another path, such as a fresh clone of `trading-desk` (see
[Quickstart](#quickstart-fresh-public-clone-offline-checks)).

In a fresh clone, use `--public-snapshot` (also accepted without `--install`). Everything runs offline:
ruff, the parity/data tests, the honest-test tests and the integrity gate in its **public-snapshot mode**.
That mode checks the two tracked V2 snapshots: archived code against their manifests, SQLite integrity, and
that the ledger's single state row has an `accounts` object whose names equal the manifest's `accounts` list
and only the freeze field its runner writes (India `freeze_date`, U.S. `freeze_at_ist`), equal to the manifest's
value. These are consistency checks, not proof of authenticity. It also requires current code to equal the next
approved pinned amendment, and checks V4's source hashes against its approved pin. It prints the V4 and LV
ledgers as `UNAVAILABLE` (live-only, **not verified**), and it fails on any missing, partial or corrupt tracked
ledger. It is not the live gate: without the flag, `ci.py` and
`check_forward_integrity.py` require the live ledgers and fail in a fresh clone.

## Forward runners (author's machine only)

These need the private live ledgers and network data, so they do not work from a fresh clone. On the author's
machine a scheduled task runs them: daily at 19:00 IST at first (7 November 2026), then every 6 hours (from the
8 November V2 runners). Each run records at most one row per completed exchange session, so the frequency does
not change results. Run from this folder (`-B`: never write bytecode next to the frozen code):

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

On the author's machine, Trading Desk's read-only dashboard (`python -m trading_system ui`) shows these forward
tests from this folder (`[paths] research_dir`), and its daily backup includes the forward-ledger folders.

## Repository history

Split out of the production repository (now [hkedia08/trading-desk](https://github.com/hkedia08/trading-desk))
on 15 November 2026 with full Git history (`git filter-repo` of `honest-test/`, `all-index-month/` and the root
one-offs). Some study READMEs cite commit IDs from the original, unpublished history; each README links them to
their public equivalents.

**Cleanup, 21 November 2026:** removed the Day-1 root scratch files (fictional `demo.py`, the
`check_nifty_*` one-month Nifty examples and their CSV/JSON outputs), the early `all-index-month/` study,
the ignored third-party `backtesting.py/` clone, and the three superseded V1 forward versions (India
`20261107T152756-16d19d8bf6e3`, U.S. `20261107T160425-e3822d333a08` and `20261108T173610-b1b054388c6f`;
none ever recorded a fill; `superseded.json` keeps their record). Everything tracked is recoverable from
Git history at [`26298e8`](https://github.com/hkedia08/trading-research/commit/26298e848d29792f3cbcf6240df70cea2f7a9894)
(the commit before the cleanup). The 45 official NSE index reports that the `honest-test/all-index-ml` and
trend-model studies use were moved into `honest-test/all-index-ml/source/` (bytes and SHA-256 unchanged).

---

# Research notes (recorded 6–8 November 2026)

*These notes are kept as written on those dates. Schedules, "pending" fills and versions in them describe the
state at the time; see the top of this README for the current summary.*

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
