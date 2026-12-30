# SPDX-License-Identifier: MIT
"""A historical simulation of either plan against plain DCA over the same dates."""

from datetime import date
from datetime import timedelta
from typing import Any, Dict, List, Optional, Tuple

from skills.finance.risk_band_dca_planner import models, plans

CTX, ZERO, dec, floor, even, text = (
    models.CTX,
    models.ZERO,
    models.dec,
    models.floor,
    models.even,
    models.text,
)
LABELS = [
    "HISTORICAL_SIMULATION",
    "ONE_PRICE_PATH",
    "BEFORE_TAX_FEES_SLIPPAGE",
    "NOT_A_FORECAST",
    "DEPENDS_ON_USER_PARAMETERS",
]
WINDOW = timedelta(days=29)


def decision_rows(prices: List[Any], start: date, end: date, cadence: str) -> List[Any]:
    """The last close of each cadence bucket within [start, end]."""
    rows, keys = [], []
    step = plans.STEPS.get(cadence)
    for when, close in prices:
        if when < start or when > end:
            continue
        key = (when - start).days // step if step else (when.year, when.month)
        if keys and keys[-1] == key:
            rows[-1] = (when, close)
        else:
            rows.append((when, close))
            keys.append(key)
    return rows


class _Account:
    """The running figures of one simulated account."""

    def __init__(self) -> None:
        self.deposited = self.spent = self.bought = self.sold = ZERO
        self.units = self.proceeds = self.cash = self.peak = self.worst = ZERO
        self.sides = {"buy": 0, "hold": 0, "sell": 0}

    def buy(self, amount: Any, close: Any) -> Any:
        units = floor(CTX.divide(amount, close), models.QUANTITY_DECIMALS)
        self.units, self.bought = CTX.add(self.units, units), CTX.add(
            self.bought, units
        )
        self.spent = CTX.add(self.spent, amount)
        return units

    def sell(self, quantity: Any, close: Any) -> Any:
        proceeds = floor(CTX.multiply(quantity, close), 2)
        self.units, self.sold = CTX.subtract(self.units, quantity), CTX.add(
            self.sold, quantity
        )
        self.proceeds = CTX.add(self.proceeds, proceeds)
        return proceeds

    def mark(self, close: Any) -> None:
        value = CTX.add(CTX.multiply(self.units, close), self.cash)
        self.peak = CTX.max(self.peak, value)
        if self.peak > ZERO:
            fall = CTX.divide(CTX.subtract(self.peak, value), self.peak)
            self.worst = CTX.max(self.worst, fall)

    def report(self, close: Any) -> Dict[str, Any]:
        value = CTX.add(CTX.multiply(self.units, close), self.cash)
        out = {
            "deposited": text(even(self.deposited, 2)),
            "spent": text(even(self.spent, 2)),
        }
        out.update(
            units_bought=text(floor(self.bought, 8)),
            units_sold=text(floor(self.sold, 8)),
        )
        out.update(
            units_end=text(floor(self.units, 8)), proceeds=text(even(self.proceeds, 2))
        )
        out["value_end"] = text(even(value, 2))
        out["average_cost"] = _average(self.spent, self.bought)
        out["average_sale_price"] = _average(self.proceeds, self.sold)
        out.update(
            cash_idle=text(even(self.cash, 2)), worst_drawdown=text(even(self.worst, 4))
        )
        return dict(out, side_counts=dict(self.sides))


def _average(money: Any, units: Any) -> Optional[str]:
    return None if units.is_zero() else text(even(CTX.divide(money, units), 2))


def _constants(req: Dict[str, Any], when: date) -> Dict[str, Any]:
    """The shipped model, or the schedule entry with the latest cutoff on or before when."""
    if req["schedule"] is None:
        return req["model"]["constants"]
    return [entry for entry in req["schedule"] if entry["cutoff"] <= when][-1][
        "constants"
    ]


def _band_period(plan, account, risk, when, close, counts, recent) -> Tuple[str, int]:
    index, band = plans.band_of(plan["bands"], risk)
    counts[index] += 1
    limited = 0
    if band["side"] == "buy":
        spent = ZERO
        for day, amount in recent:
            if when - day <= WINDOW:
                spent = CTX.add(spent, amount)
        amount, _ = plans.buy_amount(plan, band["multiplier"], spent)
        if amount > account.cash:
            amount, limited = account.cash, 1
        account.buy(amount, close)
        account.cash = CTX.subtract(account.cash, amount)
        recent.append((when, amount))
    elif band["side"] == "sell":
        quantity, _ = plans.sell_quantity(
            plan["rules"], account.units, band["fraction"]
        )
        account.cash = CTX.add(account.cash, account.sell(quantity, close))
    return band["side"], limited


def _cycle_period(
    plan, account, risk, when, close, state, rounds
) -> Tuple[str, Dict[str, Any]]:
    out = plans.take_profit_step(plan, state, risk, when, account.units)
    state = out["state"]
    if "SELL_PHASE_STARTED" in out["codes"]:
        rounds.append({"epoch": state["round_epoch"], "sales": 0, "units_sold": ZERO})
        rounds[-1].update(
            proceeds=ZERO, buybacks=0, units_bought_back=ZERO, waiting_at_end=ZERO
        )
    current = (
        rounds[-1] if rounds and rounds[-1]["epoch"] == state["round_epoch"] else None
    )
    side = "buy"
    if out["sale"] is not None:
        side, proceeds = "sell", account.sell(out["sale"], close)
        for key in ("buyback_total", "buyback_waiting"):
            state[key] = CTX.add(state[key], proceeds)
        current["sales"] += 1
        current["units_sold"] = CTX.add(current["units_sold"], out["sale"])
        current["proceeds"] = CTX.add(current["proceeds"], proceeds)
    else:
        account.buy(CTX.add(plan["base"], out["buyback"]), close)
        if out["buyback"] > ZERO:
            back = floor(CTX.divide(out["buyback"], close), models.QUANTITY_DECIMALS)
            current["buybacks"] += 1
            current["units_bought_back"] = CTX.add(current["units_bought_back"], back)
    if current is not None and state["phase"] != "idle":
        current["waiting_at_end"] = state["buyback_waiting"]
    account.cash = state["buyback_waiting"]
    return side, state


def run(req: Dict[str, Any]) -> Dict[str, Any]:
    """The simulation over the decision dates, with the measures of both accounts."""
    plan, base = req["plan"], req["plan"]["base"]
    rows = decision_rows(req["prices"], req["start"], req["end"], plan["cadence"])
    mine, plain = _Account(), _Account()
    counts, recent, limited = [0] * len(plan.get("bands", [])), [], 0
    state, rounds = plans.idle_state(0), []
    for when, close in rows:
        risk = models.risk_score(_constants(req, when), close, when)
        plain.deposited, mine.deposited = CTX.add(plain.deposited, base), CTX.add(
            mine.deposited, base
        )
        plain.buy(base, close)
        plain.sides["buy"] += 1
        if plan["type"] == "band_table":
            mine.cash = CTX.add(mine.cash, base)
            side, cut = _band_period(plan, mine, risk, when, close, counts, recent)
            limited += cut
        else:
            side, state = _cycle_period(plan, mine, risk, when, close, state, rounds)
        mine.sides[side] += 1
        mine.mark(close)
        plain.mark(close)
    last = rows[-1][1] if rows else models.ONE
    measures = dict(mine.report(last), cash_limited=limited)
    if plan["type"] == "band_table":
        labels = [f"{band['from_text']}-{band['to_text']}" for band in plan["bands"]]
        measures["band_counts"] = [
            {"band": b, "count": n} for b, n in zip(labels, counts)
        ]
    else:
        measures["rounds"] = [_round(entry) for entry in rounds]
    out = {
        "status": "completed",
        "asset": req["model"]["asset"],
        "model_id": req["model_id"],
    }
    out.update(model_schedule=req["schedule_name"], start=req["start"].isoformat())
    out.update(end=req["end"].isoformat(), plan_type=plan["type"], periods=len(rows))
    return dict(out, plan=measures, plain_dca=plain.report(last), labels=list(LABELS))


def _round(entry: Dict[str, Any]) -> Dict[str, Any]:
    out = {"epoch": entry["epoch"], "sales": entry["sales"]}
    out.update(units_sold=text(floor(entry["units_sold"], 8)))
    out.update(proceeds=text(even(entry["proceeds"], 2)), buybacks=entry["buybacks"])
    out["units_bought_back"] = text(floor(entry["units_bought_back"], 8))
    return dict(out, waiting_at_end=text(even(entry["waiting_at_end"], 2)))
