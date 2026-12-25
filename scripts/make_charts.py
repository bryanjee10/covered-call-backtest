"""Draw the README's two charts from the saved results. Needs no market data."""
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from covered_calls.config import BUILD_END, RESULTS

INK, SOFT, GRID = "#191919", "#666666", "#e6e6e6"
BLUE, ORANGE = "#257de0", "#f47230"
EXAMPLE = "0.10 delta, 2 weeks, any strike"

plt.rcParams.update(
    {
        "font.family": "sans-serif",
        "font.sans-serif": ["Segoe UI", "Helvetica Neue", "Arial", "DejaVu Sans"],
        "font.size": 11,
        "text.color": INK,
        "axes.labelcolor": SOFT,
        "axes.edgecolor": GRID,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.spines.left": False,
        "axes.axisbelow": True,
        "xtick.color": SOFT,
        "ytick.color": SOFT,
        "grid.color": GRID,
        "grid.linewidth": 0.8,
        "figure.dpi": 160,
    }
)


def title(figure, headline, detail):
    """Both lines start at the left edge, a fixed distance from the top."""
    height = figure.get_figheight()
    figure.text(0.02, 1 - 0.12 / height, headline, size=16, weight="bold", va="top")
    figure.text(0.02, 1 - 0.50 / height, detail, color=SOFT, va="top")


def dollars(value, _=None):
    return f"{'-' if value < 0 else ''}${abs(value):,.0f}K" if round(value) else "$0"


def versions():
    """Every version's average result and its 95% range."""
    table = pd.read_csv(RESULTS / "versions.csv")
    at_cost = table.version.str.contains("at or above cost")
    table["label"] = table.version.str.replace(", at or above cost|, any strike", "", regex=True)
    figure, axes = plt.subplots(figsize=(9.6, 8.4))
    ticks, row = {}, 0.0
    for heading, rows in (
        ("Any strike, even below cost", table[~at_cost]),
        ("Only strikes at or above cost", table[at_cost]),
    ):
        beside_axis = axes.get_yaxis_transform()
        axes.text(-0.012, row, heading, transform=beside_axis, ha="right", va="center", weight="bold")
        row += 1
        for version in rows.itertuples():
            axes.plot([version.low, version.high], [row, row], color="#a8cbf3", lw=3, solid_capstyle="round")
            axes.plot(version.profit, row, "o", ms=9, color=BLUE, mec="white", mew=1.5, zorder=5)
            axes.text(0.62, row, f"{version.win_rate:.0f}%", ha="right", va="center", color=SOFT)
            ticks[row] = version.label
            row += 1
        row += 0.6

    axes.axvline(0, color=SOFT, lw=1.5, dashes=(6, 4), zorder=1)
    axes.text(0, -1.0, "Break even", ha="center", va="bottom", color=SOFT)
    axes.text(0.62, -1.0, "Trades won", ha="right", va="bottom", color=SOFT)
    axes.set_yticks(list(ticks), list(ticks.values()), color=INK)
    axes.set_ylim(row - 0.6, -0.9)
    axes.set_xlim(-1.45, 0.64)
    axes.set_xticks([-1.25, -1, -0.75, -0.5, -0.25, 0, 0.25])
    axes.xaxis.set_major_formatter(lambda value, _: f"{value:g}%")
    axes.grid(axis="x")
    axes.tick_params(length=0)
    axes.set_xlabel(
        "Average result per trade, as a percentage of the share price, against just holding the shares"
    )
    title(
        figure,
        "None of the 20 versions reliably beat doing nothing",
        "Dot: average per trade. Bar: 95% range. To pass, the whole bar must sit right of zero. "
        "Real quotes, February 2019 to June 2024.",
    )
    figure.tight_layout(rect=(0, 0, 1, 0.925))
    figure.savefig(RESULTS / "chart_versions.png")
    plt.close(figure)


def premium_against_losses():
    """One version's calls, each on $10,000 of shares, added up by the month they closed."""
    files = ("trades.csv.gz", "held_back_trades.csv.gz")
    trades = pd.concat(pd.read_csv(RESULTS / file, parse_dates=["closed"]) for file in files)
    trades = trades[trades.version == EXAMPLE]
    month = trades.closed.dt.to_period("M")
    monthly = trades.groupby(month)[["premium", "profit"]].sum() * 10_000 / 100 / 1000  # thousands
    every_month = pd.period_range(month.min(), month.max(), freq="M")
    total = monthly.reindex(every_month, fill_value=0).cumsum()
    dates = total.index.to_timestamp(how="end")

    figure, axes = plt.subplots(figsize=(9.6, 5.0))
    axes.axvspan(BUILD_END, dates[-1], color="#f5f5f5", lw=0, zorder=0)
    axes.axhline(0, color=SOFT, lw=1)
    for column, color, name in (
        ("premium", BLUE, "Premium collected"),
        ("profit", ORANGE, "Left after losses"),
    ):
        axes.plot(dates, total[column], color=color, lw=2.2, solid_capstyle="round")
        last = total[column].iloc[-1]
        axes.plot(dates[-1], last, "o", ms=8, color=color, mec="white", mew=1.5, clip_on=False, zorder=5)
        axes.annotate(
            f"{name}\n{dollars(last)}",
            (dates[-1], last),
            xytext=(12, 0),
            textcoords="offset points",
            va="center",
        )
    axes.annotate(
        "Held-back dates",
        (BUILD_END, axes.get_ylim()[1]),
        xytext=(8, -6),
        textcoords="offset points",
        va="top",
        color=SOFT,
    )
    axes.yaxis.set_major_formatter(dollars)
    axes.set_xlim(dates[0], dates[-1])
    axes.grid(axis="y")
    axes.tick_params(length=0)
    title(
        figure,
        "The premium came in steadily. The rebounds took more than all of it",
        f"0.10 delta, about 2 weeks, any strike: {len(trades):,} calls, each on $10,000 of shares, "
        "added up by closing month.",
    )
    figure.tight_layout(rect=(0, 0, 1, 0.875))
    figure.savefig(RESULTS / "chart_premium.png")
    plt.close(figure)


if __name__ == "__main__":
    versions()
    premium_against_losses()
