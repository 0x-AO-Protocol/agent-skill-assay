"""Bundle tests for finance/policy_bound_purchase_staging.

Every test is offline. The reference fixtures under fixtures/ are synthetic.
Expected record digests are rebuilt here from the published record definition
(SHA-256 of the canonical JSON of the order record), not read from the skill.
The tests read files inside this bundle only.
"""

import ast
import copy
import decimal
import hashlib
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
REGISTRY_ID = "finance/policy_bound_purchase_staging"
CARD_TITLE = "Policy-Bound Purchase Staging"
CLASS_NAME = "PolicyBoundPurchaseStagingSkill"

# Expected manifest values, held here so that the test reads no other bundle.
NORM_VERSION = "norms-1.0.0"
SERVED_DWAS = {"onet_release": "31.0", "ids": ["4.A.4.c.3.e.6"]}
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
    "order",
    "policy",
    "registration",
    "current_position_value",
    "approval",
)
OUTPUT_KEYS = (
    "status",
    "staging_status",
    "order_record",
    "record_sha256",
    "checks",
    "placement_performed",
    "approver_reference",
)
CHECK_NAMES = (
    "currency_match",
    "registration_in_force",
    "instrument_on_list",
    "order_value_cap",
    "position_cap",
)

# Reference fixtures: fixtures/<name>_params.json and fixtures/expected_<name>.json.
REFERENCE_FIXTURES = (
    "held_pending_approval",
    "signed_off_record",
    "exempt_practice_at_cap",
    "currency_mismatch",
    "exemption_reference_missing",
    "position_limit_exceeded",
    "sign_off_for_other_record",
    "zero_quantity",
    "instrument_not_permitted",
)
COMPLETED_FIXTURES = (
    "held_pending_approval",
    "signed_off_record",
    "exempt_practice_at_cap",
)
CARD_FIXTURE = "held_pending_approval"
HELD_DIGEST = "ec0d1a3e8da9c42b7282ac24fbdbcdf10d3af1b712e6bf6774c7eb1c61fb1e38"
HELD_RECORD = {
    "account_reference": "ACC-310",
    "currency": "USD",
    "instrument_id": "BND-0420",
    "order_value": "14760.00",
    "policy_reference": "POL-77",
    "quantity": "150",
    "registration_status": "registered",
    "resulting_position_value": "26760.00",
    "unit_price": "98.40",
}
LARGE = "999999999999999999.99999999"
MARKER = "ZQXMARKER"


def _load_json(*parts):
    with open(os.path.join(*parts), "r", encoding="utf-8") as handle:
        return json.load(handle)


def _params(name):
    return _load_json(FIXTURES_DIR, f"{name}_params.json")


def _expected(name):
    return _load_json(FIXTURES_DIR, f"expected_{name}.json")


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _digest(record):
    return hashlib.sha256(_canonical(record).encode("utf-8")).hexdigest()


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
    return skill_module.PolicyBoundPurchaseStagingSkill()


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
        else:
            target[path[-1]] = copy.deepcopy(value)
    return result


def _base():
    return _params("held_pending_approval")


def _wide_base():
    """The base request with both caps set to LARGE and a zero current position."""
    return _changed(
        _base(),
        (("policy", "max_order_value"), LARGE),
        (("policy", "max_position_value"), LARGE),
        (("current_position_value",), "0"),
    )


def _checks(*failed):
    return [{"name": name, "passed": name not in failed} for name in CHECK_NAMES]


def _assert_completed(result):
    assert result["status"] == "completed", result
    return result


def _assert_error(result, code, reason, field=None):
    assert result["status"] == "error", result
    assert result["error"]["code"] == code, result
    detail = result["error"]["detail"]
    assert detail["reason"] == reason, result
    assert detail.get("field") == field, result
    return detail


def _reversed_keys(value):
    """The same JSON value with every object's keys in reverse order."""
    if isinstance(value, dict):
        return {key: _reversed_keys(value[key]) for key in reversed(list(value))}
    if isinstance(value, list):
        return [_reversed_keys(item) for item in value]
    return value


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


def test_example_held_pending_approval(skill):
    result = _assert_completed(_run(skill, _params("held_pending_approval")))
    assert result == _expected("held_pending_approval")
    assert result["staging_status"] == "held_pending_approval"
    assert result["order_record"] == HELD_RECORD
    assert result["record_sha256"] == HELD_DIGEST
    assert "approver_reference" not in result


def test_example_signed_off_record_is_approved(skill):
    params = _params("signed_off_record")
    assert params["approval"]["record_sha256"] == HELD_DIGEST
    result = _assert_completed(_run(skill, params))
    assert result == _expected("signed_off_record")
    assert result["staging_status"] == "approved_for_placement"
    assert result["approver_reference"] == "PRAC-12"
    assert result["placement_performed"] is False


def test_example_exempt_practice_at_the_order_cap(skill):
    result = _assert_completed(_run(skill, _params("exempt_practice_at_cap")))
    assert result == _expected("exempt_practice_at_cap")
    record = result["order_record"]
    assert record["order_value"] == "25000.00"
    assert record["resulting_position_value"] == "25000.00"
    assert record["registration_status"] == "exempt"
    assert record["exemption_reference"] == "EXM-2026-04"
    assert result["checks"] == _checks()


def test_example_currency_mismatch(skill):
    result = _run(skill, _params("currency_mismatch"))
    assert result == _expected("currency_mismatch")
    detail = _assert_error(
        result, "CURRENCY_MISMATCH", "currency_differs", "order.currency"
    )
    assert detail["checks"] == _checks("currency_match")


def test_example_exemption_reference_missing(skill):
    result = _run(skill, _params("exemption_reference_missing"))
    assert result == _expected("exemption_reference_missing")
    detail = _assert_error(
        result,
        "EXEMPTION_REFERENCE_MISSING",
        "exemption_reference_missing",
        "registration.exemption_reference",
    )
    assert detail["checks"] == _checks("registration_in_force")


def test_example_position_limit_exceeded(skill):
    result = _run(skill, _params("position_limit_exceeded"))
    assert result == _expected("position_limit_exceeded")
    detail = _assert_error(
        result,
        "POSITION_LIMIT_EXCEEDED",
        "position_above_cap",
        "policy.max_position_value",
    )
    assert detail["checks"] == _checks("position_cap")


def test_example_sign_off_for_another_record(skill):
    params = _params("sign_off_for_other_record")
    other = dict(
        HELD_RECORD,
        quantity="140",
        order_value="13776.00",
        resulting_position_value="25776.00",
    )
    assert params["approval"]["record_sha256"] == _digest(other)
    result = _run(skill, params)
    assert result == _expected("sign_off_for_other_record")
    detail = _assert_error(
        result,
        "APPROVAL_RECORD_MISMATCH",
        "record_digest_mismatch",
        "approval.record_sha256",
    )
    assert "checks" not in detail


def test_example_zero_quantity(skill):
    result = _run(skill, _params("zero_quantity"))
    assert result == _expected("zero_quantity")
    _assert_error(result, "INVALID_REQUEST", "not_positive", "order.quantity")


def test_example_instrument_not_permitted(skill):
    result = _run(skill, _params("instrument_not_permitted"))
    assert result == _expected("instrument_not_permitted")
    detail = _assert_error(
        result,
        "INSTRUMENT_NOT_PERMITTED",
        "instrument_not_on_list",
        "order.instrument_id",
    )
    assert detail["checks"] == _checks("instrument_on_list")


# --------------------------------------------------------------------------
# Request validation
# --------------------------------------------------------------------------

O, P, R, A = "order", "policy", "registration", "approval"
GOOD = {"granted": True, "approver_reference": "PRAC-12", "record_sha256": HELD_DIGEST}
EXR, AREF, ADIG = (
    "registration.exemption_reference",
    "approval.approver_reference",
    "approval.record_sha256",
)
ACC, PERMITTED = (O, "account_reference"), (P, "permitted_instruments")
SAME = "the dotted path"


def _case(case_id, path, value, reason, field=SAME):
    """One faulty request; the expected field is the changed path unless given."""
    if field is SAME:
        field = ".".join(path)
    return pytest.param(path, value, field, reason, id=case_id)


# fmt: off
INVALID_REQUEST_CASES = [
    _case("params_is_a_list", (), [], "not_an_object", None),
    _case("params_is_a_string", (), "order", "not_an_object", None),
    _case("params_is_null", (), None, "not_an_object", None),
    _case("unknown_top_level_key", ("note",), "x", "unknown_key", None),
    _case("missing_order", (O,), DROP, "missing_field"),
    _case("missing_policy", (P,), DROP, "missing_field"),
    _case("missing_registration", (R,), DROP, "missing_field"),
    _case("order_is_a_list", (O,), ["BND-0420"], "not_an_object"),
    _case("policy_is_a_string", (P,), "POL-77", "not_an_object"),
    _case("registration_is_a_string", (R,), "registered", "not_an_object"),
    _case("unknown_order_key", (O, "side"), "buy", "unknown_key", O),
    _case("unknown_policy_key", (P, "note"), "x", "unknown_key", P),
    _case("unknown_registration_key", (R, "since"), "2026", "unknown_key", R),
    _case("unknown_approval_key", (A,), {"granted": False, "note": "x"}, "unknown_key"),
    _case("missing_instrument", (O, "instrument_id"), DROP, "missing_field"),
    _case("instrument_is_a_number", (O, "instrument_id"), 420, "wrong_type"),
    _case("instrument_lower_case", (O, "instrument_id"), "bnd-0420", "invalid_value"),
    _case("instrument_too_long", (O, "instrument_id"), "A" * 33, "invalid_value"),
    _case("instrument_empty", (O, "instrument_id"), "", "invalid_value"),
    _case("missing_quantity", (O, "quantity"), DROP, "missing_field"),
    _case("quantity_is_an_integer", (O, "quantity"), 150, "wrong_type"),
    _case("quantity_is_a_binary_float", (O, "quantity"), 150.0, "wrong_type"),
    _case("quantity_seven_decimals", (O, "quantity"), "1.0000001", "invalid_value"),
    _case("quantity_thirteen_digits", (O, "quantity"), "1000000000000", "invalid_value"),
    _case("quantity_zero", (O, "quantity"), "0", "not_positive"),
    _case("quantity_zero_with_decimals", (O, "quantity"), "0.000000", "not_positive"),
    _case("unit_price_is_a_binary_float", (O, "unit_price"), 98.4, "wrong_type"),
    _case("unit_price_nine_decimals", (O, "unit_price"), "98.400000001", "invalid_value"),
    _case("unit_price_thirteen_digits", (O, "unit_price"), "1000000000000", "invalid_value"),
    _case("unit_price_zero", (O, "unit_price"), "0.0", "not_positive"),
    _case("order_currency_lower_case", (O, "currency"), "usd", "invalid_value"),
    _case("order_currency_two_letters", (O, "currency"), "US", "invalid_value"),
    _case("order_currency_trailing_line_feed", (O, "currency"), "USD\n", "invalid_value"),
    _case("missing_account_reference", ACC, DROP, "missing_field"),
    _case("account_reference_leading_dash", ACC, "-ACC", "invalid_value"),
    _case("account_reference_too_long", ACC, "A" * 65, "invalid_value"),
    _case("account_reference_with_space", ACC, "ACC 310", "invalid_value"),
    _case("account_reference_next_line", ACC, "ACC\u0085310", "invalid_value"),
    _case("account_reference_no_break_space", ACC, "ACC 310", "invalid_value"),
    _case("account_reference_line_separator", ACC, "ACC 310", "invalid_value"),
    _case("policy_reference_leading_colon", (P, "policy_reference"), ":POL", "invalid_value"),
    _case("missing_policy_currency", (P, "currency"), DROP, "missing_field"),
    _case("policy_currency_mixed_case", (P, "currency"), "Usd", "invalid_value"),
    _case("max_order_value_zero", (P, "max_order_value"), "0", "not_positive"),
    _case("max_order_value_nineteen_digits", (P, "max_order_value"), "1" + "0" * 18, "invalid_value"),
    _case("max_order_value_boolean", (P, "max_order_value"), True, "wrong_type"),
    _case("max_position_value_integer", (P, "max_position_value"), 50000, "wrong_type"),
    _case("max_position_value_nine_decimals", (P, "max_position_value"), "1.000000001", "invalid_value"),
    _case("permitted_list_is_a_string", PERMITTED, "BND-0420", "wrong_type"),
    _case("permitted_list_empty", PERMITTED, [], "count_out_of_range"),
    _case("permitted_list_501_entries", PERMITTED, [f"I{n}" for n in range(501)], "count_out_of_range"),
    _case("permitted_entry_is_a_number", PERMITTED, ["BND-0420", 7731], "wrong_type",
          "policy.permitted_instruments[1]"),
    _case("permitted_entry_lower_case", PERMITTED, ["BND-0420", "eq-7731"], "invalid_value",
          "policy.permitted_instruments[1]"),
    _case("permitted_entry_repeated", PERMITTED, ["BND-0420", "EQ-7731", "BND-0420"], "duplicate_entry",
          "policy.permitted_instruments[2]"),
    _case("missing_status", (R, "status"), DROP, "missing_field"),
    _case("status_is_a_number", (R, "status"), 1, "wrong_type"),
    _case("status_unknown", (R, "status"), "pending", "invalid_value"),
    _case("status_upper_case", (R, "status"), "REGISTERED", "invalid_value"),
    _case("exemption_reference_with_registered", (R, "exemption_reference"), "EXM-1",
          "exemption_reference_not_allowed"),
    _case("exemption_reference_with_unregistered", (R,), {"status": "unregistered", "exemption_reference": "EXM-1"},
          "exemption_reference_not_allowed", EXR),
    _case("exemption_reference_with_space", (R,), {"status": "exempt", "exemption_reference": "EXM 1"},
          "invalid_value", EXR),
    _case("exemption_reference_is_a_number", (R,), {"status": "exempt", "exemption_reference": 12},
          "wrong_type", EXR),
    _case("position_value_is_an_integer", ("current_position_value",), 12000, "wrong_type"),
    _case("position_value_is_null", ("current_position_value",), None, "wrong_type"),
    _case("position_value_negative", ("current_position_value",), "-1", "invalid_value"),
    _case("position_value_nine_decimals", ("current_position_value",), "1.123456789", "invalid_value"),
    _case("approval_is_a_boolean", (A,), True, "not_an_object"),
    _case("approval_without_granted", (A,), {}, "missing_field", "approval.granted"),
    _case("granted_is_a_string", (A,), {"granted": "true"}, "wrong_type", "approval.granted"),
    _case("granted_is_an_integer", (A,), {"granted": 1}, "wrong_type", "approval.granted"),
    _case("approver_reference_with_space", (A,), dict(GOOD, approver_reference="PRAC 12"), "invalid_value", AREF),
    _case("approver_reference_is_a_number", (A,), dict(GOOD, approver_reference=12), "wrong_type", AREF),
    _case("record_digest_upper_case", (A,), dict(GOOD, record_sha256=HELD_DIGEST.upper()), "invalid_value", ADIG),
    _case("record_digest_too_short", (A,), dict(GOOD, record_sha256=HELD_DIGEST[:63]), "invalid_value", ADIG),
]
# fmt: on


@pytest.mark.parametrize("path,value,field,reason", INVALID_REQUEST_CASES)
def test_invalid_request_cases(skill, path, value, field, reason):
    result = _run(skill, _changed(_base(), (path, value)))
    detail = _assert_error(result, "INVALID_REQUEST", reason, field)
    assert set(detail) <= {"reason", "field"}


SURROGATE = "\ud800"
EXEMPT = {"status": "exempt", "exemption_reference": "EXM-1"}


def _surrogate(field, path, value, *before):
    return pytest.param(list(before) + [(path, value)], field, id=field)


# Every string field has its own pattern or decimal grammar, so the check of
# that field rejects a lone surrogate, as it rejects any other character
# outside its grammar.
# fmt: off
SURROGATE_CASES = [
    _surrogate("order.instrument_id", (O, "instrument_id"), "BND-" + SURROGATE),
    _surrogate("order.quantity", (O, "quantity"), "15" + SURROGATE),
    _surrogate("order.unit_price", (O, "unit_price"), "98.4" + SURROGATE),
    _surrogate("order.currency", (O, "currency"), "US" + SURROGATE),
    _surrogate("order.account_reference", ACC, "ACC-" + SURROGATE),
    _surrogate("policy.policy_reference", (P, "policy_reference"), "POL-" + SURROGATE),
    _surrogate("policy.currency", (P, "currency"), "US" + SURROGATE),
    _surrogate("policy.max_order_value", (P, "max_order_value"), "2000" + SURROGATE),
    _surrogate("policy.max_position_value", (P, "max_position_value"), "5000" + SURROGATE),
    _surrogate("policy.permitted_instruments[1]", PERMITTED, ["BND-0420", "EQ-" + SURROGATE]),
    _surrogate("registration.status", (R, "status"), "registered" + SURROGATE),
    _surrogate("registration.exemption_reference", (R, "exemption_reference"), "EXM-" + SURROGATE,
               ((R,), EXEMPT)),
    _surrogate("current_position_value", ("current_position_value",), "1200" + SURROGATE),
    _surrogate("approval.approver_reference", (A, "approver_reference"), "PRAC-" + SURROGATE,
               ((A,), GOOD)),
    _surrogate("approval.record_sha256", (A, "record_sha256"), HELD_DIGEST[:63] + SURROGATE,
               ((A,), GOOD)),
]
# fmt: on


@pytest.mark.parametrize("changes,field", SURROGATE_CASES)
def test_lone_surrogate_is_rejected_by_the_check_of_its_field(skill, changes, field):
    result = _run(skill, _changed(_base(), *changes))
    _assert_error(result, "INVALID_REQUEST", "invalid_value", field)
    # Nothing of the value reaches the output: it encodes as UTF-8.
    _canonical(result).encode("utf-8")


def test_unregistered_practice_fails_registration(skill):
    params = _changed(_base(), (("registration", "status"), "unregistered"))
    detail = _assert_error(
        _run(skill, params),
        "REGISTRATION_INVALID",
        "status_unregistered",
        "registration.status",
    )
    assert detail["checks"] == _checks("registration_in_force")


def test_order_limit_exceeded(skill):
    params = _changed(_base(), (("policy", "max_order_value"), "14000"))
    detail = _assert_error(
        _run(skill, params),
        "ORDER_LIMIT_EXCEEDED",
        "order_value_above_cap",
        "policy.max_order_value",
    )
    assert detail["checks"] == _checks("order_value_cap")


@pytest.mark.parametrize(
    "approval,field",
    [
        pytest.param(
            {"granted": True, "record_sha256": HELD_DIGEST},
            "approval.approver_reference",
            id="without_approver_reference",
        ),
        pytest.param(
            {"granted": True, "approver_reference": "PRAC-12"},
            "approval.record_sha256",
            id="without_record_digest",
        ),
        pytest.param(
            {"granted": True},
            "approval.approver_reference",
            id="without_both",
        ),
    ],
)
def test_approval_incomplete_cases(skill, approval, field):
    params = _changed(_base(), (("approval",), approval))
    detail = _assert_error(
        _run(skill, params), "APPROVAL_INCOMPLETE", "missing_field", field
    )
    assert "checks" not in detail


SCREENING_CASES = [
    pytest.param(
        (("order", "currency"), "EUR"),
        "CURRENCY_MISMATCH",
        "currency_differs",
        "order.currency",
        "currency_match",
        id="currency",
    ),
    pytest.param(
        (("registration", "status"), "unregistered"),
        "REGISTRATION_INVALID",
        "status_unregistered",
        "registration.status",
        "registration_in_force",
        id="unregistered",
    ),
    pytest.param(
        (("registration",), {"status": "exempt"}),
        "EXEMPTION_REFERENCE_MISSING",
        "exemption_reference_missing",
        "registration.exemption_reference",
        "registration_in_force",
        id="exempt_without_reference",
    ),
    pytest.param(
        (("order", "instrument_id"), "EQ-9999"),
        "INSTRUMENT_NOT_PERMITTED",
        "instrument_not_on_list",
        "order.instrument_id",
        "instrument_on_list",
        id="instrument",
    ),
    pytest.param(
        (("policy", "max_order_value"), "14000"),
        "ORDER_LIMIT_EXCEEDED",
        "order_value_above_cap",
        "policy.max_order_value",
        "order_value_cap",
        id="order_value",
    ),
    pytest.param(
        (("current_position_value",), "36000"),
        "POSITION_LIMIT_EXCEEDED",
        "position_above_cap",
        "policy.max_position_value",
        "position_cap",
        id="position",
    ),
]


@pytest.mark.parametrize("change,code,reason,field,failed", SCREENING_CASES)
def test_screening_errors_list_all_five_outcomes(
    skill, change, code, reason, field, failed
):
    result = _run(skill, _changed(_base(), change))
    detail = _assert_error(result, code, reason, field)
    assert detail["checks"] == _checks(failed)
    assert [check["name"] for check in detail["checks"]] == list(CHECK_NAMES)
    assert set(result) == {"status", "error"}
    assert "order_record" not in _canonical(result)
    assert "record_sha256" not in _canonical(result)


# Each request breaks two adjacent checks of the published order and
# returns the code of the earlier one. Codes 3 and 4 are two outcomes of one
# check (the registration status), so each of them is paired with code 2
# before it and with code 5 after it.
ORDER_PAIRS = [
    pytest.param(
        [(("order", "currency"), "EUR"), (("order", "quantity"), "0")],
        "INVALID_REQUEST",
        id="request_before_currency",
    ),
    pytest.param(
        [(("order", "currency"), "EUR"), (("registration", "status"), "unregistered")],
        "CURRENCY_MISMATCH",
        id="currency_before_unregistered",
    ),
    pytest.param(
        [(("order", "currency"), "EUR"), (("registration",), {"status": "exempt"})],
        "CURRENCY_MISMATCH",
        id="currency_before_missing_exemption",
    ),
    pytest.param(
        [
            (("registration", "status"), "unregistered"),
            (("order", "instrument_id"), "EQ-9999"),
        ],
        "REGISTRATION_INVALID",
        id="unregistered_before_instrument",
    ),
    pytest.param(
        [
            (("registration",), {"status": "exempt"}),
            (("order", "instrument_id"), "EQ-9999"),
        ],
        "EXEMPTION_REFERENCE_MISSING",
        id="missing_exemption_before_instrument",
    ),
    pytest.param(
        [
            (("order", "instrument_id"), "EQ-9999"),
            (("policy", "max_order_value"), "14000"),
        ],
        "INSTRUMENT_NOT_PERMITTED",
        id="instrument_before_order_value",
    ),
    pytest.param(
        [
            (("policy", "max_order_value"), "14000"),
            (("current_position_value",), "36000"),
        ],
        "ORDER_LIMIT_EXCEEDED",
        id="order_value_before_position",
    ),
    pytest.param(
        [(("current_position_value",), "36000"), (("approval",), {"granted": True})],
        "POSITION_LIMIT_EXCEEDED",
        id="position_before_approval_incomplete",
    ),
    pytest.param(
        [(("approval",), {"granted": True, "record_sha256": "0" * 64})],
        "APPROVAL_INCOMPLETE",
        id="approval_incomplete_before_record_mismatch",
    ),
]


@pytest.mark.parametrize("changes,code", ORDER_PAIRS)
def test_check_order_pairs(skill, changes, code):
    result = _run(skill, _changed(_base(), *changes))
    assert result["status"] == "error"
    assert result["error"]["code"] == code


def test_currency_mismatch_still_reports_every_outcome(skill):
    within = _changed(_base(), (("order", "currency"), "EUR"))
    detail = _assert_error(
        _run(skill, within), "CURRENCY_MISMATCH", "currency_differs", "order.currency"
    )
    assert detail["checks"] == _checks("currency_match")
    # The figures are compared as written, without conversion.
    above = _changed(
        within,
        (("policy", "max_order_value"), "14000"),
        (("policy", "max_position_value"), "26000"),
    )
    detail = _assert_error(
        _run(skill, above), "CURRENCY_MISMATCH", "currency_differs", "order.currency"
    )
    assert detail["checks"] == _checks(
        "currency_match", "order_value_cap", "position_cap"
    )


# --------------------------------------------------------------------------
# Limits, values and the record digest
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "order_cap,position_cap",
    [
        pytest.param("14760", "26760", id="whole_numbers"),
        pytest.param("14760.00", "26760.00", id="same_decimals"),
        pytest.param("14760.00000000", "26760.00000000", id="more_decimals"),
    ],
)
def test_values_equal_to_each_cap_pass(skill, order_cap, position_cap):
    params = _changed(
        _base(),
        (("policy", "max_order_value"), order_cap),
        (("policy", "max_position_value"), position_cap),
    )
    result = _assert_completed(_run(skill, params))
    assert result["checks"] == _checks()
    assert result["order_record"] == HELD_RECORD


@pytest.mark.parametrize(
    "field,cap,code",
    [
        pytest.param(
            "max_order_value", "14759.99999999", "ORDER_LIMIT_EXCEEDED", id="order"
        ),
        pytest.param(
            "max_position_value",
            "26759.99999999",
            "POSITION_LIMIT_EXCEEDED",
            id="position",
        ),
    ],
)
def test_one_smallest_unit_above_each_cap_fails(skill, field, cap, code):
    result = _run(skill, _changed(_base(), (("policy", field), cap)))
    assert result["status"] == "error"
    assert result["error"]["code"] == code


def test_absent_position_value_counts_as_zero(skill):
    absent = _assert_completed(
        _run(skill, _changed(_base(), (("current_position_value",), DROP)))
    )
    zero = _assert_completed(
        _run(skill, _changed(_base(), (("current_position_value",), "0")))
    )
    assert absent == zero
    assert absent["order_record"]["resulting_position_value"] == "14760.00"


def test_record_digest_follows_its_definition(skill):
    for name in COMPLETED_FIXTURES:
        result = _assert_completed(_run(skill, _params(name)))
        assert result["record_sha256"] == _digest(result["order_record"]), name
    assert _digest(HELD_RECORD) == HELD_DIGEST


def test_record_digest_independent_of_request_key_order(skill):
    for name in COMPLETED_FIXTURES:
        params = _params(name)
        reordered = _assert_completed(_run(skill, _reversed_keys(params)))
        original = _assert_completed(_run(skill, params))
        assert reordered == original, name
    faulty = _changed(
        _base(), (("order", "side"), "buy"), (("order", "currency"), "usd")
    )
    assert _run(skill, _reversed_keys(faulty)) == _run(skill, faulty)


def test_signed_off_digest_equals_the_held_digest(skill):
    held = _assert_completed(_run(skill, _params("held_pending_approval")))
    signed = _assert_completed(_run(skill, _params("signed_off_record")))
    assert signed["order_record"] == held["order_record"]
    assert signed["record_sha256"] == held["record_sha256"] == HELD_DIGEST


EXEMPT_REGISTRATION = {"status": "exempt", "exemption_reference": "EXM-1"}


def _record_change(field, *changes):
    return pytest.param(field, list(changes), id=field)


# fmt: off
RECORD_CHANGES = [
    _record_change("account_reference", (("order", "account_reference"), "ACC-311")),
    _record_change("currency", (("order", "currency"), "EUR"), (("policy", "currency"), "EUR")),
    _record_change("instrument_id", (("order", "instrument_id"), "EQ-7731")),
    _record_change("order_value", (("order", "unit_price"), "98.41")),
    _record_change("policy_reference", (("policy", "policy_reference"), "POL-78")),
    _record_change("quantity", (("order", "quantity"), "151")),
    _record_change("registration_status", (("registration",), EXEMPT_REGISTRATION)),
    _record_change("exemption_reference", (("registration",), EXEMPT_REGISTRATION)),
    _record_change("resulting_position_value", (("current_position_value",), "12001")),
    _record_change("unit_price", (("order", "unit_price"), "98.4")),
]
# fmt: on


@pytest.mark.parametrize("field,changes", RECORD_CHANGES)
def test_every_record_field_changes_the_digest(skill, field, changes):
    base = _assert_completed(_run(skill, _base()))
    changed = _assert_completed(_run(skill, _changed(_base(), *changes)))
    assert changed["order_record"].get(field) != base["order_record"].get(field)
    assert changed["record_sha256"] != base["record_sha256"]
    assert changed["record_sha256"] == _digest(changed["order_record"])


@pytest.mark.parametrize(
    "path,value",
    [
        pytest.param((P, "max_order_value"), "14760", id="order_cap"),
        pytest.param((P, "max_position_value"), "999999", id="position_cap"),
        pytest.param(PERMITTED, ["BND-0420"], id="permitted_list"),
    ],
)
def test_changed_caps_and_permitted_list_keep_the_record_digest(skill, path, value):
    for name in ("held_pending_approval", "signed_off_record"):
        params = _params(name)
        assert _changed(params, (path, value)) != params
        result = _assert_completed(_run(skill, _changed(params, (path, value))))
        assert result["record_sha256"] == HELD_DIGEST
        assert result == _expected(name)


def test_placement_is_never_performed(skill):
    requests = [_params(name) for name in REFERENCE_FIXTURES]
    requests.append(_changed(_wide_base(), (("approval",), {"granted": False})))
    for params in requests:
        result = _run(skill, params)
        if result["status"] == "completed":
            assert result["placement_performed"] is False
        else:
            assert set(result) == {"status", "error"}
            assert "placement_performed" not in _canonical(result)
    approved = _assert_completed(_run(skill, _params("signed_off_record")))
    assert approved["staging_status"] == "approved_for_placement"
    assert approved["placement_performed"] is False


def test_declined_approval_fields_are_validated_but_ignored(skill):
    declined = {"granted": False}
    bad_reference = _changed(
        _base(), (("approval",), dict(declined, approver_reference="PRAC 12"))
    )
    _assert_error(
        _run(skill, bad_reference),
        "INVALID_REQUEST",
        "invalid_value",
        "approval.approver_reference",
    )
    bad_digest = _changed(_base(), (("approval",), dict(declined, record_sha256="x")))
    _assert_error(
        _run(skill, bad_digest),
        "INVALID_REQUEST",
        "invalid_value",
        "approval.record_sha256",
    )
    held = _run(skill, _base())
    for digest in (HELD_DIGEST, "0" * 64):
        approval = dict(declined, approver_reference="PRAC-12", record_sha256=digest)
        result = _run(skill, _changed(_base(), (("approval",), approval)))
        assert result == held
        assert result["staging_status"] == "held_pending_approval"
        assert "approver_reference" not in result


@pytest.mark.parametrize(
    "quantity,unit_price,order_value",
    [
        pytest.param("150", "98.40", "14760.00", id="price_with_two_decimals"),
        pytest.param("3", "0.333333", "0.999999", id="no_rounding_up"),
        pytest.param("1.5", "2.25", "3.375", id="decimals_add_up"),
        pytest.param("2.000000", "0.50000000", "1.00000000000000", id="trailing_zeros"),
        pytest.param(
            "999999.999999",
            "999999.99999999",
            "999999999998.99000000000001",
            id="many_digits",
        ),
    ],
)
def test_order_value_is_exact_with_product_decimals(
    skill, quantity, unit_price, order_value
):
    params = _changed(
        _wide_base(),
        (("order", "quantity"), quantity),
        (("order", "unit_price"), unit_price),
    )
    record = _assert_completed(_run(skill, params))["order_record"]
    assert record["order_value"] == order_value
    assert record["resulting_position_value"] == order_value
    assert record["quantity"] == quantity
    assert record["unit_price"] == unit_price


@pytest.mark.parametrize(
    "quantity,unit_price,position,expected_value,expected_position",
    [
        pytest.param(
            "0.000001",
            "0.00000001",
            "0",
            "0.00000000000001",
            "0.00000000000001",
            id="smallest_values",
        ),
        pytest.param(
            "100000000000",
            "1000000",
            "0.00000001",
            "100000000000000000",
            "100000000000000000.00000001",
            id="largest_whole_values",
        ),
    ],
)
def test_rendered_values_have_no_exponent(
    skill, quantity, unit_price, position, expected_value, expected_position
):
    params = _changed(
        _wide_base(),
        (("order", "quantity"), quantity),
        (("order", "unit_price"), unit_price),
        (("current_position_value",), position),
    )
    record = _assert_completed(_run(skill, params))["order_record"]
    assert record["order_value"] == expected_value
    assert record["resulting_position_value"] == expected_position
    for key in ("quantity", "unit_price", "order_value", "resulting_position_value"):
        assert "E" not in record[key] and "e" not in record[key]


@pytest.mark.parametrize(
    "value,reason",
    [
        pytest.param("١٥٠", "invalid_value", id="arabic_indic_digits"),
        pytest.param("１５０", "invalid_value", id="full_width_digits"),
        pytest.param("१५०", "invalid_value", id="devanagari_digits"),
        pytest.param("1_000", "invalid_value", id="underscore"),
        pytest.param("1,000", "invalid_value", id="comma"),
        pytest.param(" 150", "invalid_value", id="leading_space"),
        pytest.param("150 ", "invalid_value", id="trailing_space"),
        pytest.param("+150", "invalid_value", id="plus_sign"),
        pytest.param("1e3", "invalid_value", id="exponent"),
        pytest.param("1E3", "invalid_value", id="upper_case_exponent"),
        pytest.param("NaN", "invalid_value", id="not_a_number"),
        pytest.param("Infinity", "invalid_value", id="infinity"),
        pytest.param("150.", "invalid_value", id="trailing_point"),
        pytest.param(".5", "invalid_value", id="leading_point"),
        pytest.param("0150", "invalid_value", id="leading_zero"),
        pytest.param(150, "wrong_type", id="json_integer"),
        pytest.param(150.5, "wrong_type", id="json_binary_float"),
        pytest.param(True, "wrong_type", id="json_boolean"),
    ],
)
def test_decimal_strings_reject_non_ascii_digits_and_numbers(skill, value, reason):
    for field in ("quantity", "unit_price"):
        params = _changed(_base(), (("order", field), value))
        _assert_error(_run(skill, params), "INVALID_REQUEST", reason, f"order.{field}")
    params = _changed(_base(), (("current_position_value",), value))
    _assert_error(
        _run(skill, params), "INVALID_REQUEST", reason, "current_position_value"
    )


def test_private_context_ignores_the_thread_context(skill):
    expected = _expected("held_pending_approval")
    wide = _changed(
        _wide_base(),
        (("order", "quantity"), "999999.999999"),
        (("order", "unit_price"), "999999.99999999"),
    )
    wide_expected = _run(skill, wide)
    hostile = decimal.Context(
        prec=3,
        rounding=decimal.ROUND_DOWN,
        traps=[decimal.Inexact, decimal.Rounded, decimal.InvalidOperation],
    )
    with decimal.localcontext(hostile):
        assert _run(skill, _base()) == expected
        assert _run(skill, wide) == wide_expected
    assert wide_expected["order_record"]["order_value"] == (
        "999999999998.99000000000001"
    )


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
    assert parameters["required"] == ["order", "policy", "registration"]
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
    result = bundle["class"]().execute(_params("held_pending_approval"))
    assert result == _expected("held_pending_approval")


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

RUNTIME_IMPORTS = {
    "hashlib",
    "json",
    "re",
    "decimal",
    "typing",
    "skill_assay.core.base_skill",
}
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
    "import os",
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
    "ok = text.isspace()",
    "key = hash(text)",
)
ALLOWED_SNIPPETS = (
    "import hashlib",
    "from decimal import Context, Decimal",
    "pattern = re.compile('[a-z]', re.ASCII)",
    "ok = re.fullmatch('[a-z]', text, flags=re.ASCII)",
    "parts = text.split('\\n')",
    "blank = text.strip(' \\n') == ''",
    "value = _CTX.multiply(left, right)",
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
    """The base request with the marker in every identifier the skill reads."""
    return _changed(
        _base(),
        (("order", "instrument_id"), MARKER),
        (("order", "account_reference"), MARKER),
        (("policy", "policy_reference"), MARKER),
        (("policy", "permitted_instruments"), [MARKER]),
    )


def _echo(case_id, code, *changes):
    return pytest.param(list(changes), code, id=case_id)


# fmt: off
ECHO_CASES = [
    _echo("unknown_key", "INVALID_REQUEST", (("order", MARKER), 1)),
    _echo("unknown_top_level_key", "INVALID_REQUEST", ((MARKER,), 1)),
    _echo("bad_reference", "INVALID_REQUEST", (("order", "account_reference"), MARKER + " ")),
    _echo("bad_decimal", "INVALID_REQUEST", (("order", "quantity"), MARKER)),
    _echo("bad_status", "INVALID_REQUEST", (("registration", "status"), MARKER)),
    _echo("currency", "CURRENCY_MISMATCH", (("order", "currency"), "EUR")),
    _echo("unregistered", "REGISTRATION_INVALID", (("registration", "status"), "unregistered")),
    _echo("exemption", "EXEMPTION_REFERENCE_MISSING", (("registration",), {"status": "exempt"})),
    _echo("instrument", "INSTRUMENT_NOT_PERMITTED", (("policy", "permitted_instruments"), [MARKER + "2"])),
    _echo("order_value", "ORDER_LIMIT_EXCEEDED", (("policy", "max_order_value"), "14000")),
    _echo("position", "POSITION_LIMIT_EXCEEDED", (("current_position_value",), "36000")),
    _echo("approval_incomplete", "APPROVAL_INCOMPLETE",
          (("approval",), {"granted": True, "approver_reference": MARKER})),
    _echo("record_mismatch", "APPROVAL_RECORD_MISMATCH",
          (("approval",), {"granted": True, "approver_reference": MARKER, "record_sha256": "0" * 64})),
]
# fmt: on


@pytest.mark.parametrize("changes,code", ECHO_CASES)
def test_error_details_never_echo_input_text(skill, changes, code):
    result = _run(skill, _changed(_marked(), *changes))
    assert result["status"] == "error"
    assert result["error"]["code"] == code
    text = _canonical(result).upper()
    assert MARKER not in text
    assert "ACC-310" not in text and "14760" not in text


def test_unexpected_fault_returns_internal_error(skill, skill_module, monkeypatch):
    def fault(record):
        raise RuntimeError("synthetic fault " + MARKER)

    monkeypatch.setattr(skill_module, "_record_digest", fault)
    assert _run(skill, _base()) == {
        "status": "error",
        "error": {
            "code": "INTERNAL_ERROR",
            "detail": {"reason": "internal_error", "exception": "RuntimeError"},
        },
    }

    def interrupt(record):
        raise KeyboardInterrupt()

    monkeypatch.setattr(skill_module, "_record_digest", interrupt)
    with pytest.raises(KeyboardInterrupt):
        skill.execute(_base())


# --------------------------------------------------------------------------
# Public texts
# --------------------------------------------------------------------------


@pytest.fixture(scope="module")
def texts(skill_module, manifest):
    """The bundle's texts by name, each run of whitespace as one space."""
    with open(os.path.join(BUNDLE_DIR, "instructions.md"), "r", encoding="utf-8") as f:
        instructions = f.read()
    completed = _load_json(SCHEMAS_DIR, "output.schema.json")["$defs"]["completed"]
    error = _load_json(SCHEMAS_DIR, "output.schema.json")["$defs"]["error"]
    detail = error["properties"]["error"]["properties"]["detail"]
    found = {
        "instructions": instructions,
        "manifest_description": manifest["description"],
        "manifest_status": manifest["outputs"]["status"]["description"],
        "manifest_staging": manifest["outputs"]["staging_status"]["description"],
        "manifest_record": manifest["outputs"]["order_record"]["description"],
        "constitution": manifest["constitution"],
        "schema_record": completed["properties"]["order_record"]["description"],
        "schema_detail": detail["description"],
        "module": skill_module.__doc__,
        "order_record": skill_module._order_record.__doc__,
        "staging_status": skill_module._staging_status.__doc__,
    }
    return {name: " ".join(text.split()) for name, text in found.items()}


# Each text, the complete sentence or clause it states, and the words that
# state something else. The id names what the sentence is about.
# fmt: off
TEXT_CASES = [
    pytest.param(
        "manifest_record",
        "The staged record: the order fields as given, order_value, resulting_position_value, policy_reference, "
        "registration_status and, only when exempt, exemption_reference. "
        "The policy's caps and permitted list are not in it.",
        ("Every figure that was screened",), id="record_fields_in_the_manifest"),
    pytest.param(
        "schema_record",
        "The staged order record. record_sha256 is the SHA-256 of its canonical JSON.",
        ("Every figure that was screened",), id="record_in_the_output_schema"),
    pytest.param(
        "order_record",
        "Build the order record; exemption_reference only when exempt.",
        ("Every figure that was screened",), id="record_in_the_function_docstring"),
    pytest.param(
        "instructions",
        "1. Call without `approval` (or with `granted: false`). "
        "A completed result is `held_pending_approval` with `record_sha256`.",
        ("The result is `held_pending_approval`",), id="first_call_of_the_sign_off_flow"),
    pytest.param(
        "module",
        "The record stays held until a complete granted sign-off names exactly that digest; "
        "any other granted sign-off is an error.",
        ("until a sign-off names", "sign-off names that exact digest"), id="held_until_a_granted_sign_off"),
    pytest.param(
        "manifest_description",
        "When every check passes the skill returns the order record and its SHA-256, and holds the record until "
        "a complete granted sign-off names exactly that digest (any other granted sign-off is an error); "
        "placement_performed is always false.",
        ("sign-off names that exact digest",), id="held_until_a_complete_sign_off_in_the_manifest"),
    pytest.param(
        "manifest_staging",
        "held_pending_approval when the call carries no granted sign-off, or approved_for_placement "
        "when a complete granted sign-off names exactly this record's digest; "
        "any other granted sign-off is an error.",
        ("when a granted sign-off names this record's digest",), id="staging_status_in_the_manifest"),
    pytest.param(
        "constitution",
        "3. Hold every order record until a complete granted sign-off names exactly the digest "
        "of that record; any other granted sign-off is an error.",
        ("names the digest of that exact record",), id="sign_off_rule_in_the_constitution"),
    pytest.param(
        "instructions",
        "- holds the record (`held_pending_approval`) when the call carries no granted sign-off, and returns "
        "`approved_for_placement` when a complete granted sign-off names exactly that digest; "
        "any other granted sign-off is an error.",
        ("unless the call carries a granted sign-off",), id="sign_off_outcomes_in_the_instructions"),
    pytest.param(
        "staging_status",
        "Held with no granted sign-off; approved if a complete one names this digest; else an error.",
        ("Held, unless a granted sign-off",), id="sign_off_outcomes_in_the_function_docstring"),
    pytest.param(
        "manifest_status",
        "completed for a staged record; error for a contract violation (a code from the error registry) or an "
        "internal fault (INTERNAL_ERROR), with error.code and error.detail.",
        ("error for a contract violation, with",), id="status_values_in_the_manifest"),
    pytest.param(
        "schema_detail",
        "For INTERNAL_ERROR, detail gives the reason and the exception class name.",
        ("for a failed screening check. It never repeats",), id="internal_fault_detail_in_the_output_schema"),
]
# fmt: on


@pytest.mark.parametrize("name,sentence,other_words", TEXT_CASES)
def test_public_texts_state_what_the_skill_does(texts, name, sentence, other_words):
    assert other_words
    assert sentence in texts[name]
    assert [words for words in other_words if words in texts[name]] == []
