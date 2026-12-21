"""Builds a sales quote from an opportunity's cost lines and the vendor's written confirmation of \
prices, dates and terms, with its status, a correction notice and an account log entry."""

import re
from datetime import date
from datetime import timedelta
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
            "enum": ["build_quote"],
            "description": "The action to run; the only value is build_quote.",
        },
        "opportunity_ref": {
            "type": "string",
            "description": "The reference of the opportunity; the quote reference is built from it.",
        },
        "account_ref": {
            "type": "string",
            "description": "The reference of the customer account the quote is logged against.",
        },
        "currency": {
            "type": "string",
            "description": (
                "The currency of every amount of the cost sheet, the confirmation and the "
                "quote; the earlier quote carries its own."
            ),
        },
        "price_list_version": {
            "type": "string",
            "description": (
                "The version label of the price list the cost lines come from, returned "
                "on the quote."
            ),
        },
        "issue_date": {
            "type": "string",
            "description": (
                "The issue date of the quote, as YYYY-MM-DD; the validity window starts "
                "on it."
            ),
        },
        "validity_days": {
            "type": "integer",
            "description": (
                "The length of the validity window in calendar days, a JSON integer from "
                "1 to 365."
            ),
        },
        "commission_percent": {
            "type": "string",
            "description": "The commission percentage applied to the quote total, at most 100.",
        },
        "floor_thresholds": {
            "type": "object",
            "description": "The two floors, minimum_margin_percent and minimum_commission_percent.",
        },
        "cost_sheet": {
            "type": "object",
            "description": (
                "The cost sheet, an object whose lines (1 to 200) give line_id, sku, "
                "description, quantity and unit_cost; the quote keeps their order."
            ),
        },
        "vendor_confirmation": {
            "type": "object",
            "description": (
                "The vendor's written confirmation: confirmation_ref, written, "
                "valid_until, lines of line_id, unit_price and fulfillment_date, "
                "credit_terms and conditions."
            ),
        },
        "operator_approval": {
            "type": "object",
            "description": (
                "The operator's recorded decision: decision (approved, rejected or "
                "pending), approver_ref and floor_override."
            ),
        },
        "prior_quote": {
            "type": "object",
            "description": (
                "Optional: the earlier quote for the same opportunity, with revision, "
                "accepted, currency, price_list_version, lines, credit_terms and "
                "conditions."
            ),
        },
    },
    "required": ["action"],
    "additionalProperties": False,
}
MANIFEST = {
    "name": "finance/confirmed_terms_quote_builder",
    "version": "0.1.0",
    "parameters": PARAMETERS,
}


_REFERENCE = re.compile(r"[A-Z0-9][A-Z0-9-]{2,31}", re.ASCII)
_IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,39}", re.ASCII)
_VERSION = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,31}", re.ASCII)
_CURRENCY = re.compile(r"[A-Z]{3}", re.ASCII)
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", re.ASCII)
_QUANTITY = re.compile(r"(0|[1-9][0-9]{0,6})(\.[0-9]{1,3})?", re.ASCII)
_UNIT = re.compile(r"(0|[1-9][0-9]{0,11})(\.[0-9]{1,4})?", re.ASCII)
_PERCENT = re.compile(r"(0|[1-9][0-9]{0,2})(\.[0-9]{1,4})?", re.ASCII)
_MARGIN_FLOOR = re.compile(r"(0|[1-9][0-9]{0,2})(\.[0-9]{1,2})?", re.ASCII)
_ZERO = Decimal("0")
_HUNDRED = Decimal("100")
_CENTS = Decimal("0.01")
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


def _path(parent, name):
    return "%s.%s" % (parent, name) if parent else name


def _field(obj, name, kind, parent=""):
    path = _path(parent, name)
    if name not in obj:
        _fail("INVALID_REQUEST", "missing_field", path)
    value = obj[name]
    if type(value) is not kind:
        _fail("INVALID_REQUEST", "wrong_type", path)
    return value


def _text(obj, name, parent="", pattern=None, choices=None):
    value = _field(obj, name, str, parent)
    if (pattern is not None and not pattern.fullmatch(value)) or (
        choices is not None and value not in choices
    ):
        _fail("INVALID_REQUEST", "invalid_value", _path(parent, name))
    return value


def _bounded_integer(obj, name, low, high, path=""):
    number = _field(obj, name, int, path)
    if not low <= number <= high:
        _fail("INVALID_REQUEST", "integer_out_of_bounds", _path(path, name))


def _array(obj, name, low, high, path):
    items = _field(obj, name, list, path)
    if not low <= len(items) <= high:
        _fail("INVALID_REQUEST", "count_out_of_bounds", _path(path, name))
    return items


def _one_line(text, limit, path):
    if not isinstance(text, str):
        _fail("INVALID_REQUEST", "wrong_type", path)
    if not 1 <= len(text) <= limit or not text.strip(" "):
        _fail("INVALID_REQUEST", "invalid_value", path)
    for char in text:
        code = ord(char)
        if code <= 0x1F or 0x7F <= code <= 0x9F or 0xD800 <= code <= 0xDFFF:
            _fail("INVALID_REQUEST", "invalid_value", path)


def _check_terms(record, parent):
    path = parent + ".credit_terms"
    terms = _field(record, "credit_terms", dict, parent)
    _object(terms, {"payment_due_days", "deposit_percent"}, path)
    _bounded_integer(terms, "payment_due_days", 0, 365, path)
    _text(terms, "deposit_percent", path)
    for index, condition in enumerate(_array(record, "conditions", 0, 20, parent)):
        _one_line(condition, 300, "%s.conditions[%d]" % (parent, index))


def _check_cost_sheet(params):
    path = "cost_sheet"
    sheet = _field(params, path, dict)
    _object(sheet, {"lines"}, path)
    for index, line in enumerate(_array(sheet, "lines", 1, 200, path)):
        line_path = "cost_sheet.lines[%d]" % index
        _object(
            line, {"line_id", "sku", "description", "quantity", "unit_cost"}, line_path
        )
        _text(line, "line_id", line_path, _IDENTIFIER)
        _text(line, "sku", line_path, _IDENTIFIER)
        description = _text(line, "description", line_path)
        _one_line(description, 200, line_path + ".description")
        _text(line, "quantity", line_path)
        _text(line, "unit_cost", line_path)


def _check_confirmation_shape(params):
    path = "vendor_confirmation"
    vendor = _field(params, path, dict)
    _object(
        vendor,
        {
            "confirmation_ref",
            "written",
            "valid_until",
            "lines",
            "credit_terms",
            "conditions",
        },
        path,
    )
    _text(vendor, "confirmation_ref", path, _REFERENCE)
    _field(vendor, "written", bool, path)
    _text(vendor, "valid_until", path)
    for index, line in enumerate(_array(vendor, "lines", 1, 200, path)):
        line_path = "vendor_confirmation.lines[%d]" % index
        _object(line, {"line_id", "unit_price", "fulfillment_date"}, line_path)
        _text(line, "line_id", line_path, _IDENTIFIER)
        _text(line, "unit_price", line_path)
        _text(line, "fulfillment_date", line_path)
    _check_terms(vendor, path)


def _check_approval(params):
    path = "operator_approval"
    approval = _field(params, path, dict)
    _object(approval, {"decision", "approver_ref", "floor_override"}, path)
    decision = _text(
        approval, "decision", path, choices=("approved", "rejected", "pending")
    )
    if decision == "pending":
        if "approver_ref" in approval:
            _fail("INVALID_REQUEST", "not_allowed", "operator_approval.approver_ref")
    else:
        _text(approval, "approver_ref", path, _REFERENCE)
    if _field(approval, "floor_override", bool, path) and decision != "approved":
        _fail("INVALID_REQUEST", "not_allowed", "operator_approval.floor_override")


def _check_prior_shape(params):
    path = "prior_quote"
    if path not in params:
        return
    prior = _field(params, path, dict)
    _object(
        prior,
        {
            "revision",
            "accepted",
            "currency",
            "price_list_version",
            "lines",
            "credit_terms",
            "conditions",
        },
        path,
    )
    _bounded_integer(prior, "revision", 1, 998, path)
    _field(prior, "accepted", bool, path)
    _text(prior, "currency", path, _CURRENCY)
    _text(prior, "price_list_version", path, _VERSION)
    for index, line in enumerate(_array(prior, "lines", 1, 200, path)):
        line_path = "prior_quote.lines[%d]" % index
        _object(
            line, {"line_id", "quantity", "unit_price", "fulfillment_date"}, line_path
        )
        _text(line, "line_id", line_path, _IDENTIFIER)
        _text(line, "quantity", line_path)
        _text(line, "unit_price", line_path)
        _text(line, "fulfillment_date", line_path)
    _check_terms(prior, path)


def _check_request(params):
    if not isinstance(params, dict):
        _fail("INVALID_REQUEST", "wrong_type")
    _text(params, "action", choices=("build_quote",))
    _object(params, PARAMETERS["properties"].keys(), "")
    _text(params, "opportunity_ref", pattern=_REFERENCE)
    _text(params, "account_ref", pattern=_REFERENCE)
    _text(params, "currency", pattern=_CURRENCY)
    _text(params, "price_list_version", pattern=_VERSION)
    _text(params, "issue_date")
    _bounded_integer(params, "validity_days", 1, 365)
    _text(params, "commission_percent")
    floors = _field(params, "floor_thresholds", dict)
    _object(
        floors,
        {"minimum_margin_percent", "minimum_commission_percent"},
        "floor_thresholds",
    )
    _text(floors, "minimum_margin_percent", "floor_thresholds")
    _text(floors, "minimum_commission_percent", "floor_thresholds")
    _check_cost_sheet(params)
    _check_confirmation_shape(params)
    _check_approval(params)
    _check_prior_shape(params)


def _date(value, path):
    if not _DATE.fullmatch(value):
        _fail("INVALID_DATE", "invalid_date", path)
    year, month, day = value.split("-")
    try:
        return date(int(year), int(month), int(day))
    except ValueError:
        _fail("INVALID_DATE", "invalid_date", path)


def _line_dates(lines, parent):
    return {
        line["line_id"]: _date(
            line["fulfillment_date"], "%s.lines[%d].fulfillment_date" % (parent, index)
        )
        for index, line in enumerate(lines)
    }


def _check_dates(params, vendor, prior):
    issue = _date(params["issue_date"], "issue_date")
    end = _date(vendor["valid_until"], "vendor_confirmation.valid_until")
    confirmed_dates = _line_dates(vendor["lines"], "vendor_confirmation")
    prior_dates = {} if prior is None else _line_dates(prior["lines"], "prior_quote")
    try:
        valid_until = issue + timedelta(days=params["validity_days"])
    except OverflowError:
        _fail("INVALID_DATE", "beyond_last_date", "validity_days")
    return issue, end, valid_until, confirmed_dates, prior_dates


def _amount(ctx, value, pattern, path, *, positive=False, maximum=None):
    if not pattern.fullmatch(value):
        _fail("INVALID_AMOUNT", "invalid_amount", path)
    number = Decimal(value)
    if positive and ctx.compare(number, _ZERO).is_zero():
        _fail("INVALID_AMOUNT", "not_above_zero", path)
    if maximum is not None and ctx.compare(maximum, number).is_signed():
        _fail("INVALID_AMOUNT", "above_limit", path)


def _check_amounts(ctx, params, costs, vendor, prior):
    _amount(
        ctx,
        params["commission_percent"],
        _PERCENT,
        "commission_percent",
        maximum=_HUNDRED,
    )
    floors = params["floor_thresholds"]
    _amount(
        ctx,
        floors["minimum_margin_percent"],
        _MARGIN_FLOOR,
        "floor_thresholds.minimum_margin_percent",
        maximum=_HUNDRED,
    )
    _amount(
        ctx,
        floors["minimum_commission_percent"],
        _PERCENT,
        "floor_thresholds.minimum_commission_percent",
        maximum=_HUNDRED,
    )
    for index, line in enumerate(costs):
        path = "cost_sheet.lines[%d]" % index
        _amount(ctx, line["quantity"], _QUANTITY, path + ".quantity", positive=True)
        _amount(ctx, line["unit_cost"], _UNIT, path + ".unit_cost")
    for index, line in enumerate(vendor["lines"]):
        _amount(
            ctx,
            line["unit_price"],
            _UNIT,
            "vendor_confirmation.lines[%d].unit_price" % index,
        )
    _amount(
        ctx,
        vendor["credit_terms"]["deposit_percent"],
        _PERCENT,
        "vendor_confirmation.credit_terms.deposit_percent",
        maximum=_HUNDRED,
    )
    if prior is not None:
        for index, line in enumerate(prior["lines"]):
            path = "prior_quote.lines[%d]" % index
            _amount(ctx, line["quantity"], _QUANTITY, path + ".quantity", positive=True)
            _amount(ctx, line["unit_price"], _UNIT, path + ".unit_price")
        _amount(
            ctx,
            prior["credit_terms"]["deposit_percent"],
            _PERCENT,
            "prior_quote.credit_terms.deposit_percent",
            maximum=_HUNDRED,
        )


def _distinct(lines, path):
    seen = set()
    for index, line in enumerate(lines):
        line_id = line["line_id"]
        if line_id in seen:
            _fail(
                "DUPLICATE_IDENTIFIER",
                "duplicate_value",
                "%s.lines[%d].line_id" % (path, index),
            )
        seen.add(line_id)


def _check_duplicates(costs, confirmed, prior):
    _distinct(costs, "cost_sheet")
    _distinct(confirmed, "vendor_confirmation")
    if prior is not None:
        _distinct(prior["lines"], "prior_quote")


def _check_written(vendor):
    if not vendor["written"]:
        _fail("CONFIRMATION_NOT_WRITTEN", "not_written", "vendor_confirmation.written")


def _check_confirmed_lines(costs, confirmed):
    by_id = {line["line_id"]: line for line in confirmed}
    for index, line in enumerate(costs):
        if line["line_id"] not in by_id:
            _fail(
                "UNCONFIRMED_LINE",
                "no_confirmed_line",
                "cost_sheet.lines[%d].line_id" % index,
            )
    return by_id


def _check_cost_lines(costs, confirmed):
    identifiers = {line["line_id"] for line in costs}
    for index, line in enumerate(confirmed):
        if line["line_id"] not in identifiers:
            _fail(
                "UNKNOWN_CONFIRMED_LINE",
                "no_cost_line",
                "vendor_confirmation.lines[%d].line_id" % index,
            )


def _check_validity(valid_until, confirmed_until):
    if valid_until > confirmed_until:
        _fail("VALIDITY_BEYOND_CONFIRMATION", "after_confirmation_end", "validity_days")


def _check_prior(prior):
    if prior is not None and prior["accepted"]:
        _fail("PRIOR_QUOTE_ACCEPTED", "prior_accepted", "prior_quote.accepted")


def _check_magnitude(ctx, value, path=None):
    if not ctx.compare(value.copy_abs(), _MAGNITUDE_BOUND).is_signed():
        _fail("VALUE_OUT_OF_RANGE", "magnitude_bound", path)


def _render(ctx, value):
    rounded = ctx.quantize(value, _CENTS)
    return ctx.to_sci_string(rounded.copy_abs() if rounded.is_zero() else rounded)


def _price_lines(ctx, costs, confirmation, dates):
    lines = []
    total = _ZERO
    total_cost = _ZERO
    try:
        for index, cost in enumerate(costs):
            line_id = cost["line_id"]
            path = "cost_sheet.lines[%d]" % index
            confirmed = confirmation[line_id]
            quantity = Decimal(cost["quantity"])
            price = Decimal(confirmed["unit_price"])
            line_total = ctx.quantize(ctx.multiply(quantity, price), _CENTS)
            _check_magnitude(ctx, line_total, path)
            line_cost = ctx.quantize(
                ctx.multiply(quantity, Decimal(cost["unit_cost"])), _CENTS
            )
            _check_magnitude(ctx, line_cost, path)
            total = ctx.add(total, line_total)
            total_cost = ctx.add(total_cost, line_cost)
            lines.append(
                {
                    "line_id": line_id,
                    "sku": cost["sku"],
                    "description": cost["description"],
                    "quantity": cost["quantity"],
                    "unit_price": confirmed["unit_price"],
                    "line_total": _render(ctx, line_total),
                    "fulfillment_date": dates[line_id].isoformat(),
                }
            )
        _check_magnitude(ctx, total)
        _check_magnitude(ctx, total_cost)
    except (InvalidOperation, Overflow):
        _fail("VALUE_OUT_OF_RANGE", "decimal_signal")
    return lines, total, total_cost


def _check_zero(total):
    if total.is_zero():
        _fail("ZERO_TOTAL", "zero_total")


def _status(ctx, approval, floors, margin, commission):
    decision = approval["decision"]
    reasons = []
    if decision == "rejected":
        reasons.append("OPERATOR_REJECTED")
    if decision == "pending":
        reasons.append("APPROVAL_PENDING")
    if not (decision == "approved" and approval["floor_override"]):
        margin_floor = Decimal(floors["minimum_margin_percent"])
        commission_floor = Decimal(floors["minimum_commission_percent"])
        if ctx.compare(margin, margin_floor).is_signed():
            reasons.append("MARGIN_BELOW_FLOOR")
        if ctx.compare(commission, commission_floor).is_signed():
            reasons.append("COMMISSION_BELOW_FLOOR")
    if decision == "rejected":
        return "rejected", reasons
    return ("held" if reasons else "released"), reasons


def _line_changes(ctx, current, prior, dates, prior_dates):
    fields = []
    earlier = {line["line_id"]: line for line in prior}
    identifiers = {line["line_id"] for line in current}
    for line in current:
        line_id = line["line_id"]
        path = "lines[%s]" % line_id
        old = earlier.get(line_id)
        if old is None:
            fields.append(path)
            continue
        for key in ("quantity", "unit_price"):
            if not ctx.compare(Decimal(line[key]), Decimal(old[key])).is_zero():
                fields.append(path + "." + key)
        if dates[line_id] != prior_dates[line_id]:
            fields.append(path + ".fulfillment_date")
    for old in prior:
        if old["line_id"] not in identifiers:
            fields.append("lines[%s]" % old["line_id"])
    return fields


def _correction_notice(ctx, quote, prior, dates, prior_dates):
    if prior is None:
        return {
            "prior_quote_ref": None,
            "prior_superseded": False,
            "changed_fields": [],
        }
    fields = [
        key for key in ("currency", "price_list_version") if quote[key] != prior[key]
    ]
    fields.extend(
        _line_changes(ctx, quote["lines"], prior["lines"], dates, prior_dates)
    )
    terms = quote["credit_terms"]
    old_terms = prior["credit_terms"]
    if terms["payment_due_days"] != old_terms["payment_due_days"]:
        fields.append("credit_terms.payment_due_days")
    if not ctx.compare(
        Decimal(terms["deposit_percent"]), Decimal(old_terms["deposit_percent"])
    ).is_zero():
        fields.append("credit_terms.deposit_percent")
    if quote["conditions"] != prior["conditions"]:
        fields.append("conditions")
    return {
        "prior_quote_ref": "%s-R%d" % (quote["opportunity_ref"], prior["revision"]),
        "prior_superseded": bool(fields),
        "changed_fields": fields,
    }


def _quote(ctx, params, vendor, prior, issue, valid_until, lines, total, cost):
    margin_amount = ctx.subtract(total, cost)
    margin = ctx.quantize(
        ctx.divide(ctx.multiply(margin_amount, _HUNDRED), total), _CENTS
    )
    percentage = Decimal(params["commission_percent"])
    commission = ctx.quantize(
        ctx.divide(ctx.multiply(total, percentage), _HUNDRED), _CENTS
    )
    revision = 1 if prior is None else prior["revision"] + 1
    return (
        {
            "quote_ref": "%s-R%d" % (params["opportunity_ref"], revision),
            "revision": revision,
            "opportunity_ref": params["opportunity_ref"],
            "account_ref": params["account_ref"],
            "currency": params["currency"],
            "price_list_version": params["price_list_version"],
            "confirmation_ref": vendor["confirmation_ref"],
            "issue_date": issue.isoformat(),
            "validity_days": params["validity_days"],
            "valid_until": valid_until.isoformat(),
            "lines": lines,
            "total": _render(ctx, total),
            "total_cost": _render(ctx, cost),
            "margin_amount": _render(ctx, margin_amount),
            "margin_percent": _render(ctx, margin),
            "commission_percent": params["commission_percent"],
            "commission_amount": _render(ctx, commission),
            "credit_terms": dict(vendor["credit_terms"]),
            "conditions": list(vendor["conditions"]),
        },
        margin,
        percentage,
    )


def _log_entry(quote, status, approval):
    return {
        "account_ref": quote["account_ref"],
        "entry_date": quote["issue_date"],
        "event": "quote_" + status,
        "quote_ref": quote["quote_ref"],
        "opportunity_ref": quote["opportunity_ref"],
        "total": quote["total"],
        "currency": quote["currency"],
        "valid_until": quote["valid_until"],
        "approver_ref": approval.get("approver_ref"),
    }


def _build_quote(params):
    _check_request(params)
    vendor = params["vendor_confirmation"]
    prior = params.get("prior_quote")
    costs = params["cost_sheet"]["lines"]
    issue, confirmed_until, valid_until, dates, prior_dates = _check_dates(
        params, vendor, prior
    )
    ctx = _context()
    _check_amounts(ctx, params, costs, vendor, prior)
    _check_duplicates(costs, vendor["lines"], prior)
    _check_written(vendor)
    confirmed = _check_confirmed_lines(costs, vendor["lines"])
    _check_cost_lines(costs, vendor["lines"])
    _check_validity(valid_until, confirmed_until)
    _check_prior(prior)
    lines, total, cost = _price_lines(ctx, costs, confirmed, dates)
    _check_zero(total)
    quote, margin, percentage = _quote(
        ctx, params, vendor, prior, issue, valid_until, lines, total, cost
    )
    approval = params["operator_approval"]
    status, reasons = _status(
        ctx, approval, params["floor_thresholds"], margin, percentage
    )
    return {
        "status": "completed",
        "quote_status": status,
        "blocking_reasons": reasons,
        "quote": quote,
        "correction_notice": _correction_notice(ctx, quote, prior, dates, prior_dates),
        "account_log_entry": _log_entry(quote, status, approval),
    }


class ConfirmedTermsQuoteBuilderSkill(BaseSkill):
    @property
    def manifest(self) -> Dict[str, Any]:
        return MANIFEST

    def execute(self, params: Dict[str, Any]) -> Dict[str, Any]:
        try:
            return _build_quote(params)
        except _ContractError as exc:
            return {
                "status": "error",
                "error": {"code": exc.code, "detail": exc.detail},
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
