import ast
import copy
import decimal
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import jsonschema
import pytest
import yaml

from skill_assay.core.loader import SkillLoader

from . import skill as runtime

ROOT = Path(__file__).parent
FIXTURES = Path(__file__).parent / "fixtures"
SKILL = runtime.CustomerInquiryTriageReplyDrafterSkill()
SKILL_ID = "customer_support/customer_inquiry_triage_reply_drafter"
PAIRS = (
    ("general_question_triage_params.json", "expected_general_question_triage.json"),
    ("legal_question_referred_params.json", "expected_legal_question_referred.json"),
    (
        "unsettled_discrepancy_escalated_params.json",
        "expected_unsettled_discrepancy_escalated.json",
    ),
    (
        "approved_complaint_with_earlier_case_params.json",
        "expected_approved_complaint_with_earlier_case.json",
    ),
    ("check_without_review_params.json", "expected_check_without_review.json"),
    ("log_time_before_arrival_params.json", "expected_log_time_before_arrival.json"),
    ("language_outside_set_params.json", "expected_language_outside_set.json"),
    (
        "equal_discrepancy_amounts_params.json",
        "expected_equal_discrepancy_amounts.json",
    ),
    (
        "reply_to_referred_contact_params.json",
        "expected_reply_to_referred_contact.json",
    ),
    (
        "unheld_bracketed_reference_params.json",
        "expected_unheld_bracketed_reference.json",
    ),
    (
        "escalation_reply_without_case_params.json",
        "expected_escalation_reply_without_case.json",
    ),
    ("amount_not_admitted_params.json", "expected_amount_not_admitted.json"),
    (
        "language_and_amounts_both_wrong_params.json",
        "expected_language_and_amounts_both_wrong.json",
    ),
)
ISSUER = {
    "name": "Masa",
    "email": "masa88keith@gmail.com",
    "github": "mrmasa88",
    "org": "AO",
}
ECONOMIC_EFFECT = {
    "claim": "Performs the task in deterministic code instead of LLM generation, reducing \
LLM token consumption.",
    "baseline_task": "The same task performed by an LLM agent without this skill (prompt-only).",
    "metric": "LLM tokens (input + output) per task run.",
    "method": "Run the skill's reference fixtures through (a) the baseline agent and (b) \
the same agent calling the skill; publish the median tokens per run for both \
and the reduction.",
}
CARD = {
    "name": "Customer Inquiry Triage Reply Drafter",
    "description": "Classifies a customer contact by fixed rules, derives its handling, case \
reference and reply language, and checks the references and figures of the \
reply that the caller's agent writes.",
    "issuer": {
        "name": "Masa",
        "email": "masa88keith@gmail.com",
        "github": "mrmasa88",
        "org": "AO",
    },
    "icon": "messages-square",
    "color": "#145b94",
    "ui_schema": {
        "type": "card",
        "fields": [
            {"key": "classification", "label": "Classification"},
            {"key": "handling_action", "label": "Handling action"},
            {"key": "drafting_permitted", "label": "Drafting permitted"},
            {"key": "reply_language", "label": "Reply language"},
            {"key": "review_state", "label": "Review state"},
        ],
    },
}
PINS = (
    ("", "Classifies a customer contact by fixed rules, derives its handling, case \
reference and reply language, and checks the references and figures of the \
reply that the caller's agent writes."),
    ("", "The skill takes one customer contact (its reference, channel, text, \
language and arrival time and, when present, the account reference, an \
earlier case reference and a reported amount discrepancy), the caller's \
declarations about it, the designated party for legal questions and the log \
time. It returns the contact's classification and handling, whether a reply \
may be drafted, the case reference of an escalation, the referral, the reply \
language, the review state and a log entry. With `triage` it also returns \
the structure a reply must follow when drafting is permitted; with \
`check_draft` it checks the references, the case reference and the figures \
of the reply written by the caller's agent, reads the reviewer's recorded \
decision, and returns the checked reply."),
    ("", "The skill is deterministic and makes no model call: `execute()` reads only \
its request and uses no network, clock, file, environment or randomness, so \
identical requests return identical results on the same Python version, \
whose Unicode database decides which characters the first step of the figure \
rule reads as decimal digits, and no returned value depends on the thread's \
decimal context or on the hash seed. The repository runs its static and \
dynamic guards over the bundle as pre-merge checks."),
    ("1. ", "It reads only the request and never changes it; it sends, forwards and \
stores nothing, and it does not wait for the reviewer's decision, which it \
takes as an input."),
    (
        "2. ",
        "It returns either a result or an error envelope with one code from a closed \
registry; an unexpected fault returns `INTERNAL_ERROR` instead of raising an \
exception.",
    ),
    (
        "3. ",
        "It refers a contact that needs legal interpretation to the designated party \
and refuses a check of any reply to such a contact.",
    ),
    ("4. ", "It returns every checked reply with the reviewer's recorded decision in \
`review_state`; a reply that fails a check returns an error, never a \
result."),
    ("- ", "The caller's agent writes the reply, in the reply language, from the \
scaffold; the skill writes no reply text, checks the reply it receives and \
fails closed at the first breach."),
    ("- ", "The caller passes the contact's text as `content`, declares whether the \
contact is a complaint and whether answering it needs legal interpretation, \
and names the designated party for legal questions."),
    ("- ", "The caller supplies the log time and, for a contact that gives no usable \
language hint, a fallback reply language."),
    ("- ", "The caller records the reviewer's decision before a `check_draft` call, \
sends the reply only after a result with `review_state` `approved` for it, \
passes a referred contact to the party named in `referral_to`, opens the \
case named in `case_reference` in its own case system and stores each log \
entry once per `entry_ref`."),
    ("- ", "The reviewer judges the reply's meaning: whether it answers the contact, \
whether it is correct and suitable for the customer, and whether it is \
written in the reply language. Passing the checks establishes none of \
these."),
    ("- ", "Not for classifying a contact by reading its text: the classification \
follows structured fields and the caller's declarations only."),
    ("- ", "Not for detecting the language of a contact or of a reply: the reply \
language follows `language` and `default_reply_language` only."),
    ("- ", "Not for writing, approving or sending a reply: the skill checks a reply \
that the caller's agent wrote and that a reviewer decides on."),
    (
        "- `triage`: ",
        "validates the contact and returns its classification, handling, case \
reference, referral, reply language and log entry, with a reply scaffold \
when drafting is permitted.",
    ),
    (
        "- `check_draft`: ",
        "does the same derivations, checks the reply and the recorded decision, and \
returns the checked reply, the review state and a log entry.",
    ),
    ("", "The request is a JSON object, and an unknown key is refused at every level. \
Booleans are JSON booleans, and every other scalar is a JSON string. Each \
pattern below must match the whole value, in ASCII, so a trailing line feed \
fails."),
    ("- ", "Reference (`contact_ref`, `account_reference`, `legal_referral_ref`, \
`reviewer_ref`): `[A-Z0-9][A-Z0-9-]{2,31}`, 3 to 32 characters."),
    (
        "- ",
        "Case reference (`prior_case_reference`): `[A-Z0-9][A-Z0-9-]{2,47}`, 3 to 48 \
characters.",
    ),
    ("- ", "Language code (`language`, `default_reply_language`): `[a-z]{2,3}`, 2 or 3 \
lowercase letters."),
    ("- ", "Timestamp (`received_at`, `logged_at`): `YYYY-MM-DDThh:mm:ssZ` in ASCII \
digits, in UTC, naming a real calendar date, with the hour at most 23 and \
the minute and the second at most 59."),
    ("- ", "Date (`transaction_date`): `YYYY-MM-DD` in ASCII digits, naming a real \
calendar date."),
    ("- ", "Amount (`expected_amount`, `observed_amount`): a decimal string matching \
`(0|[1-9][0-9]{0,11})\\.[0-9]{2}`, with up to twelve integer digits, no \
leading zero and exactly two decimals."),
    ("- ", "Currency (`currency`): `[A-Z]{3}`, three capital letters."),
    ("- ", "Contact text (`content`): a string of 1 to 20,000 code points with no \
control character other than the line feed (U+0000 to U+0009, U+000B to \
U+001F and U+007F to U+009F are refused) and no unpaired surrogate, not made \
of spaces (U+0020) and line feeds only."),
    ("- ", "One-line text (each entry of `draft.paragraphs`): a string of 1 to 1,000 \
code points with no control character (U+0000 to U+001F and U+007F to \
U+009F) and no unpaired surrogate, not made of spaces (U+0020) only."),
    ("", "In both kinds of text, U+00A0, U+2028, U+2029 and every other character not \
refused above are ordinary content."),
    ("", "The fields, in the order the checks take them:"),
    ("- `action`: ", "required; `triage` or `check_draft`."),
    ("- `contact_ref`: ", "required reference of this contact."),
    ("- `account_reference`: ", "optional reference of the customer's account."),
    (
        "- `channel`: ",
        "required; `call_transcript`, `email`, `secure_message` or `web_form`.",
    ),
    (
        "- `content`: ",
        "required contact text; it is checked against its rule, read by no other \
rule and never returned.",
    ),
    (
        "- `language`: ",
        "required language code; a supported code, or `und` when the contact gives \
no usable language hint.",
    ),
    (
        "- `default_reply_language`: ",
        "optional language code, used when `language` is `und`.",
    ),
    (
        "- `prior_case_reference`: ",
        "optional case reference of an earlier case that the contact refers to.",
    ),
    ("- `received_at`: ", "required timestamp of the contact's arrival."),
    (
        "- `logged_at`: ",
        "required timestamp of the log entry, not earlier than `received_at`.",
    ),
    (
        "- `reported_discrepancy`: ",
        "optional object with exactly the keys `expected_amount` (amount), \
`observed_amount` (amount, different from `expected_amount` as a decimal \
value), `currency` (currency), `transaction_date` (date, not after the date \
of `received_at`) and `settled` (boolean, true when the mismatch has already \
been settled).",
    ),
    (
        "- `contact_kind`: ",
        "required; `question` or `complaint`, as the caller declares it.",
    ),
    (
        "- `requires_legal_interpretation`: ",
        "required boolean, as the caller declares it.",
    ),
    (
        "- `legal_referral_ref`: ",
        "required reference of the designated party for legal questions.",
    ),
    (
        "- `draft`: ",
        "the caller's reply, required with `check_draft` and refused with `triage`: \
an object with exactly the key `paragraphs`, an array of 1 to 6 one-line \
texts.",
    ),
    (
        "- `review`: ",
        "the reviewer's recorded decision, required with `check_draft` and refused \
with `triage`: an object with the key `decision` (`pending`, `approved` or \
`rejected`) and the key `reviewer_ref` (reference), which is required with \
`approved` or `rejected` and refused with `pending`.",
    ),
    ("", "A reply holds at most 6,000 code points in all (6 x 1,000); a reply over \
any bound is refused with `INVALID_REQUEST` before any reply check reads its \
content."),
    ("", "The supported reply languages are `de`, `en`, `es`, `fr`, `it` and `pt`."),
    ("", "`reply_language` is `language` when it is a supported code and \
`default_reply_language` when `language` is `und`; any other case fails with \
`UNSUPPORTED_LANGUAGE`."),
    ("", "A `default_reply_language` outside the supported set fails even when \
`language` is itself supported."),
    ("", "The skill selects the reply language from these two fields only: it does \
not read the contact text or the reply to find a language, and it does not \
check the language that a reply is written in."),
    ("", "The classification rows are tried in order, and the first row whose \
condition holds gives `classification`, `handling_action` and \
`drafting_permitted`:"),
    ("1. ", "`requires_legal_interpretation` is true: `legal_interpretation`, \
`refer_to_legal`, drafting not permitted."),
    ("2. ", "`reported_discrepancy` is present and its `settled` is false: \
`unresolved_discrepancy`, `escalate_with_case`, drafting permitted."),
    ("3. ", "`contact_kind` is `complaint`: `complaint`, `draft_reply`, drafting \
permitted."),
    ("4. ", "`reported_discrepancy` is present and its `settled` is true: \
`settled_discrepancy`, `draft_reply`, drafting permitted."),
    ("5. ", "`prior_case_reference` is present: `case_follow_up`, `draft_reply`, \
drafting permitted."),
    ("6. ", "None of the above holds: `general_inquiry`, `draft_reply`, drafting \
permitted."),
    ("", "A contact that needs legal interpretation is referred even when it reports \
an unsettled discrepancy, because row 1 comes before row 2: it gets no case \
reference, and every check of a reply to it is refused."),
    ("", "Two of the fields these rows read, `requires_legal_interpretation` and \
`contact_kind`, are the caller's declarations, and the skill does not test \
them against the contact text."),
    ("", "With a reported discrepancy, the difference is the absolute value of \
`observed_amount` minus `expected_amount`, computed exactly and written in \
the amount form, such as `12.50`."),
    ("", "Each entry of `draft.paragraphs` is a slot; the bracket and figure rules \
apply to every paragraph, and the case reference rule applies to the \
paragraphs together."),
    ("- ", "Brackets: a bracketed token is `[`, an identifier matching \
`[A-Za-z0-9][A-Za-z0-9._-]{0,63}`, and `]`; every `[` and `]` of a paragraph \
must belong to one, and every bracketed identifier must be a bracketable \
reference: `contact_ref` or, when present, `account_reference`, \
`prior_case_reference` or `case_reference`."),
    ("- ", "Case reference: with `escalate_with_case`, at least one paragraph brackets \
`case_reference`."),
    ("- ", "Figures: in each paragraph, each bracketed token, brackets \
included, is first replaced by one space, and then every run of the form \
`YYYY-MM-DD` that equals the admitted date is replaced by ten spaces; the rest \
is read in the four steps below, and a paragraph that breaks a step fails the \
reply."),
    ("1. ", "A character that Unicode classes as a decimal digit, other than ASCII `0` \
to `9` (for example a fullwidth or an Arabic-Indic digit), fails the reply."),
    ("2. ", "A token is a maximal run of ASCII letters, digits and `_`. A token that \
holds a digit and also a letter or `_` is supported only when the whole \
token is an admitted identifier."),
    ("3. ", "The words two, three, four, five, six, seven, eight, nine, ten, eleven, \
twelve, thirteen, fourteen, fifteen, sixteen, seventeen, eighteen, nineteen, \
twenty, thirty, forty, fifty, sixty, seventy, eighty, ninety, hundred, \
thousand, million, billion, trillion, double, twice, triple, doubled, \
tripled and halved are figures. Each is matched as a whole word (a maximal \
run of ASCII letters) in any mix of upper and lower case, and each of them \
fails the reply."),
    (
        "4. ",
        "Every other digit belongs to a candidate: each maximal run of ASCII digits, \
commas and points that contains a digit, read after the earlier steps. A \
comma or point that ends the run is sentence punctuation, not part of the \
candidate, so `8,000.` reads as `8,000`. A candidate is a number only when \
it is a run of digits followed by any number of groups of a comma and \
exactly three digits, and then at most one point followed by digits, or when \
it is a point followed by digits, such as `.5`; a comma after the point is \
not a comma group. Any other candidate, such as `5,0000`, `1,0000`, `6.0.0`, \
`12.50.00`, `1,,000` or `12..50`, is unsupported as a whole and is never \
read as several smaller numbers.",
    ),
    ("", "A number is supported only when, with its commas removed, it equals an \
admitted figure character for character, so `1,200.00` is supported by an \
admitted `1200.00`, while `1200` and `1,200` are not, and `.5` is never \
supported, because every admitted figure has a leading digit and two \
decimals."),
    ("", "In a run such as `v2.5`, step 2 reads the token `v2` first, which fails \
unless it is an admitted identifier, and step 4 then reads the remaining \
`.5`, which is never supported."),
    ("", "The admitted figures are `expected_amount`, `observed_amount` and their \
difference when a discrepancy is reported, and there are none otherwise; the \
admitted date is `transaction_date` when a discrepancy is reported, and \
there is none otherwise."),
    ("", "The admitted figures and the admitted date serve every paragraph of the \
reply alike."),
    ("", "The admitted identifiers are `contact_ref`, `legal_referral_ref` and, when \
present, `account_reference`, `prior_case_reference` and `case_reference`."),
    ("", "A date in a paragraph that is not the admitted date is not replaced: \
each of its digit runs is read as a number in step 4."),
    ("", "The number-word list is English: in a reply in another supported \
language, a number written in words of that language is read as a figure only \
when step 3 matches a word of the list in it, such as `six` or `million`, and \
then it fails the reply, while digits are read in every language."),
    ("", "Superscript and circled digits, single-character fractions, Roman numerals, \
CJK numerals and number words that are not on the list above are not read as \
figures; they stay with the reviewer."),
    ("- `status`: ", "`completed` for a result, or `error` for an error envelope with \
`error.code` and `error.detail`."),
    (
        "- `classification`: ",
        "`legal_interpretation`, `unresolved_discrepancy`, `complaint`, \
`settled_discrepancy`, `case_follow_up` or `general_inquiry`, by the \
classification rows.",
    ),
    (
        "- `handling_action`: ",
        "`refer_to_legal`, `escalate_with_case` or `draft_reply`, by the \
classification rows.",
    ),
    (
        "- `drafting_permitted`: ",
        "false for `legal_interpretation` and true for every other classification.",
    ),
    (
        "- `case_reference`: ",
        "with `escalate_with_case`, `CASE-`, the eight digits of the date of \
`received_at` (year, month and day), a hyphen and `contact_ref`, such as \
`CASE-20261120-CT-5521`; null with every other handling.",
    ),
    (
        "- `referral_to`: ",
        "`legal_referral_ref` with `refer_to_legal`, and null with every other \
handling.",
    ),
    ("- `reply_language`: ", "a supported code, by the language rule."),
    (
        "- `review_state`: ",
        "`no_draft` with `triage`; with `check_draft`, `awaiting_review` for the \
decision `pending`, `approved` for `approved` and `rejected` for \
`rejected`.",
    ),
    (
        "- `draft_reply`: ",
        '`""` in every `triage` result; with `check_draft`, the paragraphs in \
order, joined with two line feeds and none of their characters changed.',
    ),
    (
        "- `reply_scaffold`: ",
        'with `triage` when drafting is permitted, and null in every other result; \
in this order, `paragraph_count` (`{"min": 1, "max": 6}`), \
`paragraph_max_code_points` 1000, `bracketable_references` (`contact_ref`, \
then `account_reference`, `prior_case_reference` and `case_reference`, each \
when present), `required_references` (`[case_reference]` with \
`escalate_with_case`, an empty array otherwise), `admitted_figures` \
(`expected_amount`, `observed_amount` and the difference when a discrepancy \
is reported, an empty array otherwise) and `admitted_dates` \
(`[transaction_date]` when a discrepancy is reported, an empty array \
otherwise).',
    ),
    ("- `log_entry`: ", "one entry with every completed result, by the log rows."),
    ("", "A result of either action holds, in this order: `status`, `classification`, \
`handling_action`, `drafting_permitted`, `case_reference`, `referral_to`, \
`reply_language`, `review_state`, `draft_reply`, `reply_scaffold` and \
`log_entry`."),
    ("", "Timestamps and supplied identifiers are returned exactly as received."),
    ("", "The log rows, each giving the entry's `outcome` when its condition holds:"),
    ("1. ", "`referred_to_legal`, with `triage` for a contact classified \
`legal_interpretation`."),
    ("2. ", "`awaiting_draft`, with `triage` for every other classification."),
    ("3. ", "`awaiting_review`, with `check_draft` and the decision `pending`."),
    ("4. ", "`reply_approved`, with `check_draft` and the decision `approved`."),
    ("5. ", "`reply_rejected`, with `check_draft` and the decision `rejected`."),
    ("", "The log entry holds, in this order: `entry_ref` (`contact_ref`, a hyphen, \
the letter `E` and the number of its row, such as `CT-5521-E3`), \
`contact_ref`, `account_reference` (or null), `channel`, `received_at`, \
`logged_at`, `classification`, `handling_action`, `complaint` (true when \
`contact_kind` is `complaint`, whatever the classification), \
`case_reference` (or null), `outcome` and `reviewer_ref` (from the review, \
or null). The same request gives the same entry, so the caller can store it \
once per `entry_ref`."),
    ("", "An error envelope with a code from the error registry means the request did \
not meet the contract: correct the input rather than retry it unchanged. The \
fault code `INTERNAL_ERROR` is not a contract violation; its `detail` holds \
only `reason` and `exception`."),
    ("", 'A code from the error registry returns `{"status": "error", "error": \
{"code": CODE, "detail": {"reason": REASON, "path": PATH}}}` and no \
classification, reply or log entry; REASON is a fixed lowercase token, and \
`path` is present only when the failing value has one.'),
    ("", "`path` names the failing value by listed key names joined with `.` and \
array indexes in brackets, such as `draft.paragraphs[1]` or \
`reported_discrepancy.transaction_date`. For an unknown key, `path` names \
the object that holds it, never the key itself, and there is no `path` when \
the unknown key is at the top level or when the parameters are not an \
object."),
    ("", "In each object, an unknown key is reported before the listed keys are \
checked."),
    ("", "No detail repeats input text: `reason` is fixed and `path` is built only \
from listed key names and indexes."),
    ("", "The checks run in the order below, and the first failing check \
decides the code; nothing after it runs. Within one check, fields are taken in \
the order of the field list, the keys of an object in their listed order and \
array entries by index. `triage` runs checks 1 to 4. Each reply rule (checks 6 \
to 8) is checked over every paragraph, in order, before the next rule."),
    ("1. ", "`INVALID_REQUEST`: the parameters are not an object; `action` is absent, \
not a string or not one of the two actions; a key is unknown or missing at \
any level; a value has the wrong JSON type; an array count is outside its \
bounds; a reference, case reference, language code, amount or currency \
breaks its pattern; a contact text or a paragraph breaks its rule or its \
length; a value is outside its closed set; `draft` or `review` is absent \
with `check_draft` or present with `triage`; or `reviewer_ref` is absent \
with `approved` or `rejected`, or present with `pending`."),
    ("2. ", "`INVALID_DATE`: `received_at` or `logged_at` breaks the timestamp form or \
its ranges, or names no calendar date; `logged_at` is earlier than \
`received_at`; or `transaction_date` breaks the date form or names no \
calendar date."),
    ("3. ", "`UNSUPPORTED_LANGUAGE`: `language` is neither a supported code nor `und`; \
`language` is `und` with no `default_reply_language`; or a \
`default_reply_language` is outside the supported set."),
    ("4. ", "`INVALID_DISCREPANCY`: `expected_amount` equals `observed_amount` as \
decimal values, or `transaction_date` is after the date of `received_at`."),
    ("5. ", "`DRAFT_NOT_PERMITTED`: `check_draft` for a contact classified \
`legal_interpretation`."),
    (
        "6. ",
        "`DRAFT_UNKNOWN_REFERENCE`: a paragraph breaks the bracket rule, with a `[` \
or `]` outside a bracketed token or a bracketed identifier that is not a \
bracketable reference.",
    ),
    ("7. ", "`DRAFT_CASE_REFERENCE_MISSING`: `escalate_with_case` and no paragraph \
brackets `case_reference`."),
    ("8. ", "`DRAFT_UNSUPPORTED_FIGURE`: a paragraph breaks the figure rule."),
    ("", "The fault registry has one code, `INTERNAL_ERROR`, returned only when an \
unexpected exception escapes the checks; its `reason` is `internal_error` \
and its `exception` is the class name of that exception, with no message and \
no input text."),
    (
        "- `skill.py`: ",
        "the runtime; `execute(params)` returns a result or an error envelope.",
    ),
    (
        "- `instructions.md`: ",
        "the text that states every rule, pattern, bound and check of the skill.",
    ),
    (
        "- `schemas/`: ",
        "the request and result shapes, for documentation; the checks, their order \
and their errors are those stated in `instructions.md`, and a request that \
the request schema accepts can still be refused.",
    ),
    (
        "- `fixtures/`: ",
        "example requests with their expected results, one pair per case, and \
`card_ui_samples.json`, the result that the card shows.",
    ),
    (
        "- `manifest.yaml`: ",
        "its parameter schema gives one type and one description per top-level \
field, with `enum` on `action` only; the nested rules are checked by the \
skill itself, so every error code can be reached through hosts that validate \
parameters first.",
    ),
    ("", "The skill takes no environment variable, key or setting: everything it \
reads is in the request."),
    ("- ", "One contact per call: the skill keeps no state between calls, and \
`prior_case_reference` is its only record of an earlier case."),
    ("- ", "One currency per discrepancy: the difference is taken between the two \
amounts as given, in the one `currency` of the discrepancy, and no amount is \
converted."),
)
COPIES = (
    ("manifest.yaml", "short_description", 0),
    ("card.json", "/description", 0),
    ("skill.py", "module_docstring", 0),
    ("manifest.yaml", "description", 1),
    ("manifest.yaml", "constitution[0]", 3),
    ("manifest.yaml", "constitution[1]", 4),
    ("manifest.yaml", "constitution[2]", 5),
    ("manifest.yaml", "constitution[3]", 6),
    ("manifest.yaml", "parameters.action.description", 29),
    ("skill.py", "PARAMETERS.action.description", 29),
    ("manifest.yaml", "parameters.contact_ref.description", 30),
    ("skill.py", "PARAMETERS.contact_ref.description", 30),
    ("manifest.yaml", "parameters.account_reference.description", 31),
    ("skill.py", "PARAMETERS.account_reference.description", 31),
    ("manifest.yaml", "parameters.channel.description", 32),
    ("skill.py", "PARAMETERS.channel.description", 32),
    ("manifest.yaml", "parameters.content.description", 33),
    ("skill.py", "PARAMETERS.content.description", 33),
    ("manifest.yaml", "parameters.language.description", 34),
    ("skill.py", "PARAMETERS.language.description", 34),
    ("manifest.yaml", "parameters.default_reply_language.description", 35),
    ("skill.py", "PARAMETERS.default_reply_language.description", 35),
    ("manifest.yaml", "parameters.prior_case_reference.description", 36),
    ("skill.py", "PARAMETERS.prior_case_reference.description", 36),
    ("manifest.yaml", "parameters.received_at.description", 37),
    ("skill.py", "PARAMETERS.received_at.description", 37),
    ("manifest.yaml", "parameters.logged_at.description", 38),
    ("skill.py", "PARAMETERS.logged_at.description", 38),
    ("manifest.yaml", "parameters.reported_discrepancy.description", 39),
    ("skill.py", "PARAMETERS.reported_discrepancy.description", 39),
    ("manifest.yaml", "parameters.contact_kind.description", 40),
    ("skill.py", "PARAMETERS.contact_kind.description", 40),
    ("manifest.yaml", "parameters.requires_legal_interpretation.description", 41),
    ("skill.py", "PARAMETERS.requires_legal_interpretation.description", 41),
    ("manifest.yaml", "parameters.legal_referral_ref.description", 42),
    ("skill.py", "PARAMETERS.legal_referral_ref.description", 42),
    ("manifest.yaml", "parameters.draft.description", 43),
    ("skill.py", "PARAMETERS.draft.description", 43),
    ("manifest.yaml", "parameters.review.description", 44),
    ("skill.py", "PARAMETERS.review.description", 44),
    ("manifest.yaml", "outputs.status.description", 76),
    ("manifest.yaml", "outputs.classification.description", 77),
    ("manifest.yaml", "outputs.handling_action.description", 78),
    ("manifest.yaml", "outputs.drafting_permitted.description", 79),
    ("manifest.yaml", "outputs.case_reference.description", 80),
    ("manifest.yaml", "outputs.referral_to.description", 81),
    ("manifest.yaml", "outputs.reply_language.description", 82),
    ("manifest.yaml", "outputs.review_state.description", 83),
    ("manifest.yaml", "outputs.draft_reply.description", 84),
    ("manifest.yaml", "outputs.reply_scaffold.description", 85),
    ("manifest.yaml", "outputs.log_entry.description", 86),
    ("request.schema.json", "/description", 113),
    ("output.schema.json", "/description", 113),
)


def load_fixture(name):
    with open(FIXTURES / name, encoding="utf-8") as handle:
        return json.load(handle)


def read_json(name):
    with open(ROOT / name, encoding="utf-8") as handle:
        return json.load(handle)


with open(ROOT / "manifest.yaml", encoding="utf-8") as stream:
    MANIFEST = yaml.safe_load(stream)
REQUEST = jsonschema.Draft202012Validator(read_json("schemas/request.schema.json"))
OUTPUT = jsonschema.Draft202012Validator(read_json("schemas/output.schema.json"))


def error(code, reason, path=None):
    detail = {"reason": reason}
    if path is not None:
        detail["path"] = path
    return {"status": "error", "error": {"code": code, "detail": detail}}


def assert_result(request, expected):
    before = copy.deepcopy(request)
    actual = SKILL.execute(request)
    assert request == before
    assert actual == expected
    assert json.dumps(actual) == json.dumps(expected)
    OUTPUT.validate(actual)
    return actual


def test_general_question_triage_returns_scaffold_and_entry():
    request = load_fixture("general_question_triage_params.json")
    expected = load_fixture("expected_general_question_triage.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_legal_question_is_referred_without_draft():
    request = load_fixture("legal_question_referred_params.json")
    expected = load_fixture("expected_legal_question_referred.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_unsettled_discrepancy_escalates_with_case_in_default_language():
    request = load_fixture("unsettled_discrepancy_escalated_params.json")
    expected = load_fixture("expected_unsettled_discrepancy_escalated.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_complaint_with_earlier_case_is_approved():
    request = load_fixture("approved_complaint_with_earlier_case_params.json")
    expected = load_fixture("expected_approved_complaint_with_earlier_case.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_check_without_review_is_invalid_request():
    request = load_fixture("check_without_review_params.json")
    expected = load_fixture("expected_check_without_review.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_log_time_before_arrival_is_invalid_date():
    request = load_fixture("log_time_before_arrival_params.json")
    expected = load_fixture("expected_log_time_before_arrival.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_language_outside_set_is_unsupported():
    request = load_fixture("language_outside_set_params.json")
    expected = load_fixture("expected_language_outside_set.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_equal_amounts_are_invalid_discrepancy():
    request = load_fixture("equal_discrepancy_amounts_params.json")
    expected = load_fixture("expected_equal_discrepancy_amounts.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_reply_to_referred_contact_is_not_permitted():
    request = load_fixture("reply_to_referred_contact_params.json")
    expected = load_fixture("expected_reply_to_referred_contact.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_unheld_bracketed_reference_is_unknown():
    request = load_fixture("unheld_bracketed_reference_params.json")
    expected = load_fixture("expected_unheld_bracketed_reference.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_escalation_reply_without_case_reference_is_refused():
    request = load_fixture("escalation_reply_without_case_params.json")
    expected = load_fixture("expected_escalation_reply_without_case.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_amount_outside_admitted_figures_is_unsupported():
    request = load_fixture("amount_not_admitted_params.json")
    expected = load_fixture("expected_amount_not_admitted.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_unsupported_language_and_equal_amounts_give_earlier_code():
    request = load_fixture("language_and_amounts_both_wrong_params.json")
    expected = load_fixture("expected_language_and_amounts_both_wrong.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_bundle_holds_exactly_the_standard_files():
    expected = {
        "__init__.py",
        "manifest.yaml",
        "skill.py",
        "instructions.md",
        "card.json",
        "schemas/request.schema.json",
        "schemas/output.schema.json",
        "test_skill.py",
        "fixtures/card_ui_samples.json",
    }
    expected.update("fixtures/" + name for pair in PAIRS for name in pair)
    actual = {
        path.relative_to(ROOT).as_posix()
        for path in ROOT.rglob("*")
        if path.is_file() and "__pycache__" not in path.parts
    }
    assert actual == expected
    assert (ROOT / "__init__.py").read_bytes() == b""


def test_manifest_declares_the_standard_fields():
    assert set(MANIFEST) == {
        "name",
        "version",
        "description",
        "short_description",
        "trust_tier",
        "issuer",
        "provenance",
        "economic_effect",
        "norm_version",
        "origin",
        "serves_dwa",
        "category",
        "parameters",
        "outputs",
        "constitution",
        "presentation",
    }
    assert MANIFEST["name"] == SKILL_ID == ROOT.parent.name + "/" + ROOT.name
    assert MANIFEST["category"] == ROOT.parent.name
    assert MANIFEST["version"] == "0.1.0"
    assert MANIFEST["norm_version"] == "norms-1.0.0"
    assert MANIFEST["trust_tier"] == "L0"
    assert MANIFEST["origin"] == "ao_standard"
    assert MANIFEST["issuer"] == ISSUER
    assert MANIFEST["economic_effect"] == ECONOMIC_EFFECT
    proof = MANIFEST["provenance"]
    assert set(proof) == {"anchor", "content_sha256", "authored_on"}
    assert proof["anchor"] == "repository"
    assert re.fullmatch("[a-f0-9]{64}", proof["content_sha256"])
    assert re.fullmatch("[0-9]{4}-[0-9]{2}-[0-9]{2}", proof["authored_on"])
    outputs = MANIFEST["outputs"]
    assert {k: v["type"] for k, v in outputs.items()} == {
        "status": "string",
        "classification": "string",
        "handling_action": "string",
        "drafting_permitted": "boolean",
        "case_reference": "string",
        "referral_to": "string",
        "reply_language": "string",
        "review_state": "string",
        "draft_reply": "string",
        "reply_scaffold": "object",
        "log_entry": "object",
    }
    for prop in outputs.values():
        assert set(prop) == {"type", "description"}


def test_manifest_constitution_lists_two_to_five_rules():
    rules = MANIFEST["constitution"].splitlines()
    assert 2 <= len(rules) == 4 <= 5
    for number, rule in enumerate(rules, 1):
        assert rule.startswith(f"{number}. ") and rule.endswith(".")


def test_manifest_serves_exactly_the_claimed_dwa():
    assert MANIFEST["serves_dwa"] == {"onet_release": "31.0", "ids": ["4.A.4.a.8.c.3"]}


def test_in_code_manifest_matches_manifest_yaml():
    assert SKILL.manifest == {
        key: MANIFEST[key] for key in ("name", "version", "parameters")
    }
    assert SKILL.manifest == runtime.MANIFEST
    assert runtime.PARAMETERS == MANIFEST["parameters"]


def test_manifest_parameters_take_the_flat_form():
    schema = MANIFEST["parameters"]
    assert set(schema) == {"type", "properties", "required", "additionalProperties"}
    assert schema["type"] == "object"
    assert schema["required"] == ["action"]
    assert schema["additionalProperties"] is False
    fields = schema["properties"]
    assert {k: v["type"] for k, v in fields.items()} == {
        "action": "string",
        "contact_ref": "string",
        "account_reference": "string",
        "channel": "string",
        "content": "string",
        "language": "string",
        "default_reply_language": "string",
        "prior_case_reference": "string",
        "received_at": "string",
        "logged_at": "string",
        "reported_discrepancy": "object",
        "contact_kind": "string",
        "requires_legal_interpretation": "boolean",
        "legal_referral_ref": "string",
        "draft": "object",
        "review": "object",
    }
    assert fields["action"]["enum"] == ["triage", "check_draft"]
    for name, prop in fields.items():
        assert set(prop) == {"type", "description"} | (
            {"enum"} if name == "action" else set()
        )


def test_every_params_fixture_passes_parameter_validation():
    for name, _ in PAIRS:
        assert SKILL.validate_params(load_fixture(name)) is True


def test_card_matches_manifest_and_fixture_outputs():
    card = read_json("card.json")
    assert card == CARD
    assert card["issuer"] == MANIFEST["issuer"]
    assert card["description"] == MANIFEST["short_description"]
    assert MANIFEST["presentation"] == {k: card[k] for k in ("icon", "color")}
    for field in card["ui_schema"]["fields"]:
        value = load_fixture("card_ui_samples.json")
        for key in field["key"].split("."):
            value = value[key]
        assert value is not None


def test_card_fixture_equals_the_output_of_its_params_fixture():
    sample = load_fixture("card_ui_samples.json")
    assert sample == load_fixture(PAIRS[0][1])
    assert_result(load_fixture(PAIRS[0][0]), sample)


def test_skill_loader_loads_the_bundle():
    bundle = SkillLoader.load_skill(SKILL_ID)
    assert bundle["class"] is bundle["module"].CustomerInquiryTriageReplyDrafterSkill
    assert bundle["manifest"] == MANIFEST
    assert bundle["card"] == CARD
    assert bundle["instructions"] == (ROOT / "instructions.md").read_text("utf-8")


@pytest.mark.parametrize("index", range(len(PINS)))
def test_public_text_pins(index):
    prefix, text = PINS[index]
    document = (ROOT / "instructions.md").read_bytes()
    raw = text.encode("utf-8")
    assert document.count(raw) == 1
    start = document.index(raw)
    assert document[document.rfind(b"\n", 0, start) + 1 : start] == prefix.encode(
        "utf-8"
    )
    assert document[start + len(raw) : start + len(raw) + 1] == b"\n"


def normalized(text):
    return " ".join(text.replace(chr(96), "").replace("*", "").split())


@pytest.mark.parametrize("index", range(len(COPIES)))
def test_public_text_copies(index):
    file, field, pin = COPIES[index]
    expected = PINS[pin][1]
    if file == "manifest.yaml":
        if field.startswith("constitution["):
            number = int(field.split("[")[1][:-1])
            actual = MANIFEST["constitution"].splitlines()[number]
            expected = f"{number+1}. " + expected
        else:
            actual = MANIFEST
            for key in field.split("."):
                actual = actual[key]
                if key == "parameters":
                    actual = actual["properties"]
    elif file == "skill.py":
        if field == "module_docstring":
            actual = runtime.__doc__
        else:
            actual = runtime.PARAMETERS["properties"][field.split(".")[1]][
                "description"
            ]
            assert (
                actual
                == runtime.MANIFEST["parameters"]["properties"][field.split(".")[1]][
                    "description"
                ]
            )
    else:
        path = file if file == "card.json" else "schemas/" + file
        actual = read_json(path)[field[1:]]
    assert normalized(actual) == normalized(expected)


def test_every_fixture_matches_the_documentation_schemas():
    REQUEST.check_schema(REQUEST.schema)
    OUTPUT.check_schema(OUTPUT.schema)
    for name, expected in PAIRS:
        REQUEST.validate(load_fixture(name))
        OUTPUT.validate(load_fixture(expected))
    OUTPUT.validate(load_fixture("card_ui_samples.json"))


def test_error_envelopes_match_the_output_schema():
    for name, expected in PAIRS:
        value = load_fixture(expected)
        if value["status"] == "error":
            result = assert_result(load_fixture(name), value)
            assert set(result) == {"status", "error"}
            OUTPUT.validate(result)


def test_request_unchanged():
    for name, _ in PAIRS:
        request = load_fixture(name)
        before = copy.deepcopy(request)
        SKILL.execute(request)
        assert request == before


def canonical(result):
    return json.dumps(
        result, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("ascii")


def test_fixtures_repeat_byte_identically():
    for name, expected in PAIRS:
        request = load_fixture(name)
        first = assert_result(request, load_fixture(expected))
        second = assert_result(request, load_fixture(expected))
        assert canonical(first) == canonical(second)


def test_results_ignore_an_altered_thread_context():
    with decimal.localcontext() as ctx:
        ctx.prec = 3
        ctx.rounding = decimal.ROUND_DOWN
        ctx.clear_traps()
        for name, expected in PAIRS:
            assert_result(load_fixture(name), load_fixture(expected))


CHILD = """
import decimal
import json
import sys
from skills.customer_support.customer_inquiry_triage_reply_drafter.skill import CustomerInquiryTriageReplyDrafterSkill

if sys.argv[1] == "altered":
    for context in (decimal.DefaultContext, decimal.getcontext()):
        context.prec = 3
        context.rounding = decimal.ROUND_DOWN
        context.Emax = 2
        context.capitals = 0
        context.traps[decimal.Inexact] = True
        context.traps[decimal.Rounded] = True

skill = CustomerInquiryTriageReplyDrafterSkill()
results = [skill.execute(params) for params in json.load(sys.stdin)]
print(json.dumps(results, sort_keys=True, separators=(",", ":"), allow_nan=False))
"""


def test_fixtures_agree_across_child_processes_with_altered_context():
    requests = canonical([load_fixture(name) for name, _ in PAIRS])
    expected = canonical([load_fixture(name) for _, name in PAIRS]) + b"\n"
    outputs = []
    for mode, seed in (("ordinary", "0"), ("altered", "4242")):
        outputs.append(
            subprocess.run(
                [sys.executable, "-B", "-c", CHILD, mode],
                input=requests,
                stdout=subprocess.PIPE,
                check=True,
                env=dict(os.environ, PYTHONHASHSEED=seed),
                timeout=120,
            ).stdout
        )
    assert outputs[0] == outputs[1]
    assert outputs[0] == expected
    assert json.loads(outputs[0]) == [load_fixture(name) for _, name in PAIRS]


def test_runtime_source_follows_the_text_and_number_rules():
    forbidden = {
        "lower",
        "upper",
        "casefold",
        "isdigit",
        "isalpha",
        "isspace",
        "splitlines",
        "format",
        "format_map",
        "getcontext",
        "localcontext",
        "now",
        "today",
        "timestamp",
    }
    imports = {"re", "decimal", "datetime", "typing", "skill_assay.core.base_skill"}
    for source in (ROOT / "__init__.py", ROOT / "skill.py"):
        tree = ast.parse(source.read_text("utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                assert all(alias.name in imports for alias in node.names)
            if isinstance(node, ast.ImportFrom):
                assert node.module in imports
                if node.module == "datetime":
                    assert [(a.name, a.asname) for a in node.names] == [("date", None)]
            if isinstance(node, ast.Attribute):
                assert node.attr not in forbidden
            if isinstance(node, ast.Constant):
                assert not isinstance(node.value, float)
            if isinstance(node, ast.Name):
                assert node.id not in {
                    "float",
                    "open",
                    "getattr",
                    "eval",
                    "exec",
                    "__import__",
                }
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                if node.func.attr in {"strip", "split", "lstrip", "rstrip"}:
                    assert node.args


@pytest.mark.parametrize(
    "field",
    [
        "action",
        "contact_ref",
        "account_reference",
        "channel",
        "content",
        "language",
        "default_reply_language",
        "prior_case_reference",
        "reported_discrepancy.expected_amount",
        "reported_discrepancy.observed_amount",
        "reported_discrepancy.currency",
        "contact_kind",
        "legal_referral_ref",
        "draft.paragraphs[0]",
        "review.decision",
        "review.reviewer_ref",
    ],
)
def test_surrogates_are_refused(field):
    request = escalated_question()
    request["review"] = {"decision": "approved", "reviewer_ref": "REV-355"}
    with_field(request, field, "\ud800")
    assert_result(request, error("INVALID_REQUEST", "invalid_value", field))


def general_question():
    return load_fixture("general_question_triage_params.json")


def escalated_question():
    return load_fixture("unsettled_discrepancy_escalated_params.json")


def checked_question(*paragraphs):
    request = general_question()
    request["action"] = "check_draft"
    request["draft"] = {"paragraphs": list(paragraphs)}
    request["review"] = {"decision": "pending"}
    return request


def discrepancy(settled=False):
    facts = escalated_question()["reported_discrepancy"]
    facts["settled"] = settled
    return facts


CASE_REF = "CASE-20261120-CT-5521"
GENERAL = "general_inquiry"
LEGAL = "legal_interpretation"
OPEN_AMOUNT = "unresolved_discrepancy"
CLOSED_AMOUNT = "settled_discrepancy"
FOLLOW_UP = "case_follow_up"


def expected_contact(
    request, label=GENERAL, *, case=None, language="en", figures=(), outcome=2
):
    handling = {
        LEGAL: "refer_to_legal",
        OPEN_AMOUNT: "escalate_with_case",
        "complaint": "draft_reply",
        CLOSED_AMOUNT: "draft_reply",
        FOLLOW_UP: "draft_reply",
        GENERAL: "draft_reply",
    }[label]
    state, event = {
        1: ("no_draft", "referred_to_legal"),
        2: ("no_draft", "awaiting_draft"),
        3: ("awaiting_review", "awaiting_review"),
        4: ("approved", "reply_approved"),
        5: ("rejected", "reply_rejected"),
    }[outcome]
    scaffold = None
    if outcome == 2:
        references = [request["contact_ref"]]
        if "account_reference" in request:
            references.append(request["account_reference"])
        if "prior_case_reference" in request:
            references.append(request["prior_case_reference"])
        if case:
            references.append(case)
        scaffold = {
            "paragraph_count": {"min": 1, "max": 6},
            "paragraph_max_code_points": 1000,
            "bracketable_references": references,
            "required_references": [case] if case else [],
            "admitted_figures": list(figures),
            "admitted_dates": (
                [request["reported_discrepancy"]["transaction_date"]] if figures else []
            ),
        }
    reply = ""
    if outcome in (3, 4, 5):
        reply = "\n\n".join(request["draft"]["paragraphs"])
    return {
        "status": "completed",
        "classification": label,
        "handling_action": handling,
        "drafting_permitted": label != LEGAL,
        "case_reference": case,
        "referral_to": request["legal_referral_ref"] if label == LEGAL else None,
        "reply_language": language,
        "review_state": state,
        "draft_reply": reply,
        "reply_scaffold": scaffold,
        "log_entry": {
            "entry_ref": request["contact_ref"] + "-E" + str(outcome),
            "contact_ref": request["contact_ref"],
            "account_reference": request.get("account_reference"),
            "channel": request["channel"],
            "received_at": request["received_at"],
            "logged_at": request["logged_at"],
            "classification": label,
            "handling_action": handling,
            "complaint": request["contact_kind"] == "complaint",
            "case_reference": case,
            "outcome": event,
            "reviewer_ref": request.get("review", {}).get("reviewer_ref"),
        },
    }


@pytest.mark.parametrize(
    "legal,settled,complaint,prior,label",
    [
        (True, None, False, False, LEGAL),
        (False, False, False, False, OPEN_AMOUNT),
        (False, None, True, False, "complaint"),
        (False, True, False, False, CLOSED_AMOUNT),
        (False, None, False, True, FOLLOW_UP),
        (False, None, False, False, GENERAL),
        (True, False, False, False, LEGAL),
        (True, None, True, False, LEGAL),
        (True, True, False, False, LEGAL),
        (True, None, False, True, LEGAL),
        (False, False, True, False, OPEN_AMOUNT),
        (False, False, False, True, OPEN_AMOUNT),
        (False, True, True, False, "complaint"),
        (False, None, True, True, "complaint"),
        (False, True, False, True, CLOSED_AMOUNT),
        (True, False, True, True, LEGAL),
        (False, False, True, True, OPEN_AMOUNT),
    ],
)
def test_classification_rows(legal, settled, complaint, prior, label):
    request = general_question()
    request["requires_legal_interpretation"] = legal
    request["contact_kind"] = "complaint" if complaint else "question"
    request["content"] = "A complaint about a legal question with an open dispute."
    if prior:
        request["prior_case_reference"] = "PRIOR-4489"
    figures = ()
    if settled is not None:
        request["reported_discrepancy"] = discrepancy(settled)
        figures = ("107.50", "120.00", "12.50")
    expected = expected_contact(
        request,
        label,
        case=CASE_REF if label == OPEN_AMOUNT else None,
        figures=figures,
        outcome=1 if legal else 2,
    )
    assert_result(request, expected)


@pytest.mark.parametrize(
    "decision,reference,outcome",
    [
        (None, None, 1),
        (None, None, 2),
        ("pending", None, 3),
        ("approved", "REV-355", 4),
        ("rejected", "REV-360", 5),
    ],
)
def test_log_entry_rows(decision, reference, outcome):
    request = escalated_question() if decision else general_question()
    request["contact_kind"] = "complaint"
    request["requires_legal_interpretation"] = outcome == 1
    if decision:
        request["review"] = {"decision": decision}
        if reference:
            request["review"]["reviewer_ref"] = reference
        expected = expected_contact(
            request, OPEN_AMOUNT, case=CASE_REF, language="es", outcome=outcome
        )
    else:
        del request["account_reference"]
        expected = expected_contact(
            request, LEGAL if outcome == 1 else "complaint", outcome=outcome
        )
    assert_result(request, expected)


@pytest.mark.parametrize(
    "day,case",
    [
        ("2026-11-30", "CASE-20261130-CT-5521"),
        ("2026-12-31", "CASE-20261231-CT-5521"),
    ],
)
@pytest.mark.parametrize("label", [OPEN_AMOUNT, LEGAL, CLOSED_AMOUNT, GENERAL])
def test_case_reference_cases(day, case, label):
    request = general_question()
    request["received_at"] = day + "T" + "23:59:59Z"
    request["logged_at"] = (
        "2026-12-01T00:00:00Z" if day == "2026-11-30" else "2027-01-01T00:00:00Z"
    )
    request["requires_legal_interpretation"] = label == LEGAL
    if label != GENERAL:
        request["reported_discrepancy"] = discrepancy(label == CLOSED_AMOUNT)
    expected = expected_contact(
        request,
        label,
        case=case if label == OPEN_AMOUNT else None,
        figures=("107.50", "120.00", "12.50") if label != GENERAL else (),
        outcome=1 if label == LEGAL else 2,
    )
    assert_result(request, expected)


@pytest.mark.parametrize(
    "expected,observed,difference",
    [
        ("107.50", "120.00", "12.50"),
        ("120.00", "107.50", "12.50"),
        ("0.00", "999999999999.99", "999999999999.99"),
        ("999999999999.99", "0.00", "999999999999.99"),
        ("999999999999.99", "999999999999.98", "0.01"),
        ("0.10", "0.20", "0.10"),
        ("12.50", "25.00", "12.50"),
    ],
)
def test_difference_amount_cases(expected, observed, difference):
    request = general_question()
    facts = discrepancy()
    facts.update(expected_amount=expected, observed_amount=observed)
    request["reported_discrepancy"] = facts
    assert_result(
        request,
        expected_contact(
            request,
            OPEN_AMOUNT,
            case=CASE_REF,
            figures=(expected, observed, difference),
        ),
    )


@pytest.mark.parametrize(
    "text,allowed",
    [
        ("[", False),
        ("]", False),
        ("[CT-5521", False),
        ("[CT-5521]]", False),
        ("[[CT-5521]]", False),
        ("[]", False),
        ("[CT 5521]", False),
        ("[CT-5560]", False),
        ("[ct-5521]", False),
        ("[LEG-02]", False),
        ("[CT-5521]", True),
        ("[ACC-3390]", True),
        ("[PRIOR-894]", True),
        ("[CASE-20261120-CT-5521]", True),
        ("[CT-5521][ACC-3390][CT-5521]", True),
    ],
)
def test_bracket_rule_cases(text, allowed):
    request = escalated_question()
    request["prior_case_reference"] = "PRIOR-894"
    request["draft"]["paragraphs"] = ["Your case is [" + CASE_REF + "].", text]
    if allowed:
        expected = expected_contact(
            request, OPEN_AMOUNT, case=CASE_REF, language="es", outcome=3
        )
    else:
        expected = error(
            "DRAFT_UNKNOWN_REFERENCE", "unknown_reference", "draft.paragraphs[1]"
        )
    assert_result(request, expected)


NUMBER_WORDS = (
    "two three four five six seven eight nine ten eleven twelve thirteen fourteen "
    "fifteen sixteen seventeen eighteen nineteen twenty thirty forty fifty sixty "
    "seventy eighty ninety hundred thousand million billion trillion double twice "
    "triple doubled tripled halved"
).split()


@pytest.mark.parametrize(
    "text,allowed",
    [
        ("Balance ١.", False),
        ("Amount ３", False),
        ("Version v2.5", False),
        ("Count ²", True),
        ("Count 二", True),
        ("ABC9", False),
        ("_9", False),
        ("REF22", True),
        ("ACC22", True),
        ("PRIOR22", True),
        ("LEG22", True),
        ("leg22", False),
        ("LEG22.5", False),
        ("plain words ...", True),
        ("12..", False),
        ("twentyfold", True),
        ("A 1,200.00 discrepancy.", True),
        ("A 1,187.50 discrepancy.", True),
        ("A 12.50 discrepancy.", True),
        ("A 1[REF22]2.50 discrepancy.", False),
        ("A 12.5 discrepancy.", False),
        ("2026-11-03", True),
        ("2026-11-04", False),
        ("2026-11-20", False),
    ]
    + [(word[0].upper() + word[1:], False) for word in NUMBER_WORDS],
)
def test_figure_rule_cases(text, allowed):
    request = checked_question(text)
    request.update(
        contact_ref="REF22",
        account_reference="ACC22",
        prior_case_reference="PRIOR22",
        legal_referral_ref="LEG22",
    )
    facts = discrepancy(True)
    facts.update(expected_amount="1187.50", observed_amount="1200.00")
    request["reported_discrepancy"] = facts
    if allowed:
        expected = expected_contact(request, CLOSED_AMOUNT, outcome=3)
    else:
        expected = error(
            "DRAFT_UNSUPPORTED_FIGURE", "unsupported_figure", "draft.paragraphs[0]"
        )
    assert_result(request, expected)


@pytest.mark.parametrize(
    "candidate,amount,allowed",
    [
        ("5,0000", "50000.00", False),
        ("1,0000", "10000.00", False),
        ("6.0.0", "6.00", False),
        ("12.50.00", "12.50", False),
        ("1,,000", "1000.00", False),
        ("12..50", "12.50", False),
        ("8,000.", "8000.00", False),
        ("8,000.00.", "8000.00", True),
        ("8,000.00,", "8000.00", True),
        ("8,000.00..", "8000.00", False),
        ("1,200.00", "1200.00", True),
        (".5", "5.00", False),
        (".5", "0.50", False),
        (".50", "0.50", False),
        ("0.50", "0.50", True),
        ("12.50,000", "12.50", False),
        ("12.50.12.50", "12.50", False),
    ],
)
def test_figure_rule_number_form(candidate, amount, allowed):
    request = checked_question("The amount is " + candidate)
    facts = discrepancy(True)
    facts.update(expected_amount="0.00", observed_amount=amount)
    request["reported_discrepancy"] = facts
    expected = (
        expected_contact(request, CLOSED_AMOUNT, outcome=3)
        if allowed
        else error(
            "DRAFT_UNSUPPORTED_FIGURE", "unsupported_figure", "draft.paragraphs[0]"
        )
    )
    assert_result(request, expected)


@pytest.mark.parametrize(
    "language,default,reply,invalid",
    [
        ("de", None, "de", None),
        ("en", "pt", "en", None),
        ("es", None, "es", None),
        ("fr", None, "fr", None),
        ("it", None, "it", None),
        ("pt", None, "pt", None),
        ("und", "it", "it", None),
        ("und", None, None, "default_reply_language"),
        ("en", "ja", None, "default_reply_language"),
        ("a", None, None, "language"),
        ("abcd", None, None, "language"),
        ("EN", None, None, "language"),
        ("es\n", None, None, "language"),
        ("en", "PT", None, "default_reply_language"),
    ],
)
def test_language_cases(language, default, reply, invalid):
    request = general_question()
    request["language"] = language
    if default is not None:
        request["default_reply_language"] = default
    if reply:
        expected = expected_contact(request, language=reply)
    elif request.get(invalid) in ("a", "abcd", "EN", "es\n", "PT"):
        expected = error("INVALID_REQUEST", "invalid_value", invalid)
    else:
        expected = error("UNSUPPORTED_LANGUAGE", "unsupported_language", invalid)
    assert_result(request, expected)


@pytest.mark.parametrize(
    "language,default,path",
    [
        ("ja", None, "language"),
        ("eng", "es", "language"),
        ("und", None, "default_reply_language"),
        ("und", "und", "default_reply_language"),
        ("und", "ja", "default_reply_language"),
        ("en", "ja", "default_reply_language"),
    ],
)
def test_unsupported_language_cases(language, default, path):
    request = general_question()
    request["language"] = language
    if default:
        request["default_reply_language"] = default
    assert_result(request, error("UNSUPPORTED_LANGUAGE", "unsupported_language", path))


@pytest.mark.parametrize(
    "field,value,reason",
    [
        ("received_at", "2026-11-20T24:00:00Z", "invalid_date"),
        ("received_at", "2026-11-20T09:60:00Z", "invalid_date"),
        ("received_at", "2026-11-20T09:14:60Z", "invalid_date"),
        ("received_at", "2026-02-30T09:14:00Z", "invalid_date"),
        ("logged_at", "2026-11-20T09:14:00Z", None),
        ("logged_at", "2026-11-20T23:59:59Z", None),
        ("logged_at", "2026-11-20T09:13:59Z", "before_arrival"),
        ("transaction_date", "2026-11-21", "transaction_after_arrival"),
        ("transaction_date", "2026-11-20", None),
    ],
)
def test_timestamp_cases(field, value, reason):
    request = general_question()
    request["reported_discrepancy"] = discrepancy()
    if field == "transaction_date":
        request["reported_discrepancy"][field] = value
    else:
        request[field] = value
    if reason is None:
        expected = expected_contact(
            request, OPEN_AMOUNT, case=CASE_REF, figures=("107.50", "120.00", "12.50")
        )
    elif field == "transaction_date":
        expected = error(
            "INVALID_DISCREPANCY", reason, "reported_discrepancy.transaction_date"
        )
    else:
        expected = error("INVALID_DATE", reason, field)
    assert_result(request, expected)


@pytest.mark.parametrize(
    "field,value",
    [
        ("received_at", "2026-11-20"),
        ("received_at", "2026-11-20T09:14:00Z\n"),
        ("received_at", "2026-11-20T09:14:00+00:00"),
        ("received_at", "0000-11-20T09:14:00Z"),
        ("received_at", "\ud800"),
        ("logged_at", "2026-11-20T09:14:00"),
        ("logged_at", "2026-11-20T24:00:00Z"),
        ("logged_at", "2026-11-20T23:60:00Z"),
        ("logged_at", "2026-11-20T23:59:60Z"),
        ("logged_at", "2026-02-29T09:14:00Z"),
        ("logged_at", "2026-11-19T23:59:59Z"),
        ("logged_at", "\udfff"),
        ("transaction_date", "2026-11-03\n"),
        ("transaction_date", "2026-11-3"),
        ("transaction_date", "2026-02-29"),
        ("transaction_date", "２０２６-11-03"),
        ("transaction_date", "\ud800"),
    ],
)
def test_invalid_date_cases(field, value):
    request = escalated_question()
    if field == "transaction_date":
        request["reported_discrepancy"][field] = value
        path = "reported_discrepancy.transaction_date"
    else:
        request[field] = value
        path = field
    reason = "before_arrival" if value == "2026-11-19T23:59:59Z" else "invalid_date"
    assert_result(request, error("INVALID_DATE", reason, path))


@pytest.mark.parametrize(
    "observed,day,reason,field",
    [
        ("107.50", "2026-11-03", "equal_amounts", "observed_amount"),
        ("120.00", "2026-11-21", "transaction_after_arrival", "transaction_date"),
        ("120.00", "2026-11-20", None, None),
    ],
)
def test_invalid_discrepancy_cases(observed, day, reason, field):
    request = general_question()
    facts = discrepancy()
    facts.update(observed_amount=observed, transaction_date=day)
    request["reported_discrepancy"] = facts
    if reason:
        expected = error("INVALID_DISCREPANCY", reason, "reported_discrepancy." + field)
    else:
        expected = expected_contact(
            request, OPEN_AMOUNT, case=CASE_REF, figures=("107.50", "120.00", "12.50")
        )
    assert_result(request, expected)


MISSING = object()
PARAGRAPH = "draft.paragraphs[0]"
AMOUNT_FIELD = "reported_discrepancy.expected_amount"
OBSERVED_FIELD = "reported_discrepancy.observed_amount"
CURRENCY_FIELD = "reported_discrepancy.currency"
TRANSACTION_FIELD = "reported_discrepancy.transaction_date"


def with_field(request, path, value):
    holder = request
    if path == PARAGRAPH:
        holder["draft"]["paragraphs"][0] = value
        return request
    parts = path.split(".")
    for part in parts[:-1]:
        holder = holder[part]
    if value is MISSING:
        del holder[parts[-1]]
    else:
        holder[parts[-1]] = value
    return request


MANDATORY = (
    "action",
    "contact_ref",
    "channel",
    "content",
    "language",
    "received_at",
    "logged_at",
    "contact_kind",
    "requires_legal_interpretation",
    "legal_referral_ref",
    AMOUNT_FIELD,
    OBSERVED_FIELD,
    CURRENCY_FIELD,
    TRANSACTION_FIELD,
    "reported_discrepancy.settled",
    "draft",
    "draft.paragraphs",
    "review",
    "review.decision",
)


@pytest.mark.parametrize(
    "path,value,reason",
    [(name, MISSING, "missing_key") for name in MANDATORY]
    + [(name, None, "wrong_type") for name in MANDATORY]
    + [
        ("maximum", None, None),
        ("action", "send", "invalid_value"),
        ("action", [], "wrong_type"),
        ("contact_ref", "AB", "invalid_value"),
        ("contact_ref", "A" * 33, "invalid_value"),
        ("contact_ref", "-AB", "invalid_value"),
        ("contact_ref", "ABC\n", "invalid_value"),
        ("account_reference", "abc", "invalid_value"),
        ("account_reference", False, "wrong_type"),
        ("channel", "social", "invalid_value"),
        ("content", "", "out_of_bounds"),
        ("content", "x" * 20001, "out_of_bounds"),
        ("content", " \n ", "invalid_value"),
        ("language", "e", "invalid_value"),
        ("default_reply_language", "ES", "invalid_value"),
        ("default_reply_language", [], "wrong_type"),
        ("prior_case_reference", "AB", "invalid_value"),
        ("prior_case_reference", "A" * 49, "invalid_value"),
        ("prior_case_reference", "aBc", "invalid_value"),
        ("prior_case_reference", 0, "wrong_type"),
        ("reported_discrepancy", [], "wrong_type"),
        (AMOUNT_FIELD, "1000000000000.00", "invalid_value"),
        (AMOUNT_FIELD, "01.00", "invalid_value"),
        (AMOUNT_FIELD, "12.000", "invalid_value"),
        (AMOUNT_FIELD, "12.0", "invalid_value"),
        (AMOUNT_FIELD, "-1.00", "invalid_value"),
        (AMOUNT_FIELD, "１２.００", "invalid_value"),
        (AMOUNT_FIELD, 12, "wrong_type"),
        (OBSERVED_FIELD, "1000000000000.00", "invalid_value"),
        (OBSERVED_FIELD, "12.500", "invalid_value"),
        (CURRENCY_FIELD, "US", "invalid_value"),
        (CURRENCY_FIELD, "USDD", "invalid_value"),
        (CURRENCY_FIELD, "usd", "invalid_value"),
        ("reported_discrepancy.settled", 0, "wrong_type"),
        ("contact_kind", "request", "invalid_value"),
        ("requires_legal_interpretation", 1, "wrong_type"),
        ("legal_referral_ref", "leg-50", "invalid_value"),
        ("draft", [], "wrong_type"),
        ("draft.paragraphs", "reply", "wrong_type"),
        ("draft.paragraphs", [], "out_of_bounds"),
        ("draft.paragraphs", ["Reply."] * 7, "out_of_bounds"),
        (PARAGRAPH, False, "wrong_type"),
        (PARAGRAPH, "", "out_of_bounds"),
        (PARAGRAPH, "x" * 1001, "out_of_bounds"),
        (PARAGRAPH, " ", "invalid_value"),
        (PARAGRAPH, "line\nfeed", "invalid_value"),
        ("review", [], "wrong_type"),
        ("review.decision", "sent", "invalid_value"),
        ("review.reviewer_ref", "REV-26", "not_allowed"),
    ]
    + [
        (name, "A" + char + "B", "invalid_value")
        for name in ("content", PARAGRAPH)
        for char in (
            "\0",
            "\t",
            "\v",
            "\x1f",
            "\x7f",
            "\x85",
            "\x9f",
            "\ud800",
            "\udfff",
        )
    ],
)
def test_invalid_request_cases(path, value, reason):
    if path == "maximum":
        request = checked_question(*(["a" * 1000] * 6))
        request["content"] = "q" * 20000
        assert_result(request, expected_contact(request, outcome=3))
        return
    request = with_field(escalated_question(), path, value)
    assert_result(request, error("INVALID_REQUEST", reason, path))


@pytest.mark.parametrize(
    "channel,content,paragraphs",
    [
        ("email", "x", ["x"]),
        ("call_transcript", "y" * 20000, ["w" * 1000] * 6),
        ("secure_message", "\u00a0", ["\u00a0"]),
        ("web_form", "\u2028", ["\u2028"]),
        ("email", "First\nNext", ["  Your reply  ", "Final paragraph.  "]),
    ],
)
def test_invalid_request_cases_at_accepted_bounds(channel, content, paragraphs):
    request = checked_question(*paragraphs)
    request.update(
        channel=channel,
        content=content,
        contact_ref="ABC",
        account_reference="K" * 32,
        prior_case_reference="L" * 48,
        legal_referral_ref="M" * 32,
    )
    assert_result(request, expected_contact(request, FOLLOW_UP, outcome=3))


@pytest.mark.parametrize("field", ["draft", "review"])
def test_triage_excludes_draft_and_review(field):
    request = general_question()
    request[field] = escalated_question()[field]
    assert_result(request, error("INVALID_REQUEST", "not_allowed", field))


@pytest.mark.parametrize("decision", ["approved", "rejected"])
@pytest.mark.parametrize(
    "reference,reason",
    [(MISSING, "missing_key"), ([], "wrong_type"), ("lower", "invalid_value")],
)
def test_review_requires_a_reference(decision, reference, reason):
    request = checked_question("Please contact us.")
    request["review"] = {"decision": decision}
    if reference is not MISSING:
        request["review"]["reviewer_ref"] = reference
    assert_result(request, error("INVALID_REQUEST", reason, "review.reviewer_ref"))


@pytest.mark.parametrize(
    "request_value",
    [None, True, 27, [], "contact"],
)
def test_non_object_request(request_value):
    assert_result(request_value, error("INVALID_REQUEST", "not_an_object"))


@pytest.mark.parametrize(
    "source,reason,path",
    [
        ("channel", "invalid_value", "channel"),
        ("array", "wrong_type", "draft.paragraphs[1]"),
        ("draft", "unknown_key", "draft"),
        ("reported_discrepancy", "unknown_key", "reported_discrepancy"),
        ("review", "unknown_key", "review"),
        ("top", "unknown_key", None),
        ("scalar", "not_an_object", None),
    ],
)
def test_error_paths(source, reason, path):
    request = escalated_question()
    if source == "channel":
        request["channel"] = "letter"
    elif source == "array":
        request["draft"]["paragraphs"][1] = False
    elif source == "top":
        request["private-key"] = 1
    elif source == "scalar":
        request = "not an object"
    else:
        request[source]["private-key"] = 1
    expected = error("INVALID_REQUEST", reason, path)
    assert_result(request, expected)
    if isinstance(request, dict):
        reordered = {
            name: (
                dict(reversed(list(value.items())))
                if isinstance(value, dict)
                else value
            )
            for name, value in reversed(list(request.items()))
        }
        assert_result(reordered, expected)


@pytest.mark.parametrize(
    "earlier,first,first_reason,later,second,second_reason",
    [
        ("contact_ref", "bad", "invalid_value", "channel", "letter", "invalid_value"),
        ("contact_ref", "bad", "invalid_value", "review", MISSING, "missing_key"),
        (AMOUNT_FIELD, "bad", "invalid_value", CURRENCY_FIELD, "us", "invalid_value"),
        (
            "draft.paragraphs",
            [],
            "out_of_bounds",
            "review.decision",
            "sent",
            "invalid_value",
        ),
    ],
)
def test_validation_uses_field_order(
    earlier, first, first_reason, later, second, second_reason
):
    control = with_field(escalated_question(), later, second)
    both = with_field(copy.deepcopy(control), earlier, first)
    for ordered in (both, dict(reversed(list(both.items())))):
        assert_result(ordered, error("INVALID_REQUEST", first_reason, earlier))
    assert_result(control, error("INVALID_REQUEST", second_reason, later))


BAD_REVIEW = ("INVALID_REQUEST", "invalid_value", "review.decision")
BAD_DATE = ("INVALID_DATE", "before_arrival", "logged_at")
BAD_LANGUAGE = ("UNSUPPORTED_LANGUAGE", "unsupported_language", "language")
EQUAL_AMOUNTS = ("INVALID_DISCREPANCY", "equal_amounts", OBSERVED_FIELD)
NO_DRAFT = ("DRAFT_NOT_PERMITTED", "draft_not_permitted", "draft")
BAD_BRACKET = ("DRAFT_UNKNOWN_REFERENCE", "unknown_reference", "draft.paragraphs[1]")
MISSING_CASE = (
    "DRAFT_CASE_REFERENCE_MISSING",
    "case_reference_missing",
    "draft.paragraphs",
)
BAD_FIGURE = ("DRAFT_UNSUPPORTED_FIGURE", "unsupported_figure", PARAGRAPH)


def add_fault(request, fault):
    if fault == BAD_REVIEW:
        request["review"]["decision"] = "unrecorded"
    elif fault == BAD_DATE:
        request["logged_at"] = "2026-11-20T09:13:59Z"
    elif fault == BAD_LANGUAGE:
        request["language"] = "ja"
    elif fault == EQUAL_AMOUNTS:
        request["reported_discrepancy"]["observed_amount"] = "107.50"
    elif fault == NO_DRAFT:
        request["requires_legal_interpretation"] = True
    elif fault == BAD_BRACKET:
        request["draft"]["paragraphs"][1] = "See [UNHELD-773]."
    elif fault == MISSING_CASE:
        request["draft"]["paragraphs"][0] = request["draft"]["paragraphs"][0].replace(
            "[" + CASE_REF + "]", ""
        )
    elif fault == BAD_FIGURE:
        request["draft"]["paragraphs"][0] += " Balance 96.25."
    else:
        raise AssertionError("Missing fault setup")


@pytest.mark.parametrize(
    "earlier,later",
    [
        (BAD_REVIEW, BAD_DATE),
        (BAD_DATE, BAD_LANGUAGE),
        (BAD_LANGUAGE, EQUAL_AMOUNTS),
        (EQUAL_AMOUNTS, NO_DRAFT),
        (NO_DRAFT, BAD_BRACKET),
        (BAD_BRACKET, MISSING_CASE),
        (MISSING_CASE, BAD_FIGURE),
    ],
)
@pytest.mark.parametrize("both", [False, True])
def test_check_order_pairs(earlier, later, both):
    request = escalated_question()
    add_fault(request, later)
    if both:
        add_fault(request, earlier)
    expected = earlier if both else later
    assert_result(request, error(*expected))


@pytest.mark.parametrize(
    "last,expected,control_last,control_error",
    [
        (
            "This [account] is on file.",
            BAD_BRACKET,
            "This account is on file.",
            MISSING_CASE,
        ),
        (
            "This account is on file.",
            MISSING_CASE,
            "See [" + CASE_REF + "].",
            BAD_FIGURE,
        ),
    ],
)
def test_each_draft_rule_runs_over_every_paragraph_first(
    last, expected, control_last, control_error
):
    request = escalated_question()
    request["draft"]["paragraphs"] = ["Your amount is 99.99.", last]
    assert_result(request, error(*expected))
    control = copy.deepcopy(request)
    control["draft"]["paragraphs"][1] = control_last
    assert_result(control, error(*control_error))


@pytest.mark.parametrize(
    "fault",
    [
        BAD_REVIEW,
        BAD_DATE,
        BAD_LANGUAGE,
        EQUAL_AMOUNTS,
        NO_DRAFT,
        BAD_BRACKET,
        MISSING_CASE,
        BAD_FIGURE,
    ],
)
def test_error_details_never_echo_input_text(fault):
    request = escalated_question()
    add_fault(request, fault)
    marker = "ConfidentialCustomerMessage"
    request["content"] = marker
    request["draft"]["paragraphs"][0] += " " + marker
    actual = assert_result(request, error(*fault))
    assert marker not in json.dumps(actual)


def test_unexpected_fault_returns_internal_error(monkeypatch):
    def fail(params):
        raise RuntimeError("Confidential customer message")

    monkeypatch.setattr(runtime, "_execute", fail, raising=False)
    assert_result(
        general_question(),
        {
            "status": "error",
            "error": {
                "code": "INTERNAL_ERROR",
                "detail": {"reason": "internal_error", "exception": "RuntimeError"},
            },
        },
    )
