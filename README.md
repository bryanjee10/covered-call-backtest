# Do low-delta covered calls pay on shares that are below cost?

**Not reliably.** I tested 20 ways of selling them on real option quotes from February 2019 to June 2024, against pass marks written down before any result existed. None passed. On later dates, opened once, both finalists lost money.

Built with Claude Code. [Who did what](#who-did-what) is at the end.

The trap is the win rate. 18 of the 20 versions won more than 80% of their trades, and in 12 of those 18 the few losses still took back more than the wins had earned.

![Average result and 95% range of all 20 versions](results/chart_versions.png)

## The question

Sell a put, the stock falls, and you own shares at a price above the market. A common next step is to sell a call far above today's price, at about 0.10 delta, and collect premium while you wait for the shares to recover. The call is rarely hit. But a stock that has just fallen hard can also jump, and the call gives that jump away.

So every result here is the call's own profit or loss **against holding the same shares and selling nothing**. A jump past the strike counts as a loss, even if the shares are up.

## Results

**February 2019 to June 2024: none of the 20 passed.** The closest was 0.10 delta, 2 weeks, at or above cost, no earnings. Its range starts just below zero, 1.1% of its trades lost over ten premiums, and its worst 5% lost 50.3% of the premium.

<details>
<summary>All 20 versions against the pass marks</summary>

| Version | Trades | Won | Premium | Result per trade | 95% range | Lost over 10 premiums | Worst 5% of trades | Worst 3 months |
|---|---|---|---|---|---|---|---|---|
| 0.10 delta, 1 month, at or above cost | 500 | 94% | 0.34 | -0.20 | -0.51 to +0.05 | 4.4% | 149% | 18 |
| 0.15 delta, 1 month, at or above cost | 521 | 92% | 0.47 | -0.30 | -0.65 to +0.01 | 5.2% | 136% | 13 |
| 0.20 delta, 1 month, at or above cost | 532 | 91% | 0.57 | -0.34 | -0.73 to +0.00 | 5.3% | 126% | 11 |
| 0.10 delta, 2 weeks, at or above cost | 478 | 97% | 0.23 | +0.01 | -0.14 to +0.13 | 2.1% | 92% | 13 |
| 0.15 delta, 2 weeks, at or above cost | 495 | 96% | 0.29 | -0.01 | -0.19 to +0.14 | 2.8% | 98% | 11 |
| 0.20 delta, 2 weeks, at or above cost | 501 | 95% | 0.32 | +0.01 | -0.17 to +0.15 | 2.8% | 91% | 12 |
| 0.10 delta, 1 month, any strike | 1,358 | 90% | 0.44 | -0.39 | -0.73 to -0.09 | 5.7% | 150% | 16 |
| 0.15 delta, 1 month, any strike | 1,451 | 86% | 0.74 | -0.64 | -1.18 to -0.17 | 5.8% | 126% | 18 |
| 0.20 delta, 1 month, any strike | 1,478 | 82% | 1.15 | -0.68 | -1.33 to -0.11 | 4.8% | 88% | 12 |
| 0.10 delta, 2 weeks, any strike | 2,225 | 92% | 0.34 | -0.12 | -0.27 to +0.02 | 4.0% | 115% | 9 |
| 0.15 delta, 2 weeks, any strike | 2,389 | 87% | 0.57 | -0.15 | -0.40 to +0.05 | 4.0% | 86% | 11 |
| 0.20 delta, 2 weeks, any strike | 2,365 | 83% | 0.85 | -0.32 | -0.65 to -0.02 | 3.8% | 77% | 8 |
| 0.10 delta, 2 weeks, at or above cost, buy back at 3x | 597 | 55% | 0.23 | -0.29 | -0.39 to -0.20 | 2.8% | 70% | 25 |
| 0.10 delta, 2 weeks, at or above cost, roll at 0.40 | 477 | 95% | 0.23 | -0.03 | -0.19 to +0.10 | 3.8% | 108% | 14 |
| 0.10 delta, 2 weeks, any strike, buy back at 3x | 2,872 | 56% | 0.33 | -0.54 | -0.70 to -0.39 | 3.9% | 92% | 28 |
| 0.10 delta, 2 weeks, any strike, roll at 0.40 | 2,137 | 88% | 0.34 | -0.36 | -0.58 to -0.15 | 7.8% | 140% | 34 |
| 0.10 delta, 2 weeks, at or above cost, no earnings | 376 | 98% | 0.21 | +0.10 | -0.02 to +0.18 | 1.1% | 50% | 9 |
| 0.10 delta, 2 weeks, at or above cost, high volatility only | 246 | 97% | 0.26 | +0.05 | -0.14 to +0.21 | 1.6% | 75% | 12 |
| 0.10 delta, 2 weeks, at or above cost, above 20-day average | 291 | 98% | 0.25 | +0.05 | -0.13 to +0.20 | 1.7% | 77% | 12 |
| 0.10 delta, 2 weeks, at or above cost, premium 0.5%+ | 101 | 95% | 0.54 | +0.13 | -0.31 to +0.46 | 4.0% | 71% | 13 |
| **To pass** | | | | | **above zero** | **under 1%** | **under 50%** | **12 or less** |

</details>

**Held-back dates, July 2024 to 11 December 2026.** All 20 versions had already failed, so these couldn't rescue any of them. They only show whether recent markets give the same answer.

| Finalist | Trades | Won | Premium | Result per trade | 95% range | Lost over 10 premiums | Worst 5% of trades | Worst 3 months |
|---|---|---|---|---|---|---|---|---|
| 0.10 delta, 2 weeks, at or above cost, no earnings | 230 | 96% | 0.18 | -0.10 | -0.37 to +0.09 | 3.5% | 145% | 21 |
| 0.10 delta, 2 weeks, any strike | 1,206 | 92% | 0.28 | -0.27 | -0.47 to -0.09 | 5.2% | 165% | 10 |

In both tables, amounts are percentages of the share price on the day the call was sold, after costs.

- **Worst 5% of trades:** what they lost together, as a share of all the premium collected.
- **Worst 3 months:** the loss over the worst three months in a row, counted in months of average premium.

**The shares with no calls sold:** the 390 holdings gained 9.9% against 8.6% for SPY on the same dates, on average, and 85% of them got back to cost. On the held-back dates it was 4.6% against 4.9%. The calls gave part of those recoveries away.

![Premium collected against what was left after losses](results/chart_premium.png)

## Pass marks

Written on 15 December 2026, before any result. A version had to meet all of them.

1. **The engine works, or stop.** The same code selling 0.30 delta monthly SPY calls lands within 2 percentage points a year of Cboe's BXMD index, which does the same thing. *(It made 10.6% against 9.6%, over 63 months.)*
2. **Positive.** The average profit per trade after costs is above zero, and so is the low end of its 95% range.
3. **No wipe-outs.** Fewer than 1 trade in 100 loses more than ten average premiums, and the worst 5% of trades together lose less than half of all the premium collected.
4. **No forced sale below cost**, at all. *(All 20 met this one.)*
5. **Rebounds are survivable.** The worst three months in a row cost no more than 12 months of average premium.
6. **It holds up.** Marks 2 to 5 pass again on the held-back dates.

Known at the time: how often quotes exist, and that chip stocks had fallen hard in late 2026. No trade result had been seen.

## How the test works

- **Stocks.** On the first quote day of each year, the 60 S&P 500 members with the biggest price swings over the past year. Companies that later disappeared are included: 57 of the 390 holdings are in stocks Yahoo no longer covers, mostly because the company was bought.
- **Holdings.** On the first quote day of each month, sell a put on each of the 60, about 37 days out at 0.30 delta. If it finishes in the money, the shares are assigned and the strike is their cost. The put's own profit isn't counted.
- **Calls.** One can be sold on any quote day with no call open and the shares at least 10% below cost. A holding ends when the shares close back at cost, after two years, or when the stock stops trading.
- **Versions.** First 12 basic ones: delta 0.10, 0.15 or 0.20, about 2 weeks or 1 month, and a strike at or above cost or any strike. Then two exits on the best of each kind. Then four entry filters on the best so far. How to pick the "best" was fixed beforehand too.
- **Any-strike calls are never assigned.** One that finishes in the money is bought back that day, so shares are never sold below cost.
- **Costs.** Sell at the bid, buy at the ask, and pay $1.25 a contract each way. Buying back on expiry day costs 2% extra, or at least $0.05.
- **95% range.** Whole calendar months are drawn again at random, 5,000 times. Trades opened in the same month rise and fall together, so treating them as independent would make the result look surer than it is.

## What nearly fooled the test

- **Filling in missing prices.** Far-out strikes are often missing from the data. Filling them in with estimates lifted the closest version's whole range above zero. But 72% of those estimates were higher than the real bid on a lower strike, which can't happen, because a call with a lower strike is always worth at least as much. That result was thrown out. `scripts/check_limits.py` shows it.
- **The wrong settlement price.** The first engine check was 2.0 points a year away from BXMD. Cboe's rulebook settles the old call at the opening price, and the check had used the close. That was corrected before the full run. The 2-point mark stayed the same.
- **Quotes filed under the wrong company.** Some tickers used to belong to someone else. Any quote whose delta is more than 0.10 away from what its own volatility and the share price imply is dropped (1.5% of the calls).

## Limits

- It covers large, jumpy US stocks held below cost. It says nothing about calm stocks, index options or shares that are above cost.
- Strikes in the data stop about 30% above the share price. When shares were more than 25% below cost, a strike at cost was missing on over 99% of days. So calls at or above cost are only tested on shares 10-25% below cost.
- No expiry shorter than about 2 weeks is quoted, so true weeklies aren't tested.
- Quotes are weekly in 2019 and mostly three days a week after that.
- An expiry stops being quoted about 10 days before it ends. Results held to expiry are exact, but about 30% of the exits in the two buy-back versions use an estimated price. Those estimates typically miss by 8%.
- The earnings filter uses the dates the calendar shows today, not the ones announced at the time. That should help it a little, and it still didn't pass.
- Trying 20 versions flatters the best one. That is what the held-back dates are for.

## Check it yourself

The trades behind every table are in `results/`, so these need no market data and take seconds:

```
pip install -r requirements.txt
python -m unittest
python scripts/make_charts.py
```

The 43 tests check each rule on a made-up market, and each table above against the trades. The last line draws the charts again.

To rebuild everything from the raw data, run these in order. Allow several hours for the downloads.

| Command | What it does |
|---|---|
| `python scripts/download.py` | Share prices, index members, earnings dates and BXMD |
| `python scripts/download_quotes.py --bulk` | Option quotes up to about April 2022 |
| `python scripts/download_quotes.py --daily` | The rest. Safe to stop and restart |
| `python scripts/build_tables.py` | Cuts the downloads down to three small tables |
| `python scripts/check_data.py` | 20 checks, including pass mark 1 and a test for looking ahead |
| `python scripts/run_versions.py` | The 20 versions |
| `python scripts/run_held_back.py` | The two finalists on the held-back dates. It refuses to run twice, so delete `results/held_back.csv` first |
| `python scripts/check_by_hand.py` | Works out 20 trades again from the raw files, without the engine. All match |
| `python scripts/check_limits.py` | The missing strikes |
| `python scripts/check_second_source.py` | Compares 1,055 calls with a paid vendor. 98% of bids match to the cent |

The rules are in `covered_calls/strategy.py`, and the pass marks are in `covered_calls/scoring.py`.

## Who did what

I set the question, the delta range and the conditions it had to meet, chose free real quotes, and approved the plan. Claude Code turned them into fixed pass marks, wrote the code and ran it.

This is a tidied version of the code first run on 15 December 2026, and it gives the same trades one for one. No second person has reviewed it yet. If you find a mistake, please open an issue.

## Data and licence

- **Option quotes, earnings dates and back-up share prices:** DoltHub, [post-no-preference](https://www.dolthub.com/repositories/post-no-preference/options), [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)
- **Share prices:** Yahoo Finance. **BXMD index:** Cboe. **Index members:** [fja05680/sp500](https://github.com/fja05680/sp500)
- **Second source:** the free sample from [HistoricalData.net](https://historicaldata.net)

The scripts download the raw data, which isn't included here. The code is under the MIT licence. The files in `results/` come from DoltHub's data, so they are shared under CC BY-SA 4.0.

This is research, not investment advice.
