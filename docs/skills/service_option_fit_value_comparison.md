# Service Option Fit Value Comparison

**Domain:** `optimization`
**Skill ID:** `optimization/service_option_fit_value_comparison`
**Issuer:** [@mrmasa88](https://github.com/mrmasa88) ([AO](https://github.com/0x-AO-Protocol)) · **Project contact:** m@orblabs.ch
<!-- skill-doc-meta:begin -->
**Version**: `0.1.0`
<!-- skill-doc-meta:end -->
**Maturity:** Provisional — available for evaluation; interfaces or behavior may change in a compatible or documented breaking release.
**Recommended install:** `pip install "agent-skill-assay[optimization_service_option_fit_value_comparison]"`. See [Install extras](../usage/install_extras.md).

[Skill Library](README.md) · [Testing](../TESTING.md)

Compares two or more service options against a customer's requirements and returns each option's fit, value and overall scores, margin mark and rank, a summary and the highest-ranked eligible option's identifier or null if none qualifies, for a person to review.

The skill is deterministic and makes no model call; the repository's determinism guards are pre-merge checks.

From a catalogue of feature identifiers, the customer's requirements (each naming the catalogued features it needs, with a priority), two or more service options (each declaring the catalogued features it offers, fully or partly, and carrying cost figures computed upstream), a minimum margin and optional weights, the skill states, for every requirement and every option, whether the option meets, partly meets or misses the requirement; computes each option's fit, value and overall scores; marks each option whose supplied margin percentage is below the minimum, and keeps it; ranks all options and suggests the best-ranked option that is not marked, or none; composes a short summary using one of two fixed templates; and returns every option, in input order, with the suggestion, the weights applied, the summary and the review status `pending_operator_review`.

The skill reads no requirement text and no option label to decide anything except whether each is valid one-line text: each status follows from the features each requirement names and the coverage each option declares for them. It uses the supplied cost figures as given and never recomputes or changes them.

Every completed result carries the review status `pending_operator_review`; the review itself, before any use in a proposal, belongs to the caller.

## When not to use

- To split the customer's needs into requirements, or to decide which catalogued features would satisfy each one: the caller declares them in `feature_refs`.
- To decide which catalogued features an option offers, and whether fully or partly: the caller declares them in the option's `features`.
- To compute an option's cost figures: the caller computes them upstream, in one currency, and the skill uses them as given.
- To choose the weights or the minimum margin: the caller supplies them; without `weights`, the default weights apply.
- To review the result, or to write any text for the customer: those steps belong to the caller.

## How it works

The request fields and their grammars, the requirement statuses, the scores, the margin mark, the rank and the suggestion, the error registry and the order of the checks are written once in the bundle's `instructions.md`, which is the reference for this page.

## The summary

The summary uses one of two fixed templates. In both templates, N is the number of options and M the number of requirements, in decimal digits; when M is 1, the word `requirements` is written `requirement`. Scores are rendered as in the result.

- With a suggestion: `{N} options compared against {M} requirements. Suggested option {ID}: overall {OVERALL}, fit {FIT}, value {VALUE}. Below the minimum margin: {MARKED}. Pending operator review.` ID and the three scores are the suggested option's; MARKED is the identifiers of the marked options in input order, joined by a comma and a space, or the word `none`.
- Without a suggestion: `{N} options compared against {M} requirements. No option suggested: every option is below the minimum margin of {MIN} percent. Pending operator review.` MIN is `minimum_margin_percent` rendered with two decimals.

The braces mark slots only; the summary holds no braces. The slots hold only counts, scores, option identifiers (which have an ASCII grammar), the word `none` and the minimum margin rendered with two decimals; no option label and no requirement text enters the summary.

## Bundle layout

The skill lives in `skills/optimization/service_option_fit_value_comparison/`. Roles: [Skill anatomy](../introduction.md#skill-anatomy). **Contract**: `manifest.yaml`. **Assurance**: `test_skill.py` in the bundle.

### Effect (`skill.py`)

The runtime: `execute()`, the checks of the request, the statuses, the scores, the rank, the suggestion and the summary.

### Directive (`instructions.md`)

The request, the statuses, the scores, the suggestion, the summary, the result and the errors, written once.

### Reference (`schemas/`)

`request.schema.json` and `output.schema.json` describe the request, the result and the error envelope.

### Fixtures (`fixtures/`)

Synthetic requests with their expected results, valid and invalid.

## Usage Examples

Guides: [Usage index](../usage/README.md) and [Agent loops](../usage/agent_loops.md). No skill-specific API keys.

The skill's `execute()` makes no model call: the model belongs to the caller's agent, which calls the skill as a tool and passes its arguments to `execute()`.

Sample user message: *Compare these service options against the customer's requirements for review.*

The provider snippets share this compact setup:

```python
import json
import os

with open(
    os.path.join(
        "skills",
        "optimization",
        "service_option_fit_value_comparison",
        "fixtures",
        "default_weights_best_eligible_params.json",
    )
) as f:
    COMPARISON_PARAMS = json.load(f)
USER_MESSAGE = (
    "Compare these service options against the customer's requirements with "
    f"the comparison tool. Request: {json.dumps(COMPARISON_PARAMS)}"
)
```

### Gemini

```python
import google.genai as genai
from google.genai import types
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("optimization/service_option_fit_value_comparison")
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
        print(result["status"], result.get("summary", result.get("error")))
```

### Claude

```python
import os

import anthropic
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("optimization/service_option_fit_value_comparison")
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
        print(result["status"], result.get("summary", result.get("error")))
```

### OpenAI

```python
import json
import os

from openai import OpenAI
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("optimization/service_option_fit_value_comparison")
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
    print(result["status"], result.get("summary", result.get("error")))
```

### DeepSeek

```python
import json
import os

from openai import OpenAI
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("optimization/service_option_fit_value_comparison")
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
    print(result["status"], result.get("summary", result.get("error")))
```

### Ollama (prompt mode)

```python
import json

from skill_assay.core.loader import SkillLoader

bundle = SkillLoader.load_skill("optimization/service_option_fit_value_comparison")
skill = bundle["class"]()
prompt = (
    "You may call tools as JSON blocks.\n"
    f"Tool: {bundle['manifest']['name']}\n"
    f"Instructions:\n{bundle['instructions']}\n"
    f"User: {USER_MESSAGE}"
)
print(prompt)
# When the model emits JSON tool args, pass them to execute:
result = skill.execute(COMPARISON_PARAMS)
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
