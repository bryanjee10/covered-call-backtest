"""Do the published numbers follow from the published trades? Needs only the results folder."""
import json
import unittest

import numpy as np
import pandas as pd

from covered_calls.config import BUILD_END, RESULTS, ROOT
from covered_calls.scoring import score

NOT_FROM_THE_LOG = ("days_without_call", "trades", "passes")  # the first needs the market data


def trade_log(file):
    return pd.read_csv(RESULTS / file, parse_dates=["opened", "closed"])


def readme_row(version, row):
    """One line of the README's tables."""
    return (
        f"| {version} | {row.trades:,.0f} | {row.win_rate:.0f}% | {row.premium:.2f} | {row.profit:+.2f} "
        f"| {row.low:+.2f} to {row.high:+.2f} | {row.lost_over_10_premiums:.1f}% "
        f"| {row.worst_5_percent_vs_premium:.0f}% | {row.worst_3_months_in_premium_months:.0f} |"
    )


class PublishedNumbers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.versions = pd.read_csv(RESULTS / "versions.csv")
        held_back = pd.read_csv(RESULTS / "held_back.csv")
        cls.held_back = held_back[held_back.group == "all"]
        cls.readme = (ROOT / "README.md").read_text(encoding="utf-8")

    def check_scores(self, table, log):
        self.assertEqual(set(table.version), set(log.version))
        for row in table.itertuples():
            again = score(log[log.version == row.version])
            self.assertEqual(again["trades"], row.trades)
            self.assertEqual(again["passes"], row.passes)
            for name, value in again.items():
                if name not in NOT_FROM_THE_LOG:
                    np.testing.assert_allclose(value, getattr(row, name), atol=2e-3, err_msg=name)

    def test_build_scores_follow_from_the_trades(self):
        self.check_scores(self.versions, trade_log("trades.csv.gz"))

    def test_held_back_scores_follow_from_the_trades(self):
        self.check_scores(self.held_back, trade_log("held_back_trades.csv.gz"))

    def test_nothing_passed(self):
        self.assertEqual(len(self.versions), 20)
        self.assertFalse(self.versions.passes.any())
        self.assertFalse(self.held_back.passes.any())

    def test_the_two_periods_do_not_overlap(self):
        self.assertLessEqual(trade_log("trades.csv.gz").closed.max(), BUILD_END)
        self.assertGreater(trade_log("held_back_trades.csv.gz").closed.min(), BUILD_END)

    def test_the_readme_tables_match_the_results(self):
        for table in (self.versions, self.held_back):
            for row in table.itertuples():
                self.assertIn(readme_row(row.version, row), self.readme)

    def test_the_readme_quotes_the_shares_alone_correctly(self):
        saved = json.loads((RESULTS / "shares_without_calls.json").read_text())
        for period in saved.values():
            self.assertIn(f"{period['shares']:.1f}% against {period['spy']:.1f}%", self.readme)


if __name__ == "__main__":
    unittest.main()
