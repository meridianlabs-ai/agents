# tests/

The repo's unit tests, run by CI (`.github/workflows/tests.yml`) on every PR
and every push to main. They check the workflows and composites as text
and run their lifted `run:` steps against stubs; a live run is still
validated by the hosted canaries and smoke workflows (AGENTS.md → Testing a
change). The reusable agent workflows, their stubs, the Atlas sync and the
local skills were removed with their tests (decision: Ransom, 2026-12-01).

- `test_validate_manifest.py` — the land job's manifest validator
  (`.github/scripts/validate_manifest.py`): one valid manifest, one failing
  case per rule — including the per-caller issue policy (`allowed-issue-labels`
  / `allowed-issue-assignees` / `max-issues`) and `refuse-pr` under the triage
  workflow's actual land inputs, against forged manifests; the PR-label
  policy (`allowed-pr-labels`: the dev gate's read, which a manifest's
  `pr.labels` may not exceed — Claude Security 4628441; the loops' `[]`
  and the reviewer's `refuse-pr`, issue #138); the review fields
  refused on every caller but the reviewer's (`allow-review`), and the
  fix-agent fields (`pr`, `replies`, `resolve_threads`, `handoff_body_file`,
  `handback`) refused under `refuse-bundle`, each against the forged manifest
  its finding describes; and the land job's `pr-draft` / `pr-assignees`
  inputs, shape-checked as `--pr-draft` / `--pr-assignees` (a malformed
  value is a usage error) and refused as `pr` manifest keys. The posting
  bounds of step 3 of design/untrusted-agent-job.md: `--comment-numbers
  event` (a comment or `pr.issue` on another number), `--max-comments` and
  `--max-review-comments` (4773341), the reviewer's land inputs against
  the design review's probe manifest (one review plus 51 `issues[]`
  comments on another issue), and the defaults keeping today's acceptance.
- `test_import_codex_final.py` — the `import-codex-final` composite's
  script (`.github/scripts/import_codex_final.py`): a regular file owned by
  the expected user is copied byte for byte; a symlink (to a runner file, or
  dangling), a directory, a FIFO (without blocking), a file owned by someone
  else and an unknown owner are refused with no copy and a stale copy
  removed; oversize input is truncated. Its `dir` mode (the Claude agent's
  landing directory): regular single-link files of the expected owner
  copied into a fresh 0700 directory; symlinks, hard links, another owner's
  files, bad names (logged escaped), directories, FIFOs, unreadable and
  over-cap files skipped; the aggregate byte and file-count caps refusing
  the whole import; a stale or symlinked destination replaced, never
  followed; and the composite's step in both modes with its defaults
  (finding 4628447).
- `test_npm_pins.py` — the `npm-pins` composite and the npm installs it
  versions: its step, lifted from its action.yml, outputs the exact
  versions in `package.json` and refuses a range, a tag, a prerelease or a
  missing package. Structural checks: the canary runs codex-action on the
  pin and checks `codex --version`;
  every workflow or composite line that starts with `npm install` names a
  pinned version and refuses an empty one; the composite's outputs map to
  its step; and Dependabot watches the manifest with a 7-day cooldown.
- `test_land_helpers.py` — the `land` composite's `lib.sh` helpers (de-fang,
  retry, open-or-adopt PR — a draft only on create when asked, an adopted
  PR's draft state untouched — and the branch-existence probe against a stub
  `gh`, the landing-failure hint), the `pr` step lifted and run against a
  stub `gh` (`pr-draft` on create, `pr-assignees` on create and adopt, a
  failed assignment recorded rather than failing the step, and the Report
  step naming it and failing the run) and
  the git sequence its fetch/push steps rely on (bundle above the start SHA;
  unbundle into an empty bare repo; refuse a moved branch; push without
  `--force`), run against local repos — including `emit-landing`'s `write`
  step, lifted from the action and run against those repos (its `withhold`
  input packaging a moved HEAD as a lost bundle, with the reason in
  `error`), and the
  `workflows` guard, lifted the same way: what the push would change on
  origin, listed from the branch's live tip or, for a new branch, from the
  run's trusted start (the caller's `start-sha`) while the base tip descends
  from it, never from the manifest's `start_sha` (a start shifted onto a
  fork PR's head or an old base commit still names the file; Claude
  Security 4628444); a protected change merged to the base during the run
  lands, while the agent's own protected change is still refused — with a
  new branch cut from a configured non-default base (the fork's `main`
  under a `meridian` default) run through the lifted `fetch` step too.
  The same guard under the caller's tier-2 opt-in
  (`allow-build-config`): build and dependency files land, `.github/`,
  agent instructions and settings stay refused and so does a build file
  they link to or import, a link at a build file is no longer followed,
  and the refusal line and the Report hint leave out the build group; the
  two lists split lib.sh's whole list.
- `test_trusted_start.py` — the run's trusted start (Claude Security finding
  4628444, criterion 2): the validator refuses a bundle whose `start_sha` is
  not the land job's `start-sha`, or any bundle when that input is empty,
  with the forged manifests run through the real script before any fetch
  (a fork PR's head, an old base commit — both reachable on a local origin
  and both refused); and the wiring — the land composite hands its
  `start-sha` to the validator before the fetch, and
  `examples/landing-smoke.yml` carries the gate → checkout → land shape a
  direct `land@main` caller needs.
- `test_land_helpers.py` also runs the `land` composite's `plan` step: a
  `handback` on a manifest with no bundle is dropped unless the caller's
  `allow-no-change-handback` is "true" (the loops pass the agent step's
  success), a bundled one is never touched, and the drop reaches the final
  report (4628734); every hand-back is dropped under `allow-handback`
  "false", and `stage-override` replaces or removes the manifest's
  `stage`. The Post step replies only to the PR's own review comments
  (a foreign id skipped and recorded, a repeat dropped), and a codex
  review flagged `review` gets the review marker after the de-fang.
  Inline review comments stop after a 403 or 429 (one attempt, then none
  more) or after three failures in a row, never over 422s, and the rest go
  into the follow-up comment (4773341). The
  de-fang registry test requires every marker the removed consumers
  (pr-feedback-context, the Atlas sync, the loop gates) keyed on to be
  broken by `defang` or appended by `land` (4773878 and its siblings,
  4773875). The
  `workflows` step refuses a mode or type change with the same blob
  (4773337) and reads a path starting with `:` literally (4773336), and
  `import_candidates` follows the CLI's import rule (4774319).
- `test_app_token_minting.py` — the landing smoke example needs no
  secret: it uses its land job's own token, with write scopes granted only
  to that job; no workflow
  or composite hardcodes the User's identity in a `git config`; the retired
  PAT is named by no tracked file outside `design/`. It also holds the text
  helpers (`jobs`, `steps`, `code_lines`) the other structural checks share.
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
- `test_codex_path.py` — the codex path's runner-side search path (Claude
  Security 4628448): the `assert-runner-only-path` check `create-codex-user`
  runs before its grant and `reclaim-codex-workspace` runs after codex
  (a workspace entry by path or symlink — inward, outward, and through an
  intermediate symlink component or a writable symlink parent — a relative
  or empty entry, an entry or ancestor the user can write, a not-yet-existing
  entry the user could create, the sticky-directory exception, a symlink
  loop, a clean PATH, ownership as authority — an owned read-only
  directory, an owned sticky parent, an owned 0755 executable — the files
  inside an entry followed through their symlinks (into the workspace, to a
  writable file, to a file in a replaceable directory, a chain, a shared
  chain probed once), a sticky directory accepted for one child vouching for
  no other use (a missing sibling, the directory itself, a dangling link into
  it — each after the safe child), `protect` making a writable or owned image hop or
  file runner-only instead of refusing and never touching the workspace,
  and the check's own probes resolving through the pinned system PATH —
  `sudo` is a stub answering the ownership and writability probes from a
  list and mode bits; the system directories the check is handed are a
  small fixture image under the test's directory — `bin -> usr/bin`,
  symlinked tools into the real binaries' directories, an
  /etc/alternatives chain — never the host's real /bin or /usr/bin, and a
  check that lists a directory outside the test's own fails the test); the
  reclaim and `emit-landing`'s `write` step run against a
  PLANTED `.venv/bin` of `sudo`, `git`, `find`, `jq` and friends first on
  the job PATH and touch none of it, and both pin the system PATH;
  `provision-fallback` writes nothing to GITHUB_PATH under
  `add-to-path: false`; the user is created, checked, then granted, and
  `create-codex-user`'s `reset-home` mode re-checks and pins PATH (and is
  codex-only); `Create codex user`'s first step strips ACLs from and makes
  runner-only each toolcache tree on the job PATH (once per tree, nothing
  outside the toolcache); and the canary's `codex-action-path` job runs the
  real codex-action, with no key or prompt, between the user and the
  reclaim, after the same setup-node step codex-action runs. `create-codex-user`'s create
  steps run against a logging `sudo` for its `user` and `grant` inputs: the
  codex sequence unchanged by default, `claude-agent` with its landing dir,
  system `safe.directory` and `/opt/meridian-agent` and none of the codex
  parts, `grant: none` without the workspace grant, and an unknown user or
  grant refused before any command; `reclaim.sh` (the reclaim's body) for
  either user, run twice in a row with the agent tampering in between
  (idempotent), and refusing an unknown user. `codex_path_smoke.sh` is the
  hosted-runner counterpart (`.github/workflows/codex-path-smoke.yml`): the
  same lifted bodies with the real codex user, image PATH and sudo — and,
  as a second matrix leg, the claude-agent user (`SMOKE_USER`), where it
  also checks that the launcher's root-owned `/opt/meridian-agent/bin`
  passes on the job PATH — plus a control job showing the runner pick a
  planted interpreter when the venv IS on GITHUB_PATH.
- `test_claude_agent_launcher.py` — the `claude-agent-launcher` composite
  (design/executed-paths-residual.md → The launcher). The wrapper
  (`claude`) run from a throwaway `/opt/meridian-agent` layout against a
  stub `sudo` (keeps the handoff) and a `git` that answers `ls-remote`
  with a chosen status: the five MCP servers the action composes and any
  server holding a privileged token dropped, a caller's clean server kept,
  variadic and `=` forms rewritten; a privileged token elsewhere (argv,
  built env, git helper, settings, `.git/config`) refusing the launch;
  job-token mode proceeding with the job token as `GH_TOKEN`; a
  `github_token` override other than the job token treated as privileged;
  malformed and file-path `--mcp-config`, `plugin` and a second
  `--settings` refused; `--version` and non-action calls passed through;
  the env allow-list; the origin URL reset and the snapshot retaken; and
  no lookup on origin whatever branch is checked out (launch step 6 is
  retired). The composite's `context-dir` check, lifted: a plain
  runner-owned directory under `$RUNNER_TEMP` the agent user cannot write,
  and not one the launch already binds. `agent_ns.py`'s pure parts: the
  handoff format, the bind plan per grant mode and with a context
  directory (read-only, last), the POSIX ACL encoding, the action-process check against a
  fake `/proc`, the run-file and handoff-file checks. The composite as
  text (order, root-owned installs, every value the wrapper and the
  namespace read is recorded, the pinned-version pattern against sample
  `run.ts` files), the isolation check's arguments, and `reclaim.sh`'s
  removal of the WIF ACL and the agent's config dir (real xattrs on Linux).
  The namespace itself is not run by any test here or in CI: the hosted
  canary's `claude-launcher` job stops at an intentional refusal before the
  namespace exists. Successful-launch coverage is step 5's real-model runs,
  and adversarial probing is left to Claude Security scans
  (design/executed-paths-residual.md → Testing; decision: Ransom,
  2026-09-24).
- `test_agent_schedulers.py` — the agent users are denied cron and at
  (Claude Security finding 4773340, criterion 1):
  `create-codex-user/deny-schedulers.sh` against a scratch `/etc` appends
  the user once to `cron.deny` and `at.deny`, on its own line, creating
  the files when missing, and fails when an allow file lists the user;
  the create mode runs it right after the user exists.
- `test_engine_job_isolation.py` — the composites behind the engine
  boundary (Claude Security findings 4628446 and 4629153), lifted and run
  against stubs:
  `provision-fallback`'s dispatch (a `$RUNNER_TEMP` copy under `sudo -u
  codex -H` when `user` is set, the recipe directly otherwise, a caller
  recipe handed over as a `$RUNNER_TEMP` file and refused when it is not
  bash, a failing sudo fails the step), `provision.sh` against stub
  `curl`/`uv` (`uv sync --frozen`, with the `dev` extra and group only when uv.lock records them, a stale lock included, a caller
  recipe replacing them after the uv bootstrap, the `.git/info/exclude`
  lines, the `GITHUB_PATH` appends made only when that file is there),
  `create-codex-user`'s `codex-home.sh` (a planted `config.toml` symlink
  and a stray file are replaced by the profile and the server-info file;
  the link's target is untouched; given the provisioning's `bin`
  directories it appends them, ahead of the PATH sudo gives the user, as
  the `shell_environment_policy.set` PATH of codex's commands, and refuses
  an empty or relative entry or a character a TOML literal string cannot
  hold, and puts the two bwrap pin directories first, refusing without
  them), `pin-bwrap.sh` against stub `sudo`/`apt-get`/`stat`/`install`
  (installs bubblewrap when missing, refreshing the lists and retrying on a
  failed install and giving up after three; re-creates the link pin and
  the copy pin, each holding only `bwrap`, in trees that share nothing but
  `/`; refuses a binary, copy or directory hop that is not root's alone and
  a pin the codex user could write) and its `reset-home` step (kills,
  then the pin when there are bin directories, then the home script with
  the `bin` input; refuses while `pkill` keeps finding codex processes).
- `test_secret_delivery_canary.py` — the engine-isolation canary's own
  shape: it reads no secret but the two sentinels, keeps a daily
  off-the-hour schedule beside its push and dispatch triggers, and skips
  every job for a Dependabot-triggered run and gates it on nothing else.
- `secret_delivery_scan.py`, `fixtures/hostile-checkout/` and
  `fixtures/callers/` are not tests but the hosted canary's pieces
  (`.github/workflows/engine-isolation-canary.yml`): the root-run scanner
  that counts synthetic sentinel secrets in the runner processes' memory,
  the hostile `setup.py` build backend the provisioning-boundary job
  installs as the codex user, and the four representative caller projects
  (with the `codex_provision` recipe each caller's stub would set and the
  checks that its interpreter/Node version, dependency groups and lockfile
  came out as intended, run as the codex user; ts-mono-like also carries a
  turbo `gate` the canary runs by name under `codex sandbox`, and checks
  that it fails under sudo's reset PATH alone) —
  `fixtures/callers/README.md` has the table.
- `test_cache_mode.py` — agent jobs get read-only Actions cache access
  (Claude Security 4629157; design/agent-cache-scope.md), as structural
  checks on the workflow text: the canary's called workflow declares
  exactly one top-level `cache-mode: read` before `jobs:` and no job
  overrides it; no `cache-mode` in `.github/workflows/` or `examples/` is
  anything but `read` or `none`, except the canary's `control` job, listed
  by file and job.
  The enforcement itself is checked by the dispatch-only
  `.github/workflows/cache-mode-canary.yml`: a called workflow under
  `cache-mode: read`, on a trusted trigger its caller sets no mode for,
  sees the mode, and neither a mode-aware client's save (skipped) nor a
  mode-ignoring client's save (refused by the service) leaves an entry,
  while a write-mode control job's save does. That workflow's `Check` step
  is lifted and run here against a stub `gh` and `curl`: green only when
  exactly the control entry exists and restores, each job's "Set up job"
  line shows its mode, and the probe's log shows the client's skip and the
  service's `cache write denied:` refusal; red, with the reason, otherwise.
- `test_ci_workflow.py` — the CI workflow itself (`.github/workflows/tests.yml`):
  the full suite on every PR and push to main with no path filter, a
  read-only token, no `secrets.` reference, no `pull_request_target`, every
  checkout with `persist-credentials: false`, actions pinned at their major
  tag and nothing that could start an agent; and the canary's "Stage the
  fixture" step leaving out this repository's own pyproject.toml and
  uv.lock.
