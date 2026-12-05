"""Layout of the four diagram kinds.

Every coordinate is computed in decimal arithmetic under one private context and
is rounded only when the SVG text is written. sin and cos are this module's own
series on a 50-digit constant for pi, so no result depends on a floating-point
library.
"""

from decimal import (
    ROUND_FLOOR,
    ROUND_HALF_EVEN,
    Context,
    Decimal,
    DivisionByZero,
    InvalidOperation,
    Overflow,
)
from typing import Any, Dict, List, Optional, Tuple

# Every field is set, so neither the thread's context nor the default context is read.
CONTEXT = Context(
    prec=34,
    rounding=ROUND_HALF_EVEN,
    Emin=-999999,
    Emax=999999,
    capitals=1,
    clamp=0,
    flags=[],
    traps=[InvalidOperation, DivisionByZero, Overflow],
)
C = CONTEXT
PI = Decimal("3.1415926535897932384626433832795028841971693993751")
TWO_PI = C.multiply(2, PI)
HALF_PI = C.divide(PI, 2)
TOP = HALF_PI.copy_negate()
LIMIT = Decimal("1E-36")
ELLIPSIS = "…"
MINUS = "−"
INK, ACCENT = "#0f172a", "#0f766e"
Point = Tuple[Decimal, Decimal]


def number(text: str) -> Decimal:
    return Decimal(text)


def plus(*values: Any) -> Decimal:
    total = Decimal(values[0])
    for value in values[1:]:
        total = C.add(total, value)
    return total


def times(*values: Any) -> Decimal:
    product = Decimal(values[0])
    for value in values[1:]:
        product = C.multiply(product, value)
    return product


def sin(angle: Decimal) -> Decimal:
    """The sine series on the angle reduced to [-pi, pi]."""
    return _series(C.remainder_near(angle, TWO_PI), 1)


def cos(angle: Decimal) -> Decimal:
    """The cosine series on the angle reduced to [-pi, pi]."""
    return _series(C.remainder_near(angle, TWO_PI), 0)


def _series(x: Decimal, first: int) -> Decimal:
    square = C.multiply(x, x)
    term = x if first else Decimal(1)
    total, k = Decimal(0), first
    for _ in range(60):
        if term.copy_abs() < LIMIT:
            break
        total = C.add(total, term)
        term = C.divide(C.multiply(term.copy_negate(), square), (k + 1) * (k + 2))
        k += 2
    return total


def node_angle(index: int, count: int) -> Decimal:
    """Node i of n sits at -pi/2 + 2 pi i / n, clockwise from the top."""
    return C.add(TOP, C.divide(C.multiply(TWO_PI, index), count))


def ring_angle(index: int, count: int) -> Decimal:
    """Node i of the m nodes of a ring sits at -pi/2 + 2 pi (i + 0.5) / m."""
    return C.add(TOP, C.divide(C.multiply(PI, 2 * index + 1), count))


def edge_angle(start: int, end: int, count: int) -> Decimal:
    """The direction in which an edge from node i to node j bows, from the indices."""
    steps = (end - start) % count
    if 2 * steps == count:
        return C.add(node_angle(start, count), HALF_PI)
    turns = 2 * start + steps if 2 * steps < count else 2 * end + count - steps
    return C.add(TOP, C.divide(C.multiply(PI, turns), count))


def units(text: str) -> int:
    """A code point in U+0020 ... U+007E is one unit; every other code point is two."""
    return sum(1 if " " <= char <= "~" else 2 for char in text)


def _prefix(text: str, limit: int) -> str:
    used = 0
    for index, char in enumerate(text):
        used += units(char)
        if used > limit:
            return text[:index]
    return text


def wrap_label(text: str, capacity: int, allowed: int) -> Tuple[List[str], bool]:
    """Wrap words split on U+0020; return the lines and whether the label was cut."""
    pieces: List[str] = []
    for word in text.split(" "):
        while word:
            piece = _prefix(word, capacity)
            pieces.append(piece)
            word = word[len(piece) :]
    lines: List[str] = []
    current, used = "", 0
    for piece in pieces:
        size = units(piece)
        if current and used + 1 + size <= capacity:
            current, used = f"{current} {piece}", used + 1 + size
        else:
            if current:
                lines.append(current)
            current, used = piece, size
    if current:
        lines.append(current)
    if len(lines) <= allowed:
        return lines, False
    kept = lines[:allowed]
    kept[-1] = _prefix(kept[-1], capacity - 2) + ELLIPSIS
    return kept, True


def capacity(width: Decimal, font: int) -> int:
    """floor((box width - 16) / (font size x 0.6)) units."""
    raw = C.divide(C.subtract(width, 16), C.multiply(font, number("0.6")))
    return int(raw.to_integral_value(rounding=ROUND_FLOOR, context=C))


def frame(diagram: Dict[str, Any]) -> Tuple[int, int, Decimal, Decimal, Decimal]:
    """Canvas width and height, the content centre and half the smaller side."""
    size = diagram.get("size") or {"width": 960, "height": 640}
    width, height = size["width"], size["height"]
    top = 72 if "title" in diagram else 40
    half = C.divide(min(width - 80, height - 40 - top), 2)
    return width, height, C.divide(width, 2), C.divide(top + height - 40, 2), half


def box_width(width: int, count: int) -> Decimal:
    return C.divide(width - 80 - 48 * (count - 1), count)


def _bands(diagram: Dict[str, Any], half: Decimal) -> Tuple[Decimal, Decimal]:
    rings = diagram["slots"]["rings"]
    centre = C.divide(half, rings + 1)
    return centre, C.divide(C.subtract(half, centre), rings)


def too_small(diagram: Dict[str, Any]) -> bool:
    """Whether the canvas is too small for the content of the diagram's kind."""
    width, _, _, _, half = frame(diagram)
    kind = diagram["kind"]
    if kind in ("flywheel", "causal_loop"):
        radius = C.subtract(half, 40)
        if radius < 120:
            return True
        centre = C.multiply(2, C.subtract(radius, 120))
        return kind == "flywheel" and capacity(centre, 16) < 8
    if kind == "process_flow":
        return box_width(width, len(diagram["nodes"])) < 100
    centre, band = _bands(diagram, half)
    return band < 56 or capacity(C.multiply(2, centre), 16) < 8


class _Labels:
    """Wraps each label, records how it fared, and gives its lines' positions."""

    def __init__(self) -> None:
        self.records: List[Tuple[str, List[str], bool]] = []

    def block(
        self,
        ref: Optional[str],
        text: str,
        point: Point,
        box: Any,
        font: int,
        allowed: int,
        **style: Any,
    ) -> Dict[str, Any]:
        lines, cut = wrap_label(text, capacity(Decimal(box), font), allowed)
        if ref is not None:
            self.records.append((ref, lines, cut))
        step, lift = times(number("1.2"), font), times(number("0.35"), font)
        middle = C.divide(len(lines) - 1, 2)
        ys = [
            plus(point[1], C.multiply(C.subtract(k, middle), step), lift)
            for k in range(len(lines))
        ]
        bold = style.get("bold", False)
        return {
            "x": point[0],
            "ys": ys,
            "lines": lines,
            "font": font,
            "bold": bold,
            "fill": style.get("fill", INK),
        }


def _along(
    points: List[Point], weights: Tuple[str, str, str], angle: Decimal, offset: int
) -> Point:
    """A point of the quadratic curve, moved along (cos angle, sin angle)."""
    x = plus(*(times(number(w), p[0]) for w, p in zip(weights, points)))
    y = plus(*(times(number(w), p[1]) for w, p in zip(weights, points)))
    return plus(x, times(offset, cos(angle))), plus(y, times(offset, sin(angle)))


def _curve(start: Point, end: Point, angle: Decimal) -> List[Point]:
    """Clip the centre line at both 220 x 64 boxes, shorten it by 4, and bow it."""
    dx, dy = C.subtract(end[0], start[0]), C.subtract(end[1], start[1])
    length = C.sqrt(C.add(C.multiply(dx, dx), C.multiply(dy, dy)))
    ux, uy = C.divide(dx, length), C.divide(dy, length)
    limits = [C.divide(110, dx.copy_abs())] if dx != 0 else []
    limits += [C.divide(32, dy.copy_abs())] if dy != 0 else []
    exit_ = min(limits)
    first = (
        plus(start[0], times(exit_, dx), times(4, ux)),
        plus(start[1], times(exit_, dy), times(4, uy)),
    )
    last = (
        C.subtract(end[0], plus(times(exit_, dx), times(4, ux))),
        C.subtract(end[1], plus(times(exit_, dy), times(4, uy))),
    )
    bow = times(number("0.15"), length)
    middle = (
        C.divide(C.add(start[0], end[0]), 2),
        C.divide(C.add(start[1], end[1]), 2),
    )
    control = (
        plus(middle[0], times(bow, cos(angle))),
        plus(middle[1], times(bow, sin(angle))),
    )
    return [first, control, last]


def _ordered(edges: List[Dict[str, Any]]) -> List[Tuple[int, Dict[str, Any]]]:
    return sorted(
        enumerate(edges), key=lambda item: (item[1]["from"], item[1]["to"], item[0])
    )


def plan_layout(diagram: Dict[str, Any]) -> Dict[str, Any]:
    """Every element of the drawing, with its coordinates, and every label's lines."""
    width, height, cx, cy, half = frame(diagram)
    kind, nodes = diagram["kind"], diagram["nodes"]
    edges, slots = diagram.get("edges", []), diagram.get("slots", {})
    labels = _Labels()
    plan: Dict[str, Any] = {
        "width": width,
        "height": height,
        "kind": kind,
        "title": None,
    }
    plan.update(rings=[], edges=[], nodes=[], loops=[], labels=labels.records)
    plan.update(centre=(cx, cy), disc=None, center=None, heading=diagram.get("title"))
    if "title" in diagram:
        plan["title"] = labels.block(
            "title", diagram["title"], (cx, Decimal(44)), width - 80, 20, 1, bold=True
        )
    centres: Dict[str, Point] = {}
    if kind in ("flywheel", "causal_loop"):
        radius = C.subtract(half, 40)
        for index, node in enumerate(nodes):
            angle = node_angle(index, len(nodes))
            centres[node["id"]] = (
                plus(cx, times(radius, cos(angle))),
                plus(cy, times(radius, sin(angle))),
            )
        _ring_edges(plan, labels, nodes, edges, centres)
        if kind == "flywheel":
            box = C.multiply(2, C.subtract(radius, 120))
            text = labels.block(
                "center_label",
                slots["center_label"],
                (cx, cy),
                box,
                16,
                3,
                bold=True,
                fill=ACCENT,
            )
            plan["center"] = text
        _loops(plan, labels, slots.get("loops", []), centres, (cx, cy))
        size = (Decimal(220), Decimal(64), 14, 3)
    elif kind == "process_flow":
        box = box_width(width, len(nodes))
        for index, node in enumerate(nodes):
            left = plus(40, times(index, C.add(box, 48)))
            centres[node["id"]] = (plus(left, C.divide(box, 2)), cy)
        _arrows(plan, labels, nodes, edges, centres, box, cy)
        size = (box, Decimal(64), 14, 3)
    else:
        _stakeholder(plan, labels, diagram, centres, (cx, cy), half)
        size = (Decimal(140), Decimal(48), 12, 2)
    box_w, box_h, font, allowed = size
    for node in sorted(nodes, key=lambda item: item["id"]):
        x, y = centres[node["id"]]
        corner = (C.subtract(x, C.divide(box_w, 2)), C.subtract(y, C.divide(box_h, 2)))
        text = labels.block(node["id"], node["label"], (x, y), box_w, font, allowed)
        plan["nodes"].append(
            {"id": node["id"], "corner": corner, "size": (box_w, box_h), "text": text}
        )
    return plan


def _ring_edges(plan, labels, nodes, edges, centres) -> None:
    index = {node["id"]: position for position, node in enumerate(nodes)}
    for _, edge in _ordered(edges):
        start, end = index[edge["from"]], index[edge["to"]]
        angle = edge_angle(start, end, len(nodes))
        points = _curve(centres[edge["from"]], centres[edge["to"]], angle)
        texts = []
        if "sign" in edge:
            sign = "+" if edge["sign"] == "+" else MINUS
            spot = _along(points, ("0.04", "0.32", "0.64"), angle, 12)
            texts.append(labels.block(None, sign, spot, 64, 14, 1, bold=True))
        if "label" in edge:
            spot = _along(points, ("0.25", "0.5", "0.25"), angle, 14)
            ref = f"{edge['from']}->{edge['to']}"
            texts.append(labels.block(ref, edge["label"], spot, 160, 12, 1))
        plan["edges"].append({"points": points, "curve": True, "texts": texts})


def _arrows(plan, labels, nodes, edges, centres, box, cy) -> None:
    supplied = {(edge["from"], edge["to"]): edge for edge in edges}
    pairs = [{"from": a["id"], "to": b["id"]} for a, b in zip(nodes, nodes[1:])]
    half = C.divide(box, 2)
    for _, pair in _ordered(pairs):
        start = C.add(C.add(centres[pair["from"]][0], half), 4)
        end = C.subtract(C.subtract(centres[pair["to"]][0], half), 4)
        texts = []
        edge = supplied.get((pair["from"], pair["to"]), {})
        if "label" in edge:
            spot = (C.divide(C.add(start, end), 2), C.subtract(cy, number("14.2")))
            ref = f"{pair['from']}->{pair['to']}"
            texts.append(labels.block(ref, edge["label"], spot, box, 12, 1))
        plan["edges"].append(
            {"points": [(start, cy), (end, cy)], "curve": False, "texts": texts}
        )


def _loops(plan, labels, loops, centres, centre) -> None:
    for loop in sorted(loops, key=lambda item: item["id"]):
        points = [centres[node_id] for node_id in loop["node_ids"]]
        mean = [
            C.divide(plus(*(p[axis] for p in points)), len(points)) for axis in (0, 1)
        ]
        spot = (
            C.divide(C.add(mean[0], centre[0]), 2),
            C.divide(C.add(mean[1], centre[1]), 2),
        )
        text = labels.block(
            loop["id"], loop["id"], spot, 64, 10, 1, bold=True, fill=ACCENT
        )
        plan["loops"].append({"id": loop["id"], "centre": spot, "text": text})


def _stakeholder(plan, labels, diagram, centres, centre, half) -> None:
    slots, (cx, cy) = diagram["slots"], centre
    disc, band = _bands(diagram, half)
    for ring, label in enumerate(slots["ring_labels"], start=1):
        outer = plus(disc, times(band, ring))
        middle = C.subtract(outer, C.divide(band, 2))
        members = [node for node in diagram["nodes"] if node["group"] == label]
        for index, node in enumerate(members):
            angle = ring_angle(index, len(members))
            centres[node["id"]] = (
                plus(cx, times(middle, cos(angle))),
                plus(cy, times(middle, sin(angle))),
            )
        text = labels.block(label, label, (cx, C.subtract(cy, middle)), 160, 12, 1)
        plan["rings"].append({"number": ring, "radius": outer, "text": text})
    text = labels.block(
        "center_label",
        slots["center_label"],
        centre,
        times(2, disc),
        16,
        3,
        bold=True,
        fill=ACCENT,
    )
    plan.update(disc=disc, center=text)
