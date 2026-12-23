# Scheduled Literature Sample Dispatch

**Domain:** `office`
**Skill ID:** `office/scheduled_literature_sample_dispatch`
**Issuer:** [@mrmasa88](https://github.com/mrmasa88) ([AO](https://github.com/0x-AO-Protocol)) · **Project contact:** m@orblabs.ch
<!-- skill-doc-meta:begin -->
**Version**: `0.1.0`
<!-- skill-doc-meta:end -->
**Maturity:** Provisional — available for evaluation; interfaces or behavior may change in a compatible or documented breaking release.
**Recommended install:** `pip install "agent-skill-assay[office_scheduled_literature_sample_dispatch]"`. See [Install extras](../usage/install_extras.md).

[Skill Library](README.md) · [Testing](../TESTING.md)

Prepare a batch of planned literature and sample dispatches under an exclusion rule and a sample budget, and release its dispatch instructions and log entries on a recorded approval of that exact batch.

The skill takes a dispatch date, a sample budget, an exclusion rule, the recipients with their attributes, an item catalogue and the planned recipient-item lines. It drops the planned lines whose recipient the exclusion rule disqualifies, prices the remaining lines, checks the sample spend against the budget cap and binds the batch to a reference computed from its content. With `prepare` it returns the batch awaiting the operator's decision; with `release` it checks the operator's recorded decision against that reference and, on an approval, returns one dispatch instruction and one log entry per batch line.

The skill is deterministic and makes no model call. It sends nothing, ships nothing and writes no record: the caller carries out each send and shipment and writes each log entry from the returned data.

## Commitments

1. Dispatch instructions and log entries are returned only for a `release` request whose approval names the batch's own reference and approves it.
2. The batch reference changes when the date, the currency, a batch line, an item's kind, a quantity or a line cost changes, so the approval of one batch does not match a changed batch.
3. A planned line whose recipient the exclusion rule disqualifies is left out of the batch.
4. A request whose cumulative sample spend would be greater than the budget cap fails, and no batch is returned.

## When to call it

- `prepare`: build the batch and return it awaiting the operator's decision, with no dispatch instruction and no log entry.
- `release`: build the same batch, check the recorded decision against its reference, and return the dispatch instructions and log entries on an approval, or neither on a rejection.

Do not call it to send literature, ship samples, write customer records or choose who should receive an item: those steps stay with the caller and the operator.

## What the caller does

- Gathers the recipients, their attributes, the item catalogue and the planned lines, and passes them in the request.
- Shows a prepared batch to the operator and records the operator's decision, which a `release` request carries as `approval`.
- Carries out each dispatch instruction of a released batch, a send or a shipment, and writes each log entry under its `record_key`.
- Reports any line whose send, shipment or record write did not complete; the skill does not observe them.
- Supplies the time stamp of the log entries (`release_timestamp`) and keeps `budget.spend_to_date` current between runs, including the sample cost of each released batch.

## Request

The request is one JSON object; an unknown key is refused at every level. Every scalar is a JSON string, except `quantity`, a JSON integer (a boolean is not an integer). The forms of a calendar date, a UTC time stamp, a money amount, a percentage, an identifier, an attribute name, a batch reference and a currency are matched against the whole string in ASCII, so a trailing line feed fails.

- `action`: Required; `prepare` or `release`.
- `dispatch_date`: Required; the scheduled date of the batch, a calendar date.
- `budget`: Required; an object with exactly the keys `income_base` (a money amount above zero), `planned_share_percent` (a percentage), `spend_to_date` (a money amount: the sample spend already booked against this budget) and `currency` (three uppercase ASCII letters; every money amount of the request is in this currency).
- `exclusion_rule`: Required; an object with exactly the keys `attribute` (an attribute name) and `disqualifying_values` (a list of 1 to 20 one-line texts).
- `recipients`: Required; a list of 1 to 500 objects, each with exactly the keys `recipient_id` (an identifier, unique among the recipients) and `attributes` (an object of 0 to 20 entries, each key an attribute name and each value a one-line text).
- `items`: Required; a list of 1 to 200 objects, each with exactly the keys `item_id` (an identifier, unique among the items), `kind` (`printed_literature`, `digital_literature` or `sample`) and `unit_cost` (a money amount).
- `planned_dispatches`: Required; a list of 1 to 1000 objects, each with exactly the keys `line_id` (an identifier, unique among the planned lines), `recipient_id` and `item_id` (identifiers of a listed recipient and a listed item) and `quantity` (a JSON integer from 1 to 10000, written without a fraction or an exponent); the batch keeps this order.
- `approval`: Required with `release` and refused with `prepare`; an object with exactly the keys `batch_reference` (a batch reference), `decision` (`approved` or `rejected`) and `approver_ref` (an identifier of the operator who decided).
- `release_timestamp`: Required with `release` and refused with `prepare`; a UTC time stamp, copied to every log entry as supplied.

## Value forms

- A calendar date is written as a four-digit year, a two-digit month and a two-digit day, joined by hyphens, and must name a real date: February 30 is refused.
- A UTC time stamp is a calendar date, the letter `T`, a two-digit hour, minute and second joined by colons, and the letter `Z`; the hour runs from 00 to 23, and the minute and the second from 00 to 59.
- A money amount is an integer part, `0` or one to twelve digits with no leading zero, optionally followed by a point and one or two digits.
- A percentage has the form of a money amount with an integer part of one to three digits, and is at most 100.
- An identifier is 1 to 40 characters: an ASCII letter or digit, then ASCII letters, digits, `.`, `_` or `-`.
- An attribute name is 1 to 40 characters: a lowercase ASCII letter, then lowercase ASCII letters, digits or `_`.
- A batch reference is `SDB-` followed by 16 lowercase hexadecimal digits.
- A one-line text is 1 to 64 code points, not made only of U+0020 spaces, with no control character (U+0000 to U+001F and U+007F to U+009F) and no unpaired surrogate.

## The exclusion rule

- A value is compared after removing U+0020 spaces at both ends and folding the ASCII letters `A` to `Z` to `a` to `z`; no other character changes.
- A recipient is disqualified when the value of its attribute named by `exclusion_rule.attribute`, compared this way, equals one of the `disqualifying_values`, compared this way.
- Each recipient named by a planned line must carry that attribute; a request in which one does not fails with `EXCLUSION_ATTRIBUTE_MISSING`. A recipient named by no planned line is not evaluated.
- The batch is the planned lines whose recipient is not disqualified, in planned order.

## Figures

- A line cost is the line's `quantity` times its item's `unit_cost`.
- `sample_cost_total` is the sum of the line costs of the batch lines whose item kind is `sample`, and `literature_cost_total` the sum of the line costs of the other batch lines.
- `budget_cap` is `income_base` times `planned_share_percent` divided by 100, rounded down to the cent, so the cap is not above the exact quotient.
- The cumulative sample spend is `spend_to_date` plus `sample_cost_total`. When it is greater than `budget_cap`, the request fails with `BUDGET_EXCEEDED`; a cumulative spend equal to the cap passes.
- `budget_remaining_after` is `budget_cap` minus the cumulative sample spend.
- Line costs and sums are exact. Each computed money figure is returned with exactly two decimals, with no exponent, no thousands separator and no sign. Each `unit_cost` is returned exactly as supplied.
- The figures are computed in decimal arithmetic with a private context of fixed settings, so no returned value depends on the caller's decimal context.

## The batch reference

- `batch_reference` is `SDB-` followed by the first 16 characters of the lowercase hexadecimal SHA-256 digest of the batch text, encoded as UTF-8.
- The batch text is these lines, joined by a line feed with none at the end: `batch-v2`; `date=` and the dispatch date; `currency=` and `budget.currency`; for each batch line, in batch order, `line=` and its `line_id`, `recipient_id`, `item_id`, item `kind`, `quantity` and line cost, separated by `|`; and `total=` and the sum of `sample_cost_total` and `literature_cost_total`. Dates and money figures are written as the result writes them, and the quantity in decimal digits.
- The reference changes when the date, the currency, a batch line, an item's kind, a quantity or a line cost changes. The budget figures, the exclusion rule and the dropped lines enter it only through the batch lines they leave.
- An item's kind decides the channel of its lines, so a batch in which an item's kind changed gets a new reference, and the approval of the earlier batch does not match it.

## The decision

- With `prepare`, `batch_status` is `awaiting_approval`, `awaiting_approval` is true, and `dispatch_instructions` and `dispatch_log` are empty lists.
- With `release`, an approval whose `batch_reference` equals the batch's reference and whose `decision` is `approved` gives `batch_status` `released`, with one dispatch instruction and one log entry per batch line.
- With `release`, an approval whose `batch_reference` equals the batch's reference and whose `decision` is `rejected` gives `batch_status` `rejected`, and `dispatch_instructions` and `dispatch_log` are empty lists.
- With `release`, an approval whose `batch_reference` differs from the batch's reference fails with `APPROVAL_MISMATCH`, whatever its decision.
- `awaiting_approval` means the batch must not go out yet; `rejected` means the operator declined it.

## Result

A completed result holds these fields, in this order:

- `status`: `completed`; an error envelope has `error` instead.
- `batch_status`: `awaiting_approval`, `released` or `rejected`, as stated under The decision.
- `awaiting_approval`: true exactly when `batch_status` is `awaiting_approval`.
- `batch_reference`: the batch reference, as computed under The batch reference.
- `dispatch_date`: the dispatch date, written as a calendar date.
- `currency`: the currency of every money figure, `budget.currency`.
- `dispatch_list`: one object per batch line, in batch order, with `line_id`, `recipient_id`, `item_id`, `kind`, `quantity`, `unit_cost` (the supplied string, unchanged) and `line_cost`.
- `excluded_count`: the number of distinct recipients, named by planned lines, that the exclusion rule disqualifies.
- `excluded_recipient_ids`: those recipients, in the order of their first planned line; an empty list when there is none.
- `sample_cost_total`: the sample cost of the batch, as computed under Figures.
- `literature_cost_total`: the literature cost of the batch, as computed under Figures.
- `budget_cap`: the budget cap, as computed under Figures.
- `budget_remaining_after`: the budget cap minus the cumulative sample spend; `0.00` when the two are equal.
- `dispatch_instructions`: for a released batch, one object per batch line, in batch order, with `line_id`, `channel` (`send` for an item of kind `digital_literature`, `shipment` for `printed_literature` and `sample`), `recipient_id`, `item_id` and `quantity`; otherwise an empty list.
- `dispatch_log`: for a released batch, one object per batch line, in batch order, with `record_key` (the batch reference, `/` and the `line_id`), `line_id`, `recipient_id`, `item_id`, `quantity`, `logged_at` (`release_timestamp` as supplied) and `approver_ref` (from `approval`); otherwise an empty list.
- `record_count`: the number of entries of `dispatch_log`, which the caller writes.

## Errors

An error envelope with a code from the error registry means the request did not meet the contract: correct the input rather than retry it unchanged. The fault code `INTERNAL_ERROR` is not a contract violation; its `detail` holds only `reason` and `exception`.

- An error returns `{"status": "error", "error": {"code": ..., "detail": ...}}` with no batch, no dispatch instruction and no log entry.
- For a code of the error registry, `detail` holds `reason`, a fixed lowercase token, and `path` when the failure has a location; a detail holds no value of the request.
- `path` is built from the listed key names and array indexes, for example `planned_dispatches[1].line_id`. For an unknown key, `path` names the object that holds it, never the key itself, and there is no `path` when the key is at the top level.
- For `INTERNAL_ERROR`, an unexpected fault, `reason` is `internal_error` and `exception` the class name of the exception.

The checks run in this order; the first failing check gives the code, and no later check runs:

1. `INVALID_REQUEST`: the request is not an object; `action` is absent, not a string or not `prepare` or `release`; a key is unknown, or a required key is missing; a value has the wrong JSON type; a count or an integer is outside its bounds; an identifier, batch reference, attribute name or currency does not match its form; a one-line text breaks its rule; a `kind` or `decision` is outside its values; `approval` or `release_timestamp` is absent with `release` or present with `prepare`.
2. `INVALID_DATE`: `dispatch_date` or `release_timestamp` does not match its form or names no calendar date, or a time stamp's hour, minute or second is outside its range.
3. `INVALID_AMOUNT`: `income_base`, `planned_share_percent`, `spend_to_date` or a `unit_cost` does not match its form or its bound.
4. `DUPLICATE_IDENTIFIER`: a `recipient_id` occurs twice among the recipients, then an `item_id` twice among the items, then a `line_id` twice among the planned lines.
5. `UNKNOWN_RECIPIENT`: a planned line, the first in planned order, names no listed recipient.
6. `UNKNOWN_ITEM`: a planned line, the first in planned order, names no listed item.
7. `EXCLUSION_ATTRIBUTE_MISSING`: a recipient named by a planned line, the first in planned order, has no attribute named by `exclusion_rule.attribute`.
8. `NOTHING_TO_DISPATCH`: the exclusion rule disqualifies the recipient of each planned line.
9. `BUDGET_EXCEEDED`: the cumulative sample spend is greater than `budget_cap`.
10. `APPROVAL_MISMATCH`: with `release`, `approval.batch_reference` differs from the batch's reference.

Within a check, fields are taken in the order of the Request section, array entries by index, and the keys of an entry in their listed order. In each object, an unknown key is reported before the listed keys are checked.

## Bundle layout

The skill lives in `skills/office/scheduled_literature_sample_dispatch/`. See [Skill anatomy](../introduction.md#skill-anatomy).

### Effect (`skill.py`)

- `skill.py`: the checks, the exclusion rule, the figures, the batch reference and the result, in Python with the standard library and the registry's skill base class.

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

Use `bundle["class"]()` in the snippets below; explicit `bundle["module"].ScheduledLiteratureSampleDispatchSkill()` also works. In each snippet the model belongs to your agent; the skill's `execute()` makes no model call.

Sample user message: *Release the approved literature and sample batch and list the dispatch instructions.*

The provider snippets share this compact setup:

```python
import json
import os

with open(
    os.path.join(
        "skills", "office", "scheduled_literature_sample_dispatch", "fixtures", "release_on_matching_approval_params.json"
    )
) as f:
    RELEASE_PARAMS = json.load(f)
USER_MESSAGE = (
    "Release the approved batch with the sample dispatch tool and list the dispatch instructions. "
    f"Request: {json.dumps(RELEASE_PARAMS)}"
)
```

### Gemini

```python
import google.genai as genai
from google.genai import types
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("office/scheduled_literature_sample_dispatch")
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
        print(result["status"], result.get("dispatch_instructions", result.get("error")))
```

### Claude

```python
import os

import anthropic
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("office/scheduled_literature_sample_dispatch")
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
        print(result["status"], result.get("dispatch_instructions", result.get("error")))
```

### OpenAI

```python
import json
import os

from openai import OpenAI
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("office/scheduled_literature_sample_dispatch")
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
    print(result["status"], result.get("dispatch_instructions", result.get("error")))
```

### DeepSeek

```python
import json
import os

from openai import OpenAI
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("office/scheduled_literature_sample_dispatch")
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
    print(result["status"], result.get("dispatch_instructions", result.get("error")))
```

### Ollama (prompt mode)

```python
import json

from skill_assay.core.loader import SkillLoader

bundle = SkillLoader.load_skill("office/scheduled_literature_sample_dispatch")
skill = bundle["class"]()
prompt = (
    "You may call tools as JSON blocks.\n"
    f"Tool: {bundle['manifest']['name']}\n"
    f"Instructions:\n{bundle['instructions']}\n"
    f"User: {USER_MESSAGE}"
)
print(prompt)
# When the model emits JSON tool args, pass them to execute:
result = skill.execute(RELEASE_PARAMS)
print(json.dumps(result, indent=2))
```

## Limitations (v0.1)

- One batch per call; the skill keeps nothing between calls.
- The decision, the time stamp and the spend to date are taken as supplied: the skill reads no clock and confirms none of them elsewhere.

---

<!-- skill-history:begin -->
## Skill history

This bundle was written in this repository. Its provenance is anchored in
this repository (`anchor: repository` in `manifest.yaml`, with the content
hash refreshed whenever a bundle file changes). It is published with the
package release whose changelog lists it.
<!-- skill-history:end -->
