# SPDX-License-Identifier: MIT
"""Check regulated technical reply drafter."""

import ast
import copy

import json
import re

from pathlib import Path

import jsonschema
import pytest
import yaml

from . import skill

SKILL = skill.RegulatedTechnicalReplyDrafterSkill()
BUNDLE = Path(__file__).parent
FIXTURES = Path(__file__).parent / "fixtures"
BUNDLE_FILES = {
    "__init__.py",
    "manifest.yaml",
    "skill.py",
    "instructions.md",
    "card.json",
    "schemas/request.schema.json",
    "schemas/output.schema.json",
    "test_skill.py",
    "fixtures/card_ui_samples.json",
    "fixtures/recommendation_scaffold_params.json",
    "fixtures/expected_recommendation_scaffold.json",
    "fixtures/recommendation_draft_pending_params.json",
    "fixtures/expected_recommendation_draft_pending.json",
    "fixtures/recommendation_draft_approved_params.json",
    "fixtures/expected_recommendation_draft_approved.json",
    "fixtures/explanation_scaffold_escalated_params.json",
    "fixtures/expected_explanation_scaffold_escalated.json",
    "fixtures/explanation_draft_pending_params.json",
    "fixtures/expected_explanation_draft_pending.json",
    "fixtures/scaffold_with_commission_value_params.json",
    "fixtures/expected_scaffold_with_commission_value.json",
    "fixtures/reference_reusing_note_id_params.json",
    "fixtures/expected_reference_reusing_note_id.json",
    "fixtures/compliance_with_absent_reference_params.json",
    "fixtures/expected_compliance_with_absent_reference.json",
    "fixtures/explanation_without_product_note_params.json",
    "fixtures/expected_explanation_without_product_note.json",
    "fixtures/use_case_without_reference_params.json",
    "fixtures/expected_use_case_without_reference.json",
    "fixtures/no_product_covering_references_params.json",
    "fixtures/expected_no_product_covering_references.json",
    "fixtures/statement_with_seven_cites_params.json",
    "fixtures/expected_statement_with_seven_cites.json",
    "fixtures/draft_missing_section_params.json",
    "fixtures/expected_draft_missing_section.json",
    "fixtures/cite_outside_vertical_params.json",
    "fixtures/expected_cite_outside_vertical.json",
    "fixtures/wording_of_other_product_params.json",
    "fixtures/expected_wording_of_other_product.json",
    "fixtures/statement_with_currency_sign_params.json",
    "fixtures/expected_statement_with_currency_sign.json",
    "fixtures/statement_with_full_width_digits_params.json",
    "fixtures/expected_statement_with_full_width_digits.json",
    "fixtures/number_absent_from_cited_source_params.json",
    "fixtures/expected_number_absent_from_cited_source.json",
    "fixtures/token_absent_from_cited_title_params.json",
    "fixtures/expected_token_absent_from_cited_title.json",
    "fixtures/number_word_absent_from_cited_title_params.json",
    "fixtures/expected_number_word_absent_from_cited_title.json",
    "fixtures/approval_for_other_reply_params.json",
    "fixtures/expected_approval_for_other_reply.json",
    "fixtures/unknown_cite_and_unsupported_number_params.json",
    "fixtures/expected_unknown_cite_and_unsupported_number.json",
    "fixtures/all_digit_question_id_as_number_params.json",
    "fixtures/expected_all_digit_question_id_as_number.json",
    "fixtures/number_word_as_use_case_id_params.json",
    "fixtures/expected_number_word_as_use_case_id.json",
    "fixtures/malformed_digit_span_in_cited_title_params.json",
    "fixtures/expected_malformed_digit_span_in_cited_title.json",
    "fixtures/overlong_cite_params.json",
    "fixtures/expected_overlong_cite.json",
}
EXAMPLES = [
    ("recommendation_scaffold_params.json", "expected_recommendation_scaffold.json"),
    (
        "recommendation_draft_pending_params.json",
        "expected_recommendation_draft_pending.json",
    ),
    (
        "recommendation_draft_approved_params.json",
        "expected_recommendation_draft_approved.json",
    ),
    (
        "explanation_scaffold_escalated_params.json",
        "expected_explanation_scaffold_escalated.json",
    ),
    (
        "explanation_draft_pending_params.json",
        "expected_explanation_draft_pending.json",
    ),
    (
        "scaffold_with_commission_value_params.json",
        "expected_scaffold_with_commission_value.json",
    ),
    (
        "reference_reusing_note_id_params.json",
        "expected_reference_reusing_note_id.json",
    ),
    (
        "compliance_with_absent_reference_params.json",
        "expected_compliance_with_absent_reference.json",
    ),
    (
        "explanation_without_product_note_params.json",
        "expected_explanation_without_product_note.json",
    ),
    (
        "use_case_without_reference_params.json",
        "expected_use_case_without_reference.json",
    ),
    (
        "no_product_covering_references_params.json",
        "expected_no_product_covering_references.json",
    ),
    (
        "statement_with_seven_cites_params.json",
        "expected_statement_with_seven_cites.json",
    ),
    ("draft_missing_section_params.json", "expected_draft_missing_section.json"),
    ("cite_outside_vertical_params.json", "expected_cite_outside_vertical.json"),
    ("wording_of_other_product_params.json", "expected_wording_of_other_product.json"),
    (
        "statement_with_currency_sign_params.json",
        "expected_statement_with_currency_sign.json",
    ),
    (
        "statement_with_full_width_digits_params.json",
        "expected_statement_with_full_width_digits.json",
    ),
    (
        "number_absent_from_cited_source_params.json",
        "expected_number_absent_from_cited_source.json",
    ),
    (
        "token_absent_from_cited_title_params.json",
        "expected_token_absent_from_cited_title.json",
    ),
    (
        "number_word_absent_from_cited_title_params.json",
        "expected_number_word_absent_from_cited_title.json",
    ),
    ("approval_for_other_reply_params.json", "expected_approval_for_other_reply.json"),
    (
        "unknown_cite_and_unsupported_number_params.json",
        "expected_unknown_cite_and_unsupported_number.json",
    ),
    (
        "all_digit_question_id_as_number_params.json",
        "expected_all_digit_question_id_as_number.json",
    ),
    (
        "number_word_as_use_case_id_params.json",
        "expected_number_word_as_use_case_id.json",
    ),
    (
        "malformed_digit_span_in_cited_title_params.json",
        "expected_malformed_digit_span_in_cited_title.json",
    ),
    ("overlong_cite_params.json", "expected_overlong_cite.json"),
]
VALID = 5
ISSUER = {
    "name": "Masa",
    "email": "masa88keith@gmail.com",
    "github": "mrmasa88",
    "org": "AO",
}
ECONOMIC_EFFECT = {
    "claim": (
        "Performs the task in deterministic code instead of LLM generation, reducing LLM token "
        "consumption."
    ),
    "baseline_task": "The same task performed by an LLM agent without this skill (prompt-only).",
    "metric": "LLM tokens (input + output) per task run.",
    "method": (
        "Run the skill's reference fixtures through (a) the baseline agent and (b) the same "
        "agent calling the skill; publish the median tokens per run for both and the reduction."
    ),
}
PINS = [
    (
        "",
        (
            "Build the scaffold of a technical reply to a customer question from declared supplier "
            "notes, regulatory references and authorized commercial wording, check the statements that "
            "the caller's agent writes into it, and assemble the reply for the operator's approval."
        ),
    ),
    (
        "",
        (
            "The skill takes a request type, a customer question with its declared depth, declared use "
            "case, vertical or product identifiers, an operator profile, supplier notes, regulatory "
            "references and authorized commercial wording. With `scaffold` it selects the applicable "
            "references and, with `product_recommendation`, the recommended and excluded products, then "
            "the sources each section may cite and the admitted wording, flags escalation when the "
            "question is deeper than the operator's level, and returns the scaffold that the caller's "
            "agent fills. With `check_draft` it checks the caller's draft against that scaffold, "
            "assembles the reply text by a fixed template, computes the reply's reference and reports "
            "whether the operator approved that exact text."
        ),
    ),
    (
        "",
        (
            "The skill is deterministic and makes no model call. It writes no statement of the reply "
            "and sends nothing: the caller's agent writes every statement, and the caller sends the "
            "reply once the operator has approved it."
        ),
    ),
    (
        "1. ",
        (
            "The caller's agent writes every factual statement of the reply; the skill checks each "
            "statement before it assembles the reply from the checked statements, the selected "
            "authorized wording and the required caveats by a fixed template."
        ),
    ),
    (
        "2. ",
        (
            "A recognized number in a statement passes only when its value equals a figure value or a "
            "number in a title of a source cited for that statement."
        ),
    ),
    (
        "3. ",
        (
            "Authorized commercial wording reaches the reply word for word and only for an admitted "
            "product, and a statement that holds one of the nine listed currency signs fails."
        ),
    ),
    (
        "4. ",
        (
            "The reply is marked ready to send only when the operator's recorded approval names the "
            "reference of this exact reply text and approves it; the skill sends nothing."
        ),
    ),
    (
        "- `scaffold`: ",
        (
            "select the references, products, notes and admitted wording by the declared identifiers, "
            "compare the question's depth with the operator's level, and return the scaffold that the "
            "caller's agent fills."
        ),
    ),
    (
        "- `check_draft`: ",
        (
            "repeat the same selection, check the caller's draft against the scaffold, assemble the "
            "reply text, compute its reference and report its approval state."
        ),
    ),
    (
        "",
        (
            "Do not call it to write the statements of a reply, to judge whether a figure is correct or "
            "a statement says what its source says, to set prices or terms, or to send a reply: those "
            "steps stay with the caller's agent and the operator."
        ),
    ),
    (
        "- ",
        (
            "Writes each statement of the draft with the sources it cites "
            "(`draft.sections[].statements[]`)."
        ),
    ),
    (
        "- ",
        (
            "Turns the customer's described application into declared identifiers (`use_case`, "
            "`vertical`, `product_id`) and the question's depth into a value of the depth scale "
            "(`customer_question.depth`)."
        ),
    ),
    (
        "- ",
        (
            "Gathers the supplier notes, regulatory references and authorized commercial wording into "
            "the request."
        ),
    ),
    ("- ", "Chooses which admitted wording the reply carries (`draft.term_ids`)."),
    (
        "- ",
        (
            "Has the operator review `draft_text`, records the operator's decision as `approval`, and "
            "sends the reply when `send_ready` is true."
        ),
    ),
    (
        "- ",
        (
            "Contacts the specialist named by `escalation.specialist_ref` when `escalation.required` is "
            "true."
        ),
    ),
    (
        "",
        (
            "The request is one JSON object; an unknown key is refused at every level. Every scalar is "
            "a JSON string; a number, a boolean or null in any field has the wrong type. The forms of "
            "an identifier, a figure value and a draft reference are matched against the whole string "
            "in ASCII, so a trailing line feed fails."
        ),
    ),
    ("- `action`: ", "Required; `scaffold` or `check_draft`."),
    (
        "- `request_type`: ",
        "Required; `product_recommendation` or `efficiency_explanation`.",
    ),
    (
        "- `customer_question`: ",
        (
            "Required; an object with exactly the keys `question_id` (an identifier), `text` (a "
            "question text: checked, not read for meaning and not returned) and `depth` (a depth: the "
            "technical depth the question asks for)."
        ),
    ),
    (
        "- `use_case`: ",
        (
            "Required with `product_recommendation` and optional with `efficiency_explanation`; an "
            "identifier of the declared use case."
        ),
    ),
    ("- `vertical`: ", "Optional; an identifier of the declared vertical."),
    (
        "- `product_id`: ",
        (
            "Required with `efficiency_explanation` and refused with `product_recommendation`; an "
            "identifier of the product to explain."
        ),
    ),
    (
        "- `operator_profile`: ",
        (
            "Required; an object with the keys `operator_id` (an identifier), `max_depth` (a depth: the "
            "operator's configured level) and, optionally, `specialist_ref` (an identifier of the "
            "specialist to involve on escalation), and no other key."
        ),
    ),
    (
        "- `product_notes`: ",
        (
            "Required; a list of 1 to 50 supplier notes, each with exactly the keys `note_id` (an "
            "identifier, unique among the notes and the references together), `product_id` (an "
            "identifier; several notes may describe one product), `title` (a title), `use_cases` (a "
            "list of 1 to 20 identifiers, unique within the list), `complies_with` (a list of 0 to 20 "
            "identifiers, unique within the list: the references with which the note declares "
            "compliance) and `figures` (a list of 0 to 20 figures)."
        ),
    ),
    (
        "- `compliance_references`: ",
        (
            "Required; a list of 0 to 50 regulatory references, each with exactly the keys "
            "`reference_id` (an identifier, unique among the notes and the references together), "
            "`title` (a title), `use_cases` (a list of 1 to 20 identifiers, unique within the list), "
            "`verticals` (a list of 0 to 20 identifiers, unique within the list; an empty list means "
            "the reference applies in every vertical) and `figures` (a list of 0 to 20 figures)."
        ),
    ),
    (
        "- `authorized_terms`: ",
        (
            "Required; a list of 0 to 50 items of authorized commercial wording, each with exactly the "
            "keys `term_id` (an identifier, unique among the terms), `product_id` (an identifier of the "
            "product of at least one note) and `wording` (a wording)."
        ),
    ),
    (
        "- `draft`: ",
        (
            "Required with `check_draft` and refused with `scaffold`; the caller's draft, an object as "
            "stated under The draft."
        ),
    ),
    (
        "- `approval`: ",
        (
            "Optional with `check_draft` and refused with `scaffold`; an object with exactly the keys "
            "`draft_reference` (a draft reference), `decision` (`approve` or `reject`) and "
            "`approver_ref` (an identifier)."
        ),
    ),
    (
        "- ",
        (
            "An identifier is 1 to 64 characters: groups of ASCII letters, digits and `_`, joined by "
            "single hyphens."
        ),
    ),
    (
        "- ",
        (
            "A figure value is an integer part, `0` or one to twelve digits with no leading zero, "
            "optionally followed by a point and one to six digits."
        ),
    ),
    (
        "- ",
        (
            "A unit is one of `W`, `kW`, `kWh`, `kWh_per_year`, `dB`, `index`, `percent`, `kg`, "
            "`kg_co2e`, `kg_co2e_per_year`, `m3_per_h`, `bar`, `degC`, `years` and `count`; the list "
            "holds no currency."
        ),
    ),
    (
        "- ",
        (
            "A figure is an object with exactly the keys `figure_id` (an identifier, unique within its "
            "source), `value` (a figure value) and `unit` (a unit)."
        ),
    ),
    (
        "- ",
        "A depth is `basic`, `intermediate`, `advanced` or `expert`, ranked 1 to 4 in that order.",
    ),
    (
        "- ",
        (
            "A question text is 1 to 2000 code points, not made only of U+0020 spaces and line "
            "feeds, with no control character other than line feed (U+0000 to U+0009, U+000B to "
            "U+001F and U+007F to U+009F are refused) and no unpaired surrogate."
        ),
    ),
    (
        "- ",
        (
            "A title is 1 to 200 code points, not made only of U+0020 spaces, with no control "
            "character (U+0000 to U+001F and U+007F to U+009F, line feed included), no unpaired "
            "surrogate, no `[` or `]`, and no decimal digit other than `0` to `9`: no character "
            "other than `0` to `9` for which Python's `str.isdecimal()` is true, by the Unicode "
            "database of the Python version that runs the skill."
        ),
    ),
    ("- ", "A wording has the form of a title, with 1 to 500 code points."),
    ("- ", "A draft reference is `RD-` followed by 16 lowercase hexadecimal digits."),
    (
        "- `sections`: ",
        (
            "Required; one object per scaffold section, in the scaffold's order, each with exactly the "
            "keys `section_id` (1 to 64 code points: the section's identifier in the scaffold) and "
            "`statements` (a list of statements, from the section's `min_statements` to its "
            "`max_statements`)."
        ),
    ),
    (
        "- `term_ids`: ",
        (
            "Optional; a list of 0 to 6 strings, each 1 to 64 code points, unique within the list: the "
            "admitted terms the reply carries; absent means an empty list."
        ),
    ),
    (
        "- ",
        (
            "A statement is an object with exactly the keys `text` (1 to 300 code points, not "
            "made only of U+0020 spaces, with no control character (U+0000 to U+001F and U+007F "
            "to U+009F, line feed included), no unpaired surrogate and no `[` or `]`; a decimal "
            "digit other than `0` to `9` is left to the figure rule) and `cites` (a list of 1 to "
            "6 strings, each 1 to 64 code points, unique within the list: the sources the "
            "statement relies on)."
        ),
    ),
    (
        "- ",
        (
            "A draft holds at most 3 sections, 6 statements in a section, 6 cites in a statement, 300 "
            "code points in a statement text and 6 term identifiers, and at most 64 code points in a "
            "section identifier, a cite and a term identifier: at most 18 statements and 5,400 code "
            "points of statement text. A larger draft fails with `DRAFT_TOO_LARGE` before any other "
            "check of the draft."
        ),
    ),
    (
        "- ",
        (
            "A reference is in scope when `use_case` is absent or is in the reference's `use_cases`, "
            "and the reference's `verticals` is empty or holds `vertical`. Without `vertical`, a "
            "reference with a non-empty `verticals` list is out of scope."
        ),
    ),
    (
        "- ",
        (
            "With `product_recommendation`, the applicable references are the references in scope. A "
            "product's fitting notes are its notes whose `use_cases` hold `use_case`; a candidate "
            "product has at least one fitting note, and its declared compliance is the union of the "
            "`complies_with` lists of its fitting notes."
        ),
    ),
    (
        "- ",
        (
            "A candidate product is recommended when its declared compliance holds every applicable "
            "reference; any other candidate is excluded, with the applicable references it lacks. The "
            "selected notes are the fitting notes of the recommended products, by product, then by note "
            "identifier."
        ),
    ),
    (
        "- ",
        (
            "With `efficiency_explanation`, the product's notes are the notes whose `product_id` is "
            "`product_id`, and the applicable references are the references in scope with which at "
            "least one of the product's notes declares compliance; there may be none. No product is "
            "recommended or excluded."
        ),
    ),
    (
        "- ",
        (
            "Identifiers are ordered by ascending code points; the applicable references, the products "
            "and the notes of each product are listed in this order."
        ),
    ),
    (
        "- ",
        (
            "The question is escalated when the rank of `customer_question.depth` is greater than the "
            "rank of `operator_profile.max_depth`; a question at the operator's level is not escalated."
        ),
    ),
    (
        "- ",
        (
            "The admitted products are the recommended products, with `product_recommendation`, or "
            "`product_id`, with `efficiency_explanation`. The admitted terms are the authorized terms "
            "of the admitted products, in input order."
        ),
    ),
    (
        "- ",
        (
            "With `product_recommendation`, the sections are `answer` (heading `Answer`, 1 to 3 "
            "statements, citing the selected notes, then the applicable references), `product_facts` "
            "(heading `Recommended products`, 1 to 6 statements, citing the selected notes) and "
            "`regulatory_basis` (heading `Regulatory basis`, 1 to 6 statements, citing the applicable "
            "references)."
        ),
    ),
    (
        "- ",
        (
            "With `efficiency_explanation`, the sections are `answer` (heading `Answer`, 1 to 3 "
            "statements), `energy_performance` (heading `Energy performance`, 1 to 6 statements) and "
            "`environmental_footprint` (heading `Environmental footprint`, 1 to 6 statements), each "
            "citing the product's notes, then the applicable references."
        ),
    ),
    (
        "- ",
        (
            "A statement may cite only the sources its section allows, as listed in the scaffold's "
            "`allowed_sources`."
        ),
    ),
    (
        "- ",
        (
            "A statement text is the one factual slot of the reply, and statement texts are the only "
            "texts the figure rule checks; it reads the cited titles to give what a statement may match."
        ),
    ),
    (
        "- ",
        (
            "The header lines, the section headings, the labels `Commercial terms` and `Notes`, the "
            "`[src:...]` and `[term:...]` markers and `fit_summary` hold identifiers of the request and "
            "fixed words; a term line holds an authorized wording, and a caveat line a fixed caveat. "
            "None of them is read under the figure rule."
        ),
    ),
    (
        "- ",
        (
            "A term line carries the wording of an admitted term that the draft selects, copied word "
            "for word as authorized for an admitted product."
        ),
    ),
    (
        "",
        (
            "The reply carries these fixed caveats, in this order, each when its condition holds, and "
            "the scaffold lists the same texts as `required_caveats`:"
        ),
    ),
    (
        "1. ",
        (
            "Each recognized number in a statement matches a figure value or a number in a title from a "
            "source cited for that statement. Recognized number words match words in those titles. "
            "Under the figure rule, mixed tokens containing digits may match a cited title or an "
            "eligible identifier supplied in the request. The operator reviews attribution, accuracy, "
            "units and meaning before sending."
        ),
    ),
    (
        "2. ",
        "This recommendation covers the stated use case and the regulations cited in this reply.",
    ),
    ("3. ", "A specialist will follow up on the technical depth of this question."),
    (
        "",
        (
            "The first caveat is in every scaffold and every reply; the second with "
            "`product_recommendation`; the third when the question is escalated."
        ),
    ),
    (
        "- ",
        (
            "`fit_summary` is `The supplier notes of {product_id} declare compliance with every "
            "reference that applies to use case {use_case}: {references}.`, where `{references}` is the "
            "applicable references joined by `, `."
        ),
    ),
    (
        "- ",
        (
            "`draft_text` is these lines, joined by a line feed with none at the end: `Question "
            "{question_id}`; `Request type: {request_type}`; `Use case: {use_case}` when `use_case` is "
            "supplied; `Vertical: {vertical}` when `vertical` is supplied; `Product: {product_id}` with "
            "`efficiency_explanation`; for each section, in scaffold order, an empty line, the "
            "section's heading and one line per statement, in order, `- {text}` followed, for each "
            "entry of its `cites` in order, by ` [src:{source_id}]`; when `draft.term_ids` is not "
            "empty, an empty line, `Commercial terms` and one line per term identifier, in draft order, "
            "`- {wording} [term:{term_id}]`; and an empty line, `Notes` and one line per required "
            "caveat, in order, `- {caveat}`."
        ),
    ),
    (
        "- ",
        (
            "Each statement text is read against the sources its `cites` names, taken together: the "
            "titles of those sources, the values of their figures, and the identifiers of the request. "
            "The sources are not told apart figure by figure."
        ),
    ),
    (
        "- ",
        (
            "The admitted identifiers are `question_id`, `operator_id`, `specialist_ref`, `use_case`, "
            "`vertical` and `product_id`, and every `note_id`, `product_id`, `reference_id`, `term_id`, "
            "`figure_id`, `use_cases` entry, `verticals` entry and `complies_with` entry of the lists."
        ),
    ),
    (
        "- ",
        (
            "Numbers pass by value, against the figure values and the numbers of the cited titles; "
            "number words pass against the words of the cited titles; a word that is neither a "
            "recognized number nor a listed number word, holds an ASCII letter or `_` and equals an "
            "admitted identifier passes whole; mixed tokens and other chains of tokens pass against the "
            "cited titles, and a mixed token of a chain of one also against an admitted identifier, so "
            "it may pass on a request identifier alone."
        ),
    ),
    (
        "- ",
        (
            "A text is read in three steps, and the first figure that does not pass fails the request "
            "with `UNSUPPORTED_FIGURE`."
        ),
    ),
    (
        "- ",
        (
            "Step 1: a character other than `0` to `9` for which Python's `str.isdecimal()` is true, by "
            "the Unicode database of the Python version that runs the skill, fails with "
            "`non_ascii_digit`."
        ),
    ),
    (
        "- ",
        (
            "Step 2: the text is read left to right in words. First, each `.` that directly precedes a "
            "digit and directly follows no character of `[A-Za-z0-9_]` is read as `0.`, so `.5` is the "
            "number 0.5. A word is a maximal match of `[A-Za-z0-9_]+([-.,]+[A-Za-z0-9_]+)*`, so a word "
            "ends with a letter, a digit or `_`, and a mark after it, such as a closing `.` or `,`, is "
            "not part of it."
        ),
    ),
    (
        "- ",
        (
            "Step 2, numbers: a word that matches `[0-9]{1,3}(,[0-9]{3})+(\\.[0-9]+)?` or "
            "`[0-9]+(\\.[0-9]+)?` is a recognized number. It passes only when its value equals a "
            "figure value of a cited source or the value of a number in a cited title, and "
            "otherwise fails with `unsupported_number`. An identifier never supports a word that "
            "is a recognized number."
        ),
    ),
    (
        "- ",
        (
            "Step 2, number words: a word that is a listed number word, compared with ASCII case "
            "folding, passes only when the same word is a token of a cited title, and otherwise "
            "fails with `unsupported_number_word`. An identifier never supports a word that is a "
            "listed number word."
        ),
    ),
    (
        "- ",
        (
            "Step 2, identifiers: only then does a word equal to an admitted identifier pass, and "
            "only when the word holds at least one ASCII letter or `_`. Such a word passes whole "
            "and is not read by step 3, so what step 3 would read in it as a recognized number or "
            "a listed number word, such as `36` in `FY2027-36` or `five` in `twenty-five`, is not "
            "checked against the cited sources. Any other word, such as one made only of digits, "
            "hyphens, commas and points, is read by step 3."
        ),
    ),
    (
        "- ",
        (
            "Step 3: the word is split at `-` into parts, read in order; an empty part is skipped. A "
            "part made only of digits, commas and points is read whole: when it matches a number "
            "pattern of step 2, it is a recognized number and passes by value only; otherwise it fails "
            "with `unsupported_number`, even when a cited title holds it."
        ),
    ),
    (
        "- ",
        (
            "Step 3, tokens: any other part is split at each run of `.` and `,` into tokens, read in "
            "order; an empty token is skipped. Two neighbouring tokens are linked when the first ends "
            "with a digit and the second begins with one; a maximal sequence of linked tokens, with the "
            "runs of `.` and `,` between them, is a chain, and a token linked to no other is a chain of "
            "one."
        ),
    ),
    (
        "- ",
        (
            "Step 3, chains: a chain whose tokens are all digits is read whole as a part made only of "
            "digits, commas and points, under the same rule. Any other chain of two or more tokens "
            "passes when it equals a part of a cited title, and otherwise fails with `unsupported_token`."
        ),
    ),
    (
        "- ",
        (
            "So `5,0000`, `1,0000`, `6.0.0` and `12.50.00` are not read as smaller numbers, also after "
            "a letter, as in `approx.5,0000`, `v6.0.0` or `FY2027,000`, or with a doubled separator, as "
            "in `5,,000`; `No.1,500` holds the number 1,500, `Q1,Q2` holds the tokens `Q1` and `Q2`, "
            "and `1,500-2,000` holds the numbers 1,500 and 2,000."
        ),
    ),
    (
        "- ",
        (
            "Step 3, mixed tokens: a token of a chain of one that holds a digit and an ASCII letter or "
            "`_`, such as `5M`, `3x`, `Q4`, `FY2027`, `48200units` or `8e3`, passes when it equals an "
            "admitted identifier or a token of a cited title, and otherwise fails with "
            "`unsupported_token`."
        ),
    ),
    (
        "- ",
        (
            "Step 3, number words: a token that is a listed number word passes when the same word is a "
            "token of a cited title, both compared with ASCII case folding, and otherwise fails with "
            "`unsupported_number_word`. Other tokens hold no figure."
        ),
    ),
    (
        "- ",
        (
            "A numeric compound such as `2027-01` holds no letter or `_`, so it is read by step 3: each "
            "of its number parts, here `2027` and `01`, is a recognized number that must pass by value, "
            "and a request identifier equal to `2027-01` does not admit it."
        ),
    ),
    (
        "- ",
        (
            "The listed number words are `two`, `three`, `four`, `five`, `six`, `seven`, `eight`, "
            "`nine`, `ten`, `eleven`, `twelve`, `thirteen`, `fourteen`, `fifteen`, `sixteen`, "
            "`seventeen`, `eighteen`, `nineteen`, `twenty`, `thirty`, `forty`, `fifty`, `sixty`, "
            "`seventy`, `eighty`, `ninety`, `hundred`, `thousand`, `million`, `billion`, `trillion`, "
            "`double`, `twice`, `triple`, `doubled`, `tripled` and `halved`, matched as whole tokens "
            "with ASCII case folding."
        ),
    ),
    (
        "- ",
        (
            "The cited titles are read by steps 2 and 3 to give their numbers, parts and tokens. Two "
            "numbers have equal values when their canonical forms are equal: commas removed, leading "
            "zeros of the integer part dropped (one `0` kept), trailing zeros of the fraction dropped, "
            "and a point with no digit after it dropped, so `1,500`, `1500` and `1500.00` are equal, "
            "and so are `0.20` and `0.2`. A figure value is compared by its canonical form, and a sign "
            "is not part of a number."
        ),
    ),
    (
        "- ",
        (
            "Superscript and circled digits, fraction forms, Roman numerals and CJK numerals fall "
            "outside the figure rule."
        ),
    ),
    ("- ", "The sections are read in order, and the statements of a section in order."),
    (
        "- ",
        (
            "A statement text that holds any of these nine signs fails with `UNAUTHORIZED_TERM` and the "
            "reason `currency_sign`: `$` (U+0024), the cent sign (U+00A2), the pound sign (U+00A3), the "
            "currency sign (U+00A4), the yen sign (U+00A5), the won sign (U+20A9), the euro sign "
            "(U+20AC), the Indian rupee sign (U+20B9) and the ruble sign (U+20BD). The check covers "
            "these nine signs and no other."
        ),
    ),
    (
        "- ",
        (
            "Without `approval`, `approval_state` is `pending_operator_approval`, `approver_ref` is "
            "null and `send_ready` is false."
        ),
    ),
    (
        "- ",
        (
            "With an approval whose `draft_reference` equals the computed `draft_reference`, `decision` "
            "`approve` gives `approval_state` `approved`, the approval's `approver_ref` and "
            "`send_ready` true, and `decision` `reject` gives `approval_state` `rejected`, the "
            "approval's `approver_ref` and `send_ready` false."
        ),
    ),
    (
        "- ",
        (
            "An approval whose `draft_reference` differs from the computed one fails with "
            "`APPROVAL_MISMATCH`, whatever its decision."
        ),
    ),
    (
        "- ",
        (
            "`send_ready` true tells the caller that the operator approved this exact reply text; the "
            "skill sends nothing."
        ),
    ),
    (
        "",
        (
            "A completed result holds these fields, in this order; a `scaffold` result holds the first "
            "nine, and a `check_draft` result the first eight and the last seven:"
        ),
    ),
    ("- `status`: ", "`completed`; an error envelope has `error` instead."),
    ("- `action`: ", "the request's `action`."),
    ("- `request_type`: ", "the request's `request_type`."),
    ("- `question_id`: ", "`customer_question.question_id`."),
    ("- `applicable_references`: ", "the applicable references, in identifier order."),
    (
        "- `recommended_products`: ",
        (
            "with `product_recommendation`, one object per recommended product, in product order, with "
            "`product_id`, `note_ids` (its fitting notes, in identifier order), `regulatory_basis` (the "
            "applicable references) and `fit_summary` (as under Templates); with "
            "`efficiency_explanation`, an empty list."
        ),
    ),
    (
        "- `excluded_products`: ",
        (
            "with `product_recommendation`, one object per excluded candidate, in product order, with "
            "`product_id` and `missing_references` (the applicable references it lacks, in identifier "
            "order); with `efficiency_explanation`, an empty list."
        ),
    ),
    (
        "- `escalation`: ",
        (
            "an object with `required` (true when the question is escalated, otherwise false), `reason` "
            "(`question_depth_above_operator_level` when required, otherwise null), `question_depth` "
            "(`customer_question.depth`), `operator_max_depth` (`operator_profile.max_depth`) and "
            "`specialist_ref` (the profile's value, or null when it is absent)."
        ),
    ),
    (
        "- `scaffold`: ",
        (
            "with `scaffold` only; an object with `sections` (one object per section of the request "
            "type, in order, with `section_id`, `heading`, `min_statements`, `max_statements` and "
            "`allowed_sources`), `caps` (`statement_text` 300, `cites_per_statement` 6, `term_ids` 6 "
            "and `identifier_length` 64), `sources` (the allowed sources of the `answer` section, in "
            "its order, each with `source_id`, `source_type` (`supplier_note` or "
            "`regulatory_reference`), `product_id` (null for a reference), `title` and `figures` as "
            "supplied), `term_options` (the admitted terms, with `term_id`, `product_id` and `wording`) "
            "and `required_caveats` (the caveat texts that apply, in order)."
        ),
    ),
    (
        "- `cited_sources`: ",
        (
            "with `check_draft` only; one object per source the draft cites, in order of first citation "
            "(sections, statements and cites in order), with `source_id`, `source_type`, `title` and "
            "`supports` (the locators of the statements that cite it, in reading order; a locator is "
            "the section identifier, `/` and the statement's position in its section, from 1)."
        ),
    ),
    (
        "- `selected_terms`: ",
        (
            "with `check_draft` only; one object per `draft.term_ids` entry, in draft order, with "
            "`term_id` and `product_id`."
        ),
    ),
    (
        "- `draft_text`: ",
        "with `check_draft` only; the reply text, as under Templates.",
    ),
    (
        "- `draft_reference`: ",
        (
            "with `check_draft` only; `RD-` followed by the first 16 characters of the lowercase "
            "hexadecimal SHA-256 digest of `draft_text`, encoded as UTF-8."
        ),
    ),
    (
        "- `approval_state`: ",
        (
            "with `check_draft` only; `pending_operator_approval` without `approval`, otherwise "
            "`approved` or `rejected` by the approval's `decision`, as under The approval."
        ),
    ),
    (
        "- `approver_ref`: ",
        "with `check_draft` only; the approval's `approver_ref`, or null without `approval`.",
    ),
    (
        "- `send_ready`: ",
        "with `check_draft` only; true when the approval's `decision` is `approve`, otherwise false.",
    ),
    (
        "",
        (
            "An error envelope with a code from the error registry means the request did not meet the "
            "contract: correct the input rather than retry it unchanged. The fault code "
            "`INTERNAL_ERROR` is not a contract violation; its `detail` holds only `reason` and "
            "`exception`."
        ),
    ),
    (
        "- ",
        (
            'An error returns `{"status": "error", "error": {"code": ..., "detail": ...}}` with'
            " no scaffold, no reply text and no reference."
        ),
    ),
    (
        "- ",
        (
            "For a code of the error registry, `detail` holds `reason`, a fixed lowercase token, and "
            "`path`, the path of the failing value, when the failure has a location; a detail holds no "
            "value of the request."
        ),
    ),
    (
        "- ",
        (
            "`path` is built from key names and array indexes, for example "
            "`draft.sections[1].statements[0].text`. For an unknown key, `path` is the path of that "
            "key, so it holds the key's name."
        ),
    ),
    (
        "- ",
        (
            "For `INTERNAL_ERROR`, an unexpected fault, `reason` is `internal_error` and `exception` "
            "the class name of the exception."
        ),
    ),
    (
        "",
        (
            "The checks run in this order; the first failing check gives the code, and no later check "
            "runs:"
        ),
    ),
    (
        "1. ",
        (
            "`INVALID_REQUEST`, outside the content of `draft`: the request is not an object; `action` "
            "is absent, not a string or not `scaffold` or `check_draft`; a key is unknown, or a "
            "required key is missing; a value has the wrong JSON type; a count or a length is outside "
            "its bounds; a value does not match its form; `use_case` is absent with "
            "`product_recommendation`, or `product_id` with `efficiency_explanation`; `product_id` is "
            "present with `product_recommendation`, or `draft` or `approval` with `scaffold`; `draft` "
            "is absent or not an object with `check_draft`. Its reasons are `parameters_not_object`, "
            "`unknown_action`, `unknown_key`, `missing_field`, `invalid_type`, `out_of_range`, "
            "`invalid_value` and `field_not_allowed`."
        ),
    ),
    (
        "2. ",
        (
            "`DUPLICATE_IDENTIFIER` (`duplicate_id`): an identifier occurs twice among the note and "
            "reference identifiers together, the later one being reported; then a `term_id` twice; then "
            "a `figure_id` twice within one source; then an entry twice in a `use_cases`, `verticals` "
            "or `complies_with` list, checked in that order."
        ),
    ),
    (
        "3. ",
        (
            "`UNKNOWN_IDENTIFIER`: a `complies_with` entry names no reference (`unknown_reference`); "
            "then an authorized term's `product_id` is the product of no note (`unknown_product`)."
        ),
    ),
    (
        "4. ",
        (
            "`NOTE_MISSING`: with `product_recommendation`, no note lists `use_case` "
            "(`no_note_for_use_case`); with `efficiency_explanation`, no note has `product_id` "
            "(`no_note_for_product`)."
        ),
    ),
    (
        "5. ",
        (
            "`REFERENCE_MISSING` (`no_applicable_reference`): with `product_recommendation`, no "
            "reference applies."
        ),
    ),
    (
        "6. ",
        (
            "`NO_COMPLIANT_PRODUCT` (`no_compliant_product`): with `product_recommendation`, no "
            "candidate product declares compliance with every applicable reference."
        ),
    ),
    (
        "7. ",
        (
            "`DRAFT_TOO_LARGE`, with `check_draft`: more than 3 sections (`too_many_sections`); then a "
            "statements list of more than 6 (`too_many_statements`); then a cites list of more than 6 "
            "(`too_many_cites`); then a statement text of more than 300 code points (`text_too_long`); "
            "then more than 6 term identifiers (`too_many_terms`); then a `section_id` of more than 64 "
            "code points (`section_id_too_long`); then a cite of more than 64 code points "
            "(`cite_too_long`); then a term identifier of more than 64 code points "
            "(`term_id_too_long`). Each of the last three is taken in reading order and reported with "
            "the path of the string. A bound is measured only where the value has the measured type, "
            "and a value of another type is left to `DRAFT_STRUCTURE_MISMATCH`."
        ),
    ),
    (
        "8. ",
        (
            "`DRAFT_STRUCTURE_MISMATCH`, with `check_draft`: a draft key, type or shape outside The "
            "draft and not named by a later reason of this check, an empty `section_id`, cite or term "
            "identifier included (`invalid_shape`); then a cites list with no entry (`no_citation`); "
            "then section identifiers not equal, in order, to the scaffold's (`section_mismatch`); then "
            "a section's statement count outside its range (`statement_count`); then a statement text "
            "breaking its rule (`invalid_text`); then an entry twice in a cites list, then in "
            "`term_ids` (`duplicate_id`)."
        ),
    ),
    (
        "9. ",
        (
            "`CITATION_NOT_ALLOWED`, with `check_draft`: a cite names no note or reference "
            "(`unknown_source`), or names a source that the statement's section does not allow "
            "(`source_not_allowed`), checked per cite, statements in reading order."
        ),
    ),
    (
        "10. ",
        (
            "`UNAUTHORIZED_TERM`, with `check_draft`: a `term_ids` entry names no authorized term "
            "(`unknown_term`) or a term whose product is not an admitted product (`term_not_admitted`), "
            "each entry in order; then a statement text holds a currency sign (`currency_sign`), "
            "statements in reading order."
        ),
    ),
    (
        "11. ",
        (
            "`UNSUPPORTED_FIGURE`, with `check_draft`: a statement text holds a figure that the figure "
            "rule does not pass (`non_ascii_digit`, `unsupported_number`, `unsupported_token` or "
            "`unsupported_number_word`), statements in reading order."
        ),
    ),
    (
        "12. ",
        (
            "`APPROVAL_MISMATCH` (`reference_mismatch`): `approval.draft_reference` differs from the "
            "computed `draft_reference`."
        ),
    ),
    (
        "",
        (
            "Within a check, unless the check states its own order, fields are taken in the order "
            "of the Request section and of The draft, array entries by index, and the keys of an "
            "entry in their listed order. Within a check, an unknown key of an object is reported "
            "before that object's listed keys are checked."
        ),
    ),
    (
        "- ",
        (
            "One request per call; the skill keeps nothing between calls, and `check_draft` repeats the "
            "selection from the same request fields, with no earlier `scaffold` call needed."
        ),
    ),
    (
        "- ",
        (
            "The figure rule checks where a figure may come from, not whether it is right: it makes no "
            "separate attribution of each number to one source, and it does not check that a figure is "
            "correct, in its unit or in its meaning."
        ),
    ),
    (
        "- ",
        (
            "The operator reviews attribution, accuracy, units, semantic support and commercial "
            "meaning, and decides whether to send the reply."
        ),
    ),
    (
        "- ",
        (
            "The declared identifiers, depth and compliance are taken as supplied, and the question "
            "text is not read for meaning: the skill confirms none of them elsewhere."
        ),
    ),
    (
        "- ",
        (
            "The skill reads no environment variable and no file and calls no service; each input is "
            "passed to `execute()`."
        ),
    ),
    (
        "- `skill.py`: ",
        (
            "the checks, the selection, the scaffold, the figure rule, the templates, the reply "
            "reference and the result, in Python with the standard library and the registry's skill "
            "base class."
        ),
    ),
    (
        "- `instructions.md`: ",
        (
            "the request, value forms, rules, result and errors stated here, which an agent reads to "
            "call the skill."
        ),
    ),
    (
        "- `schemas/`: ",
        (
            "JSON Schemas of the request and the result, for reference; the skill applies the rules of "
            "`instructions.md` in its own code."
        ),
    ),
    (
        "- `fixtures/`: ",
        (
            "synthetic request and expected-result pairs, and `card_ui_samples.json`, the result of one "
            "of them."
        ),
    ),
    (
        "- `manifest.yaml`: ",
        (
            "the registry entry; its parameter schema is flat, with `action` the one required key, and "
            "the skill checks the other rules of `instructions.md` itself."
        ),
    ),
    (
        "- `test_skill.py`: ",
        "the bundle's tests. The repository's guards also run over the bundle as pre-merge checks.",
    ),
]
COPIES = [
    ("manifest.yaml", "description", 0, "sentence"),
    ("card.json", "/description", 0, "equal"),
    ("skill.py", "module_docstring", 0, "equal"),
    ("manifest.yaml", "description", 1, "sentence"),
    ("manifest.yaml", "description", 2, "sentence"),
    ("manifest.yaml", "constitution[0]", 3, "numbered"),
    ("manifest.yaml", "constitution[1]", 4, "numbered"),
    ("manifest.yaml", "constitution[2]", 5, "numbered"),
    ("manifest.yaml", "constitution[3]", 6, "numbered"),
    ("manifest.yaml", "parameters.action.description", 17, "equal"),
    ("skill.py", "PARAMETERS.action.description", 17, "equal"),
    ("manifest.yaml", "parameters.request_type.description", 18, "equal"),
    ("skill.py", "PARAMETERS.request_type.description", 18, "equal"),
    ("manifest.yaml", "parameters.customer_question.description", 19, "equal"),
    ("skill.py", "PARAMETERS.customer_question.description", 19, "equal"),
    ("manifest.yaml", "parameters.use_case.description", 20, "equal"),
    ("skill.py", "PARAMETERS.use_case.description", 20, "equal"),
    ("manifest.yaml", "parameters.vertical.description", 21, "equal"),
    ("skill.py", "PARAMETERS.vertical.description", 21, "equal"),
    ("manifest.yaml", "parameters.product_id.description", 22, "equal"),
    ("skill.py", "PARAMETERS.product_id.description", 22, "equal"),
    ("manifest.yaml", "parameters.operator_profile.description", 23, "equal"),
    ("skill.py", "PARAMETERS.operator_profile.description", 23, "equal"),
    ("manifest.yaml", "parameters.product_notes.description", 24, "equal"),
    ("skill.py", "PARAMETERS.product_notes.description", 24, "equal"),
    ("manifest.yaml", "parameters.compliance_references.description", 25, "equal"),
    ("skill.py", "PARAMETERS.compliance_references.description", 25, "equal"),
    ("manifest.yaml", "parameters.authorized_terms.description", 26, "equal"),
    ("skill.py", "PARAMETERS.authorized_terms.description", 26, "equal"),
    ("manifest.yaml", "parameters.draft.description", 27, "equal"),
    ("skill.py", "PARAMETERS.draft.description", 27, "equal"),
    ("manifest.yaml", "parameters.approval.description", 28, "equal"),
    ("skill.py", "PARAMETERS.approval.description", 28, "equal"),
    ("skill.py", "CAVEATS[0]", 56, "equal"),
    ("skill.py", "CAVEATS[1]", 57, "equal"),
    ("skill.py", "CAVEATS[2]", 58, "equal"),
    ("manifest.yaml", "outputs.status.description", 88, "sentence"),
    ("manifest.yaml", "outputs.action.description", 89, "equal"),
    ("manifest.yaml", "outputs.request_type.description", 90, "equal"),
    ("manifest.yaml", "outputs.question_id.description", 91, "equal"),
    ("manifest.yaml", "outputs.applicable_references.description", 92, "equal"),
    ("manifest.yaml", "outputs.recommended_products.description", 93, "equal"),
    ("manifest.yaml", "outputs.excluded_products.description", 94, "equal"),
    ("manifest.yaml", "outputs.escalation.description", 95, "equal"),
    ("manifest.yaml", "outputs.scaffold.description", 96, "equal"),
    ("manifest.yaml", "outputs.cited_sources.description", 97, "equal"),
    ("manifest.yaml", "outputs.selected_terms.description", 98, "equal"),
    ("manifest.yaml", "outputs.draft_text.description", 99, "equal"),
    ("manifest.yaml", "outputs.draft_reference.description", 100, "equal"),
    ("manifest.yaml", "outputs.approval_state.description", 101, "equal"),
    ("manifest.yaml", "outputs.approver_ref.description", 102, "equal"),
    ("manifest.yaml", "outputs.send_ready.description", 103, "equal"),
    ("manifest.yaml", "outputs.status.description", 104, "sentence"),
    ("schemas/request.schema.json", "/description", 130, "equal"),
    ("schemas/output.schema.json", "/description", 130, "equal"),
]


def load_fixture(name):
    with open(FIXTURES / name, encoding="utf-8") as handle:
        return json.load(handle)


def read_json(name):
    return json.loads((BUNDLE / name).read_text(encoding="utf-8"))


def manifest():
    return yaml.safe_load((BUNDLE / "manifest.yaml").read_text(encoding="utf-8"))


OUTPUT = jsonschema.Draft202012Validator(read_json("schemas/output.schema.json"))


@pytest.mark.parametrize("index", range(len(PINS)))
def test_each_fact_is_pinned_in_the_instructions(index):
    prefix, fact = PINS[index]
    data = (BUNDLE / "instructions.md").read_bytes()
    assert data.count(fact.encode()) == 1
    assert data.split(b"\n").count((prefix + fact).encode()) == 1


def normal(text):
    return " ".join(text.replace(chr(96), "").replace("*", "").split())


def copy_value(filename, field):
    if filename.endswith(".json"):
        return read_json(filename)[field[1:]]
    if field == "module_docstring":
        return skill.__doc__
    if field.startswith("PARAMETERS."):
        return skill.PARAMETERS["properties"][field.split(".")[1]]["description"]
    if field.startswith("CAVEATS["):
        return skill.CAVEATS[int(field[-2])]
    data = manifest()
    if field.startswith("constitution["):
        return data["constitution"].splitlines()[int(field[-2])]
    if "." not in field:
        return data[field]
    group, name, key = field.split(".")
    fields = data[group]
    if group == "parameters":
        fields = fields["properties"]
    return fields[name][key]


@pytest.mark.parametrize("index", range(len(COPIES)))
def test_each_bundle_copy_equals_its_fact(index):
    filename, field, position, mode = COPIES[index]
    prefix, fact = PINS[position]
    actual = normal(copy_value(filename, field))
    target = normal(fact)
    if mode == "sentence":
        assert actual.startswith(target) or ". " + target in actual
        assert actual.count(target) == 1
    elif mode == "numbered":
        assert actual == normal(prefix + fact)
    else:
        assert actual == target


def test_bundle_layout():
    assert {
        p.relative_to(BUNDLE).as_posix()
        for p in BUNDLE.rglob("*")
        if p.is_file() and "__pycache__" not in p.parts
    } == BUNDLE_FILES


def test_manifest_profile():
    assert skill.CAVEATS == CAVEATS
    assert skill.SECTION_HEADINGS == SECTION_HEADINGS
    assert skill.FIT_SUMMARY_TEMPLATE == (
        "The supplier notes of {product_id} declare compliance with every reference that "
        "applies to use case {use_case}: {references}."
    )
    assert skill.HEADER_QUESTION == "Question "
    assert skill.HEADER_REQUEST_TYPE == "Request type: "
    assert skill.HEADER_USE_CASE == "Use case: "
    assert skill.HEADER_VERTICAL == "Vertical: "
    assert skill.HEADER_PRODUCT == "Product: "
    assert skill.LABEL_COMMERCIAL_TERMS == "Commercial terms"
    assert skill.LABEL_NOTES == "Notes"
    assert skill.LINE_DASH == "- "
    assert skill.MARKER_SOURCE_START == " [src:"
    assert skill.MARKER_TERM_START == " [term:"
    assert skill.MARKER_END == "]"
    data = manifest()
    assert data["name"] == "compliance/regulated_technical_reply_drafter"
    assert data["version"] == "0.1.0"
    assert data["norm_version"] == "norms-1.0.0"
    assert data["category"] == "compliance"
    assert data["trust_tier"] == "L0"
    assert data["origin"] == "ao_standard"
    assert data["issuer"] == ISSUER
    assert data["serves_dwa"] == {
        "onet_release": "31.0",
        "ids": ["4.A.4.a.1.a.5", "4.A.4.b.6.b.4"],
    }
    assert data["economic_effect"] == ECONOMIC_EFFECT
    assert not {"requirements", "env_vars", "output"} & data.keys()
    provenance = data["provenance"]
    assert list(provenance) == ["anchor", "content_sha256", "authored_on"]
    assert provenance["anchor"] == "repository"
    assert re.fullmatch("[a-f0-9]{64}", provenance["content_sha256"], re.ASCII)
    assert re.fullmatch(
        "[0-9]{4}-[0-9]{2}-[0-9]{2}", provenance["authored_on"], re.ASCII
    )
    lines = data["constitution"].splitlines()
    assert 2 <= len(lines) <= 5
    for number, line in enumerate(lines, 1):
        assert line.startswith(f"{number}. ") and len(line) > 10
    assert normal(data["short_description"]) == normal(PINS[0][1])
    assert normal(data["description"]) == " ".join(normal(text) for _, text in PINS[:3])
    parameters = data["parameters"]
    assert set(parameters) == {"type", "properties", "required", "additionalProperties"}
    assert parameters["type"] == "object"
    assert parameters["required"] == ["action"]
    assert parameters["additionalProperties"] is False
    types = {
        "action": "string",
        "request_type": "string",
        "customer_question": "object",
        "use_case": "string",
        "vertical": "string",
        "product_id": "string",
        "operator_profile": "object",
        "product_notes": "array",
        "compliance_references": "array",
        "authorized_terms": "array",
        "draft": "object",
        "approval": "object",
    }
    assert list(parameters["properties"]) == list(types)
    for name, item in parameters["properties"].items():
        assert set(item) == (
            {"type", "description", "enum"}
            if name == "action"
            else {"type", "description"}
        )
        assert item["type"] == types[name] and item["description"]
    assert parameters["properties"]["action"]["enum"] == ["scaffold", "check_draft"]
    assert skill.PARAMETERS == parameters
    assert (
        SKILL.manifest
        == skill.MANIFEST
        == {"name": data["name"], "version": data["version"], "parameters": parameters}
    )
    output_types = {
        "status": "string",
        "action": "string",
        "request_type": "string",
        "question_id": "string",
        "applicable_references": "array",
        "recommended_products": "array",
        "excluded_products": "array",
        "escalation": "object",
        "scaffold": "object",
        "cited_sources": "array",
        "selected_terms": "array",
        "draft_text": "string",
        "draft_reference": "string",
        "approval_state": "string",
        "approver_ref": "string",
        "send_ready": "boolean",
    }
    assert list(data["outputs"]) == list(output_types)
    for key, item in data["outputs"].items():
        assert (
            set(item) == {"type", "description"} and item["type"] == output_types[key]
        )
    fields = [
        {"key": "status", "label": "Status"},
        {"key": "action", "label": "Action"},
        {"key": "request_type", "label": "Request type"},
        {"key": "question_id", "label": "Question"},
        {"key": "draft_reference", "label": "Draft reference"},
        {"key": "approval_state", "label": "Approval state"},
    ]
    assert read_json("card.json") == {
        "name": "Regulated Technical Reply Drafter",
        "issuer": ISSUER,
        "icon": "list",
        "description": data["short_description"],
        "ui_schema": {"type": "card", "fields": fields},
    }
    sample = load_fixture("card_ui_samples.json")
    assert all(field["key"] in sample and field["label"] for field in fields)


def test_recommendation_scaffold_selects_product_whose_notes_declare_every_applicable_reference():
    request = load_fixture("recommendation_scaffold_params.json")
    expected = load_fixture("expected_recommendation_scaffold.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_recommendation_draft_passes_and_awaits_approval():
    request = load_fixture("recommendation_draft_pending_params.json")
    expected = load_fixture("expected_recommendation_draft_pending.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_matching_approval_makes_draft_send_ready():
    request = load_fixture("recommendation_draft_approved_params.json")
    expected = load_fixture("expected_recommendation_draft_approved.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_explanation_scaffold_flags_escalation():
    request = load_fixture("explanation_scaffold_escalated_params.json")
    expected = load_fixture("expected_explanation_scaffold_escalated.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_explanation_draft_passes_with_follow_up_caveat():
    request = load_fixture("explanation_draft_pending_params.json")
    expected = load_fixture("expected_explanation_draft_pending.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_commission_value_is_invalid_request():
    request = load_fixture("scaffold_with_commission_value_params.json")
    expected = load_fixture("expected_scaffold_with_commission_value.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_reference_reusing_note_id_is_duplicate():
    request = load_fixture("reference_reusing_note_id_params.json")
    expected = load_fixture("expected_reference_reusing_note_id.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_compliance_with_absent_reference_is_unknown_identifier():
    request = load_fixture("compliance_with_absent_reference_params.json")
    expected = load_fixture("expected_compliance_with_absent_reference.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_product_without_note_is_note_missing():
    request = load_fixture("explanation_without_product_note_params.json")
    expected = load_fixture("expected_explanation_without_product_note.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_use_case_without_reference_is_reference_missing():
    request = load_fixture("use_case_without_reference_params.json")
    expected = load_fixture("expected_use_case_without_reference.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_no_product_covering_references_is_no_compliant_product():
    request = load_fixture("no_product_covering_references_params.json")
    expected = load_fixture("expected_no_product_covering_references.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_seven_cites_is_draft_too_large():
    request = load_fixture("statement_with_seven_cites_params.json")
    expected = load_fixture("expected_statement_with_seven_cites.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_missing_section_is_structure_mismatch():
    request = load_fixture("draft_missing_section_params.json")
    expected = load_fixture("expected_draft_missing_section.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_reference_outside_vertical_is_citation_not_allowed():
    request = load_fixture("cite_outside_vertical_params.json")
    expected = load_fixture("expected_cite_outside_vertical.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_wording_of_other_product_is_unauthorized_term():
    request = load_fixture("wording_of_other_product_params.json")
    expected = load_fixture("expected_wording_of_other_product.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_currency_sign_is_unauthorized_term():
    request = load_fixture("statement_with_currency_sign_params.json")
    expected = load_fixture("expected_statement_with_currency_sign.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_full_width_digits_are_unsupported_figure():
    request = load_fixture("statement_with_full_width_digits_params.json")
    expected = load_fixture("expected_statement_with_full_width_digits.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_number_absent_from_cited_source_is_unsupported():
    request = load_fixture("number_absent_from_cited_source_params.json")
    expected = load_fixture("expected_number_absent_from_cited_source.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_product_token_absent_from_title_is_unsupported():
    request = load_fixture("token_absent_from_cited_title_params.json")
    expected = load_fixture("expected_token_absent_from_cited_title.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_number_word_absent_from_title_is_unsupported():
    request = load_fixture("number_word_absent_from_cited_title_params.json")
    expected = load_fixture("expected_number_word_absent_from_cited_title.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_approval_for_other_text_is_mismatch():
    request = load_fixture("approval_for_other_reply_params.json")
    expected = load_fixture("expected_approval_for_other_reply.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_unknown_cite_and_unsupported_number_give_earlier_code():
    request = load_fixture("unknown_cite_and_unsupported_number_params.json")
    expected = load_fixture("expected_unknown_cite_and_unsupported_number.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_all_digit_question_id_does_not_support_number():
    request = load_fixture("all_digit_question_id_as_number_params.json")
    expected = load_fixture("expected_all_digit_question_id_as_number.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_number_word_identifier_does_not_support_number_word():
    request = load_fixture("number_word_as_use_case_id_params.json")
    expected = load_fixture("expected_number_word_as_use_case_id.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_malformed_digit_span_held_by_cited_title_is_unsupported():
    request = load_fixture("malformed_digit_span_in_cited_title_params.json")
    expected = load_fixture("expected_malformed_digit_span_in_cited_title.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_overlong_cite_is_draft_too_large_before_citation_check():
    request = load_fixture("overlong_cite_params.json")
    expected = load_fixture("expected_overlong_cite.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def checked(params, expected):
    before = copy.deepcopy(params)
    result = SKILL.execute(params)
    assert result == expected
    assert params == before
    OUTPUT.validate(result)
    return result


def error(code, reason, path=None):
    detail = {"reason": reason}
    if path is not None:
        detail["path"] = path
    return {"status": "error", "error": {"code": code, "detail": detail}}


def invalid(reason, path=None):
    return error("INVALID_REQUEST", reason, path)


def test_internal_error(monkeypatch):
    def fail(*args, **kwargs):
        raise ArithmeticError("private diagnostic")

    monkeypatch.setattr(skill, "_dispatch", fail, raising=False)
    checked(
        load_fixture("recommendation_scaffold_params.json"),
        {
            "status": "error",
            "error": {
                "code": "INTERNAL_ERROR",
                "detail": {"reason": "internal_error", "exception": "ArithmeticError"},
            },
        },
    )


def test_card_sample_equals_the_output_of_its_params_fixture():
    checked(
        load_fixture("recommendation_draft_pending_params.json"),
        load_fixture("card_ui_samples.json"),
    )


def test_request_unchanged():
    for source, _ in EXAMPLES:
        params = load_fixture(source)
        before = copy.deepcopy(params)
        SKILL.execute(params)
        assert params == before


def test_schema_conformance():
    schema = read_json("schemas/request.schema.json")
    jsonschema.Draft202012Validator.check_schema(schema)
    jsonschema.Draft202012Validator.check_schema(OUTPUT.schema)
    for i, (source, target) in enumerate(EXAMPLES):
        params = load_fixture(source)
        if i < VALID:
            jsonschema.Draft202012Validator(schema).validate(params)
            assert SKILL.validate_params(params)
        checked(params, load_fixture(target))


DATE_NAMES = []
FORBIDDEN_NAMES = {
    "float",
    "math",
    "fromisoformat",
    "unicodedata",
    "getcontext",
    "setcontext",
    "localcontext",
    "DefaultContext",
    "BasicContext",
    "ExtendedContext",
    "format",
    "format_map",
}
TEXT_METHODS = {
    "lower",
    "upper",
    "casefold",
    "capitalize",
    "title",
    "swapcase",
    "isalpha",
    "isdigit",
    "isnumeric",
    "isalnum",
    "isspace",
    "splitlines",
    "IGNORECASE",
    "I",
}


def rule_findings(source):
    found = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.ImportFrom):
            if node.module in ("math", "unicodedata"):
                found.add(node.module)
            if node.module == "datetime" and any(
                item.name not in DATE_NAMES for item in node.names
            ):
                found.add("date")
        if isinstance(node, ast.alias):
            if node.name == "datetime":
                found.add("date")
            if node.name in FORBIDDEN_NAMES:
                found.add(node.name)
        if isinstance(node, ast.Name) and node.id in FORBIDDEN_NAMES:
            found.add(node.id)
        if (
            isinstance(node, ast.Attribute)
            and node.attr in TEXT_METHODS | FORBIDDEN_NAMES
        ):
            found.add(node.attr)
        if isinstance(node, ast.Constant) and isinstance(node.value, float):
            found.add("float")
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Div, ast.Mod)):
            found.add("operator")
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
            continue
        fn = node.func
        if (
            fn.attr in {"strip", "split", "lstrip", "rstrip"}
            and not node.args
            and not node.keywords
        ):
            found.add("implicit whitespace")
        if isinstance(fn.value, ast.Name) and fn.value.id == "re":
            flags = [
                *node.args[1:],
                *(item.value for item in node.keywords if item.arg == "flags"),
            ]
            if not any(
                isinstance(f, ast.Attribute)
                and f.attr == "ASCII"
                and isinstance(f.value, ast.Name)
                and f.value.id == "re"
                for f in flags
            ):
                found.add("flags")
            if (
                node.args
                and isinstance(node.args[0], ast.Constant)
                and re.search(r"\\[dDwWsSbB]", node.args[0].value, re.ASCII)
            ):
                found.add("class")
    return found


def test_runtime_modules_follow_the_text_number_and_date_rules():
    controls = [
        ("x=1.5", "float"),
        ("float(x)", "float"),
        ("x / y", "operator"),
        ("import math", "math"),
        ("from math import floor", "math"),
        ("s.format(x)", "format"),
        ("'%s' % name", "operator"),
        ("import datetime", "date"),
        ("from datetime import time", "date"),
        ("from decimal import getcontext", "getcontext"),
        ("decimal.localcontext()", "localcontext"),
        ("date.fromisoformat(s)", "fromisoformat"),
        ("import unicodedata", "unicodedata"),
        ("s.lower()", "lower"),
        ("s.casefold()", "casefold"),
        ("s.isdigit()", "isdigit"),
        ("s.splitlines()", "splitlines"),
        ("s.strip()", "implicit whitespace"),
        ("s.split()", "implicit whitespace"),
        ("re.compile('[0-9]')", "flags"),
        ("re.fullmatch('x', s)", "flags"),
        ("re.compile('a',re.ASCII|re.IGNORECASE)", "IGNORECASE"),
        (r"re.compile(r'\w',re.ASCII)", "class"),
    ]
    for source, rule in controls:
        assert rule in rule_findings(source)
    for source in [
        "x=3",
        "s.strip(' ')",
        "re.compile('[0-9]',re.ASCII)",
        *(f"from datetime import {name}" for name in DATE_NAMES),
    ]:
        assert rule_findings(source) == set()
    for filename in ("skill.py", "__init__.py"):
        assert rule_findings((BUNDLE / filename).read_text(encoding="utf-8")) == set()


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

DEPTHS = ["basic", "intermediate", "advanced", "expert"]
RECOMMEND = "product_recommendation"
EXPLAIN = "efficiency_explanation"
SECTIONS = {
    RECOMMEND: ["answer", "product_facts", "regulatory_basis"],
    EXPLAIN: ["answer", "energy_performance", "environmental_footprint"],
}
FIRST = "draft.sections[0].statements[0]"
SECOND = "draft.sections[1].statements[0]"
THIRD = "draft.sections[2].statements[0]"
TEXT = FIRST + ".text"
CITES = FIRST + ".cites"
TERMS = "draft.term_ids"
NOTE = "product_notes[0]"
RULE = "compliance_references[0]"
TERM = "authorized_terms[0]"
MISMATCH = "DRAFT_STRUCTURE_MISMATCH"
LARGE = "DRAFT_TOO_LARGE"
CITATION = "CITATION_NOT_ALLOWED"
UNAUTHORIZED = "UNAUTHORIZED_TERM"
UNSUPPORTED = "UNSUPPORTED_FIGURE"
DUPLICATE = "DUPLICATE_IDENTIFIER"
UNKNOWN = "UNKNOWN_IDENTIFIER"
STALE = {
    "draft_reference": "RD-0000000000000000",
    "approver_ref": "Reviewer",
    "decision": "approve",
}
WRONG_REFERENCE = error(
    "APPROVAL_MISMATCH", "reference_mismatch", "approval.draft_reference"
)
NO_REFERENCE = error("REFERENCE_MISSING", "no_applicable_reference", "use_case")
NO_PRODUCT = error("NO_COMPLIANT_PRODUCT", "no_compliant_product", "use_case")
NO_NOTE = error("NOTE_MISSING", "no_note_for_use_case", "use_case")
NO_SECTIONS = error(MISMATCH, "section_mismatch", "draft.sections")


def note(name="Data", product="Pump", refs=("Rule",), uses=("Heating",)):
    return {
        "note_id": name,
        "product_id": product,
        "title": "Circulator data",
        "use_cases": list(uses),
        "complies_with": list(refs),
        "figures": [],
    }


def reference(name="Rule", verticals=(), uses=("Heating",)):
    return {
        "reference_id": name,
        "title": "Standards",
        "use_cases": list(uses),
        "verticals": list(verticals),
        "figures": [],
    }


def term(name="Offer", product="Pump"):
    return {"term_id": name, "product_id": product, "wording": "Fixed terms."}


def figure(value, name="Limit"):
    return {"figure_id": name, "value": value, "unit": "W"}


def request_for(kind=RECOMMEND, draft=True):
    params = {
        "action": "check_draft" if draft else "scaffold",
        "request_type": kind,
        "customer_question": {
            "question_id": "Q-4000",
            "depth": "basic",
            "text": "Which settings?",
        },
        "operator_profile": {"operator_id": "Desk", "max_depth": "basic"},
        "product_notes": [note()],
        "compliance_references": [reference()],
        "authorized_terms": [term()],
    }
    if kind == EXPLAIN:
        params["product_id"] = "Pump"
    else:
        params["use_case"] = "Heating"
    if draft:
        params["draft"] = {
            "sections": [
                {
                    "section_id": section,
                    "statements": [
                        {
                            "text": "Suitable.",
                            "cites": [
                                "Rule" if section == "regulatory_basis" else "Data"
                            ],
                        }
                    ],
                }
                for section in SECTIONS[kind]
            ]
        }
    return params


def place(params, path, value):
    parts = re.findall(r"[^.\[\]]+", path)
    target = params
    for part in parts[:-1]:
        target = target[int(part) if part.isdigit() else part]
    last = parts[-1]
    target[int(last) if last.isdigit() else last] = copy.deepcopy(value)


def caveats(params):
    required = [CAVEATS[0]]
    if params["request_type"] == RECOMMEND:
        required.append(CAVEATS[1])
    if DEPTHS.index(params["customer_question"]["depth"]) > DEPTHS.index(
        params["operator_profile"]["max_depth"]
    ):
        required.append(CAVEATS[2])
    return required


def verify_text(params, result):
    question = params["customer_question"]
    kind = params["request_type"]
    lines = ["Question " + question["question_id"], "Request type: " + kind]
    for key, label in [
        ("use_case", "Use case"),
        ("vertical", "Vertical"),
        ("product_id", "Product"),
    ]:
        if key in params:
            lines.append(label + ": " + params[key])
    sources = {}
    for collection, key, category in [
        ("product_notes", "note_id", "supplier_note"),
        ("compliance_references", "reference_id", "regulatory_reference"),
    ]:
        for entry in params[collection]:
            sources[entry[key]] = {
                "source_id": entry[key],
                "source_type": category,
                "title": entry["title"],
                "supports": [],
            }
    cited = {}
    for section, name in zip(params["draft"]["sections"], SECTIONS[kind], strict=True):
        assert section["section_id"] == name
        lines.extend(["", SECTION_HEADINGS[name]])
        for i, row in enumerate(section["statements"], 1):
            markers = "".join(" [src:" + key + "]" for key in row["cites"])
            lines.append("- " + row["text"] + markers)
            for key in row["cites"]:
                cited.setdefault(key, sources[key])["supports"].append(f"{name}/{i}")
    assert result["cited_sources"] == list(cited.values())
    selected = []
    if params["draft"].get("term_ids"):
        lines.extend(["", "Commercial terms"])
        by_id = {item["term_id"]: item for item in params["authorized_terms"]}
        for name in params["draft"]["term_ids"]:
            choice = by_id[name]
            selected.append({"term_id": name, "product_id": choice["product_id"]})
            lines.append("- " + choice["wording"] + " [term:" + name + "]")
    assert result["selected_terms"] == selected
    lines.extend(["", "Notes"])
    lines.extend("- " + text for text in caveats(params))
    assert result["draft_text"].encode("utf-8") == "\n".join(lines).encode("utf-8")


def completed(params):
    before = copy.deepcopy(params)
    result = SKILL.execute(params)
    assert result["status"] == "completed"
    assert params == before
    OUTPUT.validate(result)
    keys = [
        "status",
        "action",
        "request_type",
        "question_id",
        "applicable_references",
        "recommended_products",
        "excluded_products",
        "escalation",
    ]
    if params["action"] == "check_draft":
        keys.extend(
            [
                "cited_sources",
                "selected_terms",
                "draft_text",
                "draft_reference",
                "approval_state",
                "approver_ref",
                "send_ready",
            ]
        )
        verify_text(params, result)
    else:
        keys.append("scaffold")
        assert result["scaffold"]["required_caveats"] == caveats(params)
    assert list(result) == keys
    assert result["action"] == params["action"]
    assert result["request_type"] == params["request_type"]
    assert result["question_id"] == params["customer_question"]["question_id"]
    for item in result["recommended_products"]:
        assert list(item) == [
            "product_id",
            "note_ids",
            "regulatory_basis",
            "fit_summary",
        ]
        expected = (
            "The supplier notes of "
            + item["product_id"]
            + " declare compliance with every reference that applies to use case "
            + params["use_case"]
            + ": "
            + ", ".join(result["applicable_references"])
            + "."
        )
        assert item["fit_summary"].encode() == expected.encode()
        assert item["regulatory_basis"] == result["applicable_references"]
    return result


def check_priorities(params, cases):
    for i, (_, expect) in enumerate(cases):
        changed = copy.deepcopy(params)
        for edits, _ in reversed(cases[i:]):
            for path, value in edits.items():
                place(changed, path, value)
        checked(changed, expect)


def duplicate(path):
    return error(DUPLICATE, "duplicate_id", path)


def shape(path):
    return error(MISMATCH, "invalid_shape", path)


def bounds_cases():
    return [
        (
            {"draft.sections": request_for()["draft"]["sections"] + [{}]},
            error(LARGE, "too_many_sections", "draft.sections"),
        ),
        (
            {"draft.sections[2].statements": [{}] * 7},
            error(LARGE, "too_many_statements", "draft.sections[2].statements"),
        ),
        (
            {SECOND + ".cites": ["Data"] * 7},
            error(LARGE, "too_many_cites", SECOND + ".cites"),
        ),
        ({TEXT: "z" * 301}, error(LARGE, "text_too_long", TEXT)),
        ({TERMS: ["Offer"] * 7}, error(LARGE, "too_many_terms", TERMS)),
        (
            {"draft.sections[2].section_id": "y" * 65},
            error(LARGE, "section_id_too_long", "draft.sections[2].section_id"),
        ),
        ({CITES: ["y" * 65]}, error(LARGE, "cite_too_long", CITES + "[0]")),
        ({TERMS: ["z" * 65]}, error(LARGE, "term_id_too_long", TERMS + "[0]")),
    ]


def structure_cases():
    return [
        ({"draft.extra": "more"}, shape("draft.extra")),
        ({THIRD + ".cites": []}, error(MISMATCH, "no_citation", THIRD + ".cites")),
        ({"draft.sections[2].section_id": "different"}, NO_SECTIONS),
        (
            {"draft.sections[1].statements": []},
            error(MISMATCH, "statement_count", "draft.sections[1].statements"),
        ),
        ({TEXT: " "}, error(MISMATCH, "invalid_text", TEXT)),
        ({CITES: ["Data", "Data"]}, error(MISMATCH, "duplicate_id", CITES + "[1]")),
        ({TERMS: ["Offer", "Offer"]}, error(MISMATCH, "duplicate_id", TERMS + "[1]")),
    ]


def test_check_order():
    params = request_for()
    params["product_notes"].append(note("Data"))
    params["product_notes"][0]["complies_with"] = ["Unlisted"]
    params["use_case"] = "Cooling"
    params["compliance_references"][0]["use_cases"] = ["Cooling"]
    params["action"] = "later"
    checked(params, invalid("unknown_action", "action"))
    params["action"] = "check_draft"
    checked(params, duplicate("product_notes[1].note_id"))
    params["product_notes"][1] = note("Other", refs=())
    checked(params, error(UNKNOWN, "unknown_reference", NOTE + ".complies_with[0]"))
    params["product_notes"][0]["complies_with"] = []
    checked(params, NO_NOTE)
    params["compliance_references"][0]["use_cases"] = ["Heating"]
    checked(params, NO_NOTE)
    params["product_notes"][1]["use_cases"] = ["Cooling"]
    checked(params, NO_REFERENCE)
    params["compliance_references"][0]["use_cases"] = ["Cooling"]
    checked(params, NO_PRODUCT)
    params["draft"]["sections"][0]["statements"][0] = {"text": "z" * 301, "cites": []}
    checked(params, NO_PRODUCT)
    params["product_notes"][1]["complies_with"] = ["Rule"]
    checked(params, error(LARGE, "text_too_long", TEXT))
    place(params, TEXT, "Valid.")
    checked(params, error(MISMATCH, "no_citation", CITES))
    check_priorities(
        request_for(),
        [
            ({"draft.sections[2].section_id": "wrong"}, NO_SECTIONS),
            ({CITES: ["Missing"]}, error(CITATION, "unknown_source", CITES + "[0]")),
            ({TERMS: ["Absent"]}, error(UNAUTHORIZED, "unknown_term", TERMS + "[0]")),
            ({TEXT: "912"}, error(UNSUPPORTED, "unsupported_number", TEXT)),
            ({"approval": STALE}, WRONG_REFERENCE),
        ],
    )
    check_priorities(
        request_for(),
        [
            ({RULE + ".reference_id": "Data"}, duplicate(RULE + ".reference_id")),
            (
                {"authorized_terms": [term(), term()]},
                duplicate("authorized_terms[1].term_id"),
            ),
            (
                {RULE + ".figures": [figure("1"), figure("2")]},
                duplicate(RULE + ".figures[1].figure_id"),
            ),
            (
                {RULE + ".use_cases": ["Heat", "Heat"]},
                duplicate(RULE + ".use_cases[1]"),
            ),
            (
                {RULE + ".verticals": ["Hall", "Hall"]},
                duplicate(RULE + ".verticals[1]"),
            ),
            (
                {NOTE + ".complies_with": ["Rule", "Rule"]},
                duplicate(NOTE + ".complies_with[1]"),
            ),
        ],
    )
    check_priorities(
        request_for(),
        [
            (
                {NOTE + ".complies_with": ["Missing"]},
                error(UNKNOWN, "unknown_reference", NOTE + ".complies_with[0]"),
            ),
            (
                {TERM + ".product_id": "None"},
                error(UNKNOWN, "unknown_product", TERM + ".product_id"),
            ),
        ],
    )
    check_priorities(request_for(), bounds_cases())
    check_priorities(request_for(), structure_cases())
    check_priorities(
        request_for(),
        [
            (
                {SECOND + ".cites": ["Rule"]},
                error(CITATION, "source_not_allowed", SECOND + ".cites[0]"),
            ),
            (
                {THIRD + ".cites": ["Unknown"]},
                error(CITATION, "unknown_source", THIRD + ".cites[0]"),
            ),
        ],
    )
    other = request_for()
    other["product_notes"].append(note("Unused", "Spare", ()))
    other["authorized_terms"].append(term("Other", "Spare"))
    check_priorities(
        other,
        [
            (
                {TERMS: ["Other", "Unknown"]},
                error(UNAUTHORIZED, "term_not_admitted", TERMS + "[0]"),
            ),
            ({TERMS: ["Unknown"]}, error(UNAUTHORIZED, "unknown_term", TERMS + "[0]")),
            ({TEXT: "$"}, error(UNAUTHORIZED, "currency_sign", TEXT)),
        ],
    )


@pytest.mark.parametrize("use", [None, "Heating", "Cooling"])
@pytest.mark.parametrize("vertical", [None, "Hall", "Field"])
@pytest.mark.parametrize("limits", [[], ["Hall"]])
def test_reference_scope(use, vertical, limits):
    params = request_for(EXPLAIN, False)
    if use is not None:
        params["use_case"] = use
    if vertical is not None:
        params["vertical"] = vertical
    params["compliance_references"][0]["verticals"] = limits
    result = completed(params)
    applies = use != "Cooling" and (not limits or vertical == "Hall")
    assert result["applicable_references"] == (["Rule"] if applies else [])


@pytest.mark.parametrize("vertical", [False, True])
def test_recommendation_rule(vertical):
    params = request_for(draft=False)
    params["compliance_references"] = [
        reference("Warm"),
        reference("Safety", ["Hall"]),
        reference("Air"),
    ]
    params["product_notes"] = [
        note("Alpha", "motor", ["Warm", "Air", "Safety"]),
        note("Zulu", "Fan", ["Warm"]),
        note("Middle", "Fan", ["Air", "Safety"]),
        note("Device", "Other", []),
        note("Private", "Other", ["Air", "Warm", "Safety"], ["Cooling"]),
        note("None", "Unknown", ["Air", "Warm", "Safety"], ["Cooling"]),
        note("Boiler", "Cold", ["Warm"]),
    ]
    params["authorized_terms"] = [
        term("Special", "Other"),
        term("Standard", "motor"),
        term("Base", "Fan"),
    ]
    refs = ["Air", "Warm"]
    missing = ["Air"]
    if vertical:
        params["vertical"] = "Hall"
        refs = ["Air", "Safety", "Warm"]
        missing = ["Air", "Safety"]
    result = completed(params)
    assert result["applicable_references"] == refs
    assert result["recommended_products"] == [
        {
            "product_id": product,
            "note_ids": names,
            "regulatory_basis": refs,
            "fit_summary": f"The supplier notes of {product} declare compliance with every reference that applies "
            f"to use case Heating: {', '.join(refs)}.",
        }
        for product, names in [("Fan", ["Middle", "Zulu"]), ("motor", ["Alpha"])]
    ]
    assert result["excluded_products"] == [
        {"product_id": "Cold", "missing_references": missing},
        {"product_id": "Other", "missing_references": refs},
    ]
    scaffold = result["scaffold"]
    assert scaffold["sections"][0]["allowed_sources"] == [
        "Middle",
        "Zulu",
        "Alpha",
        *refs,
    ]
    assert scaffold["term_options"] == params["authorized_terms"][1:]


def test_explanation_sources():
    params = request_for(EXPLAIN, False)
    params["product_notes"] = [
        note("Zulu", refs=["Warm", "Hall"]),
        note("First", "Other", ["Air"]),
        note("Alpha", refs=["Noise"], uses=["Cooling"]),
    ]
    params["compliance_references"] = [
        reference("Warm"),
        reference("Air"),
        reference("Noise"),
        reference("Hall", ["Indoor"]),
    ]
    params["authorized_terms"].append(term("Spare", "Other"))
    params["use_case"] = "Heating"
    result = completed(params)
    assert result["recommended_products"] == result["excluded_products"] == []
    assert result["applicable_references"] == ["Noise", "Warm"]
    assert result["scaffold"]["term_options"] == [term()]
    for section in result["scaffold"]["sections"]:
        assert section["allowed_sources"] == ["Alpha", "Zulu", "Noise", "Warm"]
    for item in params["product_notes"]:
        item["complies_with"] = []
    params["compliance_references"] = []
    result = completed(params)
    assert result["applicable_references"] == []
    for section in result["scaffold"]["sections"]:
        assert section["allowed_sources"] == ["Alpha", "Zulu"]


@pytest.mark.parametrize("depth", DEPTHS)
@pytest.mark.parametrize("level", DEPTHS)
def test_escalation_scale(depth, level):
    params = request_for(draft=False)
    params["customer_question"]["depth"] = depth
    params["operator_profile"]["max_depth"] = level
    needed = DEPTHS.index(depth) > DEPTHS.index(level)
    for ref in [None, "Specialist"]:
        if ref:
            params["operator_profile"]["specialist_ref"] = ref
        result = completed(params)
        assert result["escalation"] == {
            "required": needed,
            "reason": "question_depth_above_operator_level" if needed else None,
            "question_depth": depth,
            "operator_max_depth": level,
            "specialist_ref": ref,
        }
        assert (CAVEATS[2] in result["scaffold"]["required_caveats"]) == needed


@pytest.mark.parametrize("kind", [RECOMMEND, EXPLAIN])
def test_scaffold_is_data(kind):
    params = request_for(kind)
    params["product_notes"][0]["figures"] = [figure("0.50")]
    params["compliance_references"][0]["figures"] = [figure("42")]
    params["customer_question"]["depth"] = "expert"
    completed(params)
    del params["draft"]
    params["action"] = "scaffold"
    result = completed(params)
    all_sources = ["Data", "Rule"]
    allowed = (
        [all_sources, ["Data"], ["Rule"]] if kind == RECOMMEND else [all_sources] * 3
    )
    expected_sections = [
        {
            "section_id": name,
            "heading": SECTION_HEADINGS[name],
            "min_statements": 1,
            "max_statements": limit,
            "allowed_sources": ids,
        }
        for name, limit, ids in zip(SECTIONS[kind], [3, 6, 6], allowed, strict=True)
    ]
    assert result["scaffold"] == {
        "sections": expected_sections,
        "caps": {
            "statement_text": 300,
            "cites_per_statement": 6,
            "term_ids": 6,
            "identifier_length": 64,
        },
        "sources": [
            {
                "source_id": "Data",
                "source_type": "supplier_note",
                "product_id": "Pump",
                "title": "Circulator data",
                "figures": [figure("0.50")],
            },
            {
                "source_id": "Rule",
                "source_type": "regulatory_reference",
                "product_id": None,
                "title": "Standards",
                "figures": [figure("42")],
            },
        ],
        "term_options": [term()],
        "required_caveats": caveats(params),
    }


def test_request_bounds():
    checked([], invalid("parameters_not_object"))
    for path, value, reason in [
        ("action", "scaffold\n", "unknown_action"),
        ("action", False, "invalid_type"),
        ("use_case", None, "invalid_type"),
        ("vertical", 0, "invalid_type"),
        ("product_id", "Pump", "field_not_allowed"),
        ("customer_question.depth", "other", "invalid_value"),
        ("operator_profile.max_depth", {}, "invalid_type"),
        (NOTE + ".use_cases", {}, "invalid_type"),
        ("request_type", "unknown", "invalid_value"),
        ("draft", [], "invalid_type"),
        ("approval", None, "invalid_type"),
        (NOTE + ".other", True, "unknown_key"),
        ("customer_question.other", "extra", "unknown_key"),
        ("other", "extra", "unknown_key"),
    ]:
        params = request_for()
        place(params, path, value)
        checked(params, invalid(reason, path))
    for path in [
        "action",
        "request_type",
        "customer_question",
        "use_case",
        "operator_profile",
        "product_notes",
        "compliance_references",
        "authorized_terms",
        "draft",
        "product_id",
    ]:
        params = request_for(EXPLAIN if path == "product_id" else RECOMMEND)
        del params[path]
        checked(params, invalid("missing_field", path))
    for field in ["draft", "approval"]:
        params = request_for(draft=False)
        params[field] = {}
        checked(params, invalid("field_not_allowed", field))
    for path, minimum, limit, entries in [
        ("product_notes", 1, 50, [note(f"Note{i}", refs=[]) for i in range(51)]),
        (NOTE + ".use_cases", 1, 20, [f"Use{i}" for i in range(21)]),
        (NOTE + ".complies_with", 0, 20, [f"Rule{i}" for i in range(21)]),
        (NOTE + ".figures", 0, 20, [figure("1", f"Fig{i}") for i in range(21)]),
        ("compliance_references", 0, 50, [reference(f"Rule{i}") for i in range(51)]),
        (RULE + ".use_cases", 1, 20, [f"Use{i}" for i in range(21)]),
        (RULE + ".verticals", 0, 20, [f"Area{i}" for i in range(21)]),
        (RULE + ".figures", 0, 20, [figure("1", f"Fig{i}") for i in range(21)]),
        ("authorized_terms", 0, 50, [term(f"Term{i}") for i in range(51)]),
    ]:
        params = request_for(EXPLAIN, False)
        params["product_notes"][0]["complies_with"] = []
        if path.endswith(".complies_with"):
            params["compliance_references"] = [reference(name) for name in entries]
        for n in [minimum, limit, limit + 1] + ([minimum - 1] if minimum else []):
            place(params, path, entries[:n])
            if minimum <= n <= limit:
                completed(params)
            else:
                checked(params, invalid("out_of_range", path))
    for path, limit, letter in [
        ("vertical", 64, "x"),
        ("customer_question.text", 2000, "🌿"),
        (NOTE + ".title", 200, "🌿"),
        (RULE + ".title", 200, "🌿"),
        (TERM + ".wording", 500, "🌿"),
    ]:
        for size in [0, 1, limit, limit + 1]:
            params = request_for(draft=False)
            place(params, path, letter * size)
            if size in (0, limit + 1):
                checked(params, invalid("out_of_range", path))
            else:
                completed(params)
    for value in ["a--b", "-a", "a-", "a.b", "abc\n", "９", "a b"]:
        params = request_for()
        params["vertical"] = value
        checked(params, invalid("invalid_value", "vertical"))
    for value in ["_", "_-2", "A0_b-c", "Z"]:
        params = request_for()
        params["vertical"] = value
        completed(params)
    for path in [
        "customer_question.text",
        NOTE + ".title",
        RULE + ".title",
        TERM + ".wording",
    ]:
        forbidden = ["\x00", "\x09", "\x0b", "\x1f", "\x7f", "\x9f", "\udfff", "\ud800"]
        if path != "customer_question.text":
            forbidden += ["\n", "[", "]", "３"]
        for char in forbidden:
            params = request_for()
            place(params, path, "Text" + char)
            checked(params, invalid("invalid_value", path))
        for char in [" ", "~", "\xa0", "²"]:
            params = request_for()
            place(params, path, "Text" + char)
            completed(params)
        params = request_for()
        place(params, path, "  ")
        checked(params, invalid("invalid_value", path))
    for value in ["0", "0.0", "1.1", "999999999999.999999", "1.123456"]:
        params = request_for()
        params["product_notes"][0]["figures"] = [figure(value)]
        completed(params)
    for value in [
        ".1",
        "01",
        "1.",
        "1.1234567",
        "1000000000000",
        "-1",
        "3\n",
        "3e4",
        "３",
    ]:
        params = request_for()
        params["product_notes"][0]["figures"] = [figure(value)]
        checked(params, invalid("invalid_value", NOTE + ".figures[0].value"))
    for (
        unit
    ) in "W kW kWh kWh_per_year dB index percent kg kg_co2e kg_co2e_per_year m3_per_h bar degC years count".split():
        params = request_for()
        params["product_notes"][0]["figures"] = [dict(figure("1"), unit=unit)]
        completed(params)
    params = request_for()
    params["product_notes"][0]["figures"] = [dict(figure("1"), unit="USD")]
    checked(params, invalid("invalid_value", NOTE + ".figures[0].unit"))
    params = request_for()
    params["approval"] = STALE.copy()
    checked(params, WRONG_REFERENCE)
    for ref in ["RD-" + "0" * n for n in (15, 17)] + [
        "RD-" + "A" * 16,
        "RD-" + "0" * 16 + "\n",
    ]:
        params["approval"]["draft_reference"] = ref
        checked(params, invalid("invalid_value", "approval.draft_reference"))
    check_priorities(
        request_for(),
        [
            ({"extra": "value"}, invalid("unknown_key", "extra")),
            ({"action": "bad"}, invalid("unknown_action", "action")),
            ({"request_type": None}, invalid("invalid_type", "request_type")),
            ({NOTE + ".extra": 1}, invalid("unknown_key", NOTE + ".extra")),
            ({NOTE + ".note_id": False}, invalid("invalid_type", NOTE + ".note_id")),
            ({NOTE + ".title": None}, invalid("invalid_type", NOTE + ".title")),
        ],
    )
    for text in ["\u3000", "\u00a0"]:
        for path, target in [
            (NOTE + ".title", "scaffold.sources[0].title"),
            (RULE + ".title", "scaffold.sources[1].title"),
            (TERM + ".wording", "scaffold.term_options[0].wording"),
        ]:
            params = load_fixture("recommendation_scaffold_params.json")
            expected = load_fixture("expected_recommendation_scaffold.json")
            place(params, path, text)
            place(expected, target, text)
            checked(params, expected)


def test_draft_bounds():
    check_priorities(request_for(), bounds_cases())
    for kind in [RECOMMEND, EXPLAIN]:
        params = request_for(kind)
        for section, count in zip(params["draft"]["sections"], [3, 6, 6], strict=True):
            section["statements"] *= count
            for item in section["statements"]:
                item["text"] = "🍃" * 300
        completed(params)
        for i in [1, 2]:
            path = f"draft.sections[{i}].statements"
            changed = copy.deepcopy(params)
            changed["draft"]["sections"][i]["statements"].append(
                {"text": "Extra", "cites": ["Data"]}
            )
            checked(changed, error(LARGE, "too_many_statements", path))
    params = request_for()
    params["draft"]["term_ids"] = []
    completed(params)
    ids = ["a" * 64] + [f"Item{i}" for i in range(5)]
    params["product_notes"].extend(note(key) for key in ids)
    params["authorized_terms"] = [term(key) for key in ids]
    place(params, CITES, ids)
    place(params, TERMS, ids)
    completed(params)
    for path, reason in [(CITES, "cite_too_long"), (TERMS, "term_id_too_long")]:
        for index in [0, 5]:
            changed = copy.deepcopy(params)
            position = f"{path}[{index}]"
            place(changed, position, "a" * 65)
            checked(changed, error(LARGE, reason, position))
    for size in [1, 64]:
        params = request_for()
        place(params, "draft.sections[0].section_id", "b" * size)
        checked(params, NO_SECTIONS)
    for paths, reason in [
        (
            ["draft.sections[0].section_id", "draft.sections[1].section_id"],
            "section_id_too_long",
        ),
        ([CITES + "[0]", SECOND + ".cites[0]"], "cite_too_long"),
        ([TERMS + "[0]", TERMS + "[1]"], "term_id_too_long"),
    ]:
        params = request_for()
        params["draft"]["term_ids"] = ["Offer", "Unknown"]
        check_priorities(
            params, [({path: "c" * 65}, error(LARGE, reason, path)) for path in paths]
        )
    for path, value in [
        ("draft.sections", "b" * 301),
        ("draft.sections[0]", [{}] * 7),
        ("draft.sections[0].statements", "b" * 301),
        (FIRST, [{}] * 8),
        (TEXT, ["test"] * 301),
        (CITES, "a" * 100),
        (TERMS, {}),
        ("draft.sections[2].section_id", [True] * 65),
        (CITES + "[0]", ["x"] * 65),
        (TERMS + "[0]", [{}] * 65),
    ]:
        params = request_for()
        params["draft"]["term_ids"] = ["Offer"]
        place(params, path, value)
        checked(params, shape(path))
    check_priorities(
        request_for(),
        [
            ({TEXT: "z" * 301}, error(LARGE, "text_too_long", TEXT)),
            ({"draft.extra": {"sections": [None] * 8}}, shape("draft.extra")),
            ({CITES: ["Missing"]}, error(CITATION, "unknown_source", CITES + "[0]")),
        ],
    )
    for text, draft_ref in [
        ("\u3000", "RD-0062ae45770c106c"),
        ("\u00a0", "RD-8995f60b9fed178e"),
    ]:
        params = load_fixture("recommendation_draft_pending_params.json")
        expected = load_fixture("expected_recommendation_draft_pending.json")
        statement = params["draft"]["sections"][0]["statements"][0]
        expected["draft_text"] = expected["draft_text"].replace(statement["text"], text)
        expected["draft_reference"] = draft_ref
        statement["text"] = text
        checked(params, expected)


def test_draft_structure():
    check_priorities(request_for(), structure_cases())
    for path in ["draft.sections[0].section_id", CITES + "[0]", TERMS + "[0]"]:
        for value in ["", None, True, 5]:
            params = request_for()
            params["draft"]["term_ids"] = ["Offer"]
            place(params, path, value)
            checked(params, shape(path))
    for path in ["draft", "draft.sections[0]", FIRST]:
        params = request_for()
        place(params, path + ".extra", {"statements": [{}] * 7})
        checked(params, shape(path + ".extra"))
    for path in [
        "draft.sections",
        "draft.sections[0].statements",
        "draft.sections[0].section_id",
        TEXT,
        CITES,
    ]:
        params = request_for()
        draft = params["draft"]
        section = draft["sections"][0]
        statement = section["statements"][0]
        del (
            draft
            if path == "draft.sections"
            else statement if path in [TEXT, CITES] else section
        )[path.split(".")[-1]]
        checked(params, shape(path))
    for kind in [EXPLAIN, RECOMMEND]:
        params = request_for(kind)
        completed(params)
        params["draft"]["sections"].reverse()
        checked(params, NO_SECTIONS)
        for i in range(3):
            params = request_for(kind)
            path = f"draft.sections[{i}].statements"
            place(params, path, [])
            checked(params, error(MISMATCH, "statement_count", path))
            count = 4 if i == 0 else 7
            place(params, path, [{"text": "Text", "cites": ["Data"]}] * count)
            checked(
                params,
                (
                    error(MISMATCH, "statement_count", path)
                    if not i
                    else error(LARGE, "too_many_statements", path)
                ),
            )
    for text in [
        "",
        "  ",
        "[",
        "a]",
        "\ud800",
        "\udfff",
        "\n",
        "a\x00",
        "a\x1f",
        "a\x7f",
        "a\x9f",
    ]:
        params = request_for()
        place(params, TEXT, text)
        checked(params, error(MISMATCH, "invalid_text", TEXT))
    for text in ["a", "~", "\xa0", " safe "]:
        params = request_for()
        place(params, TEXT, text)
        completed(params)


def test_citations():
    params = request_for()
    params["product_notes"].append(note("Other", "Spare", []))
    params["compliance_references"].extend(
        [reference("Vertical", ["Office"]), reference("Scope", uses=["Cooling"])]
    )
    for name in ["Other", "Vertical", "Scope"]:
        check_priorities(
            params,
            [
                (
                    {CITES: [name, "Missing"]},
                    error(CITATION, "source_not_allowed", CITES + "[0]"),
                ),
                (
                    {CITES: ["Rule", "Missing"]},
                    error(CITATION, "unknown_source", CITES + "[1]"),
                ),
            ],
        )
        place(params, CITES, ["Missing", name])
        checked(params, error(CITATION, "unknown_source", CITES + "[0]"))
        place(params, CITES, [name])
        checked(params, error(CITATION, "source_not_allowed", CITES + "[0]"))
    check_priorities(
        request_for(),
        [
            (
                {SECOND + ".cites": ["Rule"]},
                error(CITATION, "source_not_allowed", SECOND + ".cites[0]"),
            ),
            (
                {THIRD + ".cites": ["Data"]},
                error(CITATION, "source_not_allowed", THIRD + ".cites[0]"),
            ),
        ],
    )
    params = request_for()
    place(params, CITES, ["Rule", "Data"])
    params["draft"]["sections"][0]["statements"].append(
        {"text": "More", "cites": ["Rule"]}
    )
    completed(params)


@pytest.mark.parametrize("sign", list("$¢£¤¥₩€₹₽"))
def test_terms(sign):
    params = request_for(EXPLAIN)
    params["product_notes"].append(note("Spare", "Else"))
    params["authorized_terms"].extend(
        [term("Other", "Else"), dict(term("Rate"), wording=sign + "50 per order")]
    )
    result = completed(params)
    assert "Commercial terms" not in result["draft_text"]
    place(params, TERMS, ["Rate", "Offer"])
    result = completed(params)
    assert (
        "\nCommercial terms\n- "
        + sign
        + "50 per order [term:Rate]\n- Fixed terms. [term:Offer]\n"
        in result["draft_text"]
    )
    check_priorities(
        params,
        [
            (
                {TERMS: ["Unknown", "Other"]},
                error(UNAUTHORIZED, "unknown_term", TERMS + "[0]"),
            ),
            (
                {TERMS: ["Offer", "Other"]},
                error(UNAUTHORIZED, "term_not_admitted", TERMS + "[1]"),
            ),
            ({TEXT: "Price " + sign}, error(UNAUTHORIZED, "currency_sign", TEXT)),
            (
                {SECOND + ".text": sign},
                error(UNAUTHORIZED, "currency_sign", SECOND + ".text"),
            ),
        ],
    )


FIGURE_CASES = [
    ["5,0000", "5,0000", ["5", "0"], "unsupported_number", {}],
    ["5,0000", "Circulator data", ["5", "0"], "unsupported_number", {}],
    ["approx.5,0000", "approx.5,0000", ["5", "0"], "unsupported_number", {}],
    ["approx.5,0000", "Circulator data", ["5", "0"], "unsupported_number", {}],
    ["1,0000", "1,0000", ["1", "0"], "unsupported_number", {}],
    ["1,0000", "Circulator data", ["1", "0"], "unsupported_number", {}],
    ["approx.1,0000", "approx.1,0000", ["1", "0"], "unsupported_number", {}],
    ["approx.1,0000", "Circulator data", ["1", "0"], "unsupported_number", {}],
    ["6.0.0", "6.0.0", ["6", "0"], "unsupported_number", {}],
    ["6.0.0", "Circulator data", ["6", "0"], "unsupported_number", {}],
    ["approx.6.0.0", "approx.6.0.0", ["6", "0"], "unsupported_number", {}],
    ["approx.6.0.0", "Circulator data", ["6", "0"], "unsupported_number", {}],
    ["12.50.00", "12.50.00", ["12", "50", "0"], "unsupported_number", {}],
    ["12.50.00", "Circulator data", ["12", "50", "0"], "unsupported_number", {}],
    ["approx.12.50.00", "approx.12.50.00", ["12", "50", "0"], "unsupported_number", {}],
    ["approx.12.50.00", "Circulator data", ["12", "50", "0"], "unsupported_number", {}],
    ["1,,000", "1,,000", ["1", "1000"], "unsupported_number", {}],
    ["1,,000", "Circulator data", ["1", "1000"], "unsupported_number", {}],
    ["approx.1,,000", "approx.1,,000", ["1", "1000"], "unsupported_number", {}],
    ["approx.1,,000", "Circulator data", ["1", "1000"], "unsupported_number", {}],
    ["12..50", "12..50", ["12", "50"], "unsupported_number", {}],
    ["12..50", "Circulator data", ["12", "50"], "unsupported_number", {}],
    ["approx.12..50", "approx.12..50", ["12", "50"], "unsupported_number", {}],
    ["approx.12..50", "Circulator data", ["12", "50"], "unsupported_number", {}],
    ["12345,678", "12345,678", ["12345", "678"], "unsupported_number", {}],
    ["12345,678", "Circulator data", ["12345", "678"], "unsupported_number", {}],
    [
        "approx.12345,678",
        "approx.12345,678",
        ["12345", "678"],
        "unsupported_number",
        {},
    ],
    ["approx.12345,678", "Circulator data", ["12345", "678"], "unsupported_number", {}],
    ["5,,000", "5,,000", ["5", "0", "5000"], "unsupported_number", {}],
    ["5,,000", "Circulator data", ["5", "0", "5000"], "unsupported_number", {}],
    ["approx.5,,000", "approx.5,,000", ["5", "0", "5000"], "unsupported_number", {}],
    ["approx.5,,000", "Circulator data", ["5", "0", "5000"], "unsupported_number", {}],
    [".5", "Circulator data", ["0.5"], "", {}],
    [".5", "Circulator data", ["5"], "unsupported_number", {}],
    ["Result .5", "Circulator data", ["0.5"], "", {}],
    ["Result .5", "Circulator data", ["5"], "unsupported_number", {}],
    ["(.5)", "Circulator data", ["0.5"], "", {}],
    ["(.5)", "Circulator data", ["5"], "unsupported_number", {}],
    ["-.5", "Circulator data", ["0.5"], "", {}],
    ["-.5", "Circulator data", ["5"], "unsupported_number", {}],
    ["0.5", ".5", [], "", {}],
    ["5", ".5", [], "unsupported_number", {}],
    ["5", "Valve.5", [], "", {}],
    ["v2.5", "v2.5", [], "", {}],
    ["v2.5", "2.5", ["2.5", "6", "0", "5", "2027"], "unsupported_token", {}],
    ["v6.0.0", "v6.0.0", [], "", {}],
    ["v6.0.0", "6.0.0", ["2.5", "6", "0", "5", "2027"], "unsupported_token", {}],
    ["FY2027,000", "FY2027,000", [], "", {}],
    [
        "FY2027,000",
        "Y2027,000",
        ["2.5", "6", "0", "5", "2027"],
        "unsupported_token",
        {},
    ],
    ["v2..5", "v2..5", [], "", {}],
    ["v2..5", "2..5", ["2.5", "6", "0", "5", "2027"], "unsupported_token", {}],
    ["v2,,5", "v2,,5", [], "", {}],
    ["v2,,5", "2,,5", ["2.5", "6", "0", "5", "2027"], "unsupported_token", {}],
    ["8a4.5.6", "8a4.5.6", [], "", {}],
    ["8a4.5.6", "a4.5.6", ["2.5", "6", "0", "5", "2027"], "unsupported_token", {}],
    ["a2,3.4", "a2,3.4", [], "", {}],
    ["a2,3.4", "2,3.4", ["2.5", "6", "0", "5", "2027"], "unsupported_token", {}],
    ["8,000.", "Circulator data", ["8000"], "", {}],
    ["8,000,", "Circulator data", ["8000"], "", {}],
    ["1,500-2,000", "Circulator data", ["1500", "2000"], "", {}],
    ["1,500-2,000", "Circulator data", ["1500"], "unsupported_number", {}],
    ["1,500--2,000", "Circulator data", ["1500", "2000"], "", {}],
    ["1,500--2,000", "Circulator data", ["1500"], "unsupported_number", {}],
    ["No.1,500", "Circulator data", ["1500.00"], "", {}],
    ["No.1,500", "Circulator data", ["1", "500"], "unsupported_number", {}],
    ["Q1,Q2", "Q1 Q2", [], "", {}],
    ["Q1,Q2", "Q1", [], "unsupported_token", {}],
    ["Q1.Q2", "Q1 Q2", [], "", {}],
    ["Q1.Q2", "Q1", [], "unsupported_token", {}],
    ["Q1,,Q2", "Q1 Q2", [], "", {}],
    ["Q1,,Q2", "Q1", [], "unsupported_token", {}],
    ["Q1..Q2", "Q1 Q2", [], "", {}],
    ["Q1..Q2", "Q1", [], "unsupported_token", {}],
    ["Q1-Q2", "Q1 Q2", [], "", {}],
    ["Q1-Q2", "Q1", [], "unsupported_token", {}],
    ["Q1--Q2", "Q1 Q2", [], "", {}],
    ["Q1--Q2", "Q1", [], "unsupported_token", {}],
    ["Q1.,Q2", "Q1 Q2", [], "", {}],
    ["Q1.,Q2", "Q1", [], "unsupported_token", {}],
    ["A40", "Circulator data", [], "", {"customer_question.question_id": "A40"}],
    ["A40", "Circulator data", [], "unsupported_token", {}],
    ["2027-01", "Edition 2027", ["1"], "", {}],
    [
        "2027-01",
        "Edition 2027",
        [],
        "",
        {
            "compliance_references[0].figures": [
                {"figure_id": "Rate", "value": "1", "unit": "W"}
            ],
            "draft.sections[0].statements[0].cites": ["Data", "Rule"],
        },
    ],
    ["2027-01", "Edition 2027", [], "unsupported_number", {}],
    ["2027-01", "Circulator data", ["131", "48.5"], "unsupported_number", {}],
    ["2027-01", "Edition 2027", ["1"], "", {"operator_profile.operator_id": "2027-01"}],
    [
        "2027-01",
        "Edition 2027",
        [],
        "",
        {
            "operator_profile.operator_id": "2027-01",
            "compliance_references[0].figures": [
                {"figure_id": "Rate", "value": "1", "unit": "W"}
            ],
            "draft.sections[0].statements[0].cites": ["Data", "Rule"],
        },
    ],
    [
        "2027-01",
        "Edition 2027",
        [],
        "unsupported_number",
        {"operator_profile.operator_id": "2027-01"},
    ],
    [
        "2027-01",
        "Circulator data",
        ["131", "48.5"],
        "unsupported_number",
        {"operator_profile.operator_id": "2027-01"},
    ],
    ["twelve", "TwElVE", [], "", {}],
    ["twelve", "Circulator data", [], "unsupported_number_word", {}],
    ["Twelve", "TwElVE", [], "", {}],
    ["Twelve", "Circulator data", [], "unsupported_number_word", {}],
    ["doubled", "DoUbled", [], "", {}],
    ["doubled", "Circulator data", [], "unsupported_number_word", {}],
    ["tWeLvE", "TwElVE", [], "", {}],
    ["tWeLvE", "Circulator data", [], "unsupported_number_word", {}],
    ["notes.TwELve", "TwElVE", [], "", {}],
    ["notes.TwELve", "Circulator data", [], "unsupported_number_word", {}],
    ["unit-DOUBLED", "DoUbled", [], "", {}],
    ["unit-DOUBLED", "Circulator data", [], "unsupported_number_word", {}],
    ["unit,DoubleD", "DoUbled", [], "", {}],
    ["unit,DoubleD", "Circulator data", [], "unsupported_number_word", {}],
    ["TWO", "Circulator data", [], "unsupported_number_word", {}],
    ["two", "TWO", [], "", {}],
    ["THREE", "Circulator data", [], "unsupported_number_word", {}],
    ["three", "THREE", [], "", {}],
    ["FOUR", "Circulator data", [], "unsupported_number_word", {}],
    ["four", "FOUR", [], "", {}],
    ["FIVE", "Circulator data", [], "unsupported_number_word", {}],
    ["five", "FIVE", [], "", {}],
    ["SIX", "Circulator data", [], "unsupported_number_word", {}],
    ["six", "SIX", [], "", {}],
    ["SEVEN", "Circulator data", [], "unsupported_number_word", {}],
    ["seven", "SEVEN", [], "", {}],
    ["EIGHT", "Circulator data", [], "unsupported_number_word", {}],
    ["eight", "EIGHT", [], "", {}],
    ["NINE", "Circulator data", [], "unsupported_number_word", {}],
    ["nine", "NINE", [], "", {}],
    ["TEN", "Circulator data", [], "unsupported_number_word", {}],
    ["ten", "TEN", [], "", {}],
    ["ELEVEN", "Circulator data", [], "unsupported_number_word", {}],
    ["eleven", "ELEVEN", [], "", {}],
    ["TWELVE", "Circulator data", [], "unsupported_number_word", {}],
    ["twelve", "TWELVE", [], "", {}],
    ["THIRTEEN", "Circulator data", [], "unsupported_number_word", {}],
    ["thirteen", "THIRTEEN", [], "", {}],
    ["FOURTEEN", "Circulator data", [], "unsupported_number_word", {}],
    ["fourteen", "FOURTEEN", [], "", {}],
    ["FIFTEEN", "Circulator data", [], "unsupported_number_word", {}],
    ["fifteen", "FIFTEEN", [], "", {}],
    ["SIXTEEN", "Circulator data", [], "unsupported_number_word", {}],
    ["sixteen", "SIXTEEN", [], "", {}],
    ["SEVENTEEN", "Circulator data", [], "unsupported_number_word", {}],
    ["seventeen", "SEVENTEEN", [], "", {}],
    ["EIGHTEEN", "Circulator data", [], "unsupported_number_word", {}],
    ["eighteen", "EIGHTEEN", [], "", {}],
    ["NINETEEN", "Circulator data", [], "unsupported_number_word", {}],
    ["nineteen", "NINETEEN", [], "", {}],
    ["TWENTY", "Circulator data", [], "unsupported_number_word", {}],
    ["twenty", "TWENTY", [], "", {}],
    ["THIRTY", "Circulator data", [], "unsupported_number_word", {}],
    ["thirty", "THIRTY", [], "", {}],
    ["FORTY", "Circulator data", [], "unsupported_number_word", {}],
    ["forty", "FORTY", [], "", {}],
    ["FIFTY", "Circulator data", [], "unsupported_number_word", {}],
    ["fifty", "FIFTY", [], "", {}],
    ["SIXTY", "Circulator data", [], "unsupported_number_word", {}],
    ["sixty", "SIXTY", [], "", {}],
    ["SEVENTY", "Circulator data", [], "unsupported_number_word", {}],
    ["seventy", "SEVENTY", [], "", {}],
    ["EIGHTY", "Circulator data", [], "unsupported_number_word", {}],
    ["eighty", "EIGHTY", [], "", {}],
    ["NINETY", "Circulator data", [], "unsupported_number_word", {}],
    ["ninety", "NINETY", [], "", {}],
    ["HUNDRED", "Circulator data", [], "unsupported_number_word", {}],
    ["hundred", "HUNDRED", [], "", {}],
    ["THOUSAND", "Circulator data", [], "unsupported_number_word", {}],
    ["thousand", "THOUSAND", [], "", {}],
    ["MILLION", "Circulator data", [], "unsupported_number_word", {}],
    ["million", "MILLION", [], "", {}],
    ["BILLION", "Circulator data", [], "unsupported_number_word", {}],
    ["billion", "BILLION", [], "", {}],
    ["TRILLION", "Circulator data", [], "unsupported_number_word", {}],
    ["trillion", "TRILLION", [], "", {}],
    ["DOUBLE", "Circulator data", [], "unsupported_number_word", {}],
    ["double", "DOUBLE", [], "", {}],
    ["TWICE", "Circulator data", [], "unsupported_number_word", {}],
    ["twice", "TWICE", [], "", {}],
    ["TRIPLE", "Circulator data", [], "unsupported_number_word", {}],
    ["triple", "TRIPLE", [], "", {}],
    ["DOUBLED", "Circulator data", [], "unsupported_number_word", {}],
    ["doubled", "DOUBLED", [], "", {}],
    ["TRIPLED", "Circulator data", [], "unsupported_number_word", {}],
    ["tripled", "TRIPLED", [], "", {}],
    ["HALVED", "Circulator data", [], "unsupported_number_word", {}],
    ["halved", "HALVED", [], "", {}],
    ["one", "Circulator data", [], "", {}],
    ["twentyone", "Circulator data", [], "", {}],
    ["doublEdUp", "Circulator data", [], "", {}],
    ["ſix", "Circulator data", [], "", {}],
    ["fıve", "Circulator data", [], "", {}],
    [
        "twelve",
        "Circulator data",
        [],
        "unsupported_number_word",
        {"operator_profile.operator_id": "twelve"},
    ],
    ["twelve", "Twelve", [], "", {"operator_profile.operator_id": "twelve"}],
    [
        "4050",
        "Circulator data",
        [],
        "unsupported_number",
        {"customer_question.question_id": "4050"},
    ],
    [
        "4050",
        "Circulator data",
        ["4050"],
        "",
        {"customer_question.question_id": "4050"},
    ],
    [
        "42",
        "Circulator data",
        [],
        "unsupported_number",
        {
            "compliance_references[0].figures": [
                {"figure_id": "Rate", "value": "42", "unit": "W"}
            ]
        },
    ],
    ["0.20 1,500", "Circulator data", ["0.2", "1500.00"], "", {}],
    [
        "00000.000 00000050 -1,234,000.1000",
        "Circulator data",
        ["0", "50", "1234000.1"],
        "",
        {},
    ],
    ["0.20 1,500", "Index 0.2 No.1500.00", [], "", {}],
    ["1500", "1,500-2,000", [], "", {}],
    ["0000.20", "000.2000", [], "", {}],
    ["３", "Circulator data", [], "non_ascii_digit", {}],
    ["٣", "Circulator data", [], "non_ascii_digit", {}],
    ["३", "Circulator data", [], "non_ascii_digit", {}],
    ["100 ３", "Circulator data", [], "non_ascii_digit", {}],
    ["²", "Circulator data", [], "", {}],
    ["①", "Circulator data", [], "", {}],
    ["½", "Circulator data", [], "", {}],
    ["Ⅵ", "Circulator data", [], "", {}],
    ["五", "Circulator data", [], "", {}],
    ["5M", "5M", [], "", {}],
    ["5M", "Circulator data", [], "unsupported_token", {}],
    ["3x", "3x", [], "", {}],
    ["3x", "Circulator data", [], "unsupported_token", {}],
    ["Q4", "Q4", [], "", {}],
    ["Q4", "Circulator data", [], "unsupported_token", {}],
    ["FY2027", "FY2027", [], "", {}],
    ["FY2027", "Circulator data", [], "unsupported_token", {}],
    ["48200units", "48200units", [], "", {}],
    ["48200units", "Circulator data", [], "unsupported_token", {}],
    ["8e3", "8e3", [], "", {}],
    ["8e3", "Circulator data", [], "unsupported_token", {}],
    ["_4", "_4", [], "", {}],
    ["_4", "Circulator data", [], "unsupported_token", {}],
    ["X9", "X9", [], "", {}],
    ["X9", "Circulator data", [], "unsupported_token", {}],
    ["Q4-X9", "Q4-X9", [], "", {}],
    ["Q4-X9", "Circulator data", [], "unsupported_token", {}],
    ["H9", "Circulator data", [], "", {"operator_profile.operator_id": "H9"}],
    ["6_", "Circulator data", [], "", {"operator_profile.operator_id": "6_"}],
    [
        "FY2027-36",
        "Circulator data",
        [],
        "",
        {"operator_profile.operator_id": "FY2027-36"},
    ],
    ["_7-45", "Circulator data", [], "", {"operator_profile.operator_id": "_7-45"}],
    ["9-7h", "Circulator data", [], "", {"operator_profile.operator_id": "9-7h"}],
    ["twenty-five", "Circulator data", [], "unsupported_number_word", {}],
    [
        "twenty-five",
        "Circulator data",
        [],
        "",
        {"operator_profile.operator_id": "twenty-five"},
    ],
    ["Q4", "q4", [], "unsupported_token", {}],
    ["12 Q4", "Circulator data", [], "unsupported_number", {}],
    ["Q4 12", "Circulator data", [], "unsupported_token", {}],
    ["No.5", "Circulator data", ["0.5"], "unsupported_number", {}],
    ["No,.5", "Circulator data", ["0.5"], "", {}],
    ["5..7", "Circulator data", ["5", "7", "5.7"], "unsupported_number", {}],
    ["FY2027,000 400", "FY2027,000", [], "unsupported_number", {}],
]


@pytest.mark.parametrize("probe,title,values,reason,changes", FIGURE_CASES)
def test_figure_rule(probe, title, values, reason, changes):
    params = request_for()
    source = params["product_notes"][0]
    source["title"] = title
    source["figures"] = [figure(value, f"Rate{i}") for i, value in enumerate(values)]
    for path, value in changes.items():
        place(params, path, value)
    place(params, TEXT, probe)
    if reason:
        checked(params, error(UNSUPPORTED, reason, TEXT))
    else:
        completed(params)


def test_figure_rule_in_reading_order():
    check_priorities(
        request_for(),
        [
            ({TEXT: "A40"}, error(UNSUPPORTED, "unsupported_token", TEXT)),
            (
                {SECOND + ".text": "four"},
                error(UNSUPPORTED, "unsupported_number_word", SECOND + ".text"),
            ),
            (
                {THIRD + ".text": "３"},
                error(UNSUPPORTED, "non_ascii_digit", THIRD + ".text"),
            ),
        ],
    )
    params = request_for()
    params["draft"]["sections"][0]["statements"].append(
        {"text": "5", "cites": ["Data"]}
    )
    place(params, TEXT, "six")
    checked(params, error(UNSUPPORTED, "unsupported_number_word", TEXT))
    place(params, TEXT, "Ready")
    checked(
        params,
        error(
            UNSUPPORTED, "unsupported_number", "draft.sections[0].statements[1].text"
        ),
    )


def test_figure_rule_quotations():
    completed(request_for())
    body = (BUNDLE / "instructions.md").read_text(encoding="utf-8")
    for pattern, expected in [
        (skill.WORD, r"[A-Za-z0-9_]+([-.,]+[A-Za-z0-9_]+)*"),
        (skill.GROUPED, r"[0-9]{1,3}(,[0-9]{3})+(\.[0-9]+)?"),
        (skill.PLAIN, r"[0-9]+(\.[0-9]+)?"),
    ]:
        assert pattern.pattern == expected
        assert chr(96) + expected + chr(96) in body
        assert pattern.flags & re.ASCII


def test_figure_rule_identifier_sources():
    params = request_for(EXPLAIN)
    params["operator_profile"] = {
        "operator_id": "A41",
        "specialist_ref": "A42",
        "max_depth": "basic",
    }
    params.update(use_case="A43", vertical="A44", product_id="A45")
    params["product_notes"] = [
        note("Data", "A45", ["A46"], ["A47"]),
        note("A48", "A49", [], ["A50"]),
    ]
    params["product_notes"][1]["figures"] = [figure("123", "A51")]
    params["compliance_references"] = [reference("A46", ["A52"], ["A53"])]
    params["compliance_references"][0]["figures"] = [figure("678", "A54")]
    params["authorized_terms"] = [term("A55", "A49")]
    params["customer_question"]["question_id"] = "A40"
    for i in range(40, 56):
        place(params, TEXT, f"A{i}")
        completed(params)
    place(params, TEXT, "123")
    checked(params, error(UNSUPPORTED, "unsupported_number", TEXT))


def test_template_invariant():
    for source, target in EXAMPLES[:VALID]:
        params = load_fixture(source)
        assert completed(params) == load_fixture(target)
    for wording in ["1.2.0", "2025,2026", "approx.5,0000", "v6.0.0"]:
        params = request_for()
        params["customer_question"]["question_id"] = "2027-0100"
        params["vertical"] = "2030-09"
        params["authorized_terms"][0]["wording"] = wording
        params["product_notes"][0]["title"] = wording
        params["draft"]["term_ids"] = ["Offer"]
        result = completed(params)
        assert "\n- " + wording + " [term:Offer]\n" in result["draft_text"]
        if wording != "v6.0.0":
            place(params, TEXT, wording)
            checked(params, error(UNSUPPORTED, "unsupported_number", TEXT))
    for path in [NOTE + ".title", RULE + ".title", TERM + ".wording"]:
        params = request_for()
        place(params, path, "Model ９")
        checked(params, invalid("invalid_value", path))


def test_first_caveat_states_checked_scope():
    for kind in [RECOMMEND, EXPLAIN]:
        for depth in ["basic", "advanced"]:
            for draft in [False, True]:
                params = request_for(kind, draft)
                params["customer_question"].update(question_id="A40", depth=depth)
                params["product_notes"][0].update(
                    title="Twelve models 110 A70", figures=[figure("18")]
                )
                if draft:
                    place(params, TEXT, "A40 A70 TWELVE 110 18")
                    result = completed(params)
                    assert (
                        result["draft_text"]
                        .split("\nNotes\n")[1]
                        .split("\n")[0]
                        .encode()
                        == ("- " + CAVEATS[0]).encode()
                    )
                else:
                    assert (
                        completed(params)["scaffold"]["required_caveats"][0].encode()
                        == CAVEATS[0].encode()
                    )
    for value, reason in [
        ("2000", "unsupported_number"),
        ("twelve", "unsupported_number_word"),
    ]:
        params = request_for()
        params["operator_profile"]["operator_id"] = value
        place(params, TEXT, value)
        checked(params, error(UNSUPPORTED, reason, TEXT))


@pytest.mark.parametrize("kind", [RECOMMEND, EXPLAIN])
@pytest.mark.parametrize("include_use", [False, True])
@pytest.mark.parametrize("vertical", [False, True])
@pytest.mark.parametrize("terms", [False, True])
def test_draft_text_template(kind, include_use, vertical, terms):
    params = request_for(kind)
    if include_use:
        params["use_case"] = "Heating" if kind == EXPLAIN else "HeatingMain"
        params["product_notes"][0]["use_cases"] = [params["use_case"]]
        params["compliance_references"][0]["use_cases"] = [params["use_case"]]
    if vertical:
        params["vertical"] = "Office"
    if terms:
        params["authorized_terms"].append(
            dict(term("Next"), wording="  Fixed at €3.50.  ")
        )
        params["draft"]["term_ids"] = ["Next", "Offer"]
    place(params, CITES, ["Rule", "Data"])
    place(params, TEXT, "  Ready for review.  ")
    result = completed(params)
    assert not result["draft_text"].endswith("\n")


def test_draft_reference():
    params = load_fixture("recommendation_draft_pending_params.json")
    for word, reference_value in [
        ("suits", "RD-3d6ca731574771e4"),
        ("Suits", "RD-73b8415f33fbfa98"),
        ("süits", "RD-7eb62741d3ca6085"),
    ]:
        changed = copy.deepcopy(params)
        item = changed["draft"]["sections"][0]["statements"][0]
        item["text"] = item["text"].replace("suits", word)
        assert completed(changed)["draft_reference"] == reference_value


def test_approval_states():
    params = request_for()
    pending = completed(params)
    assert pending["approval_state"] == "pending_operator_approval"
    assert pending["approver_ref"] is None
    assert pending["send_ready"] is False
    for decision, state, ready in [
        ("approve", "approved", True),
        ("reject", "rejected", False),
    ]:
        params["approval"] = dict(STALE, decision=decision)
        checked(params, WRONG_REFERENCE)
        params["approval"]["draft_reference"] = pending["draft_reference"]
        checked(
            params,
            dict(
                pending, approval_state=state, send_ready=ready, approver_ref="Reviewer"
            ),
        )
        changed = copy.deepcopy(params)
        place(changed, TEXT, "Changed.")
        checked(changed, WRONG_REFERENCE)


def test_question_text_not_read():
    for draft in [True, False]:
        params = request_for(draft=draft)
        first = completed(params)
        params["customer_question"]["text"] = "Confidential\nText ３ [] $900"
        second = completed(params)
        assert first == second
        for text in ["Which settings?", "Confidential"]:
            assert text not in json.dumps(first)
        for text in [" \n ", "\tHidden", "Hidden\ud800"]:
            params["customer_question"]["text"] = text
            checked(params, invalid("invalid_value", "customer_question.text"))
    for text in ["\u3000", "\u00a0"]:
        params = load_fixture("recommendation_scaffold_params.json")
        params["customer_question"]["text"] = text
        checked(params, load_fixture("expected_recommendation_scaffold.json"))


def test_detail_no_echo():
    for path, value, expected in [
        (TEXT, "Private 3200", error(UNSUPPORTED, "unsupported_number", TEXT)),
        (TEXT, "Private [text]", error(MISMATCH, "invalid_text", TEXT)),
        (CITES, ["Confidential"], error(CITATION, "unknown_source", CITES + "[0]")),
        (TERMS, ["Commercial"], error(UNAUTHORIZED, "unknown_term", TERMS + "[0]")),
        (TERM + ".wording", "Private\n", invalid("invalid_value", TERM + ".wording")),
        ("unknown", "Private", invalid("unknown_key", "unknown")),
    ]:
        params = request_for()
        place(params, path, value)
        checked(params, expected)
