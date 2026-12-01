# tests/

The repo's unit tests, run by CI (`.github/workflows/tests.yml`) on every PR
and every push to main. Run them with `uv run python3 -m pytest -n auto`
from the repo root (AGENTS.md → Testing a change).

- `test_dependabot_merge.py` — the Dependabot merge job
  (`.github/scripts/dependabot_merge.py`, against a fake `gh`) and its
  workflow: the policy file's shape; the `updated-dependencies` block of a
  real grouped commit message; each rule before the policy (the
  `no-auto-merge` label, a push to the branch by anyone but Dependabot in
  its activity record, a head that moved, the App's approval at the
  current head; a PR with auto-merge on gets the approval alone); the policy (GitHub Actions
  not allowed, bump types per dependency type, `always_ask`, a grouped PR
  needing every package allowed, a missing update-type); the required
  checks from every ruleset and when they count as passed; the repository
  skips (no required checks, no approval rule in a ruleset, an approval
  rule that keeps stale approvals,
  auto-merge or squash merging off); no write in a
  dry run, the default; in a live run an approval then a squash merge, or
  auto-merge, each pinned to the checked head; a repository without
  required checks skipped; and the workflow running live (`--live`, a token
  with Pull requests and Contents write), its key only in the
  `dependabot-merger` environment, every action pinned by SHA.
- `test_ci_workflow.py` — the CI workflow itself (`.github/workflows/tests.yml`):
  the full suite on every PR and push to main with no path filter, a
  read-only token, no `secrets.` reference, no `pull_request_target`, every
  checkout with `persist-credentials: false`, actions pinned by SHA and
  nothing that could start an agent.
- `test_app_token_minting.py` — no workflow hardcodes the machine
  account's User identity in a `git config`, and no tracked file names the
  retired PAT.
