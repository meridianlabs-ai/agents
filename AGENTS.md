# AGENTS.md — working on the `agents` repo

Instructions for any agent making changes in this repository. (This is the
agents repo's *own* instructions. The cross-repo *shared* instruction system —
distributing common rules to all Meridian repos — is designed in
[design/shared-instructions.md](design/shared-instructions.md) but **not yet
implemented**; there is no shared block here yet.)

## What this repo is

Shared agent infrastructure for Meridian: composite actions that other
repositories' workflows call, the Dependabot merge job, hosted canaries,
local skills and design docs. The reusable agent workflows (`claude.yml`,
`claude-review.yml`, `claude-auto.yml`, `claude-auto-review.yml`), this
repo's own caller stubs, the example stubs, the rollout script and the
hourly Atlas sync were removed (decision: Ransom, 2026-12-01): agent work
runs from maintainers' workstations. The conventions below that describe
the agent jobs now apply to the composites and to the workflows elsewhere
that still call them.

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
- `.github/actions/*` — composite actions (`assert-no-persisted-credential`,
  `create-codex-user`, `provision-fallback`, `claude-agent-launcher`,
  `reclaim-codex-workspace`, `import-codex-final`, `model-provenance`,
  `emit-landing`, `land`, `assert-runner-only-path`, `post-pr-comment`,
  `set-stage`, `npm-pins`, `drop-runner-root`, `reset-origin-url`).
  Four workflows in other repositories call the first nine at `@main`
  (meridianlabs-ai/actions `inspect-ai-ci-perf.yml` and
  `triage-test-failures.yml`, meridianlabs-ai/inspect_flow
  `inspect-update.yml`, meridianlabs-ai/ts-mono `dependabot-fix.yml`);
  `create-codex-user`, `claude-agent-launcher` and
  `reclaim-codex-workspace` use `assert-runner-only-path`, and `land` uses
  `post-pr-comment` and `set-stage`; the canary uses `npm-pins`. They are
  removed once those four workflows are replaced.
  Referenced fully-qualified
  (`meridianlabs-ai/agents/.github/actions/<name>@main`) so they resolve
  regardless of what the job checked out.
  `emit-landing` (end of the untrusted agent job: bundle + manifest →
  artifact) and `land` (the trusted land job's body: validate, push, post,
  stage) are the landing plumbing from #79 — design/architecture.md → Landing
  job; the manifest schema is in `.github/actions/emit-landing/README.md`.
- `.github/scripts/validate_manifest.py` — the land job's manifest validator
  (stdlib only; fails closed). `tests/` holds its pytest suite, the
  composites' tests and the skills' tests: `python3 -m pytest -n auto` from
  the root.
- `examples/landing-smoke.yml` — a smoke test for `emit-landing` and `land`,
  copied to a branch to run.
- `design/` — rationale and history; read [design/architecture.md](design/architecture.md)
  before changing how the composites work. Its descriptions of the removed
  workflows are history.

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
  Anchored agent PRs (`claude/issue-N-*` branches) get NO card — the board's
  model is track-the-issue, link-the-PR; their issue is the card. If you
  notice an untracked open item, backfill it. (Deliberately instructions,
  not a workflow: creators here are instruction-bound sessions or anchored
  loop PRs, and a board-add workflow would need org-PAT secrets on
  pull_request_target for near-zero marginal coverage — decision: Ransom,
  2026-08-26.) PRs fixing a tracked issue should say `Fixes #N`: closing
  refs are NATIVE here (PRs base on the default branch, unlike the fork),
  so GitHub creates the Development chip and closes the issue on merge —
  no chip sweep involved; `Refs #N` stays for PRs that must not close
  their issue. Stage moves and stage cleanup on close are manual.
- **Every PR requires agent review before merge**; include a short review
  summary in its PR description and address findings on the branch.

- **The `@main` contract is load-bearing.** Workflows in other repositories
  call the composites at `@main`, so a change merged here is live there
  immediately. Change deliberately; prefer backward-compatible edits to
  composite inputs.
- **No write-capable `cache-mode`** (Claude Security 4629157;
  design/agent-cache-scope.md): never add one anywhere in
  `.github/workflows/` or `examples/` (tests/test_cache_mode.py; the
  canary's control job is its one listed exception).
- **No git credential is ever written to the workspace** (issue #61,
  2026-09-09): every checkout runs `persist-credentials: false`, and every
  runner-side `git fetch`/`push` authenticates through a step-scoped
  credential helper defined in that step's `GIT_CONFIG_*` env. Copy an
  existing block verbatim: every copy reads the token from the ONE variable
  name `GIT_TOKEN` (composites set `GIT_TOKEN: ${{ inputs.<token> }}`; the
  helper runs under `sh` without `set -u`, so a block that names a variable
  the step never set fails silently with an empty password), and the helper
  key is `credential.${{ github.server_url }}.helper`, not the generic
  `credential.helper`, so no other host is ever answered with the token. The
  token is the job token for reads, the machine account's minted app token
  for pushes that must trigger CI. When adding a git network call to a
  workflow or composite, give its step that env — never rely on
  `.git/config`, and never put a token in a URL or an `http.*.extraheader`.
  A URL credential WINS over a
  helper (git never consults one when the URL carries auth). The action
  rewrites `remote.origin.url` to carry its token, which in every agent
  job must be the job token (`github_token: ${{ github.token }}`); the
  launcher's wrapper resets the URL before the Claude agent starts, and
  nothing after the post-agent reclaim fetches or pushes, so the
  post-agent `reset-origin-url` step is retired (design/untrusted-agent-job.md
  → What stays in the untrusted job; the composite stays for direct
  callers). Keep the post-agent reclaim directly after the action step,
  `always()`-gated on the agent user's creation, and put no git call
  between the action and the reclaim. On the
  codex path, the
  `reclaim-codex-workspace` step runs unconditionally right after codex
  (`if: always() && steps.codexuser.outcome == 'success'`): it kills any
  process still running as codex, refuses a redirected git dir
  (`.git/commondir`, symlinked `.git`) and any embedded repository codex
  added (a nested `.git/config` is executed by the landing step's `git
  status`/`git add` and no restore or pin reaches it — compared against the
  list `Create codex user` snapshots, so a caller's provisioning may leave
  one), takes `.git` back and revokes the codex group's write grant on it
  and on the workspace root, restores the pre-codex `.git/config`, moves
  `.git/hooks` aside and appends `core.hooksPath`/`core.fsmonitor=false`
  to the restored config (hooks and the index are files a restore cannot
  cover, and `git fetch`/`git status` run hooks too, not just `git
  commit`) — so keep every later git-running step gated on its success
  (a step that reports the reclaim's failure tests `!= success`, not
  `= failure`, so a reclaim cancelled mid-run skips its git calls too) and
  put nothing that runs git between codex and it. Right after it, `import-codex-final` copies codex's final
  message out of the codex-owned `$RUNNER_TEMP/codex` (opened once with
  `O_NOFOLLOW`, refused unless a regular codex-owned file) to
  `$RUNNER_TEMP/codex-final.md`; every later reader — the commit subject,
  `resolve-reported-threads`, the summary body — takes that copy, and no
  runner-side step opens a path under the codex-owned dir (finding
  4628447: a planted symlink would have had the runner publish its
  target). The landing steps additionally pin
  `GIT_DIR`/`GIT_COMMON_DIR`/`GIT_WORK_TREE`, `GIT_CONFIG_GLOBAL=/dev/null`
  and the same two `core.*` keys by env as belt and braces; the guard pins
  the git dir, `GIT_CONFIG_GLOBAL` and `core.fsmonitor=false` the same way
  (`ls-files` runs no hooks); and every post-codex `git status` passes
  `--ignore-submodules=dirty`; keep all of that when touching them. **The
  job PATH is part of the same machinery** (finding 4628448, 2026-09-22;
  hygiene, but kept, since step 7 of design/untrusted-agent-job.md left
  the codex jobs no credential beyond the agent's own): the runner
  prepends every `GITHUB_PATH` entry to every later step's PATH and
  resolves each step's shell interpreter through it, so a directory
  the codex user can write there — a workspace venv, after the grant —
  would hand codex the `sudo`, `bash` or `git` the first post-codex step
  runs as `runner`. Never put a path under `$GITHUB_WORKSPACE` on
  `GITHUB_PATH` in a job that runs codex (the codex jobs provision with
  `provision-fallback` `user: codex`, whose recipe runs under `env -i` and
  cannot reach `GITHUB_PATH`; codex's own commands get the composite's
  `bin` directories on their PATH from codex's `config.toml`, which
  `create-codex-user`'s `reset-home` mode writes, and that PATH is never
  the job's); `create-codex-user` walks every
  hop of every PATH entry (symlink targets too) before the grant, refuses a
  workspace hop, makes a codex-writable hop outside the workspace
  runner-only (the image ships `/opt` and `/usr/local/bin` mode 777) and
  refuses to start codex if one stays writable; its `reset-home` mode and
  the reclaim repeat the check without the repair
  (`assert-runner-only-path`); and every post-codex composite — and the
  `reset-home` step, which runs after provisioning as codex — pins `PATH`
  to the root-owned system directories (`system-path`, no `/usr/local`)
  before its first command; a new post-codex step should too.
  openai/codex-action's own setup-node adds the toolcache Node's bin to
  the job PATH, so every codex job runs `Set up Node for codex-action`
  (the same pin and node-version) before `Create codex user`, which makes
  that Node's whole toolcache tree runner-only; keep the two equal when
  codex-action changes them.
  `tests/codex_path_smoke.sh` runs all of it on a hosted runner. See
  design/architecture.md → No persisted git credentials,
  design/codex-engine.md → Hook-safe landing and → Runner-side search
  path.
- **The agent job's shape** (Claude Security findings 4628446 and 4629153,
  2026-09-22; design/executed-paths-residual.md → Shape of a Claude job):
  the removed reusable workflows ran one untrusted job per engine, and the
  composites still encode that job's shape for the workflows that call
  them. Never add a secret reference to an agent job: a referenced secret
  reaches the runner whatever the step's `if:` says. In an agent job
  nothing from the checkout runs as the runner: no `uses: ./...`, and
  provisioning is `provision-fallback` with the engine's agent user (and
  the caller's recipe as `recipe`). In a Claude job it is `user:
  claude-agent`, placed after `create-codex-user` with `user:
  claude-agent`, followed by the pre-agent reclaim
  (`reclaim-codex-workspace` with `user: claude-agent`), then
  `claude-agent-launcher`, whose `executable` output the claude-code-action
  step names as `path_to_claude_code_executable` (with
  `classify_inline_comments: "false"`); the post-agent reclaim is that
  step's first successor, and every later git-running step is gated on it.
  In a codex job provisioning comes after `Create codex user` and is
  followed by `Reset codex home` (`create-codex-user` with `mode:
  reset-home`) before the codex-action step. The runner keeps its sudo
  (the reclaims need it); the agent's uid never has it, and the Claude
  launcher checks that before the action step and again inside the agent's
  namespace. Once the agent user exists the runner writes nothing into the
  workspace until the reclaim, and the agent's files reach the runner only
  through `import-codex-final` after the reclaim. This uid machinery is
  defence in depth and hygiene, not the boundary, since the Claude GitHub
  App's uninstall (2026-10-01); keep the rules anyway.
  `tests/test_engine_job_isolation.py`, `tests/test_codex_path.py` and
  `tests/test_claude_agent_launcher.py` test the composites.
- **The WIF IDs in the workflows are identifiers, not secrets** — don't treat
  them as sensitive, and don't add API-key secrets; auth is Workload Identity
  Federation.
- **Keep the README user-facing** (what the repo holds and how to use it)
  and put rationale / operator detail in `design/`.
- Match existing YAML style; GitHub-expression splices (`${{ … && … || '' }}`)
  are how optional flags are composed into `claude_args`.

## Adding or changing a workflow

These rules hold with the conventions above. The threat model they protect
is in [THREAT_MODEL.md](THREAT_MODEL.md).

- No secret of the machine account, and no other secret this repository
  controls, in any job that runs an agent or code from a checkout the org
  does not fully control. Not in `env:`, not as an action input, not through
  a composite. The model credential is the one known exception, and it is
  workload identity federation only. No long-lived model key is
  referenced by any job. How an agent job provisions is under "The agent
  job's shape" above. Every claude-code-action step
  passes `github_token: ${{ github.token }}`, and a job requests
  `id-token: write` only where it uses Workload Identity Federation. The
  Claude GitHub App was uninstalled on 2026-10-01 (step 6 of that
  design). Since 2026-10-05 it is installed only on the repositories
  Claude Security scans (decision: Ransom, 2026-10-05; design/architecture.md
  → Claude GitHub App scan windows). It is no longer kept suspended between
  scans (decision: Ransom, 2026-12-01): while its installation is active,
  any job there with `id-token: write` can mint its token, which has
  Workflows write. `claude[bot]` is trusted nowhere,
  and any `claude[bot]` activity is unexpected. A new OIDC
  trust, whether a cloud role, a publisher or a model provider, pins
  `job_workflow_ref` or its own workflow file and never matches on
  `repository_owner` alone.
- The Anthropic federation rule (`fdrl_01GpNgJm9jE6ZfvcqoJYQL2Y`) admits
  only the workflows it names, each at `refs/heads/main`: the three direct
  callers (inspect_flow `inspect-ai-main-failure.yml` and
  `inspect-update.yml`, ts-mono `dependabot-fix.yml`) by `workflow_ref`
  (decision: Ransom, 2026-09-30; applied 2026-10-01; design/architecture.md
  → Why the IDs aren't secrets). Its entries for this repo's four reusable
  workflows name files removed on 2026-12-01. A new workflow that calls
  claude-code-action directly needs its own entry in the rule, made by an
  org admin in the Anthropic Console.
- No `${{ inputs.* }}`, event text or step output inside a `run:` block; pass
  it through `env:` and expand it as a quoted variable.
  The skills under `skills/` that a maintainer's local agent runs with their
  `gh` login follow the same rule for text from a PR or its tree — entry
  text, file names, branch names, titles: a quoted variable, the environment
  or stdin, never a value pasted into a command template (finding 4628737).
- Every author check goes through `TRUSTED_LOGINS` or a permission lookup
  that fails closed; never a substring of a comment or issue body.
- Every write the agent asks the machine account for goes through the
  landing manifest and the `land` composite, from a job that checks out
  nothing. A trusted gate may
  write before the agent runs (acknowledgement, stage, labels, counters),
  never after.
- Mint the machine account's token first in each trusted job, with the
  narrowest `repositories` and `permission-*` inputs, and read it from
  `steps.mint.outputs.token` only.
- Run `actionlint` as well as `python3 -m pytest -n auto` (Testing a change)
  before opening the PR.

## Testing a change

The unit tests are in `tests/` (tests/README.md lists what each file
covers): `uv sync --locked`, then `uv run python3 -m pytest -n auto` from
the root (pytest and pytest-xdist come from uv.lock). `-n auto` runs one worker per core; the suite spends
its time starting processes, so a serial run takes several times longer.
Without pytest-xdist, or for a single file or test, leave `-n auto` out.
Run it before pushing any change to a workflow, composite, example,
skill or script. CI runs the same command
on every PR and every push to main (`.github/workflows/tests.yml`, check
`tests / pytest`; no secrets, read-only token), so drift between the
composites and the tests that lift their steps shows up on the PR.

What that check covers is the workflows and composites as text and their
lifted `run:` steps against stubs: the validator, the composites' scripts,
the codex PATH boundary. What it does not cover is a live run — GitHub's
expression evaluation, the real actions, auth, the models. Those are
validated by the hosted canaries and smoke runs (`codex-path-smoke.yml`,
`root-boundary-smoke.yml`, `engine-isolation-canary.yml`,
`cache-mode-canary.yml`) and by the runs of the workflows in other
repositories that call the composites.

## Don't

- Don't commit secrets (there are none here by design).
- Don't break the pristine-`main` / `meridian` invariants on the inspect_ai
  fork (see design/architecture.md → The inspect_ai fork).

## Reviewing other people's pull requests

Unless a maintainer asked for your review, submit any review on someone else's pull request as a **Comment**, never **Approve** or **Request changes**. In this repository those are maintainer decisions: a non-maintainer's verdict doesn't count toward merging and misleads the author about where their PR stands. Put any confirmation or concern in the comment text, and say that you are an AI agent and not a maintainer. This does not apply to agents acting for project maintainers.
