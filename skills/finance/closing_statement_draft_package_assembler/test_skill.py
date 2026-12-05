"""Bundle tests for finance/closing_statement_draft_package_assembler.

The tests are offline and read only files inside this bundle. They cover the
synthetic examples with their full document bodies, every error code in the
documented check order, the totals of each transaction type, every template's
sections, source tags, missing slots and items, exception placements, the
private decimal context, the date and text rules, and the bundle files.
"""

import ast
import copy
import decimal
import json
import re
from pathlib import Path

import jsonschema
import pytest
import yaml

BUNDLE = Path(__file__).resolve().parent
REGISTRY_ID = "finance/closing_statement_draft_package_assembler"
SKILL_CLASS = "ClosingStatementDraftPackageAssemblerSkill"
ISSUER = {
    "name": "Masa",
    "email": "masa88keith@gmail.com",
    "github": "mrmasa88",
    "org": "AO",
}
ECONOMIC_EFFECT = {
    "claim": (
        "Performs the task in deterministic code instead of LLM generation, "
        "reducing LLM token consumption."
    ),
    "baseline_task": (
        "The same task performed by an LLM agent without this skill (prompt-only)."
    ),
    "metric": "LLM tokens (input + output) per task run.",
    "method": (
        "Run the skill's reference fixtures through (a) the baseline agent and "
        "(b) the same agent calling the skill; publish the median tokens per run "
        "for both and the reduction."
    ),
}
FIXTURE_CASES = (
    "assemble_balanced_purchase",
    "reconcile_held_refinance",
    "assemble_transfer_missing_items",
    "seller_fee_in_refinance",
)
STANDARD_FILES = {
    "__init__.py",
    "skill.py",
    "test_skill.py",
    "manifest.yaml",
    "instructions.md",
    "card.json",
    "schemas/request.schema.json",
    "schemas/output.schema.json",
    "fixtures/card_ui_samples.json",
} | {"fixtures/%s_params.json" % c for c in FIXTURE_CASES}
STANDARD_FILES |= {"fixtures/expected_%s.json" % c for c in FIXTURE_CASES}
ASSEMBLE_KEYS = [
    "status",
    "package_status",
    "documents",
    "reconciliation",
    "missing_items",
    "exception_placements",
    "review_routing",
]
ERROR_CODES = (
    "INVALID_REQUEST",
    "INVALID_DATE",
    "INVALID_AMOUNT",
    "TRANSACTION_AMOUNTS_INCONSISTENT",
    "UNKNOWN_TEMPLATE",
    "DUPLICATE_TEMPLATE",
    "TEMPLATE_NOT_APPLICABLE",
    "BOILERPLATE_INVALID",
    "DUPLICATE_FEE_CODE",
    "FEE_SIDE_NOT_APPLICABLE",
    "DUPLICATE_FINDING_CODE",
    "UNVERIFIED_EXCEPTION",
)
SECTIONS = {
    "closing_statement": [
        "TRANSACTION",
        "AMOUNTS",
        "CHARGES",
        "TOTALS",
        "TITLE",
        "NOTICES",
        "STATUS",
    ],
    "settlement_summary": ["TOTALS", "CHARGES", "NOTICES", "STATUS"],
    "transfer_instrument_draft": [
        "PARTIES",
        "PROPERTY",
        "CONSIDERATION",
        "TITLE EXCEPTIONS",
        "EXECUTION",
        "NOTICES",
        "STATUS",
    ],
    "lender_disclosure_draft": [
        "LOAN",
        "BORROWER CHARGES",
        "TOTALS",
        "NOTICES",
        "STATUS",
    ],
}
APPLICABLE = [
    ("closing_statement", "purchase"),
    ("closing_statement", "refinance"),
    ("closing_statement", "transfer"),
    ("settlement_summary", "purchase"),
    ("settlement_summary", "refinance"),
    ("settlement_summary", "transfer"),
    ("transfer_instrument_draft", "purchase"),
    ("transfer_instrument_draft", "transfer"),
    ("lender_disclosure_draft", "purchase"),
    ("lender_disclosure_draft", "refinance"),
]
DROP = object()


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------


def _read_json(relative):
    with open(BUNDLE / relative, "r", encoding="utf-8") as handle:
        return json.load(handle)


def _read_text(relative):
    with open(BUNDLE / relative, "r", encoding="utf-8") as handle:
        return handle.read()


def _manifest():
    return yaml.safe_load(_read_text("manifest.yaml"))


def _skill_module():
    from . import skill

    return skill


def _skill():
    return getattr(_skill_module(), SKILL_CLASS)()


def run(params):
    return _skill().execute(params)


def canonical(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


BASES = {
    "purchase_example": _read_json("fixtures/assemble_balanced_purchase_params.json"),
    "refinance_example": _read_json("fixtures/reconcile_held_refinance_params.json"),
    "transfer_example": _read_json(
        "fixtures/assemble_transfer_missing_items_params.json"
    ),
    "list": ["assemble"],
}


def _keys(path):
    keys = []
    for part in path.replace("]", "").split("."):
        name, _, index = part.partition("[")
        keys.append(name)
        if index:
            keys.append(int(index))
    return keys


def edited(base, edits=None):
    """A deep copy of a base request with each path -> value edit applied."""
    data = copy.deepcopy(BASES[base] if isinstance(base, str) else base)
    for path, value in (edits or {}).items():
        keys = _keys(path)
        target = data
        for key in keys[:-1]:
            target = target[key]
        if value is DROP:
            del target[keys[-1]]
        else:
            target[keys[-1]] = copy.deepcopy(value)
    return data


def _detail(reason, path=None, limit=None):
    detail = {"reason": reason}
    if path is not None:
        detail["path"] = path
    if limit is not None:
        detail["limit"] = limit
    return detail


def error_of(result):
    assert result["status"] == "error", result
    assert set(result) == {"status", "error"}
    return result["error"]["code"], result["error"]["detail"]


def body(result, template_id):
    return next(d for d in result["documents"] if d["template_id"] == template_id)[
        "body"
    ]


LENDER = "Lender Three Bank"


def full(transaction_type, templates, edits=None):
    """The balanced purchase example turned into a complete request of one type."""
    params = edited(
        "purchase_example", {"templates": templates, "parties.lender": LENDER}
    )
    params["order"]["transaction_type"] = transaction_type
    if transaction_type == "refinance":
        params["order"]["amounts"] = {
            "consideration": "0",
            "loan_principal": "300000.00",
        }
        for fee in params["fee_inputs"]:
            fee["charged_to"] = "buyer"
    return edited(params, edits)


def contains_float(value):
    if isinstance(value, float):
        return True
    if isinstance(value, dict):
        return any(contains_float(v) for v in value.values())
    if isinstance(value, list):
        return any(contains_float(v) for v in value)
    return False


def reversed_keys(value):
    if isinstance(value, dict):
        return {key: reversed_keys(value[key]) for key in reversed(list(value))}
    if isinstance(value, list):
        return [reversed_keys(v) for v in value]
    return value


# --------------------------------------------------------------------------
# One case per numbered check, in the documented order
# --------------------------------------------------------------------------

# (id, base, edits, code, reason, path or None for the edited path, limit)
CHECK_CASES = [
    ("params_not_an_object", "list", {}, "INVALID_REQUEST", "not_an_object", "", None),
    (
        "action_unknown",
        "purchase_example",
        {"action": "draft"},
        "INVALID_REQUEST",
        "invalid_value",
        None,
        None,
    ),
    (
        "unknown_top_level_key",
        "purchase_example",
        {"notes": 1},
        "INVALID_REQUEST",
        "unknown_field",
        "",
        None,
    ),
    (
        "boilerplate_not_an_object",
        "purchase_example",
        {"boilerplate": "x"},
        "INVALID_REQUEST",
        "wrong_type",
        None,
        None,
    ),
    (
        "order_reference_lower_case",
        "purchase_example",
        {"order.order_reference": "esc-7781"},
        "INVALID_REQUEST",
        "invalid_value",
        None,
        None,
    ),
    (
        "closing_date_impossible",
        "purchase_example",
        {"order.closing_date": "2026-02-30"},
        "INVALID_DATE",
        "invalid_value",
        None,
        None,
    ),
    (
        "deposits_with_three_decimals",
        "purchase_example",
        {"order.amounts.deposits_held": "15000.000"},
        "INVALID_AMOUNT",
        "invalid_value",
        None,
        None,
    ),
    (
        "refinance_with_consideration",
        "refinance_example",
        {"order.amounts.consideration": "1000"},
        "TRANSACTION_AMOUNTS_INCONSISTENT",
        "not_zero",
        None,
        None,
    ),
    (
        "templates_empty",
        "purchase_example",
        {"templates": []},
        "INVALID_REQUEST",
        "too_few_items",
        None,
        1,
    ),
    (
        "unknown_template",
        "purchase_example",
        {"templates": ["closing_statement", "deed_of_trust"]},
        "UNKNOWN_TEMPLATE",
        "invalid_value",
        "templates[1]",
        None,
    ),
    (
        "template_listed_twice",
        "purchase_example",
        {"templates": ["settlement_summary", "settlement_summary"]},
        "DUPLICATE_TEMPLATE",
        "duplicate",
        "templates[1]",
        None,
    ),
    (
        "template_not_for_refinance",
        "refinance_example",
        {"templates": ["transfer_instrument_draft"]},
        "TEMPLATE_NOT_APPLICABLE",
        "not_applicable",
        "templates[0]",
        None,
    ),
    (
        "spaces_only_limitation",
        "purchase_example",
        {"boilerplate.limitation": "   "},
        "BOILERPLATE_INVALID",
        "invalid_value",
        None,
        None,
    ),
    (
        "review_queue_bad",
        "purchase_example",
        {"review_queue": "Closing Review"},
        "INVALID_REQUEST",
        "invalid_value",
        None,
        None,
    ),
    (
        "unknown_fee_side",
        "purchase_example",
        {"fee_inputs[0].charged_to": "lender"},
        "INVALID_REQUEST",
        "invalid_value",
        None,
        None,
    ),
    (
        "negative_fee_amount",
        "purchase_example",
        {"fee_inputs[0].amount": "-300"},
        "INVALID_AMOUNT",
        "invalid_value",
        None,
        None,
    ),
    (
        "fee_code_repeated",
        "purchase_example",
        {"fee_inputs[3].fee_code": "title_exam"},
        "DUPLICATE_FEE_CODE",
        "duplicate",
        None,
        None,
    ),
    (
        "seller_fee_in_refinance",
        "refinance_example",
        {"fee_inputs[1].charged_to": "seller"},
        "FEE_SIDE_NOT_APPLICABLE",
        "not_applicable",
        None,
        None,
    ),
    (
        "finding_section_unknown",
        "purchase_example",
        {"title_findings[1].target_section": "schedule"},
        "INVALID_REQUEST",
        "invalid_value",
        None,
        None,
    ),
    (
        "finding_code_repeated",
        "purchase_example",
        {"title_findings[2].finding_code": "EX-01"},
        "DUPLICATE_FINDING_CODE",
        "duplicate",
        None,
        None,
    ),
    (
        "unverified_exception",
        "purchase_example",
        {"title_findings[0].verified": False},
        "UNVERIFIED_EXCEPTION",
        "unverified_exception",
        None,
        None,
    ),
    (
        "retention_days_above_range",
        "purchase_example",
        {"retention_days": 3651},
        "INVALID_REQUEST",
        "invalid_value",
        None,
        None,
    ),
]
CASES = {case[0]: case for case in CHECK_CASES}


def build(case_id):
    _, base, edits, _, _, _, _ = CASES[case_id]
    return edited(base, edits)


def expected_error(case_id):
    _, _, edits, code, reason, path, limit = CASES[case_id]
    if path is None:
        path = next(iter(edits))
    return code, _detail(reason, path or None, limit)


@pytest.mark.parametrize("case_id", [case[0] for case in CHECK_CASES])
def test_each_numbered_check_fires_alone(case_id):
    assert error_of(run(build(case_id))) == expected_error(case_id)


def test_there_are_22_numbered_check_cases():
    assert len(CHECK_CASES) == 22


CODE_CASES = {
    "INVALID_REQUEST": "unknown_fee_side",
    "INVALID_DATE": "closing_date_impossible",
    "INVALID_AMOUNT": "negative_fee_amount",
    "TRANSACTION_AMOUNTS_INCONSISTENT": "refinance_with_consideration",
    "UNKNOWN_TEMPLATE": "unknown_template",
    "DUPLICATE_TEMPLATE": "template_listed_twice",
    "TEMPLATE_NOT_APPLICABLE": "template_not_for_refinance",
    "BOILERPLATE_INVALID": "spaces_only_limitation",
    "DUPLICATE_FEE_CODE": "fee_code_repeated",
    "FEE_SIDE_NOT_APPLICABLE": "seller_fee_in_refinance",
    "DUPLICATE_FINDING_CODE": "finding_code_repeated",
    "UNVERIFIED_EXCEPTION": "unverified_exception",
}


@pytest.mark.parametrize("code", ERROR_CODES)
def test_each_error_code_has_a_failing_case(code):
    assert error_of(run(build(CODE_CASES[code])))[0] == code


INVALID_EXAMPLES = {
    "unknown_template": "unknown_template",
    "unverified_exception": "unverified_exception",
    "spaces_only_limitation": "spaces_only_limitation",
    "unknown_fee_side": "unknown_fee_side",
    "seller_fee_in_refinance": "seller_fee_in_refinance",
    "template_not_for_refinance": "template_not_for_refinance",
    "negative_fee_amount": "negative_fee_amount",
    "refinance_with_consideration": "refinance_with_consideration",
}


@pytest.mark.parametrize("name", sorted(INVALID_EXAMPLES))
def test_invalid_example_returns_its_code(name):
    case_id = INVALID_EXAMPLES[name]
    assert error_of(run(build(case_id))) == expected_error(case_id)


BAD = {
    "action": "draft",
    "ref": "esc-7781",
    "date": "2026-02-30",
    "queue": "Closing Review",
    "side": "lender",
    "minus": "-300",
}
# (id, base, edits, code, reason, path)
ADJACENT_PAIRS = [
    ("list_has_no_action", "list", {}, "INVALID_REQUEST", "not_an_object", ""),
    (
        "bad_action_and_unknown_key",
        "purchase_example",
        {"action": "draft", "notes": 1},
        "INVALID_REQUEST",
        "invalid_value",
        "action",
    ),
    (
        "unknown_key_and_bad_container",
        "purchase_example",
        {"notes": 1, "boilerplate": "x"},
        "INVALID_REQUEST",
        "unknown_field",
        "",
    ),
    (
        "bad_container_and_bad_reference",
        "purchase_example",
        {"boilerplate": "x", "order.order_reference": BAD["ref"]},
        "INVALID_REQUEST",
        "wrong_type",
        "boilerplate",
    ),
    (
        "bad_reference_and_bad_date",
        "purchase_example",
        {"order.order_reference": BAD["ref"], "order.closing_date": BAD["date"]},
        "INVALID_REQUEST",
        "invalid_value",
        "order.order_reference",
    ),
    (
        "bad_date_and_bad_amount",
        "purchase_example",
        {"order.closing_date": BAD["date"], "order.amounts.deposits_held": "1.234"},
        "INVALID_DATE",
        "invalid_value",
        "order.closing_date",
    ),
    (
        "bad_expected_total_and_refinance_consideration",
        "refinance_example",
        {
            "order.expected_totals.buyer_due": "1,800.00",
            "order.amounts.consideration": "1000",
        },
        "INVALID_AMOUNT",
        "invalid_value",
        "order.expected_totals.buyer_due",
    ),
    (
        "refinance_deposits_and_no_template",
        "refinance_example",
        {"order.amounts.deposits_held": "5.00", "templates": []},
        "TRANSACTION_AMOUNTS_INCONSISTENT",
        "not_zero",
        "order.amounts.deposits_held",
    ),
    (
        "template_not_a_string_and_unknown_template",
        "purchase_example",
        {"templates": ["deed_of_trust", 5]},
        "INVALID_REQUEST",
        "wrong_type",
        "templates[1]",
    ),
    (
        "unknown_template_and_repeated_template",
        "purchase_example",
        {"templates": ["closing_statement", "deed_of_trust", "closing_statement"]},
        "UNKNOWN_TEMPLATE",
        "invalid_value",
        "templates[1]",
    ),
    (
        "repeated_template_and_template_not_applicable",
        "refinance_example",
        {
            "templates": [
                "closing_statement",
                "closing_statement",
                "transfer_instrument_draft",
            ]
        },
        "DUPLICATE_TEMPLATE",
        "duplicate",
        "templates[1]",
    ),
    (
        "template_not_applicable_and_bad_passage",
        "refinance_example",
        {"templates": ["transfer_instrument_draft"], "boilerplate.limitation": "   "},
        "TEMPLATE_NOT_APPLICABLE",
        "not_applicable",
        "templates[0]",
    ),
    (
        "bad_passage_and_bad_queue",
        "purchase_example",
        {"boilerplate.limitation": "   ", "review_queue": BAD["queue"]},
        "BOILERPLATE_INVALID",
        "invalid_value",
        "boilerplate.limitation",
    ),
    (
        "bad_queue_and_bad_fee_side",
        "purchase_example",
        {"review_queue": BAD["queue"], "fee_inputs[0].charged_to": BAD["side"]},
        "INVALID_REQUEST",
        "invalid_value",
        "review_queue",
    ),
    (
        "bad_fee_side_and_bad_fee_amount",
        "purchase_example",
        {"fee_inputs[0].charged_to": BAD["side"], "fee_inputs[0].amount": BAD["minus"]},
        "INVALID_REQUEST",
        "invalid_value",
        "fee_inputs[0].charged_to",
    ),
    (
        "bad_fee_amount_and_repeated_fee_code",
        "purchase_example",
        {"fee_inputs[0].amount": BAD["minus"], "fee_inputs[3].fee_code": "title_exam"},
        "INVALID_AMOUNT",
        "invalid_value",
        "fee_inputs[0].amount",
    ),
    (
        "repeated_fee_code_and_seller_side_in_one_fee",
        "refinance_example",
        {"fee_inputs[1].fee_code": "lender_fee", "fee_inputs[1].charged_to": "seller"},
        "DUPLICATE_FEE_CODE",
        "duplicate",
        "fee_inputs[1].fee_code",
    ),
    (
        "repeated_fee_code_and_seller_fee_in_refinance",
        "refinance_example",
        {"fee_inputs[2].fee_code": "lender_fee", "fee_inputs[1].charged_to": "seller"},
        "FEE_SIDE_NOT_APPLICABLE",
        "not_applicable",
        "fee_inputs[1].charged_to",
    ),
    (
        "seller_fee_in_refinance_and_bad_finding",
        "refinance_example",
        {"fee_inputs[1].charged_to": "seller", "title_findings[0].target_section": "x"},
        "FEE_SIDE_NOT_APPLICABLE",
        "not_applicable",
        "fee_inputs[1].charged_to",
    ),
    (
        "bad_finding_and_repeated_finding_code",
        "purchase_example",
        {
            "title_findings[1].target_section": "x",
            "title_findings[2].finding_code": "EX-01",
        },
        "INVALID_REQUEST",
        "invalid_value",
        "title_findings[1].target_section",
    ),
    (
        "repeated_finding_code_on_an_unverified_exception",
        "purchase_example",
        {
            "title_findings[2].finding_code": "EX-01",
            "title_findings[2].is_exception": True,
            "title_findings[2].verified": False,
        },
        "DUPLICATE_FINDING_CODE",
        "duplicate",
        "title_findings[2].finding_code",
    ),
    (
        "repeated_finding_code_and_unverified_exception",
        "purchase_example",
        {
            "title_findings[2].finding_code": "EX-01",
            "title_findings[0].verified": False,
        },
        "UNVERIFIED_EXCEPTION",
        "unverified_exception",
        "title_findings[0].verified",
    ),
    (
        "unverified_exception_and_bad_retention",
        "purchase_example",
        {"title_findings[0].verified": False, "retention_days": 0},
        "UNVERIFIED_EXCEPTION",
        "unverified_exception",
        "title_findings[0].verified",
    ),
]


@pytest.mark.parametrize(
    "base, edits, code, reason, path",
    [pair[1:] for pair in ADJACENT_PAIRS],
    ids=[pair[0] for pair in ADJACENT_PAIRS],
)
def test_first_failing_check_wins_for_adjacent_checks(base, edits, code, reason, path):
    assert error_of(run(edited(base, edits))) == (code, _detail(reason, path or None))


@pytest.mark.parametrize(
    "edits, code, path",
    [
        pytest.param(
            {"fee_inputs[0].amount": "-1", "fee_inputs[1].label": ""},
            "INVALID_AMOUNT",
            "fee_inputs[0].amount",
            id="fees",
        ),
        pytest.param(
            {"title_findings[0].summary": "", "title_findings[1].finding_code": "x"},
            "INVALID_REQUEST",
            "title_findings[0].summary",
            id="findings",
        ),
    ],
)
def test_item_checks_run_item_by_item(edits, code, path):
    assert error_of(run(edited("purchase_example", edits))) == (
        code,
        _detail("invalid_value", path),
    )


@pytest.mark.parametrize(
    "base, edits, code, reason, path",
    [
        pytest.param(
            "refinance_example",
            {"fee_inputs[0].charged_to": "seller", "fee_inputs[1].amount": "-1"},
            "FEE_SIDE_NOT_APPLICABLE",
            "not_applicable",
            "fee_inputs[0].charged_to",
            id="seller_fee_before_a_later_bad_amount",
        ),
        pytest.param(
            "purchase_example",
            {"fee_inputs[1].fee_code": "title_exam", "fee_inputs[2].label": ""},
            "DUPLICATE_FEE_CODE",
            "duplicate",
            "fee_inputs[1].fee_code",
            id="repeated_fee_code_before_a_later_bad_label",
        ),
        pytest.param(
            "purchase_example",
            {
                "title_findings[0].verified": False,
                "title_findings[1].finding_code": "x",
            },
            "UNVERIFIED_EXCEPTION",
            "unverified_exception",
            "title_findings[0].verified",
            id="unverified_exception_before_a_later_bad_code",
        ),
        pytest.param(
            "purchase_example",
            {
                "title_findings[1].finding_code": "EX-01",
                "title_findings[2].target_section": "x",
            },
            "DUPLICATE_FINDING_CODE",
            "duplicate",
            "title_findings[1].finding_code",
            id="repeated_finding_code_before_a_later_bad_section",
        ),
    ],
)
def test_each_fee_and_finding_is_checked_in_full_before_the_next(
    base, edits, code, reason, path
):
    assert error_of(run(edited(base, edits))) == (code, _detail(reason, path))


@pytest.mark.parametrize(
    "edits, path, reason, limit",
    [
        pytest.param({"fee_inputs": []}, "fee_inputs", "too_few_items", 1, id="no_fee"),
        pytest.param(
            {"title_findings": []},
            "title_findings",
            "too_few_items",
            1,
            id="no_finding",
        ),
        pytest.param(
            {"templates": ["closing_statement"] * 5},
            "templates",
            "too_many_items",
            4,
            id="five_templates",
        ),
    ],
)
def test_fee_and_finding_minimums_and_the_template_cap(edits, path, reason, limit):
    assert error_of(run(edited("purchase_example", edits))) == (
        "INVALID_REQUEST",
        _detail(reason, path, limit),
    )


def test_fee_and_title_result_counts_admit_their_maxima_and_reject_one_more():
    fee = {"fee_code": "f", "label": "Fee", "amount": "1.00", "charged_to": "buyer"}
    finding = {
        "finding_code": "F",
        "verified": True,
        "summary": "Note.",
        "is_exception": False,
        "target_section": "notes",
    }
    fees = [dict(fee, fee_code="f%03d" % n) for n in range(200)]
    findings = [dict(finding, finding_code="F%03d" % n) for n in range(200)]
    params = edited(
        "purchase_example", {"fee_inputs": fees, "title_findings": findings}
    )
    result = run(params)
    assert result["status"] == "completed"
    assert result["reconciliation"]["buyer_charges"] == "200.00"
    too_many = edited(params, {"fee_inputs": fees + [dict(fee, fee_code="z")]})
    assert error_of(run(too_many)) == (
        "INVALID_REQUEST",
        _detail("too_many_items", "fee_inputs", 200),
    )
    too_many = edited(
        params, {"title_findings": findings + [dict(finding, finding_code="Z")]}
    )
    assert error_of(run(too_many)) == (
        "INVALID_REQUEST",
        _detail("too_many_items", "title_findings", 200),
    )


# --------------------------------------------------------------------------
# Examples
# --------------------------------------------------------------------------


def _fixture_result(case):
    return run(_read_json("fixtures/%s_params.json" % case))


@pytest.mark.parametrize("case", FIXTURE_CASES)
def test_every_fixture_gives_its_expected_output(case):
    expected = _read_json("fixtures/expected_%s.json" % case)
    assert canonical(_fixture_result(case)) == canonical(expected)


def test_example_assemble_balanced_purchase():
    result = _fixture_result("assemble_balanced_purchase")
    assert list(result) == ASSEMBLE_KEYS
    assert body(result, "closing_statement").split("\n")[13:17] == [
        "Title examination (title_exam): 450.00 USD - buyer [fee_inputs[0]]",
        "Escrow fee (escrow_fee): 1,100.00 USD - split: buyer 550.00 USD, "
        "seller 550.00 USD [fee_inputs[1]]",
        "Broker commission (broker_commission): 23,100.00 USD - seller [fee_inputs[2]]",
        "Recording (recording): 150.00 USD - buyer [fee_inputs[3]]",
    ]
    assert result["reconciliation"]["computed_buyer_due"] == "71150.00"


def test_example_reconcile_held_refinance():
    result = _fixture_result("reconcile_held_refinance")
    assert result["package_status"] == "held"
    assert result["reconciliation"]["discrepancies"] == [
        {
            "figure": "buyer_due",
            "expected_value": "1800.00",
            "computed_value": "1860.00",
            "difference": "60.00",
        }
    ]


def test_example_assemble_transfer_with_missing_items():
    result = _fixture_result("assemble_transfer_missing_items")
    assert result["documents"][0]["missing_slots"] == [
        "parties.buyer",
        "property_description",
        "closing_date",
    ]
    assert result["review_routing"]["retention_days"] == 2555
    assert "SV-8" not in body(result, "transfer_instrument_draft")


# --------------------------------------------------------------------------
# Reconciliation
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "base, figures",
    [
        pytest.param(
            "purchase_example",
            ("1150.00", "23650.00", "71150.00", "361350.00"),
            id="purchase",
        ),
        pytest.param(
            "refinance_example", ("1860.00", "0.00", "1860.00", "0.00"), id="refinance"
        ),
        pytest.param(
            "transfer_example",
            ("180.00", "250.00", "98180.00", "97750.00"),
            id="transfer",
        ),
    ],
)
def test_totals_per_transaction_type(base, figures):
    rec = run(edited(base, {"action": "reconcile"}))["reconciliation"]
    keys = (
        "buyer_charges",
        "seller_charges",
        "computed_buyer_due",
        "computed_seller_due",
    )
    assert tuple(rec[key] for key in keys) == figures


@pytest.mark.parametrize(
    "amount, buyer, seller",
    [
        ("1.11", "0.56", "0.55"),
        ("0.01", "0.01", "0.00"),
        ("1100.00", "550.00", "550.00"),
    ],
)
def test_split_fee_odd_cent_goes_to_the_buyer(amount, buyer, seller):
    result = run(edited("purchase_example", {"fee_inputs[1].amount": amount}))
    line = body(result, "closing_statement").split("\n")[14]
    assert line.endswith(
        "split: buyer %s USD, seller %s USD [fee_inputs[1]]" % (buyer, seller)
    )


@pytest.mark.parametrize(
    "edits, figures, expected_buyer_due",
    [
        pytest.param(
            {"order.expected_totals.buyer_due": "71150.01"},
            [("buyer_due", "-0.01")],
            "71150.01",
            id="buyer_due",
        ),
        pytest.param(
            {"order.expected_totals.seller_due": "361000"},
            [("seller_due", "350.00")],
            "71150.00",
            id="seller_due",
        ),
        pytest.param(
            {
                "order.expected_totals.buyer_due": "-50",
                "order.expected_totals.seller_due": "0",
            },
            [("buyer_due", "71200.00"), ("seller_due", "361350.00")],
            "-50.00",
            id="both",
        ),
    ],
)
def test_discrepancy_cases(edits, figures, expected_buyer_due):
    rec = run(edited("purchase_example", edits))["reconciliation"]
    assert rec["balanced"] is False
    assert [(d["figure"], d["difference"]) for d in rec["discrepancies"]] == figures
    assert rec["expected_buyer_due"] == expected_buyer_due
    for item in rec["discrepancies"]:
        assert item["expected_value"] == rec["expected_" + item["figure"]]
        assert item["computed_value"] == rec["computed_" + item["figure"]]


def test_package_is_held_exactly_when_not_balanced():
    ready = _fixture_result("assemble_balanced_purchase")
    held = run(edited("purchase_example", {"order.expected_totals.seller_due": "1.00"}))
    assert (ready["package_status"], held["package_status"]) == (
        "ready_for_review",
        "held",
    )
    for result, pair in (
        (ready, (True, "ready_for_review")),
        (held, (False, "held")),
    ):
        assert (result["reconciliation"]["balanced"], result["package_status"]) == pair
        assert [d["template_id"] for d in result["documents"]] == [
            "closing_statement",
            "settlement_summary",
        ]
    assert held["review_routing"]["package_status"] == "held"
    for document in held["documents"]:
        lines = document["body"].split("\n")
        assert lines[-1] == "Package status: held."
        assert "Reconciled: no - package held" in lines
    assert "Consideration: 385,000.00 USD [order.amounts.consideration]" in body(
        held, "closing_statement"
    )


@pytest.mark.parametrize("value", ["-0", "-0.00", "0", "0.00"])
def test_signed_expected_totals_and_negative_zero(value):
    rec = run(edited("refinance_example", {"order.expected_totals.seller_due": value}))[
        "reconciliation"
    ]
    assert rec["expected_seller_due"] == "0.00"
    assert [d["figure"] for d in rec["discrepancies"]] == ["buyer_due"]


def test_reconcile_returns_the_reconciliation_only():
    result = run(edited("transfer_example", {"action": "reconcile"}))
    assert list(result) == ["status", "package_status", "reconciliation"]


# --------------------------------------------------------------------------
# Documents
# --------------------------------------------------------------------------


@pytest.mark.parametrize("template_id, transaction_type", APPLICABLE)
def test_template_sections_and_section_count(template_id, transaction_type):
    result = run(full(transaction_type, [template_id]))
    document = result["documents"][0]
    headers = [line for line in document["body"].split("\n") if line.startswith("== ")]
    names = SECTIONS[template_id]
    assert headers == ["== %d. %s ==" % (n, name) for n, name in enumerate(names, 1)]
    assert document["section_count"] == len(names)
    assert document["boilerplate_attached"] is True
    assert document["missing_slots"] == []
    assert document["body"].split("\n")[
        0
    ] == "%s - DRAFT - UNSIGNED - order ESC-7781" % (document["title"])


def test_both_passages_appear_verbatim_in_every_document():
    disclaimer = "First notice line.\nSecond notice line with a separator."
    limitation = "Limitation text kept as given, with a\u2029separator."
    for template_id, transaction_type in APPLICABLE:
        params = full(transaction_type, [template_id])
        params["boilerplate"] = {"disclaimer": disclaimer, "limitation": limitation}
        text = run(params)["documents"][0]["body"]
        assert "NOTICES ==\n%s\n%s\n== " % (disclaimer, limitation) in text


AMOUNT_IN_TEXT = re.compile(r"[0-9]\.[0-9]{2} [A-Z]{3}\b", re.ASCII)
TAG = re.compile(
    r"\[(order\.amounts\.[a-z_]+|fee_inputs\[[0-9]+\]|order\.expected_totals\.[a-z_]+|computed)\]$",
    re.ASCII,
)


# The number of amount lines of each pair of APPLICABLE, in the same order.
AMOUNT_LINE_COUNTS = (11, 9, 11, 8, 7, 8, 1, 1, 7, 8)
# The source mark that ends each amount line, by the text before its first colon.
AMOUNT_LINE_MARKS = {
    "Consideration": "[order.amounts.consideration]",
    "Deposits held": "[order.amounts.deposits_held]",
    "Loan principal": "[order.amounts.loan_principal]",
    "Title examination (title_exam)": "[fee_inputs[0]]",
    "Escrow fee (escrow_fee)": "[fee_inputs[1]]",
    "Escrow fee (escrow_fee), buyer share": "[fee_inputs[1]]",
    "Broker commission (broker_commission)": "[fee_inputs[2]]",
    "Recording (recording)": "[fee_inputs[3]]",
    "Buyer charges": "[computed]",
    "Borrower charges": "[computed]",
    "Seller charges": "[computed]",
    "Total": "[computed]",
    "Buyer due": "[order.expected_totals.buyer_due]",
    "Borrower due": "[order.expected_totals.buyer_due]",
    "Seller due": "[order.expected_totals.seller_due]",
}
DUE_LINE = re.compile(
    r"[A-Z][a-z]+ due: computed -?[0-9][0-9,]*\.[0-9]{2} USD, "
    r"expected -?[0-9][0-9,]*\.[0-9]{2} USD \[[a-z._]+\]",
    re.ASCII,
)


def test_every_figure_line_carries_a_source_tag():
    for pair, count in zip(APPLICABLE, AMOUNT_LINE_COUNTS, strict=True):
        template_id, transaction_type = pair
        text = run(full(transaction_type, [template_id]))["documents"][0]["body"]
        lines = [line for line in text.split("\n") if AMOUNT_IN_TEXT.search(line)]
        assert len(lines) == count, pair
        for line in lines:
            assert TAG.search(line), line
            label = line.partition(": ")[0]
            mark = AMOUNT_LINE_MARKS[label]
            assert line.endswith(" " + mark), line
            assert line.count("[") == mark.count("["), line
            assert label.endswith(" due") == bool(DUE_LINE.fullmatch(line)), line


def test_signature_lines_of_the_fixed_text_read_not_signed():
    for template_id, transaction_type in APPLICABLE:
        lines = run(full(transaction_type, [template_id]))["documents"][0][
            "body"
        ].split("\n")
        signature = [line for line in lines if "signature" in line]
        signing = [line for line in lines if "sign" in line.translate(LOWER)]
        if template_id == "transfer_instrument_draft":
            assert signature == [
                "Grantor signature: [NOT SIGNED]",
                "Grantee signature: [NOT SIGNED]",
            ]
        else:
            assert signature == []
        assert signing == [lines[0]] + signature + [lines[-2]]
        assert lines[-2].endswith("; not signed and not executed.")


LOWER = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz")


def test_refinance_labels_read_borrower():
    result = run(full("refinance", ["closing_statement", "settlement_summary"]))
    statement = body(result, "closing_statement").split("\n")
    assert statement[6:8] == ["Borrower: Buyer One LLC", "Lender: %s" % LENDER]
    assert (
        statement[13]
        == "Title examination (title_exam): 450.00 USD - borrower [fee_inputs[0]]"
    )
    for template_id in ("closing_statement", "settlement_summary"):
        text = body(result, template_id)
        assert "Borrower charges: 24,800.00 USD [computed]" in text
        assert "Seller charges:" not in text and "Buyer charges:" not in text
        lines = text.split("\n")
        assert sum(" - borrower [fee_inputs[" in line for line in lines) == 4
        assert not [line for line in lines if line.startswith("Buyer")]
        assert (
            "Borrower due: computed 24,800.00 USD, expected 71,150.00 USD "
            "[order.expected_totals.buyer_due]" in text
        )
        assert (
            "Seller due: computed 0.00 USD, expected 361,350.00 USD "
            "[order.expected_totals.seller_due]" in text
        )


LENDER_PURCHASE_BODY = [
    "LENDER DISCLOSURE - DRAFT - UNSIGNED - order ESC-7781",
    "== 1. LOAN ==",
    "Lender: Lender Three Bank",
    "Borrower: Buyer One LLC",
    "Loan principal: 300,000.00 USD [order.amounts.loan_principal]",
    "== 2. BORROWER CHARGES ==",
    "Title examination (title_exam): 450.00 USD [fee_inputs[0]]",
    "Escrow fee (escrow_fee), buyer share: 550.00 USD [fee_inputs[1]]",
    "Recording (recording): 150.00 USD [fee_inputs[3]]",
    "Total: 1,150.00 USD [computed]",
    "== 3. TOTALS ==",
    "Buyer charges: 1,150.00 USD [computed]",
    "Buyer due: computed 71,150.00 USD, expected 71,150.00 USD [order.expected_totals.buyer_due]",
    "Reconciled: yes",
    "== 4. NOTICES ==",
    "This draft is prepared for review and is not a final or executed document.",
    "Figures are taken from the order and fee inputs supplied and are not independently verified.",
    "== 5. STATUS ==",
    "Prepared for review in queue closing_review; not signed and not executed.",
    "Package status: ready_for_review.",
]


def test_lender_disclosure_totals_follow_the_transaction_type():
    purchase = run(full("purchase", ["lender_disclosure_draft"]))
    assert purchase["documents"][0]["body"] == "\n".join(LENDER_PURCHASE_BODY)
    refinance = run(full("refinance", ["lender_disclosure_draft"]))
    lines = refinance["documents"][0]["body"].split("\n")
    assert lines[2:4] == ["Lender: Lender Three Bank", "Borrower: Buyer One LLC"]
    assert lines[5] == "== 2. BORROWER CHARGES =="
    assert "Borrower charges: 24,800.00 USD [computed]" in lines
    assert not [line for line in lines if line.startswith(("Buyer ", "Seller "))]
    start = lines.index("== 3. TOTALS ==")
    assert lines[start + 1 : start + 5] == [
        "Borrower charges: 24,800.00 USD [computed]",
        "Borrower due: computed 24,800.00 USD, expected 71,150.00 USD "
        "[order.expected_totals.buyer_due]",
        "Reconciled: no - package held",
        "== 4. NOTICES ==",
    ]


def test_borrower_charges_follow_fee_order_and_leave_out_seller_fees():
    fees = [
        {
            "fee_code": "s1",
            "label": "Seller item",
            "amount": "9.00",
            "charged_to": "seller",
        },
        {
            "fee_code": "p1",
            "label": "Split item",
            "amount": "3.01",
            "charged_to": "split",
        },
        {
            "fee_code": "b1",
            "label": "Buyer item",
            "amount": "2.00",
            "charged_to": "buyer",
        },
    ]
    result = run(full("purchase", ["lender_disclosure_draft"], {"fee_inputs": fees}))
    lines = result["documents"][0]["body"].split("\n")
    start = lines.index("== 2. BORROWER CHARGES ==")
    assert lines[start + 1 : start + 5] == [
        "Split item (p1), buyer share: 1.51 USD [fee_inputs[1]]",
        "Buyer item (b1): 2.00 USD [fee_inputs[2]]",
        "Total: 3.51 USD [computed]",
        "== 3. TOTALS ==",
    ]


def test_absent_optional_amount_shows_none():
    result = run(edited("transfer_example", {"templates": ["closing_statement"]}))
    lines = body(result, "closing_statement").split("\n")
    assert lines[9:12] == [
        "Consideration: 98,000.00 EUR [order.amounts.consideration]",
        "Deposits held: none [order.amounts.deposits_held]",
        "Loan principal: none [order.amounts.loan_principal]",
    ]


@pytest.mark.parametrize("principal", [DROP, "0", "0.00"])
def test_loan_principal_missing_in_the_lender_disclosure(principal):
    templates = ["lender_disclosure_draft", "closing_statement"]
    result = run(
        full("purchase", templates, {"order.amounts.loan_principal": principal})
    )
    lender = result["documents"][0]
    assert "Loan principal: [MISSING: order.amounts.loan_principal]" in lender[
        "body"
    ].split("\n")
    assert lender["missing_slots"] == ["order.amounts.loan_principal"]
    assert result["missing_items"] == [
        {
            "code": "LOAN_PRINCIPAL_MISSING",
            "ref": "order.amounts.loan_principal",
            "text": "The loan principal is not provided.",
        }
    ]
    shown = "none" if principal is DROP else "0.00 USD"
    assert "Loan principal: %s [order.amounts.loan_principal]" % shown in body(
        result, "closing_statement"
    )


def test_title_lists_follow_input_order_and_show_none_when_empty():
    findings = [
        {
            "finding_code": "ZZ-2",
            "verified": True,
            "summary": "Second.",
            "is_exception": True,
            "target_section": "exceptions",
        },
        {
            "finding_code": "AA-1",
            "verified": True,
            "summary": "First.",
            "is_exception": True,
            "target_section": "exceptions",
        },
    ]
    lines = body(
        run(edited("purchase_example", {"title_findings": findings})),
        "closing_statement",
    ).split("\n")
    start = lines.index("== 5. TITLE ==")
    assert lines[start + 1 : start + 7] == [
        "Exceptions:",
        "- ZZ-2: Second.",
        "- AA-1: First.",
        "Requirements:",
        "- none",
        "Notes:",
    ]
    assert lines[start + 7] == "- none"
    assert lines[start + 8] == "== 6. NOTICES =="


def test_document_amounts_carry_separators_and_the_currency_code():
    edits = {
        "order.amounts.consideration": "1234567.89",
        "order.amounts.loan_principal": "2000000",
        "order.amounts.deposits_held": DROP,
    }
    result = run(edited("purchase_example", edits))
    text = body(result, "closing_statement")
    assert "Consideration: 1,234,567.89 USD [order.amounts.consideration]" in text
    assert "Loan principal: 2,000,000.00 USD [order.amounts.loan_principal]" in text
    assert "Buyer due: computed -764,282.11 USD, expected 71,150.00 USD" in text
    assert result["reconciliation"]["computed_buyer_due"] == "-764282.11"
    grouped = re.compile(r"[0-9]{1,3}(,[0-9]{3})*\.[0-9]{2} USD", re.ASCII)
    for template_id, transaction_type in APPLICABLE:
        text = run(full(transaction_type, [template_id]))["documents"][0]["body"]
        amounts = re.findall(r"[0-9][0-9,]*\.[0-9]{2}[^\n]{0,4}", text, re.ASCII)
        assert amounts, (template_id, transaction_type)
        for amount in amounts:
            assert grouped.fullmatch(amount), amount


def test_bodies_have_no_trailing_line_feed():
    cases = ("assemble_balanced_purchase", "assemble_transfer_missing_items")
    results = [_fixture_result(case) for case in cases]
    for result in results + [run(full("purchase", list(SECTIONS)))]:
        documents = result["documents"]
        assert documents
        for document in documents:
            assert document["body"].startswith(document["title"])
            assert not document["body"].endswith("\n")
            assert "\n\n" not in document["body"]


# --------------------------------------------------------------------------
# Missing items and exception placements
# --------------------------------------------------------------------------

MISSING_CASES = {
    "CLOSING_DATE_MISSING": (
        {"order.closing_date": DROP},
        "closing_date",
        "The closing date is not provided.",
    ),
    "PARTY_MISSING": (
        {"parties.seller": DROP},
        "parties.seller",
        "Party seller is not provided.",
    ),
    "PROPERTY_MISSING": (
        {"property_description": DROP},
        "property_description",
        "The property description is not provided.",
    ),
    "LOAN_PRINCIPAL_MISSING": (
        {
            "templates": ["lender_disclosure_draft", "closing_statement"],
            "parties.lender": "L",
            "order.amounts.loan_principal": DROP,
        },
        "order.amounts.loan_principal",
        "The loan principal is not provided.",
    ),
    "FINDING_NOT_VERIFIED": (
        {"title_findings[1].verified": False},
        "RQ-02",
        "Title finding RQ-02 is not verified and is left out of the documents.",
    ),
    "EXCEPTION_UNPLACED": (
        {"templates": ["settlement_summary"]},
        "EX-01",
        "Exception EX-01 targets the exceptions section, which no requested document carries.",
    ),
}


@pytest.mark.parametrize("code", sorted(MISSING_CASES))
def test_missing_item_codes(code):
    edits, ref, text = MISSING_CASES[code]
    result = run(edited("purchase_example", edits))
    assert result["missing_items"] == [{"code": code, "ref": ref, "text": text}]
    balanced = result["reconciliation"]["balanced"]
    assert result["package_status"] == ("ready_for_review" if balanced else "held")


def test_lender_disclosure_alone_lists_the_principal_and_the_unplaced_exception():
    edits = {
        "templates": ["lender_disclosure_draft"],
        "parties.lender": "L",
        "order.amounts.loan_principal": DROP,
    }
    result = run(edited("purchase_example", edits))
    assert [(m["code"], m["ref"]) for m in result["missing_items"]] == [
        ("LOAN_PRINCIPAL_MISSING", "order.amounts.loan_principal"),
        ("EXCEPTION_UNPLACED", "EX-01"),
    ]
    assert "RQ-02" not in canonical(result) and "NT-03" not in canonical(result)


def test_missing_slots_are_rendered_and_never_filled():
    edits = {"parties": {}, "property_description": DROP, "order.closing_date": DROP}
    edits["order.amounts.loan_principal"] = DROP
    templates = ["closing_statement", "transfer_instrument_draft"]
    templates.append("lender_disclosure_draft")
    result = run(edited("purchase_example", dict(edits, templates=templates)))
    for document in result["documents"]:
        for ref in document["missing_slots"]:
            assert document["body"].count("[MISSING: %s]" % ref) == 1
    assert result["documents"][0]["missing_slots"] == [
        "closing_date",
        "property_description",
        "parties.buyer",
        "parties.seller",
    ]
    assert result["documents"][1]["missing_slots"] == [
        "parties.seller",
        "parties.buyer",
        "property_description",
        "closing_date",
    ]
    assert result["documents"][2]["missing_slots"] == [
        "parties.lender",
        "parties.buyer",
        "order.amounts.loan_principal",
    ]


@pytest.mark.parametrize("section", ["exceptions", "requirements", "notes"])
def test_unverified_non_exception_appears_in_no_body_and_is_listed(section):
    edits = {
        "title_findings[1].verified": False,
        "title_findings[1].target_section": section,
    }
    result = run(full("purchase", list(SECTIONS), edits))
    assert [d["template_id"] for d in result["documents"]] == list(SECTIONS)
    for document in result["documents"]:
        assert "RQ-02" not in document["body"]
        assert "Payoff letter" not in document["body"]
    assert "Requirements:\n- none\nNotes:" in body(result, "closing_statement")
    assert [(m["code"], m["ref"]) for m in result["missing_items"]] == [
        ("FINDING_NOT_VERIFIED", "RQ-02")
    ]
    placements = [p["finding_code"] for p in result["exception_placements"]]
    assert placements == ["EX-01"]


def test_missing_items_follow_the_registry_then_first_appearance():
    edits = {
        "parties": {},
        "property_description": DROP,
        "order.closing_date": DROP,
        "order.amounts.loan_principal": DROP,
        "title_findings[2].verified": False,
        "title_findings[1].verified": False,
        "templates": ["lender_disclosure_draft", "closing_statement"],
    }
    result = run(edited("purchase_example", edits))
    assert [(m["code"], m["ref"]) for m in result["missing_items"]] == [
        ("CLOSING_DATE_MISSING", "closing_date"),
        ("PARTY_MISSING", "parties.lender"),
        ("PARTY_MISSING", "parties.buyer"),
        ("PARTY_MISSING", "parties.seller"),
        ("PROPERTY_MISSING", "property_description"),
        ("LOAN_PRINCIPAL_MISSING", "order.amounts.loan_principal"),
        ("FINDING_NOT_VERIFIED", "RQ-02"),
        ("FINDING_NOT_VERIFIED", "NT-03"),
    ]
    edits["templates"] = ["lender_disclosure_draft", "transfer_instrument_draft"]
    edits["title_findings[0].target_section"] = "notes"
    items = run(edited("purchase_example", edits))["missing_items"]
    assert items[:-1] == result["missing_items"]
    assert (items[-1]["code"], items[-1]["ref"]) == ("EXCEPTION_UNPLACED", "EX-01")


def test_reconcile_lists_no_missing_items_and_assemble_lists_unverified_findings():
    params = edited("transfer_example", {"templates": ["settlement_summary"]})
    reconciled = run(edited(params, {"action": "reconcile"}))
    assert reconciled["status"] == "completed"
    assert "missing_items" not in reconciled
    assert [m["code"] for m in run(params)["missing_items"]] == [
        "FINDING_NOT_VERIFIED",
        "EXCEPTION_UNPLACED",
    ]


def test_exception_placements_list_carrying_documents_in_request_order():
    extra = {
        "finding_code": "NX-9",
        "verified": True,
        "summary": "Exception noted.",
        "is_exception": True,
        "target_section": "notes",
    }
    params = full(
        "purchase",
        ["transfer_instrument_draft", "settlement_summary", "closing_statement"],
        {"title_findings": BASES["purchase_example"]["title_findings"] + [extra]},
    )
    assert run(params)["exception_placements"] == [
        {
            "finding_code": "EX-01",
            "section": "exceptions",
            "documents": ["transfer_instrument_draft", "closing_statement"],
        },
        {
            "finding_code": "NX-9",
            "section": "notes",
            "documents": ["closing_statement"],
        },
    ]


def test_verified_requirement_without_a_carrying_template_is_not_listed():
    params = edited(
        "purchase_example",
        {
            "templates": ["settlement_summary"],
            "title_findings": [BASES["purchase_example"]["title_findings"][1]],
        },
    )
    result = run(params)
    assert "RQ-02" not in canonical(result["documents"])
    assert result["missing_items"] == [] and result["exception_placements"] == []


def test_exception_whose_section_no_requested_document_carries_is_unplaced():
    params = edited(
        "purchase_example",
        {
            "templates": ["transfer_instrument_draft"],
            "title_findings[0].target_section": "notes",
        },
    )
    result = run(params)
    assert result["exception_placements"] == [
        {"finding_code": "EX-01", "section": "notes", "documents": []}
    ]
    assert result["missing_items"] == [
        {
            "code": "EXCEPTION_UNPLACED",
            "ref": "EX-01",
            "text": "Exception EX-01 targets the notes section, which no requested "
            "document carries.",
        }
    ]
    assert "EX-01" not in body(result, "transfer_instrument_draft")


def test_absent_deposit_reads_none_and_is_not_listed():
    result = run(edited("purchase_example", {"order.amounts.deposits_held": DROP}))
    lines = body(result, "closing_statement").split("\n")
    assert "Deposits held: none [order.amounts.deposits_held]" in lines
    assert [d["missing_slots"] for d in result["documents"]] == [[], []]
    assert result["missing_items"] == []


def test_absent_loan_principal_reads_none_in_amounts_and_is_missing_for_the_lender():
    templates = ["closing_statement", "lender_disclosure_draft"]
    result = run(full("purchase", templates, {"order.amounts.loan_principal": DROP}))
    statement, lender = result["documents"]
    line = "Loan principal: none [order.amounts.loan_principal]"
    assert line in statement["body"].split("\n")
    assert statement["missing_slots"] == []
    line = "Loan principal: [MISSING: order.amounts.loan_principal]"
    assert line in lender["body"].split("\n")
    assert lender["missing_slots"] == ["order.amounts.loan_principal"]
    assert [(m["code"], m["ref"]) for m in result["missing_items"]] == [
        ("LOAN_PRINCIPAL_MISSING", "order.amounts.loan_principal")
    ]


def test_routing_record_echoes_queue_status_and_retention():
    routing = _fixture_result("assemble_transfer_missing_items")["review_routing"]
    assert routing == {
        "queue": "transfer_review",
        "package_status": "ready_for_review",
        "signature_status": "unsigned",
        "package_ref": "TR-0042",
        "retention_days": 2555,
    }


@pytest.mark.parametrize(
    "value, outcome",
    [
        (1, "completed"),
        (3650, "completed"),
        (0, ("INVALID_REQUEST", "invalid_value")),
        (True, ("INVALID_REQUEST", "wrong_type")),
        ("30", ("INVALID_REQUEST", "wrong_type")),
        (30.0, ("INVALID_REQUEST", "wrong_type")),
        (3651, ("INVALID_REQUEST", "invalid_value")),
    ],
)
def test_retention_days_bounds_and_type(value, outcome):
    result = run(edited("purchase_example", {"retention_days": value}))
    if outcome == "completed":
        assert result["review_routing"]["retention_days"] == value
    else:
        assert error_of(result) == (outcome[0], _detail(outcome[1], "retention_days"))


# --------------------------------------------------------------------------
# Text rules, grammars and dates
# --------------------------------------------------------------------------

ONE_LINE_FIELDS = {
    "fee_inputs[0].label": ("INVALID_REQUEST", 120),
    "title_findings[0].summary": ("INVALID_REQUEST", 500),
    "parties.buyer": ("INVALID_REQUEST", 120),
    "property_description": ("INVALID_REQUEST", 500),
}
TEXT_FAULTS = [
    ("", "invalid_value"),
    ("   ", "invalid_value"),
    ("two\nlines", "invalid_value"),
    ("bell\x07", "invalid_value"),
    ("next\u0085line", "invalid_value"),
    ("lone\ud800", "invalid_value"),
    (7, "wrong_type"),
]


@pytest.mark.parametrize("path", sorted(ONE_LINE_FIELDS))
def test_one_line_text_rules(path):
    code, limit = ONE_LINE_FIELDS[path]
    for value, reason in TEXT_FAULTS:
        assert error_of(run(edited("purchase_example", {path: value}))) == (
            code,
            _detail(reason, path),
        ), value
    too_long = edited("purchase_example", {path: "x" * (limit + 1)})
    assert error_of(run(too_long)) == (code, _detail("too_long", path, limit))
    for value in ("x" * limit, "no break", "line separator", "a\u2029b"):
        result = run(edited("purchase_example", {path: value}))
        assert result["status"] == "completed", value
        lines = len(result["documents"][0]["body"].split("\n"))
        assert lines == len(
            _fixture_result(FIXTURE_CASES[0])["documents"][0]["body"].split("\n")
        )


@pytest.mark.parametrize("passage", ["disclaimer", "limitation"])
def test_passage_rules(passage):
    path = "boilerplate." + passage
    for value, reason in [
        ("", "invalid_value"),
        (" \n ", "invalid_value"),
        ("a\x07", "invalid_value"),
    ] + [
        ("a\u0085b", "invalid_value"),
        ("a\ud800", "invalid_value"),
        (["x"], "wrong_type"),
    ]:
        assert error_of(run(edited("purchase_example", {path: value}))) == (
            "BOILERPLATE_INVALID",
            _detail(reason, path),
        )
    assert error_of(run(edited("purchase_example", {path: "x" * 2001}))) == (
        "BOILERPLATE_INVALID",
        _detail("too_long", path, 2000),
    )
    for value in ("x" * 2000, "two\nlines", "a b", "a\u2029b"):
        assert run(edited("purchase_example", {path: value}))["status"] == "completed"


def test_boilerplate_keys_are_checked():
    missing = edited("purchase_example", {"boilerplate.limitation": DROP})
    assert error_of(run(missing)) == (
        "BOILERPLATE_INVALID",
        _detail("missing_field", "boilerplate.limitation"),
    )
    unknown = edited("purchase_example", {"boilerplate.footer": "x"})
    assert error_of(run(unknown)) == (
        "BOILERPLATE_INVALID",
        _detail("unknown_field", "boilerplate"),
    )
    absent = edited("purchase_example", {"boilerplate": DROP})
    assert error_of(run(absent)) == (
        "INVALID_REQUEST",
        _detail("missing_field", "boilerplate"),
    )


SURROGATE_FIELDS = {
    "action": "INVALID_REQUEST",
    "order.order_reference": "INVALID_REQUEST",
    "order.transaction_type": "INVALID_REQUEST",
    "order.currency": "INVALID_REQUEST",
    "order.closing_date": "INVALID_DATE",
    "order.amounts.consideration": "INVALID_AMOUNT",
    "order.amounts.deposits_held": "INVALID_AMOUNT",
    "order.amounts.loan_principal": "INVALID_AMOUNT",
    "order.expected_totals.buyer_due": "INVALID_AMOUNT",
    "order.expected_totals.seller_due": "INVALID_AMOUNT",
    "templates[1]": "INVALID_REQUEST",
    "boilerplate.disclaimer": "BOILERPLATE_INVALID",
    "review_queue": "INVALID_REQUEST",
    "fee_inputs[1].fee_code": "INVALID_REQUEST",
    "fee_inputs[1].label": "INVALID_REQUEST",
    "fee_inputs[1].charged_to": "INVALID_REQUEST",
    "fee_inputs[1].amount": "INVALID_AMOUNT",
    "title_findings[1].finding_code": "INVALID_REQUEST",
    "title_findings[1].summary": "INVALID_REQUEST",
    "title_findings[1].target_section": "INVALID_REQUEST",
    "parties.seller": "INVALID_REQUEST",
    "property_description": "INVALID_REQUEST",
}


@pytest.mark.parametrize("path", sorted(SURROGATE_FIELDS))
def test_lone_surrogate_fails_the_first_check_that_reads_the_field(path):
    result = run(edited("purchase_example", {path: "\udc00"}))
    assert error_of(result) == (SURROGATE_FIELDS[path], _detail("invalid_value", path))


@pytest.mark.parametrize(
    "path, value, code",
    [
        ("order.order_reference", "ESC-７781", "INVALID_REQUEST"),
        ("order.currency", "ＵSD", "INVALID_REQUEST"),
        ("title_findings[0].finding_code", "EX-０1", "INVALID_REQUEST"),
        ("fee_inputs[0].fee_code", "title_ｅxam", "INVALID_REQUEST"),
        ("review_queue", "closing_ｒeview", "INVALID_REQUEST"),
        ("fee_inputs[0].amount", "４50.00", "INVALID_AMOUNT"),
        ("order.expected_totals.buyer_due", "71150.0٣", "INVALID_AMOUNT"),
    ],
)
def test_grammars_reject_non_ascii_letters_and_digits(path, value, code):
    assert error_of(run(edited("purchase_example", {path: value}))) == (
        code,
        _detail("invalid_value", path),
    )


@pytest.mark.parametrize(
    "value, reason",
    [
        ("2026-02-30", "invalid_value"),
        ("2026-13-01", "invalid_value"),
        ("0000-01-01", "invalid_value"),
        ("２０２６-12-04", "invalid_value"),
        ("2026-12-04\n", "invalid_value"),
        ("2026-12-4", "invalid_value"),
        (20261204, "wrong_type"),
    ],
)
def test_invalid_closing_dates_are_rejected_and_a_leap_day_is_rendered(value, reason):
    result = run(edited("purchase_example", {"order.closing_date": value}))
    assert error_of(result) == ("INVALID_DATE", _detail(reason, "order.closing_date"))
    leap = run(edited("purchase_example", {"order.closing_date": "2028-02-29"}))
    assert "Closing date: 2028-02-29" in body(leap, "closing_statement")


# --------------------------------------------------------------------------
# Error envelope, determinism and decimal context
# --------------------------------------------------------------------------


def test_internal_fault_returns_the_internal_error_envelope(monkeypatch):
    def fault(*args, **kwargs):
        raise RuntimeError("synthetic fault")

    monkeypatch.setattr(_skill_module(), "_reconcile", fault)
    assert run(edited("purchase_example")) == {
        "status": "error",
        "error": {
            "code": "INTERNAL_ERROR",
            "detail": {"reason": "internal_error", "exception": "RuntimeError"},
        },
    }


def test_error_envelope_never_mixes_with_a_result():
    for case in CHECK_CASES:
        result = run(build(case[0]))
        assert error_of(result) == expected_error(case[0])
        assert list(result["error"]["detail"])[0] == "reason"
    for case in FIXTURE_CASES[:3]:
        assert "error" not in _fixture_result(case)


SENTINEL = "Zq7Sentinel"


def test_error_details_never_echo_input_text():
    edits = [
        ({SENTINEL: 1}, "INVALID_REQUEST"),
        ({"order." + SENTINEL: 1}, "INVALID_REQUEST"),
        ({"order.order_reference": SENTINEL}, "INVALID_REQUEST"),
        ({"order.transaction_type": SENTINEL}, "INVALID_REQUEST"),
        ({"templates": [SENTINEL]}, "UNKNOWN_TEMPLATE"),
        ({"boilerplate.disclaimer": SENTINEL + "\x00"}, "BOILERPLATE_INVALID"),
        ({"boilerplate." + SENTINEL: "x"}, "BOILERPLATE_INVALID"),
        ({"review_queue": SENTINEL}, "INVALID_REQUEST"),
        ({"fee_inputs[0].label": SENTINEL + "\n"}, "INVALID_REQUEST"),
        ({"fee_inputs[0]." + SENTINEL: 1}, "INVALID_REQUEST"),
        ({"fee_inputs[0].amount": SENTINEL}, "INVALID_AMOUNT"),
        ({"title_findings[0].summary": SENTINEL + "\x01"}, "INVALID_REQUEST"),
        ({"title_findings[0].target_section": SENTINEL}, "INVALID_REQUEST"),
        ({"parties." + SENTINEL: "x"}, "INVALID_REQUEST"),
        ({"property_description": SENTINEL + "\x02"}, "INVALID_REQUEST"),
    ]
    cases = [(edited("purchase_example", e), code) for e, code in edits] + [
        (build(case[0]), case[3]) for case in CHECK_CASES
    ]
    for params, code in cases:
        result = run(params)
        assert error_of(result)[0] == code
        assert SENTINEL not in canonical(result)
    for case in CHECK_CASES:
        assert error_of(run(build(case[0]))) == expected_error(case[0])


def test_error_detail_does_not_depend_on_key_order():
    edits = [
        {"review_queue": DROP, "templates": DROP},
        {"notes": 1, "more": 2},
        {"order.currency": DROP, "order.order_reference": DROP},
    ]
    cases = [(edited("purchase_example", e), "INVALID_REQUEST") for e in edits] + [
        (build(case[0]), case[3]) for case in CHECK_CASES
    ]
    for params, code in cases:
        result = run(params)
        assert error_of(result)[0] == code
        assert run(reversed_keys(params)) == result


def test_same_input_gives_the_same_output_and_is_not_mutated():
    for case in FIXTURE_CASES:
        params = _read_json("fixtures/%s_params.json" % case)
        before = copy.deepcopy(params)
        assert canonical(run(params)) == canonical(run(params))
        assert (run(params)["status"] == "completed") == (case in FIXTURE_CASES[:3])
        assert params == before


def test_outputs_hold_no_float():
    for case in FIXTURE_CASES:
        result = _fixture_result(case)
        assert (result["status"] == "completed") == (case in FIXTURE_CASES[:3])
        assert not contains_float(result)
    for template_id, transaction_type in APPLICABLE:
        result = run(full(transaction_type, [template_id]))
        assert result["status"] == "completed"
        assert not contains_float(result)


def test_thread_decimal_context_is_neither_read_nor_changed():
    hostile = decimal.Context(
        prec=3,
        rounding=decimal.ROUND_UP,
        capitals=0,
        traps=[
            decimal.Clamped,
            decimal.DivisionByZero,
            decimal.Inexact,
            decimal.InvalidOperation,
            decimal.Overflow,
            decimal.Rounded,
            decimal.Subnormal,
            decimal.Underflow,
            decimal.FloatOperation,
        ],
    )
    requests = [_read_json("fixtures/%s_params.json" % c) for c in FIXTURE_CASES]
    requests += [edited("purchase_example", {"fee_inputs[1].amount": "1.11"})]
    plain = [canonical(run(params)) for params in requests]
    statuses = [json.loads(text)["status"] for text in plain]
    assert statuses == ["completed"] * 3 + ["error", "completed"]
    with decimal.localcontext(hostile) as context:
        assert [canonical(run(params)) for params in requests] == plain
        assert (context.prec, context.rounding) == (3, decimal.ROUND_UP)
        assert not any(context.flags.values())
        assert repr(context) == repr(hostile)


# --------------------------------------------------------------------------
# Bundle files, manifest, card and schemas
# --------------------------------------------------------------------------


def test_bundle_holds_exactly_the_standard_files():
    found = {
        path.relative_to(BUNDLE).as_posix()
        for path in BUNDLE.rglob("*")
        if path.is_file() and "__pycache__" not in path.parts
    }
    assert found == STANDARD_FILES


def test_manifest_carries_the_standard_profile_fields():
    manifest = _manifest()
    assert (manifest["version"], manifest["category"]) == ("0.1.0", "finance")
    assert manifest["trust_tier"] == "L0"
    assert manifest["issuer"] == ISSUER
    assert manifest["economic_effect"] == ECONOMIC_EFFECT
    assert manifest["norm_version"] == "norms-1.0.0"
    for key in ("env_vars", "requirements", "output"):
        assert key not in manifest
    assert manifest["serves_dwa"] == {"onet_release": "31.0", "ids": ["4.A.3.b.6.m.2"]}
    provenance = manifest["provenance"]
    assert set(provenance) == {"anchor", "content_sha256", "authored_on"}
    assert provenance["anchor"] == "repository"
    assert re.fullmatch(r"[0-9a-f]{64}", provenance["content_sha256"], re.ASCII)
    assert re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}", provenance["authored_on"], re.ASCII
    )
    assert set(manifest["presentation"]) == {"icon", "color"}
    first = manifest["short_description"].split(". ")[0].rstrip(".") + "."
    assert len(first.split(" ")) >= 5
    assert not any(mark in first[:-1] for mark in ".!?")


def test_manifest_origin_is_ao_standard():
    assert _manifest()["origin"] == "ao_standard"


def test_manifest_name_matches_the_folder():
    assert _manifest()["name"] == "finance/" + BUNDLE.name == REGISTRY_ID


def test_manifest_constitution_holds_two_to_five_numbered_lines():
    lines = [line for line in _manifest()["constitution"].split("\n") if line != ""]
    assert 2 <= len(lines) <= 5
    assert [line[:3] for line in lines] == [
        "%d. " % n for n in range(1, len(lines) + 1)
    ]


def test_in_code_manifest_matches_manifest_yaml():
    manifest = _manifest()
    assert _skill_module().MANIFEST == {
        "name": manifest["name"],
        "version": manifest["version"],
        "parameters": manifest["parameters"],
    }
    parameters = manifest["parameters"]
    assert parameters["required"] == ["action"]
    assert parameters["additionalProperties"] is False
    for name, spec in parameters["properties"].items():
        allowed = {"type", "description"} | ({"enum"} if name == "action" else set())
        assert {"type", "description"} <= set(spec) <= allowed, name
    assert parameters["properties"]["action"]["enum"] == ["reconcile", "assemble"]
    assert parameters["properties"]["retention_days"]["type"] == "integer"
    assert list(manifest["outputs"]) == ASSEMBLE_KEYS
    assert list(_fixture_result(FIXTURE_CASES[0])) == ASSEMBLE_KEYS


def test_every_params_fixture_passes_framework_pre_validation():
    skill = _skill()
    parameters = _manifest()["parameters"]
    for case in FIXTURE_CASES:
        params = _read_json("fixtures/%s_params.json" % case)
        assert skill.validate_params(params) is True
        jsonschema.validate(params, parameters)


def test_card_issuer_matches_the_manifest():
    card = _read_json("card.json")
    manifest = _manifest()
    assert card["issuer"] == manifest["issuer"]
    assert card["description"] == manifest["short_description"]
    sample = _fixture_result(FIXTURE_CASES[0])
    for field in card["ui_schema"]["fields"]:
        value = sample
        for part in field["key"].split("."):
            value = value[part]


def test_card_samples_equal_the_output_of_their_params_fixture():
    assert canonical(_read_json("fixtures/card_ui_samples.json")) == canonical(
        _fixture_result(FIXTURE_CASES[0])
    )


def test_schemas_are_valid_json_schema():
    for name in ("request", "output"):
        jsonschema.Draft202012Validator.check_schema(
            _read_json("schemas/%s.schema.json" % name)
        )


def test_every_params_fixture_conforms_to_the_request_schema():
    validator = jsonschema.Draft202012Validator(
        _read_json("schemas/request.schema.json")
    )
    for case in FIXTURE_CASES:
        validator.validate(_read_json("fixtures/%s_params.json" % case))


def test_every_completed_output_conforms_to_the_output_schema():
    validator = jsonschema.Draft202012Validator(
        _read_json("schemas/output.schema.json")
    )
    outputs = [_fixture_result(case) for case in FIXTURE_CASES[:3]]
    outputs += [run(full(t, [template])) for template, t in APPLICABLE]
    outputs.append(
        run(edited("purchase_example", {"order.expected_totals.buyer_due": "-50"}))
    )
    for output in outputs:
        assert output["status"] == "completed"
        validator.validate(output)


def test_every_error_envelope_conforms_to_the_output_schema(monkeypatch):
    validator = jsonschema.Draft202012Validator(
        _read_json("schemas/output.schema.json")
    )
    envelopes = [(run(build(case[0])), case[3]) for case in CHECK_CASES]
    monkeypatch.setattr(_skill_module(), "_reconcile", lambda *a: 1 // 0)
    envelopes.append((run(edited("purchase_example")), "INTERNAL_ERROR"))
    for envelope, code in envelopes:
        assert error_of(envelope)[0] == code
        validator.validate(envelope)


# --------------------------------------------------------------------------
# Public descriptions in the bundle
# --------------------------------------------------------------------------


def _flat(text):
    return " ".join(text.split())


def _instructions_section(heading):
    text = _read_text("instructions.md")
    start = text.index("\n## %s\n" % heading)
    end = text.find("\n## ", start + 1)
    return _flat(text[start:] if end == -1 else text[start:end])


def _constitution_item(number):
    lines = _manifest()["constitution"].split("\n")
    return next(line for line in lines if line.startswith("%d. " % number))


def _description(parameters, field):
    return parameters["properties"][field]["description"]


def _check_text(text, stated, replaced):
    """The phrases of stated that text lacks, and those of replaced it holds."""
    text = _flat(text)
    lacking = [phrase for phrase in stated if phrase not in text]
    holding = [phrase for phrase in replaced if phrase.lower() in text.lower()]
    return lacking, holding


UNIVERSAL_TAG_CLAIMS = (
    "every amount the templates render carries a source tag",
    "every rendered amount tagged by its source",
    "carries its source",
)
SOURCE_MARK_TEXTS = {
    "manifest_description": (
        lambda: _manifest()["description"],
        (
            "each amount line of the templates names its source (an order amount "
            "or a fee line carries its tag, a charge total carries [computed], and "
            "a due line marks the computed due with the word computed and carries "
            "the expected total's tag",
        ),
    ),
    "short_description": (
        lambda: _manifest()["short_description"],
        ("with the source of each rendered amount marked",),
    ),
    "card_description": (
        lambda: _read_json("card.json")["description"],
        ("with the source of each rendered amount marked",),
    ),
    "instructions": (
        lambda: _instructions_section("Reading the documents"),
        (
            "Each amount line of the templates names its source. An order amount "
            "carries `[order.amounts.<field>]`; a fee line carries "
            "`[fee_inputs[<i>]]`, which also covers its split shares; a charge "
            "total carries `[computed]`; and a due line reads `<Who> due: computed "
            "<x>, expected <y> [order.expected_totals.<field>]`, so the word "
            "`computed` marks the computed due and the tag names the expected total",
        ),
    ),
    "module_docstring": (
        lambda: _skill_module().__doc__,
        (
            "Each amount line names its source (its tag; on a due line, the word "
            "computed marks the computed due and the tag names the expected total)",
        ),
    ),
}


@pytest.mark.parametrize("source", sorted(SOURCE_MARK_TEXTS))
def test_source_mark_text_follows_each_amount_line(source):
    read, stated = SOURCE_MARK_TEXTS[source]
    assert _check_text(read(), stated, UNIVERSAL_TAG_CLAIMS) == ([], [])


def test_title_placement_text_states_the_carrying_document_condition():
    stated = (
        "verified title results are placed in their sections in each requested "
        "document that carries the section (a verified exception that no "
        "requested document carries is listed as a missing item)",
    )
    replaced = ("verified title results are placed in their sections, and",)
    assert _check_text(_manifest()["description"], stated, replaced) == ([], [])


WIDER_SLOT_CLAIMS = ("every slot the request does not fill", "unfilled slots read")
NONE_READING = "in the amounts section, an absent deposit or loan amount reads none"
MISSING_SLOT_TEXTS = {
    "manifest_description": (
        lambda: _manifest()["description"],
        (
            "every slot that a requested document needs and the request does not "
            "fill reads [MISSING: ...] and is listed (a lender disclosure needs a "
            "loan principal above 0; " + NONE_READING + " and is not listed)",
        ),
    ),
    "constitution": (
        lambda: _constitution_item(3),
        (
            "Marks every slot that a requested document needs and the request does "
            "not fill as [MISSING: ...] and lists it",
            NONE_READING,
        ),
    ),
    "module_docstring": (
        lambda: _skill_module().__doc__,
        (
            "slots that a requested document needs and the request does not fill "
            "read [MISSING: ...] and are listed (" + NONE_READING + ")",
        ),
    ),
}


@pytest.mark.parametrize("source", sorted(MISSING_SLOT_TEXTS))
def test_missing_slot_text_names_the_slots_a_requested_document_needs(source):
    read, stated = MISSING_SLOT_TEXTS[source]
    assert _check_text(read(), stated, WIDER_SLOT_CLAIMS) == ([], [])


def test_instructions_mark_needed_slots_and_leave_absent_amounts_unlisted():
    stated = (
        "A slot that a requested document needs and the request does not fill "
        "reads `[MISSING: <ref>]` and is listed",
        "In the amounts section, an absent deposit or loan amount reads `none` and "
        "is not listed.",
    )
    text = _instructions_section("Reading the documents")
    assert _check_text(text, stated, ("A slot the request does not fill",)) == (
        [],
        [],
    )


PASSAGE_RULE_TEXTS = {
    "instructions": lambda: _instructions_section("The request"),
    "manifest": lambda: _description(_manifest()["parameters"], "boilerplate"),
    "in_code_parameters": lambda: _description(
        _skill_module().PARAMETERS, "boilerplate"
    ),
    "request_schema": lambda: _request_schema_description("$defs", "passage"),
}


@pytest.mark.parametrize("source", sorted(PASSAGE_RULE_TEXTS))
def test_passage_text_states_the_whole_text_rule(source):
    remains = "must remain" if source == "instructions" else "remains"
    stated = (
        "1 to 2,000 characters and not blank (something %s after removing spaces "
        "and line feeds from both ends). Line feeds are allowed; any other control "
        "character (U+0000 to U+001F and U+007F to U+009F) is not, nor is an "
        "unpaired surrogate (U+D800 to U+DFFF)" % remains,
        "U+2028 and U+2029 are accepted as content",
    )
    replaced = (
        "with no control character other than the line feed",
        "U+009F) is not;",
        "U+009F) is not.",
        "line feeds allowed, no other control character",
    )
    assert _check_text(PASSAGE_RULE_TEXTS[source](), stated, replaced) == ([], [])


def test_title_placement_text_states_each_kind_of_result():
    stated = (
        "A result with `is_exception: true` must be verified; one with "
        "`is_exception: false` that is not verified is left out of every document "
        "and listed as a missing item.",
        "A verified result with `is_exception: false` is listed nowhere when no "
        "requested document has its target section.",
        "A result with `is_exception: false` and `verified: false` is in no "
        "document and is listed as a missing item (`FINDING_NOT_VERIFIED`), "
        "whatever its `target_section`.",
        "Verified title results appear in input order under their target section, "
        "only in the documents whose template has that section: the closing "
        "statement has exceptions, requirements and notes; the transfer instrument "
        "has exceptions and requirements.",
        "Each verified result with `is_exception: true` has an entry in "
        "`exception_placements`, whose `documents` names the requested documents "
        "with its target section; when none has it, `documents` is empty and the "
        "exception is also a missing item (`EXCEPTION_UNPLACED`).",
    )
    replaced = (
        "requirement or note",
        "another unverified result",
        "with the documents that carry it",
    )
    text = _read_text("instructions.md")
    assert _check_text(text, stated, replaced) == ([], [])


def test_copied_text_sentence_names_the_texts_copied_as_given():
    stated = (
        "The passages, summaries, labels, names and the property description are "
        "copied exactly as given into each document that shows them; amounts follow "
        'the document form under "Reading the documents".',
    )
    replaced = ("Text that a document shows is copied into it exactly as given",)
    text = _instructions_section("The request")
    assert _check_text(text, stated, replaced) == ([], [])


def _request_schema_description(*keys):
    node = _read_json("schemas/request.schema.json")
    for key in keys:
        node = node[key]
    return node["description"]


INTEGER_RULE = "JSON integer from 1 to 3,650, written without a fraction or an exponent"
RETENTION_TEXTS = {
    "instructions": lambda: _instructions_section("The request"),
    "manifest": lambda: _description(_manifest()["parameters"], "retention_days"),
    "in_code_parameters": lambda: _description(
        _skill_module().PARAMETERS, "retention_days"
    ),
    "request_schema": lambda: _request_schema_description(
        "properties", "retention_days"
    ),
}


@pytest.mark.parametrize("source", sorted(RETENTION_TEXTS))
def test_retention_days_text_states_the_json_integer_rule(source):
    replaced = ("1 to 3,650, echoed", "1 to 3,650;")
    text = RETENTION_TEXTS[source]()
    assert _check_text(text, (INTEGER_RULE,), replaced) == ([], [])


ONE_LINE_RULE = (
    "not spaces only, with no control character (U+0000 to U+001F and U+007F to "
    "U+009F, so no line feed) and no unpaired surrogate (U+D800 to U+DFFF); "
    "U+2028 and U+2029 are accepted as content"
)
FINDING_FIELDS = ("properties", "title_findings", "items", "properties")
FEE_FIELDS = ("properties", "fee_inputs", "items", "properties")
ONE_LINE_TEXTS = {
    "instructions": (
        lambda: _instructions_section("The request"),
        "holds no control character",
    ),
    "request_schema_summary": (
        lambda: _request_schema_description(*FINDING_FIELDS, "summary"),
        "One line, copied",
    ),
    "request_schema_label": (
        lambda: _request_schema_description(*FEE_FIELDS, "label"),
        "One line, copied",
    ),
    "request_schema_name": (
        lambda: _request_schema_description("$defs", "name"),
        "One line of 1 to 120 characters.",
    ),
    "manifest_property_description": (
        lambda: _description(_manifest()["parameters"], "property_description"),
        "One line of 1 to 500 characters.",
    ),
    "in_code_property_description": (
        lambda: _description(_skill_module().PARAMETERS, "property_description"),
        "One line of 1 to 500 characters.",
    ),
}


# What comes before the rule in each copy, and the lengths instructions.md gives.
ONE_LINE_OPENINGS = {
    "instructions": "One-line text is ",
    "request_schema_summary": "One line, ",
    "request_schema_label": "One line, ",
    "request_schema_name": "One line of 1 to 120 characters, ",
    "manifest_property_description": "One line of 1 to 500 characters, ",
    "in_code_property_description": "One line of 1 to 500 characters, ",
}
ONE_LINE_LENGTHS = (
    "`summary` (one line, 1 to 500 characters)",
    "`label` (one line, 1 to 120 characters)",
    "`property_description` (one line, 1 to 500 characters)",
)


@pytest.mark.parametrize("source", sorted(ONE_LINE_TEXTS))
def test_one_line_descriptions_state_the_whole_text_rule(source):
    read, old = ONE_LINE_TEXTS[source]
    replaced = (old, "so no line feed);")
    stated = (ONE_LINE_OPENINGS[source] + ONE_LINE_RULE,)
    if source == "instructions":
        stated += ONE_LINE_LENGTHS
    assert _check_text(read(), stated, replaced) == ([], [])


def test_instructions_state_the_length_of_the_party_names():
    stated = ("`lender`, each one line, 1 to 120 characters; in a refinance",)
    text = _instructions_section("The request")
    assert _check_text(text, stated, ("`lender`; in a refinance",)) == ([], [])


def test_unsigned_amount_text_covers_the_order_and_fee_amounts_only():
    module = _skill_module()
    stated = (
        "Each amount in `amounts` and in `fee_inputs` is a decimal string matching "
        "`%s`: no sign, no leading zero, at most 15 digits before the point and "
        "two after. An expected total matches `%s`, the same with an optional "
        "leading `-`." % (module.AMOUNT.pattern, module.SIGNED_AMOUNT.pattern),
    )
    replaced = ("Every amount, here and in `fee_inputs`",)
    text = _instructions_section("The request")
    assert _check_text(text, stated, replaced) == ([], [])


TITLE_RESULTS_TEXTS = {
    "request_schema": (
        lambda: _request_schema_description("properties", "title_findings"),
        "Title results; an exception must be verified, and any other result may be "
        "unverified.",
        "Verified title results",
    ),
    "instructions": (
        lambda: _read_text("instructions.md"),
        "title results (an exception must be verified, and any other result may be "
        "unverified)",
        "title results you have verified",
    ),
}


@pytest.mark.parametrize("source", sorted(TITLE_RESULTS_TEXTS))
def test_title_findings_text_requires_verification_of_exceptions_only(source):
    read, stated, replaced = TITLE_RESULTS_TEXTS[source]
    assert _check_text(read(), (stated,), (replaced,)) == ([], [])


TITLE_RESULTS_OVERVIEWS = {
    "manifest_description": (
        lambda: _manifest()["description"],
        "title results the caller has verified",
    ),
    "module_docstring": (
        lambda: _skill_module().__doc__,
        "title results that the caller has verified",
    ),
}


@pytest.mark.parametrize("source", sorted(TITLE_RESULTS_OVERVIEWS))
def test_overview_texts_name_the_title_results_without_calling_them_verified(source):
    read, replaced = TITLE_RESULTS_OVERVIEWS[source]
    stated = "From an order, title results, fee entries and two boilerplate passages,"
    assert _check_text(read(), (stated,), (replaced,)) == ([], [])


# Each stage of the order of the checks, with the codes it can return, in order.
CHECK_STAGES = [
    (
        "the request shape and `action`, with the types of the optional `parties`, "
        "`property_description` and `retention_days`",
        ["INVALID_REQUEST"],
    ),
    (
        "the order",
        [
            "INVALID_REQUEST",
            "INVALID_DATE",
            "INVALID_AMOUNT",
            "TRANSACTION_AMOUNTS_INCONSISTENT",
        ],
    ),
    (
        "the templates",
        [
            "INVALID_REQUEST",
            "UNKNOWN_TEMPLATE",
            "DUPLICATE_TEMPLATE",
            "TEMPLATE_NOT_APPLICABLE",
        ],
    ),
    ("the boilerplate", ["BOILERPLATE_INVALID"]),
    ("the review queue", ["INVALID_REQUEST"]),
    (
        "the fees",
        [
            "INVALID_REQUEST",
            "INVALID_REQUEST",
            "INVALID_AMOUNT",
            "DUPLICATE_FEE_CODE",
            "FEE_SIDE_NOT_APPLICABLE",
        ],
    ),
    (
        "the title results",
        [
            "INVALID_REQUEST",
            "INVALID_REQUEST",
            "DUPLICATE_FINDING_CODE",
            "UNVERIFIED_EXCEPTION",
        ],
    ),
    (
        "and the keys and names of the optional `parties`, the text of "
        "`property_description` and the range of `retention_days`",
        ["INVALID_REQUEST"],
    ),
]


def test_instructions_state_the_order_of_the_checks_by_stage():
    stated = (
        "the request shape and `action`, with the types of the optional `parties`, "
        "`property_description` and `retention_days` (`INVALID_REQUEST`)",
        "the review queue (`INVALID_REQUEST`)",
        "the fees (`INVALID_REQUEST` for their number, then fee by fee, each fee "
        "through all its checks before the next: `INVALID_REQUEST`, "
        "`INVALID_AMOUNT`, `DUPLICATE_FEE_CODE`, `FEE_SIDE_NOT_APPLICABLE`)",
        "the title results (`INVALID_REQUEST` for their number, then result by "
        "result in the same way: `INVALID_REQUEST`, `DUPLICATE_FINDING_CODE`, "
        "`UNVERIFIED_EXCEPTION`)",
        "the keys and names of the optional `parties`, the text of "
        "`property_description` and the range of `retention_days` "
        "(`INVALID_REQUEST`)",
    )
    replaced = ("decides the code: `INVALID_REQUEST`, `INVALID_DATE`",)
    text = _instructions_section("Errors")
    assert _check_text(text, stated, replaced) == ([], [])
    order = text[text.index("decides the code: ") :]
    first_named = [order.index("`%s`" % code) for code in ERROR_CODES]
    assert first_named == sorted(first_named)
    stages = order[: order.index(" `detail` holds")].partition(": ")[2].split("; ")
    assert [
        (stage.partition(" (")[0], [c for c in stage.split("`") if c in ERROR_CODES])
        for stage in stages
    ] == CHECK_STAGES


# --------------------------------------------------------------------------
# Runtime source rules that the repository guard does not check
# --------------------------------------------------------------------------

CONTEXT_NAMES = {
    "getcontext",
    "setcontext",
    "localcontext",
    "DefaultContext",
    "BasicContext",
    "ExtendedContext",
}
UNICODE_METHODS = {
    "splitlines",
    "lower",
    "upper",
    "casefold",
    "title",
    "swapcase",
    "capitalize",
    "isdigit",
    "isnumeric",
    "isalpha",
    "isalnum",
    "isspace",
}
WHITESPACE_METHODS = {"split", "strip", "lstrip", "rstrip"}
RE_FUNCTIONS = {
    "compile",
    "search",
    "match",
    "fullmatch",
    "findall",
    "finditer",
    "sub",
    "subn",
    "split",
}


def _names(node):
    if isinstance(node, ast.Name):
        return {node.id}
    if isinstance(node, ast.Attribute):
        return {node.attr}
    if isinstance(node, ast.alias):
        return {node.name, node.name.split(".")[-1]}
    return set()


def _has_ascii_flag(call):
    for part in list(call.args) + [keyword.value for keyword in call.keywords]:
        for node in ast.walk(part):
            if isinstance(node, ast.Attribute) and node.attr in ("ASCII", "A"):
                return True
    return False


def source_findings(tree):
    """Return the rule names that a parsed runtime module breaks."""
    found = set()
    for node in ast.walk(tree):
        names = _names(node)
        if isinstance(node, ast.Constant) and isinstance(node.value, float):
            found.add("float")
        if "float" in names and not isinstance(node, ast.alias):
            found.add("float")
        if names & CONTEXT_NAMES:
            found.add("thread-context")
        if "fromisoformat" in names:
            found.add("fromisoformat")
        if names & UNICODE_METHODS and isinstance(node, ast.Attribute):
            found.add("unicode-text")
        if "IGNORECASE" in names or (
            isinstance(node, ast.Attribute) and node.attr == "I"
        ):
            found.add("unicode-text")
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            modules = {a.name for a in node.names} | {getattr(node, "module", None)}
            if "unicodedata" in modules:
                found.add("unicode-text")
            if isinstance(node, ast.ImportFrom) and node.module == "re":
                found.add("re-without-ascii")
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            func = node.func
            if func.attr in WHITESPACE_METHODS and not node.args and not node.keywords:
                found.add("unicode-text")
            if (
                isinstance(func.value, ast.Name)
                and func.value.id == "re"
                and func.attr in RE_FUNCTIONS
            ):
                if not _has_ascii_flag(node):
                    found.add("re-without-ascii")
    return found


CONTROLS = {
    "x = float('1')": "float",
    "x = 0.5": "float",
    "from decimal import getcontext": "thread-context",
    "import decimal\nx = decimal.localcontext()": "thread-context",
    "x = DefaultContext": "thread-context",
    "x = date.fromisoformat(s)": "fromisoformat",
    "x = re.compile('a')": "re-without-ascii",
    "x = re.fullmatch('a', s)": "re-without-ascii",
    "from re import fullmatch": "re-without-ascii",
    "x = s.strip()": "unicode-text",
    "x = s.split()": "unicode-text",
    "x = s.splitlines()": "unicode-text",
    "x = s.upper()": "unicode-text",
    "x = s.isdigit()": "unicode-text",
    "x = re.compile('a', re.IGNORECASE | re.ASCII)": "unicode-text",
    "import unicodedata": "unicode-text",
}


def test_runtime_source_follows_the_number_date_and_text_rules():
    every_module = sorted(
        path.relative_to(BUNDLE).as_posix()
        for path in BUNDLE.rglob("*.py")
        if "__pycache__" not in path.parts
    )
    assert every_module == ["__init__.py", "skill.py", "test_skill.py"]
    for name in ("__init__.py", "skill.py"):
        assert source_findings(ast.parse(_read_text(name), name)) == set(), name
    for snippet, rule in CONTROLS.items():
        assert rule in source_findings(ast.parse(snippet)), snippet
    clean = "x = re.compile('a', re.ASCII)\ny = s.strip(' ')\nz = s.split('\\n')"
    assert source_findings(ast.parse(clean)) == set()
