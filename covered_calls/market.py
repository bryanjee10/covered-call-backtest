"""Share prices and option quotes, with a rule for days that have no quote.

Days are positions in the list of trading days. Expiries are calendar day numbers (days since 1970),
because an expiry can fall on a day the market is shut.
"""
import math
from typing import NamedTuple

import numpy as np
import pandas as pd

from .config import BUILD_END, DATA, RAW, TABLES
from .pricing import black_scholes_call

# Columns of a quote table.
DTE, STRIKE, BID, ASK, IV, DELTA, EXPIRY = range(7)


class Quote(NamedTuple):
    bid: float
    ask: float
    delta: float
    estimated: bool  # True when it was worked out from other quotes


def day_numbers(dates):
    return np.asarray(dates).astype("datetime64[D]").astype(int)


class Market:
    """Everything known up to `end`. Later rows are dropped on loading, so a trade can't see the future."""

    def __init__(self, close, split, calls, puts, universe, earnings, end):
        close, split = close.loc[:end], split.loc[:end]
        calls, puts = calls[calls.day <= end], puts[puts.day <= end]

        self.end = end
        self.days = close.index
        self.day_number = day_numbers(self.days.values)
        self.rate = close["^IRX"].ffill().fillna(0).to_numpy() / 100  # 3-month Treasury bill
        self.universe = universe[universe.day <= end]
        self.earnings = earnings
        self.puts = puts

        stocks = set(calls.stock) | set(puts.stock)
        self.close = {stock: close[stock].to_numpy() for stock in stocks}
        self.split = {stock: split[stock].to_numpy() for stock in stocks}
        self.quote_days = np.sort(self.days.get_indexer(calls.day.unique()))
        self._quotes = self._index_quotes(calls)
        self._volatility_history = {}

    @classmethod
    def load(cls, end=BUILD_END):
        if not (TABLES / "calls.pkl").exists():
            raise SystemExit(f"No market data in {DATA}. The README lists the download steps.")

        def prices(name):
            return pd.read_csv(RAW / f"{name}.csv.gz", index_col="date", parse_dates=True)

        members = pd.read_csv(RAW / "members.csv").drop_duplicates("ticker")
        column = members.set_index("ticker").stock.to_dict()
        reports = pd.read_csv(
            RAW / "earnings.csv", usecols=["act_symbol", "date"], parse_dates=["date"]
        )
        reports["stock"] = reports.act_symbol.map(column).fillna(reports.act_symbol)
        earnings = {
            stock: np.sort(day_numbers(rows.date.values)) for stock, rows in reports.groupby("stock")
        }
        return cls(
            close=prices("close"),
            split=prices("split"),
            calls=pd.read_pickle(TABLES / "calls.pkl"),
            puts=pd.read_pickle(TABLES / "puts.pkl"),
            universe=pd.read_csv(TABLES / "universe.csv", parse_dates=["day"]),
            earnings=earnings,
            end=end,
        )

    def _index_quotes(self, calls):
        """{stock: (days with quotes, one table per day)}, so a lookup never scans the whole file."""
        calls = calls.assign(
            position=self.days.get_indexer(calls.day), expiry_number=day_numbers(calls.expiry.values)
        ).sort_values(["stock", "position", "expiry_number", "strike"])
        quotes = {stock: (np.array([], int), []) for stock in self.close}
        columns = ["dte", "strike", "bid", "ask", "iv", "delta", "expiry_number"]
        for stock, rows in calls.groupby("stock"):
            table = rows[columns].to_numpy(float)
            table[:, STRIKE] = table[:, STRIKE].round(2)
            days, starts = np.unique(rows.position.to_numpy(), return_index=True)
            quotes[stock] = (days, np.split(table, starts[1:]))
        return quotes

    def index_of(self, day_number):
        """Last trading day on or before a calendar day. None if the data ends before it."""
        if day_number > self.day_number[-1]:
            return None
        return int(np.searchsorted(self.day_number, day_number, side="right") - 1)

    def stocks_with_quotes(self, at_least=1):
        return [stock for stock, (days, _) in self._quotes.items() if len(days) >= at_least]

    def quoted_days(self, stock):
        return self._quotes[stock]

    def quotes_on(self, stock, day):
        """That day's call quotes, or None."""
        days, tables = self._quotes[stock]
        k = np.searchsorted(days, day)
        return tables[k] if k < len(days) and days[k] == day else None

    def latest_quotes(self, stock, day, look_back=10):
        """The newest quotes up to `day` as (day, table), or None if they are too old."""
        days, tables = self._quotes[stock]
        k = np.searchsorted(days, day, side="right") - 1
        if k >= 0 and day - days[k] <= look_back:
            return int(days[k]), tables[k]
        return None

    @staticmethod
    def implied_volatility(quotes, spot, days, moneyness):
        """Read between the nearest quoted strikes and expiries. Flat beyond the last strike."""
        quotes = quotes[(quotes[:, IV] > 0.01) & (quotes[:, BID] > 0)]
        if not len(quotes):
            return None
        expiries = np.unique(quotes[:, DTE])
        shorter, longer = expiries[expiries <= days], expiries[expiries >= days]
        near = shorter[-1] if len(shorter) else longer[0]
        far = longer[0] if len(longer) else shorter[-1]

        points = []
        for expiry in sorted({near, far}):
            rows = quotes[quotes[:, DTE] == expiry]
            smile = np.interp(moneyness, np.log(rows[:, STRIKE] / spot), rows[:, IV])
            points.append((expiry, float(smile)))
        if len(points) == 1:
            return points[0][1]
        # Between two expiries, total variance (volatility squared x time) moves in a straight line.
        (t1, v1), (t2, v2) = points
        weight = (days - t1) / (t2 - t1)
        variance = v1 * v1 * t1 * (1 - weight) + v2 * v2 * t2 * weight
        return math.sqrt(max(variance / days, 1e-6))

    @staticmethod
    def bid_ask_gap(quotes, mid):
        """Typical gap, as a share of the middle price, on the five calls priced closest to `mid`."""
        quotes = quotes[quotes[:, BID] > 0]
        if not len(quotes):
            return 0.10
        mids = (quotes[:, BID] + quotes[:, ASK]) / 2
        nearest = np.argsort(np.abs(np.log(mids / max(mid, 0.01))))[:5]
        return float(np.median((quotes[nearest, ASK] - quotes[nearest, BID]) / mids[nearest]))

    def quote(self, stock, day, strike, expiry, hide_exact=False):
        """The listed quote if there is one, otherwise a worked-out one, or None.

        `hide_exact` ignores the listed quote. The checks use it to measure how good the estimates are.
        """
        spot, days_left = self.close[stock][day], expiry - self.day_number[day]
        quotes = self.quotes_on(stock, day)
        if quotes is not None:
            exact = (quotes[:, EXPIRY] == expiry) & (np.abs(quotes[:, STRIKE] - strike) < 0.005)
            if hide_exact:
                quotes = quotes[~exact]
            elif exact.any() and quotes[exact][0, ASK] > 0:
                listed = quotes[exact][0]
                return Quote(listed[BID], listed[ASK], listed[DELTA], False)

        source = (day, quotes) if quotes is not None and len(quotes) else self.latest_quotes(stock, day)
        if source is None:
            return None
        quote_day, quotes = source
        volatility = self.implied_volatility(
            quotes, self.close[stock][quote_day], days_left, math.log(strike / spot)
        )
        if volatility is None:
            return None
        mid, delta = black_scholes_call(spot, strike, days_left, volatility, self.rate[day])
        half_gap = max(mid * self.bid_ask_gap(quotes, mid) / 2, 0.005)
        return Quote(max(mid - half_gap, 0.0), mid + half_gap, delta, True)

    def volatility_rank(self, stock, day):
        """Share of the past year's weeks with a lower at-the-money implied volatility.

        One reading a week. None without 30 weeks of history.
        """
        if stock not in self._volatility_history:
            days, tables = self._quotes[stock]
            readings = [
                self.implied_volatility(table, self.close[stock][d], 30, 0.0) or np.nan
                for d, table in zip(days, tables)
            ]
            self._volatility_history[stock] = days, np.array(readings)
        days, readings = self._volatility_history[stock]
        today = np.searchsorted(days, day)
        past_year = (days >= day - 252) & (days < day) & ~np.isnan(readings)
        if not past_year.any() or np.isnan(readings[today]):
            return None
        weeks = (self.day_number[days[past_year]] - 4) // 7
        weekly = readings[past_year][np.unique(weeks, return_index=True)[1]]
        return None if len(weekly) < 30 else float((weekly < readings[today]).mean())
