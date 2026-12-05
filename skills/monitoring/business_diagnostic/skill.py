# SPDX-License-Identifier: MIT
"""Deterministic scenario ledger and calibration.

Implements the published interface with the
same design split as monitoring/kpi_gate: the framework (scenarios,
resolution date, weighted indicators, optional decimal rules and targets) and
the operator's probability marks are operator-owned inputs; the skill takes all
runtime scenarios and indicators from the request. Validation is fail-closed: contract
violations return an error envelope with a code from the closed registry
below, a scenario update that cannot be computed honestly returns
insufficient_data with a reason code, and the two never mix.

Actions:
  evaluate - model-implied probability per scenario under the declared
               weights, delta from the operator marks, fired indicators,
               next re-mark due date, days to resolution; when the framework
               declares a rule or a target, the indicators derived from
               numeric observations and, for each target, a status with the
               gap and the required pace where that status gives them.
  calibrate  - Brier score of the marks against a resolved outcome, plus the
               Brier trend over marks_history when it is given and not null.

Validation is fail-closed and returns the first contract violation found, in
this order, with two exceptions kept from the earlier release (instructions.md
states them): request envelope, action, as_of, framework shape, strengthens
ids, marks, observations, outcome, marks_history (calibrate only).

The update and the Brier score use binary floating point rounded to three
decimals. Every figure of the numeric fields (rule comparisons, gaps, per-day
rates) is decimal arithmetic in one private context, never binary floating
point. The evaluation date is the as_of input; execute() never reads the clock.
"""

import math
import re
from datetime import date, timedelta
from decimal import (
    ROUND_HALF_EVEN,
    Context,
    Decimal,
    DivisionByZero,
    InvalidOperation,
    Overflow,
)
from typing import Any, Dict, List, Optional, Tuple

from skill_assay.core.base_skill import BaseSkill

REGISTRY_ID = "monitoring/business_diagnostic"

# Finite error registry: contract violations only. These codes are the skill's
# identity and never change per operator.
INVALID_REQUEST = "INVALID_REQUEST"
UNKNOWN_ACTION = "UNKNOWN_ACTION"
INVALID_AS_OF = "INVALID_AS_OF"
INVALID_FRAMEWORK_SCHEMA = "INVALID_FRAMEWORK_SCHEMA"
INVALID_MARKS_SCHEMA = "INVALID_MARKS_SCHEMA"
INVALID_OBSERVATIONS_SCHEMA = "INVALID_OBSERVATIONS_SCHEMA"
INVALID_OUTCOME_SCHEMA = "INVALID_OUTCOME_SCHEMA"
UNKNOWN_SCENARIO_ID = "UNKNOWN_SCENARIO_ID"
UNKNOWN_INDICATOR_ID = "UNKNOWN_INDICATOR_ID"
DUPLICATE_OBSERVATION = "DUPLICATE_OBSERVATION"
MARK_OUT_OF_RANGE = "MARK_OUT_OF_RANGE"
MARKS_NOT_NORMALIZED = "MARKS_NOT_NORMALIZED"
OBSERVATION_PREDATES_MARKS = "OBSERVATION_PREDATES_MARKS"
OBSERVATION_AFTER_RESOLUTION = "OBSERVATION_AFTER_RESOLUTION"
UNKNOWN_METRIC = "UNKNOWN_METRIC"

ERROR_REGISTRY = frozenset(
    {
        INVALID_REQUEST,
        UNKNOWN_ACTION,
        INVALID_AS_OF,
        INVALID_FRAMEWORK_SCHEMA,
        INVALID_MARKS_SCHEMA,
        INVALID_OBSERVATIONS_SCHEMA,
        INVALID_OUTCOME_SCHEMA,
        UNKNOWN_SCENARIO_ID,
        UNKNOWN_INDICATOR_ID,
        DUPLICATE_OBSERVATION,
        MARK_OUT_OF_RANGE,
        MARKS_NOT_NORMALIZED,
        OBSERVATION_PREDATES_MARKS,
        OBSERVATION_AFTER_RESOLUTION,
        UNKNOWN_METRIC,
    }
)

# Finite set of reason codes for the honest state (insufficient_data).
REASON_RESOLUTION_DATE_PASSED = "resolution_date_passed"

# The status of a target's projection: the first that applies, in this order.
STATUS_NOT_OBSERVED = "not_observed"
STATUS_RESOLUTION_DATE_PASSED = "resolution_date_passed"
STATUS_COMPUTED = "computed"

ACTION_EVALUATE = "evaluate"
ACTION_CALIBRATE = "calibrate"
_ACTIONS = (ACTION_EVALUATE, ACTION_CALIBRATE)
_PARAM_KEYS = (
    "action",
    "as_of",
    "framework",
    "marks",
    "observations",
    "outcome",
    "marks_history",
)

_ID_RE = re.compile(r"^[A-Z][A-Z0-9_]*$", re.ASCII)
_DATE_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$", re.ASCII)

_MARK_MIN = 0.001
_MARK_MAX = 0.999
_SUM_TOLERANCE = 1e-6
_OBSERVED_VALUES = {"yes": 1, "no": -1}
_ROUNDING = 3

# The numeric fields: metric names, decimal strings, rules and targets.
_METRIC_PATTERN = r"^[a-z][a-z0-9_]{0,63}$"
_METRIC_RE = re.compile(_METRIC_PATTERN, re.ASCII)
_DECIMAL_RE = re.compile(r"^-?(0|[1-9][0-9]{0,17})(\.[0-9]{1,8})?$", re.ASCII)
_RULE_OPS = (">=", "<=", "between")
_MAX_TARGETS = 50
_MAX_LABEL = 120
# One private context for every decimal figure; the thread's context is not used.
# Every field is set here: neither the thread's nor the default context is read.
_CTX = Context(
    prec=40,
    rounding=ROUND_HALF_EVEN,
    Emin=-999999,
    Emax=999999,
    capitals=1,
    clamp=0,
    flags=[],
    traps=[InvalidOperation, DivisionByZero, Overflow],
)


class _ContractError(Exception):
    """Internal signal carrying a closed-registry code and a detail string."""

    def __init__(self, code: str, detail: str):
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail


def _fail(code: str, detail: str) -> None:
    raise _ContractError(code, detail)


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _require_object(value: Any, code: str, path: str) -> None:
    if not isinstance(value, dict):
        _fail(code, f"{path}: expected an object")


def _check_exact_keys(
    obj: Dict[str, Any],
    required: Tuple[str, ...],
    optional: Tuple[str, ...],
    code: str,
    path: str,
) -> None:
    for key in required:
        if key not in obj:
            _fail(code, f"{path}: missing required property '{key}'")
    allowed = set(required) | set(optional)
    for key in sorted(obj):
        if key not in allowed:
            _fail(code, f"{path}: unexpected property '{key}'")


def _check_string(value: Any, code: str, path: str) -> None:
    if not isinstance(value, str):
        _fail(code, f"{path}: expected a string")


def _check_id(value: Any, code: str, path: str) -> None:
    _check_string(value, code, path)
    if not _ID_RE.match(value):
        _fail(code, f"{path}: does not match ^[A-Z][A-Z0-9_]*$")


def _check_date(value: Any, code: str, path: str) -> date:
    _check_string(value, code, path)
    if not _DATE_RE.match(value):
        _fail(code, f"{path}: expected an ISO date (YYYY-MM-DD)")
    try:
        return date.fromisoformat(value)
    except ValueError:
        _fail(code, f"{path}: expected a valid calendar date")
    return date.min  # unreachable; keeps the return type explicit


def _check_decimal(value: Any, code: str, path: str, nullable: bool = False) -> None:
    """A decimal string: optional minus, up to 18 integer and 8 fraction digits."""
    if nullable and value is None:
        return
    if not isinstance(value, str) or not _DECIMAL_RE.fullmatch(value):
        expected = "a decimal string or null" if nullable else "a decimal string"
        _fail(code, f"{path}: expected {expected}")


def _check_metric(value: Any, code: str, path: str) -> None:
    _check_string(value, code, path)
    if not _METRIC_RE.fullmatch(value):
        _fail(code, f"{path}: does not match {_METRIC_PATTERN}")


def _validate_rule(rule: Any, code: str, path: str) -> None:
    _require_object(rule, code, path)
    if "op" not in rule:
        _fail(code, f"{path}: missing required property 'op'")
    op = rule["op"]
    if op not in _RULE_OPS:
        _fail(code, f"{path}.op: expected one of {', '.join(_RULE_OPS)}")
    bounds = ("low", "high") if op == "between" else ("threshold",)
    _check_exact_keys(rule, ("op",) + bounds, (), code, path)
    for key in bounds:
        _check_decimal(rule[key], code, f"{path}.{key}")
    if op == "between" and Decimal(rule["low"]) > Decimal(rule["high"]):
        _fail(code, f"{path}: expected low <= high")


def _validate_targets(targets: Any, code: str) -> None:
    if not isinstance(targets, list):
        _fail(code, "framework.targets: expected an array")
    if len(targets) > _MAX_TARGETS:
        _fail(code, f"framework.targets: expected at most {_MAX_TARGETS} targets")
    seen = set()
    for index, target in enumerate(targets):
        path = f"framework.targets[{index}]"
        _require_object(target, code, path)
        _check_exact_keys(target, ("metric", "value"), ("label",), code, path)
        _check_metric(target["metric"], code, f"{path}.metric")
        _check_decimal(target["value"], code, f"{path}.value")
        if "label" in target:
            _check_string(target["label"], code, f"{path}.label")
            if not 1 <= len(target["label"]) <= _MAX_LABEL:
                _fail(code, f"{path}.label: expected 1 to {_MAX_LABEL} characters")
        if target["metric"] in seen:
            _fail(
                code,
                f"{path}.metric: duplicate target for metric '{target['metric']}'",
            )
        seen.add(target["metric"])


def _validate_framework(framework: Any) -> None:
    code = INVALID_FRAMEWORK_SCHEMA
    _require_object(framework, code, "framework")
    _check_exact_keys(
        framework,
        (
            "schema_version",
            "framework_id",
            "resolution_date",
            "exhaustive",
            "scenarios",
            "indicators",
        ),
        ("targets",),
        code,
        "framework",
    )
    version = framework["schema_version"]
    if not _is_number(version) or version != 1:
        _fail(code, "framework.schema_version: expected the constant 1")
    _check_string(framework["framework_id"], code, "framework.framework_id")
    _check_date(framework["resolution_date"], code, "framework.resolution_date")
    if not isinstance(framework["exhaustive"], bool):
        _fail(code, "framework.exhaustive: expected a boolean")

    scenarios = framework["scenarios"]
    if not isinstance(scenarios, list) or not scenarios:
        _fail(code, "framework.scenarios: expected a non-empty array")
    seen_scenarios = set()
    for index, scenario in enumerate(scenarios):
        path = f"framework.scenarios[{index}]"
        _require_object(scenario, code, path)
        _check_exact_keys(scenario, ("id", "label", "criterion"), (), code, path)
        _check_id(scenario["id"], code, f"{path}.id")
        _check_string(scenario["label"], code, f"{path}.label")
        _check_string(scenario["criterion"], code, f"{path}.criterion")
        if scenario["id"] in seen_scenarios:
            _fail(code, f"{path}.id: duplicate scenario id '{scenario['id']}'")
        seen_scenarios.add(scenario["id"])

    indicators = framework["indicators"]
    if not isinstance(indicators, list):
        _fail(code, "framework.indicators: expected an array")
    seen_indicators = set()
    for index, indicator in enumerate(indicators):
        path = f"framework.indicators[{index}]"
        _require_object(indicator, code, path)
        _check_exact_keys(
            indicator, ("id", "label", "strengthens"), ("metric", "rule"), code, path
        )
        _check_id(indicator["id"], code, f"{path}.id")
        _check_string(indicator["label"], code, f"{path}.label")
        if indicator["id"] in seen_indicators:
            _fail(code, f"{path}.id: duplicate indicator id '{indicator['id']}'")
        seen_indicators.add(indicator["id"])
        strengthens = indicator["strengthens"]
        _require_object(strengthens, code, f"{path}.strengthens")
        for key in sorted(strengthens):
            _check_id(key, code, f"{path}.strengthens: key '{key}'")
            if not _is_number(strengthens[key]):
                _fail(code, f"{path}.strengthens.{key}: expected a number")
        if ("metric" in indicator) != ("rule" in indicator):
            _fail(code, f"{path}: metric and rule must be given together")
        if "rule" in indicator:
            _check_metric(indicator["metric"], code, f"{path}.metric")
            _validate_rule(indicator["rule"], code, f"{path}.rule")
    if "targets" in framework:
        _validate_targets(framework["targets"], code)


def _validate_marks(marks: Any, declared: List[str], path: str) -> None:
    code = INVALID_MARKS_SCHEMA
    _require_object(marks, code, path)
    _check_exact_keys(
        marks, ("marked_on", "remark_every_days", "values"), (), code, path
    )
    _check_date(marks["marked_on"], code, f"{path}.marked_on")
    every = marks["remark_every_days"]
    if not isinstance(every, int) or isinstance(every, bool) or every < 1:
        _fail(code, f"{path}.remark_every_days: expected an integer >= 1")
    values = marks["values"]
    _require_object(values, code, f"{path}.values")
    for key in sorted(values):
        _check_id(key, code, f"{path}.values: key '{key}'")
        if not _is_number(values[key]):
            _fail(code, f"{path}.values.{key}: expected a number")
    declared_set = set(declared)
    for key in sorted(values):
        if key not in declared_set:
            _fail(
                UNKNOWN_SCENARIO_ID,
                f"{path}.values: scenario '{key}' is not declared in "
                "framework.scenarios",
            )
    missing = [sid for sid in declared if sid not in values]
    if missing:
        _fail(
            code,
            f"{path}.values: missing marks for declared scenario(s) "
            + ", ".join(missing),
        )
    for sid in declared:
        value = values[sid]
        if value < _MARK_MIN or value > _MARK_MAX:
            # An integer is written exactly, free of the integer-to-text limit.
            text = format(Decimal(value), "f") if isinstance(value, int) else value
            _fail(
                MARK_OUT_OF_RANGE,
                f"{path}.values.{sid}: {text} is outside "
                f"[{_MARK_MIN}, {_MARK_MAX}]",
            )
    total = sum(values[sid] for sid in declared)
    if abs(total - 1.0) > _SUM_TOLERANCE:
        _fail(
            MARKS_NOT_NORMALIZED,
            f"{path}.values: marks sum to {total!r}, expected 1 within "
            f"{_SUM_TOLERANCE}",
        )


def _validate_numeric_observation(observation: Dict[str, Any], path: str) -> None:
    code = INVALID_OBSERVATIONS_SCHEMA
    _check_exact_keys(
        observation, ("metric", "value", "as_of"), ("source",), code, path
    )
    _check_metric(observation["metric"], code, f"{path}.metric")
    _check_decimal(observation["value"], code, f"{path}.value", nullable=True)
    _check_date(observation["as_of"], code, f"{path}.as_of")
    if "source" in observation:
        _check_string(observation["source"], code, f"{path}.source")


def _check_declared_metrics(
    observations: List[Dict[str, Any]], framework: Dict[str, Any]
) -> None:
    declared = {item["metric"] for item in framework["indicators"] if "rule" in item}
    declared.update(target["metric"] for target in framework.get("targets", []))
    for index, observation in enumerate(observations):
        if "metric" in observation and observation["metric"] not in declared:
            _fail(
                UNKNOWN_METRIC,
                f"observations[{index}]: metric '{observation['metric']}' is not "
                "declared by an indicator rule or a target",
            )


def _validate_observations(
    observations: Any,
    framework: Dict[str, Any],
    marked_on: date,
    resolution_date: date,
) -> None:
    """Check the observations step by step; each step runs over them in order.

    An element with the key metric is a numeric observation; every other element
    is a yes/no observation, checked as in the earlier release.
    """
    code = INVALID_OBSERVATIONS_SCHEMA
    if not isinstance(observations, list):
        _fail(code, "observations: expected an array")
    with_rule = {item["id"] for item in framework["indicators"] if "rule" in item}
    for index, observation in enumerate(observations):
        path = f"observations[{index}]"
        _require_object(observation, code, path)
        if "metric" in observation:
            _validate_numeric_observation(observation, path)
            continue
        _check_exact_keys(
            observation, ("indicator", "observed", "on"), ("source",), code, path
        )
        _check_id(observation["indicator"], code, f"{path}.indicator")
        if observation["observed"] not in _OBSERVED_VALUES:
            _fail(code, f"{path}.observed: expected one of yes, no")
        _check_date(observation["on"], code, f"{path}.on")
        if "source" in observation:
            _check_string(observation["source"], code, f"{path}.source")
        if observation["indicator"] in with_rule:
            _fail(
                code,
                f"{path}: indicator '{observation['indicator']}' declares a rule; "
                "observe its metric instead",
            )

    declared_set = {indicator["id"] for indicator in framework["indicators"]}
    for index, observation in enumerate(observations):
        if "metric" in observation:
            continue
        indicator = observation["indicator"]
        if indicator not in declared_set:
            _fail(
                UNKNOWN_INDICATOR_ID,
                f"observations[{index}]: indicator '{indicator}' is not declared "
                "in framework.indicators",
            )

    _check_declared_metrics(observations, framework)

    seen = set()
    seen_metrics = set()
    for index, observation in enumerate(observations):
        if "metric" in observation:
            metric, as_of = observation["metric"], observation["as_of"]
            if (metric, as_of) in seen_metrics:
                _fail(
                    DUPLICATE_OBSERVATION,
                    f"observations[{index}]: metric '{metric}' is observed more "
                    f"than once on {as_of}; the host must de-duplicate",
                )
            seen_metrics.add((metric, as_of))
            continue
        indicator = observation["indicator"]
        if indicator in seen:
            _fail(
                DUPLICATE_OBSERVATION,
                f"observations[{index}]: indicator '{indicator}' is observed more "
                "than once; the host must de-duplicate",
            )
        seen.add(indicator)

    for index, observation in enumerate(observations):
        key = "as_of" if "metric" in observation else "on"
        observed_on = date.fromisoformat(observation[key])
        if observed_on <= marked_on:
            _fail(
                OBSERVATION_PREDATES_MARKS,
                f"observations[{index}].{key}: {observation[key]} is not after "
                f"marks.marked_on {marked_on.isoformat()}",
            )
        if observed_on > resolution_date:
            _fail(
                OBSERVATION_AFTER_RESOLUTION,
                f"observations[{index}].{key}: {observation[key]} is after "
                f"framework.resolution_date {resolution_date.isoformat()}",
            )


def _validate_outcome(outcome: Any, declared: List[str], required: bool) -> None:
    code = INVALID_OUTCOME_SCHEMA
    if outcome is None:
        if required:
            _fail(code, "outcome: required for action calibrate")
        return
    _require_object(outcome, code, "outcome")
    _check_exact_keys(outcome, ("resolved_on", "scenario"), (), code, "outcome")
    _check_date(outcome["resolved_on"], code, "outcome.resolved_on")
    _check_id(outcome["scenario"], code, "outcome.scenario")
    if outcome["scenario"] not in declared:
        _fail(
            UNKNOWN_SCENARIO_ID,
            f"outcome.scenario: '{outcome['scenario']}' is not declared in "
            "framework.scenarios",
        )


def _validate_marks_history(history: Any, declared: List[str]) -> None:
    if not isinstance(history, list):
        _fail(INVALID_MARKS_SCHEMA, "marks_history: expected an array")
    for index, marks in enumerate(history):
        _validate_marks(marks, declared, f"marks_history[{index}]")


def _logit(probability: float) -> float:
    return math.log(probability / (1.0 - probability))


def _sigmoid(value: float) -> float:
    return 1.0 / (1.0 + math.exp(-value))


def _round(value: float) -> float:
    # Adding 0.0 folds a negative zero into 0.0 so output is canonical.
    return round(value, _ROUNDING) + 0.0


def _brier(values: Dict[str, float], declared: List[str], winner: str) -> float:
    total = 0.0
    for sid in declared:
        target = 1.0 if sid == winner else 0.0
        total += (values[sid] - target) ** 2
    return _round(total)


def _model_implied(
    framework: Dict[str, Any],
    marks: Dict[str, Any],
    observations: List[Dict[str, Any]],
) -> Tuple[Dict[str, float], Dict[str, List[str]]]:
    """Return (model-implied probability per scenario, fired ids per scenario)."""
    signal = {
        observation["indicator"]: _OBSERVED_VALUES[observation["observed"]]
        for observation in observations
    }
    values = marks["values"]
    raw: Dict[str, float] = {}
    fired: Dict[str, List[str]] = {}
    for scenario in framework["scenarios"]:
        sid = scenario["id"]
        shift = 0.0
        fired_here: List[str] = []
        for indicator in framework["indicators"]:
            weight = indicator["strengthens"].get(sid)
            if weight is None:
                continue
            observed = signal.get(indicator["id"], 0)
            if observed == 0:
                continue
            shift += weight * observed
            fired_here.append(indicator["id"])
        raw[sid] = _sigmoid(_logit(values[sid]) + shift)
        fired[sid] = fired_here
    if framework["exhaustive"]:
        total = sum(raw.values())
        raw = {sid: value / total for sid, value in raw.items()}
    return raw, fired


def _metric_series(
    observations: List[Dict[str, Any]],
) -> Dict[str, List[Dict[str, Any]]]:
    """The numeric observations of each metric, oldest first (one per date)."""
    series: Dict[str, List[Dict[str, Any]]] = {}
    for item in observations:
        if "metric" in item:
            series.setdefault(item["metric"], []).append(item)
    for items in series.values():
        items.sort(key=lambda item: date.fromisoformat(item["as_of"]))
    return series


def _derive_indicators(
    framework: Dict[str, Any], by_metric: Dict[str, List[Dict[str, Any]]]
) -> List[Dict[str, Any]]:
    """yes or no for each indicator with a rule, from its metric's latest value."""
    derived = []
    for indicator in framework["indicators"]:
        if "rule" not in indicator:
            continue
        series = by_metric.get(indicator["metric"], [])
        latest = series[-1] if series else {"value": None, "as_of": None}
        observed = None
        if latest["value"] is not None:
            rule, value = indicator["rule"], Decimal(latest["value"])
            if rule["op"] == ">=":
                holds = value >= Decimal(rule["threshold"])
            elif rule["op"] == "<=":
                holds = value <= Decimal(rule["threshold"])
            else:
                holds = Decimal(rule["low"]) <= value <= Decimal(rule["high"])
            observed = "yes" if holds else "no"
        derived.append(
            {
                "indicator": indicator["id"],
                "metric": indicator["metric"],
                "value": latest["value"],
                "as_of": latest["as_of"],
                "observed": observed,
            }
        )
    return derived


def _fraction_digits(text: str) -> int:
    return len(text.partition(".")[2])


def _rate_quantum(target: str) -> Decimal:
    """Per-day rates carry four more fraction digits than the target's string."""
    return Decimal((0, (1,), -(_fraction_digits(target) + 4)))


def _render_decimal(value: Decimal, quantum: Decimal) -> str:
    """Round half to even to the quantum; plain notation; a zero has no sign."""
    rounded = value.quantize(quantum, rounding=ROUND_HALF_EVEN, context=_CTX)
    if rounded.is_zero():
        rounded = rounded.copy_abs()
    return format(rounded, "f")


def _project_target(
    target: Dict[str, Any],
    series: List[Dict[str, Any]],
    as_of: date,
    resolution_date: date,
) -> Dict[str, Any]:
    """The gap to one target and the required pace; no value is extrapolated."""
    entry: Dict[str, Any] = {"metric": target["metric"], "target": target["value"]}
    if "label" in target:
        entry["label"] = target["label"]
    latest = series[-1] if series else None
    entry["latest"] = None
    if latest is not None:
        entry["latest"] = {"value": latest["value"], "as_of": latest["as_of"]}
    entry.update(gap=None, status=STATUS_NOT_OBSERVED, days_left=None)
    entry.update(required_per_day=None, observed_per_day=None, on_pace=None)
    if latest is None or latest["value"] is None:
        return entry
    goal, value = Decimal(target["value"]), Decimal(latest["value"])
    gap = _CTX.subtract(goal, value)
    digits = max(_fraction_digits(target["value"]), _fraction_digits(latest["value"]))
    entry["gap"] = _render_decimal(gap, Decimal((0, (1,), -digits)))
    latest_on = date.fromisoformat(latest["as_of"])
    days_left = (resolution_date - latest_on).days
    if as_of >= resolution_date or days_left <= 0:
        entry["status"] = STATUS_RESOLUTION_DATE_PASSED
        return entry
    quantum = _rate_quantum(target["value"])
    required = _CTX.divide(gap, Decimal(days_left))
    required = required.quantize(quantum, rounding=ROUND_HALF_EVEN, context=_CTX)
    entry["status"] = STATUS_COMPUTED
    entry["days_left"] = days_left
    entry["required_per_day"] = _render_decimal(required, quantum)
    earlier = [item for item in series[:-1] if item["value"] is not None]
    if not earlier:
        return entry
    previous = earlier[-1]
    days = (latest_on - date.fromisoformat(previous["as_of"])).days
    observed = _CTX.divide(
        _CTX.subtract(value, Decimal(previous["value"])), Decimal(days)
    )
    observed = observed.quantize(quantum, rounding=ROUND_HALF_EVEN, context=_CTX)
    entry["observed_per_day"] = _render_decimal(observed, quantum)
    # The rates are compared as reported, after rounding to the quantum.
    if goal == value:
        entry["on_pace"] = True
    elif gap > 0:
        entry["on_pace"] = observed >= required
    else:
        entry["on_pace"] = observed <= required
    return entry


def _projections(
    framework: Dict[str, Any],
    by_metric: Dict[str, List[Dict[str, Any]]],
    as_of: date,
    resolution_date: date,
) -> List[Dict[str, Any]]:
    return [
        _project_target(
            target,
            by_metric.get(target["metric"], []),
            as_of,
            resolution_date,
        )
        for target in framework.get("targets", [])
    ]


def _evaluate(
    params: Dict[str, Any], as_of: date, resolution_date: date
) -> Dict[str, Any]:
    framework = params["framework"]
    marks = params["marks"]
    # A null value reads as no observations. So does an empty, zero or false one, as
    # in the earlier release, unless the framework declares a rule or a target: then
    # a value given must be an array.
    observations = params.get("observations")
    numeric = framework.get("targets") or any(
        "rule" in i for i in framework["indicators"]
    )
    if observations is None or not (observations or numeric):
        observations = []
    declared = [scenario["id"] for scenario in framework["scenarios"]]
    marked_on = date.fromisoformat(marks["marked_on"])
    _validate_observations(observations, framework, marked_on, resolution_date)
    _validate_outcome(params.get("outcome"), declared, required=False)
    by_metric = _metric_series(observations)
    derived = _derive_indicators(framework, by_metric)
    # The update sees a derived yes or no exactly as a yes/no observation.
    signals = [item for item in observations if "metric" not in item]
    signals += [
        {"indicator": entry["indicator"], "observed": entry["observed"]}
        for entry in derived
        if entry["observed"] is not None
    ]

    next_due = marked_on + timedelta(days=marks["remark_every_days"])
    calibration = {
        "next_remark_due": next_due.isoformat(),
        "days_to_resolution": (resolution_date - as_of).days,
        "brier": None,
    }
    insufficient_data: List[Dict[str, Any]] = []
    scenarios: List[Dict[str, Any]] = []
    fired_any = False

    if as_of >= resolution_date:
        insufficient_data.append(
            {
                "reason": REASON_RESOLUTION_DATE_PASSED,
                "detail": {
                    "as_of": as_of.isoformat(),
                    "resolution_date": resolution_date.isoformat(),
                },
            }
        )
        for sid in declared:
            scenarios.append(
                {
                    "id": sid,
                    "operator_mark": marks["values"][sid],
                    "model_implied": None,
                    "delta": None,
                    "fired": [],
                }
            )
    else:
        implied, fired = _model_implied(framework, marks, signals)
        for sid in declared:
            mark = marks["values"][sid]
            scenarios.append(
                {
                    "id": sid,
                    "operator_mark": mark,
                    "model_implied": _round(implied[sid]),
                    "delta": _round(implied[sid] - mark),
                    "fired": fired[sid],
                }
            )
            if fired[sid]:
                fired_any = True

    result = {
        "status": "completed",
        "framework_id": framework["framework_id"],
        "as_of": as_of.isoformat(),
        "scenarios": scenarios,
        "calibration": calibration,
        "fired_any": fired_any,
        "marks_stale": as_of > next_due,
        "insufficient": bool(insufficient_data),
        "insufficient_data": insufficient_data,
    }
    # The two numeric keys appear only when the framework declares a rule or a
    # target, so a framework without them returns the earlier output exactly.
    if derived or framework.get("targets"):
        result["derived_indicators"] = derived
        result["projections"] = _projections(
            framework, by_metric, as_of, resolution_date
        )
    return result


def _calibrate(
    params: Dict[str, Any], as_of: date, resolution_date: date
) -> Dict[str, Any]:
    framework = params["framework"]
    marks = params["marks"]
    declared = [scenario["id"] for scenario in framework["scenarios"]]
    marked_on = date.fromisoformat(marks["marked_on"])
    if "observations" in params and params["observations"] is not None:
        # Numeric observations are checked as for evaluate and otherwise unused.
        _validate_observations(
            params["observations"], framework, marked_on, resolution_date
        )
    outcome = params.get("outcome")
    _validate_outcome(outcome, declared, required=True)
    history = params.get("marks_history")
    if history is not None:
        _validate_marks_history(history, declared)

    winner = outcome["scenario"]
    brier_trend: Optional[List[Dict[str, Any]]] = None
    if history is not None:
        ordered = sorted(
            history, key=lambda item: date.fromisoformat(item["marked_on"])
        )
        brier_trend = [
            {
                "marked_on": item["marked_on"],
                "brier": _brier(item["values"], declared, winner),
            }
            for item in ordered
        ]

    next_due = marked_on + timedelta(days=marks["remark_every_days"])
    scenarios = [
        {"id": sid, "operator_mark": marks["values"][sid], "fired": []}
        for sid in declared
    ]
    return {
        "status": "completed",
        "framework_id": framework["framework_id"],
        "as_of": as_of.isoformat(),
        "scenarios": scenarios,
        "calibration": {
            "next_remark_due": next_due.isoformat(),
            "days_to_resolution": (resolution_date - as_of).days,
            "brier": _brier(marks["values"], declared, winner),
            "brier_trend": brier_trend,
        },
        "fired_any": False,
        "marks_stale": as_of > next_due,
        "insufficient": False,
        "insufficient_data": [],
    }


def _new_keys(framework: Any) -> bool:
    """Whether a framework has targets, or an indicator with a metric or a rule.

    A framework that is not an object, or whose indicators are not a list of
    objects, reads as one without them.
    """
    found = framework.get("indicators") if isinstance(framework, dict) else None
    if not isinstance(found, list) or not all(isinstance(i, dict) for i in found):
        return False
    return "targets" in framework or any("metric" in i or "rule" in i for i in found)


def evaluate_business_diagnostic(params: Dict[str, Any]) -> Dict[str, Any]:
    """Pure evaluation entry point: validates, cross-checks, and evaluates."""
    if not isinstance(params, dict):
        _fail(INVALID_REQUEST, "parameters: expected a JSON object with 'action'")
    for key in sorted(params):
        if key not in _PARAM_KEYS:
            _fail(INVALID_REQUEST, f"parameters: unexpected property '{key}'")
    if "action" not in params:
        _fail(UNKNOWN_ACTION, "action: required input is missing")
    action = params["action"]
    if action not in _ACTIONS:
        _fail(UNKNOWN_ACTION, f"action: expected one of {', '.join(_ACTIONS)}")
    if "as_of" not in params:
        _fail(INVALID_AS_OF, "as_of: required input is missing")
    as_of = _check_date(params["as_of"], INVALID_AS_OF, "as_of")
    if "framework" not in params:
        _fail(INVALID_FRAMEWORK_SCHEMA, "framework: required input is missing")
    framework = params["framework"]
    # The earlier release reports missing marks before the framework's shape; a
    # framework with a key added since is checked first, in the order of the checks,
    # unless it has no indicators array of objects (see _new_keys).
    if "marks" not in params and not _new_keys(framework):
        _fail(INVALID_MARKS_SCHEMA, "marks: required input is missing")
    _validate_framework(framework)
    declared = [scenario["id"] for scenario in framework["scenarios"]]
    declared_set = set(declared)
    for index, indicator in enumerate(framework["indicators"]):
        for key in sorted(indicator["strengthens"]):
            if key not in declared_set:
                _fail(
                    UNKNOWN_SCENARIO_ID,
                    f"framework.indicators[{index}].strengthens: scenario '{key}' "
                    "is not declared in framework.scenarios",
                )
    if "marks" not in params:
        _fail(INVALID_MARKS_SCHEMA, "marks: required input is missing")
    _validate_marks(params["marks"], declared, "marks")
    resolution_date = date.fromisoformat(framework["resolution_date"])

    if action == ACTION_EVALUATE:
        return _evaluate(params, as_of, resolution_date)
    return _calibrate(params, as_of, resolution_date)


# The manifest data the skill returns: every key of manifest.yaml except
# provenance, whose content hash covers this file. A bundle test keeps the
# two equal.
MANIFEST: Dict[str, Any] = {
    "name": "monitoring/business_diagnostic",
    "version": "0.2.0",
    "description": (
        "Deterministic scenario ledger and calibration, companion to "
        "monitoring/kpi_gate. Evaluates an operator-maintained framework "
        "(scenarios, resolution date, weighted leading indicators) and "
        "the operator's probability marks against dated indicator "
        "observations, returning the model-implied probability of each "
        "scenario under the declared weights, the delta from the marks, "
        "which indicators fired, the next re-mark due date and days to "
        "resolution; once an outcome is resolved, Brier scores per mark "
        "date. An indicator may instead be decided by a declared decimal "
        "rule on a metric, from numeric observations such as those that "
        "finance/period_close returns, and for each declared target "
        "evaluate reports a status and, where that status gives them (null "
        "otherwise), the gap and the required pace to reach it by the "
        "resolution date, with no extrapolated value. Checks every "
        "input that the action reads (evaluate does not read marks_history) "
        "in a fixed order, with two exceptions kept from 0.1.0 that the "
        "instructions state; a closed error registry; and one honest state "
        "(insufficient_data with a reason code). Pure evaluation only: no "
        "network calls, no clock, no side effects; the same input returns "
        "the same output on one platform.\n"
    ),
    "short_description": (
        "Scenario ledger: odds vs operator marks, numeric indicators, "
        "target pace; Brier."
    ),
    "issuer": {
        "name": "Masa",
        "email": "masa88keith@gmail.com",
        "github": "mrmasa88",
        "org": "AO",
    },
    "trust_tier": "L0",
    "origin": "ao_defined",
    "economic_effect": {
        "claim": (
            "Performs the task in deterministic code instead of LLM "
            "generation, reducing LLM token consumption."
        ),
        "baseline_task": (
            "The same task performed by an LLM agent without this skill "
            "(prompt-only)."
        ),
        "metric": "LLM tokens (input + output) per task run.",
        "method": (
            "Run the skill's reference fixtures through (a) the baseline "
            "agent and (b) the same agent calling the skill; publish the "
            "median tokens per run for both and the reduction."
        ),
    },
    "norm_version": "norms-1.0.0",
    "category": "monitoring",
    "parameters": {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": ["evaluate", "calibrate"],
                "description": (
                    "evaluate computes model-implied probabilities from observations; "
                    "calibrate scores the marks against a resolved outcome (Brier).\n"
                ),
            },
            "as_of": {
                "type": "string",
                "description": (
                    "Evaluation date (YYYY-MM-DD) supplied by the host. The skill "
                    "never reads the clock: staleness is computed from this date, "
                    "marks.marked_on and marks.remark_every_days, and days to "
                    "resolution from this date and framework.resolution_date.\n"
                ),
            },
            "framework": {
                "type": "object",
                "description": (
                    "Operator-owned framework (framework schema v1): schema_version, "
                    "framework_id, resolution_date, exhaustive flag, the closed list "
                    "of scenarios (id, label, criterion), and indicators with "
                    "per-scenario strengthens weights. Maintained as versioned data "
                    "by the operator and parsed by the host before the call. An "
                    "indicator may also declare a metric with a decimal rule (>=, <= "
                    "or between), and optional targets give one decimal target value "
                    "per metric.\n"
                ),
            },
            "marks": {
                "type": "object",
                "description": (
                    "Current operator marks (marks schema v1): marked_on, "
                    "remark_every_days (a JSON integer of at least 1, written without "
                    "a fraction or an exponent), and values mapping every declared "
                    "scenario id to a probability in [0.001, 0.999] that sum to 1 "
                    "within 1e-6.\n"
                ),
            },
            "observations": {
                "type": "array",
                "description": (
                    "Optional for both actions (omitted or null: none); calibrate "
                    "checks them and does not use them. Dated indicator "
                    "observations (indicator, observed yes/no, on, optional source). "
                    "At most one entry per indicator; the host de-duplicates. The "
                    "list may also hold numeric observations (metric, value as a "
                    "decimal string or null, as_of, optional source), at most one per "
                    "metric and date.\n"
                ),
                "items": {
                    "type": "object",
                },
            },
            "outcome": {
                "type": ["object", "null"],
                "description": (
                    "Required for calibrate: resolved_on date and the winning "
                    "scenario id. For evaluate it may be null, omitted, or an outcome "
                    "object, which is checked as for calibrate and not scored (brier "
                    "stays null).\n"
                ),
            },
            "marks_history": {
                "type": "array",
                "description": (
                    "Optional for calibrate (omitted or null: none): mark sets of "
                    "any date (same shape as marks) whose Brier scores are returned "
                    "as brier_trend in ascending marked_on order.\n"
                ),
                "items": {
                    "type": "object",
                },
            },
        },
        "required": ["action", "as_of", "framework", "marks"],
        "additionalProperties": False,
    },
    "outputs": {
        "status": {
            "type": "string",
            "description": "completed for an evaluation run; error for a contract violation.",
        },
        "framework_id": {
            "type": "string",
            "description": "The framework_id of the evaluated framework.",
        },
        "as_of": {
            "type": "string",
            "description": "The evaluation date echoed from the input.",
        },
        "scenarios": {
            "type": "array",
            "description": (
                "One entry per declared scenario in declaration order: id, "
                "operator_mark, fired indicator ids, and for evaluate the "
                "model_implied probability and delta (3 decimals, or null under "
                "insufficient_data).\n"
            ),
        },
        "calibration": {
            "type": "object",
            "description": (
                "next_remark_due, days_to_resolution, brier (null for evaluate), "
                "and for calibrate brier_trend (one entry per mark set of "
                "marks_history; null when marks_history is omitted or null).\n"
            ),
        },
        "fired_any": {
            "type": "boolean",
            "description": (
                "True when at least one observed indicator with a declared weight "
                "entered a computed update; false under insufficient_data and for "
                "calibrate."
            ),
        },
        "marks_stale": {
            "type": "boolean",
            "description": "True when as_of is later than next_remark_due.",
        },
        "insufficient": {
            "type": "boolean",
            "description": "True when insufficient_data is non-empty.",
        },
        "insufficient_data": {
            "type": "array",
            "description": (
                "Honest refusals with a reason code from a closed set and a "
                "detail object."
            ),
        },
        "derived_indicators": {
            "type": "array",
            "description": (
                "Present only when the framework declares a rule or a target "
                "(evaluate only): one entry per indicator with a rule, with its "
                "metric, the value and as_of of the metric's latest numeric "
                "observation (both null when it has none), and observed (yes, no, "
                "or null when that value is null or there is no observation).\n"
            ),
        },
        "projections": {
            "type": "array",
            "description": (
                "Present only when the framework declares a rule or a target "
                "(evaluate only): one entry per target, with latest (the latest "
                "numeric observation's value, which may be null, and date; null "
                "when there is none), the gap to the target (null under "
                "not_observed), a status (computed, not_observed or "
                "resolution_date_passed), and the days left, the required "
                "per-day rate, the observed per-day rate and on_pace (all null "
                "unless the status is computed; the last two also null without "
                "a previous non-null value).\n"
            ),
        },
    },
    "requirements": [],
    "constitution": (
        "1. Compute only - no data fetching, no side effects, no "
        "automated re-marking; thresholds and targets are decimal strings "
        "compared exactly, and no extrapolated value is reported.\n2. "
        "Deterministic, offline core - no network and no clock in "
        "execute(); the same input returns the same output on one "
        "platform.\n3. Never overwrite operator marks - model-implied "
        "values are shown next to marks, never in place of them.\n4. "
        "Refuse rather than guess - undeclared scenarios or indicators "
        "are contract errors; a scenario update that cannot be computed "
        "honestly returns insufficient_data with a reason code, and a "
        "derived yes or no or a target figure that cannot be computed is "
        "null.\n5. Label the arithmetic - "
        'model-implied probabilities are "what the declared weights '
        'imply", not forecasts or recommendations; when the update is '
        "computed, each evaluate result gives them as model_implied next to "
        "operator_mark, and the caller presents them so.\n"
    ),
    "presentation": {
        "icon": "gauge",
        "color": "#0f766e",
    },
}


class BusinessDiagnosticSkill(BaseSkill):
    """Deterministic scenario ledger and calibration over operator inputs."""

    @property
    def manifest(self) -> Dict[str, Any]:
        return MANIFEST

    def execute(self, params: Dict[str, Any]) -> Dict[str, Any]:
        try:
            return evaluate_business_diagnostic(params)
        except _ContractError as error:
            return {
                "status": "error",
                "error": {"code": error.code, "detail": error.detail},
            }
