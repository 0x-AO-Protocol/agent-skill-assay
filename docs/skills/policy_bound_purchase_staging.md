# Policy-Bound Purchase Staging

**Domain:** `finance`
**Skill ID:** `finance/policy_bound_purchase_staging`
**Issuer:** [@mrmasa88](https://github.com/mrmasa88) ([AO](https://github.com/0x-AO-Protocol)) · **Project contact:** m@orblabs.ch
<!-- skill-doc-meta:begin -->
**Version**: `0.1.0`
<!-- skill-doc-meta:end -->
**Maturity:** Provisional — available for evaluation; interfaces or behavior may change in a compatible or documented breaking release.
**Recommended install:** `pip install "agent-skill-assay[finance_policy_bound_purchase_staging]"`. See [Install extras](../usage/install_extras.md).

[Skill Library](README.md) · [Testing](../TESTING.md)

Stages one proposed purchase against a written investment policy and the registration state supplied with the call, and never places it. The skill computes the order value (`quantity` times `unit_price`) and the resulting position (`current_position_value` plus the order value) exactly, and runs five screening checks in a fixed order. A completed result lists all five outcomes, and so does a screening error; a request-form or sign-off error lists none. When every check passes it returns the order record and `record_sha256`, the SHA-256 of the record's canonical JSON, and holds the record (`held_pending_approval`) until a call carries a complete granted sign-off for exactly that digest (`approved_for_placement`). `placement_performed` is always `false`: sending the order stays with the caller.

`execute()` makes no model call and uses no network, clock, file or environment; identical requests return identical output. Amounts are decimal strings and every figure is computed exactly in one private decimal context, so no binary floating-point value is read or returned.

## When not to use

- **Not for sales, transfers or cancellations.** The skill stages purchases only.
- **Not without a written policy.** The caps, the permitted list and the registration state must come from the practice's own records; the skill checks them for form and consistency, not for truth.
- **Not a sender.** It never transmits an order to a venue or broker, before or after the sign-off.
- **Not a converter.** Every amount must already be in the policy currency.

## Design split

- **The caller supplies the figures**: the order, the policy, the registration state, the value already held and, on the second call, the recorded sign-off.
- **The skill computes and checks**: the exact order value and resulting position, the five screening checks, the order record and its digest, and whether a sign-off names that digest.
- **A practitioner signs off and the caller places the order.** A held record is a proposal for review; an approved record is ready for the caller to send.

## Sign-off flow

1. Call without `approval`. A completed result is `held_pending_approval` with `record_sha256`.
2. A practitioner reviews the record; the caller records the practitioner's reference and the returned `record_sha256`.
3. Call again with the same request plus `approval: {"granted": true, "approver_reference": "...", "record_sha256": "..."}`. The result is `approved_for_placement` only when the rebuilt record has exactly that digest.

The digest covers the order record only: the order fields as given, the order value, the resulting position, the policy reference, and the registration status with any exemption reference. A change that alters the record gives `APPROVAL_RECORD_MISMATCH`. The caps and the permitted list are not in the record, so changing them leaves the result `approved_for_placement` as long as every screening check still passes. A change that fails a screening check returns that check's code, because screening runs before the sign-off.

With `granted: false` the other two approval fields may be present; they are checked for form and do not change the result.

## Check order (fail-closed)

The first failing check returns its code:

1. **Request form** — `INVALID_REQUEST`: an object with known keys at every level; every field present except the optional ones (`current_position_value`, `approval`, `registration.exemption_reference`, and `approval.approver_reference` and `approval.record_sha256`, which a granted sign-off needs at check 3); each field that is given of the right JSON type and matching its pattern or decimal grammar; `quantity`, `unit_price` and both caps above zero, and `current_position_value` zero or more; 1 to 500 unique permitted instruments; an exemption reference only with the status `exempt`. With more than one fault, the first in the order that `instructions.md` gives is reported.
2. **Screening**, all five always evaluated and listed in `detail.checks` when one fails:
   - `currency_match` → `CURRENCY_MISMATCH`
   - `registration_in_force` → `REGISTRATION_INVALID` (status `unregistered`) or `EXEMPTION_REFERENCE_MISSING` (status `exempt` without a reference)
   - `instrument_on_list` → `INSTRUMENT_NOT_PERMITTED`
   - `order_value_cap` → `ORDER_LIMIT_EXCEEDED`
   - `position_cap` → `POSITION_LIMIT_EXCEEDED`

   Caps are inclusive: a value equal to its cap passes. After a currency mismatch, the order-value and position outcomes compare the supplied figures as written, without conversion.
3. **Sign-off**, only when `granted` is true — `APPROVAL_INCOMPLETE` when the approver reference or the record digest is missing (in that order), then `APPROVAL_RECORD_MISMATCH` when the digest is not the one of this record.

## Bundle layout

The skill lives in `skills/finance/policy_bound_purchase_staging/`. [Skill anatomy](../introduction.md#skill-anatomy). **Contract** — see Manifest Details below. **Assurance** — `test_skill.py` in the bundle.

### Effect (`skill.py`)

Pure Python with the standard library modules `re`, `hashlib`, `json`, `decimal` and `typing`: request checks written out in code, the exact order value and resulting position, the five screening checks, the canonical record digest and the sign-off match. The closed error registry and the one-code fault registry (`INTERNAL_ERROR`) are module constants; the skill reads no file, not even its own manifest.

### Directive (`instructions.md`)

Registry id, when not to use, what the caller owns, the request table, the check order, the output and error shapes, and the sign-off flow.

### Reference (`schemas/`)

JSON Schemas for the request and the output (documentation; the runtime checks every rule in code).

### Fixtures (`fixtures/`)

Nine synthetic reference pairs: a held record, the same record signed off, an exempt practice exactly at the order cap, and one request for each of a currency mismatch, a missing exemption reference, a position above its cap, a sign-off for another record, a zero quantity and an instrument off the permitted list. `card_ui_samples.json` is the output of the held example.

## Manifest Details

**Parameters Schema:**
* `order` (object, required): `instrument_id` (`[A-Z0-9.-]{1,32}`), `quantity` (above zero, up to 12 integer digits and 6 decimals), `unit_price` (above zero, up to 12 integer digits and 8 decimals), `currency` (`[A-Z]{3}`), `account_reference`.
* `policy` (object, required): `policy_reference`, `currency`, `max_order_value` and `max_position_value` (above zero), `permitted_instruments` (1 to 500 unique ids).
* `registration` (object, required): `status` (`registered`, `exempt`, `unregistered`) and, only with `exempt`, `exemption_reference`.
* `current_position_value` (string, optional): the value already held, in the policy currency; `0` when absent.
* `approval` (object, optional): `granted` and, when it is true, `approver_reference` and `record_sha256`.

Each quoted pattern is the one the code compiles, applied with ASCII rules, and the whole value must match. A decimal string matches `(?:0|[1-9][0-9]{0,17})(?:\.[0-9]{1,8})?`; `quantity` matches `(?:0|[1-9][0-9]{0,11})(?:\.[0-9]{1,6})?` and `unit_price` matches `(?:0|[1-9][0-9]{0,11})(?:\.[0-9]{1,8})?`. ASCII digits only, no sign, exponent, separator or space. JSON numbers are rejected. The manifest parameter schema is flat (one `type` and a description per field); the nested rules are checked in code, so every error code can be reached through hosts that validate parameters first.

**Outputs Schema:**
* `status` (string): `completed`, or `error` for a contract violation (a code from the error registry) or an internal fault (`INTERNAL_ERROR`).
* `staging_status` (string): `held_pending_approval` or `approved_for_placement`.
* `order_record` (object): `account_reference`, `currency`, `exemption_reference` (exempt only), `instrument_id`, `order_value`, `policy_reference`, `quantity`, `registration_status`, `resulting_position_value`, `unit_price`.
* `record_sha256` (string): SHA-256 of `json.dumps(order_record, sort_keys=True, separators=(",", ":"), ensure_ascii=False)` encoded as UTF-8.
* `checks` (array): the five checks in order, each `{name, passed}`.
* `placement_performed` (boolean): always `false`.
* `approver_reference` (string): only with `approved_for_placement`.

Contract violations return `{"status": "error", "error": {"code", "detail"}}`. `detail` holds a fixed `reason`, the `field` path when one applies and, for the six screening codes, `checks` with the outcomes of all five checks. No error carries an order record or a digest, and no detail repeats an input value.

**Error registry (closed, in check order):** `INVALID_REQUEST`, `CURRENCY_MISMATCH`, `REGISTRATION_INVALID`, `EXEMPTION_REFERENCE_MISSING`, `INSTRUMENT_NOT_PERMITTED`, `ORDER_LIMIT_EXCEEDED`, `POSITION_LIMIT_EXCEEDED`, `APPROVAL_INCOMPLETE`, `APPROVAL_RECORD_MISMATCH`. **Fault registry (one code):** `INTERNAL_ERROR`, returned only when an unexpected exception escapes the checks.

## Environment

No environment variables. Fully offline; all inputs are passed to `execute()`. Reads no file, not even inside its bundle.

## Example Usage (Direct)

```python
import json
import os

from skill_assay.core.loader import SkillLoader

bundle = SkillLoader.load_skill("finance/policy_bound_purchase_staging")
skill = bundle["class"]()
root = os.path.join("skills", "finance", "policy_bound_purchase_staging", "fixtures")

with open(os.path.join(root, "held_pending_approval_params.json")) as f:
    request = json.load(f)
held = skill.execute(request)
print(held["staging_status"], held["record_sha256"])
print(held["order_record"])

# After a practitioner signs off the held record:
request["approval"] = {
    "granted": True,
    "approver_reference": "PRAC-12",
    "record_sha256": held["record_sha256"],
}
approved = skill.execute(request)
print(approved["staging_status"], approved["placement_performed"])
```

## Usage Examples

Guides: [Usage index](../usage/README.md) · [Agent loops](../usage/agent_loops.md). No skill-specific API keys.

The skill's `execute()` makes no model call: in the snippets below the model belongs to the caller's agent, which calls the skill as a tool.

Use `bundle["class"]()` in the snippets below; explicit `bundle["module"].PolicyBoundPurchaseStagingSkill()` also works.

Sample user message: *Stage this bond purchase under our investment policy and tell me whether it is ready for sign-off.*

The provider snippets share this compact setup:

```python
import json
import os

with open(
    os.path.join(
        "skills",
        "finance",
        "policy_bound_purchase_staging",
        "fixtures",
        "held_pending_approval_params.json",
    )
) as f:
    STAGE_PARAMS = json.load(f)
USER_MESSAGE = (
    "Stage this purchase with the purchase staging tool and tell me whether it "
    f"is ready for sign-off. Request: {json.dumps(STAGE_PARAMS)}"
)
```

### Gemini

```python
import google.genai as genai
from google.genai import types
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("finance/policy_bound_purchase_staging")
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
        print(result["status"], result.get("staging_status", result.get("error")))
```

### Claude

```python
import os

import anthropic
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("finance/policy_bound_purchase_staging")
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
        print(result["status"], result.get("staging_status", result.get("error")))
```

### OpenAI

```python
import json
import os

from openai import OpenAI
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("finance/policy_bound_purchase_staging")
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
    print(result["status"], result.get("staging_status", result.get("error")))
```

### DeepSeek

```python
import json
import os

from openai import OpenAI
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("finance/policy_bound_purchase_staging")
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
    print(result["status"], result.get("staging_status", result.get("error")))
```

### Ollama (prompt mode)

```python
import json

from skill_assay.core.loader import SkillLoader

bundle = SkillLoader.load_skill("finance/policy_bound_purchase_staging")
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

- **Purchases only, one order per call.** Sales, transfers, cancellations and baskets are outside this version.
- **No currency conversion.** Every amount must already be in the policy currency.
- **Form and consistency, not truth.** The skill cannot tell whether a cap, a permitted list or a registration state is current; the caller supplies them from its records.
- **No placement.** An approved record is ready for the caller to send; the skill never sends it.

---

<!-- skill-history:begin -->
## Skill history

This bundle was written in this repository. Its provenance is anchored in
this repository (`anchor: repository` in `manifest.yaml`, with the content
hash refreshed whenever a bundle file changes). It is published with the
package release whose changelog lists it.
<!-- skill-history:end -->
