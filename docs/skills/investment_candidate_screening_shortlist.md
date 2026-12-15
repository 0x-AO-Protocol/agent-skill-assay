# Investment Candidate Screening Shortlist

**Domain:** `finance`
**Skill ID:** `finance/investment_candidate_screening_shortlist`
**Issuer:** [@mrmasa88](https://github.com/mrmasa88) ([AO](https://github.com/0x-AO-Protocol)) · **Project contact:** m@orblabs.ch
<!-- skill-doc-meta:begin -->
**Version**: `0.1.0`
<!-- skill-doc-meta:end -->
**Maturity:** Provisional — available for evaluation; interfaces or behavior may change in a compatible or documented breaking release.
**Recommended install:** `pip install "agent-skill-assay[finance_investment_candidate_screening_shortlist]"`. See [Install extras](../usage/install_extras.md).

[Skill Library](README.md) · [Testing](../TESTING.md)

Screens candidate company and asset records against a practice's focus and exclusion rules and orders the eligible ones into a shortlist that awaits a practitioner's approval, with an asset's condition evaluated from recorded attributes only and no inspection. Candidates outside the allowed segments and sectors are set aside first, then those caught by the first exclusion rule that fires; the rest are ordered by the ranking priorities, each with an explicit direction (`higher_first` or `lower_first`). Every shortlisted candidate carries a placement reason written from fixed sentence templates, and every completed result carries `approval_status: awaiting_practitioner_approval` and `inspection_scope: records_only`.

`execute()` makes no model call and uses no network, clock, file or environment; identical requests return identical output. Figures are decimal strings compared exactly, so no binary floating-point value is read or returned.

## When not to use

- **Not for judging a site or facility.** The skill reports what the records say; it never inspects anything and never says it did.
- **Not a final decision.** The shortlist is a proposal; a practitioner approves or rejects it before any candidate advances.
- **Not for incomplete or unstructured records.** Every candidate needs a segment, a sector and the attributes the rules name, and every eligible candidate needs the financial attributes the priorities name.
- **Not without stated priorities.** When two or more candidates remain, the caller must say which figures order them and in which direction.

## Design split

- **The caller supplies the records and the criteria**: the focus, the exclusion rules in order, the ranking priorities with their directions, which attributes record an asset's condition, and the candidate records.
- **The skill screens, orders and explains**: every exclusion with the test that removed it, the ranks, the cut, and a reason for every shortlisted candidate (see Placement reasons).
- **A practitioner chooses.** The shortlist waits for that approval; any physical evaluation stays outside the skill.

## Screening and ordering

- Each candidate, in input order, is set aside when its segment is not in `allowed_segments`, else when its sector is not in `allowed_sectors`, else by the first rule that fires: `in_list` and `not_in_list` test a text value against `values`; `below_threshold` and `above_threshold` test a number against `threshold`, strictly. Matching is exact and case-sensitive.
- A rule on one of the `condition_attributes` is reported as a `condition_rule`, any other as an `exclusion_rule`.
- The eligible candidates are ordered by the priority values in priority order, compared as decimals; candidates equal on every priority keep their input order and share a rank (1 plus the number of candidates with a strictly better key).
- The shortlist is the first `shortlist_size` eligible candidates. A tie inside it is allowed; a cut that falls between two equal candidates fails with `TIE_AT_CUTOFF`. `not_shortlisted` lists the rest with their ranks.

## Placement reasons

Each reason states the rank among the eligible candidates, the segment and sector inside the focus, the rules passed (or that none were configured) and, when priorities are supplied, the priorities and the candidate's values (shortened as below), and then one of: the only eligible candidate; tied with the listed candidates; placed above the next eligible candidate on the first priority where they differ, with both values; or the lowest-placed candidate. For an asset it ends with the designated condition attributes the asset carries, up to five (a text longer than 40 characters is shown as `(text on record)`), or a sentence saying that its condition was not assessed because no designated attribute is recorded or none was designated.

In the ordering sentence, the `Tied with` sentence and the summary's ordering phrase, a list of more than three names, values or labels shows the first three and then `and <m> more`, after a comma, for example `Tied with c1, c2, c3, and 4 more on every priority; listed in input order.` The direction of a priority after the third is only in the request. `ranking_values`, `tied_with` and `condition_values` hold in full every value and label that the sentences shorten, and `deciding_comparison` holds the comparison of a `Placed above` sentence (`null` otherwise). A reason is at most 2,000 characters and the summary at most 1,500.

The summary counts the records screened, those set aside by the focus and by rules (and how many of those on condition attributes), the eligible and the shortlisted ones, and ends: *Only the supplied records were used; no physical inspection was performed or inferred.*

## Check order (fail-closed)

The first failing check returns its code:

1. `INVALID_REQUEST` — the request form, field by field: types, patterns, lengths and counts; no control character or lone surrogate in a text; `values` only with the list conditions and `threshold` only with the threshold conditions; no name `segment`, `sector`, `kind` or `candidate_label` in either attribute list of a candidate, and no rule on `candidate_label`. With more than one fault, the first in the order that `instructions.md` gives is reported.
2. Repeats (`DUPLICATE_IDENTIFIER`), each compared only within its own list or the scope in parentheses: allowed segments, allowed sectors, condition attributes, then rule by rule its id (among the rule ids) and its values (within that rule), then candidate by candidate its label (among the labels) and its attribute names (within that candidate, across both lists), then the priority attributes.
3. `ATTRIBUTE_MISSING`, then `RULE_TYPE_MISMATCH` — for each rule and each candidate: the candidate lacks the rule's attribute, or a threshold rule meets a text value or a list rule a number.
4. Screening (no error).
5. `ORDERING_UNJUSTIFIED` — two or more candidates are eligible and no ranking priority is supplied.
6. `ATTRIBUTE_MISSING`, then `RULE_TYPE_MISMATCH` — for each priority and each eligible candidate: the attribute is absent, or it is not a financial attribute.
7. `TIE_AT_CUTOFF` — the cut falls inside a tie.

## Bundle layout

The skill lives in `skills/finance/investment_candidate_screening_shortlist/`. [Skill anatomy](../introduction.md#skill-anatomy). **Contract** — see Manifest Details below. **Assurance** — `test_skill.py` in the bundle.

### Effect (`skill.py`)

Pure Python with the standard library modules `re`, `decimal` and `typing`: request checks written out in code, the screening, an ordering by exact decimal comparisons, the cut, and the reason and summary templates. The closed error registry and the one-code fault registry (`INTERNAL_ERROR`) are module constants; the skill reads no file, not even its own manifest.

### Directive (`instructions.md`)

Registry id, when not to use, what the caller owns, the request table, the check order, the screening and ordering rules, every sentence template, and the output and error shapes.

### Reference (`schemas/`)

JSON Schemas for the request and the output (documentation; the runtime checks every rule in code).

### Fixtures (`fixtures/`)

Nine synthetic reference pairs: companies ordered on two priorities, assets with a condition rule and a tie broken by the second priority, a single eligible candidate, and one request for each of a missing ranking priority, an attribute missing from one candidate, a tie at the cut, a threshold rule on a text value, a shortlist size of zero and a repeated candidate label. `card_ui_samples.json` is the output of the first pair.

## Manifest Details

**Parameters Schema:**
* `practice_criteria` (object, required): `allowed_segments` and `allowed_sectors` (1 to 100 texts of 1 to 64 characters each) and optional `condition_attributes` (up to 20 attribute names).
* `exclusion_rules` (array, required): 0 to 50 rules `{rule_id, attribute, condition, values | threshold}`.
* `candidates` (array, required): 1 to 500 records `{candidate_label, kind, segment, sector, descriptive_attributes?, financial_attributes}`.
* `ranking_priorities` (array, optional): up to 20 `{attribute, direction}`; needed when two or more candidates are eligible.
* `shortlist_size` (integer, required): a JSON integer written without a fraction or an exponent, from 1 to 50.

Attribute names match `[a-z][a-z0-9_]{0,63}`; a decimal string matches `-?(?:0|[1-9][0-9]{0,14})(?:\.[0-9]{1,6})?`, with ASCII digits only and no exponent, separator or space. Each quoted pattern is the one the code compiles, applied with ASCII rules, and the whole value must match. JSON numbers are rejected as figures. The manifest parameter schema is flat (one `type` and a description per field); the nested rules are checked in code, so every error code can be reached through hosts that validate parameters first.

**Outputs Schema:**
* `status` (string): `completed`, or `error` for a contract violation (a code from the error registry) or an internal fault (`INTERNAL_ERROR`).
* `approval_status` (string): always `awaiting_practitioner_approval`.
* `inspection_scope` (string): always `records_only`.
* `shortlist` (array): each entry with `candidate_label`, `kind`, `segment`, `sector`, `rank`, `ranking_reason`, `ranking_values`, `deciding_comparison` (the comparison of a `Placed above` sentence, and `null` otherwise), `tied_with`, `condition_values`.
* `not_shortlisted` (array): `{candidate_label, rank}` beyond the cut.
* `excluded` (array): `{candidate_label, failed_attribute, failed_condition, rule_id, screen, observed_value}` in input order.
* `summary` (string): the counts, in fixed sentences.

Contract violations return `{"status": "error", "error": {"code", "detail"}}`. `detail` holds a fixed `reason`; the `field` path when one applies; `candidate_index`, the 0-based position in `candidates` of the candidate a rule or priority check failed on (`ATTRIBUTE_MISSING`, `RULE_TYPE_MISMATCH`) or, for `TIE_AT_CUTOFF`, of the first candidate beyond the cut; and, only with a rule's checks, `rule_index`, the rule's 0-based position in `exclusion_rules`. Every other error carries neither index. No error carries a shortlist, and no detail repeats an input value.

**Error registry (closed; see the check order above for when each code is returned):** `INVALID_REQUEST`, `DUPLICATE_IDENTIFIER`, `ATTRIBUTE_MISSING`, `RULE_TYPE_MISMATCH`, `ORDERING_UNJUSTIFIED`, `TIE_AT_CUTOFF`. **Fault registry (one code):** `INTERNAL_ERROR`, returned only when an unexpected exception escapes the checks.

## Environment

No environment variables. Fully offline; all inputs are passed to `execute()`. Reads no file, not even inside its bundle.

## Example Usage (Direct)

```python
import json
import os

from skill_assay.core.loader import SkillLoader

bundle = SkillLoader.load_skill("finance/investment_candidate_screening_shortlist")
skill = bundle["class"]()
root = os.path.join(
    "skills", "finance", "investment_candidate_screening_shortlist", "fixtures"
)

with open(os.path.join(root, "companies_two_key_ordering_params.json")) as f:
    request = json.load(f)
result = skill.execute(request)
print(result["approval_status"], result["inspection_scope"])
for entry in result["shortlist"]:
    print(entry["rank"], entry["candidate_label"], entry["ranking_reason"])
print(result["summary"])
```

## Usage Examples

Guides: [Usage index](../usage/README.md) · [Agent loops](../usage/agent_loops.md). No skill-specific API keys.

The skill's `execute()` makes no model call: in the snippets below the model belongs to the caller's agent, which calls the skill as a tool.

Use `bundle["class"]()` in the snippets below; explicit `bundle["module"].InvestmentCandidateScreeningShortlistSkill()` also works.

Sample user message: *Screen these acquisition candidates against our focus and rules and give me a shortlist of two to review.*

The provider snippets share this compact setup:

```python
import json
import os

with open(
    os.path.join(
        "skills",
        "finance",
        "investment_candidate_screening_shortlist",
        "fixtures",
        "companies_two_key_ordering_params.json",
    )
) as f:
    SCREEN_PARAMS = json.load(f)
USER_MESSAGE = (
    "Screen these candidates with the shortlist tool and tell me which ones "
    f"await approval and why. Request: {json.dumps(SCREEN_PARAMS)}"
)
```

### Gemini

```python
import google.genai as genai
from google.genai import types
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("finance/investment_candidate_screening_shortlist")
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
bundle = SkillLoader.load_skill("finance/investment_candidate_screening_shortlist")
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
bundle = SkillLoader.load_skill("finance/investment_candidate_screening_shortlist")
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
bundle = SkillLoader.load_skill("finance/investment_candidate_screening_shortlist")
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

bundle = SkillLoader.load_skill("finance/investment_candidate_screening_shortlist")
skill = bundle["class"]()
prompt = (
    "You may call tools as JSON blocks.\n"
    f"Tool: {bundle['manifest']['name']}\n"
    f"Instructions:\n{bundle['instructions']}\n"
    f"User: {USER_MESSAGE}"
)
print(prompt)
# When the model emits JSON tool args, pass them to execute:
result = skill.execute(SCREEN_PARAMS)
print(json.dumps(result, indent=2))
```

## Limitations (v0.1)

- **Records only.** An asset's condition is what its designated attributes record; the skill cannot tell whether a record is current or correct.
- **Financial attributes order; descriptive attributes screen.** Text has no order of preference, so only financial attributes can be ranking priorities.
- **No tie-breaking at the cut.** When the cut falls between equal candidates the run fails; the caller adds a priority or changes the shortlist size.
- **The approval stays outside.** The skill records no decision and advances no candidate.

---

<!-- skill-history:begin -->
## Skill history

This bundle was written in this repository. Its provenance is anchored in
this repository (`anchor: repository` in `manifest.yaml`, with the content
hash refreshed whenever a bundle file changes). It is published with the
package release whose changelog lists it.
<!-- skill-history:end -->
