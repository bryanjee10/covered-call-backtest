"""Download share prices, index members, earnings dates and Cboe's BXMD index into data/raw/.

Share prices come from Yahoo. Companies that were bought, renamed or went bust are often missing there, so
theirs come from DoltHub's daily price file instead. Leaving them out would flatter the results.

    close.csv.gz      the price people actually paid that day (stock splits undone)
    split.csv.gz      how many of today's shares one share from that day has become
    adjusted.csv.gz   price adjusted for splits and dividends, used only to measure price swings
    members.csv       when each stock was in the S&P 500, and its column in the price tables

Takes about 20 minutes. Option quotes come next: scripts/download_quotes.py.
"""
import csv
import gzip
import io
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from covered_calls.config import QUOTES_START, RAW

START, END = pd.Timestamp("2015-01-01"), pd.Timestamp("2026-12-14")  # fixed, so reruns match
MEMBERS_SINCE = pd.Timestamp("2016-01-01")
SWINGS_START = pd.Timestamp("2018-09-10")  # about 5 months of prices before the first quotes
GRACE = pd.Timedelta(days=15)

MEMBERS_URL = "https://raw.githubusercontent.com/fja05680/sp500/master/sp500_ticker_start_end.csv"
YAHOO_URL = (
    "https://query1.finance.yahoo.com/v8/finance/chart/{}"
    "?period1={}&period2={}&interval=1d&events=div%7Csplit"
)
DOLTHUB_URL = "https://www.dolthub.com/csv/post-no-preference/{}/master/{}"
BXMD_URL = "https://cdn.cboe.com/api/global/us_indices/daily_prices/BXMD_History.csv"

# Same company, new ticker. The index list uses the old one and Yahoo files everything under the new one.
RENAMED = {
    "ABC": "COR", "ADS": "BFH", "ANTM": "ELV", "ARNC": "HWM", "BBT": "TFC", "BHGE": "BKR", "BK": "BNY",
    "BLL": "BALL", "CBS": "PSKY", "CDAY": "DAY", "COG": "CTRA", "CTL": "LUMN", "DISCA": "WBD", "FB": "META",
    "FBHS": "FBIN", "FI": "FISV", "FLT": "CPAY", "GPS": "GAP", "HCP": "DOC", "HFC": "DINO", "HRS": "LHX",
    "JEC": "J", "KORS": "CPRI", "LB": "BBWI", "MMC": "MRSH", "MYL": "VTRS", "NLOK": "GEN", "PARA": "PSKY",
    "PEAK": "DOC", "PKI": "RVTY", "PX": "LIN", "RE": "EG", "SATS": "ECHO", "SYMC": "GEN", "TMK": "GL",
    "UTX": "RTX", "VIAC": "PSKY", "WLTW": "WTW", "WYND": "TNL",
}  # fmt: skip
# Tickers that belonged to another company before this day.
NEW_OWNER = {"IR": pd.Timestamp("2020-03-02"), "CTRA": pd.Timestamp("2021-10-04")}
# A split missing from DoltHub's list: ticker, first day after it, new shares, old shares.
MISSING_SPLITS = [("TECH", "2022-11-30", 4.0, 1.0)]


def fetch(url, tries=5):
    """The reply as bytes, or None if the page doesn't exist."""
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    for attempt in range(tries):
        try:
            return urllib.request.urlopen(request, timeout=60).read()
        except urllib.error.HTTPError as error:
            if error.code == 404:
                return None
            problem = error
        except (urllib.error.URLError, TimeoutError) as error:
            problem = error
        time.sleep(5 * (attempt + 1))
    raise problem


def index_members():
    """Everyone who has been in the S&P 500 since 2016, including the ones that have left."""
    table = pd.read_csv(io.BytesIO(fetch(MEMBERS_URL)), parse_dates=["start_date", "end_date"])
    table = table.rename(columns={"start_date": "start", "end_date": "end"})
    table["end"] = table.end.fillna(END).clip(upper=END)
    table["stock"] = [RENAMED.get(t, t).replace(".", "-") for t in table.ticker]
    return table.loc[table.end >= MEMBERS_SINCE, ["ticker", "stock", "start", "end"]].reset_index(drop=True)


# ---------------------------------------------------------------- Yahoo


def yahoo_history(symbol):
    """Daily close, split factor and adjusted price, or None if Yahoo no longer has the ticker."""
    first = int(START.timestamp())
    last = int((END + pd.Timedelta(days=1)).timestamp())
    reply = fetch(YAHOO_URL.format(urllib.parse.quote(symbol), first, last))
    result = reply and (json.loads(reply)["chart"]["result"] or [None])[0]
    if not result or "timestamp" not in result:
        return None

    def to_day(seconds):
        return pd.to_datetime(seconds, unit="s").normalize()

    history = pd.DataFrame(
        {
            "close": result["indicators"]["quote"][0]["close"],
            "adjusted": result["indicators"]["adjclose"][0]["adjclose"],
        },
        index=to_day(result["timestamp"]),
    )
    history = history[~history.index.duplicated(keep="last")].dropna()
    # Yahoo rewrites old prices as if every later split had already happened. Undo that.
    history["split"] = 1.0
    for split in result.get("events", {}).get("splits", {}).values():
        before = history.index < to_day(split["date"])
        history.loc[before, "split"] *= split["numerator"] / split["denominator"]
    history["close"] *= history["split"]
    return history


def coverage(member, history):
    """'ok' only if the prices span the stock's whole time in the index. This also catches reused tickers."""
    if history is None or history.empty:
        return "no prices"
    if history.index[0] > max(member.start, START) + GRACE:
        return "prices start too late"
    if history.index[-1] < member.end - GRACE:
        return "prices stop too early"
    return "ok"


# ---------------------------------------------------------------- DoltHub


def save_dolthub(database, table, wanted, file, since=None):
    """Read a whole DoltHub table line by line and keep the rows for the stocks we want."""
    url = DOLTHUB_URL.format(database, table)
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    opener = gzip.open if file.suffix == ".gz" else open
    with urllib.request.urlopen(request, timeout=300) as reply, opener(file, "wt", newline="") as out:
        rows = csv.reader(io.TextIOWrapper(reply, "utf-8"))
        header = next(rows)
        ticker = header.index("act_symbol")
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(header)
        for row in rows:
            if row[ticker] in wanted and (since is None or row[0] >= since):
                writer.writerow(row)
    print(f"saved {file.name}", flush=True)


def events_during(events, ticker, close):
    """One stock's splits or dividends inside the dates its prices cover."""
    during = (events.ex_date > close.index[0]) & (events.ex_date <= close.index[-1])
    return events[during & (events.act_symbol == ticker)]


def fill_from_dolthub(members, history):
    """Add the stocks Yahoo can't cover, each under its own name, such as SIVB~2023.

    Only days inside the stock's time in the index are used, so a reused ticker can't leak in.
    """
    prices = pd.read_csv(
        RAW / "dolt_prices.csv.gz", usecols=["date", "act_symbol", "close"], parse_dates=["date"]
    )
    missing = members.ticker[members.status != "ok"]
    prices = prices[prices.act_symbol.isin(missing)]
    prices = {
        ticker: rows.set_index("date").close.sort_index() for ticker, rows in prices.groupby("act_symbol")
    }
    splits = pd.read_csv(RAW / "dolt_splits.csv", parse_dates=["ex_date"])
    splits = splits[(splits.to_factor > 0) & (splits.for_factor > 0)]
    added = pd.DataFrame(MISSING_SPLITS, columns=["act_symbol", "ex_date", "to_factor", "for_factor"])
    splits = pd.concat([splits, added.astype({"ex_date": splits.ex_date.dtype})])
    dividends = pd.read_csv(RAW / "dolt_dividends.csv", parse_dates=["ex_date"])
    trading_days = history["SPY"].index

    for i, member in members[(members.status != "ok") & (members.end >= QUOTES_START)].iterrows():
        close = prices.get(member.ticker)
        if close is None:
            continue
        owner_since = NEW_OWNER.get(member.ticker, START)
        start = max(member.start, owner_since)
        close = close[(close.index <= member.end) & (close.index >= owner_since)]
        if close.empty:
            continue
        needed = trading_days[
            (trading_days >= max(start, SWINGS_START))
            & (trading_days <= min(member.end - GRACE, close.index[-1]))
        ]
        if not len(needed):
            continue
        close = close[close.index >= needed[0] - pd.Timedelta(days=400)]
        gaps = (~needed.isin(close.index)).sum()
        if close.index[0] > needed[0] + GRACE or close.index[-1] < member.end - GRACE or gaps > 5:
            continue

        table = pd.DataFrame({"close": close, "split": 1.0})
        for split in events_during(splits, member.ticker, close).itertuples():
            table.loc[table.index < split.ex_date, "split"] *= split.to_factor / split.for_factor
        table["adjusted"] = table.close / table.split
        for dividend in events_during(dividends, member.ticker, close).itertuples():
            price_before = close[close.index < dividend.ex_date].iloc[-1]
            if dividend.amount < price_before:
                before = table.index < dividend.ex_date
                table.loc[before, "adjusted"] *= 1 - dividend.amount / price_before
        name = f"{member.ticker}~{member.end.year}"
        history[name] = table
        members.loc[i, ["stock", "status", "start"]] = [name, "ok, from DoltHub", start]


def main():
    RAW.mkdir(parents=True, exist_ok=True)
    (RAW / "bxmd.csv").write_bytes(fetch(BXMD_URL))
    members = index_members()

    history = {}
    for symbol in sorted(set(members.stock)) + ["SPY", "^IRX"]:  # ^IRX is the 3-month Treasury bill rate
        history[symbol] = yahoo_history(symbol)
        time.sleep(0.25)
    members["status"] = [coverage(member, history[member.stock]) for member in members.itertuples()]

    wanted = set(members.ticker) | set(members.stock) | {"SPY"}
    save_dolthub("stocks", "split", wanted, RAW / "dolt_splits.csv")
    save_dolthub("stocks", "dividend", wanted, RAW / "dolt_dividends.csv")
    save_dolthub("earnings", "earnings_calendar", wanted, RAW / "earnings.csv")
    save_dolthub("stocks", "ohlcv", wanted, RAW / "dolt_prices.csv.gz", since=f"{START:%Y-%m-%d}")
    fill_from_dolthub(members, history)
    members.to_csv(RAW / "members.csv", index=False)

    usable = sorted(set(members.stock[members.status.str.startswith("ok")])) + ["SPY", "^IRX"]
    for column in ("close", "split", "adjusted"):
        table = pd.DataFrame({stock: history[stock][column] for stock in usable}).sort_index()
        table = table[table["SPY"].notna()]  # US trading days only
        table.round(6).to_csv(RAW / f"{column}.csv.gz", index_label="date")
    print(members.status.value_counts().to_string())


if __name__ == "__main__":
    main()
