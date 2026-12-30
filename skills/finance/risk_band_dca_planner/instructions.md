# Risk Band DCA Planner (`finance/risk_band_dca_planner`)

This skill proposes one period's dollar-cost-averaging move for BTC: a buy, a hold or a sale, sized from a published risk model and the user's own plan. It reads only the request, makes no model call, and executes nothing. Every proposal it returns waits for the user's approval; deciding and executing stay with the user.

## What you must do with every proposal

- Show the proposal to the user. Do not act on it without the user's own action.
- `SELL_SIGNAL_HIGH_RISK` accompanies every proposed sale, even at a low risk score. Show the user's rule and the actual score with the proposal. Never present the proposal as advice or the label as confidence in the trade. Whenever you show `model_confidence` or the model's `confidence`, show the following explanation beside the value. For BTC, high is a fixed label of this model. It is independent of the request. It gives no probability of profit, prediction of performance or assurance about a buy or sale.
- Never approve on the user's behalf. A `confirm` call carries the user's own decision and reference.
- An approval record binds to one proposal through its digest. A new period needs a new proposal and a new approval.

## When to use it

- Each period of a DCA plan: call `propose` with the run date, the USD daily closes, the plan, and the holdings, ledger or round state as the user executed them.
- After the user decides: call `confirm` with the same request plus the user's approval record.
- To show how a plan would have behaved on past closes, against plain DCA: call `backtest`.
- To show the model's published parameters: call `describe_model`.

## When not to use it

Not for placing, scheduling or sending orders; not for fetching prices or holdings; not for tax, fees, slippage or currency conversion; not as a forecast.

## The request

- `propose`: `asset` (`BTC`), `as_of` (`YYYY-MM-DD`; no clock is read), `prices` (at least 1,400 consecutive daily USD closes `{"date", "close"}`, the last dated `as_of` or the day before), `plan`, and `holdings` (optional for a band table, required for the cycle take-profit plan). A band table plan may add `ledger`; the cycle take-profit plan needs `cycle_state`.
- `confirm`: send the same proposal request with `action` set to `confirm` and add `approval`. It requires `decision` (`approve` or `reject`), `approval_ref` and `approved_proposal_digest`. On `approve`, `user_amount` is optional for a buy and `user_quantity` is optional for a sale. A hold or a rejection takes neither figure. Never send a figure for the other side.
- `backtest`: `asset`, `prices` (USD closes on increasing dates, at most 14 days apart, covering `start` to `end`), a plan in `USD`, `start`, `end`, and optionally `model_schedule`.
- `describe_model`: optionally `model_id`.

Figures are decimal strings; a JSON number where a decimal string is required is rejected. Integer fields are each a JSON integer written without a fraction or an exponent.

## The round state of the cycle take-profit plan

Pass the state as the user executed it. After a proposal, the next state is `next_cycle_state`, which already holds the paused base amount. When the user executes a proposed sale, add the sale's actual proceeds, in the quote currency, to `buyback_total` and `buyback_waiting` before the next request (`round.host_adds_sale_proceeds` is `true` after a sale). In the `selling` phase, `buyback_total` plus the base amounts still to be paused has to stay below 10^15; the skill rejects a larger state. Do not lower a recorded amount to make it pass: tell the user, and finish the round outside the skill. The model can end before the last buy-back is due: when `propose` returns `MODEL_EXPIRED` while buy-back money still waits, tell the user how much it is, and finish the round outside the skill or with a later model. If the user does not execute a proposal as proposed, pass the state that matches what the user did.

## Results

- `propose`: `risk_score`, `band` or `round`, `side`, the proposed amount or quantity (`null` on a sale signal without holdings, absent on a hold), `risk_ladder`, `reference_values`, `explanation`, `caveats`, `proposal_digest` and `approval_state`, which is always `awaiting_user_approval`. In a progress or explanation line that says "k of n", n is the plan's `parts` setting. For a buy-back, k counts positive buy-backs including the current one, or names the next one while waiting. It can exceed n for a supplied state. The text does not predict how many transactions will occur.
- `confirm`: `approved_for_manual_execution` or `rejected`, with the side of the proposal and `user_override`.
- `backtest`: the measures of the plan and of plain DCA, and fixed labels: a historical simulation on one price path, before tax, fees and slippage, not a forecast.
- An `error` result holds a code from a closed registry with a reason and, where it applies, the JSON path of the value; the fault code `INTERNAL_ERROR` holds `reason` and `exception` only. An error result carries no proposal.
