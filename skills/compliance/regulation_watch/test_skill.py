# SPDX-License-Identifier: MIT
"""Bundle tests for compliance/regulation_watch.

Every test is offline. The fixtures under fixtures/ exercise the published
interface: the three actions, every error code in its check order, the findings,
the normalisation rules, the paragraph diff, the change report within the
bounds of office/docx_renderer, the iCalendar text, and identical output across
processes.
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
import yaml

BUNDLE_DIR = os.path.dirname(os.path.abspath(__file__))
FIXTURES_DIR = os.path.join(BUNDLE_DIR, "fixtures")
SCHEMAS_DIR = os.path.join(BUNDLE_DIR, "schemas")
REPOSITORY_ROOT = os.path.abspath(os.path.join(BUNDLE_DIR, *[os.pardir] * 3))
REGISTRY_ID = "compliance/regulation_watch"
ISSUER = dict(name="Masa", email="masa88keith@gmail.com", github="mrmasa88", org="AO")
COMMON_ECONOMIC_EFFECT = {
    "claim": "Performs the task in deterministic code instead of LLM generation, "
    "reducing LLM token consumption.",
    "baseline_task": "The same task performed by an LLM agent without this skill "
    "(prompt-only).",
    "metric": "LLM tokens (input + output) per task run.",
    "method": "Run the skill's reference fixtures through (a) the baseline agent and "
    "(b) the same agent calling the skill; publish the median tokens per run for both "
    "and the reduction.",
}
ERROR_CODES = tuple(
    "INVALID_REQUEST MISSING_AS_OF INVALID_DATE INVALID_WATCHLIST DUPLICATE_ITEM_ID "
    "SNAPSHOT_TOO_LARGE SNAPSHOT_UNREADABLE ILLEGAL_XML_CHARS".split(" ")
)
WARNINGS = (
    "SNAPSHOT_EMPTY_AFTER_NORMALIZATION",
    "EFFECTIVE_DATE_PASSED",
    "DIFF_COARSENED",
)
SEVERITY = {code: "warning" for code in WARNINGS}
SEVERITY.update(
    NO_EFFECTIVE_DATES="info", LARGE_DIFF="info", DUPLICATE_ITEM_TITLE="info"
)
EXAMPLES = ("diff_changed", "diff_unchanged", "calendar", "validate")
EXPECTED_FIXTURES = sorted(
    [f"{name}_params.json" for name in EXAMPLES]
    + [f"expected_{name}.json" for name in EXAMPLES]
    + [f"error_{code.lower()}.json" for code in ERROR_CODES]
    + ["card_ui_samples.json"]
)
EXPECTED_BUNDLE_FILES = sorted(
    "__init__.py manifest.yaml skill.py instructions.md card.json test_skill.py".split(
        " "
    )
    + [f"schemas/{n}.schema.json" for n in ("request", "output", "document_model")]
    + [f"fixtures/{name}" for name in EXPECTED_FIXTURES]
)
# The SHA-256 of office/docx_renderer's schemas/document_model.schema.json, of
# which schemas/document_model.schema.json here is a copy.
RENDERER_SCHEMA_SHA256 = (
    "57996d75e0133cd87d3dbbe5720b65835d0c7dd09a385dfd6902f3781d55c591"
)
# The count and length bounds of a document that office/docx_renderer accepts.
RENDERER_BOUNDS = {"sections": 200, "blocks": 2000, "section_blocks": 500, "rows": 2000}
RENDERER_BOUNDS.update(cell=10000, title=300, text=5000000)
MARKER = "ZQXMARKER"


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------


def _load_json(folder, name):
    with open(os.path.join(folder, name), "r", encoding="utf-8") as handle:
        return json.load(handle)


def _fixture(name):
    return _load_json(FIXTURES_DIR, name)


PARAMS_FIXTURES = sorted(n for n in os.listdir(FIXTURES_DIR) if "_params" in n)
ERROR_FIXTURES = sorted(n for n in os.listdir(FIXTURES_DIR) if n.startswith("error_"))


def _canonical(value):
    options = dict(sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return json.dumps(value, allow_nan=False, **options)


def _validator(name):
    schema = _load_json(SCHEMAS_DIR, name)
    return jsonschema.Draft202012Validator(
        schema, format_checker=jsonschema.FormatChecker()
    )


def _module():
    """The runtime module, imported when a test needs it."""
    from . import skill

    return skill


@pytest.fixture
def skill():
    return _module().RegulationWatchSkill()


def _run(skill, params):
    """Run execute() on a copy of params and check the result against the output schema."""
    result = skill.execute(copy.deepcopy(params))
    _validator("output.schema.json").validate(result)
    return result


def _set(value, path, new):
    target = value
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = new
    return value


def _assert_error(result, code, **detail):
    assert result["status"] == "error", result
    assert result["error"]["code"] == code, result
    if detail:
        assert result["error"]["detail"] == detail


def _check(code, *refs):
    return {
        "code": code,
        "severity": SEVERITY[code],
        "count": len(refs),
        "refs": list(refs),
    }


ITEM = {
    "id": "demo_reg_01",
    "title": "Demo consumer notice rule",
    "jurisdiction": "demo_state",
}


def _plain(paragraphs, label=None):
    snapshot = {"media_type": "text/plain", "text": "\n\n".join(paragraphs)}
    return dict(snapshot, label=label) if label else snapshot


def _diff(previous, current, item=None):
    """A diff request of two text/plain snapshots given as paragraph lists."""
    request = {"action": "diff", "as_of": "2026-09-18", "item": item or dict(ITEM)}
    request.update(previous_snapshot=_plain(previous), current_snapshot=_plain(current))
    return request


def _entry(item_id, dates, title=None):
    entries = [{"date": date, "label": label} for date, label in dates]
    title = title or f"Rule {item_id}"
    return {
        "id": item_id,
        "title": title,
        "jurisdiction": "demo_state",
        "effective_dates": entries,
    }


def _calendar(*items, **extra):
    return dict(
        {"action": "calendar", "as_of": "2026-09-18", "watchlist": list(items)}, **extra
    )


def _paragraphs(text, media_type="text/html"):
    return _module().normalize_paragraphs(text, media_type)


def _hunks(result):
    keys = (
        "kind",
        "previous_start",
        "previous_count",
        "current_start",
        "current_count",
    )
    return [tuple(hunk[key] for key in keys) for hunk in result["hunks"]]


def _unfold(ics):
    """An RFC 5545 reader: unfold continuation lines, then split the content lines."""
    assert ics.endswith("\r\n")
    return ics.replace("\r\n ", "").split("\r\n")[:-1]


def _properties(ics, name):
    """Every content line of the calendar that gives this property."""
    return [line for line in _unfold(ics) if line.startswith(f"{name}:")]


# --------------------------------------------------------------------------
# The examples
# --------------------------------------------------------------------------


def test_diff_reports_one_replaced_and_one_added_paragraph(skill):
    result = _run(skill, _fixture("diff_changed_params.json"))
    assert _hunks(result) == [("replaced", 2, 1, 2, 1), ("added", 3, 0, 4, 1)]
    assert result["counts"] == _fixture("expected_diff_changed.json")["counts"]
    hashes = [
        result[f"{s}_{h}"]
        for h in ("hash", "normalized_hash")
        for s in ("previous", "current")
    ]
    assert [value[:8] + value[-4:] for value in hashes] == [
        "0388a181e955",
        "f53e9ae22cc0",
        "ef1040b859f4",
        "da2daa1b891f",
    ]
    assert (
        result["changed"] is True
        and result["checks"] == []
        and result["fired_any"] is True
    )
    assert result == _fixture("expected_diff_changed.json")


def test_diff_report_holds_two_change_tables(skill):
    result = _run(skill, _fixture("diff_changed_params.json"))
    sections = result["report"]["sections"]
    assert [s["heading"]["text"] for s in sections] == ["Summary", "Changes", "Notes"]
    assert [block["type"] for block in sections[1]["blocks"]] == ["table", "table"]
    data = _canonical({**result["report"]}).encode("utf-8")
    assert result["report_bytes"] == len(data)
    assert result["report_sha256"] == hashlib.sha256(data).hexdigest()


def test_markup_only_change_is_not_a_change(skill):
    result = _run(skill, _fixture("diff_unchanged_params.json"))
    assert result["changed"] is False and result["hunks"] == []
    assert result["current_hash"].startswith("00513336") and result[
        "current_hash"
    ].endswith("30ea")
    assert result["current_normalized_hash"] == result["previous_normalized_hash"]
    summary = result["report"]["sections"][0]["blocks"]
    assert summary[-1] == {
        "type": "callout",
        "kind": "info",
        "text": "No change in the normalized text.",
    }
    assert [s["heading"]["text"] for s in result["report"]["sections"]] == [
        "Summary",
        "Notes",
    ]
    assert result == _fixture("expected_diff_unchanged.json")


def test_calendar_example_gives_the_exact_ics_bytes(skill):
    result = _run(skill, _fixture("calendar_params.json"))
    assert result["bytes"] == 479 and result["sha256"].startswith("801fd63a")
    assert "UID:a6ffefd917da128e7bd81dd5ef316214@regulation-watch\r\n" in result["ics"]
    folded = "DESCRIPTION:Item demo_reg_01\\, jurisdiction demo_state. Effective date as e\r\n"
    assert folded in result["ics"] and len(folded.encode("utf-8")) == 77
    assert result == _fixture("expected_calendar.json")


def test_validate_reports_a_past_date_and_an_item_without_dates(skill):
    result = _run(skill, _fixture("validate_params.json"))
    assert result["counts"] == {
        "items": 2,
        "effective_dates": 1,
        "previous_paragraphs": None,
        "paragraphs": None,
    }
    assert result == _fixture("expected_validate.json")


def _invalid_example(number):
    names = {
        1: "snapshot_unreadable",
        2: "missing_as_of",
        3: "duplicate_item_id",
        5: "invalid_date",
    }
    if number in names:
        return _fixture(f"error_{names[number]}.json")
    params = _set(
        _fixture("diff_changed_params.json"),
        ["previous_snapshot", "text"],
        "<p>a\x00b</p>",
    )
    detail = {"reason": "control_characters", "snapshot": "previous"}
    return {
        "params": params,
        "expected": {
            "status": "error",
            "error": {"code": "SNAPSHOT_UNREADABLE", "detail": detail},
        },
    }


INVALID_DETAILS = {
    1: {"reason": "unsupported_media_type", "snapshot": "current"},
    2: {"reason": "missing", "path": "as_of"},
    3: {"reason": "duplicate_id", "path": "watchlist[1].id"},
    4: {"reason": "control_characters", "snapshot": "previous"},
    5: {"reason": "invalid_date", "path": "as_of"},
}


@pytest.mark.parametrize(
    "number", range(1, 6), ids=[f"invalid{n}" for n in range(1, 6)]
)
def test_invalid_example(skill, number):
    case = _invalid_example(number)
    result = _run(skill, case["params"])
    assert result["error"]["detail"] == INVALID_DETAILS[number]
    assert result == case["expected"]


# --------------------------------------------------------------------------
# Error codes and the check order
# --------------------------------------------------------------------------


@pytest.mark.parametrize("code", ERROR_CODES)
def test_each_error_code_from_its_fixture(skill, code):
    case = _fixture(f"error_{code.lower()}.json")
    assert case["expected"]["error"]["code"] == code
    assert _run(skill, case["params"]) == case["expected"]


def test_unexpected_fault_returns_the_internal_error_envelope(skill, monkeypatch):
    def boom(*args, **kwargs):
        raise ZeroDivisionError("not shown")

    monkeypatch.setattr(_module(), "build_report", boom)
    result = _run(skill, _fixture("diff_changed_params.json"))
    detail = {"reason": "internal_error", "exception": "ZeroDivisionError"}
    assert result == {
        "status": "error",
        "error": {"code": "INTERNAL_ERROR", "detail": detail},
    }


def _single_violation(row):
    """A request that breaks exactly the given row of the check order."""
    diff, validate = _fixture("diff_changed_params.json"), _fixture(
        "validate_params.json"
    )
    edits = {
        2: (validate, ["as_of"], None),
        3: (validate, ["as_of"], "2026-02-30"),
        4: (validate, ["watchlist", 0, "id"], "Bad"),
        5: (validate, ["watchlist", 1, "id"], "demo_reg_01"),
        6: (validate, ["watchlist", 0, "effective_dates", 0, "date"], "2026-13-01"),
        7: (diff, ["previous_snapshot", "text"], "a" * 2000001),
        8: (diff, ["previous_snapshot", "media_type"], "application/pdf"),
        9: (diff, ["item", "title"], "Rule￾"),
        10: (diff, ["previous_snapshot"], _plain([f"p{k}" for k in range(5001)])),
    }
    params, path, value = edits[row]
    return _set(params, path, value)


ROW_CODES = {
    2: "MISSING_AS_OF",
    3: "INVALID_DATE",
    4: "INVALID_WATCHLIST",
    5: "DUPLICATE_ITEM_ID",
}
ROW_CODES.update({6: "INVALID_DATE", 7: "SNAPSHOT_TOO_LARGE", 8: "SNAPSHOT_UNREADABLE"})
ROW_CODES.update({9: "ILLEGAL_XML_CHARS", 10: "SNAPSHOT_TOO_LARGE"})
PAIRS = {
    1: (2, ["dtstamp"], "20260918T000000Z"),
    3: (4, ["as_of"], "2026-02-30"),
    4: (5, ["watchlist", 1, "jurisdiction"], ""),
    5: (6, ["watchlist", 1, "id"], "demo_reg_01"),
    6: (6, ["previous_snapshot"], {"media_type": "text/plain", "text": "a" * 2000001}),
    7: (8, ["previous_snapshot", "text"], "a" * 2000001),
    8: (9, ["previous_snapshot", "media_type"], "application/pdf"),
    9: (10, ["item", "title"], "Rule\ufffe"),
}


def _adjacent_pair(row):
    """A request that breaks the given row and the next one."""
    if row == 2:
        return dict(
            _set(_fixture("calendar_params.json"), ["as_of"], None), dtstamp="x"
        )
    later, path, value = PAIRS[row]
    request = _single_violation(later)
    return dict(request, dtstamp=value) if row == 1 else _set(request, path, value)


@pytest.mark.parametrize(
    "row", range(1, 10), ids=[f"row{k}-row{k + 1}" for k in range(1, 10)]
)
def test_first_violation_wins_between_adjacent_checks(skill, row):
    expected = "INVALID_REQUEST" if row == 1 else ROW_CODES[row]
    _assert_error(_run(skill, _adjacent_pair(row)), expected)
    _assert_error(_run(skill, _single_violation(row + 1)), ROW_CODES[row + 1])


@pytest.mark.parametrize("row", range(2, 11), ids=[f"row{k}" for k in range(2, 11)])
def test_nested_type_error_wins_over_each_later_check(skill, row):
    request = _single_violation(row)
    _assert_error(_run(skill, request), ROW_CODES[row])
    if "watchlist" in request:
        _set(
            request,
            ["watchlist", 1, "effective_dates"],
            [{"date": "2026-09-01", "label": 7}],
        )
        path = "watchlist[1].effective_dates[0].label"
    else:
        _set(request, ["item", "jurisdiction"], 7)
        path = "item.jurisdiction"
    _assert_error(
        _run(skill, request), "INVALID_REQUEST", reason="wrong_type", path=path
    )


def test_null_as_of_is_missing_as_of(skill):
    result = _run(skill, _set(_fixture("calendar_params.json"), ["as_of"], None))
    _assert_error(result, "MISSING_AS_OF", reason="missing", path="as_of")


def test_snapshot_over_two_million_characters_is_too_large(skill):
    params = _set(
        _fixture("diff_changed_params.json"),
        ["current_snapshot", "text"],
        "a" * 2000001,
    )
    _assert_error(
        _run(skill, params), "SNAPSHOT_TOO_LARGE", reason="too_long", snapshot="current"
    )
    _set(params, ["previous_snapshot", "text"], "b" * 2000001)
    _assert_error(
        _run(skill, params),
        "SNAPSHOT_TOO_LARGE",
        reason="too_long",
        snapshot="previous",
    )


def _marker_requests():
    diff, validate = _fixture("diff_changed_params.json"), _fixture(
        "validate_params.json"
    )
    edits = [
        (diff, ["item", "title"], MARKER + "\x01"),
        (diff, ["item", "jurisdiction"], MARKER * 12),
        (diff, ["item", "id"], MARKER),
        (diff, ["previous_snapshot", "label"], MARKER * 12),
        (diff, ["previous_snapshot", "media_type"], MARKER),
        (diff, ["current_snapshot", "text"], MARKER + "\x00"),
        (diff, ["current_snapshot", MARKER], 1),
        (diff, [MARKER], 1),
        (validate, ["as_of"], MARKER),
        (validate, ["watchlist", 0, "effective_dates", 0, "label"], MARKER + "\x7f"),
        (validate, ["watchlist", 0, "effective_dates", 0, "date"], MARKER),
        (validate, ["watchlist", 1, "title"], MARKER * 24),
    ]
    requests = [
        _set(copy.deepcopy(params), path, value) for params, path, value in edits
    ]
    return requests + [{"action": MARKER}, _calendar(_entry("a", []), dtstamp=MARKER)]


def test_error_details_never_contain_input_text(skill):
    for request in _marker_requests():
        result = _run(skill, request)
        assert result["status"] == "error" and MARKER not in _canonical(result)


@pytest.mark.parametrize("name", ERROR_FIXTURES)
def test_error_result_carries_only_status_and_error(skill, name):
    result = _run(skill, _fixture(name)["params"])
    assert set(result) == {"status", "error"} and set(result["error"]) == {
        "code",
        "detail",
    }


def test_request_level_rules(skill):
    bad = "INVALID_REQUEST"
    _assert_error(_run(skill, []), bad, reason="not_an_object")
    _assert_error(
        _run(skill, {"as_of": "2026-09-18"}),
        bad,
        reason="unknown_action",
        path="action",
    )
    result = _run(skill, {"action": "calendar", "as_of": "2026-09-18"})
    _assert_error(result, bad, reason="missing_field", path="watchlist")
    _assert_error(
        _run(skill, {"action": "validate", "as_of": "2026-09-18"}),
        bad,
        reason="no_input",
    )
    snapshot = _set(
        _fixture("diff_changed_params.json"), ["previous_snapshot"], {"text": "a"}
    )
    _assert_error(
        _run(skill, snapshot), bad, reason="invalid_snapshot", path="previous_snapshot"
    )
    label = _set(
        _fixture("diff_changed_params.json"), ["current_snapshot", "label"], ""
    )
    _assert_error(
        _run(skill, label), bad, reason="invalid_label", path="current_snapshot.label"
    )


# --------------------------------------------------------------------------
# The readings of the effective-date row and of the counts
# --------------------------------------------------------------------------


def test_effective_date_rules_walk_items_and_entries_in_request_order(skill):
    validate = _fixture("validate_params.json")
    twice = [{"date": "2026-09-01", "label": "x"} for _ in range(2)]
    _set(validate, ["watchlist", 0, "effective_dates"], twice)
    _set(
        validate,
        ["watchlist", 1, "effective_dates"],
        [{"date": "2026-02-30", "label": "y"}],
    )
    path = "watchlist[0].effective_dates[1]"
    _assert_error(
        _run(skill, validate),
        "INVALID_WATCHLIST",
        reason="duplicate_date_label",
        path=path,
    )
    _set(validate, ["watchlist", 0, "effective_dates", 1, "date"], "2026-09-31")
    path = "watchlist[0].effective_dates[1].date"
    _assert_error(
        _run(skill, validate), "INVALID_DATE", reason="invalid_date", path=path
    )


def test_validate_counts_the_watchlist_only(skill):
    request = {"action": "validate", "as_of": "2026-09-18", "item": dict(ITEM)}
    counts = {
        "items": None,
        "effective_dates": None,
        "previous_paragraphs": None,
        "paragraphs": None,
    }
    assert _run(skill, request)["counts"] == counts
    request["current_snapshot"] = _plain(["a", "b"])
    assert _run(skill, request)["counts"] == dict(counts, paragraphs=2)


# --------------------------------------------------------------------------
# Schema conformance
# --------------------------------------------------------------------------


@pytest.mark.parametrize("name", PARAMS_FIXTURES + ERROR_FIXTURES)
def test_every_fixture_output_matches_the_output_schema(skill, name):
    case = _fixture(name)
    params = case["params"] if name.startswith("error_") else case
    _validator("output.schema.json").validate(skill.execute(copy.deepcopy(params)))


@pytest.mark.parametrize("name", PARAMS_FIXTURES)
def test_request_schema_accepts_every_params_fixture(name):
    _validator("request.schema.json").validate(_fixture(name))


def test_every_diff_report_is_accepted_by_the_renderer_document_schema(skill):
    validator = _validator("document_model.schema.json")
    for name in ("diff_changed_params.json", "diff_unchanged_params.json"):
        validator.validate(_run(skill, _fixture(name))["report"])


def test_renderer_document_schema_copy_has_its_pinned_hash():
    with open(os.path.join(SCHEMAS_DIR, "document_model.schema.json"), "rb") as handle:
        assert hashlib.sha256(handle.read()).hexdigest() == RENDERER_SCHEMA_SHA256


# Values that the request schema accepts and the skill rejects: a pattern ending in
# "$" also matches before a final line feed, and the date and time patterns admit
# days and times that do not exist.
EFFECTIVE_DATE = ["watchlist", 0, "effective_dates", 0, "date"]
FIRST_ITEM, WATCH = ["watchlist", 0], "INVALID_WATCHLIST"
ENTRY = {"date": "2026-09-01", "label": "Retention period extended"}
SCHEMA_WIDER = {
    "as_of_with_a_final_line_feed": (["as_of"], "2026-09-18\n", "INVALID_DATE"),
    "as_of_2026-02-30": (["as_of"], "2026-02-30", "INVALID_DATE"),
    "id_with_a_final_line_feed": (
        ["watchlist", 0, "id"],
        "demo_reg_01\n",
        "INVALID_WATCHLIST",
    ),
    "dtstamp_with_a_final_line_feed": (
        ["dtstamp"],
        "2026-09-18T00:00:00Z\n",
        "INVALID_DATE",
    ),
    "dtstamp_2026-02-30": (["dtstamp"], "2026-02-30T00:00:00Z", "INVALID_DATE"),
    "dtstamp_99_99_99": (["dtstamp"], "2026-09-18T99:99:99Z", "INVALID_DATE"),
    "effective_date_with_a_final_line_feed": (
        EFFECTIVE_DATE,
        "2026-10-01\n",
        "INVALID_DATE",
    ),
    "effective_date_2026-02-30": (EFFECTIVE_DATE, "2026-02-30", "INVALID_DATE"),
    "title_of_four_spaces": (FIRST_ITEM + ["title"], "    ", WATCH),
    "title_of_201_letters": (FIRST_ITEM + ["title"], "a" * 201, WATCH),
    "control_character_in_a_title": (FIRST_ITEM + ["title"], "Demo\u0001rule", WATCH),
    "control_character_in_a_jurisdiction": (
        FIRST_ITEM + ["jurisdiction"],
        "a\u0001b",
        WATCH,
    ),
    "control_character_in_a_label": (
        EFFECTIVE_DATE[:-1] + ["label"],
        "a\u0001b",
        WATCH,
    ),
    "repeated_date_and_label": (
        FIRST_ITEM + ["effective_dates"],
        [ENTRY, ENTRY],
        WATCH,
    ),
}


@pytest.mark.parametrize("case", sorted(SCHEMA_WIDER))
def test_request_schema_accepts_values_that_the_skill_rejects(skill, case):
    path, value, code = SCHEMA_WIDER[case]
    base = "calendar" if path == ["dtstamp"] else "validate"
    request = _set(_fixture(f"{base}_params.json"), path, value)
    _validator("request.schema.json").validate(request)
    _assert_error(_run(skill, request), code)


# --------------------------------------------------------------------------
# Findings
# --------------------------------------------------------------------------


def _finding_case(code):
    if code == "SNAPSHOT_EMPTY_AFTER_NORMALIZATION":
        return _set(
            _fixture("diff_unchanged_params.json"),
            ["current_snapshot", "text"],
            "<p> </p>",
        )
    if code == "EFFECTIVE_DATE_PASSED":
        return _calendar(_entry("a", [("2026-09-01", "x")]))
    if code == "DIFF_COARSENED":
        return _diff([f"a{k}" for k in range(501)], [f"b{k}" for k in range(501)])
    if code == "NO_EFFECTIVE_DATES":
        return _set(
            _fixture("validate_params.json"), ["watchlist", 0, "effective_dates"], []
        )
    if code == "LARGE_DIFF":
        return _diff(["s", "a", "b", "c"], ["s", "x", "y", "z"])
    items = [
        _entry("a", [("2026-10-01", "x")], " Same "),
        _entry("b", [("2026-10-01", "x")], "Same"),
    ]
    return {"action": "validate", "as_of": "2026-09-18", "watchlist": items}


@pytest.mark.parametrize("code", sorted(SEVERITY))
def test_each_finding_has_its_severity(skill, code):
    checks = _run(skill, _finding_case(code))["checks"]
    assert [check["code"] for check in checks if check["code"] == code] == [code]
    assert [check["severity"] for check in checks if check["code"] == code] == [
        SEVERITY[code]
    ]


FIRED_ANY = {
    "validate": (
        "validate_params.json",
        True,
        ["watchlist", 0, "effective_dates"],
        [("2026-10-01", "x")],
    ),
    "diff": ("diff_unchanged_params.json", False, ["current_snapshot", "text"], None),
    "calendar": ("calendar_params.json", True, ["watchlist", 0, "effective_dates"], []),
}


@pytest.mark.parametrize("action", sorted(FIRED_ANY))
def test_fired_any_rule_per_action(skill, action):
    name, first, path, value = FIRED_ANY[action]
    assert _run(skill, _fixture(name))["fired_any"] is first
    if action == "validate":
        value = [{"date": d, "label": label} for d, label in value]
        request = _set(_fixture(name), ["watchlist"], [_fixture(name)["watchlist"][0]])
        changed = _run(skill, _set(request, path, value))
        assert changed["checks"] == [] and changed["fired_any"] is False
    elif action == "diff":
        value = _fixture(name)["previous_snapshot"]["text"].replace(
            "</body>", "<p>Added.</p></body>"
        )
        changed = _run(skill, _set(_fixture(name), path, value))
        assert (
            changed["checks"] == []
            and changed["changed"] is True
            and changed["fired_any"] is True
        )
    else:
        changed = _run(skill, _set(_fixture(name), path, value))
        assert changed["upcoming"] == [] and changed["fired_any"] is False


def test_finding_refs_and_counts(skill):
    items = [
        _entry("b", [], "Same"),
        _entry("a", [], "Same "),
        _entry("c", [], " Same"),
    ]
    result = _run(
        skill, {"action": "validate", "as_of": "2026-09-18", "watchlist": items}
    )
    undated = _check("NO_EFFECTIVE_DATES", "a", "b", "c")
    assert result["checks"] == [undated, _check("DUPLICATE_ITEM_TITLE", "a", "c")]
    passed = _entry(
        "x", [("2026-09-01", "p"), ("2026-09-02", "q"), ("2026-10-01", "r")]
    )
    result = _run(skill, _calendar(passed))
    assert result["checks"] == [_check("EFFECTIVE_DATE_PASSED", "x")]
    hunks = _run(
        skill,
        _diff(
            ["s"] + [f"a{k}" for k in range(11)], ["s"] + [f"b{k}" for k in range(11)]
        ),
    )
    assert hunks["checks"] == [_check("LARGE_DIFF", "1")]


# --------------------------------------------------------------------------
# Normalisation
# --------------------------------------------------------------------------

NORMALISATION = {
    "crlf": ("a\r\n\r\nb", "text/plain", ["a", "b"]),
    "lone_cr": ("a\r\rb", "text/plain", ["a", "b"]),
    "comment_region": ("<p>a<!-- x -->b</p>", "text/html", ["ab"]),
    "unterminated_comment": ("<p>a</p><p>b<!-- x</p><p>c</p>", "text/html", ["a", "b"]),
    "doctype_in_mixed_case": ("<!DocType html><p>a</p>", "text/html", ["a"]),
    "processing_instruction": ("<?xml x?><p>a</p>", "text/html", ["a"]),
    "region_head": ("<head><title>t</title></head><p>a</p>", "text/html", ["a"]),
    "region_script": ("<p>a</p><SCRIPT>x()</script><p>b</p>", "text/html", ["a", "b"]),
    "region_style": ("<p>a</p><style>p{}</style><p>b</p>", "text/html", ["a", "b"]),
    "region_noscript": (
        "<p>a</p><noscript>n</noscript><p>b</p>",
        "text/html",
        ["a", "b"],
    ),
    "region_template": (
        "<p>a</p><template><p>t</p></template><p>b</p>",
        "text/html",
        ["a", "b"],
    ),
    "block_against_inline_tag": (
        "<p>a<b>c</b>d</p><div>e</div>f<br>g",
        "text/html",
        ["acd", "e", "f", "g"],
    ),
    "lt_that_is_text": ("<p>1 < 2 <3 <!x</p>", "text/html", ["1 < 2 <3 <!x"]),
    "quoted_gt_in_an_attribute": ('<p title="a>b">c</p>', "text/html", ["c"]),
    "named_and_numeric_references": (
        "<p>&amp; &#65; &#x42; &eacute;</p>",
        "text/html",
        ["& A B é"],
    ),
    "no_break_space": ("<p>a&nbsp;b  c</p>", "text/html", ["a b c"]),
    "empty_paragraph_dropped": ("<p> \t </p><p>a</p><p></p>", "text/html", ["a"]),
    "plain_blank_line_split": ("a\nb\n \t \nc\n\n\nd", "text/plain", ["a b", "c", "d"]),
}


@pytest.mark.parametrize("rule", sorted(NORMALISATION))
def test_normalisation_rule_by_a_minimal_case(rule):
    text, media_type, paragraphs = NORMALISATION[rule]
    assert _paragraphs(text, media_type) == paragraphs


def test_first_opener_wins_in_one_scan():
    text = "<p>a</p><script><!--</script><p>b</p><!--</script>--><p>c</p>"
    assert _paragraphs(text) == ["a", "b", "c"]


@pytest.mark.parametrize(
    "text,paragraphs", [('<p class="a>b">c</p>', ["c"]), ('<p a"b>c">d</p>', ['c">d'])]
)
def test_quote_opens_a_value_only_after_equals(text, paragraphs):
    assert _paragraphs(text) == paragraphs


@pytest.mark.parametrize(
    "text", ["<p>a</p><p b='x>c", "<p>a</p><div c"], ids=["value", "tag"]
)
def test_unterminated_tag_or_value_runs_to_the_end(text):
    assert _paragraphs(text) == ["a"]


# The end of a tag around quoted values, and the end tag that closes a region.
TAG_ENDS = {
    "equals_and_gt_inside_values": ("<p a=\"x=>y\" b='>'>c</p>", ["c"]),
    "whitespace_around_equals_before_a_quote": ('<p a = "x>y">c</p>', ["c"]),
    "equals_without_a_value": ("<p a ==== >c</p>", ["c"]),
    "quote_after_an_unquoted_value": ('<p a=b"c>d</p>', ["d"]),
    "values_across_several_gts": ("<p a=\">>\" b='<' c>e</p>", ["e"]),
    "region_end_tag_with_a_quoted_gt": (
        '<p>a</p><script>x</script a=">"><p>b</p>',
        ["a", "b"],
    ),
    "other_end_tags_inside_a_region": ("<script></a></b x=1></script><p>b</p>", ["b"]),
    "unterminated_region_end_tag": ("<p>a</p><script>x</script", ["a"]),
    "unterminated_value_in_a_region_end_tag": ('<p>a</p><script>x</script a="', ["a"]),
}


@pytest.mark.parametrize("case", sorted(TAG_ENDS))
def test_tag_and_region_ends(case):
    text, paragraphs = TAG_ENDS[case]
    assert _paragraphs(text) == paragraphs


# A decimal reference decodes as html.unescape decodes it with the interpreter's
# limit on integer digits lifted: leading zeros keep its value, and a value of more
# than 4,300 significant digits lies beyond U+10FFFF and gives U+FFFD.
LONG_REFERENCES = {
    "leading_zeros": ("&#" + "0" * 4299 + "65;", "A"),
    "significant_digits": ("&#" + "1" * 4301 + ";", "�"),
}


@pytest.mark.parametrize("case", sorted(LONG_REFERENCES))
def test_a_long_decimal_reference_decodes_by_its_value(skill, case):
    reference, character = LONG_REFERENCES[case]
    assert _paragraphs(f"<p>x{reference}x</p>") == [f"x{character}x"]
    snapshot = {"text": reference, "media_type": "text/html"}
    request = {
        "action": "validate",
        "as_of": "2026-09-18",
        "previous_snapshot": snapshot,
    }
    assert _run(skill, request)["counts"]["previous_paragraphs"] == 1


DECODER = "import html,json,sys;print(json.dumps([html.unescape(t) for t in json.load(sys.stdin)]))"
REFERENCES = [text for text, _ in LONG_REFERENCES.values()] + [
    "&#" + "0" * 9 + "66;",
    "&#" + "9" * 9 + ";",
    *"&#65 &#x41; &#0; &#128; &#55296; &#1114111; &#1114112; &#12345678;".split(),
]


def test_decimal_references_decode_as_html_unescape_without_the_digit_limit():
    environment = dict(os.environ, PYTHONINTMAXSTRDIGITS="0")
    command = [sys.executable, "-B", "-c", DECODER]
    data = json.dumps(REFERENCES).encode("ascii")
    child = subprocess.run(command, input=data, env=environment, capture_output=True)
    assert child.returncode == 0, child.stderr.decode("utf-8", "replace")
    results = json.loads(child.stdout)
    assert len(results) == len(REFERENCES) == 12
    for text, decoded in zip(REFERENCES, results):
        assert _paragraphs(f"<p>x{text}x</p>") == [f"x{decoded}x"]


@pytest.mark.parametrize("char", [" ", "\u0085"], ids=["line_separator", "next_line"])
def test_line_separator_and_next_line_do_not_split(char):
    for media_type in ("text/plain", "text/html"):
        assert _paragraphs(f"a{char}b", media_type) == [f"a{char}b"]


# --------------------------------------------------------------------------
# The diff
# --------------------------------------------------------------------------

DIFFS = {
    "identical": (["a", "b"], ["a", "b"], []),
    "change_at_the_start": (
        ["a", "b", "c"],
        ["x", "b", "c"],
        [("replaced", 1, 1, 1, 1)],
    ),
    "change_in_the_middle": (
        ["a", "b", "c"],
        ["a", "x", "c"],
        [("replaced", 2, 1, 2, 1)],
    ),
    "change_at_the_end": (["a", "b", "c"], ["a", "b", "x"], [("replaced", 3, 1, 3, 1)]),
    "pure_insertion": (["a", "c"], ["a", "b", "c"], [("added", 1, 0, 2, 1)]),
    "pure_deletion": (["a", "b", "c"], ["a", "c"], [("removed", 2, 1, 1, 0)]),
    "tie_fixed_by_the_step_rule": (
        ["a", "b"],
        ["b", "a"],
        [("removed", 1, 1, 0, 0), ("added", 2, 0, 2, 1)],
    ),
    "addition_at_the_start": (["b"], ["a", "b"], [("added", 0, 0, 1, 1)]),
}


@pytest.mark.parametrize("case", sorted(DIFFS))
def test_diff_case(skill, case):
    previous, current, hunks = DIFFS[case]
    result = _run(skill, _diff(previous, current))
    assert _hunks(result) == hunks and result["changed"] is bool(hunks)


def _pairs(count, extra=0):
    previous = [f"z{k}" for k in range(extra)] + [
        p for k in range(count) for p in (f"a{k}", f"s{k}")
    ]
    return previous, [p for k in range(count) for p in (f"b{k}", f"s{k}")]


@pytest.mark.parametrize("extra", [0, 1], ids=["1000_edits", "1001_edits"])
def test_coarse_rule_above_one_thousand_edits(skill, extra):
    result = _run(skill, _diff(*_pairs(500, extra)))
    coarse = [check for check in result["checks"] if check["code"] == "DIFF_COARSENED"]
    if extra:
        assert _hunks(result) == [("replaced", 1, 1000, 1, 999)] and coarse == [
            _check("DIFF_COARSENED", "1")
        ]
    else:
        assert len(result["hunks"]) == 500 and coarse == []


@pytest.mark.parametrize("count", [5000, 5001])
def test_five_thousand_paragraphs_are_the_bound(skill, count):
    paragraphs = [f"p{k}" for k in range(count)]
    result = _run(skill, _diff(paragraphs, paragraphs))
    if count == 5000:
        assert result["counts"]["paragraphs"] == 5000 and result["changed"] is False
    else:
        _assert_error(
            result,
            "SNAPSHOT_TOO_LARGE",
            reason="too_many_paragraphs",
            snapshot="previous",
        )


@pytest.mark.parametrize("unchanged", [2, 1], ids=["at_half", "below_half"])
def test_large_diff_at_the_equality_boundary(skill, unchanged):
    previous = ["s", "t", "a", "b"][:unchanged] + ["a", "b", "c", "d"][: 4 - unchanged]
    current = ["s", "t"][:unchanged] + ["w", "x", "y", "z"][: 4 - unchanged]
    codes = [check["code"] for check in _run(skill, _diff(previous, current))["checks"]]
    assert ("LARGE_DIFF" in codes) is (unchanged == 1)


# --------------------------------------------------------------------------
# The change report
# --------------------------------------------------------------------------


def _text_length(value):
    if isinstance(value, str):
        return len(value)
    items = (
        value.values()
        if isinstance(value, dict)
        else value if isinstance(value, list) else []
    )
    return sum(_text_length(item) for item in items)


def _assert_within_renderer_bounds(report):
    _validator("document_model.schema.json").validate(report)
    bounds = RENDERER_BOUNDS
    sections = report["sections"]
    blocks = [block for section in sections for block in section["blocks"]]
    assert len(sections) <= bounds["sections"] and len(blocks) <= bounds["blocks"]
    assert all(
        len(section["blocks"]) <= bounds["section_blocks"] for section in sections
    )
    tables = [block for block in blocks if block["type"] == "table"]
    assert all(len(table["rows"]) <= bounds["rows"] for table in tables)
    assert all(
        len(cell) <= bounds["cell"]
        for table in tables
        for row in table["rows"]
        for cell in row
    )
    assert (
        len(report["meta"]["title"]) <= bounds["title"]
        and _text_length(report) <= bounds["text"]
    )


def _largest(case):
    if case == "two_long_paragraphs":
        return _diff(["&" * 2000000], ["&" * 1999999])
    if case == "one_thousand_one_paragraph_hunks":
        return _diff(
            [p for k in range(1000) for p in (f"s{k}", f"a{k}")],
            [f"s{k}" for k in range(1000)],
        )
    if case == "coarse_rule_over_five_thousand_paragraphs":
        return _diff([f"a{k}" for k in range(5000)], [f"b{k}" for k in range(5000)])
    title = " " * 150 + "t" * 200 + " " * 150
    return _diff(["a"], ["b"], dict(ITEM, title=title))


# Each case with the number of rows of each table of its report.
LARGEST = {
    "two_long_paragraphs": [200],
    "one_thousand_one_paragraph_hunks": [1] * 1000,
    "coarse_rule_over_five_thousand_paragraphs": [2000, 2000, 1000],
    "title_padded_with_spaces": [1],
}


@pytest.mark.parametrize("case", list(LARGEST))
def test_largest_reports_stay_within_the_renderer_bounds(skill, case):
    result = _run(skill, _largest(case))
    assert [len(table["rows"]) for table in _tables(result)] == LARGEST[case]
    _assert_within_renderer_bounds(result["report"])
    if case == "title_padded_with_spaces":
        assert (
            result["report"]["meta"]["title"]
            == "Regulation change report: " + "t" * 200
        )


def test_report_of_one_thousand_hunks_has_12_sections_and_1004_blocks(skill):
    """One thousand one-paragraph hunks, the exact edit limit, and no warning."""
    previous = [f"s{k}" for k in range(1001)]
    current = [p for k in range(1000) for p in (f"s{k}", f"n{k}")] + ["s1000"]
    result = _run(skill, _diff(previous, current))
    sections = result["report"]["sections"]
    assert len(result["hunks"]) == 1000 and result["changed"] is True
    assert len(sections) == 12
    assert sum(len(section["blocks"]) for section in sections) == 1004
    assert [c for c in result["checks"] if c["severity"] == "warning"] == []


def _tables(result):
    return [
        b
        for s in result["report"]["sections"]
        for b in s["blocks"]
        if b["type"] == "table"
    ]


@pytest.mark.parametrize("length", [10000, 10001])
def test_paragraph_is_cut_at_ten_thousand_characters(skill, length):
    (table,) = _tables(_run(skill, _diff(["a"], ["b" * length])))
    assert table["rows"] == [["a", "b" * 10000]] + (
        [["", "b"]] if length > 10000 else []
    )


@pytest.mark.parametrize("rows", [2000, 2001])
def test_hunk_table_is_split_at_two_thousand_rows(skill, rows):
    tables = _tables(
        _run(
            skill, _diff([f"a{k}" for k in range(rows)], [f"b{k}" for k in range(rows)])
        )
    )
    assert [len(table["rows"]) for table in tables] == [2000] + (
        [1] if rows > 2000 else []
    )
    if rows > 2000:
        assert [t["caption"] for t in tables] == [
            "Change 1 of 1: replaced, part 1 of 2",
            "Change 1 of 1: replaced, part 2 of 2",
        ]


@pytest.mark.parametrize("hunks", [100, 101])
def test_changes_sections_fill_greedily(skill, hunks):
    previous = [p for k in range(hunks) for p in (f"s{k}", f"a{k}")]
    result = _run(skill, _diff(previous, [f"s{k}" for k in range(hunks)]))
    changes = [
        s
        for s in result["report"]["sections"]
        if s["heading"]["text"].startswith("Changes")
    ]
    if hunks == 100:
        assert [(s["heading"]["text"], len(s["blocks"])) for s in changes] == [
            ("Changes", 100)
        ]
    else:
        names = [("Changes (part 1 of 2)", 100), ("Changes (part 2 of 2)", 1)]
        assert [(s["heading"]["text"], len(s["blocks"])) for s in changes] == names


def test_report_title_uses_the_trimmed_title(skill):
    result = _run(skill, _diff(["a"], ["b"], dict(ITEM, title="  Rule  ")))
    assert result["report"]["meta"]["title"] == "Regulation change report: Rule"
    assert result["item"]["title"] == "  Rule  "
    runs = result["report"]["sections"][0]["blocks"][0]["runs"]
    assert runs[1] == {"text": "Rule", "bold": True}


def test_report_hash_is_over_the_canonical_json(skill):
    result = _run(skill, _diff(["a", "é"], ["b", "é"]))
    data = json.dumps(
        result["report"], sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    assert (result["report_bytes"], result["report_sha256"]) == (
        len(data),
        hashlib.sha256(data).hexdigest(),
    )


def test_no_change_callout_and_changes_sections_exclude_each_other(skill):
    for previous, current in ((["a"], ["a"]), (["a"], ["b"])):
        report = _run(skill, _diff(previous, current))["report"]
        callouts = [
            b for b in report["sections"][0]["blocks"] if b["type"] == "callout"
        ]
        changes = [
            s for s in report["sections"] if s["heading"]["text"].startswith("Changes")
        ]
        assert bool(callouts) is not bool(changes)


def test_notes_hold_one_callout_per_warning_in_registry_order(skill):
    request = _diff([f"a{k}" for k in range(1101)], [])
    request["current_snapshot"] = {"media_type": "text/html", "text": "<p> </p>"}
    notes = _run(skill, request)["report"]["sections"][-1]["blocks"]
    assert [(b["type"], b.get("kind")) for b in notes] == [
        ("callout", "warning")
    ] * 2 + [("note", None)]
    texts = ["One snapshot has no text after normalization."]
    texts.append("The change exceeds the exact edit limit and is shown as one block.")
    assert [b["text"] for b in notes[:2]] == texts


def test_range_headers_for_counts_zero_one_and_more(skill):
    tables = _tables(_run(skill, _diff(["s", "a", "b", "t"], ["s", "t", "x"])))
    headers = [[column["header"] for column in table["columns"]] for table in tables]
    assert headers == [
        ["Before (paragraphs 2–3)", "After (none)"],
        ["Before (none)", "After (paragraph 3)"],
    ]


# --------------------------------------------------------------------------
# The iCalendar text
# --------------------------------------------------------------------------


def test_every_line_ends_with_crlf_and_no_physical_line_exceeds_75_octets(skill):
    long = _entry("a", [("2026-10-01", "é" * 120)], "T" * 150)
    ics = _run(skill, _calendar(long))["ics"]
    lines = ics.split("\r\n")
    assert lines[-1] == "" and "\n" not in ics.replace("\r\n", "")
    assert "\r" not in ics.replace("\r\n", "")
    # SUMMARY has 400 octets and DESCRIPTION fewer than 150: 5 folds and 1 fold.
    assert [line[:1] for line in lines].count(" ") == 6
    for name, folds in (("SUMMARY", 5), ("DESCRIPTION", 1)):
        assert len(_property_lines(ics, name)) == 1 + folds, name
    summary = f"SUMMARY:{'T' * 150}: {'é' * 120}"
    assert _properties(ics, "SUMMARY") == [summary]
    (description,) = _properties(ics, "DESCRIPTION")
    assert description.startswith("DESCRIPTION:Item a\\, jurisdiction demo_state. ")
    assert all(len(line.encode("utf-8")) <= 75 for line in lines)


def _property_lines(ics, name):
    """The physical lines of the first property with this name."""
    lines = ics.split("\r\n")
    start = next(n for n, line in enumerate(lines) if line.startswith(f"{name}:"))
    end = next(n for n in range(start + 1, len(lines)) if not lines[n].startswith(" "))
    return lines[start:end]


@pytest.mark.parametrize(
    "case", ["next_to_a_multibyte_character", "continuation_of_exactly_74_octets"]
)
def test_folding_is_greedy(skill, case):
    if case == "next_to_a_multibyte_character":
        title = "x" * 64 + "\u00e9" * 3
    else:
        title = "x" * (75 - len("SUMMARY:")) + "y" * 74 + "z"
    ics = _run(skill, _calendar(_entry("a", [("2026-10-01", "L")], title)))["ics"]
    physical = _property_lines(ics, "SUMMARY")
    assert _properties(ics, "SUMMARY") == [f"SUMMARY:{title}: L"]
    summary = f"SUMMARY:{title}: L".encode("utf-8")
    if case == "next_to_a_multibyte_character":
        assert physical[0].encode("utf-8") == summary[:74] and physical[1].startswith(
            " \u00e9"
        )
    else:
        assert len(physical[0].encode("utf-8")) == 75 and physical[1] == " " + "y" * 74
    assert (
        "".join([physical[0]] + [line[1:] for line in physical[1:]]).encode("utf-8")
        == summary
    )


@pytest.mark.parametrize(
    "char,written", [("\\", "\\\\"), (";", "\\;"), (",", "\\,"), ("\n", "\\n")]
)
def test_text_values_are_escaped(char, written):
    assert _module().ics_escape(f"a{char}b") == f"a{written}b"


def test_uid_is_stable_and_unique_per_item_date_and_label(skill):
    entries = [("2026-10-01", "x"), ("2026-10-01", "y"), ("2026-10-02", "x")]
    request = _calendar(_entry("a", entries), _entry("b", entries[:1]))
    uids = [
        line for line in _unfold(_run(skill, request)["ics"]) if line.startswith("UID:")
    ]
    again = [
        line for line in _unfold(_run(skill, request)["ics"]) if line.startswith("UID:")
    ]
    assert len(uids) == len(set(uids)) == 4 and uids == again
    digest = hashlib.sha256("a\n2026-10-01\nx".encode("utf-8")).hexdigest()[:32]
    assert f"UID:{digest}@regulation-watch" in uids


@pytest.mark.parametrize("given", [True, False], ids=["dtstamp", "as_of"])
def test_dtstamp_comes_from_the_request(skill, given):
    extra = {"dtstamp": "2026-09-17T08:30:05Z"} if given else {}
    request = _calendar(_entry("a", [("2026-10-01", "x")]), **extra)
    stamps = _properties(_run(skill, request)["ics"], "DTSTAMP")
    assert stamps == [
        "DTSTAMP:20260917T083005Z" if given else "DTSTAMP:20260918T000000Z"
    ]


@pytest.mark.parametrize(
    "stamp", ["2026-09-17T24:00:00Z", "2026-09-17T23:60:00Z", "2026-09-17T23:59:60Z"]
)
def test_dtstamp_time_fields_are_bounded(skill, stamp):
    result = _run(skill, _calendar(_entry("a", [("2026-10-01", "x")]), dtstamp=stamp))
    _assert_error(result, "INVALID_DATE", reason="invalid_dtstamp", path="dtstamp")


def test_ics_round_trips_through_an_unfolding_reader(skill):
    item = _entry(
        "demo_reg_01",
        [("2026-10-01", "Notice; a, b\\c" + "é" * 40)],
        "Title, with; marks",
    )
    lines = _unfold(_run(skill, _calendar(item))["ics"])
    summary = next(line for line in lines if line.startswith("SUMMARY:"))[
        len("SUMMARY:") :
    ]
    unescaped = re.sub(
        r"\\([\\;,n])", lambda m: "\n" if m.group(1) == "n" else m.group(1), summary
    )
    assert unescaped == "Title, with; marks: Notice; a, b\\c" + "é" * 40
    assert lines[:5] == [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//AO//compliance regulation_watch//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
    ]
    assert (
        "DTSTART;VALUE=DATE:20261001" in lines and "DTEND;VALUE=DATE:20261002" in lines
    )
    event = "UID DTSTAMP DTSTART DTEND SUMMARY DESCRIPTION TRANSP".split(" ")
    names = [line.replace(";", ":").split(":")[0] for line in lines]
    assert names[5:] == ["BEGIN"] + event + ["END", "END"]
    assert lines[5] == "BEGIN:VEVENT"
    assert lines[-2:] == ["END:VEVENT", "END:VCALENDAR"]


def test_days_until_is_the_day_difference(skill):
    result = _run(
        skill,
        _calendar(
            _entry("a", [("2027-03-01", "x"), ("2026-09-17", "y"), ("2026-09-18", "z")])
        ),
    )
    assert [(e["date"], e["days_until"]) for e in result["upcoming"]] == [
        ("2026-09-18", 0),
        ("2027-03-01", 164),
    ]
    assert [(e["date"], e["days_until"]) for e in result["past_due"]] == [
        ("2026-09-17", -1)
    ]


def test_calendar_of_twenty_five_thousand_dates(skill):
    dates = [(f"2027-{1 + k % 12:02d}-{1 + k // 12:02d}", f"d{k}") for k in range(50)]
    result = _run(skill, _calendar(*[_entry(f"i{n:03d}", dates) for n in range(500)]))
    assert result["counts"] == {
        "items": 500,
        "effective_dates": 25000,
        "upcoming": 25000,
        "past_due": 0,
    }
    assert _unfold(result["ics"]).count("BEGIN:VEVENT") == 25000


# --------------------------------------------------------------------------
# Ordering, characters and types
# --------------------------------------------------------------------------


@pytest.mark.parametrize("case", ["equal_dates", "equal_ids"])
def test_dates_are_ordered_by_date_then_id_then_label(skill, case):
    if case == "equal_dates":
        items = [_entry("b", [("2026-10-01", "x")]), _entry("a", [("2026-10-01", "y")])]
        expected = [("a", "y"), ("b", "x")]
    else:
        items = [
            _entry("a", [("2026-10-01", "z"), ("2026-10-01", "y"), ("2026-09-30", "w")])
        ]
        expected = [("a", "w"), ("a", "y"), ("a", "z")]
    result = _run(skill, _calendar(*items))
    assert [(e["id"], e["label"]) for e in result["upcoming"]] == expected
    events = [f"SUMMARY:Rule {name}: {label}" for name, label in expected]
    assert _properties(result["ics"], "SUMMARY") == events
    later = _run(skill, _calendar(*items, as_of="2026-10-02"))
    assert [(e["id"], e["label"]) for e in later["past_due"]] == expected


def test_control_character_in_a_title_is_an_invalid_watchlist(skill):
    request = _set(
        _fixture("validate_params.json"), ["watchlist", 1, "title"], "Rule\x7f"
    )
    path = "watchlist[1].title"
    _assert_error(
        _run(skill, request), "INVALID_WATCHLIST", reason="control_character", path=path
    )


def test_c1_character_in_a_title_is_content(skill):
    request = _set(
        _fixture("validate_params.json"), ["watchlist", 1, "title"], "Rule\x85"
    )
    assert _run(skill, request)["status"] == "ok"


def test_no_break_space_is_whitespace_in_normalisation(skill):
    result = _run(
        skill,
        _set(
            _fixture("diff_changed_params.json"), ["current_snapshot"], _plain(["a  b"])
        ),
    )
    assert [hunk["after"] for hunk in result["hunks"]] == [["a b"]]


@pytest.mark.parametrize("place", ["title", "removed_html_region"])
def test_lone_surrogate_is_illegal(skill, place):
    if place == "title":
        request = _set(
            _fixture("diff_changed_params.json"), ["item", "title"], "Rule\ud800"
        )
        _assert_error(
            _run(skill, request),
            "ILLEGAL_XML_CHARS",
            reason="illegal_character",
            path="item.title",
        )
    else:
        text = "<p>a</p><!-- \ud800 -->"
        request = _set(
            _fixture("diff_changed_params.json"), ["previous_snapshot", "text"], text
        )
        _assert_error(
            _run(skill, request),
            "ILLEGAL_XML_CHARS",
            reason="illegal_character",
            snapshot="previous",
        )


def test_character_outside_xml_in_a_plain_text_paragraph_is_illegal(skill):
    request = _set(
        _fixture("diff_changed_params.json"), ["current_snapshot"], _plain(["a￾"])
    )
    _assert_error(
        _run(skill, request),
        "ILLEGAL_XML_CHARS",
        reason="illegal_character",
        snapshot="current",
    )


def _append(request, field, suffix):
    keys = field.replace("[", ".").replace("]", "").split(".")
    keys = [int(key) if not key.strip("0123456789") else key for key in keys]
    target = request
    for key in keys[:-1]:
        target = target[key]
    target[keys[-1]] += suffix
    return request


def _surrogate_detail(field, reason="illegal_character"):
    if field.endswith("_snapshot.text") or field.endswith("_snapshot.media_type"):
        return {"reason": reason, "snapshot": field.split("_")[0]}
    return {"reason": reason, "path": field}


# A lone surrogate appended to each string field of the request. It is rejected at
# the character row, or at the earlier row whose closed list or ASCII pattern the
# value no longer meets.
SURROGATE_TABLE = """
action|validate|action|INVALID_REQUEST|unknown_action
as_of|validate|as_of|INVALID_DATE|invalid_date
dtstamp|calendar|dtstamp|INVALID_DATE|invalid_dtstamp
watchlist_id|validate|watchlist[0].id|INVALID_WATCHLIST|invalid_id
watchlist_title|validate|watchlist[0].title|ILLEGAL_XML_CHARS|illegal_character
watchlist_jurisdiction|validate|watchlist[0].jurisdiction|ILLEGAL_XML_CHARS|illegal_character
effective_date|validate|watchlist[0].effective_dates[0].date|INVALID_DATE|invalid_date
effective_date_label|validate|watchlist[0].effective_dates[0].label|ILLEGAL_XML_CHARS|illegal_character
item_id|diff|item.id|INVALID_WATCHLIST|invalid_id
item_title|diff|item.title|ILLEGAL_XML_CHARS|illegal_character
item_jurisdiction|diff|item.jurisdiction|ILLEGAL_XML_CHARS|illegal_character
previous_text|diff|previous_snapshot.text|ILLEGAL_XML_CHARS|illegal_character
previous_media_type|diff|previous_snapshot.media_type|SNAPSHOT_UNREADABLE|unsupported_media_type
previous_label|diff|previous_snapshot.label|ILLEGAL_XML_CHARS|illegal_character
current_text|diff|current_snapshot.text|ILLEGAL_XML_CHARS|illegal_character
current_media_type|diff|current_snapshot.media_type|SNAPSHOT_UNREADABLE|unsupported_media_type
current_label|diff|current_snapshot.label|ILLEGAL_XML_CHARS|illegal_character
"""
SURROGATE_FIELDS = {
    row.split("|")[0]: row.split("|")[1:] for row in SURROGATE_TABLE.strip().split("\n")
}
SURROGATE_SOURCES = {
    "validate": "validate_params.json",
    "diff": "diff_changed_params.json",
    "calendar": "calendar_params.json",
}


@pytest.mark.parametrize("name", list(SURROGATE_FIELDS))
def test_lone_surrogate_in_each_string_field(skill, name):
    source, field, code, reason = SURROGATE_FIELDS[name]
    request = _fixture(SURROGATE_SOURCES[source])
    if source == "calendar":
        request["dtstamp"] = "2026-09-18T08:30:00Z"
    _append(request, field, "\ud800")
    _assert_error(_run(skill, request), code, **_surrogate_detail(field, reason))


FAULTS = {"media_type": "application/pdf", "text": "a\x01"}
ROW_8_CASES = {
    "previous_first_for_media_types": (["media_type"], ["media_type"], "previous"),
    "previous_first_for_texts": (["text"], ["text"], "previous"),
    "previous_text_before_current_media_type": (["text"], ["media_type"], "previous"),
    "media_type_before_text_in_previous": (["text", "media_type"], [], "previous"),
    "media_type_before_text_in_current": ([], ["text", "media_type"], "current"),
}


@pytest.mark.parametrize("case", sorted(ROW_8_CASES))
def test_unreadable_snapshots_are_checked_previous_first_media_type_first(skill, case):
    previous, current, snapshot = ROW_8_CASES[case]
    request = _fixture("diff_changed_params.json")
    for name, faults in (("previous", previous), ("current", current)):
        for key in faults:
            request[f"{name}_snapshot"][key] = FAULTS[key]
    faults = previous if snapshot == "previous" else current
    reason = (
        "unsupported_media_type" if "media_type" in faults else "control_characters"
    )
    _assert_error(
        _run(skill, request), "SNAPSHOT_UNREADABLE", reason=reason, snapshot=snapshot
    )


@pytest.mark.parametrize("sides", ["both", "current_only"])
def test_paragraph_bound_is_checked_on_the_previous_snapshot_first(skill, sides):
    many = [f"p{k}" for k in range(5001)]
    request = _diff(many if sides == "both" else ["p"], many)
    snapshot = "previous" if sides == "both" else "current"
    _assert_error(
        _run(skill, request),
        "SNAPSHOT_TOO_LARGE",
        reason="too_many_paragraphs",
        snapshot=snapshot,
    )


# The character row in request order: the watchlist items (fields in their order),
# the item, the snapshot labels, then the snapshot texts, previous before current.
SNAPSHOT_KEYS = ("item", "previous_snapshot", "current_snapshot")
SNAPSHOT_FIELDS = [
    "item.jurisdiction",
    "previous_snapshot.label",
    "current_snapshot.label",
    "previous_snapshot.text",
    "current_snapshot.text",
]
WATCHLIST_FIELDS = [
    "watchlist[0].title",
    "watchlist[0].effective_dates[0].label",
    "watchlist[1].jurisdiction",
]
ROW_9_ORDER = {
    "validate": WATCHLIST_FIELDS + SNAPSHOT_FIELDS,
    "diff": ["item.title"] + SNAPSHOT_FIELDS,
    "calendar": WATCHLIST_FIELDS,
}


def _every_input(action):
    request = dict(_fixture("validate_params.json"), action=action)
    diff = _fixture("diff_changed_params.json")
    if action != "calendar":
        request.update({key: diff[key] for key in SNAPSHOT_KEYS})
    if action == "diff":
        del request["watchlist"]
    return request


@pytest.mark.parametrize("action", sorted(ROW_9_ORDER))
def test_character_row_runs_in_request_order_in_every_action(skill, action):
    fields = ROW_9_ORDER[action]
    for first, field in enumerate(fields):
        request = _every_input(action)
        for later in fields[first:]:
            _append(request, later, "\ud800")
        detail = _surrogate_detail(field)
        _assert_error(_run(skill, request), "ILLEGAL_XML_CHARS", **detail)


def test_calendar_summary_holds_the_trimmed_title(skill):
    item = _entry("a", [("2026-10-01", "Starts")], "  Padded rule  ")
    summaries = _properties(_run(skill, _calendar(item))["ics"], "SUMMARY")
    assert summaries == ["SUMMARY:Padded rule: Starts"]


@pytest.mark.parametrize("field", ["as_of", "title"])
def test_boolean_is_a_wrong_type(skill, field):
    path = ["as_of"] if field == "as_of" else ["watchlist", 0, "title"]
    request = _set(_fixture("validate_params.json"), path, field == "as_of")
    where = "as_of" if field == "as_of" else "watchlist[0].title"
    _assert_error(
        _run(skill, request), "INVALID_REQUEST", reason="wrong_type", path=where
    )


# --------------------------------------------------------------------------
# Profile, manifest, card and source
# --------------------------------------------------------------------------


@pytest.fixture
def manifest():
    with open(
        os.path.join(BUNDLE_DIR, "manifest.yaml"), "r", encoding="utf-8"
    ) as handle:
        return yaml.safe_load(handle)


def test_bundle_has_the_standard_files():
    found = []
    for folder, dirs, files in os.walk(BUNDLE_DIR):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        found += [os.path.relpath(os.path.join(folder, n), BUNDLE_DIR) for n in files]
    assert sorted(f.replace(os.sep, "/") for f in found) == EXPECTED_BUNDLE_FILES


def test_manifest_declares_the_profile_fields(manifest):
    assert manifest["name"] == REGISTRY_ID and manifest["version"] == "0.1.0"
    assert manifest["category"] == "compliance" and manifest["origin"] == "ao_defined"
    for key in ("serves_dwa", "env_vars", "requirements", "output"):
        assert key not in manifest
    assert manifest["issuer"] == ISSUER and manifest["trust_tier"] == "L0"
    assert manifest["norm_version"] == "norms-1.0.0"
    assert manifest["economic_effect"] == COMMON_ECONOMIC_EFFECT
    provenance = manifest["provenance"]
    assert set(provenance) == {"anchor", "content_sha256", "authored_on"}
    assert provenance["anchor"] == "repository"
    assert re.fullmatch("[0-9a-f]{64}", provenance["content_sha256"], re.ASCII)
    assert re.fullmatch(
        "[0-9]{4}-[0-9]{2}-[0-9]{2}", provenance["authored_on"], re.ASCII
    )
    lines = [line for line in manifest["constitution"].split("\n") if line]
    assert 2 <= len(lines) <= 5
    for number, line in enumerate(lines, start=1):
        assert line.startswith(f"{number}. ")
    shapes = _validator("output.schema.json").schema["oneOf"][:3]
    assert set(manifest["outputs"]) == {
        key for shape in shapes for key in shape["properties"]
    }


def test_manifest_constant_matches_manifest_yaml(skill, manifest):
    constant = _module().MANIFEST
    assert constant == {key: manifest[key] for key in ("name", "version", "parameters")}
    assert skill.manifest == constant


def test_params_fixtures_pass_parameter_validation(skill):
    assert len(PARAMS_FIXTURES) == 4
    for name in PARAMS_FIXTURES:
        assert skill.validate_params(_fixture(name)) is True


def test_skill_loader_loads_the_bundle():
    from skill_assay.core.loader import SkillLoader

    bundle = SkillLoader.load_skill(REGISTRY_ID)
    assert bundle["class"]().execute(_fixture("calendar_params.json"))["status"] == "ok"


def test_card_issuer_matches_the_manifest(manifest):
    card = _load_json(BUNDLE_DIR, "card.json")
    assert card["issuer"] == manifest["issuer"] and card["ui_schema"]["type"] == "card"


def test_card_sample_equals_the_output_of_its_fixture(skill):
    sample = _fixture("card_ui_samples.json")
    assert sample == _run(skill, _fixture("diff_changed_params.json"))
    for field in _load_json(BUNDLE_DIR, "card.json")["ui_schema"]["fields"]:
        value = sample
        for key in field["key"].split("."):
            value = value[key]


IMPORTS = {
    "datetime",
    "hashlib",
    "html",
    "json",
    "re",
    "typing",
    "skill_assay.core.base_skill",
}
UNICODE_METHODS = set(
    "lower upper casefold title swapcase capitalize isdigit isnumeric isalpha isalnum "
    "isspace splitlines fromisoformat".split(" ")
)
CLOCK = set("now today utcnow time perf_counter monotonic strftime strptime".split(" "))


def _source_problems(tree):
    """The source rules this test checks, as a list of problems found in one module."""
    problems = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, (float, complex)):
            problems.append("float constant")
        if isinstance(node, ast.Name) and node.id in ("float", "open"):
            problems.append(node.id)
        if isinstance(node, ast.Attribute) and node.attr in CLOCK:
            problems.append(node.attr)
        if isinstance(node, ast.ImportFrom) and node.module == "datetime":
            problems += [
                f"datetime.{a.name}"
                for a in node.names
                if a.name not in ("date", "timedelta") or a.asname
            ]
        if isinstance(node, (ast.Import, ast.ImportFrom)) and not getattr(
            node, "level", 0
        ):
            names = (
                [a.name for a in node.names]
                if isinstance(node, ast.Import)
                else [node.module]
            )
            problems += [f"import {name}" for name in names if name not in IMPORTS]
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
            continue
        func = node.func
        if isinstance(func.value, ast.Name) and func.value.id == "re":
            flags = [
                ast.dump(arg) for arg in node.args + [k.value for k in node.keywords]
            ]
            if not any("attr='ASCII'" in flag for flag in flags):
                problems.append(f"re.{func.attr} without re.ASCII")
        if func.attr in {"split", "strip", "lstrip", "rstrip"} and not node.args:
            problems.append(f"{func.attr}() without an argument")
        if func.attr in UNICODE_METHODS:
            problems.append(func.attr)
    return problems


def test_runtime_source_follows_the_source_rules():
    with open(os.path.join(BUNDLE_DIR, "skill.py"), "r", encoding="utf-8") as handle:
        tree = ast.parse(handle.read())
    assert _source_problems(tree) == []
    imported = {
        a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names
    }
    imported |= {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert imported == IMPORTS and "decimal" not in imported
    with open(os.path.join(BUNDLE_DIR, "__init__.py"), "r", encoding="utf-8") as handle:
        assert handle.read() == ""


SOURCE_CONTROLS = {
    "x = 1.5": "float constant",
    "y = float(x)": "float",
    "import decimal": "import decimal",
    "from datetime import datetime": "datetime.datetime",
    "d = date.fromisoformat(s)": "fromisoformat",
    "t = clock.today()": "today",
    "h = open(p)": "open",
    "m = re.sub('a', 'b', s)": "re.sub without re.ASCII",
    "w = s.split()": "split() without an argument",
    "u = s.casefold()": "casefold",
    "v = s.splitlines()": "splitlines",
}


@pytest.mark.parametrize("snippet", sorted(SOURCE_CONTROLS))
def test_source_rules_flag_their_positive_controls(snippet):
    assert SOURCE_CONTROLS[snippet] in _source_problems(ast.parse(snippet))


# A child process that runs every request read from standard input and writes one
# canonical output per line. It opens no file.
CHILD = r"""
import json
import sys

from skills.compliance.regulation_watch.skill import RegulationWatchSkill

skill = RegulationWatchSkill()
for request in json.loads(sys.stdin.buffer.read().decode("utf-8")):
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


def test_output_is_identical_across_hash_seeds(skill):
    requests = [_fixture(name) for name in PARAMS_FIXTURES]
    outputs = []
    for seed in ("0", "4242"):
        environment = dict(os.environ)
        environment["PYTHONPATH"] = REPOSITORY_ROOT
        environment["PYTHONHASHSEED"] = seed
        command = [sys.executable, "-B", "-c", CHILD]
        data = json.dumps(requests).encode("ascii")
        child = subprocess.run(
            command,
            input=data,
            env=environment,
            capture_output=True,
            check=False,
            timeout=120,
        )
        assert child.returncode == 0, child.stderr.decode("utf-8", "replace")
        outputs.append(child.stdout)
    assert outputs[0] == outputs[1]
    expected = [_canonical(skill.execute(r)).encode("utf-8") + b"\n" for r in requests]
    assert outputs[0] == b"".join(expected)
