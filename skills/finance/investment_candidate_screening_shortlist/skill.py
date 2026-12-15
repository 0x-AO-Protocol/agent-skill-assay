"""Screen candidate records and order the eligible ones into a shortlist.

The skill reads only the request: the practice focus (allowed segments and
sectors, and the attributes that record an asset's condition), the exclusion
rules, the candidate company and asset records, the ranking priorities with
their directions, and the shortlist size. It sets aside every candidate
outside the focus or caught by a rule, orders the rest by the priorities with
exact decimal comparisons, cuts the list at the shortlist size, and writes each
placement reason and the summary from fixed sentence templates. The shortlist
always awaits a practitioner's approval. An asset's condition is reported from
its recorded attributes only; nothing is inspected.

execute() makes no model call and uses no network, clock, file or
environment. A contract violation returns an error envelope with a code from
the closed registry below and a fixed reason; an unexpected internal fault
returns the one-code fault registry entry INTERNAL_ERROR.
"""

import re
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

from skill_assay.core.base_skill import BaseSkill

REGISTRY_ID = "finance/investment_candidate_screening_shortlist"
VERSION = "0.1.0"

# --------------------------------------------------------------------------
# Closed registries
# --------------------------------------------------------------------------

INVALID_REQUEST = "INVALID_REQUEST"
DUPLICATE_IDENTIFIER = "DUPLICATE_IDENTIFIER"
ATTRIBUTE_MISSING = "ATTRIBUTE_MISSING"
RULE_TYPE_MISMATCH = "RULE_TYPE_MISMATCH"
ORDERING_UNJUSTIFIED = "ORDERING_UNJUSTIFIED"
TIE_AT_CUTOFF = "TIE_AT_CUTOFF"

# The closed registry. Checks 3 and 6 can both return the two attribute codes.
ERROR_REGISTRY = (
    INVALID_REQUEST,
    DUPLICATE_IDENTIFIER,
    ATTRIBUTE_MISSING,
    RULE_TYPE_MISMATCH,
    ORDERING_UNJUSTIFIED,
    TIE_AT_CUTOFF,
)
INTERNAL_ERROR = "INTERNAL_ERROR"
FAULT_REGISTRY = (INTERNAL_ERROR,)

AWAITING_APPROVAL = "awaiting_practitioner_approval"
RECORDS_ONLY = "records_only"

COMPANY = "company"
ASSET = "asset"
KINDS = (COMPANY, ASSET)

IN_LIST = "in_list"
NOT_IN_LIST = "not_in_list"
BELOW_THRESHOLD = "below_threshold"
ABOVE_THRESHOLD = "above_threshold"
LIST_CONDITIONS = (IN_LIST, NOT_IN_LIST)
CONDITIONS = (IN_LIST, NOT_IN_LIST, BELOW_THRESHOLD, ABOVE_THRESHOLD)

HIGHER_FIRST = "higher_first"
LOWER_FIRST = "lower_first"
DIRECTIONS = (HIGHER_FIRST, LOWER_FIRST)
DIRECTION_WORDS = {HIGHER_FIRST: "higher first", LOWER_FIRST: "lower first"}

PRACTICE_FOCUS = "practice_focus"
EXCLUSION_RULE = "exclusion_rule"
CONDITION_RULE = "condition_rule"

# segment, sector and kind are text attributes of every candidate.
CANDIDATE_FIELDS = ("segment", "sector", "kind")
RESERVED_NAMES = ("segment", "sector", "kind", "candidate_label")

REQUEST_KEYS = (
    "practice_criteria",
    "exclusion_rules",
    "candidates",
    "ranking_priorities",
    "shortlist_size",
)
CRITERIA_KEYS = ("allowed_segments", "allowed_sectors", "condition_attributes")
RULE_KEYS = ("rule_id", "attribute", "condition", "values", "threshold")
CANDIDATE_KEYS = (
    "candidate_label",
    "kind",
    "segment",
    "sector",
    "descriptive_attributes",
    "financial_attributes",
)
ATTRIBUTE_KEYS = ("name", "value")
PRIORITY_KEYS = ("attribute", "direction")

MAX_FOCUS_ENTRIES = 100
MAX_SHORT_TEXT = 64
MAX_CONDITION_ATTRIBUTES = 20
MAX_RULES = 50
MAX_LIST_VALUES = 100
MAX_CANDIDATES = 500
MAX_ATTRIBUTES = 50
MAX_TEXT_VALUE = 256
MAX_PRIORITIES = 20
MAX_SHORTLIST = 50
NAMED_ITEMS = 3
CONDITION_ITEMS = 5
CONDITION_TEXT_SHOWN = 40

# Every pattern is ASCII-only and matched against the whole string.
_NAME_RE = re.compile(r"[a-z][a-z0-9_]{0,63}", re.ASCII)
_LABEL_RE = re.compile(r"[a-z0-9_]{1,64}", re.ASCII)
_RULE_ID_RE = re.compile(r"[a-z0-9_]{1,40}", re.ASCII)
_DECIMAL_RE = re.compile(r"-?(?:0|[1-9][0-9]{0,14})(?:\.[0-9]{1,6})?", re.ASCII)
# A control character (U+0000 to U+001F, U+007F to U+009F) or a lone surrogate.
_BAD_TEXT_RE = re.compile(r"[\x00-\x1f\x7f-\x9f\ud800-\udfff]", re.ASCII)

# The sentence templates of the placement reason and the summary.
RANK_SENTENCE = "Rank %d of %d eligible candidate(s)."
FOCUS_SENTENCE = "Inside the practice focus (segment %s; sector %s); "
RULES_PASSED = "exclusion rules passed: %d of %d."
NO_RULES = "no exclusion rules were configured."
ORDERED_SENTENCE = "Ordered by %s; values: %s."
PRIORITY_PHRASE = "%s (%s)"
VALUE_PHRASE = "%s %s"
MORE_PHRASE = "and %d more"
ONLY_SENTENCE = "Only eligible candidate; no ordering was needed."
TIED_SENTENCE = "Tied with %s on every priority; listed in input order."
PLACED_SENTENCE = "Placed above %s on %s: %s vs %s."
LOWEST_SENTENCE = "Lowest-placed eligible candidate."
RECORDED_SENTENCE = "Recorded condition: %s."
TEXT_ON_RECORD = "%s (text on record)"
NONE_RECORDED_SENTENCE = (
    "No designated condition attribute is recorded for this asset; condition was "
    "not assessed."
)
NONE_DESIGNATED_SENTENCE = (
    "No condition attributes were designated; condition was not assessed."
)
SUMMARY_SENTENCES = (
    "%d candidate record(s) screened: %d set aside by the practice focus, %d by "
    "exclusion rules (%d of them on condition attributes); %d eligible, %s; %d "
    "shortlisted and awaiting practitioner approval. Only the supplied records "
    "were used; no physical inspection was performed or inferred."
)
ORDERED_BY = "ordered by %s"
ORDERING_NOT_NEEDED = "ordering not needed"

PARAMETERS = {
    "type": "object",
    "properties": {
        "practice_criteria": {
            "type": "object",
            "description": (
                "Required. allowed_segments and allowed_sectors (1 to 100 texts "
                "of 1 to 64 characters each, matched exactly and case-sensitively) "
                "and optional condition_attributes (up to 20 attribute names that "
                "record an asset's condition)."
            ),
        },
        "exclusion_rules": {
            "type": "array",
            "description": (
                "Required. 0 to 50 rules applied in order, each with rule_id, "
                "attribute and condition: in_list or not_in_list with values, or "
                "below_threshold or above_threshold with a decimal-string "
                "threshold."
            ),
        },
        "candidates": {
            "type": "array",
            "description": (
                "Required. 1 to 500 records, each with candidate_label, kind "
                "(company or asset), segment, sector, optional "
                "descriptive_attributes (text values) and 1 to 50 "
                "financial_attributes (decimal-string values)."
            ),
        },
        "ranking_priorities": {
            "type": "array",
            "description": (
                "Up to 20 of attribute and direction (higher_first or "
                "lower_first), in priority order; needed when two or more "
                "candidates are eligible."
            ),
        },
        "shortlist_size": {
            "type": "integer",
            "description": (
                "Required. The largest number of eligible candidates to "
                "shortlist, a JSON integer written without a fraction or an "
                "exponent, from 1 to 50; fewer are shortlisted when fewer are "
                "eligible."
            ),
        },
    },
    "required": [
        "practice_criteria",
        "exclusion_rules",
        "candidates",
        "shortlist_size",
    ],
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
    code: str,
    reason: str,
    field: Optional[str] = None,
    candidate_index: Optional[int] = None,
    rule_index: Optional[int] = None,
) -> None:
    """Raise a contract error. The detail never holds an input value."""
    detail: Dict[str, Any] = {"reason": reason}
    if field is not None:
        detail["field"] = field
    if candidate_index is not None:
        detail["candidate_index"] = candidate_index
    if rule_index is not None:
        detail["rule_index"] = rule_index
    raise _ContractError(code, detail)


# --------------------------------------------------------------------------
# Request validation (INVALID_REQUEST)
# --------------------------------------------------------------------------


class _Rule:
    __slots__ = ("rule_id", "attribute", "condition", "values", "listed", "threshold")

    def __init__(self) -> None:
        self.rule_id = ""
        self.attribute = ""
        self.condition = ""
        self.values: Optional[List[str]] = None
        self.listed: frozenset = frozenset()
        self.threshold: Optional[Decimal] = None


class _Candidate:
    __slots__ = (
        "index",
        "label",
        "kind",
        "segment",
        "sector",
        "named",
        "texts",
        "numbers",
    )

    def __init__(self, index: int) -> None:
        self.index = index
        self.label = ""
        self.kind = ""
        self.segment = ""
        self.sector = ""
        # Attribute names with their paths, in reading order.
        self.named: List[Tuple[str, str]] = []
        self.texts: Dict[str, str] = {}
        self.numbers: Dict[str, Tuple[str, Decimal]] = {}


class _Priority:
    __slots__ = ("attribute", "direction")

    def __init__(self, attribute: str, direction: str) -> None:
        self.attribute = attribute
        self.direction = direction


class _Request:
    __slots__ = (
        "segments",
        "sectors",
        "condition",
        "rules",
        "candidates",
        "priorities",
        "size",
    )

    def __init__(self) -> None:
        self.segments: List[str] = []
        self.sectors: List[str] = []
        self.condition: List[str] = []
        self.rules: List[_Rule] = []
        self.candidates: List[_Candidate] = []
        self.priorities: List[_Priority] = []
        self.size = 0


def _object(value: Any, field: Optional[str]) -> Dict[str, Any]:
    if not isinstance(value, dict):
        _fail(INVALID_REQUEST, "not_an_object", field)
    return value


def _known_keys(
    value: Dict[str, Any], allowed: Tuple[str, ...], field: Optional[str]
) -> None:
    # The detail names the object, never the unknown key itself.
    for key in value:
        if key not in allowed:
            _fail(INVALID_REQUEST, "unknown_key", field)


def _get(container: Dict[str, Any], prefix: str, key: str) -> Tuple[Any, str]:
    path = f"{prefix}.{key}" if prefix else key
    if key not in container:
        _fail(INVALID_REQUEST, "missing_field", path)
    return container[key], path


def _array(value: Any, field: str, low: int, high: int) -> List[Any]:
    if not isinstance(value, list):
        _fail(INVALID_REQUEST, "wrong_type", field)
    if not low <= len(value) <= high:
        _fail(INVALID_REQUEST, "count_out_of_range", field)
    return value


def _patterned(value: Any, pattern: Any, field: str) -> str:
    """A string that matches its ASCII pattern in full."""
    if not isinstance(value, str):
        _fail(INVALID_REQUEST, "wrong_type", field)
    if pattern.fullmatch(value) is None:
        _fail(INVALID_REQUEST, "invalid_value", field)
    return value


def _choice(value: Any, allowed: Tuple[str, ...], field: str) -> str:
    if not isinstance(value, str):
        _fail(INVALID_REQUEST, "wrong_type", field)
    if value not in allowed:
        _fail(INVALID_REQUEST, "invalid_value", field)
    return value


def _text(value: Any, field: str, low: int, high: Optional[int]) -> str:
    """Free text: no control character, no lone surrogate, length in code points."""
    if not isinstance(value, str):
        _fail(INVALID_REQUEST, "wrong_type", field)
    if _BAD_TEXT_RE.search(value) is not None:
        _fail(INVALID_REQUEST, "invalid_value", field)
    if len(value) < low or (high is not None and len(value) > high):
        _fail(INVALID_REQUEST, "length_out_of_range", field)
    return value


def _decimal(value: Any, field: str) -> Decimal:
    """A decimal string, parsed only after its ASCII grammar matched in full."""
    return Decimal(_patterned(value, _DECIMAL_RE, field))


def _check_criteria(params: Dict[str, Any], request: _Request) -> None:
    value, prefix = _get(params, "", "practice_criteria")
    criteria = _object(value, prefix)
    _known_keys(criteria, CRITERIA_KEYS, prefix)
    for key in ("allowed_segments", "allowed_sectors"):
        value, path = _get(criteria, prefix, key)
        items = _array(value, path, 1, MAX_FOCUS_ENTRIES)
        texts = [
            _text(item, f"{path}[{index}]", 1, MAX_SHORT_TEXT)
            for index, item in enumerate(items)
        ]
        if key == "allowed_segments":
            request.segments = texts
        else:
            request.sectors = texts
    if "condition_attributes" in criteria:
        path = f"{prefix}.condition_attributes"
        items = _array(
            criteria["condition_attributes"], path, 0, MAX_CONDITION_ATTRIBUTES
        )
        request.condition = [
            _patterned(item, _NAME_RE, f"{path}[{index}]")
            for index, item in enumerate(items)
        ]


def _check_rule(entry: Any, prefix: str) -> _Rule:
    entry = _object(entry, prefix)
    _known_keys(entry, RULE_KEYS, prefix)
    rule = _Rule()
    value, path = _get(entry, prefix, "rule_id")
    rule.rule_id = _patterned(value, _RULE_ID_RE, path)
    value, path = _get(entry, prefix, "attribute")
    rule.attribute = _patterned(value, _NAME_RE, path)
    if rule.attribute == "candidate_label":
        _fail(INVALID_REQUEST, "reserved_name", path)
    value, path = _get(entry, prefix, "condition")
    rule.condition = _choice(value, CONDITIONS, path)
    listing = rule.condition in LIST_CONDITIONS
    if listing:
        value, path = _get(entry, prefix, "values")
        items = _array(value, path, 1, MAX_LIST_VALUES)
        rule.values = [
            _text(item, f"{path}[{index}]", 0, None) for index, item in enumerate(items)
        ]
        rule.listed = frozenset(rule.values)
    elif "values" in entry:
        _fail(INVALID_REQUEST, "field_not_allowed", f"{prefix}.values")
    if not listing:
        value, path = _get(entry, prefix, "threshold")
        rule.threshold = _decimal(value, path)
    elif "threshold" in entry:
        _fail(INVALID_REQUEST, "field_not_allowed", f"{prefix}.threshold")
    return rule


def _attribute_item(item: Any, prefix: str) -> Tuple[str, Any, str]:
    item = _object(item, prefix)
    _known_keys(item, ATTRIBUTE_KEYS, prefix)
    value, path = _get(item, prefix, "name")
    name = _patterned(value, _NAME_RE, path)
    if name in RESERVED_NAMES:
        _fail(INVALID_REQUEST, "reserved_name", path)
    value = _get(item, prefix, "value")[0]
    return name, value, path


def _check_candidate(entry: Any, index: int) -> _Candidate:
    prefix = f"candidates[{index}]"
    entry = _object(entry, prefix)
    _known_keys(entry, CANDIDATE_KEYS, prefix)
    candidate = _Candidate(index)
    value, path = _get(entry, prefix, "candidate_label")
    candidate.label = _patterned(value, _LABEL_RE, path)
    value, path = _get(entry, prefix, "kind")
    candidate.kind = _choice(value, KINDS, path)
    value, path = _get(entry, prefix, "segment")
    candidate.segment = _text(value, path, 1, MAX_SHORT_TEXT)
    value, path = _get(entry, prefix, "sector")
    candidate.sector = _text(value, path, 1, MAX_SHORT_TEXT)
    if "descriptive_attributes" in entry:
        path = f"{prefix}.descriptive_attributes"
        items = _array(entry["descriptive_attributes"], path, 0, MAX_ATTRIBUTES)
        for number, item in enumerate(items):
            name, raw, name_path = _attribute_item(item, f"{path}[{number}]")
            text = _text(raw, f"{path}[{number}].value", 0, MAX_TEXT_VALUE)
            candidate.named.append((name, name_path))
            candidate.texts[name] = text
    value, path = _get(entry, prefix, "financial_attributes")
    for number, item in enumerate(_array(value, path, 1, MAX_ATTRIBUTES)):
        name, raw, name_path = _attribute_item(item, f"{path}[{number}]")
        figure = _decimal(raw, f"{path}[{number}].value")
        candidate.named.append((name, name_path))
        candidate.numbers[name] = (raw, figure)
    return candidate


def _check_priorities(params: Dict[str, Any], request: _Request) -> None:
    if "ranking_priorities" not in params:
        return
    path = "ranking_priorities"
    items = _array(params[path], path, 0, MAX_PRIORITIES)
    for index, entry in enumerate(items):
        prefix = f"{path}[{index}]"
        entry = _object(entry, prefix)
        _known_keys(entry, PRIORITY_KEYS, prefix)
        value, field = _get(entry, prefix, "attribute")
        attribute = _patterned(value, _NAME_RE, field)
        value, field = _get(entry, prefix, "direction")
        direction = _choice(value, DIRECTIONS, field)
        request.priorities.append(_Priority(attribute, direction))


def _validate(params: Any) -> _Request:
    """Check the request field by field, in the order of the input table."""
    if not isinstance(params, dict):
        _fail(INVALID_REQUEST, "not_an_object")
    _known_keys(params, REQUEST_KEYS, None)
    request = _Request()
    _check_criteria(params, request)
    value, path = _get(params, "", "exclusion_rules")
    for index, entry in enumerate(_array(value, path, 0, MAX_RULES)):
        request.rules.append(_check_rule(entry, f"exclusion_rules[{index}]"))
    value, path = _get(params, "", "candidates")
    for index, entry in enumerate(_array(value, path, 1, MAX_CANDIDATES)):
        request.candidates.append(_check_candidate(entry, index))
    _check_priorities(params, request)
    value, path = _get(params, "", "shortlist_size")
    if not isinstance(value, int) or isinstance(value, bool):
        _fail(INVALID_REQUEST, "wrong_type", path)
    if not 1 <= value <= MAX_SHORTLIST:
        _fail(INVALID_REQUEST, "invalid_value", path)
    request.size = value
    return request


# --------------------------------------------------------------------------
# Repeated identifiers (DUPLICATE_IDENTIFIER)
# --------------------------------------------------------------------------


def _unique(items: List[str], path: str) -> None:
    seen: set = set()
    for index, item in enumerate(items):
        if item in seen:
            _fail(DUPLICATE_IDENTIFIER, "duplicate_entry", f"{path}[{index}]")
        seen.add(item)


def _check_duplicates(request: _Request) -> None:
    _unique(request.segments, "practice_criteria.allowed_segments")
    _unique(request.sectors, "practice_criteria.allowed_sectors")
    _unique(request.condition, "practice_criteria.condition_attributes")
    rule_ids: set = set()
    for index, rule in enumerate(request.rules):
        if rule.rule_id in rule_ids:
            path = f"exclusion_rules[{index}].rule_id"
            _fail(DUPLICATE_IDENTIFIER, "duplicate_entry", path)
        rule_ids.add(rule.rule_id)
        if rule.values is not None:
            _unique(rule.values, f"exclusion_rules[{index}].values")
    labels: set = set()
    for candidate in request.candidates:
        if candidate.label in labels:
            path = f"candidates[{candidate.index}].candidate_label"
            _fail(DUPLICATE_IDENTIFIER, "duplicate_entry", path)
        labels.add(candidate.label)
        names: set = set()
        for name, path in candidate.named:
            if name in names:
                _fail(DUPLICATE_IDENTIFIER, "duplicate_entry", path)
            names.add(name)
    attributes: set = set()
    for index, priority in enumerate(request.priorities):
        if priority.attribute in attributes:
            path = f"ranking_priorities[{index}].attribute"
            _fail(DUPLICATE_IDENTIFIER, "duplicate_entry", path)
        attributes.add(priority.attribute)


# --------------------------------------------------------------------------
# Attribute and type checks, screening
# --------------------------------------------------------------------------


def _lookup(
    candidate: _Candidate, attribute: str
) -> Optional[Tuple[str, Optional[Decimal]]]:
    """The candidate's value as supplied, and its decimal for a financial one."""
    if attribute == "segment":
        return candidate.segment, None
    if attribute == "sector":
        return candidate.sector, None
    if attribute == "kind":
        return candidate.kind, None
    if attribute in candidate.texts:
        return candidate.texts[attribute], None
    if attribute in candidate.numbers:
        return candidate.numbers[attribute]
    return None


def _check_rule_attributes(request: _Request) -> None:
    for index, rule in enumerate(request.rules):
        field = f"exclusion_rules[{index}].attribute"
        for candidate in request.candidates:
            found = _lookup(candidate, rule.attribute)
            if found is None:
                _fail(
                    ATTRIBUTE_MISSING,
                    "attribute_missing",
                    field,
                    candidate.index,
                    index,
                )
            is_number = found[1] is not None
            if rule.condition in LIST_CONDITIONS and is_number:
                _fail(
                    RULE_TYPE_MISMATCH, "list_on_number", field, candidate.index, index
                )
            if rule.condition not in LIST_CONDITIONS and not is_number:
                _fail(
                    RULE_TYPE_MISMATCH,
                    "threshold_on_text",
                    field,
                    candidate.index,
                    index,
                )


def _fires(rule: _Rule, text: str, figure: Optional[Decimal]) -> bool:
    if rule.condition == IN_LIST:
        return text in rule.listed
    if rule.condition == NOT_IN_LIST:
        return text not in rule.listed
    if rule.condition == BELOW_THRESHOLD:
        return figure < rule.threshold
    return figure > rule.threshold


def _set_aside(
    candidate: _Candidate,
    attribute: str,
    condition: str,
    rule_id: str,
    screen: str,
    observed: str,
) -> Dict[str, str]:
    return {
        "candidate_label": candidate.label,
        "failed_attribute": attribute,
        "failed_condition": condition,
        "rule_id": rule_id,
        "screen": screen,
        "observed_value": observed,
    }


def _screen(request: _Request) -> Tuple[List[_Candidate], List[Dict[str, str]]]:
    segments = frozenset(request.segments)
    sectors = frozenset(request.sectors)
    designated = frozenset(request.condition)
    eligible: List[_Candidate] = []
    excluded: List[Dict[str, str]] = []
    for candidate in request.candidates:
        if candidate.segment not in segments:
            excluded.append(
                _set_aside(
                    candidate,
                    "segment",
                    NOT_IN_LIST,
                    PRACTICE_FOCUS,
                    PRACTICE_FOCUS,
                    candidate.segment,
                )
            )
            continue
        if candidate.sector not in sectors:
            excluded.append(
                _set_aside(
                    candidate,
                    "sector",
                    NOT_IN_LIST,
                    PRACTICE_FOCUS,
                    PRACTICE_FOCUS,
                    candidate.sector,
                )
            )
            continue
        fired = None
        for rule in request.rules:
            text, figure = _lookup(candidate, rule.attribute)
            if _fires(rule, text, figure):
                fired = (rule, text)
                break
        if fired is None:
            eligible.append(candidate)
            continue
        rule, text = fired
        screen = CONDITION_RULE if rule.attribute in designated else EXCLUSION_RULE
        excluded.append(
            _set_aside(
                candidate, rule.attribute, rule.condition, rule.rule_id, screen, text
            )
        )
    return eligible, excluded


def _check_priority_attributes(request: _Request, eligible: List[_Candidate]) -> None:
    for index, priority in enumerate(request.priorities):
        field = f"ranking_priorities[{index}].attribute"
        for candidate in eligible:
            found = _lookup(candidate, priority.attribute)
            if found is None:
                _fail(ATTRIBUTE_MISSING, "attribute_missing", field, candidate.index)
            if found[1] is None:
                _fail(
                    RULE_TYPE_MISMATCH, "priority_not_numeric", field, candidate.index
                )


# --------------------------------------------------------------------------
# Ordering and the cut
# --------------------------------------------------------------------------


def _key(candidate: _Candidate, priorities: List[_Priority]) -> Tuple[Decimal, ...]:
    # copy_negate is exact, so higher_first sorts by the negated figure.
    parts: List[Decimal] = []
    for priority in priorities:
        figure = candidate.numbers[priority.attribute][1]
        parts.append(
            figure.copy_negate() if priority.direction == HIGHER_FIRST else figure
        )
    return tuple(parts)


def _order(
    request: _Request, eligible: List[_Candidate]
) -> Tuple[List[_Candidate], List[Tuple[Decimal, ...]], List[int]]:
    """Eligible candidates by key, input order breaking ties, with their ranks."""
    keyed = [
        (_key(candidate, request.priorities), position)
        for position, candidate in enumerate(eligible)
    ]
    keyed = sorted(keyed)
    order = [eligible[position] for _, position in keyed]
    keys = [key for key, _ in keyed]
    ranks: List[int] = []
    for position, key in enumerate(keys):
        if position and key == keys[position - 1]:
            ranks.append(ranks[-1])
        else:
            ranks.append(position + 1)
    return order, keys, ranks


# --------------------------------------------------------------------------
# Placement reasons and the summary
# --------------------------------------------------------------------------


def _closing_count(items: List[str], separator: str) -> str:
    """The items; past three, the first three, then "and <m> more" as one more item."""
    shown = separator.join(items[:NAMED_ITEMS])
    if len(items) > NAMED_ITEMS:
        shown += ", " + MORE_PHRASE % (len(items) - NAMED_ITEMS)
    return shown


def _priority_names(priorities: List[_Priority]) -> str:
    names = [
        PRIORITY_PHRASE % (p.attribute, DIRECTION_WORDS[p.direction])
        for p in priorities
    ]
    return _closing_count(names, ", then ")


def _ordered_sentence(candidate: _Candidate, priorities: List[_Priority]) -> str:
    shown = [
        VALUE_PHRASE % (p.attribute, candidate.numbers[p.attribute][0])
        for p in priorities
    ]
    return ORDERED_SENTENCE % (_priority_names(priorities), _closing_count(shown, ", "))


def _condition(
    candidate: _Candidate, designated: List[str]
) -> Tuple[Optional[str], List[Dict[str, str]]]:
    """The condition sentence of an asset, and every designated value it carries."""
    if candidate.kind != ASSET:
        return None, []
    carried: List[Tuple[str, str, bool]] = []
    for attribute in designated:
        found = _lookup(candidate, attribute)
        if found is not None:
            carried.append((attribute, found[0], found[1] is None))
    values = [{"attribute": a, "value": v} for a, v, _ in carried]
    if not designated:
        return NONE_DESIGNATED_SENTENCE, values
    if not carried:
        return NONE_RECORDED_SENTENCE, values
    shown: List[str] = []
    for attribute, value, is_text in carried[:CONDITION_ITEMS]:
        if is_text and len(value) > CONDITION_TEXT_SHOWN:
            shown.append(TEXT_ON_RECORD % attribute)
        else:
            shown.append(VALUE_PHRASE % (attribute, value))
    return RECORDED_SENTENCE % "; ".join(shown), values


def _comparison(
    candidate: _Candidate, other: _Candidate, priorities: List[_Priority]
) -> Dict[str, str]:
    """The first priority on which the next candidate differs."""
    for priority in priorities:
        mine = candidate.numbers[priority.attribute]
        theirs = other.numbers[priority.attribute]
        if mine[1] != theirs[1]:
            return {
                "compared_with": other.label,
                "attribute": priority.attribute,
                "value": mine[0],
                "other_value": theirs[0],
            }
    raise ValueError("no differing priority")


def _entry(
    request: _Request,
    order: List[_Candidate],
    keys: List[Tuple[Decimal, ...]],
    ranks: List[int],
    position: int,
) -> Dict[str, Any]:
    candidate = order[position]
    priorities = request.priorities
    eligible = len(order)
    tied = [
        order[other].label
        for other in range(eligible)
        if other != position and keys[other] == keys[position]
    ]
    sentences = [RANK_SENTENCE % (ranks[position], eligible)]
    rules = len(request.rules)
    passed = RULES_PASSED % (rules, rules) if rules else NO_RULES
    sentences.append(FOCUS_SENTENCE % (candidate.segment, candidate.sector) + passed)
    if priorities:
        sentences.append(_ordered_sentence(candidate, priorities))
    deciding = None
    if eligible == 1:
        sentences.append(ONLY_SENTENCE)
    elif tied:
        sentences.append(TIED_SENTENCE % _closing_count(tied, ", "))
    elif position + 1 < eligible:
        deciding = _comparison(candidate, order[position + 1], priorities)
        sentences.append(
            PLACED_SENTENCE
            % (
                deciding["compared_with"],
                deciding["attribute"],
                deciding["value"],
                deciding["other_value"],
            )
        )
    else:
        sentences.append(LOWEST_SENTENCE)
    condition, condition_values = _condition(candidate, request.condition)
    if condition is not None:
        sentences.append(condition)
    return {
        "candidate_label": candidate.label,
        "kind": candidate.kind,
        "segment": candidate.segment,
        "sector": candidate.sector,
        "rank": ranks[position],
        "ranking_reason": " ".join(sentences),
        "ranking_values": [
            {"attribute": p.attribute, "value": candidate.numbers[p.attribute][0]}
            for p in priorities
        ],
        "deciding_comparison": deciding,
        "tied_with": tied,
        "condition_values": condition_values,
    }


def _summary(
    request: _Request,
    excluded: List[Dict[str, str]],
    eligible: int,
    shortlisted: int,
) -> str:
    focus = sum(1 for item in excluded if item["screen"] == PRACTICE_FOCUS)
    on_condition = sum(1 for item in excluded if item["screen"] == CONDITION_RULE)
    if eligible >= 2:
        ordering = ORDERED_BY % _priority_names(request.priorities)
    else:
        ordering = ORDERING_NOT_NEEDED
    return SUMMARY_SENTENCES % (
        len(request.candidates),
        focus,
        len(excluded) - focus,
        on_condition,
        eligible,
        ordering,
        shortlisted,
    )


def _shortlist(params: Any) -> Dict[str, Any]:
    request = _validate(params)
    _check_duplicates(request)
    _check_rule_attributes(request)
    eligible, excluded = _screen(request)
    if len(eligible) >= 2 and not request.priorities:
        _fail(ORDERING_UNJUSTIFIED, "no_ranking_priorities", "ranking_priorities")
    _check_priority_attributes(request, eligible)
    order, keys, ranks = _order(request, eligible)
    cut = request.size
    if len(order) > cut and keys[cut - 1] == keys[cut]:
        _fail(TIE_AT_CUTOFF, "tie_at_cutoff", "shortlist_size", order[cut].index)
    shortlist = [
        _entry(request, order, keys, ranks, position)
        for position in range(min(cut, len(order)))
    ]
    return {
        "status": "completed",
        "approval_status": AWAITING_APPROVAL,
        "inspection_scope": RECORDS_ONLY,
        "shortlist": shortlist,
        "not_shortlisted": [
            {"candidate_label": order[position].label, "rank": ranks[position]}
            for position in range(cut, len(order))
        ],
        "excluded": excluded,
        "summary": _summary(request, excluded, len(eligible), len(shortlist)),
    }


class InvestmentCandidateScreeningShortlistSkill(BaseSkill):
    """Screen candidate records and order the eligible ones into a shortlist."""

    @property
    def manifest(self) -> Dict[str, Any]:
        return MANIFEST

    def execute(self, params: Dict[str, Any]) -> Dict[str, Any]:
        try:
            return _shortlist(params)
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
