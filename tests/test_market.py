import unittest

import numpy as np
import pandas as pd

from covered_calls.market import day_numbers
from covered_calls.pricing import black_scholes_call
from tests.helpers import DAYS, call_quote, make_market


class BlackScholes(unittest.TestCase):
    def test_textbook_value(self):
        price, delta = black_scholes_call(spot=100, strike=100, days=365, volatility=0.20, rate=0.05)
        self.assertAlmostEqual(price, 10.4506, places=4)
        self.assertAlmostEqual(delta, 0.6368, places=4)

    def test_never_worth_less_than_using_it_today(self):
        price, _ = black_scholes_call(spot=150, strike=100, days=30, volatility=0.01, rate=-0.05)
        self.assertEqual(price, 50)

    def test_on_expiry_day_only_the_in_the_money_part_is_left(self):
        self.assertEqual(black_scholes_call(103, 100, 0, 0.5, 0.05), (3, 1.0))
        self.assertEqual(black_scholes_call(97, 100, 0, 0.5, 0.05), (0, 0.0))


class NoLookAhead(unittest.TestCase):
    def test_nothing_after_the_end_date_is_kept(self):
        quotes = [call_quote(day, 14, 110, 0.50) for day in (5, 50)]
        market = make_market(100, quotes, end=DAYS[30])
        self.assertEqual(len(market.days), 31)
        self.assertEqual(len(market.close["ABC"]), 31)
        self.assertEqual(list(market.quoted_days("ABC")[0]), [5])

    def test_a_date_past_the_data_is_unknown(self):
        market = make_market(100, end=DAYS[30])
        self.assertIsNone(market.index_of(int(day_numbers(DAYS[31]))))
        self.assertEqual(market.index_of(int(day_numbers(DAYS[30]))), 30)

    def test_a_weekend_expiry_falls_on_the_friday_before(self):
        market = make_market(100)
        saturday = pd.Timestamp("2024-01-20")
        self.assertEqual(market.days[market.index_of(int(day_numbers(saturday)))].day_name(), "Friday")


class Quotes(unittest.TestCase):
    def setUp(self):
        """Calls priced at a flat 40% volatility, 28 days out, with a 4 cent gap around the true price."""
        self.true = {k: black_scholes_call(100, k, 28, 0.40, 0.0) for k in (105, 110, 115, 120)}
        rows = [
            call_quote(10, 28, k, price - 0.02, price + 0.02, delta, 0.40)
            for k, (price, delta) in self.true.items()
        ]
        self.market = make_market(100, rows)
        self.expiry = int(day_numbers(DAYS[10])) + 28

    def test_a_listed_quote_is_used_as_it_is(self):
        quote = self.market.quote("ABC", 10, 110, self.expiry)
        self.assertFalse(quote.estimated)
        self.assertAlmostEqual(quote.bid, self.true[110][0] - 0.02)

    def test_a_hidden_quote_is_worked_out_from_its_neighbours(self):
        quote = self.market.quote("ABC", 10, 110, self.expiry, hide_exact=True)
        self.assertTrue(quote.estimated)
        self.assertAlmostEqual((quote.bid + quote.ask) / 2, self.true[110][0], places=6)
        self.assertAlmostEqual(quote.delta, self.true[110][1], places=6)

    def test_old_quotes_are_not_used(self):
        self.assertIsNotNone(self.market.quote("ABC", 20, 110, self.expiry))
        self.assertIsNone(self.market.quote("ABC", 21, 110, self.expiry))

    def test_volatility_between_two_expiries_uses_total_variance(self):
        near = np.array([[20, 100, 1, 1.1, 0.50, 0.5, 0]])
        far = np.array([[40, 100, 1, 1.1, 0.30, 0.5, 0]])
        volatility = self.market.implied_volatility(np.vstack([near, far]), 100, 30, 0.0)
        self.assertAlmostEqual(volatility**2 * 30, (0.50**2 * 20 + 0.30**2 * 40) / 2)


if __name__ == "__main__":
    unittest.main()
