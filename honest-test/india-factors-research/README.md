# India multi-factor research round (pre-registered, 16 November 2026)

Plan: [`PREREGISTRATION.md`](PREREGISTRATION.md), committed at **[`21c7f13`](https://github.com/hkedia08/trading-research/commit/21c7f132e291d0975afab364ee9290ab4496d721)** (original ID 3909fdd) before any factor performance was
computed. Runner `honest-test/india_factors.py`; fundamentals data `honest-test/india_factors_data.py`; tests
`honest-test/test_india_factors.py`. Research only: production, risk limits, `var\` state, forward
runners/ledgers and amendment pins are unchanged; no scheduled job and no orders. Not investment advice.

## Bottom line

* **No factor passes the pre-registered rule.** Every DSR (118 trials) is below 0.90. Low volatility (LV) and
  the multi-factor combo (COMBO) pass every other holdout test: higher Sharpe than V0 momentum and
  NIFTYBEES, higher after-tax Calmar, after-tax CAGR above NIFTYBEES. Value (VAL) fails every test. Quality
  (QUAL) passes the Calmar and CAGR tests but not Sharpe.
* **Does the multi-factor combo beat V0 and NIFTYBEES risk-adjusted?** On the 2009–2022 holdout, yes on the
  point estimates. Sharpe was 0.70 vs 0.66 (V0) and 0.44 (NIFTYBEES); after-tax Calmar was 0.44 vs 0.38 and
  0.35. But COMBO made **less money than V0**: 16.3% vs 17.4% a year after tax. The edge is not statistically
  meaningful (DSR 0.65), and it **disappears in the sensitivity where filings are used 45 days later**
  (Sharpe 0.61 < V0's 0.66).
* **Low volatility is the most robust result.** It works over both holdouts, including the 2006–2022 window
  that contains 2008, and it needs prices only. Over 2006–2022 it made 13.6% a year pre-tax and 12.3% after
  tax, vs 11.2% / 10.5% for NIFTYBEES and 10.9% / 9.6% for V0. Its drawdown was −47% vs −60% (NIFTYBEES) and
  −73% (V0). Its weak spot: it lags strong rallies, e.g. 12.0% vs V0's 21.4% a year after tax in 2022–2026.
* **Diversification:** value's monthly *active* returns (vs the equal-weight universe) are negatively
  correlated with momentum's (−0.33 on the holdout), as the AQR literature predicts. LV and QUAL are mildly
  positively correlated with momentum (+0.40 to +0.42). Raw monthly returns of every portfolio are 0.75–0.94
  correlated: these are all long-only Indian equities.
* **Value is a 2021–2026 story.** VAL lost 64.6% peak-to-trough in the holdout and earned 9.9% a year after
  tax, below NIFTYBEES. It then returned 25.5% a year after tax in the already-seen 2022–2026 window (the
  PSU/value rally).

## Data coverage (what point-in-time fundamentals exist)

* **Source:** NSE's own quarterly and annual results filings, with the **exchange broadcast timestamp**.
  These are HTML pages for 2005–2017 and XBRL from 2018, including SEBI integrated filings from 2025.
  Standalone figures only, used from the calendar day **after** the latest public timestamp.
* **No usable fundamentals before 2008:** filings before January 2008 carry no timestamp, so they are never
  used. Value has ≥80% coverage from Feb-2008; quality and the combo from Apr-2009. So the fundamental
  factors are tested only from May-2009. Low volatility uses the full 2006–2026 price history.
* 34,445 filings in scope: 32,602 parsed, 1,769 no longer served by NSE, 74 empty. 865 of 895 symbols are
  covered, including later-delisted ones. No filing is public on or before its own period end. The median
  public lag is 29–55 days.
* **Coverage** (share of the ~190-name universe with every input): about 80–86% for 2009–2016. It falls to
  42–69% for 2017–2020, when NSE lists many transition-era quarters with no document. It recovers to
  62–84% for 2021–2026. Full table: PREREGISTRATION §4a and `coverage_by_month.csv`.
* NSE's records contain company data-entry errors: face value or paid-up capital mis-keyed, and FY2016–17
  reserves entered in crore under a lakh header. These were found by inspecting input values, not returns,
  and fixed by the rules in PREREGISTRATION §4a before the run. The reviewer spot-checked 10 random
  (symbol, date) pairs against the raw filings; all matched.
* **No balance-sheet or gross-profit data before 2018**, so gross profitability and leverage could not be
  tested. Quality = ROE + earnings stability.

## Results

INR 10 lakh accounts, total-return proxy, frozen cost model, Indian capital-gains tax at current rates paid
yearly plus tax on liquidation at the end. Sharpe is in excess of the cash sleeve. DSR is pre-tax, 118 trials.

### A_common — holdout for every factor (fills 2009-05-04 – 2022-11-30; never evaluated before)

| Account | CAGR pre-tax | CAGR after tax | Vol | Sharpe | Max DD | Calmar (after tax) | Worst 12m | Turnover/yr | DSR |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| LV low volatility | 16.88% | 15.23% | 14.0% | **0.72** | **−29.8%** | **0.51** | −22.0% | 1.4x | 0.68 |
| VAL value | 11.51% | 9.93% | 26.1% | 0.30 | −64.6% | 0.15 | −44.3% | 2.9x | 0.14 |
| QUAL quality | 16.35% | 14.57% | 16.8% | 0.60 | −32.6% | 0.45 | −27.8% | 2.1x | 0.51 |
| COMBO (VAL+QUAL+MOM+LV) | 18.73% | 16.35% | 17.6% | 0.70 | −35.2% | 0.44 | −28.9% | 2.7x | 0.65 |
| V0 momentum (benchmark) | **20.10%** | **17.43%** | 21.4% | 0.66 | −43.7% | 0.38 | −29.6% | 4.5x | — |
| NIFTYBEES buy-and-hold | 13.56% | 12.63% | 17.1% | 0.44 | −36.3% | 0.35 | −29.7% | — | — |
| EW universe (~190 names) | 12.43% | 11.02% | 19.9% | 0.36 | −46.5% | 0.23 | −37.5% | 2.3x | — |

### A_full — low volatility on the momentum round's holdout (fills 2006-04-03 – 2022-11-30)

| Account | CAGR pre-tax | CAGR after tax | Vol | Sharpe | Max DD | Calmar (after tax) | DSR |
|---|---:|---:|---:|---:|---:|---:|---:|
| LV | 13.55% | 12.34% | 17.0% | 0.44 | −47.3% | 0.26 | 0.27 |
| V0 momentum | 10.92% | 9.60% | 23.7% | 0.27 | −73.0% | 0.13 | — |
| NIFTYBEES | 11.22% | 10.48% | 21.2% | 0.29 | −59.7% | 0.18 | — |
| EW universe | 7.13% | 6.49% | 22.4% | 0.12 | −70.6% | 0.09 | — |

(V0 and NIFTYBEES reproduce the momentum v2 round exactly.)

### B — second look (fills 2022-12-01 – 2026-11-05; period already inspected for momentum)

| Account | CAGR pre-tax | CAGR after tax | Max DD | Calmar (after tax) |
|---|---:|---:|---:|---:|
| LV | 12.60% | 11.96% | −18.0% | 0.66 |
| VAL | 28.88% | 25.45% | −23.5% | 1.08 |
| QUAL | 16.71% | 14.94% | −25.8% | 0.56 |
| COMBO | 20.53% | 18.19% | −23.8% | 0.77 |
| V0 momentum | 24.56% | 21.36% | −35.6% | 0.60 |
| NIFTYBEES | 8.05% | 7.41% | −15.2% | 0.49 |
| EW universe | 15.17% | 13.91% | −23.5% | 0.59 |

Window C (2021-04-01 – 2026-11-05) vs the UTI Nifty200 Momentum 30 index fund, after tax: fund 12.1%;
LV 12.6%, VAL 23.0%, QUAL 12.1%, COMBO 18.3%, V0 22.3%, NIFTYBEES 9.7% (`results.csv`).

### Decision rule (PREREGISTRATION §8, A_common) — all FAIL

| Factor | (a) DSR ≥ 0.90 | (b) Sharpe > NIFTYBEES & V0 | (c) after-tax Calmar > both | (d) after-tax CAGR ≥ NIFTYBEES | (e1)/(e2) B consistency | Verdict |
|---|---|---|---|---|---|---|
| LV | **no (0.68)** | yes | yes | yes | yes / yes | FAIL |
| VAL | **no (0.14)** | no | no | no | yes / yes | FAIL |
| QUAL | **no (0.51)** | no | yes | yes | yes / yes | FAIL |
| COMBO | **no (0.65)** | yes | yes | yes | yes / yes | FAIL |

### Correlations (`correlations.csv`)

Monthly returns on A_common (163 months) are 0.75–0.94 correlated across all portfolios. Monthly **active**
returns (each minus the EW universe):

| | LV | VAL | QUAL | COMBO | V0 | NIFTYBEES |
|---|---:|---:|---:|---:|---:|---:|
| LV | 1 | −0.54 | 0.75 | 0.70 | 0.42 | 0.82 |
| VAL | | 1 | −0.57 | −0.16 | **−0.33** | −0.39 |
| QUAL | | | 1 | 0.66 | 0.40 | 0.62 |
| COMBO | | | | 1 | 0.56 | 0.59 |
| V0 | | | | | 1 | 0.25 |

The first month (May 2009, the post-election rally) is influential. Without it, which was the run's
original output before the review fix, LV–V0 is 0.20 and COMBO–V0 is 0.42; VAL–V0 is −0.38. Over F_common
(2009–2026) VAL–V0 is −0.25 and LV–V0 is +0.23.

### Crash windows (peak-to-trough drawdown inside the window, full-period accounts, pre-tax)

| Window | LV | VAL | QUAL | COMBO | V0 | NIFTYBEES | EW |
|---|---:|---:|---:|---:|---:|---:|---:|
| 2008 GFC (Jan 2008 – Mar 2009) | **−47.3%** | — | — | — | −73.0% | −59.7% | −70.6% |
| 2010-11 slide | −16.4% | −54.0% | −29.1% | −35.0% | −32.1% | −27.3% | −42.9% |
| 2013 taper tantrum | −13.1% | −38.6% | −11.2% | −26.8% | −19.7% | −13.0% | −23.0% |
| 2015-16 correction | −13.9% | −37.7% | −12.0% | −20.6% | −28.1% | −21.6% | −24.1% |
| 2018-19 mid/small-cap fall | −13.2% | −37.7% | −15.5% | −17.0% | −26.1% | −14.1% | −27.0% |
| 2020 COVID crash | −29.8% | −41.5% | −32.6% | −29.3% | −37.9% | −36.3% | −38.5% |
| 2022 rate-hike drawdown | −12.2% | −25.1% | −23.3% | −21.5% | −29.0% | −15.7% | −20.8% |
| 2024-25 correction | −16.8% | −22.1% | −23.8% | −23.3% | −29.3% | −14.2% | −22.1% |

The 2008 row is from the 2006 start (LV, V0, NIFTYBEES, EW); the other rows are from the 2009 start
(`crash_windows.csv`, which also has window returns).

### Sensitivity (not a trial): fundamentals usable 45 days after broadcast (A_common, `sensitivity.csv`)

COMBO falls to 17.0% pre-tax / 14.7% after tax, Sharpe 0.61, DSR 0.52. That is below V0's Sharpe 0.66, so
COMBO's risk-adjusted edge depends on fast use of filings. QUAL is 16.3%, Sharpe 0.59; VAL is 10.8%,
Sharpe 0.27. LV is unchanged (prices only).

## Honest accounting

* **Trials:** 114 prior + LV, VAL, QUAL, COMBO = **118** (the DSR count now). V0, NIFTYBEES, EW and the
  index fund are benchmarks.
* **Before the pre-registration commit:** the download, a coverage audit and an inspection of input-value
  distributions (no returns). The data-error rules in §4a, the 80% coverage gate and the starts were fixed
  from those checks.
* **Run 1** crashed before producing any result: `rank()` failed on a named index (fix [`546f529`](https://github.com/hkedia08/trading-research/commit/546f529e229c271c2f534a77e0504f701a1581e7), original ID fd3fadc; test added).
  **Run 2** is the result. `run_log.json` has both runs with Git HEAD and code hash.
* **Look-ahead check:** rerunning with prices and filings truncated at 2014-12-31 and at 2022-11-30
  reproduces all 22 holdout accounts (max relative difference 5e-15) and 428 / 903 monthly holdings. It
  cannot detect retrospective changes to NSE's database (see below).
* **After the review:** correlations now include the first month, and survival coverage is weighted by
  company-months. Neither changes any registered result. The audit files were regenerated with those
  weights; the gate starts are unchanged.

## Independent review (GPT-6.1 Sol)

Verdict: *"Yes, conditionally on the cached data: no factor passes the pre-registered rule, and the headline
numbers reproduce. LV/COMBO's descriptive advantages are real within this simulation, not demonstrated
investable superiority. I found no verdict-changing coding defect."* It independently reproduced all four
DSRs (0.677 / 0.139 / 0.505 / 0.645) and checked:
* timestamp handling and the strict before-signal admission;
* that the Q4 derivation, reserves repair and share fallbacks use only already-public data;
* that the factor accounts use the same costs and tax code as the momentum round;
* `decide()` against §8, and the commit order.

| Severity | Finding | Action |
|---|---|---|
| MAJOR | NSE lists/documents were fetched in Nov 2026; a document silently replaced since then while keeping its old timestamp cannot be detected (the truncation check does not prove authentic vintages) | **Disclosed.** Not fixable with free data; future rounds should keep timestamped snapshots |
| MAJOR | "Missing filings mildly flatter factors" (PREREGISTRATION §4a) was not established: the survival comparison averaged monthly percentages | **Fixed and corrected:** weighted by company-months, holdout coverage is 72% (later-stopped names) vs 71% (survivors) for all four inputs. The direction and size of any missing-data bias are **unknown**, not "mild flattering". The coverage of the COMBO factor falls to 34% in some months |
| MAJOR | Names that stop trading stay at their last price (inherited from the momentum round) | **Disclosed.** Stale positions were 1.8% (LV), 3.6% (QUAL) and 5.2% (EW) of terminal equity. Writing them to zero lowers QUAL's pre-tax CAGR from 16.35% to 16.03% and EW's from 12.43% to 11.99%. Historical drawdowns are not repaired |
| MINOR | Correlations dropped the first month | **Fixed** (163 months; see the correlations section) |
| MINOR | COMBO's Sharpe edge does not survive the 45-day-lag sensitivity | **Reported** above and in the bottom line |
| MINOR | Pre-tax terminal value has no exit costs; after-tax does (inherited) | **Disclosed.** Small; does not affect any verdict |

## Recommendation (plain English)

* **No production change, and nothing qualifies for a forward paper test under the pre-registered rule.**
* If you want to watch one factor with no money at risk, the only defensible candidate is **low
  volatility**. It is simple, needs prices only (no filing-date risk) and had the smallest or near-smallest
  drawdown in every crash window except 2024-25. It beat NIFTYBEES and V0 risk-adjusted in both holdouts, including
  2006–2022. But its DSR is 0.68, it badly lags momentum in strong bull markets, and LV was already known to
  work in the U.S. study. Adding it to the forward runs is your decision; no forward test was created.
  **Update 16 Nov 2026:** the user approved it; it now runs as `honest-test/india_forward_lv_paper.py`
  (ledger `honest-test/india-forward-lv/`), unchanged from this pre-registration.
* The multi-factor combo is not worth it: it has lower returns than V0, a fragile edge, and depends on noisy
  free filings data.
* Value is not worth it on this evidence: it had deep drawdowns, and its recent strength is the
  already-seen PSU rally.

## Limitations

Free exchange data only; NSE's database as of Nov 2026, with company data-entry errors repaired by
pre-registered rules. Standalone, EPS-based value/quality; no cash flow, gross profit or leverage before
2018. Coverage holes in 2017–2020. Delisted names are marked at their last price. Current tariffs and tax
rates are applied to the past; dividend income tax and statutory bonus-share tax lots are not modelled. The
DSR is approximate.

Reproduce (caches `.india-v2-data-cache` and `.india-factors-data-cache` are gitignored):

```powershell
cd honest-test
python -B india_v2_data.py                     # prices (momentum v2 round)
python -B india_factors_data.py --membership --download --records   # ~5 h cold, resumable
python -B india_factors.py --audit             # coverage only
python -B india_factors.py                     # ~35 min
python -m pytest -q test_india_factors.py
```
