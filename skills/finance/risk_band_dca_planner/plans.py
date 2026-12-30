# SPDX-License-Identifier: MIT
"""The two plans: band-table sizing, and the steps of the cycle take-profit round."""

from datetime import date
from datetime import timedelta
from typing import Any, Dict, List, Optional, Tuple

from skills.finance.risk_band_dca_planner import models

CTX, ZERO, dec, floor = models.CTX, models.ZERO, models.dec, models.floor
STEPS = {"daily": 1, "weekly": 7, "biweekly": 14}


def band_of(bands: List[Dict[str, Any]], risk: Any) -> Tuple[int, Dict[str, Any]]:
    """The band [from, to) that holds the risk value; the last band also holds 1."""
    for index, band in enumerate(bands):
        if band["from"] <= risk and (risk < band["to"] or index == len(bands) - 1):
            return index, band
    raise ValueError("no band")


def buy_amount(
    plan: Dict[str, Any], multiplier: Any, recent: Any
) -> Tuple[Any, List[str]]:
    """base x multiplier, cut by the period cap and the rolling room, rounded down; 0 below the minimum."""
    amount, codes, caps = CTX.multiply(plan["base"], multiplier), [], plan["caps"]
    if "per_period" in caps and caps["per_period"] < amount:
        amount, codes = caps["per_period"], codes + ["PER_PERIOD_CAP"]
    if "rolling_30d" in caps:
        room = CTX.max(ZERO, CTX.subtract(caps["rolling_30d"], recent))
        if room < amount:
            amount, codes = room, codes + ["ROLLING_30D_CAP"]
    amount = floor(amount, plan["minor"])
    if "min_order" in caps and ZERO < amount < caps["min_order"]:
        amount, codes = ZERO, codes + ["MIN_ORDER"]
    return amount, codes


def sell_quantity(
    rules: Dict[str, Any], holdings: Any, fraction: Any
) -> Tuple[Any, List[str]]:
    """holdings x fraction, cut by the period maximum and the core holding, rounded down; 0 below the minimum."""
    quantity, codes = CTX.multiply(holdings, fraction), []
    if "max_fraction_per_period" in rules:
        most = CTX.multiply(holdings, rules["max_fraction_per_period"])
        if most < quantity:
            quantity, codes = most, codes + ["MAX_FRACTION_PER_PERIOD"]
    if "min_holding" in rules:
        room = CTX.max(ZERO, CTX.subtract(holdings, rules["min_holding"]))
        if room < quantity:
            quantity, codes = room, codes + ["MIN_HOLDING"]
    quantity = floor(quantity, models.QUANTITY_DECIMALS)
    if "min_quantity" in rules and ZERO < quantity < rules["min_quantity"]:
        quantity, codes = ZERO, codes + ["MIN_QUANTITY"]
    return quantity, codes


def add_months(when: date, months: int) -> date:
    """The date months later, with the day clamped to the last day of its month."""
    index = when.year * 12 + when.month - 1 + months
    following = index + 1
    last = date(following // 12, following % 12 + 1, 1) - timedelta(days=1)
    return date(index // 12, index % 12 + 1, min(when.day, last.day))


def cadence_periods(start: date, stop: date, cadence: str) -> int:
    """The number of cadence periods from start (inclusive) to stop (exclusive)."""
    if not start < stop:
        return 0
    if cadence in STEPS:
        return -(-(stop - start).days // STEPS[cadence])
    months = (stop.year - start.year) * 12 + stop.month - start.month
    return months + (1 if add_months(start, months) < stop else 0)


def idle_state(number: int) -> Dict[str, Any]:
    state = {"round_epoch": number, "phase": "idle", "reference_holding": None}
    state.update(sales_done=0, last_sale_date=None, buyback_total=ZERO)
    return dict(state, buyback_waiting=ZERO, buybacks_done=0)


def _in_window(when: date, number: int, weeks: int) -> bool:
    """True inside the deadline window before the halving that ends the epoch."""
    return 0 < (models.next_halving(number) - when).days <= 7 * weeks


def take_profit_step(
    plan: Dict[str, Any], state_in: Dict[str, Any], risk: Any, when: date, holdings: Any
) -> Dict[str, Any]:
    """One period of the round: steps 1 to 6, in order, with their rule codes."""
    tp, base, minor = plan["tp"], plan["base"], plan["minor"]
    parts, now, state, codes = tp["parts"], models.epoch(when), dict(state_in), []
    below, sale, buyback, deadline = False, None, ZERO, False
    if state["phase"] in ("idle", "done") and state["round_epoch"] < now:
        state = idle_state(now)
    elif state["phase"] == "done":
        codes.append("NO_ROUND_THIS_EPOCH")
    if state["phase"] == "selling":
        closed = None
        if risk <= tp["buy_threshold"]:
            closed = "BUY_SIGNAL"
        elif state["round_epoch"] < now:
            closed = "EPOCH_END"
        elif _in_window(when, state["round_epoch"], tp["weeks"]):
            closed = "DEADLINE"
        if closed:
            state["phase"] = "buying_back"
            codes.append("SELL_PHASE_CLOSED_" + closed)
    if state["phase"] == "idle" and risk >= tp["sell_threshold"]:
        if not _in_window(when, now, tp["weeks"]):
            first = CTX.divide(CTX.multiply(holdings, tp["fraction"]), dec(parts))
            if holdings > ZERO and floor(first, 8) > ZERO:
                state.update(phase="selling", reference_holding=holdings)
                codes.append("SELL_PHASE_STARTED")
            else:
                below = holdings > ZERO
                codes.append("NO_HOLDINGS_TO_SELL")
    if state["phase"] == "selling" and risk >= tp["sell_threshold"]:
        allowed = True
        if state["sales_done"] > 0:
            allowed = (when - state["last_sale_date"]).days >= tp["min_days"]
            codes.append("MIN_DAYS_BETWEEN_SALES_" + ("MET" if allowed else "NOT_MET"))
        if allowed:
            share = CTX.multiply(state["reference_holding"], tp["fraction"])
            quantity = floor(CTX.divide(share, dec(parts)), 8)
            if holdings < quantity:
                quantity = holdings
                codes.append("SALE_LIMITED_BY_HOLDINGS")
            if quantity > ZERO:
                sale = quantity
                codes.append("BASE_BUY_PAUSED")
                for key in ("buyback_total", "buyback_waiting"):
                    state[key] = CTX.add(state[key], base)
                state.update(sales_done=state["sales_done"] + 1, last_sale_date=when)
                if state["sales_done"] == parts:
                    state["phase"] = "buying_back"
                    codes.append("SELL_PHASE_CLOSED_ALL_SALES")
            else:
                below = True
    if sale is None and state["phase"] == "buying_back":
        waiting = state["buyback_waiting"]
        epoch_of = state["round_epoch"]
        deadline = _in_window(when, epoch_of, tp["weeks"]) or epoch_of < now
        if deadline:
            halving = models.next_halving(epoch_of)
            periods = max(1, cadence_periods(when, halving, plan["cadence"]))
            buyback = (
                waiting
                if periods == 1
                else floor(CTX.divide(waiting, dec(periods)), minor)
            )
            codes.append("BUYBACK_DEADLINE")
        elif risk <= tp["buy_threshold"]:
            if state["buybacks_done"] + 1 == parts:
                buyback = waiting
            else:
                part = floor(CTX.divide(state["buyback_total"], dec(parts)), minor)
                buyback = CTX.min(part, waiting)
            codes.append("BUYBACK_BY_SIGNAL")
        state["buyback_waiting"] = CTX.subtract(waiting, buyback)
        if buyback > ZERO:
            state["buybacks_done"] += 1
        if state["buyback_waiting"].is_zero():
            state["phase"] = "done"
            codes.append("ROUND_DONE")
    progress = _progress(state, sale, buyback, deadline, parts)
    out = {"state": state, "codes": codes, "sale": sale, "buyback": buyback}
    return dict(out, progress=progress, below=below, deadline=deadline)


def _progress(
    state: Dict[str, Any], sale: Optional[Any], buyback: Any, deadline: bool, parts: int
) -> str:
    """The fixed text of the period's outcome: the first row that applies."""
    if sale is not None:
        return f"sale {state['sales_done']} of {parts}"
    if buyback > ZERO:
        return (
            "buy-back (deadline)"
            if deadline
            else f"buy-back {state['buybacks_done']} of {parts}"
        )
    phase = state["phase"]
    if phase == "idle":
        return "no round"
    if phase == "selling":
        return f"waiting for sale {state['sales_done'] + 1} of {parts}"
    if phase == "buying_back":
        if deadline:
            return "waiting for buy-back (deadline)"
        return f"waiting for buy-back {state['buybacks_done'] + 1} of {parts}"
    return "round done"
