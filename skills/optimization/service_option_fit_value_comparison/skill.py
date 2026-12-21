"""Compares two or more service options against a customer's requirements and returns \
each option's fit, value and overall scores, margin mark and rank, a summary and the \
highest-ranked eligible option's identifier or null if none qualifies, for a person to \
review."""

import re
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
            "enum": ["compare_options"],
            "description": "The action to run; the only value is compare_options.",
        },
        "feature_catalog": {
            "type": "array",
            "description": (
                "The catalogue of features (1 to 500), each with feature_id and label; "
                "requirements and options refer to its identifiers."
            ),
        },
        "customer_requirements": {
            "type": "array",
            "description": (
                "The customer's requirements (1 to 100), each with requirement_id, text, "
                "priority (high, medium or low) and feature_refs; the mapping keeps their "
                "order."
            ),
        },
        "options": {
            "type": "array",
            "description": (
                "The service options (2 to 20), each with option_id, label, features and "
                "cost_sheet; the result keeps their order."
            ),
        },
        "minimum_margin_percent": {
            "type": "string",
            "description": (
                "The minimum margin percentage; an option whose supplied margin is below "
                "it is marked and never suggested."
            ),
        },
        "weights": {
            "type": "object",
            "description": (
                "Optional: the weights fit and value, whose sum is exactly 1; without "
                "them, 0.6 and 0.4 apply."
            ),
        },
    },
    "required": ["action"],
    "additionalProperties": False,
}
MANIFEST = {
    "name": "optimization/service_option_fit_value_comparison",
    "version": "0.1.0",
    "parameters": PARAMETERS,
}


_IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,39}", re.ASCII)
_CURRENCY = re.compile(r"[A-Z]{3}", re.ASCII)
_MONEY = re.compile(r"(0|[1-9][0-9]{0,11})(\.[0-9]{1,2})?", re.ASCII)
_MARGIN = re.compile(r"-?(0|[1-9][0-9]{0,2})(\.[0-9]{1,2})?", re.ASCII)
_FLOOR = re.compile(r"(0|[1-9][0-9]{0,2})(\.[0-9]{1,2})?", re.ASCII)
_WEIGHT = re.compile(r"(0|1)(\.[0-9]{1,4})?", re.ASCII)
_ZERO = Decimal("0")
_ONE = Decimal("1")
_HUNDRED = Decimal("100")
_CENTS = Decimal("0.01")
_PRIORITIES = {"high": Decimal("3"), "medium": Decimal("2"), "low": _ONE}
_CREDITS = {"met": _ONE, "missed": _ZERO, "partial": Decimal("0.5")}
_DEFAULT_WEIGHTS = {"fit": "0.6", "value": "0.4"}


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


def _path(parent, name):
    return parent + "." + name if parent else name


def _object(value, keys, path):
    if not isinstance(value, dict):
        _fail("INVALID_REQUEST", "wrong_type", path or None)
    if value.keys() - keys:
        _fail("INVALID_REQUEST", "unknown_field", path or None)


def _field(obj, name, kind, parent=""):
    path = _path(parent, name)
    if name not in obj:
        _fail("INVALID_REQUEST", "missing_field", path)
    value = obj[name]
    if not isinstance(value, kind):
        _fail("INVALID_REQUEST", "wrong_type", path)
    return value


def _text(obj, name, parent="", pattern=None, choices=None):
    value = _field(obj, name, str, parent)
    if (pattern is not None and not pattern.fullmatch(value)) or (
        choices is not None and value not in choices
    ):
        _fail("INVALID_REQUEST", "invalid_value", _path(parent, name))
    return value


def _one_line(value, limit, path):
    if not 1 <= len(value) <= limit or not value.strip(" "):
        _fail("INVALID_REQUEST", "invalid_value", path)
    for char in value:
        code = ord(char)
        if code <= 0x1F or 0x7F <= code <= 0x9F or 0xD800 <= code <= 0xDFFF:
            _fail("INVALID_REQUEST", "invalid_value", path)


def _array(obj, name, low, high, parent=""):
    items = _field(obj, name, list, parent)
    if not low <= len(items) <= high:
        _fail("INVALID_REQUEST", "count_out_of_bounds", _path(parent, name))
    return items


def _check_catalog(params):
    for index, feature in enumerate(_array(params, "feature_catalog", 1, 500)):
        path = "feature_catalog[%d]" % index
        _object(feature, {"feature_id", "label"}, path)
        _text(feature, "feature_id", path, _IDENTIFIER)
        _one_line(_text(feature, "label", path), 120, path + ".label")


def _check_requirements(params):
    for index, requirement in enumerate(
        _array(params, "customer_requirements", 1, 100)
    ):
        path = "customer_requirements[%d]" % index
        _object(
            requirement, {"requirement_id", "text", "priority", "feature_refs"}, path
        )
        _text(requirement, "requirement_id", path, _IDENTIFIER)
        _one_line(_text(requirement, "text", path), 300, path + ".text")
        _text(requirement, "priority", path, choices=("high", "medium", "low"))
        for ref_index, ref in enumerate(
            _array(requirement, "feature_refs", 1, 20, path)
        ):
            ref_path = "%s.feature_refs[%d]" % (path, ref_index)
            if not isinstance(ref, str):
                _fail("INVALID_REQUEST", "wrong_type", ref_path)
            if not _IDENTIFIER.fullmatch(ref):
                _fail("INVALID_REQUEST", "invalid_value", ref_path)


def _check_options(params):
    for index, option in enumerate(_array(params, "options", 2, 20)):
        path = "options[%d]" % index
        _object(option, {"option_id", "label", "features", "cost_sheet"}, path)
        _text(option, "option_id", path, _IDENTIFIER)
        _one_line(_text(option, "label", path), 120, path + ".label")
        for feature_index, feature in enumerate(
            _array(option, "features", 0, 200, path)
        ):
            feature_path = "%s.features[%d]" % (path, feature_index)
            _object(feature, {"feature_id", "coverage"}, feature_path)
            _text(feature, "feature_id", feature_path, _IDENTIFIER)
            _text(feature, "coverage", feature_path, choices=("full", "partial"))
        sheet = _field(option, "cost_sheet", dict, path)
        sheet_path = path + ".cost_sheet"
        _object(
            sheet, {"total_cost", "price", "margin_percent", "currency"}, sheet_path
        )
        _text(sheet, "total_cost", sheet_path)
        _text(sheet, "price", sheet_path)
        _text(sheet, "margin_percent", sheet_path)
        _text(sheet, "currency", sheet_path, _CURRENCY)


def _check_request(params):
    if not isinstance(params, dict):
        _fail("INVALID_REQUEST", "wrong_type")
    _text(params, "action", choices=("compare_options",))
    _object(params, PARAMETERS["properties"].keys(), "")
    _check_catalog(params)
    _check_requirements(params)
    _check_options(params)
    _text(params, "minimum_margin_percent")
    if "weights" in params:
        weights = _field(params, "weights", dict)
        _object(weights, {"fit", "value"}, "weights")
        _text(weights, "fit", "weights")
        _text(weights, "value", "weights")


def _amount(ctx, value, pattern, path, *, positive=False, maximum=None):
    if not pattern.fullmatch(value):
        _fail("INVALID_AMOUNT", "invalid_amount", path)
    number = Decimal(value)
    if positive and ctx.compare(number, _ZERO).is_zero():
        _fail("INVALID_AMOUNT", "not_above_zero", path)
    if maximum is not None and ctx.compare(maximum, number).is_signed():
        _fail("INVALID_AMOUNT", "above_limit", path)


def _check_amounts(ctx, params):
    for index, option in enumerate(params["options"]):
        sheet = option["cost_sheet"]
        path = "options[%d].cost_sheet" % index
        _amount(ctx, sheet["total_cost"], _MONEY, path + ".total_cost")
        _amount(ctx, sheet["price"], _MONEY, path + ".price", positive=True)
        _amount(
            ctx,
            sheet["margin_percent"],
            _MARGIN,
            path + ".margin_percent",
            maximum=_HUNDRED,
        )
    _amount(
        ctx,
        params["minimum_margin_percent"],
        _FLOOR,
        "minimum_margin_percent",
        maximum=_HUNDRED,
    )
    if "weights" in params:
        weights = params["weights"]
        _amount(ctx, weights["fit"], _WEIGHT, "weights.fit", maximum=_ONE)
        _amount(ctx, weights["value"], _WEIGHT, "weights.value", maximum=_ONE)


def _distinct(values, path, suffix=""):
    seen = set()
    for index, value in enumerate(values):
        if value in seen:
            _fail(
                "DUPLICATE_IDENTIFIER",
                "duplicate_value",
                "%s[%d]%s" % (path, index, suffix),
            )
        seen.add(value)


def _check_duplicates(params):
    catalog = params["feature_catalog"]
    requirements = params["customer_requirements"]
    options = params["options"]
    _distinct((x["feature_id"] for x in catalog), "feature_catalog", ".feature_id")
    _distinct(
        (x["requirement_id"] for x in requirements),
        "customer_requirements",
        ".requirement_id",
    )
    for index, requirement in enumerate(requirements):
        _distinct(
            requirement["feature_refs"],
            "customer_requirements[%d].feature_refs" % index,
        )
    _distinct((x["option_id"] for x in options), "options", ".option_id")
    for index, option in enumerate(options):
        _distinct(
            (x["feature_id"] for x in option["features"]),
            "options[%d].features" % index,
            ".feature_id",
        )


def _check_requirement_refs(requirements, known):
    for index, requirement in enumerate(requirements):
        for ref_index, ref in enumerate(requirement["feature_refs"]):
            if ref not in known:
                _fail(
                    "UNMAPPABLE_REQUIREMENT",
                    "not_in_catalog",
                    "customer_requirements[%d].feature_refs[%d]" % (index, ref_index),
                )


def _check_option_features(options, known):
    for index, option in enumerate(options):
        for feature_index, feature in enumerate(option["features"]):
            if feature["feature_id"] not in known:
                _fail(
                    "UNKNOWN_FEATURE",
                    "not_in_catalog",
                    "options[%d].features[%d].feature_id" % (index, feature_index),
                )


def _check_currency(options):
    first = options[0]["cost_sheet"]["currency"]
    for index, option in enumerate(options):
        if option["cost_sheet"]["currency"] != first:
            _fail(
                "CURRENCY_MIX",
                "currency_mix",
                "options[%d].cost_sheet.currency" % index,
            )


def _check_weights(ctx, params):
    weights = params.get("weights", _DEFAULT_WEIGHTS)
    fit, value = Decimal(weights["fit"]), Decimal(weights["value"])
    if not ctx.compare(ctx.add(fit, value), _ONE).is_zero():
        _fail("WEIGHTS_INVALID", "sum_not_one", "weights")
    return dict(weights), fit, value


def _status(refs, coverage):
    levels = [coverage.get(ref, "none") for ref in refs]
    if all(level == "full" for level in levels):
        return "met"
    if all(level == "none" for level in levels):
        return "missed"
    return "partial"


def _requirements(ctx, requirements, option):
    coverage = {
        feature["feature_id"]: feature["coverage"] for feature in option["features"]
    }
    mapping = []
    credit_sum = _ZERO
    weight_sum = _ZERO
    for requirement in requirements:
        status = _status(requirement["feature_refs"], coverage)
        mapping.append(
            {"requirement_id": requirement["requirement_id"], "status": status}
        )
        weight = _PRIORITIES[requirement["priority"]]
        credit_sum = ctx.add(credit_sum, ctx.multiply(weight, _CREDITS[status]))
        weight_sum = ctx.add(weight_sum, weight)
    fit = ctx.quantize(
        ctx.divide(ctx.multiply(_HUNDRED, credit_sum), weight_sum), _CENTS
    )
    return mapping, fit


def _render(ctx, value):
    rounded = ctx.quantize(value, _CENTS)
    return ctx.to_sci_string(rounded.copy_abs() if rounded.is_zero() else rounded)


def _lowest_price(ctx, prices):
    lowest = prices[0]
    for price in prices[1:]:
        if ctx.compare(price, lowest).is_signed():
            lowest = price
    return lowest


def _assessment(
    ctx, requirements, option, price, cheapest, min_margin, fit_weight, value_weight
):
    mapping, fit = _requirements(ctx, requirements, option)
    value = ctx.quantize(ctx.divide(ctx.multiply(_HUNDRED, cheapest), price), _CENTS)
    overall = ctx.quantize(
        ctx.add(ctx.multiply(fit_weight, fit), ctx.multiply(value_weight, value)),
        _CENTS,
    )
    sheet = option["cost_sheet"]
    below = ctx.compare(Decimal(sheet["margin_percent"]), min_margin).is_signed()
    assessment = {
        "option_id": option["option_id"],
        "label": option["label"],
        "currency": sheet["currency"],
        "price": sheet["price"],
        "total_cost": sheet["total_cost"],
        "margin_percent": sheet["margin_percent"],
        "below_minimum_margin": below,
        "fit_score": _render(ctx, fit),
        "value_score": _render(ctx, value),
        "overall_score": _render(ctx, overall),
        "rank": 0,
        "requirement_mapping": mapping,
    }
    rank_key = (
        -int(ctx.multiply(overall, _HUNDRED)),
        -int(ctx.multiply(fit, _HUNDRED)),
        int(ctx.multiply(price, _HUNDRED)),
        option["option_id"],
    )
    return assessment, rank_key


def _rank(assessments, keys):
    ranked = sorted(zip(keys, assessments, strict=True), key=lambda pair: pair[0])
    suggested = None
    for rank, (_, item) in enumerate(ranked, start=1):
        item["rank"] = rank
        if suggested is None and not item["below_minimum_margin"]:
            suggested = item
    return suggested


def _summary(ctx, assessments, requirement_count, suggested, min_margin):
    subject = "requirement" if requirement_count == 1 else "requirements"
    start = "%d options compared against %d %s. " % (
        len(assessments),
        requirement_count,
        subject,
    )
    if suggested is None:
        return start + (
            "No option suggested: every option is below the minimum margin of %s percent. "
            "Pending operator review." % _render(ctx, min_margin)
        )
    marked = ", ".join(
        item["option_id"] for item in assessments if item["below_minimum_margin"]
    )
    return start + (
        "Suggested option %s: overall %s, fit %s, value %s. "
        "Below the minimum margin: %s. Pending operator review."
        % (
            suggested["option_id"],
            suggested["overall_score"],
            suggested["fit_score"],
            suggested["value_score"],
            marked or "none",
        )
    )


def _compare(params):
    _check_request(params)
    ctx = _context()
    _check_amounts(ctx, params)
    _check_duplicates(params)
    known = {feature["feature_id"] for feature in params["feature_catalog"]}
    requirements = params["customer_requirements"]
    options = params["options"]
    _check_requirement_refs(requirements, known)
    _check_option_features(options, known)
    _check_currency(options)
    weights, fit_weight, value_weight = _check_weights(ctx, params)
    prices = [Decimal(option["cost_sheet"]["price"]) for option in options]
    cheapest = _lowest_price(ctx, prices)
    minimum = Decimal(params["minimum_margin_percent"])
    assessments = []
    keys = []
    for option, price in zip(options, prices, strict=True):
        assessment, key = _assessment(
            ctx,
            requirements,
            option,
            price,
            cheapest,
            minimum,
            fit_weight,
            value_weight,
        )
        assessments.append(assessment)
        keys.append(key)
    suggested = _rank(assessments, keys)
    return {
        "status": "completed",
        "review_status": "pending_operator_review",
        "recommended_option_id": None if suggested is None else suggested["option_id"],
        "weights_applied": weights,
        "options_assessed": assessments,
        "summary": _summary(ctx, assessments, len(requirements), suggested, minimum),
    }


class ServiceOptionFitValueComparisonSkill(BaseSkill):
    @property
    def manifest(self) -> Dict[str, Any]:
        return MANIFEST

    def execute(self, params: Dict[str, Any]) -> Dict[str, Any]:
        try:
            return _compare(params)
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
