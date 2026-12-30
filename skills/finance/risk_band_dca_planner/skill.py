# SPDX-License-Identifier: MIT
"""finance/risk_band_dca_planner: risk-band DCA proposals that wait for the user.

The skill reads only the request. It computes a risk value from a published model,
sizes one period's buy, hold or sale under the user's own plan, binds an approval to
the exact proposal, and simulates a plan against plain DCA. It executes nothing.
"""

from typing import Any, Dict

from skill_assay.core.base_skill import BaseSkill
from skills.finance.risk_band_dca_planner import backtest, grammar, models, proposal

REGISTRY_ID = "finance/risk_band_dca_planner"
VERSION = "0.1.0"
INTEGER = "a JSON integer written without a fraction or an exponent"


def _text(kind: str, description: str) -> Dict[str, str]:
    return {"type": kind, "description": description}


PARAMETERS = {
    "type": "object",
    "properties": {
        "action": {
            "type": "string",
            "enum": ["describe_model", "propose", "confirm", "backtest"],
            "description": "describe_model returns the model's published parameters; propose "
            "returns one period's proposal; confirm returns the approval or rejection record "
            "of a proposal; backtest simulates a plan against plain DCA over past closes.",
        },
        "model_id": _text(
            "string", "Optional. The shipped model; the default is log_trend_v1."
        ),
        "asset": _text(
            "string", "propose, confirm and backtest: BTC, the asset of log_trend_v1."
        ),
        "as_of": _text(
            "string", "propose and confirm: the run date, YYYY-MM-DD; no clock is read."
        ),
        "prices": _text(
            "array",
            "propose, confirm and backtest: USD closes as objects with date (YYYY-MM-DD) and "
            "close (a decimal string), dates strictly increasing. propose and confirm need at "
            "least 1400 consecutive daily closes, the last dated as_of or the day before; "
            "backtest takes closes at most 14 days apart that cover start to end.",
        ),
        "plan": _text(
            "object",
            "propose, confirm and backtest: type (band_table, the default, or "
            "cycle_take_profit), quote_currency, base_amount and cadence; band_actions, and "
            "optionally buy_caps and sell_rules, for a band table; take_profit for the cycle "
            "plan, where parts, min_days_between_sales and deadline_weeks_before_halving are "
            f"each {INTEGER}. Amounts and ratios are decimal strings.",
        ),
        "holdings": _text(
            "string",
            "propose and confirm: the BTC held, a decimal string; optional for a band table, "
            "required for the cycle plan.",
        ),
        "ledger": _text(
            "array",
            "propose and confirm, band table only: the buys (date, side buy, amount) and "
            "sales (date, side sell, quantity) as the user executed them; the buys of the 30 "
            "days ending on as_of count against rolling_30d.",
        ),
        "cycle_state": _text(
            "object",
            "propose and confirm, cycle plan only: the round as the user executed it; "
            f"round_epoch, sales_done and buybacks_done are each {INTEGER}. Pass back "
            "next_cycle_state, with the executed sale's proceeds added to buyback_total and "
            "buyback_waiting.",
        ),
        "approval": _text(
            "object",
            "confirm: decision (approve or reject), approval_ref and approved_proposal_digest; "
            "optionally user_amount on a buy or user_quantity on a sale, never on a reject.",
        ),
        "start": _text(
            "string", "backtest: the first date of the simulation, YYYY-MM-DD."
        ),
        "end": _text(
            "string", "backtest: the last date of the simulation, YYYY-MM-DD."
        ),
        "model_schedule": _text(
            "string",
            "backtest, optional: log_trend_v1_walk_forward, the walk-forward models.",
        ),
    },
    "required": ["action"],
    "additionalProperties": False,
}
MANIFEST = {"name": REGISTRY_ID, "version": VERSION, "parameters": PARAMETERS}


def _dispatch(params: Any) -> Dict[str, Any]:
    req = grammar.validate(params)
    if req["action"] == "describe_model":
        return proposal.describe(req["model_id"])
    if req["action"] == "backtest":
        return backtest.run(req)
    if req["action"] == "confirm":
        return proposal.confirm(req)
    return proposal.propose(req)


class RiskBandDcaPlannerSkill(BaseSkill):
    """Risk-band DCA planner: proposals, approval records, model parameters, backtests."""

    @property
    def manifest(self) -> Dict[str, Any]:
        return MANIFEST

    def execute(self, params: Dict[str, Any]) -> Dict[str, Any]:
        try:
            return _dispatch(params)
        except models.ContractError as error:
            return {
                "status": "error",
                "error": {"code": error.code, "detail": error.detail},
            }
        except Exception as error:
            detail = {"reason": "internal_error", "exception": type(error).__name__}
            return {
                "status": "error",
                "error": {"code": "INTERNAL_ERROR", "detail": detail},
            }
