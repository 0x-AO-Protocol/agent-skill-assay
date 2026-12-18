# Confirmed terms quote builder

Builds a sales quote from an opportunity's cost lines and the vendor's written confirmation of prices, dates and terms, with its status, a correction notice and an account log entry.

The skill is deterministic and makes no model call; the repository's determinism guards are pre-merge checks.

The skill's `execute()` makes no model call: the model belongs to the caller's agent, which calls the skill as a tool and passes its arguments to `execute()`.

## What it does

From an opportunity's cost lines, the vendor's written confirmation of prices, dates and terms, the floor values, the operator's recorded decision and, when there is one, the earlier quote for the same opportunity, the skill pairs every cost line with its confirmed line, prices each line at its confirmed unit price, totals the prices and the costs, computes the margin, the margin percentage, the commission amount and the end of the validity window, derives the quote's status and blocking reasons from the recorded decision and the two floors, compares the quote with the earlier quote, and returns the quote, a correction notice and an account log entry dated to the issue date.

The skill never waits and never pauses: the operator's decision is an input. A quote is `released` only when that input records an approval.

Every unit price, fulfillment date, credit term and condition in the quote is taken from the confirmation, never from the earlier quote.

## Action

The only action is `build_quote`: validate the request, price the confirmed lines, compute totals, margin, commission and validity, derive the status from the recorded decision and the floors, compare with the earlier quote, and return the quote, the notice and the log entry.

## When not to call it

- To obtain the vendor's confirmation or the cost lines: the caller passes them as structured data.
- To record the operator's decision: the caller records it before the call, and the skill only reads it.
- To send a released quote or a correction notice to the customer, or to present the quote as a document: those steps belong to the caller.
- To write the account log entry to the account record, or to compute or negotiate the underlying costs: those steps belong to the caller.

## The request

The request is a JSON object. Unknown keys are rejected at every level. An integer is a JSON integer written without a fraction or an exponent, and a boolean is not an integer. Booleans are JSON booleans, and every other scalar is a JSON string. Patterns are full-string matches over ASCII; a trailing line feed fails.

The thirteen top-level fields; only `prior_quote` is optional:

- `action`: The action to run; the only value is build_quote.
- `opportunity_ref`: The reference of the opportunity; the quote reference is built from it.
- `account_ref`: The reference of the customer account the quote is logged against.
- `currency`: The currency of every amount of the cost sheet, the confirmation and the quote; the earlier quote carries its own.
- `price_list_version`: The version label of the price list the cost lines come from, returned on the quote.
- `issue_date`: The issue date of the quote, as YYYY-MM-DD; the validity window starts on it.
- `validity_days`: The length of the validity window in calendar days, a JSON integer from 1 to 365.
- `commission_percent`: The commission percentage applied to the quote total, at most 100.
- `floor_thresholds`: The two floors, minimum_margin_percent and minimum_commission_percent.
- `cost_sheet`: The cost sheet, an object whose lines (1 to 200) give line_id, sku, description, quantity and unit_cost; the quote keeps their order.
- `vendor_confirmation`: The vendor's written confirmation: confirmation_ref, written, valid_until, lines of line_id, unit_price and fulfillment_date, credit_terms and conditions.
- `operator_approval`: The operator's recorded decision: decision (approved, rejected or pending), approver_ref and floor_override.
- `prior_quote`: Optional: the earlier quote for the same opportunity, with revision, accepted, currency, price_list_version, lines, credit_terms and conditions.

Grammars:

- Reference (`opportunity_ref`, `account_ref`, `confirmation_ref`, `approver_ref`): `^[A-Z0-9][A-Z0-9-]{2,31}$`.
- Identifier (`line_id`, `sku`): `^[A-Za-z0-9][A-Za-z0-9._-]{0,39}$`.
- Version label: `^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$`. Currency: `^[A-Z]{3}$`.
- Date: `^[0-9]{4}-[0-9]{2}-[0-9]{2}$`, and the year, month and day must name a calendar date (year 1 to 9999).
- Quantity: `^(0|[1-9][0-9]{0,6})(\.[0-9]{1,3})?$`, above zero.
- Unit amount (`unit_cost`, `unit_price`): `^(0|[1-9][0-9]{0,11})(\.[0-9]{1,4})?$`.
- Percent (`commission_percent`, `minimum_commission_percent`, `deposit_percent`): `^(0|[1-9][0-9]{0,2})(\.[0-9]{1,4})?$`, at most 100.
- Floor percent (`minimum_margin_percent`): `^(0|[1-9][0-9]{0,2})(\.[0-9]{1,2})?$`, at most 100.
- One-line text (`description`, each condition): a string of the stated length in code points, not made of spaces only, with no control character (U+0000 to U+001F and U+007F to U+009F) and no unpaired surrogate. It is never interpreted; each cost line's description and each condition of the confirmation is copied verbatim into the quote.

Every field, in the order the checks take them:

| Field | Type | Required | Rules |
| :-- | :-- | :-- | :-- |
| `action` | string | yes | `build_quote` |
| `opportunity_ref` | string | yes | reference grammar |
| `account_ref` | string | yes | reference grammar |
| `currency` | string | yes | currency grammar; every amount of the cost sheet, the confirmation and the quote is in it |
| `price_list_version` | string | yes | version label grammar |
| `issue_date` | string | yes | date grammar |
| `validity_days` | integer | yes | 1 to 365 |
| `commission_percent` | string | yes | percent grammar |
| `floor_thresholds` | object | yes | `minimum_margin_percent` (floor percent grammar) and `minimum_commission_percent` (percent grammar), both required |
| `cost_sheet` | object | yes | exactly the key `lines` |
| `cost_sheet.lines` | array | yes | 1 to 200 objects; the quote keeps this order |
| `cost_sheet.lines[].line_id` | string | yes | identifier grammar; unique within the cost sheet |
| `cost_sheet.lines[].sku` | string | yes | identifier grammar |
| `cost_sheet.lines[].description` | string | yes | one-line text, 1 to 200 code points |
| `cost_sheet.lines[].quantity` | string | yes | quantity grammar |
| `cost_sheet.lines[].unit_cost` | string | yes | unit amount grammar |
| `vendor_confirmation` | object | yes | the keys below |
| `vendor_confirmation.confirmation_ref` | string | yes | reference grammar |
| `vendor_confirmation.written` | boolean | yes | must be true |
| `vendor_confirmation.valid_until` | string | yes | date grammar; the last day the confirmed terms hold |
| `vendor_confirmation.lines` | array | yes | 1 to 200 objects |
| `vendor_confirmation.lines[].line_id` | string | yes | identifier grammar; unique within the confirmation |
| `vendor_confirmation.lines[].unit_price` | string | yes | unit amount grammar |
| `vendor_confirmation.lines[].fulfillment_date` | string | yes | date grammar |
| `vendor_confirmation.credit_terms` | object | yes | `payment_due_days` (integer, 0 to 365) and `deposit_percent` (percent grammar), both required |
| `vendor_confirmation.conditions` | array | yes | 0 to 20 strings, each one-line text of 1 to 300 code points |
| `operator_approval` | object | yes | the keys below |
| `operator_approval.decision` | string | yes | `approved`, `rejected` or `pending` |
| `operator_approval.approver_ref` | string | with `approved` or `rejected` | reference grammar; must be absent with `pending` |
| `operator_approval.floor_override` | boolean | yes | may be true only with `approved` |
| `prior_quote` | object | no | the earlier quote for the same opportunity; the keys below |
| `prior_quote.revision` | integer | yes | 1 to 998 |
| `prior_quote.accepted` | boolean | yes | must be false |
| `prior_quote.currency` | string | yes | currency grammar |
| `prior_quote.price_list_version` | string | yes | version label grammar |
| `prior_quote.lines` | array | yes | 1 to 200 objects: `line_id` (identifier grammar, unique), `quantity` (quantity grammar), `unit_price` (unit amount grammar), `fulfillment_date` (date grammar), all required |
| `prior_quote.credit_terms` | object | yes | as `vendor_confirmation.credit_terms` |
| `prior_quote.conditions` | array | yes | as `vendor_confirmation.conditions` |

The schemas in `schemas/` describe the request and the result for callers; the skill itself checks every rule of `instructions.md` except that the earlier quote is for the same opportunity, and answers a request that breaks a checked rule with an error envelope.

## How the quote is computed

Every cost line is paired with the confirmed line that carries the same `line_id`, and each line is priced at its confirmed unit price.

Every decimal operation runs in one private decimal context created for the call: precision 60, rounding half up, exponent limits -999999 and 999999, and traps on invalid operation, division by zero and overflow. The skill never changes the decimal context of the calling thread, and no value it returns depends on that context. Rounding to two places is half up: a tie rounds away from zero.

For a cost line with quantity q and unit cost c whose confirmed line has unit price p, and the commission percentage k:

| Figure | Rule |
| :-- | :-- |
| line `line_total` | q times p, rounded to two places |
| line cost (not returned) | q times c, rounded to two places |
| `total` | the sum of the line totals |
| `total_cost` | the sum of the line costs |
| `margin_amount` | `total` minus `total_cost`; it may be negative |
| `margin_percent` | `margin_amount` times 100 divided by `total`, rounded to two places |
| `commission_amount` | `total` times k divided by 100, rounded to two places |
| `valid_until` | `issue_date` plus `validity_days` calendar days; the quote is valid up to and including that date |

Each division is computed to 60 significant digits and then rounded to two places. `margin_amount`, `margin_percent` and `commission_amount` are computed only after every check has passed, so `total` is never zero when it divides.

The blocking reasons form a closed list, always in this order:

| Reason | When it is listed |
| :-- | :-- |
| `OPERATOR_REJECTED` | `decision` is `rejected` |
| `APPROVAL_PENDING` | `decision` is `pending` |
| `MARGIN_BELOW_FLOOR` | `margin_percent`, as rounded, is strictly less than `minimum_margin_percent`, unless `decision` is `approved` and `floor_override` is true |
| `COMMISSION_BELOW_FLOOR` | `commission_percent` is strictly less than `minimum_commission_percent`, unless `decision` is `approved` and `floor_override` is true |

`quote_status` is `rejected` when `decision` is `rejected`; otherwise `released` when the list is empty; otherwise `held`. A `released` quote therefore always carries a recorded approval with no unresolved floor breach: a floor breach is released only when the recorded approval also carries `floor_override: true`. `held` means the quote must not go out yet; `rejected` means the operator declined it. A figure equal to its floor is not a breach.

`revision` is 1 without an earlier quote and `prior_quote.revision` plus 1 with one. `quote_ref` is `opportunity_ref`, a hyphen, the letter `R` and the revision in decimal, as in `OPP-4471-R2`. The earlier quote's reference is built the same way from its revision. The earlier quote carries no opportunity reference of its own, and the skill does not check which opportunity it belongs to.

Without an earlier quote, the correction notice is `{"prior_quote_ref": null, "prior_superseded": false, "changed_fields": []}`. With one, these fields are compared, in this order, and each that differs is listed by its path:

1. `currency` (string equality);
2. `price_list_version` (string equality);
3. for each line of this quote, in cost-sheet order: `lines[ID]` when the earlier quote has no line with that `line_id`; otherwise `lines[ID].quantity` and `lines[ID].unit_price` (both compared as decimal values, so `99.5` equals `99.50`) and `lines[ID].fulfillment_date` (compared as dates);
4. for each line of the earlier quote that this quote lacks, in the earlier quote's order: `lines[ID]`;
5. `credit_terms.payment_due_days` (integer equality) and `credit_terms.deposit_percent` (decimal value);
6. `conditions` (the whole list, compared string by string in order).

Here ID stands for the line's `line_id`. `prior_superseded` is true exactly when the list is not empty: the new quote then replaces the earlier draft, and the caller sends the notice with it.

## The result

A completed result holds these fields, in this order:

- `status`: completed for a quote, or error for a contract violation or an unexpected internal fault (INTERNAL_ERROR).
- `quote_status`: The status of the quote: released, held or rejected.
- `blocking_reasons`: The reasons the quote may not go out, in the fixed order; empty exactly when the quote is released.
- `quote`: The quote, with its reference, revision, terms, lines, totals, margin, commission, credit terms and conditions.
- `correction_notice`: The comparison with the earlier quote: prior_quote_ref (null without an earlier quote), prior_superseded and changed_fields in comparison order.
- `account_log_entry`: The entry for the account record, dated to the issue date, with its event and the approver's reference (null when the decision is pending).

`quote` fields, in this order: `quote_ref`, `revision` (integer), `opportunity_ref`, `account_ref`, `currency`, `price_list_version`, `confirmation_ref`, `issue_date`, `validity_days` (integer), `valid_until`, `lines`, `total`, `total_cost`, `margin_amount`, `margin_percent`, `commission_percent` (as supplied), `commission_amount`, `credit_terms` (copied from the confirmation), `conditions` (copied from the confirmation, in its order). Each element of `lines`, in cost-sheet order: `line_id`, `sku`, `description` (verbatim), `quantity` (as supplied), `unit_price` (the confirmed string, verbatim), `line_total`, `fulfillment_date` (the confirmed date).

`correction_notice` fields, in this order: `prior_quote_ref` (string or null), `prior_superseded` (boolean), `changed_fields` (array of paths, in comparison order).

`account_log_entry` fields, in this order: `account_ref`; `entry_date` (the issue date); `event` (`quote_released`, `quote_held` or `quote_rejected`, from the status); `quote_ref`; `opportunity_ref`; `total`; `currency`; `valid_until`; `approver_ref` (string, or null when the decision is pending).

Computed amounts are rendered in fixed-point notation with exactly two decimals, no exponent, no thousands separator, a leading `-` when negative, and no sign on a zero. Dates are rendered as YYYY-MM-DD. Strings described as supplied, confirmed or verbatim are returned exactly as received.

## Errors

An error envelope with a code from the error registry means the request did not meet the contract: correct the input rather than retry it unchanged. The fault code `INTERNAL_ERROR` is not a contract violation; its `detail` holds only `reason` and `exception`.

The error envelope is `{"status": "error", "error": {"code": CODE, "detail": DETAIL}}`. For a code of the registry, DETAIL is `{"reason": REASON, "path": PATH}`, where REASON is a fixed token of the table below and PATH is the path of the failing value, written as in `vendor_confirmation.lines[1].unit_price` (indexes count from 0); `path` is left out when no single value fails. For `INTERNAL_ERROR`, DETAIL is `{"reason": "internal_error", "exception": NAME}`, where NAME is the class name of the unexpected exception. No quote, notice or log entry is returned with an error, and a detail never echoes input text.

The checks run in the fixed order of the error registry; the first failing check decides the code, and nothing after it runs.

| Code | Order | Returned when | Reasons |
| :-- | --: | :-- | :-- |
| `INVALID_REQUEST` | 1 | the request is not an object; `action` is absent, not a string or not `build_quote`; a key is unknown or a required key is missing at any level; a value has the wrong JSON type; an integer or an array count is outside its bounds; a reference, identifier, label or currency fails its grammar; a one-line text breaks its rule; a `decision` is outside the three values; `approver_ref` is absent with `approved` or `rejected`, or present with `pending`; `floor_override` is true with a decision other than `approved` | `wrong_type`, `missing_field`, `unknown_field`, `count_out_of_bounds`, `integer_out_of_bounds`, `invalid_value`, `not_allowed` |
| `INVALID_DATE` | 2 | `issue_date`, `vendor_confirmation.valid_until`, a confirmed `fulfillment_date` or an earlier-quote `fulfillment_date` fails the date grammar or names no calendar date; or the quote's `valid_until` falls after 9999-12-31 | `invalid_date`, `beyond_last_date` |
| `INVALID_AMOUNT` | 3 | a percent, floor percent, quantity or unit amount fails its grammar, or a quantity is not above zero, or a percent is above 100 | `invalid_amount`, `not_above_zero`, `above_limit` |
| `DUPLICATE_IDENTIFIER` | 4 | a `line_id` twice in the cost sheet, in the confirmation or in the earlier quote, checked in that order | `duplicate_value` |
| `CONFIRMATION_NOT_WRITTEN` | 5 | `vendor_confirmation.written` is false | `not_written` |
| `UNCONFIRMED_LINE` | 6 | a cost line, the first in cost-sheet order, with no confirmed line of the same `line_id` | `no_confirmed_line` |
| `UNKNOWN_CONFIRMED_LINE` | 7 | a confirmed line, the first in confirmation order, whose `line_id` is in no cost line | `no_cost_line` |
| `VALIDITY_BEYOND_CONFIRMATION` | 8 | the quote's `valid_until` falls after `vendor_confirmation.valid_until` | `after_confirmation_end` |
| `PRIOR_QUOTE_ACCEPTED` | 9 | `prior_quote.accepted` is true | `prior_accepted` |
| `VALUE_OUT_OF_RANGE` | 10 | a line total, a line cost, `total` or `total_cost` reaches 10^15 in absolute value, or a multiplication or addition that forms them signals an invalid operation or an overflow | `magnitude_bound`, `decimal_signal` |
| `ZERO_TOTAL` | 11 | `total` is zero | `zero_total` |
| `INTERNAL_ERROR` | - | an unexpected fault | `internal_error` |

Within one check, the request is read in the order of the field table: top-level fields in table order, the entries of an array by index, and the keys of an entry in table order. The request must first be an object, and `action` is checked next. In each object, an unknown key is reported before the listed keys are checked. An array's type and count are checked before its entries. The quote's `valid_until` is checked against 9999-12-31 after every date field.

Paths by check: `wrong_type`, `missing_field`, `count_out_of_bounds`, `integer_out_of_bounds`, `invalid_value`, `not_allowed`, `invalid_date`, `invalid_amount`, `not_above_zero` and `above_limit` name the field that fails; `unknown_field` names the object that holds the unknown key, as in `vendor_confirmation.lines[1]`, never the key itself, and has no path when the key is at the top level of the request; `beyond_last_date` and `after_confirmation_end` name `validity_days`; `duplicate_value` names the `line_id` of the first entry, by index, that repeats an earlier entry's; `not_written` names `vendor_confirmation.written`; `no_confirmed_line` names the `line_id` of the cost line; `no_cost_line` names the `line_id` of the confirmed line; `prior_accepted` names `prior_quote.accepted`; `magnitude_bound` names the cost line, as in `cost_sheet.lines[1]`, for a line total or a line cost, and has no path for `total` or `total_cost`; a request that is not an object, `decimal_signal` and `zero_total` have no path.

The magnitude bound is checked on each figure as it is computed: for each cost line in cost-sheet order, its line total and its line cost; then `total` and `total_cost`.
