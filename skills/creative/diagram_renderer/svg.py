"""The SVG template: fixed elements in a fixed order, with request text escaped by one rule."""

from decimal import ROUND_HALF_EVEN, Decimal
from typing import Any, Dict, List

from .layout import CONTEXT

HUNDREDTH = Decimal("0.01")
DECLARATION = '<?xml version="1.0" encoding="UTF-8"?>'
FONTS = "Helvetica, Arial, Liberation Sans, sans-serif"
LINE, NODE, RING, ACCENT = "#334155", "#f1f5f9", "#94a3b8", "#0f766e"
MARKER = (
    '<defs><marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8"'
    ' markerHeight="8" orient="auto"><path d="M 0 0 L 10 5 L 0 10 z"'
    f' fill="{LINE}"/></marker></defs>'
)
STROKE = f'fill="none" stroke="{LINE}" stroke-width="2" marker-end="url(#arrow)"'


def coordinate(value: Any) -> str:
    """Two fixed decimals, rounded half to even; zero is written 0.00 and no exponent."""
    rounded = Decimal(value).quantize(
        HUNDREDTH, rounding=ROUND_HALF_EVEN, context=CONTEXT
    )
    return "0.00" if rounded == 0 else format(rounded, "f")


def escape(text: str) -> str:
    """Text content: & < > become &amp; &lt; &gt;."""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _text(block: Dict[str, Any]) -> str:
    weight = ' font-weight="bold"' if block["bold"] else ""
    x = coordinate(block["x"])
    spans = "".join(
        f'<tspan x="{x}" y="{coordinate(y)}">{escape(line)}</tspan>'
        for line, y in zip(block["lines"], block["ys"])
    )
    head = f'<text font-size="{block["font"]}"{weight} fill="{block["fill"]}"'
    return f'{head} text-anchor="middle">{spans}</text>'


def _circle(x: Any, y: Any, radius: Any, style: str) -> str:
    centre = f'cx="{coordinate(x)}" cy="{coordinate(y)}" r="{coordinate(radius)}"'
    return f"<circle {centre} {style}/>"


def _group(name: str, items: List[str]) -> List[str]:
    if not items:
        return [f'<g id="{name}"></g>']
    return [f'<g id="{name}">', *items, "</g>"]


def _path(edge: Dict[str, Any]) -> str:
    points = [f"{coordinate(x)} {coordinate(y)}" for x, y in edge["points"]]
    if edge["curve"]:
        return f"M {points[0]} Q {points[1]} {points[2]}"
    return f"M {points[0]} L {points[1]}"


def render_svg(plan: Dict[str, Any]) -> str:
    """The SVG text of a planned diagram, ending with a line feed."""
    width, height = plan["width"], plan["height"]
    root = f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}"'
    root += f' viewBox="0 0 {width} {height}" role="img" font-family="{FONTS}">'
    title = plan["kind"] if plan["heading"] is None else escape(plan["heading"])
    lines = [DECLARATION, root, f"<title>{title}</title>", MARKER]
    lines.append(
        f'<rect x="0" y="0" width="{width}" height="{height}" fill="#ffffff"/>'
    )
    if plan["title"]:
        lines.append(f'<g id="title">{_text(plan["title"])}</g>')
    cx, cy = plan["centre"]
    rings = []
    for ring in plan["rings"]:
        dash = f'fill="none" stroke="{RING}" stroke-width="1.5" stroke-dasharray="6 4"'
        circle = _circle(cx, cy, ring["radius"], dash)
        rings.append(f'<g id="ring-{ring["number"]}">{circle}{_text(ring["text"])}</g>')
    lines += _group("rings", rings)
    edges = []
    for edge in plan["edges"]:
        texts = "".join(_text(text) for text in edge["texts"])
        edges.append(f'<g><path d="{_path(edge)}" {STROKE}/>{texts}</g>')
    lines += _group("edges", edges)
    nodes = []
    for node in plan["nodes"]:
        (x, y), (w, h) = node["corner"], node["size"]
        place = f'x="{coordinate(x)}" y="{coordinate(y)}"'
        box = f'{place} width="{coordinate(w)}" height="{coordinate(h)}" rx="8" ry="8"'
        rect = f'<rect {box} fill="{NODE}" stroke="{LINE}" stroke-width="1.5"/>'
        nodes.append(f'<g id="node-{node["id"]}">{rect}{_text(node["text"])}</g>')
    lines += _group("nodes", nodes)
    center = []
    if plan["disc"] is not None:
        center.append(
            _circle(
                cx,
                cy,
                plan["disc"],
                f'fill="#ffffff" stroke="{ACCENT}" stroke-width="2"',
            )
        )
    if plan["center"] is not None:
        center.append(_text(plan["center"]))
    lines += _group("center", center)
    loops = []
    for loop in plan["loops"]:
        x, y = loop["centre"]
        circle = _circle(x, y, 16, f'fill="#ffffff" stroke="{ACCENT}" stroke-width="2"')
        loops.append(f'<g id="loop-{loop["id"]}">{circle}{_text(loop["text"])}</g>')
    lines += _group("loops", loops)
    lines.append("</svg>")
    return "\n".join(lines) + "\n"
