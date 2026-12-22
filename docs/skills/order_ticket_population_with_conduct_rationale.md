# Order Ticket Population With Conduct Rationale

**Domain:** `compliance`
**Skill ID:** `compliance/order_ticket_population_with_conduct_rationale`
**Issuer:** [@mrmasa88](https://github.com/mrmasa88) ([AO](https://github.com/0x-AO-Protocol)) · **Project contact:** m@orblabs.ch
<!-- skill-doc-meta:begin -->
**Version**: `0.1.0`
<!-- skill-doc-meta:end -->
**Maturity:** Provisional — available for evaluation; interfaces or behavior may change in a compatible or documented breaking release.
**Recommended install:** `pip install "agent-skill-assay[compliance_order_ticket_population_with_conduct_rationale]"`. See [Install extras](../usage/install_extras.md).

[Skill Library](README.md) · [Testing](../TESTING.md)

The skill takes one client instruction to buy or sell an instrument, the client's profile, the declared standard of conduct, the client, account and advisor references and, when present, advisor notes; to stage a ticket it also takes the staging date, the retention period, the storage location and the justification written by the caller's agent. With `scaffold` it checks the order fields and returns the structure a justification must follow: the points to cite with their supplied values, the references that may be bracketed and the admitted figures. With `stage_ticket` it also checks the justification's citations, their agreement with the profile, their coverage of the points and its figures, and returns the populated ticket, its validation block, its retention record and the next step.

The skill is deterministic and makes no model call: `execute()` reads only its request and uses no network, clock, file, environment or randomness, so identical requests return identical results on the same Python version, whose Unicode database decides which characters the first step of the figure rule reads as decimal digits, and no returned value depends on the thread's decimal context or on the hash seed. The repository runs its static and dynamic guards over the bundle as pre-merge checks.

## When not to use

- Not for submitting, amending or routing an order: the skill stages a ticket for review and has no action that submits one.
- Not for judging whether an order suits a client: the checks compare cited values with the supplied profile and figures with the request and the profile.
- Not for writing a justification: the skill checks one that the caller's agent wrote.

## Commitments

1. It reads only the request and never changes it; it sends, submits and stores nothing, and it does not wait for the review of the staged ticket.
2. It returns either a result or an error envelope with one code from a closed registry; an unexpected fault returns `INTERNAL_ERROR` instead of raising an exception.
3. It returns a ticket only when every check has passed, with the instrument, side, quantity and prices exactly as received.
4. It refuses a justification that cites a value other than the supplied one, leaves a citable point uncited, or breaks the figure rule.

## Who does what

- The caller's agent writes the justification from the scaffold; the skill writes no justification text, checks the justification it receives and fails closed at the first breach.
- The caller passes the client's instruction as `request` and the client's profile as `client_profile`, declares the standard of conduct that applies in `conduct_standard`, and may pass advisor notes.
- The caller chooses the staging date, the retention period and the storage location: `retention_years` has no default, and the skill returns the location without opening it.
- The caller stores the returned ticket and retention record at that location and keeps them at least until `retention_end`, has a reviewer review the staged ticket after the run, and takes every later step: amending, approving or routing the order to an execution venue.
- The reviewer judges the justification's meaning: whether its reasoning meets the declared standard of conduct, whether its prose outside the citations agrees with the profile, and whether the order suits the client. Passing the checks establishes none of these.

## Order fields

The order-type table gives the prices that each order type takes:

- `market`: no `limit_price` and no `stop_price`.
- `limit`: `limit_price` required, no `stop_price`.
- `stop`: `stop_price` required, no `limit_price`.
- `stop_limit`: `limit_price` and `stop_price` both required.

A price that the order type takes must be present and a price that it does not take must be absent; otherwise the order fails with `ORDER_FIELDS_INCONSISTENT`.

`quantity` and every supplied price must be greater than zero, compared exactly as decimal values; a value equal to zero fails with `ORDER_FIELDS_INCONSISTENT`.

## What the justification checks cover

Each entry of `justification.paragraphs` is a slot; the reference, agreement and figure rules apply to every paragraph, and the coverage rule applies to the paragraphs together.

The citable points are, in this fixed order, `conduct_standard`, `investment_objective`, `risk_tolerance`, `time_horizon`, `liquidity_need`, `investment_experience` and, only when it is supplied, `post_trade_concentration_percent`; the supplied value of a point is the value of the input field of that name (`conduct_standard` at the top level, the others in `client_profile`), as received.

- Citation: `[`, a point name matching `[a-z_]{1,40}`, `=`, a value matching `[A-Za-z0-9._-]{1,32}`, and `]`, such as `[risk_tolerance=moderate]`.
- Bracketed reference: `[`, an identifier matching `[A-Za-z0-9][A-Za-z0-9._-]{0,63}`, and `]`; the bracketable references are `client_reference`, `account_reference`, `advisor_reference`, `request.request_ref` and `request.instrument`.
- Reference rule: every `[` opens a token that ends at the next `]`, and the text between them must form a citation or a bracketed reference; a `]` outside such a token fails. Every citation names a citable point, and every bracketed reference is a bracketable reference.
- Agreement rule: every citation's value equals the supplied value of its point, character for character; a point cited more than once is checked at each citation.
- Coverage rule: every citable point is cited at least once across the paragraphs.
- Figure rule: in each paragraph, each citation and each bracketed reference, brackets included, is first replaced by one space; the rest is read in the four steps below, and a paragraph that breaks a step fails the justification.

1. A character that Unicode classes as a decimal digit, other than ASCII `0` to `9` (for example a fullwidth or an Arabic-Indic digit), fails the justification.
2. A token is a maximal run of ASCII letters, digits and `_`. A token that holds a digit and also a letter or `_` is supported only when the whole token is an admitted identifier.
3. The words two, three, four, five, six, seven, eight, nine, ten, eleven, twelve, thirteen, fourteen, fifteen, sixteen, seventeen, eighteen, nineteen, twenty, thirty, forty, fifty, sixty, seventy, eighty, ninety, hundred, thousand, million, billion, trillion, double, twice, triple, doubled, tripled and halved are figures. Each is matched as a whole word (a maximal run of ASCII letters) in any mix of upper and lower case, and each of them fails the justification.
4. Every other digit belongs to a candidate: each maximal run of ASCII digits, commas and points that contains a digit, read after the earlier steps. A comma or point that ends the run is sentence punctuation, not part of the candidate, so `8,000.` reads as `8,000`. A candidate is a number only when it is a run of digits followed by any number of groups of a comma and exactly three digits, and then at most one point followed by digits, or when it is a point followed by digits, such as `.5`; a comma after the point is not a comma group. Any other candidate, such as `5,0000`, `1,0000`, `6.0.0`, `12.50.00`, `1,,000` or `12..50`, is unsupported as a whole and is never read as several smaller numbers.

A number is supported only when, with its commas removed, it equals an admitted figure character for character, so `1,200` is supported by an admitted `1200`, while `1200.0` is not, and `.5` is never supported, because every admitted figure has a leading digit.

In a run such as `v2.5`, step 2 reads the token `v2` first, which fails unless it is an admitted identifier, and step 4 then reads the remaining `.5`, which is never supported.

The admitted figures are `quantity`, then `limit_price` and `stop_price` when supplied, then `post_trade_concentration_percent` when supplied, each as received; they serve every paragraph of the justification alike.

The admitted identifiers are the five bracketable references: `client_reference`, `account_reference`, `advisor_reference`, `request.request_ref` and `request.instrument`.

No date is admitted: a date written in digits, such as `2026-11-24`, is read as the numbers `2026`, `11` and `24`, and it fails unless each of them is an admitted figure.

A reference that holds a hyphen or a point is not an admitted token when it is written without brackets: its pieces are read by the steps above like any other text, and the scaffold lists the references so that they can be bracketed.

The agreement rule does not read the words around a citation: a value stated in prose without a citation is not compared with the profile, and `advisor_notes` is read by none of these rules.

The number-word list is English: in a justification in another language, a number written in words of that language is read as a figure only when step 3 matches a word of the list in it, such as `six` or `million`, and then it fails the justification, while digits are read in every language.

Superscript and circled digits, single-character fractions, Roman numerals, CJK numerals and number words that are not on the list above are not read as figures; they stay with the reviewer.

## Check order (fail-closed)

The checks run in the order below, and the first failing check decides the code; nothing after it runs. Within one check, fields are taken in the order of the field list, the keys of an object in their listed order and array entries by index. `scaffold` runs checks 1 to 3. Each justification rule (checks 4 to 7) is checked over every paragraph, in order, before the next rule.

1. `INVALID_REQUEST`: the parameters are not an object; `action` is absent, not a string or not one of the two actions; a key is unknown or missing at any level; a value has the wrong JSON type; an array count is outside its bounds; a reference, instrument, quantity, price, percentage, currency or location breaks its pattern; a note or a paragraph breaks its rule or its length; a value is outside its closed set; `retention_years` is outside 1 to 30; or `staged_on`, `retention_years`, `storage_location` or `justification` is absent with `stage_ticket` or present with `scaffold`.
2. `INVALID_DATE`: `request.received_at` breaks the timestamp form or its ranges, or names no calendar date; `staged_on` breaks the date form or names no calendar date; `staged_on` is earlier than the date of `request.received_at`; or the end year of the retention is after 9999.
3. `ORDER_FIELDS_INCONSISTENT`: a price that the order type takes is absent, or a price that it does not take is present; or `quantity` or a supplied price equals zero.
4. `JUSTIFICATION_UNKNOWN_REFERENCE`: a paragraph breaks the reference rule.
5. `JUSTIFICATION_CONTRADICTS_PROFILE`: a paragraph breaks the agreement rule.
6. `JUSTIFICATION_POINT_MISSING`: a citable point is cited in no paragraph.
7. `JUSTIFICATION_UNSUPPORTED_FIGURE`: a paragraph breaks the figure rule.

The fault registry has one code, `INTERNAL_ERROR`, returned only when an unexpected exception escapes the checks; its `reason` is `internal_error` and its `exception` is the class name of that exception, with no message and no input text.

## Bundle layout

### Effect (`skill.py`)

- `skill.py`: the runtime; `execute(params)` returns a result or an error envelope.

### Directive (`instructions.md`)

- `instructions.md`: the text that states every rule, pattern, bound and check of the skill.

### Reference (`schemas/`)

- `schemas/`: the request and result shapes, for documentation; the checks, their order and their errors are those stated in `instructions.md`, and a request that the request schema accepts can still be refused.

### Fixtures (`fixtures/`)

- `fixtures/`: example requests with their expected results, one pair per case, and `card_ui_samples.json`, the result that the card shows.

## Manifest Details

**Actions:**

- `scaffold`: validates the request, the profile and the order fields, and returns the justification scaffold.
- `stage_ticket`: does the same checks, checks the justification, and returns the populated ticket, the validation block, the retention record and the next step.

**Parameters Schema:**

The request is a JSON object, and an unknown key is refused at every level. `retention_years` is a JSON integer, written without a fraction or an exponent, and a boolean is refused; every other scalar is a JSON string. Each pattern below must match the whole value, in ASCII, so a trailing line feed fails.

- Reference (`client_reference`, `account_reference`, `advisor_reference`, `request.request_ref`): `[A-Z0-9][A-Z0-9-]{2,31}`, 3 to 32 characters.
- Instrument (`request.instrument`): `[A-Z0-9][A-Z0-9.-]{0,23}`, 1 to 24 characters.
- Quantity (`request.quantity`): a decimal string matching `(0|[1-9][0-9]{0,11})(\.[0-9]{1,6})?`, with up to twelve integer digits, no leading zero and up to six decimals.
- Price (`request.limit_price`, `request.stop_price`): a decimal string matching `(0|[1-9][0-9]{0,11})(\.[0-9]{1,8})?`, with up to twelve integer digits, no leading zero and up to eight decimals.
- Percentage (`client_profile.post_trade_concentration_percent`): a decimal string matching `100(\.0{1,2})?|[1-9]?[0-9](\.[0-9]{1,2})?`, from 0 to 100 with at most two decimals.
- Currency (`request.currency`): `[A-Z]{3}`, three capital letters.
- Timestamp (`request.received_at`): `YYYY-MM-DDThh:mm:ssZ` in ASCII digits, in UTC, naming a real calendar date, with the hour at most 23 and the minute and the second at most 59.
- Date (`staged_on`): `YYYY-MM-DD` in ASCII digits, naming a real calendar date.
- Location (`storage_location`): `[A-Za-z0-9][A-Za-z0-9._/-]{0,127}`, 1 to 128 characters.
- Note text (`advisor_notes`): a string of 1 to 4,000 code points with no control character other than the line feed (U+0000 to U+0009, U+000B to U+001F and U+007F to U+009F are refused) and no unpaired surrogate, not made of spaces (U+0020) and line feeds only.
- One-line text (each entry of `justification.paragraphs`): a string of 1 to 1,000 code points with no control character (U+0000 to U+001F and U+007F to U+009F) and no unpaired surrogate, not made of spaces (U+0020) only.

In both kinds of text, U+00A0, U+2028, U+2029 and every other character not refused above are ordinary content.

The fields, in the order the checks take them:

- `action`: required; `scaffold` or `stage_ticket`.
- `client_reference`: required reference of the client.
- `account_reference`: required reference of the client's account.
- `advisor_reference`: required reference of the advisor.
- `conduct_standard`: required; `best_interest`, `suitability` or `fiduciary`, as the caller declares it.
- `request`: required object with the client's instruction, with the keys `request_ref`, `instrument`, `asset_class`, `side`, `quantity`, `order_type`, `limit_price`, `stop_price`, `time_in_force`, `currency`, `received_at` and `solicitation`, each a string; every key is required except `limit_price` and `stop_price`, whose presence the order-type table rules.
- `request.request_ref`: required reference of this request.
- `request.instrument`: required instrument.
- `request.asset_class`: required; `equity`, `bond`, `fund` or `option`.
- `request.side`: required; `buy` or `sell`.
- `request.quantity`: required quantity, greater than zero.
- `request.order_type`: required; `market`, `limit`, `stop` or `stop_limit`.
- `request.limit_price`: the limit price, a price greater than zero, present or absent as the order-type table rules.
- `request.stop_price`: the stop price, a price greater than zero, present or absent as the order-type table rules.
- `request.time_in_force`: required; `day`, `good_till_cancelled`, `immediate_or_cancel` or `fill_or_kill`.
- `request.currency`: required currency.
- `request.received_at`: required timestamp of the instruction's receipt.
- `request.solicitation`: required; `solicited` or `unsolicited`.
- `client_profile`: required object with the client's profile, with the keys `investment_objective`, `risk_tolerance`, `time_horizon`, `liquidity_need`, `investment_experience` and `post_trade_concentration_percent`, each a string; every key is required except `post_trade_concentration_percent`.
- `client_profile.investment_objective`: required; `capital_preservation`, `income`, `growth` or `speculation`.
- `client_profile.risk_tolerance`: required risk tolerance; `low`, `moderate` or `high`.
- `client_profile.time_horizon`: required; `short`, `medium` or `long`.
- `client_profile.liquidity_need`: required liquidity need; `low`, `moderate` or `high`.
- `client_profile.investment_experience`: required; `none`, `limited`, `good` or `extensive`.
- `client_profile.post_trade_concentration_percent`: optional percentage, the share of the account that the position would hold after the order.
- `advisor_notes`: optional note text; it is checked against its rule, read by no other rule and copied into the ticket unchanged.
- `staged_on`: the staging date, required with `stage_ticket` and refused with `scaffold`; not earlier than the date of `request.received_at`.
- `retention_years`: the retention period in years, required with `stage_ticket` and refused with `scaffold`: an integer from 1 to 30, written without a fraction or an exponent, with no default.
- `storage_location`: the location where the caller stores the ticket, required with `stage_ticket` and refused with `scaffold`; it is checked against its pattern, returned in the retention record and never opened.
- `justification`: the caller's justification, required with `stage_ticket` and refused with `scaffold`: an object with exactly the key `paragraphs`, an array of 1 to 4 one-line texts.

A justification holds at most 4,000 code points in all (4 x 1,000); a justification over any bound is refused with `INVALID_REQUEST` before any justification check reads its content.

- `manifest.yaml`: its parameter schema gives one type and one description per top-level field, with `enum` on `action` only; the nested rules are checked by the skill itself, so every error code can be reached through hosts that validate parameters first.

**Outputs Schema:**

- `status`: `completed` for a result, or `error` for an error envelope with `error.code` and `error.detail`.
- `ticket_status`: `awaiting_justification` with `scaffold`, and `staged_for_review` with `stage_ticket`.
- `next_step`: `supply_justification` with `scaffold`, and `await_review` with `stage_ticket`.
- `ticket`: with `stage_ticket`, the staged ticket, by the ticket fields; null with `scaffold`.
- `validation`: an object with the key `checks`, the checks that ran, in the check order, each as `{"check": NAME, "result": "passed"}`: the first three with `scaffold` and all seven with `stage_ticket`.
- `retention`: with `stage_ticket`, the retention record, by the retention fields; null with `scaffold`.
- `justification_scaffold`: with `scaffold`, and null with `stage_ticket`; in this order, `paragraph_count` (`{"min": 1, "max": 4}`), `paragraph_max_code_points` 1000, `required_citations` (one object `{"point", "value"}` per citable point, in the fixed order, with its supplied value), `bracketable_references` (`client_reference`, `account_reference`, `advisor_reference`, `request.request_ref` and `request.instrument`, in that order) and `admitted_figures` (the admitted figures, in their order); in both lists a value equal to an earlier entry is listed once.

A result of either action holds, in this order: `status`, `ticket_status`, `next_step`, `ticket`, `validation`, `retention` and `justification_scaffold`.

The check names, in the check order, are `request_fields`, `dates`, `order_fields`, `justification_references`, `justification_agreement`, `justification_coverage` and `justification_figures`.

The ticket fields, in this order: `ticket_ref` (`TKT-` followed by `request.request_ref`, such as `TKT-RQ-90311`), `client_reference`, `account_reference`, `advisor_reference` and `conduct_standard` (each as received), `request` (every key of the request in the order of the field list, as the received string, with `limit_price` and `stop_price` null when absent), `client_profile` (every key of the profile in that order, as received, with `post_trade_concentration_percent` null when absent), `justification` (the paragraphs in order, joined with two line feeds and none of their characters changed), `cited_points` (one object `{"point", "value"}` per citable point, in the fixed order, with its supplied value), `advisor_notes` (as received, or null) and `staged_on` (as received).

The retention fields, in this order: `storage_location` (as received), `retention_years` (as received), `retention_start` (`staged_on`, as received) and `retention_end`.

`retention_end` has the year of `staged_on` plus `retention_years` and the same month and day, except that when `staged_on` is 29 February and the end year is not a leap year, it is 28 February of the end year; a year is a leap year when it is divisible by 4 and not by 100, or when it is divisible by 400. An end year after 9999 fails with `INVALID_DATE`.

With `scaffold`, the request and the order fields passed and no ticket exists yet: the caller's agent writes the justification, and the caller calls `stage_ticket`.

With `stage_ticket`, every check passed: the caller stores the ticket and the retention record where the reviewer picks them up.

No value of `ticket_status` or `next_step` names a submission, and the skill has no action that submits, amends or releases a ticket.

Timestamps, dates, decimal strings and identifiers are returned exactly as received, and dates are compared as calendar dates.

An error envelope with a code from the error registry means the request did not meet the contract: correct the input rather than retry it unchanged. The fault code `INTERNAL_ERROR` is not a contract violation; its `detail` holds only `reason` and `exception`.

A code from the error registry returns `{"status": "error", "error": {"code": CODE, "detail": {"reason": REASON, "path": PATH}}}` and no ticket, validation block, retention record or scaffold; REASON is a fixed lowercase token, and `path` is present only when the failing value has one.

`path` names the failing value by listed key names joined with `.` and array indexes in brackets, such as `justification.paragraphs[1]` or `client_profile.risk_tolerance`. For an unknown key, `path` names the object that holds it, never the key itself, and there is no `path` when the unknown key is at the top level or when the parameters are not an object.

In each object, an unknown key is reported before the listed keys are checked.

No detail repeats input text: `reason` is fixed and `path` is built only from listed key names and indexes.

## Environment

The skill takes no environment variable, key or setting: everything it reads is in the request.

## Example Usage (Direct)

```python
import json
import os

from skill_assay.core.loader import SkillLoader

bundle = SkillLoader.load_skill("compliance/order_ticket_population_with_conduct_rationale")
skill = bundle["class"]()
root = os.path.join("skills", "compliance", "order_ticket_population_with_conduct_rationale", "fixtures")

with open(os.path.join(root, "limit_purchase_scaffold_params.json")) as f:
    scaffolded = skill.execute(json.load(f))
print(scaffolded["ticket_status"], scaffolded["justification_scaffold"]["admitted_figures"])

with open(os.path.join(root, "limit_purchase_staged_params.json")) as f:
    staged = skill.execute(json.load(f))
print(staged["ticket_status"], staged["retention"]["retention_end"])
print(staged["ticket"]["justification"])
```

## Usage Examples

Guides: [Usage index](../usage/README.md) and [Agent loops](../usage/agent_loops.md).

The model in the snippets below belongs to the caller's agent, which calls the skill as a tool.

Use `bundle["class"]()` in the snippets below; explicit `bundle["module"].OrderTicketPopulationWithConductRationaleSkill()` also works.

Sample user message: *Stage the order ticket for the client's limit purchase with the justification you wrote, and tell me whether it is ready for review.*

The provider snippets share this compact setup:

```python
import json
import os

with open(
    os.path.join(
        "skills",
        "compliance",
        "order_ticket_population_with_conduct_rationale",
        "fixtures",
        "limit_purchase_staged_params.json",
    )
) as f:
    STAGE_PARAMS = json.load(f)
USER_MESSAGE = (
    "Stage the order ticket with the order ticket tool and report the result. "
    f"Request: {json.dumps(STAGE_PARAMS)}"
)
```

### Gemini

```python
import google.genai as genai
from google.genai import types
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("compliance/order_ticket_population_with_conduct_rationale")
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
        print(result["status"], result.get("ticket_status", result.get("error")))
```

### Claude

```python
import os

import anthropic
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("compliance/order_ticket_population_with_conduct_rationale")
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
        print(result["status"], result.get("ticket_status", result.get("error")))
```

### OpenAI

```python
import json
import os

from openai import OpenAI
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("compliance/order_ticket_population_with_conduct_rationale")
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
    print(result["status"], result.get("ticket_status", result.get("error")))
```

### DeepSeek

```python
import json
import os

from openai import OpenAI
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("compliance/order_ticket_population_with_conduct_rationale")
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
    print(result["status"], result.get("ticket_status", result.get("error")))
```

### Ollama (prompt mode)

```python
import json

from skill_assay.core.loader import SkillLoader

bundle = SkillLoader.load_skill("compliance/order_ticket_population_with_conduct_rationale")
skill = bundle["class"]()
prompt = (
    "You may call tools as JSON blocks.\n"
    f"Tool: {bundle['manifest']['name']}\n"
    f"Instructions:\n{bundle['instructions']}\n"
    f"User: {USER_MESSAGE}"
)
print(prompt)
# When the model emits JSON tool args, pass them to execute:
result = skill.execute(STAGE_PARAMS)
print(json.dumps(result, indent=2))
```

## Limitations (v0.1)

- One client instruction per call: the skill keeps no state between calls and reads no earlier ticket.
- One currency per instruction: `request.currency` is checked against its pattern and copied into the ticket, and no price is converted.

---

<!-- skill-history:begin -->
## Skill history

This bundle was written in this repository. Its provenance is anchored in
this repository (`anchor: repository` in `manifest.yaml`, with the content
hash refreshed whenever a bundle file changes). It is published with the
package release whose changelog lists it.
<!-- skill-history:end -->
