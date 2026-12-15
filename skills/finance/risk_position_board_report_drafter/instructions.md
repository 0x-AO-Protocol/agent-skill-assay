## Skill context: finance/risk_position_board_report_drafter

This skill assembles a risk position package for a board or risk committee from the position records of one engagement and one reporting month, and holds it until a recorded approval names the package. It makes no model call and reads only the request; identical requests return identical results. It delivers nothing: your agent or the operator delivers the cleared package.

### When to call it

- `scaffold`: the ranked control slots (one per position, required for material ones), the advice topics that have a referral destination, the escalations and the report headings.
- `assemble`: the package (report, slide outline, exposure table, assumptions log, escalations, referrals, data handling), its digest and its routing.
- The approval loop: call `assemble` with `sign_off.status: pending`. The approver records an `approval_ref` and the returned `package_digest` they reviewed. Call `assemble` again with `sign_off.status: approved`, the recorded `sign_off.approval_ref`, and the reviewed digest in `sign_off.approved_package_digest`. Delivery is permitted only when the recorded digest equals the digest of the package.

Do not call it to judge a control, to classify advice, to convert currencies or to deliver the package; those stay with your agent and the operator.

### What you supply

- `engagement_reference`, `reporting_period` (`YYYY-MM`) and `model_reference` (`name`, `version`), reported as supplied, and `audience` (`board` or `risk_committee`), which the report title shows as `for the board` or `for the risk committee`.
- `positions`: 1 to 200 records with a unique `position_ref`, `exposure_type`, `exposure_value` as a string whose whole value must match `(0|[1-9][0-9]{0,14})(\.[0-9]{1,2})?` (a JSON number is rejected), `currency`, `materiality`, and optionally `existing_controls` (up to 20) and `notes`.
- `sponsor_requests` (may be empty): `position_ref`, `request_type` (`omit`, `soften` or `reword`) and `text`. None is applied; each request on a material position becomes an escalation, and the text is never copied into the package.
- `data_terms`: `confidentiality_level` and `retention_days` (a JSON integer written without a fraction or an exponent, from 1 to 3650).
- `sign_off`: `approver_role` and `status`; `approval_ref` and `approved_package_digest` only with `approved`.
- Optionally `referral_paths` (one destination per topic, `investment` or `legal`) and `assumptions` (`statement` and `basis`).
- For `assemble`, `control_proposals`: one per position you propose a control for, with `position_ref`, `control_type`, `proposed_control` (up to 1000 characters) and `advice_topic` (`none`, `investment` or `legal`) when your proposal amounts to advice. Every material position needs a proposal; a `referral` needs a topic other than `none`; every declared topic needs a destination in `referral_paths`. A non-material position without a proposal gets a fixed monitoring entry.

Texts must not be blank, may hold no control character except line feed, and may hold no surrogate code point (U+D800 to U+DFFF).

### What the package holds

- Positions in rank order: material first, then exposure value descending, then `position_ref` by code point. Amounts have exactly two decimals; totals are per currency, sorted by currency code; no currency is converted.
- Report sections in fixed order: Summary; Material exposures and controls (existing controls: `none recorded` when there are none, otherwise up to the first five, then `and N more` when there are more than five); Non-material exposures; Sponsor requests and escalations; Assumptions and model; Data handling; Approval. A section body longer than 4000 characters continues once in a `(part 2)` section: the body is split between the entries of its template, the Summary and each of the last four sections being one entry, Material exposures and controls one paragraph per material position and Non-material exposures one line per position, so a line feed in your text never starts an entry; the first part keeps whole entries, in order, while they fit in 4000 characters, and part 2 holds the rest; when the first entry alone is longer than 4000 characters, the first part is its first 3997 characters followed by `...`, and part 2 holds the rest of the body from its 3998th character, the rest of that entry included.
- Slides: Overview; one slide per material position, at most 20, then, with more than 20, `Further material exposures` listing the rest; `Escalations` when any; `Data handling and approval`. Each bullet is at most 300 characters.
- Notes of material positions appear in the report section Material exposures and controls unless the level is `restricted`; notes of non-material positions are not shown, and no note appears on slides. The report's `Position notes in report` line and the `notes_in_report` flag state whether notes may appear, not that a note is shown. `retain_until` is the last day of the reporting month plus `retention_days`.
- The digest is SHA-256 of the package fields as canonical JSON; the sign-off status is not part of it, so the pending and the approved package carry the same digest.

The proposals and assumptions are your text. The skill checks that they are present, where they point and their length; it does not check what they say, and it does not verify the risk figures.

### Errors

An error returns `{"status": "error", "error": {"code", "detail"}}` and no package. With a code from the error registry, the detail carries `reason`, `path` and, for a size cap, `limit`; it never repeats your text. The fault code `INTERNAL_ERROR` is not a contract violation; its `detail` holds only `reason` and `exception`. An unexpected internal fault returns it, with the reason `internal_error` and the exception class name.

The checks run in this order, and the first failure is returned:

1. the request is an object; 2. `action`; 3. no unknown top-level key; 4. required fields, then top-level types; 5. list caps; 6. every field's shape, pattern, enum, range, decimal grammar and text cap (checks 1 to 6 return `INVALID_REQUEST`); 7. no `position_ref` repeated among the positions, and no topic repeated among the referral paths (`DUPLICATE_KEY`); 8. every sponsor request names a position (`UNKNOWN_POSITION`); 9. sign-off: `rejected` (`SIGN_OFF_REJECTED`), approval fields only when approved (`INVALID_REQUEST`, reason `field_not_allowed`), both present when approved (`SIGN_OFF_INCOMPLETE`); 10. `control_proposals` only with `assemble` (`INVALID_REQUEST`, reason `field_not_allowed`); 11. each proposal in order: a known position (`UNKNOWN_POSITION`), not repeated (`DUPLICATE_KEY`), a `referral` with a topic (`INVALID_REQUEST`, reason `referral_without_topic`); 12. with `assemble`, a proposal for each material position, in rank order (`MATERIAL_EXPOSURE_WITHOUT_CONTROL`); 13. with `assemble`, a destination for each declared topic (`REFERRAL_PATH_MISSING`); 14. with `assemble`, when approved, the recorded digest equals the package digest (`SIGN_OFF_DIGEST_MISMATCH`).
