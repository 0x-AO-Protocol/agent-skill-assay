# Risk Band DCA Planner

**Domain:** `finance`
**Skill ID:** `finance/risk_band_dca_planner`
**Issuer:** [@mrmasa88](https://github.com/mrmasa88) ([AO](https://github.com/0x-AO-Protocol)) · **Project contact:** m@orblabs.ch
<!-- skill-doc-meta:begin -->
**Version**: `0.1.0`
<!-- skill-doc-meta:end -->
**Maturity:** Provisional — available for evaluation; interfaces or behavior may change in a compatible or documented breaking release.
**Recommended install:** `pip install "agent-skill-assay[finance_risk_band_dca_planner]"`. See [Install extras](../usage/install_extras.md).

[Skill Library](README.md) · [Testing](../TESTING.md)

Proposes one period's **dollar-cost-averaging** move for BTC, on the way in and on the way out. `propose` computes a **risk value** from a published, versioned model and the host's USD daily closes, then either maps it to a band of the user's own **band table** and sizes a buy, a hold or a sale under the user's caps and rules, or advances the user's **cycle take-profit** round from the state the host passes. It returns the proposal with a risk ladder, a reference value, caveat codes, fixed-template explanation lines and a digest. `confirm` recomputes the proposal and returns an approval or rejection record bound to that digest. `backtest` simulates either plan against plain DCA over past closes. `describe_model` returns the model's published parameters.

**Every proposal waits for the user's approval, and the skill never executes an order.** No output is shaped as an order: a buy is an amount in the quote currency and a sale a quantity of BTC, or `null` when the request gives no holdings. The host shows each proposal to the user and does not act without the user's own action; the user decides and executes, outside the skill.

The skill is deterministic and makes no model call: it reads only the request, uses no network, clock, environment or file access, and computes every amount, quantity, price, ratio and risk value in decimal arithmetic in one private context; dates and counts are whole numbers. The run date is an input.

## When not to use

- Not for placing, scheduling or transmitting an order, and not for fetching prices or holdings.
- Not for tax, fees, slippage or currency conversion: amounts are never converted, and every sale carries the caveat `TAX_NOT_ASSESSED`.
- Not as a forecast and not as a prediction of tops or bottoms. `backtest` is a historical simulation on one price path.

## The request

| Field | `describe_model` | `propose` | `confirm` | `backtest` |
| :-- | :-- | :-- | :-- | :-- |
| `action` | required | required | required | required |
| `model_id` | optional | optional | optional | optional |
| `asset` | — | required | required | required |
| `as_of` | — | required | required | — |
| `prices` | — | required | required | required |
| `plan` | — | required | required | required |
| `holdings` | — | optional for a band table, required for the cycle plan | as `propose` | — |
| `ledger` | — | optional, band table only | as `propose` | — |
| `cycle_state` | — | required, cycle plan only | as `propose` | — |
| `approval` | — | — | required | — |
| `start`, `end` | — | — | — | required |
| `model_schedule` | — | — | — | optional |

- Figures are decimal strings; a JSON number where a decimal string is required is rejected. An integer field is a JSON integer written without a fraction or an exponent; a boolean is never an integer. Unknown keys are rejected at every level.
- `model_id` defaults to `log_trend_v1`, whose asset is `BTC`.
- `prices` holds 1 to 20,000 objects `{"date": "YYYY-MM-DD", "close": "<decimal>"}`, dates strictly increasing, each close above 0. For `propose` and `confirm` the closes are consecutive days, none after `as_of`, the last dated `as_of` or the day before, and at least 1,400 of them; the risk value is computed for the date of the last close (`price_date`). For `backtest` the closes are at most 14 days apart, the first on or before `start` and the last on or after `end`.
- `plan`: `type` (`band_table`, the default, or `cycle_take_profit`), `quote_currency` (one of `AUD`, `CAD`, `CHF`, `CNY`, `EUR`, `GBP`, `HKD`, `JPY`, `KRW`, `NZD`, `SGD`, `USD`; `JPY` and `KRW` amounts have no decimals, the others at most 2), `base_amount` (above 0) and `cadence` (`daily`, `weekly`, `biweekly` or `monthly`). `backtest` requires `USD`.
  - A band table has `band_actions`: 2 to 10 bands `{"from", "to", "side"}` with edges of up to 4 decimals, the first `from` 0, the last `to` 1, each `to` equal to the next `from` and each `from` below its `to`. A `buy` band carries a `multiplier` from 0 to 5, a `sell` band a `fraction` above 0 and at most 0.50, a `hold` band neither. Going up the table, the side never moves back: no `buy` above a `hold` or a `sell`, no `hold` above a `sell`. Optional `buy_caps` (`per_period`, `rolling_30d`, `min_order`, with `min_order` at most each cap) and `sell_rules` (`max_fraction_per_period` above 0 and at most 1, `min_holding`, `min_quantity` above 0).
  - The cycle take-profit plan has `take_profit`: `sell_threshold` and `buy_threshold`, each above 0 and below 1, with the buy threshold below the sell threshold; `fraction` above 0 and at most 1; `parts` from 1 to 52; `min_days_between_sales` from 0 to 365; `deadline_weeks_before_halving` from 0 to 104. `parts` times `base_amount` must stay below 10^15.
- `holdings`: the BTC held, up to 8 decimals. With a band table, a `min_holding` above `holdings` is rejected.
- `ledger` (band table): 0 to 1,000 entries `{"date", "side": "buy", "amount"}` or `{"date", "side": "sell", "quantity"}`, dated on or before `as_of`, as the user executed them. The buys of the 30 days ending on `as_of` count against `rolling_30d`; older entries are checked and then ignored.
- `cycle_state` (cycle plan): `round_epoch`, `phase` (`idle`, `selling`, `buying_back`, `done`), `reference_holding`, `sales_done`, `last_sale_date`, `buyback_total`, `buyback_waiting`, `buybacks_done`, consistent with its phase.
- `approval` (`confirm`): send the same proposal request with `action` set to `confirm` and add `approval`. It requires `decision` (`approve` or `reject`), `approval_ref` and `approved_proposal_digest`. On `approve`, `user_amount` is optional for a buy and `user_quantity` is optional for a sale. A hold or a rejection takes neither figure. Never send a figure for the other side.
- `start` and `end` (`backtest`): `start` on or before `end`.

## The risk value

The model is a long-term trend of the logarithm of the price over the days since 2009-01-03, with an upper bound through the first and last counted cycle tops and a lower bound fitted to the counted bottoms. The risk value is the position of the close's residual between the two bounds, clipped to 0 and 1 and rounded half-even to 4 decimals. The model's constants are frozen in the bundle; `describe_model` returns its method, every constant, the counted tops and bottoms with their confirmation dates, the halving dates and its end of validity (`valid_until`). On and after `valid_until`, `propose`, `confirm` and a `backtest` without a schedule whose `end` reaches it return `MODEL_EXPIRED`; `describe_model` still answers.

- **Band lookup** uses the rounded risk value. A band is `[from, to)`; the last band also holds 1. The band label is `"<from>-<to>"` with the edges as written.
- **The risk ladder** gives, for each internal edge of a band table (or the buy and sell thresholds of the cycle plan), the price at which the risk value on `price_date`, before it is rounded, reaches that edge, rounded up to 0.01. For a `price_date` from March 2014 on, the risk value of that price is the edge itself; before, when prices were low, a cent can raise it above the edge. Bands and thresholds are compared with the rounded risk value, which equals the edge from about 0.00005 below it to 0.00005 above it; so the side can already change at a price slightly beside the ladder's price, at the prices of 2026 a few dollars.
- **The reference value** is a second measure of where the price stands: the logarithm of the last close over the mean of the last 1,400 closes, and its position relative to two published anchors (0 at the lower and 1 at the upper one, not clipped), which is computed from the logarithm before rounding. Both are rounded to 4 decimals (a rounded zero is written without a sign). It carries the label "Reference value. Not used for the risk value or for any buy or sale." and no band, side or amount uses it.

## Plan 1: band table

- **Buy:** `base_amount` × `multiplier`, then cut to `per_period` (`PER_PERIOD_CAP`), then to what `rolling_30d` leaves after the ledger's buys of the 30 days ending on `as_of`, or to 0 when they exceed it (`ROLLING_30D_CAP`), then rounded down to the currency's minor unit; a figure above 0 and below `min_order` becomes 0 (`MIN_ORDER`, caveat `BELOW_MINIMUM_ORDER`). `buy_caps_applied` lists the codes of the cuts that lowered the figure, in that order.
- **Sale:** `holdings` × `fraction`, then cut to `holdings` × `max_fraction_per_period` (`MAX_FRACTION_PER_PERIOD`), then to `holdings` − `min_holding` (`MIN_HOLDING`), then rounded down to 8 decimals; a figure above 0 and below `min_quantity` becomes 0 (`MIN_QUANTITY`, caveat `BELOW_MINIMUM_ORDER`). Without `holdings`, the sale is a signal only: `proposed_sell_quantity` is `null` with the caveat `HOLDINGS_NOT_SUPPLIED`.
- A figure that is already 0 when the minimum cut is reached stays 0 and gets neither the minimum code nor the caveat. A multiplier of 0 proposes 0 with no code.
- **Hold:** no amount, caveat `HOLD_BY_BAND`.

## Plan 2: cycle take-profit

The round runs over the halving epochs: the epoch of a date is the number of past halvings on or before it, and the deadline window of an epoch is the `deadline_weeks_before_halving` weeks before the halving that ends it. The date of a period is `as_of` in a proposal, also when the last close is dated the day before, and the decision date in a `backtest`. Each period runs these steps in order; `round.rules_applied` lists the codes that they append, in step order. A step can append none, one or several.

1. A `done` or `idle` state of an earlier epoch becomes `idle` for the current epoch (no code); a `done` state of the current epoch gives `NO_ROUND_THIS_EPOCH`.
2. A `selling` phase closes into `buying_back` on a buy signal (`SELL_PHASE_CLOSED_BUY_SIGNAL`), at the end of its epoch (`SELL_PHASE_CLOSED_EPOCH_END`) or inside its deadline window (`SELL_PHASE_CLOSED_DEADLINE`), the first that applies.
3. If the phase is `idle`, the risk value is at or above `sell_threshold` and the date is outside the deadline window of the current epoch: when `holdings` is above 0 and the round's first sale, `holdings` × `fraction` / `parts` rounded down to 8 decimals, is above 0, the phase becomes `selling` with `reference_holding` = `holdings` (`SELL_PHASE_STARTED`); when `holdings` is above 0 and that first sale is 0, the phase stays `idle` and nothing starts (`NO_HOLDINGS_TO_SELL`, caveat `BELOW_MINIMUM_ORDER`); when `holdings` is 0, nothing starts (`NO_HOLDINGS_TO_SELL`, without that caveat). In every other case this step appends no code. A sell phase never starts while buy-back money waits, because only `idle` starts one.
4. If the phase is `selling` and the risk value is at or above `sell_threshold`: on the round's first sale (`sales_done` 0) no spacing applies and no spacing code is appended; otherwise at least `min_days_between_sales` days since `last_sale_date` append `MIN_DAYS_BETWEEN_SALES_MET`, and a shorter spacing appends `MIN_DAYS_BETWEEN_SALES_NOT_MET` and gives no sale. When a sale may follow, the sale is `reference_holding` × `fraction` / `parts` rounded down to 8 decimals, then cut to `holdings` (`SALE_LIMITED_BY_HOLDINGS` when it cuts). If the sale is above 0, it is proposed: the base buy is paused (`BASE_BUY_PAUSED`) and `base_amount` is added to `buyback_total` and `buyback_waiting` of the next state; `sales_done` grows by 1 and `last_sale_date` becomes the date; when `sales_done` reaches `parts`, the next phase is `buying_back` (`SELL_PHASE_CLOSED_ALL_SALES`). If the sale is 0, no sale is proposed, with the caveat `BELOW_MINIMUM_ORDER`.
5. Only when no sale was proposed, if the phase is `buying_back`: when the date is inside the deadline window of the round's epoch, or that epoch has ended, the buy-back is the waiting money divided by the number of cadence periods from the date (inclusive) to the halving that ends the round's epoch (exclusive), at least 1, rounded down to the minor unit, or all of the waiting money when that number is 1 (`BUYBACK_DEADLINE`); otherwise, when the risk value is at or below `buy_threshold`, it is `buyback_total` / `parts` rounded down to the minor unit, at most the waiting money, or all of the waiting money for the `parts`-th buy-back (`BUYBACK_BY_SIGNAL`); otherwise it is 0, with no code. `BUYBACK_DEADLINE` or `BUYBACK_BY_SIGNAL` is appended whenever its case applies, a buy-back of 0 included. The next state's `buyback_waiting` is the waiting money less the buy-back, and `buybacks_done` grows by 1 when the buy-back is above 0; when the next state's `buyback_waiting` is 0, its phase is `done` (`ROUND_DONE`).
6. Every period without a sale proposes `base_amount`, plus the buy-back.

`round.progress` describes the period in a fixed text: `sale k of n`, `buy-back k of n`, `buy-back (deadline)`, `no round`, `waiting for sale k of n`, `waiting for buy-back (deadline)`, `waiting for buy-back k of n` or `round done`. In a progress or explanation line that says "k of n", n is the plan's `parts` setting. For a buy-back, k counts positive buy-backs including the current one, or names the next one while waiting. It can exceed n for a supplied state. The text does not predict how many transactions will occur. `next_cycle_state` is the complete state after the period if the user executes the proposal as proposed, with the paused base amount already in the buy-back money. After a sale, `round.host_adds_sale_proceeds` is `true`: the host adds the executed sale's proceeds to `buyback_total` and `buyback_waiting` before the next request.

## Results

- `propose`: `status`, `asset`, `model_id`, `model_confidence`, `model_valid_until`, `as_of`, `price_date`, `price`, `risk_score`, `plan_type`; for a band table `band`, `side` and the figures of the side (none on a hold; `holdings` and `proposed_sell_quantity` are `null` on a sale signal without holdings); for the cycle plan `side`, `round`, the proposed figure and `next_cycle_state`; then `risk_ladder`, `reference_values`, `explanation`, `caveats`, `proposal_digest` and `approval_state`, always `awaiting_user_approval`.
- **`model_confidence`** (`confidence` in `describe_model`): For BTC, high is a fixed label of this model. It is independent of the request. It gives no probability of profit, prediction of performance or assurance about a buy or sale.
- **Rendering:** amounts with the currency's minor-unit digits, quantities with 8 decimals, ratios, edges, the band label and the ladder's `risk` as written, `user_amount` and `user_quantity` as given; `price` is the last close rounded half-even to 0.01.
- **Caveats** (in this order): `MODEL_RECALIBRATION_DUE`, `PRICE_FROM_PREVIOUS_DAY`, `HOLD_BY_BAND`, `SELL_SIGNAL_HIGH_RISK`, `HOLDINGS_NOT_SUPPLIED`, `BELOW_MINIMUM_ORDER`, `TAX_NOT_ASSESSED`. Every sale carries `SELL_SIGNAL_HIGH_RISK` and `TAX_NOT_ASSESSED`. `SELL_SIGNAL_HIGH_RISK` accompanies every proposed sale, even at a low risk score.
- **Explanation lines** are built from fixed templates, filled only with computed figures, dates, codes, the phase of the round and the request's own edges, ratios, currency, base amount and number of parts. The line `Buy-back under the deadline rule` covers both a buy-back inside the deadline window and settlement on or after the halving that ends the round's epoch. The last line is always "This is a proposal. The user decides; nothing is executed."
- **`proposal_digest`** is the SHA-256 of the canonical JSON of the result without `proposal_digest` and `approval_state` (sorted keys, no spaces, UTF-8).
- `confirm`: the record of the recomputed proposal: `approval_state` `approved_for_manual_execution` (on `approve`) or `rejected`, the proposal's `side`, `approval_ref`, `proposal_digest`, the proposed figure (`proposed_amount` on a buy; `proposed_sell_quantity` on a sale, `null` on a sale signal without holdings; none on a hold), the user value when an approval gives one, and `user_override`, true when a user value is given and the proposed figure is `null` or a different number. When every other check passes, a digest that is not the recomputed one gives `APPROVAL_DIGEST_MISMATCH`.
- `backtest`: `periods`, `plan` and `plain_dca` with `deposited`, `spent`, `units_bought`, `units_sold`, `units_end`, `proceeds`, `value_end` (units valued at the close on the last decision date, plus cash, or 0.00 if there are no decision dates), `average_cost` (`null` when no units were bought), `average_sale_price` (`null` when none were sold), `cash_idle`, `worst_drawdown` (the largest `(peak − V)/peak` of `V` = units × close + cash over the decision dates, 4 decimals; 0 while no value above 0 has been reached) and `side_counts`; and `labels`: `HISTORICAL_SIMULATION`, `ONE_PRICE_PATH`, `BEFORE_TAX_FEES_SLIPPAGE`, `NOT_A_FORECAST`, `DEPENDS_ON_USER_PARAMETERS`. Both plan types include `cash_limited`, which is zero for the cycle plan. Only a band table adds `band_counts`. Only a cycle plan adds `rounds`. Plain DCA has `side_counts` but none of those three fields.

## Backtest rules

- **Decision dates:** the last close of each cadence bucket within `[start, end]`: every close (`daily`), 7-day and 14-day blocks counted from `start` (`weekly`, `biweekly`), calendar months (`monthly`).
- On each decision date the deposit is `base_amount`. Plain DCA buys it. A buy of amount `a`, already rounded down to the cent, spends `a` and gets `a` / close units rounded down to 8 decimals; the remainder is not returned to cash. A sale adds its quantity × close, rounded down to the cent.
- **Band table:** the buy after the cuts of plan 1, with the simulated buys of the 30 days ending on the date as the ledger, is then cut to the cash, the deposits and proceeds not yet spent; `cash_limited` counts the decision dates on which the cash cut a buy. A buy cut by the cash can fall below `min_order`.
- **Cycle plan:** the round runs on the simulated units, with the sale proceeds added to the buy-back money; the plan's cash is the buy-back money still waiting. A buy period buys `base_amount` plus the buy-back as one amount; a round's `units_bought_back` adds, over its buy periods, the buy-back divided by the close rounded down to 8 decimals, so it can differ from a split of the combined buy by up to 0.00000001 BTC per period.
- **Model:** the shipped model on every date, or with `"model_schedule": "log_trend_v1_walk_forward"` the closed walk-forward schedule, using on each date the entry with the latest cutoff on or before it. With the schedule, `start` before the first cutoff gives `INSUFFICIENT_HISTORY` and `end` on or after the end of validity of the entry that applies on `end` gives `MODEL_EXPIRED`, which is checked first.

## Research record

The model and the plans were tested on past prices. The full record is [docs/RESEARCH.md](../../skills/finance/risk_band_dca_planner/docs/RESEARCH.md) in the bundle, with the method, the settings and their conditions, the price file and the requests that reproduce it; `describe_model` returns its path and SHA-256. No proposal carries a performance figure.

- **The model.** This hypothetical historical test used one BTC price series from mempool.space, whose terms give no guarantee of accuracy. Each fit used data through its own cutoff of June 30, 2018, December 31, 2020 or December 31, 2024. The test scored each later counted top and bottom. A top needed at least 0.85 and a bottom at most 0.15. Seven of eight scores passed. They cover just two tops and two bottoms seen from different cutoffs. Only the first two available points after each cutoff, five scores in all, were scored when the model form was chosen. All five passed. Three scores were added later. The June 2018 fit missed the November 2022 bottom with 0.1919. The December 2024 fit just passed the August 2025 top with 0.8721. The schedule entry in force on that top's date would have scored 0.8339. That date was not a monthly decision date. This test gives no forecast.
- **The plans.** The table shows the three monthly settings recorded for this price file. The example band table lost to plain DCA. Earlier results on this period informed the rules. The comparison uses the closed walk-forward schedule, with the latest cutoff available on each decision date. Each account received 100 USD at the last weekly close of each month, 100 deposits from 2018-07-25 through 2026-10-28 for a total of 10,000 USD. Plain DCA spent each deposit on the same dates. End value includes cash and BTC at the final decision close. The comparison is the percentage difference in end value from plain DCA. Drawdown measures falls from a peak in account value including deposits. Cash earns no interest.

  The band table buys twice the base amount below 0.30, buys the base amount from 0.30 to below 0.50, holds from 0.50 to below 0.70, sells 5% from 0.70 to below 0.85 and sells 10% from 0.85 through 1. No optional caps or sell rules were set. Purchases are limited by cash.

  Each cycle setting targets half the holding at the first sale in up to ten parts, at least 28 days apart, with at most one round per halving epoch. Sale periods pause the base buy. Sale proceeds and paused deposits fund buy-backs. The deadline window is 26 weeks. The record gives the simulation settings and the requests. The backtest rules above describe period selection and rounding.

"Sell at" and "buy back at" name simulated risk thresholds. A sale requires a score at or above the first threshold and the round's other conditions. A buy-back by signal requires a score at or below the second. The deadline rule takes precedence at any score. These are example settings chosen for the historical comparison.

| Setting | Value at the end (USD) | Against plain DCA | BTC at the end | Cash at the end (USD) | Worst drawdown |
| :-- | --: | --: | --: | --: | --: |
| Band table (the record's example table) | 42,472 | −8.5% | 0.20435948 | 25,861 | 26.6% |
| Cycle take-profit, sell at 0.85, buy back at 0.15 | 71,105 | +53.2% | 0.87473827 | 0 | 47.4% |
| Cycle take-profit, sell at 0.70, buy back at 0.30 | 77,788 | +67.6% | 0.78829106 | 13,710 | 43.4% |
| Plain DCA | 46,400 | — | 0.57081844 | 0 | 68.2% |

*Hypothetical historical simulation on one price path; one full round at 0.85 / 0.15, one full and one unfinished round at 0.70 / 0.30; before tax, fees and slippage; the rules were designed after seeing earlier results on the same period; not a forecast; the results depend on the user's own parameters. Prices: mempool.space, whose terms give no guarantee of their accuracy.*

## Errors

The checks run in this order and the first that fails wins; each error result is `{"status": "error", "error": {"code", "detail"}}` and carries no proposal and no figure.

| # | Code | Covers |
| --: | :-- | :-- |
| 1 | `INVALID_REQUEST` | not an object; `action` missing or unknown; a missing key that the action requires (a missing `holdings` or `cycle_state` of the cycle plan is row 8 or 10), or an unknown key, at the top level or in a price item; a wrong JSON type at any depth (a number with a fraction or an exponent in an integer field is row 5 or 10); a malformed `as_of`, `start`, `end` or price date; a close outside its grammar or given as a number; dates not increasing; a close after `as_of`; `start` after `end`; more than 20,000 closes; `ledger` with the cycle plan or `cycle_state` with a band table |
| 2 | `UNKNOWN_MODEL` | `model_id` or `model_schedule` not shipped |
| 3 | `UNSUPPORTED_ASSET` | an asset other than `BTC` |
| 4 | `MODEL_EXPIRED` | `as_of` or `end` on or after the end of validity |
| 5 | `PLAN_PARAMETERS_INVALID` | the plan's type, currency, base amount, cadence, `take_profit`, `sell_rules`, a field not allowed for the type, or a `backtest` plan not in `USD` |
| 6 | `BAND_TABLE_INVALID` | the bands, their edges, sides, multipliers and fractions |
| 7 | `CAP_INVALID` | `buy_caps` |
| 8 | `HOLDINGS_INVALID` | `holdings` malformed, missing for the cycle plan, or below `min_holding` |
| 9 | `LEDGER_INVALID` | the ledger's entries |
| 10 | `CYCLE_STATE_INVALID` | the shape or the consistency of `cycle_state`, or its absence on the cycle plan |
| 11 | `PRICE_GAP` | closes more than one day apart for `propose` or `confirm`, or more than 14 days apart for `backtest` |
| 12 | `STALE_PRICE_DATA` | the last close older than the day before `as_of` |
| 13 | `INSUFFICIENT_HISTORY` | fewer than 1,400 closes for `propose` or `confirm`; a `backtest` range that the closes do not cover, or that starts before the schedule's first cutoff |
| 14 | `APPROVAL_INCOMPLETE` | `approval` malformed, or a user value on the wrong side, on a hold or on a rejection |
| 15 | `APPROVAL_DIGEST_MISMATCH` | the digest differs from the recomputed one |

The detail is `{"reason": <fixed code>, "path": <JSON path>}`, with no `path` for an unknown top-level key or a request that is not an object; it never echoes input text. An unknown key's path names the object that holds it. The fault code `INTERNAL_ERROR` has the detail `{"reason": "internal_error", "exception": <class name>}`, with `reason` and `exception` only.

## Bundle layout

### Effect (`skill.py` and its modules)

`skill.py` holds the manifest constant and the dispatch; `grammar.py` the request checks in the error order; `models.py` the decimal context, the frozen model and schedule and the model functions; `plans.py` the band-table sizing and the take-profit round; `proposal.py` the proposal, the digest, `confirm` and `describe_model`; `backtest.py` the simulation.

### Directive (`instructions.md`)

How a caller's agent calls each action, shows every proposal to the user, passes the round state as the user executed it and adds the sale proceeds.

### Reference (`schemas/`)

A request schema and an output schema for each action, and the error envelope. The request schemas check the keys and the JSON types, and the patterns and listed values that they declare; the skill checks more (for example real dates, the minor-unit digits, the band table's coverage and the state's consistency).

### Fixtures (`fixtures/`)

`*_params.json` requests of every action and plan with synthetic closes, `expected_*.json` their outputs, `error_*.json` one request per error code except `INTERNAL_ERROR`, with its envelope, and `card_ui_samples.json`.

## Usage Examples

Guides: [Usage index](../usage/README.md) · [Agent loops](../usage/agent_loops.md). No skill-specific API keys.

Use `bundle["class"]()` in the snippets below; explicit `bundle["module"].RiskBandDcaPlannerSkill()` also works.

Sample user message: *What does my band table say for this week's BTC buy?*

The provider snippets share this compact setup:

```python
import json
import os

with open(
    os.path.join("skills", "finance", "risk_band_dca_planner", "fixtures", "propose_band_buy_params.json")
) as f:
    PROPOSE_PARAMS = json.load(f)
USER_MESSAGE = (
    "Use the risk band DCA planner to propose this week's move, and show me the proposal. "
    f"Request: {json.dumps(PROPOSE_PARAMS)}"
)
```

### Gemini

```python
import google.genai as genai
from google.genai import types
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("finance/risk_band_dca_planner")
skill = bundle["class"]()
client = genai.Client()
gemini_tool = SkillLoader.to_gemini_tool(bundle)
response = client.models.generate_content(
    model="gemini-3.5-flash-lite",
    contents=USER_MESSAGE,
    config=types.GenerateContentConfig(
        tools=[gemini_tool],
        system_instruction=bundle["instructions"],
    ),
)
for part in response.candidates[0].content.parts:
    if part.function_call:
        result = skill.execute(dict(part.function_call.args))
        print(result["status"], result.get("explanation", result.get("error")))
```

### Claude

```python
import os

import anthropic
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("finance/risk_band_dca_planner")
skill = bundle["class"]()
client = anthropic.Anthropic(api_key=os.environ.get("ANTHROPIC_API_KEY"))
tools = [SkillLoader.to_claude_tool(bundle)]
response = client.messages.create(
    model="claude-haiku-4-5-20251001",
    max_tokens=1024,
    system=bundle["instructions"],
    tools=tools,
    messages=[{"role": "user", "content": USER_MESSAGE}],
)
for block in response.content:
    if block.type == "tool_use":
        result = skill.execute(dict(block.input))
        print(result["status"], result.get("explanation", result.get("error")))
```

### OpenAI

```python
import json
import os

from openai import OpenAI
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("finance/risk_band_dca_planner")
skill = bundle["class"]()
client = OpenAI(api_key=os.environ.get("OPENAI_API_KEY"))
tool = SkillLoader.to_openai_tool(bundle)
response = client.chat.completions.create(
    model="gpt-4o-mini",
    messages=[
        {"role": "system", "content": bundle["instructions"]},
        {"role": "user", "content": USER_MESSAGE},
    ],
    tools=[tool],
)
message = response.choices[0].message
if message.tool_calls:
    args = json.loads(message.tool_calls[0].function.arguments)
    result = skill.execute(args)
    print(result["status"], result.get("explanation", result.get("error")))
```

### DeepSeek

```python
import json
import os

from openai import OpenAI
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("finance/risk_band_dca_planner")
skill = bundle["class"]()
client = OpenAI(
    api_key=os.environ.get("DEEPSEEK_API_KEY"),
    base_url="https://api.deepseek.com",
)
tool = SkillLoader.to_deepseek_tool(bundle)
response = client.chat.completions.create(
    model="deepseek-chat",
    messages=[
        {"role": "system", "content": bundle["instructions"]},
        {"role": "user", "content": USER_MESSAGE},
    ],
    tools=[tool],
)
message = response.choices[0].message
if message.tool_calls:
    args = json.loads(message.tool_calls[0].function.arguments)
    result = skill.execute(args)
    print(result["status"], result.get("explanation", result.get("error")))
```

### Ollama (prompt mode)

```python
import json

from skill_assay.core.loader import SkillLoader

bundle = SkillLoader.load_skill("finance/risk_band_dca_planner")
skill = bundle["class"]()
prompt = (
    "You may call tools as JSON blocks.\n"
    f"Tool: {bundle['manifest']['name']}\n"
    f"Instructions:\n{bundle['instructions']}\n"
    f"User: {USER_MESSAGE}"
)
print(prompt)
# When the model emits JSON tool args, pass them to execute:
result = skill.execute(PROPOSE_PARAMS)
print(json.dumps(result, indent=2))
```

## Limitations (v0.1)

- **One model, one asset:** `log_trend_v1` for BTC, with fixed constants and an end of validity; the skill never refits it.
- **The host's data:** the closes, the holdings, the ledger and the round state come from the host; the skill checks their form, the rules of the ledger and of the round state, and the gaps, the age and the number of the closes, but cannot check them against a market or an account.
- **The start of the calendar:** a `propose` or `confirm` request whose last close (its `price_date`) is dated on or before 2009-01-03 is outside the model and returns `INTERNAL_ERROR`; the same holds for a `backtest` decision date on or before 2009-01-03 without the schedule.
- **No tax, fees, slippage or currency conversion.** Amounts are in the plan's quote currency; `backtest` runs in USD only.
- **`backtest`** is a historical simulation on one price path, not a forecast. A buy spends its amount and gets the units rounded down; a buy cut by the cash can fall below `min_order`; and a round's `units_bought_back` can differ from a split of the combined buy by up to 0.00000001 BTC per period.
- **Large counters:** `sales_done` and `buybacks_done` have no upper bound of their own (the phase can limit them); a value too long to write as text returns `INTERNAL_ERROR`.
- **Large amounts:** in the `selling` phase, `buyback_total` plus the base amounts still to be paused has to stay below 10^15, the sale proceeds included; a larger state returns `CYCLE_STATE_INVALID`. A `backtest` returns `INTERNAL_ERROR` when a quantity that it rounds reaches 10^42 BTC, or an amount that it rounds reaches 10^48 USD: the units of a buy, the proceeds of a sale or a figure of the result. The account value on the decision dates before the last is not rounded and has no such limit.
- **The end of the model and the buy-back deadline:** The shipped model expires on 2028-03-28, 18 days before the estimated halving on 2028-04-15. For the epoch ending at that halving, a zero-week deadline window never opens. A one-week or two-week window starts after expiry. In all three cases this model can propose no deadline buy-back for that epoch. With a longer window, money can still be waiting at expiry. Once the earlier request, model and asset checks pass, `propose` returns `MODEL_EXPIRED` for an `as_of` date on or after expiry. The user must handle any balance outside this skill or with a later model. An earlier epoch that has already ended uses the deadline rule even with zero weeks.

---

<!-- skill-history:begin -->
## Skill history

This bundle was written in this repository. Its provenance is anchored in
this repository (`anchor: repository` in `manifest.yaml`, with the content
hash refreshed whenever a bundle file changes). It is published with the
package release whose changelog lists it.
<!-- skill-history:end -->
