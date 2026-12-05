# Regulation Watch

**Domain:** `compliance`
**Skill ID:** `compliance/regulation_watch`
**Issuer:** [@mrmasa88](https://github.com/mrmasa88) ([AO](https://github.com/0x-AO-Protocol)) · **Project contact:** m@orblabs.ch
<!-- skill-doc-meta:begin -->
**Version**: `0.1.0`
<!-- skill-doc-meta:end -->
**Maturity:** Provisional — available for evaluation; interfaces or behavior may change in a compatible or documented breaking release.
**Recommended install:** `pip install "agent-skill-assay[compliance_regulation_watch]"`. See [Install extras](../usage/install_extras.md).

[Skill Library](README.md) · [Testing](../TESTING.md)

Watches regulation pages for **text changes** and turns operator-entered **effective dates** into a calendar. `diff` takes the text of two saved snapshots of one regulation, normalises each to paragraphs by fixed rules, matches the paragraphs by exact equality with the shortest edit script of up to 1,000 paragraph insertions and deletions (beyond that, everything between the common first and last paragraphs is one hunk), and returns the hunks, the counts, the SHA-256 of the raw and the normalised texts, and a **change report** that [`office/docx_renderer`](docx_renderer.md) accepts as its `document`. `calendar` returns the iCalendar text of one all-day event per effective date, and the dates ordered by days from `as_of`. `validate` checks a watchlist, an item and up to two snapshots and returns findings. "Changed or not" is decided on the normalised text, the same way every cycle, so a cycle with no change needs no reading. The skill makes no model call, reads no file and writes none: the host fetches and saves the pages, passes their text, and saves the report or the `.ics` text.

The skill makes **no legal interpretation**. It reports the changed paragraphs as hunks (above 1,000 paragraph insertions and deletions, one hunk that can also hold unchanged paragraphs) and the dates the operator entered; whether a change matters, whether a rule applies and whether a date is right stay with the agent and the operator.

## When not to use

- **Not a fetcher.** The host fetches each page and saves it; PDF and other binary files are converted to text by the host first.
- **Not for one reading of one page.** A language model reading the page is enough there; this skill is for the repeated check whose "changed or not" must be reproducible.
- **Not legal advice.**

## The request

| Field | Actions | Rule |
| :-- | :-- | :-- |
| `action` | all | `validate`, `diff` or `calendar` |
| `as_of` | all | required; `YYYY-MM-DD`, a day of the calendar, from the caller |
| `watchlist` | `validate`, `calendar` (required for `calendar`) | 1 to 500 items |
| `item` | `validate`, `diff` (required for `diff`) | one item without `effective_dates` |
| `previous_snapshot`, `current_snapshot` | `validate`, `diff` (both required for `diff`) | snapshot objects |
| `dtstamp` | `calendar` | optional; `YYYY-MM-DDTHH:MM:SSZ` with hours 00–23, minutes 00–59 and seconds 00–59; default `as_of` at `00:00:00Z` |

A key that the action does not take is rejected. `validate` needs at least one of `watchlist`, `item`, `previous_snapshot` and `current_snapshot`.

**Items.** `id` matches `[a-z0-9][a-z0-9_.-]{0,63}` (ASCII) and is unique in the watchlist; `title` has 1 to 200 characters once U+0020 spaces are trimmed from both ends; `jurisdiction` has 1 to 100 characters; watchlist items also have `effective_dates`, 0 to 50 entries `{"date", "label"}`, with `date` like `as_of`, `label` 1 to 200 characters, and no two entries of one item with the same date and label. Titles, jurisdictions and labels hold no control character (U+0000 to U+001F, U+007F); U+0080 to U+009F are ordinary content.

**Snapshots.** `{"text", "media_type", "label"}`: `media_type` `text/html` or `text/plain` (anything else is `SNAPSHOT_UNREADABLE`); `text` at most 2,000,000 characters, with none of U+0000 to U+0008, U+000B, U+000C and U+000E to U+001F (`SNAPSHOT_UNREADABLE`: the mark of a binary file read as text); `label` optional, 1 to 100 characters with the title's character rule, used in the report (default `previous` or `current`). After normalisation a snapshot has at most 5,000 paragraphs.

**Characters.** Every string that reaches the report or the calendar — item and watchlist strings, labels, and the paragraphs after their references are decoded — may hold only characters that XML 1.0 allows: U+0009, U+000A, U+000D, U+0020 to U+D7FF, U+E000 to U+FFFD and U+10000 to U+10FFFF. A lone surrogate is refused anywhere in the request, inside a removed part of an HTML text too. Otherwise `ILLEGAL_XML_CHARS`.

## Normalisation

Applied to each snapshot's `text`, in this order:

1. CR LF and a lone CR become a line feed.
2. **`text/plain`:** paragraphs are runs of lines separated by one or more lines that hold only spaces, tabs, form feeds, vertical tabs or U+00A0. Lines are split on line feeds only. Then step 6.
3. **`text/html`, one left-to-right scan.** At each `<`, the first that applies is taken: a **removed region** opens at `<!--` (ending at the next `-->`), at `<!DOCTYPE` in any ASCII case or at `<?` (each ending at the next `>`), or at a start tag of `head`, `script`, `style`, `noscript` or `template` (ending at the next end tag of the same name); the region is removed with its content, nothing inside it is recognised, and a region with no end runs to the end of the text. Otherwise a **tag**: `<` followed by `/` or an ASCII letter, its name the ASCII run `[A-Za-z][A-Za-z0-9]*` folded to lower case, ending at the first `>` outside a quoted value. A `"` or `'` opens a quoted value only as the first character after `=` and optional whitespace (tab, line feed, form feed, carriage return and space; not the vertical tab or U+00A0 of step 7); a tag or a value with no end runs to the end of the text and is removed. Otherwise the `<` is text.
4. These **block tags** end the current paragraph, as start or end tags: `address article aside blockquote br caption dd details dialog div dl dt fieldset figcaption figure footer form h1 h2 h3 h4 h5 h6 header hr legend li main nav ol p pre section summary table tbody td tfoot th thead tr ul`. Every other tag is removed and adds nothing (`<b>14</b>` gives `14`).
5. **Character references** in each paragraph are decoded with the standard library's `html.unescape`, which applies the HTML5 table of named references of the Python version that runs the skill; no identity across Python versions is claimed for this step.
6. A paragraph with a character that XML 1.0 does not allow fails the request (`ILLEGAL_XML_CHARS`).
7. In each paragraph, every run of spaces, tabs, line feeds, form feeds, vertical tabs, carriage returns and U+00A0 becomes one space, and spaces at both ends are removed. U+2028, U+0085 and other characters are not whitespace here and split nothing.
8. Empty paragraphs are dropped.

The normalised text is the paragraphs joined by two line feeds.

## The diff

1. The longest common prefix and suffix of the two paragraph lists are set aside.
2. On the rest, Myers' greedy forward algorithm finds the shortest edit script, comparing paragraphs by exact equality. For each `d = 0, 1, …` and each diagonal `k = −d, −d+2, …, d`, it moves down (an insertion) when `k = −d`, or when `k ≠ d` and `V[k−1] < V[k+1]`; otherwise it moves right (a deletion); then it follows the diagonal while paragraphs are equal. The first path that reaches the end is the result, so ties are fixed.
3. **Coarse rule.** When `d` would exceed 1,000, the whole middle part is one hunk (`replaced`, or `added` or `removed` when one side is empty), and `DIFF_COARSENED` fires.
4. **Hunks.** Each maximal run of edits between equal paragraphs is one hunk, in order: `number`, `kind` (`removed`, `added` or `replaced`), `previous_start` and `previous_count` (for an `added` hunk, the previous paragraph after which the text was added, 0 at the start, with count 0), `current_start` and `current_count` (likewise for a `removed` hunk), and the paragraphs `before` and `after`.

`counts` holds `paragraphs` (the current snapshot's), `previous_paragraphs`, `unchanged_paragraphs` (the paragraphs outside every hunk; under the coarse rule, the common first and last paragraphs only), and `added`, `removed` and `replaced`, which count hunks by kind.

## The change report

A document of the `office/docx_renderer` model, version 1, preset `report`:

- **meta:** the title `Regulation change report: <title>`, with the item's title trimmed of U+0020 spaces at both ends; the date `as_of`; the language `en`.
- **Summary:** a paragraph naming the item (its title in bold, its id and jurisdiction), a paragraph `Compared <previous label> with <current label>.`, KPI tiles of the current snapshot's paragraphs and of the hunks added, removed and replaced, and, when nothing changed, the callout `No change in the normalized text.`
- **Changes:** only when something changed. Each hunk is a table with the headers `Before (paragraphs a–b)` and `After (paragraphs c–d)` (`(paragraph a)` for one paragraph, `(none)` for none), one row per pair of paragraphs (the k-th of `before` and of `after`, an empty cell where a side has fewer). A paragraph longer than 10,000 characters is cut into pieces of 10,000, and a pair takes as many rows as its longer side has pieces. A table holds at most 2,000 rows; a longer hunk continues in further tables. The caption is `Change <number> of <n>: <kind>`, with `, part <p> of <q>` for a hunk of several tables. The hunks fill sections of at most 100 hunks each, in order: the heading is `Changes`, or `Changes (part <p> of <q>)` when there are several.
- **Notes:** one warning callout per warning that fired, in registry order (`One snapshot has no text after normalization.`, `The change exceeds the exact edit limit and is shown as one block.`), then a closing note that the report lists text changes and does not interpret them.

`report_bytes` and `report_sha256` are the length and the SHA-256 of the report's canonical JSON form (keys sorted, no spaces between items, non-ASCII characters as they are) in UTF-8. Under these rules a report has at most 12 sections and 1,004 blocks, no table above 2,000 rows, no cell above 10,000 characters and a title of at most 226 characters, all within the bounds of `office/docx_renderer`.

## The iCalendar text

```text
BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//AO//compliance regulation_watch//EN
CALSCALE:GREGORIAN
METHOD:PUBLISH
BEGIN:VEVENT                       (one per effective date)
UID:<uid>
DTSTAMP:<dtstamp in basic form, e.g. 20260918T000000Z>
DTSTART;VALUE=DATE:<date, YYYYMMDD>
DTEND;VALUE=DATE:<the next day, YYYYMMDD>
SUMMARY:<trimmed title>: <label>
DESCRIPTION:Item <id>, jurisdiction <jurisdiction>. Effective date as entered by the operator.
TRANSP:TRANSPARENT
END:VEVENT
END:VCALENDAR
```

- Every content line ends with CR LF, the last one included.
- The `SUMMARY` and `DESCRIPTION` values are shown above before escaping: in them, `\`, `;`, `,` and a line feed are written `\\`, `\;`, `\,` and `\n`.
- A content line longer than 75 octets (UTF-8) is folded greedily: the first physical line takes as many whole characters as fit in 75 octets, and each continuation line is a space followed by as many as fit in 74. A fold never splits a character.
- The `UID` is the first 32 hex digits of the SHA-256 of `<id>`, a line feed, `<date>` (as `YYYY-MM-DD`), a line feed and `<label>` (UTF-8), followed by `@regulation-watch`.
- The events, and the entries of `upcoming` (dates on or after `as_of`) and `past_due` (dates before it), are ordered by date, then id, then label, in code-point order. Each entry gives `id`, `date`, `days_until` (the days from `as_of`, negative when past) and `label`.

## Results

| Action | Fields |
| :-- | :-- |
| `validate` | `status: "ok"`, `checks`, `counts` (`items`, `effective_dates`, `previous_paragraphs`, `paragraphs`; each `null` when its input was not given; `items` and `effective_dates` count the watchlist only), `fired_any` |
| `diff` | `status: "ok"`, `item` (as given), `changed`, `previous_hash`, `current_hash`, `previous_normalized_hash`, `current_normalized_hash`, `hunks`, `counts`, `report`, `report_bytes`, `report_sha256`, `checks`, `fired_any` |
| `calendar` | `status: "ok"`, `ics`, `media_type: "text/calendar"`, `bytes`, `sha256` (of `ics` in UTF-8), `upcoming`, `past_due`, `counts` (`items`, `effective_dates`, `upcoming`, `past_due`), `checks`, `fired_any` |

## Findings

`checks` holds one entry per code that fired, in this order, each `{"code", "severity", "count", "refs"}`; `refs` are sorted in code-point order and `count` is their number.

| Code | Severity | Fires when | Actions | `refs` |
| :-- | :-- | :-- | :-- | :-- |
| `SNAPSHOT_EMPTY_AFTER_NORMALIZATION` | warning | a snapshot has no paragraph | `validate`, `diff` | `previous`, `current` |
| `EFFECTIVE_DATE_PASSED` | warning | an effective date is before `as_of` | `validate`, `calendar` | each item with such a date, once |
| `DIFF_COARSENED` | warning | the exact edit limit was exceeded | `diff` | the coarse hunk's number |
| `NO_EFFECTIVE_DATES` | info | a watchlist item has no effective date | `validate`, `calendar` | each such item |
| `LARGE_DIFF` | info | twice `unchanged_paragraphs` is less than the longer snapshot's paragraph count: fewer than half of its paragraphs lie outside every hunk | `diff` | every hunk number |
| `DUPLICATE_ITEM_TITLE` | info | an item's trimmed title equals an earlier item's | `validate`, `calendar` | each such later item |

`fired_any` is true for `validate` when a warning fired, for `diff` when `changed` is true or a warning fired, and for `calendar` when `upcoming` is not empty or a warning fired.

## Errors

An error result is `{"status": "error", "error": {"code", "detail"}}` and holds nothing else. The checks run in this order, and the first that fails gives the code:

1. the parameters are not an object; `action` missing or not one of the three; a key that the action does not take; a required field missing (other than `as_of`); a value of the wrong JSON type anywhere in the request, a snapshot with a missing or unknown key, or a snapshot `label` that breaks its rule; `validate` with none of its inputs — `INVALID_REQUEST`
2. `as_of` missing or `null` — `MISSING_AS_OF`
3. `as_of` not a day of the calendar; `dtstamp` malformed — `INVALID_DATE`
4. the watchlist's count; then for each watchlist item in order, and then the `item`: an `item` with `effective_dates`, missing or unknown keys, the `id`, the title and jurisdiction lengths and characters, the count of effective dates, and each entry's keys and label — `INVALID_WATCHLIST`
5. two watchlist items with one `id` — `DUPLICATE_ITEM_ID`
6. for each item in order and each of its entries in order: a date that is not a day of the calendar (`INVALID_DATE`), then a repeat of an earlier `{date, label}` of the same item (`INVALID_WATCHLIST`)
7. a snapshot `text` longer than 2,000,000 characters, the previous snapshot first — `SNAPSHOT_TOO_LARGE`
8. for the previous, then the current snapshot: its `media_type`, then control characters in its `text` — `SNAPSHOT_UNREADABLE`
9. characters, in this order: the watchlist's strings, the `item`'s strings, the snapshot labels, then for each snapshot, previous first, a lone surrogate in its text and then its paragraphs after step 5 — `ILLEGAL_XML_CHARS`
10. more than 5,000 paragraphs after normalisation, the previous snapshot first — `SNAPSHOT_TOO_LARGE`

The detail has a fixed `reason` and, where it helps, a `path` such as `watchlist[3].effective_dates[0].date`, or for a snapshot rule the `snapshot` (`previous` or `current`); `MISSING_AS_OF` gives `{"reason": "missing", "path": "as_of"}`. An unexpected internal fault returns the code `INTERNAL_ERROR` with `{"reason": "internal_error", "exception": <class name>}` and nothing else. No detail repeats text from the request.

## Composition

Pass the `report` of a `diff` result as the `document` of [`office/docx_renderer`](docx_renderer.md) `render` to get a Word file. Skills do not call each other: the host passes the report on.

## Usage Examples

Guides: [Usage index](../usage/README.md) · [Agent loops](../usage/agent_loops.md). No skill-specific API keys.

The skill's `execute()` makes no model call; the model in these examples belongs to the caller's agent, which decides when to call the tool.

Use `bundle["class"]()` in the snippets below; explicit `bundle["module"].RegulationWatchSkill()` also works.

Sample user message: *Check whether the notice rule changed since last month.*

The provider snippets share this compact setup:

```python
import json
import os

with open(
    os.path.join("skills", "compliance", "regulation_watch", "fixtures", "diff_changed_params.json")
) as f:
    DIFF_PARAMS = json.load(f)
USER_MESSAGE = (
    "Compare these two snapshots with the regulation watch tool. "
    f"Request: {json.dumps(DIFF_PARAMS)}"
)
```

### Gemini

```python
import google.genai as genai
from google.genai import types
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("compliance/regulation_watch")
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
        print(result["status"], result.get("hunks", result.get("error")))
```

### Claude

```python
import os

import anthropic
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("compliance/regulation_watch")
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
        print(result["status"], result.get("hunks", result.get("error")))
```

### OpenAI

```python
import json
import os

from openai import OpenAI
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("compliance/regulation_watch")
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
    print(result["status"], result.get("hunks", result.get("error")))
```

### DeepSeek

```python
import json
import os

from openai import OpenAI
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("compliance/regulation_watch")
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
    print(result["status"], result.get("hunks", result.get("error")))
```

### Ollama (prompt mode)

```python
import json

from skill_assay.core.loader import SkillLoader

bundle = SkillLoader.load_skill("compliance/regulation_watch")
skill = bundle["class"]()
prompt = (
    "You may call tools as JSON blocks.\n"
    f"Tool: {bundle['manifest']['name']}\n"
    f"Instructions:\n{bundle['instructions']}\n"
    f"User: {USER_MESSAGE}"
)
print(prompt)
# When the model emits JSON tool args, pass them to execute:
result = skill.execute(DIFF_PARAMS)
print(json.dumps({key: result[key] for key in ("changed", "hunks", "counts")}, indent=2))
```

## Limitations (v0.1)

- **Text in, text out.** The host fetches, saves and converts the pages; the skill reads only the text it is given.
- **Paragraph-level diff.** A change inside a paragraph shows the whole paragraph before and after; above 1,000 paragraph insertions and deletions the whole middle part, between the common first and last paragraphs, is one hunk, which can also hold unchanged paragraphs.
- **Character references follow the Python version.** Named references are decoded with the HTML5 table of the Python version's standard library.
- **The last day of the calendar.** A calendar entry for 9999-12-31 cannot be built, because its `DTEND` (the next day) does not exist; such a `calendar` request returns `INTERNAL_ERROR`.
- **No interpretation.** The skill does not judge whether a change matters, whether a rule applies or whether an effective date is right.

---

<!-- skill-history:begin -->
## Skill history

This bundle was written in this repository. Its provenance is anchored in
this repository (`anchor: repository` in `manifest.yaml`, with the content
hash refreshed whenever a bundle file changes). It is published with the
package release whose changelog lists it.
<!-- skill-history:end -->
