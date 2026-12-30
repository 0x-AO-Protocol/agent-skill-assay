# Research record of `log_trend_v1`

This is the published record of how the risk model `log_trend_v1` and the two plans of `finance/risk_band_dca_planner` were tested on past BTC prices. It includes the setting that ended below plain dollar-cost averaging (DCA).

- **It is not a forecast and not advice.** Every result is a hypothetical historical test or simulation on one price path. Past cycles are few, and the next one can differ.
- **Anyone can reproduce the simulations.** The price file is in this bundle, and the bundle's own `backtest` gives the results of every setting (see "Reproduce it").
- **The record belongs to the model.** It is frozen with `log_trend_v1`; `describe_model` returns this file's path and SHA-256. A new model comes with a new record.

## The prices

| Item | Value |
| :-- | :-- |
| File | `fixtures/price_facts.csv` |
| Content | 852 closes in USD, 2010-07-18 to 2026-11-03: weekly, plus the close of the calibration date 2026-11-03 |
| Source | mempool.space, `GET /api/v1/historical-price?currency=USD`, read on 2026-12-25 |
| Date rule | the close of a date is the source's price at 00:00 UTC of the next day; Sundays to 2013-09-29, Wednesdays from 2013-10-02 to 2026-10-28, and Tuesday 2026-11-03, the calibration date |
| SHA-256 | `320215265a541c459701d421945e90fc7aea533c62287c8b75af7acda8b52466` |

The source's terms give no guarantee that its prices are accurate, and this skill gives none either. Its early prices come from single exchanges.

## How the model was tested

**The model.** A long-term trend of the logarithm of the price over the days since 2009-01-03, an upper bound through the first and last counted cycle tops, and a lower bound fitted to the counted bottoms. All three are measured in the logarithm of the price. The risk value is the place of a close's distance from the trend between the two bounds, clipped to 0 and 1. `describe_model` gives the formulas and the constants; the catalog page describes the model in words.

**The rules of the test:**
1. A **top** is the highest close within 730 days from a halving, for the halvings from 2012 on.
2. A top **counts** once a later close has fallen to half of it or lower. Before the date of that close no model may use it.
3. A **bottom** is the lowest close between two counted tops.
4. **Walk-forward:** a model is fitted only on data up to a cutoff date, then scored only on what came later: at every counted top and bottom after the cutoff. A top passes with a risk value of 0.85 or more, a bottom with 0.15 or less. A fit on the same data it is scored on never counts as evidence.

| Fitted on data to | Scored on | Close (USD) | Before clipping | Risk value | Needed | Passed |
| :-- | :-- | --: | --: | --: | :-- | :-- |
| 2018-06-30 | bottom, 2019-02-06 | 3,367 | 0.1248 | 0.1248 | at most 0.15 | yes |
| 2018-06-30 | top, 2021-10-20 | 66,036 | 1.0924 | 1.0000 | at least 0.85 | yes |
| 2018-06-30 | bottom, 2022-11-09 | 15,879 | 0.1919 | 0.1919 | at most 0.15 | **no** |
| 2018-06-30 | top, 2025-08-13 | 123,354 | 1.0891 | 1.0000 | at least 0.85 | yes |
| 2020-12-31 | top, 2021-10-20 | 66,036 | 1.0940 | 1.0000 | at least 0.85 | yes |
| 2020-12-31 | bottom, 2022-11-09 | 15,879 | 0.1318 | 0.1318 | at most 0.15 | yes |
| 2020-12-31 | top, 2025-08-13 | 123,354 | 1.0927 | 1.0000 | at least 0.85 | yes |
| 2024-12-31 | top, 2025-08-13 | 123,354 | 0.8721 | 0.8721 | at least 0.85 | yes |

*Hypothetical historical test on one price path. Eight cutoff and date pairs cover two tops and two bottoms. Model selection used the five scores described below. Three scores were added afterwards. These observations overlap and give no forecast. Prices come from mempool.space, whose terms give no guarantee of accuracy.*

- **7 of 8 points passed.** The model fitted on data to 2018-06-30 gave the bottom of 2022-11-09 a risk value of 0.1919, above the limit of 0.15.
- When the form of the model was chosen, only the first two points after each cutoff were scored. Those five passed. The three later ones (the 2022 bottom and the 2025 top for the first cutoff, the 2025 top for the second) were added to this record afterwards.
- With the latest cutoff, the 2025 top passed by a small margin.
- The schedule entry fitted through 2022-05-11 was in force at the 2022-11-09 bottom and the 2025-08-13 top. Scored separately on those closes, it gives 0.0000 and 0.8339 respectively, the latter below 0.85. Those months' simulated decisions used the closes of 2022-11-30 and 2025-08-27.
- The four rows of the cutoff 2018-06-30 can be checked with this bundle, because the first entry of the walk-forward schedule is that model. Such a check needs the closes of `fixtures/price_facts.csv`; the table shows them rounded to whole dollars. The other rows need a fit at their own cutoff, which the bundle does not do.

## The two plans against plain DCA

**The setup, the same for every setting:**
- 100 USD on the last weekly close of each month, from July 2018 to October 2026: 100 deposits, 10,000 USD. Value at the end: BTC held at the close of 2026-10-28, plus cash.
- Plain DCA buys 100 USD on the same 100 dates.
- Worst drawdown: the largest fall of the value (BTC held × close, plus cash) below its earlier peak, over the 100 dates. The deposits are part of the value.
- **The models of the simulation.** The simulation uses `log_trend_v1_walk_forward`. Each decision uses the latest cutoff on or before its date. Each entry uses prices through its own cutoff from the series retrieved on 2026-12-25. After the first entry, each new one starts when another top counts or the preceding entry expires. The rule design used earlier results over this period. The simulation does not reconstruct the data releases available to a trader at the time.

How an entry is fitted: the trend is a least-squares fit of the logarithm of the price on 1, ln t and (ln t)², where t is the number of days since 2009-01-03. It uses the first close of the price file and then the last close of every calendar month, joined by straight lines in the logarithm of the price, one value per day. The last month is the last one that is complete at the cutoff. Later closes, up to the cutoff, serve only to find and to count the tops and bottoms. The trends of the four entries therefore end with the closes of 2018-06-27, 2022-04-27, 2026-03-25 and 2026-05-27. The models of the first table are fitted in the same way; the trend of the shipped model ends with the close of its calibration date.

| Fitted on data to, and used from | End of validity |
| :-- | :-- |
| 2018-06-30 | 2031-02-17 |
| 2022-05-11 | 2026-04-10 |
| 2026-04-10 | 2028-10-13 |
| 2026-06-10 | 2027-10-30 |

**Results.** These are the three monthly plan settings documented for this price file. Earlier experiments over this period informed the design and are outside this table. The percentage comparison uses end value relative to plain DCA on the same dates.

"Sell at" and "buy back at" name simulated risk thresholds. A sale requires a score at or above the first threshold and the round's other conditions. A buy-back by signal requires a score at or below the second. The deadline rule takes precedence at any score. These are example settings chosen for the historical comparison.

| Setting | Value at the end (USD) | Against plain DCA | BTC at the end | Cash at the end (USD) | Worst drawdown |
| :-- | --: | --: | --: | --: | --: |
| Band table (the example table below) | 42,472 | −8.5% | 0.20435948 | 25,861 | 26.6% |
| Cycle take-profit, sell at 0.85, buy back at 0.15 | 71,105 | +53.2% | 0.87473827 | 0 | 47.4% |
| Cycle take-profit, sell at 0.70, buy back at 0.30 | 77,788 | +67.6% | 0.78829106 | 13,710 | 43.4% |
| Plain DCA | 46,400 | — | 0.57081844 | 0 | 68.2% |

*Hypothetical historical simulation on one price path; one full round at 0.85 / 0.15, one full and one unfinished round at 0.70 / 0.30; before tax, fees and slippage; the rules were designed after seeing earlier results on the same period; not a forecast; the results depend on the user's own parameters. Prices: mempool.space, whose terms give no guarantee of their accuracy.*

**The band table ended below plain DCA.** The example table sells in every period with a high risk value, so it held fewer BTC and more cash at the end, with a smaller drawdown on the way.

### The example band table

| Band of the risk value | Side | Size |
| :-- | :-- | :-- |
| 0.00 to 0.30 | buy | 2.0 × the base amount |
| 0.30 to 0.50 | buy | 1.0 × the base amount |
| 0.50 to 0.70 | hold | — |
| 0.70 to 0.85 | sell | 5% of the holdings |
| 0.85 to 1.00 | sell | 10% of the holdings |

No caps and no sell rules were set. The table is an example for this simulation. The skill has no table of its own: the user sets one.

### The conditions of the cycle take-profit plan

| Condition | In this simulation |
| :-- | :-- |
| Sell threshold and buy threshold | two settings: 0.85 and 0.15; 0.70 and 0.30. A sale needs a risk value at or above the first, a buy-back by signal one at or below the second |
| Size of the take-profit | 50% of the holding at the first sale of the round, in up to 10 sales: each is one tenth of it, rounded down to 8 decimals, and never more than the BTC still held |
| Days between sales | at least 28 |
| Rounds | one per halving epoch at most; while buy-back money waits, no new round starts |
| The sell phase starts | in an idle round outside the deadline window, at or above the sell threshold, when the holding and the first rounded sale are positive |
| The sell phase ends | after 10 sales, or in the first period at or below the buy threshold, at the end of the epoch, or when the deadline window opens |
| Buy-back | proceeds and paused base amounts fund buy-backs. In the buying-back phase, when the deadline rule does not apply and the score is at or below the buy threshold, spend one tenth of the total rounded down to the cent, capped at the amount waiting. If the next buy-back is number ten overall, use the entire balance instead |
| Deadline | in the buying-back phase inside the 26 weeks before the halving that ends the round's epoch, divide the waiting balance by the monthly periods left including the current one, round down to the cent and spend that amount regardless of the score. With one period left or on or after that halving, spend the balance |
| Base buy in a sale period | not made; its amount is added to the buy-back money |
| Period, cadence, deposit | July 2018 to October 2026, monthly, 100 USD |
| Prices | `fixtures/price_facts.csv` (mempool.space) |
| Model | the walk-forward schedule above: renewed on each newly counted top and on expiry |
| Not included | tax, fees, slippage, interest on cash |

"Sell at" and "buy back at" name simulated risk thresholds. A sale requires a score at or above the first threshold and the round's other conditions. A buy-back by signal requires a score at or below the second. The deadline rule takes precedence at any score. These are example settings chosen for the historical comparison.

| Setting | Halving epoch | Sold (BTC) | Proceeds (USD) | Bought back (BTC) | Still waiting on 2026-10-28 (USD) |
| :-- | :-- | :-- | --: | :-- | --: |
| sell at 0.85, buy back at 0.15 | 2020-05-11 to 2024-04-19 | 0.20630800 in 10 sales | 10,220 | 0.53086569 in 10 buy-backs | 0 |
| sell at 0.70, buy back at 0.30 | 2020-05-11 to 2024-04-19 | 0.20293320 in 10 sales | 8,677 | 0.46598380 in 10 buy-backs | 0 |
| sell at 0.70, buy back at 0.30 | from 2024-04-20 | 0.31265536 in 8 sales | 33,475 | 0.29920782 in 6 buy-backs | 13,710 |

*Hypothetical historical simulation on one price path; one full round at 0.85 / 0.15, one full and one unfinished round at 0.70 / 0.30; before tax, fees and slippage; the rules were designed after seeing earlier results on the same period; not a forecast; the results depend on the user's own parameters. Prices: mempool.space, whose terms give no guarantee of their accuracy.*

At 0.85 / 0.15 the epoch from 2024-04-20 had no sale: the risk value was below 0.85 on every monthly date.

## Limits

- One price path, and one or two rounds per cycle setting: far too few to separate a good rule from chance.
- The form of the model, the plans and their parameters were designed with knowledge of this period.
- A result with other dates, amounts, cadences or parameters can be very different, and worse than plain DCA.
- The model has an end of validity, and each newly counted top asks for a new model.

## Reproduce it

The block below holds, for every setting, the request (without its prices and its `model_schedule`, which the code adds) and the full result. The bundle's tests run each request again on `fixtures/price_facts.csv` and compare the whole result.

```python
import csv, json, re
from skills.finance.risk_band_dca_planner.skill import RiskBandDcaPlannerSkill

folder = "skills/finance/risk_band_dca_planner/"
with open(folder + "fixtures/price_facts.csv", encoding="utf-8") as f:
    prices = [{"date": r["date"], "close": r["close_usd"]} for r in csv.DictReader(f)]
with open(folder + "docs/RESEARCH.md", encoding="utf-8") as f:
    record = json.loads(re.search(r"`{3}json\n(.*?)\n`{3}", f.read(), re.S).group(1))
for setting in record["settings"]:
    request = dict(setting["request"], prices=prices, model_schedule="log_trend_v1_walk_forward")
    assert RiskBandDcaPlannerSkill().execute(request) == setting["result"]
```

```json
{
 "settings": [
  {
   "name": "band_table_example",
   "request": {
    "action": "backtest",
    "asset": "BTC",
    "plan": {
     "type": "band_table",
     "quote_currency": "USD",
     "base_amount": "100",
     "cadence": "monthly",
     "band_actions": [
      {
       "from": "0.00",
       "to": "0.30",
       "side": "buy",
       "multiplier": "2.0"
      },
      {
       "from": "0.30",
       "to": "0.50",
       "side": "buy",
       "multiplier": "1.0"
      },
      {
       "from": "0.50",
       "to": "0.70",
       "side": "hold"
      },
      {
       "from": "0.70",
       "to": "0.85",
       "side": "sell",
       "fraction": "0.05"
      },
      {
       "from": "0.85",
       "to": "1.00",
       "side": "sell",
       "fraction": "0.10"
      }
     ]
    },
    "start": "2018-07-01",
    "end": "2026-10-28"
   },
   "result": {
    "status": "completed",
    "asset": "BTC",
    "model_id": "log_trend_v1",
    "model_schedule": "log_trend_v1_walk_forward",
    "start": "2018-07-01",
    "end": "2026-10-28",
    "plan_type": "band_table",
    "periods": 100,
    "plan": {
     "deposited": "10000.00",
     "spent": "9200.00",
     "units_bought": "0.63040899",
     "units_sold": "0.42604951",
     "units_end": "0.20435948",
     "proceeds": "25060.66",
     "value_end": "42472.43",
     "average_cost": "14593.70",
     "average_sale_price": "58821.00",
     "cash_idle": "25860.66",
     "worst_drawdown": "0.2661",
     "side_counts": {
      "buy": 62,
      "hold": 13,
      "sell": 25
     },
     "cash_limited": 4,
     "band_counts": [
      {
       "band": "0.00-0.30",
       "count": 34
      },
      {
       "band": "0.30-0.50",
       "count": 28
      },
      {
       "band": "0.50-0.70",
       "count": 13
      },
      {
       "band": "0.70-0.85",
       "count": 14
      },
      {
       "band": "0.85-1.00",
       "count": 11
      }
     ]
    },
    "plain_dca": {
     "deposited": "10000.00",
     "spent": "10000.00",
     "units_bought": "0.57081844",
     "units_sold": "0.00000000",
     "units_end": "0.57081844",
     "proceeds": "0.00",
     "value_end": "46400.12",
     "average_cost": "17518.71",
     "average_sale_price": null,
     "cash_idle": "0.00",
     "worst_drawdown": "0.6822",
     "side_counts": {
      "buy": 100,
      "hold": 0,
      "sell": 0
     }
    },
    "labels": [
     "HISTORICAL_SIMULATION",
     "ONE_PRICE_PATH",
     "BEFORE_TAX_FEES_SLIPPAGE",
     "NOT_A_FORECAST",
     "DEPENDS_ON_USER_PARAMETERS"
    ]
   }
  },
  {
   "name": "cycle_sell_0.85_buy_0.15",
   "request": {
    "action": "backtest",
    "asset": "BTC",
    "plan": {
     "type": "cycle_take_profit",
     "quote_currency": "USD",
     "base_amount": "100",
     "cadence": "monthly",
     "take_profit": {
      "sell_threshold": "0.85",
      "buy_threshold": "0.15",
      "fraction": "0.50",
      "parts": 10,
      "min_days_between_sales": 28,
      "deadline_weeks_before_halving": 26
     }
    },
    "start": "2018-07-01",
    "end": "2026-10-28"
   },
   "result": {
    "status": "completed",
    "asset": "BTC",
    "model_id": "log_trend_v1",
    "model_schedule": "log_trend_v1_walk_forward",
    "start": "2018-07-01",
    "end": "2026-10-28",
    "plan_type": "cycle_take_profit",
    "periods": 100,
    "plan": {
     "deposited": "10000.00",
     "spent": "20219.59",
     "units_bought": "1.08104627",
     "units_sold": "0.20630800",
     "units_end": "0.87473827",
     "proceeds": "10219.59",
     "value_end": "71104.85",
     "average_cost": "18703.72",
     "average_sale_price": "49535.60",
     "cash_idle": "0.00",
     "worst_drawdown": "0.4744",
     "side_counts": {
      "buy": 90,
      "hold": 0,
      "sell": 10
     },
     "cash_limited": 0,
     "rounds": [
      {
       "epoch": 3,
       "sales": 10,
       "units_sold": "0.20630800",
       "proceeds": "10219.59",
       "buybacks": 10,
       "units_bought_back": "0.53086569",
       "waiting_at_end": "0.00"
      }
     ]
    },
    "plain_dca": {
     "deposited": "10000.00",
     "spent": "10000.00",
     "units_bought": "0.57081844",
     "units_sold": "0.00000000",
     "units_end": "0.57081844",
     "proceeds": "0.00",
     "value_end": "46400.12",
     "average_cost": "17518.71",
     "average_sale_price": null,
     "cash_idle": "0.00",
     "worst_drawdown": "0.6822",
     "side_counts": {
      "buy": 100,
      "hold": 0,
      "sell": 0
     }
    },
    "labels": [
     "HISTORICAL_SIMULATION",
     "ONE_PRICE_PATH",
     "BEFORE_TAX_FEES_SLIPPAGE",
     "NOT_A_FORECAST",
     "DEPENDS_ON_USER_PARAMETERS"
    ]
   }
  },
  {
   "name": "cycle_sell_0.70_buy_0.30",
   "request": {
    "action": "backtest",
    "asset": "BTC",
    "plan": {
     "type": "cycle_take_profit",
     "quote_currency": "USD",
     "base_amount": "100",
     "cadence": "monthly",
     "take_profit": {
      "sell_threshold": "0.70",
      "buy_threshold": "0.30",
      "fraction": "0.50",
      "parts": 10,
      "min_days_between_sales": 28,
      "deadline_weeks_before_halving": 26
     }
    },
    "start": "2018-07-01",
    "end": "2026-10-28"
   },
   "result": {
    "status": "completed",
    "asset": "BTC",
    "model_id": "log_trend_v1",
    "model_schedule": "log_trend_v1_walk_forward",
    "start": "2018-07-01",
    "end": "2026-10-28",
    "plan_type": "cycle_take_profit",
    "periods": 100,
    "plan": {
     "deposited": "10000.00",
     "spent": "38442.47",
     "units_bought": "1.30387962",
     "units_sold": "0.51558856",
     "units_end": "0.78829106",
     "proceeds": "42152.67",
     "value_end": "77788.02",
     "average_cost": "29483.14",
     "average_sale_price": "81756.41",
     "cash_idle": "13710.20",
     "worst_drawdown": "0.4338",
     "side_counts": {
      "buy": 82,
      "hold": 0,
      "sell": 18
     },
     "cash_limited": 0,
     "rounds": [
      {
       "epoch": 3,
       "sales": 10,
       "units_sold": "0.20293320",
       "proceeds": "8677.29",
       "buybacks": 10,
       "units_bought_back": "0.46598380",
       "waiting_at_end": "0.00"
      },
      {
       "epoch": 4,
       "sales": 8,
       "units_sold": "0.31265536",
       "proceeds": "33475.38",
       "buybacks": 6,
       "units_bought_back": "0.29920782",
       "waiting_at_end": "13710.20"
      }
     ]
    },
    "plain_dca": {
     "deposited": "10000.00",
     "spent": "10000.00",
     "units_bought": "0.57081844",
     "units_sold": "0.00000000",
     "units_end": "0.57081844",
     "proceeds": "0.00",
     "value_end": "46400.12",
     "average_cost": "17518.71",
     "average_sale_price": null,
     "cash_idle": "0.00",
     "worst_drawdown": "0.6822",
     "side_counts": {
      "buy": 100,
      "hold": 0,
      "sell": 0
     }
    },
    "labels": [
     "HISTORICAL_SIMULATION",
     "ONE_PRICE_PATH",
     "BEFORE_TAX_FEES_SLIPPAGE",
     "NOT_A_FORECAST",
     "DEPENDS_ON_USER_PARAMETERS"
    ]
   }
  }
 ]
}
```
