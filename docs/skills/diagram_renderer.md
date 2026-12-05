# Diagram Renderer

**Domain:** `creative`
**Skill ID:** `creative/diagram_renderer`
**Issuer:** [@mrmasa88](https://github.com/mrmasa88) ([AO](https://github.com/0x-AO-Protocol)) · **Project contact:** m@orblabs.ch
<!-- skill-doc-meta:begin -->
**Version**: `0.1.0`
<!-- skill-doc-meta:end -->
**Maturity:** Provisional — available for evaluation; interfaces or behavior may change in a compatible or documented breaking release.
**Recommended install:** `pip install "agent-skill-assay[creative_diagram_renderer]"`. See [Install extras](../usage/install_extras.md).

[Skill Library](README.md) · [Testing](../TESTING.md)

Renders a typed **diagram specification** to **SVG text**, for the figures of recurring reports. Four kinds: `flywheel` (nodes on a circle with an arrow for each edge given and a centre label), `process_flow` (nodes in a row), `causal_loop` (nodes on a circle, edges marked `+` or `−`, and a marker for each loop given) and `stakeholder_map` (two or three concentric rings). `validate` runs every check and returns the canvas size, the counts and the findings; `render` also returns the SVG text with its SHA-256 and its length in bytes. Each kind is laid out by fixed rules, coordinates are computed in decimal arithmetic and written with two decimals, labels wrap by a fixed character-unit rule, and fonts are named, never embedded, so the same request returns the same SVG text. The skill makes no model call and writes no file: the caller saves the SVG or passes it on, for example as the `svg` of a `figure` block of `office/docx_renderer`.

## When not to use

- **Not for free-form graphs, large graphs, data charts or pixel-exact design.** The four kinds hold at most 8 nodes on a circle or in a row, or 24 nodes on rings.
- **Not for a single diagram in a chat.** A text diagram is enough there; this skill is for figures that recur in reports and must look the same every time.

## The request

`{"action": "validate" | "render", "diagram": {…}}`. Any other key is rejected.

| Field | Rule |
| :-- | :-- |
| `spec_version` | required; the string `"1"` |
| `kind` | required; `flywheel`, `process_flow`, `causal_loop` or `stakeholder_map` |
| `title` | optional; 1 to 200 characters |
| `size` | optional; `{"width", "height"}`, each a JSON integer written without a fraction or an exponent (`960.0` and `9.6e2` are rejected); width 480 to 2400, height 320 to 1800; default 960 × 640 |
| `nodes` | required; objects `{"id", "label", "group"}`; `id` matches `[a-z0-9][a-z0-9_-]{0,63}` (ASCII) and is unique; `label` 1 to 120 characters; `group` required for `stakeholder_map`, not allowed otherwise |
| `edges` | optional, default none; objects `{"from", "to", "sign", "label"}`; `from` and `to` are node ids; `label` 1 to 60 characters |
| `slots` | the slots of the kind and no other key; it may be left out when none of them is required |

| Kind | Nodes | Edges | Slots |
| :-- | :-- | :-- | :-- |
| `flywheel` | 3 to 8 | 1 to 16; no `sign`, no `label`; no edge from a node to itself; no `(from, to)` pair twice | `center_label` (required, 1 to 60 characters) |
| `process_flow` | 2 to 8 | 0 to 7; each from a node to the next node in node order, no pair twice; no `sign`; `label` optional | none (`slots` may be left out) |
| `causal_loop` | 3 to 8 | 1 to 24; `sign` `"+"` or `"-"` required; `label` optional; no edge from a node to itself; no pair twice | `loops` (optional): up to 6 of `{"id", "polarity", "node_ids"}`; `id` matches `[A-Za-z0-9]{1,8}` and is unique; `polarity` `"R"` or `"B"`; `node_ids` 2 to 8 node ids |
| `stakeholder_map` | 1 to 24, at most 8 per ring | none | `center_label` (1 to 60 characters), `rings` (a JSON integer written without a fraction or an exponent, 2 or 3) and `ring_labels` (exactly `rings` unique strings of 1 to 40 characters), all three required; each node's `group` is one of `ring_labels` |

**Characters.** The title, the labels, the groups, the centre label and the ring labels may hold no control character (U+0000 to U+001F and U+007F) and only characters that XML 1.0 allows, so no lone surrogate, U+FFFE or U+FFFF; otherwise `ILLEGAL_XML_CHARS`. U+0080 to U+009F, U+00A0 and U+2028 are ordinary content and break no line.

## Layout

The canvas has margins of 40. A title, when given, is drawn in bold at size 20, centred on `(W/2, 44)`, and the content area then starts at y = 72 (otherwise at 40). The content area is `[40, W − 40] × [top, H − 40]`, with centre `(cx, cy)` and `A` half of its smaller side. Angles start at the top and run clockwise: node `i` of `n`, in input order, sits at `−90° + 360°·i/n`.

- **`flywheel`, `causal_loop`.** Nodes on a circle of radius `R = A − 40`, in boxes of 220 × 64 with labels at size 14. An edge is a quadratic curve between the two node centres, clipped at each box border and shortened by 4, with an arrowhead at its end. It bows away from the centre; between opposite nodes it bows to the side toward which the circle runs clockwise at the `from` node, so the two directions of a pair bow to opposite sides. The `flywheel` centre label is bold at size 16 in a box `2·(R − 120)` wide. A `causal_loop` sign (`+`, or `−` for `"-"`) sits at the curve point t = 0.8, 12 further out along the edge's direction; an edge label sits at t = 0.5, 14 further out, at size 12 in a box 160 wide. A loop marker is a circle of radius 16 at the mean of its nodes' centres moved halfway toward the centre, with the loop id in bold at size 10.
- **`process_flow`.** Boxes in a row at `cy`, in node order, with gaps of 48: each box is `(W − 80 − 48·(n − 1))/n` wide and 64 high. An arrow joins each pair of neighbouring nodes, from 4 past the right border to 4 before the next left border; an edge's label is written at size 12 with its baseline 10 above the arrow's midpoint.
- **`stakeholder_map`.** A centre disc of radius `c = A/(rings + 1)` holds the centre label (bold, size 16, box `2·c` wide). Ring k lies between radii `c + (A − c)(k − 1)/rings` and `c + (A − c)k/rings` and is drawn as a dashed circle at its outer radius; its label (size 12, box 160 wide) is centred on the ring's middle radius straight above the centre. The nodes of a ring, in input order, sit on its middle radius at `−90° + 360°·(i + 0.5)/m`, in boxes of 140 × 48 with labels at size 12.

**Smallest canvas.** A canvas is too small for its content (`INVALID_SIZE`) when `R < 120` (`flywheel`, `causal_loop`), when a centre label holds fewer than 8 units (`flywheel`, `stakeholder_map`), when a `process_flow` box is narrower than 100, or when a `stakeholder_map` ring is narrower than 56. For example: a `flywheel` needs at least 493 × 493 without a title (493 × 525 with one); a `causal_loop` 480 × 400 (480 × 432); eight `process_flow` nodes a width of 1,216; a `stakeholder_map` with three rings 528 × 528. On small canvases the boxes of neighbouring nodes can overlap; the skill does not move them.

## Labels

- **Units.** A code point in U+0020 … U+007E counts one unit; every other code point counts two. No font is measured.
- **Line length.** A line holds `floor((box width − 16) / (font size × 0.6))` units: 24 in a 220-wide node box, 17 in a `stakeholder_map` node box, 20 for a `causal_loop` edge label or a ring label, 8 for a loop id, and `floor((W − 96) / 12)` for the title (72 at a width of 960).
- **Wrapping.** Words are split on U+0020 only, so leading, trailing and repeated spaces make no word. A line takes words, with one space between them, while they fit. A word longer than a line is cut into pieces, each the longest run of code points that fits, and the pieces flow as words.
- **Lines allowed.** 3 for the node labels of `flywheel`, `causal_loop` and `process_flow`; 2 for `stakeholder_map` nodes; 3 for centre labels; 1 for the title, edge labels, ring labels and loop ids.
- **Truncation.** When a label needs more lines, the last line allowed is cut to its longest beginning of at most two units fewer than the line holds, and `…` (two units) is appended. `LABEL_TRUNCATED` fires; a label on two or more lines that was not cut fires `LABEL_WRAPPED`.
- A label of spaces only draws nothing and gives no finding.

## The SVG text

Lines joined by line feeds, ending with one:

1. `<?xml version="1.0" encoding="UTF-8"?>`
2. `<svg xmlns="http://www.w3.org/2000/svg" width="W" height="H" viewBox="0 0 W H" role="img" font-family="Helvetica, Arial, Liberation Sans, sans-serif">`
3. `<title>` with the title, or the kind's name when there is none
4. `<defs>` with one arrowhead marker, id `arrow`
5. a white background rectangle of the whole canvas, then the drawn title when there is one
6. `<g id="rings">`: the rings of a `stakeholder_map`, in ring order
7. `<g id="edges">`: the edges, ordered by `(from, to)`, then input position
8. `<g id="nodes">`: one `<g id="node-<id>">` per node, ordered by node id
9. `<g id="center">`: the centre disc or label
10. `<g id="loops">`: the loop markers, ordered by loop id
11. `</svg>`

Coordinates are rounded to two decimals, half to even; zero is written `0.00`, and no number has an exponent. Width, height and font sizes are integers. Colours are fixed: background `#ffffff`, node fill `#f1f5f9`, strokes and arrows `#334155`, text `#0f172a`, centre and loop accents `#0f766e`, rings `#94a3b8` dashed `6 4`. Fonts are named, never embedded. The title and the labels are written as element text, with `&`, `<` and `>` written as `&amp;`, `&lt;` and `&gt;`; node and loop ids, which their patterns limit to ASCII letters, digits, `_` and `-`, are written in `id` attributes as given. The SVG has no script, no event attribute, no external reference and no `href`.

## Results

| Action | Fields |
| :-- | :-- |
| `validate` | `status: "ok"`, `width`, `height`, `counts`, `checks`, `fired_any` |
| `render` | the same, and `svg`, `media_type: "image/svg+xml"`, `sha256` (of the SVG text in UTF-8) and `bytes` (its length in UTF-8) |

`counts` is `{"nodes", "edges"}`: the nodes and edges given in the request.

## Findings

`checks` holds one entry per code that fired, in this order, each `{"code", "severity", "count", "refs"}`. `refs` are node ids, `"title"`, `"center_label"`, ring labels, loop ids or `"from->to"`, sorted, with repeats kept; `count` is their number.

| Code | Severity | Fires when |
| :-- | :-- | :-- |
| `LABEL_TRUNCATED` | warning | a label needed more lines than allowed and was cut |
| `EMPTY_GROUP` | warning | a `stakeholder_map` ring has no node |
| `LOOP_NOT_CLOSED` | warning | a loop's `node_ids`, taken in order and back to the first, are not all edges |
| `LABEL_WRAPPED` | info | a label takes two or more lines and was not cut |
| `UNLABELED_EDGE` | info | an edge of a `process_flow` or a `causal_loop` was given without `label` |

`fired_any` is true when any warning fired.

## Errors

An error result is `{"status": "error", "error": {"code", "detail"}}` and holds nothing else. The checks run in this order, and the first that fails gives the code:

1. the parameters are not an object; an unknown key at any depth; `action` missing or not `validate` or `render`; `diagram` missing; a value of the wrong JSON type at any depth (a boolean is never a number) — `INVALID_REQUEST`
2. `spec_version` missing or not `"1"` — `UNSUPPORTED_SPEC_VERSION`
3. `kind` missing or not one of the four — `UNKNOWN_KIND`
4. `size` without both keys, not JSON integers written without a fraction or an exponent, or outside its bounds — `INVALID_SIZE`
5. the node count below or above the kind's limits (a missing `nodes` counts 0) — `TOO_FEW_NODES` / `TOO_MANY_NODES`
6. the title's length; then each node's keys, `id`, `label` length and `group` — `INVALID_REQUEST`
7. two nodes with one id — `DUPLICATE_NODE_ID`
8. a required slot missing — `MISSING_SLOT`
9. the slot values, the ring labels' count and uniqueness, a node `group` not among `ring_labels`, a loop's keys, id, polarity or size — `INVALID_REQUEST`
10. more than 8 nodes in one ring — `TOO_MANY_NODES`
11. the edge count of a `flywheel`, `process_flow` or `causal_loop`; each edge's keys and `label` length — `INVALID_REQUEST`
12. an edge end or a loop node id that is not a node — `UNKNOWN_NODE_REF`
13. a `causal_loop` edge without a `sign` of `+` or `-`, or a `sign` on another kind — `INVALID_SIGN`
14. an edge from a node to itself, a pair given twice, a `process_flow` edge not to the next node, any `stakeholder_map` edge, a `label` on a `flywheel` edge — `INVALID_REQUEST`
15. a character that the rule under **Characters** does not allow — `ILLEGAL_XML_CHARS`
16. a canvas too small for the content — `INVALID_SIZE`

`TOO_FEW_NODES` and `TOO_MANY_NODES` give `{"kind", "min" or "max", "got"}`, with `"ring"` (the ring's number, from 1) for a crowded ring. Every other code of this list gives `{"reason", "path"}` with a fixed reason code and the JSON path of the field or object concerned, such as `diagram.edges[0].sign`; the path is left out when the parameters are not an object, for an unknown key of the request itself, and for a canvas too small for its content, and the path of an unknown key names the object that holds it. An unexpected internal fault returns the code `INTERNAL_ERROR` with `{"reason": "internal_error", "exception": <class name>}` and nothing else. No detail repeats text from the request.

## Composition

Pass the `svg` of a `render` result as the `svg` of a `figure` block of [`office/docx_renderer`](docx_renderer.md); that skill accepts SVG within a fixed subset, which these SVGs meet. Skills do not call each other: the host passes the text on.

## Usage Examples

Guides: [Usage index](../usage/README.md) · [Agent loops](../usage/agent_loops.md). No skill-specific API keys.

The skill's `execute()` makes no model call; the model in these examples belongs to the caller's agent, which decides when to call the tool.

Use `bundle["class"]()` in the snippets below; explicit `bundle["module"].DiagramRendererSkill()` also works.

Sample user message: *Draw the bakery's flywheel for the monthly report.*

The provider snippets share this compact setup:

```python
import json
import os

with open(
    os.path.join("skills", "creative", "diagram_renderer", "fixtures", "flywheel_render_params.json")
) as f:
    RENDER_PARAMS = json.load(f)
USER_MESSAGE = (
    "Draw this flywheel with the diagram renderer tool. "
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
bundle = SkillLoader.load_skill("creative/diagram_renderer")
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
bundle = SkillLoader.load_skill("creative/diagram_renderer")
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
bundle = SkillLoader.load_skill("creative/diagram_renderer")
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
bundle = SkillLoader.load_skill("creative/diagram_renderer")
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
import json

from skill_assay.core.loader import SkillLoader

bundle = SkillLoader.load_skill("creative/diagram_renderer")
skill = bundle["class"]()
prompt = (
    "You may call tools as JSON blocks.\n"
    f"Tool: {bundle['manifest']['name']}\n"
    f"Instructions:\n{bundle['instructions']}\n"
    f"User: {USER_MESSAGE}"
)
print(prompt)
# When the model emits JSON tool args, pass them to execute:
result = skill.execute(RENDER_PARAMS)
print(json.dumps({key: result[key] for key in ("status", "sha256", "bytes", "checks")}, indent=2))
```

## Limitations (v0.1)

- **Four kinds, fixed layouts.** No free-form placement, no other kind, and no theme; on small canvases neighbouring boxes can overlap.
- **Label units are not font metrics.** Fonts are named, not embedded, so the viewer's fonts decide the glyph widths; a label that fits by the unit rule can look tighter or looser.
- **A label of spaces only draws nothing**, and gives no finding.
- **SVG only.** The skill returns SVG text; it writes no file and makes no raster image.
- **Findings are structural.** The skill draws what it is given; it does not judge whether a loop is reinforcing or whether a stakeholder belongs to a ring.

---

<!-- skill-history:begin -->
## Skill history

This bundle was written in this repository. Its provenance is anchored in
this repository (`anchor: repository` in `manifest.yaml`, with the content
hash refreshed whenever a bundle file changes). It is published with the
package release whose changelog lists it.
<!-- skill-history:end -->
