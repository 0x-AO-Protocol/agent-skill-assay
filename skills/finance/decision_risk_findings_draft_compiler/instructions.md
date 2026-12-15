## Skill context: finance/decision_risk_findings_draft_compiler

This skill turns your agent's risk findings for one decision into a checked draft for practitioner review. Your agent identifies the risks and writes each finding; the skill checks the findings against the decision's declared scope and data, computes each finding's financial effect from a cited figure, traces every finding to its sources and assumptions, and marks the result as a draft. It makes no model call and reads only the request. Under the standard profile, on one Python version, identical input returns identical output.

### When to call it

- `scaffold`: the item table (every data item with its reference, `B1`, `B2`, ... for business data and `F1`, `F2`, ... for financial data, and whether its value is numeric and its unit a currency code), the domains and jurisdictions a finding may use, the impact methods, the likelihood bands, the caps and, when the declared domains include `environmental` or `clean_technology`, the six green-technology categories your draft must address.
- `compile`: the draft: your findings with computed impact estimates, the assumptions log, the data lineage, the coverage table, the domains without findings and the conclusion mode, with `document_status: draft` and `review_state: awaiting_practitioner_review`.

Do not call it to identify risks, to judge a likelihood or to advise; those stay with your agent and the practitioner.

### What you supply

- `decision`: `kind` (`investment` or `operational`), `title` (3 to 200 characters) and `summary` (10 to 4000 characters).
- `business_data` and `financial_data`: 1 to 500 items each, with `metric`, `value`, `unit`, optional `period` and `source_ref`. A value is numeric only when the whole value matches `-?(?:0|[1-9][0-9]{0,17})(?:\.[0-9]{1,6})?`; a JSON number is rejected. A unit is a currency code only when the whole unit matches `[A-Z]{3}`.
- `data_sources`: 1 to 200 sources with a unique `source_ref` and a `description`; every item cites one of them.
- `declared_risk_domains` (the whole of each must match `[a-z][a-z0-9_]{2,63}`) and `declared_jurisdictions` (the whole of each must match `[A-Z]{2}`): 1 to 50 each, no repeats.
- `engagement_scope`: `recommendations_permitted` and `scope_reference`.
- For `compile`, `findings` (1 to 100): a unique `risk_label`, a declared `domain` and `jurisdiction`, an optional `green_category`, a `description` (10 to 2000 characters), a `likelihood_band` (`low`, `medium`, `high`), an `impact`, `mitigants` (up to 20), `assumptions` (1 to 5) and optional `cited_item_refs` (up to 20, no repeats).
- The `impact` names an `item_ref` whose value is numeric and whose unit is a currency code, and a `method`: `as_stated` (the absolute value), `share_of` with a `fraction` (a string whose whole value matches `0\.[0-9]{1,4}|1(?:\.0{1,4})?` and is not zero; the absolute value times the fraction) or `difference` with an `item_ref_b` whose value is numeric and whose unit is the same currency code (the absolute difference). Amounts are rounded half up to two decimals.
- For `compile`, when the categories are required: `coverage_exclusions` (up to 6) with a `category` and a `reason` for each category no finding covers. A category is covered by a finding or excluded, never both.
- For `compile`, `recommendations` (up to 50): at least one is refused unless the engagement permits them.

Texts must not be blank, may hold no control character except line feed, and may hold no surrogate code point (U+D800 to U+DFFF).

### The figure rule

Each finding's `description` is read by the figure rule. A figure is supported when it comes from the decision's `title` or `summary`, from the `value`, `metric`, `unit` or `period` of the finding's evidence items (the impact item, `item_ref_b` and the cited items), from the impact amount, the `fraction` or the fraction times 100, or when the whole word is an item reference, a `source_ref`, a `risk_label` or a declared domain; inside a longer word, an identifier supports only a lone token as below. Those texts are read by the same steps, except that the decimal-digit check below applies to the description only.

- A decimal digit other than `0`-`9` in the description fails, even when an admitted text holds it. The rest is read in words: runs of ASCII letters, digits and `_` joined by `-`, `.` and `,`; a run of `-`, `.` and `,` that no ASCII letter, digit or `_` follows ends the word (`8,000.` reads as `8,000`). First, a `.` that directly precedes a digit and directly follows no ASCII letter, digit or `_` is read as `0.` (`.5` is 0.5).
- Numbers: with commas, a first group of one to three digits, then groups of a comma and three digits; without commas, any digit run; either with at most one decimal part. `375,000`, `375000` and `375000.00` are equal; a sign is not part of a number. Dates are `YYYY-MM-DD`.
- A word that is not an identifier, a date or a number is read in pieces split at `-` (`1,500-2,000` holds 1,500 and 2,000); a comma or point next to that `-` stays in its piece (`5.-6` holds `5.` and 6).
- A piece made only of digits, commas and points that is not a number of these forms (`5,0000`, `6.0.0`, `5,,000`) is supported only when an admitted text holds the same run whole, not inside a longer one; its parts never support it.
- A piece with an ASCII letter or `_` is split into tokens at each run of `.` and `,`; two neighbouring tokens are joined when a digit ends the first and a digit begins the second. Joined tokens of digits only are one run (`approx.5,0000` holds `5,0000`; `No.1,500` holds 1,500). Joined tokens that include a token with an ASCII letter or `_` are one figure, so a run joined to such a token is read with it (`v6.0.0`, `1.5M`, `FY2027,000`), supported only when it appears whole in an admitted text. Tokens that are not joined are read apart (`Q1,Q2` holds `Q1` and `Q2`).
- A lone token that joins a digit with an ASCII letter or `_` (such as `Q4`, `5M`, `FY2027`) must equal an identifier or a token of an admitted text, also one inside a longer figure (an admitted `v6.0.0` supports `v6`, but neither `0` nor `6.0.0`).
- The English number words `two` to `twenty`, the tens, `hundred`, `thousand`, `million`, `billion`, `trillion`, `double`, `twice`, `triple`, `doubled`, `tripled` and `halved`, folded on ASCII letters only, must be tokens of an admitted text.
- Superscript and circled digits, fractions, Roman numerals and CJK numerals are not read as figures.
- For each figure of these forms, the rule checks that it has a source in the request, not which statement it came from and not that it is correct.
- Assumptions, mitigants, recommendations and exclusion reasons are not read by the rule; the skill checks their presence, structure and caps only.

### Errors

An error returns `{"status": "error", "error": {"code", "detail"}}` and no draft. With a code from the error registry, the detail carries `reason`, `path` and, for a size cap, `limit`, or, for coverage, the `category`; it never repeats your text. The fault code `INTERNAL_ERROR` is not a contract violation; its `detail` holds only `reason` and `exception`. An unexpected internal fault returns it, with the reason `internal_error` and the exception class name.

The checks run in this order, and the first failure is returned:

1. the request is an object; 2. `action`; 3. no unknown top-level key; 4. required fields, then top-level types; 5. list caps; 6. every field's shape, pattern, enum, range and text cap (checks 1 to 6 return `INVALID_REQUEST`); 7. no repeat within its own list: a `source_ref` among the sources, a domain or a jurisdiction among the declared ones, a `risk_label` among the findings, a category among the exclusions, or a cited reference within a finding (`DUPLICATE_KEY`); 8. every item's source is catalogued, business data first (`UNKNOWN_SOURCE`); 9. `findings`, `coverage_exclusions` and `recommendations` only with `compile`, and `coverage_exclusions` only when the categories are required (`INVALID_REQUEST`, reason `field_not_allowed`); 10. each finding in order: a declared domain (`DOMAIN_OUT_OF_SCOPE`), a declared jurisdiction (`JURISDICTION_OUT_OF_SCOPE`), known item references (`UNKNOWN_ITEM_REF`), a computable impact (`IMPACT_NOT_COMPUTABLE`); 11. with `compile`, each category in fixed order: covered and excluded, then neither (`COVERAGE_INCOMPLETE`); 12. recommendations permitted (`RECOMMENDATIONS_NOT_PERMITTED`); 13. the figure rule, finding by finding (`UNSUPPORTED_FIGURE`).
