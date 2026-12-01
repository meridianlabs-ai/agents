# tests/

The repo's unit tests, run by CI (`.github/workflows/tests.yml`) on every PR
and every push to main. They check the workflows and composites as text
and run their lifted `run:` steps against stubs; a live run is still
validated by the hosted canaries and smoke workflows (AGENTS.md → Testing a
change). The reusable agent workflows, their stubs and the Atlas sync were
removed with their tests (decision: Ransom, 2026-12-01).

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
- `test_app_token_minting.py` — the landing smoke example mints the
  machine account's token unconditionally, as a land job must; no workflow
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
- `test_approval_at_head.py` — the merge queue's approval-to-head binding
  (`skills/merge-approved-prs/approval_at_head.py`): the decision on canned
  review/commit payloads (approved at head; approved then pushed; no
  approval; approval then changes requested by the same reviewer; an
  approver without write access; comments never override a verdict; the
  SHA, not commit dates, is the binding) and the command line end to end
  against a stub `gh` on PATH (GETs only, `--paginate` on the lists, the
  exit codes, a head that moves during the check). Also lifts the skill's
  promotion checkout block from `SKILL.md` and runs it against local repos
  (the approved commit is checked out and merged; a tip moved after the
  check stops it before anything is checked out; the External path is
  `test_merge_external.py`) — and checks that every upstream merge request and
  re-approval in the skill names the pushed commit, that the External path
  runs `checks_at_head.py` before its checkout, and — lifting the ts-mono
  step 3 block with the helper and `gh` stubbed — that the companion merge
  happens only after `companion_mergeable.py` passes on the head as it is
  then, pinned to the SHA it returned, and never after a failed recheck.
  Also runs the CHANGELOG-section check (`changelog_check.sh`) and the
  conflicted-paths script (`conflicts.sh`) SKILL.md points at (finding
  4628737): entries carrying apostrophes, backticks, `$(…)`, quotes
  and regex specials are each reported with their heading and none of them
  runs (the check fails on an entry under a released heading, a dropped
  entry, or a copy under both), and a conflicted file name with spaces,
  quotes and `$(…)` is inspected without reaching the shell's parser.
- `test_merge_external.py` — the merge queue's External path
  (`skills/merge-approved-prs/external.sh`, Claude Security 4773883 and
  4773882), run for real in a linked worktree of a local clone whose
  config points `core.hooksPath`, `core.fsmonitor` and a required filter
  driver at relative paths the contributor's tree supplies (plain git on
  that tree runs them all): `start`, `commit` and `push` run none of them;
  the approved commit is checked out detached and a moved head is refused
  before any checkout; with the contributor's head named `main` and named
  after an existing local branch, the clone's branches, HEAD and
  `.git/config` are unchanged and the merge lands on their fork through
  `HEAD:refs/heads/<branch>`; conflicts (a hostile file name among them)
  are listed and the commit waits for their markers to go — of any size
  git accepts (`1001`, `+12`, `0012`; the attribute parsed as git parses
  it) or a size the resolution then changed in `.gitattributes`, staged first, committed around the script, or in a path
  whose attributes (`-diff`, a `binary` diff driver) make `git diff
  --check` skip it (`conflict_residue.py` reads the blobs), while a marker
  line main already carries passes; file names with pathspec magic are
  literal; the SKILL.md block's detach step runs pinned after a promotion
  and after an earlier External item (a bare checkout there runs the
  previous tree's fsmonitor); a CHANGELOG
  entry under a release fails the commit and the push; a rejected push is
  reported, never forced; the push needs `maintainerCanModify` and a HEAD
  built on the approved commit; the primary clone and a branch worktree
  are refused.
- `test_merge_queue.py` — the merge queue's lookup (`SKILL.md` section 1),
  lifted and run against a stub `gh` serving two GraphQL pages: the TSV
  lists the Merge-stage items from every page, a failed page fails the
  block, and the query pages the board 100 items at a time with only the
  Stage, linked-PR and content fields (issue and PR cards), never
  `gh project item-list`.
- `test_checks_at_head.py` — the merge queue's deferral of External PR
  trees to upstream CI (`skills/merge-approved-prs/checks_at_head.py`,
  Claude Security 4122327 criterion 2): the decision on canned payloads
  (the base branch's required checks from its rules; a required check that
  never reported, is pending or failed; a failed or pending non-required
  check; `skipped`/`neutral` pass as on GitHub; app-id matching; a
  non-success commit status; no required checks configured fails closed;
  the head must be the approved SHA) and the command line end to end
  against a stub `gh` (GETs only, the rules `--paginate`d with a required
  check on a later page enforced, explicit check-run paging by
  `total_count`, exit codes).
- `test_companion_mergeable.py` — the merge queue's check of a ts-mono
  companion's own review state before merging it
  (`skills/merge-approved-prs/companion_mergeable.py`, Claude Security
  4121986 criterion 2): approved at head passes whatever the diff;
  regenerate-only (a trusted author's same-repo PR against `main` modifying
  only `generated.ts`) passes; a hand-written change without approval, an
  approval on an older head, a diff outside the generated set, an untrusted
  or fork author, a removed/added/renamed generated file and a closed PR all
  skip with both reasons; the generated set is pinned; the machine account
  (User and App logins, `TRUSTED_AUTHORS`) is trusted as an author by name
  but its own approval is looked up and refused like anyone's without write
  access (`approval_at_head.TRUSTED_LOGINS` stays empty: it may not approve,
  Ransom 2026-09-16); the command line against a stub `gh` (GETs only, the
  head re-read, cached lookups).
- `test_skills_lib.py` — `skills/lib`, the helpers the local skills share
  (`skills/THREAT_MODEL.md`): `trusted_login` (the machine account by name,
  other logins by a write-access lookup that fails closed and is cached per
  repository; no other App, and no value not shaped like a login, is ever
  looked up), `check_pr`, `genuine_proxy`, `proxy_upstream_pr`,
  `pin_git_config` against a clone whose hooks, fsmonitor and filter
  drivers (one defined only in the worktree's own config) resolve into the
  tree, `rendered_refs`, and `outbound.py`'s `defang`, `defang-review` and
  plain-text commit-message scan (complete listings only). Also fails when
  a skill script defines its own copy of a shared helper.
- `test_post_upstream_review.py` — `skills/post-upstream-review/gather.sh`
  and `post.sh` against a stub `gh` (Claude Security 4773885, 4773877): the
  findings comment is chosen only from the machine account or a
  write-access author, an outsider's newer findings-shaped comment stops
  the run naming them, other Apps are never looked up, the proxy must be
  labelled External and written by the machine account or a write-access
  maintainer (a hand-seeded proxy passes, an outsider's does not), its
  `Upstream PR:` line under upstream, a review of yours
  newer than the trusted comment is a double relay; the review is sent as
  a file with `gh api --input` (no `-f` fields), rebuilt from the checked
  fields, defanged, with the footer and the head it was mapped against;
  `APPROVE` and malformed reviews are refused; a reference to another
  upstream issue or PR (by a stand-in for GitHub's renderer) is refused
  unless allowed; a changed findings comment, a moved head or a closed PR
  refuses the post; the audit comment names both the review and the
  findings comment.
- `test_skill_resolution.py` — the trust rule in `skills/checkout/checkout.sh`
  and `skills/promote/promote.sh`, run against a stub `gh` that answers from
  fixtures and logs every call: a chip from a personal fork or an untrusted
  author is refused (naming it and the reason) before any write, the
  permission lookup admits write-access collaborators and fails closed, the
  External-proxy body line is honoured only on a genuine proxy, and promote
  refuses ambiguity without `--pr`, resolves with it, and falls back to
  closing refs / the branch convention when no chip exists. The upstream PR
  body: the `Upstream issue:` header is believed only in /import's shape from
  a trusted author, bare refs are qualified, and a stub `gh api markdown`
  (standing in for GitHub's renderer) finding any other upstream reference,
  or rendering the qualified fork PR body differently from the original in
  the fork's context (code, link destinations; the stub mints fresh math,
  diagram and footnote identifiers per render, as GitHub does, and those
  alone do not count), makes promote refuse before
  any write; a trusted header's `Fixes #<up>` is prepended even when the
  body quotes one. promote's review verdict counts only a trusted or
  write-access author's; a `claude[bot]` verdict is ignored. Acceptance paths
  run through `--dry-run` only; the test clone's remote is non-routable.
  Except checkout's External path (Claude Security 4629158, 4629155), run
  for real against local repos: an outsider's upstream PR head named
  `meridian`, carrying `.claude/settings.json`, `.mcp.json`, `CLAUDE.md`,
  `CLAUDE.local.md`, `AGENTS.md`, a `post-checkout` hook the clone's
  `core.hooksPath` would resolve, and a `.gitmodules` adding a submodule
  and an out-of-tree "ts-mono" path, lands detached in a worktree outside
  the clone at the SHA the API reported — the local `meridian`, HEAD,
  branch config and `.git/config` unchanged, nothing of the tree in the
  clone, the hook never run, the submodule never initialised, the ts-mono
  companion never looked up (the stub's `gh pr checkout` emulation shows
  the unfixed behaviour fast-forwarding `meridian` and running the hook);
  a head that moved since the read and a non-SHA `headRefOid` are refused;
  a rerun reuses a clean worktree and refuses a dirty one. Destination
  aliases are refused with the clone and every other worktree unchanged: a
  relative root, a `..` traversal, a symlinked ancestor or a symlink at the
  path resolving into the clone, a directory inside another linked worktree
  (pre-created or not), a stranger's directory and a registered worktree on
  a branch. Inherited command-running configuration is inert on the first
  run and on reuse: a relative `core.fsmonitor`, and `filter.*` smudge,
  clean and process drivers (one `required`) selected by the contributor's
  `.gitattributes`, all pointing at scripts the tip supplies (a plain
  worktree add of the same tip runs them), leave no marker and the clone's
  config untouched — including drivers an `includeIf gitdir:` condition
  defines only inside the linked worktree, discovered after `worktree add
  --no-checkout` and before the first checkout. Registered worktree paths
  are read NUL-delimited and captured losslessly (a `$(…)` capture drops a
  trailing newline), so a worktree whose path holds an embedded or one or
  two trailing newlines still bounds the destination, reached through a
  newline-free symlink alias from the clone and from inside that worktree,
  with and without a pre-created parent, and a destination path with a
  newline — lexical or after resolution — is refused. The diff and removal
  recipes SKILL.md gives the operator are lifted from its ```sh block and
  run, with a worktree root holding a space, a tab, a glob character, a
  `$VAR`, both command-substitution forms, both quote characters and
  backslashes (the path enters the recipe as heredoc data, never as
  command text), against an inherited clean filter and textconv driver:
  no marker, no substitution run, the worktree gone and pruned, unrelated
  sibling files intact; the plain in-worktree status the skill no longer
  recommends does run the clean filter. Promotions keep `gh pr checkout`.
  promote's ts-mono companion counts only from `meridianlabs-ai/ts-mono` by
  a trusted author, looked up on ts-mono (a same-named PR from a personal
  fork, or by an untrusted author, is refused and noted; two that qualify
  are exit 6 before any write, and a failed or truncated listing is exit 5
  before any write), and on the create path the branch's commit
  messages (upstream `main...<branch tip>`, compared in the fork) are
  refused with exit 5 before any write when one references an upstream
  issue or PR other than the import's, or when the listing fails or is
  incomplete; the adopt path lists none.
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
- `test_import.py` — `skills/import/import.sh` against a stub `gh` that
  answers the upstream issue from a fixture and records the created title
  and body: every trigger phrase and loop marker in the copied title and
  snapshot is de-fanged before `gh issue create` (Claude Security 4629154 —
  the fork issue is posted under the importing maintainer's login, whom the
  gate authorizes), the import's own shape (`Upstream issue:` first line,
  `---` rule, qualified `#N` refs) survives, `--dry-run` previews the
  de-fanged title and creates nothing, and ordinary text is copied
  unchanged.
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
