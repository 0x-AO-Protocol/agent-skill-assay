# Diagram Renderer (`creative/diagram_renderer`)

This skill renders a typed diagram specification to SVG text. It knows four
kinds of diagram that recur in business reports: `flywheel`, `process_flow`,
`causal_loop` and `stakeholder_map`. You pick the kind and write its nodes,
edges and slots; the skill lays the diagram out by the fixed rules of that
kind, so the same request always returns the same SVG text. The skill makes no
model call and writes no file.

## When to use it

- A recurring report needs a flywheel, a process flow, a causal loop or a
  stakeholder map.
- The figure goes into a document: pass the returned `svg` as the `svg` of a
  `figure` block of `office/docx_renderer`, or save it as an `.svg` file.

## When not to use it

Not for free-form graph drawing, large graphs, data charts or pixel-exact
design work. For a single diagram in a chat, a text diagram is enough.

## The request

`{"action": "validate" | "render", "diagram": {...}}`, with no other key.
`validate` runs every check and returns the findings; `render` also returns the
SVG text.

The diagram (specification version `"1"`):

- `spec_version`: the string `"1"`.
- `kind`: `flywheel`, `process_flow`, `causal_loop` or `stakeholder_map`.
- `title` (optional): 1 to 200 characters, drawn on one line at the top.
- `size` (optional): `{"width": …, "height": …}`, each a JSON integer written
  without a fraction or an exponent; width 480 to 2400, height 320 to 1800.
  Without it the canvas is 960 × 640.
- `nodes`: objects `{"id", "label", "group"}`. `id` matches
  `[a-z0-9][a-z0-9_-]{0,63}` (ASCII) and is unique; `label` has 1 to 120
  characters; `group` is required for `stakeholder_map` and not allowed for
  the other kinds.
- `edges` (optional): objects `{"from", "to", "sign", "label"}`; `from` and
  `to` are node ids; `label` has 1 to 60 characters.
- `slots`: the slots of the kind, and no other key; it may be left out when
  none of them is required.

| Kind | Nodes | Edges | Slots |
| :-- | :-- | :-- | :-- |
| `flywheel` | 3 to 8 | 1 to 16; no `sign`, no `label`, no edge from a node to itself, no `(from, to)` pair twice | `center_label` (required, 1 to 60 characters) |
| `process_flow` | 2 to 8 | 0 to 7; each from a node to the next node in node order, no pair twice; no `sign`; `label` optional | none; `slots` may be left out |
| `causal_loop` | 3 to 8 | 1 to 24; `sign` `"+"` or `"-"` required; `label` optional; no edge from a node to itself, no pair twice | `loops` (optional): up to 6 of `{"id", "polarity", "node_ids"}`, `id` matching `[A-Za-z0-9]{1,8}` and unique, `polarity` `"R"` or `"B"`, `node_ids` 2 to 8 node ids |
| `stakeholder_map` | 1 to 24, at most 8 per ring | none | `center_label` (1 to 60 characters), `rings` (a JSON integer, 2 or 3, written without a fraction or an exponent) and `ring_labels` (exactly `rings` unique strings of 1 to 40 characters), all required; every node's `group` is one of `ring_labels` |

The title, every label, every group and the ring labels may hold no control
character (U+0000 to U+001F, U+007F) and only characters that XML 1.0 allows,
so no lone surrogate, U+FFFE or U+FFFF; otherwise the request fails with
`ILLEGAL_XML_CHARS`. U+0080 to U+009F, U+00A0 and U+2028 are ordinary content.

## How labels fit

- A code point in U+0020 … U+007E counts one unit; every other code point
  counts two.
- A line of a box holds `floor((box width - 16) / (font size × 0.6))` units.
- Words are split on U+0020 only; a line takes words, with one space between
  them, while they fit. A word longer than a line is cut into pieces.
- Node labels take up to 3 lines (2 for `stakeholder_map`), centre labels 3,
  and the title, edge labels, ring labels and loop ids 1. When more lines are
  needed, the last line allowed is cut to its longest beginning of at most two
  units fewer than the line holds, `…` (two units) is appended, and
  `LABEL_TRUNCATED` fires; a label on two or more lines that was not cut fires
  `LABEL_WRAPPED`.
- A label of spaces only draws nothing.

## Reading the result

- `render` returns `status: "ok"`, `svg`, `media_type` (`image/svg+xml`),
  `sha256` and `bytes` of the SVG text in UTF-8, `width`, `height`, `counts`
  (`nodes` and `edges` given), `checks` and `fired_any`. `validate` returns
  the same without the four SVG fields.
- `checks` has one entry per finding code that fired, in this order:
  `LABEL_TRUNCATED`, `EMPTY_GROUP` (a ring with no node), `LOOP_NOT_CLOSED`
  (a loop whose node ids, taken in order and back to the first, are not all
  edges) — these three are warnings — then `LABEL_WRAPPED` and
  `UNLABELED_EDGE` (an edge of a `process_flow` or a `causal_loop` given
  without `label`), which are informational. `refs` name node ids, `"title"`,
  `"center_label"`, ring labels, loop ids or `"from->to"`, sorted.
- `fired_any` is true when any warning fired. Shorten a cut label and render
  again.
- Pass `svg` on as text. The skill does not save it.

## Errors

An error result is `{"status": "error", "error": {"code", "detail"}}` and
nothing else. The checks run in this order, and the first that fails gives the
code: the request's shape, every JSON type and every unknown key
(`INVALID_REQUEST`); `spec_version` (`UNSUPPORTED_SPEC_VERSION`); `kind`
(`UNKNOWN_KIND`); `size` (`INVALID_SIZE`); the node count (`TOO_FEW_NODES`,
`TOO_MANY_NODES`); the title's length, then each node's keys, id, label and
group (`INVALID_REQUEST`); repeated node ids (`DUPLICATE_NODE_ID`); required
slots (`MISSING_SLOT`); slot values, ring labels, groups and loops
(`INVALID_REQUEST`); nodes per ring (`TOO_MANY_NODES`); the edge count of a
`flywheel`, `process_flow` or `causal_loop`, then each edge's keys and label
(`INVALID_REQUEST`); node ids in edges and loops that are not nodes
(`UNKNOWN_NODE_REF`); signs (`INVALID_SIGN`); the edge rules of the kind, any
`stakeholder_map` edge included (`INVALID_REQUEST`); characters
(`ILLEGAL_XML_CHARS`); and whether the canvas is large enough for the content
(`INVALID_SIZE`).
`TOO_FEW_NODES` and `TOO_MANY_NODES` give `{"kind", "min" or "max", "got"}`,
with `"ring"` (the ring's number, from 1) for a crowded ring; the other codes
give a fixed `reason` and, where it helps, a `path` such as
`diagram.edges[0].sign`. An unexpected internal fault returns the code
`INTERNAL_ERROR` with `{"reason": "internal_error", "exception": <class
name>}`. No detail repeats text from the request.
