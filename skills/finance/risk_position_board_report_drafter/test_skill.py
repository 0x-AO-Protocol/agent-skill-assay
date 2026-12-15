"""Bundle tests for finance/risk_position_board_report_drafter.

The tests build synthetic requests from the fixtures of this bundle and run
the skill in this process; one test also runs the fixtures in child processes
with changed decimal settings. They read only files inside the bundle and
write nothing.
"""

import ast
import hashlib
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
REGISTRY_ID = "finance/risk_position_board_report_drafter"
SC, PE = "scaffold_period", "assemble_pending"
AP, RR = "assemble_approved", "assemble_referral_restricted"
CASES = (SC, PE, AP, RR)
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
SERVED_ACTIVITIES = {"onet_release": "31.0", "ids": ["4.A.4.a.3.c.2"]}
PARAMETER_TYPES = {
    "action": "string",
    "engagement_reference": "string",
    "reporting_period": "string",
    "audience": "string",
    "model_reference": "object",
    "positions": "array",
    "sponsor_requests": "array",
    "data_terms": "object",
    "sign_off": "object",
    "referral_paths": "array",
    "assumptions": "array",
    "control_proposals": "array",
}
IR, DK = "INVALID_REQUEST", "DUPLICATE_KEY"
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
        "referral_without_topic",
    ),
    DK: ("duplicate_key",),
    "UNKNOWN_POSITION": ("unknown_position",),
    "SIGN_OFF_REJECTED": ("sign_off_rejected",),
    "SIGN_OFF_INCOMPLETE": ("approval_ref_missing", "approved_digest_missing"),
    "MATERIAL_EXPOSURE_WITHOUT_CONTROL": ("control_missing",),
    "REFERRAL_PATH_MISSING": ("referral_path_missing",),
    "SIGN_OFF_DIGEST_MISMATCH": ("digest_mismatch",),
}
FAULT_REASONS = {"INTERNAL_ERROR": ("internal_error",)}
DIGEST_KEYS = (
    "engagement_reference",
    "reporting_period",
    "audience",
    "report",
    "presentation",
    "exposure_controls",
    "model_reference",
    "assumptions_log",
    "escalations",
    "referrals",
    "data_handling",
)
HEADINGS = [
    "Summary",
    "Material exposures and controls",
    "Non-material exposures",
    "Sponsor requests and escalations",
    "Assumptions and model",
    "Data handling",
    "Approval",
]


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
    from skills.finance.risk_position_board_report_drafter import skill

    return skill


@pytest.fixture(scope="module")
def run(module):
    return module.RiskPositionBoardReportDrafterSkill().execute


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


def position(ref, value="1000", currency="EUR", material=True, kind="market", **extra):
    entry = {
        "position_ref": ref,
        "exposure_type": kind,
        "exposure_value": value,
        "currency": currency,
        "materiality": "material" if material else "non_material",
    }
    entry.update(extra)
    return entry


def proposal(ref, kind="limit", text="Hold the desk limit.", topic=None):
    entry = {"position_ref": ref, "control_type": kind, "proposed_control": text}
    if topic is not None:
        entry["advice_topic"] = topic
    return entry


def assembled(positions, proposals=(), **changes):
    """An assemble request over ``positions`` with no sponsor request."""
    base = {"positions": positions, "control_proposals": list(proposals)}
    base["sponsor_requests"] = []
    return make(PE, {**base, **changes})


def non_material(count, value="1000", currencies=None):
    refs = ["N%03d" % n for n in range(count)]
    codes = currencies or ["EUR"] * count
    return [
        position(r, value, c, material=False, kind="operational")
        for r, c in zip(refs, codes)
    ]


def material_with_proposals(count):
    refs = ["M%03d" % n for n in range(count)]
    values = [str(5000 - n) for n in range(count)]
    return [position(r, v) for r, v in zip(refs, values)], [proposal(r) for r in refs]


def error_of(output):
    assert output["status"] == "error", output
    assert set(output) == {"status", "error"}
    assert set(output["error"]) == {"code", "detail"}
    return output["error"]["code"], output["error"]["detail"]


def canonical(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def section(output, heading):
    return [s["body"] for s in output["report"]["sections"] if s["heading"] == heading][
        0
    ]


def slide(output, title):
    return [
        s["bullets"] for s in output["presentation"]["slides"] if s["title"] == title
    ][0]


def oracle_digest(params, package):
    """The package digest computed in the test, from the eleven package fields."""
    obj = {
        key: params[key] if key in DIGEST_KEYS[:3] else package[key]
        for key in DIGEST_KEYS
    }
    text = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _rejects(run, base, changes, code, reason, path, **extra):
    detail = {"reason": reason, "path": path, **extra}
    assert error_of(run(make(base, changes))) == (code, detail)


PE_DIGEST = EXPECTED[PE]["package_digest"]
PE_PROPOSALS = PARAMS[PE]["control_proposals"]
APPROVED = {
    "approver_role": "chief_risk_officer",
    "status": "approved",
    "approval_ref": "CRO-2027-014",
    "approved_package_digest": PE_DIGEST,
}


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
    assert set(manifest["outputs"]) >= {"status", "report", "package_digest", "routing"}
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
    assert properties["action"]["enum"] == ["scaffold", "assemble"]


def test_manifest_matches_the_skill_constant(module):
    manifest = read_manifest()
    assert module.MANIFEST == {
        "name": manifest["name"],
        "version": manifest["version"],
        "parameters": manifest["parameters"],
    }


@pytest.mark.parametrize("name", CASES)
def test_every_params_fixture_passes_parameter_validation(module, name):
    skill = module.RiskPositionBoardReportDrafterSkill()
    assert skill.validate_params(make(name)) is True


def test_card_issuer_and_fields_match():
    card = read_json(BUNDLE / "card.json")
    manifest = read_manifest()
    assert card["issuer"] == manifest["issuer"]
    assert card["name"] == "Risk Position Board Report Drafter"
    assert card["description"] == manifest["short_description"]
    sample = read_json(FIXTURES / "card_ui_samples.json")
    assert card["ui_schema"]["type"] == "card"
    for field in card["ui_schema"]["fields"]:
        value = sample
        for part in field["key"].split("."):
            assert part in value, field["key"]
            value = value[part]
        assert field["label"]


def test_card_sample_equals_the_output_of_its_params_fixture(run):
    sample = read_json(FIXTURES / "card_ui_samples.json")
    assert canonical(sample) == canonical(run(make(PE)))


def test_actions_are_exactly_the_published_set(module):
    assert module.ACTIONS == ("scaffold", "assemble")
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


def _instructions(module):
    return read_text("instructions.md")


def _status_description(module):
    return read_manifest()["outputs"]["status"]["description"]


def _text_description(module):
    schema = read_json(BUNDLE / "schemas" / "request.schema.json")
    return schema["$defs"]["text"]["description"]


# Each statement once, worded as the code behaves, with the words it replaces.
# fmt: off
STATEMENTS = [
    pytest.param(
        _instructions,
        "- `engagement_reference`, `reporting_period` (`YYYY-MM`) and `model_reference` (`name`, `version`), reported "
        "as supplied, and `audience` (`board` or `risk_committee`), which the report title shows as `for the board` "
        "or `for the risk committee`.",
        "- `engagement_reference`, `reporting_period` (`YYYY-MM`), `audience` (`board` or `risk_committee`) and "
        "`model_reference` (`name`, `version`), reported as supplied.",
        id="audience-in-the-title",
    ),
    pytest.param(
        _status_description,
        "completed for a successful run; error for a contract violation (a code from the error registry) or an "
        "internal fault (INTERNAL_ERROR).",
        "completed for a successful run; error for a contract violation.",
        id="error-status",
    ),
    pytest.param(
        _instructions,
        "(existing controls: `none recorded` when there are none, otherwise up to the first five, then `and N more` "
        "when there are more than five)",
        "(existing controls show the first five, then `and N more`)",
        id="existing-controls-list",
    ),
    pytest.param(
        _instructions,
        "Slides: Overview; one slide per material position, at most 20, then, with more than 20, `Further material "
        "exposures` listing the rest; `Escalations` when any; `Data handling and approval`.",
        "one slide per material position (at most 20, then a list of the rest)",
        id="slide-of-the-rest",
    ),
    pytest.param(
        lambda module: module._cut.__doc__,
        'Over the cap: keep the longest prefix of at most cap - 3 characters that a space follows, else the first '
        'cap - 3 characters, and add "...".',
        (
            'Over the cap: cut before the last space within cap - 3 characters, else hard, and add "...".',
            'Cut before the last space within cap - 3 characters, else hard; add "...".',
        ),
        id="cut-rule-docstring",
    ),
    pytest.param(
        _instructions,
        "7. no `position_ref` repeated among the positions, and no topic repeated among the referral paths "
        "(`DUPLICATE_KEY`);",
        "7. no repeated `position_ref` or referral topic (`DUPLICATE_KEY`);",
        id="repeated-keys",
    ),
    pytest.param(
        _instructions,
        "6. every field's shape, pattern, enum, range, decimal grammar and text cap (checks 1 to 6 return "
        "`INVALID_REQUEST`);",
        "6. every field's shape, pattern, enum, range, decimal grammar and text cap;",
        id="code-of-checks-1-to-6",
    ),
    pytest.param(
        _instructions,
        "9. sign-off: `rejected` (`SIGN_OFF_REJECTED`), approval fields only when approved (`INVALID_REQUEST`, "
        "reason `field_not_allowed`), both present when approved (`SIGN_OFF_INCOMPLETE`);",
        "approval fields only when approved (`field_not_allowed`)",
        id="code-of-approval-fields",
    ),
    pytest.param(
        _instructions,
        "10. `control_proposals` only with `assemble` (`INVALID_REQUEST`, reason `field_not_allowed`);",
        "10. `control_proposals` only with `assemble`;",
        id="code-of-proposals-with-scaffold",
    ),
    pytest.param(
        _instructions,
        "11. each proposal in order: a known position (`UNKNOWN_POSITION`), not repeated (`DUPLICATE_KEY`), a "
        "`referral` with a topic (`INVALID_REQUEST`, reason `referral_without_topic`);",
        "a `referral` with a topic (`referral_without_topic`)",
        id="code-of-a-referral-without-topic",
    ),
    pytest.param(
        _instructions,
        "12. with `assemble`, a proposal for each material position, in rank order "
        "(`MATERIAL_EXPOSURE_WITHOUT_CONTROL`); 13. with `assemble`, a destination for each declared topic "
        "(`REFERRAL_PATH_MISSING`); 14. with `assemble`, when approved, the recorded digest equals the package "
        "digest (`SIGN_OFF_DIGEST_MISMATCH`).",
        "12. a proposal for each material position, in rank order (`MATERIAL_EXPOSURE_WITHOUT_CONTROL`); 13. a "
        "destination for each declared topic (`REFERRAL_PATH_MISSING`); 14. when approved, the recorded digest "
        "equals the package digest (`SIGN_OFF_DIGEST_MISMATCH`).",
        id="package-checks-run-with-assemble",
    ),
    pytest.param(
        lambda module: module._check_listed.__doc__,
        "Sponsor requests, the data terms, the sign-off record, then the optional lists, item by item.",
        "Sponsor requests, then the optional lists, item by item.",
        id="listed-checks-docstring",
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
        _instructions,
        "- `data_terms`: `confidentiality_level` and `retention_days` (a JSON integer written without a fraction or "
        "an exponent, from 1 to 3650).",
        "- `data_terms`: `confidentiality_level` and `retention_days` (1 to 3650).",
        id="retention-days-integer",
    ),
    pytest.param(
        lambda module: read_manifest()["parameters"]["properties"]["data_terms"]["description"],
        "Required. confidentiality_level (internal, confidential or restricted) and retention_days (a JSON integer "
        "written without a fraction or an exponent, from 1 to 3650).",
        "Required. confidentiality_level (internal, confidential or restricted) and retention_days (1 to 3650).",
        id="retention-days-integer-in-the-manifest",
    ),
    pytest.param(
        lambda module: module.PARAMETERS["properties"]["data_terms"]["description"],
        "Required. confidentiality_level (internal, confidential or restricted) and retention_days (a JSON integer "
        "written without a fraction or an exponent, from 1 to 3650).",
        "Required. confidentiality_level (internal, confidential or restricted) and retention_days (1 to 3650).",
        id="retention-days-integer-in-the-parameters",
    ),
    pytest.param(
        _instructions,
        "A section body longer than 4000 characters continues once in a `(part 2)` section: the body is split between "
        "the entries of its template, the Summary and each of the last four sections being one entry, Material "
        "exposures and controls one paragraph per material position and Non-material exposures one line per "
        "position, so a line feed in your text never starts an entry; the first part keeps whole entries, in order, "
        "while they fit in 4000 characters, and part 2 holds the rest; when the first entry alone is longer than "
        "4000 characters, the first part is its first 3997 characters followed by `...`, and part 2 holds the rest "
        "of the body from its 3998th character, the rest of that entry included.",
        (
            "A section body longer than 4000 characters continues once in a `(part 2)` section.",
            "the first part keeps whole paragraphs or lines, in order, while they fit in 4000 characters",
        ),
        id="section-part-two",
    ),
    pytest.param(
        lambda module: module._split_section.__doc__,
        'One section, or a section and its part 2 when the body exceeds the cap: the first part keeps whole entries '
        'while they fit in the cap, and part 2 holds the rest; when the first entry alone is longer than the cap, '
        'the first part is the first cap - 3 characters of the body followed by "...", and part 2 holds the rest of '
        'the body, the rest of that entry included.',
        'One section, or a section and its part 2 when the body exceeds the cap.',
        id="section-part-two-docstring",
    ),
    pytest.param(
        lambda module: read_manifest()["constitution"],
        "4. Require, with assemble, a proposal for every material exposure and a destination for every declared "
        "advice topic, and clear a package for delivery only when the recorded approval names its digest.",
        "4. Require a proposal for every material exposure",
        id="constitution-action-scope",
    ),
    pytest.param(
        lambda module: re.sub("\n *# ", " ", read_text("skill.py")),
        "Every amount goes through this private context; the thread's decimal context is never changed. Every "
        "field is set, so no value depends on the thread's decimal context or on the module defaults.",
        "the thread's decimal context is never read or changed.",
        id="decimal-context-comment",
    ),
    pytest.param(
        _instructions,
        "With a code from the error registry, the detail carries `reason`, `path` and, for a size cap, `limit`; it "
        "never repeats your text. The fault code `INTERNAL_ERROR` is not a contract violation; its `detail` holds "
        "only `reason` and `exception`. An unexpected internal fault returns it, with the reason `internal_error` "
        "and the exception class name.",
        (
            "The detail carries `reason`, `path` and, for a size cap, `limit`; it never repeats your text.",
            "An unexpected internal fault returns `INTERNAL_ERROR` with the exception class name only.",
        ),
        id="error-detail",
    ),
]
# fmt: on


@pytest.mark.parametrize(("read", "statement", "replaced"), STATEMENTS)
def test_bundle_texts_state_what_the_code_does(module, read, statement, replaced):
    text = collapsed(read(module))
    assert collapsed(statement) in text
    for old in replaced if isinstance(replaced, tuple) else (replaced,):
        assert collapsed(old) not in text


# --------------------------------------------------------------------------
# The worked examples
# --------------------------------------------------------------------------


def test_scaffold_returns_ranked_control_slots(run):
    output = run(make(SC))
    assert canonical(output) == canonical(EXPECTED[SC])
    assert [s["position_ref"] for s in output["control_slots"]] == [
        "PX-2",
        "PX-1",
        "PX-3",
    ]


def test_assemble_holds_a_pending_package(run):
    output = run(make(PE))
    assert canonical(output) == canonical(EXPECTED[PE])
    assert output["routing"]["delivery_permitted"] is False
    assert output["package_digest"] == PE_DIGEST


def test_assemble_clears_an_approved_package(run):
    approved, pending = run(make(AP)), run(make(PE))
    assert canonical(approved) == canonical(EXPECTED[AP])
    assert approved["package_digest"] == pending["package_digest"]
    assert {k: v for k, v in approved.items() if k != "routing"} == {
        k: v for k, v in pending.items() if k != "routing"
    }


def test_assemble_attaches_a_referral_and_withholds_notes(run):
    output = run(make(RR))
    assert canonical(output) == canonical(EXPECTED[RR])
    assert section(output, "Material exposures and controls") == (
        "PX-9: counterparty exposure of 450000.00 USD. Existing controls: none "
        "recorded. Proposed referral: Refer the collateral terms to counsel before "
        "renewal. Referred (legal): external_counsel_queue."
    )
    assert "Collateral agreement" not in canonical(output)


@pytest.mark.parametrize("name", CASES)
def test_reference_fixtures_match_expected_outputs(run, name):
    params = make(name)
    before = canonical(params)
    for _ in range(2):
        assert canonical(run(params)) == canonical(EXPECTED[name])
    assert canonical(params) == before


def test_material_exposure_without_a_proposal_is_rejected(run):
    changes = {"control_proposals": PE_PROPOSALS[1:]}
    code = "MATERIAL_EXPOSURE_WITHOUT_CONTROL"
    _rejects(run, PE, changes, code, "control_missing", "positions[1]")


def test_advice_topic_without_a_destination_is_rejected(run):
    path = "control_proposals[0].advice_topic"
    reason = "referral_path_missing"
    _rejects(run, RR, {"referral_paths": DROP}, "REFERRAL_PATH_MISSING", reason, path)


def test_rejected_sign_off_is_rejected(run):
    changes = {
        "sign_off": {"approver_role": "chief_risk_officer", "status": "rejected"}
    }
    reason = "sign_off_rejected"
    _rejects(run, PE, changes, "SIGN_OFF_REJECTED", reason, "sign_off.status")


def test_approval_of_a_different_package_is_rejected(run):
    """The digest of another package, built with one position changed."""
    other = run(make(PE, {"positions.2.exposure_value": "15000.51"}))
    assert other["status"] == "completed"
    assert other["package_digest"] != PE_DIGEST
    changes = {"sign_off.approved_package_digest": other["package_digest"]}
    code, path = "SIGN_OFF_DIGEST_MISMATCH", "sign_off.approved_package_digest"
    _rejects(run, AP, changes, code, "digest_mismatch", path)


def test_json_number_exposure_value_is_rejected(run):
    changes = {"positions.0.exposure_value": 800000}
    _rejects(run, SC, changes, IR, "invalid_type", "positions[0].exposure_value")


def test_sponsor_request_on_an_unknown_position_is_rejected(run):
    changes = {"sponsor_requests.0.position_ref": "PX-77"}
    path = "sponsor_requests[0].position_ref"
    _rejects(run, PE, changes, "UNKNOWN_POSITION", "unknown_position", path)


def test_approval_without_a_reference_is_rejected(run):
    changes = {"sign_off.approval_ref": DROP}
    reason, path = "approval_ref_missing", "sign_off.approval_ref"
    _rejects(run, AP, changes, "SIGN_OFF_INCOMPLETE", reason, path)


# --------------------------------------------------------------------------
# Ranking, totals, sections and slides
# --------------------------------------------------------------------------


def test_ranking_ties_are_broken_by_reference(run):
    positions = [
        position("PX-a", "500"),
        position("PX-B", "500"),
        position("PX-C", "900", material=False),
        position("PX-A", "500"),
    ]
    output = run(assembled(positions, [proposal(p) for p in ("PX-a", "PX-B", "PX-A")]))
    refs = [entry["position_ref"] for entry in output["exposure_controls"]]
    assert refs == ["PX-A", "PX-B", "PX-a", "PX-C"]


@pytest.mark.parametrize(
    ("positions", "overall", "material"),
    [
        pytest.param(
            [
                position("A1", "10", "USD"),
                position("A2", "5.5", "CHF", False),
                position("A3", "1", "EUR"),
            ],
            "CHF 5.50; EUR 1.00; USD 10.00",
            "EUR 1.00; USD 10.00",
            id="sorted-by-code",
        ),
        pytest.param(
            [position("A1", "10", "USD", False), position("A2", "0.01", "USD", False)],
            "USD 10.01",
            "none",
            id="no-material-position",
        ),
    ],
)
def test_totals_are_per_currency(run, positions, overall, material):
    proposals = [
        proposal(p["position_ref"]) for p in positions if p["materiality"] == "material"
    ]
    body = section(run(assembled(positions, proposals)), "Summary")
    assert f"Exposure by currency: {overall}. " in body
    assert f"Material exposure by currency: {material}. " in body


def test_long_sections_continue_in_a_second_part(run):
    output = run(assembled(non_material(200)))
    sections = output["report"]["sections"]
    headings = [s["heading"] for s in sections]
    assert headings == HEADINGS[:3] + ["Non-material exposures (part 2)"] + HEADINGS[3:]
    lines = [
        f"N{n:03d}: operational exposure of 1000.00 EUR. Control: monitoring."
        for n in range(200)
    ]
    first, second = sections[2]["body"], sections[3]["body"]
    kept = first.count("\n") + 1
    assert first == "\n".join(lines[:kept]) and second == "\n".join(lines[kept:])
    assert len(first) <= 4000 < len(first) + 1 + len(lines[kept])
    assert section(output, "Material exposures and controls") == "None."


def test_first_paragraph_longer_than_the_section_cap_is_cut_hard(run):
    codes = [f"{chr(65 + n // 26)}{chr(65 + n % 26)}X" for n in range(200)]
    positions = non_material(200, "999999999999999.99", codes)
    output = run(assembled(positions))
    sections = output["report"]["sections"]
    assert [s["heading"] for s in sections[:2]] == ["Summary", "Summary (part 2)"]
    totals = "; ".join(f"{code} 999999999999999.99" for code in sorted(codes))
    whole = (
        "Reporting period 2027-01. Positions: 200 (material: 0, non-material: 200). "
        f"Exposure by currency: {totals}. Material exposure by currency: none. "
        "Risk model: var-engine 3.2.0."
    )
    assert len(whole) > 4000
    assert sections[0]["body"] == whole[:3997] + "..."
    assert sections[1]["body"] == whole[3997:]


def test_more_than_twenty_material_positions(run):
    positions, proposals = material_with_proposals(22)
    output = run(assembled(positions, proposals))
    titles = [s["title"] for s in output["presentation"]["slides"]]
    assert titles[0] == "Overview" and titles[-1] == "Data handling and approval"
    assert titles[1:21] == [f"M{n:03d}: market exposure" for n in range(20)]
    assert titles[21] == "Further material exposures"
    assert slide(output, "Further material exposures") == ["M020", "M021"]
    assert titles == (
        ["Overview"]
        + [f"M{n:03d}: market exposure" for n in range(20)]
        + ["Further material exposures", "Data handling and approval"]
    )


LONG_WORDS = ("Rebalance the hedge book " * 60)[:1000]


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("Hold the limit.", id="short"),
        pytest.param(LONG_WORDS, id="cut-before-the-last-space"),
        pytest.param("x" * 1000, id="only-the-prefix-holds-spaces"),
    ],
)
def test_bullets_are_cut_at_their_cap(run, text):
    """The cut applies to the whole bullet, prefix included."""
    output = run(make(PE, {"control_proposals.0.proposed_control": text}))
    bullet = slide(output, "PX-2: market exposure")[1]
    whole = "Proposed limit: " + text
    expected = whole if len(whole) <= 300 else whole[: whole.rfind(" ", 0, 298)] + "..."
    assert bullet == expected and len(bullet) <= 300
    assert output["exposure_controls"][0]["proposed_control"] == text
    assert ("Proposed limit: " + text) in section(
        output, "Material exposures and controls"
    )


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param("a" * 300, "a" * 300, id="at-the-cap"),
        pytest.param("ab " + "c" * 400, "ab...", id="before-the-last-space"),
        pytest.param(
            "x" * 297 + " tail" + "y" * 10,
            "x" * 297 + "...",
            id="space-right-after-297",
        ),
        pytest.param("x" * 400, "x" * 297 + "...", id="hard-cut"),
        pytest.param(
            "a" * 100 + " " + "b" * 196 + " " + "c" * 10,
            "a" * 100 + " " + "b" * 196 + "...",
            id="earlier-space-and-a-space-at-index-297",
        ),
        pytest.param(
            "a" * 100 + " " + "b" * 197 + " " + "c" * 10,
            "a" * 100 + "...",
            id="earlier-space-and-a-space-at-index-298",
        ),
    ],
)
def test_bullet_cut_rule(module, text, expected):
    assert module._cut(text, 300) == expected


# The bullet is "Proposed limit: " and the text; its spaces stand at indexes 8
# and 15, then at 16 plus the index of each space of the text.
# fmt: off
CUT_EDGES = [
    pytest.param("x" * 200 + " " + "y" * 83, "Proposed limit: " + "x" * 200 + " " + "y" * 83,
                 id="bullet-of-300-characters-is-kept"),
    pytest.param("x" * 200 + " " + "y" * 84, "Proposed limit: " + "x" * 200 + "...",
                 id="bullet-of-301-characters-is-cut"),
    pytest.param("x" * 281 + " " + "y" * 10, "Proposed limit: " + "x" * 281 + "...",
                 id="space-at-index-297-is-a-cut-point"),
    pytest.param("x" * 282 + " " + "y" * 10, "Proposed limit:...", id="space-at-index-298-is-not"),
]
# fmt: on


@pytest.mark.parametrize(("text", "expected"), CUT_EDGES)
def test_bullet_cuts_at_the_edges_of_the_cap(run, text, expected):
    output = run(make(PE, {"control_proposals.0.proposed_control": text}))
    assert output["status"] == "completed", output.get("error")
    assert slide(output, "PX-2: market exposure")[1] == expected


def test_sponsor_requests_are_never_applied(run):
    with_request = run(make(PE))
    without = run(make(PE, {"sponsor_requests": []}))
    assert with_request.keys() == without.keys()
    changed = {k for k in with_request if with_request[k] != without[k]}
    assert changed == {"report", "presentation", "escalations", "package_digest"}
    assert len(with_request["report"]["sections"]) == len(without["report"]["sections"])
    differing = [
        a["heading"]
        for a, b in zip(
            with_request["report"]["sections"], without["report"]["sections"]
        )
        if a != b
    ]
    assert differing == ["Sponsor requests and escalations"]
    assert section(with_request, "Sponsor requests and escalations") == (
        "Sponsor requests received: 1. Applied: 0. Escalated: PX-1."
    )
    detail = (
        "A sponsor request of type soften concerns a material exposure; "
        "the exposure is reported unchanged."
    )
    expected = deepcopy(without["presentation"]["slides"])
    titles = [s["title"] for s in expected]
    expected[titles.index("PX-1: credit exposure")]["bullets"].append(detail)
    expected.insert(-1, {"title": "Escalations", "bullets": ["PX-1: " + detail]})
    slides = with_request["presentation"]["slides"]
    assert len(slides) == len(expected)
    assert slides == expected
    assert "Escalations" not in titles
    assert "Present the credit figure" not in canonical(with_request)


def test_digest_ignores_the_sign_off_status(run):
    assert (
        run(make(AP))["package_digest"] == run(make(PE))["package_digest"] == PE_DIGEST
    )


# fmt: off
DIGEST_CHANGES = [
    pytest.param({"engagement_reference": "ENG-205"}, id="engagement"),
    pytest.param({"reporting_period": "2027-02"}, id="period"),
    pytest.param({"audience": "board"}, id="audience"),
    pytest.param({"model_reference.version": "3.2.1"}, id="model"),
    pytest.param({"positions.2.exposure_value": "15000.51"}, id="position-value"),
    pytest.param({"control_proposals.1.proposed_control": "Daily review."}, id="proposal"),
    pytest.param({"assumptions": [{"statement": "Rates hold.", "basis": "Desk view"}]}, id="assumptions"),
    pytest.param({"sponsor_requests.0.request_type": "omit"}, id="escalation"),
    pytest.param({"data_terms.retention_days": 366}, id="data-handling"),
    pytest.param({"positions.0.notes": "Collateral call pending."}, id="notes"),
]
# fmt: on


@pytest.mark.parametrize("changes", DIGEST_CHANGES)
def test_digest_changes_with_any_package_field(run, changes):
    output = run(make(PE, changes))
    assert output["status"] == "completed"
    assert output["package_digest"] != PE_DIGEST


def test_digest_with_a_referral_changes_with_the_referral_path(run):
    output = run(make(RR, {"referral_paths.0.path": "general_counsel_queue"}))
    assert output["package_digest"] != EXPECTED[RR]["package_digest"]


@pytest.mark.parametrize("name", (PE, RR, AP))
def test_digest_matches_an_independent_computation(run, name):
    output = run(make(name))
    assert oracle_digest(PARAMS[name], EXPECTED[name]) == output["package_digest"]
    assert oracle_digest(PARAMS[name], output) == output["package_digest"]


@pytest.mark.parametrize(
    ("period", "days", "until"),
    [
        pytest.param("2027-01", 365, "2028-01-31", id="january"),
        pytest.param("2027-02", 30, "2027-03-30", id="february"),
        pytest.param("2027-04", 1, "2027-05-01", id="thirty-day-month"),
        pytest.param("2027-12", 1, "2028-01-01", id="december"),
        pytest.param("2028-02", 1, "2028-03-01", id="leap-february"),
        pytest.param("2024-02", 365, "2025-02-28", id="from-leap-day"),
        pytest.param("2027-04", 3650, "2037-04-27", id="longest-term"),
    ],
)
def test_retention_end_date(run, period, days, until):
    output = run(
        make(PE, {"reporting_period": period, "data_terms.retention_days": days})
    )
    assert output["data_handling"]["retain_until"] == until
    assert f"until {until}." in section(output, "Data handling")


def test_retention_end_after_the_last_calendar_day_is_a_fault(run):
    """A known limit of this version: no date after 9999-12-31 can be computed."""
    output = run(
        make(PE, {"reporting_period": "9999-12", "data_terms.retention_days": 1})
    )
    detail = {"reason": "internal_error", "exception": "OverflowError"}
    assert output == {
        "status": "error",
        "error": {"code": "INTERNAL_ERROR", "detail": detail},
    }


@pytest.mark.parametrize(
    ("value", "shown"),
    [
        pytest.param("15000.5", "15000.50", id="one-decimal"),
        pytest.param("2100000", "2100000.00", id="whole"),
        pytest.param("0", "0.00", id="zero"),
        pytest.param("0.05", "0.05", id="cents"),
        pytest.param("999999999999999.99", "999999999999999.99", id="largest"),
    ],
)
def test_amounts_render_with_two_decimals(run, value, shown):
    output = run(make(SC, {"positions.2.exposure_value": value}))
    summaries = [slot["exposure_summary"] for slot in output["control_slots"]]
    assert f"operational exposure of {shown} USD" in summaries


@pytest.mark.parametrize(
    ("level", "shown"),
    [
        pytest.param("internal", True, id="internal"),
        pytest.param("confidential", True, id="confidential"),
        pytest.param("restricted", False, id="restricted"),
    ],
)
def test_notes_follow_the_confidentiality_level(run, level, shown):
    changes = {
        "data_terms.confidentiality_level": level,
        "positions.1.notes": "Desk under review.",
    }
    output = run(make(PE, changes))
    body = section(output, "Material exposures and controls")
    assert ("Notes: Desk under review." in body) is shown
    assert output["data_handling"]["notes_in_report"] is shown
    assert output["data_handling"]["notes_in_slides"] is False
    assert "Desk under review" not in canonical(output["presentation"])


@pytest.mark.parametrize(
    ("controls", "shown"),
    [
        pytest.param([], "none recorded", id="none"),
        pytest.param(["c1"], "c1", id="one"),
        pytest.param(["c1", "c2", "c3", "c4", "c5"], "c1; c2; c3; c4; c5", id="five"),
        pytest.param(
            ["c%d" % n for n in range(1, 8)],
            "c1; c2; c3; c4; c5; and 2 more",
            id="seven",
        ),
    ],
)
def test_existing_controls_are_listed_five_at_most(run, controls, shown):
    output = run(make(PE, {"positions.1.existing_controls": controls}))
    body = section(output, "Material exposures and controls")
    assert body.startswith(
        f"PX-2: market exposure of 2100000.00 EUR. Existing controls: {shown}. Proposed"
    )


def test_referrals_and_escalations_follow_their_orders(run):
    paths = [
        {"topic": "investment", "path": "advice_desk"},
        {"topic": "legal", "path": "counsel"},
    ]
    proposals = [
        proposal("PX-1", topic="legal"),
        proposal("PX-2", "referral", topic="investment"),
    ]
    requests = [
        {"position_ref": "PX-1", "request_type": "omit", "text": "Leave it out."},
        {"position_ref": "PX-2", "request_type": "reword", "text": "Call it a range."},
        {"position_ref": "PX-1", "request_type": "soften", "text": "Tone it down."},
    ]
    changes = {
        "referral_paths": paths,
        "control_proposals": proposals,
        "sponsor_requests": requests,
    }
    output = run(make(PE, changes))
    assert output["referrals"] == [
        {"position_ref": "PX-2", "topic": "investment", "referral_path": "advice_desk"},
        {"position_ref": "PX-1", "topic": "legal", "referral_path": "counsel"},
    ]
    assert [(e["position_ref"], e["request_type"]) for e in output["escalations"]] == [
        ("PX-1", "omit"),
        ("PX-2", "reword"),
        ("PX-1", "soften"),
    ]
    assert section(output, "Sponsor requests and escalations") == (
        "Sponsor requests received: 3. Applied: 0. Escalated: PX-2, PX-1."
    )


def test_several_sponsor_requests_may_name_one_material_position(run):
    """A position named by two requests is not a repeated key: two escalations."""
    requests = [
        {"position_ref": "PX-1", "request_type": "soften", "text": "Show a range."},
        {"position_ref": "PX-1", "request_type": "omit", "text": "Leave it out."},
    ]
    output = run(make(PE, {"sponsor_requests": requests}))
    assert output["status"] == "completed", output.get("error")
    detail = (
        "A sponsor request of type %s concerns a material exposure; the exposure is "
        "reported unchanged."
    )
    assert output["escalations"] == [
        {
            "position_ref": "PX-1",
            "trigger": "sponsor_request_on_material",
            "request_type": kind,
            "detail": detail % kind,
        }
        for kind in ("soften", "omit")
    ]
    assert section(output, "Sponsor requests and escalations") == (
        "Sponsor requests received: 2. Applied: 0. Escalated: PX-1."
    )


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("Hold the limit.", id="no-break-space"),
        pytest.param("Hold the limit.", id="line-separator"),
        pytest.param("Hold the　limit.", id="wide-space"),
        pytest.param("Hold the~limit.", id="tilde"),
        pytest.param("Hold the" + chr(0xD7FF) + "limit.", id="below-the-surrogates"),
        pytest.param("Hold the" + chr(0xE000) + "limit.", id="above-the-surrogates"),
        pytest.param(chr(0x00A0) * 12, id="only-no-break-spaces"),
        pytest.param(chr(0x2028) * 12, id="only-line-separators"),
        pytest.param(chr(0x2029) * 12, id="only-paragraph-separators"),
        pytest.param(chr(0x3000) * 12, id="only-wide-spaces"),
    ],
)
def test_unicode_spaces_and_separators_are_ordinary_text(run, text):
    plain = run(make(PE))
    output = run(make(PE, {"control_proposals.0.proposed_control": text}))
    assert output["status"] == "completed", output.get("error")
    assert output.keys() == plain.keys()
    changed = {key for key in output if output[key] != plain[key]}
    assert changed == {"report", "presentation", "exposure_controls", "package_digest"}
    assert output["exposure_controls"][0]["proposed_control"] == text
    body = section(output, "Material exposures and controls")
    assert f"Proposed limit: {text}" in body
    assert len(body.split("\n")) == len(
        section(plain, "Material exposures and controls").split("\n")
    )
    assert slide(output, "PX-2: market exposure")[1] == f"Proposed limit: {text}"


# --------------------------------------------------------------------------
# The contract errors and their order
# --------------------------------------------------------------------------


def case(name, base, changes, code, reason, path, **extra):
    return pytest.param(
        base, changes, code, {"reason": reason, "path": path, **extra}, id=name
    )


REJECTED = {"approver_role": "chief_risk_officer", "status": "rejected"}
REFERRAL_NONE = [proposal("PX-2", "referral"), PE_PROPOSALS[1]]

# fmt: off
ERROR_CASES = [
    case("request-not-an-object", lambda: [make(PE)], {}, IR, "parameters_not_object", ""),
    case("request-not-an-object-with-an-action", lambda: [{"action": "deliver"}], {}, IR, "parameters_not_object", ""),
    case("unknown-action", PE, {"action": "deliver"}, IR, "unknown_action", "action"),
    case("unknown-key", PE, {"extra": 1}, IR, "unknown_key", ""),
    case("missing-field", PE, {"audience": DROP}, IR, "missing_field", "audience"),
    case("invalid-type", SC, {"positions.0.exposure_value": 800000}, IR, "invalid_type", "positions[0].exposure_value"),
    case("invalid-value", PE, {"reporting_period": "2027-13"}, IR, "invalid_value", "reporting_period"),
    case("out-of-range", PE, {"data_terms.retention_days": 0}, IR, "out_of_range", "data_terms.retention_days"),
    case("size-cap", PE, {"positions": non_material(201)}, IR, "size_cap", "positions", limit=200),
    case("proposals-with-scaffold", SC, {"control_proposals": PE_PROPOSALS}, IR, "field_not_allowed",
         "control_proposals"),
    case("approval-fields-while-pending", PE, {"sign_off.approval_ref": "CRO-1"}, IR, "field_not_allowed",
         "sign_off.approval_ref"),
    case("referral-without-topic", PE, {"control_proposals": REFERRAL_NONE}, IR, "referral_without_topic",
         "control_proposals[0].advice_topic"),
    case("repeated-position", PE, {"positions.2.position_ref": "PX-1"}, DK, "duplicate_key",
         "positions[2].position_ref"),
    case("repeated-proposal", PE, {"control_proposals.1.position_ref": "PX-2"}, DK, "duplicate_key",
         "control_proposals[1].position_ref"),
    case("repeated-referral-topic", RR, {"referral_paths.+": {"topic": "legal", "path": "other_queue"}}, DK,
         "duplicate_key", "referral_paths[1].topic"),
    case("sponsor-request-unknown-position", PE, {"sponsor_requests.0.position_ref": "PX-77"}, "UNKNOWN_POSITION",
         "unknown_position", "sponsor_requests[0].position_ref"),
    case("proposal-unknown-position", PE, {"control_proposals.0.position_ref": "PX-77"}, "UNKNOWN_POSITION",
         "unknown_position", "control_proposals[0].position_ref"),
    case("sign-off-rejected", PE, {"sign_off": REJECTED}, "SIGN_OFF_REJECTED", "sign_off_rejected", "sign_off.status"),
    case("approved-without-reference", AP, {"sign_off.approval_ref": DROP}, "SIGN_OFF_INCOMPLETE",
         "approval_ref_missing", "sign_off.approval_ref"),
    case("approved-without-digest", AP, {"sign_off.approved_package_digest": DROP}, "SIGN_OFF_INCOMPLETE",
         "approved_digest_missing", "sign_off.approved_package_digest"),
    case("material-without-proposal", PE, {"control_proposals": PE_PROPOSALS[1:]}, "MATERIAL_EXPOSURE_WITHOUT_CONTROL",
         "control_missing", "positions[1]"),
    case("topic-without-destination", RR, {"referral_paths": DROP}, "REFERRAL_PATH_MISSING", "referral_path_missing",
         "control_proposals[0].advice_topic"),
    case("approved-digest-differs", AP, {"sign_off.approved_package_digest": "0" * 64}, "SIGN_OFF_DIGEST_MISMATCH",
         "digest_mismatch", "sign_off.approved_package_digest"),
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


# Each entry violates two checks; the earlier check of the documented order
# wins. The steps: 1 object, 2 action, 3 unknown top-level keys, 4 required
# fields and top-level types, 5 size caps, 6 item shapes, 7 repeated keys,
# 8 sponsor request positions, 9 sign-off, 10 proposals allowed, 11 each
# proposal, 12 a proposal per material position, 13 referral destinations,
# 14 the package digest.
# fmt: off
ORDER_CASES = [
    order("action-before-keys", (2, 3), PE, {"action": "deliver", "extra": 1}, IR, "unknown_action", "action"),
    order("keys-before-required", (3, 4), PE, {"extra": 1, "audience": DROP}, IR, "unknown_key", ""),
    order("required-before-caps", (4, 5), PE, {"audience": DROP, "positions": non_material(201)}, IR,
          "missing_field", "audience"),
    order("caps-before-shapes", (5, 6), PE, {"positions": non_material(201), "reporting_period": "2027-13"}, IR,
          "size_cap", "positions", limit=200),
    order("shapes-before-repeats", (6, 7), PE, {"reporting_period": "2027-13", "positions.2.position_ref": "PX-1"}, IR,
          "invalid_value", "reporting_period"),
    order("repeats-before-sponsor-positions", (7, 8), PE,
          {"positions.2.position_ref": "PX-1", "sponsor_requests.0.position_ref": "PX-77"},
          DK, "duplicate_key", "positions[2].position_ref"),
    order("sponsor-positions-before-sign-off", (8, 9), PE, {"sponsor_requests.0.position_ref": "PX-77",
          "sign_off": REJECTED}, "UNKNOWN_POSITION", "unknown_position", "sponsor_requests[0].position_ref"),
    order("sign-off-before-proposals-allowed", (9, 10), SC, {"sign_off": REJECTED, "control_proposals": PE_PROPOSALS},
          "SIGN_OFF_REJECTED", "sign_off_rejected", "sign_off.status"),
    order("proposals-allowed-before-each-proposal", (10, 11), SC,
          {"control_proposals": [proposal("PX-77")]}, IR, "field_not_allowed", "control_proposals"),
    order("each-proposal-before-material-coverage", (11, 12), PE, {"control_proposals": [proposal("PX-77")]},
          "UNKNOWN_POSITION", "unknown_position", "control_proposals[0].position_ref"),
    order("material-coverage-before-destinations", (12, 13), PE,
          {"control_proposals": [PE_PROPOSALS[1], proposal("PX-3", topic="legal")]},
          "MATERIAL_EXPOSURE_WITHOUT_CONTROL", "control_missing", "positions[1]"),
    order("destinations-before-digest", (13, 14), PE,
          {"control_proposals.0.advice_topic": "investment",
           "sign_off": {**APPROVED, "approved_package_digest": "0" * 64}},
          "REFERRAL_PATH_MISSING", "referral_path_missing", "control_proposals[0].advice_topic"),
    order("positions-before-referral-topics", (7, 7), RR,
          {"positions.+": position("PX-9", "1", material=False), "referral_paths.+": {"topic": "legal", "path": "q"}},
          DK, "duplicate_key", "positions[1].position_ref"),
    order("rejected-before-approval-fields", (9, 9), PE,
          {"sign_off": {**REJECTED, "approval_ref": "CRO-1"}}, "SIGN_OFF_REJECTED", "sign_off_rejected",
          "sign_off.status"),
    order("approval-reference-before-digest-field", (9, 9), PE,
          {"sign_off.approval_ref": "CRO-1", "sign_off.approved_package_digest": "0" * 64}, IR, "field_not_allowed",
          "sign_off.approval_ref"),
    order("digest-field-while-pending", (9, 9), PE, {"sign_off.approved_package_digest": "0" * 64}, IR,
          "field_not_allowed", "sign_off.approved_package_digest"),
    order("missing-reference-before-missing-digest", (9, 9), AP,
          {"sign_off.approval_ref": DROP, "sign_off.approved_package_digest": DROP}, "SIGN_OFF_INCOMPLETE",
          "approval_ref_missing", "sign_off.approval_ref"),
    order("unknown-before-repeated-proposal", (11, 11), PE,
          {"control_proposals": [proposal("PX-77"), proposal("PX-2"), proposal("PX-2")]},
          "UNKNOWN_POSITION", "unknown_position", "control_proposals[0].position_ref"),
    order("repeated-before-referral-topic", (11, 11), PE,
          {"control_proposals": [proposal("PX-2"), proposal("PX-2", "referral")]},
          DK, "duplicate_key", "control_proposals[1].position_ref"),
]
# fmt: on

# Adjacent checks that one request cannot fail together have no pair entry;
# each of the two checks has its own case in the error table.
UNPRODUCIBLE_PAIRS = {(1, 2): "a request that is not an object has no action to check"}


def test_pairwise_table_covers_every_adjacent_pair():
    pairs = {p.values[0] for p in ORDER_CASES if p.values[0][1] == p.values[0][0] + 1}
    every_pair = {(step, step + 1) for step in range(1, 14)}
    assert pairs == every_pair - set(UNPRODUCIBLE_PAIRS)
    assert not pairs & set(UNPRODUCIBLE_PAIRS)


@pytest.mark.parametrize(("steps", "base", "changes", "code", "detail"), ORDER_CASES)
def test_first_violation_wins_in_documented_order(
    run, steps, base, changes, code, detail
):
    output = run(make(base, changes))
    assert output == {"status": "error", "error": {"code": code, "detail": detail}}


# --------------------------------------------------------------------------
# Schemas, error details and faults
# --------------------------------------------------------------------------

SCHEMA_CASES = [pytest.param((name, None), id=name) for name in CASES]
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
    (PE, {MARK: 1}),
    (PE, {"positions.0." + MARK: 1}),
    (PE, {"engagement_reference": MARK + " x"}),
    (PE, {"model_reference.name": MARK + "\x00"}),
    (PE, {"positions.0.notes": MARK * 70}),
    (PE, {"positions.0.existing_controls": [MARK + "\x01"]}),
    (PE, {"sponsor_requests.0.position_ref": MARK}),
    (PE, {"sponsor_requests.0.text": MARK, "sign_off": REJECTED}),
    (PE, {"control_proposals.0.position_ref": MARK}),
    (PE, {"control_proposals.0.proposed_control": MARK, "control_proposals.0.advice_topic": "legal"}),
    (RR, {"referral_paths.0.path": MARK, "sign_off": REJECTED}),
    (PE, {"assumptions": [{"statement": MARK, "basis": MARK + "\x7f"}]}),
    (AP, {"sign_off.approval_ref": MARK + "!"}),
]
# fmt: on


def test_error_details_never_echo_input_text(run):
    outputs = [run(make(*request_)) for request_ in ECHO_CASES]
    outputs += [run(make(*request_)) for request_ in ERROR_REQUESTS.values()]
    for output in outputs:
        _, detail = error_of(output)
        assert MARK not in canonical(output)
        assert list(detail)[:2] == ["reason", "path"]
        assert set(detail) <= {"reason", "path", "limit"}
        assert detail["path"] == "" or PATH_SHAPE.fullmatch(detail["path"])


def test_internal_fault_returns_only_the_fault_envelope(module, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("planted fault text")

    monkeypatch.setattr(module, "_ranked", broken)
    output = module.RiskPositionBoardReportDrafterSkill().execute(make(PE))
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

ASSUMPTION = [{"statement": "Rates hold.", "basis": "Desk view"}]
# fmt: off
UNKNOWN_KEY_CASES = [
    pytest.param(PE, {"extra": 1}, "", id="top-level"),
    pytest.param(PE, {"model_reference.extra": 1}, "model_reference", id="model"),
    pytest.param(PE, {"positions.0.extra": 1}, "positions[0]", id="position"),
    pytest.param(PE, {"sponsor_requests.0.extra": 1}, "sponsor_requests[0]", id="sponsor-request"),
    pytest.param(PE, {"data_terms.extra": 1}, "data_terms", id="data-terms"),
    pytest.param(PE, {"sign_off.extra": 1}, "sign_off", id="sign-off"),
    pytest.param(RR, {"referral_paths.0.extra": 1}, "referral_paths[0]", id="referral-path"),
    pytest.param(PE, {"assumptions": [{**ASSUMPTION[0], "extra": 1}]}, "assumptions[0]", id="assumption"),
    pytest.param(PE, {"control_proposals.0.extra": 1}, "control_proposals[0]", id="proposal"),
]
MISSING_FIELD_CASES = [
    pytest.param(PE, {"audience": DROP}, "audience", id="top-level"),
    pytest.param(PE, {"positions.0.currency": DROP}, "positions[0].currency", id="position"),
    pytest.param(PE, {"model_reference.version": DROP}, "model_reference.version", id="model"),
    pytest.param(PE, {"data_terms.retention_days": DROP}, "data_terms.retention_days", id="data-terms"),
    pytest.param(PE, {"sign_off.status": DROP}, "sign_off.status", id="sign-off"),
    pytest.param(PE, {"sponsor_requests.0.text": DROP}, "sponsor_requests[0].text", id="sponsor-request"),
    pytest.param(RR, {"referral_paths.0.path": DROP}, "referral_paths[0].path", id="referral-path"),
    pytest.param(PE, {"assumptions": [{"statement": "Rates hold."}]}, "assumptions[0].basis", id="assumption"),
    pytest.param(PE, {"control_proposals.0.control_type": DROP}, "control_proposals[0].control_type", id="proposal"),
]
TYPE_CASES = [
    pytest.param(SC, "positions.0.exposure_value", True, "positions[0].exposure_value", id="value-boolean"),
    pytest.param(SC, "positions.0.exposure_value", 800000.0, "positions[0].exposure_value", id="value-fraction"),
    pytest.param(PE, "data_terms.retention_days", "30", "data_terms.retention_days", id="days-string"),
    pytest.param(PE, "data_terms.retention_days", True, "data_terms.retention_days", id="days-boolean"),
    pytest.param(PE, "model_reference", "var-engine", "model_reference", id="model-string"),
    pytest.param(PE, "positions", {}, "positions", id="positions-object"),
    pytest.param(PE, "positions.0", "PX-1", "positions[0]", id="position-string"),
    pytest.param(PE, "positions.0.existing_controls", "c1", "positions[0].existing_controls", id="controls-string"),
    pytest.param(PE, "positions.0.existing_controls", [7], "positions[0].existing_controls[0]", id="control-number"),
    pytest.param(PE, "positions.0.notes", 7, "positions[0].notes", id="notes-number"),
    pytest.param(PE, "sponsor_requests.0.text", 7, "sponsor_requests[0].text", id="request-text-number"),
    pytest.param(PE, "sign_off.approval_ref", 7, "sign_off.approval_ref", id="approval-ref-number"),
    pytest.param(RR, "referral_paths.0.path", 7, "referral_paths[0].path", id="referral-path-number"),
    pytest.param(PE, "assumptions", [{"statement": 7, "basis": "x"}], "assumptions[0].statement",
                 id="statement-number"),
    pytest.param(PE, "control_proposals.0.proposed_control", 7, "control_proposals[0].proposed_control",
                 id="proposal-number"),
    pytest.param(PE, "control_proposals.0.advice_topic", 7, "control_proposals[0].advice_topic", id="topic-number"),
]
TEXT_FIELDS = [
    ("model-name", PE, "model_reference.name", "model_reference.name"),
    ("existing-control", PE, "positions.0.existing_controls", "positions[0].existing_controls[0]"),
    ("notes", PE, "positions.0.notes", "positions[0].notes"),
    ("request-position", PE, "sponsor_requests.0.position_ref", "sponsor_requests[0].position_ref"),
    ("request-text", PE, "sponsor_requests.0.text", "sponsor_requests[0].text"),
    ("approver-role", PE, "sign_off.approver_role", "sign_off.approver_role"),
    ("referral-path", RR, "referral_paths.0.path", "referral_paths[0].path"),
    ("statement", PE, "assumptions.statement", "assumptions[0].statement"),
    ("basis", PE, "assumptions.basis", "assumptions[0].basis"),
    ("proposal-position", PE, "control_proposals.0.position_ref", "control_proposals[0].position_ref"),
    ("proposed-control", PE, "control_proposals.0.proposed_control", "control_proposals[0].proposed_control"),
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


def _text_change(location, text):
    """Lists of texts and the assumption object take the text in their first entry."""
    if location == "positions.0.existing_controls":
        return {location: [text]}
    if location.startswith("assumptions."):
        entry = dict(ASSUMPTION[0])
        entry[location.split(".")[1]] = text
        return {"assumptions": [entry]}
    return {location: text}


@pytest.mark.parametrize(("base", "changes", "path"), UNKNOWN_KEY_CASES)
def test_unknown_keys_are_rejected_at_every_level(run, base, changes, path):
    _rejects(run, base, changes, IR, "unknown_key", path)


@pytest.mark.parametrize(("base", "changes", "path"), MISSING_FIELD_CASES)
def test_missing_fields_are_rejected_at_every_level(run, base, changes, path):
    _rejects(run, base, changes, IR, "missing_field", path)


@pytest.mark.parametrize(("base", "location", "value", "path"), TYPE_CASES)
def test_type_rules_are_strict(run, base, location, value, path):
    _rejects(run, base, {location: value}, IR, "invalid_type", path)


@pytest.mark.parametrize(("base", "location", "text", "path"), TEXT_CASES)
def test_text_field_rules(run, base, location, text, path):
    _rejects(run, base, _text_change(location, text), IR, "invalid_value", path)


def test_line_feeds_are_allowed_in_text_fields(run):
    changes = {"control_proposals.0.proposed_control": "Cap the desk.\nReview weekly."}
    output = run(make(PE, changes))
    assert output["status"] == "completed", output.get("error")
    assert (
        output["exposure_controls"][0]["proposed_control"]
        == "Cap the desk.\nReview weekly."
    )


SURROGATE = "\ud800"
# fmt: off
SURROGATE_CASES = [
    pytest.param(PE, "action", "assemble", "unknown_action", "action", id="action"),
    pytest.param(PE, "engagement_reference", "ENG-204", "invalid_value", "engagement_reference", id="engagement"),
    pytest.param(PE, "reporting_period", "2027-01", "invalid_value", "reporting_period", id="period"),
    pytest.param(PE, "audience", "board", "invalid_value", "audience", id="audience"),
    pytest.param(PE, "model_reference.name", "var-engine", "invalid_value", "model_reference.name", id="model-name"),
    pytest.param(PE, "model_reference.version", "3.2.0", "invalid_value", "model_reference.version",
                 id="model-version"),
    pytest.param(PE, "positions.0.position_ref", "PX-1", "invalid_value", "positions[0].position_ref",
                 id="position-ref"),
    pytest.param(PE, "positions.0.exposure_type", "credit", "invalid_value", "positions[0].exposure_type",
                 id="exposure-type"),
    pytest.param(PE, "positions.0.exposure_value", "800000", "invalid_value", "positions[0].exposure_value",
                 id="exposure-value"),
    pytest.param(PE, "positions.0.currency", "EUR", "invalid_value", "positions[0].currency", id="currency"),
    pytest.param(PE, "positions.0.materiality", "material", "invalid_value", "positions[0].materiality",
                 id="materiality"),
    pytest.param(PE, "positions.0.notes", "Notes", "invalid_value", "positions[0].notes", id="notes"),
    pytest.param(PE, "sponsor_requests.0.position_ref", "PX-1", "invalid_value", "sponsor_requests[0].position_ref",
                 id="request-position"),
    pytest.param(PE, "sponsor_requests.0.request_type", "soften", "invalid_value",
                 "sponsor_requests[0].request_type", id="request-type"),
    pytest.param(PE, "sponsor_requests.0.text", "Present", "invalid_value", "sponsor_requests[0].text",
                 id="request-text"),
    pytest.param(PE, "data_terms.confidentiality_level", "internal", "invalid_value",
                 "data_terms.confidentiality_level", id="confidentiality"),
    pytest.param(PE, "sign_off.approver_role", "cro", "invalid_value", "sign_off.approver_role", id="approver"),
    pytest.param(PE, "sign_off.status", "pending", "invalid_value", "sign_off.status", id="sign-off-status"),
    pytest.param(AP, "sign_off.approval_ref", "CRO-1", "invalid_value", "sign_off.approval_ref", id="approval-ref"),
    pytest.param(AP, "sign_off.approved_package_digest", "0" * 63, "invalid_value",
                 "sign_off.approved_package_digest", id="approved-digest"),
    pytest.param(RR, "referral_paths.0.topic", "legal", "invalid_value", "referral_paths[0].topic", id="topic"),
    pytest.param(RR, "referral_paths.0.path", "queue", "invalid_value", "referral_paths[0].path", id="path"),
    pytest.param(PE, "control_proposals.0.position_ref", "PX-2", "invalid_value",
                 "control_proposals[0].position_ref", id="proposal-position"),
    pytest.param(PE, "control_proposals.0.control_type", "limit", "invalid_value",
                 "control_proposals[0].control_type", id="control-type"),
    pytest.param(PE, "control_proposals.0.proposed_control", "Cap", "invalid_value",
                 "control_proposals[0].proposed_control", id="proposed-control"),
    pytest.param(PE, "control_proposals.0.advice_topic", "none", "invalid_value",
                 "control_proposals[0].advice_topic", id="advice-topic"),
]
# fmt: on


@pytest.mark.parametrize(
    ("base", "location", "text", "reason", "path"), SURROGATE_CASES
)
def test_lone_surrogates_fail_at_the_first_check_that_reads_the_field(
    run, base, location, text, reason, path
):
    """Every string field rejects a lone surrogate at its own field check."""
    _rejects(run, base, {location: text + SURROGATE}, IR, reason, path)


@pytest.mark.parametrize(
    ("location", "path"),
    [
        pytest.param(
            "positions.0.existing_controls",
            "positions[0].existing_controls[0]",
            id="existing-control",
        ),
        pytest.param(
            "assumptions.statement", "assumptions[0].statement", id="statement"
        ),
        pytest.param("assumptions.basis", "assumptions[0].basis", id="basis"),
    ],
)
def test_lone_surrogates_in_listed_texts_fail_at_their_field_check(run, location, path):
    _rejects(
        run, PE, _text_change(location, "Text" + SURROGATE), IR, "invalid_value", path
    )


def _text(base, location, prefix=""):
    return lambda n: make(
        base, _text_change(location, prefix + "x" * (n - len(prefix)))
    )


TOPICS = ("investment", "legal", "legal")
NO_PROPOSALS = {
    "control_proposals": DROP,
    "positions.0.materiality": "non_material",
    "positions.1.materiality": "non_material",
}


def _proposals(count):
    """Up to 200 material positions with a proposal each, and more proposals past 200."""
    positions, proposals = material_with_proposals(min(count, 200))
    return assembled(positions, proposals + proposals[: max(count - 200, 0)])


# fmt: off
CAP_CASES = [
    ("positions", lambda n: assembled(non_material(n)), 200, "positions"),
    ("sponsor-requests", lambda n: make(PE, {"sponsor_requests": PARAMS[PE]["sponsor_requests"] * n}), 100,
     "sponsor_requests"),
    ("referral-paths", lambda n: make(RR, {"referral_paths": [{"topic": t, "path": "q"} for t in TOPICS[:n]]}), 2,
     "referral_paths"),
    ("assumptions", lambda n: make(PE, {"assumptions": ASSUMPTION * n}), 50, "assumptions"),
    ("proposals", _proposals, 200, "control_proposals"),
    ("existing-controls", lambda n: make(PE, {"positions.0.existing_controls": ["c"] * n}), 20,
     "positions[0].existing_controls"),
    ("model-name", _text(PE, "model_reference.name"), 64, "model_reference.name"),
    ("existing-control", _text(PE, "positions.0.existing_controls"), 200, "positions[0].existing_controls[0]"),
    ("notes", _text(PE, "positions.0.notes"), 1000, "positions[0].notes"),
    ("request-text", _text(PE, "sponsor_requests.0.text"), 500, "sponsor_requests[0].text"),
    ("approver-role", _text(PE, "sign_off.approver_role"), 64, "sign_off.approver_role"),
    ("referral-path", _text(RR, "referral_paths.0.path"), 120, "referral_paths[0].path"),
    ("statement", _text(PE, "assumptions.statement"), 300, "assumptions[0].statement"),
    ("basis", _text(PE, "assumptions.basis"), 300, "assumptions[0].basis"),
    ("proposed-control", _text(PE, "control_proposals.0.proposed_control"), 1000,
     "control_proposals[0].proposed_control"),
]
SIZE_CASES = (
    [pytest.param(build, cap, None, id=f"{name}-at-cap") for name, build, cap, _ in CAP_CASES]
    + [pytest.param(build, cap + 1, {"reason": "size_cap", "path": path, "limit": cap}, id=f"{name}-over-cap")
       for name, build, cap, path in CAP_CASES]
    + [pytest.param(lambda n: make(PE, {"data_terms.retention_days": n}), n, None, id=f"retention-{n}")
       for n in (1, 3650)]
    + [pytest.param(lambda n: make(PE, {"data_terms.retention_days": n}), n,
                    {"reason": "out_of_range", "path": "data_terms.retention_days"}, id=f"retention-{n}")
       for n in (0, 3651)]
    + [pytest.param(lambda n: make(PE, {"positions": []}), 0, {"reason": "out_of_range", "path": "positions"},
                    id="no-positions"),
       pytest.param(lambda n: make(PE, {"sponsor_requests": []}), 0, None, id="no-sponsor-requests"),
       pytest.param(lambda n: make(PE, NO_PROPOSALS), 0, None, id="assemble-without-proposals")]
)
# fmt: on


@pytest.mark.parametrize(("build", "value", "detail"), SIZE_CASES)
def test_size_caps(run, build, value, detail):
    output = run(build(value))
    if detail is None:
        assert output["status"] == "completed", output.get("error")
    else:
        assert error_of(output) == (IR, detail)


FIXED_LOG = [
    {"statement": statement, "basis": "Skill rule"}
    for statement in (
        "Exposure values are reported as supplied, per currency; no currency is converted.",
        "Materiality is taken from each position record as supplied.",
        "The risk model reference is reported as supplied; model results are not recomputed.",
    )
]
MONITORING = (
    "Continue routine monitoring at the reporting cadence; no new control is proposed."
)
MONITORED = [
    {
        "position_ref": ref,
        "materiality": "non_material",
        "exposure_summary": summary,
        "control_type": "monitoring",
        "proposed_control": MONITORING,
        "source": "template",
    }
    for ref, summary in (
        ("PX-2", "market exposure of 2100000.00 EUR"),
        ("PX-1", "credit exposure of 800000.00 EUR"),
        ("PX-3", "operational exposure of 15000.50 USD"),
    )
]
# fmt: off
PENDING_SECTIONS = [
    ("Summary",
     "Reporting period 2027-01. Positions: 3 (material: 2, non-material: 1). Exposure by currency: EUR 2900000.00; "
     "USD 15000.50. Material exposure by currency: EUR 2900000.00. Risk model: var-engine 3.2.0."),
    ("Material exposures and controls",
     "PX-2: market exposure of 2100000.00 EUR. Existing controls: none recorded. Proposed limit: Cap the desk's "
     "market exposure at 1800000 EUR until the next committee.\n\nPX-1: credit exposure of 800000.00 EUR. Existing "
     "controls: none recorded. Proposed monitoring: Weekly review of the counterparty's rating and collateral."),
    ("Non-material exposures", "PX-3: operational exposure of 15000.50 USD. Control: monitoring."),
    ("Sponsor requests and escalations", "Sponsor requests received: 1. Applied: 0. Escalated: PX-1."),
    ("Assumptions and model", "Risk model: var-engine 3.2.0. Assumptions recorded: 3; see the assumptions log."),
    ("Data handling",
     "Confidentiality: confidential. Retention: 365 days, until 2028-01-31. "
     "Position notes in report: yes; in slides: no."),
    ("Approval", "Delivery requires recorded approval by the role chief_risk_officer."),
]
# fmt: on
PENDING_REPORT = {
    "title": "Risk position report: ENG-204, 2027-01, for the risk committee",
    "confidentiality_label": "confidential",
    "sections": [{"heading": h, "body": b} for h, b in PENDING_SECTIONS],
}


@pytest.mark.parametrize(
    ("changes", "name", "expected"),
    [
        pytest.param({"referral_paths": []}, "referrals", [], id="no-referral-paths"),
        pytest.param(
            {"assumptions": []}, "assumptions_log", FIXED_LOG, id="no-assumptions"
        ),
        pytest.param(
            {"sponsor_requests": []}, "escalations", [], id="no-sponsor-requests"
        ),
        pytest.param(
            {**NO_PROPOSALS, "control_proposals": []},
            "exposure_controls",
            MONITORED,
            id="no-proposals",
        ),
        pytest.param(
            {"positions.0.existing_controls": []},
            "report",
            PENDING_REPORT,
            id="no-existing-controls",
        ),
    ],
)
def test_empty_optional_lists_are_accepted(run, changes, name, expected):
    output = run(make(PE, changes))
    assert output["status"] == "completed", output.get("error")
    assert output[name] == expected


@pytest.mark.parametrize(
    "value",
    [
        pytest.param("2027-13", id="month-thirteen"),
        pytest.param("2027-00", id="month-zero"),
        pytest.param("2027-1", id="one-digit-month"),
        pytest.param("27-01", id="two-digit-year"),
        pytest.param("2027-01-01", id="with-a-day"),
        pytest.param("２０２７-01", id="full-width-digits"),
        pytest.param("2027-01\n", id="trailing-line-feed"),
        pytest.param("0000-01", id="year-zero"),
    ],
)
def test_reporting_period_is_a_year_and_month(run, value):
    _rejects(
        run, PE, {"reporting_period": value}, IR, "invalid_value", "reporting_period"
    )
    output = run(make(PE, {"reporting_period": "2028-02"}))
    assert output["data_handling"]["retain_until"] == "2029-02-28"


def _one_position(ref="PX-1", value="1000", currency="EUR"):
    """An assemble request with one material position and its proposal."""
    return assembled([position(ref, value, currency)], [proposal(ref)])


def _controls(ref="PX-1", amount="1000.00 EUR"):
    """The exposure table of that request."""
    entry = {
        "position_ref": ref,
        "materiality": "material",
        "exposure_summary": "market exposure of " + amount,
        "control_type": "limit",
        "proposed_control": "Hold the desk limit.",
        "source": "caller",
    }
    return [entry]


def _title(engagement="ENG-204", period="2027-01"):
    return f"Risk position report: {engagement}, {period}, for the risk committee"


def _routing(approval_ref="CRO-2027-014"):
    """The routing of the approved fixture package."""
    return {
        "status": "approved_for_delivery",
        "approver_role": "chief_risk_officer",
        "delivery_permitted": True,
        "approval_ref": approval_ref,
    }


SHORT_VERSION = {"name": "var-engine", "version": "1.1.1"}
LONG_VERSION = {"name": "var-engine", "version": "1234.1234.1234"}
# fmt: off
EDGE_FIELDS = {
    "engagement": (lambda v: make(PE, {"engagement_reference": v}), lambda o: o["report"]["title"],
                   "engagement_reference"),
    "period": (lambda v: make(PE, {"reporting_period": v}), lambda o: o["report"]["title"], "reporting_period"),
    "version": (lambda v: make(PE, {"model_reference.version": v}), lambda o: o["model_reference"],
                "model_reference.version"),
    "position": (lambda v: _one_position(ref=v), lambda o: o["exposure_controls"], "positions[0].position_ref"),
    "amount": (lambda v: _one_position(value=v), lambda o: o["exposure_controls"], "positions[0].exposure_value"),
    "currency": (lambda v: _one_position(currency=v), lambda o: o["exposure_controls"], "positions[0].currency"),
    "approval": (lambda v: make(AP, {"sign_off.approval_ref": v}), lambda o: o["routing"], "sign_off.approval_ref"),
    "digest": (lambda v: make(AP, {"sign_off.approved_package_digest": v}), lambda o: o["routing"],
               "sign_off.approved_package_digest"),
}
PATTERN_EDGES = [
    pytest.param("engagement", "ENG", "EN", _title("ENG"), id="engagement-reference-shortest"),
    pytest.param("engagement", "E" * 32, "E" * 33, _title("E" * 32), id="engagement-reference-longest"),
    pytest.param("period", "2027-01", "027-01", _title(), id="year-against-three-digits"),
    pytest.param("period", "2027-01", "02027-01", _title(), id="year-against-five-digits"),
    pytest.param("version", "1.1.1", ".1.1", SHORT_VERSION, id="version-first-part-empty"),
    pytest.param("version", "1.1.1", "1..1", SHORT_VERSION, id="version-second-part-empty"),
    pytest.param("version", "1.1.1", "1.1.", SHORT_VERSION, id="version-third-part-empty"),
    pytest.param("version", "1234.1234.1234", "12345.1234.1234", LONG_VERSION, id="version-first-part-longest"),
    pytest.param("version", "1234.1234.1234", "1234.12345.1234", LONG_VERSION, id="version-second-part-longest"),
    pytest.param("version", "1234.1234.1234", "1234.1234.12345", LONG_VERSION, id="version-third-part-longest"),
    pytest.param("position", "PX", "P", _controls("PX"), id="position-ref-shortest"),
    pytest.param("position", "P" * 32, "P" * 33, _controls("P" * 32), id="position-ref-longest"),
    pytest.param("amount", "999999999999999", "1000000000000000", _controls(amount="999999999999999.00 EUR"),
                 id="amount-of-fifteen-digits"),
    pytest.param("amount", "1.5", "1.", _controls(amount="1.50 EUR"), id="amount-with-one-decimal"),
    pytest.param("amount", "1.05", "1.005", _controls(amount="1.05 EUR"), id="amount-with-two-decimals"),
    pytest.param("currency", "USD", "US", _controls(amount="1000.00 USD"), id="currency-against-two-letters"),
    pytest.param("currency", "USD", "USDX", _controls(amount="1000.00 USD"), id="currency-against-four-letters"),
    pytest.param("approval", "C", "", _routing("C"), id="approval-ref-shortest"),
    pytest.param("approval", "C" * 64, "C" * 65, _routing("C" * 64), id="approval-ref-longest"),
    pytest.param("digest", PE_DIGEST, PE_DIGEST[:63], _routing(), id="digest-against-63-characters"),
    pytest.param("digest", PE_DIGEST, PE_DIGEST + "0", _routing(), id="digest-against-65-characters"),
]
# fmt: on


@pytest.mark.parametrize(("field", "at_edge", "past_edge", "expected"), PATTERN_EDGES)
def test_pattern_edges_are_exact(run, field, at_edge, past_edge, expected):
    """A value at an edge of its pattern is accepted; one step past it is not."""
    build, read, path = EDGE_FIELDS[field]
    output = run(build(at_edge))
    assert output["status"] == "completed", output.get("error")
    assert read(output) == expected
    detail = {"reason": "invalid_value", "path": path}
    assert error_of(run(build(past_edge))) == (IR, detail)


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
from skills.finance.risk_position_board_report_drafter.skill import (
    RiskPositionBoardReportDrafterSkill,
)
skill = RiskPositionBoardReportDrafterSkill()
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
    ("t = s.upper()", "text-folding"),
    ("t = s.isdigit()", "text-folding"),
    ("lines = s.splitlines()", "text-folding"),
    ("parts = s.split()", "argument-less-strip-or-split"),
    ("t = s.strip()", "argument-less-strip-or-split"),
    ("p = re.compile('[a-z]+')", "pattern-without-ascii"),
    ("m = re.fullmatch('[a-z]+', s)", "pattern-without-ascii"),
    ("p = re.compile('[a-z]+', re.IGNORECASE | re.ASCII)", "case-insensitive-pattern"),
    ("p = re.compile(r'\\s+', re.ASCII)", "unicode-class"),
]
CLEAN_CONTROLS = [
    "p = re.compile('[a-z]+', re.ASCII)",
    "t = s.strip(' \\n')",
    "parts = s.split(',')",
    "n = a // b",
    "d = date(2027, 4, 5).isoformat()",
    "total = CTX.add(a, b)",
]


def test_runtime_modules_follow_the_text_number_and_date_rules():
    """No float, no thread decimal context, no fromisoformat and ASCII-only text."""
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
