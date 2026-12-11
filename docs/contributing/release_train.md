# Release train

New and updated skills ship in weekly releases of the `agent-skill-assay` package.

## Weekly cadence

- There is one fixed weekly cut-off. Work finished by the cut-off ships that week; later work takes the next release.
- A week with no finished work has no release.
- Patch versions follow in order: v0.1.4, v0.1.5, and so on.

## How a skill reaches a release

- Each skill is prepared on its own branch and changes only `skills/<category>/<name>/` and `docs/skills/<name>.md`.
- The shared files are generated once per release with `python scripts/registry_sync.py --write`: the catalog index, the ROADMAP release table, the install-extras tables, the category table, the `cat:` labels and the extras in `pyproject.toml`. `--check` runs in the test suite.
- To test a skill branch locally, run `python scripts/registry_sync.py --write`, then `pytest skills/` and `pytest tests/`, then restore the files the generator changed (`git restore`) and commit only the skill paths.
- Every new skill must meet the [standard profile](../../CONTRIBUTING.md#standard-profile): deterministic, no model call. Its pre-merge guards run by machine and look for common mistakes. The merging maintainer checks the pull request under the [Review SLA](../../governance/REVIEW_SLA.md).

## What a release pull request contains

- The bundles and their catalog pages, and the generated shared files.
- Any new category, registered with `python scripts/registry_sync.py --add-category <name> --purpose "<text>"`.
- The version in `pyproject.toml` and `CITATION.cff`, and the `CHANGELOG.md` section. Its Added list has one line per skill that starts with `` `<category>/<name>`: ``.
- In the body: the checklist below, the closing keywords for the shipped skill requests, and one short note per skill on any difference from its request.

Before opening it, run `python scripts/registry_sync.py --release-check v0.1.N`.

## Checklist

- [ ] The seven required checks are green on the pull request head.
- [ ] Each set of skills in this release closed its review with no open Critical or High finding.
- [ ] The per-skill standard-profile checks ran by machine and passed.
- [ ] The public-text lint is clean.
- [ ] No file outside the skill paths changed, other than generated shared files and the release files (version, changelog, citation).

## Merge and publication

- The release owner reads back the branch protection before **Squash and merge**. On the exact pull request head, confirm mergeability and that each of the seven checks named in the [branch protection specification](../../governance/branch_protection.json) passed. Verify every checklist line against the evidence for that head. If a line cannot be confirmed, hold the pull request for the release owner's recorded decision and use checked wording that accurately reflects the evidence. Approving reviews and code-owner reviews are optional.
- Push the tag only after all seven required checks pass on the exact squash commit.
- The GitHub Release publishes the package to PyPI. An install-and-load check then runs in a fresh virtual environment.

## After the pull request is opened

- Open the release pull request with its final head and keep it frozen. The withdrawal procedure below is the only exception to the freeze.
- Record a later Medium or Low defect for a later release only when the release still meets every mandatory requirement. Hold the pull request for a recorded release-owner decision if a finding at any severity makes a public statement false, breaks a required contract, or triggers a stop condition. Closing it and opening a separately checked successor is one possible disposition.
- A skill may be withdrawn after opening only for a confirmed Critical or High defect and with the release owner's documented authorization. Record the revised skill list and updated hashes, obtain any required new clearance for the revised public text, and run the full test suite fresh. Confirm all five checklist lines and the seven required checks again on the resulting exact head before squash merge.
