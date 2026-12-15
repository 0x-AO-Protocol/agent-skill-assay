"""Bundle tests for finance/decision_risk_findings_draft_compiler.

The tests build synthetic requests from the fixtures of this bundle, or on
their own, and run the skill in this process; one test also runs the fixtures
in child processes with changed decimal settings. They read only files inside
the bundle and write nothing.
"""

import ast
import json
import os
import re
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

import jsonschema
import pytest
import yaml

BUNDLE = Path(__file__).resolve().parent
REPO_ROOT = BUNDLE.parents[2]
FIXTURES = BUNDLE / "fixtures"
REGISTRY_ID = "finance/decision_risk_findings_draft_compiler"
SG, CO, CG = (
    "scaffold_green_investment",
    "compile_operational",
    "compile_green_coverage",
)
CASES = (SG, CO, CG)
BUNDLE_FILES = frozenset(
    {
        "__init__.py",
        "card.json",
        "instructions.md",
        "manifest.yaml",
        "skill.py",
        "test_skill.py",
        "schemas/request.schema.json",
        "schemas/output.schema.json",
        "fixtures/card_ui_samples.json",
    }
    | {f"fixtures/{name}_params.json" for name in CASES}
    | {f"fixtures/expected_{name}.json" for name in CASES}
)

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
SERVED_ACTIVITIES = {"onet_release": "31.0", "ids": ["4.A.2.a.4.c.2"]}
PARAMETER_TYPES = {
    "action": "string",
    "decision": "object",
    "business_data": "array",
    "financial_data": "array",
    "data_sources": "array",
    "declared_risk_domains": "array",
    "declared_jurisdictions": "array",
    "engagement_scope": "object",
    "findings": "array",
    "coverage_exclusions": "array",
    "recommendations": "array",
}
IR, DUP, FIG = "INVALID_REQUEST", "DUPLICATE_KEY", "UNSUPPORTED_FIGURE"
SCOPE, COVER = "DOMAIN_OUT_OF_SCOPE", "COVERAGE_INCOMPLETE"
REF, IMPACT = "UNKNOWN_ITEM_REF", "IMPACT_NOT_COMPUTABLE"
NOT_PERMITTED = "RECOMMENDATIONS_NOT_PERMITTED"
ERROR_REASONS = {
    IR: (
        "parameters_not_object",
        "unknown_action",
        "unknown_key",
        "missing_field",
        "invalid_type",
        "invalid_value",
        "out_of_range",
        "size_cap",
        "field_not_allowed",
    ),
    DUP: ("duplicate_key",),
    "UNKNOWN_SOURCE": ("unknown_source",),
    SCOPE: ("domain_not_declared",),
    "JURISDICTION_OUT_OF_SCOPE": ("jurisdiction_not_declared",),
    REF: ("unknown_item_ref",),
    IMPACT: ("value_not_numeric", "unit_not_currency", "unit_mismatch"),
    COVER: ("category_unaddressed", "covered_and_excluded"),
    NOT_PERMITTED: ("recommendations_not_permitted",),
    FIG: (
        "non_ascii_digit",
        "unsupported_date",
        "unsupported_number",
        "unsupported_token",
        "unsupported_number_word",
    ),
}
FAULT_REASONS = {"INTERNAL_ERROR": ("internal_error",)}
CATEGORIES = (
    "policy_and_incentive_dependence",
    "technology_and_performance",
    "input_and_commodity_prices",
    "permitting_and_environmental_compliance",
    "offtake_and_demand",
    "transition_and_stranded_assets",
)


def read_json(path):
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def read_manifest():
    with open(BUNDLE / "manifest.yaml", "r", encoding="utf-8") as handle:
        return yaml.safe_load(handle)


PARAMS = {name: read_json(FIXTURES / f"{name}_params.json") for name in CASES}
EXPECTED = {name: read_json(FIXTURES / f"expected_{name}.json") for name in CASES}


@pytest.fixture(scope="module")
def module():
    from skills.finance.decision_risk_findings_draft_compiler import skill

    return skill


@pytest.fixture(scope="module")
def run(module):
    return module.DecisionRiskFindingsDraftCompilerSkill().execute


# --------------------------------------------------------------------------
# Request builders
# --------------------------------------------------------------------------

DROP = object()


def make(base, changes=None):
    """A copy of a request with each change applied.

    ``base`` names a fixture request or is a function that returns a request.
    A change maps a dotted path (list positions as numbers) to a value; DROP
    removes the entry, and a path ending in ".+" appends the value to a list.
    """
    params = base() if callable(base) else deepcopy(PARAMS[base])
    for dotted, value in (changes or {}).items():
        keys = [int(part) if part.isdigit() else part for part in dotted.split(".")]
        target = params
        for key in keys[:-1]:
            target = target[key]
        if keys[-1] == "+":
            target.append(deepcopy(value))
        elif value is DROP:
            del target[keys[-1]]
        else:
            target[keys[-1]] = deepcopy(value)
    return params


def own_request():
    """A compile request of its own whose one impact amount is 375000.00."""
    return {
        "action": "compile",
        "decision": {
            "kind": "investment",
            "title": "Replace the packaging line at the coastal plant",
            "summary": "Install a new packaging line and retire the old one.",
        },
        "business_data": [
            {
                "metric": "line_speed",
                "value": "140",
                "unit": "packs_per_minute",
                "source_ref": "plant_survey",
            }
        ],
        "financial_data": [
            {
                "metric": "approved_budget",
                "value": "1000000",
                "unit": "EUR",
                "source_ref": "capex_register",
            },
            {
                "metric": "revised_estimate",
                "value": "1375000",
                "unit": "EUR",
                "source_ref": "capex_register",
            },
        ],
        "data_sources": [
            {"source_ref": "plant_survey", "description": "Survey of the line."},
            {"source_ref": "capex_register", "description": "Approved spending."},
        ],
        "declared_risk_domains": ["construction", "market"],
        "declared_jurisdictions": ["FR"],
        "engagement_scope": {
            "recommendations_permitted": False,
            "scope_reference": "ENG-2027-114",
        },
        "findings": [
            {
                "risk_label": "budget_overrun",
                "domain": "construction",
                "jurisdiction": "FR",
                "description": "Costs could rise above the approved budget.",
                "likelihood_band": "medium",
                "impact": {
                    "method": "difference",
                    "item_ref": "F2",
                    "item_ref_b": "F1",
                },
                "mitigants": [],
                "assumptions": ["The revised estimate holds."],
            }
        ],
    }


def items(count, source="ap_dashboard"):
    return [
        {
            "metric": "metric_%d" % n,
            "value": "10",
            "unit": "units",
            "source_ref": source,
        }
        for n in range(count)
    ]


def sources(count):
    filler = [
        {"source_ref": "src_%d" % n, "description": "Filler source."}
        for n in range(count - 2)
    ]
    return PARAMS[CO]["data_sources"] + filler


def domains(count):
    return ["operational", "liquidity"] + ["domain_%02d" % n for n in range(count - 2)]


def jurisdictions(count):
    codes = [a + b for a in "ABCDEFGH" for b in "ABCDEFGH"]
    return ["US"] + codes[: count - 1]


def findings(count):
    base = PARAMS[CO]["findings"][1]
    return [dict(deepcopy(base), risk_label="risk_%03d" % n) for n in range(count)]


def all_excluded(count):
    """The coverage request with no finding category and ``count`` exclusions."""
    reason = "Not relevant to this site."
    exclusions = [
        {"category": CATEGORIES[n % 6], "reason": reason} for n in range(count)
    ]
    return make(
        CG,
        {
            "findings.0.green_category": DROP,
            "findings.1.green_category": DROP,
            "coverage_exclusions": exclusions,
        },
    )


def error_of(output):
    assert output["status"] == "error", output
    assert set(output) == {"status", "error"}
    assert set(output["error"]) == {"code", "detail"}
    return output["error"]["code"], output["error"]["detail"]


def canonical(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _rejects(run, base, changes, code, reason, path, **extra):
    detail = {"reason": reason, "path": path, **extra}
    assert error_of(run(make(base, changes))) == (code, detail)


def _completes(run, base, changes=None):
    output = run(make(base, changes))
    assert output["status"] == "completed", output.get("error")
    return output


SOURCE_0 = PARAMS[CO]["data_sources"][0]
FINANCIAL = PARAMS[CO]["financial_data"]
EXCLUSION_0 = PARAMS[CG]["coverage_exclusions"][0]
NOT_ALLOWED = {"engagement_scope.recommendations_permitted": False}
D0 = "findings.0.description"
P0 = "findings[0].description"


# --------------------------------------------------------------------------
# Bundle, manifest and card
# --------------------------------------------------------------------------


def test_bundle_file_set_is_exact():
    found = {
        path.relative_to(BUNDLE).as_posix()
        for path in BUNDLE.rglob("*")
        if path.is_file() and "__pycache__" not in path.parts
    }
    assert found == BUNDLE_FILES


def test_manifest_carries_the_standard_profile_fields():
    manifest = read_manifest()
    assert manifest["name"] == REGISTRY_ID
    assert manifest["version"] == "0.1.0"
    assert manifest["category"] == "finance"
    assert manifest["trust_tier"] == "L0"
    assert manifest["issuer"] == ISSUER
    assert manifest["economic_effect"] == ECONOMIC_EFFECT
    assert manifest["norm_version"] == "norms-1.0.0"
    provenance = manifest["provenance"]
    assert list(provenance) == ["anchor", "content_sha256", "authored_on"]
    assert provenance["anchor"] == "repository"
    assert re.fullmatch("[0-9a-f]{64}", provenance["content_sha256"], re.ASCII)
    day = provenance["authored_on"]
    assert re.fullmatch("[0-9]{4}-[0-9]{2}-[0-9]{2}", day, re.ASCII)
    assert "env_vars" not in manifest
    assert "requirements" not in manifest
    assert "output" not in manifest
    outputs = {"status", "item_table", "findings", "coverage", "data_lineage"}
    assert set(manifest["outputs"]) >= outputs
    first = re.match("(.+?[.!?])(?= |$)", manifest["short_description"], re.ASCII)
    assert sum(first.group(1).count(mark) for mark in ".!?") == 1


def test_manifest_origin_is_ao_standard():
    assert read_manifest()["origin"] == "ao_standard"


def test_manifest_lists_the_served_activities():
    assert read_manifest()["serves_dwa"] == SERVED_ACTIVITIES


def test_manifest_constitution_has_two_to_five_numbered_lines():
    lines = [line for line in read_manifest()["constitution"].split("\n") if line]
    assert 2 <= len(lines) <= 5
    for number, line in enumerate(lines, 1):
        assert line.startswith(f"{number}. ") and len(line) > 10


def test_manifest_parameters_are_flat():
    parameters = read_manifest()["parameters"]
    assert parameters["type"] == "object"
    assert parameters["required"] == ["action"]
    assert parameters["additionalProperties"] is False
    properties = parameters["properties"]
    assert list(properties) == list(PARAMETER_TYPES)
    for name, schema in properties.items():
        keys = {"type", "description"} | ({"enum"} if name == "action" else set())
        assert set(schema) == keys, name
        assert schema["type"] == PARAMETER_TYPES[name]
        assert isinstance(schema["description"], str) and schema["description"]
    assert properties["action"]["enum"] == ["scaffold", "compile"]


def test_manifest_matches_the_skill_constant(module):
    manifest = read_manifest()
    assert module.MANIFEST == {
        "name": manifest["name"],
        "version": manifest["version"],
        "parameters": manifest["parameters"],
    }


@pytest.mark.parametrize("name", CASES)
def test_every_params_fixture_passes_parameter_validation(module, name):
    skill = module.DecisionRiskFindingsDraftCompilerSkill()
    assert skill.validate_params(make(name)) is True


def test_card_issuer_and_fields_match():
    card = read_json(BUNDLE / "card.json")
    manifest = read_manifest()
    assert card["issuer"] == manifest["issuer"]
    assert card["name"] == "Decision Risk Findings Draft Compiler"
    assert card["description"] == manifest["short_description"]
    sample = read_json(FIXTURES / "card_ui_samples.json")
    assert card["ui_schema"]["type"] == "card"
    keys = [field["key"] for field in card["ui_schema"]["fields"]]
    labelled = ["status", "document_status", "review_state", "conclusion_mode"]
    assert keys == labelled + ["decision_title"]
    for field in card["ui_schema"]["fields"]:
        assert field["key"] in sample and field["label"], field


def test_card_sample_equals_the_output_of_its_params_fixture(run):
    sample = read_json(FIXTURES / "card_ui_samples.json")
    assert canonical(sample) == canonical(run(make(CO)))


def test_actions_are_exactly_the_published_set(module):
    assert module.ACTIONS == ("scaffold", "compile")
    enum = read_manifest()["parameters"]["properties"]["action"]["enum"]
    assert enum == list(module.ACTIONS)


def test_error_registry_is_closed_and_final(module):
    assert module.ERROR_REGISTRY == ERROR_REASONS
    assert module.FAULT_REGISTRY == FAULT_REASONS


# --------------------------------------------------------------------------
# What the bundle texts state
# --------------------------------------------------------------------------


def read_text(name):
    with open(BUNDLE / name, "r", encoding="utf-8") as handle:
        return handle.read()


def collapsed(text):
    """The text with each run of spaces and line breaks made one space."""
    return " ".join(text.split())


def _instructions():
    return read_text("instructions.md")


def _status_description():
    return read_manifest()["outputs"]["status"]["description"]


def _text_description():
    schema = read_json(BUNDLE / "schemas" / "request.schema.json")
    return schema["$defs"]["text"]["description"]


def _canonical_docstring():
    from skills.finance.decision_risk_findings_draft_compiler import skill

    return skill._canonical.__doc__


def _impact_docstring():
    from skills.finance.decision_risk_findings_draft_compiler import skill

    return skill._impact.__doc__


# Each statement once, worded as the code behaves, with the words it replaces.
# fmt: off
STATEMENTS = [
    pytest.param(
        _status_description,
        "completed for a successful run; error for a contract violation (a code from the error registry) or an "
        "internal fault (INTERNAL_ERROR).",
        "completed for a successful run; error for a contract violation.",
        id="error-status",
    ),
    pytest.param(
        _instructions,
        "The `impact` names an `item_ref` whose value is numeric and whose unit is a currency code, and a `method`: "
        "`as_stated` (the absolute value), `share_of` with a `fraction` (a string whose whole value matches "
        r"`0\.[0-9]{1,4}|1(?:\.0{1,4})?` and is not zero; the absolute value times the fraction) or `difference` "
        "with an `item_ref_b` whose value is numeric and whose unit is the same currency code (the absolute "
        "difference).",
        "or `difference` with an `item_ref_b` in the same currency (the absolute difference).",
        id="second-item-of-a-difference",
    ),
    pytest.param(
        _instructions,
        "A figure is supported when it comes from the decision's `title` or `summary`, from the `value`, `metric`, "
        "`unit` or `period` of the finding's evidence items (the impact item, `item_ref_b` and the cited items), from "
        "the impact amount, the `fraction` or the fraction times 100, or when the whole word is an item reference, a "
        "`source_ref`, a `risk_label` or a declared domain; inside a longer word, an identifier supports only a lone "
        "token as below.",
        "or when it is an item reference, a `source_ref`, a `risk_label` or a declared domain.",
        id="identifiers",
    ),
    pytest.param(
        _instructions,
        "7. no repeat within its own list: a `source_ref` among the sources, a domain or a jurisdiction among the "
        "declared ones, a `risk_label` among the findings, a category among the exclusions, or a cited reference "
        "within a finding (`DUPLICATE_KEY`);",
        "7. no repeated `source_ref`, domain, jurisdiction, `risk_label`, excluded category or cited reference within "
        "a finding (`DUPLICATE_KEY`);",
        id="repeated-keys",
    ),
    pytest.param(
        _instructions,
        "6. every field's shape, pattern, enum, range and text cap (checks 1 to 6 return `INVALID_REQUEST`);",
        "6. every field's shape, pattern, enum, range and text cap;",
        id="code-of-checks-1-to-6",
    ),
    pytest.param(
        _instructions,
        "9. `findings`, `coverage_exclusions` and `recommendations` only with `compile`, and `coverage_exclusions` "
        "only when the categories are required (`INVALID_REQUEST`, reason `field_not_allowed`);",
        "9. `findings`, `coverage_exclusions` and `recommendations` only with `compile`, and `coverage_exclusions` "
        "only when the categories are required (`field_not_allowed`);",
        id="code-of-fields-allowed",
    ),
    pytest.param(
        _instructions,
        "11. with `compile`, each category in fixed order: covered and excluded, then neither "
        "(`COVERAGE_INCOMPLETE`);",
        "11. each category in fixed order: covered and excluded, then neither (`COVERAGE_INCOMPLETE`);",
        id="coverage-check-runs-with-compile",
    ),
    pytest.param(
        _canonical_docstring,
        "Commas removed, leading zeros dropped (one kept), trailing fraction zeros dropped, and a point with no "
        "digit after it dropped.",
        "Commas removed, leading zeros dropped (one kept), trailing fraction zeros dropped.",
        id="canonical-number-docstring",
    ),
    pytest.param(
        _instructions,
        "Texts must not be blank, may hold no control character except line feed, and may hold no surrogate code "
        "point (U+D800 to U+DFFF).",
        "Texts must not be blank and may hold no control character except line feed.",
        id="text-rule",
    ),
    pytest.param(
        _text_description,
        "Not blank; no control character other than line feed; no surrogate code point (U+D800 to U+DFFF).",
        "Not blank; no control character other than line feed.",
        id="text-rule-in-the-schema",
    ),
    pytest.param(
        lambda: read_manifest()["constitution"],
        "4. Require, with compile, each green-technology category to be covered or excluded when the declared domains "
        "call for it, refuse recommendations the engagement does not permit, and return every successful result as a "
        "draft awaiting practitioner review.",
        (
            "4. Require each green-technology category",
            "and return every result as a draft awaiting practitioner review.",
        ),
        id="constitution-action-scope",
    ),
    pytest.param(
        lambda: re.sub("\n *# ", " ", read_text("skill.py")),
        "Every amount goes through this private context; the thread's decimal context is never changed. Every "
        "field is set, so no value depends on the thread's decimal context or on the module defaults.",
        "the thread's decimal context is never read or changed.",
        id="decimal-context-comment",
    ),
    pytest.param(
        _impact_docstring,
        "The amount (the absolute value, that times the fraction, or the absolute difference), half up to the cent, "
        "and the basis.",
        "The amount from the absolute value(s), half up to the cent, and the basis.",
        id="impact-amount-docstring",
    ),
    pytest.param(
        _instructions,
        "With a code from the error registry, the detail carries `reason`, `path` and, for a size cap, `limit`, or, "
        "for coverage, the `category`; it never repeats your text. The fault code `INTERNAL_ERROR` is not a contract "
        "violation; its `detail` holds only `reason` and `exception`. An unexpected internal fault returns it, with "
        "the reason `internal_error` and the exception class name.",
        (
            "The detail carries `reason`, `path` and, for a size cap, `limit`, or, for coverage, the `category`; it "
            "never repeats your text.",
            "An unexpected internal fault returns `INTERNAL_ERROR` with the exception class name only.",
        ),
        id="error-detail",
    ),
    pytest.param(
        _instructions,
        "Those texts are read by the same steps, except that the decimal-digit check below applies to the "
        "description only.",
        "Those texts are read the same way.",
        id="admitted-texts-read",
    ),
    pytest.param(
        _instructions,
        "A decimal digit other than `0`-`9` in the description fails, even when an admitted text holds it.",
        "- A decimal digit other than `0`-`9` fails. The rest is read in words",
        id="other-decimal-digits",
    ),
]
# fmt: on


@pytest.mark.parametrize(("read", "statement", "replaced"), STATEMENTS)
def test_bundle_texts_state_what_the_code_does(read, statement, replaced):
    text = collapsed(read())
    assert collapsed(statement) in text
    for old in replaced if isinstance(replaced, tuple) else (replaced,):
        assert collapsed(old) not in text


# --------------------------------------------------------------------------
# The worked examples
# --------------------------------------------------------------------------


def test_scaffold_for_a_green_technology_investment(run):
    output = run(make(SG))
    assert canonical(output) == canonical(EXPECTED[SG])
    assert output["coverage_categories"] == list(CATEGORIES)


def test_compile_operational_decision_with_recommendations(run):
    output = run(make(CO))
    assert canonical(output) == canonical(EXPECTED[CO])
    assert output["conclusion_mode"] == "recommendations_included"


def test_compile_green_technology_coverage(run):
    output = run(make(CG))
    assert canonical(output) == canonical(EXPECTED[CG])
    assert [row["status"] for row in output["coverage"]] == ["finding"] * 2 + [
        "not_applicable"
    ] * 4


@pytest.mark.parametrize("name", CASES)
def test_reference_fixtures_match_expected_outputs(run, name):
    params = make(name)
    before = canonical(params)
    for _ in range(2):
        assert canonical(run(params)) == canonical(EXPECTED[name])
    assert canonical(params) == before


def case(name, base, changes, code, reason, path, **extra):
    return pytest.param(
        base, changes, code, {"reason": reason, "path": path, **extra}, id=name
    )


SHARE_ON_B1 = {"method": "share_of", "item_ref": "B1", "fraction": "0.1"}
TAIL = "transition_and_stranded_assets"
# fmt: off
PUBLISHED_INVALID = [
    case("finding-outside-the-declared-domains", CO, {"findings.0.domain": "reputational"}, SCOPE,
         "domain_not_declared", "findings[0].domain"),
    case("recommendations-without-permission", CO, NOT_ALLOWED, NOT_PERMITTED, "recommendations_not_permitted",
         "recommendations"),
    case("unaddressed-category", CG, {"coverage_exclusions.3": DROP}, COVER, "category_unaddressed",
         "coverage_exclusions", category=TAIL),
    case("data-item-with-an-unknown-source", CO, {"financial_data.0.source_ref": "board_pack"}, "UNKNOWN_SOURCE",
         "unknown_source", "financial_data[0].source_ref"),
    case("impact-on-a-non-currency-item", CG, {"findings.0.impact": SHARE_ON_B1}, IMPACT, "unit_not_currency",
         "findings[0].impact.item_ref"),
    case("lower-case-jurisdiction", CO, {"declared_jurisdictions": ["us"]}, IR, "invalid_value",
         "declared_jurisdictions[0]"),
    case("finding-outside-the-declared-jurisdictions", CO, {"findings.1.jurisdiction": "CA"},
         "JURISDICTION_OUT_OF_SCOPE", "jurisdiction_not_declared", "findings[1].jurisdiction"),
    case("json-number-value", CO, {"financial_data.0.value": 1200000}, IR, "invalid_type",
         "financial_data[0].value"),
]
# fmt: on


@pytest.mark.parametrize(("base", "changes", "code", "detail"), PUBLISHED_INVALID)
def test_published_invalid_requests_are_rejected(run, base, changes, code, detail):
    output = run(make(base, changes))
    assert output == {"status": "error", "error": {"code": code, "detail": detail}}


# --------------------------------------------------------------------------
# Item table, impacts and arithmetic
# --------------------------------------------------------------------------


def test_item_references_follow_input_positions(run):
    params = make(SG, {"business_data": items(3, "tech_due_diligence")})
    first = run(params)
    rows = first["item_table"]
    assert [row["item_ref"] for row in rows] == ["B1", "B2", "B3", "F1", "F2"]
    assert [row["group"] for row in rows] == ["business"] * 3 + ["financial"] * 2
    assert [row["metric"] for row in rows[:3]] == ["metric_0", "metric_1", "metric_2"]
    assert [row["period"] for row in rows] == [None, None, None, "2028", "2027"]
    assert canonical(run(params)) == canonical(first)


NUMERIC = [
    "0",
    "-0",
    "12.5",
    "-0.000001",
    "123456789012345678",
    "999999999999999999.999999",
]
NOT_NUMERIC = [
    "1e3",
    "01",
    "1.",
    ".5",
    "1234567890123456789",
    "1.1234567",
    " 12",
    "12 ",
    "+12",
    "1,000",
    "１２",
    "--1",
    "-",
    "NaN",
    "Infinity",
    "0x10",
    "1_000",
]
CURRENCY = ["EUR", "USD", "XAU"]
NOT_CURRENCY = ["eur", "EURO", "EU", "€", "E1R", "ＥＵＲ", " EUR"]
FLAG_CASES = (
    [pytest.param("value", v, "numeric", True, id=f"numeric-{v}") for v in NUMERIC]
    + [
        pytest.param("value", v, "numeric", False, id=f"not-numeric-{v}")
        for v in NOT_NUMERIC
    ]
    + [
        pytest.param("unit", u, "currency_coded", True, id=f"currency-{u}")
        for u in CURRENCY
    ]
    + [
        pytest.param("unit", u, "currency_coded", False, id=f"not-currency-{u}")
        for u in NOT_CURRENCY
    ]
)


@pytest.mark.parametrize(("field", "text", "flag", "expected"), FLAG_CASES)
def test_item_table_flags_follow_the_value_and_unit_grammars(
    run, field, text, flag, expected
):
    output = _completes(run, SG, {f"business_data.0.{field}": text})
    row = output["item_table"][0]
    assert row[field] == text
    assert row[flag] is expected


AS_STATED_F2 = {"method": "as_stated", "item_ref": "F2"}
DIFF_F1_F2 = {"method": "difference", "item_ref": "F1", "item_ref_b": "F2"}
DIFF_F2_F1 = {"method": "difference", "item_ref": "F2", "item_ref_b": "F1"}
SAVING = "annual_processing_saving, USD, source cost_model"
F1_BASIS = "F1 (annual_processing_saving, source cost_model)"
F2_BASIS = "F2 (transition_project_cost, source cost_model)"


@pytest.mark.parametrize(
    ("impact", "amount", "basis"),
    [
        pytest.param(
            AS_STATED_F2,
            "750000.00",
            "F2 as stated (transition_project_cost, USD, source cost_model)",
            id="as-stated",
        ),
        pytest.param(
            {"method": "share_of", "item_ref": "F1", "fraction": "0.25"},
            "300000.00",
            f"0.25 of F1 ({SAVING})",
            id="share-of",
        ),
        pytest.param(
            DIFF_F1_F2,
            "450000.00",
            f"Difference between {F1_BASIS} and {F2_BASIS}, USD",
            id="difference",
        ),
        pytest.param(
            DIFF_F2_F1,
            "450000.00",
            f"Difference between {F2_BASIS} and {F1_BASIS}, USD",
            id="difference-reversed",
        ),
    ],
)
def test_impact_methods(run, impact, amount, basis):
    output = _completes(run, CO, {"findings.0.impact": impact})
    estimate = output["findings"][0]["impact_estimate"]
    method = impact["method"]
    assert estimate == {
        "amount": amount,
        "currency": "USD",
        "method": method,
        "basis": basis,
    }


@pytest.mark.parametrize(
    ("changes", "position", "amount"),
    [
        pytest.param(
            {"financial_data.0.value": "-1200000"}, 0, "300000.00", id="share"
        ),
        pytest.param(
            {"financial_data.1.value": "-750000"}, 1, "750000.00", id="stated"
        ),
        pytest.param({"financial_data.1.value": "-0"}, 1, "0.00", id="negative-zero"),
        pytest.param(
            {
                "financial_data.0.value": "-100",
                "financial_data.1.value": "50",
                "findings.0.impact": DIFF_F1_F2,
            },
            0,
            "150.00",
            id="difference",
        ),
    ],
)
def test_impact_of_negative_values(run, changes, position, amount):
    output = _completes(run, CO, changes)
    assert output["findings"][position]["impact_estimate"]["amount"] == amount


def _share(value, fraction):
    return {"financial_data.0.value": value, "findings.0.impact.fraction": fraction}


BIG = "999999999999999999.999999"


@pytest.mark.parametrize(
    ("changes", "position", "amount"),
    [
        pytest.param({"financial_data.1.value": "0.005"}, 1, "0.01", id="half-cent-up"),
        pytest.param({"financial_data.1.value": "0.004"}, 1, "0.00", id="below-half"),
        pytest.param({"financial_data.1.value": "2.675"}, 1, "2.68", id="binary-trap"),
        pytest.param({"financial_data.1.value": "-2.675"}, 1, "2.68", id="negative"),
        pytest.param(
            {"financial_data.1.value": BIG}, 1, "1000000000000000000.00", id="largest"
        ),
        pytest.param(_share("0.01", "0.5"), 0, "0.01", id="share-half-cent"),
        pytest.param(_share("1000000.000001", "0.3333"), 0, "333300.00", id="share"),
        pytest.param(_share(BIG, "0.9999"), 0, "999900000000000000.00", id="share-big"),
    ],
)
def test_impact_rounds_half_up_at_the_cent(run, changes, position, amount):
    output = _completes(run, CO, changes)
    assert output["findings"][position]["impact_estimate"]["amount"] == amount


@pytest.mark.parametrize(
    ("fraction", "amount", "reason"),
    [
        pytest.param("0.0001", "120.00", None, id="smallest"),
        pytest.param("1.0000", "1200000.00", None, id="one-with-zeros"),
        pytest.param("1", "1200000.00", None, id="one"),
        pytest.param("0.5", "600000.00", None, id="half"),
        pytest.param("0", None, "invalid_value", id="zero-without-point"),
        pytest.param("0.0", None, "out_of_range", id="zero"),
        pytest.param("0.0000", None, "out_of_range", id="zero-four-places"),
        pytest.param("1.1", None, "invalid_value", id="above-one"),
        pytest.param("1.5", None, "invalid_value", id="one-and-a-half"),
        pytest.param("0.12345", None, "invalid_value", id="five-places"),
        pytest.param(".5", None, "invalid_value", id="no-leading-digit"),
        pytest.param("1.00000", None, "invalid_value", id="one-five-places"),
        pytest.param("0.5 ", None, "invalid_value", id="trailing-space"),
    ],
)
def test_fraction_bounds(run, fraction, amount, reason):
    changes = {"findings.0.impact.fraction": fraction}
    if reason is not None:
        _rejects(run, CO, changes, IR, reason, "findings[0].impact.fraction")
    else:
        output = _completes(run, CO, changes)
        estimate = output["findings"][0]["impact_estimate"]
        assert estimate["amount"] == amount
        assert estimate["basis"] == f"{fraction} of F1 ({SAVING})"


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        pytest.param({}, None, id="equal-units"),
        pytest.param({"financial_data.1.unit": "EUR"}, "unit_mismatch", id="other"),
        pytest.param(
            {"financial_data.0.unit": "EUR"}, "unit_mismatch", id="first-other"
        ),
        pytest.param({"financial_data.1.unit": "tonnes"}, "unit_not_currency", id="b"),
        pytest.param(
            {"financial_data.1.value": "pending"}, "value_not_numeric", id="v"
        ),
    ],
)
def test_difference_needs_equal_currency_units(run, changes, reason):
    changes = {**changes, "findings.0.impact": DIFF_F1_F2}
    if reason is None:
        assert _completes(run, CO, changes)["findings"][0]["impact_estimate"]
    else:
        _rejects(run, CO, changes, IMPACT, reason, "findings[0].impact.item_ref_b")


def test_difference_of_an_item_with_itself_is_zero(run):
    impact = {"method": "difference", "item_ref": "F1", "item_ref_b": "F1"}
    finding = _completes(run, CO, {"findings.0.impact": impact})["findings"][0]
    assert finding["impact_estimate"] == {
        "amount": "0.00",
        "currency": "USD",
        "method": "difference",
        "basis": f"Difference between {F1_BASIS} and {F1_BASIS}, USD",
    }
    assert finding["evidence_item_refs"] == ["F1", "B1"]
    assert finding["lineage_refs"] == ["L1", "L2"]


# --------------------------------------------------------------------------
# Lineage, assumptions, coverage and the conclusion
# --------------------------------------------------------------------------

SPONSOR, ENGINEER = "sponsor_plan", "tech_due_diligence"
EXTRA_SAVING = {
    "metric": "annual_processing_saving",
    "value": "5000",
    "unit": "USD",
    "source_ref": "cost_model",
}
# fmt: off
LINEAGE_CASES = [
    pytest.param(
        CG,
        {"findings.0.impact": AS_STATED_F2, "findings.0.cited_item_refs": ["B1", "F1"],
         "findings.0.assumptions": ["First premise holds.", "Second premise holds."],
         "findings.1.cited_item_refs": ["F2", "F1"]},
        [(["F2", "B1", "F1"], ["L1", "L2"], ["A1", "A2"]), (["F1", "F2"], ["L1"], ["A3"])],
        [(SPONSOR, ["capex_budget", "projected_ebitda"]), (ENGINEER, ["expected_capacity_factor"])],
        id="shared-sources-and-numbering",
    ),
    pytest.param(
        CO,
        {"business_data.0.unit": "USD", "findings.0.impact": {"method": "as_stated", "item_ref": "B1"},
         "findings.0.cited_item_refs": ["F1"]},
        [(["B1", "F1"], ["L1", "L2"], ["A1"]), (["F2"], ["L2"], ["A2"])],
        [("ap_dashboard", ["invoices_per_month"]),
         ("cost_model", ["annual_processing_saving", "transition_project_cost"])],
        id="first-use-order",
    ),
    pytest.param(
        CO,
        {"financial_data.+": EXTRA_SAVING, "findings.1.cited_item_refs": ["F3"]},
        [(["F1", "B1"], ["L1", "L2"], ["A1"]), (["F2", "F3"], ["L1"], ["A2"])],
        [("cost_model", ["annual_processing_saving", "transition_project_cost"]),
         ("ap_dashboard", ["invoices_per_month"])],
        id="repeated-metric",
    ),
]
# fmt: on


@pytest.mark.parametrize(("base", "changes", "per_finding", "rows"), LINEAGE_CASES)
def test_lineage_and_assumption_numbering(run, base, changes, per_finding, rows):
    params = make(base, changes)
    output = _completes(run, base, changes)
    assert len(output["findings"]) == len(per_finding)
    for finding, (evidence, lineage, assumption_refs) in zip(
        output["findings"], per_finding
    ):
        assert finding["evidence_item_refs"] == evidence
        assert finding["lineage_refs"] == lineage
        assert finding["assumption_refs"] == assumption_refs
    expected = [
        {"lineage_ref": "L%d" % n, "source_ref": source, "fields_used": fields}
        for n, (source, fields) in enumerate(rows, 1)
    ]
    assert output["data_lineage"] == expected
    log = [
        (statement, finding["risk_label"])
        for finding in params["findings"]
        for statement in finding["assumptions"]
    ]
    assert output["assumptions_log"] == [
        {"assumption_ref": "A%d" % n, "statement": text, "applies_to": label}
        for n, (text, label) in enumerate(log, 1)
    ]


POLICY_EXCLUSION = {
    "category": "policy_and_incentive_dependence",
    "reason": "No support scheme applies to this site.",
}
EXCLUDED = ["not_applicable"] * 4
# fmt: off
COVERAGE_CASES = [
    pytest.param(CG, {}, ["finding"] * 2 + EXCLUDED, id="required-by-clean-technology"),
    pytest.param(CG, {"declared_risk_domains": ["environmental", "regulatory", "market"],
                      "findings.0.domain": "environmental"}, ["finding"] * 2 + EXCLUDED,
                 id="required-by-environmental-alone"),
    pytest.param(CG, {"declared_risk_domains": ["technology", "regulatory", "market"],
                      "findings.0.domain": "technology", "coverage_exclusions": DROP}, None, id="not-required"),
    pytest.param(CG, {"findings.1.green_category": "technology_and_performance",
                      "coverage_exclusions.+": POLICY_EXCLUSION},
                 ["not_applicable", "finding"] + EXCLUDED, id="two-findings-in-one-category"),
    pytest.param(CG, {"coverage_exclusions": PARAMS[CG]["coverage_exclusions"][::-1]}, ["finding"] * 2 + EXCLUDED,
                 id="exclusions-in-any-order"),
    pytest.param(lambda: all_excluded(6), {}, ["not_applicable"] * 6, id="all-excluded"),
]
# fmt: on


@pytest.mark.parametrize(("base", "changes", "statuses"), COVERAGE_CASES)
def test_coverage_requirement_and_states(run, base, changes, statuses):
    params = make(base, changes)
    output = _completes(run, base, changes)
    assert output["coverage_required"] is (statuses is not None)
    if statuses is None:
        assert output["coverage"] == []
        assert [f["green_category"] for f in output["findings"]] == list(
            CATEGORIES[1::-1]
        )
        return
    assert [row["category"] for row in output["coverage"]] == list(CATEGORIES)
    assert [row["status"] for row in output["coverage"]] == statuses
    reasons = {e["category"]: e["reason"] for e in params["coverage_exclusions"]}
    for row in output["coverage"]:
        labels = [
            f["risk_label"]
            for f in params["findings"]
            if f.get("green_category") == row["category"]
        ]
        assert row["finding_labels"] == labels
        assert row["reason"] == (None if labels else reasons[row["category"]])


@pytest.mark.parametrize(
    ("declared", "required"),
    [
        pytest.param(["clean_technology", "regulatory", "market"], True, id="clean"),
        pytest.param(["environmental"], True, id="environmental"),
        pytest.param(["regulatory", "market"], False, id="neither"),
        pytest.param(["clean_technologies", "environment"], False, id="near-names"),
    ],
)
def test_scaffold_lists_categories_only_when_coverage_is_required(
    run, declared, required
):
    output = _completes(run, SG, {"declared_risk_domains": declared})
    assert list(output) == list(EXPECTED[SG])
    assert output["coverage_required"] is required
    assert output["coverage_categories"] == (list(CATEGORIES) if required else [])
    assert output["declared_risk_domains"] == declared


@pytest.mark.parametrize(("permitted", "cap"), [(False, 0), (True, 50)])
def test_scaffold_caps_follow_the_permission(run, permitted, cap):
    changes = {"engagement_scope.recommendations_permitted": permitted}
    output = _completes(run, SG, changes)
    assert output["recommendations_permitted"] is permitted
    assert output["caps"] == {**EXPECTED[SG]["caps"], "recommendations": cap}


RECOMMENDATIONS = PARAMS[CO]["recommendations"]


@pytest.mark.parametrize(
    ("changes", "mode", "echoed"),
    [
        pytest.param({}, "recommendations_included", RECOMMENDATIONS, id="supplied"),
        pytest.param({"recommendations": []}, "analysis_only", [], id="empty"),
        pytest.param({"recommendations": DROP}, "analysis_only", [], id="absent"),
        pytest.param(
            {**NOT_ALLOWED, "recommendations": []},
            "analysis_only",
            [],
            id="not-permitted-empty",
        ),
        pytest.param(
            {**NOT_ALLOWED, "recommendations": DROP},
            "analysis_only",
            [],
            id="not-permitted-absent",
        ),
    ],
)
def test_conclusion_mode_follows_supplied_recommendations(run, changes, mode, echoed):
    output = _completes(run, CO, changes)
    assert output["conclusion_mode"] == mode
    assert output["recommendations"] == echoed


def test_domains_without_findings_keep_the_declared_order(run):
    declared = ["market", "operational", "credit", "liquidity", "legal"]
    output = _completes(run, CO, {"declared_risk_domains": declared})
    assert output["domains_without_findings"] == ["market", "credit", "legal"]


# --------------------------------------------------------------------------
# The figure rule on finding descriptions
# --------------------------------------------------------------------------

UNSUPPORTED = [
    ("full-width-digit", "Payments slip by ２ weeks.", "non_ascii_digit"),
    ("arabic-indic-digit", "Payments slip by ٣ weeks.", "non_ascii_digit"),
    ("number", "Payments slip by 9 weeks.", "unsupported_number"),
    ("date", "Payments slip from 2027-02-14.", "unsupported_date"),
    ("token-5M", "A backlog worth 5M builds up.", "unsupported_token"),
    ("token-3x", "Queries rise 3x during the move.", "unsupported_token"),
    ("token-units", "A backlog of 48200units builds.", "unsupported_token"),
    ("token-FY2027", "Delays run into the FY2027 close.", "unsupported_token"),
    ("token-8e3", "About 8e3 invoices wait.", "unsupported_token"),
    ("number-word", "Payments slip by three weeks.", "unsupported_number_word"),
]


@pytest.mark.parametrize(
    ("text", "reason"),
    [pytest.param(text, reason, id=label) for label, text, reason in UNSUPPORTED],
)
def test_figure_rule_rejects_each_unsupported_form(run, text, reason):
    _rejects(run, CO, {D0: text}, FIG, reason, P0)


SOURCE_2027 = {
    "business_data.0.source_ref": "ap_2027",
    "data_sources.0.source_ref": "ap_2027",
}
# fmt: off
ADMITTED = [
    ("evidence-value", {}, "Up to 1,200,000 of savings is at risk."),
    ("cited-item-value", {}, "Backlogs grow above 18000 invoices."),
    ("evidence-metric", {"financial_data.0.metric": "saving_q3"}, "The saving_q3 line slips."),
    ("evidence-unit", {"business_data.0.unit": "boxes of 12"}, "Each box holds 12 invoices."),
    ("evidence-period", {}, "Savings start in 2028."),
    ("evidence-period-date", {"financial_data.0.period": "2028-06-30"}, "Savings start on 2028-06-30."),
    ("impact-amount", {}, "Up to 300,000 of the saving is lost."),
    ("fraction", {}, "About 0.25 of the saving is lost."),
    ("fraction-times-100", {}, "About 25% of the saving is lost."),
    ("decision-title", {"decision.title": "Phase 2 of the invoice move"}, "Phase 2 slows payments."),
    ("decision-summary", {"decision.summary": "Close 4 regional desks and move the work."}, "The 4 desks close first."),
    ("summary-number-word", {"decision.summary": "Close two regional desks and move the work."},
     "The TWO desks close first."),
    ("item-reference", {}, "Unlike F2, the saving slips."),
    ("source-reference", SOURCE_2027, "Per ap_2027, volumes are high."),
    ("risk-label", {"findings.1.risk_label": "cash_q3"}, "Unlike cash_q3, payments slow."),
    ("declared-domain", {"declared_risk_domains.+": "tier_2"}, "This is not a tier_2 risk."),
]
# fmt: on


@pytest.mark.parametrize(
    ("changes", "text"),
    [pytest.param(changes, text, id=label) for label, changes, text in ADMITTED],
)
def test_figure_rule_accepts_each_admitted_source(run, changes, text):
    output = _completes(run, CO, {**changes, D0: text})
    assert output["findings"][0]["description"] == text


def test_figure_in_a_non_evidence_item_is_not_admitted(run):
    changes = {D0: "Costs of 750,000 come first."}
    _rejects(run, CO, changes, FIG, "unsupported_number", P0)
    changes["findings.0.cited_item_refs.+"] = "F2"
    assert _completes(run, CO, changes)["findings"][0]["evidence_item_refs"] == [
        "F1",
        "B1",
        "F2",
    ]


@pytest.mark.parametrize(
    ("figure", "supported"),
    [
        pytest.param("375,000", True, id="grouped"),
        pytest.param("375000", True, id="plain"),
        pytest.param("375000.00", True, id="trailing-zeros"),
        pytest.param("0375000", True, id="leading-zero"),
        pytest.param("375000.", True, id="point-without-digits"),
        pytest.param("-375,000", True, id="sign-is-not-part"),
        pytest.param("1,375,000", True, id="evidence-value"),
        pytest.param("375,000.50", False, id="other-fraction"),
        pytest.param("37,5000", False, id="bad-grouping"),
        pytest.param("375,001", False, id="other-number"),
    ],
)
def test_equal_number_forms_match(run, figure, supported):
    """A request of its own: the difference of two budgets is 375000.00."""
    assert _completes(run, own_request)["findings"][0]["impact_estimate"] == {
        "amount": "375000.00",
        "currency": "EUR",
        "method": "difference",
        "basis": (
            "Difference between F2 (revised_estimate, source capex_register) and "
            "F1 (approved_budget, source capex_register), EUR"
        ),
    }
    output = run(make(own_request, {D0: f"Costs could rise by {figure} over plan."}))
    assert (output["status"] == "completed") is supported, output
    if not supported:
        detail = {"reason": "unsupported_number", "path": P0}
        assert error_of(output) == (FIG, detail)


# fmt: off
NON_FACTUAL = [
    pytest.param(CO, "findings.0.assumptions.0", "Up to 9 weeks and 5M are lost in FY2027.", id="assumption"),
    pytest.param(CO, "findings.0.mitigants.0", "Hire three clerks for 8e3 hours.", id="mitigant"),
    pytest.param(CO, "recommendations.0", "Start after 2027-02-14 with ２ teams.", id="recommendation"),
    pytest.param(CG, "coverage_exclusions.0.reason", "Fuel costs of 9 percent are hedged to FY2030.",
                 id="exclusion-reason"),
]
# fmt: on


@pytest.mark.parametrize(("base", "location", "text"), NON_FACTUAL)
def test_non_factual_slots_are_not_read(run, base, location, text):
    output = _completes(run, base, {location: text})
    assert text in canonical(output)


@pytest.mark.parametrize(
    ("changes", "reason", "path"),
    [
        pytest.param(
            {
                D0: "Payments slip by 9 weeks.",
                "findings.1.description": "Cash falls by three.",
            },
            "unsupported_number",
            P0,
            id="first-finding-first",
        ),
        pytest.param(
            {"findings.1.description": "Payments slip by 9 weeks."},
            "unsupported_number",
            "findings[1].description",
            id="later-finding",
        ),
        pytest.param(
            {D0: "Three teams wait for 9 days."},
            "unsupported_number_word",
            P0,
            id="first-word-first",
        ),
        pytest.param(
            {D0: "A backlog of 5M from 2026-01-01."},
            "unsupported_token",
            P0,
            id="token",
        ),
        pytest.param(
            {D0: "Payments slip by 9 weeks and ٣ days."},
            "non_ascii_digit",
            P0,
            id="other-digits-before-words",
        ),
        pytest.param(
            {
                "decision.summary": "The source holds x-5.-y.",
                D0: "The figure 5. is quoted.",
            },
            "unsupported_number",
            P0,
            id="copied-part-read-as-a-number",
        ),
    ],
)
def test_figure_rule_reads_findings_and_words_in_order(run, changes, reason, path):
    _rejects(run, CO, changes, FIG, reason, path)


# The figure that loses in each order case above, alone, fails with its own reason.
# fmt: off
LOSING_FIGURES = [
    pytest.param({"findings.1.description": "Cash falls by three."}, "unsupported_number_word",
                 "findings[1].description", id="first-finding-first"),
    pytest.param({D0: "Teams wait for 9 days."}, "unsupported_number", P0, id="first-word-first"),
    pytest.param({D0: "A backlog from 2026-01-01."}, "unsupported_date", P0, id="token"),
    pytest.param({D0: "Payments slip by 9 weeks."}, "unsupported_number", P0, id="other-digits-before-words"),
]
# fmt: on


@pytest.mark.parametrize(("changes", "reason", "path"), LOSING_FIGURES)
def test_the_losing_figure_of_an_order_case_fails_alone(run, changes, reason, path):
    _rejects(run, CO, changes, FIG, reason, path)


UNSUPPORTED_9 = {D0: "Payments slip by 9 weeks."}


# Each check that runs before the figure rule, with the complete error it returns.
# fmt: off
EARLIER_CHECKS = [
    pytest.param(CO, {"findings.1.domain": "reputational"}, SCOPE,
                 {"reason": "domain_not_declared", "path": "findings[1].domain"}, id="scope"),
    pytest.param(CO, {"findings.1.impact.item_ref": "F9"}, REF,
                 {"reason": "unknown_item_ref", "path": "findings[1].impact.item_ref"}, id="reference"),
    pytest.param(CO, {"financial_data.1.unit": "units"}, IMPACT,
                 {"reason": "unit_not_currency", "path": "findings[1].impact.item_ref"}, id="impact"),
    pytest.param(CG, {"coverage_exclusions.3": DROP}, COVER,
                 {"reason": "category_unaddressed", "path": "coverage_exclusions",
                  "category": "transition_and_stranded_assets"}, id="coverage"),
    pytest.param(CO, NOT_ALLOWED, NOT_PERMITTED,
                 {"reason": "recommendations_not_permitted", "path": "recommendations"}, id="recommendations"),
]
# fmt: on


@pytest.mark.parametrize(("base", "changes", "code", "detail"), EARLIER_CHECKS)
def test_figure_check_runs_after_every_other_check(run, base, changes, code, detail):
    unsupported = {D0: "Output falls by 9 percent in the first season."}
    _rejects(run, base, unsupported, FIG, "unsupported_number", P0)
    output = run(make(base, {**changes, **unsupported}))
    assert error_of(output) == (code, detail)


@pytest.mark.parametrize(
    ("word", "supported"),
    [
        pytest.param("TWO", True, id="upper-case"),
        pytest.param("twO", True, id="mixed-case"),
        pytest.param("ｔｗｏ", True, id="full-width-letters-are-no-word"),
        pytest.param("TWΟ", True, id="greek-letter-ends-the-word"),
        pytest.param("THREE", False, id="unsupported-word"),
    ],
)
def test_number_words_fold_ascii_letters_only(run, word, supported):
    summary = {"decision.summary": "Close two regional desks and move the work."}
    output = run(make(CO, {**summary, D0: f"The {word} desks close first."}))
    assert (output["status"] == "completed") is supported, output
    if not supported:
        detail = {"reason": "unsupported_number_word", "path": P0}
        assert error_of(output) == (FIG, detail)


def test_figure_rule_reads_descriptions_only(run):
    """A metric holding another decimal digit is copied verbatim; only text a
    finding's description repeats is read by the figure rule."""
    metric = "annual_saving_٣"
    output = _completes(run, CO, {"financial_data.0.metric": metric})
    basis = output["findings"][0]["impact_estimate"]["basis"]
    assert basis == f"0.25 of F1 ({metric}, USD, source cost_model)"
    assert output["data_lineage"][0]["fields_used"][0] == metric
    changes = {"financial_data.0.metric": metric, D0: f"The {metric} line slips."}
    _rejects(run, CO, changes, FIG, "non_ascii_digit", P0)


# A summary that admits the parts of every run below, but no whole run.
PARTS = (
    "Parts 5, 0, 1, 3, 6, 12, 50 and 1,000 and the tokens v6, FY2027, 0000abc, "
    "Q4, x5, 5M and 5x appear here."
)
SPANS = ["5,0000", "1,0000", "6.0.0", "12.50.00"]
NUMBER_RUNS = (
    SPANS
    + [f"x-{span}" for span in SPANS]
    + [f"{span}-x" for span in SPANS]
    + ["approx.5,0000", "Rs.5,00,000", "No.1,0000", "ref.6.0.0", "ca.12.50.00"]
    + ["abc,5,0000", "5,0000.abc", "5,,000", "5.,000", "5-,000", "12.,50"]
    + ["1,000,,000", "x-.,-y", "5.-6", "5,-6"]
)
TOKEN_RUNS = ["Q4.5,0000", "v6.0.0", "FY2027,000", "FY2027.5", "5,0000abc", "Q4,5"]
TOKEN_RUNS += ["x5,0000", "1.5M", "3.5x", "Q4.5"]


def quoted(text):
    return f"The figure {text} is quoted."


@pytest.mark.parametrize(
    ("text", "reason"),
    [pytest.param(text, "unsupported_number", id=text) for text in NUMBER_RUNS]
    + [pytest.param(text, "unsupported_token", id=text) for text in TOKEN_RUNS],
)
def test_a_run_is_never_read_as_its_admitted_parts(run, text, reason):
    """A run of digits, commas and points is one figure, also after a letter or
    a hyphen and with doubled separators; so is a run joined digit to digit to a
    token that holds a letter."""
    changes = {"decision.summary": PARTS, D0: quoted(text)}
    _rejects(run, CO, changes, FIG, reason, P0)


COPIES = ["1.2.0", "2025,2026", "approx.5,0000", "5,,000", "v6.0.0", "FY2027,000"]
COPIES += ["abc.v6.0.0", "x-.,-y", "5.-6", "5,-6", "1.5M", "3.5x", "Q4.5", "12345,678"]
COPIES += ["x-5.-y"]


@pytest.mark.parametrize("text", COPIES)
def test_a_run_copied_whole_from_an_admitted_text_passes(run, text):
    changes = {
        "decision.summary": f"The source holds {text} as written.",
        D0: quoted(text),
    }
    assert _completes(run, CO, changes)["findings"][0]["description"] == quoted(text)


CHAIN = "Release v6.0.0 is planned."
REVIEW_DATE = "The review is on 2027-02-14."
# fmt: off
READINGS = [
    pytest.param("5.2.0", PARTS + " 15.2.0", "unsupported_number", id="inside-a-longer-run"),
    pytest.param("5,0000", PARTS + " 5,00000", "unsupported_number", id="inside-a-longer-grouped-run"),
    pytest.param("6.0.0", PARTS + " v6.0.0", "unsupported_number", id="inside-an-admitted-chain"),
    pytest.param(".5", PARTS, "unsupported_number", id="leading-point-is-not-5"),
    pytest.param(".5", "The rate was 0.5 before.", None, id="leading-point-is-0.5"),
    pytest.param("approx.5", PARTS, None, id="approx-5-reads-as-5"),
    pytest.param("approx.5", "No figure here.", "unsupported_number", id="approx-5-needs-5"),
    pytest.param("No.1,500", "The cap is 1,500.", None, id="no-1500-reads-as-1500"),
    pytest.param("No.1,500", "Parts 1 and 500.", "unsupported_number", id="no-1500-is-not-1-and-500"),
    pytest.param("1,500-2,000", "From 1,500 to 2,000.", None, id="range-reads-as-two-numbers"),
    pytest.param("1,500-2,000", "Parts 1, 500, 2 and 0.", "unsupported_number", id="range-is-not-its-groups"),
    pytest.param("Q1,Q2", "Quarters Q1 and Q2.", None, id="q1-q2-reads-as-two-tokens"),
    pytest.param("Q1,Q2", "Quarter Q1 only.", "unsupported_token", id="q1-q2-needs-q2"),
    pytest.param("v6", CHAIN, None, id="token-inside-an-admitted-chain"),
    pytest.param("0", CHAIN, "unsupported_number", id="no-number-from-an-admitted-chain"),
    pytest.param("6.0.0", CHAIN, "unsupported_number", id="no-run-from-an-admitted-chain"),
    pytest.param("027-02-14", REVIEW_DATE, "unsupported_number", id="near-date-with-a-three-digit-year"),
    pytest.param("02027-02-14", REVIEW_DATE, "unsupported_number", id="near-date-with-a-five-digit-year"),
    pytest.param("2027-2-14", REVIEW_DATE, "unsupported_number", id="near-date-with-a-one-digit-month"),
    pytest.param("2027-002-14", REVIEW_DATE, "unsupported_number", id="near-date-with-a-three-digit-month"),
    pytest.param("2027-02-4", REVIEW_DATE, "unsupported_number", id="near-date-with-a-one-digit-day"),
    pytest.param("2027-02-144", REVIEW_DATE, "unsupported_number", id="near-date-with-a-three-digit-day"),
    pytest.param("1234,567", "The total is 1234567.", "unsupported_number", id="run-with-a-four-digit-first-group"),
    pytest.param("1,50", "The fee is 150.", "unsupported_number", id="run-with-a-two-digit-group"),
]
# fmt: on


@pytest.mark.parametrize(("text", "summary", "reason"), READINGS)
def test_runs_points_and_tokens_read_as_stated(run, text, summary, reason):
    changes = {"decision.summary": summary, D0: quoted(text)}
    if reason is None:
        _completes(run, CO, changes)
    else:
        _rejects(run, CO, changes, FIG, reason, P0)


def test_a_run_with_a_long_first_group_is_not_the_value_of_its_digits(run):
    """12345,678 is no number of either form: the impact amount 12345678 does
    not support it, while a whole copy does (see the copies above)."""
    changes = {
        "findings.0.impact": {"method": "as_stated", "item_ref": "F1"},
        "financial_data.0.value": "12345678",
        D0: quoted("12345678"),
    }
    _completes(run, CO, changes)
    changes[D0] = quoted("12345,678")
    _rejects(run, CO, changes, FIG, "unsupported_number", P0)


# --------------------------------------------------------------------------
# The contract errors and their order
# --------------------------------------------------------------------------

DIFF_F1_F3 = {"method": "difference", "item_ref": "F1", "item_ref_b": "F3"}
TECH_EXCLUSION = {
    "category": "technology_and_performance",
    "reason": "Covered by the supplier warranty.",
}
# fmt: off
ERROR_CASES = [
    case("request-not-an-object", lambda: [make(CO)], {}, IR, "parameters_not_object", ""),
    case("request-not-an-object-with-an-action", lambda: [{"action": "compile"}], {}, IR, "parameters_not_object",
         ""),
    case("unknown-action", CO, {"action": "advise"}, IR, "unknown_action", "action"),
    case("missing-action", CO, {"action": DROP}, IR, "unknown_action", "action"),
    case("unknown-key", CO, {"extra": 1}, IR, "unknown_key", ""),
    case("missing-field", CO, {"decision": DROP}, IR, "missing_field", "decision"),
    case("compile-without-findings", CO, {"findings": DROP}, IR, "missing_field", "findings"),
    case("missing-nested-field", CO, {"findings.0.impact.item_ref": DROP}, IR, "missing_field",
         "findings[0].impact.item_ref"),
    case("invalid-type", CO, {"engagement_scope.recommendations_permitted": "yes"}, IR, "invalid_type",
         "engagement_scope.recommendations_permitted"),
    case("invalid-value", CO, {"findings.0.impact.item_ref": "F0"}, IR, "invalid_value",
         "findings[0].impact.item_ref"),
    case("out-of-range", CO, {"findings.0.assumptions": []}, IR, "out_of_range", "findings[0].assumptions"),
    case("zero-fraction", CO, {"findings.0.impact.fraction": "0.00"}, IR, "out_of_range",
         "findings[0].impact.fraction"),
    case("size-cap", CO, {"business_data": items(501)}, IR, "size_cap", "business_data", limit=500),
    case("findings-with-scaffold", SG, {"findings": PARAMS[CO]["findings"]}, IR, "field_not_allowed", "findings"),
    case("empty-recommendations-with-scaffold", SG, {"recommendations": []}, IR, "field_not_allowed",
         "recommendations"),
    case("exclusions-with-scaffold", SG, {"coverage_exclusions": []}, IR, "field_not_allowed",
         "coverage_exclusions"),
    case("exclusions-without-required-coverage", CO, {"coverage_exclusions": []}, IR, "field_not_allowed",
         "coverage_exclusions"),
    case("fraction-with-as-stated", CO, {"findings.1.impact.fraction": "0.5"}, IR, "field_not_allowed",
         "findings[1].impact.fraction"),
    case("second-item-with-share", CO, {"findings.0.impact.item_ref_b": "F2"}, IR, "field_not_allowed",
         "findings[0].impact.item_ref_b"),
    case("share-without-fraction", CO, {"findings.0.impact.fraction": DROP}, IR, "missing_field",
         "findings[0].impact.fraction"),
    case("difference-without-second-item", CO, {"findings.1.impact.method": "difference"}, IR, "missing_field",
         "findings[1].impact.item_ref_b"),
    case("repeated-source", CO, {"data_sources.+": SOURCE_0}, DUP, "duplicate_key", "data_sources[2].source_ref"),
    case("repeated-domain", CO, {"declared_risk_domains.+": "operational"}, DUP, "duplicate_key",
         "declared_risk_domains[2]"),
    case("repeated-jurisdiction", CO, {"declared_jurisdictions.+": "US"}, DUP, "duplicate_key",
         "declared_jurisdictions[1]"),
    case("repeated-risk-label", CO, {"findings.1.risk_label": "payment_backlog"}, DUP, "duplicate_key",
         "findings[1].risk_label"),
    case("repeated-excluded-category", CG, {"coverage_exclusions.+": EXCLUSION_0}, DUP, "duplicate_key",
         "coverage_exclusions[4].category"),
    case("repeated-cited-reference", CO, {"findings.0.cited_item_refs.+": "B1"}, DUP, "duplicate_key",
         "findings[0].cited_item_refs[1]"),
    case("unknown-business-source", CO, {"business_data.0.source_ref": "board_pack"}, "UNKNOWN_SOURCE",
         "unknown_source", "business_data[0].source_ref"),
    case("domain-not-declared", CO, {"findings.0.domain": "reputational"}, SCOPE, "domain_not_declared",
         "findings[0].domain"),
    case("jurisdiction-not-declared", CO, {"findings.1.jurisdiction": "CA"}, "JURISDICTION_OUT_OF_SCOPE",
         "jurisdiction_not_declared", "findings[1].jurisdiction"),
    case("unknown-impact-item", CO, {"findings.0.impact.item_ref": "F9"}, REF, "unknown_item_ref",
         "findings[0].impact.item_ref"),
    case("unknown-second-item", CO, {"findings.0.impact": DIFF_F1_F3}, REF, "unknown_item_ref",
         "findings[0].impact.item_ref_b"),
    case("unknown-cited-item", CO, {"findings.0.cited_item_refs": ["B7"]}, REF, "unknown_item_ref",
         "findings[0].cited_item_refs[0]"),
    case("value-not-numeric", CO, {"financial_data.1.value": "about 750000"}, IMPACT, "value_not_numeric",
         "findings[1].impact.item_ref"),
    case("unit-not-currency", CO, {"financial_data.1.unit": "usd"}, IMPACT, "unit_not_currency",
         "findings[1].impact.item_ref"),
    case("unit-mismatch", CO, {"findings.0.impact": DIFF_F1_F2, "financial_data.1.unit": "EUR"}, IMPACT,
         "unit_mismatch", "findings[0].impact.item_ref_b"),
    case("category-unaddressed", CG, {"coverage_exclusions.0": DROP}, COVER, "category_unaddressed",
         "coverage_exclusions", category="input_and_commodity_prices"),
    case("covered-and-excluded", CG, {"coverage_exclusions.+": TECH_EXCLUSION}, COVER, "covered_and_excluded",
         "coverage_exclusions[4].category", category="technology_and_performance"),
    case("recommendations-not-permitted", CO, NOT_ALLOWED, NOT_PERMITTED, "recommendations_not_permitted",
         "recommendations"),
    case("figure-non-ascii-digit", CO, {D0: "Payments slip by ２ weeks."}, FIG, "non_ascii_digit", P0),
    case("figure-date", CO, {D0: "Payments slip from 2027-02-14."}, FIG, "unsupported_date", P0),
    case("figure-number", CO, UNSUPPORTED_9, FIG, "unsupported_number", P0),
    case("figure-token", CO, {D0: "A backlog worth 5M builds up."}, FIG, "unsupported_token", P0),
    case("figure-number-word", CO, {D0: "Payments slip by three weeks."}, FIG, "unsupported_number_word", P0),
]
# fmt: on
ERROR_REQUESTS = {param.id: param.values[:2] for param in ERROR_CASES}


def test_every_code_and_reason_has_a_case():
    covered = {(param.values[2], param.values[3]["reason"]) for param in ERROR_CASES}
    registry = ERROR_REASONS.items()
    assert covered == {
        (code, reason) for code, reasons in registry for reason in reasons
    }


@pytest.mark.parametrize(("base", "changes", "code", "detail"), ERROR_CASES)
def test_each_error_case(run, base, changes, code, detail):
    output = run(make(base, changes))
    assert output == {"status": "error", "error": {"code": code, "detail": detail}}


def order(name, steps, base, changes, code, reason, path, **extra):
    detail = {"reason": reason, "path": path, **extra}
    return pytest.param(steps, base, changes, code, detail, id=name)


BIG_BUSINESS = {"business_data": items(501)}
SIX = ["The saving is lost."] * 6
MANY_RECOMMENDATIONS = {"recommendations": ["Start after the facility is signed."] * 51}
LATE_CATEGORY = {
    "findings.1.green_category": TAIL,
    "coverage_exclusions.0": DROP,
    "coverage_exclusions.+": POLICY_EXCLUSION,
}
# Each entry violates two checks; the earlier check of the documented order
# wins. The steps: 1 object, 2 action, 3 unknown top-level keys, 4 required
# fields and top-level types, 5 list caps, 6 item shapes, patterns, enums and
# ranges, 7 repeats, 8 data item sources, 9 fields allowed, 10 each finding's
# domain, jurisdiction, item references and impact, 11 coverage categories in
# fixed order, 12 recommendations permitted, 13 the figure rule.
# fmt: off
ORDER_CASES = [
    order("action-before-keys", (2, 3), CO, {"action": "advise", "extra": 1}, IR, "unknown_action", "action"),
    order("keys-before-required", (3, 4), CO, {"extra": 1, "decision": DROP}, IR, "unknown_key", ""),
    order("required-before-caps", (4, 5), CO, {"decision": DROP, **BIG_BUSINESS}, IR, "missing_field", "decision"),
    order("types-before-caps", (4, 5), CO, {"decision": "Move", **BIG_BUSINESS}, IR, "invalid_type", "decision"),
    order("caps-before-shapes", (5, 6), CO, {**BIG_BUSINESS, "declared_jurisdictions.0": "us"}, IR, "size_cap",
          "business_data", limit=500),
    order("shapes-before-repeats", (6, 7), CO,
          {"declared_jurisdictions.0": "us", "declared_risk_domains.+": "liquidity"},
          IR, "invalid_value", "declared_jurisdictions[0]"),
    order("repeats-before-sources", (7, 8), CO,
          {"declared_risk_domains.+": "liquidity", "financial_data.0.source_ref": "board_pack"},
          DUP, "duplicate_key", "declared_risk_domains[2]"),
    order("sources-before-fields-allowed", (8, 9), SG,
          {"financial_data.0.source_ref": "board_pack", "recommendations": []},
          "UNKNOWN_SOURCE", "unknown_source", "financial_data[0].source_ref"),
    order("fields-allowed-before-findings", (9, 10), CO,
          {"coverage_exclusions": [], "findings.0.domain": "reputational"},
          IR, "field_not_allowed", "coverage_exclusions"),
    order("findings-before-coverage", (10, 11), CG,
          {"findings.0.domain": "reputational", "coverage_exclusions.3": DROP},
          SCOPE, "domain_not_declared", "findings[0].domain"),
    order("coverage-before-recommendations", (11, 12), CG,
          {"coverage_exclusions.3": DROP, "recommendations": ["Wait for the next tariff review."]},
          COVER, "category_unaddressed", "coverage_exclusions", category=TAIL),
    order("recommendations-before-figures", (12, 13), CO, {**NOT_ALLOWED, **UNSUPPORTED_9}, NOT_PERMITTED,
          "recommendations_not_permitted", "recommendations"),
    order("list-caps-in-field-order", (5, 5), CO, {**BIG_BUSINESS, **MANY_RECOMMENDATIONS}, IR, "size_cap",
          "business_data", limit=500),
    order("finding-caps-before-later-lists", (5, 5), CO, {"findings.0.assumptions": SIX, **MANY_RECOMMENDATIONS}, IR,
          "size_cap", "findings[0].assumptions", limit=5),
    order("decision-before-items", (6, 6), CO, {"decision.kind": "strategic", "business_data.0.unit": " "}, IR,
          "invalid_value", "decision.kind"),
    order("method-before-fraction", (6, 6), CO,
          {"findings.0.impact.method": "ratio", "findings.0.impact.fraction": "2"},
          IR, "invalid_value", "findings[0].impact.method"),
    order("source-repeat-before-domain-repeat", (7, 7), CO,
          {"data_sources.+": SOURCE_0, "declared_risk_domains.+": "liquidity"},
          DUP, "duplicate_key", "data_sources[2].source_ref"),
    order("label-repeat-before-cited-repeat", (7, 7), CO,
          {"findings.1.risk_label": "payment_backlog", "findings.0.cited_item_refs.+": "B1"},
          DUP, "duplicate_key", "findings[1].risk_label"),
    order("business-sources-first", (8, 8), CO,
          {"financial_data.0.source_ref": "board_pack", "business_data.0.source_ref": "board_pack"},
          "UNKNOWN_SOURCE", "unknown_source", "business_data[0].source_ref"),
    order("exclusions-before-recommendations", (9, 9), SG, {"recommendations": [], "coverage_exclusions": []}, IR,
          "field_not_allowed", "coverage_exclusions"),
    order("domain-before-jurisdiction", (10, 10), CO,
          {"findings.0.domain": "reputational", "findings.0.jurisdiction": "CA"},
          SCOPE, "domain_not_declared", "findings[0].domain"),
    order("finding-by-finding", (10, 10), CO, {"findings.0.impact.item_ref": "F9", "findings.1.domain": "reputational"},
          REF, "unknown_item_ref", "findings[0].impact.item_ref"),
    order("references-before-impact", (10, 10), CO,
          {"findings.0.cited_item_refs.0": "B7", "financial_data.0.value": "pending"},
          REF, "unknown_item_ref", "findings[0].cited_item_refs[0]"),
    order("category-by-category", (11, 11), CG, LATE_CATEGORY, COVER, "category_unaddressed", "coverage_exclusions",
          category="input_and_commodity_prices"),
]
# fmt: on


# Adjacent checks that one request cannot fail together have no pair entry;
# each of the two checks has its own case in the error table.
UNPRODUCIBLE_PAIRS = {(1, 2): "a request that is not an object has no action to check"}


def test_pairwise_table_covers_every_adjacent_pair():
    pairs = {p.values[0] for p in ORDER_CASES if p.values[0][1] == p.values[0][0] + 1}
    every_pair = {(step, step + 1) for step in range(1, 13)}
    assert pairs == every_pair - set(UNPRODUCIBLE_PAIRS)
    assert not pairs & set(UNPRODUCIBLE_PAIRS)


@pytest.mark.parametrize(("steps", "base", "changes", "code", "detail"), ORDER_CASES)
def test_first_violation_wins_in_documented_order(
    run, steps, base, changes, code, detail
):
    output = run(make(base, changes))
    assert output == {"status": "error", "error": {"code": code, "detail": detail}}


# --------------------------------------------------------------------------
# Remedies, and identifiers inside longer words
# --------------------------------------------------------------------------

THREE_DESKS = (
    "Close 3 regional finance desks and process all supplier invoices in one centre."
)
# fmt: off
DIGIT_REMEDIES = [
    pytest.param({"decision.summary": THREE_DESKS}, "Payments slip by ٣ weeks.", "Payments slip by 3 weeks.", None,
                 "Payments slip by 3 weeks.", id="digit-alone-with-an-admitted-ascii-form"),
    pytest.param({}, "Payments slip by ٣ weeks.", "Payments slip by 3 weeks.", "unsupported_number",
                 "Payments slip by some weeks.", id="digit-alone-without-an-admitted-ascii-form"),
    pytest.param({}, "Backlogs grow above 1٨000 invoices.", "Backlogs grow above 1000 invoices.", "unsupported_number",
                 "Backlogs grow above 18000 invoices.", id="digit-inside-a-figure"),
]
# fmt: on


def _compiled_with(description, second_label=None):
    """The operational reference output with the first description replaced."""
    expected = deepcopy(EXPECTED[CO])
    expected["findings"][0]["description"] = description
    if second_label is not None:
        expected["findings"][1]["risk_label"] = second_label
        expected["assumptions_log"][1]["applies_to"] = second_label
    return expected


@pytest.mark.parametrize(
    ("changes", "text", "digit_fix", "reason", "remedy"), DIGIT_REMEDIES
)
def test_a_figure_with_another_decimal_digit_is_rewritten_or_removed(
    run, changes, text, digit_fix, reason, remedy
):
    """Changing only the digit can leave the figure unsupported; writing the
    figure in ASCII digits where the rule supports it, or removing it, completes."""
    _rejects(run, CO, {**changes, D0: text}, FIG, "non_ascii_digit", P0)
    if reason is not None:
        _rejects(run, CO, {**changes, D0: digit_fix}, FIG, reason, P0)
    output = _completes(run, CO, {**changes, D0: remedy})
    assert canonical(output) == canonical(_compiled_with(remedy))


STATED_F2 = {"method": "as_stated", "item_ref": "F2"}
# fmt: off
OWN_STATED = {
    "status": "completed", "document_status": "draft", "review_state": "awaiting_practitioner_review",
    "decision_title": "Replace the packaging line at the coastal plant", "decision_kind": "investment",
    "conclusion_mode": "analysis_only",
    "findings": [{
        "risk_label": "budget_overrun", "domain": "construction", "jurisdiction": "FR", "green_category": None,
        "description": "Costs could rise above the approved budget.", "likelihood_band": "medium",
        "impact_estimate": {"amount": "1375000.00", "currency": "EUR", "method": "as_stated",
                            "basis": "F2 as stated (revised_estimate, EUR, source capex_register)"},
        "mitigants": [], "assumption_refs": ["A1"], "lineage_refs": ["L1"], "evidence_item_refs": ["F2"],
    }],
    "assumptions_log": [
        {"assumption_ref": "A1", "statement": "The revised estimate holds.", "applies_to": "budget_overrun"},
    ],
    "data_lineage": [{"lineage_ref": "L1", "source_ref": "capex_register", "fields_used": ["revised_estimate"]}],
    "recommendations": [], "coverage_required": False, "coverage": [], "domains_without_findings": ["market"],
}
# fmt: on


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        pytest.param(
            {"financial_data.0.value": "pending"}, "value_not_numeric", id="v"
        ),
        pytest.param({"financial_data.0.unit": "tonnes"}, "unit_not_currency", id="u"),
    ],
)
def test_the_second_item_of_a_difference_is_checked_like_the_first(
    run, changes, reason
):
    """The detail names item_ref_b; another method for the finding completes."""
    path = "findings[0].impact.item_ref_b"
    _rejects(run, own_request, changes, IMPACT, reason, path)
    output = _completes(run, own_request, {**changes, "findings.0.impact": STATED_F2})
    assert output == OWN_STATED


NO_COMPUTABLE_ITEM = {
    "financial_data.0.unit": "tonnes",
    "financial_data.1.value": "pending",
}


def test_no_item_or_method_completes_when_no_item_is_computable(run):
    """B1 counts invoices, F1 is in tonnes and F2 is not a number."""
    scaffold = {**NO_COMPUTABLE_ITEM, "action": "scaffold"}
    scaffold.update({"findings": DROP, "recommendations": DROP})
    rows = _completes(run, CO, scaffold)["item_table"]
    flags = [(row["item_ref"], row["numeric"], row["currency_coded"]) for row in rows]
    assert flags == [("B1", True, False), ("F1", True, False), ("F2", False, True)]
    reasons = {
        "B1": "unit_not_currency",
        "F1": "unit_not_currency",
        "F2": "value_not_numeric",
    }
    for ref, reason in reasons.items():
        for impact in (
            {"method": "as_stated", "item_ref": ref},
            {"method": "share_of", "item_ref": ref, "fraction": "0.5"},
            {"method": "difference", "item_ref": ref, "item_ref_b": "F1"},
        ):
            changes = {**NO_COMPUTABLE_ITEM, "findings.0.impact": impact}
            path = "findings[0].impact.item_ref"
            _rejects(run, CO, changes, IMPACT, reason, path)


LATE = dict(deepcopy(PARAMS[CG]["findings"][0]), risk_label="late_commissioning")
EXCLUDED_TOO = {"coverage_exclusions.+": TECH_EXCLUSION}
BOTH_DETAIL = {
    "reason": "covered_and_excluded",
    "path": "coverage_exclusions[4].category",
    "category": "technology_and_performance",
}


def _covered_with_late(category):
    """The coverage reference output with a third finding like the first."""
    expected = deepcopy(EXPECTED[CG])
    late = dict(deepcopy(expected["findings"][0]), risk_label="late_commissioning")
    late.update({"green_category": category, "assumption_refs": ["A3"]})
    expected["findings"].append(late)
    statement = PARAMS[CG]["findings"][0]["assumptions"][0]
    log = {"assumption_ref": "A3", "statement": statement}
    expected["assumptions_log"].append({**log, "applies_to": "late_commissioning"})
    return expected


def test_a_category_both_covered_and_excluded_keeps_only_one_of_the_two(run):
    """Adding a finding leaves the error; removing the exclusion, or the category
    from every finding that carries it, completes."""
    added = {**EXCLUDED_TOO, "findings.+": LATE}
    for changes in (EXCLUDED_TOO, added, {**added, "findings.0.green_category": DROP}):
        assert error_of(run(make(CG, changes))) == (COVER, BOTH_DETAIL)
    output = _completes(run, CG, {"findings.+": LATE})
    expected = _covered_with_late("technology_and_performance")
    labels = ["output_shortfall", "late_commissioning"]
    expected["coverage"][1]["finding_labels"] = labels
    assert canonical(output) == canonical(expected)
    dropped = {"findings.0.green_category": DROP, "findings.2.green_category": DROP}
    output = _completes(run, CG, {**added, **dropped})
    expected = _covered_with_late(None)
    expected["findings"][0]["green_category"] = None
    expected["coverage"][1].update(
        {"status": "not_applicable", "reason": TECH_EXCLUSION["reason"]}
    )
    expected["coverage"][1]["finding_labels"] = []
    assert canonical(output) == canonical(expected)


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        pytest.param("Unlike x-4242, payments slow.", "unsupported_number", id="piece"),
        pytest.param("Unlike 4242, payments slow.", None, id="whole-word"),
        pytest.param("Unlike x-F2, payments slow.", None, id="lone-token"),
    ],
)
def test_an_identifier_supports_a_whole_word_or_a_lone_token(run, text, reason):
    """With the risk label 4242 and no admitted 4242."""
    changes = {"findings.1.risk_label": "4242", D0: text}
    if reason is not None:
        _rejects(run, CO, changes, FIG, reason, P0)
        return
    output = _completes(run, CO, changes)
    assert canonical(output) == canonical(_compiled_with(text, "4242"))


# --------------------------------------------------------------------------
# Schemas, error details and faults
# --------------------------------------------------------------------------

SCHEMA_CASES = [pytest.param((name, None), id=name) for name in CASES]
SCHEMA_CASES += [pytest.param((own_request, None), id="own-request")]
SCHEMA_CASES += [
    pytest.param(values, id=name) for name, values in ERROR_REQUESTS.items()
]


@pytest.mark.parametrize("request_", SCHEMA_CASES)
def test_outputs_conform_to_the_output_schema(run, request_):
    schema = read_json(BUNDLE / "schemas" / "output.schema.json")
    jsonschema.validate(instance=run(make(*request_)), schema=schema)


@pytest.mark.parametrize("name", CASES)
def test_fixture_requests_conform_to_the_request_schema(name):
    schema = read_json(BUNDLE / "schemas" / "request.schema.json")
    jsonschema.validate(instance=PARAMS[name], schema=schema)


MARK = "ZQX-planted-text"
PATH_SHAPE = re.compile("[a-z_]+(\\[[0-9]+\\])*(\\.[a-z_]+(\\[[0-9]+\\])*)*", re.ASCII)
# fmt: off
ECHO_CASES = [
    (CO, {MARK: 1}),
    (CO, {"decision." + MARK: 1}),
    (CO, {"findings.0.impact." + MARK: 1}),
    (CO, {"decision.title": MARK + "\x00"}),
    (CO, {"decision.title": MARK * 20}),
    (CO, {"decision.kind": MARK}),
    (CO, {"financial_data.0.source_ref": MARK}),
    (CO, {"findings.0.domain": MARK}),
    (CO, {"findings.0.jurisdiction": MARK}),
    (CO, {"findings.0.impact.item_ref": MARK}),
    (CO, {"financial_data.1.value": MARK}),
    (CO, {"financial_data.1.unit": MARK}),
    (CO, {D0: MARK + " 9"}),
    (CO, {D0: MARK + " FY2031"}),
    (CO, {**NOT_ALLOWED, "recommendations.0": MARK}),
    (CG, {"coverage_exclusions.0.category": MARK}),
    (CG, {"coverage_exclusions.0.reason": MARK, "coverage_exclusions.3": DROP}),
]
# fmt: on


def test_error_details_never_echo_input_text(run):
    outputs = [run(make(*request_)) for request_ in ECHO_CASES]
    outputs += [run(make(*request_)) for request_ in ERROR_REQUESTS.values()]
    for output in outputs:
        _, detail = error_of(output)
        assert MARK not in canonical(output)
        assert list(detail)[:2] == ["reason", "path"]
        assert set(detail) <= {"reason", "path", "limit", "category"}
        assert detail["path"] == "" or PATH_SHAPE.fullmatch(detail["path"])
        assert detail.get("category", CATEGORIES[0]) in CATEGORIES


def test_internal_fault_returns_only_the_fault_envelope(module, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("planted fault text")

    monkeypatch.setattr(module, "_item_table", broken)
    output = module.DecisionRiskFindingsDraftCompilerSkill().execute(make(SG))
    detail = {"reason": "internal_error", "exception": "RuntimeError"}
    assert output == {
        "status": "error",
        "error": {"code": "INTERNAL_ERROR", "detail": detail},
    }
    schema = read_json(BUNDLE / "schemas" / "output.schema.json")
    jsonschema.validate(instance=output, schema=schema)


def _floats(value):
    if isinstance(value, float):
        yield value
    elif isinstance(value, dict):
        for inner in value.values():
            yield from _floats(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from _floats(inner)


def test_no_float_in_any_output(run):
    outputs = [run(make(name)) for name in CASES]
    outputs += [run(make(*request_)) for request_ in ERROR_REQUESTS.values()]
    for output in outputs:
        assert list(_floats(output)) == []


# --------------------------------------------------------------------------
# Field rules
# --------------------------------------------------------------------------

# fmt: off
UNKNOWN_KEY_CASES = [
    pytest.param(CO, {"extra": 1}, "", id="top-level"),
    pytest.param(CO, {"decision.extra": 1}, "decision", id="decision"),
    pytest.param(CO, {"business_data.0.extra": 1}, "business_data[0]", id="business-item"),
    pytest.param(CO, {"financial_data.1.extra": 1}, "financial_data[1]", id="financial-item"),
    pytest.param(CO, {"data_sources.0.extra": 1}, "data_sources[0]", id="data-source"),
    pytest.param(CO, {"engagement_scope.extra": 1}, "engagement_scope", id="engagement-scope"),
    pytest.param(CO, {"findings.0.extra": 1}, "findings[0]", id="finding"),
    pytest.param(CO, {"findings.0.impact.extra": 1}, "findings[0].impact", id="impact"),
    pytest.param(CG, {"coverage_exclusions.0.extra": 1}, "coverage_exclusions[0]", id="exclusion"),
]
TYPE_CASES = [
    pytest.param(CO, "decision", "Move", "decision", id="decision-string"),
    pytest.param(CO, "decision.kind", 7, "decision.kind", id="kind-number"),
    pytest.param(CO, "decision.title", 7, "decision.title", id="title-number"),
    pytest.param(CO, "business_data", {}, "business_data", id="business-object"),
    pytest.param(CO, "business_data.0", "B1", "business_data[0]", id="business-item-string"),
    pytest.param(CO, "business_data.0.value", 18000, "business_data[0].value", id="value-number"),
    pytest.param(CO, "financial_data.0.value", True, "financial_data[0].value", id="value-boolean"),
    pytest.param(CO, "financial_data.0.value", 1200000.5, "financial_data[0].value", id="value-fraction"),
    pytest.param(CO, "financial_data.0.metric", 7, "financial_data[0].metric", id="metric-number"),
    pytest.param(CO, "financial_data.0.unit", None, "financial_data[0].unit", id="unit-null"),
    pytest.param(CO, "financial_data.0.period", 2028, "financial_data[0].period", id="period-number"),
    pytest.param(CO, "financial_data.0.source_ref", 7, "financial_data[0].source_ref", id="source-ref-number"),
    pytest.param(CO, "data_sources", "cost_model", "data_sources", id="sources-string"),
    pytest.param(CO, "data_sources.0.description", 7, "data_sources[0].description", id="description-number"),
    pytest.param(CO, "declared_risk_domains", "operational", "declared_risk_domains", id="domains-string"),
    pytest.param(CO, "declared_risk_domains.0", 7, "declared_risk_domains[0]", id="domain-number"),
    pytest.param(CO, "declared_jurisdictions.0", 7, "declared_jurisdictions[0]", id="jurisdiction-number"),
    pytest.param(CO, "engagement_scope", [], "engagement_scope", id="scope-array"),
    pytest.param(CO, "engagement_scope.recommendations_permitted", 1, "engagement_scope.recommendations_permitted",
                 id="permission-number"),
    pytest.param(CO, "engagement_scope.scope_reference", 41, "engagement_scope.scope_reference",
                 id="scope-reference-number"),
    pytest.param(CO, "findings", {}, "findings", id="findings-object"),
    pytest.param(CO, "findings.0", "payment_backlog", "findings[0]", id="finding-string"),
    pytest.param(CO, "findings.0.risk_label", 7, "findings[0].risk_label", id="label-number"),
    pytest.param(CO, "findings.0.domain", 7, "findings[0].domain", id="finding-domain-number"),
    pytest.param(CO, "findings.0.jurisdiction", 7, "findings[0].jurisdiction", id="finding-jurisdiction-number"),
    pytest.param(CG, "findings.0.green_category", 7, "findings[0].green_category", id="category-number"),
    pytest.param(CO, "findings.0.description", 7, "findings[0].description", id="finding-description-number"),
    pytest.param(CO, "findings.0.likelihood_band", 2, "findings[0].likelihood_band", id="band-number"),
    pytest.param(CO, "findings.0.impact", "F1", "findings[0].impact", id="impact-string"),
    pytest.param(CO, "findings.0.impact.method", 1, "findings[0].impact.method", id="method-number"),
    pytest.param(CO, "findings.0.impact.item_ref", 1, "findings[0].impact.item_ref", id="item-ref-number"),
    pytest.param(CO, "findings.0.impact.fraction", 0.25, "findings[0].impact.fraction", id="fraction-number"),
    pytest.param(CO, "findings.0.impact", {**DIFF_F1_F2, "item_ref_b": 2}, "findings[0].impact.item_ref_b",
                 id="second-item-number"),
    pytest.param(CO, "findings.0.mitigants", "Move.", "findings[0].mitigants", id="mitigants-string"),
    pytest.param(CO, "findings.0.mitigants.0", 7, "findings[0].mitigants[0]", id="mitigant-number"),
    pytest.param(CO, "findings.0.assumptions", "Lost.", "findings[0].assumptions", id="assumptions-string"),
    pytest.param(CO, "findings.0.assumptions.0", 7, "findings[0].assumptions[0]", id="assumption-number"),
    pytest.param(CO, "findings.0.cited_item_refs", "B1", "findings[0].cited_item_refs", id="cited-string"),
    pytest.param(CO, "findings.0.cited_item_refs.0", 1, "findings[0].cited_item_refs[0]", id="cited-number"),
    pytest.param(CG, "coverage_exclusions", {}, "coverage_exclusions", id="exclusions-object"),
    pytest.param(CG, "coverage_exclusions.0", "x", "coverage_exclusions[0]", id="exclusion-string"),
    pytest.param(CG, "coverage_exclusions.0.category", 7, "coverage_exclusions[0].category", id="excluded-number"),
    pytest.param(CG, "coverage_exclusions.0.reason", 7, "coverage_exclusions[0].reason", id="reason-number"),
    pytest.param(CO, "recommendations", "Start.", "recommendations", id="recommendations-string"),
    pytest.param(CO, "recommendations.0", 7, "recommendations[0]", id="recommendation-number"),
]
PATTERN_CASES = [
    pytest.param(CO, "decision.kind", "strategic", "decision.kind", id="kind"),
    pytest.param(CO, "findings.0.likelihood_band", "severe", "findings[0].likelihood_band", id="band"),
    pytest.param(CO, "findings.0.impact.method", "ratio", "findings[0].impact.method", id="method"),
    pytest.param(CG, "findings.0.green_category", "water_supply", "findings[0].green_category", id="category"),
    pytest.param(CG, "coverage_exclusions.0.category", "water_supply", "coverage_exclusions[0].category",
                 id="excluded-category"),
    pytest.param(CO, "findings.0.impact.item_ref", "F01", "findings[0].impact.item_ref", id="ref-leading-zero"),
    pytest.param(CO, "findings.0.impact.item_ref", "f1", "findings[0].impact.item_ref", id="ref-lower-case"),
    pytest.param(CO, "findings.0.impact.item_ref", "C1", "findings[0].impact.item_ref", id="ref-other-letter"),
    pytest.param(CO, "findings.0.impact.item_ref", "F1000", "findings[0].impact.item_ref", id="ref-four-digits"),
    pytest.param(CO, "findings.0.impact.item_ref", "F1 ", "findings[0].impact.item_ref", id="ref-space"),
    pytest.param(CO, "findings.0.cited_item_refs.0", "b1", "findings[0].cited_item_refs[0]", id="cited-ref"),
    pytest.param(CO, "financial_data.0.source_ref", "cost model", "financial_data[0].source_ref", id="source-space"),
    pytest.param(CO, "financial_data.0.source_ref", "x" * 65, "financial_data[0].source_ref", id="source-long"),
    pytest.param(CO, "data_sources.1.source_ref", "cost.model", "data_sources[1].source_ref", id="source-point"),
    pytest.param(CO, "declared_risk_domains.0", "op", "declared_risk_domains[0]", id="domain-short"),
    pytest.param(CO, "declared_risk_domains.0", "Operational", "declared_risk_domains[0]", id="domain-capital"),
    pytest.param(CO, "declared_risk_domains.0", "1st_domain", "declared_risk_domains[0]", id="domain-digit-first"),
    pytest.param(CO, "declared_risk_domains.0", "op-risk", "declared_risk_domains[0]", id="domain-hyphen"),
    pytest.param(CO, "declared_risk_domains.0", "a" * 65, "declared_risk_domains[0]", id="domain-long"),
    pytest.param(CO, "declared_jurisdictions.0", "USA", "declared_jurisdictions[0]", id="jurisdiction-three"),
    pytest.param(CO, "declared_jurisdictions.0", "U1", "declared_jurisdictions[0]", id="jurisdiction-digit"),
    pytest.param(CO, "findings.0.risk_label", "payment backlog", "findings[0].risk_label", id="label-space"),
    pytest.param(CO, "findings.0.risk_label", "x" * 65, "findings[0].risk_label", id="label-long"),
    pytest.param(CO, "financial_data.0.source_ref", "", "financial_data[0].source_ref", id="source-empty"),
    pytest.param(CO, "findings.0.risk_label", "", "findings[0].risk_label", id="label-empty"),
    pytest.param(CO, "declared_jurisdictions.0", "U", "declared_jurisdictions[0]", id="jurisdiction-one-letter"),
    pytest.param(CO, "findings.0.impact.fraction", "0.", "findings[0].impact.fraction", id="fraction-zero-and-point"),
    pytest.param(CO, "findings.0.impact.fraction", "1.", "findings[0].impact.fraction", id="fraction-one-and-point"),
]
EDGE_CASES = [
    pytest.param({"business_data.0.source_ref": "x" * 64, "data_sources.0.source_ref": "x" * 64}, id="source-64"),
    pytest.param({"declared_risk_domains.0": "a" * 64, "findings.0.domain": "a" * 64}, id="domain-64"),
    pytest.param({"declared_risk_domains.0": "ops", "findings.0.domain": "ops"}, id="domain-3"),
    pytest.param({"findings.0.risk_label": "x" * 64}, id="label-64"),
    pytest.param({"findings.0.risk_label": "Q4-risk_2"}, id="label-mixed"),
    pytest.param({"business_data": items(500), "findings.0.cited_item_refs": ["B500"]}, id="ref-three-digits"),
]
# fmt: on


@pytest.mark.parametrize(("base", "changes", "path"), UNKNOWN_KEY_CASES)
def test_unknown_keys_are_rejected_at_every_level(run, base, changes, path):
    _rejects(run, base, changes, IR, "unknown_key", path)


@pytest.mark.parametrize(("base", "location", "value", "path"), TYPE_CASES)
def test_type_rules_are_strict(run, base, location, value, path):
    _rejects(run, base, {location: value}, IR, "invalid_type", path)


@pytest.mark.parametrize(("base", "location", "value", "path"), PATTERN_CASES)
def test_patterns_and_enums_are_exact(run, base, location, value, path):
    _rejects(run, base, {location: value}, IR, "invalid_value", path)


@pytest.mark.parametrize("changes", EDGE_CASES)
def test_pattern_edges_are_accepted(run, changes):
    _completes(run, CO, changes)


# fmt: off
TEXT_FIELDS = [
    ("title", CO, "decision.title", "decision.title"),
    ("summary", CO, "decision.summary", "decision.summary"),
    ("metric", CO, "business_data.0.metric", "business_data[0].metric"),
    ("value", CO, "business_data.0.value", "business_data[0].value"),
    ("unit", CO, "business_data.0.unit", "business_data[0].unit"),
    ("period", CO, "financial_data.0.period", "financial_data[0].period"),
    ("source-description", CO, "data_sources.0.description", "data_sources[0].description"),
    ("scope-reference", CO, "engagement_scope.scope_reference", "engagement_scope.scope_reference"),
    ("finding-domain", CO, "findings.0.domain", "findings[0].domain"),
    ("finding-jurisdiction", CO, "findings.0.jurisdiction", "findings[0].jurisdiction"),
    ("description", CO, D0, P0),
    ("mitigant", CO, "findings.0.mitigants.0", "findings[0].mitigants[0]"),
    ("assumption", CO, "findings.0.assumptions.0", "findings[0].assumptions[0]"),
    ("exclusion-reason", CG, "coverage_exclusions.0.reason", "coverage_exclusions[0].reason"),
    ("recommendation", CO, "recommendations.0", "recommendations[0]"),
]
BAD_TEXTS = [
    ("blank", "   "),
    ("spaces-and-line-feeds", " \n \n"),
    ("next-line-control", "Rate\u0085path"),
    ("null-control", "Rate\x00path"),
    ("tab-control", "Rate\tpath"),
    ("delete-control", "Rate\x7fpath"),
    ("lone-surrogate", "Rate\ud800path"),
]
TEXT_CASES = [
    pytest.param(base, location, text, path, id=f"{field}-{label}")
    for field, base, location, path in TEXT_FIELDS
    for label, text in BAD_TEXTS
]
# fmt: on


@pytest.mark.parametrize(("base", "location", "text", "path"), TEXT_CASES)
def test_text_field_rules(run, base, location, text, path):
    _rejects(run, base, {location: text}, IR, "invalid_value", path)


SURROGATE = "\ud800"
# fmt: off
SURROGATE_CASES = [
    pytest.param(CO, "action", "compile", IR, "unknown_action", "action", id="action"),
    pytest.param(CO, "decision.kind", "operational", IR, "invalid_value", "decision.kind", id="kind"),
    pytest.param(CO, "decision.title", "Move the desks", IR, "invalid_value", "decision.title", id="title"),
    pytest.param(CO, "decision.summary", "Close the regional desks", IR, "invalid_value", "decision.summary",
                 id="summary"),
    pytest.param(CO, "business_data.0.metric", "volume", IR, "invalid_value", "business_data[0].metric", id="metric"),
    pytest.param(CO, "business_data.0.value", "18000", IR, "invalid_value", "business_data[0].value", id="value"),
    pytest.param(CO, "business_data.0.unit", "invoices", IR, "invalid_value", "business_data[0].unit", id="unit"),
    pytest.param(CO, "financial_data.0.period", "2028", IR, "invalid_value", "financial_data[0].period", id="period"),
    pytest.param(CO, "business_data.0.source_ref", "ap_dashboard", IR, "invalid_value", "business_data[0].source_ref",
                 id="item-source-ref"),
    pytest.param(CO, "data_sources.0.source_ref", "ap_dashboard", IR, "invalid_value", "data_sources[0].source_ref",
                 id="source-ref"),
    pytest.param(CO, "data_sources.0.description", "Dashboard", IR, "invalid_value", "data_sources[0].description",
                 id="source-description"),
    pytest.param(CO, "declared_risk_domains.0", "operational", IR, "invalid_value", "declared_risk_domains[0]",
                 id="declared-domain"),
    pytest.param(CO, "declared_jurisdictions.0", "US", IR, "invalid_value", "declared_jurisdictions[0]",
                 id="declared-jurisdiction"),
    pytest.param(CO, "engagement_scope.scope_reference", "SOW-41", IR, "invalid_value",
                 "engagement_scope.scope_reference", id="scope-reference"),
    pytest.param(CO, "findings.0.risk_label", "payment_backlog", IR, "invalid_value", "findings[0].risk_label",
                 id="risk-label"),
    pytest.param(CO, "findings.0.domain", "operational", IR, "invalid_value", "findings[0].domain",
                 id="finding-domain"),
    pytest.param(CO, "findings.0.jurisdiction", "US", IR, "invalid_value", "findings[0].jurisdiction",
                 id="finding-jurisdiction"),
    pytest.param(CG, "findings.0.green_category", "technology_and_performance", IR, "invalid_value",
                 "findings[0].green_category", id="green-category"),
    pytest.param(CO, D0, "Payments may slow down.", IR, "invalid_value", P0, id="description"),
    pytest.param(CO, "findings.0.likelihood_band", "medium", IR, "invalid_value", "findings[0].likelihood_band",
                 id="likelihood-band"),
    pytest.param(CO, "findings.0.impact.method", "share_of", IR, "invalid_value", "findings[0].impact.method",
                 id="method"),
    pytest.param(CO, "findings.0.impact.item_ref", "F1", IR, "invalid_value", "findings[0].impact.item_ref",
                 id="item-ref"),
    pytest.param(CO, "findings.0.impact.fraction", "0.25", IR, "invalid_value", "findings[0].impact.fraction",
                 id="fraction"),
    pytest.param(own_request, "findings.0.impact.item_ref_b", "F1", IR, "invalid_value",
                 "findings[0].impact.item_ref_b", id="second-item-ref"),
    pytest.param(CO, "findings.0.mitigants.0", "Move slowly", IR, "invalid_value", "findings[0].mitigants[0]",
                 id="mitigant"),
    pytest.param(CO, "findings.0.assumptions.0", "Some saving is lost", IR, "invalid_value",
                 "findings[0].assumptions[0]", id="assumption"),
    pytest.param(CO, "findings.0.cited_item_refs.0", "B1", IR, "invalid_value", "findings[0].cited_item_refs[0]",
                 id="cited-ref"),
    pytest.param(CG, "coverage_exclusions.0.category", "input_and_commodity_prices", IR, "invalid_value",
                 "coverage_exclusions[0].category", id="excluded-category"),
    pytest.param(CG, "coverage_exclusions.0.reason", "Wind needs no fuel", IR, "invalid_value",
                 "coverage_exclusions[0].reason", id="exclusion-reason"),
    pytest.param(CO, "recommendations.0", "Start later", IR, "invalid_value", "recommendations[0]",
                 id="recommendation"),
]
# fmt: on


@pytest.mark.parametrize(
    ("base", "location", "text", "code", "reason", "path"), SURROGATE_CASES
)
def test_lone_surrogates_fail_at_the_first_check_that_reads_the_field(
    run, base, location, text, code, reason, path
):
    """Each string field fails its own first check; the action is unknown."""
    _rejects(run, base, {location: text + SURROGATE}, code, reason, path)


def test_line_feeds_are_allowed_in_text_fields(run):
    changes = {
        "decision.summary": "Close the desks.\nMove the work.",
        D0: "Payments may slow.\nInvoices move.",
        "findings.0.mitigants.0": "Move one region.\nThen the next.",
    }
    output = _completes(run, CO, changes)
    assert output["findings"][0]["description"] == changes[D0]
    assert output["findings"][0]["mitigants"] == [changes["findings.0.mitigants.0"]]


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("Costs" + chr(0x00A0) + "may rise.", id="no-break-space"),
        pytest.param("Costs" + chr(0x2028) + "may rise.", id="line-separator"),
        pytest.param("Costs" + chr(0x3000) + "may rise.", id="wide-space"),
        pytest.param("Costs~may rise.", id="tilde"),
        pytest.param("Costs" + chr(0xD7FF) + "may rise.", id="below-the-surrogates"),
        pytest.param("Costs" + chr(0xE000) + "may rise.", id="above-the-surrogates"),
        pytest.param(chr(0x00A0) * 12, id="only-no-break-spaces"),
        pytest.param(chr(0x2028) * 12, id="only-line-separators"),
        pytest.param(chr(0x2029) * 12, id="only-paragraph-separators"),
        pytest.param(chr(0x3000) * 12, id="only-wide-spaces"),
    ],
)
def test_unicode_spaces_and_separators_are_ordinary_text(run, text):
    plain = run(make(CO))
    output = run(make(CO, {D0: text}))
    assert output["status"] == "completed", output.get("error")
    assert output["findings"][0]["description"] == text
    assert output.keys() == plain.keys()
    changed = {key for key in output if output[key] != plain[key]}
    assert changed == {"findings"}
    assert output["findings"][0] == dict(plain["findings"][0], description=text)
    assert output["findings"][1:] == plain["findings"][1:]


def _text(base, location):
    return lambda n: make(base, {location: "x" * n})


def _list(location, entry):
    return lambda n: make(CO, {location: [entry] * n})


def _cited(n):
    refs = ["B%d" % (k + 1) for k in range(n)]
    return make(CO, {"business_data": items(n), "findings.0.cited_item_refs": refs})


# fmt: off
LIST_CAPS = [
    ("business-data", lambda n: make(CO, {"business_data": items(n)}), 500, "business_data"),
    ("financial-data", lambda n: make(CO, {"financial_data": FINANCIAL + items(n - 2, "cost_model")}), 500,
     "financial_data"),
    ("data-sources", lambda n: make(CO, {"data_sources": sources(n)}), 200, "data_sources"),
    ("domains", lambda n: make(CO, {"declared_risk_domains": domains(n)}), 50, "declared_risk_domains"),
    ("jurisdictions", lambda n: make(CO, {"declared_jurisdictions": jurisdictions(n)}), 50, "declared_jurisdictions"),
    ("findings", lambda n: make(CO, {"findings": findings(n)}), 100, "findings"),
    ("mitigants", _list("findings.0.mitigants", "Move one region."), 20, "findings[0].mitigants"),
    ("assumptions", _list("findings.0.assumptions", "Some saving is lost."), 5, "findings[0].assumptions"),
    ("cited-refs", _cited, 20, "findings[0].cited_item_refs"),
    ("exclusions", all_excluded, 6, "coverage_exclusions"),
    ("recommendations", _list("recommendations", "Start after signing."), 50, "recommendations"),
]
TEXT_CAPS = [
    ("title", _text(CO, "decision.title"), 200, "decision.title"),
    ("summary", _text(CO, "decision.summary"), 4000, "decision.summary"),
    ("metric", _text(CO, "business_data.0.metric"), 120, "business_data[0].metric"),
    ("value", _text(CO, "business_data.0.value"), 200, "business_data[0].value"),
    ("unit", _text(CO, "business_data.0.unit"), 40, "business_data[0].unit"),
    ("period", _text(CO, "financial_data.0.period"), 40, "financial_data[0].period"),
    ("source-description", _text(CO, "data_sources.0.description"), 500, "data_sources[0].description"),
    ("scope-reference", _text(CO, "engagement_scope.scope_reference"), 128, "engagement_scope.scope_reference"),
    ("description", _text(CO, D0), 2000, P0),
    ("mitigant", _text(CO, "findings.0.mitigants.0"), 500, "findings[0].mitigants[0]"),
    ("assumption", _text(CO, "findings.0.assumptions.0"), 1000, "findings[0].assumptions[0]"),
    ("exclusion-reason", _text(CG, "coverage_exclusions.0.reason"), 300, "coverage_exclusions[0].reason"),
    ("recommendation", _text(CO, "recommendations.0"), 1000, "recommendations[0]"),
]
SHORTEST = [
    ("title", _text(CO, "decision.title"), 3, "decision.title"),
    ("summary", _text(CO, "decision.summary"), 10, "decision.summary"),
    ("description", _text(CO, D0), 10, P0),
    ("mitigant", _text(CO, "findings.0.mitigants.0"), 3, "findings[0].mitigants[0]"),
    ("assumption", _text(CO, "findings.0.assumptions.0"), 5, "findings[0].assumptions[0]"),
    ("exclusion-reason", _text(CG, "coverage_exclusions.0.reason"), 10, "coverage_exclusions[0].reason"),
    ("recommendation", _text(CO, "recommendations.0"), 5, "recommendations[0]"),
]
EMPTY_LISTS = ["business_data", "financial_data", "data_sources", "declared_risk_domains", "declared_jurisdictions",
               "findings", "findings.0.assumptions"]
SIZE_CASES = (
    [pytest.param(build, cap, None, id=f"{name}-at-cap") for name, build, cap, _ in LIST_CAPS + TEXT_CAPS]
    + [pytest.param(build, cap + 1, {"reason": "size_cap", "path": path, "limit": cap}, id=f"{name}-over-cap")
       for name, build, cap, path in LIST_CAPS + TEXT_CAPS]
    + [pytest.param(build, low, None, id=f"{name}-shortest") for name, build, low, _ in SHORTEST]
    + [pytest.param(build, low - 1, {"reason": "out_of_range", "path": path}, id=f"{name}-too-short")
       for name, build, low, path in SHORTEST]
    + [pytest.param(_list(location, None), 0, {"reason": "out_of_range", "path": location.replace(".0.", "[0].")},
                    id=f"no-{location}") for location in EMPTY_LISTS]
    + [pytest.param(_list(location, None), 0, None, id=f"empty-{location}")
       for location in ("findings.0.mitigants", "findings.0.cited_item_refs", "recommendations")]
)
# fmt: on


@pytest.mark.parametrize(("build", "value", "detail"), SIZE_CASES)
def test_size_caps_and_ranges(run, build, value, detail):
    output = run(build(value))
    if detail is None:
        assert output["status"] == "completed", output.get("error")
    else:
        assert error_of(output) == (IR, detail)


# --------------------------------------------------------------------------
# Host decimal settings
# --------------------------------------------------------------------------

# The child changes the decimal defaults and its thread's context before the
# skill is imported, then runs every params fixture given on standard input.
HOST_DECIMAL_CHILD = """
import decimal, json, sys
if sys.argv[1] == "altered":
    for ctx in (decimal.DefaultContext, decimal.getcontext()):
        ctx.Emax = 2
        ctx.capitals = 0
        ctx.traps[decimal.Inexact] = True
        ctx.traps[decimal.Rounded] = True
from skills.finance.decision_risk_findings_draft_compiler.skill import (
    DecisionRiskFindingsDraftCompilerSkill,
)
skill = DecisionRiskFindingsDraftCompilerSkill()
outputs = [skill.execute(params) for params in json.loads(sys.stdin.read())]
sys.stdout.write(json.dumps(outputs, sort_keys=True, separators=(",", ":")))
"""


def _run_with_host_decimal(mode):
    env = dict(os.environ)
    env["PYTHONPATH"] = str(REPO_ROOT)
    env["PYTHONHASHSEED"] = "0"
    fixtures = [PARAMS[name] for name in sorted(PARAMS)]
    proc = subprocess.run(
        [sys.executable, "-B", "-c", HOST_DECIMAL_CHILD, mode],
        input=json.dumps(fixtures),
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    return proc.stdout


def test_output_does_not_depend_on_the_host_decimal_settings():
    """Changed decimal defaults and thread context leave every output unchanged."""
    default = _run_with_host_decimal("default")
    assert json.loads(default) == [EXPECTED[name] for name in sorted(PARAMS)]
    assert _run_with_host_decimal("altered") == default


# --------------------------------------------------------------------------
# Source rules the shared guard does not check
# --------------------------------------------------------------------------

TEXT_FOLDING = frozenset(
    "lower upper casefold title swapcase capitalize isdigit isnumeric isalpha "
    "isalnum isspace splitlines".split(" ")
)
DECIMAL_CONTEXT = frozenset(
    "getcontext setcontext localcontext DefaultContext BasicContext "
    "ExtendedContext".split(" ")
)
NEEDS_ARGUMENT = frozenset({"split", "strip", "lstrip", "rstrip"})
PATTERN_CALLS = frozenset(
    "compile search match fullmatch sub subn split findall finditer".split(" ")
)
UNICODE_CLASS = re.compile("\\\\[dDwWsSbB]", re.ASCII)


def _is_re_attribute(node, name):
    return (
        isinstance(node, ast.Attribute)
        and node.attr == name
        and isinstance(node.value, ast.Name)
        and node.value.id == "re"
    )


def _name_rules(node, name):
    found = []
    if name == "float":
        found.append("float")
    if name in DECIMAL_CONTEXT:
        found.append("decimal-context")
    if name == "fromisoformat":
        found.append("date-parsing")
    if name == "unicodedata":
        found.append("unicode-database")
    if isinstance(node, ast.Attribute) and name in TEXT_FOLDING:
        found.append("text-folding")
    if isinstance(node, ast.Attribute) and name in ("IGNORECASE", "I"):
        found.append("case-insensitive-pattern")
    return found


def _call_rules(node):
    found = []
    if node.func.attr in NEEDS_ARGUMENT and not node.args and not node.keywords:
        found.append("argument-less-strip-or-split")
    if _is_re_attribute(node.func, node.func.attr) and node.func.attr in PATTERN_CALLS:
        parts = list(node.args) + [keyword.value for keyword in node.keywords]
        inner = [sub for part in parts for sub in ast.walk(part)]
        if not any(_is_re_attribute(sub, "ASCII") for sub in inner):
            found.append("pattern-without-ascii")
        first = node.args[0] if node.args else None
        if isinstance(first, ast.Constant) and isinstance(first.value, str):
            if UNICODE_CLASS.search(first.value):
                found.append("unicode-class")
    return found


def rule_findings(source):
    """Return one rule name per place where ``source`` breaks a source rule."""
    found = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Name):
            found += _name_rules(node, node.id)
        elif isinstance(node, ast.Attribute):
            found += _name_rules(node, node.attr)
        elif isinstance(node, ast.alias):
            found += _name_rules(node, node.name)
        elif isinstance(node, ast.Constant) and isinstance(node.value, float):
            found.append("float")
        elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            found.append("float")
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            found += _call_rules(node)
    return found


RULE_CONTROLS = [
    ("x = 0.5", "float"),
    ("y = float(z)", "float"),
    ("q = a / b", "float"),
    ("from decimal import getcontext", "decimal-context"),
    ("c = decimal.localcontext()", "decimal-context"),
    ("d = date.fromisoformat(s)", "date-parsing"),
    ("import unicodedata", "unicode-database"),
    ("t = s.lower()", "text-folding"),
    ("t = s.casefold()", "text-folding"),
    ("t = s.isdigit()", "text-folding"),
    ("lines = s.splitlines()", "text-folding"),
    ("parts = s.split()", "argument-less-strip-or-split"),
    ("t = s.strip()", "argument-less-strip-or-split"),
    ("p = re.compile('[a-z]+')", "pattern-without-ascii"),
    ("m = re.fullmatch('[a-z]+', s)", "pattern-without-ascii"),
    ("p = re.compile('[a-z]+', re.IGNORECASE | re.ASCII)", "case-insensitive-pattern"),
    ("p = re.compile(r'\\w+', re.ASCII)", "unicode-class"),
]
CLEAN_CONTROLS = [
    "p = re.compile('[a-z]+', re.ASCII)",
    "t = s.strip(' \\n')",
    "parts = s.split(',')",
    "n = a // b",
    "total = CTX.add(a, b)",
    "ok = ch.isdecimal() and ch not in '0123456789'",
]


def test_runtime_modules_follow_the_text_number_and_date_rules():
    """No float, no thread decimal context, no fromisoformat and ASCII-only text.

    The one Unicode-dependent test the skill uses, str.isdecimal(), finds decimal
    digits other than 0 to 9 and is allowed.
    """
    modules = sorted(
        path
        for path in BUNDLE.rglob("*.py")
        if path.name != "test_skill.py" and "__pycache__" not in path.parts
    )
    assert [path.name for path in modules] == ["__init__.py", "skill.py"]
    for path in modules:
        assert rule_findings(path.read_text(encoding="utf-8")) == [], path.name
    for source, rule in RULE_CONTROLS:
        assert rule in rule_findings(source), source
    for source in CLEAN_CONTROLS:
        assert rule_findings(source) == [], source
