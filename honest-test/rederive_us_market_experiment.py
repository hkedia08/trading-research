"""Re-derive the archived U.S. ETF comparison offline with the shared fixed-rule engine.

The saved ``us-market-experiment`` results have no original runner or data pins. This read-only
check feeds the 15 archived OHLC CSVs, cut at the Indian runner's END date, through
``walkforward_strategy_experiment.evaluate`` (same rules, next-open fills, 0.05% per side) and
compares every archived row. Agreement shows the archive is explained by this engine and these
CSVs; it does not establish data provenance, tradability or profitability. No files are written.
"""

import hashlib
import sys
from pathlib import Path

import numpy as np
import pandas as pd

import walkforward_strategy_experiment as wf

ARCHIVE = Path(__file__).resolve().parent / "us-market-experiment"
KEYS = ["index", "period", "strategy"]
TEXT = ["start", "end"]
NUMBERS = ["return_percent", "cagr_percent", "sharpe", "max_drawdown_percent", "entries", "exits", "fees",
           "max_exposure_percent", "average_exposure_percent", "ending_equity"]
# The archive is rounded to 6 decimals, so recomputed values can differ by up to 5e-7.
TOLERANCE = 1e-6
EXPECTED_ROWS = 270
CASE = ("SPY", "full", "200-day SMA regime")


def load_archive(folder=ARCHIVE):
    histories, digests = {}, {}
    for path in sorted(folder.glob("*.csv")):
        if path.name == "comparison.csv":
            continue
        content = path.read_bytes()
        digests[path.name] = hashlib.sha256(content.replace(b"\r\n", b"\n")).hexdigest()
        frame = pd.read_csv(path, parse_dates=["Date"]).set_index("Date").sort_index()
        histories[path.stem] = frame.loc[: wf.END]
    return histories, digests


def _key_problems(frame):
    keys = frame[KEYS]
    return int(keys.isna().any(axis=1).sum() + keys.duplicated().sum())


def compare(recomputed, archived, expected_rows=EXPECTED_ROWS):
    """Pass only for complete, uniquely keyed tables whose dates match and values agree within tolerance."""
    key_problems = _key_problems(archived) + _key_problems(recomputed)
    merged = archived.merge(recomputed, on=KEYS, how="outer", suffixes=("_archived", "_new"), indicator=True)
    unmatched = int((merged["_merge"] != "both").sum())
    both = merged[merged["_merge"] == "both"]
    text_mismatches = int(sum((both[f"{col}_archived"].isna() | both[f"{col}_new"].isna()
                               | (both[f"{col}_archived"] != both[f"{col}_new"])).sum() for col in TEXT))
    non_finite, worst = 0, 0.0
    for col in NUMBERS:
        new = pd.to_numeric(both[f"{col}_new"], errors="coerce").astype(float)
        old = pd.to_numeric(both[f"{col}_archived"], errors="coerce").astype(float)
        finite = np.isfinite(new) & np.isfinite(old)
        non_finite += int((~finite).sum())
        if finite.any():
            worst = max(worst, float((new[finite] - old[finite]).abs().max()))
    passed = (len(archived) == len(recomputed) == len(both) == expected_rows and key_problems == 0
              and unmatched == 0 and text_mismatches == 0 and non_finite == 0 and worst <= TOLERANCE)
    return {"archived_rows": len(archived), "recomputed_rows": len(recomputed), "matched_rows": len(both),
            "expected_rows": expected_rows, "missing_or_duplicate_keys": key_problems,
            "unmatched_rows": unmatched, "date_mismatches": text_mismatches, "non_finite_values": non_finite,
            "max_abs_diff": worst, "pass": passed}


def case_detail(histories, archived, symbol=CASE[0], period=CASE[1], strategy=CASE[2]):
    prices = histories[symbol]
    target = wf.build_targets(prices)[strategy]
    start, end = wf.period_bounds(prices)[period]
    net = wf.simulate_window(prices, target, start, end)
    gross = wf.simulate_window(prices, target, start, end, fee=0.0)
    row = archived[(archived["index"] == symbol) & (archived["period"] == period)
                   & (archived["strategy"] == strategy)].iloc[0]
    return {"symbol": symbol, "period": period, "strategy": strategy, "start": start.strftime("%Y-%m-%d"),
            "end": end.strftime("%Y-%m-%d"), "starting_cash_usd": wf.STARTING_CASH, "fee_per_side": wf.FEE,
            "round_trips": net["exits"], "gross_ending_equity_usd": gross["ending_equity"],
            "fees_usd": net["fees"], "net_ending_equity_usd": net["ending_equity"],
            "archived_ending_equity_usd": float(row["ending_equity"]),
            "difference_usd": net["ending_equity"] - float(row["ending_equity"])}


def main():
    histories, digests = load_archive()
    archived = pd.read_csv(ARCHIVE / "comparison.csv")
    result = compare(wf.evaluate(histories), archived)
    print(f"Input CSVs (SHA-256 of LF-normalized bytes; the archive records no pins): {len(digests)}")
    for name, digest in digests.items():
        print(f"  {name} {digest}")
    print("Table:", result)
    if not result["pass"]:
        print("FAIL: the archived U.S. comparison was not re-derived completely within tolerance.")
        return 1
    print("Case:", case_detail(histories, archived))
    print("Costs modelled: 0.05% per buy and per sell only. Excluded: taxes, slippage, spreads, dividends, "
          "fund fees, financing and tracking differences.")
    print(f"PASS: all {result['archived_rows']} archived rows re-derived within {TOLERANCE:g}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
