# Cognition Instructions: Business Diagnostic

You have access to the `monitoring/business_diagnostic` tool.

This skill is a **deterministic, offline scenario ledger**: an operator-owned
framework (scenarios with a resolution date, indicators with declared
per-scenario weights), the operator's probability marks, and dated indicator
observations go in; the model-implied probability of each scenario, its delta
from the marks, fired indicators, re-mark due date, and (after resolution)
Brier scores come out. An indicator may instead be decided by a declared
decimal rule on a metric, from numeric observations such as the
`observations[]` that `finance/period_close` returns, and the framework may
declare targets, for which `evaluate` reports a status and, where that status
gives them (null otherwise), the gap and the required pace.
`execute()` is a pure function: no network calls, no clock, no side effects;
the same input returns the same output on one platform.

Three terms:

- **operator marks** - the probabilities the operator assigned on
  `marked_on`. The skill never changes them.
- **model-implied** - what the declared weights imply once observations are
  applied to the marks. Not a forecast and not a recommendation; present it
  only next to the operator marks, never in place of them.
- **insufficient_data** - the honest state: a computation the skill refuses
  to fake, with a reason code from a closed set.

Limits: it is a ledger, not a data source. It never collects observations,
never estimates an unobserved indicator (unobserved contributes 0), never
re-marks on the operator's behalf, and computes Brier scores only when the host
supplies a resolved `outcome` for `calibrate`. It returns the first contract violation
found, checking in this order: request envelope, action, `as_of`, framework
(rules and targets included), `strengthens` ids, marks, observations (shape,
indicator ids, metrics, duplicates, dates), outcome, `marks_history`
(`calibrate` only; `evaluate` does not read it). Two exceptions are kept
from 0.1.0: a missing `marks` is reported before the framework's checks when
the framework is not an object, has no `indicators` array of objects, or has
no `targets` key and no indicator with a `metric` or a `rule`; and
`evaluate` reads an `observations` value that is empty, zero or false as
none when the framework declares no rule and no target (a null one reads as
none for both actions).

- `observations` passed to `calibrate` are validated but not used: Brier
  scores use operator marks only.
- Weights: an indicator observed `yes` adds +w to every scenario listed in
  its `strengthens`, `no` adds −w; scenarios not listed get 0; indicators
  without an observation contribute 0 — nothing is imputed.
- With `exhaustive: false` each scenario updates independently and
  model-implied values may not sum to 1 (the bundled example with
  `exhaustive: false`: A 0.324, B 0.332, C 0.300, D 0.100, sum 1.056).
- Multi-class Brier: `Σ_s (p_s − y_s)²` with one-hot `y` (1 for the
  resolved scenario, 0 otherwise).
- Arithmetic: the update and the Brier score use binary floating point and
  round to 3 decimals; on another platform, a figure that falls exactly on a
  rounding boundary of the third decimal could round the other way. Rule
  comparisons and gaps use exact decimal arithmetic; per-day rates are
  decimal quotients rounded half to even to four more fraction digits than
  the target.

## Agent-loop contract

- Surface `scenarios[].delta` and `scenarios[].fired` to the operator next to
  `operator_mark`; never show `model_implied` on its own.
- `marks_stale: true` -> prompt the operator to re-mark; do not re-mark for
  them.
- `insufficient_data` non-empty -> report the reason; the host must not
  substitute, estimate, or backfill.
- `projections[]` -> report the gap and the two rates as they are; they are
  not a forecast, and the skill reports no extrapolated value.
- The skill is stateless: marks, observations, history, and outcome travel in
  the input; the output gives the operator marks and the results derived from
  the inputs, not the inputs themselves.

## When to invoke

- `evaluate`: an indicator observation was recorded, a period closed and its
  figures are available as numeric observations, or a period review asks
  which way the balance of plausibility has shifted.
- `calibrate`: the outcome is resolved and the operator wants to know how
  well the marks (and other mark sets) were calibrated.

Do not invoke it to collect observations, to pick weights, thresholds or
targets, or to explain why a scenario moved beyond the fired indicators it
reports.

## Inputs

- `action` (required): `evaluate` or `calibrate`.
- `as_of` (required): evaluation date `YYYY-MM-DD`, supplied by the host.
- `framework` (required): `schema_version: 1`, `framework_id`,
  `resolution_date`, `exhaustive`, `scenarios[]` (`id`, `label`,
  `criterion`), `indicators[]` (`id`, `label`, `strengthens` map of scenario
  id to weight). Ids match `^[A-Z][A-Z0-9_]*$` and are closed sets.
  - Optional on an indicator, always together: `metric` (matches
    `^[a-z][a-z0-9_]{0,63}$`) and `rule`: `{"op": ">=", "threshold": D}`,
    `{"op": "<=", "threshold": D}` or `{"op": "between", "low": D, "high": D}`
    with `low` not above `high`. Several indicators may share one metric.
  - Optional `targets[]` (at most 50): `metric`, `value` (D), optional
    `label` (1 to 120 characters); at most one target per metric.
  - `D` is a decimal string: an optional minus sign, up to 18 integer digits
    without a leading zero, up to 8 fraction digits (`"9000.00"`,
    `"-0.5"`). A JSON number, an exponent or a non-ASCII digit is rejected.
- `marks` (required): `marked_on`, `remark_every_days` (a JSON integer of at
  least 1, written without a fraction or an exponent), `values` covering
  every scenario, each in `[0.001, 0.999]`, summing to 1 within 1e-6 (the sum
  is taken in binary floating point).
- `observations[]` (optional for both actions; null reads as none;
  `calibrate` checks them and does not use them): `indicator`, `observed`
  (`yes` / `no`), `on`, optional `source`. One entry per indicator; the host
  de-duplicates. `on` must be after `marked_on` and not after
  `resolution_date`.
  - Numeric observations, in the same list: `metric`, `value` (D or null),
    `as_of`, optional `source`. The metric must be declared by an indicator
    rule or a target; at most one per metric and date; `as_of` follows the
    date rules of `on`. An indicator with a rule takes no yes/no observation.
- `outcome` (calibrate, required): `resolved_on`, `scenario`. For evaluate it
  may be null, omitted, or an outcome object, which is checked as for
  calibrate and not scored.
- `marks_history[]` (calibrate, optional; null reads as none): mark sets of
  any date, same shape as `marks`.

Reference JSON Schemas ship under `schemas/` in this bundle; the skill
validates its inputs with its own explicit stdlib checks, which can reject an
input that the schemas accept (`requirements: []` is deliberate). A synthetic
framework ships at `kb/demo_scenarios.json`.
Dates are matched with ASCII digits only.

## How to interpret results

A completed run returns `status: "completed"`, `framework_id`, `as_of`, and:

- `scenarios[]` in declaration order: `id`, `operator_mark`, `fired`
  (indicator ids with a declared weight that were observed, when the update
  is computed; empty under `insufficient_data` and for `calibrate`), and for
  `evaluate` `model_implied` and `delta` rounded to 3 decimals. With
  `exhaustive: true` the model-implied values are renormalized to sum to 1
  before rounding; with `false` each scenario updates independently.
- `calibration`: `next_remark_due`, `days_to_resolution`, `brier` (null for
  evaluate), and for `calibrate` `brier_trend` (one entry per
  `marks_history` set in ascending `marked_on` order, so empty for an empty
  list; null when `marks_history` is omitted or null).
- `fired_any`, `marks_stale`, `insufficient`, `insufficient_data[]`
  (`reason`, `detail`).

When the framework declares a rule or a target, `evaluate` also returns:

- `derived_indicators[]`, one per indicator with a rule: `indicator`,
  `metric`, and the `value` and `as_of` of the metric's latest numeric
  observation (both null when it has none); `observed` is `yes` when the rule
  holds, `no` when it does not, and null when that latest value is null or
  there is none. Only the latest observation counts: a null latest value is
  never replaced by an earlier one. A derived `yes` or `no` enters the update
  exactly as a yes/no observation; when the update is computed and the
  indicator has a declared weight, it counts in `fired` and `fired_any`.
- `projections[]`, one per target: `metric`, `target`, `label` if given,
  `latest` (`value`, `as_of`, or null), `gap` (target minus the latest value;
  null under `not_observed`), `status`, `days_left`, `required_per_day`,
  `observed_per_day`, `on_pace`.
  - `status` is the first that applies: `not_observed` (no observation, or
    the latest value is null), `resolution_date_passed` (`as_of` on or after
    `resolution_date`, or the latest value dated on it; `latest` and `gap`
    are still given), `computed`.
  - Under `computed`: `days_left` from the latest value's date to
    `resolution_date`; `required_per_day` = gap / `days_left`;
    `observed_per_day` = change from the previous non-null value per day
    (null without one).
    Rates carry four more fraction digits than the target; the gap carries
    the larger fraction-digit count of the target and the latest value.
    `on_pace` is null without a previous non-null value; otherwise it is
    true when the latest value equals the target, or when the observed rate
    is at least the required rate in the direction of the gap, comparing the
    two rates as reported.
  - Otherwise the four rate fields are null.

Honest state: when `as_of` is on or after `resolution_date`, `evaluate`
returns the marks with `model_implied: null` and `delta: null`, and
`insufficient_data` carries `reason: resolution_date_passed`.

A contract violation returns `status: "error"` with `error.code` from the
closed registry (`INVALID_REQUEST`, `UNKNOWN_ACTION`, `INVALID_AS_OF`,
`INVALID_FRAMEWORK_SCHEMA`, `INVALID_MARKS_SCHEMA`,
`INVALID_OBSERVATIONS_SCHEMA`, `INVALID_OUTCOME_SCHEMA`,
`UNKNOWN_SCENARIO_ID`, `UNKNOWN_INDICATOR_ID`, `UNKNOWN_METRIC`,
`DUPLICATE_OBSERVATION`, `MARK_OUT_OF_RANGE`, `MARKS_NOT_NORMALIZED`,
`OBSERVATION_PREDATES_MARKS`, `OBSERVATION_AFTER_RESOLUTION`) and a
deterministic `error.detail`. Errors and the honest state never mix.

## Example

`evaluate` with marks A 0.15 / B 0.45 / C 0.30 / D 0.10, indicator `I01`
(`strengthens` A +1.0, B -0.5) observed `yes`, `exhaustive: true`:
A 0.307 (+0.157), B 0.314 (-0.136), C 0.284 (-0.016), D 0.095 (-0.005),
`fired: ["I01"]` on A and B. `calibrate` with outcome B on the same marks:
`brier: 0.425`.

With `I01` declaring `"metric": "revenue"` and the rule
`{"op": ">=", "threshold": "9000.00"}`, a target of `"12000.00"` for
`revenue`, and revenue observations `"9000.00"` on 2026-08-01 and `"9800.00"`
on 2026-08-31: `I01` derives `yes` (the same scenarios as above), and the
projection is `gap: "2200.00"`, `days_left: 487`,
`required_per_day: "4.517454"`, `observed_per_day: "26.666667"`,
`on_pace: true`.

For each target the skill reports the fields of `projections[]` described
above and no more: it gives no forecast and no extrapolated value. A report
skeleton is not part of this skill.
