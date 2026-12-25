"""Is the free data any good? Compare it with a paid vendor's free sample. Takes about a minute.

The sample has every TSLA and KO option quote from July to December 2022. It is a 239 MB download from
HistoricalData.net (https://historicaldata.net), whose licence allows publishing results but not the data.
"""
import csv
import io
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from covered_calls.config import RAW
from download_quotes import query

SAMPLE_URL = "https://historicaldata.net/file/options_sample_2022H2.zip"
SAMPLE = RAW / "options_sample_2022H2.zip"
FREE = RAW / "free_TSLA_KO_2022H2.csv"
CONTRACT = ["date", "symbol", "expiry", "strike", "type"]


def paid_quotes():
    if not SAMPLE.exists():
        request = urllib.request.Request(SAMPLE_URL, headers={"User-Agent": "Mozilla/5.0"})
        SAMPLE.write_bytes(urllib.request.urlopen(request, timeout=600).read())
    rows = []
    with zipfile.ZipFile(SAMPLE) as archive:
        for name in archive.namelist():
            if not name.endswith("_options.csv"):
                continue
            with archive.open(name) as file:
                for row in csv.DictReader(io.TextIOWrapper(file, "utf-8")):
                    if row["underlying"] in ("TSLA", "KO") and row["bid"] and row["ask"]:
                        contract = [row["quote_date"], row["underlying"], row["expiration"]]
                        contract += [float(row["strike"]), row["type"][0].upper()]
                        rows.append(contract + [float(row["bid"]), float(row["ask"])])
    return pd.DataFrame(rows, columns=CONTRACT + ["paid_bid", "paid_ask"])


def free_quotes(days):
    if not FREE.exists():
        rows = []
        for day in days:
            for symbol in ("TSLA", "KO"):
                rows += query(
                    "SELECT date,act_symbol,expiration,strike,call_put,bid,ask,vol,delta FROM option_chain "
                    f"WHERE date='{day}' AND act_symbol='{symbol}'"
                )
                time.sleep(0.2)
        table = pd.DataFrame(rows)
        table.columns = CONTRACT + ["bid", "ask", "iv", "delta"]
        table["type"] = table.type.str[0]
        table.to_csv(FREE, index=False)
    return pd.read_csv(FREE)


def main():
    paid = paid_quotes()
    both = free_quotes(sorted(paid.date.unique())).merge(paid, on=CONTRACT)
    calls = both[(both.type == "C") & both.delta.between(0.07, 0.24) & (both.bid >= 0.05)]
    days_left = (pd.to_datetime(calls.expiry) - pd.to_datetime(calls.date)).dt.days
    calls = calls[days_left.between(10, 45)]
    middle = ((calls.bid + calls.ask) / (calls.paid_bid + calls.paid_ask) - 1).abs()
    bid = (calls.bid - calls.paid_bid).abs()
    print(f"{len(calls):,} low-delta calls on {calls.date.nunique()} days are in both sources")
    print(f"middle price: median gap {middle.median():.1%}, 9 in 10 within {middle.quantile(0.9):.1%}")
    print(f"bid: the same to the cent on {(bid < 0.005).mean():.0%}")


if __name__ == "__main__":
    main()
