"""Recompute 20 trades from the raw files with none of the engine's code. Takes about 2 minutes.

Opening bids, buybacks and rolls come straight from the raw quote files. Share prices come from DoltHub's
price file, not the Yahoo prices the engine used. Trades that needed an estimated price, or had a stock split
in the middle, are left out so that each one stays simple enough to follow on paper.
"""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from covered_calls.config import RAW, RESULTS

FEE = 0.0125
DAY = pd.Timedelta(days=1)


def pick_trades():
    """Winners, losers, assignments, rolls, early buybacks, and six from the held-back dates."""
    dates = ["opened", "closed"]
    build = pd.read_csv(RESULTS / "trades.csv.gz", parse_dates=dates)
    held_back = pd.read_csv(RESULTS / "held_back_trades.csv.gz", parse_dates=dates)
    split = pd.read_csv(RAW / "split.csv.gz", index_col="date", parse_dates=True)

    def simple(trades):
        trades = trades[~trades.estimated_exit & (trades.opened.dt.day_of_week < 5)]
        same = [split.loc[t.opened, t.stock] == split.loc[t.closed, t.stock] for t in trades.itertuples()]
        return trades[same]

    build, held_back = simple(build), simple(held_back)
    early = build.outcome.isin(["bought back at 3x", "no credit roll, bought back"])
    picks = [
        build[build.profit > 0].sample(6, random_state=3),
        build[build.outcome == "bought back at expiry"].sample(3, random_state=3),
        build[build.outcome == "called at or above cost"].sample(2, random_state=3),
        build[build.rolls > 0].sample(2, random_state=3),
        build[early].sample(2, random_state=3),
        held_back.nsmallest(1, "profit"),
        held_back[held_back.profit < 0].sample(2, random_state=5),
        held_back[held_back.profit > 0].sample(2, random_state=5),
    ]
    return pd.concat(picks, ignore_index=True)


def ticker_on(members, stock, date):
    """The ticker the company used that day. Quotes and prices are filed under it."""
    so_far = members[(members.stock == stock) & (members.start <= date)]
    return so_far.sort_values("start").ticker.iloc[-1]


def raw_calls(symbols, years):
    """Every call quote on these tickers, exactly as downloaded."""
    parts = []
    for file in sorted((RAW / "quotes").glob("*.csv.gz")):
        if int(file.name[:4]) in years:
            for chunk in pd.read_csv(file, chunksize=1_000_000):
                parts.append(chunk[chunk.symbol.isin(symbols) & (chunk.type == "C")])
    calls = pd.concat(parts).drop_duplicates(["date", "symbol", "expiry", "strike"])
    return calls.assign(date=pd.to_datetime(calls.date), expiry=pd.to_datetime(calls.expiry))


def recompute(trade, calls, closes):
    """Cash made on one share, with a note for each step."""
    fits = (calls.strike.round(2) == round(trade.strike, 2)) & calls.date.between(
        trade.opened, trade.opened + 3 * DAY
    )
    sold = calls[fits & ((calls.expiry - trade.opened).dt.days == trade.days_to_expiry)]
    sold = sold.sort_values("date").iloc[0]
    cash, strike, expiry = sold.bid - FEE, sold.strike, sold.expiry
    notes = [f"sold the {strike:g} call at {sold.bid:.2f}"]

    watched = "buy back" in trade.version or "roll" in trade.version
    for date, quotes in calls[calls.date > sold.date].groupby("date") if watched else ():
        if date >= expiry:
            break
        mine = quotes[(quotes.expiry == expiry) & (quotes.strike.round(2) == round(strike, 2))]
        if mine.empty:
            continue
        mine = mine.iloc[0]
        if "buy back" in trade.version and mine.ask >= 3 * sold.bid:
            notes.append(f"bought back at {mine.ask:.2f} on {date:%d %b %Y}")
            return cash - mine.ask - FEE, notes
        if "roll" in trade.version and mine.delta >= 0.40:
            cash -= mine.ask + FEE
            later = quotes[
                (quotes.expiry > expiry)
                & (quotes.expiry <= expiry + 28 * DAY)
                & (quotes.expiry <= date + 60 * DAY)
                & (quotes.strike > strike)
                & (quotes.bid - mine.ask >= 0.0999)
            ]
            if later.empty:
                notes.append(f"no credit roll, bought back at {mine.ask:.2f} on {date:%d %b %Y}")
                return cash, notes
            new = later.sort_values(["strike", "expiry"], ascending=[False, True]).iloc[0]
            cash += new.bid - FEE
            strike, expiry = new.strike, new.expiry
            notes.append(f"rolled to {strike:g} on {date:%d %b %Y}: paid {mine.ask:.2f}, got {new.bid:.2f}")

    last_close = closes[closes.index <= expiry].iloc[-1]
    notes.append(f"shares closed at {last_close:.2f} at expiry")
    in_the_money = max(last_close - strike, 0)
    if in_the_money > 0:
        cash -= in_the_money + FEE
        if strike < trade.cost - 0.01:  # never sold below cost, so the call is bought back
            cash -= max(0.02 * in_the_money, 0.05)
    return cash, notes


def main():
    trades = pick_trades()
    members = pd.read_csv(RAW / "members.csv", parse_dates=["start", "end"])
    trades["ticker"] = [ticker_on(members, t.stock, t.opened) for t in trades.itertuples()]
    symbols = set(trades.ticker)
    years = set(trades.opened.dt.year) | set(trades.closed.dt.year)
    calls = raw_calls(symbols, years)
    prices = pd.read_csv(
        RAW / "dolt_prices.csv.gz", usecols=["date", "act_symbol", "close"], parse_dates=["date"]
    )
    prices = prices[prices.act_symbol.isin(symbols)].drop_duplicates(["date", "act_symbol"])

    matches = 0
    for trade in trades.itertuples():
        closes = prices[prices.act_symbol == trade.ticker].set_index("date").close.sort_index()
        cash, notes = recompute(trade, calls[calls.symbol == trade.ticker], closes)
        by_hand = 100 * cash / closes[trade.opened]
        same = abs(by_hand - trade.profit) < 0.02
        matches += same
        print(f"{'OK  ' if same else 'DIFF'} {trade.ticker} {trade.opened:%d %b %Y}: {'; '.join(notes)}.")
        print(f"     by hand {by_hand:+.2f}%, engine {trade.profit:+.2f}% ({trade.outcome})")
    print(f"\n{matches} of {len(trades)} trades match")
    raise SystemExit(0 if matches == len(trades) else 1)


if __name__ == "__main__":
    main()
