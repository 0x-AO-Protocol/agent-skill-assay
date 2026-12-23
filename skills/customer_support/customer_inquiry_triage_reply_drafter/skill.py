"Classifies a customer contact by fixed rules, derives its handling, case \
reference and reply language, and checks the references and figures of the \
reply that the caller's agent writes."

import re
from datetime import date
from decimal import (
    Context,
    Decimal,
    ROUND_HALF_UP,
    InvalidOperation,
    DivisionByZero,
    Overflow,
)
from typing import Any

from skill_assay.core.base_skill import BaseSkill

REGISTRY_ID = "customer_support/customer_inquiry_triage_reply_drafter"
VERSION = "0.1.0"
PARAMETERS = {
    "type": "object",
    "properties": {
        "action": {
            "type": "string",
            "enum": ["triage", "check_draft"],
            "description": "required; `triage` or `check_draft`.",
        },
        "contact_ref": {
            "type": "string",
            "description": "required reference of this contact.",
        },
        "account_reference": {
            "type": "string",
            "description": "optional reference of the customer's account.",
        },
        "channel": {
            "type": "string",
            "description": "required; `call_transcript`, `email`, `secure_message` or `web_form`.",
        },
        "content": {
            "type": "string",
            "description": "required contact text; it is checked against its rule, read by no other \
rule and never returned.",
        },
        "language": {
            "type": "string",
            "description": "required language code; a supported code, or `und` when the contact gives \
no usable language hint.",
        },
        "default_reply_language": {
            "type": "string",
            "description": "optional language code, used when `language` is `und`.",
        },
        "prior_case_reference": {
            "type": "string",
            "description": "optional case reference of an earlier case that the contact refers to.",
        },
        "received_at": {
            "type": "string",
            "description": "required timestamp of the contact's arrival.",
        },
        "logged_at": {
            "type": "string",
            "description": "required timestamp of the log entry, not earlier than `received_at`.",
        },
        "reported_discrepancy": {
            "type": "object",
            "description": "optional object with exactly the keys `expected_amount` (amount), \
`observed_amount` (amount, different from `expected_amount` as a decimal \
value), `currency` (currency), `transaction_date` (date, not after the date \
of `received_at`) and `settled` (boolean, true when the mismatch has already \
been settled).",
        },
        "contact_kind": {
            "type": "string",
            "description": "required; `question` or `complaint`, as the caller declares it.",
        },
        "requires_legal_interpretation": {
            "type": "boolean",
            "description": "required boolean, as the caller declares it.",
        },
        "legal_referral_ref": {
            "type": "string",
            "description": "required reference of the designated party for legal questions.",
        },
        "draft": {
            "type": "object",
            "description": "the caller's reply, required with `check_draft` and refused with `triage`: \
an object with exactly the key `paragraphs`, an array of 1 to 6 one-line \
texts.",
        },
        "review": {
            "type": "object",
            "description": "the reviewer's recorded decision, required with `check_draft` and refused \
with `triage`: an object with the key `decision` (`pending`, `approved` or \
`rejected`) and the key `reviewer_ref` (reference), which is required with \
`approved` or `rejected` and refused with `pending`.",
        },
    },
    "required": ["action"],
    "additionalProperties": False,
}
MANIFEST = {"name": REGISTRY_ID, "version": VERSION, "parameters": PARAMETERS}


_REFERENCE = re.compile(r"[A-Z0-9][A-Z0-9-]{2,31}", re.ASCII)
_CURRENCY = re.compile(r"[A-Z]{3}", re.ASCII)
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", re.ASCII)
_TIMESTAMP = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", re.ASCII
)
_BRACKETED = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", re.ASCII)


_PRIOR_CASE = re.compile(r"[A-Z0-9][A-Z0-9-]{2,47}", re.ASCII)
_LANGUAGE = re.compile(r"[a-z]{2,3}", re.ASCII)
_AMOUNT = re.compile(r"(0|[1-9][0-9]{0,11})\.[0-9]{2}", re.ASCII)
_SUPPORTED = ("de", "en", "es", "fr", "it", "pt")
_FIELDS = (
    "action",
    "contact_ref",
    "account_reference",
    "channel",
    "content",
    "language",
    "default_reply_language",
    "prior_case_reference",
    "received_at",
    "logged_at",
    "reported_discrepancy",
    "contact_kind",
    "requires_legal_interpretation",
    "legal_referral_ref",
    "draft",
    "review",
)
_DISCREPANCY = "reported_discrepancy."
_PARAGRAPHS = "draft.paragraphs"


class _Invalid(Exception):
    def __init__(self, code, reason, path):
        self.code = code
        self.detail = {"reason": reason}
        if path is not None:
            self.detail["path"] = path


def _reject(reason, path):
    raise _Invalid("INVALID_REQUEST", reason, path)


def _object(value, keys, path=None):
    if not isinstance(value, dict):
        _reject("not_an_object" if path is None else "wrong_type", path)
    if any(key not in keys for key in value):
        _reject("unknown_key", path)


def _field(obj, key, prefix=""):
    if key not in obj:
        _reject("missing_key", prefix + key)
    return obj[key]


def _string(value, path, pattern=None, choices=None):
    if not isinstance(value, str):
        _reject("wrong_type", path)
    if pattern is not None and not pattern.fullmatch(value):
        _reject("invalid_value", path)
    if choices is not None and value not in choices:
        _reject("invalid_value", path)


def _text(value, path, low, high, multiline=False):
    _string(value, path)
    if not low <= len(value) <= high:
        _reject("out_of_bounds", path)
    if not value and low == 0:
        return
    if not value.strip(" \n" if multiline else " "):
        _reject("invalid_value", path)
    for char in value:
        if multiline and char == "\n":
            continue
        if ord(char) < 32 or 127 <= ord(char) <= 159 or 0xD800 <= ord(char) <= 0xDFFF:
            _reject("invalid_value", path)


def _array(value, path, low, high):
    if not isinstance(value, list):
        _reject("wrong_type", path)
    if not low <= len(value) <= high:
        _reject("out_of_bounds", path)


def _calendar(value, path):
    try:
        return date(int(value[:4]), int(value[5:7]), int(value[8:10]))
    except ValueError:
        raise _Invalid("INVALID_DATE", "invalid_date", path) from None


def _timestamp(value, path):
    if not _TIMESTAMP.fullmatch(value):
        raise _Invalid("INVALID_DATE", "invalid_date", path)
    day = _calendar(value, path)
    hour, minute, second = int(value[11:13]), int(value[14:16]), int(value[17:19])
    if hour > 23 or minute > 59 or second > 59:
        raise _Invalid("INVALID_DATE", "invalid_date", path)
    return day, hour, minute, second


def _context():
    return Context(
        prec=60,
        rounding=ROUND_HALF_UP,
        Emin=-999999,
        Emax=999999,
        capitals=1,
        clamp=0,
        flags=[],
        traps=[InvalidOperation, DivisionByZero, Overflow],
    )


_TOKEN = re.compile(r"[A-Za-z0-9_]+", re.ASCII)
_WORD = re.compile(r"[A-Za-z]+", re.ASCII)
_DIGIT = re.compile(r"[0-9]", re.ASCII)
_CANDIDATE = re.compile(r"[0-9.,]+", re.ASCII)
_NUMBER = re.compile(r"[0-9]+(,[0-9]{3})*(\.[0-9]+)?|\.[0-9]+", re.ASCII)
_FOLD = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz")
_NUMBER_WORDS = frozenset(
    "two three four five six seven eight nine ten eleven twelve thirteen fourteen "
    "fifteen sixteen seventeen eighteen nineteen twenty thirty forty fifty sixty "
    "seventy eighty ninety hundred thousand million billion trillion double twice "
    "triple doubled tripled halved".split(" ")
)


def _figures_supported(text, identifiers, figures):
    if any(ch.isdecimal() and not "0" <= ch <= "9" for ch in text):
        return False
    remaining = list(text)
    for match in _TOKEN.finditer(text):
        token = match.group()
        if any(_DIGIT.finditer(token)) and any(ch not in "0123456789" for ch in token):
            if token not in identifiers:
                return False
            remaining[match.start() : match.end()] = " " * len(token)
    for match in _WORD.finditer(text):
        if match.group().translate(_FOLD) in _NUMBER_WORDS:
            return False
    for match in _CANDIDATE.finditer("".join(remaining)):
        run = match.group()
        if not any(_DIGIT.finditer(run)):
            continue
        number = run[:-1] if run[-1] in ".," else run
        if not _NUMBER.fullmatch(number) or number.replace(",", "") not in figures:
            return False
    return True


def _reported_fields(report):
    _object(
        report,
        (
            "expected_amount",
            "observed_amount",
            "currency",
            "transaction_date",
            "settled",
        ),
        "reported_discrepancy",
    )
    for key in ("expected_amount", "observed_amount"):
        _string(_field(report, key, _DISCREPANCY), _DISCREPANCY + key, _AMOUNT)
    _string(
        _field(report, "currency", _DISCREPANCY), _DISCREPANCY + "currency", _CURRENCY
    )
    _string(
        _field(report, "transaction_date", _DISCREPANCY),
        _DISCREPANCY + "transaction_date",
    )
    if not isinstance(_field(report, "settled", _DISCREPANCY), bool):
        _reject("wrong_type", _DISCREPANCY + "settled")


def _draft_fields(draft):
    _object(draft, ("paragraphs",), "draft")
    paragraphs = _field(draft, "paragraphs", "draft.")
    _array(paragraphs, _PARAGRAPHS, 1, 6)
    for index, text in enumerate(paragraphs):
        _text(text, f"{_PARAGRAPHS}[{index}]", 1, 1000)
    if sum(len(p) for p in paragraphs) > 6000:
        _reject("out_of_bounds", _PARAGRAPHS)


def _decision(review):
    _object(review, ("decision", "reviewer_ref"), "review")
    decision = _field(review, "decision", "review.")
    _string(decision, "review.decision", choices=("pending", "approved", "rejected"))
    if decision == "pending":
        if "reviewer_ref" in review:
            _reject("not_allowed", "review.reviewer_ref")
    else:
        _string(
            _field(review, "reviewer_ref", "review."), "review.reviewer_ref", _REFERENCE
        )


def _check_request(params):
    _object(params, _FIELDS)
    action = _field(params, "action")
    _string(action, "action", choices=("triage", "check_draft"))
    _string(_field(params, "contact_ref"), "contact_ref", _REFERENCE)
    if "account_reference" in params:
        _string(params["account_reference"], "account_reference", _REFERENCE)
    _string(
        _field(params, "channel"),
        "channel",
        choices=("call_transcript", "email", "secure_message", "web_form"),
    )
    _text(_field(params, "content"), "content", 1, 20000, multiline=True)
    _string(_field(params, "language"), "language", _LANGUAGE)
    if "default_reply_language" in params:
        _string(params["default_reply_language"], "default_reply_language", _LANGUAGE)
    if "prior_case_reference" in params:
        _string(params["prior_case_reference"], "prior_case_reference", _PRIOR_CASE)
    for key in ("received_at", "logged_at"):
        _string(_field(params, key), key)
    if "reported_discrepancy" in params:
        _reported_fields(params["reported_discrepancy"])
    _string(
        _field(params, "contact_kind"),
        "contact_kind",
        choices=("question", "complaint"),
    )
    if not isinstance(_field(params, "requires_legal_interpretation"), bool):
        _reject("wrong_type", "requires_legal_interpretation")
    _string(_field(params, "legal_referral_ref"), "legal_referral_ref", _REFERENCE)
    if action == "triage":
        for key in ("draft", "review"):
            if key in params:
                _reject("not_allowed", key)
    else:
        _draft_fields(_field(params, "draft"))
        _decision(_field(params, "review"))


def _dates(params):
    received = _timestamp(params["received_at"], "received_at")
    logged = _timestamp(params["logged_at"], "logged_at")
    if logged < received:
        raise _Invalid("INVALID_DATE", "before_arrival", "logged_at")
    transaction = None
    if "reported_discrepancy" in params:
        value = params["reported_discrepancy"]["transaction_date"]
        path = _DISCREPANCY + "transaction_date"
        if not _DATE.fullmatch(value):
            raise _Invalid("INVALID_DATE", "invalid_date", path)
        transaction = _calendar(value, path)
    return received[0], transaction


def _language(params):
    language = params["language"]
    fallback = params.get("default_reply_language")
    if language != "und" and language not in _SUPPORTED:
        raise _Invalid("UNSUPPORTED_LANGUAGE", "unsupported_language", "language")
    if (fallback is not None or language == "und") and fallback not in _SUPPORTED:
        raise _Invalid(
            "UNSUPPORTED_LANGUAGE", "unsupported_language", "default_reply_language"
        )
    return fallback if language == "und" else language


def _amounts(report, received, transaction, ctx):
    if report is None:
        return []
    expected = Decimal(report["expected_amount"])
    observed = Decimal(report["observed_amount"])
    if ctx.compare(expected, observed).is_zero():
        raise _Invalid(
            "INVALID_DISCREPANCY", "equal_amounts", _DISCREPANCY + "observed_amount"
        )
    if transaction > received:
        raise _Invalid(
            "INVALID_DISCREPANCY",
            "transaction_after_arrival",
            _DISCREPANCY + "transaction_date",
        )
    difference = ctx.abs(ctx.subtract(observed, expected))
    quantized = ctx.quantize(difference, Decimal("0.01"))
    digits = "".join(str(d) for d in quantized.as_tuple().digits).rjust(3, "0")
    return [
        report["expected_amount"],
        report["observed_amount"],
        digits[:-2] + "." + digits[-2:],
    ]


def _classify(params):
    report = params.get("reported_discrepancy")
    if params["requires_legal_interpretation"]:
        return "legal_interpretation", "refer_to_legal"
    if report is not None and not report["settled"]:
        return "unresolved_discrepancy", "escalate_with_case"
    if params["contact_kind"] == "complaint":
        return "complaint", "draft_reply"
    if report is not None:
        return "settled_discrepancy", "draft_reply"
    if "prior_case_reference" in params:
        return "case_follow_up", "draft_reply"
    return "general_inquiry", "draft_reply"


def _references(params, case):
    refs = [
        params[key]
        for key in ("contact_ref", "account_reference", "prior_case_reference")
        if key in params
    ]
    if case is not None:
        refs.append(case)
    return refs


def _brackets(text, path, refs):
    start = None
    found = []
    plain = []
    for i, char in enumerate(text):
        if char == "[" and start is None:
            start = i + 1
        elif char == "]" and start is not None:
            token = text[start:i]
            if not _BRACKETED.fullmatch(token) or token not in refs:
                raise _Invalid("DRAFT_UNKNOWN_REFERENCE", "unknown_reference", path)
            found.append(token)
            start = None
            plain.append(" ")
        elif char in "[]":
            raise _Invalid("DRAFT_UNKNOWN_REFERENCE", "unknown_reference", path)
        elif start is None:
            plain.append(char)
    if start is not None:
        raise _Invalid("DRAFT_UNKNOWN_REFERENCE", "unknown_reference", path)
    return path, found, "".join(plain)


def _require_case(slots, case):
    if case is not None and not any(case in found for _, found, _ in slots):
        raise _Invalid(
            "DRAFT_CASE_REFERENCE_MISSING", "case_reference_missing", _PARAGRAPHS
        )


def _check_figures(slots, identifiers, figures, dates):
    for path, _, text in slots:
        plain = list(text)
        for match in _DATE.finditer(text):
            if match.group() in dates:
                plain[match.start() : match.end()] = " " * len(match.group())
        if not _figures_supported("".join(plain), identifiers, figures):
            raise _Invalid("DRAFT_UNSUPPORTED_FIGURE", "unsupported_figure", path)


def _checked_reply(params, permitted, refs, case, figures, dates):
    if not permitted:
        raise _Invalid("DRAFT_NOT_PERMITTED", "draft_not_permitted", "draft")
    paragraphs = params["draft"]["paragraphs"]
    slots = [
        _brackets(text, f"{_PARAGRAPHS}[{i}]", refs)
        for i, text in enumerate(paragraphs)
    ]
    _require_case(slots, case)
    _check_figures(slots, [*refs, params["legal_referral_ref"]], figures, dates)
    return "\n\n".join(paragraphs)


def _review_status(params, permitted):
    if not permitted:
        return "no_draft", "referred_to_legal", 1
    if params["action"] == "triage":
        return "no_draft", "awaiting_draft", 2
    return {
        "pending": ("awaiting_review", "awaiting_review", 3),
        "approved": ("approved", "reply_approved", 4),
        "rejected": ("rejected", "reply_rejected", 5),
    }[params["review"]["decision"]]


def _log(params, label, handling, case, outcome, row):
    return {
        "entry_ref": params["contact_ref"] + "-E" + str(row),
        "contact_ref": params["contact_ref"],
        "account_reference": params.get("account_reference"),
        "channel": params["channel"],
        "received_at": params["received_at"],
        "logged_at": params["logged_at"],
        "classification": label,
        "handling_action": handling,
        "complaint": params["contact_kind"] == "complaint",
        "case_reference": case,
        "outcome": outcome,
        "reviewer_ref": params.get("review", {}).get("reviewer_ref"),
    }


def _execute(params):
    ctx = _context()
    _check_request(params)
    received, transaction = _dates(params)
    language = _language(params)
    figures = _amounts(params.get("reported_discrepancy"), received, transaction, ctx)
    dates = [transaction.isoformat()] if transaction is not None else []
    label, handling = _classify(params)
    permitted = handling != "refer_to_legal"
    case = None
    if handling == "escalate_with_case":
        case = (
            "CASE-"
            + received.isoformat().replace("-", "")
            + "-"
            + params["contact_ref"]
        )
    refs = _references(params, case)
    reply = ""
    scaffold = None
    if params["action"] == "check_draft":
        reply = _checked_reply(params, permitted, refs, case, figures, dates)
    elif permitted:
        scaffold = {
            "paragraph_count": {"min": 1, "max": 6},
            "paragraph_max_code_points": 1000,
            "bracketable_references": refs,
            "required_references": [case] if case is not None else [],
            "admitted_figures": figures,
            "admitted_dates": dates,
        }
    state, outcome, row = _review_status(params, permitted)
    return {
        "status": "completed",
        "classification": label,
        "handling_action": handling,
        "drafting_permitted": permitted,
        "case_reference": case,
        "referral_to": None if permitted else params["legal_referral_ref"],
        "reply_language": language,
        "review_state": state,
        "draft_reply": reply,
        "reply_scaffold": scaffold,
        "log_entry": _log(params, label, handling, case, outcome, row),
    }


class CustomerInquiryTriageReplyDrafterSkill(BaseSkill):
    @property
    def manifest(self) -> dict[str, Any]:
        return MANIFEST

    def execute(self, params: dict[str, Any]) -> dict[str, Any]:
        try:
            return _execute(params)
        except _Invalid as exc:
            return {
                "status": "error",
                "error": {"code": exc.code, "detail": exc.detail},
            }
        except Exception as exc:
            return {
                "status": "error",
                "error": {
                    "code": "INTERNAL_ERROR",
                    "detail": {
                        "reason": "internal_error",
                        "exception": type(exc).__name__,
                    },
                },
            }
