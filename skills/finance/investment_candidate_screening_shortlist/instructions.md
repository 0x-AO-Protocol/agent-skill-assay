# Investment Candidate Screening Shortlist

`finance/investment_candidate_screening_shortlist` screens a batch of candidate
company and asset records against a practice's focus and exclusion rules and
orders the eligible ones into a shortlist that awaits a practitioner's
approval. An asset's condition is evaluated from its recorded attributes only;
nothing is inspected, and no sentence the skill writes says or implies that
anything was. A recorded condition value can appear in a placement reason as
supplied, in the record's own words.

One call does all of this:

- checks the request form, then the repeats (checks 1 and 2 below);
- sets aside every candidate outside the allowed segments, then outside the
  allowed sectors, then every candidate caught by the first exclusion rule that
  fires, recording the test it failed;
- orders the remaining (eligible) candidates by the ranking priorities, each
  with an explicit direction, comparing the decimal values exactly;
- cuts the ordered list at `shortlist_size`, failing closed when the cut falls
  between candidates that are equal on every priority;
- writes a placement reason for each shortlisted candidate and a summary, from
  fixed sentence templates.

Every completed result carries `approval_status: awaiting_practitioner_approval`
and `inspection_scope: records_only`. `execute()` makes no model call and uses
no network, clock, file or environment. Identical requests return identical
output.

## When not to use

- Judging the physical state of a site or facility: the skill reports what
  the records say and nothing more.
- Reaching a final investment decision: the shortlist is a proposal for a
  practitioner to approve or reject.
- Records without a segment, a sector or the attributes the rules name,
  eligible records without the financial attributes the priorities name, or
  unstructured narrative material.

## What the caller owns

- The records. They arrive structured and current; the skill does not gather,
  verify or enrich them.
- The criteria: the focus, the exclusion rules, the ranking priorities with
  their directions, and which attributes record an asset's condition.
- The choice. A practitioner approves or rejects the shortlist before any
  candidate advances.
- Any physical evaluation, which stays outside the skill.

## Request

| Field | Required | Rule |
| :-- | :-- | :-- |
| `practice_criteria.allowed_segments` | yes | 1 to 100 texts of 1 to 64 characters, no repeats |
| `practice_criteria.allowed_sectors` | yes | 1 to 100 texts of 1 to 64 characters, no repeats |
| `practice_criteria.condition_attributes` | no | 0 to 20 attribute names, no repeats |
| `exclusion_rules` | yes | 0 to 50 rules, applied in order |
| `exclusion_rules[].rule_id` | yes | `[a-z0-9_]{1,40}`, no repeats |
| `exclusion_rules[].attribute` | yes | `segment`, `sector`, `kind`, or a descriptive or financial attribute name; not `candidate_label` |
| `exclusion_rules[].condition` | yes | `in_list`, `not_in_list`, `below_threshold` or `above_threshold` |
| `exclusion_rules[].values` | with `in_list` and `not_in_list` only | 1 to 100 texts, no repeats |
| `exclusion_rules[].threshold` | with `below_threshold` and `above_threshold` only | decimal string |
| `candidates` | yes | 1 to 500 records |
| `candidates[].candidate_label` | yes | `[a-z0-9_]{1,64}`, no repeats |
| `candidates[].kind` | yes | `company` or `asset` |
| `candidates[].segment`, `.sector` | yes | texts of 1 to 64 characters |
| `candidates[].descriptive_attributes` | no | 0 to 50 of `{name, value}`, the value a text of 0 to 256 characters |
| `candidates[].financial_attributes` | yes | 1 to 50 of `{name, value}`, the value a decimal string |
| `ranking_priorities` | when two or more candidates are eligible | 0 to 20 of `{attribute, direction}`, direction `higher_first` or `lower_first`, attributes not repeated |
| `shortlist_size` | yes | JSON integer written without a fraction or an exponent, from 1 to 50 |

- Each quoted pattern is the one the code compiles, applied with ASCII rules,
  and the whole value must match.
- An attribute name matches `[a-z][a-z0-9_]{0,63}`. Within one candidate the
  names are distinct across both lists, and none is `segment`, `sector`,
  `kind` or `candidate_label`.
- A decimal string matches `-?(?:0|[1-9][0-9]{0,14})(?:\.[0-9]{1,6})?`: ASCII
  digits only, no exponent, no separator, no surrounding space. JSON numbers
  are rejected, so no binary floating-point value is read.
- A text holds no control character (U+0000 to U+001F and U+007F to U+009F,
  so no line feed and no carriage return) and no lone surrogate. Other
  characters, such as the no-break space and the line and paragraph separators
  U+2028 and U+2029, are ordinary content. Lengths count code points.
- Segments, sectors and list values match exactly and case-sensitively.
- Unknown keys are rejected at every level.

## Checks, in order

The first failing check returns its code, and nothing after it is computed.

1. **Request form** (`INVALID_REQUEST`), field by field in the order of the
   table above, each object completely before the next.
2. **Repeats** (`DUPLICATE_IDENTIFIER`), each compared only within its own
   list or the scope in parentheses: allowed segments, allowed sectors,
   condition attributes, then rule by rule its id (among the rule ids) and its
   values (within that rule), then candidate by candidate its label (among the
   labels) and its attribute names (within that candidate, across both lists),
   then the priority attributes.
3. **Rule attributes**, for each rule in order and each candidate in order,
   including candidates that the focus would set aside: `ATTRIBUTE_MISSING`
   when the candidate does not carry the rule's attribute, then
   `RULE_TYPE_MISMATCH` when a threshold rule meets a text value or a list rule
   meets a number.
4. **Screening** (no error): each candidate in input order is set aside when
   its segment is not allowed, else when its sector is not allowed, else by the
   first rule that fires.
5. **Ordering** (`ORDERING_UNJUSTIFIED`): two or more candidates are eligible
   and no ranking priority is supplied.
6. **Priority attributes**, for each priority in order and each eligible
   candidate in order: `ATTRIBUTE_MISSING`, then `RULE_TYPE_MISMATCH` when the
   attribute is not a financial attribute (`segment`, `sector`, `kind` and
   descriptive attributes are text).
7. **The cut** (`TIE_AT_CUTOFF`): the last shortlisted candidate is equal on
   every priority to the next eligible one.

## Screening

| Condition | Sets the candidate aside when |
| :-- | :-- |
| `in_list` | the text value is in `values` |
| `not_in_list` | the text value is not in `values` |
| `below_threshold` | the number is less than `threshold` |
| `above_threshold` | the number is greater than `threshold` |

Thresholds are strict: a value equal to the threshold does not fire. Each
`excluded` entry holds `failed_attribute`, `failed_condition`, `rule_id`,
`screen` and `observed_value` (the candidate's value as supplied). A
candidate outside the focus has `rule_id` and `screen` `practice_focus` and
the condition `not_in_list`. A rule's `screen` is `condition_rule` when its
attribute is one of `condition_attributes`, otherwise `exclusion_rule`.

## Ordering

- The sort key is the priority values in priority order, compared as decimals:
  descending for `higher_first`, ascending for `lower_first`. Candidates with
  equal keys keep their input order. `2`, `2.0` and `2.00` are equal.
- A candidate's rank is 1 plus the number of eligible candidates with a
  strictly better key, so tied candidates share a rank.
- The shortlist is the first `shortlist_size` eligible candidates;
  `not_shortlisted` lists the rest with their ranks. A tie inside the
  shortlist is allowed.
- With one eligible candidate no priority is needed; with none, the shortlist
  is empty and the run still completes.

## Placement reason

Each `ranking_reason` joins these sentences with one space:

1. `Rank <r> of <n> eligible candidate(s).`
2. `Inside the practice focus (segment <segment>; sector <sector>); exclusion rules passed: <k> of <k>.`,
   or, with no rules, `Inside the practice focus (segment <segment>; sector <sector>); no exclusion rules were configured.`
3. When priorities are supplied:
   `Ordered by <a1> (higher first), then <a2> (lower first); values: <a1> <v1>, <a2> <v2>.`
4. The first that applies:
   - `Only eligible candidate; no ordering was needed.`
   - `Tied with <label>, <label> on every priority; listed in input order.`
   - `Placed above <label> on <attribute>: <value> vs <other value>.` (the
     next eligible candidate, which may lie beyond the cut, on the first
     priority where the two differ)
   - `Lowest-placed eligible candidate.`
5. For an asset only, one of:
   - `Recorded condition: <attribute> <value>; <attribute> <value>.` for the
     designated condition attributes the asset carries, in the order of
     `condition_attributes`, at most five; a text value longer than 40
     characters is shown as `<attribute> (text on record)`;
   - `No designated condition attribute is recorded for this asset; condition was not assessed.`
     when condition attributes are designated but the asset carries none;
   - `No condition attributes were designated; condition was not assessed.`
     when `condition_attributes` is absent or empty.

In the ordering sentence, the `Tied with` sentence and the summary's ordering
phrase, a list of more than three names, values or labels shows the first
three and then `and <m> more`, after a comma, as the last item:
`Ordered by a1 (higher first), then a2 (higher first), then a3 (lower first), and 2 more; values: a1 4, a2 7, a3 1, and 2 more.`
and `Tied with c1, c2, c3, and 4 more on every priority; listed in input order.`

`segment`, `sector` and `kind` count as attributes of every candidate, so they
may be designated as condition attributes; `candidate_label` is not an
attribute.

The direction of a priority after the third is only in the request. The data
fields hold in full every value and label that the sentences shorten:

- `ranking_values`: every priority with the candidate's value as supplied;
- `deciding_comparison`: the comparison of a `Placed above` sentence, as
  `{compared_with, attribute, value, other_value}`, and `null` otherwise;
- `tied_with`: every other eligible candidate equal on every priority, in input
  order;
- `condition_values`: for an asset, every designated condition attribute it
  carries, in the order of `condition_attributes`, with its value as supplied;
  `[]` for a company.

A reason is at most 2,000 characters and the summary at most 1,500, at every
input size the request rules allow.

## Summary

```
<N> candidate record(s) screened: <a> set aside by the practice focus, <b> by exclusion rules (<c> of them on condition attributes); <e> eligible, <ordering>; <s> shortlisted and awaiting practitioner approval. Only the supplied records were used; no physical inspection was performed or inferred.
```

`<ordering>` is `ordered by <a1> (<direction>), then <a2> (<direction>)`, or
`ordering not needed` when fewer than two candidates are eligible.

## Output

```json
{
  "status": "completed",
  "approval_status": "awaiting_practitioner_approval",
  "inspection_scope": "records_only",
  "shortlist": [
    {
      "candidate_label": "c_northway", "kind": "company", "segment": "mid_market", "sector": "logistics",
      "rank": 1,
      "ranking_reason": "Rank 1 of 3 eligible candidate(s). Inside the practice focus (segment mid_market; sector logistics); exclusion rules passed: 1 of 1. Ordered by revenue_growth_pct (higher first), then net_debt_to_ebitda (lower first); values: revenue_growth_pct 11.2, net_debt_to_ebitda 2.1. Placed above c_brightline on revenue_growth_pct: 11.2 vs 9.6.",
      "ranking_values": [{"attribute": "revenue_growth_pct", "value": "11.2"}, {"attribute": "net_debt_to_ebitda", "value": "2.1"}],
      "deciding_comparison": {"compared_with": "c_brightline", "attribute": "revenue_growth_pct", "value": "11.2", "other_value": "9.6"},
      "tied_with": [],
      "condition_values": []
    }
  ],
  "not_shortlisted": [{"candidate_label": "c_marden", "rank": 3}],
  "excluded": [
    {"candidate_label": "c_harlow", "failed_attribute": "net_debt_to_ebitda", "failed_condition": "above_threshold",
     "rule_id": "max_leverage", "screen": "exclusion_rule", "observed_value": "4.2"}
  ],
  "summary": "5 candidate record(s) screened: ..."
}
```

## Errors

```json
{"status": "error", "error": {"code": "<code>", "detail": {"reason": "<reason>", "field": "<path>", "candidate_index": 0, "rule_index": 0}}}
```

| Code | Reasons |
| :-- | :-- |
| `INVALID_REQUEST` | `not_an_object`, `unknown_key`, `missing_field`, `wrong_type`, `invalid_value`, `length_out_of_range`, `count_out_of_range`, `reserved_name`, `field_not_allowed` |
| `DUPLICATE_IDENTIFIER` | `duplicate_entry` |
| `ATTRIBUTE_MISSING` | `attribute_missing` |
| `RULE_TYPE_MISMATCH` | `threshold_on_text`, `list_on_number`, `priority_not_numeric` |
| `ORDERING_UNJUSTIFIED` | `no_ranking_priorities` |
| `TIE_AT_CUTOFF` | `tie_at_cutoff` |
| `INTERNAL_ERROR` | `internal_error`, with `exception`, the class name of an unexpected fault |

- `field` is a path of names and indexes, such as `candidates[3].segment` or
  `exclusion_rules[0].attribute`. For an unknown key it names the object that
  holds the key, never the key; at the top level it is absent. A repeat is
  reported at its second occurrence.
- `candidate_index` is the 0-based position in the request's `candidates` of
  the candidate a rule or priority check failed on (`ATTRIBUTE_MISSING`,
  `RULE_TYPE_MISMATCH`), or, for `TIE_AT_CUTOFF`, of the first candidate
  beyond the cut. `rule_index` is the 0-based position in `exclusion_rules` of
  the rule, and comes only with a rule's checks. Every other error carries
  neither index: a fault in a candidate's form or a repeated label names the
  candidate in `field` only.
- No error carries a shortlist, and no detail repeats an input value.
