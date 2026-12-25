"""Scores a set of trades against the pass marks, which were fixed before any result existed.

Every amount is a percentage of the share price on the day the call was sold.
"""
import numpy as np
import pandas as pd


def month_ranges(trades, draws=5000, seed=7):
    """95% range of the average profit per trade, and per 30 days held.

    Whole calendar months are drawn again at random. Trades opened in the same month rise and fall
    together, so treating them as independent would make the result look surer than it is.
    """
    months = trades.groupby(trades.opened.dt.to_period("M"))
    profit = months.profit.sum().to_numpy()
    count = months.size().to_numpy()
    days = months.days_held.sum().to_numpy()

    n = len(profit)
    times_drawn = np.random.default_rng(seed).multinomial(n, np.full(n, 1 / n), draws)
    per_trade = (times_drawn @ profit) / (times_drawn @ count)
    per_30_days = (times_drawn @ profit) / (times_drawn @ days) * 30
    return np.quantile(per_trade, [0.025, 0.975]), np.quantile(per_30_days, [0.025, 0.975])


def longest_losing_run(trades):
    longest = current = 0
    for profit in trades.profit.to_numpy()[np.argsort(trades.closed.to_numpy(), kind="stable")]:
        current = current + 1 if profit <= 0 else 0
        longest = max(longest, current)
    return longest


def longest_dry_spell(monthly_profit):
    """Most months in a row that the running total stayed below its earlier peak."""
    total = monthly_profit.cumsum()
    below_peak = (total < total.cummax() - 1e-9).astype(int)
    return int(below_peak.groupby((below_peak == 0).cumsum()).sum().max())


def score(trades, eligible_days=0, days_without_call=0):
    """Everything the README reports for one group of trades, and whether it passes."""
    if len(trades) < 20:
        return {"trades": len(trades)}
    profit, premium = trades.profit, trades.premium
    lost = profit <= 0
    (low, high), (low_30, high_30) = month_ranges(trades)

    all_months = pd.period_range(trades.opened.min(), trades.closed.max(), freq="M")
    monthly = profit.groupby(trades.closed.dt.to_period("M")).sum().reindex(all_months, fill_value=0.0)
    premium_a_month = premium.sum() / len(all_months)
    worst_3_months = monthly.rolling(3).sum().min()
    worst_5_percent = profit.nsmallest(max(int(round(len(trades) * 0.05)), 1))
    called = trades.outcome == "called at or above cost"

    result = {
        "trades": len(trades),
        "stocks": trades.stock.nunique(),
        "win_rate": (~lost).mean() * 100,
        "premium": premium.mean(),
        "profit": profit.mean(),
        "low": low,
        "high": high,
        "profit_30_days": profit.sum() / trades.days_held.sum() * 30,
        "low_30_days": low_30,
        "high_30_days": high_30,
        "premium_kept": profit.sum() / premium.sum() * 100,
        "average_win": profit[~lost].mean(),
        "average_loss": profit[lost].mean() if lost.any() else 0.0,
        "worst_loss": profit.min(),
        "worst_loss_in_premiums": -profit.min() / premium.mean(),
        "lost_over_10_premiums": (profit < -10 * premium.mean()).mean() * 100,
        "worst_5_percent_vs_premium": max(-worst_5_percent.sum(), 0) / premium.sum() * 100,
        "worst_3_months_in_premium_months": max(-worst_3_months, 0) / premium_a_month,
        "longest_losing_run": longest_losing_run(trades),
        "months_below_peak": longest_dry_spell(monthly),
        "most_cash_needed": trades.cash_needed.max(),
        "sold_below_cost": int((called & (trades.last_strike < trades.cost - 0.01)).sum()),
        "estimated_exits": trades.estimated_exit.mean() * 100,
        "days_without_call": days_without_call / eligible_days * 100 if eligible_days else np.nan,
    }
    # Mark 1 is the engine check in scripts/check_data.py. Mark 6 is the held-back run.
    result["mark_2"] = result["profit"] > 0 and result["low"] > 0
    result["mark_3"] = (
        result["lost_over_10_premiums"] < 1 and result["worst_5_percent_vs_premium"] < 50
    )
    result["mark_4"] = result["sold_below_cost"] == 0
    result["mark_5"] = result["worst_3_months_in_premium_months"] <= 12
    result["passes"] = all(result[f"mark_{number}"] for number in (2, 3, 4, 5))
    return result


def by_distance_below_cost(trades):
    deep = trades.below_cost >= 25
    return {"10-25% below cost": trades[~deep], "over 25% below cost": trades[deep]}


def shares_without_calls(market, holdings, since=None):
    """What the same shares, and SPY, did over the same dates with no calls sold."""
    rows = []
    spy = market.close["SPY"]
    for holding in holdings:
        price = market.close[holding.stock] / market.split[holding.stock]
        start = holding.start if since is None else max(holding.start, market.days.searchsorted(since))
        still_trading = holding.end < len(price) and not np.isnan(price[holding.end])
        end = holding.end if still_trading else holding.end - 1
        if end > start and np.isfinite(price[start]):
            rows.append(
                {
                    "shares": 100 * (price[end] / price[start] - 1),
                    "spy": 100 * (spy[end] / spy[start] - 1),
                    "back_at_cost": 100 * (price[end] >= holding.cost),
                    "months": (end - start) / 21,
                }
            )
    rows = pd.DataFrame(rows)
    return {
        "holdings": len(rows),
        "shares": float(rows.shares.mean()),
        "spy": float(rows.spy.mean()),
        "back_at_cost": float(rows.back_at_cost.mean()),
        "median_months": float(rows.months.median()),
    }
