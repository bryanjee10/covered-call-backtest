import unittest

import numpy as np
import pandas as pd

from covered_calls.scoring import longest_dry_spell, longest_losing_run, month_ranges, score


def trades(profits, premium=1.0, opened=None, **columns):
    """One trade a week from January 2020, each held for 14 days, unless told otherwise."""
    profits = np.asarray(profits, float)
    opened = pd.date_range("2020-01-06", periods=len(profits), freq="7D") if opened is None else opened
    table = pd.DataFrame({"opened": opened, "profit": profits, "premium": premium})
    table["closed"] = table.opened + pd.Timedelta(days=14)
    table = table.assign(
        stock="ABC", days_held=14, cost=100.0, last_strike=110.0, cash_needed=0.0,
        outcome="expired", estimated_exit=False,
    )  # fmt: skip
    return table.assign(**columns)


class Ranges(unittest.TestCase):
    def test_the_range_surrounds_the_average_and_is_repeatable(self):
        table = trades(np.random.default_rng(0).normal(0.5, 2, 300))
        (low, high), _ = month_ranges(table)
        self.assertLess(low, table.profit.mean())
        self.assertGreater(high, table.profit.mean())
        self.assertEqual((low, high), tuple(month_ranges(table)[0]))

    def test_trades_that_lose_together_make_the_range_wider(self):
        """The same 240 results, spread evenly over 24 months or bunched into good and bad months."""
        months = pd.date_range("2020-01-01", periods=24, freq="MS")
        opened = pd.DatetimeIndex(np.repeat(months, 10))
        spread_out = trades(np.tile([1.0, -1.0], 120), opened=opened)
        bunched = trades(np.repeat(np.tile([1.0, -1.0], 12), 10), opened=opened)
        self.assertEqual(spread_out.profit.sum(), bunched.profit.sum())
        width = lambda table: np.ptp(month_ranges(table)[0])
        self.assertAlmostEqual(width(spread_out), 0)
        self.assertGreater(width(bunched), 0.5)


class PassMarks(unittest.TestCase):
    def failed(self, table):
        result = score(table)
        return [number for number in (2, 3, 4, 5) if not result[f"mark_{number}"]]

    def test_steady_profits_pass_everything(self):
        self.assertEqual(self.failed(trades(np.full(300, 0.9))), [])
        self.assertTrue(score(trades(np.full(300, 0.9)))["passes"])

    def test_mark_2_needs_the_whole_range_above_zero(self):
        lucky = np.full(60, -0.1)
        lucky[30] = 20.0  # one big win makes the average positive
        result = score(trades(lucky))
        self.assertGreater(result["profit"], 0)
        self.assertFalse(result["mark_2"])

    def test_mark_3_limits_wipe_outs(self):
        profits = np.full(300, 0.9)
        profits[::75] = -10.5  # 4 in 300 lose more than ten premiums
        self.assertIn(3, self.failed(trades(profits)))
        profits = np.full(300, 0.9)
        profits[::75] = -9.5  # the same number, each just under ten premiums
        self.assertNotIn(3, self.failed(trades(profits)))

    def test_mark_4_allows_no_sale_below_cost(self):
        outcome = ["called at or above cost"] + ["expired"] * 299
        fine = trades(np.full(300, 0.9), outcome=outcome)
        self.assertNotIn(4, self.failed(fine))
        self.assertIn(4, self.failed(fine.assign(last_strike=99.0)))

    def test_mark_5_limits_the_worst_three_months(self):
        profits = np.full(300, 0.9)
        profits[100:110] = -6.0  # ten bad weeks in a row, each under ten premiums
        self.assertIn(5, self.failed(trades(profits)))
        profits[100:110] = -1.0
        self.assertNotIn(5, self.failed(trades(profits)))

    def test_too_few_trades_are_not_scored(self):
        self.assertEqual(score(trades(np.ones(19))), {"trades": 19})


class Streaks(unittest.TestCase):
    def test_longest_losing_run_goes_by_closing_date(self):
        table = trades([1, -1, -1, 0, 1, -1])
        self.assertEqual(longest_losing_run(table), 3)  # a zero counts as a loss
        self.assertEqual(longest_losing_run(table.sample(frac=1, random_state=1)), 3)

    def test_longest_dry_spell(self):
        self.assertEqual(longest_dry_spell(pd.Series([1, -1, 0.5, 0.5, 1, -1])), 2)
        self.assertEqual(longest_dry_spell(pd.Series([1.0, 1.0, 1.0])), 0)


if __name__ == "__main__":
    unittest.main()
