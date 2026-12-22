# SPDX-License-Identifier: MIT
"""Check account line activity posting and gap monitor."""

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

SKILL = skill.AccountLineActivityPostingAndGapMonitorSkill()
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
    "fixtures/day_batch_with_one_stale_line_params.json",
    "fixtures/expected_day_batch_with_one_stale_line.json",
    "fixtures/empty_quarter_batch_params.json",
    "fixtures/expected_empty_quarter_batch.json",
    "fixtures/later_known_activity_and_equal_ages_params.json",
    "fixtures/expected_later_known_activity_and_equal_ages.json",
    "fixtures/note_outcome_outside_set_params.json",
    "fixtures/expected_note_outcome_outside_set.json",
    "fixtures/run_date_april_thirty_first_params.json",
    "fixtures/expected_run_date_april_thirty_first.json",
    "fixtures/value_with_three_decimals_params.json",
    "fixtures/expected_value_with_three_decimals.json",
    "fixtures/repeated_quote_id_params.json",
    "fixtures/expected_repeated_quote_id.json",
    "fixtures/quote_for_unlisted_account_params.json",
    "fixtures/expected_quote_for_unlisted_account.json",
    "fixtures/quote_for_line_of_other_account_params.json",
    "fixtures/expected_quote_for_line_of_other_account.json",
    "fixtures/quote_in_other_currency_params.json",
    "fixtures/expected_quote_in_other_currency.json",
    "fixtures/quote_before_period_params.json",
    "fixtures/expected_quote_before_period.json",
    "fixtures/unknown_line_and_currency_mismatch_params.json",
    "fixtures/expected_unknown_line_and_currency_mismatch.json",
}
EXAMPLES = [
    (
        "day_batch_with_one_stale_line_params.json",
        "expected_day_batch_with_one_stale_line.json",
    ),
    ("empty_quarter_batch_params.json", "expected_empty_quarter_batch.json"),
    (
        "later_known_activity_and_equal_ages_params.json",
        "expected_later_known_activity_and_equal_ages.json",
    ),
    ("note_outcome_outside_set_params.json", "expected_note_outcome_outside_set.json"),
    (
        "run_date_april_thirty_first_params.json",
        "expected_run_date_april_thirty_first.json",
    ),
    (
        "value_with_three_decimals_params.json",
        "expected_value_with_three_decimals.json",
    ),
    ("repeated_quote_id_params.json", "expected_repeated_quote_id.json"),
    (
        "quote_for_unlisted_account_params.json",
        "expected_quote_for_unlisted_account.json",
    ),
    (
        "quote_for_line_of_other_account_params.json",
        "expected_quote_for_line_of_other_account.json",
    ),
    ("quote_in_other_currency_params.json", "expected_quote_in_other_currency.json"),
    ("quote_before_period_params.json", "expected_quote_before_period.json"),
    (
        "unknown_line_and_currency_mismatch_params.json",
        "expected_unknown_line_and_currency_mismatch.json",
    ),
]
VALID = 3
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
            "Build the account-line updates, the period's sales totals and the activity gaps from one "
            "day's visit notes, quotations and purchase orders, for the caller to post as one unit."
        ),
    ),
    (
        "",
        (
            "The skill takes a run date, a sales period, a gap window, the known accounts with their "
            "supplier lines, and one day's visit notes, quotations and purchase orders, with optional "
            "opening totals. It checks that every record names a known account and that each line it "
            "names is one of that account's own lines, that each quotation, order and opening total is "
            "in that line's currency, that each note, quotation and order has an activity date inside "
            "the period and not after the run date, and that no last known activity is after the run "
            "date. It returns one update entry per account line with activity in the batch, the sales "
            "total of every account line for the period, the lines with no activity within the gap "
            "window or none recorded, and a summary."
        ),
    ),
    (
        "",
        (
            "The skill is deterministic and makes no model call. It posts nothing: the caller posts the "
            "returned updates and totals as one unit, and nothing when the skill returns an error."
        ),
    ),
    (
        "1. ",
        (
            "Each record stays with its own account line: no value of one line is added to another "
            "line, of the same account or of another."
        ),
    ),
    (
        "2. ",
        (
            "A request with any fault returns an error with no update, no total and no gap entry, so "
            "the caller can post the whole batch or none of it."
        ),
    ),
    (
        "3. ",
        (
            "The note text is checked against its rule and is not read for meaning; each note's outcome "
            "is the value the caller supplies."
        ),
    ),
    (
        "4. ",
        (
            "Quotations are offers: they are reported in the update entries and do not enter a sales "
            "total."
        ),
    ),
    (
        "- `post_activity`: ",
        (
            "check one day's batch against the account list and return the updates, the period's sales "
            "totals, the activity gaps and a summary."
        ),
    ),
    (
        "",
        (
            "Do not call it to post the updates or the totals, to classify a note, to plan or book a "
            "visit, or to decide a follow-up: those steps stay with the caller and the operator."
        ),
    ),
    (
        "- ",
        (
            "Gathers the day's visit notes, quotations and purchase orders into one request, each tied "
            "to an account and its supplier lines."
        ),
    ),
    (
        "- ",
        (
            "Classifies each visit note's outcome as `interest_shown`, `follow_up_requested`, "
            "`no_interest` or `information_only`; the skill checks that the value is one of these "
            "and does not read the note's text for meaning."
        ),
    ),
    (
        "- ",
        (
            "Supplies each line's last known activity date and the period's opening totals, as its "
            "account records service holds them."
        ),
    ),
    (
        "- ",
        (
            "Posts `account_updates` and `sales_totals` as one unit, and nothing when the skill returns "
            "an error."
        ),
    ),
    (
        "- ",
        (
            "Reviews `activity_gaps` and decides any follow-up; the skill plans, books and changes no "
            "visit."
        ),
    ),
    (
        "",
        (
            "The request is one JSON object; an unknown key is refused at every level. Every scalar is "
            "a JSON string, except `gap_window_days`, a JSON integer (a boolean is not an integer). The "
            "forms of a calendar date, a calendar month, a calendar quarter, a value, an identifier and "
            "a currency are matched against the whole string in ASCII, so a trailing line feed fails."
        ),
    ),
    ("- `action`: ", "Required; `post_activity`."),
    (
        "- `run_date`: ",
        "Required; the date of the run, a calendar date supplied by the caller.",
    ),
    (
        "- `period`: ",
        "Required; the sales period the totals belong to, a calendar month or a calendar quarter.",
    ),
    (
        "- `gap_window_days`: ",
        (
            "Required; the gap window in days, a JSON integer from 1 to 365, written without a fraction "
            "or an exponent."
        ),
    ),
    (
        "- `accounts`: ",
        (
            "Required; a list of 1 to 500 objects, each with exactly the keys `account_id` (an "
            "identifier, unique among the accounts) and `lines` (a list of 1 to 20 objects); each line "
            "has `line_id` (an identifier, unique within the account), `currency` (three uppercase "
            "ASCII letters: the currency of every value on the line) and, optionally, "
            "`last_known_activity` (a calendar date: the line's last activity before this batch), and "
            "no other key. Two accounts may each have a line of the same identifier, and they are two "
            "separate lines."
        ),
    ),
    (
        "- `visit_notes`: ",
        (
            "Required; a list of 0 to 1000 objects, each with exactly the keys `note_id` (an "
            "identifier, unique among the notes), `account_id` (an identifier), `line_ids` (a list of 1 "
            "to 20 identifiers, unique within the note: the lines discussed), `activity_date` (a "
            "calendar date), `outcome` (`interest_shown`, `follow_up_requested`, `no_interest` or "
            "`information_only`) and `text` (a note text)."
        ),
    ),
    (
        "- `quotes`: ",
        (
            "Required; a list of 0 to 1000 objects, each with exactly the keys `quote_id` (an "
            "identifier, unique among the quotations), `account_id` and `line_id` (identifiers), "
            "`activity_date` (a calendar date), `value` (a value) and `currency` (three uppercase ASCII "
            "letters)."
        ),
    ),
    (
        "- `orders`: ",
        (
            "Required; a list of 0 to 1000 purchase orders, each with exactly the keys `order_id` (an "
            "identifier, unique among the orders), `account_id` and `line_id` (identifiers), "
            "`activity_date` (a calendar date), `value` (a value) and `currency` (three uppercase ASCII "
            "letters)."
        ),
    ),
    (
        "- `opening_totals`: ",
        (
            "Optional; a list of 0 to 10000 objects, each with exactly the keys `account_id` and "
            "`line_id` (identifiers), `value` (a value: the line's sales total at the start of this "
            "batch) and `currency` (three uppercase ASCII letters); one entry at most per account line."
        ),
    ),
    (
        "- ",
        (
            "A calendar date is written as a four-digit year, a two-digit month and a two-digit day, "
            "joined by hyphens, and must name a real date: April 31 is refused."
        ),
    ),
    (
        "- ",
        (
            "A calendar month is a four-digit year from 0001 to 9999, a hyphen and a two-digit month "
            "from 01 to 12; it runs from its first to its last day."
        ),
    ),
    (
        "- ",
        (
            "A calendar quarter is a four-digit year from 0001 to 9999, a hyphen, the letter `Q` and a "
            "digit from 1 to 4; `Q1` covers January to March, `Q2` April to June, `Q3` July to "
            "September and `Q4` October to December."
        ),
    ),
    (
        "- ",
        (
            "A value is an integer part, `0` or one to twelve digits with no leading zero, optionally "
            "followed by a point and one or two digits."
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
            "A note text is 1 to 4000 code points, not made only of U+0020 spaces and line feeds, "
            "with no control character other than line feed (U+0000 to U+0009, U+000B to U+001F "
            "and U+007F to U+009F are refused) and no unpaired surrogate."
        ),
    ),
    (
        "- ",
        (
            "An account line is an account and one of its lines. The account lines are taken in account "
            "order, then in line order within the account, and each list of account lines in the result "
            "keeps this order unless its field states another."
        ),
    ),
    (
        "- ",
        (
            "A record is a visit note, a quotation, an order or an opening total. A quotation, an order "
            "or an opening total belongs to the account line named by its `account_id` and `line_id`; a "
            "note belongs to the account line of each of its `line_ids`."
        ),
    ),
    (
        "- ",
        (
            "Values are only added, in decimal arithmetic with a private context of fixed settings; "
            "every sum is exact, and no returned value depends on the caller's decimal context."
        ),
    ),
    (
        "- ",
        (
            "Each value is returned with exactly two decimals, with no exponent, no thousands separator "
            "and no sign."
        ),
    ),
    (
        "- ",
        (
            "`account_updates` holds one entry per account line to which at least one note, quotation "
            "or order of the batch belongs."
        ),
    ),
    (
        "- ",
        (
            "Each entry holds `account_id`, `line_id` and `currency` (the account line), "
            "`contact_count` (the number of notes that belong to the line), `quote_count` and "
            "`quoted_value` (the number of quotations on the line and the sum of their values), "
            "`order_count` and `ordered_value` (the number of orders on the line and the sum of their "
            "values), `note_outcomes` (one object with `note_id` and `outcome` per note of the line, in "
            "the order of `visit_notes`), `quote_ids` and `order_ids` (the identifiers of the line's "
            "quotations and orders, in input order) and `last_activity_in_batch` (the latest "
            "`activity_date` among the line's notes, quotations and orders)."
        ),
    ),
    (
        "- ",
        (
            "`sales_totals` holds one entry per account line, for every line of every account, with "
            "`account_id`, `line_id`, `currency`, `opening_total` (the line's opening total, or `0.00` "
            "when `opening_totals` has no entry for it), `period_orders` (the sum of the values of the "
            "batch's orders on the line, or `0.00` when it has none) and `closing_total` "
            "(`opening_total` plus `period_orders`)."
        ),
    ),
    (
        "- ",
        (
            "A line's last activity is the latest of its `last_known_activity`, when supplied, and the "
            "activity dates of the batch's notes, quotations and orders that belong to it; its age is "
            "`run_date` minus its last activity, in whole days."
        ),
    ),
    (
        "- ",
        (
            "A line with no last activity is listed with the reason `no_recorded_activity`. A line "
            "whose age is greater than `gap_window_days` is listed with the reason "
            "`no_activity_within_window`; an age equal to the window is within it."
        ),
    ),
    (
        "- ",
        (
            "`activity_gaps` lists the lines with `no_recorded_activity` first, in account-line order, "
            "then the lines with `no_activity_within_window`, by age from the oldest down, lines of "
            "equal age in account-line order."
        ),
    ),
    (
        "- ",
        (
            "Each gap entry holds `account_id`, `line_id`, `reason`, `last_activity` (the date, or null "
            "with `no_recorded_activity`) and `age_days` (an integer, or null with "
            "`no_recorded_activity`)."
        ),
    ),
    ("", "A completed result holds these fields, in this order:"),
    ("- `status`: ", "`completed`; an error envelope has `error` instead."),
    ("- `run_date`: ", "the run date, written as a calendar date."),
    ("- `period`: ", "the period, as supplied."),
    ("- `period_start`: ", "the first day of the period, written as a calendar date."),
    ("- `period_end`: ", "the last day of the period, written as a calendar date."),
    ("- `account_updates`: ", "the update entries, in account-line order."),
    ("- `sales_totals`: ", "the sales totals, in account-line order."),
    ("- `activity_gaps`: ", "the gap entries, in the order stated under The gap rule."),
    (
        "- `summary`: ",
        (
            "an object with `accounts_updated` (the number of distinct accounts in `account_updates`), "
            "`lines_updated` (the number of entries of `account_updates`), `note_count`, `quote_count` "
            "and `order_count` (the numbers of notes, quotations and orders in the batch) and "
            "`gaps_found` (the number of entries of `activity_gaps`)."
        ),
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
            " no update, no total and no gap entry."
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
            "`quotes[0].line_id`. For an unknown key, `path` names the object that holds it, never the "
            "key itself, and there is no `path` when the key is at the top level."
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
            "`post_activity`; a key is unknown, or a required key is missing; a field or a list entry "
            "has the wrong JSON type; a count or an integer is outside its bounds; an identifier, "
            "currency or period does not match its form; a note text breaks its rule; an `outcome` is "
            "outside its four values."
        ),
    ),
    (
        "2. ",
        (
            "`INVALID_DATE`: `run_date`, a `last_known_activity` or an `activity_date` does not match "
            "its form or names no calendar date."
        ),
    ),
    (
        "3. ",
        (
            "`INVALID_AMOUNT`: the `value` of a quotation, an order or an opening total does not match "
            "its form."
        ),
    ),
    (
        "4. ",
        (
            "`DUPLICATE_IDENTIFIER`: an `account_id` occurs twice among the accounts, then a `line_id` "
            "twice within one account, then a `note_id`, `quote_id` or `order_id` twice in its list, "
            "then a line twice in one note's `line_ids`, then two opening totals for one account line."
        ),
    ),
    ("5. ", "`UNKNOWN_ACCOUNT`: a record names an `account_id` that is not listed."),
    (
        "6. ",
        "`UNKNOWN_SUPPLIER_LINE`: a record names a line that its account does not have.",
    ),
    (
        "7. ",
        (
            "`CURRENCY_MISMATCH`: a quotation, an order or an opening total has a `currency` other than "
            "its line's currency."
        ),
    ),
    (
        "8. ",
        (
            "`ACTIVITY_DATE_OUT_OF_RANGE`: a `last_known_activity` is after `run_date`, the accounts "
            "being checked first; or the `activity_date` of a note, a quotation or an order is before "
            "the period's first day, after its last day, or after `run_date`."
        ),
    ),
    (
        "",
        (
            "Within a check, unless the check states its own order, fields are taken in the order "
            "of the Request section, array entries by index, and the keys of an entry in their "
            "listed order; the records are taken in the order notes, quotations, orders, opening "
            "totals. Within a check, an unknown key of an object is reported before that object's "
            "listed keys are checked."
        ),
    ),
    ("- ", "One day's batch per call; the skill keeps nothing between calls."),
    (
        "- ",
        (
            "The run date, the last known activity dates and the opening totals are taken as supplied: "
            "the skill reads no clock and confirms none of them elsewhere."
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
            "the checks, the account lines, the update entries, the sums, the gap rule and the result, "
            "in Python with the standard library and the registry's skill base class."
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
    ("manifest.yaml", "parameters.action.description", 15, "equal"),
    ("skill.py", "PARAMETERS.action.description", 15, "equal"),
    ("manifest.yaml", "parameters.run_date.description", 16, "equal"),
    ("skill.py", "PARAMETERS.run_date.description", 16, "equal"),
    ("manifest.yaml", "parameters.period.description", 17, "equal"),
    ("skill.py", "PARAMETERS.period.description", 17, "equal"),
    ("manifest.yaml", "parameters.gap_window_days.description", 18, "equal"),
    ("skill.py", "PARAMETERS.gap_window_days.description", 18, "equal"),
    ("manifest.yaml", "parameters.accounts.description", 19, "equal"),
    ("skill.py", "PARAMETERS.accounts.description", 19, "equal"),
    ("manifest.yaml", "parameters.visit_notes.description", 20, "equal"),
    ("skill.py", "PARAMETERS.visit_notes.description", 20, "equal"),
    ("manifest.yaml", "parameters.quotes.description", 21, "equal"),
    ("skill.py", "PARAMETERS.quotes.description", 21, "equal"),
    ("manifest.yaml", "parameters.orders.description", 22, "equal"),
    ("skill.py", "PARAMETERS.orders.description", 22, "equal"),
    ("manifest.yaml", "parameters.opening_totals.description", 23, "equal"),
    ("skill.py", "PARAMETERS.opening_totals.description", 23, "equal"),
    ("manifest.yaml", "outputs.status.description", 42, "sentence"),
    ("manifest.yaml", "outputs.run_date.description", 43, "equal"),
    ("manifest.yaml", "outputs.period.description", 44, "equal"),
    ("manifest.yaml", "outputs.period_start.description", 45, "equal"),
    ("manifest.yaml", "outputs.period_end.description", 46, "equal"),
    ("manifest.yaml", "outputs.account_updates.description", 47, "equal"),
    ("manifest.yaml", "outputs.sales_totals.description", 48, "equal"),
    ("manifest.yaml", "outputs.activity_gaps.description", 49, "equal"),
    ("manifest.yaml", "outputs.summary.description", 50, "equal"),
    ("manifest.yaml", "outputs.status.description", 51, "sentence"),
    ("schemas/request.schema.json", "/description", 71, "equal"),
    ("schemas/output.schema.json", "/description", 71, "equal"),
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
    assert data["name"] == "office/account_line_activity_posting_and_gap_monitor"
    assert data["version"] == "0.1.0"
    assert data["norm_version"] == "norms-1.0.0"
    assert data["category"] == "office"
    assert data["trust_tier"] == "L0"
    assert data["origin"] == "ao_standard"
    assert data["issuer"] == ISSUER
    assert data["serves_dwa"] == {"onet_release": "31.0", "ids": ["4.A.3.b.6.h.15"]}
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
        "run_date": "string",
        "period": "string",
        "gap_window_days": "integer",
        "accounts": "array",
        "visit_notes": "array",
        "quotes": "array",
        "orders": "array",
        "opening_totals": "array",
    }
    assert list(parameters["properties"]) == list(types)
    for name, item in parameters["properties"].items():
        assert set(item) == (
            {"type", "description", "enum"}
            if name == "action"
            else {"type", "description"}
        )
        assert item["type"] == types[name] and item["description"]
    assert parameters["properties"]["action"]["enum"] == ["post_activity"]
    assert skill.PARAMETERS == parameters
    assert (
        SKILL.manifest
        == skill.MANIFEST
        == {"name": data["name"], "version": data["version"], "parameters": parameters}
    )
    output_types = {
        "status": "string",
        "run_date": "string",
        "period": "string",
        "period_start": "string",
        "period_end": "string",
        "account_updates": "array",
        "sales_totals": "array",
        "activity_gaps": "array",
        "summary": "object",
    }
    assert list(data["outputs"]) == list(output_types)
    for key, item in data["outputs"].items():
        assert (
            set(item) == {"type", "description"} and item["type"] == output_types[key]
        )
    fields = [
        {"key": "status", "label": "Status"},
        {"key": "run_date", "label": "Run date"},
        {"key": "period", "label": "Period"},
        {"key": "period_start", "label": "Period start"},
        {"key": "period_end", "label": "Period end"},
    ]
    assert read_json("card.json") == {
        "name": "Account Line Activity Posting and Gap Monitor",
        "issuer": ISSUER,
        "icon": "list",
        "description": data["short_description"],
        "ui_schema": {"type": "card", "fields": fields},
    }
    sample = load_fixture("card_ui_samples.json")
    assert all(field["key"] in sample and field["label"] for field in fields)


def test_day_batch_builds_updates_totals_and_one_gap():
    request = load_fixture("day_batch_with_one_stale_line_params.json")
    expected = load_fixture("expected_day_batch_with_one_stale_line.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_empty_quarter_batch_lists_stale_lines_in_order():
    request = load_fixture("empty_quarter_batch_params.json")
    expected = load_fixture("expected_empty_quarter_batch.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_later_known_activity_wins_and_equal_ages_keep_account_order():
    request = load_fixture("later_known_activity_and_equal_ages_params.json")
    expected = load_fixture("expected_later_known_activity_and_equal_ages.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_outcome_outside_set_is_invalid_request():
    request = load_fixture("note_outcome_outside_set_params.json")
    expected = load_fixture("expected_note_outcome_outside_set.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_run_date_april_thirty_first_is_invalid_date():
    request = load_fixture("run_date_april_thirty_first_params.json")
    expected = load_fixture("expected_run_date_april_thirty_first.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_value_with_three_decimals_is_invalid_amount():
    request = load_fixture("value_with_three_decimals_params.json")
    expected = load_fixture("expected_value_with_three_decimals.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_repeated_quote_id_is_duplicate_identifier():
    request = load_fixture("repeated_quote_id_params.json")
    expected = load_fixture("expected_repeated_quote_id.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_unlisted_account_is_unknown_account():
    request = load_fixture("quote_for_unlisted_account_params.json")
    expected = load_fixture("expected_quote_for_unlisted_account.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_line_of_other_account_is_unknown_supplier_line():
    request = load_fixture("quote_for_line_of_other_account_params.json")
    expected = load_fixture("expected_quote_for_line_of_other_account.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_value_in_other_currency_is_currency_mismatch():
    request = load_fixture("quote_in_other_currency_params.json")
    expected = load_fixture("expected_quote_in_other_currency.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_activity_before_period_is_out_of_range():
    request = load_fixture("quote_before_period_params.json")
    expected = load_fixture("expected_quote_before_period.json")
    before = copy.deepcopy(request)
    assert SKILL.execute(request) == expected
    assert request == before


def test_unknown_line_and_currency_mismatch_give_earlier_code():
    request = load_fixture("unknown_line_and_currency_mismatch_params.json")
    expected = load_fixture("expected_unknown_line_and_currency_mismatch.json")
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
        load_fixture("day_batch_with_one_stale_line_params.json"),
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
        load_fixture("day_batch_with_one_stale_line_params.json"),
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

from skills.office.account_line_activity_posting_and_gap_monitor.skill import (
    AccountLineActivityPostingAndGapMonitorSkill,
)
skill = AccountLineActivityPostingAndGapMonitorSkill()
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


DATE_NAMES = ["date", "timedelta"]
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


def day():
    return load_fixture("day_batch_with_one_stale_line_params.json")


def empty():
    return {
        "action": "post_activity",
        "run_date": "2027-04-30",
        "period": "2027-04",
        "gap_window_days": 14,
        "accounts": [
            {"account_id": "Store", "lines": [{"line_id": "Metal", "currency": "EUR"}]}
        ],
        "visit_notes": [],
        "quotes": [],
        "orders": [],
    }


def sale(kind, index=0):
    item = {
        "account_id": "Store",
        "line_id": "Metal",
        "currency": "EUR",
        "value": "1.25",
    }
    if kind != "opening_totals":
        item[kind[:-1] + "_id"] = f"Record{index}"
        item["activity_date"] = "2027-04-30"
    return item


def note(index=0):
    return {
        "note_id": f"Visit{index}",
        "account_id": "Store",
        "line_ids": ["Metal"],
        "activity_date": "2027-04-30",
        "outcome": "information_only",
        "text": "Meeting",
    }


def activity():
    params = empty()
    params["visit_notes"] = [note()]
    for kind in ("quotes", "orders", "opening_totals"):
        params[kind] = [sale(kind)]
    return params


def fault(params, kind):
    if kind == "shape":
        params["gap_window_days"] = False
        return invalid("invalid_type", "gap_window_days")
    if kind == "date":
        params["run_date"] = "2027-04-31"
        return error("INVALID_DATE", "invalid_date", "run_date")
    if kind == "amount":
        params["quotes"][0]["value"] = "4.000"
        return error("INVALID_AMOUNT", "invalid_amount", "quotes[0].value")
    if kind == "duplicates":
        params["orders"].append(sale("orders"))
        return error("DUPLICATE_IDENTIFIER", "duplicate_id", "orders[1].order_id")
    if kind == "after":
        params["accounts"][0]["lines"][0]["last_known_activity"] = "2027-05-01"
        return error(
            "ACTIVITY_DATE_OUT_OF_RANGE",
            "after_run_date",
            "accounts[0].lines[0].last_known_activity",
        )
    if kind.startswith("double_"):
        group = kind[7:]
        paths = {
            "accounts": "accounts[1].account_id",
            "lines": "accounts[0].lines[1].line_id",
            "visit_notes": "visit_notes[1].note_id",
            "quotes": "quotes[1].quote_id",
            "orders": "orders[1].order_id",
            "line_ids": "visit_notes[0].line_ids[1]",
            "opening_totals": "opening_totals[1].line_id",
        }
        if group == "lines":
            items = params["accounts"][0]["lines"]
        elif group == "line_ids":
            items = params["visit_notes"][0]["line_ids"]
        else:
            items = params[group]
        items.append(copy.deepcopy(items[0]))
        return error("DUPLICATE_IDENTIFIER", "duplicate_id", paths[group])
    problem, group = kind.split(":")
    row = params[group][0]
    path = group + "[0]."
    if problem == "account":
        row["account_id"] = "Missing"
        return error("UNKNOWN_ACCOUNT", "unknown_account", path + "account_id")
    if problem == "line":
        if group == "visit_notes":
            row["line_ids"].append("Missing")
            return error("UNKNOWN_SUPPLIER_LINE", "unknown_line", path + "line_ids[1]")
        row["line_id"] = "Missing"
        return error("UNKNOWN_SUPPLIER_LINE", "unknown_line", path + "line_id")
    if problem == "currency":
        row["currency"] = "USD"
        return error("CURRENCY_MISMATCH", "currency_mismatch", path + "currency")
    assert problem == "range"
    row["activity_date"] = "2027-03-30"
    return error("ACTIVITY_DATE_OUT_OF_RANGE", "before_period", path + "activity_date")


def adjacent(stages):
    return list(zip(stages[:-1], stages[1:], strict=True))


RECORDS = ["visit_notes", "quotes", "orders", "opening_totals"]
ORDER = adjacent(
    [
        "shape",
        "date",
        "amount",
        "duplicates",
        "account:orders",
        "line:visit_notes",
        "currency:quotes",
        "range:visit_notes",
    ]
)
ORDER += adjacent(
    [
        "double_" + k
        for k in [
            "accounts",
            "lines",
            "visit_notes",
            "quotes",
            "orders",
            "line_ids",
            "opening_totals",
        ]
    ]
)
ORDER += adjacent(["account:" + k for k in RECORDS])
ORDER += adjacent(["line:" + k for k in RECORDS])
ORDER += adjacent(["currency:" + k for k in RECORDS[1:]])
ORDER += adjacent(["after"] + ["range:" + k for k in RECORDS[:3]])


@pytest.mark.parametrize("earlier,later", ORDER)
def test_check_order(earlier, later):
    control = activity()
    later_result = fault(control, later)
    both = copy.deepcopy(control)
    earlier_result = fault(both, earlier)
    checked(both, earlier_result)
    checked(control, later_result)


def test_line_partitions():
    params = day()
    expected = load_fixture("expected_day_batch_with_one_stale_line.json")
    params["orders"] += [
        dict(
            params["orders"][1],
            order_id="OR-3",
            value="12.30",
            activity_date="2027-04-30",
        ),
        dict(
            params["orders"][0],
            order_id="OR-4",
            value="0.01",
            activity_date="2027-04-19",
        ),
    ]
    params["quotes"].append(dict(params["quotes"][0], quote_id="QT-2", value="0.10"))
    params["visit_notes"].append(
        dict(params["visit_notes"][0], note_id="N-3", outcome="follow_up_requested")
    )
    north, west, other = expected["account_updates"]
    for row in (north, west):
        row["contact_count"] = 2
        row["note_outcomes"].append(
            {"note_id": "N-3", "outcome": "follow_up_requested"}
        )
    north.update(quote_count=2, quote_ids=["QT-1", "QT-2"], quoted_value="1200.10")
    west.update(order_count=2, order_ids=["OR-1", "OR-4"], ordered_value="860.51")
    other.update(
        order_count=2,
        order_ids=["OR-2", "OR-3"],
        ordered_value="442.30",
        last_activity_in_batch="2027-04-30",
    )
    expected["sales_totals"][1].update(period_orders="860.51", closing_total="3000.51")
    expected["sales_totals"][2].update(period_orders="442.30", closing_total="1422.30")
    expected["summary"].update(note_count=3, quote_count=2, order_count=4)
    result = checked(params, expected)
    assert list(result) == [
        "status",
        "run_date",
        "period",
        "period_start",
        "period_end",
        "account_updates",
        "sales_totals",
        "activity_gaps",
        "summary",
    ]
    for update in result["account_updates"]:
        assert list(update) == [
            "account_id",
            "line_id",
            "currency",
            "contact_count",
            "quote_count",
            "quoted_value",
            "order_count",
            "ordered_value",
            "note_outcomes",
            "quote_ids",
            "order_ids",
            "last_activity_in_batch",
        ]
        for outcome in update["note_outcomes"]:
            assert list(outcome) == ["note_id", "outcome"]
    for total in result["sales_totals"]:
        assert list(total) == [
            "account_id",
            "line_id",
            "currency",
            "opening_total",
            "period_orders",
            "closing_total",
        ]
    for gap_entry in result["activity_gaps"]:
        assert list(gap_entry) == [
            "account_id",
            "line_id",
            "reason",
            "last_activity",
            "age_days",
        ]
    assert list(result["summary"]) == [
        "accounts_updated",
        "lines_updated",
        "note_count",
        "quote_count",
        "order_count",
        "gaps_found",
    ]


def gap(account, line, last=None, age=None):
    return {
        "account_id": account,
        "line_id": line,
        "last_activity": last,
        "age_days": age,
        "reason": (
            "no_recorded_activity" if last is None else "no_activity_within_window"
        ),
    }


def zero(account, line):
    return {
        "account_id": account,
        "line_id": line,
        "currency": "EUR",
        "opening_total": "0.00",
        "period_orders": "0.00",
        "closing_total": "0.00",
    }


def blank(params):
    pairs = [
        (a["account_id"], line["line_id"])
        for a in params["accounts"]
        for line in a["lines"]
    ]
    return {
        "status": "completed",
        "run_date": params["run_date"],
        "period": params["period"],
        "period_start": "2027-04-01",
        "period_end": "2027-04-30",
        "account_updates": [],
        "sales_totals": [zero(a, line) for a, line in pairs],
        "activity_gaps": [gap(a, line) for a, line in pairs],
        "summary": {
            "accounts_updated": 0,
            "lines_updated": 0,
            "note_count": 0,
            "quote_count": 0,
            "order_count": 0,
            "gaps_found": len(pairs),
        },
    }


def change(line="Metal", latest="2027-04-30"):
    return {
        "account_id": "Store",
        "line_id": line,
        "currency": "EUR",
        "contact_count": 0,
        "quote_count": 0,
        "quoted_value": "0.00",
        "order_count": 0,
        "ordered_value": "0.00",
        "note_outcomes": [],
        "quote_ids": [],
        "order_ids": [],
        "last_activity_in_batch": latest,
    }


def single_update(params):
    result = blank(params)
    result["activity_gaps"] = []
    result["account_updates"] = [change()]
    result["summary"].update(accounts_updated=1, lines_updated=1, gaps_found=0)
    return result


PERIODS = [
    ("0001-01", "0001-01-01", "0001-01-31"),
    ("2027-02", "2027-02-01", "2027-02-28"),
    ("2028-02", "2028-02-01", "2028-02-29"),
    ("2027-04", "2027-04-01", "2027-04-30"),
    ("2027-05", "2027-05-01", "2027-05-31"),
    ("2027-12", "2027-12-01", "2027-12-31"),
    ("2027-Q1", "2027-01-01", "2027-03-31"),
    ("2027-Q2", "2027-04-01", "2027-06-30"),
    ("2027-Q3", "2027-07-01", "2027-09-30"),
    ("2027-Q4", "2027-10-01", "2027-12-31"),
    ("9999-12", "9999-12-01", "9999-12-31"),
    ("9999-Q4", "9999-10-01", "9999-12-31"),
]


@pytest.mark.parametrize("period,start,end", PERIODS)
def test_period_bounds(period, start, end):
    params = dict(
        empty(),
        period=period,
        run_date=end,
        quotes=[
            dict(sale("quotes"), activity_date=start),
            dict(sale("quotes", 1), activity_date=end),
        ],
    )
    expected = single_update(params)
    expected.update(period_start=start, period_end=end)
    expected["account_updates"][0].update(
        quote_ids=["Record0", "Record1"],
        quote_count=2,
        quoted_value="2.50",
        last_activity_in_batch=end,
    )
    expected["summary"]["quote_count"] = 2
    checked(params, expected)


@pytest.mark.parametrize(
    "period",
    [
        "0000-01",
        "0000-Q1",
        "2027-00",
        "2027-13",
        "2027-Q5",
        "2027-Q0",
        "2027-1",
        "2027-q1",
        "2027-01\n",
        "2027-\uff10\uff11",
    ],
)
def test_period_form(period):
    checked(dict(empty(), period=period), invalid("invalid_value", "period"))


@pytest.mark.parametrize(
    "record,when,run,reason",
    [
        ("quotes", "2027-03-31", "2027-04-30", "before_period"),
        ("orders", "2027-05-01", "2027-05-01", "after_period"),
        ("orders", "2027-05-01", "2027-04-30", "after_period"),
        ("visit_notes", "2027-04-30", "2027-04-29", "after_run_date"),
    ],
)
def test_record_dates(record, when, run, reason):
    params = activity()
    params["run_date"] = run
    params[record][0]["activity_date"] = when
    checked(
        params,
        error("ACTIVITY_DATE_OUT_OF_RANGE", reason, record + "[0].activity_date"),
    )


def test_gap_rule():
    params = empty()
    params["accounts"][0]["lines"] = [
        {
            "line_id": name,
            "currency": "EUR",
            **({"last_known_activity": last} if last else {}),
        }
        for name, last in [
            ("Metal", "2027-04-02"),
            ("Wood", "2027-04-16"),
            ("Paper", "2027-04-15"),
            ("Gold", None),
            ("Clay", "2027-04-11"),
            ("Food", None),
            ("Tin", "2027-04-15"),
        ]
    ]
    params["quotes"] = [
        sale("quotes"),
        dict(sale("quotes", 1), line_id="Tin", activity_date="2027-04-01"),
    ]
    expected = blank(params)
    expected["account_updates"] = [change(), change("Tin", "2027-04-01")]
    for i, entry in enumerate(expected["account_updates"]):
        entry.update(quote_count=1, quoted_value="1.25", quote_ids=[f"Record{i}"])
    expected["activity_gaps"] = [
        gap("Store", "Gold"),
        gap("Store", "Food"),
        gap("Store", "Clay", "2027-04-11", 19),
        gap("Store", "Paper", "2027-04-15", 15),
        gap("Store", "Tin", "2027-04-15", 15),
    ]
    expected["summary"].update(
        lines_updated=2, accounts_updated=1, quote_count=2, gaps_found=5
    )
    checked(params, expected)
    current = empty()
    current["visit_notes"] = [note()]
    expected = single_update(current)
    expected["account_updates"][0].update(
        contact_count=1,
        note_outcomes=[{"note_id": "Visit0", "outcome": "information_only"}],
    )
    expected["summary"]["note_count"] = 1
    checked(current, expected)


def inventory(count):
    params = empty()
    pairs = [(f"Shop{i}", f"Line{j}") for i in range(500) for j in range(20)]
    params["accounts"] = [
        {
            "account_id": f"Shop{i}",
            "lines": [{"line_id": f"Line{j}", "currency": "EUR"} for j in range(20)],
        }
        for i in range(500)
    ]
    params["opening_totals"] = [
        dict(
            sale("opening_totals"), account_id=a, line_id=line, value="999999999999.99"
        )
        for a, line in pairs[:count]
    ]
    if count > 10000:
        params["opening_totals"].append(sale("opening_totals"))
    return params


def test_totals():
    params = empty()
    params["quotes"] = [dict(sale("quotes"), value="999999999999.99")]
    expected = single_update(params)
    expected["account_updates"][0].update(
        quote_count=1, quoted_value="999999999999.99", quote_ids=["Record0"]
    )
    expected["summary"]["quote_count"] = 1
    checked(params, expected)
    params["opening_totals"] = [dict(sale("opening_totals"), value="1500")]
    expected["sales_totals"][0].update(opening_total="1500.00", closing_total="1500.00")
    checked(params, expected)
    params = inventory(10000)
    params["orders"] = [
        dict(
            sale("orders", i),
            account_id="Shop0",
            line_id="Line0",
            value="999999999999.99",
        )
        for i in range(1000)
    ]
    expected = blank(params)
    for total in expected["sales_totals"]:
        total.update(opening_total="999999999999.99", closing_total="999999999999.99")
    expected["sales_totals"][0].update(
        period_orders="999999999999990.00", closing_total="1000999999999989.99"
    )
    entry = change("Line0")
    entry.update(
        account_id="Shop0",
        order_count=1000,
        ordered_value="999999999999990.00",
        order_ids=[f"Record{i}" for i in range(1000)],
    )
    expected["account_updates"] = [entry]
    expected["activity_gaps"] = expected["activity_gaps"][1:]
    expected["summary"].update(
        lines_updated=1, accounts_updated=1, order_count=1000, gaps_found=9999
    )
    checked(params, expected)
    checked(inventory(10001), invalid("out_of_range", "opening_totals"))


@pytest.mark.parametrize(
    "text",
    [
        "",
        " \n ",
        "\ud800",
        "x" * 4001,
        "x\x00",
        "x\t",
        "x\v",
        "x\x1f",
        "x\x7f",
        "x\x9f",
        "x",
        "\nFirst\nSecond\n",
        "x\x20\x7e\xa0",
        "\U0001f600" * 4000,
        "\u3000",
        "\u00a0",
    ],
)
def test_note_text_not_read(text):
    params = day()
    expected = load_fixture("expected_day_batch_with_one_stale_line.json")
    first = checked(params, expected)
    params["visit_notes"][0]["text"] = text
    if text in (
        "x",
        "\nFirst\nSecond\n",
        "x\x20\x7e\xa0",
        "\U0001f600" * 4000,
        "\u3000",
        "\u00a0",
    ):
        assert checked(params, expected) == first
        assert text not in json.dumps(first, ensure_ascii=False).split('"')
    else:
        checked(params, invalid("invalid_value", "visit_notes[0].text"))


COUNT_BOUNDS = [
    ("gap_window_days", 1, 365),
    ("accounts", 1, 500),
    ("accounts[0].lines", 1, 20),
    ("visit_notes", 0, 1000),
    ("visit_notes[0].line_ids", 1, 20),
    ("quotes", 0, 1000),
    ("orders", 0, 1000),
    ("opening_totals", 0, 10000),
]


def count_case(field, size):
    params = empty()
    if field == "accounts":
        params["accounts"] = [
            dict(params["accounts"][0], account_id=f"Store{i}") for i in range(size)
        ]
    elif field == "accounts[0].lines" or field == "visit_notes[0].line_ids":
        ids = [f"Metal{i}" for i in range(size)]
        if field == "accounts[0].lines":
            params["accounts"][0]["lines"] = [
                {"line_id": k, "currency": "EUR"} for k in ids
            ]
        else:
            params["visit_notes"] = [dict(note(), line_ids=ids)]
            if 1 <= size <= 20:
                params["accounts"][0]["lines"] = [
                    {"line_id": k, "currency": "EUR"} for k in ids
                ]
    elif field == "opening_totals":
        if size:
            return inventory(size)
        params[field] = []
    elif field == "gap_window_days":
        params[field] = size
    elif field == "visit_notes":
        params[field] = [note(i) for i in range(size)]
    else:
        params[field] = [sale(field, i) for i in range(size)]
    return params


def expected_count(params, field, size):
    result = blank(params)
    if field == "opening_totals":
        if size:
            for total in result["sales_totals"]:
                total.update(
                    opening_total="999999999999.99", closing_total="999999999999.99"
                )
        return result
    if not size or field in ("accounts", "accounts[0].lines", "gap_window_days"):
        return result
    if field in ("visit_notes", "visit_notes[0].line_ids"):
        entries = [change(line["line_id"]) for line in params["accounts"][0]["lines"]]
        count = len(params["visit_notes"])
        for entry in entries:
            entry.update(
                contact_count=count,
                note_outcomes=[
                    {"note_id": f"Visit{i}", "outcome": "information_only"}
                    for i in range(count)
                ],
            )
        result["summary"]["note_count"] = count
    else:
        entries = [change()]
        ids = [f"Record{i}" for i in range(size)]
        if field == "quotes":
            entries[0].update(quote_count=1000, quoted_value="1250.00", quote_ids=ids)
            result["summary"]["quote_count"] = 1000
        else:
            entries[0].update(order_count=1000, ordered_value="1250.00", order_ids=ids)
            result["sales_totals"][0].update(
                period_orders="1250.00", closing_total="1250.00"
            )
            result["summary"]["order_count"] = 1000
    result["account_updates"] = entries
    result["activity_gaps"] = []
    result["summary"].update(
        accounts_updated=1, lines_updated=len(entries), gaps_found=0
    )
    return result


BOUNDS = [
    (field, size, low <= size <= high)
    for field, low, high in COUNT_BOUNDS
    for size in (low - 1, low, high, high + 1)
    if size >= 0
]
BOUNDS += [
    ("identifier", value, good)
    for value, good in [
        ("", False),
        ("a", True),
        ("1" + "x" * 39, True),
        ("x" * 41, False),
        ("a\n", False),
        ("-x", False),
        ("\uff12", False),
    ]
]
BOUNDS += [
    ("currency", value, good)
    for value, good in [
        ("US", False),
        ("USD", True),
        ("USDX", False),
        ("usd", False),
        ("USD\n", False),
    ]
]
BOUNDS += [
    ("value", value, good)
    for value, good in [
        ("", False),
        (".25", False),
        ("0", True),
        ("1.0", True),
        ("1.", False),
        ("1.01", True),
        ("1.010", False),
        ("999999999999.99", True),
        ("1000000000000", False),
        ("00", False),
        ("2\n", False),
        ("1e2", False),
        ("+1", False),
        ("-1", False),
        ("\uff11", False),
    ]
]


@pytest.mark.parametrize("field,value,valid", BOUNDS)
def test_request_bounds(field, value, valid):
    params = empty()
    if field == "identifier":
        params["accounts"][0]["account_id"] = value
        expected = (
            blank(params)
            if valid
            else invalid("invalid_value", "accounts[0].account_id")
        )
    elif field == "currency":
        params["accounts"][0]["lines"][0]["currency"] = value
        expected = blank(params)
        if valid:
            expected["sales_totals"][0]["currency"] = "USD"
        else:
            expected = invalid("invalid_value", "accounts[0].lines[0].currency")
    elif field == "value":
        params["opening_totals"] = [dict(sale("opening_totals"), value=value)]
        if valid:
            amount = {
                "0": "0.00",
                "1.0": "1.00",
                "1.01": "1.01",
                "999999999999.99": "999999999999.99",
            }[value]
            expected = blank(params)
            expected["sales_totals"][0].update(
                opening_total=amount, closing_total=amount
            )
        else:
            expected = error(
                "INVALID_AMOUNT", "invalid_amount", "opening_totals[0].value"
            )
    else:
        params = count_case(field, value)
        expected = (
            expected_count(params, field, value)
            if valid
            else invalid("out_of_range", field)
        )
    checked(params, expected)


def test_detail_no_echo():
    for source, target in EXAMPLES[VALID:]:
        checked(load_fixture(source), load_fixture(target))
    checked(None, invalid("parameters_not_object"))
    checked({}, invalid("missing_field", "action"))
    checked({"private_key": "private_text"}, invalid("unknown_key"))
    checked(dict(day(), action="private_text"), invalid("unknown_action", "action"))
    checked(dict(day(), action=False), invalid("invalid_type", "action"))
    params = day()
    params["accounts"][0]["lines"][0] = {"private_key": "private_text"}
    checked(params, invalid("unknown_key", "accounts[0].lines[0]"))
    params = day()
    params["visit_notes"][0]["line_ids"][1] = None
    checked(params, invalid("invalid_type", "visit_notes[0].line_ids[1]"))
    params = day()
    params["orders"][1]["value"] = 42
    checked(params, invalid("invalid_type", "orders[1].value"))
    params = day()
    params["accounts"][0]["lines"][0]["last_known_activity"] = "2027-02-29"
    checked(
        params,
        error(
            "INVALID_DATE", "invalid_date", "accounts[0].lines[0].last_known_activity"
        ),
    )
    for field in ("visit_notes", "quotes", "orders"):
        params = day()
        params[field][0]["activity_date"] = "2027-04-29\n"
        checked(
            params, error("INVALID_DATE", "invalid_date", field + "[0].activity_date")
        )
