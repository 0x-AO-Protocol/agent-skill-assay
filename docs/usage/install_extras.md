# Install Extras

Agent Skill Assay ships as one wheel. The v0.1 skill bundles are included
with the base install; extras add optional runtime dependencies.

## Quick Reference

| Goal | Install command |
| :--- | :--- |
| Framework and every bundled skill | `pip install agent-skill-assay` |
| One bundled skill | `pip install "agent-skill-assay[<category>_<skill>]"` |
| Every bundled skill dependency | `pip install "agent-skill-assay[all]"` |
| Development and tests | `pip install -e ".[dev,all]"` |
| Agent SDK examples | `pip install -e ".[dev,all,agents]"` |

Every extra installs the core package as well. Empty skill extras are retained
so documentation and install commands remain stable when a manifest gains a
dependency.

## Category extras

<!-- registry-sync:begin category-extras -->
| Extra | Skills | Packages |
| :--- | :--- | :--- |
| `compliance` | `compliance/order_ticket_population_with_conduct_rationale`, `compliance/regulated_technical_reply_drafter`, `compliance/regulation_watch`, `compliance/scoped_risk_literature_scan` | *(none today)* |
| `creative` | `creative/diagram_renderer` | *(none today)* |
| `customer_support` | `customer_support/after_sales_resolution_drafter`, `customer_support/customer_inquiry_triage_reply_drafter` | *(none today)* |
| `dev_tools` | `dev_tools/upgrade_gate` | *(none today)* |
| `finance` | `finance/approved_financial_model_runner`, `finance/closing_statement_draft_package_assembler`, `finance/confirmed_terms_quote_builder`, `finance/decision_risk_findings_draft_compiler`, `finance/forecast_output_conclusion_drafter`, `finance/investment_candidate_screening_shortlist`, `finance/period_close`, `finance/policy_bound_purchase_staging`, `finance/risk_band_dca_planner`, `finance/risk_position_board_report_drafter`, `finance/service_configuration_cost_sheet`, `finance/taxpayer_position_assessment_builder` | *(none today)* |
| `monitoring` | `monitoring/business_diagnostic`, `monitoring/kpi_gate` | *(none today)* |
| `office` | `office/account_line_activity_posting_and_gap_monitor`, `office/docx_renderer`, `office/outreach_manager`, `office/scheduled_literature_sample_dispatch`, `office/underwriting_condition_reply_tracker` | *(none today)* |
| `optimization` | `optimization/service_option_fit_value_comparison` | *(none today)* |
| `security` | `security/prompt_injection_firewall` | *(none today)* |
| `wellness` | `wellness/mental_coach` | `google-genai` |
<!-- registry-sync:end category-extras -->

## Skill extras

<!-- registry-sync:begin skill-extras -->
| Extra | Registry ID | Packages |
| :--- | :--- | :--- |
| `compliance_order_ticket_population_with_conduct_rationale` | `compliance/order_ticket_population_with_conduct_rationale` | *(none today)* |
| `compliance_regulated_technical_reply_drafter` | `compliance/regulated_technical_reply_drafter` | *(none today)* |
| `compliance_regulation_watch` | `compliance/regulation_watch` | *(none today)* |
| `compliance_scoped_risk_literature_scan` | `compliance/scoped_risk_literature_scan` | *(none today)* |
| `creative_diagram_renderer` | `creative/diagram_renderer` | *(none today)* |
| `customer_support_after_sales_resolution_drafter` | `customer_support/after_sales_resolution_drafter` | *(none today)* |
| `customer_support_customer_inquiry_triage_reply_drafter` | `customer_support/customer_inquiry_triage_reply_drafter` | *(none today)* |
| `dev_tools_upgrade_gate` | `dev_tools/upgrade_gate` | *(none today)* |
| `finance_approved_financial_model_runner` | `finance/approved_financial_model_runner` | *(none today)* |
| `finance_closing_statement_draft_package_assembler` | `finance/closing_statement_draft_package_assembler` | *(none today)* |
| `finance_confirmed_terms_quote_builder` | `finance/confirmed_terms_quote_builder` | *(none today)* |
| `finance_decision_risk_findings_draft_compiler` | `finance/decision_risk_findings_draft_compiler` | *(none today)* |
| `finance_forecast_output_conclusion_drafter` | `finance/forecast_output_conclusion_drafter` | *(none today)* |
| `finance_investment_candidate_screening_shortlist` | `finance/investment_candidate_screening_shortlist` | *(none today)* |
| `finance_period_close` | `finance/period_close` | *(none today)* |
| `finance_policy_bound_purchase_staging` | `finance/policy_bound_purchase_staging` | *(none today)* |
| `finance_risk_band_dca_planner` | `finance/risk_band_dca_planner` | *(none today)* |
| `finance_risk_position_board_report_drafter` | `finance/risk_position_board_report_drafter` | *(none today)* |
| `finance_service_configuration_cost_sheet` | `finance/service_configuration_cost_sheet` | *(none today)* |
| `finance_taxpayer_position_assessment_builder` | `finance/taxpayer_position_assessment_builder` | *(none today)* |
| `monitoring_business_diagnostic` | `monitoring/business_diagnostic` | *(none today)* |
| `monitoring_kpi_gate` | `monitoring/kpi_gate` | *(none today)* |
| `office_account_line_activity_posting_and_gap_monitor` | `office/account_line_activity_posting_and_gap_monitor` | *(none today)* |
| `office_docx_renderer` | `office/docx_renderer` | *(none today)* |
| `office_outreach_manager` | `office/outreach_manager` | *(none today)* |
| `office_scheduled_literature_sample_dispatch` | `office/scheduled_literature_sample_dispatch` | *(none today)* |
| `office_underwriting_condition_reply_tracker` | `office/underwriting_condition_reply_tracker` | *(none today)* |
| `optimization_service_option_fit_value_comparison` | `optimization/service_option_fit_value_comparison` | *(none today)* |
| `security_prompt_injection_firewall` | `security/prompt_injection_firewall` | *(none today)* |
| `wellness_mental_coach` | `wellness/mental_coach` | `google-genai` |
<!-- registry-sync:end skill-extras -->

## Meta extras

| Extra | Purpose | Packages |
| :--- | :--- | :--- |
| `all` | Every bundled skill runtime dependency | `google-genai` |
| `agents` | Agent SDK integrations | `anthropic`, `openai`, `google-genai` |
| `dev` | Development and test tooling | `pytest`, `pytest-mock`, `flake8`, `black`, `setuptools` |

## Agent SDK extras

| Extra | Package |
| :--- | :--- |
| `gemini` | `google-genai` |
| `claude` | `anthropic` |
| `openai` | `openai` |
| `bedrock` | `boto3` |
| `agents` | Gemini, Claude, and OpenAI SDKs |

## Loader Behavior

`SkillLoader.load_skill()` checks manifest requirements before loading a skill.
When a requirement is missing, the error includes the matching
`agent-skill-assay[...]` install hint. The loader never installs packages.
