"""Bundle tests for finance/taxpayer_position_assessment_builder.

The tests are offline and read only files inside this bundle. They cover the
synthetic examples, every error code in the documented check order, the
classification table, document gaps, per-currency totals, the private decimal
context, the date and text rules, and the bundle files and manifest.
"""

import ast
import copy
import decimal
import json
from pathlib import Path

import jsonschema
import pytest
import yaml

BUNDLE = Path(__file__).resolve().parent
REGISTRY_ID = "finance/taxpayer_position_assessment_builder"
SKILL_CLASS = "TaxpayerPositionAssessmentBuilderSkill"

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
STANDARD_FILES = {
    "__init__.py",
    "skill.py",
    "test_skill.py",
    "manifest.yaml",
    "instructions.md",
    "card.json",
    "schemas/request.schema.json",
    "schemas/output.schema.json",
    "fixtures/resolved_by_rule_params.json",
    "fixtures/expected_resolved_by_rule.json",
    "fixtures/judgment_and_incomplete_params.json",
    "fixtures/expected_judgment_and_incomplete.json",
    "fixtures/unresolved_and_proposal_params.json",
    "fixtures/expected_unresolved_and_proposal.json",
    "fixtures/proposal_for_resolved_record_params.json",
    "fixtures/expected_proposal_for_resolved_record.json",
    "fixtures/card_ui_samples.json",
}
FIXTURE_CASES = (
    "resolved_by_rule",
    "judgment_and_incomplete",
    "unresolved_and_proposal",
    "proposal_for_resolved_record",
)
CARD_SAMPLE_CASE = "resolved_by_rule"
OUTPUT_KEYS = [
    "status",
    "review_state",
    "client_reference",
    "period",
    "cutoff_date",
    "classified_items",
    "missing_documents",
    "judgment_items",
    "category_totals",
    "counts",
]
REASON_TEXTS = {
    "RULE_REQUIRES_JUDGMENT": (
        "A mapping rule that matched this record asks for a professional decision."
    ),
    "CONFLICTING_RULES": (
        "Matching rules assign different categories; the record is left "
        "unclassified."
    ),
    "NO_MATCHING_RULE": (
        "No mapping rule matches this record; the record is left unclassified."
    ),
    "CALLER_PROPOSAL_UNCONFIRMED": (
        "The category was proposed by the caller for a record no rule resolved; "
        "confirm or change it."
    ),
}
ERROR_CODES = (
    "INVALID_REQUEST",
    "INVALID_PERIOD",
    "INVALID_DATE",
    "CUTOFF_BEFORE_PERIOD_END",
    "EMPTY_EXPECTED_DOCUMENTS",
    "DUPLICATE_EXPECTED_DOCUMENT",
    "INVALID_RULE",
    "DUPLICATE_RULE_ID",
    "INVALID_AMOUNT",
    "RECORD_OUT_OF_PERIOD",
    "DUPLICATE_RECORD_ID",
    "UNKNOWN_RECORD_ID",
    "DUPLICATE_PROPOSAL",
    "PROPOSAL_FOR_RESOLVED_RECORD",
)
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


BASE = _read_json("fixtures/resolved_by_rule_params.json")
EXTRA_RECORD = {
    "record_id": "r-04",
    "source": "financial",
    "document_type": "misc_note",
    "description": "Unsorted note",
    "amount": "10.00",
    "currency": "AUD",
    "record_date": "2026-07-10",
}


def edited(params, *edits):
    """Return a deep copy of params with each (keys, value) edit applied."""
    data = copy.deepcopy(params)
    for keys, value in edits:
        target = data
        for key in keys[:-1]:
            target = target[key]
        if value is DROP:
            del target[keys[-1]]
        else:
            target[keys[-1]] = copy.deepcopy(value)
    return data


def with_extra_record(*edits):
    return edited(BASE, (("records",), BASE["records"] + [EXTRA_RECORD]), *edits)


def error_of(result):
    assert result["status"] == "error", result
    assert set(result) == {"status", "error"}
    return result["error"]["code"], result["error"]["detail"]


def record(record_id, document_type, description, **extra):
    item = {
        "record_id": record_id,
        "source": extra.pop("source", "financial"),
        "document_type": document_type,
        "description": description,
        "amount": extra.pop("amount", "1.00"),
        "currency": extra.pop("currency", "AUD"),
        "record_date": extra.pop("record_date", "2026-07-15"),
    }
    item.update(extra)
    return item


def request(records, rules, expected=("rent_ledger",), proposals=None):
    params = edited(
        BASE,
        (("records",), list(records)),
        (("mapping_rules",), list(rules)),
        (("expected_documents",), list(expected)),
    )
    if proposals is not None:
        params["proposals"] = list(proposals)
    return params


def item_of(result, record_id):
    return next(i for i in result["classified_items"] if i["record_id"] == record_id)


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


def _detail(reason, path=None, limit=None):
    detail = {"reason": reason}
    if path is not None:
        detail["path"] = path
    if limit is not None:
        detail["limit"] = limit
    return detail


EXPECTED_TYPES = list(BASE["expected_documents"])
CHECK_CASES = [
    (
        "params_not_an_object",
        lambda: ["assess"],
        "INVALID_REQUEST",
        _detail("not_an_object"),
    ),
    (
        "action_missing",
        lambda: edited(BASE, (("action",), DROP)),
        "INVALID_REQUEST",
        _detail("missing_field", "action"),
    ),
    (
        "unknown_top_level_key",
        lambda: edited(BASE, (("notes",), "x")),
        "INVALID_REQUEST",
        _detail("unknown_field"),
    ),
    (
        "required_key_missing",
        lambda: edited(BASE, (("cutoff_date",), DROP)),
        "INVALID_REQUEST",
        _detail("missing_field", "cutoff_date"),
    ),
    (
        "client_reference_bad_grammar",
        lambda: edited(BASE, (("client_reference",), "ENG 2026")),
        "INVALID_REQUEST",
        _detail("invalid_value", "client_reference"),
    ),
    (
        "period_without_end",
        lambda: edited(BASE, (("period", "end"), DROP)),
        "INVALID_PERIOD",
        _detail("missing_field", "period.end"),
    ),
    (
        "period_start_not_a_calendar_date",
        lambda: edited(BASE, (("period", "start"), "2026-02-30")),
        "INVALID_DATE",
        _detail("invalid_value", "period.start"),
    ),
    (
        "period_end_before_start",
        lambda: edited(
            BASE, (("period",), {"start": "2026-07-31", "end": "2026-07-01"})
        ),
        "INVALID_PERIOD",
        _detail("end_before_start", "period"),
    ),
    (
        "cutoff_date_malformed",
        lambda: edited(BASE, (("cutoff_date",), "2026-8-14")),
        "INVALID_DATE",
        _detail("invalid_value", "cutoff_date"),
    ),
    (
        "cutoff_before_period_end",
        lambda: edited(BASE, (("cutoff_date",), "2026-07-30")),
        "CUTOFF_BEFORE_PERIOD_END",
        _detail("before_period_end", "cutoff_date"),
    ),
    (
        "expected_documents_empty",
        lambda: edited(BASE, (("expected_documents",), [])),
        "EMPTY_EXPECTED_DOCUMENTS",
        _detail("empty_list", "expected_documents"),
    ),
    (
        "too_many_expected_documents",
        lambda: edited(
            BASE, (("expected_documents",), ["t_%d" % n for n in range(201)])
        ),
        "INVALID_REQUEST",
        _detail("too_many_items", "expected_documents", 200),
    ),
    (
        "expected_entry_bad_grammar",
        lambda: edited(BASE, (("expected_documents", 1), "Payroll")),
        "INVALID_REQUEST",
        _detail("invalid_value", "expected_documents[1]"),
    ),
    (
        "expected_entry_listed_twice",
        lambda: edited(
            BASE, (("expected_documents",), EXPECTED_TYPES + ["rent_ledger"])
        ),
        "DUPLICATE_EXPECTED_DOCUMENT",
        _detail("duplicate", "expected_documents[4]"),
    ),
    (
        "rule_category_outside_the_seven",
        lambda: edited(BASE, (("mapping_rules", 0, "category"), "unclassified")),
        "INVALID_RULE",
        _detail("invalid_value", "mapping_rules[0].category"),
    ),
    (
        "rule_id_repeated",
        lambda: edited(BASE, (("mapping_rules", 1, "rule_id"), "rl-rent")),
        "DUPLICATE_RULE_ID",
        _detail("duplicate", "mapping_rules[1].rule_id"),
    ),
    (
        "record_source_unknown",
        lambda: edited(BASE, (("records", 0, "source"), "bank")),
        "INVALID_REQUEST",
        _detail("invalid_value", "records[0].source"),
    ),
    (
        "record_amount_as_number",
        lambda: edited(BASE, (("records", 0, "amount"), 2400)),
        "INVALID_AMOUNT",
        _detail("wrong_type", "records[0].amount"),
    ),
    (
        "record_date_not_a_calendar_date",
        lambda: edited(BASE, (("records", 0, "record_date"), "2026-07-32")),
        "INVALID_DATE",
        _detail("invalid_value", "records[0].record_date"),
    ),
    (
        "record_date_after_the_period",
        lambda: edited(BASE, (("records", 1, "record_date"), "2026-08-02")),
        "RECORD_OUT_OF_PERIOD",
        _detail("outside_period", "records[1].record_date"),
    ),
    (
        "record_id_repeated",
        lambda: edited(BASE, (("records", 2, "record_id"), "r-01")),
        "DUPLICATE_RECORD_ID",
        _detail("duplicate", "records[2].record_id"),
    ),
    (
        "proposal_category_outside_the_seven",
        lambda: with_extra_record(
            (("proposals",), [{"record_id": "r-04", "category": "unclassified"}])
        ),
        "INVALID_REQUEST",
        _detail("invalid_value", "proposals[0].category"),
    ),
    (
        "proposal_for_an_unknown_record",
        lambda: edited(
            BASE, (("proposals",), [{"record_id": "r-99", "category": "coverage"}])
        ),
        "UNKNOWN_RECORD_ID",
        _detail("unknown_record", "proposals[0].record_id"),
    ),
    (
        "two_proposals_for_one_record",
        lambda: with_extra_record(
            (
                ("proposals",),
                [
                    {"record_id": "r-04", "category": "non_taxable"},
                    {"record_id": "r-04", "category": "coverage"},
                ],
            )
        ),
        "DUPLICATE_PROPOSAL",
        _detail("duplicate", "proposals[1].record_id"),
    ),
    (
        "proposal_for_a_record_the_rules_resolved",
        lambda: edited(
            BASE,
            (("proposals",), [{"record_id": "r-01", "category": "non_taxable"}]),
        ),
        "PROPOSAL_FOR_RESOLVED_RECORD",
        _detail("resolved_by_rules", "proposals[0].record_id"),
    ),
]
CASES_BY_ID = {case[0]: case for case in CHECK_CASES}


@pytest.mark.parametrize(
    "build, code, detail",
    [case[1:] for case in CHECK_CASES],
    ids=[case[0] for case in CHECK_CASES],
)
def test_each_numbered_check_fires_alone(build, code, detail):
    assert error_of(run(build())) == (code, detail)


def test_there_are_25_numbered_check_cases():
    assert len(CHECK_CASES) == 25


CODE_CASES = {
    "INVALID_REQUEST": "client_reference_bad_grammar",
    "INVALID_PERIOD": "period_end_before_start",
    "INVALID_DATE": "cutoff_date_malformed",
    "CUTOFF_BEFORE_PERIOD_END": "cutoff_before_period_end",
    "EMPTY_EXPECTED_DOCUMENTS": "expected_documents_empty",
    "DUPLICATE_EXPECTED_DOCUMENT": "expected_entry_listed_twice",
    "INVALID_RULE": "rule_category_outside_the_seven",
    "DUPLICATE_RULE_ID": "rule_id_repeated",
    "INVALID_AMOUNT": "record_amount_as_number",
    "RECORD_OUT_OF_PERIOD": "record_date_after_the_period",
    "DUPLICATE_RECORD_ID": "record_id_repeated",
    "UNKNOWN_RECORD_ID": "proposal_for_an_unknown_record",
    "DUPLICATE_PROPOSAL": "two_proposals_for_one_record",
    "PROPOSAL_FOR_RESOLVED_RECORD": "proposal_for_a_record_the_rules_resolved",
}


@pytest.mark.parametrize("code", ERROR_CODES)
def test_each_error_code_has_a_failing_case(code):
    _, build, expected_code, detail = CASES_BY_ID[CODE_CASES[code]]
    assert expected_code == code
    assert error_of(run(build())) == (code, detail)


ADJACENT_PAIRS = [
    ("not_an_object_and_no_action", lambda: [], "params_not_an_object"),
    (
        "no_action_and_unknown_key",
        lambda: edited(BASE, (("action",), DROP), (("notes",), "x")),
        "action_missing",
    ),
    (
        "unknown_key_and_missing_key",
        lambda: edited(BASE, (("notes",), "x"), (("cutoff_date",), DROP)),
        "unknown_top_level_key",
    ),
    (
        "missing_key_and_bad_client_reference",
        lambda: edited(
            BASE, (("cutoff_date",), DROP), (("client_reference",), "ENG 2026")
        ),
        "required_key_missing",
    ),
    (
        "bad_client_reference_and_period_without_end",
        lambda: edited(
            BASE, (("client_reference",), "ENG 2026"), (("period", "end"), DROP)
        ),
        "client_reference_bad_grammar",
    ),
    (
        "period_without_end_and_bad_start",
        lambda: edited(BASE, (("period",), {"start": "2026-02-30"})),
        "period_without_end",
    ),
    (
        "end_before_start_and_bad_cutoff",
        lambda: edited(
            BASE,
            (("period",), {"start": "2026-07-31", "end": "2026-07-01"}),
            (("cutoff_date",), "2026-8-14"),
        ),
        "period_end_before_start",
    ),
    (
        "cutoff_before_end_and_no_expected_documents",
        lambda: edited(
            BASE, (("cutoff_date",), "2026-07-30"), (("expected_documents",), [])
        ),
        "cutoff_before_period_end",
    ),
    (
        "no_expected_documents_and_no_records",
        lambda: edited(BASE, (("expected_documents",), []), (("records",), [])),
        "expected_documents_empty",
    ),
    (
        "too_many_expected_and_a_bad_entry",
        lambda: edited(
            BASE,
            (("expected_documents",), ["t_%d" % n for n in range(200)] + ["Bad"]),
        ),
        "too_many_expected_documents",
    ),
    (
        "bad_entry_and_repeated_entry",
        lambda: edited(
            BASE,
            (("expected_documents",), ["rent_ledger", "Payroll", "rent_ledger"]),
        ),
        "expected_entry_bad_grammar_first",
    ),
    (
        "repeated_entry_and_bad_rule",
        lambda: edited(
            BASE,
            (("expected_documents",), EXPECTED_TYPES + ["rent_ledger"]),
            (("mapping_rules", 0, "category"), "unclassified"),
        ),
        "expected_entry_listed_twice",
    ),
    (
        "bad_rule_and_repeated_rule_id",
        lambda: edited(
            BASE,
            (("mapping_rules", 0, "category"), "unclassified"),
            (("mapping_rules", 1, "rule_id"), "rl-rent"),
        ),
        "rule_category_outside_the_seven",
    ),
    (
        "repeated_rule_id_and_bad_record",
        lambda: edited(
            BASE,
            (("mapping_rules", 1, "rule_id"), "rl-rent"),
            (("records", 0, "source"), "bank"),
        ),
        "rule_id_repeated",
    ),
    (
        "bad_record_field_and_amount_as_number",
        lambda: edited(
            BASE,
            (("records", 0, "source"), "bank"),
            (("records", 0, "amount"), 2400),
        ),
        "record_source_unknown",
    ),
    (
        "amount_as_number_and_bad_record_date",
        lambda: edited(
            BASE,
            (("records", 0, "amount"), 2400),
            (("records", 0, "record_date"), "2026-07-32"),
        ),
        "record_amount_as_number",
    ),
    (
        "bad_record_date_and_a_later_record_outside_the_period",
        lambda: edited(
            BASE,
            (("records", 0, "record_date"), "2026-07-32"),
            (("records", 1, "record_date"), "2026-08-02"),
        ),
        "record_date_not_a_calendar_date",
    ),
    (
        "record_outside_the_period_and_repeated_record_id",
        lambda: edited(
            BASE,
            (("records", 1, "record_date"), "2026-08-02"),
            (("records", 2, "record_id"), "r-01"),
        ),
        "record_date_after_the_period",
    ),
    (
        "repeated_record_id_and_bad_proposal",
        lambda: edited(
            BASE,
            (("records", 2, "record_id"), "r-01"),
            (("proposals",), [{"record_id": "r-02", "category": "unclassified"}]),
        ),
        "record_id_repeated",
    ),
    (
        "bad_proposal_category_for_an_unknown_record",
        lambda: edited(
            BASE, (("proposals",), [{"record_id": "r-99", "category": "unclassified"}])
        ),
        "proposal_category_outside_the_seven",
    ),
    (
        "unknown_record_and_two_proposals_for_one_record",
        lambda: with_extra_record(
            (
                ("proposals",),
                [
                    {"record_id": "r-99", "category": "coverage"},
                    {"record_id": "r-04", "category": "non_taxable"},
                    {"record_id": "r-04", "category": "coverage"},
                ],
            )
        ),
        "proposal_for_an_unknown_record",
    ),
    (
        "two_proposals_for_one_record_and_a_resolved_record",
        lambda: with_extra_record(
            (
                ("proposals",),
                [
                    {"record_id": "r-04", "category": "non_taxable"},
                    {"record_id": "r-04", "category": "coverage"},
                    {"record_id": "r-01", "category": "non_taxable"},
                ],
            )
        ),
        "two_proposals_for_one_record",
    ),
]
PAIR_RESULTS = dict(CASES_BY_ID)
PAIR_RESULTS["expected_entry_bad_grammar_first"] = (
    "expected_entry_bad_grammar_first",
    None,
    "INVALID_REQUEST",
    _detail("invalid_value", "expected_documents[1]"),
)


@pytest.mark.parametrize(
    "build, first",
    [pair[1:] for pair in ADJACENT_PAIRS],
    ids=[pair[0] for pair in ADJACENT_PAIRS],
)
def test_first_failing_check_wins_for_adjacent_checks(build, first):
    _, _, code, detail = PAIR_RESULTS[first]
    assert error_of(run(build())) == (code, detail)


@pytest.mark.parametrize(
    "build, code, detail",
    [
        pytest.param(
            lambda: edited(
                BASE,
                (("mapping_rules", 0, "requires_judgment"), "yes"),
                (("mapping_rules", 1, "extra"), 1),
            ),
            "INVALID_RULE",
            _detail("wrong_type", "mapping_rules[0].requires_judgment"),
            id="rules",
        ),
        pytest.param(
            lambda: edited(
                BASE,
                (("records", 0, "record_date"), "2026-07-32"),
                (("records", 1, "source"), "bank"),
            ),
            "INVALID_DATE",
            _detail("invalid_value", "records[0].record_date"),
            id="records",
        ),
        pytest.param(
            lambda: with_extra_record(
                (
                    ("proposals",),
                    [
                        {"record_id": "r-99", "category": "coverage"},
                        {"record_id": "r-04", "category": "unclassified"},
                    ],
                )
            ),
            "UNKNOWN_RECORD_ID",
            _detail("unknown_record", "proposals[0].record_id"),
            id="proposals",
        ),
    ],
)
def test_item_checks_run_item_by_item(build, code, detail):
    assert error_of(run(build())) == (code, detail)


@pytest.mark.parametrize(
    "build, code, detail",
    [
        pytest.param(
            lambda: edited(
                BASE, (("expected_documents",), ["rent_ledger", "rent_ledger", "Bad"])
            ),
            "INVALID_REQUEST",
            _detail("invalid_value", "expected_documents[2]"),
            id="expected_type_repeated_before_a_bad_entry",
        ),
        pytest.param(
            lambda: edited(
                BASE,
                (("mapping_rules", 1, "rule_id"), "rl-rent"),
                (("mapping_rules", 2, "category"), "unclassified"),
            ),
            "INVALID_RULE",
            _detail("invalid_value", "mapping_rules[2].category"),
            id="rule_id_repeated_before_a_bad_rule",
        ),
        pytest.param(
            lambda: edited(
                BASE,
                (("records", 1, "record_id"), "r-01"),
                (("records", 2, "amount"), "01"),
            ),
            "INVALID_AMOUNT",
            _detail("invalid_value", "records[2].amount"),
            id="record_id_repeated_before_a_bad_amount",
        ),
        pytest.param(
            lambda: with_extra_record(
                (
                    ("proposals",),
                    [
                        {"record_id": "r-04", "category": "non_taxable"},
                        {"record_id": "r-04", "category": "coverage"},
                        {"record_id": "r-99", "category": "coverage"},
                    ],
                )
            ),
            "UNKNOWN_RECORD_ID",
            _detail("unknown_record", "proposals[2].record_id"),
            id="proposal_repeated_before_an_unknown_record",
        ),
        pytest.param(
            lambda: with_extra_record(
                (
                    ("proposals",),
                    [
                        {"record_id": "r-01", "category": "non_taxable"},
                        {"record_id": "r-04", "category": "non_taxable"},
                        {"record_id": "r-04", "category": "coverage"},
                    ],
                )
            ),
            "DUPLICATE_PROPOSAL",
            _detail("duplicate", "proposals[2].record_id"),
            id="resolved_record_proposed_before_a_repeated_proposal",
        ),
    ],
)
def test_whole_list_checks_run_after_every_item_check(build, code, detail):
    assert error_of(run(build())) == (code, detail)


# --------------------------------------------------------------------------
# Examples
# --------------------------------------------------------------------------


def _fixture_result(case):
    return run(_read_json("fixtures/%s_params.json" % case))


def test_example_every_record_resolved_by_rule():
    result = _fixture_result("resolved_by_rule")
    assert canonical(result) == canonical(
        _read_json("fixtures/expected_resolved_by_rule.json")
    )
    assert [i["rule_ids"] for i in result["classified_items"]] == [
        ["rl-rent"],
        ["rl-pay"],
        ["rl-prem"],
    ]
    assert result["missing_documents"][0]["document_type"] == "bank_statement"


def test_example_rule_asks_for_judgment_and_expected_document_incomplete():
    result = _fixture_result("judgment_and_incomplete")
    expected = _read_json("fixtures/expected_judgment_and_incomplete.json")
    assert canonical(result) == canonical(expected)
    assert item_of(result, "a-1")["rule_ids"] == ["rc-1", "rc-2"]
    assert result["counts"]["resolved_by_rule"] == 3


def test_example_no_rule_conflicting_rules_and_a_proposal_in_two_currencies():
    result = _fixture_result("unresolved_and_proposal")
    expected = _read_json("fixtures/expected_unresolved_and_proposal.json")
    assert canonical(result) == canonical(expected)
    assert [t["currency"] for t in result["category_totals"]] == ["GBP", "USD"]


INVALID_EXAMPLES = [
    ("cutoff_before_period_end", "cutoff_before_period_end"),
    ("record_outside_period", "record_date_after_the_period"),
    ("duplicate_record_id", "record_id_repeated"),
    ("empty_expected_documents", "expected_documents_empty"),
    ("proposal_for_resolved_record", "proposal_for_a_record_the_rules_resolved"),
    ("amount_as_json_number", "record_amount_as_number"),
    ("period_end_before_start", "period_end_before_start"),
    ("rule_category_unclassified", "rule_category_outside_the_seven"),
]


@pytest.mark.parametrize(
    "case", [c[1] for c in INVALID_EXAMPLES], ids=[c[0] for c in INVALID_EXAMPLES]
)
def test_invalid_example_returns_its_code(case):
    _, build, code, detail = CASES_BY_ID[case]
    assert error_of(run(build())) == (code, detail)


@pytest.mark.parametrize("case", FIXTURE_CASES)
def test_every_fixture_gives_its_expected_output(case):
    expected = _read_json("fixtures/expected_%s.json" % case)
    assert canonical(_fixture_result(case)) == canonical(expected)


# --------------------------------------------------------------------------
# Classification, gaps, totals and counts
# --------------------------------------------------------------------------

RULE_A = {
    "rule_id": "ra",
    "match": {"document_type": "rent_ledger"},
    "category": "taxable_income",
}
RULE_B = {
    "rule_id": "rb",
    "match": {"description_contains": "refund"},
    "category": "non_taxable",
}
RULE_N = {
    "rule_id": "rn",
    "match": {"document_type": "payslip"},
    "category": "payroll_wages",
}
RULE_J = {
    "rule_id": "rj",
    "match": {"document_type": "rent_ledger"},
    "category": "taxable_income",
    "requires_judgment": True,
}


@pytest.mark.parametrize(
    "rules, proposals, category, basis, rule_ids, judgment, reason",
    [
        pytest.param(
            [RULE_N],
            None,
            "unclassified",
            "none",
            [],
            True,
            "NO_MATCHING_RULE",
            id="no_rule_no_proposal",
        ),
        pytest.param(
            [RULE_A, RULE_B],
            None,
            "unclassified",
            "none",
            ["ra", "rb"],
            True,
            "CONFLICTING_RULES",
            id="conflicting_rules_no_proposal",
        ),
        pytest.param(
            [RULE_A],
            None,
            "taxable_income",
            "rule",
            ["ra"],
            False,
            None,
            id="one_category_no_judgment",
        ),
        pytest.param(
            [RULE_A, RULE_J],
            None,
            "taxable_income",
            "rule",
            ["ra", "rj"],
            True,
            "RULE_REQUIRES_JUDGMENT",
            id="one_category_with_judgment",
        ),
        pytest.param(
            [RULE_A, RULE_B],
            [{"record_id": "x1", "category": "coverage"}],
            "coverage",
            "proposal",
            ["ra", "rb"],
            True,
            "CALLER_PROPOSAL_UNCONFIRMED",
            id="conflicting_rules_with_proposal",
        ),
    ],
)
def test_classification_table_rows(
    rules, proposals, category, basis, rule_ids, judgment, reason
):
    params = request(
        [record("x1", "rent_ledger", "Rent, partly refunded")],
        rules,
        proposals=proposals,
    )
    result = run(params)
    item = item_of(result, "x1")
    assert (
        item["category"],
        item["basis"],
        item["rule_ids"],
        item["requires_judgment"],
    ) == (
        category,
        basis,
        rule_ids,
        judgment,
    )
    reasons = [(j["record_id"], j["reason_code"]) for j in result["judgment_items"]]
    assert reasons == ([("x1", reason)] if reason else [])


def test_proposal_for_a_record_with_no_rule_stays_in_judgment_items():
    params = request(
        [record("x1", "rent_ledger", "Rent")],
        [RULE_B],
        proposals=[{"record_id": "x1", "category": "taxable_income"}],
    )
    result = run(params)
    item = item_of(result, "x1")
    assert (
        item["category"],
        item["basis"],
        item["rule_ids"],
        item["requires_judgment"],
    ) == (
        "taxable_income",
        "proposal",
        [],
        True,
    )
    assert result["judgment_items"] == [
        {
            "record_id": "x1",
            "reason_code": "CALLER_PROPOSAL_UNCONFIRMED",
            "reason": REASON_TEXTS["CALLER_PROPOSAL_UNCONFIRMED"],
        }
    ]
    assert result["counts"]["proposed"] == 1


def test_proposal_for_a_record_whose_agreeing_rules_ask_for_judgment_fails():
    params = edited(
        _read_json("fixtures/judgment_and_incomplete_params.json"),
        (("proposals",), [{"record_id": "a-1", "category": "coverage"}]),
    )
    assert error_of(run(params)) == (
        "PROPOSAL_FOR_RESOLVED_RECORD",
        _detail("resolved_by_rules", "proposals[0].record_id"),
    )


def test_rule_with_all_three_match_keys_needs_all_three():
    rule = {
        "rule_id": "fuel",
        "match": {
            "source": "financial",
            "document_type": "receipt",
            "description_contains": "fuel",
        },
        "category": "deductible_expense",
    }
    records = [
        record("m1", "receipt", "Fuel card top-up"),
        record("m2", "receipt", "fuel", source="payroll"),
        record("m3", "invoice", "fuel"),
        record("m4", "receipt", "parking"),
    ]
    result = run(request(records, [rule], expected=("receipt",)))
    assert [(i["record_id"], i["basis"]) for i in result["classified_items"]] == [
        ("m1", "rule"),
        ("m2", "none"),
        ("m3", "none"),
        ("m4", "none"),
    ]


def test_description_match_folds_ascii_letters_both_ways():
    rules = [
        {
            "rule_id": "up",
            "match": {"description_contains": "PREMIUM"},
            "category": "premium_paid",
        },
    ]
    records = [
        record("p1", "policy", "annual premium"),
        record("p2", "policy", "Annual PreMium"),
    ]
    result = run(request(records, rules))
    assert [i["category"] for i in result["classified_items"]] == [
        "premium_paid",
        "premium_paid",
    ]


def test_case_folding_is_ascii_only():
    rules = [
        {
            "rule_id": "kit",
            "match": {"description_contains": "kit"},
            "category": "deductible_expense",
        },
        {
            "rule_id": "st",
            "match": {"description_contains": "stationery"},
            "category": "deductible_expense",
        },
    ]
    records = [
        record("u1", "receipt", "KIT bag"),
        record("u2", "receipt", "ſtationery order"),
        record("u3", "receipt", "KIT bag"),
    ]
    result = run(request(records, rules, expected=("receipt",)))
    assert [i["category"] for i in result["classified_items"]] == [
        "unclassified",
        "unclassified",
        "deductible_expense",
    ]


def test_rule_ids_follow_rule_order():
    rules = [
        {
            "rule_id": "z-last",
            "match": {"document_type": "rent_ledger"},
            "category": "taxable_income",
        },
        {
            "rule_id": "a-first",
            "match": {"source": "financial"},
            "category": "taxable_income",
        },
        {
            "rule_id": "m-mid",
            "match": {"description_contains": "rent"},
            "category": "taxable_income",
        },
    ]
    result = run(request([record("o1", "rent_ledger", "Rent")], rules))
    assert item_of(result, "o1")["rule_ids"] == ["z-last", "a-first", "m-mid"]


GAP_CASES = {
    "missing": (
        [record("g1", "rent_ledger", "Rent")],
        ("rent_ledger", "bank_statement"),
        [("bank_statement", "missing", None, True)],
    ),
    "incomplete_expected": (
        [record("g1", "rent_ledger", "Rent", complete=False)],
        ("rent_ledger",),
        [("rent_ledger", "incomplete", "g1", True)],
    ),
    "incomplete_unexpected": (
        [
            record("g1", "rent_ledger", "Rent"),
            record("g2", "memo", "Memo", complete=False),
        ],
        ("rent_ledger",),
        [("memo", "incomplete", "g2", False)],
    ),
    "type_with_complete_and_incomplete": (
        [
            record("g1", "rent_ledger", "Rent", complete=False),
            record("g2", "rent_ledger", "Rent"),
            record("g3", "rent_ledger", "Rent", complete=False),
        ],
        ("rent_ledger",),
        [
            ("rent_ledger", "incomplete", "g1", True),
            ("rent_ledger", "incomplete", "g3", True),
        ],
    ),
}


@pytest.mark.parametrize("case", sorted(GAP_CASES))
def test_gap_cases(case):
    records, expected_types, gaps = GAP_CASES[case]
    result = run(request(records, [RULE_A], expected=expected_types))
    got = [
        (g["document_type"], g["gap_status"], g["record_id"], g["expected"])
        for g in result["missing_documents"]
    ]
    assert got == gaps


def test_gaps_follow_the_expected_list_then_record_order():
    records = [
        record("h1", "memo", "Memo", complete=False),
        record("h2", "bank_statement", "Bank", complete=False),
        record("h3", "rent_ledger", "Rent"),
        record("h4", "letter", "Letter", complete=False),
    ]
    result = run(
        request(
            records, [RULE_A], expected=("payslip", "bank_statement", "rent_ledger")
        )
    )
    got = [(g["document_type"], g["record_id"]) for g in result["missing_documents"]]
    assert got == [
        ("payslip", None),
        ("bank_statement", "h2"),
        ("memo", "h1"),
        ("letter", "h4"),
    ]
    assert result["counts"]["missing"] == 1
    assert result["counts"]["incomplete"] == 3


def test_deliver_by_equals_the_cutoff():
    for case in FIXTURE_CASES[:3]:
        params = _read_json("fixtures/%s_params.json" % case)
        result = run(params)
        assert result["missing_documents"]
        assert {g["deliver_by"] for g in result["missing_documents"]} == {
            params["cutoff_date"]
        }


def test_totals_per_currency_and_category_with_zero_rows():
    records = [
        record("t1", "rent_ledger", "Rent", amount="0.10"),
        record("t2", "rent_ledger", "Rent", amount="0.2"),
        record(
            "t3", "rent_ledger", "Rent", amount="999999999999999.99", currency="EUR"
        ),
        record(
            "t4", "rent_ledger", "Rent", amount="999999999999999.99", currency="EUR"
        ),
        record("t5", "other", "Other", amount="7", currency="EUR"),
    ]
    result = run(request(records, [RULE_A]))
    zero = {key: "0.00" for key in CATEGORY_KEYS}
    assert result["category_totals"] == [
        dict({"currency": "AUD"}, **dict(zero, taxable_income="0.30")),
        dict(
            {"currency": "EUR"},
            **dict(zero, taxable_income="1999999999999999.98", unclassified="7.00"),
        ),
    ]
    assert [i["amount"] for i in result["classified_items"]][:2] == ["0.10", "0.2"]


CATEGORY_KEYS = (
    "taxable_income",
    "deductible_expense",
    "payroll_wages",
    "payroll_withholding",
    "premium_paid",
    "coverage",
    "non_taxable",
    "unclassified",
)


def test_totals_are_sorted_by_currency_code():
    records = [
        record("s1", "rent_ledger", "Rent", currency="USD"),
        record("s2", "rent_ledger", "Rent", currency="AUD"),
        record("s3", "rent_ledger", "Rent", currency="EUR"),
        record("s4", "rent_ledger", "Rent", currency="AUD"),
    ]
    result = run(request(records, [RULE_A]))
    assert [t["currency"] for t in result["category_totals"]] == ["AUD", "EUR", "USD"]
    assert [list(t)[1:] for t in result["category_totals"]] == [list(CATEGORY_KEYS)] * 3


def test_output_never_contains_a_description():
    for case in FIXTURE_CASES[:3]:
        params = _read_json("fixtures/%s_params.json" % case)
        result = run(params)
        assert result["status"] == "completed"
        text = canonical(result)
        for item in params["records"]:
            assert item["description"] not in text


def test_counts_add_up():
    for case in FIXTURE_CASES[:3]:
        result = _fixture_result(case)
        counts = result["counts"]
        items = result["classified_items"]
        assert counts["records"] == len(items)
        assert (
            counts["records"]
            == counts["resolved_by_rule"] + counts["proposed"] + counts["unresolved"]
        )
        assert counts["resolved_by_rule"] == sum(i["basis"] == "rule" for i in items)
        assert counts["judgment_items"] == len(result["judgment_items"])
        assert counts["judgment_items"] == sum(i["requires_judgment"] for i in items)
        gaps = result["missing_documents"]
        assert counts["missing"] == sum(g["gap_status"] == "missing" for g in gaps)
        assert counts["incomplete"] == sum(
            g["gap_status"] == "incomplete" for g in gaps
        )


def test_judgment_reasons_come_from_the_closed_registry():
    seen = {}
    for case in FIXTURE_CASES[:3]:
        for item in _fixture_result(case)["judgment_items"]:
            assert item["reason"] == REASON_TEXTS[item["reason_code"]]
            seen[item["reason_code"]] = item["reason"]
    params = request([record("x1", "rent_ledger", "Rent")], [RULE_B])
    for item in run(params)["judgment_items"]:
        seen[item["reason_code"]] = item["reason"]
    assert seen == REASON_TEXTS


def test_record_flags_default_to_complete_and_no_judgment():
    rule = {
        "rule_id": "ra",
        "match": {"document_type": "rent_ledger"},
        "category": "taxable_income",
    }
    result = run(request([record("d1", "rent_ledger", "Rent")], [rule]))
    item = item_of(result, "d1")
    assert (item["complete"], item["requires_judgment"]) == (True, False)


# --------------------------------------------------------------------------
# Field bounds, text rules and dates
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "description, reason, limit",
    [
        pytest.param("", "invalid_value", None, id="empty"),
        pytest.param("x" * 501, "too_long", 500, id="501_characters"),
        pytest.param("two\nlines", "invalid_value", None, id="line_feed"),
        pytest.param("bell\x07", "invalid_value", None, id="control_character"),
        pytest.param(
            "next\u0085line", "invalid_value", None, id="c1_control_character"
        ),
        pytest.param("lone \ud800", "invalid_value", None, id="unpaired_surrogate"),
        pytest.param(17, "wrong_type", None, id="not_a_string"),
    ],
)
def test_description_bounds_are_enforced(description, reason, limit):
    params = edited(BASE, (("records", 0, "description"), description))
    assert error_of(run(params)) == (
        "INVALID_REQUEST",
        _detail(reason, "records[0].description", limit),
    )


@pytest.mark.parametrize(
    "description",
    [
        pytest.param("x" * 500, id="500_characters"),
        pytest.param("no break space", id="no_break_space"),
        pytest.param("line separator", id="line_separator"),
        pytest.param("paragraph\u2029separator", id="paragraph_separator"),
        pytest.param("   ", id="spaces_only"),
    ],
)
def test_description_accepts_other_code_points(description):
    params = edited(BASE, (("records", 0, "description"), description))
    assert run(params)["status"] == "completed"


@pytest.mark.parametrize(
    "contains, reason, limit",
    [
        pytest.param("", "invalid_value", None, id="empty"),
        pytest.param("   ", "invalid_value", None, id="spaces_only"),
        pytest.param("x" * 101, "too_long", 100, id="101_characters"),
        pytest.param("café", "invalid_value", None, id="not_printable_ascii"),
        pytest.param("tab\there", "invalid_value", None, id="control_character"),
        pytest.param(5, "wrong_type", None, id="not_a_string"),
    ],
)
def test_description_contains_bounds_are_enforced(contains, reason, limit):
    params = edited(
        BASE, (("mapping_rules", 2, "match", "description_contains"), contains)
    )
    assert error_of(run(params)) == (
        "INVALID_RULE",
        _detail(reason, "mapping_rules[2].match.description_contains", limit),
    )


@pytest.mark.parametrize("length", [1, 64])
def test_client_reference_of_1_to_64_characters_in_all_is_accepted(length):
    result = run(edited(BASE, (("client_reference",), "A" * length)))
    assert result["status"] == "completed"
    assert result["client_reference"] == "A" * length


def test_client_reference_of_65_characters_is_rejected():
    params = edited(BASE, (("client_reference",), "A" * 65))
    assert error_of(run(params)) == (
        "INVALID_REQUEST",
        _detail("invalid_value", "client_reference"),
    )


SURROGATE_FIELDS = {
    "action": "INVALID_REQUEST",
    "client_reference": "INVALID_REQUEST",
    "period.start": "INVALID_DATE",
    "period.end": "INVALID_DATE",
    "cutoff_date": "INVALID_DATE",
    "expected_documents[1]": "INVALID_REQUEST",
    "mapping_rules[2].rule_id": "INVALID_RULE",
    "mapping_rules[1].match.source": "INVALID_RULE",
    "mapping_rules[2].match.document_type": "INVALID_RULE",
    "mapping_rules[2].match.description_contains": "INVALID_RULE",
    "mapping_rules[2].category": "INVALID_RULE",
    "records[1].record_id": "INVALID_REQUEST",
    "records[1].source": "INVALID_REQUEST",
    "records[1].document_type": "INVALID_REQUEST",
    "records[1].description": "INVALID_REQUEST",
    "records[1].currency": "INVALID_REQUEST",
    "records[1].amount": "INVALID_AMOUNT",
    "records[1].record_date": "INVALID_DATE",
    "proposals[0].record_id": "INVALID_REQUEST",
    "proposals[0].category": "INVALID_REQUEST",
}


def _keys(path):
    keys = []
    for part in path.replace("]", "").split("."):
        name, _, index = part.partition("[")
        keys.append(name)
        if index:
            keys.append(int(index))
    return tuple(keys)


@pytest.mark.parametrize("path", sorted(SURROGATE_FIELDS))
def test_lone_surrogate_fails_the_first_check_that_reads_the_field(path):
    proposal = [{"record_id": "r-04", "category": "coverage"}]
    params = with_extra_record((("proposals",), proposal), (_keys(path), "\udc00"))
    assert error_of(run(params)) == (
        SURROGATE_FIELDS[path],
        _detail("invalid_value", path),
    )


def test_record_date_as_a_json_number_is_a_date_error():
    params = edited(BASE, (("records", 0, "record_date"), 20260701))
    assert error_of(run(params)) == (
        "INVALID_DATE",
        _detail("wrong_type", "records[0].record_date"),
    )


@pytest.mark.parametrize(
    "build, code, detail",
    [
        pytest.param(
            lambda: edited(BASE, (("records",), [])),
            "INVALID_REQUEST",
            _detail("too_few_items", "records", 1),
            id="no_record",
        ),
        pytest.param(
            lambda: edited(
                BASE,
                (
                    ("records",),
                    [dict(EXTRA_RECORD, record_id="n%d" % n) for n in range(5001)],
                ),
            ),
            "INVALID_REQUEST",
            _detail("too_many_items", "records", 5000),
            id="5001_records",
        ),
        pytest.param(
            lambda: edited(BASE, (("mapping_rules",), [])),
            "INVALID_REQUEST",
            _detail("too_few_items", "mapping_rules", 1),
            id="no_rule",
        ),
        pytest.param(
            lambda: edited(
                BASE,
                (
                    ("mapping_rules",),
                    [dict(RULE_A, rule_id="q%d" % n) for n in range(501)],
                ),
            ),
            "INVALID_REQUEST",
            _detail("too_many_items", "mapping_rules", 500),
            id="501_rules",
        ),
        pytest.param(
            lambda: edited(
                BASE,
                (
                    ("proposals",),
                    [{"record_id": "r-01", "category": "coverage"}] * 5001,
                ),
            ),
            "INVALID_REQUEST",
            _detail("too_many_items", "proposals", 5000),
            id="5001_proposals",
        ),
    ],
)
def test_record_rule_and_proposal_size_caps_are_enforced(build, code, detail):
    assert error_of(run(build())) == (code, detail)


def test_size_caps_admit_their_maxima():
    records = [dict(EXTRA_RECORD, record_id="n%d" % n) for n in range(5000)]
    rules = [dict(RULE_A, rule_id="q%d" % n) for n in range(500)]
    expected = ["t_%d" % n for n in range(200)]
    proposals = [
        {"record_id": item["record_id"], "category": "coverage"} for item in records
    ]
    params = edited(
        BASE,
        (("records",), records),
        (("mapping_rules",), rules),
        (("expected_documents",), expected),
        (("proposals",), proposals),
    )
    result = run(params)
    assert result["status"] == "completed"
    assert result["counts"]["records"] == 5000
    assert result["counts"]["proposed"] == 5000
    assert {i["category"] for i in result["classified_items"]} == {"coverage"}


@pytest.mark.parametrize(
    "proposals, outcome",
    [
        pytest.param(
            [{"record_id": "r-04", "category": "coverage"}], "completed", id="accepted"
        ),
        pytest.param(
            [{"record_id": "r-05", "category": "coverage"}],
            "UNKNOWN_RECORD_ID",
            id="known_record",
        ),
        pytest.param(
            [{"record_id": "r-02", "category": "coverage"}],
            "PROPOSAL_FOR_RESOLVED_RECORD",
            id="unresolved_record",
        ),
        pytest.param(
            [{"record_id": "r-04", "category": "rent"}],
            "INVALID_REQUEST",
            id="closed_category",
        ),
        pytest.param(
            [
                {"record_id": "r-04", "category": "coverage"},
                {"record_id": "r-04", "category": "coverage"},
            ],
            "DUPLICATE_PROPOSAL",
            id="no_duplicate",
        ),
        pytest.param([{"record_id": "r-04"}], "INVALID_REQUEST", id="missing_category"),
        pytest.param(
            [{"record_id": 4, "category": "coverage"}],
            "INVALID_REQUEST",
            id="record_id_not_a_string",
        ),
        pytest.param(["r-04"], "INVALID_REQUEST", id="not_an_object"),
    ],
)
def test_proposal_checks(proposals, outcome):
    result = run(with_extra_record((("proposals",), proposals)))
    if outcome == "completed":
        assert result["status"] == "completed"
        assert item_of(result, "r-04")["basis"] == "proposal"
    else:
        assert error_of(result)[0] == outcome


BAD_DATES = [
    pytest.param("2026-02-30", "invalid_value", id="february_30"),
    pytest.param("2026-13-01", "invalid_value", id="month_13"),
    pytest.param("0000-01-01", "invalid_value", id="year_zero"),
    pytest.param("２０２６-07-01", "invalid_value", id="fullwidth_digits"),
    pytest.param("2026-07-01\n", "invalid_value", id="trailing_line_feed"),
    pytest.param("2026-7-01", "invalid_value", id="one_digit_month"),
    pytest.param(20260701, "wrong_type", id="json_number"),
]


@pytest.mark.parametrize("value, reason", BAD_DATES)
def test_malformed_and_impossible_dates_are_rejected(value, reason):
    for keys, path in (
        (("period", "start"), "period.start"),
        (("cutoff_date",), "cutoff_date"),
        (("records", 0, "record_date"), "records[0].record_date"),
    ):
        assert error_of(run(edited(BASE, (keys, value)))) == (
            "INVALID_DATE",
            _detail(reason, path),
        )


def test_leap_day_is_a_date_and_output_dates_are_iso():
    params = edited(
        BASE,
        (("period",), {"start": "2028-02-01", "end": "2028-02-29"}),
        (("cutoff_date",), "2028-02-29"),
        (("records", 0, "record_date"), "2028-02-29"),
        (("records", 1, "record_date"), "2028-02-01"),
        (("records", 2, "record_date"), "2028-02-15"),
    )
    result = run(params)
    assert result["period"] == {"start": "2028-02-01", "end": "2028-02-29"}
    assert result["cutoff_date"] == "2028-02-29"
    assert {g["deliver_by"] for g in result["missing_documents"]} == {"2028-02-29"}


def test_record_dates_on_both_period_ends_are_inside():
    params = edited(
        BASE,
        (("records", 0, "record_date"), "2026-07-01"),
        (("records", 1, "record_date"), "2026-07-31"),
    )
    assert run(params)["status"] == "completed"
    early = edited(BASE, (("records", 0, "record_date"), "2026-06-30"))
    assert error_of(run(early))[0] == "RECORD_OUT_OF_PERIOD"


# --------------------------------------------------------------------------
# Error envelope, determinism and decimal context
# --------------------------------------------------------------------------


def test_internal_fault_returns_the_internal_error_envelope(monkeypatch):
    module = _skill_module()

    def fault(*args, **kwargs):
        raise RuntimeError("synthetic fault")

    monkeypatch.setattr(module, "_build_overview", fault)
    assert run(copy.deepcopy(BASE)) == {
        "status": "error",
        "error": {
            "code": "INTERNAL_ERROR",
            "detail": {"reason": "internal_error", "exception": "RuntimeError"},
        },
    }


def test_error_envelope_never_mixes_with_a_result():
    for _, build, code, detail in CHECK_CASES:
        result = run(build())
        assert error_of(result) == (code, detail)
        assert set(result["error"]) == {"code", "detail"}
        assert list(result["error"]["detail"])[0] == "reason"
    for case in FIXTURE_CASES[:3]:
        result = _fixture_result(case)
        assert "error" not in result
        assert list(result) == OUTPUT_KEYS


SENTINEL = "Zq7Sentinel"


def test_error_details_never_echo_input_text():
    unknown = [{"record_id": SENTINEL, "category": "coverage"}]
    repeated = (("records", 0, "record_id"), SENTINEL), (
        ("records", 1, "record_id"),
        SENTINEL,
    )
    edits = [
        ([((SENTINEL,), SENTINEL)], "INVALID_REQUEST"),
        ([(("client_reference",), SENTINEL + " x")], "INVALID_REQUEST"),
        ([(("records", 0, SENTINEL), 1)], "INVALID_REQUEST"),
        ([(("records", 0, "record_id"), SENTINEL + "!")], "INVALID_REQUEST"),
        ([(("records", 0, "description"), SENTINEL + "\x00")], "INVALID_REQUEST"),
        ([(("records", 0, "amount"), SENTINEL)], "INVALID_AMOUNT"),
        ([(("records", 0, "record_date"), SENTINEL)], "INVALID_DATE"),
        ([(("mapping_rules", 0, "rule_id"), SENTINEL)], "INVALID_RULE"),
        ([(("mapping_rules", 0, "match", SENTINEL), "x")], "INVALID_RULE"),
        ([(("mapping_rules", 0, "category"), SENTINEL)], "INVALID_RULE"),
        ([(("expected_documents", 0), SENTINEL)], "INVALID_REQUEST"),
        ([(("proposals",), unknown)], "UNKNOWN_RECORD_ID"),
        (repeated, "DUPLICATE_RECORD_ID"),
        ([(("period", SENTINEL), "x")], "INVALID_PERIOD"),
    ]
    cases = [(edited(BASE, *changes), code) for changes, code in edits] + [
        (case[1](), case[2]) for case in CHECK_CASES
    ]
    for params, code in cases:
        result = run(params)
        assert error_of(result)[0] == code
        assert SENTINEL not in canonical(result)
    for _, build, code, detail in CHECK_CASES:
        assert error_of(run(build())) == (code, detail)


def test_error_detail_does_not_depend_on_key_order():
    edits = [
        ((("client_reference",), DROP), (("records",), DROP)),
        ((("notes",), 1), (("more",), 2)),
        ((("records", 0, "currency"), DROP), (("records", 0, "source"), DROP)),
    ]
    cases = [(edited(BASE, *changes), "INVALID_REQUEST") for changes in edits] + [
        (case[1](), case[2]) for case in CHECK_CASES
    ]
    for params, code in cases:
        result = run(params)
        assert error_of(result)[0] == code
        assert run(reversed_keys(params)) == result


def test_same_input_gives_the_same_output_and_is_not_mutated():
    for case in FIXTURE_CASES:
        params = _read_json("fixtures/%s_params.json" % case)
        before = copy.deepcopy(params)
        first = run(params)
        second = run(params)
        assert canonical(first) == canonical(second)
        assert (first["status"] == "completed") == (case in FIXTURE_CASES[:3])
        assert params == before


def test_outputs_hold_no_float():
    for case in FIXTURE_CASES:
        result = _fixture_result(case)
        assert (result["status"] == "completed") == (case in FIXTURE_CASES[:3])
        assert not contains_float(result)
    for _, build, code, detail in CHECK_CASES:
        result = run(build())
        assert error_of(result) == (code, detail)
        assert not contains_float(result)


def test_thread_decimal_context_is_neither_read_nor_changed():
    hostile = decimal.Context(
        prec=3,
        rounding=decimal.ROUND_DOWN,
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
    plain = {case: canonical(_fixture_result(case)) for case in FIXTURE_CASES}
    statuses = [json.loads(plain[case])["status"] for case in FIXTURE_CASES]
    assert statuses == ["completed"] * 3 + ["error"]
    with decimal.localcontext(hostile) as context:
        for case in FIXTURE_CASES:
            assert canonical(_fixture_result(case)) == plain[case]
        assert context.prec == 3
        assert context.rounding == decimal.ROUND_DOWN
        assert not any(context.flags.values())
        assert repr(context) == repr(hostile)


# --------------------------------------------------------------------------
# Bundle files, manifest, card and schemas
# --------------------------------------------------------------------------


def _bundle_files():
    return {
        path.relative_to(BUNDLE).as_posix()
        for path in BUNDLE.rglob("*")
        if path.is_file() and "__pycache__" not in path.parts
    }


def test_bundle_holds_exactly_the_standard_files():
    assert _bundle_files() == STANDARD_FILES


def test_manifest_carries_the_standard_profile_fields():
    manifest = _manifest()
    assert manifest["version"] == "0.1.0"
    assert manifest["category"] == "finance"
    assert manifest["trust_tier"] == "L0"
    assert manifest["issuer"] == ISSUER
    assert manifest["economic_effect"] == ECONOMIC_EFFECT
    assert manifest["norm_version"] == "norms-1.0.0"
    assert "env_vars" not in manifest
    assert "requirements" not in manifest
    assert "output" not in manifest
    assert manifest["serves_dwa"] == {"onet_release": "31.0", "ids": ["4.A.2.a.1.i.2"]}
    provenance = manifest["provenance"]
    assert set(provenance) == {"anchor", "content_sha256", "authored_on"}
    assert provenance["anchor"] == "repository"
    assert len(provenance["content_sha256"]) == 64
    assert set(provenance["content_sha256"]) <= set("0123456789abcdef")
    assert len(provenance["authored_on"]) == 10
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
    assert [line[: len(str(n)) + 2] for n, line in enumerate(lines, 1)] == [
        "%d. " % n for n in range(1, len(lines) + 1)
    ]


def test_in_code_manifest_matches_manifest_yaml():
    manifest = _manifest()
    module = _skill_module()
    assert module.MANIFEST == {
        "name": manifest["name"],
        "version": manifest["version"],
        "parameters": manifest["parameters"],
    }
    parameters = manifest["parameters"]
    assert parameters["required"] == ["action"]
    assert parameters["additionalProperties"] is False
    for name, spec in parameters["properties"].items():
        allowed = (
            {"type", "description", "enum"}
            if name == "action"
            else {"type", "description"}
        )
        assert set(spec) <= allowed and {"type", "description"} <= set(spec), name
    assert parameters["properties"]["action"]["enum"] == ["assess"]
    assert list(manifest["outputs"]) == OUTPUT_KEYS
    assert list(_fixture_result("resolved_by_rule")) == OUTPUT_KEYS


def test_every_params_fixture_passes_framework_pre_validation():
    skill = _skill()
    parameters = _manifest()["parameters"]
    paths = sorted(BUNDLE.glob("fixtures/*_params.json"))
    assert len(paths) == 4
    for path in paths:
        params = _read_json("fixtures/" + path.name)
        assert skill.validate_params(params) is True
        jsonschema.validate(params, parameters)


def test_card_issuer_matches_the_manifest():
    card = _read_json("card.json")
    manifest = _manifest()
    assert card["issuer"] == manifest["issuer"]
    assert card["description"] == manifest["short_description"]
    assert card["ui_schema"]["type"] == "card"
    sample = _fixture_result(CARD_SAMPLE_CASE)
    for field in card["ui_schema"]["fields"]:
        value = sample
        for part in field["key"].split("."):
            value = value[part]


def test_card_samples_equal_the_output_of_their_params_fixture():
    assert canonical(_read_json("fixtures/card_ui_samples.json")) == canonical(
        _fixture_result(CARD_SAMPLE_CASE)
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
    paths = sorted(BUNDLE.glob("fixtures/*_params.json"))
    assert len(paths) == 4
    for path in paths:
        validator.validate(_read_json("fixtures/" + path.name))


def _output_validator():
    return jsonschema.Draft202012Validator(_read_json("schemas/output.schema.json"))


def test_every_completed_output_conforms_to_the_output_schema():
    validator = _output_validator()
    outputs = [_fixture_result(case) for case in FIXTURE_CASES[:3]]
    outputs += [
        run(request(records, [RULE_A], expected=e))
        for records, e, _ in GAP_CASES.values()
    ]
    outputs.append(
        run(request([record("x1", "rent_ledger", "Rent")], [RULE_A, RULE_B]))
    )
    for output in outputs:
        assert output["status"] == "completed"
        validator.validate(output)


def test_every_error_envelope_conforms_to_the_output_schema(monkeypatch):
    validator = _output_validator()
    envelopes = [(run(case[1]()), case[2]) for case in CHECK_CASES]
    resolved = _fixture_result("proposal_for_resolved_record")
    envelopes.append((resolved, "PROPOSAL_FOR_RESOLVED_RECORD"))
    monkeypatch.setattr(_skill_module(), "_build_overview", lambda *a: 1 // 0)
    envelopes.append((run(copy.deepcopy(BASE)), "INTERNAL_ERROR"))
    for envelope, code in envelopes:
        assert error_of(envelope)[0] == code
        validator.validate(envelope)


# --------------------------------------------------------------------------
# Public descriptions in the bundle
# --------------------------------------------------------------------------


def _flat(text):
    return " ".join(text.split())


def _instructions_item(field):
    """The list item of instructions.md that describes one request field."""
    lines, inside = [], False
    for line in _read_text("instructions.md").split("\n"):
        if line.startswith("- "):
            inside = line.startswith("- `%s`:" % field)
        elif not line.startswith("  "):
            inside = False
        if inside:
            lines.append(line)
    assert lines, field
    return "\n".join(lines)


def _parameter_description(parameters, field):
    return parameters["properties"][field]["description"]


CLIENT_REFERENCE_TEXTS = {
    "instructions": lambda: _instructions_item("client_reference"),
    "manifest": lambda: _parameter_description(
        _manifest()["parameters"], "client_reference"
    ),
    "in_code_parameters": lambda: _parameter_description(
        _skill_module().PARAMETERS, "client_reference"
    ),
}


@pytest.mark.parametrize("source", sorted(CLIENT_REFERENCE_TEXTS))
def test_client_reference_text_states_the_length_in_all(source):
    text = _flat(CLIENT_REFERENCE_TEXTS[source]())
    in_all = "1 to 64 ASCII characters in all"
    after_the_first = "after a leading ASCII letter or digit"
    assert (in_all in text, after_the_first in text) == (True, False)


def test_missing_documents_text_follows_the_expected_types_in_order():
    text = _flat(_manifest()["outputs"]["missing_documents"]["description"])
    type_by_type = (
        "First, for each expected type in order, one missing entry when no record "
        "has that type, or one incomplete entry per partial record of that type; "
        "then one incomplete entry per partial record whose type is not expected"
    )
    every_missing_entry_first = (
        "One missing entry per expected type with no record, then one incomplete "
        "entry per partial record"
    )
    assert (type_by_type in text, every_missing_entry_first in text) == (True, False)


# Each stage of the order of the checks, with the codes it can return, in order.
CHECK_STAGES = [
    ("the request shape and `action`", ["INVALID_REQUEST"]),
    ("the client reference", ["INVALID_REQUEST"]),
    ("the period", ["INVALID_PERIOD", "INVALID_DATE", "INVALID_PERIOD"]),
    ("the cutoff date", ["INVALID_DATE", "CUTOFF_BEFORE_PERIOD_END"]),
    (
        "`EMPTY_EXPECTED_DOCUMENTS`, then the size caps of the lists",
        ["EMPTY_EXPECTED_DOCUMENTS", "INVALID_REQUEST"],
    ),
    ("the expected types", ["INVALID_REQUEST", "DUPLICATE_EXPECTED_DOCUMENT"]),
    ("the mapping rules", ["INVALID_RULE", "DUPLICATE_RULE_ID"]),
    (
        "the records",
        [
            "INVALID_REQUEST",
            "INVALID_AMOUNT",
            "INVALID_DATE",
            "RECORD_OUT_OF_PERIOD",
            "DUPLICATE_RECORD_ID",
        ],
    ),
    (
        "and the proposals",
        [
            "INVALID_REQUEST",
            "UNKNOWN_RECORD_ID",
            "DUPLICATE_PROPOSAL",
            "PROPOSAL_FOR_RESOLVED_RECORD",
        ],
    ),
]


def test_instructions_state_the_order_of_the_checks_by_stage():
    text = _flat(_read_text("instructions.md"))
    stated = [
        "the request shape and `action` (`INVALID_REQUEST`); the client reference "
        "(`INVALID_REQUEST`)",
        "the period (`INVALID_PERIOD` for its keys, `INVALID_DATE` for its dates, "
        "then `INVALID_PERIOD` when it ends before it starts)",
        "`EMPTY_EXPECTED_DOCUMENTS`, then the size caps of the lists "
        "(`INVALID_REQUEST`)",
        "the mapping rules (`INVALID_RULE` rule by rule, then `DUPLICATE_RULE_ID` "
        "over the list)",
        "each record through these checks before the next, then "
        "`DUPLICATE_RECORD_ID` over the list",
        "proposal by proposal, then `DUPLICATE_PROPOSAL` and then "
        "`PROPOSAL_FOR_RESOLVED_RECORD`, each over the list",
    ]
    codes_only = "decides the code: `INVALID_REQUEST`, `INVALID_PERIOD`"
    missing = [clause for clause in stated if clause not in text]
    assert (missing, codes_only in text) == ([], False)
    order = text[text.index("decides the code: ") :]
    first_named = [order.index("`%s`" % code) for code in ERROR_CODES]
    assert first_named == sorted(first_named)
    stages = order[: order.index(" `detail` holds")].partition(": ")[2].split("; ")
    assert [
        (stage.partition(" (")[0], [c for c in stage.split("`") if c in ERROR_CODES])
        for stage in stages
    ] == CHECK_STAGES


def _request_schema():
    return _read_json("schemas/request.schema.json")


GAP_TEXTS = {
    "module_docstring": (
        lambda: _skill_module().__doc__,
        "expected documents with no record and partial records are listed with "
        "the cutoff date",
        "expected documents that are missing or partial",
    ),
    "request_schema_cutoff_date": (
        lambda: _request_schema()["properties"]["cutoff_date"]["description"],
        "The delivery date of every listed document gap",
        "The date by which missing documents are due",
    ),
}


@pytest.mark.parametrize("source", sorted(GAP_TEXTS))
def test_gap_text_covers_every_listed_gap(source):
    read, stated, replaced = GAP_TEXTS[source]
    text = _flat(read())
    assert (stated in text, replaced in text) == (True, False)


def test_instructions_give_the_unresolved_outcomes_with_and_without_a_proposal():
    text = _flat(_read_text("instructions.md"))
    stated = [
        "- no matching rule and no proposal: `unclassified`, with reason "
        "`NO_MATCHING_RULE`;",
        "- matching rules with different categories and no proposal: "
        "`unclassified`, with reason `CONFLICTING_RULES`;",
        "- no matching rule, or matching rules with different categories, and a "
        "proposal: the proposed category, with reason `CALLER_PROPOSAL_UNCONFIRMED`",
    ]
    missing = [clause for clause in stated if clause not in text]
    assert (missing, "- no matching rule: `unclassified`" in text) == ([], False)


DESCRIPTION_RULE_TEXTS = {
    "instructions": (
        lambda: _instructions_item("records"),
        "The description is 1 to 500 characters with no control character",
    ),
    "request_schema": (
        lambda: _request_schema()["properties"]["records"]["items"]["properties"][
            "description"
        ]["description"],
        "No control character",
    ),
}


@pytest.mark.parametrize("source", sorted(DESCRIPTION_RULE_TEXTS))
def test_description_text_states_the_whole_text_rule(source):
    read, opening = DESCRIPTION_RULE_TEXTS[source]
    text = _flat(read())
    whole = opening + (
        " (U+0000 to U+001F and U+007F to U+009F, the line feed among them) and no "
        "unpaired surrogate (U+D800 to U+DFFF); U+2028 and U+2029 are accepted as "
        "content."
    )
    controls_only = ("the line feed among them);", "), the line feed among them;")
    found = [clause for clause in controls_only if clause in text]
    assert (whole in text, found) == (True, [])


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
                if not (isinstance(func.value, ast.Name) and func.value.id == "re"):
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
    "x = s.lower()": "unicode-text",
    "x = s.isdigit()": "unicode-text",
    "x = re.compile('a', re.IGNORECASE | re.ASCII)": "unicode-text",
    "import unicodedata": "unicode-text",
}


def test_runtime_source_follows_the_number_date_and_text_rules():
    runtime = sorted(
        path.name for path in BUNDLE.glob("*.py") if path.name != "test_skill.py"
    )
    assert runtime == ["__init__.py", "skill.py"]
    every_module = sorted(
        path.relative_to(BUNDLE).as_posix()
        for path in BUNDLE.rglob("*.py")
        if "__pycache__" not in path.parts
    )
    assert every_module == ["__init__.py", "skill.py", "test_skill.py"]
    for name in runtime:
        tree = ast.parse(_read_text(name), name)
        assert source_findings(tree) == set(), name
    for snippet, rule in CONTROLS.items():
        assert rule in source_findings(ast.parse(snippet)), snippet
    clean = "x = re.compile('a', re.ASCII)\ny = s.strip(' ')\nz = s.split('\\n')"
    assert source_findings(ast.parse(clean)) == set()
