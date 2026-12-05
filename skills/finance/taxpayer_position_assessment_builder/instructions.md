# Taxpayer Position Assessment Builder

`finance/taxpayer_position_assessment_builder` builds an overview of one
client's records for one period, for a practitioner's review. It places each
record that the practitioner's mapping rules resolve in a category, leaves the
others unclassified unless a caller proposal gives them a category, lists the
records that need a professional decision, lists missing and partial
documents with the cutoff date, and sums the amounts per category and per
currency. It computes no tax, liability, premium or coverage amount, and it
converts no currency.

The bundle meets the registry's standard profile: `execute()` makes no model
call and uses no network, clock, environment or file access, and the same
request always returns the same result. The one action is `assess`.

## When to call it

- The records of one client for one period are collected, and the
  practitioner's mapping rules are at hand.
- Call it again after the client sends a missing document, after a rule is
  added, or with proposals for the records that no rule resolved.

## When not to call it

- To compute tax, a liability, a premium due or a coverage amount: the skill
  computes none of them.
- To decide the tax character of an item: categories come only from the
  caller's rules or, flagged for review, from the caller's proposals.
- To convert currencies: totals are kept apart per currency.

## The request

- `client_reference`: `[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}`, that is 1 to 64
  ASCII characters in all: a letter (A to Z or a to z) or a digit, then up
  to 63 more letters, digits or `_ . : -`. It is echoed in the result.
- `period`: `{"start": "YYYY-MM-DD", "end": "YYYY-MM-DD"}`, start not after
  end. Both ends belong to the period.
- `cutoff_date`: `YYYY-MM-DD`, not before `period.end`. It is the delivery
  date of every listed document gap.
- `expected_documents`: 1 to 200 document type keys
  (`[a-z][a-z0-9_]{0,63}`), each once.
- `records`: 1 to 5,000 objects with `record_id` (unique), `source`
  (`financial` or `payroll`), `document_type`, `description`, `amount` (a
  decimal string matching `(0|[1-9][0-9]{0,14})(\.[0-9]{1,2})?`, such as
  `"2400.00"`: no sign, no leading zero, at most 15 digits before the point
  and two after; never a JSON number), `currency` (three ASCII upper-case
  letters, `[A-Z]{3}`), `record_date` (inside the period) and optionally
  `complete` (default `true`; `false` marks a partial record). The
  description is 1 to 500 characters with no control character (U+0000 to
  U+001F and U+007F to U+009F, the line feed among them) and no unpaired
  surrogate (U+D800 to U+DFFF); U+2028 and U+2029 are accepted as content.
  It is used for matching only and never returned.
- `mapping_rules`: 1 to 500 objects with `rule_id` (unique, `[a-z0-9][a-z0-9_.-]{0,63}`),
  `match`, `category` and optionally `requires_judgment` (default `false`).
- `proposals`: optional, up to 5,000 objects `{"record_id", "category"}`.

The seven categories are `taxable_income`, `deductible_expense`,
`payroll_wages`, `payroll_withholding`, `premium_paid`, `coverage` and
`non_taxable`. The skill alone assigns the eighth, `unclassified`.

## How rules match

A rule matches a record when every key in its `match` holds:

- `source` and `document_type` are compared for equality;
- `description_contains` (1 to 100 printable ASCII characters, not spaces
  only) must occur in the description, with the letters A to Z of both sides
  folded to lower case. No other character is folded.

For each record, the skill collects the matching rules in rule order:

- no matching rule and no proposal: `unclassified`, with reason
  `NO_MATCHING_RULE`;
- matching rules with different categories and no proposal: `unclassified`,
  with reason `CONFLICTING_RULES`;
- matching rules that agree on one category: that category, by rule; when one
  of them sets `requires_judgment`, the record is also listed with reason
  `RULE_REQUIRES_JUDGMENT`;
- no matching rule, or matching rules with different categories, and a
  proposal: the proposed category, with reason `CALLER_PROPOSAL_UNCONFIRMED`.

## Proposals

A proposal suggests a category for a record that no rule resolved: one with
no matching rule, or with matching rules that disagree. Write proposals after
a first call without them, from the records listed with `NO_MATCHING_RULE` or
`CONFLICTING_RULES`.

The skill checks that each proposal names a record of the request, that the
rules did not resolve that record, that the category is one of the seven, and
that no other proposal names the same record. It does not check whether the
proposed category is right. An accepted proposal sets the record's category
with basis `proposal`, and the record stays in `judgment_items` with reason
`CALLER_PROPOSAL_UNCONFIRMED` until the practitioner confirms or changes it.

## Reading the result

- `review_state` is always `pending_review`.
- `classified_items`: one item per record, in record order, with `category`,
  `basis` (`rule`, `proposal` or `none`), the ids of the matching rules in rule
  order, `requires_judgment` and `complete`. The amount is returned as given.
- `missing_documents`: first, for each expected type in order, a `missing`
  entry when no record has that type, or one `incomplete` entry per partial
  record of that type; then one `incomplete` entry per partial record whose
  type is not expected (`expected: false`). Every entry has `deliver_by` equal
  to the cutoff date.
- `judgment_items`: one item per record that needs a decision, with
  `reason_code` and a fixed `reason` text.
- `category_totals`: one object per currency, sorted by currency code, with
  all eight categories as two-decimal strings. Amounts in different
  currencies are never added together.
- `counts`: `records`, `resolved_by_rule`, `proposed`, `unresolved`,
  `judgment_items`, `missing` and `incomplete`.

Present the overview as a draft for the practitioner. Do not describe a
category from a proposal as decided.

## Errors

An invalid request returns `{"status": "error", "error": {"code", "detail"}}`
and no overview. The checks run in a fixed order and the first failing check
decides the code: the request shape and `action` (`INVALID_REQUEST`); the
client reference (`INVALID_REQUEST`); the period (`INVALID_PERIOD` for its
keys, `INVALID_DATE` for its dates, then `INVALID_PERIOD` when it ends before
it starts); the cutoff date (`INVALID_DATE`, `CUTOFF_BEFORE_PERIOD_END`);
`EMPTY_EXPECTED_DOCUMENTS`, then the size caps of the lists
(`INVALID_REQUEST`); the expected types (`INVALID_REQUEST` for each entry,
then `DUPLICATE_EXPECTED_DOCUMENT` over the list); the mapping rules
(`INVALID_RULE` rule by rule, then `DUPLICATE_RULE_ID` over the list); the
records (`INVALID_REQUEST`, `INVALID_AMOUNT`, `INVALID_DATE` and
`RECORD_OUT_OF_PERIOD`, each record through these checks before the next,
then `DUPLICATE_RECORD_ID` over the list); and the proposals
(`INVALID_REQUEST` and `UNKNOWN_RECORD_ID` proposal by proposal, then
`DUPLICATE_PROPOSAL` and then `PROPOSAL_FOR_RESOLVED_RECORD`, each over the
list). `detail` holds a fixed `reason` token, the JSON `path` of the fault
when it has one, and a `limit` for a size cap. It never repeats request text.
Correct the named field and call again; do not retry with guessed values. An
unexpected internal fault returns `INTERNAL_ERROR`.
