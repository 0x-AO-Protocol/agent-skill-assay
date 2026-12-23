# SPDX-License-Identifier: MIT
"""Build the account-line updates, the period's sales totals and the activity gaps from \
one day's visit notes, quotations and purchase orders, for the caller to post as one \
unit."""

import re
from datetime import date, timedelta
from decimal import (
    Context,
    Decimal,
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
            "enum": ["post_activity"],
            "description": "Required; `post_activity`.",
        },
        "run_date": {
            "type": "string",
            "description": "Required; the date of the run, a calendar date supplied by the caller.",
        },
        "period": {
            "type": "string",
            "description": "Required; the sales period the totals belong to, a calendar month or a calendar quarter.",
        },
        "gap_window_days": {
            "type": "integer",
            "description": (
                "Required; the gap window in days, a JSON integer from 1 to 365, written without a "
                "fraction or an exponent."
            ),
        },
        "accounts": {
            "type": "array",
            "description": (
                "Required; a list of 1 to 500 objects, each with exactly the keys `account_id` (an "
                "identifier, unique among the accounts) and `lines` (a list of 1 to 20 objects); each "
                "line has `line_id` (an identifier, unique within the account), `currency` (three "
                "uppercase ASCII letters: the currency of every value on the line) and, optionally, "
                "`last_known_activity` (a calendar date: the line's last activity before this batch), "
                "and no other key. Two accounts may each have a line of the same identifier, and they "
                "are two separate lines."
            ),
        },
        "visit_notes": {
            "type": "array",
            "description": (
                "Required; a list of 0 to 1000 objects, each with exactly the keys `note_id` (an "
                "identifier, unique among the notes), `account_id` (an identifier), `line_ids` (a list "
                "of 1 to 20 identifiers, unique within the note: the lines discussed), `activity_date` "
                "(a calendar date), `outcome` (`interest_shown`, `follow_up_requested`, `no_interest` "
                "or `information_only`) and `text` (a note text)."
            ),
        },
        "quotes": {
            "type": "array",
            "description": (
                "Required; a list of 0 to 1000 objects, each with exactly the keys `quote_id` (an "
                "identifier, unique among the quotations), `account_id` and `line_id` (identifiers), "
                "`activity_date` (a calendar date), `value` (a value) and `currency` (three uppercase "
                "ASCII letters)."
            ),
        },
        "orders": {
            "type": "array",
            "description": (
                "Required; a list of 0 to 1000 purchase orders, each with exactly the keys `order_id` "
                "(an identifier, unique among the orders), `account_id` and `line_id` (identifiers), "
                "`activity_date` (a calendar date), `value` (a value) and `currency` (three uppercase "
                "ASCII letters)."
            ),
        },
        "opening_totals": {
            "type": "array",
            "description": (
                "Optional; a list of 0 to 10000 objects, each with exactly the keys `account_id` and "
                "`line_id` (identifiers), `value` (a value: the line's sales total at the start of this "
                "batch) and `currency` (three uppercase ASCII letters); one entry at most per account "
                "line."
            ),
        },
    },
    "required": ["action"],
    "additionalProperties": False,
}
MANIFEST = {
    "name": "office/account_line_activity_posting_and_gap_monitor",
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


_PERIOD = re.compile(r"([0-9]{4})-(0[1-9]|1[0-2]|Q[1-4])", re.ASCII)
_NOTE_TEXT = re.compile(
    r"[^\x00-\x09\x0b-\x1f\x7f-\x9f\ud800-\udfff]{1,4000}", re.ASCII
)
_OUTCOMES = ("interest_shown", "follow_up_requested", "no_interest", "information_only")
_RECORDS = ("visit_notes", "quotes", "orders", "opening_totals")


def _period(value, path):
    _string(value, path)
    match = _PERIOD.fullmatch(value)
    if not match or int(match[1]) < 1:
        _invalid("invalid_value", path)


def _bounds(period):
    year = int(period[:4])
    if period[5] == "Q":
        last_month = int(period[6]) * 3
        first_month = last_month - 2
    else:
        first_month = last_month = int(period[5:])
    if last_month == 12:
        end = date(year, 12, 31)
    else:
        end = date(year, last_month + 1, 1) - timedelta(days=1)
    return date(year, first_month, 1), end


def _window(value, path):
    _require(value, int, path)
    if not 1 <= value <= 365:
        _invalid("out_of_range", path)


def _line(value, path):
    _object(
        value,
        path,
        {"line_id": _identifier, "currency": _currency, "last_known_activity": _string},
        optional=("last_known_activity",),
    )


def _account(value, path):
    _object(value, path, {"account_id": _identifier, "lines": _array(_line, 1, 20)})


def _text(value, path):
    _string(value, path)
    if not _NOTE_TEXT.fullmatch(value) or not value.strip(" \n"):
        _invalid("invalid_value", path)


def _note(value, path):
    _object(
        value,
        path,
        {
            "note_id": _identifier,
            "account_id": _identifier,
            "line_ids": _array(_identifier, 1, 20),
            "activity_date": _string,
            "outcome": _choice(_OUTCOMES),
            "text": _text,
        },
    )


def _transaction(key):
    def validate(value, path):
        _object(
            value,
            path,
            {
                key: _identifier,
                "account_id": _identifier,
                "line_id": _identifier,
                "activity_date": _string,
                "value": _string,
                "currency": _currency,
            },
        )

    return validate


def _opening(value, path):
    _object(
        value,
        path,
        {
            "account_id": _identifier,
            "line_id": _identifier,
            "value": _string,
            "currency": _currency,
        },
    )


def _shape(params):
    _object(
        params,
        None,
        {
            "action": _choice(("post_activity",), "unknown_action"),
            "run_date": _string,
            "period": _period,
            "gap_window_days": _window,
            "accounts": _array(_account, 1, 500),
            "visit_notes": _array(_note, 0, 1000),
            "quotes": _array(_transaction("quote_id"), 0, 1000),
            "orders": _array(_transaction("order_id"), 0, 1000),
            "opening_totals": _array(_opening, 0, 10000),
        },
        optional=("opening_totals",),
    )


def _lines(params):
    for i, account in enumerate(params["accounts"]):
        for j, line in enumerate(account["lines"]):
            yield (
                account["account_id"],
                line["line_id"],
            ), line, f"accounts[{i}].lines[{j}]"


def _records(params, groups=_RECORDS):
    for group in groups:
        for i, row in enumerate(params.get(group, [])):
            yield row, f"{group}[{i}]"


def _dates(params):
    dates = {}

    def parse(value, path):
        dates[value] = _date(value, path)

    parse(params["run_date"], "run_date")
    for _, line, path in _lines(params):
        if "last_known_activity" in line:
            parse(line["last_known_activity"], path + ".last_known_activity")
    for row, path in _records(params, _RECORDS[:3]):
        parse(row["activity_date"], path + ".activity_date")
    return dates


def _amounts(params):
    for row, path in _records(params, _RECORDS[1:]):
        if not _AMOUNT.fullmatch(row["value"]):
            raise _Violation("INVALID_AMOUNT", "invalid_amount", path + ".value")


def _duplicates(params):
    _unique(params["accounts"], "account_id", "accounts")
    for i, account in enumerate(params["accounts"]):
        _unique(account["lines"], "line_id", f"accounts[{i}].lines")
    _unique(params["visit_notes"], "note_id", "visit_notes")
    _unique(params["quotes"], "quote_id", "quotes")
    _unique(params["orders"], "order_id", "orders")
    for i, note in enumerate(params["visit_notes"]):
        seen = set()
        for j, line in enumerate(note["line_ids"]):
            if line in seen:
                raise _Violation(
                    "DUPLICATE_IDENTIFIER",
                    "duplicate_id",
                    f"visit_notes[{i}].line_ids[{j}]",
                )
            seen.add(line)
    pairs = set()
    for i, total in enumerate(params.get("opening_totals", [])):
        key = total["account_id"], total["line_id"]
        if key in pairs:
            raise _Violation(
                "DUPLICATE_IDENTIFIER", "duplicate_id", f"opening_totals[{i}].line_id"
            )
        pairs.add(key)


def _accounts(params):
    accounts = {account["account_id"] for account in params["accounts"]}
    for row, path in _records(params):
        if row["account_id"] not in accounts:
            raise _Violation("UNKNOWN_ACCOUNT", "unknown_account", path + ".account_id")


def _supplier_lines(params, currencies):
    for row, path in _records(params):
        if "line_ids" in row:
            for i, line in enumerate(row["line_ids"]):
                if (row["account_id"], line) not in currencies:
                    raise _Violation(
                        "UNKNOWN_SUPPLIER_LINE", "unknown_line", f"{path}.line_ids[{i}]"
                    )
        elif (row["account_id"], row["line_id"]) not in currencies:
            raise _Violation("UNKNOWN_SUPPLIER_LINE", "unknown_line", path + ".line_id")


def _currencies(params, currencies):
    for row, path in _records(params, _RECORDS[1:]):
        if currencies[row["account_id"], row["line_id"]] != row["currency"]:
            raise _Violation(
                "CURRENCY_MISMATCH", "currency_mismatch", path + ".currency"
            )


def _activity_range(params, dates, start, end, run):
    for _, line, path in _lines(params):
        if "last_known_activity" in line and dates[line["last_known_activity"]] > run:
            raise _Violation(
                "ACTIVITY_DATE_OUT_OF_RANGE",
                "after_run_date",
                path + ".last_known_activity",
            )
    for row, path in _records(params, _RECORDS[:3]):
        when = dates[row["activity_date"]]
        if when < start:
            reason = "before_period"
        elif when > end:
            reason = "after_period"
        elif when > run:
            reason = "after_run_date"
        else:
            continue
        raise _Violation("ACTIVITY_DATE_OUT_OF_RANGE", reason, path + ".activity_date")


def _partition(params):
    partitions = {}
    for note in params["visit_notes"]:
        for line in note["line_ids"]:
            key = note["account_id"], line
            partitions.setdefault(key, {}).setdefault("notes", []).append(note)
    for group in ("quotes", "orders"):
        for row in params[group]:
            key = row["account_id"], row["line_id"]
            partitions.setdefault(key, {}).setdefault(group, []).append(row)
    return partitions


def _sum(ctx, rows):
    total = Decimal("0.00")
    for row in rows:
        total = ctx.add(total, Decimal(row["value"]))
    return total


def _update(ctx, identity, batch, ordered, latest):
    notes = batch.get("notes", [])
    quotes = batch.get("quotes", [])
    orders = batch.get("orders", [])
    return {
        **identity,
        "contact_count": len(notes),
        "quote_count": len(quotes),
        "quoted_value": _money(ctx, _sum(ctx, quotes)),
        "order_count": len(orders),
        "ordered_value": _money(ctx, ordered),
        "note_outcomes": [
            {"note_id": r["note_id"], "outcome": r["outcome"]} for r in notes
        ],
        "quote_ids": [r["quote_id"] for r in quotes],
        "order_ids": [r["order_id"] for r in orders],
        "last_activity_in_batch": latest.isoformat(),
    }


def _post(params, dates, start, end, run):
    ctx = _context()
    batches = _partition(params)
    openings = {
        (r["account_id"], r["line_id"]): Decimal(r["value"])
        for r in params.get("opening_totals", [])
    }
    updates = []
    totals = []
    unrecorded = []
    overdue = []
    for key, line, _ in _lines(params):
        account, line_id = key
        identity = {
            "account_id": account,
            "line_id": line_id,
            "currency": line["currency"],
        }
        batch = batches.get(key, {})
        ordered = _sum(ctx, batch.get("orders", []))
        last = dates.get(line.get("last_known_activity"))
        if batch:
            latest = max(
                dates[r["activity_date"]] for rows in batch.values() for r in rows
            )
            updates.append(_update(ctx, identity, batch, ordered, latest))
            if last is None or latest > last:
                last = latest
        opening = openings.get(key, Decimal("0.00"))
        totals.append(
            {
                **identity,
                "opening_total": _money(ctx, opening),
                "period_orders": _money(ctx, ordered),
                "closing_total": _money(ctx, ctx.add(opening, ordered)),
            }
        )
        if last is None:
            unrecorded.append(
                {
                    "account_id": account,
                    "line_id": line_id,
                    "reason": "no_recorded_activity",
                    "last_activity": None,
                    "age_days": None,
                }
            )
        else:
            age = (run - last).days
            if age > params["gap_window_days"]:
                overdue.append(
                    {
                        "account_id": account,
                        "line_id": line_id,
                        "reason": "no_activity_within_window",
                        "last_activity": last.isoformat(),
                        "age_days": age,
                    }
                )
    gaps = unrecorded + sorted(overdue, key=lambda item: -item["age_days"])
    return {
        "status": "completed",
        "run_date": run.isoformat(),
        "period": params["period"],
        "period_start": start.isoformat(),
        "period_end": end.isoformat(),
        "account_updates": updates,
        "sales_totals": totals,
        "activity_gaps": gaps,
        "summary": {
            "accounts_updated": len({r["account_id"] for r in updates}),
            "lines_updated": len(updates),
            "note_count": len(params["visit_notes"]),
            "quote_count": len(params["quotes"]),
            "order_count": len(params["orders"]),
            "gaps_found": len(gaps),
        },
    }


def _dispatch(params):
    _shape(params)
    dates = _dates(params)
    _amounts(params)
    _duplicates(params)
    _accounts(params)
    currencies = {key: line["currency"] for key, line, _ in _lines(params)}
    _supplier_lines(params, currencies)
    _currencies(params, currencies)
    start, end = _bounds(params["period"])
    run = dates[params["run_date"]]
    _activity_range(params, dates, start, end, run)
    return _post(params, dates, start, end, run)


class AccountLineActivityPostingAndGapMonitorSkill(BaseSkill):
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
