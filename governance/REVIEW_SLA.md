# Review SLA

Version: `1.2.0`

## Service level

The target for the first response is seven calendar days. The target for a
decision is twenty-one calendar days after the change is reviewable. A
security report is handled through the private security channel and is not
discussed in a public issue.

## Separated roles

- **Criteria owner:** maintains the acceptance criteria and handles appeals.
- **Reviewer:** checks scope, tests, provenance, and public wording.
- **Release owner:** performs the release or visibility change.
- **Roadmap owner:** maintains planned work and release sequencing.

One person may hold more than one role only when the repository owner records
the exception in the pull request or in this document.

### Current assignment

- **Criteria owner, release owner and roadmap owner:** @mrmasa88, the
  repository owner. This document records that exception.
- **Reviewer:** @renoyang66. From 2026-12-07 this review is optional (see
  Review before merge).

A change to this assignment is a versioned update of this document.

## Escalation

If the response or decision target is missed, the contributor may link the
request to the repository owner for escalation. The dates and any reason for
delay are recorded in the pull request.

## Review before merge

Every change reaches `main` through a pull request. Branch protection requires
the seven checks listed in `branch_protection.json` to pass on the pull request
head, strict and enforced for administrators. From 2026-12-07 it requires no
approving review and no code-owner review.

The merging maintainer checks the pull request under this policy on its exact
head. Before **Squash and merge**, the release owner reads back the branch
protection and confirms that all seven required checks passed on that head.
For a release pull request, the release owner also checks each line of the
release train checklist and records the disposition of any line that cannot
be confirmed. The designated code owners and reviewer may review any pull
request. Their review is optional. The acceptance criteria remain binding
for every category.

Until 2026-12-07, runtime, skill, packaging, security, and governance changes
required one qualified review before merge, and documentation-only changes
could use maintainer review.
