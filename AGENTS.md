# AGENTS.md — working on the `agents` repo

Instructions for any agent making changes in this repository. (This is the
agents repo's *own* instructions. The cross-repo *shared* instruction system —
distributing common rules to all Meridian repos — is designed in
[design/shared-instructions.md](design/shared-instructions.md) but **not yet
implemented**; there is no shared block here yet.)

## What this repo is

The Dependabot merge job, this repo's CI and design docs. Agent work runs
from maintainers' workstations: the GitHub Actions agent workflows, the
composite actions they used, the hosted canaries that tested them and the
Atlas sync were removed (decision: Ransom, 2026-12-01).

- `.github/workflows/dependabot-merge.yml` — the hourly Dependabot merge job
  (`.github/scripts/dependabot_merge.py`, policy in
  `.github/dependabot-merge-policy.yml`): as the GitHub App
  `meridian-dependabot-merger`, whose key lives in the `main`-only
  `dependabot-merger` environment, it approves and merges (or turns on
  auto-merge for) the Dependabot PRs the policy allows, in every repository
  the App is installed on. Design:
  [design/dependabot-merge.md](design/dependabot-merge.md).
- `.github/workflows/tests.yml` — this repo's CI (workflow `name: tests`): the
  full suite, `python3 -m pytest -n auto`, on every PR and push to main, with
  a read-only token and no secrets (see Testing a change).
- `tests/` — the unit tests; tests/README.md lists what each file covers.
- `design/` — design docs. [design/architecture.md](design/architecture.md)
  covers what this repo runs, the inspect_ai fork and the Claude GitHub App.

## Conventions

- **All changes land via PR; main rejects direct pushes** (repo ruleset;
  policy: Ransom, 2026-08-26). The ruleset requires no GitHub approvals,
  but the agent review requirement below still applies.
- **Make changes from a throwaway worktree, not the primary clone**
  (Ransom, 2026-08-27): Ransom works in his checkout (IDE open,
  in-progress state), so never branch-switch it — `git worktree add
  <scratch>/<name> -b <branch> origin/main`, work there, push, remove
  the worktree. Applies to every change, including quick doc PRs.
- **This repo's work is tracked on the Atlas board** (org project 1,
  `PVT_kwDOC7YMCM4BU68p`). When you open an issue or a STANDALONE PR here,
  add it to the board in the same breath — and assign Ransom (`ransomr`):
  the board's working views filter on `assignee:@me`, so an unassigned
  item is invisible to him. Add with:
  `gh api graphql -f query='mutation($p:ID!,$c:ID!){addProjectV2ItemById(input:{projectId:$p,contentId:$c}){item{id}}}' -f p=PVT_kwDOC7YMCM4BU68p -f c=<node_id>`.
  If you notice an untracked open item, backfill it. (Deliberately
  instructions, not a workflow: creators here are instruction-bound
  sessions, and a board-add workflow would need org-PAT secrets on
  pull_request_target for near-zero marginal coverage — decision: Ransom,
  2026-08-26.) PRs fixing a tracked issue should say `Fixes #N`: closing
  refs are NATIVE here (PRs base on the default branch, unlike the fork),
  so GitHub creates the Development chip and closes the issue on merge —
  no chip sweep involved; `Refs #N` stays for PRs that must not close
  their issue. Stage moves and stage cleanup on close are manual.
- **Every PR requires agent review before merge**; include a short review
  summary in its PR description and address findings on the branch.
- **No git credential is ever written to the workspace** (issue #61,
  2026-09-09): every checkout runs `persist-credentials: false`. A step
  that fetches or pushes authenticates through a step-scoped credential
  helper defined in that step's `GIT_CONFIG_*` env, reading the token from
  `GIT_TOKEN`, under the key `credential.${{ github.server_url }}.helper`
  so no other host is answered with it. Never rely on `.git/config`, and
  never put a token in a URL or an `http.*.extraheader`: a URL credential
  wins over a helper.
- **Keep the README user-facing** (what the repo holds and how to use it)
  and put rationale / operator detail in `design/`.
- Match existing YAML style. Actions are pinned to a commit SHA with a
  `# vX.Y.Z` comment, which Dependabot moves.

## Adding or changing a workflow

These rules hold with the conventions above. The threat model they protect
is in [THREAT_MODEL.md](THREAT_MODEL.md).

- No secret in any job that runs code from a checkout the org does not
  fully control: not in `env:`, not as an action input. `tests.yml` runs
  every PR's code, so it holds none.
- A job requests `id-token: write` only where it uses an OIDC trust. On a
  repository where the Claude GitHub App is installed, such a job can mint
  the App's token, which has Workflows write
  ([design/architecture.md](design/architecture.md) → The Claude GitHub
  App). A new OIDC trust, whether a cloud role, a publisher or a model
  provider, pins `job_workflow_ref` or its own workflow file and never
  matches on `repository_owner` alone.
- No workflow here runs an agent: agent work runs from maintainers'
  workstations (decision: Ransom, 2026-12-01).
- No `${{ inputs.* }}`, event text or step output inside a `run:` block; pass
  it through `env:` and expand it as a quoted variable.
- Every author check goes through a permission lookup that fails closed;
  never a substring of a comment or issue body.
- Mint a GitHub App's token first in its job, with the narrowest
  `repositories` and `permission-*` inputs, and read it from
  `steps.mint.outputs.token` only.
- Run `actionlint` as well as `python3 -m pytest -n auto` (Testing a change)
  before opening the PR.

## Testing a change

The unit tests are in `tests/` (tests/README.md lists what each file
covers): `uv sync --locked`, then `uv run python3 -m pytest -n auto` from
the root (pytest and pytest-xdist come from uv.lock). Without
pytest-xdist, or for a single file or test, leave `-n auto` out. Run it
before pushing any change to a workflow or script. CI runs the same command
on every PR and every push to main (`.github/workflows/tests.yml`, check
`tests / pytest`; no secrets, read-only token).

The tests cover the workflows as text and the merge job's script against a
fake `gh`. They do not cover a live run: GitHub's expression evaluation,
the real actions and auth. The merge job's hourly runs show those.

## Don't

- Don't commit secrets (there are none here by design).

## Reviewing other people's pull requests

Unless a maintainer asked for your review, submit any review on someone else's pull request as a **Comment**, never **Approve** or **Request changes**. In this repository those are maintainer decisions: a non-maintainer's verdict doesn't count toward merging and misleads the author about where their PR stands. Put any confirmation or concern in the comment text, and say that you are an AI agent and not a maintainer. This does not apply to agents acting for project maintainers.
