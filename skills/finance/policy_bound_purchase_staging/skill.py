"""Stage one proposed purchase against a written policy, and never place it.

The skill reads only the request: the proposed order, the policy figures, the
registration state, the value already held in the instrument and an optional
sign-off. It computes the order value and the resulting position exactly in
decimal arithmetic, then evaluates five screening checks in a fixed order. A
completed result and a screening error report all five outcomes; a
request-form or sign-off error reports none. When every check passes it
returns the order record and the SHA-256 of its canonical JSON. The record
stays held until a complete granted sign-off names exactly that digest; any
other granted sign-off is an error. Nothing is sent anywhere:
placement_performed is always false.

execute() makes no model call and uses no network, clock, file or
environment. A contract violation returns an error envelope with a code from
the closed registry below and a fixed reason; an unexpected internal fault
returns the one-code fault registry entry INTERNAL_ERROR.
"""

import hashlib
import json
import re
from decimal import ROUND_HALF_UP, Context, Decimal, InvalidOperation, Overflow
from typing import Any, Dict, List, Optional, Tuple

from skill_assay.core.base_skill import BaseSkill

REGISTRY_ID = "finance/policy_bound_purchase_staging"
VERSION = "0.1.0"

# --------------------------------------------------------------------------
# Closed registries
# --------------------------------------------------------------------------

INVALID_REQUEST = "INVALID_REQUEST"
CURRENCY_MISMATCH = "CURRENCY_MISMATCH"
REGISTRATION_INVALID = "REGISTRATION_INVALID"
EXEMPTION_REFERENCE_MISSING = "EXEMPTION_REFERENCE_MISSING"
INSTRUMENT_NOT_PERMITTED = "INSTRUMENT_NOT_PERMITTED"
ORDER_LIMIT_EXCEEDED = "ORDER_LIMIT_EXCEEDED"
POSITION_LIMIT_EXCEEDED = "POSITION_LIMIT_EXCEEDED"
APPROVAL_INCOMPLETE = "APPROVAL_INCOMPLETE"
APPROVAL_RECORD_MISMATCH = "APPROVAL_RECORD_MISMATCH"

# In check order: the first failing check returns its code.
ERROR_REGISTRY = (
    INVALID_REQUEST,
    CURRENCY_MISMATCH,
    REGISTRATION_INVALID,
    EXEMPTION_REFERENCE_MISSING,
    INSTRUMENT_NOT_PERMITTED,
    ORDER_LIMIT_EXCEEDED,
    POSITION_LIMIT_EXCEEDED,
    APPROVAL_INCOMPLETE,
    APPROVAL_RECORD_MISMATCH,
)
INTERNAL_ERROR = "INTERNAL_ERROR"
FAULT_REGISTRY = (INTERNAL_ERROR,)

CHECK_CURRENCY = "currency_match"
CHECK_REGISTRATION = "registration_in_force"
CHECK_INSTRUMENT = "instrument_on_list"
CHECK_ORDER_VALUE = "order_value_cap"
CHECK_POSITION = "position_cap"
CHECK_NAMES = (
    CHECK_CURRENCY,
    CHECK_REGISTRATION,
    CHECK_INSTRUMENT,
    CHECK_ORDER_VALUE,
    CHECK_POSITION,
)

HELD = "held_pending_approval"
APPROVED = "approved_for_placement"

REGISTERED = "registered"
EXEMPT = "exempt"
UNREGISTERED = "unregistered"
STATUSES = (REGISTERED, EXEMPT, UNREGISTERED)

REQUEST_KEYS = (
    "order",
    "policy",
    "registration",
    "current_position_value",
    "approval",
)
ORDER_KEYS = (
    "instrument_id",
    "quantity",
    "unit_price",
    "currency",
    "account_reference",
)
POLICY_KEYS = (
    "policy_reference",
    "currency",
    "max_order_value",
    "max_position_value",
    "permitted_instruments",
)
REGISTRATION_KEYS = ("status", "exemption_reference")
APPROVAL_KEYS = ("granted", "approver_reference", "record_sha256")
MAX_PERMITTED_INSTRUMENTS = 500

# Every pattern is ASCII-only and matched against the whole string.
_INSTRUMENT_RE = re.compile(r"[A-Z0-9.-]{1,32}", re.ASCII)
_CURRENCY_RE = re.compile(r"[A-Z]{3}", re.ASCII)
_REFERENCE_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}", re.ASCII)
_DIGEST_RE = re.compile(r"[a-f0-9]{64}", re.ASCII)
_QUANTITY_RE = re.compile(r"(?:0|[1-9][0-9]{0,11})(?:\.[0-9]{1,6})?", re.ASCII)
_PRICE_RE = re.compile(r"(?:0|[1-9][0-9]{0,11})(?:\.[0-9]{1,8})?", re.ASCII)
_AMOUNT_RE = re.compile(r"(?:0|[1-9][0-9]{0,17})(?:\.[0-9]{1,8})?", re.ASCII)

# Every arithmetic operation goes through this private context, with every
# field set here, so neither the thread's context nor the default context is
# read. Precision 50 holds the largest product and sum exactly.
_CTX = Context(
    prec=50,
    rounding=ROUND_HALF_UP,
    Emin=-999999,
    Emax=999999,
    capitals=1,
    clamp=0,
    flags=[],
    traps=[InvalidOperation, Overflow],
)
_ZERO = Decimal(0)

PARAMETERS = {
    "type": "object",
    "properties": {
        "order": {
            "type": "object",
            "description": (
                "Required. The proposed purchase: instrument_id, quantity, "
                "unit_price, currency and account_reference. quantity and "
                "unit_price are decimal strings above zero: an integer part "
                "of 1 to 12 ASCII digits with no leading zero (an integer "
                "part of 0 is allowed, as in 0.5), then optionally a point "
                "and 1 to 6 decimals for quantity or 1 to 8 for unit_price, "
                "and nothing else."
            ),
        },
        "policy": {
            "type": "object",
            "description": (
                "Required. The written policy in its own currency: a "
                "reference, both caps as decimal strings above zero, and the "
                "permitted_instruments list (1 to 500 ids, no repeats)."
            ),
        },
        "registration": {
            "type": "object",
            "description": (
                "Required. status is registered, exempt or unregistered; an "
                "exemption_reference may be given only with exempt."
            ),
        },
        "current_position_value": {
            "type": "string",
            "description": (
                "Optional. The value already held in the instrument, as a "
                "decimal string in the policy currency; zero when absent."
            ),
        },
        "approval": {
            "type": "object",
            "description": (
                "Optional. A recorded sign-off: granted (boolean); when it is "
                "true, approver_reference and record_sha256, the digest the "
                "held record was returned with."
            ),
        },
    },
    "required": ["order", "policy", "registration"],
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
    checks: Optional[List[Dict[str, Any]]] = None,
) -> None:
    """Raise a contract error. The detail never holds an input value."""
    detail: Dict[str, Any] = {"reason": reason}
    if field is not None:
        detail["field"] = field
    if checks is not None:
        detail["checks"] = checks
    raise _ContractError(code, detail)


# --------------------------------------------------------------------------
# Request validation (INVALID_REQUEST)
# --------------------------------------------------------------------------


class _Request:
    """The validated request."""

    __slots__ = (
        "instrument_id",
        "quantity_text",
        "quantity",
        "unit_price_text",
        "unit_price",
        "order_currency",
        "account_reference",
        "policy_reference",
        "policy_currency",
        "max_order_value",
        "max_position_value",
        "permitted",
        "status",
        "exemption_reference",
        "position",
        "granted",
        "approver_reference",
        "signed_digest",
    )

    def __init__(self) -> None:
        self.instrument_id = ""
        self.quantity_text = ""
        self.quantity = _ZERO
        self.unit_price_text = ""
        self.unit_price = _ZERO
        self.order_currency = ""
        self.account_reference = ""
        self.policy_reference = ""
        self.policy_currency = ""
        self.max_order_value = _ZERO
        self.max_position_value = _ZERO
        self.permitted: frozenset = frozenset()
        self.status = ""
        self.exemption_reference: Optional[str] = None
        self.position = _ZERO
        self.granted = False
        self.approver_reference: Optional[str] = None
        self.signed_digest: Optional[str] = None


def _object(value: Any, field: str) -> Dict[str, Any]:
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


def _patterned(value: Any, pattern: Any, field: str) -> str:
    """A string that matches its ASCII pattern in full."""
    if not isinstance(value, str):
        _fail(INVALID_REQUEST, "wrong_type", field)
    if pattern.fullmatch(value) is None:
        _fail(INVALID_REQUEST, "invalid_value", field)
    return value


def _decimal(value: Any, pattern: Any, field: str, positive: bool) -> Decimal:
    """A decimal string, parsed only after its ASCII grammar matched in full."""
    amount = Decimal(_patterned(value, pattern, field))
    if positive and amount == _ZERO:
        _fail(INVALID_REQUEST, "not_positive", field)
    return amount


def _check_order(params: Dict[str, Any], request: _Request) -> None:
    order = _object(_get(params, "", "order")[0], "order")
    _known_keys(order, ORDER_KEYS, "order")
    value, path = _get(order, "order", "instrument_id")
    request.instrument_id = _patterned(value, _INSTRUMENT_RE, path)
    value, path = _get(order, "order", "quantity")
    request.quantity = _decimal(value, _QUANTITY_RE, path, True)
    request.quantity_text = value
    value, path = _get(order, "order", "unit_price")
    request.unit_price = _decimal(value, _PRICE_RE, path, True)
    request.unit_price_text = value
    value, path = _get(order, "order", "currency")
    request.order_currency = _patterned(value, _CURRENCY_RE, path)
    value, path = _get(order, "order", "account_reference")
    request.account_reference = _patterned(value, _REFERENCE_RE, path)


def _check_policy(params: Dict[str, Any], request: _Request) -> None:
    policy = _object(_get(params, "", "policy")[0], "policy")
    _known_keys(policy, POLICY_KEYS, "policy")
    value, path = _get(policy, "policy", "policy_reference")
    request.policy_reference = _patterned(value, _REFERENCE_RE, path)
    value, path = _get(policy, "policy", "currency")
    request.policy_currency = _patterned(value, _CURRENCY_RE, path)
    value, path = _get(policy, "policy", "max_order_value")
    request.max_order_value = _decimal(value, _AMOUNT_RE, path, True)
    value, path = _get(policy, "policy", "max_position_value")
    request.max_position_value = _decimal(value, _AMOUNT_RE, path, True)
    value, path = _get(policy, "policy", "permitted_instruments")
    if not isinstance(value, list):
        _fail(INVALID_REQUEST, "wrong_type", path)
    if not 1 <= len(value) <= MAX_PERMITTED_INSTRUMENTS:
        _fail(INVALID_REQUEST, "count_out_of_range", path)
    seen = set()  # membership only; never iterated
    for index, item in enumerate(value):
        item_path = f"{path}[{index}]"
        instrument = _patterned(item, _INSTRUMENT_RE, item_path)
        if instrument in seen:
            _fail(INVALID_REQUEST, "duplicate_entry", item_path)
        seen.add(instrument)
    request.permitted = frozenset(seen)


def _check_registration(params: Dict[str, Any], request: _Request) -> None:
    registration = _object(_get(params, "", "registration")[0], "registration")
    _known_keys(registration, REGISTRATION_KEYS, "registration")
    value, path = _get(registration, "registration", "status")
    if not isinstance(value, str):
        _fail(INVALID_REQUEST, "wrong_type", path)
    if value not in STATUSES:
        _fail(INVALID_REQUEST, "invalid_value", path)
    request.status = value
    if "exemption_reference" in registration:
        path = "registration.exemption_reference"
        value = registration["exemption_reference"]
        request.exemption_reference = _patterned(value, _REFERENCE_RE, path)
        if request.status != EXEMPT:
            _fail(INVALID_REQUEST, "exemption_reference_not_allowed", path)


def _check_position(params: Dict[str, Any], request: _Request) -> None:
    if "current_position_value" in params:
        value = params["current_position_value"]
        path = "current_position_value"
        request.position = _decimal(value, _AMOUNT_RE, path, False)


def _check_approval(params: Dict[str, Any], request: _Request) -> None:
    if "approval" not in params:
        return
    approval = _object(params["approval"], "approval")
    _known_keys(approval, APPROVAL_KEYS, "approval")
    value, path = _get(approval, "approval", "granted")
    if not isinstance(value, bool):
        _fail(INVALID_REQUEST, "wrong_type", path)
    request.granted = value
    # The two other fields keep their form rules even when granted is false.
    if "approver_reference" in approval:
        value = approval["approver_reference"]
        path = "approval.approver_reference"
        request.approver_reference = _patterned(value, _REFERENCE_RE, path)
    if "record_sha256" in approval:
        value = approval["record_sha256"]
        path = "approval.record_sha256"
        request.signed_digest = _patterned(value, _DIGEST_RE, path)


def _validate(params: Any) -> _Request:
    """Check the request field by field, in the order of the input table."""
    if not isinstance(params, dict):
        _fail(INVALID_REQUEST, "not_an_object")
    _known_keys(params, REQUEST_KEYS, None)
    request = _Request()
    _check_order(params, request)
    _check_policy(params, request)
    _check_registration(params, request)
    _check_position(params, request)
    _check_approval(params, request)
    return request


# --------------------------------------------------------------------------
# Screening, the order record and the sign-off
# --------------------------------------------------------------------------


def _render(value: Decimal) -> str:
    """Plain decimal notation with every digit the value carries; no exponent."""
    return f"{value:f}"


def _screen(
    request: _Request, order_value: Decimal, resulting: Decimal
) -> List[Dict[str, Any]]:
    """Evaluate all five checks; return them with the first failure raised."""
    registration_ok = request.status == REGISTERED or (
        request.status == EXEMPT and request.exemption_reference is not None
    )
    outcomes = (
        (CHECK_CURRENCY, request.order_currency == request.policy_currency),
        (CHECK_REGISTRATION, registration_ok),
        (CHECK_INSTRUMENT, request.instrument_id in request.permitted),
        (CHECK_ORDER_VALUE, order_value <= request.max_order_value),
        (CHECK_POSITION, resulting <= request.max_position_value),
    )
    checks = [{"name": name, "passed": passed} for name, passed in outcomes]
    for name, passed in outcomes:
        if passed:
            continue
        if name == CHECK_CURRENCY:
            _fail(CURRENCY_MISMATCH, "currency_differs", "order.currency", checks)
        if name == CHECK_REGISTRATION and request.status == UNREGISTERED:
            _fail(
                REGISTRATION_INVALID,
                "status_unregistered",
                "registration.status",
                checks,
            )
        if name == CHECK_REGISTRATION:
            _fail(
                EXEMPTION_REFERENCE_MISSING,
                "exemption_reference_missing",
                "registration.exemption_reference",
                checks,
            )
        if name == CHECK_INSTRUMENT:
            _fail(
                INSTRUMENT_NOT_PERMITTED,
                "instrument_not_on_list",
                "order.instrument_id",
                checks,
            )
        if name == CHECK_ORDER_VALUE:
            _fail(
                ORDER_LIMIT_EXCEEDED,
                "order_value_above_cap",
                "policy.max_order_value",
                checks,
            )
        _fail(
            POSITION_LIMIT_EXCEEDED,
            "position_above_cap",
            "policy.max_position_value",
            checks,
        )
    return checks


def _order_record(
    request: _Request, order_value: Decimal, resulting: Decimal
) -> Dict[str, str]:
    """Build the order record; exemption_reference only when exempt."""
    record = {
        "account_reference": request.account_reference,
        "currency": request.order_currency,
    }
    if request.exemption_reference is not None:
        record["exemption_reference"] = request.exemption_reference
    record["instrument_id"] = request.instrument_id
    record["order_value"] = _render(order_value)
    record["policy_reference"] = request.policy_reference
    record["quantity"] = request.quantity_text
    record["registration_status"] = request.status
    record["resulting_position_value"] = _render(resulting)
    record["unit_price"] = request.unit_price_text
    return record


def _record_digest(record: Dict[str, str]) -> str:
    """SHA-256 of the canonical JSON of the record, encoded as UTF-8."""
    text = json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _staging_status(request: _Request, digest: str) -> str:
    """Held with no granted sign-off; approved if a complete one names this digest; else an error."""
    if not request.granted:
        return HELD
    if request.approver_reference is None:
        _fail(APPROVAL_INCOMPLETE, "missing_field", "approval.approver_reference")
    if request.signed_digest is None:
        _fail(APPROVAL_INCOMPLETE, "missing_field", "approval.record_sha256")
    if request.signed_digest != digest:
        _fail(
            APPROVAL_RECORD_MISMATCH,
            "record_digest_mismatch",
            "approval.record_sha256",
        )
    return APPROVED


def _stage(params: Any) -> Dict[str, Any]:
    request = _validate(params)
    order_value = _CTX.multiply(request.quantity, request.unit_price)
    resulting = _CTX.add(request.position, order_value)
    checks = _screen(request, order_value, resulting)
    record = _order_record(request, order_value, resulting)
    digest = _record_digest(record)
    staging = _staging_status(request, digest)
    result: Dict[str, Any] = {
        "status": "completed",
        "staging_status": staging,
        "order_record": record,
        "record_sha256": digest,
        "checks": checks,
        "placement_performed": False,
    }
    if staging == APPROVED:
        result["approver_reference"] = request.approver_reference
    return result


class PolicyBoundPurchaseStagingSkill(BaseSkill):
    """Stage one proposed purchase against a written policy, and never place it."""

    @property
    def manifest(self) -> Dict[str, Any]:
        return MANIFEST

    def execute(self, params: Dict[str, Any]) -> Dict[str, Any]:
        try:
            return _stage(params)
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
