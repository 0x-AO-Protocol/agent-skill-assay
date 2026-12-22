# SPDX-License-Identifier: MIT
"""Check scheduled literature sample dispatch."""

import ast
import copy
import decimal
import json
import re
import subprocess
import sys
from pathlib import Path

import jsonschema
import pytest
import yaml

from . import skill

SKILL = skill.ScheduledLiteratureSampleDispatchSkill()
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
    "fixtures/prepare_batch_awaiting_decision_params.json",
    "fixtures/expected_prepare_batch_awaiting_decision.json",
    "fixtures/release_on_matching_approval_params.json",
    "fixtures/expected_release_on_matching_approval.json",
    "fixtures/release_on_rejection_params.json",
    "fixtures/expected_release_on_rejection.json",
    "fixtures/prepare_spend_equal_to_cap_params.json",
    "fixtures/expected_prepare_spend_equal_to_cap.json",
    "fixtures/prepare_with_approval_params.json",
    "fixtures/expected_prepare_with_approval.json",
    "fixtures/prepare_with_impossible_date_params.json",
    "fixtures/expected_prepare_with_impossible_date.json",
    "fixtures/prepare_with_share_above_hundred_params.json",
    "fixtures/expected_prepare_with_share_above_hundred.json",
    "fixtures/prepare_with_repeated_line_id_params.json",
    "fixtures/expected_prepare_with_repeated_line_id.json",
    "fixtures/prepare_with_unlisted_recipient_params.json",
    "fixtures/expected_prepare_with_unlisted_recipient.json",
    "fixtures/prepare_with_uncatalogued_item_params.json",
    "fixtures/expected_prepare_with_uncatalogued_item.json",
    "fixtures/prepare_with_recipient_missing_attribute_params.json",
    "fixtures/expected_prepare_with_recipient_missing_attribute.json",
    "fixtures/prepare_with_every_recipient_excluded_params.json",
    "fixtures/expected_prepare_with_every_recipient_excluded.json",
    "fixtures/prepare_with_spend_above_cap_params.json",
    "fixtures/expected_prepare_with_spend_above_cap.json",
    "fixtures/release_with_other_reference_params.json",
    "fixtures/expected_release_with_other_reference.json",
    "fixtures/prepare_with_impossible_date_and_repeated_line_params.json",
    "fixtures/expected_prepare_with_impossible_date_and_repeated_line.json",
    "fixtures/release_after_kind_change_params.json",
    "fixtures/expected_release_after_kind_change.json",
}
EXAMPLES = [
    (
        "prepare_batch_awaiting_decision_params.json",
        "expected_prepare_batch_awaiting_decision.json",
    ),
    (
        "release_on_matching_approval_params.json",
        "expected_release_on_matching_approval.json",
    ),
    ("release_on_rejection_params.json", "expected_release_on_rejection.json"),
    (
        "prepare_spend_equal_to_cap_params.json",
        "expected_prepare_spend_equal_to_cap.json",
    ),
    ("prepare_with_approval_params.json", "expected_prepare_with_approval.json"),
    (
        "prepare_with_impossible_date_params.json",
        "expected_prepare_with_impossible_date.json",
    ),
    (
        "prepare_with_share_above_hundred_params.json",
        "expected_prepare_with_share_above_hundred.json",
    ),
    (
        "prepare_with_repeated_line_id_params.json",
        "expected_prepare_with_repeated_line_id.json",
    ),
    (
        "prepare_with_unlisted_recipient_params.json",
        "expected_prepare_with_unlisted_recipient.json",
    ),
    (
        "prepare_with_uncatalogued_item_params.json",
        "expected_prepare_with_uncatalogued_item.json",
    ),
    (
        "prepare_with_recipient_missing_attribute_params.json",
        "expected_prepare_with_recipient_missing_attribute.json",
    ),
    (
        "prepare_with_every_recipient_excluded_params.json",
        "expected_prepare_with_every_recipient_excluded.json",
    ),
    (
        "prepare_with_spend_above_cap_params.json",
        "expected_prepare_with_spend_above_cap.json",
    ),
    (
        "release_with_other_reference_params.json",
        "expected_release_with_other_reference.json",
    ),
    (
        "prepare_with_impossible_date_and_repeated_line_params.json",
        "expected_prepare_with_impossible_date_and_repeated_line.json",
    ),
    (
        "release_after_kind_change_params.json",
        "expected_release_after_kind_change.json",
    ),
]
VALID = 4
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
            "Prepare a batch of planned literature and sample dispatches under an exclusion rule and a "
            "sample budget, and release its dispatch instructions and log entries on a recorded "
            "approval of that exact batch."
        ),
    ),
    (
        "",
        (
            "The skill takes a dispatch date, a sample budget, an exclusion rule, the recipients with "
            "their attributes, an item catalogue and the planned recipient-item lines. It drops the "
            "planned lines whose recipient the exclusion rule disqualifies, prices the remaining lines, "
            "checks the sample spend against the budget cap and binds the batch to a reference computed "
            "from its content. With `prepare` it returns the batch awaiting the operator's decision; "
            "with `release` it checks the operator's recorded decision against that reference and, on "
            "an approval, returns one dispatch instruction and one log entry per batch line."
        ),
    ),
    (
        "",
        (
            "The skill is deterministic and makes no model call. It sends nothing, ships nothing and "
            "writes no record: the caller carries out each send and shipment and writes each log entry "
            "from the returned data."
        ),
    ),
    (
        "1. ",
        (
            "Dispatch instructions and log entries are returned only for a `release` request whose "
            "approval names the batch's own reference and approves it."
        ),
    ),
    (
        "2. ",
        (
            "The batch reference changes when the date, the currency, a batch line, an item's kind, a "
            "quantity or a line cost changes, so the approval of one batch does not match a changed "
            "batch."
        ),
    ),
    (
        "3. ",
        "A planned line whose recipient the exclusion rule disqualifies is left out of the batch.",
    ),
    (
        "4. ",
        (
            "A request whose cumulative sample spend would be greater than the budget cap fails, and no "
            "batch is returned."
        ),
    ),
    (
        "- `prepare`: ",
        (
            "build the batch and return it awaiting the operator's decision, with no dispatch "
            "instruction and no log entry."
        ),
    ),
    (
        "- `release`: ",
        (
            "build the same batch, check the recorded decision against its reference, and return the "
            "dispatch instructions and log entries on an approval, or neither on a rejection."
        ),
    ),
    (
        "",
        (
            "Do not call it to send literature, ship samples, write customer records or choose who "
            "should receive an item: those steps stay with the caller and the operator."
        ),
    ),
    (
        "- ",
        (
            "Gathers the recipients, their attributes, the item catalogue and the planned lines, and "
            "passes them in the request."
        ),
    ),
    (
        "- ",
        (
            "Shows a prepared batch to the operator and records the operator's decision, which a "
            "`release` request carries as `approval`."
        ),
    ),
    (
        "- ",
        (
            "Carries out each dispatch instruction of a released batch, a send or a shipment, and "
            "writes each log entry under its `record_key`."
        ),
    ),
    (
        "- ",
        (
            "Reports any line whose send, shipment or record write did not complete; the skill does not "
            "observe them."
        ),
    ),
    (
        "- ",
        (
            "Supplies the time stamp of the log entries (`release_timestamp`) and keeps "
            "`budget.spend_to_date` current between runs, including the sample cost of each released "
            "batch."
        ),
    ),
    (
        "",
        (
            "The request is one JSON object; an unknown key is refused at every level. Every scalar is "
            "a JSON string, except `quantity`, a JSON integer (a boolean is not an integer). The forms "
            "of a calendar date, a UTC time stamp, a money amount, a percentage, an identifier, an "
            "attribute name, a batch reference and a currency are matched against the whole string in "
            "ASCII, so a trailing line feed fails."
        ),
    ),
    ("- `action`: ", "Required; `prepare` or `release`."),
    (
        "- `dispatch_date`: ",
        "Required; the scheduled date of the batch, a calendar date.",
    ),
    (
        "- `budget`: ",
        (
            "Required; an object with exactly the keys `income_base` (a money amount above zero), "
            "`planned_share_percent` (a percentage), `spend_to_date` (a money amount: the sample spend "
            "already booked against this budget) and `currency` (three uppercase ASCII letters; every "
            "money amount of the request is in this currency)."
        ),
    ),
    (
        "- `exclusion_rule`: ",
        (
            "Required; an object with exactly the keys `attribute` (an attribute name) and "
            "`disqualifying_values` (a list of 1 to 20 one-line texts)."
        ),
    ),
    (
        "- `recipients`: ",
        (
            "Required; a list of 1 to 500 objects, each with exactly the keys `recipient_id` (an "
            "identifier, unique among the recipients) and `attributes` (an object of 0 to 20 entries, "
            "each key an attribute name and each value a one-line text)."
        ),
    ),
    (
        "- `items`: ",
        (
            "Required; a list of 1 to 200 objects, each with exactly the keys `item_id` (an identifier, "
            "unique among the items), `kind` (`printed_literature`, `digital_literature` or `sample`) "
            "and `unit_cost` (a money amount)."
        ),
    ),
    (
        "- `planned_dispatches`: ",
        (
            "Required; a list of 1 to 1000 objects, each with exactly the keys `line_id` (an "
            "identifier, unique among the planned lines), `recipient_id` and `item_id` (identifiers of "
            "a listed recipient and a listed item) and `quantity` (a JSON integer from 1 to 10000, "
            "written without a fraction or an exponent); the batch keeps this order."
        ),
    ),
    (
        "- `approval`: ",
        (
            "Required with `release` and refused with `prepare`; an object with exactly the keys "
            "`batch_reference` (a batch reference), `decision` (`approved` or `rejected`) and "
            "`approver_ref` (an identifier of the operator who decided)."
        ),
    ),
    (
        "- `release_timestamp`: ",
        (
            "Required with `release` and refused with `prepare`; a UTC time stamp, copied to every log "
            "entry as supplied."
        ),
    ),
    (
        "- ",
        (
            "A calendar date is written as a four-digit year, a two-digit month and a two-digit day, "
            "joined by hyphens, and must name a real date: February 30 is refused."
        ),
    ),
    (
        "- ",
        (
            "A UTC time stamp is a calendar date, the letter `T`, a two-digit hour, minute and second "
            "joined by colons, and the letter `Z`; the hour runs from 00 to 23, and the minute and the "
            "second from 00 to 59."
        ),
    ),
    (
        "- ",
        (
            "A money amount is an integer part, `0` or one to twelve digits with no leading zero, "
            "optionally followed by a point and one or two digits."
        ),
    ),
    (
        "- ",
        (
            "A percentage has the form of a money amount with an integer part of one to three digits, "
            "and is at most 100."
        ),
    ),
    (
        "- ",
        (
            "An identifier is 1 to 40 characters: an ASCII letter or digit, then ASCII letters, digits, "
            "`.`, `_` or `-`."
        ),
    ),
    (
        "- ",
        (
            "An attribute name is 1 to 40 characters: a lowercase ASCII letter, then lowercase ASCII "
            "letters, digits or `_`."
        ),
    ),
    ("- ", "A batch reference is `SDB-` followed by 16 lowercase hexadecimal digits."),
    (
        "- ",
        (
            "A one-line text is 1 to 64 code points, not made only of U+0020 spaces, with no "
            "control character (U+0000 to U+001F and U+007F to U+009F) and no unpaired surrogate."
        ),
    ),
    (
        "- ",
        (
            "A value is compared after removing U+0020 spaces at both ends and folding the ASCII "
            "letters `A` to `Z` to `a` to `z`; no other character changes."
        ),
    ),
    (
        "- ",
        (
            "A recipient is disqualified when the value of its attribute named by "
            "`exclusion_rule.attribute`, compared this way, equals one of the `disqualifying_values`, "
            "compared this way."
        ),
    ),
    (
        "- ",
        (
            "Each recipient named by a planned line must carry that attribute; a request in which one "
            "does not fails with `EXCLUSION_ATTRIBUTE_MISSING`. A recipient named by no planned line is "
            "not evaluated."
        ),
    ),
    (
        "- ",
        "The batch is the planned lines whose recipient is not disqualified, in planned order.",
    ),
    ("- ", "A line cost is the line's `quantity` times its item's `unit_cost`."),
    (
        "- ",
        (
            "`sample_cost_total` is the sum of the line costs of the batch lines whose item kind is "
            "`sample`, and `literature_cost_total` the sum of the line costs of the other batch lines."
        ),
    ),
    (
        "- ",
        (
            "`budget_cap` is `income_base` times `planned_share_percent` divided by 100, rounded down "
            "to the cent, so the cap is not above the exact quotient."
        ),
    ),
    (
        "- ",
        (
            "The cumulative sample spend is `spend_to_date` plus `sample_cost_total`. When it is "
            "greater than `budget_cap`, the request fails with `BUDGET_EXCEEDED`; a cumulative spend "
            "equal to the cap passes."
        ),
    ),
    (
        "- ",
        "`budget_remaining_after` is `budget_cap` minus the cumulative sample spend.",
    ),
    (
        "- ",
        (
            "Line costs and sums are exact. Each computed money figure is returned with exactly "
            "two decimals, with no exponent, no thousands separator and no sign. Each "
            "`unit_cost` is returned exactly as supplied."
        ),
    ),
    (
        "- ",
        (
            "The figures are computed in decimal arithmetic with a private context of fixed settings, "
            "so no returned value depends on the caller's decimal context."
        ),
    ),
    (
        "- ",
        (
            "`batch_reference` is `SDB-` followed by the first 16 characters of the lowercase "
            "hexadecimal SHA-256 digest of the batch text, encoded as UTF-8."
        ),
    ),
    (
        "- ",
        (
            "The batch text is these lines, joined by a line feed with none at the end: `batch-v2`; "
            "`date=` and the dispatch date; `currency=` and `budget.currency`; for each batch line, in "
            "batch order, `line=` and its `line_id`, `recipient_id`, `item_id`, item `kind`, `quantity` "
            "and line cost, separated by `|`; and `total=` and the sum of `sample_cost_total` and "
            "`literature_cost_total`. Dates and money figures are written as the result writes them, "
            "and the quantity in decimal digits."
        ),
    ),
    (
        "- ",
        (
            "The reference changes when the date, the currency, a batch line, an item's kind, a "
            "quantity or a line cost changes. The budget figures, the exclusion rule and the dropped "
            "lines enter it only through the batch lines they leave."
        ),
    ),
    (
        "- ",
        (
            "An item's kind decides the channel of its lines, so a batch in which an item's kind "
            "changed gets a new reference, and the approval of the earlier batch does not match it."
        ),
    ),
    (
        "- ",
        (
            "With `prepare`, `batch_status` is `awaiting_approval`, `awaiting_approval` is true, and "
            "`dispatch_instructions` and `dispatch_log` are empty lists."
        ),
    ),
    (
        "- ",
        (
            "With `release`, an approval whose `batch_reference` equals the batch's reference and whose "
            "`decision` is `approved` gives `batch_status` `released`, with one dispatch instruction "
            "and one log entry per batch line."
        ),
    ),
    (
        "- ",
        (
            "With `release`, an approval whose `batch_reference` equals the batch's reference and whose "
            "`decision` is `rejected` gives `batch_status` `rejected`, and `dispatch_instructions` and "
            "`dispatch_log` are empty lists."
        ),
    ),
    (
        "- ",
        (
            "With `release`, an approval whose `batch_reference` differs from the batch's reference "
            "fails with `APPROVAL_MISMATCH`, whatever its decision."
        ),
    ),
    (
        "- ",
        (
            "`awaiting_approval` means the batch must not go out yet; `rejected` means the operator "
            "declined it."
        ),
    ),
    ("", "A completed result holds these fields, in this order:"),
    ("- `status`: ", "`completed`; an error envelope has `error` instead."),
    (
        "- `batch_status`: ",
        "`awaiting_approval`, `released` or `rejected`, as stated under The decision.",
    ),
    (
        "- `awaiting_approval`: ",
        "true exactly when `batch_status` is `awaiting_approval`.",
    ),
    (
        "- `batch_reference`: ",
        "the batch reference, as computed under The batch reference.",
    ),
    ("- `dispatch_date`: ", "the dispatch date, written as a calendar date."),
    ("- `currency`: ", "the currency of every money figure, `budget.currency`."),
    (
        "- `dispatch_list`: ",
        (
            "one object per batch line, in batch order, with `line_id`, `recipient_id`, `item_id`, "
            "`kind`, `quantity`, `unit_cost` (the supplied string, unchanged) and `line_cost`."
        ),
    ),
    (
        "- `excluded_count`: ",
        (
            "the number of distinct recipients, named by planned lines, that the exclusion rule "
            "disqualifies."
        ),
    ),
    (
        "- `excluded_recipient_ids`: ",
        (
            "those recipients, in the order of their first planned line; an empty list when there is "
            "none."
        ),
    ),
    (
        "- `sample_cost_total`: ",
        "the sample cost of the batch, as computed under Figures.",
    ),
    (
        "- `literature_cost_total`: ",
        "the literature cost of the batch, as computed under Figures.",
    ),
    ("- `budget_cap`: ", "the budget cap, as computed under Figures."),
    (
        "- `budget_remaining_after`: ",
        "the budget cap minus the cumulative sample spend; `0.00` when the two are equal.",
    ),
    (
        "- `dispatch_instructions`: ",
        (
            "for a released batch, one object per batch line, in batch order, with `line_id`, `channel` "
            "(`send` for an item of kind `digital_literature`, `shipment` for `printed_literature` and "
            "`sample`), `recipient_id`, `item_id` and `quantity`; otherwise an empty list."
        ),
    ),
    (
        "- `dispatch_log`: ",
        (
            "for a released batch, one object per batch line, in batch order, with `record_key` (the "
            "batch reference, `/` and the `line_id`), `line_id`, `recipient_id`, `item_id`, `quantity`, "
            "`logged_at` (`release_timestamp` as supplied) and `approver_ref` (from `approval`); "
            "otherwise an empty list."
        ),
    ),
    (
        "- `record_count`: ",
        "the number of entries of `dispatch_log`, which the caller writes.",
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
            " no batch, no dispatch instruction and no log entry."
        ),
    ),
    (
        "- ",
        (
            "For a code of the error registry, `detail` holds `reason`, a fixed lowercase token, and "
            "`path` when the failure has a location; a detail holds no value of the request."
        ),
    ),
    (
        "- ",
        (
            "`path` is built from the listed key names and array indexes, for example "
            "`planned_dispatches[1].line_id`. For an unknown key, `path` names the object that holds "
            "it, never the key itself, and there is no `path` when the key is at the top level."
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
            "`INVALID_REQUEST`: the request is not an object; `action` is absent, not a string or not "
            "`prepare` or `release`; a key is unknown, or a required key is missing; a value has the "
            "wrong JSON type; a count or an integer is outside its bounds; an identifier, batch "
            "reference, attribute name or currency does not match its form; a one-line text breaks its "
            "rule; a `kind` or `decision` is outside its values; `approval` or `release_timestamp` is "
            "absent with `release` or present with `prepare`."
        ),
    ),
    (
        "2. ",
        (
            "`INVALID_DATE`: `dispatch_date` or `release_timestamp` does not match its form or names no "
            "calendar date, or a time stamp's hour, minute or second is outside its range."
        ),
    ),
    (
        "3. ",
        (
            "`INVALID_AMOUNT`: `income_base`, `planned_share_percent`, `spend_to_date` or a `unit_cost` "
            "does not match its form or its bound."
        ),
    ),
    (
        "4. ",
        (
            "`DUPLICATE_IDENTIFIER`: a `recipient_id` occurs twice among the recipients, then an "
            "`item_id` twice among the items, then a `line_id` twice among the planned lines."
        ),
    ),
    (
        "5. ",
        "`UNKNOWN_RECIPIENT`: a planned line, the first in planned order, names no listed recipient.",
    ),
    (
        "6. ",
        "`UNKNOWN_ITEM`: a planned line, the first in planned order, names no listed item.",
    ),
    (
        "7. ",
        (
            "`EXCLUSION_ATTRIBUTE_MISSING`: a recipient named by a planned line, the first in planned "
            "order, has no attribute named by `exclusion_rule.attribute`."
        ),
    ),
    (
        "8. ",
        "`NOTHING_TO_DISPATCH`: the exclusion rule disqualifies the recipient of each planned line.",
    ),
    (
        "9. ",
        "`BUDGET_EXCEEDED`: the cumulative sample spend is greater than `budget_cap`.",
    ),
    (
        "10. ",
        (
            "`APPROVAL_MISMATCH`: with `release`, `approval.batch_reference` differs from the batch's "
            "reference."
        ),
    ),
    (
        "",
        (
            "Within a check, fields are taken in the order of the Request section, array entries by "
            "index, and the keys of an entry in their listed order. In each object, an unknown key is "
            "reported before the listed keys are checked."
        ),
    ),
    ("- ", "One batch per call; the skill keeps nothing between calls."),
    (
        "- ",
        (
            "The decision, the time stamp and the spend to date are taken as supplied: the skill reads "
            "no clock and confirms none of them elsewhere."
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
            "the checks, the exclusion rule, the figures, the batch reference and the result, in Python "
            "with the standard library and the registry's skill base class."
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
    ("manifest.yaml", "parameters.action.description", 16, "equal"),
    ("skill.py", "PARAMETERS.action.description", 16, "equal"),
    ("manifest.yaml", "parameters.dispatch_date.description", 17, "equal"),
    ("skill.py", "PARAMETERS.dispatch_date.description", 17, "equal"),
    ("manifest.yaml", "parameters.budget.description", 18, "equal"),
    ("skill.py", "PARAMETERS.budget.description", 18, "equal"),
    ("manifest.yaml", "parameters.exclusion_rule.description", 19, "equal"),
    ("skill.py", "PARAMETERS.exclusion_rule.description", 19, "equal"),
    ("manifest.yaml", "parameters.recipients.description", 20, "equal"),
    ("skill.py", "PARAMETERS.recipients.description", 20, "equal"),
    ("manifest.yaml", "parameters.items.description", 21, "equal"),
    ("skill.py", "PARAMETERS.items.description", 21, "equal"),
    ("manifest.yaml", "parameters.planned_dispatches.description", 22, "equal"),
    ("skill.py", "PARAMETERS.planned_dispatches.description", 22, "equal"),
    ("manifest.yaml", "parameters.approval.description", 23, "equal"),
    ("skill.py", "PARAMETERS.approval.description", 23, "equal"),
    ("manifest.yaml", "parameters.release_timestamp.description", 24, "equal"),
    ("skill.py", "PARAMETERS.release_timestamp.description", 24, "equal"),
    ("manifest.yaml", "outputs.status.description", 54, "sentence"),
    ("manifest.yaml", "outputs.batch_status.description", 55, "equal"),
    ("manifest.yaml", "outputs.awaiting_approval.description", 56, "equal"),
    ("manifest.yaml", "outputs.batch_reference.description", 57, "equal"),
    ("manifest.yaml", "outputs.dispatch_date.description", 58, "equal"),
    ("manifest.yaml", "outputs.currency.description", 59, "equal"),
    ("manifest.yaml", "outputs.dispatch_list.description", 60, "equal"),
    ("manifest.yaml", "outputs.excluded_count.description", 61, "equal"),
    ("manifest.yaml", "outputs.excluded_recipient_ids.description", 62, "equal"),
    ("manifest.yaml", "outputs.sample_cost_total.description", 63, "equal"),
    ("manifest.yaml", "outputs.literature_cost_total.description", 64, "equal"),
    ("manifest.yaml", "outputs.budget_cap.description", 65, "equal"),
    ("manifest.yaml", "outputs.budget_remaining_after.description", 66, "equal"),
    ("manifest.yaml", "outputs.dispatch_instructions.description", 67, "equal"),
    ("manifest.yaml", "outputs.dispatch_log.description", 68, "equal"),
    ("manifest.yaml", "outputs.record_count.description", 69, "equal"),
    ("manifest.yaml", "outputs.status.description", 70, "sentence"),
    ("schemas/request.schema.json", "/description", 92, "equal"),
    ("schemas/output.schema.json", "/description", 92, "equal"),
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
    data = manifest()
    assert data["name"] == "office/scheduled_literature_sample_dispatch"
    assert data["version"] == "0.1.0"
    assert data["norm_version"] == "norms-1.0.0"
    assert data["category"] == "office"
    assert data["trust_tier"] == "L0"
    assert data["origin"] == "ao_standard"
    assert data["issuer"] == ISSUER
    assert data["serves_dwa"] == {"onet_release": "31.0", "ids": ["4.A.4.a.6.c.9"]}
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
        "dispatch_date": "string",
        "budget": "object",
        "exclusion_rule": "object",
        "recipients": "array",
        "items": "array",
        "planned_dispatches": "array",
        "approval": "object",
        "release_timestamp": "string",
    }
    assert list(parameters["properties"]) == list(types)
    for name, item in parameters["properties"].items():
        assert set(item) == (
            {"type", "description", "enum"}
            if name == "action"
            else {"type", "description"}
        )
        assert item["type"] == types[name] and item["description"]
    assert parameters["properties"]["action"]["enum"] == ["prepare", "release"]
    assert skill.PARAMETERS == parameters
    assert (
        SKILL.manifest
        == skill.MANIFEST
        == {"name": data["name"], "version": data["version"], "parameters": parameters}
    )
    output_types = {
        "status": "string",
        "batch_status": "string",
        "awaiting_approval": "boolean",
        "batch_reference": "string",
        "dispatch_date": "string",
        "currency": "string",
        "dispatch_list": "array",
        "excluded_count": "integer",
        "excluded_recipient_ids": "array",
        "sample_cost_total": "string",
        "literature_cost_total": "string",
        "budget_cap": "string",
        "budget_remaining_after": "string",
        "dispatch_instructions": "array",
        "dispatch_log": "array",
        "record_count": "integer",
    }
    assert list(data["outputs"]) == list(output_types)
    for key, item in data["outputs"].items():
        assert (
            set(item) == {"type", "description"} and item["type"] == output_types[key]
        )
    fields = [
        {"key": "status", "label": "Status"},
        {"key": "batch_status", "label": "Batch status"},
        {"key": "batch_reference", "label": "Batch reference"},
        {"key": "dispatch_date", "label": "Dispatch date"},
        {"key": "budget_remaining_after", "label": "Budget remaining"},
        {"key": "record_count", "label": "Log entries to write"},
    ]
    assert read_json("card.json") == {
        "name": "Scheduled Literature Sample Dispatch",
        "issuer": ISSUER,
        "icon": "list",
        "description": data["short_description"],
        "ui_schema": {"type": "card", "fields": fields},
    }
    sample = load_fixture("card_ui_samples.json")
    assert all(field["key"] in sample and field["label"] for field in fields)


def test_prepared_batch_drops_disqualified_recipient_and_awaits_decision():
    request = load_fixture("prepare_batch_awaiting_decision_params.json")
    expected = load_fixture("expected_prepare_batch_awaiting_decision.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_recorded_approval_of_same_batch_releases_instructions_and_log():
    request = load_fixture("release_on_matching_approval_params.json")
    expected = load_fixture("expected_release_on_matching_approval.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_recorded_rejection_releases_nothing():
    request = load_fixture("release_on_rejection_params.json")
    expected = load_fixture("expected_release_on_rejection.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_spend_equal_to_cap_passes_with_zero_remaining():
    request = load_fixture("prepare_spend_equal_to_cap_params.json")
    expected = load_fixture("expected_prepare_spend_equal_to_cap.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_approval_with_prepare_is_invalid_request():
    request = load_fixture("prepare_with_approval_params.json")
    expected = load_fixture("expected_prepare_with_approval.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_dispatch_date_february_thirtieth_is_invalid_date():
    request = load_fixture("prepare_with_impossible_date_params.json")
    expected = load_fixture("expected_prepare_with_impossible_date.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_planned_share_above_hundred_is_invalid_amount():
    request = load_fixture("prepare_with_share_above_hundred_params.json")
    expected = load_fixture("expected_prepare_with_share_above_hundred.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_repeated_line_id_is_duplicate_identifier():
    request = load_fixture("prepare_with_repeated_line_id_params.json")
    expected = load_fixture("expected_prepare_with_repeated_line_id.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_unlisted_recipient_is_unknown_recipient():
    request = load_fixture("prepare_with_unlisted_recipient_params.json")
    expected = load_fixture("expected_prepare_with_unlisted_recipient.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_uncatalogued_item_is_unknown_item():
    request = load_fixture("prepare_with_uncatalogued_item_params.json")
    expected = load_fixture("expected_prepare_with_uncatalogued_item.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_recipient_without_rule_attribute_is_refused():
    request = load_fixture("prepare_with_recipient_missing_attribute_params.json")
    expected = load_fixture("expected_prepare_with_recipient_missing_attribute.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_all_recipients_disqualified_gives_nothing_to_dispatch():
    request = load_fixture("prepare_with_every_recipient_excluded_params.json")
    expected = load_fixture("expected_prepare_with_every_recipient_excluded.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_spend_one_cent_above_cap_is_budget_exceeded():
    request = load_fixture("prepare_with_spend_above_cap_params.json")
    expected = load_fixture("expected_prepare_with_spend_above_cap.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_approval_for_other_reference_is_mismatch():
    request = load_fixture("release_with_other_reference_params.json")
    expected = load_fixture("expected_release_with_other_reference.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_bad_date_and_repeated_line_give_earlier_code():
    request = load_fixture("prepare_with_impossible_date_and_repeated_line_params.json")
    expected = load_fixture(
        "expected_prepare_with_impossible_date_and_repeated_line.json"
    )
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_kind_changed_after_approval_is_mismatch():
    request = load_fixture("release_after_kind_change_params.json")
    expected = load_fixture("expected_release_after_kind_change.json")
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
        load_fixture("prepare_batch_awaiting_decision_params.json"),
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
        load_fixture("release_on_matching_approval_params.json"),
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


CHILD = """
import decimal
import json
import sys
sys.dont_write_bytecode = True
sys.path.insert(0, sys.argv[1])
if sys.argv[2] == "changed":
    for context in (decimal.DefaultContext, decimal.getcontext()):
        context.prec = 3
        context.rounding = decimal.ROUND_DOWN
        context.clear_traps()

from skills.office.scheduled_literature_sample_dispatch.skill import (
    ScheduledLiteratureSampleDispatchSkill,
)
skill = ScheduledLiteratureSampleDispatchSkill()
results = [skill.execute(p) for p in json.loads(sys.stdin.buffer.read())]
sys.stdout.buffer.write(json.dumps(results,sort_keys=True,separators=(",", ":")).encode())
"""


def child_results(params, mode):
    return subprocess.run(
        [sys.executable, "-I", "-c", CHILD, str(BUNDLE.resolve().parents[2]), mode],
        input=json.dumps(params).encode(),
        capture_output=True,
        check=True,
    ).stdout


def test_decimal_context():
    params = [load_fixture(p) for p, _ in EXAMPLES]
    before = copy.deepcopy(params)
    reference = [SKILL.execute(p) for p in params]
    with decimal.localcontext() as context:
        context.clear_flags()
        context.prec = 3
        context.rounding = decimal.ROUND_DOWN
        context.clear_traps()
        assert [SKILL.execute(p) for p in params] == reference
        assert context.prec == 3 and context.rounding == decimal.ROUND_DOWN
        assert not any(context.traps.values()) and not any(context.flags.values())
    assert params == before
    assert (
        child_results(params, "plain")
        == child_results(params, "changed")
        == json.dumps(reference, sort_keys=True, separators=(",", ":")).encode()
    )


DATE_NAMES = ["date"]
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


def prepare():
    return load_fixture("prepare_batch_awaiting_decision_params.json")


def release():
    return load_fixture("release_on_matching_approval_params.json")


def small():
    return {
        "action": "prepare",
        "dispatch_date": "2027-03-08",
        "budget": {
            "income_base": "250000.00",
            "planned_share_percent": "1.5",
            "spend_to_date": "0.00",
            "currency": "USD",
        },
        "exclusion_rule": {"attribute": "contact", "disqualifying_values": ["no"]},
        "recipients": [{"recipient_id": "Shop", "attributes": {"contact": "yes"}}],
        "items": [
            {"item_id": "Flyer", "kind": "printed_literature", "unit_cost": "4.5"}
        ],
        "planned_dispatches": [
            {
                "line_id": "Line",
                "recipient_id": "Shop",
                "item_id": "Flyer",
                "quantity": 2,
            }
        ],
    }


REFERENCE = "SDB-b947f86c45d00be2"


def flyer():
    return {
        "line_id": "Line",
        "recipient_id": "Shop",
        "item_id": "Flyer",
        "quantity": 2,
        "kind": "printed_literature",
        "unit_cost": "4.5",
        "line_cost": "9.00",
    }


def prepared(reference=REFERENCE):
    return {
        "status": "completed",
        "batch_status": "awaiting_approval",
        "awaiting_approval": True,
        "batch_reference": reference,
        "dispatch_date": "2027-03-08",
        "currency": "USD",
        "dispatch_list": [flyer()],
        "excluded_count": 0,
        "excluded_recipient_ids": [],
        "sample_cost_total": "0.00",
        "literature_cost_total": "9.00",
        "budget_cap": "3750.00",
        "budget_remaining_after": "3750.00",
        "dispatch_instructions": [],
        "dispatch_log": [],
        "record_count": 0,
    }


MISMATCH = error("APPROVAL_MISMATCH", "reference_mismatch", "approval.batch_reference")
OVER = error("BUDGET_EXCEEDED", "cap_exceeded")
NOTHING = error("NOTHING_TO_DISPATCH", "nothing_to_dispatch", "planned_dispatches")


def fault(params, problem):
    if problem == "shape":
        params["planned_dispatches"][0]["quantity"] = True
        return invalid("invalid_type", "planned_dispatches[0].quantity")
    if problem == "date":
        params["dispatch_date"] = "2027-13-01"
        return error("INVALID_DATE", "invalid_date", "dispatch_date")
    if problem == "amount":
        params["budget"]["income_base"] = "01"
        return error("INVALID_AMOUNT", "invalid_amount", "budget.income_base")
    if problem in ("recipients", "items", "planned_dispatches"):
        key = {
            "recipients": "recipient_id",
            "items": "item_id",
            "planned_dispatches": "line_id",
        }[problem]
        params[problem][1][key] = params[problem][0][key]
        return error("DUPLICATE_IDENTIFIER", "duplicate_id", problem + "[1]." + key)
    if problem == "recipient":
        params["planned_dispatches"][2]["recipient_id"] = "Absent"
        return error(
            "UNKNOWN_RECIPIENT",
            "unknown_recipient",
            "planned_dispatches[2].recipient_id",
        )
    if problem == "item":
        params["planned_dispatches"][0]["item_id"] = "Other"
        return error("UNKNOWN_ITEM", "unknown_item", "planned_dispatches[0].item_id")
    if problem == "attribute":
        del params["recipients"][2]["attributes"]["contact_preference"]
        return error(
            "EXCLUSION_ATTRIBUTE_MISSING",
            "attribute_missing",
            "recipients[2].attributes",
        )
    if problem == "empty":
        params["exclusion_rule"]["disqualifying_values"] += ["post", "email"]
        return NOTHING
    if problem == "cap":
        params["budget"]["spend_to_date"] = "3750.01"
        return OVER
    assert problem == "approval"
    params["approval"]["batch_reference"] = REFERENCE
    return MISMATCH


STAGES = [
    "shape",
    "date",
    "amount",
    "planned_dispatches",
    "recipient",
    "item",
    "attribute",
    "empty",
    "cap",
    "approval",
]
ORDER = list(zip(STAGES[:-1], STAGES[1:], strict=True)) + [
    ("recipients", "items"),
    ("items", "planned_dispatches"),
]


@pytest.mark.parametrize("earlier,later", ORDER)
def test_check_order(earlier, later):
    control = release()
    expected = fault(control, later)
    both = copy.deepcopy(control)
    first = fault(both, earlier)
    checked(both, first)
    checked(control, expected)


def test_batch_status_rule():
    for source, target in EXAMPLES[:3]:
        checked(load_fixture(source), load_fixture(target))
    for decision in ("approved", "rejected"):
        params = release()
        params["approval"].update(decision=decision, batch_reference=REFERENCE)
        checked(params, MISMATCH)


@pytest.mark.parametrize("key", ["approval", "release_timestamp"])
def test_approval_fields(key):
    params = prepare()
    approved = release()
    params[key] = approved.pop(key)
    checked(params, invalid("field_not_allowed", key))
    checked(approved, invalid("missing_field", key))


def test_kind_changed_batch_is_released_on_its_own_approval():
    params = load_fixture("release_after_kind_change_params.json")
    first = copy.deepcopy(params)
    first["action"] = "prepare"
    del first["approval"], first["release_timestamp"]
    expected = load_fixture("expected_prepare_batch_awaiting_decision.json")
    expected["batch_reference"] = "SDB-103b2f4cd46fcf49"
    expected["dispatch_list"][2]["kind"] = "printed_literature"
    checked(first, expected)
    assert params["approval"]["batch_reference"] == "SDB-6a010d5cffc53b11"
    checked(params, MISMATCH)
    changed = copy.deepcopy(params)
    changed["approval"]["batch_reference"] = "SDB-103b2f4cd46fcf49"
    checked(
        changed,
        {
            "status": "completed",
            "batch_status": "released",
            "awaiting_approval": False,
            "batch_reference": "SDB-103b2f4cd46fcf49",
            "dispatch_date": "2027-03-08",
            "currency": "USD",
            "dispatch_list": [
                {
                    "line_id": "PL-1",
                    "recipient_id": "R-101",
                    "item_id": "LIT-PRT-1",
                    "kind": "printed_literature",
                    "quantity": 2,
                    "unit_cost": "4.50",
                    "line_cost": "9.00",
                },
                {
                    "line_id": "PL-2",
                    "recipient_id": "R-101",
                    "item_id": "SMP-KIT-1",
                    "kind": "sample",
                    "quantity": 1,
                    "unit_cost": "62.00",
                    "line_cost": "62.00",
                },
                {
                    "line_id": "PL-4",
                    "recipient_id": "R-103",
                    "item_id": "LIT-DIG-1",
                    "kind": "printed_literature",
                    "quantity": 1,
                    "unit_cost": "0.00",
                    "line_cost": "0.00",
                },
                {
                    "line_id": "PL-5",
                    "recipient_id": "R-103",
                    "item_id": "SMP-KIT-1",
                    "kind": "sample",
                    "quantity": 3,
                    "unit_cost": "62.00",
                    "line_cost": "186.00",
                },
            ],
            "excluded_count": 1,
            "excluded_recipient_ids": ["R-102"],
            "sample_cost_total": "248.00",
            "literature_cost_total": "9.00",
            "budget_cap": "3750.00",
            "budget_remaining_after": "82.00",
            "dispatch_instructions": [
                {
                    "line_id": "PL-1",
                    "channel": "shipment",
                    "recipient_id": "R-101",
                    "item_id": "LIT-PRT-1",
                    "quantity": 2,
                },
                {
                    "line_id": "PL-2",
                    "channel": "shipment",
                    "recipient_id": "R-101",
                    "item_id": "SMP-KIT-1",
                    "quantity": 1,
                },
                {
                    "line_id": "PL-4",
                    "channel": "shipment",
                    "recipient_id": "R-103",
                    "item_id": "LIT-DIG-1",
                    "quantity": 1,
                },
                {
                    "line_id": "PL-5",
                    "channel": "shipment",
                    "recipient_id": "R-103",
                    "item_id": "SMP-KIT-1",
                    "quantity": 3,
                },
            ],
            "dispatch_log": [
                {
                    "record_key": "SDB-103b2f4cd46fcf49/PL-1",
                    "line_id": "PL-1",
                    "recipient_id": "R-101",
                    "item_id": "LIT-PRT-1",
                    "quantity": 2,
                    "logged_at": "2027-03-08T09:30:00Z",
                    "approver_ref": "OPR-7",
                },
                {
                    "record_key": "SDB-103b2f4cd46fcf49/PL-2",
                    "line_id": "PL-2",
                    "recipient_id": "R-101",
                    "item_id": "SMP-KIT-1",
                    "quantity": 1,
                    "logged_at": "2027-03-08T09:30:00Z",
                    "approver_ref": "OPR-7",
                },
                {
                    "record_key": "SDB-103b2f4cd46fcf49/PL-4",
                    "line_id": "PL-4",
                    "recipient_id": "R-103",
                    "item_id": "LIT-DIG-1",
                    "quantity": 1,
                    "logged_at": "2027-03-08T09:30:00Z",
                    "approver_ref": "OPR-7",
                },
                {
                    "record_key": "SDB-103b2f4cd46fcf49/PL-5",
                    "line_id": "PL-5",
                    "recipient_id": "R-103",
                    "item_id": "SMP-KIT-1",
                    "quantity": 3,
                    "logged_at": "2027-03-08T09:30:00Z",
                    "approver_ref": "OPR-7",
                },
            ],
            "record_count": 4,
        },
    )


CHANGES = [
    ("date", "2027-03-09", "SDB-38d00b7731bbc03a"),
    ("currency", "EUR", "SDB-d8530fb3d3f096c5"),
    ("line_id", "New", "SDB-2ce9c3c450e596bc"),
    ("recipient_id", "Next", "SDB-bb88f559b92eb90a"),
    ("item_id", "Other", "SDB-0ca9838c342477da"),
    ("quantity", 1, "SDB-f1b43ae17293809e"),
    ("unit_cost", "4.51", "SDB-3a69db981de7da8a"),
    ("kind", "digital_literature", "SDB-88f88a4a52619da5"),
    ("kind", "sample", "SDB-4b4e3a600c4b3150"),
]


def test_batch_reference():
    base = small()
    checked(base, prepared())
    checked(copy.deepcopy(base), prepared())
    for mode in ("plain", "changed"):
        assert json.loads(child_results([base], mode)) == [prepared()]
    for field, value, reference in CHANGES:
        params = small()
        expected = prepared(reference)
        row = expected["dispatch_list"][0]
        if field == "date":
            params["dispatch_date"] = expected["dispatch_date"] = value
        elif field == "currency":
            params["budget"]["currency"] = expected["currency"] = value
        else:
            row[field] = value
            if field in ("kind", "unit_cost"):
                params["items"][0][field] = value
            else:
                params["planned_dispatches"][0][field] = value
            if field == "recipient_id":
                params["recipients"][0][field] = value
            elif field == "item_id":
                params["items"][0][field] = value
            elif field == "quantity":
                row["line_cost"] = expected["literature_cost_total"] = "4.50"
            elif field == "unit_cost":
                row["line_cost"] = expected["literature_cost_total"] = "9.02"
            elif field == "kind" and value == "sample":
                expected.update(
                    literature_cost_total="0.00",
                    sample_cost_total="9.00",
                    budget_remaining_after="3741.00",
                )
        assert checked(params, expected)["batch_reference"] != REFERENCE
    params = prepare()
    expected = load_fixture("expected_prepare_batch_awaiting_decision.json")
    params["planned_dispatches"][2].update(
        line_id="Dropped", quantity=10000, item_id="LIT-PRT-1"
    )
    params["exclusion_rule"]["disqualifying_values"].append("extra")
    checked(params, expected)
    params["budget"].update(
        income_base="400000", planned_share_percent="2", spend_to_date="10"
    )
    expected.update(budget_cap="8000.00", budget_remaining_after="7742.00")
    checked(params, expected)


@pytest.mark.parametrize(
    "attribute,rule,excluded",
    [
        ("  no", "no", True),
        ("no  ", "no", True),
        ("no", "  no", True),
        ("no", "no  ", True),
        ("NO", "no", True),
        ("no", "NO", True),
        (" No ", " nO ", True),
        ("n o", "no", False),
        ("no", "n o", False),
        ("n\u00d6", "n\u00f6", False),
        ("\u00a0no", "no", False),
        ("no\t", "no", None),
    ],
)
def test_exclusion_matching(attribute, rule, excluded):
    params = small()
    params["recipients"][0]["attributes"] = {"contact": attribute, "other": rule}
    params["recipients"].append({"recipient_id": "Unused", "attributes": {}})
    params["exclusion_rule"]["disqualifying_values"] = [rule]
    if excluded is None:
        checked(params, invalid("invalid_value", "recipients[0].attributes"))
    else:
        checked(params, NOTHING if excluded else prepared())


def test_excluded_recipients_follow_first_planned_occurrence():
    params = small()
    for key in ("First", "Second"):
        params["recipients"].append(
            {"recipient_id": key, "attributes": {"contact": "no"}}
        )
    for index, key in enumerate(["Second", "First", "Second"]):
        params["planned_dispatches"].append(
            dict(
                params["planned_dispatches"][0],
                line_id=f"Drop{index}",
                recipient_id=key,
            )
        )
    checked(
        params,
        dict(prepared(), excluded_count=2, excluded_recipient_ids=["Second", "First"]),
    )


def test_budget_edges():
    params = small()
    params["budget"].update(income_base="250000.60", spend_to_date="3750.00")
    checked(params, dict(prepared(), budget_remaining_after="0.00"))
    params["budget"]["spend_to_date"] = "3750.01"
    checked(params, OVER)
    for amount in ("0", "0.00"):
        params["budget"]["income_base"] = amount
        checked(params, error("INVALID_AMOUNT", "out_of_range", "budget.income_base"))
    params = small()
    params["items"][0]["unit_cost"] = "4.500"
    checked(params, error("INVALID_AMOUNT", "invalid_amount", "items[0].unit_cost"))
    checked(
        load_fixture("prepare_spend_equal_to_cap_params.json"),
        load_fixture("expected_prepare_spend_equal_to_cap.json"),
    )
    checked(load_fixture("prepare_with_spend_above_cap_params.json"), OVER)


def test_channels():
    expected = load_fixture("expected_release_on_matching_approval.json")
    result = checked(release(), expected)
    assert [row["channel"] for row in result["dispatch_instructions"]] == [
        "shipment",
        "shipment",
        "send",
        "shipment",
    ]
    assert list(result) == [
        "status",
        "batch_status",
        "awaiting_approval",
        "batch_reference",
        "dispatch_date",
        "currency",
        "dispatch_list",
        "excluded_count",
        "excluded_recipient_ids",
        "sample_cost_total",
        "literature_cost_total",
        "budget_cap",
        "budget_remaining_after",
        "dispatch_instructions",
        "dispatch_log",
        "record_count",
    ]
    for line in result["dispatch_list"]:
        assert list(line) == [
            "line_id",
            "recipient_id",
            "item_id",
            "kind",
            "quantity",
            "unit_cost",
            "line_cost",
        ]
    for instruction in result["dispatch_instructions"]:
        assert list(instruction) == [
            "line_id",
            "channel",
            "recipient_id",
            "item_id",
            "quantity",
        ]
    for entry in result["dispatch_log"]:
        assert list(entry) == [
            "record_key",
            "line_id",
            "recipient_id",
            "item_id",
            "quantity",
            "logged_at",
            "approver_ref",
        ]


@pytest.mark.parametrize(
    "stamp",
    [
        "2027-03-08T24:00:00Z",
        "2027-03-08T23:60:00Z",
        "2027-03-08T23:59:60Z",
        "2027-03-08T23:59:59",
        "2027-03-08t23:59:59Z",
        "2027-03-08T23:59:59z",
        "2027-03-08T23:59:59.1Z",
        "2027-03-08T23:59:59+00:00",
        "2027-02-29T23:59:59Z",
        "2027-03-08T23:59:59Z\n",
        "2028-02-29T23:59:59Z",
        "0001-01-01T00:00:00Z",
    ],
)
def test_time_stamp_grammar(stamp):
    params = dict(release(), release_timestamp=stamp)
    if stamp in ("2028-02-29T23:59:59Z", "0001-01-01T00:00:00Z"):
        expected = load_fixture("expected_release_on_matching_approval.json")
        for row in expected["dispatch_log"]:
            row["logged_at"] = stamp
        checked(params, expected)
    else:
        checked(params, error("INVALID_DATE", "invalid_timestamp", "release_timestamp"))


@pytest.mark.parametrize("source", ["attribute", "rule"])
@pytest.mark.parametrize(
    "text",
    [
        "",
        "  ",
        "a\x00",
        "a\x1f",
        "a\x7f",
        "a\x9f",
        "a\ud800",
        "a\n",
        "a" * 65,
        "a",
        "\U0001f600" * 64,
        "a\x20\x7e\xa0",
        "\u3000",
        "\u00a0",
    ],
)
def test_one_line_text(source, text):
    params = small()
    if source == "attribute":
        params["recipients"][0]["attributes"]["contact"] = text
        path = "recipients[0].attributes"
    else:
        params["exclusion_rule"]["disqualifying_values"] = [text]
        path = "exclusion_rule.disqualifying_values[0]"
    good = text in ("a", "\U0001f600" * 64, "a\x20\x7e\xa0", "\u3000", "\u00a0")
    checked(params, prepared() if good else invalid("invalid_value", path))


LIMITS = [
    ("disqualifying_values", 1, 20, "exclusion_rule.disqualifying_values"),
    ("recipients", 1, 500, "recipients"),
    ("attributes", 0, 20, "recipients[1].attributes"),
    ("items", 1, 200, "items"),
    ("planned_dispatches", 1, 1000, "planned_dispatches"),
    ("quantity", 1, 10000, "planned_dispatches[0].quantity"),
]


def count_case(field, size):
    params = small()
    expected = prepared()
    if field == "disqualifying_values":
        params["exclusion_rule"][field] = ["no"] * size
    elif field == "recipients":
        params[field] = params[field][:size] + [
            {"recipient_id": f"Unused{i}", "attributes": {}} for i in range(1, size)
        ]
    elif field == "attributes":
        params["recipients"].append(
            {
                "recipient_id": "Unused",
                "attributes": {f"key{i}": "yes" for i in range(size)},
            }
        )
    elif field == "items":
        params[field] = params[field][:size] + [
            dict(params[field][0], item_id=f"Other{i}") for i in range(1, size)
        ]
    elif field == "planned_dispatches":
        params[field] = [
            dict(params[field][0], line_id=f"Line{i}") for i in range(size)
        ]
        expected["dispatch_list"] = [
            dict(flyer(), line_id=f"Line{i}") for i in range(size)
        ]
        if size in (1, 1000):
            expected["batch_reference"], expected["literature_cost_total"] = {
                1: ("SDB-477bc7db2cb5b858", "9.00"),
                1000: ("SDB-897d8d332337c0ac", "9000.00"),
            }[size]
    else:
        params["planned_dispatches"][0]["quantity"] = size
        if size in (1, 10000):
            reference, total = {
                1: ("SDB-f1b43ae17293809e", "4.50"),
                10000: ("SDB-4c62ddcad0d0e9b3", "45000.00"),
            }[size]
            expected.update(batch_reference=reference, literature_cost_total=total)
            expected["dispatch_list"][0].update(quantity=size, line_cost=total)
    return params, expected


BOUNDS = [
    (field, size, None if minimum <= size <= maximum else invalid("out_of_range", path))
    for field, minimum, maximum, path in LIMITS
    for size in (minimum - 1, minimum, maximum, maximum + 1)
    if size >= 0
]
for field, path, valid, bad in [
    (
        "line_id",
        "planned_dispatches[0].line_id",
        ["a", "a" * 40],
        ["", "a" * 41, "_A", "a\n", "\uff11"],
    ),
    (
        "attribute",
        "exclusion_rule.attribute",
        ["a", "a" * 40],
        ["", "a" * 41, "A", "0", "a\n", "a-"],
    ),
    ("currency", "budget.currency", ["USD"], ["AA", "USDD", "usd", "AAA\n"]),
    (
        "batch_reference",
        "approval.batch_reference",
        ["SDB-6a010d5cffc53b11"],
        [
            "SDB-" + "1" * 15,
            "SDB-" + "1" * 17,
            "SDB-" + "A" * 16,
            "SDB-" + "1" * 16 + "\n",
        ],
    ),
]:
    BOUNDS.extend((field, item, None) for item in valid)
    BOUNDS.extend((field, item, invalid("invalid_value", path)) for item in bad)
BOUNDS.extend(
    ("unit_cost", item, None) for item in ["0", "1.0", "1.01", "999999999999.99"]
)
BOUNDS.extend(
    ("unit_cost", item, error("INVALID_AMOUNT", "invalid_amount", "items[0].unit_cost"))
    for item in ["", ".5", "1.", "1.001", "1000000000000", "1e2", "01", "1\n", "+1"]
)
BOUNDS.extend(
    ("planned_share_percent", item, None)
    for item in ["0", "1.5", "1.50", "100", "100.00"]
)
BOUNDS.extend(
    (
        "planned_share_percent",
        item,
        error("INVALID_AMOUNT", reason, "budget.planned_share_percent"),
    )
    for item, reason in [
        ("", "invalid_amount"),
        (".5", "invalid_amount"),
        ("1000", "invalid_amount"),
        ("1.", "invalid_amount"),
        ("1.000", "invalid_amount"),
        ("01", "invalid_amount"),
        ("100.01", "out_of_range"),
        ("101", "out_of_range"),
    ]
)


@pytest.mark.parametrize("field,value,failure", BOUNDS)
def test_request_bounds(field, value, failure):
    params = small()
    expected = prepared()
    if field in {entry[0] for entry in LIMITS}:
        params, expected = count_case(field, value)
    elif field == "line_id":
        params["planned_dispatches"][0][field] = value
        expected["dispatch_list"][0][field] = value
        expected["batch_reference"] = (
            "SDB-cc54d4fb3a5b051a" if len(value) == 1 else "SDB-b5d436cab784df64"
        )
    elif field == "attribute":
        params["exclusion_rule"][field] = value
        params["recipients"][0]["attributes"] = {value: "yes"}
    elif field == "currency":
        params["budget"][field] = value
    elif field == "batch_reference":
        params = release()
        params["approval"][field] = value
        expected = load_fixture("expected_release_on_matching_approval.json")
    elif field == "unit_cost":
        params["items"][0][field] = value
        if failure is None:
            reference, total = {
                "0": ("SDB-9e17879cb08c3748", "0.00"),
                "1.0": ("SDB-617b243b8e7e82a2", "2.00"),
                "1.01": ("SDB-3b059df811ed4a16", "2.02"),
                "999999999999.99": ("SDB-2f38bb492849709c", "1999999999999.98"),
            }[value]
            expected["dispatch_list"][0].update(unit_cost=value, line_cost=total)
            expected.update(batch_reference=reference, literature_cost_total=total)
    else:
        params["budget"][field] = value
        if value in ("0", "100", "100.00"):
            cap = "0.00" if value == "0" else "250000.00"
            expected.update(budget_cap=cap, budget_remaining_after=cap)
    checked(params, failure if failure is not None else expected)


def test_detail_no_echo():
    for source, target in EXAMPLES[VALID:]:
        checked(load_fixture(source), load_fixture(target))
    checked([], invalid("parameters_not_object"))
    checked({}, invalid("missing_field", "action"))
    checked({"private_key": "untold"}, invalid("unknown_key"))
    checked(dict(small(), action="private_action"), invalid("unknown_action", "action"))
    checked(dict(small(), action=None), invalid("invalid_type", "action"))
    params = small()
    params["budget"] = {"private_key": "untold"}
    checked(params, invalid("unknown_key", "budget"))
    params = small()
    params["recipients"][0]["attributes"] = {"Private_key": "untold"}
    checked(params, invalid("invalid_value", "recipients[0].attributes"))
    params = small()
    params["items"][0]["kind"] = "secret"
    checked(params, invalid("invalid_value", "items[0].kind"))
    params = release()
    params["approval"]["decision"] = "private"
    checked(params, invalid("invalid_value", "approval.decision"))
    params = small()
    params["budget"]["spend_to_date"] = "-1"
    checked(params, error("INVALID_AMOUNT", "invalid_amount", "budget.spend_to_date"))
    params = prepare()
    params["recipients"].reverse()
    for row in params["recipients"]:
        row["attributes"] = {}
    checked(
        params,
        error(
            "EXCLUSION_ATTRIBUTE_MISSING",
            "attribute_missing",
            "recipients[2].attributes",
        ),
    )
