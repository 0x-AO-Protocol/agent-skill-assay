"Routes a client's after-sales issue by topic and checks the citations, \
caveats and figures of the reply that the caller's agent writes."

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

REGISTRY_ID = "customer_support/after_sales_resolution_drafter"
VERSION = "0.1.0"
PARAMETERS = {
    "type": "object",
    "properties": {
        "action": {
            "type": "string",
            "enum": ["scaffold", "check_draft"],
            "description": "required; `scaffold` or `check_draft`.",
        },
        "as_of_date": {
            "type": "string",
            "description": "required date of this run; every log entry carries it, and no `resolved_on` \
may be after it.",
        },
        "account": {
            "type": "object",
            "description": "required object with exactly the keys `account_ref` (reference) and \
`prior_resolutions`, an array of 0 to 100 objects, each with exactly the \
keys `resolution_ref` (reference, unique among them), `issue_ref` \
(reference), `topic_id` (topic identifier) and `resolved_on` (date).",
        },
        "authority_scope": {
            "type": "object",
            "description": "required object with exactly the keys `operator_topics` (1 to 100 unique \
topic identifiers: the topics the operator answers), `vendor_topics` (0 to \
100 unique topic identifiers: the topics reserved for the vendor) and \
`vendor_ref` (reference of the vendor an escalation goes to).",
        },
        "issue": {
            "type": "object",
            "description": "required object with exactly the keys `issue_ref` (reference), `topic_id` \
(topic identifier), `status` (`new`, `acknowledged`, `in_progress`, \
`escalated`, `resolved` or `closed`), `elapsed_hours` (hours since the \
client raised the issue) and `expansion_signal` (`none`, `upgrade_inquiry` \
or `additional_service_inquiry`, as the caller declares it).",
        },
        "response_window_hours": {
            "type": "integer",
            "description": "required JSON integer from 1 to 720, written without a fraction or an \
exponent.",
        },
        "vendor_documentation": {
            "type": "array",
            "description": "required array of 1 to 50 excerpts, each an object with exactly the keys \
`section_ref` (section reference, unique, and equal to neither `issue_ref` \
nor `account_ref`) and `text` (one-line text of 1 to 2,000 code points).",
        },
        "draft": {
            "type": "object",
            "description": "the caller's reply, required with `check_draft` and refused with \
`scaffold`: an object with exactly the keys `opening` (one-line text of 0 to \
300 code points), `statements` (an array of 0 to 12 strings, each one-line \
text of 1 to 600 code points) and `closing` (one-line text of 1 to 600 code \
points).",
        },
        "approval": {
            "type": "object",
            "description": "the person's recorded decision, required with `check_draft` and refused \
with `scaffold`: an object with the key `decision` (`pending`, `approved` or \
`rejected`) and the key `approver_ref` (reference), which is required with \
`approved` or `rejected` and refused with `pending`.",
        },
    },
    "required": ["action"],
    "additionalProperties": False,
}
MANIFEST = {"name": REGISTRY_ID, "version": VERSION, "parameters": PARAMETERS}


_REFERENCE = re.compile(r"[A-Z0-9][A-Z0-9-]{2,31}", re.ASCII)
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", re.ASCII)
_BRACKETED = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", re.ASCII)
_TOPIC = re.compile(r"[a-z][a-z0-9_]{1,39}", re.ASCII)
_SECTION = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,31}", re.ASCII)
_HOURS = re.compile(r"(0|[1-9][0-9]{0,4})(\.[0-9]{1,2})?", re.ASCII)
_CLOSED = ("resolved", "closed")
_SIGNALS = {
    "none": None,
    "upgrade_inquiry": "an upgrade inquiry",
    "additional_service_inquiry": "an inquiry about an additional service",
}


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


def _text(value, path, low, high):
    _string(value, path)
    if not low <= len(value) <= high:
        _reject("out_of_bounds", path)
    if not value and low == 0:
        return
    if not value.strip(" "):
        _reject("invalid_value", path)
    for char in value:
        if ord(char) < 32 or 127 <= ord(char) <= 159 or 0xD800 <= ord(char) <= 0xDFFF:
            _reject("invalid_value", path)


def _array(value, path, low, high):
    if not isinstance(value, list):
        _reject("wrong_type", path)
    if not low <= len(value) <= high:
        _reject("out_of_bounds", path)


def _calendar(value, path):
    if not _DATE.fullmatch(value):
        raise _Invalid("INVALID_DATE", "invalid_date", path)
    try:
        return date(int(value[:4]), int(value[5:7]), int(value[8:10]))
    except ValueError:
        raise _Invalid("INVALID_DATE", "invalid_date", path) from None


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


def _check_account(account):
    _object(account, ("account_ref", "prior_resolutions"), "account")
    _string(
        _field(account, "account_ref", "account."), "account.account_ref", _REFERENCE
    )
    prior = _field(account, "prior_resolutions", "account.")
    _array(prior, "account.prior_resolutions", 0, 100)
    for index, record in enumerate(prior):
        path = f"account.prior_resolutions[{index}]"
        _object(
            record, ("resolution_ref", "issue_ref", "topic_id", "resolved_on"), path
        )
        for key, pattern in (
            ("resolution_ref", _REFERENCE),
            ("issue_ref", _REFERENCE),
            ("topic_id", _TOPIC),
            ("resolved_on", None),
        ):
            _string(_field(record, key, path + "."), path + "." + key, pattern)


def _check_scope(scope):
    _object(
        scope, ("operator_topics", "vendor_topics", "vendor_ref"), "authority_scope"
    )
    for key, minimum in (("operator_topics", 1), ("vendor_topics", 0)):
        topics = _field(scope, key, "authority_scope.")
        path = "authority_scope." + key
        _array(topics, path, minimum, 100)
        for index, topic in enumerate(topics):
            _string(topic, f"{path}[{index}]", _TOPIC)
    _string(
        _field(scope, "vendor_ref", "authority_scope."),
        "authority_scope.vendor_ref",
        _REFERENCE,
    )


def _check_issue(issue):
    _object(
        issue,
        ("issue_ref", "topic_id", "status", "elapsed_hours", "expansion_signal"),
        "issue",
    )
    _string(_field(issue, "issue_ref", "issue."), "issue.issue_ref", _REFERENCE)
    _string(_field(issue, "topic_id", "issue."), "issue.topic_id", _TOPIC)
    _string(
        _field(issue, "status", "issue."),
        "issue.status",
        choices=("new", "acknowledged", "in_progress", "escalated", *_CLOSED),
    )
    _string(_field(issue, "elapsed_hours", "issue."), "issue.elapsed_hours", _HOURS)
    _string(
        _field(issue, "expansion_signal", "issue."),
        "issue.expansion_signal",
        choices=_SIGNALS,
    )


def _check_documentation(excerpts):
    _array(excerpts, "vendor_documentation", 1, 50)
    for index, excerpt in enumerate(excerpts):
        path = f"vendor_documentation[{index}]"
        _object(excerpt, ("section_ref", "text"), path)
        _string(
            _field(excerpt, "section_ref", path + "."), path + ".section_ref", _SECTION
        )
        _text(_field(excerpt, "text", path + "."), path + ".text", 1, 2000)


def _check_slots(draft):
    _object(draft, ("opening", "statements", "closing"), "draft")
    _text(_field(draft, "opening", "draft."), "draft.opening", 0, 300)
    statements = _field(draft, "statements", "draft.")
    _array(statements, "draft.statements", 0, 12)
    for index, statement in enumerate(statements):
        _text(statement, f"draft.statements[{index}]", 1, 600)
    _text(_field(draft, "closing", "draft."), "draft.closing", 1, 600)


def _check_approval(approval):
    _object(approval, ("decision", "approver_ref"), "approval")
    decision = _field(approval, "decision", "approval.")
    _string(decision, "approval.decision", choices=("pending", "approved", "rejected"))
    if decision == "pending":
        if "approver_ref" in approval:
            _reject("not_allowed", "approval.approver_ref")
    else:
        _string(
            _field(approval, "approver_ref", "approval."),
            "approval.approver_ref",
            _REFERENCE,
        )


def _check_request(params):
    _object(
        params,
        (
            "action",
            "as_of_date",
            "account",
            "authority_scope",
            "issue",
            "response_window_hours",
            "vendor_documentation",
            "draft",
            "approval",
        ),
    )
    action = _field(params, "action")
    _string(action, "action", choices=("scaffold", "check_draft"))
    _string(_field(params, "as_of_date"), "as_of_date")
    _check_account(_field(params, "account"))
    _check_scope(_field(params, "authority_scope"))
    _check_issue(_field(params, "issue"))
    window = _field(params, "response_window_hours")
    if isinstance(window, bool) or not isinstance(window, int):
        _reject("wrong_type", "response_window_hours")
    if not 1 <= window <= 720:
        _reject("out_of_bounds", "response_window_hours")
    _check_documentation(_field(params, "vendor_documentation"))
    if action == "scaffold":
        for key in ("draft", "approval"):
            if key in params:
                _reject("not_allowed", key)
    else:
        _check_slots(_field(params, "draft"))
        _check_approval(_field(params, "approval"))


def _check_dates(params):
    run_date = _calendar(params["as_of_date"], "as_of_date")
    for index, record in enumerate(params["account"]["prior_resolutions"]):
        path = f"account.prior_resolutions[{index}].resolved_on"
        if _calendar(record["resolved_on"], path) > run_date:
            raise _Invalid("INVALID_DATE", "after_run_date", path)
    return run_date


def _unique(values, reason, path, suffix=""):
    seen = set()
    for index, value in enumerate(values):
        if value in seen:
            raise _Invalid("DUPLICATE_IDENTIFIER", reason, f"{path}[{index}]{suffix}")
        seen.add(value)


def _check_identifiers(params, refs):
    scope = params["authority_scope"]
    operator = scope["operator_topics"]
    vendor = scope["vendor_topics"]
    _unique(operator, "duplicate_operator_topic", "authority_scope.operator_topics")
    _unique(vendor, "duplicate_vendor_topic", "authority_scope.vendor_topics")
    sections = [doc["section_ref"] for doc in params["vendor_documentation"]]
    _unique(sections, "duplicate_section_ref", "vendor_documentation", ".section_ref")
    for index, section in enumerate(sections):
        if section in refs:
            raise _Invalid(
                "DUPLICATE_IDENTIFIER",
                "section_ref_collision",
                f"vendor_documentation[{index}].section_ref",
            )
    prior = params["account"]["prior_resolutions"]
    _unique(
        [row["resolution_ref"] for row in prior],
        "duplicate_resolution_ref",
        "account.prior_resolutions",
        ".resolution_ref",
    )
    for index, topic in enumerate(operator):
        if topic in vendor:
            raise _Invalid(
                "AUTHORITY_CONFLICT",
                "topic_on_both_lists",
                f"authority_scope.operator_topics[{index}]",
            )
    if params["issue"]["status"] in _CLOSED:
        raise _Invalid("ISSUE_ALREADY_CLOSED", "issue_closed", "issue.status")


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


def _mixed_tokens(text):
    mixed = set()
    remaining = list(text)
    for match in _TOKEN.finditer(text):
        token = match.group()
        if any(_DIGIT.finditer(token)) and any(ch not in "0123456789" for ch in token):
            mixed.add(token)
            remaining[match.start() : match.end()] = " " * len(token)
    return mixed, "".join(remaining)


def _words(text):
    return {match.group().translate(_FOLD) for match in _WORD.finditer(text)}


def _numbers(text):
    for match in _CANDIDATE.finditer(text):
        run = match.group()
        if not any(_DIGIT.finditer(run)):
            continue
        number = run[:-1] if run[-1] in ".," else run
        yield number if _NUMBER.fullmatch(number) else None


def _figures_supported(text, identifiers, sources):
    if any(ch.isdecimal() and not "0" <= ch <= "9" for ch in text):
        return False
    mixed, remaining = _mixed_tokens(text)
    supported = set(identifiers)
    source_numbers = []
    for source in sources:
        tokens, plain = _mixed_tokens(source)
        supported.update(tokens)
        source_numbers.append(plain)
    if not mixed.issubset(supported):
        return False
    words = _words(text) & _NUMBER_WORDS
    if words:
        for source in sources:
            words.difference_update(_words(source))
        if words:
            return False
    admitted = {
        number
        for plain in source_numbers
        for number in _numbers(plain)
        if number is not None
    }
    return all(number in admitted for number in _numbers(remaining))


def _closing_supported(closing, identifiers, caveats):
    return _figures_supported(closing, identifiers, [item["text"] for item in caveats])


def _read_brackets(text, path, refs, sections):
    citations = []
    parts = []
    start = 0
    while start < len(text):
        char = text[start]
        if char == "]":
            raise _Invalid("DRAFT_UNKNOWN_REFERENCE", "unknown_reference", path)
        if char != "[":
            parts.append(char)
            start += 1
            continue
        end = text.find("]", start + 1)
        token = text[start + 1 : end]
        if (
            end == -1
            or not _BRACKETED.fullmatch(token)
            or (token not in refs and token not in sections)
        ):
            raise _Invalid("DRAFT_UNKNOWN_REFERENCE", "unknown_reference", path)
        if token in sections and token not in citations:
            citations.append(token)
        parts.append(" ")
        start = end + 1
    return "".join(parts), citations


def _check_draft(params, route, refs, sections, caveats):
    draft = params["draft"]
    statements = draft["statements"]
    if bool(statements) != (route == "answer"):
        raise _Invalid(
            "DRAFT_STRUCTURE_MISMATCH", "statement_count", "draft.statements"
        )
    opening, _ = _read_brackets(draft["opening"], "draft.opening", refs, ())
    slots = []
    for index, statement in enumerate(statements):
        path = f"draft.statements[{index}]"
        plain, citations = _read_brackets(statement, path, refs, sections)
        slots.append((path, plain, citations))
    closing, _ = _read_brackets(draft["closing"], "draft.closing", refs, ())

    cited = []
    for path, _, citations in slots:
        if not citations:
            raise _Invalid("DRAFT_CITATION_MISSING", "citation_missing", path)
        for section in citations:
            if section not in cited:
                cited.append(section)
    for caveat in caveats:
        if caveat["text"] not in draft["closing"]:
            raise _Invalid("DRAFT_CAVEAT_MISSING", "caveat_missing", "draft.closing")

    scope = params["authority_scope"]
    identifiers = set(refs)
    identifiers.update(sections)
    identifiers.add(scope["vendor_ref"])
    identifiers.add(params["issue"]["topic_id"])
    identifiers.update(scope["operator_topics"])
    identifiers.update(scope["vendor_topics"])
    identifiers.update(
        row["topic_id"] for row in params["account"]["prior_resolutions"]
    )
    if not _figures_supported(opening, identifiers, []):
        raise _Invalid(
            "DRAFT_UNSUPPORTED_FIGURE", "unsupported_figure", "draft.opening"
        )
    for path, plain, citations in slots:
        if not _figures_supported(
            plain, identifiers, [sections[key] for key in citations]
        ):
            raise _Invalid("DRAFT_UNSUPPORTED_FIGURE", "unsupported_figure", path)
    if not _closing_supported(closing, identifiers, caveats):
        raise _Invalid(
            "DRAFT_UNSUPPORTED_FIGURE", "unsupported_figure", "draft.closing"
        )
    return cited


_ROUTE_CAVEATS = {
    "answer": (
        "documentation_scope",
        "This reply is limited to the documentation sections cited above.",
    ),
    "escalate_to_vendor": (
        "vendor_referral",
        "Your question concerns a matter reserved for the vendor and has been passed to the vendor for an answer.",
    ),
    "decline_out_of_scope": (
        "outside_scope",
        "Your question is outside the support we provide, so we cannot answer it here.",
    ),
}


def _caveats(route, within):
    name, text = _ROUTE_CAVEATS[route]
    notices = [{"caveat_id": name, "text": text}]
    if not within:
        notices.append(
            {
                "caveat_id": "late_acknowledgement",
                "text": "We are sorry that this acknowledgement reaches you after our response window.",
            }
        )
    return notices


def _route(topic, scope):
    if topic in scope["operator_topics"]:
        return "answer", "resolved"
    if topic in scope["vendor_topics"]:
        return "escalate_to_vendor", "escalated"
    return "decline_out_of_scope", "closed"


def _tracking(issue, release, prior):
    topic = issue["topic_id"]
    return {
        "issue_ref": issue["issue_ref"],
        "topic_id": topic,
        "current_state": issue["status"],
        "state_on_release": release,
        "closure_on_release": release in _CLOSED,
        "related_prior_resolutions": [
            row["resolution_ref"] for row in prior if row["topic_id"] == topic
        ],
    }


def _escalation(route, vendor, topic, refs):
    if route != "escalate_to_vendor":
        return {"required": False, "vendor_ref": None, "summary": None}
    issue, account = refs
    summary = (
        f"Issue {issue} on account {account} concerns topic {topic}, "
        f"which is reserved for vendor {vendor}, and is escalated for the vendor's answer."
    )
    return {"required": True, "vendor_ref": vendor, "summary": summary}


def _lead(signal, refs):
    issue, account = refs
    phrase = _SIGNALS[signal]
    summary = None
    if phrase is not None:
        summary = f"Account {account} raised {phrase} in issue {issue}."
    return {"flagged": phrase is not None, "signal": signal, "summary": summary}


def _scaffold(route, refs, sections, caveats):
    answer = route == "answer"
    return {
        "statement_count": {"min": 1, "max": 12} if answer else {"min": 0, "max": 0},
        "opening_max_code_points": 300,
        "statement_max_code_points": 600,
        "closing_max_code_points": 600,
        "citable_sections": list(sections) if answer else [],
        "bracketable_references": refs,
        "required_caveats": caveats,
    }


def _log(approval, route, flagged, run_date, refs):
    issue, account = refs
    decision = approval["decision"]
    rows = (
        ("reply_awaiting_approval", decision == "pending"),
        ("reply_approved", decision == "approved"),
        ("reply_rejected", decision == "rejected"),
        ("resolution_recorded", decision == "approved" and route == "answer"),
        (
            "vendor_escalation_recorded",
            decision == "approved" and route == "escalate_to_vendor",
        ),
        ("expansion_lead_recorded", flagged),
    )
    return [
        {
            "entry_ref": f"{issue}-L{index}",
            "entry_date": run_date.isoformat(),
            "account_ref": account,
            "issue_ref": issue,
            "entry_type": entry_type,
            "routing_action": route,
            "approver_ref": approval.get("approver_ref"),
        }
        for index, (entry_type, include) in enumerate(rows, 1)
        if include
    ]


def _execute(params):
    _check_request(params)
    run_date = _check_dates(params)
    issue = params["issue"]
    account = params["account"]
    scope = params["authority_scope"]
    refs = [issue["issue_ref"], account["account_ref"]]
    _check_identifiers(params, refs)

    topic = issue["topic_id"]
    route, release = _route(topic, scope)
    delta = _context().compare(
        Decimal(issue["elapsed_hours"]), Decimal(params["response_window_hours"])
    )
    within = delta.is_signed() or delta.is_zero()
    sections = {
        doc["section_ref"]: doc["text"] for doc in params["vendor_documentation"]
    }
    caveats = _caveats(route, within)
    result = {"status": "completed", "routing_action": route}
    if params["action"] == "check_draft":
        citations = _check_draft(params, route, refs, sections, caveats)
        decision = params["approval"]["decision"]
        result["approval_status"] = (
            "awaiting_approval" if decision == "pending" else decision
        )
    result["within_response_window"] = within
    result["issue_tracking"] = _tracking(issue, release, account["prior_resolutions"])
    result["escalation"] = _escalation(route, scope["vendor_ref"], topic, refs)
    result["expansion_lead"] = _lead(issue["expansion_signal"], refs)
    if params["action"] == "scaffold":
        result["reply_scaffold"] = _scaffold(route, refs, sections, caveats)
        return result
    draft = params["draft"]
    parts = (draft["opening"], " ".join(draft["statements"]), draft["closing"])
    result["documentation_citations"] = citations
    result["draft_response"] = "\n\n".join(part for part in parts if part)
    result["account_log_entries"] = _log(
        params["approval"], route, result["expansion_lead"]["flagged"], run_date, refs
    )
    return result


class AfterSalesResolutionDrafterSkill(BaseSkill):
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
