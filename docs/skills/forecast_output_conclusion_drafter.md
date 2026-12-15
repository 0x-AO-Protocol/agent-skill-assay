# Forecast Output Conclusion Drafter

**Domain:** `finance`
**Skill ID:** `finance/forecast_output_conclusion_drafter`
**Issuer:** [@mrmasa88](https://github.com/mrmasa88) ([AO](https://github.com/0x-AO-Protocol)) · **Project contact:** m@orblabs.ch
<!-- skill-doc-meta:begin -->
**Version**: `0.1.0`
<!-- skill-doc-meta:end -->
**Maturity:** Provisional — available for evaluation; interfaces or behavior may change in a compatible or documented breaking release.
**Recommended install:** `pip install "agent-skill-assay[finance_forecast_output_conclusion_drafter]"`. See [Install extras](../usage/install_extras.md).

[Skill Library](README.md) · [Testing](../TESTING.md)

Composes referenced, caveated conclusions from one forecast run's results and premises, gives the caller's own agent a scaffold of the same analysis, and checks a draft that the caller's agent wrote. Every returned draft carries `review_status: awaiting_practitioner_review`: a practitioner reviews it after the run, and nothing the skill returns is final.

`execute()` makes no model call and uses no network, clock, file or environment. Under the standard profile, on one Python version, identical requests return identical output. Figures are decimal strings and every computation runs in one private decimal context, so no binary floating-point value is read or returned.

## When not to use

- **Not for final text.** Every draft is a first pass for a practitioner to edit.
- **Not for running the model.** Running or changing the forecast model stays outside the skill.
- **Not without premises.** Results must arrive with the premises they were computed under.
- **Not for judging the wording.** The check covers citations, premises, flags, caveats and figures; whether the reasoning is sound stays with the caller's agent and the practitioner.

## Design split

- **The caller supplies the run**: the results with their metrics, units and periods, the premises marked key or not, and the sensitivity links between them. The skill never infers a link from a statement.
- **The skill analyses and composes or checks**: groups and trajectories, ranges that span zero, the premises bearing on each result; then a template draft, a scaffold, or the check of a caller draft.
- **The caller's agent may write richer prose** from the scaffold; `check_draft` returns it only when it meets every rule below, and never rewrites it.

## The analysis

Results that share a metric and unit form a group (at most 12; a longer series is split), in order of first appearance. For each group of two or more results the skill computes the change from the first to the last value and, when the first value is not zero, the percent change, half-up to one decimal; a single result has no trajectory. A range spans zero when the lower bound is below zero and the upper bound above it. The premises bearing on a result are those linked to it, plus every key premise that has no link at all; a conclusion is flagged when one of them is key.

## Actions

- **`draft`** — one conclusion per group, up to `max_conclusions` (default 10), each a statement, its cited results and premises, the key-dependency flag and a sensitivity note, all from fixed sentence templates. An optional summary names the run and the conclusions that rest on a key premise.
- **`scaffold`** — one slot per group with the results and premises a conclusion must cite, the flag, the required caveat ids, the facts, the trajectory (`null` for a single result) and the links, plus the citation syntax `[<id>]` and the caps of a caller draft.
- **`check_draft`** — the caller's summary and conclusions, checked and returned with ids `c1`, `c2`, … assigned in order.

Every template draft passes `check_draft` for the same request: the templates bracket only supplied ids, and the texts they copy may hold no square bracket and no decimal digit other than 0 to 9.

## What `check_draft` verifies

All three caller texts — each conclusion's statement and sensitivity note, and the summary — are factual slots; none is exempt. For each conclusion:

- every bracketed `[<id>]` in the statement, the note and the summary names a supplied result or premise id, and the statement's bracketed ids equal its cited results and premises;
- the cited premises include every premise that bears on the cited results, the flag is set when one of them is key, and the sensitivity note brackets every such key premise;
- the figures it reads are supported, as below.

**The figure rule.** Each bracketed id is first replaced by one space. The rule then reads three forms: tokens that join digits with letters or `_` (such as `FY2027` or `5M`; each is replaced by one space before the runs are read), runs of ASCII digits, commas and points, each read whole as one figure, and the English number words two to twenty, thirty to ninety, hundred, thousand, million, billion, trillion, double, twice, triple, doubled, tripled and halved, in any ASCII case. Here a token is a maximal run of ASCII letters, digits and `_`, and a word is a maximal run of ASCII letters, also inside a token.

- A comma or point that ends a run is punctuation (`8,000.` reads as `8,000`). A run is a number when it is a digit run, then any comma groups of exactly three digits, then at most one point followed by digits (`12345,678.5`), or a point followed by digits (`.5`, read as 0.5).
- Any run is supported when the same characters stand as a whole run in an admitted text. The admitted text is read the same way, after each bracketed span and each token that joins digits with letters or `_` in it is replaced by one space. An admitted `5,000` supports `5,000` but not `5000`, an admitted `1.2.0` supports `1.2.0`, and an admitted `15.2.0` does not support `5.2.0`.
- Otherwise a number written with *d* decimals is supported when the absolute value of a supplied value, rounded half-up to *d* decimals, equals it; a sign written before the number is not read, so `5` and `-5` are each supported by a value of 5 or -5. That absolute value may first be divided by 10^3, 10^6, 10^9 or 10^12 when the word right after the number is `thousand`, `million`, `billion` or `trillion`, in any ASCII case. Only one or more spaces (U+0020) may stand between the two, counting the space that replaces a bracketed id or a token that joins digits with letters or `_`. After any other character, such as a no-break space, another Unicode space, a hyphen, a comma or a point, the number is compared unscaled. That word must also occur in an admitted text. Any other run, such as `5,0000` or `6.0.0`, fails: the smaller numbers inside it never support it.
- The supplied values of a conclusion are its cited results' values and bounds, the change and, when there is one, the percent change of each group of two or more results that holds a cited result, and the decimal values of its cited premises. Its admitted texts are the cited results' metric, period and unit, the cited premises' statement and value, the notes of links whose result and premise are both cited, the horizon and the run label. A token is supported when it is an admitted identifier (a supplied id, the run label, or a conclusion id `c1` … `c<n>`) or a token of an admitted text. A number word must appear as a word in an admitted text.
- Any other decimal digit (for example a full-width or Arabic-Indic digit) fails. That test uses the Unicode database of the running Python version, and no identity across Python versions is claimed for it.
- Superscript and circled digits, fractions, Roman numerals and CJK numerals are not read as figures.
- Attribution is checked per conclusion, not per sentence: a figure is supported by that conclusion's own values or texts, or is an admitted identifier. The summary may use every result and text. The rule does not check that a figure is correct.

The run's `notes` are never used as evidence.

## Check order (fail-closed)

The first failing check returns its code; code 5 checks the number of conclusions once, and from code 6 on each rule runs over every conclusion before the next, codes 6 and 11 also checking the summary right after their own pass over the conclusions:

1. `INVALID_REQUEST` — the request form; a square bracket or a decimal digit other than 0 to 9 in a text the templates copy; `draft` missing for `check_draft` or present with another action. With more than one fault, the first in the order that `instructions.md` gives is reported.
2. `DUPLICATE_IDENTIFIER` — a repeated result or premise id, an id used for both, or a repeated link pair.
3. `UNKNOWN_REFERENCE` — a link's `output_id` is not a supplied result id, or its `assumption_id` is not a supplied premise id.
4. `OUTPUT_RANGE_INVALID` — a single bound, or a bound on the wrong side of the value.
5. `DRAFT_TOO_MANY_CONCLUSIONS` — more conclusions than `max_conclusions`.
6. `DRAFT_UNKNOWN_REFERENCE` · 7. `DRAFT_CITATION_MISMATCH` · 8. `DRAFT_PREMISE_MISSING` · 9. `DRAFT_KEY_FLAG_MISSING` · 10. `DRAFT_CAVEAT_MISSING` · 11. `DRAFT_UNSUPPORTED_FIGURE` — the checks above, in that order.

## Bundle layout

The skill lives in `skills/finance/forecast_output_conclusion_drafter/`. [Skill anatomy](../introduction.md#skill-anatomy). **Contract** — see Manifest Details below. **Assurance** — `test_skill.py` in the bundle.

### Effect (`skill.py`)

Pure Python with the standard library modules `re`, `decimal` and `typing`: request checks written out in code, the analysis, the sentence templates, the scaffold and the draft checks with the figure and number-word rules. The closed error registry and the one-code fault registry (`INTERNAL_ERROR`) are module constants; the skill reads no file, not even its own manifest.

### Directive (`instructions.md`)

Registry id, the three actions, when not to use, what the caller owns, the request table, the analysis rules, every template sentence, the rules a caller draft must meet, the warnings and the errors in order.

### Reference (`schemas/`)

JSON Schemas for the request and the output (documentation; the runtime checks every rule in code).

### Fixtures (`fixtures/`)

Ten synthetic reference pairs: a template draft of one result with its range and a key premise, a template draft of a three-period trajectory, the scaffold of the first request, an accepted caller draft, and one caller draft or request for each of an unknown bracketed id, a missing key flag, an unsupported figure, a missing caveat, a bound on the wrong side and a link to an unknown premise. `card_ui_samples.json` is the output of the first pair.

## Manifest Details

**Parameters Schema:**
* `action` (string, required): `draft`, `scaffold` or `check_draft`.
* `model_run` (object, required): `run_label`, `scope` (`business`, `industry`, `economy`), `horizon`, optional `notes`.
* `outputs` (array, required): 1 to 200 results `{output_id, metric, value, unit, period, lower_bound?, upper_bound?}`.
* `assumptions` (array, required): 1 to 50 premises `{assumption_id, statement, is_key, value?}`.
* `sensitivities` (array, optional): up to 300 links `{output_id, assumption_id, effect, note?}`.
* `options` (object, optional): `include_summary`, `max_conclusions` (a JSON integer written without a fraction or an exponent, 1 to 20, default 10).
* `draft` (object, `check_draft` only): `summary` and 1 to 20 conclusions, at most `max_conclusions`.

Ids match `[a-z][a-z0-9_]{1,31}`; a decimal string matches `-?(?:0|[1-9][0-9]{0,14})(?:\.[0-9]{1,6})?`, with ASCII digits only. Each quoted pattern is the one the code compiles, applied with ASCII rules, and the whole value must match. JSON numbers are rejected as figures. The manifest parameter schema is flat (one `type` and a description per field, and the `enum` of `action`); the nested rules are checked in code, so every error code can be reached through hosts that validate parameters first.

**Outputs Schema:**
* `status` (string): `completed`, or `error` for a contract violation (a code from the error registry) or an internal fault (`INTERNAL_ERROR`).
* `status`, `review_status` (always `awaiting_practitioner_review`), `scope`, and `warnings` (fixed sentences) in every completed result.
* `draft` and `check_draft`: `draft_source` (`template` or `caller_draft`), `summary`, `conclusions` (`conclusion_id`, `statement`, `cited_outputs`, `cited_assumptions`, `key_dependency_flag`, `sensitivity_note`).
* `scaffold`: `slots` and `rules`.

Contract violations return `{"status": "error", "error": {"code", "detail"}}`. `detail` holds a fixed `reason`, the `field` path when one applies and, with codes 6 to 11, `conclusion_index` when the fault lies in one conclusion, as its 0-based position. A code 1 fault inside a conclusion names it in `field` only, and a fault in the summary has `field` `draft.summary` and no index. No error carries a draft, and no detail repeats an input value.

**Error registry (closed, in check order):** `INVALID_REQUEST`, `DUPLICATE_IDENTIFIER`, `UNKNOWN_REFERENCE`, `OUTPUT_RANGE_INVALID`, `DRAFT_TOO_MANY_CONCLUSIONS`, `DRAFT_UNKNOWN_REFERENCE`, `DRAFT_CITATION_MISMATCH`, `DRAFT_PREMISE_MISSING`, `DRAFT_KEY_FLAG_MISSING`, `DRAFT_CAVEAT_MISSING`, `DRAFT_UNSUPPORTED_FIGURE`. **Fault registry (one code):** `INTERNAL_ERROR`, returned only when an unexpected exception escapes the checks.

## Environment

No environment variables. Fully offline; all inputs are passed to `execute()`. Reads no file, not even inside its bundle.

## Example Usage (Direct)

```python
import json
import os

from skill_assay.core.loader import SkillLoader

bundle = SkillLoader.load_skill("finance/forecast_output_conclusion_drafter")
skill = bundle["class"]()
root = os.path.join("skills", "finance", "forecast_output_conclusion_drafter", "fixtures")

with open(os.path.join(root, "template_draft_single_result_params.json")) as f:
    request = json.load(f)
drafted = skill.execute(request)
print(drafted["conclusions"][0]["statement"])

# Put the template draft into the request shape expected by check_draft:
request["action"] = "check_draft"
request["draft"] = {
    "summary": "",
    "conclusions": [
        {
            key: drafted["conclusions"][0][key]
            for key in (
                "statement",
                "cited_outputs",
                "cited_assumptions",
                "key_dependency_flag",
                "sensitivity_note",
            )
        }
    ],
}
print(skill.execute(request)["status"])
```

## Usage Examples

Guides: [Usage index](../usage/README.md) · [Agent loops](../usage/agent_loops.md). No skill-specific API keys.

The skill's `execute()` makes no model call: in the snippets below the model belongs to the caller's agent, which calls the skill as a tool.

Use `bundle["class"]()` in the snippets below; explicit `bundle["module"].ForecastOutputConclusionDrafterSkill()` also works.

Sample user message: *Draft conclusions from this forecast run for my review, with references and caveats.*

The provider snippets share this compact setup:

```python
import json
import os

with open(
    os.path.join(
        "skills",
        "finance",
        "forecast_output_conclusion_drafter",
        "fixtures",
        "template_draft_single_result_params.json",
    )
) as f:
    DRAFT_PARAMS = json.load(f)
USER_MESSAGE = (
    "Draft conclusions with the forecast conclusion tool for my review. "
    f"Request: {json.dumps(DRAFT_PARAMS)}"
)
```

### Gemini

```python
import google.genai as genai
from google.genai import types
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("finance/forecast_output_conclusion_drafter")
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
        print(result["status"], result.get("warnings", result.get("error")))
```

### Claude

```python
import os

import anthropic
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("finance/forecast_output_conclusion_drafter")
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
        print(result["status"], result.get("warnings", result.get("error")))
```

### OpenAI

```python
import json
import os

from openai import OpenAI
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("finance/forecast_output_conclusion_drafter")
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
    print(result["status"], result.get("warnings", result.get("error")))
```

### DeepSeek

```python
import json
import os

from openai import OpenAI
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("finance/forecast_output_conclusion_drafter")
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
    print(result["status"], result.get("warnings", result.get("error")))
```

### Ollama (prompt mode)

```python
import json

from skill_assay.core.loader import SkillLoader

bundle = SkillLoader.load_skill("finance/forecast_output_conclusion_drafter")
skill = bundle["class"]()
prompt = (
    "You may call tools as JSON blocks.\n"
    f"Tool: {bundle['manifest']['name']}\n"
    f"Instructions:\n{bundle['instructions']}\n"
    f"User: {USER_MESSAGE}"
)
print(prompt)
# When the model emits JSON tool args, pass them to execute:
result = skill.execute(DRAFT_PARAMS)
print(json.dumps(result, indent=2))
```

## Limitations (v0.1)

- **One run per call.** Results of several runs are not compared.
- **Periods in input order.** The skill does not parse period names; the caller lists each metric's results chronologically.
- **Form of the evidence, not its truth.** A supported figure is one that the figure rule above admits; whether the data or the wording is right stays with the practitioner.
- **Fixed warnings.** The skill emits applicable warnings from six fixed sentence templates. Other ambiguities in the inputs are outside those checks.

---

<!-- skill-history:begin -->
## Skill history

This bundle was written in this repository. Its provenance is anchored in
this repository (`anchor: repository` in `manifest.yaml`, with the content
hash refreshed whenever a bundle file changes). It is published with the
package release whose changelog lists it.
<!-- skill-history:end -->
