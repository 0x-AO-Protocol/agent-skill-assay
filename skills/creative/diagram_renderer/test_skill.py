# SPDX-License-Identifier: MIT
"""Bundle tests for creative/diagram_renderer.

Every test is offline. The fixtures under fixtures/ exercise the published
interface: the four diagram kinds, every error code in its check order, the
findings, the label rule, the layout and edge geometry, the number format, the
SVG text, and identical output across processes.
"""

import ast
import copy
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ElementTree
from decimal import ROUND_HALF_EVEN, Context, Decimal, getcontext
from fractions import Fraction
from typing import Dict, List, Optional, Tuple

import jsonschema
import pytest
import yaml

BUNDLE_DIR = os.path.dirname(os.path.abspath(__file__))
FIXTURES_DIR = os.path.join(BUNDLE_DIR, "fixtures")
SCHEMAS_DIR = os.path.join(BUNDLE_DIR, "schemas")
REPOSITORY_ROOT = os.path.abspath(os.path.join(BUNDLE_DIR, *[os.pardir] * 3))
REGISTRY_ID = "creative/diagram_renderer"
SVG = "{http://www.w3.org/2000/svg}"
KINDS = ("flywheel", "process_flow", "causal_loop", "stakeholder_map")
NORM_VERSION = "norms-1.0.0"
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
    "INVALID_REQUEST UNSUPPORTED_SPEC_VERSION UNKNOWN_KIND MISSING_SLOT TOO_FEW_NODES "
    "TOO_MANY_NODES DUPLICATE_NODE_ID UNKNOWN_NODE_REF INVALID_SIGN INVALID_SIZE "
    "ILLEGAL_XML_CHARS".split()
)
WARNINGS = ("LABEL_TRUNCATED", "EMPTY_GROUP", "LOOP_NOT_CLOSED")
SEVERITY = {code: "warning" for code in WARNINGS}
SEVERITY.update(LABEL_WRAPPED="info", UNLABELED_EDGE="info")
ACTIONS = ("render", "validate")
EXPECTED_FIXTURES = sorted(
    [f"{kind}_{action}_params.json" for kind in KINDS for action in ACTIONS]
    + [f"expected_{kind}_{action}.json" for kind in KINDS for action in ACTIONS]
    + [f"error_{code.lower()}.json" for code in ERROR_CODES]
    + ["card_ui_samples.json"]
)
EXPECTED_BUNDLE_FILES = sorted(
    "__init__.py manifest.yaml skill.py layout.py svg.py instructions.md card.json "
    "test_skill.py".split()
    + [f"schemas/{n}.schema.json" for n in ("request", "output", "diagram_spec")]
    + [f"fixtures/{name}" for name in EXPECTED_FIXTURES]
)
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


def _modules():
    """The runtime modules, imported when a test needs them."""
    from . import layout, skill, svg

    return skill, layout, svg


@pytest.fixture
def skill():
    return _modules()[0].DiagramRendererSkill()


def _run(skill, params):
    """Run execute() on a copy of params and check the result against the output schema."""
    result = skill.execute(copy.deepcopy(params))
    _validator("output.schema.json").validate(result)
    return result


def _diagram(kind):
    return copy.deepcopy(_fixture(f"{kind}_render_params.json")["diagram"])


def _request(diagram, action="render"):
    return {"action": action, "diagram": diagram}


def _set(diagram, path, value):
    target = diagram
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    return diagram


def _sized(diagram, size):
    if size:
        diagram["size"] = {"width": size[0], "height": size[1]}
    return diagram


def _nodes(count):
    return [{"id": f"n{i}", "label": f"Node {i}"} for i in range(count)]


def _flywheel(count=5, size=None, edges=None):
    if edges is None:
        edges = [{"from": f"n{i}", "to": f"n{(i + 1) % count}"} for i in range(count)]
    diagram = {"spec_version": "1", "kind": "flywheel", "nodes": _nodes(count)}
    diagram.update(edges=edges, slots={"center_label": "Centre"})
    return _sized(diagram, size)


def _causal(count=3, size=None, edges=None):
    if edges is None:
        edges = [
            {"from": f"n{i}", "to": f"n{(i + 1) % count}", "sign": "+", "label": "more"}
            for i in range(count)
        ]
    diagram = {"spec_version": "1", "kind": "causal_loop", "nodes": _nodes(count)}
    diagram["edges"] = edges
    return _sized(diagram, size)


def _process(count=4, size=None):
    diagram = {"spec_version": "1", "kind": "process_flow", "nodes": _nodes(count)}
    return _sized(diagram, size)


def _stakeholder(per_ring=(2, 1, 1), size=None):
    labels = [f"Ring {k + 1}" for k in range(len(per_ring))]
    groups = [labels[ring] for ring, count in enumerate(per_ring) for _ in range(count)]
    nodes = [
        dict(node, group=group) for node, group in zip(_nodes(len(groups)), groups)
    ]
    slots = {"center_label": "Centre", "rings": len(per_ring), "ring_labels": labels}
    diagram = {"spec_version": "1", "kind": "stakeholder_map", "nodes": nodes}
    return _sized(dict(diagram, slots=slots), size)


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


def _root(result):
    return ElementTree.fromstring(result["svg"].encode("utf-8"))


def _group(root, group_id):
    found = [g for g in root.iter(SVG + "g") if g.get("id") == group_id]
    assert len(found) == 1, f"{len(found)} groups with the id {group_id}"
    return found[0]


def _lines(text_element):
    return [span.text or "" for span in text_element.findall(SVG + "tspan")]


def _text_lines(root, group_id):
    """The lines of the one text drawn in the group."""
    texts = list(_group(root, group_id).iter(SVG + "text"))
    assert len(texts) == 1, f"group {group_id} has {len(texts)} texts"
    return _lines(texts[0])


def _node_rects(root, node_ids):
    """The box of each node. The nodes drawn are exactly the given ones, in id order,
    and the background is the only other rect of the drawing."""
    rects = {}
    for group in _group(root, "nodes"):
        name = group.get("id")[len("node-") :]
        assert name not in rects, f"node {name} is drawn twice"
        boxes = group.findall(SVG + "rect")
        assert len(boxes) == 1, f"node {name} has {len(boxes)} boxes"
        values = [float(boxes[0].get(key)) for key in ("x", "y", "width", "height")]
        rects[name] = values
    groups = [group.get("id") or "" for group in root.iter(SVG + "g")]
    drawn = [name for name in groups if name.startswith("node-")]
    assert drawn == [f"node-{name}" for name in sorted(node_ids)], drawn
    boxes = len(list(root.iter(SVG + "rect")))
    assert boxes == len(rects) + 1, f"{boxes} rects for {len(rects)} nodes"
    return rects


# An edge's path: a straight line, or a quadratic curve with one control point.
EDGE_PATH = re.compile(
    "M N N (?:L|Q N N) N N".replace("N", r"-?[0-9]+\.[0-9]{2}"), re.ASCII
)


def _edge_points(root):
    """Each drawn edge's path as a list of (x, y) points, in drawing order."""
    edges = []
    for group in _group(root, "edges"):
        paths = group.findall(SVG + "path")
        assert len(paths) == 1, f"edge group {group.get('id')} has {len(paths)} paths"
        assert EDGE_PATH.fullmatch(paths[0].get("d")), paths[0].get("d")
        numbers = [float(n) for n in re.findall(r"-?[0-9]+\.[0-9]+", paths[0].get("d"))]
        edges.append(list(zip(numbers[0::2], numbers[1::2])))
    # The only other path of the drawing is the marker's arrowhead.
    paths = len(list(root.iter(SVG + "path")))
    assert paths == len(edges) + 1, f"{paths} paths for {len(edges)} edges"
    return edges


def _canvas(width=960, height=640, title=False):
    top = 72 if title else 40
    centre = (width / 2, (top + height - 40) / 2)
    return centre, min(width - 80, height - 40 - top) / 2


def _ring_centres(count, width=960, height=640, title=False):
    (cx, cy), half = _canvas(width, height, title)
    radius = half - 40
    angles = [-math.pi / 2 + 2 * math.pi * i / count for i in range(count)]
    points = [(cx + radius * math.cos(a), cy + radius * math.sin(a)) for a in angles]
    return points, radius


def _on_border(point, centre, half_width, half_height, tolerance=0.015):
    dx, dy = abs(point[0] - centre[0]), abs(point[1] - centre[1])
    on_side = abs(dx - half_width) <= tolerance and dy <= half_height + tolerance
    on_top = abs(dy - half_height) <= tolerance and dx <= half_width + tolerance
    return on_side or on_top


# --------------------------------------------------------------------------
# The examples
# --------------------------------------------------------------------------


def test_flywheel_example_wraps_one_label(skill):
    result = _run(skill, _fixture("flywheel_render_params.json"))
    assert result["status"] == "ok" and result["fired_any"] is False
    assert (result["width"], result["height"]) == (960, 640)
    assert result["counts"] == {"nodes": 5, "edges": 5}
    assert result["checks"] == [_check("LABEL_WRAPPED", "volume")]
    assert result == _fixture("expected_flywheel_render.json")


def test_flywheel_example_geometry_follows_the_layout_rules(skill):
    _, layout, _ = _modules()
    root = _root(_run(skill, _fixture("flywheel_render_params.json")))
    assert _canvas(title=True) == ((480, 336), 264)
    centres, radius = _ring_centres(5, title=True)
    assert radius == 224
    order = ["regulars", "wordofmouth", "newvisits", "volume", "quality"]
    rects = _node_rects(root, order)
    for node_id, (x, y) in zip(order, centres):
        left, top, width, height = rects[node_id]
        assert (width, height) == (220, 64)
        assert abs(left + 110 - x) <= 0.006 and abs(top + 32 - y) <= 0.006
    regulars = _group(root, "node-regulars").find(SVG + "rect")
    assert (regulars.get("x"), regulars.get("y")) == ("370.00", "80.00")
    volume = _text_lines(root, "node-volume")
    assert volume == ["Purchasing volume, lower", "unit cost"]
    quality = _text_lines(root, "node-quality")
    assert quality == ["Better price and quality"]
    centre = _text_lines(root, "center")
    assert centre == ["demo_bakery flywheel"]
    assert [layout.units(line) for line in volume + quality + centre] == [24, 9, 24, 20]
    spans = _group(root, "node-volume").iter(SVG + "tspan")
    baselines = [float(span.get("y")) for span in spans]
    y = centres[3][1]
    assert abs(baselines[0] - (y - 0.5 * 16.8 + 4.9)) <= 0.006
    assert abs(baselines[1] - (y + 0.5 * 16.8 + 4.9)) <= 0.006


def test_process_flow_example_reports_the_unlabeled_edge(skill):
    result = _run(skill, _fixture("process_flow_render_params.json"))
    assert result["checks"] == [_check("UNLABELED_EDGE", "bake->pack")]
    assert result["counts"] == {"nodes": 4, "edges": 2} and result["fired_any"] is False
    root = _root(result)
    rects = _node_rects(root, ("intake", "bake", "pack", "ship"))
    boxes = [rects[n] for n in ("intake", "bake", "pack", "ship")]
    assert [box[2] for box in boxes] == [184.0] * 4
    assert [box[0] for box in boxes] == [40, 272, 504, 736]
    arrows = [[(228, 320), (268, 320)], [(460, 320), (500, 320)]]
    assert sorted(_edge_points(root)) == arrows + [[(692, 320), (732, 320)]]
    assert result == _fixture("expected_process_flow_render.json")


def test_causal_loop_with_a_closed_loop_has_no_findings(skill):
    result = _run(skill, _fixture("causal_loop_render_params.json"))
    assert result["checks"] == [] and result["fired_any"] is False
    loops = list(_group(_root(result), "loops"))
    assert [loop.get("id") for loop in loops] == ["loop-R1"]
    assert _lines(loops[0].find(SVG + "text")) == ["R1"]
    assert result == _fixture("expected_causal_loop_render.json")


def test_stakeholder_map_with_an_empty_ring_warns(skill):
    result = _run(skill, _fixture("stakeholder_map_render_params.json"))
    assert result["checks"] == [_check("EMPTY_GROUP", "Partners")]
    assert result["fired_any"] is True
    rings = list(_group(_root(result), "rings"))
    assert [ring.get("id") for ring in rings] == ["ring-1", "ring-2", "ring-3"]
    assert result == _fixture("expected_stakeholder_map_render.json")


INVALID_EXAMPLES = {
    "nine_flywheel_nodes_are_too_many": "error_too_many_nodes.json",
    "sign_other_than_plus_or_minus_is_rejected": "error_invalid_sign.json",
    "edge_to_an_unknown_node_is_rejected": "error_unknown_node_ref.json",
    "size_outside_the_bounds_is_rejected": "error_invalid_size.json",
}
INVALID_DETAILS = {
    "error_too_many_nodes.json": {"kind": "flywheel", "max": 8, "got": 9},
    "error_invalid_sign.json": {
        "reason": "sign_not_plus_or_minus",
        "path": "diagram.edges[0].sign",
    },
    "error_unknown_node_ref.json": {
        "reason": "unknown_node",
        "path": "diagram.edges[5].to",
    },
    "error_invalid_size.json": {"reason": "size_out_of_bounds", "path": "diagram.size"},
}


@pytest.mark.parametrize("example", sorted(INVALID_EXAMPLES))
def test_invalid_example(skill, example):
    case = _fixture(INVALID_EXAMPLES[example])
    result = _run(skill, case["params"])
    assert result["error"]["detail"] == INVALID_DETAILS[INVALID_EXAMPLES[example]]
    assert result == case["expected"]


def test_canvas_too_small_for_the_content_is_rejected(skill):
    result = _run(skill, _request(_process(8, size=(480, 320))))
    _assert_error(result, "INVALID_SIZE", reason="too_small_for_content")


@pytest.mark.parametrize("kind", KINDS)
def test_validate_returns_the_render_checks_without_svg(skill, kind):
    result = _run(skill, _fixture(f"{kind}_validate_params.json"))
    assert "svg" not in result
    assert result == _fixture(f"expected_{kind}_validate.json")
    rendered = _run(skill, _fixture(f"{kind}_render_params.json"))
    assert rendered["checks"] == result["checks"]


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

    monkeypatch.setattr(_modules()[0], "plan_layout", boom)
    result = _run(skill, _fixture("flywheel_render_params.json"))
    detail = {"reason": "internal_error", "exception": "ZeroDivisionError"}
    assert result == {
        "status": "error",
        "error": {"code": "INTERNAL_ERROR", "detail": detail},
    }


def _single_violation(row):
    """A request that breaks exactly the given row of the check order."""
    flywheel = _flywheel(5)
    edits = {
        2: (["spec_version"], "2"),
        3: (["kind"], "venn"),
        4: (["size"], {"width": 300, "height": 200}),
        6: (["nodes", 1, "id"], "Bad"),
        7: (["nodes", 2, "id"], "n0"),
        8: (["slots"], {}),
        9: (["slots", "center_label"], "x" * 61),
        11: (["edges"], []),
        12: (["edges", 0, "to"], "ghost"),
        13: (["edges", 0, "sign"], "+"),
        14: (["edges", 0, "to"], "n0"),
        15: (["nodes", 1, "label"], "Node￾"),
    }
    if row in edits:
        return _request(_set(flywheel, *edits[row]))
    if row == 5:
        return _request(_flywheel(9))
    if row == 10:
        return _request(_stakeholder((9, 1)))
    return _request(_flywheel(5, size=(480, 480)))


ROW_CODES = {
    2: ("UNSUPPORTED_SPEC_VERSION", "unsupported_version"),
    3: ("UNKNOWN_KIND", "unknown_kind"),
    4: ("INVALID_SIZE", "size_out_of_bounds"),
    5: ("TOO_MANY_NODES", None),
    6: ("INVALID_REQUEST", "invalid_id"),
    7: ("DUPLICATE_NODE_ID", "duplicate_id"),
    8: ("MISSING_SLOT", "missing_slot"),
    9: ("INVALID_REQUEST", "invalid_slot"),
    10: ("TOO_MANY_NODES", None),
    11: ("INVALID_REQUEST", "edge_count"),
    12: ("UNKNOWN_NODE_REF", "unknown_node"),
    13: ("INVALID_SIGN", "sign_not_allowed"),
    14: ("INVALID_REQUEST", "self_edge"),
    15: ("ILLEGAL_XML_CHARS", "illegal_character"),
    16: ("INVALID_SIZE", "too_small_for_content"),
}


def _adjacent_pair(row):
    """A request that breaks the given row and the next one."""
    if row == 1:
        return dict(_single_violation(2), output_path="out.svg")
    if row in (2, 3, 6, 7, 14):
        request = _single_violation(row)
        later = _single_violation(row + 1)["diagram"]
        path = {2: ["kind"], 3: ["size"], 6: ["nodes", 2, "id"], 7: ["slots"]}
        path = path.get(row, ["nodes", 1, "label"])
        target = later
        for key in path:
            target = target[key]
        return _request(_set(request["diagram"], path, target))
    if row == 4:
        return _request(_set(_flywheel(9), ["size"], {"width": 300, "height": 200}))
    if row == 5:
        return _request(_set(_flywheel(9), ["nodes", 1, "id"], "Bad"))
    if row == 8:
        stakeholder = _stakeholder((2, 1, 1))
        del stakeholder["slots"]["center_label"]
        return _request(_set(stakeholder, ["slots", "rings"], 4))
    if row == 9:
        return _request(_set(_stakeholder((9, 1)), ["slots", "center_label"], "x" * 61))
    if row == 10:
        return _request(_set(_stakeholder((9, 1)), ["edges"], [{"from": "n0"}]))
    if row == 11:
        edges = [{"from": "n0"}, {"from": "n1", "to": "ghost"}]
        return _request(_set(_flywheel(5), ["edges"], edges))
    if row == 12:
        causal = _set(_causal(3), ["edges", 0, "to"], "ghost")
        return _request(_set(causal, ["edges", 1, "sign"], "x"))
    if row == 13:
        causal = _set(_causal(3), ["edges", 0, "sign"], "x")
        return _request(_set(causal, ["edges", 1, "to"], "n1"))
    small = _flywheel(5, size=(480, 480))
    return _request(_set(small, ["nodes", 1, "label"], "Node￾"))


PAIR_CODES = {1: "INVALID_REQUEST", **{row: ROW_CODES[row][0] for row in range(2, 16)}}


@pytest.mark.parametrize(
    "row", range(1, 16), ids=[f"row{k}-row{k + 1}" for k in range(1, 16)]
)
def test_first_violation_wins_between_adjacent_checks(skill, row):
    _assert_error(_run(skill, _adjacent_pair(row)), PAIR_CODES[row])
    _assert_error(_run(skill, _single_violation(row + 1)), ROW_CODES[row + 1][0])


@pytest.mark.parametrize("row", range(2, 17), ids=[f"row{k}" for k in range(2, 17)])
def test_nested_type_error_wins_over_each_later_check(skill, row):
    request = _single_violation(row)
    code, reason = ROW_CODES[row]
    alone = _run(skill, request)
    _assert_error(alone, code)
    assert reason is None or alone["error"]["detail"]["reason"] == reason
    request["diagram"]["nodes"][0]["label"] = 42
    path = "diagram.nodes[0].label"
    _assert_error(
        _run(skill, request), "INVALID_REQUEST", reason="wrong_type", path=path
    )


UNKNOWN_KEY_PLACES = {
    "node": (_flywheel, ["nodes", 0], "diagram.nodes[0]"),
    "edge": (_flywheel, ["edges", 0], "diagram.edges[0]"),
    "slots": (_flywheel, ["slots"], "diagram.slots"),
    "size": (lambda: _flywheel(5, size=(960, 640)), ["size"], "diagram.size"),
    "loop": (
        lambda: _diagram("causal_loop"),
        ["slots", "loops", 0],
        "diagram.slots.loops[0]",
    ),
}


@pytest.mark.parametrize("place", sorted(UNKNOWN_KEY_PLACES))
def test_unknown_key_at_any_depth_is_invalid_request(skill, place):
    build, path, where = UNKNOWN_KEY_PLACES[place]
    diagram = build()
    target = diagram
    for key in path:
        target = target[key]
    target[MARKER] = 1
    result = _run(skill, _request(diagram))
    _assert_error(result, "INVALID_REQUEST", reason="unknown_key", path=where)


def _marker_requests():
    stakeholder, causal = _stakeholder(), _diagram("causal_loop")
    edits = [
        (["title"], MARKER * 30),
        (["nodes", 0, "label"], MARKER * 14),
        (["nodes", 0, "id"], MARKER),
        (["nodes", 0, "label"], MARKER + "\x01"),
        (["slots", "center_label"], MARKER * 7),
        (["kind"], MARKER),
        (["spec_version"], MARKER),
        ([MARKER], 1),
    ]
    requests = [_request(_set(_flywheel(5), path, value)) for path, value in edits]
    requests.append(
        _request(_set(copy.deepcopy(stakeholder), ["nodes", 0, "group"], MARKER))
    )
    ring = ["slots", "ring_labels", 0]
    requests.append(_request(_set(copy.deepcopy(stakeholder), ring, MARKER * 5)))
    requests.append(
        _request(_set(copy.deepcopy(causal), ["edges", 0, "label"], MARKER * 7))
    )
    loop = ["slots", "loops", 0, "id"]
    requests.append(_request(_set(copy.deepcopy(causal), loop, MARKER)))
    return requests + [{"action": MARKER, "diagram": _flywheel(5)}]


def test_error_details_never_contain_input_text(skill):
    for request in _marker_requests():
        result = _run(skill, request)
        assert result["status"] == "error" and MARKER not in _canonical(result)


@pytest.mark.parametrize("name", ERROR_FIXTURES)
def test_error_result_carries_only_status_and_error(skill, name):
    result = _run(skill, _fixture(name)["params"])
    assert set(result) == {"status", "error"}
    assert set(result["error"]) == {"code", "detail"}


def test_parameters_that_are_not_an_object_are_invalid(skill):
    for value in (None, [], "render", 3):
        _assert_error(_run(skill, value), "INVALID_REQUEST", reason="not_an_object")


def test_missing_or_unknown_action_and_missing_diagram(skill):
    diagram, bad = _flywheel(5), "INVALID_REQUEST"
    for request in ({"diagram": diagram}, {"action": "draw", "diagram": diagram}):
        _assert_error(_run(skill, request), bad, reason="unknown_action", path="action")
    result = _run(skill, {"action": "render"})
    _assert_error(result, bad, reason="missing_diagram", path="diagram")
    result = _run(skill, {"action": "render", "diagram": []})
    _assert_error(result, bad, reason="wrong_type", path="diagram")


# --------------------------------------------------------------------------
# The title row, missing keys, slots, size and rings
# --------------------------------------------------------------------------


@pytest.mark.parametrize("length", [0, 201])
def test_title_length_is_checked_first_within_the_node_shape_row(skill, length):
    diagram = _set(_flywheel(5), ["title"], "t" * length)
    detail = {"reason": "title_length", "path": "diagram.title"}
    _assert_error(_run(skill, _request(diagram)), "INVALID_REQUEST", **detail)
    bad_node = _set(copy.deepcopy(diagram), ["nodes", 0, "id"], "Bad")
    _assert_error(_run(skill, _request(bad_node)), "INVALID_REQUEST", **detail)


def test_title_of_two_hundred_characters_is_accepted(skill):
    result = _run(skill, _request(_set(_flywheel(5), ["title"], "t " * 100)))
    assert result["status"] == "ok"


def test_too_few_nodes_wins_over_a_long_title(skill):
    result = _run(skill, _request(_set(_flywheel(2), ["title"], "t" * 201)))
    _assert_error(result, "TOO_FEW_NODES", kind="flywheel", min=3, got=2)


def test_title_that_is_not_a_string_is_a_wrong_type(skill):
    result = _run(skill, _request(_set(_flywheel(5), ["title"], 5)))
    _assert_error(result, "INVALID_REQUEST", reason="wrong_type", path="diagram.title")


def test_missing_spec_version_and_kind_have_reasons_of_their_own(skill):
    for key, code in (
        ("spec_version", "UNSUPPORTED_SPEC_VERSION"),
        ("kind", "UNKNOWN_KIND"),
    ):
        diagram = _flywheel(5)
        del diagram[key]
        result = _run(skill, _request(diagram))
        _assert_error(result, code, reason=f"missing_{key}", path=f"diagram.{key}")


def test_missing_nodes_are_too_few_nodes_with_none_got(skill):
    diagram = _flywheel(5)
    del diagram["nodes"]
    result = _run(skill, _request(diagram))
    _assert_error(result, "TOO_FEW_NODES", kind="flywheel", min=3, got=0)


def test_slot_keys_of_any_kind_pass_when_the_kind_is_unknown(skill):
    diagram = _set(_flywheel(5), ["kind"], "venn")
    diagram["slots"].update(loops=[], rings=2, ring_labels=["a", "b"])
    _assert_error(_run(skill, _request(diagram)), "UNKNOWN_KIND")
    diagram["slots"]["other"] = 1
    result = _run(skill, _request(diagram))
    _assert_error(result, "INVALID_REQUEST", reason="unknown_key", path="diagram.slots")


def test_slot_of_another_kind_is_an_unknown_key(skill):
    result = _run(skill, _request(_set(_flywheel(5), ["slots", "loops"], [])))
    _assert_error(result, "INVALID_REQUEST", reason="unknown_key", path="diagram.slots")


@pytest.mark.parametrize("kind", KINDS)
def test_slots_may_be_absent_only_where_no_slot_is_required(skill, kind):
    builders = {"flywheel": _flywheel, "process_flow": _process, "causal_loop": _causal}
    diagram = builders.get(kind, _stakeholder)()
    diagram.pop("slots", None)
    result = _run(skill, _request(diagram))
    if kind in ("flywheel", "stakeholder_map"):
        path = "diagram.slots.center_label"
        _assert_error(result, "MISSING_SLOT", reason="missing_slot", path=path)
    else:
        assert result["status"] == "ok"


def test_every_stakeholder_map_slot_is_required(skill):
    for slot in ("center_label", "rings", "ring_labels"):
        diagram = _stakeholder()
        del diagram["slots"][slot]
        result = _run(skill, _request(diagram))
        path = f"diagram.slots.{slot}"
        _assert_error(result, "MISSING_SLOT", reason="missing_slot", path=path)


def test_size_with_one_dimension_is_invalid_size(skill):
    result = _run(skill, _request(_set(_flywheel(5), ["size"], {"width": 960})))
    _assert_error(
        result, "INVALID_SIZE", reason="missing_dimension", path="diagram.size"
    )


def test_stakeholder_node_without_group_is_a_node_shape_error(skill):
    diagram = _stakeholder()
    del diagram["nodes"][1]["group"]
    result = _run(skill, _request(diagram))
    _assert_error(
        result, "INVALID_REQUEST", reason="missing_key", path="diagram.nodes[1]"
    )


def test_crowded_ring_names_its_ring_number(skill):
    result = _run(skill, _request(_stakeholder((1, 9))))
    detail = {"kind": "stakeholder_map", "max": 8, "got": 9, "ring": 2}
    _assert_error(result, "TOO_MANY_NODES", **detail)


def test_stakeholder_map_edge_is_rejected_after_its_ends_and_its_sign(skill):
    diagram = _set(_stakeholder(), ["edges"], [{"from": "n0", "to": "n1"}])
    edge, path = diagram["edges"][0], "diagram.edges[0]"
    detail = {"reason": "edge_not_allowed", "path": path}
    _assert_error(_run(skill, _request(diagram)), "INVALID_REQUEST", **detail)
    edge["sign"] = "+"
    detail = {"reason": "sign_not_allowed", "path": f"{path}.sign"}
    _assert_error(_run(skill, _request(diagram)), "INVALID_SIGN", **detail)
    edge["to"] = "ghost"
    detail = {"reason": "unknown_node", "path": f"{path}.to"}
    _assert_error(_run(skill, _request(diagram)), "UNKNOWN_NODE_REF", **detail)


def test_repeated_refs_are_kept_and_counted(skill):
    diagram = _flywheel(3, edges=[{"from": "title", "to": "n1"}])
    diagram["nodes"][0] = {"id": "title", "label": " ".join(["abcdefghij"] * 10)}
    diagram["title"] = " ".join(["abcdefghi"] * 10)
    result = _run(skill, _request(diagram))
    assert result["checks"] == [_check("LABEL_TRUNCATED", "title", "title")]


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


def test_diagram_schema_accepts_every_fixture_diagram():
    validator = _validator("diagram_spec.schema.json")
    for name in PARAMS_FIXTURES:
        validator.validate(_fixture(name)["diagram"])


# Values that the diagram schema accepts and the skill rejects: a JSON number
# with a fraction or an exponent is not an integer for the skill, and a pattern
# ending in "$" also matches before a final line feed.
EXPONENT_SIZE = '{"width": 9.6e2, "height": 640}'
SCHEMA_WIDER_THAN_THE_SKILL = {
    "width_960.0": (
        _flywheel,
        ["size"],
        {"width": 960.0, "height": 640},
        "INVALID_SIZE",
    ),
    "width_9.6e2": (_flywheel, ["size"], json.loads(EXPONENT_SIZE), "INVALID_SIZE"),
    "height_640.0": (
        _flywheel,
        ["size"],
        {"width": 960, "height": 640.0},
        "INVALID_SIZE",
    ),
    "rings_3.0": (_stakeholder, ["slots", "rings"], 3.0, "INVALID_REQUEST"),
    "rings_3e0": (
        _stakeholder,
        ["slots", "rings"],
        json.loads("3e0"),
        "INVALID_REQUEST",
    ),
    "node_id_with_a_final_line_feed": (
        _flywheel,
        ["nodes", 0, "id"],
        "n0\n",
        "INVALID_REQUEST",
    ),
    "loop_id_with_a_final_line_feed": (
        lambda: _diagram("causal_loop"),
        ["slots", "loops", 0, "id"],
        "AB\n",
        "INVALID_REQUEST",
    ),
}


@pytest.mark.parametrize("case", sorted(SCHEMA_WIDER_THAN_THE_SKILL))
def test_diagram_schema_accepts_values_that_the_skill_rejects(skill, case):
    build, path, value, code = SCHEMA_WIDER_THAN_THE_SKILL[case]
    diagram = _set(build(), path, value)
    _validator("diagram_spec.schema.json").validate(diagram)
    _assert_error(_run(skill, _request(diagram)), code)


# --------------------------------------------------------------------------
# Findings
# --------------------------------------------------------------------------


def _finding_case(code):
    if code == "LABEL_TRUNCATED":
        return _request(_set(_flywheel(3), ["nodes", 0, "label"], "abcdefghij " * 10))
    if code == "LOOP_NOT_CLOSED":
        diagram = _diagram("causal_loop")
        return _request(_set(diagram, ["edges"], diagram["edges"][:2]))
    names = {"EMPTY_GROUP": "stakeholder_map", "LABEL_WRAPPED": "flywheel"}
    return _fixture(f"{names.get(code, 'process_flow')}_render_params.json")


@pytest.mark.parametrize("code", sorted(SEVERITY))
def test_each_finding_has_its_severity_and_fired_any_effect(skill, code):
    result = _run(skill, _finding_case(code))
    assert [check["code"] for check in result["checks"]] == [code]
    assert result["checks"][0]["severity"] == SEVERITY[code]
    assert result["fired_any"] is (code in WARNINGS)


def test_findings_follow_registry_order_with_sorted_refs(skill):
    edges = [{"from": f"n{i}", "to": f"n{i + 1}", "sign": "+"} for i in range(3)]
    diagram = _causal(4, edges=edges)
    diagram["nodes"][3]["label"] = "abcdefghij " * 10
    diagram["nodes"][2]["label"] = "Two lines are needed for this label"
    diagram["nodes"][1]["label"] = "Two lines are needed for this one too"
    loop = {"id": "R1", "polarity": "R", "node_ids": ["n0", "n1", "n2", "n3"]}
    diagram["slots"] = {"loops": [loop]}
    assert _run(skill, _request(diagram))["checks"] == [
        _check("LABEL_TRUNCATED", "n3"),
        _check("LOOP_NOT_CLOSED", "R1"),
        _check("LABEL_WRAPPED", "n1", "n2"),
        _check("UNLABELED_EDGE", "n0->n1", "n1->n2", "n2->n3"),
    ]


# --------------------------------------------------------------------------
# Arithmetic and the number format
# --------------------------------------------------------------------------

# sin and cos of a multiple of pi, to 30 decimal places.
PINNED = {
    "-1/2": ("-1.000000000000000000000000000000", "0.000000000000000000000000000000"),
    "-3/8": ("-0.923879532511286756128183189397", "0.382683432365089771728459984030"),
    "-5/14": ("-0.900968867902419126236102319507", "0.433883739117558120475768332848"),
    "-1/3": ("-0.866025403784438646763723170753", "0.500000000000000000000000000000"),
    "-3/10": ("-0.809016994374947424102293417183", "0.587785252292473129168705954639"),
    "-1/4": ("-0.707106781186547524400844362105", "0.707106781186547524400844362105"),
    "-3/14": ("-0.623489801858733530525004884004", "0.781831482468029808708444526674"),
    "-1/6": ("-0.500000000000000000000000000000", "0.866025403784438646763723170753"),
    "-1/8": ("-0.382683432365089771728459984030", "0.923879532511286756128183189397"),
    "-1/10": ("-0.309016994374947424102293417183", "0.951056516295153572116439333379"),
    "-1/14": ("-0.222520933956314404288902564497", "0.974927912181823607018131682994"),
    "0/1": ("0.000000000000000000000000000000", "1.000000000000000000000000000000"),
    "1/14": ("0.222520933956314404288902564497", "0.974927912181823607018131682994"),
    "1/10": ("0.309016994374947424102293417183", "0.951056516295153572116439333379"),
    "1/8": ("0.382683432365089771728459984030", "0.923879532511286756128183189397"),
    "1/6": ("0.500000000000000000000000000000", "0.866025403784438646763723170753"),
    "3/14": ("0.623489801858733530525004884004", "0.781831482468029808708444526674"),
    "1/4": ("0.707106781186547524400844362105", "0.707106781186547524400844362105"),
    "3/10": ("0.809016994374947424102293417183", "0.587785252292473129168705954639"),
    "1/3": ("0.866025403784438646763723170753", "0.500000000000000000000000000000"),
    "5/14": ("0.900968867902419126236102319507", "0.433883739117558120475768332848"),
    "3/8": ("0.923879532511286756128183189397", "0.382683432365089771728459984030"),
    "1/2": ("1.000000000000000000000000000000", "0.000000000000000000000000000000"),
    "5/8": ("0.923879532511286756128183189397", "-0.382683432365089771728459984030"),
    "9/14": ("0.900968867902419126236102319507", "-0.433883739117558120475768332848"),
    "2/3": ("0.866025403784438646763723170753", "-0.500000000000000000000000000000"),
    "7/10": ("0.809016994374947424102293417183", "-0.587785252292473129168705954639"),
    "3/4": ("0.707106781186547524400844362105", "-0.707106781186547524400844362105"),
    "11/14": ("0.623489801858733530525004884004", "-0.781831482468029808708444526674"),
    "5/6": ("0.500000000000000000000000000000", "-0.866025403784438646763723170753"),
    "7/8": ("0.382683432365089771728459984030", "-0.923879532511286756128183189397"),
    "9/10": ("0.309016994374947424102293417183", "-0.951056516295153572116439333379"),
    "13/14": ("0.222520933956314404288902564497", "-0.974927912181823607018131682994"),
    "1/1": ("0.000000000000000000000000000000", "-1.000000000000000000000000000000"),
    "15/14": ("-0.222520933956314404288902564497", "-0.974927912181823607018131682994"),
    "11/10": ("-0.309016994374947424102293417183", "-0.951056516295153572116439333379"),
    "9/8": ("-0.382683432365089771728459984030", "-0.923879532511286756128183189397"),
    "7/6": ("-0.500000000000000000000000000000", "-0.866025403784438646763723170753"),
    "17/14": ("-0.623489801858733530525004884004", "-0.781831482468029808708444526674"),
    "5/4": ("-0.707106781186547524400844362105", "-0.707106781186547524400844362105"),
    "13/10": ("-0.809016994374947424102293417183", "-0.587785252292473129168705954639"),
    "4/3": ("-0.866025403784438646763723170753", "-0.500000000000000000000000000000"),
    "19/14": ("-0.900968867902419126236102319507", "-0.433883739117558120475768332848"),
    "11/8": ("-0.923879532511286756128183189397", "-0.382683432365089771728459984030"),
}
WIDE = Context(prec=60, rounding=ROUND_HALF_EVEN)
TINY = Decimal("1E-30")
ANGLE_CASES = [f"n{k}" for k in range(1, 9)] + [f"m{k}" for k in range(1, 9)]


def _angles(case):
    """(angle, multiple of pi) for each node angle of n nodes or ring angle of m nodes."""
    _, layout, _ = _modules()
    count = int(case[1:])
    for i in range(count):
        if case[0] == "n":
            yield layout.node_angle(i, count), Fraction(-1, 2) + Fraction(2 * i, count)
        else:
            yield layout.ring_angle(i, count), Fraction(-1, 2) + Fraction(
                2 * i + 1, count
            )


def _close(a, b):
    return WIDE.subtract(a, b).copy_abs() <= TINY


@pytest.mark.parametrize("case", ANGLE_CASES)
def test_sine_and_cosine_match_pinned_values(case):
    _, layout, _ = _modules()
    for angle, multiple in _angles(case):
        sine, cosine = PINNED[f"{multiple.numerator}/{multiple.denominator}"]
        assert _close(layout.sin(angle), Decimal(sine))
        assert _close(layout.cos(angle), Decimal(cosine))


def test_sine_squared_plus_cosine_squared_is_one():
    _, layout, _ = _modules()
    for case in ANGLE_CASES:
        for angle, _ in _angles(case):
            sine, cosine = layout.sin(angle), layout.cos(angle)
            total = WIDE.add(WIDE.multiply(sine, sine), WIDE.multiply(cosine, cosine))
            assert _close(total, Decimal(1))


def _context_state():
    context = getcontext()
    signals = [
        sorted((str(k), v) for k, v in d.items())
        for d in (context.flags, context.traps)
    ]
    return (
        context.prec,
        context.rounding,
        context.Emin,
        context.Emax,
        context.capitals,
        context.clamp,
        signals,
    )


def test_thread_decimal_context_is_unchanged_by_a_render(skill):
    before = _context_state()
    for kind in KINDS:
        _run(skill, _fixture(f"{kind}_render_params.json"))
    assert _context_state() == before


COORDINATES = {
    "zero_without_a_sign": ("-0.004", "0.00"),
    "negative_value": ("-12.345", "-12.34"),
    "half_even_tie": ("0.125", "0.12"),
    "four_integer_digits": ("2399.995", "2400.00"),
    "no_exponent": ("1E+3", "1000.00"),
}


@pytest.mark.parametrize("case", sorted(COORDINATES))
def test_coordinates_are_written_with_two_decimals(case):
    value, text = COORDINATES[case]
    assert _modules()[2].coordinate(Decimal(value)) == text


# --------------------------------------------------------------------------
# Layout and edges
# --------------------------------------------------------------------------


@pytest.mark.parametrize("kind", ["flywheel", "causal_loop"])
def test_eight_node_boxes_do_not_overlap_at_the_default_size(skill, kind):
    diagram = _flywheel(8) if kind == "flywheel" else _causal(8)
    root = _root(_run(skill, _request(diagram)))
    rects = list(_node_rects(root, [f"n{i}" for i in range(8)]).values())
    for a in range(8):
        for b in range(a + 1, 8):
            (x1, y1, w1, h1), (x2, y2, w2, h2) = rects[a], rects[b]
            assert x1 + w1 <= x2 or x2 + w2 <= x1 or y1 + h1 <= y2 or y2 + h2 <= y1


def _assert_clipped_ends(points, start, end):
    """The drawn ends lie 4 further along the centre line than the box borders."""
    (sx, sy), (ex, ey) = points[0], points[-1]
    length = math.hypot(end[0] - start[0], end[1] - start[1])
    ux, uy = (end[0] - start[0]) / length, (end[1] - start[1]) / length
    assert _on_border((sx - 4 * ux, sy - 4 * uy), start, 110, 32)
    assert _on_border((ex + 4 * ux, ey + 4 * uy), end, 110, 32)
    assert abs((sx - start[0]) * uy - (sy - start[1]) * ux) <= 0.015


def test_clipped_edge_ends_lie_on_the_box_border(skill):
    for kind in ("flywheel", "causal_loop"):
        params = _fixture(f"{kind}_render_params.json")
        diagram = params["diagram"]
        ids = [node["id"] for node in diagram["nodes"]]
        centres, _ = _ring_centres(len(ids), title="title" in diagram)
        edges = sorted(diagram["edges"], key=lambda e: (e["from"], e["to"]))
        drawn = _edge_points(_root(_run(skill, params)))
        assert len(drawn) == len(edges)
        for edge, points in zip(edges, drawn):
            start, end = (centres[ids.index(edge[key])] for key in ("from", "to"))
            _assert_clipped_ends(points, start, end)


# A render's edges, changed after it ran: the edge checks must fail on each change.
EDGE_CHANGES = (
    "unchanged",
    "no_group",
    "one_group",
    "second_path",
    "extra_group",
    "extra_number",
)


@pytest.mark.parametrize("change", EDGE_CHANGES)
def test_the_edge_check_fails_on_a_missing_extra_or_doubled_path(skill, change):
    params = _fixture("flywheel_render_params.json")
    root = _root(_run(skill, params))
    group = _group(root, "edges")
    first = list(group)[0]
    if change == "second_path":
        first.append(copy.deepcopy(first.find(SVG + "path")))
    elif change == "extra_group":
        group.append(copy.deepcopy(first))
    elif change == "extra_number":
        path = first.find(SVG + "path")
        path.set("d", path.get("d") + " 0.00")
    elif change != "unchanged":
        del group[1 if change == "one_group" else 0 :]
    edges = len(params["diagram"]["edges"])
    if change == "unchanged":
        assert len(_edge_points(root)) == edges
        return
    with pytest.raises(AssertionError):
        assert len(_edge_points(root)) == edges


SMALLEST = {"flywheel": (493, 493), "causal_loop": (480, 400)}
OPPOSITE = [
    (k, n, s) for k in SMALLEST for n in (4, 6, 8) for s in ("default", "smallest")
]


@pytest.mark.parametrize(
    "kind,count,size", OPPOSITE, ids=[f"{k}-{n}-{s}" for k, n, s in OPPOSITE]
)
def test_opposite_nodes_bow_to_opposite_sides(skill, kind, count, size):
    width, height = (960, 640) if size == "default" else SMALLEST[kind]
    half = count // 2
    pairs = [(i, i + half) for i in range(half)] + [(i + half, i) for i in range(half)]
    edges = [{"from": f"n{i}", "to": f"n{j}", "sign": "+"} for i, j in pairs]
    if kind == "flywheel":
        edges = [{"from": e["from"], "to": e["to"]} for e in edges]
    build = _flywheel if kind == "flywheel" else _causal
    result = _run(skill, _request(build(count, size=(width, height), edges=edges)))
    assert result["status"] == "ok"
    centres, radius = _ring_centres(count, width, height)
    order = sorted(pairs, key=lambda p: (f"n{p[0]}", f"n{p[1]}"))
    points = _edge_points(_root(result))
    assert len(points) == len(pairs)
    drawn = dict(zip(order, points))
    offsets = {}
    for i, j in pairs:
        (xi, yi), (xj, yj) = centres[i], centres[j]
        mx, my, length = (xi + xj) / 2, (yi + yj) / 2, math.hypot(xj - xi, yj - yi)
        phi = -math.pi / 2 + 2 * math.pi * i / count + math.pi / 2
        qx, qy = mx + 0.15 * length * math.cos(phi), my + 0.15 * length * math.sin(phi)
        assert abs(drawn[(i, j)][1][0] - qx) <= 0.011
        assert abs(drawn[(i, j)][1][1] - qy) <= 0.011
        offsets[(i, j)] = (qx - mx, qy - my)
    for i, j in pairs[:half]:
        (ax, ay), (bx, by) = offsets[(i, j)], offsets[(j, i)]
        assert ax * bx + ay * by < 0


def test_non_opposite_edge_direction_points_away_from_the_centre():
    _, layout, _ = _modules()
    for count in range(3, 9):
        for i in range(count):
            for j in range(count):
                if i == j or 2 * ((j - i) % count) == count:
                    continue
                ti, tj = layout.node_angle(i, count), layout.node_angle(j, count)
                vx = WIDE.add(layout.cos(ti), layout.cos(tj))
                vy = WIDE.add(layout.sin(ti), layout.sin(tj))
                norm = WIDE.sqrt(WIDE.add(WIDE.multiply(vx, vx), WIDE.multiply(vy, vy)))
                phi = layout.edge_angle(i, j, count)
                assert _close(layout.cos(phi), WIDE.divide(vx, norm))
                assert _close(layout.sin(phi), WIDE.divide(vy, norm))


SMALLEST_CANVAS = {
    "flywheel": ((493, 493), (492, 492)),
    "causal_loop": ((480, 400), (480, 399)),
    "process_flow": ((1216, 320), (1215, 320)),
    "stakeholder_map": ((528, 528), (527, 528)),
}


def _largest(kind, size):
    if kind == "stakeholder_map":
        return _stakeholder((8, 8, 8), size=size)
    return {"flywheel": _flywheel, "causal_loop": _causal, "process_flow": _process}[
        kind
    ](8, size)


@pytest.mark.parametrize("kind", KINDS)
def test_smallest_accepted_canvas_renders_without_division_by_zero(skill, kind):
    result = _run(skill, _request(_largest(kind, SMALLEST_CANVAS[kind][0])))
    assert result["status"] == "ok", result


@pytest.mark.parametrize("kind", KINDS)
def test_one_step_below_the_smallest_canvas_is_too_small(skill, kind):
    result = _run(skill, _request(_largest(kind, SMALLEST_CANVAS[kind][1])))
    _assert_error(result, "INVALID_SIZE", reason="too_small_for_content")


def test_vertical_and_horizontal_chords_are_clipped(skill):
    for count, pairs in ((4, [(0, 2), (1, 3)]), (8, [(0, 4), (2, 6)])):
        edges = [{"from": f"n{i}", "to": f"n{j}"} for i, j in pairs]
        result = _run(skill, _request(_flywheel(count, edges=edges)))
        assert result["status"] == "ok"
        centres, _ = _ring_centres(count)
        drawn = _edge_points(_root(result))
        assert len(drawn) == len(pairs)
        for (i, j), points in zip(pairs, drawn):
            _assert_clipped_ends(points, centres[i], centres[j])


def test_causal_sign_sits_twelve_pixels_out_along_the_edge_direction(skill):
    root = _root(_run(skill, _request(_set(_causal(3), ["edges", 1, "sign"], "-"))))
    assert len(_edge_points(root)) == 3
    for index, group in enumerate(_group(root, "edges")):
        (sx, sy), (qx, qy), (ex, ey) = _edge_points(root)[index]
        phi = -math.pi / 2 + math.pi * (2 * index + 1) / 3
        px = 0.04 * sx + 0.32 * qx + 0.64 * ex + 12 * math.cos(phi)
        py = 0.04 * sy + 0.32 * qy + 0.64 * ey + 12 * math.sin(phi)
        texts = list(group.iter(SVG + "text"))
        assert len(texts) == 2 and _lines(texts[1]) == ["more"]
        (sign,) = texts[0].findall(SVG + "tspan")
        assert abs(float(sign.get("x")) - px) <= 0.02
        assert abs(float(sign.get("y")) - (py + 0.35 * 14)) <= 0.02
        assert sign.text == ("−" if index == 1 else "+")


# --------------------------------------------------------------------------
# Labels
# --------------------------------------------------------------------------

UNITS = {
    "ascii": ("Abc 1~", 6),
    "accented_latin": ("Café", 5),
    "cjk": ("東京", 4),
    "emoji": ("\U0001f642", 2),
}


@pytest.mark.parametrize("script", sorted(UNITS))
def test_character_units(script):
    text, units = UNITS[script]
    assert _modules()[1].units(text) == units


def _wrap(text, capacity, lines):
    return _modules()[1].wrap_label(text, capacity, lines)


@pytest.mark.parametrize(
    "text,lines", [("abcde fghi", ["abcde fghi"]), ("abcde fghij", ["abcde", "fghij"])]
)
def test_wrapping_at_capacity_and_one_past(text, lines):
    assert _wrap(text, 10, 3) == (lines, False)


def test_word_longer_than_capacity_is_cut_into_pieces():
    assert _wrap("abcdefghijkl", 5, 3) == (["abcde", "fghij", "kl"], False)


def test_truncation_keeps_capacity_minus_two_and_appends_an_ellipsis():
    assert _wrap("abcdefghij klm", 10, 1) == (["abcdefgh…"], True)


@pytest.mark.parametrize(
    "text", ["a  b", "   a b", "a b   "], ids=["double", "leading", "trailing"]
)
def test_spaces_make_no_word(text):
    assert _wrap(text, 10, 3) == (["a b"], False)


def test_long_word_after_a_short_word_is_cut_greedily():
    assert _wrap("ab cdefghij", 6, 3) == (["ab", "cdefgh", "ij"], False)


def test_cut_next_to_a_two_unit_character():
    assert _wrap("abcd東x", 5, 3) == (["abcd", "東x"], False)


def test_truncated_line_ending_in_a_space_keeps_the_space():
    assert _wrap("abcde fg hij", 8, 1) == (["abcde …"], True)


def _label_case(kind, past):
    extra = "x" if past else ""
    if kind == "title":
        return (
            _set(_flywheel(5), ["title"], "t" * 72 + extra),
            "title",
            "LABEL_TRUNCATED",
        )
    if kind == "causal_edge":
        edge_label = ["edges", 0, "label"]
        return (
            _set(_causal(3), edge_label, "e" * 20 + extra),
            "n0->n1",
            "LABEL_TRUNCATED",
        )
    if kind == "centre":
        diagram = _set(_stakeholder(), ["slots", "center_label"], "c" * 12 + extra)
        return diagram, "center_label", "LABEL_WRAPPED"
    diagram, label = _stakeholder(), "r" * 20 + extra
    diagram["slots"]["ring_labels"][0] = label
    diagram["nodes"] = [
        dict(n, group=label) if n["group"] == "Ring 1" else n for n in diagram["nodes"]
    ]
    return diagram, label, "LABEL_TRUNCATED"


LABEL_CASES = [
    (k, p) for k in ("title", "causal_edge", "centre", "ring") for p in (False, True)
]


@pytest.mark.parametrize(
    "kind,past",
    LABEL_CASES,
    ids=[f"{k}-{'past' if p else 'at'}" for k, p in LABEL_CASES],
)
def test_label_kind_at_capacity_and_one_past(skill, kind, past):
    diagram, ref, code = _label_case(kind, past)
    result = _run(skill, _request(diagram))
    found = [check for check in result["checks"] if ref in check["refs"]]
    assert found == ([_check(code, ref)] if past else [])


def test_eight_character_loop_id_stays_on_one_line(skill):
    diagram = _set(_diagram("causal_loop"), ["slots", "loops", 0, "id"], "ABCDEFGH")
    result = _run(skill, _request(diagram))
    assert result["checks"] == []
    assert _text_lines(_root(result), "loop-ABCDEFGH") == ["ABCDEFGH"]


def test_label_of_spaces_draws_no_line_and_gives_no_finding(skill):
    result = _run(skill, _request(_set(_flywheel(5), ["nodes", 2, "label"], "   ")))
    assert result["status"] == "ok" and result["checks"] == []
    text = _group(_root(result), "node-n2").find(SVG + "text")
    assert text is not None and text.findall(SVG + "tspan") == []
    assert _text_lines(_root(result), "node-n2") == []


# --------------------------------------------------------------------------
# Characters
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "char", ["\t", "\n", "\x7f"], ids=["tab", "line_feed", "delete"]
)
def test_control_character_in_a_label_is_illegal(skill, char):
    diagram = _set(_flywheel(5), ["nodes", 1, "label"], f"Node{char}one")
    path = "diagram.nodes[1].label"
    _assert_error(
        _run(skill, _request(diagram)),
        "ILLEGAL_XML_CHARS",
        reason="illegal_character",
        path=path,
    )


@pytest.mark.parametrize("char", ["￾", "\ud800"], ids=["u_fffe", "lone_surrogate"])
def test_character_outside_xml_is_illegal(skill, char):
    diagram = _set(_flywheel(5), ["slots", "center_label"], f"Centre{char}")
    path = "diagram.slots.center_label"
    _assert_error(
        _run(skill, _request(diagram)),
        "ILLEGAL_XML_CHARS",
        reason="illegal_character",
        path=path,
    )


# A lone surrogate appended to each string field of the request. It is rejected
# at the field's character row, or at the earlier row whose closed list, ASCII
# pattern or node reference the value no longer meets.
SURROGATE_TABLE = """
action|flywheel|action|INVALID_REQUEST|unknown_action
spec_version|flywheel|diagram.spec_version|UNSUPPORTED_SPEC_VERSION|unsupported_version
kind|flywheel|diagram.kind|UNKNOWN_KIND|unknown_kind
title|flywheel|diagram.title|ILLEGAL_XML_CHARS|illegal_character
node_id|flywheel|diagram.nodes[0].id|INVALID_REQUEST|invalid_id
node_label|flywheel|diagram.nodes[0].label|ILLEGAL_XML_CHARS|illegal_character
node_group|stakeholder_map|diagram.nodes[0].group|INVALID_REQUEST|unknown_group
edge_from|flywheel|diagram.edges[0].from|UNKNOWN_NODE_REF|unknown_node
edge_to|flywheel|diagram.edges[0].to|UNKNOWN_NODE_REF|unknown_node
edge_sign|causal_loop|diagram.edges[0].sign|INVALID_SIGN|sign_not_plus_or_minus
edge_label|causal_loop|diagram.edges[0].label|ILLEGAL_XML_CHARS|illegal_character
center_label|flywheel|diagram.slots.center_label|ILLEGAL_XML_CHARS|illegal_character
loop_id|causal_loop|diagram.slots.loops[0].id|INVALID_REQUEST|invalid_loop
loop_polarity|causal_loop|diagram.slots.loops[0].polarity|INVALID_REQUEST|invalid_loop
loop_node_id|causal_loop|diagram.slots.loops[0].node_ids[0]|UNKNOWN_NODE_REF|unknown_node
ring_label|stakeholder_map|diagram.slots.ring_labels[1]|ILLEGAL_XML_CHARS|illegal_character
"""
SURROGATE_FIELDS = {
    row.split("|")[0]: row.split("|")[1:] for row in SURROGATE_TABLE.strip().split("\n")
}


@pytest.mark.parametrize("name", list(SURROGATE_FIELDS))
def test_lone_surrogate_in_each_string_field(skill, name):
    kind, field, code, reason = SURROGATE_FIELDS[name]
    keys = field.replace("[", ".").replace("]", "").split(".")
    keys = [int(key) if not key.strip("0123456789") else key for key in keys]
    request = target = _request(_diagram(kind))
    for key in keys[:-1]:
        target = target[key]
    target[keys[-1]] += "\ud800"
    _assert_error(_run(skill, request), code, reason=reason, path=field)


CONTENT = [" ", " ", "\u0085"]


@pytest.mark.parametrize(
    "char", CONTENT, ids=["no_break_space", "line_separator", "next_line"]
)
def test_no_break_space_line_separator_and_next_line_are_content(skill, char):
    result = _run(
        skill, _request(_set(_flywheel(5), ["nodes", 1, "label"], f"a{char}b"))
    )
    assert result["status"] == "ok"
    assert _text_lines(_root(result), "node-n1") == [f"a{char}b"]


# --------------------------------------------------------------------------
# The SVG text
# --------------------------------------------------------------------------


def test_svg_parses_and_has_the_root_attributes(skill):
    result = _run(skill, _fixture("flywheel_render_params.json"))
    assert result["svg"].startswith('<?xml version="1.0" encoding="UTF-8"?>\n<svg ')
    assert result["svg"].endswith("</svg>\n")
    root = _root(result)
    assert root.tag == SVG + "svg"
    attributes = {key: root.get(key) for key in ("width", "height", "viewBox", "role")}
    assert attributes == {
        "width": "960",
        "height": "640",
        "viewBox": "0 0 960 640",
        "role": "img",
    }
    assert root.get("font-family") == "Helvetica, Arial, Liberation Sans, sans-serif"
    children = list(root)
    assert [child.tag for child in children[:3]] == [
        SVG + "title",
        SVG + "defs",
        SVG + "rect",
    ]
    assert children[0].text == "demo_bakery — network effects"
    assert children[1].find(SVG + "marker").get("id") == "arrow"
    groups = [child.get("id") for child in children[3:]]
    assert groups == ["title", "rings", "edges", "nodes", "center", "loops"]


def test_title_element_falls_back_to_the_kind_name(skill):
    root = _root(_run(skill, _fixture("process_flow_render_params.json")))
    assert list(root)[0].text == "process_flow"
    assert "title" not in [child.get("id") for child in root]


def test_nodes_are_drawn_in_id_order(skill):
    root = _root(_run(skill, _fixture("flywheel_render_params.json")))
    ids = [group.get("id")[len("node-") :] for group in _group(root, "nodes")]
    assert ids == ["newvisits", "quality", "regulars", "volume", "wordofmouth"]
    assert list(_node_rects(root, ids)) == ids


ESCAPES = {"ampersand": ("&", "&amp;"), "less_than": ("<", "&lt;")}
ESCAPES.update(greater_than=(">", "&gt;"), quote=('"', '"'))


@pytest.mark.parametrize("case", sorted(ESCAPES))
def test_text_is_escaped(skill, case):
    char, written = ESCAPES[case]
    diagram = _set(_flywheel(5), ["nodes", 0, "label"], f"R{char}D")
    result = _run(skill, _request(_set(diagram, ["title"], f"T{char}U")))
    assert f"R{written}D" in result["svg"] and f"T{written}U" in result["svg"]
    root = _root(result)
    assert _text_lines(root, "node-n0") == [f"R{char}D"]
    assert list(root)[0].text == f"T{char}U"


FORBIDDEN_ELEMENTS = {
    "script",
    "foreignObject",
    "iframe",
    "object",
    "embed",
    "audio",
    "video",
    "canvas",
}


def test_svg_has_no_script_event_attribute_or_href(skill):
    for kind in KINDS:
        for element in _root(
            _run(skill, _fixture(f"{kind}_render_params.json"))
        ).iter():
            assert element.tag.split("}")[-1] not in FORBIDDEN_ELEMENTS
            for name in element.attrib:
                local = name.split("}")[-1]
                assert not local.lower().startswith("on") and local != "href"


# The SVG subset checker of office/docx_renderer, copied from its figures.py as
# committed; the SHA-256 of that file at the copy is kept here.
DOCX_RENDERER_FIGURES_SHA256 = (
    "6c5144d6ba82999ab5019a2c744f75acc408f380c901d65f512acd5d2a764d15"
)

# --- The SVG subset ---------------------------------------------------------

NAME = re.compile(r"[A-Za-z_][A-Za-z0-9._:-]*", re.ASCII)
SPACE = re.compile(r"[\t\n\r ]*", re.ASCII)
REFERENCE = re.compile(r"&(amp|lt|gt|quot|apos|#[0-9]+|#x[0-9A-Fa-f]+);", re.ASCII)
LENGTH = re.compile(r"([0-9]+(\.[0-9]+)?)(px)?", re.ASCII)
NUMBER = r"-?[0-9]+(?:\.[0-9]+)?"
SEPARATOR = r"(?:[\t\n\r ]+|[\t\n\r ]*,[\t\n\r ]*)"
VIEWBOX = re.compile(NUMBER + (SEPARATOR + NUMBER) * 3, re.ASCII)
VIEWBOX_NUMBER = re.compile(NUMBER, re.ASCII)
# XML 1.0's XMLDecl. The package stores the figure as UTF-8, so an encoding name,
# if given, is UTF-8 in any ASCII case.
EQUALS = r"[\t\n\r ]*=[\t\n\r ]*"
DECLARATION = re.compile(
    r"<\?xml[\t\n\r ]+version" + EQUALS + r"""(?:"1\.[0-9]+"|'1\.[0-9]+')"""
    r"(?:[\t\n\r ]+encoding" + EQUALS + r"""(?:"[Uu][Tt][Ff]-8"|'[Uu][Tt][Ff]-8'))?"""
    r"(?:[\t\n\r ]+standalone" + EQUALS + r"""(?:"(?:yes|no)"|'(?:yes|no)'))?"""
    r"[\t\n\r ]*\?>",
    re.ASCII,
)
ENTITIES = {"amp": "&", "lt": "<", "gt": ">", "quot": '"', "apos": "'"}
FORBIDDEN = frozenset(
    "script foreignObject iframe object embed audio video canvas".split(" ")
)
SVG_NAMESPACE = "http://www.w3.org/2000/svg"
LOWER = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz")
URL_TAIL = re.compile(r"url\([\"' ]*", re.ASCII)
Size = Tuple[Decimal, Decimal]
Element = Tuple[str, List[Tuple[str, str]]]


def _local(name: str) -> str:
    return name.rsplit(":", 1)[-1]


def _xml_char(point: int) -> bool:
    return (
        point in (9, 10, 13)
        or 0x20 <= point <= 0xD7FF
        or 0xE000 <= point <= 0xFFFD
        or 0x10000 <= point <= 0x10FFFF
    )


def _has_declaration(text: str) -> bool:
    """Rule 2 on the raw text: a DOCTYPE, an ENTITY, or any <? but the leading declaration."""
    start = len(text) - len(text.lstrip("\t\n\r "))
    leading = text.startswith("<?xml", start) and text[start + 5 : start + 6] in (
        "\t",
        "\n",
        "\r",
        " ",
    )
    position = 0
    while True:
        position = text.find("<", position)
        if position < 0:
            return False
        for opener, closer in (("<!--", "-->"), ("<![CDATA[", "]]>")):
            if text.startswith(opener, position):
                end = text.find(closer, position + len(opener))
                if end < 0:
                    return False
                position = end + len(closer)
                break
        else:
            if text.startswith(("<!DOCTYPE", "<!ENTITY"), position):
                return True
            if text.startswith("<?", position) and not (leading and position == start):
                return True
            position += 1


def _replace(raw: str) -> Optional[str]:
    """The text with the five entity references and numeric references replaced."""
    if "&" not in raw:
        return raw
    parts: List[str] = []
    position = 0
    while True:
        amp = raw.find("&", position)
        if amp < 0:
            parts.append(raw[position:])
            return "".join(parts)
        match = REFERENCE.match(raw, amp)
        if not match:
            return None
        parts.append(raw[position:amp])
        name = match.group(1)
        if name in ENTITIES:
            parts.append(ENTITIES[name])
        else:
            digits = (name[2:] if name[1] == "x" else name[1:]).lstrip("0") or "0"
            point = (
                int(digits, 16 if name[1] == "x" else 10) if len(digits) <= 8 else -1
            )
            if not _xml_char(point):
                return None
            parts.append(chr(point))
        position = match.end()


def _comment(text: str, position: int) -> Optional[int]:
    end = text.find("-->", position + 4)
    body = text[position + 4 : end]
    if end < 0 or "--" in body or body.endswith("-"):
        return None
    return end + 3


def _misc(text: str, position: int) -> Optional[int]:
    """Skip whitespace and comments."""
    while True:
        position = SPACE.match(text, position).end()
        if not text.startswith("<!--", position):
            return position
        position = _comment(text, position)
        if position is None:
            return None


def _tag(text: str, position: int) -> Optional[Tuple[int, Element, bool]]:
    """A start tag at position: (end, (name, attributes), empty), or None."""
    match = NAME.match(text, position + 1)
    if not match:
        return None
    name, position, attributes, seen = match.group(), match.end(), [], set()
    while True:
        gap = SPACE.match(text, position).end()
        if text.startswith("/>", gap) or text.startswith(">", gap):
            empty = text.startswith("/>", gap)
            return gap + (2 if empty else 1), (name, attributes), empty
        key = NAME.match(text, gap)
        if gap == position or not key or key.group() in seen:
            return None
        seen.add(key.group())
        position = SPACE.match(text, key.end()).end()
        if not text.startswith("=", position):
            return None
        position = SPACE.match(text, position + 1).end()
        quote = text[position : position + 1]
        end = text.find(quote, position + 1) if quote in ('"', "'") else -1
        value = _replace(text[position + 1 : end]) if end > 0 else None
        if value is None or "<" in text[position + 1 : end]:
            return None
        attributes.append((key.group(), value))
        position = end + 1


def _style_texts(texts: List[str], spans: List[Tuple[int, int, bool]]) -> List[str]:
    """Texts that break rule 6 exactly when the style elements' own texts do.

    Each style element's text is its parts, texts[start:end]. An outermost one's
    text holds every inner one's, and so each of its @import and url( but one: an
    inner text that ends after url( and only quotes or spaces, for which "url(" stands.
    """
    starts = [0]
    for part in texts:
        starts.append(starts[-1] + len(part))
    stream = "".join(texts)
    ends: Dict[int, int] = {}
    for match in URL_TAIL.finditer(stream.translate(LOWER)):
        for end in range(match.start() + 4, match.end() + 1):
            ends[end] = match.start()
    outer = [stream[starts[a] : starts[b]] for a, b, top in spans if top]
    return outer + ["url(" for a, b, _ in spans if ends.get(starts[b], -1) >= starts[a]]


def _parse(text: str) -> Optional[Tuple[List[Element], List[str]]]:
    """Rule 1: the elements in document order, and the style texts for rule 6."""
    position = SPACE.match(text, 0).end()
    if text.startswith("<?xml", position):
        declaration = DECLARATION.match(text, position)
        position = declaration.end() if declaration else None
    position = None if position is None else _misc(text, position)
    if (
        position is None
        or not text.startswith("<", position)
        or text.startswith("<!", position)
    ):
        return None
    elements: List[Element] = []
    stack: List[str] = []
    texts: List[str] = []
    # Open style elements: depth and first part; closed ones: parts and outermost.
    open_styles: List[Tuple[int, int]] = []
    spans: List[Tuple[int, int, bool]] = []
    while True:
        if text.startswith("</", position):
            match = NAME.match(text, position + 2)
            if not match or not stack or match.group() != stack[-1]:
                return None
            position = SPACE.match(text, match.end()).end()
            if not text.startswith(">", position):
                return None
            position += 1
            stack.pop()
            if open_styles and open_styles[-1][0] == len(stack):
                start = open_styles.pop()[1]
                spans.append((start, len(texts), not open_styles))
        elif text.startswith("<!--", position):
            position = _comment(text, position)
            if position is None:
                return None
        elif text.startswith("<![CDATA[", position):
            end = text.find("]]>", position + 9)
            if end < 0:
                return None
            if open_styles:
                texts.append(text[position + 9 : end])
            position = end + 3
        elif text.startswith("<", position):
            found = _tag(text, position)
            if found is None:
                return None
            position, element, empty = found
            elements.append(element)
            if not empty:
                if _local(element[0]) == "style":
                    open_styles.append((len(stack), len(texts)))
                stack.append(element[0])
        else:
            end = text.find("<", position)
            chunk = text[position:end] if end >= 0 else ""
            data = _replace(chunk)
            if end < 0 or data is None or "]]>" in chunk:
                return None
            if open_styles:
                texts.append(data)
            position = end
        if not stack:
            break
    if _misc(text, position) != len(text):
        return None
    return elements, _style_texts(texts, spans)


def _size(attributes: Dict[str, str]) -> Optional[Size]:
    """Rule 7: width and height, or else the viewBox's third and fourth numbers."""
    width, height = LENGTH.fullmatch(attributes.get("width", "")), LENGTH.fullmatch(
        attributes.get("height", "")
    )
    if width and height:
        size = (Decimal(width.group(1)), Decimal(height.group(1)))
        if size[0] > 0 and size[1] > 0:
            return size
    view = attributes.get("viewBox", "")
    if VIEWBOX.fullmatch(view):
        numbers = [Decimal(match.group()) for match in VIEWBOX_NUMBER.finditer(view)]
        if numbers[2] > 0 and numbers[3] > 0:
            return numbers[2], numbers[3]
    return None


def _external(value: str) -> bool:
    """Rule 6: some url( is not followed, after quotes and spaces, by #."""
    folded = value.translate(LOWER)
    return any(folded[m.end() : m.end() + 1] != "#" for m in URL_TAIL.finditer(folded))


def check_svg(text: str) -> Tuple[Optional[str], Optional[Size]]:
    """The first subset rule the SVG text breaks (or None), and its size."""
    if _has_declaration(text):
        return "declaration", None
    parsed = _parse(text)
    if parsed is None:
        return "not_xml", None
    elements, styles = parsed
    root_name, root = elements[0][0], dict(elements[0][1])
    prefix = root_name.rsplit(":", 1)[0] if ":" in root_name else None
    namespace = root.get("xmlns" if prefix is None else f"xmlns:{prefix}")
    if _local(root_name) != "svg" or namespace != SVG_NAMESPACE:
        return "root_not_svg", None
    if any(_local(name) in FORBIDDEN for name, _ in elements):
        return "forbidden_element", None
    pairs = [pair for _, attributes in elements for pair in attributes]
    if any(_local(key).translate(LOWER).startswith("on") for key, _ in pairs):
        return "event_attribute", None
    hrefs = [value for key, value in pairs if _local(key) == "href"]
    imports = any("@import" in style.translate(LOWER) for style in styles)
    values = [value for _, value in pairs] + styles
    if (
        imports
        or any(not value.startswith("#") for value in hrefs)
        or any(map(_external, values))
    ):
        return "external_reference", None
    size = _size(root)
    return (None, size) if size is not None else ("no_size", None)


def svg_reason(text: str) -> Optional[str]:
    """The reason an SVG text is outside the subset, or None when it is inside."""
    return check_svg(text)[0]


def test_svg_passes_the_document_renderer_figure_rules(skill):
    for kind in KINDS:
        result = _run(skill, _fixture(f"{kind}_render_params.json"))
        assert svg_reason(result["svg"]) is None, kind


def test_two_renders_are_byte_identical(skill):
    for kind in KINDS:
        params = _fixture(f"{kind}_render_params.json")
        assert _canonical(_run(skill, params)) == _canonical(_run(skill, params))


def test_sha256_and_bytes_match_the_svg(skill):
    for kind in KINDS:
        result = _run(skill, _fixture(f"{kind}_render_params.json"))
        data = result["svg"].encode("utf-8")
        assert result["sha256"] == hashlib.sha256(data).hexdigest()
        assert result["bytes"] == len(data) and result["media_type"] == "image/svg+xml"


# --------------------------------------------------------------------------
# Booleans and numbers where an integer is expected
# --------------------------------------------------------------------------

BOOLEAN_PLACES = {
    "size.width": (lambda: _flywheel(5, size=(960, 640)), ["size", "width"]),
    "size.height": (lambda: _flywheel(5, size=(960, 640)), ["size", "height"]),
    "slots.rings": (_stakeholder, ["slots", "rings"]),
}


@pytest.mark.parametrize("field", sorted(BOOLEAN_PLACES))
def test_boolean_is_rejected_where_an_integer_is_expected(skill, field):
    build, path = BOOLEAN_PLACES[field]
    result = _run(skill, _request(_set(build(), path, True)))
    _assert_error(
        result, "INVALID_REQUEST", reason="wrong_type", path=f"diagram.{field}"
    )


@pytest.mark.parametrize(
    "width",
    [960.5, 960.0, json.loads("9.6e2")],
    ids=["fraction", "integral_960.0", "exponent_9.6e2"],
)
def test_size_written_with_a_fraction_or_an_exponent_is_not_an_integer(skill, width):
    diagram = _set(_flywheel(5), ["size"], {"width": width, "height": 640})
    result = _run(skill, _request(diagram))
    _assert_error(
        result, "INVALID_SIZE", reason="size_not_integer", path="diagram.size"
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
    assert manifest["category"] == "creative" and manifest["origin"] == "ao_defined"
    for key in ("serves_dwa", "env_vars", "requirements", "output"):
        assert key not in manifest
    assert manifest["issuer"] == ISSUER and manifest["trust_tier"] == "L0"
    assert manifest["norm_version"] == NORM_VERSION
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
    render = _validator("output.schema.json").schema["oneOf"][0]["properties"]
    assert set(manifest["outputs"]) == set(render)


def test_manifest_constant_matches_manifest_yaml(skill, manifest):
    constant = _modules()[0].MANIFEST
    assert constant == {key: manifest[key] for key in ("name", "version", "parameters")}
    assert skill.manifest == constant


def test_params_fixtures_pass_parameter_validation(skill):
    assert len(PARAMS_FIXTURES) == 8
    for name in PARAMS_FIXTURES:
        assert skill.validate_params(_fixture(name)) is True


def test_skill_loader_loads_the_bundle():
    from skill_assay.core.loader import SkillLoader

    assert SkillLoader.load_skill(REGISTRY_ID)["manifest"]["name"] == REGISTRY_ID


def test_card_issuer_matches_the_manifest(manifest):
    card = _load_json(BUNDLE_DIR, "card.json")
    assert card["issuer"] == manifest["issuer"] and card["ui_schema"]["type"] == "card"


def test_card_sample_equals_the_output_of_its_fixture(skill):
    sample = _fixture("card_ui_samples.json")
    assert sample == _run(skill, _fixture("flywheel_render_params.json"))
    for field in _load_json(BUNDLE_DIR, "card.json")["ui_schema"]["fields"]:
        value = sample
        for key in field["key"].split("."):
            value = value[key]


RUNTIME_MODULES = ("skill.py", "layout.py", "svg.py")
IMPORTS = {"decimal", "hashlib", "re", "typing", "skill_assay.core.base_skill"}
# The bundle's own modules, which skill.py imports by their full name.
OWN = "skills.creative.diagram_renderer."
CONTEXT_NAMES = {"getcontext", "setcontext", "localcontext"}
CONTEXT_NAMES |= {"DefaultContext", "BasicContext", "ExtendedContext"}
UNICODE_METHODS = {"lower", "upper", "casefold", "title", "swapcase", "capitalize"}
UNICODE_METHODS |= {
    "isdigit",
    "isnumeric",
    "isalpha",
    "isalnum",
    "isspace",
    "splitlines",
}
CLOCK = {
    "now",
    "today",
    "utcnow",
    "time",
    "perf_counter",
    "monotonic",
    "strftime",
    "strptime",
}
CONTEXT_FIELDS = {
    "prec",
    "rounding",
    "Emin",
    "Emax",
    "capitals",
    "clamp",
    "flags",
    "traps",
}


def _source_problems(tree):
    """The source rules this test checks, as a list of problems found in one module."""
    problems = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, (float, complex)):
            problems.append("float constant")
        if isinstance(node, ast.Name) and node.id in {"float", "open"} | CONTEXT_NAMES:
            problems.append(node.id)
        if isinstance(node, ast.Attribute) and node.attr in CONTEXT_NAMES | CLOCK | {
            "fromisoformat"
        }:
            problems.append(node.attr)
        if isinstance(node, (ast.Import, ast.ImportFrom)) and not getattr(
            node, "level", 0
        ):
            names = (
                [a.name for a in node.names]
                if isinstance(node, ast.Import)
                else [node.module]
            )
            names = [name for name in names if not name.startswith(OWN)]
            problems += [f"import {name}" for name in names if name not in IMPORTS]
        if not isinstance(node, ast.Call):
            continue
        func = node.func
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
    "c = getcontext()": "getcontext",
    "d = date.fromisoformat(s)": "fromisoformat",
    "t = clock.now()": "now",
    "import math": "import math",
    "h = open(p)": "open",
    "c = Context(prec=34)": "Context without every field",
    "m = re.fullmatch('a', s)": "re.fullmatch without re.ASCII",
    "w = s.split()": "split() without an argument",
    "u = s.lower()": "lower",
    "v = s.splitlines()": "splitlines",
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

from skills.creative.diagram_renderer.skill import DiagramRendererSkill

skill = DiagramRendererSkill()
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
    assert len(plain.stdout.splitlines()) == 8
    assert altered.stdout == plain.stdout
