"""Taxpayer position assessment builder.

Builds an overview of one client's records for one period, for review by a
practitioner. Each record is placed in a category by the caller's mapping
rules or, flagged for review, by a caller proposal for a record that no rule
resolved; a record that neither places stays unclassified. Records that need
a professional decision are listed with a fixed reason, expected documents
with no record and partial records are listed with the cutoff date, and
amounts are summed per category and per currency without conversion. The
skill computes no tax, liability, premium or coverage amount.

execute() is a function of its request alone: no model call, no network, no
clock, no environment and no file access. A request that breaks a rule returns
a code from a closed registry; the checks run in a fixed order and the first
failing check decides the code. An unexpected internal fault returns the
INTERNAL_ERROR envelope.
"""

import re
from datetime import date
from decimal import (
    ROUND_HALF_UP,
    Context,
    Decimal,
    DivisionByZero,
    InvalidOperation,
    Overflow,
)
from typing import Any, Dict, List, Optional, Tuple

from skill_assay.core.base_skill import BaseSkill

REGISTRY_ID = "finance/taxpayer_position_assessment_builder"
VERSION = "0.1.0"
ACTION_ASSESS = "assess"

# Error registry, in the order of the checks that return each code first.
INVALID_REQUEST = "INVALID_REQUEST"
INVALID_PERIOD = "INVALID_PERIOD"
INVALID_DATE = "INVALID_DATE"
CUTOFF_BEFORE_PERIOD_END = "CUTOFF_BEFORE_PERIOD_END"
EMPTY_EXPECTED_DOCUMENTS = "EMPTY_EXPECTED_DOCUMENTS"
DUPLICATE_EXPECTED_DOCUMENT = "DUPLICATE_EXPECTED_DOCUMENT"
INVALID_RULE = "INVALID_RULE"
DUPLICATE_RULE_ID = "DUPLICATE_RULE_ID"
INVALID_AMOUNT = "INVALID_AMOUNT"
RECORD_OUT_OF_PERIOD = "RECORD_OUT_OF_PERIOD"
DUPLICATE_RECORD_ID = "DUPLICATE_RECORD_ID"
UNKNOWN_RECORD_ID = "UNKNOWN_RECORD_ID"
DUPLICATE_PROPOSAL = "DUPLICATE_PROPOSAL"
PROPOSAL_FOR_RESOLVED_RECORD = "PROPOSAL_FOR_RESOLVED_RECORD"
INTERNAL_ERROR = "INTERNAL_ERROR"

CATEGORIES = (
    "taxable_income",
    "deductible_expense",
    "payroll_wages",
    "payroll_withholding",
    "premium_paid",
    "coverage",
    "non_taxable",
)
UNCLASSIFIED = "unclassified"
TOTAL_CATEGORIES = CATEGORIES + (UNCLASSIFIED,)
SOURCES = ("financial", "payroll")

BASIS_RULE = "rule"
BASIS_PROPOSAL = "proposal"
BASIS_NONE = "none"

RULE_REQUIRES_JUDGMENT = "RULE_REQUIRES_JUDGMENT"
CONFLICTING_RULES = "CONFLICTING_RULES"
NO_MATCHING_RULE = "NO_MATCHING_RULE"
CALLER_PROPOSAL_UNCONFIRMED = "CALLER_PROPOSAL_UNCONFIRMED"
JUDGMENT_REASONS = {
    RULE_REQUIRES_JUDGMENT: (
        "A mapping rule that matched this record asks for a professional decision."
    ),
    CONFLICTING_RULES: (
        "Matching rules assign different categories; the record is left "
        "unclassified."
    ),
    NO_MATCHING_RULE: (
        "No mapping rule matches this record; the record is left unclassified."
    ),
    CALLER_PROPOSAL_UNCONFIRMED: (
        "The category was proposed by the caller for a record no rule resolved; "
        "confirm or change it."
    ),
}

GAP_MISSING = "missing"
GAP_INCOMPLETE = "incomplete"
REVIEW_STATE = "pending_review"

TOP_LEVEL_KEYS = (
    "action",
    "client_reference",
    "period",
    "cutoff_date",
    "expected_documents",
    "records",
    "mapping_rules",
    "proposals",
)
REQUIRED_KEYS = (
    "client_reference",
    "period",
    "cutoff_date",
    "expected_documents",
    "records",
    "mapping_rules",
)
PERIOD_KEYS = ("start", "end")
RULE_KEYS = ("rule_id", "match", "category", "requires_judgment")
RULE_REQUIRED = ("rule_id", "match", "category")
MATCH_KEYS = ("source", "document_type", "description_contains")
RECORD_KEYS = (
    "record_id",
    "source",
    "document_type",
    "description",
    "amount",
    "currency",
    "record_date",
    "complete",
)
RECORD_REQUIRED = RECORD_KEYS[:-1]
PROPOSAL_KEYS = ("record_id", "category")

MAX_EXPECTED = 200
MAX_RECORDS = 5000
MAX_RULES = 500
MAX_PROPOSALS = 5000
MAX_DESCRIPTION = 500
MAX_CONTAINS = 100

AMOUNT = re.compile(r"(0|[1-9][0-9]{0,14})(\.[0-9]{1,2})?", re.ASCII)
DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", re.ASCII)
IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}", re.ASCII)
DOCUMENT_TYPE = re.compile(r"[a-z][a-z0-9_]{0,63}", re.ASCII)
RULE_ID = re.compile(r"[a-z0-9][a-z0-9_.-]{0,63}", re.ASCII)
CURRENCY = re.compile(r"[A-Z]{3}", re.ASCII)
PRINTABLE_ASCII = re.compile(r"[\x20-\x7e]+", re.ASCII)
CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]", re.ASCII)
SURROGATE = re.compile(r"[\ud800-\udfff]", re.ASCII)
ASCII_LOWER = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz")
CENT = Decimal("0.01")
ZERO = Decimal(0)

PARAMETERS: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "action": {
            "type": "string",
            "enum": [ACTION_ASSESS],
            "description": (
                "assess validates the request and returns the overview for review."
            ),
        },
        "client_reference": {
            "type": "string",
            "description": (
                "Required. The client reference, 1 to 64 ASCII characters in all: a "
                "letter (A to Z or a to z) or a digit, then up to 63 more letters, "
                "digits or _ . : - characters. Echoed in the result."
            ),
        },
        "period": {
            "type": "object",
            "description": (
                "Required. start and end as YYYY-MM-DD, start not after end; both "
                "ends belong to the period."
            ),
        },
        "cutoff_date": {
            "type": "string",
            "description": (
                "Required. YYYY-MM-DD, not before period.end; the delivery date of "
                "every listed document gap."
            ),
        },
        "expected_documents": {
            "type": "array",
            "description": (
                "Required. 1 to 200 document type keys (1 to 64 characters of a to "
                "z, digits and _, starting with a letter a to z), each listed once."
            ),
        },
        "records": {
            "type": "array",
            "description": (
                "Required. 1 to 5,000 records with record_id (unique), source "
                "(financial or payroll), document_type, description (used for "
                "matching only and never returned), amount (a decimal string with no "
                "sign and no leading zero, at most 15 digits before the point and two "
                "after), currency (three letters A to Z), record_date "
                "inside the period and an optional complete flag (default true)."
            ),
        },
        "mapping_rules": {
            "type": "array",
            "description": (
                "Required. 1 to 500 rules with rule_id (unique), match (one or more "
                "of source, document_type and description_contains), category (one "
                "of the seven categories) and an optional requires_judgment flag."
            ),
        },
        "proposals": {
            "type": "array",
            "description": (
                "Optional. Up to 5,000 objects of record_id and category, at most one "
                "per record, each for a record that no rule resolved."
            ),
        },
    },
    "required": ["action"],
    "additionalProperties": False,
}

MANIFEST: Dict[str, Any] = {
    "name": REGISTRY_ID,
    "version": VERSION,
    "parameters": PARAMETERS,
}


class _ContractError(Exception):
    """Carries a closed-registry code and its detail out of the checks."""

    def __init__(self, code: str, detail: Dict[str, Any]):
        super().__init__(code)
        self.code = code
        self.detail = detail


def _fail(
    code: str, reason: str, path: Optional[str] = None, limit: Optional[int] = None
):
    detail: Dict[str, Any] = {"reason": reason}
    if path is not None:
        detail["path"] = path
    if limit is not None:
        detail["limit"] = limit
    raise _ContractError(code, detail)


def _context() -> Context:
    """The private decimal context of one call; the thread context is never used."""
    return Context(
        prec=40,
        rounding=ROUND_HALF_UP,
        Emin=-999999,
        Emax=999999,
        capitals=1,
        clamp=0,
        flags=[],
        traps=[InvalidOperation, DivisionByZero, Overflow],
    )


def _money(ctx: Context, value: Decimal) -> str:
    return ctx.to_sci_string(ctx.quantize(value, CENT))


def _parse_date(value: Any, code: str, path: str) -> date:
    if not isinstance(value, str):
        _fail(code, "wrong_type", path)
    if not DATE.fullmatch(value):
        _fail(code, "invalid_value", path)
    try:
        return date(int(value[0:4]), int(value[5:7]), int(value[8:10]))
    except ValueError:
        _fail(code, "invalid_value", path)


def _text(value: Any, pattern, code: str, path: str) -> str:
    """A string that fully matches an explicit-ASCII grammar."""
    if not isinstance(value, str):
        _fail(code, "wrong_type", path)
    if not pattern.fullmatch(value):
        _fail(code, "invalid_value", path)
    return value


def _choice(value: Any, choices: Tuple[str, ...], code: str, path: str) -> str:
    if not isinstance(value, str):
        _fail(code, "wrong_type", path)
    if value not in choices:
        _fail(code, "invalid_value", path)
    return value


def _flag(value: Any, code: str, path: str) -> bool:
    if not isinstance(value, bool):
        _fail(code, "wrong_type", path)
    return value


def _keys(item: Dict[str, Any], allowed, required, code: str, path: str) -> None:
    for key in item:
        if key not in allowed:
            _fail(code, "unknown_field", path)
    for key in required:
        if key not in item:
            _fail(code, "missing_field", "%s.%s" % (path, key))


def _size(items: List[Any], low: int, high: int, path: str) -> None:
    if len(items) < low:
        _fail(INVALID_REQUEST, "too_few_items", path, low)
    if len(items) > high:
        _fail(INVALID_REQUEST, "too_many_items", path, high)


# Checks 1 to 14: the request, the period, the cutoff and the expected list ------


def _check_request(params: Any) -> None:
    if not isinstance(params, dict):
        _fail(INVALID_REQUEST, "not_an_object")
    if "action" not in params:
        _fail(INVALID_REQUEST, "missing_field", "action")
    _choice(params["action"], (ACTION_ASSESS,), INVALID_REQUEST, "action")
    for key in params:
        if key not in TOP_LEVEL_KEYS:
            _fail(INVALID_REQUEST, "unknown_field")
    for key in REQUIRED_KEYS:
        if key not in params:
            _fail(INVALID_REQUEST, "missing_field", key)
    if not isinstance(params["period"], dict):
        _fail(INVALID_REQUEST, "wrong_type", "period")
    for key in ("expected_documents", "records", "mapping_rules"):
        if not isinstance(params[key], list):
            _fail(INVALID_REQUEST, "wrong_type", key)
    if "proposals" in params and not isinstance(params["proposals"], list):
        _fail(INVALID_REQUEST, "wrong_type", "proposals")
    _text(params["client_reference"], IDENTIFIER, INVALID_REQUEST, "client_reference")


def _check_period(period: Dict[str, Any]) -> Tuple[date, date]:
    for key in PERIOD_KEYS:
        if key not in period:
            _fail(INVALID_PERIOD, "missing_field", "period." + key)
    for key in period:
        if key not in PERIOD_KEYS:
            _fail(INVALID_PERIOD, "unknown_field", "period")
    start = _parse_date(period["start"], INVALID_DATE, "period.start")
    end = _parse_date(period["end"], INVALID_DATE, "period.end")
    if end < start:
        _fail(INVALID_PERIOD, "end_before_start", "period")
    return start, end


def _check_expected(params: Dict[str, Any], end: date) -> Tuple[date, List[str]]:
    cutoff = _parse_date(params["cutoff_date"], INVALID_DATE, "cutoff_date")
    if cutoff < end:
        _fail(CUTOFF_BEFORE_PERIOD_END, "before_period_end", "cutoff_date")
    expected = params["expected_documents"]
    if not expected:
        _fail(EMPTY_EXPECTED_DOCUMENTS, "empty_list", "expected_documents")
    _size(expected, 1, MAX_EXPECTED, "expected_documents")
    _size(params["records"], 1, MAX_RECORDS, "records")
    _size(params["mapping_rules"], 1, MAX_RULES, "mapping_rules")
    _size(params.get("proposals", []), 0, MAX_PROPOSALS, "proposals")
    for index, entry in enumerate(expected):
        path = "expected_documents[%d]" % index
        _text(entry, DOCUMENT_TYPE, INVALID_REQUEST, path)
    seen = set()
    for index, entry in enumerate(expected):
        if entry in seen:
            _fail(
                DUPLICATE_EXPECTED_DOCUMENT,
                "duplicate",
                "expected_documents[%d]" % index,
            )
        seen.add(entry)
    return cutoff, list(expected)


# Checks 15 and 16: mapping rules ------------------------------------------------


def _check_contains(value: Any, path: str) -> str:
    if not isinstance(value, str):
        _fail(INVALID_RULE, "wrong_type", path)
    if value == "":
        _fail(INVALID_RULE, "invalid_value", path)
    if len(value) > MAX_CONTAINS:
        _fail(INVALID_RULE, "too_long", path, MAX_CONTAINS)
    if not PRINTABLE_ASCII.fullmatch(value) or value.strip(" \n") == "":
        _fail(INVALID_RULE, "invalid_value", path)
    return value.translate(ASCII_LOWER)


def _check_rule(rule: Any, path: str) -> Dict[str, Any]:
    if not isinstance(rule, dict):
        _fail(INVALID_RULE, "not_an_object", path)
    _keys(rule, RULE_KEYS, RULE_REQUIRED, INVALID_RULE, path)
    rule_id = _text(rule["rule_id"], RULE_ID, INVALID_RULE, path + ".rule_id")
    match = rule["match"]
    match_path = path + ".match"
    if not isinstance(match, dict):
        _fail(INVALID_RULE, "wrong_type", match_path)
    if not match:
        _fail(INVALID_RULE, "invalid_value", match_path)
    for key in match:
        if key not in MATCH_KEYS:
            _fail(INVALID_RULE, "unknown_field", match_path)
    parsed: Dict[str, Any] = {"rule_id": rule_id, "source": None, "document_type": None}
    parsed["contains"] = None
    if "source" in match:
        parsed["source"] = _choice(
            match["source"], SOURCES, INVALID_RULE, match_path + ".source"
        )
    if "document_type" in match:
        parsed["document_type"] = _text(
            match["document_type"],
            DOCUMENT_TYPE,
            INVALID_RULE,
            match_path + ".document_type",
        )
    if "description_contains" in match:
        parsed["contains"] = _check_contains(
            match["description_contains"], match_path + ".description_contains"
        )
    parsed["category"] = _choice(
        rule["category"], CATEGORIES, INVALID_RULE, path + ".category"
    )
    parsed["judgment"] = False
    if "requires_judgment" in rule:
        parsed["judgment"] = _flag(
            rule["requires_judgment"], INVALID_RULE, path + ".requires_judgment"
        )
    return parsed


def _check_rules(rules: List[Any]) -> List[Dict[str, Any]]:
    parsed = [
        _check_rule(rule, "mapping_rules[%d]" % i) for i, rule in enumerate(rules)
    ]
    seen = set()
    for index, rule in enumerate(parsed):
        if rule["rule_id"] in seen:
            _fail(DUPLICATE_RULE_ID, "duplicate", "mapping_rules[%d].rule_id" % index)
        seen.add(rule["rule_id"])
    return parsed


# Checks 17 to 21: records -----------------------------------------------------


def _check_description(value: Any, path: str) -> str:
    if not isinstance(value, str):
        _fail(INVALID_REQUEST, "wrong_type", path)
    if value == "":
        _fail(INVALID_REQUEST, "invalid_value", path)
    if len(value) > MAX_DESCRIPTION:
        _fail(INVALID_REQUEST, "too_long", path, MAX_DESCRIPTION)
    if CONTROL.search(value) or SURROGATE.search(value):
        _fail(INVALID_REQUEST, "invalid_value", path)
    return value


def _check_record(
    ctx: Context, item: Any, path: str, start: date, end: date
) -> Dict[str, Any]:
    if not isinstance(item, dict):
        _fail(INVALID_REQUEST, "not_an_object", path)
    _keys(item, RECORD_KEYS, RECORD_REQUIRED, INVALID_REQUEST, path)
    parsed: Dict[str, Any] = {
        "record_id": _text(
            item["record_id"], IDENTIFIER, INVALID_REQUEST, path + ".record_id"
        ),
        "source": _choice(item["source"], SOURCES, INVALID_REQUEST, path + ".source"),
        "document_type": _text(
            item["document_type"],
            DOCUMENT_TYPE,
            INVALID_REQUEST,
            path + ".document_type",
        ),
    }
    description = _check_description(item["description"], path + ".description")
    parsed["match_text"] = description.translate(ASCII_LOWER)
    parsed["currency"] = _text(
        item["currency"], CURRENCY, INVALID_REQUEST, path + ".currency"
    )
    parsed["complete"] = True
    if "complete" in item:
        parsed["complete"] = _flag(
            item["complete"], INVALID_REQUEST, path + ".complete"
        )
    amount = _text(item["amount"], AMOUNT, INVALID_AMOUNT, path + ".amount")
    parsed["amount_text"] = amount
    parsed["amount"] = ctx.create_decimal(amount)
    record_date = _parse_date(item["record_date"], INVALID_DATE, path + ".record_date")
    if record_date < start or record_date > end:
        _fail(RECORD_OUT_OF_PERIOD, "outside_period", path + ".record_date")
    return parsed


def _check_records(
    ctx: Context, items: List[Any], start: date, end: date
) -> List[Dict[str, Any]]:
    parsed = [
        _check_record(ctx, item, "records[%d]" % i, start, end)
        for i, item in enumerate(items)
    ]
    seen = set()
    for index, item in enumerate(parsed):
        if item["record_id"] in seen:
            _fail(DUPLICATE_RECORD_ID, "duplicate", "records[%d].record_id" % index)
        seen.add(item["record_id"])
    return parsed


# Checks 22 to 25: proposals ---------------------------------------------------


def _check_proposal(item: Any, path: str, known) -> Tuple[str, str]:
    if not isinstance(item, dict):
        _fail(INVALID_REQUEST, "not_an_object", path)
    _keys(item, PROPOSAL_KEYS, PROPOSAL_KEYS, INVALID_REQUEST, path)
    record_id = item["record_id"]
    if not isinstance(record_id, str):
        _fail(INVALID_REQUEST, "wrong_type", path + ".record_id")
    if SURROGATE.search(record_id):
        _fail(INVALID_REQUEST, "invalid_value", path + ".record_id")
    category = _choice(
        item["category"], CATEGORIES, INVALID_REQUEST, path + ".category"
    )
    if record_id not in known:
        _fail(UNKNOWN_RECORD_ID, "unknown_record", path + ".record_id")
    return record_id, category


def _check_proposals(items: List[Any], records: List[Dict[str, Any]]) -> Dict[str, str]:
    known = {item["record_id"] for item in records}
    parsed = [
        _check_proposal(item, "proposals[%d]" % i, known)
        for i, item in enumerate(items)
    ]
    proposals: Dict[str, str] = {}
    for index, (record_id, category) in enumerate(parsed):
        if record_id in proposals:
            _fail(DUPLICATE_PROPOSAL, "duplicate", "proposals[%d].record_id" % index)
        proposals[record_id] = category
    return proposals


def _matching_rules(
    item: Dict[str, Any], rules: List[Dict[str, Any]]
) -> List[Dict[str, Any]]:
    found = []
    for rule in rules:
        if rule["source"] is not None and rule["source"] != item["source"]:
            continue
        if (
            rule["document_type"] is not None
            and rule["document_type"] != item["document_type"]
        ):
            continue
        if rule["contains"] is not None and rule["contains"] not in item["match_text"]:
            continue
        found.append(rule)
    return found


def _rule_category(matched: List[Dict[str, Any]]) -> Optional[str]:
    """The one category the matching rules agree on, or None."""
    categories = {rule["category"] for rule in matched}
    if len(categories) != 1:
        return None
    return matched[0]["category"]


def _validate(ctx: Context, params: Any) -> Dict[str, Any]:
    _check_request(params)
    start, end = _check_period(params["period"])
    cutoff, expected = _check_expected(params, end)
    rules = _check_rules(params["mapping_rules"])
    records = _check_records(ctx, params["records"], start, end)
    proposals = _check_proposals(params.get("proposals", []), records)
    matches = [_matching_rules(item, rules) for item in records]
    resolved = {
        item["record_id"]
        for item, matched in zip(records, matches)
        if _rule_category(matched) is not None
    }
    for index, item in enumerate(params.get("proposals", [])):
        if item["record_id"] in resolved:
            _fail(
                PROPOSAL_FOR_RESOLVED_RECORD,
                "resolved_by_rules",
                "proposals[%d].record_id" % index,
            )
    return {
        "client_reference": params["client_reference"],
        "start": start,
        "end": end,
        "cutoff": cutoff,
        "expected": expected,
        "records": records,
        "matches": matches,
        "proposals": proposals,
    }


# The overview -----------------------------------------------------------------


def _classify(
    item: Dict[str, Any], matched: List[Dict[str, Any]], proposals: Dict[str, str]
) -> Tuple[Dict[str, Any], Optional[str]]:
    rule_ids = [rule["rule_id"] for rule in matched]
    category = _rule_category(matched)
    reason: Optional[str] = None
    if category is not None:
        basis = BASIS_RULE
        if any(rule["judgment"] for rule in matched):
            reason = RULE_REQUIRES_JUDGMENT
    elif item["record_id"] in proposals:
        category, basis = proposals[item["record_id"]], BASIS_PROPOSAL
        reason = CALLER_PROPOSAL_UNCONFIRMED
    else:
        category, basis = UNCLASSIFIED, BASIS_NONE
        reason = NO_MATCHING_RULE if not matched else CONFLICTING_RULES
    row = {
        "record_id": item["record_id"],
        "source": item["source"],
        "document_type": item["document_type"],
        "category": category,
        "amount": item["amount_text"],
        "currency": item["currency"],
        "basis": basis,
        "rule_ids": rule_ids,
        "requires_judgment": reason is not None,
        "complete": item["complete"],
    }
    return row, reason


def _gaps(request: Dict[str, Any]) -> List[Dict[str, Any]]:
    deliver_by = request["cutoff"].isoformat()
    records = request["records"]

    def gap(document_type, status, record_id, expected):
        return {
            "document_type": document_type,
            "gap_status": status,
            "record_id": record_id,
            "expected": expected,
            "deliver_by": deliver_by,
        }

    gaps = []
    for document_type in request["expected"]:
        of_type = [item for item in records if item["document_type"] == document_type]
        if not of_type:
            gaps.append(gap(document_type, GAP_MISSING, None, True))
        for item in of_type:
            if not item["complete"]:
                gaps.append(gap(document_type, GAP_INCOMPLETE, item["record_id"], True))
    expected = set(request["expected"])
    for item in records:
        if not item["complete"] and item["document_type"] not in expected:
            gaps.append(
                gap(item["document_type"], GAP_INCOMPLETE, item["record_id"], False)
            )
    return gaps


def _totals(ctx: Context, request: Dict[str, Any], rows: List[Dict[str, Any]]):
    sums: Dict[str, List[Decimal]] = {}
    for item, row in zip(request["records"], rows):
        slots = sums.setdefault(item["currency"], [ZERO] * len(TOTAL_CATEGORIES))
        index = TOTAL_CATEGORIES.index(row["category"])
        slots[index] = ctx.add(slots[index], item["amount"])
    totals = []
    for currency in sorted(sums):
        entry: Dict[str, str] = {"currency": currency}
        for index, category in enumerate(TOTAL_CATEGORIES):
            entry[category] = _money(ctx, sums[currency][index])
        totals.append(entry)
    return totals


def _build_overview(ctx: Context, request: Dict[str, Any]) -> Dict[str, Any]:
    rows, judgment_items = [], []
    for item, matched in zip(request["records"], request["matches"]):
        row, reason = _classify(item, matched, request["proposals"])
        rows.append(row)
        if reason is not None:
            judgment_items.append(
                {
                    "record_id": item["record_id"],
                    "reason_code": reason,
                    "reason": JUDGMENT_REASONS[reason],
                }
            )
    gaps = _gaps(request)
    counts = {
        "records": len(rows),
        "resolved_by_rule": sum(1 for row in rows if row["basis"] == BASIS_RULE),
        "proposed": sum(1 for row in rows if row["basis"] == BASIS_PROPOSAL),
        "unresolved": sum(1 for row in rows if row["basis"] == BASIS_NONE),
        "judgment_items": len(judgment_items),
        "missing": sum(1 for gap in gaps if gap["gap_status"] == GAP_MISSING),
        "incomplete": sum(1 for gap in gaps if gap["gap_status"] == GAP_INCOMPLETE),
    }
    return {
        "status": "completed",
        "review_state": REVIEW_STATE,
        "client_reference": request["client_reference"],
        "period": {
            "start": request["start"].isoformat(),
            "end": request["end"].isoformat(),
        },
        "cutoff_date": request["cutoff"].isoformat(),
        "classified_items": rows,
        "missing_documents": gaps,
        "judgment_items": judgment_items,
        "category_totals": _totals(ctx, request, rows),
        "counts": counts,
    }


def _dispatch(params: Any) -> Dict[str, Any]:
    ctx = _context()
    request = _validate(ctx, params)
    return _build_overview(ctx, request)


class TaxpayerPositionAssessmentBuilderSkill(BaseSkill):
    """Builds a client's period overview for a practitioner's review."""

    @property
    def manifest(self) -> Dict[str, Any]:
        return MANIFEST

    def execute(self, params: Dict[str, Any]) -> Dict[str, Any]:
        try:
            return _dispatch(params)
        except _ContractError as error:
            return {
                "status": "error",
                "error": {"code": error.code, "detail": error.detail},
            }
        except Exception as error:
            return {
                "status": "error",
                "error": {
                    "code": INTERNAL_ERROR,
                    "detail": {
                        "reason": "internal_error",
                        "exception": type(error).__name__,
                    },
                },
            }
