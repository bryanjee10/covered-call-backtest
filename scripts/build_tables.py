"""Cut the downloads down to the three small tables the backtest reads. Takes about 5 minutes.

    universe.csv  the 60 index members with the biggest price swings, chosen on each year's first quote day
    calls.pkl     call quotes on those stocks, and on SPY for the engine check
    puts.pkl      put quotes on each month's first quote day, which create the holdings
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from covered_calls.config import RAW, STOCKS_PER_YEAR, TABLES
from covered_calls.pricing import normal_cdf

QUOTE = ["day", "stock", "expiry", "dte", "strike", "bid", "ask", "iv", "delta"]


def read_quotes(file):
    numbers = {name: "float32" for name in ("strike", "bid", "ask", "iv", "delta")}
    labels = {name: "category" for name in ("date", "symbol", "expiry", "type")}
    return pd.read_csv(file, dtype={**numbers, **labels}).dropna(subset=["delta"])


def on_trading_days(quotes, trading_days):
    """Add the trading day each quote belongs to.

    A Saturday or holiday stamp holds the last trading day's closing quotes. If a trading day has more
    than one stamp, the first is kept.
    """
    stamps = pd.Series(quotes.date.cat.remove_unused_categories().cat.categories).sort_values()
    day = trading_days[trading_days.searchsorted(pd.DatetimeIndex(stamps), side="right") - 1]
    first = pd.DataFrame({"stamp": stamps.to_numpy(), "day": day}).drop_duplicates("day")
    quotes = quotes[quotes.date.isin(first.stamp)].copy()
    quotes["day"] = pd.to_datetime(quotes.date.astype(str).map(dict(zip(first.stamp, first.day))))
    return quotes.drop_duplicates(["day", "symbol", "expiry", "strike", "type"])


def biggest_movers(year, quotes, members, swings):
    """The year's stocks, picked with what was known on its first quote day."""
    day = quotes.day.min()
    quoted = set(quotes.symbol[quotes.day == day])
    in_index = members[(members.start <= day) & (members.end >= day) & members.ticker.isin(quoted)]
    ranked = swings.loc[day, in_index.stock.unique()].dropna().sort_values(ascending=False)
    top = ranked.head(STOCKS_PER_YEAR)
    yearly = (top.to_numpy() * 252**0.5).round(3)
    return pd.DataFrame({"year": year, "day": day, "stock": top.index, "swing": yearly})


def drop_contradictions(quotes, close, is_put):
    """Drop quotes whose delta is more than 0.10 away from what the share price implies.

    This catches garbled days, and tickers that used to belong to another company. Quotes with no
    volatility can't be checked and are kept.
    """
    spot = close.stack().rename("spot")
    spot.index.names = ["day", "stock"]
    quotes = quotes.join(spot, on=["day", "stock"])
    rate = quotes.day.map(close["^IRX"].ffill().fillna(0) / 100)
    years = quotes.dte / 365
    with np.errstate(divide="ignore", invalid="ignore"):
        deviation = quotes.iv * np.sqrt(years)
        d1 = (np.log(quotes.spot / quotes.strike) + rate * years) / deviation + deviation / 2
    expected = np.array([normal_cdf(x) if np.isfinite(x) else np.nan for x in d1]) - is_put
    wrong = quotes.spot.isna() | ((quotes.iv > 0.01) & ((quotes.delta - expected).abs() > 0.10))
    kind = "put" if is_put else "call"
    print(f"dropped {wrong.sum():,} of {len(quotes):,} {kind} quotes that contradict the share price")
    return quotes.loc[~wrong, QUOTE].reset_index(drop=True)


def main():
    close = pd.read_csv(RAW / "close.csv.gz", index_col="date", parse_dates=True)
    adjusted = pd.read_csv(RAW / "adjusted.csv.gz", index_col="date", parse_dates=True)
    members = pd.read_csv(RAW / "members.csv", parse_dates=["start", "end"])
    members = members[members.status.str.startswith("ok")]
    adjusted = adjusted.drop(columns="^IRX")  # an interest rate, not a stock
    swings = np.log(adjusted / adjusted.shift(1)).rolling(252, min_periods=100).std()

    # First pass: pick each year's stocks. 2022 has two files, -bulk up to April and then -daily.
    universe, by_file = {}, []
    for file in sorted((RAW / "quotes").glob("*.csv.gz")):
        year = int(file.name[:4])
        quotes = on_trading_days(read_quotes(file), close.index)
        if year not in universe:
            universe[year] = biggest_movers(year, quotes, members, swings)
        by_file.append(quotes)
        print(f"{file.name}: {len(quotes):,} quotes", flush=True)
    universe = pd.concat(universe.values())

    # Second pass: keep those stocks in every year. A company that changed ticker keeps one name.
    chosen = members[members.stock.isin(universe.stock)].drop_duplicates("ticker")
    name_of = {**dict(zip(chosen.ticker, chosen.stock)), "SPY": "SPY"}
    calls, puts = [], []
    for quotes in by_file:
        quotes = quotes[quotes.symbol.isin(name_of)].copy()
        quotes["stock"] = quotes.symbol.astype(str).map(name_of)
        quotes["expiry"] = pd.to_datetime(quotes.expiry.astype(str))
        quotes["dte"] = (quotes.expiry - quotes.day).dt.days.astype("int16")
        is_call = quotes.type == "C"
        calls.append(quotes.loc[is_call & (quotes.delta <= 0.75) & (quotes.dte > 0), QUOTE])
        puts.append(quotes.loc[~is_call, QUOTE])
    calls, puts = pd.concat(calls, ignore_index=True), pd.concat(puts, ignore_index=True)

    first_days = calls.day.groupby(calls.day.dt.to_period("M")).min()
    puts = puts[puts.day.isin(first_days) & puts.dte.between(28, 49) & puts.delta.between(-0.45, -0.10)]
    calls = drop_contradictions(calls, close, is_put=False)
    puts = drop_contradictions(puts, close, is_put=True)

    TABLES.mkdir(parents=True, exist_ok=True)
    universe.to_csv(TABLES / "universe.csv", index=False)
    calls.to_pickle(TABLES / "calls.pkl")
    puts.to_pickle(TABLES / "puts.pkl")
    print(f"{universe.stock.nunique()} stocks, {len(calls):,} call quotes, {len(puts):,} put quotes")


if __name__ == "__main__":
    main()
