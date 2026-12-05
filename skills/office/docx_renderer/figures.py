"""Figure content: the SVG subset checker, the PNG structure check and the extents."""

import re
from decimal import (
    ROUND_FLOOR,
    Context,
    Decimal,
    DivisionByZero,
    InvalidOperation,
    Overflow,
)
from typing import Dict, List, Optional, Tuple

from .container import crc32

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


# --- PNG -------------------------------------------------------------------

SIGNATURE = b"\x89PNG\r\n\x1a\n"
# A 1 x 1 light-grey 8-bit greyscale PNG.
PLACEHOLDER_PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108000000003a7e9b55"
    "0000000a4944415478da63b80c0000d500d474b6564b0000000049454e44ae426082"
)


def png_size(data: bytes) -> Optional[Tuple[int, int]]:
    """Width and height when an IHDR chunk of 13 bytes stands right after the signature."""
    if data[:8] != SIGNATURE or data[8:16] != b"\x00\x00\x00\x0dIHDR" or len(data) < 24:
        return None
    return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")


def png_reason(data: bytes) -> Optional[str]:
    """None for a PNG of valid chunk structure, else "png_structure"."""
    if data[:8] != SIGNATURE:
        return "png_structure"
    position, kinds, length = 8, [], 0
    while position < len(data):
        if kinds and kinds[-1] == b"IEND" or position + 12 > len(data):
            return "png_structure"
        length = int.from_bytes(data[position : position + 4], "big")
        kind, end = data[position + 4 : position + 8], position + 12 + length
        letters = all(65 <= code <= 90 or 97 <= code <= 122 for code in kind)
        if end > len(data) or not letters:
            return "png_structure"
        if crc32(data[position + 4 : end - 4]) != int.from_bytes(
            data[end - 4 : end], "big"
        ):
            return "png_structure"
        if not kinds and (kind != b"IHDR" or length != 13):
            return "png_structure"
        kinds.append(kind)
        position = end
    if not kinds or kinds[-1] != b"IEND" or length != 0 or b"IDAT" not in kinds:
        return "png_structure"
    return None


# --- Extents ---------------------------------------------------------------

# An SVG of at most 2,000,000 characters holds no number of more digits; the
# width in EMU adds at most 7. Every field is set, so neither the thread's
# context nor the default context is read.
DIGITS = 2000007
FIGURE_CONTEXT = Context(
    prec=DIGITS,
    rounding=ROUND_FLOOR,
    Emin=-DIGITS,
    Emax=DIGITS,
    capitals=1,
    clamp=0,
    flags=[],
    traps=[InvalidOperation, DivisionByZero, Overflow],
)
TEXT_WIDTH = 5731510


def extents(width_pct: int, size: Tuple[object, object]) -> Tuple[str, str]:
    """Width and height in EMU, as decimal text: floor(width x h / w) in integers."""
    context = FIGURE_CONTEXT
    width = TEXT_WIDTH * width_pct // 100
    w, h = Decimal(size[0]), Decimal(size[1])
    places = max(0, -w.as_tuple().exponent, -h.as_tuple().exponent)
    scaled_w, scaled_h = context.scaleb(w, places), context.scaleb(h, places)
    height = context.divide_int(context.multiply(width, scaled_h), scaled_w)
    return format(Decimal(width), "f"), format(height, "f")
