# Customer Inquiry Triage Reply Drafter

**Domain:** `customer_support`
**Skill ID:** `customer_support/customer_inquiry_triage_reply_drafter`
**Issuer:** [@mrmasa88](https://github.com/mrmasa88) ([AO](https://github.com/0x-AO-Protocol)) · **Project contact:** m@orblabs.ch
<!-- skill-doc-meta:begin -->
**Version**: `0.1.0`
<!-- skill-doc-meta:end -->
**Maturity:** Provisional — available for evaluation; interfaces or behavior may change in a compatible or documented breaking release.
**Recommended install:** `pip install "agent-skill-assay[customer_support_customer_inquiry_triage_reply_drafter]"`. See [Install extras](../usage/install_extras.md).

[Skill Library](README.md) · [Testing](../TESTING.md)

The skill takes one customer contact (its reference, channel, text, language and arrival time and, when present, the account reference, an earlier case reference and a reported amount discrepancy), the caller's declarations about it, the designated party for legal questions and the log time. It returns the contact's classification and handling, whether a reply may be drafted, the case reference of an escalation, the referral, the reply language, the review state and a log entry. With `triage` it also returns the structure a reply must follow when drafting is permitted; with `check_draft` it checks the references, the case reference and the figures of the reply written by the caller's agent, reads the reviewer's recorded decision, and returns the checked reply.

The skill is deterministic and makes no model call: `execute()` reads only its request and uses no network, clock, file, environment or randomness, so identical requests return identical results on the same Python version, whose Unicode database decides which characters the first step of the figure rule reads as decimal digits, and no returned value depends on the thread's decimal context or on the hash seed. The repository runs its static and dynamic guards over the bundle as pre-merge checks.

## When not to use

- Not for classifying a contact by reading its text: the classification follows structured fields and the caller's declarations only.
- Not for detecting the language of a contact or of a reply: the reply language follows `language` and `default_reply_language` only.
- Not for writing, approving or sending a reply: the skill checks a reply that the caller's agent wrote and that a reviewer decides on.

## Commitments

1. It reads only the request and never changes it; it sends, forwards and stores nothing, and it does not wait for the reviewer's decision, which it takes as an input.
2. It returns either a result or an error envelope with one code from a closed registry; an unexpected fault returns `INTERNAL_ERROR` instead of raising an exception.
3. It refers a contact that needs legal interpretation to the designated party and refuses a check of any reply to such a contact.
4. It returns every checked reply with the reviewer's recorded decision in `review_state`; a reply that fails a check returns an error, never a result.

## Who does what

- The caller's agent writes the reply, in the reply language, from the scaffold; the skill writes no reply text, checks the reply it receives and fails closed at the first breach.
- The caller passes the contact's text as `content`, declares whether the contact is a complaint and whether answering it needs legal interpretation, and names the designated party for legal questions.
- The caller supplies the log time and, for a contact that gives no usable language hint, a fallback reply language.
- The caller records the reviewer's decision before a `check_draft` call, sends the reply only after a result with `review_state` `approved` for it, passes a referred contact to the party named in `referral_to`, opens the case named in `case_reference` in its own case system and stores each log entry once per `entry_ref`.
- The reviewer judges the reply's meaning: whether it answers the contact, whether it is correct and suitable for the customer, and whether it is written in the reply language. Passing the checks establishes none of these.

## Language, classification and handling

The supported reply languages are `de`, `en`, `es`, `fr`, `it` and `pt`.

`reply_language` is `language` when it is a supported code and `default_reply_language` when `language` is `und`; any other case fails with `UNSUPPORTED_LANGUAGE`.

A `default_reply_language` outside the supported set fails even when `language` is itself supported.

The skill selects the reply language from these two fields only: it does not read the contact text or the reply to find a language, and it does not check the language that a reply is written in.

The classification rows are tried in order, and the first row whose condition holds gives `classification`, `handling_action` and `drafting_permitted`:

1. `requires_legal_interpretation` is true: `legal_interpretation`, `refer_to_legal`, drafting not permitted.
2. `reported_discrepancy` is present and its `settled` is false: `unresolved_discrepancy`, `escalate_with_case`, drafting permitted.
3. `contact_kind` is `complaint`: `complaint`, `draft_reply`, drafting permitted.
4. `reported_discrepancy` is present and its `settled` is true: `settled_discrepancy`, `draft_reply`, drafting permitted.
5. `prior_case_reference` is present: `case_follow_up`, `draft_reply`, drafting permitted.
6. None of the above holds: `general_inquiry`, `draft_reply`, drafting permitted.

A contact that needs legal interpretation is referred even when it reports an unsettled discrepancy, because row 1 comes before row 2: it gets no case reference, and every check of a reply to it is refused.

Two of the fields these rows read, `requires_legal_interpretation` and `contact_kind`, are the caller's declarations, and the skill does not test them against the contact text.

With a reported discrepancy, the difference is the absolute value of `observed_amount` minus `expected_amount`, computed exactly and written in the amount form, such as `12.50`.

## What the reply checks cover

Each entry of `draft.paragraphs` is a slot; the bracket and figure rules apply to every paragraph, and the case reference rule applies to the paragraphs together.

- Brackets: a bracketed token is `[`, an identifier matching `[A-Za-z0-9][A-Za-z0-9._-]{0,63}`, and `]`; every `[` and `]` of a paragraph must belong to one, and every bracketed identifier must be a bracketable reference: `contact_ref` or, when present, `account_reference`, `prior_case_reference` or `case_reference`.
- Case reference: with `escalate_with_case`, at least one paragraph brackets `case_reference`.
- Figures: in each paragraph, each bracketed token, brackets included, is first replaced by one space, and then every run of the form `YYYY-MM-DD` that equals the admitted date is replaced by ten spaces; the rest is read in the four steps below, and a paragraph that breaks a step fails the reply.

1. A character that Unicode classes as a decimal digit, other than ASCII `0` to `9` (for example a fullwidth or an Arabic-Indic digit), fails the reply.
2. A token is a maximal run of ASCII letters, digits and `_`. A token that holds a digit and also a letter or `_` is supported only when the whole token is an admitted identifier.
3. The words two, three, four, five, six, seven, eight, nine, ten, eleven, twelve, thirteen, fourteen, fifteen, sixteen, seventeen, eighteen, nineteen, twenty, thirty, forty, fifty, sixty, seventy, eighty, ninety, hundred, thousand, million, billion, trillion, double, twice, triple, doubled, tripled and halved are figures. Each is matched as a whole word (a maximal run of ASCII letters) in any mix of upper and lower case, and each of them fails the reply.
4. Every other digit belongs to a candidate: each maximal run of ASCII digits, commas and points that contains a digit, read after the earlier steps. A comma or point that ends the run is sentence punctuation, not part of the candidate, so `8,000.` reads as `8,000`. A candidate is a number only when it is a run of digits followed by any number of groups of a comma and exactly three digits, and then at most one point followed by digits, or when it is a point followed by digits, such as `.5`; a comma after the point is not a comma group. Any other candidate, such as `5,0000`, `1,0000`, `6.0.0`, `12.50.00`, `1,,000` or `12..50`, is unsupported as a whole and is never read as several smaller numbers.

A number is supported only when, with its commas removed, it equals an admitted figure character for character, so `1,200.00` is supported by an admitted `1200.00`, while `1200` and `1,200` are not, and `.5` is never supported, because every admitted figure has a leading digit and two decimals.

In a run such as `v2.5`, step 2 reads the token `v2` first, which fails unless it is an admitted identifier, and step 4 then reads the remaining `.5`, which is never supported.

The admitted figures are `expected_amount`, `observed_amount` and their difference when a discrepancy is reported, and there are none otherwise; the admitted date is `transaction_date` when a discrepancy is reported, and there is none otherwise.

The admitted figures and the admitted date serve every paragraph of the reply alike.

The admitted identifiers are `contact_ref`, `legal_referral_ref` and, when present, `account_reference`, `prior_case_reference` and `case_reference`.

A date in a paragraph that is not the admitted date is not replaced: each of its digit runs is read as a number in step 4.

The number-word list is English: in a reply in another supported language, a number written in words of that language is read as a figure only when step 3 matches a word of the list in it, such as `six` or `million`, and then it fails the reply, while digits are read in every language.

Superscript and circled digits, single-character fractions, Roman numerals, CJK numerals and number words that are not on the list above are not read as figures; they stay with the reviewer.

## Check order (fail-closed)

The checks run in the order below, and the first failing check decides the code; nothing after it runs. Within one check, fields are taken in the order of the field list, the keys of an object in their listed order and array entries by index. `triage` runs checks 1 to 4. Each reply rule (checks 6 to 8) is checked over every paragraph, in order, before the next rule.

1. `INVALID_REQUEST`: the parameters are not an object; `action` is absent, not a string or not one of the two actions; a key is unknown or missing at any level; a value has the wrong JSON type; an array count is outside its bounds; a reference, case reference, language code, amount or currency breaks its pattern; a contact text or a paragraph breaks its rule or its length; a value is outside its closed set; `draft` or `review` is absent with `check_draft` or present with `triage`; or `reviewer_ref` is absent with `approved` or `rejected`, or present with `pending`.
2. `INVALID_DATE`: `received_at` or `logged_at` breaks the timestamp form or its ranges, or names no calendar date; `logged_at` is earlier than `received_at`; or `transaction_date` breaks the date form or names no calendar date.
3. `UNSUPPORTED_LANGUAGE`: `language` is neither a supported code nor `und`; `language` is `und` with no `default_reply_language`; or a `default_reply_language` is outside the supported set.
4. `INVALID_DISCREPANCY`: `expected_amount` equals `observed_amount` as decimal values, or `transaction_date` is after the date of `received_at`.
5. `DRAFT_NOT_PERMITTED`: `check_draft` for a contact classified `legal_interpretation`.
6. `DRAFT_UNKNOWN_REFERENCE`: a paragraph breaks the bracket rule, with a `[` or `]` outside a bracketed token or a bracketed identifier that is not a bracketable reference.
7. `DRAFT_CASE_REFERENCE_MISSING`: `escalate_with_case` and no paragraph brackets `case_reference`.
8. `DRAFT_UNSUPPORTED_FIGURE`: a paragraph breaks the figure rule.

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

- `triage`: validates the contact and returns its classification, handling, case reference, referral, reply language and log entry, with a reply scaffold when drafting is permitted.
- `check_draft`: does the same derivations, checks the reply and the recorded decision, and returns the checked reply, the review state and a log entry.

**Parameters Schema:**

The request is a JSON object, and an unknown key is refused at every level. Booleans are JSON booleans, and every other scalar is a JSON string. Each pattern below must match the whole value, in ASCII, so a trailing line feed fails.

- Reference (`contact_ref`, `account_reference`, `legal_referral_ref`, `reviewer_ref`): `[A-Z0-9][A-Z0-9-]{2,31}`, 3 to 32 characters.
- Case reference (`prior_case_reference`): `[A-Z0-9][A-Z0-9-]{2,47}`, 3 to 48 characters.
- Language code (`language`, `default_reply_language`): `[a-z]{2,3}`, 2 or 3 lowercase letters.
- Timestamp (`received_at`, `logged_at`): `YYYY-MM-DDThh:mm:ssZ` in ASCII digits, in UTC, naming a real calendar date, with the hour at most 23 and the minute and the second at most 59.
- Date (`transaction_date`): `YYYY-MM-DD` in ASCII digits, naming a real calendar date.
- Amount (`expected_amount`, `observed_amount`): a decimal string matching `(0|[1-9][0-9]{0,11})\.[0-9]{2}`, with up to twelve integer digits, no leading zero and exactly two decimals.
- Currency (`currency`): `[A-Z]{3}`, three capital letters.
- Contact text (`content`): a string of 1 to 20,000 code points with no control character other than the line feed (U+0000 to U+0009, U+000B to U+001F and U+007F to U+009F are refused) and no unpaired surrogate, not made of spaces (U+0020) and line feeds only.
- One-line text (each entry of `draft.paragraphs`): a string of 1 to 1,000 code points with no control character (U+0000 to U+001F and U+007F to U+009F) and no unpaired surrogate, not made of spaces (U+0020) only.

In both kinds of text, U+00A0, U+2028, U+2029 and every other character not refused above are ordinary content.

The fields, in the order the checks take them:

- `action`: required; `triage` or `check_draft`.
- `contact_ref`: required reference of this contact.
- `account_reference`: optional reference of the customer's account.
- `channel`: required; `call_transcript`, `email`, `secure_message` or `web_form`.
- `content`: required contact text; it is checked against its rule, read by no other rule and never returned.
- `language`: required language code; a supported code, or `und` when the contact gives no usable language hint.
- `default_reply_language`: optional language code, used when `language` is `und`.
- `prior_case_reference`: optional case reference of an earlier case that the contact refers to.
- `received_at`: required timestamp of the contact's arrival.
- `logged_at`: required timestamp of the log entry, not earlier than `received_at`.
- `reported_discrepancy`: optional object with exactly the keys `expected_amount` (amount), `observed_amount` (amount, different from `expected_amount` as a decimal value), `currency` (currency), `transaction_date` (date, not after the date of `received_at`) and `settled` (boolean, true when the mismatch has already been settled).
- `contact_kind`: required; `question` or `complaint`, as the caller declares it.
- `requires_legal_interpretation`: required boolean, as the caller declares it.
- `legal_referral_ref`: required reference of the designated party for legal questions.
- `draft`: the caller's reply, required with `check_draft` and refused with `triage`: an object with exactly the key `paragraphs`, an array of 1 to 6 one-line texts.
- `review`: the reviewer's recorded decision, required with `check_draft` and refused with `triage`: an object with the key `decision` (`pending`, `approved` or `rejected`) and the key `reviewer_ref` (reference), which is required with `approved` or `rejected` and refused with `pending`.

A reply holds at most 6,000 code points in all (6 x 1,000); a reply over any bound is refused with `INVALID_REQUEST` before any reply check reads its content.

- `manifest.yaml`: its parameter schema gives one type and one description per top-level field, with `enum` on `action` only; the nested rules are checked by the skill itself, so every error code can be reached through hosts that validate parameters first.

**Outputs Schema:**

- `status`: `completed` for a result, or `error` for an error envelope with `error.code` and `error.detail`.
- `classification`: `legal_interpretation`, `unresolved_discrepancy`, `complaint`, `settled_discrepancy`, `case_follow_up` or `general_inquiry`, by the classification rows.
- `handling_action`: `refer_to_legal`, `escalate_with_case` or `draft_reply`, by the classification rows.
- `drafting_permitted`: false for `legal_interpretation` and true for every other classification.
- `case_reference`: with `escalate_with_case`, `CASE-`, the eight digits of the date of `received_at` (year, month and day), a hyphen and `contact_ref`, such as `CASE-20261120-CT-5521`; null with every other handling.
- `referral_to`: `legal_referral_ref` with `refer_to_legal`, and null with every other handling.
- `reply_language`: a supported code, by the language rule.
- `review_state`: `no_draft` with `triage`; with `check_draft`, `awaiting_review` for the decision `pending`, `approved` for `approved` and `rejected` for `rejected`.
- `draft_reply`: `""` in every `triage` result; with `check_draft`, the paragraphs in order, joined with two line feeds and none of their characters changed.
- `reply_scaffold`: with `triage` when drafting is permitted, and null in every other result; in this order, `paragraph_count` (`{"min": 1, "max": 6}`), `paragraph_max_code_points` 1000, `bracketable_references` (`contact_ref`, then `account_reference`, `prior_case_reference` and `case_reference`, each when present), `required_references` (`[case_reference]` with `escalate_with_case`, an empty array otherwise), `admitted_figures` (`expected_amount`, `observed_amount` and the difference when a discrepancy is reported, an empty array otherwise) and `admitted_dates` (`[transaction_date]` when a discrepancy is reported, an empty array otherwise).
- `log_entry`: one entry with every completed result, by the log rows.

A result of either action holds, in this order: `status`, `classification`, `handling_action`, `drafting_permitted`, `case_reference`, `referral_to`, `reply_language`, `review_state`, `draft_reply`, `reply_scaffold` and `log_entry`.

Timestamps and supplied identifiers are returned exactly as received.

The log rows, each giving the entry's `outcome` when its condition holds:

1. `referred_to_legal`, with `triage` for a contact classified `legal_interpretation`.
2. `awaiting_draft`, with `triage` for every other classification.
3. `awaiting_review`, with `check_draft` and the decision `pending`.
4. `reply_approved`, with `check_draft` and the decision `approved`.
5. `reply_rejected`, with `check_draft` and the decision `rejected`.

The log entry holds, in this order: `entry_ref` (`contact_ref`, a hyphen, the letter `E` and the number of its row, such as `CT-5521-E3`), `contact_ref`, `account_reference` (or null), `channel`, `received_at`, `logged_at`, `classification`, `handling_action`, `complaint` (true when `contact_kind` is `complaint`, whatever the classification), `case_reference` (or null), `outcome` and `reviewer_ref` (from the review, or null). The same request gives the same entry, so the caller can store it once per `entry_ref`.

An error envelope with a code from the error registry means the request did not meet the contract: correct the input rather than retry it unchanged. The fault code `INTERNAL_ERROR` is not a contract violation; its `detail` holds only `reason` and `exception`.

A code from the error registry returns `{"status": "error", "error": {"code": CODE, "detail": {"reason": REASON, "path": PATH}}}` and no classification, reply or log entry; REASON is a fixed lowercase token, and `path` is present only when the failing value has one.

`path` names the failing value by listed key names joined with `.` and array indexes in brackets, such as `draft.paragraphs[1]` or `reported_discrepancy.transaction_date`. For an unknown key, `path` names the object that holds it, never the key itself, and there is no `path` when the unknown key is at the top level or when the parameters are not an object.

In each object, an unknown key is reported before the listed keys are checked.

No detail repeats input text: `reason` is fixed and `path` is built only from listed key names and indexes.

## Environment

The skill takes no environment variable, key or setting: everything it reads is in the request.

## Example Usage (Direct)

```python
import json
import os

from skill_assay.core.loader import SkillLoader

bundle = SkillLoader.load_skill("customer_support/customer_inquiry_triage_reply_drafter")
skill = bundle["class"]()
root = os.path.join("skills", "customer_support", "customer_inquiry_triage_reply_drafter", "fixtures")

with open(os.path.join(root, "general_question_triage_params.json")) as f:
    triaged = skill.execute(json.load(f))
print(triaged["classification"], triaged["reply_scaffold"]["bracketable_references"])

with open(os.path.join(root, "approved_complaint_with_earlier_case_params.json")) as f:
    checked = skill.execute(json.load(f))
print(checked["review_state"], checked["log_entry"]["outcome"])
print(checked["draft_reply"])
```

## Usage Examples

Guides: [Usage index](../usage/README.md) and [Agent loops](../usage/agent_loops.md).

The model in the snippets below belongs to the caller's agent, which calls the skill as a tool.

Use `bundle["class"]()` in the snippets below; explicit `bundle["module"].CustomerInquiryTriageReplyDrafterSkill()` also works.

Sample user message: *Check my drafted reply to the customer's complaint and tell me whether it can go to the reviewer.*

The provider snippets share this compact setup:

```python
import json
import os

with open(
    os.path.join(
        "skills",
        "customer_support",
        "customer_inquiry_triage_reply_drafter",
        "fixtures",
        "approved_complaint_with_earlier_case_params.json",
    )
) as f:
    CHECK_PARAMS = json.load(f)
USER_MESSAGE = (
    "Check the drafted reply with the inquiry reply tool and report the result. "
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
bundle = SkillLoader.load_skill("customer_support/customer_inquiry_triage_reply_drafter")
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
        print(result["status"], result.get("review_state", result.get("error")))
```

### Claude

```python
import os

import anthropic
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("customer_support/customer_inquiry_triage_reply_drafter")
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
        print(result["status"], result.get("review_state", result.get("error")))
```

### OpenAI

```python
import json
import os

from openai import OpenAI
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("customer_support/customer_inquiry_triage_reply_drafter")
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
    print(result["status"], result.get("review_state", result.get("error")))
```

### DeepSeek

```python
import json
import os

from openai import OpenAI
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("customer_support/customer_inquiry_triage_reply_drafter")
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
    print(result["status"], result.get("review_state", result.get("error")))
```

### Ollama (prompt mode)

```python
import json

from skill_assay.core.loader import SkillLoader

bundle = SkillLoader.load_skill("customer_support/customer_inquiry_triage_reply_drafter")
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

- One contact per call: the skill keeps no state between calls, and `prior_case_reference` is its only record of an earlier case.
- One currency per discrepancy: the difference is taken between the two amounts as given, in the one `currency` of the discrepancy, and no amount is converted.

---

<!-- skill-history:begin -->
## Skill history

This bundle was written in this repository. Its provenance is anchored in
this repository (`anchor: repository` in `manifest.yaml`, with the content
hash refreshed whenever a bundle file changes). It is published with the
package release whose changelog lists it.
<!-- skill-history:end -->
