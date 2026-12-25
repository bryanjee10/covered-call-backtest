"""Checks on the real data and the engine, to run before trusting any result. Takes about a minute.

Pass mark 1 is the BXMD check below. Only build dates are read. For checks that need no download, see tests/.
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from covered_calls.config import BUILD_END, QUOTES_START, RAW
from covered_calls.market import ASK, BID, DELTA, DTE, EXPIRY, IV, STRIKE, Market, day_numbers
from covered_calls.pricing import black_scholes_call
from covered_calls.strategy import Rules, assigned_holdings, run_rules

results = []


def check(name, passed, detail):
    results.append(bool(passed))
    print(f"{'PASS' if passed else 'FAIL'}  {name}  ({detail})", flush=True)


def dolthub_prices():
    prices = pd.read_csv(
        RAW / "dolt_prices.csv.gz", usecols=["date", "act_symbol", "open", "close"], parse_dates=["date"]
    )
    prices = prices[(prices.date >= QUOTES_START) & (prices.date <= BUILD_END)]
    return prices.drop_duplicates(["date", "act_symbol"])


def closing_prices(market, prices):
    """Every close the test can use, against a second provider."""
    stocks = [s for s in market.universe.stock.unique() if "~" not in s]  # ~ marks DoltHub's own prices
    first = market.days.searchsorted(QUOTES_START)
    mine = pd.DataFrame({s: market.close[s] for s in stocks}, index=market.days).iloc[first:].stack()
    other = prices[prices.act_symbol.isin(stocks)].set_index(["date", "act_symbol"]).close
    both = pd.concat({"mine": mine, "other": other}, axis=1, join="inner").dropna()
    gap = (both.mine / both.other - 1).abs()
    close = (gap <= 0.005).mean()
    check(
        "Closing prices match a second provider within 0.5%",
        close >= 0.99,
        f"{close:.2%} of {len(both):,} closes on {len(both.index.unique(1))} stocks",
    )
    # In DoltHub's file these tickers belonged to other companies in earlier years.
    most = gap[gap > 0.005].groupby(level=1).size().nlargest(5)
    print("      most mismatches:", ", ".join(f"{stock} {days}" for stock, days in most.items()))


def quote_days_and_estimates(market, draws=6000):
    """Do quotes belong to the day they are stamped with, and how good are worked-out prices?"""
    random = np.random.default_rng(1)
    stocks = market.stocks_with_quotes(at_least=51)
    same_day, day_before, errors, gaps = [], [], [], []
    for _ in range(draws):
        stock = stocks[random.integers(len(stocks))]
        days, tables = market.quoted_days(stock)
        k = random.integers(1, len(days))
        day, quotes = int(days[k]), tables[k]
        today, yesterday = market.close[stock][day], market.close[stock][day - 1]
        if not np.isfinite(today + yesterday):
            continue

        near = (quotes[:, DELTA] > 0.45) & (quotes[:, DELTA] < 0.55) & (quotes[:, IV] > 0.05)
        at_the_money = quotes[near & (quotes[:, BID] > 0.3)]
        if len(at_the_money):
            row = at_the_money[0]
            mid = (row[BID] + row[ASK]) / 2
            for spot, misses in ((today, same_day), (yesterday, day_before)):
                price, _ = black_scholes_call(spot, row[STRIKE], row[DTE], row[IV], market.rate[day])
                misses.append(abs(price / mid - 1))

        low_delta = (quotes[:, DELTA] >= 0.07) & (quotes[:, DELTA] <= 0.24) & (quotes[:, BID] >= 0.05)
        low_delta = quotes[low_delta & (quotes[:, DTE] >= 10) & (quotes[:, DTE] <= 45)]
        if len(low_delta):
            row = low_delta[random.integers(len(low_delta))]
            estimate = market.quote(stock, day, row[STRIKE], int(row[EXPIRY]), hide_exact=True)
            if estimate:
                errors.append((estimate.bid + estimate.ask) / (row[BID] + row[ASK]) - 1)
            gaps.append((row[ASK] - row[BID]) / ((row[ASK] + row[BID]) / 2))

    check(
        "Quotes fit the same day's close better than the day before's",
        np.median(same_day) < np.median(day_before),
        f"typical miss {np.median(same_day):.1%} against {np.median(day_before):.1%}",
    )
    size = np.abs(errors)
    check(
        "Worked-out low-delta prices are within a median 10% of real ones",
        np.median(size) <= 0.10,
        f"median {np.median(size):.1%}, average lean {np.mean(errors):+.1%}, {len(size):,} calls",
    )
    print(f"      bid-ask gap on those calls: median {np.median(gaps):.0%} of the middle price")


def engine_against_bxmd(market, prices):
    """Pass mark 1: sell the next 0.30 delta SPY call on every monthly expiry day, like Cboe's BXMD index.

    Middle prices and no fee, like the index. Cboe's rulebook values the expiring call at the opening
    prices, so the old call is settled at SPY's open. The new one uses closing quotes, all we have.
    """
    spy = market.close["SPY"]
    opens = prices[prices.act_symbol == "SPY"].set_index("date").open.reindex(market.days).to_numpy()
    adjusted = pd.read_csv(RAW / "adjusted.csv.gz", index_col="date", parse_dates=True)["SPY"]
    adjusted = adjusted.reindex(market.days).to_numpy()
    bxmd = pd.read_csv(RAW / "bxmd.csv", index_col=0, parse_dates=True).iloc[:, 0]
    bxmd = bxmd.reindex(market.days).ffill().to_numpy()

    third_fridays = pd.date_range("2019-03-01", market.end, freq="WOM-3FRI")
    expiry_days = [market.index_of(number) for number in day_numbers(third_fridays)]
    months = []
    for start, end in zip(expiry_days, expiry_days[1:]):
        found = market.latest_quotes("SPY", start, look_back=3)
        if found is None:
            continue
        _, quotes = found
        expiry = int(market.day_number[end])
        listed = quotes[np.abs(quotes[:, EXPIRY] - expiry) <= 1]
        if len(listed):
            row = listed[np.argmin(np.abs(listed[:, DELTA] - 0.30))]
            strike, expiry = row[STRIKE], int(row[EXPIRY])
        else:
            strikes = np.round(spy[start] * np.arange(1.0, 1.15, 0.0025))
            strike = min(strikes, key=lambda k: abs(market.quote("SPY", start, k, expiry).delta - 0.30))
        quote = market.quote("SPY", start, strike, expiry)
        premium = (quote.bid + quote.ask) / 2
        paid = max((opens[end] if opens[end] > 0 else spy[end]) - strike, 0)
        growth = (spy[start] * adjusted[end] / adjusted[start] - paid) / (spy[start] - premium)
        months.append((start, end, growth, bxmd[end] / bxmd[start]))

    first, last = months[0][0], months[-1][1]
    years = (market.days[last] - market.days[first]).days / 365.25
    mine = np.prod([growth for *_, growth, _ in months]) ** (1 / years) - 1
    index = (bxmd[last] / bxmd[first]) ** (1 / years) - 1
    match = np.corrcoef([m[2] for m in months], [m[3] for m in months])[0, 1]
    check(
        "Engine: SPY 0.30 delta calls land within 2 points a year of BXMD",
        abs(mine - index) <= 0.02,
        f"engine {mine:.1%}, BXMD {index:.1%}, {len(months)} months, monthly correlation {match:.2f}",
    )


def trading_rules(market, holdings):
    """Rules that must hold in every trade, on five versions that use every exit."""
    earlier = Market.load(market.days[int(len(market.days) * 0.75)])
    earlier_holdings = assigned_holdings(earlier)
    versions = [
        Rules(0.10, True, False),
        Rules(0.15, False, False),
        Rules(0.15, True, True),
        Rules(0.15, True, False, exit="buy back"),
        Rules(0.15, True, False, exit="roll"),
    ]
    for rules in versions:
        trades = run_rules(market, holdings, rules).trades
        called = trades[trades.outcome == "called at or above cost"]
        check(
            f"{rules.name}: no call below cost is ever assigned",
            (called.last_strike >= called.cost - 0.01).all(),
            f"{len(called)} assigned out of {len(trades):,} trades",
        )
        if rules.at_or_above_cost:
            above = (trades.strike >= trades.cost - 0.01).all()
            check(f"{rules.name}: every strike is at or above cost", above, f"{len(trades):,} trades")
        in_order = trades.sort_values(["stock", "opened"])
        previous_close = in_order.groupby("stock").closed.shift()
        overlapping = (in_order.opened < previous_close).sum()
        check(f"{rules.name}: one call per stock at a time", overlapping == 0, f"{overlapping} overlaps")

        # A run that stops earlier must give the same trades, or the code is looking ahead.
        finished = trades[trades.closed < earlier.end - pd.Timedelta(days=100)]
        again = run_rules(earlier, earlier_holdings, rules).trades
        both = finished.merge(again, on=["stock", "opened"], how="left", suffixes=("", "_again"))
        same = len(both) > 0 and np.allclose(both.profit, both.profit_again)
        check(f"{rules.name}: cutting off later dates changes nothing", same, f"{len(both):,} trades")


def main():
    market = Market.load()
    holdings = assigned_holdings(market)
    prices = dolthub_prices()
    print(f"{len(market.quote_days)} quote days, {len(holdings)} holdings below cost")
    closing_prices(market, prices)
    quote_days_and_estimates(market)
    engine_against_bxmd(market, prices)
    trading_rules(market, holdings)
    print(f"\n{sum(results)} of {len(results)} checks passed")
    raise SystemExit(0 if all(results) else 1)


if __name__ == "__main__":
    main()
