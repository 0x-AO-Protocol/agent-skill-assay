# SPDX-License-Identifier: MIT
"""The proposal of one period, its digest, the approval record and the model's parameters."""

import hashlib
import json
from typing import Any, Dict, List

from skills.finance.risk_band_dca_planner import models, plans

CTX, ZERO, dec, text = models.CTX, models.ZERO, models.dec, models.text
CAVEATS = (
    "MODEL_RECALIBRATION_DUE",
    "PRICE_FROM_PREVIOUS_DAY",
    "HOLD_BY_BAND",
    "SELL_SIGNAL_HIGH_RISK",
    "HOLDINGS_NOT_SUPPLIED",
    "BELOW_MINIMUM_ORDER",
    "TAX_NOT_ASSESSED",
)
LABEL = "Reference value. Not used for the risk value or for any buy or sale."
LAST_LINE = "This is a proposal. The user decides; nothing is executed."
# The research record's path in the bundle and its SHA-256.
RESEARCH_RECORD = {
    "path": "docs/RESEARCH.md",
    "sha256": "6b453ca841030af5a9e55bf7f483a0b636ee6ad6ef08dbb1a7e952a6c3ebcf51",
}
METHOD = [
    "t is the number of days from 2009-01-03 to the date of the close; ln is the natural logarithm.",
    "Trend: T = c0 + c1 * ln(t) + c2 * ln(t) * ln(t).",
    "Residual of a close P: r = ln(P) - T.",
    "Upper bound: U = r_n - (r_1 - r_n) * (t - t_n) / (t_n - t_1), through the first and last counted tops.",
    "Lower bound: L = -exp(a + b * ln(t)) in the power form, or the constant m.",
    "Risk value: (r - L) / (U - L), clipped to [0, 1] and rounded half-even to 4 decimals.",
    "valid_until: the first whole day on which U is not above 0.",
    "Ladder price of an edge q: exp(T + L + q * (U - L)), rounded up to 0.01.",
    "Reference value: x = ln(P / M), M the mean of the last 1400 closes; position (x - lo) / (hi - lo).",
]


def digest(result: Dict[str, Any]) -> str:
    """SHA-256 of the canonical JSON of the result without its digest and state."""
    body = {
        k: v
        for k, v in result.items()
        if k not in ("proposal_digest", "approval_state")
    }
    canonical = json.dumps(
        body, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _money(value: Any, plan: Dict[str, Any]) -> str:
    return text(models.floor(value, plan["minor"]))


def _quantity(value: Any) -> str:
    return text(models.floor(value, models.QUANTITY_DECIMALS))


def _band_plan(
    req: Dict[str, Any], risk: Any, result: Dict[str, Any], caveats: set
) -> List[str]:
    plan, holdings = req["plan"], req["holdings"]
    _, band = plans.band_of(plan["bands"], risk)
    side = band["side"]
    result.update(band=f"{band['from_text']}-{band['to_text']}", side=side)
    head = f"Risk {result['risk_score']} on {result['price_date']} falls in band {result['band']}: "
    if side == "hold":
        caveats.add("HOLD_BY_BAND")
        return [head + "hold."]
    if side == "buy":
        recent = ZERO
        for when, kind, value in req["ledger"]:
            if kind == "buy" and (req["as_of"] - when).days <= 29:
                recent = CTX.add(recent, value)
        amount, codes = plans.buy_amount(plan, band["multiplier"], recent)
        if "MIN_ORDER" in codes:
            caveats.add("BELOW_MINIMUM_ORDER")
        figure = _money(amount, plan)
        result.update(
            multiplier=band["ratio_text"], base_amount=_money(plan["base"], plan)
        )
        result.update(proposed_amount=figure, buy_caps_applied=codes)
        lines = [head + f"buy, multiplier {band['ratio_text']}."]
        lines.append(f"Proposed buy: {figure} {plan['currency']}.")
        return lines + [f"Cut by {code}." for code in codes]
    caveats.update(("SELL_SIGNAL_HIGH_RISK", "TAX_NOT_ASSESSED"))
    result.update(sell_fraction=band["ratio_text"])
    lines = [head + f"sell, fraction {band['ratio_text']}."]
    if holdings is None:
        caveats.add("HOLDINGS_NOT_SUPPLIED")
        result.update(holdings=None, proposed_sell_quantity=None, sell_rules_applied=[])
        return lines + ["Sell signal only: holdings not supplied."]
    quantity, codes = plans.sell_quantity(plan["rules"], holdings, band["fraction"])
    if "MIN_QUANTITY" in codes:
        caveats.add("BELOW_MINIMUM_ORDER")
    result.update(
        holdings=_quantity(holdings), proposed_sell_quantity=_quantity(quantity)
    )
    result["sell_rules_applied"] = codes
    lines.append(f"Proposed sale: {result['proposed_sell_quantity']} BTC.")
    return lines + [f"Cut by {code}." for code in codes]


def render_state(state: Dict[str, Any], plan: Dict[str, Any]) -> Dict[str, Any]:
    held, last = state["reference_holding"], state["last_sale_date"]
    out = {"round_epoch": state["round_epoch"], "phase": state["phase"]}
    out["reference_holding"] = None if held is None else _quantity(held)
    out.update(sales_done=state["sales_done"])
    out["last_sale_date"] = None if last is None else last.isoformat()
    out["buyback_total"] = _money(state["buyback_total"], plan)
    out["buyback_waiting"] = _money(state["buyback_waiting"], plan)
    return dict(out, buybacks_done=state["buybacks_done"])


def _cycle_plan(
    req: Dict[str, Any], risk: Any, result: Dict[str, Any], caveats: set
) -> List[str]:
    plan, as_of = req["plan"], req["as_of"]
    out = plans.take_profit_step(plan, req["state"], risk, as_of, req["holdings"])
    state, parts, currency = out["state"], plan["tp"]["parts"], plan["currency"]
    sale, buyback = out["sale"], out["buyback"]
    if out["below"]:
        caveats.add("BELOW_MINIMUM_ORDER")
    result["side"] = "buy" if sale is None else "sell"
    result["round"] = {"phase": state["phase"], "progress": out["progress"]}
    result["round"].update(
        rules_applied=out["codes"], host_adds_sale_proceeds=sale is not None
    )
    lines = [
        f"Risk {result['risk_score']} on {result['price_date']}: cycle take-profit plan, "
        f"phase {state['phase']}."
    ]
    base = _money(plan["base"], plan)
    if sale is not None:
        caveats.update(("SELL_SIGNAL_HIGH_RISK", "TAX_NOT_ASSESSED"))
        result.update(proposed_sell_quantity=_quantity(sale), base_amount_paused=base)
        lines.append(f"Proposed sale: {result['proposed_sell_quantity']} BTC.")
        lines.append(
            f"Take-profit sale {state['sales_done']} of {parts}; the base buy of {base} "
            f"{currency} is paused for the buy-back."
        )
    else:
        figure = _money(CTX.add(plan["base"], buyback), plan)
        result.update(proposed_amount=figure, base_amount=base)
        result["buyback_amount"] = _money(buyback, plan)
        lines.append(f"Proposed buy: {figure} {currency}.")
        if buyback > ZERO and out["deadline"]:
            lines.append(
                f"Buy-back under the deadline rule: {result['buyback_amount']} {currency}."
            )
        elif buyback > ZERO:
            number = state["buybacks_done"]
            lines.append(
                f"Buy-back {number} of {parts}: {result['buyback_amount']} {currency}."
            )
    result["next_cycle_state"] = render_state(state, plan)
    return lines


def propose(req: Dict[str, Any]) -> Dict[str, Any]:
    model, plan, prices, as_of = req["model"], req["plan"], req["prices"], req["as_of"]
    constants = model["constants"]
    price_date, close = prices[-1]
    risk = models.risk_score(constants, close, price_date)
    result = {
        "status": "completed",
        "asset": model["asset"],
        "model_id": req["model_id"],
    }
    result.update(
        model_confidence=model["confidence"], model_valid_until=model["valid_until"]
    )
    result.update(as_of=as_of.isoformat(), price_date=price_date.isoformat())
    result.update(price=text(models.even(close, 2)), risk_score=text(risk))
    result["plan_type"], caveats = plan["type"], set()
    if (as_of - price_date).days == 1:
        caveats.add("PRICE_FROM_PREVIOUS_DAY")
    tops = [models.day(top["date"]) for top in model["counted_tops"]]
    if models.recalibration_due(tops, prices):
        caveats.add("MODEL_RECALIBRATION_DUE")
    if plan["type"] == "band_table":
        lines = _band_plan(req, risk, result, caveats)
        edges = [band["from_text"] for band in plan["bands"][1:]]
    else:
        lines = _cycle_plan(req, risk, result, caveats)
        edges = [plan["tp"]["buy_threshold_text"], plan["tp"]["sell_threshold_text"]]
    ladder = []
    for edge in edges:
        price = models.ladder_price(constants, dec(edge), price_date)
        ladder.append({"risk": edge, "price": text(price)})
    closes = [value for _, value in prices[-models.MIN_HISTORY :]]
    deviation, position = models.reference_values(closes, model["lo"], model["hi"])
    reference = {"ma1400_log_deviation": text(deviation), "position": text(position)}
    result.update(risk_ladder=ladder, reference_values=dict(reference, label=LABEL))
    result["explanation"] = lines + [LAST_LINE]
    result["caveats"] = [code for code in CAVEATS if code in caveats]
    result["proposal_digest"] = digest(result)
    result["approval_state"] = "awaiting_user_approval"
    return result


def confirm(req: Dict[str, Any]) -> Dict[str, Any]:
    """The approval or rejection record of the recomputed proposal."""
    proposal, approval = propose(req), req["approval"]
    side, given = proposal["side"], [
        k for k in ("user_amount", "user_quantity") if k in approval
    ]
    code = "APPROVAL_INCOMPLETE"
    if given and approval["decision"] == "reject":
        raise models.ContractError(code, "user_value_on_reject", f"approval.{given[0]}")
    if given and side == "hold":
        raise models.ContractError(code, "user_value_on_hold", f"approval.{given[0]}")
    if "user_amount" in approval and side == "sell":
        raise models.ContractError(code, "user_amount_on_sell", "approval.user_amount")
    if "user_quantity" in approval and side == "buy":
        raise models.ContractError(
            code, "user_quantity_on_buy", "approval.user_quantity"
        )
    if approval["approved_proposal_digest"] != proposal["proposal_digest"]:
        path = "approval.approved_proposal_digest"
        raise models.ContractError("APPROVAL_DIGEST_MISMATCH", "digest_mismatch", path)
    state = (
        "approved_for_manual_execution"
        if approval["decision"] == "approve"
        else "rejected"
    )
    record = {"status": "completed", "approval_state": state, "side": side}
    record.update(
        approval_ref=approval["approval_ref"],
        proposal_digest=proposal["proposal_digest"],
    )
    figure = {"buy": "proposed_amount", "sell": "proposed_sell_quantity"}.get(side)
    override = False
    if figure:
        record[figure] = proposal[figure]
    for key in given:
        record[key] = approval[key]
        proposed = proposal[figure]
        override = proposed is None or dec(approval[key]) != dec(proposed)
    record["user_override"] = override
    return record


def describe(model_id: str) -> Dict[str, Any]:
    """The published parameters of a shipped model."""
    model = models.MODELS[model_id]
    asset = dict(model["constants"], lo=model["lo"], hi=model["hi"])
    asset["lower_bound"] = dict(asset["lower_bound"])
    asset.update(valid_until=model["valid_until"], confidence=model["confidence"])
    asset.update(
        min_history_days=models.MIN_HISTORY, quantity_decimals=models.QUANTITY_DECIMALS
    )
    for key in ("counted_tops", "counted_bottoms"):
        asset[key] = [dict(entry) for entry in model[key]]
    asset.update(
        halvings=list(models.HALVINGS), next_halving_estimate=models.NEXT_HALVING
    )
    bounds = {
        "bands_min": 2,
        "bands_max": 10,
        "edge_decimals": 4,
        "multiplier_max": "5",
    }
    take_profit = {
        "edge_decimals": 4,
        "fraction_max": "1",
        "parts_min": 1,
        "parts_max": 52,
    }
    take_profit.update(
        min_days_between_sales_max=365, deadline_weeks_before_halving_max=104
    )
    out = {"status": "completed", "model_id": model_id, "method": list(METHOD)}
    out.update(
        assets={model["asset"]: asset},
        band_table_bounds=dict(bounds, sell_fraction_max="0.50"),
    )
    out.update(
        plan_bounds={"take_profit": take_profit}, staleness_days=models.STALENESS_DAYS
    )
    return dict(out, risk_score_decimals=4, research_record=dict(RESEARCH_RECORD))
