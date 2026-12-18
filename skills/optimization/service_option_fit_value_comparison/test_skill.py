"""Tests for the service option fit and value comparison."""

import ast
import copy
import decimal
import json
import os
import re
import subprocess
import sys
from datetime import date
from functools import lru_cache
from pathlib import Path

import jsonschema
import pytest
import yaml

from . import skill
from .skill import MANIFEST, PARAMETERS, ServiceOptionFitValueComparisonSkill

BUNDLE = Path(__file__).parent
FIXTURES = Path(__file__).parent / "fixtures"
SKILL = ServiceOptionFitValueComparisonSkill()
CASES = (
    (
        "default_weights_best_eligible_params.json",
        "expected_default_weights_best_eligible.json",
    ),
    (
        "supplied_weights_tie_broken_by_fit_params.json",
        "expected_supplied_weights_tie_broken_by_fit.json",
    ),
    ("all_options_below_margin_params.json", "expected_all_options_below_margin.json"),
    ("single_option_params.json", "expected_single_option.json"),
    ("zero_price_params.json", "expected_zero_price.json"),
    ("repeated_option_id_params.json", "expected_repeated_option_id.json"),
    (
        "requirement_with_uncatalogued_feature_params.json",
        "expected_requirement_with_uncatalogued_feature.json",
    ),
    (
        "option_with_uncatalogued_feature_params.json",
        "expected_option_with_uncatalogued_feature.json",
    ),
    (
        "options_in_two_currencies_params.json",
        "expected_options_in_two_currencies.json",
    ),
    (
        "weights_not_summing_to_one_params.json",
        "expected_weights_not_summing_to_one.json",
    ),
    (
        "currency_mix_and_bad_weights_params.json",
        "expected_currency_mix_and_bad_weights.json",
    ),
)
FIRST_REQUEST = "default_weights_best_eligible_params.json"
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


def test_default_weights_suggest_best_option_above_margin():
    request = load_fixture("default_weights_best_eligible_params.json")
    expected = load_fixture("expected_default_weights_best_eligible.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_supplied_weights_tie_on_overall_broken_by_fit():
    request = load_fixture("supplied_weights_tie_broken_by_fit_params.json")
    expected = load_fixture("expected_supplied_weights_tie_broken_by_fit.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_all_options_below_margin_give_no_suggestion():
    request = load_fixture("all_options_below_margin_params.json")
    expected = load_fixture("expected_all_options_below_margin.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_single_option_is_invalid_request():
    request = load_fixture("single_option_params.json")
    expected = load_fixture("expected_single_option.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_zero_price_is_invalid_amount():
    request = load_fixture("zero_price_params.json")
    expected = load_fixture("expected_zero_price.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_repeated_option_id_is_duplicate_identifier():
    request = load_fixture("repeated_option_id_params.json")
    expected = load_fixture("expected_repeated_option_id.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_requirement_with_uncatalogued_feature_is_unmappable():
    request = load_fixture("requirement_with_uncatalogued_feature_params.json")
    expected = load_fixture("expected_requirement_with_uncatalogued_feature.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_option_with_uncatalogued_feature_is_unknown_feature():
    request = load_fixture("option_with_uncatalogued_feature_params.json")
    expected = load_fixture("expected_option_with_uncatalogued_feature.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_options_in_two_currencies_give_currency_mix():
    request = load_fixture("options_in_two_currencies_params.json")
    expected = load_fixture("expected_options_in_two_currencies.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_weights_not_summing_to_one_are_invalid():
    request = load_fixture("weights_not_summing_to_one_params.json")
    expected = load_fixture("expected_weights_not_summing_to_one.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_currency_mix_and_bad_weights_give_earlier_code():
    request = load_fixture("currency_mix_and_bad_weights_params.json")
    expected = load_fixture("expected_currency_mix_and_bad_weights.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


PINS = (
    (
        "",
        (
            "Compares two or more service options against a customer's requirements "
            "and returns each option's fit, value and overall scores, margin mark and "
            "rank, a summary and the highest-ranked eligible option's identifier or "
            "null if none qualifies, for a person to review."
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
            "From a catalogue of feature identifiers, the customer's requirements "
            "(each naming the catalogued features it needs, with a priority), two or "
            "more service options (each declaring the catalogued features it offers, "
            "fully or partly, and carrying cost figures computed upstream), a minimum "
            "margin and optional weights, the skill states, for every requirement and "
            "every option, whether the option meets, partly meets or misses the "
            "requirement; computes each option's fit, value and overall scores; marks "
            "each option whose supplied margin percentage is below the minimum, and "
            "keeps it; ranks all options and suggests the best-ranked option that is "
            "not marked, or none; composes a short summary using one of two fixed "
            "templates; and returns every option, in input order, with the suggestion, "
            "the weights applied, the summary and the review status "
            "`pending_operator_review`."
        ),
        (("manifest.yaml", "description"),),
    ),
    (
        "",
        (
            "The skill reads no requirement text and no option label to decide "
            "anything except whether each is valid one-line text: each status "
            "follows from the features each requirement names and the coverage each "
            "option declares for them. It uses the supplied cost figures as given "
            "and never recomputes or changes them."
        ),
        (
            ("manifest.yaml", "description"),
            ("manifest.yaml", "constitution[1]"),
        ),
    ),
    (
        "",
        (
            "Every completed result carries the review status "
            "`pending_operator_review`; the review itself, before any use in a "
            "proposal, belongs to the caller."
        ),
        (
            ("manifest.yaml", "description"),
            ("manifest.yaml", "constitution[2]"),
        ),
    ),
    (
        "",
        (
            "The only action is `compare_options`: validate the request, state each "
            "requirement's status for each option, score, mark and rank every option, "
            "suggest one or none, compose the summary, and return the comparison for "
            "review."
        ),
        (),
    ),
    (
        "- ",
        (
            "To split the customer's needs into requirements, or to decide which "
            "catalogued features would satisfy each one: the caller declares them in "
            "`feature_refs`."
        ),
        (),
    ),
    (
        "- ",
        (
            "To decide which catalogued features an option offers, and whether fully "
            "or partly: the caller declares them in the option's `features`."
        ),
        (),
    ),
    (
        "- ",
        (
            "To compute an option's cost figures: the caller computes them upstream, "
            "in one currency, and the skill uses them as given."
        ),
        (),
    ),
    (
        "- ",
        (
            "To choose the weights or the minimum margin: the caller supplies them; "
            "without `weights`, the default weights apply."
        ),
        (),
    ),
    (
        "- ",
        (
            "To review the result, or to write any text for the customer: those steps "
            "belong to the caller."
        ),
        (),
    ),
    (
        "",
        (
            "The request is a JSON object. Unknown keys are rejected at every level. "
            "Every scalar value is a JSON string; a number, a boolean or null where a "
            "string is expected is rejected. Patterns are full-string matches over "
            "ASCII; a trailing line feed fails."
        ),
        (),
    ),
    (
        "",
        "The six top-level fields; only `weights` is optional:",
        (),
    ),
    (
        "- `action`: ",
        "The action to run; the only value is compare_options.",
        (
            ("manifest.yaml", "parameters.action.description"),
            ("schemas/request.schema.json", "/properties/action/description"),
            ("skill.py", "PARAMETERS.action.description"),
        ),
    ),
    (
        "- `feature_catalog`: ",
        (
            "The catalogue of features (1 to 500), each with feature_id and label; "
            "requirements and options refer to its identifiers."
        ),
        (
            ("manifest.yaml", "parameters.feature_catalog.description"),
            ("schemas/request.schema.json", "/properties/feature_catalog/description"),
            ("skill.py", "PARAMETERS.feature_catalog.description"),
        ),
    ),
    (
        "- `customer_requirements`: ",
        (
            "The customer's requirements (1 to 100), each with requirement_id, text, "
            "priority (high, medium or low) and feature_refs; the mapping keeps their "
            "order."
        ),
        (
            ("manifest.yaml", "parameters.customer_requirements.description"),
            (
                "schemas/request.schema.json",
                "/properties/customer_requirements/description",
            ),
            ("skill.py", "PARAMETERS.customer_requirements.description"),
        ),
    ),
    (
        "- `options`: ",
        (
            "The service options (2 to 20), each with option_id, label, features and "
            "cost_sheet; the result keeps their order."
        ),
        (
            ("manifest.yaml", "parameters.options.description"),
            ("schemas/request.schema.json", "/properties/options/description"),
            ("skill.py", "PARAMETERS.options.description"),
        ),
    ),
    (
        "- `minimum_margin_percent`: ",
        (
            "The minimum margin percentage; an option whose supplied margin is below "
            "it is marked and never suggested."
        ),
        (
            ("manifest.yaml", "parameters.minimum_margin_percent.description"),
            (
                "schemas/request.schema.json",
                "/properties/minimum_margin_percent/description",
            ),
            ("skill.py", "PARAMETERS.minimum_margin_percent.description"),
        ),
    ),
    (
        "- `weights`: ",
        (
            "Optional: the weights fit and value, whose sum is exactly 1; without "
            "them, 0.6 and 0.4 apply."
        ),
        (
            ("manifest.yaml", "parameters.weights.description"),
            ("schemas/request.schema.json", "/properties/weights/description"),
            ("skill.py", "PARAMETERS.weights.description"),
        ),
    ),
    (
        "",
        (
            "Grammars:\n\n- Identifier (`feature_id`, `requirement_id`, `option_id`, "
            "each entry of `feature_refs`): `^[A-Za-z0-9][A-Za-z0-9._-]{0,39}$`.\n- "
            "Currency: `^[A-Z]{3}$`.\n- Money (`total_cost`, `price`): "
            "`^(0|[1-9][0-9]{0,11})(\\.[0-9]{1,2})?$`; `price` above zero.\n- "
            "Supplied margin (`margin_percent`): "
            "`^-?(0|[1-9][0-9]{0,2})(\\.[0-9]{1,2})?$`, at most 100.\n- Floor percent "
            "(`minimum_margin_percent`): `^(0|[1-9][0-9]{0,2})(\\.[0-9]{1,2})?$`, at "
            "most 100.\n- Weight (`fit`, `value`): `^(0|1)(\\.[0-9]{1,4})?$`, at most "
            "1.\n- One-line text (`label`, `text`): a string of the stated length in "
            "code points, not made of spaces only, with no control character (U+0000 "
            "to U+001F and U+007F to U+009F) and no unpaired surrogate."
        ),
        (),
    ),
    (
        "",
        (
            "Every field, in the order the checks take them:\n\n| Field | Type | "
            "Required | Rules |\n| :-- | :-- | :-- | :-- |\n| `action` | string | yes "
            "| `compare_options` |\n| `feature_catalog` | array | yes | 1 to 500 "
            "objects |\n| `feature_catalog[].feature_id` | string | yes | identifier "
            "grammar; unique in the catalogue |\n| `feature_catalog[].label` | string "
            "| yes | one-line text, 1 to 120 code points; checked, not returned |\n| "
            "`customer_requirements` | array | yes | 1 to 100 objects; the mapping "
            "keeps this order |\n| `customer_requirements[].requirement_id` | string "
            "| yes | identifier grammar; unique |\n| `customer_requirements[].text` | "
            "string | yes | one-line text, 1 to 300 code points; checked, read by no "
            "rule, not returned |\n| `customer_requirements[].priority` | string | "
            "yes | `high`, `medium` or `low` |\n| "
            "`customer_requirements[].feature_refs` | array | yes | 1 to 20 "
            "identifiers, unique within the requirement, each in the catalogue |\n| "
            "`options` | array | yes | 2 to 20 objects; the result keeps this order "
            "|\n| `options[].option_id` | string | yes | identifier grammar; unique "
            "|\n| `options[].label` | string | yes | one-line text, 1 to 120 code "
            "points; returned verbatim |\n| `options[].features` | array | yes | 0 to "
            "200 objects: `feature_id` (identifier grammar, unique within the option, "
            "in the catalogue) and `coverage` (`full` or `partial`), both required |\n"
            "| `options[].cost_sheet` | object | yes | exactly the four keys below |\n"
            "| `options[].cost_sheet.total_cost` | string | yes | money grammar |\n| "
            "`options[].cost_sheet.price` | string | yes | money grammar, above zero "
            "|\n| `options[].cost_sheet.margin_percent` | string | yes | supplied "
            "margin grammar |\n| `options[].cost_sheet.currency` | string | yes | "
            "currency grammar; the same for every option |\n| "
            "`minimum_margin_percent` | string | yes | floor percent grammar |\n| "
            "`weights` | object | no | `fit` and `value`, both required when the "
            "object is present, each in the weight grammar; their sum is exactly 1 |"
        ),
        (),
    ),
    (
        "",
        (
            "The schemas in `schemas/` describe the request and the result for "
            "callers; the skill itself checks every rule of `instructions.md` and "
            "answers a request that breaks one with an error envelope."
        ),
        (
            ("schemas/request.schema.json", "/description"),
            ("schemas/output.schema.json", "/description"),
        ),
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
            "For a requirement and an option, each feature the requirement names in "
            "`feature_refs` has a level in the option: `full` or `partial` when the "
            "option declares it with that coverage, and `none` when the option does "
            "not declare it. The requirement's status for the option, and the credit "
            "of that status:\n\n| Status | Rule | Credit |\n| :-- | :-- | :-- |\n| "
            "`met` | every named feature is `full` | 1 |\n| `missed` | every named "
            "feature is `none` | 0 |\n| `partial` | any other combination | 0.5 |"
        ),
        (),
    ),
    (
        "",
        (
            "The priority weight of a requirement is 3 for `high`, 2 for `medium` and "
            "1 for `low`. With w the priority weight of a requirement and c the "
            "credit of its status for the option:\n\n| Score | Rule |\n| :-- | :-- |\n"
            "| `fit_score` | 100 times the sum of w times c, divided by the sum of w, "
            "over all requirements; rounded to two places |\n| `value_score` | 100 "
            "times L divided by the option's `price`, where L is the lowest `price` "
            "among all options; rounded to two places |\n| `overall_score` | the fit "
            "weight times `fit_score` plus the value weight times `value_score`, from "
            "the two rounded scores; rounded to two places |"
        ),
        (),
    ),
    (
        "",
        (
            "The fit weight and the value weight are `weights.fit` and "
            "`weights.value`, or 0.6 and 0.4 when `weights` is absent. Every score "
            "lies between 0 and 100. Each division is computed to 60 significant "
            "digits and then rounded; no divisor is zero, since there is at least one "
            "requirement and every price is above zero."
        ),
        (),
    ),
    (
        "",
        (
            "Scores are relative to the options of one request: the value score "
            "divides the lowest price among them by each price, so a score from one "
            "request is not comparable with a score from another."
        ),
        (),
    ),
    (
        "",
        (
            "`below_minimum_margin` is true when the supplied `margin_percent` is "
            "strictly less than `minimum_margin_percent`, compared as decimal values; "
            "a margin equal to the minimum is not marked. A marked option stays in "
            "the result with all its scores."
        ),
        (),
    ),
    (
        "",
        (
            "All options are ordered by `overall_score` from highest to lowest, then "
            "`fit_score` from highest to lowest, then `price` from lowest to highest "
            "(as decimal values), then `option_id` in ascending code-point order; "
            "`rank` is the position in that order, from 1. The suggestion is the "
            "option with the lowest rank number whose `below_minimum_margin` is "
            "false; when every option is marked, `recommended_option_id` is null."
        ),
        (),
    ),
    (
        "",
        (
            "The summary uses one of two fixed templates. In both templates, N is the "
            "number of options and M the number of requirements, in decimal digits; "
            "when M is 1, the word `requirements` is written `requirement`. Scores "
            "are rendered as in the result."
        ),
        (),
    ),
    (
        "- ",
        (
            "With a suggestion: `{N} options compared against {M} requirements. "
            "Suggested option {ID}: overall {OVERALL}, fit {FIT}, value {VALUE}. "
            "Below the minimum margin: {MARKED}. Pending operator review.` ID and the "
            "three scores are the suggested option's; MARKED is the identifiers of "
            "the marked options in input order, joined by a comma and a space, or the "
            "word `none`."
        ),
        (),
    ),
    (
        "- ",
        (
            "Without a suggestion: `{N} options compared against {M} requirements. No "
            "option suggested: every option is below the minimum margin of {MIN} "
            "percent. Pending operator review.` MIN is `minimum_margin_percent` "
            "rendered with two decimals."
        ),
        (),
    ),
    (
        "",
        (
            "The braces mark slots only; the summary holds no braces. The slots hold "
            "only counts, scores, option identifiers (which have an ASCII grammar), "
            "the word `none` and the minimum margin rendered with two decimals; no "
            "option label and no requirement text enters the summary."
        ),
        (("manifest.yaml", "constitution[4]"),),
    ),
    (
        "",
        "A completed result holds these fields, in this order:",
        (),
    ),
    (
        "- `status`: ",
        (
            "completed for a comparison, or error for a contract violation or an "
            "unexpected internal fault (INTERNAL_ERROR)."
        ),
        (("manifest.yaml", "outputs.status.description"),),
    ),
    (
        "- `review_status`: ",
        (
            "Always pending_operator_review: the result is for a person to review "
            "before any use in a proposal."
        ),
        (("manifest.yaml", "outputs.review_status.description"),),
    ),
    (
        "- `recommended_option_id`: ",
        (
            "The suggested option, or null when every option is below the minimum "
            "margin."
        ),
        (("manifest.yaml", "outputs.recommended_option_id.description"),),
    ),
    (
        "- `weights_applied`: ",
        (
            "The weights fit and value as supplied, or 0.6 and 0.4 when no weights "
            "are supplied."
        ),
        (("manifest.yaml", "outputs.weights_applied.description"),),
    ),
    (
        "- `options_assessed`: ",
        (
            "One assessment per option, in input order, with its supplied figures, "
            "margin mark, scores, rank and requirement statuses."
        ),
        (("manifest.yaml", "outputs.options_assessed.description"),),
    ),
    (
        "- `summary`: ",
        "The summary, rendered from one of the two fixed templates.",
        (("manifest.yaml", "outputs.summary.description"),),
    ),
    (
        "",
        (
            "Each element of `options_assessed`, in this order: `option_id`; `label` "
            "(verbatim); `currency`, `price`, `total_cost` and `margin_percent` (the "
            "supplied strings, unchanged); `below_minimum_margin` (boolean); "
            "`fit_score`, `value_score` and `overall_score`; `rank` (integer); "
            "`requirement_mapping` (one object with `requirement_id` and `status` per "
            "requirement, in requirement order)."
        ),
        (),
    ),
    (
        "",
        (
            "Scores are rendered in fixed-point notation with exactly two decimals, "
            "no exponent and no sign. Strings described as supplied, unchanged or "
            "verbatim are returned exactly as received."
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
            "`options[1].cost_sheet.price` (indexes count from 0); `path` is left out "
            "when no single value fails. For `INTERNAL_ERROR`, DETAIL is "
            '`{"reason": "internal_error", "exception": NAME}`, where NAME is '
            "the class name of the unexpected exception. No comparison and no "
            "suggestion are returned with an error, and a detail never echoes input "
            "text."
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
            "absent, not a string or not `compare_options`; a key is unknown or a "
            "required key is missing at any level; a value has the wrong JSON type; "
            "an array count is outside its bounds (fewer than two options included); "
            "an identifier or currency fails its grammar; a one-line text breaks its "
            "rule; a `priority` or `coverage` is outside its values | `wrong_type`, "
            "`missing_field`, `unknown_field`, `count_out_of_bounds`, `invalid_value` "
            "|\n| `INVALID_AMOUNT` | 2 | a `total_cost`, `price`, `margin_percent`, "
            "`minimum_margin_percent` or weight fails its grammar or its bound: a "
            "price not above zero, a percent above 100, a weight above 1 | "
            "`invalid_amount`, `not_above_zero`, `above_limit` |\n| "
            "`DUPLICATE_IDENTIFIER` | 3 | a `feature_id` twice in the catalogue; a "
            "`requirement_id` twice; a feature twice in one requirement's "
            "`feature_refs`; an `option_id` twice; a `feature_id` twice within one "
            "option; checked in that order | `duplicate_value` |\n| "
            "`UNMAPPABLE_REQUIREMENT` | 4 | a requirement, the first in requirement "
            "order, names a feature that is not in the catalogue | `not_in_catalog` "
            "|\n| `UNKNOWN_FEATURE` | 5 | an option, the first in option order, "
            "declares a feature that is not in the catalogue | `not_in_catalog` |\n| "
            "`CURRENCY_MIX` | 6 | the options' cost figures are not all in one "
            "currency | `currency_mix` |\n| `WEIGHTS_INVALID` | 7 | `weights` is "
            "present and `fit` plus `value` is not exactly 1 | `sum_not_one` |\n| "
            "`INTERNAL_ERROR` | - | an unexpected fault | `internal_error` |"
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
            "are checked before its entries."
        ),
        (),
    ),
    (
        "",
        (
            "Paths by check: `wrong_type`, `missing_field`, `count_out_of_bounds`, "
            "`invalid_value`, `invalid_amount`, `not_above_zero` and `above_limit` "
            "name the field that fails; `unknown_field` names the object that holds "
            "the unknown key, as in `options[1].cost_sheet`, never the key itself, "
            "and has no path when the key is at the top level of the request; "
            "`duplicate_value` names the identifier of the first entry, by index, "
            "that repeats an earlier entry's, as in `options[1].option_id` or "
            "`customer_requirements[0].feature_refs[1]`; `not_in_catalog` names the "
            "first identifier, by index, that is not in the catalogue, as in "
            "`customer_requirements[1].feature_refs[0]` or "
            "`options[1].features[1].feature_id`; `currency_mix` names the currency "
            "of the first option, by index, whose currency differs from the first "
            "option's, as in `options[1].cost_sheet.currency`; `sum_not_one` names "
            "`weights`; a request that is not an object has no path."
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

from skills.optimization.service_option_fit_value_comparison.skill import (
    ServiceOptionFitValueComparisonSkill,
)

skill = ServiceOptionFitValueComparisonSkill()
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
        load_fixture(FIRST_REQUEST),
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
    assert info["serves_dwa"] == {"onet_release": "31.0", "ids": ["4.A.2.a.1.g.1"]}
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
            assert spec["enum"] == ["compare_options"]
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
    assert card["name"] == "Service Option Fit Value Comparison"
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


def behavior_requirement(identifier, priority, *features):
    return {
        "requirement_id": identifier,
        "text": "Customer text for {" + identifier + "}",
        "priority": priority,
        "feature_refs": list(features),
    }


def behavior_option(
    identifier, coverage=(), *, price="100", cost="81", margin="31", currency="USD"
):
    return {
        "option_id": identifier,
        "label": "Option label for {" + identifier + "}",
        "features": [
            {"feature_id": feature, "coverage": level}
            for feature, level in coverage
            if level != "none"
        ],
        "cost_sheet": {
            "currency": currency,
            "price": price,
            "total_cost": cost,
            "margin_percent": margin,
        },
    }


def behavior_request(requirements, options, *, minimum="20", weights=None):
    feature_ids = dict.fromkeys(
        feature
        for requirement in requirements
        for feature in requirement["feature_refs"]
    )
    request = {
        "action": "compare_options",
        "feature_catalog": [
            {"feature_id": feature, "label": "Catalog label for " + feature}
            for feature in feature_ids
        ],
        "customer_requirements": list(requirements),
        "options": list(options),
        "minimum_margin_percent": minimum,
    }
    if weights is not None:
        request["weights"] = weights
    return request


def behavior_expected(request, assessments, suggested, summary, *, marked=()):
    options_assessed = []
    for option, (fit, value, overall, rank, statuses) in zip(
        request["options"], assessments, strict=True
    ):
        options_assessed.append(
            {
                "option_id": option["option_id"],
                "label": option["label"],
                **option["cost_sheet"],
                "below_minimum_margin": option["option_id"] in marked,
                "fit_score": fit,
                "value_score": value,
                "overall_score": overall,
                "rank": rank,
                "requirement_mapping": [
                    {"requirement_id": requirement["requirement_id"], "status": status}
                    for requirement, status in zip(
                        request["customer_requirements"], statuses, strict=True
                    )
                ],
            }
        )
    return {
        "status": "completed",
        "review_status": "pending_operator_review",
        "recommended_option_id": suggested,
        "weights_applied": request.get("weights", {"fit": "0.6", "value": "0.4"}),
        "options_assessed": options_assessed,
        "summary": summary,
    }


def test_status_rule():
    scoring = {
        "met": ("100.00", "100.00"),
        "partial": ("50.00", "70.00"),
        "missed": ("0.00", "40.00"),
    }
    cases = (
        (
            ("setup",),
            ((("full",), "met"), (("partial",), "partial"), (("none",), "missed")),
            "3 options compared against 1 requirement. Suggested option offer-1: "
            "overall 100.00, fit 100.00, value 100.00. Below the minimum margin: none. "
            "Pending operator review.",
        ),
        (
            ("setup", "support"),
            (
                (("full", "full"), "met"),
                (("full", "partial"), "partial"),
                (("full", "none"), "partial"),
                (("partial", "full"), "partial"),
                (("partial", "partial"), "partial"),
                (("partial", "none"), "partial"),
                (("none", "full"), "partial"),
                (("none", "partial"), "partial"),
                (("none", "none"), "missed"),
            ),
            "9 options compared against 1 requirement. Suggested option offer-1: "
            "overall 100.00, fit 100.00, value 100.00. Below the minimum margin: none. "
            "Pending operator review.",
        ),
    )
    for features, combinations, summary in cases:
        options = []
        assessments = []
        for rank, (levels, status) in enumerate(combinations, start=1):
            options.append(
                behavior_option(f"offer-{rank}", zip(features, levels, strict=True))
            )
            fit, overall = scoring[status]
            assessments.append((fit, "100.00", overall, rank, (status,)))
        request = behavior_request(
            [behavior_requirement("delivery", "low", *features)], options
        )
        check(request, behavior_expected(request, assessments, "offer-1", summary))


def test_scores():
    request = behavior_request(
        [
            behavior_requirement("setup", "high", "setup"),
            behavior_requirement("support", "medium", "support"),
            behavior_requirement("training", "low", "training"),
        ],
        [
            behavior_option("premium", (("setup", "full"), ("support", "partial"))),
            behavior_option("budget", (("support", "full"), ("training", "partial"))),
            behavior_option("split", (("setup", "partial"), ("training", "full"))),
        ],
    )
    assessments = (
        ("66.67", "100.00", "80.00", 1, ("met", "partial", "missed")),
        ("41.67", "100.00", "65.00", 2, ("missed", "met", "partial")),
        ("41.67", "100.00", "65.00", 3, ("partial", "missed", "met")),
    )
    summary = (
        "3 options compared against 3 requirements. Suggested option premium: "
        "overall 80.00, fit 66.67, value 100.00. Below the minimum margin: none. "
        "Pending operator review."
    )
    check(request, behavior_expected(request, assessments, "premium", summary))

    # Fit and value both have an unrounded 3.125 on opposite options.
    # Using the rounded 3.13 makes the overall 51.565, which rounds to 51.57.
    features = ["setup", "support"] + [f"service-{index}" for index in range(10)]
    request = behavior_request(
        [
            behavior_requirement(feature, "low" if index < 2 else "high", feature)
            for index, feature in enumerate(features)
        ],
        [
            behavior_option("basic", (("setup", "full"),), price="1"),
            behavior_option(
                "complete", [(feature, "full") for feature in features], price="32"
            ),
        ],
        weights={"fit": "0.5000", "value": "0.5000"},
    )
    assessments = (
        ("3.13", "100.00", "51.57", 2, ("met",) + ("missed",) * 11),
        ("100.00", "3.13", "51.57", 1, ("met",) * 12),
    )
    summary = (
        "2 options compared against 12 requirements. Suggested option complete: "
        "overall 51.57, fit 100.00, value 3.13. Below the minimum margin: none. "
        "Pending operator review."
    )
    check(request, behavior_expected(request, assessments, "complete", summary))


def test_rank_ties():
    full = (("setup", "full"),)
    partial = (("setup", "partial"),)
    cases = (
        (
            [
                behavior_option("alpha", full, price="1000"),
                behavior_option("zulu", partial),
            ],
            None,
            ("100.00", "10.00", "64.00", 2, ("met",)),
            ("50.00", "100.00", "70.00", 1, ("partial",)),
            "2 options compared against 1 requirement. Suggested option zulu: "
            "overall 70.00, fit 50.00, value 100.00. Below the minimum margin: none. "
            "Pending operator review.",
        ),
        (
            [behavior_option("alpha", price="50"), behavior_option("zulu", partial)],
            {"fit": "0.5", "value": "0.5"},
            ("0.00", "100.00", "50.00", 2, ("missed",)),
            ("50.00", "50.00", "50.00", 1, ("partial",)),
            "2 options compared against 1 requirement. Suggested option zulu: "
            "overall 50.00, fit 50.00, value 50.00. Below the minimum margin: none. "
            "Pending operator review.",
        ),
        (
            [
                behavior_option("alpha", full, price="10000"),
                behavior_option("zulu", full, price="9000"),
            ],
            {"fit": "1", "value": "0"},
            ("100.00", "90.00", "100.00", 2, ("met",)),
            ("100.00", "100.00", "100.00", 1, ("met",)),
            "2 options compared against 1 requirement. Suggested option zulu: "
            "overall 100.00, fit 100.00, value 100.00. Below the minimum margin: none. "
            "Pending operator review.",
        ),
        (
            [
                behavior_option("alpha", full, price="100.00"),
                behavior_option("Zulu", full),
            ],
            None,
            ("100.00", "100.00", "100.00", 2, ("met",)),
            ("100.00", "100.00", "100.00", 1, ("met",)),
            "2 options compared against 1 requirement. Suggested option Zulu: "
            "overall 100.00, fit 100.00, value 100.00. Below the minimum margin: none. "
            "Pending operator review.",
        ),
    )
    for options, weights, first, second, summary in cases:
        request = behavior_request(
            [behavior_requirement("delivery", "low", "setup")], options, weights=weights
        )
        suggested = options[1]["option_id"]
        check(request, behavior_expected(request, (first, second), suggested, summary))


def test_suggestion():
    request = behavior_request(
        [behavior_requirement("delivery", "low", "setup")],
        [
            behavior_option("reserve", (("setup", "partial"),), margin="20.00"),
            behavior_option("lead", (("setup", "full"),), margin="19.99"),
        ],
        minimum="20.0",
    )
    assessments = (
        ("50.00", "100.00", "70.00", 2, ("partial",)),
        ("100.00", "100.00", "100.00", 1, ("met",)),
    )
    summary = (
        "2 options compared against 1 requirement. Suggested option reserve: "
        "overall 70.00, fit 50.00, value 100.00. Below the minimum margin: lead. "
        "Pending operator review."
    )
    check(
        request,
        behavior_expected(request, assessments, "reserve", summary, marked=("lead",)),
    )
    request["minimum_margin_percent"] = "20.01"
    summary = (
        "2 options compared against 1 requirement. No option suggested: every option "
        "is below the minimum margin of 20.01 percent. Pending operator review."
    )
    check(
        request,
        behavior_expected(
            request, assessments, None, summary, marked=("reserve", "lead")
        ),
    )


def test_weights():
    request = behavior_request(
        [behavior_requirement("delivery", "low", "setup")],
        [
            behavior_option("basic"),
            behavior_option("plus", (("setup", "full"),), price="200"),
        ],
    )
    assessments = (
        ("0.00", "100.00", "40.00", 2, ("missed",)),
        ("100.00", "50.00", "80.00", 1, ("met",)),
    )
    summary = (
        "2 options compared against 1 requirement. Suggested option plus: "
        "overall 80.00, fit 100.00, value 50.00. Below the minimum margin: none. "
        "Pending operator review."
    )
    check(request, behavior_expected(request, assessments, "plus", summary))
    request["weights"] = {"fit": "0.1234", "value": "0.8766"}
    assessments = (
        ("0.00", "100.00", "87.66", 1, ("missed",)),
        ("100.00", "50.00", "56.17", 2, ("met",)),
    )
    summary = (
        "2 options compared against 1 requirement. Suggested option basic: "
        "overall 87.66, fit 0.00, value 100.00. Below the minimum margin: none. "
        "Pending operator review."
    )
    check(request, behavior_expected(request, assessments, "basic", summary))
    request["weights"]["value"] = "0.8765"
    check(request, error("WEIGHTS_INVALID", "sum_not_one", "weights"))


def test_summary_templates():
    cases = (
        (
            ("31", "31", "31"),
            (),
            "alpha",
            "3 options compared against 1 requirement. Suggested option alpha: "
            "overall 100.00, fit 100.00, value 100.00. Below the minimum margin: none. "
            "Pending operator review.",
        ),
        (
            ("31", "19", "31"),
            ("alpha",),
            "middle",
            "3 options compared against 1 requirement. Suggested option middle: "
            "overall 70.00, fit 50.00, value 100.00. Below the minimum margin: alpha. "
            "Pending operator review.",
        ),
        (
            ("19", "18", "31"),
            ("zulu", "alpha"),
            "middle",
            "3 options compared against 1 requirement. Suggested option middle: "
            "overall 70.00, fit 50.00, value 100.00. Below the minimum margin: zulu, alpha. "
            "Pending operator review.",
        ),
        (
            ("19", "18", "17"),
            ("zulu", "alpha", "middle"),
            None,
            "3 options compared against 1 requirement. No option suggested: every option "
            "is below the minimum margin of 20.00 percent. Pending operator review.",
        ),
    )
    for margins, marked, suggested, summary in cases:
        slow, fast, partial = margins
        request = behavior_request(
            [behavior_requirement("delivery", "low", "setup")],
            [
                behavior_option("zulu", margin=slow),
                behavior_option("alpha", (("setup", "full"),), margin=fast),
                behavior_option("middle", (("setup", "partial"),), margin=partial),
            ],
            minimum="20.0",
        )
        assessments = (
            ("0.00", "100.00", "40.00", 3, ("missed",)),
            ("100.00", "100.00", "100.00", 1, ("met",)),
            ("50.00", "100.00", "70.00", 2, ("partial",)),
        )
        check(
            request,
            behavior_expected(request, assessments, suggested, summary, marked=marked),
        )


def test_figures_unchanged():
    request = behavior_request(
        [behavior_requirement("delivery", "low", "setup")],
        [
            behavior_option(
                "alpha",
                (("setup", "full"),),
                price="10000.0",
                cost="0.5",
                margin="-5.5",
                currency="EUR",
            ),
            behavior_option(
                "zulu",
                (("setup", "partial"),),
                price="10000.00",
                cost="0.50",
                margin="-0",
                currency="EUR",
            ),
        ],
        minimum="0.0",
        weights={"fit": "0.5000", "value": "0.5"},
    )
    request["options"][0]["label"] = " \u2028\U0001f680 "
    assessments = (
        ("100.00", "100.00", "100.00", 1, ("met",)),
        ("50.00", "100.00", "75.00", 2, ("partial",)),
    )
    summary = (
        "2 options compared against 1 requirement. Suggested option zulu: "
        "overall 75.00, fit 50.00, value 100.00. Below the minimum margin: alpha. "
        "Pending operator review."
    )
    check(
        request,
        behavior_expected(request, assessments, "zulu", summary, marked=("alpha",)),
    )


def test_one_line_text():
    request = behavior_request(
        [behavior_requirement("delivery", "low", "setup")],
        [behavior_option("alpha", (("setup", "full"),)), behavior_option("zulu")],
    )
    assessments = (
        ("100.00", "100.00", "100.00", 1, ("met",)),
        ("0.00", "100.00", "40.00", 2, ("missed",)),
    )
    summary = (
        "2 options compared against 1 requirement. Suggested option alpha: "
        "overall 100.00, fit 100.00, value 100.00. Below the minimum margin: none. "
        "Pending operator review."
    )
    fields = (
        (("feature_catalog", 0, "label"), "feature_catalog[0].label", 120),
        (("customer_requirements", 0, "text"), "customer_requirements[0].text", 300),
        (("options", 0, "label"), "options[0].label", 120),
    )
    for field, path, limit in fields:
        for invalid in (
            "",
            "  ",
            "x" * (limit + 1),
            "x\x00",
            "x\x1f",
            "x\n",
            "x\x7f",
            "x\x85",
            "x\x9f",
            "x\ud800",
            "x\udfff",
        ):
            check(
                changed(request, [(field, invalid)]),
                error("INVALID_REQUEST", "invalid_value", path),
            )
        for valid in ("x", "\xa0", "\u2028", "\u2029", "\U0001f680" * limit):
            updated = changed(request, [(field, valid)])
            check(updated, behavior_expected(updated, assessments, "alpha", summary))


_CATALOG = ("feature_catalog",)
_REQUIREMENTS = ("customer_requirements",)
_OPTIONS = ("options",)
_WEIGHTS = ("weights",)
_FLOOR = ("minimum_margin_percent",)


def _validation_base():
    catalog = [
        {"feature_id": name, "label": "Feature " + name}
        for name in ("setup", "training", "monitoring")
    ]
    requirements = [
        {
            "requirement_id": name,
            "text": "Service requirement",
            "priority": priority,
            "feature_refs": [feature["feature_id"] for feature in catalog],
        }
        for name, priority in (("initial", "high"), ("ongoing", "low"))
    ]
    options = [
        {
            "option_id": name,
            "label": "Service " + name,
            "features": [
                {"feature_id": feature["feature_id"], "coverage": "full"}
                for feature in catalog
            ],
            "cost_sheet": {
                "total_cost": "60",
                "price": "100",
                "margin_percent": "40",
                "currency": "USD",
            },
        }
        for name in ("basic", "plus", "extra")
    ]
    return {
        "action": "compare_options",
        "feature_catalog": catalog,
        "customer_requirements": requirements,
        "options": options,
        "minimum_margin_percent": "30",
        "weights": {"fit": "0.6", "value": "0.4"},
    }


def _validation_path(path):
    result = ""
    for part in path:
        if isinstance(part, int):
            result += "[%d]" % part
        else:
            result += ("." if result else "") + part
    return result or None


def _validation_error_case(path, value, code, reason):
    return changed(_validation_base(), [(path, value)]), error(
        code, reason, _validation_path(path)
    )


def _validation_objects():
    return (
        (),
        (*_CATALOG, 0),
        (*_REQUIREMENTS, 0),
        (*_OPTIONS, 0),
        (*_OPTIONS, 0, "features", 0),
        (*_OPTIONS, 0, "cost_sheet"),
        _WEIGHTS,
    )


def _validation_get(request, path):
    for part in path:
        request = request[part]
    return request


def _validation_shape_errors():
    base = _validation_base()
    for value in (None, [], "private request", True, 24):
        yield value, error("INVALID_REQUEST", "wrong_type")
    for path in _validation_objects():
        holder = _validation_get(base, path)
        unknown = changed(base, [((*path, "private.key[0]\n"), "hidden text")])
        yield unknown, error("INVALID_REQUEST", "unknown_field", _validation_path(path))
        for name, sample in holder.items():
            field = (*path, name)
            if field != _WEIGHTS:
                yield _validation_error_case(
                    field, REMOVE, "INVALID_REQUEST", "missing_field"
                )
            for value in (None, True, 7, "private scalar", [], {}):
                if type(value) is not type(sample):
                    yield _validation_error_case(
                        field, value, "INVALID_REQUEST", "wrong_type"
                    )
        if path and isinstance(path[-1], int):
            for value in (None, True, 7, "private entry", []):
                yield _validation_error_case(
                    path, value, "INVALID_REQUEST", "wrong_type"
                )
    ref = (*_REQUIREMENTS, 0, "feature_refs", 0)
    for value in (None, True, 7, [], {}):
        yield _validation_error_case(ref, value, "INVALID_REQUEST", "wrong_type")


def _validation_count_errors():
    base = _validation_base()
    for path, minimum, maximum in (
        (_CATALOG, 1, 500),
        (_REQUIREMENTS, 1, 100),
        ((*_REQUIREMENTS, 0, "feature_refs"), 1, 20),
        (_OPTIONS, 2, 20),
        ((*_OPTIONS, 0, "features"), 0, 200),
    ):
        sample = _validation_get(base, path)[0]
        if minimum:
            for count in range(minimum):
                yield _validation_error_case(
                    path, [sample] * count, "INVALID_REQUEST", "count_out_of_bounds"
                )
        yield _validation_error_case(
            path, [sample] * (maximum + 1), "INVALID_REQUEST", "count_out_of_bounds"
        )


def _validation_text_errors():
    cases = (
        (
            (
                (*_CATALOG, 0, "feature_id"),
                (*_REQUIREMENTS, 0, "requirement_id"),
                (*_REQUIREMENTS, 0, "feature_refs", 0),
                (*_OPTIONS, 0, "option_id"),
                (*_OPTIONS, 0, "features", 0, "feature_id"),
            ),
            ("", "x" * 41, "-head", "a tail", "\u00e9", "private-id\n"),
        ),
        ((("action",),), ("", "compare_options\n", "other_action")),
        (((*_REQUIREMENTS, 0, "priority"),), ("urgent", "HIGH", "low\n")),
        (((*_OPTIONS, 0, "features", 0, "coverage"),), ("all", "FULL", "full\n")),
        (
            ((*_OPTIONS, 0, "cost_sheet", "currency"),),
            ("US", "USDD", "usd", "US\u00c9", "USD\n"),
        ),
    )
    for paths, values in cases:
        for path in paths:
            for value in values:
                yield _validation_error_case(
                    path, value, "INVALID_REQUEST", "invalid_value"
                )
    for path, limit in (
        ((*_CATALOG, 0, "label"), 120),
        ((*_REQUIREMENTS, 0, "text"), 300),
        ((*_OPTIONS, 0, "label"), 120),
    ):
        for value in (
            "",
            "   ",
            "a" * (limit + 1),
            "text\0",
            "\n",
            "\x1f",
            "\x7f",
            "\x85",
            "\x9f",
            "surrogate\ud800",
            "\udfff",
        ):
            yield _validation_error_case(
                path, value, "INVALID_REQUEST", "invalid_value"
            )


def _validation_amount_paths():
    for index in range(3):
        sheet = (*_OPTIONS, index, "cost_sheet")
        for key in ("total_cost", "price", "margin_percent"):
            yield (*sheet, key)
    yield _FLOOR
    yield (*_WEIGHTS, "fit")
    yield (*_WEIGHTS, "value")


def _validation_amount_errors():
    cases = (
        ("total_cost", ("-1", "1000000000000", "1.001"), ()),
        (
            "price",
            ("-1", "1000000000000", "1.001"),
            (("0", "not_above_zero"), ("0.00", "not_above_zero")),
        ),
        (
            "margin_percent",
            ("1000", "-1000", "-1.001", "+1"),
            (("100.01", "above_limit"),),
        ),
        (
            "minimum_margin_percent",
            ("1000", "-1", "1.001"),
            (("100.01", "above_limit"),),
        ),
        ("fit", ("2", "-0.1", "0.12345"), (("1.0001", "above_limit"),)),
        ("value", ("2", "-0.1", "0.12345"), (("1.0001", "above_limit"),)),
    )
    for key, values, bounds in cases:
        if key == "minimum_margin_percent":
            path = _FLOOR
        elif key in ("fit", "value"):
            path = (*_WEIGHTS, key)
        else:
            path = (*_OPTIONS, 0, "cost_sheet", key)
        for value in (*values, "01", "1e0", ".1", "1.", "1\n", "\u0661"):
            yield _validation_error_case(
                path, value, "INVALID_AMOUNT", "invalid_amount"
            )
        for value, reason in bounds:
            yield _validation_error_case(path, value, "INVALID_AMOUNT", reason)


def _validation_duplicate_cases():
    return (
        ((*_CATALOG, 1, "feature_id"), "setup"),
        ((*_REQUIREMENTS, 1, "requirement_id"), "initial"),
        ((*_REQUIREMENTS, 0, "feature_refs", 2), "setup"),
        ((*_OPTIONS, 1, "option_id"), "basic"),
        ((*_OPTIONS, 0, "features", 2, "feature_id"), "setup"),
    )


def _validation_stages():
    path, value = _validation_duplicate_cases()[3]
    return (
        (
            ((*_REQUIREMENTS, 0, "priority"), "urgent"),
            error(
                "INVALID_REQUEST", "invalid_value", "customer_requirements[0].priority"
            ),
        ),
        (
            ((*_OPTIONS, 0, "cost_sheet", "price"), "0"),
            error("INVALID_AMOUNT", "not_above_zero", "options[0].cost_sheet.price"),
        ),
        (
            (path, value),
            error("DUPLICATE_IDENTIFIER", "duplicate_value", "options[1].option_id"),
        ),
        (
            ((*_REQUIREMENTS, 0, "feature_refs", 1), "private-request-feature"),
            error(
                "UNMAPPABLE_REQUIREMENT",
                "not_in_catalog",
                "customer_requirements[0].feature_refs[1]",
            ),
        ),
        (
            ((*_OPTIONS, 0, "features", 1, "feature_id"), "private-option-feature"),
            error(
                "UNKNOWN_FEATURE", "not_in_catalog", "options[0].features[1].feature_id"
            ),
        ),
        (
            ((*_OPTIONS, 1, "cost_sheet", "currency"), "EUR"),
            error("CURRENCY_MIX", "currency_mix", "options[1].cost_sheet.currency"),
        ),
        (
            ((*_WEIGHTS, "value"), "0.3999"),
            error("WEIGHTS_INVALID", "sum_not_one", "weights"),
        ),
    )


def test_check_order():
    stages = _validation_stages()
    for (first_edit, first_error), (second_edit, _) in zip(
        stages[:-1], stages[1:], strict=True
    ):
        request = changed(_validation_base(), [second_edit, first_edit])
        check(request, first_error)


def test_check_order_later_stage_alone():
    for edit, expected in _validation_stages()[1:]:
        check(changed(_validation_base(), [edit]), expected)


def test_within_stage_order_decides_path():
    base = _validation_base()
    unknown = (("private.key",), True)
    missing = (_CATALOG, REMOVE)
    for edits, reason, path in (
        ([(("action",), "other_action"), unknown, missing], "invalid_value", "action"),
        ([unknown, missing], "unknown_field", None),
        ([missing, (_REQUIREMENTS, None)], "missing_field", "feature_catalog"),
        (
            [((*_CATALOG, 0, "private.key"), True), ((*_CATALOG, 0, "label"), REMOVE)],
            "unknown_field",
            "feature_catalog[0]",
        ),
        (
            [((*_CATALOG, 1, "feature_id"), ""), ((*_CATALOG, 0, "label"), None)],
            "wrong_type",
            "feature_catalog[0].label",
        ),
        (
            [((*_CATALOG, 0, "label"), None), ((*_CATALOG, 0, "feature_id"), REMOVE)],
            "missing_field",
            "feature_catalog[0].feature_id",
        ),
        ([(_OPTIONS, [None])], "count_out_of_bounds", "options"),
    ):
        check(changed(base, edits), error("INVALID_REQUEST", reason, path))

    amount_edits = [(path, "private amount") for path in _validation_amount_paths()]
    duplicate_edits = _validation_duplicate_cases()
    requirement_edits = (
        ((*_REQUIREMENTS, 0, "feature_refs", 1), "first-missing"),
        ((*_REQUIREMENTS, 0, "feature_refs", 2), "second-missing"),
        ((*_REQUIREMENTS, 1, "feature_refs", 0), "third-missing"),
    )
    option_edits = (
        ((*_OPTIONS, 0, "features", 1, "feature_id"), "first-missing"),
        ((*_OPTIONS, 0, "features", 2, "feature_id"), "second-missing"),
        ((*_OPTIONS, 1, "features", 0, "feature_id"), "third-missing"),
    )
    currency_edits = (
        ((*_OPTIONS, 1, "cost_sheet", "currency"), "EUR"),
        ((*_OPTIONS, 2, "cost_sheet", "currency"), "GBP"),
    )
    for edits, code, reason in (
        (amount_edits, "INVALID_AMOUNT", "invalid_amount"),
        (duplicate_edits, "DUPLICATE_IDENTIFIER", "duplicate_value"),
        (requirement_edits, "UNMAPPABLE_REQUIREMENT", "not_in_catalog"),
        (option_edits, "UNKNOWN_FEATURE", "not_in_catalog"),
        (currency_edits, "CURRENCY_MIX", "currency_mix"),
    ):
        for index, (path, _) in enumerate(edits):
            request = changed(base, reversed(edits[index:]))
            check(request, error(code, reason, _validation_path(path)))


def _validation_bound_case(largest):
    if largest:
        fields = ["f" * 40] + ["feature-%03d" % index for index in range(1, 500)]
        requirement_ids = ["r" * 40] + [
            "requirement-%03d" % index for index in range(1, 100)
        ]
        option_ids = ["o" * 40] + ["option-%03d" % index for index in range(1, 20)]
        label = "a" * 120
        text = "t" * 300
        refs = fields[:20]
        features = [{"feature_id": name, "coverage": "full"} for name in fields[:200]]
        cost = {
            "total_cost": "999999999999.99",
            "price": "999999999999.99",
            "margin_percent": "100.00",
            "currency": "USD",
        }
        floor = "100.00"
        weights = {"fit": "1.0000", "value": "0.0000"}
        fit, status, marked = "100.00", "met", False
        message = (
            "20 options compared against 100 requirements. Suggested option %s: "
            "overall 100.00, fit 100.00, value 100.00. Below the minimum margin: none. "
            "Pending operator review." % option_ids[0]
        )
    else:
        fields = ["f"]
        requirement_ids = ["r"]
        option_ids = ["a", "b"]
        label, text = "s", "t"
        refs = fields
        features = []
        cost = {
            "total_cost": "0",
            "price": "0.01",
            "margin_percent": "-999.99",
            "currency": "USD",
        }
        floor = "0"
        weights = {"fit": "0.0000", "value": "1.0000"}
        fit, status, marked = "0.00", "missed", True
        message = (
            "2 options compared against 1 requirement. No option suggested: every "
            "option is below the minimum margin of 0.00 percent. Pending operator review."
        )
    request = {
        "action": "compare_options",
        "feature_catalog": [{"feature_id": name, "label": label} for name in fields],
        "customer_requirements": [
            {
                "requirement_id": name,
                "text": text,
                "priority": "high",
                "feature_refs": list(refs),
            }
            for name in requirement_ids
        ],
        "options": [
            {
                "option_id": name,
                "label": label,
                "features": copy.deepcopy(features),
                "cost_sheet": dict(cost),
            }
            for name in option_ids
        ],
        "minimum_margin_percent": floor,
        "weights": weights,
    }
    result = {
        "status": "completed",
        "review_status": "pending_operator_review",
        "recommended_option_id": option_ids[0] if largest else None,
        "weights_applied": weights,
        "options_assessed": [
            {
                "option_id": name,
                "label": label,
                **cost,
                "below_minimum_margin": marked,
                "fit_score": fit,
                "value_score": "100.00",
                "overall_score": "100.00",
                "rank": rank,
                "requirement_mapping": [
                    {"requirement_id": identifier, "status": status}
                    for identifier in requirement_ids
                ],
            }
            for rank, name in enumerate(option_ids, start=1)
        ],
        "summary": message,
    }
    return request, result


def _validation_errors():
    yield from _validation_shape_errors()
    yield from _validation_count_errors()
    yield from _validation_text_errors()
    yield from _validation_amount_errors()
    for path, value in _validation_duplicate_cases():
        yield _validation_error_case(
            path, value, "DUPLICATE_IDENTIFIER", "duplicate_value"
        )
    for edit, expected in _validation_stages():
        yield changed(_validation_base(), [edit]), expected
    yield (
        changed(_validation_base(), [((*_WEIGHTS, "value"), "0.4001")]),
        error("WEIGHTS_INVALID", "sum_not_one", "weights"),
    )


def test_error_conditions():
    for request, expected in _validation_errors():
        check(request, expected)
    for largest in (False, True):
        request, expected = _validation_bound_case(largest)
        check(request, expected)


def test_detail_no_echo():
    for request, expected in _validation_errors():
        check(request, expected)
    for request_name, expected_name in CASES:
        expected = load_fixture(expected_name)
        if expected["status"] == "error":
            check(load_fixture(request_name), expected)
