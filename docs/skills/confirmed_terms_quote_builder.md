# Confirmed Terms Quote Builder

**Domain:** `finance`
**Skill ID:** `finance/confirmed_terms_quote_builder`
**Issuer:** [@mrmasa88](https://github.com/mrmasa88) ([AO](https://github.com/0x-AO-Protocol)) · **Project contact:** m@orblabs.ch
<!-- skill-doc-meta:begin -->
**Version**: `0.1.0`
<!-- skill-doc-meta:end -->
**Maturity:** Provisional — available for evaluation; interfaces or behavior may change in a compatible or documented breaking release.
**Recommended install:** `pip install "agent-skill-assay[finance_confirmed_terms_quote_builder]"`. See [Install extras](../usage/install_extras.md).

[Skill Library](README.md) · [Testing](../TESTING.md)

Builds a sales quote from an opportunity's cost lines and the vendor's written confirmation of prices, dates and terms, with its status, a correction notice and an account log entry.

The skill is deterministic and makes no model call; the repository's determinism guards are pre-merge checks.

From an opportunity's cost lines, the vendor's written confirmation of prices, dates and terms, the floor values, the operator's recorded decision and, when there is one, the earlier quote for the same opportunity, the skill pairs every cost line with its confirmed line, prices each line at its confirmed unit price, totals the prices and the costs, computes the margin, the margin percentage, the commission amount and the end of the validity window, derives the quote's status and blocking reasons from the recorded decision and the two floors, compares the quote with the earlier quote, and returns the quote, a correction notice and an account log entry dated to the issue date.

The skill never waits and never pauses: the operator's decision is an input. A quote is `released` only when that input records an approval.

Every unit price, fulfillment date, credit term and condition in the quote is taken from the confirmation, never from the earlier quote.

## When not to use

- To obtain the vendor's confirmation or the cost lines: the caller passes them as structured data.
- To record the operator's decision: the caller records it before the call, and the skill only reads it.
- To send a released quote or a correction notice to the customer, or to present the quote as a document: those steps belong to the caller.
- To write the account log entry to the account record, or to compute or negotiate the underlying costs: those steps belong to the caller.

## How it works

The request fields and their grammars, the pairing of the lines, every figure, the status rule, the correction notice, the error registry and the order of the checks are written once in the bundle's `instructions.md`, which is the reference for this page.

## Bundle layout

The skill lives in `skills/finance/confirmed_terms_quote_builder/`. Roles: [Skill anatomy](../introduction.md#skill-anatomy). **Contract**: `manifest.yaml`. **Assurance**: `test_skill.py` in the bundle.

### Effect (`skill.py`)

The runtime: `execute()`, the checks of the request and the computation of the quote, the notice and the log entry.

### Directive (`instructions.md`)

The request, the figures, the status rule, the correction notice, the result and the errors, written once.

### Reference (`schemas/`)

`request.schema.json` and `output.schema.json` describe the request, the result and the error envelope.

### Fixtures (`fixtures/`)

Synthetic requests with their expected results, valid and invalid.

## Usage Examples

Guides: [Usage index](../usage/README.md) and [Agent loops](../usage/agent_loops.md). No skill-specific API keys.

The skill's `execute()` makes no model call: the model belongs to the caller's agent, which calls the skill as a tool and passes its arguments to `execute()`.

Sample user message: *Build the quote from these confirmed terms and the recorded decision.*

The provider snippets share this compact setup:

```python
import json
import os

with open(
    os.path.join(
        "skills",
        "finance",
        "confirmed_terms_quote_builder",
        "fixtures",
        "approved_without_breach_params.json",
    )
) as f:
    QUOTE_PARAMS = json.load(f)
USER_MESSAGE = (
    "Build the quote from these confirmed terms and the recorded decision with "
    f"the quote tool. Request: {json.dumps(QUOTE_PARAMS)}"
)
```

### Gemini

```python
import google.genai as genai
from google.genai import types
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("finance/confirmed_terms_quote_builder")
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
        print(result["status"], result.get("quote_status", result.get("error")))
```

### Claude

```python
import os

import anthropic
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("finance/confirmed_terms_quote_builder")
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
        print(result["status"], result.get("quote_status", result.get("error")))
```

### OpenAI

```python
import json
import os

from openai import OpenAI
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("finance/confirmed_terms_quote_builder")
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
    print(result["status"], result.get("quote_status", result.get("error")))
```

### DeepSeek

```python
import json
import os

from openai import OpenAI
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("finance/confirmed_terms_quote_builder")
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
    print(result["status"], result.get("quote_status", result.get("error")))
```

### Ollama (prompt mode)

```python
import json

from skill_assay.core.loader import SkillLoader

bundle = SkillLoader.load_skill("finance/confirmed_terms_quote_builder")
skill = bundle["class"]()
prompt = (
    "You may call tools as JSON blocks.\n"
    f"Tool: {bundle['manifest']['name']}\n"
    f"Instructions:\n{bundle['instructions']}\n"
    f"User: {USER_MESSAGE}"
)
print(prompt)
# When the model emits JSON tool args, pass them to execute:
result = skill.execute(QUOTE_PARAMS)
print(json.dumps(result, indent=2))
```

---

<!-- skill-history:begin -->
## Skill history

This bundle was written in this repository. Its provenance is anchored in
this repository (`anchor: repository` in `manifest.yaml`, with the content
hash refreshed whenever a bundle file changes). It is published with the
package release whose changelog lists it.
<!-- skill-history:end -->
