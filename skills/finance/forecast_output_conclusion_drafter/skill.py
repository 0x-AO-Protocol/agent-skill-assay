"""Draft, scaffold and check referenced conclusions from one forecast run.

The skill reads only the request: a run descriptor, the run's results, the
premises they were computed under, optional sensitivity links and, for
check_draft, a draft written by the caller's own agent. It groups the results
that share a metric and unit, computes the trajectory of each group of two or
more, and works out which premises bear on each result. From that analysis it
composes a draft from fixed sentence templates (draft), returns the analysis
as slots for the caller's agent (scaffold), or checks a caller draft
(check_draft): citations, required premises, the key-dependency flag, the
caveat, and that the figures it reads are supported by the supplied data. It
reads tokens that join digits with letters or _, runs of ASCII digits, commas
and points (each run whole), and a fixed list of English number words; any
other decimal digit fails, and superscript and circled digits, fractions,
Roman numerals and CJK numerals are not read as figures. Every returned draft
awaits a practitioner's review.

execute() makes no model call and uses no network, clock, file or
environment. A contract violation returns an error envelope with a code from
the closed registry below and a fixed reason; an unexpected internal fault
returns the one-code fault registry entry INTERNAL_ERROR. The test for decimal
digits other than 0 to 9 uses str.isdecimal(), whose answer comes from the
Unicode database of the running Python version.
"""

import re
from decimal import (
    ROUND_HALF_UP,
    Context,
    Decimal,
    DivisionByZero,
    InvalidOperation,
    Overflow,
)
from typing import Any, Dict, List, Optional, Tuple

from skill_assay.core.base_skill import BaseSkill

REGISTRY_ID = "finance/forecast_output_conclusion_drafter"
VERSION = "0.1.0"

# --------------------------------------------------------------------------
# Closed registries
# --------------------------------------------------------------------------

INVALID_REQUEST = "INVALID_REQUEST"
DUPLICATE_IDENTIFIER = "DUPLICATE_IDENTIFIER"
UNKNOWN_REFERENCE = "UNKNOWN_REFERENCE"
OUTPUT_RANGE_INVALID = "OUTPUT_RANGE_INVALID"
DRAFT_TOO_MANY_CONCLUSIONS = "DRAFT_TOO_MANY_CONCLUSIONS"
DRAFT_UNKNOWN_REFERENCE = "DRAFT_UNKNOWN_REFERENCE"
DRAFT_CITATION_MISMATCH = "DRAFT_CITATION_MISMATCH"
DRAFT_PREMISE_MISSING = "DRAFT_PREMISE_MISSING"
DRAFT_KEY_FLAG_MISSING = "DRAFT_KEY_FLAG_MISSING"
DRAFT_CAVEAT_MISSING = "DRAFT_CAVEAT_MISSING"
DRAFT_UNSUPPORTED_FIGURE = "DRAFT_UNSUPPORTED_FIGURE"

# In check order: the first failing check returns its code.
ERROR_REGISTRY = (
    INVALID_REQUEST,
    DUPLICATE_IDENTIFIER,
    UNKNOWN_REFERENCE,
    OUTPUT_RANGE_INVALID,
    DRAFT_TOO_MANY_CONCLUSIONS,
    DRAFT_UNKNOWN_REFERENCE,
    DRAFT_CITATION_MISMATCH,
    DRAFT_PREMISE_MISSING,
    DRAFT_KEY_FLAG_MISSING,
    DRAFT_CAVEAT_MISSING,
    DRAFT_UNSUPPORTED_FIGURE,
)
INTERNAL_ERROR = "INTERNAL_ERROR"
FAULT_REGISTRY = (INTERNAL_ERROR,)

REVIEW_STATUS = "awaiting_practitioner_review"
DRAFT, SCAFFOLD, CHECK_DRAFT = "draft", "scaffold", "check_draft"
ACTIONS = (DRAFT, SCAFFOLD, CHECK_DRAFT)
SCOPES = ("business", "industry", "economy")
EFFECTS = ("raises", "lowers", "mixed")

REQUEST_KEYS = (
    "action",
    "model_run",
    "outputs",
    "assumptions",
    "sensitivities",
    "options",
    "draft",
)
MAX_OUTPUTS = 200
MAX_PREMISES = 50
MAX_LINKS = 300
MAX_CONCLUSIONS = 20
DEFAULT_MAX_CONCLUSIONS = 10
GROUP_SIZE = 12
LINKS_SHOWN = 5
STATEMENT_MAX = 6000
NOTE_MAX = 6000
SUMMARY_MAX = 2000

# Field tables: (key, kind, required, limits...). Kinds are checked by _value.
RUN_FIELDS = (
    ("run_label", "label", True),
    ("scope", "choice", True, SCOPES),
    ("horizon", "copied", True, 1, 80),
    ("notes", "text", False, 0, 1000),
)
RESULT_FIELDS = (
    ("output_id", "id", True),
    ("metric", "copied", True, 1, 120),
    ("value", "decimal", True),
    ("unit", "copied", True, 1, 40),
    ("period", "copied", True, 1, 40),
    ("lower_bound", "decimal", False),
    ("upper_bound", "decimal", False),
)
PREMISE_FIELDS = (
    ("assumption_id", "id", True),
    ("statement", "text", True, 1, 400),
    ("is_key", "boolean", True),
    ("value", "text", False, 0, 80),
)
LINK_FIELDS = (
    ("output_id", "id", True),
    ("assumption_id", "id", True),
    ("effect", "choice", True, EFFECTS),
    ("note", "copied", False, 0, 300),
)
OPTION_FIELDS = (
    ("include_summary", "boolean", False),
    ("max_conclusions", "integer", False, 1, MAX_CONCLUSIONS),
)
DRAFT_FIELDS = (
    ("summary", "text", True, 0, SUMMARY_MAX),
    ("conclusions", "conclusions", True, 1, MAX_CONCLUSIONS),
)
CONCLUSION_FIELDS = (
    ("statement", "text", True, 1, STATEMENT_MAX),
    ("cited_outputs", "ids", True, 1, MAX_OUTPUTS),
    ("cited_assumptions", "ids", True, 0, MAX_PREMISES),
    ("key_dependency_flag", "boolean", True),
    ("sensitivity_note", "text", True, 0, NOTE_MAX),
)
CONCLUSION_KEYS = tuple(field[0] for field in CONCLUSION_FIELDS)

# Every pattern is ASCII-only; identifiers and decimals match in full.
_ID_RE = re.compile(r"[a-z][a-z0-9_]{1,31}", re.ASCII)
_RUN_LABEL_RE = re.compile(r"[A-Za-z][A-Za-z0-9_-]{1,63}", re.ASCII)
_DECIMAL_RE = re.compile(r"-?(?:0|[1-9][0-9]{0,14})(?:\.[0-9]{1,6})?", re.ASCII)
# A control character (U+0000 to U+001F, U+007F to U+009F) or a lone surrogate.
_BAD_TEXT_RE = re.compile(r"[\x00-\x1f\x7f-\x9f\ud800-\udfff]", re.ASCII)
_BRACKETS_RE = re.compile(r"[\[\]]", re.ASCII)
# A bracketed token: the shortest span from [ to ] with no bracket inside.
_TOKEN_IN_BRACKETS_RE = re.compile(r"\[([^\[\]]*)\]", re.ASCII)
_ALNUM_RE = re.compile(r"[A-Za-z0-9_]+", re.ASCII)
_DIGIT_RE = re.compile(r"[0-9]", re.ASCII)
_LETTER_RE = re.compile(r"[A-Za-z_]", re.ASCII)
# A figure candidate is a maximal run of digits, commas and points; a number
# written in digits is a digit run, comma groups of three digits and at most one
# point with digits after it, or a point with digits after it.
_SPAN_RE = re.compile(r"[0-9.,]+", re.ASCII)
_NUMBER_RE = re.compile(r"[0-9]+(?:,[0-9]{3})*(?:\.[0-9]+)?|\.[0-9]+", re.ASCII)
_WORD_RE = re.compile(r"[A-Za-z]+", re.ASCII)
_FOLLOWING_WORD_RE = re.compile(r" +([A-Za-z]+)", re.ASCII)
_FOLD = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz")

NUMBER_WORDS = frozenset(
    (
        "two three four five six seven eight nine ten eleven twelve thirteen "
        "fourteen fifteen sixteen seventeen eighteen nineteen twenty thirty forty "
        "fifty sixty seventy eighty ninety hundred thousand million billion "
        "trillion double twice triple doubled tripled halved"
    ).split(" ")
)
SCALES = {
    "thousand": Decimal("1000"),
    "million": Decimal("1000000"),
    "billion": Decimal("1000000000"),
    "trillion": Decimal("1000000000000"),
}
HUNDRED = Decimal("100")
TENTH = Decimal("0.1")
ZERO = Decimal("0")

# Every arithmetic operation goes through this private context, with every
# field set here, so neither the thread's context nor the default context is
# read.
_CTX = Context(
    prec=40,
    rounding=ROUND_HALF_UP,
    Emin=-999999,
    Emax=999999,
    capitals=1,
    clamp=0,
    flags=[],
    traps=[InvalidOperation, DivisionByZero, Overflow],
)

# The sentence templates.
SINGLE_STATEMENT = "For %s, %s is projected at %s %s [%s]."
RANGE_SENTENCE = " The supplied range is %s to %s %s."
SPANS_SENTENCE = " The range spans zero, so the sign of this result is not settled."
GROUP_STATEMENT = (
    "From %s to %s, %s is projected to move from %s to %s %s [%s] [%s], a change "
    "of %s %s%s."
)
PERCENT_PHRASE = " (%s percent)"
INTERMEDIATE_SENTENCE = " Intermediate results: %s."
GROUP_RANGE_SENTENCE = " Range for [%s]: %s to %s %s%s."
SPANS_PHRASE = "; it spans zero"
PREMISES_SENTENCE = " Premises: %s."
CITATION = "[%s]"
LINK_SENTENCE = "[%s] (%s): the supplied link marks its effect on [%s] as %s"
NOTE_PHRASE = "; note: %s"
OMITTED_SENTENCE = "Further links are omitted; see the input."
KEY_SENTENCE = "Key premises bearing on this result: %s."
UNLINKED_SENTENCE = "Without a supplied link, treated as bearing on every result: %s."
NO_LINK_SENTENCE = "None of the cited results has a supplied sensitivity link."
SUMMARY_SENTENCE = "Draft conclusions from run %s (%s level; horizon: %s)."
KEY_CONCLUSIONS_SENTENCE = " Conclusions resting on a key premise: %s."
NO_KEY_CONCLUSION_SENTENCE = " No conclusion rests on a key premise."
WARNING_UNBOUNDED = "Results without range bounds: %s."
WARNING_UNLINKED_KEY = (
    "Key premise [%s] has no supplied link and is treated as bearing on every "
    "result."
)
WARNING_UNLINKED = "Premise [%s] is not linked to any result and is not cited."
WARNING_CAP = "Results not covered because of the conclusion cap: %s."
WARNING_FLAG = (
    "Conclusion %s sets the key-dependency flag although no required premise is key."
)
WARNING_UNCITED = "Results not cited by any conclusion: %s."

PARAMETERS = {
    "type": "object",
    "properties": {
        "action": {
            "type": "string",
            "enum": list(ACTIONS),
            "description": (
                "Required. draft composes a draft from fixed templates; scaffold "
                "returns the analysis as slots for the caller's agent; check_draft "
                "checks the caller's draft."
            ),
        },
        "model_run": {
            "type": "object",
            "description": (
                "Required. run_label, scope (business, industry or economy), "
                "horizon (1 to 80 characters) and optional notes, which are never "
                "used as evidence."
            ),
        },
        "outputs": {
            "type": "array",
            "description": (
                "Required. 1 to 200 results: output_id, metric, value (decimal "
                "string), unit, period, and optionally lower_bound and upper_bound "
                "as a pair."
            ),
        },
        "assumptions": {
            "type": "array",
            "description": (
                "Required. 1 to 50 premises: assumption_id, statement, is_key and "
                "an optional value."
            ),
        },
        "sensitivities": {
            "type": "array",
            "description": (
                "Optional. Up to 300 links between a result and a premise: "
                "output_id, assumption_id, effect (raises, lowers or mixed) and an "
                "optional note."
            ),
        },
        "options": {
            "type": "object",
            "description": (
                "Optional. include_summary (default false) and max_conclusions "
                "(a JSON integer written without a fraction or an exponent, 1 to "
                "20, default 10)."
            ),
        },
        "draft": {
            "type": "object",
            "description": (
                "check_draft only. The caller's summary and 1 to 20 conclusions "
                "(more than max_conclusions is an error), each with statement, "
                "cited_outputs, cited_assumptions, key_dependency_flag and "
                "sensitivity_note."
            ),
        },
    },
    "required": ["action", "model_run", "outputs", "assumptions"],
    "additionalProperties": False,
}

MANIFEST = {"name": REGISTRY_ID, "version": VERSION, "parameters": PARAMETERS}


# --------------------------------------------------------------------------
# Contract errors
# --------------------------------------------------------------------------


class _ContractError(Exception):
    """Internal signal carrying a closed-registry code and its detail."""

    def __init__(self, code: str, detail: Dict[str, Any]):
        super().__init__(code)
        self.code = code
        self.detail = detail


def _fail(
    code: str, reason: str, field: Optional[str] = None, index: Optional[int] = None
) -> None:
    """Raise a contract error. The detail never holds an input value."""
    detail: Dict[str, Any] = {"reason": reason}
    if field is not None:
        detail["field"] = field
    if index is not None:
        detail["conclusion_index"] = index
    raise _ContractError(code, detail)


# --------------------------------------------------------------------------
# Request validation (INVALID_REQUEST)
# --------------------------------------------------------------------------


def _has_other_decimal_digit(text: str) -> bool:
    """A decimal digit other than 0 to 9 (from the Unicode database)."""
    return any(char.isdecimal() and not "0" <= char <= "9" for char in text)


def _object(value: Any, field: Optional[str]) -> Dict[str, Any]:
    if not isinstance(value, dict):
        _fail(INVALID_REQUEST, "not_an_object", field)
    return value


def _array(value: Any, field: str, low: int, high: int) -> List[Any]:
    if not isinstance(value, list):
        _fail(INVALID_REQUEST, "wrong_type", field)
    if not low <= len(value) <= high:
        _fail(INVALID_REQUEST, "count_out_of_range", field)
    return value


def _value(value: Any, kind: str, field: str, limits: Tuple[Any, ...]) -> None:
    """Check one field by kind: type, form and length, then a copied text's own form."""
    if kind in ("id", "label", "decimal", "choice", "text", "copied"):
        if not isinstance(value, str):
            _fail(INVALID_REQUEST, "wrong_type", field)
    if kind in ("id", "label", "decimal"):
        pattern = {"id": _ID_RE, "label": _RUN_LABEL_RE, "decimal": _DECIMAL_RE}[kind]
        if pattern.fullmatch(value) is None:
            _fail(INVALID_REQUEST, "invalid_value", field)
    elif kind == "choice":
        if value not in limits[0]:
            _fail(INVALID_REQUEST, "invalid_value", field)
    elif kind in ("text", "copied"):
        if _BAD_TEXT_RE.search(value) is not None:
            _fail(INVALID_REQUEST, "invalid_value", field)
        if not limits[0] <= len(value) <= limits[1]:
            _fail(INVALID_REQUEST, "length_out_of_range", field)
        # A text the templates copy holds no bracket and no other decimal digit.
        if kind == "copied" and (
            _BRACKETS_RE.search(value) is not None or _has_other_decimal_digit(value)
        ):
            _fail(INVALID_REQUEST, "invalid_value", field)
    elif kind == "boolean":
        if not isinstance(value, bool):
            _fail(INVALID_REQUEST, "wrong_type", field)
    elif kind == "integer":
        if not isinstance(value, int) or isinstance(value, bool):
            _fail(INVALID_REQUEST, "wrong_type", field)
        if not limits[0] <= value <= limits[1]:
            _fail(INVALID_REQUEST, "invalid_value", field)
    elif kind == "ids":
        seen: set = set()
        for index, item in enumerate(_array(value, field, limits[0], limits[1])):
            _value(item, "id", f"{field}[{index}]", ())
            if item in seen:
                _fail(INVALID_REQUEST, "duplicate_entry", f"{field}[{index}]")
            seen.add(item)
    else:
        items = _array(value, field, limits[0], limits[1])
        for index, item in enumerate(items):
            _fields(item, f"{field}[{index}]", CONCLUSION_FIELDS)


def _fields(
    value: Any, prefix: str, table: Tuple[Tuple[Any, ...], ...]
) -> Dict[str, Any]:
    """Check an object against its field table, in table order."""
    item = _object(value, prefix)
    allowed = tuple(field[0] for field in table)
    for key in item:
        if key not in allowed:
            # The detail names the object, never the unknown key itself.
            _fail(INVALID_REQUEST, "unknown_key", prefix)
    for key, kind, required, *limits in table:
        path = f"{prefix}.{key}"
        if key in item:
            _value(item[key], kind, path, tuple(limits))
        elif required:
            _fail(INVALID_REQUEST, "missing_field", path)
    return item


def _required(params: Dict[str, Any], key: str) -> Any:
    if key not in params:
        _fail(INVALID_REQUEST, "missing_field", key)
    return params[key]


def _validate(params: Any) -> Dict[str, Any]:
    """Check the request field by field, in the order of the input table."""
    if not isinstance(params, dict):
        _fail(INVALID_REQUEST, "not_an_object")
    for key in params:
        if key not in REQUEST_KEYS:
            _fail(INVALID_REQUEST, "unknown_key")
    _value(_required(params, "action"), "choice", "action", (ACTIONS,))
    _fields(_required(params, "model_run"), "model_run", RUN_FIELDS)
    lists = (
        ("outputs", 1, MAX_OUTPUTS, RESULT_FIELDS),
        ("assumptions", 1, MAX_PREMISES, PREMISE_FIELDS),
        ("sensitivities", 0, MAX_LINKS, LINK_FIELDS),
    )
    for key, low, high, table in lists:
        if key == "sensitivities" and key not in params:
            continue
        for index, item in enumerate(_array(_required(params, key), key, low, high)):
            _fields(item, f"{key}[{index}]", table)
    if "options" in params:
        _fields(params["options"], "options", OPTION_FIELDS)
    if params["action"] == CHECK_DRAFT:
        _fields(_required(params, "draft"), "draft", DRAFT_FIELDS)
    elif "draft" in params:
        _fail(INVALID_REQUEST, "field_not_allowed", "draft")
    return params


# --------------------------------------------------------------------------
# Identifiers, links and ranges (codes 2 to 4)
# --------------------------------------------------------------------------


def _check_inputs(
    results: List[Dict[str, Any]],
    premises: List[Dict[str, Any]],
    links: List[Dict[str, Any]],
) -> None:
    seen: set = set()
    for index, result in enumerate(results):
        if result["output_id"] in seen:
            path = f"outputs[{index}].output_id"
            _fail(DUPLICATE_IDENTIFIER, "duplicate_entry", path)
        seen.add(result["output_id"])
    for index, premise in enumerate(premises):
        # A premise id may repeat neither a premise id nor a result id.
        if premise["assumption_id"] in seen:
            path = f"assumptions[{index}].assumption_id"
            _fail(DUPLICATE_IDENTIFIER, "duplicate_entry", path)
        seen.add(premise["assumption_id"])
    pairs: set = set()
    for index, link in enumerate(links):
        pair = (link["output_id"], link["assumption_id"])
        if pair in pairs:
            _fail(DUPLICATE_IDENTIFIER, "duplicate_entry", f"sensitivities[{index}]")
        pairs.add(pair)
    result_ids = frozenset(result["output_id"] for result in results)
    premise_ids = frozenset(premise["assumption_id"] for premise in premises)
    for index, link in enumerate(links):
        for key, known in (("output_id", result_ids), ("assumption_id", premise_ids)):
            if link[key] not in known:
                path = f"sensitivities[{index}].{key}"
                _fail(UNKNOWN_REFERENCE, "unknown_reference", path)
    for index, result in enumerate(results):
        has_lower, has_upper = "lower_bound" in result, "upper_bound" in result
        if has_lower != has_upper:
            key = "lower_bound" if has_lower else "upper_bound"
            _fail(OUTPUT_RANGE_INVALID, "unpaired_bound", f"outputs[{index}].{key}")
        if not has_lower:
            continue
        value = Decimal(result["value"])
        if Decimal(result["lower_bound"]) > value:
            path = f"outputs[{index}].lower_bound"
            _fail(OUTPUT_RANGE_INVALID, "bound_on_wrong_side", path)
        if Decimal(result["upper_bound"]) < value:
            path = f"outputs[{index}].upper_bound"
            _fail(OUTPUT_RANGE_INVALID, "bound_on_wrong_side", path)


# --------------------------------------------------------------------------
# The analysis
# --------------------------------------------------------------------------


def _render(value: Decimal) -> str:
    """Plain notation; a zero is shown without a minus sign."""
    if value == ZERO:
        value = value.copy_abs()
    return f"{value:f}"


def _spans_zero(result: Dict[str, Any]) -> bool:
    low, high = Decimal(result["lower_bound"]), Decimal(result["upper_bound"])
    return low < ZERO < high


class _Analysis:
    """Groups, trajectories and the premises bearing on each result."""

    __slots__ = (
        "results",
        "premises",
        "links",
        "groups",
        "trajectories",
        "linked",
        "unlinked_keys",
        "key_ids",
        "group_of",
    )

    def __init__(
        self,
        results: List[Dict[str, Any]],
        premises: List[Dict[str, Any]],
        links: List[Dict[str, Any]],
    ) -> None:
        self.results = results
        self.premises = premises
        self.links = links
        by_series: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
        for result in results:
            by_series.setdefault((result["metric"], result["unit"]), []).append(result)
        self.groups: List[List[Dict[str, Any]]] = []
        for series in by_series.values():
            for start in range(0, len(series), GROUP_SIZE):
                self.groups.append(series[start : start + GROUP_SIZE])
        self.trajectories = [_trajectory(group) for group in self.groups]
        self.group_of: Dict[str, int] = {}
        for number, group in enumerate(self.groups):
            for result in group:
                self.group_of[result["output_id"]] = number
        self.linked: Dict[str, set] = {}
        for link in links:
            self.linked.setdefault(link["output_id"], set()).add(link["assumption_id"])
        linked_any = frozenset(link["assumption_id"] for link in links)
        self.key_ids = frozenset(p["assumption_id"] for p in premises if p["is_key"])
        self.unlinked_keys = [
            p["assumption_id"]
            for p in premises
            if p["is_key"] and p["assumption_id"] not in linked_any
        ]

    def required(self, output_ids: List[str]) -> List[str]:
        """Linked premises of the results and every unlinked key premise."""
        bearing = set(self.unlinked_keys)
        for output_id in output_ids:
            bearing |= self.linked.get(output_id, set())
        return [
            p["assumption_id"] for p in self.premises if p["assumption_id"] in bearing
        ]

    def keys(self, premise_ids: List[str]) -> List[str]:
        return [premise_id for premise_id in premise_ids if premise_id in self.key_ids]

    def touching(self, output_ids: List[str]) -> List[Dict[str, Any]]:
        cited = frozenset(output_ids)
        return [link for link in self.links if link["output_id"] in cited]


def _trajectory(
    group: List[Dict[str, Any]],
) -> Optional[Tuple[str, str, Decimal, Optional[Decimal]]]:
    """First, last and change of a group of two or more; its percent change if first is not zero."""
    if len(group) < 2:
        return None
    first, last = Decimal(group[0]["value"]), Decimal(group[-1]["value"])
    change = _CTX.subtract(last, first)
    percent = None
    if first != ZERO:
        quotient = _CTX.divide(_CTX.multiply(change, HUNDRED), first.copy_abs())
        percent = quotient.quantize(TENTH, rounding=ROUND_HALF_UP, context=_CTX)
    return group[0]["value"], group[-1]["value"], change, percent


def _cite(ids: List[str]) -> str:
    return ", ".join(CITATION % item for item in ids)


# --------------------------------------------------------------------------
# The template draft (draft) and the scaffold (scaffold)
# --------------------------------------------------------------------------


def _statement(
    group: List[Dict[str, Any]], trajectory: Any, required: List[str]
) -> str:
    first = group[0]
    if trajectory is None:
        text = SINGLE_STATEMENT % (
            first["period"],
            first["metric"],
            first["value"],
            first["unit"],
            first["output_id"],
        )
        if "lower_bound" in first:
            bounds = (first["lower_bound"], first["upper_bound"], first["unit"])
            text += RANGE_SENTENCE % bounds
            if _spans_zero(first):
                text += SPANS_SENTENCE
    else:
        last, change, percent = group[-1], trajectory[2], trajectory[3]
        text = GROUP_STATEMENT % (
            first["period"],
            last["period"],
            first["metric"],
            first["value"],
            last["value"],
            first["unit"],
            first["output_id"],
            last["output_id"],
            _render(change),
            first["unit"],
            "" if percent is None else PERCENT_PHRASE % _render(percent),
        )
        if len(group) > 2:
            middle = [result["output_id"] for result in group[1:-1]]
            text += INTERMEDIATE_SENTENCE % _cite(middle)
        for result in group:
            if "lower_bound" in result:
                spans = SPANS_PHRASE if _spans_zero(result) else ""
                text += GROUP_RANGE_SENTENCE % (
                    result["output_id"],
                    result["lower_bound"],
                    result["upper_bound"],
                    result["unit"],
                    spans,
                )
    if required:
        text += PREMISES_SENTENCE % _cite(required)
    return text


def _note(analysis: _Analysis, output_ids: List[str], required: List[str]) -> str:
    links = analysis.touching(output_ids)
    sentences: List[str] = []
    for link in links[:LINKS_SHOWN]:
        key_word = "key" if link["assumption_id"] in analysis.key_ids else "not key"
        sentence = LINK_SENTENCE % (
            link["assumption_id"],
            key_word,
            link["output_id"],
            link["effect"],
        )
        if link.get("note"):
            sentence += NOTE_PHRASE % link["note"]
        # A note that already ends with a period closes the sentence.
        if not sentence.endswith("."):
            sentence += "."
        sentences.append(sentence)
    if len(links) > LINKS_SHOWN:
        sentences.append(OMITTED_SENTENCE)
    keys = analysis.keys(required)
    if keys:
        sentences.append(KEY_SENTENCE % _cite(keys))
    unlinked = [p for p in required if p in analysis.unlinked_keys]
    if unlinked:
        sentences.append(UNLINKED_SENTENCE % _cite(unlinked))
    if not required:
        sentences.append(NO_LINK_SENTENCE)
    return " ".join(sentences)


def _warnings(
    analysis: _Analysis, cited_premises: List[str], extra: List[str]
) -> List[str]:
    unbounded = [r["output_id"] for r in analysis.results if "lower_bound" not in r]
    warnings = [WARNING_UNBOUNDED % _cite(unbounded)] if unbounded else []
    warnings += [WARNING_UNLINKED_KEY % premise for premise in analysis.unlinked_keys]
    linked_any = frozenset(link["assumption_id"] for link in analysis.links)
    cited = frozenset(cited_premises)
    for premise in analysis.premises:
        premise_id = premise["assumption_id"]
        if not premise["is_key"] and premise_id not in linked_any:
            if premise_id not in cited:
                warnings.append(WARNING_UNLINKED % premise_id)
    return warnings + extra


def _envelope(scope: str) -> Dict[str, Any]:
    return {"status": "completed", "review_status": REVIEW_STATUS, "scope": scope}


def _template_draft(
    params: Dict[str, Any], analysis: _Analysis, options: Dict[str, Any]
) -> Dict[str, Any]:
    cap = options.get("max_conclusions", DEFAULT_MAX_CONCLUSIONS)
    conclusions: List[Dict[str, Any]] = []
    cited_premises: List[str] = []
    for number, group in enumerate(analysis.groups[:cap]):
        output_ids = [result["output_id"] for result in group]
        required = analysis.required(output_ids)
        cited_premises += required
        conclusions.append(
            {
                "conclusion_id": f"c{number + 1}",
                "statement": _statement(group, analysis.trajectories[number], required),
                "cited_outputs": output_ids,
                "cited_assumptions": required,
                "key_dependency_flag": bool(analysis.keys(required)),
                "sensitivity_note": _note(analysis, output_ids, required),
            }
        )
    summary = ""
    if options.get("include_summary", False):
        run = params["model_run"]
        summary = SUMMARY_SENTENCE % (run["run_label"], run["scope"], run["horizon"])
        flagged = [c["conclusion_id"] for c in conclusions if c["key_dependency_flag"]]
        if flagged:
            summary += KEY_CONCLUSIONS_SENTENCE % ", ".join(flagged)
        else:
            summary += NO_KEY_CONCLUSION_SENTENCE
    extra: List[str] = []
    uncovered = frozenset(
        result["output_id"] for group in analysis.groups[cap:] for result in group
    )
    if uncovered:
        missed = [
            r["output_id"] for r in analysis.results if r["output_id"] in uncovered
        ]
        extra.append(WARNING_CAP % _cite(missed))
    result = _envelope(params["model_run"]["scope"])
    result.update(draft_source="template", summary=summary, conclusions=conclusions)
    result["warnings"] = _warnings(analysis, cited_premises, extra)
    return result


def _scaffold(
    params: Dict[str, Any], analysis: _Analysis, options: Dict[str, Any]
) -> Dict[str, Any]:
    slots: List[Dict[str, Any]] = []
    cited_premises: List[str] = []
    for number, group in enumerate(analysis.groups):
        output_ids = [result["output_id"] for result in group]
        required = analysis.required(output_ids)
        cited_premises += required
        facts = []
        for result in group:
            fact = {key: result[key] for key in ("output_id", "metric", "period")}
            fact.update(value=result["value"], unit=result["unit"])
            if "lower_bound" in result:
                fact.update(
                    lower_bound=result["lower_bound"],
                    upper_bound=result["upper_bound"],
                    spans_zero=_spans_zero(result),
                )
            facts.append(fact)
        trajectory = analysis.trajectories[number]
        path = None
        if trajectory is not None:
            path = {"first": trajectory[0], "last": trajectory[1]}
            path["change"] = _render(trajectory[2])
            if trajectory[3] is not None:
                path["percent_change"] = _render(trajectory[3])
        links = [
            {
                "assumption_id": link["assumption_id"],
                "output_id": link["output_id"],
                "effect": link["effect"],
                "is_key": link["assumption_id"] in analysis.key_ids,
            }
            for link in analysis.touching(output_ids)
        ]
        slots.append(
            {
                "slot_id": f"c{number + 1}",
                "required_outputs": output_ids,
                "required_assumptions": required,
                "key_dependency_flag": bool(analysis.keys(required)),
                "required_caveat_ids": analysis.keys(required),
                "facts": facts,
                "trajectory": path,
                "links": links,
            }
        )
    result = _envelope(params["model_run"]["scope"])
    result["slots"] = slots
    result["rules"] = {
        "citation_syntax": "[<id>]",
        "max_conclusions": options.get("max_conclusions", DEFAULT_MAX_CONCLUSIONS),
        "statement_max_chars": STATEMENT_MAX,
        "note_max_chars": NOTE_MAX,
        "summary_max_chars": SUMMARY_MAX,
    }
    result["warnings"] = _warnings(analysis, cited_premises, [])
    return result


# --------------------------------------------------------------------------
# The draft check (check_draft): codes 5 to 11
# --------------------------------------------------------------------------


class _Admitted:
    """What supports a figure in one slot: values, identifiers and texts."""

    __slots__ = ("values", "identifiers", "tokens", "runs", "words")

    def __init__(
        self, values: List[Decimal], identifiers: frozenset, texts: List[str]
    ) -> None:
        self.values = values
        self.identifiers = identifiers
        self.tokens: set = set()
        self.runs: set = set()
        self.words: set = set()
        for text in texts:
            self.tokens.update(match.group() for match in _ALNUM_RE.finditer(text))
            self.words.update(
                match.group().translate(_FOLD) for match in _WORD_RE.finditer(text)
            )
            reduced = _without_mixed_tokens(_TOKEN_IN_BRACKETS_RE.sub(" ", text))
            self.runs.update(run for run, _ in _candidates(reduced))


def _is_mixed(token: str) -> bool:
    """An alphanumeric token holding a digit and also a letter or _."""
    return bool(_DIGIT_RE.search(token)) and bool(_LETTER_RE.search(token))


def _without_mixed_tokens(text: str) -> str:
    return _ALNUM_RE.sub(lambda m: " " if _is_mixed(m.group()) else m.group(), text)


def _candidates(text: str) -> List[Tuple[str, int]]:
    """Each figure candidate and where it ends.

    A comma or point that ends a run is punctuation, not part of the candidate.
    """
    found = []
    for match in _SPAN_RE.finditer(text):
        run = match.group().rstrip(".,")
        if run:
            found.append((run, match.start() + len(run)))
    return found


def _rounds_to(value: Decimal, places: int, number: Decimal) -> bool:
    """Whether the value, rounded half-up to the places written, equals it."""
    if places >= max(0, -value.as_tuple().exponent):
        return value == number
    quantum = Decimal((0, (1,), -places))
    return value.quantize(quantum, rounding=ROUND_HALF_UP, context=_CTX) == number


def _value_supports(run: str, scale: Optional[Decimal], values: List[Decimal]) -> bool:
    number = Decimal(run.replace(",", ""))
    places = len(run.split(".")[1]) if "." in run else 0
    for value in values:
        size = value.copy_abs()
        if _rounds_to(size, places, number):
            return True
        if scale is not None and _rounds_to(_CTX.divide(size, scale), places, number):
            return True
    return False


def _check_figures(
    text: str, field: str, index: Optional[int], admitted: _Admitted
) -> None:
    def unsupported(reason: str) -> None:
        _fail(DRAFT_UNSUPPORTED_FIGURE, reason, field, index)

    if _has_other_decimal_digit(text):
        unsupported("non_ascii_digit")
    # Bracketed ids are removed first, each replaced by one space.
    reduced = _TOKEN_IN_BRACKETS_RE.sub(" ", text)
    for match in _ALNUM_RE.finditer(reduced):
        token = match.group()
        if _is_mixed(token) and token not in admitted.identifiers:
            if token not in admitted.tokens:
                unsupported("unsupported_token")
    remaining = _without_mixed_tokens(reduced)
    for run, end in _candidates(remaining):
        # The same characters as a candidate of an admitted text support any
        # candidate; any other candidate must be a number with a value.
        if run in admitted.runs:
            continue
        if _NUMBER_RE.fullmatch(run) is None:
            unsupported("unsupported_number")
        following = _FOLLOWING_WORD_RE.match(remaining, end)
        scale = None
        if following is not None:
            scale = SCALES.get(following.group(1).translate(_FOLD))
        if not _value_supports(run, scale, admitted.values):
            unsupported("unsupported_number")
    for match in _WORD_RE.finditer(reduced):
        word = match.group().translate(_FOLD)
        if word in NUMBER_WORDS and word not in admitted.words:
            unsupported("unsupported_number_word")


def _numeric(text: Optional[str]) -> List[Decimal]:
    if text is not None and _DECIMAL_RE.fullmatch(text) is not None:
        return [Decimal(text)]
    return []


def _admitted(
    params: Dict[str, Any],
    analysis: _Analysis,
    identifiers: frozenset,
    output_ids: Optional[List[str]],
    premise_ids: Optional[List[str]],
) -> _Admitted:
    """The admitted values and texts of a conclusion, or with None of the summary."""
    outputs = None if output_ids is None else frozenset(output_ids)
    premises = None if premise_ids is None else frozenset(premise_ids)
    values: List[Decimal] = []
    texts: List[str] = [
        params["model_run"]["horizon"],
        params["model_run"]["run_label"],
    ]
    groups: set = set()
    for result in analysis.results:
        if outputs is None or result["output_id"] in outputs:
            for key in ("value", "lower_bound", "upper_bound"):
                values += _numeric(result.get(key))
            texts += [result["metric"], result["period"], result["unit"]]
            groups.add(analysis.group_of[result["output_id"]])
    for number in sorted(groups):
        trajectory = analysis.trajectories[number]
        if trajectory is not None:
            values.append(trajectory[2])
            if trajectory[3] is not None:
                values.append(trajectory[3])
    for premise in analysis.premises:
        if premises is None or premise["assumption_id"] in premises:
            values += _numeric(premise.get("value"))
            texts += [premise["statement"], premise.get("value", "")]
    for link in analysis.links:
        both = outputs is None or (
            link["output_id"] in outputs and link["assumption_id"] in premises
        )
        if both and "note" in link:
            texts.append(link["note"])
    return _Admitted(values, identifiers, texts)


def _check_draft(
    params: Dict[str, Any], analysis: _Analysis, options: Dict[str, Any]
) -> Dict[str, Any]:
    draft = params["draft"]
    conclusions = draft["conclusions"]
    if len(conclusions) > options.get("max_conclusions", DEFAULT_MAX_CONCLUSIONS):
        _fail(DRAFT_TOO_MANY_CONCLUSIONS, "too_many_conclusions", "draft.conclusions")
    result_ids = frozenset(r["output_id"] for r in analysis.results)
    premise_ids = frozenset(p["assumption_id"] for p in analysis.premises)
    paths = [f"draft.conclusions[{index}]." for index in range(len(conclusions))]
    # Each rule runs over every conclusion before the next; codes 6 and 11
    # then check the summary.
    for index, conclusion in enumerate(conclusions):
        for key, own, other, crossed in (
            ("cited_outputs", result_ids, premise_ids, "premise_listed_as_result"),
            ("cited_assumptions", premise_ids, result_ids, "result_listed_as_premise"),
        ):
            for item in conclusion[key]:
                if item in other:
                    _fail(DRAFT_UNKNOWN_REFERENCE, crossed, paths[index] + key, index)
                if item not in own:
                    _fail(
                        DRAFT_UNKNOWN_REFERENCE, "unknown_id", paths[index] + key, index
                    )
        for key in ("statement", "sensitivity_note"):
            for token in _TOKEN_IN_BRACKETS_RE.findall(conclusion[key]):
                if token not in result_ids | premise_ids:
                    path = paths[index] + key
                    _fail(DRAFT_UNKNOWN_REFERENCE, "unknown_id", path, index)
    for token in _TOKEN_IN_BRACKETS_RE.findall(draft["summary"]):
        if token not in result_ids | premise_ids:
            _fail(DRAFT_UNKNOWN_REFERENCE, "unknown_id", "draft.summary")
    for index, conclusion in enumerate(conclusions):
        cited = set(conclusion["cited_outputs"]) | set(conclusion["cited_assumptions"])
        if set(_TOKEN_IN_BRACKETS_RE.findall(conclusion["statement"])) != cited:
            path = paths[index] + "statement"
            _fail(DRAFT_CITATION_MISMATCH, "citation_mismatch", path, index)
    required = [analysis.required(c["cited_outputs"]) for c in conclusions]
    for index, conclusion in enumerate(conclusions):
        if not set(required[index]) <= set(conclusion["cited_assumptions"]):
            path = paths[index] + "cited_assumptions"
            _fail(DRAFT_PREMISE_MISSING, "premise_missing", path, index)
    keys = [analysis.keys(premises) for premises in required]
    for index, conclusion in enumerate(conclusions):
        if keys[index] and not conclusion["key_dependency_flag"]:
            path = paths[index] + "key_dependency_flag"
            _fail(DRAFT_KEY_FLAG_MISSING, "key_flag_missing", path, index)
    for index, conclusion in enumerate(conclusions):
        noted = set(_TOKEN_IN_BRACKETS_RE.findall(conclusion["sensitivity_note"]))
        if not set(keys[index]) <= noted:
            path = paths[index] + "sensitivity_note"
            _fail(DRAFT_CAVEAT_MISSING, "caveat_missing", path, index)
    identifiers = frozenset(
        list(result_ids | premise_ids)
        + [params["model_run"]["run_label"]]
        + [f"c{number}" for number in range(1, len(conclusions) + 1)]
    )
    for index, conclusion in enumerate(conclusions):
        admitted = _admitted(
            params,
            analysis,
            identifiers,
            conclusion["cited_outputs"],
            conclusion["cited_assumptions"],
        )
        for key in ("statement", "sensitivity_note"):
            _check_figures(conclusion[key], paths[index] + key, index, admitted)
    everything = _admitted(params, analysis, identifiers, None, None)
    _check_figures(draft["summary"], "draft.summary", None, everything)
    returned = []
    cited_premises: List[str] = []
    cited_results: set = set()
    extra: List[str] = []
    for index, conclusion in enumerate(conclusions):
        returned.append({"conclusion_id": f"c{index + 1}"})
        returned[-1].update((key, conclusion[key]) for key in CONCLUSION_KEYS)
        cited_premises += conclusion["cited_assumptions"]
        cited_results.update(conclusion["cited_outputs"])
        if conclusion["key_dependency_flag"] and not keys[index]:
            extra.append(WARNING_FLAG % f"c{index + 1}")
    uncited = [
        r["output_id"] for r in analysis.results if r["output_id"] not in cited_results
    ]
    if uncited:
        extra.append(WARNING_UNCITED % _cite(uncited))
    result = _envelope(params["model_run"]["scope"])
    result.update(draft_source="caller_draft", summary=draft["summary"])
    result["conclusions"] = returned
    result["warnings"] = _warnings(analysis, cited_premises, extra)
    return result


def _respond(params: Any) -> Dict[str, Any]:
    params = _validate(params)
    links = params.get("sensitivities", [])
    _check_inputs(params["outputs"], params["assumptions"], links)
    analysis = _Analysis(params["outputs"], params["assumptions"], links)
    options = params.get("options", {})
    if params["action"] == DRAFT:
        return _template_draft(params, analysis, options)
    if params["action"] == SCAFFOLD:
        return _scaffold(params, analysis, options)
    return _check_draft(params, analysis, options)


class ForecastOutputConclusionDrafterSkill(BaseSkill):
    """Draft, scaffold and check referenced conclusions from one forecast run."""

    @property
    def manifest(self) -> Dict[str, Any]:
        return MANIFEST

    def execute(self, params: Dict[str, Any]) -> Dict[str, Any]:
        try:
            return _respond(params)
        except _ContractError as error:
            return {
                "status": "error",
                "error": {"code": error.code, "detail": error.detail},
            }
        except Exception as error:
            return {
                "status": "error",
                "error": {
                    "code": INTERNAL_ERROR,
                    "detail": {
                        "reason": "internal_error",
                        "exception": type(error).__name__,
                    },
                },
            }
