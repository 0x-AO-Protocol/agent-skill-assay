# Closing Statement Draft Package Assembler

`finance/closing_statement_draft_package_assembler` reconciles a closing order
and assembles its draft documents for a person's review. From the order, the
title results (an exception must be verified, and any other result may be
unverified), the fee entries and two boilerplate passages, it computes the
buyer and seller charges and dues, compares them with the order's expected
totals, and renders the requested documents from four fixed templates. It
signs, routes, stores and deletes nothing: it returns an unsigned package and
a routing record for you to act on.

The bundle meets the registry's standard profile: `execute()` makes no model
call and uses no network, clock, environment or file access, and the same
request always returns the same result.

## Actions

- `reconcile`: checks the whole request and returns `status`,
  `package_status` and the `reconciliation`, and nothing else. Call it first
  to check the figures.
- `assemble`: checks the request, reconciles, and returns the documents, the
  reconciliation, the missing items, the exception placements and the routing
  record.

## When not to call it

- To sign, record, send or store a document: the skill does none of these.
- With title results nobody has verified as facts: verify them first. A
  result with `is_exception: true` must be verified; one with
  `is_exception: false` that is not verified is left out of every document
  and listed as a missing item.
- For a document type outside the four templates.

## The request

- `order`: `order_reference` (`[A-Z0-9-]{3,32}`),
  `transaction_type` (`purchase`, `refinance` or `transfer`), `currency`
  (three ASCII upper-case letters, `[A-Z]{3}`), optional `closing_date`
  (`YYYY-MM-DD`), `amounts` (`consideration`, optional `deposits_held` and
  `loan_principal`) and `expected_totals` (`buyer_due`, `seller_due`). Each
  amount in `amounts` and in `fee_inputs` is a decimal string matching
  `(0|[1-9][0-9]{0,14})(\.[0-9]{1,2})?`: no sign, no leading zero, at most 15
  digits before the point and two after. An expected total matches
  `-?(0|[1-9][0-9]{0,14})(\.[0-9]{1,2})?`, the same with an optional leading
  `-`. In a refinance, `consideration` is 0 and `deposits_held` is absent or 0.
- `title_findings`: 1 to 200 objects with `finding_code` (`[A-Z0-9-]{2,24}`,
  unique), `verified`, `summary` (one line, 1 to 500 characters),
  `is_exception` and `target_section` (`exceptions`, `requirements` or
  `notes`).
- `fee_inputs`: 1 to 200 objects with `fee_code` (`[a-z0-9_]{2,32}`,
  unique), `label` (one line, 1 to 120 characters), `amount` and
  `charged_to` (`buyer`, `seller` or `split`; only `buyer` in a refinance).
- `templates`: 1 to 4 distinct ids from `closing_statement`,
  `settlement_summary`, `transfer_instrument_draft` (purchase and transfer
  only) and `lender_disclosure_draft` (purchase and refinance only).
- `boilerplate`: `disclaimer` and `limitation`, each 1 to 2,000 characters
  and not blank (something must remain after removing spaces and line feeds
  from both ends). Line feeds are allowed; any other control character
  (U+0000 to U+001F and U+007F to U+009F) is not, nor is an unpaired
  surrogate (U+D800 to U+DFFF). U+2028 and U+2029 are accepted as content.
  Both passages are copied verbatim into every document.
- `review_queue`: `[a-z0-9_]{3,40}`.
- Optional: `parties` (`buyer`, `seller`, `lender`, each one line, 1 to 120
  characters; in a refinance `buyer` names the borrower),
  `property_description` (one line, 1 to 500 characters) and
  `retention_days` (a JSON integer from 1 to 3,650, written without a
  fraction or an exponent; echoed only).

One-line text is not spaces only, with no control character (U+0000 to
U+001F and U+007F to U+009F, so no line feed) and no unpaired surrogate
(U+D800 to U+DFFF); U+2028 and U+2029 are accepted as content and do not
start a new line. The passages, summaries, labels, names and the property
description are copied exactly as given into each document that shows them;
amounts follow the document form under "Reading the documents". A title
result that is not verified, or whose section no requested document carries,
appears in no document, and each document shows only the parties, fees and
fields its template uses.

## How the totals are computed

- A split fee gives the seller half, rounded down to the cent, and the buyer
  the rest.
- Purchase and transfer: buyer charges are the buyer fees plus the buyer
  shares; seller charges are the seller fees plus the seller shares; buyer due
  is consideration minus loan principal minus deposits held plus buyer
  charges; seller due is consideration minus seller charges.
- Refinance: buyer (borrower) charges are the buyer fees; buyer due equals
  them; seller charges and seller due are 0.00.

When a computed total differs from its expected total, `package_status` is
`held` and each difference is listed as computed minus expected. No figure is
changed. Missing items do not hold a package.

## Reading the documents

- Line 1 reads `{TITLE} - DRAFT - UNSIGNED - order {order_reference}`; each
  section starts with `== n. NAME ==`; lines are joined by a line feed.
- Each amount line of the templates names its source. An order amount
  carries `[order.amounts.<field>]`; a fee line carries `[fee_inputs[<i>]]`,
  which also covers its split shares; a charge total carries `[computed]`;
  and a due line reads
  `<Who> due: computed <x>, expected <y> [order.expected_totals.<field>]`,
  so the word `computed` marks the computed due and the tag names the
  expected total. In document text, amounts carry thousands separators and
  the currency code. Text copied from the request (passages, summaries,
  labels, names, the property description) is shown as given, so a number
  inside it carries no tag.
- A slot that a requested document needs and the request does not fill
  reads `[MISSING: <ref>]` and is listed in the document's `missing_slots`
  and in `missing_items`. Fill it at the source and call again; never fill
  it in the document.
- In the amounts section, an absent deposit or loan amount reads `none` and
  is not listed. A lender disclosure needs a loan principal above 0: without
  one, it shows the principal as missing and lists it.
- Verified title results appear in input order under their target section,
  only in the documents whose template has that section: the closing
  statement has exceptions, requirements and notes; the transfer instrument
  has exceptions and requirements. A verified result with
  `is_exception: false` is listed nowhere when no requested document has its
  target section. A result with `is_exception: false` and `verified: false`
  is in no document and is listed as a missing item (`FINDING_NOT_VERIFIED`),
  whatever its `target_section`. Each verified result with
  `is_exception: true` has an entry in `exception_placements`, whose
  `documents` names the requested documents with its target section; when
  none has it, `documents` is empty and the exception is also a missing item
  (`EXCEPTION_UNPLACED`).
- The signature lines of the template text read `[NOT SIGNED]`. Nothing in a
  package is signed or executed.

## The routing record

`review_routing` holds the queue, the package status, `signature_status:
"unsigned"`, the order reference as `package_ref` and `retention_days` (or
null). Sending the package to that queue, keeping it for the retention period
and removing it afterwards are the caller's steps.

## Errors

An invalid request returns `{"status": "error", "error": {"code", "detail"}}`
and no document. The checks run in a fixed order and the first failing check
decides the code: the request shape and `action`, with the types of the
optional `parties`, `property_description` and `retention_days`
(`INVALID_REQUEST`); the order (`INVALID_REQUEST`, `INVALID_DATE`,
`INVALID_AMOUNT`, `TRANSACTION_AMOUNTS_INCONSISTENT`); the templates
(`INVALID_REQUEST`, `UNKNOWN_TEMPLATE`, `DUPLICATE_TEMPLATE`,
`TEMPLATE_NOT_APPLICABLE`); the boilerplate (`BOILERPLATE_INVALID`); the
review queue (`INVALID_REQUEST`); the fees (`INVALID_REQUEST` for their
number, then fee by fee, each fee through all its checks before the next:
`INVALID_REQUEST`, `INVALID_AMOUNT`, `DUPLICATE_FEE_CODE`,
`FEE_SIDE_NOT_APPLICABLE`); the title results (`INVALID_REQUEST` for their
number, then result by result in the same way: `INVALID_REQUEST`,
`DUPLICATE_FINDING_CODE`, `UNVERIFIED_EXCEPTION`); and the keys and names of
the optional `parties`, the text of `property_description` and the range of
`retention_days` (`INVALID_REQUEST`). `detail` holds a fixed `reason` token,
the JSON `path` of the fault when it has one, and a `limit` for a size cap.
It never repeats request text. Correct the named field and call again. An
unexpected internal fault returns `INTERNAL_ERROR`.
