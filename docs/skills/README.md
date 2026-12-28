# Skill Library

The v0.1 registry contains the AO-authored skills. Each skill page documents its bundle contract, runtime behavior,
and tests.
The tables below are generated from the bundle manifests by `python scripts/registry_sync.py --write`.

<!-- registry-sync:begin catalog-index -->
## Compliance

| Skill | ID | Version | Issuer | Description |
| :--- | :--- | :--- | :--- | :--- |
| [Order Ticket Population With Conduct Rationale](order_ticket_population_with_conduct_rationale.md) | `compliance/order_ticket_population_with_conduct_rationale` | `0.1.0` | AO | Checks a client's order against an order-type table, checks the citations and figures of the justification that the caller's agent writes, and stages the populated order ticket with its retention record for review. |
| [Regulated Technical Reply Drafter](regulated_technical_reply_drafter.md) | `compliance/regulated_technical_reply_drafter` | `0.1.0` | AO | Build the scaffold of a technical reply to a customer question from declared supplier notes, regulatory references and authorized commercial wording, check the statements that the caller's agent writes into it, and assemble the reply for the operator's approval. |
| [Regulation Watch](regulation_watch.md) | `compliance/regulation_watch` | `0.1.0` | AO | Watch regulation pages for text changes and build a calendar of effective dates. |
| [Scoped Risk Literature Scan](scoped_risk_literature_scan.md) | `compliance/scoped_risk_literature_scan` | `0.1.0` | AO | Screen a reported collection of publications by window, scope and cap, then check the caller's annotations before review. |

## Creative

| Skill | ID | Version | Issuer | Description |
| :--- | :--- | :--- | :--- | :--- |
| [Diagram Renderer](diagram_renderer.md) | `creative/diagram_renderer` | `0.1.0` | AO | Render a typed diagram spec to SVG text. |

## Customer Support

| Skill | ID | Version | Issuer | Description |
| :--- | :--- | :--- | :--- | :--- |
| [After Sales Resolution Drafter](after_sales_resolution_drafter.md) | `customer_support/after_sales_resolution_drafter` | `0.1.0` | AO | Routes a client's after-sales issue by topic and checks the citations, caveats and figures of the reply that the caller's agent writes. |
| [Customer Inquiry Triage Reply Drafter](customer_inquiry_triage_reply_drafter.md) | `customer_support/customer_inquiry_triage_reply_drafter` | `0.1.0` | AO | Classifies a customer contact by fixed rules, derives its handling, case reference and reply language, and checks the references and figures of the reply that the caller's agent writes. |

## Dev Tools

| Skill | ID | Version | Issuer | Description |
| :--- | :--- | :--- | :--- | :--- |
| [Upgrade Gate](upgrade_gate.md) | `dev_tools/upgrade_gate` | `0.1.0` | AO | Assesses pinned dependencies against release snapshots: hold, upgrade or test. |

## Finance

| Skill | ID | Version | Issuer | Description |
| :--- | :--- | :--- | :--- | :--- |
| [Approved Financial Model Runner](approved_financial_model_runner.md) | `finance/approved_financial_model_runner` | `0.1.0` | AO | Run a registered financial model version on prepared tables and return rounded decimal figures with an archive record for audit. |
| [Closing Statement Draft Package Assembler](closing_statement_draft_package_assembler.md) | `finance/closing_statement_draft_package_assembler` | `0.1.0` | AO | Reconcile a closing order's totals and assemble unsigned draft closing documents from fixed templates, with the source of each rendered amount marked. |
| [Confirmed Terms Quote Builder](confirmed_terms_quote_builder.md) | `finance/confirmed_terms_quote_builder` | `0.1.0` | AO | Builds a sales quote from an opportunity's cost lines and the vendor's written confirmation of prices, dates and terms, with its status, a correction notice and an account log entry. |
| [Decision Risk Findings Draft Compiler](decision_risk_findings_draft_compiler.md) | `finance/decision_risk_findings_draft_compiler` | `0.1.0` | AO | Check the caller's risk findings for one decision against its declared scope and data, compute each impact, and return a draft for practitioner review. |
| [Forecast Output Conclusion Drafter](forecast_output_conclusion_drafter.md) | `finance/forecast_output_conclusion_drafter` | `0.1.0` | AO | Compose referenced, caveated conclusions from one forecast run, scaffold them for the caller's agent, or check that agent's draft against the supplied data. |
| [Investment Candidate Screening Shortlist](investment_candidate_screening_shortlist.md) | `finance/investment_candidate_screening_shortlist` | `0.1.0` | AO | Screen candidate company and asset records against a practice's rules and order the eligible ones into a shortlist for approval, from recorded attributes only. |
| [Period Close](period_close.md) | `finance/period_close` | `0.1.0` | AO | Closes a period from a journal into statements, checks and gap notes. |
| [Policy-Bound Purchase Staging](policy_bound_purchase_staging.md) | `finance/policy_bound_purchase_staging` | `0.1.0` | AO | Stage one proposed purchase against a written policy and its registration state, hold the record for sign-off and never place it. |
| [Risk Band DCA Planner](risk_band_dca_planner.md) | `finance/risk_band_dca_planner` | `0.1.0` | AO | Propose each period's BTC buy, hold or sale from a published risk model and the user's own plan, for the user to approve and execute. |
| [Risk Position Board Report Drafter](risk_position_board_report_drafter.md) | `finance/risk_position_board_report_drafter` | `0.1.0` | AO | Assemble a risk position package for a board or risk committee and hold it until a recorded approval names its digest. |
| [Service Configuration Cost Sheet](service_configuration_cost_sheet.md) | `finance/service_configuration_cost_sheet` | `0.1.0` | AO | Builds the cost sheet of a configured service bundle from the price lists and jurisdiction settings in the request. |
| [Taxpayer Position Assessment Builder](taxpayer_position_assessment_builder.md) | `finance/taxpayer_position_assessment_builder` | `0.1.0` | AO | Prepare a client's period overview for a practitioner's review: rule-based categories, judgment items, document gaps and per-currency totals. |

## Monitoring

| Skill | ID | Version | Issuer | Description |
| :--- | :--- | :--- | :--- | :--- |
| [Business Diagnostic](business_diagnostic.md) | `monitoring/business_diagnostic` | `0.2.0` | AO | Scenario ledger: odds vs operator marks, numeric indicators, target pace; Brier. |
| [KPI Gate](kpi_gate.md) | `monitoring/kpi_gate` | `0.1.0` | AO | Evaluates a metrics snapshot against a declared policy. |

## Office

| Skill | ID | Version | Issuer | Description |
| :--- | :--- | :--- | :--- | :--- |
| [Account Line Activity Posting and Gap Monitor](account_line_activity_posting_and_gap_monitor.md) | `office/account_line_activity_posting_and_gap_monitor` | `0.1.0` | AO | Build the account-line updates, the period's sales totals and the activity gaps from one day's visit notes, quotations and purchase orders, for the caller to post as one unit. |
| [Docx Renderer](docx_renderer.md) | `office/docx_renderer` | `0.1.0` | AO | Render a JSON document model to a Word file, returned as base64 text. |
| [Outreach Manager](outreach_manager.md) | `office/outreach_manager` | `0.1.0` | AO | Plans partitioned platform searches and scores exported lead rows. |
| [Scheduled Literature Sample Dispatch](scheduled_literature_sample_dispatch.md) | `office/scheduled_literature_sample_dispatch` | `0.1.0` | AO | Prepare a batch of planned literature and sample dispatches under an exclusion rule and a sample budget, and release its dispatch instructions and log entries on a recorded approval of that exact batch. |
| [Underwriting Condition Reply Tracker](underwriting_condition_reply_tracker.md) | `office/underwriting_condition_reply_tracker` | `0.1.0` | AO | Track underwriting conditions against the closing date and check reply drafts against the verified file, held for operator review. |

## Optimization

| Skill | ID | Version | Issuer | Description |
| :--- | :--- | :--- | :--- | :--- |
| [Service Option Fit Value Comparison](service_option_fit_value_comparison.md) | `optimization/service_option_fit_value_comparison` | `0.1.0` | AO | Compares two or more service options against a customer's requirements and returns each option's fit, value and overall scores, margin mark and rank, a summary and the highest-ranked eligible option's identifier or null if none qualifies, for a person to review. |

## Security

| Skill | ID | Version | Issuer | Description |
| :--- | :--- | :--- | :--- | :--- |
| [Prompt Injection Firewall](prompt_injection_firewall.md) | `security/prompt_injection_firewall` | `0.1.0` | AO | Detects prompt-injection patterns before model execution. |

## Wellness

| Skill | ID | Version | Issuer | Description |
| :--- | :--- | :--- | :--- | :--- |
| [Mental Coach](mental_coach.md) | `wellness/mental_coach` | `0.1.1` | AO | Provides grounded, non-clinical wellness support. |
<!-- registry-sync:end catalog-index -->
