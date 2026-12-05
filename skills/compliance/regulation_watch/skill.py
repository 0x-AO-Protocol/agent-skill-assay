"""Watch regulation pages for text changes and build a calendar of effective dates.

validate checks a watchlist, an item and up to two snapshots and returns findings;
diff normalises two snapshots of one regulation to paragraphs, matches them with
the shortest edit script of up to 1,000 insertions and deletions (beyond that,
everything between the common first and last paragraphs is one hunk) and
returns the hunks with a change report that
office/docx_renderer accepts as its document; calendar returns the iCalendar text
of the effective dates and the dates ordered by days from as_of. Snapshots
arrive as text: the skill reads no file and writes none, makes no network call
and reads no clock. A contract violation returns an error envelope with a code
from the closed registry; an unexpected internal fault returns the one-code fault
registry entry INTERNAL_ERROR.
"""

import hashlib
import html
import json
import re
from datetime import date, timedelta
from typing import Any, Dict, List, Optional, Tuple

from skill_assay.core.base_skill import BaseSkill

REGISTRY_ID = "compliance/regulation_watch"
VERSION = "0.1.0"
PARAMETERS = {
    "type": "object",
    "properties": {
        "action": {
            "type": "string",
            "enum": ["validate", "diff", "calendar"],
            "description": "validate returns findings; diff compares two snapshots; "
            "calendar builds the iCalendar text.",
        },
        "as_of": {
            "type": "string",
            "description": "The reference date, YYYY-MM-DD, given by the caller.",
        },
        "watchlist": {
            "type": "array",
            "description": "validate and calendar: the watched items with their effective dates.",
        },
        "item": {
            "type": "object",
            "description": "validate and diff: one item without effective dates.",
        },
        "previous_snapshot": {
            "type": "object",
            "description": "validate and diff: the earlier snapshot.",
        },
        "current_snapshot": {
            "type": "object",
            "description": "validate and diff: the later snapshot.",
        },
        "dtstamp": {
            "type": "string",
            "description": "calendar: the DTSTAMP, YYYY-MM-DDTHH:MM:SSZ; default as_of at midnight.",
        },
    },
    "required": ["action"],
    "additionalProperties": False,
}
MANIFEST = {"name": REGISTRY_ID, "version": VERSION, "parameters": PARAMETERS}
ERROR_REGISTRY = tuple(
    "INVALID_REQUEST MISSING_AS_OF INVALID_DATE INVALID_WATCHLIST DUPLICATE_ITEM_ID "
    "SNAPSHOT_TOO_LARGE SNAPSHOT_UNREADABLE ILLEGAL_XML_CHARS".split(" ")
)
FINDINGS = (
    ("SNAPSHOT_EMPTY_AFTER_NORMALIZATION", "warning"),
    ("EFFECTIVE_DATE_PASSED", "warning"),
    ("DIFF_COARSENED", "warning"),
    ("NO_EFFECTIVE_DATES", "info"),
    ("LARGE_DIFF", "info"),
    ("DUPLICATE_ITEM_TITLE", "info"),
)
SNAPSHOTS = (("previous", "previous_snapshot"), ("current", "current_snapshot"))
INPUTS = ("watchlist", "item", "previous_snapshot", "current_snapshot")
KEYS = {
    "validate": {"action", "as_of", *INPUTS},
    "diff": {"action", "as_of", "item", "previous_snapshot", "current_snapshot"},
    "calendar": {"action", "as_of", "watchlist", "dtstamp"},
}
REQUIRED = {"validate": (), "diff": INPUTS[1:], "calendar": ("watchlist",)}
DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", re.ASCII)
STAMP = re.compile(
    r"([0-9]{4}-[0-9]{2}-[0-9]{2})T([0-9]{2}):([0-9]{2}):([0-9]{2})Z", re.ASCII
)
ITEM_ID = re.compile(r"[a-z0-9][a-z0-9_.-]{0,63}", re.ASCII)
CONTROL = re.compile("[\x00-\x1f\x7f]", re.ASCII)
UNREADABLE = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f]", re.ASCII)
SURROGATE = re.compile("[\ud800-\udfff]", re.ASCII)
ILLEGAL = re.compile("[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]", re.ASCII)
BLANK = re.compile("[ \t\f\v\u00a0]*", re.ASCII)
WHITESPACE = re.compile("[ \t\n\f\v\r\u00a0]+", re.ASCII)
TAG_NAME = re.compile(r"[A-Za-z][A-Za-z0-9]*", re.ASCII)
DECIMAL_REFERENCE = re.compile(r"&#([0-9]+)", re.ASCII)
LOWER = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz")
BLOCK_TAGS = frozenset(
    "address article aside blockquote br caption dd details dialog div dl dt fieldset figcaption "
    "figure footer form h1 h2 h3 h4 h5 h6 header hr legend li main nav ol p pre section summary "
    "table tbody td tfoot th thead tr ul".split(" ")
)
REGION_TAGS = frozenset("head script style noscript template".split(" "))
EDIT_LIMIT, CELL, ROWS, HUNKS_PER_SECTION = 1000, 10000, 2000, 100
NOTES = {
    "SNAPSHOT_EMPTY_AFTER_NORMALIZATION": "One snapshot has no text after normalization.",
    "DIFF_COARSENED": "The change exceeds the exact edit limit and is shown as one block.",
}
CLOSING = (
    "This report lists text changes between two saved snapshots. "
    "It does not interpret them or assess whether they apply."
)
CALENDAR_HEAD = (
    "BEGIN:VCALENDAR",
    "VERSION:2.0",
    "PRODID:-//AO//compliance regulation_watch//EN",
)
CALENDAR_HEAD += ("CALSCALE:GREGORIAN", "METHOD:PUBLISH")


class _ContractError(Exception):
    """Internal signal carrying a closed-registry code and a detail object."""

    def __init__(self, code: str, detail: Dict[str, Any]):
        super().__init__(code)
        self.code = code
        self.detail = detail


def _fail(code: str, reason: str, path: str = "", snapshot: str = "") -> None:
    detail = {"reason": reason}
    if path:
        detail["path"] = path
    if snapshot:
        detail["snapshot"] = snapshot
    raise _ContractError(code, detail)


def _parse_date(text: str) -> Optional[date]:
    """A YYYY-MM-DD text as a date, or None when it names no day of the calendar."""
    if not DATE.fullmatch(text):
        return None
    try:
        return date(int(text[0:4]), int(text[5:7]), int(text[8:10]))
    except ValueError:
        return None


# --- Rows 1 to 6: the request, as_of, the watchlist ------------------------


def _strings(value: Dict[str, Any], keys: Tuple[str, ...], path: str) -> None:
    for key in keys:
        if key in value and not isinstance(value[key], str):
            _fail("INVALID_REQUEST", "wrong_type", f"{path}.{key}")


def _item_types(item: Any, path: str) -> None:
    if not isinstance(item, dict):
        _fail("INVALID_REQUEST", "wrong_type", path)
    _strings(item, ("id", "title", "jurisdiction"), path)
    if "effective_dates" not in item:
        return
    if not isinstance(item["effective_dates"], list):
        _fail("INVALID_REQUEST", "wrong_type", f"{path}.effective_dates")
    for index, entry in enumerate(item["effective_dates"]):
        where = f"{path}.effective_dates[{index}]"
        if not isinstance(entry, dict):
            _fail("INVALID_REQUEST", "wrong_type", where)
        _strings(entry, ("date", "label"), where)


def _snapshot_shape(snapshot: Any, path: str) -> None:
    if not isinstance(snapshot, dict):
        _fail("INVALID_REQUEST", "wrong_type", path)
    _strings(snapshot, ("text", "media_type", "label"), path)
    if not {"text", "media_type"} <= set(snapshot) <= {"text", "media_type", "label"}:
        _fail("INVALID_REQUEST", "invalid_snapshot", path)
    label = snapshot.get("label", "x")
    if not 1 <= len(label) <= 100 or CONTROL.search(label):
        _fail("INVALID_REQUEST", "invalid_label", f"{path}.label")


def _row_1(params: Any) -> str:
    if not isinstance(params, dict):
        _fail("INVALID_REQUEST", "not_an_object")
    action = params.get("action")
    if "action" in params and not isinstance(action, str):
        _fail("INVALID_REQUEST", "wrong_type", "action")
    if action not in KEYS:
        _fail("INVALID_REQUEST", "unknown_action", "action")
    if set(params) - KEYS[action]:
        _fail("INVALID_REQUEST", "unknown_key")
    for field in REQUIRED[action]:
        if field not in params:
            _fail("INVALID_REQUEST", "missing_field", field)
    if params.get("as_of") is not None and not isinstance(params["as_of"], str):
        _fail("INVALID_REQUEST", "wrong_type", "as_of")
    if "dtstamp" in params and not isinstance(params["dtstamp"], str):
        _fail("INVALID_REQUEST", "wrong_type", "dtstamp")
    if "watchlist" in params:
        if not isinstance(params["watchlist"], list):
            _fail("INVALID_REQUEST", "wrong_type", "watchlist")
        for index, item in enumerate(params["watchlist"]):
            _item_types(item, f"watchlist[{index}]")
    if "item" in params:
        _item_types(params["item"], "item")
    for _, key in SNAPSHOTS:
        if key in params:
            _snapshot_shape(params[key], key)
    if action == "validate" and not any(key in params for key in INPUTS):
        _fail("INVALID_REQUEST", "no_input")
    return action


def _rows_2_and_3(params: Dict[str, Any]) -> Tuple[date, str]:
    if params.get("as_of") is None:
        _fail("MISSING_AS_OF", "missing", "as_of")
    as_of = _parse_date(params["as_of"])
    if as_of is None:
        _fail("INVALID_DATE", "invalid_date", "as_of")
    stamp = as_of.isoformat().replace("-", "") + "T000000Z"
    if "dtstamp" in params:
        match = STAMP.fullmatch(params["dtstamp"])
        day = _parse_date(match.group(1)) if match else None
        if (
            day is None
            or int(match.group(2)) > 23
            or int(match.group(3)) > 59
            or int(match.group(4)) > 59
        ):
            _fail("INVALID_DATE", "invalid_dtstamp", "dtstamp")
        stamp = (
            day.isoformat().replace("-", "") + "T" + "".join(match.groups()[1:]) + "Z"
        )
    return as_of, stamp


def _text_rule(value: str, low: int, high: int, path: str, reason: str) -> None:
    if not low <= len(value) <= high:
        _fail("INVALID_WATCHLIST", reason, path)
    if CONTROL.search(value):
        _fail("INVALID_WATCHLIST", "control_character", path)


def _item_rules(item: Dict[str, Any], path: str, watched: bool) -> None:
    keys = {"id", "title", "jurisdiction"} | ({"effective_dates"} if watched else set())
    if not watched and "effective_dates" in item:
        _fail(
            "INVALID_WATCHLIST",
            "effective_dates_not_allowed",
            f"{path}.effective_dates",
        )
    if not keys <= set(item):
        _fail("INVALID_WATCHLIST", "missing_key", path)
    if set(item) - keys:
        _fail("INVALID_WATCHLIST", "unknown_key", path)
    if not ITEM_ID.fullmatch(item["id"]):
        _fail("INVALID_WATCHLIST", "invalid_id", f"{path}.id")
    title = item["title"]
    if not 1 <= len(title.strip(" ")) <= 200:
        _fail("INVALID_WATCHLIST", "title_length", f"{path}.title")
    _text_rule(title, 0, len(title), f"{path}.title", "title_length")
    _text_rule(
        item["jurisdiction"], 1, 100, f"{path}.jurisdiction", "jurisdiction_length"
    )
    if not watched:
        return
    entries = item["effective_dates"]
    if len(entries) > 50:
        _fail("INVALID_WATCHLIST", "date_count", f"{path}.effective_dates")
    for index, entry in enumerate(entries):
        where = f"{path}.effective_dates[{index}]"
        if not {"date", "label"} <= set(entry):
            _fail("INVALID_WATCHLIST", "missing_key", where)
        if set(entry) - {"date", "label"}:
            _fail("INVALID_WATCHLIST", "unknown_key", where)
        _text_rule(entry["label"], 1, 200, f"{where}.label", "label_length")


def _rows_4_to_6(params: Dict[str, Any]) -> None:
    watchlist = params.get("watchlist")
    if watchlist is not None and not 1 <= len(watchlist) <= 500:
        _fail("INVALID_WATCHLIST", "item_count", "watchlist")
    for index, item in enumerate(watchlist or []):
        _item_rules(item, f"watchlist[{index}]", True)
    if "item" in params:
        _item_rules(params["item"], "item", False)
    ids: List[str] = []
    for index, item in enumerate(watchlist or []):
        if item["id"] in ids:
            _fail("DUPLICATE_ITEM_ID", "duplicate_id", f"watchlist[{index}].id")
        ids.append(item["id"])
    for index, item in enumerate(watchlist or []):
        seen: List[Tuple[str, str]] = []
        for number, entry in enumerate(item["effective_dates"]):
            where = f"watchlist[{index}].effective_dates[{number}]"
            if _parse_date(entry["date"]) is None:
                _fail("INVALID_DATE", "invalid_date", f"{where}.date")
            if (entry["date"], entry["label"]) in seen:
                _fail("INVALID_WATCHLIST", "duplicate_date_label", where)
            seen.append((entry["date"], entry["label"]))


# --- Normalisation ---------------------------------------------------------


def _tag_end(text: str, position: int) -> int:
    """The end of a tag: the first > outside a quoted value, or the end of the text.

    One cursor moves left to right: an = is looked for only before the next >, and
    that > is looked for again only once a quoted value has run past it.
    """
    close = text.find(">", position)
    while close >= 0:
        equals = text.find("=", position, close)
        if equals < 0:
            return close + 1
        position = equals + 1
        while text[position] in "\t\n\x0c\r ":
            position += 1
        if text[position] in "\"'":
            end = text.find(text[position], position + 1)
            if end < 0:
                return len(text)
            position = end + 1
            if position > close:
                close = text.find(">", position)
    return len(text)


def _tag(text: str, position: int) -> Optional[Tuple[int, str, bool]]:
    """A tag at position: (end, name folded to lower case, is an end tag), or None."""
    closing = text.startswith("</", position)
    start = position + (2 if closing else 1)
    if not closing and not TAG_NAME.match(text, start):
        return None
    match = TAG_NAME.match(text, start)
    name = match.group().translate(LOWER) if match else ""
    return _tag_end(text, match.end() if match else start), name, closing


def _region_end(text: str, position: int, name: str) -> int:
    """The end of the first end tag of the given name after position."""
    while True:
        found = text.find("</", position)
        if found < 0:
            return len(text)
        match = TAG_NAME.match(text, found + 2)
        if match and match.group().translate(LOWER) == name:
            return _tag_end(text, match.end())
        position = found + 2


def _html_paragraphs(text: str) -> List[str]:
    """Steps 3 to 5: one left-to-right scan of removed regions, tags and text; references decoded."""
    paragraphs: List[str] = []
    current: List[str] = []
    position = 0
    while position < len(text):
        found = text.find("<", position)
        if found < 0:
            current.append(text[position:])
            break
        current.append(text[position:found])
        position = found
        if text.startswith("<!--", position):
            end = text.find("-->", position + 4)
            position = len(text) if end < 0 else end + 3
            continue
        if text[position : position + 9].translate(
            LOWER
        ) == "<!doctype" or text.startswith("<?", position):
            end = text.find(">", position + 2)
            position = len(text) if end < 0 else end + 1
            continue
        tag = _tag(text, position)
        if tag is None:
            current.append("<")
            position += 1
            continue
        end, name, closing = tag
        if not closing and name in REGION_TAGS:
            end = _region_end(text, end, name)
        elif name in BLOCK_TAGS:
            paragraphs.append("".join(current))
            current = []
        position = end
    paragraphs.append("".join(current))
    return [
        html.unescape(DECIMAL_REFERENCE.sub(_significant, paragraph))
        for paragraph in paragraphs
    ]


def _significant(match: Any) -> str:
    """A decimal reference without leading zeros, cut to its first 8 digits.

    A value of 8 or more digits is above U+10FFFF, as its first 8 digits are, so
    html.unescape gives U+FFFD for both; every other value is kept. html.unescape
    then decodes it as it does without the interpreter's limit on integer digits.
    """
    return "&#" + (match.group(1).lstrip("0") or "0")[:8]


def _plain_paragraphs(text: str) -> List[str]:
    """Step 2: runs of lines separated by lines of only spaces, tabs, form feeds, vertical tabs and U+00A0."""
    paragraphs, current = [], []
    for line in text.split("\n"):
        if BLANK.fullmatch(line):
            if current:
                paragraphs.append("\n".join(current))
            current = []
        else:
            current.append(line)
    if current:
        paragraphs.append("\n".join(current))
    return paragraphs


def _decoded(text: str, media_type: str) -> List[str]:
    """Steps 1 to 5: line ends folded, paragraphs split, references decoded."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return (
        _html_paragraphs(text) if media_type == "text/html" else _plain_paragraphs(text)
    )


def _finished(paragraphs: List[str]) -> List[str]:
    """Steps 7 and 8: whitespace collapsed to one space and trimmed; empty paragraphs dropped."""
    collapsed = [WHITESPACE.sub(" ", paragraph).strip(" ") for paragraph in paragraphs]
    return [paragraph for paragraph in collapsed if paragraph]


def normalize_paragraphs(text: str, media_type: str) -> List[str]:
    """The paragraphs of a snapshot text after the normalisation rules."""
    return _finished(_decoded(text, media_type))


# --- Rows 7 to 10: snapshots and characters --------------------------------


def _rows_7_to_10(params: Dict[str, Any]) -> Dict[str, List[str]]:
    present = [(name, params[key]) for name, key in SNAPSHOTS if key in params]
    for name, snapshot in present:
        if len(snapshot["text"]) > 2000000:
            _fail("SNAPSHOT_TOO_LARGE", "too_long", snapshot=name)
    for name, snapshot in present:
        if snapshot["media_type"] not in ("text/html", "text/plain"):
            _fail("SNAPSHOT_UNREADABLE", "unsupported_media_type", snapshot=name)
        if UNREADABLE.search(snapshot["text"]):
            _fail("SNAPSHOT_UNREADABLE", "control_characters", snapshot=name)
    texts: List[Tuple[str, str]] = []
    for index, item in enumerate(params.get("watchlist", [])):
        path = f"watchlist[{index}]"
        texts += [
            (f"{path}.{key}", item[key]) for key in ("id", "title", "jurisdiction")
        ]
        for number, entry in enumerate(item["effective_dates"]):
            texts += [
                (f"{path}.effective_dates[{number}].{key}", entry[key])
                for key in ("date", "label")
            ]
    if "item" in params:
        texts += [
            (f"item.{key}", params["item"][key])
            for key in ("id", "title", "jurisdiction")
        ]
    texts += [
        (f"{key}.label", params[key]["label"])
        for _, key in SNAPSHOTS
        if "label" in params.get(key, {})
    ]
    for path, text in texts:
        if ILLEGAL.search(text):
            _fail("ILLEGAL_XML_CHARS", "illegal_character", path)
    paragraphs: Dict[str, List[str]] = {}
    for name, snapshot in present:
        if SURROGATE.search(snapshot["text"]):
            _fail("ILLEGAL_XML_CHARS", "illegal_character", snapshot=name)
        decoded = _decoded(snapshot["text"], snapshot["media_type"])
        if any(ILLEGAL.search(paragraph) for paragraph in decoded):
            _fail("ILLEGAL_XML_CHARS", "illegal_character", snapshot=name)
        paragraphs[name] = _finished(decoded)
    for name, _ in present:
        if len(paragraphs[name]) > 5000:
            _fail("SNAPSHOT_TOO_LARGE", "too_many_paragraphs", snapshot=name)
    return paragraphs


# --- The diff --------------------------------------------------------------


def _down(k: int, d: int, v: Dict[int, int]) -> bool:
    """Move down (an insertion) when k = -d, or when k != d and V[k-1] < V[k+1]."""
    return k == -d or (k != d and v[k - 1] < v[k + 1])


def _myers(a: List[str], b: List[str]) -> Optional[List[str]]:
    """The edit script of Myers' greedy forward pass, or None past the edit limit."""
    n, m = len(a), len(b)
    v, trace = {1: 0}, []
    for d in range(EDIT_LIMIT + 1):
        current: Dict[int, int] = {}
        for k in range(-d, d + 1, 2):
            x = v[k + 1] if _down(k, d, v) else v[k - 1] + 1
            y = x - k
            while x < n and y < m and a[x] == b[y]:
                x, y = x + 1, y + 1
            current[k] = x
            if x >= n and y >= m:
                return _backtrack(trace + [current], n, m)
        trace.append(current)
        v = current
    return None


def _backtrack(trace: List[Dict[int, int]], x: int, y: int) -> List[str]:
    script: List[str] = []
    for d in range(len(trace) - 1, 0, -1):
        k, v = x - y, trace[d - 1]
        down = _down(k, d, v)
        previous_k = k + 1 if down else k - 1
        previous_x = v[previous_k]
        start = previous_x if down else previous_x + 1
        script += ["="] * (x - start) + ["+" if down else "-"]
        x, y = previous_x, previous_x - previous_k
    return (script + ["="] * x)[::-1]


def _hunks(
    previous: List[str], current: List[str]
) -> Tuple[List[Dict[str, Any]], int, bool]:
    """Hunks in edit-script order, the number of unchanged paragraphs, and the coarse flag."""
    n, m, head, tail = len(previous), len(current), 0, 0
    while head < min(n, m) and previous[head] == current[head]:
        head += 1
    while tail < min(n, m) - head and previous[n - 1 - tail] == current[m - 1 - tail]:
        tail += 1
    a, b = previous[head : n - tail], current[head : m - tail]
    script = _myers(a, b)
    coarse = script is None
    if script is None:
        script = ["-"] * len(a) + ["+"] * len(b)
    hunks: List[Dict[str, Any]] = []
    i = j = 0
    run: Optional[Dict[str, Any]] = None
    for op in ["="] * head + script + ["="] * tail + ["end"]:
        if op in ("=", "end") and run is not None:
            before, after = run["before"], run["after"]
            kind = "replaced" if before and after else "removed" if before else "added"
            hunks.append(
                {
                    "number": len(hunks) + 1,
                    "kind": kind,
                    "previous_start": run["i"] + bool(before),
                }
            )
            hunks[-1].update(
                previous_count=len(before), current_start=run["j"] + bool(after)
            )
            hunks[-1].update(current_count=len(after), before=before, after=after)
            run = None
        if op == "=":
            i, j = i + 1, j + 1
        elif op != "end":
            run = run or {"i": i, "j": j, "before": [], "after": []}
            if op == "-":
                run["before"].append(previous[i])
                i += 1
            else:
                run["after"].append(current[j])
                j += 1
    unchanged = head + tail + script.count("=")
    return hunks, unchanged, coarse


# --- The change report -----------------------------------------------------


def _pieces(paragraph: str) -> List[str]:
    return [paragraph[start : start + CELL] for start in range(0, len(paragraph), CELL)]


def _header(side: str, start: int, count: int) -> str:
    if count == 0:
        return f"{side} (none)"
    if count == 1:
        return f"{side} (paragraph {start})"
    return f"{side} (paragraphs {start}\u2013{start + count - 1})"


def _hunk_tables(hunk: Dict[str, Any], total: int) -> List[Dict[str, Any]]:
    before, after, rows = hunk["before"], hunk["after"], []
    for pair in range(max(len(before), len(after))):
        left = _pieces(before[pair]) if pair < len(before) else [""]
        right = _pieces(after[pair]) if pair < len(after) else [""]
        for row in range(max(len(left), len(right))):
            rows.append(
                [
                    left[row] if row < len(left) else "",
                    right[row] if row < len(right) else "",
                ]
            )
    headers = [_header("Before", hunk["previous_start"], hunk["previous_count"])]
    headers.append(_header("After", hunk["current_start"], hunk["current_count"]))
    chunks = [rows[start : start + ROWS] for start in range(0, len(rows), ROWS)]
    tables = []
    for part, chunk in enumerate(chunks, start=1):
        caption = f"Change {hunk['number']} of {total}: {hunk['kind']}"
        caption += f", part {part} of {len(chunks)}" if len(chunks) > 1 else ""
        columns = [{"header": header} for header in headers]
        tables.append(
            {"type": "table", "columns": columns, "rows": chunk, "caption": caption}
        )
    return tables


def build_report(
    params: Dict[str, Any], diff: Dict[str, Any], warnings: List[str]
) -> Dict[str, Any]:
    """The change report: a document of office/docx_renderer's model, version 1."""
    item, counts, hunks = params["item"], diff["counts"], diff["hunks"]
    title = item["title"].strip(" ")
    labels = [params[key].get("label", name) for name, key in SNAPSHOTS]
    runs = [{"text": "Item: "}, {"text": title, "bold": True}]
    runs.append({"text": f" ({item['id']}, {item['jurisdiction']})."})
    tiles = [
        (label, counts[key])
        for label, key in (("Paragraphs", "paragraphs"), ("Added", "added"))
    ]
    tiles += [
        (label, counts[key])
        for label, key in (("Removed", "removed"), ("Replaced", "replaced"))
    ]
    summary = [{"type": "paragraph", "runs": runs}]
    summary.append(
        {
            "type": "paragraph",
            "runs": [{"text": f"Compared {labels[0]} with {labels[1]}."}],
        }
    )
    summary.append(
        {
            "type": "kpi_tiles",
            "tiles": [{"label": label, "value": f"{value}"} for label, value in tiles],
        }
    )
    if not diff["changed"]:
        summary.append(
            {
                "type": "callout",
                "kind": "info",
                "text": "No change in the normalized text.",
            }
        )
    sections = [{"heading": {"level": 1, "text": "Summary"}, "blocks": summary}]
    groups = [
        hunks[start : start + HUNKS_PER_SECTION]
        for start in range(0, len(hunks), HUNKS_PER_SECTION)
    ]
    for part, group in enumerate(groups if diff["changed"] else [], start=1):
        heading = (
            "Changes" if len(groups) == 1 else f"Changes (part {part} of {len(groups)})"
        )
        blocks = [table for hunk in group for table in _hunk_tables(hunk, len(hunks))]
        sections.append({"heading": {"level": 1, "text": heading}, "blocks": blocks})
    notes = [
        {"type": "callout", "kind": "warning", "text": NOTES[code]} for code in warnings
    ]
    notes.append({"type": "note", "text": CLOSING})
    sections.append({"heading": {"level": 1, "text": "Notes"}, "blocks": notes})
    meta = {
        "title": f"Regulation change report: {title}",
        "date": params["as_of"],
        "lang": "en",
    }
    return {
        "model_version": "1",
        "meta": meta,
        "style": {"preset": "report"},
        "sections": sections,
    }


# --- The iCalendar text ----------------------------------------------------


def ics_escape(text: str) -> str:
    """TEXT value escaping: backslash, semicolon, comma and line feed."""
    return (
        text.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\n", "\\n")
    )


def _fold(line: str) -> str:
    """Greedy folding: 75 octets on the first line, a space and 74 octets on each next one."""
    lines, current, used, limit = [], [], 0, 75
    for char in line:
        size = len(char.encode("utf-8"))
        if used + size > limit:
            lines.append("".join(current))
            current, used, limit = [], 0, 74
        current.append(char)
        used += size
    lines.append("".join(current))
    return "\r\n ".join(lines)


def _calendar(params: Dict[str, Any], as_of: date, stamp: str) -> Dict[str, Any]:
    events = []
    for item in params["watchlist"]:
        for entry in item["effective_dates"]:
            events.append(
                (_parse_date(entry["date"]), item["id"], entry["label"], item)
            )
    events.sort(key=lambda event: (event[0], event[1], event[2]))
    lines = list(CALENDAR_HEAD)
    for day, item_id, label, item in events:
        uid = hashlib.sha256(
            f"{item_id}\n{day.isoformat()}\n{label}".encode("utf-8")
        ).hexdigest()[:32]
        description = f"Item {item_id}, jurisdiction {item['jurisdiction']}. Effective date as entered by the operator."
        lines += ["BEGIN:VEVENT", f"UID:{uid}@regulation-watch", f"DTSTAMP:{stamp}"]
        lines.append(f"DTSTART;VALUE=DATE:{day.isoformat().replace('-', '')}")
        lines.append(
            f"DTEND;VALUE=DATE:{(day + timedelta(days=1)).isoformat().replace('-', '')}"
        )
        lines.append("SUMMARY:" + ics_escape(f"{item['title'].strip(' ')}: {label}"))
        lines += [
            "DESCRIPTION:" + ics_escape(description),
            "TRANSP:TRANSPARENT",
            "END:VEVENT",
        ]
    lines.append("END:VCALENDAR")
    text = "".join(_fold(line) + "\r\n" for line in lines)
    dated = [
        {
            "id": e[1],
            "date": e[0].isoformat(),
            "days_until": (e[0] - as_of).days,
            "label": e[2],
        }
        for e in events
    ]
    upcoming = [entry for entry in dated if entry["days_until"] >= 0]
    past_due = [entry for entry in dated if entry["days_until"] < 0]
    data = text.encode("utf-8")
    counts = {"items": len(params["watchlist"]), "effective_dates": len(events)}
    counts.update(upcoming=len(upcoming), past_due=len(past_due))
    result = {"ics": text, "media_type": "text/calendar", "bytes": len(data)}
    result.update(
        sha256=hashlib.sha256(data).hexdigest(),
        upcoming=upcoming,
        past_due=past_due,
        counts=counts,
    )
    return result


# --- Findings and actions --------------------------------------------------


def _watch_findings(
    watchlist: List[Dict[str, Any]], as_of: date
) -> Dict[str, List[str]]:
    refs: Dict[str, List[str]] = {
        "EFFECTIVE_DATE_PASSED": [],
        "NO_EFFECTIVE_DATES": [],
        "DUPLICATE_ITEM_TITLE": [],
    }
    titles: List[str] = []
    for item in watchlist:
        dates = [_parse_date(entry["date"]) for entry in item["effective_dates"]]
        refs["EFFECTIVE_DATE_PASSED"] += (
            [item["id"]] if any(day < as_of for day in dates) else []
        )
        refs["NO_EFFECTIVE_DATES"] += [] if dates else [item["id"]]
        title = item["title"].strip(" ")
        refs["DUPLICATE_ITEM_TITLE"] += [item["id"]] if title in titles else []
        titles.append(title)
    return refs


def _checks(refs: Dict[str, List[str]]) -> List[Dict[str, Any]]:
    checks = []
    for code, severity in FINDINGS:
        found = sorted(refs.get(code, []))
        if found:
            checks.append(
                {"code": code, "severity": severity, "count": len(found), "refs": found}
            )
    return checks


def _diff(params: Dict[str, Any], paragraphs: Dict[str, List[str]]) -> Dict[str, Any]:
    previous, current = paragraphs["previous"], paragraphs["current"]
    hunks, unchanged, coarse = _hunks(previous, current)
    counts = {"paragraphs": len(current), "previous_paragraphs": len(previous)}
    counts.update(unchanged_paragraphs=unchanged)
    counts.update(
        {
            kind: sum(1 for h in hunks if h["kind"] == kind)
            for kind in ("added", "removed", "replaced")
        }
    )
    refs = {
        "SNAPSHOT_EMPTY_AFTER_NORMALIZATION": [
            name for name in paragraphs if not paragraphs[name]
        ]
    }
    refs["DIFF_COARSENED"] = ["1"] if coarse else []
    large = 2 * unchanged < max(len(previous), len(current))
    refs["LARGE_DIFF"] = [f"{hunk['number']}" for hunk in hunks] if large else []
    checks = _checks(refs)
    warnings = [check["code"] for check in checks if check["severity"] == "warning"]
    hashes = {}
    for name, key in SNAPSHOTS:
        hashes[f"{name}_hash"] = hashlib.sha256(
            params[key]["text"].encode("utf-8")
        ).hexdigest()
        normalized = "\n\n".join(paragraphs[name]).encode("utf-8")
        hashes[f"{name}_normalized_hash"] = hashlib.sha256(normalized).hexdigest()
    result = {
        "item": params["item"],
        "changed": previous != current,
        **hashes,
        "hunks": hunks,
        "counts": counts,
    }
    report = build_report(params, result, warnings)
    data = json.dumps(
        report, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    result.update(
        report=report,
        report_bytes=len(data),
        report_sha256=hashlib.sha256(data).hexdigest(),
    )
    result.update(checks=checks, fired_any=result["changed"] or bool(warnings))
    return result


def _dispatch(params: Any) -> Dict[str, Any]:
    action = _row_1(params)
    as_of, stamp = _rows_2_and_3(params)
    _rows_4_to_6(params)
    paragraphs = _rows_7_to_10(params)
    if action == "diff":
        return dict({"status": "ok"}, **_diff(params, paragraphs))
    refs = _watch_findings(params.get("watchlist", []), as_of)
    refs["SNAPSHOT_EMPTY_AFTER_NORMALIZATION"] = [
        name for name in paragraphs if not paragraphs[name]
    ]
    if action == "validate":
        watchlist = params.get("watchlist")
        dates = (
            None
            if watchlist is None
            else sum(len(item["effective_dates"]) for item in watchlist)
        )
        counts = {
            "items": None if watchlist is None else len(watchlist),
            "effective_dates": dates,
        }
        counts.update(
            {
                key: len(paragraphs[name]) if name in paragraphs else None
                for name, key in (
                    ("previous", "previous_paragraphs"),
                    ("current", "paragraphs"),
                )
            }
        )
        checks = _checks(refs)
        return {
            "status": "ok",
            "checks": checks,
            "counts": counts,
            "fired_any": any(c["severity"] == "warning" for c in checks),
        }
    result = _calendar(params, as_of, stamp)
    checks = _checks(refs)
    fired = bool(result["upcoming"]) or any(c["severity"] == "warning" for c in checks)
    return dict({"status": "ok"}, **result, checks=checks, fired_any=fired)


class RegulationWatchSkill(BaseSkill):
    """Watch regulation pages for text changes and build a calendar of effective dates."""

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
