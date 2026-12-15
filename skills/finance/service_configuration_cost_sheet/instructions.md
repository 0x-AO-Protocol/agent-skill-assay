# Service configuration cost sheet

Builds the cost sheet of a configured service bundle from the price lists and jurisdiction settings in the request.

The skill is deterministic and makes no model call; the repository's determinism guards are pre-merge checks.

The skill's `execute()` makes no model call: the model belongs to the caller's agent, which calls the skill as a tool and passes its arguments to `execute()`.

## What it does

From one request that carries a service configuration, candidate price lists, jurisdiction settings and two floor values, the skill selects the price list in force on the request date and the setting of the requested jurisdiction, prices every configuration item from its line in that list, converts each price and cost into the setting's currency, totals them under the setting's tax mode, computes the margin percentage, and flags each floor that the sheet breaches and a margin that cannot be computed.

A breached floor is a flag on a returned sheet, never an error.

The skill never changes its request and returns no copy of any price list.

## Action

The only action is `build_cost_sheet`: validate the request, resolve the list in force and the jurisdiction setting, price every configuration item, total, compute the margin and the flags, and return the sheet.

## When not to call it

- To gather price lists, jurisdiction settings or floor values, or to keep them current: the skill fetches nothing.
- To apply a discount, negotiate, approve or route a sheet, or to turn it into a customer document: those steps belong to the caller.
- To store a sheet: the caller stores the returned sheet.

## The request

The request is a JSON object. Unknown keys are rejected at every level. Every scalar value is a JSON string; a number, a boolean or null where a string is expected is rejected. Patterns are full-string matches over ASCII; a trailing line feed fails.

The seven top-level fields:

- `action`: The action to run; the only value is build_cost_sheet.
- `request_date`: The date the sheet is priced for, as YYYY-MM-DD; the price list in force on this date applies.
- `jurisdiction_code`: The two-letter code of the jurisdiction whose setting applies.
- `configuration`: The configured items, 1 to 200 objects of sku and quantity; the sheet keeps this order.
- `price_lists`: The candidate price lists, 1 to 50 objects of version_label, effective_from, currency and lines.
- `jurisdiction_rules`: The jurisdiction settings, 1 to 100 objects of jurisdiction_code, currency, exchange_factor, tax_percent and tax_mode.
- `thresholds`: The two floors, minimum_net_amount and minimum_margin_percent, compared with the sheet.

Grammars:

- Date: `^[0-9]{4}-[0-9]{2}-[0-9]{2}$`, and the year, month and day must name a calendar date (year 1 to 9999).
- Identifier (`sku`, `line_id`): `^[A-Za-z0-9][A-Za-z0-9._-]{0,39}$`.
- Version label: `^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$`.
- Currency: `^[A-Z]{3}$`. Jurisdiction code: `^[A-Z]{2}$`.
- Quantity: `^(0|[1-9][0-9]{0,6})(\.[0-9]{1,3})?$`, above zero.
- Unit amount (`unit_price`, `unit_cost`): `^(0|[1-9][0-9]{0,11})(\.[0-9]{1,4})?$`.
- Money (`minimum_net_amount`): `^(0|[1-9][0-9]{0,11})(\.[0-9]{1,2})?$`.
- Factor (`exchange_factor`): `^(0|[1-9][0-9]{0,5})(\.[0-9]{1,8})?$`, above zero.
- Tax percent: `^(0|[1-9][0-9]{0,2})(\.[0-9]{1,4})?$`, at most 100.
- Floor percent (`minimum_margin_percent`): `^(0|[1-9][0-9]{0,2})(\.[0-9]{1,2})?$`, at most 100.

Every field, in the order the checks take them:

| Field | Type | Rules |
| :-- | :-- | :-- |
| `action` | string | `build_cost_sheet` |
| `request_date` | string | date grammar |
| `jurisdiction_code` | string | jurisdiction code grammar |
| `configuration` | array | 1 to 200 objects; the sheet keeps this order |
| `configuration[].sku` | string | identifier grammar; unique within `configuration` |
| `configuration[].quantity` | string | quantity grammar |
| `price_lists` | array | 1 to 50 objects |
| `price_lists[].version_label` | string | version label grammar; unique across lists |
| `price_lists[].effective_from` | string | date grammar; no two lists share a date |
| `price_lists[].currency` | string | currency grammar |
| `price_lists[].lines` | array | 1 to 500 objects |
| `price_lists[].lines[].line_id` | string | identifier grammar; unique within its list |
| `price_lists[].lines[].sku` | string | identifier grammar; unique within its list |
| `price_lists[].lines[].unit_price` | string | unit amount grammar, in the list's currency |
| `price_lists[].lines[].unit_cost` | string | unit amount grammar, in the list's currency |
| `jurisdiction_rules` | array | 1 to 100 objects |
| `jurisdiction_rules[].jurisdiction_code` | string | jurisdiction code grammar; unique across entries |
| `jurisdiction_rules[].currency` | string | currency grammar; the currency of the sheet when this setting applies |
| `jurisdiction_rules[].exchange_factor` | string | factor grammar |
| `jurisdiction_rules[].tax_percent` | string | tax percent grammar |
| `jurisdiction_rules[].tax_mode` | string | `exclusive` or `inclusive` |
| `thresholds` | object | exactly the two keys below |
| `thresholds.minimum_net_amount` | string | money grammar, in the sheet currency |
| `thresholds.minimum_margin_percent` | string | floor percent grammar |

The exchange factor is read as units of the jurisdiction currency per one unit of the applied list's currency. A jurisdiction without tax is written with rate `0` in either mode.

The schemas in `schemas/` describe the request and the result for callers; the skill itself checks every rule of `instructions.md` and answers a request that breaks one with an error envelope.

## How the sheet is computed

The price list in force is the supplied list whose `effective_from` is the greatest date that does not fall after `request_date`. The setting is the one whose `jurisdiction_code` equals the request's `jurisdiction_code`. Each configuration item is priced from the line of the list in force that has the same `sku`.

Every decimal operation runs in one private decimal context created for the call: precision 60, rounding half up, exponent limits -999999 and 999999, and traps on invalid operation, division by zero and overflow. The skill never changes the decimal context of the calling thread, and no value it returns depends on that context. Rounding to two or four places is half up: a tie rounds away from zero.

For an item with quantity q whose line has unit price p and unit cost c, and a setting with exchange factor f and tax rate t:

| Figure | Rule |
| :-- | :-- |
| component `unit_price` | p times f, rounded to four places |
| component `extended_price` | q times p times f, rounded once to two places from the exact product |
| component `extended_cost` | q times c times f, rounded once to two places from the exact product |
| S | the sum of the components' `extended_price` |
| `total_cost` | the sum of the components' `extended_cost` |
| `exclusive` mode | `net_total` is S; `tax_amount` is S times t divided by 100, rounded to two places; `gross_total` is `net_total` plus `tax_amount` |
| `inclusive` mode | `gross_total` is S; `tax_amount` is S times t divided by (100 plus t), rounded to two places; `net_total` is `gross_total` minus `tax_amount` |
| `margin_percent` | (`net_total` minus `total_cost`) times 100 divided by `net_total`, rounded to two places, when `net_total` is not zero; null when `net_total` is zero |

Each division is computed to 60 significant digits and then rounded to its stated places. The margin may be negative.

The flags form a closed list. Each row of the table below whose condition holds gives one object of `code`, `value` and `threshold`, in the order of the table; the list is empty when no condition holds. Thresholds are rendered with two decimals.

| Flag code | Condition | `value` | `threshold` |
| :-- | :-- | :-- | :-- |
| `NET_BELOW_FLOOR` | `net_total` is strictly less than `minimum_net_amount` | `net_total` | `minimum_net_amount` |
| `MARGIN_BELOW_FLOOR` | `margin_percent` is not null and, as rounded, strictly less than `minimum_margin_percent` | `margin_percent` | `minimum_margin_percent` |
| `MARGIN_NOT_COMPUTABLE` | `net_total` is zero | null | `minimum_margin_percent` |

A figure equal to its floor is not a breach.

## The result

A completed result holds these fields, in this order:

- `status`: completed for a sheet, or error for a contract violation or an unexpected internal fault (INTERNAL_ERROR).
- `price_list_version`: The version_label of the price list in force.
- `price_list_effective_from`: The effective date of the price list in force, as YYYY-MM-DD.
- `currency`: The currency of the selected jurisdiction setting; every amount of the sheet is in it.
- `tax_mode`: The tax mode of the setting: exclusive when the extended prices are net, inclusive when they are gross.
- `components`: One object per configuration item, in configuration order: line_id of the matched line, sku, quantity as supplied, unit_price converted with four decimals, extended_price and extended_cost with two decimals.
- `net_total`: The net total, with two decimals.
- `tax_amount`: The tax amount, with two decimals.
- `gross_total`: The gross total, with two decimals.
- `total_cost`: The total of the extended costs, with two decimals.
- `margin_percent`: The margin percentage with two decimals, or null when the net total is zero.
- `flags`: Each floor the sheet breaches and a margin that cannot be computed, in the fixed flag order; empty when there is neither.

Amounts are rendered in fixed-point notation with exactly the stated number of decimals, no exponent, no thousands separator, a leading `-` when negative, and no sign on a zero.

## Errors

An error envelope with a code from the error registry means the request did not meet the contract: correct the input rather than retry it unchanged. The fault code `INTERNAL_ERROR` is not a contract violation; its `detail` holds only `reason` and `exception`.

The error envelope is `{"status": "error", "error": {"code": CODE, "detail": DETAIL}}`. For a code of the registry, DETAIL is `{"reason": REASON, "path": PATH}`, where REASON is a fixed token of the table below and PATH is the path of the failing value, written as in `price_lists[0].lines[2].unit_price` (indexes count from 0); `path` is left out when no single value fails. For `INTERNAL_ERROR`, DETAIL is `{"reason": "internal_error", "exception": NAME}`, where NAME is the class name of the unexpected exception. No sheet field is returned with an error, and a detail never echoes input text.

The checks run in the fixed order of the error registry; the first failing check decides the code, and nothing after it runs.

| Code | Order | Returned when | Reasons |
| :-- | --: | :-- | :-- |
| `INVALID_REQUEST` | 1 | the request is not an object; `action` is absent, not a string or not `build_cost_sheet`; a key is unknown or a required key is missing at any level; a value has the wrong JSON type; an array count is outside its bounds; an identifier, version label, currency or jurisdiction code fails its grammar; a `tax_mode` is outside the two modes | `wrong_type`, `missing_field`, `unknown_field`, `count_out_of_bounds`, `invalid_value` |
| `INVALID_DATE` | 2 | `request_date`, then each `effective_from`, fails the date grammar or names no calendar date | `invalid_date` |
| `INVALID_AMOUNT` | 3 | a quantity, unit amount, factor, tax percent, money or floor percent fails its grammar, or a quantity or factor is not above zero, or a percent is above 100 | `invalid_amount`, `not_above_zero`, `above_limit` |
| `DUPLICATE_IDENTIFIER` | 4 | a `sku` twice in `configuration`; a `version_label` twice across lists; a `line_id` or a `sku` twice within one list; a `jurisdiction_code` twice across settings, checked in that order | `duplicate_value` |
| `AMBIGUOUS_PRICE_LIST` | 5 | two supplied lists carry the same `effective_from` | `shared_effective_date` |
| `JURISDICTION_NOT_CONFIGURED` | 6 | no setting has the requested `jurisdiction_code` | `no_setting` |
| `NO_PRICE_LIST_IN_FORCE` | 7 | every supplied list starts after `request_date` | `no_list_in_force` |
| `EXCHANGE_FACTOR_MISMATCH` | 8 | the list in force and the setting have the same currency and the factor is not equal to 1 | `factor_not_one` |
| `PRICE_LINE_MISSING` | 9 | a configuration item, the first in configuration order, whose `sku` has no line in the list in force | `no_line` |
| `VALUE_OUT_OF_RANGE` | 10 | a component unit price, extended amount or total reaches 10^15 in absolute value, or a decimal operation signals an invalid operation, a division by zero or an overflow | `magnitude_bound`, `decimal_signal` |
| `INTERNAL_ERROR` | - | an unexpected fault | `internal_error` |

Within one check, the request is read in the order of the field table: top-level fields in table order, the entries of an array by index, and the keys of an entry in table order. The request must first be an object, and `action` is checked next. In each object, an unknown key is reported before the listed keys are checked. An array's type and count are checked before its entries.

Paths by check: `wrong_type`, `missing_field`, `count_out_of_bounds`, `invalid_value`, `invalid_date`, `invalid_amount`, `not_above_zero` and `above_limit` name the field that fails; `unknown_field` names the object that holds the unknown key, as in `price_lists[0].lines[0]`, never the key itself, and has no path when the key is at the top level of the request; `duplicate_value` names the first entry, by index, whose value repeats an earlier entry's, and within one list the line identifiers are checked before the skus; `shared_effective_date` names the `effective_from` of the first list, by index, whose date repeats an earlier list's; `no_setting` names `jurisdiction_code`; `no_list_in_force` names `request_date`; `factor_not_one` names the `exchange_factor` of the selected setting; `no_line` names the `sku` of the item; `magnitude_bound` names the configuration item, as in `configuration[1]`, for a component figure, and has no path for a total; a request that is not an object, and `decimal_signal`, have no path.

The magnitude bound is checked on each figure as it is computed: for each item in configuration order, its converted unit price, extended price and extended cost; then the net total, the tax amount, the gross total and the total cost.
