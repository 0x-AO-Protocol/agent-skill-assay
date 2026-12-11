# Contributor Contract Changelog

## Review SLA 1.2.0

- From 2026-12-07, a pull request into `main` needs zero approving reviews and
  code-owner review is optional. The seven required checks stay, strict and
  enforced for administrators. Before squash merge, the release owner reads
  back branch protection and confirms the required checks on the exact pull
  request head. The designated reviewer and code owners may review any pull
  request.
- Acceptance criteria 1.2.0: criterion 6 states what the review policy requires.
- The branch-protection specification records the review settings, the release
  train explains the merge procedure, and CODEOWNERS records the path owners.
- `CONTRIBUTING.md` says that maintainers cut releases through a release pull
  request.
- This pull request leaves the contributor contract unchanged.

## norms-1.1.0

- Added the stable norm N-6, Standard profile, and mapped it to the build jobs
  in `ci_checks.yaml`.
- Acceptance criteria 1.1.0: pull requests merge by squash merge only, and
  every skill bundle outside the frozen legacy set meets the standard profile.
- Review SLA 1.1.0: the current role assignment is recorded.

## norms-1.0.0

- Initial versioned contributor contract for Agent Skill Assay.
- Added stable and provisional norm labels.
