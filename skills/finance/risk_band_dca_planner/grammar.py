# SPDX-License-Identifier: MIT
"""Request validation: the checks of every action, in the order of the error registry.

A request that breaks a rule raises ContractError with the registry code, a fixed
reason and, where it applies, the JSON path of the value; no detail echoes input text.
A valid request is returned in a parsed form: dates as dates, counts as integers and the
figures of the calculation as decimals; edges and ratios are also kept as written, and
the approval's values only as written.
"""

import re
from datetime import date
from typing import Any, Dict, List, Optional

from skills.finance.risk_band_dca_planner import models

ContractError = models.ContractError
PATTERNS = {
    "date": r"[0-9]{4}-[0-9]{2}-[0-9]{2}",
    "close": r"(0|[1-9][0-9]{0,11})(\.[0-9]{1,8})?",
    "amount": r"(0|[1-9][0-9]{0,14})(\.[0-9]{1,2})?",
    "quantity": r"(0|[1-9][0-9]{0,9})(\.[0-9]{1,8})?",
    "ratio": r"(0|[1-9][0-9]?)(\.[0-9]{1,4})?",
    "edge": r"(0|1)(\.[0-9]{1,4})?",
    "digest": r"[0-9a-f]{64}",
    "reference": r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}",
}
PATTERNS = {name: re.compile(pattern, re.ASCII) for name, pattern in PATTERNS.items()}
MINOR = dict.fromkeys("AUD CAD CHF CNY EUR GBP HKD NZD SGD USD".split(" "), 2)
MINOR.update(JPY=0, KRW=0)
CADENCES = ("daily", "weekly", "biweekly", "monthly")
LIMIT = models.dec("1000000000000000")
# The JSON type of every field the grammar names, at any depth, in the fields' order.
PRICE = {"date": "string", "close": "close"}
BAND = {"from": "decimal", "to": "decimal", "side": "string"}
BAND.update(multiplier="decimal", fraction="decimal")
CAPS = dict.fromkeys(("per_period", "rolling_30d", "min_order"), "decimal")
RULES = dict.fromkeys(
    ("max_fraction_per_period", "min_holding", "min_quantity"), "decimal"
)
TAKE_PROFIT = dict.fromkeys(("sell_threshold", "buy_threshold", "fraction"), "decimal")
TAKE_PROFIT.update(dict.fromkeys(("parts", "min_days_between_sales"), "integer"))
TAKE_PROFIT.update(deadline_weeks_before_halving="integer")
PLAN = {"type": "string", "quote_currency": "string", "base_amount": "decimal"}
PLAN.update(cadence="string", band_actions=[BAND], buy_caps=CAPS, sell_rules=RULES)
PLAN.update(take_profit=TAKE_PROFIT)
LEDGER = {
    "date": "string",
    "side": "string",
    "amount": "decimal",
    "quantity": "decimal",
}
STATE = {"round_epoch": "integer", "phase": "string", "reference_holding": "decimal?"}
STATE.update(sales_done="integer", last_sale_date="string?", buyback_total="decimal")
STATE.update(buyback_waiting="decimal", buybacks_done="integer")
APPROVAL = dict.fromkeys(
    ("decision", "approval_ref", "approved_proposal_digest"), "string"
)
APPROVAL.update(user_amount="decimal", user_quantity="decimal")
TOP = {"action": "string", "model_id": "string", "asset": "string", "as_of": "string"}
TOP.update(prices=[PRICE], plan=PLAN, holdings="decimal", ledger=[LEDGER])
TOP.update(cycle_state=STATE, approval=APPROVAL, start="string", end="string")
TOP.update(model_schedule="string")
PROPOSE = (
    "action",
    "model_id",
    "asset",
    "as_of",
    "prices",
    "plan",
    "holdings",
    "ledger",
)
FIELDS = {
    "describe_model": ("action", "model_id"),
    "propose": PROPOSE + ("cycle_state",),
    "confirm": PROPOSE + ("cycle_state", "approval"),
    "backtest": ("action", "model_id", "asset", "prices", "plan", "start", "end"),
}
FIELDS["backtest"] += ("model_schedule",)
REQUIRED = {"describe_model": (), "propose": ("asset", "as_of", "prices", "plan")}
REQUIRED.update(confirm=REQUIRED["propose"] + ("approval",))
REQUIRED.update(backtest=("asset", "prices", "plan", "start", "end"))


def _join(path: str, key: str) -> str:
    return f"{path}.{key}" if path else key


def _kind(value: Any) -> str:
    """The JSON type of a value; a number that is not an int is "number"."""
    for kind, types in (("boolean", bool), ("integer", int), ("string", str)):
        if isinstance(value, types):
            return kind
    for kind, types in (("object", dict), ("array", list)):
        if isinstance(value, types):
            return kind
    return "null" if value is None else "number"


def _walk(spec: Any, value: Any, path: str) -> None:
    """The type clause of the first row, at any depth, with the keys of each price."""
    if isinstance(spec, dict):
        if not isinstance(value, dict):
            raise ContractError("INVALID_REQUEST", "wrong_type", path)
        for key, inner in spec.items():
            if key in value:
                _walk(inner, value[key], _join(path, key))
        return
    if isinstance(spec, list):
        if not isinstance(value, list):
            raise ContractError("INVALID_REQUEST", "wrong_type", path)
        for index, item in enumerate(value):
            where = f"{path}[{index}]"
            if spec[0] is PRICE and isinstance(item, dict):
                for key in ("date", "close"):
                    if key not in item:
                        raise ContractError(
                            "INVALID_REQUEST", "missing_key", f"{where}.{key}"
                        )
                if any(key not in PRICE for key in item):
                    raise ContractError("INVALID_REQUEST", "unknown_key", where)
            _walk(spec[0], item, where)
        return
    kind = _kind(value)
    if spec.endswith("?") and kind == "null":
        return
    spec = spec.rstrip("?")
    if spec == "integer" and kind == "number":
        return
    if spec in ("decimal", "close") and kind in ("integer", "number"):
        reason = "close_not_decimal_string" if spec == "close" else "decimal_not_string"
        raise ContractError("INVALID_REQUEST", reason, path)
    if kind != ("string" if spec in ("decimal", "close") else spec):
        raise ContractError("INVALID_REQUEST", "wrong_type", path)


def parse_date(text: Any) -> Optional[date]:
    """A date of the grammar that is a real date, or None."""
    if not (isinstance(text, str) and PATTERNS["date"].fullmatch(text)):
        return None
    try:
        return date(int(text[0:4]), int(text[5:7]), int(text[8:10]))
    except ValueError:
        return None


def _number(name: str, text: Any) -> Any:
    """The decimal of a string of the grammar name, or None."""
    if isinstance(text, str) and PATTERNS[name].fullmatch(text):
        return models.dec(text)
    return None


def _amount(text: Any, minor: int, code: str, path: str) -> Any:
    value = _number("amount", text)
    if value is None:
        raise ContractError(code, "amount_malformed", path)
    if "." in text and len(text.split(".")[1]) > minor:
        raise ContractError(code, "minor_unit_digits", path)
    return value


def _quantity(text: Any, code: str, path: str) -> Any:
    value = _number("quantity", text)
    if value is None:
        raise ContractError(code, "quantity_malformed", path)
    return value


def _edge(text: Any) -> Any:
    value = _number("edge", text)
    return value if value is not None and value <= models.ONE else None


def _keys(raw: Dict[str, Any], known: Any, needed: Any, code: str, path: str) -> None:
    """Unknown keys of an object, then its missing keys."""
    if any(key not in known for key in raw):
        raise ContractError(code, "unknown_key", path)
    for key in needed:
        if key not in raw:
            raise ContractError(code, "missing_field", f"{path}.{key}")


def _integer(value: Any, code: str, path: str, low: int, high: Optional[int]) -> int:
    if not isinstance(value, int):
        raise ContractError(code, "not_an_integer", path)
    if value < low or (high is not None and value > high):
        raise ContractError(code, "out_of_range", path)
    return value


def _row_one(params: Any) -> Dict[str, Any]:
    """Every clause of the first row, in its order, over the whole request."""
    if not isinstance(params, dict):
        raise ContractError("INVALID_REQUEST", "not_an_object")
    if "action" not in params:
        raise ContractError("INVALID_REQUEST", "missing_action", "action")
    action = params["action"]
    if not isinstance(action, str) or action not in FIELDS:
        raise ContractError("INVALID_REQUEST", "unknown_action", "action")
    for key in REQUIRED[action]:
        if key not in params:
            raise ContractError("INVALID_REQUEST", "missing_key", key)
    if any(key not in FIELDS[action] for key in params):
        raise ContractError("INVALID_REQUEST", "unknown_key")
    _walk({key: TOP[key] for key in FIELDS[action]}, params, "")
    raw, dated = params.get("prices", []), {}
    if "as_of" in params:
        dated["as_of"] = _must_date(params["as_of"], "as_of")
    days = [_must_date(item["date"], f"prices[{i}].date") for i, item in enumerate(raw)]
    for key in ("start", "end"):
        if key in params:
            dated[key] = _must_date(params[key], key)
    closes = []
    for index, item in enumerate(raw):
        closes.append(_number("close", item["close"]))
        if closes[-1] is None or not closes[-1] > models.ZERO:
            raise ContractError(
                "INVALID_REQUEST", "close_malformed", f"prices[{index}].close"
            )
    for index in range(1, len(days)):
        if not days[index] > days[index - 1]:
            path = f"prices[{index}].date"
            raise ContractError("INVALID_REQUEST", "dates_not_increasing", path)
    for index, when in enumerate(days):
        if "as_of" in dated and when > dated["as_of"]:
            path = f"prices[{index}].date"
            raise ContractError("INVALID_REQUEST", "price_after_as_of", path)
    if "start" in dated and dated["start"] > dated["end"]:
        raise ContractError("INVALID_REQUEST", "start_after_end", "start")
    if len(raw) > 20000:
        raise ContractError("INVALID_REQUEST", "too_many_prices", "prices")
    kind = params.get("plan", {}).get("type", "band_table")
    for key, plan in (("ledger", "cycle_take_profit"), ("cycle_state", "band_table")):
        if key in params and kind == plan:
            raise ContractError("INVALID_REQUEST", "not_allowed_for_plan_type", key)
    return dict(dated, action=action, prices=list(zip(days, closes)))


def _must_date(text: Any, path: str) -> date:
    when = parse_date(text)
    if when is None:
        raise ContractError("INVALID_REQUEST", "date_malformed", path)
    return when


def _plan(raw: Dict[str, Any], action: str) -> Dict[str, Any]:
    """The plan's own fields (row 5), then its band table (row 6) and caps (row 7)."""

    def bad(reason: str, path: str) -> Exception:
        return ContractError("PLAN_PARAMETERS_INVALID", reason, path)

    if any(key not in PLAN for key in raw):
        raise bad("unknown_key", "plan")
    kind = raw.get("type", "band_table")
    if kind not in ("band_table", "cycle_take_profit"):
        raise bad("unknown_plan_type", "plan.type")
    for key, choices in (
        ("quote_currency", MINOR),
        ("base_amount", None),
        ("cadence", CADENCES),
    ):
        if key not in raw:
            raise bad("missing_field", f"plan.{key}")
        if key == "quote_currency" and raw[key] not in choices:
            raise bad("unsupported_quote_currency", "plan.quote_currency")
        if key == "quote_currency" and action == "backtest" and raw[key] != "USD":
            raise bad("backtest_requires_usd", "plan.quote_currency")
        if key == "base_amount":
            minor = MINOR[raw["quote_currency"]]
            base = _amount(
                raw[key], minor, "PLAN_PARAMETERS_INVALID", "plan.base_amount"
            )
            if not base > models.ZERO:
                raise bad("amount_not_positive", "plan.base_amount")
        if key == "cadence" and raw[key] not in choices:
            raise bad("unknown_cadence", "plan.cadence")
    plan = {
        "type": kind,
        "currency": raw["quote_currency"],
        "minor": minor,
        "base": base,
    }
    plan.update(base_text=raw["base_amount"], cadence=raw["cadence"])
    if kind == "cycle_take_profit":
        if "take_profit" not in raw:
            raise bad("missing_field", "plan.take_profit")
        plan["tp"] = _take_profit(raw["take_profit"], base, bad)
        for key in ("band_actions", "buy_caps", "sell_rules"):
            if key in raw:
                raise bad("field_not_allowed", f"plan.{key}")
        return plan
    plan["rules"] = _rules(raw.get("sell_rules", {}), bad)
    if "take_profit" in raw:
        raise bad("field_not_allowed", "plan.take_profit")
    if "band_actions" not in raw:
        raise bad("missing_field", "plan.band_actions")
    plan["bands"] = _bands(raw["band_actions"])
    plan["caps"] = _caps(raw.get("buy_caps", {}), minor)
    return plan


def _take_profit(raw: Dict[str, Any], base: Any, bad: Any) -> Dict[str, Any]:
    path = "plan.take_profit"
    if any(key not in TAKE_PROFIT for key in raw):
        raise bad("unknown_key", path)
    for key in TAKE_PROFIT:
        if key not in raw:
            raise bad("missing_field", f"{path}.{key}")
    tp = {}
    for key in ("sell_threshold", "buy_threshold"):
        tp[key] = _edge(raw[key])
        if tp[key] is None:
            raise bad("edge_malformed", f"{path}.{key}")
        if not models.ZERO < tp[key] < models.ONE:
            raise bad("out_of_range", f"{path}.{key}")
        tp[key + "_text"] = raw[key]
    tp["fraction"] = _number("ratio", raw["fraction"])
    if tp["fraction"] is None:
        raise bad("ratio_malformed", f"{path}.fraction")
    if not models.ZERO < tp["fraction"] <= models.ONE:
        raise bad("out_of_range", f"{path}.fraction")
    code = "PLAN_PARAMETERS_INVALID"
    tp["parts"] = _integer(raw["parts"], code, f"{path}.parts", 1, 52)
    key = "min_days_between_sales"
    tp["min_days"] = _integer(raw[key], code, f"{path}.{key}", 0, 365)
    key = "deadline_weeks_before_halving"
    tp["weeks"] = _integer(raw[key], code, f"{path}.{key}", 0, 104)
    if not tp["buy_threshold"] < tp["sell_threshold"]:
        raise bad("thresholds_not_ordered", f"{path}.buy_threshold")
    if not models.CTX.multiply(base, models.dec(tp["parts"])) < LIMIT:
        raise bad("buyback_money_too_large", f"{path}.parts")
    return tp


def _rules(raw: Dict[str, Any], bad: Any) -> Dict[str, Any]:
    path, rules = "plan.sell_rules", {}
    if any(key not in RULES for key in raw):
        raise bad("unknown_key", path)
    if "max_fraction_per_period" in raw:
        value = _number("ratio", raw["max_fraction_per_period"])
        if value is None:
            raise bad("ratio_malformed", f"{path}.max_fraction_per_period")
        if not models.ZERO < value <= models.ONE:
            raise bad("out_of_range", f"{path}.max_fraction_per_period")
        rules["max_fraction_per_period"] = value
    for key in ("min_holding", "min_quantity"):
        if key in raw:
            rules[key] = _quantity(raw[key], "PLAN_PARAMETERS_INVALID", f"{path}.{key}")
    if "min_quantity" in rules and not rules["min_quantity"] > models.ZERO:
        raise bad("out_of_range", f"{path}.min_quantity")
    return rules


def _bands(raw: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Each band's fields, in order, then the coverage of [0, 1] and the order of the sides."""

    def bad(reason: str, path: str) -> Exception:
        return ContractError("BAND_TABLE_INVALID", reason, path)

    if not 2 <= len(raw) <= 10:
        raise bad("band_count", "plan.band_actions")
    bands = []
    for index, item in enumerate(raw):
        where = f"plan.band_actions[{index}]"
        _keys(item, BAND, ("from", "to", "side"), "BAND_TABLE_INVALID", where)
        band = {key: _edge(item[key]) for key in ("from", "to")}
        for key in ("from", "to"):
            if band[key] is None:
                raise bad("edge_malformed", f"{where}.{key}")
        side = item["side"]
        if side not in ("buy", "hold", "sell"):
            raise bad("unknown_side", f"{where}.side")
        for key, owner in (("multiplier", "buy"), ("fraction", "sell")):
            if side == owner and key not in item:
                raise bad(f"{key}_missing", f"{where}.{key}")
            if side != owner and key in item:
                raise bad(f"{key}_not_allowed", f"{where}.{key}")
        for key in ("multiplier", "fraction"):
            if key in item:
                band[key] = _number("ratio", item[key])
                if band[key] is None:
                    raise bad("ratio_malformed", f"{where}.{key}")
        if side == "buy" and band["multiplier"] > models.dec(5):
            raise bad("multiplier_out_of_range", f"{where}.multiplier")
        if side == "sell" and not models.ZERO < band["fraction"] <= models.dec("0.5"):
            raise bad("fraction_out_of_range", f"{where}.fraction")
        band.update(side=side, from_text=item["from"], to_text=item["to"])
        band["ratio_text"] = item.get("multiplier", item.get("fraction"))
        bands.append(band)
    rank = {"buy": 0, "hold": 1, "sell": 2}
    for index, band in enumerate(bands):
        where = f"plan.band_actions[{index}]"
        if index == 0 and not band["from"].is_zero():
            raise bad("first_from_not_zero", f"{where}.from")
        if not band["from"] < band["to"]:
            raise bad("from_not_below_to", f"{where}.to")
        if index and band["from"] != bands[index - 1]["to"]:
            raise bad("edges_not_contiguous", f"{where}.from")
    if bands[-1]["to"] != models.ONE:
        raise bad("last_to_not_one", f"plan.band_actions[{len(bands) - 1}].to")
    for index in range(1, len(bands)):
        if rank[bands[index]["side"]] < rank[bands[index - 1]["side"]]:
            raise bad("side_order", f"plan.band_actions[{index}].side")
    return bands


def _caps(raw: Dict[str, Any], minor: int) -> Dict[str, Any]:
    if any(key not in CAPS for key in raw):
        raise ContractError("CAP_INVALID", "unknown_key", "plan.buy_caps")
    caps = {}
    for key in CAPS:
        if key in raw:
            caps[key] = _amount(raw[key], minor, "CAP_INVALID", f"plan.buy_caps.{key}")
    for key in ("per_period", "rolling_30d"):
        if key in caps and "min_order" in caps and caps["min_order"] > caps[key]:
            raise ContractError(
                "CAP_INVALID", "min_order_above_cap", "plan.buy_caps.min_order"
            )
    return caps


def _ledger(raw: List[Dict[str, Any]], minor: int, as_of: date) -> List[Any]:
    def bad(reason: str, path: str) -> Exception:
        return ContractError("LEDGER_INVALID", reason, path)

    if len(raw) > 1000:
        raise bad("too_many_entries", "ledger")
    entries = []
    for index, item in enumerate(raw):
        where = f"ledger[{index}]"
        _keys(item, LEDGER, ("date", "side"), "LEDGER_INVALID", where)
        side = item["side"]
        if side not in ("buy", "sell"):
            raise bad("unknown_side", f"{where}.side")
        figure = "amount" if side == "buy" else "quantity"
        if figure not in item or ({"amount", "quantity"} - {figure}) & set(item):
            raise bad("entry_shape", where)
        when = parse_date(item["date"])
        if when is None:
            raise bad("date_malformed", f"{where}.date")
        if when > as_of:
            raise bad("date_after_as_of", f"{where}.date")
        if side == "buy":
            value = _amount(item["amount"], minor, "LEDGER_INVALID", f"{where}.amount")
        else:
            value = _quantity(item["quantity"], "LEDGER_INVALID", f"{where}.quantity")
        entries.append((when, side, value))
    return entries


def _state(raw: Any, plan: Dict[str, Any], as_of: date) -> Dict[str, Any]:
    """The shape of the cycle state, then its consistency rules."""
    path, tp = "cycle_state", plan["tp"]

    def bad(reason: str, key: str) -> Exception:
        return ContractError("CYCLE_STATE_INVALID", reason, f"{path}.{key}")

    _keys(raw, STATE, STATE, "CYCLE_STATE_INVALID", path)
    state = {}
    for key, kind in STATE.items():
        value = raw[key]
        if kind == "integer" and not isinstance(value, int):
            raise bad("not_an_integer", key)
        if key == "round_epoch" and value < 0:
            raise bad("negative_integer", key)
        if key == "phase" and value not in ("idle", "selling", "buying_back", "done"):
            raise bad("unknown_phase", key)
        if kind == "string?" and value is not None:
            value = parse_date(value)
            if value is None:
                raise bad("date_malformed", key)
        if key == "reference_holding" and value is not None:
            value = _quantity(value, "CYCLE_STATE_INVALID", f"{path}.{key}")
        if key in ("buyback_total", "buyback_waiting"):
            value = _amount(
                value, plan["minor"], "CYCLE_STATE_INVALID", f"{path}.{key}"
            )
        state[key] = value
    if state["round_epoch"] > models.epoch(as_of):
        raise bad("epoch_after_as_of", "round_epoch")
    phase, sold, last = state["phase"], state["sales_done"], state["last_sale_date"]
    total, waiting = state["buyback_total"], state["buyback_waiting"]
    if phase == "idle":
        empty = {"reference_holding": None, "sales_done": 0, "last_sale_date": None}
        empty.update(buyback_total=0, buyback_waiting=0, buybacks_done=0)
        for key, value in empty.items():
            if state[key] != value:
                raise bad("idle_not_empty", key)
    if phase in ("selling", "buying_back"):
        held = state["reference_holding"]
        if held is None or not held > models.ZERO:
            raise bad("reference_holding_not_positive", "reference_holding")
        if sold < 1:
            raise bad(
                (
                    "selling_without_sale"
                    if phase == "selling"
                    else "buyback_without_sale"
                ),
                "sales_done",
            )
        if phase == "selling" and sold >= tp["parts"]:
            raise bad("sales_not_below_parts", "sales_done")
        if last is None:
            raise bad("last_sale_date_missing", "last_sale_date")
        if last > as_of:
            raise bad("last_sale_after_as_of", "last_sale_date")
    if phase == "selling":
        if state["buybacks_done"] != 0:
            raise bad("buybacks_in_selling", "buybacks_done")
        if waiting != total:
            raise bad("waiting_not_equal_total", "buyback_waiting")
        rest = models.CTX.multiply(models.dec(tp["parts"] - sold), plan["base"])
        if not models.CTX.add(total, rest) < LIMIT:
            raise bad("buyback_total_too_large", "buyback_total")
    if phase == "buying_back":
        if not models.ZERO < waiting <= total:
            raise bad("waiting_out_of_range", "buyback_waiting")
        if state["buybacks_done"] < 0:
            raise bad("negative_integer", "buybacks_done")
    if phase == "done" and not waiting.is_zero():
        raise bad("done_with_waiting", "buyback_waiting")
    return state


def _history(req: Dict[str, Any], action: str, schedule: Optional[List[Any]]) -> None:
    """Rows 11 to 13: gaps, staleness and the length or coverage of the closes."""
    prices = req["prices"]
    largest = 14 if action == "backtest" else 1
    reason = "gap_over_14_days" if action == "backtest" else "missing_day"
    for index in range(1, len(prices)):
        if (prices[index][0] - prices[index - 1][0]).days > largest:
            raise ContractError("PRICE_GAP", reason, f"prices[{index}].date")
    if action == "backtest":
        if not prices or prices[0][0] > req["start"] or prices[-1][0] < req["end"]:
            raise ContractError("INSUFFICIENT_HISTORY", "range_not_covered", "prices")
        if schedule is not None and req["start"] < schedule[0]["cutoff"]:
            raise ContractError(
                "INSUFFICIENT_HISTORY", "start_before_first_cutoff", "start"
            )
        return
    if prices and (req["as_of"] - prices[-1][0]).days > models.STALENESS_DAYS:
        path = f"prices[{len(prices) - 1}].date"
        raise ContractError("STALE_PRICE_DATA", "last_close_too_old", path)
    if len(prices) < models.MIN_HISTORY:
        raise ContractError("INSUFFICIENT_HISTORY", "fewer_than_min_history", "prices")


def approval(raw: Dict[str, Any], minor: int) -> Dict[str, Any]:
    """The shape of the approval record (the first part of row 14)."""
    path, code = "approval", "APPROVAL_INCOMPLETE"
    needed = ("decision", "approval_ref", "approved_proposal_digest")
    _keys(raw, APPROVAL, needed, code, path)
    if raw["decision"] not in ("approve", "reject"):
        raise ContractError(code, "unknown_decision", "approval.decision")
    for key, name, reason in (
        ("approval_ref", "reference", "reference_malformed"),
        ("approved_proposal_digest", "digest", "digest_malformed"),
    ):
        if not PATTERNS[name].fullmatch(raw[key]):
            raise ContractError(code, reason, f"approval.{key}")
    if "user_amount" in raw:
        _amount(raw["user_amount"], minor, code, "approval.user_amount")
    if "user_quantity" in raw:
        _quantity(raw["user_quantity"], code, "approval.user_quantity")
    return dict(raw)


def _entries(name: str) -> List[Dict[str, Any]]:
    entries = []
    for entry in models.SCHEDULES[name]:
        entry = dict(entry, cutoff=models.day(entry["cutoff"]))
        entries.append(dict(entry, valid_until=models.day(entry["valid_until"])))
    return entries


def validate(params: Any) -> Dict[str, Any]:
    """Every row of the registry that comes before the proposal, in order."""
    req = _row_one(params)
    action = req["action"]
    req["model_id"] = params.get("model_id", "log_trend_v1")
    if req["model_id"] not in models.MODELS:
        raise ContractError("UNKNOWN_MODEL", "model_not_shipped", "model_id")
    model = req["model"] = models.MODELS[req["model_id"]]
    schedule = None
    if "model_schedule" in params:
        if params["model_schedule"] not in models.SCHEDULES:
            raise ContractError(
                "UNKNOWN_MODEL", "schedule_not_shipped", "model_schedule"
            )
        schedule = _entries(params["model_schedule"])
    req.update(schedule=schedule, schedule_name=params.get("model_schedule"))
    if action == "describe_model":
        return req
    if params["asset"] != model["asset"]:
        raise ContractError("UNSUPPORTED_ASSET", "asset_not_in_model", "asset")
    end, path = (req["end"], "end") if action == "backtest" else (req["as_of"], "as_of")
    expiry = models.day(model["valid_until"])
    if schedule is not None:
        used = [entry for entry in schedule if entry["cutoff"] <= end]
        expiry = used[-1]["valid_until"] if used else None
    if expiry is not None and end >= expiry:
        raise ContractError("MODEL_EXPIRED", "on_or_after_valid_until", path)
    plan = req["plan"] = _plan(params["plan"], action)
    if action != "backtest":
        holdings = params.get("holdings")
        if holdings is not None:
            holdings = _quantity(holdings, "HOLDINGS_INVALID", "holdings")
        if holdings is None and plan["type"] == "cycle_take_profit":
            raise ContractError(
                "HOLDINGS_INVALID", "missing_for_cycle_plan", "holdings"
            )
        core = plan.get("rules", {}).get("min_holding")
        if holdings is not None and core is not None and core > holdings:
            raise ContractError(
                "HOLDINGS_INVALID", "min_holding_above_holdings", "holdings"
            )
        req["holdings"] = holdings
        if plan["type"] == "band_table":
            req["ledger"] = _ledger(
                params.get("ledger", []), plan["minor"], req["as_of"]
            )
        elif "cycle_state" not in params:
            raise ContractError(
                "CYCLE_STATE_INVALID", "missing_for_cycle_plan", "cycle_state"
            )
        else:
            req["state"] = _state(params["cycle_state"], plan, req["as_of"])
    _history(req, action, schedule)
    if action == "confirm":
        req["approval"] = approval(params["approval"], plan["minor"])
    return req
