# SPDX-License-Identifier: MIT
"""Bundle tests for finance/risk_band_dca_planner.

Every test is offline, and every price history is synthetic but the price facts of
the research record (fixtures/price_facts.csv). The other fixtures under
fixtures/ exercise the four actions, every error code in its check order, both
plans, the model functions on a test-only constant set, and identical output
across processes, hash seeds and host decimal contexts.

Most rules are tested from case tables: one case per line (a line that starts with
two spaces continues the one before), with the request the case starts from, its
changes as JSON paths and values, and the outcome.
"""

import ast
import copy
import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import date, timedelta
from decimal import ROUND_FLOOR, ROUND_HALF_EVEN, Context, Decimal, getcontext

import jsonschema
import pytest
import yaml

BUNDLE_DIR = os.path.dirname(os.path.abspath(__file__))
FIXTURES_DIR = os.path.join(BUNDLE_DIR, "fixtures")
SCHEMAS_DIR = os.path.join(BUNDLE_DIR, "schemas")
REPOSITORY_ROOT = os.path.abspath(os.path.join(BUNDLE_DIR, *[os.pardir] * 3))
PACKAGE = "skills.finance.risk_band_dca_planner"
REGISTRY_ID = "finance/risk_band_dca_planner"
ISSUER = dict(name="Masa", email="masa88keith@gmail.com", github="mrmasa88", org="AO")
COMMON_ECONOMIC_EFFECT = {
    "claim": "Performs the task in deterministic code instead of LLM generation, "
    "reducing LLM token consumption.",
    "baseline_task": "The same task performed by an LLM agent without this skill "
    "(prompt-only).",
    "metric": "LLM tokens (input + output) per task run.",
    "method": "Run the skill's reference fixtures through (a) the baseline agent and "
    "(b) the same agent calling the skill; publish the median tokens per run for both "
    "and the reduction.",
}
# The error registry in check order, with the reason and path of each error fixture.
ERROR_TABLE = """
INVALID_REQUEST close_not_decimal_string prices[1399].close
UNKNOWN_MODEL model_not_shipped model_id
UNSUPPORTED_ASSET asset_not_in_model asset
MODEL_EXPIRED on_or_after_valid_until as_of
PLAN_PARAMETERS_INVALID unsupported_quote_currency plan.quote_currency
BAND_TABLE_INVALID side_order plan.band_actions[2].side
CAP_INVALID min_order_above_cap plan.buy_caps.min_order
HOLDINGS_INVALID min_holding_above_holdings holdings
LEDGER_INVALID date_after_as_of ledger[0].date
CYCLE_STATE_INVALID selling_without_sale cycle_state.sales_done
PRICE_GAP missing_day prices[1366].date
STALE_PRICE_DATA last_close_too_old prices[2].date
INSUFFICIENT_HISTORY fewer_than_min_history prices
APPROVAL_INCOMPLETE user_amount_on_sell approval.user_amount
APPROVAL_DIGEST_MISMATCH digest_mismatch approval.approved_proposal_digest
"""
ERROR_DETAILS = {
    r[0]: tuple(r[1:]) for r in map(str.split, ERROR_TABLE.strip().split("\n"))
}
ERROR_CODES = tuple(ERROR_DETAILS)
CAVEATS = """MODEL_RECALIBRATION_DUE PRICE_FROM_PREVIOUS_DAY HOLD_BY_BAND SELL_SIGNAL_HIGH_RISK
HOLDINGS_NOT_SUPPLIED BELOW_MINIMUM_ORDER TAX_NOT_ASSESSED""".split()
LABELS = """HISTORICAL_SIMULATION ONE_PRICE_PATH BEFORE_TAX_FEES_SLIPPAGE NOT_A_FORECAST
DEPENDS_ON_USER_PARAMETERS""".split()
MEASURES = set(
    """deposited spent units_bought units_sold units_end proceeds value_end average_cost
    average_sale_price cash_idle worst_drawdown side_counts""".split()
)
LAST_LINE = "This is a proposal. The user decides; nothing is executed."
EXAMPLES = """describe_model propose_band_buy propose_band_sell propose_band_sell_signal
propose_band_hold propose_cycle_sale propose_cycle_buyback confirm_band_override
confirm_cycle_approve backtest_band_monthly backtest_band_schedule backtest_cycle_weekly""".split()
ACTIONS = ["describe_model", "propose", "confirm", "backtest"]
RUNTIME = (
    "skill.py grammar.py models.py plans.py proposal.py backtest.py __init__.py".split()
)
EXPECTED_BUNDLE_FILES = sorted(
    RUNTIME
    + "manifest.yaml instructions.md card.json test_skill.py".split()
    + [f"schemas/{k}_{a}.schema.json" for k in ("request", "output") for a in ACTIONS]
    + ["schemas/output_error.schema.json", "fixtures/card_ui_samples.json"]
    + ["docs/RESEARCH.md", "fixtures/price_facts.csv"]
    + [f"fixtures/{name}_params.json" for name in EXAMPLES]
    + [f"fixtures/expected_{name}.json" for name in EXAMPLES]
    + [f"fixtures/error_{code.lower()}.json" for code in ERROR_CODES]
)
# The worked constants of the published method (calibrated on 2026-11-03, rounded to
# six places). Test-only: the skill never uses them.
WORKED_CONSTANTS = json.loads(
    """{"c0": "-60.641594", "c1": "11.608767", "c2": "-0.384381", "t_1": 1796, "r_1": "2.220953",
    "t_n": 6066, "r_n": "0.410520", "lower_bound": {"form": "power", "a": "0.407551", "b": "-0.090831"}}"""
)
# The shipped model's parameters as describe_model publishes them.
SHIPPED_ASSET = json.loads(
    """{"c0": "-60.497151880", "c1": "11.570034871", "c2": "-0.381810969", "t_1": 1796,
    "r_1": "2.230468588", "t_n": 6066, "r_n": "0.408470739",
    "lower_bound": {"form": "power", "a": "0.387185063", "b": "-0.088418109"},
    "lo": "-0.412149272", "hi": "2.598117608", "valid_until": "2028-03-28", "confidence": "high",
    "min_history_days": 1400, "quantity_decimals": 8,
    "counted_tops": [{"date": "2013-12-04", "confirmed_on": "2013-12-18"},
      {"date": "2017-12-20", "confirmed_on": "2018-02-07"}, {"date": "2021-10-20", "confirmed_on": "2022-05-11"},
      {"date": "2025-08-13", "confirmed_on": "2026-06-10"}],
    "counted_bottoms": [{"date": "2015-01-14", "confirmed_on": "2018-02-07"},
      {"date": "2019-02-06", "confirmed_on": "2022-05-11"}, {"date": "2022-11-09", "confirmed_on": "2026-06-10"}],
    "halvings": ["2012-11-28", "2016-07-09", "2020-05-11", "2024-04-20"], "next_halving_estimate": "2028-04-15"}"""
)
# The cutoff and the end of validity of each entry of the walk-forward schedule.
SCHEDULE_DATES = """2018-06-30 2031-02-17 2022-05-11 2026-04-10 2026-04-10 2028-10-13
2026-06-10 2027-10-30""".split()
SCHEDULE_DATES = list(zip(SCHEDULE_DATES[::2], SCHEDULE_DATES[1::2]))
BANDS = json.loads(
    """[{"from": "0.00", "to": "0.30", "side": "buy", "multiplier": "2.0"},
    {"from": "0.30", "to": "0.50", "side": "buy", "multiplier": "1.0"}, {"from": "0.50", "to": "0.70", "side": "hold"},
    {"from": "0.70", "to": "0.85", "side": "sell", "fraction": "0.05"},
    {"from": "0.85", "to": "1.00", "side": "sell", "fraction": "0.10"}]"""
)
TAKE_PROFIT = dict(
    sell_threshold="0.85", buy_threshold="0.15", fraction="0.50", parts=10
)
TAKE_PROFIT.update(min_days_between_sales=28, deadline_weeks_before_halving=26)
# Closes whose risk value clips to 1 and to 0 on every date the tests use, and closes
# whose risk value is 0.5000 on a given date under the shipped constants.
HIGH, LOW = "9000000.00", "1000.00"
MID = {"2027-06-16": "103776.15", "2027-10-16": "110326.08"}
ZERO_DIGEST, MARKER, DROP = "0" * 64, "ZQXMARKER", "<drop>"
TC = Context(prec=50, rounding=ROUND_HALF_EVEN)
IDLE = dict(phase="idle", reference_holding=None, sales_done=0, last_sale_date=None)
IDLE.update(buyback_total="0", buyback_waiting="0", buybacks_done=0)
BACK = dict(phase="buying_back", sales_done=10, buyback_total="4500000")
BACK.update(buyback_waiting="4500000")
DONE = dict(BACK, phase="done", buyback_waiting="0", buybacks_done=10)
LIMIT = "999999999759999"


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------

_TEXT, _VALIDATORS = {}, {}


def _load(folder, name):
    key = os.path.join(folder, name)
    if key not in _TEXT:
        with open(key, "r", encoding="utf-8") as handle:
            _TEXT[key] = handle.read()
    return json.loads(_TEXT[key])


def _fixture(name):
    return _load(FIXTURES_DIR, name)


PARAMS_FIXTURES = sorted(n for n in os.listdir(FIXTURES_DIR) if "_params" in n)
ERROR_FIXTURES = sorted(n for n in os.listdir(FIXTURES_DIR) if n.startswith("error_"))


def _validator(name):
    if name not in _VALIDATORS:
        schema, checker = _load(SCHEMAS_DIR, name), jsonschema.FormatChecker()
        _VALIDATORS[name] = jsonschema.Draft202012Validator(
            schema, format_checker=checker
        )
    return _VALIDATORS[name]


def _canonical(value):
    options = dict(sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return json.dumps(value, allow_nan=False, **options)


@pytest.fixture(scope="module")
def skill():
    from . import skill as module

    return module.RiskBandDcaPlannerSkill()


@pytest.fixture(scope="module")
def models():
    from . import models as module

    return module


def _run(skill, params):
    """Run execute() on a copy of params and check the result against its schema."""
    result = skill.execute(copy.deepcopy(params))
    action = params.get("action") if isinstance(params, dict) else None
    name = "error" if result.get("status") == "error" else action
    _validator(f"output_{name}.schema.json").validate(result)
    return result


def _err(result, code, reason, path=None):
    detail = {"reason": reason} if path is None else {"reason": reason, "path": path}
    assert result == {"status": "error", "error": {"code": code, "detail": detail}}


ALIASES = [("tp.", "plan.take_profit."), ("cs.", "cycle_state."), ("ap.", "approval.")]
ALIASES += [("caps.", "plan.buy_caps."), ("rules.", "plan.sell_rules.")]
ALIASES += [("bands", "plan.band_actions")]


def _path(text):
    for short, full in ALIASES:
        if text.startswith(short):
            return full + text[len(short) :]
    return text


def _steps(path):
    parts = [p for p in re.split(r"[.\[\]]+", _path(path)) if p]
    return [int(p) if re.fullmatch("-?[0-9]+", p) else p for p in parts]


def _put(request, *pairs):
    """Set (or, with DROP, delete) the value at each JSON path of the pairs."""
    for path, value in zip(pairs[::2], pairs[1::2]):
        *head, last = _steps(path)
        target = request
        for step in head:
            target = target[step]
        if value == DROP:
            del target[last]
        else:
            target[last] = value
    return request


def _get(value, path):
    for step in _steps(path):
        value = value[step]
    return value


def _history(end, last, count=1400):
    """count consecutive daily closes ending on end, the last one being last."""
    first, rows = end - timedelta(days=count - 1), []
    for j in range(count - 1):
        close = f"{40000 + j * 61 % 30000}.{j * 7 % 100:02d}"
        rows.append({"date": (first + timedelta(days=j)).isoformat(), "close": close})
    return rows + [{"date": end.isoformat(), "close": last}]


def _band(close=None, **top):
    """The buy-band request, with its last close and top-level fields changed."""
    request = _fixture("propose_band_buy_params.json")
    if close is not None:
        request["prices"][-1]["close"] = close
    request.update(top)
    return request


def _cycle(close=None, **state):
    """The take-profit sale request, with its last close and state changed."""
    request = _fixture("propose_cycle_sale_params.json")
    if close is not None:
        request["prices"][-1]["close"] = close
    request["cycle_state"].update(state)
    return request


def _on(request, day, close=None):
    """The request moved to the run date day, with a history ending on it."""
    last = request["prices"][-1]["close"] if close is None else close
    request["as_of"], request["prices"] = day, _history(date.fromisoformat(day), last)
    return request


def _confirm(request, digest=ZERO_DIGEST, **approval):
    request = dict(copy.deepcopy(request), action="confirm")
    request["approval"] = dict(decision="approve", approval_ref="u-1")
    request["approval"].update(approved_proposal_digest=digest, **approval)
    return request


def _approve(skill, request, **approval):
    digest = _run(skill, request)["proposal_digest"]
    return _run(skill, _confirm(request, digest, **approval))


def _decisions(request):
    """The decision dates of a backtest with their closes, as the runtime takes them."""
    from . import backtest, grammar

    req = grammar.validate(request)
    span = (req["prices"], req["start"], req["end"])
    return backtest.decision_rows(*span, request["plan"]["cadence"])


def _weeks(first, closes, step=7):
    day = date.fromisoformat(first)
    return [
        {"date": (day + timedelta(days=step * i)).isoformat(), "close": close}
        for i, close in enumerate(closes)
    ]


def _backtest(plan, prices, start=None, end=None, **top):
    request = dict(action="backtest", asset="BTC", prices=prices, plan=plan)
    start, end = start or prices[0]["date"], end or prices[-1]["date"]
    return dict(request, start=start, end=end, **top)


def _usd(bands=None, **changes):
    plan = dict(quote_currency="USD", base_amount="100", cadence="weekly")
    plan["band_actions"] = copy.deepcopy(BANDS if bands is None else bands)
    return dict(plan, **changes)


def _usd_cycle(**take_profit):
    plan = dict(type="cycle_take_profit", quote_currency="USD", base_amount="100")
    return dict(plan, cadence="weekly", take_profit=dict(TAKE_PROFIT, **take_profit))


def _without_holdings():
    request = _band("130000.00")
    del request["holdings"]
    return request


BUILDERS = {
    "band": _band,
    "sell": lambda: _band("130000.00"),
    "hold": lambda: _band("100000.00"),
    "signal": _without_holdings,
    "cycle": _cycle,
    "idle": lambda: _cycle(**IDLE),
    "back": lambda: _cycle(**BACK),
    "done": lambda: _cycle(**DONE),
    "confirm": lambda: _confirm(_band()),
    "csell": lambda: _confirm(_band("130000.00")),
    "chold": lambda: _confirm(_band("100000.00")),
    "ccycle": lambda: _confirm(_cycle()),
    "backtest": lambda: _fixture("backtest_band_monthly_params.json"),
    "bt": lambda: _backtest(_usd(), _weeks("2026-01-07", [LOW] * 4)),
    "describe": lambda: {"action": "describe_model"},
}


def _sides(*sides):
    edges = ["0", "0.2", "0.4", "0.6", "0.8"][: len(sides)] + ["1"]
    extra = {"buy": {"multiplier": "1"}, "sell": {"fraction": "0.1"}}
    return [
        dict({"from": low, "to": high, "side": side}, **extra.get(side, {}))
        for low, high, side in zip(edges, edges[1:], sides)
    ]


def _make(builder, changes):
    """A request from a case: its builder, then its changes in order."""
    request = BUILDERS[builder]()
    for path, value in changes.items():
        if path == "@on":
            _on(request, *value)
        elif path == "@sides":
            request["plan"]["band_actions"] = _sides(*value)
        elif path == "@bands":
            edges = ["0"] + [f"0.{k:02d}" for k in range(1, value)] + ["1"]
            table = [
                dict(BANDS[0], **{"from": a, "to": b}) for a, b in zip(edges, edges[1:])
            ]
            request["plan"]["band_actions"] = table
        elif path == "@step":
            request["prices"] = _weeks("2026-01-07", [LOW] * 4, value)
        else:
            _put(request, path, value)
    return request


def _table(text, outcome_is_json):
    """A case table; a line that starts with two spaces continues the one before."""
    lines, cases = [], {}
    for line in text.strip().split("\n"):
        if line.startswith("  "):
            lines[-1] += " " + line.strip()
        else:
            lines.append(line)
    for line in lines:
        name, builder, changes, outcome = line.split(" | ")
        outcome = json.loads(outcome) if outcome_is_json else outcome.split()
        cases[name] = (builder, json.loads(changes), outcome)
    return cases


def _outcome(skill, case):
    """Run a case whose outcome is completed, or the code, the reason and the path."""
    builder, changes, outcome = case
    result = _run(skill, _make(builder, changes))
    if outcome == ["completed"]:
        assert result["status"] == "completed", result
    else:
        code, reason, *path = outcome
        _err(result, code, reason, _path(path[0]) if path else None)


def _check(result, expected):
    """Expected values by JSON path; a key !k means that k is absent, #k its length."""
    for key, value in expected.items():
        if key.startswith("!"):
            assert key[1:] not in result, key
        elif key.startswith("#"):
            assert len(_get(result, key[1:])) == value, key
        else:
            assert _get(result, key) == value, (key, _get(result, key))


def _floor(value, places):
    return value.quantize(Decimal(1).scaleb(-places), ROUND_FLOOR, TC)


def _even(value, places):
    return value.quantize(Decimal(1).scaleb(-places), ROUND_HALF_EVEN, TC)


def _d(text):
    return TC.create_decimal(text)


def _f(value):
    return format(value, "f")


def _lines(result, plan):
    """Every explanation line of a proposal, built again from its figures."""
    lines, currency = [_head(result)], plan["quote_currency"]
    if result["side"] == "buy":
        lines.append(f"Proposed buy: {result['proposed_amount']} {currency}.")
    elif result["side"] == "sell":
        quantity = result["proposed_sell_quantity"]
        signal = "Sell signal only: holdings not supplied."
        lines.append(f"Proposed sale: {quantity} BTC." if quantity else signal)
    cuts = result.get("buy_caps_applied", []) + result.get("sell_rules_applied", [])
    lines += [f"Cut by {code}." for code in cuts]
    step = result["round"]["progress"] if "round" in result else ""
    if step.startswith("sale"):
        paused = f"the base buy of {result['base_amount_paused']} {currency} is paused"
        lines.append(f"Take-profit {step}; {paused} for the buy-back.")
    elif step.startswith("buy-back"):
        step = "B" + step[1:].replace("(deadline)", "under the deadline rule")
        lines.append(f"{step}: {result['buyback_amount']} {currency}.")
    return lines + [LAST_LINE]


# The keys of every proposal, and those that a plan and a side add.
RESULT_KEYS = {
    "status",
    "asset",
    "model_id",
    "model_confidence",
    "model_valid_until",
    "as_of",
    "price_date",
    "price",
    "risk_score",
    "plan_type",
    "side",
    "risk_ladder",
    "reference_values",
    "explanation",
    "caveats",
    "proposal_digest",
    "approval_state",
}
SIDE_KEYS = {
    ("band_table", "buy"): {
        "band",
        "multiplier",
        "base_amount",
        "proposed_amount",
        "buy_caps_applied",
    },
    ("band_table", "sell"): {
        "band",
        "sell_fraction",
        "holdings",
        "proposed_sell_quantity",
        "sell_rules_applied",
    },
    ("band_table", "hold"): {"band"},
    ("cycle_take_profit", "sell"): {
        "round",
        "next_cycle_state",
        "proposed_sell_quantity",
        "base_amount_paused",
    },
    ("cycle_take_profit", "buy"): {
        "round",
        "next_cycle_state",
        "proposed_amount",
        "base_amount",
        "buyback_amount",
    },
}


def _head(result):
    """The first explanation line of a proposal."""
    head = f"Risk {result['risk_score']} on {result['price_date']}"
    if "round" in result:
        return head + f": cycle take-profit plan, phase {result['round']['phase']}."
    tail = {"buy": f", multiplier {result.get('multiplier')}.", "hold": "."}
    tail["sell"] = f", fraction {result.get('sell_fraction')}."
    return (
        head
        + f" falls in band {result['band']}: {result['side']}{tail[result['side']]}"
    )


# --------------------------------------------------------------------------
# Bundle, manifest and card
# --------------------------------------------------------------------------


@pytest.fixture(scope="module")
def manifest():
    with open(os.path.join(BUNDLE_DIR, "manifest.yaml"), "r", encoding="utf-8") as h:
        return yaml.safe_load(h)


def test_bundle_holds_exactly_the_planned_files():
    found = []
    for folder, dirs, files in os.walk(BUNDLE_DIR):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        found += [os.path.relpath(os.path.join(folder, n), BUNDLE_DIR) for n in files]
    found = sorted(name.replace(os.sep, "/") for name in found)
    assert found == EXPECTED_BUNDLE_FILES


def test_manifest_declares_the_profile_fields(manifest):
    assert manifest["name"] == REGISTRY_ID and manifest["version"] == "0.1.0"
    assert manifest["category"] == "finance" and manifest["origin"] == "ao_defined"
    assert manifest["trust_tier"] == "L0" and manifest["norm_version"] == "norms-1.0.0"
    assert not {"serves_dwa", "env_vars", "requirements"} & set(manifest)
    assert manifest["issuer"] == ISSUER
    assert manifest["economic_effect"] == COMMON_ECONOMIC_EFFECT
    provenance = manifest["provenance"]
    assert set(provenance) == {"anchor", "content_sha256", "authored_on"}
    assert provenance["anchor"] == "repository"
    assert re.fullmatch("[0-9a-f]{64}", provenance["content_sha256"], re.ASCII)
    assert re.fullmatch("[0-9]{4}-[0-9]{2}-[0-9]{2}", provenance["authored_on"])
    lines = [line for line in manifest["constitution"].split("\n") if line]
    assert 2 <= len(lines) <= 5
    for number, line in enumerate(lines, start=1):
        assert line.startswith(f"{number}. ")
    text = manifest["short_description"]
    assert text.endswith(".") and not re.search(r"[.!?] ", text[:-1])


def test_in_code_manifest_and_parameter_schema(skill, manifest):
    from . import skill as module

    keys = ("name", "version", "parameters")
    assert module.MANIFEST == {key: manifest[key] for key in keys}
    assert skill.manifest == module.MANIFEST
    schema = manifest["parameters"]
    assert schema["type"] == "object" and schema["required"] == ["action"]
    assert schema["additionalProperties"] is False
    for name, spec in schema["properties"].items():
        allowed = {"type", "description"} | ({"enum"} if name == "action" else set())
        assert set(spec) == allowed and isinstance(spec["type"], str), name
    assert schema["properties"]["action"]["enum"] == ACTIONS
    assert len(PARAMS_FIXTURES) == 12
    for name in PARAMS_FIXTURES:
        assert skill.validate_params(_fixture(name)) is True


PARTS_TEXT = (
    "The maximum number of sales in a new round and the divisor used to size each sale "
    "and a buy-back by signal. Sales can end early. A deadline buy-back uses the number "
    "of periods left, so the number of buy-backs can differ from parts. Supply a JSON "
    "integer written without a fraction or an exponent. The integer type of this schema "
    "also accepts a number such as 10.0, which the skill rejects."
)


def _integer_descriptions(schema, found):
    if isinstance(schema, dict):
        if schema.get("type") == "integer" and "description" in schema:
            found.append(schema["description"])
        schema = list(schema.values())
    for value in schema if isinstance(schema, list) else []:
        _integer_descriptions(value, found)
    return found


def test_integer_fields_are_described_as_json_integers_without_fraction_or_exponent(
    manifest,
):
    words, found = "a JSON integer written without a fraction or an exponent", []
    tail = "; the integer type of this schema also accepts a number such as 10.0, which the skill rejects."
    for action in ACTIONS:
        _integer_descriptions(
            _load(SCHEMAS_DIR, f"request_{action}.schema.json"), found
        )
    assert len(found) == 15 and len(set(found)) == 6
    assert found.count(PARTS_TEXT) == 3
    for text in set(found) - {PARTS_TEXT}:
        assert re.fullmatch(r"The [a-z -]+, " + re.escape(words + tail), text, re.ASCII)
    for name in ("plan", "cycle_state"):
        text = manifest["parameters"]["properties"][name]["description"]
        assert f" are each {words}. " in text
    text = "backtest: the number of decision dates, " + words + "."
    assert manifest["outputs"]["periods"]["description"] == text


CONFIDENCE_TEXT = (
    "For BTC, high is a fixed label of this model. It is independent of the request. It "
    "gives no probability of profit, prediction of performance or assurance about a buy "
    "or sale."
)
APPROVAL_TEXT = (
    "send the same proposal request with `action` set to `confirm` and add `approval`. It "
    "requires `decision` (`approve` or `reject`), `approval_ref` and "
    "`approved_proposal_digest`. On `approve`, `user_amount` is optional for a buy and "
    "`user_quantity` is optional for a sale. A hold or a rejection takes neither figure. "
    "Never send a figure for the other side."
)
COUNTER_TEXT = (
    'In a progress or explanation line that says "k of n", n is the plan\'s `parts` '
    "setting. For a buy-back, k counts positive buy-backs including the current one, or "
    "names the next one while waiting. It can exceed n for a supplied state. The text does "
    "not predict how many transactions will occur."
)
THRESHOLD_TEXT = (
    '"Sell at" and "buy back at" name simulated risk thresholds. A sale requires a score '
    "at or above the first threshold and the round's other conditions. A buy-back by "
    "signal requires a score at or below the second. The deadline rule takes precedence at "
    "any score. These are example settings chosen for the historical comparison."
)


def test_statements_that_stand_in_several_places_are_the_same():
    text = _bundle_bytes("instructions.md").decode("utf-8")
    for statement in (CONFIDENCE_TEXT, APPROVAL_TEXT, COUNTER_TEXT):
        assert text.count(statement) == 1
    record = _bundle_bytes("docs", "RESEARCH.md").decode("utf-8")
    blocks = record.split(THRESHOLD_TEXT)
    assert len(blocks) == 3
    assert all(block.startswith("\n\n| Setting |") for block in blocks[1:])
    schema = _load(SCHEMAS_DIR, "output_propose.schema.json")
    shapes = [shape["properties"]["model_confidence"] for shape in schema["oneOf"]]
    assert shapes == [{"enum": ["high"], "description": CONFIDENCE_TEXT}] * 2
    schema = _load(SCHEMAS_DIR, "output_describe_model.schema.json")
    model = schema["properties"]["assets"]["properties"]["BTC"]["properties"]
    assert model["confidence"] == {"type": "string", "description": CONFIDENCE_TEXT}


def test_the_confidence_label_does_not_depend_on_the_request(skill):
    requests = _propose_fixtures() + [_band(HIGH), _band(LOW), _cycle(HIGH, **IDLE)]
    for request in requests:
        assert _run(skill, request)["model_confidence"] == "high"
    described = _run(skill, {"action": "describe_model"})
    assert described["assets"]["BTC"]["confidence"] == "high"


def test_card_matches_the_manifest_and_its_sample_the_output_of_its_fixture(
    skill, manifest
):
    from skill_assay.core.loader import SkillLoader

    card = _load(BUNDLE_DIR, "card.json")
    assert card["issuer"] == manifest["issuer"] and card["ui_schema"]["type"] == "card"
    assert card["description"] == manifest["short_description"]
    assert all(card[k] == manifest["presentation"][k] for k in ("icon", "color"))
    assert card["ui_schema"]["fields"] == [
        {"key": "risk_score", "label": "Risk value"},
        {"key": "price_date", "label": "Close date"},
        {"key": "band", "label": "Band"},
        {"key": "side", "label": "Side"},
        {"key": "proposed_amount", "label": "Proposed buy"},
        {"key": "approval_state", "label": "Approval"},
    ]
    sample = _fixture("card_ui_samples.json")
    assert sample == _run(skill, _fixture("propose_band_buy_params.json"))
    for field in card["ui_schema"]["fields"]:
        _get(sample, field["key"])
    bundle = SkillLoader.load_skill(REGISTRY_ID)
    result = bundle["class"]().execute(_fixture("describe_model_params.json"))
    assert result["status"] == "completed"


# --------------------------------------------------------------------------
# The published examples
# --------------------------------------------------------------------------


EXAMPLE_SCENARIOS = _table(
    """
buy_band | band | {} | {"status": "completed", "asset": "BTC", "model_id": "log_trend_v1", "model_confidence": "high",
  "model_valid_until": "2028-03-28", "as_of": "2026-11-03", "price_date": "2026-11-03", "price": "76500.00",
  "plan_type": "band_table", "band": "0.00-0.30", "side": "buy", "multiplier": "2.0", "base_amount": "30000",
  "proposed_amount": "60000", "buy_caps_applied": [], "caveats": [], "approval_state": "awaiting_user_approval",
  "explanation[1]": "Proposed buy: 60000 JPY.", "#explanation": 3, "risk_ladder[0].risk": "0.30",
  "risk_ladder[1].risk": "0.50", "risk_ladder[2].risk": "0.70", "risk_ladder[3].risk": "0.85", "#risk_ladder": 4,
  "reference_values.label": "Reference value. Not used for the risk value or for any buy or sale."}
sell_band | sell | {} | {"band": "0.85-1.00", "side": "sell", "sell_fraction": "0.10", "holdings": "0.50000000",
  "proposed_sell_quantity": "0.05000000", "sell_rules_applied": [], "caveats": ["SELL_SIGNAL_HIGH_RISK",
  "TAX_NOT_ASSESSED"], "explanation[1]": "Proposed sale: 0.05000000 BTC.", "#explanation": 3, "!proposed_amount": 0}
sell_signal_only | signal | {} | {"holdings": null, "proposed_sell_quantity": null, "sell_rules_applied": [],
  "caveats": ["SELL_SIGNAL_HIGH_RISK", "HOLDINGS_NOT_SUPPLIED", "TAX_NOT_ASSESSED"],
  "explanation[1]": "Sell signal only: holdings not supplied.", "#explanation": 3}
cycle_sale_three_of_ten | cycle | {} | {"plan_type": "cycle_take_profit", "side": "sell", "round": {"phase": "selling",
  "progress": "sale 3 of 10", "rules_applied": ["MIN_DAYS_BETWEEN_SALES_MET", "BASE_BUY_PAUSED"],
  "host_adds_sale_proceeds": true}, "proposed_sell_quantity": "0.03000000", "base_amount_paused": "30000",
  "next_cycle_state": {"round_epoch": 4, "phase": "selling", "reference_holding": "0.60000000", "sales_done": 3,
  "last_sale_date": "2027-06-16", "buyback_total": "1980000", "buyback_waiting": "1980000", "buybacks_done": 0},
  "risk_ladder[0].risk": "0.15", "risk_ladder[1].risk": "0.85", "#risk_ladder": 2,
  "caveats": ["SELL_SIGNAL_HIGH_RISK", "TAX_NOT_ASSESSED"], "explanation[1]": "Proposed sale: 0.03000000 BTC.",
  "explanation[2]": "Take-profit sale 3 of 10; the base buy of 30000 JPY is paused for the buy-back.",
  "#explanation": 4, "!band": 0, "!proposed_amount": 0, "!buyback_amount": 0}
""",
    True,
)


@pytest.mark.parametrize("name", sorted(EXAMPLE_SCENARIOS))
def test_valid_example_proposes_its_published_figures(skill, name):
    builder, changes, expected = EXAMPLE_SCENARIOS[name]
    result = _run(skill, _make(builder, changes))
    _check(result, expected)
    fixture = {
        "band": "expected_propose_band_buy.json",
        "sell": "expected_propose_band_sell.json",
        "signal": "expected_propose_band_sell_signal.json",
        "cycle": "expected_propose_cycle_sale.json",
    }[builder]
    assert result == _fixture(fixture)
    assert re.fullmatch("[0-9a-f]{64}", result["proposal_digest"])


def _risk(models, constants, close, day):
    day = date.fromisoformat(day)
    return _f(models.risk_score(constants, models.dec(close), day))


def _ladder(models, constants, edges, day):
    day = date.fromisoformat(day)
    return [
        _f(models.ladder_price(constants, models.dec(e), day)) for e in edges.split()
    ]


def test_worked_constants_reproduce_the_published_figures(models):
    assert _risk(models, WORKED_CONSTANTS, "76500.00", "2026-11-03") == "0.2922"
    ladder = _ladder(models, WORKED_CONSTANTS, "0.30 0.50 0.70 0.85", "2026-11-03")
    assert ladder == "77035.48 92191.24 110328.71 126237.30".split()
    assert _risk(models, WORKED_CONSTANTS, "130000.00", "2026-11-03") == "0.8827"
    assert _risk(models, WORKED_CONSTANTS, "150000.00", "2027-06-16") == "0.9608"
    ladder = _ladder(models, WORKED_CONSTANTS, "0.15 0.85", "2027-06-16")
    assert ladder == ["78380.33", "137267.51"]
    upper, lower = models.bounds(WORKED_CONSTANTS, date(2026, 11, 3))
    assert (_f(_even(upper, 4)), _f(_even(lower, 4))) == ("0.2210", "-0.6770")
    assert _risk(models, WORKED_CONSTANTS, "76684", "2026-11-03") == "0.2949"
    assert models.valid_until(WORKED_CONSTANTS) == date(2028, 4, 8)


def test_confirm_with_a_smaller_user_quantity_is_an_override(skill):
    request = _band("130000.00")
    digest = _run(skill, request)["proposal_digest"]
    approval = dict(approval_ref="u-2026-11-03", user_quantity="0.03000000")
    record = _run(skill, _confirm(request, digest, **approval))
    assert record == {
        "status": "completed",
        "approval_state": "approved_for_manual_execution",
        "side": "sell",
        "approval_ref": "u-2026-11-03",
        "proposal_digest": digest,
        "proposed_sell_quantity": "0.05000000",
        "user_quantity": "0.03000000",
        "user_override": True,
    }


def test_cycle_example_deadline_window_opens_on_2027_10_16(skill, models):
    assert models.next_halving(4) - timedelta(days=7 * 26) == date(2027, 10, 16)
    before = _run(skill, _on(_cycle(**IDLE), "2027-10-15", HIGH))
    inside = _run(skill, _on(_cycle(**IDLE), "2027-10-16", HIGH))
    assert before["round"]["rules_applied"] == ["SELL_PHASE_STARTED", "BASE_BUY_PAUSED"]
    assert inside["round"]["rules_applied"] == [] and inside["side"] == "buy"
    spaced = _run(skill, _cycle(last_sale_date="2027-05-20"))
    assert spaced["round"]["rules_applied"] == ["MIN_DAYS_BETWEEN_SALES_NOT_MET"]
    for weeks, codes in ((2, []), (3, ["BUYBACK_DEADLINE"])):
        request = _on(_cycle(**BACK), "2028-03-27", "120000.00")
        request["plan"]["take_profit"].update(deadline_weeks_before_halving=weeks)
        assert _run(skill, request)["round"]["rules_applied"] == codes
    from . import plans

    end = date.fromisoformat(models.MODELS["log_trend_v1"]["valid_until"])
    halving = models.next_halving(4)
    assert halving - end == timedelta(days=18)
    opened = {}
    for weeks in (0, 1, 2, 3):
        days = [halving - timedelta(days=k) for k in range(-3, 30)]
        inside = [day for day in days if plans._in_window(day, 4, weeks)]
        opened[weeks] = min(inside).isoformat() if inside else None
    assert opened == {0: None, 1: "2028-04-08", 2: "2028-04-01", 3: "2028-03-25"}


def test_deadline_buybacks_can_outnumber_the_parts(skill):
    state = dict(BACK, sales_done=1, buyback_total="260000", buyback_waiting="260000")
    request = _cycle(**state)
    request["plan"]["take_profit"].update(parts=1, deadline_weeks_before_halving=26)
    for day, left in (("2027-10-16", "250000"), ("2027-10-23", "240000")):
        result = _run(skill, _on(request, day, MID["2027-10-16"]))
        assert result["buyback_amount"] == "10000"
        assert result["round"]["progress"] == "buy-back (deadline)"
        assert result["next_cycle_state"]["buyback_waiting"] == left
        request["cycle_state"] = result["next_cycle_state"]
    assert request["cycle_state"]["buybacks_done"] == 2


def test_describe_model_returns_the_published_parameters(skill):
    result = _run(skill, _fixture("describe_model_params.json"))
    keys = """status model_id method assets band_table_bounds plan_bounds staleness_days
    risk_score_decimals research_record"""
    assert set(result) == set(keys.split()) and result["model_id"] == "log_trend_v1"
    assert result["status"] == "completed" and result["assets"] == {
        "BTC": SHIPPED_ASSET
    }
    bounds = dict(bands_min=2, bands_max=10, edge_decimals=4, multiplier_max="5")
    assert result["band_table_bounds"] == dict(bounds, sell_fraction_max="0.50")
    take_profit = dict(edge_decimals=4, fraction_max="1", parts_min=1, parts_max=52)
    take_profit.update(min_days_between_sales_max=365)
    take_profit.update(deadline_weeks_before_halving_max=104)
    assert result["plan_bounds"] == {"take_profit": take_profit}
    assert result["staleness_days"] == 1 and result["risk_score_decimals"] == 4
    assert result["method"] == _fixture("expected_describe_model.json")["method"]
    assert "walk_forward" not in json.dumps(result)
    record = result["research_record"]
    assert set(record) == {"path", "sha256"} and record["path"] == "docs/RESEARCH.md"
    assert re.fullmatch(r"[0-9a-f]{64}", record["sha256"], re.ASCII)
    assert record["sha256"] != ZERO_DIGEST
    named = _run(skill, {"action": "describe_model", "model_id": "log_trend_v1"})
    assert named == result


def test_monthly_backtest_example_has_one_period_per_month(skill):
    result = _run(skill, _fixture("backtest_band_monthly_params.json"))
    assert result["periods"] == 100 and result["labels"] == LABELS
    keys = (
        "status",
        "asset",
        "model_id",
        "model_schedule",
        "plan_type",
        "start",
        "end",
    )
    assert [result[k] for k in keys] == [
        "completed",
        "BTC",
        "log_trend_v1",
        None,
        "band_table",
        "2018-07-01",
        "2026-10-28",
    ]
    request = _fixture("backtest_band_monthly_params.json")
    days = [row["date"] for row in request["prices"]]
    lasts = {day[:7]: day for day in days if "2018-07-01" <= day <= "2026-10-28"}
    assert [str(day) for day, _ in _decisions(request)] == list(lasts.values())
    plan, plain = result["plan"], result["plain_dca"]
    assert set(plain) == MEASURES and set(plan) == MEASURES | {
        "band_counts",
        "cash_limited",
    }
    bands = [row["band"] for row in plan["band_counts"]]
    assert bands == "0.00-0.30 0.30-0.50 0.50-0.70 0.70-0.85 0.85-1.00".split()
    assert sum(row["count"] for row in plan["band_counts"]) == 100
    assert sum(plan["side_counts"].values()) == 100
    assert plain["side_counts"] == {"buy": 100, "hold": 0, "sell": 0}
    assert plan["deposited"] == plain["deposited"] == plain["spent"] == "10000.00"
    for name in ("backtest_band_schedule", "backtest_cycle_weekly"):
        assert _run(skill, _fixture(f"{name}_params.json"))["labels"] == LABELS


def _invalid_examples():
    """The seven invalid examples, built from the valid requests."""
    gap = _band()
    del gap["prices"][1366]
    sides = _band()
    sides["plan"]["band_actions"][1] = {"from": "0.30", "to": "0.50", "side": "hold"}
    sides["plan"]["band_actions"][2] = dict(BANDS[2], side="buy", multiplier="1.0")
    confirm = _confirm(_band("130000.00"), "ab" * 32, approval_ref="u-2026-11-03")
    confirm["approval"]["user_quantity"] = "0.03000000"
    return {
        "UNSUPPORTED_ASSET": _band(asset="ETH"),
        "MODEL_EXPIRED": _on(_band(), "2028-03-28"),
        "BAND_TABLE_INVALID": sides,
        "PRICE_GAP": gap,
        "INVALID_REQUEST": _put(_band(), "prices[1399].close", 76500),
        "APPROVAL_DIGEST_MISMATCH": confirm,
        "CYCLE_STATE_INVALID": _cycle(sales_done=0),
    }


@pytest.mark.parametrize("code", sorted(_invalid_examples()))
def test_invalid_example_returns_its_code_reason_and_path(skill, code):
    request = _invalid_examples()[code]
    _err(_run(skill, request), code, *ERROR_DETAILS[code])
    assert _fixture(f"error_{code.lower()}.json")["request"] == request
    if code == "APPROVAL_DIGEST_MISMATCH":
        other = _run(skill, _band())["proposal_digest"]
        request["approval"]["approved_proposal_digest"] = other
        _err(_run(skill, request), code, *ERROR_DETAILS[code])
    if code == "MODEL_EXPIRED":
        described = _run(skill, {"action": "describe_model"})
        assert described["assets"]["BTC"]["valid_until"] == "2028-03-28"


# --------------------------------------------------------------------------
# The error registry and the check order
# --------------------------------------------------------------------------


@pytest.mark.parametrize("code", ERROR_CODES)
def test_every_error_code_has_a_fixture_and_its_reason(skill, code):
    fixture = _fixture(f"error_{code.lower()}.json")
    detail = dict(zip(("reason", "path"), ERROR_DETAILS[code]))
    assert fixture["expected"] == {
        "status": "error",
        "error": {"code": code, "detail": detail},
    }
    assert _run(skill, fixture["request"]) == fixture["expected"]


def _stale(request):
    day = date.fromisoformat(request["as_of"]) + timedelta(days=2)
    request["as_of"] = day.isoformat()
    return request


# One violation of each row, on the confirm request of the buy band (row 10: of the
# take-profit sale). The base approval carries a digest that matches no proposal.
VIOLATIONS = {
    1: lambda r: _put(r, "prices[-1].close", 76500),
    2: lambda r: _put(r, "model_id", "log_trend_v2"),
    3: lambda r: _put(r, "asset", "ETH"),
    4: lambda r: _on(r, "2028-03-28"),
    5: lambda r: _put(r, "plan.quote_currency", "XYZ"),
    6: lambda r: _put(r, "bands[0].from", "0.10"),
    7: lambda r: _put(r, "caps.min_order", "100000"),
    8: lambda r: _put(r, "holdings", "0.10000000"),
    9: lambda r: _put(r, "ledger[0].date", "2026-11-04"),
    10: lambda r: _put(r, "cs.sales_done", 0),
    11: lambda r: _put(r, "prices[1366]", DROP),
    12: _stale,
    13: lambda r: _put(r, "prices[0]", DROP),
    14: lambda r: _put(r, "ap.approval_ref", DROP),
    15: lambda r: r,
}


def _base(row):
    return _confirm(_cycle() if row == 10 else _band())


# The reason and the path of each violation above, where they differ from the fixtures'.
ORDER_DETAILS = {
    **ERROR_DETAILS,
    "BAND_TABLE_INVALID": ("first_from_not_zero", "plan.band_actions[0].from"),
    "STALE_PRICE_DATA": ("last_close_too_old", "prices[1399].date"),
    "APPROVAL_INCOMPLETE": ("missing_field", "approval.approval_ref"),
}


# Rows 9 and 10 cannot fail together: a ledger belongs to the band table plan and a
# cycle state to the take-profit plan, and the field of the other plan is a row-1 error.
ADJACENT = [k for k in range(1, 15) if k != 9]


@pytest.mark.parametrize("row", ADJACENT, ids=[f"rows_{k}_{k + 1}" for k in ADJACENT])
def test_adjacent_rows_give_the_earlier_code(skill, row):
    base = 10 if 10 in (row, row + 1) else 1
    later = VIOLATIONS[row + 1](_base(base))
    code = ERROR_CODES[row]
    _err(_run(skill, later), code, *ORDER_DETAILS[code])
    both = VIOLATIONS[row](VIOLATIONS[row + 1](_base(base)))
    code = ERROR_CODES[row - 1]
    reason, *path = ORDER_DETAILS[code]
    if row == 12:  # the history of row 13 is one close shorter
        path = ["prices[1398].date"]
    _err(_run(skill, both), code, reason, *path)


@pytest.mark.parametrize("row", range(2, 16), ids=[f"row_{k}" for k in range(2, 16)])
def test_a_nested_type_error_wins_over_each_later_row(skill, row):
    request = VIOLATIONS[row](_base(row))
    code = ERROR_CODES[row - 1]
    _err(_run(skill, request), code, *ORDER_DETAILS[code])
    path, value, reason = "rules.min_quantity", 1, "decimal_not_string"
    if row == 10:
        path, value, reason = "tp.min_days_between_sales", "28", "wrong_type"
    result = _run(skill, _put(request, path, value))
    _err(result, "INVALID_REQUEST", reason, _path(path))


SHAPE_CASES = _table(
    """
string_as_number | band | {"asset": 5} | INVALID_REQUEST wrong_type asset
decimal_as_number | band | {"holdings": 0.5} | INVALID_REQUEST decimal_not_string holdings
nested_decimal_as_number | band | {"bands[1].multiplier": 1} | INVALID_REQUEST decimal_not_string bands[1].multiplier
close_as_number | band | {"prices[3].close": 76500} | INVALID_REQUEST close_not_decimal_string prices[3].close
object_as_string | band | {"plan.buy_caps": "x"} | INVALID_REQUEST wrong_type plan.buy_caps
array_as_object | band | {"plan.band_actions": {}} | INVALID_REQUEST wrong_type plan.band_actions
entry_as_string | band | {"ledger[0]": "x"} | INVALID_REQUEST wrong_type ledger[0]
price_as_a_list | band | {"prices[0]": []} | INVALID_REQUEST wrong_type prices[0]
prices_as_an_object | band | {"prices": {}} | INVALID_REQUEST wrong_type prices
null_decimal | band | {"rules.min_holding": null} | INVALID_REQUEST wrong_type rules.min_holding
null_holdings | band | {"holdings": null} | INVALID_REQUEST wrong_type holdings
null_string | cycle | {"cs.phase": null} | INVALID_REQUEST wrong_type cs.phase
integer_as_string | cycle | {"tp.parts": "10"} | INVALID_REQUEST wrong_type tp.parts
object_of_the_other_plan | band | {"plan.take_profit": "x"} | INVALID_REQUEST wrong_type plan.take_profit
approval_decimal_as_number | confirm | {"ap.user_amount": 1} | INVALID_REQUEST decimal_not_string ap.user_amount
date_as_number | cycle | {"cs.last_sale_date": 20270519} | INVALID_REQUEST wrong_type cs.last_sale_date
nulls_where_the_state_allows_them | idle | {} | completed
approval_absent_on_confirm | band | {"action": "confirm"} | INVALID_REQUEST missing_key approval
field_missing_inside_approval | confirm | {"ap.decision": "<drop>"} | APPROVAL_INCOMPLETE missing_field ap.decision
holdings_absent_on_the_cycle_plan | cycle | {"holdings": "<drop>"} | HOLDINGS_INVALID missing_for_cycle_plan holdings
cycle_state_absent_on_the_cycle_plan | cycle | {"cycle_state": "<drop>"}
  | CYCLE_STATE_INVALID missing_for_cycle_plan cycle_state
take_profit_absent_on_the_cycle_plan | cycle | {"plan.take_profit": "<drop>"}
  | PLAN_PARAMETERS_INVALID missing_field plan.take_profit
cycle_state_with_the_band_plan | band | {"cycle_state": {}} | INVALID_REQUEST not_allowed_for_plan_type cycle_state
cycle_state_with_the_band_plan_on_confirm | confirm | {"cycle_state": {}}
  | INVALID_REQUEST not_allowed_for_plan_type cycle_state
ledger_with_the_cycle_plan | cycle | {"ledger": []} | INVALID_REQUEST not_allowed_for_plan_type ledger
ledger_with_the_cycle_plan_on_confirm | ccycle | {"ledger": []} | INVALID_REQUEST not_allowed_for_plan_type ledger
price_item_missing_a_key | band | {"prices[2].close": "<drop>"} | INVALID_REQUEST missing_key prices[2].close
unknown_top_level_key | band | {"extra": 1} | INVALID_REQUEST unknown_key
unknown_plan_key | band | {"plan.extra": 1} | PLAN_PARAMETERS_INVALID unknown_key plan
unknown_band_key | band | {"bands[1].extra": 1} | BAND_TABLE_INVALID unknown_key bands[1]
unknown_cap_key | band | {"caps.extra": 1} | CAP_INVALID unknown_key plan.buy_caps
unknown_sell_rule_key | band | {"rules.extra": 1} | PLAN_PARAMETERS_INVALID unknown_key plan.sell_rules
unknown_take_profit_key | cycle | {"tp.extra": 1} | PLAN_PARAMETERS_INVALID unknown_key plan.take_profit
unknown_ledger_entry_key | band | {"ledger[0].extra": 1} | LEDGER_INVALID unknown_key ledger[0]
unknown_state_key | cycle | {"cs.extra": 1} | CYCLE_STATE_INVALID unknown_key cycle_state
unknown_approval_key | confirm | {"ap.extra": 1} | APPROVAL_INCOMPLETE unknown_key approval
unknown_price_item_key | band | {"prices[3].extra": 1} | INVALID_REQUEST unknown_key prices[3]
schedule_on_propose | band | {"model_schedule": "log_trend_v1_walk_forward"} | INVALID_REQUEST unknown_key
approval_like_key | band | {"auto_approve": true} | INVALID_REQUEST unknown_key
approval_state_as_input | band | {"approval_state": "approved_for_manual_execution"} | INVALID_REQUEST unknown_key
approval_on_propose | band | {"approval": {}} | INVALID_REQUEST unknown_key
approval_like_plan_key | band | {"plan.standing_approval": true} | PLAN_PARAMETERS_INVALID unknown_key plan
run_date_on_backtest | backtest | {"as_of": "2026-10-28"} | INVALID_REQUEST unknown_key
holdings_on_backtest | backtest | {"holdings": "1"} | INVALID_REQUEST unknown_key
ledger_on_backtest | backtest | {"ledger": []} | INVALID_REQUEST unknown_key
state_on_backtest | backtest | {"cycle_state": {}} | INVALID_REQUEST unknown_key
asset_on_describe | describe | {"asset": "BTC"} | INVALID_REQUEST unknown_key
""",
    False,
)


@pytest.mark.parametrize("name", sorted(SHAPE_CASES))
def test_wrong_json_types_and_keys_are_found_at_any_depth(skill, name):
    _outcome(skill, SHAPE_CASES[name])


def _many(request):
    return _put(request, "prices", _history(date(2026, 11, 3), "76500.00", 20001))


# Row 1's clauses in their order, each as a change of the buy-band request.
CLAUSES = [
    ("missing_key", lambda r: _put(r, "as_of", DROP), "as_of"),
    ("unknown_key", lambda r: _put(r, "extra", 1), None),
    ("wrong_type", lambda r: _put(r, "asset", 5), "asset"),
    ("date_malformed", lambda r: _put(r, "as_of", "2026-11-3"), "as_of"),
    ("close_malformed", lambda r: _put(r, "prices[0].close", "0"), "prices[0].close"),
    ("dates_not_increasing", lambda r: _put(r, "prices[5].date", "2023-01-08"), None),
    ("price_after_as_of", lambda r: _put(r, "as_of", "2026-11-02"), None),
    ("too_many_prices", _many, "prices"),
    ("not_allowed_for_plan_type", lambda r: _put(r, "cycle_state", {}), "cycle_state"),
]
CLAUSE_PATHS = {
    "dates_not_increasing": "prices[5].date",
    "price_after_as_of": "prices[1399].date",
}


@pytest.mark.parametrize("index", range(len(CLAUSES)), ids=[c[0] for c in CLAUSES])
def test_row_one_clauses_are_checked_in_order(skill, index):
    reason, change, path = CLAUSES[index]
    result = _run(skill, change(_band()))
    _err(result, "INVALID_REQUEST", reason, path or CLAUSE_PATHS.get(reason))
    if index + 1 < len(CLAUSES):
        both = change(CLAUSES[index + 1][1](_band()))
        path = path or CLAUSE_PATHS.get(reason)
        if reason == "price_after_as_of":  # the longer history of the next clause
            path = "prices[20000].date"
        _err(_run(skill, both), "INVALID_REQUEST", reason, path)


def test_row_one_opening_and_backtest_clauses(skill):
    _err(_run(skill, ["x"]), "INVALID_REQUEST", "not_an_object")
    _err(_run(skill, {}), "INVALID_REQUEST", "missing_action", "action")
    for action in ("execute", 1):
        result = _run(skill, {"action": action})
        _err(result, "INVALID_REQUEST", "unknown_action", "action")
    request = _fixture("backtest_band_monthly_params.json")
    request.update(start="2026-10-28", end="2018-07-01")
    _err(_run(skill, request), "INVALID_REQUEST", "start_after_end", "start")
    request["prices"] = _history(date(2026, 11, 3), "76500.00", 20001)
    _err(_run(skill, request), "INVALID_REQUEST", "start_after_end", "start")
    request.update(start="2018-07-01", end="2026-10-28")
    _err(_run(skill, request), "INVALID_REQUEST", "too_many_prices", "prices")
    longest = _band(prices=_history(date(2026, 11, 3), "76500.00", 20000))
    values = [_run(skill, r)["risk_score"] for r in (longest, _band("76500.00"))]
    assert values[0] == values[1]


INTEGER_FIELDS = "tp.parts tp.min_days_between_sales tp.deadline_weeks_before_halving"
INTEGER_FIELDS = (
    INTEGER_FIELDS + " cs.round_epoch cs.sales_done cs.buybacks_done"
).split()


@pytest.mark.parametrize("path", INTEGER_FIELDS)
@pytest.mark.parametrize("text", ["true", "false", "10.0", "1e1", "2.0"])
def test_booleans_and_numbers_with_a_fraction_are_not_integers(skill, path, text):
    result = _run(skill, _put(_cycle(), path, json.loads(text)))
    if text in ("true", "false"):
        _err(result, "INVALID_REQUEST", "wrong_type", _path(path))
    else:
        code = "PLAN_PARAMETERS_INVALID" if path[:3] == "tp." else "CYCLE_STATE_INVALID"
        _err(result, code, "not_an_integer", _path(path))


def _marker_requests():
    yield from (
        _band(asset=MARKER),
        _band(as_of=MARKER, model_id=MARKER),
        {"action": MARKER},
    )
    for path in ("plan.quote_currency", "plan.cadence", "plan.type", "bands[2].side"):
        yield _put(_band(), path, MARKER)
    yield from (
        _put(_band(), "plan.base_amount", MARKER),
        _put(_cycle(), "cs.phase", MARKER),
    )
    yield _put(_band(), "ledger[0].side", MARKER)
    yield _put(_confirm(_band()), "ap.approval_ref", MARKER)
    yield _put(_confirm(_band()), "ap.decision", MARKER)
    for build, prefix in ((_band, ""), (_band, "plan."), (_cycle, "cs.")):
        yield _put(build(), prefix + MARKER, 1)
    yield _put(_confirm(_band()), f"ap.{MARKER}", 1)
    yield _backtest(_usd(), _weeks("2026-01-07", [LOW] * 3), model_schedule=MARKER)


def test_error_details_never_echo_input_text_and_carry_no_figures(skill):
    for request in _marker_requests():
        result = _run(skill, request)
        assert result["error"]["code"] in ERROR_CODES
        assert MARKER not in json.dumps(result)
    for name in ERROR_FIXTURES:
        result = _run(skill, _fixture(name)["request"])
        assert set(result) == {"status", "error"}
        assert set(result["error"]) == {"code", "detail"}


def test_internal_fault_returns_only_the_fault_entry(skill, models, monkeypatch):
    def boom(*args, **kwargs):
        raise ZeroDivisionError("no")

    monkeypatch.setattr(models, "risk_score", boom)
    detail = {"reason": "internal_error", "exception": "ZeroDivisionError"}
    expected = {
        "status": "error",
        "error": {"code": "INTERNAL_ERROR", "detail": detail},
    }
    assert _run(skill, _band()) == expected


# Each string field, the request that carries it, and the code and reason that a
# character outside its grammar gives there.
STRING_TABLE = """
asset | band | UNSUPPORTED_ASSET asset_not_in_model
model_id | band | UNKNOWN_MODEL model_not_shipped
as_of | band | INVALID_REQUEST date_malformed
prices[0].date | band | INVALID_REQUEST date_malformed
prices[0].close | band | INVALID_REQUEST close_malformed
plan.type | cycle | PLAN_PARAMETERS_INVALID unknown_plan_type
plan.quote_currency | band | PLAN_PARAMETERS_INVALID unsupported_quote_currency
plan.base_amount | band | PLAN_PARAMETERS_INVALID amount_malformed
plan.cadence | band | PLAN_PARAMETERS_INVALID unknown_cadence
bands[1].from | band | BAND_TABLE_INVALID edge_malformed
bands[1].to | band | BAND_TABLE_INVALID edge_malformed
bands[1].side | band | BAND_TABLE_INVALID unknown_side
bands[1].multiplier | band | BAND_TABLE_INVALID ratio_malformed
bands[4].fraction | band | BAND_TABLE_INVALID ratio_malformed
caps.per_period | band | CAP_INVALID amount_malformed
rules.min_holding | band | PLAN_PARAMETERS_INVALID quantity_malformed
holdings | band | HOLDINGS_INVALID quantity_malformed
ledger[0].date | band | LEDGER_INVALID date_malformed
ledger[0].side | band | LEDGER_INVALID unknown_side
ledger[0].amount | band | LEDGER_INVALID amount_malformed
tp.sell_threshold | cycle | PLAN_PARAMETERS_INVALID edge_malformed
cs.phase | cycle | CYCLE_STATE_INVALID unknown_phase
cs.last_sale_date | cycle | CYCLE_STATE_INVALID date_malformed
cs.buyback_total | cycle | CYCLE_STATE_INVALID amount_malformed
ap.decision | confirm | APPROVAL_INCOMPLETE unknown_decision
ap.approval_ref | confirm | APPROVAL_INCOMPLETE reference_malformed
ap.approved_proposal_digest | confirm | APPROVAL_INCOMPLETE digest_malformed
start | backtest | INVALID_REQUEST date_malformed
end | backtest | INVALID_REQUEST date_malformed
caps.rolling_30d | band | CAP_INVALID amount_malformed
caps.min_order | band | CAP_INVALID amount_malformed
rules.max_fraction_per_period | band | PLAN_PARAMETERS_INVALID ratio_malformed
rules.min_quantity | band | PLAN_PARAMETERS_INVALID quantity_malformed
tp.buy_threshold | cycle | PLAN_PARAMETERS_INVALID edge_malformed
tp.fraction | cycle | PLAN_PARAMETERS_INVALID ratio_malformed
cs.reference_holding | cycle | CYCLE_STATE_INVALID quantity_malformed
cs.buyback_waiting | cycle | CYCLE_STATE_INVALID amount_malformed
ap.user_amount | confirm | APPROVAL_INCOMPLETE amount_malformed
ap.user_quantity | csell | APPROVAL_INCOMPLETE quantity_malformed
model_schedule | backtest | UNKNOWN_MODEL schedule_not_shipped
"""
STRING_FIELDS = {}
for _line in STRING_TABLE.strip().split("\n"):
    _field, _builder, _outcome_text = _line.split(" | ")
    STRING_FIELDS[_field] = (_builder, *_outcome_text.split())
SHIPPED_IDS = {
    "model_id": "log_trend_v1",
    "model_schedule": "log_trend_v1_walk_forward",
}


def _with_text(field, change):
    builder, code, reason = STRING_FIELDS[field]
    request = BUILDERS[builder]()
    if field in SHIPPED_IDS:
        request[field] = SHIPPED_IDS[field]
    *head, last = _steps(field)
    target = _get(request, ".".join(map(str, head))) if head else request
    target[last] = change(target.get(last, "1"))
    return request, code, reason


@pytest.mark.parametrize("field", sorted(STRING_FIELDS))
def test_lone_surrogate_in_any_string_field_fails_before_any_hash(
    skill, field, monkeypatch
):
    from . import proposal

    monkeypatch.setattr(proposal, "digest", lambda *_: pytest.fail("a digest was made"))
    request, code, reason = _with_text(field, lambda text: text + "\ud800")
    _err(_run(skill, request), code, reason, _path(field))
    keyed = _put(BUILDERS[STRING_FIELDS[field][0]](), "x\udc00", 1)
    _err(_run(skill, keyed), "INVALID_REQUEST", "unknown_key")


CHARACTERS = ["\x00", "\x85", "\xa0", " ", "\n", "\t"]
FEW_FIELDS = """as_of prices[0].close plan.base_amount asset ap.approval_ref bands[1].to
holdings ap.approved_proposal_digest cs.buyback_total""".split()


@pytest.mark.parametrize("field", FEW_FIELDS)
def test_control_and_space_characters_fail_the_field_grammar(skill, field):
    changes = [lambda t, c=c: t + c for c in CHARACTERS + [" "]]
    for change in changes + [lambda t, c=c: c + t for c in CHARACTERS + [" "]]:
        request, code, reason = _with_text(field, change)
        _err(_run(skill, request), code, reason, _path(field))


OUT_OF_GRAMMAR = """prices[0].close 1000000000000 1.000000001 1. .1
plan.base_amount 1000000000000000 30000. .1
holdings 1. .5
bands[1].multiplier 100 1.00001 2. .5
bands[1].from 0.30000 0. .30""".split("\n")


@pytest.mark.parametrize("line", OUT_OF_GRAMMAR)
def test_numbers_outside_their_grammar_give_the_code_of_their_row(skill, line):
    field, *texts = line.split()
    for text in texts:
        request, code, reason = _with_text(field, lambda _: text)
        _err(_run(skill, request), code, reason, _path(field))


VALUE_CASES = _table(
    """
real_run_date | band | {"as_of": "2026-02-30"} | INVALID_REQUEST date_malformed as_of
real_price_date | band | {"prices[5].date": "2026-02-30"} | INVALID_REQUEST date_malformed prices[5].date
real_start_date | backtest | {"start": "2026-02-30"} | INVALID_REQUEST date_malformed start
real_ledger_date | band | {"ledger[0].date": "2026-02-30"} | LEDGER_INVALID date_malformed ledger[0].date
unknown_model | band | {"model_id": "log_trend_v2"} | UNKNOWN_MODEL model_not_shipped model_id
unknown_model_on_backtest | backtest | {"model_id": "log_trend_v2"} | UNKNOWN_MODEL model_not_shipped model_id
unknown_model_on_describe | describe | {"model_id": "log_trend_v2"} | UNKNOWN_MODEL model_not_shipped model_id
unknown_schedule | backtest | {"model_schedule": "walk_forward"} | UNKNOWN_MODEL schedule_not_shipped model_schedule
shipped_model_named | band | {"model_id": "log_trend_v1"} | completed
plan_type_unknown | band | {"plan.type": "dca"} | PLAN_PARAMETERS_INVALID unknown_plan_type plan.type
plan_type_named | band | {"plan.type": "band_table"} | completed
currency_missing | band | {"plan.quote_currency": "<drop>"} | PLAN_PARAMETERS_INVALID missing_field plan.quote_currency
base_amount_zero | band | {"plan.base_amount": "0"} | PLAN_PARAMETERS_INVALID amount_not_positive plan.base_amount
base_cents_in_jpy | band | {"plan.base_amount": "1.5"} | PLAN_PARAMETERS_INVALID minor_unit_digits plan.base_amount
base_amount_exponent | band | {"plan.base_amount": "1e3"} | PLAN_PARAMETERS_INVALID amount_malformed plan.base_amount
cadence_unknown | band | {"plan.cadence": "yearly"} | PLAN_PARAMETERS_INVALID unknown_cadence plan.cadence
cadence_missing | band | {"plan.cadence": "<drop>"} | PLAN_PARAMETERS_INVALID missing_field plan.cadence
take_profit_on_the_band_plan | band | {"plan.take_profit": {"sell_threshold": "0.85", "buy_threshold": "0.15",
  "fraction": "0.50", "parts": 10, "min_days_between_sales": 28, "deadline_weeks_before_halving": 26}}
  | PLAN_PARAMETERS_INVALID field_not_allowed plan.take_profit
band_table_missing | band | {"plan.band_actions": "<drop>"} | PLAN_PARAMETERS_INVALID missing_field plan.band_actions
period_fraction_zero | band | {"rules.max_fraction_per_period": "0"}
  | PLAN_PARAMETERS_INVALID out_of_range rules.max_fraction_per_period
period_fraction_above_one | band | {"rules.max_fraction_per_period": "1.5"}
  | PLAN_PARAMETERS_INVALID out_of_range rules.max_fraction_per_period
period_fraction_one | band | {"rules.max_fraction_per_period": "1"} | completed
period_fraction_malformed | band | {"rules.max_fraction_per_period": "x"}
  | PLAN_PARAMETERS_INVALID ratio_malformed rules.max_fraction_per_period
min_holding_malformed | band | {"rules.min_holding": "0.123456789"}
  | PLAN_PARAMETERS_INVALID quantity_malformed rules.min_holding
min_quantity_zero | band | {"rules.min_quantity": "0"} | PLAN_PARAMETERS_INVALID out_of_range rules.min_quantity
band_table_on_the_cycle_plan | cycle | {"plan.band_actions": []}
  | PLAN_PARAMETERS_INVALID field_not_allowed plan.band_actions
caps_on_the_cycle_plan | cycle | {"plan.buy_caps": {}} | PLAN_PARAMETERS_INVALID field_not_allowed plan.buy_caps
sell_rules_on_cycle | cycle | {"plan.sell_rules": {}} | PLAN_PARAMETERS_INVALID field_not_allowed plan.sell_rules
take_profit_field_missing | cycle | {"tp.fraction": "<drop>"} | PLAN_PARAMETERS_INVALID missing_field tp.fraction
sell_threshold_zero | cycle | {"tp.sell_threshold": "0"} | PLAN_PARAMETERS_INVALID out_of_range tp.sell_threshold
sell_threshold_one | cycle | {"tp.sell_threshold": "1"} | PLAN_PARAMETERS_INVALID out_of_range tp.sell_threshold
sell_above_one | cycle | {"tp.sell_threshold": "1.5"} | PLAN_PARAMETERS_INVALID edge_malformed tp.sell_threshold
buy_threshold_zero | cycle | {"tp.buy_threshold": "0"} | PLAN_PARAMETERS_INVALID out_of_range tp.buy_threshold
equal_thresholds | cycle | {"tp.buy_threshold": "0.85"}
  | PLAN_PARAMETERS_INVALID thresholds_not_ordered tp.buy_threshold
take_profit_fraction_zero | cycle | {"tp.fraction": "0"} | PLAN_PARAMETERS_INVALID out_of_range tp.fraction
take_profit_fraction_above_one | cycle | {"tp.fraction": "1.0001"} | PLAN_PARAMETERS_INVALID out_of_range tp.fraction
take_profit_fraction_one | cycle | {"tp.fraction": "1"} | completed
parts_zero | cycle | {"tp.parts": 0} | PLAN_PARAMETERS_INVALID out_of_range tp.parts
parts_53 | cycle | {"tp.parts": 53} | PLAN_PARAMETERS_INVALID out_of_range tp.parts
parts_52 | cycle | {"tp.parts": 52} | completed
spacing_below_0 | cycle | {"tp.min_days_between_sales": -1}
  | PLAN_PARAMETERS_INVALID out_of_range tp.min_days_between_sales
spacing_366 | cycle | {"tp.min_days_between_sales": 366}
  | PLAN_PARAMETERS_INVALID out_of_range tp.min_days_between_sales
spacing_zero | cycle | {"tp.min_days_between_sales": 0} | completed
deadline_negative | cycle | {"tp.deadline_weeks_before_halving": -1}
  | PLAN_PARAMETERS_INVALID out_of_range tp.deadline_weeks_before_halving
deadline_105_weeks | cycle | {"tp.deadline_weeks_before_halving": 105}
  | PLAN_PARAMETERS_INVALID out_of_range tp.deadline_weeks_before_halving
deadline_104_weeks | cycle | {"tp.deadline_weeks_before_halving": 104} | completed
deadline_zero_weeks | cycle | {"tp.deadline_weeks_before_halving": 0} | completed
parts_times_base_at_the_limit | cycle | {"plan.base_amount": "99999999999999"} | completed
parts_times_base_above_the_limit | cycle | {"plan.base_amount": "100000000000000"}
  | PLAN_PARAMETERS_INVALID buyback_money_too_large tp.parts
in_jpy | backtest | {"plan.quote_currency": "JPY"} | PLAN_PARAMETERS_INVALID backtest_requires_usd plan.quote_currency
cap_malformed | band | {"caps.per_period": "x"} | CAP_INVALID amount_malformed caps.per_period
cap_cents_in_jpy | band | {"caps.rolling_30d": "1.5"} | CAP_INVALID minor_unit_digits caps.rolling_30d
min_order_above_the_rolling_cap | band | {"caps.rolling_30d": "999"} | CAP_INVALID min_order_above_cap caps.min_order
min_order_equal_to_the_cap | band | {"caps.min_order": "90000"} | completed
holdings_malformed | band | {"holdings": "x"} | HOLDINGS_INVALID quantity_malformed holdings
holdings_with_nine_decimals | band | {"holdings": "0.123456789"} | HOLDINGS_INVALID quantity_malformed holdings
holdings_negative | band | {"holdings": "-1"} | HOLDINGS_INVALID quantity_malformed holdings
holdings_too_large | band | {"holdings": "12345678901"} | HOLDINGS_INVALID quantity_malformed holdings
holdings_equal_to_the_core | band | {"holdings": "0.2"} | completed
holdings_below_the_core | band | {"holdings": "0.19999999"} | HOLDINGS_INVALID min_holding_above_holdings holdings
ledger_side_unknown | band | {"ledger[0].side": "swap"} | LEDGER_INVALID unknown_side ledger[0].side
ledger_date_missing | band | {"ledger[0].date": "<drop>"} | LEDGER_INVALID missing_field ledger[0].date
ledger_buy_with_a_quantity | band | {"ledger[0].quantity": "0.1"} | LEDGER_INVALID entry_shape ledger[0]
ledger_buy_without_an_amount | band | {"ledger[0].amount": "<drop>"} | LEDGER_INVALID entry_shape ledger[0]
ledger_sale_with_an_amount | band | {"ledger[0].side": "sell"} | LEDGER_INVALID entry_shape ledger[0]
ledger_amount_malformed | band | {"ledger[0].amount": "x"} | LEDGER_INVALID amount_malformed ledger[0].amount
ledger_date_late | band | {"ledger[0].date": "2026-11-04"} | LEDGER_INVALID date_after_as_of ledger[0].date
ledger_sale_quantity_malformed | band | {"ledger": [{"date": "2026-11-01", "side": "sell", "quantity": "0.123456789"}]}
  | LEDGER_INVALID quantity_malformed ledger[0].quantity
ledger_old_entry_still_checked | band | {"ledger": [{"date": "2020-01-01", "side": "buy", "amount": "1.5"}]}
  | LEDGER_INVALID minor_unit_digits ledger[0].amount
epoch_negative | cycle | {"cs.round_epoch": -1} | CYCLE_STATE_INVALID negative_integer cs.round_epoch
epoch_after_the_run_date | cycle | {"cs.round_epoch": 5} | CYCLE_STATE_INVALID epoch_after_as_of cs.round_epoch
phase_unknown | cycle | {"cs.phase": "paused"} | CYCLE_STATE_INVALID unknown_phase cs.phase
reference_bad | cycle | {"cs.reference_holding": "x"} | CYCLE_STATE_INVALID quantity_malformed cs.reference_holding
last_sale_malformed | cycle | {"cs.last_sale_date": "2027-13-01"} | CYCLE_STATE_INVALID date_malformed cs.last_sale_date
waiting_malformed | cycle | {"cs.buyback_waiting": "x"} | CYCLE_STATE_INVALID amount_malformed cs.buyback_waiting
state_field_missing | cycle | {"cs.buybacks_done": "<drop>"} | CYCLE_STATE_INVALID missing_field cs.buybacks_done
state_amount_cents_in_jpy | cycle | {"cs.buyback_total": "1950000.5", "cs.buyback_waiting": "1950000.5"}
  | CYCLE_STATE_INVALID minor_unit_digits cs.buyback_total
idle_with_a_sale | idle | {"cs.sales_done": 1} | CYCLE_STATE_INVALID idle_not_empty cs.sales_done
idle_with_a_holding | idle | {"cs.reference_holding": "0.1"} | CYCLE_STATE_INVALID idle_not_empty cs.reference_holding
idle_with_a_buyback | idle | {"cs.buybacks_done": 1} | CYCLE_STATE_INVALID idle_not_empty cs.buybacks_done
idle_with_money | idle | {"cs.buyback_total": "1"} | CYCLE_STATE_INVALID idle_not_empty cs.buyback_total
selling_without_a_holding | cycle | {"cs.reference_holding": null}
  | CYCLE_STATE_INVALID reference_holding_not_positive cs.reference_holding
selling_with_a_zero_holding | cycle | {"cs.reference_holding": "0"}
  | CYCLE_STATE_INVALID reference_holding_not_positive cs.reference_holding
selling_without_a_sale | cycle | {"cs.sales_done": 0} | CYCLE_STATE_INVALID selling_without_sale cs.sales_done
selling_with_all_sales_done | cycle | {"cs.sales_done": 10} | CYCLE_STATE_INVALID sales_not_below_parts cs.sales_done
selling_without_a_sale_date | cycle | {"cs.last_sale_date": null}
  | CYCLE_STATE_INVALID last_sale_date_missing cs.last_sale_date
selling_with_a_later_sale | cycle | {"cs.last_sale_date": "2027-06-17"}
  | CYCLE_STATE_INVALID last_sale_after_as_of cs.last_sale_date
selling_with_a_buyback | cycle | {"cs.buybacks_done": 1} | CYCLE_STATE_INVALID buybacks_in_selling cs.buybacks_done
selling_with_money_spent | cycle | {"cs.buyback_waiting": "1949999"}
  | CYCLE_STATE_INVALID waiting_not_equal_total cs.buyback_waiting
selling_total_at_the_limit | cycle | {"cs.buyback_total": "999999999759999", "cs.buyback_waiting": "999999999759999"}
  | completed
selling_total_above_the_limit | cycle | {"cs.buyback_total": "999999999760000", "cs.buyback_waiting": "999999999760000"}
  | CYCLE_STATE_INVALID buyback_total_too_large cs.buyback_total
buying_back_without_a_sale | back | {"cs.sales_done": 0} | CYCLE_STATE_INVALID buyback_without_sale cs.sales_done
buying_back_with_nothing_waiting | back | {"cs.buyback_waiting": "0"}
  | CYCLE_STATE_INVALID waiting_out_of_range cs.buyback_waiting
buying_back_with_too_much_waiting | back | {"cs.buyback_waiting": "4500001"}
  | CYCLE_STATE_INVALID waiting_out_of_range cs.buyback_waiting
buying_back_with_negative_buybacks | back | {"cs.buybacks_done": -1}
  | CYCLE_STATE_INVALID negative_integer cs.buybacks_done
buying_back_without_a_sale_date | back | {"cs.last_sale_date": null}
  | CYCLE_STATE_INVALID last_sale_date_missing cs.last_sale_date
done_waiting | done | {"cs.buyback_waiting": "1"} | CYCLE_STATE_INVALID done_with_waiting cs.buyback_waiting
done_waiting_for_more | done | {"cs.buyback_waiting": "100"} | CYCLE_STATE_INVALID done_with_waiting cs.buyback_waiting
base_with_a_decimal_in_jpy | band | {"plan.base_amount": "30000.5"}
  | PLAN_PARAMETERS_INVALID minor_unit_digits plan.base_amount
min_order_above_both_caps | band | {"caps.min_order": "95000"} | CAP_INVALID min_order_above_cap caps.min_order
holdings_far_below_the_core | band | {"holdings": "0.1"} | HOLDINGS_INVALID min_holding_above_holdings holdings
buy_threshold_above_the_other | cycle | {"tp.buy_threshold": "0.9"}
  | PLAN_PARAMETERS_INVALID thresholds_not_ordered tp.buy_threshold
done_state | done | {} | completed
buying_back_state | back | {} | completed
daily_gap | band | {"prices[700]": "<drop>"} | PRICE_GAP missing_day prices[700].date
previous_day_close | band | {"as_of": "2026-11-04"} | completed
close_two_days_old | band | {"as_of": "2026-11-05"} | STALE_PRICE_DATA last_close_too_old prices[1399].date
history_of_1399_closes | band | {"prices[0]": "<drop>"} | INSUFFICIENT_HISTORY fewer_than_min_history prices
no_closes | band | {"prices": []} | INSUFFICIENT_HISTORY fewer_than_min_history prices
closes_14_days_apart | bt | {"@step": 14} | completed
closes_15_days_apart | bt | {"@step": 15} | PRICE_GAP gap_over_14_days prices[1].date
start_before_the_closes | bt | {"start": "2026-01-06"} | INSUFFICIENT_HISTORY range_not_covered prices
end_after_the_closes | bt | {"end": "2026-01-29"} | INSUFFICIENT_HISTORY range_not_covered prices
backtest_without_closes | bt | {"prices": []} | INSUFFICIENT_HISTORY range_not_covered prices
user_amount_on_a_sale | csell | {"ap.user_amount": "1"} | APPROVAL_INCOMPLETE user_amount_on_sell ap.user_amount
quantity_on_buy | confirm | {"ap.user_quantity": "0.1"} | APPROVAL_INCOMPLETE user_quantity_on_buy ap.user_quantity
user_value_on_a_rejection | confirm | {"ap.decision": "reject", "ap.user_amount": "1"}
  | APPROVAL_INCOMPLETE user_value_on_reject ap.user_amount
user_amount_on_a_hold | chold | {"ap.user_amount": "1"} | APPROVAL_INCOMPLETE user_value_on_hold ap.user_amount
user_quantity_on_a_hold | chold | {"ap.user_quantity": "0.1"} | APPROVAL_INCOMPLETE user_value_on_hold ap.user_quantity
user_cents_jpy | confirm | {"ap.user_amount": "30000.5"} | APPROVAL_INCOMPLETE minor_unit_digits ap.user_amount
ledger_amount_cents_in_jpy | band | {"ledger[0].amount": "30000.5"} | LEDGER_INVALID minor_unit_digits ledger[0].amount
first_calendar_day | band | {"as_of": "0001-01-01", "prices": [{"date": "0001-01-01", "close": "1"}],
  "ledger": [{"date": "0001-01-01", "side": "buy", "amount": "1"}]} | INSUFFICIENT_HISTORY fewer_than_min_history prices
first_calendar_day_with_a_later_close | band | {"as_of": "0001-01-01", "prices": [{"date": "0001-01-02", "close": "1"}]}
  | INVALID_REQUEST price_after_as_of prices[0].date
last_calendar_day | band | {"as_of": "9999-12-31"} | MODEL_EXPIRED on_or_after_valid_until as_of
longest_reference | confirm | {"ap.approval_ref": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}
  | APPROVAL_DIGEST_MISMATCH digest_mismatch ap.approved_proposal_digest
shortest_reference | confirm | {"ap.approval_ref": "Z"}
  | APPROVAL_DIGEST_MISMATCH digest_mismatch ap.approved_proposal_digest
smallest_close | band | {"prices[0].close": "0.00000001"} | completed
won_with_a_decimal | band | {"plan.quote_currency": "KRW", "plan.base_amount": "30000.5"}
  | PLAN_PARAMETERS_INVALID minor_unit_digits plan.base_amount
smallest_min_quantity | band | {"rules.min_quantity": "0.00000001"} | completed
longest_sale_interval | cycle | {"tp.min_days_between_sales": 365} | completed
largest_base_times_parts | idle | {"plan.base_amount": "999999999999999", "tp.parts": 1} | completed
round_of_epoch_zero | idle | {"cs.round_epoch": 0} | completed
smallest_reference_holding | cycle | {"cs.reference_holding": "0.00000001"} | completed
run_date_with_a_final_line_feed | band | {"as_of": "2026-11-03\\n"} | INVALID_REQUEST date_malformed as_of
close_of_zero | band | {"prices[3].close": "0"} | INVALID_REQUEST close_malformed prices[3].close
integer_with_a_fraction | cycle | {"tp.parts": 10.0} | PLAN_PARAMETERS_INVALID not_an_integer tp.parts
start_after_the_end | backtest | {"start": "2027-01-01"} | INVALID_REQUEST start_after_end start
ledger_sale_of_a_surrogate | band | {"ledger": [{"date": "2026-11-01", "side": "sell", "quantity": "1\\ud800"}]}
  | LEDGER_INVALID quantity_malformed ledger[0].quantity
""",
    False,
)


@pytest.mark.parametrize("name", sorted(VALUE_CASES))
def test_values_breaking_their_rule_give_the_code_of_their_row(skill, name):
    _outcome(skill, VALUE_CASES[name])


@pytest.mark.parametrize(
    "currency", "AUD CAD CHF CNY EUR GBP HKD JPY KRW NZD SGD USD".split()
)
def test_amount_decimals_follow_the_currency_minor_unit(skill, currency):
    request = _put(
        _band(), "plan.quote_currency", currency, "plan.base_amount", "100.50"
    )
    request = _put(request, "plan.buy_caps", {})
    result = _run(skill, request)
    if currency in ("JPY", "KRW"):
        _err(result, "PLAN_PARAMETERS_INVALID", "minor_unit_digits", "plan.base_amount")
    else:
        assert (
            result["proposed_amount"] == "201.00" and result["base_amount"] == "100.50"
        )
        assert result["explanation"][1] == f"Proposed buy: 201.00 {currency}."
    result = _run(skill, _put(request, "plan.base_amount", "100.505"))
    _err(result, "PLAN_PARAMETERS_INVALID", "amount_malformed", "plan.base_amount")
    entry = {"date": "2026-01-01", "side": "buy", "amount": "1"}
    assert _run(skill, _band(ledger=[entry] * 1000))["status"] == "completed"
    result = _run(skill, _band(ledger=[entry] * 1001))
    _err(result, "LEDGER_INVALID", "too_many_entries", "ledger")


BAND_CASES = _table(
    """
sides_example | band | {"@sides": ["buy", "hold", "buy", "sell", "sell"]} | BAND_TABLE_INVALID side_order bands[2].side
buy_above_hold | band | {"@sides": ["hold", "buy"]} | BAND_TABLE_INVALID side_order bands[1].side
buy_above_sell | band | {"@sides": ["sell", "buy"]} | BAND_TABLE_INVALID side_order bands[1].side
hold_above_sell | band | {"@sides": ["sell", "hold"]} | BAND_TABLE_INVALID side_order bands[1].side
hold_above_sell_later | band | {"@sides": ["buy", "sell", "hold"]} | BAND_TABLE_INVALID side_order bands[2].side
sides_in_order | band | {"@sides": ["buy", "buy", "hold", "sell", "sell"]} | completed
buy_then_sell | band | {"@sides": ["buy", "sell"]} | completed
holds_then_sell | band | {"@sides": ["hold", "hold", "sell"]} | completed
ten_bands | band | {"@bands": 10} | completed
two_bands | band | {"@bands": 2} | completed
one_band | band | {"@bands": 1} | BAND_TABLE_INVALID band_count plan.band_actions
eleven_bands | band | {"@bands": 11} | BAND_TABLE_INVALID band_count plan.band_actions
first_from_not_zero | band | {"bands[0].from": "0.0001"} | BAND_TABLE_INVALID first_from_not_zero bands[0].from
first_from_far_from_zero | band | {"bands[0].from": "0.10"} | BAND_TABLE_INVALID first_from_not_zero bands[0].from
last_to_not_one | band | {"bands[4].to": "0.9999"} | BAND_TABLE_INVALID last_to_not_one bands[4].to
last_to_far_from_one | band | {"bands[4].to": "0.99"} | BAND_TABLE_INVALID last_to_not_one bands[4].to
wide_gap_between_edges | band | {"bands[2].from": "0.55"} | BAND_TABLE_INVALID edges_not_contiguous bands[2].from
multiplier_of_six | band | {"bands[0].multiplier": "6"}
  | BAND_TABLE_INVALID multiplier_out_of_range bands[0].multiplier
fraction_of_nine_tenths | band | {"bands[4].fraction": "0.9"}
  | BAND_TABLE_INVALID fraction_out_of_range bands[4].fraction
edges_not_contiguous | band | {"bands[2].from": "0.5001"} | BAND_TABLE_INVALID edges_not_contiguous bands[2].from
from_above_to | band | {"bands[1].to": "0.30", "bands[2].from": "0.30"}
  | BAND_TABLE_INVALID from_not_below_to bands[1].to
edges_compared_as_decimals | band | {"bands[0].to": "0.3", "bands[1].from": "0.3000"} | completed
multiplier_zero | band | {"bands[0].multiplier": "0"} | completed
multiplier_five | band | {"bands[0].multiplier": "5"} | completed
multiplier_above_five | band | {"bands[0].multiplier": "5.0001"}
  | BAND_TABLE_INVALID multiplier_out_of_range bands[0].multiplier
fraction_half | band | {"bands[4].fraction": "0.50"} | completed
fraction_0_5001 | band | {"bands[4].fraction": "0.5001"} | BAND_TABLE_INVALID fraction_out_of_range bands[4].fraction
fraction_zero | band | {"bands[4].fraction": "0"} | BAND_TABLE_INVALID fraction_out_of_range bands[4].fraction
edge_above_one | band | {"bands[4].to": "1.5"} | BAND_TABLE_INVALID edge_malformed bands[4].to
no_multiplier | band | {"bands[0].multiplier": "<drop>"} | BAND_TABLE_INVALID multiplier_missing bands[0].multiplier
hold_multiplier | band | {"bands[2].multiplier": "1"} | BAND_TABLE_INVALID multiplier_not_allowed bands[2].multiplier
fraction_on_a_buy | band | {"bands[0].fraction": "0.1"} | BAND_TABLE_INVALID fraction_not_allowed bands[0].fraction
fraction_missing | band | {"bands[3].fraction": "<drop>"} | BAND_TABLE_INVALID fraction_missing bands[3].fraction
side_unknown | band | {"bands[3].side": "short"} | BAND_TABLE_INVALID unknown_side bands[3].side
side_missing | band | {"bands[3].side": "<drop>"} | BAND_TABLE_INVALID missing_field bands[3].side
""",
    False,
)


@pytest.mark.parametrize("name", sorted(BAND_CASES))
def test_band_table_sides_and_bounds_are_enforced(skill, name):
    _outcome(skill, BAND_CASES[name])


# --------------------------------------------------------------------------
# The model and the decimal procedure
# --------------------------------------------------------------------------


def _shipped(models):
    return models.MODELS["log_trend_v1"]["constants"]


def test_risk_score_rises_with_the_price_and_needs_no_more_than_the_minimum_history(
    skill, models
):
    prices = [models.dec(f"{1000 * 13 ** k // 10 ** k}") for k in range(40)]
    for day in (date(2018, 7, 4), date(2026, 11, 3), date(2028, 3, 27)):
        risks = [models.risk_score(_shipped(models), price, day) for price in prices]
        assert risks == sorted(risks)
        assert (_f(risks[0]), _f(risks[-1])) == ("0.0000", "1.0000")
    longer = _band(prices=_history(date(2026, 11, 3), "76500.00", 3000))
    first, second = _run(skill, _band()), _run(skill, longer)
    for key in ("risk_score", "band", "side", "proposed_amount", "risk_ladder"):
        assert first[key] == second[key]


@pytest.mark.parametrize("name", EXAMPLES)
def test_every_shipped_model_reproduces_its_published_fixtures(skill, name):
    expected = _fixture(f"expected_{name}.json")
    assert _run(skill, _fixture(f"{name}_params.json")) == expected


def test_shipped_constants_and_schedule_hold_their_published_properties(models):
    model = models.MODELS["log_trend_v1"]
    assert models.valid_until(model["constants"]).isoformat() == model["valid_until"]
    entries = models.SCHEDULES["log_trend_v1_walk_forward"]
    assert [(e["cutoff"], e["valid_until"]) for e in entries] == SCHEDULE_DATES
    for entry, following in zip(entries, entries[1:] + [None]):
        assert (
            models.valid_until(entry["constants"]).isoformat() == entry["valid_until"]
        )
        assert following is None or entry["valid_until"] >= following["cutoff"]
    found = [model["lo"], model["hi"]]
    for constants in [model["constants"]] + [e["constants"] for e in entries]:
        found += [constants[k] for k in ("c0", "c1", "c2", "r_1", "r_n")]
        found += [v for k, v in constants["lower_bound"].items() if k != "form"]
    assert len(found) == 36
    assert all(re.fullmatch(r"-?[0-9]+\.[0-9]{9}", text) for text in found)
    assert models.dec(model["hi"]) > models.dec(model["lo"])


def test_requests_on_and_after_valid_until_are_expired(skill):
    assert _run(skill, _on(_band(), "2028-03-27"))["status"] == "completed"
    for day in ("2028-03-28", "2028-03-29"):
        waiting = _on(_cycle(**BACK), day)
        for request in (_on(_band(), day), _confirm(_on(_band(), day)), waiting):
            result = _run(skill, request)
            _err(result, "MODEL_EXPIRED", "on_or_after_valid_until", "as_of")
    prices = _weeks("2028-03-11", [LOW] * 4)
    result = _run(skill, _backtest(_usd(), prices, end="2028-03-27"))
    assert result["status"] == "completed"
    result = _run(skill, _backtest(_usd(), prices, end="2028-03-28"))
    _err(result, "MODEL_EXPIRED", "on_or_after_valid_until", "end")


def test_ladder_prices_round_trip_and_the_bounds_stay_apart(skill, models):
    for request in _propose_fixtures():
        result = _run(skill, request)
        day, plan = date.fromisoformat(result["price_date"]), request["plan"]
        edges = [band["from"] for band in plan.get("band_actions", [])[1:]]
        if "take_profit" in plan:
            edges = [plan["take_profit"][f"{k}_threshold"] for k in ("buy", "sell")]
        assert [entry["risk"] for entry in result["risk_ladder"]] == edges
        for entry in result["risk_ladder"]:
            risk = models.risk_score(_shipped(models), models.dec(entry["price"]), day)
            assert risk == models.dec(entry["risk"])
    early = models.ladder_price(_shipped(models), models.dec("0.30"), date(2009, 1, 4))
    assert early == models.dec("0.01")
    early = models.ladder_price(_shipped(models), models.dec("0.30"), date(2013, 1, 1))
    assert early == models.dec("40.51")
    risk = models.risk_score(_shipped(models), early, date(2013, 1, 1))
    assert risk == models.dec("0.3001")
    days = (
        date(2014, 3, 1),
        date(2019, 1, 2),
        date(2027, 6, 16),
        date(2028, 3, 27),
    )
    for day in days:
        for edge in map(models.dec, ("0.0001", "0.25", "0.5", "0.9999")):
            price = models.ladder_price(_shipped(models), edge, day)
            assert models.risk_score(_shipped(models), price, day) == edge
        below = models.ladder_price(_shipped(models), models.dec("0.5"), day) * _d(
            "0.99999"
        )
        assert models.risk_score(_shipped(models), below, day) == models.dec("0.5")
    day = date(2010, 1, 1)
    while day < date(2028, 3, 28):
        upper, lower = models.bounds(_shipped(models), day)
        assert upper > 0 > lower
        day += timedelta(days=97)


def test_a_cent_moves_the_risk_value_by_less_than_half_a_step_from_march_2014(models):
    # Rounding a ladder price up adds less than 0.01 USD. The smallest rise of the price that
    # moves the unrounded risk value by 0.00005 is the one at risk 0; it is larger on every date.
    day, last, rises = date(2014, 3, 1), date(2028, 3, 27), []
    while day <= last:
        trend, upper, lower = models._parts(_shipped(models), day)
        step = TC.multiply(_d("0.00005"), TC.subtract(upper, lower))
        lowest = TC.exp(TC.add(trend, lower))
        rises.append(TC.multiply(lowest, TC.subtract(TC.exp(step), _d("1"))))
        day += timedelta(days=1)
    assert len(rises) == 5141 and min(rises) == rises[0]
    assert _floor(rises[0], 6) == _d("0.010673") and min(rises) > _d("0.01")


def test_reference_value_uses_the_unrounded_deviation_and_changes_no_proposal(
    skill, models
):
    closes = [models.dec("100")] * 1399 + [models.dec("104.37")]
    found = models.reference_values(closes, "-0.413080554", "2.598515278")
    assert [_f(value) for value in found] == ["0.0427", "0.1514"]
    rounded = TC.divide(_d("0.0427") - _d("-0.413080554"), _d("3.011595832"))
    assert _f(_even(rounded, 4)) == "0.1513"
    closes = [models.dec("100")] * 1399 + [models.dec("104.57")]
    low, high = SHIPPED_ASSET["lo"], SHIPPED_ASSET["hi"]
    found = models.reference_values(closes, low, high)
    assert [_f(value) for value in found] == ["0.0447", "0.1517"]
    rounded = TC.divide(_d("0.0447") - _d(low), _d(high) - _d(low))
    assert _f(_even(rounded, 4)) == "0.1518"
    other = _band()
    for row in other["prices"][:-1]:
        row["close"] = "20000.00"
    first, second = _run(skill, _band()), _run(skill, other)
    assert first["reference_values"] != second["reference_values"]
    for result in (first, second):
        del result["reference_values"], result["proposal_digest"]
    assert first == second


def _drop_series(models, top, half):
    """Daily closes through a halving window: a top, then a close at half of it."""
    start = date(2024, 4, 20)
    rows = [(start + timedelta(days=j), models.dec("70000")) for j in range(400)]
    rows[100] = (rows[100][0], models.dec(top))
    rows[300] = (rows[300][0], models.dec(half))
    return rows


def test_recalibration_caveat_fires_only_for_a_window_without_a_counted_top(
    skill, models
):
    without = [date(2013, 12, 4), date(2017, 12, 20), date(2021, 10, 20)]
    due = models.recalibration_due
    assert due(without, _drop_series(models, "120000", "60000"))
    assert not due(without, _drop_series(models, "120000", "60000.01"))
    with_top = without + [date(2025, 8, 13)]
    assert not due(with_top, _drop_series(models, "120000", "60000"))
    tops = [date.fromisoformat(t["date"]) for t in SHIPPED_ASSET["counted_tops"]]
    assert not due(tops, _drop_series(models, "120000", "1000"))
    request = _band()
    request["prices"][500]["close"] = "900000.00"
    assert "MODEL_RECALIBRATION_DUE" not in _run(skill, request)["caveats"]


def test_epoch_counts_past_halvings_on_or_before_the_date(models):
    days = (
        "2012-11-27 2012-11-28 2016-07-09 2020-05-10 2020-05-11 2024-04-20 2027-06-16"
    )
    epochs = [models.epoch(date.fromisoformat(day)) for day in days.split()]
    assert epochs == [0, 1, 2, 2, 3, 4, 4]
    assert models.next_halving(0) == date(2012, 11, 28)
    assert models.next_halving(4) == date(2028, 4, 15)


def _context_state():
    context = getcontext()
    fields = (context.prec, context.rounding, context.Emin, context.Emax)
    return fields + (
        context.capitals,
        context.clamp,
        dict(context.traps),
        dict(context.flags),
    )


def test_thread_decimal_context_is_unchanged_by_each_action(skill):
    for name in PARAMS_FIXTURES:
        before = _context_state()
        assert _run(skill, _fixture(name))["status"] == "completed"
        assert _context_state() == before


# A child process that runs every request read from standard input and writes one
# canonical output per line. It opens no file. With the argument "altered" it changes
# the host's decimal contexts before it imports the skill.
CHILD = r"""
import decimal
import json
import sys

if sys.argv[1] == "altered":
    for context in (decimal.DefaultContext, decimal.getcontext()):
        context.Emax = 2
        context.capitals = 0
        context.traps[decimal.Inexact] = True
        context.traps[decimal.Rounded] = True

from skills.finance.risk_band_dca_planner.skill import RiskBandDcaPlannerSkill

skill = RiskBandDcaPlannerSkill()
for request in json.loads(sys.stdin.buffer.read().decode("utf-8")):
    try:
        output = skill.execute(request)
    except Exception as error:
        output = {"raised": type(error).__name__}
    text = json.dumps(
        output, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
        allow_nan=False,
    )
    sys.stdout.buffer.write(text.encode("utf-8") + b"\n")
"""


def _in_child(requests, mode, seed):
    environment = dict(os.environ, PYTHONPATH=REPOSITORY_ROOT, PYTHONHASHSEED=seed)
    command = [sys.executable, "-B", "-c", CHILD, mode]
    data = json.dumps(requests).encode("ascii")
    child = subprocess.run(
        command,
        input=data,
        env=environment,
        capture_output=True,
        check=False,
        timeout=120,
    )
    assert child.returncode == 0, child.stderr.decode("utf-8", "replace")
    return child.stdout


def _child_requests():
    requests = [_fixture(name) for name in PARAMS_FIXTURES]
    return requests + [_fixture(name)["request"] for name in ERROR_FIXTURES]


def _expected_lines(skill, requests):
    """One canonical output per line; the first requests complete, the others fail."""
    results = [skill.execute(request) for request in requests]
    states = ["completed"] * len(PARAMS_FIXTURES) + ["error"] * len(ERROR_FIXTURES)
    assert [result["status"] for result in results] == states
    return b"".join(_canonical(r).encode("utf-8") + b"\n" for r in results)


def test_results_do_not_depend_on_the_host_decimal_context(skill):
    requests = _child_requests()
    plain = _in_child(requests, "plain", "0")
    assert _in_child(requests, "altered", "0") == plain
    assert plain == _expected_lines(skill, requests)


IMPORTS = {"datetime", "decimal", "hashlib", "json", "re", "typing"}
IMPORTS.add("skill_assay.core.base_skill")
UNICODE_METHODS = set(
    """lower upper casefold title swapcase capitalize isdigit isnumeric isalpha isalnum
    isdecimal isspace isupper islower splitlines""".split()
)
CLOCK = set(
    """now today utcnow time perf_counter monotonic strftime strptime fromisoformat
    fromtimestamp isocalendar""".split()
)
CONTEXT_NAMES = set(
    "getcontext setcontext localcontext DefaultContext BasicContext ExtendedContext".split()
)
SHADOWED = set(
    "credits license help exit quit copyright type format input vars".split()
)


def _own(module):
    return module == PACKAGE or (module or "").startswith(PACKAGE + ".")


def _bound_names(node):
    if isinstance(node, (ast.Name, ast.Attribute)) and isinstance(node.ctx, ast.Store):
        yield node.id if isinstance(node, ast.Name) else node.attr
    elif isinstance(node, ast.arg):
        yield node.arg
    elif isinstance(node, (ast.FunctionDef, ast.ClassDef)):
        yield node.name


def _call_problems(node):
    func, keywords, problems = node.func, {k.arg for k in node.keywords}, []
    if isinstance(func, ast.Name) and func.id == "Decimal":
        problems.append("Decimal() construction")
    if isinstance(func, ast.Name) and func.id == "format":
        literal = len(node.args) == 2 and isinstance(node.args[1], ast.Constant)
        if not literal or node.args[1].value != "f":
            problems.append("format() without the f type")
    if not isinstance(func, ast.Attribute):
        return problems
    if func.attr in ("quantize", "to_integral_value") and "context" not in keywords:
        problems.append(f"{func.attr} without a context")
    if func.attr in ("format", "format_map") and isinstance(func.value, ast.Constant):
        problems.append("str.format")
    if isinstance(func.value, ast.Name) and func.value.id == "re":
        flags = [ast.dump(a) for a in node.args + [k.value for k in node.keywords]]
        if not any("attr='ASCII'" in flag for flag in flags):
            problems.append(f"re.{func.attr} without re.ASCII")
    if func.attr in {"split", "strip", "lstrip", "rstrip"} and not node.args:
        problems.append(f"{func.attr}() without an argument")
    if func.attr in UNICODE_METHODS:
        problems.append(func.attr)
    return problems


def _source_problems(tree):
    """The source rules this test checks, as a list of problems found in one module."""
    problems = []
    for node in ast.walk(tree):
        problems += [
            f"shadows {name}" for name in _bound_names(node) if name in SHADOWED
        ]
        if isinstance(node, ast.Constant) and isinstance(node.value, (float, complex)):
            problems.append("float constant")
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Pow):
            problems.append("power")
        if isinstance(node, ast.Name) and node.id in {"float", "open", "math"}:
            problems.append(node.id)
        name = node.id if isinstance(node, ast.Name) else getattr(node, "attr", None)
        if name in CONTEXT_NAMES:
            problems.append(f"thread context {name}")
        if isinstance(node, ast.Attribute) and node.attr in CLOCK:
            problems.append(node.attr)
        if isinstance(node, ast.ImportFrom) and node.module == "decimal":
            if any(a.name == "Decimal" or a.asname for a in node.names):
                problems.append("decimal import")
        if isinstance(node, ast.ImportFrom) and node.module == "datetime":
            if len(node.names) != 1 or node.names[0].name not in ("date", "timedelta"):
                problems.append("datetime import")
            elif node.names[0].asname:
                problems.append("datetime alias")
        if isinstance(node, (ast.Import, ast.ImportFrom)) and not getattr(
            node, "level", 0
        ):
            names = [a.name for a in node.names]
            names = names if isinstance(node, ast.Import) else [node.module]
            problems += [
                f"import {n}" for n in names if n not in IMPORTS and not _own(n)
            ]
        if isinstance(node, ast.Call):
            problems += _call_problems(node)
    return problems


def _tree(name):
    with open(os.path.join(BUNDLE_DIR, name), "r", encoding="utf-8") as handle:
        return ast.parse(handle.read())


@pytest.mark.parametrize("name", RUNTIME)
def test_runtime_source_follows_the_decimal_date_and_text_rules(name):
    assert _source_problems(_tree(name)) == []


def test_runtime_imports_are_exactly_the_declared_modules_and_json_serves_the_digest():
    imported = set()
    for name in RUNTIME:
        tree = _tree(name)
        found = {
            a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names
        }
        imported |= found | {
            n.module
            for n in ast.walk(tree)
            if isinstance(n, ast.ImportFrom) and not _own(n.module)
        }
        users = {
            getattr(outer, "name", "module")
            for outer in tree.body
            for node in ast.walk(outer)
            if isinstance(node, ast.Name) and node.id in ("json", "hashlib")
        }
        digest = name == "proposal.py"
        assert users == ({"digest"} if digest else set())
        assert ({"json", "hashlib"} & found) == (
            {"json", "hashlib"} if digest else set()
        )
    assert imported == IMPORTS
    with open(os.path.join(BUNDLE_DIR, "__init__.py"), "r", encoding="utf-8") as handle:
        assert handle.read() == ""


SOURCE_CONTROLS = """
x = 1.5 | float constant
y = float(x) | float
import math | import math
z = a ** b | power
from datetime import datetime | datetime import
from datetime import date as day | datetime alias
from decimal import Decimal as D | decimal import
d = date.fromisoformat(s) | fromisoformat
t = clock.today() | today
h = open(p) | open
c = decimal.getcontext() | thread context getcontext
v = Decimal(s) | Decimal() construction
q = v.quantize(e, rounding=r) | quantize without a context
w = format(v, '.2f') | format() without the f type
m = re.sub('a', 'b', s) | re.sub without re.ASCII
w = s.split() | split() without an argument
u = s.casefold() | casefold
k = '{}'.format(v) | str.format
type = 1 | shadows type
def f(format): pass | shadows format
"""


@pytest.mark.parametrize("line", SOURCE_CONTROLS.strip().split("\n"))
def test_source_rules_flag_their_positive_controls(line):
    snippet, problem = line.split(" | ")
    assert problem in _source_problems(ast.parse(snippet))


def test_figures_are_rendered_without_an_exponent_or_a_signed_zero(skill, models):
    pairs = (
        """1E-8 0.00000001 0E-8 0.00000000 1E+2 100 12345678901234E+1 123456789012340
    -0.0000 0.0000""".split()
    )
    assert len(pairs) == 10
    for text, expected in zip(pairs[::2], pairs[1::2]):
        assert models.text(models.dec(text)) == expected
    request = _band()
    for row in request["prices"][:-1]:
        row["close"] = "76500.01"
    deviation = _run(skill, request)["reference_values"]["ma1400_log_deviation"]
    assert deviation == "0.0000"


# --------------------------------------------------------------------------
# Plan 1 (band table) and plan 2 (cycle take-profit) outcomes
# --------------------------------------------------------------------------


PROPOSALS = _table(
    """
amount_rounded_down_in_usd | band | {"plan.buy_caps": {}, "plan.quote_currency": "USD", "plan.base_amount": "10.01",
  "bands[0].multiplier": "1.5"} | {"proposed_amount": "15.01"}
amount_rounded_down_in_jpy | band | {"plan.buy_caps": {}, "plan.base_amount": "1001", "bands[0].multiplier": "1.5"}
  | {"proposed_amount": "1501"}
buy_cut_codes_in_cut_order | band | {"plan.buy_caps": {"per_period": "50000", "rolling_30d": "200000"},
  "ledger[0].amount": "160000"} | {"proposed_amount": "40000", "buy_caps_applied": ["PER_PERIOD_CAP",
  "ROLLING_30D_CAP"], "explanation[2]": "Cut by PER_PERIOD_CAP.", "explanation[3]": "Cut by ROLLING_30D_CAP."}
rolling_cap_counts_a_buy_29_days_back | band | {"plan.buy_caps": {"rolling_30d": "70000"}, "ledger": [{"date":
  "2026-10-05", "side": "buy", "amount": "20000"}, {"date": "2026-11-01", "side": "sell", "quantity": "0.1"}]}
  | {"proposed_amount": "50000", "buy_caps_applied": ["ROLLING_30D_CAP"]}
rolling_cap_ignores_a_buy_30_days_back | band | {"plan.buy_caps": {"rolling_30d": "70000"}, "ledger": [{"date":
  "2026-10-04", "side": "buy", "amount": "20000"}]} | {"proposed_amount": "60000", "buy_caps_applied": []}
multiplier_zero_buys_nothing | band | {"bands[0].multiplier": "0"} | {"proposed_amount": "0",
  "buy_caps_applied": [], "caveats": [], "explanation[1]": "Proposed buy: 0 JPY.", "#explanation": 3}
sale_cut_codes_in_cut_order | sell | {"bands[4].fraction": "0.50", "plan.sell_rules": {"max_fraction_per_period":
  "0.10", "min_holding": "0.48"}} | {"proposed_sell_quantity": "0.02000000", "sell_rules_applied":
  ["MAX_FRACTION_PER_PERIOD", "MIN_HOLDING"], "explanation[2]": "Cut by MAX_FRACTION_PER_PERIOD.",
  "explanation[3]": "Cut by MIN_HOLDING."}
hold_band_proposes_no_amount | hold | {} | {"band": "0.50-0.70", "side": "hold", "caveats": ["HOLD_BY_BAND"],
  "!proposed_amount": 0, "!proposed_sell_quantity": 0, "!buy_caps_applied": 0, "!sell_rules_applied": 0,
  "!multiplier": 0, "!sell_fraction": 0, "#explanation": 2}
used_up_rolling_cap_with_min_order_has_no_minimum_code | band | {"plan.buy_caps": {"rolling_30d": "200000",
  "min_order": "1000"}, "ledger[0].amount": "200000"} | {"proposed_amount": "0", "buy_caps_applied":
  ["ROLLING_30D_CAP"], "caveats": [], "explanation[1]": "Proposed buy: 0 JPY.", "explanation[2]":
  "Cut by ROLLING_30D_CAP.", "#explanation": 4}
core_holding_cuts_the_sale_to_zero_without_the_minimum_code | sell | {"holdings": "0.20000000",
  "plan.sell_rules": {"min_holding": "0.2", "min_quantity": "0.0001"}} | {"proposed_sell_quantity": "0.00000000",
  "sell_rules_applied": ["MIN_HOLDING"], "caveats": ["SELL_SIGNAL_HIGH_RISK", "TAX_NOT_ASSESSED"],
  "explanation[1]": "Proposed sale: 0.00000000 BTC.", "explanation[2]": "Cut by MIN_HOLDING.", "#explanation": 4}
buy_rounding_down_to_zero_has_no_minimum_code | band | {"plan.buy_caps": {"min_order": "1"},
  "plan.quote_currency": "USD", "plan.base_amount": "0.01", "bands[0].multiplier": "0.5", "ledger": []}
  | {"proposed_amount": "0.00", "buy_caps_applied": [], "caveats": [], "explanation[1]": "Proposed buy: 0.00 USD.",
  "#explanation": 3}
buy_just_below_min_order_is_cut | band | {"plan.buy_caps": {"min_order": "60001"}} | {"proposed_amount": "0",
  "buy_caps_applied": ["MIN_ORDER"], "caveats": ["BELOW_MINIMUM_ORDER"], "explanation[1]": "Proposed buy: 0 JPY.",
  "explanation[2]": "Cut by MIN_ORDER.", "#explanation": 4}
sale_just_below_min_quantity_is_cut | sell | {"plan.sell_rules": {"min_quantity": "0.05000001"}}
  | {"proposed_sell_quantity": "0.00000000", "sell_rules_applied": ["MIN_QUANTITY"], "caveats":
  ["SELL_SIGNAL_HIGH_RISK", "BELOW_MINIMUM_ORDER", "TAX_NOT_ASSESSED"], "explanation[1]":
  "Proposed sale: 0.00000000 BTC.", "explanation[2]": "Cut by MIN_QUANTITY.", "#explanation": 4}
band_label_and_ladder_use_the_edges_as_written | band | {"plan.band_actions": [{"from": "0", "to": "0.3",
  "side": "buy", "multiplier": "2"}, {"from": "0.3", "to": "0.7000", "side": "hold"}, {"from": "0.7000",
  "to": "1", "side": "sell", "fraction": "0.1"}]} | {"band": "0-0.3", "multiplier": "2", "risk_ladder[0].risk": "0.3",
  "risk_ladder[1].risk": "0.7000", "#risk_ladder": 2}
risk_of_one_falls_in_the_last_band | band | {"prices[-1].close": "9000000.00"} | {"risk_score": "1.0000",
  "band": "0.85-1.00"}
band_lookup_uses_the_rounded_risk | band | {"prices[-1].close": "77122.51"} | {"risk_score": "0.3000",
  "band": "0.30-0.50", "proposed_amount": "30000"}
second_buy_band | band | {"prices[-1].close": "85000.00"} | {"band": "0.30-0.50", "proposed_amount": "30000",
  "explanation[1]": "Proposed buy: 30000 JPY."}
first_sell_band | band | {"prices[-1].close": "115000.00"} | {"band": "0.70-0.85", "sell_fraction": "0.05",
  "proposed_sell_quantity": "0.02500000", "explanation[1]": "Proposed sale: 0.02500000 BTC."}
sale_of_one_hundred_millionth | sell | {"holdings": "0.00000010", "plan.sell_rules": "<drop>"}
  | {"proposed_sell_quantity": "0.00000001", "explanation[1]": "Proposed sale: 0.00000001 BTC."}
previous_day_price_is_flagged | band | {"as_of": "2026-11-04"} | {"as_of": "2026-11-04",
  "price_date": "2026-11-03", "caveats": ["PRICE_FROM_PREVIOUS_DAY"]}
caveats_in_registry_order_on_a_sale | sell | {"as_of": "2026-11-04", "plan.sell_rules": {"min_quantity":
  "0.05000001"}} | {"caveats": ["PRICE_FROM_PREVIOUS_DAY", "SELL_SIGNAL_HIGH_RISK", "BELOW_MINIMUM_ORDER",
  "TAX_NOT_ASSESSED"]}
caveats_in_registry_order_on_a_hold | hold | {"as_of": "2026-11-04"} | {"caveats": ["PRICE_FROM_PREVIOUS_DAY",
  "HOLD_BY_BAND"]}
caveats_in_registry_order_on_a_signal | signal | {"as_of": "2026-11-04"} | {"caveats": ["PRICE_FROM_PREVIOUS_DAY",
  "SELL_SIGNAL_HIGH_RISK", "HOLDINGS_NOT_SUPPLIED", "TAX_NOT_ASSESSED"]}
round_does_not_start_inside_the_deadline_window | idle | {"@on": ["2027-10-16", "9000000.00"]} | {"side": "buy",
  "proposed_amount": "30000", "round.progress": "no round", "round.phase": "idle", "round.rules_applied": []}
first_sale_of_a_round_has_no_spacing_code | idle | {"prices[-1].close": "9000000.00"} | {"round.rules_applied":
  ["SELL_PHASE_STARTED", "BASE_BUY_PAUSED"], "round.progress": "sale 1 of 10", "proposed_sell_quantity": "0.02850000"}
sale_waits_for_the_minimum_spacing | cycle | {"cs.last_sale_date": "2027-05-20"} | {"side": "buy",
  "round.progress": "waiting for sale 3 of 10", "round.rules_applied": ["MIN_DAYS_BETWEEN_SALES_NOT_MET"],
  "next_cycle_state.sales_done": 2, "round.host_adds_sale_proceeds": false}
sale_is_limited_by_the_holdings | cycle | {"holdings": "0.01000000"} | {"proposed_sell_quantity": "0.01000000",
  "round.rules_applied": ["MIN_DAYS_BETWEEN_SALES_MET", "SALE_LIMITED_BY_HOLDINGS", "BASE_BUY_PAUSED"]}
sale_cut_to_zero_by_empty_holdings | cycle | {"holdings": "0"} | {"side": "buy", "caveats": ["BELOW_MINIMUM_ORDER"],
  "round.rules_applied": ["MIN_DAYS_BETWEEN_SALES_MET", "SALE_LIMITED_BY_HOLDINGS"]}
last_sale_closes_the_sell_phase | cycle | {"cs.sales_done": 9} | {"round.progress": "sale 10 of 10",
  "round.phase": "buying_back", "round.rules_applied": ["MIN_DAYS_BETWEEN_SALES_MET", "BASE_BUY_PAUSED",
  "SELL_PHASE_CLOSED_ALL_SALES"]}
sell_phase_closed_by_a_buy_signal | cycle | {"prices[-1].close": "1000.00"} | {"round.rules_applied":
  ["SELL_PHASE_CLOSED_BUY_SIGNAL", "BUYBACK_BY_SIGNAL"], "buyback_amount": "195000", "proposed_amount": "225000",
  "base_amount": "30000", "round.progress": "buy-back 1 of 10"}
sell_phase_closed_at_the_epoch_end | cycle | {"prices[-1].close": "103776.15", "cs.round_epoch": 3,
  "cs.last_sale_date": "2024-03-01"} | {"round.rules_applied": ["SELL_PHASE_CLOSED_EPOCH_END", "BUYBACK_DEADLINE",
  "ROUND_DONE"], "buyback_amount": "1950000", "round.phase": "done", "round.progress": "buy-back (deadline)"}
sell_phase_closed_by_the_deadline | cycle | {"@on": ["2027-10-16", "110326.08"]} | {"round.rules_applied":
  ["SELL_PHASE_CLOSED_DEADLINE", "BUYBACK_DEADLINE"], "buyback_amount": "75000", "round.phase": "buying_back",
  "round.progress": "buy-back (deadline)", "explanation[2]": "Buy-back under the deadline rule: 75000 JPY."}
buyback_three_years_after_the_end_of_its_epoch | back | {"cs.round_epoch": 3, "cs.sales_done": 1, "tp.parts": 1,
  "cs.last_sale_date": "2023-09-20"} | {"round.rules_applied": ["BUYBACK_DEADLINE", "ROUND_DONE"], "buyback_amount":
  "4500000", "round.phase": "done", "round.progress": "buy-back (deadline)", "explanation[2]":
  "Buy-back under the deadline rule: 4500000 JPY."}
buyback_after_its_epoch_with_a_window_of_zero_weeks | back | {"cs.round_epoch": 3, "cs.last_sale_date": "2023-09-20",
  "tp.deadline_weeks_before_halving": 0} | {"round.rules_applied": ["BUYBACK_DEADLINE", "ROUND_DONE"],
  "explanation[2]": "Buy-back under the deadline rule: 4500000 JPY."}
sale_at_the_lowest_risk_value | sell | {"prices[-1].close": "1.00", "holdings": "1", "plan.sell_rules": {},
  "@sides": ["sell", "sell"]} | {"risk_score": "0.0000", "side": "sell", "proposed_sell_quantity": "0.10000000",
  "model_confidence": "high", "caveats": ["SELL_SIGNAL_HIGH_RISK", "TAX_NOT_ASSESSED"]}
buy_signal_closes_before_the_epoch_end | cycle | {"prices[-1].close": "1000.00", "cs.round_epoch": 3,
  "cs.last_sale_date": "2024-03-01"} | {"round.rules_applied": ["SELL_PHASE_CLOSED_BUY_SIGNAL", "BUYBACK_DEADLINE",
  "ROUND_DONE"]}
first_buyback_by_signal_is_a_part_of_the_total | back | {"prices[-1].close": "1000.00"} | {"buyback_amount":
  "450000", "proposed_amount": "480000", "round.progress": "buy-back 1 of 10", "round.rules_applied":
  ["BUYBACK_BY_SIGNAL"], "explanation[2]": "Buy-back 1 of 10: 450000 JPY.", "#explanation": 4,
  "next_cycle_state.buyback_waiting": "4050000", "next_cycle_state.buybacks_done": 1}
last_part_takes_all_the_waiting_money | back | {"prices[-1].close": "1000.00", "cs.buyback_waiting": "600000",
  "cs.buybacks_done": 9} | {"buyback_amount": "600000", "round.progress": "buy-back 10 of 10",
  "round.rules_applied": ["BUYBACK_BY_SIGNAL", "ROUND_DONE"], "round.phase": "done"}
part_is_capped_by_the_waiting_money | back | {"prices[-1].close": "1000.00", "cs.buyback_waiting": "100000",
  "cs.buybacks_done": 5} | {"buyback_amount": "100000", "round.phase": "done"}
deadline_code_appears_when_nothing_is_bought | back | {"cs.buyback_total": "25", "cs.buyback_waiting": "25",
  "@on": ["2027-10-16", "110326.08"]} | {"round.rules_applied": ["BUYBACK_DEADLINE"], "round.progress":
  "waiting for buy-back (deadline)", "buyback_amount": "0", "next_cycle_state.buybacks_done": 0, "#explanation": 3}
signal_code_appears_when_nothing_is_bought | back | {"prices[-1].close": "1000.00", "cs.buyback_total": "9",
  "cs.buyback_waiting": "9"} | {"round.rules_applied": ["BUYBACK_BY_SIGNAL"], "round.progress":
  "waiting for buy-back 1 of 10", "#explanation": 3}
no_code_between_the_thresholds | back | {"prices[-1].close": "103776.15"} | {"round.rules_applied": [],
  "round.progress": "waiting for buy-back 1 of 10", "round.phase": "buying_back"}
deadline_with_one_period_left_takes_all | back | {"@on": ["2028-03-20", "110326.08"], "plan.cadence": "monthly"}
  | {"buyback_amount": "4500000", "round.phase": "done", "round.rules_applied": ["BUYBACK_DEADLINE", "ROUND_DONE"],
  "explanation[2]": "Buy-back under the deadline rule: 4500000 JPY."}
no_deadline_rule_on_the_day_before_the_window | back | {"@on": ["2027-10-15", "110326.08"]} | {"round.rules_applied":
  [], "round.progress": "waiting for buy-back 1 of 10", "#explanation": 3}
deadline_rule_on_the_first_day_of_the_window | back | {"@on": ["2027-10-16", "110326.08"]} | {"round.rules_applied":
  ["BUYBACK_DEADLINE"], "buyback_amount": "173076", "explanation[1]": "Proposed buy: 203076 JPY.", "explanation[2]":
  "Buy-back under the deadline rule: 173076 JPY.", "#explanation": 4}
deadline_rule_comes_before_a_buy_signal | back | {"@on": ["2027-10-16", "1000.00"]} | {"risk_score": "0.0000",
  "round.rules_applied": ["BUYBACK_DEADLINE"], "buyback_amount": "173076", "round.progress": "buy-back (deadline)",
  "explanation[2]": "Buy-back under the deadline rule: 173076 JPY."}
deadline_amount_has_the_decimals_of_its_currency | back | {"@on": ["2027-10-16", "110326.08"],
  "plan.quote_currency": "USD", "plan.base_amount": "10.00", "cs.buyback_total": "100.00", "cs.buyback_waiting":
  "100.00"} | {"buyback_amount": "3.84", "explanation[2]": "Buy-back under the deadline rule: 3.84 USD."}
zero_weeks_on_the_day_before_the_halving | back | {"@on": ["2024-04-19", "70000.00"], "cs.round_epoch": 3,
  "cs.last_sale_date": "2023-09-20", "tp.deadline_weeks_before_halving": 0} | {"round.rules_applied": [],
  "round.progress": "waiting for buy-back 1 of 10", "#explanation": 3}
zero_weeks_on_the_day_of_the_halving | back | {"@on": ["2024-04-20", "70000.00"], "cs.round_epoch": 3,
  "cs.last_sale_date": "2023-09-20", "tp.deadline_weeks_before_halving": 0} | {"round.rules_applied":
  ["BUYBACK_DEADLINE", "ROUND_DONE"], "explanation[2]": "Buy-back under the deadline rule: 4500000 JPY."}
zero_weeks_on_the_day_after_the_halving | back | {"@on": ["2024-04-21", "70000.00"], "cs.round_epoch": 3,
  "cs.last_sale_date": "2023-09-20", "tp.deadline_weeks_before_halving": 0} | {"round.rules_applied":
  ["BUYBACK_DEADLINE", "ROUND_DONE"], "explanation[2]": "Buy-back under the deadline rule: 4500000 JPY."}
round_done_this_epoch | done | {"prices[-1].close": "9000000.00"} | {"round": {"phase": "done", "progress":
  "round done", "rules_applied": ["NO_ROUND_THIS_EPOCH"], "host_adds_sale_proceeds": false}, "side": "buy",
  "proposed_amount": "30000"}
new_epoch_resets_without_a_code | done | {"prices[-1].close": "9000000.00", "cs.round_epoch": 3,
  "cs.last_sale_date": "2023-01-04"} | {"round.rules_applied": ["SELL_PHASE_STARTED", "BASE_BUY_PAUSED"],
  "round.progress": "sale 1 of 10", "explanation[2]":
  "Take-profit sale 1 of 10; the base buy of 30000 JPY is paused for the buy-back.", "next_cycle_state":
  {"round_epoch": 4, "phase": "selling", "reference_holding": "0.57000000", "sales_done": 1, "last_sale_date":
  "2027-06-16", "buyback_total": "30000", "buyback_waiting": "30000", "buybacks_done": 0}}
no_new_round_while_buyback_money_waits | back | {"prices[-1].close": "9000000.00"} | {"round.rules_applied": [],
  "side": "buy", "round.phase": "buying_back"}
first_sale_rounding_to_zero_keeps_the_round_idle | idle | {"prices[-1].close": "9000000.00",
  "holdings": "0.00000010"} | {"round.rules_applied": ["NO_HOLDINGS_TO_SELL"], "caveats": ["BELOW_MINIMUM_ORDER"],
  "round.phase": "idle", "round.progress": "no round"}
zero_holdings_start_nothing_without_a_caveat | idle | {"prices[-1].close": "9000000.00", "holdings": "0"}
  | {"round.rules_applied": ["NO_HOLDINGS_TO_SELL"], "caveats": []}
round_of_one_part | idle | {"prices[-1].close": "9000000.00", "tp.parts": 1} | {"round.rules_applied":
  ["SELL_PHASE_STARTED", "BASE_BUY_PAUSED", "SELL_PHASE_CLOSED_ALL_SALES"], "round.phase": "buying_back"}
waiting_for_the_next_sale | cycle | {"prices[-1].close": "103776.15"} | {"round.progress":
  "waiting for sale 3 of 10", "round.phase": "selling", "explanation[1]": "Proposed buy: 30000 JPY.",
  "#explanation": 3}
buy_at_cap | band | {"caps.per_period": "60000", "ledger": []} | {"proposed_amount": "60000", "#buy_caps_applied": 0}
buy_at_room | band | {"caps.rolling_30d": "60000", "ledger": []} | {"proposed_amount": "60000", "#buy_caps_applied": 0}
buy_at_minimum | band | {"caps.min_order": "60000", "ledger": []} | {"proposed_amount": "60000", "#buy_caps_applied": 0}
sale_down_to_the_core_holding | sell | {"holdings": "1", "plan.sell_rules": {"min_holding": "0.90"}}
  | {"proposed_sell_quantity": "0.10000000", "#sell_rules_applied": 0}
sale_at_min_quantity | sell | {"holdings": "1", "plan.sell_rules": {"min_quantity": "0.10"}}
  | {"proposed_sell_quantity": "0.10000000", "#sell_rules_applied": 0}
sell_phase_closes_at_the_buy_threshold_itself | cycle | {"prices[-1].close": "103776.15", "tp.buy_threshold": "0.50"}
  | {"risk_score": "0.5000", "round.rules_applied": ["SELL_PHASE_CLOSED_BUY_SIGNAL", "BUYBACK_BY_SIGNAL"],
  "buyback_amount": "195000"}
buyback_at_the_buy_threshold_itself | back | {"prices[-1].close": "103776.15", "tp.buy_threshold": "0.50"}
  | {"risk_score": "0.5000", "round.rules_applied": ["BUYBACK_BY_SIGNAL"], "buyback_amount": "450000"}
sale_of_exactly_the_holdings_is_not_limited | cycle | {"holdings": "0.03000000"} | {"proposed_sell_quantity":
  "0.03000000", "round.rules_applied": ["MIN_DAYS_BETWEEN_SALES_MET", "BASE_BUY_PAUSED"]}
round_starts_with_a_sale_of_one_hundred_millionth | idle | {"holdings": "0.00000020"}
  | {"proposed_sell_quantity": "0.00000001", "round.progress": "sale 1 of 10"}
no_round_between_the_thresholds | idle | {"prices[-1].close": "103776.15"} | {"round.progress": "no round",
  "round.phase": "idle", "round.rules_applied": []}
""",
    True,
)


@pytest.mark.parametrize("name", sorted(PROPOSALS))
def test_proposal_outcome(skill, name):
    builder, changes, expected = PROPOSALS[name]
    result = _run(skill, _make(builder, changes))
    _check(result, expected)
    assert result["approval_state"] == "awaiting_user_approval"
    own = SIDE_KEYS[result["plan_type"], result["side"]]
    assert set(result) == RESULT_KEYS | own
    assert result["explanation"] == _lines(result, _make(builder, changes)["plan"])
    if "round" in result:
        assert result["round"]["phase"] == result["next_cycle_state"]["phase"]
        assert result["round"]["host_adds_sale_proceeds"] is (result["side"] == "sell")
    if result["side"] == "sell":
        assert {"SELL_SIGNAL_HIGH_RISK", "TAX_NOT_ASSESSED"} <= set(result["caveats"])
    assert result["caveats"] == [code for code in CAVEATS if code in result["caveats"]]


def test_round_starts_at_the_sell_threshold_outside_the_deadline_window(skill):
    threshold = _run(skill, _cycle())["risk_ladder"][1]["price"]
    result = _run(skill, _cycle(threshold, **IDLE))
    assert result["risk_score"] == "0.8500"
    assert result["round"]["rules_applied"] == ["SELL_PHASE_STARTED", "BASE_BUY_PAUSED"]
    state = dict(IDLE, phase="selling", reference_holding="0.57000000", sales_done=1)
    state.update(round_epoch=4, last_sale_date="2027-06-16")
    state.update(buyback_total="30000", buyback_waiting="30000")
    assert result["next_cycle_state"] == state


def test_generated_band_table_proposals_keep_their_bounds(skill):
    for multiplier in ("0", "0.5", "1.0", "2.0", "5"):
        for cap in (None, "0", "1000", "45000"):
            for rolling, spent in ((None, "1"), ("70000", "1"), ("70000", "69999")):
                caps = {"per_period": cap, "rolling_30d": rolling}
                caps = {key: value for key, value in caps.items() if value}
                request = _put(
                    _band(), "plan.buy_caps", caps, "ledger[0].amount", spent
                )
                request = _put(request, "bands[0].multiplier", multiplier)
                amount = _d(_run(skill, request)["proposed_amount"])
                assert 0 <= amount <= _d("30000") * _d(multiplier)
                assert amount <= _d(cap or "1e9") and amount == _even(amount, 0)
                assert amount <= _d(rolling or "1e9") - _d(spent)
    for held in ("0", "0.00000003", "0.5", "7.12345678"):
        for fraction in ("0.0001", "0.10", "0.50"):
            for rules in (
                {},
                {"max_fraction_per_period": "0.05"},
                {"min_holding": "0.4"},
            ):
                if _d(rules.get("min_holding", "0")) > _d(held):
                    continue
                request = _band("130000.00", holdings=held)
                _put(request, "bands[4].fraction", fraction, "plan.sell_rules", rules)
                quantity = _d(_run(skill, request)["proposed_sell_quantity"])
                share = min(_d(fraction), _d(rules.get("max_fraction_per_period", "1")))
                assert 0 <= quantity <= _d(held) * share
                core = _d(rules.get("min_holding", "0"))
                assert quantity == 0 or _d(held) - quantity >= core
    for close in ("60000.00", "85000.00", "100000.00", "115000.00", "130000.00", HIGH):
        result = _run(skill, _band(close))
        if result["side"] != "buy":
            assert "proposed_amount" not in result and "base_amount" not in result
        if result["side"] != "sell":
            assert (
                "proposed_sell_quantity" not in result and "sell_fraction" not in result
            )


def _state_requests():
    """Requests over the phases, closes and holdings, with large counters and limits."""
    for state in (IDLE, {}, BACK, DONE, dict(BACK, buybacks_done=10000)):
        for close in (HIGH, LOW, MID["2027-06-16"]):
            for holdings in ("0", "0.00000010", "0.57000000"):
                yield dict(_cycle(close, **state), holdings=holdings)
    yield _cycle(buyback_total=LIMIT, buyback_waiting=LIMIT)
    yield _put(_cycle(), "plan.base_amount", "99999999999999")
    for day in ("2027-10-16", "2028-03-20"):
        yield _on(_cycle(**BACK), day, MID["2027-10-16"])
        yield _on(_cycle(), day, LOW)


def test_returned_state_satisfies_the_state_rules(skill):
    count = 0
    for request in _state_requests():
        result = _run(skill, request)
        assert result["status"] == "completed", result
        again = dict(request, cycle_state=result["next_cycle_state"])
        assert _run(skill, again)["status"] == "completed"
        count += 1
    assert count == 51
    for request in _propose_fixtures():
        if "cycle_state" in request:
            again = dict(request, cycle_state=_run(skill, request)["next_cycle_state"])
            assert _run(skill, again)["status"] == "completed"
    big = _run(skill, _cycle(LOW, **dict(BACK, buybacks_done=10000)))
    assert big["round"]["progress"] == "buy-back 10001 of 10"
    assert big["buyback_amount"] == "450000"


def test_cadence_periods_count_to_the_halving_and_clamp_the_day_to_the_month_end():
    from . import plans

    start, stop = date(2027, 10, 20), date(2028, 4, 15)
    cadences = ("daily", "weekly", "biweekly", "monthly")
    assert [plans.cadence_periods(start, stop, c) for c in cadences] == [178, 26, 13, 6]
    assert plans.cadence_periods(stop, stop, "weekly") == 0
    assert plans.cadence_periods(date(2028, 1, 31), stop, "monthly") == 3
    assert plans.cadence_periods(date(2027, 1, 31), date(2027, 4, 30), "monthly") == 3
    assert plans.cadence_periods(date(2027, 1, 31), date(2027, 5, 1), "monthly") == 4
    ends = [plans.add_months(date(year, 1, 31), 1) for year in (2027, 2028)]
    assert ends == [date(2027, 2, 28), date(2028, 2, 29)]


# --------------------------------------------------------------------------
# Digest and confirm
# --------------------------------------------------------------------------


def _propose_fixtures():
    return [_fixture(n) for n in PARAMS_FIXTURES if _fixture(n)["action"] == "propose"]


def test_digest_is_the_sha256_of_the_canonical_result_and_covers_the_figures(skill):
    for request in _propose_fixtures():
        result = _run(skill, request)
        body = dict(result)
        del body["proposal_digest"], body["approval_state"]
        text = json.dumps(
            body, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        )
        assert (
            hashlib.sha256(text.encode("utf-8")).hexdigest()
            == result["proposal_digest"]
        )
    changed = [_band(), _band(as_of="2026-11-04"), _band("76500.01")]
    changed.append(_put(_band(), "plan.base_amount", "30001"))
    assert len({_run(skill, r)["proposal_digest"] for r in changed}) == 4


def test_digest_of_another_deadline_line_is_refused_for_both_decisions(skill):
    inside = {"@on": ["2027-10-16", MID["2027-10-16"]]}
    after = {"cs.round_epoch": 3, "cs.last_sale_date": "2023-09-20"}
    right = "Buy-back under the deadline rule: "
    for changes in (inside, after):
        request = _make("back", changes)
        proposal = _run(skill, request)
        assert proposal["explanation"][2].startswith(right)
        body = dict(proposal)
        digest = body.pop("proposal_digest")
        del body["approval_state"]
        assert hashlib.sha256(_canonical(body).encode("utf-8")).hexdigest() == digest
        line = proposal["explanation"][2].replace(
            right, "Buy-back before the deadline: "
        )
        body["explanation"] = [*body["explanation"][:2], line, *body["explanation"][3:]]
        other = hashlib.sha256(_canonical(body).encode("utf-8")).hexdigest()
        assert other != digest
        for decision in ("approve", "reject"):
            record = _approve(skill, request, decision=decision)
            assert record["proposal_digest"] == digest
            result = _run(skill, _confirm(request, other, decision=decision))
            _err(
                result,
                "APPROVAL_DIGEST_MISMATCH",
                *ERROR_DETAILS["APPROVAL_DIGEST_MISMATCH"],
            )
        # An error of an earlier check still comes first, with either digest.
        for value in (digest, other):
            result = _run(skill, _confirm(request, value, user_quantity="0.1"))
            assert result["error"]["code"] == "APPROVAL_INCOMPLETE"


def test_a_round_after_a_finished_one_has_the_digest_of_a_first_round(skill):
    first = _run(skill, _make("idle", {"prices[-1].close": "9000000.00"}))
    for sales, buybacks in ((7, 3), (10, 10)):
        changes = {"prices[-1].close": "9000000.00", "cs.round_epoch": 3}
        changes.update({"cs.sales_done": sales, "cs.buybacks_done": buybacks})
        again = _run(
            skill, _make("done", dict(changes, **{"cs.last_sale_date": "2023-01-04"}))
        )
        assert again["round"]["progress"] == "sale 1 of 10"
        assert again["explanation"][2].startswith("Take-profit sale 1 of 10;")
        assert again["next_cycle_state"]["sales_done"] == 1
        assert again == first


ORDER_KEYS = set(
    """symbol pair order_type limit_price price_limit time_in_force account account_id
    exchange quantity amount""".split()
)


def _keys(value):
    if isinstance(value, dict):
        for key, inner in value.items():
            yield key
            yield from _keys(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from _keys(inner)


def test_every_proposal_awaits_approval_and_no_output_is_shaped_as_an_order(skill):
    requests = _propose_fixtures() + list(_state_requests())
    requests += [_band(close) for close in ("60000.00", "100000.00", "130000.00", HIGH)]
    for request in requests:
        result = _run(skill, request)
        assert result["approval_state"] == "awaiting_user_approval"
        assert not set(_keys(result)) & ORDER_KEYS
    for name in PARAMS_FIXTURES:
        result = _run(skill, _fixture(name))
        assert result["status"] == "completed" and not set(_keys(result)) & ORDER_KEYS


def test_confirm_runs_the_propose_checks_binds_the_digest_and_keeps_the_side(skill):
    requests = [_band(), _band("130000.00"), _band("100000.00"), _cycle()]
    states = {"approve": "approved_for_manual_execution", "reject": "rejected"}
    for request in requests + [_cycle(LOW, **BACK)]:
        proposal = _run(skill, request)
        for decision, state in states.items():
            record = _approve(skill, request, decision=decision)
            assert record["approval_state"] == state
            for key in ("side", "proposal_digest"):
                assert record[key] == proposal[key]
        mismatch = _run(skill, _confirm(request, "ab" * 32))
        _err(
            mismatch,
            "APPROVAL_DIGEST_MISMATCH",
            *ERROR_DETAILS["APPROVAL_DIGEST_MISMATCH"],
        )
    request = _put(_confirm(_band(asset="ETH")), "ap.decision", DROP)
    _err(_run(skill, request), "UNSUPPORTED_ASSET", "asset_not_in_model", "asset")
    request = _confirm(_put(_band(), "prices[0]", DROP), "ab" * 32)
    _err(
        _run(skill, request), "INSUFFICIENT_HISTORY", "fewer_than_min_history", "prices"
    )


def test_reject_and_hold_records_carry_no_user_value(skill):
    request = _band("130000.00")
    digest = _run(skill, request)["proposal_digest"]
    expected = dict(status="completed", approval_ref="u-1", proposal_digest=digest)
    record = _approve(skill, request, decision="reject")
    sale = dict(side="sell", proposed_sell_quantity="0.05000000", user_override=False)
    assert record == dict(expected, approval_state="rejected", **sale)
    request = _band("100000.00")
    expected["proposal_digest"] = _run(skill, request)["proposal_digest"]
    for decision in ("approve", "reject"):
        state = "rejected" if decision == "reject" else "approved_for_manual_execution"
        record = _approve(skill, request, decision=decision)
        assert record == dict(
            expected, approval_state=state, side="hold", user_override=False
        )


def test_user_values_are_compared_as_decimals_and_echoed_as_given(skill):
    cases = [
        (_band("130000.00"), "user_quantity", "0.05", "0.05000000", False),
        (_band(), "user_amount", "60000", "60000", False),
        (_band(), "user_amount", "50000", "60000", True),
        (_cycle(), "user_quantity", "0.02", "0.03000000", True),
        (_without_holdings(), "user_quantity", "0.01", None, True),
    ]
    for request, key, value, proposed, override in cases:
        record = _approve(skill, request, **{key: value})
        figure = "proposed_amount" if key == "user_amount" else "proposed_sell_quantity"
        assert [record[figure], record[key], record["user_override"]] == [
            proposed,
            value,
            override,
        ]
    assert _approve(skill, _without_holdings())["user_override"] is False
    request = _fixture("confirm_band_override_params.json")
    del request["approval"]["user_quantity"]
    record = _run(skill, request)
    assert record["approval_state"] == "approved_for_manual_execution"
    assert record["proposed_sell_quantity"] == "0.05000000"
    assert record["user_override"] is False and "user_quantity" not in record


def test_confirm_fixtures_approve_the_digest_of_their_proposal(skill):
    for name in ("confirm_band_override", "confirm_cycle_approve"):
        request = _fixture(f"{name}_params.json")
        proposal = {k: v for k, v in request.items() if k != "approval"}
        digest = _run(skill, dict(proposal, action="propose"))["proposal_digest"]
        assert request["approval"]["approved_proposal_digest"] == digest
        record = _run(skill, request)
        assert record["approval_state"] == "approved_for_manual_execution"
        assert record["proposal_digest"] == digest


# --------------------------------------------------------------------------
# Backtest
# --------------------------------------------------------------------------


def _units(base, closes):
    return sum((_floor(TC.divide(_d(base), _d(c)), 8) for c in closes), _d("0"))


def test_decision_dates_are_the_last_close_of_each_bucket(skill):
    day = date(2026, 1, 5)
    prices = [
        {"date": (day + timedelta(days=i)).isoformat(), "close": f"{1000 + i}.00"}
        for i in range(30)
    ]
    lasts = {"daily": range(30), "weekly": (6, 13, 20, 27, 29)}
    lasts.update(biweekly=(13, 27, 29), monthly=(26, 29))
    for cadence, days in lasts.items():
        result = _run(skill, _backtest(_usd(cadence=cadence), prices))
        assert result["periods"] == len(days)
        expected = _units("100", [prices[i]["close"] for i in days])
        assert result["plain_dca"]["units_bought"] == _f(expected)
        rows = _decisions(_backtest(_usd(cadence=cadence), prices))
        rows = [{"date": str(day), "close": _f(close)} for day, close in rows]
        assert rows == [prices[i] for i in days]


def test_simulated_rolling_cap_counts_a_buy_29_days_back(skill):
    plan = _usd(cadence="daily", buy_caps={"rolling_30d": "100"})
    for day, spent in (("2026-01-30", "100.00"), ("2026-01-31", "200.00")):
        prices = _weeks("2026-01-01", [LOW] * 3, 10) + _weeks(day, [LOW])
        assert _run(skill, _backtest(plan, prices))["plan"]["spent"] == spent


def test_large_simulated_figures_are_exact_or_a_fault(skill):
    plan = dict(_usd_cycle(parts=1, fraction="1", min_days_between_sales=0))
    plan.update(base_amount="999999999999999", cadence="daily")
    closes = ["0.00000001", "999999999999", "0.00001001", "12345678"]
    result = _run(skill, _backtest(plan, _weeks("2026-01-01", closes, 1)))
    value = "123333446553323096669020115607849928602262137861.09"
    assert result["plan"]["value_end"] == value
    closes[2] = closes[0]
    result = _run(skill, _backtest(plan, _weeks("2026-01-01", closes, 1)))
    detail = {"reason": "internal_error", "exception": "InvalidOperation"}
    assert result["error"] == {"code": "INTERNAL_ERROR", "detail": detail}
    closes[2:] = ["0.0000001", closes[1], "1"]
    result = _run(skill, _backtest(plan, _weeks("2026-01-01", closes, 1)))
    assert result["plan"]["worst_drawdown"] == "1.0000"


def test_plain_dca_buys_the_deposit_and_reports_rounded_values(skill):
    closes = ["3000.00", "7000.00", "5000.00"]
    plain = _run(skill, _backtest(_usd(), _weeks("2026-01-07", closes)))["plain_dca"]
    units = _units("100", closes)
    keys = ("deposited", "spent", "cash_idle", "units_sold", "proceeds")
    assert [plain[k] for k in keys] == [
        "300.00",
        "300.00",
        "0.00",
        "0.00000000",
        "0.00",
    ]
    assert plain["units_bought"] == plain["units_end"] == _f(units)
    assert plain["value_end"] == _f(_even(units * _d("5000.00"), 2))
    assert plain["average_sale_price"] is None
    assert plain["average_cost"] == _f(_even(TC.divide(_d("300"), units), 2))
    two = _run(skill, _backtest(_usd(), _weeks("2026-01-07", closes[:2])))["plain_dca"]
    assert two["value_end"] == "333.33"
    cut = _backtest(_usd(), _weeks("2026-01-07", closes), end="2026-01-20")
    assert _run(skill, cut)["plain_dca"] == two


def test_plan_one_buys_are_limited_by_the_cash_and_the_simulated_rolling_cap(skill):
    plan = _usd(buy_caps={"min_order": "150"})
    result = _run(skill, _backtest(plan, _weeks("2026-01-07", [LOW])))["plan"]
    keys = ("spent", "cash_idle", "cash_limited")
    assert [result[k] for k in keys] == ["100.00", "0.00", 1]
    hold = [{"from": "0", "to": "0.5", "side": "hold"}, BANDS[2]]
    hold[1] = {"from": "0.5", "to": "1", "side": "hold"}
    held = _run(skill, _backtest(_usd(hold), _weeks("2026-01-07", [LOW] * 2)))["plan"]
    assert [held[k] for k in keys] == ["0.00", "200.00", 0]
    bands = [{"from": "0", "to": "0.5", "side": "buy", "multiplier": "1.0"}, hold[1]]
    plan = _usd(bands, buy_caps={"rolling_30d": "250"})
    result = _run(skill, _backtest(plan, _weeks("2026-01-07", [LOW] * 6)))["plan"]
    assert [result[k] for k in keys] == ["350.00", "250.00", 0]


def test_plan_two_backtest_runs_the_round_on_the_simulated_units(skill):
    plan = _usd_cycle(
        parts=1, min_days_between_sales=0, deadline_weeks_before_halving=0
    )
    prices = _weeks("2026-01-07", [LOW, HIGH, "3001.00"])
    result = _run(skill, _backtest(plan, prices))["plan"]
    proceeds = _floor(_d("0.05") * _d(HIGH), 2)
    waiting = proceeds + _d("100")
    combined = _floor(TC.divide(waiting + _d("100"), _d("3001.00")), 8)
    back = _floor(TC.divide(waiting, _d("3001.00")), 8)
    assert combined != back + _floor(TC.divide(_d("100"), _d("3001.00")), 8)
    round_ = dict(epoch=4, sales=1, units_sold="0.05000000", proceeds=_f(proceeds))
    round_.update(buybacks=1, units_bought_back=_f(back), waiting_at_end="0.00")
    assert result["rounds"] == [round_]
    assert result["units_bought"] == _f(_d("0.1") + combined)
    assert result["side_counts"] == {"buy": 2, "hold": 0, "sell": 1}


def test_cash_of_the_take_profit_plan_is_the_waiting_buyback_money(skill):
    plan = _usd_cycle(parts=2, min_days_between_sales=0)
    result = _run(skill, _backtest(plan, _weeks("2026-01-07", [LOW, HIGH])))["plan"]
    waiting = _floor(_d("0.025") * _d(HIGH), 2) + _d("100")
    assert result["rounds"][-1]["waiting_at_end"] == result["cash_idle"] == _f(waiting)
    assert result["value_end"] == _f(_even(_d("0.075") * _d(HIGH) + waiting, 2))
    request = _fixture("backtest_cycle_weekly_params.json")
    result = _run(skill, request)["plan"]
    waiting = _d(result["rounds"][-1]["waiting_at_end"])
    assert waiting > 0 and result["cash_idle"] == _f(waiting)
    assert len(result["rounds"]) >= 3
    value = _d(result["units_end"]) * _d(request["prices"][-1]["close"]) + waiting
    assert result["value_end"] == _f(_even(value, 2))


def test_averages_are_null_without_units_and_the_drawdown_is_the_largest_fall(skill):
    bands = [{"from": "0", "to": "0.5", "side": "buy", "multiplier": "0"}]
    bands.append({"from": "0.5", "to": "1", "side": "buy", "multiplier": "0"})
    plan = _usd(bands, base_amount="0.01")
    result = _run(skill, _backtest(plan, _weeks("2026-01-07", ["2000000.00"] * 2)))
    for measures in (result["plan"], result["plain_dca"]):
        assert [measures[k] for k in ("average_cost", "average_sale_price")] == [
            None,
            None,
        ]
        assert measures["units_bought"] == measures["units_sold"] == "0.00000000"
    closes = _weeks("2026-01-07", ["1000.00", "2000.00", "500.00"])
    result = _run(skill, _backtest(_usd(), closes))
    assert result["plain_dca"]["worst_drawdown"] == "0.4167"
    rising = _run(skill, _backtest(_usd(), closes[:2]))
    assert rising["plain_dca"]["worst_drawdown"] == "0.0000"


def test_a_covered_range_without_a_close_has_no_decision_date(skill):
    prices = _weeks("2025-08-13", [LOW, LOW])
    added = {"band_table": "band_counts", "cycle_take_profit": "rounds"}
    for plan in (_usd(cadence="monthly"), _usd_cycle()):
        request = _backtest(plan, prices, "2025-08-14", "2025-08-16")
        result = _run(skill, request)
        assert result["periods"] == 0
        for account in (result["plan"], result["plain_dca"]):
            assert account["value_end"] == account["deposited"] == "0.00"
            assert account["average_cost"] is None
            assert account["average_sale_price"] is None
        assert set(result["plain_dca"]) == MEASURES
        extra = {"cash_limited", added[plan.get("type", "band_table")]}
        assert set(result["plan"]) == MEASURES | extra
        assert result["plan"]["cash_limited"] == 0


def test_backtest_starts_from_no_holdings_and_an_idle_round(skill):
    plan = _run(skill, _backtest(_usd(), _weeks("2026-01-07", [HIGH])))["plan"]
    found = [plan["side_counts"]["sell"], plan["units_sold"], plan["value_end"]]
    assert found == [1, "0.00000000", "100.00"]
    cycle = _run(skill, _backtest(_usd_cycle(), _weeks("2026-01-07", [HIGH])))["plan"]
    assert cycle["rounds"] == [] and cycle["side_counts"]["buy"] == 1


def _schedule(prices, start=None, end=None):
    schedule = "log_trend_v1_walk_forward"
    return _backtest(_usd(), prices, start, end, model_schedule=schedule)


def test_schedule_bounds_the_range_by_its_first_cutoff_and_its_entry_s_end(skill):
    prices = _weeks("2018-06-27", [LOW] * 3)
    result = _run(skill, _schedule(prices, "2018-06-29"))
    _err(result, "INSUFFICIENT_HISTORY", "start_before_first_cutoff", "start")
    assert _run(skill, _schedule(prices, "2018-06-30"))["periods"] == 2
    prices = _weeks("2027-10-22", [LOW] * 3)
    result = _run(skill, _schedule(prices, end="2027-10-30"))
    _err(result, "MODEL_EXPIRED", "on_or_after_valid_until", "end")
    assert _run(skill, _schedule(prices, end="2027-10-29"))["status"] == "completed"
    result = _run(skill, _backtest(_usd(), prices, end="2027-10-30"))
    assert result["status"] == "completed"
    early = _weeks("2018-01-03", [LOW] * 23)
    result = _run(skill, _schedule(early, "2018-01-10", "2018-06-01"))
    _err(result, "INSUFFICIENT_HISTORY", "start_before_first_cutoff", "start")


def test_backtest_uses_the_entry_with_the_latest_cutoff_on_or_before_each_date(
    skill, models
):
    entries = models.SCHEDULES["log_trend_v1_walk_forward"]
    bands = [{"from": "0", "to": "0.45", "side": "buy", "multiplier": "1"}]
    bands.append({"from": "0.45", "to": "0.55", "side": "hold"})
    bands.append({"from": "0.55", "to": "1", "side": "sell", "fraction": "0.1"})
    rows, middle = [], (models.dec("0.45"), models.dec("0.55"))
    for day, used, other in ((date(2026, 4, 9), 1, 2), (date(2026, 4, 10), 2, 1)):
        price = models.ladder_price(entries[used]["constants"], models.dec("0.5"), day)
        risk = models.risk_score(entries[other]["constants"], price, day)
        assert not middle[0] <= risk < middle[1]
        rows.append({"date": day.isoformat(), "close": models.text(price)})
    request = dict(_schedule(rows), plan=_usd(bands, cadence="daily"))
    result = _run(skill, request)
    assert result["plan"]["side_counts"] == {"buy": 0, "hold": 2, "sell": 0}


# --------------------------------------------------------------------------
# Determinism and schemas
# --------------------------------------------------------------------------


def test_output_is_identical_across_hash_seeds_and_repeated_runs(skill):
    requests = _child_requests()
    outputs = [_in_child(requests, "plain", seed) for seed in ("0", "4242")]
    assert outputs[0] == outputs[1]
    assert outputs[0] == _expected_lines(skill, requests)
    for name in PARAMS_FIXTURES:
        first, second = (_run(skill, _fixture(name)) for _ in range(2))
        assert first["status"] == "completed"
        assert _canonical(first) == _canonical(second)


@pytest.mark.parametrize("name", PARAMS_FIXTURES + ERROR_FIXTURES)
def test_every_fixture_validates_against_its_request_and_output_schemas(skill, name):
    request = _fixture(name)
    request = request.get("request", request)
    if name in PARAMS_FIXTURES:
        _validator(f"request_{request['action']}.schema.json").validate(request)
    state = "completed" if name in PARAMS_FIXTURES else "error"
    assert _run(skill, request)["status"] == state


# Rows of the case tables that a request schema accepts and the skill rejects.
SCHEMA_WIDER = """real_run_date run_date_with_a_final_line_feed close_of_zero unknown_model base_amount_zero
base_cents_in_jpy edge_above_one multiplier_above_five fraction_0_5001 min_order_above_the_rolling_cap
holdings_below_the_core ledger_date_late integer_with_a_fraction equal_thresholds daily_gap selling_without_a_sale
parts_times_base_above_the_limit user_amount_on_a_sale start_after_the_end base_with_a_decimal_in_jpy multiplier_of_six
fraction_of_nine_tenths min_order_above_both_caps holdings_far_below_the_core buy_threshold_above_the_other""".split()


@pytest.mark.parametrize("name", SCHEMA_WIDER)
def test_listed_error_cases_pass_the_request_schema(name):
    builder, changes, outcome = {**VALUE_CASES, **BAND_CASES}[name]
    request = _make(builder, changes)
    _validator(f"request_{request['action']}.schema.json").validate(request)
    assert outcome != ["completed"]


# --------------------------------------------------------------------------
# The research record
# --------------------------------------------------------------------------


def _bundle_bytes(*path):
    with open(os.path.join(BUNDLE_DIR, *path), "rb") as handle:
        return handle.read()


def test_research_record_is_reproduced_by_the_backtest(skill, models):
    data = _bundle_bytes("docs", "RESEARCH.md")
    facts = _bundle_bytes("fixtures", "price_facts.csv")
    described = _run(skill, {"action": "describe_model"})["research_record"]
    digest = hashlib.sha256(data).hexdigest()
    assert described == {"path": "docs/RESEARCH.md", "sha256": digest}
    text = data.decode("utf-8")
    assert f"| SHA-256 | `{hashlib.sha256(facts).hexdigest()}` |" in text
    lines = facts.decode("utf-8").split("\n")
    assert lines[0] == "date,close_usd" and lines[-1] == ""
    closes = dict(line.split(",") for line in lines[1:-1])
    prices = [{"date": day, "close": close} for day, close in closes.items()]
    found = re.findall(r"`{3}json\n(.*?)\n`{3}", text, re.S | re.ASCII)
    assert len(found) == 1
    settings = json.loads(found[0])["settings"]
    assert [s["name"] for s in settings] == list(NAMES)
    rows = []
    for setting in settings:
        request = dict(setting["request"], prices=prices)
        request["model_schedule"] = "log_trend_v1_walk_forward"
        result = _run(skill, request)
        assert request["action"] == "backtest" and result == setting["result"]
        rows += _record_rows(setting["name"], result)
    plain = _money_row("Plain DCA", result["plain_dca"], "—")
    rows = [row for _, row in sorted(rows + [(0.5, plain)], key=lambda item: item[0])]
    shown = [line for line in text.split("\n") if line.startswith(ROW_STARTS)]
    assert shown == rows
    days = [str(day) for day, _ in _decisions(request)]
    assert len(days) == 100 and days[0] == "2018-07-25" and days[-1] == "2026-10-28"
    assert "2022-11-30" in days and "2025-08-27" in days
    assert "2022-11-09" not in days and "2025-08-13" not in days
    entry = models.SCHEDULES["log_trend_v1_walk_forward"][1]
    assert entry["cutoff"] == "2022-05-11"
    for day, value in (("2022-11-09", "0.0000"), ("2025-08-13", "0.8339")):
        assert _risk(models, entry["constants"], closes[day], day) == value


NAMES = {
    "band_table_example": "Band table (the example table below)",
    "cycle_sell_0.85_buy_0.15": "Cycle take-profit, sell at 0.85, buy back at 0.15",
    "cycle_sell_0.70_buy_0.30": "Cycle take-profit, sell at 0.70, buy back at 0.30",
}
EPOCHS = {3: "2020-05-11 to 2024-04-19", 4: "from 2024-04-20"}
ROW_STARTS = ("| Band table (", "| Cycle take-profit, ", "| Plain DCA |", "| sell at ")


def _money_row(label, side, change):
    value, cash = (f"{_even(_d(side[k]), 0):,}" for k in ("value_end", "cash_idle"))
    fall = _f(_even(_d(side["worst_drawdown"]) * 100, 1))
    return f"| {label} | {value} | {change} | {side['units_end']} | {cash} | {fall}% |"


def _record_rows(name, result):
    """The rows of one setting: its result, then its rounds, with their table's place."""
    plan, plain = result["plan"], result["plain_dca"]
    ratio = TC.divide(_d(plan["value_end"]), _d(plain["value_end"])) - 1
    change = f"{_even(ratio * 100, 1):+}%".replace("-", "−")
    rows = [(0, _money_row(NAMES[name], plan, change))]
    for part in plan.get("rounds", []):
        row = [NAMES[name].split(", ", 1)[1], EPOCHS[part["epoch"]]]
        row.append(f"{part['units_sold']} in {part['sales']} sales")
        row.append(f"{_even(_d(part['proceeds']), 0):,}")
        row.append(f"{part['units_bought_back']} in {part['buybacks']} buy-backs")
        row.append(f"{_even(_d(part['waiting_at_end']), 0):,}")
        rows.append((1, "| " + " | ".join(row) + " |"))
    return rows


def test_first_walk_forward_model_gives_the_scored_values_of_the_record(models):
    text = _bundle_bytes("docs", "RESEARCH.md").decode("utf-8")
    facts = _bundle_bytes("fixtures", "price_facts.csv").decode("utf-8")
    closes = dict(line.split(",") for line in facts.split("\n")[1:-1])
    entry = models.SCHEDULES["log_trend_v1_walk_forward"][0]
    shown = [t for t in text.split("\n") if t.startswith(f"| {entry['cutoff']} | ")]
    rows = []
    days = "2019-02-06 2021-10-20 2022-11-09 2025-08-13".split()
    for day, kind in zip(days, ("bottom", "top") * 2):
        close, when = _d(closes[day]), date.fromisoformat(day)
        trend, upper, lower = models._parts(entry["constants"], when)
        raw = TC.divide(TC.ln(close) - trend - lower, upper - lower)
        risk = models.risk_score(entry["constants"], models.dec(closes[day]), when)
        need, good = "at most 0.15", risk <= _d("0.15")
        if kind == "top":
            need, good = "at least 0.85", risk >= _d("0.85")
        row = f"| {entry['cutoff']} | {kind}, {day} | {_even(close, 0):,} | {_even(raw, 4)}"
        rows.append(f"{row} | {risk} | {need} | {'yes' if good else '**no**'} |")
    assert shown[:4] == rows and len([r for r in rows if r.endswith("yes |")]) == 3
