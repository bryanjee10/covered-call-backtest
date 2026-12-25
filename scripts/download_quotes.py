"""Download option quotes from DoltHub into data/raw/quotes/. Run scripts/download.py first.

    python scripts/download_quotes.py --bulk     the bulk export, read as it streams in
    python scripts/download_quotes.py --daily    later days, in small requests. Safe to stop and restart

The site cuts the bulk export off after about 15 minutes without an error. In December 2026 that was around
April 2022, and `--daily` carries on from there. The site is slow, so it asks only for what the test reads:

    1. puts on each month's first quote day, which create the holdings
    2. calls on each stock while it is held below cost
    3. one near-the-money reading a week for the year before that, for the volatility filter

Allow several hours. Source: dolthub.com/repositories/post-no-preference/options, CC BY-SA 4.0.
"""
import argparse
import csv
import datetime as dt
import gzip
import http.client
import io
import json
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import build_tables
from covered_calls.config import DATA_END, RAW, STOCKS_PER_YEAR
from covered_calls.market import Market
from covered_calls.strategy import HIGHEST_PRICE_TO_COST, assigned_holdings

BULK_URL = "https://www.dolthub.com/csv/post-no-preference/options/master/option_chain"
QUERY_URL = "https://www.dolthub.com/api/v1alpha1/post-no-preference/options/master?q="
QUOTES, REPLIES = RAW / "quotes", RAW / "replies"
HEADER = ["date", "symbol", "expiry", "strike", "type", "bid", "ask", "iv", "delta"]
MONDAY, WEDNESDAY, FRIDAY = 0, 2, 4  # the days the database kept up to 2024, used throughout

# What to ask for, how many days to expiry at most, and how many stocks fit in one request.
REQUESTS = {
    "puts": ("call_put='Put' AND delta<-0.12 AND delta>-0.43", 65, 45),
    "calls": ("call_put='Call' AND delta>0.004 AND delta<0.72", 65, 32),
    "volatility": ("call_put='Call' AND delta>0.36 AND delta<0.64", 50, 80),
}


# ---------------------------------------------------------------- the bulk export


def bulk(lines, wanted):
    """Keep quotes up to 70 days out on the stocks we want, one file a year.

    A day is saved only when the next one starts, so the day the export was cut off in is left out.
    """
    QUOTES.mkdir(parents=True, exist_ok=True)
    year, out, day, rows, days_out = None, None, None, [], {}
    for line in lines:
        date, symbol, expiry, strike, kind, bid, ask, volatility, delta = line[:9]
        if date != day:
            if rows:
                if day[:4] != year:
                    if out:
                        out.close()
                    year = day[:4]
                    out = gzip.open(QUOTES / f"{year}-bulk.csv.gz", "wt", newline="")
                    csv.writer(out, lineterminator="\n").writerow(HEADER)
                csv.writer(out, lineterminator="\n").writerows(rows)
            day, rows, days_out = date, [], {}
        if symbol not in wanted:
            continue
        if expiry not in days_out:
            days_out[expiry] = (dt.date.fromisoformat(expiry) - dt.date.fromisoformat(date)).days
        if 0 <= days_out[expiry] <= 70:
            rows.append([date, symbol, expiry, strike, kind[0], bid, ask, volatility, delta])
    if out:
        out.close()


def bulk_lines():
    request = urllib.request.Request(BULK_URL, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=300) as reply:
        rows = csv.reader(io.TextIOWrapper(reply, "utf-8"))
        next(rows)
        try:
            yield from (row for row in rows if len(row) >= 9)
        except (OSError, http.client.HTTPException) as error:
            print(f"the export stopped: {error}")


# ---------------------------------------------------------------- small requests


def query(sql):
    """Rows, or None if the reply was cut at the site's limit of 1,000."""
    request = urllib.request.Request(
        QUERY_URL + urllib.parse.quote(sql), headers={"User-Agent": "Mozilla/5.0"}
    )
    for attempt in range(6):
        try:
            reply = json.loads(urllib.request.urlopen(request, timeout=60).read())
            if reply["query_execution_status"] == "RowLimit":
                return None
            if reply["query_execution_status"] == "Success":
                return reply["rows"]
        except (OSError, ValueError):
            pass
        time.sleep(3 * (attempt + 1))
    raise OSError(f"no answer after 6 tries: {sql[:90]}")


def ask(day, symbols, kind):
    """Some stocks' quotes on one day. A reply that is too long is asked for again in two halves."""
    if not symbols:
        return []
    condition, longest, _ = REQUESTS[kind]
    last_expiry = dt.date.fromisoformat(day) + dt.timedelta(longest)
    names = ",".join(f"'{symbol}'" for symbol in symbols)
    rows = query(
        "SELECT date,act_symbol,expiration,strike,call_put,bid,ask,vol,delta FROM option_chain "
        f"WHERE date='{day}' AND act_symbol IN ({names}) AND expiration<='{last_expiry}' AND {condition}"
    )
    if rows is not None:
        return rows
    if len(symbols) == 1:
        raise OSError(f"{symbols[0]} has over 1,000 rows on {day}")
    half = len(symbols) // 2
    return ask(day, symbols[:half], kind) + ask(day, symbols[half:], kind)


def ask_once(day, symbols, kind):
    """The same, but every reply is kept, so a restart doesn't ask for it again."""
    day = f"{day:%Y-%m-%d}"
    file = REPLIES / f"{day}-{kind}.json"
    saved = json.loads(file.read_text()) if file.exists() else {"symbols": [], "rows": []}
    new = sorted(set(symbols) - set(saved["symbols"]))
    size = REQUESTS[kind][2]
    for k in range(0, len(new), size):
        saved["rows"] += ask(day, new[k : k + size], kind)
    if new:
        saved["symbols"] += new
        file.write_text(json.dumps(saved))
    return saved["rows"]


def in_parallel(work, jobs, what):
    with ThreadPoolExecutor(3) as pool:
        for done, _ in enumerate(pool.map(work, jobs), 1):
            if done % 25 == 0 or done == len(jobs):
                print(f"  {what}: {done} of {len(jobs)}", flush=True)


def write_replies():
    """All replies so far, in the same shape as the bulk files."""
    files = sorted(REPLIES.glob("*.json"))
    for year in sorted({file.name[:4] for file in files}):
        with gzip.open(QUOTES / f"{year}-daily.csv.gz", "wt", newline="") as out:
            writer = csv.writer(out, lineterminator="\n")
            writer.writerow(HEADER)
            for file in files:
                if file.name[:4] != year:
                    continue
                for row in json.loads(file.read_text())["rows"]:
                    row = {name: value or "" for name, value in row.items()}
                    writer.writerow(
                        [row["date"], row["act_symbol"], row["expiration"], row["strike"], row["call_put"][0]]
                        + [row["bid"] or "0", row["ask"] or "0", row["vol"], row["delta"]]
                    )


# ---------------------------------------------------------------- deciding what to ask for


class Planner:
    """Works out the smallest set of quotes the backtest needs after the bulk export ends."""

    def __init__(self, after):
        members = pd.read_csv(RAW / "members.csv", parse_dates=["start", "end"])
        self.members = members[members.status.str.startswith("ok")]
        self.tickers = self.members.groupby("stock").ticker.unique().to_dict()
        adjusted = pd.read_csv(RAW / "adjusted.csv.gz", index_col="date", parse_dates=True)
        adjusted = adjusted.drop(columns="^IRX")
        self.swings = np.log(adjusted / adjusted.shift(1)).rolling(252, min_periods=100).std()
        self.days = [
            day
            for day in adjusted.index
            if after < day <= DATA_END and day.weekday() in (MONDAY, WEDNESDAY, FRIDAY)
        ]

    def put_symbols(self, month):
        """The year's biggest movers, with 15 spares in case some have no quotes."""
        first = self.swings.index[self.swings.index >= f"{month.year}-01-01"][0]
        members = self.members[(self.members.start <= first) & (self.members.end >= first)]
        ranked = self.swings.loc[first, members.stock.unique()].dropna().sort_values(ascending=False)
        top = ranked.head(STOCKS_PER_YEAR + 15).index
        return [ticker for stock in top for ticker in self.tickers[stock]]

    def ask_for_puts(self, month):
        for day in self.days:
            if day.to_period("M") == month and ask_once(day, self.put_symbols(month), "puts"):
                return  # the month's first day with quotes

    def months(self):
        """The month the bulk export stopped in already has its puts."""
        return list(pd.period_range(self.days[0], DATA_END, freq="M")[1:])

    def calls_and_volatility(self, market, holdings):
        """{day: symbols} for calls, and {day: symbols} for the weekly volatility readings."""
        calls = {day: set() for day in self.days}
        volatility = {day: set() for day in self.days}
        for day in self.days:  # SPY around each third Friday, for the engine check
            if 15 <= day.day <= 21 and day.weekday() != MONDAY:
                calls[day].add("SPY")

        by_week = pd.Series(self.days, index=[f"{day:%G-%V}" for day in self.days]).groupby(level=0)
        weekly = set(by_week.agg(lambda days: days.iloc[len(days) // 2]))

        for holding in holdings:
            price = pd.Series(market.close[holding.stock] / market.split[holding.stock], index=market.days)
            price = price.iloc[holding.start : holding.end + 1]
            below = price.index[price <= HIGHEST_PRICE_TO_COST * holding.cost]
            if not len(below):
                continue
            symbols = set(self.tickers.get(holding.stock, [holding.stock]))
            for day in self.days:
                latest = below.searchsorted(day, side="right") - 1
                if latest >= 0 and (day - below[latest]).days <= 120:  # a call may still be open
                    calls[day] |= symbols
                elif day in weekly and 0 <= (below[0] - day).days <= 370:
                    volatility[day] |= symbols
        return calls, {day: volatility[day] for day in sorted(weekly)}


def daily():
    last_bulk_file = sorted(QUOTES.glob("*-bulk.csv.gz"))[-1]
    dates = pd.read_csv(last_bulk_file, usecols=["date"]).date
    planner = Planner(after=pd.Timestamp(dates.max()))
    REPLIES.mkdir(parents=True, exist_ok=True)

    in_parallel(planner.ask_for_puts, planner.months(), "monthly puts")
    write_replies()
    build_tables.main()  # the holdings can be worked out once the puts are known

    market = Market.load(DATA_END)
    calls, volatility = planner.calls_and_volatility(market, assigned_holdings(market))
    in_parallel(lambda day: ask_once(day, calls[day], "calls"), list(calls), "calls")
    in_parallel(lambda day: ask_once(day, volatility[day], "volatility"), list(volatility), "volatility")
    write_replies()
    print("Finished. Next: python scripts/build_tables.py")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    step = parser.add_mutually_exclusive_group(required=True)
    step.add_argument("--bulk", action="store_true")
    step.add_argument("--daily", action="store_true")
    if parser.parse_args().bulk:
        members = pd.read_csv(RAW / "members.csv")
        bulk(bulk_lines(), set(members.ticker) | {"SPY"})
    else:
        daily()
