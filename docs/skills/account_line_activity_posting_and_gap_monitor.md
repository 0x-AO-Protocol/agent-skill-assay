# Account Line Activity Posting and Gap Monitor

**Domain:** `office`
**Skill ID:** `office/account_line_activity_posting_and_gap_monitor`
**Issuer:** [@mrmasa88](https://github.com/mrmasa88) ([AO](https://github.com/0x-AO-Protocol)) · **Project contact:** m@orblabs.ch
<!-- skill-doc-meta:begin -->
**Version**: `0.1.0`
<!-- skill-doc-meta:end -->
**Maturity:** Provisional — available for evaluation; interfaces or behavior may change in a compatible or documented breaking release.
**Recommended install:** `pip install "agent-skill-assay[office_account_line_activity_posting_and_gap_monitor]"`. See [Install extras](../usage/install_extras.md).

[Skill Library](README.md) · [Testing](../TESTING.md)

Build the account-line updates, the period's sales totals and the activity gaps from one day's visit notes, quotations and purchase orders, for the caller to post as one unit.

The skill takes a run date, a sales period, a gap window, the known accounts with their supplier lines, and one day's visit notes, quotations and purchase orders, with optional opening totals. It checks that every record names a known account and that each line it names is one of that account's own lines, that each quotation, order and opening total is in that line's currency, that each note, quotation and order has an activity date inside the period and not after the run date, and that no last known activity is after the run date. It returns one update entry per account line with activity in the batch, the sales total of every account line for the period, the lines with no activity within the gap window or none recorded, and a summary.

The skill is deterministic and makes no model call. It posts nothing: the caller posts the returned updates and totals as one unit, and nothing when the skill returns an error.

## Commitments

1. Each record stays with its own account line: no value of one line is added to another line, of the same account or of another.
2. A request with any fault returns an error with no update, no total and no gap entry, so the caller can post the whole batch or none of it.
3. The note text is checked against its rule and is not read for meaning; each note's outcome is the value the caller supplies.
4. Quotations are offers: they are reported in the update entries and do not enter a sales total.

## When to call it

- `post_activity`: check one day's batch against the account list and return the updates, the period's sales totals, the activity gaps and a summary.

Do not call it to post the updates or the totals, to classify a note, to plan or book a visit, or to decide a follow-up: those steps stay with the caller and the operator.

## What the caller does

- Gathers the day's visit notes, quotations and purchase orders into one request, each tied to an account and its supplier lines.
- Classifies each visit note's outcome as `interest_shown`, `follow_up_requested`, `no_interest` or `information_only`; the skill checks that the value is one of these and does not read the note's text for meaning.
- Supplies each line's last known activity date and the period's opening totals, as its account records service holds them.
- Posts `account_updates` and `sales_totals` as one unit, and nothing when the skill returns an error.
- Reviews `activity_gaps` and decides any follow-up; the skill plans, books and changes no visit.

## Request

The request is one JSON object; an unknown key is refused at every level. Every scalar is a JSON string, except `gap_window_days`, a JSON integer (a boolean is not an integer). The forms of a calendar date, a calendar month, a calendar quarter, a value, an identifier and a currency are matched against the whole string in ASCII, so a trailing line feed fails.

- `action`: Required; `post_activity`.
- `run_date`: Required; the date of the run, a calendar date supplied by the caller.
- `period`: Required; the sales period the totals belong to, a calendar month or a calendar quarter.
- `gap_window_days`: Required; the gap window in days, a JSON integer from 1 to 365, written without a fraction or an exponent.
- `accounts`: Required; a list of 1 to 500 objects, each with exactly the keys `account_id` (an identifier, unique among the accounts) and `lines` (a list of 1 to 20 objects); each line has `line_id` (an identifier, unique within the account), `currency` (three uppercase ASCII letters: the currency of every value on the line) and, optionally, `last_known_activity` (a calendar date: the line's last activity before this batch), and no other key. Two accounts may each have a line of the same identifier, and they are two separate lines.
- `visit_notes`: Required; a list of 0 to 1000 objects, each with exactly the keys `note_id` (an identifier, unique among the notes), `account_id` (an identifier), `line_ids` (a list of 1 to 20 identifiers, unique within the note: the lines discussed), `activity_date` (a calendar date), `outcome` (`interest_shown`, `follow_up_requested`, `no_interest` or `information_only`) and `text` (a note text).
- `quotes`: Required; a list of 0 to 1000 objects, each with exactly the keys `quote_id` (an identifier, unique among the quotations), `account_id` and `line_id` (identifiers), `activity_date` (a calendar date), `value` (a value) and `currency` (three uppercase ASCII letters).
- `orders`: Required; a list of 0 to 1000 purchase orders, each with exactly the keys `order_id` (an identifier, unique among the orders), `account_id` and `line_id` (identifiers), `activity_date` (a calendar date), `value` (a value) and `currency` (three uppercase ASCII letters).
- `opening_totals`: Optional; a list of 0 to 10000 objects, each with exactly the keys `account_id` and `line_id` (identifiers), `value` (a value: the line's sales total at the start of this batch) and `currency` (three uppercase ASCII letters); one entry at most per account line.

## Value forms

- A calendar date is written as a four-digit year, a two-digit month and a two-digit day, joined by hyphens, and must name a real date: April 31 is refused.
- A calendar month is a four-digit year from 0001 to 9999, a hyphen and a two-digit month from 01 to 12; it runs from its first to its last day.
- A calendar quarter is a four-digit year from 0001 to 9999, a hyphen, the letter `Q` and a digit from 1 to 4; `Q1` covers January to March, `Q2` April to June, `Q3` July to September and `Q4` October to December.
- A value is an integer part, `0` or one to twelve digits with no leading zero, optionally followed by a point and one or two digits.
- An identifier is 1 to 40 characters: an ASCII letter or digit, then ASCII letters, digits, `.`, `_` or `-`.
- A note text is 1 to 4000 code points, not made only of U+0020 spaces and line feeds, with no control character other than line feed (U+0000 to U+0009, U+000B to U+001F and U+007F to U+009F are refused) and no unpaired surrogate.

## Account lines

- An account line is an account and one of its lines. The account lines are taken in account order, then in line order within the account, and each list of account lines in the result keeps this order unless its field states another.
- A record is a visit note, a quotation, an order or an opening total. A quotation, an order or an opening total belongs to the account line named by its `account_id` and `line_id`; a note belongs to the account line of each of its `line_ids`.

## Sums

- Values are only added, in decimal arithmetic with a private context of fixed settings; every sum is exact, and no returned value depends on the caller's decimal context.
- Each value is returned with exactly two decimals, with no exponent, no thousands separator and no sign.

## Update entries

- `account_updates` holds one entry per account line to which at least one note, quotation or order of the batch belongs.
- Each entry holds `account_id`, `line_id` and `currency` (the account line), `contact_count` (the number of notes that belong to the line), `quote_count` and `quoted_value` (the number of quotations on the line and the sum of their values), `order_count` and `ordered_value` (the number of orders on the line and the sum of their values), `note_outcomes` (one object with `note_id` and `outcome` per note of the line, in the order of `visit_notes`), `quote_ids` and `order_ids` (the identifiers of the line's quotations and orders, in input order) and `last_activity_in_batch` (the latest `activity_date` among the line's notes, quotations and orders).

## Sales totals

- `sales_totals` holds one entry per account line, for every line of every account, with `account_id`, `line_id`, `currency`, `opening_total` (the line's opening total, or `0.00` when `opening_totals` has no entry for it), `period_orders` (the sum of the values of the batch's orders on the line, or `0.00` when it has none) and `closing_total` (`opening_total` plus `period_orders`).

## The gap rule

- A line's last activity is the latest of its `last_known_activity`, when supplied, and the activity dates of the batch's notes, quotations and orders that belong to it; its age is `run_date` minus its last activity, in whole days.
- A line with no last activity is listed with the reason `no_recorded_activity`. A line whose age is greater than `gap_window_days` is listed with the reason `no_activity_within_window`; an age equal to the window is within it.
- `activity_gaps` lists the lines with `no_recorded_activity` first, in account-line order, then the lines with `no_activity_within_window`, by age from the oldest down, lines of equal age in account-line order.
- Each gap entry holds `account_id`, `line_id`, `reason`, `last_activity` (the date, or null with `no_recorded_activity`) and `age_days` (an integer, or null with `no_recorded_activity`).

## Result

A completed result holds these fields, in this order:

- `status`: `completed`; an error envelope has `error` instead.
- `run_date`: the run date, written as a calendar date.
- `period`: the period, as supplied.
- `period_start`: the first day of the period, written as a calendar date.
- `period_end`: the last day of the period, written as a calendar date.
- `account_updates`: the update entries, in account-line order.
- `sales_totals`: the sales totals, in account-line order.
- `activity_gaps`: the gap entries, in the order stated under The gap rule.
- `summary`: an object with `accounts_updated` (the number of distinct accounts in `account_updates`), `lines_updated` (the number of entries of `account_updates`), `note_count`, `quote_count` and `order_count` (the numbers of notes, quotations and orders in the batch) and `gaps_found` (the number of entries of `activity_gaps`).

## Errors

An error envelope with a code from the error registry means the request did not meet the contract: correct the input rather than retry it unchanged. The fault code `INTERNAL_ERROR` is not a contract violation; its `detail` holds only `reason` and `exception`.

- An error returns `{"status": "error", "error": {"code": ..., "detail": ...}}` with no update, no total and no gap entry.
- For a code of the error registry, `detail` holds `reason`, a fixed lowercase token, and `path` when the failure has a location; a detail holds no value of the request.
- `path` is built from the listed key names and array indexes, for example `quotes[0].line_id`. For an unknown key, `path` names the object that holds it, never the key itself, and there is no `path` when the key is at the top level.
- For `INTERNAL_ERROR`, an unexpected fault, `reason` is `internal_error` and `exception` the class name of the exception.

The checks run in this order; the first failing check gives the code, and no later check runs:

1. `INVALID_REQUEST`: the request is not an object; `action` is absent, not a string or not `post_activity`; a key is unknown, or a required key is missing; a field or a list entry has the wrong JSON type; a count or an integer is outside its bounds; an identifier, currency or period does not match its form; a note text breaks its rule; an `outcome` is outside its four values.
2. `INVALID_DATE`: `run_date`, a `last_known_activity` or an `activity_date` does not match its form or names no calendar date.
3. `INVALID_AMOUNT`: the `value` of a quotation, an order or an opening total does not match its form.
4. `DUPLICATE_IDENTIFIER`: an `account_id` occurs twice among the accounts, then a `line_id` twice within one account, then a `note_id`, `quote_id` or `order_id` twice in its list, then a line twice in one note's `line_ids`, then two opening totals for one account line.
5. `UNKNOWN_ACCOUNT`: a record names an `account_id` that is not listed.
6. `UNKNOWN_SUPPLIER_LINE`: a record names a line that its account does not have.
7. `CURRENCY_MISMATCH`: a quotation, an order or an opening total has a `currency` other than its line's currency.
8. `ACTIVITY_DATE_OUT_OF_RANGE`: a `last_known_activity` is after `run_date`, the accounts being checked first; or the `activity_date` of a note, a quotation or an order is before the period's first day, after its last day, or after `run_date`.

Within a check, unless the check states its own order, fields are taken in the order of the Request section, array entries by index, and the keys of an entry in their listed order; the records are taken in the order notes, quotations, orders, opening totals. Within a check, an unknown key of an object is reported before that object's listed keys are checked.

## Bundle layout

The skill lives in `skills/office/account_line_activity_posting_and_gap_monitor/`. See [Skill anatomy](../introduction.md#skill-anatomy).

### Effect (`skill.py`)

- `skill.py`: the checks, the account lines, the update entries, the sums, the gap rule and the result, in Python with the standard library and the registry's skill base class.

### Directive (`instructions.md`)

- `instructions.md`: the request, value forms, rules, result and errors stated here, which an agent reads to call the skill.

### Reference (`schemas/`)

- `schemas/`: JSON Schemas of the request and the result, for reference; the skill applies the rules of `instructions.md` in its own code.

### Fixtures (`fixtures/`)

- `fixtures/`: synthetic request and expected-result pairs, and `card_ui_samples.json`, the result of one of them.

### Manifest (`manifest.yaml`)

- `manifest.yaml`: the registry entry; its parameter schema is flat, with `action` the one required key, and the skill checks the other rules of `instructions.md` itself.

### Tests (`test_skill.py`)

- `test_skill.py`: the bundle's tests. The repository's guards also run over the bundle as pre-merge checks.

## Environment

The skill reads no environment variable and no file and calls no service; each input is passed to `execute()`.

## Usage Examples

Guides: [Usage index](../usage/README.md), [Agent loops](../usage/agent_loops.md). No skill-specific API keys.

Use `bundle["class"]()` in the snippets below; explicit `bundle["module"].AccountLineActivityPostingAndGapMonitorSkill()` also works. In each snippet the model belongs to your agent; the skill's `execute()` makes no model call.

Sample user message: *Post today's account activity and list the account lines without recent activity.*

The provider snippets share this compact setup:

```python
import json
import os

with open(
    os.path.join(
        "skills", "office", "account_line_activity_posting_and_gap_monitor", "fixtures", "day_batch_with_one_stale_line_params.json"
    )
) as f:
    POSTING_PARAMS = json.load(f)
USER_MESSAGE = (
    "Post the day's account activity with the activity posting tool and list the activity gaps. "
    f"Request: {json.dumps(POSTING_PARAMS)}"
)
```

### Gemini

```python
import google.genai as genai
from google.genai import types
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("office/account_line_activity_posting_and_gap_monitor")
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
        print(result["status"], result.get("activity_gaps", result.get("error")))
```

### Claude

```python
import os

import anthropic
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("office/account_line_activity_posting_and_gap_monitor")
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
        print(result["status"], result.get("activity_gaps", result.get("error")))
```

### OpenAI

```python
import json
import os

from openai import OpenAI
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("office/account_line_activity_posting_and_gap_monitor")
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
    print(result["status"], result.get("activity_gaps", result.get("error")))
```

### DeepSeek

```python
import json
import os

from openai import OpenAI
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("office/account_line_activity_posting_and_gap_monitor")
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
    print(result["status"], result.get("activity_gaps", result.get("error")))
```

### Ollama (prompt mode)

```python
import json

from skill_assay.core.loader import SkillLoader

bundle = SkillLoader.load_skill("office/account_line_activity_posting_and_gap_monitor")
skill = bundle["class"]()
prompt = (
    "You may call tools as JSON blocks.\n"
    f"Tool: {bundle['manifest']['name']}\n"
    f"Instructions:\n{bundle['instructions']}\n"
    f"User: {USER_MESSAGE}"
)
print(prompt)
# When the model emits JSON tool args, pass them to execute:
result = skill.execute(POSTING_PARAMS)
print(json.dumps(result, indent=2))
```

## Limitations (v0.1)

- One day's batch per call; the skill keeps nothing between calls.
- The run date, the last known activity dates and the opening totals are taken as supplied: the skill reads no clock and confirms none of them elsewhere.

---

<!-- skill-history:begin -->
## Skill history

This bundle was written in this repository. Its provenance is anchored in
this repository (`anchor: repository` in `manifest.yaml`, with the content
hash refreshed whenever a bundle file changes). It is published with the
package release whose changelog lists it.
<!-- skill-history:end -->
