# SPDX-License-Identifier: MIT
"""Prepare a batch of planned literature and sample dispatches under an exclusion rule \
and a sample budget, and release its dispatch instructions and log entries on a \
recorded approval of that exact batch."""

import hashlib
import re
from datetime import date
from decimal import (
    Context,
    Decimal,
    ROUND_DOWN,
    ROUND_HALF_UP,
    InvalidOperation,
    DivisionByZero,
    Overflow,
)

from skill_assay.core.base_skill import BaseSkill

PARAMETERS = {
    "type": "object",
    "properties": {
        "action": {
            "type": "string",
            "enum": ["prepare", "release"],
            "description": "Required; `prepare` or `release`.",
        },
        "dispatch_date": {
            "type": "string",
            "description": "Required; the scheduled date of the batch, a calendar date.",
        },
        "budget": {
            "type": "object",
            "description": (
                "Required; an object with exactly the keys `income_base` (a money amount above zero), "
                "`planned_share_percent` (a percentage), `spend_to_date` (a money amount: the sample "
                "spend already booked against this budget) and `currency` (three uppercase ASCII "
                "letters; every money amount of the request is in this currency)."
            ),
        },
        "exclusion_rule": {
            "type": "object",
            "description": (
                "Required; an object with exactly the keys `attribute` (an attribute name) and "
                "`disqualifying_values` (a list of 1 to 20 one-line texts)."
            ),
        },
        "recipients": {
            "type": "array",
            "description": (
                "Required; a list of 1 to 500 objects, each with exactly the keys `recipient_id` (an "
                "identifier, unique among the recipients) and `attributes` (an object of 0 to 20 "
                "entries, each key an attribute name and each value a one-line text)."
            ),
        },
        "items": {
            "type": "array",
            "description": (
                "Required; a list of 1 to 200 objects, each with exactly the keys `item_id` (an "
                "identifier, unique among the items), `kind` (`printed_literature`, "
                "`digital_literature` or `sample`) and `unit_cost` (a money amount)."
            ),
        },
        "planned_dispatches": {
            "type": "array",
            "description": (
                "Required; a list of 1 to 1000 objects, each with exactly the keys `line_id` (an "
                "identifier, unique among the planned lines), `recipient_id` and `item_id` (identifiers "
                "of a listed recipient and a listed item) and `quantity` (a JSON integer from 1 to "
                "10000, written without a fraction or an exponent); the batch keeps this order."
            ),
        },
        "approval": {
            "type": "object",
            "description": (
                "Required with `release` and refused with `prepare`; an object with exactly the keys "
                "`batch_reference` (a batch reference), `decision` (`approved` or `rejected`) and "
                "`approver_ref` (an identifier of the operator who decided)."
            ),
        },
        "release_timestamp": {
            "type": "string",
            "description": (
                "Required with `release` and refused with `prepare`; a UTC time stamp, copied to every "
                "log entry as supplied."
            ),
        },
    },
    "required": ["action"],
    "additionalProperties": False,
}
MANIFEST = {
    "name": "office/scheduled_literature_sample_dispatch",
    "version": "0.1.0",
    "parameters": PARAMETERS,
}


class _Violation(Exception):
    def __init__(self, code, reason, path=None):
        super().__init__(code)
        self.code = code
        self.detail = {"reason": reason}
        if path is not None:
            self.detail["path"] = path


def _invalid(reason, path=None):
    raise _Violation("INVALID_REQUEST", reason, path)


def _require(value, kind, path):
    if type(value) is not kind:
        _invalid("invalid_type", path)


def _object(value, path, fields, optional=(), forbidden=()):
    if path is None and not isinstance(value, dict):
        _invalid("parameters_not_object")
    _require(value, dict, path)
    if any(key not in fields for key in value):
        _invalid("unknown_key", path)
    for key, check in fields.items():
        location = f"{path}.{key}" if path else key
        if key in forbidden:
            if key in value:
                _invalid("field_not_allowed", location)
        elif key in value:
            check(value[key], location)
        elif key not in optional:
            _invalid("missing_field", location)


def _array(check, low, high):
    def validate(values, path):
        _require(values, list, path)
        if not low <= len(values) <= high:
            _invalid("out_of_range", path)
        for i, item in enumerate(values):
            check(item, f"{path}[{i}]")

    return validate


def _string(value, path):
    _require(value, str, path)


def _choice(choices, reason="invalid_value"):
    def validate(value, path):
        _string(value, path)
        if value not in choices:
            _invalid(reason, path)

    return validate


def _matching(pattern):
    def validate(value, path):
        _string(value, path)
        if not pattern.fullmatch(value):
            _invalid("invalid_value", path)

    return validate


_identifier = _matching(re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,39}", re.ASCII))
_currency = _matching(re.compile(r"[A-Z]{3}", re.ASCII))
_AMOUNT = re.compile(r"(0|[1-9][0-9]{0,11})(\.[0-9]{1,2})?", re.ASCII)
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", re.ASCII)


def _date(text, path, reason="invalid_date"):
    if _DATE.fullmatch(text):
        try:
            return date(int(text[:4]), int(text[5:7]), int(text[8:]))
        except ValueError:
            pass
    raise _Violation("INVALID_DATE", reason, path)


def _unique(rows, key, path):
    seen = set()
    for i, row in enumerate(rows):
        if row[key] in seen:
            raise _Violation(
                "DUPLICATE_IDENTIFIER", "duplicate_id", f"{path}[{i}].{key}"
            )
        seen.add(row[key])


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


def _money(ctx, amount):
    return ctx.to_sci_string(amount.quantize(Decimal("0.01"), context=ctx))


_ATTRIBUTE = re.compile(r"[a-z][a-z0-9_]{0,39}", re.ASCII)
_REFERENCE = re.compile(r"SDB-[0-9a-f]{16}", re.ASCII)
_PERCENT = re.compile(r"(0|[1-9][0-9]{0,2})(\.[0-9]{1,2})?", re.ASCII)
_TEXT = re.compile(r"[^\x00-\x1f\x7f-\x9f\ud800-\udfff]{1,64}", re.ASCII)
_STAMP = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", re.ASCII)
_FOLD = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz")


def _text(value, path):
    _string(value, path)
    if not _TEXT.fullmatch(value) or not value.strip(" "):
        _invalid("invalid_value", path)


def _budget(value, path):
    _object(
        value,
        path,
        {
            "income_base": _string,
            "planned_share_percent": _string,
            "spend_to_date": _string,
            "currency": _currency,
        },
    )


def _rule(value, path):
    _object(
        value,
        path,
        {
            "attribute": _matching(_ATTRIBUTE),
            "disqualifying_values": _array(_text, 1, 20),
        },
    )


def _attributes(value, path):
    _require(value, dict, path)
    if not 0 <= len(value) <= 20:
        _invalid("out_of_range", path)
    for name, item in value.items():
        if not isinstance(name, str) or not _ATTRIBUTE.fullmatch(name):
            _invalid("invalid_value", path)
        _text(item, path)


def _recipient(value, path):
    _object(value, path, {"recipient_id": _identifier, "attributes": _attributes})


def _item(value, path):
    _object(
        value,
        path,
        {
            "item_id": _identifier,
            "kind": _choice(("printed_literature", "digital_literature", "sample")),
            "unit_cost": _string,
        },
    )


def _quantity(value, path):
    _require(value, int, path)
    if not 1 <= value <= 10000:
        _invalid("out_of_range", path)


def _planned(value, path):
    _object(
        value,
        path,
        {
            "line_id": _identifier,
            "recipient_id": _identifier,
            "item_id": _identifier,
            "quantity": _quantity,
        },
    )


def _approval(value, path):
    _object(
        value,
        path,
        {
            "batch_reference": _matching(_REFERENCE),
            "decision": _choice(("approved", "rejected")),
            "approver_ref": _identifier,
        },
    )


def _shape(params):
    prepare = isinstance(params, dict) and params.get("action") == "prepare"
    _object(
        params,
        None,
        {
            "action": _choice(("prepare", "release"), "unknown_action"),
            "dispatch_date": _string,
            "budget": _budget,
            "exclusion_rule": _rule,
            "recipients": _array(_recipient, 1, 500),
            "items": _array(_item, 1, 200),
            "planned_dispatches": _array(_planned, 1, 1000),
            "approval": _approval,
            "release_timestamp": _string,
        },
        forbidden=("approval", "release_timestamp") if prepare else (),
    )


def _dates(params):
    day = _date(params["dispatch_date"], "dispatch_date")
    if "release_timestamp" in params:
        stamp = params["release_timestamp"]
        if not _STAMP.fullmatch(stamp):
            raise _Violation("INVALID_DATE", "invalid_timestamp", "release_timestamp")
        _date(stamp[:10], "release_timestamp", "invalid_timestamp")
        if int(stamp[11:13]) > 23 or int(stamp[14:16]) > 59 or int(stamp[17:19]) > 59:
            raise _Violation("INVALID_DATE", "invalid_timestamp", "release_timestamp")
    return day.isoformat()


def _amounts(params, ctx):
    budget = params["budget"]
    for key in ("income_base", "planned_share_percent", "spend_to_date"):
        text = budget[key]
        pattern = _PERCENT if key == "planned_share_percent" else _AMOUNT
        if not pattern.fullmatch(text):
            raise _Violation("INVALID_AMOUNT", "invalid_amount", "budget." + key)
        if key == "income_base" and Decimal(text).is_zero():
            raise _Violation("INVALID_AMOUNT", "out_of_range", "budget.income_base")
        if (
            key == "planned_share_percent"
            and ctx.compare_signal(Decimal("100"), Decimal(text)).is_signed()
        ):
            raise _Violation(
                "INVALID_AMOUNT", "out_of_range", "budget.planned_share_percent"
            )
    for i, item in enumerate(params["items"]):
        if not _AMOUNT.fullmatch(item["unit_cost"]):
            raise _Violation(
                "INVALID_AMOUNT", "invalid_amount", f"items[{i}].unit_cost"
            )


def _duplicates(params):
    _unique(params["recipients"], "recipient_id", "recipients")
    _unique(params["items"], "item_id", "items")
    _unique(params["planned_dispatches"], "line_id", "planned_dispatches")


def _recipients(lines, recipients):
    for i, row in enumerate(lines):
        if row["recipient_id"] not in recipients:
            raise _Violation(
                "UNKNOWN_RECIPIENT",
                "unknown_recipient",
                f"planned_dispatches[{i}].recipient_id",
            )


def _items(lines, items):
    for i, row in enumerate(lines):
        if row["item_id"] not in items:
            raise _Violation(
                "UNKNOWN_ITEM", "unknown_item", f"planned_dispatches[{i}].item_id"
            )


def _eligibility(lines, recipients, attribute):
    for row in lines:
        index, values = recipients[row["recipient_id"]]
        if attribute not in values:
            raise _Violation(
                "EXCLUSION_ATTRIBUTE_MISSING",
                "attribute_missing",
                f"recipients[{index}].attributes",
            )


def _normal(text):
    return text.strip(" ").translate(_FOLD)


def _filter(lines, recipients, rule):
    blocked = {_normal(text) for text in rule["disqualifying_values"]}
    excluded = []
    batch = []
    for row in lines:
        key = row["recipient_id"]
        _, values = recipients[key]
        if _normal(values[rule["attribute"]]) in blocked:
            if key not in excluded:
                excluded.append(key)
        else:
            batch.append(row)
    return batch, excluded


def _nonempty(batch):
    if not batch:
        raise _Violation(
            "NOTHING_TO_DISPATCH", "nothing_to_dispatch", "planned_dispatches"
        )


def _price(ctx, batch, items):
    sample = Decimal("0.00")
    literature = Decimal("0.00")
    priced = []
    for line in batch:
        item = items[line["item_id"]]
        cost = ctx.multiply(
            Decimal(item["unit_cost"]), ctx.create_decimal(line["quantity"])
        )
        if item["kind"] == "sample":
            sample = ctx.add(sample, cost)
        else:
            literature = ctx.add(literature, cost)
        priced.append(
            {
                "line_id": line["line_id"],
                "recipient_id": line["recipient_id"],
                "item_id": line["item_id"],
                "kind": item["kind"],
                "quantity": line["quantity"],
                "unit_cost": item["unit_cost"],
                "line_cost": _money(ctx, cost),
            }
        )
    return priced, sample, literature


def _spending(ctx, budget, sample):
    product = ctx.multiply(
        Decimal(budget["income_base"]), Decimal(budget["planned_share_percent"])
    )
    cap = ctx.divide(product, Decimal("100")).quantize(
        Decimal("0.01"), rounding=ROUND_DOWN, context=ctx
    )
    spent = ctx.add(Decimal(budget["spend_to_date"]), sample)
    return cap, spent


def _check_cap(ctx, cap, spent):
    if ctx.compare_signal(cap, spent).is_signed():
        raise _Violation("BUDGET_EXCEEDED", "cap_exceeded")


def _reference(day, currency, priced, total):
    parts = ["batch-v2", "date=" + day, "currency=" + currency]
    for row in priced:
        values = [
            row["line_id"],
            row["recipient_id"],
            row["item_id"],
            row["kind"],
            str(row["quantity"]),
            row["line_cost"],
        ]
        parts.append("line=" + "|".join(values))
    parts.append("total=" + total)
    return "SDB-" + hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()[:16]


def _decision(params, reference):
    if params["action"] == "prepare":
        return "awaiting_approval"
    approval = params["approval"]
    if approval["batch_reference"] != reference:
        raise _Violation(
            "APPROVAL_MISMATCH", "reference_mismatch", "approval.batch_reference"
        )
    return "released" if approval["decision"] == "approved" else "rejected"


def _release(params, reference, priced):
    instructions = []
    log = []
    for row in priced:
        channel = "send" if row["kind"] == "digital_literature" else "shipment"
        details = {key: row[key] for key in ("recipient_id", "item_id", "quantity")}
        instructions.append({"line_id": row["line_id"], "channel": channel, **details})
        log.append(
            {
                "record_key": reference + "/" + row["line_id"],
                "line_id": row["line_id"],
                **details,
                "logged_at": params["release_timestamp"],
                "approver_ref": params["approval"]["approver_ref"],
            }
        )
    return instructions, log


def _dispatch(params):
    _shape(params)
    day = _dates(params)
    ctx = _context()
    _amounts(params, ctx)
    _duplicates(params)
    lines = params["planned_dispatches"]
    recipients = {
        r["recipient_id"]: (i, r["attributes"])
        for i, r in enumerate(params["recipients"])
    }
    items = {item["item_id"]: item for item in params["items"]}
    rule = params["exclusion_rule"]
    _recipients(lines, recipients)
    _items(lines, items)
    _eligibility(lines, recipients, rule["attribute"])
    batch, excluded = _filter(lines, recipients, rule)
    _nonempty(batch)
    priced, sample, literature = _price(ctx, batch, items)
    budget = params["budget"]
    cap, spent = _spending(ctx, budget, sample)
    _check_cap(ctx, cap, spent)
    total = _money(ctx, ctx.add(sample, literature))
    reference = _reference(day, budget["currency"], priced, total)
    status = _decision(params, reference)
    instructions, log = [], []
    if status == "released":
        instructions, log = _release(params, reference, priced)
    return {
        "status": "completed",
        "batch_status": status,
        "awaiting_approval": status == "awaiting_approval",
        "batch_reference": reference,
        "dispatch_date": day,
        "currency": budget["currency"],
        "dispatch_list": priced,
        "excluded_count": len(excluded),
        "excluded_recipient_ids": excluded,
        "sample_cost_total": _money(ctx, sample),
        "literature_cost_total": _money(ctx, literature),
        "budget_cap": _money(ctx, cap),
        "budget_remaining_after": _money(ctx, ctx.subtract(cap, spent)),
        "dispatch_instructions": instructions,
        "dispatch_log": log,
        "record_count": len(log),
    }


class ScheduledLiteratureSampleDispatchSkill(BaseSkill):
    @property
    def manifest(self):
        return MANIFEST

    def execute(self, params):
        try:
            return _dispatch(params)
        except _Violation as violation:
            return {
                "status": "error",
                "error": {"code": violation.code, "detail": violation.detail},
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
