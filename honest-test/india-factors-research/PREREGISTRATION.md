# India multi-factor research round — pre-registration

Written **16 November 2026, before any factor portfolio performance was computed**, and committed to Git
before the evaluation run (the commit hash is the proof of ordering). Before this file was committed only
the fundamentals download (`india_factors_data.py`), a **coverage audit** (`india_factors.py --audit`:
how many top-200 names have each factor input at each month-end) and an inspection of raw input values
(E/P, B/P, ROE, stability quantiles and extremes at four dates, which exposed the data-entry errors in §4a)
were run — no portfolio returns, no factor returns, no information coefficients. Research only: production (`trading_system/strategies`, risk limits,
`var\` state), the forward runners/ledgers (`india-forward`, `india-forward-v4`, `us-forward`) and their
amendment pins are not touched. If something passes, the output is a written recommendation for a **forward
paper test**; the user decides.

Researcher: AI assistant (Claude Opus 5.5). Independent review after the results: a GPT-6.1 Sol sub-agent.

## 1. Question and hypotheses

Top quant managers (AQR, Man AHL) publish factor research — value, quality/profitability, low risk,
momentum and their combination — rather than code. Does the AQR-style recipe work for liquid Indian stocks
after Indian costs and capital-gains tax, and does a multi-factor portfolio beat the repository's frozen
momentum rule (V0) and simply buying NIFTYBEES on a risk-adjusted basis?

Directional hypotheses, stated before running (from the literature and from general knowledge of Indian
factor indices — see §2 for what that knowledge contaminates):

* **H1 (low volatility).** The lowest-volatility names have lower volatility and drawdowns than NIFTYBEES
  and V0 with similar or better risk-adjusted returns (Frazzini & Pedersen 2014; Blitz & van Vliet 2007).
* **H2 (value).** Cheap stocks (earnings and book yield) beat the equal-weight universe over the long run
  with long losing spells (Fama & French 1992; Asness, Moskowitz & Pedersen 2013).
* **H3 (quality).** Profitable, stable-earnings companies have smaller drawdowns than the universe at a
  similar return (Asness, Frazzini & Pedersen 2019, "Quality minus junk"; Novy-Marx 2013).
* **H4 (diversification).** Value's active returns are negatively correlated with momentum's
  (Asness et al. 2013), so a combination has a higher Sharpe ratio than either.
* **H5 (combo).** The pre-declared multi-factor combination has a higher Sharpe ratio and Calmar ratio than
  V0 and NIFTYBEES, possibly with a lower CAGR than V0.

"Nothing passes; keep V0 / buy the index" is an acceptable conclusion.

## 2. What has already been seen (plain disclosure)

* **Never evaluated in this repository on Indian data:** low volatility, value, quality, any combination.
* **Low volatility was evaluated on the U.S. S&P 500** (`us-strategy-research`, `us-sec-research`): it had
  the best train-window DSR but lagged in the later windows. That result is known to the researcher.
* **V0 momentum** (the frozen rule) was evaluated on window A (2006-04 – 2022-11) and window B
  (2022-12 – 2026-11) in `india-momentum-v2-research`: holdout 10.9% pre-tax / 9.6% after tax vs NIFTYBEES
  11.2% / 10.5%; B 24.6% vs 8.1%. V0 is a **benchmark** here, not a trial.
* **General knowledge** that shaped the hypotheses (the researcher's recollection, not verified here): NSE
  publishes factor indices (Nifty200 Quality 30, Nifty100 Low Volatility 30, Nifty200 Value 30, Nifty Alpha
  Low-Volatility 30) whose fact sheets show the low-volatility and quality indices beating the Nifty 50 with
  lower drawdowns over long periods, and value lagging in the late 2010s and rallying with PSU stocks in
  2021–2024. The designs below are textbook definitions restricted by data availability, not mined from this
  data. There is no tuning window because nothing is tuned: every parameter is fixed here.
* **Windows.**
  * **A_common (primary, holdout for every factor):** fills from the first month-end at which all three
    fundamental factors pass the coverage gate (§4a) through 2022-11-30.
  * **A_full (low volatility only):** fills 2006-04-03 – 2022-11-30, the same holdout as the momentum round
    (price-only factor; fundamental data starts later).
  * **B second look:** fills 2022-12-01 – 2026-11-05. Not yet evaluated for these factors, but the period
    has been inspected many times for momentum and its market history (2023–24 small-cap / PSU / value
    rally) is known — consistency only, weak evidence.
  * **F_common / F_full:** A + B as one account (descriptive; crash windows measured here).
  * **C:** Nifty200 Momentum 30 index-fund window 2021-04-01 – 2026-11-05 (as in the momentum round).

## 3. Trial count for the Deflated Sharpe Ratio

Prior documented specifications: **114** (`honest-test/intraday-research`: "DSR count now 114"). New trials:
**LV, VAL, QUAL, COMBO = 4. Total = 118.** V0, NIFTYBEES, the equal-weight universe and the index fund are
benchmarks, not trials; pre/after tax, windows and the sensitivity are evaluations of the same four designs.
Trial-Sharpe dispersion: max(standard deviation of the four factors' daily excess Sharpe ratios in the
window, 0.0144 daily) — the momentum round's convention. The DSR is approximate (trials are correlated).

## 4. Data

### Prices, universe, costs (reused unchanged from the momentum v2 round)

Point-in-time NSE bhavcopies 2005-01-03 – 2026-11-05 including later-delisted names; ETFs/fund units
excluded; BSE corporate actions + the pre-registered split inference; total-return proxy with dividends;
partial-session rule (75%); NIFTYBEES official prices with VWAP benchmark fills; Nippon India Liquid Fund
NAV as the LIQUIDBEES cash sleeve (previous-session NAV at the open); UTI Nifty200 Momentum 30 Index Fund
(Direct) NAV. Everything is built by `india_momentum_v2.build_data` from the same cache (copied, not
re-downloaded). See `india-momentum-v2-research/PREREGISTRATION.md` §4–§4a.

### Fundamentals (new): NSE's own filings, point in time

`india_factors_data.py` (read-only use of NSE's public filings API, production client settings):

* **Source.** `/api/corporates-financial-results?period=Quarterly` lists every quarterly result a company
  filed since 2005 with the **exchange broadcast timestamp** and a link to the filed numbers — a structured
  HTML page (2005–2017) or the XBRL instance (2018 – Dec-2024 quarter). From the March-2025 quarter results
  are filed as SEBI's *Integrated Filing (Financials)* (`/api/integrated-filing-results`, XBRL). In the HTML
  era NSE lists the **March quarter only as an annual (cumulative) result**, and reserves (book value) are
  reported with annual results, so standalone **annual** results (`period=Annual`, fiscal years ending up to
  2019-03-31) are also used; from 2018 the March-quarter XBRL also reports the full year (used likewise).
* **Point in time.** A filing's public time = the **latest** of the timestamps NSE gives for the row
  (broadcast, dissemination, filing/creation; revisions: also the revision time), in IST. It is usable for a
  signal at a month-end close **only if that timestamp's calendar date is strictly before the signal date**
  (so a result broadcast on the evening of the signal day is not used, although it would be known before the
  next-open fill). Rows without any timestamp — every filing before January 2008 — are never used. Later
  revisions/restatements of a quarter replace the earlier filing only from their own public date. Period
  ends come from the filed document (list metadata as fallback).
* **Basis.** **Standalone** quarterly statements only: consolidated quarterly results were optional before
  FY2019-20, so standalone is the only basis consistent over 2008–2026 (holding companies are understated).
* **Scope.** Symbols ever in the monthly top-200 liquidity / price >= INR 50 set from 2007-10-31 (895,
  including later-delisted names); filings broadcast from ~3 years before the symbol's first such month to
  its last. Documents are stored with SHA-256 and re-parsed offline.
* **Fields.** Basic EPS (INR per share; after extraordinary items / continuing and discontinued
  operations), face value, paid-up equity capital, and "reserves excluding revaluation reserves" (reported
  with annual/Q4 results in both the HTML and XBRL formats). There is **no consistent balance-sheet data
  (assets, debt) before 2018 and no gross-profit line**, so gross profitability and leverage cannot be
  tested over the holdout; they are not used.

### 4a. Coverage audit and data rules fixed before any performance

From `data_coverage.json` / `coverage_by_month.csv` (`india_factors.py --audit`; no returns were computed):

* **Documents.** 34,445 standalone quarterly/annual filings in scope with a public timestamp: 32,602
  parsed (19,937 HTML, 12,665 XBRL), 1,769 no longer served by NSE (HTTP 404), 74 empty/unparseable. 865 of
  the 895 symbols have at least one usable filing. **No filing has a public timestamp on or before its own
  period end.** Median public lag 29–55 days after the period end by year (95th percentile 56–93 days,
  except 2015–16 where Ind-AS restated comparatives were re-filed a year later; those restatements are used
  only from their own public date). 82 filings' list period end differs from the document's; the document's
  is used.
* **Data errors found by inspecting input values (not returns) and the rules fixed for them:**
  1. Fourth quarters: when exactly one quarter of a fiscal year has no quarterly filing, its EPS = annual EPS
     − the other three quarters (split-adjusted; approximate when the share count changed in the year).
  2. Book value: reserves come from quarterly or annual filings; a reserves value of 0 is "not reported"
     (missing). Book per share = (paid-up capital + reserves) / shares, shares = paid-up / face value, but
     **net profit / basic EPS of the same filing** when the capital fields are blank/zero or disagree with it
     by more than 1.5x (e.g. HDFC FY2014 keyed face value 32,110; Vedanta FY2019 face value 372). Paid-up
     capital and shares fall back to the newest public filing that has them.
  3. Reserves keyed in crore under a "Rs. in lakhs" header (common in FY2016–17 annual pages, e.g. HDFC,
     TCS): positive reserves below 1/20 of the company's largest accepted reserves of the previous 3 years
     are multiplied by 100 if that lands within 0.5x–3x of that maximum, otherwise ignored (the next older
     accepted book value within 550 days is used).
  4. Implausible inputs are missing: E/P outside [−1, 1], B/P outside [0.01, 5], ROE outside [−100%, 200%].
* **Coverage** (share of the eligible universe, ~190 names, with every input of the factor; yearly mean / min):

  | Year | VAL | QUAL | COMBO |
  |---|---|---|---|
  | 2008 | 0.83 / 0.68 | 0.02 / 0.00 | 0.02 / 0.00 |
  | 2009 | 0.86 / 0.83 | 0.79 / 0.64 | 0.79 / 0.64 |
  | 2010–2015 | 0.82–0.86 / ≥0.77 | 0.79–0.85 / ≥0.76 | 0.79–0.85 / ≥0.75 |
  | 2016 | 0.81 / 0.77 | 0.79 / 0.73 | 0.78 / 0.73 |
  | 2017 | 0.69 / 0.51 | 0.67 / 0.53 | 0.65 / 0.49 |
  | 2018 | 0.48 / 0.36 | 0.47 / 0.35 | 0.45 / 0.35 |
  | 2019 | 0.57 / 0.36 | 0.42 / 0.34 | 0.42 / 0.34 |
  | 2020 | 0.67 / 0.52 | 0.58 / 0.37 | 0.58 / 0.37 |
  | 2021–2023 | 0.67–0.77 / ≥0.46 | 0.62–0.68 / ≥0.44 | 0.62–0.67 / ≥0.43 |
  | 2024–2026 | 0.76–0.84 / ≥0.69 | 0.70–0.82 / ≥0.63 | 0.69–0.81 / ≥0.63 |

  The 2017–2020 hole is NSE's: during the HTML→XBRL transition many quarters (e.g. TCS Mar-2018 and Jun-2018)
  are listed with no document at all. In such months a factor portfolio is chosen from the names that have
  every input (never fewer than ~65). **Survivorship check:** names that later stopped trading have slightly
  lower coverage than survivors (E/P 79% vs 86%, B/P 79% vs 80%, ROE 69% vs 76%, stability 68% vs 76%), so
  missing filings mildly flatter the fundamental factors (failing companies are under-represented).
* **Coverage gate and starts.** A factor starts at the first month-end at which its coverage is >= 80%:
  LV 2006-03-31 (prices only; first fill 2006-04-03), VAL 2008-02-29, QUAL and COMBO 2009-04-29. **A_common
  therefore runs from the first fill after the 2009-04-29 signal to 2022-11-30 (~13.6 years)** and A_full
  (LV only) from 2006-04-03. VAL's 2008-02 start only sets its buffer state before A_common.

## 5. Factor definitions (fixed; each run once)

Common: month-end signal at the close of the last session of the month; fill at the next session's open;
long-only, cash-funded, fractional units; **top 30 equal weight (1/30), buffer: incumbents ranked within the
top 60 are kept** (as V0); unfilled slots stay in uninvested cash (as V0). Universe at each signal date
(the frozen V0 universe and data-quality filters, without the momentum requirement): top 200 by 63-session
average traded value among names with an as-traded close >= INR 50, with 253 complete closes, 63-session
volatility <= 80% and no +50%/-60% jump in the last year. Cross-sectional z-scores are computed within this
universe after winsorizing each raw input at its 2.5th/97.5th percentiles; a composite is the mean of its
parts' z-scores and needs **every** part. Ranking: higher score first, ties by symbol.

Per-share fundamentals are put on the basis of the split-adjusted price: each filing's EPS/book per share
is multiplied by the split factor at its public date and divided by the split-adjusted close at the signal
date (only splits/bonuses between the filing and the signal date matter; dividends do not adjust value).

* **LV — low volatility.** Score = −(annualized standard deviation of 252 daily total-return returns).
  Prices only; starts with the first fill on/after 2006-04-03.
* **VAL — value.** Mean z of **E/P** = trailing-twelve-month EPS (sum of the four newest consecutive
  standalone quarters; the newest quarter ended within 200 days of the signal date; quarters 80–100 days
  apart) / price, and **B/P** = book value per share / price, where book = paid-up capital + reserves
  excluding revaluation reserves from the newest filing reporting reserves whose period ended within 550 days
  (book per share = book x face value / paid-up capital; book <= 0 -> missing). Negative E/P is kept (ranks
  low).
* **QUAL — quality.** Mean z of **ROE** = TTM EPS / book per share (book > 0) and **earnings stability** =
  −(standard deviation / mean absolute value) of the eight newest consecutive quarterly EPS (split-adjusted).
* **MOM** (component only) — the frozen 12-1 momentum `adj[t-21]/adj[t-252]-1`.
* **COMBO — the pre-declared multi-factor portfolio.** Equal-weight mean of the z-scores of VAL, QUAL, MOM
  and LV (each re-standardized), needing all four.

Benchmarks (not trials): **V0** (frozen momentum rule, exactly as in the momentum round), **NIFTYBEES**
buy-and-hold (Nifty 50 TRI proxy), **EW universe** (equal weight in every name of the universe above,
rebalanced monthly — the factor-neutral reference for active returns), and on window C the **UTI Nifty200
Momentum 30 index fund (Direct)**.

Starts (from the coverage gate, §4a): LV 2006-03-31, VAL 2008-02-29, QUAL 2009-04-29, COMBO 2009-04-29
(signal dates; `india_factors.REGISTERED_STARTS`).

## 6. Costs and tax

Unchanged from the momentum round (`india_momentum.trade_cost`/`execute`, `india_momentum_v2.TaxBook`):
STT 0.1% per side, stamp 0.015% on buys, exchange/SEBI/IPFT, 18% GST, DP charge per sold symbol, zero
brokerage, slippage 5/10/25/50 bp per side by prior 20-session traded value (>= INR 100/25/5 crore/below).
Tax at current law for all years: STCG 20% (<= 12 months), LTCG 12.5% above INR 1.25 lakh per FY, +4% cess,
FIFO lots, set-off and 8-year carry-forward; cash sleeve 30% slab; tax paid at the first fill after 31 March
and on liquidation at the window end. Dividends reinvested gross (dividend income tax not modelled; it
slightly flatters high-yield value and low-vol portfolios — disclosed).

## 7. Metrics

Per window, pre-tax and after-tax: CAGR, annualized volatility, Sharpe in excess of the cash sleeve, max
drawdown, Calmar, worst 12 months, turnover per year, costs, taxes, average holding period, average equity
exposure, DSR (pre-tax, 118 trials). Crash windows (fixed dates, as in the momentum round, measured on the F
accounts): 2008 GFC, 2009 rebound, 2010-11, 2013 taper, **2015-16**, **2018-19**, **2020 COVID**, 2020
reversal, 2022, **2024-25**. Correlations of monthly returns and of monthly **active** returns (minus the EW
universe) between the factors, V0 and NIFTYBEES on A_common, F_common and A_full. Calendar-year returns,
per-year tax, monthly holdings and coverage are saved.

## 8. Decision rule (window A_common; all must hold)

A factor portfolio X (LV, VAL, QUAL, COMBO) **passes** if on A_common:

* (a) DSR (118 trials) >= 0.90;
* (b) pre-tax Sharpe > both NIFTYBEES's and V0's;
* (c) after-tax Calmar > both NIFTYBEES's and V0's;
* (d) after-tax CAGR >= NIFTYBEES's after-tax CAGR;

and on the second look B (consistency, not evidence): (e1) after-tax CAGR >= NIFTYBEES's − 3 pp and
(e2) max drawdown not worse than V0's by more than 2 pp. Holdout pass but (e) fails -> "inconclusive, do not
recommend". If several pass, the highest A_common after-tax Calmar is recommended **for a forward paper
test only**. **"Does the multi-factor combo beat V0 and NIFTYBEES on a risk-adjusted basis?"** is answered by
(b) and (c) for COMBO, with (a) deciding whether the evidence is statistically meaningful. LV is also
reported on A_full (descriptive). Correlations are descriptive (H4).

## 9. Protocol

1. Download (`india_factors_data.py --membership`, `--download`, `--records`) and coverage audit
   (`india_factors.py --audit`, no performance) — done before this file.
2. Commit this file and the code.
3. Run `india_factors.py` once. It refuses to run without this file, logs time/Git HEAD/code hash, and
   automatically re-runs everything on inputs (prices **and** filings) truncated at 2014-12-31 and
   2022-11-30, requiring identical holdout accounts and monthly holdings (direct look-ahead check).
   Sensitivity (not a trial): every filing usable only 45 calendar days after its public date.
4. Independent GPT-6.1 Sol review of look-ahead (especially fundamentals release dates), survivorship,
   costs/tax and statistics. Bugs it finds are fixed and the run repeated; every rerun and its reason are
   disclosed. **No parameter, threshold, factor, window or rule may change after the first run.**

## 10. Known limitations (stated in advance)

Free exchange data only; ~3 years of the momentum holdout (2006–2009) have no usable point-in-time
fundamentals; standalone not consolidated figures; EPS-based value/quality only (no cash flow, gross
profit, assets or debt before 2018); filings NSE no longer serves (HTTP 404) or that cannot be parsed are
missing — if missing data are more common for companies that later failed, value/quality are flattered
(measured in §4a); NSE's filing lists are retrieved today (a filing removed from NSE's database would be
invisible); book value is from annual results (up to ~18 months old); current tariffs and tax rates applied
to the past; delisted holdings marked at their last price; the DSR is approximate. Not investment advice.
