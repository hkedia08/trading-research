"""India multi-factor research round (pre-registered; see india-factors-research/PREREGISTRATION.md).

Stages (run from ``honest-test``; prices come from the momentum-v2 cache, fundamentals from
``india_factors_data.py``):

* ``--audit``: point-in-time fundamentals coverage per month-end and factor input (no portfolio returns).
* default (``--run``): build the factor portfolios (low volatility, value, quality, multi-factor combo) and the
  benchmarks (V0 momentum, NIFTYBEES, equal-weight universe, Nifty200 Momentum 30 fund), evaluate them pre-tax and
  after Indian capital-gains tax on the pre-registered windows, then re-run on inputs truncated at two cutoffs
  and require identical holdout accounts and monthly holdings (direct look-ahead check).

Fundamentals are used only from the **calendar day after** their exchange broadcast timestamp (IST).
Research only: no production strategy, risk limit, ``var`` state or forward ledger is read or changed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))

import india_factors_data as fdata  # noqa: E402
import india_momentum_v2 as v2  # noqa: E402
from momentum_improvements import buffered_holdings  # noqa: E402
from momentum_portfolio import monthly_signal_dates  # noqa: E402

OUTPUT = ROOT / "india-factors-research"
CAPITAL = v2.CAPITAL
ANNUAL = 252
BENCH, CASH = v2.BENCH, v2.CASH
EARLIEST_FILL, HOLDOUT_END, SECOND_LOOK_START, END = (v2.EARLIEST_FILL, v2.HOLDOUT_END, v2.SECOND_LOOK_START,
                                                      v2.END)
PRIOR_TRIALS = 114                       # honest-test/intraday-research: "DSR count now 114"
FACTORS = ("LV", "VAL", "QUAL", "COMBO")
TRIALS = PRIOR_TRIALS + len(FACTORS)     # 118
MIN_TRIAL_SHARPE_STD = v2.MIN_TRIAL_SHARPE_STD
COUNT, BUFFER_RANK = 30, 60
VOL_DAYS = 252
TTM_QUARTERS, STABILITY_QUARTERS = 4, 8
MAX_QUARTER_AGE_DAYS = 200               # newest quarter used must end within 200 days of the signal date
QUARTER_GAP_DAYS = (80, 100)             # consecutive quarters
MAX_BOOK_AGE_DAYS = 550                  # book equity from a filing whose period ended <= 550 days earlier
WINSOR = (0.025, 0.975)
COVERAGE_GATE = 0.80                     # a factor starts at the first month-end with >= 80% coverage
SHARE_CHECK_RATIO = 1.5                  # paid-up/face vs profit/EPS share counts must agree within 1.5x
RESERVES_JUMP = 20.0                     # positive reserves < 1/20 of the 3-year max accepted: mis-keyed units
PLAUSIBLE = {"ep": (-1.0, 1.0), "bp": (0.01, 5.0), "roe": (-1.0, 2.0)}   # outside -> missing (data errors)
EXTRA_LAG_DAYS = 0                       # sensitivity: additional days before a filing may be used
LOOKAHEAD_CUTOFFS = (pd.Timestamp("2014-12-31"), pd.Timestamp("2022-11-30"))
FACTOR_NAMES = {"LV": "low volatility (252-session)", "VAL": "value (E/P + B/P)",
                "QUAL": "quality (ROE + earnings stability)", "COMBO": "multi-factor (VAL+QUAL+MOM+LV z-scores)"}
BENCHMARKS = ("V0 momentum", "NIFTYBEES buy-and-hold", "EW universe")


# --------------------------------------------------------------------------- point-in-time fundamentals


@dataclass(frozen=True)
class Filing:
    available: pd.Timestamp      # IST calendar date of the (latest) exchange timestamp
    period_end: pd.Timestamp
    seq: str
    eps: float | None
    paid_up: float | None
    face: float | None
    reserves: float | None
    net_profit: float | None = None
    annual: bool = False         # annual (cumulative, ~12-month) result


def _finite(value) -> float | None:
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) else None


def filings_by_symbol(records: pd.DataFrame, cutoff: pd.Timestamp | None = None) -> dict[str, list[Filing]]:
    """Usable standalone quarterly and annual filings per symbol, sorted by availability (then NSE sequence).

    Quarterly = non-cumulative statement covering <= 100 days; annual = list period 'Annual' covering 330-400
    days. The period end comes from the document (the filed numbers) and falls back to the list metadata.
    ``cutoff`` drops filings that became public after it (look-ahead check)."""
    ok = records[(records["doc_status"] == "ok") & records["available_at"].notna()].copy()
    ok = ok[~ok["consolidated"].astype(str).str.lower().isin(("true", "1"))]
    available = pd.to_datetime(ok["available_at"], utc=True).dt.tz_convert("Asia/Kolkata").dt.tz_localize(None)
    ok["available_day"] = available.dt.normalize()
    end = ok["doc_period_end"].where(ok["doc_period_end"].notna(), ok["period_end"])
    ok["end"] = pd.to_datetime(end, errors="coerce")
    ok = ok[ok["end"].notna()]
    start = pd.to_datetime(ok["doc_period_start"].where(ok["doc_period_start"].notna(), ok["period_start"]),
                           errors="coerce")
    days = (ok["end"] - start).dt.days
    annual = ok["period"].astype(str).eq("Annual")
    cumulative = ok["cumulative"].fillna("").astype(str).str.strip().str.lower().eq("cumulative") \
        if "cumulative" in ok else pd.Series(False, index=ok.index)
    quarterly = ~annual & ~cumulative & (start.isna() | (days <= 100))
    yearly = annual & days.between(330, 400)
    ok["is_annual"] = yearly
    ok = ok[quarterly | yearly]
    if cutoff is not None:
        ok = ok[ok["available_day"] <= cutoff]
    out: dict[str, list[Filing]] = {}
    for row in ok.sort_values(["symbol", "available_day", "seq"]).itertuples(index=False):
        reserves = _finite(row.reserves)
        filing = Filing(row.available_day, row.end, str(row.seq), _finite(row.eps_basic), _finite(row.paid_up_capital),
                        _finite(row.face_value), reserves if reserves else None, _finite(row.net_profit),
                        bool(row.is_annual))
        out.setdefault(row.symbol, []).append(filing)
        annual_eps = _finite(getattr(row, "eps_annual", None))
        if not filing.annual and annual_eps is not None:      # fourth-quarter XBRL also reports the full year
            out[row.symbol].append(Filing(filing.available, filing.period_end, filing.seq, annual_eps,
                                          filing.paid_up, filing.face, filing.reserves, None, True))
    return out


def consecutive(ends: list[pd.Timestamp]) -> bool:
    """Newest-first quarter ends are consecutive quarters."""
    return all(QUARTER_GAP_DAYS[0] <= (a - b).days <= QUARTER_GAP_DAYS[1] for a, b in zip(ends, ends[1:]))


def shares_today(filing: Filing, sf: float | None) -> float | None:
    """Share count on the split-adjusted basis of today's price: paid-up capital / face value; net profit /
    basic EPS of the same filing when those are blank/zero or disagree with it by more than 1.5x (companies
    sometimes mis-key the capital fields, e.g. HDFC FY2014 face value 32,110)."""
    if sf is None or sf <= 0:
        return None
    by_capital = (filing.paid_up / filing.face if filing.paid_up and filing.face and filing.paid_up > 0
                  and filing.face > 0 else None)
    by_profit = (filing.net_profit / filing.eps if filing.net_profit and filing.eps and abs(filing.eps) >= 0.01
                 and filing.net_profit / filing.eps > 0 else None)
    if by_capital and by_profit and not 1 / SHARE_CHECK_RATIO <= by_capital / by_profit <= SHARE_CHECK_RATIO:
        return by_profit / sf
    shares = by_capital or by_profit
    return shares / sf if shares else None


def quarterly_eps(known: dict[pd.Timestamp, Filing], annual: dict[pd.Timestamp, Filing], factor_at) -> dict:
    """Quarter end -> split-adjusted EPS from quarterly filings; when exactly one quarter of a fiscal year has
    no quarterly filing (usually the fourth, filed only as an annual result before 2018), it is derived as
    annual EPS minus the other three quarters (approximate when the share count changed during the year)."""
    eps = {}
    for end, filing in known.items():
        sf = factor_at(filing.available)
        if filing.eps is not None and sf is not None:
            eps[end] = filing.eps * sf
    for end, filing in annual.items():
        if filing.eps is None:
            continue
        quarters = [end - pd.offsets.QuarterEnd(k) if k else end for k in range(4)]
        missing = [q for q in quarters if q not in eps]
        sf = factor_at(filing.available)
        if sf is None or len(missing) != 1:
            continue
        eps[missing[0]] = filing.eps * sf - sum(eps[q] for q in quarters if q != missing[0])
    return eps


def fundamentals_at(known: dict[pd.Timestamp, Filing], day: pd.Timestamp, factor_at,
                    annual: dict[pd.Timestamp, Filing] | None = None) -> dict:
    """Per-share fundamentals of one company at a signal date from the filings already public.

    ``known``/``annual`` map period end -> latest public quarterly/annual filing. ``factor_at(date)`` is the split
    factor (split-adjusted / as-traded price) on the last session on or before ``date``; per-share figures are
    multiplied by it so they share the basis of the split-adjusted price (only splits between the filing and
    the signal date matter). Returns ttm_eps, bvps (split-adjusted), stability (-CV of 8 quarterly EPS)."""
    annual = annual or {}
    out = {"ttm_eps": None, "bvps": None, "stability": None}
    by_quarter = quarterly_eps(known, annual, factor_at)
    ends = sorted(by_quarter, reverse=True)
    if not ends or (day - ends[0]).days > MAX_QUARTER_AGE_DAYS:
        ends = []
    eps = []
    for i, end in enumerate(ends[:STABILITY_QUARTERS]):
        if i and not consecutive([ends[i - 1], end]):
            break
        eps.append(by_quarter[end])
    if len(eps) >= TTM_QUARTERS:
        out["ttm_eps"] = float(sum(eps[:TTM_QUARTERS]))
    if len(eps) >= STABILITY_QUARTERS:
        values = np.array(eps[:STABILITY_QUARTERS])
        scale = float(np.mean(np.abs(values)))
        if scale > 0:
            out["stability"] = -float(np.std(values, ddof=1) / scale)
    candidates = sorted([*known.values(), *annual.values()], key=lambda f: (f.period_end, f.available), reverse=True)
    newest_shares = newest_paid_up = None
    for filing in sorted([*known.values(), *annual.values()], key=lambda f: f.available, reverse=True):
        newest_shares = newest_shares or shares_today(filing, factor_at(filing.available))
        newest_paid_up = newest_paid_up or (filing.paid_up if filing.paid_up and filing.paid_up > 0 else None)
        if newest_shares and newest_paid_up:
            break
    valid_reserves: dict[int, float] = {}
    accepted: list[tuple[pd.Timestamp, float]] = []
    for filing in sorted([*known.values(), *annual.values()], key=lambda f: (f.period_end, f.available)):
        if filing.reserves is None:
            continue
        value = filing.reserves
        recent = [v for end, v in accepted if (filing.period_end - end).days <= 3 * 366 and v > 0]
        if value > 0 and recent and value < max(recent) / RESERVES_JUMP:
            if not 0.5 <= value * 100 / max(recent) <= 3.0:
                continue
            value *= 100                    # crore keyed under a 'Rs. in lakhs' header (common FY2016-17)
        valid_reserves[id(filing)] = value
        accepted.append((filing.period_end, value))
    for filing in candidates:
        if (day - filing.period_end).days > MAX_BOOK_AGE_DAYS:
            break
        if filing.reserves is None or id(filing) not in valid_reserves:
            continue
        shares = shares_today(filing, factor_at(filing.available)) or newest_shares
        paid_up = filing.paid_up if filing.paid_up and filing.paid_up > 0 else newest_paid_up
        if paid_up and shares:
            equity = paid_up + valid_reserves[id(filing)]
            out["bvps"] = equity / shares if equity > 0 else None
            break
    return out


def fundamental_panel(filings: dict[str, list[Filing]], signal_days: list[pd.Timestamp], split_factor: pd.DataFrame,
                      *, extra_lag_days: int = EXTRA_LAG_DAYS) -> dict[str, pd.DataFrame]:
    """ttm_eps / bvps / stability per (signal date, symbol), using only filings public strictly before the
    signal date (minus ``extra_lag_days``)."""
    frames = {k: {} for k in ("ttm_eps", "bvps", "stability")}
    factor = split_factor.ffill()
    index = factor.index
    for symbol, items in filings.items():
        if symbol not in factor.columns:
            continue
        column = factor[symbol]

        def factor_at(when, column=column):
            pos = index.searchsorted(when, side="right") - 1
            if pos < 0:
                return None
            value = column.iat[pos]
            return float(value) if np.isfinite(value) else None

        known: dict[pd.Timestamp, Filing] = {}
        annual: dict[pd.Timestamp, Filing] = {}
        pointer = 0
        for day in signal_days:
            limit = day - pd.Timedelta(days=extra_lag_days)
            while pointer < len(items) and items[pointer].available < limit:
                item = items[pointer]
                (annual if item.annual else known)[item.period_end] = item
                pointer += 1
            values = fundamentals_at(known, day, factor_at, annual)
            for key, value in values.items():
                if value is not None:
                    frames[key].setdefault(symbol, {})[day] = value
    symbols = sorted(s for s in filings if s in factor.columns)
    return {k: pd.DataFrame(v).reindex(index=signal_days, columns=symbols) for k, v in frames.items()}


# --------------------------------------------------------------------------- factor scores


def winsorized_z(values: pd.Series) -> pd.Series:
    values = values.dropna()
    if len(values) < 3:
        return pd.Series(dtype=float)
    lo, hi = values.quantile(WINSOR[0]), values.quantile(WINSOR[1])
    clipped = values.clip(lo, hi)
    std = clipped.std(ddof=1)
    return (clipped - clipped.mean()) / std if std > 0 else clipped * 0.0


def composite(parts: list[pd.Series]) -> pd.Series:
    """Mean of z-scores; a name needs every part."""
    frame = pd.concat([winsorized_z(p) for p in parts], axis=1)
    return frame.dropna().mean(axis=1)


def eligible(f: dict, day: pd.Timestamp) -> list[str]:
    """Frozen V0 universe and data-quality filters without the momentum requirement."""
    price, adv = f["price"].loc[day], f["adv63"].loc[day]
    top = adv.loc[price.ge(50) & adv.notna()].sort_values(ascending=False, kind="stable").head(200)
    ok = f["complete"].loc[day] & f["vol63"].loc[day].le(.8) & ~f["jump"].loc[day]
    return [s for s in top.index if bool(ok.get(s, False))]


def factor_scores(f: dict, fund: dict, day: pd.Timestamp, universe: list[str]) -> dict[str, pd.Series]:
    price = f["split_close"].loc[day, universe]
    ep = fund["ttm_eps"].loc[day].reindex(universe) / price
    bp = fund["bvps"].loc[day].reindex(universe) / price
    roe = (fund["ttm_eps"].loc[day] / fund["bvps"].loc[day]).reindex(universe)
    roe = roe.where(fund["bvps"].loc[day].reindex(universe) > 0)
    ep, bp, roe = (s.where(s.between(*PLAUSIBLE[k])) for k, s in (("ep", ep), ("bp", bp), ("roe", roe)))
    stability = fund["stability"].loc[day].reindex(universe)
    low_vol = -f["vol252"].loc[day, universe]
    momentum = f["momentum"].loc[day, universe]
    value = composite([ep, bp])
    quality = composite([roe, stability])
    combo = composite([value, quality, momentum, low_vol])
    return {"LV": low_vol.dropna(), "VAL": value, "QUAL": quality, "COMBO": combo,
            "_inputs": pd.DataFrame({"ep": ep, "bp": bp, "roe": roe, "stability": stability, "low_vol": low_vol,
                                     "momentum": momentum})}


def rank(scores: pd.Series) -> pd.Series:
    """Descending score, ties broken by symbol (deterministic)."""
    frame = scores.rename("score").rename_axis(None).to_frame()
    frame["symbol"] = frame.index
    return frame.sort_values(["score", "symbol"], ascending=[False, True], kind="stable")["score"]


# --------------------------------------------------------------------------- data and signals


def features(d: v2.ResearchData) -> dict:
    f = v2.stock_features(d)
    stocks = d.raw_close.columns
    tr_ret = d.tr_close[stocks].pct_change(fill_method=None)
    f["vol252"] = tr_ret.rolling(VOL_DAYS, min_periods=VOL_DAYS).std() * math.sqrt(ANNUAL)
    f["split_close"] = d.split_close
    return f


def signal_history(d: v2.ResearchData, f: dict, fund: dict, starts: dict[str, pd.Timestamp] | None = None):
    """Monthly scores -> buffered top-30 holdings per factor; equal-weight universe; coverage log.

    ``starts`` (pre-registered first signal date per factor) - when None, nothing is traded (audit only)."""
    calendar = d.calendar
    previous = {k: [] for k in FACTORS}
    holdings = {k: [] for k in (*FACTORS, "EW universe")}
    coverage = []
    for position in monthly_signal_dates(calendar):
        if position + 1 >= len(calendar) or calendar[position + 1] < EARLIEST_FILL:
            continue
        day = calendar[position]
        universe = eligible(f, day)
        scores = factor_scores(f, fund, day, universe)
        row = {"signal_date": str(day.date()), "eligible": len(universe)}
        for name, column in scores["_inputs"].items():
            row[f"has_{name}"] = int(column.notna().sum())
        for name in FACTORS:
            row[f"coverage_{name}"] = len(scores[name]) / len(universe) if universe else 0.0
        coverage.append(row)
        holdings["EW universe"].append({"position": position + 1, "signal_date": day, "holdings": list(universe)})
        if starts is None:
            continue
        for name in FACTORS:
            if starts.get(name) is None or day < starts[name]:
                continue
            previous[name] = buffered_holdings(rank(scores[name]), previous[name], count=COUNT,
                                               buffer_rank=BUFFER_RANK)
            holdings[name].append({"position": position + 1, "signal_date": day, "holdings": list(previous[name])})
    return holdings, pd.DataFrame(coverage)


def to_targets(history: list[dict], equal: bool = False) -> dict:
    out = {}
    for s in history:
        n = len(s["holdings"])
        weight = (1 / n if n else 0.0) if equal else 1 / COUNT
        out[s["position"]] = {"signal_date": s["signal_date"], "weights": {sym: weight for sym in s["holdings"]}}
    return out


def gate_starts(coverage: pd.DataFrame) -> dict[str, pd.Timestamp | None]:
    """First signal date with coverage >= the gate (fundamental factors) / first signal (low volatility)."""
    out = {}
    for name in FACTORS:
        hit = coverage[coverage[f"coverage_{name}"] >= COVERAGE_GATE]
        out[name] = pd.Timestamp(hit["signal_date"].iloc[0]) if len(hit) else None
    return out


# --------------------------------------------------------------------------- evaluation


def load_inputs(cutoff: pd.Timestamp | None = None, identity: dict | None = None,
                extra_lag_days: int = EXTRA_LAG_DAYS):
    d = v2.build_data(cutoff, verbose=cutoff is None, identity=identity)
    f = features(d)
    records = fdata.load_records()
    filings = filings_by_symbol(records, cutoff)
    signal_days = [d.calendar[p] for p in monthly_signal_dates(d.calendar)]
    split_factor = (d.split_close / d.raw_close).where(d.raw_close > 0)
    fund = fundamental_panel(filings, signal_days, split_factor, extra_lag_days=extra_lag_days)
    return d, f, fund


def windows(starts: dict, fund_fill: pd.Timestamp, momentum30_fill: pd.Timestamp | None,
            cutoff: pd.Timestamp | None):
    if cutoff is not None:
        return {"A_full": (EARLIEST_FILL, cutoff), "A_common": (fund_fill, cutoff)}
    out = {"A_full": (EARLIEST_FILL, HOLDOUT_END), "A_common": (fund_fill, HOLDOUT_END),
           "B_second_look": (SECOND_LOOK_START, END), "F_full": (EARLIEST_FILL, END), "F_common": (fund_fill, END)}
    if momentum30_fill is not None:
        out["C_momentum30_fund"] = (momentum30_fill, END)
    return out


def account_set(window: str) -> tuple[str, ...]:
    """Accounts evaluated per window: fundamental factors only exist from the common start."""
    if window in ("A_full", "F_full"):
        return ("LV", *BENCHMARKS)
    return (*FACTORS, *BENCHMARKS)


def evaluate(d, f, fund, starts: dict, wins: dict, fund_nav: pd.Series | None) -> dict:
    holdings, coverage = signal_history(d, f, fund, starts)
    v0_signals = v2.v0_signals(d, f)
    t_v0, _ = v2.variant_targets("V0", v0_signals, f, d, None)
    targets = {name: to_targets(holdings[name]) for name in FACTORS}
    targets["V0 momentum"] = t_v0
    targets["EW universe"] = to_targets(holdings["EW universe"], equal=True)
    targets["NIFTYBEES buy-and-hold"] = {s["position"]: {"signal_date": s["signal_date"], "weights": {BENCH: 1.0}}
                                         for s in v0_signals}
    adv20 = f["adv20"].copy()
    adv20[BENCH] = d.bench_adv20
    adv20[CASH] = np.nan
    accounts = {}
    for wname, (start, wend) in wins.items():
        for taxed in (False, True):
            basis = "after_tax" if taxed else "pre_tax"
            for name in account_set(wname):
                accounts[(wname, name, basis)] = v2.run_account(
                    d.tr_close, d.tr_open, adv20, targets[name], start, wend, taxed=taxed,
                    rebalance=name != "NIFTYBEES buy-and-hold")
            if fund_nav is not None and wname == "C_momentum30_fund":
                first_fill = accounts[(wname, "V0 momentum", basis)]["start"]
                accounts[(wname, "UTI Nifty200 Momentum 30 index fund (direct)", basis)] = v2.fund_account(
                    fund_nav, d.calendar, first_fill, wend, taxed=taxed)
    v0_log = [{"signal_date": s["signal_date"], "holdings": s["holdings"]} for s in v0_signals]
    return {"accounts": accounts, "holdings": holdings, "coverage": coverage, "v0": v0_log}


def tabulate(result: dict, cash_nav: pd.Series) -> tuple[pd.DataFrame, dict]:
    accounts = result["accounts"]
    sharpes: dict[str, list[float]] = {}
    for (wname, name, basis), acct in accounts.items():
        if basis == "pre_tax" and name in FACTORS:
            sharpes.setdefault(wname, []).append(v2.metrics(acct, cash_nav)["daily_excess_sharpe"])
    dispersion = {w: max(float(np.std(v, ddof=1)) if len(v) > 1 else 0.0, MIN_TRIAL_SHARPE_STD)
                  for w, v in sharpes.items()}
    rows = []
    for (wname, name, basis), acct in accounts.items():
        trial = name in FACTORS and basis == "pre_tax"
        m = v2.metrics(acct, cash_nav, trials=TRIALS if trial else 1, dispersion=dispersion.get(wname) if trial
                       else None)
        rows.append({"window": wname, "account": name, "basis": basis, **m})
    return pd.DataFrame(rows), dispersion


def monthly_returns(accounts: dict, window: str) -> pd.DataFrame:
    series = {}
    for (wname, name, basis), acct in accounts.items():
        if wname == window and basis == "pre_tax" and not name.startswith("UTI"):
            equity = acct["daily"]["equity"]
            anchor = equity.index[0].to_period("M").to_timestamp() - pd.Timedelta(days=1)   # review fix
            month_end = pd.concat([pd.Series([CAPITAL], index=[anchor]), equity])
            month_end = month_end.groupby(month_end.index.to_period("M")).last()
            series[name] = month_end.pct_change().iloc[1:]
    return pd.DataFrame(series)


def correlations(accounts: dict, window: str) -> pd.DataFrame:
    rets = monthly_returns(accounts, window)
    rows = []
    active = rets.sub(rets["EW universe"], axis=0).drop(columns=["EW universe"])
    for label, frame in (("monthly returns", rets), ("monthly active returns vs EW universe", active)):
        corr = frame.corr()
        for a in corr.index:
            for b in corr.columns:
                rows.append({"window": window, "basis": label, "a": a, "b": b, "correlation": corr.at[a, b],
                             "months": int(frame[[a, b]].dropna().shape[0])})
    return pd.DataFrame(rows)


def decide(table: pd.DataFrame) -> dict:
    """Pre-registered decision rule (PREREGISTRATION.md section 'Decision rule')."""
    def row(window, account, basis):
        return table[(table.window == window) & (table.account == account) & (table.basis == basis)].iloc[0]

    nb, nb_tax = row("A_common", "NIFTYBEES buy-and-hold", "pre_tax"), row("A_common", "NIFTYBEES buy-and-hold",
                                                                           "after_tax")
    v0, v0_tax = row("A_common", "V0 momentum", "pre_tax"), row("A_common", "V0 momentum", "after_tax")
    nb_b_tax = row("B_second_look", "NIFTYBEES buy-and-hold", "after_tax")
    v0_b = row("B_second_look", "V0 momentum", "pre_tax")
    out = {}
    for name in FACTORS:
        a, a_tax = row("A_common", name, "pre_tax"), row("A_common", name, "after_tax")
        b, b_tax = row("B_second_look", name, "pre_tax"), row("B_second_look", name, "after_tax")
        calmars = [c for c in (nb_tax.calmar, v0_tax.calmar) if c is not None]
        checks = {
            "a_dsr_ge_0.90": bool(a.dsr is not None and a.dsr >= 0.90),
            "b_pre_tax_sharpe_gt_NIFTYBEES_and_V0": bool(a.sharpe_excess_cash > max(nb.sharpe_excess_cash,
                                                                                     v0.sharpe_excess_cash)),
            "c_after_tax_calmar_gt_NIFTYBEES_and_V0": bool(a_tax.calmar is not None and calmars
                                                           and a_tax.calmar > max(calmars)),
            "d_after_tax_cagr_ge_NIFTYBEES": bool(a_tax.cagr_percent >= nb_tax.cagr_percent),
        }
        consistency = {
            "e1_second_look_after_tax_cagr_ge_NIFTYBEES_minus_3pp": bool(b_tax.cagr_percent
                                                                        >= nb_b_tax.cagr_percent - 3),
            "e2_second_look_max_dd_not_worse_than_V0_by_2pp": bool(b.max_drawdown_percent
                                                                  >= v0_b.max_drawdown_percent - 2),
        }
        holdout = all(checks.values())
        verdict = ("PASS" if holdout and all(consistency.values())
                   else "INCONCLUSIVE (holdout pass, second look fails)" if holdout else "FAIL")
        out[name] = {"holdout_checks": checks, "second_look_checks": consistency, "verdict": verdict}
    passing = [n for n, v in out.items() if v["verdict"] == "PASS"]
    best = max(passing, key=lambda n: row("A_common", n, "after_tax").calmar) if passing else None
    return {"factors": out, "recommended_for_forward_paper_test": best}


def lookahead_check(full: dict, truncated: dict, cutoff: pd.Timestamp) -> dict:
    worst, compared, problems = 0.0, 0, []
    for key, acct in truncated["accounts"].items():
        ref = full["accounts"][key]["daily"]["equity"].loc[:cutoff]
        got = acct["daily"]["equity"]
        if not ref.index.equals(got.index):
            problems.append(f"{key}: different dates")
            continue
        worst = max(worst, float((got / ref - 1).abs().max()))
        compared += 1
    decisions = 0
    for name, rows in truncated["holdings"].items():
        ref = {r["signal_date"]: r["holdings"] for r in full["holdings"][name]}
        for r in rows:
            if ref.get(r["signal_date"]) != r["holdings"]:
                problems.append(f"{name} {r['signal_date'].date()}: holdings differ")
            decisions += 1
    return {"cutoff": str(cutoff.date()), "passed": compared > 0 and decisions > 0 and not problems
            and worst < 1e-8, "accounts_compared": compared, "monthly_decisions_compared": decisions,
            "max_relative_difference": worst, "problems": problems[:20]}


# --------------------------------------------------------------------------- stages


def write_csv(path: Path, frame: pd.DataFrame) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(path, index=False)


def survival_weighted(rows: pd.DataFrame) -> dict:
    """Company-month-weighted input coverage per survival cohort, overall and for the A_common holdout."""
    out = {}
    columns = [c for c in rows.columns if c.startswith("has_")]
    for label, sub in (("all months from 2007-10", rows),
                       ("A_common holdout 2009-04..2022-10", rows[rows["signal_date"].between("2009-04-29",
                                                                                              "2022-10-31")])):
        out[label] = {group: {"company_months": int(g["names"].sum()),
                              **{c: round(float((g[c] * g["names"]).sum() / g["names"].sum()), 4) for c in columns}}
                      for group, g in sub.groupby("group")}
    return out


def audit_stage() -> None:
    """Coverage of every factor input per month-end, overall and for names that later stopped trading."""
    d, f, fund = load_inputs()
    holdings, coverage = signal_history(d, f, fund, None)
    last_seen = d.raw_close.notna()[::-1].idxmax()
    stopped = set(last_seen[last_seen < d.calendar[-21]].index)
    split_rows = []
    for position in monthly_signal_dates(d.calendar):
        day = d.calendar[position]
        if day < fdata.FUND_START or position + 1 >= len(d.calendar):
            continue
        universe = eligible(f, day)
        inputs = factor_scores(f, fund, day, universe)["_inputs"]
        for group, names in (("later stopped trading", [s for s in universe if s in stopped]),
                             ("still trading at end", [s for s in universe if s not in stopped])):
            if names:
                sub = inputs.loc[names]
                split_rows.append({"signal_date": str(day.date()), "group": group, "names": len(names),
                                   **{f"has_{c}": float(sub[c].notna().mean()) for c in ("ep", "bp", "roe",
                                                                                         "stability")},
                                   "has_all_fundamentals": float(sub[["ep", "bp", "roe", "stability"]].notna()
                                                                 .all(axis=1).mean())})
    records = fdata.load_records()
    status = records["doc_status"].value_counts(dropna=False).to_dict()
    ok = records[records["doc_status"] == "ok"]
    mismatched = ok[ok["doc_period_end"].notna() & (ok["doc_period_end"] != ok["period_end"])]
    by_year = coverage.assign(year=coverage["signal_date"].str[:4]).groupby("year").mean(numeric_only=True)
    avail = pd.to_datetime(ok["available_at"], utc=True).dt.tz_convert("Asia/Kolkata").dt.tz_localize(None)
    end = pd.to_datetime(ok["doc_period_end"].where(ok["doc_period_end"].notna(), ok["period_end"]), errors="coerce")
    lag = (avail - end).dt.days
    lag_by_year = lag.groupby(end.dt.year).describe(percentiles=[.05, .5, .95]).round(0)
    audit = {
        "created_utc": datetime.now(UTC).isoformat(),
        "filing_rows_in_scope": len(records), "document_status": {str(k): int(v) for k, v in status.items()},
        "documents_by_kind": ok["doc_kind"].value_counts().to_dict(),
        "field_coverage_of_parsed_documents": {k: {c: float(g[c].notna().mean()) for c in
                                                   ("eps_basic", "paid_up_capital", "face_value", "reserves")}
                                               for k, g in ok.groupby("doc_kind")},
        "period_end_list_vs_document_mismatches": len(mismatched),
        "filings_public_on_or_before_period_end": int((lag <= 0).sum()),
        "public_lag_days_by_period_year": json.loads(lag_by_year.to_json(orient="index")),
        "symbols_with_any_usable_filing": int(ok["symbol"].nunique()),
        "gate_starts": {k: (None if v is None else str(v.date())) for k, v in gate_starts(coverage).items()},
        "coverage_by_year_mean": json.loads(by_year.round(3).to_json(orient="index")),
        "coverage_later_stopped_vs_still_trading_mean": (pd.DataFrame(split_rows).groupby("group")
                                                         .mean(numeric_only=True).round(3).to_dict(orient="index")),
        # review fix: weight by company-months (the plain mean above averages monthly percentages)
        "coverage_by_survival_company_month_weighted": survival_weighted(pd.DataFrame(split_rows)),
    }
    OUTPUT.mkdir(parents=True, exist_ok=True)
    (OUTPUT / "data_coverage.json").write_text(json.dumps(audit, indent=2, default=str), "utf-8")
    write_csv(OUTPUT / "coverage_by_month.csv", coverage)
    write_csv(OUTPUT / "coverage_by_survival.csv", pd.DataFrame(split_rows))
    write_csv(OUTPUT / "audit_period_mismatches.csv",
              mismatched[["symbol", "period_end", "doc_period_end", "available_at", "doc_url"]])
    print(json.dumps({k: v for k, v in audit.items() if k != "coverage_by_year_mean"}, indent=1, default=str))
    print(by_year.round(2).to_string())


def git_head() -> str:
    return v2.git_head()


def run_stage(*, sensitivity: bool = True) -> None:
    if not (OUTPUT / "PREREGISTRATION.md").exists():
        raise SystemExit("refusing to run without india-factors-research/PREREGISTRATION.md")
    started = time.monotonic()
    log_path = OUTPUT / "run_log.json"
    run_log = json.loads(log_path.read_text("utf-8")) if log_path.exists() else []
    code = b"".join((ROOT / n).read_bytes() for n in ("india_factors.py", "india_factors_data.py"))
    run_log.append({"started_utc": datetime.now(UTC).isoformat(), "git_head": git_head(),
                    "code_sha256": hashlib.sha256(code).hexdigest()})
    log_path.write_text(json.dumps(run_log, indent=2), "utf-8")
    d, f, fund = load_inputs()
    starts = registered_starts()
    fund_fill = first_fill(d.calendar, max(starts[n] for n in FACTORS if n != "LV"))
    nav = v2.data.fund_nav("UTI_N200M30_DIRECT")
    m30_fill = first_fill(d.calendar, nav.index[0])
    wins = windows(starts, fund_fill, m30_fill, None)
    full = evaluate(d, f, fund, starts, wins, nav)
    table, dispersion = tabulate(full, d.cash_nav)
    checks = []
    for cutoff in LOOKAHEAD_CUTOFFS:
        print(f"  look-ahead check: inputs truncated at {cutoff.date()}", flush=True)
        dt, ft, fundt = load_inputs(cutoff, d.identity)
        wins_t = {k: (s, min(e, cutoff)) for k, (s, e) in windows(starts, fund_fill, None, cutoff).items()
                  if s <= cutoff}
        checks.append(lookahead_check(full, evaluate(dt, ft, fundt, starts, wins_t, None), cutoff))
        del dt, ft, fundt
    sens_rows = []
    if sensitivity:
        print("  sensitivity: fundamentals usable 45 days later", flush=True)
        ds, fs, funds = load_inputs(extra_lag_days=45)
        sens = evaluate(ds, fs, funds, starts, {"A_common": wins["A_common"]}, None)
        stable, _ = tabulate(sens, ds.cash_nav)
        sens_rows = [{"sensitivity": "fundamentals usable 45 calendar days after broadcast", **r}
                     for r in stable.to_dict("records")]
    decision = decide(table)
    corr = pd.concat([correlations(full["accounts"], w) for w in ("A_common", "F_common", "A_full")
                      if any(k[0] == w for k in full["accounts"])], ignore_index=True)
    crashes = []
    for (wname, name, basis), acct in full["accounts"].items():
        if wname in ("F_full", "F_common") and basis == "pre_tax":
            crashes.extend({"window_set": wname, **r} for r in v2.crash_rows(acct, name))
    annual, taxes, daily = [], [], []
    for (wname, name, basis), acct in full["accounts"].items():
        if wname not in ("F_full", "F_common"):
            continue
        eq = acct["daily"]["equity"]
        yearly = pd.concat([pd.Series([CAPITAL], index=[eq.index[0] - pd.Timedelta(days=1)]), eq])
        yearly = yearly.groupby(yearly.index.year).last()
        prev = yearly.shift(1)
        prev.iloc[0] = CAPITAL
        for year, value in (yearly / prev - 1).items():
            if year >= eq.index[0].year:
                annual.append({"window_set": wname, "account": name, "basis": basis, "year": int(year),
                               "return_percent": value * 100})
        if basis == "after_tax":
            taxes.extend({"window_set": wname, "account": name, **t} for t in acct["tax_history"])
        daily.append(acct["daily"][["equity"]].assign(window=wname, account=name, basis=basis).reset_index())
    signals = []
    for name, rows in full["holdings"].items():
        if name == "EW universe":
            continue
        signals.extend({"account": name, "signal_date": str(r["signal_date"].date()), "holdings": len(r["holdings"]),
                        "symbols": " ".join(r["holdings"])} for r in rows)
    write_csv(OUTPUT / "results.csv", table)
    write_csv(OUTPUT / "correlations.csv", corr)
    write_csv(OUTPUT / "crash_windows.csv", pd.DataFrame(crashes))
    write_csv(OUTPUT / "annual_returns.csv", pd.DataFrame(annual))
    write_csv(OUTPUT / "tax_years.csv", pd.DataFrame(taxes))
    write_csv(OUTPUT / "signals_log.csv", pd.DataFrame(signals))
    write_csv(OUTPUT / "coverage_by_month.csv", full["coverage"])
    if sens_rows:
        write_csv(OUTPUT / "sensitivity.csv", pd.DataFrame(sens_rows))
    pd.concat(daily).to_csv(OUTPUT / "daily_equity.csv.gz", index=False, compression="gzip")
    summary = {
        "created_utc": datetime.now(UTC).isoformat(), "git_head": git_head(), "trials": TRIALS,
        "trial_sharpe_dispersion_daily": dispersion,
        "factor_starts": {k: str(v.date()) for k, v in starts.items()},
        "windows": {k: [str(a.date()), str(b.date())] for k, (a, b) in wins.items()},
        "decision": decision, "lookahead": {"passed": all(c["passed"] for c in checks), "cutoffs": checks},
        "runtime_seconds": round(time.monotonic() - started, 1),
    }
    (OUTPUT / "summary.json").write_text(json.dumps(summary, indent=2, default=str), "utf-8")
    run_log[-1].update(finished_utc=datetime.now(UTC).isoformat(), lookahead_passed=summary["lookahead"]["passed"])
    log_path.write_text(json.dumps(run_log, indent=2), "utf-8")
    show = table[table.window.isin(["A_full", "A_common", "B_second_look"])]
    print(show[["window", "account", "basis", "cagr_percent", "volatility_percent", "sharpe_excess_cash",
                "max_drawdown_percent", "calmar", "dsr"]].round(3).to_string())
    print(json.dumps(summary["decision"], indent=1), json.dumps(summary["lookahead"], indent=1)[:2000])


def first_fill(calendar: pd.DatetimeIndex, after: pd.Timestamp) -> pd.Timestamp:
    """First fill (session after a month-end signal) of a signal on/after ``after``."""
    for p in monthly_signal_dates(calendar):
        if calendar[p] >= after and p + 1 < len(calendar):
            return calendar[p + 1]
    raise ValueError(f"no signal after {after.date()}")


def registered_starts() -> dict[str, pd.Timestamp]:
    """First signal dates fixed in PREREGISTRATION.md (from the coverage audit, before any returns)."""
    return {name: pd.Timestamp(day) for name, day in REGISTERED_STARTS.items()}


REGISTERED_STARTS: dict[str, str] = {"LV": "2006-03-31", "VAL": "2008-02-29", "QUAL": "2009-04-29",
                                     "COMBO": "2009-04-29"}   # PREREGISTRATION.md section 4a (coverage gate)


def correlations_stage() -> None:
    """Recompute correlations.csv from the saved daily equity (review fix: first month no longer dropped)."""
    daily = pd.read_csv(OUTPUT / "daily_equity.csv.gz", parse_dates=["date"])
    accounts = {}
    for (window, account, basis), g in daily.groupby(["window", "account", "basis"]):
        accounts[(window, account, basis)] = {"daily": g.set_index("date")[["equity"]]}
    # pre-tax A accounts are the F accounts (same start, same targets) truncated at the holdout end
    for full, holdout in (("F_common", "A_common"), ("F_full", "A_full")):
        for (window, account, basis), acct in list(accounts.items()):
            if window == full and basis == "pre_tax":
                accounts[(holdout, account, basis)] = {"daily": acct["daily"].loc[:HOLDOUT_END]}
    windows_present = {k[0] for k in accounts}
    for window in ("A_common", "A_full"):
        if window not in windows_present:
            raise SystemExit(f"daily_equity.csv.gz has no {window} accounts")
    corr = pd.concat([correlations(accounts, w) for w in ("A_common", "F_common", "A_full") if w in windows_present],
                     ignore_index=True)
    write_csv(OUTPUT / "correlations.csv", corr)
    print(corr[corr.basis.str.startswith("monthly active")].pivot_table(index=["window", "a"], columns="b",
                                                                         values="correlation").round(2).to_string())


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--audit", action="store_true")
    ap.add_argument("--correlations", action="store_true", help="recompute correlations from daily_equity.csv.gz")
    ap.add_argument("--no-sensitivity", action="store_true")
    args = ap.parse_args()
    if args.audit:
        audit_stage()
    elif args.correlations:
        correlations_stage()
    else:
        run_stage(sensitivity=not args.no_sensitivity)


if __name__ == "__main__":
    main()
