"""Render a typed diagram specification to SVG text.

Two actions share one specification (version "1") of one of four kinds:
flywheel, process_flow, causal_loop and stakeholder_map.

  validate - runs every check of render and returns the canvas size, the counts
             and the findings.
  render   - also lays the diagram out by the fixed rules of its kind and returns
             the SVG text with its SHA-256 and its length in bytes.

Coordinates are computed in decimal arithmetic under one private context and
written with two decimals; labels wrap by a fixed character-unit rule. The skill
reads no file and writes none, makes no network call and reads no clock. A
contract violation returns an error envelope with a code from the closed
registry below; an unexpected internal fault returns the one-code fault
registry entry INTERNAL_ERROR.
"""

import hashlib
import re
from typing import Any, Dict, List, Optional, Tuple

from skill_assay.core.base_skill import BaseSkill

# The framework's loader runs skill.py as a module of its own, so the bundle's
# other modules are imported by their full name.
from skills.creative.diagram_renderer.layout import plan_layout, too_small
from skills.creative.diagram_renderer.svg import render_svg

REGISTRY_ID = "creative/diagram_renderer"
VERSION = "0.1.0"
PARAMETERS = {
    "type": "object",
    "properties": {
        "action": {
            "type": "string",
            "enum": ["validate", "render"],
            "description": "validate runs every check and returns the findings; render also returns the SVG text.",
        },
        "diagram": {
            "type": "object",
            "description": "The diagram specification, version 1: spec_version, kind, "
            "nodes, the optional title and size, and edges and slots under the "
            "kind's rules (see the instructions).",
        },
    },
    "required": ["action"],
    "additionalProperties": False,
}
MANIFEST = {"name": REGISTRY_ID, "version": VERSION, "parameters": PARAMETERS}

INVALID_REQUEST = "INVALID_REQUEST"
UNSUPPORTED_SPEC_VERSION = "UNSUPPORTED_SPEC_VERSION"
UNKNOWN_KIND = "UNKNOWN_KIND"
MISSING_SLOT = "MISSING_SLOT"
TOO_FEW_NODES = "TOO_FEW_NODES"
TOO_MANY_NODES = "TOO_MANY_NODES"
DUPLICATE_NODE_ID = "DUPLICATE_NODE_ID"
UNKNOWN_NODE_REF = "UNKNOWN_NODE_REF"
INVALID_SIGN = "INVALID_SIGN"
INVALID_SIZE = "INVALID_SIZE"
ILLEGAL_XML_CHARS = "ILLEGAL_XML_CHARS"
INTERNAL_ERROR = "INTERNAL_ERROR"
ERROR_REGISTRY = (
    INVALID_REQUEST,
    UNSUPPORTED_SPEC_VERSION,
    UNKNOWN_KIND,
    MISSING_SLOT,
    TOO_FEW_NODES,
    TOO_MANY_NODES,
    DUPLICATE_NODE_ID,
    UNKNOWN_NODE_REF,
    INVALID_SIGN,
    INVALID_SIZE,
    ILLEGAL_XML_CHARS,
)
FINDINGS = (
    ("LABEL_TRUNCATED", "warning"),
    ("EMPTY_GROUP", "warning"),
    ("LOOP_NOT_CLOSED", "warning"),
    ("LABEL_WRAPPED", "info"),
    ("UNLABELED_EDGE", "info"),
)
KINDS = {
    "flywheel": {"nodes": (3, 8), "edges": (1, 16), "slots": ("center_label",)},
    "process_flow": {"nodes": (2, 8), "edges": (0, 7), "slots": ()},
    "causal_loop": {"nodes": (3, 8), "edges": (1, 24), "slots": ("loops",)},
    "stakeholder_map": {
        "nodes": (1, 24),
        "edges": (0, 0),
        "slots": ("center_label", "rings", "ring_labels"),
    },
}
REQUIRED_SLOTS = {
    "flywheel": ("center_label",),
    "stakeholder_map": ("center_label", "rings", "ring_labels"),
}
ALL_SLOTS = ("center_label", "loops", "rings", "ring_labels")
DIAGRAM_FIELDS = {
    "spec_version": "string",
    "kind": "string",
    "title": "string",
    "size": "object",
}
DIAGRAM_FIELDS.update(nodes="array", edges="array", slots="object")
SIZE_FIELDS = {"width": "number", "height": "number"}
NODE_FIELDS = {"id": "string", "label": "string", "group": "string"}
EDGE_FIELDS = {"from": "string", "to": "string", "sign": "string", "label": "string"}
SLOT_FIELDS = {
    "center_label": "string",
    "loops": "array",
    "rings": "number",
    "ring_labels": "array",
}
LOOP_FIELDS = {"id": "string", "polarity": "string", "node_ids": "array"}
NODE_ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}", re.ASCII)
LOOP_ID = re.compile(r"[A-Za-z0-9]{1,8}", re.ASCII)


class _ContractError(Exception):
    """Internal signal carrying a closed-registry code and a detail object."""

    def __init__(self, code: str, detail: Dict[str, Any]):
        super().__init__(code)
        self.code = code
        self.detail = detail


def _fail(code: str, reason: str, path: Optional[str] = None) -> None:
    detail = {"reason": reason}
    if path is not None:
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


def _typed(value: Any, expected: str) -> bool:
    found = _json_type(value)
    return found == expected or (expected == "number" and found == "integer")


def _shape(value: Any, fields: Dict[str, str], path: str) -> None:
    """Row 1 on one object: an unknown key, then the JSON type of each known field."""
    if not isinstance(value, dict):
        _fail(INVALID_REQUEST, "wrong_type", path)
    if set(value) - set(fields):
        _fail(INVALID_REQUEST, "unknown_key", path)
    for key, expected in fields.items():
        if key in value and not _typed(value[key], expected):
            _fail(INVALID_REQUEST, "wrong_type", f"{path}.{key}")


def _strings(values: List[Any], path: str) -> None:
    for index, value in enumerate(values):
        if not isinstance(value, str):
            _fail(INVALID_REQUEST, "wrong_type", f"{path}[{index}]")


def _row_1(params: Any) -> Tuple[str, Dict[str, Any]]:
    """One pass over the whole request: types and unknown keys at any depth."""
    if not isinstance(params, dict):
        _fail(INVALID_REQUEST, "not_an_object")
    if set(params) - {"action", "diagram"}:
        _fail(INVALID_REQUEST, "unknown_key")
    action = params.get("action")
    if "action" in params and not isinstance(action, str):
        _fail(INVALID_REQUEST, "wrong_type", "action")
    if action not in ("validate", "render"):
        _fail(INVALID_REQUEST, "unknown_action", "action")
    if "diagram" not in params:
        _fail(INVALID_REQUEST, "missing_diagram", "diagram")
    diagram = params["diagram"]
    _shape(diagram, DIAGRAM_FIELDS, "diagram")
    if "size" in diagram:
        _shape(diagram["size"], SIZE_FIELDS, "diagram.size")
    for name, fields in (("nodes", NODE_FIELDS), ("edges", EDGE_FIELDS)):
        for index, item in enumerate(diagram.get(name, [])):
            _shape(item, fields, f"diagram.{name}[{index}]")
    if "slots" in diagram:
        slots, kind = diagram["slots"], diagram.get("kind")
        names = KINDS[kind]["slots"] if kind in KINDS else ALL_SLOTS
        _shape(slots, {name: SLOT_FIELDS[name] for name in names}, "diagram.slots")
        _strings(slots.get("ring_labels", []), "diagram.slots.ring_labels")
        for index, loop in enumerate(slots.get("loops", [])):
            path = f"diagram.slots.loops[{index}]"
            _shape(loop, LOOP_FIELDS, path)
            _strings(loop.get("node_ids", []), f"{path}.node_ids")
    return action, diagram


def _rows_2_to_5(diagram: Dict[str, Any]) -> None:
    if "spec_version" not in diagram:
        _fail(UNSUPPORTED_SPEC_VERSION, "missing_spec_version", "diagram.spec_version")
    if diagram["spec_version"] != "1":
        _fail(UNSUPPORTED_SPEC_VERSION, "unsupported_version", "diagram.spec_version")
    if "kind" not in diagram:
        _fail(UNKNOWN_KIND, "missing_kind", "diagram.kind")
    if diagram["kind"] not in KINDS:
        _fail(UNKNOWN_KIND, "unknown_kind", "diagram.kind")
    if "size" in diagram:
        size = diagram["size"]
        if "width" not in size or "height" not in size:
            _fail(INVALID_SIZE, "missing_dimension", "diagram.size")
        if any(_json_type(size[key]) != "integer" for key in ("width", "height")):
            _fail(INVALID_SIZE, "size_not_integer", "diagram.size")
        if not (480 <= size["width"] <= 2400 and 320 <= size["height"] <= 1800):
            _fail(INVALID_SIZE, "size_out_of_bounds", "diagram.size")
    kind = diagram["kind"]
    low, high = KINDS[kind]["nodes"]
    count = len(diagram.get("nodes", []))
    if count < low:
        raise _ContractError(TOO_FEW_NODES, {"kind": kind, "min": low, "got": count})
    if count > high:
        raise _ContractError(TOO_MANY_NODES, {"kind": kind, "max": high, "got": count})


def _rows_6_to_10(diagram: Dict[str, Any]) -> None:
    kind, nodes = diagram["kind"], diagram["nodes"]
    if "title" in diagram and not 1 <= len(diagram["title"]) <= 200:
        _fail(INVALID_REQUEST, "title_length", "diagram.title")
    for index, node in enumerate(nodes):
        path = f"diagram.nodes[{index}]"
        needed = (
            ("id", "label", "group") if kind == "stakeholder_map" else ("id", "label")
        )
        if any(key not in node for key in needed):
            _fail(INVALID_REQUEST, "missing_key", path)
        if not NODE_ID.fullmatch(node["id"]):
            _fail(INVALID_REQUEST, "invalid_id", f"{path}.id")
        if not 1 <= len(node["label"]) <= 120:
            _fail(INVALID_REQUEST, "label_length", f"{path}.label")
        if "group" in node and kind != "stakeholder_map":
            _fail(INVALID_REQUEST, "group_not_allowed", f"{path}.group")
    seen = set()
    for index, node in enumerate(nodes):
        if node["id"] in seen:
            _fail(DUPLICATE_NODE_ID, "duplicate_id", f"diagram.nodes[{index}].id")
        seen.add(node["id"])
    slots = diagram.get("slots", {})
    for slot in REQUIRED_SLOTS.get(kind, ()):
        if slot not in slots:
            _fail(MISSING_SLOT, "missing_slot", f"diagram.slots.{slot}")
    if "center_label" in slots and not 1 <= len(slots["center_label"]) <= 60:
        _fail(INVALID_REQUEST, "invalid_slot", "diagram.slots.center_label")
    if kind == "stakeholder_map":
        _ring_slots(slots, nodes)
    if kind == "causal_loop":
        _loop_slots(slots.get("loops", []))


def _ring_slots(slots: Dict[str, Any], nodes: List[Dict[str, Any]]) -> None:
    rings, labels = slots["rings"], slots["ring_labels"]
    if _json_type(rings) != "integer" or rings not in (2, 3):
        _fail(INVALID_REQUEST, "invalid_slot", "diagram.slots.rings")
    if len(labels) != rings:
        _fail(INVALID_REQUEST, "ring_labels_count", "diagram.slots.ring_labels")
    for index, label in enumerate(labels):
        if not 1 <= len(label) <= 40:
            _fail(
                INVALID_REQUEST, "invalid_slot", f"diagram.slots.ring_labels[{index}]"
            )
    for index, label in enumerate(labels):
        if label in labels[:index]:
            _fail(
                INVALID_REQUEST,
                "ring_labels_duplicate",
                f"diagram.slots.ring_labels[{index}]",
            )
    for index, node in enumerate(nodes):
        if node["group"] not in labels:
            _fail(INVALID_REQUEST, "unknown_group", f"diagram.nodes[{index}].group")
    for ring, label in enumerate(labels, start=1):
        count = sum(1 for node in nodes if node["group"] == label)
        if count > 8:
            detail = {"kind": "stakeholder_map", "max": 8, "got": count, "ring": ring}
            raise _ContractError(TOO_MANY_NODES, detail)


def _loop_slots(loops: List[Dict[str, Any]]) -> None:
    if len(loops) > 6:
        _fail(INVALID_REQUEST, "invalid_loop", "diagram.slots.loops")
    ids: List[str] = []
    for index, loop in enumerate(loops):
        path = f"diagram.slots.loops[{index}]"
        if any(key not in loop for key in LOOP_FIELDS):
            _fail(INVALID_REQUEST, "invalid_loop", path)
        if not LOOP_ID.fullmatch(loop["id"]) or loop["id"] in ids:
            _fail(INVALID_REQUEST, "invalid_loop", f"{path}.id")
        ids.append(loop["id"])
        if loop["polarity"] not in ("R", "B"):
            _fail(INVALID_REQUEST, "invalid_loop", f"{path}.polarity")
        if not 2 <= len(loop["node_ids"]) <= 8:
            _fail(INVALID_REQUEST, "invalid_loop", f"{path}.node_ids")


def _rows_11_to_14(diagram: Dict[str, Any]) -> None:
    kind, edges = diagram["kind"], diagram.get("edges", [])
    order = [node["id"] for node in diagram["nodes"]]
    if kind != "stakeholder_map":
        low, high = KINDS[kind]["edges"]
        if not low <= len(edges) <= high:
            _fail(INVALID_REQUEST, "edge_count", "diagram.edges")
    for index, edge in enumerate(edges):
        path = f"diagram.edges[{index}]"
        if "from" not in edge or "to" not in edge:
            _fail(INVALID_REQUEST, "missing_key", path)
        if "label" in edge and not 1 <= len(edge["label"]) <= 60:
            _fail(INVALID_REQUEST, "label_length", f"{path}.label")
    for index, edge in enumerate(edges):
        for end in ("from", "to"):
            if edge[end] not in order:
                _fail(UNKNOWN_NODE_REF, "unknown_node", f"diagram.edges[{index}].{end}")
    for index, loop in enumerate(diagram.get("slots", {}).get("loops", [])):
        for position, node_id in enumerate(loop["node_ids"]):
            if node_id not in order:
                path = f"diagram.slots.loops[{index}].node_ids[{position}]"
                _fail(UNKNOWN_NODE_REF, "unknown_node", path)
    for index, edge in enumerate(edges):
        path = f"diagram.edges[{index}].sign"
        if kind == "causal_loop" and edge.get("sign") not in ("+", "-"):
            _fail(INVALID_SIGN, "sign_not_plus_or_minus", path)
        if kind != "causal_loop" and "sign" in edge:
            _fail(INVALID_SIGN, "sign_not_allowed", path)
    pairs: List[Tuple[str, str]] = []
    for index, edge in enumerate(edges):
        path, pair = f"diagram.edges[{index}]", (edge["from"], edge["to"])
        if kind == "stakeholder_map":
            _fail(INVALID_REQUEST, "edge_not_allowed", path)
        if kind != "process_flow" and pair[0] == pair[1]:
            _fail(INVALID_REQUEST, "self_edge", path)
        if kind == "process_flow" and order.index(pair[1]) != order.index(pair[0]) + 1:
            _fail(INVALID_REQUEST, "not_consecutive", path)
        if pair in pairs:
            _fail(INVALID_REQUEST, "repeated_edge", path)
        pairs.append(pair)
        if kind == "flywheel" and "label" in edge:
            _fail(INVALID_REQUEST, "label_not_allowed", f"{path}.label")


def _legal(text: str) -> bool:
    """Every character an XML 1.0 Char and no control character (U+0000-U+001F, U+007F)."""
    for char in text:
        point = ord(char)
        if not (
            0x20 <= point <= 0xD7FF
            and point != 0x7F
            or 0xE000 <= point <= 0xFFFD
            or point >= 0x10000
        ):
            return False
    return True


def _row_15(diagram: Dict[str, Any]) -> None:
    texts = [("diagram.title", diagram.get("title", ""))]
    for index, node in enumerate(diagram["nodes"]):
        for key in ("label", "group"):
            texts.append((f"diagram.nodes[{index}].{key}", node.get(key, "")))
    for index, edge in enumerate(diagram.get("edges", [])):
        texts.append((f"diagram.edges[{index}].label", edge.get("label", "")))
    slots = diagram.get("slots", {})
    texts.append(("diagram.slots.center_label", slots.get("center_label", "")))
    for index, label in enumerate(slots.get("ring_labels", [])):
        texts.append((f"diagram.slots.ring_labels[{index}]", label))
    for path, text in texts:
        if not _legal(text):
            _fail(ILLEGAL_XML_CHARS, "illegal_character", path)


def _validate(params: Any) -> Tuple[str, Dict[str, Any]]:
    """Every check, in the order of the error registry: the first violation wins."""
    action, diagram = _row_1(params)
    _rows_2_to_5(diagram)
    _rows_6_to_10(diagram)
    _rows_11_to_14(diagram)
    _row_15(diagram)
    if too_small(diagram):
        _fail(INVALID_SIZE, "too_small_for_content")
    return action, diagram


def _findings(diagram: Dict[str, Any], plan: Dict[str, Any]) -> List[Dict[str, Any]]:
    refs: Dict[str, List[str]] = {code: [] for code, _ in FINDINGS}
    for ref, lines, cut in plan["labels"]:
        if cut:
            refs["LABEL_TRUNCATED"].append(ref)
        elif len(lines) >= 2:
            refs["LABEL_WRAPPED"].append(ref)
    kind, edges = diagram["kind"], diagram.get("edges", [])
    slots = diagram.get("slots", {})
    if kind == "stakeholder_map":
        groups = [node["group"] for node in diagram["nodes"]]
        refs["EMPTY_GROUP"] = [
            label for label in slots["ring_labels"] if label not in groups
        ]
    pairs = [(edge["from"], edge["to"]) for edge in edges]
    for loop in slots.get("loops", []) if kind == "causal_loop" else []:
        ids = loop["node_ids"]
        if any((a, b) not in pairs for a, b in zip(ids, ids[1:] + ids[:1])):
            refs["LOOP_NOT_CLOSED"].append(loop["id"])
    if kind in ("process_flow", "causal_loop"):
        refs["UNLABELED_EDGE"] = [
            f"{a}->{b}" for (a, b), e in zip(pairs, edges) if "label" not in e
        ]
    checks = []
    for code, severity in FINDINGS:
        if refs[code]:
            found = sorted(refs[code])
            checks.append(
                {"code": code, "severity": severity, "count": len(found), "refs": found}
            )
    return checks


def _dispatch(params: Any) -> Dict[str, Any]:
    action, diagram = _validate(params)
    plan = plan_layout(diagram)
    checks = _findings(diagram, plan)
    result: Dict[str, Any] = {"status": "ok"}
    if action == "render":
        text = render_svg(plan)
        data = text.encode("utf-8")
        result.update(svg=text, media_type="image/svg+xml")
        result.update(sha256=hashlib.sha256(data).hexdigest(), bytes=len(data))
    counts = {"nodes": len(diagram["nodes"]), "edges": len(diagram.get("edges", []))}
    result.update(
        width=plan["width"], height=plan["height"], counts=counts, checks=checks
    )
    result["fired_any"] = any(check["severity"] == "warning" for check in checks)
    return result


class DiagramRendererSkill(BaseSkill):
    """Render a typed diagram specification to SVG text."""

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
                "error": {"code": INTERNAL_ERROR, "detail": detail},
            }
