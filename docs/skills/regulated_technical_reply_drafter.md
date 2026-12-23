# Regulated Technical Reply Drafter

**Domain:** `compliance`
**Skill ID:** `compliance/regulated_technical_reply_drafter`
**Issuer:** [@mrmasa88](https://github.com/mrmasa88) ([AO](https://github.com/0x-AO-Protocol)) · **Project contact:** m@orblabs.ch
<!-- skill-doc-meta:begin -->
**Version**: `0.1.0`
<!-- skill-doc-meta:end -->
**Maturity:** Provisional — available for evaluation; interfaces or behavior may change in a compatible or documented breaking release.
**Recommended install:** `pip install "agent-skill-assay[compliance_regulated_technical_reply_drafter]"`. See [Install extras](../usage/install_extras.md).

[Skill Library](README.md) · [Testing](../TESTING.md)

Build the scaffold of a technical reply to a customer question from declared supplier notes, regulatory references and authorized commercial wording, check the statements that the caller's agent writes into it, and assemble the reply for the operator's approval.

The skill takes a request type, a customer question with its declared depth, declared use case, vertical or product identifiers, an operator profile, supplier notes, regulatory references and authorized commercial wording. With `scaffold` it selects the applicable references and, with `product_recommendation`, the recommended and excluded products, then the sources each section may cite and the admitted wording, flags escalation when the question is deeper than the operator's level, and returns the scaffold that the caller's agent fills. With `check_draft` it checks the caller's draft against that scaffold, assembles the reply text by a fixed template, computes the reply's reference and reports whether the operator approved that exact text.

The skill is deterministic and makes no model call. It writes no statement of the reply and sends nothing: the caller's agent writes every statement, and the caller sends the reply once the operator has approved it.

## Commitments

1. The caller's agent writes every factual statement of the reply; the skill checks each statement before it assembles the reply from the checked statements, the selected authorized wording and the required caveats by a fixed template.
2. A recognized number in a statement passes only when its value equals a figure value or a number in a title of a source cited for that statement.
3. Authorized commercial wording reaches the reply word for word and only for an admitted product, and a statement that holds one of the nine listed currency signs fails.
4. The reply is marked ready to send only when the operator's recorded approval names the reference of this exact reply text and approves it; the skill sends nothing.

## When to call it

- `scaffold`: select the references, products, notes and admitted wording by the declared identifiers, compare the question's depth with the operator's level, and return the scaffold that the caller's agent fills.
- `check_draft`: repeat the same selection, check the caller's draft against the scaffold, assemble the reply text, compute its reference and report its approval state.

Do not call it to write the statements of a reply, to judge whether a figure is correct or a statement says what its source says, to set prices or terms, or to send a reply: those steps stay with the caller's agent and the operator.

## What the caller does

- Writes each statement of the draft with the sources it cites (`draft.sections[].statements[]`).
- Turns the customer's described application into declared identifiers (`use_case`, `vertical`, `product_id`) and the question's depth into a value of the depth scale (`customer_question.depth`).
- Gathers the supplier notes, regulatory references and authorized commercial wording into the request.
- Chooses which admitted wording the reply carries (`draft.term_ids`).
- Has the operator review `draft_text`, records the operator's decision as `approval`, and sends the reply when `send_ready` is true.
- Contacts the specialist named by `escalation.specialist_ref` when `escalation.required` is true.

## Request

The request is one JSON object; an unknown key is refused at every level. Every scalar is a JSON string; a number, a boolean or null in any field has the wrong type. The forms of an identifier, a figure value and a draft reference are matched against the whole string in ASCII, so a trailing line feed fails.

- `action`: Required; `scaffold` or `check_draft`.
- `request_type`: Required; `product_recommendation` or `efficiency_explanation`.
- `customer_question`: Required; an object with exactly the keys `question_id` (an identifier), `text` (a question text: checked, not read for meaning and not returned) and `depth` (a depth: the technical depth the question asks for).
- `use_case`: Required with `product_recommendation` and optional with `efficiency_explanation`; an identifier of the declared use case.
- `vertical`: Optional; an identifier of the declared vertical.
- `product_id`: Required with `efficiency_explanation` and refused with `product_recommendation`; an identifier of the product to explain.
- `operator_profile`: Required; an object with the keys `operator_id` (an identifier), `max_depth` (a depth: the operator's configured level) and, optionally, `specialist_ref` (an identifier of the specialist to involve on escalation), and no other key.
- `product_notes`: Required; a list of 1 to 50 supplier notes, each with exactly the keys `note_id` (an identifier, unique among the notes and the references together), `product_id` (an identifier; several notes may describe one product), `title` (a title), `use_cases` (a list of 1 to 20 identifiers, unique within the list), `complies_with` (a list of 0 to 20 identifiers, unique within the list: the references with which the note declares compliance) and `figures` (a list of 0 to 20 figures).
- `compliance_references`: Required; a list of 0 to 50 regulatory references, each with exactly the keys `reference_id` (an identifier, unique among the notes and the references together), `title` (a title), `use_cases` (a list of 1 to 20 identifiers, unique within the list), `verticals` (a list of 0 to 20 identifiers, unique within the list; an empty list means the reference applies in every vertical) and `figures` (a list of 0 to 20 figures).
- `authorized_terms`: Required; a list of 0 to 50 items of authorized commercial wording, each with exactly the keys `term_id` (an identifier, unique among the terms), `product_id` (an identifier of the product of at least one note) and `wording` (a wording).
- `draft`: Required with `check_draft` and refused with `scaffold`; the caller's draft, an object as stated under The draft.
- `approval`: Optional with `check_draft` and refused with `scaffold`; an object with exactly the keys `draft_reference` (a draft reference), `decision` (`approve` or `reject`) and `approver_ref` (an identifier).

## Value forms

- An identifier is 1 to 64 characters: groups of ASCII letters, digits and `_`, joined by single hyphens.
- A figure value is an integer part, `0` or one to twelve digits with no leading zero, optionally followed by a point and one to six digits.
- A unit is one of `W`, `kW`, `kWh`, `kWh_per_year`, `dB`, `index`, `percent`, `kg`, `kg_co2e`, `kg_co2e_per_year`, `m3_per_h`, `bar`, `degC`, `years` and `count`; the list holds no currency.
- A figure is an object with exactly the keys `figure_id` (an identifier, unique within its source), `value` (a figure value) and `unit` (a unit).
- A depth is `basic`, `intermediate`, `advanced` or `expert`, ranked 1 to 4 in that order.
- A question text is 1 to 2000 code points, not made only of U+0020 spaces and line feeds, with no control character other than line feed (U+0000 to U+0009, U+000B to U+001F and U+007F to U+009F are refused) and no unpaired surrogate.
- A title is 1 to 200 code points, not made only of U+0020 spaces, with no control character (U+0000 to U+001F and U+007F to U+009F, line feed included), no unpaired surrogate, no `[` or `]`, and no decimal digit other than `0` to `9`: no character other than `0` to `9` for which Python's `str.isdecimal()` is true, by the Unicode database of the Python version that runs the skill.
- A wording has the form of a title, with 1 to 500 code points.
- A draft reference is `RD-` followed by 16 lowercase hexadecimal digits.

## The draft

- `sections`: Required; one object per scaffold section, in the scaffold's order, each with exactly the keys `section_id` (1 to 64 code points: the section's identifier in the scaffold) and `statements` (a list of statements, from the section's `min_statements` to its `max_statements`).
- `term_ids`: Optional; a list of 0 to 6 strings, each 1 to 64 code points, unique within the list: the admitted terms the reply carries; absent means an empty list.
- A statement is an object with exactly the keys `text` (1 to 300 code points, not made only of U+0020 spaces, with no control character (U+0000 to U+001F and U+007F to U+009F, line feed included), no unpaired surrogate and no `[` or `]`; a decimal digit other than `0` to `9` is left to the figure rule) and `cites` (a list of 1 to 6 strings, each 1 to 64 code points, unique within the list: the sources the statement relies on).
- A draft holds at most 3 sections, 6 statements in a section, 6 cites in a statement, 300 code points in a statement text and 6 term identifiers, and at most 64 code points in a section identifier, a cite and a term identifier: at most 18 statements and 5,400 code points of statement text. A larger draft fails with `DRAFT_TOO_LARGE` before any other check of the draft.

## The selection

- A reference is in scope when `use_case` is absent or is in the reference's `use_cases`, and the reference's `verticals` is empty or holds `vertical`. Without `vertical`, a reference with a non-empty `verticals` list is out of scope.
- With `product_recommendation`, the applicable references are the references in scope. A product's fitting notes are its notes whose `use_cases` hold `use_case`; a candidate product has at least one fitting note, and its declared compliance is the union of the `complies_with` lists of its fitting notes.
- A candidate product is recommended when its declared compliance holds every applicable reference; any other candidate is excluded, with the applicable references it lacks. The selected notes are the fitting notes of the recommended products, by product, then by note identifier.
- With `efficiency_explanation`, the product's notes are the notes whose `product_id` is `product_id`, and the applicable references are the references in scope with which at least one of the product's notes declares compliance; there may be none. No product is recommended or excluded.
- Identifiers are ordered by ascending code points; the applicable references, the products and the notes of each product are listed in this order.
- The question is escalated when the rank of `customer_question.depth` is greater than the rank of `operator_profile.max_depth`; a question at the operator's level is not escalated.
- The admitted products are the recommended products, with `product_recommendation`, or `product_id`, with `efficiency_explanation`. The admitted terms are the authorized terms of the admitted products, in input order.

## Scaffold sections

- With `product_recommendation`, the sections are `answer` (heading `Answer`, 1 to 3 statements, citing the selected notes, then the applicable references), `product_facts` (heading `Recommended products`, 1 to 6 statements, citing the selected notes) and `regulatory_basis` (heading `Regulatory basis`, 1 to 6 statements, citing the applicable references).
- With `efficiency_explanation`, the sections are `answer` (heading `Answer`, 1 to 3 statements), `energy_performance` (heading `Energy performance`, 1 to 6 statements) and `environmental_footprint` (heading `Environmental footprint`, 1 to 6 statements), each citing the product's notes, then the applicable references.
- A statement may cite only the sources its section allows, as listed in the scaffold's `allowed_sources`.

## The reply

- A statement text is the one factual slot of the reply, and statement texts are the only texts the figure rule checks; it reads the cited titles to give what a statement may match.
- The header lines, the section headings, the labels `Commercial terms` and `Notes`, the `[src:...]` and `[term:...]` markers and `fit_summary` hold identifiers of the request and fixed words; a term line holds an authorized wording, and a caveat line a fixed caveat. None of them is read under the figure rule.
- A term line carries the wording of an admitted term that the draft selects, copied word for word as authorized for an admitted product.

## Caveats

The reply carries these fixed caveats, in this order, each when its condition holds, and the scaffold lists the same texts as `required_caveats`:

1. Each recognized number in a statement matches a figure value or a number in a title from a source cited for that statement. Recognized number words match words in those titles. Under the figure rule, mixed tokens containing digits may match a cited title or an eligible identifier supplied in the request. The operator reviews attribution, accuracy, units and meaning before sending.
2. This recommendation covers the stated use case and the regulations cited in this reply.
3. A specialist will follow up on the technical depth of this question.

The first caveat is in every scaffold and every reply; the second with `product_recommendation`; the third when the question is escalated.

## Templates

- `fit_summary` is `The supplier notes of {product_id} declare compliance with every reference that applies to use case {use_case}: {references}.`, where `{references}` is the applicable references joined by `, `.
- `draft_text` is these lines, joined by a line feed with none at the end: `Question {question_id}`; `Request type: {request_type}`; `Use case: {use_case}` when `use_case` is supplied; `Vertical: {vertical}` when `vertical` is supplied; `Product: {product_id}` with `efficiency_explanation`; for each section, in scaffold order, an empty line, the section's heading and one line per statement, in order, `- {text}` followed, for each entry of its `cites` in order, by ` [src:{source_id}]`; when `draft.term_ids` is not empty, an empty line, `Commercial terms` and one line per term identifier, in draft order, `- {wording} [term:{term_id}]`; and an empty line, `Notes` and one line per required caveat, in order, `- {caveat}`.

## The figure rule

- Each statement text is read against the sources its `cites` names, taken together: the titles of those sources, the values of their figures, and the identifiers of the request. The sources are not told apart figure by figure.
- The admitted identifiers are `question_id`, `operator_id`, `specialist_ref`, `use_case`, `vertical` and `product_id`, and every `note_id`, `product_id`, `reference_id`, `term_id`, `figure_id`, `use_cases` entry, `verticals` entry and `complies_with` entry of the lists.
- Numbers pass by value, against the figure values and the numbers of the cited titles; number words pass against the words of the cited titles; a word that is neither a recognized number nor a listed number word, holds an ASCII letter or `_` and equals an admitted identifier passes whole; mixed tokens and other chains of tokens pass against the cited titles, and a mixed token of a chain of one also against an admitted identifier, so it may pass on a request identifier alone.
- A text is read in three steps, and the first figure that does not pass fails the request with `UNSUPPORTED_FIGURE`.
- Step 1: a character other than `0` to `9` for which Python's `str.isdecimal()` is true, by the Unicode database of the Python version that runs the skill, fails with `non_ascii_digit`.
- Step 2: the text is read left to right in words. First, each `.` that directly precedes a digit and directly follows no character of `[A-Za-z0-9_]` is read as `0.`, so `.5` is the number 0.5. A word is a maximal match of `[A-Za-z0-9_]+([-.,]+[A-Za-z0-9_]+)*`, so a word ends with a letter, a digit or `_`, and a mark after it, such as a closing `.` or `,`, is not part of it.
- Step 2, numbers: a word that matches `[0-9]{1,3}(,[0-9]{3})+(\.[0-9]+)?` or `[0-9]+(\.[0-9]+)?` is a recognized number. It passes only when its value equals a figure value of a cited source or the value of a number in a cited title, and otherwise fails with `unsupported_number`. An identifier never supports a word that is a recognized number.
- Step 2, number words: a word that is a listed number word, compared with ASCII case folding, passes only when the same word is a token of a cited title, and otherwise fails with `unsupported_number_word`. An identifier never supports a word that is a listed number word.
- Step 2, identifiers: only then does a word equal to an admitted identifier pass, and only when the word holds at least one ASCII letter or `_`. Such a word passes whole and is not read by step 3, so what step 3 would read in it as a recognized number or a listed number word, such as `36` in `FY2027-36` or `five` in `twenty-five`, is not checked against the cited sources. Any other word, such as one made only of digits, hyphens, commas and points, is read by step 3.
- Step 3: the word is split at `-` into parts, read in order; an empty part is skipped. A part made only of digits, commas and points is read whole: when it matches a number pattern of step 2, it is a recognized number and passes by value only; otherwise it fails with `unsupported_number`, even when a cited title holds it.
- Step 3, tokens: any other part is split at each run of `.` and `,` into tokens, read in order; an empty token is skipped. Two neighbouring tokens are linked when the first ends with a digit and the second begins with one; a maximal sequence of linked tokens, with the runs of `.` and `,` between them, is a chain, and a token linked to no other is a chain of one.
- Step 3, chains: a chain whose tokens are all digits is read whole as a part made only of digits, commas and points, under the same rule. Any other chain of two or more tokens passes when it equals a part of a cited title, and otherwise fails with `unsupported_token`.
- So `5,0000`, `1,0000`, `6.0.0` and `12.50.00` are not read as smaller numbers, also after a letter, as in `approx.5,0000`, `v6.0.0` or `FY2027,000`, or with a doubled separator, as in `5,,000`; `No.1,500` holds the number 1,500, `Q1,Q2` holds the tokens `Q1` and `Q2`, and `1,500-2,000` holds the numbers 1,500 and 2,000.
- Step 3, mixed tokens: a token of a chain of one that holds a digit and an ASCII letter or `_`, such as `5M`, `3x`, `Q4`, `FY2027`, `48200units` or `8e3`, passes when it equals an admitted identifier or a token of a cited title, and otherwise fails with `unsupported_token`.
- Step 3, number words: a token that is a listed number word passes when the same word is a token of a cited title, both compared with ASCII case folding, and otherwise fails with `unsupported_number_word`. Other tokens hold no figure.
- A numeric compound such as `2027-01` holds no letter or `_`, so it is read by step 3: each of its number parts, here `2027` and `01`, is a recognized number that must pass by value, and a request identifier equal to `2027-01` does not admit it.
- The listed number words are `two`, `three`, `four`, `five`, `six`, `seven`, `eight`, `nine`, `ten`, `eleven`, `twelve`, `thirteen`, `fourteen`, `fifteen`, `sixteen`, `seventeen`, `eighteen`, `nineteen`, `twenty`, `thirty`, `forty`, `fifty`, `sixty`, `seventy`, `eighty`, `ninety`, `hundred`, `thousand`, `million`, `billion`, `trillion`, `double`, `twice`, `triple`, `doubled`, `tripled` and `halved`, matched as whole tokens with ASCII case folding.
- The cited titles are read by steps 2 and 3 to give their numbers, parts and tokens. Two numbers have equal values when their canonical forms are equal: commas removed, leading zeros of the integer part dropped (one `0` kept), trailing zeros of the fraction dropped, and a point with no digit after it dropped, so `1,500`, `1500` and `1500.00` are equal, and so are `0.20` and `0.2`. A figure value is compared by its canonical form, and a sign is not part of a number.
- Superscript and circled digits, fraction forms, Roman numerals and CJK numerals fall outside the figure rule.
- The sections are read in order, and the statements of a section in order.

## Currency signs

- A statement text that holds any of these nine signs fails with `UNAUTHORIZED_TERM` and the reason `currency_sign`: `$` (U+0024), the cent sign (U+00A2), the pound sign (U+00A3), the currency sign (U+00A4), the yen sign (U+00A5), the won sign (U+20A9), the euro sign (U+20AC), the Indian rupee sign (U+20B9) and the ruble sign (U+20BD). The check covers these nine signs and no other.

## The approval

- Without `approval`, `approval_state` is `pending_operator_approval`, `approver_ref` is null and `send_ready` is false.
- With an approval whose `draft_reference` equals the computed `draft_reference`, `decision` `approve` gives `approval_state` `approved`, the approval's `approver_ref` and `send_ready` true, and `decision` `reject` gives `approval_state` `rejected`, the approval's `approver_ref` and `send_ready` false.
- An approval whose `draft_reference` differs from the computed one fails with `APPROVAL_MISMATCH`, whatever its decision.
- `send_ready` true tells the caller that the operator approved this exact reply text; the skill sends nothing.

## Result

A completed result holds these fields, in this order; a `scaffold` result holds the first nine, and a `check_draft` result the first eight and the last seven:

- `status`: `completed`; an error envelope has `error` instead.
- `action`: the request's `action`.
- `request_type`: the request's `request_type`.
- `question_id`: `customer_question.question_id`.
- `applicable_references`: the applicable references, in identifier order.
- `recommended_products`: with `product_recommendation`, one object per recommended product, in product order, with `product_id`, `note_ids` (its fitting notes, in identifier order), `regulatory_basis` (the applicable references) and `fit_summary` (as under Templates); with `efficiency_explanation`, an empty list.
- `excluded_products`: with `product_recommendation`, one object per excluded candidate, in product order, with `product_id` and `missing_references` (the applicable references it lacks, in identifier order); with `efficiency_explanation`, an empty list.
- `escalation`: an object with `required` (true when the question is escalated, otherwise false), `reason` (`question_depth_above_operator_level` when required, otherwise null), `question_depth` (`customer_question.depth`), `operator_max_depth` (`operator_profile.max_depth`) and `specialist_ref` (the profile's value, or null when it is absent).
- `scaffold`: with `scaffold` only; an object with `sections` (one object per section of the request type, in order, with `section_id`, `heading`, `min_statements`, `max_statements` and `allowed_sources`), `caps` (`statement_text` 300, `cites_per_statement` 6, `term_ids` 6 and `identifier_length` 64), `sources` (the allowed sources of the `answer` section, in its order, each with `source_id`, `source_type` (`supplier_note` or `regulatory_reference`), `product_id` (null for a reference), `title` and `figures` as supplied), `term_options` (the admitted terms, with `term_id`, `product_id` and `wording`) and `required_caveats` (the caveat texts that apply, in order).
- `cited_sources`: with `check_draft` only; one object per source the draft cites, in order of first citation (sections, statements and cites in order), with `source_id`, `source_type`, `title` and `supports` (the locators of the statements that cite it, in reading order; a locator is the section identifier, `/` and the statement's position in its section, from 1).
- `selected_terms`: with `check_draft` only; one object per `draft.term_ids` entry, in draft order, with `term_id` and `product_id`.
- `draft_text`: with `check_draft` only; the reply text, as under Templates.
- `draft_reference`: with `check_draft` only; `RD-` followed by the first 16 characters of the lowercase hexadecimal SHA-256 digest of `draft_text`, encoded as UTF-8.
- `approval_state`: with `check_draft` only; `pending_operator_approval` without `approval`, otherwise `approved` or `rejected` by the approval's `decision`, as under The approval.
- `approver_ref`: with `check_draft` only; the approval's `approver_ref`, or null without `approval`.
- `send_ready`: with `check_draft` only; true when the approval's `decision` is `approve`, otherwise false.

## Errors

An error envelope with a code from the error registry means the request did not meet the contract: correct the input rather than retry it unchanged. The fault code `INTERNAL_ERROR` is not a contract violation; its `detail` holds only `reason` and `exception`.

- An error returns `{"status": "error", "error": {"code": ..., "detail": ...}}` with no scaffold, no reply text and no reference.
- For a code of the error registry, `detail` holds `reason`, a fixed lowercase token, and `path`, the path of the failing value, when the failure has a location; a detail holds no value of the request.
- `path` is built from key names and array indexes, for example `draft.sections[1].statements[0].text`. For an unknown key, `path` is the path of that key, so it holds the key's name.
- For `INTERNAL_ERROR`, an unexpected fault, `reason` is `internal_error` and `exception` the class name of the exception.

The checks run in this order; the first failing check gives the code, and no later check runs:

1. `INVALID_REQUEST`, outside the content of `draft`: the request is not an object; `action` is absent, not a string or not `scaffold` or `check_draft`; a key is unknown, or a required key is missing; a value has the wrong JSON type; a count or a length is outside its bounds; a value does not match its form; `use_case` is absent with `product_recommendation`, or `product_id` with `efficiency_explanation`; `product_id` is present with `product_recommendation`, or `draft` or `approval` with `scaffold`; `draft` is absent or not an object with `check_draft`. Its reasons are `parameters_not_object`, `unknown_action`, `unknown_key`, `missing_field`, `invalid_type`, `out_of_range`, `invalid_value` and `field_not_allowed`.
2. `DUPLICATE_IDENTIFIER` (`duplicate_id`): an identifier occurs twice among the note and reference identifiers together, the later one being reported; then a `term_id` twice; then a `figure_id` twice within one source; then an entry twice in a `use_cases`, `verticals` or `complies_with` list, checked in that order.
3. `UNKNOWN_IDENTIFIER`: a `complies_with` entry names no reference (`unknown_reference`); then an authorized term's `product_id` is the product of no note (`unknown_product`).
4. `NOTE_MISSING`: with `product_recommendation`, no note lists `use_case` (`no_note_for_use_case`); with `efficiency_explanation`, no note has `product_id` (`no_note_for_product`).
5. `REFERENCE_MISSING` (`no_applicable_reference`): with `product_recommendation`, no reference applies.
6. `NO_COMPLIANT_PRODUCT` (`no_compliant_product`): with `product_recommendation`, no candidate product declares compliance with every applicable reference.
7. `DRAFT_TOO_LARGE`, with `check_draft`: more than 3 sections (`too_many_sections`); then a statements list of more than 6 (`too_many_statements`); then a cites list of more than 6 (`too_many_cites`); then a statement text of more than 300 code points (`text_too_long`); then more than 6 term identifiers (`too_many_terms`); then a `section_id` of more than 64 code points (`section_id_too_long`); then a cite of more than 64 code points (`cite_too_long`); then a term identifier of more than 64 code points (`term_id_too_long`). Each of the last three is taken in reading order and reported with the path of the string. A bound is measured only where the value has the measured type, and a value of another type is left to `DRAFT_STRUCTURE_MISMATCH`.
8. `DRAFT_STRUCTURE_MISMATCH`, with `check_draft`: a draft key, type or shape outside The draft and not named by a later reason of this check, an empty `section_id`, cite or term identifier included (`invalid_shape`); then a cites list with no entry (`no_citation`); then section identifiers not equal, in order, to the scaffold's (`section_mismatch`); then a section's statement count outside its range (`statement_count`); then a statement text breaking its rule (`invalid_text`); then an entry twice in a cites list, then in `term_ids` (`duplicate_id`).
9. `CITATION_NOT_ALLOWED`, with `check_draft`: a cite names no note or reference (`unknown_source`), or names a source that the statement's section does not allow (`source_not_allowed`), checked per cite, statements in reading order.
10. `UNAUTHORIZED_TERM`, with `check_draft`: a `term_ids` entry names no authorized term (`unknown_term`) or a term whose product is not an admitted product (`term_not_admitted`), each entry in order; then a statement text holds a currency sign (`currency_sign`), statements in reading order.
11. `UNSUPPORTED_FIGURE`, with `check_draft`: a statement text holds a figure that the figure rule does not pass (`non_ascii_digit`, `unsupported_number`, `unsupported_token` or `unsupported_number_word`), statements in reading order.
12. `APPROVAL_MISMATCH` (`reference_mismatch`): `approval.draft_reference` differs from the computed `draft_reference`.

Within a check, unless the check states its own order, fields are taken in the order of the Request section and of The draft, array entries by index, and the keys of an entry in their listed order. Within a check, an unknown key of an object is reported before that object's listed keys are checked.

## Bundle layout

The skill lives in `skills/compliance/regulated_technical_reply_drafter/`. See [Skill anatomy](../introduction.md#skill-anatomy).

### Effect (`skill.py`)

- `skill.py`: the checks, the selection, the scaffold, the figure rule, the templates, the reply reference and the result, in Python with the standard library and the registry's skill base class.

### Directive (`instructions.md`)

- `instructions.md`: the request, value forms, rules, result and errors stated here, which an agent reads to call the skill.

### Reference (`schemas/`)

- `schemas/`: JSON Schemas of the request and the result, for reference; the skill applies the rules of `instructions.md` in its own code.

### Fixtures (`fixtures/`)

- `fixtures/`: synthetic request and expected-result pairs, and `card_ui_samples.json`, the result of one of them.

### Manifest (`manifest.yaml`)

- `manifest.yaml`: the registry entry; its parameter schema is flat, with `action` the one required key, and the skill checks the other rules of `instructions.md` itself.

### Tests (`test_skill.py`)

- `test_skill.py`: the bundle's tests. The repository's guards also run over the bundle as pre-merge checks.

## Environment

The skill reads no environment variable and no file and calls no service; each input is passed to `execute()`.

## Usage Examples

Guides: [Usage index](../usage/README.md), [Agent loops](../usage/agent_loops.md). No skill-specific API keys.

Use `bundle["class"]()` in the snippets below; explicit `bundle["module"].RegulatedTechnicalReplyDrafterSkill()` also works. In each snippet the model belongs to your agent; the skill's `execute()` makes no model call.

Sample user message: *Check my draft reply to the customer's question against the supplier notes and assemble it for approval.*

The provider snippets share this compact setup:

```python
import json
import os

with open(
    os.path.join(
        "skills", "compliance", "regulated_technical_reply_drafter", "fixtures", "recommendation_draft_pending_params.json"
    )
) as f:
    REPLY_PARAMS = json.load(f)
USER_MESSAGE = (
    "Check the draft reply with the technical reply tool and show the assembled reply text. "
    f"Request: {json.dumps(REPLY_PARAMS)}"
)
```

### Gemini

```python
import google.genai as genai
from google.genai import types
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("compliance/regulated_technical_reply_drafter")
skill = bundle["class"]()
client = genai.Client()
gemini_tool = SkillLoader.to_gemini_tool(bundle)
response = client.models.generate_content(
    model="gemini-3.5-flash-lite",
    contents=USER_MESSAGE,
    config=types.GenerateContentConfig(
        tools=[gemini_tool],
        system_instruction=bundle["instructions"],
    ),
)
for part in response.candidates[0].content.parts:
    if part.function_call:
        result = skill.execute(dict(part.function_call.args))
        print(result["status"], result.get("draft_text", result.get("error")))
```

### Claude

```python
import os

import anthropic
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("compliance/regulated_technical_reply_drafter")
skill = bundle["class"]()
client = anthropic.Anthropic(api_key=os.environ.get("ANTHROPIC_API_KEY"))
tools = [SkillLoader.to_claude_tool(bundle)]
response = client.messages.create(
    model="claude-haiku-4-5-20251001",
    max_tokens=1024,
    system=bundle["instructions"],
    tools=tools,
    messages=[{"role": "user", "content": USER_MESSAGE}],
)
for block in response.content:
    if block.type == "tool_use":
        result = skill.execute(dict(block.input))
        print(result["status"], result.get("draft_text", result.get("error")))
```

### OpenAI

```python
import json
import os

from openai import OpenAI
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("compliance/regulated_technical_reply_drafter")
skill = bundle["class"]()
client = OpenAI(api_key=os.environ.get("OPENAI_API_KEY"))
tool = SkillLoader.to_openai_tool(bundle)
response = client.chat.completions.create(
    model="gpt-4o-mini",
    messages=[
        {"role": "system", "content": bundle["instructions"]},
        {"role": "user", "content": USER_MESSAGE},
    ],
    tools=[tool],
)
message = response.choices[0].message
if message.tool_calls:
    args = json.loads(message.tool_calls[0].function.arguments)
    result = skill.execute(args)
    print(result["status"], result.get("draft_text", result.get("error")))
```

### DeepSeek

```python
import json
import os

from openai import OpenAI
from skill_assay.core.env import load_env_file
from skill_assay.core.loader import SkillLoader

load_env_file()
bundle = SkillLoader.load_skill("compliance/regulated_technical_reply_drafter")
skill = bundle["class"]()
client = OpenAI(
    api_key=os.environ.get("DEEPSEEK_API_KEY"),
    base_url="https://api.deepseek.com",
)
tool = SkillLoader.to_deepseek_tool(bundle)
response = client.chat.completions.create(
    model="deepseek-chat",
    messages=[
        {"role": "system", "content": bundle["instructions"]},
        {"role": "user", "content": USER_MESSAGE},
    ],
    tools=[tool],
)
message = response.choices[0].message
if message.tool_calls:
    args = json.loads(message.tool_calls[0].function.arguments)
    result = skill.execute(args)
    print(result["status"], result.get("draft_text", result.get("error")))
```

### Ollama (prompt mode)

```python
import json

from skill_assay.core.loader import SkillLoader

bundle = SkillLoader.load_skill("compliance/regulated_technical_reply_drafter")
skill = bundle["class"]()
prompt = (
    "You may call tools as JSON blocks.\n"
    f"Tool: {bundle['manifest']['name']}\n"
    f"Instructions:\n{bundle['instructions']}\n"
    f"User: {USER_MESSAGE}"
)
print(prompt)
# When the model emits JSON tool args, pass them to execute:
result = skill.execute(REPLY_PARAMS)
print(json.dumps(result, indent=2))
```

## Limitations (v0.1)

- One request per call; the skill keeps nothing between calls, and `check_draft` repeats the selection from the same request fields, with no earlier `scaffold` call needed.
- The figure rule checks where a figure may come from, not whether it is right: it makes no separate attribution of each number to one source, and it does not check that a figure is correct, in its unit or in its meaning.
- The operator reviews attribution, accuracy, units, semantic support and commercial meaning, and decides whether to send the reply.
- The declared identifiers, depth and compliance are taken as supplied, and the question text is not read for meaning: the skill confirms none of them elsewhere.

---

<!-- skill-history:begin -->
## Skill history

This bundle was written in this repository. Its provenance is anchored in
this repository (`anchor: repository` in `manifest.yaml`, with the content
hash refreshed whenever a bundle file changes). It is published with the
package release whose changelog lists it.
<!-- skill-history:end -->
