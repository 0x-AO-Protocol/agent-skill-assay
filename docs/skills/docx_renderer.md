# Docx Renderer

**Domain:** `office`
**Skill ID:** `office/docx_renderer`
**Issuer:** [@mrmasa88](https://github.com/mrmasa88) ([AO](https://github.com/0x-AO-Protocol)) · **Project contact:** m@orblabs.ch
<!-- skill-doc-meta:begin -->
**Version**: `0.1.0`
<!-- skill-doc-meta:end -->
**Maturity:** Provisional — available for evaluation; interfaces or behavior may change in a compatible or documented breaking release.
**Recommended install:** `pip install "agent-skill-assay[office_docx_renderer]"`. See [Install extras](../usage/install_extras.md).

[Skill Library](README.md) · [Testing](../TESTING.md)

Renders a JSON **document model** to a **Word (.docx) package**, for recurring reports. The model has meta, the `report` preset, sections with optional headings, and blocks of eight types. `list_blocks` returns the block catalogue; `validate` runs every check except the size of the assembled package and returns the counts and the findings; `render` also checks that size and returns the package bytes as base64 text with their count and SHA-256. Figures arrive as content: SVG text, which the skill accepts only within a fixed subset (its rules are listed below), and a PNG given as base64. The package is written by the skill's own code — the XML parts, the ZIP container, the CRC-32 and the base64 — with fixed parts in a fixed order, so the same request returns the same bytes. The skill makes no model call and writes no file: the caller decodes `docx_base64` and saves it.

## When not to use

- **Not for editing an existing Word file**, for tracked changes, comments, headers and footers, or layouts other than the `report` preset.
- **Not for a one-off answer.** Text in a chat is enough there; this skill is for the report that is produced again each period and must come out the same way.

## The document model, version 1

| Path | Rule |
| :-- | :-- |
| `model_version` | required; the string `"1"` |
| `meta.title` | required; 1 to 300 characters |
| `meta.date` | required; `YYYY-MM-DD`, a day of the calendar; written into the package as given |
| `meta.lang` | optional; `[a-z]{2,3}`, optionally followed by `-` and two capital letters (ASCII); default `en` |
| `style.preset` | optional; `report`, the only preset; default `report` |
| `sections` | required; 1 to 200 sections |
| `section.heading` | optional; `{"level", "text"}`; `level` a JSON integer 1, 2 or 3 written without a fraction or an exponent (`1.0` is rejected); `text` 1 to 300 characters |
| `section.blocks` | required; 0 to 500 blocks |

| Block `type` | Required | Optional | Rules |
| :-- | :-- | :-- | :-- |
| `paragraph` | `runs` | — | 1 to 500 runs `{"text", "bold", "italic", "underline"}`; `text` 0 to 100,000 characters; the flags are optional booleans, `false` by default |
| `list` | `items` | `style` | `style` `bullet` (default) or `number`; 1 to 1,000 items, each a string of 1 to 10,000 characters |
| `table` | `columns`, `rows` | `caption` | 1 to 20 columns `{"header", "align"}` (`header` 0 to 300 characters; `align` `left`, `center` or `right`, default `left`); 0 to 2,000 rows, each an array of strings of 0 to 10,000 characters with as many cells as columns; `caption` 1 to 300 characters |
| `kpi_tiles` | `tiles` | — | 1 to 50 tiles `{"label", "value", "delta"}` (`delta` optional), each 1 to 100 characters; the first 6 are drawn |
| `figure` | `svg` or `png_base64`, at least one | `caption`, `width_pct`, `alt` | `svg` a string within the subset below; `png_base64` base64 of a PNG (below); `width_pct` a JSON integer 10 to 100 written without a fraction or an exponent, default 100; `caption` 1 to 300 characters; `alt` 1 to 500 characters, written as the drawing's description |
| `callout` | `kind`, `text` | — | `kind` `info` or `warning`; `text` 1 to 10,000 characters |
| `page_break` | — | — | no other key |
| `note` | `text` | — | 1 to 10,000 characters |

Any key not listed is rejected.

**Bounds of a document**

| Bound | Value | Code |
| :-- | :-- | :-- |
| sections | at most 200 | `DOCUMENT_TOO_LARGE` |
| blocks | at most 500 in a section and 2,000 in the document | `DOCUMENT_TOO_LARGE` |
| text | at most 5,000,000 characters: every string value of the document except `svg` and `png_base64`, enumerations included, keys not counted; a value of another JSON type than its field takes (such as an object where a string belongs), a value under a key that the model or the block's `type` does not have, and every value of a block whose `type` is missing or not one of the eight add nothing to this total and fail at a later check | `DOCUMENT_TOO_LARGE` |
| figures | at most 50 | `DOCUMENT_TOO_LARGE` |
| figure data | at most 20,000,000 bytes: the UTF-8 length of each SVG and the decoded length of each PNG (3 × its base64 length / 4, less the padding) | `DOCUMENT_TOO_LARGE` |
| one SVG | at most 2,000,000 characters | `FIGURE_TOO_LARGE` |
| one PNG | at most 5,000,000 bytes decoded; width and height 1 to 20,000 | `FIGURE_TOO_LARGE` |
| the package | at most 33,554,432 bytes (32 MiB) | `DOCUMENT_TOO_LARGE` |

**Characters.** Every string, the SVG text included, may hold only characters that XML 1.0 allows: U+0009, U+000A, U+000D, U+0020 to U+D7FF, U+E000 to U+FFFD and U+10000 to U+10FFFF, so no other character below U+0020, no lone surrogate and not U+FFFE or U+FFFF; otherwise `ILLEGAL_XML_CHARS`. U+007F to U+009F, U+00A0 and U+2028 are ordinary content. In text written as runs (headings, the title paragraph, paragraphs, items, headers, cells, captions, KPI strings, callouts and notes) CR LF and a lone CR become a line feed, a line feed becomes a line break and a tab a tab; in `core.xml` and in the drawing's description, CR LF and a lone CR become a line feed, and line feeds and tabs are written as they are.

## The SVG subset

The skill accepts SVG only within a fixed subset. In these rules, whitespace means tab, line feed, carriage return and space (U+0009, U+000A, U+000D, U+0020) only. Its checker applies these rules in this order — rule 2, then rule 1, then rules 3 to 7 — and the first that fails gives the `reason` of `INVALID_SVG`:

1. **`not_xml`.** The text follows this grammar: optional whitespace (tab, line feed, carriage return, space); an optional XML declaration, written as XML 1.0 defines it: `<?xml`, whitespace, `version` with a quoted value of `1.` and digits, then optionally `encoding` with the quoted value `UTF-8` in any ASCII case (the package stores the figure as UTF-8) and `standalone` with the quoted value `yes` or `no`, in that order and each after whitespace, with optional whitespace around `=` and before `?>`; whitespace and comments; one root element; then only whitespace and comments. Element and attribute names match `[A-Za-z_][A-Za-z0-9._:-]*`. Attributes are separated by whitespace, written `name="value"` or `name='value'` (whitespace around `=` allowed), hold no `<`, and none appears twice on one element. Start and end tags balance. Text holds no `<` and no `]]>`; `<![CDATA[ … ]]>` sections may appear inside elements. Comments `<!-- … -->` hold no `--` and do not end with `-`. The only references, in text and in attribute values, are `&amp; &lt; &gt; &quot; &apos;`, `&#…;` and `&#x…;` naming a character that XML 1.0 allows. Raw characters are judged by the character rule above, not by this rule.
2. **`declaration`.** Read from the start, skipping comments and CDATA sections (each running to the end of the text when it has no terminator), the text holds no `<!DOCTYPE`, no `<!ENTITY` and no `<?` other than the leading XML declaration: `<?xml` followed by whitespace, at the first character that is not whitespace. These are matched as written, so `<?xml-stylesheet …?>` and `<?XML …?>` are processing instructions, and `<!doctype …>` is left to rule 1.
3. **`root_not_svg`.** The root's local name is `svg`, and its namespace — the `xmlns` value for an unprefixed root, or `xmlns:<prefix>` for a prefixed one — is `http://www.w3.org/2000/svg`.
4. **`forbidden_element`.** No element whose local name is `script`, `foreignObject`, `iframe`, `object`, `embed`, `audio`, `video` or `canvas`, matched as written.
5. **`event_attribute`.** No attribute whose local name starts with `on`, matched with ASCII case folding (A–Z only).
6. **`external_reference`.** Every attribute whose local name is `href`, matched as written, under any prefix or none, has a value that starts with `#`. Every `url(` in an attribute value or in the text of a `style` element is followed, after any run of `"`, `'` and spaces (U+0020), by `#`. No `@import` in the text of a `style` element. `url(` and `@import` are matched with ASCII case folding.
7. **`no_size`.** The root has `width` and `height` that are positive numbers (`[0-9]+(\.[0-9]+)?`, optionally followed by `px`), or a `viewBox` of exactly four numbers `-?[0-9]+(?:\.[0-9]+)?`, separated by whitespace or by one comma with optional whitespace on each side, with nothing before the first number or after the last, the third and fourth positive. Width and height take precedence.

Rules 3 to 7 read attribute values with the references of rule 1 replaced by their characters, and read the text of a `style` element (one whose local name is `style`, matched as written) as its character data, with those references replaced too, and its CDATA content as written, in document order, with the text of any elements inside it and without comments. An accepted SVG is stored in the package exactly as given (UTF-8).

## PNG and base64

- **Base64:** the alphabet of RFC 4648 section 4; a length that is a multiple of 4; `=` only as the last one or two characters; no whitespace; the unused bits of the last group zero. Anything else is `INVALID_PNG` with reason `base64`.
- **PNG:** the 8-byte signature, then chunks of length, type (four ASCII letters), data and CRC-32, each CRC correct; the first chunk `IHDR` of 13 bytes; at least one `IDAT`; the last chunk `IEND` of 0 bytes, with nothing after it. Otherwise `INVALID_PNG` with reason `png_structure`. The image data is not decompressed.
- When the base64 is canonical and the signature is followed by the length 13, the type `IHDR`, a width and a height, that width and height are checked against the bounds above before the rest of the structure is read, so a PNG that is too wide gives `FIGURE_TOO_LARGE` whatever comes after its height.

## The package

- **Parts, in this order** (the ZIP entry order): `[Content_Types].xml`, `_rels/.rels`, `docProps/core.xml`, `word/document.xml`, `word/styles.xml`, `word/numbering.xml`, `word/settings.xml`, `word/_rels/document.xml.rels`, then for each figure in document order `word/media/image<k>.png` (the given PNG or the placeholder) and, when it has one, `word/media/image<k>.svg`.
- **Ids by position:** relationship ids follow that order, and drawings are numbered by position.
- **Every XML part that the skill writes** (all but the figures' `word/media/image<k>.svg`, which hold the SVG exactly as given) starts with `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>` and CR LF, is UTF-8 without a byte-order mark, and escapes `&`, `<` and `>` in text, and also `"` in attribute values.
- **Entries are stored**, not compressed, with the fixed time 1980-01-01 00:00:00, no extra field and no comment.
- **`docProps/core.xml`** holds the title, the language, and `meta.date` at `T00:00:00Z` as both the created and the modified time; no creator, no revision and no clock value.
- **The `report` preset:** Calibri 11 pt, A4 portrait with margins of 1440 twips, and the styles `Title`, `Subtitle`, `Heading1` to `Heading3`, `ListParagraph`, `Caption`, `Note`, `CalloutInfo`, `CalloutWarning`, `KpiLabel`, `KpiValue`, `KpiDelta` and the table style `AOTable`. Fonts are named, never embedded.
- **Figure extents:** the width in EMU is `floor(5731510 × width_pct / 100)`, and the height is `floor(width × h / w)` in integer arithmetic, with `w` and `h` from the SVG's size (rule 7, read as decimals and scaled to integers) or, when there is no SVG, from the PNG's `IHDR`.
- **Placeholder:** a figure with SVG and no PNG gets a fixed 1 × 1 light-grey PNG as its fallback image, so a word processor that does not show SVG shows a grey box of the figure's size.

## Results

| Action | Fields |
| :-- | :-- |
| `list_blocks` | `status: "ok"`, `model_version: "1"`, `presets: ["report"]`, `blocks`: one `{"type", "required", "optional"}` per block type, in the order of the table above; for `figure`, `required` is `["svg \| png_base64"]` |
| `validate` | `status: "ok"`, `counts`, `checks`, `fired_any` |
| `render` | the same, and `media_type`, `encoding: "base64"`, `docx_base64`, `bytes` (the decoded package's length) and `sha256` (of the decoded package) |

`counts` is `{"sections", "blocks", "tables", "figures"}`; `tables` counts `table` blocks only.

## Findings

`checks` holds one entry per code that fired, in this order, each `{"code", "severity", "count", "refs"}`. `refs` are `"s<section>"` or `"s<section>.b<block>"`, from 1, in document order; `count` is their number.

| Code | Severity | Fires when |
| :-- | :-- | :-- |
| `EMPTY_SECTION` | warning | a section has no blocks |
| `LONG_TABLE` | warning | a table has more than 50 rows |
| `KPI_TILES_TRUNCATED` | warning | a `kpi_tiles` block has more than 6 tiles |
| `FIGURE_NO_CAPTION` | info | a figure has no `caption` |
| `DUPLICATE_HEADING` | info | a section's heading has the level and the text of an earlier section's heading (each such later section is named) |
| `SVG_FALLBACK_PLACEHOLDER` | info | a figure has `svg` and no `png_base64` |

`fired_any` is true when any warning fired.

## Errors

An error result is `{"status": "error", "error": {"code", "detail"}}` and holds nothing else. The checks run in this order, and the first that fails gives the code:

1. the parameters are not an object; `action` missing or not `list_blocks`, `validate` or `render`; a key that the action does not take (`list_blocks` takes no other key); `document` missing; `document` not an object, or holding a key other than the four of the model; `model_version` not a string, `meta` or `style` not an object, `sections` not an array — `INVALID_REQUEST`
2. `model_version` missing or not `"1"` — `UNSUPPORTED_MODEL_VERSION`
3. `meta` missing, or `meta` or `style` breaking the rules of the model — `INVALID_REQUEST`
4. more than 200 sections; then, per section as reached, its block count and the running totals of blocks, text, figures and figure data — `DOCUMENT_TOO_LARGE`
5. no section with a heading or a block (`sections` empty or missing included) — `EMPTY_DOCUMENT`

Then one walk in document order: the characters of `meta.title`; for each section, its keys and heading shape (`INVALID_REQUEST`), the heading level (`HEADING_LEVEL_OUT_OF_RANGE`) and the heading's characters; for each of its blocks, the block type (`UNKNOWN_BLOCK_TYPE`; a block that is not an object has no type), its keys and field rules (`INVALID_REQUEST`), the width of each table row (`TABLE_ROW_WIDTH_MISMATCH`), figure data (`FIGURE_MISSING_DATA`), figure size (`FIGURE_TOO_LARGE`), the SVG subset (`INVALID_SVG`), base64 and PNG structure (`INVALID_PNG`), then the characters of the block's strings and of its SVG (`ILLEGAL_XML_CHARS`). Last, for `render` only, the package size (`DOCUMENT_TOO_LARGE`). An error in an earlier section or block therefore wins over an error of the walk in a later one.

`TABLE_ROW_WIDTH_MISMATCH` gives `{"section", "block", "expected", "got"}`. Every other code of this list gives a fixed `reason` and, as they apply, `section` and `block` (from 1) or a `path` such as `document.meta.date`. An unexpected internal fault returns the code `INTERNAL_ERROR` with `{"reason": "internal_error", "exception": <class name>}` and nothing else. No detail repeats text from the request.

## Composition

- **Figures from [`creative/diagram_renderer`](diagram_renderer.md):** pass the `svg` of its `render` result as the `svg` of a `figure` block. Its SVGs meet the subset above.
- **Reports from [`compliance/regulation_watch`](regulation_watch.md):** its `diff` result's `report` is a document of this model; pass it as `document`.

Skills do not call each other: the host passes the content on.

## Usage Examples

Guides: [Usage index](../usage/README.md) · [Agent loops](../usage/agent_loops.md). No skill-specific API keys.

The skill's `execute()` makes no model call; the model in these examples belongs to the caller's agent, which decides when to call the tool.

Use `bundle["class"]()` in the snippets below; explicit `bundle["module"].DocxRendererSkill()` also works.

Sample user message: *Render the quarterly review as a Word file.*

The provider snippets share this compact setup:

```python
import json
import os

with open(
    os.path.join("skills", "office", "docx_renderer", "fixtures", "render_report_params.json")
) as f:
    RENDER_PARAMS = json.load(f)
USER_MESSAGE = (
    "Render this document with the docx renderer tool. "
    f"Request: {json.dumps(RENDER_PARAMS)}"
)
```

### Gemini

```python
import google.genai as genai
from google.genai import types
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("office/docx_renderer")
skill = bundle["class"]()
client = genai.Client()
gemini_tool = SkillLoader.to_gemini_tool(bundle)
response = client.models.generate_content(
    model="gemini-3.5-flash-lite",
    contents=USER_MESSAGE,
    config=types.GenerateContentConfig(
        tools=[gemini_tool],
        system_instruction=bundle["instructions"],
    ),
)
for part in response.candidates[0].content.parts:
    if part.function_call:
        result = skill.execute(dict(part.function_call.args))
        print(result["status"], result.get("checks", result.get("error")))
```

### Claude

```python
import os

import anthropic
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("office/docx_renderer")
skill = bundle["class"]()
client = anthropic.Anthropic(api_key=os.environ.get("ANTHROPIC_API_KEY"))
tools = [SkillLoader.to_claude_tool(bundle)]
response = client.messages.create(
    model="claude-haiku-4-5-20251001",
    max_tokens=1024,
    system=bundle["instructions"],
    tools=tools,
    messages=[{"role": "user", "content": USER_MESSAGE}],
)
for block in response.content:
    if block.type == "tool_use":
        result = skill.execute(dict(block.input))
        print(result["status"], result.get("checks", result.get("error")))
```

### OpenAI

```python
import json
import os

from openai import OpenAI
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("office/docx_renderer")
skill = bundle["class"]()
client = OpenAI(api_key=os.environ.get("OPENAI_API_KEY"))
tool = SkillLoader.to_openai_tool(bundle)
response = client.chat.completions.create(
    model="gpt-4o-mini",
    messages=[
        {"role": "system", "content": bundle["instructions"]},
        {"role": "user", "content": USER_MESSAGE},
    ],
    tools=[tool],
)
message = response.choices[0].message
if message.tool_calls:
    args = json.loads(message.tool_calls[0].function.arguments)
    result = skill.execute(args)
    print(result["status"], result.get("checks", result.get("error")))
```

### DeepSeek

```python
import json
import os

from openai import OpenAI
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("office/docx_renderer")
skill = bundle["class"]()
client = OpenAI(
    api_key=os.environ.get("DEEPSEEK_API_KEY"),
    base_url="https://api.deepseek.com",
)
tool = SkillLoader.to_deepseek_tool(bundle)
response = client.chat.completions.create(
    model="deepseek-chat",
    messages=[
        {"role": "system", "content": bundle["instructions"]},
        {"role": "user", "content": USER_MESSAGE},
    ],
    tools=[tool],
)
message = response.choices[0].message
if message.tool_calls:
    args = json.loads(message.tool_calls[0].function.arguments)
    result = skill.execute(args)
    print(result["status"], result.get("checks", result.get("error")))
```

### Ollama (prompt mode)

```python
import base64

from skill_assay.core.loader import SkillLoader

bundle = SkillLoader.load_skill("office/docx_renderer")
skill = bundle["class"]()
prompt = (
    "You may call tools as JSON blocks.\n"
    f"Tool: {bundle['manifest']['name']}\n"
    f"Instructions:\n{bundle['instructions']}\n"
    f"User: {USER_MESSAGE}"
)
print(prompt)
# When the model emits JSON tool args, pass them to execute, then save the file:
result = skill.execute(RENDER_PARAMS)
with open("report.docx", "wb") as out:
    out.write(base64.b64decode(result["docx_base64"]))
print(result["bytes"], result["sha256"])
```

## Limitations (v0.1)

- **One preset.** The `report` preset is the only style; there are no themes, headers, footers or page numbers.
- **Figure size from the SVG as given.** A figure's size and aspect ratio are taken from the SVG as given, with no bound beyond the bounds of a document above, so a very wide or very tall SVG gives a very flat or very tall drawing.
- **SVG within the subset only.** The skill checks the rules listed above and nothing else about an SVG; it does not rasterise it, and a word processor that does not show SVG shows the PNG or the grey placeholder.
- **No word-processor check.** The package follows the structure described above; the skill does not open it in a word processor.
- **Base64 text in and out.** The package is returned as base64 text, about a third larger than the file; the caller decodes and saves it.

---

<!-- skill-history:begin -->
## Skill history

This bundle was written in this repository. Its provenance is anchored in
this repository (`anchor: repository` in `manifest.yaml`, with the content
hash refreshed whenever a bundle file changes). It is published with the
package release whose changelog lists it.
<!-- skill-history:end -->
