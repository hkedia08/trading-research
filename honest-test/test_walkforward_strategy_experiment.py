import unittest

import numpy as np
import pandas as pd

from walkforward_strategy_experiment import (
    build_targets,
    evaluate,
    period_bounds,
    simulate_window,
)


class WalkForwardStrategyTests(unittest.TestCase):
    def test_strategies_share_common_dates_and_have_fixed_names(self):
        dates = pd.bdate_range("2019-01-01", periods=1300)
        close = pd.Series(100 * np.exp(np.arange(1300) * 0.0002), index=dates)
        prices = pd.DataFrame({"Open": close, "Close": close}, index=dates)
        targets = build_targets(prices)
        self.assertEqual(
            list(targets),
            [
                "Buy and hold",
                "5/20 SMA crossover",
                "200-day SMA regime",
                "50-day SMA regime",
                "50/200 SMA crossover",
                "252-session momentum regime",
            ],
        )
        self.assertTrue(all(target.index.equals(dates) for target in targets.values()))

    def test_signal_does_not_change_before_modified_close(self):
        dates = pd.bdate_range("2019-01-01", periods=400)
        close = pd.Series(100 + np.arange(400, dtype=float), index=dates)
        prices = pd.DataFrame({"Open": close, "Close": close}, index=dates)
        baseline = build_targets(prices)
        changed = prices.copy()
        changed.iloc[-1, changed.columns.get_loc("Close")] = 1.0
        modified = build_targets(changed)
        for name in baseline:
            pd.testing.assert_series_equal(baseline[name].iloc[:-1], modified[name].iloc[:-1])

    def test_next_open_trade_is_cash_funded_and_costed(self):
        dates = pd.bdate_range("2024-01-01", periods=4)
        prices = pd.DataFrame({"Open": [100.0, 100.0, 110.0, 110.0]}, index=dates)
        target = pd.Series([True, True, False, False], index=dates)
        result = simulate_window(prices, target, dates[1], dates[3], fee=0.001, starting_cash=100.0)
        expected = 100 / 1.001 * 1.1 * (1 - 0.001)
        self.assertAlmostEqual(result["ending_equity"], expected)
        self.assertEqual((result["entries"], result["exits"]), (1, 1))
        self.assertLessEqual(result["max_exposure_percent"], 100.0)
        self.assertGreater(result["average_exposure_percent"], 0.0)
        self.assertLessEqual(result["average_exposure_percent"], 100.0)

    def test_latest_window_signal_is_not_filled_at_same_close(self):
        dates = pd.bdate_range("2024-01-01", periods=3)
        prices = pd.DataFrame({"Open": [100.0, 101.0, 102.0]}, index=dates)
        target = pd.Series([False, False, True], index=dates)
        result = simulate_window(prices, target, dates[1], dates[2], starting_cash=100.0)
        self.assertEqual(result["entries"], 0)
        self.assertEqual(result["ending_equity"], 100.0)

    def test_periods_are_chronological_and_later_starts_after_2022(self):
        dates = pd.bdate_range("2019-01-01", periods=2000)
        prices = pd.DataFrame({"Open": np.ones(len(dates)), "Close": np.ones(len(dates))}, index=dates)
        periods = period_bounds(prices)
        self.assertEqual(periods["full"][0], dates[252])
        self.assertLess(periods["early"][1], pd.Timestamp("2023-01-01"))
        self.assertGreaterEqual(periods["later"][0], pd.Timestamp("2023-01-01"))
        self.assertEqual(periods["full"][1], dates[-1])

    def test_archived_us_comparison_is_rederived_with_costs(self):
        import rederive_us_market_experiment as us

        histories, _ = us.load_archive()
        archived = pd.read_csv(us.ARCHIVE / "comparison.csv")
        recomputed = evaluate(histories)
        result = us.compare(recomputed, archived)
        self.assertTrue(result["pass"], result)
        self.assertEqual(result["archived_rows"], 270)
        case = us.case_detail(histories, archived)
        self.assertGreater(case["fees_usd"], 0)
        self.assertAlmostEqual(case["difference_usd"], 0, delta=us.TOLERANCE)

        tampered = archived.copy()
        tampered.loc[0, "ending_equity"] += 0.01
        self.assertFalse(us.compare(recomputed, tampered)["pass"])
        self.assertFalse(us.compare(recomputed, archived.iloc[1:])["pass"])
        duplicated = pd.concat([archived, archived.iloc[[0]]], ignore_index=True)
        self.assertEqual(us.compare(recomputed, duplicated)["missing_or_duplicate_keys"], 1)
        self.assertFalse(us.compare(recomputed, duplicated)["pass"])
        self.assertFalse(us.compare(pd.concat([recomputed, recomputed.iloc[[0]]]), duplicated)["pass"])
        for column in ("ending_equity", "start"):
            blank = archived.copy()
            blank.loc[0, column] = np.nan
            self.assertFalse(us.compare(recomputed, blank)["pass"], column)
        missing_key = archived.copy()
        missing_key.loc[0, "strategy"] = np.nan
        self.assertFalse(us.compare(recomputed, missing_key)["pass"])


if __name__ == "__main__":
    unittest.main()
