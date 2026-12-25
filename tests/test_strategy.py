import unittest

import numpy as np
import pandas as pd

from covered_calls.config import FEE
from covered_calls.strategy import Rules, assigned_holdings, run_rules
from tests.helpers import DAYS, call_quote, holding, make_market, prices

ANY_STRIKE = Rules(0.10, one_month=False, at_or_above_cost=False)
AT_COST = Rules(0.10, one_month=False, at_or_above_cost=True)


class EndOfACall(unittest.TestCase):
    """Shares at $80 that cost $100. A call sold for $0.50 on day 5 expires on day 15."""

    def only_trade(self, rules, price, strike=90, more_quotes=(), split=1.0, cost=100.0, **market):
        quotes = [call_quote(5, 14, strike, 0.50), *more_quotes]
        market = make_market(price, quotes, split=split, **market)
        trades = run_rules(market, [holding(cost)], rules).trades
        self.assertEqual(len(trades), 1)
        return trades.iloc[0]

    def dollars(self, trade, spot=80):
        return trade.profit * spot / 100

    def test_expires_worthless(self):
        trade = self.only_trade(ANY_STRIKE, 80)
        self.assertEqual(trade.outcome, "expired")
        self.assertAlmostEqual(self.dollars(trade), 0.50 - FEE)
        self.assertEqual(trade.closed, DAYS[15])

    def test_a_rally_past_a_strike_above_cost_is_a_loss_against_holding(self):
        trade = self.only_trade(AT_COST, prices(80, 112, 10), strike=105)
        self.assertEqual(trade.outcome, "called at or above cost")
        self.assertAlmostEqual(self.dollars(trade), 0.50 - 7 - 2 * FEE)

    def test_shares_are_never_sold_below_cost(self):
        trade = self.only_trade(ANY_STRIKE, prices(80, 95, 10), strike=90)
        self.assertEqual(trade.outcome, "bought back at expiry")
        slippage = 0.02 * 5
        self.assertAlmostEqual(self.dollars(trade), 0.50 - 5 - slippage - 2 * FEE)

    def test_a_stock_split_changes_nothing(self):
        """A 2-for-1 split on day 8: half the price, and `split` counts today's shares per old share."""
        day = np.arange(len(DAYS))
        plain = self.only_trade(ANY_STRIKE, np.where(day < 10, 80.0, 95.0))
        after_split = np.select([day < 8, day < 10], [80.0, 40.0], 47.5)
        same = self.only_trade(ANY_STRIKE, after_split, split=np.where(day < 8, 2.0, 1.0), cost=50.0)
        self.assertAlmostEqual(plain.profit, same.profit)
        self.assertEqual(plain.outcome, same.outcome)

    def test_a_stock_that_stops_trading_is_settled_at_its_last_price(self):
        trade = self.only_trade(ANY_STRIKE, prices(80, np.nan, 9))
        self.assertEqual(trade.closed, DAYS[8])
        self.assertEqual(trade.outcome, "expired")

    def test_a_call_still_open_when_the_data_ends_is_not_counted(self):
        market = make_market(80, [call_quote(5, 14, 90, 0.50)], end=DAYS[12])
        self.assertEqual(len(run_rules(market, [holding(end=12)], ANY_STRIKE).trades), 0)

    def test_buying_back_at_three_times_the_premium_pays_the_ask(self):
        rules = Rules(0.10, False, False, exit="buy back")
        quotes = [call_quote(7, 12, 90, 1.30, 1.40, 0.2), call_quote(8, 11, 90, 1.45, 1.60, 0.3)]
        trade = self.only_trade(rules, 80, more_quotes=quotes)
        self.assertEqual((trade.outcome, trade.closed), ("bought back at 3x", DAYS[8]))
        self.assertAlmostEqual(self.dollars(trade), 0.50 - 1.60 - 2 * FEE)

    def test_a_roll_takes_the_highest_strike_that_still_pays(self):
        rules = Rules(0.10, False, False, exit="roll")
        quotes = [
            call_quote(8, 11, 90, 1.45, 1.60, delta=0.45),
            call_quote(8, 32, 92, 2.50, 2.60, delta=0.40),
            call_quote(8, 32, 94, 1.75, 1.85, delta=0.30),  # the highest one with a $0.10 credit
            call_quote(8, 32, 96, 1.65, 1.75, delta=0.25),
        ]
        trade = self.only_trade(rules, 80, more_quotes=quotes)
        self.assertEqual((trade.rolls, trade.last_strike, trade.outcome), (1, 94, "expired"))
        self.assertAlmostEqual(self.dollars(trade), 0.50 - 1.60 + 1.75 - 3 * FEE)

    def test_without_a_credit_the_call_is_bought_back(self):
        rules = Rules(0.10, False, False, exit="roll")
        quotes = [
            call_quote(8, 11, 90, 1.45, 1.60, delta=0.45),
            call_quote(8, 32, 94, 1.65, 1.75, delta=0.30),
        ]
        trade = self.only_trade(rules, 80, more_quotes=quotes)
        self.assertEqual(trade.outcome, "no credit roll, bought back")
        self.assertAlmostEqual(self.dollars(trade), 0.50 - 1.60 - 2 * FEE)


class OpeningACall(unittest.TestCase):
    def count(self, rules, price, quotes, **market):
        return len(run_rules(make_market(price, quotes, **market), [holding()], rules).trades)

    def test_only_when_shares_are_at_least_10_percent_below_cost(self):
        quotes = [call_quote(5, 14, 105, 0.50)]
        self.assertEqual(self.count(ANY_STRIKE, 90.0, quotes), 1)
        self.assertEqual(self.count(ANY_STRIKE, 90.5, quotes), 0)

    def test_the_cost_floor(self):
        below, above = call_quote(5, 14, 95, 0.60), call_quote(5, 14, 100, 0.40)
        trades = run_rules(make_market(80, [below, above]), [holding()], AT_COST).trades
        self.assertEqual(list(trades.strike), [100])
        self.assertEqual(self.count(AT_COST, 80, [below]), 0)

    def test_one_call_at_a_time(self):
        quotes = [call_quote(day, 14, 90, 0.50) for day in (5, 8, 14, 15, 16)]
        trades = run_rules(make_market(80, quotes), [holding()], ANY_STRIKE).trades
        self.assertEqual(list(trades.opened), [DAYS[5], DAYS[16]])

    def test_a_worthless_bid_or_the_wrong_delta_is_skipped(self):
        self.assertEqual(self.count(ANY_STRIKE, 80, [call_quote(5, 14, 90, 0.04)]), 0)
        self.assertEqual(self.count(ANY_STRIKE, 80, [call_quote(5, 14, 90, 0.50, delta=0.14)]), 0)
        self.assertEqual(self.count(ANY_STRIKE, 80, [call_quote(5, 14, 90, 0.50, delta=0.06)]), 0)

    def test_no_call_is_sold_over_an_earnings_report(self):
        rules = Rules(0.10, False, False, entry_filter="earnings")
        quotes = [call_quote(5, 14, 90, 0.50)]
        self.assertEqual(self.count(rules, 80, quotes, earnings=[DAYS[15]]), 0)
        self.assertEqual(self.count(rules, 80, quotes, earnings=[DAYS[16]]), 1)
        self.assertEqual(self.count(rules, 80, quotes, earnings=[]), 0)  # an unknown date is a no

    def test_the_trend_filter_needs_a_price_above_its_20_day_average(self):
        rules = Rules(0.10, False, False, entry_filter="trend")
        quotes = [call_quote(30, 14, 95, 0.50)]
        self.assertEqual(self.count(rules, np.linspace(70, 85, len(DAYS)), quotes), 1)
        self.assertEqual(self.count(rules, np.linspace(85, 70, len(DAYS)), quotes), 0)


class Assignment(unittest.TestCase):
    def test_a_put_that_finishes_in_the_money_creates_a_holding(self):
        put = call_quote(0, 37, 95, 2.0, delta=-0.30)
        path = np.select([np.arange(len(DAYS)) < 10, np.arange(len(DAYS)) < 60], [100.0, 80.0], 96.0)
        (only,) = assigned_holdings(make_market(path, puts=[put]))
        expiry = make_market(path).index_of(int((DAYS[0] + pd.Timedelta(days=37)).timestamp() // 86400))
        self.assertEqual((only.cost, only.start, only.end), (95, expiry, 60))  # ends back at cost

    def test_a_put_that_finishes_out_of_the_money_does_not(self):
        put = call_quote(0, 37, 95, 2.0, delta=-0.30)
        self.assertEqual(assigned_holdings(make_market(100, puts=[put])), [])


if __name__ == "__main__":
    unittest.main()
