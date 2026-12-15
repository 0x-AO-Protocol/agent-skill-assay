# Decision Risk Findings Draft Compiler

**Domain:** `finance`
**Skill ID:** `finance/decision_risk_findings_draft_compiler`
**Issuer:** [@mrmasa88](https://github.com/mrmasa88) ([AO](https://github.com/0x-AO-Protocol)) · **Project contact:** m@orblabs.ch
<!-- skill-doc-meta:begin -->
**Version**: `0.1.0`
<!-- skill-doc-meta:end -->
**Maturity:** Provisional — available for evaluation; interfaces or behavior may change in a compatible or documented breaking release.
**Recommended install:** `pip install "agent-skill-assay[finance_decision_risk_findings_draft_compiler]"`. See [Install extras](../usage/install_extras.md).

[Skill Library](README.md) · [Testing](../TESTING.md)

Turns your agent's risk findings for one decision into a checked draft for practitioner review. `scaffold` numbers the decision's data items and returns the structure the draft must fill: the domains and jurisdictions a finding may use, the impact methods, the caps and, when `environmental` or `clean_technology` is declared, six green-technology categories to address. `compile` checks each finding against the declared scope and data, computes its impact from a cited figure in decimal arithmetic with a basis line, builds the assumptions log and the data lineage, and returns the whole result with `document_status: draft` and `review_state: awaiting_practitioner_review`.

The skill **stores nothing, sends nothing and fetches nothing**. `execute()` makes no model call: the models in the examples below belong to your agent, which calls the skill as a tool. Under the standard profile, on one Python version, identical input returns identical output.

## When not to use

- **Not a risk analysis.** Your agent identifies the risks and writes each finding, its likelihood band, mitigants and assumptions; the skill checks their scope, references, structure and caps and reads each description for the figure rule below; it does not judge whether they are correct.
- **Not a valuation.** Each impact is one cited figure taken as stated, a share of it, or the difference of two; the skill does not estimate, convert or verify any figure.
- **Not advice.** Recommendations pass only when the engagement permits them, and every successful result is a draft for a practitioner.

## Design split

- **Your agent writes:** each finding (risk label, domain, jurisdiction, description, likelihood band, the data item and method of its impact, mitigants, assumptions), the coverage exclusions and any permitted recommendations.
- **The skill applies fixed rules:** item references, the scope and reference checks, the coverage checklist, the figure rule, the impact arithmetic and basis lines, the assumptions log, the data lineage and the conclusion mode.
- **The practitioner reviews:** every successful result carries `document_status: draft` and `review_state: awaiting_practitioner_review`; an error envelope carries neither.

## Impacts

- **Methods:** `as_stated` is the absolute value of the item; `share_of` is the absolute value times `fraction` (a string whose whole value matches `0\.[0-9]{1,4}|1(?:\.0{1,4})?` and is not zero); `difference` is the absolute difference of `item_ref` and `item_ref_b`, which must share a currency. `item_ref_b` may equal `item_ref`; the amount is then `0.00`.
- **Computable items:** the whole value matches `-?(?:0|[1-9][0-9]{0,17})(?:\.[0-9]{1,6})?` (a JSON number is rejected), and the whole unit matches `[A-Z]{3}`, a currency code.
- **Arithmetic:** one private decimal context, rounded half up to two decimals; no binary floating-point value is used.
- **Basis lines:** `{ref} as stated ({metric}, {unit}, source {source_ref})`, `{fraction} of {ref} ({metric}, {unit}, source {source_ref})` and `Difference between {ref} ({metric}, source {source_ref}) and {ref_b} ({metric_b}, source {source_ref_b}), {unit}`.
- **Traceability:** a finding's evidence items are its impact item, `item_ref_b` and its cited items, in that order and without repeats; its `lineage_refs` are the rows of their sources. `data_lineage` has one row per source used, in order of first use, with the metrics used; `assumptions_log` numbers every assumption `A1`, `A2`, ... across findings.

## Green-technology coverage

When the declared domains include `environmental` or `clean_technology`, with `compile` each of six categories, in this order, is covered by a finding (`green_category`) or excluded with a reason, never both: `policy_and_incentive_dependence`, `technology_and_performance`, `input_and_commodity_prices`, `permitting_and_environmental_compliance`, `offtake_and_demand`, `transition_and_stranded_assets`. Otherwise, with `compile`, `coverage` is empty and `coverage_exclusions` is refused; `scaffold` returns no `coverage`, and its `coverage_categories` lists the six categories only when they are required.

## What the figure rule verifies

Each finding's `description` is a factual slot. A decimal digit other than `0`-`9` in the description fails, even when an admitted text holds it. The rest is read in words: runs of ASCII letters, digits and `_` joined by `-`, `.` and `,`. A run of `-`, `.` and `,` that no ASCII letter, digit or `_` follows ends the word, so `8,000.` reads as `8,000`. Before the words are read, a `.` that directly precedes a digit and directly follows no ASCII letter, digit or `_` is read as `0.`, so `.5` is the number 0.5. Then:

- **Identifiers.** A word that is an item reference, a `source_ref`, a `risk_label` or a declared domain is supported.
- **Dates.** A word `YYYY-MM-DD` must equal a date in an admitted text.
- **Numbers.** With commas, a first group of one to three digits, then groups of a comma and three digits; without commas, any digit run; either with at most one decimal part. A number must equal the impact amount, the `fraction`, the fraction times 100 or a number in an admitted text. `375,000`, `375000` and `375000.00` are equal; a sign is not part of a number.
- **Pieces.** Any other word is read in pieces split at `-`, so `1,500-2,000` holds the numbers 1,500 and 2,000. A comma or point next to such a `-` stays in its piece: `5.-6` holds `5.` and 6.
- **Runs.** A piece made only of digits, commas and points is read whole. When it is not a number of the forms above (`5,0000`, `6.0.0`, `5,,000`), it is supported only when an admitted text holds the same run whole, not inside a longer one: its parts never support it, and an admitted `15.2.0` does not support `5.2.0`.
- **Joined figures.** A piece with an ASCII letter or `_` is split into tokens at each run of `.` and `,`; two neighbouring tokens are joined when a digit ends the first and a digit begins the second. Joined tokens of digits only are one run, read as above: `approx.5,0000` holds the run `5,0000`, and `No.1,500` holds the number 1,500. Joined tokens that include a token with an ASCII letter or `_` are one figure, so a run joined to such a token is read with it (`v6.0.0`, `1.5M`, `Q4.5`, `FY2027,000`); such a figure is supported only when it appears whole in an admitted text. Tokens that are not joined are read apart: `Q1,Q2` holds `Q1` and `Q2`, and `approx.5` holds 5.
- **Tokens.** A lone token that joins a digit with an ASCII letter or `_` (`Q4`, `5M`, `3x`, `FY2027`, `8e3`) must equal an identifier or a token of an admitted text, also one inside a longer figure: an admitted `v6.0.0` supports `v6`, but neither `0` nor `6.0.0`.
- **Number words.** The English number words `two` to `twenty`, the tens, `hundred`, `thousand`, `million`, `billion`, `trillion`, `double`, `twice`, `triple`, `doubled`, `tripled` and `halved` (ASCII case folded) must be tokens of an admitted text.

- **Admitted texts** are the decision's `title` and `summary` and the `value`, `metric`, `unit` and `period` of the finding's evidence items, read into words, pieces and tokens by the same steps; the decimal-digit check applies to the description only. A figure found only in an item that is not evidence of the finding fails.
- **Attribution is not checked:** for each figure of the forms above, the rule checks that it has a source in the request, not which statement it came from and not that it is correct.
- **Not read as figures:** superscript and circled digits, fractions, Roman numerals and CJK numerals.
- **The decimal-digit check** uses Python's `str.isdecimal()`, so its verdict follows the Unicode database of the Python version; no identity across Python versions is claimed for it.
- **Only descriptions are read.** Assumptions, mitigants, recommendations and exclusion reasons may carry new figures; they are checked for presence, structure and caps only. A basis line copies `metric` and `unit` as given.

## Agent-loop contract

- `DOMAIN_OUT_OF_SCOPE`, `JURISDICTION_OUT_OF_SCOPE` and `UNKNOWN_ITEM_REF` mean a finding left the declared scope or cited a missing item: correct the finding.
- `IMPACT_NOT_COMPUTABLE` means that the impact item or, for `difference`, `item_ref_b` is not a computable item (above), or that the two items of a difference have different units; the detail's path names the item. Cite in its place an item whose value is numeric and whose unit is a currency code and, for either item of a `difference`, the currency code of the other item, or, for a `difference`, choose `as_stated` or `share_of` with a computable item. A `compile` request whose data hold no such item cannot complete.
- `COVERAGE_INCOMPLETE` names the `category`. If neither a finding nor an exclusion addresses it (`category_unaddressed`), add a finding with that `green_category` or an exclusion with a reason; if both do (`covered_and_excluded`), remove the exclusion, or remove that `green_category` from every finding that carries it.
- `UNSUPPORTED_FIGURE` means the figure rule above found, in a description, either a decimal digit other than `0`-`9`, which fails even when an admitted text holds it, or a figure that the rule does not support; such a figure may still appear elsewhere in the request, for example in an item that is not evidence of the finding. For each such digit, write its figure in ASCII digits where the rule supports that form, or remove that figure; remove any other such figure, cite the item that holds it, or copy it from an admitted text with the characters that make it a word, piece or token there, so that the description reads it as the same form (copy `x-5.-y` whole: `5.` alone reads as the number 5).
- An error envelope with a code from the error registry means the request did not meet the contract: correct the input rather than retry it unchanged. The fault code `INTERNAL_ERROR` is not a contract violation; its `detail` holds only `reason` and `exception`.

## Validation order (fail-closed, deterministic)

The first failing check is returned with a `detail` of `reason` and `path` (and `limit` for a size cap, `category` for coverage). In order: the request object, `action`, unknown keys, required fields and types, list caps, field shapes, repeated keys, data item sources, the fields allowed for the action, each finding's scope, references and impact, coverage with `compile`, recommendations, and the figure rule. The bundle's `instructions.md` lists every step.

## Bundle layout

The skill lives in `skills/finance/decision_risk_findings_draft_compiler/`. [Skill anatomy](../introduction.md#skill-anatomy). **Contract** — see Manifest Details below. **Assurance** — `test_skill.py` in the bundle.

### Effect (`skill.py`)

Pure Python, standard library only: the check list, the item references, the impact arithmetic in one private decimal context, the basis-line templates, the lineage and the figure rule. The closed error registry and the one-code fault registry (`INTERNAL_ERROR`) are module constants; the skill reads no file, not even its own manifest.

### Directive (`instructions.md`)

Registry id, the two actions, the request fields, the impact methods, the figure rule and the check list in order.

### Reference (`schemas/`)

JSON Schemas for the request and the output (documentation; the runtime uses explicit standard-library checks).

### Fixtures (`fixtures/`)

Three reference pairs on synthetic data: a `scaffold` for a green-technology investment, a `compile` for an operational decision with recommendations, and a `compile` with green-technology coverage. `card_ui_samples.json` holds the operational `compile` output.

## Manifest Details

**Parameters Schema:**
* `action` (string, required): `scaffold` or `compile`.
* `decision` (object): `kind`, `title` and `summary`.
* `business_data`, `financial_data` (array): 1 to 500 items each with `metric`, `value`, `unit`, optional `period` and `source_ref`.
* `data_sources` (array): 1 to 200 sources with `source_ref` and `description`.
* `declared_risk_domains`, `declared_jurisdictions` (array): 1 to 50 each.
* `engagement_scope` (object): `recommendations_permitted` and `scope_reference`.
* `findings` (array, `compile` only): 1 to 100 findings.
* `coverage_exclusions` (array, `compile` only, when the categories are required): `category` and `reason`.
* `recommendations` (array, `compile` only): up to 50 texts.

The parameter schema is flat: each property carries one `type` and a description, and only `action` is required at the manifest level, so that every contract code can be reached through `validate_params()` hosts; the per-action requirements and the element shapes are enforced in code.

**Outputs Schema:**
* `scaffold`: `status`, `document_status`, `review_state`, `decision_title`, `decision_kind`, `item_table`, `declared_risk_domains`, `declared_jurisdictions`, `coverage_required`, `coverage_categories`, `impact_methods`, `likelihood_bands`, `recommendations_permitted`, `required_caveats`, `caps`.
* `compile`: `status`, `document_status`, `review_state`, `decision_title`, `decision_kind`, `conclusion_mode`, `findings` (each with `impact_estimate`, `assumption_refs`, `lineage_refs`, `evidence_item_refs`), `assumptions_log`, `data_lineage`, `recommendations`, `coverage_required`, `coverage`, `domains_without_findings`.

Contract violations return `{"status": "error", "error": {"code", "detail"}}` instead.

**Error registry (closed):** `INVALID_REQUEST`, `DUPLICATE_KEY`, `UNKNOWN_SOURCE`, `DOMAIN_OUT_OF_SCOPE`, `JURISDICTION_OUT_OF_SCOPE`, `UNKNOWN_ITEM_REF`, `IMPACT_NOT_COMPUTABLE`, `COVERAGE_INCOMPLETE`, `RECOMMENDATIONS_NOT_PERMITTED`, `UNSUPPORTED_FIGURE`. **Fault registry (one code):** `INTERNAL_ERROR`, returned only when an unexpected exception escapes the checks, with the exception class name only.

## Environment

No environment variables. Fully offline; all inputs are passed to `execute()`. Reads no file, not even inside its bundle.

## Usage Examples

Guides: [Usage index](../usage/README.md) · [Agent loops](../usage/agent_loops.md). No skill-specific API keys.

Use `bundle["class"]()` in the snippets below; explicit `bundle["module"].DecisionRiskFindingsDraftCompilerSkill()` also works. In each snippet the model belongs to your agent; the skill's `execute()` makes no model call.

Sample user message: *Check these risk findings for the invoice move and show me the draft the reviewer will get.*

The provider snippets share this compact setup:

```python
import json
import os

with open(
    os.path.join(
        "skills", "finance", "decision_risk_findings_draft_compiler", "fixtures", "compile_operational_params.json"
    )
) as f:
    COMPILE_PARAMS = json.load(f)
USER_MESSAGE = (
    "Compile the risk findings draft with the findings tool and report its conclusion mode. "
    f"Request: {json.dumps(COMPILE_PARAMS)}"
)
```

### Gemini

```python
import google.genai as genai
from google.genai import types
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("finance/decision_risk_findings_draft_compiler")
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
        print(result["status"], result.get("conclusion_mode", result.get("error")))
```

### Claude

```python
import os

import anthropic
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("finance/decision_risk_findings_draft_compiler")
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
        print(result["status"], result.get("conclusion_mode", result.get("error")))
```

### OpenAI

```python
import json
import os

from openai import OpenAI
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("finance/decision_risk_findings_draft_compiler")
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
    print(result["status"], result.get("conclusion_mode", result.get("error")))
```

### DeepSeek

```python
import json
import os

from openai import OpenAI
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("finance/decision_risk_findings_draft_compiler")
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
    print(result["status"], result.get("conclusion_mode", result.get("error")))
```

### Ollama (prompt mode)

```python
import json

from skill_assay.core.loader import SkillLoader

bundle = SkillLoader.load_skill("finance/decision_risk_findings_draft_compiler")
skill = bundle["class"]()
prompt = (
    "You may call tools as JSON blocks.\n"
    f"Tool: {bundle['manifest']['name']}\n"
    f"Instructions:\n{bundle['instructions']}\n"
    f"User: {USER_MESSAGE}"
)
print(prompt)
# When the model emits JSON tool args, pass them to execute:
result = skill.execute(COMPILE_PARAMS)
print(json.dumps(result, indent=2))
```

## Limitations (v0.1)

- **One decision per call;** the data items, sources and findings are supplied each time.
- **Three impact methods only,** on one cited figure or the difference of two, taken as stated; no figure is estimated, converted or verified.
- **The figure rule reads the forms listed above only,** in descriptions only, and checks a source, not correctness or attribution.
- **Coverage is a fixed checklist** of six categories; whether a finding or an exclusion reason is adequate is for the practitioner.

---

<!-- skill-history:begin -->
## Skill history

This bundle was written in this repository. Its provenance is anchored in
this repository (`anchor: repository` in `manifest.yaml`, with the content
hash refreshed whenever a bundle file changes). It is published with the
package release whose changelog lists it.
<!-- skill-history:end -->
