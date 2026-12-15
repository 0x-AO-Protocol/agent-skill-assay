"""Builds the cost sheet of a configured service bundle from the price lists and \
jurisdiction settings in the request."""

import re
from datetime import date
from decimal import (
    Context,
    Decimal,
    DivisionByZero,
    InvalidOperation,
    Overflow,
    ROUND_HALF_UP,
)
from typing import Any, Dict

from skill_assay.core.base_skill import BaseSkill

PARAMETERS = {
    "type": "object",
    "properties": {
        "action": {
            "type": "string",
            "enum": ["build_cost_sheet"],
            "description": "The action to run; the only value is build_cost_sheet.",
        },
        "request_date": {
            "type": "string",
            "description": (
                "The date the sheet is priced for, as YYYY-MM-DD; the price list in force "
                "on this date applies."
            ),
        },
        "jurisdiction_code": {
            "type": "string",
            "description": "The two-letter code of the jurisdiction whose setting applies.",
        },
        "configuration": {
            "type": "array",
            "description": (
                "The configured items, 1 to 200 objects of sku and quantity; the sheet "
                "keeps this order."
            ),
        },
        "price_lists": {
            "type": "array",
            "description": (
                "The candidate price lists, 1 to 50 objects of version_label, "
                "effective_from, currency and lines."
            ),
        },
        "jurisdiction_rules": {
            "type": "array",
            "description": (
                "The jurisdiction settings, 1 to 100 objects of jurisdiction_code, "
                "currency, exchange_factor, tax_percent and tax_mode."
            ),
        },
        "thresholds": {
            "type": "object",
            "description": (
                "The two floors, minimum_net_amount and minimum_margin_percent, compared "
                "with the sheet."
            ),
        },
    },
    "required": ["action"],
    "additionalProperties": False,
}
MANIFEST = {
    "name": "finance/service_configuration_cost_sheet",
    "version": "0.1.0",
    "parameters": PARAMETERS,
}


_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", re.ASCII)
_IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,39}", re.ASCII)
_VERSION = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,31}", re.ASCII)
_JURISDICTION = re.compile(r"[A-Z]{2}", re.ASCII)
_CURRENCY = re.compile(r"[A-Z]{3}", re.ASCII)
_QUANTITY = re.compile(r"(0|[1-9][0-9]{0,6})(\.[0-9]{1,3})?", re.ASCII)
_UNIT = re.compile(r"(0|[1-9][0-9]{0,11})(\.[0-9]{1,4})?", re.ASCII)
_MONEY = re.compile(r"(0|[1-9][0-9]{0,11})(\.[0-9]{1,2})?", re.ASCII)
_FACTOR = re.compile(r"(0|[1-9][0-9]{0,5})(\.[0-9]{1,8})?", re.ASCII)
_TAX_RATE = re.compile(r"(0|[1-9][0-9]{0,2})(\.[0-9]{1,4})?", re.ASCII)
_MARGIN_FLOOR = re.compile(r"(0|[1-9][0-9]{0,2})(\.[0-9]{1,2})?", re.ASCII)
_ZERO = Decimal("0")
_ONE = Decimal("1")
_HUNDRED = Decimal("100")
_CENTS = Decimal("0.01")
_UNIT_PLACES = Decimal("0.0001")
_MAGNITUDE_BOUND = Decimal("1E+15")


class _ContractError(Exception):
    def __init__(self, code, detail):
        self.code = code
        self.detail = detail


def _fail(code, reason, path=None):
    detail = {"reason": reason}
    if path is not None:
        detail["path"] = path
    raise _ContractError(code, detail)


def _context():
    return Context(
        prec=60,
        rounding=ROUND_HALF_UP,
        Emin=-999999,
        Emax=999999,
        capitals=1,
        clamp=0,
        flags=[],
        traps=[InvalidOperation, DivisionByZero, Overflow],
    )


def _object(value, keys, path):
    if not isinstance(value, dict):
        _fail("INVALID_REQUEST", "wrong_type", path or None)
    if value.keys() - keys:
        _fail("INVALID_REQUEST", "unknown_field", path or None)


def _field(obj, name, kind, path=""):
    field_path = "%s.%s" % (path, name) if path else name
    if name not in obj:
        _fail("INVALID_REQUEST", "missing_field", field_path)
    value = obj[name]
    if not isinstance(value, kind):
        _fail("INVALID_REQUEST", "wrong_type", field_path)
    return value


def _text(obj, name, path="", pattern=None, allowed=None):
    value = _field(obj, name, str, path)
    if (pattern is not None and not pattern.fullmatch(value)) or (
        allowed is not None and value not in allowed
    ):
        field_path = "%s.%s" % (path, name) if path else name
        _fail("INVALID_REQUEST", "invalid_value", field_path)


def _array(obj, name, maximum, path=""):
    items = _field(obj, name, list, path)
    if not 1 <= len(items) <= maximum:
        field_path = "%s.%s" % (path, name) if path else name
        _fail("INVALID_REQUEST", "count_out_of_bounds", field_path)
    return items


def _check_request(params):
    if not isinstance(params, dict):
        _fail("INVALID_REQUEST", "wrong_type")
    _text(params, "action", allowed=("build_cost_sheet",))
    _object(params, PARAMETERS["properties"].keys(), "")
    _text(params, "request_date")
    _text(params, "jurisdiction_code", pattern=_JURISDICTION)

    for index, item in enumerate(_array(params, "configuration", 200)):
        path = "configuration[%d]" % index
        _object(item, {"sku", "quantity"}, path)
        _text(item, "sku", path, _IDENTIFIER)
        _text(item, "quantity", path)

    for index, listing in enumerate(_array(params, "price_lists", 50)):
        path = "price_lists[%d]" % index
        _object(listing, {"version_label", "effective_from", "currency", "lines"}, path)
        _text(listing, "version_label", path, _VERSION)
        _text(listing, "effective_from", path)
        _text(listing, "currency", path, _CURRENCY)
        for line_index, line in enumerate(_array(listing, "lines", 500, path)):
            line_path = "%s.lines[%d]" % (path, line_index)
            _object(line, {"line_id", "sku", "unit_price", "unit_cost"}, line_path)
            _text(line, "line_id", line_path, _IDENTIFIER)
            _text(line, "sku", line_path, _IDENTIFIER)
            _text(line, "unit_price", line_path)
            _text(line, "unit_cost", line_path)

    for index, rule in enumerate(_array(params, "jurisdiction_rules", 100)):
        path = "jurisdiction_rules[%d]" % index
        _object(
            rule,
            {
                "jurisdiction_code",
                "currency",
                "exchange_factor",
                "tax_percent",
                "tax_mode",
            },
            path,
        )
        _text(rule, "jurisdiction_code", path, _JURISDICTION)
        _text(rule, "currency", path, _CURRENCY)
        _text(rule, "exchange_factor", path)
        _text(rule, "tax_percent", path)
        _text(rule, "tax_mode", path, allowed=("exclusive", "inclusive"))

    thresholds = _field(params, "thresholds", dict)
    _object(thresholds, {"minimum_net_amount", "minimum_margin_percent"}, "thresholds")
    _text(thresholds, "minimum_net_amount", "thresholds")
    _text(thresholds, "minimum_margin_percent", "thresholds")


def _date(value, path):
    if not _DATE.fullmatch(value):
        _fail("INVALID_DATE", "invalid_date", path)
    year, month, day = value.split("-")
    try:
        return date(int(year), int(month), int(day))
    except ValueError:
        _fail("INVALID_DATE", "invalid_date", path)


def _check_dates(params):
    request_date = _date(params["request_date"], "request_date")
    dates = [
        _date(listing["effective_from"], "price_lists[%d].effective_from" % index)
        for index, listing in enumerate(params["price_lists"])
    ]
    return request_date, dates


def _amount(ctx, value, pattern, path, *, positive=False, maximum=None):
    if not pattern.fullmatch(value):
        _fail("INVALID_AMOUNT", "invalid_amount", path)
    number = Decimal(value)
    if positive and ctx.compare(number, _ZERO).is_zero():
        _fail("INVALID_AMOUNT", "not_above_zero", path)
    if maximum is not None and ctx.compare(maximum, number).is_signed():
        _fail("INVALID_AMOUNT", "above_limit", path)


def _check_amounts(params, ctx):
    for index, item in enumerate(params["configuration"]):
        _amount(
            ctx,
            item["quantity"],
            _QUANTITY,
            "configuration[%d].quantity" % index,
            positive=True,
        )
    for index, listing in enumerate(params["price_lists"]):
        for line_index, line in enumerate(listing["lines"]):
            path = "price_lists[%d].lines[%d]" % (index, line_index)
            _amount(ctx, line["unit_price"], _UNIT, path + ".unit_price")
            _amount(ctx, line["unit_cost"], _UNIT, path + ".unit_cost")
    for index, rule in enumerate(params["jurisdiction_rules"]):
        path = "jurisdiction_rules[%d]" % index
        _amount(
            ctx,
            rule["exchange_factor"],
            _FACTOR,
            path + ".exchange_factor",
            positive=True,
        )
        _amount(
            ctx, rule["tax_percent"], _TAX_RATE, path + ".tax_percent", maximum=_HUNDRED
        )
    thresholds = params["thresholds"]
    _amount(
        ctx, thresholds["minimum_net_amount"], _MONEY, "thresholds.minimum_net_amount"
    )
    _amount(
        ctx,
        thresholds["minimum_margin_percent"],
        _MARGIN_FLOOR,
        "thresholds.minimum_margin_percent",
        maximum=_HUNDRED,
    )


def _distinct(items, key, path):
    seen = set()
    for index, item in enumerate(items):
        value = item[key]
        if value in seen:
            _fail(
                "DUPLICATE_IDENTIFIER",
                "duplicate_value",
                "%s[%d].%s" % (path, index, key),
            )
        seen.add(value)


def _check_duplicates(params):
    _distinct(params["configuration"], "sku", "configuration")
    _distinct(params["price_lists"], "version_label", "price_lists")
    for index, listing in enumerate(params["price_lists"]):
        path = "price_lists[%d].lines" % index
        _distinct(listing["lines"], "line_id", path)
        _distinct(listing["lines"], "sku", path)
    _distinct(params["jurisdiction_rules"], "jurisdiction_code", "jurisdiction_rules")


def _check_effective_dates(dates):
    seen = set()
    for index, effective in enumerate(dates):
        if effective in seen:
            _fail(
                "AMBIGUOUS_PRICE_LIST",
                "shared_effective_date",
                "price_lists[%d].effective_from" % index,
            )
        seen.add(effective)


def _check_jurisdiction(params):
    for index, rule in enumerate(params["jurisdiction_rules"]):
        if rule["jurisdiction_code"] == params["jurisdiction_code"]:
            return index, rule
    _fail("JURISDICTION_NOT_CONFIGURED", "no_setting", "jurisdiction_code")


def _check_list(params, request_date, dates):
    newest = None
    selected = None
    for listing, effective in zip(params["price_lists"], dates, strict=True):
        if effective <= request_date and (newest is None or effective > newest):
            newest = effective
            selected = listing
    if newest is None:
        _fail("NO_PRICE_LIST_IN_FORCE", "no_list_in_force", "request_date")
    return selected, newest


def _check_factor(ctx, listing, setting, setting_index):
    factor = Decimal(setting["exchange_factor"])
    if (
        listing["currency"] == setting["currency"]
        and not ctx.compare(factor, _ONE).is_zero()
    ):
        _fail(
            "EXCHANGE_FACTOR_MISMATCH",
            "factor_not_one",
            "jurisdiction_rules[%d].exchange_factor" % setting_index,
        )
    return factor


def _check_lines(configuration, listing):
    lines = {line["sku"]: line for line in listing["lines"]}
    selected = []
    for index, item in enumerate(configuration):
        sku = item["sku"]
        if sku not in lines:
            _fail("PRICE_LINE_MISSING", "no_line", "configuration[%d].sku" % index)
        selected.append(lines[sku])
    return selected


def _check_magnitude(ctx, value, path=None):
    if not ctx.compare(value.copy_abs(), _MAGNITUDE_BOUND).is_signed():
        _fail("VALUE_OUT_OF_RANGE", "magnitude_bound", path)


def _render(ctx, value, places=_CENTS):
    rounded = ctx.quantize(value, places)
    if rounded.is_zero():
        rounded = rounded.copy_abs()
    return ctx.to_sci_string(rounded)


def _components(ctx, configuration, lines, factor):
    components = []
    price_sum = _ZERO
    cost_sum = _ZERO
    for index, (item, line) in enumerate(zip(configuration, lines, strict=True)):
        path = "configuration[%d]" % index
        quantity = Decimal(item["quantity"])
        converted_price = ctx.multiply(Decimal(line["unit_price"]), factor)
        unit_price = ctx.quantize(converted_price, _UNIT_PLACES)
        _check_magnitude(ctx, unit_price, path)
        extended_price = ctx.quantize(ctx.multiply(quantity, converted_price), _CENTS)
        _check_magnitude(ctx, extended_price, path)
        converted_cost = ctx.multiply(Decimal(line["unit_cost"]), factor)
        extended_cost = ctx.quantize(ctx.multiply(quantity, converted_cost), _CENTS)
        _check_magnitude(ctx, extended_cost, path)
        price_sum = ctx.add(price_sum, extended_price)
        cost_sum = ctx.add(cost_sum, extended_cost)
        components.append(
            {
                "line_id": line["line_id"],
                "sku": item["sku"],
                "quantity": item["quantity"],
                "unit_price": _render(ctx, unit_price, _UNIT_PLACES),
                "extended_price": _render(ctx, extended_price),
                "extended_cost": _render(ctx, extended_cost),
            }
        )
    return components, price_sum, cost_sum


def _totals(ctx, prices, costs, mode, tax_rate):
    numerator = ctx.multiply(prices, tax_rate)
    if mode == "exclusive":
        net = prices
        tax = ctx.quantize(ctx.divide(numerator, _HUNDRED), _CENTS)
        gross = ctx.add(net, tax)
    else:
        gross = prices
        denominator = ctx.add(_HUNDRED, tax_rate)
        tax = ctx.quantize(ctx.divide(numerator, denominator), _CENTS)
        net = ctx.subtract(gross, tax)
    _check_magnitude(ctx, net)
    _check_magnitude(ctx, tax)
    _check_magnitude(ctx, gross)
    _check_magnitude(ctx, costs)
    return net, tax, gross


def _margin(ctx, net, costs):
    if net.is_zero():
        return None
    difference = ctx.subtract(net, costs)
    numerator = ctx.multiply(difference, _HUNDRED)
    return ctx.quantize(ctx.divide(numerator, net), _CENTS)


def _flags(ctx, net, margin, thresholds):
    flags = []
    net_floor = Decimal(thresholds["minimum_net_amount"])
    margin_floor = Decimal(thresholds["minimum_margin_percent"])
    if ctx.compare(net, net_floor).is_signed():
        flags.append(
            {
                "code": "NET_BELOW_FLOOR",
                "value": _render(ctx, net),
                "threshold": _render(ctx, net_floor),
            }
        )
    if margin is None:
        flags.append(
            {
                "code": "MARGIN_NOT_COMPUTABLE",
                "value": None,
                "threshold": _render(ctx, margin_floor),
            }
        )
    elif ctx.compare(margin, margin_floor).is_signed():
        flags.append(
            {
                "code": "MARGIN_BELOW_FLOOR",
                "value": _render(ctx, margin),
                "threshold": _render(ctx, margin_floor),
            }
        )
    return flags


def _price_sheet(ctx, params, listing, effective, setting, factor, lines):
    components, prices, costs = _components(ctx, params["configuration"], lines, factor)
    mode = setting["tax_mode"]
    net, tax, gross = _totals(ctx, prices, costs, mode, Decimal(setting["tax_percent"]))
    margin = _margin(ctx, net, costs)
    return {
        "status": "completed",
        "price_list_version": listing["version_label"],
        "price_list_effective_from": effective.isoformat(),
        "currency": setting["currency"],
        "tax_mode": mode,
        "components": components,
        "net_total": _render(ctx, net),
        "tax_amount": _render(ctx, tax),
        "gross_total": _render(ctx, gross),
        "total_cost": _render(ctx, costs),
        "margin_percent": None if margin is None else _render(ctx, margin),
        "flags": _flags(ctx, net, margin, params["thresholds"]),
    }


def _build_cost_sheet(params):
    _check_request(params)
    requested, dates = _check_dates(params)
    ctx = _context()
    _check_amounts(params, ctx)
    _check_duplicates(params)
    _check_effective_dates(dates)
    setting_index, setting = _check_jurisdiction(params)
    listing, effective = _check_list(params, requested, dates)
    factor = _check_factor(ctx, listing, setting, setting_index)
    lines = _check_lines(params["configuration"], listing)
    return _price_sheet(ctx, params, listing, effective, setting, factor, lines)


class ServiceConfigurationCostSheetSkill(BaseSkill):
    @property
    def manifest(self) -> Dict[str, Any]:
        return MANIFEST

    def execute(self, params: Dict[str, Any]) -> Dict[str, Any]:
        try:
            return _build_cost_sheet(params)
        except _ContractError as exc:
            return {
                "status": "error",
                "error": {"code": exc.code, "detail": exc.detail},
            }
        except (InvalidOperation, DivisionByZero, Overflow):
            return {
                "status": "error",
                "error": {
                    "code": "VALUE_OUT_OF_RANGE",
                    "detail": {"reason": "decimal_signal"},
                },
            }
        except Exception as exc:
            return {
                "status": "error",
                "error": {
                    "code": "INTERNAL_ERROR",
                    "detail": {
                        "reason": "internal_error",
                        "exception": type(exc).__name__,
                    },
                },
            }
