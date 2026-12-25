"""Run the 20 versions on the build dates and save their scores to results/. Takes about a minute.

The order was fixed before any result: 12 basic versions, then two exits on the best version of each kind,
then four entry filters on the best version so far.
"""
import json
import sys
from dataclasses import asdict, replace
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from covered_calls.config import RESULTS
from covered_calls.market import Market
from covered_calls.scoring import by_distance_below_cost, score, shares_without_calls
from covered_calls.strategy import Rules, assigned_holdings, run_rules

DELTAS = (0.10, 0.15, 0.20)
SHOWN = ["trades", "win_rate", "premium", "profit", "low", "high", "lost_over_10_premiums", "passes"]


def run_rounds(market, holdings):
    """Return ({rules: trades}, one row of scores per version, the two finalists)."""
    trades, scores = {}, {}

    def test(rules, round_number):
        run = run_rules(market, holdings, rules)
        trades[rules] = run.trades
        scores[rules] = {"round": round_number, "version": rules.name, **score(*run)}
        print(f"  {len(scores):>2}. {rules.name}", flush=True)

    def best(versions):
        """The highest low end of the 95% range of profit per 30 days held."""
        return max(versions, key=lambda rules: scores[rules].get("low_30_days", -np.inf))

    def best_of_kind(at_or_above_cost):
        return best([rules for rules in scores if rules.at_or_above_cost == at_or_above_cost])

    for at_or_above_cost in (True, False):
        for one_month in (True, False):
            for delta in DELTAS:
                test(Rules(delta, one_month, at_or_above_cost), 1)

    for rules in (best_of_kind(True), best_of_kind(False)):
        test(replace(rules, exit="buy back"), 2)
        test(replace(rules, exit="roll"), 2)

    best_so_far = best(scores)
    for entry_filter in ("earnings", "volatility", "trend", "premium"):
        test(replace(best_so_far, entry_filter=entry_filter), 3)

    finalists = {"at or above cost": best_of_kind(True), "any strike": best_of_kind(False)}
    return trades, pd.DataFrame(scores.values()), finalists


def save_log(file, trades):
    """Every trade, with the version it belongs to first."""
    logs = [log.assign(version=rules.name) for rules, log in trades.items()]
    log = pd.concat(logs).set_index("version").reset_index()
    log.to_csv(file, index=False, float_format="%.6g")


def save_shares_without_calls(period, comparison):
    file = RESULTS / "shares_without_calls.json"
    saved = json.loads(file.read_text()) if file.exists() else {}
    saved[period] = {name: round(value, 2) for name, value in comparison.items()}
    file.write_text(json.dumps(saved, indent=1) + "\n")


def main():
    RESULTS.mkdir(exist_ok=True)
    market = Market.load()
    holdings = assigned_holdings(market)
    stocks = {holding.stock for holding in holdings}
    print(f"Build dates to {market.end.date()}: {len(holdings)} holdings on {len(stocks)} stocks")
    trades, table, finalists = run_rounds(market, holdings)

    table.to_csv(RESULTS / "versions.csv", index=False, float_format="%.4f")
    save_log(RESULTS / "trades.csv.gz", trades)
    by_distance = [
        {"version": rules.name, "group": group, **score(rows)}
        for rules, log in trades.items()
        for group, rows in by_distance_below_cost(log).items()
    ]
    pd.DataFrame(by_distance).to_csv(RESULTS / "by_distance.csv", index=False, float_format="%.4f")
    chosen = {kind: asdict(rules) for kind, rules in finalists.items()}
    (RESULTS / "finalists.json").write_text(json.dumps(chosen, indent=1) + "\n")
    save_shares_without_calls("build dates", shares_without_calls(market, holdings))

    print(table.set_index("version")[SHOWN].to_string(float_format="%.2f"))
    print("finalists:", ", ".join(rules.name for rules in finalists.values()))


if __name__ == "__main__":
    main()
