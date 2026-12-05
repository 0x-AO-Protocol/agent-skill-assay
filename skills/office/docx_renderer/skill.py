"""Render a JSON document model to a Word package, returned as base64 text.

list_blocks returns the model version, the presets and the eight block types;
validate runs every check of render except the size of the assembled package and
returns the counts and the findings; render also writes the package, checks its
size, and returns its bytes as base64 with the byte count and the SHA-256. Figures
arrive as content: SVG text within a fixed subset, and a PNG as base64. The skill
reads no file and writes none, makes no network call and reads no clock. A
contract violation returns an error envelope with a code from the closed
registry; an unexpected internal fault returns the one-code fault registry entry
INTERNAL_ERROR.
"""

import hashlib
import re
from datetime import date
from typing import Any, Dict, List, Optional, Tuple

from skill_assay.core.base_skill import BaseSkill

# The framework's loader runs skill.py as a module of its own, so the bundle's
# other modules are imported by their full name.
import skills.office.docx_renderer.container as container
import skills.office.docx_renderer.figures as figures
from skills.office.docx_renderer.ooxml import render_document

REGISTRY_ID = "office/docx_renderer"
VERSION = "0.1.0"
PARAMETERS = {
    "type": "object",
    "properties": {
        "action": {
            "type": "string",
            "enum": ["list_blocks", "validate", "render"],
            "description": "list_blocks returns the block catalogue; validate runs every check "
            "except the package size and returns the findings; render also checks the "
            "package size and returns the package as base64.",
        },
        "document": {
            "type": "object",
            "description": "The document model, version 1, for validate and render.",
        },
    },
    "required": ["action"],
    "additionalProperties": False,
}
MANIFEST = {"name": REGISTRY_ID, "version": VERSION, "parameters": PARAMETERS}
ERROR_REGISTRY = tuple(
    "INVALID_REQUEST UNSUPPORTED_MODEL_VERSION EMPTY_DOCUMENT UNKNOWN_BLOCK_TYPE "
    "HEADING_LEVEL_OUT_OF_RANGE TABLE_ROW_WIDTH_MISMATCH FIGURE_MISSING_DATA "
    "FIGURE_TOO_LARGE INVALID_SVG INVALID_PNG ILLEGAL_XML_CHARS DOCUMENT_TOO_LARGE".split(
        " "
    )
)
WARNINGS = ("EMPTY_SECTION", "LONG_TABLE", "KPI_TILES_TRUNCATED")
INFOS = ("FIGURE_NO_CAPTION", "DUPLICATE_HEADING", "SVG_FALLBACK_PLACEHOLDER")
FINDINGS = tuple((code, "warning") for code in WARNINGS) + tuple(
    (code, "info") for code in INFOS
)
# Each block type with its required and optional keys, in the catalogue's order.
BLOCKS = (
    ("paragraph", ("runs",), ()),
    ("list", ("items",), ("style",)),
    ("table", ("columns", "rows"), ("caption",)),
    ("kpi_tiles", ("tiles",), ()),
    ("figure", (), ("caption", "width_pct", "alt", "svg", "png_base64")),
    ("callout", ("kind", "text"), ()),
    ("page_break", (), ()),
    ("note", ("text",), ()),
)
KEYS = {
    kind: (set(required), set(required) | set(optional))
    for kind, required, optional in BLOCKS
}
ACTIONS = ("list_blocks", "validate", "render")
MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", re.ASCII)
LANG = re.compile(r"[a-z]{2,3}(-[A-Z]{2})?", re.ASCII)
# A character outside XML 1.0 Char, a lone surrogate included.
ILLEGAL = re.compile("[^\t\n\r\x20-퟿-�\U00010000-\U0010ffff]", re.ASCII)
LIMITS = {
    "sections": 200,
    "blocks": 2000,
    "text": 5000000,
    "figures": 50,
    "figure_bytes": 20000000,
}
PACKAGE_LIMIT = 33554432


class _ContractError(Exception):
    """Internal signal carrying a closed-registry code and a detail object."""

    def __init__(self, code: str, detail: Dict[str, Any]):
        super().__init__(code)
        self.code = code
        self.detail = detail


def _fail(
    code: str, reason: str, section: int = 0, block: int = 0, path: str = ""
) -> None:
    detail: Dict[str, Any] = {"reason": reason}
    detail.update(
        {key: value for key, value in (("section", section), ("block", block)) if value}
    )
    if path:
        detail["path"] = path
    raise _ContractError(code, detail)


def _json_type(value: Any) -> str:
    """The JSON type of a parsed request value.

    A parsed request holds only these Python types; any other value is read as a
    JSON number written with a fraction or an exponent, which is not an integer.
    """
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    for name, kind in (("string", str), ("object", dict), ("array", list)):
        if isinstance(value, kind):
            return name
    return "null" if value is None else "number"


def _text(value: Any, low: int, high: int) -> bool:
    return isinstance(value, str) and low <= len(value) <= high


def _each(value: Any, low: int, high: int, check: Any) -> bool:
    """A list of low to high items, each of which passes the check."""
    return (
        isinstance(value, list)
        and low <= len(value) <= high
        and all(check(item) for item in value)
    )


def _keys(value: Any, required: set, optional: set) -> bool:
    return isinstance(value, dict) and required <= set(value) <= required | optional


def _row_1(params: Any) -> Tuple[str, Optional[Dict[str, Any]]]:
    if not isinstance(params, dict):
        _fail("INVALID_REQUEST", "not_an_object")
    action = params.get("action")
    if "action" in params and not isinstance(action, str):
        _fail("INVALID_REQUEST", "wrong_type", path="action")
    if action not in ACTIONS:
        _fail("INVALID_REQUEST", "unknown_action", path="action")
    if set(params) - (
        {"action"} if action == "list_blocks" else {"action", "document"}
    ):
        _fail("INVALID_REQUEST", "unknown_key")
    if action == "list_blocks":
        return action, None
    if "document" not in params:
        _fail("INVALID_REQUEST", "missing_document", path="document")
    document = params["document"]
    if not isinstance(document, dict):
        _fail("INVALID_REQUEST", "wrong_type", path="document")
    if set(document) - {"model_version", "meta", "style", "sections"}:
        _fail("INVALID_REQUEST", "unknown_key", path="document")
    for key, kind in (
        ("model_version", str),
        ("meta", dict),
        ("style", dict),
        ("sections", list),
    ):
        if key in document and not isinstance(document[key], kind):
            _fail("INVALID_REQUEST", "wrong_type", path=f"document.{key}")
    return action, document


def _real_date(text: str) -> bool:
    """Whether YYYY-MM-DD names a day of the calendar (the date constructor decides)."""
    try:
        date(int(text[0:4]), int(text[5:7]), int(text[8:10]))
    except ValueError:
        return False
    return True


def _rows_2_and_3(document: Dict[str, Any]) -> None:
    version = "model_version"
    if version not in document:
        _fail(
            "UNSUPPORTED_MODEL_VERSION",
            "missing_model_version",
            path=f"document.{version}",
        )
    if document[version] != "1":
        _fail(
            "UNSUPPORTED_MODEL_VERSION",
            "unsupported_version",
            path=f"document.{version}",
        )
    meta = document.get("meta")
    if meta is None or set(meta) - {"title", "date", "lang"}:
        _fail("INVALID_REQUEST", "invalid_meta", path="document.meta")
    if not _text(meta.get("title"), 1, 300):
        _fail("INVALID_REQUEST", "invalid_meta", path="document.meta.title")
    text = meta.get("date")
    if not isinstance(text, str) or not DATE.fullmatch(text) or not _real_date(text):
        _fail("INVALID_REQUEST", "invalid_date", path="document.meta.date")
    if "lang" in meta and not (
        isinstance(meta["lang"], str) and LANG.fullmatch(meta["lang"])
    ):
        _fail("INVALID_REQUEST", "invalid_lang", path="document.meta.lang")
    style = document.get("style", {})
    if set(style) - {"preset"}:
        _fail("INVALID_REQUEST", "invalid_style", path="document.style")
    if style.get("preset", "report") != "report":
        _fail("INVALID_REQUEST", "invalid_style", path="document.style.preset")


def _utf8_length(text: str) -> int:
    """The UTF-8 length of a text, counted per code point without encoding it."""
    if text.isascii():
        return len(text)
    return sum(
        1 if c < "\x80" else 2 if c < "ࠀ" else 3 if c < "\U00010000" else 4
        for c in text
    )


def _decoded_length(text: str) -> int:
    """The length of the bytes a base64 text decodes to: 3 x length / 4 - padding."""
    return max(0, 3 * len(text) // 4 - (len(text) - len(text.rstrip("="))))


def _strings(value: Any) -> List[str]:
    """Every string value inside a value, in document order; keys are not strings of it."""
    found, stack = [], [value]
    while stack:
        item = stack.pop()
        if isinstance(item, str):
            found.append(item)
        elif isinstance(item, dict):
            stack.extend(reversed(list(item.values())))
        elif isinstance(item, list):
            stack.extend(reversed(item))
    return found


# Row 4 reads the model by its field types: the strings at its string fields and the
# arrays it counts. A value of another JSON type than its field takes, a value under
# a key that the model or the block's type does not have, and every value of a block
# whose type is missing or not one of the eight add nothing and fail at a later row.
TEXT_FIELDS = frozenset("type style kind text caption alt".split(" "))
OBJECT_FIELDS = {
    "runs": ("text",),
    "columns": ("header", "align"),
    "tiles": ("label", "value", "delta"),
}


def _length(value: Any) -> int:
    return len(value) if isinstance(value, str) else 0


def _field_text(key: str, value: Any) -> int:
    """The characters of one block field, read by the JSON type the model gives it."""
    if key in TEXT_FIELDS:
        return _length(value)
    items = value if isinstance(value, list) else []
    if key in OBJECT_FIELDS:
        return sum(
            _length(item.get(name))
            for item in items
            if isinstance(item, dict)
            for name in OBJECT_FIELDS[key]
        )
    if key == "items":
        return sum(_length(item) for item in items)
    if key == "rows":
        return sum(
            _length(cell) for row in items if isinstance(row, list) for cell in row
        )
    return 0


class _Totals:
    """Row 4: the running totals, each checked when the walk reaches what it bounds."""

    def __init__(self) -> None:
        self.text = self.blocks = self.figures = self.figure_bytes = 0

    def add_text(
        self, length: int, section: int = 0, block: int = 0, path: str = ""
    ) -> None:
        self.text += length
        if self.text > LIMITS["text"]:
            _fail("DOCUMENT_TOO_LARGE", "too_much_text", section, block, path)

    def add_block(self, block: Any, section: int, number: int) -> None:
        kind = block.get("type") if isinstance(block, dict) else None
        if not isinstance(kind, str) or kind not in KEYS:
            return
        if kind == "figure":
            self.figures += 1
            if self.figures > LIMITS["figures"]:
                _fail("DOCUMENT_TOO_LARGE", "too_many_figures", section, number)
        for key, value in block.items():
            if key != "type" and key not in KEYS[kind][1]:
                continue
            if key not in ("svg", "png_base64"):
                self.add_text(_field_text(key, value), section, number)
            elif isinstance(value, str):
                self.figure_bytes += (
                    _utf8_length(value) if key == "svg" else _decoded_length(value)
                )
                if self.figure_bytes > LIMITS["figure_bytes"]:
                    _fail("DOCUMENT_TOO_LARGE", "too_much_figure_data", section, number)


def _rows_4_and_5(document: Dict[str, Any]) -> None:
    sections = document.get("sections", [])
    if len(sections) > LIMITS["sections"]:
        _fail("DOCUMENT_TOO_LARGE", "too_many_sections", path="document.sections")
    totals = _Totals()
    model = [document.get(k) for k in ("model_version", "meta", "style")]
    totals.add_text(sum(len(text) for text in _strings(model)), path="document")
    for number, section in enumerate(sections, start=1):
        if not isinstance(section, dict):
            continue
        heading = section.get("heading")
        if isinstance(heading, dict):
            totals.add_text(_length(heading.get("text")), number)
        blocks = section.get("blocks")
        if not isinstance(blocks, list):
            continue
        totals.blocks += len(blocks)
        if len(blocks) > 500 or totals.blocks > LIMITS["blocks"]:
            _fail("DOCUMENT_TOO_LARGE", "too_many_blocks", number)
        for index, block in enumerate(blocks, start=1):
            totals.add_block(block, number, index)
    blocks = [s.get("blocks") if isinstance(s, dict) else None for s in sections]
    content = [isinstance(s, dict) and "heading" in s for s in sections]
    if not any(c or (isinstance(b, list) and bool(b)) for c, b in zip(content, blocks)):
        _fail("EMPTY_DOCUMENT", "no_content")


def _row_15(value: Any, section: int = 0, block: int = 0, path: str = "") -> None:
    if any(ILLEGAL.search(text) for text in _strings(value)):
        _fail("ILLEGAL_XML_CHARS", "illegal_character", section, block, path)


def _rows_6_and_7(section: Any, number: int) -> None:
    if not _keys(section, {"blocks"}, {"heading"}) or not isinstance(
        section["blocks"], list
    ):
        _fail("INVALID_REQUEST", "invalid_section", number)
    if "heading" not in section:
        return
    heading = section["heading"]
    if not _keys(heading, {"level", "text"}, set()):
        _fail("INVALID_REQUEST", "invalid_heading", number)
    level = _json_type(heading["level"])
    if level not in ("integer", "number") or not _text(heading["text"], 1, 300):
        _fail("INVALID_REQUEST", "invalid_heading", number)
    if level != "integer" or heading["level"] not in (1, 2, 3):
        _fail("HEADING_LEVEL_OUT_OF_RANGE", "level_out_of_range", number)
    _row_15(heading["text"], number)


def _run_valid(run: Any) -> bool:
    flags = (
        [run[key] for key in ("bold", "italic", "underline") if key in run]
        if isinstance(run, dict)
        else []
    )
    keys = _keys(run, {"text"}, {"bold", "italic", "underline"})
    return (
        keys
        and _text(run["text"], 0, 100000)
        and all(isinstance(flag, bool) for flag in flags)
    )


def _column_valid(column: Any) -> bool:
    keys = _keys(column, {"header"}, {"align"})
    return (
        keys
        and _text(column["header"], 0, 300)
        and column.get("align", "left") in ("left", "center", "right")
    )


def _tile_valid(tile: Any) -> bool:
    return _keys(tile, {"label", "value"}, {"delta"}) and all(
        _text(value, 1, 100) for value in tile.values()
    )


def _fields_valid(block: Dict[str, Any]) -> bool:
    """Row 9: the field rules of the block's type."""
    get = block.get
    caption = "caption" not in block or _text(block["caption"], 1, 300)
    width = get("width_pct", 100)
    data = all(
        isinstance(block[key], str) for key in ("svg", "png_base64") if key in block
    )
    rules = {
        "paragraph": lambda: _each(get("runs"), 1, 500, _run_valid),
        "list": lambda: get("style", "bullet") in ("bullet", "number")
        and _each(get("items"), 1, 1000, lambda item: _text(item, 1, 10000)),
        "table": lambda: _each(get("columns"), 1, 20, _column_valid)
        and _each(
            get("rows"),
            0,
            2000,
            lambda row: isinstance(row, list)
            and all(_text(cell, 0, 10000) for cell in row),
        )
        and caption,
        "kpi_tiles": lambda: _each(get("tiles"), 1, 50, _tile_valid),
        "figure": lambda: data
        and _json_type(width) == "integer"
        and 10 <= width <= 100
        and caption
        and ("alt" not in block or _text(block["alt"], 1, 500)),
        "callout": lambda: get("kind") in ("info", "warning")
        and _text(get("text"), 1, 10000),
        "page_break": lambda: True,
        "note": lambda: _text(get("text"), 1, 10000),
    }
    return bool(rules[block["type"]]())


def _figure_rows(block: Dict[str, Any], section: int, number: int) -> Dict[str, Any]:
    """Rows 11 to 14 on a figure; returns what the package needs of it."""
    svg, encoded, data, size = block.get("svg"), block.get("png_base64"), None, None
    if svg is None and encoded is None:
        _fail("FIGURE_MISSING_DATA", "no_figure_data", section, number)
    if svg is not None and len(svg) > 2000000:
        _fail("FIGURE_TOO_LARGE", "svg_too_large", section, number)
    if encoded is not None:
        if _decoded_length(encoded) > 5000000:
            _fail("FIGURE_TOO_LARGE", "png_too_large", section, number)
        data = container.b64decode(encoded)
        size = figures.png_size(data) if data is not None else None
        if size is not None and not (1 <= size[0] <= 20000 and 1 <= size[1] <= 20000):
            _fail("FIGURE_TOO_LARGE", "png_dimensions", section, number)
    if svg is not None:
        reason, size = figures.check_svg(svg)
        if reason is not None:
            _fail("INVALID_SVG", reason, section, number)
    if encoded is not None and data is None:
        _fail("INVALID_PNG", "base64", section, number)
    if encoded is not None and figures.png_reason(data) is not None:
        _fail("INVALID_PNG", "png_structure", section, number)
    figure = {
        "svg": svg,
        "png": figures.PLACEHOLDER_PNG if data is None else data,
        "alt": block.get("alt"),
    }
    figure["extents"] = figures.extents(block.get("width_pct", 100), size)
    return figure


def _walk(
    document: Dict[str, Any],
) -> Tuple[Dict[str, List[str]], List[Dict[str, Any]], Dict[str, int]]:
    """Rows 6 to 15 in one walk in document order; returns findings, figures and counts."""
    _row_15(document["meta"]["title"], path="document.meta.title")
    refs: Dict[str, List[str]] = {code: [] for code, _ in FINDINGS}
    found: List[Dict[str, Any]] = []
    counts = {
        "sections": len(document["sections"]),
        "blocks": 0,
        "tables": 0,
        "figures": 0,
    }
    headings: List[Tuple[int, str]] = []
    for number, section in enumerate(document["sections"], start=1):
        _rows_6_and_7(section, number)
        if "heading" in section:
            heading = (section["heading"]["level"], section["heading"]["text"])
            refs["DUPLICATE_HEADING"] += [f"s{number}"] if heading in headings else []
            headings.append(heading)
        refs["EMPTY_SECTION"] += [] if section["blocks"] else [f"s{number}"]
        for index, block in enumerate(section["blocks"], start=1):
            ref, kind = f"s{number}.b{index}", (
                block.get("type") if isinstance(block, dict) else None
            )
            if not isinstance(kind, str) or kind not in KEYS:
                _fail("UNKNOWN_BLOCK_TYPE", "unknown_type", number, index)
            if not _keys(
                block, KEYS[kind][0] | {"type"}, KEYS[kind][1]
            ) or not _fields_valid(block):
                _fail("INVALID_REQUEST", "invalid_block", number, index)
            counts["blocks"] += 1
            if kind == "table":
                counts["tables"] += 1
                for row in block["rows"]:
                    if len(row) != len(block["columns"]):
                        detail = {
                            "section": number,
                            "block": index,
                            "expected": len(block["columns"]),
                        }
                        raise _ContractError(
                            "TABLE_ROW_WIDTH_MISMATCH", dict(detail, got=len(row))
                        )
                refs["LONG_TABLE"] += [ref] if len(block["rows"]) > 50 else []
            refs["KPI_TILES_TRUNCATED"] += (
                [ref] if kind == "kpi_tiles" and len(block["tiles"]) > 6 else []
            )
            if kind == "figure":
                counts["figures"] += 1
                found.append(_figure_rows(block, number, index))
                refs["FIGURE_NO_CAPTION"] += [] if "caption" in block else [ref]
                refs["SVG_FALLBACK_PLACEHOLDER"] += (
                    [ref] if "png_base64" not in block else []
                )
            _row_15(
                [
                    value
                    for key, value in block.items()
                    if key not in ("svg", "png_base64")
                ],
                number,
                index,
            )
            _row_15(block.get("svg", ""), number, index)
    return refs, found, counts


def _list_blocks() -> Dict[str, Any]:
    blocks = []
    for kind, required, optional in BLOCKS:
        if kind == "figure":
            required, optional = ("svg | png_base64",), ("caption", "width_pct", "alt")
        blocks.append(
            {"type": kind, "required": list(required), "optional": list(optional)}
        )
    return {
        "status": "ok",
        "model_version": "1",
        "presets": ["report"],
        "blocks": blocks,
    }


def _dispatch(params: Any) -> Dict[str, Any]:
    action, document = _row_1(params)
    if document is None:
        return _list_blocks()
    _rows_2_and_3(document)
    _rows_4_and_5(document)
    refs, found, counts = _walk(document)
    checks = [
        {
            "code": code,
            "severity": severity,
            "count": len(refs[code]),
            "refs": refs[code],
        }
        for code, severity in FINDINGS
        if refs[code]
    ]
    result: Dict[str, Any] = {"status": "ok"}
    if action == "render":
        entries = render_document(document, found, PACKAGE_LIMIT)
        if entries is None or container.zip_length(entries) > PACKAGE_LIMIT:
            _fail("DOCUMENT_TOO_LARGE", "package_too_large")
        package = container.zip_package(entries)
        result.update(
            media_type=MEDIA_TYPE,
            encoding="base64",
            docx_base64=container.b64encode(package),
        )
        result.update(bytes=len(package), sha256=hashlib.sha256(package).hexdigest())
    result.update(counts=counts, checks=checks)
    result["fired_any"] = any(check["severity"] == "warning" for check in checks)
    return result


class DocxRendererSkill(BaseSkill):
    """Render a JSON document model to a Word package, returned as base64 text."""

    @property
    def manifest(self) -> Dict[str, Any]:
        return MANIFEST

    def execute(self, params: Dict[str, Any]) -> Dict[str, Any]:
        try:
            return _dispatch(params)
        except _ContractError as error:
            return {
                "status": "error",
                "error": {"code": error.code, "detail": error.detail},
            }
        except Exception as error:
            detail = {"reason": "internal_error", "exception": type(error).__name__}
            return {
                "status": "error",
                "error": {"code": "INTERNAL_ERROR", "detail": detail},
            }
