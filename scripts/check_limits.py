"""Two limits of the data that the README warns about. Takes about a minute. Only build dates are read.

1. When shares are far below cost, is a strike at cost quoted at all?
2. Can missing strikes be filled with estimated prices? It looks tempting, and this shows why it is wrong.
"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from covered_calls.market import BID, DTE, EXPIRY, STRIKE, Market
from covered_calls.scoring import score
from covered_calls.strategy import (
    DELTA_TOLERANCE,
    MINIMUM_BID,
    ONE_MONTH,
    TWO_WEEKS,
    Call,
    Rules,
    assigned_holdings,
    pick_call,
    run_rules,
)

FINALIST = Rules(0.10, one_month=False, at_or_above_cost=True, entry_filter="earnings")


def missing_strikes(market, holdings, window):
    """For shares over 25% below cost: how often no strike at cost is quoted, and how far strikes go."""
    days = missing = still_bid = 0
    highest = []
    for holding in holdings:
        close, split = market.close[holding.stock], market.split[holding.stock]
        held = market.quote_days[(market.quote_days > holding.start) & (market.quote_days < holding.end)]
        for day in held:
            quotes = market.quotes_on(holding.stock, day)
            if quotes is None or not close[day] / split[day] <= 0.75 * holding.cost:
                continue
            quotes = quotes[(quotes[:, DTE] >= window[0]) & (quotes[:, DTE] <= window[1])]
            if not len(quotes):
                continue
            days += 1
            top = quotes[np.argmax(quotes[:, STRIKE])]
            highest.append(top[STRIKE] / close[day] - 1)
            if top[STRIKE] < holding.cost * split[day] - 0.005:
                missing += 1
                still_bid += top[BID] >= MINIMUM_BID
    return days, missing / days, still_bid / missing, np.median(highest)


class FillMissing:
    """Picks a call as usual, but when none is quoted it estimates strikes that aren't listed."""

    def __init__(self):
        self.filled = {}

    def __call__(self, market, holding, day, rules):
        call = pick_call(market, holding, day, rules)
        if call is None:
            call = self.estimate(market, holding, day, rules)
            if call:
                self.filled[holding.stock, market.days[day]] = call
        return call

    def estimate(self, market, holding, day, rules):
        shortest, longest, preferred = ONE_MONTH if rules.one_month else TWO_WEEKS
        quotes = market.quotes_on(holding.stock, day)
        quotes = quotes[(quotes[:, DTE] >= shortest) & (quotes[:, DTE] <= longest)]
        if not len(quotes):
            return None
        expiry = int(quotes[np.argmin(np.abs(quotes[:, DTE] - preferred)), EXPIRY])
        highest_listed = quotes[:, STRIKE].max()
        cost = holding.cost * market.split[holding.stock][day]
        strikes = market.close[holding.stock][day] * np.arange(1.01, 2.5, 0.01)

        best = None
        for strike in strikes[strikes >= cost]:
            quote = market.quote(holding.stock, day, strike, expiry)
            if quote is None or (quote.bid < MINIMUM_BID and strike > highest_listed):
                break  # strikes further out are only cheaper
            if quote.bid < MINIMUM_BID or quote.delta > rules.delta + DELTA_TOLERANCE:
                continue
            if best is None or abs(quote.delta - rules.delta) < abs(best.delta - rules.delta):
                best = Call(strike, expiry, quote.bid, quote.delta)
        return best


def impossible_prices(market, filled):
    """Share of filled-in calls priced above the real bid on the nearest lower strike.

    A call with a lower strike is always worth at least as much, so nobody would have paid that price.
    """
    impossible = 0
    for (stock, date), call in filled.items():
        quotes = market.quotes_on(stock, market.days.get_loc(date))
        lower = quotes[(quotes[:, EXPIRY] == call.expiry) & (quotes[:, STRIKE] <= call.strike + 0.005)]
        impossible += lower[np.argmax(lower[:, STRIKE]), BID] < call.bid - 1e-6
    return impossible / len(filled)


def main():
    market = Market.load()
    holdings = assigned_holdings(market)
    print("Shares more than 25% below cost:")
    for name, window in (("about 1 month out", ONE_MONTH), ("about 2 weeks out", TWO_WEEKS)):
        days, missing, still_bid, highest = missing_strikes(market, holdings, window)
        print(f"  {name}: {days:,} days with quotes. No strike at or above cost on {missing:.1%} of them.")
        print(f"    The highest strike was typically {highest:.0%} above the share price.")
        print(f"    On {still_bid:.0%} of the days without one, that highest strike still had a real bid.")

    print(f"\n{FINALIST.name}")
    pick = FillMissing()
    for name, run in (
        ("real quotes only", run_rules(market, holdings, FINALIST)),
        ("missing strikes filled in", run_rules(market, holdings, FINALIST, pick)),
    ):
        s = score(run.trades)
        interval = f"{s['low']:+.2f} to {s['high']:+.2f}"
        print(f"  {name}: {s['trades']} trades, {s['profit']:+.2f}% each, {interval}")
    sold = set(zip(run.trades.stock, run.trades.opened))
    filled = {key: call for key, call in pick.filled.items() if key in sold}
    wrong = impossible_prices(market, filled)
    print(f"  {len(filled)} trades used a filled-in price. {wrong:.0%} of those prices were impossible.")


if __name__ == "__main__":
    main()
