# Service Configuration Cost Sheet

**Domain:** `finance`
**Skill ID:** `finance/service_configuration_cost_sheet`
**Issuer:** [@mrmasa88](https://github.com/mrmasa88) ([AO](https://github.com/0x-AO-Protocol)) · **Project contact:** m@orblabs.ch
<!-- skill-doc-meta:begin -->
**Version**: `0.1.0`
<!-- skill-doc-meta:end -->
**Maturity:** Provisional — available for evaluation; interfaces or behavior may change in a compatible or documented breaking release.
**Recommended install:** `pip install "agent-skill-assay[finance_service_configuration_cost_sheet]"`. See [Install extras](../usage/install_extras.md).

[Skill Library](README.md) · [Testing](../TESTING.md)

Builds the cost sheet of a configured service bundle from the price lists and jurisdiction settings in the request.

The skill is deterministic and makes no model call; the repository's determinism guards are pre-merge checks.

From one request that carries a service configuration, candidate price lists, jurisdiction settings and two floor values, the skill selects the price list in force on the request date and the setting of the requested jurisdiction, prices every configuration item from its line in that list, converts each price and cost into the setting's currency, totals them under the setting's tax mode, computes the margin percentage, and flags each floor that the sheet breaches and a margin that cannot be computed.

A breached floor is a flag on a returned sheet, never an error.

The skill never changes its request and returns no copy of any price list.

## When not to use

- To gather price lists, jurisdiction settings or floor values, or to keep them current: the skill fetches nothing.
- To apply a discount, negotiate, approve or route a sheet, or to turn it into a customer document: those steps belong to the caller.
- To store a sheet: the caller stores the returned sheet.

## How it works

The request fields and their grammars, how the price list and the setting are chosen, every figure and flag of the sheet, the error registry and the order of the checks are written once in the bundle's `instructions.md`, which is the reference for this page.

## Bundle layout

The skill lives in `skills/finance/service_configuration_cost_sheet/`. Roles: [Skill anatomy](../introduction.md#skill-anatomy). **Contract**: `manifest.yaml`. **Assurance**: `test_skill.py` in the bundle.

### Effect (`skill.py`)

The runtime: `execute()`, the checks of the request and the computation of the sheet.

### Directive (`instructions.md`)

The request, the figures, the flags, the result and the errors, written once.

### Reference (`schemas/`)

`request.schema.json` and `output.schema.json` describe the request, the sheet and the error envelope.

### Fixtures (`fixtures/`)

Synthetic requests with their expected results, valid and invalid.

## Usage Examples

Guides: [Usage index](../usage/README.md) and [Agent loops](../usage/agent_loops.md). No skill-specific API keys.

The skill's `execute()` makes no model call: the model belongs to the caller's agent, which calls the skill as a tool and passes its arguments to `execute()`.

Sample user message: *Price this service configuration and return the cost sheet.*

The provider snippets share this compact setup:

```python
import json
import os

with open(
    os.path.join(
        "skills",
        "finance",
        "service_configuration_cost_sheet",
        "fixtures",
        "exclusive_tax_params.json",
    )
) as f:
    SHEET_PARAMS = json.load(f)
USER_MESSAGE = (
    "Price this service configuration and return the cost sheet with the cost "
    f"sheet tool. Request: {json.dumps(SHEET_PARAMS)}"
)
```

### Gemini

```python
import google.genai as genai
from google.genai import types
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("finance/service_configuration_cost_sheet")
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
        print(result["status"], result.get("net_total", result.get("error")))
```

### Claude

```python
import os

import anthropic
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("finance/service_configuration_cost_sheet")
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
        print(result["status"], result.get("net_total", result.get("error")))
```

### OpenAI

```python
import json
import os

from openai import OpenAI
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("finance/service_configuration_cost_sheet")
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
    print(result["status"], result.get("net_total", result.get("error")))
```

### DeepSeek

```python
import json
import os

from openai import OpenAI
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("finance/service_configuration_cost_sheet")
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
    print(result["status"], result.get("net_total", result.get("error")))
```

### Ollama (prompt mode)

```python
import json

from skill_assay.core.loader import SkillLoader

bundle = SkillLoader.load_skill("finance/service_configuration_cost_sheet")
skill = bundle["class"]()
prompt = (
    "You may call tools as JSON blocks.\n"
    f"Tool: {bundle['manifest']['name']}\n"
    f"Instructions:\n{bundle['instructions']}\n"
    f"User: {USER_MESSAGE}"
)
print(prompt)
# When the model emits JSON tool args, pass them to execute:
result = skill.execute(SHEET_PARAMS)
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
