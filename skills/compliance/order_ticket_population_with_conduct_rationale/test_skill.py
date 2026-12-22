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
SKILL = runtime.OrderTicketPopulationWithConductRationaleSkill()
SKILL_ID = "compliance/order_ticket_population_with_conduct_rationale"
PAIRS = (
    ("limit_purchase_scaffold_params.json", "expected_limit_purchase_scaffold.json"),
    ("limit_purchase_staged_params.json", "expected_limit_purchase_staged.json"),
    (
        "stop_limit_sale_on_leap_day_params.json",
        "expected_stop_limit_sale_on_leap_day.json",
    ),
    (
        "time_in_force_outside_set_params.json",
        "expected_time_in_force_outside_set.json",
    ),
    ("staging_before_receipt_params.json", "expected_staging_before_receipt.json"),
    (
        "limit_order_without_price_params.json",
        "expected_limit_order_without_price.json",
    ),
    (
        "citation_of_unknown_point_params.json",
        "expected_citation_of_unknown_point.json",
    ),
    (
        "cited_value_differs_from_profile_params.json",
        "expected_cited_value_differs_from_profile.json",
    ),
    ("profile_point_not_cited_params.json", "expected_profile_point_not_cited.json"),
    ("quantity_not_in_request_params.json", "expected_quantity_not_in_request.json"),
    (
        "missing_stop_and_contradiction_params.json",
        "expected_missing_stop_and_contradiction.json",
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
    "name": "Order Ticket Population With Conduct Rationale",
    "description": "Checks a client's order against an order-type table, checks the citations \
and figures of the justification that the caller's agent writes, and stages \
the populated order ticket with its retention record for review.",
    "issuer": {
        "name": "Masa",
        "email": "masa88keith@gmail.com",
        "github": "mrmasa88",
        "org": "AO",
    },
    "icon": "clipboard-check",
    "color": "#175e64",
    "ui_schema": {
        "type": "card",
        "fields": [
            {"key": "ticket_status", "label": "Ticket status"},
            {"key": "next_step", "label": "Next step"},
            {"key": "validation.checks", "label": "Checks passed"},
            {
                "key": "justification_scaffold.required_citations",
                "label": "Points to cite",
            },
            {
                "key": "justification_scaffold.admitted_figures",
                "label": "Admitted figures",
            },
        ],
    },
}
PINS = (
    ("", "Checks a client's order against an order-type table, checks the citations \
and figures of the justification that the caller's agent writes, and stages \
the populated order ticket with its retention record for review."),
    ("", "The skill takes one client instruction to buy or sell an instrument, the \
client's profile, the declared standard of conduct, the client, account and \
advisor references and, when present, advisor notes; to stage a ticket it \
also takes the staging date, the retention period, the storage location and \
the justification written by the caller's agent. With `scaffold` it checks \
the order fields and returns the structure a justification must follow: the \
points to cite with their supplied values, the references that may be \
bracketed and the admitted figures. With `stage_ticket` it also checks the \
justification's citations, their agreement with the profile, their coverage \
of the points and its figures, and returns the populated ticket, its \
validation block, its retention record and the next step."),
    ("", "The skill is deterministic and makes no model call: `execute()` reads only \
its request and uses no network, clock, file, environment or randomness, so \
identical requests return identical results on the same Python version, \
whose Unicode database decides which characters the first step of the figure \
rule reads as decimal digits, and no returned value depends on the thread's \
decimal context or on the hash seed. The repository runs its static and \
dynamic guards over the bundle as pre-merge checks."),
    ("1. ", "It reads only the request and never changes it; it sends, submits and \
stores nothing, and it does not wait for the review of the staged ticket."),
    (
        "2. ",
        "It returns either a result or an error envelope with one code from a closed \
registry; an unexpected fault returns `INTERNAL_ERROR` instead of raising an \
exception.",
    ),
    (
        "3. ",
        "It returns a ticket only when every check has passed, with the instrument, \
side, quantity and prices exactly as received.",
    ),
    (
        "4. ",
        "It refuses a justification that cites a value other than the supplied \
one, leaves a citable point uncited, or breaks the figure rule.",
    ),
    ("- ", "The caller's agent writes the justification from the scaffold; the skill \
writes no justification text, checks the justification it receives and fails \
closed at the first breach."),
    ("- ", "The caller passes the client's instruction as `request` and the client's \
profile as `client_profile`, declares the standard of conduct that applies \
in `conduct_standard`, and may pass advisor notes."),
    ("- ", "The caller chooses the staging date, the retention period and the storage \
location: `retention_years` has no default, and the skill returns the \
location without opening it."),
    (
        "- ",
        "The caller stores the returned ticket and retention record at that location \
and keeps them at least until `retention_end`, has a reviewer review the \
staged ticket after the run, and takes every later step: amending, approving \
or routing the order to an execution venue.",
    ),
    ("- ", "The reviewer judges the justification's meaning: whether its reasoning \
meets the declared standard of conduct, whether its prose outside the \
citations agrees with the profile, and whether the order suits the client. \
Passing the checks establishes none of these."),
    (
        "- ",
        "Not for submitting, amending or routing an order: the skill stages a ticket \
for review and has no action that submits one.",
    ),
    ("- ", "Not for judging whether an order suits a client: the checks compare cited \
values with the supplied profile and figures with the request and the \
profile."),
    ("- ", "Not for writing a justification: the skill checks one that the caller's \
agent wrote."),
    (
        "- `scaffold`: ",
        "validates the request, the profile and the order fields, and returns the \
justification scaffold.",
    ),
    (
        "- `stage_ticket`: ",
        "does the same checks, checks the justification, and returns the populated \
ticket, the validation block, the retention record and the next step.",
    ),
    ("", "The request is a JSON object, and an unknown key is refused at every level. \
`retention_years` is a JSON integer, written without a fraction or an \
exponent, and a boolean is refused; every other scalar is a JSON string. \
Each pattern below must match the whole value, in ASCII, so a trailing line \
feed fails."),
    ("- ", "Reference (`client_reference`, `account_reference`, `advisor_reference`, \
`request.request_ref`): `[A-Z0-9][A-Z0-9-]{2,31}`, 3 to 32 characters."),
    ("- ", "Instrument (`request.instrument`): `[A-Z0-9][A-Z0-9.-]{0,23}`, 1 to 24 \
characters."),
    ("- ", "Quantity (`request.quantity`): a decimal string matching \
`(0|[1-9][0-9]{0,11})(\\.[0-9]{1,6})?`, with up to twelve integer digits, no \
leading zero and up to six decimals."),
    ("- ", "Price (`request.limit_price`, `request.stop_price`): a decimal string \
matching `(0|[1-9][0-9]{0,11})(\\.[0-9]{1,8})?`, with up to twelve integer \
digits, no leading zero and up to eight decimals."),
    ("- ", "Percentage (`client_profile.post_trade_concentration_percent`): a decimal \
string matching `100(\\.0{1,2})?|[1-9]?[0-9](\\.[0-9]{1,2})?`, from 0 to 100 \
with at most two decimals."),
    ("- ", "Currency (`request.currency`): `[A-Z]{3}`, three capital letters."),
    ("- ", "Timestamp (`request.received_at`): `YYYY-MM-DDThh:mm:ssZ` in ASCII digits, \
in UTC, naming a real calendar date, with the hour at most 23 and the minute \
and the second at most 59."),
    ("- ", "Date (`staged_on`): `YYYY-MM-DD` in ASCII digits, naming a real calendar \
date."),
    ("- ", "Location (`storage_location`): `[A-Za-z0-9][A-Za-z0-9._/-]{0,127}`, 1 to \
128 characters."),
    ("- ", "Note text (`advisor_notes`): a string of 1 to 4,000 code points with no \
control character other than the line feed (U+0000 to U+0009, U+000B to \
U+001F and U+007F to U+009F are refused) and no unpaired surrogate, not made \
of spaces (U+0020) and line feeds only."),
    ("- ", "One-line text (each entry of `justification.paragraphs`): a string of 1 to \
1,000 code points with no control character (U+0000 to U+001F and U+007F to \
U+009F) and no unpaired surrogate, not made of spaces (U+0020) only."),
    ("", "In both kinds of text, U+00A0, U+2028, U+2029 and every other character not \
refused above are ordinary content."),
    ("", "The fields, in the order the checks take them:"),
    ("- `action`: ", "required; `scaffold` or `stage_ticket`."),
    ("- `client_reference`: ", "required reference of the client."),
    ("- `account_reference`: ", "required reference of the client's account."),
    ("- `advisor_reference`: ", "required reference of the advisor."),
    (
        "- `conduct_standard`: ",
        "required; `best_interest`, `suitability` or `fiduciary`, as the caller \
declares it.",
    ),
    (
        "- `request`: ",
        "required object with the client's instruction, with the keys `request_ref`, \
`instrument`, `asset_class`, `side`, `quantity`, `order_type`, \
`limit_price`, `stop_price`, `time_in_force`, `currency`, `received_at` and \
`solicitation`, each a string; every key is required except `limit_price` \
and `stop_price`, whose presence the order-type table rules.",
    ),
    ("- `request.request_ref`: ", "required reference of this request."),
    ("- `request.instrument`: ", "required instrument."),
    ("- `request.asset_class`: ", "required; `equity`, `bond`, `fund` or `option`."),
    ("- `request.side`: ", "required; `buy` or `sell`."),
    ("- `request.quantity`: ", "required quantity, greater than zero."),
    (
        "- `request.order_type`: ",
        "required; `market`, `limit`, `stop` or `stop_limit`.",
    ),
    (
        "- `request.limit_price`: ",
        "the limit price, a price greater than zero, present or absent as the \
order-type table rules.",
    ),
    (
        "- `request.stop_price`: ",
        "the stop price, a price greater than zero, present or absent as the \
order-type table rules.",
    ),
    (
        "- `request.time_in_force`: ",
        "required; `day`, `good_till_cancelled`, `immediate_or_cancel` or \
`fill_or_kill`.",
    ),
    ("- `request.currency`: ", "required currency."),
    ("- `request.received_at`: ", "required timestamp of the instruction's receipt."),
    ("- `request.solicitation`: ", "required; `solicited` or `unsolicited`."),
    ("- `client_profile`: ", "required object with the client's profile, with the keys \
`investment_objective`, `risk_tolerance`, `time_horizon`, `liquidity_need`, \
`investment_experience` and `post_trade_concentration_percent`, each a \
string; every key is required except `post_trade_concentration_percent`."),
    (
        "- `client_profile.investment_objective`: ",
        "required; `capital_preservation`, `income`, `growth` or `speculation`.",
    ),
    (
        "- `client_profile.risk_tolerance`: ",
        "required risk tolerance; `low`, `moderate` or `high`.",
    ),
    ("- `client_profile.time_horizon`: ", "required; `short`, `medium` or `long`."),
    (
        "- `client_profile.liquidity_need`: ",
        "required liquidity need; `low`, `moderate` or `high`.",
    ),
    (
        "- `client_profile.investment_experience`: ",
        "required; `none`, `limited`, `good` or `extensive`.",
    ),
    (
        "- `client_profile.post_trade_concentration_percent`: ",
        "optional percentage, the share of the account that the position would hold \
after the order.",
    ),
    (
        "- `advisor_notes`: ",
        "optional note text; it is checked against its rule, read by no other rule \
and copied into the ticket unchanged.",
    ),
    (
        "- `staged_on`: ",
        "the staging date, required with `stage_ticket` and refused with `scaffold`; \
not earlier than the date of `request.received_at`.",
    ),
    (
        "- `retention_years`: ",
        "the retention period in years, required with `stage_ticket` and refused \
with `scaffold`: an integer from 1 to 30, written without a fraction or an \
exponent, with no default.",
    ),
    (
        "- `storage_location`: ",
        "the location where the caller stores the ticket, required with \
`stage_ticket` and refused with `scaffold`; it is checked against its \
pattern, returned in the retention record and never opened.",
    ),
    (
        "- `justification`: ",
        "the caller's justification, required with `stage_ticket` and refused with \
`scaffold`: an object with exactly the key `paragraphs`, an array of 1 to 4 \
one-line texts.",
    ),
    ("", "A justification holds at most 4,000 code points in all (4 x 1,000); a \
justification over any bound is refused with `INVALID_REQUEST` before any \
justification check reads its content."),
    ("", "The order-type table gives the prices that each order type takes:"),
    ("- `market`: ", "no `limit_price` and no `stop_price`."),
    ("- `limit`: ", "`limit_price` required, no `stop_price`."),
    ("- `stop`: ", "`stop_price` required, no `limit_price`."),
    ("- `stop_limit`: ", "`limit_price` and `stop_price` both required."),
    ("", "A price that the order type takes must be present and a price that it does \
not take must be absent; otherwise the order fails with \
`ORDER_FIELDS_INCONSISTENT`."),
    ("", "`quantity` and every supplied price must be greater than zero, compared \
exactly as decimal values; a value equal to zero fails with \
`ORDER_FIELDS_INCONSISTENT`."),
    ("", "Each entry of `justification.paragraphs` is a slot; the reference, \
agreement and figure rules apply to every paragraph, and the coverage rule \
applies to the paragraphs together."),
    ("", "The citable points are, in this fixed order, `conduct_standard`, \
`investment_objective`, `risk_tolerance`, `time_horizon`, `liquidity_need`, \
`investment_experience` and, only when it is supplied, \
`post_trade_concentration_percent`; the supplied value of a point is the \
value of the input field of that name (`conduct_standard` at the top level, \
the others in `client_profile`), as received."),
    ("- ", "Citation: `[`, a point name matching `[a-z_]{1,40}`, `=`, a value matching \
`[A-Za-z0-9._-]{1,32}`, and `]`, such as `[risk_tolerance=moderate]`."),
    ("- ", "Bracketed reference: `[`, an identifier matching \
`[A-Za-z0-9][A-Za-z0-9._-]{0,63}`, and `]`; the bracketable references are \
`client_reference`, `account_reference`, `advisor_reference`, \
`request.request_ref` and `request.instrument`."),
    ("- ", "Reference rule: every `[` opens a token that ends at the next `]`, and the \
text between them must form a citation or a bracketed reference; a `]` \
outside such a token fails. Every citation names a citable point, and every \
bracketed reference is a bracketable reference."),
    ("- ", "Agreement rule: every citation's value equals the supplied value of its \
point, character for character; a point cited more than once is checked at \
each citation."),
    ("- ", "Coverage rule: every citable point is cited at least once across the \
paragraphs."),
    ("- ", "Figure rule: in each paragraph, each citation and each bracketed \
reference, brackets included, is first replaced by one space; the rest is read \
in the four steps below, and a paragraph that breaks a step fails the \
justification."),
    ("1. ", "A character that Unicode classes as a decimal digit, other than ASCII `0` \
to `9` (for example a fullwidth or an Arabic-Indic digit), fails the \
justification."),
    ("2. ", "A token is a maximal run of ASCII letters, digits and `_`. A token that \
holds a digit and also a letter or `_` is supported only when the whole \
token is an admitted identifier."),
    ("3. ", "The words two, three, four, five, six, seven, eight, nine, ten, eleven, \
twelve, thirteen, fourteen, fifteen, sixteen, seventeen, eighteen, nineteen, \
twenty, thirty, forty, fifty, sixty, seventy, eighty, ninety, hundred, \
thousand, million, billion, trillion, double, twice, triple, doubled, \
tripled and halved are figures. Each is matched as a whole word (a maximal \
run of ASCII letters) in any mix of upper and lower case, and each of them \
fails the justification."),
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
admitted figure character for character, so `1,200` is supported by an \
admitted `1200`, while `1200.0` is not, and `.5` is never supported, because \
every admitted figure has a leading digit."),
    ("", "In a run such as `v2.5`, step 2 reads the token `v2` first, which fails \
unless it is an admitted identifier, and step 4 then reads the remaining \
`.5`, which is never supported."),
    ("", "The admitted figures are `quantity`, then `limit_price` and `stop_price` \
when supplied, then `post_trade_concentration_percent` when supplied, each \
as received; they serve every paragraph of the justification alike."),
    ("", "The admitted identifiers are the five bracketable references: \
`client_reference`, `account_reference`, `advisor_reference`, \
`request.request_ref` and `request.instrument`."),
    ("", "No date is admitted: a date written in digits, such as `2026-11-24`, is \
read as the numbers `2026`, `11` and `24`, and it fails unless each of them \
is an admitted figure."),
    ("", "A reference that holds a hyphen or a point is not an admitted token when it \
is written without brackets: its pieces are read by the steps above like any \
other text, and the scaffold lists the references so that they can be \
bracketed."),
    ("", "The agreement rule does not read the words around a citation: a value \
stated in prose without a citation is not compared with the profile, and \
`advisor_notes` is read by none of these rules."),
    ("", "The number-word list is English: in a justification in another \
language, a number written in words of that language is read as a figure only \
when step 3 matches a word of the list in it, such as `six` or `million`, and \
then it fails the justification, while digits are read in every language."),
    ("", "Superscript and circled digits, single-character fractions, Roman numerals, \
CJK numerals and number words that are not on the list above are not read as \
figures; they stay with the reviewer."),
    ("- `status`: ", "`completed` for a result, or `error` for an error envelope with \
`error.code` and `error.detail`."),
    (
        "- `ticket_status`: ",
        "`awaiting_justification` with `scaffold`, and `staged_for_review` with \
`stage_ticket`.",
    ),
    (
        "- `next_step`: ",
        "`supply_justification` with `scaffold`, and `await_review` with \
`stage_ticket`.",
    ),
    (
        "- `ticket`: ",
        "with `stage_ticket`, the staged ticket, by the ticket fields; null with \
`scaffold`.",
    ),
    (
        "- `validation`: ",
        'an object with the key `checks`, the checks that ran, in the check order, \
each as `{"check": NAME, "result": "passed"}`: the first three with \
`scaffold` and all seven with `stage_ticket`.',
    ),
    (
        "- `retention`: ",
        "with `stage_ticket`, the retention record, by the retention fields; null \
with `scaffold`.",
    ),
    (
        "- `justification_scaffold`: ",
        'with `scaffold`, and null with `stage_ticket`; in this order, \
`paragraph_count` (`{"min": 1, "max": 4}`), `paragraph_max_code_points` \
1000, `required_citations` (one object `{"point", "value"}` per citable \
point, in the fixed order, with its supplied value), \
`bracketable_references` (`client_reference`, `account_reference`, \
`advisor_reference`, `request.request_ref` and `request.instrument`, in that \
order) and `admitted_figures` (the admitted figures, in their order); in \
both lists a value equal to an earlier entry is listed once.',
    ),
    ("", "A result of either action holds, in this order: `status`, `ticket_status`, \
`next_step`, `ticket`, `validation`, `retention` and \
`justification_scaffold`."),
    ("", "The check names, in the check order, are `request_fields`, `dates`, \
`order_fields`, `justification_references`, `justification_agreement`, \
`justification_coverage` and `justification_figures`."),
    ("", 'The ticket fields, in this order: `ticket_ref` (`TKT-` followed by \
`request.request_ref`, such as `TKT-RQ-90311`), `client_reference`, \
`account_reference`, `advisor_reference` and `conduct_standard` (each as \
received), `request` (every key of the request in the order of the field \
list, as the received string, with `limit_price` and `stop_price` null when \
absent), `client_profile` (every key of the profile in that order, as \
received, with `post_trade_concentration_percent` null when absent), \
`justification` (the paragraphs in order, joined with two line feeds and \
none of their characters changed), `cited_points` (one object `{"point", \
"value"}` per citable point, in the fixed order, with its supplied value), \
`advisor_notes` (as received, or null) and `staged_on` (as received).'),
    ("", "The retention fields, in this order: `storage_location` (as received), \
`retention_years` (as received), `retention_start` (`staged_on`, as \
received) and `retention_end`."),
    ("", "`retention_end` has the year of `staged_on` plus `retention_years` and the \
same month and day, except that when `staged_on` is 29 February and the end \
year is not a leap year, it is 28 February of the end year; a year is a leap \
year when it is divisible by 4 and not by 100, or when it is divisible by \
400. An end year after 9999 fails with `INVALID_DATE`."),
    ("", "With `scaffold`, the request and the order fields passed and no ticket \
exists yet: the caller's agent writes the justification, and the caller \
calls `stage_ticket`."),
    ("", "With `stage_ticket`, every check passed: the caller stores the ticket and \
the retention record where the reviewer picks them up."),
    ("", "No value of `ticket_status` or `next_step` names a submission, and the \
skill has no action that submits, amends or releases a ticket."),
    ("", "Timestamps, dates, decimal strings and identifiers are returned exactly as \
received, and dates are compared as calendar dates."),
    ("", "An error envelope with a code from the error registry means the request did \
not meet the contract: correct the input rather than retry it unchanged. The \
fault code `INTERNAL_ERROR` is not a contract violation; its `detail` holds \
only `reason` and `exception`."),
    ("", 'A code from the error registry returns `{"status": "error", "error": \
{"code": CODE, "detail": {"reason": REASON, "path": PATH}}}` and no \
ticket, validation block, retention record or scaffold; REASON is a fixed \
lowercase token, and `path` is present only when the failing value has one.'),
    ("", "`path` names the failing value by listed key names joined with `.` and \
array indexes in brackets, such as `justification.paragraphs[1]` or \
`client_profile.risk_tolerance`. For an unknown key, `path` names the object \
that holds it, never the key itself, and there is no `path` when the unknown \
key is at the top level or when the parameters are not an object."),
    ("", "In each object, an unknown key is reported before the listed keys are \
checked."),
    ("", "No detail repeats input text: `reason` is fixed and `path` is built only \
from listed key names and indexes."),
    ("", "The checks run in the order below, and the first failing check \
decides the code; nothing after it runs. Within one check, fields are taken in \
the order of the field list, the keys of an object in their listed order and \
array entries by index. `scaffold` runs checks 1 to 3. Each justification rule \
(checks 4 to 7) is checked over every paragraph, in order, before the next \
rule."),
    ("1. ", "`INVALID_REQUEST`: the parameters are not an object; `action` is absent, \
not a string or not one of the two actions; a key is unknown or missing at \
any level; a value has the wrong JSON type; an array count is outside its \
bounds; a reference, instrument, quantity, price, percentage, currency or \
location breaks its pattern; a note or a paragraph breaks its rule or its \
length; a value is outside its closed set; `retention_years` is outside 1 to \
30; or `staged_on`, `retention_years`, `storage_location` or `justification` \
is absent with `stage_ticket` or present with `scaffold`."),
    ("2. ", "`INVALID_DATE`: `request.received_at` breaks the timestamp form or its \
ranges, or names no calendar date; `staged_on` breaks the date form or names \
no calendar date; `staged_on` is earlier than the date of \
`request.received_at`; or the end year of the retention is after 9999."),
    ("3. ", "`ORDER_FIELDS_INCONSISTENT`: a price that the order type takes is absent, \
or a price that it does not take is present; or `quantity` or a supplied \
price equals zero."),
    (
        "4. ",
        "`JUSTIFICATION_UNKNOWN_REFERENCE`: a paragraph breaks the reference rule.",
    ),
    ("5. ", "`JUSTIFICATION_CONTRADICTS_PROFILE`: a paragraph breaks the agreement \
rule."),
    ("6. ", "`JUSTIFICATION_POINT_MISSING`: a citable point is cited in no paragraph."),
    ("7. ", "`JUSTIFICATION_UNSUPPORTED_FIGURE`: a paragraph breaks the figure rule."),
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
    (
        "- ",
        "One client instruction per call: the skill keeps no state between calls and \
reads no earlier ticket.",
    ),
    ("- ", "One currency per instruction: `request.currency` is checked against its \
pattern and copied into the ticket, and no price is converted."),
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
    ("manifest.yaml", "parameters.action.description", 31),
    ("skill.py", "PARAMETERS.action.description", 31),
    ("manifest.yaml", "parameters.client_reference.description", 32),
    ("skill.py", "PARAMETERS.client_reference.description", 32),
    ("manifest.yaml", "parameters.account_reference.description", 33),
    ("skill.py", "PARAMETERS.account_reference.description", 33),
    ("manifest.yaml", "parameters.advisor_reference.description", 34),
    ("skill.py", "PARAMETERS.advisor_reference.description", 34),
    ("manifest.yaml", "parameters.conduct_standard.description", 35),
    ("skill.py", "PARAMETERS.conduct_standard.description", 35),
    ("manifest.yaml", "parameters.request.description", 36),
    ("skill.py", "PARAMETERS.request.description", 36),
    ("manifest.yaml", "parameters.client_profile.description", 49),
    ("skill.py", "PARAMETERS.client_profile.description", 49),
    ("manifest.yaml", "parameters.advisor_notes.description", 56),
    ("skill.py", "PARAMETERS.advisor_notes.description", 56),
    ("manifest.yaml", "parameters.staged_on.description", 57),
    ("skill.py", "PARAMETERS.staged_on.description", 57),
    ("manifest.yaml", "parameters.retention_years.description", 58),
    ("skill.py", "PARAMETERS.retention_years.description", 58),
    ("manifest.yaml", "parameters.storage_location.description", 59),
    ("skill.py", "PARAMETERS.storage_location.description", 59),
    ("manifest.yaml", "parameters.justification.description", 60),
    ("skill.py", "PARAMETERS.justification.description", 60),
    ("manifest.yaml", "outputs.status.description", 90),
    ("manifest.yaml", "outputs.ticket_status.description", 91),
    ("manifest.yaml", "outputs.next_step.description", 92),
    ("manifest.yaml", "outputs.ticket.description", 93),
    ("manifest.yaml", "outputs.validation.description", 94),
    ("manifest.yaml", "outputs.retention.description", 95),
    ("manifest.yaml", "outputs.justification_scaffold.description", 96),
    ("request.schema.json", "/description", 122),
    ("output.schema.json", "/description", 122),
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


def test_limit_purchase_scaffold_lists_points_references_and_figures():
    request = load_fixture("limit_purchase_scaffold_params.json")
    expected = load_fixture("expected_limit_purchase_scaffold.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_limit_purchase_with_cited_justification_is_staged():
    request = load_fixture("limit_purchase_staged_params.json")
    expected = load_fixture("expected_limit_purchase_staged.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_stop_limit_sale_staged_on_leap_day_retains_to_february_28():
    request = load_fixture("stop_limit_sale_on_leap_day_params.json")
    expected = load_fixture("expected_stop_limit_sale_on_leap_day.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_time_in_force_outside_set_is_invalid_request():
    request = load_fixture("time_in_force_outside_set_params.json")
    expected = load_fixture("expected_time_in_force_outside_set.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_staging_before_receipt_is_invalid_date():
    request = load_fixture("staging_before_receipt_params.json")
    expected = load_fixture("expected_staging_before_receipt.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_limit_order_without_limit_price_is_inconsistent():
    request = load_fixture("limit_order_without_price_params.json")
    expected = load_fixture("expected_limit_order_without_price.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_citation_of_unknown_point_is_refused():
    request = load_fixture("citation_of_unknown_point_params.json")
    expected = load_fixture("expected_citation_of_unknown_point.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_cited_value_differing_from_profile_is_contradiction():
    request = load_fixture("cited_value_differs_from_profile_params.json")
    expected = load_fixture("expected_cited_value_differs_from_profile.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_uncited_profile_point_is_missing():
    request = load_fixture("profile_point_not_cited_params.json")
    expected = load_fixture("expected_profile_point_not_cited.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_quantity_not_in_request_is_unsupported_figure():
    request = load_fixture("quantity_not_in_request_params.json")
    expected = load_fixture("expected_quantity_not_in_request.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_missing_stop_price_and_contradiction_give_earlier_code():
    request = load_fixture("missing_stop_and_contradiction_params.json")
    expected = load_fixture("expected_missing_stop_and_contradiction.json")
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
        "ticket_status": "string",
        "next_step": "string",
        "ticket": "object",
        "validation": "object",
        "retention": "object",
        "justification_scaffold": "object",
    }
    for prop in outputs.values():
        assert set(prop) == {"type", "description"}


def test_manifest_constitution_lists_two_to_five_rules():
    rules = MANIFEST["constitution"].splitlines()
    assert 2 <= len(rules) == 4 <= 5
    for number, rule in enumerate(rules, 1):
        assert rule.startswith(f"{number}. ") and rule.endswith(".")


def test_manifest_serves_exactly_the_claimed_dwa():
    assert MANIFEST["serves_dwa"] == {"onet_release": "31.0", "ids": ["4.A.3.b.6.m.1"]}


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
        "client_reference": "string",
        "account_reference": "string",
        "advisor_reference": "string",
        "conduct_standard": "string",
        "request": "object",
        "client_profile": "object",
        "advisor_notes": "string",
        "staged_on": "string",
        "retention_years": "integer",
        "storage_location": "string",
        "justification": "object",
    }
    assert fields["action"]["enum"] == ["scaffold", "stage_ticket"]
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
    assert (
        bundle["class"]
        is bundle["module"].OrderTicketPopulationWithConductRationaleSkill
    )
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
from skills.compliance.order_ticket_population_with_conduct_rationale.skill import (
    OrderTicketPopulationWithConductRationaleSkill,
)

if sys.argv[1] == "altered":
    for context in (decimal.DefaultContext, decimal.getcontext()):
        context.prec = 3
        context.rounding = decimal.ROUND_DOWN
        context.Emax = 2
        context.capitals = 0
        context.traps[decimal.Inexact] = True
        context.traps[decimal.Rounded] = True

skill = OrderTicketPopulationWithConductRationaleSkill()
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


PROFILE_POINTS = (
    "investment_objective",
    "risk_tolerance",
    "time_horizon",
    "liquidity_need",
    "investment_experience",
    "post_trade_concentration_percent",
)
REQUEST_FIELDS = (
    "request_ref",
    "instrument",
    "asset_class",
    "side",
    "quantity",
    "order_type",
    "limit_price",
    "stop_price",
    "time_in_force",
    "currency",
    "received_at",
    "solicitation",
)
CLIENT_REFS = ("client_reference", "account_reference", "advisor_reference")
STAGE_FIELDS = ("staged_on", "retention_years", "storage_location", "justification")
PARAGRAPHS = "justification.paragraphs"
FIRST = PARAGRAPHS + "[0]"
SECOND = PARAGRAPHS + "[1]"
CONCENTRATION = "post_trade_concentration_percent"
ORDER_ERROR = "ORDER_FIELDS_INCONSISTENT"
REFERENCE_ERROR = "JUSTIFICATION_UNKNOWN_REFERENCE"
AGREEMENT_ERROR = "JUSTIFICATION_CONTRADICTS_PROFILE"
COVERAGE_ERROR = "JUSTIFICATION_POINT_MISSING"
FIGURE_ERROR = "JUSTIFICATION_UNSUPPORTED_FIGURE"


def scaffold_request():
    return load_fixture("limit_purchase_scaffold_params.json")


def staging_request():
    return load_fixture("limit_purchase_staged_params.json")


def expected_points(params):
    profile = params["client_profile"]
    return [
        {"point": "conduct_standard", "value": params["conduct_standard"]},
        *[
            {"point": point, "value": profile[point]}
            for point in PROFILE_POINTS
            if point in profile
        ],
    ]


def expected_scaffold(params):
    expected = load_fixture("expected_limit_purchase_scaffold.json")
    scaffold = expected["justification_scaffold"]
    order = params["request"]
    scaffold["required_citations"] = expected_points(params)
    references = [params[field] for field in CLIENT_REFS]
    references.extend([order["request_ref"], order["instrument"]])
    figures = [
        order[field]
        for field in ("quantity", "limit_price", "stop_price")
        if field in order
    ]
    if CONCENTRATION in params["client_profile"]:
        figures.append(params["client_profile"][CONCENTRATION])
    scaffold["bracketable_references"] = list(dict.fromkeys(references))
    scaffold["admitted_figures"] = list(dict.fromkeys(figures))
    return expected


def expected_ticket(params, end="2033-11-24"):
    expected = load_fixture("expected_limit_purchase_staged.json")
    ticket = expected["ticket"]
    ticket["ticket_ref"] = "TKT-" + params["request"]["request_ref"]
    for field in (*CLIENT_REFS, "conduct_standard", "advisor_notes", "staged_on"):
        ticket[field] = params.get(field)
    ticket["request"] = {key: params["request"].get(key) for key in REQUEST_FIELDS}
    ticket["client_profile"] = {
        key: params["client_profile"].get(key) for key in PROFILE_POINTS
    }
    ticket["justification"] = "\n\n".join(params["justification"]["paragraphs"])
    ticket["cited_points"] = expected_points(params)
    expected["retention"] = {
        "storage_location": params["storage_location"],
        "retention_years": params["retention_years"],
        "retention_start": params["staged_on"],
        "retention_end": end,
    }
    return expected


def citations(params):
    return [
        "[" + item["point"] + "=" + item["value"] + "]"
        for item in expected_points(params)
    ]


def set_paragraphs(params, *paragraphs):
    params["justification"]["paragraphs"] = list(paragraphs)


def set_field(params, path, value):
    if path == FIRST or path == SECOND:
        params["justification"]["paragraphs"][0 if path == FIRST else 1] = value
    elif "." in path:
        parent, key = path.split(".")
        params[parent][key] = value
    else:
        params[path] = value


def test_error_paths():
    assert_result([], error("INVALID_REQUEST", "not_an_object"))
    cases = [
        ({"unknown": "private"}, error("INVALID_REQUEST", "unknown_key")),
        ({}, error("INVALID_REQUEST", "missing_key", "action")),
    ]
    for path in ("request", "client_profile", "justification"):
        params = staging_request()
        params[path] = {"extra": True}
        cases.append((params, error("INVALID_REQUEST", "unknown_key", path)))
    params = staging_request()
    params["justification"]["paragraphs"][1] = None
    cases.append((params, error("INVALID_REQUEST", "wrong_type", SECOND)))
    for params, expected in cases:
        assert_result(params, expected)
        assert_result(dict(reversed(params.items())), expected)


@pytest.mark.parametrize(
    "path",
    [
        "action",
        *CLIENT_REFS,
        "conduct_standard",
        "request",
        *[
            "request." + key
            for key in REQUEST_FIELDS
            if key not in ("limit_price", "stop_price")
        ],
        "client_profile",
        *["client_profile." + point for point in PROFILE_POINTS[:-1]],
        *STAGE_FIELDS,
        PARAGRAPHS,
    ],
)
def test_missing_fields(path):
    params = staging_request()
    if "." in path:
        parent, key = path.split(".")
        del params[parent][key]
    else:
        del params[path]
    assert_result(params, error("INVALID_REQUEST", "missing_key", path))


@pytest.mark.parametrize("path", STAGE_FIELDS)
def test_scaffold_refuses_staging_fields(path):
    params = scaffold_request()
    params[path] = staging_request()[path]
    assert_result(params, error("INVALID_REQUEST", "not_allowed", path))


TEXT_PATHS = [
    "action",
    *CLIENT_REFS,
    "conduct_standard",
    *["request." + key for key in REQUEST_FIELDS],
    *["client_profile." + point for point in PROFILE_POINTS],
    "advisor_notes",
    "staged_on",
    "storage_location",
    FIRST,
    SECOND,
]


@pytest.mark.parametrize(
    "path",
    [
        *TEXT_PATHS,
        "request",
        "client_profile",
        "justification",
        PARAGRAPHS,
        "retention_years",
    ],
)
def test_null_is_not_a_field_value(path):
    params = staging_request()
    set_field(params, path, None)
    assert_result(params, error("INVALID_REQUEST", "wrong_type", path))


@pytest.mark.parametrize("path", TEXT_PATHS)
@pytest.mark.parametrize("surrogate", ["\ud800", "\udfff"])
def test_surrogates_are_refused(path, surrogate):
    params = staging_request()
    set_field(params, path, "abc" + surrogate)
    if path in ("request.received_at", "staged_on"):
        expected = error("INVALID_DATE", "invalid_date", path)
    else:
        expected = error("INVALID_REQUEST", "invalid_value", path)
    assert_result(params, expected)


@pytest.mark.parametrize(
    "path, value, reason",
    [
        ("action", [], "wrong_type"),
        ("request", [], "wrong_type"),
        ("client_profile", "profile", "wrong_type"),
        ("justification", [], "wrong_type"),
        (PARAGRAPHS, "paragraph", "wrong_type"),
        ("client_reference", "AB", "invalid_value"),
        ("account_reference", "A" * 33, "invalid_value"),
        ("advisor_reference", "abc", "invalid_value"),
        ("request.request_ref", "-AB", "invalid_value"),
        ("request.request_ref", "ABC\n", "invalid_value"),
        ("request.instrument", "", "invalid_value"),
        ("request.instrument", "A" * 25, "invalid_value"),
        ("request.instrument", ".ABC", "invalid_value"),
        ("request.instrument", "abc", "invalid_value"),
        ("request.quantity", 23, "wrong_type"),
        ("request.quantity", "1" * 13, "invalid_value"),
        ("request.quantity", "1.0000001", "invalid_value"),
        ("request.quantity", "01", "invalid_value"),
        ("request.quantity", ".5", "invalid_value"),
        ("request.quantity", "-2", "invalid_value"),
        ("request.quantity", "1e3", "invalid_value"),
        ("request.quantity", "1.", "invalid_value"),
        ("request.quantity", "\u0663", "invalid_value"),
        ("request.limit_price", "1" * 13, "invalid_value"),
        ("request.stop_price", "2.000000001", "invalid_value"),
        ("request.limit_price", "02", "invalid_value"),
        ("request.limit_price", "10\n", "invalid_value"),
        ("request.stop_price", "-1", "invalid_value"),
        ("client_profile." + CONCENTRATION, "101", "invalid_value"),
        ("client_profile." + CONCENTRATION, "100.01", "invalid_value"),
        ("client_profile." + CONCENTRATION, "0.001", "invalid_value"),
        ("client_profile." + CONCENTRATION, "00", "invalid_value"),
        ("client_profile." + CONCENTRATION, "-1", "invalid_value"),
        ("request.currency", "US", "invalid_value"),
        ("request.currency", "EURO", "invalid_value"),
        ("request.currency", "Usd", "invalid_value"),
        ("storage_location", "", "invalid_value"),
        ("storage_location", "a" * 129, "invalid_value"),
        ("storage_location", "/orders", "invalid_value"),
        ("storage_location", "a b", "invalid_value"),
        ("retention_years", 0, "out_of_bounds"),
        ("retention_years", 31, "out_of_bounds"),
        ("retention_years", True, "wrong_type"),
        ("retention_years", 7.0, "wrong_type"),
        ("retention_years", "7", "wrong_type"),
        ("advisor_notes", "", "out_of_bounds"),
        ("advisor_notes", "a" * 4001, "out_of_bounds"),
        ("advisor_notes", " \n ", "invalid_value"),
        ("advisor_notes", "\t", "invalid_value"),
        ("advisor_notes", "a\u0085b", "invalid_value"),
        (PARAGRAPHS, [], "out_of_bounds"),
        (PARAGRAPHS, ["a"] * 5, "out_of_bounds"),
        (FIRST, "", "out_of_bounds"),
        (SECOND, "a" * 1001, "out_of_bounds"),
        (FIRST, " ", "invalid_value"),
        (FIRST, "a\n", "invalid_value"),
        (SECOND, "a\u0085b", "invalid_value"),
    ],
)
def test_invalid_request_cases(path, value, reason):
    params = staging_request()
    set_field(params, path, value)
    assert_result(params, error("INVALID_REQUEST", reason, path))


@pytest.mark.parametrize("value", ["a", "\u00a0", "\u2028", "\u2029"])
def test_short_text_and_unicode_content(value):
    params = staging_request()
    params["advisor_notes"] = value
    set_paragraphs(params, value, " ".join(citations(params)))
    assert_result(params, expected_ticket(params))


@pytest.mark.parametrize("code", [0, 9, 11, 31, 127, 159])
@pytest.mark.parametrize("path", [FIRST, "advisor_notes"])
def test_controls_in_text(path, code):
    params = staging_request()
    set_field(params, path, "text" + chr(code))
    assert_result(params, error("INVALID_REQUEST", "invalid_value", path))


def test_invalid_request_cases_at_accepted_bounds():
    params = staging_request()
    params["client_reference"] = "ABC"
    params["account_reference"] = "E" * 32
    params["request"]["instrument"] = "A"
    params["storage_location"] = "a"
    params["advisor_notes"] = "a\n" * 2000
    first = " ".join(citations(params)).ljust(1000)
    set_paragraphs(params, first, *["\U0001f334" * 1000] * 3)
    assert_result(params, expected_ticket(params))
    params["request"]["instrument"] = "F" * 24
    params["storage_location"] = "a" * 128
    set_paragraphs(params, first)
    assert_result(params, expected_ticket(params))


@pytest.mark.parametrize(
    "path,values",
    [
        ("action", ("scaffold", "stage_ticket")),
        ("conduct_standard", ("best_interest", "suitability", "fiduciary")),
        ("request.asset_class", ("equity", "bond", "fund", "option")),
        ("request.side", ("buy", "sell")),
        ("request.order_type", ("market", "limit", "stop", "stop_limit")),
        (
            "request.time_in_force",
            ("day", "good_till_cancelled", "immediate_or_cancel", "fill_or_kill"),
        ),
        ("request.solicitation", ("solicited", "unsolicited")),
        (
            "client_profile.investment_objective",
            ("capital_preservation", "income", "growth", "speculation"),
        ),
        ("client_profile.risk_tolerance", ("low", "moderate", "high")),
        ("client_profile.time_horizon", ("short", "medium", "long")),
        ("client_profile.liquidity_need", ("low", "moderate", "high")),
        (
            "client_profile.investment_experience",
            ("none", "limited", "good", "extensive"),
        ),
    ],
)
def test_closed_set_values(path, values):
    for value in values:
        if path == "action" and value == "stage_ticket":
            params = staging_request()
            assert_result(params, expected_ticket(params))
            continue
        params = scaffold_request()
        set_field(params, path, value)
        if path == "request.order_type":
            if value in ("market", "stop"):
                del params["request"]["limit_price"]
            if value in ("stop", "stop_limit"):
                params["request"]["stop_price"] = "41.22"
        assert_result(params, expected_scaffold(params))
    params = scaffold_request()
    set_field(params, path, "outside")
    assert_result(params, error("INVALID_REQUEST", "invalid_value", path))


@pytest.mark.parametrize(
    "path, value",
    [
        ("request.received_at", "2026-11-24T24:00:00Z"),
        ("request.received_at", "2026-11-24T23:60:00Z"),
        ("request.received_at", "2026-11-24T23:59:60Z"),
        ("request.received_at", "2026-02-30T12:00:00Z"),
        ("staged_on", "2026-02-30"),
    ],
)
def test_date_cases(path, value):
    params = staging_request()
    set_field(params, path, value)
    assert_result(params, error("INVALID_DATE", "invalid_date", path))
    params = staging_request()
    params["request"]["received_at"] = "2026-11-24T23:59:59Z"
    assert_result(params, expected_ticket(params))
    params["staged_on"] = "2026-11-23"
    assert_result(params, error("INVALID_DATE", "before_receipt", "staged_on"))


@pytest.mark.parametrize(
    "path, value",
    [
        ("request.received_at", "2026-11-24"),
        ("request.received_at", "2026-11-24T10:00:00+00:00"),
        ("request.received_at", "2026-11-24T10:00:00Z\n"),
        ("request.received_at", "0000-01-01T00:00:00Z"),
        ("request.received_at", "2026-11-24T10:00:00.000Z"),
        ("request.received_at", "2026-11-24T10:00:00z"),
        ("staged_on", "2026-11-24\n"),
        ("staged_on", "2026-11-4"),
        ("staged_on", "2026-11-24T00:00:00Z"),
        ("staged_on", "2026-13-01"),
        ("staged_on", "0000-01-01"),
        ("staged_on", "2100-02-29"),
    ],
)
def test_invalid_date_cases(path, value):
    params = staging_request()
    set_field(params, path, value)
    assert_result(params, error("INVALID_DATE", "invalid_date", path))


@pytest.mark.parametrize(
    "day, years, end",
    [
        ("2028-02-29", 4, "2032-02-29"),
        ("2028-02-29", 1, "2029-02-28"),
        ("2096-02-29", 4, "2100-02-28"),
        ("2396-02-29", 4, "2400-02-29"),
        ("0001-01-01", 30, "0031-01-01"),
        ("9969-12-31", 30, "9999-12-31"),
        ("9970-01-01", 30, None),
    ],
)
def test_retention_end_cases(day, years, end):
    params = staging_request()
    params["request"]["received_at"] = "T".join((day, "00:00:00Z"))
    params["staged_on"] = day
    params["retention_years"] = years
    if end is None:
        expected = error("INVALID_DATE", "end_year_out_of_range", "retention_years")
    else:
        expected = expected_ticket(params, end)
    assert_result(params, expected)


@pytest.mark.parametrize(
    "kind, takes_limit, takes_stop",
    [
        ("market", False, False),
        ("limit", True, False),
        ("stop", False, True),
        ("stop_limit", True, True),
    ],
)
@pytest.mark.parametrize("limit_present", [False, True])
@pytest.mark.parametrize("stop_present", [False, True])
def test_order_type_cases(kind, takes_limit, takes_stop, limit_present, stop_present):
    params = scaffold_request()
    order = params["request"]
    order["order_type"] = kind
    if not limit_present:
        del order["limit_price"]
    if stop_present:
        order["stop_price"] = "41.25"
    if takes_limit != limit_present:
        reason = "price_absent" if takes_limit else "price_not_taken"
        expected = error(ORDER_ERROR, reason, "request.limit_price")
    elif takes_stop != stop_present:
        reason = "price_absent" if takes_stop else "price_not_taken"
        expected = error(ORDER_ERROR, reason, "request.stop_price")
    else:
        expected = expected_scaffold(params)
    assert_result(params, expected)
    if takes_limit != limit_present and takes_stop != stop_present:
        if takes_limit:
            order["limit_price"] = "41.20"
        else:
            del order["limit_price"]
        reason = "price_absent" if takes_stop else "price_not_taken"
        assert_result(params, error(ORDER_ERROR, reason, "request.stop_price"))
    if takes_limit == limit_present and takes_stop == stop_present:
        for key in ("quantity", "limit_price", "stop_price"):
            if key in order:
                bad = copy.deepcopy(params)
                bad["request"][key] = "0.00"
                assert_result(bad, error(ORDER_ERROR, "zero_value", "request." + key))


@pytest.mark.parametrize("field", ["quantity", "limit_price", "stop_price"])
def test_order_fields_cases(field):
    params = staging_request()
    params["request"].update(order_type="stop_limit", stop_price="41.25")
    params["request"][field] = "0"
    assert_result(params, error(ORDER_ERROR, "zero_value", "request." + field))


@pytest.mark.parametrize(
    "quantity, limit, stop, concentration",
    [
        ("250.000", "41.2000", "41.4000", "8.50"),
        (
            "999999999999.999999",
            "999999999999.99999999",
            "999999999999.99999998",
            "100.00",
        ),
        ("0.000001", "0.00000001", "0.00000002", "0"),
    ],
)
def test_echo_keeps_received_strings(quantity, limit, stop, concentration):
    params = staging_request()
    params["request"].update(
        instrument="G.A-1",
        side="sell",
        order_type="stop_limit",
        quantity=quantity,
        limit_price=limit,
        stop_price=stop,
    )
    params["client_profile"][CONCENTRATION] = concentration
    params["advisor_notes"] = " Ready \n for review \n"
    set_paragraphs(params, "  " + " ".join(citations(params)), "See the notes.  ")
    assert_result(params, expected_ticket(params))


def test_list_order_and_repeats():
    params = scaffold_request()
    params["request"].update(order_type="stop_limit", stop_price="42.33")
    params["client_profile"][CONCENTRATION] = "42.32"
    assert_result(params, expected_scaffold(params))
    params["advisor_reference"] = params["client_reference"]
    params["request"]["instrument"] = params["account_reference"]
    params["request"]["stop_price"] = "250"
    params["client_profile"][CONCENTRATION] = "41.20"
    expected = expected_scaffold(params)
    expected["justification_scaffold"]["bracketable_references"] = [
        "CL-2041",
        "ACCT-7782",
        "RQ-90311",
    ]
    expected["justification_scaffold"]["admitted_figures"] = ["250", "41.20"]
    assert_result(params, expected)
    params["client_profile"][CONCENTRATION] = "41.2"
    expected = expected_scaffold(params)
    expected["justification_scaffold"]["admitted_figures"] = ["250", "41.20", "41.2"]
    assert_result(params, expected)


def test_reordered_request_keeps_the_ticket_field_order():
    params = staging_request()
    params["request"] = dict(reversed(params["request"].items()))
    params["client_profile"] = dict(reversed(params["client_profile"].items()))
    params = dict(reversed(params.items()))
    assert_result(params, expected_ticket(params))


@pytest.mark.parametrize(
    "text, reason",
    [
        ("[", "malformed_token"),
        ("]", "malformed_token"),
        ("[]", "malformed_token"),
        ("[CL-2041]]", "malformed_token"),
        ("[[CL-2041]", "malformed_token"),
        ("[Risk_tolerance=moderate]", "malformed_token"),
        ("[risk_tolerance=]", "malformed_token"),
        ("[" + "a" * 41 + "=high]", "malformed_token"),
        ("[risk_tolerance=" + "a" * 33 + "]", "malformed_token"),
        ("[" + "B" * 65 + "]", "malformed_token"),
        ("[net_worth=high]", "unknown_point"),
        ("[post_trade_concentration_percent=4]", "unknown_point"),
        ("[UNHELD]", "unknown_reference"),
        ("[cl-2041]", "unknown_reference"),
        ("[CL-2041] [ACCT-7782] [ADV-115] [RQ-90311] [SYN-GROWTH-A]", None),
    ],
)
def test_reference_rule_cases(text, reason):
    params = staging_request()
    set_paragraphs(params, " ".join(citations(params)), text)
    expected = (
        error(REFERENCE_ERROR, reason, SECOND) if reason else expected_ticket(params)
    )
    assert_result(params, expected)


@pytest.mark.parametrize(
    "citation",
    [
        "[risk_tolerance=moderat]",
        "[risk_tolerance=Moderate]",
        "[risk_tolerance=moderate] [risk_tolerance=low]",
        "[post_trade_concentration_percent=8.50]",
    ],
)
def test_agreement_rule_cases(citation):
    params = staging_request()
    params["client_profile"][CONCENTRATION] = "8.5"
    set_paragraphs(params, " ".join(citations(params)), citation)
    assert_result(params, error(AGREEMENT_ERROR, "value_differs", SECOND))


@pytest.mark.parametrize("point", ["conduct_standard", *PROFILE_POINTS])
def test_coverage_rule_cases(point):
    params = staging_request()
    params["client_profile"][CONCENTRATION] = "8.5"
    tokens = citations(params)
    remaining = [token for token in tokens if not token.startswith("[" + point + "=")]
    set_paragraphs(params, " ".join(remaining), remaining[0])
    assert_result(params, error(COVERAGE_ERROR, "point_missing", PARAGRAPHS))
    set_paragraphs(params, " ".join(reversed(tokens)), tokens[0])
    assert_result(params, expected_ticket(params))
    if point == CONCENTRATION:
        del params["client_profile"][CONCENTRATION]
        set_paragraphs(params, " ".join(remaining))
        assert_result(params, expected_ticket(params))


NUMBER_WORD_CASES = (
    "tWo Three fOur Five Six Seven Eight Nine Ten Eleven Twelve Thirteen Fourteen "
    "Fifteen Sixteen Seventeen Eighteen Nineteen Twenty Thirty Forty Fifty Sixty "
    "Seventy Eighty Ninety Hundred Thousand Million Billion Trillion Double Twice "
    "Triple Doubled Tripled Halved"
).split(" ")


@pytest.mark.parametrize(
    "text, allowed",
    [
        ("\u0663", False),
        ("\uff15", False),
        ("A23", True),
        ("XA23", False),
        ("_24", False),
        ("2026-11-24", False),
        ("CL-2041", False),
        ("[CL-2041]", True),
        ("v2.5", False),
        ("24,", True),
        ("2[risk_tolerance=moderate]4", False),
        ("24.0", False),
        ("41.20", True),
        ("41.2", False),
        ("24.00", False),
        ("...", True),
        (",.", True),
        ("network", True),
        ("one", True),
        ("\u00b2 \u2461 \u4e09", True),
        *[(word, False) for word in NUMBER_WORD_CASES],
    ],
)
def test_figure_rule_cases(text, allowed):
    params = staging_request()
    params["request"]["quantity"] = "24"
    params["request"]["instrument"] = "A23"
    set_paragraphs(params, text, " ".join(citations(params)))
    expected = (
        expected_ticket(params)
        if allowed
        else error(FIGURE_ERROR, "unsupported_figure", FIRST)
    )
    assert_result(params, expected)


@pytest.mark.parametrize(
    "text, quantity, allowed",
    [
        ("5,0000", "50000", False),
        ("1,0000", "10000", False),
        ("6.0.0", "6.00", False),
        ("12.50.00", "12.5000", False),
        ("1,,000", "1000", False),
        ("12..50", "12.50", False),
        ("8,000.", "8000", True),
        ("12..", "12", False),
        ("8,000.,", "8000", False),
        (".5", "5", False),
        (".5", "0.5", False),
        ("1,200", "1200", True),
        ("1,200.50", "1200.50", True),
        ("1.2,345", "1.2345", False),
        ("0.5", "5", True),
    ],
)
def test_figure_rule_number_form(text, quantity, allowed):
    params = staging_request()
    params["request"]["quantity"] = quantity
    params["client_profile"][CONCENTRATION] = "0.5"
    set_paragraphs(params, " ".join(citations(params)), text)
    expected = (
        expected_ticket(params)
        if allowed
        else error(FIGURE_ERROR, "unsupported_figure", SECOND)
    )
    assert_result(params, expected)


def test_figure_rule_applies_after_an_admitted_token():
    params = staging_request()
    params["request"]["instrument"] = "AB2"
    params["request"]["quantity"] = "5"
    set_paragraphs(params, " ".join(citations(params)), "AB2.5")
    assert_result(params, error(FIGURE_ERROR, "unsupported_figure", SECOND))


def test_dates_are_read_as_separate_numbers():
    params = staging_request()
    params["request"].update(
        quantity="24", order_type="stop_limit", limit_price="11", stop_price="2026"
    )
    set_paragraphs(params, " ".join(citations(params)), "2026-11-24")
    assert_result(params, expected_ticket(params))


def apply_fault(params, stage):
    paragraphs = params["justification"]["paragraphs"]
    if stage == 1:
        params["request"]["currency"] = "MARKER"
    elif stage == 2:
        params["staged_on"] = "MARKER"
    elif stage == 3:
        params["request"]["stop_price"] = "944.01"
    elif stage == 4:
        paragraphs[1] += " [MARKER]"
    elif stage == 5:
        paragraphs[1] += " [risk_tolerance=MARKER]"
    elif stage == 6:
        paragraphs[1] = paragraphs[1].replace("[liquidity_need=low]", "MARKER")
    elif stage == 7:
        paragraphs[0] += " MARKER 944.01"
    else:
        raise AssertionError(stage)


def fault_envelope(stage):
    return {
        1: error("INVALID_REQUEST", "invalid_value", "request.currency"),
        2: error("INVALID_DATE", "invalid_date", "staged_on"),
        3: error(ORDER_ERROR, "price_not_taken", "request.stop_price"),
        4: error(REFERENCE_ERROR, "unknown_reference", SECOND),
        5: error(AGREEMENT_ERROR, "value_differs", SECOND),
        6: error(COVERAGE_ERROR, "point_missing", PARAGRAPHS),
        7: error(FIGURE_ERROR, "unsupported_figure", FIRST),
    }[stage]


@pytest.mark.parametrize("earlier", range(1, 7))
def test_check_order_pairs(earlier):
    control = staging_request()
    apply_fault(control, earlier + 1)
    both = copy.deepcopy(control)
    apply_fault(both, earlier)
    assert_result(both, fault_envelope(earlier))
    assert_result(control, fault_envelope(earlier + 1))


@pytest.mark.parametrize("earlier", [4, 5, 6])
def test_each_justification_rule_runs_over_every_paragraph_first(earlier):
    control = staging_request()
    if earlier == 4:
        control["justification"]["paragraphs"][0] += " [conduct_standard=fiduciary]"
        later_error = error(AGREEMENT_ERROR, "value_differs", FIRST)
    elif earlier == 5:
        paragraphs = control["justification"]["paragraphs"]
        paragraphs[0] = paragraphs[0].replace("[time_horizon=long]", "long")
        later_error = fault_envelope(6)
    else:
        apply_fault(control, 7)
        later_error = fault_envelope(7)
    both = copy.deepcopy(control)
    apply_fault(both, earlier)
    assert_result(both, fault_envelope(earlier))
    assert_result(control, later_error)


@pytest.mark.parametrize("stage", range(1, 8))
def test_error_details_never_echo_input_text(stage):
    params = staging_request()
    params["advisor_notes"] = "MARKER 944.01"
    apply_fault(params, stage)
    expected = fault_envelope(stage)
    result = assert_result(params, expected)
    detail = json.dumps(result["error"]["detail"])
    assert "MARKER" not in detail
    assert "944.01" not in detail


def test_unexpected_fault_returns_internal_error(monkeypatch):
    def fail(params):
        raise RuntimeError("private diagnostic")

    monkeypatch.setattr(runtime, "_execute", fail, raising=False)
    expected = {
        "status": "error",
        "error": {
            "code": "INTERNAL_ERROR",
            "detail": {"reason": "internal_error", "exception": "RuntimeError"},
        },
    }
    assert_result(staging_request(), expected)
