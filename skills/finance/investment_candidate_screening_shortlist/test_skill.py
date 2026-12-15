"""Bundle tests for finance/investment_candidate_screening_shortlist.

Every test is offline. The reference fixtures under fixtures/ are synthetic.
Expected reasons and summaries are written out here from the published
sentence templates, not read from the skill. The tests read files inside this
bundle only.
"""

import ast
import copy
import decimal
import json
import os
import re

import jsonschema
import pytest
import yaml

from skill_assay import SkillContext
from skill_assay.core.loader import SkillLoader

BUNDLE_DIR = os.path.dirname(os.path.abspath(__file__))
FIXTURES_DIR = os.path.join(BUNDLE_DIR, "fixtures")
SCHEMAS_DIR = os.path.join(BUNDLE_DIR, "schemas")
REGISTRY_ID = "finance/investment_candidate_screening_shortlist"
CARD_TITLE = "Investment Candidate Screening Shortlist"
CLASS_NAME = "InvestmentCandidateScreeningShortlistSkill"

# Expected manifest values, held here so that the test reads no other bundle.
NORM_VERSION = "norms-1.0.0"
SERVED_DWAS = {"onet_release": "31.0", "ids": ["4.A.1.b.1.b.4", "4.A.2.a.1.i.1"]}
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
        "Run the skill's reference fixtures through (a) the baseline agent and (b) "
        "the same agent calling the skill; publish the median tokens per run for "
        "both and the reduction."
    ),
}
PARAMETER_NAMES = (
    "practice_criteria",
    "exclusion_rules",
    "candidates",
    "ranking_priorities",
    "shortlist_size",
)
REQUIRED_PARAMETERS = [
    "practice_criteria",
    "exclusion_rules",
    "candidates",
    "shortlist_size",
]
OUTPUT_KEYS = (
    "status",
    "approval_status",
    "inspection_scope",
    "shortlist",
    "not_shortlisted",
    "excluded",
    "summary",
)
ENTRY_KEYS = [
    "candidate_label",
    "kind",
    "segment",
    "sector",
    "rank",
    "ranking_reason",
    "ranking_values",
    "deciding_comparison",
    "tied_with",
    "condition_values",
]

REFERENCE_FIXTURES = (
    "companies_two_key_ordering",
    "assets_condition_rule_tie_break",
    "single_eligible_candidate",
    "ordering_without_priorities",
    "attribute_missing_on_one_candidate",
    "tie_at_cut",
    "threshold_rule_on_text",
    "shortlist_size_zero",
    "repeated_candidate_label",
)
COMPLETED_FIXTURES = REFERENCE_FIXTURES[:3]
CARD_FIXTURE = "companies_two_key_ordering"
MARKER = "zqxmarker"
CLOSING = (
    "Only the supplied records were used; no physical inspection was performed "
    "or inferred."
)
NEL, NBSP, LINE_SEPARATOR, IDEOGRAPHIC_SPACE = (
    chr(0x85),
    chr(0xA0),
    chr(0x2028),
    chr(0x3000),
)
SURROGATE = chr(0xD800)


def _load_json(*parts):
    with open(os.path.join(*parts), "r", encoding="utf-8") as handle:
        return json.load(handle)


def _params(name):
    return _load_json(FIXTURES_DIR, f"{name}_params.json")


def _expected(name):
    return _load_json(FIXTURES_DIR, f"expected_{name}.json")


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


OUTPUT_VALIDATOR = jsonschema.Draft202012Validator(
    _load_json(SCHEMAS_DIR, "output.schema.json")
)
REQUEST_VALIDATOR = jsonschema.Draft202012Validator(
    _load_json(SCHEMAS_DIR, "request.schema.json")
)


@pytest.fixture(scope="module")
def skill_module():
    from . import skill

    return skill


@pytest.fixture(scope="module")
def skill(skill_module):
    return skill_module.InvestmentCandidateScreeningShortlistSkill()


@pytest.fixture(scope="module")
def manifest():
    with open(os.path.join(BUNDLE_DIR, "manifest.yaml"), "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


@pytest.fixture(scope="module")
def card():
    return _load_json(BUNDLE_DIR, "card.json")


def _run(skill, params):
    """Execute and check the output against the output schema."""
    result = skill.execute(params)
    OUTPUT_VALIDATOR.validate(result)
    return result


def _completed(skill, params):
    result = _run(skill, params)
    assert result["status"] == "completed", result
    return result


def _error(result):
    """(code, reason, field) of an error, with the detail keys checked."""
    assert result["status"] == "error", result
    assert set(result) == {"status", "error"}
    detail = result["error"]["detail"]
    assert set(detail) <= {"reason", "field", "candidate_index", "rule_index"}
    return result["error"]["code"], detail["reason"], detail.get("field")


DROP = ("drop",)


def _changed(params, *changes):
    """A deep copy of params with each (path, value) applied; DROP deletes the key."""
    result = copy.deepcopy(params)
    for path, value in changes:
        if not path:
            result = copy.deepcopy(value)
            continue
        target = result
        for key in path[:-1]:
            target = target[key]
        if value is DROP:
            del target[path[-1]]
        elif isinstance(target, list) and path[-1] == len(target):
            target.append(copy.deepcopy(value))
        else:
            target[path[-1]] = copy.deepcopy(value)
    return result


def _companies_two_key_ordering():
    return _params("companies_two_key_ordering")


def _assets_condition_rule_tie_break():
    return _params("assets_condition_rule_tie_break")


def _candidate(label, numbers=(("score", "1"),), texts=None, kind="company", **where):
    record = {
        "candidate_label": label,
        "kind": kind,
        "segment": where.get("segment", "core"),
        "sector": where.get("sector", "tools"),
    }
    if texts is not None:
        record["descriptive_attributes"] = [{"name": n, "value": v} for n, v in texts]
    record["financial_attributes"] = [{"name": n, "value": v} for n, v in numbers]
    return record


def _rule(rule_id, attribute, condition, operand):
    rule = {"rule_id": rule_id, "attribute": attribute, "condition": condition}
    if condition in ("in_list", "not_in_list"):
        rule["values"] = list(operand)
    else:
        rule["threshold"] = operand
    return rule


def _request(
    candidates,
    priorities=(("score", "higher_first"),),
    rules=(),
    size=50,
    condition=None,
):
    criteria = {"allowed_segments": ["core"], "allowed_sectors": ["tools"]}
    if condition is not None:
        criteria["condition_attributes"] = list(condition)
    params = {
        "practice_criteria": criteria,
        "exclusion_rules": list(rules),
        "candidates": list(candidates),
        "shortlist_size": size,
    }
    if priorities is not None:
        params["ranking_priorities"] = [
            {"attribute": a, "direction": d} for a, d in priorities
        ]
    return params


def _scored(*scores):
    """Companies c0, c1, ... inside the focus, each with one figure, score."""
    return [_candidate(f"c{i}", (("score", s),)) for i, s in enumerate(scores)]


def _labels(entries):
    return [entry["candidate_label"] for entry in entries]


def _resolves(sample, dotted):
    current = sample
    for part in dotted.split("."):
        if not isinstance(current, dict) or part not in current:
            return False
        current = current[part]
    return True


# --------------------------------------------------------------------------
# The published examples
# --------------------------------------------------------------------------


def test_example_companies_two_key_ordering(skill):
    result = _run(skill, _companies_two_key_ordering())
    assert result == _expected("companies_two_key_ordering")
    assert result["shortlist"][0]["ranking_reason"] == (
        "Rank 1 of 3 eligible candidate(s). Inside the practice focus (segment "
        "mid_market; sector logistics); exclusion rules passed: 1 of 1. Ordered by "
        "revenue_growth_pct (higher first), then net_debt_to_ebitda (lower first); "
        "values: revenue_growth_pct 11.2, net_debt_to_ebitda 2.1. Placed above "
        "c_brightline on revenue_growth_pct: 11.2 vs 9.6."
    )
    assert result["summary"] == (
        "5 candidate record(s) screened: 1 set aside by the practice focus, 1 by "
        "exclusion rules (0 of them on condition attributes); 3 eligible, ordered by "
        "revenue_growth_pct (higher first), then net_debt_to_ebitda (lower first); 2 "
        "shortlisted and awaiting practitioner approval. " + CLOSING
    )


def test_example_assets_condition_rule_and_second_key_tie_break(skill):
    result = _run(skill, _assets_condition_rule_tie_break())
    assert result == _expected("assets_condition_rule_tie_break")
    first, second = result["shortlist"]
    assert first["ranking_reason"].endswith(
        "Placed above a_dock7 on roof_age_years: 3 vs 6. Recorded condition: "
        "condition_score 5; roof_age_years 3."
    )
    assert second["ranking_reason"].endswith(
        "Lowest-placed eligible candidate. Recorded condition: condition_score 4; "
        "roof_age_years 6."
    )
    assert result["excluded"][0]["screen"] == "condition_rule"


def test_example_single_eligible_candidate(skill):
    result = _run(skill, _params("single_eligible_candidate"))
    assert result == _expected("single_eligible_candidate")
    reason = result["shortlist"][0]["ranking_reason"]
    assert "Only eligible candidate; no ordering was needed." in reason
    assert "no exclusion rules were configured" in reason
    assert "ordering not needed" in result["summary"]


@pytest.mark.parametrize(
    "name,code",
    [
        ("ordering_without_priorities", "ORDERING_UNJUSTIFIED"),
        ("attribute_missing_on_one_candidate", "ATTRIBUTE_MISSING"),
        ("tie_at_cut", "TIE_AT_CUTOFF"),
        ("threshold_rule_on_text", "RULE_TYPE_MISMATCH"),
        ("shortlist_size_zero", "INVALID_REQUEST"),
        ("repeated_candidate_label", "DUPLICATE_IDENTIFIER"),
    ],
)
def test_example_error_cases(skill, name, code):
    result = _run(skill, _params(name))
    assert result == _expected(name)
    assert result["error"]["code"] == code


def test_invalid_example_fixtures_differ_from_their_base_as_described():
    companies = _companies_two_key_ordering()
    assets = _assets_condition_rule_tie_break()
    assert _params("ordering_without_priorities") == _changed(
        companies, (("ranking_priorities",), DROP)
    )
    marden = ("candidates", 4, "financial_attributes")
    assert _params("attribute_missing_on_one_candidate") == _changed(
        companies, (marden, companies["candidates"][4]["financial_attributes"][:1])
    )
    assert _params("tie_at_cut") == _changed(
        assets,
        (("candidates", 0, "financial_attributes", 2, "value"), "3"),
        (("shortlist_size",), 1),
    )
    assert _params("shortlist_size_zero") == _changed(
        companies, (("shortlist_size",), 0)
    )
    assert _params("repeated_candidate_label") == _changed(
        companies, (("candidates", 4, "candidate_label"), "c_northway")
    )
    text_rule = _params("threshold_rule_on_text")
    rest = ("exclusion_rules", "candidates")
    assert {k: v for k, v in text_rule.items() if k not in rest} == {
        k: v for k, v in companies.items() if k not in rest
    }
    assert text_rule["exclusion_rules"] == companies["exclusion_rules"] + [
        _rule("region_cap", "region", "above_threshold", "2")
    ]
    regions = ["north", "north", "coastal", "inland", "north"]
    assert len(companies["candidates"]) == len(regions) == len(text_rule["candidates"])
    assert text_rule["candidates"] == [
        dict(original, descriptive_attributes=[{"name": "region", "value": region}])
        for original, region in zip(companies["candidates"], regions)
    ]


# --------------------------------------------------------------------------
# Request checks (INVALID_REQUEST)
# --------------------------------------------------------------------------

CRIT = ("practice_criteria",)
RULE0 = ("exclusion_rules", 0)
CAND0 = ("candidates", 0)
PRIO0 = ("ranking_priorities", 0)
DESC = CAND0 + ("descriptive_attributes",)
FIN0 = CAND0 + ("financial_attributes", 0)
TEXT_ITEM = {"name": "region", "value": "north"}


def _case(case_id, changes, reason, field):
    return pytest.param(changes, reason, field, id=case_id)


def _many(count, prefix="s"):
    return [f"{prefix}{index}" for index in range(count)]


# fmt: off
INVALID_REQUEST_CASES = [
    _case("request_not_an_object", [((), [])], "not_an_object", None),
    _case("unknown_top_level_key", [((MARKER,), 1)], "unknown_key", None),
    _case("criteria_missing", [(CRIT, DROP)], "missing_field", "practice_criteria"),
    _case("rules_missing", [(("exclusion_rules",), DROP)], "missing_field", "exclusion_rules"),
    _case("candidates_missing", [(("candidates",), DROP)], "missing_field", "candidates"),
    _case("size_missing", [(("shortlist_size",), DROP)], "missing_field", "shortlist_size"),
    _case("criteria_not_an_object", [(CRIT, [])], "not_an_object", "practice_criteria"),
    _case("criteria_unknown_key", [(CRIT + (MARKER,), 1)], "unknown_key", "practice_criteria"),
    _case("segments_missing", [(CRIT + ("allowed_segments",), DROP)], "missing_field",
          "practice_criteria.allowed_segments"),
    _case("segments_not_a_list", [(CRIT + ("allowed_segments",), "mid_market")], "wrong_type",
          "practice_criteria.allowed_segments"),
    _case("segments_empty", [(CRIT + ("allowed_segments",), [])], "count_out_of_range",
          "practice_criteria.allowed_segments"),
    _case("segments_101", [(CRIT + ("allowed_segments",), _many(101))], "count_out_of_range",
          "practice_criteria.allowed_segments"),
    _case("segment_entry_not_text", [(CRIT + ("allowed_segments",), [1])], "wrong_type",
          "practice_criteria.allowed_segments[0]"),
    _case("segment_entry_empty", [(CRIT + ("allowed_segments",), [""])], "length_out_of_range",
          "practice_criteria.allowed_segments[0]"),
    _case("segment_entry_65", [(CRIT + ("allowed_segments",), ["m" * 65])], "length_out_of_range",
          "practice_criteria.allowed_segments[0]"),
    _case("sectors_missing", [(CRIT + ("allowed_sectors",), DROP)], "missing_field",
          "practice_criteria.allowed_sectors"),
    _case("sectors_101", [(CRIT + ("allowed_sectors",), _many(101))], "count_out_of_range",
          "practice_criteria.allowed_sectors"),
    _case("sector_entry_65", [(CRIT + ("allowed_sectors",), ["s" * 65])], "length_out_of_range",
          "practice_criteria.allowed_sectors[0]"),
    _case("condition_attributes_not_a_list", [(CRIT + ("condition_attributes",), "score")],
          "wrong_type", "practice_criteria.condition_attributes"),
    _case("condition_attributes_21", [(CRIT + ("condition_attributes",), _many(21, "a"))],
          "count_out_of_range", "practice_criteria.condition_attributes"),
    _case("condition_attribute_bad_name", [(CRIT + ("condition_attributes",), ["Score"])],
          "invalid_value", "practice_criteria.condition_attributes[0]"),
    _case("rules_not_a_list", [(("exclusion_rules",), {})], "wrong_type", "exclusion_rules"),
    _case("rules_51", [(("exclusion_rules",), [_rule("r", "kind", "in_list", ["x"])] * 51)],
          "count_out_of_range", "exclusion_rules"),
    _case("rule_not_an_object", [(RULE0, "max_leverage")], "not_an_object", "exclusion_rules[0]"),
    _case("rule_unknown_key", [(RULE0 + (MARKER,), 1)], "unknown_key", "exclusion_rules[0]"),
    _case("rule_id_missing", [(RULE0 + ("rule_id",), DROP)], "missing_field",
          "exclusion_rules[0].rule_id"),
    _case("rule_id_upper_case", [(RULE0 + ("rule_id",), "Max")], "invalid_value",
          "exclusion_rules[0].rule_id"),
    _case("rule_id_41", [(RULE0 + ("rule_id",), "r" * 41)], "invalid_value",
          "exclusion_rules[0].rule_id"),
    _case("rule_id_empty", [(RULE0 + ("rule_id",), "")], "invalid_value",
          "exclusion_rules[0].rule_id"),
    _case("rule_attribute_bad_name", [(RULE0 + ("attribute",), "1x")], "invalid_value",
          "exclusion_rules[0].attribute"),
    _case("rule_attribute_candidate_label", [(RULE0 + ("attribute",), "candidate_label")],
          "reserved_name", "exclusion_rules[0].attribute"),
    _case("rule_condition_unknown", [(RULE0 + ("condition",), "equals")], "invalid_value",
          "exclusion_rules[0].condition"),
    _case("rule_condition_not_text", [(RULE0 + ("condition",), 1)], "wrong_type",
          "exclusion_rules[0].condition"),
    _case("threshold_missing", [(RULE0 + ("threshold",), DROP)], "missing_field",
          "exclusion_rules[0].threshold"),
    _case("values_with_a_threshold_condition", [(RULE0 + ("values",), ["x"])],
          "field_not_allowed", "exclusion_rules[0].values"),
    _case("values_missing", [(RULE0, _rule("r", "sector", "in_list", ["x"])),
                             (RULE0 + ("values",), DROP)],
          "missing_field", "exclusion_rules[0].values"),
    _case("threshold_with_a_list_condition", [(RULE0, _rule("r", "sector", "not_in_list", ["x"])),
                                              (RULE0 + ("threshold",), "1")],
          "field_not_allowed", "exclusion_rules[0].threshold"),
    _case("values_empty", [(RULE0, _rule("r", "sector", "in_list", []))], "count_out_of_range",
          "exclusion_rules[0].values"),
    _case("values_101", [(RULE0, _rule("r", "sector", "in_list", _many(101)))],
          "count_out_of_range", "exclusion_rules[0].values"),
    _case("values_entry_not_text", [(RULE0, _rule("r", "sector", "in_list", [3]))], "wrong_type",
          "exclusion_rules[0].values[0]"),
    _case("threshold_two_points", [(RULE0 + ("threshold",), "3.5.1")], "invalid_value",
          "exclusion_rules[0].threshold"),
    _case("candidates_not_a_list", [(("candidates",), {})], "wrong_type", "candidates"),
    _case("candidates_empty", [(("candidates",), [])], "count_out_of_range", "candidates"),
    _case("candidates_501", [(("candidates",), [_candidate("c")] * 501)], "count_out_of_range",
          "candidates"),
    _case("candidate_not_an_object", [(CAND0, "c_northway")], "not_an_object", "candidates[0]"),
    _case("candidate_unknown_key", [(CAND0 + (MARKER,), 1)], "unknown_key", "candidates[0]"),
    _case("label_missing", [(CAND0 + ("candidate_label",), DROP)], "missing_field",
          "candidates[0].candidate_label"),
    _case("label_upper_case", [(CAND0 + ("candidate_label",), "C_northway")], "invalid_value",
          "candidates[0].candidate_label"),
    _case("label_65", [(CAND0 + ("candidate_label",), "c" * 65)], "invalid_value",
          "candidates[0].candidate_label"),
    _case("label_empty", [(CAND0 + ("candidate_label",), "")], "invalid_value",
          "candidates[0].candidate_label"),
    _case("kind_missing", [(CAND0 + ("kind",), DROP)], "missing_field", "candidates[0].kind"),
    _case("kind_unknown", [(CAND0 + ("kind",), "fund")], "invalid_value", "candidates[0].kind"),
    _case("segment_not_text", [(CAND0 + ("segment",), 1)], "wrong_type", "candidates[0].segment"),
    _case("segment_empty", [(CAND0 + ("segment",), "")], "length_out_of_range",
          "candidates[0].segment"),
    _case("segment_65", [(CAND0 + ("segment",), "m" * 65)], "length_out_of_range",
          "candidates[0].segment"),
    _case("sector_missing", [(CAND0 + ("sector",), DROP)], "missing_field", "candidates[0].sector"),
    _case("sector_65", [(CAND0 + ("sector",), "s" * 65)], "length_out_of_range",
          "candidates[0].sector"),
    _case("sector_empty", [(CAND0 + ("sector",), "")], "length_out_of_range",
          "candidates[0].sector"),
    _case("descriptive_not_a_list", [(DESC, TEXT_ITEM)], "wrong_type",
          "candidates[0].descriptive_attributes"),
    _case("descriptive_51", [(DESC, [{"name": f"d{i}", "value": ""} for i in range(51)])],
          "count_out_of_range", "candidates[0].descriptive_attributes"),
    _case("descriptive_item_not_an_object", [(DESC, ["region"])], "not_an_object",
          "candidates[0].descriptive_attributes[0]"),
    _case("descriptive_item_unknown_key", [(DESC, [dict(TEXT_ITEM, unit="x")])], "unknown_key",
          "candidates[0].descriptive_attributes[0]"),
    _case("descriptive_name_missing", [(DESC, [{"value": "north"}])], "missing_field",
          "candidates[0].descriptive_attributes[0].name"),
    _case("descriptive_name_bad", [(DESC, [dict(TEXT_ITEM, name="Region")])], "invalid_value",
          "candidates[0].descriptive_attributes[0].name"),
    _case("attribute_name_65", [(DESC, [dict(TEXT_ITEM, name="d" * 65)])], "invalid_value",
          "candidates[0].descriptive_attributes[0].name"),
    _case("descriptive_value_257", [(DESC, [dict(TEXT_ITEM, value="v" * 257)])],
          "length_out_of_range", "candidates[0].descriptive_attributes[0].value"),
    _case("descriptive_value_number", [(DESC, [dict(TEXT_ITEM, value=3)])], "wrong_type",
          "candidates[0].descriptive_attributes[0].value"),
    _case("financial_missing", [(CAND0 + ("financial_attributes",), DROP)], "missing_field",
          "candidates[0].financial_attributes"),
    _case("financial_empty", [(CAND0 + ("financial_attributes",), [])], "count_out_of_range",
          "candidates[0].financial_attributes"),
    _case("financial_51", [(CAND0 + ("financial_attributes",),
                            [{"name": f"f{i}", "value": "1"} for i in range(51)])],
          "count_out_of_range", "candidates[0].financial_attributes"),
    _case("financial_value_missing", [(FIN0 + ("value",), DROP)], "missing_field",
          "candidates[0].financial_attributes[0].value"),
    _case("financial_value_separator", [(FIN0 + ("value",), "1,000")], "invalid_value",
          "candidates[0].financial_attributes[0].value"),
    _case("priorities_not_a_list", [(("ranking_priorities",), {})], "wrong_type",
          "ranking_priorities"),
    _case("priorities_21", [(("ranking_priorities",),
                             [{"attribute": f"p{i}", "direction": "higher_first"} for i in range(21)])],
          "count_out_of_range", "ranking_priorities"),
    _case("priority_not_an_object", [(PRIO0, "revenue_growth_pct")], "not_an_object",
          "ranking_priorities[0]"),
    _case("priority_unknown_key", [(PRIO0 + (MARKER,), 1)], "unknown_key", "ranking_priorities[0]"),
    _case("priority_attribute_missing", [(PRIO0 + ("attribute",), DROP)], "missing_field",
          "ranking_priorities[0].attribute"),
    _case("priority_attribute_bad", [(PRIO0 + ("attribute",), "Growth")], "invalid_value",
          "ranking_priorities[0].attribute"),
    _case("priority_direction_missing", [(PRIO0 + ("direction",), DROP)], "missing_field",
          "ranking_priorities[0].direction"),
    _case("priority_direction_unknown", [(PRIO0 + ("direction",), "up")], "invalid_value",
          "ranking_priorities[0].direction"),
    _case("size_text", [(("shortlist_size",), "2")], "wrong_type", "shortlist_size"),
    _case("size_boolean", [(("shortlist_size",), True)], "wrong_type", "shortlist_size"),
    _case("size_binary_float", [(("shortlist_size",), 2.0)], "wrong_type", "shortlist_size"),
    _case("size_51", [(("shortlist_size",), 51)], "invalid_value", "shortlist_size"),
]
# fmt: on

RESERVED_NAMES = ["segment", "sector", "kind", "candidate_label"]
for _name in RESERVED_NAMES:
    INVALID_REQUEST_CASES.append(
        _case(
            f"descriptive_name_{_name}",
            [(DESC, [dict(TEXT_ITEM, name=_name)])],
            "reserved_name",
            "candidates[0].descriptive_attributes[0].name",
        )
    )
    INVALID_REQUEST_CASES.append(
        _case(
            f"financial_name_{_name}",
            [(FIN0 + ("name",), _name)],
            "reserved_name",
            "candidates[0].financial_attributes[0].name",
        )
    )


@pytest.mark.parametrize("changes,reason,field", INVALID_REQUEST_CASES)
def test_invalid_request_cases(skill, changes, reason, field):
    result = _run(skill, _changed(_companies_two_key_ordering(), *changes))
    assert _error(result) == ("INVALID_REQUEST", reason, field)
    assert "candidate_index" not in result["error"]["detail"]


TEXT_FIELDS = [
    pytest.param(CRIT + ("allowed_segments", 0), id="allowed_segment"),
    pytest.param(CRIT + ("allowed_sectors", 1), id="allowed_sector"),
    pytest.param(CAND0 + ("segment",), id="segment"),
    pytest.param(CAND0 + ("sector",), id="sector"),
    pytest.param(DESC + (0, "value"), id="descriptive_value"),
    pytest.param(("exclusion_rules", 1, "values", 0), id="list_value"),
]


def _with_text_fields(params):
    """The two-key company example with a descriptive attribute and a list rule,
    so every text field exists."""
    return _changed(
        params,
        (DESC, [dict(TEXT_ITEM)]),
        (("exclusion_rules", 1), _rule("deny", "sector", "in_list", ["mining"])),
    )


@pytest.mark.parametrize("path", TEXT_FIELDS)
@pytest.mark.parametrize(
    "character",
    [
        pytest.param("\t", id="tab"),
        pytest.param("\n", id="line_feed"),
        pytest.param("\r", id="carriage_return"),
        pytest.param("\x00", id="null"),
        pytest.param("\x7f", id="delete"),
        pytest.param(NEL, id="next_line"),
    ],
)
def test_control_characters_in_text_are_rejected(skill, path, character):
    base = _with_text_fields(_companies_two_key_ordering())
    original = base
    for key in path:
        original = original[key]
    params = _changed(base, (path, original[:3] + character + original[3:]))
    field = ".".join(
        f"{part}" if isinstance(part, str) else f"[{part}]" for part in path
    ).replace(".[", "[")
    assert _error(_run(skill, params)) == ("INVALID_REQUEST", "invalid_value", field)


@pytest.mark.parametrize(
    "character",
    [
        pytest.param(NBSP, id="no_break_space"),
        pytest.param(LINE_SEPARATOR, id="line_separator"),
        pytest.param(IDEOGRAPHIC_SPACE, id="ideographic_space"),
    ],
)
def test_other_spaces_and_separators_are_ordinary_content(skill, character):
    segment = "core" + character + "plus"
    params = _request(
        [_candidate("c0", (("score", "2"),), segment=segment), _candidate("c1")],
        size=1,
    )
    params["practice_criteria"]["allowed_segments"].append(segment)
    result = _completed(skill, params)
    entry = result["shortlist"][0]
    assert entry["segment"] == segment
    assert f"(segment {segment}; sector tools)" in entry["ranking_reason"]
    # The same text with a plain space instead is outside the focus.
    params["candidates"][0]["segment"] = "core plus"
    excluded = _completed(skill, params)["excluded"]
    assert excluded[0]["failed_attribute"] == "segment"


def test_text_lengths_count_code_points_and_spaces_only_text_is_kept(skill):
    long_segment = IDEOGRAPHIC_SPACE * 64
    params = _request(
        [
            _candidate("c0", segment=long_segment, texts=(("note", "v" * 256),)),
            _candidate("c1", segment="   "),
        ]
    )
    params["practice_criteria"]["allowed_segments"] += [long_segment, "   "]
    result = _completed(skill, params)
    assert [e["segment"] for e in result["shortlist"]] == [long_segment, "   "]


# One case per string field: a lone surrogate fails the first check that reads
# the field, with INVALID_REQUEST and the field's path.
SURROGATE_FIELDS = [
    pytest.param(CRIT + ("allowed_segments", 0), id="allowed_segment"),
    pytest.param(CRIT + ("allowed_sectors", 0), id="allowed_sector"),
    pytest.param(CRIT + ("condition_attributes", 0), id="condition_attribute"),
    pytest.param(RULE0 + ("rule_id",), id="rule_id"),
    pytest.param(RULE0 + ("attribute",), id="rule_attribute"),
    pytest.param(RULE0 + ("condition",), id="rule_condition"),
    pytest.param(RULE0 + ("threshold",), id="threshold"),
    pytest.param(("exclusion_rules", 1, "values", 0), id="list_value"),
    pytest.param(CAND0 + ("candidate_label",), id="candidate_label"),
    pytest.param(CAND0 + ("kind",), id="kind"),
    pytest.param(CAND0 + ("segment",), id="segment"),
    pytest.param(CAND0 + ("sector",), id="sector"),
    pytest.param(DESC + (0, "name"), id="descriptive_name"),
    pytest.param(DESC + (0, "value"), id="descriptive_value"),
    pytest.param(FIN0 + ("name",), id="financial_name"),
    pytest.param(FIN0 + ("value",), id="financial_value"),
    pytest.param(PRIO0 + ("attribute",), id="priority_attribute"),
    pytest.param(PRIO0 + ("direction",), id="priority_direction"),
]


@pytest.mark.parametrize("path", SURROGATE_FIELDS)
def test_lone_surrogate_is_rejected_by_the_check_of_its_field(skill, path):
    base = _changed(
        _with_text_fields(_companies_two_key_ordering()),
        (CRIT + ("condition_attributes",), ["region"]),
    )
    params = _changed(base, (path, "ok" + SURROGATE))
    field = ".".join(
        f"{part}" if isinstance(part, str) else f"[{part}]" for part in path
    ).replace(".[", "[")
    result = _run(skill, params)
    assert _error(result) == ("INVALID_REQUEST", "invalid_value", field)
    # Nothing of the value reaches the output: it encodes as UTF-8.
    _canonical(result).encode("utf-8")


@pytest.mark.parametrize(
    "value,reason",
    [
        pytest.param(chr(0x0663), "invalid_value", id="arabic_indic_digit"),
        pytest.param("1" + chr(0xFF15), "invalid_value", id="full_width_digit"),
        pytest.param("2" + chr(0xB2), "invalid_value", id="superscript_digit"),
        pytest.param("1_000", "invalid_value", id="underscore"),
        pytest.param("1,000", "invalid_value", id="comma"),
        pytest.param(" 3", "invalid_value", id="leading_space"),
        pytest.param("3 ", "invalid_value", id="trailing_space"),
        pytest.param("+3", "invalid_value", id="plus_sign"),
        pytest.param("1e3", "invalid_value", id="exponent"),
        pytest.param("NaN", "invalid_value", id="not_a_number"),
        pytest.param("Infinity", "invalid_value", id="infinity"),
        pytest.param("3.", "invalid_value", id="trailing_point"),
        pytest.param(".5", "invalid_value", id="leading_point"),
        pytest.param("03", "invalid_value", id="leading_zero"),
        pytest.param("1.1234567", "invalid_value", id="seven_decimals"),
        pytest.param("1" * 16, "invalid_value", id="sixteen_integer_digits"),
        pytest.param("--3", "invalid_value", id="two_signs"),
        pytest.param(3, "wrong_type", id="json_integer"),
        pytest.param(3.5, "wrong_type", id="json_binary_float"),
        pytest.param(True, "wrong_type", id="json_boolean"),
    ],
)
def test_decimal_strings_reject_non_ascii_digits_and_numbers(skill, value, reason):
    for path in (RULE0 + ("threshold",), FIN0 + ("value",)):
        result = _run(skill, _changed(_companies_two_key_ordering(), (path, value)))
        field = "exclusion_rules[0].threshold"
        if path[0] == "candidates":
            field = "candidates[0].financial_attributes[0].value"
        assert _error(result) == ("INVALID_REQUEST", reason, field)


@pytest.mark.parametrize(
    "value",
    ["-0", "0.000001", "-999999999999999.999999", "999999999999999.999999", "7"],
)
def test_decimal_strings_at_their_limits_are_accepted(skill, value):
    # The figure equals the threshold, so the strict rule does not fire.
    rule = _rule("r", "score", "above_threshold", value)
    params = _request(_scored(value), rules=[rule])
    entry = _completed(skill, params)["shortlist"][0]
    assert entry["ranking_values"] == [{"attribute": "score", "value": value}]


# --------------------------------------------------------------------------
# Repeated identifiers (DUPLICATE_IDENTIFIER)
# --------------------------------------------------------------------------

# fmt: off
DUPLICATE_CASES = [
    _case("allowed_segment", [(CRIT + ("allowed_segments",), ["a", "b", "a"])], "duplicate_entry",
          "practice_criteria.allowed_segments[2]"),
    _case("allowed_sector", [(CRIT + ("allowed_sectors",), ["logistics", "logistics"])],
          "duplicate_entry", "practice_criteria.allowed_sectors[1]"),
    _case("condition_attribute", [(CRIT + ("condition_attributes",), ["x", "y", "y"])],
          "duplicate_entry", "practice_criteria.condition_attributes[2]"),
    _case("rule_id", [(("exclusion_rules", 1), _rule("max_leverage", "sector", "in_list", ["a"]))],
          "duplicate_entry", "exclusion_rules[1].rule_id"),
    _case("list_entry", [(("exclusion_rules", 1), _rule("deny", "sector", "in_list", ["a", "b", "b"]))],
          "duplicate_entry", "exclusion_rules[1].values[2]"),
    _case("candidate_label", [(("candidates", 3, "candidate_label"), "c_harlow")], "duplicate_entry",
          "candidates[3].candidate_label"),
    _case("financial_name", [(CAND0 + ("financial_attributes", 1, "name"), "revenue_growth_pct")],
          "duplicate_entry", "candidates[0].financial_attributes[1].name"),
    _case("name_across_lists", [(DESC, [{"name": "net_debt_to_ebitda", "value": "x"}])],
          "duplicate_entry", "candidates[0].financial_attributes[1].name"),
    _case("descriptive_name", [(DESC, [dict(TEXT_ITEM), dict(TEXT_ITEM)])], "duplicate_entry",
          "candidates[0].descriptive_attributes[1].name"),
    _case("priority_attribute", [(("ranking_priorities", 1, "attribute"), "revenue_growth_pct")],
          "duplicate_entry", "ranking_priorities[1].attribute"),
]
# fmt: on


@pytest.mark.parametrize("changes,reason,field", DUPLICATE_CASES)
def test_duplicate_identifier_cases(skill, changes, reason, field):
    result = _run(skill, _changed(_companies_two_key_ordering(), *changes))
    assert _error(result) == ("DUPLICATE_IDENTIFIER", reason, field)


def test_identifiers_differing_only_in_case_are_not_repeats(skill):
    params = _changed(
        _companies_two_key_ordering(),
        (CRIT + ("allowed_segments",), ["mid_market", "Mid_market"]),
        (("exclusion_rules", 1), _rule("deny", "sector", "in_list", ["a", "A"])),
    )
    assert _run(skill, params)["status"] == "completed"


# Each value stands in the request twice, but in two scopes, so the result is the
# one that a value standing there once gives.
# fmt: off
SCOPE_CASES = [
    pytest.param(CRIT + ("allowed_sectors", 2), "mid_market", "other", id="text_in_both_focus_lists"),
    pytest.param(("exclusion_rules", 1, "rule_id"), "c_northway", "other", id="rule_id_equal_to_a_label"),
    pytest.param(("exclusion_rules", 2, "values", 0), "mining", "other", id="value_in_two_rules"),
    pytest.param(("candidates", 1, "descriptive_attributes", 0, "name"), "region", "other",
                 id="name_on_two_candidates"),
    pytest.param(CRIT + ("condition_attributes",), ["revenue_growth_pct"], ["other"],
                 id="condition_and_priority_attribute"),
]
# fmt: on


@pytest.mark.parametrize("path,repeated,other", SCOPE_CASES)
def test_a_value_may_repeat_outside_its_scope(skill, path, repeated, other):
    base = _changed(
        _companies_two_key_ordering(),
        (("exclusion_rules", 1), _rule("first", "sector", "in_list", ["mining"])),
        (("exclusion_rules", 2), _rule("second", "sector", "in_list", ["timber"])),
        (DESC, [dict(TEXT_ITEM)]),
        (("candidates", 1, "descriptive_attributes"), [dict(TEXT_ITEM, name="area")]),
    )
    result = _completed(skill, _changed(base, (path, repeated)))
    assert result == _completed(skill, _changed(base, (path, other)))


# --------------------------------------------------------------------------
# Attribute checks, type checks and the order of the checks
# --------------------------------------------------------------------------


def test_attribute_missing_for_a_rule(skill):
    # The rule's attribute must be on every candidate, also one outside the focus.
    candidates = _scored("3", "2", "1")
    candidates[2]["segment"] = "elsewhere"
    candidates[2]["financial_attributes"] = [{"name": "other", "value": "1"}]
    params = _request(candidates, rules=[_rule("r", "score", "below_threshold", "0")])
    result = _run(skill, params)
    assert _error(result) == (
        "ATTRIBUTE_MISSING",
        "attribute_missing",
        "exclusion_rules[0].attribute",
    )
    assert result["error"]["detail"]["candidate_index"] == 2
    assert result["error"]["detail"]["rule_index"] == 0


def test_attribute_missing_for_a_priority(skill):
    candidates = _scored("3", "2", "1")
    candidates[1]["financial_attributes"] = [{"name": "other", "value": "1"}]
    result = _run(skill, _request(candidates))
    assert result["error"] == {
        "code": "ATTRIBUTE_MISSING",
        "detail": {
            "reason": "attribute_missing",
            "field": "ranking_priorities[0].attribute",
            "candidate_index": 1,
        },
    }
    # A priority on candidate_label names no attribute of any candidate.
    named = _request(_scored("3", "2"), priorities=[("candidate_label", "lower_first")])
    assert _error(_run(skill, named))[:2] == ("ATTRIBUTE_MISSING", "attribute_missing")


def _type_case(case_id, rule, texts, reason, field):
    return pytest.param(rule, texts, reason, field, id=case_id)


# fmt: off
RULE_TYPE_CASES = [
    _type_case("threshold_on_descriptive_text", _rule("r", "region", "above_threshold", "1"),
               (("region", "5"),), "threshold_on_text", "exclusion_rules[0].attribute"),
    _type_case("threshold_on_segment", _rule("r", "segment", "below_threshold", "1"), None,
               "threshold_on_text", "exclusion_rules[0].attribute"),
    _type_case("threshold_on_sector", _rule("r", "sector", "above_threshold", "1"), None,
               "threshold_on_text", "exclusion_rules[0].attribute"),
    _type_case("threshold_on_kind", _rule("r", "kind", "above_threshold", "1"), None,
               "threshold_on_text", "exclusion_rules[0].attribute"),
    _type_case("list_on_a_number", _rule("r", "score", "in_list", ["1"]), None,
               "list_on_number", "exclusion_rules[0].attribute"),
    _type_case("negative_list_on_a_number", _rule("r", "score", "not_in_list", ["1"]), None,
               "list_on_number", "exclusion_rules[0].attribute"),
]
# fmt: on


@pytest.mark.parametrize("rule,texts,reason,field", RULE_TYPE_CASES)
def test_rule_type_mismatch_cases(skill, rule, texts, reason, field):
    candidates = [_candidate("c0", texts=texts), _candidate("c1", texts=texts)]
    result = _run(skill, _request(candidates, rules=[rule]))
    assert _error(result) == ("RULE_TYPE_MISMATCH", reason, field)
    assert result["error"]["detail"]["candidate_index"] == 0
    assert result["error"]["detail"]["rule_index"] == 0


@pytest.mark.parametrize("attribute", ["region", "segment", "sector", "kind"])
def test_priority_on_a_text_attribute_is_a_type_mismatch(skill, attribute):
    candidates = [
        _candidate("c0", texts=(("region", "north"),)),
        _candidate("c1", texts=(("region", "south"),)),
    ]
    result = _run(skill, _request(candidates, priorities=[(attribute, "higher_first")]))
    assert result["error"] == {
        "code": "RULE_TYPE_MISMATCH",
        "detail": {
            "reason": "priority_not_numeric",
            "field": "ranking_priorities[0].attribute",
            "candidate_index": 0,
        },
    }


def _order(case_id, params, expected):
    return pytest.param(params, expected, id=case_id)


def _missing(*labels_scores):
    """Companies whose figures are given as (name, value) pairs per candidate."""
    return [
        _candidate(f"c{index}", numbers) for index, numbers in enumerate(labels_scores)
    ]


SCORE = (("score", "2"),)
SCORE_X = (("score", "2"), ("x", "1"))
TEXT_X = (("x", "n"),)
DEFAULT_PRIORITY = (("score", "higher_first"),)
X_PRIORITY = (("score", "higher_first"), ("x", "higher_first"))

# Every adjacent pair of checks that one request can fail together, and the
# iteration order inside the rule and priority checks.
# fmt: off
STAGE_ORDER_CASES = [
    _order("request_form_before_repeats",
           _changed(_companies_two_key_ordering(), (("candidates", 3, "candidate_label"), "c_harlow"),
                    (("shortlist_size",), 0)),
           ("INVALID_REQUEST", "shortlist_size", None, None)),
    _order("repeats_before_rule_attributes",
           _changed(_params("attribute_missing_on_one_candidate"),
                    (("candidates", 3, "candidate_label"), "c_harlow")),
           ("DUPLICATE_IDENTIFIER", "candidates[3].candidate_label", None, None)),
    _order("rule_by_rule_then_candidate_by_candidate",
           _request(_missing(SCORE_X, SCORE_X, SCORE),
                    rules=[_rule("a", "x", "below_threshold", "0"), _rule("b", "score", "in_list", ["2"])]),
           ("ATTRIBUTE_MISSING", "exclusion_rules[0].attribute", 2, 0)),
    _order("within_a_rule_candidates_in_input_order",
           _request([_candidate("c0", SCORE, TEXT_X), _candidate("c1", SCORE)],
                    rules=[_rule("a", "x", "below_threshold", "0")]),
           ("RULE_TYPE_MISMATCH", "exclusion_rules[0].attribute", 0, 0)),
    _order("rule_checks_cover_candidates_outside_the_focus",
           _request([_candidate("c0", SCORE_X), _candidate("c1", SCORE, segment="far")],
                    rules=[_rule("a", "x", "below_threshold", "0")]),
           ("ATTRIBUTE_MISSING", "exclusion_rules[0].attribute", 1, 0)),
    _order("rule_checks_before_ordering_justification",
           _request(_missing(SCORE_X, SCORE), priorities=None,
                    rules=[_rule("a", "x", "below_threshold", "0")]),
           ("ATTRIBUTE_MISSING", "exclusion_rules[0].attribute", 1, 0)),
    _order("rule_checks_before_priority_checks",
           _request(_missing(SCORE_X, SCORE), priorities=X_PRIORITY,
                    rules=[_rule("a", "x", "below_threshold", "0")]),
           ("ATTRIBUTE_MISSING", "exclusion_rules[0].attribute", 1, 0)),
    _order("priority_by_priority_then_candidate_by_candidate",
           _request([_candidate("c0", SCORE, TEXT_X), _candidate("c1", (("x", "1"),))],
                    priorities=X_PRIORITY),
           ("ATTRIBUTE_MISSING", "ranking_priorities[0].attribute", 1, None)),
    _order("within_a_priority_candidates_in_input_order",
           _request([_candidate("c0", SCORE, TEXT_X), _candidate("c1", SCORE)], priorities=X_PRIORITY),
           ("RULE_TYPE_MISMATCH", "ranking_priorities[1].attribute", 0, None)),
    _order("priority_checks_before_the_cut",
           _request(_missing(SCORE, SCORE, SCORE_X), priorities=X_PRIORITY, size=1),
           ("ATTRIBUTE_MISSING", "ranking_priorities[1].attribute", 0, None)),
]
# fmt: on


@pytest.mark.parametrize("params,expected", STAGE_ORDER_CASES)
def test_stage_order(skill, params, expected):
    result = _run(skill, params)
    code, field, candidate_index, rule_index = expected
    assert result["status"] == "error"
    detail = result["error"]["detail"]
    assert (result["error"]["code"], detail.get("field")) == (code, field)
    assert detail.get("candidate_index") == candidate_index
    assert detail.get("rule_index") == rule_index


def test_rule_type_is_checked_before_a_missing_priority_attribute(skill):
    rule = _rule("r", "segment", "below_threshold", "0")
    params = _request(_scored("2", "1"), priorities=X_PRIORITY, rules=[rule])
    assert _run(skill, params)["error"] == {
        "code": "RULE_TYPE_MISMATCH",
        "detail": {
            "reason": "threshold_on_text",
            "field": "exclusion_rules[0].attribute",
            "candidate_index": 0,
            "rule_index": 0,
        },
    }
    # Without the rule, the missing priority attribute is the first failure.
    params = _changed(params, (("exclusion_rules",), []))
    assert _run(skill, params)["error"] == {
        "code": "ATTRIBUTE_MISSING",
        "detail": {
            "reason": "attribute_missing",
            "field": "ranking_priorities[1].attribute",
            "candidate_index": 0,
        },
    }


def test_priority_attributes_are_checked_on_eligible_candidates_only(skill):
    candidates = _missing(SCORE_X, SCORE_X, SCORE)
    candidates[2]["sector"] = "elsewhere"
    result = _completed(skill, _request(candidates, priorities=X_PRIORITY))
    assert _labels(result["excluded"]) == ["c2"]
    assert _labels(result["shortlist"]) == ["c0", "c1"]


# --------------------------------------------------------------------------
# Screening
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "condition,value,fires",
    [
        ("below_threshold", "2.999999", True),
        ("below_threshold", "3", False),
        ("below_threshold", "3.000", False),
        ("below_threshold", "3.000001", False),
        ("above_threshold", "3.000001", True),
        ("above_threshold", "3", False),
        ("above_threshold", "3.0", False),
        ("above_threshold", "2.999999", False),
        ("below_threshold", "-0.5", True),
    ],
)
def test_threshold_conditions_are_strict(skill, condition, value, fires):
    threshold = "0" if value == "-0.5" else "3"
    candidates = [_candidate("c0", (("score", value),)), _candidate("c1")]
    params = _request(candidates, rules=[_rule("limit", "score", condition, threshold)])
    result = _completed(skill, params)
    assert ("c0" in _labels(result["excluded"])) is fires
    if fires:
        assert result["excluded"][0] == {
            "candidate_label": "c0",
            "failed_attribute": "score",
            "failed_condition": condition,
            "rule_id": "limit",
            "screen": "exclusion_rule",
            "observed_value": value,
        }


@pytest.mark.parametrize(
    "condition,values,fires",
    [
        ("in_list", ["north"], True),
        ("in_list", ["North"], False),
        ("in_list", ["north" + NBSP], False),
        ("in_list", ["south", "east"], False),
        ("not_in_list", ["north"], False),
        ("not_in_list", ["North"], True),
        ("not_in_list", ["south", "east"], True),
    ],
)
def test_list_conditions_exact_and_case_sensitive(skill, condition, values, fires):
    candidates = [
        _candidate("c0", texts=(("region", "north"),)),
        _candidate("c1", texts=(("region", "west"),)),
    ]
    rule = _rule("regions", "region", condition, values)
    result = _completed(skill, _request(candidates, rules=[rule]))
    assert ("c0" in _labels(result["excluded"])) is fires


def test_focus_before_rules_segment_before_sector(skill):
    candidates = [
        _candidate("c0", segment="far", sector="far"),
        _candidate("c1", sector="far", texts=(("region", "north"),)),
        _candidate("c2", texts=(("region", "north"),)),
        _candidate("c3", segment="Core"),
    ]
    for candidate in candidates:
        candidate.setdefault(
            "descriptive_attributes", [{"name": "region", "value": "north"}]
        )
    rule = _rule("deny_north", "region", "in_list", ["north"])
    result = _completed(skill, _request(candidates, rules=[rule]))
    assert [
        (e["candidate_label"], e["failed_attribute"], e["rule_id"], e["screen"])
        for e in result["excluded"]
    ] == [
        ("c0", "segment", "practice_focus", "practice_focus"),
        ("c1", "sector", "practice_focus", "practice_focus"),
        ("c2", "region", "deny_north", "exclusion_rule"),
        ("c3", "segment", "practice_focus", "practice_focus"),
    ]
    assert result["excluded"][0]["failed_condition"] == "not_in_list"
    assert result["excluded"][0]["observed_value"] == "far"
    assert result["excluded"][3]["observed_value"] == "Core"


def test_first_firing_rule_sets_the_candidate_aside(skill):
    rules = [
        _rule("low_score", "score", "below_threshold", "5"),
        _rule("north", "region", "in_list", ["north"]),
        _rule("tiny", "score", "below_threshold", "100"),
    ]
    candidates = [
        _candidate("c0", (("score", "4.50"),), (("region", "north"),)),
        _candidate("c1", (("score", "50"),), (("region", "north"),)),
        _candidate("c2", (("score", "500"),), (("region", "south"),)),
    ]
    result = _completed(skill, _request(candidates, rules=rules))
    assert [(e["candidate_label"], e["rule_id"]) for e in result["excluded"]] == [
        ("c0", "low_score"),
        ("c1", "north"),
    ]
    assert result["excluded"][0]["observed_value"] == "4.50"
    assert result["shortlist"][0]["ranking_reason"].startswith(
        "Rank 1 of 1 eligible candidate(s). Inside the practice focus (segment "
        "core; sector tools); exclusion rules passed: 3 of 3."
    )


def test_condition_rule_screen_label(skill):
    rule = _rule("weak", "score", "below_threshold", "3")
    candidates = _scored("2", "5", "6")
    as_condition = _completed(
        skill, _request(candidates, rules=[rule], condition=["score"])
    )
    as_exclusion = _completed(
        skill, _request(candidates, rules=[rule], condition=["other"])
    )
    assert as_condition["excluded"][0]["screen"] == "condition_rule"
    assert as_exclusion["excluded"][0]["screen"] == "exclusion_rule"
    assert "1 by exclusion rules (1 of them on condition attributes)" in (
        as_condition["summary"]
    )
    assert "1 by exclusion rules (0 of them on condition attributes)" in (
        as_exclusion["summary"]
    )


def test_rules_on_segment_sector_and_kind(skill):
    candidates = [
        _candidate("c0", kind="asset"),
        _candidate("c1", sector="gear"),
        _candidate("c2"),
    ]
    rules = [
        _rule("no_assets", "kind", "in_list", ["asset"]),
        _rule("tools_only", "sector", "not_in_list", ["tools"]),
        _rule("core_only", "segment", "not_in_list", ["core"]),
    ]
    params = _request(candidates, rules=rules, priorities=None, size=1)
    params["practice_criteria"]["allowed_sectors"].append("gear")
    result = _completed(skill, params)
    assert result["excluded"] == [
        {
            "candidate_label": "c0",
            "failed_attribute": "kind",
            "failed_condition": "in_list",
            "rule_id": "no_assets",
            "screen": "exclusion_rule",
            "observed_value": "asset",
        },
        {
            "candidate_label": "c1",
            "failed_attribute": "sector",
            "failed_condition": "not_in_list",
            "rule_id": "tools_only",
            "screen": "exclusion_rule",
            "observed_value": "gear",
        },
    ]
    assert _labels(result["shortlist"]) == ["c2"]


def test_no_eligible_candidate_completes_with_empty_shortlist(skill):
    candidates = [_candidate("c0", segment="far"), _candidate("c1", sector="far")]
    result = _completed(skill, _request(candidates, priorities=None))
    assert result["shortlist"] == [] and result["not_shortlisted"] == []
    assert _labels(result["excluded"]) == ["c0", "c1"]
    assert result["summary"] == (
        "2 candidate record(s) screened: 2 set aside by the practice focus, 0 by "
        "exclusion rules (0 of them on condition attributes); 0 eligible, ordering "
        "not needed; 0 shortlisted and awaiting practitioner approval. " + CLOSING
    )


def test_a_shortlist_of_three_is_empty_when_no_candidate_is_eligible(skill):
    params = _params("single_eligible_candidate")
    assert params["shortlist_size"] == 3
    result = _completed(skill, _changed(params, (CAND0 + ("segment",), "buyout")))
    assert (result["shortlist"], result["not_shortlisted"]) == ([], [])
    assert _labels(result["excluded"]) == ["c_tessera", "c_orrin"]


# --------------------------------------------------------------------------
# Ordering
# --------------------------------------------------------------------------


def test_both_directions(skill):
    higher = _completed(skill, _request(_scored("2", "9", "-1", "5")))
    lower = _completed(
        skill,
        _request(_scored("2", "9", "-1", "5"), priorities=[("score", "lower_first")]),
    )
    assert _labels(higher["shortlist"]) == ["c1", "c3", "c0", "c2"]
    assert _labels(lower["shortlist"]) == ["c2", "c0", "c3", "c1"]
    assert [e["rank"] for e in lower["shortlist"]] == [1, 2, 3, 4]
    assert "Ordered by score (lower first); values: score -1." in (
        lower["shortlist"][0]["ranking_reason"]
    )


def test_multi_key_lexicographic_order(skill):
    figures = [("5", "2", "9"), ("5", "1", "1"), ("5", "2", "3"), ("6", "9", "9")]
    candidates = [
        _candidate(f"c{i}", (("a", a), ("b", b), ("c", c)))
        for i, (a, b, c) in enumerate(figures)
    ]
    priorities = [("a", "higher_first"), ("b", "lower_first"), ("c", "lower_first")]
    result = _completed(skill, _request(candidates, priorities=priorities))
    assert _labels(result["shortlist"]) == ["c3", "c1", "c2", "c0"]
    assert result["shortlist"][2]["deciding_comparison"] == {
        "compared_with": "c0",
        "attribute": "c",
        "value": "3",
        "other_value": "9",
    }
    assert result["shortlist"][0]["deciding_comparison"]["attribute"] == "a"
    assert result["shortlist"][1]["deciding_comparison"]["attribute"] == "b"


def test_ties_share_a_rank_and_keep_input_order(skill):
    result = _completed(skill, _request(_scored("5", "7", "7.00", "3", "7.0")))
    entries = result["shortlist"]
    assert _labels(entries) == ["c1", "c2", "c4", "c0", "c3"]
    assert [e["rank"] for e in entries] == [1, 1, 1, 4, 5]
    assert [e["tied_with"] for e in entries] == [
        ["c2", "c4"],
        ["c1", "c4"],
        ["c1", "c2"],
        [],
        [],
    ]
    assert entries[0]["ranking_reason"].endswith(
        "Tied with c2, c4 on every priority; listed in input order."
    )
    assert all(e["deciding_comparison"] is None for e in entries[:3])


def test_tie_inside_the_shortlist_is_allowed(skill):
    result = _completed(skill, _request(_scored("7", "7", "3"), size=2))
    assert _labels(result["shortlist"]) == ["c0", "c1"]
    assert result["not_shortlisted"] == [{"candidate_label": "c2", "rank": 3}]
    # A tie that ends exactly at the last eligible candidate needs no cut.
    assert _completed(skill, _request(_scored("7", "7"), size=2))["shortlist"]


def test_tie_across_the_cut_is_rejected(skill):
    result = _run(skill, _request(_scored("9", "7", "3", "7"), size=2))
    assert result["error"] == {
        "code": "TIE_AT_CUTOFF",
        "detail": {
            "reason": "tie_at_cutoff",
            "field": "shortlist_size",
            "candidate_index": 3,
        },
    }


def test_not_shortlisted_lists_ranks_beyond_the_cut(skill):
    result = _completed(skill, _request(_scored("9", "8", "5", "5", "1"), size=2))
    assert result["not_shortlisted"] == [
        {"candidate_label": "c2", "rank": 3},
        {"candidate_label": "c3", "rank": 3},
        {"candidate_label": "c4", "rank": 5},
    ]


def test_outputs_ignore_the_thread_decimal_context(skill):
    hostile = decimal.Context(
        prec=1,
        rounding=decimal.ROUND_DOWN,
        traps=[decimal.Inexact, decimal.Rounded, decimal.InvalidOperation],
    )
    wide = _request(_scored("999999999999999.999999", "999999999999999.999998"))
    expected = _completed(skill, wide)
    with decimal.localcontext(hostile):
        assert _run(skill, _companies_two_key_ordering()) == _expected(
            "companies_two_key_ordering"
        )
        assert _run(skill, _assets_condition_rule_tie_break()) == _expected(
            "assets_condition_rule_tie_break"
        )
        assert _run(skill, wide) == expected
    assert _labels(expected["shortlist"]) == ["c0", "c1"]


# --------------------------------------------------------------------------
# Placement reasons and the summary
# --------------------------------------------------------------------------

FOCUS = "Inside the practice focus (segment core; sector tools); "
NO_RULES = FOCUS + "no exclusion rules were configured."


def test_reason_sentence_variants(skill):
    # Only eligible candidate, with a priority supplied: sentence 3 is written.
    only = _completed(skill, _request(_scored("4")))["shortlist"][0]
    assert only["ranking_reason"] == (
        "Rank 1 of 1 eligible candidate(s). " + NO_RULES + " Ordered by score (higher "
        "first); values: score 4. Only eligible candidate; no ordering was needed."
    )
    assert only["deciding_comparison"] is None
    # Tied comes before placed above: c1 ties with c0 and is above c2.
    tied = _completed(skill, _request(_scored("7", "7", "5")))["shortlist"]
    assert tied[1]["ranking_reason"] == (
        "Rank 1 of 3 eligible candidate(s). " + NO_RULES + " Ordered by score (higher "
        "first); values: score 7. Tied with c0 on every priority; listed in input "
        "order."
    )
    assert tied[1]["deciding_comparison"] is None
    assert tied[2]["ranking_reason"].endswith(
        "values: score 5. Lowest-placed eligible candidate."
    )
    # Placed above the next eligible candidate, even beyond the cut.
    rules = [_rule("floor", "score", "below_threshold", "0")]
    placed = _completed(skill, _request(_scored("7", "5"), rules=rules, size=1))
    assert placed["shortlist"][0]["ranking_reason"] == (
        "Rank 1 of 2 eligible candidate(s). " + FOCUS + "exclusion rules passed: 1 of "
        "1. Ordered by score (higher first); values: score 7. Placed above c1 on "
        "score: 7 vs 5."
    )
    assert placed["shortlist"][0]["deciding_comparison"] == {
        "compared_with": "c1",
        "attribute": "score",
        "value": "7",
        "other_value": "5",
    }
    assert placed["not_shortlisted"] == [{"candidate_label": "c1", "rank": 2}]


def test_reason_without_priorities_names_no_priority_and_no_value(skill):
    rules = [_rule("floor", "score", "below_threshold", "0")]
    params = _request(_scored("4"), priorities=None, rules=rules)
    entries = _completed(skill, params)["shortlist"]
    assert [entry["ranking_reason"] for entry in entries] == [
        "Rank 1 of 1 eligible candidate(s). " + FOCUS + "exclusion rules passed: 1 of "
        "1. Only eligible candidate; no ordering was needed."
    ]
    assert entries[0]["ranking_values"] == []


def _asset_entry(skill, condition, numbers=(("score", "4"),), texts=None, kind="asset"):
    params = _request(
        [_candidate("a0", numbers, texts, kind=kind)], condition=condition
    )
    return _completed(skill, params)["shortlist"][0]


def _condition_case(case_id, condition, numbers, texts, sentence, shown):
    return pytest.param(condition, numbers, texts, sentence, shown, id=case_id)


SCORE_AGE = (("score", "4"), ("age", "6"))
SEVEN = tuple((f"m{i}", str(i)) for i in range(1, 8))
FORTY, FORTY_ONE = "w" * 40, "w" * 41

# fmt: off
CONDITION_CASES = [
    _condition_case("designated_and_recorded", ["score", "age"], SCORE_AGE, None,
                    "Recorded condition: score 4; age 6.", [("score", "4"), ("age", "6")]),
    _condition_case("in_the_designated_order", ["age", "score"], SCORE_AGE, None,
                    "Recorded condition: age 6; score 4.", [("age", "6"), ("score", "4")]),
    _condition_case("only_the_carried_ones", ["roof", "age", "note", "score"], SCORE_AGE,
                    (("note", "dry"),), "Recorded condition: age 6; note dry; score 4.",
                    [("age", "6"), ("note", "dry"), ("score", "4")]),
    _condition_case("designated_but_none_carried", ["roof", "dock"], SCORE_AGE, None,
                    "No designated condition attribute is recorded for this asset; condition "
                    "was not assessed.", []),
    _condition_case("none_designated", None, SCORE_AGE, None,
                    "No condition attributes were designated; condition was not assessed.", []),
    _condition_case("designated_list_empty", [], SCORE_AGE, None,
                    "No condition attributes were designated; condition was not assessed.", []),
    _condition_case("text_of_40_characters", ["note"], SCORE_AGE, (("note", FORTY),),
                    f"Recorded condition: note {FORTY}.", [("note", FORTY)]),
    _condition_case("text_of_41_characters", ["note"], SCORE_AGE, (("note", FORTY_ONE),),
                    "Recorded condition: note (text on record).", [("note", FORTY_ONE)]),
    _condition_case("more_than_five", [n for n, _ in SEVEN], (("score", "4"),) + SEVEN, None,
                    "Recorded condition: m1 1; m2 2; m3 3; m4 4; m5 5.", list(SEVEN)),
    _condition_case("candidate_field_designated", ["sector"], SCORE_AGE, None,
                    "Recorded condition: sector tools.", [("sector", "tools")]),
]
# fmt: on


@pytest.mark.parametrize("condition,numbers,texts,sentence,shown", CONDITION_CASES)
def test_condition_sentence_variants(skill, condition, numbers, texts, sentence, shown):
    entry = _asset_entry(skill, condition, numbers, texts)
    assert entry["ranking_reason"].endswith(
        "Only eligible candidate; no ordering was needed. " + sentence
    )
    assert entry["condition_values"] == [{"attribute": a, "value": v} for a, v in shown]


def test_a_company_has_no_condition_sentence(skill):
    entry = _asset_entry(skill, ["score", "age"], SCORE_AGE, kind="company")
    assert entry["ranking_reason"].endswith("no ordering was needed.")
    assert "condition" not in entry["ranking_reason"]
    assert entry["condition_values"] == []


# Empty values that the request admits. Each request completes, and every part
# of the output that the empty value bears on is compared whole.
ONLY_ELIGIBLE = (
    "Rank 1 of 1 eligible candidate(s). " + NO_RULES + " Only eligible candidate; "
    "no ordering was needed."
)


def _only_entry(label, kind, reason_end, condition_values):
    """The complete entry of the only eligible candidate, with no priority."""
    return {
        "candidate_label": label,
        "kind": kind,
        "segment": "core",
        "sector": "tools",
        "rank": 1,
        "ranking_reason": ONLY_ELIGIBLE + reason_end,
        "ranking_values": [],
        "deciding_comparison": None,
        "tied_with": [],
        "condition_values": condition_values,
    }


EMPTY_VALUE_CASES = [
    pytest.param(
        _request(
            [_candidate("a0", texts=(), kind="asset")],
            None,
            condition=["note"],
        ),
        {
            "shortlist": [
                _only_entry(
                    "a0",
                    "asset",
                    " No designated condition attribute is recorded for this asset; "
                    "condition was not assessed.",
                    [],
                ),
            ],
        },
        id="no_descriptive_attributes",
    ),
    pytest.param(
        _request(
            [_candidate("a0", texts=(("note", ""),), kind="asset")],
            None,
            condition=["note"],
        ),
        {
            "shortlist": [
                _only_entry(
                    "a0",
                    "asset",
                    " Recorded condition: note .",
                    [{"attribute": "note", "value": ""}],
                ),
            ],
        },
        id="empty_descriptive_value",
    ),
    pytest.param(
        _request([_candidate("c0")], ()),
        {
            "shortlist": [_only_entry("c0", "company", "", [])],
            "summary": (
                "1 candidate record(s) screened: 0 set aside by the practice "
                "focus, 0 by exclusion rules (0 of them on condition attributes); "
                "1 eligible, ordering not needed; 1 shortlisted and awaiting "
                "practitioner approval. " + CLOSING
            ),
        },
        id="no_priorities",
    ),
    pytest.param(
        _request(
            [_candidate("c0", texts=(("note", "x"),))],
            None,
            rules=[_rule("blank", "note", "not_in_list", [""])],
        ),
        {
            "excluded": [
                {
                    "candidate_label": "c0",
                    "failed_attribute": "note",
                    "failed_condition": "not_in_list",
                    "rule_id": "blank",
                    "screen": "exclusion_rule",
                    "observed_value": "x",
                },
            ],
        },
        id="empty_list_value",
    ),
]


@pytest.mark.parametrize("params,expected", EMPTY_VALUE_CASES)
def test_empty_values_the_request_admits_complete(skill, params, expected):
    result = _completed(skill, params)
    assert {part: result[part] for part in expected} == expected


# The phrase "and <m> more" closes a list of more than three items with the
# same punctuation in every sentence: "a, b, c, and <m> more".
COUNT_CASES = [
    pytest.param(
        3,
        "Ordered by p1 (higher first), then p2 (lower first), then p3 (higher first); "
        "values: p1 1, p2 2, p3 3.",
        "Tied with c1, c2, c3 on every priority; listed in input order.",
        "ordered by p1 (higher first), then p2 (lower first), then p3 (higher first);",
        id="three",
    ),
    pytest.param(
        4,
        "Ordered by p1 (higher first), then p2 (lower first), then p3 (higher first), "
        "and 1 more; values: p1 1, p2 2, p3 3, and 1 more.",
        "Tied with c1, c2, c3, and 1 more on every priority; listed in input order.",
        "ordered by p1 (higher first), then p2 (lower first), then p3 (higher first), "
        "and 1 more;",
        id="four",
    ),
    pytest.param(
        6,
        "Ordered by p1 (higher first), then p2 (lower first), then p3 (higher first), "
        "and 3 more; values: p1 1, p2 2, p3 3, and 3 more.",
        "Tied with c1, c2, c3, and 3 more on every priority; listed in input order.",
        "ordered by p1 (higher first), then p2 (lower first), then p3 (higher first), "
        "and 3 more;",
        id="six",
    ),
]


@pytest.mark.parametrize("count,ordered,tied,summary", COUNT_CASES)
def test_more_than_three_items_end_with_a_count(skill, count, ordered, tied, summary):
    names = [f"p{index}" for index in range(1, count + 1)]
    numbers = tuple((name, str(index)) for index, name in enumerate(names, 1))
    priorities = [
        (name, "higher_first" if index % 2 else "lower_first")
        for index, name in enumerate(names, 1)
    ]
    candidates = [_candidate(f"c{index}", numbers) for index in range(count + 1)]
    result = _completed(skill, _request(candidates, priorities=priorities))
    first = result["shortlist"][0]
    assert first["ranking_reason"] == (
        f"Rank 1 of {count + 1} eligible candidate(s). {NO_RULES} {ordered} {tied}"
    )
    assert first["tied_with"] == [f"c{index}" for index in range(1, count + 1)]
    assert first["ranking_values"] == [{"attribute": n, "value": v} for n, v in numbers]
    assert (
        f"; {count + 1} eligible, {summary} {count + 1} shortlisted"
        in result["summary"]
    )


def _long(prefix, length):
    return (prefix + "x" * length)[:length]


PRIORITY_NAMES = [_long(f"p{index:02d}", 64) for index in range(20)]
CONDITION_NAMES = [_long(f"k{index}", 64) for index in range(5)]
SEGMENT, SECTOR = "s" * 64, "t" * 64
WIDE = "-999999999999999.999999"


def _widest_request(rules, tie):
    """Every field at its maximum: 500 eligible assets with 64-character names,
    labels, segment and sector, 23-character values, 20 priorities, five
    designated 40-character condition texts and a shortlist of 50."""
    candidates = []
    for index in range(500):
        last = WIDE if tie and index < 50 else f"-999999999999999.{999999 - index:06d}"
        numbers = [(name, WIDE) for name in PRIORITY_NAMES[:19]]
        numbers.append((PRIORITY_NAMES[19], last))
        texts = [(name, "v" * 40) for name in CONDITION_NAMES]
        candidates.append(
            _candidate(
                _long(f"c{index:03d}", 64),
                numbers,
                texts,
                kind="asset",
                segment=SEGMENT,
                sector=SECTOR,
            )
        )
    priorities = [(name, "higher_first") for name in PRIORITY_NAMES[:19]]
    priorities.append((PRIORITY_NAMES[19], "lower_first"))
    rule_list = [_rule(f"r{i}", "segment", "in_list", ["z"]) for i in range(rules)]
    params = _request(candidates, priorities, rule_list, 50, CONDITION_NAMES)
    params["practice_criteria"]["allowed_segments"] = [SEGMENT]
    params["practice_criteria"]["allowed_sectors"] = [SECTOR]
    return params


def _widest_reason(rank, rules, fourth):
    focus = f"Inside the practice focus (segment {SEGMENT}; sector {SECTOR}); "
    focus += (
        "exclusion rules passed: 50 of 50."
        if rules
        else ("no exclusion rules were configured.")
    )
    names = ", then ".join(f"{name} (higher first)" for name in PRIORITY_NAMES[:3])
    shown = ", ".join(f"{name} {WIDE}" for name in PRIORITY_NAMES[:3])
    ordered = f"Ordered by {names}, and 17 more; values: {shown}, and 17 more."
    condition = "; ".join(f"{name} {'v' * 40}" for name in CONDITION_NAMES)
    return " ".join(
        [
            f"Rank {rank} of 500 eligible candidate(s).",
            focus,
            ordered,
            fourth,
            f"Recorded condition: {condition}.",
        ]
    )


@pytest.mark.parametrize("rules", [50, 0], ids=["fifty_rules", "no_rules"])
@pytest.mark.parametrize("tie", [False, True], ids=["no_tie", "tie_of_fifty"])
def test_reason_and_summary_caps_at_input_maxima(skill, rules, tie):
    result = _completed(skill, _widest_request(rules, tie))
    entries = result["shortlist"]
    assert len(entries) == 50
    labels = [_long(f"c{index:03d}", 64) for index in range(51)]
    if tie:
        fourth = (
            f"Tied with {labels[0]}, {labels[1]}, {labels[2]}, and 46 more on every "
            "priority; listed in input order."
        )
        widest = _widest_reason(1, rules, fourth)
        assert entries[49]["ranking_reason"] == widest
        assert len(entries[49]["tied_with"]) == 49
    else:
        fourth = (
            f"Placed above {labels[50]} on {PRIORITY_NAMES[19]}: "
            "-999999999999999.999950 vs -999999999999999.999949."
        )
        widest = _widest_reason(50, rules, fourth)
        assert entries[49]["ranking_reason"] == widest
    assert 1500 < len(widest) <= 2000
    assert max(len(e["ranking_reason"]) for e in entries) <= 2000
    assert len(result["summary"]) <= 1500
    assert result["summary"].startswith(
        "500 candidate record(s) screened: 0 set aside by the practice focus, 0 by "
        f"exclusion rules (0 of them on condition attributes); 500 eligible, ordered "
        f"by {PRIORITY_NAMES[0]} (higher first), then {PRIORITY_NAMES[1]} (higher "
        f"first), then {PRIORITY_NAMES[2]} (higher first), and 17 more; 50 shortlisted"
    )


def test_summary_counts_and_ordering_phrase(skill):
    candidates = [
        _candidate("c0", segment="far"),
        _candidate("c1", sector="far"),
        _candidate("c2", (("score", "1"),)),
        _candidate("c3", (("score", "9"),)),
        _candidate("c4", (("score", "8"),)),
        _candidate("c5", (("score", "7"),)),
        _candidate("c6", (("score", "6"),)),
    ]
    rules = [
        _rule("floor", "score", "below_threshold", "2"),
        _rule("cap", "score", "above_threshold", "8.5"),
    ]
    result = _completed(
        skill, _request(candidates, rules=rules, size=2, condition=["score"])
    )
    assert result["summary"] == (
        "7 candidate record(s) screened: 2 set aside by the practice focus, 2 by "
        "exclusion rules (2 of them on condition attributes); 3 eligible, ordered by "
        "score (higher first); 2 shortlisted and awaiting practitioner approval. "
        + CLOSING
    )


def _completed_outputs(skill):
    outputs = [_run(skill, _params(name)) for name in COMPLETED_FIXTURES]
    outputs.append(_completed(skill, _request(_scored("7", "7", "5"))))
    for case in CONDITION_CASES:
        condition, numbers, texts = case.values[:3]
        params = _request(
            [_candidate("a0", numbers, texts, kind="asset")], condition=condition
        )
        outputs.append(_completed(skill, params))
    return outputs


def test_no_output_text_claims_an_inspection(skill):
    for result in _completed_outputs(skill):
        assert result["summary"].endswith(" " + CLOSING)
        texts = [result["summary"][: -len(CLOSING)]]
        texts += [entry["ranking_reason"] for entry in result["shortlist"]]
        for text in texts:
            assert re.search(r"inspect", text, re.IGNORECASE) is None, text
            assert re.search(r"\b(verified|guarantee|physical)", text) is None, text


def test_approval_and_inspection_markers_are_constant(skill):
    for result in _completed_outputs(skill):
        assert result["approval_status"] == "awaiting_practitioner_approval"
        assert result["inspection_scope"] == "records_only"
        assert list(result) == list(OUTPUT_KEYS)
        for entry in result["shortlist"]:
            assert list(entry) == ENTRY_KEYS
    for name in REFERENCE_FIXTURES[3:]:
        assert "approval_status" not in _run(skill, _params(name))


def test_description_first_sentence_states_records_only_condition(manifest):
    first = manifest["description"].split(". ")[0]
    assert "condition evaluated from recorded attributes only" in first
    assert "no inspection" in first
    assert "awaits a practitioner's approval" in first


# --------------------------------------------------------------------------
# Bundle files, manifest, card and loader
# --------------------------------------------------------------------------

EXPECTED_TOP_FILES = {
    "__init__.py",
    "skill.py",
    "test_skill.py",
    "manifest.yaml",
    "instructions.md",
    "card.json",
}
EXPECTED_SCHEMA_FILES = {"request.schema.json", "output.schema.json"}
EXPECTED_FIXTURE_FILES = (
    {f"{name}_params.json" for name in REFERENCE_FIXTURES}
    | {f"expected_{name}.json" for name in REFERENCE_FIXTURES}
    | {"card_ui_samples.json"}
)


def _listing(root):
    names = set()
    for folder, dirs, files in os.walk(root):
        dirs[:] = [name for name in dirs if name != "__pycache__"]
        for name in files:
            if name != ".DS_Store":
                names.add(os.path.relpath(os.path.join(folder, name), root))
    return names


def test_bundle_holds_exactly_the_standard_files():
    everything = _listing(BUNDLE_DIR)
    assert everything == (
        EXPECTED_TOP_FILES
        | {os.path.join("schemas", name) for name in EXPECTED_SCHEMA_FILES}
        | {os.path.join("fixtures", name) for name in EXPECTED_FIXTURE_FILES}
    )
    python_files = {name for name in everything if name.endswith(".py")}
    assert python_files == {"__init__.py", "skill.py", "test_skill.py"}
    assert os.path.isfile(os.path.join(BUNDLE_DIR, "..", "__init__.py"))


def test_manifest_declares_the_standard_fields(manifest):
    assert manifest["name"] == REGISTRY_ID
    assert manifest["version"] == "0.1.0"
    assert manifest["category"] == "finance"
    assert manifest["trust_tier"] == "L0"
    assert manifest["issuer"] == ISSUER
    assert manifest["norm_version"] == NORM_VERSION
    assert manifest["economic_effect"] == ECONOMIC_EFFECT
    assert "env_vars" not in manifest
    assert "requirements" not in manifest
    assert "output" not in manifest
    assert tuple(manifest["outputs"]) == OUTPUT_KEYS
    provenance = manifest["provenance"]
    assert set(provenance) == {"anchor", "content_sha256", "authored_on"}
    assert provenance["anchor"] == "repository"
    assert re.fullmatch(r"[0-9a-f]{64}", provenance["content_sha256"], re.ASCII)
    assert re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", provenance["authored_on"])
    assert isinstance(manifest["description"], str) and manifest["description"]
    short = manifest["short_description"]
    # The catalog index shows the first sentence: it must end only at the end.
    assert short.endswith(".")
    assert re.search(r"[.!?]\s", short) is None


def test_manifest_constitution_lists_two_to_five_rules(manifest):
    lines = [line for line in manifest["constitution"].split("\n") if line]
    assert 2 <= len(lines) <= 5
    for number, line in enumerate(lines, 1):
        assert re.fullmatch(rf"{number}\. \S.*", line), line


def test_manifest_origin_is_ao_standard(manifest):
    assert manifest["origin"] == "ao_standard"
    assert manifest["issuer"]["org"] == "AO"


def test_manifest_serves_exactly_the_claimed_dwas(manifest):
    assert manifest["serves_dwa"] == SERVED_DWAS


def test_in_code_manifest_matches_manifest_yaml(skill, manifest):
    assert skill.manifest == {
        "name": manifest["name"],
        "version": manifest["version"],
        "parameters": manifest["parameters"],
    }


def test_manifest_parameters_take_the_flat_form(manifest):
    parameters = manifest["parameters"]
    assert parameters["type"] == "object"
    assert tuple(parameters["properties"]) == PARAMETER_NAMES
    assert parameters["required"] == REQUIRED_PARAMETERS
    assert parameters["additionalProperties"] is False
    for name, prop in parameters["properties"].items():
        assert set(prop) == {"type", "description"}, name
        assert isinstance(prop["type"], str) and prop["description"], name


def test_every_params_fixture_passes_parameter_validation(skill):
    for name in REFERENCE_FIXTURES:
        assert skill.validate_params(_params(name)) is True, name
    context = SkillContext(skill=REGISTRY_ID)
    for name in REFERENCE_FIXTURES:
        assert context.execute(REGISTRY_ID, _params(name)) == _expected(name), name


def test_card_matches_manifest_and_fixture_outputs(card, manifest):
    assert card["name"] == CARD_TITLE
    assert card["description"] == manifest["short_description"]
    assert card["issuer"] == manifest["issuer"]
    ui_schema = card["ui_schema"]
    assert ui_schema["type"] == "card"
    samples = [_expected(name) for name in COMPLETED_FIXTURES]
    for field in ui_schema["fields"]:
        assert field["label"], field
        assert all(_resolves(sample, field["key"]) for sample in samples), field


def test_card_fixture_equals_the_output_of_its_params_fixture(skill):
    sample = _load_json(FIXTURES_DIR, "card_ui_samples.json")
    assert sample == _run(skill, _params(CARD_FIXTURE))
    assert sample == _expected(CARD_FIXTURE)


def test_skill_loader_loads_the_bundle():
    bundle = SkillLoader.load_skill(REGISTRY_ID)
    assert bundle["manifest"]["name"] == REGISTRY_ID
    assert bundle["class"].__name__ == CLASS_NAME
    assert REGISTRY_ID in bundle["instructions"]
    assert bundle["card"]["issuer"]["email"] == bundle["manifest"]["issuer"]["email"]
    result = bundle["class"]().execute(_companies_two_key_ordering())
    assert result == _expected("companies_two_key_ordering")


def test_every_fixture_matches_the_documentation_schemas():
    for name in REFERENCE_FIXTURES:
        OUTPUT_VALIDATOR.validate(_expected(name))
        valid_request = REQUEST_VALIDATOR.is_valid(_params(name))
        is_invalid_request = _expected(name)["status"] == "error" and (
            _expected(name)["error"]["code"] == "INVALID_REQUEST"
        )
        assert valid_request is not is_invalid_request, name


@pytest.mark.parametrize("name", REFERENCE_FIXTURES)
def test_fixtures_repeat_byte_identically(skill, name):
    params = _params(name)
    first = _canonical(_run(skill, params))
    second = _canonical(_run(skill, copy.deepcopy(params)))
    assert first == second == _canonical(_expected(name))


# --------------------------------------------------------------------------
# Source rules that the repository guard does not check
# --------------------------------------------------------------------------

RUNTIME_IMPORTS = {"re", "decimal", "typing", "skill_assay.core.base_skill"}
DECIMAL_CONTEXT_NAMES = {
    "getcontext",
    "setcontext",
    "localcontext",
    "DefaultContext",
    "BasicContext",
    "ExtendedContext",
}
UNICODE_TEXT_METHODS = {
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
    "isdecimal",
    "splitlines",
}
WHITESPACE_METHODS = {"split", "strip", "lstrip", "rstrip"}
RE_FUNCTIONS = {
    "compile",
    "search",
    "match",
    "fullmatch",
    "split",
    "findall",
    "finditer",
    "sub",
    "subn",
}
FORBIDDEN_TEXT_NAMES = (
    DECIMAL_CONTEXT_NAMES | UNICODE_TEXT_METHODS | {"fromisoformat", "unicodedata"}
)


def _carries_re_ascii(node):
    return any(
        isinstance(item, ast.Attribute)
        and item.attr == "ASCII"
        and isinstance(item.value, ast.Name)
        and item.value.id == "re"
        for item in ast.walk(node)
    )


def _source_findings(tree):
    """Findings of the number and text rules in one parsed runtime module."""
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, float):
            found.append("float constant")
        elif isinstance(node, ast.Name):
            if node.id == "float" or node.id in FORBIDDEN_TEXT_NAMES:
                found.append(node.id)
        elif isinstance(node, ast.Attribute):
            if node.attr in FORBIDDEN_TEXT_NAMES:
                found.append(node.attr)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name not in RUNTIME_IMPORTS:
                    found.append(f"import {alias.name}")
        elif isinstance(node, ast.ImportFrom):
            if node.level or node.module not in RUNTIME_IMPORTS:
                found.append(f"import {node.module}")
            for alias in node.names:
                if node.module == "re" or alias.name in FORBIDDEN_TEXT_NAMES:
                    found.append(f"from {node.module} import {alias.name}")
        elif isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name) and func.id in ("hash", "id"):
                found.append(func.id)
            if not isinstance(func, ast.Attribute):
                continue
            if func.attr in WHITESPACE_METHODS and not node.args and not node.keywords:
                found.append(f"{func.attr}() without an argument")
            is_re = isinstance(func.value, ast.Name) and func.value.id == "re"
            arguments = [*node.args, *(keyword.value for keyword in node.keywords)]
            if is_re and func.attr in RE_FUNCTIONS:
                if not any(_carries_re_ascii(argument) for argument in arguments):
                    found.append(f"re.{func.attr} without re.ASCII")
    return found


FLAGGED_SNIPPETS = (
    "x = 0.5",
    "y = float(text)",
    "import unicodedata",
    "import hashlib",
    "from decimal import getcontext",
    "decimal.localcontext()",
    "context = decimal.DefaultContext",
    "day = date.fromisoformat(text)",
    "re.compile('[a-z]')",
    "re.fullmatch('[a-z]', text)",
    "from re import fullmatch",
    "parts = text.split()",
    "text = text.strip()",
    "lines = text.splitlines()",
    "low = text.lower()",
    "ok = text.isdigit()",
    "ok = text.isdecimal()",
    "key = hash(text)",
)
ALLOWED_SNIPPETS = (
    "from decimal import Context, Decimal",
    "pattern = re.compile('[a-z]', re.ASCII)",
    "ok = re.fullmatch('[a-z]', text, flags=re.ASCII)",
    "parts = text.split('\\n')",
    "key = value.copy_negate()",
)


def test_runtime_source_follows_the_text_and_number_rules():
    runtime = sorted(
        name
        for name in _listing(BUNDLE_DIR)
        if name.endswith(".py") and name != "test_skill.py"
    )
    assert runtime == ["__init__.py", "skill.py"]
    for name in runtime:
        with open(os.path.join(BUNDLE_DIR, name), "r", encoding="utf-8") as handle:
            tree = ast.parse(handle.read(), name)
        assert _source_findings(tree) == [], name
    for snippet in FLAGGED_SNIPPETS:
        assert _source_findings(ast.parse(snippet)) != [], snippet
    for snippet in ALLOWED_SNIPPETS:
        assert _source_findings(ast.parse(snippet)) == [], snippet


# --------------------------------------------------------------------------
# Error details and the fault registry
# --------------------------------------------------------------------------


def _marked():
    """A request that carries the marker in every text, label and name."""
    numbers = ((MARKER, "5"), ("score", "4"))
    texts = ((MARKER + "_t", MARKER),)
    params = _request(
        [
            _candidate(MARKER + "0", numbers, texts, segment=MARKER, sector=MARKER),
            _candidate(MARKER + "1", numbers, texts, segment=MARKER, sector=MARKER),
        ],
        priorities=[(MARKER, "higher_first")],
        rules=[_rule(MARKER, MARKER + "_t", "in_list", [MARKER + "x"])],
    )
    params["practice_criteria"] = {
        "allowed_segments": [MARKER],
        "allowed_sectors": [MARKER],
        "condition_attributes": [MARKER],
    }
    return params


def _echo(case_id, code, *changes):
    return pytest.param(list(changes), code, id=case_id)


MARKED_CAND = ("candidates", 1)
# fmt: off
ECHO_CASES = [
    _echo("unknown_key", "INVALID_REQUEST", (MARKED_CAND + (MARKER,), 1)),
    _echo("unknown_top_level_key", "INVALID_REQUEST", ((MARKER,), 1)),
    _echo("control_character", "INVALID_REQUEST", (MARKED_CAND + ("segment",), MARKER + "\t")),
    _echo("bad_decimal", "INVALID_REQUEST",
          (MARKED_CAND + ("financial_attributes", 0, "value"), MARKER)),
    _echo("repeated_label", "DUPLICATE_IDENTIFIER", (MARKED_CAND + ("candidate_label",), MARKER + "0")),
    _echo("repeated_segment", "DUPLICATE_IDENTIFIER",
          (("practice_criteria", "allowed_segments"), [MARKER, MARKER])),
    _echo("attribute_missing", "ATTRIBUTE_MISSING", (("exclusion_rules", 0, "attribute"), MARKER + "_q")),
    _echo("rule_type", "RULE_TYPE_MISMATCH", (("exclusion_rules", 0, "condition"), "in_list"),
          (("exclusion_rules", 0, "attribute"), MARKER)),
    _echo("ordering", "ORDERING_UNJUSTIFIED", (("ranking_priorities",), DROP)),
    _echo("tie", "TIE_AT_CUTOFF", (("shortlist_size",), 1)),
]
# fmt: on


@pytest.mark.parametrize("changes,code", ECHO_CASES)
def test_error_details_never_echo_input_text(skill, changes, code):
    assert _run(skill, _marked())["status"] == "completed"
    result = _run(skill, _changed(_marked(), *changes))
    assert result["status"] == "error"
    assert result["error"]["code"] == code
    assert MARKER not in _canonical(result)


def test_unexpected_fault_returns_internal_error(skill, skill_module, monkeypatch):
    def fault(*args):
        raise RuntimeError("synthetic fault " + MARKER)

    monkeypatch.setattr(skill_module, "_summary", fault)
    assert _run(skill, _companies_two_key_ordering()) == {
        "status": "error",
        "error": {
            "code": "INTERNAL_ERROR",
            "detail": {"reason": "internal_error", "exception": "RuntimeError"},
        },
    }

    def interrupt(*args):
        raise KeyboardInterrupt()

    monkeypatch.setattr(skill_module, "_summary", interrupt)
    with pytest.raises(KeyboardInterrupt):
        skill.execute(_companies_two_key_ordering())


# --------------------------------------------------------------------------
# Public texts
# --------------------------------------------------------------------------


@pytest.fixture(scope="module")
def texts(skill_module, manifest):
    """The bundle's texts by name, each run of whitespace as one space."""
    with open(os.path.join(BUNDLE_DIR, "instructions.md"), "r", encoding="utf-8") as f:
        instructions = f.read()
    request = _load_json(SCHEMAS_DIR, "request.schema.json")
    criteria = request["properties"]["practice_criteria"]["properties"]
    size = manifest["parameters"]["properties"]["shortlist_size"]
    in_code = skill_module.PARAMETERS["properties"]
    envelope = _load_json(SCHEMAS_DIR, "output.schema.json")["$defs"]["error"]
    detail = envelope["properties"]["error"]["properties"]["detail"]
    found = {
        "instructions": instructions,
        "manifest": manifest["description"],
        "manifest_size": size["description"],
        "manifest_status": manifest["outputs"]["status"]["description"],
        "manifest_shortlist": manifest["outputs"]["shortlist"]["description"],
        "request_schema": request["description"],
        "schema_text": request["$defs"]["text"]["description"],
        "schema_condition": criteria["condition_attributes"]["description"],
        "in_code_size": in_code["shortlist_size"]["description"],
        "schema_size": request["properties"]["shortlist_size"]["description"],
        "schema_detail": detail["description"],
        "closing_count": skill_module._closing_count.__doc__,
    }
    return {name: " ".join(text.split()) for name, text in found.items()}


def _text(case_id, names, sentence, *other_words):
    """The texts that state a sentence or clause, and words that state another."""
    return pytest.param(names, sentence, other_words, id=case_id)


# fmt: off
TEXT_CASES = [
    _text("repeats_in_the_request_schema", ("request_schema",),
          "Rules checked later return their own codes, listed in the bundle's instructions.md. The first of them "
          "is DUPLICATE_IDENTIFIER, for the repeats that check 2 of instructions.md lists.",
          "Repeated labels, rule ids"),
    _text("scope_of_each_repeat", ("instructions",),
          "2. **Repeats** (`DUPLICATE_IDENTIFIER`), each compared only within its own list or the scope in "
          "parentheses: allowed segments, allowed sectors, condition attributes, then rule by rule its id (among "
          "the rule ids) and its values (within that rule), then candidate by candidate its label (among the "
          "labels) and its attribute names (within that candidate, across both lists), then the priority "
          "attributes.",
          "(`DUPLICATE_IDENTIFIER`): allowed segments"),
    _text("condition_attributes_in_the_request_schema", ("schema_condition",),
          "The attributes that record an asset's condition. A rule on one of them is a condition rule. "
          "condition_values holds every one an asset carries; the asset's reason shows at most five of those, a "
          "text over 40 characters only as (text on record), or says that its condition was not assessed.",
          "an asset's reason reports them"),
    _text("shortlist_size", ("manifest_size", "in_code_size"),
          "Required. The largest number of eligible candidates to shortlist, a JSON integer written "
          "without a fraction or an exponent, from 1 to 50; fewer are shortlisted when fewer are eligible.",
          "The shortlist length", "to shortlist, 1 to 50;"),
    _text("shortlist_size_is_a_json_integer",
          ("instructions", "schema_size", "manifest_size", "in_code_size"),
          "JSON integer written without a fraction or an exponent, from 1 to 50",
          "JSON integer from 1 to 50"),
    _text("what_the_summary_counts", ("manifest",),
          "Each shortlisted candidate carries a placement reason written from fixed sentence templates, and a "
          "summary counts the candidates screened, set aside, eligible and shortlisted.",
          "counts every outcome"),
    _text("what_the_data_fields_hold", ("instructions",),
          "The direction of a priority after the third is only in the request. The data fields hold in full every "
          "value and label that the sentences shorten:",
          "hold everything"),
    _text("where_a_list_ends_with_a_count", ("instructions",),
          "In the ordering sentence, the `Tied with` sentence and the summary's ordering phrase, a list of more "
          "than three names, values or labels shows the first three and then `and <m> more`, after a comma, as "
          "the last item:",
          "A list of more than three", "ordering phrase ends the same way"),
    _text("when_the_deciding_comparison_is_null", ("manifest_shortlist",),
          "The first shortlist_size eligible candidates in order, each with its label, kind, segment, sector, "
          "rank, ranking_reason, ranking_values, deciding_comparison (null for the only eligible candidate, a "
          "tied one or the lowest-placed one), tied_with and condition_values (empty for a company).",
          "deciding_comparison, tied_with"),
    _text("list_ending_in_the_function_docstring", ("closing_count",),
          'The items; past three, the first three, then "and <m> more" as one more item.',
          "The first three items"),
    _text("first_checks_of_a_call", ("instructions",),
          "- checks the request form, then the repeats (checks 1 and 2 below);",
          "no identifier repeats"),
    _text("status_values_in_the_manifest", ("manifest_status",),
          "completed for a screened shortlist; error for a contract violation (a code from the error registry) or "
          "an internal fault (INTERNAL_ERROR), with error.code and error.detail.",
          "error for a contract violation, with"),
    _text("internal_fault_detail_in_the_output_schema", ("schema_detail",),
          "For INTERNAL_ERROR, detail gives the reason and the exception class name.",
          "when they apply. It never repeats"),
    _text("characters_a_text_may_hold", ("instructions",),
          "A text holds no control character (U+0000 to U+001F and U+007F to U+009F, so no line feed and no "
          "carriage return) and no lone surrogate. Other characters, such as the no-break space and the line and "
          "paragraph separators U+2028 and U+2029, are ordinary content.",
          "line breaks included", "U+001F, U+007F", "or the line separator U+2028"),
    _text("characters_a_text_may_hold_in_the_request_schema", ("schema_text",),
          "No control character (U+0000 to U+001F and U+007F to U+009F, so no line feed and no carriage return) "
          "and no lone surrogate. Other characters, such as the no-break space and the line and paragraph "
          "separators U+2028 and U+2029, are ordinary content.",
          "line breaks included", "U+001F, U+007F", "or the line separator U+2028"),
    _text("index_base_and_presence", ("instructions",),
          "`candidate_index` is the 0-based position in the request's `candidates` of the candidate a rule or "
          "priority check failed on (`ATTRIBUTE_MISSING`, `RULE_TYPE_MISMATCH`), or, for `TIE_AT_CUTOFF`, of the "
          "first candidate beyond the cut. `rule_index` is the 0-based position in `exclusion_rules` of the rule, "
          "and comes only with a rule's checks. Every other error carries neither index: a fault in a candidate's "
          "form or a repeated label names the candidate in `field` only.",
          "is the position in `candidates`", "`rule_index` comes with the rule checks"),
    _text("index_base_and_presence_in_the_output_schema", ("schema_detail",),
          "A fixed reason; the field path when one applies; candidate_index, a 0-based position in candidates, "
          "only with ATTRIBUTE_MISSING, RULE_TYPE_MISMATCH and TIE_AT_CUTOFF; and rule_index, a 0-based position "
          "in exclusion_rules, only with a rule's checks, as the bundle's instructions.md states them.",
          "candidate or rule index when they apply"),
]
# fmt: on


@pytest.mark.parametrize("names,sentence,other_words", TEXT_CASES)
def test_public_texts_state_what_the_skill_does(texts, names, sentence, other_words):
    assert other_words
    for name in names:
        assert sentence in texts[name], name
        assert [words for words in other_words if words in texts[name]] == [], name
