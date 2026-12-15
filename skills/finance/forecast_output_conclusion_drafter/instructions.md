# Forecast Output Conclusion Drafter

`finance/forecast_output_conclusion_drafter` turns the results of one forecast
run and the premises it was computed under into referenced, caveated
conclusions for a practitioner to edit. It has three actions:

| Action | What it returns |
| :-- | :-- |
| `draft` | A complete draft composed from fixed sentence templates. |
| `scaffold` | The same analysis as slots, and the rules a caller draft must meet. |
| `check_draft` | The caller's draft, written by the caller's own agent, after it passes every check; otherwise an error. |

Every returned draft and scaffold carries `review_status:
awaiting_practitioner_review`: a practitioner reviews it after the run, and
nothing is final. `execute()` makes no model call and uses no network, clock,
file or environment. Under the standard profile, on one Python version,
identical requests return identical output.

## When not to use

- Final text for release: every draft is a first pass for review.
- Running or changing the forecast model.
- Results that arrive without their premises, or questions about data outside
  the supplied run.

## What the caller owns

- The wording beyond the templates, written by the caller's own agent and
  checked by `check_draft`. The check covers citations, premises, the flag, the
  caveat and figures; it does not judge whether the wording is sound.
- Period order: results of one metric are taken in input order as
  chronological.
- The sensitivity links: the skill never infers a link from a statement.
- The review by a practitioner, and the forecast model itself.

## Request

| Field | Required | Rule |
| :-- | :-- | :-- |
| `action` | yes | `draft`, `scaffold` or `check_draft` |
| `model_run.run_label` | yes | `[A-Za-z][A-Za-z0-9_-]{1,63}` |
| `model_run.scope` | yes | `business`, `industry` or `economy` |
| `model_run.horizon` | yes | 1 to 80 characters; copied into the template summary when `include_summary` is true |
| `model_run.notes` | no | 0 to 1,000 characters; never used as evidence |
| `outputs` | yes | 1 to 200 results `{output_id, metric (1 to 120), value, unit (1 to 40), period (1 to 40), lower_bound?, upper_bound?}`; bounds come as a pair with `lower_bound <= value <= upper_bound` |
| `assumptions` | yes | 1 to 50 premises `{assumption_id, statement (1 to 400), is_key, value? (0 to 80)}` |
| `sensitivities` | no | 0 to 300 links `{output_id, assumption_id, effect, note? (0 to 300)}`; `effect` is `raises`, `lowers` or `mixed`; each pair at most once |
| `options` | no | `include_summary` (boolean, default false), `max_conclusions` (a JSON integer written without a fraction or an exponent, 1 to 20, default 10) |
| `draft` | with `check_draft` only | `{summary (0 to 2,000), conclusions: 1 to 20 of {statement (1 to 6,000), cited_outputs (1 to 200 ids), cited_assumptions (0 to 50 ids), key_dependency_flag, sensitivity_note (0 to 6,000)}}`; more conclusions than `max_conclusions` fail with code 5 |

- Each quoted pattern is the one the code compiles, applied with ASCII rules,
  and the whole value must match.
- Ids match `[a-z][a-z0-9_]{1,31}`. Result ids and premise ids are each
  distinct, and no id is both. A cited list holds no repeat.
- A decimal string matches `-?(?:0|[1-9][0-9]{0,14})(?:\.[0-9]{1,6})?`: ASCII
  digits only, no exponent, separator or surrounding space. JSON numbers are
  rejected, so no binary floating-point value is read.
- Every text holds no control character (U+0000 to U+001F and U+007F to
  U+009F, so no line feed and no carriage return) and no lone surrogate. Other
  characters, such as the no-break space and the line and paragraph separators
  U+2028 and U+2029, are ordinary content. Lengths count code points.
- The texts the templates copy (a result's `metric`, `unit` and `period`, a
  link's `note`, and `horizon`) hold no `[` or `]` and no decimal digit other
  than 0 to 9.
- Unknown keys are rejected at every level.

## The analysis

- **Groups:** results with the same `metric` and `unit`, compared exactly, in
  order of first appearance and, within a group, in input order. A group of
  more than 12 is split into consecutive groups of at most 12.
- **Linked premises** of a result: the premises linked to it. A key premise
  with no link to any result is treated as bearing on every result.
- **Required premises** of a set of results: their linked premises and every
  unlinked key premise, in premise input order. The **key flag** is true when
  one of them is key.
- **Trajectory** of a group of two or more: the change (last value minus first,
  with as many decimals as the more precise of the two) and, when the first
  value is not zero, the percent change (change divided by the absolute first
  value, times 100, half-up to one decimal). A zero is shown without a minus
  sign.
- A range **spans zero** when the lower bound is below zero and the upper bound
  above it.

## The template draft (`draft`)

One conclusion per group, in group order, up to `max_conclusions`, with ids
`c1`, `c2`, and so on. `cited_outputs` are the group's results,
`cited_assumptions` its required premises, `key_dependency_flag` its key flag.

A single result:

```
For <period>, <metric> is projected at <value> <unit> [<output_id>].
 The supplied range is <lower> to <upper> <unit>.                     (with bounds)
 The range spans zero, so the sign of this result is not settled.     (when it does)
 Premises: [<id>], [<id>].                                            (when any is required)
```

A group of two or more:

```
From <first period> to <last period>, <metric> is projected to move from <first value> to <last value> <unit> [<first id>] [<last id>], a change of <change> <unit> (<percent> percent).
 Intermediate results: [<id>], [<id>].                                (three or more)
 Range for [<id>]: <lower> to <upper> <unit>; it spans zero.          (each result with bounds; "; it spans zero" when it does)
 Premises: [<id>], [<id>].                                            (when any is required)
```

The percent phrase is left out when the first value is zero.

The sensitivity note joins, in this order:

1. for up to five links that touch the group, in link input order:
   `[<premise>] (key): the supplied link marks its effect on [<result>] as <effect>; note: <note>.`
   (`not key` for a premise that is not key; the note part only when the link
   has a non-empty note; a note that already ends with a period closes the
   sentence);
2. `Further links are omitted; see the input.` when more than five touch it;
3. `Key premises bearing on this result: [<id>], [<id>].` when the key flag is true;
4. `Without a supplied link, treated as bearing on every result: [<id>].` for the unlinked key premises;
5. `None of the cited results has a supplied sensitivity link.` when no premise is required.

With `include_summary`: `Draft conclusions from run <run_label> (<scope> level; horizon: <horizon>).`
followed by `Conclusions resting on a key premise: c1, c3.` or
`No conclusion rests on a key premise.`; otherwise the summary is `""`.

The templates bracket only supplied ids, no copied text holds a bracket, the
templates add no number word of their own, and every figure they write is a
supplied value, a computed trajectory figure, an admitted identifier or a
whole copy of an admitted text, so every template draft passes `check_draft`
for the same request.

## The scaffold (`scaffold`)

One slot per group (every group; `max_conclusions` is passed on in `rules`):
`slot_id`, `required_outputs`, `required_assumptions`, `key_dependency_flag`,
`required_caveat_ids` (the key premises among the required ones), `facts`
(each result with `lower_bound`, `upper_bound` and `spans_zero` only when it
has bounds), `trajectory` (`first`, `last`, `change` and, when the first value
is not zero, `percent_change`; `null` for one result) and `links` (every link
that touches the group, with `is_key`). `rules` holds `citation_syntax`
`[<id>]`, `max_conclusions`, `statement_max_chars` 6000, `note_max_chars` 6000
and `summary_max_chars` 2000.

## Writing a draft for `check_draft`

All three caller texts (each conclusion's `statement` and `sensitivity_note`,
and the `summary`) are factual: each is held to the figure rule. For each
conclusion, *R* is the required premises of its `cited_outputs` and *K* the key
premises in *R*.

- Cite with `[<id>]`. A bracketed token is the shortest span from `[` to `]`;
  every one in a statement, note or summary must name a supplied result or
  premise id (`[]` and `[ id ]` name none).
- The bracketed ids of a statement equal `cited_outputs` plus
  `cited_assumptions`.
- `cited_assumptions` contains *R*; `key_dependency_flag` is true when *K* is
  not empty; the sensitivity note brackets every id of *K*.
- **Figures.** Each bracketed id is first replaced by one space, so the texts
  on either side never join. Then:
  1. a decimal digit other than 0 to 9 fails (this test uses the Unicode
     database of the running Python version);
  2. a token that joins digits with letters or `_` (such as `FY2027`, `Q4`,
     `5M`, `8e3`) is supported only when the whole token is an admitted
     identifier or a token of an admitted text (a token is a maximal run of
     ASCII letters, digits and `_`); before rule 3, each such token is
     replaced by one space too;
  3. every other ASCII digit is part of a run of ASCII digits, commas and
     points, read whole; a comma or point that ends the run is punctuation
     (`8,000.` reads as `8,000`). A run is a number when it is a digit run,
     then any comma groups of exactly three digits, then at most one point
     followed by digits (`12345,678.5`), or a point followed by digits (`.5`,
     read as 0.5). Any run is supported when the same characters stand as a
     whole run in an admitted text. The admitted text is read the same way,
     after each bracketed span and each token that joins digits with letters
     or `_` in it is replaced by one space. An admitted `5,000` supports
     `5,000`, not `5000`; an admitted `15.2.0` does not support `5.2.0`.
     Otherwise a number is supported when the absolute value of an admitted
     value, rounded half-up to the decimals written, equals it; a sign
     written before the number is not read, so `5` and `-5` are each
     supported by a value of 5 or -5. That absolute value may first be
     divided by 10^3, 10^6, 10^9 or 10^12 when the word right after the
     number is `thousand`, `million`, `billion` or `trillion`, in any ASCII
     case. Only one or more spaces (U+0020) may stand between the two,
     counting the space that replaces a bracketed id or a token that joins
     digits with letters or `_`. After any other character, such as a
     no-break space, another Unicode space, a hyphen, a comma or a point, the
     number is compared unscaled. That word must also occur in an admitted
     text. Any other run, such as `5,0000` or `6.0.0`, fails: the smaller
     numbers inside it never support it;
  4. the number words two to twenty, thirty to ninety, hundred, thousand,
     million, billion, trillion, double, twice, triple, doubled, tripled and
     halved count as figures, in any ASCII case, and each must appear as a
     word in an admitted text, so a scale word after a number must too (a
     word is a maximal run of ASCII letters, also inside a token).

  Superscript and circled digits, fractions, Roman numerals and CJK numerals
  are not read as figures. Attribution is checked per conclusion, not per
  sentence: a figure is supported by that conclusion's own values or texts,
  or is an admitted identifier. The rule does not check that a figure is
  correct.
- **Admitted values** of a conclusion: the cited results' values and bounds,
  the change and, when there is one, the percent change of each group of two
  or more results that holds a cited result, and the value of each cited
  premise that is a decimal string.
- **Admitted identifiers:** every supplied result and premise id,
  `run_label`, and `c1` to `c<n>` for the draft's *n* conclusions.
- **Admitted texts** of a conclusion: the cited results' metric, period and
  unit; the cited premises' statement and value; the note of each link whose
  result and premise are both cited; `horizon` and `run_label`.
- The summary is checked with every result, premise and link.

The checked draft is returned as supplied, with `conclusion_id` `c1`, `c2`, and
so on, assigned in order.

## Warnings

Fixed sentences, in this order:

1. `Results without range bounds: [<id>], [<id>].`
2. `Key premise [<id>] has no supplied link and is treated as bearing on every result.` (each)
3. `Premise [<id>] is not linked to any result and is not cited.` (each premise that is not key, has no link and is cited by no conclusion)
4. `Results not covered because of the conclusion cap: [<id>], [<id>].` (`draft` only)
5. `Conclusion <cN> sets the key-dependency flag although no required premise is key.` (`check_draft` only)
6. `Results not cited by any conclusion: [<id>], [<id>].` (`check_draft` only)

## Errors, in check order

```json
{"status": "error", "error": {"code": "<code>", "detail": {"reason": "<reason>", "field": "<path>", "conclusion_index": 0}}}
```

The first failing check returns its code. Code 5 checks the number of
conclusions once. From code 6 on, each rule runs over every conclusion before
the next rule; codes 6 and 11 also check the summary, right after their own
pass over the conclusions.

| # | Code | Reasons |
| --: | :-- | :-- |
| 1 | `INVALID_REQUEST` | `not_an_object`, `unknown_key`, `missing_field`, `wrong_type`, `invalid_value`, `length_out_of_range`, `count_out_of_range`, `duplicate_entry` (a repeat in a cited list), `field_not_allowed` (`draft` with another action) |
| 2 | `DUPLICATE_IDENTIFIER` | `duplicate_entry`: a repeated result id or premise id, an id that is both, or a repeated link pair |
| 3 | `UNKNOWN_REFERENCE` | `unknown_reference`: a link's `output_id` is not a supplied result id, or its `assumption_id` is not a supplied premise id |
| 4 | `OUTPUT_RANGE_INVALID` | `unpaired_bound`, `bound_on_wrong_side` |
| 5 | `DRAFT_TOO_MANY_CONCLUSIONS` | `too_many_conclusions` |
| 6 | `DRAFT_UNKNOWN_REFERENCE` | `unknown_id`, `premise_listed_as_result`, `result_listed_as_premise` |
| 7 | `DRAFT_CITATION_MISMATCH` | `citation_mismatch` |
| 8 | `DRAFT_PREMISE_MISSING` | `premise_missing` |
| 9 | `DRAFT_KEY_FLAG_MISSING` | `key_flag_missing` |
| 10 | `DRAFT_CAVEAT_MISSING` | `caveat_missing` |
| 11 | `DRAFT_UNSUPPORTED_FIGURE` | `non_ascii_digit`, `unsupported_token`, `unsupported_number`, `unsupported_number_word` |
| | `INTERNAL_ERROR` | `internal_error`, with `exception`, the class name of an unexpected fault |

- Code 1 reads the fields in the order of the request table, each object
  completely before the next.
- `field` is a path of names and indexes, such as `outputs[0].lower_bound` or
  `draft.conclusions[1].statement`. For an unknown key it names the object
  that holds the key, never the key; at the top level it is absent.
- `conclusion_index` comes with codes 6 to 11 when the fault lies in one
  conclusion, as its 0-based position. A code 1 fault inside a conclusion
  names it in `field` only, and a fault in the summary has `field`
  `draft.summary` and no index.
- No error carries a draft, and no detail repeats an input value.
