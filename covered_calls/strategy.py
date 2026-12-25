"""The trading rules: which shares are below cost, which call is sold on them, and how each call ends.

Prices inside a trade are in the dollars of the day it opened. `Market.split` converts between days.
"""
from dataclasses import dataclass
from typing import NamedTuple

import numpy as np
import pandas as pd

from .config import FEE
from .market import ASK, BID, DELTA, DTE, EXPIRY, STRIKE, day_numbers

# Days to expiry: shortest, longest, preferred.
ONE_MONTH = (21, 45, 30)
TWO_WEEKS = (10, 20, 14)

DELTA_TOLERANCE = 0.035
MINIMUM_BID = 0.05
HIGHEST_PRICE_TO_COST = 0.90  # calls are sold only while the shares are at least 10% below cost
TWO_YEARS = 504  # trading days

EXIT_NAMES = {"buy back": "buy back at 3x", "roll": "roll at 0.40"}
FILTER_NAMES = {
    "earnings": "no earnings",
    "volatility": "high volatility only",
    "trend": "above 20-day average",
    "premium": "premium 0.5%+",
}


@dataclass(frozen=True)
class Rules:
    """One version of the strategy."""

    delta: float
    one_month: bool  # True: 21-45 days to expiry. False: 10-20 days
    at_or_above_cost: bool  # True: never sell a strike below what the shares cost
    exit: str = "hold"  # or "buy back", "roll"
    entry_filter: str = ""  # or "earnings", "volatility", "trend", "premium"

    @property
    def name(self):
        parts = [
            f"{self.delta:.2f} delta",
            "1 month" if self.one_month else "2 weeks",
            "at or above cost" if self.at_or_above_cost else "any strike",
        ]
        if self.exit != "hold":
            parts.append(EXIT_NAMES[self.exit])
        if self.entry_filter:
            parts.append(FILTER_NAMES[self.entry_filter])
        return ", ".join(parts)


class Holding(NamedTuple):
    """Shares from an assigned put. `cost` is in today's-share dollars, so splits don't move it."""

    stock: str
    start: int
    end: int
    cost: float


class Call(NamedTuple):
    strike: float
    expiry: int  # calendar day number
    bid: float
    delta: float


class Run(NamedTuple):
    trades: pd.DataFrame
    eligible_days: int
    days_without_call: int


# ---------------------------------------------------------------- shares below cost


def assigned_holdings(market):
    """Sell a put on each of the year's stocks on the first quote day of every month.

    Puts that finish in the money leave the holder with shares that cost more than they are worth.
    Those are the holdings the calls are tested on. The puts' own profit isn't counted.
    """
    stocks_of = {year: set(rows.stock) for year, rows in market.universe.groupby("year")}
    holdings, busy_until = [], {}
    for date, puts in market.puts.groupby("day"):
        day = market.days.get_loc(date)
        for stock, choices in puts.groupby("stock"):
            if stock not in stocks_of.get(date.year, ()) or busy_until.get(stock, -1) >= day:
                continue
            put = nearest_put(choices)
            if put is None:
                continue
            holding, busy_until[stock] = follow_put(market, stock, day, put)
            if holding:
                holdings.append(holding)
    return holdings


def nearest_put(choices, delta=-0.30, days=37):
    """The put closest to 37 days and then to a delta of 0.30, which must be within 0.10."""
    choices = choices[(choices.delta - delta).abs() <= 0.10]
    if choices.empty:
        return None
    expiry = choices.expiry.iloc[(choices.dte - days).abs().argmin()]
    choices = choices[choices.expiry == expiry]
    return choices.iloc[(choices.delta - delta).abs().argmin()]


def follow_put(market, stock, day, put):
    """Return (holding or None, the day the stock is free for another put)."""
    close, split = market.close[stock], market.split[stock]
    expiry = market.index_of(int(day_numbers(put.expiry)))
    if expiry is None:  # still open when the data ends
        return None, len(market.days)
    cost = float(put.strike) / split[day]
    if np.isnan(close[expiry]) or close[expiry] / split[expiry] >= cost:
        return None, expiry

    # The holding ends when the stock closes back at cost, stops trading, or after two years.
    after = slice(expiry + 1, expiry + 1 + TWO_YEARS)
    path = close[after] / split[after]
    done = np.flatnonzero((path >= cost) | np.isnan(path))
    end = expiry + 1 + int(done[0]) if len(done) else min(expiry + TWO_YEARS, len(close) - 1)
    return Holding(stock, expiry, end, cost), end


# ---------------------------------------------------------------- choosing a call


def pick_call(market, holding, day, rules):
    """The call to sell on `day`, or None if nothing suitable is quoted."""
    quotes = market.quotes_on(holding.stock, day)
    if quotes is None:
        return None
    shortest, longest, preferred = ONE_MONTH if rules.one_month else TWO_WEEKS
    cost = holding.cost * market.split[holding.stock][day]
    in_window = quotes[(quotes[:, DTE] >= shortest) & (quotes[:, DTE] <= longest)]

    usable = in_window[
        (in_window[:, BID] >= MINIMUM_BID)
        & (in_window[:, ASK] >= in_window[:, BID])
        & (in_window[:, DELTA] > 0)
        & (in_window[:, DELTA] <= rules.delta + DELTA_TOLERANCE)
    ]
    if rules.at_or_above_cost:
        usable = usable[usable[:, STRIKE] >= cost - 0.005]
    else:
        usable = usable[usable[:, DELTA] >= rules.delta - DELTA_TOLERANCE]

    if not len(usable):
        return None

    expiry = usable[np.argmin(np.abs(usable[:, DTE] - preferred)), EXPIRY]
    usable = usable[usable[:, EXPIRY] == expiry]
    best = usable[np.argmin(np.abs(usable[:, DELTA] - rules.delta))]
    return Call(best[STRIKE], int(best[EXPIRY]), best[BID], best[DELTA])


def filter_allows(market, holding, day, call, rules):
    """Round 3: one extra condition before a call may be sold."""
    stock = holding.stock
    if rules.entry_filter == "earnings":
        # The next report must be known and come after expiry. An unknown date counts as a no.
        today = market.day_number[day]
        reports = market.earnings.get(stock, np.array([]))
        ahead = reports[reports >= today]
        return len(ahead) > 0 and ahead[0] - today <= 130 and ahead[0] > call.expiry
    if rules.entry_filter == "volatility":
        rank = market.volatility_rank(stock, day)
        return rank is not None and rank >= 0.5
    if rules.entry_filter == "trend":
        last_20 = slice(day - 19, day + 1)
        prices = market.close[stock][last_20] / market.split[stock][last_20]
        return prices[-1] > np.nanmean(prices)
    if rules.entry_filter == "premium":
        return call.bid / market.close[stock][day] >= 0.005
    return True


# ---------------------------------------------------------------- following a call


def find_roll(market, stock, day, strike, expiry, ask):
    """The highest strike that still pays a net credit of $0.10, up to 4 weeks later and 60 days out."""
    quotes = market.quotes_on(stock, day)
    if quotes is None:
        return None
    usable = quotes[
        (quotes[:, EXPIRY] > expiry)
        & (quotes[:, EXPIRY] <= expiry + 28)
        & (quotes[:, DTE] <= 60)
        & (quotes[:, STRIKE] > strike)
        & (quotes[:, BID] - ask >= 0.10)
    ]
    if not len(usable):
        return None
    best = usable[np.lexsort((usable[:, DTE], -usable[:, STRIKE]))[0]]
    return Call(best[STRIKE], int(best[EXPIRY]), best[BID], best[DELTA])


def follow_call(market, holding, opened, call, rules):
    """Follow one call, and its rolls, to the end.

    Returns (trade, closing day), or None if it can't finish inside the data. Profit is the call's own
    result: the shares are held either way, so a rally past the strike counts as a loss.
    """
    stock = holding.stock
    close, split = market.close[stock], market.split[stock]
    strike, expiry, last_day = call.strike, call.expiry, market.index_of(call.expiry)
    if last_day is None:
        return None

    premium = cash = call.bid - FEE
    cash_needed, rolls, estimated_exit, outcome = 0.0, 0, False, None
    day = opened
    while outcome is None:
        day += 1
        trading = day < len(close) and not np.isnan(close[day])

        if not trading or day >= last_day:  # expiry, or the stock stopped trading
            day = min(day, last_day) if trading else day - 1
            to_opening_dollars = split[opened] / split[day]
            in_the_money = max(close[day] - strike / to_opening_dollars, 0.0) * to_opening_dollars
            if in_the_money <= 0:
                outcome = "expired"
            elif strike / split[opened] >= holding.cost - 1e-6:
                outcome = "called at or above cost"
                cash -= in_the_money + FEE
            else:  # shares are never sold below cost, so the call is bought back that day
                outcome = "bought back at expiry"
                paid = in_the_money + max(0.02 * in_the_money, 0.05) + FEE
                cash -= paid
                cash_needed = max(cash_needed, paid)
            break

        if rules.exit == "hold":
            continue
        to_opening_dollars = split[opened] / split[day]
        quote = market.quote(stock, day, strike / to_opening_dollars, expiry)
        if quote is None:
            continue
        ask = quote.ask * to_opening_dollars

        if rules.exit == "buy back" and ask >= 3 * call.bid:
            outcome = "bought back at 3x"
        elif rules.exit == "roll" and quote.delta >= 0.40 and market.quotes_on(stock, day) is not None:
            new = find_roll(market, stock, day, strike / to_opening_dollars, expiry, quote.ask)
            if new:
                last_day = market.index_of(new.expiry)
                if last_day is None:
                    return None
                cash += new.bid * to_opening_dollars - ask - 2 * FEE
                strike, expiry = new.strike * to_opening_dollars, new.expiry
                rolls += 1
                estimated_exit |= quote.estimated
            else:
                outcome = "no credit roll, bought back"
        if outcome:
            cash -= ask + FEE
            cash_needed = max(cash_needed, ask)
            estimated_exit |= quote.estimated

    percent = 100 / close[opened]  # every amount is a share of the stock price when the call was sold
    trade = {
        "stock": stock,
        "opened": market.days[opened],
        "closed": market.days[day],
        "days_held": max(int(market.day_number[day] - market.day_number[opened]), 1),
        "cost": holding.cost * split[opened],
        "below_cost": 100 * (1 - close[opened] / split[opened] / holding.cost),
        "strike": call.strike,
        "days_to_expiry": int(call.expiry - market.day_number[opened]),
        "delta": call.delta,
        "bid": call.bid,
        "premium": premium * percent,
        "profit": cash * percent,
        "cash_needed": cash_needed * percent,
        "rolls": rolls,
        "last_strike": strike,
        "outcome": outcome,
        "estimated_exit": bool(estimated_exit),
        "share_move": 100 * (close[day] / split[day] / (close[opened] / split[opened]) - 1),
    }
    return trade, day


def run_rules(market, holdings, rules, pick=pick_call):
    """Every trade of one version, one call at a time on each holding."""
    trades, eligible_days, days_without_call = [], 0, 0
    for holding in holdings:
        price = market.close[holding.stock] / market.split[holding.stock]
        days = market.quote_days
        free_from = holding.start
        for day in days[(days > holding.start) & (days < holding.end)]:
            if day <= free_from or not price[day] <= HIGHEST_PRICE_TO_COST * holding.cost:
                continue
            if market.quotes_on(holding.stock, day) is None:
                continue
            eligible_days += 1
            call = pick(market, holding, day, rules)
            if call is None:
                days_without_call += 1
                continue
            if not filter_allows(market, holding, day, call, rules):
                continue
            result = follow_call(market, holding, day, call, rules)
            if result is None:
                break
            trade, free_from = result
            trades.append(trade)
    return Run(pd.DataFrame(trades), eligible_days, days_without_call)
