# Closing Statement Draft Package Assembler

**Domain:** `finance`
**Skill ID:** `finance/closing_statement_draft_package_assembler`
**Issuer:** [@mrmasa88](https://github.com/mrmasa88) ([AO](https://github.com/0x-AO-Protocol)) · **Project contact:** m@orblabs.ch
<!-- skill-doc-meta:begin -->
**Version**: `0.1.0`
<!-- skill-doc-meta:end -->
**Maturity:** Provisional — available for evaluation; interfaces or behavior may change in a compatible or documented breaking release.
**Recommended install:** `pip install "agent-skill-assay[finance_closing_statement_draft_package_assembler]"`. See [Install extras](../usage/install_extras.md).

[Skill Library](README.md) · [Testing](../TESTING.md)

Reconciles a **closing order** and assembles its **unsigned draft documents** for review: `{order, title_findings, fee_inputs, templates, boilerplate, review_queue}` → a reconciliation and, with `assemble`, the documents, missing items, exception placements and a routing record. The buyer and seller charges and dues are computed by fixed formulas per transaction type and compared with the order's expected totals; a package whose totals differ is held, and no figure is changed. Four fixed templates (closing statement, settlement summary, transfer instrument, lender disclosure) are filled from the request only: each amount line of the templates names its source (an order amount or a fee line carries its tag, a charge total carries `[computed]`, and a due line marks the computed due with the word `computed` and carries the expected total's tag; a number inside text copied from the request carries no tag), the two boilerplate passages are copied verbatim, verified title results are placed in their sections in each requested document that carries the section (a verified exception that no requested document carries is listed as a missing item), and every slot that a requested document needs and the request does not fill reads `[MISSING: …]` and is listed (a lender disclosure needs a loan principal above 0; in the amounts section, an absent deposit or loan amount reads `none` and is not listed).

The skill signs, routes, stores and deletes nothing, and the signature lines of its template text read `[NOT SIGNED]`. It returns the package and a routing record for the caller to act on. It needs no environment variable and no file access. This bundle meets the registry's standard profile: `execute()` makes no model call and uses no network, clock, environment or file access, and identical input returns identical output. The documents are drafts for a person's review; the skill does not check that they are complete, final or legally sufficient.

## When not to use

- **Not a signing, recording or delivery tool.** The caller sends the package to the review queue, keeps it for the retention period and removes it afterwards.
- **Not a title examiner.** Title results are verified by the caller before the call; the skill places them, it does not check them.
- **Not for other document types.** Only the four templates are rendered.

## Design split

- **The caller supplies** the order, the title results, the fee entries, the boilerplate passages and the review queue.
- **The skill computes and renders**: charges, dues, the reconciliation, the documents, the missing items and the exception placements.
- **People review and sign.** Every missing item and every discrepancy is resolved at the source, and the package is assembled again.

## Totals and reconciliation

| Figure | purchase, transfer | refinance |
| :--- | :--- | :--- |
| buyer charges | buyer fees + buyer shares of split fees | buyer fees |
| seller charges | seller fees + seller shares of split fees | 0.00 |
| buyer due | consideration − loan principal − deposits held + buyer charges | buyer charges |
| seller due | consideration − seller charges | 0.00 |

A split fee gives the seller half, rounded down to the cent, and the buyer the rest. `balanced` is true when both computed totals equal the expected totals; each unequal total gives one discrepancy (computed minus expected), buyer due first. `package_status` is `held` when the package does not balance and `ready_for_review` otherwise. In a refinance only buyer-side fees are accepted, and the buyer side is labelled Borrower.

## Templates

| Template | Transaction types | Sections |
| :--- | :--- | :--- |
| `closing_statement` | all | TRANSACTION, AMOUNTS, CHARGES, TOTALS, TITLE, NOTICES, STATUS |
| `settlement_summary` | all | TOTALS, CHARGES, NOTICES, STATUS |
| `transfer_instrument_draft` | purchase, transfer | PARTIES, PROPERTY, CONSIDERATION, TITLE EXCEPTIONS, EXECUTION, NOTICES, STATUS |
| `lender_disclosure_draft` | purchase, refinance | LOAN, BORROWER CHARGES, TOTALS, NOTICES, STATUS |

Verified title results appear only in the documents whose template has their section: the closing statement lists exceptions, requirements and notes, and the transfer instrument lists exceptions and requirements. A verified result with `is_exception: false` is listed nowhere when no requested document has its target section. A result with `is_exception: false` and `verified: false` is in no document and is listed as a missing item (`FINDING_NOT_VERIFIED`), whatever its `target_section`. A verified exception that no requested document carries has an empty `documents` list in `exception_placements` and is also a missing item (`EXCEPTION_UNPLACED`).

## Missing items

The closed list, in this order: `CLOSING_DATE_MISSING`, `PARTY_MISSING`, `PROPERTY_MISSING`, `LOAN_PRINCIPAL_MISSING`, `FINDING_NOT_VERIFIED`, `EXCEPTION_UNPLACED`. Each item carries a reference and a fixed text. Missing items do not hold a package; they go to the reviewer. `reconcile` returns no missing items.

## Validation order (fail-closed)

The checks run in a fixed order and the first failing check decides the code; `instructions.md`, under "Errors", gives each stage with its codes. The skill's error detail holds a fixed reason token, the JSON path of the fault when it has one and, for a size cap, the limit; it never repeats request text. An unexpected internal fault returns `INTERNAL_ERROR`.

## Bundle layout

The skill lives in `skills/finance/closing_statement_draft_package_assembler/`. Roles: [Skill anatomy](../introduction.md#skill-anatomy). **Contract**: `manifest.yaml`. **Assurance**: `test_skill.py` in the bundle.

### Effect (`skill.py`)

Validation, the reconciliation in one private decimal context, and the four fixed templates.

### Directive (`instructions.md`)

When to call `reconcile` and `assemble`, how to read discrepancies, missing items and placements, and which steps stay with the caller.

### Reference (`schemas/`)

`request.schema.json` and `output.schema.json` document the request, both results and the error envelope.

### Fixtures (`fixtures/`)

Synthetic requests with their expected results: a balanced purchase with two documents; a refinance that does not reconcile; a transfer with missing items and a retention period; and a seller-side fee in a refinance.

## Usage Examples

Guides: [Usage index](../usage/README.md) · [Agent loops](../usage/agent_loops.md). No skill-specific API keys.

The skill's `execute()` makes no model call. In the snippets below, the model belongs to the caller's agent, which calls the skill as a tool and passes its arguments to `execute()`.

Sample user message: *Reconcile this closing order and prepare the draft package for review.*

The provider snippets share this compact setup:

```python
import json
import os

with open(
    os.path.join(
        "skills",
        "finance",
        "closing_statement_draft_package_assembler",
        "fixtures",
        "assemble_balanced_purchase_params.json",
    )
) as f:
    PACKAGE_PARAMS = json.load(f)
USER_MESSAGE = (
    "Reconcile this closing order and prepare the draft package with the closing "
    f"package tool. Request: {json.dumps(PACKAGE_PARAMS)}"
)
```

### Gemini

```python
import google.genai as genai
from google.genai import types
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("finance/closing_statement_draft_package_assembler")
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
        print(result["status"], result.get("package_status", result.get("error")))
```

### Claude

```python
import os

import anthropic
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("finance/closing_statement_draft_package_assembler")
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
        print(result["status"], result.get("package_status", result.get("error")))
```

### OpenAI

```python
import json
import os

from openai import OpenAI
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("finance/closing_statement_draft_package_assembler")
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
    print(result["status"], result.get("package_status", result.get("error")))
```

### DeepSeek

```python
import json
import os

from openai import OpenAI
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("finance/closing_statement_draft_package_assembler")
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
    print(result["status"], result.get("package_status", result.get("error")))
```

### Ollama (prompt mode)

```python
import json

from skill_assay.core.loader import SkillLoader

bundle = SkillLoader.load_skill("finance/closing_statement_draft_package_assembler")
skill = bundle["class"]()
prompt = (
    "You may call tools as JSON blocks.\n"
    f"Tool: {bundle['manifest']['name']}\n"
    f"Instructions:\n{bundle['instructions']}\n"
    f"User: {USER_MESSAGE}"
)
print(prompt)
# When the model emits JSON tool args, pass them to execute:
result = skill.execute(PACKAGE_PARAMS)
print(json.dumps(result, indent=2))
```

## Limitations (v0.1)

- **Four templates only**, rendered in fixed text; any other document type is outside this version.
- **No signing, routing or storage**: the caller acts on the routing record.
- **Text is copied as given**: labels, summaries, party names, the property description and the passages appear verbatim wherever a document shows them; a title result that is not verified, or whose section no requested document carries, appears in none.
- **Bounds**: at most 200 fees, 200 title results and 4 templates per request; amounts have at most two decimals.

---

<!-- skill-history:begin -->
## Skill history

This bundle was written in this repository. Its provenance is anchored in
this repository (`anchor: repository` in `manifest.yaml`, with the content
hash refreshed whenever a bundle file changes). It is published with the
package release whose changelog lists it.
<!-- skill-history:end -->
