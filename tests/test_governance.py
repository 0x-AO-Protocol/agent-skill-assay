# SPDX-License-Identifier: MIT
"""Guard the public v0.1 governance and support artifacts."""

from pathlib import Path

import json
import re
import yaml

ROOT = Path(__file__).resolve().parents[1]
GOVERNANCE = ROOT / "governance"
BUILD_JOBS = {"build (3.10)", "build (3.11)", "build (3.12)"}


def stable_norms():
    """The norm IDs that the contributor contract marks as stable."""
    contract = (GOVERNANCE / "CONTRIBUTOR_CONTRACT.md").read_text(encoding="utf-8")
    return set(re.findall(r"^### \[stable\] (N-[0-9]+) ", contract, re.M | re.ASCII))


def test_governance_documents_are_published():
    expected = {
        "ACCEPTANCE_CRITERIA.md",
        "CONTRIBUTOR_CONTRACT.md",
        "NORMS.md",
        "DEPRECATION.md",
        "REVIEW_SLA.md",
        "CHANGELOG.md",
    }
    assert expected <= {path.name for path in GOVERNANCE.iterdir()}
    for name in expected:
        content = (GOVERNANCE / name).read_text(encoding="utf-8")
        assert "Version:" in content or name == "CHANGELOG.md"
    assert "[stable]" in (GOVERNANCE / "CONTRIBUTOR_CONTRACT.md").read_text()
    assert "[provisional]" in (GOVERNANCE / "CONTRIBUTOR_CONTRACT.md").read_text()


def test_repository_governance_files_are_present():
    claude = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    assert "Test discipline" in claude
    assert "Open boundary" in claude
    assert "Secrets" in claude
    codeowners = (ROOT / ".github" / "CODEOWNERS").read_text(encoding="utf-8")
    assert "* @mrmasa88" in codeowners


def test_ci_checks_map_only_stable_norms():
    config = yaml.safe_load((GOVERNANCE / "ci_checks.yaml").read_text(encoding="utf-8"))
    assert config["schema_version"] == "1.0"
    stable = stable_norms()
    assert stable == {"N-1", "N-2", "N-3", "N-5", "N-6"}
    for check in config["checks"]:
        assert check["workflow_job"]
        assert set(check["norms"]) <= stable
    jobs = {
        "build (3.10)",
        "build (3.11)",
        "build (3.12)",
        "wheel-smoke",
        "provenance-check",
        "secret-scan",
        "public-text-lint",
    }
    assert {check["workflow_job"] for check in config["checks"]} == jobs


def test_standard_profile_norm_is_mapped_to_every_build_job():
    config = yaml.safe_load((GOVERNANCE / "ci_checks.yaml").read_text(encoding="utf-8"))
    mapped = {
        check["workflow_job"] for check in config["checks"] if "N-6" in check["norms"]
    }
    assert mapped == BUILD_JOBS


def test_branch_protection_spec_matches_ci_checks():
    spec = json.loads(
        (GOVERNANCE / "branch_protection.json").read_text(encoding="utf-8")
    )
    contexts = set(spec["required_status_checks"]["contexts"])
    config = yaml.safe_load((GOVERNANCE / "ci_checks.yaml").read_text(encoding="utf-8"))
    jobs = {check["workflow_job"] for check in config["checks"]}
    assert contexts == jobs
    assert spec["enforce_admins"] is True
    assert spec["allow_force_pushes"] is False
    assert spec["allow_deletions"] is False


def test_branch_protection_review_settings_match_review_sla():
    spec = json.loads(
        (GOVERNANCE / "branch_protection.json").read_text(encoding="utf-8")
    )
    reviews = spec["required_pull_request_reviews"]
    assert reviews["required_approving_review_count"] == 0
    assert reviews["require_code_owner_reviews"] is False
    assert reviews["dismiss_stale_reviews"] is True
    sla = (GOVERNANCE / "REVIEW_SLA.md").read_text(encoding="utf-8")
    words = " ".join(sla.split())
    assert "Version: `1.2.0`" in sla
    assert "it requires no approving review and no code-owner review" in words


def test_support_policy_is_machine_readable():
    policy = json.loads((ROOT / "support_policy.json").read_text(encoding="utf-8"))
    assert policy["schema_version"] == "1.0"
    assert policy["project"] == "agent-skill-assay"
    assert policy["supported_releases"] == 2
    assert policy["min_supported"] == "0.1.0"
    assert (
        json.loads(
            (ROOT / "skill_assay" / "support_policy.json").read_text(encoding="utf-8")
        )
        == policy
    )


PLANNED_4_4B = {}
SHIPPED_4_4B = {
    "office/outreach_manager": "v0.1.1",
    "finance/period_close": "v0.1.2",
    "dev_tools/upgrade_gate": "v0.1.3",
}


def test_roadmap_tracks_the_4_4b_skills():
    roadmap = (ROOT / "ROADMAP.md").read_text(encoding="utf-8")
    lines = roadmap.splitlines()
    for skill in PLANNED_4_4B:
        assert f"`{skill}`" in roadmap
    for skill_id, release in SHIPPED_4_4B.items():
        name = skill_id.split("/")[-1]
        shipped_row = f"| `{skill_id}` | {release} | Registered |"
        assert any(line.startswith(shipped_row) for line in lines)
        assert not any(line.startswith(f"| `{name}` |") for line in lines)
    if PLANNED_4_4B:
        assert "not v0.1 catalog entries" in roadmap


def test_r19_evidence_is_public_and_redacted():
    evidence = (ROOT / "docs" / "security" / "firewall-r19-evidence.md").read_text(
        encoding="utf-8"
    )
    assert "MAX_DECODE_DEPTH" in evidence
    assert "MAX_DECODE_BYTES" in evidence
    assert "test_oversized_encoded_payload_fails_closed" in evidence
    assert "decoded attacker text" in evidence
