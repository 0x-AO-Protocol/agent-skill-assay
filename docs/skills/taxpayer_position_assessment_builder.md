# Taxpayer Position Assessment Builder

**Domain:** `finance`
**Skill ID:** `finance/taxpayer_position_assessment_builder`
**Issuer:** [@mrmasa88](https://github.com/mrmasa88) ([AO](https://github.com/0x-AO-Protocol)) · **Project contact:** m@orblabs.ch
<!-- skill-doc-meta:begin -->
**Version**: `0.1.0`
<!-- skill-doc-meta:end -->
**Maturity:** Provisional — available for evaluation; interfaces or behavior may change in a compatible or documented breaking release.
**Recommended install:** `pip install "agent-skill-assay[finance_taxpayer_position_assessment_builder]"`. See [Install extras](../usage/install_extras.md).

[Skill Library](README.md) · [Testing](../TESTING.md)

Builds an **overview of one client's records for one period**, for a practitioner's review: `{client_reference, period, cutoff_date, expected_documents, records, mapping_rules, proposals}` → classified items, document gaps, judgment items, per-currency totals and counts. The practitioner's own mapping rules match on source, document type and a description substring, and a record whose matching rules agree on one of seven categories is placed in it. A record that no rule resolves, or that rules place in different categories, stays `unclassified` unless a caller proposal gives it a category; it is listed for a professional decision with a fixed reason, as is a record whose matching rule asks for judgment. Expected documents with no record, and partial records, are listed with the cutoff date as the delivery date. Amounts are summed per category and per currency, with no conversion. The overview is returned in the state `pending_review`.

The skill computes no tax, liability, premium or coverage amount, and it never returns a record's description. This bundle meets the registry's standard profile: `execute()` makes no model call and uses no network, clock, environment or file access, and identical input returns identical output.

## When not to use

- **Not a tax calculator.** No tax, liability, premium due or coverage amount is computed; those stay with the practitioner and the client's systems.
- **Not a classifier of free text.** A record's category comes only from the caller's rules or, flagged for review, from the caller's proposals. The skill does not read a description for meaning.
- **Not a currency converter.** Totals are kept apart per currency.

## Design split

- **The caller supplies the data**: the records, the expected document types and the cutoff date, collected from the client.
- **The practitioner owns the mapping rules** (the classification policy) and every decision on the listed judgment items.
- **The caller's agent may write proposals** for records that no rule resolved. The skill checks them and keeps them flagged; it never treats them as decided.
- **The skill is a pure function of the request**: it matches rules, lists gaps and judgment items, sums amounts and returns the overview for review.

## What the proposal check verifies

A proposal is `{"record_id", "category"}`. The skill checks that:

1. it names a record of the request;
2. the rules did not resolve that record (no matching rule, or matching rules that disagree);
3. the category is one of the seven categories;
4. no other proposal names the same record.

A request that fails one of these checks returns an error and no overview. The skill does not check whether a proposed category is right: an applied proposal gives the record the basis `proposal` and keeps it in `judgment_items` with the reason `CALLER_PROPOSAL_UNCONFIRMED`.

## Categories and matching

The seven categories are `taxable_income`, `deductible_expense`, `payroll_wages`, `payroll_withholding`, `premium_paid`, `coverage` and `non_taxable`; the skill alone assigns `unclassified`. A rule matches a record when every key of its `match` holds: `source` and `document_type` by equality, and `description_contains` as a substring of the description, with the letters A to Z of both sides folded to lower case and no other character folded.

| Matching rules | Category | Basis | Listed for a decision |
| :--- | :--- | :--- | :--- |
| none, no proposal | `unclassified` | `none` | `NO_MATCHING_RULE` |
| different categories, no proposal | `unclassified` | `none` | `CONFLICTING_RULES` |
| one category | that category | `rule` | only when a rule sets `requires_judgment` (`RULE_REQUIRES_JUDGMENT`) |
| none or different categories, with a proposal | the proposed category | `proposal` | `CALLER_PROPOSAL_UNCONFIRMED` |

## Validation order (fail-closed)

The checks run in a fixed order and the first failing check decides the code; `instructions.md`, under "Errors", gives each stage with its codes. The skill's error detail holds a fixed reason token, the JSON path of the fault when it has one and, for a size cap, the limit; it never repeats request text. An unexpected internal fault returns `INTERNAL_ERROR`.

## Bundle layout

The skill lives in `skills/finance/taxpayer_position_assessment_builder/`. Roles: [Skill anatomy](../introduction.md#skill-anatomy). **Contract**: `manifest.yaml`. **Assurance**: `test_skill.py` in the bundle.

### Effect (`skill.py`)

Validation, rule matching, gap listing and per-currency sums, with every amount handled as a decimal string in one private decimal context.

### Directive (`instructions.md`)

How to write mapping rules and proposals, and how to read the overview and the errors.

### Reference (`schemas/`)

`request.schema.json` and `output.schema.json` document the request, the overview and the error envelope.

### Fixtures (`fixtures/`)

Synthetic requests with their expected results: every record resolved by rule; a rule that asks for judgment and a partial expected document; records with no rule, with conflicting rules and with a proposal, in two currencies; and a proposal for a record the rules resolved.

## Usage Examples

Guides: [Usage index](../usage/README.md) · [Agent loops](../usage/agent_loops.md). No skill-specific API keys.

The skill's `execute()` makes no model call. In the snippets below, the model belongs to the caller's agent, which calls the skill as a tool and passes its arguments to `execute()`.

Sample user message: *Prepare the July overview for this client and tell me what needs my decision.*

The provider snippets share this compact setup:

```python
import json
import os

with open(
    os.path.join(
        "skills",
        "finance",
        "taxpayer_position_assessment_builder",
        "fixtures",
        "resolved_by_rule_params.json",
    )
) as f:
    ASSESS_PARAMS = json.load(f)
USER_MESSAGE = (
    "Prepare the period overview with the taxpayer position tool and tell me "
    f"what needs my decision. Request: {json.dumps(ASSESS_PARAMS)}"
)
```

### Gemini

```python
import google.genai as genai
from google.genai import types
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("finance/taxpayer_position_assessment_builder")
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
        print(result["status"], result.get("judgment_items", result.get("error")))
```

### Claude

```python
import os

import anthropic
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("finance/taxpayer_position_assessment_builder")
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
        print(result["status"], result.get("judgment_items", result.get("error")))
```

### OpenAI

```python
import json
import os

from openai import OpenAI
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("finance/taxpayer_position_assessment_builder")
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
    print(result["status"], result.get("judgment_items", result.get("error")))
```

### DeepSeek

```python
import json
import os

from openai import OpenAI
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("finance/taxpayer_position_assessment_builder")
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
    print(result["status"], result.get("judgment_items", result.get("error")))
```

### Ollama (prompt mode)

```python
import json

from skill_assay.core.loader import SkillLoader

bundle = SkillLoader.load_skill("finance/taxpayer_position_assessment_builder")
skill = bundle["class"]()
prompt = (
    "You may call tools as JSON blocks.\n"
    f"Tool: {bundle['manifest']['name']}\n"
    f"Instructions:\n{bundle['instructions']}\n"
    f"User: {USER_MESSAGE}"
)
print(prompt)
# When the model emits JSON tool args, pass them to execute:
result = skill.execute(ASSESS_PARAMS)
print(json.dumps(result, indent=2))
```

## Limitations (v0.1)

- **Rules only**: a description is matched by substring, never read for meaning; a record with no matching rule stays `unclassified` until a rule or a proposal covers it.
- **Proposals are checked for form, not for correctness**: a proposed category is applied and stays listed for the practitioner's decision.
- **No conversion**: totals are per currency.
- **Bounds**: at most 5,000 records, 500 rules, 200 expected document types and 5,000 proposals per request; amounts have at most two decimals.

---

<!-- skill-history:begin -->
## Skill history

This bundle was written in this repository. Its provenance is anchored in
this repository (`anchor: repository` in `manifest.yaml`, with the content
hash refreshed whenever a bundle file changes). It is published with the
package release whose changelog lists it.
<!-- skill-history:end -->
