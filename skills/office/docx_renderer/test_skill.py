# SPDX-License-Identifier: MIT
"""Bundle tests for office/docx_renderer.

Every test is offline. The fixtures under fixtures/ exercise the published
interface: the three actions, every error code in its check order, the
findings, the SVG subset, base64 and PNG, the package structure checked with
standard-library readers, the document bounds, and identical output across
processes.
"""

import ast
import base64
import copy
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ElementTree
import zipfile
import zlib
from decimal import Context, Decimal

import jsonschema
import pytest
import yaml

BUNDLE_DIR = os.path.dirname(os.path.abspath(__file__))
FIXTURES_DIR = os.path.join(BUNDLE_DIR, "fixtures")
SCHEMAS_DIR = os.path.join(BUNDLE_DIR, "schemas")
REPOSITORY_ROOT = os.path.abspath(os.path.join(BUNDLE_DIR, *[os.pardir] * 3))
REGISTRY_ID = "office/docx_renderer"
NS = "http://www.w3.org/2000/svg"
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
EMBED = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed"
DRAWING = "{http://schemas.openxmlformats.org/drawingml/2006/"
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
    "INVALID_REQUEST UNSUPPORTED_MODEL_VERSION EMPTY_DOCUMENT UNKNOWN_BLOCK_TYPE "
    "HEADING_LEVEL_OUT_OF_RANGE TABLE_ROW_WIDTH_MISMATCH FIGURE_MISSING_DATA "
    "FIGURE_TOO_LARGE INVALID_SVG INVALID_PNG ILLEGAL_XML_CHARS DOCUMENT_TOO_LARGE".split()
)
WARNINGS = ("EMPTY_SECTION", "LONG_TABLE", "KPI_TILES_TRUNCATED")
SEVERITY = {code: "warning" for code in WARNINGS}
SEVERITY.update(
    FIGURE_NO_CAPTION="info", DUPLICATE_HEADING="info", SVG_FALLBACK_PLACEHOLDER="info"
)
RENDERS = (
    "render_report",
    "render_change_report",
    "render_diagram_figures",
    "render_png_figure",
)
EXPECTED_FIXTURES = sorted(
    [f"{name}_params.json" for name in RENDERS + ("list_blocks", "validate_findings")]
    + [
        f"expected_{name}.json"
        for name in RENDERS + ("list_blocks", "validate_findings")
    ]
    + [f"error_{code.lower()}.json" for code in ERROR_CODES]
    + ["card_ui_samples.json"]
)
EXPECTED_BUNDLE_FILES = sorted(
    "__init__.py manifest.yaml skill.py ooxml.py container.py figures.py instructions.md "
    "card.json test_skill.py".split()
    + [f"schemas/{n}.schema.json" for n in ("request", "output", "document_model")]
    + [f"fixtures/{name}" for name in EXPECTED_FIXTURES]
)
# The SHA-256 of the SVG text of creative/diagram_renderer's four expected render
# outputs, which render_diagram_figures_params.json holds as its figures.
DIAGRAM_SVG_SHA256 = {
    "Flywheel": "7b26d2db913e5419d5cd9d6733a380a281fc0d243e098b884a3df310f59b8117",
    "Process flow": "4f40f2cf8430da861fb005682586aa74fb8ad99612b1d2d2cb3e5d696229e838",
    "Causal loop": "b4370f5d6c29340ea997c8bd16c3fbea05beccc47b14531b0bf1475620d0405c",
    "Stakeholder map": "62e7d574b8c59381be551dfc8210d2c7ff165334ceb85f0245fa9cdacd80292c",
}
PLACEHOLDER_SHA256 = "9a3fd88ec7a90b79d5369528b08366ccfc0bde33f19f5813e2a55c0afe50adb4"
PARTS = [
    "[Content_Types].xml",
    "_rels/.rels",
    "docProps/core.xml",
    "word/document.xml",
    "word/styles.xml",
    "word/numbering.xml",
    "word/settings.xml",
    "word/_rels/document.xml.rels",
]
MARKER = "ZQXMARKER"
PAD = "<!--" + "p" * 64 + "-->"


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


def _modules():
    """The runtime modules, imported when a test needs them."""
    from . import container, figures, ooxml, skill

    return skill, ooxml, container, figures


@pytest.fixture
def skill():
    return _modules()[0].DocxRendererSkill()


def _run(skill, params):
    """Run execute() on a copy of params and check the result against the output schema."""
    result = skill.execute(copy.deepcopy(params))
    _validator("output.schema.json").validate(result)
    return result


def _report():
    return copy.deepcopy(_fixture("render_report_params.json")["document"])


def _doc(*blocks, heading="Section"):
    section = {"blocks": list(blocks)}
    if heading is not None:
        section["heading"] = {"level": 1, "text": heading}
    meta = {"title": "T", "date": "2026-07-05"}
    return {"model_version": "1", "meta": meta, "sections": [section]}


def _req(document, action="render"):
    return {"action": action, "document": document}


def _set(value, path, new):
    target = value
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = new
    return value


def _svg(body="", size='width="10" height="10"', head=""):
    return f'{head}<svg xmlns="{NS}" {size}>{body}</svg>'


def _figure(svg=None, png=None, **extra):
    figure = {"type": "figure", **extra}
    if svg is not None:
        figure["svg"] = svg
    if png is not None:
        figure["png_base64"] = base64.b64encode(png).decode("ascii")
    return figure


def _chunk(kind, data):
    crc = zlib.crc32(kind + data).to_bytes(4, "big")
    return len(data).to_bytes(4, "big") + kind + data + crc


def _png(width=2, height=1, idat=b"\x00\x40\xc0", tail=b""):
    ihdr = width.to_bytes(4, "big") + height.to_bytes(4, "big") + bytes([8, 0, 0, 0, 0])
    body = _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", zlib.compress(idat))
    return b"\x89PNG\r\n\x1a\n" + body + _chunk(b"IEND", b"") + tail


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


def _package(result):
    return zipfile.ZipFile(
        io.BytesIO(base64.b64decode(result["docx_base64"], validate=True))
    )


def _part(result, name):
    return _package(result).read(name).decode("utf-8")


def _extent_text(result):
    body = _part(result, "word/document.xml")
    found = re.findall(r'<wp:extent cx="([0-9]+)" cy="([0-9]+)"/>', body)
    assert len(found) == body.count("<wp:extent")
    # The same sizes, in order, for each drawing and for its shape, under any prefix.
    root = ElementTree.fromstring(body)
    for tag in ("wordprocessingDrawing}extent", "main}ext"):
        drawn = [e for e in root.iter(DRAWING + tag) if e.get("uri") is None]
        assert [(e.get("cx"), e.get("cy")) for e in drawn] == found, tag
    return found


def _extents(result):
    return [(int(cx), int(cy)) for cx, cy in _extent_text(result)]


def _reason(text):
    return _modules()[3].svg_reason(text)


# --------------------------------------------------------------------------
# The examples
# --------------------------------------------------------------------------


def test_report_example_renders_with_the_placeholder_fallback(skill):
    result = _run(skill, _fixture("render_report_params.json"))
    assert result["counts"] == {"sections": 2, "blocks": 5, "tables": 1, "figures": 1}
    assert result["checks"] == [_check("SVG_FALLBACK_PLACEHOLDER", "s2.b2")]
    assert result["fired_any"] is False and result["encoding"] == "base64"
    assert result["docx_base64"].startswith("UEsDBBQAAAAAAAAAIQ")
    assert result == _fixture("expected_render_report.json")


def test_report_example_package_has_ten_entries_and_the_figure_extents(skill):
    result = _run(skill, _fixture("render_report_params.json"))
    names = _package(result).namelist()
    assert names == PARTS + ["word/media/image1.png", "word/media/image1.svg"]
    assert _extents(result) == [(4585208, 3056805)]
    placeholder = _package(result).read("word/media/image1.png")
    assert hashlib.sha256(placeholder).hexdigest() == PLACEHOLDER_SHA256


def test_list_blocks_returns_the_block_catalogue(skill):
    assert _run(skill, _fixture("list_blocks_params.json")) == _fixture(
        "expected_list_blocks.json"
    )


def test_validate_reports_findings_in_registry_order(skill):
    result = _run(skill, _fixture("validate_findings_params.json"))
    assert result == _fixture("expected_validate_findings.json")


def test_change_report_document_renders_without_findings(skill):
    result = _run(skill, _fixture("render_change_report_params.json"))
    assert result["counts"] == {"sections": 3, "blocks": 6, "tables": 2, "figures": 0}
    assert result["checks"] == [] and result["fired_any"] is False
    assert result == _fixture("expected_render_change_report.json")


def test_diagram_and_png_figures_render(skill):
    for name in ("render_diagram_figures", "render_png_figure"):
        assert _run(skill, _fixture(f"{name}_params.json")) == _fixture(
            f"expected_{name}.json"
        )


def _invalid_example(number):
    names = {
        1: "table_row_width_mismatch",
        2: "unsupported_model_version",
        3: "invalid_svg",
    }
    names[4] = "figure_missing_data"
    if number in names:
        return _fixture(f"error_{names[number]}.json")
    document = _report()
    image = '<image href="https://example.invalid/a.png" width="1" height="1"/>'
    figure = document["sections"][1]["blocks"][1]
    figure["svg"] = figure["svg"].replace("</svg>", image + "</svg>")
    detail = {"reason": "external_reference", "section": 2, "block": 2}
    expected = {"status": "error", "error": {"code": "INVALID_SVG", "detail": detail}}
    return {"params": _req(document), "expected": expected}


INVALID_DETAILS = {
    1: {"section": 2, "block": 1, "expected": 2, "got": 3},
    2: {"reason": "unsupported_version", "path": "document.model_version"},
    3: {"reason": "forbidden_element", "section": 2, "block": 2},
    4: {"reason": "no_figure_data", "section": 2, "block": 2},
    5: {"reason": "external_reference", "section": 2, "block": 2},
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

    monkeypatch.setattr(_modules()[0], "render_document", boom)
    result = _run(skill, _fixture("render_report_params.json"))
    detail = {"reason": "internal_error", "exception": "ZeroDivisionError"}
    assert result == {
        "status": "error",
        "error": {"code": "INTERNAL_ERROR", "detail": detail},
    }


WIDE_PNG = _png(20001, 1)
BAD_PNG = bytearray(_png())
BAD_PNG[29] ^= 0xFF
BAD_PNG = bytes(BAD_PNG)
SCRIPT_SVG = _svg("<script>x</script>")
BIG_TEXT = None


def _big_document():
    """A document whose package passes 32 MiB: 5,000,000 escaped ampersands and 10 MB of SVG."""
    global BIG_TEXT
    if BIG_TEXT is None:
        rows = [["&" * 10000] for _ in range(499)] + [["&" * 9900]]
        svg = _svg("<!--" + "s" * 1999900 + "-->")
        blocks = [{"type": "table", "columns": [{"header": ""}], "rows": rows}]
        blocks += [_figure(svg, caption="c") for _ in range(5)]
        BIG_TEXT = _doc(*blocks, heading=None)
    return copy.deepcopy(BIG_TEXT)


def _adjacent_pair(row):
    """A request that breaks the given row and the next one."""
    document = _report()
    s1, s2 = document["sections"]
    first, figure = ["sections", 0], ["sections", 1, "blocks", 1]
    rows = [["cash", "13,800.00"], ["sales", "9,800.00", "extra"]]
    edits = {
        1: [(["model_version"], "2"), (["theme"], "dark")],
        2: [(["model_version"], "2"), (["meta", "date"], "x")],
        3: [(["meta", "title"], "t" * 301), (["sections"], [s1] * 201)],
        4: [(["sections"], [{"blocks": []}] * 201)],
        5: [(["sections"], [{"blocks": []}, "x"])],
        6: [(first + ["x"], 1), (first + ["heading", "level"], 4)],
        7: [
            (first + ["heading", "level"], 4),
            (first + ["blocks", 0, "type"], "chart"),
        ],
        8: [(first + ["blocks", 0, "type"], "chart"), (first + ["blocks", 1, "x"], 1)],
        9: [(["sections", 1, "blocks", 0, "rows"], [["cash", 13800], rows[1]])],
        10: [
            (["sections", 1, "blocks", 0, "rows"], rows),
            (figure, {"type": "figure"}),
        ],
        11: [
            (
                ["sections", 1, "blocks"],
                s2["blocks"][:1] + [{"type": "figure"}, _figure(png=WIDE_PNG)],
            )
        ],
        12: [(figure, _figure(SCRIPT_SVG, WIDE_PNG))],
        13: [(figure, _figure(SCRIPT_SVG, BAD_PNG))],
        14: [(figure, _figure(_svg(), BAD_PNG, caption="a\x01"))],
    }
    if row in edits:
        for path, value in edits[row]:
            _set(document, path, value)
        return _req(document)
    big = _big_document()
    big["sections"][0]["blocks"].insert(0, {"type": "note", "text": "a\x01"})
    return _req(big)


PAIR_CODES = (
    "INVALID_REQUEST UNSUPPORTED_MODEL_VERSION INVALID_REQUEST DOCUMENT_TOO_LARGE EMPTY_DOCUMENT "
    "INVALID_REQUEST HEADING_LEVEL_OUT_OF_RANGE UNKNOWN_BLOCK_TYPE INVALID_REQUEST "
    "TABLE_ROW_WIDTH_MISMATCH FIGURE_MISSING_DATA FIGURE_TOO_LARGE INVALID_SVG INVALID_PNG "
    "ILLEGAL_XML_CHARS"
)
PAIR_CODES = dict(enumerate(PAIR_CODES.split(), start=1))


@pytest.mark.parametrize(
    "row", range(1, 16), ids=[f"row{k}-row{k + 1}" for k in range(1, 16)]
)
def test_first_violation_wins_between_adjacent_checks(skill, row):
    _assert_error(_run(skill, _adjacent_pair(row)), PAIR_CODES[row])


def test_check_order_runs_across_sections_in_document_order(skill):
    document = _set(_report(), ["sections", 0, "blocks", 0, "type"], "chart")
    document["sections"][1]["heading"]["level"] = 4
    _assert_error(
        _run(skill, _req(document)),
        "UNKNOWN_BLOCK_TYPE",
        reason="unknown_type",
        section=1,
        block=1,
    )
    document = _set(_report(), ["sections", 0, "blocks", 1, "runs", 0, "text"], "a\x01")
    document["sections"][1]["blocks"][0]["rows"][0].append("extra")
    _assert_error(
        _run(skill, _req(document)),
        "ILLEGAL_XML_CHARS",
        reason="illegal_character",
        section=1,
        block=2,
    )


def _page_breaks(*counts):
    sections = [{"blocks": [{"type": "page_break"}] * count} for count in counts]
    return dict(_doc(), sections=sections)


def test_size_totals_fire_where_they_are_reached(skill):
    result = _run(skill, _req(_page_breaks(500, 500, 500, 500, 1), "validate"))
    _assert_error(result, "DOCUMENT_TOO_LARGE", reason="too_many_blocks", section=5)


def test_section_with_more_than_500_blocks_is_too_large(skill):
    result = _run(skill, _req(_page_breaks(10, 501), "validate"))
    _assert_error(result, "DOCUMENT_TOO_LARGE", reason="too_many_blocks", section=2)


def test_package_above_32_mib_is_document_too_large(skill):
    document = _big_document()
    assert _run(skill, _req(document, "validate"))["status"] == "ok"
    _assert_error(
        _run(skill, _req(document)), "DOCUMENT_TOO_LARGE", reason="package_too_large"
    )


def test_render_stops_writing_the_body_at_the_package_limit(skill, monkeypatch):
    main, ooxml = _modules()[:2]
    run, written = ooxml.run, []

    def recorded(*args):
        text = run(*args)
        written.append(len(text))
        return text

    monkeypatch.setattr(ooxml, "run", recorded)
    monkeypatch.setattr(main, "PACKAGE_LIMIT", 100_000)
    rows = [[""] * 20 for _ in range(2000)]
    table = {"type": "table", "columns": [{"header": ""}] * 20, "rows": rows}
    result = _run(skill, _req(_doc(table)))
    _assert_error(result, "DOCUMENT_TOO_LARGE", reason="package_too_large")
    assert 0 < sum(written) <= 100_000


def _marker_requests():
    edits = [
        (["meta", "title"], MARKER * 34),
        (["meta", "title"], MARKER + "\x01"),
        (["meta", "lang"], MARKER),
        (["sections", 0, "heading", "text"], MARKER * 34),
        (["sections", 0, "blocks", 2, "kind"], MARKER),
        (["sections", 0, "blocks", 1, "type"], MARKER),
        (["sections", 0, "blocks", 1, MARKER], 1),
        (["sections", 1, "blocks", 0, "caption"], MARKER * 34),
        (["sections", 1, "blocks", 1, "svg"], _svg(f"<{MARKER}:script/>")),
        (["model_version"], MARKER),
        ([MARKER], 1),
    ]
    requests = [_req(_set(_report(), path, value)) for path, value in edits]
    return requests + [{"action": MARKER}, {"action": "list_blocks", MARKER: 1}]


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
    for request in ({}, {"action": "print"}):
        _assert_error(_run(skill, request), bad, reason="unknown_action", path="action")
    _assert_error(
        _run(skill, {"action": "render"}),
        bad,
        reason="missing_document",
        path="document",
    )
    result = _run(skill, {"action": "list_blocks", "document": _report()})
    _assert_error(result, bad, reason="unknown_key")
    result = _run(skill, _req(_set(_report(), ["model_version"], 1)))
    _assert_error(result, bad, reason="wrong_type", path="document.model_version")
    _assert_error(_run(skill, _req(["x"])), bad, reason="wrong_type", path="document")


# --------------------------------------------------------------------------
# The readings of missing fields, values that are not objects, and PNG sizes
# --------------------------------------------------------------------------


MISSING = {
    "model_version": (
        "UNSUPPORTED_MODEL_VERSION",
        {"reason": "missing_model_version", "path": "document.model_version"},
    ),
    "meta": ("INVALID_REQUEST", {"reason": "invalid_meta", "path": "document.meta"}),
    "sections": ("EMPTY_DOCUMENT", {"reason": "no_content"}),
}


@pytest.mark.parametrize("field", sorted(MISSING))
def test_missing_model_version_meta_and_sections_fail_at_their_rows(skill, field):
    document = _report()
    del document[field]
    code, detail = MISSING[field]
    _assert_error(_run(skill, _req(document)), code, **detail)


def test_sections_holding_only_a_string_are_an_empty_document(skill):
    result = _run(skill, _req(_set(_report(), ["sections"], ["x"])))
    _assert_error(result, "EMPTY_DOCUMENT", reason="no_content")


def test_section_that_is_not_an_object_is_a_section_shape_error(skill):
    document = _report()
    document["sections"].append("x")
    result = _run(skill, _req(document))
    _assert_error(result, "INVALID_REQUEST", reason="invalid_section", section=3)


def test_block_that_is_not_an_object_has_no_block_type(skill):
    result = _run(skill, _req(_set(_report(), ["sections", 0, "blocks", 1], "x")))
    _assert_error(
        result, "UNKNOWN_BLOCK_TYPE", reason="unknown_type", section=1, block=2
    )


@pytest.mark.parametrize(
    "width,height", [(0, 1), (1, 0)], ids=["zero_width", "zero_height"]
)
def test_png_with_zero_width_or_height_is_figure_too_large(skill, width, height):
    result = _run(skill, _req(_doc(_figure(png=_png(width, height), caption="c"))))
    _assert_error(
        result, "FIGURE_TOO_LARGE", reason="png_dimensions", section=1, block=1
    )


def test_png_whose_ihdr_is_too_wide_is_too_large_whatever_follows(skill):
    broken = WIDE_PNG[:33] + b"\x00\x00\x00\x05JUNK"
    result = _run(skill, _req(_doc(_figure(png=broken, caption="c"))))
    _assert_error(
        result, "FIGURE_TOO_LARGE", reason="png_dimensions", section=1, block=1
    )


def test_href_under_any_prefix_must_point_inside_the_figure():
    xlink = 'xmlns:q="http://www.w3.org/1999/xlink"'
    assert (
        _reason(
            _svg('<image q:href="http://x.test/a"/>', f'width="1" height="1" {xlink}')
        )
        == "external_reference"
    )
    assert _reason(_svg('<use q:href="#a"/>', f'width="1" height="1" {xlink}')) is None


def test_element_names_are_matched_as_written_and_url_skips_only_quotes_and_spaces():
    assert _reason(_svg("<SCRIPT/>")) is None
    assert _reason(_svg("<g style=\"fill:url( '#a')\"/>")) is None
    assert _reason(_svg('<g style="fill:url(\t#a)"/>')) == "external_reference"


def test_list_blocks_with_a_document_key_is_invalid(skill):
    result = _run(skill, {"action": "list_blocks", "document": {}})
    _assert_error(result, "INVALID_REQUEST", reason="unknown_key")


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


def test_document_model_schema_accepts_every_valid_document():
    validator = _validator("document_model.schema.json")
    for name in PARAMS_FIXTURES:
        if "document" in _fixture(name):
            validator.validate(_fixture(name)["document"])


# The error fixtures of rules that a JSON schema cannot state: the running totals,
# a document with no content, row widths, figure data, sizes, the SVG subset, PNG
# structure and characters.
SCHEMA_CANNOT_REJECT = {
    "error_document_too_large.json",
    "error_empty_document.json",
    "error_table_row_width_mismatch.json",
    "error_figure_missing_data.json",
    "error_figure_too_large.json",
    "error_invalid_svg.json",
    "error_invalid_png.json",
    "error_illegal_xml_chars.json",
}


def test_document_model_schema_rejects_every_shape_error_fixture():
    validator = _validator("document_model.schema.json")
    accepted = {
        n
        for n in ERROR_FIXTURES
        if validator.is_valid(_fixture(n)["params"]["document"])
    }
    assert accepted == SCHEMA_CANNOT_REJECT


# Values that the document model schema accepts and the skill rejects: a JSON
# number with a fraction or an exponent is not an integer for the skill, a
# pattern ending in "$" also matches before a final line feed, and the date
# pattern admits days that do not exist.
BAD, LEVEL = "INVALID_REQUEST", "HEADING_LEVEL_OUT_OF_RANGE"
FIGURE, HEADING = ["sections", 1, "blocks", 1], ["sections", 0, "heading"]
SCHEMA_WIDER = {
    "width_pct_80.0": (FIGURE + ["width_pct"], 80.0, BAD),
    "heading_level_1.0": (HEADING + ["level"], 1.0, LEVEL),
    "width_pct_8e1": (FIGURE + ["width_pct"], json.loads("8e1"), BAD),
    "heading_level_1e0": (HEADING + ["level"], json.loads("1e0"), LEVEL),
    "date_with_a_final_line_feed": (["meta", "date"], "2026-07-05\n", BAD),
    "lang_with_a_final_line_feed": (["meta", "lang"], "en\n", BAD),
    "date_2026-02-30": (["meta", "date"], "2026-02-30", BAD),
}


@pytest.mark.parametrize("case", sorted(SCHEMA_WIDER))
def test_document_model_schema_accepts_values_that_the_skill_rejects(skill, case):
    path, value, code = SCHEMA_WIDER[case]
    document = _set(_report(), path, value)
    _validator("document_model.schema.json").validate(document)
    _assert_error(_run(skill, _req(document)), code)


# --------------------------------------------------------------------------
# Findings
# --------------------------------------------------------------------------


def _finding_case(code):
    document = _report()
    blocks = document["sections"][1]["blocks"]
    if code == "EMPTY_SECTION":
        document["sections"].append({"blocks": []})
    elif code == "LONG_TABLE":
        blocks[0]["rows"] = [["a", "b"]] * 51
    elif code == "KPI_TILES_TRUNCATED":
        blocks.append(
            {"type": "kpi_tiles", "tiles": [{"label": "l", "value": "v"}] * 7}
        )
    elif code == "DUPLICATE_HEADING":
        document["sections"][1]["heading"]["text"] = "Summary"
    if code != "SVG_FALLBACK_PLACEHOLDER":
        blocks[1]["png_base64"] = base64.b64encode(_png()).decode("ascii")
    if code == "FIGURE_NO_CAPTION":
        del blocks[1]["caption"]
    return _req(document)


@pytest.mark.parametrize("code", sorted(SEVERITY))
def test_each_finding_has_its_severity_and_fired_any_effect(skill, code):
    result = _run(skill, _finding_case(code))
    assert [check["code"] for check in result["checks"]] == [code]
    assert result["checks"][0]["severity"] == SEVERITY[code]
    assert result["fired_any"] is (code in WARNINGS)


def test_three_equal_headings_name_the_second_and_third(skill):
    section = {
        "heading": {"level": 2, "text": "Same"},
        "blocks": [{"type": "page_break"}],
    }
    document = dict(_doc(), sections=[copy.deepcopy(section) for _ in range(3)])
    document["sections"].append({"heading": {"level": 1, "text": "Same"}, "blocks": []})
    checks = _run(skill, _req(document, "validate"))["checks"]
    assert checks == [
        _check("EMPTY_SECTION", "s4"),
        _check("DUPLICATE_HEADING", "s2", "s3"),
    ]


# --------------------------------------------------------------------------
# The SVG subset
# --------------------------------------------------------------------------

MINIMAL = {
    "not_xml": _svg("<g>"),
    "declaration": _svg(head="<!DOCTYPE svg>"),
    "root_not_svg": '<svg xmlns="http://www.w3.org/1999/xhtml" width="1" height="1"/>',
    "forbidden_element": _svg("<foreignObject/>"),
    "event_attribute": _svg('<g onClick="x"/>'),
    "external_reference": _svg('<image href="http://x.test/a.png"/>'),
    "no_size": _svg(size='width="0" height="10"'),
}


@pytest.mark.parametrize("reason", sorted(MINIMAL))
def test_each_subset_reason_by_a_minimal_case(skill, reason):
    assert _reason(MINIMAL[reason]) == reason
    result = _run(skill, _req(_doc(_figure(MINIMAL[reason], caption="c"))))
    _assert_error(result, "INVALID_SVG", reason=reason, section=1, block=1)


# Each case: its name, the reason it gives ("accepted" for none) and its SVG text,
# where {r} stands for a root start tag with a size and {b} for one without.
SUBSET_TABLE = """
doctype_gives_declaration|declaration|<?xml version="1.0"?><!DOCTYPE svg [<!ENTITY a "b">]>{r}{p}</svg>
processing_instruction_gives_declaration|declaration|{r}<?go now?></svg>
uppercase_url_gives_external_reference|external_reference|{r}<rect fill="URL(x)"/></svg>
uppercase_import_gives_external_reference|external_reference|{r}<style>@IMPORT 'x.css';</style></svg>
leading_stylesheet_instruction_gives_declaration|declaration|<?xml-stylesheet href="#s"?>{r}</svg>
declaration_after_leading_whitespace_is_accepted|accepted|  {n}<?xml version="1.0"?>{r}</svg>
malformed_declaration_is_not_xml|not_xml|<?xml garbage?>{r}</svg>
declaration_with_an_unquoted_version_is_not_xml|not_xml|<?xml version=1.0?>{r}</svg>
declaration_out_of_order_is_not_xml|not_xml|<?xml standalone="yes" version="1.0"?>{r}</svg>
declaration_without_a_version_is_not_xml|not_xml|<?xml ?>{r}</svg>
declaration_of_utf_16_is_not_xml|not_xml|<?xml version="1.0" encoding="UTF-16"?>{r}</svg>
declaration_of_iso_8859_1_is_not_xml|not_xml|<?xml version="1.0" encoding="ISO-8859-1"?>{r}</svg>
declaration_of_lowercase_utf_8_is_accepted|accepted|<?xml version='1.0' encoding='utf-8'?>{r}</svg>
full_utf_8_declaration_is_accepted|accepted|<?xml version="1.1" encoding = "UTF-8" standalone="yes" ?>{r}</svg>
lowercase_doctype_is_not_xml|not_xml|<!doctype svg>{r}</svg>
viewbox_with_two_spaces_is_accepted|accepted|{b}viewBox="0  0 960 640"></svg>
viewbox_with_comma_and_space_is_accepted|accepted|{b}viewBox="0, 0, 960, 640"></svg>
viewbox_with_two_commas_has_no_size|no_size|{b}viewBox="0,,0 960 640"></svg>
href_given_as_a_reference_to_a_fragment_is_accepted|accepted|{r}<use href="&#35;a"/></svg>
url_spelled_with_a_reference_is_an_external_reference|external_reference|{r}<rect fill="&#117;rl(x)"/></svg>
import_split_by_a_comment_is_an_external_reference|external_reference|{r}<style>@im<!-- -->port url(#a);</style></svg>
viewbox_with_a_space_reference_is_accepted|accepted|{b}viewBox="0&#32;0 960 640"></svg>
comment_with_two_hyphens_is_not_xml|not_xml|{r}<!-- a -- b --></svg>
repeated_attribute_is_not_xml|not_xml|{r}<g a="1" a="2"/></svg>
distinct_attributes_are_accepted|accepted|{r}<g a="1" b="2" c="3"/></svg>
repeated_prefixed_attribute_is_not_xml|not_xml|{r}<use xlink:href="#a" xlink:href="#b"/></svg>
prefixed_and_plain_names_are_distinct|accepted|{r}<use xlink:href="#a" href="#a"/></svg>
unknown_entity_is_not_xml|not_xml|{r}<text>&nbsp;</text></svg>
cdata_end_in_text_is_not_xml|not_xml|{r}<text>a]]>b</text></svg>
text_after_the_root_is_not_xml|not_xml|{r}</svg>x
comments_and_cdata_are_accepted|accepted|<!-- c -->{r}<!-- c --><text><![CDATA[<b>]]> &amp; &#x41;</text></svg>
nested_styles_are_accepted|accepted|{r}<style>a<style>b<style>c<style>d</style>e</style>f</style>g</style></svg>
import_in_an_inner_style_is_external|external_reference|{r}<style><style><style>@import x</style></style></style></svg>
import_after_an_inner_style_is_external|external_reference|{r}<style><style>a</style>@import 'x';</style></svg>
url_in_an_inner_style_is_external|external_reference|{r}<style><style><style>url(x)</style></style></style></svg>
url_before_an_inner_style_is_external|external_reference|{r}<style>url(x)<style>a</style></style></svg>
fragment_urls_in_nested_styles_are_accepted|accepted|{r}<style>url(#a)<style>url( '#b')</style></style></svg>
url_split_by_an_inner_style_is_external|external_reference|{r}<style>ur<style>l(x)</style></style></svg>
inner_style_ending_after_url_is_external|external_reference|{r}<style><style>url( </style>#a)</style></svg>
inner_style_ending_after_split_url_is_external|external_reference|{r}<style><style>u<!---->rl(</style>#a</style></svg>
inner_style_ending_in_cdata_is_external|external_reference|{r}<style><style>ur<![CDATA[l( ']]></style>#a</style></svg>
url_begun_before_an_inner_style_is_accepted|accepted|{r}<style>u<style>rl(</style>#a)</style></svg>
inner_split_import_is_external|external_reference|{r}<style><style><![CDATA[@im]]><!---->port</style></style></svg>
text_after_a_style_is_outside_it|accepted|{r}<style>ur</style>l(x)<style>@im</style>port</svg>
sibling_styles_are_not_joined|accepted|{r}<style>ur</style><style>l(</style></svg>
url_ending_an_attribute_value_is_external|external_reference|{r}<rect fill="url("/></svg>
url_ending_a_style_text_is_external|external_reference|{r}<style>a url(</style></svg>
url_then_quotes_spaces_and_a_fragment_is_accepted|accepted|{r}<rect fill="url( '&quot; #a)"/></svg>
url_then_quotes_spaces_and_a_letter_is_external|external_reference|{r}<rect fill="url( '&quot; a)"/></svg>
url_then_only_quotes_and_spaces_is_external|external_reference|{r}<rect fill="url( ' "/></svg>
several_fragment_urls_in_any_case_are_accepted|accepted|{r}<rect fill="url(#a) URL( '#b') uRl(#c)"/></svg>
one_external_url_among_several_is_external|external_reference|{r}<rect fill="url(#a) url(b) url(#c)"/></svg>
a_last_url_ending_the_value_is_external|external_reference|{r}<rect fill="url(#a) url(#b) url("/></svg>
one_external_url_in_a_style_text_is_external|external_reference|{r}<style>url(#a) url( 'b') url(#c)</style></svg>
folded_url_in_a_style_text_is_external|external_reference|{r}<style>UrL(x)</style></svg>
url_split_by_a_comment_and_cdata_is_external|external_reference|{r}<style>u<!-- c -->r<![CDATA[l( ']]>x)</style></svg>
fragment_url_split_by_a_comment_and_cdata_is_accepted|accepted|{r}<style>u<!-- c -->r<![CDATA[l( ']]>#a)</style></svg>
url_spelled_with_a_reference_in_a_style_is_accepted|accepted|{r}<style>ur&#108;( #a)</style></svg>
url_in_a_style_attribute_is_external|external_reference|{r}<g style="fill: url(x)"/></svg>
url_in_other_text_is_not_checked|accepted|{r}<text>url(x)</text></svg>
"""
TOKENS = {
    "{r}": _svg()[: -len("</svg>")],
    "{b}": f'<svg xmlns="{NS}" ',
    "{p}": PAD,
    "{n}": "\n",
}
SUBSET_CASES = {}
for line in SUBSET_TABLE.strip().split("\n"):
    name, reason, text = line.split("|", 2)
    for token, value in TOKENS.items():
        text = text.replace(token, value)
    SUBSET_CASES[name] = (text, None if reason == "accepted" else reason)


@pytest.mark.parametrize("case", sorted(SUBSET_CASES))
def test_subset_rule_case(case):
    text, reason = SUBSET_CASES[case]
    assert _reason(text) == reason


def test_a_repeat_after_many_distinct_attributes_is_not_xml():
    many, head = " ".join(f'a{i}="{i}"' for i in range(2000)), _svg()[:-6]
    assert _reason(f"{head}<g {many}/></svg>") is None
    assert _reason(f'{head}<g {many} a1999="x"/></svg>') == "not_xml"


def test_a_figure_with_a_malformed_xml_declaration_is_not_rendered(skill):
    result = _run(skill, _req(_doc(_figure("<?xml garbage?>" + _svg(), caption="c"))))
    _assert_error(result, "INVALID_SVG", reason="not_xml", section=1, block=1)


def test_viewbox_with_a_comma_and_a_negative_minimum_is_read_as_decimal(skill):
    svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="-10,-10 980 660"/>'
    result = _run(skill, _req(_doc(_figure(svg, caption="c", width_pct=50))))
    assert _extents(result) == [(2865755, 2865755 * 660 // 980)]


def test_whitespace_around_the_equals_sign_of_an_attribute_is_accepted(skill):
    svg = f'<svg xmlns  =  "{NS}" width\t=\t"10" height\n=\n"10"><g a \t\n= "1"/></svg>'
    assert _reason(svg) is None
    params = _req(_doc(_figure(svg, caption="c")))
    first = _run(skill, params)
    assert first["status"] == "ok"
    assert _canonical(first) == _canonical(_run(skill, params))


@pytest.mark.parametrize("caption", sorted(DIAGRAM_SVG_SHA256))
def test_diagram_renderer_svgs_are_accepted_with_their_hashes(skill, caption):
    params = _fixture("render_diagram_figures_params.json")
    figures = {
        block["caption"]: block["svg"]
        for block in params["document"]["sections"][0]["blocks"]
    }
    svg = figures[caption]
    assert (
        hashlib.sha256(svg.encode("utf-8")).hexdigest() == DIAGRAM_SVG_SHA256[caption]
    )
    assert _reason(svg) is None


def test_svg_is_stored_exactly_as_given(skill):
    result = _run(skill, _fixture("render_diagram_figures_params.json"))
    blocks = _fixture("render_diagram_figures_params.json")["document"]["sections"][0][
        "blocks"
    ]
    for number, block in enumerate(blocks, start=1):
        stored = _package(result).read(f"word/media/image{number}.svg")
        assert stored == block["svg"].encode("utf-8")


# --------------------------------------------------------------------------
# Base64 and PNG
# --------------------------------------------------------------------------

MALFORMED_BASE64 = {
    "outside_the_alphabet": "QUJD-A==",
    "length_not_a_multiple_of_four": "QUJDRA=",
    "padding_before_the_end": "QU=DRA==",
    "whitespace": "QUJD RA==",
    "unused_bits_not_zero": "QUJDRB==",
    "three_padding_characters": "QUJ===",
}


@pytest.mark.parametrize("form", sorted(MALFORMED_BASE64))
def test_base64_decoder_rejects_each_malformed_form(skill, form):
    assert _modules()[2].b64decode(MALFORMED_BASE64[form]) is None
    figure = {"type": "figure", "png_base64": MALFORMED_BASE64[form], "caption": "c"}
    _assert_error(
        _run(skill, _req(_doc(figure))),
        "INVALID_PNG",
        reason="base64",
        section=1,
        block=1,
    )


PNG_DEFECTS = {
    "signature": b"\x88" + _png()[1:],
    "chunk_crc": BAD_PNG,
    "ihdr_not_first": _png()[:8] + _chunk(b"tEXt", b"a") + _png()[8:],
    "no_idat": _png()[:33] + _chunk(b"IEND", b""),
    "iend_not_empty": _png()[:-12] + _chunk(b"IEND", b"x"),
    "bytes_after_iend": _png(tail=b"\x00"),
}


@pytest.mark.parametrize("defect", sorted(PNG_DEFECTS))
def test_png_check_rejects(skill, defect):
    assert _modules()[3].png_reason(PNG_DEFECTS[defect]) == "png_structure"
    figure = _figure(png=PNG_DEFECTS[defect], caption="c")
    _assert_error(
        _run(skill, _req(_doc(figure))),
        "INVALID_PNG",
        reason="png_structure",
        section=1,
        block=1,
    )


def test_placeholder_png_passes_the_check_and_decompresses_to_one_grey_pixel():
    placeholder = _modules()[3].PLACEHOLDER_PNG
    assert hashlib.sha256(placeholder).hexdigest() == PLACEHOLDER_SHA256
    assert _modules()[3].png_reason(placeholder) is None
    length = int.from_bytes(placeholder[33:37], "big")
    assert placeholder[37:41] == b"IDAT"
    pixels = zlib.decompress(placeholder[41 : 41 + length])
    assert (
        placeholder[16:26] == b"\x00\x00\x00\x01\x00\x00\x00\x01\x08\x00"
        and len(pixels) == 2
    )
    assert pixels[0] == 0 and 128 < pixels[1] < 255


# --------------------------------------------------------------------------
# The container
# --------------------------------------------------------------------------


def test_docx_base64_decodes_to_bytes_of_the_stated_length_and_hash(skill):
    result = _run(skill, _fixture("render_report_params.json"))
    data = base64.b64decode(result["docx_base64"], validate=True)
    assert data == _modules()[2].b64decode(result["docx_base64"])
    assert (
        len(data) == result["bytes"]
        and hashlib.sha256(data).hexdigest() == result["sha256"]
    )


def _media(params):
    """The names of the media parts of a render of these parameters, in order."""
    sections = params["document"]["sections"]
    blocks = [block for section in sections for block in section["blocks"]]
    figures = [block for block in blocks if block["type"] == "figure"]
    return [
        f"word/media/image{number}.{kind}"
        for number, figure in enumerate(figures, start=1)
        for kind in (("png", "svg") if "svg" in figure else ("png",))
    ]


def test_zip_entries_are_stored_in_order_with_fixed_fields(skill):
    for name in RENDERS:
        params = _fixture(f"{name}_params.json")
        package = _package(_run(skill, params))
        assert package.testzip() is None
        assert package.namelist() == PARTS + _media(params)
        for info in package.infolist():
            assert info.compress_type == zipfile.ZIP_STORED and info.flag_bits == 0
            assert info.date_time == (1980, 1, 1, 0, 0, 0)
            assert info.extra == b"" and info.comment == b""
            assert info.CRC == zlib.crc32(package.read(info.filename))


CRC_VECTORS = {
    "empty": b"",
    "check_value": b"123456789",
    "all_bytes": bytes(range(256)),
}


@pytest.mark.parametrize("vector", sorted(CRC_VECTORS))
def test_crc32_matches_zlib_on_fixed_vectors(vector):
    assert _modules()[2].crc32(CRC_VECTORS[vector]) == zlib.crc32(CRC_VECTORS[vector])
    assert _modules()[2].crc32(b"123456789") == 0xCBF43926


@pytest.mark.parametrize("length", range(6))
def test_base64_encoder_matches_the_standard_library(length):
    data = bytes(range(250, 250 - length, -1))
    text = _modules()[2].b64encode(data)
    assert text == base64.b64encode(data).decode("ascii")
    assert _modules()[2].b64decode(text) == data


def test_xml_parts_parse_and_relationships_resolve(skill):
    for name in RENDERS:
        params = _fixture(f"{name}_params.json")
        package, media = _package(_run(skill, params)), _media(params)
        names = set(package.namelist())
        types = ElementTree.fromstring(package.read("[Content_Types].xml"))
        defaults = {e.get("Extension") for e in types if e.tag.endswith("Default")}
        overrides = {e.get("PartName") for e in types if e.tag.endswith("Override")}
        assert len(types) == len(defaults) + len(overrides)
        assert {part[1:] for part in overrides} <= names
        for part in names:
            assert part.rsplit(".", 1)[-1] in defaults or "/" + part in overrides
            if part.endswith((".xml", ".rels")):
                ElementTree.fromstring(package.read(part))
        parts = [f"word/{part}.xml" for part in ("numbering", "settings", "styles")]
        for rels, base, count, expected in (
            ("_rels/.rels", "", 2, ["docProps/core.xml", "word/document.xml"]),
            (
                "word/_rels/document.xml.rels",
                "word/",
                3 + len(media),
                sorted(parts + media),
            ),
        ):
            relations = list(ElementTree.fromstring(package.read(rels)))
            ids = {relation.get("Id"): relation.get("Type") for relation in relations}
            assert len(relations) == len(ids) == count
            for relation in relations:
                assert base + relation.get("Target") in names
            targets = {r.get("Id"): base + r.get("Target") for r in relations}
            assert sorted(targets.values()) == expected
        body = _package_text(package, "word/document.xml")
        embeds = re.findall(r'r:embed="(rId[0-9]+)"', body)
        assert len(embeds) == body.count("r:embed=") == len(media)
        for embed in embeds:
            assert ids[embed].endswith("/image")
        # In figure order, each PNG on a blip and each SVG on its extension.
        drawn = [
            (element.tag.rsplit("}", 1)[-1], targets[element.get(EMBED)])
            for element in ElementTree.fromstring(body).iter()
            if element.get(EMBED) is not None
        ]
        tags = {"png": "blip", "svg": "svgBlip"}
        assert drawn == [(tags[part[-3:]], part) for part in media]


def _package_text(package, name):
    return package.read(name).decode("utf-8")


def test_document_body_has_one_element_per_block(skill):
    (body,) = ElementTree.fromstring(
        _part(_run(skill, _fixture("render_report_params.json")), "word/document.xml")
    )
    kinds = []
    for child in body:
        style = child.find(f"{W}pPr/{W}pStyle")
        kinds.append(
            child.tag[len(W) :] + ("" if style is None else ":" + style.get(f"{W}val"))
        )
    paragraph = [
        "p:Title",
        "p:Subtitle",
        "p:Heading1",
        "tbl",
        "p",
        "p:CalloutWarning",
        "p:Heading1",
    ]
    assert kinds == paragraph + ["tbl", "p:Caption", "p", "p:Caption", "sectPr"]
    assert len(body.findall(f".//{W}drawing")) == 1


FORTY = 5731510 * 40 // 100
# The figure's size as the SVG root's attributes or a PNG, and the height in EMU
# at width_pct 40.
EXTENT_SOURCES = {
    "width_and_height": ('width="200" height="100"', None, FORTY * 100 // 200),
    "width_and_height_in_px": (
        'width="200px" height="50px" viewBox="0 0 1 1"',
        None,
        FORTY // 4,
    ),
    "decimals": ('width="2.5" height="1.25"', None, FORTY * 125 // 250),
    "viewbox_only": ('viewBox="0 0 300 100"', None, FORTY * 100 // 300),
    "png_ihdr_only": (None, _png(4, 3), FORTY * 3 // 4),
}


@pytest.mark.parametrize("source", sorted(EXTENT_SOURCES))
def test_figure_extents(skill, source):
    size, png, height = EXTENT_SOURCES[source]
    svg = None if size is None else _svg(size=size)
    result = _run(skill, _req(_doc(_figure(svg, png, caption="c", width_pct=40))))
    assert _extents(result) == [(FORTY, height)]


def test_two_renders_are_byte_identical(skill):
    for name in RENDERS:
        params = _fixture(f"{name}_params.json")
        assert _canonical(_run(skill, params)) == _canonical(_run(skill, params))


def test_one_character_change_changes_the_hash(skill):
    first = _run(skill, _fixture("render_report_params.json"))
    params = _set(
        _fixture("render_report_params.json"),
        ["document", "meta", "title"],
        "demo_bakery",
    )
    assert _run(skill, params)["sha256"] != first["sha256"]


# --------------------------------------------------------------------------
# Text, characters and bounds
# --------------------------------------------------------------------------

T = '<w:t xml:space="preserve">'
BREAKS = {
    "line_feed_and_tab": ("a\nb\tc", f"{T}a</w:t><w:br/>{T}b</w:t><w:tab/>{T}c</w:t>"),
    "carriage_return_line_feed": ("a\r\nb", f"{T}a</w:t><w:br/>{T}b</w:t>"),
    "lone_carriage_return": ("a\rb", f"{T}a</w:t><w:br/>{T}b</w:t>"),
}


@pytest.mark.parametrize("case", sorted(BREAKS))
def test_line_breaks_and_tabs_in_runs(skill, case):
    text, written = BREAKS[case]
    document = _doc({"type": "paragraph", "runs": [{"text": text}]}, heading=text)
    body = _part(_run(skill, _req(document)), "word/document.xml")
    assert body.count(written) == 2
    assert body.count(f"<w:r>{written}</w:r>") == 2


def test_title_and_alt_keep_line_feeds_and_tabs_in_core_and_descr(skill):
    document = _set(
        _doc(_figure(_svg(), alt="a\r\nb\tc")), ["meta", "title"], "x\ry\tz"
    )
    result = _run(skill, _req(document))
    assert "<dc:title>x\ny\tz</dc:title>" in _part(result, "docProps/core.xml")
    assert 'descr="a\nb\tc"' in _part(result, "word/document.xml")


# (character, as written in text content, as written in an attribute value)
ESCAPES = {"ampersand": ("&", "&amp;", "&amp;"), "less_than": ("<", "&lt;", "&lt;")}
ESCAPES.update(greater_than=(">", "&gt;", "&gt;"), quote=('"', '"', "&quot;"))


@pytest.mark.parametrize("case", sorted(ESCAPES))
def test_text_is_escaped(skill, case):
    char, in_text, in_attribute = ESCAPES[case]
    document = _doc(
        {"type": "note", "text": f"a{char}b"}, _figure(_svg(), alt=f"c{char}d")
    )
    body = _part(_run(skill, _req(document)), "word/document.xml")
    assert f'descr="c{in_attribute}d"' in body and f">a{in_text}b<" in body


@pytest.mark.parametrize(
    "char", ["\x00", "￾", "\ud800"], ids=["nul", "u_fffe", "lone_surrogate"]
)
def test_character_outside_xml_is_illegal(skill, char):
    document = _doc({"type": "note", "text": f"a{char}"})
    _assert_error(
        _run(skill, _req(document)),
        "ILLEGAL_XML_CHARS",
        reason="illegal_character",
        section=1,
        block=1,
    )
    _assert_error(
        _run(skill, _req(_doc(_figure(_svg(f"<text>{char}</text>"))))),
        "ILLEGAL_XML_CHARS",
    )


# A lone surrogate appended to each string field of the request (an SVG gets it in
# a text element). It is rejected at the character row, or at the earlier row whose
# closed list, ASCII pattern or base64 alphabet the value no longer meets.
S0, S1 = "document.sections[0].blocks", "document.sections[1].blocks"
SURROGATE_TABLE = f"""
action|report|action|INVALID_REQUEST|unknown_action|0|0|action
model_version|report|document.model_version|UNSUPPORTED_MODEL_VERSION|unsupported_version|0|0|document.model_version
meta_title|report|document.meta.title|ILLEGAL_XML_CHARS|illegal_character|0|0|document.meta.title
meta_date|report|document.meta.date|INVALID_REQUEST|invalid_date|0|0|document.meta.date
meta_lang|report|document.meta.lang|INVALID_REQUEST|invalid_lang|0|0|document.meta.lang
style_preset|report|document.style.preset|INVALID_REQUEST|invalid_style|0|0|document.style.preset
heading_text|report|document.sections[0].heading.text|ILLEGAL_XML_CHARS|illegal_character|1|0|
block_type|report|{S0}[0].type|UNKNOWN_BLOCK_TYPE|unknown_type|1|1|
tile_label|report|{S0}[0].tiles[0].label|ILLEGAL_XML_CHARS|illegal_character|1|1|
tile_value|report|{S0}[0].tiles[0].value|ILLEGAL_XML_CHARS|illegal_character|1|1|
tile_delta|report|{S0}[0].tiles[0].delta|ILLEGAL_XML_CHARS|illegal_character|1|1|
run_text|report|{S0}[1].runs[0].text|ILLEGAL_XML_CHARS|illegal_character|1|2|
callout_kind|report|{S0}[2].kind|INVALID_REQUEST|invalid_block|1|3|
callout_text|report|{S0}[2].text|ILLEGAL_XML_CHARS|illegal_character|1|3|
column_header|report|{S1}[0].columns[0].header|ILLEGAL_XML_CHARS|illegal_character|2|1|
column_align|report|{S1}[0].columns[1].align|INVALID_REQUEST|invalid_block|2|1|
table_cell|report|{S1}[0].rows[0][0]|ILLEGAL_XML_CHARS|illegal_character|2|1|
table_caption|report|{S1}[0].caption|ILLEGAL_XML_CHARS|illegal_character|2|1|
figure_svg|report|{S1}[1].svg|ILLEGAL_XML_CHARS|illegal_character|2|2|
figure_caption|report|{S1}[1].caption|ILLEGAL_XML_CHARS|illegal_character|2|2|
figure_png_base64|png|{S0}[0].png_base64|INVALID_PNG|base64|1|1|
figure_alt|png|{S0}[0].alt|ILLEGAL_XML_CHARS|illegal_character|1|1|
list_style|list|{S0}[0].style|INVALID_REQUEST|invalid_block|1|1|
list_item|list|{S0}[0].items[0]|ILLEGAL_XML_CHARS|illegal_character|1|1|
note_text|note|{S0}[0].text|ILLEGAL_XML_CHARS|illegal_character|1|1|
"""
SURROGATE_FIELDS = {
    row.split("|")[0]: row.split("|")[1:] for row in SURROGATE_TABLE.strip().split("\n")
}
SURROGATE_SOURCES = {
    "report": lambda: _req(_report()),
    "png": lambda: _fixture("render_png_figure_params.json"),
    "list": lambda: _req(_doc({"type": "list", "items": ["a"], "style": "bullet"})),
    "note": lambda: _req(_doc({"type": "note", "text": "a"})),
}


@pytest.mark.parametrize("name", list(SURROGATE_FIELDS))
def test_lone_surrogate_in_each_string_field(skill, name):
    source, field, code, reason, section, block, path = SURROGATE_FIELDS[name]
    keys = field.replace("[", ".").replace("]", "").split(".")
    keys = [int(key) if not key.strip("0123456789") else key for key in keys]
    request = target = SURROGATE_SOURCES[source]()
    for key in keys[:-1]:
        target = target[key]
    old = target[keys[-1]]
    new = old + "\ud800"
    if name == "figure_svg":
        new = old.replace("</svg>", "<text>\ud800</text></svg>")
    target[keys[-1]] = new
    expected = {"reason": reason, "section": int(section), "block": int(block)}
    expected = {key: value for key, value in expected.items() if value}
    _assert_error(
        _run(skill, request), code, **expected, **({"path": path} if path else {})
    )


@pytest.mark.parametrize(
    "char", ["\x85", "\xa0", " "], ids=["next_line", "no_break_space", "line_separator"]
)
def test_c1_no_break_space_and_line_separator_are_content(skill, char):
    result = _run(skill, _req(_doc({"type": "note", "text": f"a{char}b"})))
    assert f"a{char}b" in _part(result, "word/document.xml")


def _svg_of(characters, extra=""):
    """An SVG of exactly the given number of characters, padded with a comment."""
    head = _svg("<!--")[: -len("</svg>")]
    fill = characters - len(head) - len("--></svg>") - len(extra)
    return head + extra + "c" * fill + "--></svg>"


def _bound_case(bound, over):
    extra = 1 if over else 0
    if bound == "sections":
        return (
            dict(
                _doc(), sections=[{"blocks": [{"type": "page_break"}]}] * (200 + extra)
            ),
            "too_many_sections",
        )
    if bound == "blocks":
        return _page_breaks(500, 500, 500, 500 + extra), "too_many_blocks"
    if bound == "text":
        runs = [{"text": "x" * 100000}] * 49 + [{"text": "x" * (100000 - 21 + extra)}]
        return (
            dict(
                _doc(heading=None),
                sections=[{"blocks": [{"type": "paragraph", "runs": runs}]}],
            ),
            "too_much_text",
        )
    if bound == "figures":
        return _doc(*[_figure(_svg(), caption="c")] * (50 + extra)), "too_many_figures"
    if bound == "figure_bytes":
        svgs = [_svg_of(2000000)] * 9 + [_svg_of(2000000, "é" if over else "")]
        return (
            _doc(*[_figure(svg, caption="c") for svg in svgs]),
            "too_much_figure_data",
        )
    if bound == "one_svg":
        return _doc(_figure(_svg_of(2000000 + extra), caption="c")), "svg_too_large"
    if bound == "one_png":
        size = 5000000 + extra - 8 - 12 * 3 - 13
        png = _png()[:33] + _chunk(b"IDAT", b"\x00" * size) + _chunk(b"IEND", b"")
        return _doc(_figure(png=png, caption="c")), "png_too_large"
    return _doc(_figure(png=_png(20000 + extra, 1), caption="c")), "png_dimensions"


BOUNDS = [
    "sections",
    "blocks",
    "text",
    "figures",
    "figure_bytes",
    "one_svg",
    "one_png",
    "png_width",
]
BOUND_CASES = [(b, o) for b in BOUNDS for o in (False, True)]


@pytest.mark.parametrize(
    "bound,over",
    BOUND_CASES,
    ids=[f"{b}-{'past' if o else 'edge'}" for b, o in BOUND_CASES],
)
def test_document_bound_at_its_edge_and_one_past(skill, bound, over):
    document, reason = _bound_case(bound, over)
    result = _run(skill, _req(document, "validate"))
    if not over:
        assert result["status"] == "ok", result
    else:
        code = (
            "FIGURE_TOO_LARGE"
            if bound in ("one_svg", "one_png", "png_width")
            else "DOCUMENT_TOO_LARGE"
        )
        assert (
            result["error"]["code"] == code
            and result["error"]["detail"]["reason"] == reason
        )


RUNS = ["sections", 0, "blocks", 1, "runs"]
# A value of another JSON type than its field takes, or a value under a key that
# the model does not have, adds nothing to the size totals however long it is, and
# fails at its own later check.
BEYOND = "x" * 5_000_001
UNKNOWN_BLOCK_KEY = ["sections", 0, "blocks", 0, "extra"]
OTHER_TYPES = {
    "blocks_an_object": (["sections", 0, "blocks"], {}, "invalid_section"),
    "run_text_a_number": (RUNS + [0, "text"], 5, "invalid_block"),
    "section_a_string": (["sections", 1], "x", "invalid_section"),
    "svg_a_number": (FIGURE + ["svg"], 5, "invalid_block"),
    "run_text_a_small_object": (RUNS + [0, "text"], {"a": "x"}, "invalid_block"),
    "run_text_a_long_object": (RUNS + [0, "text"], {"a": BEYOND}, "invalid_block"),
    "svg_a_long_object": (FIGURE + ["svg"], {"a": BEYOND}, "invalid_block"),
    "caption_a_long_array": (FIGURE + ["caption"], [BEYOND], "invalid_block"),
    "heading_text_a_long_array": (HEADING + ["text"], [BEYOND], "invalid_heading"),
    "section_a_long_string": (["sections", 1], BEYOND, "invalid_section"),
    "blocks_a_long_string": (["sections", 0, "blocks"], BEYOND, "invalid_section"),
    "long_string_under_an_unknown_block_key": (
        UNKNOWN_BLOCK_KEY,
        BEYOND,
        "invalid_block",
    ),
    "long_array_under_an_unknown_block_key": (
        UNKNOWN_BLOCK_KEY,
        [BEYOND],
        "invalid_block",
    ),
    "long_string_under_an_unknown_section_key": (
        ["sections", 0, "extra"],
        BEYOND,
        "invalid_section",
    ),
}
WRONG_TYPES = {
    "heading_level_true": (HEADING + ["level"], True, "invalid_heading"),
    "width_pct_true": (FIGURE + ["width_pct"], True, "invalid_block"),
    "bold_1": (RUNS + [1, "bold"], 1, "invalid_block"),
}


@pytest.mark.parametrize("case", sorted(OTHER_TYPES))
def test_size_pass_ignores_values_of_another_type(skill, case):
    path, value, reason = OTHER_TYPES[case]
    error = _run(skill, _req(_set(_report(), path, value)))["error"]
    assert (error["code"], error["detail"]["reason"]) == (BAD, reason)


def test_a_block_that_is_a_long_string_is_an_unknown_block_type(skill):
    document = _set(_report(), ["sections", 0, "blocks", 0], BEYOND)
    result = _run(skill, _req(document, "validate"))
    _assert_error(
        result, "UNKNOWN_BLOCK_TYPE", reason="unknown_type", section=1, block=1
    )


# The size pass reads each block by the keys of its declared type. A value under a
# key that the type does not have, and every value of a block of an unknown type or
# with no type, add nothing to the totals and fail at their own later check.
WIDE = "ü" * 10_000_001  # 20,000,002 UTF-8 bytes
UNTYPED = "UNKNOWN_BLOCK_TYPE"  # the cases named unknown_type_ and no_type_
KEY_OF_ANOTHER_TYPE = {
    "page_break_text": {"type": "page_break", "text": BEYOND},
    "page_break_run_text": {"type": "page_break", "runs": [{"text": BEYOND}]},
    "note_caption": {"type": "note", "text": "x", "caption": BEYOND},
    "paragraph_item": {"type": "paragraph", "runs": [{"text": "x"}], "items": [BEYOND]},
    "figure_text": {"type": "figure", "svg": _svg(), "text": BEYOND},
    "list_row_cell": {"type": "list", "items": ["x"], "rows": [[BEYOND]]},
    "note_svg": {"type": "note", "text": "x", "svg": WIDE},
    "page_break_svg": {"type": "page_break", "svg": WIDE},
    "unknown_type_text": {"type": "bogus", "text": BEYOND},
    "unknown_type_svg": {"type": "bogus", "svg": WIDE},
    "unknown_type_long_name": {"type": BEYOND},
    "no_type_text": {"text": BEYOND},
    "no_type_svg": {"svg": WIDE},
}


@pytest.mark.parametrize("case", sorted(KEY_OF_ANOTHER_TYPE))
def test_a_key_the_block_type_does_not_have_adds_nothing_to_the_totals(skill, case):
    untyped = case.startswith(("unknown_type", "no_type"))
    code, reason = (UNTYPED, "unknown_type") if untyped else (BAD, "invalid_block")
    block = KEY_OF_ANOTHER_TYPE[case]
    result = _run(skill, _req(_doc(block, heading=None), "validate"))
    _assert_error(result, code, reason=reason, section=1, block=1)


# Every field of each type, filled to the text or the figure-data bound and one past.
COLUMN = {"header": "a", "align": "left"}
OWN_FIELDS = {
    "paragraph": {"runs": [{"text": "a"}]},
    "list": {"items": ["a"], "style": "bullet"},
    "table": {"columns": [COLUMN], "rows": [["a"]], "caption": "a"},
    "kpi_tiles": {"tiles": [{"label": "a", "value": "a", "delta": "a"}]},
    "figure": {"caption": "a", "alt": "a", "svg": "", "png_base64": ""},
    "callout": {"kind": "info", "text": "a"},
    "note": {"text": "a"},
}


def _leaves(value, path=()):
    """The (path, text) of every string inside a value."""
    if isinstance(value, str):
        return [(path, value)]
    pairs = value.items() if isinstance(value, dict) else enumerate(value)
    return [leaf for key, item in pairs for leaf in _leaves(item, path + (key,))]


OWN = [(kind, *p) for kind, fields in OWN_FIELDS.items() for p, _ in _leaves(fields)]
# At the figure-data bound, the figure's own size check is next.
DATA_EDGE = {"svg": "svg_too_large", "png_base64": "png_too_large"}


@pytest.mark.parametrize("over", [0, 1], ids=["edge", "past"])
@pytest.mark.parametrize("field", OWN, ids=[".".join(map(str, f)) for f in OWN])
def test_the_fields_of_the_block_type_count_up_to_the_bounds(skill, field, over):
    kind, *path = field
    block = {"type": kind, **copy.deepcopy(OWN_FIELDS[kind])}
    document, data = _doc(_set(block, path, ""), heading=None), path[0] in DATA_EDGE
    texts = [t for p, t in _leaves(document) if not set(p) & set(DATA_EDGE)]
    n = (20_000_000 if data else 5_000_000 - sum(map(len, texts))) + over
    png = path[0] == "png_base64"
    fill = "A" * (4 * (n // 3)) + ("", "AA==", "AAA=")[n % 3] if png else "x" * n
    _set(block, path, fill)
    result = _run(skill, _req(document, "validate"))
    past = "too_much_figure_data" if data else "too_much_text"
    edge = ("FIGURE_TOO_LARGE", DATA_EDGE[path[0]]) if data else (BAD, "invalid_block")
    code, reason = ("DOCUMENT_TOO_LARGE", past) if over else edge
    _assert_error(result, code, reason=reason, section=1, block=1)


def test_a_row_of_more_than_a_million_cells_is_a_width_mismatch(skill):
    table = {"type": "table", "columns": [{"header": "h"}], "rows": [[""] * 1000001]}
    result = _run(skill, _req(_doc(table), "validate"))
    detail = {"section": 1, "block": 1, "expected": 1, "got": 1000001}
    _assert_error(result, "TABLE_ROW_WIDTH_MISMATCH", **detail)


@pytest.mark.parametrize("field", sorted(WRONG_TYPES))
def test_wrong_type_where_an_integer_or_a_flag_is_expected(skill, field):
    path, value, reason = WRONG_TYPES[field]
    error = _run(skill, _req(_set(_report(), path, value)))["error"]
    assert (error["code"], error["detail"]["reason"]) == (BAD, reason)


def test_document_date_must_be_a_real_date(skill):
    for text in ("2026-02-30", "0000-01-01", "2026-7-05"):
        result = _run(skill, _req(_set(_report(), ["meta", "date"], text)))
        _assert_error(
            result, "INVALID_REQUEST", reason="invalid_date", path="document.meta.date"
        )


def test_document_date_is_written_as_given(skill):
    result = _run(skill, _fixture("render_report_params.json"))
    core = _part(result, "docProps/core.xml")
    assert core.count(">2026-07-05T00:00:00Z</dcterms:") == 2
    for name in ("created", "modified"):
        assert core.count(f">2026-07-05T00:00:00Z</dcterms:{name}>") == 1
    assert (
        '<w:pStyle w:val="Subtitle"/></w:pPr><w:r><w:t xml:space="preserve">2026-07-05</w:t>'
        in _part(result, "word/document.xml")
    )


LONG = "9" * 10000
# A wide figure is 0 EMU high; a tall one is 5731510 x (10**10000 - 1) EMU high.
HUGE = {
    "wide": (f'width="{LONG}" height="1"', "0"),
    "tall": (
        f'width="1" height="{LONG}"',
        format(Context(prec=20000).multiply(5731510, Decimal(LONG)), "f"),
    ),
}


@pytest.mark.parametrize("case", sorted(HUGE))
def test_huge_svg_size_numbers_do_not_raise(skill, case):
    size, height = HUGE[case]
    params = _req(_doc(_figure(_svg(size=size), caption="c")))
    first, second = _run(skill, params), _run(skill, params)
    assert first["status"] == "ok" and _canonical(first) == _canonical(second)
    assert _extent_text(first) == [("5731510", height)]


def test_svg_number_as_long_as_the_bound_allows_renders_identically_twice(skill):
    head = f'<svg xmlns="{NS}" height="1" width="'
    digits = 2000000 - len(head) - len('"/>')
    params = _req(_doc(_figure(head + "7" * digits + '"/>', caption="c")))
    first, second = _run(skill, params), _run(skill, params)
    assert first["status"] == "ok" and _canonical(first) == _canonical(second)
    assert _extents(first) == [(5731510, 0)]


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
    assert manifest["category"] == "office" and manifest["origin"] == "ao_defined"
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
    render = _validator("output.schema.json").schema["oneOf"]
    keys = set(render[0]["properties"]) | set(render[2]["properties"])
    assert set(manifest["outputs"]) == keys


def test_manifest_constant_matches_manifest_yaml(skill, manifest):
    constant = _modules()[0].MANIFEST
    assert constant == {key: manifest[key] for key in ("name", "version", "parameters")}
    assert skill.manifest == constant


def test_params_fixtures_pass_parameter_validation(skill):
    assert len(PARAMS_FIXTURES) == 6
    for name in PARAMS_FIXTURES:
        assert skill.validate_params(_fixture(name)) is True


def test_skill_loader_loads_the_bundle():
    from skill_assay.core.loader import SkillLoader

    bundle = SkillLoader.load_skill(REGISTRY_ID)
    assert bundle["class"]().execute({"action": "list_blocks"})["status"] == "ok"


def test_card_issuer_matches_the_manifest(manifest):
    card = _load_json(BUNDLE_DIR, "card.json")
    assert card["issuer"] == manifest["issuer"] and card["ui_schema"]["type"] == "card"


def test_card_sample_equals_the_output_of_its_fixture(skill):
    sample = _fixture("card_ui_samples.json")
    assert sample == _run(skill, _fixture("render_report_params.json"))
    for field in _load_json(BUNDLE_DIR, "card.json")["ui_schema"]["fields"]:
        value = sample
        for key in field["key"].split("."):
            value = value[key]


RUNTIME_MODULES = ("skill.py", "ooxml.py", "container.py", "figures.py")
IMPORTS = {
    "datetime",
    "decimal",
    "hashlib",
    "re",
    "typing",
    "skill_assay.core.base_skill",
}
# The bundle's own modules, which skill.py imports by their full name.
OWN = "skills.office.docx_renderer."
CONTEXT_NAMES = set(
    "getcontext setcontext localcontext DefaultContext BasicContext ExtendedContext".split()
)
UNICODE_METHODS = set(
    "lower upper casefold title swapcase capitalize isdigit isnumeric isalpha isalnum "
    "isspace splitlines fromisoformat".split()
)
CLOCK = set("now today utcnow time perf_counter monotonic strftime strptime".split())
CONTEXT_FIELDS = set("prec rounding Emin Emax capitals clamp flags traps".split())


def _source_problems(tree):
    """The source rules this test checks, as a list of problems found in one module."""
    problems = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, (float, complex)):
            problems.append("float constant")
        if isinstance(node, ast.Name) and node.id in {"float", "open"} | CONTEXT_NAMES:
            problems.append(node.id)
        if isinstance(node, ast.Attribute) and node.attr in CONTEXT_NAMES | CLOCK:
            problems.append(node.attr)
        if isinstance(node, ast.ImportFrom) and node.module == "datetime":
            problems += [
                f"datetime.{a.name}" for a in node.names if a.name != "date" or a.asname
            ]
        if isinstance(node, (ast.Import, ast.ImportFrom)) and not getattr(
            node, "level", 0
        ):
            names = (
                [a.name for a in node.names]
                if isinstance(node, ast.Import)
                else [node.module]
            )
            problems += [
                f"import {n}"
                for n in names
                if n not in IMPORTS and not n.startswith(OWN)
            ]
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Name) and func.id == "str":
            problems.append("str")
        if isinstance(func, ast.Name) and func.id == "Context":
            if {
                keyword.arg for keyword in node.keywords
            } != CONTEXT_FIELDS or node.args:
                problems.append("Context without every field")
        if not isinstance(func, ast.Attribute):
            continue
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
    imported = set()
    for name in RUNTIME_MODULES:
        with open(os.path.join(BUNDLE_DIR, name), "r", encoding="utf-8") as handle:
            tree = ast.parse(handle.read())
        assert _source_problems(tree) == [], name
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported |= {alias.name for alias in node.names}
            elif isinstance(node, ast.ImportFrom) and not node.level:
                imported.add(node.module)
    assert {name for name in imported if not name.startswith(OWN)} == IMPORTS
    with open(os.path.join(BUNDLE_DIR, "__init__.py"), "r", encoding="utf-8") as handle:
        assert handle.read() == ""


SOURCE_CONTROLS = {
    "x = 1.5": "float constant",
    "y = float(x)": "float",
    "z = str(n)": "str",
    "c = getcontext()": "getcontext",
    "d = date.fromisoformat(s)": "fromisoformat",
    "from datetime import datetime": "datetime.datetime",
    "t = clock.now()": "now",
    "import zipfile": "import zipfile",
    "h = open(p)": "open",
    "c = Context(prec=34)": "Context without every field",
    "m = re.fullmatch('a', s)": "re.fullmatch without re.ASCII",
    "w = s.strip()": "strip() without an argument",
    "u = s.upper()": "upper",
}


@pytest.mark.parametrize("snippet", sorted(SOURCE_CONTROLS))
def test_source_rules_flag_their_positive_controls(snippet):
    assert SOURCE_CONTROLS[snippet] in _source_problems(ast.parse(snippet))


# A child process that runs every request read from standard input and writes
# one canonical output per line. With the argument "altered" it first changes
# the default and the thread's decimal context, as a host might before it
# imports the skill. It opens no file.
CHILD = r"""
import decimal
import json
import sys

if sys.argv[1] == "altered":
    for context in (decimal.DefaultContext, decimal.getcontext()):
        context.Emax = 2
        context.capitals = 0
        context.traps[decimal.Inexact] = True
        context.traps[decimal.Rounded] = True

from skills.office.docx_renderer.skill import DocxRendererSkill

skill = DocxRendererSkill()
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


def _run_in_child(requests, mode, seed):
    environment = dict(os.environ)
    environment["PYTHONPATH"] = REPOSITORY_ROOT
    environment["PYTHONHASHSEED"] = seed
    command = [sys.executable, "-B", "-c", CHILD, mode]
    data = json.dumps(requests).encode("ascii")
    options = dict(capture_output=True, check=False, timeout=120)
    return subprocess.run(command, input=data, env=environment, **options)


def test_output_is_identical_across_hash_seeds(skill):
    requests = [_fixture(name) for name in PARAMS_FIXTURES]
    first, second = (_run_in_child(requests, "plain", seed) for seed in ("0", "4242"))
    assert first.returncode == 0, first.stderr.decode("utf-8", "replace")
    assert second.returncode == 0, second.stderr.decode("utf-8", "replace")
    assert first.stdout == second.stdout
    expected = [_canonical(skill.execute(r)).encode("utf-8") + b"\n" for r in requests]
    assert first.stdout == b"".join(expected)


def test_results_do_not_depend_on_the_host_decimal_context():
    """A host that changes the default and the thread's decimal context before
    it imports the skill gets the same output bytes for every params fixture."""
    requests = [_fixture(name) for name in PARAMS_FIXTURES]
    plain = _run_in_child(requests, "plain", "0")
    assert plain.returncode == 0, plain.stderr.decode("utf-8", "replace")
    altered = _run_in_child(requests, "altered", "0")
    assert altered.returncode == 0, altered.stderr.decode("utf-8", "replace")
    assert len(plain.stdout.splitlines()) == 6
    assert altered.stdout == plain.stdout
