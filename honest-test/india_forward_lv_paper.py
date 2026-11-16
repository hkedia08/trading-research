"""Frozen, paper-only forward test of the pre-registered India low-volatility (LV) factor vs a V0 control.

LV is exactly the factor pre-registered in ``india-factors-research/PREREGISTRATION.md`` (results in that folder's
README: best holdout risk-adjusted factor, but no factor passed the rule; DSR 0.68). Its forward test was approved by
the user on 2026-11-16 as an observation with no money at risk. It runs alongside, and never touches, production or
the ``india-forward``/``india-forward-v4``/``us-forward`` ledgers. No broker, no real orders.

Daily command (idempotent; at most one mark per completed session; catches up missed completed sessions). While no
version is active it attempts the one-time freeze from the latest completed close instead, and waits (writing
nothing) if provider data are incomplete:
    python -B honest-test/india_forward_lv_paper.py
Explicit one-time freeze (refuses if a version is already active):
    python -B honest-test/india_forward_lv_paper.py --freeze
"""

import argparse
import ast
import copy
import csv
import hashlib
import io
import json
import math
import sqlite3
import sys
import urllib.request
from datetime import UTC, datetime, timedelta
from pathlib import Path

import india_forward_paper as base
import india_market_scan as scan
import india_momentum as model
import numpy as np
import pandas as pd
from momentum_improvements import buffered_holdings

ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / "india-forward-lv"
LV, V0, BENCH = "lv_low_volatility", "v0_control", "NIFTYBEES_buy_hold"
# Pre-registered LV constants (india_factors.py: VOL_DAYS, ANNUAL, COUNT, BUFFER_RANK).
VOL_DAYS, ANNUAL, COUNT, BUFFER_RANK = 252, 252, 30, 60
MAX_MISSING_CLOSE_SHARE = 0.10
OFFICIAL_PREV_CLOSE_TOLERANCE = 0.005
# Approved post-freeze code amendments (none yet). Each may change only the listed files, starting from the hashes of
# the currently accepted code, and is accepted only if its destination fingerprint is pinned in
# forward_amendment_pins.json; run() then records it once in the version manifest with archived code. The frozen
# config, accounts, ledger and strategy parameters are never changed.
AMENDMENTS = ()

DESIGNS = {
    "schema_version": 1,
    "version_label": "lv",
    "experiment": "Forward paper test of the pre-registered India low-volatility factor (LV) against a V0 momentum "
                  "control (unchanged production rules) and NIFTYBEES buy-and-hold, same ledger.",
    "preregistration": "honest-test/india-factors-research/PREREGISTRATION.md; backtest results in "
                       "honest-test/india-factors-research/README.md (no factor passed the decision rule; LV holdout "
                       "DSR 0.68). Approved for a forward paper test by the user on 2026-11-16.",
    "basis": "total_return_proxy",
    "capital_inr_per_account": 1_000_000,
    "accounts": [LV, V0, BENCH],
    "stocks": {"top_liquidity": 200, "adv_sessions": 63, "min_price": 50,
               "vol_sessions": 63, "max_annual_vol": .8, "lookback": 253,
               "jump_up": .5, "jump_down": -.6, "momentum_skip": 21,
               "momentum_lookback": 252, "holdings": COUNT, "buffer_rank": BUFFER_RANK},
    "lv": {
        "universe": "The V0 universe without the momentum requirement: official top-200 by 63-session median NSE "
                    "turnover among names with a close >= INR 50, 253 complete closes, 63-session volatility <= 80% "
                    "and no +50%/-60% jump in the last 253 sessions (india_momentum.stock_rank filters).",
        "score": "-(sample std, ddof 1, of the last 252 daily adjusted-close returns x sqrt(252)); higher score "
                 "first, ties by symbol (india_factors.rank).",
        "vol_sessions": VOL_DAYS, "annualisation": ANNUAL,
        "selection": "Buffered top 30 (incumbents ranked within the top 60 are kept) against the LV account's own "
                     "holdings; equal weight 1/30 (momentum_improvements.buffered_holdings).",
    },
    "v0_control": "Buffered top-30 (buffer rank 60) equal weight 1/30 by 12-1 momentum, buffered against the V0 "
                  "control's own holdings; identical to the production/india-forward stock_momentum rules.",
    "rebalance": "Last official trading-session close of each calendar month; fill at the next session open.",
    "initial": "Freeze uses the latest completed official close; all three accounts first fill at the open of the "
               "first session after that close whose open is after the freeze time. While no version is active, "
               "the daily command attempts this freeze and writes nothing if provider data are incomplete.",
    "sessions": "Each run processes every completed, unrecorded post-freeze session in date order (one ledger row per "
                "session), each with data as of that session (official bhavcopies ending that day, as-of listing "
                "snapshot, Yahoo histories truncated to it). Orders are timestamped at the run's commit and fill only "
                "at the open of a session that starts after that time; orders saved before a missed session's open "
                "still fill at that open. Any session that is not ready returns waiting_for_data and stops the run "
                "(later sessions wait). Month-end is decided within the month; a December signal whose next session "
                "is in a year the official calendar does not yet cover keeps its fill date open until a run whose "
                "merged, verified calendar covers that year (never guessed).",
    "costs": "Unchanged india_momentum.trade_cost/execute; frozen source contains exact rates.",
    "marks": "Chained Yahoo adjusted returns anchored to saved marks; fractional synthetic TR units, not demat units.",
    "missing_data": "Fail closed: missing required marks/opens raise or wait; never fabricate trades. Official/Yahoo "
                    "close gap >1% on a holding aborts. Fewer than 30 eligible names aborts (review, no tuning).",
    "tax": "Ledger is pre-tax (as india-forward). Indian capital-gains tax is not deducted; the backtest showed LV "
           "loses ~1.2-1.7pp/yr CAGR to tax. Compare after-tax only via the research TaxBook.",
    "evaluation": "Review at 6 and 12 months without parameter tuning. Report LV vs V0 control and NIFTYBEES on "
                  "return, max drawdown, volatility and turnover. A 12-month forward test cannot establish an edge "
                  "statistically; it checks implementation and live behaviour of the pre-registered rule only.",
    "risk": "Paper only. Free-data bias in the live Yahoo universe; no proven edge (backtest holdout DSR 0.68, 118 "
            "trials). LV lagged momentum badly in strong bull markets (2022-2026: 12.0% vs 21.4%/yr after tax).",
    "research_differences": "The backtest used official NSE bhavcopy prices with BSE corporate actions; the forward "
                            "test uses Yahoo adjusted closes (as V0/V4 forward). Jump filter on Yahoo raw and adjusted "
                            "closes (as the V0 control).",
    "liquidity_source": "Median official NSE EQ/BE turnover across the latest 63 completed bhavcopies.",
    "failure_policy": "Required: the official top-200, current holdings/targets and NIFTYBEES. Histories without a "
                      "decision-session close are re-fetched once; then the official bhavcopy close fills that bar "
                      "only, if NSE PREV_CLOSE matches Yahoo's previous-session close within 0.5% and Yahoo's last "
                      "close is the previous official session. If more than 10% of the official top-200 still lack "
                      "it, or a held/target name or NIFTYBEES lacks it, the run writes nothing and returns "
                      "waiting_for_data (provider data incomplete).",
}


class DataNotReady(Exception):
    """The session's official bhavcopy or provider bars are not yet complete."""


def code_sources():
    pending, result = [Path(__file__).resolve()], {}
    while pending:
        path = pending.pop()
        if path.name in result:
            continue
        body = path.read_bytes()
        result[path.name] = body
        for node in ast.walk(ast.parse(body)):
            names = ([alias.name for alias in node.names] if isinstance(node, ast.Import)
                     else [node.module] if isinstance(node, ast.ImportFrom) and node.module else [])
            for name in names:
                dependency = ROOT / (name.split(".")[0] + ".py")
                if dependency.exists():
                    pending.append(dependency)
    return result


def snapshot_dates(envelope):
    payload = envelope["payload"]
    if hashlib.sha256(base.canonical(payload)).hexdigest() != envelope["sha256"]:
        raise ValueError("Holiday snapshot checksum mismatch.")
    return {datetime.strptime(row["tradingDate"], "%d-%b-%Y").date(): row["description"]
            for row in payload["CM"]}


def official_calendar(now):
    """Today's official NSE holiday snapshot, merged with earlier verified snapshots (covers year rollover)."""
    folder = OUTPUT / "calendars"
    path = folder / f"{now.astimezone(scan.IST).date()}.json"
    if path.exists():
        envelope = json.loads(path.read_text())
    else:
        request = urllib.request.Request(base.HOLIDAYS_URL, headers=scan.HEADERS)
        with urllib.request.urlopen(request, timeout=25) as response:
            payload = json.load(response)
        envelope = {"source": base.HOLIDAYS_URL, "fetched_at_ist": now.astimezone(scan.IST).isoformat(),
                    "payload": payload, "sha256": hashlib.sha256(base.canonical(payload)).hexdigest()}
        base.atomic_text(path, json.dumps(envelope, indent=2))
    current = snapshot_dates(envelope)
    if not current or now.astimezone(scan.IST).year not in {date.year for date in current}:
        raise ValueError("Official cash-market holiday list does not cover this year; no guessed calendar.")
    dates = {}
    for other in sorted(folder.glob("*.json")):
        if other != path:
            earlier = snapshot_dates(json.loads(other.read_text()))
            dates.update({day: text for day, text in earlier.items()
                          if day.year not in {d.year for d in current}})
    dates.update(current)
    return dates, envelope


def month_end(day, holidays):
    """Last session of its month, decided within the month only (no next-year calendar needed)."""
    candidate = day + timedelta(days=1)
    while candidate.month == day.month:
        if base.session_hours(candidate, holidays):
            return False
        candidate += timedelta(days=1)
    return True


def latest_completed_session(now, holidays):
    local = now.astimezone(scan.IST)
    hours = base.session_hours(local.date(), holidays)
    if hours and local.time() >= hours[1]:
        return local.date()
    for days in range(1, 16):
        candidate = local.date() - timedelta(days=days)
        if base.session_hours(candidate, holidays):
            return candidate
    raise ValueError("No completed verified session in calendar.")


def fill_session(signal_date, now, holidays):
    """First session after the signal close whose open is after ``now`` (no backdated fills).

    Returns None when that session lies in a year the official calendar does not cover yet (December
    signals); the fill date is then resolved by the first run whose calendar covers the new year.
    """
    candidate = max(signal_date, now.astimezone(scan.IST).date() - timedelta(days=1))
    for _ in range(15):
        try:
            candidate = base.next_session(candidate, holidays)
        except ValueError as exc:
            if str(exc).startswith("Unknown official holiday year") and signal_date.month == 12:
                return None
            raise
        opening = datetime.combine(candidate, base.session_hours(candidate, holidays)[0], scan.IST)
        if now < opening:
            return candidate
    raise ValueError("No future verified session open in calendar.")


# --------------------------------------------------------------------------- pre-registered LV rule


def lv_features(adjusted, raw, volume):
    """Frozen V0 features (india_momentum.features) plus the 252-session annualized volatility for LV."""
    features = model.features(adjusted, raw, volume)
    features["vol252"] = adjusted.pct_change(fill_method=None).rolling(VOL_DAYS, min_periods=VOL_DAYS).std() \
        * math.sqrt(ANNUAL)
    return features


def lv_rank(f, date, official_liquidity=None):
    """LV ranking at a signal close: lowest 252-session volatility first, ties by symbol.

    Universe and filters are exactly ``india_momentum.stock_rank``'s (official top-200 liquidity, close >= 50,
    253 complete closes, 63-session vol <= 80%, no jump) without its momentum requirement, as pre-registered
    (``india_factors.eligible`` + ``rank``; equivalence is unit-tested)."""
    price = f["price"].loc[date]
    adv = f["adv63"].loc[date] if official_liquidity is None else official_liquidity
    candidates = adv.loc[price.ge(50) & adv.notna()].sort_values(ascending=False, kind="stable").head(200)
    complete, vol = f["complete"].loc[date], f["vol63"].loc[date]
    quality = (complete & vol.le(.8) & ~f["jump"].loc[date]).reindex(candidates.index).fillna(False).astype(bool)
    eligible = [symbol for symbol in candidates.index if quality[symbol]]
    vol252 = f["vol252"].loc[date].reindex(eligible).dropna()
    frame = pd.DataFrame({"score": -vol252, "symbol": vol252.index}, index=vol252.index)
    ranking = frame.sort_values(["score", "symbol"], ascending=[False, True], kind="stable")["score"]
    return ranking, {"date": str(date.date()), "top200": len(candidates), "eligible": len(eligible),
                     "ranked": len(ranking)}


def new_accounts():
    capital = float(DESIGNS["capital_inr_per_account"])
    return {name: {"cash": capital, "units": {}, "marks": {}, "high": capital, "equity": capital}
            for name in DESIGNS["accounts"]}


# --------------------------------------------------------------------------- data


def official_close_fallback(frame, decision_date, previous_session, row):
    """Decision-session bar from the official bhavcopy when Yahoo lacks its close (as V4 amendment 1).

    Returns ``(patched_frame, record)`` or ``(None, reason)``. Only the decision-session bar is touched; earlier
    history stays Yahoo. Fails closed unless Yahoo's last close is the previous official session and NSE
    PREV_CLOSE agrees with it within 0.5% (a mismatch indicates a corporate-action price adjustment).
    """
    if row is None:
        return None, "no official EQ/BE bhavcopy row"
    try:
        close, prev_nse = float(row["CLOSE_PRICE"]), float(row["PREV_CLOSE"])
        nse_open, quantity = float(row.get("OPEN_PRICE") or "nan"), float(row.get("TTL_TRD_QNTY") or "nan")
    except (KeyError, TypeError, ValueError):
        return None, "unparseable bhavcopy prices"
    if not (np.isfinite(close) and close > 0 and np.isfinite(prev_nse) and prev_nse > 0):
        return None, "invalid bhavcopy close/previous close"
    prior = frame.loc[frame.index < decision_date].dropna(subset=["Close", "AdjustedClose"])
    if previous_session is None or prior.empty or prior.index[-1] != previous_session:
        return None, "Yahoo's last close is not the previous official session"
    prev_raw, prev_adj = float(prior["Close"].iloc[-1]), float(prior["AdjustedClose"].iloc[-1])
    if prev_raw <= 0 or prev_adj <= 0:
        return None, "invalid Yahoo previous close"
    if abs(prev_nse / prev_raw - 1) > OFFICIAL_PREV_CLOSE_TOLERANCE:
        return None, (f"NSE PREV_CLOSE {prev_nse} vs Yahoo previous close {prev_raw:.4f} differ by more than "
                      f"{OFFICIAL_PREV_CLOSE_TOLERANCE:.1%} (possible corporate action)")
    patched = frame.copy()
    if decision_date not in patched.index:
        patched.loc[decision_date] = np.nan
        patched = patched.sort_index()
    yahoo_open = patched.at[decision_date, "Open"]
    opening = float(yahoo_open) if np.isfinite(yahoo_open) and yahoo_open > 0 else (
        nse_open if np.isfinite(nse_open) and nse_open > 0 else np.nan)
    adjusted = prev_adj * close / prev_raw
    patched.loc[decision_date, ["Close", "AdjustedClose", "Open", "AdjustedOpen"]] = [
        close, adjusted, opening, opening * adjusted / close]
    if not np.isfinite(patched.at[decision_date, "Volume"]) and np.isfinite(quantity):
        patched.loc[decision_date, "Volume"] = quantity
    return patched, {"close": close, "nse_prev_close": prev_nse, "yahoo_prev_close": prev_raw,
                     "open_source": "yahoo" if np.isfinite(yahoo_open) and yahoo_open > 0 else "nse"}


def data_bundle(now, session, required_symbols=(), holidays=None):
    """Official top-200 liquidity + Yahoo adjusted histories as of one completed session."""
    universe, _, _, sessions, provenance = scan.load_official(now, include_current_weekend=True, session_count=63)
    decision_date, official_adv63, top_symbols = base.official_liquidity(universe, sessions)
    if decision_date != max(sessions):
        raise ValueError("Official turnover history is not aligned to the decision session.")
    if decision_date.date() < session:
        raise DataNotReady(f"Official bhavcopy for {session} not yet published (latest {decision_date.date()}).")
    if decision_date.date() != session:
        raise ValueError(f"Official data dated {decision_date.date()} is not the completed session {session}.")
    etfs = {"NIFTYBEES"}
    held = set(required_symbols) - etfs
    stock_symbols = list(dict.fromkeys([*top_symbols, *sorted(held)]))
    required = set(stock_symbols) | etfs | set(required_symbols)
    histories, failures, sources = scan.fetch_many([{"symbol": s} for s in sorted(required)], refresh=False)

    def lacks_close(frame):
        return decision_date not in frame.index or not np.isfinite(frame.at[decision_date, "Close"])

    stale = [{"symbol": s} for s, frame in sorted(histories.items()) if lacks_close(frame)]
    refreshed = []
    if stale:
        fresh, fresh_failures, fresh_sources = scan.fetch_many(stale, refresh=True)
        histories.update(fresh)
        sources.update(fresh_sources)
        refreshed = sorted(fresh)
        failures.extend(row for row in fresh_failures if row["symbol"] not in histories)
    ordered_sessions = sorted(sessions)
    previous_session = ordered_sessions[-2] if len(ordered_sessions) >= 2 else None
    official_fallbacks, official_rejected = [], []
    for symbol in sorted(s for s, frame in histories.items() if lacks_close(frame)):
        patched, detail = official_close_fallback(histories[symbol], decision_date, previous_session,
                                                  sessions[decision_date].get(symbol))
        if patched is None:
            official_rejected.append({"symbol": symbol, "reason": detail})
        else:
            histories[symbol] = patched
            official_fallbacks.append({"symbol": symbol, **detail})
    missing = [s for s in top_symbols if s not in histories or lacks_close(histories[s])]
    if len(missing) > MAX_MISSING_CLOSE_SHARE * len(top_symbols):
        raise DataNotReady(f"No {decision_date.date()} close (Yahoo or guarded official fallback) for "
                           f"{len(missing)}/{len(top_symbols)} of the official top-{len(top_symbols)} "
                           f"(e.g. {', '.join(missing[:5])}); provider data incomplete, retry later.")
    frame = histories.get("NIFTYBEES")
    if frame is not None and (lacks_close(frame) or not np.isfinite(frame.at[decision_date, "Open"])):
        raise DataNotReady(f"No usable {decision_date.date()} bar for NIFTYBEES (Yahoo or guarded official "
                           "fallback); retry later.")
    held = sorted(s for s in set(required_symbols) - etfs if s in histories and lacks_close(histories[s]))
    if held:
        raise DataNotReady(f"No {decision_date.date()} close for held/target {', '.join(held[:5])} (Yahoo or guarded "
                           "official fallback); retry later.")
    optional_failures, fallback_attempts = base.resolve_fetch_failures(
        histories, failures, required, base.nse_adjusted_history_fallback)
    calendar = histories["NIFTYBEES"].dropna(subset=["Open", "Close"]).index
    calendar = calendar[calendar <= decision_date]
    if holidays:
        calendar = calendar[~calendar.isin([pd.Timestamp(day) for day in holidays if str(day) not in base.SPECIAL])]
    if decision_date not in calendar:
        raise DataNotReady(f"NIFTYBEES is missing the official completed session {decision_date.date()}.")
    adjusted = pd.DataFrame({symbol: frame.AdjustedClose.reindex(calendar) for symbol, frame in histories.items()})
    raw = pd.DataFrame({symbol: frame.Close.reindex(calendar) for symbol, frame in histories.items()})
    volume = pd.DataFrame({symbol: frame.Volume.reindex(calendar) for symbol, frame in histories.items()})
    features = lv_features(adjusted, raw, volume)
    features["adv63"].loc[decision_date] = official_adv63.reindex(features["adv63"].columns)
    data_issues = {"non_required_fetch_failures": optional_failures,
                   "required_fallback_attempts": fallback_attempts,
                   "refreshed_stale_histories": refreshed,
                   "official_close_fallbacks": official_fallbacks,
                   "official_close_fallback_rejected": official_rejected,
                   "official_turnover_session_count": len(sessions),
                   "official_turnover_sources": provenance}
    return {"date": str(decision_date.date()), "histories": histories, "features": features,
            "stock_symbols": stock_symbols, "official_adv63": official_adv63,
            "data_issues": data_issues, "sources": sources, "official": sessions[decision_date]}


# --------------------------------------------------------------------------- ledger transitions


def make_pending(state, bundle, now, holidays, initial=False):
    date = pd.Timestamp(bundle["date"])
    f = bundle["features"]
    stock_features = {key: frame.loc[:, bundle["stock_symbols"]] for key, frame in f.items()}
    official = bundle.get("official_adv63")
    v0_rank, v0_stages = model.stock_rank(stock_features, date, official)
    v0_names = buffered_holdings(v0_rank, list(state["accounts"][V0]["units"]), count=COUNT, buffer_rank=BUFFER_RANK)
    ranking, lv_stages = lv_rank(stock_features, date, official)
    lv_names = buffered_holdings(ranking, list(state["accounts"][LV]["units"]), count=COUNT, buffer_rank=BUFFER_RANK)
    if len(v0_names) != COUNT or len(lv_names) != COUNT:
        raise ValueError(f"Fewer than {COUNT} eligible stocks (LV {len(lv_names)}, V0 {len(v0_names)}); selection "
                         "requires review, no tuning.")
    vol252 = f["vol252"].loc[date]
    decision = {"signal_date": str(date.date()), "lv_eligible": lv_stages["eligible"],
                "lv_mean_vol252": float(np.mean([vol252[s] for s in lv_names])),
                "lv_max_vol252": float(max(vol252[s] for s in lv_names)),
                "lv_retained": len(set(lv_names) & set(state["accounts"][LV]["units"])),
                "v0_retained": len(set(v0_names) & set(state["accounts"][V0]["units"])),
                "overlap_lv_v0": len(set(lv_names) & set(v0_names))}
    weights = {LV: {symbol: 1 / COUNT for symbol in lv_names}, V0: {symbol: 1 / COUNT for symbol in v0_names}}
    if initial:
        weights[BENCH] = {"NIFTYBEES": 1.}
    for name, target in weights.items():
        if any(not np.isfinite(w) or w < 0 for w in target.values()) or sum(target.values()) > 1 + 1e-9:
            raise ValueError(f"{name} invalid target weights.")
    involved = set(symbol for group in weights.values() for symbol in group)
    involved |= {symbol for account in state["accounts"].values() for symbol in account["units"]}
    anchors, adv = {}, {}
    for symbol in sorted(involved):
        frame = bundle["histories"][symbol]
        close = frame.at[date, "Close"] if date in frame.index else np.nan
        if not np.isfinite(close) or close <= 0:
            raise ValueError(f"Missing signal-close anchor {symbol}.")
        anchors[symbol] = float(close)
        value = f["adv20"].at[date, symbol]
        adv[symbol] = float(value) if np.isfinite(value) else None
    fill = fill_session(date.date(), now, holidays)
    return {"signal_date": str(date.date()), "created_at_ist": now.astimezone(scan.IST).isoformat(),
            "fill_date": str(fill) if fill else None, "weights": weights, "anchors": anchors, "adv20": adv,
            "filter_counts": {"v0": v0_stages, "lv": lv_stages}, "initial": initial, "lv_decision": decision}


def advance(state, bundle, now, holidays, order_time=None):
    """One atomic transition for a completed session; only orders saved before its open can fill.

    ``order_time`` stamps any new order; callers pass the clock read after data download, just before saving.
    """
    result = copy.deepcopy(state)
    date = bundle["date"]
    day = pd.Timestamp(date).date()
    hours = base.session_hours(day, holidays)
    if not hours or now < datetime.combine(day, hours[1], scan.IST):
        raise ValueError("Not a completed exchange session.")
    if date <= result["freeze_date"]:
        raise ValueError("No backdating: only post-freeze sessions can update accounts.")
    if result.get("last_date") and date <= result["last_date"]:
        raise ValueError("Duplicate or historical account transition.")
    pending, issues, trades = result["pending"], [], []
    if pending and pending["fill_date"] is None:
        resolved = fill_session(pd.Timestamp(pending["signal_date"]).date(),
                                datetime.fromisoformat(pending["created_at_ist"]), holidays)
        if resolved is None:
            raise ValueError("Deferred fill date still unresolved by the official calendar.")
        pending["fill_date"] = str(resolved)
        issues.append(f"Deferred year-end fill date resolved to {resolved} from the new official calendar.")
    previous_session = str(base.next_session(pd.Timestamp(result["last_date"] or result["freeze_date"]).date(),
                                             holidays))
    if previous_session != date:
        issues.append("Missed session(s): marks chained through the gap; no retrospective trades.")
    if pending and pending["fill_date"] < date:
        issues.append(f"Expired missed-open orders for {pending['fill_date']}; no backdated fills.")
        result["pending"] = pending = None
    filling = bool(pending and pending["fill_date"] == date)
    if filling and datetime.fromisoformat(pending["created_at_ist"]) >= datetime.combine(day, hours[0], scan.IST):
        raise ValueError("Order was not saved before the session open.")
    daily = []
    for name, account in result["accounts"].items():
        targets = pending["weights"].get(name) if filling else None
        involved = set(account["units"]) | set(targets or {})
        closes, opens = {}, {}
        for symbol in involved:
            frame = bundle["histories"].get(symbol)
            if frame is None or pd.Timestamp(date) not in frame.index:
                raise ValueError(f"Missing required history/close: {symbol}.")
            held = symbol in account["units"]
            anchor_date = result["last_date"] if held else pending["signal_date"]
            anchor = account["marks"][symbol] if held else pending["anchors"][symbol]
            denominator = frame.at[pd.Timestamp(anchor_date), "AdjustedClose"]
            close = frame.at[pd.Timestamp(date), "AdjustedClose"]
            opening = frame.at[pd.Timestamp(date), "AdjustedOpen"]
            if not np.isfinite(denominator) or denominator <= 0 or not np.isfinite(close) or close <= 0:
                raise ValueError(f"Invalid adjusted return/mark for {symbol}.")
            closes[symbol], opens[symbol] = float(anchor * close / denominator), float(anchor * opening / denominator)
            if targets is not None and (not np.isfinite(opens[symbol]) or opens[symbol] <= 0):
                raise ValueError(f"Missing required opening price {symbol}; no fabricated/partial fill.")
            official = bundle["official"].get(symbol)
            raw = frame.at[pd.Timestamp(date), "Close"]
            if official and abs(raw / float(official["CLOSE_PRICE"]) - 1) > .01:
                raise ValueError(f"Official/Yahoo close disagreement >1% for holding/target {symbol}.")
        fee, turnover = 0., 0.
        if targets is not None:
            adv = {symbol: value if value is not None else np.nan for symbol, value in pending["adv20"].items()}
            account["cash"], account["units"], fee, turnover, fills = model.execute(
                account["cash"], account["units"], targets, opens, account["marks"], adv)
            trades.extend({"account": name, "date": date, "signal_date": pending["signal_date"], **row}
                          for row in fills)
            if not result.get("start_date"):
                result["start_date"] = date
        account["marks"] = {symbol: closes[symbol] for symbol in account["units"]}
        value = sum(quantity * account["marks"][symbol] for symbol, quantity in account["units"].items())
        previous = account["equity"]
        account["equity"] = account["cash"] + value
        account["high"] = max(account["high"], account["equity"])
        if account["cash"] < -1e-6 or account["equity"] <= 0:
            raise ValueError("Long-only account funding invariant failed.")
        capital = DESIGNS["capital_inr_per_account"]
        daily.append({"date": date, "account": name, "equity_inr": account["equity"],
                      "return_since_start_percent": (account["equity"] / capital - 1) * 100,
                      "daily_return_percent": (account["equity"] / previous - 1) * 100,
                      "drawdown_percent": (account["equity"] / account["high"] - 1) * 100,
                      "cash_inr": account["cash"], "holdings_count": len(account["units"]),
                      "equity_exposure_percent": value / account["equity"] * 100,
                      "fees_inr": fee, "turnover": turnover})
    by_name = {row["account"]: row for row in daily}
    for row in daily:
        row["excess_vs_niftybees_percentage_points"] = (row["return_since_start_percent"]
                                                         - by_name[BENCH]["return_since_start_percent"])
        row["excess_vs_v0_control_percentage_points"] = (row["return_since_start_percent"]
                                                          - by_name[V0]["return_since_start_percent"])
    if filling:
        result["pending"] = None
    rebalance = month_end(day, holidays)
    decision = None
    if not result.get("start_date") or rebalance:
        result["pending"] = make_pending(result, bundle, max(now, order_time or now), holidays,
                                         initial=not result.get("start_date"))
        decision = result["pending"]["lv_decision"]
        result.setdefault("decisions", []).append({**decision, "fill_date": result["pending"]["fill_date"]})
    result["last_date"] = date
    return result, {"date": date, "daily": daily, "trades": trades, "issues": issues,
                    "rebalance_day": rebalance, "pending": result["pending"], "lv_decision": decision,
                    "source_hashes": bundle["sources"], "data_issues": bundle.get("data_issues", {})}


# --------------------------------------------------------------------------- reports and storage


def report_text(record, version):
    lines = [f"# India LV forward paper report: {record['date']}", "",
             f"Frozen version: `{version}`. Paper only; no proven edge; estimated costs, no capital-gains tax.", "",
             "| Account | Equity INR | Return | vs NIFTYBEES | vs V0 control | Drawdown | Equity exposure | Holdings |",
             "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for row in record["daily"]:
        lines.append(f"| {row['account']} | {row['equity_inr']:,.2f} | {row['return_since_start_percent']:.2f}% | "
                     f"{row['excess_vs_niftybees_percentage_points']:.2f}pp | "
                     f"{row['excess_vs_v0_control_percentage_points']:.2f}pp | {row['drawdown_percent']:.2f}% | "
                     f"{row['equity_exposure_percent']:.1f}% | {row['holdings_count']} |")
    decision = record.get("lv_decision")
    if decision:
        lines += ["", f"LV decision at {decision['signal_date']} close: {decision['lv_eligible']} eligible names; "
                  f"selected mean 252-session vol {decision['lv_mean_vol252']:.2%} (max {decision['lv_max_vol252']:.2%}); "
                  f"{decision['lv_retained']} LV and {decision['v0_retained']} V0 incumbents kept; "
                  f"{decision['overlap_lv_v0']} names shared with V0."]
    pending = record["pending"]
    lines += ["", "Pending hypothetical targets: " + (f"next open {pending['fill_date']}; "
              + json.dumps(pending["weights"], sort_keys=True) if pending else "none."),
              "", "Data issues: " + ("; ".join(record["issues"]) if record["issues"] else "none reported."),
              "", "Monthly rebalance signal day: " + str(record["rebalance_day"])]
    data_issues = record.get("data_issues", {})
    used = data_issues.get("official_close_fallbacks", [])
    rejected = data_issues.get("official_close_fallback_rejected", [])
    if used or rejected:
        lines += ["", f"Official NSE close fallback (decision-session bar only): {len(used)} symbol(s)"
                  + (": " + ", ".join(row["symbol"] for row in used) if used else "") + "."]
        lines.extend(f"- Fallback rejected `{item['symbol']}`: {item['reason']}" for item in rejected)
    optional = data_issues.get("non_required_fetch_failures", [])
    attempts = data_issues.get("required_fallback_attempts", [])
    if optional or attempts:
        lines += ["", "Fetch detail:"]
        lines.extend(f"- Non-required `{item['symbol']}`: {item['error']}" for item in optional)
        lines.extend(f"- Required `{item['symbol']}` fallback {item['status']}: {item.get('error', '')}"
                     for item in attempts)
    return "\n".join(lines)


def write_csv(path, rows, defaults):
    stream = io.StringIO()
    fields = list(dict.fromkeys(key for row in rows for key in row)) if rows else defaults
    writer = csv.DictWriter(stream, fields)
    writer.writeheader()
    writer.writerows(rows)
    base.atomic_text(path, stream.getvalue().rstrip())
    return stream.getvalue().rstrip()


def export(db, directory, manifest):
    records = [json.loads(row[0]) for row in db.execute("SELECT json FROM days ORDER BY date")]
    for record in records:
        text = report_text(record, manifest["version"])
        base.atomic_text(OUTPUT / "reports" / f"{record['date']}.md", text)
        base.atomic_text(directory / "reports" / f"{record['date']}.md", text)
    daily = write_csv(directory / "daily.csv", [row for record in records for row in record["daily"]],
                      ["date", "account", "equity_inr"])
    base.atomic_text(OUTPUT / "cumulative.csv", daily)
    write_csv(directory / "trades.csv", [row for record in records for row in record["trades"]],
              ["date", "account", "symbol", "action"])
    state = json.loads(db.execute("SELECT json FROM state WHERE id=1").fetchone()[0])
    write_csv(directory / "decisions.csv", state.get("decisions", []), ["signal_date", "lv_eligible", "fill_date"])
    base.atomic_text(directory / "state.json", json.dumps(state, indent=2, allow_nan=False))


def connect(directory):
    return base.connect(directory)


def freeze(now):
    """Create the single LV version; returns ``waiting_for_data`` (writing no ledger) if data are incomplete."""
    active_path, lock = OUTPUT / "active.json", OUTPUT / "freeze.lock"
    if active_path.exists():
        raise ValueError("An active LV version already exists; never overwrite or reset a forward ledger.")
    OUTPUT.mkdir(parents=True, exist_ok=True)
    try:
        lock.open("x").close()
    except FileExistsError as exc:
        raise ValueError(f"Another freeze is in progress ({lock}); remove it only if no run is active.") from exc
    try:
        return _freeze(now, active_path)
    finally:
        lock.unlink(missing_ok=True)


def _freeze(now, active_path):
    holidays, calendar = official_calendar(now)
    session = latest_completed_session(now, holidays)
    try:
        bundle = data_bundle(now, session, holidays=holidays)
    except (DataNotReady, base.DataNotReady) as exc:
        return {"status": "waiting_for_data", "action": "freeze", "date": str(session), "reason": str(exc),
                "note": "No ledger written; the next run retries the freeze."}
    if active_path.exists():
        raise ValueError("An active LV version appeared during the freeze; never overwrite a forward ledger.")
    now = max(now, datetime.now(UTC))   # the order/freeze stamp is never earlier than the real save time
    config = {**DESIGNS, "freeze_at_ist": now.astimezone(scan.IST).isoformat(), "decision_close": bundle["date"]}
    sources = code_sources()
    digest, hashes = base.fingerprint(config, sources)
    version = "lv-" + now.astimezone(scan.IST).strftime("%Y%m%dT%H%M%S") + "-" + digest[:12]
    directory = OUTPUT / "versions" / version
    state = {"freeze_date": bundle["date"], "freeze_at_ist": config["freeze_at_ist"], "accounts": new_accounts(),
             "start_date": None, "last_date": None, "pending": None, "decisions": []}
    state["pending"] = make_pending(state, bundle, now, holidays, initial=True)
    state["decisions"].append({**state["pending"]["lv_decision"], "fill_date": state["pending"]["fill_date"]})
    manifest = {"version": version, "sha256_config_and_code": digest, "config": config,
                "code_sha256": hashes, "initial_sources": bundle["sources"], "initial_calendar": calendar,
                "data_issues_by_date": {bundle["date"]: bundle.get("data_issues", {})},
                "planned_first_fill_date": state["pending"]["fill_date"]}
    directory.mkdir(parents=True, exist_ok=False)
    for name, body in sources.items():
        destination = directory / "code" / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(body)
    base.atomic_text(directory / "manifest.json", json.dumps(manifest, indent=2))
    with connect(directory) as db:
        db.execute("INSERT INTO state VALUES(1,?)", (json.dumps(state, allow_nan=False),))
    with connect(directory) as db:
        export(db, directory, manifest)
    base.atomic_text(active_path, json.dumps({"version": version}))
    decision = state["pending"]["lv_decision"]
    base.atomic_text(OUTPUT / "reports" / f"{bundle['date']}-freeze.md",
                     f"# India LV forward freeze: decision close {bundle['date']}\n\n"
                     f"Version `{version}`; SHA-256 `{digest}`.\n\n"
                     f"Three cash accounts of INR1,000,000 each ({', '.join(DESIGNS['accounts'])}). "
                     "No executed trades. "
                     f"Pending first common fill: {state['pending']['fill_date']} open.\n\n"
                     f"LV: {decision['lv_eligible']} eligible names; selected mean 252-session vol "
                     f"{decision['lv_mean_vol252']:.2%}; {decision['overlap_lv_v0']} names shared with V0.\n\n"
                     "Paper only; no proven edge. Exact target weights are saved in version state.json.")
    return {"status": "frozen", "version": version, "sha256": digest, "decision_close": bundle["date"],
            "first_fill": state["pending"]["fill_date"], "lv_decision": decision,
            "lv_names": sorted(state["pending"]["weights"][LV]),
            "v0_control_names": sorted(state["pending"]["weights"][V0]),
            "data_issues": {key: len(bundle.get("data_issues", {}).get(key, []))
                            for key in ("non_required_fetch_failures", "refreshed_stale_histories",
                                        "official_close_fallbacks")}}


def verify_code(directory, version, manifest):
    """Accept the currently accepted code (frozen or last recorded amendment), or record one pinned amendment."""
    sources = code_sources()
    digest, hashes = base.fingerprint(manifest["config"], sources)
    recorded = manifest.get("amendments", [])
    accepted = recorded[-1] if recorded else manifest
    if digest == accepted["sha256_config_and_code"] and hashes == accepted["code_sha256"]:
        return manifest, None
    previous = accepted["code_sha256"]
    changed = {name for name in hashes if hashes[name] != previous.get(name)} | (set(previous) - set(hashes))
    for entry in AMENDMENTS:
        if (entry["id"] == len(recorded) + 1 and entry["version"] == version and set(hashes) == set(previous)
                and changed == set(entry["changed_files"])
                and all(previous.get(name) == value for name, value in entry["from_code_sha256"].items())
                and (pin := base.approved_pin(version, entry["id"])) is not None
                and pin["sha256_config_and_code"] == digest and pin["code_sha256"] == hashes):
            folder = directory / "amendments" / str(entry["id"]) / "code"
            for name, body in sources.items():
                folder.mkdir(parents=True, exist_ok=True)
                (folder / name).write_bytes(body)
            record = {**entry, "recorded_at_ist": datetime.now(scan.IST).isoformat(),
                      "sha256_config_and_code": digest, "code_sha256": hashes,
                      "previous_sha256_config_and_code": accepted["sha256_config_and_code"],
                      "config_unchanged": True, "archived_code": folder.relative_to(directory).as_posix()}
            manifest = {**manifest, "amendments": [*recorded, record]}
            base.atomic_text(directory / "manifest.json", json.dumps(manifest, indent=2))
            return manifest, record
    raise ValueError("Frozen code/config changed. Refusing this ledger; a separately authorized new version or a "
                     "pinned, approved amendment is required.")


def fill_opens_missing(state, bundle, day):
    pending = state.get("pending")
    if not pending or pending.get("fill_date") != str(day):
        return []
    stamp = pd.Timestamp(day)
    return sorted(symbol for weights in pending["weights"].values() for symbol in weights
                  if (frame := bundle["histories"].get(symbol)) is None or stamp not in frame.index
                  or not np.isfinite(frame.at[stamp, "AdjustedOpen"]) or frame.at[stamp, "AdjustedOpen"] <= 0)


def run(now=None):
    now = now or datetime.now(UTC)
    if not (OUTPUT / "active.json").exists():
        return freeze(now)
    active = json.loads((OUTPUT / "active.json").read_text())
    directory = OUTPUT / "versions" / active["version"]
    holidays, _ = official_calendar(now)
    session = str(latest_completed_session(now, holidays))
    with connect(directory) as db:
        db.execute("BEGIN IMMEDIATE")
        manifest = json.loads((directory / "manifest.json").read_text())
        manifest, amendment = verify_code(directory, active["version"], manifest)
        extra = {"amendment_recorded": amendment["id"]} if amendment else {}
        state = json.loads(db.execute("SELECT json FROM state WHERE id=1").fetchone()[0])
        if session <= state["freeze_date"]:
            return {"status": "skip", "reason": "No completed session after the freeze close yet.",
                    "freeze_close": state["freeze_date"], "first_fill": (state["pending"] or {}).get("fill_date"),
                    **extra}
        sessions = base.completed_sessions_after(state["last_date"] or state["freeze_date"], now, holidays)
        if not sessions:
            export(db, directory, manifest)
            return {"status": "already_recorded", "date": session, **extra}
        processed, waiting = [], None
        for day in sessions:
            live = str(day) == session
            as_of = now if live else datetime.combine(day, base.CATCH_UP_AS_OF, scan.IST)
            required = {symbol for account in state["accounts"].values() for symbol in account["units"]}
            if state["pending"]:
                required |= {symbol for weights in state["pending"]["weights"].values() for symbol in weights}
            try:
                listing = None if live else base.seed_listing_snapshot(day)
                bundle = data_bundle(as_of, day, required, holidays)
                if missing := fill_opens_missing(state, bundle, day):
                    raise DataNotReady(f"No {day} open for pending targets {', '.join(missing[:5])}; retry later.")
            except (DataNotReady, base.DataNotReady) as exc:
                waiting = {"date": str(day), "reason": str(exc)}
                break
            before = state["pending"]
            state, record = advance(state, bundle, as_of, holidays, order_time=max(now, datetime.now(UTC)))
            new = state["pending"] if state["pending"] and state["pending"]["signal_date"] == str(day) else None
            if new and before and before.get("fill_date") and before["fill_date"] > str(day):
                record["issues"].append(f"Unfilled targets from signal {before['signal_date']} superseded by this "
                                        "newer signal (catch-up spanned two signal days).")
            if not live:
                record["catch_up"] = {"as_of_ist": as_of.isoformat(),
                                      "recorded_at_ist": datetime.now(scan.IST).isoformat(),
                                      "listing_snapshot": listing}
            manifest.setdefault("data_issues_by_date", {})[record["date"]] = bundle.get("data_issues", {})
            db.execute("INSERT INTO days VALUES(?,?)", (record["date"], json.dumps(record, allow_nan=False)))
            db.execute("UPDATE state SET json=? WHERE id=1", (json.dumps(state, allow_nan=False),))
            processed.append((record, bundle))
        base.finalize_new_orders(db, state, [item[0] for item in processed], now,
                                 lambda day, saved: fill_session(day, saved, holidays), state.get("decisions"))
        db.commit()  # One transaction: the write lock is held for the whole catch-up (no interleaved runner).
        if processed:
            base.atomic_text(directory / "manifest.json", json.dumps(manifest, indent=2))
        export(db, directory, manifest)
    if not processed:
        return {"status": "waiting_for_data", **waiting, "written": False, **extra}
    record, bundle = processed[-1]
    outcome = {"status": "updated", "date": record["date"], "issues": record["issues"],
               "rebalance_day": record["rebalance_day"], "lv_decision": record["lv_decision"],
               "official_close_fallbacks": [row["symbol"] for row in
                                            bundle["data_issues"].get("official_close_fallbacks", [])],
               "daily": record["daily"], **extra}
    if len(processed) > 1 or "catch_up" in record:
        outcome["sessions_recorded"] = [item[0]["date"] for item in processed]
    if waiting:
        outcome["waiting_for_data"] = waiting
    return outcome


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--freeze", action="store_true",
                        help="Create the single immutable LV version once, without historical fills.")
    args = parser.parse_args()
    try:
        outcome = freeze(datetime.now(UTC)) if args.freeze else run()
        print(json.dumps(outcome, indent=2, allow_nan=False))
    except (OSError, ValueError, KeyError, RuntimeError, sqlite3.Error) as exc:
        base.atomic_text(OUTPUT / "errors" / f"{datetime.now(scan.IST):%Y-%m-%dT%H%M%S}.json",
                         json.dumps({"error": f"{type(exc).__name__}: {exc}", "no_broker": True}))
        print(f"LV forward paper run failed: {exc}", file=sys.stderr)
        sys.exit(1)
