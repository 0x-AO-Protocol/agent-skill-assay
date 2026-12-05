"""The OOXML parts of the package, written from fixed templates."""

from typing import Any, Dict, Iterable, Iterator, List, Optional, Tuple

DECLARATION = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\r\n'
PACKAGE = "http://schemas.openxmlformats.org/package/2006"
OFFICE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
MAIN = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
DRAWING = "http://schemas.openxmlformats.org/drawingml/2006"
WORD = "application/vnd.openxmlformats-officedocument.wordprocessingml"
SVG_BLIP = "http://schemas.microsoft.com/office/drawing/2016/SVG/main"
NAMESPACES = (
    f'xmlns:w="{MAIN}" xmlns:r="{OFFICE}" xmlns:wp="{DRAWING}/wordprocessingDrawing" '
    f'xmlns:a="{DRAWING}/main" xmlns:pic="{DRAWING}/picture" xmlns:asvg="{SVG_BLIP}"'
)
SVG_EXTENSION = "{96DAC541-7B7A-43D3-8B79-37D633B846F1}"
SECTION = (
    '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1440" '
    'w:right="1440" w:bottom="1440" w:left="1440" w:header="708" w:footer="708" '
    'w:gutter="0"/></w:sectPr>'
)
SETTINGS = (
    f'<w:settings xmlns:w="{MAIN}"><w:defaultTabStop w:val="720"/><w:compat>'
    '<w:compatSetting w:name="compatibilityMode" '
    'w:uri="http://schemas.microsoft.com/office/word" w:val="15"/></w:compat></w:settings>'
)
PACKAGE_RELATIONS = (
    ("rId1", f"{OFFICE}/officeDocument", "word/document.xml"),
    ("rId2", f"{PACKAGE}/relationships/metadata/core-properties", "docProps/core.xml"),
)
OVERRIDES = (
    ("/word/document.xml", f"{WORD}.document.main+xml"),
    ("/word/styles.xml", f"{WORD}.styles+xml"),
    ("/word/numbering.xml", f"{WORD}.numbering+xml"),
    ("/word/settings.xml", f"{WORD}.settings+xml"),
    (
        "/docProps/core.xml",
        "application/vnd.openxmlformats-package.core-properties+xml",
    ),
)
GREY, BOLD, ITALIC = '<w:color w:val="595959"/>', "<w:b/>", "<w:i/>"
# The report preset: style id, name, paragraph properties, run properties, size.
STYLES = (
    ("Title", "Title", "", "", 52),
    ("Subtitle", "Subtitle", "", GREY, 24),
    ("Heading1", "heading 1", '<w:keepNext/><w:outlineLvl w:val="0"/>', BOLD, 32),
    ("Heading2", "heading 2", '<w:keepNext/><w:outlineLvl w:val="1"/>', BOLD, 26),
    ("Heading3", "heading 3", '<w:keepNext/><w:outlineLvl w:val="2"/>', BOLD, 22),
    ("ListParagraph", "List Paragraph", '<w:ind w:left="720"/>', "", 0),
    ("Caption", "caption", "", ITALIC, 18),
    ("Note", "Note", "", GREY, 18),
    ("CalloutInfo", "Callout Info", "2563EB DBEAFE", "", 0),
    ("CalloutWarning", "Callout Warning", "D97706 FEF3C7", "", 0),
    ("KpiLabel", "KPI Label", "", GREY, 18),
    ("KpiValue", "KPI Value", "", BOLD, 36),
    ("KpiDelta", "KPI Delta", "", "", 18),
)
SIDES = ("top", "left", "bottom", "right", "insideH", "insideV")
BORDERS = "".join(
    f'<w:{side} w:val="single" w:sz="4" w:space="0" w:color="auto"/>' for side in SIDES
)
TABLE_STYLE = (
    '<w:style w:type="table" w:styleId="AOTable"><w:name w:val="AO Table"/><w:tblPr>'
    f'<w:tblBorders>{BORDERS}</w:tblBorders><w:tblCellMar><w:left w:w="108" w:type="dxa"/>'
    '<w:right w:w="108" w:type="dxa"/></w:tblCellMar></w:tblPr></w:style>'
)
TABLE_PROPERTIES = (
    '<w:tblPr><w:tblStyle w:val="AOTable"/><w:tblW w:w="5000" w:type="pct"/></w:tblPr>'
)


def _size(half_points: int) -> str:
    return (
        f'<w:sz w:val="{half_points}"/><w:szCs w:val="{half_points}"/>'
        if half_points
        else ""
    )


def _style(style_id: str, name: str, paragraph: str, run: str, size: int) -> str:
    if paragraph and "<" not in paragraph:  # a callout: its border and shading colours
        line, fill = paragraph.split(" ")
        border = f'<w:left w:val="single" w:sz="24" w:space="8" w:color="{line}"/>'
        paragraph = f'<w:pBdr>{border}</w:pBdr><w:shd w:val="clear" w:color="auto" w:fill="{fill}"/>'
    head = (
        f'<w:style w:type="paragraph" w:styleId="{style_id}"><w:name w:val="{name}"/>'
    )
    ppr = f"<w:pPr>{paragraph}</w:pPr>" if paragraph else ""
    rpr = f"<w:rPr>{run}{_size(size)}</w:rPr>" if run or size else ""
    return f'{head}<w:basedOn w:val="Normal"/>{ppr}{rpr}</w:style>'


NORMAL = '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style>'
REPORT_STYLES = NORMAL + "".join(_style(*row) for row in STYLES) + TABLE_STYLE


def escape(text: str) -> str:
    """Text content: & < > become &amp; &lt; &gt;."""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def attribute(text: str) -> str:
    """An attribute value, always double-quoted: the same three and " as &quot;."""
    return escape(text).replace('"', "&quot;")


def lines(text: str) -> str:
    """CR LF and a lone CR become LF."""
    return text.replace("\r\n", "\n").replace("\r", "\n")


def run(
    text: str, bold: bool = False, italic: bool = False, underline: bool = False
) -> str:
    """One run: LF as a line break, TAB as a tab, the rest as preserved text."""
    flags = (BOLD if bold else "") + (ITALIC if italic else "")
    flags += '<w:u w:val="single"/>' if underline else ""
    pieces: List[str] = []
    for number, line in enumerate(lines(text).split("\n")):
        pieces += ["<w:br/>"] if number else []
        for index, part in enumerate(line.split("\t")):
            pieces += ["<w:tab/>"] if index else []
            pieces += (
                [f'<w:t xml:space="preserve">{escape(part)}</w:t>'] if part else []
            )
    body = "".join(pieces) or '<w:t xml:space="preserve"></w:t>'
    return "<w:r>" + (f"<w:rPr>{flags}</w:rPr>" if flags else "") + body + "</w:r>"


def paragraph(content: str, style: str = "", align: str = "", extra: str = "") -> str:
    properties = (f'<w:pStyle w:val="{style}"/>' if style else "") + extra
    properties += f'<w:jc w:val="{align}"/>' if align else ""
    return (
        "<w:p>"
        + (f"<w:pPr>{properties}</w:pPr>" if properties else "")
        + content
        + "</w:p>"
    )


def _table(rows: Iterable[List[str]], count: int, header: bool) -> Iterator[str]:
    """A table in style AOTable: grid columns of floor(9026 / n), the last taking the rest."""
    widths = [9026 // count] * (count - 1) + [9026 - 9026 // count * (count - 1)]
    grid = "".join(f'<w:gridCol w:w="{width}"/>' for width in widths)
    yield f"<w:tbl>{TABLE_PROPERTIES}<w:tblGrid>{grid}</w:tblGrid>"
    for index, row in enumerate(rows):
        marker = "<w:trPr><w:tblHeader/></w:trPr>" if header and index == 0 else ""
        tcs = [
            f'<w:tc><w:tcPr><w:tcW w:w="{w}" w:type="dxa"/></w:tcPr>{c}</w:tc>'
            for w, c in zip(widths, row)
        ]
        yield f"<w:tr>{marker}{''.join(tcs)}</w:tr>"
    yield "</w:tbl>"


def _drawing(number: int, figure: Dict[str, Any]) -> str:
    cx, cy = figure["extents"]
    name = f'id="{number}" name="Figure {number}"'
    descr = (
        "" if figure["alt"] is None else f' descr="{attribute(lines(figure["alt"]))}"'
    )
    extension = ""
    if figure["svg_id"]:
        blip = f'<asvg:svgBlip r:embed="{figure["svg_id"]}"/>'
        extension = f'<a:extLst><a:ext uri="{SVG_EXTENSION}">{blip}</a:ext></a:extLst>'
    shape = f'<a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
    shape += '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>'
    picture = f"<pic:pic><pic:nvPicPr><pic:cNvPr {name}/><pic:cNvPicPr/></pic:nvPicPr>"
    picture += (
        f'<pic:blipFill><a:blip r:embed="{figure["png_id"]}">{extension}</a:blip>'
    )
    picture += f"<a:stretch><a:fillRect/></a:stretch></pic:blipFill><pic:spPr>{shape}</pic:spPr></pic:pic>"
    graphic = f'<a:graphic><a:graphicData uri="{DRAWING}/picture">{picture}</a:graphicData></a:graphic>'
    inline = f'<wp:inline distT="0" distB="0" distL="0" distR="0"><wp:extent cx="{cx}" cy="{cy}"/>'
    inline += f"<wp:docPr {name}{descr}/>{graphic}</wp:inline>"
    return paragraph(f"<w:r><w:drawing>{inline}</w:drawing></w:r>", align="center")


def _caption(block: Dict[str, Any]) -> List[str]:
    return [paragraph(run(block["caption"]), "Caption")] if "caption" in block else []


def _block(block: Dict[str, Any], state: Dict[str, Any]) -> Iterator[str]:
    """The block's XML in order, in pieces of at most one run, item or table row."""
    kind = block["type"]
    if kind == "paragraph":
        flags = ("bold", "italic", "underline")
        yield "<w:p>"
        for r in block["runs"]:
            yield run(r["text"], *[r.get(f, False) for f in flags])
        yield "</w:p>"
    elif kind == "list":
        if block.get("style") == "number":
            state["numbered"] += 1
        number = state["numbered"] if block.get("style") == "number" else 1
        numbering = f'<w:numPr><w:ilvl w:val="0"/><w:numId w:val="{number}"/></w:numPr>'
        for item in block["items"]:
            yield paragraph(run(item), "ListParagraph", extra=numbering)
    elif kind == "table":
        aligns = [column.get("align", "left") for column in block["columns"]]
        texts = [[column["header"] for column in block["columns"]]] + block["rows"]
        rows = (
            [paragraph(run(cell, index == 0), align=a) for cell, a in zip(row, aligns)]
            for index, row in enumerate(texts)
        )
        yield from _table(rows, len(aligns), True)
        yield from _caption(block)
    elif kind == "kpi_tiles":
        styles = (("label", "KpiLabel"), ("value", "KpiValue"), ("delta", "KpiDelta"))
        cells = [
            "".join(paragraph(run(t[k]), s) for k, s in styles if k in t)
            for t in block["tiles"][:6]
        ]
        yield from _table([cells], len(cells), False)
    elif kind == "figure":
        state["figure"] += 1
        yield _drawing(state["figure"], state["figures"][state["figure"] - 1])
        yield from _caption(block)
    elif kind == "callout":
        style = "CalloutInfo" if block["kind"] == "info" else "CalloutWarning"
        yield paragraph(run(block["text"]), style)
    elif kind == "page_break":
        yield '<w:p><w:r><w:br w:type="page"/></w:r></w:p>'
    else:
        yield paragraph(run(block["text"]), "Note")


def _body(document: Dict[str, Any], state: Dict[str, Any]) -> Iterator[str]:
    yield paragraph(run(document["meta"]["title"]), "Title")
    yield paragraph(run(document["meta"]["date"]), "Subtitle")
    for section in document["sections"]:
        if "heading" in section:
            heading = section["heading"]
            yield paragraph(run(heading["text"]), f"Heading{heading['level']}")
        for block in section["blocks"]:
            yield from _block(block, state)


def _numbering(count: int) -> str:
    """Abstract numbering 0 (bullet) and 1 (decimal); num 1 bullets, num 2 on one per numbered list."""
    level = '<w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="%s"/><w:lvlText w:val="%s"/>'
    level += '<w:lvlJc w:val="left"/><w:pPr><w:ind w:left="720" w:hanging="360"/></w:pPr></w:lvl>'
    single = '<w:multiLevelType w:val="singleLevel"/>'
    kinds = (("bullet", "•"), ("decimal", "%1."))
    abstract = "".join(
        f'<w:abstractNum w:abstractNumId="{i}">{single}{level % kind}</w:abstractNum>'
        for i, kind in enumerate(kinds)
    )
    override = '<w:lvlOverride w:ilvl="0"><w:startOverride w:val="1"/></w:lvlOverride>'
    nums = ['<w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num>']
    nums += [
        f'<w:num w:numId="{n}"><w:abstractNumId w:val="1"/>{override}</w:num>'
        for n in range(2, count + 2)
    ]
    return f'<w:numbering xmlns:w="{MAIN}">{abstract}{"".join(nums)}</w:numbering>'


def _relationships(items: Any) -> str:
    relations = "".join(
        f'<Relationship Id="{i}" Type="{t}" Target="{target}"/>'
        for i, t, target in items
    )
    return f'<Relationships xmlns="{PACKAGE}/relationships">{relations}</Relationships>'


def _core(meta: Dict[str, Any], lang: str) -> str:
    namespaces = f'xmlns:cp="{PACKAGE}/metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/"'
    namespaces += ' xmlns:dcterms="http://purl.org/dc/terms/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"'
    stamps = "".join(
        f'<dcterms:{name} xsi:type="dcterms:W3CDTF">{meta["date"]}T00:00:00Z</dcterms:{name}>'
        for name in ("created", "modified")
    )
    title = f"<dc:title>{escape(lines(meta['title']))}</dc:title><dc:language>{lang}</dc:language>"
    return f"<cp:coreProperties {namespaces}>{title}{stamps}</cp:coreProperties>"


def render_document(
    document: Dict[str, Any], figures: List[Dict[str, Any]], limit: int
) -> Optional[List[Tuple[str, bytes]]]:
    """The package parts in their fixed order, as (name, bytes).

    None as soon as the media and the body written so far are longer than the
    limit: the package holds them all, so it is longer too.
    """
    meta = document["meta"]
    lang = meta.get("lang", "en")
    relations = [
        (f"rId{i + 1}", f"{OFFICE}/{n}", f"{n}.xml")
        for i, n in enumerate(("styles", "numbering", "settings"))
    ]
    media = []
    for number, figure in enumerate(figures, start=1):
        figure["png_id"], figure["svg_id"] = f"rId{len(relations) + 1}", ""
        relations.append(
            (figure["png_id"], f"{OFFICE}/image", f"media/image{number}.png")
        )
        media.append((f"word/media/image{number}.png", figure["png"]))
        if figure["svg"] is not None:
            figure["svg_id"] = f"rId{len(relations) + 1}"
            relations.append(
                (figure["svg_id"], f"{OFFICE}/image", f"media/image{number}.svg")
            )
            media.append(
                (f"word/media/image{number}.svg", figure["svg"].encode("utf-8"))
            )
    state = {"figures": figures, "figure": 0, "numbered": 1}
    body, size = [], sum(len(data) for _, data in media)
    for piece in _body(document, state):
        size += len(piece.encode("utf-8"))
        if size > limit:
            return None
        body.append(piece)
    defaults = [
        ("rels", f"{PACKAGE}/relationships+xml"),
        ("xml", "application/xml"),
        ("png", "image/png"),
    ]
    defaults += (
        [("svg", "image/svg+xml")] if any(f["svg"] is not None for f in figures) else []
    )
    types = "".join(
        f'<Default Extension="{e}" ContentType="{t}"/>' for e, t in defaults
    )
    types += "".join(
        f'<Override PartName="{p}" ContentType="{t}"/>' for p, t in OVERRIDES
    )
    fonts = '<w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:cs="Calibri"/>'
    styles = f'<w:styles xmlns:w="{MAIN}"><w:docDefaults><w:rPrDefault><w:rPr>{fonts}{_size(22)}'
    styles += f'<w:lang w:val="{lang}"/></w:rPr></w:rPrDefault></w:docDefaults>{REPORT_STYLES}</w:styles>'
    parts = [
        (
            "[Content_Types].xml",
            f'<Types xmlns="{PACKAGE}/content-types">{types}</Types>',
        ),
        ("_rels/.rels", _relationships(PACKAGE_RELATIONS)),
        ("docProps/core.xml", _core(meta, lang)),
        (
            "word/document.xml",
            f"<w:document {NAMESPACES}><w:body>{''.join(body)}{SECTION}</w:body></w:document>",
        ),
        ("word/styles.xml", styles),
        ("word/numbering.xml", _numbering(state["numbered"] - 1)),
        ("word/settings.xml", SETTINGS),
        ("word/_rels/document.xml.rels", _relationships(relations)),
    ]
    return [
        (name, (DECLARATION + text).encode("utf-8")) for name, text in parts
    ] + media
