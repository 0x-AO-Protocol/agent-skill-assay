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
SKILL = runtime.AfterSalesResolutionDrafterSkill()
SKILL_ID = "customer_support/after_sales_resolution_drafter"
PAIRS = (
    ("operator_topic_scaffold_params.json", "expected_operator_topic_scaffold.json"),
    (
        "documented_answer_awaiting_approval_params.json",
        "expected_documented_answer_awaiting_approval.json",
    ),
    (
        "approved_vendor_escalation_with_lead_params.json",
        "expected_approved_vendor_escalation_with_lead.json",
    ),
    ("rejected_late_decline_params.json", "expected_rejected_late_decline.json"),
    (
        "approval_without_approver_params.json",
        "expected_approval_without_approver.json",
    ),
    (
        "run_date_not_a_calendar_day_params.json",
        "expected_run_date_not_a_calendar_day.json",
    ),
    (
        "repeated_section_reference_params.json",
        "expected_repeated_section_reference.json",
    ),
    ("topic_on_both_lists_params.json", "expected_topic_on_both_lists.json"),
    ("issue_already_resolved_params.json", "expected_issue_already_resolved.json"),
    ("answer_without_statement_params.json", "expected_answer_without_statement.json"),
    (
        "statement_with_unsupplied_section_params.json",
        "expected_statement_with_unsupplied_section.json",
    ),
    (
        "statement_without_citation_params.json",
        "expected_statement_without_citation.json",
    ),
    ("closing_without_caveat_params.json", "expected_closing_without_caveat.json"),
    (
        "figure_not_in_cited_excerpt_params.json",
        "expected_figure_not_in_cited_excerpt.json",
    ),
    (
        "conflict_and_closed_issue_params.json",
        "expected_conflict_and_closed_issue.json",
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
    "name": "After Sales Resolution Drafter",
    "description": "Routes a client's after-sales issue by topic and checks the citations, \
caveats and figures of the reply that the caller's agent writes.",
    "issuer": {
        "name": "Masa",
        "email": "masa88keith@gmail.com",
        "github": "mrmasa88",
        "org": "AO",
    },
    "icon": "life-buoy",
    "color": "#305f8d",
    "ui_schema": {
        "type": "card",
        "fields": [
            {"key": "routing_action", "label": "Routing action"},
            {"key": "within_response_window", "label": "Within response window"},
            {"key": "issue_tracking.state_on_release", "label": "State on release"},
            {"key": "escalation.required", "label": "Escalation required"},
            {"key": "expansion_lead.flagged", "label": "Expansion lead flagged"},
        ],
    },
}
PINS = (
    ("", "Routes a client's after-sales issue by topic and checks the citations, \
caveats and figures of the reply that the caller's agent writes."),
    ("", "The skill takes a client's open issue, the client account with its prior \
resolutions, the documentation excerpts that the caller selected, the topics \
the operator answers, the topics reserved for the vendor and the response \
window. It returns the routing of the issue, whether the response window was \
kept, the issue's tracking, an escalation block and an expansion-lead block. \
With `scaffold` it also returns the structure the reply must follow; with \
`check_draft` it checks the structure, references, citations, caveats and \
figures of the reply written by the caller's agent, reads the person's \
recorded decision, and returns the checked reply, its citations, the \
approval status and the account log entries for the caller to store."),
    ("", "The skill is deterministic and makes no model call: `execute()` reads only \
its request and uses no network, clock, file, environment or randomness, so \
identical requests return identical results on the same Python version, \
whose Unicode database decides which characters the first step of the figure \
rule reads as decimal digits, and no returned value depends on the thread's \
decimal context or on the hash seed. The repository runs its static and \
dynamic guards over the bundle as pre-merge checks."),
    ("1. ", "It reads only the request and never changes it; it sends, delivers and \
stores nothing, and it does not wait for the person's decision, which it \
takes as an input."),
    (
        "2. ",
        "It returns either a result or an error envelope with one code from a closed \
registry; an unexpected fault returns `INTERNAL_ERROR` instead of raising an \
exception.",
    ),
    ("3. ", "It returns every checked reply for a person's decision and reports that \
decision in `approval_status`; a reply that fails a check returns an error, \
never a result."),
    ("- ", "The caller's agent writes the reply, in English, from the scaffold; the \
skill writes no reply text, checks the reply it receives and fails closed at \
the first breach."),
    (
        "- ",
        "The caller selects the documentation excerpts for the issue and passes each \
with its section reference; the skill reads each excerpt's text only to \
validate it and to check the figures of the statements that cite it, and \
never returns that text.",
    ),
    ("- ", "The caller measures the elapsed hours, supplies the run date and declares \
the expansion signal of the issue."),
    (
        "- ",
        "The caller records the person's decision before a `check_draft` call, sends \
the reply only after a result with `approval_status` `approved` for it, \
passes an escalation to the vendor named in `escalation.vendor_ref` and \
stores each account log entry once per `entry_ref`.",
    ),
    (
        "- ",
        "The person who reviews the reply judges its meaning: whether each statement \
agrees with the excerpts it cites, whether the reply is correct and suitable \
for the client, and whether the opening and the closing stay clear of any \
answer on a matter reserved for the vendor or outside scope. Passing the \
checks establishes none of these.",
    ),
    ("- ", "Not for routing by reading the text of an issue: routing follows the topic \
identifier and the two topic lists only."),
    ("- ", "Not for writing, approving or sending a reply: the skill checks a reply \
that the caller's agent wrote and that a person decides on."),
    ("- ", "Not for a live or in-person consultation with the client."),
    (
        "- `scaffold`: ",
        "validates the case and returns the routing, the window, the tracking, the \
escalation and expansion-lead blocks and the reply scaffold.",
    ),
    (
        "- `check_draft`: ",
        "does the same derivations, checks the reply and the recorded decision, and \
returns the checked reply, its citations, the approval status and the \
account log entries.",
    ),
    ("", "The request is a JSON object, and an unknown key is refused at every level. \
Integers are JSON integers written without a fraction or an exponent, and a \
boolean is not an integer; every other scalar is a JSON string. Each pattern \
below must match the whole value, in ASCII, so a trailing line feed fails."),
    ("- ", "Reference (`account_ref`, `issue_ref`, `resolution_ref`, `vendor_ref`, \
`approver_ref`): `[A-Z0-9][A-Z0-9-]{2,31}`, 3 to 32 characters."),
    ("- ", "Topic identifier (`topic_id` and every entry of the two topic lists): \
`[a-z][a-z0-9_]{1,39}`, 2 to 40 characters."),
    ("- ", "Section reference (`section_ref`): `[A-Za-z0-9][A-Za-z0-9._-]{0,31}`, 1 to \
32 characters."),
    ("- ", "Date: `YYYY-MM-DD` in ASCII digits, naming a real calendar date."),
    ("- ", "Hours (`elapsed_hours`): a decimal string matching \
`(0|[1-9][0-9]{0,4})(\\.[0-9]{1,2})?`, with up to five integer digits, no \
leading zero and at most two decimals."),
    ("- ", "One-line text (each excerpt `text` and every part of `draft`): a string \
within its stated length in code points, with no control character (U+0000 \
to U+001F and U+007F to U+009F) and no unpaired surrogate; a non-empty one \
must not consist of spaces (U+0020) only. U+00A0, U+2028, U+2029 and every \
other character not refused above are ordinary content."),
    ("", "Check 1 uses the following field order."),
    ("- `action`: ", "required; `scaffold` or `check_draft`."),
    (
        "- `as_of_date`: ",
        "required date of this run; every log entry carries it, and no `resolved_on` \
may be after it.",
    ),
    (
        "- `account`: ",
        "required object with exactly the keys `account_ref` (reference) and \
`prior_resolutions`, an array of 0 to 100 objects, each with exactly the \
keys `resolution_ref` (reference, unique among them), `issue_ref` \
(reference), `topic_id` (topic identifier) and `resolved_on` (date).",
    ),
    (
        "- `authority_scope`: ",
        "required object with exactly the keys `operator_topics` (1 to 100 unique \
topic identifiers: the topics the operator answers), `vendor_topics` (0 to \
100 unique topic identifiers: the topics reserved for the vendor) and \
`vendor_ref` (reference of the vendor an escalation goes to).",
    ),
    (
        "- `issue`: ",
        "required object with exactly the keys `issue_ref` (reference), `topic_id` \
(topic identifier), `status` (`new`, `acknowledged`, `in_progress`, \
`escalated`, `resolved` or `closed`), `elapsed_hours` (hours since the \
client raised the issue) and `expansion_signal` (`none`, `upgrade_inquiry` \
or `additional_service_inquiry`, as the caller declares it).",
    ),
    (
        "- `response_window_hours`: ",
        "required JSON integer from 1 to 720, written without a fraction or an \
exponent.",
    ),
    (
        "- `vendor_documentation`: ",
        "required array of 1 to 50 excerpts, each an object with exactly the keys \
`section_ref` (section reference, unique, and equal to neither `issue_ref` \
nor `account_ref`) and `text` (one-line text of 1 to 2,000 code points).",
    ),
    ("- `draft`: ", "the caller's reply, required with `check_draft` and refused with \
`scaffold`: an object with exactly the keys `opening` (one-line text of 0 to \
300 code points), `statements` (an array of 0 to 12 strings, each one-line \
text of 1 to 600 code points) and `closing` (one-line text of 1 to 600 code \
points)."),
    (
        "- `approval`: ",
        "the person's recorded decision, required with `check_draft` and refused \
with `scaffold`: an object with the key `decision` (`pending`, `approved` or \
`rejected`) and the key `approver_ref` (reference), which is required with \
`approved` or `rejected` and refused with `pending`.",
    ),
    ("", "A reply holds at most 8,100 code points in all (300 + 12 x 600 + 600); a \
reply over any bound is refused with `INVALID_REQUEST` before any reply \
check reads its content."),
    ("- ", "An issue whose `topic_id` is in `operator_topics` gets `routing_action` \
`answer` and `state_on_release` `resolved`, and its reply holds 1 to 12 \
statements."),
    ("- ", "An issue whose `topic_id` is in `vendor_topics` gets `routing_action` \
`escalate_to_vendor` and `state_on_release` `escalated`, and its reply holds \
no statement."),
    ("- ", "An issue whose `topic_id` is on neither list gets `routing_action` \
`decline_out_of_scope` and `state_on_release` `closed`, and its reply holds \
no statement."),
    ("", "Escalation template: `Issue {ISSUE} on account {ACCOUNT} concerns topic \
{TOPIC}, which is reserved for vendor {VENDOR}, and is escalated for the \
vendor's answer.`, with `issue_ref`, `account_ref`, the issue's `topic_id` \
and `vendor_ref` in its slots."),
    ("", "Expansion template: `Account {ACCOUNT} raised {PHRASE} in issue {ISSUE}.`, \
where PHRASE is `an upgrade inquiry` for `upgrade_inquiry` and `an inquiry \
about an additional service` for `additional_service_inquiry`."),
    ("", "The braces mark the slots of a template, and a rendered summary holds no \
braces; every slot holds an identifier of the request or, for PHRASE, one of \
its two fixed phrases, so no free text of the caller enters a summary."),
    ("", "The required caveats are fixed English sentences, listed in this order, \
each when its condition holds:"),
    (
        "- `documentation_scope`: ",
        "required with `answer`; its text is `This reply is limited to the \
documentation sections cited above.`",
    ),
    (
        "- `vendor_referral`: ",
        "required with `escalate_to_vendor`; its text is `Your question concerns a \
matter reserved for the vendor and has been passed to the vendor for an \
answer.`",
    ),
    (
        "- `outside_scope`: ",
        "required with `decline_out_of_scope`; its text is `Your question is outside \
the support we provide, so we cannot answer it here.`",
    ),
    (
        "- `late_acknowledgement`: ",
        "required when `within_response_window` is false; its text is `We are sorry \
that this acknowledgement reaches you after our response window.`",
    ),
    ("", "The reply has three kinds of slot, `opening`, each entry of `statements` \
and `closing`; the structure rule counts the statements, the bracket and \
figure rules apply to every slot, the citation rule applies to each \
statement and the caveat rule to `closing`."),
    ("- ", "Structure: with `answer` the reply holds 1 to 12 statements; with \
`escalate_to_vendor` or `decline_out_of_scope` it holds none, so a referred \
or declined reply is made of its opening, which may be empty, and its \
closing, which must hold every required caveat, that route's fixed caveat \
among them."),
    ("- ", "Brackets: a bracketed token is `[`, an identifier matching \
`[A-Za-z0-9][A-Za-z0-9._-]{0,63}`, and `]`, and every `[` and `]` of a slot \
must belong to one. A statement may bracket a supplied `section_ref`, \
`issue_ref` or `account_ref`; the opening and the closing may bracket only \
`issue_ref` or `account_ref`."),
    (
        "- ",
        "Citations: each statement brackets at least one supplied `section_ref`, and \
the excerpts it brackets are its cited excerpts.",
    ),
    ("- ", "Caveats: each required caveat occurs in `closing` exactly as written, \
character for character; other text may come before or after it."),
    ("- ", "Figures: each bracketed token, brackets included, is first \
replaced by one space, and then each slot is read in the four steps below; a \
slot that breaks a step fails the reply."),
    ("1. ", "A character that Unicode classes as a decimal digit, other than ASCII `0` \
to `9` (for example a fullwidth or an Arabic-Indic digit), fails the reply."),
    ("2. ", "A token is a maximal run of ASCII letters, digits and `_`. A token that \
holds a digit and also a letter or `_` is supported only when the whole \
token is an admitted identifier or a token of an admitted text of the slot."),
    ("3. ", "The words two, three, four, five, six, seven, eight, nine, ten, eleven, \
twelve, thirteen, fourteen, fifteen, sixteen, seventeen, eighteen, nineteen, \
twenty, thirty, forty, fifty, sixty, seventy, eighty, ninety, hundred, \
thousand, million, billion, trillion, double, twice, triple, doubled, \
tripled and halved are figures. Each is matched as a whole word (a maximal \
run of ASCII letters) in any mix of upper and lower case, and is supported \
only when it occurs as a word in an admitted text of the slot."),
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
    ("", "A number is supported only when the identical run occurs as a number in an \
admitted text of the slot, the numbers of that text being read by the same \
steps; nothing is removed or rounded first, so `1,200` is not supported by \
`1200`, and `.5` is supported only by `.5` itself, not by `0.5` or `5`."),
    ("", "In a run such as `v2.5`, step 2 reads the token `v2` first, and step 4 then \
reads the remaining `.5` as a number; each must be supported."),
    ("", "The admitted identifiers are `issue_ref`, `account_ref`, `vendor_ref`, \
every supplied `section_ref` and every topic identifier of the request."),
    ("", "The admitted texts of a statement are the excerpts that statement cites, so \
each statement's figures are checked against its own citations and not \
against the other excerpts; the admitted texts of `closing` are its required \
caveats; `opening` has no admitted text, so a number or a listed number word \
in the opening fails, while a token that is a whole admitted identifier can \
still pass there."),
    ("", "No date is admitted as such: each digit run of a date in a slot is read as \
a number and needs the identical number in an admitted text of the slot."),
    ("", "Superscript and circled digits, single-character fractions, Roman numerals, \
CJK numerals and number words that are not on the list above are not read as \
figures; they stay with the person who reviews the reply."),
    ("- `status`: ", "`completed` for a result, or `error` for an error envelope with \
`error.code` and `error.detail`."),
    (
        "- `routing_action`: ",
        "`answer`, `escalate_to_vendor` or `decline_out_of_scope`, by the routing \
rules.",
    ),
    (
        "- `approval_status`: ",
        "`check_draft` only; `awaiting_approval` for the decision `pending`, \
`approved` for `approved` and `rejected` for `rejected`.",
    ),
    (
        "- `within_response_window`: ",
        "true when `elapsed_hours` is at most `response_window_hours`, the window \
being inclusive, and false otherwise; the comparison is exact.",
    ),
    (
        "- `issue_tracking`: ",
        "`issue_ref`, `topic_id`, `current_state` (the supplied `status`), \
`state_on_release` (the state the issue takes when the approved reply goes \
out), `closure_on_release` (true when that state is `resolved` or `closed`) \
and `related_prior_resolutions` (the `resolution_ref` of every prior \
resolution with the issue's `topic_id`, in input order, or an empty array).",
    ),
    (
        "- `escalation`: ",
        "with `escalate_to_vendor`, `required` true, `vendor_ref` from \
`authority_scope` and `summary` from the escalation template; with the other \
routings, `required` false, `vendor_ref` null and `summary` null.",
    ),
    (
        "- `expansion_lead`: ",
        "with `expansion_signal` `none`, `flagged` false, `signal` `none` and \
`summary` null; otherwise `flagged` true, `signal` the declared code and \
`summary` from the expansion template.",
    ),
    (
        "- `reply_scaffold`: ",
        '`scaffold` only; in this order, `statement_count` (`{"min": 1, "max": \
12}` with `answer`, `{"min": 0, "max": 0}` otherwise), \
`opening_max_code_points` 300, `statement_max_code_points` 600, \
`closing_max_code_points` 600, `citable_sections` (every supplied \
`section_ref` in input order with `answer`, an empty array otherwise), \
`bracketable_references` (`issue_ref`, then `account_ref`) and \
`required_caveats` (objects with `caveat_id` and `text`, in the order of the \
caveat list).',
    ),
    (
        "- `documentation_citations`: ",
        "`check_draft` only; each supplied `section_ref` bracketed in the \
statements, once, in order of first appearance (statement order, then \
position in the statement), or an empty array when the reply holds no \
statement.",
    ),
    (
        "- `draft_response`: ",
        "`check_draft` only; the opening when it is not empty, the statements joined \
with one space when there are any, and the closing, these parts joined with \
two line feeds and none of their characters changed.",
    ),
    (
        "- `account_log_entries`: ",
        "`check_draft` only; one entry for each account log row whose condition \
holds, in row order.",
    ),
    ("", "A `scaffold` result holds, in this order: `status`, `routing_action`, \
`within_response_window`, `issue_tracking`, `escalation`, `expansion_lead` \
and `reply_scaffold`."),
    ("", "A `check_draft` result holds, in this order: `status`, `routing_action`, \
`approval_status`, `within_response_window`, `issue_tracking`, `escalation`, \
`expansion_lead`, `documentation_citations`, `draft_response` and \
`account_log_entries`."),
    ("", "Dates are written `YYYY-MM-DD`, and supplied identifiers and reply parts \
are returned exactly as received."),
    ("", "The account log rows, each written when its condition holds:"),
    ("1. ", "`reply_awaiting_approval`, when the decision is `pending`."),
    ("2. ", "`reply_approved`, when the decision is `approved`."),
    ("3. ", "`reply_rejected`, when the decision is `rejected`."),
    ("4. ", "`resolution_recorded`, when the decision is `approved` and the routing is \
`answer`."),
    ("5. ", "`vendor_escalation_recorded`, when the decision is `approved` and the \
routing is `escalate_to_vendor`."),
    ("6. ", "`expansion_lead_recorded`, when `expansion_signal` is other than `none`."),
    ("", "Each log entry holds, in this order: `entry_ref` (`issue_ref`, a hyphen, \
the letter `L` and its row number, such as `ISS-2041-L2`), `entry_date` \
(`as_of_date`), `account_ref`, `issue_ref`, `entry_type`, `routing_action` \
and `approver_ref` (from the approval, or null with `pending`). The same \
request gives the same entries, so the caller can store each entry once per \
`entry_ref`."),
    ("", "An error envelope with a code from the error registry means the request did \
not meet the contract: correct the input rather than retry it unchanged. The \
fault code `INTERNAL_ERROR` is not a contract violation; its `detail` holds \
only `reason` and `exception`."),
    ("", 'A code from the error registry returns `{"status": "error", "error": \
{"code": CODE, "detail": {"reason": REASON, "path": PATH}}}` and no \
routing, reply, block or log entry; REASON is a fixed lowercase token, and \
`path` is present only when the failing value has one.'),
    ("", "`path` names the failing value by listed key names joined with `.` and \
array indexes in brackets, such as `draft.statements[1]` or \
`account.prior_resolutions[0].resolved_on`. For an unknown key, `path` names \
the object that holds it, never the key itself, and there is no `path` when \
the unknown key is at the top level or when the parameters are not an \
object."),
    ("", "In each object, an unknown key is reported before the listed keys are \
checked."),
    ("", "No detail repeats input text: `reason` is fixed and `path` is built only \
from listed key names and indexes."),
    ("", "The checks run in the order below, and the first failing check \
decides the code; nothing after it runs. Within a check, fields follow the \
field list, except that check 3 uses the sequence stated in its own row. Each \
pass takes array entries by index and the keys of an entry in their listed \
order. `scaffold` runs checks 1 to 5. Each reply rule (checks 7 to 10) is \
checked over the slots it applies to, in the order opening, statements, \
closing, before the next rule."),
    ("1. ", "`INVALID_REQUEST`: the parameters are not an object; `action` is absent, \
not a string or not one of the two actions; a key is unknown or missing at \
any level; a value has the wrong JSON type; an integer or an array count is \
outside its bounds; a reference, topic identifier, section reference or \
hours value breaks its pattern; a one-line text breaks its rule or its \
length; a value is outside its closed set; `draft` or `approval` is absent \
with `check_draft` or present with `scaffold`; or `approver_ref` is absent \
with `approved` or `rejected`, or present with `pending`."),
    (
        "2. ",
        "`INVALID_DATE`: `as_of_date` or a `resolved_on` breaks the date pattern or \
names no calendar date, or a `resolved_on` is after `as_of_date`.",
    ),
    ("3. ", "`DUPLICATE_IDENTIFIER`: a topic twice in `operator_topics`, a topic twice \
in `vendor_topics`, a `section_ref` twice, a `section_ref` equal to \
`issue_ref` or `account_ref`, or a `resolution_ref` twice, checked in that \
order."),
    (
        "4. ",
        "`AUTHORITY_CONFLICT`: a topic identifier on both topic lists; `path` names \
the first such entry of `operator_topics`.",
    ),
    ("5. ", "`ISSUE_ALREADY_CLOSED`: `issue.status` is `resolved` or `closed`."),
    ("6. ", "`DRAFT_STRUCTURE_MISMATCH`: `answer` with no statement, or \
`escalate_to_vendor` or `decline_out_of_scope` with one or more statements."),
    ("7. ", "`DRAFT_UNKNOWN_REFERENCE`: a slot breaks the bracket rule, with a `[` or \
`]` outside a bracketed token or a bracketed identifier that the slot may \
not bracket."),
    (
        "8. ",
        "`DRAFT_CITATION_MISSING`: a statement brackets no supplied `section_ref`.",
    ),
    ("9. ", "`DRAFT_CAVEAT_MISSING`: a required caveat does not occur in `closing`."),
    ("10. ", "`DRAFT_UNSUPPORTED_FIGURE`: a slot breaks the figure rule."),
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
    ("- ", "English only: the caveats, the templates and the number-word list are \
English, and the skill does not check the language of the reply."),
    ("- ", "One issue per call: the skill keeps no state between calls, and \
`account.prior_resolutions` is its only record of earlier issues."),
)
COPIES = (
    ("manifest.yaml", "short_description", 0),
    ("card.json", "/description", 0),
    ("skill.py", "module_docstring", 0),
    ("manifest.yaml", "description", 1),
    ("manifest.yaml", "constitution[0]", 3),
    ("manifest.yaml", "constitution[1]", 4),
    ("manifest.yaml", "constitution[2]", 5),
    ("manifest.yaml", "parameters.action.description", 24),
    ("skill.py", "PARAMETERS.action.description", 24),
    ("manifest.yaml", "parameters.as_of_date.description", 25),
    ("skill.py", "PARAMETERS.as_of_date.description", 25),
    ("manifest.yaml", "parameters.account.description", 26),
    ("skill.py", "PARAMETERS.account.description", 26),
    ("manifest.yaml", "parameters.authority_scope.description", 27),
    ("skill.py", "PARAMETERS.authority_scope.description", 27),
    ("manifest.yaml", "parameters.issue.description", 28),
    ("skill.py", "PARAMETERS.issue.description", 28),
    ("manifest.yaml", "parameters.response_window_hours.description", 29),
    ("skill.py", "PARAMETERS.response_window_hours.description", 29),
    ("manifest.yaml", "parameters.vendor_documentation.description", 30),
    ("skill.py", "PARAMETERS.vendor_documentation.description", 30),
    ("manifest.yaml", "parameters.draft.description", 31),
    ("skill.py", "PARAMETERS.draft.description", 31),
    ("manifest.yaml", "parameters.approval.description", 32),
    ("skill.py", "PARAMETERS.approval.description", 32),
    ("manifest.yaml", "outputs.status.description", 61),
    ("manifest.yaml", "outputs.routing_action.description", 62),
    ("manifest.yaml", "outputs.approval_status.description", 63),
    ("manifest.yaml", "outputs.within_response_window.description", 64),
    ("manifest.yaml", "outputs.issue_tracking.description", 65),
    ("manifest.yaml", "outputs.escalation.description", 66),
    ("manifest.yaml", "outputs.expansion_lead.description", 67),
    ("manifest.yaml", "outputs.reply_scaffold.description", 68),
    ("manifest.yaml", "outputs.documentation_citations.description", 69),
    ("manifest.yaml", "outputs.draft_response.description", 70),
    ("manifest.yaml", "outputs.account_log_entries.description", 71),
    ("request.schema.json", "/description", 102),
    ("output.schema.json", "/description", 102),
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


def test_scaffold_for_operator_topic_lists_sections_and_caveat():
    request = load_fixture("operator_topic_scaffold_params.json")
    expected = load_fixture("expected_operator_topic_scaffold.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_documented_answer_awaits_approval():
    request = load_fixture("documented_answer_awaiting_approval_params.json")
    expected = load_fixture("expected_documented_answer_awaiting_approval.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_approved_vendor_escalation_with_expansion_lead():
    request = load_fixture("approved_vendor_escalation_with_lead_params.json")
    expected = load_fixture("expected_approved_vendor_escalation_with_lead.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_rejected_decline_after_window_needs_two_caveats():
    request = load_fixture("rejected_late_decline_params.json")
    expected = load_fixture("expected_rejected_late_decline.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_approval_without_approver_is_invalid_request():
    request = load_fixture("approval_without_approver_params.json")
    expected = load_fixture("expected_approval_without_approver.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_run_date_thirtieth_of_february_is_invalid_date():
    request = load_fixture("run_date_not_a_calendar_day_params.json")
    expected = load_fixture("expected_run_date_not_a_calendar_day.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_repeated_section_reference_is_duplicate_identifier():
    request = load_fixture("repeated_section_reference_params.json")
    expected = load_fixture("expected_repeated_section_reference.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_topic_on_both_lists_is_authority_conflict():
    request = load_fixture("topic_on_both_lists_params.json")
    expected = load_fixture("expected_topic_on_both_lists.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_resolved_issue_is_already_closed():
    request = load_fixture("issue_already_resolved_params.json")
    expected = load_fixture("expected_issue_already_resolved.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_answer_without_statement_is_structure_mismatch():
    request = load_fixture("answer_without_statement_params.json")
    expected = load_fixture("expected_answer_without_statement.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_unsupplied_section_is_unknown_reference():
    request = load_fixture("statement_with_unsupplied_section_params.json")
    expected = load_fixture("expected_statement_with_unsupplied_section.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_statement_without_citation_is_refused():
    request = load_fixture("statement_without_citation_params.json")
    expected = load_fixture("expected_statement_without_citation.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_closing_without_caveat_is_refused():
    request = load_fixture("closing_without_caveat_params.json")
    expected = load_fixture("expected_closing_without_caveat.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_figure_absent_from_cited_excerpt_is_unsupported():
    request = load_fixture("figure_not_in_cited_excerpt_params.json")
    expected = load_fixture("expected_figure_not_in_cited_excerpt.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_conflict_and_closed_issue_give_earlier_code():
    request = load_fixture("conflict_and_closed_issue_params.json")
    expected = load_fixture("expected_conflict_and_closed_issue.json")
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
        "routing_action": "string",
        "approval_status": "string",
        "within_response_window": "boolean",
        "issue_tracking": "object",
        "escalation": "object",
        "expansion_lead": "object",
        "reply_scaffold": "object",
        "documentation_citations": "array",
        "draft_response": "string",
        "account_log_entries": "array",
    }
    for prop in outputs.values():
        assert set(prop) == {"type", "description"}


def test_manifest_constitution_lists_two_to_five_rules():
    rules = MANIFEST["constitution"].splitlines()
    assert 2 <= len(rules) == 3 <= 5
    for number, rule in enumerate(rules, 1):
        assert rule.startswith(f"{number}. ") and rule.endswith(".")


def test_manifest_serves_exactly_the_claimed_dwa():
    assert MANIFEST["serves_dwa"] == {"onet_release": "31.0", "ids": ["4.A.4.b.6.b.3"]}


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
        "as_of_date": "string",
        "account": "object",
        "authority_scope": "object",
        "issue": "object",
        "response_window_hours": "integer",
        "vendor_documentation": "array",
        "draft": "object",
        "approval": "object",
    }
    assert fields["action"]["enum"] == ["scaffold", "check_draft"]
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
    assert bundle["class"] is bundle["module"].AfterSalesResolutionDrafterSkill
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
from skills.customer_support.after_sales_resolution_drafter.skill import AfterSalesResolutionDrafterSkill

if sys.argv[1] == "altered":
    for context in (decimal.DefaultContext, decimal.getcontext()):
        context.prec = 3
        context.rounding = decimal.ROUND_DOWN
        context.Emax = 2
        context.capitals = 0
        context.traps[decimal.Inexact] = True
        context.traps[decimal.Rounded] = True

skill = AfterSalesResolutionDrafterSkill()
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


_PRIOR = "account.prior_resolutions"
_PREVIOUS = _PRIOR + "[0]"
_RESOLVED = _PREVIOUS + ".resolved_on"
_OPERATOR = "authority_scope.operator_topics"
_VENDOR = "authority_scope.vendor_topics"
_DOCS = "vendor_documentation"
_SECTION = _DOCS + "[0].section_ref"
_EXCERPT = _DOCS + "[0].text"
_STATEMENTS = "draft.statements"
_FIRST = _STATEMENTS + "[0]"
_REQUIRED_FIELDS = (
    "action",
    "as_of_date",
    "account",
    "account.account_ref",
    _PRIOR,
    _PREVIOUS + ".resolution_ref",
    _PREVIOUS + ".issue_ref",
    _PREVIOUS + ".topic_id",
    _RESOLVED,
    "authority_scope",
    _OPERATOR,
    _VENDOR,
    "authority_scope.vendor_ref",
    "issue",
    "issue.issue_ref",
    "issue.topic_id",
    "issue.status",
    "issue.elapsed_hours",
    "issue.expansion_signal",
    "response_window_hours",
    _DOCS,
    _SECTION,
    _EXCERPT,
    "draft",
    "draft.opening",
    _STATEMENTS,
    "draft.closing",
    "approval",
    "approval.decision",
)
_ARRAY_MEMBERS = (_PREVIOUS, _OPERATOR + "[0]", _VENDOR + "[0]", _DOCS + "[0]", _FIRST)


def _answer_pair():
    return (
        load_fixture("documented_answer_awaiting_approval_params.json"),
        load_fixture("expected_documented_answer_awaiting_approval.json"),
    )


def _at_path(params, path):
    names = re.findall(r"[a-z_]+|[0-9]+", path)
    keys = [int(word) if word[0] in "0123456789" else word for word in names]
    parent = params
    for key in keys[:-1]:
        parent = parent[key]
    return parent, keys[-1]


def _replace_field(params, path, value):
    parent, key = _at_path(params, path)
    parent[key] = value


@pytest.mark.parametrize("field", _REQUIRED_FIELDS)
def test_missing_request_fields(field):
    request, _ = _answer_pair()
    parent, key = _at_path(request, field)
    del parent[key]
    assert_result(request, error("INVALID_REQUEST", "missing_key", field))


@pytest.mark.parametrize("field", _REQUIRED_FIELDS + _ARRAY_MEMBERS)
def test_null_request_fields(field):
    request, _ = _answer_pair()
    _replace_field(request, field, None)
    assert_result(request, error("INVALID_REQUEST", "wrong_type", field))


@pytest.mark.parametrize("field", ("draft", "approval"))
def test_scaffold_excludes_reply_and_approval(field):
    request = load_fixture("operator_topic_scaffold_params.json")
    request[field] = _answer_pair()[0][field]
    assert_result(request, error("INVALID_REQUEST", "not_allowed", field))


@pytest.mark.parametrize("decision", ["approved", "rejected"])
def test_identified_decisions(decision):
    request, _ = _answer_pair()
    request["approval"]["decision"] = decision
    path = "approval.approver_ref"
    assert_result(request, error("INVALID_REQUEST", "missing_key", path))
    for value, reason in [
        (True, "wrong_type"),
        ("a12", "invalid_value"),
        ("\udfff", "invalid_value"),
    ]:
        _replace_field(request, path, value)
        assert_result(request, error("INVALID_REQUEST", reason, path))


def _bad_fields():
    for field, values in (
        ("action", ("resolve", "check_draft\n")),
        ("account.account_ref", ("A" * 33, "abc", "AB", "-AB", "ABC\n")),
        (_PREVIOUS + ".resolution_ref", ("abz",)),
        (_PREVIOUS + ".issue_ref", ("ab",)),
        (_PREVIOUS + ".topic_id", ("TOPIC",)),
        (_OPERATOR + "[0]", ("a", "a" * 41, "_topic", "topic.abc", "abc\n")),
        (_VENDOR + "[0]", ("123", "b@")),
        ("authority_scope.vendor_ref", ("VEN!",)),
        ("issue.issue_ref", ("id",)),
        ("issue.topic_id", ("1abc", "UPPER")),
        ("issue.status", ("archived",)),
        (
            "issue.elapsed_hours",
            ("100000", "0.001", "00", "-1", "1e2", ".5", "1.", "2\n", "\u0661"),
        ),
        ("issue.expansion_signal", ("service",)),
        (_SECTION, ("", "A" * 33, "-AB", "AB\n", "file/name")),
        ("approval.decision", ("sent",)),
    ):
        for value in values:
            yield field, value, "invalid_value"
    for field, value in (
        (_PRIOR, [{}] * 101),
        (_OPERATOR, []),
        (_OPERATOR, ["topic"] * 101),
        (_VENDOR, ["topic"] * 101),
        ("response_window_hours", 0),
        ("response_window_hours", 721),
        (_DOCS, []),
        (_DOCS, [{}] * 51),
        (_EXCERPT, ""),
        (_EXCERPT, "x" * 2001),
        ("draft.opening", "x" * 301),
        (_STATEMENTS, ["x"] * 13),
        (_FIRST, ""),
        (_FIRST, "x" * 601),
        ("draft.closing", ""),
        ("draft.closing", "x" * 601),
    ):
        yield field, value, "out_of_bounds"
    for field in (_EXCERPT, "draft.opening", _FIRST, "draft.closing"):
        for bad in (" ", "\x00", "\n", "\x1f", "\x7f", "\x85", "\x9f"):
            yield field, bad, "invalid_value"
    for field in (*_REQUIRED_FIELDS, *_ARRAY_MEMBERS):
        request, _ = _answer_pair()
        parent, key = _at_path(request, field)
        if isinstance(parent[key], str) and field not in ("as_of_date", _RESOLVED):
            yield field, "\ud800", "invalid_value"
    for value in (True, False, "24", 24.0):
        yield "response_window_hours", value, "wrong_type"
    yield "approval.approver_ref", "APP-50", "not_allowed"


@pytest.mark.parametrize(
    "field,value,reason",
    list(_bad_fields()),
    ids=lambda v: "long" if isinstance(v, str) and len(v) > 80 else None,
)
def test_invalid_request_cases(field, value, reason):
    request, _ = _answer_pair()
    _replace_field(request, field, value)
    assert_result(request, error("INVALID_REQUEST", reason, field))


@pytest.mark.parametrize("state", ["new", "acknowledged", "in_progress", "escalated"])
def test_invalid_request_cases_at_accepted_bounds(state):
    request, expected = _answer_pair()
    issue = request["issue"]
    issue["status"] = state
    expected["issue_tracking"]["current_state"] = state
    request["account"]["prior_resolutions"] = []
    expected["issue_tracking"]["related_prior_resolutions"] = []
    scope = request["authority_scope"]
    scope.update(operator_topics=["data_export"], vendor_topics=[], vendor_ref="ABC")
    request["vendor_documentation"] = [{"section_ref": "A", "text": "x"}]
    draft = request["draft"]
    draft["opening"] = "o" * 300
    draft["statements"] = ["[A]".ljust(600)] * 12
    draft["closing"] = draft["closing"].ljust(600)
    expected["documentation_citations"] = ["A"]
    expected["draft_response"] = "\n\n".join(
        [draft["opening"], " ".join(draft["statements"]), draft["closing"]]
    )
    assert_result(request, expected)
    request["account"]["prior_resolutions"] = [
        {
            "resolution_ref": f"PREV-{i}",
            "issue_ref": "ABC",
            "topic_id": "aa" if i % 2 else "data_export",
            "resolved_on": request["as_of_date"],
        }
        for i in range(100)
    ]
    expected["issue_tracking"]["related_prior_resolutions"] = [
        f"PREV-{i}" for i in range(0, 100, 2)
    ]
    scope["operator_topics"].extend(f"op{i}" for i in range(99))
    scope["vendor_topics"] = ["v" * 40] + [f"vendor{i}" for i in range(99)]
    scope["vendor_ref"] = "K" * 32
    request["vendor_documentation"].extend(
        {"section_ref": str(i).rjust(32, "S"), "text": "m" * 2000} for i in range(49)
    )
    assert_result(request, expected)


@pytest.mark.parametrize("text", ["\u00a0", "\u2028", "\u2029"])
def test_non_control_characters_are_content(text):
    request, expected = _answer_pair()
    request["vendor_documentation"][0]["text"] += text
    draft = request["draft"]
    draft["opening"] = text
    draft["statements"][0] += text
    draft["closing"] += text
    expected["draft_response"] = "\n\n".join(
        [text, " ".join(draft["statements"]), draft["closing"]]
    )
    assert_result(request, expected)


@pytest.mark.parametrize("path", ["as_of_date", _RESOLVED])
@pytest.mark.parametrize(
    "value",
    [
        "0000-01-01",
        "2026-02-29",
        "2026-02-30",
        "2026-13-01",
        "2026-01-00",
        "2026-1-01",
        "2026-10-31\n",
        "\udfff",
    ],
)
def test_invalid_date_cases(path, value):
    request, _ = _answer_pair()
    _replace_field(request, path, value)
    assert_result(request, error("INVALID_DATE", "invalid_date", path))
    _replace_field(request, "as_of_date", "2024-02-29")
    _replace_field(request, _RESOLVED, "2024-03-01")
    assert_result(request, error("INVALID_DATE", "after_run_date", _RESOLVED))


@pytest.mark.parametrize(
    "holder",
    [
        None,
        "account",
        _PREVIOUS,
        "authority_scope",
        "issue",
        _DOCS + "[0]",
        "draft",
        "approval",
    ],
)
def test_error_paths(holder):
    request, _ = _answer_pair()
    if holder is None:
        target = request
    else:
        parent, key = _at_path(request, holder)
        target = parent[key]
    field = next(iter(target))
    del target[field]
    control = copy.deepcopy(request)
    path = holder + "." + field if holder else field
    target["personal"] = False
    expected = error("INVALID_REQUEST", "unknown_key", holder)
    assert_result(request, expected)
    assert_result(dict(reversed(request.items())), expected)
    assert_result(control, error("INVALID_REQUEST", "missing_key", path))
    assert_result("invalid", error("INVALID_REQUEST", "not_an_object"))
    request, _ = _answer_pair()
    request["draft"]["statements"][1] = True
    assert_result(
        request, error("INVALID_REQUEST", "wrong_type", "draft.statements[1]")
    )


def test_closing_figures_require_support_from_the_caveats():
    request, _ = _answer_pair()
    request["draft"]["closing"] += " Allow 24 hours."
    assert_result(
        request,
        error("DRAFT_UNSUPPORTED_FIGURE", "unsupported_figure", "draft.closing"),
    )
    closing = "Allow 24 hours."
    matching = [{"caveat_id": "notice", "text": closing}]
    different = [{"caveat_id": "notice", "text": "Allow 72 hours."}]
    assert runtime._closing_supported(closing, [], matching)
    assert not runtime._closing_supported(closing, [], different)
    assert not runtime._closing_supported(closing, [], [])


ANSWER_ROUTE = "answer"
VENDOR_ROUTE = "escalate_to_vendor"
DECLINE_ROUTE = "decline_out_of_scope"
ROUTE_CASES = (
    (ANSWER_ROUTE, "data_export", "resolved", True),
    (VENDOR_ROUTE, "billing_terms", "escalated", False),
    (DECLINE_ROUTE, "api_limits", "closed", True),
)
ROUTE_NOTICES = {
    ANSWER_ROUTE: (
        "documentation_scope",
        "This reply is limited to the documentation sections cited above.",
    ),
    VENDOR_ROUTE: (
        "vendor_referral",
        "Your question concerns a matter reserved for the vendor and has been "
        "passed to the vendor for an answer.",
    ),
    DECLINE_ROUTE: (
        "outside_scope",
        "Your question is outside the support we provide, so we cannot answer it here.",
    ),
}
LATE_NOTICE = (
    "We are sorry that this acknowledgement reaches you after our response window."
)
FIRST_SECTION = "DOC-3.1"
SECOND_SECTION = "DOC-3.4"
FIRST_STATEMENT = "draft.statements[0]"
SECOND_STATEMENT = "draft.statements[1]"


def pending_answer():
    return load_fixture("documented_answer_awaiting_approval_params.json")


def support_request(route, within=True):
    request = pending_answer()
    request["issue"]["topic_id"] = {
        ANSWER_ROUTE: "data_export",
        VENDOR_ROUTE: "billing_terms",
        DECLINE_ROUTE: "api_limits",
    }[route]
    request["issue"]["elapsed_hours"] = "24" if within else "24.01"
    if route != ANSWER_ROUTE:
        request["draft"]["statements"] = []
    request["draft"]["closing"] = ROUTE_NOTICES[route][1]
    if not within:
        request["draft"]["closing"] += " " + LATE_NOTICE
    return request


def as_scaffold(request):
    scaffold = copy.deepcopy(request)
    scaffold["action"] = "scaffold"
    del scaffold["draft"]
    del scaffold["approval"]
    return scaffold


def expected_blocks(request, route, within, related):
    issue = request["issue"]
    ref = issue["issue_ref"]
    account = request["account"]["account_ref"]
    vendor = request["authority_scope"]["vendor_ref"]
    signal = issue["expansion_signal"]
    release, closes = {
        ANSWER_ROUTE: ("resolved", True),
        VENDOR_ROUTE: ("escalated", False),
        DECLINE_ROUTE: ("closed", True),
    }[route]
    escalation = None
    if route == VENDOR_ROUTE:
        escalation = (
            f"Issue {ref} on account {account} concerns topic {issue['topic_id']}, "
            f"which is reserved for vendor {vendor}, and is escalated for the vendor's answer."
        )
    lead = {
        "none": None,
        "upgrade_inquiry": f"Account {account} raised an upgrade inquiry in issue {ref}.",
        "additional_service_inquiry": (
            f"Account {account} raised an inquiry about an additional service in issue {ref}."
        ),
    }[signal]
    return {
        "within_response_window": within,
        "issue_tracking": {
            "issue_ref": ref,
            "topic_id": issue["topic_id"],
            "current_state": issue["status"],
            "state_on_release": release,
            "closure_on_release": closes,
            "related_prior_resolutions": related,
        },
        "escalation": {
            "required": route == VENDOR_ROUTE,
            "vendor_ref": vendor if route == VENDOR_ROUTE else None,
            "summary": escalation,
        },
        "expansion_lead": {
            "flagged": signal != "none",
            "signal": signal,
            "summary": lead,
        },
    }


def expected_scaffold(request, route, within=True, related=None):
    if related is None:
        related = ["RES-301"] if route == ANSWER_ROUTE else []
    notice_id, notice = ROUTE_NOTICES[route]
    caveats = [{"caveat_id": notice_id, "text": notice}]
    if not within:
        caveats.append({"caveat_id": "late_acknowledgement", "text": LATE_NOTICE})
    limits = {"min": 1, "max": 12} if route == ANSWER_ROUTE else {"min": 0, "max": 0}
    sections = [row["section_ref"] for row in request["vendor_documentation"]]
    return {
        "status": "completed",
        "routing_action": route,
        **expected_blocks(request, route, within, related),
        "reply_scaffold": {
            "statement_count": limits,
            "opening_max_code_points": 300,
            "statement_max_code_points": 600,
            "closing_max_code_points": 600,
            "citable_sections": sections if route == ANSWER_ROUTE else [],
            "bracketable_references": [
                request["issue"]["issue_ref"],
                request["account"]["account_ref"],
            ],
            "required_caveats": caveats,
        },
    }


def expected_checked_reply(
    request,
    route=ANSWER_ROUTE,
    *,
    within=True,
    citations=None,
    log_rows=(1,),
    status="awaiting_approval",
    response=None,
):
    if citations is None:
        citations = [FIRST_SECTION, SECOND_SECTION] if route == ANSWER_ROUTE else []
    draft = request["draft"]
    if response is None:
        parts = (draft["opening"], " ".join(draft["statements"]), draft["closing"])
        response = "\n\n".join(part for part in parts if part)
    entry_names = {
        1: "reply_awaiting_approval",
        2: "reply_approved",
        3: "reply_rejected",
        4: "resolution_recorded",
        5: "vendor_escalation_recorded",
        6: "expansion_lead_recorded",
    }
    issue_ref = request["issue"]["issue_ref"]
    related = ["RES-301"] if route == ANSWER_ROUTE else []
    return {
        "status": "completed",
        "routing_action": route,
        "approval_status": status,
        **expected_blocks(request, route, within, related),
        "documentation_citations": citations,
        "draft_response": response,
        "account_log_entries": [
            {
                "entry_ref": issue_ref + "-L" + str(row),
                "entry_date": request["as_of_date"],
                "account_ref": request["account"]["account_ref"],
                "issue_ref": issue_ref,
                "entry_type": entry_names[row],
                "routing_action": route,
                "approver_ref": request["approval"].get("approver_ref"),
            }
            for row in log_rows
        ],
    }


@pytest.mark.parametrize("route,topic,state,closure", ROUTE_CASES)
@pytest.mark.parametrize("count", [0, 1, 12, 13])
def test_routing_table_rows(route, topic, state, closure, count):
    request = support_request(route)
    request["issue"]["topic_id"] = topic
    request["draft"]["statements"] = ["Read the schedule [DOC-3.1]."] * count
    scaffold = as_scaffold(request)
    expected = expected_scaffold(scaffold, route)
    expected["issue_tracking"]["state_on_release"] = state
    expected["issue_tracking"]["closure_on_release"] = closure
    assert_result(scaffold, expected)
    if count == 13:
        expected = error("INVALID_REQUEST", "out_of_bounds", "draft.statements")
    elif (route == ANSWER_ROUTE and count == 0) or (
        route != ANSWER_ROUTE and count > 0
    ):
        expected = error(
            "DRAFT_STRUCTURE_MISMATCH", "statement_count", "draft.statements"
        )
    else:
        expected = expected_checked_reply(
            request, route, citations=[FIRST_SECTION] if count else []
        )
    assert_result(request, expected)


@pytest.mark.parametrize("state", ["new", "acknowledged", "in_progress", "escalated"])
def test_related_resolutions_follow_input_order(state):
    request = as_scaffold(pending_answer())
    request["issue"]["status"] = state
    previous = request["account"]["prior_resolutions"][0]
    request["account"]["prior_resolutions"] = [
        dict(previous, resolution_ref="RES-598"),
        dict(previous, topic_id="user_access", resolution_ref="RES-214"),
        previous,
    ]
    assert_result(
        request,
        expected_scaffold(request, ANSWER_ROUTE, related=["RES-598", "RES-301"]),
    )
    control = copy.deepcopy(request)
    control["account"]["prior_resolutions"] = list(
        reversed(request["account"]["prior_resolutions"])
    )
    assert_result(
        control,
        expected_scaffold(control, ANSWER_ROUTE, related=["RES-301", "RES-598"]),
    )


@pytest.mark.parametrize(
    "elapsed,limit,within",
    [
        ("24", 24, True),
        ("24.00", 24, True),
        ("24.01", 24, False),
        ("0", 24, True),
        ("99999.99", 720, False),
        ("720", 720, True),
        ("0.99", 1, True),
    ],
)
def test_window_boundary(elapsed, limit, within):
    request = support_request(ANSWER_ROUTE, within)
    request["issue"]["elapsed_hours"] = elapsed
    request["response_window_hours"] = limit
    scaffold = as_scaffold(request)
    assert_result(scaffold, expected_scaffold(scaffold, ANSWER_ROUTE, within))
    assert_result(request, expected_checked_reply(request, within=within))
    if not within:
        request["draft"]["closing"] = ROUTE_NOTICES[ANSWER_ROUTE][1]
        assert_result(
            request, error("DRAFT_CAVEAT_MISSING", "caveat_missing", "draft.closing")
        )


@pytest.mark.parametrize("route", [ANSWER_ROUTE, VENDOR_ROUTE, DECLINE_ROUTE])
@pytest.mark.parametrize("within", [True, False])
def test_caveats_per_routing(route, within):
    request = support_request(route, within)
    scaffold = as_scaffold(request)
    assert_result(scaffold, expected_scaffold(scaffold, route, within))
    request["draft"]["closing"] = (
        "Please note. " + request["draft"]["closing"] + " Thank you."
    )
    assert_result(request, expected_checked_reply(request, route, within=within))
    notices = [ROUTE_NOTICES[route][1]]
    if not within:
        notices.append(LATE_NOTICE)
    for notice in notices:
        changed = copy.deepcopy(request)
        changed["draft"]["closing"] = changed["draft"]["closing"].replace(
            notice, notice[:-1] + "!"
        )
        assert_result(
            changed, error("DRAFT_CAVEAT_MISSING", "caveat_missing", "draft.closing")
        )
        omitted = copy.deepcopy(request)
        omitted["draft"]["closing"] = omitted["draft"]["closing"].replace(notice, "")
        assert_result(
            omitted, error("DRAFT_CAVEAT_MISSING", "caveat_missing", "draft.closing")
        )


@pytest.mark.parametrize("route", [ANSWER_ROUTE, VENDOR_ROUTE, DECLINE_ROUTE])
@pytest.mark.parametrize("within", [True, False])
def test_closing_uses_only_required_notices_as_sources(route, within):
    request = support_request(route, within)
    assert_result(request, expected_checked_reply(request, route, within=within))
    for unsupported in ("24", "TwEnTy", "COUNT9"):
        changed = copy.deepcopy(request)
        changed["draft"]["closing"] += " " + unsupported
        assert_result(
            changed,
            error("DRAFT_UNSUPPORTED_FIGURE", "unsupported_figure", "draft.closing"),
        )


def add_text(request, path, text):
    if path == FIRST_STATEMENT:
        request["draft"]["statements"][0] += " " + text
    elif path == "draft.opening":
        request["draft"]["opening"] += " " + text
    else:
        request["draft"]["closing"] += " " + text


@pytest.mark.parametrize(
    "path,brackets,allowed",
    [
        ("draft.opening", "[", False),
        ("draft.closing", "]", False),
        (FIRST_STATEMENT, "[DOC-[3.1]", False),
        (FIRST_STATEMENT, "[[DOC-3.1]]", False),
        (FIRST_STATEMENT, "[]", False),
        (FIRST_STATEMENT, "[DOC-9.9]", False),
        (FIRST_STATEMENT, "[doc-3.1]", False),
        ("draft.opening", "[DOC-3.1]", False),
        ("draft.closing", "[DOC-3.1]", False),
        ("draft.opening", "[VEN-22]", False),
        ("draft.closing", "[RES-301]", False),
        (FIRST_STATEMENT, "[DOC-3.1][DOC-3.4]", True),
    ]
    + [
        (path, token, True)
        for path in ("draft.opening", FIRST_STATEMENT, "draft.closing")
        for token in ("[ISS-2041]", "[ACC-7710]")
    ],
)
def test_bracket_rule_cases(path, brackets, allowed):
    request = pending_answer()
    add_text(request, path, brackets)
    expected = (
        expected_checked_reply(request)
        if allowed
        else error("DRAFT_UNKNOWN_REFERENCE", "unknown_reference", path)
    )
    assert_result(request, expected)


@pytest.mark.parametrize(
    "path,text,excerpt,allowed",
    [
        (FIRST_STATEMENT, "\u0663", "\u0663", False),
        (FIRST_STATEMENT, "\uff15", "\uff15", False),
        (FIRST_STATEMENT, "Model42", "Use Model42.", True),
        (FIRST_STATEMENT, "Model42", "Use Model420.", False),
        (FIRST_STATEMENT, "Model42", "Use model42.", False),
        (FIRST_STATEMENT, "Model42", "Use Model or 42.", False),
        (FIRST_STATEMENT, "rate_7", "Check rate_7.", True),
        (FIRST_STATEMENT, "rate_7", "Check rate or 7.", False),
        ("draft.opening", "access7", "No terms.", True),
        ("draft.opening", "access8", "access8", False),
        ("draft.opening", "ACC77", "No terms.", True),
        ("draft.opening", "VEN22", "No terms.", True),
        ("draft.opening", "REF42", "No terms.", True),
        ("draft.opening", "24", "24", False),
        ("draft.opening", "TwO", "two", False),
        (FIRST_STATEMENT, "ThReE", "THREE days.", True),
        (FIRST_STATEMENT, "ThReE", "threes", False),
        (FIRST_STATEMENT, "seven", "No terms.", False),
        (FIRST_STATEMENT, "7", "No terms.", False),
        (FIRST_STATEMENT, "7", "Asset7", False),
        (FIRST_STATEMENT, "7", "7", True),
        (FIRST_STATEMENT, "2[DOC-3.1]4", "24", False),
        (FIRST_STATEMENT, "v2.5", "The threshold is .5.", False),
        (FIRST_STATEMENT, "v2.5", "Use v2 at .5.", True),
        (FIRST_STATEMENT, "v2.5", "Use v2 at 0.5.", False),
        (FIRST_STATEMENT, "v2.5", "Use v2.5.", True),
        (FIRST_STATEMENT, "\u00b2", "No terms.", True),
        (FIRST_STATEMENT, "\u2464", "No terms.", True),
        (FIRST_STATEMENT, "\u4e09", "No terms.", True),
        (FIRST_STATEMENT, "...", "No terms.", True),
    ],
)
def test_figure_rule_cases(path, text, excerpt, allowed):
    request = pending_answer()
    request["account"]["account_ref"] = "ACC77"
    request["authority_scope"]["vendor_ref"] = "VEN22"
    request["authority_scope"]["operator_topics"].append("access7")
    request["vendor_documentation"][0]["text"] = excerpt
    request["vendor_documentation"][1]["text"] = "An uncited 7 or seven."
    request["vendor_documentation"].append({"section_ref": "REF42", "text": "Notes."})
    request["draft"]["statements"] = ["Read the schedule [DOC-3.1]."]
    add_text(request, path, text)
    if allowed:
        expected = expected_checked_reply(request, citations=[FIRST_SECTION])
    else:
        expected = error("DRAFT_UNSUPPORTED_FIGURE", "unsupported_figure", path)
    assert_result(request, expected)


@pytest.mark.parametrize(
    "word",
    (
        "two three four five six seven eight nine ten eleven twelve thirteen fourteen "
        "fifteen sixteen seventeen eighteen nineteen twenty thirty forty fifty sixty "
        "seventy eighty ninety hundred thousand million billion trillion double twice "
        "triple doubled tripled halved"
    ).split(),
)
def test_each_number_word_requires_its_own_source(word):
    request = pending_answer()
    request["draft"]["statements"] = [word.capitalize() + " [DOC-3.1]."]
    request["vendor_documentation"][0]["text"] = word.upper()
    assert_result(request, expected_checked_reply(request, citations=[FIRST_SECTION]))
    request["vendor_documentation"][0]["text"] = "No count."
    request["vendor_documentation"][1]["text"] = word
    assert_result(
        request,
        error("DRAFT_UNSUPPORTED_FIGURE", "unsupported_figure", FIRST_STATEMENT),
    )


@pytest.mark.parametrize(
    "candidate,source,allowed",
    [
        ("5,0000", "5,0000", False),
        ("1,0000", "1,0000", False),
        ("6.0.0", "6.0.0", False),
        ("12.50.00", "12.50.00", False),
        ("1,,000", "1,,000", False),
        ("12..50", "12..50", False),
        ("12..", "12..", False),
        ("12..", "12", False),
        ("12", "12..", False),
        ("8,000.", "8,000", True),
        ("8,000", "8,000.", True),
        ("8,000,", "8,000", True),
        ("1,200", "1,200", True),
        ("1,200", "1200", False),
        ("1,200.00", "1,200.00", True),
        ("12.50,000", "12.50,000", False),
        (".5", ".5", True),
        (".5", "0.5", False),
        (".5", "5", False),
        ("5", ".5", False),
        ("5", "5,0000", False),
        ("12.50", "12.50.00", False),
    ],
)
def test_figure_rule_number_form(candidate, source, allowed):
    request = pending_answer()
    request["draft"]["statements"] = ["[DOC-3.1] Count " + candidate]
    request["vendor_documentation"][0]["text"] = "Count " + source
    if allowed:
        expected = expected_checked_reply(request, citations=[FIRST_SECTION])
    else:
        expected = error(
            "DRAFT_UNSUPPORTED_FIGURE", "unsupported_figure", FIRST_STATEMENT
        )
    assert_result(request, expected)


@pytest.mark.parametrize("opening", ["", "  Good morning.  "])
def test_assembly_and_citations(opening):
    request = pending_answer()
    request["draft"]["opening"] = opening
    request["draft"]["statements"] = [
        "Processing [DOC-3.4] and [DOC-3.1] takes 24 hours.",
        "Please see [DOC-3.4] again.",
        "Also see [DOC-3.1].",
    ]
    request["draft"]["closing"] = ROUTE_NOTICES[ANSWER_ROUTE][1]
    response = (
        "Processing [DOC-3.4] and [DOC-3.1] takes 24 hours. "
        "Please see [DOC-3.4] again. Also see [DOC-3.1].\n\n"
        "This reply is limited to the documentation sections cited above."
    )
    if opening:
        response = "  Good morning.  \n\n" + response
    assert_result(
        request,
        expected_checked_reply(
            request, citations=[SECOND_SECTION, FIRST_SECTION], response=response
        ),
    )
    control = copy.deepcopy(request)
    control["draft"]["statements"][
        0
    ] = "Processing [DOC-3.1] and [DOC-3.4] takes 24 hours."
    reversed_response = response.replace(
        "[DOC-3.4] and [DOC-3.1]", "[DOC-3.1] and [DOC-3.4]"
    )
    assert_result(
        control,
        expected_checked_reply(
            control,
            citations=[FIRST_SECTION, SECOND_SECTION],
            response=reversed_response,
        ),
    )


@pytest.mark.parametrize(
    "route,decision,status,rows",
    [
        (ANSWER_ROUTE, "pending", "awaiting_approval", (1,)),
        (ANSWER_ROUTE, "approved", "approved", (2, 4)),
        (ANSWER_ROUTE, "rejected", "rejected", (3,)),
        (VENDOR_ROUTE, "pending", "awaiting_approval", (1,)),
        (VENDOR_ROUTE, "approved", "approved", (2, 5)),
        (VENDOR_ROUTE, "rejected", "rejected", (3,)),
        (DECLINE_ROUTE, "pending", "awaiting_approval", (1,)),
        (DECLINE_ROUTE, "approved", "approved", (2,)),
        (DECLINE_ROUTE, "rejected", "rejected", (3,)),
    ],
)
@pytest.mark.parametrize("signal", ["none", "upgrade_inquiry"])
def test_log_entries_per_decision_and_routing(route, decision, status, rows, signal):
    request = support_request(route)
    request["issue"]["expansion_signal"] = signal
    request["approval"]["decision"] = decision
    if decision != "pending":
        request["approval"]["approver_ref"] = "REV-145"
    if signal != "none":
        rows = rows + (6,)
    assert_result(
        request, expected_checked_reply(request, route, status=status, log_rows=rows)
    )


@pytest.mark.parametrize(
    "signal", ["none", "upgrade_inquiry", "additional_service_inquiry"]
)
@pytest.mark.parametrize("route", [ANSWER_ROUTE, VENDOR_ROUTE, DECLINE_ROUTE])
def test_summary_templates(route, signal):
    marker = "Private customer record"
    request = support_request(route)
    request["issue"]["expansion_signal"] = signal
    request["issue"]["issue_ref"] = "ISS-5555"
    request["account"]["account_ref"] = "ACC-889"
    request["authority_scope"]["vendor_ref"] = "SUP-905"
    request["vendor_documentation"][0]["text"] += " " + marker
    request["draft"]["opening"] = marker
    rows = (1,) if signal == "none" else (1, 6)
    actual = assert_result(
        request, expected_checked_reply(request, route, log_rows=rows)
    )
    assert marker not in json.dumps(actual["expansion_lead"])
    assert marker not in json.dumps(actual["escalation"])


REPEATED_OPERATOR = (
    "DUPLICATE_IDENTIFIER",
    "duplicate_operator_topic",
    "authority_scope.operator_topics[2]",
)
REPEATED_VENDOR = (
    "DUPLICATE_IDENTIFIER",
    "duplicate_vendor_topic",
    "authority_scope.vendor_topics[1]",
)
REPEATED_SECTION = (
    "DUPLICATE_IDENTIFIER",
    "duplicate_section_ref",
    "vendor_documentation[1].section_ref",
)
SECTION_COLLISION = (
    "DUPLICATE_IDENTIFIER",
    "section_ref_collision",
    "vendor_documentation[2].section_ref",
)
REPEATED_RESOLUTION = (
    "DUPLICATE_IDENTIFIER",
    "duplicate_resolution_ref",
    "account.prior_resolutions[1].resolution_ref",
)
INVALID_DECISION = ("INVALID_REQUEST", "invalid_value", "approval.decision")
INVALID_RUN_DATE = ("INVALID_DATE", "invalid_date", "as_of_date")
CONFLICTING_TOPIC = (
    "AUTHORITY_CONFLICT",
    "topic_on_both_lists",
    "authority_scope.operator_topics[1]",
)
CLOSED_ISSUE = ("ISSUE_ALREADY_CLOSED", "issue_closed", "issue.status")
NO_STATEMENTS = ("DRAFT_STRUCTURE_MISMATCH", "statement_count", "draft.statements")
STRAY_BRACKET = ("DRAFT_UNKNOWN_REFERENCE", "unknown_reference", "draft.closing")
NO_CITATION = ("DRAFT_CITATION_MISSING", "citation_missing", FIRST_STATEMENT)
LAST_UNCITED = ("DRAFT_CITATION_MISSING", "citation_missing", SECOND_STATEMENT)
NO_CAVEAT = ("DRAFT_CAVEAT_MISSING", "caveat_missing", "draft.closing")
OPENING_FIGURE = ("DRAFT_UNSUPPORTED_FIGURE", "unsupported_figure", "draft.opening")


def introduce_fault(request, fault):
    scope = request["authority_scope"]
    draft = request["draft"]
    if fault == INVALID_DECISION:
        request["approval"]["decision"] = "sent"
    elif fault == INVALID_RUN_DATE:
        request["as_of_date"] = "2026-02-30"
    elif fault == REPEATED_OPERATOR:
        scope["operator_topics"].append("data_export")
    elif fault == REPEATED_VENDOR:
        scope["vendor_topics"].append("billing_terms")
    elif fault == REPEATED_SECTION:
        request["vendor_documentation"][1]["section_ref"] = FIRST_SECTION
        draft["statements"][1] = "Read the schedule [DOC-3.1]."
    elif fault == SECTION_COLLISION:
        request["vendor_documentation"].append(
            {"section_ref": request["issue"]["issue_ref"], "text": "See the issue."}
        )
    elif fault == REPEATED_RESOLUTION:
        previous = request["account"]["prior_resolutions"]
        previous.append(dict(previous[0], issue_ref="ISS-5428"))
    elif fault == CONFLICTING_TOPIC:
        scope["vendor_topics"].append("user_access")
    elif fault == CLOSED_ISSUE:
        request["issue"]["status"] = "resolved"
    elif fault == NO_STATEMENTS:
        draft["statements"] = []
    elif fault == STRAY_BRACKET:
        draft["closing"] += " ["
    elif fault == NO_CITATION:
        draft["statements"][0] = "Your issue is logged under [ISS-2041]."
    elif fault == LAST_UNCITED:
        draft["statements"][-1] = "See the account [ACC-7710]."
    elif fault == NO_CAVEAT:
        draft["closing"] = "Please contact us with any further questions."
    elif fault == OPENING_FIGURE:
        draft["opening"] += " Wait for 24 hours."
    else:
        raise AssertionError("Missing fault setup")


@pytest.mark.parametrize(
    "earlier,later",
    [
        (REPEATED_OPERATOR, REPEATED_VENDOR),
        (REPEATED_VENDOR, REPEATED_SECTION),
        (REPEATED_SECTION, SECTION_COLLISION),
        (SECTION_COLLISION, REPEATED_RESOLUTION),
    ],
)
def test_duplicate_identifier_cases(earlier, later):
    first = pending_answer()
    introduce_fault(first, earlier)
    assert_result(first, error(*earlier))
    control = pending_answer()
    introduce_fault(control, later)
    assert_result(control, error(*later))
    both = copy.deepcopy(control)
    introduce_fault(both, earlier)
    assert_result(both, error(*earlier))


@pytest.mark.parametrize("collision", ["ISS-2041", "ACC-7710"])
def test_section_references_must_differ_from_issue_and_account(collision):
    request = pending_answer()
    request["vendor_documentation"].append({"section_ref": collision, "text": "Terms."})
    assert_result(request, error(*SECTION_COLLISION))


def test_authority_conflict_uses_operator_order():
    request = pending_answer()
    request["authority_scope"]["vendor_topics"] = [
        "user_access",
        "billing_terms",
        "data_export",
    ]
    assert_result(
        request,
        error(
            "AUTHORITY_CONFLICT",
            "topic_on_both_lists",
            "authority_scope.operator_topics[0]",
        ),
    )
    control = copy.deepcopy(request)
    control["authority_scope"]["vendor_topics"] = ["user_access", "billing_terms"]
    assert_result(control, error(*CONFLICTING_TOPIC))


@pytest.mark.parametrize("state", ["resolved", "closed"])
def test_closure_states_are_refused(state):
    request = pending_answer()
    request["issue"]["status"] = state
    assert_result(request, error(*CLOSED_ISSUE))


@pytest.mark.parametrize(
    "earlier,later",
    [
        (INVALID_DECISION, INVALID_RUN_DATE),
        (INVALID_RUN_DATE, REPEATED_SECTION),
        (REPEATED_SECTION, CONFLICTING_TOPIC),
        (CONFLICTING_TOPIC, CLOSED_ISSUE),
        (CLOSED_ISSUE, NO_STATEMENTS),
        (NO_STATEMENTS, STRAY_BRACKET),
        (STRAY_BRACKET, NO_CITATION),
        (NO_CITATION, NO_CAVEAT),
        (NO_CAVEAT, OPENING_FIGURE),
    ],
)
@pytest.mark.parametrize("both", [True, False])
def test_check_order_pairs(earlier, later, both):
    request = pending_answer()
    introduce_fault(request, later)
    if both:
        introduce_fault(request, earlier)
    expected = earlier if both else later
    assert_result(request, error(*expected))


@pytest.mark.parametrize(
    "earlier,later",
    [
        (STRAY_BRACKET, NO_CITATION),
        (LAST_UNCITED, OPENING_FIGURE),
        (NO_CAVEAT, OPENING_FIGURE),
    ],
)
def test_each_draft_rule_runs_over_its_slots_first(earlier, later):
    control = pending_answer()
    introduce_fault(control, later)
    both = copy.deepcopy(control)
    introduce_fault(both, earlier)
    assert_result(both, error(*earlier))
    assert_result(control, error(*later))


@pytest.mark.parametrize(
    "fault",
    [
        INVALID_DECISION,
        INVALID_RUN_DATE,
        REPEATED_SECTION,
        CONFLICTING_TOPIC,
        CLOSED_ISSUE,
        NO_STATEMENTS,
        STRAY_BRACKET,
        NO_CITATION,
        NO_CAVEAT,
        OPENING_FIGURE,
    ],
)
def test_error_details_never_echo_input_text(fault):
    request = pending_answer()
    introduce_fault(request, fault)
    marker = "ConfidentialCustomerRecord"
    request["vendor_documentation"][0]["text"] += " " + marker
    request["draft"]["opening"] += " " + marker
    actual = assert_result(request, error(*fault))
    assert marker not in json.dumps(actual)


def test_unexpected_fault_returns_internal_error(monkeypatch):
    def fail(params):
        raise RuntimeError("Confidential customer record")

    monkeypatch.setattr(runtime, "_execute", fail, raising=False)
    assert_result(
        pending_answer(),
        {
            "status": "error",
            "error": {
                "code": "INTERNAL_ERROR",
                "detail": {"reason": "internal_error", "exception": "RuntimeError"},
            },
        },
    )
