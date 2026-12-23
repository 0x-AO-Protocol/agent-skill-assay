# After Sales Resolution Drafter

**Domain:** `customer_support`
**Skill ID:** `customer_support/after_sales_resolution_drafter`
**Issuer:** [@mrmasa88](https://github.com/mrmasa88) ([AO](https://github.com/0x-AO-Protocol)) · **Project contact:** m@orblabs.ch
<!-- skill-doc-meta:begin -->
**Version**: `0.1.0`
<!-- skill-doc-meta:end -->
**Maturity:** Provisional — available for evaluation; interfaces or behavior may change in a compatible or documented breaking release.
**Recommended install:** `pip install "agent-skill-assay[customer_support_after_sales_resolution_drafter]"`. See [Install extras](../usage/install_extras.md).

[Skill Library](README.md) · [Testing](../TESTING.md)

The skill takes a client's open issue, the client account with its prior resolutions, the documentation excerpts that the caller selected, the topics the operator answers, the topics reserved for the vendor and the response window. It returns the routing of the issue, whether the response window was kept, the issue's tracking, an escalation block and an expansion-lead block. With `scaffold` it also returns the structure the reply must follow; with `check_draft` it checks the structure, references, citations, caveats and figures of the reply written by the caller's agent, reads the person's recorded decision, and returns the checked reply, its citations, the approval status and the account log entries for the caller to store.

The skill is deterministic and makes no model call: `execute()` reads only its request and uses no network, clock, file, environment or randomness, so identical requests return identical results on the same Python version, whose Unicode database decides which characters the first step of the figure rule reads as decimal digits, and no returned value depends on the thread's decimal context or on the hash seed. The repository runs its static and dynamic guards over the bundle as pre-merge checks.

## When not to use

- Not for routing by reading the text of an issue: routing follows the topic identifier and the two topic lists only.
- Not for writing, approving or sending a reply: the skill checks a reply that the caller's agent wrote and that a person decides on.
- Not for a live or in-person consultation with the client.

## Commitments

1. It reads only the request and never changes it; it sends, delivers and stores nothing, and it does not wait for the person's decision, which it takes as an input.
2. It returns either a result or an error envelope with one code from a closed registry; an unexpected fault returns `INTERNAL_ERROR` instead of raising an exception.
3. It returns every checked reply for a person's decision and reports that decision in `approval_status`; a reply that fails a check returns an error, never a result.

## Who does what

- The caller's agent writes the reply, in English, from the scaffold; the skill writes no reply text, checks the reply it receives and fails closed at the first breach.
- The caller selects the documentation excerpts for the issue and passes each with its section reference; the skill reads each excerpt's text only to validate it and to check the figures of the statements that cite it, and never returns that text.
- The caller measures the elapsed hours, supplies the run date and declares the expansion signal of the issue.
- The caller records the person's decision before a `check_draft` call, sends the reply only after a result with `approval_status` `approved` for it, passes an escalation to the vendor named in `escalation.vendor_ref` and stores each account log entry once per `entry_ref`.
- The person who reviews the reply judges its meaning: whether each statement agrees with the excerpts it cites, whether the reply is correct and suitable for the client, and whether the opening and the closing stay clear of any answer on a matter reserved for the vendor or outside scope. Passing the checks establishes none of these.

## Routing, window and blocks

- An issue whose `topic_id` is in `operator_topics` gets `routing_action` `answer` and `state_on_release` `resolved`, and its reply holds 1 to 12 statements.
- An issue whose `topic_id` is in `vendor_topics` gets `routing_action` `escalate_to_vendor` and `state_on_release` `escalated`, and its reply holds no statement.
- An issue whose `topic_id` is on neither list gets `routing_action` `decline_out_of_scope` and `state_on_release` `closed`, and its reply holds no statement.

Escalation template: `Issue {ISSUE} on account {ACCOUNT} concerns topic {TOPIC}, which is reserved for vendor {VENDOR}, and is escalated for the vendor's answer.`, with `issue_ref`, `account_ref`, the issue's `topic_id` and `vendor_ref` in its slots.

Expansion template: `Account {ACCOUNT} raised {PHRASE} in issue {ISSUE}.`, where PHRASE is `an upgrade inquiry` for `upgrade_inquiry` and `an inquiry about an additional service` for `additional_service_inquiry`.

The braces mark the slots of a template, and a rendered summary holds no braces; every slot holds an identifier of the request or, for PHRASE, one of its two fixed phrases, so no free text of the caller enters a summary.

The required caveats are fixed English sentences, listed in this order, each when its condition holds:

- `documentation_scope`: required with `answer`; its text is `This reply is limited to the documentation sections cited above.`
- `vendor_referral`: required with `escalate_to_vendor`; its text is `Your question concerns a matter reserved for the vendor and has been passed to the vendor for an answer.`
- `outside_scope`: required with `decline_out_of_scope`; its text is `Your question is outside the support we provide, so we cannot answer it here.`
- `late_acknowledgement`: required when `within_response_window` is false; its text is `We are sorry that this acknowledgement reaches you after our response window.`

## What the reply checks cover

The reply has three kinds of slot, `opening`, each entry of `statements` and `closing`; the structure rule counts the statements, the bracket and figure rules apply to every slot, the citation rule applies to each statement and the caveat rule to `closing`.

- Structure: with `answer` the reply holds 1 to 12 statements; with `escalate_to_vendor` or `decline_out_of_scope` it holds none, so a referred or declined reply is made of its opening, which may be empty, and its closing, which must hold every required caveat, that route's fixed caveat among them.
- Brackets: a bracketed token is `[`, an identifier matching `[A-Za-z0-9][A-Za-z0-9._-]{0,63}`, and `]`, and every `[` and `]` of a slot must belong to one. A statement may bracket a supplied `section_ref`, `issue_ref` or `account_ref`; the opening and the closing may bracket only `issue_ref` or `account_ref`.
- Citations: each statement brackets at least one supplied `section_ref`, and the excerpts it brackets are its cited excerpts.
- Caveats: each required caveat occurs in `closing` exactly as written, character for character; other text may come before or after it.
- Figures: each bracketed token, brackets included, is first replaced by one space, and then each slot is read in the four steps below; a slot that breaks a step fails the reply.

1. A character that Unicode classes as a decimal digit, other than ASCII `0` to `9` (for example a fullwidth or an Arabic-Indic digit), fails the reply.
2. A token is a maximal run of ASCII letters, digits and `_`. A token that holds a digit and also a letter or `_` is supported only when the whole token is an admitted identifier or a token of an admitted text of the slot.
3. The words two, three, four, five, six, seven, eight, nine, ten, eleven, twelve, thirteen, fourteen, fifteen, sixteen, seventeen, eighteen, nineteen, twenty, thirty, forty, fifty, sixty, seventy, eighty, ninety, hundred, thousand, million, billion, trillion, double, twice, triple, doubled, tripled and halved are figures. Each is matched as a whole word (a maximal run of ASCII letters) in any mix of upper and lower case, and is supported only when it occurs as a word in an admitted text of the slot.
4. Every other digit belongs to a candidate: each maximal run of ASCII digits, commas and points that contains a digit, read after the earlier steps. A comma or point that ends the run is sentence punctuation, not part of the candidate, so `8,000.` reads as `8,000`. A candidate is a number only when it is a run of digits followed by any number of groups of a comma and exactly three digits, and then at most one point followed by digits, or when it is a point followed by digits, such as `.5`; a comma after the point is not a comma group. Any other candidate, such as `5,0000`, `1,0000`, `6.0.0`, `12.50.00`, `1,,000` or `12..50`, is unsupported as a whole and is never read as several smaller numbers.

A number is supported only when the identical run occurs as a number in an admitted text of the slot, the numbers of that text being read by the same steps; nothing is removed or rounded first, so `1,200` is not supported by `1200`, and `.5` is supported only by `.5` itself, not by `0.5` or `5`.

In a run such as `v2.5`, step 2 reads the token `v2` first, and step 4 then reads the remaining `.5` as a number; each must be supported.

The admitted identifiers are `issue_ref`, `account_ref`, `vendor_ref`, every supplied `section_ref` and every topic identifier of the request.

The admitted texts of a statement are the excerpts that statement cites, so each statement's figures are checked against its own citations and not against the other excerpts; the admitted texts of `closing` are its required caveats; `opening` has no admitted text, so a number or a listed number word in the opening fails, while a token that is a whole admitted identifier can still pass there.

No date is admitted as such: each digit run of a date in a slot is read as a number and needs the identical number in an admitted text of the slot.

Superscript and circled digits, single-character fractions, Roman numerals, CJK numerals and number words that are not on the list above are not read as figures; they stay with the person who reviews the reply.

## Check order (fail-closed)

The checks run in the order below, and the first failing check decides the code; nothing after it runs. Within a check, fields follow the field list, except that check 3 uses the sequence stated in its own row. Each pass takes array entries by index and the keys of an entry in their listed order. `scaffold` runs checks 1 to 5. Each reply rule (checks 7 to 10) is checked over the slots it applies to, in the order opening, statements, closing, before the next rule.

1. `INVALID_REQUEST`: the parameters are not an object; `action` is absent, not a string or not one of the two actions; a key is unknown or missing at any level; a value has the wrong JSON type; an integer or an array count is outside its bounds; a reference, topic identifier, section reference or hours value breaks its pattern; a one-line text breaks its rule or its length; a value is outside its closed set; `draft` or `approval` is absent with `check_draft` or present with `scaffold`; or `approver_ref` is absent with `approved` or `rejected`, or present with `pending`.
2. `INVALID_DATE`: `as_of_date` or a `resolved_on` breaks the date pattern or names no calendar date, or a `resolved_on` is after `as_of_date`.
3. `DUPLICATE_IDENTIFIER`: a topic twice in `operator_topics`, a topic twice in `vendor_topics`, a `section_ref` twice, a `section_ref` equal to `issue_ref` or `account_ref`, or a `resolution_ref` twice, checked in that order.
4. `AUTHORITY_CONFLICT`: a topic identifier on both topic lists; `path` names the first such entry of `operator_topics`.
5. `ISSUE_ALREADY_CLOSED`: `issue.status` is `resolved` or `closed`.
6. `DRAFT_STRUCTURE_MISMATCH`: `answer` with no statement, or `escalate_to_vendor` or `decline_out_of_scope` with one or more statements.
7. `DRAFT_UNKNOWN_REFERENCE`: a slot breaks the bracket rule, with a `[` or `]` outside a bracketed token or a bracketed identifier that the slot may not bracket.
8. `DRAFT_CITATION_MISSING`: a statement brackets no supplied `section_ref`.
9. `DRAFT_CAVEAT_MISSING`: a required caveat does not occur in `closing`.
10. `DRAFT_UNSUPPORTED_FIGURE`: a slot breaks the figure rule.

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

- `scaffold`: validates the case and returns the routing, the window, the tracking, the escalation and expansion-lead blocks and the reply scaffold.
- `check_draft`: does the same derivations, checks the reply and the recorded decision, and returns the checked reply, its citations, the approval status and the account log entries.

**Parameters Schema:**

The request is a JSON object, and an unknown key is refused at every level. Integers are JSON integers written without a fraction or an exponent, and a boolean is not an integer; every other scalar is a JSON string. Each pattern below must match the whole value, in ASCII, so a trailing line feed fails.

- Reference (`account_ref`, `issue_ref`, `resolution_ref`, `vendor_ref`, `approver_ref`): `[A-Z0-9][A-Z0-9-]{2,31}`, 3 to 32 characters.
- Topic identifier (`topic_id` and every entry of the two topic lists): `[a-z][a-z0-9_]{1,39}`, 2 to 40 characters.
- Section reference (`section_ref`): `[A-Za-z0-9][A-Za-z0-9._-]{0,31}`, 1 to 32 characters.
- Date: `YYYY-MM-DD` in ASCII digits, naming a real calendar date.
- Hours (`elapsed_hours`): a decimal string matching `(0|[1-9][0-9]{0,4})(\.[0-9]{1,2})?`, with up to five integer digits, no leading zero and at most two decimals.
- One-line text (each excerpt `text` and every part of `draft`): a string within its stated length in code points, with no control character (U+0000 to U+001F and U+007F to U+009F) and no unpaired surrogate; a non-empty one must not consist of spaces (U+0020) only. U+00A0, U+2028, U+2029 and every other character not refused above are ordinary content.

Check 1 uses the following field order.

- `action`: required; `scaffold` or `check_draft`.
- `as_of_date`: required date of this run; every log entry carries it, and no `resolved_on` may be after it.
- `account`: required object with exactly the keys `account_ref` (reference) and `prior_resolutions`, an array of 0 to 100 objects, each with exactly the keys `resolution_ref` (reference, unique among them), `issue_ref` (reference), `topic_id` (topic identifier) and `resolved_on` (date).
- `authority_scope`: required object with exactly the keys `operator_topics` (1 to 100 unique topic identifiers: the topics the operator answers), `vendor_topics` (0 to 100 unique topic identifiers: the topics reserved for the vendor) and `vendor_ref` (reference of the vendor an escalation goes to).
- `issue`: required object with exactly the keys `issue_ref` (reference), `topic_id` (topic identifier), `status` (`new`, `acknowledged`, `in_progress`, `escalated`, `resolved` or `closed`), `elapsed_hours` (hours since the client raised the issue) and `expansion_signal` (`none`, `upgrade_inquiry` or `additional_service_inquiry`, as the caller declares it).
- `response_window_hours`: required JSON integer from 1 to 720, written without a fraction or an exponent.
- `vendor_documentation`: required array of 1 to 50 excerpts, each an object with exactly the keys `section_ref` (section reference, unique, and equal to neither `issue_ref` nor `account_ref`) and `text` (one-line text of 1 to 2,000 code points).
- `draft`: the caller's reply, required with `check_draft` and refused with `scaffold`: an object with exactly the keys `opening` (one-line text of 0 to 300 code points), `statements` (an array of 0 to 12 strings, each one-line text of 1 to 600 code points) and `closing` (one-line text of 1 to 600 code points).
- `approval`: the person's recorded decision, required with `check_draft` and refused with `scaffold`: an object with the key `decision` (`pending`, `approved` or `rejected`) and the key `approver_ref` (reference), which is required with `approved` or `rejected` and refused with `pending`.

A reply holds at most 8,100 code points in all (300 + 12 x 600 + 600); a reply over any bound is refused with `INVALID_REQUEST` before any reply check reads its content.

- `manifest.yaml`: its parameter schema gives one type and one description per top-level field, with `enum` on `action` only; the nested rules are checked by the skill itself, so every error code can be reached through hosts that validate parameters first.

**Outputs Schema:**

- `status`: `completed` for a result, or `error` for an error envelope with `error.code` and `error.detail`.
- `routing_action`: `answer`, `escalate_to_vendor` or `decline_out_of_scope`, by the routing rules.
- `approval_status`: `check_draft` only; `awaiting_approval` for the decision `pending`, `approved` for `approved` and `rejected` for `rejected`.
- `within_response_window`: true when `elapsed_hours` is at most `response_window_hours`, the window being inclusive, and false otherwise; the comparison is exact.
- `issue_tracking`: `issue_ref`, `topic_id`, `current_state` (the supplied `status`), `state_on_release` (the state the issue takes when the approved reply goes out), `closure_on_release` (true when that state is `resolved` or `closed`) and `related_prior_resolutions` (the `resolution_ref` of every prior resolution with the issue's `topic_id`, in input order, or an empty array).
- `escalation`: with `escalate_to_vendor`, `required` true, `vendor_ref` from `authority_scope` and `summary` from the escalation template; with the other routings, `required` false, `vendor_ref` null and `summary` null.
- `expansion_lead`: with `expansion_signal` `none`, `flagged` false, `signal` `none` and `summary` null; otherwise `flagged` true, `signal` the declared code and `summary` from the expansion template.
- `reply_scaffold`: `scaffold` only; in this order, `statement_count` (`{"min": 1, "max": 12}` with `answer`, `{"min": 0, "max": 0}` otherwise), `opening_max_code_points` 300, `statement_max_code_points` 600, `closing_max_code_points` 600, `citable_sections` (every supplied `section_ref` in input order with `answer`, an empty array otherwise), `bracketable_references` (`issue_ref`, then `account_ref`) and `required_caveats` (objects with `caveat_id` and `text`, in the order of the caveat list).
- `documentation_citations`: `check_draft` only; each supplied `section_ref` bracketed in the statements, once, in order of first appearance (statement order, then position in the statement), or an empty array when the reply holds no statement.
- `draft_response`: `check_draft` only; the opening when it is not empty, the statements joined with one space when there are any, and the closing, these parts joined with two line feeds and none of their characters changed.
- `account_log_entries`: `check_draft` only; one entry for each account log row whose condition holds, in row order.

A `scaffold` result holds, in this order: `status`, `routing_action`, `within_response_window`, `issue_tracking`, `escalation`, `expansion_lead` and `reply_scaffold`.

A `check_draft` result holds, in this order: `status`, `routing_action`, `approval_status`, `within_response_window`, `issue_tracking`, `escalation`, `expansion_lead`, `documentation_citations`, `draft_response` and `account_log_entries`.

Dates are written `YYYY-MM-DD`, and supplied identifiers and reply parts are returned exactly as received.

The account log rows, each written when its condition holds:

1. `reply_awaiting_approval`, when the decision is `pending`.
2. `reply_approved`, when the decision is `approved`.
3. `reply_rejected`, when the decision is `rejected`.
4. `resolution_recorded`, when the decision is `approved` and the routing is `answer`.
5. `vendor_escalation_recorded`, when the decision is `approved` and the routing is `escalate_to_vendor`.
6. `expansion_lead_recorded`, when `expansion_signal` is other than `none`.

Each log entry holds, in this order: `entry_ref` (`issue_ref`, a hyphen, the letter `L` and its row number, such as `ISS-2041-L2`), `entry_date` (`as_of_date`), `account_ref`, `issue_ref`, `entry_type`, `routing_action` and `approver_ref` (from the approval, or null with `pending`). The same request gives the same entries, so the caller can store each entry once per `entry_ref`.

An error envelope with a code from the error registry means the request did not meet the contract: correct the input rather than retry it unchanged. The fault code `INTERNAL_ERROR` is not a contract violation; its `detail` holds only `reason` and `exception`.

A code from the error registry returns `{"status": "error", "error": {"code": CODE, "detail": {"reason": REASON, "path": PATH}}}` and no routing, reply, block or log entry; REASON is a fixed lowercase token, and `path` is present only when the failing value has one.

`path` names the failing value by listed key names joined with `.` and array indexes in brackets, such as `draft.statements[1]` or `account.prior_resolutions[0].resolved_on`. For an unknown key, `path` names the object that holds it, never the key itself, and there is no `path` when the unknown key is at the top level or when the parameters are not an object.

In each object, an unknown key is reported before the listed keys are checked.

No detail repeats input text: `reason` is fixed and `path` is built only from listed key names and indexes.

## Environment

The skill takes no environment variable, key or setting: everything it reads is in the request.

## Example Usage (Direct)

```python
import json
import os

from skill_assay.core.loader import SkillLoader

bundle = SkillLoader.load_skill("customer_support/after_sales_resolution_drafter")
skill = bundle["class"]()
root = os.path.join("skills", "customer_support", "after_sales_resolution_drafter", "fixtures")

with open(os.path.join(root, "operator_topic_scaffold_params.json")) as f:
    scaffold = skill.execute(json.load(f))
print(scaffold["routing_action"], scaffold["reply_scaffold"]["citable_sections"])

with open(os.path.join(root, "documented_answer_awaiting_approval_params.json")) as f:
    checked = skill.execute(json.load(f))
print(checked["approval_status"], checked["documentation_citations"])
print(checked["draft_response"])
```

## Usage Examples

Guides: [Usage index](../usage/README.md) and [Agent loops](../usage/agent_loops.md).

The model in the snippets below belongs to the caller's agent, which calls the skill as a tool.

Use `bundle["class"]()` in the snippets below; explicit `bundle["module"].AfterSalesResolutionDrafterSkill()` also works.

Sample user message: *Check my drafted reply to the client's export question and tell me whether it can go to approval.*

The provider snippets share this compact setup:

```python
import json
import os

with open(
    os.path.join(
        "skills",
        "customer_support",
        "after_sales_resolution_drafter",
        "fixtures",
        "documented_answer_awaiting_approval_params.json",
    )
) as f:
    CHECK_PARAMS = json.load(f)
USER_MESSAGE = (
    "Check the drafted reply with the after-sales reply tool and report the result. "
    f"Request: {json.dumps(CHECK_PARAMS)}"
)
```

### Gemini

```python
import google.genai as genai
from google.genai import types
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("customer_support/after_sales_resolution_drafter")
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
        print(result["status"], result.get("approval_status", result.get("error")))
```

### Claude

```python
import os

import anthropic
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("customer_support/after_sales_resolution_drafter")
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
        print(result["status"], result.get("approval_status", result.get("error")))
```

### OpenAI

```python
import json
import os

from openai import OpenAI
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("customer_support/after_sales_resolution_drafter")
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
    print(result["status"], result.get("approval_status", result.get("error")))
```

### DeepSeek

```python
import json
import os

from openai import OpenAI
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("customer_support/after_sales_resolution_drafter")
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
    print(result["status"], result.get("approval_status", result.get("error")))
```

### Ollama (prompt mode)

```python
import json

from skill_assay.core.loader import SkillLoader

bundle = SkillLoader.load_skill("customer_support/after_sales_resolution_drafter")
skill = bundle["class"]()
prompt = (
    "You may call tools as JSON blocks.\n"
    f"Tool: {bundle['manifest']['name']}\n"
    f"Instructions:\n{bundle['instructions']}\n"
    f"User: {USER_MESSAGE}"
)
print(prompt)
# When the model emits JSON tool args, pass them to execute:
result = skill.execute(CHECK_PARAMS)
print(json.dumps(result, indent=2))
```

## Limitations (v0.1)

- English only: the caveats, the templates and the number-word list are English, and the skill does not check the language of the reply.
- One issue per call: the skill keeps no state between calls, and `account.prior_resolutions` is its only record of earlier issues.

---

<!-- skill-history:begin -->
## Skill history

This bundle was written in this repository. Its provenance is anchored in
this repository (`anchor: repository` in `manifest.yaml`, with the content
hash refreshed whenever a bundle file changes). It is published with the
package release whose changelog lists it.
<!-- skill-history:end -->
