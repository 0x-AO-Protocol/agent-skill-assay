# Changelog

All notable changes to Agent Skill Assay are documented here.

The project uses Semantic Versioning. The public fork release line starts at v0.1.0.

## [Unreleased]

## [0.1.8] - 2026-12-21

### Added

- `finance/confirmed_terms_quote_builder`: Builds a sales quote from an opportunity's cost lines and the vendor's written confirmation of prices, dates and terms, with its status, a correction notice and an account log entry. The skill is deterministic and makes no model call; the repository's determinism guards are pre-merge checks. From an opportunity's cost lines, the vendor's written confirmation of prices, dates and terms, the floor values, the operator's recorded decision and, when there is one, the earlier quote for the same opportunity, the skill pairs every cost line with its confirmed line, prices each line at its confirmed unit price, totals the prices and the costs, computes the margin, the margin percentage, the commission amount and the end of the validity window, derives the quote's status and blocking reasons from the recorded decision and the two floors, compares the quote with the earlier quote, and returns the quote, a correction notice and an account log entry dated to the issue date. The skill never waits and never pauses: the operator's decision is an input. A quote is `released` only when that input records an approval. Every unit price, fulfillment date, credit term and condition in the quote is taken from the confirmation, never from the earlier quote.
- `optimization/service_option_fit_value_comparison`: Compares two or more service options against a customer's requirements and returns each option's fit, value and overall scores, margin mark and rank, a summary and the highest-ranked eligible option's identifier or null if none qualifies, for a person to review. The skill is deterministic and makes no model call; the repository's determinism guards are pre-merge checks. From a catalogue of feature identifiers, the customer's requirements (each naming the catalogued features it needs, with a priority), two or more service options (each declaring the catalogued features it offers, fully or partly, and carrying cost figures computed upstream), a minimum margin and optional weights, the skill states, for every requirement and every option, whether the option meets, partly meets or misses the requirement; computes each option's fit, value and overall scores; marks each option whose supplied margin percentage is below the minimum, and keeps it; ranks all options and suggests the best-ranked option that is not marked, or none; composes a short summary using one of two fixed templates; and returns every option, in input order, with the suggestion, the weights applied, the summary and the review status `pending_operator_review`. The skill reads no requirement text and no option label to decide anything except whether each is valid one-line text: each status follows from the features each requirement names and the coverage each option declares for them. It uses the supplied cost figures as given and never recomputes or changes them. Every completed result carries the review status `pending_operator_review`; the review itself, before any use in a proposal, belongs to the caller.

## [0.1.7] - 2026-12-15

### Added

- `finance/decision_risk_findings_draft_compiler`: Checks the caller's risk findings for one decision and returns them as a draft for practitioner review. scaffold numbers the business and financial data items (B1, B2, ... and F1, F2, ...), marks which values are numeric and which units are currency codes, and returns the domains and jurisdictions a finding may use, the impact methods, the caps and, when environmental or clean_technology is declared, the six green-technology categories a draft must address. compile checks that every finding stays inside the declared domains and jurisdictions and cites known data items, that each required category is covered by a finding or excluded with a reason, that recommendations appear only when the engagement permits them, and that each finding's description passes the figure rule set out in instructions.md; it computes each impact from the cited figure by the declared method in decimal arithmetic, with a basis line, and builds the assumptions log and the data lineage. The findings, assumptions, mitigants and recommendations are the caller's; the skill does not judge whether they are correct. execute() makes no model call and uses no network, clock, file or environment access; under the standard profile, on one Python version, identical input returns identical output.
- `finance/forecast_output_conclusion_drafter`: Composes referenced, caveated conclusions from one forecast run's results and premises, gives the caller's own agent a scaffold of the same analysis, and checks a draft that the caller's agent wrote. The analysis groups results by metric and unit (at most 12 per group), computes for each group of two or more results the change and, when the first value is not zero, the percent change, flags ranges that span zero, and works out the premises that bear on each result, treating a key premise with no supplied link as bearing on every result. The check verifies that every bracketed citation in a statement, sensitivity note or summary names a supplied id and that each statement's bracketed ids equal its cited lists, that every required premise is cited, the key-dependency flag and the caveat, and that the figures it reads in the statements, sensitivity notes and summary are supported by the supplied data. It reads tokens that join digits with letters or _, runs of ASCII digits, commas and points (each run whole), and a fixed list of English number words; any other decimal digit fails, and superscript and circled digits, fractions, Roman numerals and CJK numerals are not read as figures. It does not judge whether a figure is correct or the wording sound. Every returned draft awaits a practitioner's review. execute() makes no model call and uses no network, clock, file or environment; errors come from a closed registry with fixed reasons and never repeat an input value.
- `finance/investment_candidate_screening_shortlist`: Screens candidate company and asset records against a practice's focus and exclusion rules and orders the eligible ones into a shortlist that awaits a practitioner's approval, with an asset's condition evaluated from recorded attributes only and no inspection. Candidates outside the allowed segments and sectors are set aside first, then those caught by the first exclusion rule that fires; the rest are ordered by the ranking priorities, each with an explicit direction, in exact decimal comparisons, and candidates equal on every priority share a rank. A cut that falls inside such a tie fails closed. Each shortlisted candidate carries a placement reason written from fixed sentence templates, and a summary counts the candidates screened, set aside, eligible and shortlisted. execute() makes no model call and uses no network, clock, file or environment; errors come from a closed registry with fixed reasons and never repeat an input value.
- `finance/policy_bound_purchase_staging`: Stages one proposed purchase against a written investment policy and the registration state supplied with the call, and never places it. The order value (quantity times unit price) and the resulting position are computed exactly in decimal arithmetic; five checks then run in a fixed order (currency, registration, permitted instrument, order cap, position cap, with inclusive caps). All five outcomes are reported in a completed result and in a screening error, and none in a request-form or sign-off error. When every check passes the skill returns the order record and its SHA-256, and holds the record until a complete granted sign-off names exactly that digest (any other granted sign-off is an error); placement_performed is always false. Figures are checked for form and consistency, not for truth. execute() makes no model call and uses no network, clock, file or environment; errors come from a closed registry with fixed reasons and never repeat an input value.
- `finance/risk_position_board_report_drafter`: Assembles a risk position package for a board or risk committee from the position records of one engagement and one reporting month, and routes it for recorded approval. scaffold ranks the positions (material first, then by exposure value, then by reference) and returns one control slot per position, required for material ones, with the escalations and the report headings. assemble checks that every material position has the caller's control proposal, that every declared advice topic has a referral destination and that the sign-off record is consistent; it totals exposure per currency without conversion, raises an escalation for every sponsor request on a material position and applies none, applies the confidentiality and retention terms, composes the report sections and the slide outline from fixed templates, and computes a SHA-256 digest of the package. The package is held while sign-off is pending and is cleared for delivery only when the recorded approval names that exact digest. The proposals are the caller's; the skill does not judge what they say and delivers nothing. execute() makes no model call and uses no network, clock, file or environment access; under the standard profile, identical input returns identical output.
- `finance/service_configuration_cost_sheet`: Builds the cost sheet of a configured service bundle from the price lists and jurisdiction settings in the request. The skill is deterministic and makes no model call; the repository's determinism guards are pre-merge checks. From one request that carries a service configuration, candidate price lists, jurisdiction settings and two floor values, the skill selects the price list in force on the request date and the setting of the requested jurisdiction, prices every configuration item from its line in that list, converts each price and cost into the setting's currency, totals them under the setting's tax mode, computes the margin percentage, and flags each floor that the sheet breaches and a margin that cannot be computed. A breached floor is a flag on a returned sheet, never an error. The skill never changes its request and returns no copy of any price list.

### Changed

- Clarified the registry's pull-request provenance check and what the bundled tier tells operators about a skill's source.

## [0.1.6] - 2026-12-08

### Added

- `compliance/regulation_watch`: `diff` takes the text of two saved snapshots of one regulation, normalises each to paragraphs by fixed rules, matches the paragraphs by exact equality and returns the hunks, the counts, the SHA-256 of the raw and the normalised texts, and a change report that `office/docx_renderer` accepts as its document; `calendar` returns the iCalendar text of one all-day event per operator-entered effective date and the dates ordered by days from `as_of`; `validate` checks a watchlist, an item and up to two snapshots and returns findings. It makes no legal interpretation, makes no model call and uses no network, clock, file or environment access.
- `creative/diagram_renderer`: lays out a typed diagram specification of one of four kinds (`flywheel`, `process_flow`, `causal_loop`, `stakeholder_map`) by fixed rules; `validate` runs every check and returns the canvas size, the counts and the findings, and `render` also returns the SVG text with its SHA-256 and its length in bytes. It makes no model call and uses no network, clock, file or environment access.
- `finance/closing_statement_draft_package_assembler`: for one closing order, computes the buyer and seller charges and dues by fixed formulas per transaction type and compares them with the order's expected totals. It holds a package whose totals differ and changes no figure. `assemble` renders the requested documents from four fixed templates (closing statement, settlement summary, transfer instrument, lender disclosure) using only the request and returns the unsigned drafts, the missing items and a routing record for the caller to act on. It signs, routes, stores and deletes nothing, makes no model call and uses no network, clock, file or environment access.
- `finance/taxpayer_position_assessment_builder`: for one client and one period, places a record in one of seven categories when the practitioner's matching mapping rules agree on it, leaves a record that no rule resolves or that rules place in different categories unclassified unless a caller proposal gives it a category, lists the records that need a professional decision with a fixed reason, lists expected documents with no record and partial records, and sums amounts per category and per currency with no conversion; the overview is returned as pending review. It computes no tax, liability, premium or coverage amount, makes no model call and uses no network, clock, file or environment access.
- `office/docx_renderer`: renders a JSON document model (the `report` preset, sections with optional headings and blocks of eight types, with figures given as SVG text within a fixed subset or as a PNG in base64) to a Word (.docx) package that its own code writes; `render` returns the package bytes as base64 text with their count and SHA-256, `validate` runs every check except the size of the assembled package and returns the counts and the findings, and `list_blocks` returns the block catalogue. It makes no model call and uses no network, clock, file or environment access.

### Changed

- `monitoring/business_diagnostic` 0.2.0: an indicator may be decided by a declared decimal rule on a metric, from numeric observations in the shape that `finance/period_close` returns in `observations[]`, and the framework may declare targets; `evaluate` then also returns the derived indicators and, per target, a status and, where that status gives them, the gap and the required pace to reach the target by the resolution date. The new output keys appear only when the framework declares a rule or a target. The bundle leaves the legacy set of `scripts/determinism_guard.py`, which started as the seven bundles shipped by v0.1.3, and now meets the standard profile; its catalog index row takes the first sentence of its `short_description`.
- `CONTRIBUTING.md` describes the legacy set as the bundles that `scripts/determinism_guard.py` lists, and the contributor contract (`norms-1.1.1`, N-6) says that the set started as the seven bundles shipped by v0.1.3; a bundle leaves it only through a recorded upgrade.
- The catalog page of `finance/period_close` describes how `monitoring/business_diagnostic` 0.2.0 takes its `observations[]`, states the exact grammar of journal amounts, `recurrence_min_periods` and `deviation_threshold`, and says when a figure is `null`.

## [0.1.5] - 2026-11-25

### Added

- `compliance/scoped_risk_literature_scan`: for one review cycle, `screen` takes the publications the caller's agent collected and reported per source, keeps the items inside the cycle window, the declared jurisdictions and the declared risk domains, drops repeats, orders and caps the rest, flags the items relevant to clients with a follow-up date, counts the in-scope items, and returns one annotation slot per kept item; `compile` checks that exactly the kept items are annotated within the caps, credits competence minutes only on attestation, and returns the review record, held as pending review, for the caller to store. The annotation check covers presence, keys, enums and caps, not what a summary says. It makes no model call and uses no network, clock, file or environment access.
- `office/underwriting_condition_reply_tracker`: for one loan file, `track` counts the whole days to closing and the days each condition has been open and flags every open condition inside the lead window; `scaffold` adds one draft slot per open condition; `compile` checks the cited documents against the verified file and the citation markers in the texts the caller supplies, applies a figure rule to those texts, composes any text left out from fixed templates, and returns every draft held for operator review. It sends nothing, makes no model call and uses no network, clock, file or environment access.

## [0.1.4] - 2026-11-18

### Added

- `python scripts/registry_sync.py` generates the shared registry files from the bundles under `skills/`: the catalog index, the ROADMAP release table, the install-extras tables, the CONTRIBUTING category table, the `cat:` labels, the extras block of `pyproject.toml` and each category's `__init__.py`. `--check` runs in the test suite, `--add-category` registers a category and `--release-check` checks a release.
- The standard profile for every bundle outside the seven shipped by v0.1.3, checked by `tests/test_standard_profile.py`. `scripts/determinism_guard.py` adds a static guard (a closed import allow-list and forbidden built-ins and attributes, read from the source) and a dynamic guard (every `fixtures/*_params.json` under two hash seeds and an audit hook); sockets are disabled in the tests of these bundles. The guards are pre-merge checks for common mistakes, not proof and not isolation.
- AO manifest schema: the optional fields `origin` (`ao_standard`, `ao_defined`, `third_party`) and `serves_dwa` (O*NET 31.0 Detailed Work Activity identifiers); a `third_party` bundle names an `issuer.org` other than AO.
- `docs/contributing/release_train.md` describes the weekly release process.
- `finance/approved_financial_model_runner`: `run` evaluates one model version from a registry document supplied with the call on prepared tables, each quantity a formula in a closed arithmetic grammar, and returns the requested figures as rounded decimal strings with an archive record for the caller to store; it requires every table to be marked `passed` upstream and to match its declared SHA-256. `verify` rebuilds a run and compares its archive document with a stored copy, character for character. It makes no model call and uses no network, clock, file or environment.

### Changed

- The catalog index and the CONTRIBUTING category table are generated. The index lists categories in alphabetical order; a new skill's description is the first sentence of its manifest `short_description`, and the seven skills shipped by v0.1.3 keep their descriptions. The category table counts the registered skills.
- The New Skill Proposal form takes the category as text, with a link to the category table. Example scripts and agent-loop rows are optional for new skills.

## [0.1.3] - 2026-10-28

### Added

- `dev_tools/upgrade_gate`: `digest` summarises host-supplied repository events since a date, with version jumps, breaking terms and commits touching paths of interest; `assess` gives each pinned dependency a verdict, `hold`, `upgrade`, `test` or `unknown`, with a target and reason codes from eight ordered rules. It never fetches; `pypi` and `npm` only, with its own version comparator; offline and deterministic.

### Fixed

- `python scripts/provenance.py --check` also reports a bundle whose `manifest.yaml` cannot be read or constructed (bytes that are not valid UTF-8, an impossible date, an integer too long to convert, a tagged value the YAML constructors reject, nesting too deep to parse) as a failure of that bundle, and goes on to the next bundle. A recorded `content_sha256` that is neither a string nor null is shown by its type, such as `recorded=<int>`, so that a value Python cannot print, such as a very long hexadecimal integer, no longer stops the check.

## [0.1.2] - 2026-10-22

### Added

- `finance/period_close`: `validate` returns the findings of a period's journal against its chart of accounts; `close` adds a trial balance, income statement, balance sheet, direct-method cash flow and ratios, fails closed on a blocking finding unless `soft_close` is set, and names recurring items that are missing or out of line against prior periods without filling them in. Single currency and single entity; offline and deterministic.

### Fixed

- `python scripts/provenance.py --check` reports a bundle whose `manifest.yaml` is not valid YAML, or whose manifest or `provenance` block is not a mapping, as a failure of that bundle and goes on to the next bundle. It no longer stops with a traceback before printing its report.

## [0.1.1] - 2026-10-15

### Added

- AO manifest schema: a second `provenance` form for bundles written in this repository, `anchor: repository` with `content_sha256` and `authored_on` (the UTC date of the commit that last refreshed the hash). The archive form used by the four imported bundles is unchanged.
- `python scripts/provenance.py --hash <bundle_dir>` prints the content hash of one bundle.
- `office/outreach_manager`: `compile_search` turns a target specification and a platform profile into a partitioned search plan, with a ready search URL per query and an explicit fit rubric; `ingest_leads` de-duplicates, scores and tabulates exported rows against that plan and returns lead records and a review table. Offline and deterministic; bundled profiles `linkedin` and `demo`.

### Removed

- `.github/workflows/codeql.yml`. Its results could not be processed while CodeQL default setup is enabled; default setup stays on and continues to scan the repository.

## [0.1.0] - 2026-09-25

### Added

- Initial AO fork under the Agent Skill Assay name.
- Runtime package `skill_assay` and CLI command `skill-assay`.
- v0.1 registry containing four AO-authored skill bundles: `security/prompt_injection_firewall`, `monitoring/kpi_gate`, `wellness/mental_coach`, and `monitoring/business_diagnostic`.
- Prompt Injection Firewall hardening for fail-closed resource caps, documented detector coverage, profile-consistent `is_safe` semantics, and redacted unsafe decoded text in outputs and telemetry.
- Governance artifacts for merge acceptance criteria, contributor contract, norm labels, deprecation path, review SLA, support policy, and runtime support-status reporting.
- `THIRD_PARTY_NOTICES` for MIT framework inheritance.

### Changed

- Public package, import, CLI, environment, and project configuration names now use Agent Skill Assay identifiers.
- The public registry is scoped to AO-authored v0.1 skills; later skills are tracked in `ROADMAP.md`.
