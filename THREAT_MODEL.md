# Threat model

The trust boundaries, guarantees and by-design decisions of the workflows in
this repository. To report a vulnerability, see [SECURITY.md](SECURITY.md).

**Status, 2026-12-01.** The reusable agent workflows (`claude.yml`,
`claude-review.yml`, `claude-auto.yml`, `claude-auto-review.yml`), their
stubs and the Atlas sync were removed (decision: Ransom, 2026-12-01). What
follows still describes them; read it as the shape the remaining composites
(`create-codex-user`, `claude-agent-launcher`, `reclaim-codex-workspace`,
`import-codex-final`, `emit-landing`, `land` and the rest) implement for
the workflows in other repositories that call them. The Claude GitHub App
is no longer kept suspended between Claude Security scans (decision:
Ransom, 2026-12-01), so the scan-window statements below no longer hold:
while the App is installed, any job in a scanned repository with
`id-token: write` can mint its token.

## Trust boundaries

Untrusted: the content of any pull request and every fork head; the text of
issues and comments (the fork is public, so any GitHub account can write
there); test output, CI logs and artifacts; dependency alerts and anything
an agent reads or installs while it works; every file an agent job leaves
behind, the landing manifest included; Actions cache entries saved by any
run an outsider can influence.

Trusted: upstream `main` of `UKGovernmentBEIS/inspect_ai` and the default
branches of Meridian repositories; the machine account under its two logins
(`meridian-marvin[bot]`, the GitHub App, and `i-am-marvin`, the User it
replaced); and accounts whose write access a permission lookup has verified.

## Guarantees

Each of these holds on `main`; the ones that can be read from the workflow
text are checked by the tests under `tests/`.

- A job that runs an agent holds nothing the agent may not have: its
  read-only job token, the declared model credential, and an OIDC request
  token no relying party exchanges for more (the Claude GitHub App was
  uninstalled from Meridian repositories on 2026-10-01; since 2026-10-05
  it is installed on the scanned repositories only and suspended outside
  Claude Security scan windows, the exception under By design). No token
  of the machine account or of any App reaches it. Every claude-code-action step
  passes the job token as `github_token`, so the action does not ask for a
  Claude App token either (design/untrusted-agent-job.md, steps 1, 4 and
  6). So a compromise of anything in an agent job, its `runner` and root
  included, gains nothing the agent lacks. That holds for the codex jobs
  since step 7 of that design: their model credential is federated too
  (the `OPENAI_API_KEY` bullet below).
- No job of the agent workflows can save to the GitHub Actions cache: every
  reusable workflow declares `cache-mode: read`, which the platform enforces
  on the job's token, so nothing an agent does or a caller's setup nests can
  place content in a cache a trusted workflow restores (Claude Security
  finding 4629157; design/agent-cache-scope.md).
- No job references `OPENAI_API_KEY`. The codex jobs authenticate to
  OpenAI by API Platform workload identity federation
  (design/untrusted-agent-job.md, step 7): the `openai-wif-proxy` step
  exchanges the job's GitHub OIDC token for a short-lived token of a
  service account in a spend-capped CI project, holds it in a runner-side
  forwarder that renews it before it expires, and never writes it to a file
  or a log. OpenAI's mapping matches only the four reusable workflows at
  `refs/heads/main`, on the events the stubs use, for the Meridian audience
  and organization; adding an agents workflow or a trigger event means
  editing the identity provider's transforms, not the mapping. Each
  reusable workflow still runs each engine in a job of its own (`agent` and
  `agent-codex`, `review` and `review-codex`, `fix` and `fix-codex`), the
  trusted gate's `engine` output selecting exactly one at the job level,
  which GitHub evaluates before dispatching a job: a secret a step
  references is delivered to the job's runner whether or not that step's
  `if:` ends up true (the runner builds its `secrets` context from the job
  message before any step runs), which is why the key, while the codex jobs
  used one, was referenced in the codex job alone (Claude Security finding
  4629153). Measured, not assumed: the hosted canary
  (design/credential-separation.md → section 6) shows a
  referenced-but-skipped secret in the runner's memory and none in a job
  that references nothing, although the caller passed it and a sibling job
  referenced it — delivery is scoped per job. The same canary, in the
  agent workflows' own gate/agent/land shape, finds neither the App
  secrets the gate and land jobs reference nor the OpenAI key a stub may
  still pass in either agent job's runner memory.
- In an agent job of either engine nothing from the checked-out tree
  executes as the runner: a caller's `claude-setup` action is not run, and
  the shared provisioning recipe (uv and a dev-install of the checkout, the
  tree's own build backend, or the caller stub's `provision` recipe) runs as
  the engine's unprivileged agent user — `codex`, or `claude-agent` on the
  Claude jobs — after that user exists and before the agent step, so a head
  the pipeline itself produced from an outsider's issue text meets the same
  boundary as the agent itself: no sudo, no GitHub write token, no OIDC
  request token, no view of the runner's processes (finding 4628446,
  criterion 1; on the Claude jobs since design/executed-paths-residual.md,
  plan step 5). Between that provisioning and the agent step every process
  running as the agent user is killed; on codex jobs the codex home is
  re-created, on Claude jobs `.git` is reclaimed before the action's
  prepare runs git in the workspace. The runner writes nothing into the
  workspace in that interval, so nothing provisioning left behind reaches
  the action's runner-side reads. The Claude CLI itself runs as
  `claude-agent` in its own PID and mount namespace, started by a
  root-owned wrapper that refuses to launch it if a token other than the
  job token appears anywhere in its argv, environment, settings or
  `.git/config`, that drops the MCP servers the action composes, and that
  gives it the read-only job token as its only GitHub credential; inside,
  it sees no host process and nothing under the runner's home but the
  workspace, its landing directory, the review scratch copy, the Workload
  Identity directory and, for the dev agent, a read-only directory of the
  images its context links.
  After the agent, a reclaim kills whatever is left, removes its Workload
  Identity access and credential cache, and takes `.git` back before any
  runner-side git; the agent's landing files reach the runner only through
  an owner-checked, `O_NOFOLLOW`, size-capped copy. Both agent users are
  in `/etc/cron.deny` and `/etc/at.deny`, so neither can use cron or at to
  start work on the host after the kills: cheap depth, not a boundary
  (Claude Security finding 4773340, criterion 1; criterion 2 is
  design/untrusted-agent-job.md steps 1, 4 and 6). A hosted canary
  exercises the codex boundary and the secret delivery against a hostile
  checkout and synthetic secrets (design/credential-separation.md → section
  6), and the Claude launcher up to its launch; adversarial probing of the
  Claude agent's namespace is left to Claude Security scans (decision:
  Ransom, 2026-09-24). On the Claude jobs all of this is defence in depth
  outside a scan window: the job holds nothing the agent may not have
  (the first bullet), so a step from the agent user to `runner` gains
  nothing, and the reclaims keep the bundle and landing files the agent's
  final state. The same holds on the codex jobs since step 7 of
  design/untrusted-agent-job.md, which left them no model key.
- A `settings` input that names a file is read only from inside the
  workspace, as a regular file of at most 64 KiB with no `..` and no
  symlink anywhere on its path, opened `O_NOFOLLOW`. Anything else fails
  the compose step and the agent does not start. So a symlink committed in
  the checkout cannot make a runner file outside it the agent's settings
  (Claude Security finding 4773338; design/untrusted-agent-job.md →
  Implementation plan → step 0).
- The uid an agent runs as has no passwordless sudo and no other route to
  root when the agent step starts, on both engines: the agent is the
  `codex` or `claude-agent` user, which never has sudo and is in no group
  but its own and `runner`'s. On the Claude jobs the launcher checks it
  from that user — no sudo, no Docker, Yama `ptrace_scope` 1 or more —
  before the action step, and again inside the agent's namespace right
  before the CLI starts, together with no readable process memory or
  environment of another user and no runner command file, and fails the
  job otherwise. The runner keeps its sudo in both engines' jobs: the
  reclaims after the agent need it (decision: Ransom, 2026-09-24, option
  a, which retired the Claude jobs' `drop-runner-root` step; the composite
  stays for a caller that runs an agent as the runner, and a hosted smoke
  workflow checks it). Claude Security finding 4629153, criterion 2;
  design/architecture.md → No root for the agent uid. Like the provisioning
  bullet above, this is defence in depth on both engines' jobs, where root
  holds nothing the agent lacks.
- Every write an agent asks the machine account for lands through a manifest that a stdlib
  validator accepts in full, in a fresh job on a fresh runner that checked out
  no code; a refused manifest causes none of the actions it requested. The
  trusted gate's own writes before the agent runs (acknowledgement, stage,
  labels, counters) and the land job's final error report are deterministic
  and not agent-controlled. The commits a manifest carries build on the
  run's start as the gate read it before the agent ran, never on a start the
  agent job names: the land job refuses a bundle whose `start_sha` is any
  other commit before fetching it.
- On the four reusable workflows' land jobs every post lands on the run's
  own issue or PR: `comments[]` and the "opened a pull request" note
  (`comment-numbers: event`), replies only to the PR's own review comments,
  and thread resolutions only on the PR's own threads. Follow-up issues are
  refused (`allowed-issue-repos: ""`). Comments are capped at five and the
  reviewer's inline comments at fifty (Claude Security 4773341). Every agent
  body passes the de-fang, which breaks every marker a consumer keys on in
  a machine-account comment, the codex reviewer's old `engine: codex`
  footer and atlas_sync's reopen record included; a test pins the list
  (4773878, 4773339, 4773881, 4773886, 4773889, 4773875). The dev agent's
  hand-back needs a bundle and a run its gate put in the loop's hands, and
  the reviewer's stage move rests on its land job's own read of the `auto`
  label. The validator and the land composite enforce all of this on the
  fresh runner, so none of it rests on the composers in the agent job.
  Direct callers of the composite get the same rules through its inputs,
  and keep the old defaults until those flip
  (design/untrusted-agent-job.md → Land enforces what the composers
  enforced).
- The machine account's tokens are minted per job, for one repository and the
  permissions that job uses, from the GitHub App's secrets, and are revoked at
  job end.
- Whether a comment, label or issue-body line is believed is decided by its
  author's login or verified write access, never by the text itself. The
  hourly Atlas sync counts a ts-mono companion's loop markers only from
  such an author, on a same-repository PR such an author opened, and its
  merge gate finds a companion by branch name only among such PRs. The
  machine account's login alone does not make a comment the sync's own:
  land posts agent text under it. The sync recognises its own recovery
  reopen by the reopen event's actor and by a comment it posted and then
  edited to name that event and itself. Land never edits a comment. Text a
  maintainer republishes from the public upstream tracker (`/import`) is
  de-fanged before it is posted under their login, and `claude.yml`'s trigger
  check reads no body or title text on an opened issue whose first line is
  the import's `Upstream issue:` line. Nor does it on an issue transferred
  into the repository, whose `opened` event names the transferring account
  as the actor while the text is the original author's: it reads an opened
  issue's body and title only when their author is the actor and the event
  is no transfer, and checks that author's write access. A label or a later
  comment on such an issue is judged by its own author.
- A label the machine account applies is a write, not a decision, and never
  starts the dev agent: `claude.yml`'s trigger check refuses both of its
  logins on the `auto`/`claude` label path as it does on text. The machine
  account's `auto` label on a PR is accepted by the loop gates because it
  was written for a trusted decider: a write-access human's opt-in on the
  issue or in a comment, verified before the label was written, or a
  trusted caller workflow's standing policy (a maintainer's decision in a
  workflow file, such as inspect_flow's scheduled PRs), never a per-item
  decision from untrusted input. Two checks keep that true for the PR the
  dev agent opens for an issue: the gate counts the issue's `auto` label as
  the opt-in only after reading who applied it most recently — a human
  account holding write access, looked up fail-closed; a triage account's
  label, a bot's or the machine account's own is not an opt-in and the run
  stays one-shot — and the land job's validator refuses a manifest whose
  `pr.labels` names a label the gate did not read (`allowed-pr-labels`, the
  gate's read passed verbatim), so a manifest rewritten in the agent job
  after the composing step cannot have the machine account label the PR
  `auto` or switch its engine (Claude Security findings 4628438 and
  4628441, 2026-09-22). The input defaults to none (`[]`), so a land
  caller that does not pass it has every labelled `pr` refused rather
  than applied, and a caller whose standing policy labels its PRs
  (inspect_flow's scheduled workflows) names those labels in the input
  (issue #143). The loops' land jobs (`claude-auto.yml`,
  `claude-auto-review.yml`) pass an empty `allowed-pr-labels`, since a
  round never labels a PR, and the reviewer's passes `refuse-pr`, since it
  never opens, adopts or labels one, so none of the three can have the
  machine account apply `auto` or an `engine:*` label (issue #138). Where
  a caller's agent job is untrusted after it has read third-party input
  (the triage workflow in `meridianlabs-ai/actions`), the land job's
  `allowed-issue-labels`, `allowed-issue-assignees`, `max-issues` and
  `refuse-pr` inputs are
  enforced by the validator on the fresh runner, so its manifest cannot
  commission the autonomous agent — through an issue label, or through a
  PR opened, adopted or labelled for a branch already on origin — however
  the artifact was produced (Claude Security finding 4628345, 2026-09-22).
- Only the reviewer's land job (`claude-review.yml`, the one caller that
  passes `land`'s `allow-review`) may carry a review: the validator refuses
  `review_verdict`, a `review`-flagged comment and inline review comments on
  every other caller, so a forged manifest on the dev agent's or a loop's
  land job cannot post the machine account's verdict. Under the reviewer's
  `refuse-bundle` it refuses the hand-back, hand-off, thread resolutions,
  replies and PR operations a read-only reviewer never owes, so a forged
  review manifest cannot re-trigger the reviewer from its own land job
  (Claude Security findings 4628442 and 4628439, 2026-09-22); its
  `refuse-pr` states the PR-side refusal on its own (issue #138).
- The machine account's GitHub App has no Workflows permission, so a CI
  agent's commit that touches `.github/workflows/` fails at the push. (The
  Claude GitHub App does have Workflows write; see the scan-window bullet
  under By design.)
- No runner-side step after a Codex run resolves a command, or its shell
  interpreter, through a directory the codex user can write or replace.
  Since the codex jobs federate this is hygiene, not the reason a runner
  compromise there is harmless: the runner holds no credential beyond the
  read-only job token and the model credential. A
  job that may run codex puts nothing under its workspace on
  `GITHUB_PATH`; before the codex user is given write access to the
  checkout, every hop of every PATH entry (symlink targets included) and
  every file inside an entry that the user owns, can write or reaches
  through a symlink is checked: one inside the workspace fails the job, one
  the user owns or can write outside it — the hosted image ships `/opt` and
  `/usr/local/bin` world-writable — is made runner-only first and fails the
  job if it stays the user's, so codex never runs behind a hijackable
  search path; the
  reclaim step repeats the check after codex without the repair, and every
  post-codex composite runs its commands with `PATH` pinned to the
  root-owned system directories. Codex cannot add to the job PATH itself:
  the per-step `GITHUB_PATH` file is runner-only. openai/codex-action
  does add one: its Node setup puts the toolcache's Node bin on the job
  PATH, and the image ships that directory writable by the codex user. So
  the codex jobs run the same Node setup, same pin and version, before
  the codex user exists, and the whole toolcache tree of that Node (which
  the image ships codex-writable, with default ACLs) is made runner-only,
  ACLs removed, before codex-action installs the CLI into it. A hosted
  canary runs the real codex-action, with no key or prompt, between the
  two checks, and fails if anything in that tree is codex-writable. A hosted smoke workflow
  runs the check and the post-codex steps against a planted venv with the
  real codex user (Claude Security finding 4628448, 2026-09-22;
  design/codex-engine.md → Runner-side search path). The Claude jobs run
  the same checks for the `claude-agent` user (in `create-codex-user`, the
  launcher and both reclaims); the one directory the claude-code-action
  step adds to the job PATH is the launcher's root-owned
  `/opt/meridian-agent/bin`, and the smoke workflow runs its cases for that
  user too. There they are hygiene outside a scan window: a runner
  compromise in a Claude job gains nothing the agent lacks.
- A `bwrap` the codex user plants is never the one that sandboxes codex's
  commands. Those commands get the provisioned tools' directories on their
  PATH (codex's `config.toml`; never the job PATH), and the directories are
  codex-writable, while codex's Linux sandbox runs the first `bwrap` on
  that PATH that, resolved, is not under the command's working directory.
  So before writing the PATH, the codex jobs install the distribution's
  bubblewrap and put two root-owned directories first on it: one holding
  only a link to `/usr/bin/bwrap`, one holding only a copy of it under
  `/var/lib`. No working directory but `/`, where codex excludes nothing,
  contains both, so one of them is always taken. The PATH is not written
  if the binary or any directory on the way is not root's alone. The
  hosted canary plants a `bwrap` in each of the three writable directories
  and checks that codex's sandbox runs none of them from the workspace,
  `/usr`, `/usr/bin`, `/var/lib`, either pin directory, `/tmp` or `/`, and
  that it does reach one with only the link pin and cwd `/usr`, and with
  no pin (decision: Ransom, 2026-09-24; design/codex-engine.md → Tools in
  the codex sandbox).
- The reviewer runs only when a trusted commenter asks for it, except inside
  the `@auto` loop, where the machine account requests each round's review.
- A CI-fix round acts on the PR its failed run is bound to, not on the
  number the caller forwarded: the gate reads the run back from the API
  (this repository's own failed `pull_request` run, on the forwarded
  branch, its latest attempt), requires the run's actors — who started it
  and who re-ran it — to be the machine account or write-access accounts,
  and binds it to the one same-repo PR from that branch that was open when
  the run was created, at the run's head SHA, whose timeline records no
  retarget since the run was created; that base is what the runner merges,
  and the land job derives the whole context again before pushing. Two PRs
  sharing a branch, a run started or re-run by an account without write
  access, a run re-run, a branch pushed or a PR retargeted at any point
  after the run stop the round rather than guess, before any counter, stage
  move, merge or model work; the runner merges exactly the base tip the
  gate read. A Claude step that fails lands nothing and keeps its attempt —
  the action's execution-file output is not launch evidence, so the step's
  outcome decides what lands. Every round counts against the cap, one whose
  agent step never ran included: the agent job writes its own outputs, so
  nothing it reports can show that the agent never ran (decision: Ransom,
  2026-09-29; Claude Security 4628734 and 4628735 were the refund's earlier
  gaps). In both loops a manifest with no bundle posts the `@review`
  hand-back only when the agent step succeeded, so a round that landed
  nothing and did not complete cannot re-arm the loop, and the review-fix
  stall check keys on the recorded tip. What this establishes is the run's head commit, the base
  branch it was merged into and the base tip that is merged now, and that
  no other PR can be the run's origin — not which PR GitHub considered the
  trigger, not the merge commit the run built, and not the base tip it
  merged, since the API carries none of them. Those limits are accepted as
  the loop's, and two PRs sharing a head fail closed until one is closed and
  a new commit pushed (decision: Ransom, 2026-09-22; the @auto design's
  Binding the failed run to its PR → Decisions, removed 2026-12-01, in git history).

## By design, not a finding

- The settings denies on push and posting verbs are guard rails, not the
  boundary: the agent's `gh` holds the read-only job token, and its
  replies, thread resolutions and comments go through the landing
  manifest. The `claude[bot]` comments posted while the Claude GitHub App
  was installed (until 2026-10-01) stay on the repositories, and nothing
  trusts them: verdicts come only from the machine account or a caller's
  `reviewer_login`, and a `claude[bot]` `@review` counts only where a
  caller's `allowed_bots` or `review_allowed_bots` names it (both empty by
  default). Nothing should post as `claude[bot]` now: the workflows land
  as the machine account and the scanner only reads, so any `claude[bot]`
  push, comment, label, review or PR is unexpected.
- The Claude GitHub App is installed on the repositories Claude Security
  scans, because its hosted scanner needs it, and only there (decision:
  Ransom, 2026-10-05). An org owner keeps the installation suspended
  outside scan windows. A suspended installation's API access is blocked,
  so the first guarantee holds outside a window. While the installation
  is active, any job on a selected repository with `id-token: write`,
  every agent job included, can exchange its OIDC token for an App token:
  the exchange checks only that the OIDC `actor` has write access, with
  no per-workflow policy. The App's permissions include Actions, Checks,
  Contents, Discussions, Issues, Pull requests, Repository hooks and
  Workflows, all read and write. So during a window the first guarantee
  does not hold on the selected repositories: a runner compromise in an
  agent job could mint a `claude[bot]` token with all of those,
  workflow files included. That residual is accepted, and kept small: a
  window is short and quiet (no agent run triggered there, the scheduled
  agent workflows disabled for it), and ends with the re-suspension
  confirmed by a dispatch of the engine isolation canary from `main`,
  whose Claude App exchange probe must be refused. The canary's daily
  run expects the same refusal, so an installation left active fails it
  within a day (design/untrusted-agent-job.md → Implementation plan →
  step 6 → Suspended except during scan windows).
- The Claude agent can read its model credential: the Claude CLI makes the
  Workload Identity exchange itself (the declared exception, decision:
  Ransom, 2026-09-23). Anthropic's federation rule admits only the
  workflows that use it, each at `refs/heads/main`: this repository's four
  reusable workflows and three direct callers in inspect_flow and ts-mono
  (decision: Ransom, 2026-09-30; applied 2026-10-01). Tokens are refused
  unless `job_workflow_ref` matches a listed reusable workflow or
  `workflow_ref` matches a listed direct caller. For reusable jobs, this
  pins the called workflow, not the caller's workflow or ref.
- A caller without the two app secrets still runs the dev agent, degraded:
  pushes and PRs come from `github-actions[bot]` and trigger nothing. The
  reviewer and the loops fail at their mint step instead.
- CI agents cannot edit workflow files. Changes to `.github/workflows/` are
  made from a maintainer's machine, under a maintainer's review. The land
  job refuses a bundle in which the agent changed them before pushing, with
  a report naming the files; changes the runner's base merge brought in
  pass. The files it checks are the ones the push would change on origin:
  the bundle's tip against the branch's live tip. When the push creates
  the branch, the tip is compared with the run's trusted start, the
  commit the caller's gate read before the agent ran, as long as the base
  branch's current tip descends from it; otherwise with the base branch's
  tip. A protected change merged to the base during the run is then not
  counted as the agent's. The check never uses a range the manifest alone
  names: the manifest's `start_sha` is the agent job's to write, and origin
  serves any reachable commit — a fork PR's head, an old base commit — as
  a start (Claude Security finding 4628444, 2026-09-22). The land job
  reads the trusted start from its caller's input, and refuses a bundle
  whose `start_sha` differs from it.
- The same refusal covers the entry points and configuration files a later
  automated job on the branch executes or loads — not everything those
  run (see the accepted gap below) — since the machine account's push would
  otherwise move agent-written files into the same-repo tree the next run
  provisions from or reads as instructions
  (Claude Security finding 4628446, criterion 2, 2026-09-23): anything
  under `.github/` (the composite actions a workflow runs with `uses:
  ./…`, the callers' `claude-setup` among them); agent instructions and
  settings at any depth (`CLAUDE.md`, `CLAUDE.local.md`, `AGENTS.md`,
  `AGENTS.override.md`, `.claude/`, `.mcp.json`, `.claude.json`,
  `.codex/`, `.agents/`, `.gitmodules`, `.ripgreprc`, `.husky/`); and
  build and dependency configuration at any depth (`pyproject.toml`,
  `setup.py`, `setup.cfg`, `uv.lock`, `uv.toml`, `.python-version`,
  `requirements*.txt`, `package.json`, the npm, pnpm and yarn lockfiles,
  `pnpm-workspace.yaml`, `.pnpmfile.cjs`, `.npmrc`, `.yarnrc`,
  `.yarnrc.yml`, `.yarn/`). Symlink targets and `CLAUDE.md` `@path`
  imports reached from these paths are refused too. **Accepted gap**
  (decision: Ransom, 2026-09-23): this does not close the class. The list
  names entry points and loaded configuration, not the code they run, so
  an agent's edit to an ordinary file that UNCHANGED configuration
  executes still lands: a script a `claude-setup` step, a settings hook or
  an MCP server command runs, a build backend on `backend-path`, a module
  a `setup.py` or build hook imports, any file a caller's recipe reads.
  The next automated run of the reusable workflows executes it during
  provisioning, at agent start or in the agent's own test runs only as an
  unprivileged agent user — `codex` on codex jobs, `claude-agent` on Claude
  jobs since design/executed-paths-residual.md plan step 5 — which holds no
  GitHub write credential, no sudo and no view of the runner's processes
  (finding 4628446, criterion 1, the design's option D). What stays: the
  agent user reads the model credential (the declared exception, decision:
  Ransom, 2026-09-23), and a direct caller's own agent job that runs the
  action as the runner (inspect_flow's two, ts-mono's `dependabot-fix`)
  executes it as `runner` until it adopts the launcher.
- **Build and dependency configuration: refused unless the caller opts in**
  (design/executed-paths-residual.md → Land: tier-2 opt-in, plan step 6).
  The `land` composite splits the list above in two. Tier 1 (`.github/`,
  agent instructions and settings, and every path their symlinks and
  `@path` imports reach) is always refused. Tier 2 (the build and
  dependency group) is refused by default and lands when the caller passes
  `allow-build-config: "true"`; the reusable workflows pass it from their
  `allow_build_config` input (default false), and the agent's prompt stops
  naming those files as refused. A repository may opt in only when every
  automated agent job that later checks out and runs code from its
  agent-landed branches meets two conditions:

  1. the job holds nothing beyond the read-only job token and the model
     credential (the declared exception above), whoever inside it is
     compromised, `runner` and root included (the boundary);
  2. it provisions and runs its agent — the CLI and every tool call — as
     an unprivileged user (depth, still required, and every agent job of
     the reusable workflows meets it).

  The reusable workflows' Claude jobs meet both since the Claude GitHub
  App's uninstall (2026-10-01; design/untrusted-agent-job.md → The tier-2
  opt-in's premise), outside its scan windows since it was reinstalled
  suspended (2026-10-05; the scan-window bullet above), and their codex
  jobs, on the same terms, since step 7 of that design,
  which replaced `OPENAI_API_KEY` with a federated OpenAI credential. The
  rule is per repository, since several writers
  push to the same branches. **For tier 2 this is how criterion 2
  of finding 4628446 is met** (decision: Ransom, 2026-09-23, accepting the
  revised criterion): such files land without a human's approval, but
  every automated agent job that executes them holds nothing beyond the
  read-only job token and the model credential, and runs them only as an
  unprivileged user, which is criterion 1's remedy. Tier 1 meets
  criterion 2 literally, by refusal. The rule covers the repository's CI
  and other credentialed automation too (decision: Ransom, 2026-09-24,
  applied to finding 4628446 when the step-6 companions opted in): no
  workflow that runs agent-landed branch code (a same-repo
  `pull_request`, a `push` to a non-default branch, `workflow_run`, a
  schedule that checks out an agent branch) may hold a secret, an App
  token, `id-token: write` or any permission beyond read while it runs
  that code; ordinary CI with a read-only token and no secrets is fine:
  it runs as `runner`, but holds nothing beyond that token. A workflow a
  person runs on a chosen ref (`workflow_dispatch`, a tag push) counts
  when it holds credentials and is restricted to trusted refs, not
  exempted as a human choice. Any other automation that runs code from an
  agent-reachable branch with a credential is fixed before the repository
  opts in.
- A Claude reviewer steered by hostile PR content cannot push through its
  landing job, cannot act as the machine account from its own job, and
  cannot have the machine account write outside the caller repository. The
  review job holds no token that can post (the action runs on the
  read-only job token); the command denies are guard rails behind that. Its normal output is the review
  files in its landing
  directory, posted as the review after trigger tokens and loop markers are
  removed, with a verdict that is one of two fixed bodies. Its landing
  manifest is still data the land job acts on, but a comment on another
  thread and a follow-up issue are refused (`comment-numbers: event`,
  `allowed-issue-repos: ""`), and so are opening, adopting or labelling a
  PR (`refuse-bundle`, `refuse-pr`). On a PR the land job decides the stage
  from its own label read, which leaves an External proxy issue's stage
  move as the one board write a forged review manifest can choose. A human
  reads every review.

## Local skills

The skills under `skills/` run in a maintainer's own session with their
`gh` login, not in CI. Their trust model is
[skills/THREAT_MODEL.md](skills/THREAT_MODEL.md).

## Adding or changing a workflow

The rules are in [AGENTS.md](AGENTS.md) → Adding or changing a workflow.

## Further reading

[design/credential-separation.md](design/credential-separation.md) describes
the pattern, the manifest contract, the identity and the caller contract as
they stand today. [design/architecture.md](design/architecture.md) holds the
history and the reasoning behind each decision.
