"""A tiny made-up market, so every rule can be tested without downloading anything."""
import numpy as np
import pandas as pd

from covered_calls.market import Market
from covered_calls.strategy import Holding

DAYS = pd.bdate_range("2024-01-01", periods=120)  # day 0 is Monday 1 January 2024


def call_quote(day, days_to_expiry, strike, bid, ask=None, delta=0.10, iv=0.50, stock="ABC"):
    """One quoted call. `day` is a position in DAYS."""
    return {
        "day": DAYS[day],
        "stock": stock,
        "expiry": DAYS[day] + pd.Timedelta(days=days_to_expiry),
        "dte": days_to_expiry,
        "strike": strike,
        "bid": bid,
        "ask": bid + 0.02 if ask is None else ask,
        "iv": iv,
        "delta": delta,
    }


def make_market(price, calls=(), puts=(), split=1.0, earnings=(), end=DAYS[-1], rate=0.0):
    """One stock called ABC. `price` is one number, or one per day. The bill rate is a percentage."""
    columns = list(call_quote(0, 14, 100, 1.0))
    close = pd.DataFrame({"ABC": np.broadcast_to(price, len(DAYS)).astype(float)}, index=DAYS)
    close["^IRX"] = rate
    factor = pd.DataFrame({"ABC": np.broadcast_to(split, len(DAYS)).astype(float)}, index=DAYS)
    calls = pd.DataFrame(list(calls) or [call_quote(0, 14, 1e6, 0.0, 0.0)], columns=columns)
    puts = pd.DataFrame(list(puts) or [call_quote(0, 37, 1.0, 0.0, delta=0.0)], columns=columns)
    universe = pd.DataFrame({"year": [2024], "day": [DAYS[0]], "stock": ["ABC"]})
    dates = pd.DatetimeIndex(earnings).values.astype("datetime64[D]").astype(int)
    return Market(close, factor, calls, puts, universe, {"ABC": np.sort(dates)}, end)


def holding(cost=100.0, start=0, end=len(DAYS) - 1):
    return Holding("ABC", start, end, cost)


def prices(before, after, change_on):
    """A price that jumps once, on day `change_on`."""
    return np.where(np.arange(len(DAYS)) < change_on, float(before), float(after))
