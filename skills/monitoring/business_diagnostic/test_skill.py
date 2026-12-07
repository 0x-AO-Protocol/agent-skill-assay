# SPDX-License-Identifier: MIT
"""Bundle tests for monitoring/business_diagnostic.

All tests are offline and deterministic: fixtures under fixtures/ and kb/
exercise the published interface, including the end-to-end examples, every
closed-registry error code in its documented order, the honest state,
boundary dates, numeric indicators and their rules, targets and the required
pace, the earlier outputs reproduced byte for byte, and bit-identical repeat
execution. No network access is required or permitted.
"""

import ast
import copy
import hashlib
import json
import os
import re
import subprocess
import sys

import jsonschema
import pytest

from skill_assay.core.loader import SkillLoader

from . import skill as skill_module
from .skill import (
    ERROR_REGISTRY,
    INVALID_MARKS_SCHEMA,
    INVALID_REQUEST,
    REASON_RESOLUTION_DATE_PASSED,
    BusinessDiagnosticSkill,
)

BUNDLE_DIR = os.path.dirname(__file__)
FIXTURES_DIR = os.path.join(BUNDLE_DIR, "fixtures")
KB_DIR = os.path.join(BUNDLE_DIR, "kb")
SCHEMAS_DIR = os.path.join(BUNDLE_DIR, "schemas")
REGISTRY_ID = "monitoring/business_diagnostic"

# One minimal fixture per closed-registry code. test_error_fixtures_cover_registry
# pins this mapping to ERROR_REGISTRY so no code can be added without a test.
ERROR_FIXTURES = {
    "INVALID_REQUEST": "error_invalid_request.json",
    "UNKNOWN_ACTION": "error_unknown_action.json",
    "INVALID_AS_OF": "error_invalid_as_of.json",
    "INVALID_FRAMEWORK_SCHEMA": "error_invalid_framework_schema.json",
    "INVALID_MARKS_SCHEMA": "error_invalid_marks_schema.json",
    "INVALID_OBSERVATIONS_SCHEMA": "error_invalid_observations_schema.json",
    "INVALID_OUTCOME_SCHEMA": "error_invalid_outcome_schema.json",
    "UNKNOWN_SCENARIO_ID": "error_unknown_scenario_id.json",
    "UNKNOWN_INDICATOR_ID": "error_unknown_indicator_id.json",
    "DUPLICATE_OBSERVATION": "error_duplicate_observation.json",
    "MARK_OUT_OF_RANGE": "error_mark_out_of_range.json",
    "MARKS_NOT_NORMALIZED": "error_marks_not_normalized.json",
    "OBSERVATION_PREDATES_MARKS": "error_observation_predates_marks.json",
    "OBSERVATION_AFTER_RESOLUTION": "error_observation_after_resolution.json",
    "UNKNOWN_METRIC": "error_unknown_metric.json",
}

# The outputs of the earlier release, captured once by running its skill.py on
# every fixture input and on every request its tests built.
REGRESSION_FILE = "regression_v0_1_0.json"
REGRESSION_SHA256 = "e465b5fda172b209747c98eaeeb03a11ed5d4e5757bdd88874331a489ebbf630"
EVALUATE = "example_evaluate_params.json"
RULE = "numeric_indicator_params.json"
TARGET = "numeric_target_params.json"
NULL_LATEST = "numeric_null_latest_params.json"
# Fixture inputs added after the earlier release: they are not regression cases.
NEW_FIXTURE_INPUTS = {RULE, TARGET, NULL_LATEST, "error_unknown_metric.json"}

NORM_VERSION = "norms-1.0.0"
ISSUER = dict(name="Masa", email="masa88keith@gmail.com", github="mrmasa88", org="AO")
COMMON_ECONOMIC_EFFECT = {
    "claim": "Performs the task in deterministic code instead of LLM generation, "
    "reducing LLM token consumption.",
    "baseline_task": "The same task performed by an LLM agent without this skill "
    "(prompt-only).",
    "metric": "LLM tokens (input + output) per task run.",
    "method": "Run the skill's reference fixtures through (a) the baseline agent and "
    "(b) the same agent calling the skill; publish the median tokens per run for "
    "both and the reduction.",
}

EXPECTED_BUNDLE_FILES = set(
    "__init__.py card.json instructions.md manifest.yaml skill.py test_skill.py".split()
)
EXPECTED_SCHEMA_FILES = {
    f"{name}.schema.json"
    for name in "framework marks observations outcome output".split()
}
EXPECTED_KB_FILES = {"demo_scenarios.json"}
EXPECTED_FIXTURE_FILES = {f"{name}.json" for name in """
    card_ui_samples error_duplicate_observation error_invalid_as_of
    error_invalid_framework_schema error_invalid_marks_schema
    error_invalid_observations_schema error_invalid_outcome_schema
    error_invalid_request error_mark_out_of_range error_marks_missing_scenario
    error_marks_not_normalized error_observation_after_resolution
    error_observation_predates_marks error_unknown_action error_unknown_indicator_id
    error_unknown_metric error_unknown_scenario_id example_calibrate_params
    example_evaluate_params example_marks_history expected_brier_trend
    expected_calibrate expected_evaluate expected_numeric_indicator
    expected_numeric_null_latest expected_numeric_target
    expected_resolution_date_passed numeric_indicator_params
    numeric_null_latest_params numeric_target_params regression_v0_1_0
    resolution_date_passed_params
    """.split()}
# The params fixture each card sample is the output of, in sample order.
CARD_SAMPLE_SOURCES = (EVALUATE, "example_calibrate_params.json", TARGET)
NEW_KEYS = ("derived_indicators", "projections")
FLAG_KEYS = "calibration fired_any marks_stale insufficient insufficient_data".split()


def _load_json(folder, name):
    with open(os.path.join(folder, name), "r", encoding="utf-8") as handle:
        return json.load(handle)


def _fixture(name):
    return _load_json(FIXTURES_DIR, name)


PARAMS_FIXTURES = sorted(
    name for name in os.listdir(FIXTURES_DIR) if name.endswith("_params.json")
)
REGRESSION = _fixture(REGRESSION_FILE)


def _canonical(value):
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )


def _validator(name):
    schema = _load_json(SCHEMAS_DIR, name)
    return jsonschema.Draft202012Validator(
        schema, format_checker=jsonschema.FormatChecker()
    )


def _run(skill, params):
    """Run execute() on a copy of params and check the output against its schema."""
    result = skill.execute(copy.deepcopy(params))
    _validator("output.schema.json").validate(result)
    return result


DROP = object()


def _edit(params, path, value):
    """Set the value at a dotted path such as "observations.0.as_of", or drop it."""
    keys = [int(key) if key.isdigit() else key for key in path.split(".")]
    target = params
    for key in keys[:-1]:
        target = target[key]
    if value is DROP:
        del target[keys[-1]]
    else:
        target[keys[-1]] = value
    return params


def _request(name, *changes):
    params = _fixture(name)
    for path, value in changes:
        _edit(params, path, value)
    return params


@pytest.fixture
def skill():
    return BusinessDiagnosticSkill()


@pytest.fixture
def manifest():
    import yaml

    with open(os.path.join(BUNDLE_DIR, "manifest.yaml"), "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


@pytest.fixture
def evaluate_params():
    return _load_json(FIXTURES_DIR, "example_evaluate_params.json")


@pytest.fixture
def calibrate_params():
    return _load_json(FIXTURES_DIR, "example_calibrate_params.json")


def _assert_error(result, code):
    assert result["status"] == "error"
    assert result["error"]["code"] == code
    assert result["error"]["detail"]
    assert "scenarios" not in result


def _assert_exact_error(result, code, detail):
    _assert_error(result, code)
    assert result["error"]["detail"] == detail


def test_skill_manifest_consistency(skill, manifest, evaluate_params, calibrate_params):
    assert skill.manifest["name"] == manifest["name"]
    assert manifest["name"] == "monitoring/business_diagnostic"
    assert skill.manifest["version"] == manifest["version"]
    assert manifest["requirements"] == []
    assert "env_vars" not in manifest
    assert "output" not in manifest
    # The skill reads no file: its in-code manifest is manifest.yaml without the
    # provenance block, whose content hash covers skill.py itself.
    expected = dict(manifest)
    del expected["provenance"]
    assert skill_module.MANIFEST == expected
    assert skill.manifest == skill_module.MANIFEST
    # The two numeric keys are present only when the framework declares a rule
    # or a target; every other output key is present on every completed run.
    assert set(NEW_KEYS) <= set(manifest["outputs"])
    for params in (evaluate_params, calibrate_params):
        result = skill.execute(params)
        for key in manifest["outputs"]:
            assert (key in result) is (key not in NEW_KEYS), key
    result = skill.execute(_fixture(RULE))
    for key in manifest["outputs"]:
        assert key in result


def test_manifest_identity_matches_folder(manifest):
    category = os.path.basename(os.path.dirname(BUNDLE_DIR))
    folder = os.path.basename(BUNDLE_DIR)
    assert manifest["name"] == f"{category}/{folder}"


def test_manifest_parameters_validate_fixtures(
    skill, evaluate_params, calibrate_params
):
    assert skill.validate_params(evaluate_params) is True
    assert skill.validate_params(calibrate_params) is True
    assert len(PARAMS_FIXTURES) == 6
    for name in PARAMS_FIXTURES:
        assert skill.validate_params(_fixture(name)) is True, name


def test_skill_loader_can_import():
    bundle = SkillLoader.load_skill("monitoring/business_diagnostic")
    assert bundle["manifest"]["name"] == "monitoring/business_diagnostic"
    assert hasattr(bundle["module"], "BusinessDiagnosticSkill")


def test_error_registry_is_closed_and_final():
    assert ERROR_REGISTRY == frozenset(
        {
            "INVALID_REQUEST",
            "UNKNOWN_ACTION",
            "INVALID_AS_OF",
            "INVALID_FRAMEWORK_SCHEMA",
            "INVALID_MARKS_SCHEMA",
            "INVALID_OBSERVATIONS_SCHEMA",
            "INVALID_OUTCOME_SCHEMA",
            "UNKNOWN_SCENARIO_ID",
            "UNKNOWN_INDICATOR_ID",
            "DUPLICATE_OBSERVATION",
            "MARK_OUT_OF_RANGE",
            "MARKS_NOT_NORMALIZED",
            "OBSERVATION_PREDATES_MARKS",
            "OBSERVATION_AFTER_RESOLUTION",
            "UNKNOWN_METRIC",
        }
    )


def test_error_fixtures_cover_registry():
    assert set(ERROR_FIXTURES) == set(ERROR_REGISTRY)


@pytest.mark.parametrize("code", sorted(ERROR_FIXTURES))
def test_each_error_code_from_its_fixture(skill, code):
    params = _load_json(FIXTURES_DIR, ERROR_FIXTURES[code])
    _assert_error(skill.execute(params), code)


def test_marks_missing_scenario_is_marks_schema_error(skill):
    params = _load_json(FIXTURES_DIR, "error_marks_missing_scenario.json")
    result = skill.execute(params)
    _assert_error(result, INVALID_MARKS_SCHEMA)
    assert "D" in result["error"]["detail"]


def test_e2e_evaluate_matches_expected_exactly(skill, evaluate_params):
    expected = _load_json(FIXTURES_DIR, "expected_evaluate.json")
    result = skill.execute(evaluate_params)
    assert result == expected
    assert json.dumps(result, sort_keys=True) == json.dumps(expected, sort_keys=True)


def test_e2e_calibrate_matches_expected_exactly(skill, calibrate_params):
    expected = _load_json(FIXTURES_DIR, "expected_calibrate.json")
    result = skill.execute(calibrate_params)
    assert result == expected
    assert result["calibration"]["brier"] == 0.425
    assert result["calibration"]["brier_trend"] is None


def test_kb_demo_framework_equals_e2e_framework(evaluate_params):
    demo = _load_json(KB_DIR, "demo_scenarios.json")
    assert demo["framework"] == evaluate_params["framework"]
    assert demo["generated_at"]
    assert demo["sources"]


def test_repeat_execution_is_bit_identical(skill, evaluate_params, calibrate_params):
    for params in (evaluate_params, calibrate_params):
        first = skill.execute(copy.deepcopy(params))
        second = skill.execute(copy.deepcopy(params))
        assert json.dumps(first, sort_keys=True) == json.dumps(second, sort_keys=True)


REPOSITORY_ROOT = os.path.abspath(
    os.path.join(BUNDLE_DIR, os.pardir, os.pardir, os.pardir)
)
# A child process that runs every request read from standard input and writes
# one canonical output per line; an exception is written as its name. With the
# argument "altered" it first changes the default and the thread's decimal
# context, as a host might before importing the skill. It opens no file.
HOST_CONTEXT_CHILD = r"""
import decimal
import json
import sys

if sys.argv[1] == "altered":
    for context in (decimal.DefaultContext, decimal.getcontext()):
        context.Emax = 2
        context.capitals = 0
        context.traps[decimal.Inexact] = True
        context.traps[decimal.Rounded] = True

from skills.monitoring.business_diagnostic.skill import BusinessDiagnosticSkill

skill = BusinessDiagnosticSkill()
for request in json.loads(sys.stdin.read()):
    try:
        output = skill.execute(request)
    except Exception as error:
        output = {"raised": type(error).__name__}
    text = json.dumps(
        output, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
        allow_nan=False,
    )
    sys.stdout.buffer.write(text.encode("utf-8") + b"\n")
"""


def _run_in_child(requests, mode):
    environment = dict(os.environ)
    environment["PYTHONPATH"] = REPOSITORY_ROOT
    environment["PYTHONHASHSEED"] = "0"
    return subprocess.run(
        [sys.executable, "-B", "-c", HOST_CONTEXT_CHILD, mode],
        input=json.dumps(requests).encode("ascii"),
        env=environment,
        capture_output=True,
        check=False,
        timeout=120,
    )


def test_results_do_not_depend_on_the_host_decimal_context(skill):
    """A host that changes the default and the thread's decimal context before
    it imports the skill gets the same output bytes for every params fixture."""
    requests = [_fixture(name) for name in PARAMS_FIXTURES]
    assert len(requests) == 6
    plain = _run_in_child(requests, "plain")
    assert plain.returncode == 0, plain.stderr.decode("utf-8", "replace")
    expected = plain.stdout.splitlines()
    in_process = [_canonical(skill.execute(copy.deepcopy(item))) for item in requests]
    assert expected == [text.encode("utf-8") for text in in_process]
    altered = _run_in_child(requests, "altered")
    assert dict(zip(PARAMS_FIXTURES, altered.stdout.splitlines())) == dict(
        zip(PARAMS_FIXTURES, expected)
    )
    assert altered.stdout == plain.stdout


# A child that runs the request read from standard input, with the mark of
# scenario A first set in code to 10 ** (digits - 1) when digits are given, under
# the integer-to-text limit of its environment; it prints the canonical output,
# or the name of an exception. It opens no file.
DIGIT_LIMIT_CHILD = r"""
import json, sys
from skills.monitoring.business_diagnostic.skill import BusinessDiagnosticSkill
request = json.loads(sys.stdin.read())
if sys.argv[1:]:
    request["marks"]["values"]["A"] = 10 ** (int(sys.argv[1]) - 1)
try:
    output = BusinessDiagnosticSkill().execute(request)
except Exception as error:
    output = {"raised": type(error).__name__}
print(json.dumps(output, sort_keys=True, separators=(",", ":"), ensure_ascii=False))
"""


def _run_under_digit_limit(request, limit, *digits):
    environment = dict(os.environ, PYTHONPATH=REPOSITORY_ROOT, PYTHONHASHSEED="0")
    environment["PYTHONINTMAXSTRDIGITS"] = str(limit)
    completed = subprocess.run(
        [sys.executable, "-B", "-c", DIGIT_LIMIT_CHILD, *map(str, digits)],
        input=json.dumps(request).encode("ascii"),
        env=environment,
        capture_output=True,
        timeout=120,
    )
    assert completed.returncode == 0, completed.stderr.decode("utf-8", "replace")
    return completed.stdout


def _range_error(text):
    detail = "marks.values.A: " + text + " is outside [0.001, 0.999]"
    envelope = dict(status="error", error=dict(code="MARK_OUT_OF_RANGE", detail=detail))
    return (_canonical(envelope) + "\n").encode("utf-8")


@pytest.mark.parametrize("limit", [0, 640, 4300])
@pytest.mark.parametrize("digits", [701, 4301])
def test_integral_mark_out_of_range_keeps_its_detail_under_any_digit_limit(
    digits, limit
):
    """An integral mark set in code outside the range gets the earlier range
    error, all its digits written out, whatever the integer-to-text limit."""
    output = _run_under_digit_limit(_fixture(EVALUATE), limit, digits)
    assert output == _range_error("1" + "0" * (digits - 1))


@pytest.mark.parametrize("value, text", [(1.5, "1.5"), (2.0, "2.0"), (1e300, "1e+300")])
def test_non_integral_mark_out_of_range_keeps_its_detail(value, text):
    request = _request(EVALUATE, ("marks.values.A", value))
    assert _run_under_digit_limit(request, 640) == _range_error(text)


def test_brier_trend_sorted_ascending_by_marked_on(skill, calibrate_params):
    params = dict(calibrate_params)
    params["marks_history"] = _load_json(FIXTURES_DIR, "example_marks_history.json")
    assert (
        params["marks_history"][0]["marked_on"]
        > params["marks_history"][1]["marked_on"]
    )
    result = skill.execute(params)
    assert result["status"] == "completed"
    assert result["calibration"]["brier_trend"] == _load_json(
        FIXTURES_DIR, "expected_brier_trend.json"
    )


def test_non_exhaustive_updates_independently(skill, evaluate_params):
    params = copy.deepcopy(evaluate_params)
    params["framework"]["exhaustive"] = False
    result = skill.execute(params)
    assert [row["id"] for row in result["scenarios"]] == ["A", "B", "C", "D"]
    by_id = {row["id"]: row for row in result["scenarios"]}
    assert by_id["A"]["model_implied"] == 0.324
    assert by_id["B"]["model_implied"] == 0.332
    assert by_id["C"]["model_implied"] == 0.3
    assert by_id["D"]["model_implied"] == 0.1
    assert by_id["C"]["delta"] == 0.0
    assert by_id["A"]["fired"] == ["I01"]
    assert by_id["C"]["fired"] == []


def test_observed_no_moves_in_negative_direction(skill, evaluate_params):
    params = copy.deepcopy(evaluate_params)
    params["framework"]["exhaustive"] = False
    params["observations"][0]["observed"] = "no"
    result = skill.execute(params)
    assert [row["id"] for row in result["scenarios"]] == ["A", "B", "C", "D"]
    by_id = {row["id"]: row for row in result["scenarios"]}
    assert by_id["A"]["model_implied"] == 0.061
    assert by_id["A"]["delta"] == -0.089
    assert by_id["B"]["model_implied"] == 0.574
    assert by_id["B"]["delta"] == 0.124
    assert by_id["A"]["fired"] == ["I01"]
    assert by_id["B"]["fired"] == ["I01"]
    assert result["fired_any"] is True


def test_identity_without_indicators_or_observations(skill, evaluate_params):
    params = copy.deepcopy(evaluate_params)
    params["framework"]["indicators"] = []
    params["observations"] = []
    result = skill.execute(params)
    assert result["status"] == "completed"
    assert result["fired_any"] is False
    assert [row["id"] for row in result["scenarios"]] == ["A", "B", "C", "D"]
    for row in result["scenarios"]:
        assert row["model_implied"] == row["operator_mark"]
        assert row["delta"] == 0.0
        assert row["fired"] == []


def test_marks_stale_boundary(skill, evaluate_params):
    on_due = copy.deepcopy(evaluate_params)
    on_due["as_of"] = "2026-10-16"
    assert skill.execute(on_due)["marks_stale"] is False
    after_due = copy.deepcopy(evaluate_params)
    after_due["as_of"] = "2026-10-17"
    assert skill.execute(after_due)["marks_stale"] is True


def test_resolution_date_passed_is_honest_state(skill):
    params = _load_json(FIXTURES_DIR, "resolution_date_passed_params.json")
    expected = _load_json(FIXTURES_DIR, "expected_resolution_date_passed.json")
    result = skill.execute(params)
    assert result == expected
    assert result["insufficient"] is True
    assert result["insufficient_data"][0]["reason"] == REASON_RESOLUTION_DATE_PASSED
    assert "error" not in result


def test_day_before_resolution_still_computes(skill, evaluate_params):
    params = copy.deepcopy(evaluate_params)
    params["as_of"] = "2027-12-30"
    result = skill.execute(params)
    assert result["insufficient"] is False
    assert result["calibration"]["days_to_resolution"] == 1
    assert result["scenarios"][0]["model_implied"] == 0.307
    assert result["scenarios"] == _fixture("expected_evaluate.json")["scenarios"]


def test_error_envelope_and_completed_run_never_mix(skill, evaluate_params):
    completed = skill.execute(evaluate_params)
    assert completed["status"] == "completed"
    assert "error" not in completed
    broken = dict(evaluate_params)
    broken["action"] = "forecast"
    errored = skill.execute(broken)
    assert errored["status"] == "error"
    assert "scenarios" not in errored
    assert errored["error"]["code"] in ERROR_REGISTRY


def test_unexpected_top_level_property_is_rejected(skill, evaluate_params):
    params = dict(evaluate_params)
    params["extra"] = 1
    _assert_error(skill.execute(params), INVALID_REQUEST)


def test_non_object_parameters_is_invalid_request(skill):
    _assert_error(skill.execute(["evaluate"]), INVALID_REQUEST)


def test_skill_module_uses_no_clock_and_no_network():
    source_path = os.path.join(BUNDLE_DIR, "skill.py")
    with open(source_path, "r", encoding="utf-8") as handle:
        source = handle.read()
    assert "date.today(" not in source
    assert "datetime.now(" not in source
    assert "time.time(" not in source
    imports = re.findall(r"^(?:import|from)\s+([\w.]+)", source, re.MULTILINE)
    forbidden = {"socket", "http", "urllib", "requests", "ssl", "ftplib"}
    imported_roots = {name.split(".")[0] for name in imports}
    assert not (imported_roots & forbidden)
    assert not hasattr(skill_module, "socket")


# --------------------------------------------------------------------------
# Bundle shape and manifest
# --------------------------------------------------------------------------


def test_bundle_file_set_is_complete():
    def listing(root):
        names = set()
        for folder, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if d != "__pycache__"]
            for name in files:
                if name != ".DS_Store":
                    names.add(os.path.relpath(os.path.join(folder, name), root))
        return names

    assert listing(FIXTURES_DIR) == EXPECTED_FIXTURE_FILES
    assert listing(SCHEMAS_DIR) == EXPECTED_SCHEMA_FILES
    assert listing(KB_DIR) == EXPECTED_KB_FILES
    assert listing(BUNDLE_DIR) == (
        EXPECTED_BUNDLE_FILES
        | {os.path.join("fixtures", n) for n in EXPECTED_FIXTURE_FILES}
        | {os.path.join("schemas", n) for n in EXPECTED_SCHEMA_FILES}
        | {os.path.join("kb", n) for n in EXPECTED_KB_FILES}
    )


def test_manifest_declares_the_standard_fields(manifest):
    assert manifest["name"] == REGISTRY_ID
    assert manifest["version"] == "0.2.0"
    assert manifest["category"] == "monitoring"
    assert manifest["origin"] == "ao_defined"
    assert "serves_dwa" not in manifest
    assert manifest["issuer"] == ISSUER
    assert manifest["trust_tier"] == "L0"
    assert manifest["norm_version"] == NORM_VERSION
    assert manifest["economic_effect"] == COMMON_ECONOMIC_EFFECT
    assert manifest["requirements"] == []
    assert "env_vars" not in manifest
    provenance = manifest["provenance"]
    assert set(provenance) == {"anchor", "content_sha256", "authored_on"}
    assert provenance["anchor"] == "repository"
    assert re.fullmatch("[0-9a-f]{64}", provenance["content_sha256"], re.ASCII)
    assert re.fullmatch("[0-9]{4}-[0-9]{2}-[0-9]{2}", provenance["authored_on"])
    lines = [line for line in manifest["constitution"].split("\n") if line]
    assert 2 <= len(lines) <= 5
    for number, line in enumerate(lines, start=1):
        assert line.startswith(f"{number}. "), line
    for key in NEW_KEYS:
        assert manifest["outputs"][key]["description"]


def test_card_samples_are_outputs_of_their_params_fixtures(skill):
    samples = _fixture("card_ui_samples.json")
    assert list(samples) == ["samples"]
    assert len(samples["samples"]) == len(CARD_SAMPLE_SOURCES)
    for sample, name in zip(samples["samples"], CARD_SAMPLE_SOURCES):
        assert sample == _run(skill, _fixture(name)), name
    card = _load_json(BUNDLE_DIR, "card.json")
    keys = [field["key"] for field in card["ui_schema"]["fields"]]
    assert "projections" in keys
    for key in keys:
        assert any(key in sample for sample in samples["samples"]), key


# --------------------------------------------------------------------------
# The earlier outputs, reproduced byte for byte
# --------------------------------------------------------------------------


def _keys(value):
    if isinstance(value, dict):
        for key, item in value.items():
            yield key
            yield from _keys(item)
    elif isinstance(value, list):
        for item in value:
            yield from _keys(item)


def test_regression_file_is_the_recorded_capture():
    with open(os.path.join(FIXTURES_DIR, REGRESSION_FILE), "rb") as handle:
        data = handle.read()
    assert hashlib.sha256(data).hexdigest() == REGRESSION_SHA256
    document = json.loads(data.decode("utf-8"))
    assert data.decode("utf-8") == _canonical(document) + "\n"
    assert sorted(document) == ["base_tree", "canonical_form", "cases", "changed"]
    cases = document["cases"]
    assert len({case["name"] for case in cases}) == len(cases) == 27
    assert len({_canonical(case["request"]) for case in cases}) == 27
    inputs = set()
    for case in cases:
        assert set(case) == {"name", "origin", "request", "output"}
        assert case["output"] == _canonical(json.loads(case["output"]))
        if case["origin"].startswith("fixtures/"):
            inputs.add(case["origin"][len("fixtures/") :])
            assert case["request"] == _fixture(case["origin"][len("fixtures/") :])
    fixture_inputs = {
        name
        for name in os.listdir(FIXTURES_DIR)
        if name.endswith("_params.json") or name.startswith("error_")
    }
    assert inputs == fixture_inputs - NEW_FIXTURE_INPUTS
    assert len(inputs) == 18


def test_regression_cases_use_no_new_field():
    for case in REGRESSION["cases"] + REGRESSION["changed"]:
        assert not {"metric", "rule", "targets"} & set(_keys(case["request"]))


@pytest.mark.parametrize(
    "case", REGRESSION["cases"], ids=[case["name"] for case in REGRESSION["cases"]]
)
def test_earlier_outputs_are_reproduced_byte_for_byte(skill, case):
    assert _canonical(_run(skill, case["request"])) == case["output"]


ISO = "expected an ISO date (YYYY-MM-DD)"
CALENDAR = "expected a valid calendar date"
FULL_WIDTH = str.maketrans(
    "0123456789", "\uff10\uff11\uff12\uff13\uff14\uff15\uff16\uff17\uff18\uff19"
)


def test_non_ascii_digit_date_keeps_its_code_with_the_pattern_detail(skill):
    (changed,) = REGRESSION["changed"]
    assert changed["request"]["as_of"] == "2026-09-02".translate(FULL_WIDTH)
    before = json.loads(changed["output_before"])
    after = json.loads(changed["output_after"])
    assert before["error"] == {"code": "INVALID_AS_OF", "detail": "as_of: " + CALENDAR}
    assert after["error"] == {"code": "INVALID_AS_OF", "detail": "as_of: " + ISO}
    assert changed["reason"]
    assert _canonical(_run(skill, changed["request"])) == changed["output_after"]


FW = "INVALID_FRAMEWORK_SCHEMA"
OBS = "INVALID_OBSERVATIONS_SCHEMA"
OTHER_DIGITS = "2026-08-31".translate(FULL_WIDTH)
LINE_FEED = "2026-08-31\n"
MARKS = INVALID_MARKS_SCHEMA
# Row: fixture, path, value, code, detail after the path. Dates with other decimal
# digits fail at the pattern; a trailing line feed passes it and fails the parse.
DATE_CASES = {
    "resolution date, other digits": (
        EVALUATE,
        "framework.resolution_date",
        OTHER_DIGITS,
        FW,
        ISO,
    ),
    "marks date, other digits": (EVALUATE, "marks.marked_on", OTHER_DIGITS, MARKS, ISO),
    "yes or no date, other digits": (
        EVALUATE,
        "observations.0.on",
        OTHER_DIGITS,
        OBS,
        ISO,
    ),
    "numeric date, other digits": (
        RULE,
        "observations.0.as_of",
        OTHER_DIGITS,
        OBS,
        ISO,
    ),
    "request date, line feed": (
        EVALUATE,
        "as_of",
        LINE_FEED,
        "INVALID_AS_OF",
        CALENDAR,
    ),
    "numeric date, line feed": (RULE, "observations.0.as_of", LINE_FEED, OBS, CALENDAR),
}


def _where(path):
    return re.sub(r"\.([0-9]+)", r"[\1]", path, flags=re.ASCII)


@pytest.mark.parametrize("case", list(DATE_CASES.values()), ids=list(DATE_CASES))
def test_dates_are_matched_with_ascii_digits_then_parsed(skill, case):
    name, path, value, code, message = case
    params = _request(name, (path, value))
    _assert_exact_error(_run(skill, params), code, f"{_where(path)}: {message}")


# --------------------------------------------------------------------------
# Numeric indicators and observations: the documented examples
# --------------------------------------------------------------------------


def _revenue(value, as_of):
    return {"metric": "revenue", "value": value, "as_of": as_of}


def test_framework_without_rules_or_targets_adds_no_new_keys(skill, evaluate_params):
    expected = _fixture("expected_evaluate.json")
    assert _run(skill, evaluate_params) == expected
    # An empty target list declares no target.
    assert _run(skill, _request(EVALUATE, ("framework.targets", []))) == expected


def test_numeric_observation_at_or_above_threshold_derives_yes(skill):
    expected = _fixture("expected_numeric_indicator.json")
    result = _run(skill, _fixture(RULE))
    assert _canonical(result) == _canonical(expected)
    plain = _fixture("expected_evaluate.json")
    assert {key: result[key] for key in plain} == plain
    entry = dict(indicator="I01", metric="revenue", value="9800.00", as_of="2026-08-31")
    assert result["derived_indicators"] == [dict(entry, observed="yes")]
    assert result["projections"] == []


def test_numeric_observation_below_threshold_derives_no(skill):
    result = _run(skill, _request(RULE, ("observations.0.value", "8500.00")))
    assert [row["observed"] for row in result["derived_indicators"]] == ["no"]
    expected = _run(skill, _request(EVALUATE, ("observations.0.observed", "no")))
    for key in ["scenarios"] + FLAG_KEYS:
        assert result[key] == expected[key]
    assert result["scenarios"] != _fixture("expected_evaluate.json")["scenarios"]


def test_target_reports_gap_and_required_pace(skill):
    result = _run(skill, _fixture(TARGET))
    assert _canonical(result) == _canonical(_fixture("expected_numeric_target.json"))
    (projection,) = result["projections"]
    assert projection["latest"] == {"value": "9800.00", "as_of": "2026-08-31"}
    assert (projection["gap"], projection["status"]) == ("2200.00", "computed")
    assert projection["days_left"] == 487
    assert projection["required_per_day"] == "4.517454"
    assert projection["observed_per_day"] == "26.666667"
    assert projection["on_pace"] is True
    assert result["derived_indicators"][0]["observed"] == "yes"
    plain = _fixture("expected_evaluate.json")
    assert {key: result[key] for key in plain} == plain


def test_null_latest_value_leaves_indicator_and_target_unobserved(skill):
    result = _run(skill, _fixture(NULL_LATEST))
    assert _canonical(result) == _canonical(
        _fixture("expected_numeric_null_latest.json")
    )
    assert result["derived_indicators"][0]["observed"] is None
    assert result["fired_any"] is False
    bare = _run(skill, _request(EVALUATE, ("observations", [])))
    assert result["scenarios"] == bare["scenarios"]
    (projection,) = result["projections"]
    assert projection["latest"] == {"value": None, "as_of": "2026-09-01"}
    assert (projection["gap"], projection["status"]) == (None, "not_observed")


def test_observation_of_undeclared_metric_is_unknown_metric(skill):
    result = _run(skill, _fixture("error_unknown_metric.json"))
    detail = "observations[0]: metric 'cash_closing' is not declared by an "
    detail += "indicator rule or a target"
    _assert_exact_error(result, "UNKNOWN_METRIC", detail)


def test_threshold_given_as_json_number_is_rejected(skill):
    params = _request(RULE, ("framework.indicators.0.rule.threshold", 9000))
    detail = "framework.indicators[0].rule.threshold: expected a decimal string"
    _assert_exact_error(_run(skill, params), FW, detail)


def test_two_observations_of_one_metric_on_one_date_are_duplicates(skill):
    duplicates = [_revenue("9800.00", "2026-08-31"), _revenue("9700.00", "2026-08-31")]
    params = _request(RULE, ("observations", duplicates))
    detail = "observations[1]: metric 'revenue' is observed more than once on "
    detail += "2026-08-31; the host must de-duplicate"
    _assert_exact_error(_run(skill, params), "DUPLICATE_OBSERVATION", detail)


def test_yes_no_observation_of_rule_indicator_is_rejected(skill):
    params = _fixture(RULE)
    params["observations"].append(
        {"indicator": "I01", "observed": "yes", "on": "2026-08-20"}
    )
    detail = (
        "observations[1]: indicator 'I01' declares a rule; observe its metric instead"
    )
    _assert_exact_error(_run(skill, params), OBS, detail)


# --------------------------------------------------------------------------
# Rules, derivation and the new output keys
# --------------------------------------------------------------------------


AT_LEAST, AT_MOST = {"op": ">=", "threshold": "9000.00"}, {
    "op": "<=",
    "threshold": "9000.00",
}
RANGE = {"op": "between", "low": "100.00", "high": "200.00"}
TINY, WHOLE = {"op": ">=", "threshold": "0.00000001"}, {"op": ">=", "threshold": "9000"}
NEGATIVE, ZERO = {"op": ">=", "threshold": "-5.50"}, {"op": "<=", "threshold": "0"}
RULE_CASES = {
    "at least, equal": (AT_LEAST, "9000.00", "yes"),
    "at least, one cent above": (AT_LEAST, "9000.01", "yes"),
    "at least, one cent below": (AT_LEAST, "8999.99", "no"),
    "at most, equal": (AT_MOST, "9000.00", "yes"),
    "at most, one cent above": (AT_MOST, "9000.01", "no"),
    "at most, one cent below": (AT_MOST, "8999.99", "yes"),
    "range, at low": (RANGE, "100.00", "yes"),
    "range, at high": (RANGE, "200.00", "yes"),
    "range, inside": (RANGE, "150.00", "yes"),
    "range, one cent below low": (RANGE, "99.99", "no"),
    "range, one cent above high": (RANGE, "200.01", "no"),
    "range of one value": ({"op": "between", "low": "5", "high": "5"}, "5.0", "yes"),
    "negative threshold, above": (NEGATIVE, "-5.49", "yes"),
    "negative threshold, below": (NEGATIVE, "-5.51", "no"),
    "eight fraction digits, equal": (TINY, "0.00000001", "yes"),
    "eight fraction digits, below": (TINY, "0.00000000", "no"),
    "different scales compare exactly": (WHOLE, "9000.00000000", "yes"),
    "negative zero equals zero": (ZERO, "-0.00", "yes"),
}


@pytest.mark.parametrize("case", list(RULE_CASES.values()), ids=list(RULE_CASES))
def test_rule_boundaries(skill, case):
    rule, value, observed = case
    params = _request(
        RULE, ("framework.indicators.0.rule", rule), ("observations.0.value", value)
    )
    result = _run(skill, params)
    entry = dict(indicator="I01", metric="revenue", value=value, as_of="2026-08-31")
    assert result["derived_indicators"] == [dict(entry, observed=observed)]
    twin = _run(skill, _request(EVALUATE, ("observations.0.observed", observed)))
    assert result["scenarios"] == twin["scenarios"]


def test_several_indicators_share_one_metric(skill):
    params = _request(
        RULE,
        ("framework.indicators.1.metric", "revenue"),
        ("framework.indicators.1.rule", {"op": "<=", "threshold": "9500.00"}),
    )
    result = _run(skill, params)
    derived = [(e["indicator"], e["observed"]) for e in result["derived_indicators"]]
    assert derived == [("I01", "yes"), ("I07", "no")]
    twin = _fixture(EVALUATE)
    twin["observations"].append(
        {"indicator": "I07", "observed": "no", "on": "2026-08-20"}
    )
    expected = _run(skill, twin)
    for key in ["scenarios"] + FLAG_KEYS:
        assert result[key] == expected[key]


def test_latest_observation_decides_whatever_the_input_order(skill):
    params = _fixture(TARGET)
    params["observations"].reverse()
    assert _run(skill, params) == _fixture("expected_numeric_target.json")
    later = [_revenue("9800.00", "2026-08-31"), _revenue("8500.00", "2026-09-01")]
    params["observations"] = later + [_revenue("9900.00", "2026-08-01")]
    result = _run(skill, params)
    entry = dict(indicator="I01", metric="revenue", value="8500.00", as_of="2026-09-01")
    assert result["derived_indicators"] == [dict(entry, observed="no")]
    (projection,) = result["projections"]
    assert projection["latest"] == {"value": "8500.00", "as_of": "2026-09-01"}
    assert projection["observed_per_day"] == "-1300.000000"


def test_null_latest_value_is_never_replaced_by_an_earlier_value(skill):
    params = _fixture(NULL_LATEST)
    params["observations"].reverse()
    assert _run(skill, params) == _fixture("expected_numeric_null_latest.json")
    # A null value on an earlier date is skipped when the pace is measured.
    params["observations"] = [
        _revenue("9000.00", "2026-08-01"),
        _revenue(None, "2026-08-15"),
        _revenue("9800.00", "2026-08-31"),
    ]
    assert _run(skill, params) == _fixture("expected_numeric_target.json")


def test_rules_and_targets_on_shared_metrics_keep_their_results(skill):
    """Two rules and a target on one metric, a rule whose metric has no
    observation, and a metric declared by a target only whose latest value is
    null after an earlier one, the observations interleaved out of date order."""
    params = _request(
        TARGET,
        ("framework.indicators.1.metric", "revenue"),
        ("framework.indicators.1.rule", {"op": "<=", "threshold": "9500.00"}),
    )
    rule = dict(metric="cash_closing", rule=RANGE)
    params["framework"]["indicators"].append(
        dict(id="I08", label="cash", strengthens={"C": 0.5}, **rule)
    )
    params["framework"]["targets"].append({"metric": "margin", "value": "0.60"})
    params["observations"] = [
        _revenue("9800.00", "2026-08-31"),
        {"metric": "margin", "value": None, "as_of": "2026-08-30"},
        _revenue("9000.00", "2026-08-01"),
        {"metric": "margin", "value": "0.50", "as_of": "2026-08-10"},
        _revenue("9900.00", "2026-08-15"),
    ]
    result = _run(skill, params)
    assert [tuple(entry.values()) for entry in result["derived_indicators"]] == [
        ("I01", "revenue", "9800.00", "2026-08-31", "yes"),
        ("I07", "revenue", "9800.00", "2026-08-31", "no"),
        ("I08", "cash_closing", None, None, None),
    ]
    fired = [row["fired"] for row in result["scenarios"]]
    assert fired == [["I01", "I07"], ["I01", "I07"], [], []]
    assert [_canonical(entry) for entry in result["projections"]] == [
        '{"days_left":487,"gap":"2200.00","latest":{"as_of":"2026-08-31","value":'
        '"9800.00"},"metric":"revenue","observed_per_day":"-6.250000","on_pace":'
        'false,"required_per_day":"4.517454","status":"computed","target":"12000.00"}',
        '{"days_left":null,"gap":null,"latest":{"as_of":"2026-08-30","value":null},'
        '"metric":"margin","observed_per_day":null,"on_pace":null,'
        '"required_per_day":null,"status":"not_observed","target":"0.60"}',
    ]


@pytest.mark.parametrize("observed", ["yes", "no"])
def test_numeric_request_equals_its_yes_no_twin(skill, observed):
    value = "9800.00" if observed == "yes" else "10.00"
    for exhaustive in (True, False):
        flag = ("framework.exhaustive", exhaustive)
        result = _run(skill, _request(RULE, flag, ("observations.0.value", value)))
        twin = _request(EVALUATE, flag, ("observations.0.observed", observed))
        expected = _run(skill, twin)
        for key in ["scenarios"] + FLAG_KEYS:
            assert result[key] == expected[key]


def test_rule_or_target_adds_both_new_keys(skill):
    result = _run(skill, _fixture(RULE))
    assert (len(result["derived_indicators"]), result["projections"]) == (1, [])
    params = _request(
        EVALUATE, ("framework.targets", [{"metric": "revenue", "value": "12000.00"}])
    )
    params["observations"].append(_revenue("9800.00", "2026-08-31"))
    result = _run(skill, params)
    assert result["derived_indicators"] == []
    assert [entry["status"] for entry in result["projections"]] == ["computed"]
    plain = _fixture("expected_evaluate.json")
    assert {key: result[key] for key in plain} == plain


DERIVED_DATE_CASES = {
    "latest value null": (
        [_revenue("9800.00", "2026-08-31"), _revenue(None, "2026-09-01")],
        "2026-09-01",
    ),
    "no observation": ([], None),
}


@pytest.mark.parametrize(
    "case", list(DERIVED_DATE_CASES.values()), ids=list(DERIVED_DATE_CASES)
)
def test_derived_entry_dates_the_latest_observation(skill, case):
    observations, as_of = case
    (entry,) = _run(skill, _request(RULE, ("observations", observations)))[
        "derived_indicators"
    ]
    assert entry == dict(
        indicator="I01", metric="revenue", value=None, as_of=as_of, observed=None
    )


NULL_FIELDS = dict(days_left=None, required_per_day=None, observed_per_day=None)
NULL_FIELDS["on_pace"] = None


def test_new_keys_stay_when_the_resolution_date_has_passed(skill):
    result = _run(skill, _request(TARGET, ("as_of", "2028-01-15")))
    assert result["insufficient"] is True
    (refusal,) = result["insufficient_data"]
    assert refusal["reason"] == REASON_RESOLUTION_DATE_PASSED
    assert result["fired_any"] is False
    assert [row["id"] for row in result["scenarios"]] == ["A", "B", "C", "D"]
    for row in result["scenarios"]:
        assert (row["model_implied"], row["fired"]) == (None, [])
    assert [row["observed"] for row in result["derived_indicators"]] == ["yes"]
    latest = {"value": "9800.00", "as_of": "2026-08-31"}
    assert result["projections"] == [
        dict(metric="revenue", target="12000.00", latest=latest, gap="2200.00")
        | dict(status="resolution_date_passed", **NULL_FIELDS)
    ]


def test_calibrate_validates_numeric_observations_and_adds_no_keys(
    skill, calibrate_params
):
    numeric = _fixture(TARGET)
    params = dict(calibrate_params, framework=numeric["framework"])
    params["observations"] = numeric["observations"]
    assert _run(skill, params) == _fixture("expected_calibrate.json")
    detail = "observations[0].value: expected a decimal string or null"
    _assert_exact_error(
        _run(skill, _edit(params, "observations.0.value", 9)), OBS, detail
    )
    _edit(params, "observations.0.value", "9000.00")
    _edit(params, "observations.0.metric", "cash_closing")
    _assert_error(_run(skill, params), "UNKNOWN_METRIC")


# --------------------------------------------------------------------------
# Targets and the required pace
# --------------------------------------------------------------------------


def _projection(skill, target, observations, as_of="2026-09-02"):
    params = _request(TARGET, ("as_of", as_of))
    params["framework"]["targets"] = [{"metric": "revenue", "value": target}]
    params["observations"] = [_revenue(value, day) for value, day in observations]
    result = _run(skill, params)
    (projection,) = result["projections"]
    assert (projection["metric"], projection["target"]) == ("revenue", target)
    return projection


TWO = (("9000.00", "2026-08-01"), ("9800.00", "2026-08-31"))
ONE = (("9800.00", "2026-08-31"),)
ON_R = (("9000.00", "2026-08-01"), ("9800.00", "2027-12-31"))
NULL_LAST = (("9800.00", "2026-08-31"), (None, "2026-09-01"))
FALLING = (("1000.00", "2026-08-01"), ("800.00", "2026-08-31"))
EIGHT = (("99.00000000", "2026-08-01"), ("99.50000000", "2026-08-31"))
THREE_DAYS = (("100.00000010", "2027-12-25"), ("101.00000000", "2027-12-28"))
SLOW_FALL = (("810.00", "2026-08-01"), ("800.00", "2026-08-31"))
SLOW_RISE = (("9790.00", "2026-08-01"), ("9800.00", "2026-08-31"))

# Row: target, observations, gap, days left, required, observed, on pace.
PACE_CASES = {
    "two fraction digits": (
        "12000.00",
        TWO,
        "2200.00",
        487,
        "4.517454",
        "26.666667",
        True,
    ),
    "whole-number target": ("12000", TWO, "2200.00", 487, "4.5175", "26.6667", True),
    "eight fraction digits": (
        "100.00000001",
        EIGHT,
        "0.50000001",
        487,
        "0.001026694066",
        "0.016666666667",
        True,
    ),
    "target below the latest value": (
        "500.00",
        FALLING,
        "-300.00",
        487,
        "-0.616016",
        "-6.666667",
        True,
    ),
}
ON_PACE_CASES = {
    "target reached, one observation": (
        "9800.00",
        ONE,
        "0.00",
        487,
        "0.000000",
        None,
        None,
    ),
    "target reached, with an earlier value": (
        "9800.00",
        TWO,
        "0.00",
        487,
        "0.000000",
        "26.666667",
        True,
    ),
    "one observation": ("12000.00", ONE, "2200.00", 487, "4.517454", None, None),
    "rates equal after rounding only": (
        "102.00",
        THREE_DAYS,
        "1.00000000",
        3,
        "0.333333",
        "0.333333",
        True,
    ),
    "falling toward a lower target": PACE_CASES["target below the latest value"],
    "falling too slowly toward a lower target": (
        "500.00",
        SLOW_FALL,
        "-300.00",
        487,
        "-0.616016",
        "-0.333333",
        False,
    ),
    "rising too slowly toward a higher target": (
        "12000.00",
        SLOW_RISE,
        "2200.00",
        487,
        "4.517454",
        "0.333333",
        False,
    ),
}


def _assert_pace(skill, case):
    target, observations, gap, days_left, required, observed, on_pace = case
    projection = _projection(skill, target, observations)
    latest = dict(zip(("value", "as_of"), observations[-1]))
    assert projection == dict(
        metric="revenue", target=target, latest=latest, gap=gap, status="computed"
    ) | dict(
        days_left=days_left,
        required_per_day=required,
        observed_per_day=observed,
        on_pace=on_pace,
    )


@pytest.mark.parametrize("case", list(PACE_CASES.values()), ids=list(PACE_CASES))
def test_projection_formulas_and_quantization(skill, case):
    _assert_pace(skill, case)


@pytest.mark.parametrize("case", list(ON_PACE_CASES.values()), ids=list(ON_PACE_CASES))
def test_on_pace(skill, case):
    _assert_pace(skill, case)


PASSED, NOT_OBSERVED = "resolution_date_passed", "not_observed"
LATEST_AUG = {"value": "9800.00", "as_of": "2026-08-31"}
LATEST_ON_R = {"value": "9800.00", "as_of": "2027-12-31"}
LATEST_NULL = {"value": None, "as_of": "2026-09-01"}
AFTER_R = "2028-01-15"
# Row: as_of, observations, status, latest, gap.
STATUS_CASES = {
    "resolution date passed, latest value before it": (
        AFTER_R,
        TWO,
        PASSED,
        LATEST_AUG,
        "2200.00",
    ),
    "latest value dated on the resolution date": (
        "2026-09-02",
        ON_R,
        PASSED,
        LATEST_ON_R,
        "2200.00",
    ),
    "resolution date passed, nothing observed": (AFTER_R, (), NOT_OBSERVED, None, None),
    "resolution date passed, latest value null": (
        AFTER_R,
        NULL_LAST,
        NOT_OBSERVED,
        LATEST_NULL,
        None,
    ),
    "nothing observed": ("2026-09-02", (), NOT_OBSERVED, None, None),
    "evaluated on the resolution date": (
        "2027-12-31",
        ON_R,
        PASSED,
        LATEST_ON_R,
        "2200.00",
    ),
    "computed": ("2026-09-02", TWO, "computed", LATEST_AUG, "2200.00"),
}


@pytest.mark.parametrize("case", list(STATUS_CASES.values()), ids=list(STATUS_CASES))
def test_projection_status_order(skill, case):
    as_of, observations, status, latest, gap = case
    projection = _projection(skill, "12000.00", observations, as_of=as_of)
    assert (projection["status"], projection["latest"], projection["gap"]) == (
        status,
        latest,
        gap,
    )


def test_projection_fields_are_null_unless_computed(skill):
    seen = set()
    for as_of, observations, status, _, _ in STATUS_CASES.values():
        projection = _projection(skill, "12000.00", observations, as_of=as_of)
        seen.add(projection["status"])
        fields = {key: projection[key] for key in NULL_FIELDS}
        if status == "computed":
            assert fields["days_left"] > 0
            assert isinstance(fields["required_per_day"], str)
        else:
            assert fields == NULL_FIELDS, status
            assert (projection["gap"] is None) is (status == NOT_OBSERVED)
    assert seen == {"computed", NOT_OBSERVED, PASSED}


def test_negative_zero_is_written_without_sign_and_inputs_are_echoed(skill):
    projection = _projection(
        skill, "-0.00", (("1.00", "2026-08-01"), ("0.00", "2026-08-31"))
    )
    assert projection["latest"] == {"value": "0.00", "as_of": "2026-08-31"}
    assert (projection["gap"], projection["required_per_day"]) == ("0.00", "0.000000")
    assert (projection["observed_per_day"], projection["on_pace"]) == (
        "-0.033333",
        True,
    )
    projection = _projection(
        skill, "1.00", (("0.00", "2026-08-01"), ("-0.00", "2026-08-31"))
    )
    assert projection["latest"] == {"value": "-0.00", "as_of": "2026-08-31"}
    assert (projection["gap"], projection["required_per_day"]) == ("1.00", "0.002053")
    assert (projection["observed_per_day"], projection["on_pace"]) == (
        "0.000000",
        False,
    )
    result = _run(skill, _request(RULE, ("observations.0.value", "-0.00")))
    assert [row["value"] for row in result["derived_indicators"]] == ["-0.00"]


def test_target_label_is_echoed(skill):
    label = "Revenue goal for next year"
    result = _run(skill, _request(TARGET, ("framework.targets.0.label", label)))
    (projection,) = result["projections"]
    assert list(projection)[:3] == ["metric", "target", "label"]
    assert projection["label"] == label


# --------------------------------------------------------------------------
# Errors of the new fields, in the documented order
# --------------------------------------------------------------------------


PATTERN = "does not match ^[a-z][a-z0-9_]{0,63}$"
DECIMAL = "expected a decimal string"
LABEL = "expected 1 to 120 characters"
MISSING = "missing required property"
TOGETHER = ": metric and rule must be given together"
TWICE = "duplicate target for metric 'revenue'"
FIFTY_ONE = [{"metric": f"m{n}", "value": "1"} for n in range(51)]
TWO_TARGETS = [{"metric": "revenue", "value": "1"}, {"metric": "revenue", "value": "2"}]
NO_LOW = {"op": "between", "high": "10"}
NUMBER_LOW = {"op": "between", "low": 1, "high": "10"}
REVERSED = {"op": "between", "low": "10.00", "high": "9.99"}
I, D = "indicators.0.", "indicators[0]"
# Row: path under framework, value, detail after "framework".
FRAMEWORK_CASES = {
    "metric without rule": (I + "rule", DROP, D + TOGETHER),
    "rule without metric": (I + "metric", DROP, D + TOGETHER),
    "metric not a string": (I + "metric", 7, D + ".metric: expected a string"),
    "metric upper case": (I + "metric", "Revenue", D + ".metric: " + PATTERN),
    "metric too long": (I + "metric", "m" * 65, D + ".metric: " + PATTERN),
    "rule not an object": (I + "rule", ">= 9000.00", D + ".rule: expected an object"),
    "rule without op": (I + "rule.op", DROP, D + f".rule: {MISSING} 'op'"),
    "unknown op": (I + "rule.op", ">", D + ".rule.op: expected one of >=, <=, between"),
    "extra rule key": (I + "rule.low", "1", D + ".rule: unexpected property 'low'"),
    "missing threshold": (
        I + "rule.threshold",
        DROP,
        D + f".rule: {MISSING} 'threshold'",
    ),
    "threshold null": (I + "rule.threshold", None, D + ".rule.threshold: " + DECIMAL),
    "threshold grammar": (
        I + "rule.threshold",
        "9,000.00",
        D + ".rule.threshold: " + DECIMAL,
    ),
    "range without low": (I + "rule", NO_LOW, D + f".rule: {MISSING} 'low'"),
    "range bound a number": (I + "rule", NUMBER_LOW, D + ".rule.low: " + DECIMAL),
    "range low above high": (I + "rule", REVERSED, D + ".rule: expected low <= high"),
    "targets not an array": ("targets", {}, "targets: expected an array"),
    "more than 50 targets": (
        "targets",
        FIFTY_ONE,
        "targets: expected at most 50 targets",
    ),
    "target not an object": ("targets.0", "revenue", "targets[0]: expected an object"),
    "target without value": ("targets.0.value", DROP, f"targets[0]: {MISSING} 'value'"),
    "target extra key": (
        "targets.0.unit",
        "EUR",
        "targets[0]: unexpected property 'unit'",
    ),
    "target metric pattern": (
        "targets.0.metric",
        "Cash",
        "targets[0].metric: " + PATTERN,
    ),
    "target value a number": ("targets.0.value", 12000, "targets[0].value: " + DECIMAL),
    "label not a string": ("targets.0.label", 5, "targets[0].label: expected a string"),
    "label empty": ("targets.0.label", "", "targets[0].label: " + LABEL),
    "label too long": ("targets.0.label", "x" * 121, "targets[0].label: " + LABEL),
    "two targets for one metric": (
        "targets",
        TWO_TARGETS,
        "targets[1].metric: " + TWICE,
    ),
}


@pytest.mark.parametrize(
    "case", list(FRAMEWORK_CASES.values()), ids=list(FRAMEWORK_CASES)
)
def test_malformed_rule_or_target_is_framework_schema_error(skill, case):
    path, value, detail = case
    params = _request(TARGET, ("framework." + path, value))
    _assert_exact_error(_run(skill, params), FW, "framework." + detail)


def test_framework_limits_accept_their_bounds(skill):
    targets = [{"metric": f"m{n}", "value": "1"} for n in range(49)]
    targets.append({"metric": "revenue", "value": "12000.00", "label": "x" * 120})
    params = _request(
        TARGET,
        ("framework.indicators.0.metric", "m" * 64),
        ("framework.indicators.0.rule", {"op": "between", "low": "-0", "high": "0"}),
        ("framework.targets", targets),
    )
    result = _run(skill, params)
    assert len(result["projections"]) == 50
    assert result["projections"][-1]["label"] == "x" * 120
    _edit(
        params, "framework.targets", [{"metric": "revenue", "value": "1", "label": "x"}]
    )
    assert _run(skill, params)["status"] == "completed"


DECIMALS_ACCEPTED = {
    "zero": "0",
    "negative zero": "-0",
    "whole number": "7",
    "negative with a fraction": "-7.5",
    "eighteen integer digits": "123456789012345678",
    "eight fraction digits": "0.12345678",
    "largest magnitude": "-999999999999999999.99999999",
}
DECIMALS_REJECTED = {
    "empty": "",
    "plus sign": "+1",
    "leading zero": "01",
    "negative leading zero": "-01",
    "trailing point": "1.",
    "leading point": ".5",
    "nine fraction digits": "1.123456789",
    "nineteen integer digits": "1234567890123456789",
    "exponent": "1e3",
    "group separator": "1,000",
    "leading space": " 1",
    "trailing space": "1 ",
    "trailing line feed": "1\n",
    "sign only": "-",
    "not a number": "NaN",
    "arabic-indic digit": "\u0661",
    "full-width digit": "\uff19",
}


@pytest.mark.parametrize(
    "value", list(DECIMALS_ACCEPTED.values()), ids=list(DECIMALS_ACCEPTED)
)
def test_decimal_strings_in_the_grammar_are_accepted(skill, value):
    params = _request(
        TARGET,
        ("framework.indicators.0.rule.threshold", value),
        ("framework.targets.0.value", value),
        ("observations.1.value", value),
    )
    result = _run(skill, params)
    (entry,) = result["derived_indicators"]
    assert (entry["value"], entry["observed"]) == (value, "yes")
    assert [row["target"] for row in result["projections"]] == [value]


@pytest.mark.parametrize(
    "value", list(DECIMALS_REJECTED.values()), ids=list(DECIMALS_REJECTED)
)
def test_decimal_strings_outside_the_grammar_are_rejected(skill, value):
    params = _request(RULE, ("framework.indicators.0.rule.threshold", value))
    detail = "framework.indicators[0].rule.threshold: " + DECIMAL
    _assert_exact_error(_run(skill, params), FW, detail)
    params = _request(RULE, ("observations.0.value", value))
    detail = "observations[0].value: expected a decimal string or null"
    _assert_exact_error(_run(skill, params), OBS, detail)


OR_NULL = "expected a decimal string or null"
# Row: path under observations.0, value, detail after "observations[0]".
OBSERVATION_CASES = {
    "missing value": ("value", DROP, f": {MISSING} 'value'"),
    "missing date": ("as_of", DROP, f": {MISSING} 'as_of'"),
    "unexpected key": ("unit", "EUR", ": unexpected property 'unit'"),
    "both metric and indicator": (
        "indicator",
        "I01",
        ": unexpected property 'indicator'",
    ),
    "metric not a string": ("metric", 5, ".metric: expected a string"),
    "metric pattern": ("metric", "Revenue", ".metric: " + PATTERN),
    "metric with a non-ASCII letter": ("metric", "revenu\u00e9", ".metric: " + PATTERN),
    "value a JSON number": ("value", 9800, ".value: " + OR_NULL),
    "value grammar": ("value", "9800.000000001", ".value: " + OR_NULL),
    "date not a calendar date": ("as_of", "2026-08-32", ".as_of: " + CALENDAR),
    "date in another form": ("as_of", "31/08/2026", ".as_of: " + ISO),
    "source not a string": ("source", 3, ".source: expected a string"),
}


@pytest.mark.parametrize(
    "case", list(OBSERVATION_CASES.values()), ids=list(OBSERVATION_CASES)
)
def test_malformed_numeric_observation_is_observations_schema_error(skill, case):
    path, value, detail = case
    params = _request(RULE, ("observations.0." + path, value))
    _assert_exact_error(_run(skill, params), OBS, "observations[0]" + detail)


def test_numeric_observation_accepts_a_source(skill):
    params = _request(RULE, ("observations.0.source", "close of August"))
    assert _run(skill, params) == _fixture("expected_numeric_indicator.json")


@pytest.mark.parametrize(
    "as_of, code, detail",
    [
        pytest.param(
            "2026-07-18",
            "OBSERVATION_PREDATES_MARKS",
            "observations[0].as_of: 2026-07-18 is not after marks.marked_on 2026-07-18",
            id="not after the marks",
        ),
        pytest.param(
            "2028-01-01",
            "OBSERVATION_AFTER_RESOLUTION",
            "observations[0].as_of: 2028-01-01 is after framework.resolution_date "
            "2027-12-31",
            id="after the resolution date",
        ),
    ],
)
def test_numeric_observation_dates_follow_the_observation_date_rules(
    skill, as_of, code, detail
):
    params = _request(RULE, ("observations.0.as_of", as_of))
    _assert_exact_error(_run(skill, params), code, detail)


def _yes_no(indicator, on="2026-08-20"):
    return {"indicator": indicator, "observed": "yes", "on": on}


OP = "framework.indicators.0.rule.op"
REV, BAD_REV = _revenue("9800.00", "2026-08-31"), _revenue(9800, "2026-08-31")
EARLY_REV, LATE_REV = _revenue("9000.00", "2026-07-01"), _revenue("1.00", "2028-01-01")
CASH = {"metric": "cash_closing", "value": "1.00", "as_of": "2026-08-31"}
UNDECLARED = "observations[1]: indicator 'I99' is not declared in framework.indicators"
RULE_INDICATOR = ": indicator 'I01' declares a rule; observe its metric instead"
NOT_DECLARED = (
    ": metric 'cash_closing' is not declared by an indicator rule or a target"
)
ONCE = ": metric 'revenue' is observed more than once on 2026-08-31; the host must "
ONCE += "de-duplicate"
AFTER = ".as_of: 2028-01-01 is after framework.resolution_date 2027-12-31"
# Row: changes, code, detail. Each request breaks two adjacent steps; the earlier
# step's code wins.
ORDER_CASES = {
    "date before rule": (
        [("as_of", "not-a-date"), (OP, ">")],
        "INVALID_AS_OF",
        "as_of: " + ISO,
    ),
    "rule before scenario ids": (
        [(OP, ">"), ("framework.indicators.1.strengthens.Z", 1.0)],
        FW,
        "framework.indicators[0].rule.op: expected one of >=, <=, between",
    ),
    "marks before observation shape": (
        [("marks.values.A", 0.0005), ("observations", [BAD_REV])],
        "MARK_OUT_OF_RANGE",
        "marks.values.A: 0.0005 is outside [0.001, 0.999]",
    ),
    "observation shape before indicator ids": (
        [("observations", [_yes_no("I99"), BAD_REV])],
        OBS,
        "observations[1].value: " + OR_NULL,
    ),
    "rule indicator before indicator ids": (
        [("observations", [_yes_no("I99"), _yes_no("I01")])],
        OBS,
        "observations[1]" + RULE_INDICATOR,
    ),
    "indicator ids before metrics": (
        [("observations", [CASH, _yes_no("I99")])],
        "UNKNOWN_INDICATOR_ID",
        UNDECLARED,
    ),
    "metrics before duplicates": (
        [("observations", [REV, REV, CASH])],
        "UNKNOWN_METRIC",
        "observations[2]" + NOT_DECLARED,
    ),
    "duplicates before dates": (
        [("observations", [EARLY_REV, REV, REV])],
        "DUPLICATE_OBSERVATION",
        "observations[2]" + ONCE,
    ),
    "dates before outcome": (
        [("observations", [LATE_REV]), ("outcome", "B")],
        "OBSERVATION_AFTER_RESOLUTION",
        "observations[0]" + AFTER,
    ),
}
# Within one step, the elements are checked in order and each element in full.
ELEMENT_ORDER_CASES = {
    "rule indicator first": (
        [("observations", [_yes_no("I01"), BAD_REV])],
        OBS,
        "observations[0]" + RULE_INDICATOR,
    ),
    "malformed value first": (
        [("observations", [BAD_REV, _yes_no("I01")])],
        OBS,
        "observations[0].value: " + OR_NULL,
    ),
    "first duplicate reached": (
        [("observations", [_yes_no("I07"), REV, _yes_no("I07", "2026-08-21"), REV])],
        "DUPLICATE_OBSERVATION",
        "observations[2]: indicator 'I07' is observed more than once; the host must "
        "de-duplicate",
    ),
    "both date bounds per element": (
        [("observations", [LATE_REV, _yes_no("I07", "2026-07-01")])],
        "OBSERVATION_AFTER_RESOLUTION",
        "observations[0]" + AFTER,
    ),
}


@pytest.mark.parametrize("case", list(ORDER_CASES.values()), ids=list(ORDER_CASES))
def test_new_checks_keep_the_check_order(skill, case):
    changes, code, detail = case
    _assert_exact_error(_run(skill, _request(TARGET, *changes)), code, detail)


@pytest.mark.parametrize(
    "case", list(ELEMENT_ORDER_CASES.values()), ids=list(ELEMENT_ORDER_CASES)
)
def test_each_check_runs_over_the_elements_in_order(skill, case):
    changes, code, detail = case
    _assert_exact_error(_run(skill, _request(TARGET, *changes)), code, detail)


# Row: fixture, path, code, detail after the path.
BOOLEAN_CASES = {
    "schema version": (
        EVALUATE,
        "framework.schema_version",
        FW,
        "expected the constant 1",
    ),
    "indicator weight": (
        EVALUATE,
        "framework.indicators.0.strengthens.A",
        FW,
        "expected a number",
    ),
    "mark value": (EVALUATE, "marks.values.A", MARKS, "expected a number"),
    "re-mark interval": (
        EVALUATE,
        "marks.remark_every_days",
        MARKS,
        "expected an integer >= 1",
    ),
    "rule threshold": (TARGET, "framework.indicators.0.rule.threshold", FW, DECIMAL),
    "observed value": (TARGET, "observations.0.value", OBS, OR_NULL),
    "target value": (TARGET, "framework.targets.0.value", FW, DECIMAL),
}


@pytest.mark.parametrize("case", list(BOOLEAN_CASES.values()), ids=list(BOOLEAN_CASES))
def test_booleans_are_rejected_where_numbers_or_decimal_strings_are_expected(
    skill, case
):
    name, path, code, message = case
    params = _request(name, (path, True))
    _assert_exact_error(_run(skill, params), code, f"{_where(path)}: {message}")


def test_schema_version_written_as_one_point_zero_is_accepted(skill):
    params = _request(EVALUATE, ("framework.schema_version", 1.0))
    assert _run(skill, params) == _fixture("expected_evaluate.json")


# --------------------------------------------------------------------------
# Schemas
# --------------------------------------------------------------------------


def test_output_schema_lists_every_error_code():
    schema = _load_json(SCHEMAS_DIR, "output.schema.json")
    codes = schema["oneOf"][1]["properties"]["error"]["properties"]["code"]["enum"]
    assert len(codes) == len(set(codes)) == 15
    assert set(codes) == set(ERROR_REGISTRY)


def test_every_output_conforms_to_the_output_schema(skill):
    names = sorted(os.listdir(FIXTURES_DIR))
    outputs = [_fixture(n) for n in names if re.match("expected_[a-z_]+.json$", n)]
    outputs = [output for output in outputs if isinstance(output, dict)]
    assert len(outputs) == 6
    outputs += [json.loads(case["output"]) for case in REGRESSION["cases"]]
    for case in REGRESSION["changed"]:
        outputs += [json.loads(case["output_before"]), json.loads(case["output_after"])]
    for name in PARAMS_FIXTURES + [ERROR_FIXTURES["UNKNOWN_METRIC"]]:
        outputs.append(skill.execute(_fixture(name)))
    assert len(outputs) == 6 + 27 + 2 + 7
    validator = _validator("output.schema.json")
    for output in outputs:
        validator.validate(output)


def test_new_inputs_conform_to_the_input_schemas():
    framework_schema = _validator("framework.schema.json")
    observations_schema = _validator("observations.schema.json")
    for name in PARAMS_FIXTURES:
        params = _fixture(name)
        framework_schema.validate(params["framework"])
        observations_schema.validate(params.get("observations") or [])
    for path, value in (("indicators.0.rule.threshold", 9000), ("targets.0.value", 1)):
        params = _request(TARGET, ("framework." + path, value))
        assert not framework_schema.is_valid(params["framework"]), path
    params = _request(TARGET, ("observations.0.value", 9000))
    assert not observations_schema.is_valid(params["observations"])
    _edit(params, "observations.0.value", None)
    assert observations_schema.is_valid(params["observations"])


# Values that an input schema accepts and the skill rejects: a pattern ending in "$"
# also matches before a final line feed, a JSON number with a fraction or an
# exponent is not an integer for the skill, and a validator without a format
# checker does not check the date format, which admits days that do not exist.
THRESHOLD = "framework.indicators.0.rule.threshold"
SCHEMA_WIDER = {
    "threshold_with_a_final_line_feed": (RULE, THRESHOLD, "1\n", FW),
    "metric_with_a_final_line_feed": (RULE, "framework.indicators.0.metric", "a\n", FW),
    "target_metric_line_feed": (TARGET, "framework.targets.0.metric", "revenue\n", FW),
    "target_value_line_feed": (TARGET, "framework.targets.0.value", "12000.00\n", FW),
    "observed_metric_line_feed": (TARGET, "observations.0.metric", "revenue\n", OBS),
    "observed_value_line_feed": (TARGET, "observations.0.value", "9000.00\n", OBS),
    "remark_every_days_90.0": (EVALUATE, "marks.remark_every_days", 90.0, MARKS),
    "remark_every_days_9e1": (
        EVALUATE,
        "marks.remark_every_days",
        json.loads("9e1"),
        MARKS,
    ),
}
SCHEMA_DATES = {
    "resolution_date": (EVALUATE, "framework.resolution_date", FW),
    "marks_date": (EVALUATE, "marks.marked_on", MARKS),
    "yes_or_no_date": (EVALUATE, "observations.0.on", OBS),
    "numeric_date": (RULE, "observations.0.as_of", OBS),
    "outcome_date": (
        "example_calibrate_params.json",
        "outcome.resolved_on",
        "INVALID_OUTCOME_SCHEMA",
    ),
}
for field, (name, path, code) in SCHEMA_DATES.items():
    SCHEMA_WIDER[f"{field}_2026-02-30"] = (name, path, "2026-02-30", code)
    SCHEMA_WIDER[f"{field}_with_a_final_line_feed"] = (name, path, LINE_FEED, code)


@pytest.mark.parametrize("case", sorted(SCHEMA_WIDER))
def test_input_schema_accepts_values_that_the_skill_rejects(skill, case):
    name, path, value, code = SCHEMA_WIDER[case]
    params = _request(name, (path, value))
    part = path.split(".")[0]
    schema = _load_json(SCHEMAS_DIR, f"{part}.schema.json")
    jsonschema.Draft202012Validator(schema).validate(params[part])
    _assert_error(_run(skill, params), code)


# With a rule or a target declared, observations given and not null must be an
# array; a framework without them keeps the earlier reading of an empty value.
@pytest.mark.parametrize(
    "value", [{}, 0, "", False], ids=["object", "0", "''", "false"]
)
def test_a_falsy_observations_value_is_rejected_with_rules_or_targets(skill, value):
    result = _run(skill, _request(TARGET, ("observations", value)))
    _assert_error(result, OBS)
    assert result["error"]["detail"] == "observations: expected an array"


@pytest.mark.parametrize("value", [[], None, DROP], ids=["empty", "null", "omitted"])
def test_no_observations_complete_with_rules_or_targets(skill, value):
    result = _run(skill, _request(TARGET, ("observations", value)))
    assert [row["status"] for row in result["projections"]] == ["not_observed"]


def test_an_empty_object_reads_as_no_observations_without_rules_or_targets(skill):
    empty = _run(skill, _request(EVALUATE, ("observations", {})))
    assert empty == _run(skill, _request(EVALUATE, ("observations", [])))


# A framework that carries a key added after the earlier release is checked before
# a missing marks input; any other framework keeps the earlier precedence.
MARKS_MISSING = "marks: required input is missing"


def test_a_malformed_new_framework_field_wins_over_missing_marks(skill):
    result = _run(skill, _request(TARGET, ("marks", DROP), (THRESHOLD, 9000)))
    _assert_error(result, FW)
    detail = "framework.indicators[0].rule.threshold: expected a decimal string"
    assert result["error"]["detail"] == detail


@pytest.mark.parametrize(
    "name,changes",
    [
        (
            TARGET,
            (
                ("framework.indicators.0.metric", DROP),
                ("framework.indicators.0.rule", DROP),
            ),
        ),
        (EVALUATE, (("framework.scenarios", DROP),)),
        (EVALUATE, (("framework.indicators", "x"),)),
        (RULE, (("framework.indicators.1", "x"), ("framework.scenarios", DROP))),
    ],
    ids=[
        "targets_only",
        "no_scenarios",
        "indicators_a_string",
        "an_indicator_a_string",
    ],
)
def test_missing_marks_keep_the_earlier_error(skill, name, changes):
    result = _run(skill, _request(name, ("marks", DROP), *changes))
    _assert_error(result, MARKS)
    assert result["error"]["detail"] == MARKS_MISSING


# --------------------------------------------------------------------------
# The source: new code is decimal or integer arithmetic, dates and text ASCII
# --------------------------------------------------------------------------


# The earlier update and score keep their binary floating point unchanged.
KEPT_FLOAT_FUNCTIONS = tuple(
    "_is_number _validate_marks _logit _sigmoid _round _brier _model_implied".split()
)
KEPT_FLOAT_CONSTANTS = ("_MARK_MIN", "_MARK_MAX", "_SUM_TOLERANCE")
# The functions and constants that the numeric fields add or change.
NEW_OR_CHANGED = tuple("""
    _check_decimal _check_metric _validate_rule _validate_targets
    _validate_numeric_observation _check_declared_metrics _metric_series
    _derive_indicators _project_target _projections _fraction_digits _rate_quantum
    _render_decimal _validate_framework _validate_observations _evaluate _calibrate
    BusinessDiagnosticSkill _CTX _METRIC_RE _DECIMAL_RE
    """.split())
MATH_USES = {("_logit", "log"), ("_sigmoid", "exp")}
THREAD_CONTEXT = set(
    "getcontext setcontext localcontext DefaultContext BasicContext ExtendedContext".split()
)
RE_CALLS = set("compile match fullmatch search sub subn split findall finditer".split())
UNICODE_METHODS = set(
    "lower upper casefold title swapcase capitalize isdigit isnumeric isalpha isalnum "
    "isspace splitlines".split()
)


def _top_level(tree):
    names = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            names[node.name] = node
        for target in getattr(node, "targets", [getattr(node, "target", None)]):
            if isinstance(target, ast.Name):
                names[target.id] = node
    return names


def _is_re(node, attr):
    return (
        isinstance(node, ast.Attribute)
        and node.attr == attr
        and isinstance(node.value, ast.Name)
        and node.value.id == "re"
    )


def _source_problems(source):
    """Every use in source that the rules for new code forbid."""
    tree = ast.parse(source)
    names, owner, exempt, math_uses, found = _top_level(tree), {}, set(), set(), []
    for name, top in names.items():
        for node in ast.walk(top):
            owner[node] = name
            if name in KEPT_FLOAT_FUNCTIONS + KEPT_FLOAT_CONSTANTS:
                exempt.add(node)
    for node in ast.walk(tree):
        where = owner.get(node, "<module>")
        name = getattr(node, "id", None)
        attr = getattr(node, "attr", None)
        if node not in exempt and name in ("float", "math"):
            found.append(f"{where}: name {name}")
        if node not in exempt and isinstance(getattr(node, "value", None), float):
            found.append(f"{where}: float constant")
        if isinstance(node, ast.Attribute) and getattr(node.value, "id", "") == "math":
            math_uses.add((where, attr))
        if THREAD_CONTEXT & {name, attr, getattr(node, "name", None)}:
            found.append(f"{where}: thread context")
        if attr == "fromisoformat" and getattr(node.value, "id", "") != "date":
            found.append(f"{where}: fromisoformat not on date")
        if attr == "strptime" or name == "datetime":
            found.append(f"{where}: other date parse")
        if attr in UNICODE_METHODS or "unicodedata" in (
            name,
            getattr(node, "name", ""),
        ):
            found.append(f"{where}: Unicode rule {attr or name}")
        if not isinstance(node, ast.Call):
            continue
        func, flags = node.func, node.args[1:] + [k.value for k in node.keywords]
        if getattr(func, "id", None) == "date":
            found.append(f"{where}: date built from parts")
        if any(_is_re(func, call) for call in RE_CALLS) and not any(
            _is_re(part, "ASCII") for flag in flags for part in ast.walk(flag)
        ):
            found.append(f"{where}: re.{func.attr} without re.ASCII")
        strips = {"split", "strip", "lstrip", "rstrip"}
        if getattr(func, "attr", None) in strips and not node.args + node.keywords:
            found.append(f"{where}: {func.attr}() without an argument")
    found += [f"{where}: math.{attr}" for where, attr in math_uses - MATH_USES]
    return found


SOURCE_CONTROLS = {
    "float name": "def _new(text):\n    return float(text)\n",
    "float constant": "def _new():\n    return 0.5\n",
    "math": "import math\n\n\ndef _new(x):\n    return math.floor(x)\n",
    "thread context": "from decimal import getcontext\n",
    "thread context attribute": "import decimal\n\nC = decimal.localcontext()\n",
    "other date parse": "def _new(text):\n    return datetime.fromisoformat(text)\n",
    "date from parts": "def _new(text):\n    return date(int(text[:4]), 1, 1)\n",
    "pattern without ASCII": "import re\n\n_P = re.compile(r'[a-z]+')\n",
    "strip without argument": "def _new(text):\n    return text.strip()\n",
    "Unicode case rule": "def _new(text):\n    return text.lower()\n",
    "unicodedata": "import unicodedata\n",
}


def test_new_functions_use_no_float_and_no_math():
    with open(os.path.join(BUNDLE_DIR, "skill.py"), "r", encoding="utf-8") as handle:
        source = handle.read()
    names = _top_level(ast.parse(source))
    for name in KEPT_FLOAT_FUNCTIONS + KEPT_FLOAT_CONSTANTS + NEW_OR_CHANGED:
        assert name in names, name
    assert _source_problems(source) == []
    for label, snippet in SOURCE_CONTROLS.items():
        assert _source_problems(snippet), label
