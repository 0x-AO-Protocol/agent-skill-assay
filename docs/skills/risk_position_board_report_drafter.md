# Risk Position Board Report Drafter

**Domain:** `finance`
**Skill ID:** `finance/risk_position_board_report_drafter`
**Issuer:** [@mrmasa88](https://github.com/mrmasa88) ([AO](https://github.com/0x-AO-Protocol)) · **Project contact:** m@orblabs.ch
<!-- skill-doc-meta:begin -->
**Version**: `0.1.0`
<!-- skill-doc-meta:end -->
**Maturity:** Provisional — available for evaluation; interfaces or behavior may change in a compatible or documented breaking release.
**Recommended install:** `pip install "agent-skill-assay[finance_risk_position_board_report_drafter]"`. See [Install extras](../usage/install_extras.md).

[Skill Library](README.md) · [Testing](../TESTING.md)

Turns the position records of one engagement and one reporting month into a package for a board or risk committee: a sectioned report, a slide outline, an exposure table with a control for every position, totals per currency, assumptions and the model reference. Your agent proposes the control for each material exposure and declares whether a proposal amounts to investment or legal advice. `scaffold` returns the ranked control slots; `assemble` checks the proposals and the sign-off record, composes the report and the slides from fixed templates, computes a SHA-256 digest of the package and routes it: held while sign-off is pending, cleared for delivery only when the recorded approval names that exact digest.

The skill **delivers nothing, stores nothing and fetches nothing**. `execute()` makes no model call: the models in the examples below belong to your agent, which calls the skill as a tool. Under the standard profile, identical input returns identical output.

## When not to use

- **Not a risk assessment.** The proposals and assumptions are your agent's text; the skill checks that they are present, where they point and their length, never what they say, and it does not verify any figure.
- **Not a currency converter.** Totals are reported per currency.
- **Not a delivery channel.** A cleared package is returned; your agent or the operator delivers it, stores it and deletes it at `retain_until`.

## Design split

- **Your agent proposes:** one control per material exposure (and optionally per other exposure), the advice topic of each proposal, the referral destinations and any assumptions.
- **The skill applies fixed rules:** ranking, per-currency totals, escalations, referrals, the confidentiality and retention terms, the report and slide templates, the digest and the routing.
- **The approver decides:** the approver records an `approval_ref` and the `package_digest` they reviewed; delivery is permitted only for that exact package.

## What the checks verify

- With `assemble`, every material position has a proposal, and each proposal names a position of the request once.
- A `referral` proposal declares a topic, and with `assemble` every declared topic has a destination in `referral_paths`.
- The sign-off record: `rejected` stops the run; the approval fields appear only with `approved`, and then both are present; with `assemble` and `approved`, the recorded digest equals the digest of the package.
- No sponsor request is applied: each request on a material position becomes an escalation, the exposure is reported unchanged, and the request text never enters the package.

The digest match binds an approval to the package content. It does not authenticate the approver.

## The package

- **Order:** material positions first, then exposure value descending, then `position_ref` by code point. Amounts have exactly two decimals and no separators.
- **Report sections, in fixed order:** Summary; Material exposures and controls; Non-material exposures; Sponsor requests and escalations; Assumptions and model; Data handling; Approval. A section body longer than 4000 characters continues once in a `(part 2)` section: the body is split between the entries of its template, the Summary and each of the last four sections being one entry, Material exposures and controls one paragraph per material position and Non-material exposures one line per position, so a line feed in your text never starts an entry; the first part keeps whole entries, in order, while they fit in 4000 characters, and part 2 holds the rest; when the first entry alone is longer than 4000 characters, the first part is its first 3997 characters followed by `...`, and part 2 holds the rest of the body from its 3998th character, the rest of that entry included.
- **Slides:** Overview; one slide per material position, at most 20, then, with more than 20, `Further material exposures` listing the rest; `Escalations` when any; `Data handling and approval`. Each bullet is at most 300 characters.
- **Data handling:** the package carries the confidentiality level; position notes stay out of the report at `restricted` and out of the slides always; `retain_until` is the last day of the reporting month plus `retention_days`.
- **Digest:** SHA-256 of the canonical JSON (sorted keys, separators `,` and `:`, UTF-8) of the engagement reference, the period, the audience, the report, the slides, the exposure table, the model reference, the assumptions log, the escalations, the referrals and the data-handling block. The sign-off status is not part of it, so the pending and the approved package carry the same digest.

## Agent-loop contract

- `MATERIAL_EXPOSURE_WITHOUT_CONTROL` and `REFERRAL_PATH_MISSING` mean the proposals or the destinations are incomplete: add them and call `assemble` again.
- `SIGN_OFF_DIGEST_MISMATCH` means the recorded `approved_package_digest` differs from the digest of the package this request produces: show the approver the current package and its digest.
- An error envelope with a code from the error registry means the request did not meet the contract: correct the input rather than retry it unchanged. The fault code `INTERNAL_ERROR` is not a contract violation; its `detail` holds only `reason` and `exception`.

## Validation order (fail-closed, deterministic)

The first failing check is returned with a `detail` of `reason` and `path` (and `limit` for a size cap). In order: the request object, `action`, unknown keys, required fields and types, list caps, field shapes and the decimal grammar, repeated keys, sponsor request positions, the sign-off record, `control_proposals` only with `assemble`, each proposal, and, with `assemble`, a proposal per material position, referral destinations and the digest of an approved package. The bundle's `instructions.md` lists every step.

## Bundle layout

The skill lives in `skills/finance/risk_position_board_report_drafter/`. [Skill anatomy](../introduction.md#skill-anatomy). **Contract** — see Manifest Details below. **Assurance** — `test_skill.py` in the bundle.

### Effect (`skill.py`)

Pure Python, standard library only: the check list, the ranking, the per-currency totals in one private decimal context, the report and slide templates with their cut rules, and the SHA-256 digest. The closed error registry and the one-code fault registry (`INTERNAL_ERROR`) are module constants; the skill reads no file, not even its own manifest.

### Directive (`instructions.md`)

Registry id, the two actions and the approval loop, the request fields, what the package holds, and the check list in order.

### Reference (`schemas/`)

JSON Schemas for the request and the output (documentation; the runtime uses explicit standard-library checks).

### Fixtures (`fixtures/`)

Four reference pairs on synthetic data: a `scaffold`, a pending `assemble` with a sponsor request, the same package approved with its digest, and an `assemble` with a legal referral at `restricted`. `card_ui_samples.json` holds the pending `assemble` output.

## Manifest Details

**Parameters Schema:**
* `action` (string, required): `scaffold` or `assemble`.
* `engagement_reference` (string): 3 to 32 characters; the whole value must match `[A-Za-z0-9_-]{3,32}`.
* `reporting_period` (string): `YYYY-MM`.
* `audience` (string): `board` or `risk_committee`.
* `model_reference` (object): `name` and `version` (the whole version must match `[0-9]{1,4}\.[0-9]{1,4}\.[0-9]{1,4}`).
* `positions` (array): 1 to 200 records with `position_ref`, `exposure_type`, `exposure_value` (a string whose whole value must match `(0|[1-9][0-9]{0,14})(\.[0-9]{1,2})?`), `currency`, `materiality` and optional `existing_controls` and `notes`.
* `sponsor_requests` (array, may be empty): `position_ref`, `request_type`, `text`.
* `data_terms` (object): `confidentiality_level` and `retention_days`.
* `sign_off` (object): `approver_role`, `status`, and with `approved` the `approval_ref` and `approved_package_digest`.
* `referral_paths` (array, optional): one destination per topic.
* `assumptions` (array, optional): `statement` and `basis`.
* `control_proposals` (array, `assemble` only): `position_ref`, `control_type`, `proposed_control` and optional `advice_topic`.

The parameter schema is flat: each property carries one `type` and a description, and only `action` is required at the manifest level, so that every contract code can be reached through `validate_params()` hosts; the per-action requirements and the element shapes are enforced in code.

**Outputs Schema:**
* `scaffold`: `status`, `control_slots`, `allowed_control_types`, `advice_topics_with_referral_path`, `caps`, `escalations`, `report_headings`.
* `assemble`: `status`, `report` (`title`, `confidentiality_label`, `sections`), `presentation` (`slides`), `exposure_controls`, `model_reference`, `assumptions_log`, `escalations`, `referrals`, `data_handling`, `package_digest`, `routing` (`status`, `approver_role`, `delivery_permitted`, `approval_ref`).

Contract violations return `{"status": "error", "error": {"code", "detail"}}` instead.

**Error registry (closed):** `INVALID_REQUEST`, `DUPLICATE_KEY`, `UNKNOWN_POSITION`, `SIGN_OFF_REJECTED`, `SIGN_OFF_INCOMPLETE`, `MATERIAL_EXPOSURE_WITHOUT_CONTROL`, `REFERRAL_PATH_MISSING`, `SIGN_OFF_DIGEST_MISMATCH`. **Fault registry (one code):** `INTERNAL_ERROR`, returned only when an unexpected exception escapes the checks, with the exception class name only.

## Environment

No environment variables. Fully offline; all inputs are passed to `execute()`. Reads no file, not even inside its bundle.

## Usage Examples

Guides: [Usage index](../usage/README.md) · [Agent loops](../usage/agent_loops.md). No skill-specific API keys.

Use `bundle["class"]()` in the snippets below; explicit `bundle["module"].RiskPositionBoardReportDrafterSkill()` also works. In each snippet the model belongs to your agent; the skill's `execute()` makes no model call.

Sample user message: *Assemble the January risk package for the committee and tell me what still needs approval.*

The provider snippets share this compact setup:

```python
import json
import os

with open(
    os.path.join(
        "skills", "finance", "risk_position_board_report_drafter", "fixtures", "assemble_pending_params.json"
    )
) as f:
    ASSEMBLE_PARAMS = json.load(f)
USER_MESSAGE = (
    "Assemble the risk package with the board report tool and report its routing. "
    f"Request: {json.dumps(ASSEMBLE_PARAMS)}"
)
```

### Gemini

```python
import google.genai as genai
from google.genai import types
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("finance/risk_position_board_report_drafter")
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
        print(result["status"], result.get("routing", result.get("error")))
```

### Claude

```python
import os

import anthropic
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("finance/risk_position_board_report_drafter")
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
        print(result["status"], result.get("routing", result.get("error")))
```

### OpenAI

```python
import json
import os

from openai import OpenAI
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("finance/risk_position_board_report_drafter")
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
    print(result["status"], result.get("routing", result.get("error")))
```

### DeepSeek

```python
import json
import os

from openai import OpenAI
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("finance/risk_position_board_report_drafter")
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
    print(result["status"], result.get("routing", result.get("error")))
```

### Ollama (prompt mode)

```python
import json

from skill_assay.core.loader import SkillLoader

bundle = SkillLoader.load_skill("finance/risk_position_board_report_drafter")
skill = bundle["class"]()
prompt = (
    "You may call tools as JSON blocks.\n"
    f"Tool: {bundle['manifest']['name']}\n"
    f"Instructions:\n{bundle['instructions']}\n"
    f"User: {USER_MESSAGE}"
)
print(prompt)
# When the model emits JSON tool args, pass them to execute:
result = skill.execute(ASSEMBLE_PARAMS)
print(json.dumps(result, indent=2))
```

## Limitations (v0.1)

- **One engagement and one month per call;** positions, proposals and sign-off are supplied each time.
- **No conversion and no recomputation:** Amounts have exactly two decimals; totals are per currency, sorted by currency code; no currency is converted. The model reference is reported as supplied.
- **Fixed templates:** the report and slide wording is fixed; a section body longer than 4000 characters continues once in a `(part 2)` section, as the section rule above states.
- **The digest binds content, not identity:** it shows which package was approved, not who approved it.
- **Dates end at 9999-12-31:** when the retention end would fall after that day, `assemble` returns `INTERNAL_ERROR` in this version.

---

<!-- skill-history:begin -->
## Skill history

This bundle was written in this repository. Its provenance is anchored in
this repository (`anchor: repository` in `manifest.yaml`, with the content
hash refreshed whenever a bundle file changes). It is published with the
package release whose changelog lists it.
<!-- skill-history:end -->
