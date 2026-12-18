"""Tests for the confirmed terms quote builder."""

import ast
import copy
import decimal
import json
import os
import re
import subprocess
import sys
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

import jsonschema
import pytest
import yaml

from . import skill
from .skill import MANIFEST, PARAMETERS, ConfirmedTermsQuoteBuilderSkill

BUNDLE = Path(__file__).parent
FIXTURES = Path(__file__).parent / "fixtures"
SKILL = ConfirmedTermsQuoteBuilderSkill()
CASES = (
    ("approved_without_breach_params.json", "expected_approved_without_breach.json"),
    (
        "pending_with_margin_breach_params.json",
        "expected_pending_with_margin_breach.json",
    ),
    (
        "override_releases_below_floors_params.json",
        "expected_override_releases_below_floors.json",
    ),
    (
        "approval_without_override_holds_params.json",
        "expected_approval_without_override_holds.json",
    ),
    ("recorded_rejection_params.json", "expected_recorded_rejection.json"),
    (
        "approval_without_approver_params.json",
        "expected_approval_without_approver.json",
    ),
    (
        "issue_date_month_thirteen_params.json",
        "expected_issue_date_month_thirteen.json",
    ),
    ("commission_above_hundred_params.json", "expected_commission_above_hundred.json"),
    ("repeated_cost_line_id_params.json", "expected_repeated_cost_line_id.json"),
    ("confirmation_not_written_params.json", "expected_confirmation_not_written.json"),
    (
        "cost_line_without_confirmed_line_params.json",
        "expected_cost_line_without_confirmed_line.json",
    ),
    (
        "confirmed_line_without_cost_line_params.json",
        "expected_confirmed_line_without_cost_line.json",
    ),
    (
        "validity_past_confirmation_end_params.json",
        "expected_validity_past_confirmation_end.json",
    ),
    ("accepted_earlier_quote_params.json", "expected_accepted_earlier_quote.json"),
    ("line_total_above_bound_params.json", "expected_line_total_above_bound.json"),
    (
        "confirmed_prices_total_zero_params.json",
        "expected_confirmed_prices_total_zero.json",
    ),
    (
        "unwritten_confirmation_and_unpaired_line_params.json",
        "expected_unwritten_confirmation_and_unpaired_line.json",
    ),
)
FIRST_REQUEST = "approved_without_breach_params.json"
STANDARD_FILES = {
    "__init__.py",
    "skill.py",
    "test_skill.py",
    "instructions.md",
    "manifest.yaml",
    "card.json",
    "schemas/request.schema.json",
    "schemas/output.schema.json",
    "fixtures/card_ui_samples.json",
} | {"fixtures/" + name for pair in CASES for name in pair}
REMOVE = object()


def load_fixture(name):
    with open(FIXTURES / name, encoding="utf-8") as handle:
        return json.load(handle)


def read_json(name):
    return json.loads((BUNDLE / name).read_text(encoding="utf-8"))


def manifest():
    return yaml.safe_load((BUNDLE / "manifest.yaml").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def output_validator():
    schema = read_json("schemas/output.schema.json")
    jsonschema.Draft202012Validator.check_schema(schema)
    return jsonschema.Draft202012Validator(schema)


def check(request, expected):
    before = copy.deepcopy(request)
    result = SKILL.execute(request)
    assert result == expected
    output_validator().validate(result)
    assert request == before


def error(code, reason, path=None):
    detail = {"reason": reason}
    if path is not None:
        detail["path"] = path
    return {"status": "error", "error": {"code": code, "detail": detail}}


def changed(base, edits):
    request = copy.deepcopy(base)
    for path, value in edits:
        target = request
        for part in path[:-1]:
            target = target[part]
        if value is REMOVE:
            del target[path[-1]]
        else:
            target[path[-1]] = copy.deepcopy(value)
    return request


COST = ("cost_sheet", "lines", 0)
VENDOR = ("vendor_confirmation",)
CONFIRMED = (*VENDOR, "lines", 0)
APPROVAL = ("operator_approval",)
PRIOR = ("prior_quote",)
PRIOR_LINE = (*PRIOR, "lines", 0)
FLOORS = ("floor_thresholds",)


def base_request(*, prior=False):
    request = {
        "action": "build_quote",
        "opportunity_ref": "OPP-100",
        "account_ref": "ACC-200",
        "currency": "USD",
        "price_list_version": "current",
        "issue_date": "2026-01-31",
        "validity_days": 2,
        "commission_percent": "5",
        "floor_thresholds": {
            "minimum_margin_percent": "0",
            "minimum_commission_percent": "0",
        },
        "cost_sheet": {
            "lines": [
                {
                    "line_id": "setup",
                    "sku": "setup-sku",
                    "description": "Setup",
                    "quantity": "1",
                    "unit_cost": "25",
                },
            ],
        },
        "vendor_confirmation": {
            "confirmation_ref": "CONF-100",
            "written": True,
            "valid_until": "2027-12-31",
            "lines": [
                {
                    "line_id": "setup",
                    "unit_price": "100",
                    "fulfillment_date": "2026-04-01",
                }
            ],
            "credit_terms": {"payment_due_days": 30, "deposit_percent": "20"},
            "conditions": ["Access is required."],
        },
        "operator_approval": {
            "decision": "approved",
            "approver_ref": "OPS-100",
            "floor_override": False,
        },
    }
    if prior:
        request["prior_quote"] = {
            "revision": 1,
            "accepted": False,
            "currency": "USD",
            "price_list_version": "current",
            "lines": [
                {
                    "line_id": "setup",
                    "quantity": "1",
                    "unit_price": "100",
                    "fulfillment_date": "2026-04-01",
                }
            ],
            "credit_terms": {"payment_due_days": 30, "deposit_percent": "20"},
            "conditions": ["Access is required."],
        }
    return request


def quote_result(
    request,
    *,
    status="released",
    reasons=(),
    changed_fields=(),
    valid_until="2026-02-02",
    total="100.00",
    costs="25.00",
    margin="75.00",
    margin_percent="75.00",
    commission="5.00",
    line_total="100.00",
    extra_lines=(),
):
    approval = request["operator_approval"]
    vendor = request["vendor_confirmation"]
    prior = request.get("prior_quote")
    opportunity = request["opportunity_ref"]
    revision = (1 + prior["revision"]) if prior is not None else 1
    quote_ref = "%s-R%d" % (opportunity, revision)
    first_cost = request["cost_sheet"]["lines"][0]
    first_confirmed = next(
        line for line in vendor["lines"] if line["line_id"] == first_cost["line_id"]
    )
    first_line = {
        "line_id": first_cost["line_id"],
        "sku": first_cost["sku"],
        "description": first_cost["description"],
        "quantity": first_cost["quantity"],
        "unit_price": first_confirmed["unit_price"],
        "line_total": line_total,
        "fulfillment_date": first_confirmed["fulfillment_date"],
    }
    quote = {
        "quote_ref": quote_ref,
        "revision": revision,
        "opportunity_ref": opportunity,
        "account_ref": request["account_ref"],
        "currency": request["currency"],
        "price_list_version": request["price_list_version"],
        "confirmation_ref": vendor["confirmation_ref"],
        "issue_date": request["issue_date"],
        "validity_days": request["validity_days"],
        "valid_until": valid_until,
        "lines": [first_line, *extra_lines],
        "total": total,
        "total_cost": costs,
        "margin_amount": margin,
        "margin_percent": margin_percent,
        "commission_percent": request["commission_percent"],
        "commission_amount": commission,
        "credit_terms": vendor["credit_terms"],
        "conditions": vendor["conditions"],
    }
    return {
        "status": "completed",
        "quote_status": status,
        "blocking_reasons": list(reasons),
        "quote": quote,
        "correction_notice": {
            "prior_quote_ref": (
                "%s-R%d" % (opportunity, prior["revision"])
                if prior is not None
                else None
            ),
            "prior_superseded": bool(changed_fields),
            "changed_fields": list(changed_fields),
        },
        "account_log_entry": {
            "account_ref": request["account_ref"],
            "entry_date": request["issue_date"],
            "event": "quote_" + status,
            "quote_ref": quote_ref,
            "opportunity_ref": opportunity,
            "total": total,
            "currency": request["currency"],
            "valid_until": valid_until,
            "approver_ref": approval.get("approver_ref"),
        },
    }


def field_path(path):
    result = ""
    for part in path:
        if isinstance(part, int):
            result += "[%d]" % part
        else:
            result += ("." if result else "") + part
    return result or None


def edited_error(path, value, code, reason, detail_path=True):
    request = changed(base_request(prior=True), [(path, value)])
    return request, error(code, reason, field_path(path) if detail_path else None)


def test_approved_quote_without_breach_is_released():
    request = load_fixture("approved_without_breach_params.json")
    expected = load_fixture("expected_approved_without_breach.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_pending_decision_with_margin_breach_is_held_and_supersedes():
    request = load_fixture("pending_with_margin_breach_params.json")
    expected = load_fixture("expected_pending_with_margin_breach.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_override_approval_releases_quote_below_both_floors():
    request = load_fixture("override_releases_below_floors_params.json")
    expected = load_fixture("expected_override_releases_below_floors.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_approval_without_override_holds_commission_breach():
    request = load_fixture("approval_without_override_holds_params.json")
    expected = load_fixture("expected_approval_without_override_holds.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_recorded_rejection_gives_rejected_quote():
    request = load_fixture("recorded_rejection_params.json")
    expected = load_fixture("expected_recorded_rejection.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_approval_without_approver_is_invalid_request():
    request = load_fixture("approval_without_approver_params.json")
    expected = load_fixture("expected_approval_without_approver.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_issue_date_with_month_thirteen_is_invalid_date():
    request = load_fixture("issue_date_month_thirteen_params.json")
    expected = load_fixture("expected_issue_date_month_thirteen.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_commission_above_hundred_is_invalid_amount():
    request = load_fixture("commission_above_hundred_params.json")
    expected = load_fixture("expected_commission_above_hundred.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_repeated_cost_line_id_is_duplicate_identifier():
    request = load_fixture("repeated_cost_line_id_params.json")
    expected = load_fixture("expected_repeated_cost_line_id.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_confirmation_not_written_is_refused():
    request = load_fixture("confirmation_not_written_params.json")
    expected = load_fixture("expected_confirmation_not_written.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_cost_line_without_confirmed_line_is_unconfirmed():
    request = load_fixture("cost_line_without_confirmed_line_params.json")
    expected = load_fixture("expected_cost_line_without_confirmed_line.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_confirmed_line_without_cost_line_is_unknown():
    request = load_fixture("confirmed_line_without_cost_line_params.json")
    expected = load_fixture("expected_confirmed_line_without_cost_line.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_validity_past_confirmation_end_is_refused():
    request = load_fixture("validity_past_confirmation_end_params.json")
    expected = load_fixture("expected_validity_past_confirmation_end.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_accepted_earlier_quote_is_refused():
    request = load_fixture("accepted_earlier_quote_params.json")
    expected = load_fixture("expected_accepted_earlier_quote.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_line_total_above_magnitude_bound_is_out_of_range():
    request = load_fixture("line_total_above_bound_params.json")
    expected = load_fixture("expected_line_total_above_bound.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_confirmed_prices_totalling_zero_give_zero_total():
    request = load_fixture("confirmed_prices_total_zero_params.json")
    expected = load_fixture("expected_confirmed_prices_total_zero.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_unwritten_confirmation_and_unpaired_line_gives_earlier_code():
    request = load_fixture("unwritten_confirmation_and_unpaired_line_params.json")
    expected = load_fixture("expected_unwritten_confirmation_and_unpaired_line.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


PINS = (
    (
        "",
        (
            "Builds a sales quote from an opportunity's cost lines and the vendor's "
            "written confirmation of prices, dates and terms, with its status, a "
            "correction notice and an account log entry."
        ),
        (
            ("manifest.yaml", "description"),
            ("manifest.yaml", "short_description"),
            ("card.json", "/description"),
            ("skill.py", "module_docstring"),
        ),
    ),
    (
        "",
        (
            "The skill is deterministic and makes no model call; the repository's "
            "determinism guards are pre-merge checks."
        ),
        (
            ("manifest.yaml", "description"),
            ("manifest.yaml", "constitution[0]"),
        ),
    ),
    (
        "",
        (
            "The skill's `execute()` makes no model call: the model belongs to the "
            "caller's agent, which calls the skill as a tool and passes its arguments "
            "to `execute()`."
        ),
        (),
    ),
    (
        "",
        (
            "From an opportunity's cost lines, the vendor's written confirmation of "
            "prices, dates and terms, the floor values, the operator's recorded "
            "decision and, when there is one, the earlier quote for the same "
            "opportunity, the skill pairs every cost line with its confirmed line, "
            "prices each line at its confirmed unit price, totals the prices and the "
            "costs, computes the margin, the margin percentage, the commission amount "
            "and the end of the validity window, derives the quote's status and "
            "blocking reasons from the recorded decision and the two floors, compares "
            "the quote with the earlier quote, and returns the quote, a correction "
            "notice and an account log entry dated to the issue date."
        ),
        (("manifest.yaml", "description"),),
    ),
    (
        "",
        (
            "The skill never waits and never pauses: the operator's decision is an "
            "input. A quote is `released` only when that input records an approval."
        ),
        (
            ("manifest.yaml", "description"),
            ("manifest.yaml", "constitution[1]"),
        ),
    ),
    (
        "",
        (
            "Every unit price, fulfillment date, credit term and condition in the "
            "quote is taken from the confirmation, never from the earlier quote."
        ),
        (
            ("manifest.yaml", "description"),
            ("manifest.yaml", "constitution[2]"),
        ),
    ),
    (
        "",
        (
            "The only action is `build_quote`: validate the request, price the "
            "confirmed lines, compute totals, margin, commission and validity, derive "
            "the status from the recorded decision and the floors, compare with the "
            "earlier quote, and return the quote, the notice and the log entry."
        ),
        (),
    ),
    (
        "- ",
        (
            "To obtain the vendor's confirmation or the cost lines: the caller passes "
            "them as structured data."
        ),
        (),
    ),
    (
        "- ",
        (
            "To record the operator's decision: the caller records it before the "
            "call, and the skill only reads it."
        ),
        (),
    ),
    (
        "- ",
        (
            "To send a released quote or a correction notice to the customer, or to "
            "present the quote as a document: those steps belong to the caller."
        ),
        (),
    ),
    (
        "- ",
        (
            "To write the account log entry to the account record, or to compute or "
            "negotiate the underlying costs: those steps belong to the caller."
        ),
        (),
    ),
    (
        "",
        (
            "The request is a JSON object. Unknown keys are rejected at every level. "
            "An integer is a JSON integer written without a fraction or an exponent, "
            "and a boolean is not an integer. Booleans are JSON booleans, and every "
            "other scalar is a JSON string. Patterns are full-string matches over "
            "ASCII; a trailing line feed fails."
        ),
        (),
    ),
    (
        "",
        "The thirteen top-level fields; only `prior_quote` is optional:",
        (),
    ),
    (
        "- `action`: ",
        "The action to run; the only value is build_quote.",
        (
            ("manifest.yaml", "parameters.action.description"),
            ("schemas/request.schema.json", "/properties/action/description"),
            ("skill.py", "PARAMETERS.action.description"),
        ),
    ),
    (
        "- `opportunity_ref`: ",
        "The reference of the opportunity; the quote reference is built from it.",
        (
            ("manifest.yaml", "parameters.opportunity_ref.description"),
            ("schemas/request.schema.json", "/properties/opportunity_ref/description"),
            ("skill.py", "PARAMETERS.opportunity_ref.description"),
        ),
    ),
    (
        "- `account_ref`: ",
        "The reference of the customer account the quote is logged against.",
        (
            ("manifest.yaml", "parameters.account_ref.description"),
            ("schemas/request.schema.json", "/properties/account_ref/description"),
            ("skill.py", "PARAMETERS.account_ref.description"),
        ),
    ),
    (
        "- `currency`: ",
        (
            "The currency of every amount of the cost sheet, the confirmation and the "
            "quote; the earlier quote carries its own."
        ),
        (
            ("manifest.yaml", "parameters.currency.description"),
            ("schemas/request.schema.json", "/properties/currency/description"),
            ("skill.py", "PARAMETERS.currency.description"),
        ),
    ),
    (
        "- `price_list_version`: ",
        (
            "The version label of the price list the cost lines come from, returned "
            "on the quote."
        ),
        (
            ("manifest.yaml", "parameters.price_list_version.description"),
            (
                "schemas/request.schema.json",
                "/properties/price_list_version/description",
            ),
            ("skill.py", "PARAMETERS.price_list_version.description"),
        ),
    ),
    (
        "- `issue_date`: ",
        (
            "The issue date of the quote, as YYYY-MM-DD; the validity window starts "
            "on it."
        ),
        (
            ("manifest.yaml", "parameters.issue_date.description"),
            ("schemas/request.schema.json", "/properties/issue_date/description"),
            ("skill.py", "PARAMETERS.issue_date.description"),
        ),
    ),
    (
        "- `validity_days`: ",
        (
            "The length of the validity window in calendar days, a JSON integer from "
            "1 to 365."
        ),
        (
            ("manifest.yaml", "parameters.validity_days.description"),
            ("schemas/request.schema.json", "/properties/validity_days/description"),
            ("skill.py", "PARAMETERS.validity_days.description"),
        ),
    ),
    (
        "- `commission_percent`: ",
        "The commission percentage applied to the quote total, at most 100.",
        (
            ("manifest.yaml", "parameters.commission_percent.description"),
            (
                "schemas/request.schema.json",
                "/properties/commission_percent/description",
            ),
            ("skill.py", "PARAMETERS.commission_percent.description"),
        ),
    ),
    (
        "- `floor_thresholds`: ",
        "The two floors, minimum_margin_percent and minimum_commission_percent.",
        (
            ("manifest.yaml", "parameters.floor_thresholds.description"),
            ("schemas/request.schema.json", "/properties/floor_thresholds/description"),
            ("skill.py", "PARAMETERS.floor_thresholds.description"),
        ),
    ),
    (
        "- `cost_sheet`: ",
        (
            "The cost sheet, an object whose lines (1 to 200) give line_id, sku, "
            "description, quantity and unit_cost; the quote keeps their order."
        ),
        (
            ("manifest.yaml", "parameters.cost_sheet.description"),
            ("schemas/request.schema.json", "/properties/cost_sheet/description"),
            ("skill.py", "PARAMETERS.cost_sheet.description"),
        ),
    ),
    (
        "- `vendor_confirmation`: ",
        (
            "The vendor's written confirmation: confirmation_ref, written, "
            "valid_until, lines of line_id, unit_price and fulfillment_date, "
            "credit_terms and conditions."
        ),
        (
            ("manifest.yaml", "parameters.vendor_confirmation.description"),
            (
                "schemas/request.schema.json",
                "/properties/vendor_confirmation/description",
            ),
            ("skill.py", "PARAMETERS.vendor_confirmation.description"),
        ),
    ),
    (
        "- `operator_approval`: ",
        (
            "The operator's recorded decision: decision (approved, rejected or "
            "pending), approver_ref and floor_override."
        ),
        (
            ("manifest.yaml", "parameters.operator_approval.description"),
            (
                "schemas/request.schema.json",
                "/properties/operator_approval/description",
            ),
            ("skill.py", "PARAMETERS.operator_approval.description"),
        ),
    ),
    (
        "- `prior_quote`: ",
        (
            "Optional: the earlier quote for the same opportunity, with revision, "
            "accepted, currency, price_list_version, lines, credit_terms and "
            "conditions."
        ),
        (
            ("manifest.yaml", "parameters.prior_quote.description"),
            ("schemas/request.schema.json", "/properties/prior_quote/description"),
            ("skill.py", "PARAMETERS.prior_quote.description"),
        ),
    ),
    (
        "",
        (
            "Grammars:\n\n- Reference (`opportunity_ref`, `account_ref`, "
            "`confirmation_ref`, `approver_ref`): `^[A-Z0-9][A-Z0-9-]{2,31}$`.\n- "
            "Identifier (`line_id`, `sku`): `^[A-Za-z0-9][A-Za-z0-9._-]{0,39}$`.\n- "
            "Version label: `^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$`. Currency: "
            "`^[A-Z]{3}$`.\n- Date: `^[0-9]{4}-[0-9]{2}-[0-9]{2}$`, and the year, "
            "month and day must name a calendar date (year 1 to 9999).\n- Quantity: "
            "`^(0|[1-9][0-9]{0,6})(\\.[0-9]{1,3})?$`, above zero.\n- Unit amount "
            "(`unit_cost`, `unit_price`): `^(0|[1-9][0-9]{0,11})(\\.[0-9]{1,4})?$`.\n"
            "- Percent (`commission_percent`, `minimum_commission_percent`, "
            "`deposit_percent`): `^(0|[1-9][0-9]{0,2})(\\.[0-9]{1,4})?$`, at most "
            "100.\n- Floor percent (`minimum_margin_percent`): "
            "`^(0|[1-9][0-9]{0,2})(\\.[0-9]{1,2})?$`, at most 100.\n- One-line text "
            "(`description`, each condition): a string of the stated length in code "
            "points, not made of spaces only, with no control character (U+0000 to "
            "U+001F and U+007F to U+009F) and no unpaired surrogate. It is never "
            "interpreted; each cost line's description and each condition of the "
            "confirmation is copied verbatim into the quote."
        ),
        (),
    ),
    (
        "",
        (
            "Every field, in the order the checks take them:\n\n| Field | Type | "
            "Required | Rules |\n| :-- | :-- | :-- | :-- |\n| `action` | string | yes "
            "| `build_quote` |\n| `opportunity_ref` | string | yes | reference "
            "grammar |\n| `account_ref` | string | yes | reference grammar |\n| "
            "`currency` | string | yes | currency grammar; every amount of the cost "
            "sheet, the confirmation and the quote is in it |\n| `price_list_version` "
            "| string | yes | version label grammar |\n| `issue_date` | string | yes "
            "| date grammar |\n| `validity_days` | integer | yes | 1 to 365 |\n| "
            "`commission_percent` | string | yes | percent grammar |\n| "
            "`floor_thresholds` | object | yes | `minimum_margin_percent` (floor "
            "percent grammar) and `minimum_commission_percent` (percent grammar), "
            "both required |\n| `cost_sheet` | object | yes | exactly the key `lines` "
            "|\n| `cost_sheet.lines` | array | yes | 1 to 200 objects; the quote "
            "keeps this order |\n| `cost_sheet.lines[].line_id` | string | yes | "
            "identifier grammar; unique within the cost sheet |\n| "
            "`cost_sheet.lines[].sku` | string | yes | identifier grammar |\n| "
            "`cost_sheet.lines[].description` | string | yes | one-line text, 1 to "
            "200 code points |\n| `cost_sheet.lines[].quantity` | string | yes | "
            "quantity grammar |\n| `cost_sheet.lines[].unit_cost` | string | yes | "
            "unit amount grammar |\n| `vendor_confirmation` | object | yes | the keys "
            "below |\n| `vendor_confirmation.confirmation_ref` | string | yes | "
            "reference grammar |\n| `vendor_confirmation.written` | boolean | yes | "
            "must be true |\n| `vendor_confirmation.valid_until` | string | yes | "
            "date grammar; the last day the confirmed terms hold |\n| "
            "`vendor_confirmation.lines` | array | yes | 1 to 200 objects |\n| "
            "`vendor_confirmation.lines[].line_id` | string | yes | identifier "
            "grammar; unique within the confirmation |\n| "
            "`vendor_confirmation.lines[].unit_price` | string | yes | unit amount "
            "grammar |\n| `vendor_confirmation.lines[].fulfillment_date` | string | "
            "yes | date grammar |\n| `vendor_confirmation.credit_terms` | object | "
            "yes | `payment_due_days` (integer, 0 to 365) and `deposit_percent` "
            "(percent grammar), both required |\n| `vendor_confirmation.conditions` | "
            "array | yes | 0 to 20 strings, each one-line text of 1 to 300 code "
            "points |\n| `operator_approval` | object | yes | the keys below |\n| "
            "`operator_approval.decision` | string | yes | `approved`, `rejected` or "
            "`pending` |\n| `operator_approval.approver_ref` | string | with "
            "`approved` or `rejected` | reference grammar; must be absent with "
            "`pending` |\n| `operator_approval.floor_override` | boolean | yes | may "
            "be true only with `approved` |\n| `prior_quote` | object | no | the "
            "earlier quote for the same opportunity; the keys below |\n| "
            "`prior_quote.revision` | integer | yes | 1 to 998 |\n| "
            "`prior_quote.accepted` | boolean | yes | must be false |\n| "
            "`prior_quote.currency` | string | yes | currency grammar |\n| "
            "`prior_quote.price_list_version` | string | yes | version label grammar "
            "|\n| `prior_quote.lines` | array | yes | 1 to 200 objects: `line_id` "
            "(identifier grammar, unique), `quantity` (quantity grammar), "
            "`unit_price` (unit amount grammar), `fulfillment_date` (date grammar), "
            "all required |\n| `prior_quote.credit_terms` | object | yes | as "
            "`vendor_confirmation.credit_terms` |\n| `prior_quote.conditions` | array "
            "| yes | as `vendor_confirmation.conditions` |"
        ),
        (),
    ),
    (
        "",
        (
            "The schemas in `schemas/` describe the request and the result for "
            "callers; the skill itself checks every rule of `instructions.md` except "
            "that the earlier quote is for the same opportunity, and answers a "
            "request that breaks a checked rule with an error envelope."
        ),
        (
            ("schemas/request.schema.json", "/description"),
            ("schemas/output.schema.json", "/description"),
        ),
    ),
    (
        "",
        (
            "Every cost line is paired with the confirmed line that carries the same "
            "`line_id`, and each line is priced at its confirmed unit price."
        ),
        (),
    ),
    (
        "",
        (
            "Every decimal operation runs in one private decimal context created for "
            "the call: precision 60, rounding half up, exponent limits -999999 and "
            "999999, and traps on invalid operation, division by zero and overflow. "
            "The skill never changes the decimal context of the calling thread, and "
            "no value it returns depends on that context. "
            "Rounding to two places is half up: a tie rounds away from zero."
        ),
        (),
    ),
    (
        "",
        (
            "For a cost line with quantity q and unit cost c whose confirmed line has "
            "unit price p, and the commission percentage k:\n\n| Figure | Rule |\n| "
            ":-- | :-- |\n| line `line_total` | q times p, rounded to two places |\n| "
            "line cost (not returned) | q times c, rounded to two places |\n| `total` "
            "| the sum of the line totals |\n| `total_cost` | the sum of the line "
            "costs |\n| `margin_amount` | `total` minus `total_cost`; it may be "
            "negative |\n| `margin_percent` | `margin_amount` times 100 divided by "
            "`total`, rounded to two places |\n| `commission_amount` | `total` times "
            "k divided by 100, rounded to two places |\n| `valid_until` | "
            "`issue_date` plus `validity_days` calendar days; the quote is valid up "
            "to and including that date |"
        ),
        (),
    ),
    (
        "",
        (
            "Each division is computed to 60 significant digits and then rounded to "
            "two places. `margin_amount`, `margin_percent` and `commission_amount` "
            "are computed only after every check has passed, so `total` is never zero "
            "when it divides."
        ),
        (),
    ),
    (
        "",
        (
            "The blocking reasons form a closed list, always in this order:\n\n| "
            "Reason | When it is listed |\n| :-- | :-- |\n| `OPERATOR_REJECTED` | "
            "`decision` is `rejected` |\n| `APPROVAL_PENDING` | `decision` is "
            "`pending` |\n| `MARGIN_BELOW_FLOOR` | `margin_percent`, as rounded, is "
            "strictly less than `minimum_margin_percent`, unless `decision` is "
            "`approved` and `floor_override` is true |\n| `COMMISSION_BELOW_FLOOR` | "
            "`commission_percent` is strictly less than `minimum_commission_percent`, "
            "unless `decision` is `approved` and `floor_override` is true |"
        ),
        (),
    ),
    (
        "",
        (
            "`quote_status` is `rejected` when `decision` is `rejected`; otherwise "
            "`released` when the list is empty; otherwise `held`. A `released` quote "
            "therefore always carries a recorded approval with no unresolved floor "
            "breach: a floor breach is released only when the recorded approval also "
            "carries `floor_override: true`. `held` means the quote must not go out "
            "yet; `rejected` means the operator declined it. A figure equal to its "
            "floor is not a breach."
        ),
        (),
    ),
    (
        "",
        (
            "`revision` is 1 without an earlier quote and `prior_quote.revision` plus "
            "1 with one. `quote_ref` is `opportunity_ref`, a hyphen, the letter `R` "
            "and the revision in decimal, as in `OPP-4471-R2`. The earlier quote's "
            "reference is built the same way from its revision. The earlier quote "
            "carries no opportunity reference of its own, and the skill does not "
            "check which opportunity it belongs to."
        ),
        (),
    ),
    (
        "",
        (
            "Without an earlier quote, the correction notice is "
            '`{"prior_quote_ref": null, "prior_superseded": false, '
            '"changed_fields": []}`. With one, these fields are compared, in this '
            "order, and each that differs is listed by its path:\n\n1. `currency` "
            "(string equality);\n2. `price_list_version` (string equality);\n3. for "
            "each line of this quote, in cost-sheet order: `lines[ID]` when the "
            "earlier quote has no line with that `line_id`; otherwise "
            "`lines[ID].quantity` and `lines[ID].unit_price` (both compared as "
            "decimal values, so `99.5` equals `99.50`) and "
            "`lines[ID].fulfillment_date` (compared as dates);\n4. for each line of "
            "the earlier quote that this quote lacks, in the earlier quote's order: "
            "`lines[ID]`;\n5. `credit_terms.payment_due_days` (integer equality) and "
            "`credit_terms.deposit_percent` (decimal value);\n6. `conditions` (the "
            "whole list, compared string by string in order)."
        ),
        (),
    ),
    (
        "",
        (
            "Here ID stands for the line's `line_id`. `prior_superseded` is true "
            "exactly when the list is not empty: the new quote then replaces the "
            "earlier draft, and the caller sends the notice with it."
        ),
        (),
    ),
    (
        "",
        "A completed result holds these fields, in this order:",
        (),
    ),
    (
        "- `status`: ",
        (
            "completed for a quote, or error for a contract violation or an "
            "unexpected internal fault (INTERNAL_ERROR)."
        ),
        (("manifest.yaml", "outputs.status.description"),),
    ),
    (
        "- `quote_status`: ",
        "The status of the quote: released, held or rejected.",
        (("manifest.yaml", "outputs.quote_status.description"),),
    ),
    (
        "- `blocking_reasons`: ",
        (
            "The reasons the quote may not go out, in the fixed order; empty exactly "
            "when the quote is released."
        ),
        (("manifest.yaml", "outputs.blocking_reasons.description"),),
    ),
    (
        "- `quote`: ",
        (
            "The quote, with its reference, revision, terms, lines, totals, margin, "
            "commission, credit terms and conditions."
        ),
        (("manifest.yaml", "outputs.quote.description"),),
    ),
    (
        "- `correction_notice`: ",
        (
            "The comparison with the earlier quote: prior_quote_ref (null without an "
            "earlier quote), prior_superseded and changed_fields in comparison order."
        ),
        (("manifest.yaml", "outputs.correction_notice.description"),),
    ),
    (
        "- `account_log_entry`: ",
        (
            "The entry for the account record, dated to the issue date, with its "
            "event and the approver's reference (null when the decision is pending)."
        ),
        (("manifest.yaml", "outputs.account_log_entry.description"),),
    ),
    (
        "",
        (
            "`quote` fields, in this order: `quote_ref`, `revision` (integer), "
            "`opportunity_ref`, `account_ref`, `currency`, `price_list_version`, "
            "`confirmation_ref`, `issue_date`, `validity_days` (integer), "
            "`valid_until`, `lines`, `total`, `total_cost`, `margin_amount`, "
            "`margin_percent`, `commission_percent` (as supplied), "
            "`commission_amount`, `credit_terms` (copied from the confirmation), "
            "`conditions` (copied from the confirmation, in its order). Each element "
            "of `lines`, in cost-sheet order: `line_id`, `sku`, `description` "
            "(verbatim), `quantity` (as supplied), `unit_price` (the confirmed "
            "string, verbatim), `line_total`, `fulfillment_date` (the confirmed date)."
        ),
        (),
    ),
    (
        "",
        (
            "`correction_notice` fields, in this order: `prior_quote_ref` (string or "
            "null), `prior_superseded` (boolean), `changed_fields` (array of paths, "
            "in comparison order)."
        ),
        (),
    ),
    (
        "",
        (
            "`account_log_entry` fields, in this order: `account_ref`; `entry_date` "
            "(the issue date); `event` (`quote_released`, `quote_held` or "
            "`quote_rejected`, from the status); `quote_ref`; `opportunity_ref`; "
            "`total`; `currency`; `valid_until`; `approver_ref` (string, or null when "
            "the decision is pending)."
        ),
        (),
    ),
    (
        "",
        (
            "Computed amounts are rendered in fixed-point notation with exactly two "
            "decimals, no exponent, no thousands separator, a leading `-` when "
            "negative, and no sign on a zero. Dates are rendered as YYYY-MM-DD. "
            "Strings described as supplied, confirmed or verbatim are returned "
            "exactly as received."
        ),
        (),
    ),
    (
        "",
        (
            "An error envelope with a code from the error registry means the request "
            "did not meet the contract: correct the input rather than retry it "
            "unchanged. The fault code `INTERNAL_ERROR` is not a contract violation; "
            "its `detail` holds only `reason` and `exception`."
        ),
        (),
    ),
    (
        "",
        (
            'The error envelope is `{"status": "error", "error": {"code": '
            'CODE, "detail": DETAIL}}`. For a code of the registry, DETAIL is '
            '`{"reason": REASON, "path": PATH}`, where REASON is a fixed token of '
            "the table below and PATH is the path of the failing value, written as in "
            "`vendor_confirmation.lines[1].unit_price` (indexes count from 0); `path` "
            "is left out when no single value fails. For `INTERNAL_ERROR`, DETAIL is "
            '`{"reason": "internal_error", "exception": NAME}`, where NAME is '
            "the class name of the unexpected exception. No quote, notice or log "
            "entry is returned with an error, and a detail never echoes input text."
        ),
        (),
    ),
    (
        "",
        (
            "The checks run in the fixed order of the error registry; the first "
            "failing check decides the code, and nothing after it runs."
        ),
        (("manifest.yaml", "constitution[3]"),),
    ),
    (
        "",
        (
            "| Code | Order | Returned when | Reasons |\n| :-- | --: | :-- | :-- |\n| "
            "`INVALID_REQUEST` | 1 | the request is not an object; `action` is "
            "absent, not a string or not `build_quote`; a key is unknown or a "
            "required key is missing at any level; a value has the wrong JSON type; "
            "an integer or an array count is outside its bounds; a reference, "
            "identifier, label or currency fails its grammar; a one-line text breaks "
            "its rule; a `decision` is outside the three values; `approver_ref` is "
            "absent with `approved` or `rejected`, or present with `pending`; "
            "`floor_override` is true with a decision other than `approved` | "
            "`wrong_type`, `missing_field`, `unknown_field`, `count_out_of_bounds`, "
            "`integer_out_of_bounds`, `invalid_value`, `not_allowed` |\n| "
            "`INVALID_DATE` | 2 | `issue_date`, `vendor_confirmation.valid_until`, a "
            "confirmed `fulfillment_date` or an earlier-quote `fulfillment_date` "
            "fails the date grammar or names no calendar date; or the quote's "
            "`valid_until` falls after 9999-12-31 | `invalid_date`, "
            "`beyond_last_date` |\n| `INVALID_AMOUNT` | 3 | a percent, floor percent, "
            "quantity or unit amount fails its grammar, or a quantity is not above "
            "zero, or a percent is above 100 | `invalid_amount`, `not_above_zero`, "
            "`above_limit` |\n| `DUPLICATE_IDENTIFIER` | 4 | a `line_id` twice in the "
            "cost sheet, in the confirmation or in the earlier quote, checked in that "
            "order | `duplicate_value` |\n| `CONFIRMATION_NOT_WRITTEN` | 5 | "
            "`vendor_confirmation.written` is false | `not_written` |\n| "
            "`UNCONFIRMED_LINE` | 6 | a cost line, the first in cost-sheet order, "
            "with no confirmed line of the same `line_id` | `no_confirmed_line` |\n| "
            "`UNKNOWN_CONFIRMED_LINE` | 7 | a confirmed line, the first in "
            "confirmation order, whose `line_id` is in no cost line | `no_cost_line` "
            "|\n| `VALIDITY_BEYOND_CONFIRMATION` | 8 | the quote's `valid_until` "
            "falls after `vendor_confirmation.valid_until` | `after_confirmation_end` "
            "|\n| `PRIOR_QUOTE_ACCEPTED` | 9 | `prior_quote.accepted` is true | "
            "`prior_accepted` |\n| `VALUE_OUT_OF_RANGE` | 10 | a line total, a line "
            "cost, `total` or `total_cost` reaches 10^15 in absolute value, or a "
            "multiplication or addition that forms them signals an invalid operation "
            "or an overflow | `magnitude_bound`, `decimal_signal` |\n| `ZERO_TOTAL` | "
            "11 | `total` is zero | `zero_total` |\n| `INTERNAL_ERROR` | - | an "
            "unexpected fault | `internal_error` |"
        ),
        (),
    ),
    (
        "",
        (
            "Within one check, the request is read in the order of the field table: "
            "top-level fields in table order, the entries of an array by index, and "
            "the keys of an entry in table order. The request must first be an "
            "object, and `action` is checked next. In each object, an unknown key is "
            "reported before the listed keys are checked. An array's type and count "
            "are checked before its entries. The quote's `valid_until` is checked "
            "against 9999-12-31 after every date field."
        ),
        (),
    ),
    (
        "",
        (
            "Paths by check: `wrong_type`, `missing_field`, `count_out_of_bounds`, "
            "`integer_out_of_bounds`, `invalid_value`, `not_allowed`, `invalid_date`, "
            "`invalid_amount`, `not_above_zero` and `above_limit` name the field that "
            "fails; `unknown_field` names the object that holds the unknown key, as "
            "in `vendor_confirmation.lines[1]`, never the key itself, and has no path "
            "when the key is at the top level of the request; `beyond_last_date` and "
            "`after_confirmation_end` name `validity_days`; `duplicate_value` names "
            "the `line_id` of the first entry, by index, that repeats an earlier "
            "entry's; `not_written` names `vendor_confirmation.written`; "
            "`no_confirmed_line` names the `line_id` of the cost line; `no_cost_line` "
            "names the `line_id` of the confirmed line; `prior_accepted` names "
            "`prior_quote.accepted`; `magnitude_bound` names the cost line, as in "
            "`cost_sheet.lines[1]`, for a line total or a line cost, and has no path "
            "for `total` or `total_cost`; a request that is not an object, "
            "`decimal_signal` and `zero_total` have no path."
        ),
        (),
    ),
    (
        "",
        (
            "The magnitude bound is checked on each figure as it is computed: for "
            "each cost line in cost-sheet order, its line total and its line cost; "
            "then `total` and `total_cost`."
        ),
        (),
    ),
)


def test_expected_fixtures_equal_execute():
    for request, expected in CASES:
        check(load_fixture(request), load_fixture(expected))


def test_card_samples_equal_the_output_of_their_params_fixture():
    check(load_fixture(FIRST_REQUEST), load_fixture("card_ui_samples.json"))


def test_schema_conformance():
    request_schema = read_json("schemas/request.schema.json")
    jsonschema.Draft202012Validator.check_schema(request_schema)
    requests = jsonschema.Draft202012Validator(request_schema)
    outputs = output_validator()
    for request, expected in CASES:
        params = load_fixture(request)
        requests.validate(params)
        result = SKILL.execute(params)
        assert result == load_fixture(expected)
        outputs.validate(result)


def test_params_fixtures_pass_validate_params():
    for request, _ in CASES:
        params = load_fixture(request)
        assert SKILL.validate_params(params)


def test_request_unchanged():
    for request, expected in CASES:
        check(load_fixture(request), load_fixture(expected))


def test_decimal_context():
    with decimal.localcontext() as context:
        context.prec = 3
        context.rounding = decimal.ROUND_DOWN
        context.clear_traps()
        for request, expected in CASES:
            check(load_fixture(request), load_fixture(expected))


def test_fixtures_byte_equal_under_altered_default_and_thread_context():
    child = """
import decimal
import json
import sys
from pathlib import Path

if sys.argv[1] == "altered":
    for context in (decimal.DefaultContext, decimal.getcontext()):
        context.Emax = 2
        context.capitals = 0
        context.traps[decimal.Inexact] = True
        context.traps[decimal.Rounded] = True

from skills.finance.confirmed_terms_quote_builder.skill import (
    ConfirmedTermsQuoteBuilderSkill,
)

skill = ConfirmedTermsQuoteBuilderSkill()
fixtures = Path(sys.argv[2])
results = {}
for path in sorted(fixtures.glob("*_params.json")):
    results[path.name] = skill.execute(json.loads(path.read_text(encoding="utf-8")))
print(json.dumps(results, sort_keys=True, ensure_ascii=True, separators=(",", ":")))
"""
    env = os.environ.copy()
    env["PYTHONHASHSEED"] = "4242"
    results = [
        subprocess.run(
            [sys.executable, "-c", child, mode, str(FIXTURES.resolve())],
            cwd=BUNDLE.resolve().parents[2],
            env=env,
            capture_output=True,
            check=True,
            timeout=30,
        ).stdout
        for mode in ("ordinary", "altered")
    ]
    expected = {request: load_fixture(result) for request, result in CASES}
    canonical = json.dumps(
        expected, sort_keys=True, ensure_ascii=True, separators=(",", ":")
    )
    assert results[0] == results[1] == (canonical + "\n").encode("ascii")


def test_unexpected_fault_gives_internal_error_envelope(monkeypatch):
    class UnexpectedFault(Exception):
        pass

    def fail(*args):
        raise UnexpectedFault

    monkeypatch.setattr(skill, "_check_request", fail, raising=False)
    check(
        base_request(),
        {
            "status": "error",
            "error": {
                "code": "INTERNAL_ERROR",
                "detail": {
                    "reason": "internal_error",
                    "exception": "UnexpectedFault",
                },
            },
        },
    )


def test_bundle_layout():
    files = {
        p.relative_to(BUNDLE).as_posix()
        for p in BUNDLE.rglob("*")
        if p.is_file() and "__pycache__" not in p.parts
    }
    assert files == STANDARD_FILES


def test_manifest_profile():
    info = manifest()
    assert info["trust_tier"] == "L0"
    assert set(info["issuer"]) == {"name", "email", "github", "org"}
    assert all(info["issuer"].values())
    assert info["issuer"]["org"] == "AO"
    provenance = info["provenance"]
    assert set(provenance) == {"anchor", "content_sha256", "authored_on"}
    assert provenance["anchor"] == "repository"
    assert re.fullmatch("[0-9a-f]{64}", provenance["content_sha256"])
    assert (
        date.fromisoformat(provenance["authored_on"]).isoformat()
        == provenance["authored_on"]
    )
    assert info["economic_effect"] == {
        "claim": (
            "Performs the task in deterministic code instead of LLM generation, "
            "reducing LLM token consumption."
        ),
        "baseline_task": "The same task performed by an LLM agent without this skill (prompt-only).",
        "metric": "LLM tokens (input + output) per task run.",
        "method": (
            "Run the skill's reference fixtures through (a) the baseline agent and (b) "
            "the same agent calling the skill; publish the median tokens per run for "
            "both and the reduction."
        ),
    }
    assert info["origin"] == "ao_standard"
    assert info["norm_version"] == "norms-1.0.0"
    assert info["serves_dwa"] == {"onet_release": "31.0", "ids": ["4.A.2.b.1.a.3"]}
    assert not {"env_vars", "requirements", "output"} & info.keys()
    summary = info["short_description"]
    assert len(summary.split()) >= 5
    assert re.search("[.!?] ", summary) is None


def test_in_code_manifest_matches_manifest_yaml():
    info = manifest()
    assert (
        SKILL.manifest
        == MANIFEST
        == {
            "name": info["name"],
            "version": info["version"],
            "parameters": info["parameters"],
        }
    )
    assert PARAMETERS == info["parameters"]
    assert set(PARAMETERS) == {"type", "properties", "required", "additionalProperties"}
    assert PARAMETERS["type"] == "object"
    assert PARAMETERS["required"] == ["action"]
    assert PARAMETERS["additionalProperties"] is False
    for name, spec in PARAMETERS["properties"].items():
        keys = {"type", "description"}
        if name == "action":
            keys.add("enum")
            assert spec["enum"] == ["build_quote"]
        assert set(spec) == keys


def test_constitution_has_two_to_five_numbered_lines():
    lines = manifest()["constitution"].splitlines()
    assert 2 <= len(lines) <= 5
    for position, line in enumerate(lines, 1):
        prefix = "%d. " % position
        assert line.startswith(prefix)
        assert line[len(prefix) :]


def test_card_matches_manifest():
    card = read_json("card.json")
    info = manifest()
    assert card["name"] == "Confirmed Terms Quote Builder"
    assert card["description"] == info["short_description"]
    assert card["issuer"] == info["issuer"]
    assert {"icon": card["icon"], "color": card["color"]} == info["presentation"]


def source_findings(source):
    banned = {
        "float",
        "getcontext",
        "setcontext",
        "localcontext",
        "DefaultContext",
        "fromisoformat",
        "strptime",
        "isdigit",
        "isalpha",
        "isspace",
        "lower",
        "upper",
        "casefold",
        "unicodedata",
    }
    findings = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Constant) and isinstance(node.value, float):
            findings.add("float_literal")
        if isinstance(node, ast.Name) and node.id in banned:
            findings.add(node.id)
        if isinstance(node, ast.Attribute) and node.attr in banned:
            findings.add(node.attr)
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            findings.update(alias.name for alias in node.names if alias.name in banned)
            if isinstance(node, ast.ImportFrom) and node.module in banned:
                findings.add(node.module)
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
            continue
        if node.func.attr == "strip" and not node.args and not node.keywords:
            findings.add("strip")
        if node.func.attr != "compile":
            continue
        flags = node.args[1:] + [
            item.value for item in node.keywords if item.arg == "flags"
        ]
        if not any(ast.unparse(arg) == "re.ASCII" for arg in flags):
            findings.add("non_ascii_pattern")
    return findings


def test_runtime_source_follows_the_number_date_and_text_rules():
    assert source_findings((BUNDLE / "skill.py").read_text(encoding="utf-8")) == set()
    names = ("float", "getcontext", "setcontext", "localcontext", "DefaultContext")
    methods = (
        "fromisoformat",
        "strptime",
        "isdigit",
        "isalpha",
        "isspace",
        "lower",
        "upper",
        "casefold",
        "strip",
    )
    for name in names:
        assert source_findings(name + "()") == {name}
    for method in methods:
        assert source_findings("value." + method + "()") == {method}
    assert source_findings("value = 1.25") == {"float_literal"}
    assert source_findings("import unicodedata") == {"unicodedata"}
    assert source_findings("re.compile('a')") == {"non_ascii_pattern"}
    assert source_findings("re.compile('a', re.ASCII)") == set()


def normalized(value):
    return " ".join(value.replace("*", "").replace(chr(96), "").split())


def pin_value(filename, selector):
    if filename == "manifest.yaml":
        data = manifest()
        if selector.startswith("constitution["):
            index = int(selector.removeprefix("constitution[").removesuffix("]"))
            return data["constitution"].splitlines()[index]
        key, *rest = selector.split(".")
        data = data[key]
        if key == "parameters":
            data = data["properties"]
        for part in rest:
            data = data[part]
        return data
    if filename == "skill.py":
        if selector == "module_docstring":
            return skill.__doc__
        _, field, key = selector.split(".")
        assert MANIFEST["parameters"] == PARAMETERS
        return PARAMETERS["properties"][field][key]
    data = read_json(filename)
    for segment in selector.split("/")[1:]:
        data = data[int(segment) if isinstance(data, list) else segment]
    return data


def test_public_text_absences():
    for relative in STANDARD_FILES:
        text = (BUNDLE / relative).read_text(encoding="utf-8")
        assert re.search(r"\b[VI][0-9]{1,2}\b", text) is None
    canonical = (BUNDLE / "instructions.md").read_text(encoding="utf-8")
    values = (
        canonical,
        manifest()["description"],
        manifest()["constitution"],
        read_json("card.json")["description"],
        skill.__doc__,
    )
    for value in values:
        assert "every error is a contract violation" not in value.lower()
        assert not re.search(r"\bexact\b", value.replace("from the exact product", ""))


@pytest.mark.parametrize(
    "prefix, canonical, copies", PINS, ids=[str(i) for i in range(len(PINS))]
)
def test_public_text_pins(prefix, canonical, copies):
    instructions = (BUNDLE / "instructions.md").read_bytes()
    expected = canonical.encode("utf-8")
    assert instructions.count(expected) == 1
    start = instructions.index(expected)
    first_line = instructions.rfind(b"\n", 0, start) + 1
    assert instructions[first_line:start] == prefix.encode("utf-8")

    for file, selector in copies:
        value = normalized(pin_value(file, selector))
        fact = normalized(canonical)
        if file == "manifest.yaml" and selector == "description":
            assert (". " + fact) in (". " + value)
        elif selector.startswith("constitution["):
            index = int(selector.removeprefix("constitution[").removesuffix("]"))
            assert value == "%d. %s" % (index + 1, fact)
        else:
            assert value == fact


def test_status_rule():
    for decision, override in (
        ("pending", False),
        ("rejected", False),
        ("approved", False),
        ("approved", True),
    ):
        for margin_breach in (False, True):
            for commission_breach in (False, True):
                request = base_request()
                approval = {"decision": decision, "floor_override": override}
                if decision != "pending":
                    approval["approver_ref"] = "OPS-100"
                request["operator_approval"] = approval
                request["floor_thresholds"] = {
                    "minimum_margin_percent": "75.01" if margin_breach else "75",
                    "minimum_commission_percent": (
                        "5.0001" if commission_breach else "5"
                    ),
                }
                reasons = {
                    "pending": ["APPROVAL_PENDING"],
                    "rejected": ["OPERATOR_REJECTED"],
                    "approved": [],
                }[decision]
                if not override:
                    if margin_breach:
                        reasons.append("MARGIN_BELOW_FLOOR")
                    if commission_breach:
                        reasons.append("COMMISSION_BELOW_FLOOR")
                status = (
                    "rejected"
                    if decision == "rejected"
                    else ("held" if reasons else "released")
                )
                assert status != "released" or decision == "approved"
                check(request, quote_result(request, status=status, reasons=reasons))


def approval_errors():
    cases = []
    for decision in ("approved", "rejected"):
        approval = {"decision": decision, "floor_override": False}
        cases.append(
            (
                changed(base_request(), [(APPROVAL, approval)]),
                error(
                    "INVALID_REQUEST", "missing_field", "operator_approval.approver_ref"
                ),
            )
        )
    cases.extend(
        [
            (
                changed(base_request(), [((*APPROVAL, "decision"), "pending")]),
                error(
                    "INVALID_REQUEST", "not_allowed", "operator_approval.approver_ref"
                ),
            ),
            edited_error(
                (*APPROVAL, "decision"), "maybe", "INVALID_REQUEST", "invalid_value"
            ),
            (
                changed(
                    base_request(),
                    [
                        ((*APPROVAL, "decision"), "rejected"),
                        ((*APPROVAL, "floor_override"), True),
                    ],
                ),
                error(
                    "INVALID_REQUEST", "not_allowed", "operator_approval.floor_override"
                ),
            ),
            (
                changed(
                    base_request(),
                    [(APPROVAL, {"decision": "pending", "floor_override": True})],
                ),
                error(
                    "INVALID_REQUEST", "not_allowed", "operator_approval.floor_override"
                ),
            ),
        ]
    )
    return cases


def test_approval_fields():
    for request, expected in approval_errors():
        check(request, expected)


def test_validity_window():
    for issue, span, end in (
        ("2026-01-31", 2, "2026-02-02"),
        ("2026-12-31", 1, "2027-01-01"),
        ("2028-02-28", 1, "2028-02-29"),
        ("2026-01-01", 365, "2027-01-01"),
    ):
        request = changed(
            base_request(),
            [
                (("issue_date",), issue),
                (("validity_days",), span),
                ((*VENDOR, "valid_until"), end),
            ],
        )
        check(request, quote_result(request, valid_until=end))
        yesterday = (date.fromisoformat(end) - timedelta(days=1)).isoformat()
        check(
            changed(request, [((*VENDOR, "valid_until"), yesterday)]),
            error(
                "VALIDITY_BEYOND_CONFIRMATION",
                "after_confirmation_end",
                "validity_days",
            ),
        )
    check(
        changed(base_request(), [(("issue_date",), "9999-12-31")]),
        error("INVALID_DATE", "beyond_last_date", "validity_days"),
    )


def test_correction_notice():
    request = base_request()
    check(request, quote_result(request))
    request = base_request(prior=True)
    changes = (
        ((*PRIOR, "currency"), "EUR", "currency"),
        ((*PRIOR, "price_list_version"), "older", "price_list_version"),
        ((*PRIOR_LINE, "quantity"), "2", "lines[setup].quantity"),
        ((*PRIOR_LINE, "unit_price"), "99", "lines[setup].unit_price"),
        (
            (*PRIOR_LINE, "fulfillment_date"),
            "2026-04-02",
            "lines[setup].fulfillment_date",
        ),
        (
            (*PRIOR, "credit_terms", "payment_due_days"),
            10,
            "credit_terms.payment_due_days",
        ),
        (
            (*PRIOR, "credit_terms", "deposit_percent"),
            "30",
            "credit_terms.deposit_percent",
        ),
        ((*PRIOR, "conditions"), ["An earlier condition."], "conditions"),
    )
    for path, value, expected_path in changes:
        modified = changed(request, [(path, value)])
        check(modified, quote_result(modified, changed_fields=(expected_path,)))
    equivalent = changed(
        request,
        [
            ((*PRIOR_LINE, "quantity"), "1.000"),
            ((*PRIOR_LINE, "unit_price"), "100.0000"),
            ((*PRIOR, "credit_terms", "deposit_percent"), "20.00"),
        ],
    )
    check(equivalent, quote_result(equivalent))
    removed = {
        "line_id": "retired",
        "quantity": "1",
        "unit_price": "10",
        "fulfillment_date": "2026-04-01",
    }
    with_retired = changed(
        request, [((*PRIOR, "lines"), [request["prior_quote"]["lines"][0], removed])]
    )
    check(with_retired, quote_result(with_retired, changed_fields=("lines[retired]",)))

    added_cost = {
        "line_id": "training",
        "sku": "instruction",
        "description": "Training",
        "quantity": "1",
        "unit_cost": "15",
    }
    added_confirmation = {
        "line_id": "training",
        "unit_price": "50",
        "fulfillment_date": "2026-04-02",
    }
    added_result = {
        "line_id": "training",
        "sku": "instruction",
        "description": "Training",
        "quantity": "1",
        "unit_price": "50",
        "line_total": "50.00",
        "fulfillment_date": "2026-04-02",
    }
    for earlier, notice in (
        (request, ("lines[training]",)),
        (
            changed(with_retired, [(p, v) for p, v, _ in changes]),
            (
                "currency",
                "price_list_version",
                "lines[setup].quantity",
                "lines[setup].unit_price",
                "lines[setup].fulfillment_date",
                "lines[training]",
                "lines[retired]",
                "credit_terms.payment_due_days",
                "credit_terms.deposit_percent",
                "conditions",
            ),
        ),
    ):
        modified = copy.deepcopy(earlier)
        modified["cost_sheet"]["lines"].append(added_cost)
        modified["vendor_confirmation"]["lines"].insert(0, added_confirmation)
        check(
            modified,
            quote_result(
                modified,
                changed_fields=notice,
                extra_lines=(added_result,),
                total="150.00",
                costs="40.00",
                margin="110.00",
                margin_percent="73.33",
                commission="7.50",
            ),
        )


def test_rounding():
    for price, unit_cost, rate, figures, hold in (
        (
            "100.005",
            "25.005",
            "5",
            ("100.01", "25.01", "75.00", "74.99", "5.00"),
            False,
        ),
        (
            "200",
            "199.99",
            "0.0025",
            ("200.00", "199.99", "0.01", "0.01", "0.01"),
            False,
        ),
        (
            "200",
            "200.01",
            "0.0025",
            ("200.00", "200.01", "-0.01", "-0.01", "0.01"),
            True,
        ),
        (
            "1000000",
            "1000000.01",
            "0",
            ("1000000.00", "1000000.01", "-0.01", "0.00", "0.00"),
            False,
        ),
    ):
        request = changed(
            base_request(),
            [
                ((*CONFIRMED, "unit_price"), price),
                ((*COST, "unit_cost"), unit_cost),
                (("commission_percent",), rate),
            ],
        )
        total, costs, margin, percent, commission = figures
        check(
            request,
            quote_result(
                request,
                line_total=total,
                total=total,
                costs=costs,
                margin=margin,
                margin_percent=percent,
                commission=commission,
                status="held" if hold else "released",
                reasons=("MARGIN_BELOW_FLOOR",) if hold else (),
            ),
        )

    quantity = changed(base_request(), [((*COST, "quantity"), "1.250")])
    check(
        quantity,
        quote_result(
            quantity,
            line_total="125.00",
            total="125.00",
            costs="31.25",
            margin="93.75",
            commission="6.25",
        ),
    )
    unit_price = changed(base_request(), [((*CONFIRMED, "unit_price"), "99.5000")])
    check(
        unit_price,
        quote_result(
            unit_price,
            line_total="99.50",
            total="99.50",
            margin="74.50",
            margin_percent="74.87",
            commission="4.98",
        ),
    )

    two_lines = changed(base_request(), [((*CONFIRMED, "unit_price"), "100.005")])
    second_cost = dict(value_at(two_lines, COST), line_id="support")
    second_confirmed = dict(value_at(two_lines, CONFIRMED), line_id="support")
    two_lines["cost_sheet"]["lines"].append(second_cost)
    two_lines["vendor_confirmation"]["lines"].append(second_confirmed)
    check(
        two_lines,
        quote_result(
            two_lines,
            line_total="100.01",
            total="200.02",
            costs="50.00",
            margin="150.02",
            commission="10.00",
            extra_lines=(
                dict(
                    second_confirmed,
                    sku="setup-sku",
                    description="Setup",
                    quantity="1",
                    line_total="100.01",
                ),
            ),
        ),
    )


def test_floor_equality():
    request = changed(
        base_request(),
        [
            ((*CONFIRMED, "unit_price"), "200"),
            ((*COST, "unit_cost"), "199.99"),
            ((*FLOORS, "minimum_margin_percent"), "0.01"),
            ((*FLOORS, "minimum_commission_percent"), "5.0000"),
        ],
    )
    check(
        request,
        quote_result(
            request,
            line_total="200.00",
            total="200.00",
            costs="199.99",
            margin="0.01",
            margin_percent="0.01",
            commission="10.00",
        ),
    )


def text_fields():
    return (
        ((*COST, "description"), 200),
        ((*VENDOR, "conditions", 0), 300),
        ((*PRIOR, "conditions", 0), 300),
    )


def one_line_errors():
    return [
        edited_error(path, value, "INVALID_REQUEST", "invalid_value")
        for path, limit in text_fields()
        for value in (
            "",
            "   ",
            "a" * (limit + 1),
            "a\0",
            "\n",
            "\x1f",
            "\x7f",
            "\x85",
            "\x9f",
            "\ud800",
            "\udfff",
        )
    ]


def test_one_line_text():
    for request, expected in one_line_errors():
        check(request, expected)
    for description, condition in (
        ("x", "y"),
        ("\xa0" * 200, "\u2028" * 300),
        (" \u2029  ", " (term) "),
    ):
        request = changed(
            base_request(),
            [
                ((*COST, "description"), description),
                ((*VENDOR, "conditions", 0), condition),
            ],
        )
        check(request, quote_result(request))


def object_paths():
    return (
        (),
        FLOORS,
        ("cost_sheet",),
        COST,
        VENDOR,
        CONFIRMED,
        (*VENDOR, "credit_terms"),
        APPROVAL,
        PRIOR,
        PRIOR_LINE,
        (*PRIOR, "credit_terms"),
    )


def value_at(request, path):
    for key in path:
        request = request[key]
    return request


def shape_errors():
    base = base_request(prior=True)
    for value in (None, [], 7, "payload", True):
        yield value, error("INVALID_REQUEST", "wrong_type")
    for path in object_paths():
        holder = value_at(base, path)
        new = changed(base, [((*path, "unknown\n.private"), "caller payload")])
        yield new, error("INVALID_REQUEST", "unknown_field", field_path(path))
        for name, sample in holder.items():
            field = (*path, name)
            if field != PRIOR:
                yield edited_error(field, REMOVE, "INVALID_REQUEST", "missing_field")
            for value in (None, True, 7, "bad", [], {}):
                if type(value) is not type(sample):
                    yield edited_error(field, value, "INVALID_REQUEST", "wrong_type")
        if path and isinstance(path[-1], int):
            for value in (None, True, 7, "", []):
                yield edited_error(path, value, "INVALID_REQUEST", "wrong_type")
    for parent in (VENDOR, PRIOR):
        for value in (None, [], {}, False, 4):
            yield edited_error(
                (*parent, "conditions", 0), value, "INVALID_REQUEST", "wrong_type"
            )


def date_fields():
    return (
        ("issue_date",),
        (*VENDOR, "valid_until"),
        (*CONFIRMED, "fulfillment_date"),
        (*PRIOR_LINE, "fulfillment_date"),
    )


def amount_fields():
    return (
        (("commission_percent",), 3, 4, "above_limit"),
        ((*FLOORS, "minimum_margin_percent"), 3, 2, "above_limit"),
        ((*FLOORS, "minimum_commission_percent"), 3, 4, "above_limit"),
        ((*COST, "quantity"), 7, 3, "not_above_zero"),
        ((*COST, "unit_cost"), 12, 4, None),
        ((*CONFIRMED, "unit_price"), 12, 4, None),
        ((*VENDOR, "credit_terms", "deposit_percent"), 3, 4, "above_limit"),
        ((*PRIOR_LINE, "quantity"), 7, 3, "not_above_zero"),
        ((*PRIOR_LINE, "unit_price"), 12, 4, None),
        ((*PRIOR, "credit_terms", "deposit_percent"), 3, 4, "above_limit"),
    )


def grammar_errors():
    yield edited_error(("action",), "wrong action", "INVALID_REQUEST", "invalid_value")
    fields = (
        (
            (
                ("opportunity_ref",),
                ("account_ref",),
                (*VENDOR, "confirmation_ref"),
                (*APPROVAL, "approver_ref"),
            ),
            ("AB", "R" * 33, "lower", "-REF", "OPS-100\n"),
        ),
        ((("currency",), (*PRIOR, "currency")), ("US", "USDA", "UsD", "USD\n")),
        (
            (("price_list_version",), (*PRIOR, "price_list_version")),
            ("", "v" * 33, "-start", "v\n"),
        ),
        (
            (
                (*COST, "line_id"),
                (*COST, "sku"),
                (*CONFIRMED, "line_id"),
                (*PRIOR_LINE, "line_id"),
            ),
            ("", "-setup", "x" * 41, "setup\n", "α"),
        ),
    )
    for paths, values in fields:
        for path in paths:
            for value in values:
                yield edited_error(path, value, "INVALID_REQUEST", "invalid_value")
    for path in date_fields():
        for value in ("0000-01-01", "2026-02-30", "2026-13-01", "2026-01-01\n"):
            yield edited_error(path, value, "INVALID_DATE", "invalid_date")
    for path, integer, fraction, boundary in amount_fields():
        for value in (
            "9" * (integer + 1),
            "1." + "1" * (fraction + 1),
            "+1",
            "-1",
            "01",
            "1e1",
            "1\n",
            "１",
        ):
            yield edited_error(path, value, "INVALID_AMOUNT", "invalid_amount")
        if boundary is not None:
            value = "0" if boundary == "not_above_zero" else "100.01"
            yield edited_error(path, value, "INVALID_AMOUNT", boundary)


def bounds_errors():
    for path, least, most in (
        (("validity_days",), 1, 365),
        ((*PRIOR, "revision"), 1, 998),
        ((*VENDOR, "credit_terms", "payment_due_days"), 0, 365),
        ((*PRIOR, "credit_terms", "payment_due_days"), 0, 365),
    ):
        for value in (least - 1, most + 1):
            yield edited_error(path, value, "INVALID_REQUEST", "integer_out_of_bounds")
    for path, least, most in (
        (("cost_sheet", "lines"), 1, 200),
        ((*VENDOR, "lines"), 1, 200),
        ((*PRIOR, "lines"), 1, 200),
        ((*VENDOR, "conditions"), 0, 20),
        ((*PRIOR, "conditions"), 0, 20),
    ):
        sample = value_at(base_request(prior=True), path)[0]
        if least:
            yield edited_error(path, [], "INVALID_REQUEST", "count_out_of_bounds")
        yield edited_error(
            path, [sample] * (most + 1), "INVALID_REQUEST", "count_out_of_bounds"
        )


def bounds_controls():
    request = base_request(prior=True)
    for width, revision, due in ((3, 1, 0), (32, 998, 365)):
        current = changed(
            request,
            [
                (("opportunity_ref",), "R" * width),
                (("account_ref",), "A" * width),
                ((*VENDOR, "confirmation_ref"), "C" * width),
                ((*APPROVAL, "approver_ref"), "X" * width),
                ((*PRIOR, "revision"), revision),
                ((*VENDOR, "credit_terms", "payment_due_days"), due),
                ((*PRIOR, "credit_terms", "payment_due_days"), due),
            ],
        )
        yield current, quote_result(current)
    for n in (0, 20):
        clauses = ["Term " + str(i) for i in range(n)]
        current = changed(
            request,
            [
                ((*VENDOR, "conditions"), clauses),
                ((*PRIOR, "conditions"), clauses),
            ],
        )
        yield current, quote_result(current)
    for width, version_width in ((1, 1), (40, 32)):
        line_id = "x" * width
        current = changed(
            request,
            [
                (("price_list_version",), "v" * version_width),
                ((*PRIOR, "price_list_version"), "v" * version_width),
                ((*COST, "line_id"), line_id),
                ((*COST, "sku"), "s" * width),
                ((*CONFIRMED, "line_id"), line_id),
                ((*PRIOR_LINE, "line_id"), line_id),
            ],
        )
        yield current, quote_result(current)
    for days, end in ((1, "2026-02-01"), (365, "2027-01-31")):
        current = changed(request, [(("validity_days",), days)])
        yield current, quote_result(current, valid_until=end)
    for description in ("x", "é" * 200):
        current = changed(request, [((*COST, "description"), description)])
        yield current, quote_result(current)
    current = changed(request, [((*VENDOR, "conditions", 0), "é" * 300)])
    yield current, quote_result(current, changed_fields=("conditions",))
    large = base_request()
    large["cost_sheet"]["lines"][0]["quantity"] = "9999999.999"
    large["cost_sheet"]["lines"][0]["unit_cost"] = "0"
    large["vendor_confirmation"]["lines"][0]["unit_price"] = "0.0001"
    large["commission_percent"] = "100.0000"
    large["floor_thresholds"] = {
        "minimum_margin_percent": "100.00",
        "minimum_commission_percent": "100.0000",
    }
    large["vendor_confirmation"]["credit_terms"]["deposit_percent"] = "100.0000"
    yield large, quote_result(
        large,
        line_total="1000.00",
        total="1000.00",
        costs="0.00",
        margin="1000.00",
        margin_percent="100.00",
        commission="1000.00",
    )
    many = base_request(prior=True)
    extra_results = []
    for i in range(1, 200):
        line_id = "service-%d" % i
        many["cost_sheet"]["lines"].append(
            {
                "line_id": line_id,
                "sku": "service",
                "description": "Service",
                "quantity": "1",
                "unit_cost": "25",
            }
        )
        confirmation = {
            "line_id": line_id,
            "unit_price": "100",
            "fulfillment_date": "2026-04-01",
        }
        many["vendor_confirmation"]["lines"].append(confirmation)
        many["prior_quote"]["lines"].append(dict(confirmation, quantity="1"))
        extra_results.append(
            dict(
                confirmation,
                sku="service",
                description="Service",
                quantity="1",
                line_total="100.00",
            )
        )
    yield many, quote_result(
        many,
        total="20000.00",
        costs="5000.00",
        margin="15000.00",
        commission="1000.00",
        extra_lines=extra_results,
    )


def duplicate_edits():
    request = base_request(prior=True)
    for container in (("cost_sheet",), VENDOR, PRIOR):
        path = (*container, "lines")
        item = value_at(request, path)[0]
        yield (path, [item, item]), error(
            "DUPLICATE_IDENTIFIER",
            "duplicate_value",
            field_path((*path, 1, "line_id")),
        )


def stage_cases():
    base = base_request(prior=True)
    new_cost = dict(base["cost_sheet"]["lines"][0], line_id="unconfirmed")
    new_confirmation = dict(base["vendor_confirmation"]["lines"][0], line_id="unknown")
    first_duplicate, duplicate = next(duplicate_edits())
    return (
        (
            [((*APPROVAL, "approver_ref"), REMOVE)],
            error("INVALID_REQUEST", "missing_field", "operator_approval.approver_ref"),
        ),
        (
            [(("issue_date",), "2026-13-01")],
            error("INVALID_DATE", "invalid_date", "issue_date"),
        ),
        (
            [(("commission_percent",), "101")],
            error("INVALID_AMOUNT", "above_limit", "commission_percent"),
        ),
        ([first_duplicate], duplicate),
        (
            [((*VENDOR, "written"), False)],
            error(
                "CONFIRMATION_NOT_WRITTEN", "not_written", "vendor_confirmation.written"
            ),
        ),
        (
            [(("cost_sheet", "lines"), [base["cost_sheet"]["lines"][0], new_cost])],
            error(
                "UNCONFIRMED_LINE", "no_confirmed_line", "cost_sheet.lines[1].line_id"
            ),
        ),
        (
            [
                (
                    (*VENDOR, "lines"),
                    [base["vendor_confirmation"]["lines"][0], new_confirmation],
                )
            ],
            error(
                "UNKNOWN_CONFIRMED_LINE",
                "no_cost_line",
                "vendor_confirmation.lines[1].line_id",
            ),
        ),
        (
            [((*VENDOR, "valid_until"), "2026-02-01")],
            error(
                "VALIDITY_BEYOND_CONFIRMATION",
                "after_confirmation_end",
                "validity_days",
            ),
        ),
        (
            [((*PRIOR, "accepted"), True)],
            error("PRIOR_QUOTE_ACCEPTED", "prior_accepted", "prior_quote.accepted"),
        ),
        (
            [
                ((*COST, "quantity"), "1000000"),
                ((*CONFIRMED, "unit_price"), "1000000000"),
            ],
            error("VALUE_OUT_OF_RANGE", "magnitude_bound", "cost_sheet.lines[0]"),
        ),
        ([((*CONFIRMED, "unit_price"), "0")], error("ZERO_TOTAL", "zero_total")),
    )


def adjacent_cases():
    stages = stage_cases()
    for index in range(len(stages) - 1):
        earlier, first = stages[index]
        later, second = stages[index + 1]
        both = [*earlier, *later]
        if index == 9:
            both = [
                ((*COST, "quantity"), "1000000"),
                ((*COST, "unit_cost"), "1000000000"),
                *later,
            ]
        yield both, first, later, second


def test_check_order():
    for both, first, _, _ in adjacent_cases():
        check(changed(base_request(prior=True), both), first)


def test_check_order_later_stage_alone():
    for _, _, later, second in adjacent_cases():
        check(changed(base_request(prior=True), later), second)


def test_within_stage_order_decides_path():
    base = base_request(prior=True)
    bad_paths = [
        ((("extra",), "ignored"), error("INVALID_REQUEST", "unknown_field")),
        (
            (("opportunity_ref",), REMOVE),
            error("INVALID_REQUEST", "missing_field", "opportunity_ref"),
        ),
        (
            (("account_ref",), "-invalid"),
            error("INVALID_REQUEST", "invalid_value", "account_ref"),
        ),
        (
            ((*APPROVAL, "approver_ref"), REMOVE),
            error("INVALID_REQUEST", "missing_field", "operator_approval.approver_ref"),
        ),
    ]
    for rows in (
        bad_paths,
        [
            ((p, "2026-02-30"), error("INVALID_DATE", "invalid_date", field_path(p)))
            for p in date_fields()
        ],
        [
            ((p, "-1"), error("INVALID_AMOUNT", "invalid_amount", field_path(p)))
            for p, *_ in amount_fields()
        ],
        list(duplicate_edits()),
    ):
        for i, (_, expected) in enumerate(rows):
            check(changed(base, [edit for edit, _ in rows[i:]]), expected)
    for stage, path, code, reason in (
        (
            "cost_sheet",
            ("cost_sheet", "lines"),
            "UNCONFIRMED_LINE",
            "no_confirmed_line",
        ),
        (
            "vendor_confirmation",
            (*VENDOR, "lines"),
            "UNKNOWN_CONFIRMED_LINE",
            "no_cost_line",
        ),
    ):
        first = value_at(base, path)[0]
        check(
            changed(
                base,
                [
                    (
                        path,
                        [
                            first,
                            dict(first, line_id="second"),
                            dict(first, line_id="first"),
                        ],
                    )
                ],
            ),
            error(code, reason, "%s.lines[1].line_id" % stage),
        )

    check(
        changed(
            base,
            [
                (("issue_date",), "9999-12-31"),
                (("validity_days",), 1),
                ((*PRIOR_LINE, "fulfillment_date"), "2026-02-30"),
            ],
        ),
        error("INVALID_DATE", "invalid_date", "prior_quote.lines[0].fulfillment_date"),
    )


def error_cases():
    yield from shape_errors()
    yield from approval_errors()
    yield from one_line_errors()
    yield from grammar_errors()
    yield from bounds_errors()
    for (path, value), expected in duplicate_edits():
        yield changed(base_request(prior=True), [(path, value)]), expected
    for edits, expected in stage_cases():
        yield changed(base_request(prior=True), edits), expected


def test_error_conditions(monkeypatch):
    for request, expected in error_cases():
        check(request, expected)
    for request, expected in bounds_controls():
        check(request, expected)
    for unit_path in ((*CONFIRMED, "unit_price"), (*COST, "unit_cost")):
        large = changed(
            base_request(),
            [((*COST, "quantity"), "1000000"), (unit_path, "1000000000")],
        )
        check(
            large, error("VALUE_OUT_OF_RANGE", "magnitude_bound", "cost_sheet.lines[0]")
        )
    for field in ("unit_price", "unit_cost"):
        large = base_request()
        large["cost_sheet"]["lines"][0]["quantity"] = "1000"
        if field == "unit_price":
            large["vendor_confirmation"]["lines"][0]["unit_price"] = "999999999999.9999"
        else:
            large["cost_sheet"]["lines"][0]["unit_cost"] = "999999999999.9999"
        extra_cost = {
            "line_id": "extra",
            "sku": "extra",
            "description": "Extra work",
            "quantity": "1",
            "unit_cost": "0.10" if field == "unit_cost" else "0",
        }
        extra_confirmed = {
            "line_id": "extra",
            "unit_price": "0.10" if field == "unit_price" else "0",
            "fulfillment_date": "2026-05-01",
        }
        large["cost_sheet"]["lines"].append(extra_cost)
        large["vendor_confirmation"]["lines"].append(extra_confirmed)
        check(large, error("VALUE_OUT_OF_RANGE", "magnitude_bound"))
    for signal in (decimal.InvalidOperation, decimal.Overflow):

        def fail(*args):
            raise signal

        with monkeypatch.context() as patch:
            patch.setattr(skill, "_check_magnitude", fail, raising=False)
            check(base_request(), error("VALUE_OUT_OF_RANGE", "decimal_signal"))


def test_detail_no_echo():
    for request, expected in error_cases():
        check(request, expected)
    for request, expected in CASES:
        envelope = load_fixture(expected)
        if envelope["status"] == "error":
            check(load_fixture(request), envelope)
