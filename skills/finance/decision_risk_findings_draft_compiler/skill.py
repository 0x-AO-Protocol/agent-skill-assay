"""Decision risk findings draft compiler: scaffold, checked findings and impacts.

Two actions share one validated request:

  scaffold - returns the item table, the domains and jurisdictions a finding
             may use, the impact methods, the caps and, when the declared
             domains call for it, the six green-technology categories a draft
             must address.
  compile  - checks the caller's findings, coverage and recommendations,
             computes each impact from a cited figure in decimal arithmetic,
             builds the assumptions log and the data lineage, and returns the
             whole result as a draft awaiting practitioner review.

The caller identifies the risks and writes every finding; the skill does not
judge whether a finding, assumption, mitigant or recommendation is correct.
It makes no model call and uses no network, clock, file or environment. Every
amount is a decimal string computed with one private decimal context. A
contract violation returns an error envelope with a code from the closed
registry below; an unexpected internal fault returns the one-code fault
registry entry INTERNAL_ERROR.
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

REGISTRY_ID = "finance/decision_risk_findings_draft_compiler"
VERSION = "0.1.0"

ACTION_SCAFFOLD = "scaffold"
ACTION_COMPILE = "compile"
ACTIONS = (ACTION_SCAFFOLD, ACTION_COMPILE)

# --------------------------------------------------------------------------
# Closed registries
# --------------------------------------------------------------------------

INVALID_REQUEST = "INVALID_REQUEST"
DUPLICATE_KEY = "DUPLICATE_KEY"
UNKNOWN_SOURCE = "UNKNOWN_SOURCE"
DOMAIN_OUT_OF_SCOPE = "DOMAIN_OUT_OF_SCOPE"
JURISDICTION_OUT_OF_SCOPE = "JURISDICTION_OUT_OF_SCOPE"
UNKNOWN_ITEM_REF = "UNKNOWN_ITEM_REF"
IMPACT_NOT_COMPUTABLE = "IMPACT_NOT_COMPUTABLE"
COVERAGE_INCOMPLETE = "COVERAGE_INCOMPLETE"
RECOMMENDATIONS_NOT_PERMITTED = "RECOMMENDATIONS_NOT_PERMITTED"
UNSUPPORTED_FIGURE = "UNSUPPORTED_FIGURE"
INTERNAL_ERROR = "INTERNAL_ERROR"

ERROR_REGISTRY = {
    INVALID_REQUEST: (
        "parameters_not_object",
        "unknown_action",
        "unknown_key",
        "missing_field",
        "invalid_type",
        "invalid_value",
        "out_of_range",
        "size_cap",
        "field_not_allowed",
    ),
    DUPLICATE_KEY: ("duplicate_key",),
    UNKNOWN_SOURCE: ("unknown_source",),
    DOMAIN_OUT_OF_SCOPE: ("domain_not_declared",),
    JURISDICTION_OUT_OF_SCOPE: ("jurisdiction_not_declared",),
    UNKNOWN_ITEM_REF: ("unknown_item_ref",),
    IMPACT_NOT_COMPUTABLE: ("value_not_numeric", "unit_not_currency", "unit_mismatch"),
    COVERAGE_INCOMPLETE: ("category_unaddressed", "covered_and_excluded"),
    RECOMMENDATIONS_NOT_PERMITTED: ("recommendations_not_permitted",),
    UNSUPPORTED_FIGURE: (
        "non_ascii_digit",
        "unsupported_date",
        "unsupported_number",
        "unsupported_token",
        "unsupported_number_word",
    ),
}
FAULT_REGISTRY = {INTERNAL_ERROR: ("internal_error",)}

# --------------------------------------------------------------------------
# Enums, caps, templates and patterns
# --------------------------------------------------------------------------

DECISION_KINDS = ("investment", "operational")
IMPACT_METHODS = ("as_stated", "share_of", "difference")
LIKELIHOOD_BANDS = ("low", "medium", "high")
GREEN_CATEGORIES = (
    "policy_and_incentive_dependence",
    "technology_and_performance",
    "input_and_commodity_prices",
    "permitting_and_environmental_compliance",
    "offtake_and_demand",
    "transition_and_stranded_assets",
)
COVERAGE_TRIGGERS = ("environmental", "clean_technology")
DOCUMENT_STATUS = "draft"
REVIEW_STATE = "awaiting_practitioner_review"

# Text bounds in characters, (shortest, longest).
TITLE = (3, 200)
SUMMARY = (10, 4000)
METRIC = (1, 120)
VALUE = (1, 200)
UNIT = (1, 40)
PERIOD = (1, 40)
SOURCE_DESCRIPTION = (1, 500)
SCOPE_REFERENCE = (1, 128)
DESCRIPTION = (10, 2000)
MITIGANT = (3, 500)
ASSUMPTION = (5, 1000)
REASON = (10, 300)
RECOMMENDATION = (5, 1000)

# List caps, checked before the item shapes.
TOP_LIST_CAPS = (
    ("business_data", 500),
    ("financial_data", 500),
    ("data_sources", 200),
    ("declared_risk_domains", 50),
    ("declared_jurisdictions", 50),
)
MAX_FINDINGS = 100
FINDING_LIST_CAPS = (("mitigants", 20), ("assumptions", 5), ("cited_item_refs", 20))
MAX_EXCLUSIONS = 6
MAX_RECOMMENDATIONS = 50

AS_STATED_BASIS = "%s as stated (%s, %s, source %s)"
SHARE_OF_BASIS = "%s of %s (%s, %s, source %s)"
DIFFERENCE_BASIS = "Difference between %s (%s, source %s) and %s (%s, source %s), %s"

NUMBER_WORDS = frozenset(
    "two three four five six seven eight nine ten eleven twelve thirteen "
    "fourteen fifteen sixteen seventeen eighteen nineteen twenty thirty forty "
    "fifty sixty seventy eighty ninety hundred thousand million billion "
    "trillion double twice triple doubled tripled halved".split(" ")
)
ASCII_DIGITS = "0123456789"

_ITEM_REF_RE = re.compile("[BF][1-9][0-9]{0,2}", re.ASCII)
_NUMERIC_RE = re.compile(r"-?(?:0|[1-9][0-9]{0,17})(?:\.[0-9]{1,6})?", re.ASCII)
_CURRENCY_RE = re.compile("[A-Z]{3}", re.ASCII)
_NAME_RE = re.compile("[A-Za-z0-9_-]{1,64}", re.ASCII)
_DOMAIN_RE = re.compile("[a-z][a-z0-9_]{2,63}", re.ASCII)
_JURISDICTION_RE = re.compile("[A-Z]{2}", re.ASCII)
_FRACTION_RE = re.compile(r"0\.[0-9]{1,4}|1(?:\.0{1,4})?", re.ASCII)
_LEADING_POINT_RE = re.compile(r"(?<![A-Za-z0-9_])\.(?=[0-9])", re.ASCII)
_WORD_RE = re.compile("[A-Za-z0-9_]+(?:[-.,]+[A-Za-z0-9_]+)*", re.ASCII)
_DATE_WORD_RE = re.compile("[0-9]{4}-[0-9]{2}-[0-9]{2}", re.ASCII)
_GROUPED_NUMBER_RE = re.compile(r"[0-9]{1,3}(?:,[0-9]{3})+(?:\.[0-9]+)?", re.ASCII)
_PLAIN_NUMBER_RE = re.compile(r"[0-9]+(?:\.[0-9]+)?", re.ASCII)
_RUN_RE = re.compile("[0-9.,]+", re.ASCII)
_TOKEN_RE = re.compile("[A-Za-z0-9_]+", re.ASCII)
_DIGITS_RE = re.compile("[0-9]+", re.ASCII)
_HAS_DIGIT_RE = re.compile("[0-9]", re.ASCII)
_HAS_LETTER_RE = re.compile("[A-Za-z_]", re.ASCII)
_CONTROL_RE = re.compile(r"[\x00-\x09\x0b-\x1f\x7f-\x9f]", re.ASCII)
_SURROGATE_RE = re.compile(r"[\ud800-\udfff]", re.ASCII)
_ASCII_FOLD = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz")

# Every amount goes through this private context; the thread's decimal
# context is never changed. Every field is set, so no value depends
# on the thread's decimal context or on the module defaults.
CTX = Context(
    prec=34,
    rounding=ROUND_HALF_UP,
    Emin=-999999,
    Emax=999999,
    capitals=1,
    clamp=0,
    flags=[],
    traps=[InvalidOperation, DivisionByZero, Overflow],
)
CENT = Decimal("0.01")
HUNDRED = Decimal(100)

# --------------------------------------------------------------------------
# The request shape
# --------------------------------------------------------------------------

TOP_LEVEL_TYPES = (
    ("action", "string"),
    ("decision", "object"),
    ("business_data", "array"),
    ("financial_data", "array"),
    ("data_sources", "array"),
    ("declared_risk_domains", "array"),
    ("declared_jurisdictions", "array"),
    ("engagement_scope", "object"),
    ("findings", "array"),
    ("coverage_exclusions", "array"),
    ("recommendations", "array"),
)
TOP_LEVEL_FIELDS = tuple(name for name, _ in TOP_LEVEL_TYPES)
ALWAYS_REQUIRED = (
    "decision",
    "business_data",
    "financial_data",
    "data_sources",
    "declared_risk_domains",
    "declared_jurisdictions",
    "engagement_scope",
)
COMPILE_ONLY = ("findings", "coverage_exclusions", "recommendations")
GROUPS = (("business_data", "B", "business"), ("financial_data", "F", "financial"))
DECISION_FIELDS = (("kind", True), ("title", True), ("summary", True))
ITEM_FIELDS = (
    ("metric", True),
    ("value", True),
    ("unit", True),
    ("period", False),
    ("source_ref", True),
)
SOURCE_FIELDS = (("source_ref", True), ("description", True))
SCOPE_FIELDS = (("recommendations_permitted", True), ("scope_reference", True))
FINDING_FIELDS = (
    ("risk_label", True),
    ("domain", True),
    ("jurisdiction", True),
    ("green_category", False),
    ("description", True),
    ("likelihood_band", True),
    ("impact", True),
    ("mitigants", True),
    ("assumptions", True),
    ("cited_item_refs", False),
)
IMPACT_FIELDS = (
    ("method", True),
    ("item_ref", True),
    ("fraction", False),
    ("item_ref_b", False),
)
EXCLUSION_FIELDS = (("category", True), ("reason", True))

PARAMETERS = {
    "type": "object",
    "properties": {
        "action": {
            "type": "string",
            "enum": list(ACTIONS),
            "description": (
                "scaffold returns the item table, the scope, the impact methods, "
                "the caps and any required green-technology categories; compile "
                "checks the caller's findings, computes each impact and returns "
                "the draft for practitioner review."
            ),
        },
        "decision": {
            "type": "object",
            "description": (
                "Required. kind (investment or operational), title (3 to 200 "
                "characters) and summary (10 to 4000 characters)."
            ),
        },
        "business_data": {
            "type": "array",
            "description": (
                "Required. 1 to 500 items, referenced B1, B2, ... in input order: "
                "metric, value (a string, never a JSON number; numeric only when "
                "the whole value matches -?(?:0|[1-9][0-9]{0,17})(?:\\.[0-9]{1,6})?), "
                "unit, optional period and source_ref."
            ),
        },
        "financial_data": {
            "type": "array",
            "description": (
                "Required. 1 to 500 items, referenced F1, F2, ... in input order, "
                "with the fields of business_data."
            ),
        },
        "data_sources": {
            "type": "array",
            "description": (
                "Required. 1 to 200 sources, each with a unique source_ref and a "
                "description; every data item cites one of them."
            ),
        },
        "declared_risk_domains": {
            "type": "array",
            "description": (
                "Required. 1 to 50 unique domains, the whole of each matching "
                "[a-z][a-z0-9_]{2,63}; environmental or clean_technology makes "
                "the six green-technology categories required."
            ),
        },
        "declared_jurisdictions": {
            "type": "array",
            "description": (
                "Required. 1 to 50 unique codes, the whole of each matching [A-Z]{2}."
            ),
        },
        "engagement_scope": {
            "type": "object",
            "description": (
                "Required. recommendations_permitted (true or false) and "
                "scope_reference (up to 128 characters)."
            ),
        },
        "findings": {
            "type": "array",
            "description": (
                "compile only, and required there. 1 to 100 findings: risk_label, "
                "domain and jurisdiction from the declared lists, optional "
                "green_category, description, likelihood_band, impact (method, "
                "item_ref and, by method, fraction or item_ref_b), mitigants, "
                "assumptions and optional cited_item_refs."
            ),
        },
        "coverage_exclusions": {
            "type": "array",
            "description": (
                "compile only, and only when the green-technology categories are "
                "required. Up to 6 entries, each with a category and a reason."
            ),
        },
        "recommendations": {
            "type": "array",
            "description": (
                "compile only. Up to 50 texts of 5 to 1000 characters; any "
                "recommendation is refused unless the engagement permits them."
            ),
        },
    },
    "required": ["action"],
    "additionalProperties": False,
}

MANIFEST = {"name": REGISTRY_ID, "version": VERSION, "parameters": PARAMETERS}


class _ContractError(Exception):
    """Internal signal carrying a closed-registry code and a detail object."""

    def __init__(self, code: str, detail: Dict[str, Any]):
        super().__init__(code)
        self.code = code
        self.detail = detail


def _fail(code: str, reason: str, path: str, **extra: Any) -> None:
    detail: Dict[str, Any] = {"reason": reason, "path": path}
    detail.update(extra)
    raise _ContractError(code, detail)


def _invalid(reason: str, path: str, **extra: Any) -> None:
    _fail(INVALID_REQUEST, reason, path, **extra)


def _index(path: str, position: int) -> str:
    return f"{path}[{position}]"


# --------------------------------------------------------------------------
# Field rules
# --------------------------------------------------------------------------


def _has_type(value: Any, kind: str) -> bool:
    if kind == "string":
        return isinstance(value, str)
    if kind == "array":
        return isinstance(value, list)
    return isinstance(value, dict)


def _has_other_digit(text: str) -> bool:
    """True when a decimal digit other than 0 to 9 occurs (str.isdecimal)."""
    return any(char.isdecimal() and char not in ASCII_DIGITS for char in text)


def _check_text(value: Any, path: str, bounds: Optional[Tuple[int, int]]) -> None:
    """A text: within its cap, no surrogate, no control but line feed, not
    blank, then at least its shortest length."""
    if not isinstance(value, str):
        _invalid("invalid_type", path)
    if bounds is not None and len(value) > bounds[1]:
        _invalid("size_cap", path, limit=bounds[1])
    if _SURROGATE_RE.search(value) or _CONTROL_RE.search(value):
        _invalid("invalid_value", path)
    if value.strip(" \n") == "":
        _invalid("invalid_value", path)
    if bounds is not None and len(value) < bounds[0]:
        _invalid("out_of_range", path)


def _check_pattern(value: Any, pattern: Any, path: str) -> None:
    if not isinstance(value, str):
        _invalid("invalid_type", path)
    if not pattern.fullmatch(value):
        _invalid("invalid_value", path)


def _check_enum(value: Any, allowed: Tuple[str, ...], path: str) -> None:
    if not isinstance(value, str):
        _invalid("invalid_type", path)
    if value not in allowed:
        _invalid("invalid_value", path)


def _check_object(value: Any, fields: Tuple[Tuple[str, bool], ...], path: str) -> None:
    if not isinstance(value, dict):
        _invalid("invalid_type", path)
    allowed = [name for name, _ in fields]
    for name in value:
        if name not in allowed:
            _invalid("unknown_key", path)
    for name, required in fields:
        if required and name not in value:
            _invalid("missing_field", path + "." + name)


def _check_list(value: Any, path: str, shortest: int) -> List[Any]:
    if not isinstance(value, list):
        _invalid("invalid_type", path)
    if len(value) < shortest:
        _invalid("out_of_range", path)
    return value


def _cap(values: Any, limit: int, path: str) -> None:
    if isinstance(values, list) and len(values) > limit:
        _invalid("size_cap", path, limit=limit)


# --------------------------------------------------------------------------
# Validation, in the documented check order
# --------------------------------------------------------------------------


def _check_top_level(params: Dict[str, Any], action: str) -> None:
    """Unknown top-level keys, then required fields, then top-level types."""
    for name in params:
        if name not in TOP_LEVEL_FIELDS:
            _invalid("unknown_key", "")
    required = ALWAYS_REQUIRED
    if action == ACTION_COMPILE:
        required = ALWAYS_REQUIRED + ("findings",)
    for name in TOP_LEVEL_FIELDS:
        if name in required and name not in params:
            _invalid("missing_field", name)
    for name, kind in TOP_LEVEL_TYPES:
        if name in params and not _has_type(params[name], kind):
            _invalid("invalid_type", name)


def _check_list_caps(params: Dict[str, Any]) -> None:
    for name, limit in TOP_LIST_CAPS:
        _cap(params[name], limit, name)
    findings = params.get("findings", [])
    _cap(findings, MAX_FINDINGS, "findings")
    for position, finding in enumerate(findings):
        if isinstance(finding, dict):
            base = _index("findings", position)
            for name, limit in FINDING_LIST_CAPS:
                _cap(finding.get(name), limit, base + "." + name)
    _cap(params.get("coverage_exclusions"), MAX_EXCLUSIONS, "coverage_exclusions")
    _cap(params.get("recommendations"), MAX_RECOMMENDATIONS, "recommendations")


def _check_item(item: Any, path: str) -> None:
    _check_object(item, ITEM_FIELDS, path)
    _check_text(item["metric"], path + ".metric", METRIC)
    _check_text(item["value"], path + ".value", VALUE)
    _check_text(item["unit"], path + ".unit", UNIT)
    if "period" in item:
        _check_text(item["period"], path + ".period", PERIOD)
    _check_pattern(item["source_ref"], _NAME_RE, path + ".source_ref")


def _check_method_field(impact: Dict[str, Any], name: str, needed: bool, path: str):
    """fraction belongs to share_of and item_ref_b to difference, and only there."""
    if needed and name not in impact:
        _invalid("missing_field", path + "." + name)
    if not needed and name in impact:
        _invalid("field_not_allowed", path + "." + name)


def _check_impact(impact: Any, path: str) -> None:
    _check_object(impact, IMPACT_FIELDS, path)
    method = impact["method"]
    _check_enum(method, IMPACT_METHODS, path + ".method")
    _check_pattern(impact["item_ref"], _ITEM_REF_RE, path + ".item_ref")
    _check_method_field(impact, "fraction", method == "share_of", path)
    if "fraction" in impact:
        _check_pattern(impact["fraction"], _FRACTION_RE, path + ".fraction")
        if Decimal(impact["fraction"]).is_zero():
            _invalid("out_of_range", path + ".fraction")
    _check_method_field(impact, "item_ref_b", method == "difference", path)
    if "item_ref_b" in impact:
        _check_pattern(impact["item_ref_b"], _ITEM_REF_RE, path + ".item_ref_b")


def _check_texts(values: Any, path: str, shortest: int, bounds: Tuple[int, int]):
    for position, text in enumerate(_check_list(values, path, shortest)):
        _check_text(text, _index(path, position), bounds)


def _check_finding(finding: Any, path: str) -> None:
    _check_object(finding, FINDING_FIELDS, path)
    _check_pattern(finding["risk_label"], _NAME_RE, path + ".risk_label")
    _check_text(finding["domain"], path + ".domain", None)
    _check_text(finding["jurisdiction"], path + ".jurisdiction", None)
    if "green_category" in finding:
        _check_enum(
            finding["green_category"], GREEN_CATEGORIES, path + ".green_category"
        )
    _check_text(finding["description"], path + ".description", DESCRIPTION)
    _check_enum(finding["likelihood_band"], LIKELIHOOD_BANDS, path + ".likelihood_band")
    _check_impact(finding["impact"], path + ".impact")
    _check_texts(finding["mitigants"], path + ".mitigants", 0, MITIGANT)
    _check_texts(finding["assumptions"], path + ".assumptions", 1, ASSUMPTION)
    if "cited_item_refs" in finding:
        cited = _check_list(finding["cited_item_refs"], path + ".cited_item_refs", 0)
        for position, ref in enumerate(cited):
            _check_pattern(
                ref, _ITEM_REF_RE, _index(path + ".cited_item_refs", position)
            )


def _check_shapes(params: Dict[str, Any]) -> None:
    """Shapes, patterns, enums and ranges, field by field in input order."""
    decision = params["decision"]
    _check_object(decision, DECISION_FIELDS, "decision")
    _check_enum(decision["kind"], DECISION_KINDS, "decision.kind")
    _check_text(decision["title"], "decision.title", TITLE)
    _check_text(decision["summary"], "decision.summary", SUMMARY)
    for group, _, _ in GROUPS:
        for position, item in enumerate(_check_list(params[group], group, 1)):
            _check_item(item, _index(group, position))
    sources = _check_list(params["data_sources"], "data_sources", 1)
    for position, source in enumerate(sources):
        path = _index("data_sources", position)
        _check_object(source, SOURCE_FIELDS, path)
        _check_pattern(source["source_ref"], _NAME_RE, path + ".source_ref")
        _check_text(source["description"], path + ".description", SOURCE_DESCRIPTION)
    for name, pattern in (
        ("declared_risk_domains", _DOMAIN_RE),
        ("declared_jurisdictions", _JURISDICTION_RE),
    ):
        for position, value in enumerate(_check_list(params[name], name, 1)):
            _check_pattern(value, pattern, _index(name, position))
    scope = params["engagement_scope"]
    _check_object(scope, SCOPE_FIELDS, "engagement_scope")
    if not isinstance(scope["recommendations_permitted"], bool):
        _invalid("invalid_type", "engagement_scope.recommendations_permitted")
    _check_text(
        scope["scope_reference"], "engagement_scope.scope_reference", SCOPE_REFERENCE
    )
    if "findings" in params:
        for position, finding in enumerate(
            _check_list(params["findings"], "findings", 1)
        ):
            _check_finding(finding, _index("findings", position))
    if "coverage_exclusions" in params:
        entries = _check_list(params["coverage_exclusions"], "coverage_exclusions", 0)
        for position, entry in enumerate(entries):
            path = _index("coverage_exclusions", position)
            _check_object(entry, EXCLUSION_FIELDS, path)
            _check_enum(entry["category"], GREEN_CATEGORIES, path + ".category")
            _check_text(entry["reason"], path + ".reason", REASON)
    if "recommendations" in params:
        _check_texts(params["recommendations"], "recommendations", 0, RECOMMENDATION)


def _first_repeat(values: List[str]) -> Optional[int]:
    seen = set()
    for position, value in enumerate(values):
        if value in seen:
            return position
        seen.add(value)
    return None


def _check_repeats(params: Dict[str, Any]) -> None:
    """Sources, domains, jurisdictions, labels, excluded categories, then the
    cited references of each finding."""
    findings = params.get("findings", [])
    lists = (
        (
            "data_sources",
            [s["source_ref"] for s in params["data_sources"]],
            ".source_ref",
        ),
        ("declared_risk_domains", params["declared_risk_domains"], ""),
        ("declared_jurisdictions", params["declared_jurisdictions"], ""),
        ("findings", [f["risk_label"] for f in findings], ".risk_label"),
        (
            "coverage_exclusions",
            [e["category"] for e in params.get("coverage_exclusions", [])],
            ".category",
        ),
    )
    for path, values, suffix in lists:
        repeat = _first_repeat(values)
        if repeat is not None:
            _fail(DUPLICATE_KEY, "duplicate_key", _index(path, repeat) + suffix)
    for position, finding in enumerate(findings):
        repeat = _first_repeat(finding.get("cited_item_refs", []))
        if repeat is not None:
            path = _index("findings", position) + ".cited_item_refs"
            _fail(DUPLICATE_KEY, "duplicate_key", _index(path, repeat))


def _check_sources(params: Dict[str, Any]) -> None:
    known = [source["source_ref"] for source in params["data_sources"]]
    for group, _, _ in GROUPS:
        for position, item in enumerate(params[group]):
            if item["source_ref"] not in known:
                path = _index(group, position) + ".source_ref"
                _fail(UNKNOWN_SOURCE, "unknown_source", path)


class _Item:
    """One data item with its reference and flags."""

    def __init__(self, raw: Dict[str, Any], ref: str, group: str):
        self.ref = ref
        self.group = group
        self.metric = raw["metric"]
        self.value = raw["value"]
        self.unit = raw["unit"]
        self.period = raw.get("period")
        self.source_ref = raw["source_ref"]
        self.numeric = bool(_NUMERIC_RE.fullmatch(self.value))
        self.currency_coded = bool(_CURRENCY_RE.fullmatch(self.unit))


class _Evidence:
    """What the figure rule admits for one finding."""

    def __init__(self) -> None:
        self.dates = set()
        self.numbers = set()
        self.parts = set()
        self.tokens = set()
        self.folded = set()


class _Finding:
    def __init__(self, raw: Dict[str, Any], position: int):
        self.raw = raw
        self.position = position
        self.path = _index("findings", position)
        impact = raw["impact"]
        refs = [impact["item_ref"], impact.get("item_ref_b")]
        refs += raw.get("cited_item_refs", [])
        self.evidence_refs: List[str] = []
        for ref in refs:
            if ref is not None and ref not in self.evidence_refs:
                self.evidence_refs.append(ref)
        self.estimate: Dict[str, str] = {}


class _Request:
    """The validated request."""

    def __init__(self, params: Dict[str, Any], action: str):
        self.params = params
        self.action = action
        self.decision = params["decision"]
        self.items: List[_Item] = []
        for group, letter, name in GROUPS:
            for position, raw in enumerate(params[group]):
                self.items.append(_Item(raw, letter + str(position + 1), name))
        self.by_ref = {item.ref: item for item in self.items}
        self.domains: List[str] = params["declared_risk_domains"]
        self.jurisdictions: List[str] = params["declared_jurisdictions"]
        scope = params["engagement_scope"]
        self.permitted: bool = scope["recommendations_permitted"]
        self.coverage_required = any(d in COVERAGE_TRIGGERS for d in self.domains)
        self.findings = [
            _Finding(raw, position)
            for position, raw in enumerate(params.get("findings", []))
        ]
        self.exclusions: List[Dict[str, Any]] = params.get("coverage_exclusions", [])
        self.recommendations: List[str] = params.get("recommendations", [])
        labels = [finding.raw["risk_label"] for finding in self.findings]
        source_refs = [source["source_ref"] for source in params["data_sources"]]
        self.identifiers = frozenset(
            list(self.by_ref) + source_refs + labels + list(self.domains)
        )


def _check_allowed(request: _Request) -> None:
    if request.action == ACTION_SCAFFOLD:
        for name in COMPILE_ONLY:
            if name in request.params:
                _invalid("field_not_allowed", name)
    if "coverage_exclusions" in request.params and not request.coverage_required:
        _invalid("field_not_allowed", "coverage_exclusions")


def _check_computable(item: _Item, path: str) -> None:
    if not item.numeric:
        _fail(IMPACT_NOT_COMPUTABLE, "value_not_numeric", path)
    if not item.currency_coded:
        _fail(IMPACT_NOT_COMPUTABLE, "unit_not_currency", path)


def _check_scope_and_items(request: _Request, finding: _Finding) -> None:
    """Domain, jurisdiction, item references, then impact computability."""
    raw, path = finding.raw, finding.path
    if raw["domain"] not in request.domains:
        _fail(DOMAIN_OUT_OF_SCOPE, "domain_not_declared", path + ".domain")
    if raw["jurisdiction"] not in request.jurisdictions:
        path = path + ".jurisdiction"
        _fail(JURISDICTION_OUT_OF_SCOPE, "jurisdiction_not_declared", path)
    impact = raw["impact"]
    refs = [(impact["item_ref"], path + ".impact.item_ref")]
    if "item_ref_b" in impact:
        refs.append((impact["item_ref_b"], path + ".impact.item_ref_b"))
    for position, ref in enumerate(raw.get("cited_item_refs", [])):
        refs.append((ref, _index(path + ".cited_item_refs", position)))
    for ref, ref_path in refs:
        if ref not in request.by_ref:
            _fail(UNKNOWN_ITEM_REF, "unknown_item_ref", ref_path)
    first = request.by_ref[impact["item_ref"]]
    _check_computable(first, path + ".impact.item_ref")
    if impact["method"] == "difference":
        second = request.by_ref[impact["item_ref_b"]]
        _check_computable(second, path + ".impact.item_ref_b")
        if second.unit != first.unit:
            path = path + ".impact.item_ref_b"
            _fail(IMPACT_NOT_COMPUTABLE, "unit_mismatch", path)


def _check_coverage(request: _Request) -> None:
    """For each category in fixed order: covered and excluded, then unaddressed."""
    if not request.coverage_required:
        return
    for category in GREEN_CATEGORIES:
        covered = any(
            finding.raw.get("green_category") == category
            for finding in request.findings
        )
        excluded = [
            position
            for position, entry in enumerate(request.exclusions)
            if entry["category"] == category
        ]
        if covered and excluded:
            path = _index("coverage_exclusions", excluded[0]) + ".category"
            reason = "covered_and_excluded"
            _fail(COVERAGE_INCOMPLETE, reason, path, category=category)
        if not covered and not excluded:
            reason = "category_unaddressed"
            _fail(COVERAGE_INCOMPLETE, reason, "coverage_exclusions", category=category)


def _check_figures(request: _Request) -> None:
    for finding in request.findings:
        finding.estimate = _impact(request, finding.raw["impact"])
        reason = _figure_reason(request, finding, finding.raw["description"])
        if reason is not None:
            _fail(UNSUPPORTED_FIGURE, reason, finding.path + ".description")


def _validate(params: Dict[str, Any], action: str) -> _Request:
    """Steps 3 to 13 of the check order; steps 1 and 2 run in _dispatch."""
    _check_top_level(params, action)
    _check_list_caps(params)
    _check_shapes(params)
    _check_repeats(params)
    _check_sources(params)
    request = _Request(params, action)
    _check_allowed(request)
    if action == ACTION_COMPILE:
        for finding in request.findings:
            _check_scope_and_items(request, finding)
        _check_coverage(request)
        if request.recommendations and not request.permitted:
            reason = "recommendations_not_permitted"
            _fail(RECOMMENDATIONS_NOT_PERMITTED, reason, "recommendations")
        _check_figures(request)
    return request


# --------------------------------------------------------------------------
# Impacts
# --------------------------------------------------------------------------


def _amount(value: Decimal) -> str:
    return str(value.quantize(CENT, context=CTX))


def _impact(request: _Request, impact: Dict[str, Any]) -> Dict[str, str]:
    """The amount (the absolute value, that times the fraction, or the absolute
    difference), half up to the cent, and the basis."""
    first = request.by_ref[impact["item_ref"]]
    method = impact["method"]
    value = Decimal(first.value)
    if method == "as_stated":
        amount = CTX.abs(value)
        basis = AS_STATED_BASIS % (
            first.ref,
            first.metric,
            first.unit,
            first.source_ref,
        )
    elif method == "share_of":
        fraction = impact["fraction"]
        amount = CTX.multiply(CTX.abs(value), Decimal(fraction))
        names = (first.ref, first.metric, first.unit, first.source_ref)
        basis = SHARE_OF_BASIS % ((fraction,) + names)
    else:
        second = request.by_ref[impact["item_ref_b"]]
        amount = CTX.abs(CTX.subtract(value, Decimal(second.value)))
        names = (first.ref, first.metric, first.source_ref)
        names += (second.ref, second.metric, second.source_ref, first.unit)
        basis = DIFFERENCE_BASIS % names
    return {
        "amount": _amount(amount),
        "currency": first.unit,
        "method": method,
        "basis": basis,
    }


# --------------------------------------------------------------------------
# The figure rule
# --------------------------------------------------------------------------


def _is_number(word: str) -> bool:
    return bool(_GROUPED_NUMBER_RE.fullmatch(word) or _PLAIN_NUMBER_RE.fullmatch(word))


def _canonical(number: str) -> str:
    """Commas removed, leading zeros dropped (one kept), trailing fraction zeros
    dropped, and a point with no digit after it dropped."""
    whole, _, fraction = number.replace(",", "").partition(".")
    whole = whole.lstrip("0") or "0"
    fraction = fraction.rstrip("0")
    return whole + "." + fraction if fraction else whole


def _read_run(run: str, read: List[Tuple[str, str]]) -> None:
    """A run made only of digits, commas and points is read whole."""
    if _is_number(run):
        read.append(("number", _canonical(run)))
    else:
        read.append(("run", run))


def _linked(left: str, right: str) -> bool:
    return left[-1] in ASCII_DIGITS and right[0] in ASCII_DIGITS


def _read_part(part: str, read: List[Tuple[str, str]]) -> None:
    """A part of a word: a run, or its tokens in chains of linked tokens.

    Two neighbouring tokens are linked when the first ends with a digit and the
    second begins with one. A chain of tokens of digits only is a run; any other
    chain of two or more tokens is read whole.
    """
    read.append(("part", part))
    if _RUN_RE.fullmatch(part):
        _read_run(part, read)
        return
    tokens = list(_TOKEN_RE.finditer(part))
    first = 0
    for position, token in enumerate(tokens):
        read.append(("token", token.group(0)))
        following = tokens[position + 1] if position + 1 < len(tokens) else None
        if following is not None and _linked(token.group(0), following.group(0)):
            continue
        chain = tokens[first : position + 1]
        text = part[chain[0].start() : token.end()]
        first = position + 1
        if all(_DIGITS_RE.fullmatch(match.group(0)) for match in chain):
            _read_run(text, read)
        elif len(chain) > 1:
            read.append(("chain", text))
        elif _HAS_DIGIT_RE.search(text) and _HAS_LETTER_RE.search(text):
            read.append(("joined", text))
        elif text.translate(_ASCII_FOLD) in NUMBER_WORDS:
            read.append(("word", text.translate(_ASCII_FOLD)))


def _figures(text: str, identifiers: frozenset) -> List[Tuple[str, str]]:
    """What the figure rule reads in ``text``, in order, as (kind, text) pairs.

    The kinds are date, number, part (each part of a word split at "-"), run (a
    run of digits, commas and points that is not a number), chain (linked
    tokens that hold a letter or "_"), token (each token of a part), joined (a
    lone token that joins a digit with a letter or "_") and word (a lone number
    word, folded). First, a point that directly precedes a digit and directly
    follows no ASCII letter, digit or "_" is read as "0.".
    """
    read: List[Tuple[str, str]] = []
    for match in _WORD_RE.finditer(_LEADING_POINT_RE.sub("0.", text)):
        word = match.group(0)
        if word in identifiers:
            continue
        if _DATE_WORD_RE.fullmatch(word):
            read.append(("date", word))
        elif _is_number(word):
            read.append(("number", _canonical(word)))
        else:
            for part in word.split("-"):
                if part:
                    _read_part(part, read)
    return read


def _read_admitted(text: str, identifiers: frozenset, evidence: _Evidence) -> None:
    """Collect the dates, numbers, parts and tokens of an admitted text."""
    for kind, figure in _figures(text, identifiers):
        if kind == "date":
            evidence.dates.add(figure)
        elif kind == "number":
            evidence.numbers.add(figure)
        elif kind == "token":
            evidence.tokens.add(figure)
            evidence.folded.add(figure.translate(_ASCII_FOLD))
        elif kind in ("part", "run", "chain"):
            evidence.parts.add(figure)


def _evidence(request: _Request, finding: _Finding) -> _Evidence:
    """The texts and values the rule admits for one finding."""
    evidence = _Evidence()
    evidence.numbers.add(_canonical(finding.estimate["amount"]))
    impact = finding.raw["impact"]
    if impact["method"] == "share_of":
        fraction = impact["fraction"]
        evidence.numbers.add(_canonical(fraction))
        percent = CTX.multiply(Decimal(fraction), HUNDRED)
        evidence.numbers.add(_canonical(str(percent)))
    texts = [request.decision["title"], request.decision["summary"]]
    for ref in finding.evidence_refs:
        item = request.by_ref[ref]
        texts += [item.value, item.metric, item.unit]
        if item.period is not None:
            texts.append(item.period)
    for text in texts:
        _read_admitted(text, request.identifiers, evidence)
    return evidence


def _figure_reason(request: _Request, finding: _Finding, text: str) -> Optional[str]:
    """The reason of the first unsupported figure of ``text``, or None."""
    if _has_other_digit(text):
        return "non_ascii_digit"
    evidence = _evidence(request, finding)
    for kind, figure in _figures(text, request.identifiers):
        if kind == "date" and figure not in evidence.dates:
            return "unsupported_date"
        if kind == "number" and figure not in evidence.numbers:
            return "unsupported_number"
        if kind == "run" and figure not in evidence.parts:
            return "unsupported_number"
        if kind == "chain" and figure not in evidence.parts:
            return "unsupported_token"
        if kind == "joined" and not (
            figure in request.identifiers or figure in evidence.tokens
        ):
            return "unsupported_token"
        if kind == "word" and figure not in evidence.folded:
            return "unsupported_number_word"
    return None


# --------------------------------------------------------------------------
# The outputs
# --------------------------------------------------------------------------


def _item_table(request: _Request) -> List[Dict[str, Any]]:
    return [
        {
            "item_ref": item.ref,
            "group": item.group,
            "metric": item.metric,
            "value": item.value,
            "unit": item.unit,
            "period": item.period,
            "source_ref": item.source_ref,
            "numeric": item.numeric,
            "currency_coded": item.currency_coded,
        }
        for item in request.items
    ]


def _header(request: _Request) -> Dict[str, Any]:
    return {
        "status": "completed",
        "document_status": DOCUMENT_STATUS,
        "review_state": REVIEW_STATE,
        "decision_title": request.decision["title"],
        "decision_kind": request.decision["kind"],
    }


def _scaffold(request: _Request) -> Dict[str, Any]:
    output = _header(request)
    recommendations = MAX_RECOMMENDATIONS if request.permitted else 0
    output.update(
        {
            "item_table": _item_table(request),
            "declared_risk_domains": list(request.domains),
            "declared_jurisdictions": list(request.jurisdictions),
            "coverage_required": request.coverage_required,
            "coverage_categories": (
                list(GREEN_CATEGORIES) if request.coverage_required else []
            ),
            "impact_methods": list(IMPACT_METHODS),
            "likelihood_bands": list(LIKELIHOOD_BANDS),
            "recommendations_permitted": request.permitted,
            "required_caveats": {
                "document_status": DOCUMENT_STATUS,
                "review_state": REVIEW_STATE,
            },
            "caps": {
                "findings": MAX_FINDINGS,
                "description": DESCRIPTION[1],
                "mitigants": FINDING_LIST_CAPS[0][1],
                "mitigant": MITIGANT[1],
                "assumptions_per_finding": FINDING_LIST_CAPS[1][1],
                "assumption": ASSUMPTION[1],
                "cited_item_refs": FINDING_LIST_CAPS[2][1],
                "recommendations": recommendations,
                "recommendation": RECOMMENDATION[1],
            },
        }
    )
    return output


def _lineage(
    request: _Request,
) -> Tuple[List[Dict[str, Any]], List[List[str]]]:
    """Rows by first use of a source, fields by first use, and each finding's rows."""
    rows: List[Dict[str, Any]] = []
    row_of: Dict[str, Dict[str, Any]] = {}
    per_finding = []
    for finding in request.findings:
        refs: List[str] = []
        for item_ref in finding.evidence_refs:
            item = request.by_ref[item_ref]
            row = row_of.get(item.source_ref)
            if row is None:
                row = {
                    "lineage_ref": "L" + str(len(rows) + 1),
                    "source_ref": item.source_ref,
                    "fields_used": [],
                }
                rows.append(row)
                row_of[item.source_ref] = row
            if item.metric not in row["fields_used"]:
                row["fields_used"].append(item.metric)
            if row["lineage_ref"] not in refs:
                refs.append(row["lineage_ref"])
        per_finding.append(refs)
    return rows, per_finding


def _coverage(request: _Request) -> List[Dict[str, Any]]:
    if not request.coverage_required:
        return []
    reasons = {entry["category"]: entry["reason"] for entry in request.exclusions}
    table = []
    for category in GREEN_CATEGORIES:
        labels = [
            finding.raw["risk_label"]
            for finding in request.findings
            if finding.raw.get("green_category") == category
        ]
        table.append(
            {
                "category": category,
                "status": "finding" if labels else "not_applicable",
                "finding_labels": labels,
                "reason": None if labels else reasons[category],
            }
        )
    return table


def _compile(request: _Request) -> Dict[str, Any]:
    rows, lineage_refs = _lineage(request)
    findings, log = [], []
    for finding, refs in zip(request.findings, lineage_refs):
        raw = finding.raw
        assumption_refs = []
        for statement in raw["assumptions"]:
            ref = "A" + str(len(log) + 1)
            log.append(
                {
                    "assumption_ref": ref,
                    "statement": statement,
                    "applies_to": raw["risk_label"],
                }
            )
            assumption_refs.append(ref)
        findings.append(
            {
                "risk_label": raw["risk_label"],
                "domain": raw["domain"],
                "jurisdiction": raw["jurisdiction"],
                "green_category": raw.get("green_category"),
                "description": raw["description"],
                "likelihood_band": raw["likelihood_band"],
                "impact_estimate": dict(finding.estimate),
                "mitigants": list(raw["mitigants"]),
                "assumption_refs": assumption_refs,
                "lineage_refs": refs,
                "evidence_item_refs": list(finding.evidence_refs),
            }
        )
    used = [finding.raw["domain"] for finding in request.findings]
    included = request.permitted and bool(request.recommendations)
    output = _header(request)
    output.update(
        {
            "conclusion_mode": (
                "recommendations_included" if included else "analysis_only"
            ),
            "findings": findings,
            "assumptions_log": log,
            "data_lineage": rows,
            "recommendations": list(request.recommendations),
            "coverage_required": request.coverage_required,
            "coverage": _coverage(request),
            "domains_without_findings": [d for d in request.domains if d not in used],
        }
    )
    return output


def _dispatch(params: Any) -> Dict[str, Any]:
    if not isinstance(params, dict):
        _invalid("parameters_not_object", "")
    action = params.get("action")
    if not isinstance(action, str) or action not in ACTIONS:
        _invalid("unknown_action", "action")
    request = _validate(params, action)
    if action == ACTION_SCAFFOLD:
        return _scaffold(request)
    return _compile(request)


class DecisionRiskFindingsDraftCompilerSkill(BaseSkill):
    """Scaffolds a risk findings draft and checks the caller's findings."""

    @property
    def manifest(self) -> Dict[str, Any]:
        return MANIFEST

    def execute(self, params: Dict[str, Any]) -> Dict[str, Any]:
        try:
            return _dispatch(params)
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
