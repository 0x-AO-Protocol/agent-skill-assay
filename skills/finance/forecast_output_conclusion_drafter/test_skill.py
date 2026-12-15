"""Bundle tests for finance/forecast_output_conclusion_drafter.

Every test is offline. The reference fixtures under fixtures/ are synthetic.
Expected statements, notes and warnings are written out here from the
published templates, not read from the skill. The tests read files inside
this bundle only.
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
REGISTRY_ID = "finance/forecast_output_conclusion_drafter"
CARD_TITLE = "Forecast Output Conclusion Drafter"
CLASS_NAME = "ForecastOutputConclusionDrafterSkill"

# Expected manifest values, held here so that the test reads no other bundle.
NORM_VERSION = "norms-1.0.0"
SERVED_DWAS = {"onet_release": "31.0", "ids": ["4.A.2.a.4.k.4"]}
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
    "action",
    "model_run",
    "outputs",
    "assumptions",
    "sensitivities",
    "options",
    "draft",
)
REQUIRED_PARAMETERS = ["action", "model_run", "outputs", "assumptions"]
OUTPUT_KEYS = (
    "status",
    "review_status",
    "scope",
    "draft_source",
    "summary",
    "conclusions",
    "slots",
    "rules",
    "warnings",
)
DRAFT_KEYS = (
    "statement",
    "cited_outputs",
    "cited_assumptions",
    "key_dependency_flag",
    "sensitivity_note",
)
REFERENCE_FIXTURES = (
    "template_draft_single_result",
    "three_period_trajectory",
    "scaffold",
    "caller_draft_accepted",
    "unknown_bracketed_id",
    "key_flag_missing",
    "unsupported_figure",
    "caveat_missing",
    "bound_on_wrong_side",
    "link_to_unknown_premise",
)
COMPLETED_FIXTURES = REFERENCE_FIXTURES[:4]
CARD_FIXTURE = "template_draft_single_result"
MARKER = "zqxmarker"
FULL_WIDTH, ARABIC_INDIC, DEVANAGARI = chr(0xFF12), chr(0x0663), chr(0x096B)
OTHER_DIGITS = [
    pytest.param(FULL_WIDTH, id="full_width"),
    pytest.param(ARABIC_INDIC, id="arabic_indic"),
    pytest.param(DEVANAGARI, id="devanagari"),
]
NBSP, LINE_SEPARATOR, NEL, SURROGATE = chr(0xA0), chr(0x2028), chr(0x85), chr(0xD800)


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
    return skill_module.ForecastOutputConclusionDrafterSkill()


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
    """(code, reason, field, conclusion_index) of an error."""
    assert result["status"] == "error", result
    detail = result["error"]["detail"]
    assert set(detail) <= {"reason", "field", "conclusion_index"}
    return (
        result["error"]["code"],
        detail["reason"],
        detail.get("field"),
        detail.get("conclusion_index"),
    )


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


def _p(action="draft"):
    """The example request with the given action."""
    return _changed(_params("template_draft_single_result"), (("action",), action))


def _caller_draft_accepted():
    return _params("caller_draft_accepted")


def _out(oid, value, metric="sales", unit="units", period="2027", bounds=None):
    item = {"output_id": oid, "metric": metric, "value": value, "unit": unit}
    item["period"] = period
    if bounds:
        item["lower_bound"], item["upper_bound"] = bounds
    return item


def _asm(aid, key=False, statement="Prices hold.", value=None):
    item = {"assumption_id": aid, "statement": statement, "is_key": key}
    if value is not None:
        item["value"] = value
    return item


def _link(oid, aid, effect="raises", note=None):
    item = {"output_id": oid, "assumption_id": aid, "effect": effect}
    if note is not None:
        item["note"] = note
    return item


def _request(outputs, assumptions, links=None, action="draft", **options):
    params = {
        "action": action,
        "model_run": {
            "run_label": "run_a",
            "scope": "business",
            "horizon": "next year",
        },
        "outputs": outputs,
        "assumptions": assumptions,
    }
    if links is not None:
        params["sensitivities"] = links
    if options:
        params["options"] = options
    return params


def _conc(statement, outputs, assumptions=(), flag=False, note=""):
    return dict(
        zip(DRAFT_KEYS, (statement, list(outputs), list(assumptions), flag, note))
    )


def _checked(params, conclusions, summary=""):
    result = _changed(params, (("action",), "check_draft"))
    result["draft"] = {"summary": summary, "conclusions": list(conclusions)}
    return result


def _draft_of(result):
    """A template draft, turned into a caller draft."""
    return {
        "summary": result["summary"],
        "conclusions": [{k: c[k] for k in DRAFT_KEYS} for c in result["conclusions"]],
    }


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


def test_example_template_draft_single_result(skill):
    result = _run(skill, _p())
    assert result == _expected("template_draft_single_result")
    # A link note that ends with a period closes its sentence.
    assert result["conclusions"][0]["sensitivity_note"].count("percent. Key") == 1


def test_example_three_period_trajectory(skill):
    result = _run(skill, _params("three_period_trajectory"))
    assert result == _expected("three_period_trajectory")
    assert "a change of 2.1 million currency units (21.0 percent)" in (
        result["conclusions"][0]["statement"]
    )


def test_example_scaffold(skill):
    assert _run(skill, _p("scaffold")) == _expected("scaffold")


def test_example_caller_draft_accepted(skill):
    result = _run(skill, _caller_draft_accepted())
    assert result == _expected("caller_draft_accepted")
    assert result["draft_source"] == "caller_draft"


@pytest.mark.parametrize(
    "name,code",
    [
        ("unknown_bracketed_id", "DRAFT_UNKNOWN_REFERENCE"),
        ("key_flag_missing", "DRAFT_KEY_FLAG_MISSING"),
        ("unsupported_figure", "DRAFT_UNSUPPORTED_FIGURE"),
        ("caveat_missing", "DRAFT_CAVEAT_MISSING"),
        ("bound_on_wrong_side", "OUTPUT_RANGE_INVALID"),
        ("link_to_unknown_premise", "UNKNOWN_REFERENCE"),
    ],
)
def test_example_error_cases(skill, name, code):
    result = _run(skill, _params(name))
    assert result == _expected(name)
    assert result["error"]["code"] == code


def test_invalid_example_fixtures_differ_from_their_base_as_described():
    accepted, first = _caller_draft_accepted(), ("draft", "conclusions", 0)
    statement = accepted["draft"]["conclusions"][0]["statement"]
    assert _params("unknown_bracketed_id") == _changed(
        accepted, (first + ("statement",), statement[:-1] + " [out_margin].")
    )
    assert _params("key_flag_missing") == _changed(
        accepted, (first + ("key_dependency_flag",), False)
    )
    assert _params("unsupported_figure") == _changed(
        accepted, (first + ("statement",), statement.replace("48,200", "52,000"))
    )
    assert _params("caveat_missing") == _changed(
        accepted, (first + ("sensitivity_note",), "Rests on list prices.")
    )
    assert _params("bound_on_wrong_side") == _changed(
        _p(), (("outputs", 0, "lower_bound"), "49000")
    )
    unknown = _link("out_unit_sales", "asm_rates")
    assert _params("link_to_unknown_premise") == _changed(
        _p(), (("sensitivities", 1), unknown)
    )
    assert _changed(accepted, (("action",), "draft"), (("draft",), DROP)) == _p()


# --------------------------------------------------------------------------
# Request checks (INVALID_REQUEST)
# --------------------------------------------------------------------------

RUN, OUT0, ASM0, LINK0 = (
    ("model_run",),
    ("outputs", 0),
    ("assumptions", 0),
    ("sensitivities", 0),
)
DRAFT, CONC0 = ("draft",), ("draft", "conclusions", 0)


def _case(case_id, changes, reason, field, base=None):
    return pytest.param(changes, reason, field, base, id=case_id)


def _many(count, prefix):
    return [f"{prefix}{index}" for index in range(count)]


# fmt: off
INVALID_REQUEST_CASES = [
    _case("request_not_an_object", [((), [])], "not_an_object", None),
    _case("unknown_top_level_key", [((MARKER,), 1)], "unknown_key", None),
    _case("action_missing", [(("action",), DROP)], "missing_field", "action"),
    _case("action_unknown", [(("action",), "write")], "invalid_value", "action"),
    _case("run_missing", [(RUN, DROP)], "missing_field", "model_run"),
    _case("run_not_an_object", [(RUN, "x")], "not_an_object", "model_run"),
    _case("run_unknown_key", [(RUN + (MARKER,), 1)], "unknown_key", "model_run"),
    _case("run_label_one_character", [(RUN + ("run_label",), "p")], "invalid_value", "model_run.run_label"),
    _case("run_label_65", [(RUN + ("run_label",), "r" * 65)], "invalid_value", "model_run.run_label"),
    _case("run_label_leading_digit", [(RUN + ("run_label",), "4q")], "invalid_value", "model_run.run_label"),
    _case("scope_unknown", [(RUN + ("scope",), "global")], "invalid_value", "model_run.scope"),
    _case("horizon_missing", [(RUN + ("horizon",), DROP)], "missing_field", "model_run.horizon"),
    _case("horizon_empty", [(RUN + ("horizon",), "")], "length_out_of_range", "model_run.horizon"),
    _case("horizon_81", [(RUN + ("horizon",), "h" * 81)], "length_out_of_range", "model_run.horizon"),
    _case("notes_1001", [(RUN + ("notes",), "n" * 1001)], "length_out_of_range", "model_run.notes"),
    _case("outputs_empty", [(("outputs",), [])], "count_out_of_range", "outputs"),
    _case("outputs_201", [(("outputs",), [_out(f"o{i:03d}", "1") for i in range(201)])],
          "count_out_of_range", "outputs"),
    _case("output_not_an_object", [(OUT0, "x")], "not_an_object", "outputs[0]"),
    _case("output_unknown_key", [(OUT0 + (MARKER,), 1)], "unknown_key", "outputs[0]"),
    _case("output_id_upper_case", [(OUT0 + ("output_id",), "Out_a")], "invalid_value",
          "outputs[0].output_id"),
    _case("output_id_33", [(OUT0 + ("output_id",), "o" * 33)], "invalid_value", "outputs[0].output_id"),
    _case("output_id_one_character", [(OUT0 + ("output_id",), "a")], "invalid_value", "outputs[0].output_id"),
    _case("metric_121", [(OUT0 + ("metric",), "m" * 121)], "length_out_of_range", "outputs[0].metric"),
    _case("metric_empty", [(OUT0 + ("metric",), "")], "length_out_of_range", "outputs[0].metric"),
    _case("unit_41", [(OUT0 + ("unit",), "u" * 41)], "length_out_of_range", "outputs[0].unit"),
    _case("unit_empty", [(OUT0 + ("unit",), "")], "length_out_of_range", "outputs[0].unit"),
    _case("period_empty", [(OUT0 + ("period",), "")], "length_out_of_range", "outputs[0].period"),
    _case("period_41", [(OUT0 + ("period",), "p" * 41)], "length_out_of_range", "outputs[0].period"),
    _case("value_missing", [(OUT0 + ("value",), DROP)], "missing_field", "outputs[0].value"),
    _case("bound_not_decimal", [(OUT0 + ("upper_bound",), "5e4")], "invalid_value",
          "outputs[0].upper_bound"),
    _case("assumptions_empty", [(("assumptions",), [])], "count_out_of_range", "assumptions"),
    _case("assumptions_51", [(("assumptions",), [_asm(f"a{i:02d}") for i in range(51)])],
          "count_out_of_range", "assumptions"),
    _case("premise_statement_empty", [(ASM0 + ("statement",), "")], "length_out_of_range",
          "assumptions[0].statement"),
    _case("premise_statement_401", [(ASM0 + ("statement",), "s" * 401)], "length_out_of_range",
          "assumptions[0].statement"),
    _case("premise_key_not_boolean", [(ASM0 + ("is_key",), "true")], "wrong_type", "assumptions[0].is_key"),
    _case("premise_value_81", [(ASM0 + ("value",), "v" * 81)], "length_out_of_range",
          "assumptions[0].value"),
    _case("links_not_a_list", [(("sensitivities",), {})], "wrong_type", "sensitivities"),
    _case("links_301", [(("sensitivities",), [_link("out_unit_sales", "asm_price_hold")] * 301)],
          "count_out_of_range", "sensitivities"),
    _case("link_effect_unknown", [(LINK0 + ("effect",), "flat")], "invalid_value", "sensitivities[0].effect"),
    _case("link_id_bad", [(LINK0 + ("assumption_id",), "1x")], "invalid_value",
          "sensitivities[0].assumption_id"),
    _case("link_note_301", [(LINK0 + ("note",), "n" * 301)], "length_out_of_range", "sensitivities[0].note"),
    _case("options_not_an_object", [(("options",), [])], "not_an_object", "options"),
    _case("options_unknown_key", [(("options", MARKER), 1)], "unknown_key", "options"),
    _case("summary_option_not_boolean", [(("options", "include_summary"), 1)], "wrong_type",
          "options.include_summary"),
    _case("max_conclusions_21", [(("options", "max_conclusions"), 21)], "invalid_value",
          "options.max_conclusions"),
    _case("max_conclusions_0", [(("options", "max_conclusions"), 0)], "invalid_value",
          "options.max_conclusions"),
    _case("max_conclusions_boolean", [(("options", "max_conclusions"), True)], "wrong_type",
          "options.max_conclusions"),
    _case("draft_with_another_action", [(DRAFT, {"summary": "", "conclusions": []})], "field_not_allowed",
          "draft"),
    _case("draft_missing", [(DRAFT, DROP)], "missing_field", "draft", "check"),
    _case("draft_not_an_object", [(DRAFT, [])], "not_an_object", "draft", "check"),
    _case("draft_unknown_key", [(DRAFT + (MARKER,), 1)], "unknown_key", "draft", "check"),
    _case("summary_missing", [(DRAFT + ("summary",), DROP)], "missing_field", "draft.summary", "check"),
    _case("summary_2001", [(DRAFT + ("summary",), "s" * 2001)], "length_out_of_range", "draft.summary",
          "check"),
    _case("conclusions_empty", [(DRAFT + ("conclusions",), [])], "count_out_of_range", "draft.conclusions",
          "check"),
    _case("conclusions_21", [(DRAFT + ("conclusions",), [_conc("s", ["out_unit_sales"])] * 21)],
          "count_out_of_range", "draft.conclusions", "check"),
    _case("conclusion_unknown_key", [(CONC0 + (MARKER,), 1)], "unknown_key", "draft.conclusions[0]",
          "check"),
    _case("statement_empty", [(CONC0 + ("statement",), "")], "length_out_of_range",
          "draft.conclusions[0].statement", "check"),
    _case("statement_6001", [(CONC0 + ("statement",), "s" * 6001)], "length_out_of_range",
          "draft.conclusions[0].statement", "check"),
    _case("note_6001", [(CONC0 + ("sensitivity_note",), "s" * 6001)], "length_out_of_range",
          "draft.conclusions[0].sensitivity_note", "check"),
    _case("cited_outputs_empty", [(CONC0 + ("cited_outputs",), [])], "count_out_of_range",
          "draft.conclusions[0].cited_outputs", "check"),
    _case("cited_outputs_201", [(CONC0 + ("cited_outputs",), _many(201, "o_"))], "count_out_of_range",
          "draft.conclusions[0].cited_outputs", "check"),
    _case("cited_output_bad_id", [(CONC0 + ("cited_outputs",), ["Out"])], "invalid_value",
          "draft.conclusions[0].cited_outputs[0]", "check"),
    _case("cited_output_repeated", [(CONC0 + ("cited_outputs",), ["out_unit_sales"] * 2)],
          "duplicate_entry", "draft.conclusions[0].cited_outputs[1]", "check"),
    _case("cited_premise_repeated", [(CONC0 + ("cited_assumptions",), ["asm_price_hold"] * 2)],
          "duplicate_entry", "draft.conclusions[0].cited_assumptions[1]", "check"),
    _case("cited_premises_51", [(CONC0 + ("cited_assumptions",), _many(51, "a_"))], "count_out_of_range",
          "draft.conclusions[0].cited_assumptions", "check"),
    _case("flag_not_boolean", [(CONC0 + ("key_dependency_flag",), 1)], "wrong_type",
          "draft.conclusions[0].key_dependency_flag", "check"),
]
# fmt: on


@pytest.mark.parametrize("changes,reason,field,base", INVALID_REQUEST_CASES)
def test_invalid_request_cases(skill, changes, reason, field, base):
    params = _changed(_caller_draft_accepted() if base else _p(), *changes)
    assert _error(_run(skill, params)) == ("INVALID_REQUEST", reason, field, None)


TEXT_FIELDS = [
    pytest.param(RUN + ("horizon",), id="horizon"),
    pytest.param(RUN + ("notes",), id="notes"),
    pytest.param(OUT0 + ("metric",), id="metric"),
    pytest.param(OUT0 + ("unit",), id="unit"),
    pytest.param(OUT0 + ("period",), id="period"),
    pytest.param(ASM0 + ("statement",), id="premise_statement"),
    pytest.param(ASM0 + ("value",), id="premise_value"),
    pytest.param(LINK0 + ("note",), id="link_note"),
    pytest.param(DRAFT + ("summary",), id="summary"),
    pytest.param(CONC0 + ("statement",), id="statement"),
    pytest.param(CONC0 + ("sensitivity_note",), id="sensitivity_note"),
]


def _dotted(path):
    return "".join(
        f"[{part}]" if isinstance(part, int) else f".{part}" for part in path
    ).lstrip(".")


@pytest.mark.parametrize("path", TEXT_FIELDS)
@pytest.mark.parametrize(
    "character",
    [
        pytest.param("\t", id="tab"),
        pytest.param("\n", id="line_feed"),
        pytest.param("\r", id="carriage_return"),
        pytest.param(NEL, id="next_line"),
        pytest.param(SURROGATE, id="lone_surrogate"),
    ],
)
def test_control_characters_and_lone_surrogates_in_text_are_rejected(
    skill, path, character
):
    params = _changed(
        _caller_draft_accepted(), (RUN + ("notes",), "n"), (ASM0 + ("value",), "v")
    )
    params = _changed(params, (path, "ab" + character))
    result = _run(skill, params)
    assert _error(result) == ("INVALID_REQUEST", "invalid_value", _dotted(path), None)
    _canonical(result).encode("utf-8")


# A lone surrogate in a field with a pattern fails that field's pattern.
@pytest.mark.parametrize(
    "path",
    [
        RUN + ("run_label",),
        RUN + ("scope",),
        OUT0 + ("output_id",),
        OUT0 + ("value",),
        OUT0 + ("lower_bound",),
        ASM0 + ("assumption_id",),
        LINK0 + ("output_id",),
        LINK0 + ("effect",),
        ("action",),
        CONC0 + ("cited_outputs", 0),
        CONC0 + ("cited_assumptions", 0),
    ],
    ids=_dotted,
)
def test_lone_surrogate_is_rejected_by_the_check_of_its_field(skill, path):
    params = _changed(_caller_draft_accepted(), (path, "ab" + SURROGATE))
    assert _error(_run(skill, params)) == (
        "INVALID_REQUEST",
        "invalid_value",
        _dotted(path),
        None,
    )


@pytest.mark.parametrize(
    "character", [NBSP, LINE_SEPARATOR], ids=["nbsp", "line_separator"]
)
def test_other_spaces_and_separators_are_ordinary_content(skill, character):
    metric = "unit" + character + "sales"
    result = _completed(skill, _changed(_p(), (OUT0 + ("metric",), metric)))
    assert "unit sales is projected" not in result["conclusions"][0]["statement"]
    assert f", {metric} is projected at 48200" in result["conclusions"][0]["statement"]


COPIED_FIELDS = [
    pytest.param(RUN + ("horizon",), id="horizon"),
    pytest.param(OUT0 + ("metric",), id="metric"),
    pytest.param(OUT0 + ("unit",), id="unit"),
    pytest.param(OUT0 + ("period",), id="period"),
    pytest.param(LINK0 + ("note",), id="link_note"),
]


@pytest.mark.parametrize("path", COPIED_FIELDS)
@pytest.mark.parametrize("character", OTHER_DIGITS + ["[", "]"])
def test_template_copied_text_rejects_other_decimal_digits_and_brackets(
    skill, path, character
):
    params = _changed(_p(), (path, "q" + character + " x"))
    assert _error(_run(skill, params)) == (
        "INVALID_REQUEST",
        "invalid_value",
        _dotted(path),
        None,
    )


@pytest.mark.parametrize(
    "text,reason",
    [
        pytest.param("[" + "m" * 120, "length_out_of_range", id="bracket"),
        pytest.param(FULL_WIDTH + "m" * 120, "length_out_of_range", id="other_digit"),
        pytest.param("\t" + "m" * 120, "invalid_value", id="control_character"),
    ],
)
def test_order_of_the_checks_on_an_over_long_copied_text(skill, text, reason):
    result = _run(skill, _changed(_p(), (OUT0 + ("metric",), text)))
    assert _error(result) == ("INVALID_REQUEST", reason, "outputs[0].metric", None)


@pytest.mark.parametrize(
    "value,reason",
    [
        pytest.param(ARABIC_INDIC, "invalid_value", id="arabic_indic_digit"),
        pytest.param("4" + FULL_WIDTH, "invalid_value", id="full_width_digit"),
        pytest.param("1,000", "invalid_value", id="comma"),
        pytest.param(" 3", "invalid_value", id="leading_space"),
        pytest.param("+3", "invalid_value", id="plus_sign"),
        pytest.param("1e3", "invalid_value", id="exponent"),
        pytest.param("NaN", "invalid_value", id="not_a_number"),
        pytest.param("3.", "invalid_value", id="trailing_point"),
        pytest.param("03", "invalid_value", id="leading_zero"),
        pytest.param("1.1234567", "invalid_value", id="seven_decimals"),
        pytest.param("1" * 16, "invalid_value", id="sixteen_digits"),
        pytest.param(48200, "wrong_type", id="json_integer"),
        pytest.param(48200.5, "wrong_type", id="json_binary_float"),
        pytest.param(True, "wrong_type", id="json_boolean"),
    ],
)
def test_decimal_strings_reject_non_ascii_digits_and_numbers(skill, value, reason):
    for key in ("value", "lower_bound"):
        params = _changed(_p(), (OUT0 + (key,), value))
        expected = ("INVALID_REQUEST", reason, f"outputs[0].{key}", None)
        assert _error(_run(skill, params)) == expected


# --------------------------------------------------------------------------
# Identifiers, links and ranges (codes 2 to 4)
# --------------------------------------------------------------------------

# fmt: off
LATER_INPUT_CASES = [
    _case("result_id_repeated", [(("outputs", 1), _out("out_unit_sales", "1"))],
          ("DUPLICATE_IDENTIFIER", "duplicate_entry"), "outputs[1].output_id"),
    _case("premise_id_repeated", [(("assumptions", 1, "assumption_id"), "asm_price_hold")],
          ("DUPLICATE_IDENTIFIER", "duplicate_entry"), "assumptions[1].assumption_id"),
    _case("premise_id_equal_to_a_result_id", [(("assumptions", 1, "assumption_id"), "out_unit_sales")],
          ("DUPLICATE_IDENTIFIER", "duplicate_entry"), "assumptions[1].assumption_id"),
    _case("link_pair_repeated", [(("sensitivities", 1), _link("out_unit_sales", "asm_price_hold", "mixed"))],
          ("DUPLICATE_IDENTIFIER", "duplicate_entry"), "sensitivities[1]"),
    _case("link_to_unknown_result", [(LINK0 + ("output_id",), "out_margin")],
          ("UNKNOWN_REFERENCE", "unknown_reference"), "sensitivities[0].output_id"),
    _case("link_to_unknown_premise", [(LINK0 + ("assumption_id",), "asm_rates")],
          ("UNKNOWN_REFERENCE", "unknown_reference"), "sensitivities[0].assumption_id"),
    _case("only_a_lower_bound", [(OUT0 + ("upper_bound",), DROP)],
          ("OUTPUT_RANGE_INVALID", "unpaired_bound"), "outputs[0].lower_bound"),
    _case("only_an_upper_bound", [(OUT0 + ("lower_bound",), DROP)],
          ("OUTPUT_RANGE_INVALID", "unpaired_bound"), "outputs[0].upper_bound"),
    _case("lower_bound_above_the_value", [(OUT0 + ("lower_bound",), "48200.000001")],
          ("OUTPUT_RANGE_INVALID", "bound_on_wrong_side"), "outputs[0].lower_bound"),
    _case("upper_bound_below_the_value", [(OUT0 + ("upper_bound",), "48199.99")],
          ("OUTPUT_RANGE_INVALID", "bound_on_wrong_side"), "outputs[0].upper_bound"),
]
# fmt: on


@pytest.mark.parametrize("changes,code_reason,field,base", LATER_INPUT_CASES)
def test_identifier_link_and_range_cases(skill, changes, code_reason, field, base):
    assert _error(_run(skill, _changed(_p(), *changes))) == code_reason + (field, None)


def test_bounds_equal_to_the_value_are_valid(skill):
    params = _changed(
        _p(), (OUT0 + ("lower_bound",), "48200"), (OUT0 + ("upper_bound",), "48200.0")
    )
    assert _run(skill, params)["status"] == "completed"


# --------------------------------------------------------------------------
# Draft checks (codes 5 to 10) and their order
# --------------------------------------------------------------------------

ACCEPTED_CONCLUSION = {
    "statement": "Near 48,200 units [out_unit_sales] if prices hold [asm_price_hold].",
    "cited_outputs": ["out_unit_sales"],
    "cited_assumptions": ["asm_price_hold"],
    "key_dependency_flag": True,
    "sensitivity_note": "Rests on [asm_price_hold].",
}


def _draft_case(case_id, conclusion_changes, code, reason, field, index=0, summary=""):
    return pytest.param(
        conclusion_changes, code, reason, field, index, summary, id=case_id
    )


# fmt: off
DRAFT_CHECK_CASES = [
    _draft_case("unknown_cited_result", {"cited_outputs": ["out_margin"]}, "DRAFT_UNKNOWN_REFERENCE",
                "unknown_id", "cited_outputs"),
    _draft_case("premise_cited_as_result", {"cited_outputs": ["asm_price_hold"]}, "DRAFT_UNKNOWN_REFERENCE",
                "premise_listed_as_result", "cited_outputs"),
    _draft_case("result_cited_as_premise", {"cited_assumptions": ["out_unit_sales"]},
                "DRAFT_UNKNOWN_REFERENCE", "result_listed_as_premise", "cited_assumptions"),
    _draft_case("unknown_bracket_in_note", {"sensitivity_note": "Rests on [asm_price_hold] [asm_rates]."},
                "DRAFT_UNKNOWN_REFERENCE", "unknown_id", "sensitivity_note"),
    _draft_case("empty_bracket", {"statement": ACCEPTED_CONCLUSION["statement"] + " []"},
                "DRAFT_UNKNOWN_REFERENCE", "unknown_id", "statement"),
    _draft_case("bracket_with_spaces", {"statement": ACCEPTED_CONCLUSION["statement"] + " [ asm_staffing ]"},
                "DRAFT_UNKNOWN_REFERENCE", "unknown_id", "statement"),
    _draft_case("unknown_bracket_in_summary", {}, "DRAFT_UNKNOWN_REFERENCE", "unknown_id",
                "summary", None, "See [c1]."),
    _draft_case("extra_supplied_bracket", {"statement": ACCEPTED_CONCLUSION["statement"] + " [asm_staffing]"},
                "DRAFT_CITATION_MISMATCH", "citation_mismatch", "statement"),
    _draft_case("missing_bracket", {"statement": "Near 48,200 units [out_unit_sales]."},
                "DRAFT_CITATION_MISMATCH", "citation_mismatch", "statement"),
    _draft_case("required_premise_not_cited", {"statement": "Near 48,200 units [out_unit_sales].",
                                               "cited_assumptions": []},
                "DRAFT_PREMISE_MISSING", "premise_missing", "cited_assumptions"),
    _draft_case("key_flag_false", {"key_dependency_flag": False}, "DRAFT_KEY_FLAG_MISSING",
                "key_flag_missing", "key_dependency_flag"),
    _draft_case("caveat_without_bracket", {"sensitivity_note": "Rests on asm_price_hold."},
                "DRAFT_CAVEAT_MISSING", "caveat_missing", "sensitivity_note"),
]
# fmt: on


@pytest.mark.parametrize("changes,code,reason,field,index,summary", DRAFT_CHECK_CASES)
def test_draft_check_cases(skill, changes, code, reason, field, index, summary):
    params = _checked(_p(), [dict(ACCEPTED_CONCLUSION, **changes)], summary)
    path = "draft.summary" if index is None else f"draft.conclusions[{index}].{field}"
    assert _error(_run(skill, params)) == (code, reason, path, index)


def test_draft_too_many_conclusions(skill):
    params = _checked(
        _changed(_p(), (("options", "max_conclusions"), 1)), [ACCEPTED_CONCLUSION] * 2
    )
    assert _error(_run(skill, params)) == (
        "DRAFT_TOO_MANY_CONCLUSIONS",
        "too_many_conclusions",
        "draft.conclusions",
        None,
    )


@pytest.mark.parametrize(
    "count,options,passes",
    [
        pytest.param(10, {}, True, id="ten_by_default"),
        pytest.param(11, {}, False, id="eleven_by_default"),
        pytest.param(11, {"max_conclusions": 11}, True, id="eleven_when_allowed"),
    ],
)
def test_number_of_conclusions_in_a_caller_draft(skill, count, options, passes):
    params = _changed(_p(), (("options",), options))
    result = _run(skill, _checked(params, [ACCEPTED_CONCLUSION] * count))
    if passes:
        assert result["status"] == "completed", result
        assert result["conclusions"] == [
            dict({"conclusion_id": f"c{number}"}, **ACCEPTED_CONCLUSION)
            for number in range(1, count + 1)
        ]
    else:
        assert _error(result) == (
            "DRAFT_TOO_MANY_CONCLUSIONS",
            "too_many_conclusions",
            "draft.conclusions",
            None,
        )


def _pair(case_id, params, code):
    return pytest.param(params, code, id=case_id)


BAD_FIGURE = dict(
    ACCEPTED_CONCLUSION, statement=ACCEPTED_CONCLUSION["statement"] + " 99"
)
# fmt: off
ORDER_PAIRS = [
    _pair("request_before_identifiers", _changed(_p(), (("assumptions", 1, "assumption_id"), "asm_price_hold"),
                                                 (RUN + ("scope",), "global")), "INVALID_REQUEST"),
    _pair("identifiers_before_links", _changed(_p(), (("assumptions", 1, "assumption_id"), "asm_price_hold"),
                                               (LINK0 + ("output_id",), "out_x")), "DUPLICATE_IDENTIFIER"),
    _pair("links_before_ranges", _changed(_p(), (LINK0 + ("output_id",), "out_x"),
                                          (OUT0 + ("lower_bound",), "49000")), "UNKNOWN_REFERENCE"),
    _pair("ranges_before_conclusion_count", _checked(_changed(_p(), (OUT0 + ("lower_bound",), "49000"),
                                                              (("options", "max_conclusions"), 1)),
                                                     [ACCEPTED_CONCLUSION] * 2), "OUTPUT_RANGE_INVALID"),
    _pair("count_before_references", _checked(_changed(_p(), (("options", "max_conclusions"), 1)),
                                              [dict(ACCEPTED_CONCLUSION, cited_outputs=["out_x"])] * 2),
          "DRAFT_TOO_MANY_CONCLUSIONS"),
    _pair("references_before_citations", _checked(_p(), [dict(ACCEPTED_CONCLUSION, statement="Near [out_x].")]),
          "DRAFT_UNKNOWN_REFERENCE"),
    _pair("citations_before_premises", _checked(_p(), [dict(ACCEPTED_CONCLUSION, cited_assumptions=[],
                                                            statement="Near [out_unit_sales] [asm_staffing].")]),
          "DRAFT_CITATION_MISMATCH"),
    _pair("premises_before_key_flag", _checked(_p(), [dict(ACCEPTED_CONCLUSION, statement="Near [out_unit_sales].",
                                                           cited_assumptions=[], key_dependency_flag=False)]),
          "DRAFT_PREMISE_MISSING"),
    _pair("key_flag_before_caveat", _checked(_p(), [dict(ACCEPTED_CONCLUSION, key_dependency_flag=False,
                                                         sensitivity_note="")]), "DRAFT_KEY_FLAG_MISSING"),
    _pair("caveat_before_figures", _checked(_p(), [dict(BAD_FIGURE, sensitivity_note="")]),
          "DRAFT_CAVEAT_MISSING"),
]
# fmt: on


@pytest.mark.parametrize("params,code", ORDER_PAIRS)
def test_check_order_pairs(skill, params, code):
    result = _run(skill, params)
    assert result["status"] == "error" and result["error"]["code"] == code


def test_each_rule_runs_over_every_conclusion_before_the_next(skill):
    # The second conclusion breaks rule 6; the first breaks the later rule 9.
    first = dict(ACCEPTED_CONCLUSION, key_dependency_flag=False)
    second = dict(ACCEPTED_CONCLUSION, cited_outputs=["out_x"])
    result = _run(skill, _checked(_p(), [first, second]))
    assert _error(result) == (
        "DRAFT_UNKNOWN_REFERENCE",
        "unknown_id",
        "draft.conclusions[1].cited_outputs",
        1,
    )
    # A figure fault in the summary comes after every conclusion's figures.
    third = dict(BAD_FIGURE)
    result = _run(skill, _checked(_p(), [ACCEPTED_CONCLUSION, third], "About 77."))
    assert _error(result) == (
        "DRAFT_UNSUPPORTED_FIGURE",
        "unsupported_number",
        "draft.conclusions[1].statement",
        1,
    )
    result = _run(skill, _checked(_p(), [ACCEPTED_CONCLUSION], "About 77."))
    assert _error(result) == (
        "DRAFT_UNSUPPORTED_FIGURE",
        "unsupported_number",
        "draft.summary",
        None,
    )


# --------------------------------------------------------------------------
# The analysis
# --------------------------------------------------------------------------


def _conclusions(skill, params):
    return _completed(skill, params)["conclusions"]


def test_groups_by_metric_and_unit_in_first_appearance_order(skill):
    outputs = [
        _out("o_b1", "1", metric="b"),
        _out("o_a1", "2", metric="a"),
        _out("o_b2", "3", metric="b"),
        _out("o_a2", "4", metric="a", unit="tonnes"),
        _out("o_b3", "5", metric="b"),
        _out("o_c1", "6", metric="B"),
    ]
    found = [
        c["cited_outputs"] for c in _conclusions(skill, _request(outputs, [_asm("a1")]))
    ]
    assert found == [["o_b1", "o_b2", "o_b3"], ["o_a1"], ["o_a2"], ["o_c1"]]


def test_groups_split_into_chunks_of_twelve(skill):
    outputs = [_out(f"o{i:02d}", str(i), period=f"P{i}") for i in range(1, 26)]
    found = _conclusions(skill, _request(outputs, [_asm("a1")]))
    assert [len(c["cited_outputs"]) for c in found] == [12, 12, 1]
    assert [c["conclusion_id"] for c in found] == ["c1", "c2", "c3"]
    assert found[1]["statement"].startswith(
        "From P13 to P24, sales is projected to move from 13 to 24 units"
    )


@pytest.mark.parametrize(
    "first,last,change,percent",
    [
        ("10.0", "12.1", "2.1", "21.0"),
        ("3", "3.25", "0.25", "8.3"),
        ("8", "9", "1", "12.5"),
        ("-4", "-5.5", "-1.5", "-37.5"),
        ("2000", "1999.999999", "-0.000001", "0.0"),
        ("0.000003", "0.000004", "0.000001", "33.3"),
        ("-0.5", "12.25", "12.75", "2550.0"),
        ("1", "1.000", "0.000", "0.0"),
        ("16", "17", "1", "6.3"),
        ("-16", "-15", "1", "6.3"),
    ],
)
def test_trajectory_change_decimals_and_percent_rounding(
    skill, first, last, change, percent
):
    outputs = [_out("o1", first, period="P1"), _out("o2", last, period="P2")]
    params = _request(outputs, [_asm("a1")])
    statement = _conclusions(skill, params)[0]["statement"]
    assert f", a change of {change} units ({percent} percent)." in statement
    slot = _completed(skill, _changed(params, (("action",), "scaffold")))["slots"][0]
    assert slot["trajectory"] == {
        "first": first,
        "last": last,
        "change": change,
        "percent_change": percent,
    }


@pytest.mark.parametrize(
    "first,last,change", [("0", "5.5", "5.5"), ("0", "-0", "0"), ("-0", "0.00", "0.00")]
)
def test_first_value_zero_omits_percent_change(skill, first, last, change):
    params = _request(
        [_out("o1", first, period="P1"), _out("o2", last, period="P2")], [_asm("a1")]
    )
    statement = _conclusions(skill, params)[0]["statement"]
    assert statement.endswith(f"a change of {change} units.")
    slot = _completed(skill, _changed(params, (("action",), "scaffold")))["slots"][0]
    assert slot["trajectory"] == {"first": first, "last": last, "change": change}


def test_negative_zero_change_renders_as_zero(skill):
    params = _request(
        [_out("o1", "0.0", period="P1"), _out("o2", "-0.00", period="P2")], [_asm("a1")]
    )
    assert "a change of 0.00 units." in _conclusions(skill, params)[0]["statement"]
    params = _request(
        [_out("o1", "-2000", period="P1"), _out("o2", "-2000.000001", period="P2")],
        [_asm("a1")],
    )
    assert (
        "a change of -0.000001 units (0.0 percent)."
        in _conclusions(skill, params)[0]["statement"]
    )


@pytest.mark.parametrize(
    "bounds,spans",
    [
        (("-1", "2"), True),
        (("0", "2"), False),
        (("-2", "0"), False),
        (("-0.000001", "0.000001"), True),
    ],
)
def test_range_spans_zero(skill, bounds, spans):
    params = _request([_out("o1", "0", bounds=bounds)], [_asm("a1")])
    statement = _conclusions(skill, params)[0]["statement"]
    sentence = " The range spans zero, so the sign of this result is not settled."
    assert (sentence in statement) is spans
    fact = _completed(skill, _changed(params, (("action",), "scaffold")))["slots"][0][
        "facts"
    ][0]
    assert (fact["lower_bound"], fact["upper_bound"], fact["spans_zero"]) == bounds + (
        spans,
    )


def test_unlinked_key_premises_bear_on_every_result(skill):
    outputs = [_out("o1", "1", metric="a"), _out("o2", "2", metric="b")]
    assumptions = [_asm("a1", True), _asm("a2", True), _asm("a3", False)]
    found = _conclusions(skill, _request(outputs, assumptions, [_link("o1", "a1")]))
    assert [c["cited_assumptions"] for c in found] == [["a1", "a2"], ["a2"]]
    assert [c["key_dependency_flag"] for c in found] == [True, True]
    assert found[1]["sensitivity_note"] == (
        "Key premises bearing on this result: [a2]. Without a supplied link, treated "
        "as bearing on every result: [a2]."
    )


def test_a_key_premise_of_another_result_is_not_named_and_sets_no_flag(skill):
    outputs = [_out("o1", "1", metric="a"), _out("o2", "2", metric="b")]
    links = [_link("o1", "a1"), _link("o2", "a2")]
    params = _request(outputs, [_asm("a1", True), _asm("a2")], links)
    first = _conc(
        "For 2027, a is projected at 1 units [o1]. Premises: [a1].",
        ["o1"],
        ["a1"],
        True,
        "[a1] (key): the supplied link marks its effect on [o1] as raises. Key "
        "premises bearing on this result: [a1].",
    )
    second = _conc(
        "For 2027, b is projected at 2 units [o2]. Premises: [a2].",
        ["o2"],
        ["a2"],
        False,
        "[a2] (not key): the supplied link marks its effect on [o2] as raises.",
    )
    assert _conclusions(skill, params) == [
        dict({"conclusion_id": "c1"}, **first),
        dict({"conclusion_id": "c2"}, **second),
    ]


def test_required_premises_in_premise_input_order(skill):
    assumptions = [_asm("a1"), _asm("a2", True), _asm("a3"), _asm("a4")]
    links = [_link("o1", "a4"), _link("o1", "a1", "mixed"), _link("o1", "a3", "lowers")]
    found = _conclusions(skill, _request([_out("o1", "1")], assumptions, links))[0]
    assert found["cited_assumptions"] == ["a1", "a2", "a3", "a4"]
    assert found["statement"].endswith(" Premises: [a1], [a2], [a3], [a4].")


# --------------------------------------------------------------------------
# The template draft
# --------------------------------------------------------------------------


def test_statement_optional_sentences(skill):
    plain = _conclusions(skill, _request([_out("o1", "7")], [_asm("a1")]))[0]
    assert plain["statement"] == "For 2027, sales is projected at 7 units [o1]."
    assert (
        plain["sensitivity_note"]
        == "None of the cited results has a supplied sensitivity link."
    )
    full = _request(
        [_out("o1", "7", bounds=("-1", "9"))],
        [_asm("a1"), _asm("a2")],
        [_link("o1", "a2", "mixed")],
    )
    assert _conclusions(skill, full)[0]["statement"] == (
        "For 2027, sales is projected at 7 units [o1]. The supplied range is -1 to 9 "
        "units. The range spans zero, so the sign of this result is not settled. "
        "Premises: [a2]."
    )
    group = [
        _out("o1", "5", period="P1", bounds=("-2", "6")),
        _out("o2", "6", period="P2"),
        _out("o3", "8", period="P3", bounds=("7", "9")),
    ]
    assert _conclusions(skill, _request(group, [_asm("a1", True)]))[0]["statement"] == (
        "From P1 to P3, sales is projected to move from 5 to 8 units [o1] [o3], a "
        "change of 3 units (60.0 percent). Intermediate results: [o2]. Range for "
        "[o1]: -2 to 6 units; it spans zero. Range for [o3]: 7 to 9 units. Premises: "
        "[a1]."
    )
    pair = _conclusions(skill, _request(group[1:], [_asm("a1")]))[0]["statement"]
    assert "Intermediate" not in pair and pair.endswith("Range for [o3]: 7 to 9 units.")


def test_sensitivity_note_sentences(skill):
    assumptions = [_asm("a1", True), _asm("a2"), _asm("a3", True)]
    links = [
        _link("o1", "a2", "mixed", "Volume falls."),
        _link("o1", "a1", "lowers", ""),
    ]
    note = _conclusions(skill, _request([_out("o1", "7")], assumptions, links))[0][
        "sensitivity_note"
    ]
    assert note == (
        "[a2] (not key): the supplied link marks its effect on [o1] as mixed; note: "
        "Volume falls. [a1] (key): the supplied link marks its effect on [o1] as "
        "lowers. Key premises bearing on this result: [a1], [a3]. Without a supplied "
        "link, treated as bearing on every result: [a3]."
    )
    plain = _request(
        [_out("o1", "7")], [_asm("a2")], [_link("o1", "a2", note="Up 2 points")]
    )
    assert _conclusions(skill, plain)[0]["sensitivity_note"] == (
        "[a2] (not key): the supplied link marks its effect on [o1] as raises; note: Up 2 points."
    )


# Empty values that the request admits. Each request completes, and the part of
# the output that the empty value bears on is compared whole.
EMPTY_VALUE_CASES = [
    pytest.param(
        _request([_out("o1", "7")], [_asm("a1", True), _asm("a2")], []),
        "sensitivity_notes",
        [
            "Key premises bearing on this result: [a1]. Without a supplied link, "
            "treated as bearing on every result: [a1].",
        ],
        id="no_sensitivity_links",
    ),
    pytest.param(
        _changed(_request([_out("o1", "7")], [_asm("a1")]), (RUN + ("notes",), "")),
        "output",
        {
            "status": "completed",
            "review_status": "awaiting_practitioner_review",
            "scope": "business",
            "draft_source": "template",
            "summary": "",
            "conclusions": [
                {
                    "conclusion_id": "c1",
                    "statement": "For 2027, sales is projected at 7 units [o1].",
                    "cited_outputs": ["o1"],
                    "cited_assumptions": [],
                    "key_dependency_flag": False,
                    "sensitivity_note": (
                        "None of the cited results has a supplied sensitivity link."
                    ),
                },
            ],
            "warnings": [
                "Results without range bounds: [o1].",
                "Premise [a1] is not linked to any result and is not cited.",
            ],
        },
        id="empty_run_notes",
    ),
    pytest.param(
        _request([_out("o1", "7")], [_asm("a1", True, value="")], [_link("o1", "a1")]),
        "conclusions",
        [
            {
                "conclusion_id": "c1",
                "statement": (
                    "For 2027, sales is projected at 7 units [o1]. Premises: [a1]."
                ),
                "cited_outputs": ["o1"],
                "cited_assumptions": ["a1"],
                "key_dependency_flag": True,
                "sensitivity_note": (
                    "[a1] (key): the supplied link marks its effect on [o1] as raises. "
                    "Key premises bearing on this result: [a1]."
                ),
            },
        ],
        id="empty_premise_value",
    ),
]


@pytest.mark.parametrize("params,part,expected", EMPTY_VALUE_CASES)
def test_empty_values_the_request_admits_complete(skill, params, part, expected):
    result = _completed(skill, params)
    parts = {
        "output": result,
        "conclusions": result["conclusions"],
        "sensitivity_notes": [c["sensitivity_note"] for c in result["conclusions"]],
    }
    assert parts[part] == expected


def test_five_link_limit_and_omission_sentence(skill):
    assumptions = [_asm(f"a{i}") for i in range(1, 8)]
    for count in (5, 6):
        links = [_link("o1", f"a{i}") for i in range(1, count + 1)]
        note = _conclusions(skill, _request([_out("o1", "7")], assumptions, links))[0][
            "sensitivity_note"
        ]
        assert note.count("the supplied link marks") == 5
        assert note.endswith("Further links are omitted; see the input.") is (
            count == 6
        )
        assert "[a5]" in note and "[a6]" not in note


def test_summary_on_and_off(skill):
    outputs = [
        _out("o1", "1", metric="a"),
        _out("o2", "2", metric="b"),
        _out("o3", "3", metric="c"),
    ]
    assumptions = [_asm("a1", True), _asm("a2")]
    links = [_link("o1", "a1"), _link("o3", "a1"), _link("o2", "a2")]
    params = _request(outputs, assumptions, links, include_summary=True)
    assert _completed(skill, params)["summary"] == (
        "Draft conclusions from run run_a (business level; horizon: next year). "
        "Conclusions resting on a key premise: c1, c3."
    )
    keyless = _request(outputs, [_asm("a2")], [_link("o2", "a2")], include_summary=True)
    assert _completed(skill, keyless)["summary"].endswith(
        " No conclusion rests on a key premise."
    )
    assert (
        _completed(skill, _changed(params, (("options",), {"include_summary": False})))[
            "summary"
        ]
        == ""
    )


def test_conclusion_cap_and_uncovered_results_warning(skill):
    outputs = [_out(f"o{i}", "1", metric=f"m{i}") for i in range(1, 5)]
    result = _completed(skill, _request(outputs, [_asm("a1")], max_conclusions=2))
    assert [c["conclusion_id"] for c in result["conclusions"]] == ["c1", "c2"]
    assert (
        result["warnings"][-1]
        == "Results not covered because of the conclusion cap: [o3], [o4]."
    )


def _longest(prefix, length):
    return (prefix + "x" * length)[:length]


def test_worst_case_template_draft_within_caps(skill):
    ids = [_longest(f"a{i:02d}_", 32) for i in range(50)]
    outputs = [
        _out(
            _longest(f"o{i:02d}_", 32),
            "-999999999999999.99999" + str(i % 10),
            metric="m" * 120,
            unit="u" * 40,
            period=_longest(f"p{i:02d} ", 40),
            bounds=("-999999999999999.999999", "999999999999999.999999"),
        )
        for i in range(12)
    ]
    assumptions = [_asm(aid, True, "s" * 400, "v" * 80) for aid in ids]
    links = [
        _link(outputs[i]["output_id"], ids[0], "raises", "n" * 300) for i in range(6)
    ]
    params = _request(outputs, assumptions, links, include_summary=True)
    params["model_run"] = {
        "run_label": "R" * 64,
        "scope": "industry",
        "horizon": "h" * 80,
    }
    result = _completed(skill, params)
    conclusion = result["conclusions"][0]
    assert 5800 < len(conclusion["sensitivity_note"]) <= 6000
    assert len(conclusion["statement"]) <= 6000 and len(result["summary"]) <= 2000
    assert _completed(
        skill, _checked(params, _draft_of(result)["conclusions"], result["summary"])
    )


# --------------------------------------------------------------------------
# The figure rule and the number-word rule
# --------------------------------------------------------------------------

FIGURES = _request(
    [
        _out(
            "o1",
            "12100000",
            "net sales",
            "currency units",
            "FY2027",
            ("11000000", "13250000"),
        ),
        _out("o2", "0.875", "margin", "ratio", "Q4 2027"),
        _out("o3", "13310000", "net sales", "currency units", "FY2028"),
    ],
    [
        _asm("a1", True, "Volumes rise by twelve percent in 2027.", "4.5"),
        _asm("a2", False, "Prices fall by half.", "about 3"),
    ],
    [_link("o1", "a1", note="A rise of 2,500 units adds 1.2 million.")],
)


def _figure_result(skill, text, where="statement", summary="", params=FIGURES):
    statement = "Sales [o1] [a1]."
    note = "[a1]"
    if where == "statement":
        statement = text + " [o1] [a1]."
    else:
        note = text + " [a1]"
    return _run(
        skill,
        _checked(params, [_conc(statement, ["o1"], ["a1"], True, note)], summary),
    )


# A cited value at a rounding tie: 0.125 is the only source of the figure 0.13
# (no admitted text holds that run and no other value rounds to it), so only
# rounding half-up supports it.
ROUNDING_TIE = _request([_out("o1", "0.125")], [_asm("a1", True)], [_link("o1", "a1")])
SUPPORTED_FIGURES = [
    pytest.param(text, FIGURES, id=text)
    for text in (
        "about 12,100,000 units",
        "12100000 and 12,100,000.0",
        "12.1 million",
        "12 million and 12.10 MILLION",
        "from 11,000,000 to 13.25 million",
        "a change of 1,210,000 or 10.0 percent",
        "10 percent",
        "a value of 4.5 or 4.50",
        "2,500 units and 1.2",
        "in 2027 for FY2027",
        "see o1, o2, run_a and c1",
        "Twelve or TWELVE",
    )
]
SUPPORTED_FIGURES.append(
    pytest.param("0.13", ROUNDING_TIE, id="cited_value_at_a_rounding_tie")
)


@pytest.mark.parametrize("text,params", SUPPORTED_FIGURES)
def test_figure_rule_supports(skill, text, params):
    for where in ("statement", "note"):
        result = _figure_result(skill, text, where, params=params)
        assert result["status"] == "completed", (text, where)
        in_statement = where == "statement"
        statement = text + " [o1] [a1]." if in_statement else "Sales [o1] [a1]."
        note = "[a1]" if in_statement else text + " [a1]"
        supplied = _conc(statement, ["o1"], ["a1"], True, note)
        assert result["conclusions"] == [dict({"conclusion_id": "c1"}, **supplied)]


@pytest.mark.parametrize(
    "text,reason",
    [
        ("5M units", "unsupported_token"),
        ("3x", "unsupported_token"),
        ("48200units", "unsupported_token"),
        ("8e3", "unsupported_token"),
        ("in Q4", "unsupported_token"),
        ("a margin of 0.875", "unsupported_number"),
        ("then 13,310,000", "unsupported_number"),
        ("12.2 million", "unsupported_number"),
        ("about 3", "unsupported_number"),
        ("twenty", "unsupported_number_word"),
        ("Halved", "unsupported_number_word"),
        ("1" + FULL_WIDTH, "non_ascii_digit"),
        (ARABIC_INDIC, "non_ascii_digit"),
        (DEVANAGARI, "non_ascii_digit"),
    ],
)
def test_figure_rule_rejects(skill, text, reason):
    for where, field in (("statement", "statement"), ("note", "sensitivity_note")):
        assert _error(_figure_result(skill, text, where)) == (
            "DRAFT_UNSUPPORTED_FIGURE",
            reason,
            f"draft.conclusions[0].{field}",
            0,
        )


SCALED = _request(
    [_out("o1", "12100000", "revenue", "currency units", "FY2027")],
    [_asm("a1", False, "Revenue is reported in million currency units.")],
    [_link("o1", "a1")],
)


def test_scaled_figure_with_admitted_scale_word_passes(skill):
    conclusion = _conc("Revenue of 12.1 million [o1] [a1].", ["o1"], ["a1"])
    assert _run(skill, _checked(SCALED, [conclusion]))["status"] == "completed"


def test_scaled_figure_without_admitted_scale_word_fails(skill):
    params = _changed(
        SCALED, (ASM0 + ("statement",), "Revenue is reported in currency units.")
    )
    conclusion = _conc("Revenue of 12.1 million [o1] [a1].", ["o1"], ["a1"])
    assert _error(_run(skill, _checked(params, [conclusion]))) == (
        "DRAFT_UNSUPPORTED_FIGURE",
        "unsupported_number_word",
        "draft.conclusions[0].statement",
        0,
    )


def test_summary_may_use_every_result_and_text(skill):
    summary = "Margin 0.875 in Q4 2027; then 13,310,000; prices fall by half; about 3."
    assert _figure_result(skill, "Sales", summary=summary)["status"] == "completed"
    assert _error(_figure_result(skill, "Margin 0.875"))[1] == "unsupported_number"


def test_numeral_forms_outside_decimal_digits_are_not_figures(skill):
    forms = [chr(0xB2), chr(0x2460), chr(0xBD), chr(0x216B), chr(0x4E09)]
    text = "Sales " + " ".join(forms)
    assert _figure_result(skill, text)["status"] == "completed"
    params = _changed(_p(), (OUT0 + ("metric",), "unit sales " + "".join(forms)))
    assert _completed(skill, params)["conclusions"]


# A figure is one candidate: a maximal run of digits, commas and points, less
# the commas and points that end it. A candidate that is not a number written
# in digits is supported only by the same characters in an admitted text, never
# by smaller numbers inside it.
SPANS = [
    pytest.param("5,0000", "5 0000", ("5", "0"), id="comma_group_of_four"),
    pytest.param("1,0000", "1 0000", ("1", "0"), id="one_digit_then_four"),
    pytest.param("6.0.0", "6.0 0", ("6.0", "0"), id="two_points"),
    pytest.param("12.50.00", "12.50 00", ("12.50", "0"), id="two_points_decimals"),
    pytest.param("1.234,567", "1.234 567", ("1.234", "567"), id="comma_after_point"),
]
SPAN_ERROR = (
    "DRAFT_UNSUPPORTED_FIGURE",
    "unsupported_number",
    "draft.conclusions[0].statement",
    0,
)


def _span_result(skill, text, period="2027", values=("7", "8")):
    outputs = [_out("o1", values[0], period=period), _out("o2", values[1])]
    conclusion = _conc(f"Sales [o1] [o2]: {text}.", ["o1", "o2"])
    return _run(skill, _checked(_request(outputs, [_asm("a1")]), [conclusion]))


@pytest.mark.parametrize("span,parts,values", SPANS)
def test_span_whose_parts_stand_in_an_admitted_text_fails(skill, span, parts, values):
    period = "code " + parts
    assert _span_result(skill, "total " + parts, period)["status"] == "completed"
    assert _error(_span_result(skill, "total " + span, period)) == SPAN_ERROR


@pytest.mark.parametrize("span,parts,values", SPANS)
def test_span_whose_parts_are_admitted_values_fails(skill, span, parts, values):
    assert _span_result(skill, "total " + parts, values=values)["status"] == (
        "completed"
    )
    assert _error(_span_result(skill, "total " + span, values=values)) == SPAN_ERROR


@pytest.mark.parametrize("span", ["1.2.0", "2025,2026", "12.50.00"])
def test_span_copied_from_an_admitted_text_passes(skill, span):
    result = _span_result(skill, "release " + span, "release " + span)
    assert result["status"] == "completed"


@pytest.mark.parametrize(
    "values", [("7", "8"), ("5.2", "0")], ids=["no_values", "parts_as_values"]
)
def test_span_inside_a_longer_admitted_candidate_fails(skill, values):
    result = _span_result(skill, "release 5.2.0", "release 15.2.0", values)
    assert _error(result) == SPAN_ERROR


@pytest.mark.parametrize(
    "text,values,supported",
    [
        pytest.param("12345,678", ("12345678", "1"), True, id="long_first_group"),
        pytest.param("12345,678", ("12345", "678"), False, id="long_group_parts"),
        pytest.param(".5", ("0.5", "1"), True, id="point_then_digits"),
        pytest.param(".5", ("5", "1"), False, id="point_then_digits_is_below_one"),
        pytest.param("5..", ("5", "1"), True, id="closing_points"),
        pytest.param("8,000,", ("8000", "1"), True, id="closing_comma"),
    ],
)
def test_number_written_in_digits_is_read_as_one_value(skill, text, values, supported):
    result = _span_result(skill, "total " + text, values=values)
    if supported:
        assert result["status"] == "completed"
    else:
        assert _error(result) == SPAN_ERROR


def _check_one(skill, params, conclusion, reason):
    """Check one conclusion: returned as supplied, or a fault in its statement."""
    result = _run(skill, _checked(params, [conclusion]))
    if reason is None:
        assert result["status"] == "completed", result
        assert result["conclusions"] == [dict({"conclusion_id": "c1"}, **conclusion)]
    else:
        path = "draft.conclusions[0].statement"
        assert _error(result) == ("DRAFT_UNSUPPORTED_FIGURE", reason, path, 0)


def _reading(case_id, text, reason=None, **parts):
    """A text, the reason it fails (None: it passes) and what it is read against."""
    return pytest.param(text, reason, parts, id=case_id)


NUMBER, WORD = "unsupported_number", "unsupported_number_word"
MILLIONS = {"value": "5000000", "premise": "Reported in million units."}
# fmt: off
READINGS = [
    _reading("scale_word_after_one_space", "5 million", **MILLIONS),
    _reading("scale_word_after_two_spaces", "5  million", **MILLIONS),
    _reading("scale_word_after_a_bracketed_id", "5[o1]million", **MILLIONS),
    _reading("scale_word_after_an_admitted_mixed_token", "5 Q4 million", period="Q4", **MILLIONS),
    _reading("scale_word_after_a_no_break_space", f"5{NBSP}million", NUMBER, **MILLIONS),
    _reading("scale_word_after_a_narrow_no_break_space", f"5{chr(0x202F)}million", NUMBER, **MILLIONS),
    _reading("scale_word_after_a_hyphen", "5-million", NUMBER, **MILLIONS),
    _reading("scale_word_after_a_comma", "5, million", NUMBER, **MILLIONS),
    _reading("scale_word_after_a_point", "5. million", NUMBER, **MILLIONS),
    _reading("scale_word_after_another_word", "5 net million", NUMBER, **MILLIONS),
    _reading("digits_around_a_bracketed_id_do_not_join", "48[o1]200", NUMBER, value="48200"),
    _reading("digits_around_a_bracketed_id_are_two_runs", "48[o1]200", premise="Between 48 and 200."),
    _reading("run_of_an_admitted_text", "5,000", premise="The mark is 5,000."),
    _reading("run_in_brackets_in_an_admitted_text", "5,000", NUMBER, premise="The mark is [5,000]."),
    _reading("run_cut_by_a_mixed_token_in_an_admitted_text", "5,000", NUMBER, premise="The mark is 5,000x."),
    _reading("number_word_inside_a_token", "the two_year plan", WORD),
    _reading("admitted_number_word_inside_a_token", "the two_year plan", premise="A two year plan."),
    _reading("number_word_inside_an_admitted_identifier", "see a_two1", WORD, premise_id="a_two1"),
    _reading("digit_beside_a_non_ascii_letter", f"5{chr(0xE9)}", value="5"),
    _reading("digit_beside_a_non_ascii_letter_is_a_number", f"5{chr(0xE9)}", NUMBER, value="7"),
]
# fmt: on


@pytest.mark.parametrize("text,reason,parts", READINGS)
def test_how_the_figure_rule_reads_a_statement(skill, text, reason, parts):
    result = _out("o1", parts.get("value", "7"), period=parts.get("period", "2027"))
    premise_id = parts.get("premise_id", "a1")
    premise = _asm(premise_id, statement=parts.get("premise", "Prices hold."))
    statement = f"Sales: {text} [o1] [{premise_id}]."
    conclusion = _conc(statement, ["o1"], [premise_id])
    _check_one(skill, _request([result], [premise]), conclusion, reason)


def test_a_single_result_has_no_trajectory_and_no_change(skill):
    single = _request([_out("o1", "5")], [_asm("a1")])
    scaffold = _completed(skill, _changed(single, (("action",), "scaffold")))
    assert [slot["trajectory"] for slot in scaffold["slots"]] == [None]
    conclusion = _conc("Sales change by 0 [o1].", ["o1"])
    _check_one(skill, single, conclusion, NUMBER)
    pair = _changed(single, (("outputs", 1), _out("o2", "5", period="2028")))
    _check_one(skill, pair, conclusion, None)


@pytest.mark.parametrize("character", OTHER_DIGITS)
def test_other_decimal_digit_in_caller_draft_fails_the_figure_rule(skill, character):
    for where in ("statement", "note"):
        assert (
            _error(_figure_result(skill, "up " + character, where))[1]
            == "non_ascii_digit"
        )
    result = _figure_result(skill, "Sales", summary="up " + character)
    assert _error(result) == (
        "DRAFT_UNSUPPORTED_FIGURE",
        "non_ascii_digit",
        "draft.summary",
        None,
    )


# Every accepted character class, in every text a template copies.
GRID_TEXTS = [
    "plan 2027 at 3.5",
    "Q4 FY2027 5M H1_2026",
    "Twelve MILLION Doubled halved",
    "caf" + chr(0xE9) + " " + chr(0xDC) + "nit " + chr(0x65E5) + chr(0x672C),
    "1,250 of 2025,2026 and 1.2.0",
    "up 2.5 million",
]


def _grid_request(text, include_summary):
    def chunk(prefix, metric, unit, values, bounds=()):
        items = []
        for number, value in enumerate(values, 1):
            item = _out(
                f"out_{prefix}{number}",
                value,
                f"{metric} {text}",
                unit,
                f"P{number} {text}",
            )
            if number <= len(bounds):
                item["lower_bound"], item["upper_bound"] = bounds[number - 1]
            items.append(item)
        return items

    outputs = (
        chunk(
            "a",
            "units",
            text,
            ["-0.5", "0", "12.25"],
            [("-1", "2"), ("0", "0"), ("12", "12.5")],
        )
        + chunk(
            "b", "revenue", "million " + text, ["1500000"], [("1400000", "1600000")]
        )
        + chunk("c", "zero", text, ["0", "-0"])
        + chunk("d", "count", "items", [str(n) for n in range(1, 14)])
    )
    assumptions = [
        _asm("asm_k1", True, "Key one."),
        _asm("asm_n2", False, "Plain two."),
        _asm("asm_k3", True, "Key three."),
        _asm("asm_n4", False, "Plain four."),
    ]
    links = [_link(f"out_a{n}", "asm_k1", "lowers", f"note {text}") for n in (1, 2, 3)]
    links += [
        _link(f"out_{o}", "asm_n2", "mixed", f"{text} again")
        for o in ("a1", "a2", "a3", "b1")
    ]
    params = _request(outputs, assumptions, links, include_summary=include_summary)
    params["model_run"].update(run_label="plan_2027-v2", horizon=text)
    return params


@pytest.mark.parametrize(
    "include_summary", [False, True], ids=["no_summary", "summary"]
)
@pytest.mark.parametrize("text", GRID_TEXTS)
def test_template_draft_passes_the_draft_check(skill, text, include_summary):
    params = _grid_request(text, include_summary)
    drafted = _completed(skill, params)
    assert len(drafted["conclusions"]) == 5
    assert drafted["conclusions"][0]["sensitivity_note"].count("; note: ") == 5
    assert bool(drafted["summary"]) is include_summary
    draft = _draft_of(drafted)
    checked = _completed(
        skill, _checked(params, draft["conclusions"], draft["summary"])
    )
    assert checked["conclusions"] == drafted["conclusions"]
    assert checked["summary"] == drafted["summary"]
    # The check of composed texts is not empty: the same draft with one more
    # figure fails it.
    draft["conclusions"][0]["statement"] += " 987654"
    failed = _run(skill, _checked(params, draft["conclusions"], draft["summary"]))
    assert _error(failed)[:2] == ("DRAFT_UNSUPPORTED_FIGURE", "unsupported_number")


# --------------------------------------------------------------------------
# Scaffold, warnings and the checked draft
# --------------------------------------------------------------------------


def test_scaffold_slots_follow_the_analysis(skill):
    params = _grid_request("plain", False)
    params["action"] = "scaffold"
    params["options"]["max_conclusions"] = 3
    result = _completed(skill, params)
    drafted = _completed(
        skill,
        _changed(params, (("action",), "draft"), (("options", "max_conclusions"), 10)),
    )
    assert [s["slot_id"] for s in result["slots"]] == ["c1", "c2", "c3", "c4", "c5"]
    assert len(drafted["conclusions"]) == len(result["slots"])
    for slot, conclusion in zip(result["slots"], drafted["conclusions"]):
        assert slot["required_outputs"] == conclusion["cited_outputs"]
        assert slot["required_assumptions"] == conclusion["cited_assumptions"]
        assert slot["key_dependency_flag"] == conclusion["key_dependency_flag"]
    caveats = [slot["required_caveat_ids"] for slot in result["slots"]]
    assert caveats == [["asm_k1", "asm_k3"]] + [["asm_k3"]] * 4
    first = result["slots"][0]
    assert [f["output_id"] for f in first["facts"]] == ["out_a1", "out_a2", "out_a3"]
    assert first["trajectory"] == {
        "first": "-0.5",
        "last": "12.25",
        "change": "12.75",
        "percent_change": "2550.0",
    }
    assert len(first["links"]) == 6 and first["links"][3] == {
        "assumption_id": "asm_n2",
        "output_id": "out_a1",
        "effect": "mixed",
        "is_key": False,
    }
    assert "lower_bound" not in result["slots"][2]["facts"][0]
    assert result["rules"] == {
        "citation_syntax": "[<id>]",
        "max_conclusions": 3,
        "statement_max_chars": 6000,
        "note_max_chars": 6000,
        "summary_max_chars": 2000,
    }


def test_warnings_in_fixed_order(skill):
    outputs = [
        _out("o1", "1", bounds=("0", "2")),
        _out("o2", "2", metric="b"),
        _out("o3", "3", metric="c"),
    ]
    assumptions = [
        _asm("a1"),
        _asm("a2", True),
        _asm("a3"),
        _asm("a4"),
        _asm("a5", True),
    ]
    links = [_link("o1", "a1")]
    expected = [
        "Results without range bounds: [o2], [o3].",
        "Key premise [a2] has no supplied link and is treated as bearing on every result.",
        "Key premise [a5] has no supplied link and is treated as bearing on every result.",
        "Premise [a3] is not linked to any result and is not cited.",
        "Premise [a4] is not linked to any result and is not cited.",
    ]
    params = _request(outputs, assumptions, links, max_conclusions=2)
    drafted = _completed(skill, params)
    assert drafted["warnings"] == expected + [
        "Results not covered because of the conclusion cap: [o3]."
    ]
    scaffold = _completed(skill, _changed(params, (("action",), "scaffold")))
    assert scaffold["warnings"] == expected
    conclusions = [
        _conc(
            "First [o1] [a1] [a2] [a3] [a5].",
            ["o1"],
            ["a1", "a2", "a3", "a5"],
            True,
            "[a2] [a5]",
        ),
        _conc("Second [o2] [a2] [a5].", ["o2"], ["a2", "a5"], True, "[a2] [a5]"),
    ]
    checked = _completed(skill, _checked(params, conclusions))
    assert checked["warnings"] == expected[:3] + [
        expected[4],
        "Results not cited by any conclusion: [o3].",
    ]
    keyless = _request(
        [_out("o1", "1", bounds=("0", "2"))], [_asm("a1")], [_link("o1", "a1")]
    )
    flagged = _completed(
        skill, _checked(keyless, [_conc("One [o1] [a1].", ["o1"], ["a1"], True)])
    )
    assert flagged["warnings"] == [
        "Conclusion c1 sets the key-dependency flag although no required premise is key."
    ]


def test_checked_draft_returned_as_supplied_with_assigned_ids(skill):
    second = dict(
        ACCEPTED_CONCLUSION, cited_assumptions=["asm_price_hold", "asm_staffing"]
    )
    second["statement"] = (
        ACCEPTED_CONCLUSION["statement"] + " Staffing [asm_staffing] holds."
    )
    params = _checked(
        _p(), [ACCEPTED_CONCLUSION, second], "Both views of [out_unit_sales]."
    )
    result = _completed(skill, params)
    assert result["conclusions"] == [
        dict({"conclusion_id": "c1"}, **ACCEPTED_CONCLUSION),
        dict({"conclusion_id": "c2"}, **second),
    ]
    assert result["summary"] == "Both views of [out_unit_sales]."
    assert result["warnings"] == []
    assert list(result) == [
        "status",
        "review_status",
        "scope",
        "draft_source",
        "summary",
        "conclusions",
        "warnings",
    ]


def test_private_context_ignores_the_thread_context(skill):
    hostile = decimal.Context(
        prec=2, rounding=decimal.ROUND_DOWN, traps=[decimal.Inexact, decimal.Rounded]
    )
    trajectory = _request(
        [_out("o1", "3", period="P1"), _out("o2", "3.25", period="P2")], [_asm("a1")]
    )
    expected = _completed(skill, trajectory)
    with decimal.localcontext(hostile):
        assert _run(skill, _p()) == _expected("template_draft_single_result")
        assert _run(skill, _caller_draft_accepted()) == _expected(
            "caller_draft_accepted"
        )
        assert _run(skill, trajectory) == expected
        assert _figure_result(skill, "12.1 million")["status"] == "completed"
    assert "(8.3 percent)" in expected["conclusions"][0]["statement"]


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
    assert parameters["properties"]["action"]["enum"] == [
        "draft",
        "scaffold",
        "check_draft",
    ]
    for name, prop in parameters["properties"].items():
        assert set(prop) - {"enum"} == {"type", "description"}, name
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
    assert bundle["class"]().execute(_p()) == _expected(CARD_FIXTURE)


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
FORBIDDEN_TEXT_NAMES = {
    "getcontext",
    "setcontext",
    "localcontext",
    "DefaultContext",
    "BasicContext",
    "ExtendedContext",
    "scaleb",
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
    "splitlines",
    "fromisoformat",
    "unicodedata",
}
# The one check that reads the Unicode database: other decimal digits.
DECIMAL_DIGIT_FUNCTION = "_has_other_decimal_digit"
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
    allowed = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == DECIMAL_DIGIT_FUNCTION:
            allowed |= {id(item) for item in ast.walk(node)}
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, float):
            found.append("float constant")
        elif isinstance(node, ast.Name):
            if node.id == "float" or node.id in FORBIDDEN_TEXT_NAMES:
                found.append(node.id)
        elif isinstance(node, ast.Attribute):
            if node.attr in FORBIDDEN_TEXT_NAMES:
                found.append(node.attr)
            if node.attr == "isdecimal" and id(node) not in allowed:
                found.append("isdecimal outside the named function")
        elif isinstance(node, ast.Import):
            found += [
                f"import {a.name}" for a in node.names if a.name not in RUNTIME_IMPORTS
            ]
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
    "q = value.scaleb(-2)",
    "re.compile('[a-z]')",
    "from re import fullmatch",
    "parts = text.split()",
    "lines = text.splitlines()",
    "low = text.lower()",
    "ok = text.isdigit()",
    "ok = text.isdecimal()",
    "def other(text):\n    return text.isdecimal()",
    "key = hash(text)",
)
ALLOWED_SNIPPETS = (
    "from decimal import ROUND_HALF_UP, Context, Decimal",
    "pattern = re.compile('[a-z]', re.ASCII)",
    "parts = text.split('.')",
    "folded = text.translate(_FOLD)",
    "def _has_other_decimal_digit(text):\n    return any(c.isdecimal() for c in text)",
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
    """A caller draft that carries the marker in every text and identifier."""
    params = _request(
        [_out(MARKER, "5", MARKER, MARKER, MARKER, ("4", "6"))],
        [_asm(MARKER + "_a", True, MARKER, MARKER)],
        [_link(MARKER, MARKER + "_a", note=MARKER)],
    )
    params["model_run"].update(run_label=MARKER, horizon=MARKER, notes=MARKER)
    conclusion = _conc(
        f"{MARKER} 5 [{MARKER}] [{MARKER}_a].",
        [MARKER],
        [MARKER + "_a"],
        True,
        f"[{MARKER}_a]",
    )
    return _checked(params, [conclusion], MARKER)


def _echo(case_id, code, *changes):
    return pytest.param(list(changes), code, id=case_id)


MC = CONC0
# fmt: off
ECHO_CASES = [
    _echo("unknown_key", "INVALID_REQUEST", (OUT0 + (MARKER,), 1)),
    _echo("bad_text", "INVALID_REQUEST", (OUT0 + ("unit",), MARKER + "[")),
    _echo("repeated_id", "DUPLICATE_IDENTIFIER", (("outputs", 1), _out(MARKER, "1"))),
    _echo("unknown_link", "UNKNOWN_REFERENCE", (LINK0 + ("output_id",), MARKER + "_x")),
    _echo("range", "OUTPUT_RANGE_INVALID", (OUT0 + ("lower_bound",), "5.5")),
    _echo("too_many", "DRAFT_TOO_MANY_CONCLUSIONS", (("options",), {"max_conclusions": 1}),
          (("draft", "conclusions", 1), _marked()["draft"]["conclusions"][0])),
    _echo("unknown_id", "DRAFT_UNKNOWN_REFERENCE", (MC + ("statement",), f"[{MARKER}_y]")),
    _echo("mismatch", "DRAFT_CITATION_MISMATCH", (MC + ("statement",), f"[{MARKER}]")),
    _echo("premise", "DRAFT_PREMISE_MISSING", (MC + ("statement",), f"[{MARKER}]"),
          (MC + ("cited_assumptions",), [])),
    _echo("flag", "DRAFT_KEY_FLAG_MISSING", (MC + ("key_dependency_flag",), False)),
    _echo("caveat", "DRAFT_CAVEAT_MISSING", (MC + ("sensitivity_note",), MARKER)),
    _echo("figure", "DRAFT_UNSUPPORTED_FIGURE", (MC + ("statement",), f"{MARKER}9 [{MARKER}] [{MARKER}_a]")),
]
# fmt: on


@pytest.mark.parametrize("changes,code", ECHO_CASES)
def test_error_details_never_echo_input_text(skill, changes, code):
    assert _run(skill, _marked())["status"] == "completed"
    result = _run(skill, _changed(_marked(), *changes))
    assert result["status"] == "error" and result["error"]["code"] == code
    assert MARKER not in _canonical(result)


def test_unexpected_fault_returns_internal_error(skill, skill_module, monkeypatch):
    def fault(*args):
        raise RuntimeError("synthetic fault " + MARKER)

    monkeypatch.setattr(skill_module, "_warnings", fault)
    assert _run(skill, _p()) == {
        "status": "error",
        "error": {
            "code": "INTERNAL_ERROR",
            "detail": {"reason": "internal_error", "exception": "RuntimeError"},
        },
    }

    def interrupt(*args):
        raise KeyboardInterrupt()

    monkeypatch.setattr(skill_module, "_warnings", interrupt)
    with pytest.raises(KeyboardInterrupt):
        skill.execute(_p())


# --------------------------------------------------------------------------
# Public texts
# --------------------------------------------------------------------------


@pytest.fixture(scope="module")
def texts(skill_module, manifest):
    """The bundle's texts by name, each run of whitespace as one space."""
    with open(os.path.join(BUNDLE_DIR, "instructions.md"), "r", encoding="utf-8") as f:
        instructions = f.read()
    envelope = _load_json(SCHEMAS_DIR, "output.schema.json")["$defs"]["error"]
    detail = envelope["properties"]["error"]["properties"]["detail"]
    request = _load_json(SCHEMAS_DIR, "request.schema.json")
    in_code = skill_module.PARAMETERS["properties"]
    options = manifest["parameters"]["properties"]["options"]
    max_conclusions = request["properties"]["options"]["properties"]["max_conclusions"]
    found = {
        "instructions": instructions,
        "manifest": manifest["description"],
        "manifest_draft": manifest["parameters"]["properties"]["draft"]["description"],
        "manifest_status": manifest["outputs"]["status"]["description"],
        "manifest_slots": manifest["outputs"]["slots"]["description"],
        "constitution": manifest["constitution"],
        "request_schema": request["description"],
        "schema_text": request["$defs"]["text"]["description"],
        "schema_detail": detail["description"],
        "in_code_draft": in_code["draft"]["description"],
        "manifest_options": options["description"],
        "in_code_options": in_code["options"]["description"],
        "schema_max_conclusions": max_conclusions["description"],
        "module": skill_module.__doc__,
        "value": skill_module._value.__doc__,
        "trajectory": skill_module._trajectory.__doc__,
    }
    return {name: " ".join(text.split()) for name, text in found.items()}


def _text(case_id, names, sentence, *other_words):
    """The texts that state a sentence or clause, and words that state another."""
    return pytest.param(names, sentence, other_words, id=case_id)


INSTRUCTIONS, MODULE = ("instructions",), ("module",)
FIGURE_FORMS = (
    "It reads tokens that join digits with letters or _, runs of ASCII digits, commas "
    "and points (each run whole), and a fixed list of English number words; any other "
    "decimal digit fails, and superscript and circled digits, fractions, Roman "
    "numerals and CJK numerals are not read as figures."
)
# fmt: off
TEXT_CASES = [
    _text("scale_word", INSTRUCTIONS,
          "That absolute value may first be divided by 10^3, 10^6, 10^9 or 10^12 when the word right after the "
          "number is `thousand`, `million`, `billion` or `trillion`, in any ASCII case. Only one or more spaces "
          "(U+0020) may stand between the two, counting the space that replaces a bracketed id or a token that "
          "joins digits with letters or `_`. After any other character, such as a no-break space, another "
          "Unicode space, a hyphen, a comma or a point, the number is compared unscaled. That word must also "
          "occur in an admitted text.",
          "follows the number"),
    _text("trajectory_in_the_module_docstring", MODULE,
          "It groups the results that share a metric and unit, computes the trajectory of each group of two or "
          "more, and works out which premises bear on each result.",
          "each group's trajectory"),
    _text("draft_check_in_the_module_docstring", MODULE,
          "or checks a caller draft (check_draft): citations, required premises, the key-dependency flag, the "
          "caveat, and that the figures it reads are supported by the supplied data.",
          "every figure and number word"),
    _text("forms_read_as_figures", ("module", "manifest"), FIGURE_FORMS, "every figure and number word"),
    _text("attribution", INSTRUCTIONS,
          "Attribution is checked per conclusion, not per sentence: a figure is supported by that conclusion's "
          "own values or texts, or is an admitted identifier.",
          "a figure must match"),
    _text("runs_hold_every_other_ascii_digit", INSTRUCTIONS,
          "3. every other ASCII digit is part of a run of ASCII digits, commas and points, read whole;",
          "every other figure"),
    _text("bracketed_ids_are_replaced", INSTRUCTIONS,
          "**Figures.** Each bracketed id is first replaced by one space, so the texts on either side never "
          "join. Then:",
          "Bracketed ids are removed"),
    _text("mixed_tokens_are_replaced", INSTRUCTIONS,
          "; before rule 3, each such token is replaced by one space too;",
          "a token of an admitted text; 3."),
    _text("runs_of_an_admitted_text", INSTRUCTIONS,
          "Any run is supported when the same characters stand as a whole run in an admitted text. The admitted "
          "text is read the same way, after each bracketed span and each token that joins digits with letters "
          "or `_` in it is replaced by one space.",
          "occur as a whole run"),
    _text("what_a_token_is", INSTRUCTIONS,
          "a token is a maximal run of ASCII letters, digits and `_`",
          "a token of an admitted text; 3."),
    _text("what_a_word_is", INSTRUCTIONS,
          "a word is a maximal run of ASCII letters, also inside a token",
          "must too. Superscript"),
    _text("slot_trajectory", ("manifest_slots",),
          "One slot per group, with the results and premises a conclusion must cite, the key flag, the required "
          "caveat ids, the facts, the trajectory (null for a single result) and the links.",
          "the trajectory and the links"),
    _text("premises_sentence_of_a_group", INSTRUCTIONS,
          '"; it spans zero" when it does) Premises: [<id>], [<id>]. (when any is required)',
          "Premises: [<id>], [<id>]. ```"),
    _text("where_the_horizon_is_copied", INSTRUCTIONS,
          "1 to 80 characters; copied into the template summary when `include_summary` is true",
          "copied into the summary"),
    _text("key_flag_and_caveat_of_a_composed_conclusion", ("constitution",),
          "3. Make each composed conclusion cite the results and premises it rests on, set the key-dependency "
          "flag when one of those premises is key, and name each of those key premises in its sensitivity note.",
          "name every key premise"),
    _text("request_errors_and_later_checks", ("request_schema",),
          "Documentation only: the skill checks every rule in code. A violation of the request form returns "
          "INVALID_REQUEST with a reason and the field path; a request that is not an object, or an unknown key "
          "at its top level, has no field path. Rules checked later return their own codes, listed in the "
          "bundle's instructions.md.",
          "in code and returns INVALID_REQUEST", "Repeated or overlapping ids"),
    _text("conclusion_index_in_the_instructions", INSTRUCTIONS,
          "- `conclusion_index` comes with codes 6 to 11 when the fault lies in one conclusion, as its 0-based "
          "position. A code 1 fault inside a conclusion names it in `field` only, and a fault in the summary "
          "has `field` `draft.summary` and no index.",
          "when the fault lies in one; a fault"),
    _text("conclusion_index_in_the_output_schema", ("schema_detail",),
          "A fixed reason, the field path when one applies and, with codes DRAFT_UNKNOWN_REFERENCE to "
          "DRAFT_UNSUPPORTED_FIGURE, the 0-based position of the conclusion when the failure lies in one. "
          "An INVALID_REQUEST fault inside a conclusion names it in field only, and a fault in the summary "
          "has field draft.summary and no index. For INTERNAL_ERROR, detail gives the reason and the "
          "exception class name. It never repeats an input value.",
          "applies, and the position", "the position of the conclusion"),
    _text("internal_fault_detail_in_the_output_schema", ("schema_detail",),
          "For INTERNAL_ERROR, detail gives the reason and the exception class name.",
          "lies in one. It never repeats"),
    _text("admitted_values_of_a_conclusion", INSTRUCTIONS,
          "- **Admitted values** of a conclusion: the cited results' values and bounds, the change and, when "
          "there is one, the percent change of each group of two or more results that holds a cited result, "
          "and the value of each cited premise that is a decimal string.",
          "the change and percent change of each group"),
    _text("trajectory_in_the_function_docstring", ("trajectory",),
          "First, last and change of a group of two or more; its percent change if first is not zero.",
          "change and percent change of a group"),
    _text("conclusion_cap_in_the_instructions", INSTRUCTIONS,
          "sensitivity_note (0 to 6,000)}}`; more conclusions than `max_conclusions` fail with code 5 |",
          "sensitivity_note (0 to 6,000)}}` |"),
    _text("conclusion_cap_in_the_parameters", ("manifest_draft", "in_code_draft"),
          "check_draft only. The caller's summary and 1 to 20 conclusions (more than max_conclusions is an "
          "error), each with statement, cited_outputs, cited_assumptions, key_dependency_flag and "
          "sensitivity_note.",
          "1 to 20 conclusions, each with"),
    _text("order_of_the_checks_on_one_field", ("value",),
          "Check one field by kind: type, form and length, then a copied text's own form.",
          "in the order type, form, length"),
    _text("status_values_in_the_manifest", ("manifest_status",),
          "completed, or error for a contract violation (a code from the error registry) or an internal fault "
          "(INTERNAL_ERROR), with error.code and error.detail.",
          "error for a contract violation, with"),
    _text("max_conclusions_is_a_json_integer",
          ("instructions", "manifest_options", "in_code_options", "schema_max_conclusions"),
          "JSON integer written without a fraction or an exponent, 1 to 20, default 10",
          "(1 to 20, default 10)", "Default 10."),
    _text("characters_a_text_may_hold", INSTRUCTIONS,
          "Every text holds no control character (U+0000 to U+001F and U+007F to U+009F, so no line feed and no "
          "carriage return) and no lone surrogate. Other characters, such as the no-break space and the line and "
          "paragraph separators U+2028 and U+2029, are ordinary content.",
          "line breaks included", "U+001F, U+007F"),
    _text("characters_a_text_may_hold_in_the_request_schema", ("schema_text",),
          "No control character (U+0000 to U+001F and U+007F to U+009F, so no line feed and no carriage return) "
          "and no lone surrogate. Other characters, such as the no-break space and the line and paragraph "
          "separators U+2028 and U+2029, are ordinary content.",
          "line breaks included", "U+001F, U+007F"),
    _text("check_order_by_stage", INSTRUCTIONS,
          "The first failing check returns its code. Code 5 checks the number of conclusions once. From code 6 "
          "on, each rule runs over every conclusion before the next rule; codes 6 and 11 also check the summary, "
          "right after their own pass over the conclusions.",
          "From code 5 on"),
    _text("link_ids_resolve_by_kind", INSTRUCTIONS,
          "`unknown_reference`: a link's `output_id` is not a supplied result id, or its `assumption_id` is not a "
          "supplied premise id",
          "a link names an id that is not supplied"),
]
# fmt: on


@pytest.mark.parametrize("names,sentence,other_words", TEXT_CASES)
def test_public_texts_state_what_the_skill_does(texts, names, sentence, other_words):
    assert other_words
    for name in names:
        assert sentence in texts[name], name
        assert [words for words in other_words if words in texts[name]] == [], name
