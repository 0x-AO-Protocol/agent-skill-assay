# Docx Renderer (`office/docx_renderer`)

This skill renders a JSON **document model** to a Word (.docx) package and
returns the package bytes as base64 text. You write the content once as a
model (meta, sections, blocks); the skill writes the package by fixed templates,
so the same request always returns the same bytes. Figures arrive as content:
SVG text within a fixed subset, and a PNG as base64. The skill makes no model
call and writes no file.

## When to use it

- A recurring report needs a Word file: headings, paragraphs, lists, tables,
  KPI tiles, figures, callouts, page breaks and notes.
- A figure comes from `creative/diagram_renderer`: pass its `svg` as the `svg`
  of a `figure` block. A change report from `compliance/regulation_watch` is a
  document of this model: pass its `report` as the `document`.

## When not to use it

Not for editing an existing Word file, for tracked changes, or for layouts
beyond the report preset. For a one-off answer in a chat, text is enough.

## The request

- `{"action": "list_blocks"}` returns the block catalogue; no other key.
- `{"action": "validate" | "render", "document": {...}}` checks the document;
  `render` also returns the package.

The document (model version `"1"`):

- `model_version`: the string `"1"`.
- `meta`: `title` (1 to 300 characters), `date` (`YYYY-MM-DD`, a day of the
  calendar, written into the package as given), and optionally `lang`
  (`[a-z]{2,3}` with an optional `-` and two capital ASCII letters; default
  `en`).
- `style` (optional): an object that may be empty; its only key, `preset`, is
  optional, and `"report"` is its only value and its default.
- `sections`: 1 to 200 sections, each `{"heading"?, "blocks"}`; a heading is
  `{"level", "text"}` with `level` a JSON integer 1, 2 or 3 written without a
  fraction or an exponent, and `text` 1 to 300 characters; `blocks` holds 0 to
  500 blocks.

| Block `type` | Fields |
| :-- | :-- |
| `paragraph` | `runs`: 1 to 500 of `{"text", "bold", "italic", "underline"}`; `text` 0 to 100,000 characters; the flags are booleans |
| `list` | `items`: 1 to 1,000 strings of 1 to 10,000 characters; `style` `bullet` (default) or `number` |
| `table` | `columns`: 1 to 20 of `{"header", "align"}` (`header` 0 to 300 characters, `align` `left`, `center` or `right`); `rows`: 0 to 2,000 arrays of strings of 0 to 10,000 characters, as many as the columns; `caption` 1 to 300 characters |
| `kpi_tiles` | `tiles`: 1 to 50 of `{"label", "value", "delta"}`, each 1 to 100 characters; the first 6 are drawn |
| `figure` | `svg` and/or `png_base64` (at least one); `caption` 1 to 300 characters; `width_pct` a JSON integer 10 to 100 written without a fraction or an exponent (default 100); `alt` 1 to 500 characters |
| `callout` | `kind` `info` or `warning`; `text` 1 to 10,000 characters |
| `page_break` | no other field |
| `note` | `text` 1 to 10,000 characters |

Optional keys: `bold`, `italic` and `underline` of a run (default `false`),
`style` of a list, `align` of a column (default `left`), `caption` of a table,
`delta` of a tile, and `caption`, `width_pct` and `alt` of a figure. Every other
key in the table is required, except that a figure needs only one of `svg` and
`png_base64`.

Every string may hold only characters that XML 1.0 allows: U+0009, U+000A,
U+000D, U+0020 to U+D7FF, U+E000 to U+FFFD and U+10000 to U+10FFFF; a lone
surrogate is not allowed. U+007F to U+009F, U+00A0 and U+2028 are ordinary
content. In text written as runs, CR LF and a lone CR become a line feed, a line
feed becomes a line break and a tab a tab.

The document stays within these bounds: 200 sections, 2,000 blocks,
5,000,000 characters of text (every string the model holds, except figure
data), 50 figures, 20,000,000 bytes of figure data, an SVG of 2,000,000
characters, a PNG of 5,000,000 bytes with a width and height of 1 to 20,000,
and a package of 33,554,432 bytes. The text total includes enumerations and
not keys; a value of another JSON type than its field takes, a value under a
key that the model or the block's `type` does not have, and every value of a
block whose `type` is missing or not one of the eight add nothing to this
total and fail at a later check.

## Figures

The skill accepts an SVG only within a fixed subset; the catalog page lists its
rules. In short: text that follows the grammar of rule 1 on that page, with an
optional leading XML declaration (its encoding, if given, is UTF-8 in any ASCII
case) and no document type declaration, entity declaration or other
processing instruction; a root element whose local name is `svg`, in the SVG
namespace; no element whose local name is `script`, `foreignObject`, `iframe`,
`object`, `embed`, `audio`, `video` or `canvas`; no attribute whose local name
starts with `on`; a value starting with `#` for every attribute whose local
name is `href`, under any prefix or none; `url(` followed, after any run of
`"`, `'` and spaces (U+0020), by `#` wherever it appears in an attribute value
or in the text of a `style` element (one whose local name is `style`); no
`@import` in the text of a `style` element;
`on`, `url(` and `@import` matched in any ASCII case, and element names and
`href` matched as written; and a size, as rule 7 on the catalog page defines
it. A PNG and its base64 text must follow the rules under "PNG and base64" on
the catalog page. When a figure has SVG and no PNG, a light-grey placeholder
PNG is the fallback image.

## Reading the result

- `render` returns `docx_base64`; decode it and save it as a `.docx` file.
  `bytes` and `sha256` are the decoded package's length and SHA-256.
- `counts` gives sections, blocks, tables and figures. `checks` has one entry
  per finding that fired, in this order: `EMPTY_SECTION`, `LONG_TABLE` (more
  than 50 rows), `KPI_TILES_TRUNCATED` (more than 6 tiles) — warnings — then
  `FIGURE_NO_CAPTION`, `DUPLICATE_HEADING` and `SVG_FALLBACK_PLACEHOLDER`, which
  are informational. `refs` name sections (`s1`) or blocks (`s2.b1`) in document
  order. `fired_any` is true when a warning fired.

## Errors

An error result is `{"status": "error", "error": {"code", "detail"}}` and
nothing else. The codes are `INVALID_REQUEST`, `UNSUPPORTED_MODEL_VERSION`,
`EMPTY_DOCUMENT`, `UNKNOWN_BLOCK_TYPE`, `HEADING_LEVEL_OUT_OF_RANGE`,
`TABLE_ROW_WIDTH_MISMATCH`, `FIGURE_MISSING_DATA`, `FIGURE_TOO_LARGE`,
`INVALID_SVG`, `INVALID_PNG`, `ILLEGAL_XML_CHARS` and `DOCUMENT_TOO_LARGE`; the
catalog page gives the order of the checks. The request, the version, `meta`
and `style`, the size bounds and the content are checked first; one walk in
document order then applies the other checks, so among those an error in an
earlier section or block wins; the package size is checked last, by `render`.
`TABLE_ROW_WIDTH_MISMATCH`
gives `{"section", "block", "expected", "got"}`; the other codes give a fixed
`reason` and, as they apply, `section`, `block` (both from 1) and `path`. An
unexpected internal fault returns the code `INTERNAL_ERROR` with
`{"reason": "internal_error", "exception": <class name>}`. No detail repeats
text from the request.
