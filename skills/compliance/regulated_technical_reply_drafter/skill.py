# SPDX-License-Identifier: MIT
"""Build the scaffold of a technical reply to a customer question from declared supplier \
notes, regulatory references and authorized commercial wording, check the statements \
that the caller's agent writes into it, and assemble the reply for the operator's \
approval."""

import hashlib
import re

from skill_assay.core.base_skill import BaseSkill

PARAMETERS = {
    "type": "object",
    "properties": {
        "action": {
            "type": "string",
            "enum": ["scaffold", "check_draft"],
            "description": "Required; `scaffold` or `check_draft`.",
        },
        "request_type": {
            "type": "string",
            "description": "Required; `product_recommendation` or `efficiency_explanation`.",
        },
        "customer_question": {
            "type": "object",
            "description": (
                "Required; an object with exactly the keys `question_id` (an identifier), `text` (a "
                "question text: checked, not read for meaning and not returned) and `depth` (a depth: "
                "the technical depth the question asks for)."
            ),
        },
        "use_case": {
            "type": "string",
            "description": (
                "Required with `product_recommendation` and optional with `efficiency_explanation`; an "
                "identifier of the declared use case."
            ),
        },
        "vertical": {
            "type": "string",
            "description": "Optional; an identifier of the declared vertical.",
        },
        "product_id": {
            "type": "string",
            "description": (
                "Required with `efficiency_explanation` and refused with `product_recommendation`; an "
                "identifier of the product to explain."
            ),
        },
        "operator_profile": {
            "type": "object",
            "description": (
                "Required; an object with the keys `operator_id` (an identifier), `max_depth` (a depth: "
                "the operator's configured level) and, optionally, `specialist_ref` (an identifier of "
                "the specialist to involve on escalation), and no other key."
            ),
        },
        "product_notes": {
            "type": "array",
            "description": (
                "Required; a list of 1 to 50 supplier notes, each with exactly the keys `note_id` (an "
                "identifier, unique among the notes and the references together), `product_id` (an "
                "identifier; several notes may describe one product), `title` (a title), `use_cases` (a "
                "list of 1 to 20 identifiers, unique within the list), `complies_with` (a list of 0 to "
                "20 identifiers, unique within the list: the references with which the note declares "
                "compliance) and `figures` (a list of 0 to 20 figures)."
            ),
        },
        "compliance_references": {
            "type": "array",
            "description": (
                "Required; a list of 0 to 50 regulatory references, each with exactly the keys "
                "`reference_id` (an identifier, unique among the notes and the references together), "
                "`title` (a title), `use_cases` (a list of 1 to 20 identifiers, unique within the "
                "list), `verticals` (a list of 0 to 20 identifiers, unique within the list; an empty "
                "list means the reference applies in every vertical) and `figures` (a list of 0 to 20 "
                "figures)."
            ),
        },
        "authorized_terms": {
            "type": "array",
            "description": (
                "Required; a list of 0 to 50 items of authorized commercial wording, each with exactly "
                "the keys `term_id` (an identifier, unique among the terms), `product_id` (an "
                "identifier of the product of at least one note) and `wording` (a wording)."
            ),
        },
        "draft": {
            "type": "object",
            "description": (
                "Required with `check_draft` and refused with `scaffold`; the caller's draft, an object "
                "as stated under The draft."
            ),
        },
        "approval": {
            "type": "object",
            "description": (
                "Optional with `check_draft` and refused with `scaffold`; an object with exactly the "
                "keys `draft_reference` (a draft reference), `decision` (`approve` or `reject`) and "
                "`approver_ref` (an identifier)."
            ),
        },
    },
    "required": ["action"],
    "additionalProperties": False,
}
MANIFEST = {
    "name": "compliance/regulated_technical_reply_drafter",
    "version": "0.1.0",
    "parameters": PARAMETERS,
}

CAVEATS = (
    (
        "Each recognized number in a statement matches a figure value or a number in a title "
        "from a source cited for that statement. Recognized number words match words in those "
        "titles. Under the figure rule, mixed tokens containing digits may match a cited title "
        "or an eligible identifier supplied in the request. The operator reviews attribution, "
        "accuracy, units and meaning before sending."
    ),
    "This recommendation covers the stated use case and the regulations cited in this reply.",
    "A specialist will follow up on the technical depth of this question.",
)
SECTION_HEADINGS = {
    "answer": "Answer",
    "product_facts": "Recommended products",
    "regulatory_basis": "Regulatory basis",
    "energy_performance": "Energy performance",
    "environmental_footprint": "Environmental footprint",
}
FIT_SUMMARY_TEMPLATE = (
    "The supplier notes of {product_id} declare compliance with every reference that "
    "applies to use case {use_case}: {references}."
)
HEADER_QUESTION = "Question "
HEADER_REQUEST_TYPE = "Request type: "
HEADER_USE_CASE = "Use case: "
HEADER_VERTICAL = "Vertical: "
HEADER_PRODUCT = "Product: "
LABEL_COMMERCIAL_TERMS = "Commercial terms"
LABEL_NOTES = "Notes"
LINE_DASH = "- "
MARKER_SOURCE_START = " [src:"
MARKER_TERM_START = " [term:"
MARKER_END = "]"


class _Violation(Exception):
    def __init__(self, code, reason, path=None):
        super().__init__(code)
        self.code = code
        self.detail = {"reason": reason}
        if path is not None:
            self.detail["path"] = path


def _invalid(reason, path=None):
    raise _Violation("INVALID_REQUEST", reason, path)


def _require(value, kind, path):
    if type(value) is not kind:
        _invalid("invalid_type", path)


def _object(value, path, fields, optional=(), forbidden=()):
    if path is None and not isinstance(value, dict):
        _invalid("parameters_not_object")
    _require(value, dict, path)
    for key in value:
        if key not in fields:
            _invalid("unknown_key", f"{path}.{key}" if path else key)
    for key, check in fields.items():
        location = f"{path}.{key}" if path else key
        if key in forbidden:
            if key in value:
                _invalid("field_not_allowed", location)
        elif key in value:
            check(value[key], location)
        elif key not in optional:
            _invalid("missing_field", location)


def _array(check, low, high):
    def validate(values, path):
        _require(values, list, path)
        if not low <= len(values) <= high:
            _invalid("out_of_range", path)
        for i, item in enumerate(values):
            check(item, f"{path}[{i}]")

    return validate


def _string(value, path):
    _require(value, str, path)


def _choice(choices, reason="invalid_value"):
    def validate(value, path):
        _string(value, path)
        if value not in choices:
            _invalid(reason, path)

    return validate


def _matching(pattern):
    def validate(value, path):
        _string(value, path)
        if not pattern.fullmatch(value):
            _invalid("invalid_value", path)

    return validate


_DEPTHS = ("basic", "intermediate", "advanced", "expert")
_UNITS = (
    "W",
    "kW",
    "kWh",
    "kWh_per_year",
    "dB",
    "index",
    "percent",
    "kg",
    "kg_co2e",
    "kg_co2e_per_year",
    "m3_per_h",
    "bar",
    "degC",
    "years",
    "count",
)
_RECOMMEND = "product_recommendation"
_EXPLAIN = "efficiency_explanation"
_ID = re.compile(r"[A-Za-z0-9_]+(-[A-Za-z0-9_]+)*", re.ASCII)
_VALUE = re.compile(r"(0|[1-9][0-9]{0,11})(\.[0-9]{1,6})?", re.ASCII)
_REFERENCE = re.compile(r"RD-[0-9a-f]{16}", re.ASCII)


def _identifier(value, path):
    _string(value, path)
    if not 1 <= len(value) <= 64:
        _invalid("out_of_range", path)
    if not _ID.fullmatch(value):
        _invalid("invalid_value", path)


def _other_decimal(char):
    return char.isdecimal() and not "0" <= char <= "9"


def _question_text(value, path):
    _string(value, path)
    if not 1 <= len(value) <= 2000:
        _invalid("out_of_range", path)
    if not value.strip(" \n"):
        _invalid("invalid_value", path)
    for c in value:
        n = ord(c)
        if n <= 9 or 11 <= n <= 31 or 127 <= n <= 159 or 55296 <= n <= 57343:
            _invalid("invalid_value", path)


def _source_text(limit):
    def validate(value, path):
        _string(value, path)
        if not 1 <= len(value) <= limit:
            _invalid("out_of_range", path)
        if not value.strip(" "):
            _invalid("invalid_value", path)
        for c in value:
            n = ord(c)
            if (
                n <= 31
                or 127 <= n <= 159
                or 55296 <= n <= 57343
                or c in "[]"
                or _other_decimal(c)
            ):
                _invalid("invalid_value", path)

    return validate


def _question(value, path):
    _object(
        value,
        path,
        {"question_id": _identifier, "text": _question_text, "depth": _choice(_DEPTHS)},
    )


def _profile(value, path):
    _object(
        value,
        path,
        {
            "operator_id": _identifier,
            "max_depth": _choice(_DEPTHS),
            "specialist_ref": _identifier,
        },
        optional=("specialist_ref",),
    )


def _figure(value, path):
    _object(
        value,
        path,
        {"figure_id": _identifier, "value": _matching(_VALUE), "unit": _choice(_UNITS)},
    )


def _note(value, path):
    _object(
        value,
        path,
        {
            "note_id": _identifier,
            "product_id": _identifier,
            "title": _source_text(200),
            "use_cases": _array(_identifier, 1, 20),
            "complies_with": _array(_identifier, 0, 20),
            "figures": _array(_figure, 0, 20),
        },
    )


def _reference(value, path):
    _object(
        value,
        path,
        {
            "reference_id": _identifier,
            "title": _source_text(200),
            "use_cases": _array(_identifier, 1, 20),
            "verticals": _array(_identifier, 0, 20),
            "figures": _array(_figure, 0, 20),
        },
    )


def _term(value, path):
    _object(
        value,
        path,
        {
            "term_id": _identifier,
            "product_id": _identifier,
            "wording": _source_text(500),
        },
    )


def _draft_object(value, path):
    _require(value, dict, path)


def _approval(value, path):
    _object(
        value,
        path,
        {
            "draft_reference": _matching(_REFERENCE),
            "decision": _choice(("approve", "reject")),
            "approver_ref": _identifier,
        },
    )


def _request(params):
    optional = ["vertical", "approval"]
    forbidden = []
    if isinstance(params, dict):
        if params.get("request_type") == _RECOMMEND:
            forbidden.append("product_id")
        else:
            optional.append("use_case")
        if params.get("action") == "scaffold":
            forbidden.extend(["draft", "approval"])
    _object(
        params,
        None,
        {
            "action": _choice(("scaffold", "check_draft"), "unknown_action"),
            "request_type": _choice((_RECOMMEND, _EXPLAIN)),
            "customer_question": _question,
            "use_case": _identifier,
            "vertical": _identifier,
            "product_id": _identifier,
            "operator_profile": _profile,
            "product_notes": _array(_note, 1, 50),
            "compliance_references": _array(_reference, 0, 50),
            "authorized_terms": _array(_term, 0, 50),
            "draft": _draft_object,
            "approval": _approval,
        },
        optional,
        forbidden,
    )


def _unique(values, path, field=None, seen=None, code="DUPLICATE_IDENTIFIER"):
    if seen is None:
        seen = set()
    for i, item in enumerate(values):
        value = item[field] if field else item
        if value in seen:
            location = f"{path}[{i}]"
            if field:
                location += "." + field
            raise _Violation(code, "duplicate_id", location)
        seen.add(value)


def _duplicates(params):
    seen = set()
    _unique(params["product_notes"], "product_notes", "note_id", seen)
    _unique(
        params["compliance_references"], "compliance_references", "reference_id", seen
    )
    _unique(params["authorized_terms"], "authorized_terms", "term_id")
    sources = [
        (item, f"{group}[{i}]")
        for group in ("product_notes", "compliance_references")
        for i, item in enumerate(params[group])
    ]
    for item, path in sources:
        _unique(item["figures"], path + ".figures", "figure_id")
    for key in ("use_cases", "verticals", "complies_with"):
        for item, path in sources:
            if key in item:
                _unique(item[key], path + "." + key)


def _links(params):
    references = {ref["reference_id"] for ref in params["compliance_references"]}
    products = {note["product_id"] for note in params["product_notes"]}
    for i, note in enumerate(params["product_notes"]):
        for j, ref in enumerate(note["complies_with"]):
            if ref not in references:
                raise _Violation(
                    "UNKNOWN_IDENTIFIER",
                    "unknown_reference",
                    f"product_notes[{i}].complies_with[{j}]",
                )
    for i, term in enumerate(params["authorized_terms"]):
        if term["product_id"] not in products:
            raise _Violation(
                "UNKNOWN_IDENTIFIER",
                "unknown_product",
                f"authorized_terms[{i}].product_id",
            )


def _in_scope(params, ref):
    return ("use_case" not in params or params["use_case"] in ref["use_cases"]) and (
        not ref["verticals"] or params.get("vertical") in ref["verticals"]
    )


def _candidate_notes(params):
    groups = {}
    for note in params["product_notes"]:
        if params["request_type"] == _RECOMMEND:
            if params["use_case"] not in note["use_cases"]:
                continue
        elif note["product_id"] != params["product_id"]:
            continue
        groups.setdefault(note["product_id"], {})[note["note_id"]] = note
    if not groups:
        if params["request_type"] == _RECOMMEND:
            raise _Violation("NOTE_MISSING", "no_note_for_use_case", "use_case")
        raise _Violation("NOTE_MISSING", "no_note_for_product", "product_id")
    return groups


def _applicable(params, groups):
    refs = sorted(
        ref["reference_id"]
        for ref in params["compliance_references"]
        if _in_scope(params, ref)
    )
    if params["request_type"] == _EXPLAIN:
        declared = {
            ref
            for note in groups[params["product_id"]].values()
            for ref in note["complies_with"]
        }
        return [key for key in refs if key in declared]
    if not refs:
        raise _Violation("REFERENCE_MISSING", "no_applicable_reference", "use_case")
    return refs


def _products(params, groups, refs):
    selected = []
    recommended = []
    excluded = []
    if params["request_type"] == _EXPLAIN:
        return sorted(groups[params["product_id"]]), recommended, excluded
    for product in sorted(groups):
        notes = groups[product]
        declared = {key for note in notes.values() for key in note["complies_with"]}
        missing = [ref for ref in refs if ref not in declared]
        if missing:
            excluded.append({"product_id": product, "missing_references": missing})
        else:
            ids = sorted(notes)
            selected.extend(ids)
            summary = (
                FIT_SUMMARY_TEMPLATE.replace("{product_id}", product)
                .replace("{use_case}", params["use_case"])
                .replace("{references}", ", ".join(refs))
            )
            recommended.append(
                {
                    "product_id": product,
                    "note_ids": ids,
                    "regulatory_basis": refs,
                    "fit_summary": summary,
                }
            )
    if not recommended:
        raise _Violation("NO_COMPLIANT_PRODUCT", "no_compliant_product", "use_case")
    return selected, recommended, excluded


def _escalation(params):
    depth = params["customer_question"]["depth"]
    profile = params["operator_profile"]
    level = profile["max_depth"]
    required = _DEPTHS.index(depth) > _DEPTHS.index(level)
    return {
        "required": required,
        "reason": "question_depth_above_operator_level" if required else None,
        "question_depth": depth,
        "operator_max_depth": level,
        "specialist_ref": profile.get("specialist_ref"),
    }


def _sources(params):
    sources = {}
    for collection, field, kind in [
        ("product_notes", "note_id", "supplier_note"),
        ("compliance_references", "reference_id", "regulatory_reference"),
    ]:
        for item in params[collection]:
            key = item[field]
            sources[key] = {
                "source_id": key,
                "source_type": kind,
                "product_id": item.get("product_id"),
                "title": item["title"],
                "figures": [dict(entry) for entry in item["figures"]],
            }
    return sources


def _section(name, minimum, maximum, sources):
    return {
        "section_id": name,
        "heading": SECTION_HEADINGS[name],
        "min_statements": minimum,
        "max_statements": maximum,
        "allowed_sources": sources,
    }


def _scaffold(params, result, notes, sources):
    refs = result["applicable_references"]
    combined = notes + refs
    caveats = [CAVEATS[0]]
    if params["request_type"] == _RECOMMEND:
        products = {item["product_id"] for item in result["recommended_products"]}
        sections = [
            _section("answer", 1, 3, combined),
            _section("product_facts", 1, 6, notes),
            _section("regulatory_basis", 1, 6, refs),
        ]
        caveats.append(CAVEATS[1])
    else:
        products = {params["product_id"]}
        sections = [
            _section("answer", 1, 3, combined),
            _section("energy_performance", 1, 6, combined),
            _section("environmental_footprint", 1, 6, combined),
        ]
    if result["escalation"]["required"]:
        caveats.append(CAVEATS[2])
    return {
        "sections": sections,
        "caps": {
            "statement_text": 300,
            "cites_per_statement": 6,
            "term_ids": 6,
            "identifier_length": 64,
        },
        "sources": [sources[key] for key in combined],
        "term_options": [
            {
                "term_id": t["term_id"],
                "product_id": t["product_id"],
                "wording": t["wording"],
            }
            for t in params["authorized_terms"]
            if t["product_id"] in products
        ],
        "required_caveats": caveats,
    }


def _entries(value, path):
    if isinstance(value, list):
        for i, item in enumerate(value):
            yield item, f"{path}[{i}]"


def _objects(value, path):
    for item, location in _entries(value, path):
        if isinstance(item, dict):
            yield item, location


def _bound(value, kind, limit, reason, path):
    if isinstance(value, kind) and len(value) > limit:
        raise _Violation("DRAFT_TOO_LARGE", reason, path)


def _draft_size(draft):
    raw = draft.get("sections")
    _bound(raw, list, 3, "too_many_sections", "draft.sections")
    sections = list(_objects(raw, "draft.sections"))
    rows = []
    for section, path in sections:
        items = section.get("statements")
        _bound(items, list, 6, "too_many_statements", path + ".statements")
        rows.extend(_objects(items, path + ".statements"))
    for row, path in rows:
        _bound(row.get("cites"), list, 6, "too_many_cites", path + ".cites")
    for row, path in rows:
        _bound(row.get("text"), str, 300, "text_too_long", path + ".text")
    terms = draft.get("term_ids")
    _bound(terms, list, 6, "too_many_terms", "draft.term_ids")
    for section, path in sections:
        _bound(
            section.get("section_id"),
            str,
            64,
            "section_id_too_long",
            path + ".section_id",
        )
    for row, path in rows:
        for key, location in _entries(row.get("cites"), path + ".cites"):
            _bound(key, str, 64, "cite_too_long", location)
    for key, path in _entries(terms, "draft.term_ids"):
        _bound(key, str, 64, "term_id_too_long", path)


_STRUCTURE = "DRAFT_STRUCTURE_MISMATCH"


def _shape(path):
    raise _Violation(_STRUCTURE, "invalid_shape", path)


def _keys(value, path, allowed):
    if not isinstance(value, dict):
        _shape(path)
    for key in value:
        if key not in allowed:
            _shape(f"{path}.{key}")


def _strings(values, path, minimum=0):
    if not isinstance(values, list) or len(values) < minimum:
        _shape(path)
    for key, location in _entries(values, path):
        if not isinstance(key, str) or len(key) < 1:
            _shape(location)


def _draft_rows(draft):
    _keys(draft, "draft", ("sections", "term_ids"))
    if not isinstance(draft.get("sections"), list):
        _shape("draft.sections")
    rows = []
    for i, section in enumerate(draft["sections"]):
        path = f"draft.sections[{i}]"
        _keys(section, path, ("section_id", "statements"))
        if (
            not isinstance(section.get("section_id"), str)
            or len(section["section_id"]) < 1
        ):
            _shape(path + ".section_id")
        if not isinstance(section.get("statements"), list):
            _shape(path + ".statements")
        for j, row in enumerate(section["statements"]):
            location = f"{path}.statements[{j}]"
            _keys(row, location, ("text", "cites"))
            if not isinstance(row.get("text"), str):
                _shape(location + ".text")
            _strings(row.get("cites"), location + ".cites")
            rows.append((i, j, row, location))
    _strings(draft.get("term_ids", []), "draft.term_ids", minimum=0)
    return rows


def _valid_statement(text):
    if len(text) < 1 or not text.strip(" "):
        return False
    for c in text:
        n = ord(c)
        if n <= 31 or 127 <= n <= 159 or 55296 <= n <= 57343 or c in "[]":
            return False
    return True


def _structure(draft, scaffold):
    rows = _draft_rows(draft)
    for _, _, row, path in rows:
        if len(row["cites"]) < 1:
            raise _Violation(_STRUCTURE, "no_citation", path + ".cites")
    required = scaffold["sections"]
    sections = draft["sections"]
    if [s["section_id"] for s in sections] != [s["section_id"] for s in required]:
        raise _Violation(_STRUCTURE, "section_mismatch", "draft.sections")
    for i, section in enumerate(sections):
        limits = required[i]
        if (
            not limits["min_statements"]
            <= len(section["statements"])
            <= limits["max_statements"]
        ):
            raise _Violation(
                _STRUCTURE, "statement_count", f"draft.sections[{i}].statements"
            )
    for _, _, row, path in rows:
        if not _valid_statement(row["text"]):
            raise _Violation(_STRUCTURE, "invalid_text", path + ".text")
    for _, _, row, path in rows:
        _unique(row["cites"], path + ".cites", code=_STRUCTURE)
    terms = draft.get("term_ids", [])
    _unique(terms, "draft.term_ids", code=_STRUCTURE)
    return rows


def _citations(rows, scaffold, sources):
    cited = {}
    for i, j, row, path in rows:
        section = scaffold["sections"][i]
        for key, location in _entries(row["cites"], path + ".cites"):
            if key not in sources:
                raise _Violation("CITATION_NOT_ALLOWED", "unknown_source", location)
            if key not in section["allowed_sources"]:
                raise _Violation("CITATION_NOT_ALLOWED", "source_not_allowed", location)
            if key not in cited:
                source = sources[key]
                cited[key] = {
                    "source_id": key,
                    "source_type": source["source_type"],
                    "title": source["title"],
                    "supports": [],
                }
            cited[key]["supports"].append(section["section_id"] + "/" + str(j + 1))
    return list(cited.values())


def _terms(params, scaffold, rows):
    known = {term["term_id"] for term in params["authorized_terms"]}
    allowed = {term["term_id"]: term for term in scaffold["term_options"]}
    selected = []
    for key, path in _entries(params["draft"].get("term_ids", []), "draft.term_ids"):
        if key not in known:
            raise _Violation("UNAUTHORIZED_TERM", "unknown_term", path)
        if key not in allowed:
            raise _Violation("UNAUTHORIZED_TERM", "term_not_admitted", path)
        selected.append(allowed[key])
    for _, _, row, path in rows:
        if any(c in "$¢£¤¥₩€₹₽" for c in row["text"]):
            raise _Violation("UNAUTHORIZED_TERM", "currency_sign", path + ".text")
    return selected


WORD = re.compile(r"[A-Za-z0-9_]+([-.,]+[A-Za-z0-9_]+)*", re.ASCII)
GROUPED = re.compile(r"[0-9]{1,3}(,[0-9]{3})+(\.[0-9]+)?", re.ASCII)
PLAIN = re.compile(r"[0-9]+(\.[0-9]+)?", re.ASCII)
_TOKEN = re.compile(r"[A-Za-z0-9_]+", re.ASCII)
_DIGIT_SPAN = re.compile(r"[0-9.,]+", re.ASCII)
_POINT = re.compile(r"(?<![A-Za-z0-9_])\.(?=[0-9])", re.ASCII)
_NUMBER_WORDS = {
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
    "twenty",
    "thirty",
    "forty",
    "fifty",
    "sixty",
    "seventy",
    "eighty",
    "ninety",
    "hundred",
    "thousand",
    "million",
    "billion",
    "trillion",
    "double",
    "twice",
    "triple",
    "doubled",
    "tripled",
    "halved",
}


def _identifiers(params):
    ids = {
        params["customer_question"]["question_id"],
        params["operator_profile"]["operator_id"],
    }
    if "specialist_ref" in params["operator_profile"]:
        ids.add(params["operator_profile"]["specialist_ref"])
    for key in ("use_case", "vertical", "product_id"):
        if key in params:
            ids.add(params[key])
    for note in params["product_notes"]:
        ids.update((note["note_id"], note["product_id"]))
        ids.update(note["use_cases"])
        ids.update(note["complies_with"])
        ids.update(f["figure_id"] for f in note["figures"])
    for ref in params["compliance_references"]:
        ids.add(ref["reference_id"])
        ids.update(ref["use_cases"])
        ids.update(ref["verticals"])
        ids.update(f["figure_id"] for f in ref["figures"])
    for term in params["authorized_terms"]:
        ids.update((term["term_id"], term["product_id"]))
    return ids


def _fold(token):
    return "".join(chr(ord(c) + 32) if "A" <= c <= "Z" else c for c in token)


def _number(text):
    return PLAIN.fullmatch(text) or GROUPED.fullmatch(text)


def _canonical(text):
    whole, _, fraction = text.replace(",", "").partition(".")
    whole = whole.lstrip("0") or "0"
    fraction = fraction.rstrip("0")
    return whole + "." + fraction if fraction else whole


def _words(text):
    for match in WORD.finditer(_POINT.sub("0.", text)):
        yield match.group()


def _chains(part):
    start = None
    end = 0
    count = 0
    for token in _TOKEN.finditer(part):
        if start is not None and not (
            "0" <= part[end - 1] <= "9" and "0" <= part[token.start()] <= "9"
        ):
            yield part[start:end], count
            start = None
            count = 0
        if start is None:
            start = token.start()
        end = token.end()
        count += 1
    if start is not None:
        yield part[start:end], count


def _evidence(row, sources):
    numbers = set()
    parts = set()
    tokens = set()
    for key in row["cites"]:
        source = sources[key]
        numbers.update(_canonical(f["value"]) for f in source["figures"])
        for word in _words(source["title"]):
            for part in word.split("-"):
                if not part:
                    continue
                parts.add(part)
                if _DIGIT_SPAN.fullmatch(part):
                    if _number(part):
                        numbers.add(_canonical(part))
                    continue
                tokens.update(token.group() for token in _TOKEN.finditer(part))
                for chain, _ in _chains(part):
                    if _number(chain):
                        numbers.add(_canonical(chain))
    return numbers, parts, tokens, {_fold(token) for token in tokens}


def _check_number(text, numbers, path):
    if not _number(text) or _canonical(text) not in numbers:
        raise _Violation("UNSUPPORTED_FIGURE", "unsupported_number", path)


def _check_word(text, words, path):
    if _fold(text) not in words:
        raise _Violation("UNSUPPORTED_FIGURE", "unsupported_number_word", path)


def _check_statement(row, sources, identifiers, path):
    text = row["text"]
    if any(_other_decimal(c) for c in text):
        raise _Violation("UNSUPPORTED_FIGURE", "non_ascii_digit", path)
    numbers, parts, tokens, words = _evidence(row, sources)
    for word in _words(text):
        if _number(word):
            _check_number(word, numbers, path)
            continue
        if _fold(word) in _NUMBER_WORDS:
            _check_word(word, words, path)
            continue
        if word in identifiers and any(
            "A" <= c <= "Z" or "a" <= c <= "z" or c == "_" for c in word
        ):
            continue
        for part in word.split("-"):
            if not part:
                continue
            if _DIGIT_SPAN.fullmatch(part):
                _check_number(part, numbers, path)
                continue
            for chain, count in _chains(part):
                if _DIGIT_SPAN.fullmatch(chain):
                    _check_number(chain, numbers, path)
                elif count > 1:
                    if chain not in parts:
                        raise _Violation(
                            "UNSUPPORTED_FIGURE", "unsupported_token", path
                        )
                elif any("0" <= c <= "9" for c in chain):
                    if chain not in identifiers and chain not in tokens:
                        raise _Violation(
                            "UNSUPPORTED_FIGURE", "unsupported_token", path
                        )
                elif _fold(chain) in _NUMBER_WORDS:
                    _check_word(chain, words, path)


def _figures(params, rows, sources):
    identifiers = _identifiers(params)
    for _, _, row, path in rows:
        _check_statement(row, sources, identifiers, path + ".text")


def _reply(params, scaffold, terms):
    lines = [
        HEADER_QUESTION + params["customer_question"]["question_id"],
        HEADER_REQUEST_TYPE + params["request_type"],
    ]
    for key, header in (
        ("use_case", HEADER_USE_CASE),
        ("vertical", HEADER_VERTICAL),
        ("product_id", HEADER_PRODUCT),
    ):
        if key in params:
            lines.append(header + params[key])
    for section, layout in zip(
        params["draft"]["sections"], scaffold["sections"], strict=True
    ):
        lines.extend(["", layout["heading"]])
        for row in section["statements"]:
            markers = "".join(
                MARKER_SOURCE_START + key + MARKER_END for key in row["cites"]
            )
            lines.append(LINE_DASH + row["text"] + markers)
    if terms:
        lines.extend(["", LABEL_COMMERCIAL_TERMS])
        for term in terms:
            lines.append(
                LINE_DASH
                + term["wording"]
                + MARKER_TERM_START
                + term["term_id"]
                + MARKER_END
            )
    lines.extend(["", LABEL_NOTES])
    lines.extend(LINE_DASH + text for text in scaffold["required_caveats"])
    return "\n".join(lines)


def _decision(params, reference):
    if "approval" not in params:
        return "pending_operator_approval", None, False
    approval = params["approval"]
    if approval["draft_reference"] != reference:
        raise _Violation(
            "APPROVAL_MISMATCH", "reference_mismatch", "approval.draft_reference"
        )
    approved = approval["decision"] == "approve"
    return "approved" if approved else "rejected", approval["approver_ref"], approved


def _dispatch(params):
    _request(params)
    _duplicates(params)
    _links(params)
    groups = _candidate_notes(params)
    refs = _applicable(params, groups)
    notes, recommended, excluded = _products(params, groups, refs)
    result = {
        "status": "completed",
        "action": params["action"],
        "request_type": params["request_type"],
        "question_id": params["customer_question"]["question_id"],
        "applicable_references": refs,
        "recommended_products": recommended,
        "excluded_products": excluded,
        "escalation": _escalation(params),
    }
    sources = _sources(params)
    scaffold = _scaffold(params, result, notes, sources)
    if params["action"] == "scaffold":
        result["scaffold"] = scaffold
        return result
    draft = params["draft"]
    _draft_size(draft)
    rows = _structure(draft, scaffold)
    cited = _citations(rows, scaffold, sources)
    terms = _terms(params, scaffold, rows)
    _figures(params, rows, sources)
    text = _reply(params, scaffold, terms)
    reference = "RD-" + hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
    state, approver, ready = _decision(params, reference)
    result.update(
        cited_sources=cited,
        selected_terms=[
            {"term_id": t["term_id"], "product_id": t["product_id"]} for t in terms
        ],
        draft_text=text,
        draft_reference=reference,
        approval_state=state,
        approver_ref=approver,
        send_ready=ready,
    )
    return result


class RegulatedTechnicalReplyDrafterSkill(BaseSkill):
    @property
    def manifest(self):
        return MANIFEST

    def execute(self, params):
        try:
            return _dispatch(params)
        except _Violation as violation:
            return {
                "status": "error",
                "error": {"code": violation.code, "detail": violation.detail},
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
