"""Open the held-back dates, July 2024 to December 2026, for the two finalists. Once.

It refuses to run again, because a second look after changing something would no longer be a fair test.
To reproduce the published result, delete results/held_back.csv first.
"""
import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from covered_calls.config import BUILD_END, DATA_END, RESULTS
from covered_calls.market import Market
from covered_calls.scoring import by_distance_below_cost, score, shares_without_calls
from covered_calls.strategy import Rules, assigned_holdings, run_rules
from run_versions import SHOWN, save_log, save_shares_without_calls


def main():
    file = RESULTS / "held_back.csv"
    if file.exists():
        raise SystemExit(f"The held-back dates were already opened. Read {file.name}.")
    market = Market.load(DATA_END)
    holdings = assigned_holdings(market)

    rows, logs = [], {}
    for kind, chosen in json.loads((RESULTS / "finalists.json").read_text()).items():
        rules = Rules(**chosen)
        run = run_rules(market, holdings, rules)
        trades = run.trades[run.trades.closed > BUILD_END]
        logs[rules] = trades
        rows.append({"version": rules.name, "group": "all", **score(trades)})
        for group, part in by_distance_below_cost(trades).items():
            rows.append({"version": rules.name, "group": group, **score(part)})

    table = pd.DataFrame(rows)
    table.to_csv(file, index=False, float_format="%.4f")
    save_log(RESULTS / "held_back_trades.csv.gz", logs)
    still_held = [h for h in holdings if h.end >= market.days.searchsorted(BUILD_END)]
    save_shares_without_calls("held-back dates", shares_without_calls(market, still_held, BUILD_END))
    print(table.set_index(["version", "group"])[SHOWN].to_string(float_format="%.2f"))


if __name__ == "__main__":
    main()
