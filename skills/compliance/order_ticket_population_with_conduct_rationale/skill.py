"Checks a client's order against an order-type table, checks the citations \
and figures of the justification that the caller's agent writes, and stages \
the populated order ticket with its retention record for review."

import re
from datetime import date
from decimal import (
    Context,
    Decimal,
    ROUND_HALF_UP,
    InvalidOperation,
    DivisionByZero,
    Overflow,
)
from typing import Any

from skill_assay.core.base_skill import BaseSkill

REGISTRY_ID = "compliance/order_ticket_population_with_conduct_rationale"
VERSION = "0.1.0"
PARAMETERS = {
    "type": "object",
    "properties": {
        "action": {
            "type": "string",
            "enum": ["scaffold", "stage_ticket"],
            "description": "required; `scaffold` or `stage_ticket`.",
        },
        "client_reference": {
            "type": "string",
            "description": "required reference of the client.",
        },
        "account_reference": {
            "type": "string",
            "description": "required reference of the client's account.",
        },
        "advisor_reference": {
            "type": "string",
            "description": "required reference of the advisor.",
        },
        "conduct_standard": {
            "type": "string",
            "description": "required; `best_interest`, `suitability` or `fiduciary`, as the caller \
declares it.",
        },
        "request": {
            "type": "object",
            "description": "required object with the client's instruction, with the keys `request_ref`, \
`instrument`, `asset_class`, `side`, `quantity`, `order_type`, \
`limit_price`, `stop_price`, `time_in_force`, `currency`, `received_at` and \
`solicitation`, each a string; every key is required except `limit_price` \
and `stop_price`, whose presence the order-type table rules.",
        },
        "client_profile": {
            "type": "object",
            "description": "required object with the client's profile, with the keys \
`investment_objective`, `risk_tolerance`, `time_horizon`, `liquidity_need`, \
`investment_experience` and `post_trade_concentration_percent`, each a \
string; every key is required except `post_trade_concentration_percent`.",
        },
        "advisor_notes": {
            "type": "string",
            "description": "optional note text; it is checked against its rule, read by no other rule \
and copied into the ticket unchanged.",
        },
        "staged_on": {
            "type": "string",
            "description": "the staging date, required with `stage_ticket` and refused with `scaffold`; \
not earlier than the date of `request.received_at`.",
        },
        "retention_years": {
            "type": "integer",
            "description": "the retention period in years, required with `stage_ticket` and refused \
with `scaffold`: an integer from 1 to 30, written without a fraction or an \
exponent, with no default.",
        },
        "storage_location": {
            "type": "string",
            "description": "the location where the caller stores the ticket, required with \
`stage_ticket` and refused with `scaffold`; it is checked against its \
pattern, returned in the retention record and never opened.",
        },
        "justification": {
            "type": "object",
            "description": "the caller's justification, required with `stage_ticket` and refused with \
`scaffold`: an object with exactly the key `paragraphs`, an array of 1 to 4 \
one-line texts.",
        },
    },
    "required": ["action"],
    "additionalProperties": False,
}
MANIFEST = {"name": REGISTRY_ID, "version": VERSION, "parameters": PARAMETERS}


_REFERENCE = re.compile(r"[A-Z0-9][A-Z0-9-]{2,31}", re.ASCII)
_CURRENCY = re.compile(r"[A-Z]{3}", re.ASCII)
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", re.ASCII)
_TIMESTAMP = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", re.ASCII
)
_BRACKETED = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", re.ASCII)


_INSTRUMENT = re.compile(r"[A-Z0-9][A-Z0-9.-]{0,23}", re.ASCII)
_QUANTITY = re.compile(r"(0|[1-9][0-9]{0,11})(\.[0-9]{1,6})?", re.ASCII)
_PRICE = re.compile(r"(0|[1-9][0-9]{0,11})(\.[0-9]{1,8})?", re.ASCII)
_PERCENT = re.compile(r"100(\.0{1,2})?|[1-9]?[0-9](\.[0-9]{1,2})?", re.ASCII)
_LOCATION = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,127}", re.ASCII)
_CITATION = re.compile(r"([a-z_]{1,40})=([A-Za-z0-9._-]{1,32})", re.ASCII)

_PARTIES = ("client_reference", "account_reference", "advisor_reference")
_STAGING = ("staged_on", "retention_years", "storage_location", "justification")
_CONCENTRATION = "post_trade_concentration_percent"
_ORDER = (
    ("request_ref", _REFERENCE, None),
    ("instrument", _INSTRUMENT, None),
    ("asset_class", None, ("equity", "bond", "fund", "option")),
    ("side", None, ("buy", "sell")),
    ("quantity", _QUANTITY, None),
    ("order_type", None, ("market", "limit", "stop", "stop_limit")),
    ("limit_price", _PRICE, None),
    ("stop_price", _PRICE, None),
    (
        "time_in_force",
        None,
        ("day", "good_till_cancelled", "immediate_or_cancel", "fill_or_kill"),
    ),
    ("currency", _CURRENCY, None),
    ("received_at", None, None),
    ("solicitation", None, ("solicited", "unsolicited")),
)
_PROFILE = (
    (
        "investment_objective",
        None,
        ("capital_preservation", "income", "growth", "speculation"),
    ),
    ("risk_tolerance", None, ("low", "moderate", "high")),
    ("time_horizon", None, ("short", "medium", "long")),
    ("liquidity_need", None, ("low", "moderate", "high")),
    ("investment_experience", None, ("none", "limited", "good", "extensive")),
    (_CONCENTRATION, _PERCENT, None),
)
_VALIDATIONS = (
    "request_fields",
    "dates",
    "order_fields",
    "justification_references",
    "justification_agreement",
    "justification_coverage",
    "justification_figures",
)
_JUSTIFICATION = "justification.paragraphs"
_ORDER_ERROR = "ORDER_FIELDS_INCONSISTENT"
_REFERENCE_ERROR = "JUSTIFICATION_UNKNOWN_REFERENCE"


class _Invalid(Exception):
    def __init__(self, code, reason, path):
        self.code = code
        self.detail = {"reason": reason}
        if path is not None:
            self.detail["path"] = path


def _reject(reason, path):
    raise _Invalid("INVALID_REQUEST", reason, path)


def _object(value, keys, path=None):
    if not isinstance(value, dict):
        _reject("not_an_object" if path is None else "wrong_type", path)
    if any(key not in keys for key in value):
        _reject("unknown_key", path)


def _field(obj, key, prefix=""):
    if key not in obj:
        _reject("missing_key", prefix + key)
    return obj[key]


def _string(value, path, pattern=None, choices=None):
    if not isinstance(value, str):
        _reject("wrong_type", path)
    if pattern is not None and not pattern.fullmatch(value):
        _reject("invalid_value", path)
    if choices is not None and value not in choices:
        _reject("invalid_value", path)


def _text(value, path, low, high, multiline=False):
    _string(value, path)
    if not low <= len(value) <= high:
        _reject("out_of_bounds", path)
    if not value and low == 0:
        return
    if not value.strip(" \n" if multiline else " "):
        _reject("invalid_value", path)
    for char in value:
        if multiline and char == "\n":
            continue
        if ord(char) < 32 or 127 <= ord(char) <= 159 or 0xD800 <= ord(char) <= 0xDFFF:
            _reject("invalid_value", path)


def _array(value, path, low, high):
    if not isinstance(value, list):
        _reject("wrong_type", path)
    if not low <= len(value) <= high:
        _reject("out_of_bounds", path)


def _calendar(value, path):
    try:
        return date(int(value[:4]), int(value[5:7]), int(value[8:10]))
    except ValueError:
        raise _Invalid("INVALID_DATE", "invalid_date", path) from None


def _timestamp(value, path):
    if not _TIMESTAMP.fullmatch(value):
        raise _Invalid("INVALID_DATE", "invalid_date", path)
    day = _calendar(value, path)
    hour, minute, second = int(value[11:13]), int(value[14:16]), int(value[17:19])
    if hour > 23 or minute > 59 or second > 59:
        raise _Invalid("INVALID_DATE", "invalid_date", path)
    return day, hour, minute, second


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


_TOKEN = re.compile(r"[A-Za-z0-9_]+", re.ASCII)
_WORD = re.compile(r"[A-Za-z]+", re.ASCII)
_DIGIT = re.compile(r"[0-9]", re.ASCII)
_CANDIDATE = re.compile(r"[0-9.,]+", re.ASCII)
_NUMBER = re.compile(r"[0-9]+(,[0-9]{3})*(\.[0-9]+)?|\.[0-9]+", re.ASCII)
_FOLD = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz")
_NUMBER_WORDS = frozenset(
    "two three four five six seven eight nine ten eleven twelve thirteen fourteen "
    "fifteen sixteen seventeen eighteen nineteen twenty thirty forty fifty sixty "
    "seventy eighty ninety hundred thousand million billion trillion double twice "
    "triple doubled tripled halved".split(" ")
)


def _figures_supported(text, identifiers, figures):
    if any(ch.isdecimal() and not "0" <= ch <= "9" for ch in text):
        return False
    remaining = list(text)
    for match in _TOKEN.finditer(text):
        token = match.group()
        if any(_DIGIT.finditer(token)) and any(ch not in "0123456789" for ch in token):
            if token not in identifiers:
                return False
            remaining[match.start() : match.end()] = " " * len(token)
    for match in _WORD.finditer(text):
        if match.group().translate(_FOLD) in _NUMBER_WORDS:
            return False
    for match in _CANDIDATE.finditer("".join(remaining)):
        run = match.group()
        if not any(_DIGIT.finditer(run)):
            continue
        number = run[:-1] if run[-1] in ".," else run
        if not _NUMBER.fullmatch(number) or number.replace(",", "") not in figures:
            return False
    return True


def _record(obj, path, fields, optional):
    _object(obj, tuple(field[0] for field in fields), path)
    for key, pattern, choices in fields:
        if key in optional and key not in obj:
            continue
        value = _field(obj, key, path + ".")
        _string(value, path + "." + key, pattern, choices)


def _check_request(params):
    _object(
        params,
        (
            "action",
            *_PARTIES,
            "conduct_standard",
            "request",
            "client_profile",
            "advisor_notes",
            *_STAGING,
        ),
    )
    action = _field(params, "action")
    _string(action, "action", choices=("scaffold", "stage_ticket"))
    for key in _PARTIES:
        _string(_field(params, key), key, _REFERENCE)
    _string(
        _field(params, "conduct_standard"),
        "conduct_standard",
        choices=("best_interest", "suitability", "fiduciary"),
    )
    _record(_field(params, "request"), "request", _ORDER, ("limit_price", "stop_price"))
    _record(
        _field(params, "client_profile"), "client_profile", _PROFILE, (_CONCENTRATION,)
    )
    if "advisor_notes" in params:
        _text(params["advisor_notes"], "advisor_notes", 1, 4000, multiline=True)
    if action == "scaffold":
        for key in _STAGING:
            if key in params:
                _reject("not_allowed", key)
        return
    _string(_field(params, "staged_on"), "staged_on")
    years = _field(params, "retention_years")
    if type(years) is not int:
        _reject("wrong_type", "retention_years")
    if not 1 <= years <= 30:
        _reject("out_of_bounds", "retention_years")
    _string(_field(params, "storage_location"), "storage_location", _LOCATION)
    draft = _field(params, "justification")
    _object(draft, ("paragraphs",), "justification")
    paragraphs = _field(draft, "paragraphs", "justification.")
    _array(paragraphs, _JUSTIFICATION, 1, 4)
    for index, paragraph in enumerate(paragraphs):
        _text(paragraph, f"{_JUSTIFICATION}[{index}]", 1, 1000)
    if sum(len(p) for p in paragraphs) > 4000:
        _reject("out_of_bounds", _JUSTIFICATION)


def _dates(params):
    received = _timestamp(params["request"]["received_at"], "request.received_at")[0]
    if params["action"] == "scaffold":
        return None
    value = params["staged_on"]
    if not _DATE.fullmatch(value):
        raise _Invalid("INVALID_DATE", "invalid_date", "staged_on")
    start = _calendar(value, "staged_on")
    if start < received:
        raise _Invalid("INVALID_DATE", "before_receipt", "staged_on")
    year = start.year + params["retention_years"]
    if year > 9999:
        raise _Invalid("INVALID_DATE", "end_year_out_of_range", "retention_years")
    leap = year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)
    day = 28 if start.month == 2 and start.day == 29 and not leap else start.day
    return date(year, start.month, day).isoformat()


def _order_fields(order, ctx):
    kind = order["order_type"]
    zero = Decimal("0")
    if ctx.compare(Decimal(order["quantity"]), zero).is_zero():
        raise _Invalid(_ORDER_ERROR, "zero_value", "request.quantity")
    for name, needed in (
        ("limit_price", kind in ("limit", "stop_limit")),
        ("stop_price", kind in ("stop", "stop_limit")),
    ):
        path = "request." + name
        if needed and name not in order:
            raise _Invalid(_ORDER_ERROR, "price_absent", path)
        if not needed and name in order:
            raise _Invalid(_ORDER_ERROR, "price_not_taken", path)
        if needed and ctx.compare(Decimal(order[name]), zero).is_zero():
            raise _Invalid(_ORDER_ERROR, "zero_value", path)


def _evidence(params):
    order = params["request"]
    profile = params["client_profile"]
    points = [("conduct_standard", params["conduct_standard"])]
    points.extend((key, profile[key]) for key, _, _ in _PROFILE if key in profile)
    refs = [params[key] for key in _PARTIES]
    refs.extend([order["request_ref"], order["instrument"]])
    figures = [
        order[k] for k in ("quantity", "limit_price", "stop_price") if k in order
    ]
    if _CONCENTRATION in profile:
        figures.append(profile[_CONCENTRATION])
    return points, list(dict.fromkeys(refs)), list(dict.fromkeys(figures))


def _references(paragraph, path, values, refs):
    citations = []
    plain = []
    start = None
    for pos, char in enumerate(paragraph):
        if char == "[":
            if start is not None:
                raise _Invalid(_REFERENCE_ERROR, "malformed_token", path)
            start = pos + 1
        elif char == "]":
            if start is None:
                raise _Invalid(_REFERENCE_ERROR, "malformed_token", path)
            token = paragraph[start:pos]
            citation = _CITATION.fullmatch(token)
            if citation:
                point, value = citation.groups()
                if point not in values:
                    raise _Invalid(_REFERENCE_ERROR, "unknown_point", path)
                citations.append((point, value))
            elif not _BRACKETED.fullmatch(token):
                raise _Invalid(_REFERENCE_ERROR, "malformed_token", path)
            elif token not in refs:
                raise _Invalid(_REFERENCE_ERROR, "unknown_reference", path)
            plain.append(" ")
            start = None
        elif start is None:
            plain.append(char)
    if start is not None:
        raise _Invalid(_REFERENCE_ERROR, "malformed_token", path)
    return path, citations, "".join(plain)


def _agreement(slots, values):
    for path, citations, _ in slots:
        for point, value in citations:
            if values[point] != value:
                raise _Invalid(
                    "JUSTIFICATION_CONTRADICTS_PROFILE", "value_differs", path
                )


def _coverage(slots, points):
    cited = {key for _, citations, _ in slots for key, _ in citations}
    if any(key not in cited for key, _ in points):
        raise _Invalid("JUSTIFICATION_POINT_MISSING", "point_missing", _JUSTIFICATION)


def _figures(slots, refs, figures):
    for path, _, text in slots:
        if not _figures_supported(text, refs, figures):
            raise _Invalid(
                "JUSTIFICATION_UNSUPPORTED_FIGURE", "unsupported_figure", path
            )


def _check_justification(paragraphs, points, refs, figures):
    values = dict(points)
    slots = [
        _references(text, f"{_JUSTIFICATION}[{i}]", values, refs)
        for i, text in enumerate(paragraphs)
    ]
    _agreement(slots, values)
    _coverage(slots, points)
    _figures(slots, refs, figures)


def _ticket(params, citations):
    order = params["request"]
    return {
        "ticket_ref": "TKT-" + order["request_ref"],
        "client_reference": params["client_reference"],
        "account_reference": params["account_reference"],
        "advisor_reference": params["advisor_reference"],
        "conduct_standard": params["conduct_standard"],
        "request": {key: order.get(key) for key, _, _ in _ORDER},
        "client_profile": {
            key: params["client_profile"].get(key) for key, _, _ in _PROFILE
        },
        "justification": "\n\n".join(params["justification"]["paragraphs"]),
        "cited_points": citations,
        "advisor_notes": params.get("advisor_notes"),
        "staged_on": params["staged_on"],
    }


def _execute(params):
    ctx = _context()
    _check_request(params)
    end = _dates(params)
    _order_fields(params["request"], ctx)
    points, refs, figures = _evidence(params)
    citations = [{"point": key, "value": value} for key, value in points]
    staged = params["action"] == "stage_ticket"
    ticket = retention = scaffold = None
    if staged:
        _check_justification(
            params["justification"]["paragraphs"], points, refs, figures
        )
        ticket = _ticket(params, citations)
        retention = {
            "storage_location": params["storage_location"],
            "retention_years": params["retention_years"],
            "retention_start": params["staged_on"],
            "retention_end": end,
        }
    else:
        scaffold = {
            "paragraph_count": {"min": 1, "max": 4},
            "paragraph_max_code_points": 1000,
            "required_citations": citations,
            "bracketable_references": refs,
            "admitted_figures": figures,
        }
    checks = _VALIDATIONS if staged else _VALIDATIONS[:3]
    return {
        "status": "completed",
        "ticket_status": "staged_for_review" if staged else "awaiting_justification",
        "next_step": "await_review" if staged else "supply_justification",
        "ticket": ticket,
        "validation": {
            "checks": [{"check": key, "result": "passed"} for key in checks]
        },
        "retention": retention,
        "justification_scaffold": scaffold,
    }


class OrderTicketPopulationWithConductRationaleSkill(BaseSkill):
    @property
    def manifest(self) -> dict[str, Any]:
        return MANIFEST

    def execute(self, params: dict[str, Any]) -> dict[str, Any]:
        try:
            return _execute(params)
        except _Invalid as exc:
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
