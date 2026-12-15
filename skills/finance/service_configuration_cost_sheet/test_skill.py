"""Tests for the service configuration cost sheet."""

import ast
import copy
import decimal
import json
import os
import re
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

import jsonschema
import pytest
import yaml

from . import skill
from .skill import MANIFEST, PARAMETERS, ServiceConfigurationCostSheetSkill

BUNDLE = Path(__file__).parent
FIXTURES = Path(__file__).parent / "fixtures"
SKILL = ServiceConfigurationCostSheetSkill()
CASES = (
    ("exclusive_tax_params.json", "expected_exclusive_tax.json"),
    ("inclusive_tax_conversion_params.json", "expected_inclusive_tax_conversion.json"),
    ("zero_net_total_params.json", "expected_zero_net_total.json"),
    ("unknown_tax_mode_params.json", "expected_unknown_tax_mode.json"),
    ("impossible_request_date_params.json", "expected_impossible_request_date.json"),
    ("negative_unit_price_params.json", "expected_negative_unit_price.json"),
    (
        "repeated_configuration_sku_params.json",
        "expected_repeated_configuration_sku.json",
    ),
    (
        "lists_sharing_effective_date_params.json",
        "expected_lists_sharing_effective_date.json",
    ),
    (
        "jurisdiction_without_setting_params.json",
        "expected_jurisdiction_without_setting.json",
    ),
    ("date_before_every_list_params.json", "expected_date_before_every_list.json"),
    (
        "factor_not_one_same_currency_params.json",
        "expected_factor_not_one_same_currency.json",
    ),
    (
        "item_without_line_in_force_params.json",
        "expected_item_without_line_in_force.json",
    ),
    (
        "extended_price_above_bound_params.json",
        "expected_extended_price_above_bound.json",
    ),
    (
        "missing_setting_and_no_list_in_force_params.json",
        "expected_missing_setting_and_no_list_in_force.json",
    ),
)
FIRST_REQUEST = "exclusive_tax_params.json"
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


def base_request(
    *,
    price="100",
    cost="25",
    quantity="1",
    tax="0",
    mode="exclusive",
    factor="1",
    list_currency="USD",
    net_floor="0",
    margin_floor="0",
):
    return {
        "action": "build_cost_sheet",
        "request_date": "2026-06-30",
        "jurisdiction_code": "XA",
        "configuration": [{"sku": "setup", "quantity": quantity}],
        "price_lists": [
            {
                "version_label": "current",
                "effective_from": "2026-01-01",
                "currency": list_currency,
                "lines": [
                    {
                        "line_id": "setup-line",
                        "sku": "setup",
                        "unit_price": price,
                        "unit_cost": cost,
                    },
                ],
            },
        ],
        "jurisdiction_rules": [
            {
                "jurisdiction_code": "XA",
                "currency": "USD",
                "exchange_factor": factor,
                "tax_percent": tax,
                "tax_mode": mode,
            },
        ],
        "thresholds": {
            "minimum_net_amount": net_floor,
            "minimum_margin_percent": margin_floor,
        },
    }


def sheet(
    unit_price="100.0000",
    extended_price="100.00",
    extended_cost="25.00",
    *,
    quantity="1",
    net="100.00",
    tax="0.00",
    gross="100.00",
    margin="75.00",
    mode="exclusive",
    flags=(),
):
    return {
        "status": "completed",
        "price_list_version": "current",
        "price_list_effective_from": "2026-01-01",
        "currency": "USD",
        "tax_mode": mode,
        "components": [
            {
                "line_id": "setup-line",
                "sku": "setup",
                "quantity": quantity,
                "unit_price": unit_price,
                "extended_price": extended_price,
                "extended_cost": extended_cost,
            },
        ],
        "net_total": net,
        "tax_amount": tax,
        "gross_total": gross,
        "total_cost": extended_cost,
        "margin_percent": margin,
        "flags": list(flags),
    }


def flag(code, value, threshold):
    return {"code": code, "value": value, "threshold": threshold}


def test_exclusive_tax_with_middle_list_in_force_gives_sheet():
    request = load_fixture("exclusive_tax_params.json")
    expected = load_fixture("expected_exclusive_tax.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_inclusive_tax_with_conversion_flags_both_floors():
    request = load_fixture("inclusive_tax_conversion_params.json")
    expected = load_fixture("expected_inclusive_tax_conversion.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_zero_net_total_gives_null_margin_and_flag():
    request = load_fixture("zero_net_total_params.json")
    expected = load_fixture("expected_zero_net_total.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_unknown_tax_mode_is_invalid_request():
    request = load_fixture("unknown_tax_mode_params.json")
    expected = load_fixture("expected_unknown_tax_mode.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_impossible_request_date_is_invalid_date():
    request = load_fixture("impossible_request_date_params.json")
    expected = load_fixture("expected_impossible_request_date.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_negative_unit_price_is_invalid_amount():
    request = load_fixture("negative_unit_price_params.json")
    expected = load_fixture("expected_negative_unit_price.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_repeated_configuration_sku_is_duplicate_identifier():
    request = load_fixture("repeated_configuration_sku_params.json")
    expected = load_fixture("expected_repeated_configuration_sku.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_lists_sharing_effective_date_give_ambiguous_price_list():
    request = load_fixture("lists_sharing_effective_date_params.json")
    expected = load_fixture("expected_lists_sharing_effective_date.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_jurisdiction_without_setting_is_not_configured():
    request = load_fixture("jurisdiction_without_setting_params.json")
    expected = load_fixture("expected_jurisdiction_without_setting.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_date_before_every_list_has_no_list_in_force():
    request = load_fixture("date_before_every_list_params.json")
    expected = load_fixture("expected_date_before_every_list.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_factor_not_one_for_same_currency_is_mismatch():
    request = load_fixture("factor_not_one_same_currency_params.json")
    expected = load_fixture("expected_factor_not_one_same_currency.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_item_without_line_in_force_is_price_line_missing():
    request = load_fixture("item_without_line_in_force_params.json")
    expected = load_fixture("expected_item_without_line_in_force.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_extended_price_above_magnitude_bound_is_out_of_range():
    request = load_fixture("extended_price_above_bound_params.json")
    expected = load_fixture("expected_extended_price_above_bound.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_missing_setting_and_no_list_in_force_gives_earlier_code():
    request = load_fixture("missing_setting_and_no_list_in_force_params.json")
    expected = load_fixture("expected_missing_setting_and_no_list_in_force.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


PINS = (
    (
        "",
        (
            "Builds the cost sheet of a configured service bundle from the price lists "
            "and jurisdiction settings in the request."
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
            "From one request that carries a service configuration, candidate price "
            "lists, jurisdiction settings and two floor values, the skill selects the "
            "price list in force on the request date and the setting of the requested "
            "jurisdiction, prices every configuration item from its line in that list, "
            "converts each price and cost into the setting's currency, totals them "
            "under the setting's tax mode, computes the margin percentage, and flags "
            "each floor that the sheet breaches and a margin that cannot be computed."
        ),
        (("manifest.yaml", "description"),),
    ),
    (
        "",
        "A breached floor is a flag on a returned sheet, never an error.",
        (
            ("manifest.yaml", "description"),
            ("manifest.yaml", "constitution[1]"),
        ),
    ),
    (
        "",
        "The skill never changes its request and returns no copy of any price list.",
        (
            ("manifest.yaml", "description"),
            ("manifest.yaml", "constitution[2]"),
        ),
    ),
    (
        "",
        (
            "The only action is `build_cost_sheet`: validate the request, resolve the "
            "list in force and the jurisdiction setting, price every configuration "
            "item, total, compute the margin and the flags, and return the sheet."
        ),
        (),
    ),
    (
        "- ",
        (
            "To gather price lists, jurisdiction settings or floor values, or to keep "
            "them current: the skill fetches nothing."
        ),
        (),
    ),
    (
        "- ",
        (
            "To apply a discount, negotiate, approve or route a sheet, or to turn it "
            "into a customer document: those steps belong to the caller."
        ),
        (),
    ),
    (
        "- ",
        "To store a sheet: the caller stores the returned sheet.",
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
        "The seven top-level fields:",
        (),
    ),
    (
        "- `action`: ",
        "The action to run; the only value is build_cost_sheet.",
        (
            ("manifest.yaml", "parameters.action.description"),
            ("schemas/request.schema.json", "/properties/action/description"),
            ("skill.py", "PARAMETERS.action.description"),
        ),
    ),
    (
        "- `request_date`: ",
        (
            "The date the sheet is priced for, as YYYY-MM-DD; the price list in force "
            "on this date applies."
        ),
        (
            ("manifest.yaml", "parameters.request_date.description"),
            ("schemas/request.schema.json", "/properties/request_date/description"),
            ("skill.py", "PARAMETERS.request_date.description"),
        ),
    ),
    (
        "- `jurisdiction_code`: ",
        "The two-letter code of the jurisdiction whose setting applies.",
        (
            ("manifest.yaml", "parameters.jurisdiction_code.description"),
            (
                "schemas/request.schema.json",
                "/properties/jurisdiction_code/description",
            ),
            ("skill.py", "PARAMETERS.jurisdiction_code.description"),
        ),
    ),
    (
        "- `configuration`: ",
        (
            "The configured items, 1 to 200 objects of sku and quantity; the sheet "
            "keeps this order."
        ),
        (
            ("manifest.yaml", "parameters.configuration.description"),
            ("schemas/request.schema.json", "/properties/configuration/description"),
            ("skill.py", "PARAMETERS.configuration.description"),
        ),
    ),
    (
        "- `price_lists`: ",
        (
            "The candidate price lists, 1 to 50 objects of version_label, "
            "effective_from, currency and lines."
        ),
        (
            ("manifest.yaml", "parameters.price_lists.description"),
            ("schemas/request.schema.json", "/properties/price_lists/description"),
            ("skill.py", "PARAMETERS.price_lists.description"),
        ),
    ),
    (
        "- `jurisdiction_rules`: ",
        (
            "The jurisdiction settings, 1 to 100 objects of jurisdiction_code, "
            "currency, exchange_factor, tax_percent and tax_mode."
        ),
        (
            ("manifest.yaml", "parameters.jurisdiction_rules.description"),
            (
                "schemas/request.schema.json",
                "/properties/jurisdiction_rules/description",
            ),
            ("skill.py", "PARAMETERS.jurisdiction_rules.description"),
        ),
    ),
    (
        "- `thresholds`: ",
        (
            "The two floors, minimum_net_amount and minimum_margin_percent, compared "
            "with the sheet."
        ),
        (
            ("manifest.yaml", "parameters.thresholds.description"),
            ("schemas/request.schema.json", "/properties/thresholds/description"),
            ("skill.py", "PARAMETERS.thresholds.description"),
        ),
    ),
    (
        "",
        (
            "Grammars:\n\n- Date: `^[0-9]{4}-[0-9]{2}-[0-9]{2}$`, and the year, month "
            "and day must name a calendar date (year 1 to 9999).\n- Identifier (`sku`, "
            "`line_id`): `^[A-Za-z0-9][A-Za-z0-9._-]{0,39}$`.\n- Version label: "
            "`^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$`.\n- Currency: `^[A-Z]{3}$`. "
            "Jurisdiction code: `^[A-Z]{2}$`.\n- Quantity: "
            "`^(0|[1-9][0-9]{0,6})(\\.[0-9]{1,3})?$`, above zero.\n- Unit amount "
            "(`unit_price`, `unit_cost`): `^(0|[1-9][0-9]{0,11})(\\.[0-9]{1,4})?$`.\n- "
            "Money (`minimum_net_amount`): `^(0|[1-9][0-9]{0,11})(\\.[0-9]{1,2})?$`.\n"
            "- Factor (`exchange_factor`): `^(0|[1-9][0-9]{0,5})(\\.[0-9]{1,8})?$`, "
            "above zero.\n- Tax percent: `^(0|[1-9][0-9]{0,2})(\\.[0-9]{1,4})?$`, at "
            "most 100.\n- Floor percent (`minimum_margin_percent`): "
            "`^(0|[1-9][0-9]{0,2})(\\.[0-9]{1,2})?$`, at most 100."
        ),
        (),
    ),
    (
        "",
        (
            "Every field, in the order the checks take them:\n\n| Field | Type | Rules "
            "|\n| :-- | :-- | :-- |\n| `action` | string | `build_cost_sheet` |\n| "
            "`request_date` | string | date grammar |\n| `jurisdiction_code` | string "
            "| jurisdiction code grammar |\n| `configuration` | array | 1 to 200 "
            "objects; the sheet keeps this order |\n| `configuration[].sku` | string | "
            "identifier grammar; unique within `configuration` |\n| "
            "`configuration[].quantity` | string | quantity grammar |\n| `price_lists` "
            "| array | 1 to 50 objects |\n| `price_lists[].version_label` | string | "
            "version label grammar; unique across lists |\n| "
            "`price_lists[].effective_from` | string | date grammar; no two lists "
            "share a date |\n| `price_lists[].currency` | string | currency grammar |\n"
            "| `price_lists[].lines` | array | 1 to 500 objects |\n| "
            "`price_lists[].lines[].line_id` | string | identifier grammar; unique "
            "within its list |\n| `price_lists[].lines[].sku` | string | identifier "
            "grammar; unique within its list |\n| `price_lists[].lines[].unit_price` | "
            "string | unit amount grammar, in the list's currency |\n| "
            "`price_lists[].lines[].unit_cost` | string | unit amount grammar, in the "
            "list's currency |\n| `jurisdiction_rules` | array | 1 to 100 objects |\n| "
            "`jurisdiction_rules[].jurisdiction_code` | string | jurisdiction code "
            "grammar; unique across entries |\n| `jurisdiction_rules[].currency` | "
            "string | currency grammar; the currency of the sheet when this setting "
            "applies |\n| `jurisdiction_rules[].exchange_factor` | string | factor "
            "grammar |\n| `jurisdiction_rules[].tax_percent` | string | tax percent "
            "grammar |\n| `jurisdiction_rules[].tax_mode` | string | `exclusive` or "
            "`inclusive` |\n| `thresholds` | object | exactly the two keys below |\n| "
            "`thresholds.minimum_net_amount` | string | money grammar, in the sheet "
            "currency |\n| `thresholds.minimum_margin_percent` | string | floor "
            "percent grammar |"
        ),
        (),
    ),
    (
        "",
        (
            "The exchange factor is read as units of the jurisdiction currency per one "
            "unit of the applied list's currency. A jurisdiction without tax is "
            "written with rate `0` in either mode."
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
            "The price list in force is the supplied list whose `effective_from` is "
            "the greatest date that does not fall after `request_date`. The setting is "
            "the one whose `jurisdiction_code` equals the request's "
            "`jurisdiction_code`. Each configuration item is priced from the line of "
            "the list in force that has the same `sku`."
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
            "Rounding to two or four places is half up: a tie rounds away from zero."
        ),
        (),
    ),
    (
        "",
        (
            "For an item with quantity q whose line has unit price p and unit cost c, "
            "and a setting with exchange factor f and tax rate t:\n\n| Figure | Rule "
            "|\n| :-- | :-- |\n| component `unit_price` | p times f, rounded to four "
            "places |\n| component `extended_price` | q times p times f, rounded once "
            "to two places from the exact product |\n| component `extended_cost` | q "
            "times c times f, rounded once to two places from the exact product |\n| S "
            "| the sum of the components' `extended_price` |\n| `total_cost` | the sum "
            "of the components' `extended_cost` |\n| `exclusive` mode | `net_total` is "
            "S; `tax_amount` is S times t divided by 100, rounded to two places; "
            "`gross_total` is `net_total` plus `tax_amount` |\n| `inclusive` mode | "
            "`gross_total` is S; `tax_amount` is S times t divided by (100 plus t), "
            "rounded to two places; `net_total` is `gross_total` minus `tax_amount` |\n"
            "| `margin_percent` | (`net_total` minus `total_cost`) times 100 divided "
            "by `net_total`, rounded to two places, when `net_total` is not zero; null "
            "when `net_total` is zero |"
        ),
        (),
    ),
    (
        "",
        (
            "Each division is computed to 60 significant digits and then rounded to "
            "its stated places. The margin may be negative."
        ),
        (),
    ),
    (
        "",
        (
            "The flags form a closed list. Each row of the table below whose condition "
            "holds gives one object of `code`, `value` and `threshold`, in the order "
            "of the table; the list is empty when no condition holds. Thresholds are "
            "rendered with two decimals.\n\n| Flag code | Condition | `value` | "
            "`threshold` |\n| :-- | :-- | :-- | :-- |\n| `NET_BELOW_FLOOR` | "
            "`net_total` is strictly less than `minimum_net_amount` | `net_total` | "
            "`minimum_net_amount` |\n| `MARGIN_BELOW_FLOOR` | `margin_percent` is not "
            "null and, as rounded, strictly less than `minimum_margin_percent` | "
            "`margin_percent` | `minimum_margin_percent` |\n| `MARGIN_NOT_COMPUTABLE` "
            "| `net_total` is zero | null | `minimum_margin_percent` |"
        ),
        (),
    ),
    (
        "",
        "A figure equal to its floor is not a breach.",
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
            "completed for a sheet, or error for a contract violation or an unexpected "
            "internal fault (INTERNAL_ERROR)."
        ),
        (("manifest.yaml", "outputs.status.description"),),
    ),
    (
        "- `price_list_version`: ",
        "The version_label of the price list in force.",
        (("manifest.yaml", "outputs.price_list_version.description"),),
    ),
    (
        "- `price_list_effective_from`: ",
        "The effective date of the price list in force, as YYYY-MM-DD.",
        (("manifest.yaml", "outputs.price_list_effective_from.description"),),
    ),
    (
        "- `currency`: ",
        (
            "The currency of the selected jurisdiction setting; every amount of the "
            "sheet is in it."
        ),
        (("manifest.yaml", "outputs.currency.description"),),
    ),
    (
        "- `tax_mode`: ",
        (
            "The tax mode of the setting: exclusive when the extended prices are net, "
            "inclusive when they are gross."
        ),
        (("manifest.yaml", "outputs.tax_mode.description"),),
    ),
    (
        "- `components`: ",
        (
            "One object per configuration item, in configuration order: line_id of the "
            "matched line, sku, quantity as supplied, unit_price converted with four "
            "decimals, extended_price and extended_cost with two decimals."
        ),
        (("manifest.yaml", "outputs.components.description"),),
    ),
    (
        "- `net_total`: ",
        "The net total, with two decimals.",
        (("manifest.yaml", "outputs.net_total.description"),),
    ),
    (
        "- `tax_amount`: ",
        "The tax amount, with two decimals.",
        (("manifest.yaml", "outputs.tax_amount.description"),),
    ),
    (
        "- `gross_total`: ",
        "The gross total, with two decimals.",
        (("manifest.yaml", "outputs.gross_total.description"),),
    ),
    (
        "- `total_cost`: ",
        "The total of the extended costs, with two decimals.",
        (("manifest.yaml", "outputs.total_cost.description"),),
    ),
    (
        "- `margin_percent`: ",
        (
            "The margin percentage with two decimals, or null when the net total is "
            "zero."
        ),
        (("manifest.yaml", "outputs.margin_percent.description"),),
    ),
    (
        "- `flags`: ",
        (
            "Each floor the sheet breaches and a margin that cannot be computed, in "
            "the fixed flag order; empty when there is neither."
        ),
        (("manifest.yaml", "outputs.flags.description"),),
    ),
    (
        "",
        (
            "Amounts are rendered in fixed-point notation with exactly the stated "
            "number of decimals, no exponent, no thousands separator, a leading `-` "
            "when negative, and no sign on a zero."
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
            "`price_lists[0].lines[2].unit_price` (indexes count from 0); `path` is "
            "left out when no single value fails. For `INTERNAL_ERROR`, DETAIL is "
            '`{"reason": "internal_error", "exception": NAME}`, where NAME is '
            "the class name of the unexpected exception. No sheet field is returned "
            "with an error, and a detail never echoes input text."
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
            "`INVALID_REQUEST` | 1 | the request is not an object; `action` is absent, "
            "not a string or not `build_cost_sheet`; a key is unknown or a required "
            "key is missing at any level; a value has the wrong JSON type; an array "
            "count is outside its bounds; an identifier, version label, currency or "
            "jurisdiction code fails its grammar; a `tax_mode` is outside the two "
            "modes | `wrong_type`, `missing_field`, `unknown_field`, "
            "`count_out_of_bounds`, `invalid_value` |\n| `INVALID_DATE` | 2 | "
            "`request_date`, then each `effective_from`, fails the date grammar or "
            "names no calendar date | `invalid_date` |\n| `INVALID_AMOUNT` | 3 | a "
            "quantity, unit amount, factor, tax percent, money or floor percent fails "
            "its grammar, or a quantity or factor is not above zero, or a percent is "
            "above 100 | `invalid_amount`, `not_above_zero`, `above_limit` |\n| "
            "`DUPLICATE_IDENTIFIER` | 4 | a `sku` twice in `configuration`; a "
            "`version_label` twice across lists; a `line_id` or a `sku` twice within "
            "one list; a `jurisdiction_code` twice across settings, checked in that "
            "order | `duplicate_value` |\n| `AMBIGUOUS_PRICE_LIST` | 5 | two supplied "
            "lists carry the same `effective_from` | `shared_effective_date` |\n| "
            "`JURISDICTION_NOT_CONFIGURED` | 6 | no setting has the requested "
            "`jurisdiction_code` | `no_setting` |\n| `NO_PRICE_LIST_IN_FORCE` | 7 | "
            "every supplied list starts after `request_date` | `no_list_in_force` |\n| "
            "`EXCHANGE_FACTOR_MISMATCH` | 8 | the list in force and the setting have "
            "the same currency and the factor is not equal to 1 | `factor_not_one` |\n"
            "| `PRICE_LINE_MISSING` | 9 | a configuration item, the first in "
            "configuration order, whose `sku` has no line in the list in force | "
            "`no_line` |\n| `VALUE_OUT_OF_RANGE` | 10 | a component unit price, "
            "extended amount or total reaches 10^15 in absolute value, or a decimal "
            "operation signals an invalid operation, a division by zero or an overflow "
            "| `magnitude_bound`, `decimal_signal` |\n| `INTERNAL_ERROR` | - | an "
            "unexpected fault | `internal_error` |"
        ),
        (),
    ),
    (
        "",
        (
            "Within one check, the request is read in the order of the field table: "
            "top-level fields in table order, the entries of an array by index, and "
            "the keys of an entry in table order. The request must first be an object, "
            "and `action` is checked next. In each object, an unknown key is reported "
            "before the listed keys are checked. An array's type and count are checked "
            "before its entries."
        ),
        (),
    ),
    (
        "",
        (
            "Paths by check: `wrong_type`, `missing_field`, `count_out_of_bounds`, "
            "`invalid_value`, `invalid_date`, `invalid_amount`, `not_above_zero` and "
            "`above_limit` name the field that fails; `unknown_field` names the object "
            "that holds the unknown key, as in `price_lists[0].lines[0]`, never the "
            "key itself, and has no path when the key is at the top level of the "
            "request; `duplicate_value` names the first entry, by index, whose value "
            "repeats an earlier entry's, and within one list the line identifiers are "
            "checked before the skus; `shared_effective_date` names the "
            "`effective_from` of the first list, by index, whose date repeats an "
            "earlier list's; `no_setting` names `jurisdiction_code`; "
            "`no_list_in_force` names `request_date`; `factor_not_one` names the "
            "`exchange_factor` of the selected setting; `no_line` names the `sku` of "
            "the item; `magnitude_bound` names the configuration item, as in "
            "`configuration[1]`, for a component figure, and has no path for a total; "
            "a request that is not an object, and `decimal_signal`, have no path."
        ),
        (),
    ),
    (
        "",
        (
            "The magnitude bound is checked on each figure as it is computed: for each "
            "item in configuration order, its converted unit price, extended price and "
            "extended cost; then the net total, the tax amount, the gross total and "
            "the total cost."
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

from skills.finance.service_configuration_cost_sheet.skill import (
    ServiceConfigurationCostSheetSkill,
)

skill = ServiceConfigurationCostSheetSkill()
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
    assert info["serves_dwa"] == {"onet_release": "31.0", "ids": ["4.A.2.b.1.a.7"]}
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
            assert spec["enum"] == ["build_cost_sheet"]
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
    assert card["name"] == "Service Configuration Cost Sheet"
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


CONFIG = ("configuration", 0)
PRICE_LIST = ("price_lists", 0)
LINE = (*PRICE_LIST, "lines", 0)
RULE = ("jurisdiction_rules", 0)
THRESHOLDS = ("thresholds",)


def field_path(path):
    result = ""
    for part in path:
        if isinstance(part, int):
            result += "[%d]" % part
        else:
            result += ("." if result else "") + part
    return result or None


def edited_error(edits, code, reason, path):
    return changed(base_request(), edits), error(code, reason, path)


def shape_cases():
    cases = [
        (None, error("INVALID_REQUEST", "wrong_type")),
        ([], error("INVALID_REQUEST", "wrong_type")),
        (True, error("INVALID_REQUEST", "wrong_type")),
        ("unknown request", error("INVALID_REQUEST", "wrong_type")),
        (15, error("INVALID_REQUEST", "wrong_type")),
    ]
    objects = [
        ((), base_request()),
        (CONFIG, base_request()["configuration"][0]),
        (PRICE_LIST, base_request()["price_lists"][0]),
        (LINE, base_request()["price_lists"][0]["lines"][0]),
        (RULE, base_request()["jurisdiction_rules"][0]),
        (THRESHOLDS, base_request()["thresholds"]),
    ]
    for path, value in objects:
        cases.append(
            edited_error(
                [((*path, "extra\n.attribute"), "private payload")],
                "INVALID_REQUEST",
                "unknown_field",
                field_path(path),
            )
        )
        for key, specimen in value.items():
            field = (*path, key)
            cases.append(
                edited_error(
                    [(field, REMOVE)],
                    "INVALID_REQUEST",
                    "missing_field",
                    field_path(field),
                )
            )
            for bad in (None, True, 23, "wrong", [], {}):
                if type(specimen) is not type(bad):
                    cases.append(
                        edited_error(
                            [(field, bad)],
                            "INVALID_REQUEST",
                            "wrong_type",
                            field_path(field),
                        )
                    )
        if path and isinstance(path[-1], int):
            for bad in (None, True, 23, "wrong", []):
                cases.append(
                    edited_error(
                        [(path, bad)],
                        "INVALID_REQUEST",
                        "wrong_type",
                        field_path(path),
                    )
                )
    return cases


def invalid_value_cases():
    inputs = [
        (("action",), ("price",)),
        (("jurisdiction_code",), ("Xa", "XAA", "X", "XA\n", "ＸＡ")),
        ((*CONFIG, "sku"), ("", "-setup", "a" * 41, "setup\n", "sétup")),
        ((*PRICE_LIST, "version_label"), ("", "-current", "v" * 33, "current\n")),
        ((*PRICE_LIST, "currency"), ("US", "usD", "USDD", "USD\n")),
        ((*LINE, "line_id"), ("", "-line", "a" * 41, "line\n")),
        ((*LINE, "sku"), ("", "-setup", "a" * 41, "setup\n")),
        ((*RULE, "jurisdiction_code"), ("Xa", "XAA", "X", "XA\n")),
        ((*RULE, "currency"), ("US", "usD", "USDD", "USD\n")),
        ((*RULE, "tax_mode"), ("other", "exclusive\n")),
    ]
    return [
        edited_error(
            [(path, bad)], "INVALID_REQUEST", "invalid_value", field_path(path)
        )
        for path, values in inputs
        for bad in values
    ]


def date_amount_cases():
    cases = []
    for path in (("request_date",), (*PRICE_LIST, "effective_from")):
        for bad in ("2026-02-30", "0000-01-01", "2026-1-01", "2026-03-01\n"):
            cases.append(
                edited_error(
                    [(path, bad)],
                    "INVALID_DATE",
                    "invalid_date",
                    field_path(path),
                )
            )
    fields = [
        ((*CONFIG, "quantity"), 7, 3, "not_above_zero"),
        ((*LINE, "unit_price"), 12, 4, None),
        ((*LINE, "unit_cost"), 12, 4, None),
        ((*RULE, "exchange_factor"), 6, 8, "not_above_zero"),
        ((*RULE, "tax_percent"), 3, 4, "above_limit"),
        ((*THRESHOLDS, "minimum_net_amount"), 12, 2, None),
        ((*THRESHOLDS, "minimum_margin_percent"), 3, 2, "above_limit"),
    ]
    for path, integer, fraction, boundary_reason in fields:
        for bad in (
            "9" * (integer + 1),
            "1." + "2" * (fraction + 1),
            "0\n",
            "01",
            "+1",
            "-1",
            "1e1",
            ".5",
            "１",
        ):
            cases.append(
                edited_error(
                    [(path, bad)],
                    "INVALID_AMOUNT",
                    "invalid_amount",
                    field_path(path),
                )
            )
        if boundary_reason:
            bad = "0.0" if boundary_reason == "not_above_zero" else "100.01"
            cases.append(
                edited_error(
                    [(path, bad)],
                    "INVALID_AMOUNT",
                    boundary_reason,
                    field_path(path),
                )
            )
    return cases


def count_entries(path, length):
    base = base_request()
    if path == ("configuration",):
        return [{"sku": "item-%d" % i, "quantity": "1"} for i in range(length)]
    if path == ("price_lists",):
        first = base["price_lists"][0]
        start = date(2026, 1, 1)
        return [
            dict(
                first,
                version_label="price-%d" % i,
                effective_from=(start + timedelta(days=i)).isoformat(),
            )
            for i in range(length)
        ]
    if path == (*PRICE_LIST, "lines"):
        return [
            {
                "sku": "item-%d" % i,
                "line_id": "line-%d" % i,
                "unit_price": "100",
                "unit_cost": "25",
            }
            for i in range(length)
        ]
    first = base["jurisdiction_rules"][0]
    alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    return [
        dict(first, jurisdiction_code="WXYZ"[i // 26] + alphabet[i % 26])
        for i in range(length)
    ]


ARRAY_LIMITS = {
    ("configuration",): 200,
    ("price_lists",): 50,
    (*PRICE_LIST, "lines"): 500,
    ("jurisdiction_rules",): 100,
}


def count_cases():
    return [
        edited_error(
            [(path, count_entries(path, size))],
            "INVALID_REQUEST",
            "count_out_of_bounds",
            field_path(path),
        )
        for path, largest in ARRAY_LIMITS.items()
        for size in (0, largest + 1)
    ]


def count_controls():
    for path, largest in ARRAY_LIMITS.items():
        for size in (1, largest):
            entries = count_entries(path, size)
            edits = [(path, entries)]
            expected = sheet()
            if path == ("configuration",):
                edits.append(
                    (
                        (*PRICE_LIST, "lines"),
                        count_entries((*PRICE_LIST, "lines"), size),
                    )
                )
                expected["components"] = [
                    dict(
                        expected["components"][0],
                        sku="item-%d" % i,
                        line_id="line-%d" % i,
                    )
                    for i in range(size)
                ]
                for field in ("net_total", "gross_total"):
                    expected[field] = "%d.00" % (size * 100)
                expected["total_cost"] = "%d.00" % (size * 25)
            elif path == ("price_lists",):
                expected["price_list_version"] = entries[-1]["version_label"]
                expected["price_list_effective_from"] = entries[-1]["effective_from"]
            elif path == (*PRICE_LIST, "lines"):
                edits.append(((*CONFIG, "sku"), "item-0"))
                expected["components"][0] = dict(
                    expected["components"][0],
                    sku="item-0",
                    line_id="line-0",
                )
            else:
                edits.append((("jurisdiction_code",), entries[-1]["jurisdiction_code"]))
            yield changed(base_request(), edits), expected


def grammar_controls():
    for sku in ("a", "x" * 40):
        for version in ("v", "v" * 32):
            for line_id in ("l", "l" * 40):
                request = changed(
                    base_request(),
                    [
                        ((*CONFIG, "sku"), sku),
                        ((*LINE, "sku"), sku),
                        ((*LINE, "line_id"), line_id),
                        ((*PRICE_LIST, "version_label"), version),
                    ],
                )
                result = sheet()
                result["components"][0].update({"sku": sku, "line_id": line_id})
                result["price_list_version"] = version
                yield request, result
    net_flag = flag("NET_BELOW_FLOOR", "0.00", "999999999999.99")
    no_margin = flag("MARGIN_NOT_COMPUTABLE", None, "100.00")
    request = base_request(
        price="0",
        cost="0",
        quantity="9999999.999",
        tax="100.0000",
        mode="inclusive",
        factor="999999.99999999",
        list_currency="EUR",
        net_floor="999999999999.99",
        margin_floor="100.00",
    )
    yield request, sheet(
        "0.0000",
        "0.00",
        "0.00",
        quantity="9999999.999",
        net="0.00",
        gross="0.00",
        margin=None,
        mode="inclusive",
        flags=(net_flag, no_margin),
    )
    yield base_request(
        price="999999999999.9999", cost="999999999999.9999", quantity="0.001"
    ), sheet(
        "999999999999.9999",
        "1000000000.00",
        "1000000000.00",
        quantity="0.001",
        net="1000000000.00",
        gross="1000000000.00",
        margin="0.00",
    )
    yield base_request(factor="0.00000001", list_currency="EUR"), sheet(
        "0.0000",
        "0.00",
        "0.00",
        net="0.00",
        gross="0.00",
        margin=None,
        flags=(flag("MARGIN_NOT_COMPUTABLE", None, "0.00"),),
    )


def duplicate_cases():
    request = base_request()
    item = request["configuration"][0]
    listing = request["price_lists"][0]
    line = listing["lines"][0]
    setting = request["jurisdiction_rules"][0]
    return [
        edited_error(
            [(("configuration",), [item, item])],
            "DUPLICATE_IDENTIFIER",
            "duplicate_value",
            "configuration[1].sku",
        ),
        edited_error(
            [(("price_lists",), [listing, dict(listing, effective_from="2025-01-01")])],
            "DUPLICATE_IDENTIFIER",
            "duplicate_value",
            "price_lists[1].version_label",
        ),
        edited_error(
            [((*PRICE_LIST, "lines"), [line, dict(line, sku="extra")])],
            "DUPLICATE_IDENTIFIER",
            "duplicate_value",
            "price_lists[0].lines[1].line_id",
        ),
        edited_error(
            [((*PRICE_LIST, "lines"), [line, dict(line, line_id="extra-line")])],
            "DUPLICATE_IDENTIFIER",
            "duplicate_value",
            "price_lists[0].lines[1].sku",
        ),
        edited_error(
            [(("jurisdiction_rules",), [setting, setting])],
            "DUPLICATE_IDENTIFIER",
            "duplicate_value",
            "jurisdiction_rules[1].jurisdiction_code",
        ),
    ]


def stage_cases():
    request = base_request()
    item = request["configuration"][0]
    listing = request["price_lists"][0]
    return [
        (
            [((*RULE, "tax_mode"), "private mode")],
            error("INVALID_REQUEST", "invalid_value", "jurisdiction_rules[0].tax_mode"),
        ),
        (
            [(("request_date",), "2026-02-30")],
            error("INVALID_DATE", "invalid_date", "request_date"),
        ),
        (
            [((*CONFIG, "quantity"), "0")],
            error("INVALID_AMOUNT", "not_above_zero", "configuration[0].quantity"),
        ),
        (
            [(("configuration",), [item, item])],
            error("DUPLICATE_IDENTIFIER", "duplicate_value", "configuration[1].sku"),
        ),
        (
            [(("price_lists",), [listing, dict(listing, version_label="later")])],
            error(
                "AMBIGUOUS_PRICE_LIST",
                "shared_effective_date",
                "price_lists[1].effective_from",
            ),
        ),
        (
            [(("jurisdiction_code",), "XB")],
            error("JURISDICTION_NOT_CONFIGURED", "no_setting", "jurisdiction_code"),
        ),
        (
            [(("request_date",), "2025-12-31")],
            error("NO_PRICE_LIST_IN_FORCE", "no_list_in_force", "request_date"),
        ),
        (
            [((*RULE, "exchange_factor"), "2")],
            error(
                "EXCHANGE_FACTOR_MISMATCH",
                "factor_not_one",
                "jurisdiction_rules[0].exchange_factor",
            ),
        ),
        (
            [(("configuration",), [item, {"sku": "missing", "quantity": "1"}])],
            error("PRICE_LINE_MISSING", "no_line", "configuration[1].sku"),
        ),
        (
            [((*CONFIG, "quantity"), "1000000"), ((*LINE, "unit_price"), "1000000000")],
            error("VALUE_OUT_OF_RANGE", "magnitude_bound", "configuration[0]"),
        ),
    ]


def adjacent_cases():
    stages = stage_cases()
    for index in range(len(stages) - 1):
        earlier, prior_expected = stages[index]
        later, later_expected = stages[index + 1]
        if index == 2:
            invalid = dict(base_request()["configuration"][0], quantity="0")
            both = [(("configuration",), [invalid, invalid])]
        elif index == 8:
            configured = {"sku": "setup", "quantity": "1000000"}
            both = [
                (("configuration",), [configured, {"sku": "missing", "quantity": "1"}]),
                ((*LINE, "unit_price"), "1000000000"),
            ]
        else:
            both = [*later, *earlier]
        yield both, prior_expected, later, later_expected


def test_check_order():
    for both, prior_expected, _, _ in adjacent_cases():
        check(changed(base_request(), both), prior_expected)


def test_check_order_later_stage_alone():
    for _, _, later, later_expected in adjacent_cases():
        check(changed(base_request(), later), later_expected)


def test_within_stage_order_decides_path():
    request = base_request()
    for edits, reason, expected in (
        ([(("action",), "wrong"), (("extra",), "payload")], "invalid_value", "action"),
        ([(("request_date",), REMOVE), (("extra",), "payload")], "unknown_field", None),
        (
            [((*LINE, "line_id"), REMOVE), ((*LINE, "extra"), "payload")],
            "unknown_field",
            "price_lists[0].lines[0]",
        ),
        (
            [((*LINE, "line_id"), "-invalid"), ((*LINE, "sku"), 23)],
            "invalid_value",
            "price_lists[0].lines[0].line_id",
        ),
    ):
        check(changed(request, edits), error("INVALID_REQUEST", reason, expected))

    end = [((*PRICE_LIST, "effective_from"), "2026-13-01")]
    check(
        changed(request, [(("request_date",), "2026-02-30"), *end]),
        error("INVALID_DATE", "invalid_date", "request_date"),
    )
    check(
        changed(request, end),
        error("INVALID_DATE", "invalid_date", "price_lists[0].effective_from"),
    )

    numeric = [((*LINE, "unit_cost"), "-1"), ((*RULE, "tax_percent"), "101")]
    for edit, expected in [
        (
            [((*CONFIG, "quantity"), "0"), *numeric],
            error("INVALID_AMOUNT", "not_above_zero", "configuration[0].quantity"),
        ),
        (
            numeric,
            error(
                "INVALID_AMOUNT", "invalid_amount", "price_lists[0].lines[0].unit_cost"
            ),
        ),
        (
            numeric[1:],
            error("INVALID_AMOUNT", "above_limit", "jurisdiction_rules[0].tax_percent"),
        ),
    ]:
        check(changed(request, edit), expected)

    dupes = duplicate_cases()
    nested_list = copy.deepcopy(request["price_lists"][0])
    nested_list["lines"] *= 2
    mod = [
        (("configuration",), dupes[0][0]["configuration"]),
        (
            ("price_lists",),
            [nested_list, dict(nested_list, effective_from="2025-01-01")],
        ),
        (("jurisdiction_rules",), dupes[4][0]["jurisdiction_rules"]),
    ]
    for edits, expected in [
        (mod, dupes[0][1]),
        (mod[1:], dupes[1][1]),
        ([(("price_lists",), [nested_list]), mod[2]], dupes[2][1]),
        ([(("price_lists",), dupes[3][0]["price_lists"]), mod[2]], dupes[3][1]),
        (mod[2:], dupes[4][1]),
    ]:
        check(changed(request, edits), expected)

    missing = [
        {"sku": "second", "quantity": "1"},
        {"sku": "first", "quantity": "1"},
    ]
    check(
        changed(request, [(("configuration",), missing)]),
        error("PRICE_LINE_MISSING", "no_line", "configuration[0].sku"),
    )


def error_cases():
    stages = [
        (changed(base_request(), edits), expected) for edits, expected in stage_cases()
    ]
    return (
        shape_cases()
        + invalid_value_cases()
        + date_amount_cases()
        + count_cases()
        + duplicate_cases()
        + stages
    )


def test_error_conditions(monkeypatch):
    for request, expected in error_cases():
        check(request, expected)
    for request, expected in count_controls():
        check(request, expected)
    for request, expected in grammar_controls():
        check(request, expected)

    for signal in (decimal.InvalidOperation, decimal.DivisionByZero, decimal.Overflow):

        def fail(*args):
            raise signal

        with monkeypatch.context() as patch:
            patch.setattr(skill, "_check_magnitude", fail, raising=False)
            check(base_request(), error("VALUE_OUT_OF_RANGE", "decimal_signal"))


def test_detail_no_echo():
    for request, expected in error_cases():
        check(request, expected)
    for request, expected in CASES:
        if load_fixture(expected)["status"] == "error":
            check(load_fixture(request), load_fixture(expected))


def test_list_resolution():
    request = base_request()
    current = request["price_lists"][0]
    previous = dict(current, version_label="previous", effective_from="2025-01-01")
    future = dict(current, version_label="future", effective_from="2027-01-01")
    request["price_lists"] = [future, current, previous]
    for day, version, start in (
        ("2025-12-31", "previous", "2025-01-01"),
        ("2026-01-01", "current", "2026-01-01"),
        ("2026-12-31", "current", "2026-01-01"),
    ):
        expected = dict(
            sheet(), price_list_version=version, price_list_effective_from=start
        )
        check(dict(request, request_date=day), expected)


def test_tax_modes():
    check(base_request(), sheet())
    check(base_request(mode="inclusive"), sheet(mode="inclusive"))
    check(base_request(tax="20"), sheet(tax="20.00", gross="120.00"))
    check(
        base_request(price="120", tax="20", mode="inclusive"),
        sheet(
            "120.0000",
            "120.00",
            net="100.00",
            tax="20.00",
            gross="120.00",
            mode="inclusive",
        ),
    )
    check(
        base_request(price="0.03", cost="0", tax="20", mode="inclusive"),
        sheet(
            "0.0300",
            "0.03",
            "0.00",
            net="0.02",
            tax="0.01",
            gross="0.03",
            margin="100.00",
            mode="inclusive",
        ),
    )


def test_rounding():
    check(
        base_request(
            price="100.0001",
            cost="70.0001",
            quantity="200.000",
            list_currency="EUR",
            factor="0.5",
        ),
        sheet(
            "50.0001",
            "10000.01",
            "7000.01",
            quantity="200.000",
            net="10000.01",
            gross="10000.01",
            margin="30.00",
        ),
    )
    check(
        base_request(price="20.004", cost="10.004", quantity="1.250"),
        sheet(
            "20.0040",
            "25.01",
            "12.51",
            quantity="1.250",
            net="25.01",
            gross="25.01",
            margin="49.98",
        ),
    )
    check(
        base_request(price="200", cost="199.99"),
        sheet(
            "200.0000", "200.00", "199.99", net="200.00", gross="200.00", margin="0.01"
        ),
    )
    check(
        base_request(price="200", cost="200.01"),
        sheet(
            "200.0000",
            "200.00",
            "200.01",
            net="200.00",
            gross="200.00",
            margin="-0.01",
            flags=(flag("MARGIN_BELOW_FLOOR", "-0.01", "0.00"),),
        ),
    )
    check(
        base_request(price="1000000", cost="1000000.01"),
        sheet(
            "1000000.0000",
            "1000000.00",
            "1000000.01",
            net="1000000.00",
            gross="1000000.00",
            margin="0.00",
        ),
    )


def test_flags():
    a = flag("NET_BELOW_FLOOR", "100.00", "100.01")
    b = flag("MARGIN_BELOW_FLOOR", "75.00", "75.01")
    for net, margin, flags in (
        ("100.01", "0", (a,)),
        ("0", "75.01", (b,)),
        ("100.01", "75.01", (a, b)),
        ("100", "75", ()),
    ):
        check(base_request(net_floor=net, margin_floor=margin), sheet(flags=flags))
    check(
        base_request(price="200", cost="199.99", margin_floor="0.01"),
        sheet(
            "200.0000", "200.00", "199.99", net="200.00", gross="200.00", margin="0.01"
        ),
    )
    for floor, flags in (
        ("0", (flag("MARGIN_NOT_COMPUTABLE", None, "2.00"),)),
        (
            "1",
            (
                flag("NET_BELOW_FLOOR", "0.00", "1.00"),
                flag("MARGIN_NOT_COMPUTABLE", None, "2.00"),
            ),
        ),
    ):
        check(
            base_request(price="0", net_floor=floor, margin_floor="2"),
            sheet("0.0000", "0.00", net="0.00", gross="0.00", margin=None, flags=flags),
        )


def add_line(request, *, price, cost, quantity="1", sku="extra"):
    request["configuration"].append({"sku": sku, "quantity": quantity})
    request["price_lists"][0]["lines"].append(
        {
            "line_id": sku + "-line",
            "sku": sku,
            "unit_price": price,
            "unit_cost": cost,
        },
    )
    return request


def append_component(expected, unit, extended, cost, quantity="1"):
    expected["components"].append(
        {
            "line_id": "extra-line",
            "sku": "extra",
            "quantity": quantity,
            "unit_price": unit,
            "extended_price": extended,
            "extended_cost": cost,
        },
    )
    return expected


def test_magnitude_bound():
    component_error = error("VALUE_OUT_OF_RANGE", "magnitude_bound", "configuration[0]")
    total_error = error("VALUE_OUT_OF_RANGE", "magnitude_bound")
    check(
        base_request(
            price="2000000000",
            cost="0",
            list_currency="EUR",
            factor="500000",
            quantity="0.001",
        ),
        component_error,
    )
    check(
        base_request(
            price="1999999999.9999",
            cost="0",
            list_currency="EUR",
            factor="500000",
            quantity="0.001",
        ),
        sheet(
            "999999999999950.0000",
            "999999999999.95",
            "0.00",
            quantity="0.001",
            net="999999999999.95",
            gross="999999999999.95",
            margin="100.00",
        ),
    )
    check(
        base_request(price="1000000000", cost="0", quantity="1000000"), component_error
    )
    for quantity in ("1000000", "999999.999"):
        request = base_request(
            price="2000000000",
            cost="1000000000",
            quantity=quantity,
            mode="inclusive",
            tax="100",
        )
        # A separate cost case keeps the extended price in range.
        request["price_lists"][0]["lines"][0]["unit_price"] = "1"
        if quantity == "1000000":
            check(request, component_error)
        else:
            check(
                request,
                sheet(
                    "1.0000",
                    "1000000.00",
                    "999999999000000.00",
                    quantity=quantity,
                    net="500000.00",
                    tax="500000.00",
                    gross="1000000.00",
                    margin="-199999999700.00",
                    mode="inclusive",
                    flags=(flag("MARGIN_BELOW_FLOOR", "-199999999700.00", "0.00"),),
                ),
            )
    under = base_request(price="999999999999.9999", cost="0", quantity="1000")
    check(
        under,
        sheet(
            "999999999999.9999",
            "999999999999999.90",
            "0.00",
            quantity="1000",
            net="999999999999999.90",
            gross="999999999999999.90",
            margin="100.00",
        ),
    )
    check(add_line(copy.deepcopy(under), price="0.10", cost="0"), total_error)
    check(
        add_line(copy.deepcopy(under), price="0.09", cost="0"),
        append_component(
            sheet(
                "999999999999.9999",
                "999999999999999.90",
                "0.00",
                quantity="1000",
                net="999999999999999.99",
                gross="999999999999999.99",
                margin="100.00",
            ),
            "0.0900",
            "0.09",
            "0.00",
        ),
    )
    half = base_request(price="500000000000", cost="0", quantity="1000", tax="100")
    check(half, total_error)
    half["price_lists"][0]["lines"][0]["unit_price"] = "499999999999.9999"
    check(
        half,
        sheet(
            "499999999999.9999",
            "499999999999999.90",
            "0.00",
            quantity="1000",
            net="499999999999999.90",
            tax="499999999999999.90",
            gross="999999999999999.80",
            margin="100.00",
        ),
    )
    inclusive = base_request(
        price="999999999999.9999",
        cost="0",
        quantity="1000",
        tax="100",
        mode="inclusive",
    )
    check(
        add_line(inclusive, price="999999999999.9999", cost="0", quantity="1000"),
        total_error,
    )
    check(
        add_line(copy.deepcopy(inclusive), price="0.19", cost="0", sku="tail"),
        total_error,
    )
    under_cost = base_request(price="1", cost="999999999999.9999", quantity="1000")
    check(add_line(copy.deepcopy(under_cost), price="1", cost="0.10"), total_error)
    check(
        add_line(under_cost, price="1", cost="0.09"),
        append_component(
            dict(
                sheet(
                    "1.0000",
                    "1000.00",
                    "999999999999999.90",
                    quantity="1000",
                    net="1001.00",
                    gross="1001.00",
                    margin="-99900099899999.90",
                    flags=(flag("MARGIN_BELOW_FLOOR", "-99900099899999.90", "0.00"),),
                ),
                total_cost="999999999999999.99",
            ),
            "1.0000",
            "1.00",
            "0.09",
        ),
    )
