# Business Diagnostic

**Domain:** `monitoring`
**Skill ID:** `monitoring/business_diagnostic`
**Issuer:** [@mrmasa88](https://github.com/mrmasa88) ([AO](https://github.com/0x-AO-Protocol)) · **Project contact:** m@orblabs.ch
<!-- skill-doc-meta:begin -->
**Version**: `0.2.0`
<!-- skill-doc-meta:end -->
**Maturity:** Provisional — available for evaluation; interfaces or behavior may change in a compatible or documented breaking release.
**Recommended install:** `pip install "agent-skill-assay[monitoring_business_diagnostic]"`. See [Install extras](../usage/install_extras.md).

[Skill Library](README.md) · [Testing](../TESTING.md)

Deterministic **scenario ledger and calibration**: `{action, as_of, framework, marks, observations?, outcome?, marks_history?}` (`calibrate` requires `outcome`) → `scenarios[]` + `calibration`. An operator-maintained framework (scenarios with a resolution date, leading indicators with declared per-scenario weights) and the operator's probability marks are evaluated against dated indicator observations. `evaluate` returns the model-implied probability of each scenario under the declared weights, its delta from the marks, which indicators fired, the next re-mark due date, and days to resolution. `calibrate` returns Brier scores once an outcome is resolved. Since 0.2.0 an indicator may be decided by a declared decimal rule on a metric, from **numeric observations** in the shape that [`finance/period_close`](period_close.md) returns in `observations[]`, and the framework may declare **targets**: `evaluate` then also returns the derived indicators and, per target, a status and, where that status gives them (`null` otherwise), the gap and the **required pace** to reach it by the resolution date, with no extrapolated value. Checks every input that the action reads (`evaluate` does not read `marks_history`) in a fixed order, with two exceptions kept from 0.1.0 (see the validation order below); a closed error registry; and one honest state (`insufficient_data` with a reason code). `execute()` is a pure function: no network, no clock, no side effects; the same input gives the same output on one platform. The interface is defined by this bundle.

Where [`monitoring/kpi_gate`](kpi_gate.md) answers "did this period breach a rule?", this skill answers "across periods, which way has the balance of plausibility shifted, and how well calibrated were the operator's marks?". It is a **ledger, not a data source**: observations are recorded beforehand by the host or the operator; the skill never collects them, never estimates an unobserved indicator, and never re-marks on the operator's behalf.

> **Skill chains:** Stateless and terminal — marks, observations, history, and outcome travel in the input; the output gives the operator marks (`scenarios[].operator_mark`) and what the skill derives from the inputs (fired indicators, `derived_indicators`, `projections`, and for `calibrate` the Brier scores), not the inputs themselves. Run after the host records an observation, or after a period close: the `observations[]` of `finance/period_close` are numeric observations, accepted as given when the framework declares each of their metrics (`revenue` and `cash_closing`) in an indicator rule or a target, their `as_of` (the period end) is after `marks.marked_on` and not after `resolution_date`, and each value has at most 18 integer digits and at most 8 fraction digits (a value beyond them returns `INVALID_OBSERVATIONS_SCHEMA`); see [Skill chaining](../usage/skill_chaining.md).

## Three terms

- **Operator marks** — the probabilities the operator assigned on `marked_on`. Never overwritten.
- **Model-implied** — what the declared weights imply once observations are applied to the marks. Not a forecast and not a recommendation; always shown next to the operator marks, never in place of them.
- **insufficient_data** — the honest state: a computation the skill refuses to fake, with a reason code from a closed set.

## Design split

- **The framework is operator-owned, versioned, and strict-schema.** Scenario ids and indicator ids are closed sets declared by the framework; the skill takes all runtime scenarios and indicators from the request.
- **The skill's closed error registry covers contract violations only** (schema failures, undeclared ids, marks that do not sum to 1 within 1e-6, malformed or out-of-order dates). These codes are the skill's identity and never change per operator.
- **Unobserved indicators contribute 0; nothing is estimated.** With `exhaustive: true` the model-implied values are renormalized to sum to 1 before rounding; with `false` each scenario updates independently.
- **The evaluation date is an input** (`as_of`). The skill never reads the clock, so staleness and days to resolution are reproducible offline.

## Agent-loop contract

- Surface `scenarios[].delta` and `scenarios[].fired` next to `operator_mark`; never present `model_implied` on its own
- `marks_stale: true` → prompt the operator to re-mark; never re-mark for them
- `insufficient_data` non-empty → report the reason; the host must not substitute, estimate, or backfill
- Top-level booleans for chain conditions: `fired_any`, `marks_stale`, `insufficient`

## Arithmetic

- Observation signal `o_i`: `yes` → +1, `no` → −1, unobserved → 0. A derived `yes` or `no` (below) gives the same signal.
- For each scenario *s*: `logit(p_s') = logit(p_s) + Σ_i w_{i,s} · o_i`, where `w_{i,s}` is `indicators[i].strengthens[s]`, or 0 when that map has no entry for the declared scenario *s*.
- Weights: an indicator observed `yes` adds +w to every scenario listed in its `strengthens`, `no` adds −w; scenarios not listed get 0; indicators without an observation contribute 0 — nothing is imputed.
- `exhaustive: true` → divide every `p_s'` by their sum. With `exhaustive: false` each scenario updates independently and model-implied values may not sum to 1. Example (the end-to-end framework and marks, `I01` observed `yes`, `exhaustive: false`): A 0.324 (+0.174), B 0.332 (−0.118), C 0.300 (0.000), D 0.100 (0.000), sum 1.056.
- `model_implied` and `delta` are rounded to 3 decimals after normalization.
- Multi-class Brier: `Σ_s (p_s − y_s)²` with one-hot `y` (1 for the resolved scenario, 0 otherwise), 3 decimals; `brier_trend` scores each `marks_history` set in ascending `marked_on` order.
- The update and the Brier score use binary floating point (`log` and `exp`) and round to 3 decimals, unchanged from 0.1.0. On one platform the same input gives the same figures; on another platform, a figure that falls exactly on a rounding boundary of the third decimal could round the other way.
- Rule comparisons, gaps and per-day rates are decimal arithmetic with one private context (40 digits, round half to even). No binary floating-point value enters them.

## Numeric indicators and observations

- An indicator may declare a `metric` (`^[a-z][a-z0-9_]{0,63}$`) and a `rule`, always together: `{"op": ">=", "threshold": D}`, `{"op": "<=", "threshold": D}` or `{"op": "between", "low": D, "high": D}` with `low` not above `high` (a closed range). Several indicators may share one metric.
- `D` is a decimal string: an optional minus sign, up to 18 integer digits without a leading zero, up to 8 fraction digits. A JSON number, an exponent or a non-ASCII digit is rejected.
- A numeric observation is an element of `observations[]` with the key `metric`: `{"metric", "value": D or null, "as_of", "source"?}`. Its metric must be declared by an indicator rule or a target (`UNKNOWN_METRIC` otherwise); at most one per metric and date; `as_of` follows the date rules of `on`.
- For each indicator with a rule, in declaration order, the skill takes the metric's numeric observation with the latest `as_of` and compares its value with the rule exactly: true gives `yes`, false gives `no`. A `null` latest value, or no observation, leaves the indicator unobserved; an earlier value is never used instead. The result is reported in `derived_indicators[]` and enters the update exactly as a yes/no observation would.
- An indicator with a rule takes no yes/no observation: one is rejected with `INVALID_OBSERVATIONS_SCHEMA`.

## Targets and the required pace

`framework.targets[]` (at most 50, one per metric): `{"metric", "value": D, "label"?}`, the label 1 to 120 characters. For each target, in declaration order, `evaluate` reports in `projections[]`: `metric`, `target`, `label` if given, `latest` (`value` and `as_of` of the metric's latest numeric observation, or `null`), `gap`, `status`, `days_left`, `required_per_day`, `observed_per_day` and `on_pace`.

- `gap` = target − latest value, exact, written with the larger number of fraction digits of the two strings.
- `status` is the first that applies: `not_observed` (no observation, or the latest value is `null`); `resolution_date_passed` (`as_of` on or after `resolution_date`, or the latest value is dated on it; `latest` and `gap` are still given); `computed`.
- Under `computed`: `days_left` = days from the latest value's date to `resolution_date`; `required_per_day` = gap / `days_left`; `observed_per_day` = (latest value − previous non-null value) / days between their dates (`null` without a previous non-null value). With `k` the number of fraction digits of the target's string, both rates are rounded half to even to `k + 4` fraction digits; a zero is written without a sign.
- `on_pace` is `null` without a previous non-null value. Otherwise it is `true` when the latest value equals the target, and else compares the two rates as reported: `observed_per_day ≥ required_per_day` when the gap is positive, `≤` when it is negative.
- Under the other two statuses, `days_left`, `required_per_day`, `observed_per_day` and `on_pace` are `null`. Under `not_observed`, `gap` is `null` as well. No status is an error.
- The skill reports no extrapolated value and no forecast.

Example (the end-to-end framework, `I01` with `"metric": "revenue"` and `{"op": ">=", "threshold": "9000.00"}`, a target `"12000.00"` for `revenue`, revenue `"9000.00"` on 2026-08-01 and `"9800.00"` on 2026-08-31): `I01` derives `yes`, the scenarios equal those of the yes/no example, and the projection is `gap: "2200.00"`, `status: "computed"`, `days_left: 487`, `required_per_day: "4.517454"` (2200 / 487), `observed_per_day: "26.666667"` (800 / 30), `on_pace: true` (`fixtures/numeric_target_params.json`).

## Validation order (fail-closed, deterministic)

The first contract violation found is returned: request envelope → `action` → `as_of` → framework shape (rules and targets included) → `strengthens` ids → marks (shape, undeclared ids, missing ids, range, sum) → observations (shape, including a yes/no observation of an indicator with a rule → undeclared indicator ids → undeclared metrics → duplicates → dates) → outcome → `marks_history` (`calibrate` only; `evaluate` does not read it). Within each step the observations are checked in order. Two exceptions are kept from 0.1.0: a missing `marks` is reported before the framework's checks when the framework is not an object, has no `indicators` array of objects, or has no `targets` key and no indicator with a `metric` or a `rule`; and `evaluate` reads an `observations` value that is empty, zero or false as none when the framework declares no rule and no target. A `null` `observations` reads as none for both actions. Requests valid for 0.1.0 keep their outputs on the same platform. Dates use ASCII digits in both the earlier and the new input shapes.

## Bundle layout

The skill lives in `skills/monitoring/business_diagnostic/`. [Skill anatomy](../introduction.md#skill-anatomy). **Contract** — see Manifest Details below. **Assurance** — `test_skill.py` in the bundle.

### Effect (`skill.py`)

Pure Python evaluation: fail-closed validation in the order above, closed error registry, logit-space update, optional renormalization, Brier scoring, decimal rules and the projections described above. Standard library only; no clock, no network, no file access. The manifest data the skill returns is a constant in the source (every key of `manifest.yaml` except `provenance`).

### Directive (`instructions.md`)

Registry ID, the three terms, agent-loop contract (deltas next to marks, re-mark prompts, `insufficient_data` never backfilled), when to invoke, and how to read completed runs vs contract errors.

### Reference (`schemas/`)

JSON Schemas for `framework`, `marks`, `observations`, `outcome`, and the `output` shape (documentation; runtime uses explicit stdlib checks). In-bundle `fixtures/` hold the end-to-end example, the numeric examples, one minimal input per error code, the card samples, and the 0.1.0 outputs that this version reproduces byte for byte (`regression_v0_1_0.json`).

### Corpus (`kb/`)

Synthetic demo framework (`demo_scenarios.json`, timestamped and sourced): four scenarios and two indicators, identical to the end-to-end fixture.

## Manifest Details

**Parameters Schema:**
* `action` (string, required): `evaluate` or `calibrate`.
* `as_of` (string, required): evaluation date `YYYY-MM-DD` supplied by the host.
* `framework` (object, required): `schema_version: 1`, `framework_id`, `resolution_date`, `exhaustive`, `scenarios[]` (`id`, `label`, `criterion`), `indicators[]` (`id`, `label`, `strengthens` map, optional `metric` and `rule` together), optional `targets[]` (`metric`, `value`, optional `label`). Ids match `^[A-Z][A-Z0-9_]*$`.
* `marks` (object, required): `marked_on`, `remark_every_days` (a JSON integer of at least 1, written without a fraction or an exponent), `values` covering every scenario, each in `[0.001, 0.999]`, summing to 1 within 1e-6 (the sum is taken in binary floating point).
* `observations` (array, optional for both actions; `null` reads as none; `calibrate` checks them and does not use them): `indicator`, `observed` (`yes` / `no`), `on`, optional `source`. One entry per indicator; `on` must be after `marked_on` and not after `resolution_date`. Numeric observations in the same list: `metric`, `value` (decimal string or `null`), `as_of`, optional `source`; at most one per metric and date.
* `outcome` (object, required for `calibrate`; for `evaluate` it may be null, omitted or an object, which is checked and not scored): `resolved_on`, `scenario`.
* `marks_history` (array, optional for `calibrate`; `null` reads as none): mark sets of any date, same shape as `marks`.

Reference JSON Schemas ship under the bundle's `schemas/` directory. The skill validates its inputs with its own explicit stdlib checks, which can reject an input that the schemas accept (`requirements: []` is deliberate; no runtime `jsonschema` dependency).

**Outputs Schema:**
* `status` (string): `completed` for an evaluation run; `error` for a contract violation.
* `framework_id` (string), `as_of` (string): echoed from the input.
* `scenarios` (array): per declared scenario in declaration order — `id`, `operator_mark`, `fired`; for `evaluate` also `model_implied` and `delta` (3 decimals, or `null` under `insufficient_data`).
* `calibration` (object): `next_remark_due`, `days_to_resolution`, `brier` (`null` for `evaluate`); for `calibrate` also `brier_trend` (an array, or `null` when `marks_history` is omitted or `null`).
* `fired_any`, `marks_stale`, `insufficient` (boolean); `insufficient_data` (array of `reason` + `detail`).
* `derived_indicators` (array, `evaluate` only, present only when the framework declares a rule or a target): per indicator with a rule — `indicator`, `metric`, `value` and `as_of` (those of the metric's latest numeric observation; both `null` when it has none), `observed` (`yes`, `no` or `null`).
* `projections` (array, `evaluate` only, present only when the framework declares a rule or a target): per target — `metric`, `target`, `label`, `latest`, `gap`, `status`, `days_left`, `required_per_day`, `observed_per_day`, `on_pace`; their `null` cases are stated under Targets and the required pace.

A request valid for 0.1.0 keeps the same output keys and values on the same platform. Contract violations return `{"status": "error", "error": {"code", "detail"}}` instead — errors and the honest state never mix.

**Error registry (closed):** `INVALID_REQUEST`, `UNKNOWN_ACTION`, `INVALID_AS_OF`, `INVALID_FRAMEWORK_SCHEMA`, `INVALID_MARKS_SCHEMA`, `INVALID_OBSERVATIONS_SCHEMA`, `INVALID_OUTCOME_SCHEMA`, `UNKNOWN_SCENARIO_ID`, `UNKNOWN_INDICATOR_ID`, `UNKNOWN_METRIC`, `DUPLICATE_OBSERVATION`, `MARK_OUT_OF_RANGE`, `MARKS_NOT_NORMALIZED`, `OBSERVATION_PREDATES_MARKS`, `OBSERVATION_AFTER_RESOLUTION`.

**Honest state (closed):** `resolution_date_passed` — `evaluate` with `as_of` on or after `resolution_date` returns the marks with `model_implied: null` and `delta: null`.

## Environment

No environment variables. Fully offline; all inputs are passed to `execute()`.

## Example Usage (Direct)

The bundle ships a synthetic end-to-end example with `as_of` added (`fixtures/example_evaluate_params.json`, `fixtures/example_calibrate_params.json`, `kb/demo_scenarios.json`):

```python
import json
import os

from skill_assay.core.loader import SkillLoader

bundle = SkillLoader.load_skill("monitoring/business_diagnostic")
skill = bundle["class"]()
root = os.path.join("skills", "monitoring", "business_diagnostic", "fixtures")

with open(os.path.join(root, "example_evaluate_params.json")) as f:
    params = json.load(f)

result = skill.execute(params)
print(result["status"], result["framework_id"], result["as_of"])
for row in result["scenarios"]:
    print(row["id"], row["operator_mark"], row["model_implied"], row["delta"], row["fired"])
print(result["calibration"], result["marks_stale"])
```

Expected: A 0.307 (+0.157), B 0.314 (−0.136), C 0.284 (−0.016), D 0.095 (−0.005), `fired: ["I01"]` on A and B, `next_remark_due 2026-10-16`, `days_to_resolution 485`. The calibrate fixture (outcome B) returns `brier: 0.425`.

## Usage Examples

Guides: [Usage index](../usage/README.md) · [Agent loops](../usage/agent_loops.md). No skill-specific API keys.

Use `bundle["class"]()` in the snippets below; explicit `bundle["module"].BusinessDiagnosticSkill()` also works.

Sample user messages: *Update the launch scenario ledger with this week's observation and tell me which way the balance moved.* — then, after resolution — *The outcome is in: scenario B resolved on 2027-12-31. Score the marks and the earlier mark sets.*

The provider snippets share this setup (the same values as the bundle's end-to-end fixtures and `kb/demo_scenarios.json`):

```python
AS_OF = "2026-09-02"
FRAMEWORK = {
    "schema_version": 1,
    "framework_id": "demo_launch_2026",
    "resolution_date": "2027-12-31",
    "exhaustive": True,
    "scenarios": [
        {"id": "A", "label": "wired launch", "criterion": "Product launches through an existing partner channel before the resolution date."},
        {"id": "B", "label": "branded launch", "criterion": "Product launches under its own brand before the resolution date."},
        {"id": "C", "label": "no launch", "criterion": "No launch of any kind before the resolution date."},
        {"id": "D", "label": "residual", "criterion": "Any outcome not covered by A, B, or C."},
    ],
    "indicators": [
        {"id": "I01", "label": "design document published", "strengthens": {"A": 1.0, "B": -0.5}},
        {"id": "I07", "label": "timing synchronized with market window", "strengthens": {"B": 1.0, "A": -0.5}},
    ],
}
MARKS = {
    "marked_on": "2026-07-18",
    "remark_every_days": 90,
    "values": {"A": 0.15, "B": 0.45, "C": 0.30, "D": 0.10},
}
OBSERVATIONS = [{"indicator": "I01", "observed": "yes", "on": "2026-08-20", "source": "ref-12"}]
OUTCOME = {"resolved_on": "2027-12-31", "scenario": "B"}
MARKS_HISTORY = [
    {"marked_on": "2026-04-19", "remark_every_days": 90, "values": {"A": 0.15, "B": 0.40, "C": 0.35, "D": 0.10}},
    {"marked_on": "2026-01-19", "remark_every_days": 90, "values": {"A": 0.25, "B": 0.25, "C": 0.25, "D": 0.25}},
]
EVALUATE_USER_MESSAGE = (
    f"Evaluate this scenario ledger with the business diagnostic tool as of {AS_OF}. "
    f"framework={FRAMEWORK} marks={MARKS} observations={OBSERVATIONS}"
)
CALIBRATE_USER_MESSAGE = (
    f"The outcome is resolved. Calibrate these marks with the business diagnostic tool as of {AS_OF}. "
    f"framework={FRAMEWORK} marks={MARKS} outcome={OUTCOME} marks_history={MARKS_HISTORY}"
)


def show_evaluate(result):
    # Deltas and fired indicators next to the operator marks, never model_implied alone.
    for row in result["scenarios"]:
        print(row["id"], row["operator_mark"], row["model_implied"], row["delta"], row["fired"])
    print("marks_stale:", result["marks_stale"], "insufficient_data:", result["insufficient_data"])


def show_calibrate(result):
    print("brier:", result["calibration"]["brier"])
    print("brier_trend:", result["calibration"]["brier_trend"])
```

Expected: evaluate → A 0.307 (+0.157), B 0.314 (−0.136), C 0.284 (−0.016), D 0.095 (−0.005), `fired: ["I01"]` on A and B; calibrate → `brier: 0.425`, `brier_trend` 2026-01-19 0.75 then 2026-04-19 0.515.

### Full loop (evaluate → calibrate)

Host rules for the two-action loop:

- (a) The host supplies `as_of` on every call; the skill never reads the clock.
- (b) Stateless: `marks`, `observations`, `marks_history`, and `outcome` travel in the JSON input; the output gives the operator marks and the results derived from the inputs, not the inputs themselves. Keep the ledger on the host side.
- (c) Surface `delta` and `fired` next to `operator_mark`. **Never present `model_implied` on its own.**
- (d) `marks_stale: true` → prompt the operator to re-mark; the host never re-marks for them.
- (e) `insufficient_data` non-empty → report the reason code; do not substitute, estimate, or backfill.
- (f) Chain conditions use the top-level booleans `fired_any`, `marks_stale`, and `insufficient`.

The loop is two tool calls. After an observation is recorded, the host sends `EVALUATE_USER_MESSAGE`, the model calls the tool with `action: "evaluate"`, and the host presents `scenarios[]` next to the operator marks. After the outcome resolves, the host sends `CALIBRATE_USER_MESSAGE`, the model calls the tool with `action: "calibrate"` (adding `marks_history` when other mark sets exist), and the host reports `calibration["brier"]` and `calibration["brier_trend"]`. Every provider block below runs both calls in sequence.

### Runnable examples

- Local execute: [`examples/business_diagnostic_demo.py`](../../examples/business_diagnostic_demo.py) — runs the in-bundle fixtures fully offline: evaluate, calibrate, and one fail-closed contract error

### Gemini

```python
import google.genai as genai
from google.genai import types
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("monitoring/business_diagnostic")
skill = bundle["class"]()
client = genai.Client()
gemini_tool = SkillLoader.to_gemini_tool(bundle)
config = types.GenerateContentConfig(
    tools=[gemini_tool],
    system_instruction=bundle["instructions"],
)


def run_tool_call(user_message, show):
    response = client.models.generate_content(
        model="gemini-3.5-flash-lite", contents=user_message, config=config
    )
    for part in response.candidates[0].content.parts:
        if part.function_call:
            show(skill.execute(dict(part.function_call.args)))


run_tool_call(EVALUATE_USER_MESSAGE, show_evaluate)  # after the observation
run_tool_call(CALIBRATE_USER_MESSAGE, show_calibrate)  # after the outcome resolves
```

### Claude

```python
import os

import anthropic
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("monitoring/business_diagnostic")
skill = bundle["class"]()
client = anthropic.Anthropic(api_key=os.environ.get("ANTHROPIC_API_KEY"))
tools = [SkillLoader.to_claude_tool(bundle)]


def run_tool_call(user_message, show):
    response = client.messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=1024,
        system=bundle["instructions"],
        tools=tools,
        messages=[{"role": "user", "content": user_message}],
    )
    for block in response.content:
        if block.type == "tool_use":
            show(skill.execute(dict(block.input)))


run_tool_call(EVALUATE_USER_MESSAGE, show_evaluate)  # after the observation
run_tool_call(CALIBRATE_USER_MESSAGE, show_calibrate)  # after the outcome resolves
```

### OpenAI

```python
import json
import os

from openai import OpenAI
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("monitoring/business_diagnostic")
skill = bundle["class"]()
client = OpenAI(api_key=os.environ.get("OPENAI_API_KEY"))
tool = SkillLoader.to_openai_tool(bundle)


def run_tool_call(user_message, show):
    response = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[
            {"role": "system", "content": bundle["instructions"]},
            {"role": "user", "content": user_message},
        ],
        tools=[tool],
    )
    message = response.choices[0].message
    if message.tool_calls:
        args = json.loads(message.tool_calls[0].function.arguments)
        show(skill.execute(args))


run_tool_call(EVALUATE_USER_MESSAGE, show_evaluate)  # after the observation
run_tool_call(CALIBRATE_USER_MESSAGE, show_calibrate)  # after the outcome resolves
```

### DeepSeek

```python
import json
import os

from openai import OpenAI
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("monitoring/business_diagnostic")
skill = bundle["class"]()
client = OpenAI(
    api_key=os.environ.get("DEEPSEEK_API_KEY"),
    base_url="https://api.deepseek.com",
)
tool = SkillLoader.to_deepseek_tool(bundle)


def run_tool_call(user_message, show):
    response = client.chat.completions.create(
        model="deepseek-chat",
        messages=[
            {"role": "system", "content": bundle["instructions"]},
            {"role": "user", "content": user_message},
        ],
        tools=[tool],
    )
    message = response.choices[0].message
    if message.tool_calls:
        args = json.loads(message.tool_calls[0].function.arguments)
        show(skill.execute(args))


run_tool_call(EVALUATE_USER_MESSAGE, show_evaluate)  # after the observation
run_tool_call(CALIBRATE_USER_MESSAGE, show_calibrate)  # after the outcome resolves
```

### Ollama (prompt mode)

```python
from skill_assay.core.loader import SkillLoader

bundle = SkillLoader.load_skill("monitoring/business_diagnostic")
skill = bundle["class"]()


def prompt_for(user_message):
    return (
        "You may call tools as JSON blocks.\n"
        f"Tool: {bundle['manifest']['name']}\n"
        f"Instructions:\n{bundle['instructions']}\n"
        f"User: {user_message}"
    )


print(prompt_for(EVALUATE_USER_MESSAGE))
# When the model emits JSON tool args for evaluate, pass them to execute:
show_evaluate(
    skill.execute(
        {
            "action": "evaluate",
            "as_of": AS_OF,
            "framework": FRAMEWORK,
            "marks": MARKS,
            "observations": OBSERVATIONS,
        }
    )
)

print(prompt_for(CALIBRATE_USER_MESSAGE))
# After the outcome resolves, the calibrate tool args:
show_calibrate(
    skill.execute(
        {
            "action": "calibrate",
            "as_of": AS_OF,
            "framework": FRAMEWORK,
            "marks": MARKS,
            "outcome": OUTCOME,
            "marks_history": MARKS_HISTORY,
        }
    )
)
```

## Limitations

- **No data acquisition**: observations are recorded beforehand; the skill never fetches, scrapes, or polls anything. Numeric observations come from the host, for example from `finance/period_close`; the skill closes no books.
- **No estimation**: an unobserved indicator contributes 0; nothing is imputed. A `null` latest value is never replaced by an earlier one.
- **No re-marking**: `marks_stale` prompts the operator; the skill never writes marks.
- **Operator marks only**: `observations` passed to `calibrate` are validated but not used: Brier scores use operator marks only.
- **No weight or threshold tuning**: `strengthens` weights, rules and targets come from the framework; the skill never adjusts them.
- **No forecast**: a projection reports the fields listed under Targets and the required pace, with their `null` cases, and never an extrapolated value.
- One yes/no observation per indicator, and one numeric observation per metric and date, per call; the host de-duplicates before calling.
- The figures of the update and the Brier score are the same on one platform for the same input; they are not promised to be identical across platforms.

The skill is a ledger with declared rules and targets; a report skeleton is not part of it.

---

<!-- skill-history:begin -->
## Skill history

| Version | Change |
| :--- | :--- |
| `0.2.0` | Numeric indicators with decimal rules, numeric observations in the shape that `finance/period_close` returns, targets with the gap and the required pace, and the error code `UNKNOWN_METRIC`. On the same platform, every input valid for 0.1.0 keeps its output byte for byte; a date written with non-ASCII digits, an error before, now fails at the date pattern with the same code. The skill reads no file: the manifest data it returns is a constant in the source. The bundle now meets the standard profile, and its provenance is anchored in this repository (`anchor: repository` in `manifest.yaml`, with the content hash refreshed whenever a bundle file changes). |
| `0.1.0` | Ported on 2026-09-25 from the source archive `agent-skill-assay-sources@1d5c4fecd7b8e24d2581a46873b95a3e2a96004b:skills/monitoring/business_diagnostic` (content SHA-256 `e9209425eb0f061164c5c5794c72e1cf7a64346d8ca2eb08217dd00a69cf779a`). |
<!-- skill-history:end -->
