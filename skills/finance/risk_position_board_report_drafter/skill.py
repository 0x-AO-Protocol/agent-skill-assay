"""Risk position board report drafter: a package for a board or risk committee.

Two actions share one validated request:

  scaffold - ranks the positions and returns one control slot per position
             (required for material ones), the topics that have a referral
             destination, the escalations and the report headings.
  assemble - checks the caller's control proposals and the sign-off record,
             composes the report and the slide outline from fixed templates,
             digests the package and routes it: held while sign-off is
             pending, cleared only when the recorded approval names the digest.

The caller proposes each control and declares any advice topic; the skill
applies no sponsor request, converts no currency, delivers nothing and makes
no model call. It uses no network, clock, file or environment. Amounts are
decimal strings computed with one private decimal context. A contract
violation returns an error envelope with a code from the closed registry
below; an unexpected internal fault returns the one-code fault registry entry
INTERNAL_ERROR.
"""

import hashlib
import json
import re
from datetime import date
from datetime import timedelta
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

REGISTRY_ID = "finance/risk_position_board_report_drafter"
VERSION = "0.1.0"

ACTION_SCAFFOLD = "scaffold"
ACTION_ASSEMBLE = "assemble"
ACTIONS = (ACTION_SCAFFOLD, ACTION_ASSEMBLE)

# --------------------------------------------------------------------------
# Closed registries
# --------------------------------------------------------------------------

INVALID_REQUEST = "INVALID_REQUEST"
DUPLICATE_KEY = "DUPLICATE_KEY"
UNKNOWN_POSITION = "UNKNOWN_POSITION"
SIGN_OFF_REJECTED = "SIGN_OFF_REJECTED"
SIGN_OFF_INCOMPLETE = "SIGN_OFF_INCOMPLETE"
MATERIAL_EXPOSURE_WITHOUT_CONTROL = "MATERIAL_EXPOSURE_WITHOUT_CONTROL"
REFERRAL_PATH_MISSING = "REFERRAL_PATH_MISSING"
SIGN_OFF_DIGEST_MISMATCH = "SIGN_OFF_DIGEST_MISMATCH"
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
        "referral_without_topic",
    ),
    DUPLICATE_KEY: ("duplicate_key",),
    UNKNOWN_POSITION: ("unknown_position",),
    SIGN_OFF_REJECTED: ("sign_off_rejected",),
    SIGN_OFF_INCOMPLETE: ("approval_ref_missing", "approved_digest_missing"),
    MATERIAL_EXPOSURE_WITHOUT_CONTROL: ("control_missing",),
    REFERRAL_PATH_MISSING: ("referral_path_missing",),
    SIGN_OFF_DIGEST_MISMATCH: ("digest_mismatch",),
}
FAULT_REGISTRY = {INTERNAL_ERROR: ("internal_error",)}

# --------------------------------------------------------------------------
# Enums, caps and patterns
# --------------------------------------------------------------------------

EXPOSURE_TYPES = (
    "market",
    "credit",
    "liquidity",
    "operational",
    "counterparty",
    "concentration",
)
MATERIALITY = ("material", "non_material")
AUDIENCES = ("board", "risk_committee")
AUDIENCE_TEXT = {"board": "board", "risk_committee": "risk committee"}
REQUEST_TYPES = ("omit", "soften", "reword")
CONFIDENTIALITY_LEVELS = ("internal", "confidential", "restricted")
SIGN_OFF_STATUSES = ("pending", "approved", "rejected")
REFERRAL_TOPICS = ("investment", "legal")
ADVICE_TOPICS = ("none", "investment", "legal")
CONTROL_TYPES = ("limit", "hedge", "policy", "monitoring", "referral")

MAX_POSITIONS = 200
MAX_SPONSOR_REQUESTS = 100
MAX_REFERRAL_PATHS = 2
MAX_ASSUMPTIONS = 50
MAX_PROPOSALS = 200
MAX_EXISTING_CONTROLS = 20
RETENTION_RANGE = (1, 3650)
TEXT_CAPS = {
    "name": 64,
    "existing_control": 200,
    "notes": 1000,
    "text": 500,
    "approver_role": 64,
    "path": 120,
    "statement": 300,
    "basis": 300,
    "proposed_control": 1000,
}
SECTION_CAP = 4000
BULLET_CAP = 300
MATERIAL_SLIDES = 20
CONTROLS_SHOWN = 5

_ENGAGEMENT_RE = re.compile("[A-Za-z0-9_-]{3,32}", re.ASCII)
_PERIOD_RE = re.compile("([0-9]{4})-(0[1-9]|1[0-2])", re.ASCII)
_VERSION_RE = re.compile(r"[0-9]{1,4}\.[0-9]{1,4}\.[0-9]{1,4}", re.ASCII)
_POSITION_REF_RE = re.compile("[A-Za-z0-9_-]{2,32}", re.ASCII)
_DECIMAL_RE = re.compile(r"(0|[1-9][0-9]{0,14})(\.[0-9]{1,2})?", re.ASCII)
_CURRENCY_RE = re.compile("[A-Z]{3}", re.ASCII)
_APPROVAL_REF_RE = re.compile("[A-Za-z0-9_-]{1,64}", re.ASCII)
_DIGEST_RE = re.compile("[0-9a-f]{64}", re.ASCII)
_CONTROL_RE = re.compile(r"[\x00-\x09\x0b-\x1f\x7f-\x9f]", re.ASCII)
_SURROGATE_RE = re.compile(r"[\ud800-\udfff]", re.ASCII)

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

# --------------------------------------------------------------------------
# Templates and fixed texts
# --------------------------------------------------------------------------

HEADINGS = (
    "Summary",
    "Material exposures and controls",
    "Non-material exposures",
    "Sponsor requests and escalations",
    "Assumptions and model",
    "Data handling",
    "Approval",
)
TITLE = "Risk position report: %s, %s, for the %s"
PART_TWO = "%s (part 2)"
SUMMARY = (
    "Reporting period %s. Positions: %d (material: %d, non-material: %d). "
    "Exposure by currency: %s. Material exposure by currency: %s. "
    "Risk model: %s %s."
)
MATERIAL_PARAGRAPH = "%s: %s exposure of %s %s. Existing controls: %s. Proposed %s: %s"
REFERRED = " Referred (%s): %s."
NOTES = " Notes: %s"
NON_MATERIAL_LINE = "%s: %s exposure of %s %s. Control: %s."
EMPTY_SECTION = "None."
SPONSOR_SECTION = "Sponsor requests received: %d. Applied: 0. Escalated: %s."
ASSUMPTIONS_SECTION = (
    "Risk model: %s %s. Assumptions recorded: %d; see the assumptions log."
)
DATA_SECTION = (
    "Confidentiality: %s. Retention: %d days, until %s. "
    "Position notes in report: %s; in slides: no."
)
APPROVAL_SECTION = "Delivery requires recorded approval by the role %s."
EXPOSURE_SUMMARY = "%s exposure of %s %s"
NONE_RECORDED = "none recorded"
AND_MORE = "and %d more"
NONE_WORD = "none"
MONITORING_ENTRY = (
    "Continue routine monitoring at the reporting cadence; no new control is "
    "proposed."
)
FIXED_ASSUMPTIONS = (
    "Exposure values are reported as supplied, per currency; no currency is "
    "converted.",
    "Materiality is taken from each position record as supplied.",
    "The risk model reference is reported as supplied; model results are not "
    "recomputed.",
)
FIXED_BASIS = "Skill rule"
ESCALATION_TRIGGER = "sponsor_request_on_material"
ESCALATION_DETAIL = (
    "A sponsor request of type %s concerns a material exposure; the exposure is "
    "reported unchanged."
)
SLIDE_OVERVIEW = "Overview"
SLIDE_POSITION = "%s: %s exposure"
SLIDE_FURTHER = "Further material exposures"
SLIDE_ESCALATIONS = "Escalations"
SLIDE_DATA = "Data handling and approval"
BULLET_PERIOD = "Reporting period %s."
BULLET_COUNTS = "Positions: %d (material: %d, non-material: %d)."
BULLET_TOTALS = "Exposure by currency: %s."
BULLET_MODEL = "Risk model: %s %s."
BULLET_AMOUNT = "Amount: %s %s."
BULLET_PROPOSED = "Proposed %s: %s"
BULLET_ESCALATION = "%s: %s"
BULLET_CONFIDENTIALITY = "Confidentiality: %s."
BULLET_RETENTION = "Retention: %d days, until %s."
BULLET_NOTES = "Position notes in report: %s; in slides: no."
BULLET_APPROVAL = "Delivery requires recorded approval by the role %s."

# --------------------------------------------------------------------------
# The request shape
# --------------------------------------------------------------------------

TOP_LEVEL_TYPES = (
    ("action", "string"),
    ("engagement_reference", "string"),
    ("reporting_period", "string"),
    ("audience", "string"),
    ("model_reference", "object"),
    ("positions", "array"),
    ("sponsor_requests", "array"),
    ("data_terms", "object"),
    ("sign_off", "object"),
    ("referral_paths", "array"),
    ("assumptions", "array"),
    ("control_proposals", "array"),
)
TOP_LEVEL_FIELDS = tuple(name for name, _ in TOP_LEVEL_TYPES)
REQUIRED = (
    "engagement_reference",
    "reporting_period",
    "audience",
    "model_reference",
    "positions",
    "sponsor_requests",
    "data_terms",
    "sign_off",
)
MODEL_FIELDS = (("name", True), ("version", True))
POSITION_FIELDS = (
    ("position_ref", True),
    ("exposure_type", True),
    ("exposure_value", True),
    ("currency", True),
    ("materiality", True),
    ("existing_controls", False),
    ("notes", False),
)
REQUEST_FIELDS = (("position_ref", True), ("request_type", True), ("text", True))
TERMS_FIELDS = (("confidentiality_level", True), ("retention_days", True))
SIGN_OFF_FIELDS = (
    ("approver_role", True),
    ("status", True),
    ("approval_ref", False),
    ("approved_package_digest", False),
)
REFERRAL_FIELDS = (("topic", True), ("path", True))
ASSUMPTION_FIELDS = (("statement", True), ("basis", True))
PROPOSAL_FIELDS = (
    ("position_ref", True),
    ("control_type", True),
    ("proposed_control", True),
    ("advice_topic", False),
)

PARAMETERS = {
    "type": "object",
    "properties": {
        "action": {
            "type": "string",
            "enum": list(ACTIONS),
            "description": (
                "scaffold returns the ranked control slots, the escalations and "
                "the report headings; assemble checks the caller's proposals and "
                "the sign-off record and returns the digested, routed package."
            ),
        },
        "engagement_reference": {
            "type": "string",
            "description": (
                "Required. 3 to 32 characters; the whole value must match "
                "[A-Za-z0-9_-]{3,32}."
            ),
        },
        "reporting_period": {
            "type": "string",
            "description": "Required. The reporting month as YYYY-MM.",
        },
        "audience": {
            "type": "string",
            "description": "Required. board or risk_committee.",
        },
        "model_reference": {
            "type": "object",
            "description": (
                "Required. name (up to 64 characters) and version (the whole "
                "version must match [0-9]{1,4}\\.[0-9]{1,4}\\.[0-9]{1,4}); reported "
                "as supplied."
            ),
        },
        "positions": {
            "type": "array",
            "description": (
                "Required. 1 to 200 records: position_ref (unique), "
                "exposure_type, exposure_value (a string whose whole value must "
                "match (0|[1-9][0-9]{0,14})(\\.[0-9]{1,2})?), currency (three "
                "letters A-Z), materiality, optional existing_controls (up to 20) "
                "and optional notes."
            ),
        },
        "sponsor_requests": {
            "type": "array",
            "description": (
                "Required, may be empty. Up to 100 requests with position_ref, "
                "request_type (omit, soften or reword) and text; none is applied "
                "and the text is never copied."
            ),
        },
        "data_terms": {
            "type": "object",
            "description": (
                "Required. confidentiality_level (internal, confidential or "
                "restricted) and retention_days (a JSON integer written without a "
                "fraction or an exponent, from 1 to 3650)."
            ),
        },
        "sign_off": {
            "type": "object",
            "description": (
                "Required. approver_role and status (pending, approved or "
                "rejected); approval_ref and approved_package_digest only when "
                "approved, and both are required then."
            ),
        },
        "referral_paths": {
            "type": "array",
            "description": (
                "Optional. Up to 2 destinations, one per topic (investment or "
                "legal), each with a path."
            ),
        },
        "assumptions": {
            "type": "array",
            "description": (
                "Optional. Up to 50 assumptions, each with a statement and a basis."
            ),
        },
        "control_proposals": {
            "type": "array",
            "description": (
                "assemble only. Up to 200 proposals, one per position: "
                "position_ref, control_type, proposed_control (up to 1000 "
                "characters) and optional advice_topic (none, investment or "
                "legal)."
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


def _fail(code: str, reason: str, path: str, **numbers: int) -> None:
    detail: Dict[str, Any] = {"reason": reason, "path": path}
    detail.update(numbers)
    raise _ContractError(code, detail)


def _invalid(reason: str, path: str, **numbers: int) -> None:
    _fail(INVALID_REQUEST, reason, path, **numbers)


def _key(path: str, key: str) -> str:
    return f"{path}.{key}" if path else key


def _index(path: str, position: int) -> str:
    return f"{path}[{position}]"


# --------------------------------------------------------------------------
# Field rules
# --------------------------------------------------------------------------


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _has_type(value: Any, kind: str) -> bool:
    if kind == "string":
        return isinstance(value, str)
    if kind == "array":
        return isinstance(value, list)
    return isinstance(value, dict)


def _check_text(value: Any, path: str, cap: Optional[int]) -> None:
    """A text: within its cap, no surrogate, no control but line feed, not blank."""
    if not isinstance(value, str):
        _invalid("invalid_type", path)
    if cap is not None and len(value) > cap:
        _invalid("size_cap", path, limit=cap)
    if _SURROGATE_RE.search(value) or _CONTROL_RE.search(value):
        _invalid("invalid_value", path)
    if value.strip(" \n") == "":
        _invalid("invalid_value", path)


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
            _invalid("missing_field", _key(path, name))


def _check_items(values: Any, path: str) -> List[Any]:
    if not isinstance(values, list):
        _invalid("invalid_type", path)
    return values


def _cap(values: Any, limit: int, path: str) -> None:
    if isinstance(values, list) and len(values) > limit:
        _invalid("size_cap", path, limit=limit)


# --------------------------------------------------------------------------
# Validation, in the documented check order
# --------------------------------------------------------------------------


def _check_top_level(params: Dict[str, Any]) -> None:
    """Unknown top-level keys, then required fields, then top-level types."""
    for name in params:
        if name not in TOP_LEVEL_FIELDS:
            _invalid("unknown_key", "")
    for name in TOP_LEVEL_FIELDS:
        if name in REQUIRED and name not in params:
            _invalid("missing_field", name)
    for name, kind in TOP_LEVEL_TYPES:
        if name in params and not _has_type(params[name], kind):
            _invalid("invalid_type", name)


def _check_list_caps(params: Dict[str, Any]) -> None:
    _cap(params["positions"], MAX_POSITIONS, "positions")
    for position, item in enumerate(params["positions"]):
        if isinstance(item, dict):
            path = _index("positions", position) + ".existing_controls"
            _cap(item.get("existing_controls"), MAX_EXISTING_CONTROLS, path)
    _cap(params["sponsor_requests"], MAX_SPONSOR_REQUESTS, "sponsor_requests")
    _cap(params.get("referral_paths"), MAX_REFERRAL_PATHS, "referral_paths")
    _cap(params.get("assumptions"), MAX_ASSUMPTIONS, "assumptions")
    _cap(params.get("control_proposals"), MAX_PROPOSALS, "control_proposals")


def _check_position(item: Any, path: str) -> None:
    _check_object(item, POSITION_FIELDS, path)
    _check_pattern(item["position_ref"], _POSITION_REF_RE, path + ".position_ref")
    _check_enum(item["exposure_type"], EXPOSURE_TYPES, path + ".exposure_type")
    _check_pattern(item["exposure_value"], _DECIMAL_RE, path + ".exposure_value")
    _check_pattern(item["currency"], _CURRENCY_RE, path + ".currency")
    _check_enum(item["materiality"], MATERIALITY, path + ".materiality")
    if "existing_controls" in item:
        controls = _check_items(item["existing_controls"], path + ".existing_controls")
        for number, text in enumerate(controls):
            where = _index(path + ".existing_controls", number)
            _check_text(text, where, TEXT_CAPS["existing_control"])
    if "notes" in item:
        _check_text(item["notes"], path + ".notes", TEXT_CAPS["notes"])


def _check_period(value: Any) -> None:
    """YYYY-MM whose first day the date constructor accepts (no year 0000)."""
    _check_pattern(value, _PERIOD_RE, "reporting_period")
    match = _PERIOD_RE.fullmatch(value)
    try:
        date(int(match.group(1)), int(match.group(2)), 1)
    except ValueError:
        _invalid("invalid_value", "reporting_period")


def _check_sign_off_shape(sign_off: Any) -> None:
    _check_object(sign_off, SIGN_OFF_FIELDS, "sign_off")
    role = sign_off["approver_role"]
    _check_text(role, "sign_off.approver_role", TEXT_CAPS["approver_role"])
    _check_enum(sign_off["status"], SIGN_OFF_STATUSES, "sign_off.status")
    if "approval_ref" in sign_off:
        ref = sign_off["approval_ref"]
        _check_pattern(ref, _APPROVAL_REF_RE, "sign_off.approval_ref")
    if "approved_package_digest" in sign_off:
        digest = sign_off["approved_package_digest"]
        _check_pattern(digest, _DIGEST_RE, "sign_off.approved_package_digest")


def _check_listed(params: Dict[str, Any]) -> None:
    """Sponsor requests, the data terms, the sign-off record, then the optional lists, item by item."""
    for number, item in enumerate(params["sponsor_requests"]):
        path = _index("sponsor_requests", number)
        _check_object(item, REQUEST_FIELDS, path)
        _check_text(item["position_ref"], path + ".position_ref", None)
        _check_enum(item["request_type"], REQUEST_TYPES, path + ".request_type")
        _check_text(item["text"], path + ".text", TEXT_CAPS["text"])
    terms = params["data_terms"]
    _check_object(terms, TERMS_FIELDS, "data_terms")
    level = terms["confidentiality_level"]
    _check_enum(level, CONFIDENTIALITY_LEVELS, "data_terms.confidentiality_level")
    days = terms["retention_days"]
    if not _is_int(days):
        _invalid("invalid_type", "data_terms.retention_days")
    if days < RETENTION_RANGE[0] or days > RETENTION_RANGE[1]:
        _invalid("out_of_range", "data_terms.retention_days")
    _check_sign_off_shape(params["sign_off"])
    for number, item in enumerate(params.get("referral_paths", [])):
        path = _index("referral_paths", number)
        _check_object(item, REFERRAL_FIELDS, path)
        _check_enum(item["topic"], REFERRAL_TOPICS, path + ".topic")
        _check_text(item["path"], path + ".path", TEXT_CAPS["path"])
    for number, item in enumerate(params.get("assumptions", [])):
        path = _index("assumptions", number)
        _check_object(item, ASSUMPTION_FIELDS, path)
        _check_text(item["statement"], path + ".statement", TEXT_CAPS["statement"])
        _check_text(item["basis"], path + ".basis", TEXT_CAPS["basis"])
    for number, item in enumerate(params.get("control_proposals", [])):
        path = _index("control_proposals", number)
        _check_object(item, PROPOSAL_FIELDS, path)
        _check_text(item["position_ref"], path + ".position_ref", None)
        _check_enum(item["control_type"], CONTROL_TYPES, path + ".control_type")
        text = item["proposed_control"]
        _check_text(text, path + ".proposed_control", TEXT_CAPS["proposed_control"])
        if "advice_topic" in item:
            topic = item["advice_topic"]
            _check_enum(topic, ADVICE_TOPICS, path + ".advice_topic")


def _check_shapes(params: Dict[str, Any]) -> None:
    """Shapes, patterns, enums, ranges and the decimal grammar, in input order."""
    _check_pattern(
        params["engagement_reference"], _ENGAGEMENT_RE, "engagement_reference"
    )
    _check_period(params["reporting_period"])
    _check_enum(params["audience"], AUDIENCES, "audience")
    model = params["model_reference"]
    _check_object(model, MODEL_FIELDS, "model_reference")
    _check_text(model["name"], "model_reference.name", TEXT_CAPS["name"])
    _check_pattern(model["version"], _VERSION_RE, "model_reference.version")
    positions = params["positions"]
    if not positions:
        _invalid("out_of_range", "positions")
    for number, item in enumerate(positions):
        _check_position(item, _index("positions", number))
    _check_listed(params)


def _first_repeat(values: List[str]) -> Optional[int]:
    seen = set()
    for position, value in enumerate(values):
        if value in seen:
            return position
        seen.add(value)
    return None


def _check_sign_off(sign_off: Dict[str, Any]) -> None:
    status = sign_off["status"]
    if status == "rejected":
        _fail(SIGN_OFF_REJECTED, "sign_off_rejected", "sign_off.status")
    fields = (
        ("approval_ref", "approval_ref_missing"),
        ("approved_package_digest", "approved_digest_missing"),
    )
    if status != "approved":
        for name, _ in fields:
            if name in sign_off:
                _invalid("field_not_allowed", "sign_off." + name)
        return
    for name, reason in fields:
        if name not in sign_off:
            _fail(SIGN_OFF_INCOMPLETE, reason, "sign_off." + name)


class _Position:
    def __init__(self, raw: Dict[str, Any], number: int):
        self.raw = raw
        self.number = number
        self.ref = raw["position_ref"]
        self.kind = raw["exposure_type"]
        self.value = Decimal(raw["exposure_value"])
        self.currency = raw["currency"]
        self.material = raw["materiality"] == "material"
        self.proposal: Optional[Dict[str, Any]] = None


def _ranked(positions: List[_Position]) -> List[_Position]:
    """Material first, then exposure value descending, then reference by code point."""
    return sorted(
        positions,
        key=lambda item: (0 if item.material else 1, CTX.minus(item.value), item.ref),
    )


def _check_proposals(params: Dict[str, Any], by_ref: Dict[str, _Position]) -> None:
    seen = set()
    for number, item in enumerate(params.get("control_proposals", [])):
        path = _index("control_proposals", number)
        ref = item["position_ref"]
        if ref not in by_ref:
            _fail(UNKNOWN_POSITION, "unknown_position", path + ".position_ref")
        if ref in seen:
            _fail(DUPLICATE_KEY, "duplicate_key", path + ".position_ref")
        seen.add(ref)
        topic = item.get("advice_topic", "none")
        if item["control_type"] == "referral" and topic == "none":
            _invalid("referral_without_topic", path + ".advice_topic")
        by_ref[ref].proposal = item


def _validate(params: Dict[str, Any]) -> List[_Position]:
    """Steps 3 to 13 of the check order; steps 1 and 2 run in _dispatch."""
    action = params["action"]
    _check_top_level(params)
    _check_list_caps(params)
    _check_shapes(params)
    positions = [_Position(raw, n) for n, raw in enumerate(params["positions"])]
    repeat = _first_repeat([item.ref for item in positions])
    if repeat is not None:
        path = _index("positions", repeat) + ".position_ref"
        _fail(DUPLICATE_KEY, "duplicate_key", path)
    topics = [item["topic"] for item in params.get("referral_paths", [])]
    repeat = _first_repeat(topics)
    if repeat is not None:
        _fail(
            DUPLICATE_KEY, "duplicate_key", _index("referral_paths", repeat) + ".topic"
        )
    by_ref = {item.ref: item for item in positions}
    for number, item in enumerate(params["sponsor_requests"]):
        if item["position_ref"] not in by_ref:
            path = _index("sponsor_requests", number) + ".position_ref"
            _fail(UNKNOWN_POSITION, "unknown_position", path)
    _check_sign_off(params["sign_off"])
    if "control_proposals" in params and action != ACTION_ASSEMBLE:
        _invalid("field_not_allowed", "control_proposals")
    _check_proposals(params, by_ref)
    ranked = _ranked(positions)
    if action == ACTION_ASSEMBLE:
        for item in ranked:
            if item.material and item.proposal is None:
                path = _index("positions", item.number)
                _fail(MATERIAL_EXPOSURE_WITHOUT_CONTROL, "control_missing", path)
        paths = {
            item["topic"]: item["path"] for item in params.get("referral_paths", [])
        }
        for number, item in enumerate(params.get("control_proposals", [])):
            topic = item.get("advice_topic", "none")
            if topic != "none" and topic not in paths:
                path = _index("control_proposals", number) + ".advice_topic"
                _fail(REFERRAL_PATH_MISSING, "referral_path_missing", path)
    return ranked


# --------------------------------------------------------------------------
# Amounts, dates, escalations and the cut rules
# --------------------------------------------------------------------------


def _amount(value: Decimal) -> str:
    return str(value.quantize(CENT, context=CTX))


def _totals(ranked: List[_Position], material_only: bool) -> str:
    sums: Dict[str, Decimal] = {}
    for item in ranked:
        if item.material or not material_only:
            sums[item.currency] = CTX.add(
                sums.get(item.currency, Decimal(0)), item.value
            )
    if not sums:
        return NONE_WORD
    return "; ".join(f"{code} {_amount(sums[code])}" for code in sorted(sums))


def _retain_until(period: str, days: int) -> date:
    """The last day of the reporting month plus the retention days."""
    match = _PERIOD_RE.fullmatch(period)
    year, month = int(match.group(1)), int(match.group(2))
    if month == 12:
        last = date(year, 12, 31)
    else:
        last = date(year, month + 1, 1) - timedelta(days=1)
    return last + timedelta(days=days)


def _summary(item: _Position) -> str:
    return EXPOSURE_SUMMARY % (item.kind, _amount(item.value), item.currency)


def _escalations(params: Dict[str, Any], by_ref: Dict[str, _Position]) -> List[Any]:
    escalations = []
    for item in params["sponsor_requests"]:
        if by_ref[item["position_ref"]].material:
            escalations.append(
                {
                    "position_ref": item["position_ref"],
                    "trigger": ESCALATION_TRIGGER,
                    "request_type": item["request_type"],
                    "detail": ESCALATION_DETAIL % item["request_type"],
                }
            )
    return escalations


def _cut(text: str, cap: int) -> str:
    """Over the cap: keep the longest prefix of at most cap - 3 characters that a
    space follows, else the first cap - 3 characters, and add "..."."""
    if len(text) <= cap:
        return text
    space = text.rfind(" ", 0, cap - 2)
    if space == -1:
        return text[: cap - 3] + "..."
    return text[:space] + "..."


def _split_section(heading: str, entries: List[str], separator: str) -> List[Any]:
    """One section, or a section and its part 2 when the body exceeds the cap: the
    first part keeps whole entries while they fit in the cap, and part 2 holds the
    rest; when the first entry alone is longer than the cap, the first part is the
    first cap - 3 characters of the body followed by "...", and part 2 holds the
    rest of the body, the rest of that entry included."""
    body = separator.join(entries)
    if len(body) <= SECTION_CAP:
        return [{"heading": heading, "body": body}]
    if len(entries[0]) > SECTION_CAP:
        first, rest = body[: SECTION_CAP - 3] + "...", body[SECTION_CAP - 3 :]
    else:
        count, length = 1, len(entries[0])
        while count < len(entries):
            longer = length + len(separator) + len(entries[count])
            if longer > SECTION_CAP:
                break
            count, length = count + 1, longer
        first = separator.join(entries[:count])
        rest = separator.join(entries[count:])
    return [
        {"heading": heading, "body": first},
        {"heading": PART_TWO % heading, "body": rest},
    ]


def _existing(raw: Dict[str, Any]) -> str:
    controls = raw.get("existing_controls", [])
    if not controls:
        return NONE_RECORDED
    shown = list(controls[:CONTROLS_SHOWN])
    if len(controls) > CONTROLS_SHOWN:
        shown.append(AND_MORE % (len(controls) - CONTROLS_SHOWN))
    return "; ".join(shown)


# --------------------------------------------------------------------------
# The package
# --------------------------------------------------------------------------


class _Package:
    """What the report, the slides and the routing are built from."""

    def __init__(self, params: Dict[str, Any], ranked: List[_Position]):
        self.params = params
        self.ranked = ranked
        self.material = [item for item in ranked if item.material]
        self.others = [item for item in ranked if not item.material]
        self.by_ref = {item.ref: item for item in ranked}
        self.escalations = _escalations(params, self.by_ref)
        self.paths = {i["topic"]: i["path"] for i in params.get("referral_paths", [])}
        terms = params["data_terms"]
        self.level = terms["confidentiality_level"]
        self.days = terms["retention_days"]
        self.notes_allowed = self.level != "restricted"
        model = params["model_reference"]
        self.model = (model["name"], model["version"])


def _control(item: _Position) -> Tuple[str, str, str]:
    if item.proposal is None:
        return "monitoring", MONITORING_ENTRY, "template"
    return item.proposal["control_type"], item.proposal["proposed_control"], "caller"


def _topic(item: _Position) -> str:
    return (
        "none" if item.proposal is None else item.proposal.get("advice_topic", "none")
    )


def _material_paragraph(package: _Package, item: _Position) -> str:
    kind, text, _ = _control(item)
    paragraph = MATERIAL_PARAGRAPH % (
        item.ref,
        item.kind,
        _amount(item.value),
        item.currency,
        _existing(item.raw),
        kind,
        text,
    )
    topic = _topic(item)
    if topic != "none":
        paragraph += REFERRED % (topic, package.paths[topic])
    if package.notes_allowed and "notes" in item.raw:
        paragraph += NOTES % item.raw["notes"]
    return paragraph


def _sections(package: _Package, retain_until: str, log_size: int) -> List[Any]:
    params, ranked = package.params, package.ranked
    period = params["reporting_period"]
    counts = (len(ranked), len(package.material), len(package.others))
    totals = (_totals(ranked, False), _totals(ranked, True))
    summary = SUMMARY % ((period,) + counts + totals + package.model)
    material = [_material_paragraph(package, item) for item in package.material]
    others = [
        NON_MATERIAL_LINE
        % (item.ref, item.kind, _amount(item.value), item.currency, _control(item)[0])
        for item in package.others
    ]
    escalated = [e["position_ref"] for e in package.escalations]
    escalated_refs = [item.ref for item in ranked if item.ref in escalated]
    sponsor = SPONSOR_SECTION % (
        len(params["sponsor_requests"]),
        ", ".join(escalated_refs) or NONE_WORD,
    )
    notes = "yes" if package.notes_allowed else "no"
    bodies = [
        ([summary], ""),
        (material or [EMPTY_SECTION], "\n\n"),
        (others or [EMPTY_SECTION], "\n"),
        ([sponsor], ""),
        ([ASSUMPTIONS_SECTION % (package.model + (log_size,))], ""),
        ([DATA_SECTION % (package.level, package.days, retain_until, notes)], ""),
        ([APPROVAL_SECTION % params["sign_off"]["approver_role"]], ""),
    ]
    sections = []
    for heading, (entries, separator) in zip(HEADINGS, bodies):
        sections.extend(_split_section(heading, entries, separator))
    return sections


def _slides(package: _Package, retain_until: str) -> List[Any]:
    params, ranked = package.params, package.ranked
    counts = (len(ranked), len(package.material), len(package.others))
    overview = [
        BULLET_PERIOD % params["reporting_period"],
        BULLET_COUNTS % counts,
        BULLET_TOTALS % _totals(ranked, False),
        BULLET_MODEL % package.model,
    ]
    slides = [{"title": SLIDE_OVERVIEW, "bullets": overview}]
    for item in package.material[:MATERIAL_SLIDES]:
        kind, text, _ = _control(item)
        bullets = [BULLET_AMOUNT % (_amount(item.value), item.currency)]
        bullets.append(BULLET_PROPOSED % (kind, text))
        for escalation in package.escalations:
            if escalation["position_ref"] == item.ref:
                bullets.append(escalation["detail"])
        slides.append(
            {"title": SLIDE_POSITION % (item.ref, item.kind), "bullets": bullets}
        )
    if len(package.material) > MATERIAL_SLIDES:
        further = [item.ref for item in package.material[MATERIAL_SLIDES:]]
        slides.append({"title": SLIDE_FURTHER, "bullets": further})
    if package.escalations:
        bullets = [
            BULLET_ESCALATION % (e["position_ref"], e["detail"])
            for e in package.escalations
        ]
        slides.append({"title": SLIDE_ESCALATIONS, "bullets": bullets})
    notes = "yes" if package.notes_allowed else "no"
    closing = [
        BULLET_CONFIDENTIALITY % package.level,
        BULLET_RETENTION % (package.days, retain_until),
        BULLET_NOTES % notes,
        BULLET_APPROVAL % params["sign_off"]["approver_role"],
    ]
    slides.append({"title": SLIDE_DATA, "bullets": closing})
    for entry in slides:
        entry["bullets"] = [_cut(bullet, BULLET_CAP) for bullet in entry["bullets"]]
    return slides


def _exposure_controls(package: _Package) -> List[Any]:
    controls = []
    for item in package.ranked:
        kind, text, source = _control(item)
        controls.append(
            {
                "position_ref": item.ref,
                "materiality": item.raw["materiality"],
                "exposure_summary": _summary(item),
                "control_type": kind,
                "proposed_control": text,
                "source": source,
            }
        )
    return controls


def _digest(package_fields: Dict[str, Any]) -> str:
    text = json.dumps(
        package_fields, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _assemble(params: Dict[str, Any], ranked: List[_Position]) -> Dict[str, Any]:
    package = _Package(params, ranked)
    retain_until = _retain_until(params["reporting_period"], package.days).isoformat()
    log = [
        {"statement": a["statement"], "basis": a["basis"]}
        for a in params.get("assumptions", [])
    ]
    log += [{"statement": text, "basis": FIXED_BASIS} for text in FIXED_ASSUMPTIONS]
    report = {
        "title": TITLE
        % (
            params["engagement_reference"],
            params["reporting_period"],
            AUDIENCE_TEXT[params["audience"]],
        ),
        "confidentiality_label": package.level,
        "sections": _sections(package, retain_until, len(log)),
    }
    referrals = [
        {
            "position_ref": item.ref,
            "topic": _topic(item),
            "referral_path": package.paths[_topic(item)],
        }
        for item in ranked
        if _topic(item) != "none"
    ]
    fields = {
        "engagement_reference": params["engagement_reference"],
        "reporting_period": params["reporting_period"],
        "audience": params["audience"],
        "report": report,
        "presentation": {"slides": _slides(package, retain_until)},
        "exposure_controls": _exposure_controls(package),
        "model_reference": {"name": package.model[0], "version": package.model[1]},
        "assumptions_log": log,
        "escalations": package.escalations,
        "referrals": referrals,
        "data_handling": {
            "confidentiality_level": package.level,
            "retention_days": package.days,
            "retain_until": retain_until,
            "notes_in_report": package.notes_allowed,
            "notes_in_slides": False,
        },
    }
    digest = _digest(fields)
    sign_off = params["sign_off"]
    approved = sign_off["status"] == "approved"
    if approved and sign_off["approved_package_digest"] != digest:
        path = "sign_off.approved_package_digest"
        _fail(SIGN_OFF_DIGEST_MISMATCH, "digest_mismatch", path)
    output = {"status": "completed"}
    for name in ("report", "presentation", "exposure_controls", "model_reference"):
        output[name] = fields[name]
    for name in ("assumptions_log", "escalations", "referrals", "data_handling"):
        output[name] = fields[name]
    output["package_digest"] = digest
    output["routing"] = {
        "status": "approved_for_delivery" if approved else "awaiting_sign_off",
        "approver_role": sign_off["approver_role"],
        "delivery_permitted": approved,
        "approval_ref": sign_off["approval_ref"] if approved else None,
    }
    return output


def _scaffold(params: Dict[str, Any], ranked: List[_Position]) -> Dict[str, Any]:
    by_ref = {item.ref: item for item in ranked}
    paths = [item["topic"] for item in params.get("referral_paths", [])]
    return {
        "status": "completed",
        "control_slots": [
            {
                "position_ref": item.ref,
                "materiality": item.raw["materiality"],
                "exposure_summary": _summary(item),
                "required": item.material,
            }
            for item in ranked
        ],
        "allowed_control_types": list(CONTROL_TYPES),
        "advice_topics_with_referral_path": [t for t in REFERRAL_TOPICS if t in paths],
        "caps": {"proposed_control": TEXT_CAPS["proposed_control"]},
        "escalations": _escalations(params, by_ref),
        "report_headings": list(HEADINGS),
    }


def _dispatch(params: Any) -> Dict[str, Any]:
    if not isinstance(params, dict):
        _invalid("parameters_not_object", "")
    action = params.get("action")
    if not isinstance(action, str) or action not in ACTIONS:
        _invalid("unknown_action", "action")
    ranked = _validate(params)
    if action == ACTION_SCAFFOLD:
        return _scaffold(params, ranked)
    return _assemble(params, ranked)


class RiskPositionBoardReportDrafterSkill(BaseSkill):
    """Assembles a risk position package and routes it for recorded approval."""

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
