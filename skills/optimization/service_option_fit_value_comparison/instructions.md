# Service option fit value comparison

Compares two or more service options against a customer's requirements and returns each option's fit, value and overall scores, margin mark and rank, a summary and the highest-ranked eligible option's identifier or null if none qualifies, for a person to review.

The skill is deterministic and makes no model call; the repository's determinism guards are pre-merge checks.

The skill's `execute()` makes no model call: the model belongs to the caller's agent, which calls the skill as a tool and passes its arguments to `execute()`.

## What it does

From a catalogue of feature identifiers, the customer's requirements (each naming the catalogued features it needs, with a priority), two or more service options (each declaring the catalogued features it offers, fully or partly, and carrying cost figures computed upstream), a minimum margin and optional weights, the skill states, for every requirement and every option, whether the option meets, partly meets or misses the requirement; computes each option's fit, value and overall scores; marks each option whose supplied margin percentage is below the minimum, and keeps it; ranks all options and suggests the best-ranked option that is not marked, or none; composes a short summary using one of two fixed templates; and returns every option, in input order, with the suggestion, the weights applied, the summary and the review status `pending_operator_review`.

The skill reads no requirement text and no option label to decide anything except whether each is valid one-line text: each status follows from the features each requirement names and the coverage each option declares for them. It uses the supplied cost figures as given and never recomputes or changes them.

Every completed result carries the review status `pending_operator_review`; the review itself, before any use in a proposal, belongs to the caller.

## Action

The only action is `compare_options`: validate the request, state each requirement's status for each option, score, mark and rank every option, suggest one or none, compose the summary, and return the comparison for review.

## When not to call it

- To split the customer's needs into requirements, or to decide which catalogued features would satisfy each one: the caller declares them in `feature_refs`.
- To decide which catalogued features an option offers, and whether fully or partly: the caller declares them in the option's `features`.
- To compute an option's cost figures: the caller computes them upstream, in one currency, and the skill uses them as given.
- To choose the weights or the minimum margin: the caller supplies them; without `weights`, the default weights apply.
- To review the result, or to write any text for the customer: those steps belong to the caller.

## The request

The request is a JSON object. Unknown keys are rejected at every level. Every scalar value is a JSON string; a number, a boolean or null where a string is expected is rejected. Patterns are full-string matches over ASCII; a trailing line feed fails.

The six top-level fields; only `weights` is optional:

- `action`: The action to run; the only value is compare_options.
- `feature_catalog`: The catalogue of features (1 to 500), each with feature_id and label; requirements and options refer to its identifiers.
- `customer_requirements`: The customer's requirements (1 to 100), each with requirement_id, text, priority (high, medium or low) and feature_refs; the mapping keeps their order.
- `options`: The service options (2 to 20), each with option_id, label, features and cost_sheet; the result keeps their order.
- `minimum_margin_percent`: The minimum margin percentage; an option whose supplied margin is below it is marked and never suggested.
- `weights`: Optional: the weights fit and value, whose sum is exactly 1; without them, 0.6 and 0.4 apply.

Grammars:

- Identifier (`feature_id`, `requirement_id`, `option_id`, each entry of `feature_refs`): `^[A-Za-z0-9][A-Za-z0-9._-]{0,39}$`.
- Currency: `^[A-Z]{3}$`.
- Money (`total_cost`, `price`): `^(0|[1-9][0-9]{0,11})(\.[0-9]{1,2})?$`; `price` above zero.
- Supplied margin (`margin_percent`): `^-?(0|[1-9][0-9]{0,2})(\.[0-9]{1,2})?$`, at most 100.
- Floor percent (`minimum_margin_percent`): `^(0|[1-9][0-9]{0,2})(\.[0-9]{1,2})?$`, at most 100.
- Weight (`fit`, `value`): `^(0|1)(\.[0-9]{1,4})?$`, at most 1.
- One-line text (`label`, `text`): a string of the stated length in code points, not made of spaces only, with no control character (U+0000 to U+001F and U+007F to U+009F) and no unpaired surrogate.

Every field, in the order the checks take them:

| Field | Type | Required | Rules |
| :-- | :-- | :-- | :-- |
| `action` | string | yes | `compare_options` |
| `feature_catalog` | array | yes | 1 to 500 objects |
| `feature_catalog[].feature_id` | string | yes | identifier grammar; unique in the catalogue |
| `feature_catalog[].label` | string | yes | one-line text, 1 to 120 code points; checked, not returned |
| `customer_requirements` | array | yes | 1 to 100 objects; the mapping keeps this order |
| `customer_requirements[].requirement_id` | string | yes | identifier grammar; unique |
| `customer_requirements[].text` | string | yes | one-line text, 1 to 300 code points; checked, read by no rule, not returned |
| `customer_requirements[].priority` | string | yes | `high`, `medium` or `low` |
| `customer_requirements[].feature_refs` | array | yes | 1 to 20 identifiers, unique within the requirement, each in the catalogue |
| `options` | array | yes | 2 to 20 objects; the result keeps this order |
| `options[].option_id` | string | yes | identifier grammar; unique |
| `options[].label` | string | yes | one-line text, 1 to 120 code points; returned verbatim |
| `options[].features` | array | yes | 0 to 200 objects: `feature_id` (identifier grammar, unique within the option, in the catalogue) and `coverage` (`full` or `partial`), both required |
| `options[].cost_sheet` | object | yes | exactly the four keys below |
| `options[].cost_sheet.total_cost` | string | yes | money grammar |
| `options[].cost_sheet.price` | string | yes | money grammar, above zero |
| `options[].cost_sheet.margin_percent` | string | yes | supplied margin grammar |
| `options[].cost_sheet.currency` | string | yes | currency grammar; the same for every option |
| `minimum_margin_percent` | string | yes | floor percent grammar |
| `weights` | object | no | `fit` and `value`, both required when the object is present, each in the weight grammar; their sum is exactly 1 |

The schemas in `schemas/` describe the request and the result for callers; the skill itself checks every rule of `instructions.md` and answers a request that breaks one with an error envelope.

## How the comparison is computed

Every decimal operation runs in one private decimal context created for the call: precision 60, rounding half up, exponent limits -999999 and 999999, and traps on invalid operation, division by zero and overflow. The skill never changes the decimal context of the calling thread, and no value it returns depends on that context. Rounding to two places is half up: a tie rounds away from zero.

For a requirement and an option, each feature the requirement names in `feature_refs` has a level in the option: `full` or `partial` when the option declares it with that coverage, and `none` when the option does not declare it. The requirement's status for the option, and the credit of that status:

| Status | Rule | Credit |
| :-- | :-- | :-- |
| `met` | every named feature is `full` | 1 |
| `missed` | every named feature is `none` | 0 |
| `partial` | any other combination | 0.5 |

The priority weight of a requirement is 3 for `high`, 2 for `medium` and 1 for `low`. With w the priority weight of a requirement and c the credit of its status for the option:

| Score | Rule |
| :-- | :-- |
| `fit_score` | 100 times the sum of w times c, divided by the sum of w, over all requirements; rounded to two places |
| `value_score` | 100 times L divided by the option's `price`, where L is the lowest `price` among all options; rounded to two places |
| `overall_score` | the fit weight times `fit_score` plus the value weight times `value_score`, from the two rounded scores; rounded to two places |

The fit weight and the value weight are `weights.fit` and `weights.value`, or 0.6 and 0.4 when `weights` is absent. Every score lies between 0 and 100. Each division is computed to 60 significant digits and then rounded; no divisor is zero, since there is at least one requirement and every price is above zero.

Scores are relative to the options of one request: the value score divides the lowest price among them by each price, so a score from one request is not comparable with a score from another.

`below_minimum_margin` is true when the supplied `margin_percent` is strictly less than `minimum_margin_percent`, compared as decimal values; a margin equal to the minimum is not marked. A marked option stays in the result with all its scores.

All options are ordered by `overall_score` from highest to lowest, then `fit_score` from highest to lowest, then `price` from lowest to highest (as decimal values), then `option_id` in ascending code-point order; `rank` is the position in that order, from 1. The suggestion is the option with the lowest rank number whose `below_minimum_margin` is false; when every option is marked, `recommended_option_id` is null.

The summary uses one of two fixed templates. In both templates, N is the number of options and M the number of requirements, in decimal digits; when M is 1, the word `requirements` is written `requirement`. Scores are rendered as in the result.

- With a suggestion: `{N} options compared against {M} requirements. Suggested option {ID}: overall {OVERALL}, fit {FIT}, value {VALUE}. Below the minimum margin: {MARKED}. Pending operator review.` ID and the three scores are the suggested option's; MARKED is the identifiers of the marked options in input order, joined by a comma and a space, or the word `none`.
- Without a suggestion: `{N} options compared against {M} requirements. No option suggested: every option is below the minimum margin of {MIN} percent. Pending operator review.` MIN is `minimum_margin_percent` rendered with two decimals.

The braces mark slots only; the summary holds no braces. The slots hold only counts, scores, option identifiers (which have an ASCII grammar), the word `none` and the minimum margin rendered with two decimals; no option label and no requirement text enters the summary.

## The result

A completed result holds these fields, in this order:

- `status`: completed for a comparison, or error for a contract violation or an unexpected internal fault (INTERNAL_ERROR).
- `review_status`: Always pending_operator_review: the result is for a person to review before any use in a proposal.
- `recommended_option_id`: The suggested option, or null when every option is below the minimum margin.
- `weights_applied`: The weights fit and value as supplied, or 0.6 and 0.4 when no weights are supplied.
- `options_assessed`: One assessment per option, in input order, with its supplied figures, margin mark, scores, rank and requirement statuses.
- `summary`: The summary, rendered from one of the two fixed templates.

Each element of `options_assessed`, in this order: `option_id`; `label` (verbatim); `currency`, `price`, `total_cost` and `margin_percent` (the supplied strings, unchanged); `below_minimum_margin` (boolean); `fit_score`, `value_score` and `overall_score`; `rank` (integer); `requirement_mapping` (one object with `requirement_id` and `status` per requirement, in requirement order).

Scores are rendered in fixed-point notation with exactly two decimals, no exponent and no sign. Strings described as supplied, unchanged or verbatim are returned exactly as received.

## Errors

An error envelope with a code from the error registry means the request did not meet the contract: correct the input rather than retry it unchanged. The fault code `INTERNAL_ERROR` is not a contract violation; its `detail` holds only `reason` and `exception`.

The error envelope is `{"status": "error", "error": {"code": CODE, "detail": DETAIL}}`. For a code of the registry, DETAIL is `{"reason": REASON, "path": PATH}`, where REASON is a fixed token of the table below and PATH is the path of the failing value, written as in `options[1].cost_sheet.price` (indexes count from 0); `path` is left out when no single value fails. For `INTERNAL_ERROR`, DETAIL is `{"reason": "internal_error", "exception": NAME}`, where NAME is the class name of the unexpected exception. No comparison and no suggestion are returned with an error, and a detail never echoes input text.

The checks run in the fixed order of the error registry; the first failing check decides the code, and nothing after it runs.

| Code | Order | Returned when | Reasons |
| :-- | --: | :-- | :-- |
| `INVALID_REQUEST` | 1 | the request is not an object; `action` is absent, not a string or not `compare_options`; a key is unknown or a required key is missing at any level; a value has the wrong JSON type; an array count is outside its bounds (fewer than two options included); an identifier or currency fails its grammar; a one-line text breaks its rule; a `priority` or `coverage` is outside its values | `wrong_type`, `missing_field`, `unknown_field`, `count_out_of_bounds`, `invalid_value` |
| `INVALID_AMOUNT` | 2 | a `total_cost`, `price`, `margin_percent`, `minimum_margin_percent` or weight fails its grammar or its bound: a price not above zero, a percent above 100, a weight above 1 | `invalid_amount`, `not_above_zero`, `above_limit` |
| `DUPLICATE_IDENTIFIER` | 3 | a `feature_id` twice in the catalogue; a `requirement_id` twice; a feature twice in one requirement's `feature_refs`; an `option_id` twice; a `feature_id` twice within one option; checked in that order | `duplicate_value` |
| `UNMAPPABLE_REQUIREMENT` | 4 | a requirement, the first in requirement order, names a feature that is not in the catalogue | `not_in_catalog` |
| `UNKNOWN_FEATURE` | 5 | an option, the first in option order, declares a feature that is not in the catalogue | `not_in_catalog` |
| `CURRENCY_MIX` | 6 | the options' cost figures are not all in one currency | `currency_mix` |
| `WEIGHTS_INVALID` | 7 | `weights` is present and `fit` plus `value` is not exactly 1 | `sum_not_one` |
| `INTERNAL_ERROR` | - | an unexpected fault | `internal_error` |

Within one check, the request is read in the order of the field table: top-level fields in table order, the entries of an array by index, and the keys of an entry in table order. The request must first be an object, and `action` is checked next. In each object, an unknown key is reported before the listed keys are checked. An array's type and count are checked before its entries.

Paths by check: `wrong_type`, `missing_field`, `count_out_of_bounds`, `invalid_value`, `invalid_amount`, `not_above_zero` and `above_limit` name the field that fails; `unknown_field` names the object that holds the unknown key, as in `options[1].cost_sheet`, never the key itself, and has no path when the key is at the top level of the request; `duplicate_value` names the identifier of the first entry, by index, that repeats an earlier entry's, as in `options[1].option_id` or `customer_requirements[0].feature_refs[1]`; `not_in_catalog` names the first identifier, by index, that is not in the catalogue, as in `customer_requirements[1].feature_refs[0]` or `options[1].features[1].feature_id`; `currency_mix` names the currency of the first option, by index, whose currency differs from the first option's, as in `options[1].cost_sheet.currency`; `sum_not_one` names `weights`; a request that is not an object has no path.
