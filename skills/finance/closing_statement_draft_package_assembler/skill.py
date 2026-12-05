"""Closing statement draft package assembler.

From an order, title results, fee entries and two boilerplate passages, the
skill computes the buyer and seller charges and dues by fixed formulas per
transaction type, compares them with the order's expected totals, and renders
the requested draft documents from four fixed templates. Each amount line
names its source (its tag; on a due line, the word computed marks the computed
due and the tag names the expected total), the passages are copied verbatim,
slots that a requested document needs and the request does not fill read
[MISSING: ...] and are listed (in the amounts section, an absent deposit or
loan amount reads none), and the signature lines of the fixed text read
[NOT SIGNED]. A package whose totals differ from the expected totals is held;
no figure is changed. The skill signs, routes, stores and deletes nothing: it
returns a routing record for the caller.

execute() is a function of its request alone: no model call, no network, no
clock, no environment and no file access. A request that breaks a rule returns
a code from a closed registry; the checks run in a fixed order and the first
failing check decides the code. An unexpected internal fault returns the
INTERNAL_ERROR envelope.
"""

import re
from datetime import date
from decimal import (
    ROUND_DOWN,
    ROUND_HALF_UP,
    Context,
    Decimal,
    DivisionByZero,
    InvalidOperation,
    Overflow,
)
from typing import Any, Dict, List, Optional, Tuple

from skill_assay.core.base_skill import BaseSkill

REGISTRY_ID = "finance/closing_statement_draft_package_assembler"
VERSION = "0.1.0"
RECONCILE = "reconcile"
ASSEMBLE = "assemble"
ACTIONS = (RECONCILE, ASSEMBLE)

INVALID_REQUEST = "INVALID_REQUEST"
INVALID_DATE = "INVALID_DATE"
INVALID_AMOUNT = "INVALID_AMOUNT"
TRANSACTION_AMOUNTS_INCONSISTENT = "TRANSACTION_AMOUNTS_INCONSISTENT"
UNKNOWN_TEMPLATE = "UNKNOWN_TEMPLATE"
DUPLICATE_TEMPLATE = "DUPLICATE_TEMPLATE"
TEMPLATE_NOT_APPLICABLE = "TEMPLATE_NOT_APPLICABLE"
BOILERPLATE_INVALID = "BOILERPLATE_INVALID"
DUPLICATE_FEE_CODE = "DUPLICATE_FEE_CODE"
FEE_SIDE_NOT_APPLICABLE = "FEE_SIDE_NOT_APPLICABLE"
DUPLICATE_FINDING_CODE = "DUPLICATE_FINDING_CODE"
UNVERIFIED_EXCEPTION = "UNVERIFIED_EXCEPTION"
INTERNAL_ERROR = "INTERNAL_ERROR"

PURCHASE, REFINANCE, TRANSFER = "purchase", "refinance", "transfer"
TRANSACTION_TYPES = (PURCHASE, REFINANCE, TRANSFER)
BUYER, SELLER, SPLIT = "buyer", "seller", "split"
FEE_SIDES = (BUYER, SELLER, SPLIT)
TARGET_SECTIONS = ("exceptions", "requirements", "notes")

# Template id -> (title, transaction types, sections, title sections it carries)
TEMPLATES = {
    "closing_statement": (
        "CLOSING STATEMENT",
        TRANSACTION_TYPES,
        ("TRANSACTION", "AMOUNTS", "CHARGES", "TOTALS", "TITLE", "NOTICES", "STATUS"),
        ("exceptions", "requirements", "notes"),
    ),
    "settlement_summary": (
        "SETTLEMENT SUMMARY",
        TRANSACTION_TYPES,
        ("TOTALS", "CHARGES", "NOTICES", "STATUS"),
        (),
    ),
    "transfer_instrument_draft": (
        "TRANSFER INSTRUMENT",
        (PURCHASE, TRANSFER),
        (
            "PARTIES",
            "PROPERTY",
            "CONSIDERATION",
            "TITLE EXCEPTIONS",
            "EXECUTION",
            "NOTICES",
            "STATUS",
        ),
        ("exceptions", "requirements"),
    ),
    "lender_disclosure_draft": (
        "LENDER DISCLOSURE",
        (PURCHASE, REFINANCE),
        ("LOAN", "BORROWER CHARGES", "TOTALS", "NOTICES", "STATUS"),
        (),
    ),
}
TEMPLATE_IDS = tuple(TEMPLATES)

# Missing items: closed registry, in this order, with fixed texts.
CLOSING_DATE_MISSING = "CLOSING_DATE_MISSING"
PARTY_MISSING = "PARTY_MISSING"
PROPERTY_MISSING = "PROPERTY_MISSING"
LOAN_PRINCIPAL_MISSING = "LOAN_PRINCIPAL_MISSING"
FINDING_NOT_VERIFIED = "FINDING_NOT_VERIFIED"
EXCEPTION_UNPLACED = "EXCEPTION_UNPLACED"
TEXT_CLOSING_DATE = "The closing date is not provided."
TEXT_PARTY = "Party %(role)s is not provided."
TEXT_PROPERTY = "The property description is not provided."
TEXT_LOAN = "The loan principal is not provided."
TEXT_UNVERIFIED = (
    "Title finding %(code)s is not verified and is left out of the documents."
)
TEXT_UNPLACED = (
    "Exception %(code)s targets the %(section)s section, which no requested "
    "document carries."
)

# Fixed document text. Caller text only ever enters as a mapping value.
LINE_ONE = "%(title)s - DRAFT - UNSIGNED - order %(ref)s"
SECTION = "== %(n)d. %(name)s =="
MISSING = "[MISSING: %(ref)s]"
FIELD = "%(label)s: %(value)s"
TAGGED = "%(label)s: %(value)s [%(tag)s]"
FEE_LINE = "%(label)s (%(code)s): %(amount)s - %(side)s [fee_inputs[%(index)d]]"
SPLIT_LINE = (
    "%(label)s (%(code)s): %(amount)s - split: buyer %(buyer)s, seller %(seller)s "
    "[fee_inputs[%(index)d]]"
)
CHARGES_LINE = "%(who)s charges: %(amount)s [computed]"
DUE_LINE = (
    "%(who)s due: computed %(computed)s, expected %(expected)s "
    "[order.expected_totals.%(field)s]"
)
RECONCILED_YES = "Reconciled: yes"
RECONCILED_NO = "Reconciled: no - package held"
TITLE_HEADINGS = {
    "exceptions": "Exceptions:",
    "requirements": "Requirements:",
    "notes": "Notes:",
}
TITLE_ITEM = "- %(code)s: %(summary)s"
TITLE_NONE = "- none"
EXECUTION_LINES = (
    "Grantor signature: [NOT SIGNED]",
    "Grantee signature: [NOT SIGNED]",
    "This instrument is a draft and has not been executed.",
)
LOAN_MISSING = "Loan principal: %(slot)s"
BORROWER_FEE = "%(label)s (%(code)s): %(amount)s [fee_inputs[%(index)d]]"
BORROWER_SPLIT = "%(label)s (%(code)s), buyer share: %(amount)s [fee_inputs[%(index)d]]"
BORROWER_TOTAL = "Total: %(amount)s [computed]"
STATUS_QUEUE = "Prepared for review in queue %(queue)s; not signed and not executed."
STATUS_PACKAGE = "Package status: %(status)s."
NONE_SHOWN = "none"
TAG_AMOUNT = "order.amounts.%s"

READY, HELD = "ready_for_review", "held"

TOP_LEVEL_KEYS = (
    "action",
    "order",
    "title_findings",
    "fee_inputs",
    "templates",
    "boilerplate",
    "review_queue",
    "parties",
    "property_description",
    "retention_days",
)
REQUIRED_KEYS = TOP_LEVEL_KEYS[1:7]
ORDER_KEYS = (
    "order_reference",
    "transaction_type",
    "currency",
    "closing_date",
    "amounts",
    "expected_totals",
)
ORDER_REQUIRED = ("order_reference", "transaction_type", "currency", "amounts")
ORDER_REQUIRED += ("expected_totals",)
AMOUNT_KEYS = ("consideration", "deposits_held", "loan_principal")
TOTAL_KEYS = ("buyer_due", "seller_due")
FEE_KEYS = ("fee_code", "label", "amount", "charged_to")
FINDING_KEYS = ("finding_code", "verified", "summary", "is_exception", "target_section")
PASSAGE_KEYS = ("disclaimer", "limitation")
PARTY_ROLES = ("buyer", "seller", "lender")

AMOUNT = re.compile(r"(0|[1-9][0-9]{0,14})(\.[0-9]{1,2})?", re.ASCII)
SIGNED_AMOUNT = re.compile(r"-?(0|[1-9][0-9]{0,14})(\.[0-9]{1,2})?", re.ASCII)
DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", re.ASCII)
ORDER_REFERENCE = re.compile(r"[A-Z0-9-]{3,32}", re.ASCII)
FINDING_CODE = re.compile(r"[A-Z0-9-]{2,24}", re.ASCII)
FEE_CODE = re.compile(r"[a-z0-9_]{2,32}", re.ASCII)
QUEUE = re.compile(r"[a-z0-9_]{3,40}", re.ASCII)
CURRENCY = re.compile(r"[A-Z]{3}", re.ASCII)
CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]", re.ASCII)
CONTROL_BUT_LINE_FEED = re.compile(r"[\x00-\x09\x0b-\x1f\x7f-\x9f]", re.ASCII)
SURROGATE = re.compile(r"[\ud800-\udfff]", re.ASCII)
CENT = Decimal("0.01")
TWO = Decimal(2)
ZERO = Decimal(0)
MAX_ITEMS = 200
MAX_TEMPLATES = 4
MAX_NAME, MAX_SUMMARY, MAX_LABEL, MAX_PROPERTY, MAX_PASSAGE = 120, 500, 120, 500, 2000
MAX_RETENTION = 3650

PARAMETERS: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "action": {
            "type": "string",
            "enum": list(ACTIONS),
            "description": (
                "reconcile returns the status, the package status and the "
                "reconciliation only; assemble also renders the requested documents."
            ),
        },
        "order": {
            "type": "object",
            "description": (
                "Required. order_reference, transaction_type (purchase, refinance or "
                "transfer), currency, an optional closing_date, amounts "
                "(consideration, optional deposits_held and loan_principal as "
                "decimal strings) and expected_totals (buyer_due and seller_due as "
                "signed decimal strings)."
            ),
        },
        "title_findings": {
            "type": "array",
            "description": (
                "Required. 1 to 200 title results with finding_code, verified, "
                "summary, is_exception and target_section (exceptions, requirements "
                "or notes). An exception must be verified."
            ),
        },
        "fee_inputs": {
            "type": "array",
            "description": (
                "Required. 1 to 200 fees with fee_code, label, amount and charged_to "
                "(buyer, seller or split; only buyer in a refinance)."
            ),
        },
        "templates": {
            "type": "array",
            "description": (
                "Required. 1 to 4 distinct template ids: closing_statement, "
                "settlement_summary, transfer_instrument_draft, "
                "lender_disclosure_draft."
            ),
        },
        "boilerplate": {
            "type": "object",
            "description": (
                "Required. disclaimer and limitation passages, each 1 to 2,000 "
                "characters and not blank (something remains after removing spaces "
                "and line feeds from both ends). Line feeds are allowed; any other "
                "control character (U+0000 to U+001F and U+007F to U+009F) is not, "
                "nor is an unpaired surrogate (U+D800 to U+DFFF); U+2028 and U+2029 "
                "are accepted as content. Copied verbatim into every document."
            ),
        },
        "review_queue": {
            "type": "string",
            "description": "Required. The review queue named in the routing record.",
        },
        "parties": {
            "type": "object",
            "description": (
                "Optional. buyer, seller and lender names; in a refinance buyer "
                "names the borrower."
            ),
        },
        "property_description": {
            "type": "string",
            "description": (
                "Optional. One line of 1 to 500 characters, not spaces only, with no "
                "control character (U+0000 to U+001F and U+007F to U+009F, so no line "
                "feed) and no unpaired surrogate (U+D800 to U+DFFF); U+2028 and "
                "U+2029 are accepted as content."
            ),
        },
        "retention_days": {
            "type": "integer",
            "description": (
                "Optional. A JSON integer from 1 to 3,650, written without a fraction "
                "or an exponent; echoed in the routing record only."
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


# Field rules ------------------------------------------------------------------


def _text(value: Any, pattern, code: str, path: str) -> str:
    if not isinstance(value, str):
        _fail(code, "wrong_type", path)
    if not pattern.fullmatch(value):
        _fail(code, "invalid_value", path)
    return value


def _choice(value: Any, choices, code: str, path: str) -> str:
    if not isinstance(value, str):
        _fail(code, "wrong_type", path)
    if value not in choices:
        _fail(code, "invalid_value", path)
    return value


def _flag(value: Any, code: str, path: str) -> bool:
    if not isinstance(value, bool):
        _fail(code, "wrong_type", path)
    return value


def _free_text(value: Any, code: str, path: str, limit: int, controls) -> str:
    """One-line text (controls = CONTROL) or a passage (controls without line feed)."""
    if not isinstance(value, str):
        _fail(code, "wrong_type", path)
    if value == "":
        _fail(code, "invalid_value", path)
    if len(value) > limit:
        _fail(code, "too_long", path, limit)
    if controls.search(value) or SURROGATE.search(value) or value.strip(" \n") == "":
        _fail(code, "invalid_value", path)
    return value


def _keys(item: Dict[str, Any], allowed, required, code: str, path: str) -> None:
    for key in item:
        if key not in allowed:
            _fail(code, "unknown_field", path)
    for key in required:
        if key not in item:
            _fail(code, "missing_field", "%s.%s" % (path, key))


def _object(item: Any, code: str, path: str) -> Dict[str, Any]:
    if not isinstance(item, dict):
        _fail(code, "not_an_object", path)
    return item


def _size(items: List[Any], path: str, high: int) -> None:
    if not items:
        _fail(INVALID_REQUEST, "too_few_items", path, 1)
    if len(items) > high:
        _fail(INVALID_REQUEST, "too_many_items", path, high)


def _parse_date(value: Any, path: str) -> date:
    if not isinstance(value, str):
        _fail(INVALID_DATE, "wrong_type", path)
    if not DATE.fullmatch(value):
        _fail(INVALID_DATE, "invalid_value", path)
    try:
        return date(int(value[0:4]), int(value[5:7]), int(value[8:10]))
    except ValueError:
        _fail(INVALID_DATE, "invalid_value", path)


def _is_integer(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


# Checks 1 to 14: the request, the order, the templates and the boilerplate ---


def _check_request(params: Any) -> None:
    if not isinstance(params, dict):
        _fail(INVALID_REQUEST, "not_an_object")
    if "action" not in params:
        _fail(INVALID_REQUEST, "missing_field", "action")
    _choice(params["action"], ACTIONS, INVALID_REQUEST, "action")
    for key in params:
        if key not in TOP_LEVEL_KEYS:
            _fail(INVALID_REQUEST, "unknown_field")
    for key in REQUIRED_KEYS:
        if key not in params:
            _fail(INVALID_REQUEST, "missing_field", key)
    kinds = (
        ("order", dict),
        ("title_findings", list),
        ("fee_inputs", list),
        ("templates", list),
        ("boilerplate", dict),
        ("parties", dict),
        ("property_description", str),
    )
    for key, kind in kinds:
        if key in params and not isinstance(params[key], kind):
            _fail(INVALID_REQUEST, "wrong_type", key)
    if "retention_days" in params and not _is_integer(params["retention_days"]):
        _fail(INVALID_REQUEST, "wrong_type", "retention_days")


def _check_order(ctx: Context, order: Dict[str, Any]) -> Dict[str, Any]:
    _keys(order, ORDER_KEYS, ORDER_REQUIRED, INVALID_REQUEST, "order")
    for key, allowed, required in (
        ("amounts", AMOUNT_KEYS, ("consideration",)),
        ("expected_totals", TOTAL_KEYS, TOTAL_KEYS),
    ):
        path = "order." + key
        if not isinstance(order[key], dict):
            _fail(INVALID_REQUEST, "wrong_type", path)
        _keys(order[key], allowed, required, INVALID_REQUEST, path)
    reference = _text(
        order["order_reference"],
        ORDER_REFERENCE,
        INVALID_REQUEST,
        "order.order_reference",
    )
    kind = _choice(
        order["transaction_type"],
        TRANSACTION_TYPES,
        INVALID_REQUEST,
        "order.transaction_type",
    )
    currency = _text(order["currency"], CURRENCY, INVALID_REQUEST, "order.currency")
    closing = None
    if "closing_date" in order:
        closing = _parse_date(order["closing_date"], "order.closing_date")
    amounts: Dict[str, Optional[Decimal]] = {}
    for key in AMOUNT_KEYS:
        amounts[key] = None
        if key in order["amounts"]:
            path = TAG_AMOUNT % key
            text = _text(order["amounts"][key], AMOUNT, INVALID_AMOUNT, path)
            amounts[key] = ctx.create_decimal(text)
    expected = {}
    for key in TOTAL_KEYS:
        path = "order.expected_totals." + key
        text = _text(order["expected_totals"][key], SIGNED_AMOUNT, INVALID_AMOUNT, path)
        expected[key] = ctx.create_decimal(text)
    if kind == REFINANCE:
        for key in ("consideration", "deposits_held"):
            if amounts[key] is not None and not amounts[key].is_zero():
                _fail(TRANSACTION_AMOUNTS_INCONSISTENT, "not_zero", TAG_AMOUNT % key)
    return {
        "reference": reference,
        "kind": kind,
        "currency": currency,
        "closing": closing,
        "amounts": amounts,
        "expected": expected,
    }


def _check_templates(templates: List[Any], kind: str) -> List[str]:
    if not templates:
        _fail(INVALID_REQUEST, "too_few_items", "templates", 1)
    if len(templates) > MAX_TEMPLATES:
        _fail(INVALID_REQUEST, "too_many_items", "templates", MAX_TEMPLATES)
    for index, entry in enumerate(templates):
        if not isinstance(entry, str):
            _fail(INVALID_REQUEST, "wrong_type", "templates[%d]" % index)
        if SURROGATE.search(entry):
            _fail(INVALID_REQUEST, "invalid_value", "templates[%d]" % index)
    for index, entry in enumerate(templates):
        if entry not in TEMPLATES:
            _fail(UNKNOWN_TEMPLATE, "invalid_value", "templates[%d]" % index)
    for index, entry in enumerate(templates):
        if entry in templates[:index]:
            _fail(DUPLICATE_TEMPLATE, "duplicate", "templates[%d]" % index)
    for index, entry in enumerate(templates):
        if kind not in TEMPLATES[entry][1]:
            _fail(TEMPLATE_NOT_APPLICABLE, "not_applicable", "templates[%d]" % index)
    return list(templates)


def _check_boilerplate(boilerplate: Dict[str, Any]) -> Tuple[str, str]:
    _keys(boilerplate, PASSAGE_KEYS, PASSAGE_KEYS, BOILERPLATE_INVALID, "boilerplate")
    passages = [
        _free_text(
            boilerplate[key],
            BOILERPLATE_INVALID,
            "boilerplate." + key,
            MAX_PASSAGE,
            CONTROL_BUT_LINE_FEED,
        )
        for key in PASSAGE_KEYS
    ]
    return passages[0], passages[1]


# Checks 15 to 22: fees, findings and the optional fields ---------------------


def _check_fees(ctx: Context, fees: List[Any], kind: str) -> List[Dict[str, Any]]:
    _size(fees, "fee_inputs", MAX_ITEMS)
    parsed = []
    for index, item in enumerate(fees):
        path = "fee_inputs[%d]" % index
        _keys(
            _object(item, INVALID_REQUEST, path),
            FEE_KEYS,
            FEE_KEYS,
            INVALID_REQUEST,
            path,
        )
        code = _text(item["fee_code"], FEE_CODE, INVALID_REQUEST, path + ".fee_code")
        label = _free_text(
            item["label"], INVALID_REQUEST, path + ".label", MAX_LABEL, CONTROL
        )
        side = _choice(
            item["charged_to"], FEE_SIDES, INVALID_REQUEST, path + ".charged_to"
        )
        amount = _text(item["amount"], AMOUNT, INVALID_AMOUNT, path + ".amount")
        if code in [other["code"] for other in parsed]:
            _fail(DUPLICATE_FEE_CODE, "duplicate", path + ".fee_code")
        if kind == REFINANCE and side != BUYER:
            _fail(FEE_SIDE_NOT_APPLICABLE, "not_applicable", path + ".charged_to")
        parsed.append(
            {
                "code": code,
                "label": label,
                "side": side,
                "amount": ctx.create_decimal(amount),
            }
        )
    return parsed


def _check_findings(findings: List[Any]) -> List[Dict[str, Any]]:
    _size(findings, "title_findings", MAX_ITEMS)
    parsed: List[Dict[str, Any]] = []
    for index, item in enumerate(findings):
        path = "title_findings[%d]" % index
        _keys(
            _object(item, INVALID_REQUEST, path),
            FINDING_KEYS,
            FINDING_KEYS,
            INVALID_REQUEST,
            path,
        )
        finding = {
            "code": _text(
                item["finding_code"],
                FINDING_CODE,
                INVALID_REQUEST,
                path + ".finding_code",
            ),
            "verified": _flag(item["verified"], INVALID_REQUEST, path + ".verified"),
            "summary": _free_text(
                item["summary"],
                INVALID_REQUEST,
                path + ".summary",
                MAX_SUMMARY,
                CONTROL,
            ),
            "exception": _flag(
                item["is_exception"], INVALID_REQUEST, path + ".is_exception"
            ),
            "section": _choice(
                item["target_section"],
                TARGET_SECTIONS,
                INVALID_REQUEST,
                path + ".target_section",
            ),
        }
        if finding["code"] in [other["code"] for other in parsed]:
            _fail(DUPLICATE_FINDING_CODE, "duplicate", path + ".finding_code")
        if finding["exception"] and not finding["verified"]:
            _fail(UNVERIFIED_EXCEPTION, "unverified_exception", path + ".verified")
        parsed.append(finding)
    return parsed


def _check_optional(params: Dict[str, Any]) -> Dict[str, Any]:
    parties = params.get("parties", {})
    for key in parties:
        if key not in PARTY_ROLES:
            _fail(INVALID_REQUEST, "unknown_field", "parties")
    names = {}
    for role in PARTY_ROLES:
        if role in parties:
            names[role] = _free_text(
                parties[role], INVALID_REQUEST, "parties." + role, MAX_NAME, CONTROL
            )
    prop = None
    if "property_description" in params:
        prop = _free_text(
            params["property_description"],
            INVALID_REQUEST,
            "property_description",
            MAX_PROPERTY,
            CONTROL,
        )
    retention = params.get("retention_days")
    if retention is not None and not 1 <= retention <= MAX_RETENTION:
        _fail(INVALID_REQUEST, "invalid_value", "retention_days")
    return {"parties": names, "property": prop, "retention": retention}


def _validate(ctx: Context, params: Any) -> Dict[str, Any]:
    _check_request(params)
    request = _check_order(ctx, params["order"])
    request["action"] = params["action"]
    request["templates"] = _check_templates(params["templates"], request["kind"])
    request["passages"] = _check_boilerplate(params["boilerplate"])
    request["queue"] = _text(
        params["review_queue"], QUEUE, INVALID_REQUEST, "review_queue"
    )
    request["fees"] = _check_fees(ctx, params["fee_inputs"], request["kind"])
    request["findings"] = _check_findings(params["title_findings"])
    request.update(_check_optional(params))
    return request


# Reconciliation -----------------------------------------------------------------


def _plain(ctx: Context, value: Decimal) -> str:
    """Two decimals and a leading minus sign when negative; never -0.00."""
    rounded = ctx.quantize(value, CENT)
    if rounded.is_zero():
        return "0.00"
    return ctx.to_sci_string(rounded)


def _money(ctx: Context, value: Decimal, currency: str) -> str:
    """Document form: thousands separators and the currency code."""
    text = _plain(ctx, value)
    sign = "-" if text.startswith("-") else ""
    whole, cents = text.lstrip("-").split(".")
    groups = []
    while len(whole) > 3:
        groups = [whole[-3:]] + groups
        whole = whole[:-3]
    return "%s%s.%s %s" % (sign, ",".join([whole] + groups), cents, currency)


def _equal(ctx: Context, left: Decimal, right: Decimal) -> bool:
    return ctx.compare(left, right).is_zero()


def _reconcile(ctx: Context, request: Dict[str, Any]) -> Dict[str, Any]:
    buyer_charges, seller_charges = ZERO, ZERO
    shares = []
    for fee in request["fees"]:
        buyer, seller = ZERO, ZERO
        if fee["side"] == BUYER:
            buyer = fee["amount"]
        elif fee["side"] == SELLER:
            seller = fee["amount"]
        else:
            half = ctx.divide(fee["amount"], TWO)
            seller = half.quantize(CENT, rounding=ROUND_DOWN, context=ctx)
            buyer = ctx.subtract(fee["amount"], seller)
        shares.append((buyer, seller))
        buyer_charges = ctx.add(buyer_charges, buyer)
        seller_charges = ctx.add(seller_charges, seller)
    amounts = request["amounts"]
    if request["kind"] == REFINANCE:
        seller_charges, buyer_due, seller_due = ZERO, buyer_charges, ZERO
    else:
        buyer_due = amounts["consideration"]
        for key in ("loan_principal", "deposits_held"):
            if amounts[key] is not None:
                buyer_due = ctx.subtract(buyer_due, amounts[key])
        buyer_due = ctx.add(buyer_due, buyer_charges)
        seller_due = ctx.subtract(amounts["consideration"], seller_charges)
    expected = request["expected"]
    discrepancies = []
    for figure, computed in (("buyer_due", buyer_due), ("seller_due", seller_due)):
        if not _equal(ctx, computed, expected[figure]):
            discrepancies.append(
                {
                    "figure": figure,
                    "expected_value": _plain(ctx, expected[figure]),
                    "computed_value": _plain(ctx, computed),
                    "difference": _plain(ctx, ctx.subtract(computed, expected[figure])),
                }
            )
    return {
        "shares": shares,
        "values": {
            "buyer_charges": buyer_charges,
            "seller_charges": seller_charges,
            "buyer_due": buyer_due,
            "seller_due": seller_due,
        },
        "status": HELD if discrepancies else READY,
        "reconciliation": {
            "balanced": not discrepancies,
            "computed_buyer_due": _plain(ctx, buyer_due),
            "computed_seller_due": _plain(ctx, seller_due),
            "expected_buyer_due": _plain(ctx, expected["buyer_due"]),
            "expected_seller_due": _plain(ctx, expected["seller_due"]),
            "buyer_charges": _plain(ctx, buyer_charges),
            "seller_charges": _plain(ctx, seller_charges),
            "discrepancies": discrepancies,
        },
    }


# Documents ----------------------------------------------------------------------


class _Document:
    """The lines of one document and the missing slots met while writing them."""

    def __init__(self, ctx: Context, request: Dict[str, Any], rec: Dict[str, Any]):
        self.ctx, self.request, self.rec = ctx, request, rec
        self.lines: List[str] = []
        self.slots: List[str] = []

    def add(self, template: str, values: Optional[Dict[str, Any]] = None) -> None:
        self.lines.append(template % values if values is not None else template)

    def slot(self, ref: str) -> str:
        if ref not in self.slots:
            self.slots.append(ref)
        return MISSING % {"ref": ref}

    def money(self, value: Decimal) -> str:
        return _money(self.ctx, value, self.request["currency"])

    def party(self, label: str, role: str) -> None:
        name = self.request["parties"].get(role)
        value = name if name is not None else self.slot("parties." + role)
        self.add(FIELD, {"label": label, "value": value})

    def closing_date(self, label: str) -> None:
        closing = self.request["closing"]
        value = (
            closing.isoformat() if closing is not None else self.slot("closing_date")
        )
        self.add(FIELD, {"label": label, "value": value})

    def property(self, label: str) -> None:
        prop = self.request["property"]
        value = prop if prop is not None else self.slot("property_description")
        self.add(FIELD, {"label": label, "value": value})

    def amount(self, label: str, key: str) -> None:
        value = self.request["amounts"][key]
        shown = self.money(value) if value is not None else NONE_SHOWN
        self.add(TAGGED, {"label": label, "value": shown, "tag": TAG_AMOUNT % key})


def _refinance(doc: _Document) -> bool:
    return doc.request["kind"] == REFINANCE


def _section_transaction(doc: _Document) -> None:
    doc.add(FIELD, {"label": "Transaction type", "value": doc.request["kind"]})
    doc.add(FIELD, {"label": "Currency", "value": doc.request["currency"]})
    doc.closing_date("Closing date")
    doc.property("Property")
    if _refinance(doc):
        doc.party("Borrower", "buyer")
        doc.party("Lender", "lender")
    else:
        doc.party("Buyer", "buyer")
        doc.party("Seller", "seller")


def _section_amounts(doc: _Document) -> None:
    doc.amount("Consideration", "consideration")
    doc.amount("Deposits held", "deposits_held")
    doc.amount("Loan principal", "loan_principal")


def _section_charges(doc: _Document) -> None:
    for index, fee in enumerate(doc.request["fees"]):
        values = {
            "label": fee["label"],
            "code": fee["code"],
            "amount": doc.money(fee["amount"]),
            "index": index,
        }
        if fee["side"] == SPLIT:
            buyer, seller = doc.rec["shares"][index]
            values.update({"buyer": doc.money(buyer), "seller": doc.money(seller)})
            doc.add(SPLIT_LINE, values)
        else:
            side = "borrower" if _refinance(doc) else fee["side"]
            values["side"] = side
            doc.add(FEE_LINE, values)


def _due(doc: _Document, who: str, field: str) -> None:
    computed = doc.money(doc.rec["values"][field])
    expected = doc.money(doc.request["expected"][field])
    doc.add(
        DUE_LINE,
        {"who": who, "computed": computed, "expected": expected, "field": field},
    )


def _reconciled(doc: _Document) -> None:
    doc.add(RECONCILED_YES if doc.rec["status"] == READY else RECONCILED_NO)


def _section_totals(doc: _Document) -> None:
    who = "Borrower" if _refinance(doc) else "Buyer"
    values = doc.rec["values"]
    doc.add(CHARGES_LINE, {"who": who, "amount": doc.money(values["buyer_charges"])})
    if not _refinance(doc):
        doc.add(
            CHARGES_LINE,
            {"who": "Seller", "amount": doc.money(values["seller_charges"])},
        )
    _due(doc, who, "buyer_due")
    _due(doc, "Seller", "seller_due")
    _reconciled(doc)


def _section_lender_totals(doc: _Document) -> None:
    who = "Borrower" if _refinance(doc) else "Buyer"
    amount = doc.money(doc.rec["values"]["buyer_charges"])
    doc.add(CHARGES_LINE, {"who": who, "amount": amount})
    _due(doc, who, "buyer_due")
    _reconciled(doc)


def _title_lists(doc: _Document, sections) -> None:
    for section in sections:
        doc.add(TITLE_HEADINGS[section])
        items = [
            finding
            for finding in doc.request["findings"]
            if finding["verified"] and finding["section"] == section
        ]
        for finding in items:
            doc.add(
                TITLE_ITEM, {"code": finding["code"], "summary": finding["summary"]}
            )
        if not items:
            doc.add(TITLE_NONE)


def _section_parties(doc: _Document) -> None:
    doc.party("Grantor (seller)", "seller")
    doc.party("Grantee (buyer)", "buyer")


def _section_consideration(doc: _Document) -> None:
    doc.amount("Consideration", "consideration")
    doc.closing_date("Date")


def _section_loan(doc: _Document) -> None:
    doc.party("Lender", "lender")
    doc.party("Borrower", "buyer")
    principal = doc.request["amounts"]["loan_principal"]
    if principal is None or principal.is_zero():
        doc.add(LOAN_MISSING, {"slot": doc.slot(TAG_AMOUNT % "loan_principal")})
    else:
        doc.amount("Loan principal", "loan_principal")


def _section_borrower_charges(doc: _Document) -> None:
    for index, fee in enumerate(doc.request["fees"]):
        values = {"label": fee["label"], "code": fee["code"], "index": index}
        if fee["side"] == BUYER:
            doc.add(BORROWER_FEE, dict(values, amount=doc.money(fee["amount"])))
        elif fee["side"] == SPLIT:
            share = doc.money(doc.rec["shares"][index][0])
            doc.add(BORROWER_SPLIT, dict(values, amount=share))
    total = doc.money(doc.rec["values"]["buyer_charges"])
    doc.add(BORROWER_TOTAL, {"amount": total})


def _section_notices(doc: _Document) -> None:
    for passage in doc.request["passages"]:
        doc.add(passage)


def _section_status(doc: _Document) -> None:
    doc.add(STATUS_QUEUE, {"queue": doc.request["queue"]})
    doc.add(STATUS_PACKAGE, {"status": doc.rec["status"]})


def _render(
    ctx: Context, request: Dict[str, Any], rec: Dict[str, Any], template_id: str
):
    title, _, sections, _ = TEMPLATES[template_id]
    doc = _Document(ctx, request, rec)
    doc.add(LINE_ONE, {"title": title, "ref": request["reference"]})
    for number, name in enumerate(sections, 1):
        doc.add(SECTION, {"n": number, "name": name})
        if name == "TRANSACTION":
            _section_transaction(doc)
        elif name == "AMOUNTS":
            _section_amounts(doc)
        elif name == "CHARGES":
            _section_charges(doc)
        elif name == "TOTALS" and template_id == "lender_disclosure_draft":
            _section_lender_totals(doc)
        elif name == "TOTALS":
            _section_totals(doc)
        elif name == "TITLE":
            _title_lists(doc, TARGET_SECTIONS)
        elif name == "TITLE EXCEPTIONS":
            _title_lists(doc, TARGET_SECTIONS[:2])
        elif name == "PARTIES":
            _section_parties(doc)
        elif name == "PROPERTY":
            doc.property("Description")
        elif name == "CONSIDERATION":
            _section_consideration(doc)
        elif name == "EXECUTION":
            for line in EXECUTION_LINES:
                doc.add(line)
        elif name == "LOAN":
            _section_loan(doc)
        elif name == "BORROWER CHARGES":
            _section_borrower_charges(doc)
        elif name == "NOTICES":
            _section_notices(doc)
        else:
            _section_status(doc)
    return {
        "template_id": template_id,
        "title": title,
        "body": "\n".join(doc.lines),
        "section_count": len(sections),
        "boilerplate_attached": True,
        "missing_slots": doc.slots,
    }


def _missing_items(
    request: Dict[str, Any], documents, placements
) -> List[Dict[str, str]]:
    slots: List[str] = []
    for document in documents:
        slots.extend(ref for ref in document["missing_slots"] if ref not in slots)
    items = []
    if "closing_date" in slots:
        items.append(
            {
                "code": CLOSING_DATE_MISSING,
                "ref": "closing_date",
                "text": TEXT_CLOSING_DATE,
            }
        )
    for ref in slots:
        if ref.startswith("parties."):
            text = TEXT_PARTY % {"role": ref[len("parties.") :]}
            items.append({"code": PARTY_MISSING, "ref": ref, "text": text})
    if "property_description" in slots:
        items.append(
            {
                "code": PROPERTY_MISSING,
                "ref": "property_description",
                "text": TEXT_PROPERTY,
            }
        )
    loan_ref = TAG_AMOUNT % "loan_principal"
    if loan_ref in slots:
        items.append(
            {"code": LOAN_PRINCIPAL_MISSING, "ref": loan_ref, "text": TEXT_LOAN}
        )
    for finding in request["findings"]:
        if not finding["verified"]:
            text = TEXT_UNVERIFIED % {"code": finding["code"]}
            items.append(
                {"code": FINDING_NOT_VERIFIED, "ref": finding["code"], "text": text}
            )
    for placement in placements:
        if not placement["documents"]:
            values = {
                "code": placement["finding_code"],
                "section": placement["section"],
            }
            items.append(
                {
                    "code": EXCEPTION_UNPLACED,
                    "ref": placement["finding_code"],
                    "text": TEXT_UNPLACED % values,
                }
            )
    return items


def _assemble(
    ctx: Context, request: Dict[str, Any], rec: Dict[str, Any]
) -> Dict[str, Any]:
    documents = [
        _render(ctx, request, rec, template_id) for template_id in request["templates"]
    ]
    placements = [
        {
            "finding_code": finding["code"],
            "section": finding["section"],
            "documents": [
                template_id
                for template_id in request["templates"]
                if finding["section"] in TEMPLATES[template_id][3]
            ],
        }
        for finding in request["findings"]
        if finding["exception"]
    ]
    return {
        "status": "completed",
        "package_status": rec["status"],
        "documents": documents,
        "reconciliation": rec["reconciliation"],
        "missing_items": _missing_items(request, documents, placements),
        "exception_placements": placements,
        "review_routing": {
            "queue": request["queue"],
            "package_status": rec["status"],
            "signature_status": "unsigned",
            "package_ref": request["reference"],
            "retention_days": request["retention"],
        },
    }


def _dispatch(params: Any) -> Dict[str, Any]:
    ctx = _context()
    request = _validate(ctx, params)
    rec = _reconcile(ctx, request)
    if request["action"] == RECONCILE:
        return {
            "status": "completed",
            "package_status": rec["status"],
            "reconciliation": rec["reconciliation"],
        }
    return _assemble(ctx, request, rec)


class ClosingStatementDraftPackageAssemblerSkill(BaseSkill):
    """Reconciles a closing order and assembles its unsigned draft documents."""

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
