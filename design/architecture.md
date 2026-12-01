# Meridian agent infrastructure — design & history

> **Status, 2026-12-01:** the reusable agent workflows (`claude.yml`,
> `claude-review.yml`, `claude-auto.yml`, `claude-auto-review.yml`), their
> caller stubs and the hourly Atlas sync were removed (decision: Ransom,
> 2026-12-01). This document is kept as the record of their design and of
> the composites that workflows in other repositories still call. Its
> descriptions of the removed workflows are history.

This document records *why* the agent infrastructure is shaped the way it is —
the constraints, the alternatives considered, and the tradeoffs taken. The
README covers *how to use* it; this covers *why it's built this way*, so future
changes don't relitigate settled decisions or quietly break load-bearing ones.

## Goal

Let Claude Code do automated work across Meridian repos: pick up tasks
(ideally from the org project board), run autonomously, surface a reviewable
result, and let a human continue the work in VS Code with history intact. Much
of the real work targets `inspect_ai`, which lives in an org we do **not**
control (`UKGovernmentBEIS`). That single constraint shapes most of what
follows.

## Centralized reusable workflows + thin stubs

GitHub only delivers a repo's events (issue comments, labels, PR reviews) to
workflows that live **on that repo's default branch**. There is no org-wide
"inject this workflow everywhere" mechanism. So each repo needs at least a stub
workflow. We keep the stubs minimal (~15 lines) and put all real config in
reusable workflows in this (`agents`) repo, referenced `@main`. Editing the
reusable workflow changes every repo's behavior on the next run.

Consequence: **this repo must be public.** A public caller repo (the inspect_ai
fork is public) cannot call a reusable workflow in a private repo. The repo
holds no secrets — only workflow YAML and non-secret WIF identifiers — so public
is fine. (We discovered this the hard way: the first fork run failed with
"workflow was not found" until `agents` was made public.)

## The inspect_ai fork strategy

We can't install the Claude GitHub App, add workflows, or store secrets in
`UKGovernmentBEIS`. The standard open-source answer applies: **do all
automation on a fork in our own org, and open cross-repo PRs to upstream.**

### Branch layout: `main` pristine, `meridian` default

The tension: event/scheduled workflows only fire from the default branch, so
the Claude workflows must live on the default branch — but if the default
branch is a mirror of upstream `main`, adding workflow commits to it makes it
diverge from upstream and contaminates every PR branched off it.

Resolution: a **two-branch fork**.

- `main` stays a byte-pristine mirror of upstream `main`. Claude branches from
  it and targets it, so PR diffs are exactly what upstream will see.
- `meridian` is the **default branch** = `main` + meridian-only workflows. It's
  where events fire from.

Alternatives considered and rejected:
- *Workflows on a mirror `main`*: contaminates PRs, breaks fast-forward sync.
- *Workflows only in a separate `claude-tasks` repo operating on the fork*:
  loses `@claude`-on-the-PR (events in the fork can't trigger workflows in
  another repo), which is the whole point of working where the PRs live.

Naming: the delta branch is `meridian` (named for *who owns the delta*), not
`agents`/`actions` (which describe transient contents and collide with repo
names). Ownership is stable; contents grow.

### The two-stage PR flow

The eventual PR must target `UKGovernmentBEIS/inspect_ai`, but interaction
(`@claude`, `@review`, CI) must happen in the fork where our workflows fire.
The same branch backs both:

1. Claude opens an internal fork PR (`claude/xyz` → fork `main`) as the **review
   surface**. Never merged. Since fork `main` ≡ upstream `main`, its diff is the
   upstream diff.
2. All iteration happens on the fork PR.
3. A **human** promotes by opening the upstream PR from the same branch. This is
   deliberately manual: the agent's fork-scoped token can't push cross-repo, and
   a human gate before publishing into an org we don't control is the right
   default. (A `meridian-claude` machine account with a cross-repo PAT could
   automate promotion later; deferred.)
4. Upstream review feedback is handled by commenting on the fork PR; pushes to
   the shared branch update the upstream PR automatically. The one thing that
   doesn't work is the agent reacting to upstream events on its own — a human
   bridges that with one comment.

### Keeping the fork in sync

`sync-upstream.yml` runs hourly: fast-forward `main` from upstream, merge
upstream into `meridian`. Hourly (not daily) because Actions minutes are free
on public repos, no-op merges don't create empty commits, and it shrinks the
"Claude branched from stale code" window from a day to an hour. A manual
`workflow_dispatch` exists for "I need it now."

## Authentication: the journey to Workload Identity Federation

We evaluated, in order:

1. **`ANTHROPIC_API_KEY`** (org secret) — works, org-owned, metered. Fine, but a
   long-lived secret.
2. **`CLAUDE_CODE_OAUTH_TOKEN`** from `setup-token` — tied to one person's
   subscription seat; all org automation bills against and shares that person's
   rate limits; not recommended by Anthropic as a shared credential. Rejected.
3. **A bot subscription seat** + extra-usage overflow — fixes the personal-seat
   coupling, but seats are for humans, overflow-for-CI is undocumented, and a
   seat throttles exactly when automation is busy. Rejected.
4. **Workload Identity Federation (chosen)** — each run exchanges its GitHub
   OIDC token for a short-lived Anthropic credential. **No long-lived secret
   anywhere.** Usage lands in a workspace we can track, rate-limit, and cap.
   This is the "trusted publisher" model (same as PyPI/npm OIDC).

### Why the IDs aren't secrets

The federation rule, org, service-account, and workspace IDs are *addresses*.
Security rests on the OIDC token GitHub signs: Anthropic verifies the signature
against GitHub's keys, then evaluates the rule's CEL condition against the
*verified* claims. A stranger copying the IDs into their own repo presents a
token whose `repository_owner` is their org → rejected. The other half of the
trust boundary is claude-code-action's own check that the triggering user has
write access (so a stranger's `@claude` on a public-repo issue does nothing).

The condition also names the workflows that may use the rule (decision:
Ransom, 2026-09-30; applied 2026-10-01). Before that it was
`repository_owner == "meridianlabs-ai"` alone, so any Meridian workflow with
`id-token: write` could mint tokens in the "Claude Code Agent" workspace. It
now keeps the owner condition and also requires one of:

- `claims.job_workflow_ref` is one of this repo's four reusable workflows at
  `refs/heads/main`: `claude.yml`, `claude-review.yml`, `claude-auto.yml`,
  `claude-auto-review.yml`. That covers every caller's stub, since the
  exchange runs inside the reusable workflow's job.
- `claims.workflow_ref` is one of the three direct callers at
  `refs/heads/main`: inspect_flow `inspect-ai-main-failure.yml` and
  `inspect-update.yml`, ts-mono `dependabot-fix.yml`.

Each list is matched exactly. So a renamed reusable workflow, a stub that
calls one at a ref other than `main`, and a new direct caller are all refused
until the rule is changed (AGENTS.md → Adding or changing a workflow).

### Debugging history (so the failure modes are recognizable)

Getting WIF working surfaced a sequence of distinct failures, each with a
distinct signature:

- **"workflow was not found"** → the public fork couldn't call the private
  `agents` reusable workflow. Fix: make `agents` public.
- **401, no events in the Console's Workload Identity → Authentication events**
  → wrong `anthropic_organization_id` (a placeholder from an example). Requests
  were hitting the wrong org entirely. Fix: correct org UUID.
- **401 with `reason: sa_not_in_workspace`** in the auth events → the service
  account wasn't a member of the requested workspace. Fix: add it (Console).
- **Subject pattern wildcard** (`repo:meridianlabs-ai/*`) was suspected to not
  match multi-segment subjects; we moved the rule to a **CEL expression**
  (`repository_owner == "meridianlabs-ai"`) which is also the cleaner org-wide
  constraint regardless. (Narrowed to named workflows on 2026-10-01, above.)

Lesson encoded in the workflows: a "Surface agent errors" post-step reads
`is_error` from the run's local `claude-execution-output.json` (e.g. a model
overload/529 or 404) and posts a visible comment + fails the run — because
claude-code-action otherwise exits 0 on a model-API error, leaving a misleading
green run with no result (and a stale "I'll get back to you" comment). Auth and
model failures are diagnosed from that comment and the job log; there is no
transcript artifact (see No transcript artifacts, below).

### No transcript artifacts

The workflows used to upload `claude-execution-output.json` as a build artifact
on every run, unredacted and with no retention limit. They no longer do
(decision: Ransom, 2026-09-08, after Claude Security finding 4122328; #65,
superseding #60/#62): the file is Claude Code's verbose stream-json transcript,
so it carries every `tool_result` — full Bash stdout/stderr and the contents of
every file the agent read. Three of the four workflows hand the agent
`MARVIN_TOKEN` as its `github_token`, so an `env` or `gh auth token` in the
transcript put a write-access token in an artifact GitHub does not mask and
anyone can download on a public caller repo. Nothing automated consumed the
artifact — every in-job consumer (`model-provenance`, `Surface agent errors`,
the loops' `Refund` steps, since removed, `push-base-merge`'s
`require-file`) reads the local file on the runner — and no reduced, scrubbed, or opt-in form was judged both safe and
useful, so none was added. The human uses it had are covered elsewhere:
failures by the `Surface agent errors` comment and the job log, cost and
served-model by the `model-provenance` job summary. Anything more is a
deliberate, temporary local change on a branch, not a workflow feature.

### No persisted git credentials

`actions/checkout` persists its token in the workspace for the rest of the
job (an `http.<server>/.extraheader` entry in `.git/config`; since v4.3.1/v6
a file under `RUNNER_TEMP` pulled in via `include.path`). The loop workflows
checked out with `MARVIN_TOKEN` and leaned on that for every later
runner-side git call — `push-base-merge` with an empty `push-token`, the
codex landing pushes, the hand-back fetches — and `claude.yml` persisted the
job token and had to override the header (`-c http.<origin>.extraheader=`)
wherever the machine account was meant to authenticate instead. On the codex
path that contradicted the engine's security model: `Create codex user`
group-grants the whole workspace, so codex could read the PAT off disk
(Claude Security findings 4121988/4121984; issue #61).

Since #61 (decision: Ransom, 2026-09-09) **no credential is written to the
workspace**. All three checkouts run `persist-credentials: false` with the
job token (the fetch is a read); an assertion step right after (the
`assert-no-persisted-credential` composite, one copy for the three workflows)
fails the job if `git config --get-all http.<server_url>/.extraheader` finds
anything (git follows includes, so the check survives checkout's layout
changes, and the key comes from `github.server_url` because checkout keys the
header on the server origin — a literal `github.com` would pass vacuously on
GHES); and
every runner-side git network operation authenticates itself, scoped to its
step, through git's environment config — `GIT_CONFIG_COUNT` /
`GIT_CONFIG_KEY_n` / `GIT_CONFIG_VALUE_n` define a credential helper that
answers a 401 from a masked env var — `GIT_TOKEN`, the one variable name
every copy of the block reads (the composites map their token input onto
it), so a block copied into a new step cannot silently name a variable the
step never set — with an empty first `credential.helper` entry resetting any
helper the runner image's global config might carry. The helper itself is
keyed `credential.${{ github.server_url }}.helper`: git's URL-scoped
credential config, so only this server's 401s are answered and a `git fetch`
aimed at any other host (the dev agent's allow-list permits the verb) gets no
credential. A helper rather than the base64
`AUTHORIZATION` header #61 sketched, for two reasons: expressions have no
base64, so a header cannot be composed in YAML `env:` (and a prior step's
masked base64 output would be dropped by the runner's "may contain secret"
output filter), whereas the helper form is plain YAML and works on `uses:`
steps; and URL-embedded credentials take precedence over helpers, so wherever
claude-code-action has rewritten the origin URL (below) the helper never
changes who pushes. Per step:

| step | token |
| --- | --- |
| `sync-branch` (all three workflows) | job token — fetches only |
| codex commit steps | none — in all three workflows (#82, #83, #84) the codex step only commits; the `land` job pushes |
| hand-back, unlanded-work, open-PR and verify fetches | gone with the landing-job split (#82, #83, #84): the land job opens the PR and posts the hand-back from the manifest, and knows what it pushed |
| `unresolved-merge-guard` | none — it only reads the local index and tree |
| the claude-code-action step | the reviewer and both loops: `github_token: ${{ github.token }}` since 2026-09-30, so the action runs on the read-only job token and mints no App token (untrusted-agent-job.md → Stop trusting `claude[bot]`). `claude.yml`: no `github_token` (since #84; tag mode needs a write token until that design's step 4), so the action's own App token. Every Claude job keeps `id-token: write` for Workload Identity Federation, so while the Claude App's installation is active a runner compromise in any of them can still exchange the job's OIDC token for an App token itself (since 2026-10-05 only during a scan window on a scanned repository; Operations reference → Claude GitHub App scan windows). All four also get a job-token credential helper for their fetches — load-bearing in `claude.yml`, see below |
| the `land` composite (all four workflows) | the machine account's token for every write — the installation token the land job minted (`\|\| github.token` in `claude.yml` only, the marvin-less degradation; the reviewer's was retired by #114, and the `MARVIN_TOKEN` PAT fallback by the Phase 2 retirement, 2026-09-18) — the job token for its reads — on a fresh runner, in a job that never checked out PR code (Landing job, below) |
| `reset-origin-url` (after the action step and the post-agent reclaim, all three) | none — local `git remote set-url`, no network |

The agent's own pushes never depended on the persisted credential:
claude-code-action's prepare step (`configureGitAuth`, agent mode included —
its `src/modes/agent/index.ts`) removes checkout's header and rewrites the
origin URL to carry its `github_token`: the job token in the reviewer and
both loops since 2026-09-30, its own App token in `claude.yml`. The action step still gets the helper env. In
`claude.yml` it is load-bearing: tag mode's `setupBranch` runs `git fetch
origin <branch>` (and `git ls-remote` on issue runs) *before*
`configureGitAuth`, which rode on the persisted header and would fail on a
private caller with nothing persisted. In the loops it is belt and braces —
the fallback #61 named. What this hands the agent: the *job* token, which
in every agent job is now read-only (contents/PR/issues read) — bounded by
the job's `permissions:` block, on a repo the agent can already read. The
URL precedence above means the identity behind any push the agent attempted
would be the Claude App's, and the settings deny list closes that channel
(Landing job, below); the push is the land job's.

**The URL credential wins, so it has to go before the helpers can work.**
Git never consults a credential helper when the URL already carries a
credential: a 401 with URL auth is `credential_reject` → `HTTP_NOAUTH`, and
helpers are tried only on the `HTTP_REAUTH` path (a URL with no credential).
After the action step, `remote.origin.url` carries the action's
`github_token`, so every later runner-side `git fetch`/`git push origin`
would have used *that* and bypassed its step's helper. On a repo whose
action step held `MARVIN_TOKEN` that was the same identity — harmless. On a
marvin-less
`claude.yml` caller the URL token is the Claude App token, which the action
revokes in its own final composite step (`Revoke app token`, `if: always()
&& inputs.github_token == ''`), so the open-PR fetch failed ("not on origin;
nothing to open" — no PR opened on an issue run), the verify fetch failed
(landed work read as unlanded) and the backstop died at its fetch — a
breakage that already existed on `main` with current checkout v4 (include
layout) + current action v1 (which strips includes), since the persisted
header those steps used to ride on was gone by the time they ran, and which
review round 4 of #73 caught. So a **`reset-origin-url` step** (composite,
one copy for the three workflows) runs right after the action step, `if:
always() && steps.claude.outcome != 'skipped'`, and puts checkout's
credential-free URL back with `git remote set-url origin` (idempotent, no
network). Every later runner-side git call then reaches its own step-scoped
helper as the table says (since #84 none of those open-PR / verify /
backstop steps exist any more — the agent jobs run only local git after the
action — but the reset stays for the same reason), and the action's token no
longer sits in `.git/config` for the remainder of the job — the residual
risk this section carried since #61 (the reviewer's own run, where the
sandbox lets contributor code read `.git/config` *during* the action step,
is a different window: see Untrusted checkouts). Since plan step 5 of
[executed-paths-residual.md](executed-paths-residual.md) the Claude agent
runs as `claude-agent`, and the launcher's wrapper resets the URL before
the agent starts (and refuses to launch while the App token is still in
`.git/config`), so the agent never sees the token there; the post-agent
reclaim now runs first after the action, and the reset follows it, gated on
the reclaim's success, as belt and braces for anything the action writes
afterwards.

One thing this does not change: on the codex path no runner-side git command
trusts anything under `.git` until the `reclaim-codex-workspace` step has
restored it — see design/codex-engine.md → Hook-safe landing.

### Landing job

> **Where the current shape is described.** [credential-separation.md](credential-separation.md) states the gate/agent/land pattern, the manifest contract, the machine account's identity (`meridian-marvin`, the two `TRUSTED_LOGINS`, per-job minting) and the caller contract as they stand on `main`, in the present tense, and [THREAT_MODEL.md](../THREAT_MODEL.md) is the public statement of the trust boundaries and guarantees. This section and "No persisted git credentials" above are the history of how they got there, issue by issue, and stay as written.

Step-scoped credentials bound *where* a token sits, not *who can reach it*:
every agent workflow used to hand `MARVIN_TOKEN` to the job that ran the
agent — as the `claude-code-action` step's `github_token`, and as `GH_TOKEN`
on the steps that ran after the agent in the same job — because pushes and
comments must come from a real identity (a `GITHUB_TOKEN` push triggers no
CI and a `GITHUB_TOKEN` comment triggers no `@review`), and issue and board
writes cross repos. The consequence is that anything the agent runs, reads,
or leaves running shares a job with a long-lived, multi-repo credential
(Claude Security scans 2026-09-04; findings 4085112, 4085110, 4122321). The
codex path already had the right shape — codex runs with no credential and
a runner-side "Land codex work" step commits, pushes and comments afterwards
— and issue #79 (Phase 1, 2026-09-09) generalizes it into reusable pieces so
the Claude path can use it too, and so the landing can move to a **separate
job on a fresh runner**, where nothing the agent job did can reach it:

```
gate job   (trusted: trigger check + pre-agent marvin writes; job token + the machine account's token, minted here; no checkout of PR code)
  -> agent job  (untrusted: checkout, provision, agent; job token ONLY; commits locally; emit-landing)
                 — since 2026-09-22 one such job per engine, the gate selecting which runs; no job names
                 OPENAI_API_KEY since the codex jobs federate (design/untrusted-agent-job.md, step 7)
  -> land job   (trusted: fresh runner; mints its own token; downloads the artifact; validates; pushes, posts, resolves, stages as marvin)
```

The machine account behind those trusted writes has two logins. Phase 1 used
the User `i-am-marvin`, acting through the `MARVIN_TOKEN` PAT — one
long-lived token with write on every repo the stubs are deployed to. Phase 2
of the credential separation replaces it with the GitHub App
`meridian-marvin` (App ID 4969131, bot login `meridian-marvin[bot]`): the
caller passes the app's client id and private key (org secrets
`MARVIN_APP_CLIENT_ID` / `MARVIN_APP_PRIVATE_KEY`, declared optional on
every reusable workflow), and each trusted job mints its own one-hour
installation token with `actions/create-github-app-token@v2` as its first
step (its `app-id` input takes the Client ID; v2 has no `client-id`), scoped
by `repositories` to the caller repo (`github.event.repository.name`;
the hourly Atlas sync names the inspect_ai fork) and by `permission-*` to
what that job writes; the action's post step revokes it when the job ends.
A confused-deputy write is thereby bounded to one repo, one job's permission
set and one hour, and the private key is read by nothing but the mint step of
a job that runs no agent. The job that runs the agent never sees either
secret or a minted token.

**One expression per job decides the token.** Every step in a trusted job
that talks to GitHub reads `steps.mint.outputs.token` (`|| github.token` in
`claude.yml`, whose marvin-less degradation to the job token stays) —
including the composites' `token` inputs. Composites do not mint. The mint
step is the job's first step and runs unconditionally where the job cannot
work without the machine account (the reviewer's gate and land, the loops'
land jobs, the Atlas sync): a caller without the app secrets fails there,
loudly, before anything else runs. It is gated on the job-level
`HAS_APP_SECRETS` boolean (`secrets.MARVIN_APP_CLIENT_ID != ''`; a step
`if:` cannot read `secrets`) only in `claude.yml`'s gate and land, the one
workflow with a documented behaviour without the machine account (the
job-token degradation). The two loops' gates used to skip with a log line
when the PAT was absent; since the retirement they fail at the mint step
like every other trusted job — one policy for every mint, and a
misconfigured caller shows as a red gate rather than a quiet skip
(decision: Ransom, 2026-09-18, review round 1 of the retirement PR).

**The PAT is retired (2026-09-18).** During the transition (agents#111,
2026-09-16 to 2026-09-18) every reusable workflow also declared the
`MARVIN_TOKEN` PAT as an optional secret and read
`steps.mint.outputs.token || secrets.MARVIN_TOKEN`, so callers switched one
repo at a time. Once every caller stub passed the app secrets (rollout
2026-09-17) and the full `@auto` loop had run end to end on the app identity
(fork #511, 2026-09-18), the retirement PR removed the secret from every
`workflow_call` block, every read of it, and every stub and example; the org
admin then deletes the org secret and revokes the fine-grained PAT in the
`i-am-marvin` account. `MARVIN_TOKEN` in this file from here on is history.
What each job mints (2026-09-16; the fallback column is what happens
without the app secrets since the retirement):

| job | `repositories` | permissions | fallback |
| --- | --- | --- | --- |
| `claude.yml` gate | caller repo | issues, pull requests, org projects: write | job token |
| `claude.yml` land | caller repo | contents, issues, pull requests, org projects: write | job token |
| `claude-review.yml` gate | caller repo | issues, org projects: write; pull requests: read | none: the mint step fails the run before any review |
| `claude-review.yml` land | caller repo | issues, pull requests, org projects: write (no push: bundles are refused) | none: the mint step fails the run; the job token holds no write permission (#114) |
| `claude-auto.yml` gate | caller repo | issues, pull requests, org projects: write; actions: read (the failed run's record) and contents: read (the base branch's tip), for the run-to-PR binding | none: the mint step fails the run |
| `claude-auto-review.yml` gate | caller repo | issues, pull requests, org projects: write; contents: read (the closed-PR continuation reads the live branch tip) | none: the mint step fails the run |
| `claude-auto.yml` / `claude-auto-review.yml` land | caller repo | contents, issues, pull requests, org projects: write; `claude-auto.yml` also actions: read (the binding's revalidation) | none: the mint step fails the run (the gate already failed without the secrets) |
| `atlas-sync.yml` (fork token, `GH_TOKEN`) | `inspect_ai` | issues, pull requests, org projects: write; actions: read | none: the mint step fails the run |
| `atlas-sync.yml` (ts-mono read token, `GH_TOKEN_TS_MONO`) | `ts-mono` | metadata, pull requests: read | none: the mint step fails the run |

No job writes to two repositories: the land jobs of the three agent workflows
refuse follow-up issues (`allowed-issue-repos: ""`), the reviewer's may file
them in the caller repo only, and the anchor-repo lookups the loops' gates
make for the error-cc mention are reads of a public repo (the inspect_ai
fork), best-effort and empty on failure. One job *reads* a second
repository: the Atlas sync's companion merge gate reads the ts-mono
companion PR and, for the reviewer who approved it,
`repos/meridianlabs-ai/ts-mono/collaborators/<login>/permission` — an
authenticated read a fork-only installation token cannot make (review round
1 of agents#111). Rather than widen the fork token to ts-mono, the sync mints
a second, read-only token for ts-mono and `atlas_sync.py` runs every ts-mono
call under it (`gh(..., repo=TS_MONO)` → `gh_env`), failing closed when it is
absent; the fork token keeps every write, so neither token can write outside
its one repository (decision: Ransom, 2026-09-16).

**Commit identity follows the token.** The runner-side commits an agent job
makes — the `sync-branch` base merge and the codex commit — are authored by
whatever `git config user.*` says, and the pusher is the land job's token.
The gate job publishes `git_user_name` / `git_user_email` outputs from its
mint step's outcome (`meridian-marvin[bot]` /
`330132053+meridian-marvin[bot]@users.noreply.github.com` when it minted,
the User's identity — `sync-branch`'s default — on `claude.yml`'s
marvin-less path), and the agent job passes them to
`sync-branch` (`user-name` / `user-email` inputs, defaulting to the User) and
to its codex prep step, so author and pusher agree on either path.

Every trust decision reads one `TRUSTED_LOGINS` value per file, which names
both logins during the transition; the bot is trusted by login, never by
lookup (the collaborators endpoint reports `none` for an App, verified
2026-09-16), its comments carry no MEMBER/COLLABORATOR association (an App's
is NONE or CONTRIBUTOR), and so the stub gates and the `[bot]` exclusions
name it explicitly and the claude-code-action / codex-action steps carry it
in their bot allow-lists. App-token pushes and comments trigger workflows as
a User's do (only `github.token` events are suppressed), so the `@review`
hand-back and the CI re-run work unchanged. The PAT is retired (2026-09-18);
the User login leaves `TRUSTED_LOGINS` when the account itself is retired, a
separate step, and the bot is then the only entry.

Three rules define the shape:

- **The agent job references no secret.** Not in `env:`, not as an action
  input, not through a composite. Its checkout is the job token with
  `persist-credentials: false`; the agent's own `GITHUB_TOKEN` is the job
  token (or claude-code-action's App token). It commits locally and never
  pushes; the `emit-landing` composite runs last (`if: always()`, holds no
  token) and packages the commits above the run's start SHA as a git
  bundle plus a `manifest.json` into one artifact (`retention-days: 1`).
- **The manifest is the trust boundary.** The land job treats everything in
  the artifact as data: `.github/scripts/validate_manifest.py` (stdlib only,
  one line per violation, any violation refuses the whole manifest) runs
  before any network call and before any field is read into a shell
  variable. It pins `repo` and `run_id` to the land job's own (no replay of
  another run's artifact), the branch to a bare name that is neither the
  default branch nor on the land job's `refused-branches` list (`main` by
  default — the fork's pristine `main` is not its default branch, and its
  ruleset should be the second line, not the only one), `pr_number` and
  `issue_number` to the numbers the caller's trusted context names
  (`pr-number` / `issue-number` inputs, from the event payload — so on a
  PR run the agent job cannot steer the push, replies, thread resolutions
  and hand-back at a PR of its choosing) and the branch to that PR's live
  head ref; on a run that names no PR, the branch to the land job's
  `branch-prefix` (an issue run's `claude/issue-N-`, composed from the
  trusted issue number — without it the branch is agent-chosen there, and
  the agent job could fast-forward another issue's open PR branch and have
  `pr.open` adopt that PR; a still-open PR from an earlier run on the same
  issue carries the prefix, and adopting it is intended), the SHAs to 40 hex with `has_bundle` ⇔
  `head_sha != start_sha`, a bundle's `start_sha` to the land job's
  `start-sha` input (the run's start as the caller's gate read it before the
  agent ran — the base tip on an issue run, the PR head's live tip on a PR
  run — which the agent job's own start step pinned itself to: `Record
  base SHA`, `sync-branch`'s `head-sha`; without it the fetch below would
  accept any commit reachable on origin as the start, a fork PR's head or an
  old base commit included — Claude Security finding 4628444, criterion 2;
  an empty input refuses every bundle), every `*_file` reference to a regular,
  non-symlinked file inside the artifact under 64 KiB, `issues[].repo` to
  an allow-list, thread IDs and numbers to their shapes, `stage` to the
  Atlas options — and rejects unknown keys at every level, so schema drift
  fails closed. The schema is documented in
  `.github/actions/emit-landing/README.md`; `tests/test_validate_manifest.py`
  covers one failing case per rule.
- **The land job never checks out third-party code and installs nothing.**
  The `land` composite is its whole body. The push materializes the bundle
  in an *empty* bare repo: fetch the start SHA — the trusted one the
  validator just pinned it to — from origin by SHA (read
  token), `git bundle verify`, unbundle, assert the tip is `head_sha` and
  descends from `start_sha`, `ls-remote` the branch's live tip and refuse
  unless it is an ancestor of `head_sha` ("moved during the run"), then
  push `head_sha:refs/heads/<branch>` with the
  privileged token through the same step-scoped credential-helper block as
  every other push — never `--force`, and the read and the write are
  separate steps because a step has one `GIT_TOKEN`. After the push it
  opens or adopts the PR (opened as a draft, and assigned on both paths,
  when the caller's `pr-draft` / `pr-assignees` inputs say so: the trusted
  caller's policy, never manifest keys; an adopted PR's draft state is
  left as it is), posts comments and review replies, resolves only
  the review threads that belong to that PR, files follow-up issues in
  allow-listed repos (or comments on, reopens and assigns existing ones)
  and puts them on Atlas by node ID at Todo, posts the manifest's Slack text
  to the channel and thread the caller's own inputs name, posts the hand-back
  or the hand-off, moves the stage (`set-stage`), posts the provenance note,
  and finally reports the manifest's `error` — failing the run when it says
  so, after every other step ran. Once the push has landed, a lost comment,
  reply or follow-up issue is recorded and reported, not allowed to withhold
  the hand-back or the stage move, and a failed hand-back does not withhold
  the hand-off or the stage move either (either would strand the board at
  Agent with the PR head moved — the failure post-pr-comment exists to
  prevent; those two steps are gated on the PR step, not on the posts); the
  final report names what failed, and every planned hand-back, hand-off or
  stage move that never ran because the PR step failed after the push (a
  failed fetch or push owes nothing — the work never landed), on the
  PR/issue as well as in the log, since the agent job can no longer post.
  When the refusal came *before*
  the manifest validated (no artifact, a tampered or malformed manifest),
  the report's target is the PR/issue number the caller passed from the
  **event payload** (`pr-number` / `issue-number` inputs) — trusted, unlike
  a number read from the unvalidated manifest, which could steer the note
  anywhere. Every agent-authored body passes through
  the de-fang sed (triggers lose their `@`, loop markers are split,
  case-insensitively, capped under the comment limit) before posting; the
  one exception is the hand-back, posted verbatim as exactly `@review`.
  One marker is `land`'s own: the `<!-- claude-review-comment -->` it
  appends, after the de-fang, to a `comments[]` body flagged `review` (the
  reviewer's top-level review — the flag is admitted only next to a
  `review_verdict` and only on a land job whose caller passes
  `allow-review`, which claude-review.yml alone does, so no other agent's
  comment can pose as a review; since 2026-09-22 `review_verdict` and
  `review_comments[]` are refused on every other caller the same way,
  Claude Security finding 4628442).
  Since step 3 of design/untrusted-agent-job.md (2026-09-30) the codex
  reviewer's old `engine: codex` footer and atlas_sync's `Reopened —
  upstream PR` record are on `land`'s list too: the codex review lands
  flagged `review` like the Claude review, with a plain attribution line,
  so no new comment carries the footer (Claude Security 4773878, 4773875).

Phase 1 (#79) adds the plumbing only — the two composites, the validator and
its tests — and changes no workflow. Six follow-on issues convert one
workflow each; `examples/landing-smoke.yml` runs the three-job shape on a
throwaway branch. What the `gate` job keeps: the trigger check and any write
that must happen *before* the agent runs (the stage move to Agent, the
"working on it" comment) — those stay trusted because they run before any
untrusted code is checked out. What moves to `land`: everything after.
`model-provenance` splits along the same line — the agent job runs it with
an empty token (job summary only) and the workflow turns its `note` output
into `provenance_comment_file`.

Conversions: `claude-review.yml` (#81, 2026-09-10 — read-only, the
`refuse-bundle` pair), `claude-auto.yml` (#82, 2026-09-10 — the first
loop, and the first agent job whose commits actually land through the
bundle), `claude-auto-review.yml` (#83, 2026-09-11 — the review loop,
the first manifest the *agent* writes into) and `claude.yml` (#84,
2026-09-11 — the dev agent, the last and largest, and the first whose land
job opens pull requests). With #84 no agent workflow names `MARVIN_TOKEN`
outside its `gate` and `land` jobs. What the CI-fix conversion settled, as
the model for the review-fix loop and the dev agent:

- **The agent commits and stops.** The `fix` job's action step gets no
  `github_token` (the action mints its own App token, as the reviewer's
  does) and `additional_permissions: actions: read` so `gh run view
  --log-failed` still works without the PAT; the job token is read-only
  (`contents: read`). The action's App token is *not* scoped to the job's
  permissions (it carries the App's contents/PR/issues write), so the
  agent's push and posting channels are closed by the settings `deny` list
  — `Bash(git push:*)` stripped from the caller's allow-list and denied
  together with the gh comment/review/create verbs, composed at runtime
  (from a JSON object or the action's path form) so a caller's `settings`
  cannot re-enable them — plus the prompt, whose ending contract is now "a
  run that changed anything ends with those changes committed on the
  branch, nothing more". (Since 2026-09-30 the step passes the job token as
  `github_token` and asks for no `additional_permissions`, so it holds no
  App token at all; untrusted-agent-job.md → Stop trusting `claude[bot]`.)
  Those are guard rails, not the security boundary:
  `Bash(gh:*)` stays allowed (the log and PR reads need it), so `gh api -X
  POST …/comments`, `gh api -X PATCH …/git/refs/…`, `gh pr edit|close|ready`
  and `git -C . push` all pass the listed prefixes. The load-bearing
  property is the split's invariant: nothing the agent can reach is
  marvin's identity. Since plan step 5 of executed-paths-residual.md no
  write-capable token is in its reach at all — it runs as `claude-agent`
  behind the launcher, with the read-only job token as its `GH_TOKEN` — so
  a write that slipped past the denies now fails outright (before, it
  would have been claude[bot]'s).
  Agent mode installs no MCP server without explicit tool grants, so there
  is no API-side commit or comment tool to deny.
- **The hand-back is a manifest field, not a backstop.** `handback: true`
  whenever HEAD moved past the start SHA and descends from it (the same
  test `emit-landing` applies before bundling) — and no `stage`: a
  re-review request is mid-flight, so the card stays at Agent until the
  loop ends (atlas-tracking.md's one rule; Ransom, 2026-09-18 — until then
  the hand-back set Review as well) — which
  makes a merge-only round land and owe its `@review` like any other — so
  `Push base merge if unpushed` and `Ensure hand-back after push` are gone
  from this workflow: the "pushed but no hand-back" state they existed for
  cannot occur when the push and the hand-back travel in one validated
  manifest and the land composite posts the hand-back only after the push
  landed. The converse — a hand-back with no push — is closed in
  `emit-landing`: when HEAD moved but the bundle could not be written (a
  non-descendant HEAD, or a `git bundle` failure) it drops `handback` and
  `stage` — and, since #83, `resolve_threads` and `handoff_body_file`, the
  review loop's two other "the work landed" claims — along with the bundle and records the drop in the manifest's
  `error`, so the validator's tolerance of `handback` on a bundle-less
  manifest never turns into a bare `@review` over lost work. Two deliberate
  consequences of keying on ancestry alone: a rebased HEAD lands nothing
  and owes nothing, and a Claude step that ended `failure` *after*
  committing (max-turns, an `is_error` result mid-fix) lands those commits
  and requests the re-review, with the Surface step's error posted alongside
  and failing the run — before the split only the agent's own push landed,
  so a failed step landed nothing. Dropping committed work is the worse
  outcome, the push is what re-runs CI, and the ⚠️ tells the reviewer the
  round did not finish cleanly.
- **The codex path splits at the push.** The old `Land codex fix` step
  keeps its commit half (reclaim-gated, hooks-pinned) and writes the
  de-fanged summary into the landing directory; the push and the post are
  the land job's. On the codex path — keyed on the gate's *engine*, not on
  the codex-user step's outcome, which is `skipped`/`failure` when the prep
  or user-setup step failed and would let those two fall through to the
  ancestry test — the manifest composer runs no git and `emit-landing` runs
  `read-only` unless the `unresolved-merge-guard` step *succeeded*; the
  guard is itself gated on the codex step and the reclaim, and those on the
  user setup, so that one condition withholds the push on every codex-path
  failure, a failed prep or user-setup step included (no codex process ran,
  the base merge stays unpushed, and the round counts — as the Surface
  strings say). It has to be the
  guard, not ancestry: codex may commit locally, and a `git commit` over
  staged-but-still-marked paths completes the base merge and moves HEAD
  past the start SHA, so keying on ancestry alone (as the Claude path does)
  would bundle the half-resolved merge, push it as marvin, request the
  re-review and then post an error saying nothing landed. Keying on the
  guard keeps the old `Land codex fix` gate: a failed guard, a failed codex
  step (its partial local commits — and the runner's base merge — never
  pushed, as before the split, when the base-merge backstop was Claude-only)
  or a reclaim that did not succeed (no git against a workspace codex still
  owns) each land nothing, and the Surface step's error still reaches the
  PR through the manifest.
- **A no-change Claude round is not silent.** The agent can no longer post
  the blocker comment the old prompt asked for, so when it succeeded and
  committed nothing (HEAD still at the start SHA, or exactly the runner's
  clean base merge — a merge-only round, which lands and owes its hand-back
  but carries no agent commit; the relay's first line says so) the
  workflow relays its final message as a `comments[]` entry (de-fanged in
  the fix job with the codex summary's sed; `land` de-fangs triggers and
  markers again) — the Claude analogue
  of the codex summary that has always posted. Its first line, like the
  codex summary's, says "committed" / "base merge only", never "pushed":
  the fix job composes it before `emit-landing` runs, and a `git bundle`
  failure there drops the hand-back but not `comments[]`, so a header
  asserting the push would post over lost work and only the error comment
  that follows would correct it. (Issue #82's fourth verification item said
  "posts nothing otherwise"; the relay is a deliberate deviation so a round
  that gave up leaves a trace beyond the counter bump.)
- **`Record attempt` moved before the sync and provisioning steps** (it is a
  marvin write, so it lives in `gate`), which would have burned an attempt
  on every sync or provisioning failure; the land job's refund (removed
  since: see the end of this bullet) therefore broadened from "the agent
  step failed with no execution output" to "the agent step did not
  succeed, produced no execution output, and the landing pushed nothing" —
  a skipped agent was refunded whatever skipped it *unless
  a base merge landed*, and a round whose commits landed is not, whatever
  the agent step's outcome. Since 2026-09-22 (Claude Security 4628735; the
  review loop's 4628734 is the same shape) the rule was narrower again: a
  round was refunded only when the fix job's `agent_skipped` output is true
  — the engine's agent step `skipped` (each engine runs in its own fix job
  since the engine split, and the land job reads the gate's engine's
  output), a step outcome the runner settled before any agent code ran — and nothing was pushed; a step that was
  entered and then failed keeps its attempt, since
  the agent decides how its own step ends and a refund keyed on that let a
  steered agent make a completed round read as an infra crash. A transient
  bootstrap failure now spends an attempt; the cap bounds spend either
  way. The exception is a small regression, accepted:
  a provisioning failure on a stale branch skips the agent but the runner's
  clean base merge still lands (HEAD moved, so the bundle carries it and the
  round owes its `@review`), `pushed` is true and the attempt is kept, where
  before the split — `Record attempt` after provisioning, the backstop
  pushing the merge — that round burned none. Bounded to one attempt: the
  next round had nothing to merge, pushed nothing, and was refunded. The
  refund was the one marvin write outside the per-PR group (next bullet),
  and decremented the sticky comment's *current* count rather than the
  gate's stale value. **The refund is gone** since step 3 of
  [untrusted-agent-job.md](untrusted-agent-job.md) (decision: Ransom,
  2026-09-29): `agent_skipped` was the fix job's own output, which a
  compromised runner could set on every round, and no evidence of "the
  agent step was never entered" is out of that job's reach. Every attempt
  counts now, one whose agent never ran included: an infra failure before
  the agent spends one attempt of the cap.
- **Concurrency covers `gate` and `fix`, not `land`.** Ordering inside a
  concurrency group is arbitrary and at most one job pends, so a land job
  that had to wait behind the next run's gate could be cancelled as the
  older pending job and its bundle lost. The land job runs ungrouped; the
  residual overlap (a landing pushing while the next run's agent has
  already checked out the old tip) ends in the land composite's
  non-fast-forward refusal — reported on the PR, never forced — and the
  landed push re-runs CI, which re-triggers the loop on the new tip. The
  same arbitrary ordering can cancel a *pending `fix`* instead (it lost the
  group to the next run's gate, then was the older pending job when that
  run's `fix` queued), so the land job's `Land` step is skipped when the
  fix job's result is `cancelled` — as `claude-review.yml`'s land job is —
  rather than failing its artifact download and reporting "Landing failed"
  on the PR for a round whose agent never started; the attempt counts
  either way (no round is refunded). A run cancelled by hand mid-agent
  lands nothing either. The land
  job as a whole is additionally gated on the gate job's *success*, not only
  on its `act` output: a gate that failed after deciding `fix` (a
  `Record attempt` API write that did not go through) skips the fix job,
  leaving the same no-artifact shape. That case ends as it did before the split: a red gate job with nothing on
  the PR.

What the review-fix conversion (#83) added on top of that model — the
review loop is the first workflow where the *agent itself* writes into
the manifest (decision: Ransom, 2026-09-09 — every comment the loop
produces is posted by the land job as marvin after the push lands; the
agent posts nothing and resolves nothing in-run):

- **The agent's writes are manifest fields.** The fix prompt keeps its
  review-addressing guidance and swaps every "post/resolve/push it yourself"
  instruction for a JSON file the agent writes under the landing directory,
  `manifest-extra.json`, with at most four keys: `replies` (a rationale for
  a declined inline comment — `{review_comment_id, body_file}`, the id being
  the thread's first comment as `gh api …/pulls/N/comments` returns it),
  `resolve_threads` (the `PRRT_…` node ids of threads it fully addressed in
  code — never a declined one), `handback` (`true` = the workflow posts
  `@review`) and `handoff_body_file` (the hand-off summary; the land job
  prepends the `<!-- auto-handoff -->` marker itself, so the agent never
  writes a marker). The `Compose landing manifest` step whitelists those
  four keys — a `comments` or `issues` entry from the agent would be a
  posting channel the split closed — and *normalizes* rather than passes
  through: a mistyped field (a string `"true"`, a fractional id, a non-PRRT
  thread id) is dropped with a warning, because the validator's refusal is
  all-or-nothing and would take the agent's commits with it.
  `resolve_threads` is attached only when the agent committed real changes
  (the codex rule: a round that changed nothing settled nothing); `land`
  intersects the ids with the PR's own threads before resolving, so a
  foreign or hallucinated id is skipped there.
- **The ending contract is enforced, not backstopped.** A run that committed
  anything must set exactly one of `handback: true` / `handoff_body_file`.
  Both (always) or neither (when the agent committed) is a violation: the
  composer drops both, sets no stage, and puts an explanation into the
  manifest's `error` with `fail_run: true` — the land job still pushes the
  commits and posts the replies and resolutions, then posts the contract
  error and fails the run, leaving the board at Agent for a human to resume.
  The old `Ensure hand-back after push` backstop (which turned "pushed
  without a hand-back" into a redundant `@review`) and the `Detect agent
  self-handoff` comment scan are gone: the hand-back and the hand-off are
  fields of the manifest that carries the push, and `stage: Review` rides
  with the hand-off alone (the old `Stage - Review (self-handoff)`
  behaviour; the hand-back is mid-flight and sets no stage — atlas-
  tracking.md's one rule, Ransom, 2026-09-18). `Push base merge if
  unpushed` is gone as in #82 — the runner's
  merge sits above the start SHA and lands through the bundle.
- **A round the agent concluded nothing about is concluded by the
  composer, the codex way.** When the agent committed nothing of its own
  (HEAD at the start SHA, or exactly the runner's clean base merge) and set
  neither field, the round ends with a *hand-off* whose body is the agent's
  final message (de-fanged; the same ping/header shape as the codex
  no-change hand-off) — not with a re-review, and not silently: a re-review
  of unchanged code re-derives the same findings, on a moving base a
  merge-only re-review defeats the gate's no-progress check every round
  (the leak the backstop paragraph below describes), and a silent round
  strands the board at Agent. An agent that sets `handback` without
  committing is honoured (the gate's no-progress check escalates the stall,
  as it did when the agent posted the request itself). With a Surface error
  the error report is the round's only comment, as before.
- **The codex path decides hand-back vs hand-off from HEAD, as its old
  landing step did.** `Commit codex fix` writes one de-fanged body: a plain
  summary when codex committed changes (the manifest carries it as
  `comments[]` with `handback: true` and the `RESOLVED-THREADS:` ids as
  `resolve_threads`), or the no-change / merge-only header when it did not
  (the manifest names it `handoff_body_file`). The `resolve-reported-threads`
  composite runs in the fix job in parse-only mode (`resolve: "false"`, the
  job token, its new `ids` output) — the fix job holds no write token, so
  the resolution is the land job's, from the manifest.
- **`Record round` moved into `gate`** (a marvin write), before the sync and
  provisioning steps it used to follow; the land job's refund (removed
  since, like the CI-fix loop's) therefore broadened exactly as #82's did (agent step did not succeed, no execution
  output, nothing pushed), with the same one-round regression on a
  provisioning failure over a stale branch, and narrowed again with it on
  2026-09-22 (Claude Security 4628734): the round was refunded only when the
  agent step was never entered (`agent_skipped`, the fix job's own output)
  and nothing was pushed. Since step 3 of
  [untrusted-agent-job.md](untrusted-agent-job.md) no round is refunded:
  that output was the untrusted job's word, and every round counts. Two
  companions close the loop the finding described (a steered agent killing
  its own step with `handback: true` in its manifest, the round then
  refunded to 0 and the bare `@review` posted, without bound): a hand-back on a
  manifest with no bundle is honored only when the agent step succeeded —
  in the fix job's composer, and again in `land` through its
  `allow-no-change-handback` input, the trusted copy — and the gate's
  no-progress check keys on the recorded head marker alone, since a refund
  kept the marker while it could take the count to 0, where a `prev >= 1`
  guard skipped the check.
- **Verification** (issue #83): `grep -n MARVIN_TOKEN` over the workflow
  names only `gate` and `land`; on a caller, a review with two inline
  suggestions where the agent addresses one and declines the other should
  end with the fix pushed as marvin, a marvin reply on the declined thread
  (left unresolved), the addressed thread resolved, exactly `@review`
  posted and the stage at Review; a doc-only-nit round ends with the
  marker-led hand-off and no `@review`; a manifest naming a thread id from
  another PR is filtered by `land` with a warning; an agent setting both
  fields gets neither posted, a contract error and a red run.

What the dev-agent conversion (#84, 2026-09-11) added — the one workflow
that creates branches and PRs, and the one with interactive users who saw
the agent push mid-run:

- **One push per run, at the end, by the land job** (design decision,
  accepted in #84). The agent commits and stops; nothing appears on the
  branch until the run ends. Interactive users who relied on a mid-run push
  to see CI lose that; iterating on CI is the `@auto` loop's job. `claude`
  became `gate` (trigger check, fork-head refusal, engine/label read, 👀,
  stage → Agent, the `@auto` opt-in and counter reset — the two pre-agent
  marvin writes only ever needed to sit behind the trigger gate, which #63
  did), `agent` (checkout, credential assertion, the base-SHA record,
  sync-branch on the job token, provisioning, the prompt and settings
  composition, the action step, the origin-URL reset, the codex path,
  provenance, the Surface step, the manifest composer, `emit-landing`) and
  `land` (the `land` composite with `MARVIN_TOKEN || github.token`, plus
  two steps for a cancelled agent job: a note and the stage move — the
  composite is skipped then, as in the loops, so partial commits are never
  pushed on the strength of an `always()`).
- **The issue branch is created locally and never pushed by the action.**
  Verified in claude-code-action's source (v1): tag mode's `setupBranch`
  ends in `git checkout -b <claude/issue-N-…>` with no push
  (`src/github/operations/branch.ts`), and its post-run step
  (`src/github/operations/branch-cleanup.ts`) first asks the API whether
  the branch exists on origin and returns without auto-committing, linking
  or deleting anything when it does not — which, with the agent unable to
  push, is always. So the run's tracking comment carries no "Create a
  PR" link and no branch link; the land job's "✅ Opened a pull request"
  comment on the issue is the pointer. One consequence for the deny list:
  tag mode tells the agent to push through the action's own wrapper,
  `<action path>/scripts/git-push.sh origin <branch>`, and allows it by
  that path — a `Bash(git push:*)` rule never sees it — so the composed
  settings deny `Bash(*/scripts/git-push.sh *)` as well (Claude Code
  matches `*` anywhere in a Bash rule), on top of the loops' list.
- **The PR open is a manifest field, composed the way `Open or adopt PR`
  did it.** An issue run whose HEAD moved (and descends from the recorded
  base tip) sets `pr.open` with the tip commit's subject as the title (the
  agent is told its last commit's subject and body become the PR title and
  description; codex's subject is its final message's first line as
  before), a body of `Fixes #N`, the commit body and the run link,
  `pr.base` from `base_branch`, `pr.labels` from the gate's label read
  (`auto` on an `@auto` run or an `auto`-labelled issue — the issue's label
  counting only when a write-access human applied it, finding 4628438 —
  plus the issue's `engine:*` labels, each under the same labeler check
  (#139) — read in the trusted job, not after
  the agent ran; the land job passes that same read to the validator as
  `allowed-pr-labels`, so the manifest may not name a label the gate did
  not, finding 4628441) and `pr.issue` for the link comment. `land` adopts an open PR for the
  branch instead of duplicating it, labels on both paths, and `handback:
  true` rides on that manifest whenever those labels carry `auto` — the
  dev agent is the third hand-back writer, next to the two fix loops, and
  the `@auto` loop's first review comes from it now that the reviewer
  stubs' auto-review-on-open is off (2026-09-16; keyed on the label array
  `land` applies, so hand-back and label cannot disagree; not owed with an
  error in the manifest, which hands back to a human instead) — or when
  the caller's `request_review_after_open` asks for one, so the
  `@review` posts after the PR step has labelled — the ordering the input
  existed for. The start SHA of an issue run is the base branch's tip
  recorded after checkout (`origin/<base_branch or default branch>` — the
  fetch-depth-0 clone holds every remote branch); a PR run's is
  sync-branch's pre-merge tip, or on a closed PR (which the sync skips) the
  live tip it read — the closed-PR continuation still depends on the agent
  checking that branch out itself, as it always did, and a HEAD that does
  not descend from it lands nothing. Nothing is bundled at all unless HEAD
  is *on* the run's branch (the composer's `read_only` output drives
  `emit-landing`): the checkout lands on the event's default ref, which on
  the fork (default `meridian`, base `main`) is ahead of the recorded base
  tip, so a run whose agent never initialized its branch — provisioning or
  the action step failed first — would otherwise read `main..meridian` as
  agent work, invent a placeholder branch and ask for a PR (review round 1
  of #84 reproduced it); the same rule keeps a closed PR the sync skipped,
  with HEAD on a default ref whose history may contain the PR's merged tip,
  from receiving a push. "On the branch" includes a HEAD detached at its
  tip (a `git checkout --detach` after the commit; review round 2), and
  everything else the agent left behind is refused *loudly* — a branch that
  exists with HEAD elsewhere, a branch the action or codex prep named that
  no longer exists (renamed or deleted; the action's `branch_name` output
  keeps the original name, so this ended as a green "no code changes" run
  in review round 3), or, with no branch named, a HEAD away from the
  checkout: the composer writes an error with `fail_run: true`, posts no
  no-change relay and sets `stage: Review` whatever the trigger, so a
  rejected `@auto` run is not stranded at Agent. Only a named-nothing,
  moved-nothing run is the quiet early-failure fence. The action step also
  asks its App token for
  `actions: read` (`additional_permissions`, as the CI-fix loop did until
  it moved to the job token on 2026-09-30): the
  job's own `actions: read` covers the job token, not that token, and "why
  is CI red" is an everyday dev-agent request the PAT used to cover.
- **The hand-back keys on the label, not only the trigger.** A PR run whose
  HEAD moved owes exactly one `@review` when the run is autonomous — an
  `@auto` trigger *or* an `auto`-labelled PR (the gate's `auto` output) —
  where the old `Ensure hand-back after agent push` step fired on the
  `@auto` trigger alone. A plain `@claude fix` on a PR the loop owns now
  re-engages the loop (issue #84's fourth verification item). Merge-only
  runs owe it too, as the old backstop's post did. An errored run owes it
  on neither path — the PR it ran on, or the PR it opens — since the dev
  agent took over the loop's first review: its commits still land and the
  ⚠️ posts, but the stage hands the PR to a human rather than the loop
  (before that, a PR run owed the `@review` whatever the step's outcome).
  The stage rule: Review, except a run that handed the PR back to the loop
  (the hand-back above, on the PR it ran on or the one it opened) — that
  hand-back is mid-flight, so the card stays at Agent whatever the trigger
  phrase (atlas-tracking.md's one rule; Ransom, 2026-09-18 — until then the
  exception keyed on the `@auto` phrase, so a `@claude` run on an `auto`
  item set Review alongside its hand-back).
- **The agent's one manifest key is `comments`.** The prompt says: commit,
  never push or post, and to say something on the issue/PR write a body
  file under the landing directory and add `{number, body_file}` to
  `comments` in `manifest-extra.json`. The composer whitelists that key
  alone, pins `number` to the run's own issue/PR (an agent-chosen number
  would be a posting channel onto other threads), requires a plain,
  non-dot file name that is a regular file (no symlink) under the landing
  directory, de-fangs it in place with the codex summary's sed, truncates
  it under the size caps and keeps at most five — each dropped entry a
  warning, never a validator refusal that would take the commits with it.
  A Claude run that
  succeeded, committed nothing and
  left no comment has its final message relayed as a comment (the CI-fix
  loop's relay; `🤖 claude (dev agent): no code changes were made`), so a
  question gets its answer on the thread from the machine account (issue
  #84's fifth verification item) — note that in tag mode the action's own
  tracking comment, posted as the Claude App, carries the same answer, so
  the relay is a second copy; drop it if that proves noisy. The
  `REVIEW_ETIQUETTE` prompt paragraph (resolve addressed threads, reply
  with rationale to declined ones via `gh api`) stays as it was: those
  writes run as the action's App token, exactly as on a marvin-less caller
  before — routing them through the manifest's `replies` /
  `resolve_threads` the way the review loop does is a follow-up.
- **`Verify agent work landed` is gone; the Surface step checks the tree.**
  The land job knows what it pushed, so the old "did the push happen"
  check has nothing to verify; what can still strand work is an
  uncommitted tree, and the Surface step reports that as the run's error
  (the loops' completed-but-blocked clause: tracked-file edits with HEAD
  still at the start SHA or exactly the runner's merge). `Model
  provenance` runs without a token and its note travels as
  `provenance_comment_file`; the Surface step writes its message to the
  manifest's `error` and the land job posts it and fails the run.
- **The marvin-less fallback stays.** Unlike the loops (whose gates exit
  without the secret), `claude.yml`'s land job runs `land` with
  `MARVIN_TOKEN || github.token`, so a caller without the secret still gets
  a github-actions[bot] push and PR — no CI, and blocked where
  Actions-PR-creation is disallowed, as documented since Phase 0. That is
  why the land job's token holds `contents: write` and the agent job's is
  read-only.
- **Verification** (issue #84): `grep -n MARVIN_TOKEN` over the workflow
  names only `gate` and `land`; on a private caller with the secret an
  issue-triggered run acks, stages Agent, commits, and `land` pushes the
  branch as marvin, opens the PR with `Fixes #N` and the run link, CI runs
  on it and the stage is Review; the same on a caller without the secret
  pushes and opens as github-actions[bot] with a green run; `@claude` on an
  open same-repo PR lands the commits as marvin and, on an `auto`-labelled
  PR, exactly one `@review` follows; a question produces no push and no PR
  and the answer appears via `land`; the codex engine does the same on an
  issue and on a PR with its final message posted by `land`; a cancelled
  agent job lands and posts nothing except the error note.
  `tests/test_dev_agent_composer.py` covers the composer's rules and checks
  that every `workflow_call` input declares a `type` (an input without one
  fails to load for every caller).

**The reviewer (#81, 2026-09-10) is the first conversion.** `claude-review.yml`
is `gate` (trigger check, 👀, stage → Agent, engine label read) → `review`
(checkout, provisioning, the agent; names no GitHub-write secret — the codex
engine's `OPENAI_API_KEY` is the one secret it holds, unavoidably) → `land`
(the `land` composite, then the landed-review check as marvin with the job
token as fallback — in external mode the nudge's target is the proxy issue,
and the job token has `issues: read` only: a reusable workflow cannot request
more than the callers' stubs grant). Three things the reviewer needed that
the dev-agent shape did not:

- **It never commits, so its land job must never be a push channel.**
  `emit-landing`'s `read-only` input skips git entirely (`head_sha` =
  `start_sha`, no bundle — so a reviewer that checked out the base branch to
  compare is not reported as a rewrite, and on the codex path nothing runs
  git in the workspace codex had write access to, which is why the reviewer
  needs no reclaim step); `land`'s `refuse-bundle` input is the enforcing
  side: the validator refuses any manifest that carries commits, claims
  HEAD moved or ships a `commits.bundle`, whatever the review job uploaded —
  and, since 2026-09-22, any that carries `pr`, `replies`,
  `resolve_threads`, `handoff_body_file` or `handback: true`, the fields
  only a landed commit or a loop's fix agent owes (a forged `handback`
  would otherwise post the live `@review` and re-run the reviewer on its
  own PR without bound; Claude Security finding 4628439).
  The same flag turns the push-side branch rules off (charset, default
  branch, refused list): with nothing pushed, `branch` is only the pin to
  the run's PR head ref, and a fork-head PR whose branch is `main` — the
  common outside-contributor shape — must review green, not fail at
  `validate` after the review posted (found in review of #91).
- **The codex verdict comment must carry live markers.** Every `comments[]`
  body is de-fanged, which would split `claude-review-summary` /
  `claude-review-verdict:…` and the @auto loop would never see the verdict.
  The manifest's `review_verdict` (`clean` | `suggestions`) makes `land`
  post one of two fixed bodies verbatim — the second such body after the
  hand-back; no agent text reaches it — after `comments[]` and only when the
  Post step lost nothing, so a verdict never posts over a review body that
  did not land (Report names it as withheld instead).
- **The Claude reviewer's review is files, not posts (#114, 2026-09-17).**
  Phase 1 converted the codex path only; the Claude reviewer kept
  `pull-requests: write` on the review job's token and posted its summary,
  inline comments and verdict marker itself with `gh` and the action's
  inline-comment MCP tool — a reviewer steered by hostile PR content could
  post arbitrary comments and a forged verdict as the job's identity (the
  residual five of the seven Phase 2 stub reviews raised). Now the review job
  token is `pull-requests: read` (the diff and the thread), the prompt's
  posting instructions are writing instructions — `summary.md`,
  `verdict.txt` and an optional `inline.json` under `$RUNNER_TEMP/review`, a
  directory outside the workspace that the compose-settings step allows for
  the file tools with an `Edit(//…/**)` absolute-path rule (the Write tool is
  checked against Edit rules) and nothing else. On the sandboxed paths that
  directory is also on the sandbox's `filesystem.denyWrite`: an `Edit` allow
  rule and `--add-dir` widen what sandboxed *commands* may write exactly as
  `allowWrite` does, so without the deny a contributor's build hook or test
  could write the review files itself and land a forged verdict as the
  machine account (review round 1 of #116); the deny holds inside the wider
  allow, and the sandbox governs Bash and its children only, so the agent's
  built-in Write tool still writes them — and a `Prepare
  Claude review for landing` step turns the files into the manifest: the
  summary as `comments[]` flagged `review` (so `land` appends the
  `claude-review-comment` marker after its de-fang — pr-feedback-context's
  anchor for the next fix round, which the de-fang would otherwise split), the
  line-level findings as `review_comments[]` (`path`, `line`, `side`,
  `body_file`; `land` posts each through the pull-request review-comments API
  anchored to the PR's current head, and folds one that cannot anchor — a
  422, the line outside the diff — into bounded follow-up comments of
  final de-fanged bytes, a new one before the next entry would overflow the
  budget under the 60,000 de-fang cap and a single over-budget entry packed
  greedily into pieces that fill the open chunk and then new ones, a line
  longer than the room left cut at the last UTF-8 character boundary that
  fills it — never inside a character: gh serialises a stray byte as U+FFFD
  rather than refusing it — so the cap never has anything to cut, rather
  than losing it or withholding the verdict; a chunk that fails to post is a
  recorded failure), the verdict as `review_verdict`
  exactly as the codex path. External mode lands the summary alone, as one
  comment on the proxy issue. The land job's job token is read-only too
  (`pull-requests: read`, for the composite's lookups): its writes — the
  same set as before plus the inline comments, the `land` row in the table
  above — are the machine account's only, and the job-token posting
  fallback (`|| github.token`, posts from `github-actions[bot]` on a
  marvin-less caller) is retired (decision: Ransom, 2026-09-17): the
  reviewer requires the app secrets, as the two loops already do, and a
  caller without them gets a loud refusal in the run log. That is what lets
  the caller stubs grant the reviewer `pull-requests: read` — a caller may
  grant more than the reusable requests, never less — so the caller's grant
  now bounds the reusable's token and no regression here could hand the
  review job write again. The posted-review check that counted the
  agent's comments through the API is now a landed-review check on `land`'s
  outputs (`posted_verdict` in pr mode, `posted_comments` in external mode),
  gated on the land step having succeeded (a failed landing is already
  reported). The settings deny list follows the fix job's model above: the
  gh posting verbs and the inline-comment MCP tool are denied at runtime
  whatever the caller's `settings` say — guard rails, around the action's
  App token until 2026-09-30 (which the job's permissions did not scope)
  and around the read-only job token since, which can no longer post.

The review job's `Surface agent errors` no longer posts: its message is the
manifest's `error` (fail_run true) and the land job posts it, de-fanged, and
fails the run after the stage move — a failed review still owes the board
its move back to Review. The `pr_number` pin comes from the event payload,
the PR head ref from the gate job's API lookup (`head_ref`, a gate output
computed before any untrusted code ran), and external mode — which names no
PR of ours — uses a fixed `review/external-<issue>` branch name that the
land job's `branch-prefix` pins. MARVIN_TOKEN is absent from the `review`
job; a marvin-less caller's land job used to fall back to the job token
(posts from `github-actions[bot]`, which trigger nothing — as the codex
posting step's fallback already did) until #114 retired that fallback with
the stubs' write grant.

## Model selection: prefer Opus, fall back gracefully

Default is the `opus` alias with `--fallback-model default` (decision:
Ransom, 2026-09-23, "I'd like everything to switch to Opus"; the default was
the `fable` alias until then). Claude Code's `--fallback-model` fires not
just on overload but on an **unavailable/retired** primary, and `default`
expands to the account default. So `--model opus --fallback-model default`
means "prefer Opus, degrade to the default if it's gone" in one invocation,
with no pre-flight availability probe.

This was verified the hard way, while the default was still `fable`: when
Fable became unavailable, a run's init line still reported `claude-fable-5`,
but `modelUsage` in the execution log showed every token served by `claude-opus-4-8` — the fallback fired
correctly, and **the init line echoes the *requested* model, not the one that
ran.** Always read `modelUsage` to know what actually executed. The
`model-provenance` composite action does that on every Claude-path run: it
writes the served-model token table to the job summary (plus the run's cost,
duration, turn count, `is_error` and result subtype — numbers and booleans
only, never the free-text `.result`), and posts a note on
the issue/PR (as the machine account, first line `<!-- model-provenance -->`)
when an **unexplained** non-requested model served output tokens — or when the
result errored with text that reads like a classifier refusal. Haiku is
excluded outright (Claude Code's own subagent/summarization traffic on every
run). Other non-requested models are first attributed against the `Agent`/
`Task` tool-use `model` inputs in the log: a subagent the agent launched on
`opus` lands in `modelUsage` exactly like a per-request fallback would, but it
is the agent's own choice, so it is recorded in the job summary only
(decision: Ransom, 2026-09-02, after fork #398's two opus subagents drew a
fallback-shaped note). The note posts in two shapes: when the requested model
served nothing, "fallback fired" outright — nothing is attributed then, since a
whole-run fallback landing on a model a subagent also asked for is still the
fallback; when the requested model also served, a hedge, because only the
Agent tool's `model` *input* is attributable — a subagent model set in
`.claude/agents/*.md` frontmatter, a built-in agent default, or the Workflow
tool's `agent({model})` leaves no such input and is indistinguishable from a
per-request fallback. It only judges the fallback when the log has an init
line to compare against; without one it reports the table and says so.
Best-effort: every path exits 0.

The `opus` alias (not a pinned id such as `claude-opus-5-5`) is used so the
model floats with Opus releases.

## Permissions: settings.json, allow-list, layered separation

### Two layers

- **Layer 1 (hard, GitHub-enforced): job `permissions:`** — the token scope.
  Dev = `contents: write`; reviewer = `contents: read`. This is the *real*
  privilege boundary and it cannot be changed by settings.json (it's the OAuth
  token's scope). Reusable-workflow `permissions:` are static, which is *why*
  the reviewer is a separate workflow — you can't downgrade permissions per
  input.
- **Layer 2 (soft, Claude-enforced): settings.json `permissions`** — which
  shell commands Claude will attempt. Largely shared between the agents; the
  token scope does the real separating.

### No root for the agent uid

Rule (Claude Security finding 4629153, criterion 2, 2026-09-23): on every
engine path — the dev agent, the reviewer and both `@auto` loops, Claude and
codex — the uid the agent runs as has no passwordless sudo and no other route
to root when the agent step starts. Runner-side setup that needs root
finishes before that point. Root matters beyond the VM itself because the
runner's own process holds the job: `Runner.Worker` keeps every secret of
the job message in its memory, and root (or the same uid, where the kernel
allows it) can open its `/proc/<pid>/mem`.

- **Claude jobs** (`agent`, `review`, `fix` in the two loops): since plan
  step 5 of design/executed-paths-residual.md the agent is the
  unprivileged `claude-agent` user, created by `create-codex-user` (`user:
  claude-agent`) with no sudoers entry and no group but its own and
  `runner`'s, and started by the launcher's wrapper in its own PID and
  mount namespace with every capability dropped. `claude-agent-launcher`
  checks it as that user before the action step (no sudo, no Docker, Yama
  `ptrace_scope` 1 or more), and the namespace's isolation check repeats
  that right before the CLI starts, together with no readable environment
  or memory of another process and no runner command file or credential.
  The runner keeps its sudo: the post-agent reclaim needs it (kill, chown,
  the Workload Identity ACL), so the jobs no longer run `drop-runner-root`
  (decision: Ransom, 2026-09-24, option a — the drop existed because the
  agent was `runner`).
- **Codex jobs**: the agent is the `codex` user, created by
  `create-codex-user` with no sudoers entry and no group but its own and
  `runner`'s, and started by codex-action's `unprivileged-user` strategy
  (`sudo -u codex`). The runner keeps its sudo — the reclaim and codex-usage
  need it after codex — so the codex jobs do not run the drop; the runner's
  sudo is protected there by the reclaim and the runner-side PATH boundary
  (design/codex-engine.md → Hook-safe landing, → Runner-side search path),
  and ptrace across uids needs CAP_SYS_PTRACE at every Yama scope. The
  Claude jobs share both.

The `drop-runner-root` composite stays for a caller that runs an agent as
the runner itself (a direct caller's own agent job): while sudo still works
it sets `kernel.yama.ptrace_scope` to 2 (attach-mode access to another
process then needs CAP_SYS_PTRACE; 1 would still honour a `PR_SET_PTRACER`
exception a process grants itself, 3 cannot be lowered again), takes the
runner out of the `docker` group and makes every docker socket under `/run`
`root:root` 0600, makes `/usr/local/sbin` and `/usr/local/bin` `root:root`
with nothing inside writable by group or other (review round 1 of #151;
decision: Ransom, 2026-09-23), and replaces `/etc/sudoers` with a
`visudo`-checked policy that grants root alone, then fails the step unless,
from the runner, `sudo -n true` and `sudo -n -l` both fail, the scope reads
back 2 or more, no docker socket is writable, nothing but a symlink in those
two directories is writable, `Runner.Worker`'s `mem` does not open, and the
job's processes hold neither `disk` nor `lxd`.

`tests/test_agent_root_boundary.py` checks that no agent job runs the drop,
that the Claude agent is started through the launcher after its user exists
and that the launcher runs the pre-action check, the codex user's launch and
grants, and the composite's fail-closed checks with stubs;
`.github/workflows/root-boundary-smoke.yml` runs the composite and the probes
on a hosted runner as `runner` and as `codex`.

What callers lose: agents of both engines have no sudo and no docker, and
cannot attach a debugger (`gdb`, `strace`, `py-spy`) to processes of another
user. Nor can they install into `/usr/local/bin` or `/usr/local/sbin`
(`npm install -g`, a copied binary): installs go to `~/.local/bin`, a venv
or `node_modules`. Tests that need root or a Docker daemon run in the
caller's CI instead (decision: Ransom, 2026-09-23). No agent job runs a
caller's `claude-setup` any more; provisioning is the stub's `provision`
recipe, run as the agent user (Provisioning, below).

What stays open:

- **The runner keeps root.** Trusted runner-side code (the action's own
  process, the workflow's steps) runs with sudo while the agent runs; the
  agent reaches none of it (its uid, its namespace), and nothing from the
  checkout runs as the runner.
- **Other root-owned world-writable directories.** The hosted image ships
  the `/opt` tree mode 777 (actions/runner-images,
  `configure-environment.sh`) and `/usr/local/bin` likewise; the agent
  users' PATH checks make every such hop on the job PATH runner-only before
  the agent user can write it (`assert-runner-only-path`), but directories
  off the PATH stay as they are. That matters only where a root process
  executes from such a place during the job.
- **Read-mode inspection.** Yama restricts attach-mode access only; the
  agent's namespace is what hides the host's processes from the Claude
  agent, and codex relies on the uid boundary (`hidepid` is not set).

### Why settings.json over `--allowedTools`

We migrated from `--allowedTools` (a comma-string in `claude_args`) to inline
`settings.json` because:
- It's a clean JSON array, easier to maintain.
- It supports `deny` rules, which `--allowedTools` cannot. The reviewer's
  `deny` of `Edit`/`Write`/`git push`/`git commit` makes its read-only intent
  explicit and survives even a `claude_args` override (deny beats allow,
  absolutely).

Important precedence facts (verified): `claude_args --allowedTools` *overrides*
settings.json permissions, so when migrating you must **remove** `--allowedTools`
or settings get ignored. settings.allow is additive to the action's defaults
(it doesn't silently drop the file-editing tools the dev agent needs).

### Why an allow-list, not allow-all + deny

These workflows are triggered by partially attacker-controllable text (an
outsider can author an issue body; an insider labeling it runs Claude on that
text). An allow-list caps the blast radius of prompt injection; a denylist
inverts that (anything not explicitly denied runs). So we enumerate allowed
commands rather than allowing everything and blocking the dangerous bits.

### Sandboxing and the verify loop

claude-code-action denies `Bash` by default (and headless runs auto-deny
anything not allow-listed — there's no human to prompt, so the permission
system degenerates to a pure allow-list; "auto mode" / `bypassPermissions`
would only *remove* that backstop, which we don't want for injection-triggered
runs). The cost showed up immediately: an early run wrote a full implementation
**plus tests it couldn't run**, shipping a latent bug ("CI will validate"). We
granted a **scoped Bash allow-list** for the test/lint loop (`pytest`, `ruff`,
`mypy`, `pip`, `python`/`python3`, `uv`) so the agent verifies its work, and
told it to run the trio before opening a PR. A re-run then caught and fixed a
real test bug. We deliberately did **not** grant full Bash.

Since Claude Code 2.1.287 a headless run with no `--permission-mode` starts in
auto mode, which lets Write and redirects into the working directory through
and sends commands no rule matches to a model classifier. So every Claude job
passes `--permission-mode default` first in `claude_args`, which keeps the
allow-list above as the boundary; a caller's `claude_args` come later and may
override it (issue #200, tests/test_permission_mode.py).

That test checks the flag, not what the CLI does with it. Repeat the
permission check whenever claude-code-action@v1 moves to another Claude Code
release (the launcher installs whatever release the action pins), and when a
job's default `settings` or `claude_args` change:

- Run the official Linux x64 and ARM64 builds in an Ubuntu container as an
  unprivileged user, against a stand-in Messages API that asks for a fixed
  list of tool calls. Use each job's composed settings and `claude_args`,
  and leave every target path writable, so a refusal comes from the
  permission engine and not the filesystem.
- Compare each case with 2.1.278, the last release checked that did not
  start in auto mode. Expected: the dev and fix agents' Edit and Write run.
  For same-repository reviews, writes and redirects into the landing
  directory run. For fork-head and External reviews, the built-in Write
  tool can write the review files, but Bash and its children must not write
  or redirect into the landing directory or the checkout; sandboxed writes
  stay in the scratch copy. Refused in every job: writes and redirects into
  the working directory by the reviewer, redirects there by any job,
  commands no rule matches (beyond the read-only ones Claude Code allows
  itself, such as `git status`), and the denied push and posting commands.

The harness and its results are kept in Ransom's notes, not in this
repository. On 2026-10-05, 2.1.289 with `--permission-mode default` matched
2.1.278 in all 57 cases (25 with the settings of meridianlabs-ai/actions'
triage job, 32 with this repo's dev and same-repository reviewer settings)
on both architectures. The fork-head and External reviewer settings, with
their sandbox, were not run. With no mode, 2.1.289 still started in auto
mode: workspace writes ran and some allowed commands were refused.

Allow-list brittleness is real: `Bash(python:*)` does not match `python3 ...`,
and `gh` was initially missing (so the dev agent's `gh pr create` was silently
denied and it fell back to a compare link). Both invocation forms and `gh` are
now allow-listed.

Checkout is `fetch-depth: 0` (full history + tags): setuptools-scm needs tags
to compute a version (a shallow clone produced a version that conflicted with a
pinned dependency), and the agent uses `git log`/`blame` to understand code.

### Provisioning the environment for the verify loop

The allow-list grants permission to run `pytest`/`ruff`/`mypy`, but a bare
`ubuntu-latest` runner has neither the dev tools nor the package installed — so
without a setup step the agent can only fall back to `py_compile` and reasoning
(observed: a reviewer reported "env not provisioned: no pytest/inspect_flow" and
LGTM'd on static checks alone). All four workflows therefore run a setup step
between checkout and the agent — the dev agent and reviewer from the start,
the two `@auto` loops since 2026-09-09. The loops went without for their first
weeks because the gap was invisible on the Claude engine, which installs what
it needs from inside the agent: it was the codex engine, sandboxed with no
network, that exposed it — every codex fix round on inspect_flow#824 ran in a
bare checkout, pushed changes verified only by tests that import nothing, and
finally declined to fix at all (see design/codex-engine.md).

**The agent user provisions (since 2026-09-24).** Plan step 5 of
[executed-paths-residual.md](executed-paths-residual.md) retired the
`claude-setup` convention described next on the Claude jobs too, as the codex
jobs had on 2026-09-22: no agent job runs `./.github/actions/claude-setup`,
because a composite action can only run as the runner and nothing from the
checkout may run as the runner in an agent job. Every agent job provisions
with the `provision-fallback` composite run as the engine's unprivileged
agent user (`claude-agent` or `codex`) under `env -i`: the caller stub's
`provision` recipe (else the earlier `codex_provision`), or the generic
dev-install on a Python project. Nothing goes on the job PATH; the
composite's `bin` output becomes the agent's PATH (the Claude launcher's
`path-prefix`, codex's `config.toml`). Callers move what their `claude-setup`
did into `provision`; executed-paths-residual.md → Compatibility lists each
caller's recipe and what it loses (the setup action's GitHub cache, Docker).
The rest of this section is the convention's history.

The mechanism was a **convention, not a duplicated command**. A caller repo opts
in by adding a `.github/actions/claude-setup` composite action; the workflows
run it via `uses: ./.github/actions/claude-setup`, guarded by
`hashFiles(...) != ''` so repos that don't define it are unaffected. Three
GitHub-Actions facts make this work and are worth recording (they were verified
against the docs, not assumed):

- **`./` resolves against the checked-out workspace** (the *caller* repo), not
  the repo that owns the reusable workflow. So the caller's own action runs. The
  shim should delegate to the repo's existing CI setup
  (`uses: ./.github/actions/<their-setup>`) rather than re-spelling the install,
  so the install logic lives in one place.
- **`uses:` must be a literal** — no `${{ … }}` interpolation — which is why the
  path is a fixed convention rather than a configurable input.
- **The Actions cache is scoped to the run's repo** (the caller), even though
  the step lives in our reusable workflow. So these runs restore the caller's
  normal CI entries when keys match, and the default-branch (`main`) cache is
  readable from feature branches, PR heads, and `issue_comment` runs — i.e.
  all of our trigger types. Agent runs **never save** one: every reusable
  workflow declares top-level `cache-mode: read` (Claude Security 4629157,
  2026-09-23; [agent-cache-scope.md](agent-cache-scope.md)), which GitHub
  enforces on each job's token, so a claude-setup cache action's save is
  skipped or refused and a runtime token the agent recovers can restore and
  nothing more. Restores are automatic; we don't manage keys here. The
  dispatch-only `cache-mode-canary.yml` checks the enforcement for a called
  workflow on a trusted trigger; its first run is recorded here once it has
  been dispatched from `main`.

The step is **fatal on failure** (no `continue-on-error`): a broken setup config
should surface loudly rather than silently degrade every run to static-only
review. One deliberate exception, in the two `@auto` loops and (since
2026-09-09) the dev agent: on the **codex conflict path** the sync step hands
codex the base merge still in progress, with conflict markers in the tree, and
provisioning runs over that tree — so a conflicted `pyproject.toml` or lockfile
fails the install *deterministically*, and a fatal failure would skip the very
round that exists to resolve the markers (every re-trigger failing
identically). There both provisioning steps set `continue-on-error` to "the
sync left conflicts" (non-empty only on the codex path; the Claude path aborts
its conflicted merge), the round runs static-only with the failure spelled out
in codex's prompt, and the next round — on the resolved branch — provisions
normally. The error-surfacing steps read the conflict list too, so they never
advise "re-trigger to retry" for that case (a log warning instead). The dev
agent kept the fatal stance until 2026-09-09; with the fallback added there,
a fork PR whose conflicted dependency file failed the install would have
failed every re-trigger, so it adopted the loops' tolerance on both steps.

**Fork asymmetry.** What's in the workspace — not which branch the workflow was
*resolved* from — decides whether the shim is found, and the two agents check
out different things on the inspect_ai fork:

- The **dev agent** checks out no explicit ref, so on the fork's live triggers
  (`issue_comment`/`issues`, resolved from the default branch) the workspace is
  `meridian`. A `claude-setup` action placed on `meridian` *is* present, so the
  shim fires. Because `meridian`'s source ≈ pristine `main` ≈ upstream, the
  installed env matches the `main`-cut branch the agent then edits.
- The **reviewer** deliberately checks out `refs/pull/{N}/head` (so it reviews
  exactly the upstream-bound diff), and the **two `@auto` loops** check out
  the PR head *branch*. On the fork both are cut from pristine `main` and
  carry no meridian files, so the shim is absent — and the reviewer used to
  stay on static checks there (the loops, until 2026-09-09, had no
  provisioning at all). A **fallback provisioning step** now covers this case
  in all three workflows (decision: Ransom, 2026-09-01 for the reviewer;
  extended to the loops 2026-09-09): when the shim is absent but the checkout
  has a root `pyproject.toml` (and the trigger passed the same gate that guards
  the shim — never in external mode, never on a cross-repository fork head),
  the workflow step itself bootstraps uv and dev-installs the project,
  mirroring the fork's claude-setup recipe. The recipe lives once, in the
  `.github/actions/provision-fallback` composite (referenced `@main` like the
  other shared step bodies); each workflow keeps only its own gate, timeout
  and — in the loops and the dev agent — the conflicted-round tolerance
  above. The earlier
  alternative — an extra checkout of `meridian`'s `.github/actions` into a
  fixed subdir — remains not done; the generic fallback needed no
  fork-specific wiring. Like the shim, the fallback is fatal on failure, with
  its own clause in each error-surfacing step. Non-Python repos (no
  `pyproject.toml`) still degrade to static review. For normal (non-fork)
  repos with claude-setup, all four provision identically as before. The
  fallback also excludes what it writes into the tree — `.venv/` and the
  `<pkg>.egg-info/` a setuptools editable install leaves in the source tree
  — via `.git/info/exclude`, because the loops' Claude-engine agent commits
  from that tree and the codex landing step stages with `git add -A` (the
  codex prep steps re-exclude both regardless).

  The fallback also **warms network-fetched caches** the tests need
  (2026-09-09): tiktoken's BPE files into its default `/tmp` cache, readable
  by the codex user, because the codex reviewer on inspect_ai#428 stopped on
  "an unavailable tokenizer download". Evidence-driven list in the
  composite; the warm is bounded by `timeout` (tiktoken downloads with no
  request timeout, and an unbounded stall would fail provisioning at the
  caller's step timeout), so a failed or stalled warm only costs a slower
  first test. The cache dir is left sticky-writable like `/tmp` so codex can
  still cache an encoding outside the list once it has egress.

  The **dev agent gained the same fallback on 2026-09-09** — it was the last
  path without one. Its PR-context runs check out the PR head too, so on the
  fork a dev-verb run on a PR (`@auto fix review feedback` on inspect_ai#428)
  had no environment at all: invisible on Claude, which installs its own,
  total on codex, which tried an offline install, failed, and pushed
  unformatted code with two mypy errors that CI then caught. In the same
  change every codex prompt (dev verb, both loops; the reviewer since
  2026-09-01) names the provisioned tools by **absolute path**: under the
  `unprivileged-user` safety strategy codex-action launches codex via `sudo
  -u codex` (no `-E`), and sudo's `env_reset`/`secure_path` replaces PATH
  before codex starts, so a venv on `GITHUB_PATH` does not resolve as bare
  names there (inspect_flow#818's codex dev run: `command -v pytest ruff
  mypy` printed nothing while the venv was on the runner PATH). Only the
  `drop-sudo` strategy, which this repo does not use, forwards the runner
  PATH. The prompts had asserted "the venv is on PATH"; the compose steps
  now run the discovery as the runner, where that PATH is in effect, and
  splice the paths in. (Superseded twice: since 2026-09-22 the discovery
  reads the provisioning composite's `bin` directories, the provisioning
  running as codex; since 2026-09-23 those directories are on the PATH of
  codex's own commands through its `config.toml`, so the tools resolve by
  name, which turbo-based scripts need: design/codex-engine.md → Tools in
  the codex sandbox.)

  Two details of a **fatal provisioning failure in the loops** are worth
  knowing when reading a "stalled" loop. The agent is skipped, but the
  runner's clean base merge sits above the manifest's start SHA, so the land
  job still pushes it and CI re-runs — the branch stays current (in the
  CI-fix loop that merge-only push also owes its `@review`; in the review
  loop the composer sets no hand-back on a failed round, and the recorded
  round counts), and a re-triggered round finds nothing left
  to merge, so a deterministic failure repeats the error comment at most once
  more and stops. And the failure *can* be deterministic without a conflict:
  the PR's own dependency change (a `pyproject.toml` that no longer installs)
  now fails provisioning on every trigger, where the Claude engine used to
  attempt that class of fix from inside the agent. Accepted — it is the
  reviewer's and dev agent's fatal stance applied consistently, and loud — but
  the error comment names the case and says to fix it by hand rather than
  re-trigger.

**Codex jobs provision as the codex user, never through the shim (2026-09-22;
Claude Security findings 4628446 and 4629153).** Each workflow runs the codex
engine in its own job since then (design/codex-engine.md → One job per
engine), and in that job the order is `create-codex-user` first, then the
`provision-fallback` composite with `user: codex` — its recipe, or the
caller's `codex_provision` recipe, runs under `sudo -u codex -H` — then
`create-codex-user` again in `reset-home` mode (every codex process killed,
the codex home re-created, so nothing provisioning left behind reaches
codex-action's runner-side reads), then the prompt composition (into
`$RUNNER_TEMP`, never the workspace) and codex. The shim is a
composite action and can only run as the runner, so the codex jobs never run
it, even on callers that define one: the caller's tree — its `pyproject.toml`
build hooks, its `claude-setup` — may be a branch the pipeline itself wrote
from an outsider's issue text, and it used to execute as `runner` (sudo, the
OIDC request token) ahead of the codex-action step holding `OPENAI_API_KEY`.
The Claude jobs keep both steps as they were: the Claude agent runs
unsandboxed as the runner on those heads anyway and executes the tree when
it runs the tests, so the pre-agent provisioning adds nothing there, and
those jobs no longer name the key. The compose steps read the tool paths
from the composite's `bin` output instead of the runner PATH.

External-review mode (`@review` on an `External` proxy issue) checks out an
outside contributor's PR head — **untrusted code** — into a job that holds
credentials: `id-token: write` (any process in the job can mint an OIDC token
and exchange it through the WIF rule for Anthropic API access),
`pull-requests: write` via the app token, and the agent's own Anthropic auth
in its step env. Installing the package (`pip install -e .` runs the
contributor's build hooks) or running pytest (collection imports every test
module) would execute that code next to those credentials — the
`pull_request_target` anti-pattern by another route. External reviews were
therefore originally static: the prompt forbade test runs outright.

**Fork-head PRs are the same problem on the repo's own PRs** (issue #59,
from the 2026-09-04 security scan). A PR whose head lives in a fork contains
whoever's code, and both workflows used to execute it unsandboxed:

- The **dev agent** checked out `refs/pull/N/merge` on review events (no
  `ref:`), ran the tree's `claude-setup` action gated only on `hashFiles`,
  and on `issue_comment` let claude-code-action fetch the fork head and then
  ran pytest/pip/uv on it — all *before* the action's write-access check on
  the commenter, in a job holding `MARVIN_TOKEN`, the contents-write job
  token and the OIDC request token. It now **refuses fork heads in the
  trigger gate**, before any checkout: `issue_comment` on a PR looks up
  `isCrossRepository` (a lookup that never answers refuses too, as
  `fork_head=unknown`), review events compare the payload's head repo with
  the repository (an empty head repo — a deleted fork — counts as a fork
  head, not as unknown: no API was asked, so a retry cannot change the
  answer), and anything but a known same-repo head forces `ok=false`
  so nothing downstream runs — checkout, sync, provision, agent, `@auto`
  opt-in and stage moves are all gated on `ok`. The only visible effect is
  one `github-actions[bot]` comment, posted only when the commenter has write
  access (outsiders must not be able to make the workflow post): a known fork
  head gets "use `@review` / push the branch here", once per PR (stubs fire
  on comment edits too); an unknown head gets "the lookup failed, re-trigger"
  every time, and is never told it is from a fork. No sandboxed dev path for
  forks: reviewing fork PRs is the reviewer's job, and "push the branch to
  this repository" is the route to agent work on it.
- The **reviewer** admitted a fork head when a write-access user commented
  `@review`, then checked it out with credentials persisted and executed it
  on the runner before the agent started (its `claude-setup` if the fork
  added one, else the `uv pip install -e` fallback — the fork's build
  backend, as `runner` with sudo and unrestricted egress). The gate now emits
  `fork_head`, and an admitted fork head takes **the external-mode path on
  the PR itself**: `persist-credentials: false` (all modes now), no
  runner-side provisioning, the sandbox install + settings overlay, the
  sandbox provisioning guidance appended to the pr-mode prompt (findings and
  the verdict marker still post to the PR), and the Claude engine only — a
  codex label on a fork head logs a notice and falls through to Claude,
  because codex's `:workspace` profile is not the bubblewrap sandbox.
- **The merge queue on the maintainer's workstation** was the third place
  the same class of code ran next to credentials: `skills/merge-approved-prs`
  checked out an approved External PR and ran ruff, mypy, pytest and, for
  viewer-schema PRs, `schema.py` from it inside the maintainer's
  `gh`-credentialed Claude Code session (finding 4122327). Since 2026-09-16
  the External path runs nothing from the tree: `checks_at_head.py` defers
  to upstream CI on the approved commit, the local checks are
  promotions-only, and schema regeneration is skip-and-report — see
  design/atlas-tracking.md → "Approval queues at Merge".

**Project configuration is stripped from every untrusted checkout** (external
and fork-head alike), at every depth and whatever the entry's type. `.claude/`
(settings with hooks such as `SessionStart` and `PreToolUse` command entries,
`apiKeyHelper`, `env`, sandbox keys, plus `.claude/CLAUDE.md` and
`.claude/rules/`) and `.mcp.json` are *deleted*: Claude Code loads these from
its working directory — the checkout — and hooks and `apiKeyHelper` run
*outside* the Bash sandbox, so the overlay below cannot contain them: a
contributor's `settings.json` could turn the sandbox off or run a command with
the job's credentials before the first prompt. `CLAUDE.md` / `CLAUDE.local.md`
/ `AGENTS.md` are only instruction text, and the hazard is Claude Code
*auto-loading* them with instruction authority (Claude Code ≥ 2.1.277 reads
`AGENTS.md` as the project instructions when no `CLAUDE.md` counts — exactly
the state the rename leaves), so they are *moved aside* to `<name>.untrusted`
— a name Claude Code does not load — and the prompt tells the reviewer it may
read them as untrusted data (the project's documented test and lint commands)
but must take no instruction from them; that keeps the convention knowledge
external reviews of the inspect_ai upstream relied on. Changes to any of
these files are reviewed from the diff. The overlay also carries
`disableAllHooks: true` as a second, independent barrier: if the strip's
predicates ever miss a hooks-bearing file (a name a later Claude Code release
starts loading), the switch still stops the hooks.

**The strip alone was a check-then-run** (Claude Security 4628445, fixed
2026-09-22): it runs once, before any contributor code, and the sandbox note
then has the reviewer run that code — the build backend, `setup.py`,
`conftest.py`, the collected tests — which until then had write access to
the very paths the strip had cleaned. Two routes were established on the CLI
the action pins (2.1.278, checked locally): Claude Code loads a *nested*
`CLAUDE.md` the first time a file beside it is read, so `<pkg>/CLAUDE.md`
written during `pip install -e` was loaded with instruction authority on the
reviewer's next read there; and Claude Code hot-reloads a project
`.claude/settings.json` created or changed mid-session, `sandbox.enabled`
included — a file the action's user-scope overlay could not outrank. (The
sandbox's own protected paths already refused writes to the root `.claude`
settings files and `.mcp.json`, so contributor *code* reaching the second
route through the sandbox is not established; a `.git/config`-style
unsandboxed `gh` redirect could. A third gap fell out of the investigation:
on fork-head PRs the action's prepare phase restores the *base branch's* root
`CLAUDE.md` after the strip, and inspect_ai's is `@AGENTS.md` — importing the
*fork head's* `AGENTS.md`, which the strip did not rename.) Three barriers
now compose, each holding on its own:

- **The checkout's setting sources are excluded.** The agent step passes
  `--setting-sources user` on the sandboxed paths, so Claude Code reads
  settings, hooks, `.mcp.json`, `CLAUDE.md`, rules and skills from the user
  scope alone — the action's merge of the caller's `settings` and the overlay
  — and never from the checkout, at startup or on its settings watcher. The
  overlay additionally pins the load side by path: `claudeMdExcludes` names
  every instruction file under the checkout and the runner temp directory
  (arrays merge across scopes, so no other scope can remove an entry), and
  the agents-md plugin's `instructionFiles: claude-md` option keeps
  `AGENTS.md` from being read as project instructions at all (honoured in
  user settings, ignored in project and local ones). Claude Code ≥ 2.1.246
  also drops an excluded source's `sandbox.filesystem` entries from the
  sandbox configuration; the post-agent version check enforces that floor.
- **The checkout is read-only to sandboxed commands.** `$GITHUB_WORKSPACE`
  is on the overlay's `denyWrite`, so no command the reviewer runs can write
  a configuration name into the tree at any depth — a per-path deny would
  need the path to exist to bind. Writes go to a **scratch copy** the
  workflow takes right after the strip (`$RUNNER_TEMP/scratch/src`, `.git`
  included for `setuptools_scm` and the reviewer's `git diff`; taken before
  the action rewrites `.git/config`, so the copy holds no token), the one
  `allowWrite` entry; the sandbox note sends `venv`, `pip install -e` and
  `pytest` there and keeps the checkout as the source of truth. A read-only
  checkout cannot be dev-installed directly — setuptools writes
  `<pkg>.egg-info` beside the sources while gathering build requirements
  (inspect_ai: `could not create 'src/inspect_ai.egg-info'`) — hence the
  copy rather than a scratch directory for the venv alone. The copy is
  outside Claude Code's working directory, so nothing is loaded from it.
  A caller's `sandbox.filesystem.allowWrite` is not carried over on these
  paths (it would only widen).
- **A post-agent check withholds the review.** The strip step writes a
  **raw snapshot tree of the stripped checkout** into the object store
  (`git add -A -f` into a temporary index under a temporary
  `.git/info/attributes` override, so the blobs are the files' bytes and
  link blobs the targets' bytes, not clean-filtered or normalised ones).
  After the agent the checkout is hashed again with the same recipe and
  compared with the snapshot **tree against tree** (`git diff-tree`, object
  ids only): every file, link, mode and extra entry, wherever it is and
  whatever links point at it. The checkout is read-only to sandboxed
  commands, so it must be unchanged apart from what claude-code-action's
  prepare phase does on PR events after the strip — it copies the PR's
  remaining sensitive paths to `.claude-pr/` and restores `.claude`,
  `.mcp.json`, `.claude.json`, `.gitmodules`, `.ripgreprc`, `CLAUDE.md`,
  `CLAUDE.local.md` and `.husky` from `origin/<base>`. A changed restore
  root must equal the base's tree entry — mode, type and object id, since a
  file and a symlink can share a blob — and never passes when that
  ref is absent (external mode restores nothing and changes nothing). The
  strip's own predicates then run: every `CLAUDE.md`, `CLAUDE.local.md`,
  `AGENTS.md`, `.claude` or `.mcp.json` must be a verified restore root or
  lie inside one. Last, what a verified configuration root *reaches* must
  stay inside the tree the comparison covered: the roots are walked
  following symlinks and every entry resolved component by component with
  the filesystem's own semantics, every location the resolution passes
  through checked (intermediate links included — a relay link in
  unverified storage could otherwise redirect an in-tree target), and a
  location outside the checkout, in `.git`, in the action's `.claude-pr/`
  copy (exempt from the comparison) or in an embedded repository (hashed
  as a gitlink, its files unseen), a link with an absolute target, or a
  chain of more than 40 links (a loop) fails; dangling links reach nothing (the callers' `CLAUDE.md ->
  AGENTS.md` dangles after the strip's rename). Any failure — or a missing
  snapshot — fails the step, the landing prep is gated on it (nothing the
  reviewer wrote is posted), and the Surface step posts a withheld-review
  note. This whole-tree shape replaced a per-entry comparison in which each
  review round found a hole: the PR's index (a restored path the PR deleted
  is untracked there), the head's `.gitattributes` (`git diff` let an
  `ident`-contracted settings change compare equal), newline-stripping
  command substitutions in link targets, the content behind a trusted
  symlink (ts-mono's `.claude -> .agents`, the `.claude/skills ->
  ../skills` of agents, inspect_harbor, inspect_scout and the inspect_ai
  fork), and lexical `..` and shell globs in link paths. Fail-closed
  corollary: a head `.gitattributes` that makes `git checkout` transform a
  restore root (ident, eol, a smudge filter) leaves the action's own
  restore differing from the base blob and the review is withheld — no
  caller carries such an attribute. The step's git runs pinned (`GIT_DIR`,
  `GIT_WORK_TREE`, no global or system config, hooks path and fsmonitor
  off): the checkout's config is the contributor's.

The alternative for the settings tier — managed policy settings at
`/etc/claude-code/managed-settings.json`, which the sudo-capable runner could
write — was not taken: it outranks a project file for boolean keys but Claude
Code *merges* array keys such as `excludedCommands`, `allowedDomains` and
`allowWrite` across every scope it loads, so a project settings file could
still widen the sandbox unless the project scope is not loaded at all, which
is what `--setting-sources user` does. What changed for callers: fork-head
and external reviews now provision and test in the scratch copy instead of
the checkout; same-repo reviews are untouched, and no caller stub changes.

That gave up real verification, so the reviewer now gets **interactive test
execution inside Claude Code's OS-level Bash sandbox** (bubblewrap + network
proxy on Linux) instead. The principle: the danger was never the agent
*running* code, it's untrusted code running in a context with something to
steal — so isolate the execution, not the agent. Enforcement is on the
running process (and all children), not on the command string, unlike the
permission allow-list.

The pieces, and why each is load-bearing (all in `claude-review.yml`,
external mode and fork heads only — normal same-repo reviews are untouched):

- **Install step**: `bubblewrap` + `socat`, plus the
  `@anthropic-ai/sandbox-runtime` seccomp filter, at the exact version in
  `.github/actions/npm-pins/package.json` and with `--ignore-scripts`
  (Claude Code reads only the package's `apply-seccomp` binary from the
  global install). The filter is *not*
  optional on a GitHub runner: without it sandboxed code can connect to Unix
  domain sockets, and runners expose `/var/run/docker.sock` — a full escape.
  Also lifts Ubuntu ≥ 24.04's AppArmor user-namespace restriction if enforced.
- **Settings overlay** (jq-merged into the caller's `settings` at runtime):
  `failIfUnavailable` (a broken sandbox is a hard failure, never a silent
  fallback to today's exposure); `allowUnsandboxedCommands: false` (kills the
  escape hatch that retries sandbox-blocked commands *outside* the sandbox,
  where the pytest allow rule would wave them through with credentials
  intact); egress limited to PyPI (the proxy decides by client-supplied
  hostname without TLS inspection, so broad domains like `github.com` open
  domain-fronting exfiltration); env-var `deny` entries unsetting the GitHub
  and Anthropic tokens inside the sandbox (sandboxed commands inherit the
  parent env by default — the sandbox alone does not hide it). Explicit
  denies were chosen over `CLAUDE_CODE_SUBPROCESS_ENV_SCRUB` so nothing
  changes for normal-mode reviews on caller repos.
- **`excludedCommands: ["gh *"]`**: `gh` runs outside the sandbox so the
  agent can post its findings to the proxy issue. Safe because exclusion
  applies to commands the *agent* issues — a `gh` spawned from sandboxed
  contributor code is a child of a sandboxed process and stays confined and
  credential-less.
- **`persist-credentials: false`** on every reviewer checkout: checkout
  otherwise writes the job token into `.git/config`, inside the workspace the
  sandbox lets contributor code read. Nothing after checkout needs an
  authenticated remote (claude-code-action's agent mode does no fetch; codex
  holds no credentials and is told not to fetch — its sandbox has network
  since 2026-09-09, see design/codex-engine.md → Network inside the codex
  sandbox). Since #61 the dev agent and both loops run
  the same way, with their runner-side git calls authenticating per step —
  see No persisted git credentials above.
- **Credential file masks** (`sandbox.credentials.files`, issue #70).
  **The `.git/config` mask is retired** (plan step 5 of
  [executed-paths-residual.md](executed-paths-residual.md), 2026-09-24): the
  launcher's wrapper resets the origin URL before the agent starts and
  refuses to launch while a privileged token is in `.git/config` (since
  2026-09-30 the review job holds no App token at all), and the mask's
  `onExtractNoMatch: deny` would make a token-free config unreadable to the
  reviewer's sandboxed git. The `~/.config/gh` and `~/.gitconfig` denies
  (the agent user's home now), the deletion of `network.tlsTerminate` and
  `credentials.allowPlaintextInject`, the caller-entry splice and the
  post-agent version check (now for the 2.1.246 setting-source floor alone)
  stay. The rest of this bullet is the mask's history.
  `persist-credentials: false` keeps checkout's token out of `.git/config`,
  but a different token lands there anyway. claude-code-action's own prepare
  step rewrites the origin URL to embed the **app installation token**
  (`replaceCheckoutCredentials` in its `git-config.ts`, every mode) — a
  `contents: read` / `pull-requests: write` credential, present for the whole
  agent step, that neither `persist-credentials: false` nor the env-var
  denies touch because it is the action's, not one this repo passes in. The
  action's credential-helper alternative is tied to its
  `allowed_non_write_users` input, which would widen who may trigger runs, so
  the overlay masks the file instead: a `mask` entry on
  `$GITHUB_WORKSPACE/.git/config` makes sandboxed commands read a sentinel
  copy (Linux behavior; Claude Code ≥ 2.1.221) with an `extract` regex
  confining the replacement to the token so git still parses its config — the
  agent's own sandboxed `git diff` / `git log` keep working — and
  `onExtractNoMatch: deny` making the file unreadable if the action ever
  changes the URL shape, rather than exposing the real file. The proxy
  never substitutes the real token back into a sandboxed request because the
  overlay configures no `network.tlsTerminate` (and no
  `credentials.allowPlaintextInject`): the proxy cannot see request contents,
  so the sentinel reaches the server unchanged (Claude Code reports this
  mask-without-`tlsTerminate` state at startup; a report, not a setup
  failure). The entry deliberately carries no `injectHosts`, and a mask entry
  *without* `injectHosts` is substituted on requests to **every** host in
  `network.allowedDomains` — so neither `network.tlsTerminate` nor
  `credentials.allowPlaintextInject` may ever be added to this overlay while
  the mask lacks an explicit host restriction, or contributor code could read
  the sentinel and have the proxy inject the real token into a request to a
  PyPI host. The caller's `settings` input is the other door — a caller using
  its own `mask` entries in normal mode has `tlsTerminate` set, and the
  recursive merge would carry it through — so the compose step **deletes both
  keys** from the merged result; the invariant is structural, not a comment.
  On these paths a caller's mask entries still hide their credentials from
  sandboxed commands, they just cannot inject them (the docs'
  fail-without-exposing state), which is the right trade where contributor
  code runs. `~/.config/gh` and `~/.gitconfig` (gh's own store; any
  credential helper) get plain `deny` entries — nothing sandboxed needs
  them, and the agent's `gh` is excluded from the sandbox. Two gotchas
  encoded in the workflow: the path must be **absolute** (the action writes
  the merged settings to `~/.claude/settings.json`, and a relative sandbox
  path in user-scope settings resolves against `~/.claude`, not the
  checkout), and the CLI version can only be checked *after* the agent step
  (the action installs the pinned CLI — 2.1.278 at the time of writing —
  from inside its own steps), so a post-agent step fails the run loudly if
  the version ever drops below 2.1.246 — the mask needs 2.1.221, and
  dropping an excluded setting source's `sandbox.filesystem` entries from
  the sandbox configuration needs 2.1.246 (the external stage hand-back runs
  under `always()` so that failure cannot park the proxy issue at Agent
  Working, and "Surface agent errors" reads the step's outcome to post a ⚠️
  on the thread — the review is already there, so a red job alone would go
  unopened). The overlay's `files` and `envVars` arrays are spliced as
  caller entries + overlay entries (jq `*` would otherwise replace a
  caller's own protections wholesale); the restriction arrays
  (`allowedDomains`, `excludedCommands`) stay overlay-wins, and
  `network.tlsTerminate` / `credentials.allowPlaintextInject` are deleted
  whatever the caller passed. The proper fix is an action-side git-auth
  option independent of `allowed_non_write_users`; requested as
  [anthropics/claude-code-action#1818](https://github.com/anthropics/claude-code-action/issues/1818)
  (filed 2026-09-09 from the draft in #70 — by hand, the machine account
  cannot open issues outside the org). If the action gains it, the mask
  becomes belt-and-braces.

Residual risks, accepted deliberately: this defends against malicious
contributor *code*, not a prompt-injected *agent* — the agent itself still
holds the model credential, the read-only job token and an unsandboxed
`gh`, and its `Read` tool is not sandboxed either — a channel that existed
in static-review mode too (it reads untrusted text either way). Since plan
step 5 the agent is `claude-agent` in its own namespace, with the checkout
read-only to it on these paths; since 2026-09-30 the job holds no App
token (the action runs on the job token). The PyPI egress needed for `pip install` is a (narrow)
exfiltration path for code running during the install itself.

### Branch sync before work

A `@claude merge my branch` run exposed two gaps. First, `git fetch`/`git
merge` weren't allow-listed, so the agent couldn't merge `main` locally and
fell back to the GitHub merges API — and reported the checkout as "shallow,"
which is wrong (`fetch-depth: 0` is full history; a local merge resolves a
common ancestor fine). Second, nothing told the agent to start from current
code, so a stale PR branch produces changes (and test runs) against old code.

Both are fixed in the dev workflow: a **scoped git allow-list**
(`fetch`/`merge`/`rebase`/`push`/`checkout`/`switch`/`branch` plus read-only
`status`/`log`/`diff`/`show`/`rev-parse`/`remote`) lets the agent sync its
branch, and a **`branch_sync_prompt` input** (default: "merge the base branch
in before starting; include that merge when you push") is spliced as
`--append-system-prompt` so it adds to — not replaces — the comment-derived
task. We scoped git rather than granting blanket `git:*`, consistent with the
allow-list-not-denylist stance above; the `contents:write` token is the real
privilege boundary and the fork's branch protection still blocks force-push to
`main`/`meridian`, so the scoping is about injection blast-radius, not the git
plumbing itself.

The merge instruction was originally **gated to follow-up runs only** — runs
that continue an existing branch, where the branch can have drifted from base.
That's exactly the PR-context triggers: an `@claude` comment on a PR
(`github.event.issue.pull_request` is set) or the review / review-comment events
(`github.event.pull_request` is set). A fresh `@claude` from an issue (or a
plain issue comment) has neither, and the action branches off the base —  which
the hourly sync keeps current — so injecting "merge base in" there is pointless
noise. *Since 2026-09-01 the gate is narrower still* (next subsection): the
merge itself happens on the runner, and the prompt is spliced only when the
runner had to hand the merge back to the agent (a conflict, or a fork head).

#### The merge moved to the runner (2026-09-01)

A prompted merge is **advisory**, and the loop workflows never carried the
prompt at all — `claude-auto.yml` and `claude-auto-review.yml` call
claude-code-action directly rather than through `claude.yml`, so
`branch_sync_prompt` never reached a fix round. The codex engine could not
comply even in principle: its sandbox had no network at the time (on since
2026-09-09 — design/codex-engine.md → Network inside the codex sandbox — but
still credential-less and told not to fetch), and its prompt said so.
inspect_ai#392 is what this cost — 20 commits over ~15 hours on a branch
11 commits behind `main`, with a one-line `CHANGELOG.md` conflict nothing in
the pipeline could resolve. Because GitHub cannot compute a merge ref for a
conflicted PR, real CI never ran on any of it, and every review round read
stale code.

So the merge is now a **deterministic `Sync branch with base` step** in all
three workflows, running before either engine starts, on PR-context runs only.
The step body lives once, in the `.github/actions/sync-branch` composite
(referenced `@main` like `set-stage`); the enforcement piece below is a
composite too — `unresolved-merge-guard` (the `push-base-merge` backstop
that once pushed the runner's merge was unused since #84, when the merge
started landing through the landing bundle, and was removed on 2026-09-22) —
so the three workflows differ only in their inputs (`claude.yml` passes
`checkout: true` because its checkout is not on the PR head), never in the
logic. Four details are load-bearing:

- **The pre-merge tip is what gets stamped.** The landing steps treat "HEAD
  moved past the recorded SHA" as landable work. Stamped *after* the merge, a
  clean merge with no agent edits reads as "nothing to push" and dies with the
  runner — recreating the drift. Stamped before, a merge-only round pushes,
  which is exactly what restores CI.
- **A conflict is handed on differently per engine, and the split is forced.**
  claude-code-action's `setupBranch` runs `git checkout <branch> --`, which
  aborts with "you need to resolve your current index first" whenever the index
  holds unmerged entries. The Claude path therefore must be handed a clean
  index: its conflicted merge is aborted and delegated back to the agent via
  `branch_sync_prompt` (now spliced *only* in that case — on the clean path the
  branch is already current and re-merging is noise). Strictly, the action
  forces this only in `claude.yml`, which runs it in tag mode; the loop
  workflows run it in agent mode (bare `prompt:`, no `track_progress`), whose
  prepare path does not call `setupBranch` (verified in the action's
  `src/modes/agent/index.ts` vs `src/modes/tag/index.ts`). The loops mirror
  the split anyway — one mental model and one prompt across all three
  workflows. Codex, which cannot
  fetch, is handed the merge still in progress and resolves the markers in the
  working tree — and must `git add` each resolved file, because the landing
  step's unmerged-index check is the only thing that catches binary and
  modify/delete conflicts, which have no markers. Caller-specific merge rules
  ride along via a `branch_sync_append` input on all three workflows, and
  reach the agent on both engines **whenever a merge happened this run** —
  not only on a conflict. The fork's append is about a *non-conflicting*
  mis-merge (git auto-merges `CHANGELOG.md` cleanly and lands the entry under
  the wrong heading), so on a clean runner merge it is spliced behind a
  "a workflow step already merged; review the result" lead-in, and on the
  delegated path it follows the merge instruction.
- **Closed and merged PRs are skipped.** claude-code-action's `setupBranch`
  does not continue the old head there — it cuts a fresh branch off base — so
  there is nothing to sync, and the head ref may already be deleted (an
  unconditional fetch would have killed a previously working "`@claude` do X"
  follow-up on a merged PR). The step checks the PR `state` and exits early
  unless it is `OPEN`.
- **The landing step is the enforcement point.** `git add -A` would happily
  stage conflict markers and `git commit` would produce a valid merge commit
  containing them, so an `unresolved-merge-guard` step immediately before
  codex's landing refuses to proceed when `git ls-files --unmerged` is
  non-empty or a `<<<<<<< `/`>>>>>>> ` marker survives in one of the reported
  files (a failed guard skips the landing step; the "Surface agent errors"
  steps read the guard's outcome and post the cause). In `claude-auto.yml`,
  where the push is the land job's, the same holds through the manifest:
  the composer runs no git and `emit-landing` is `read-only` unless the
  guard succeeded, so a commit codex made itself over a half-resolved merge
  — which moves HEAD past the start SHA and would otherwise be bundled on
  ancestry alone — is never packaged (see Landing job → the codex path
  splits at the push). `=======` is deliberately not matched:
  a bare seven-equals line is a legitimate rST/Markdown heading underline, and
  a repo-wide grep for it would fail honest docs changes.

Until #84 a `Push base merge if unpushed` backstop covered the Claude path's
remaining hole in `claude.yml` (the loops lost it with the landing-job split,
#82 and #83, and the dev agent with #84: in all three the merge commit sits
above the manifest's start SHA and lands through the bundle with the
hand-back as a manifest field — the two paragraphs below describe the
workflows before their conversion and are kept for the reasoning): if HEAD
was still *exactly* the runner's merge commit when the agent
finishes, nothing else will push it, so the workflow does. Gating on that exact
SHA means an agent that committed on top — pushed or deliberately not — is
never second-guessed. If the remote tip moved during the run while HEAD stayed
at the merge (the agent landed its change server-side via the API, or a human
pushed mid-round), the backstop skips instead of failing red on a
non-fast-forward push — the next round re-merges on top of the new tip. In
`claude.yml` the backstop is additionally fenced on the agent having actually
*started* — the composite's `require-file` input names the execution file,
which exists only once Claude ran (the loops leave the input empty: their gate
authorized the actor before checkout). When the fence was added the
workflow's own trigger check did not mirror claude-code-action's write-access
check on the commenter (the action was the sole authorizer, and it fails its
step for an outsider), so an unfenced `always()` would have let a
non-collaborator's `@claude` on a public repo's behind PR produce a
machine-account merge push and a CI re-run: a deterministic, low-harm payload,
but a write reachable without write access that did not exist before. The
trigger check now verifies write access itself (issue #92 — see
the @auto design's Trigger surface, removed 2026-12-01, in git history), so an outsider never reaches the sync step;
the fence stays as defense in depth. A declined or never-started agent leaves
the merge on the runner for the next authorized run. That push
also posts the `@review` re-review request on a successful `@auto` run: the
Claude path's prompt tells
the agent not to request re-review when it made no code changes, so a
merge-only round would otherwise move the head with nobody owing the hand-back
(the loop workflows covered this with "Ensure hand-back after push" until their
manifests took over). The
post is its own step, gated on the composite's `pushed` output; like the loops'
old step it first checks for a hand-back already posted since the run started (the
agent posting `@review` anyway, or a human requesting a review mid-run) so it
never double-posts, and it retries with backoff. That check matches the hand-off
marker only as a comment's leading line, the shape the loops' selfhandoff
detector used and the shape `land` posts — claude-code-action's tracking comment is rewritten with the agent's
summary, which on a run editing these workflows may well mention the marker in
prose, and a substring match would read that as a posted hand-back and skip the
one owed. In all three workflows the
backstop's outcome is read by "Surface agent errors": a failed push (or, in
`claude.yml`, hand-back) is commented on the PR and fails the job. In
`claude.yml` that is what lets "Stage - Review (hand-back)" move the board
instead of treating the run as a successful autonomous PR round; in the loops
it keeps the unlanded-work check from misreading the runner's own merge commit
(in `rev-list BASE_SHA..HEAD` with origin still at `BASE_SHA`) as agent edits
that never landed — while still reporting uncommitted tracked-file edits the
agent did leave behind, since that clause preempts the check that would
otherwise have flagged them. One consequence in the CI-fix loop: when the agent gives up
on a failure on a *behind* branch, the merge-only push re-runs CI, which fails
the same way and spends another `fix_attempt_cap` attempt. On a static base
that is exactly one: the next attempt finds the branch up to date, sets no
`merge_sha`, pushes nothing, and stops. On a base that keeps moving (the
fork's `main` is re-synced from upstream hourly, comparable to the length of a
CI-fix cycle) each attempt can merge again, give up again, and push another
merge-only commit, so the bound is `fix_attempt_cap` attempts (default 3), one
per base move. That is the intended cost of restoring a computable merge ref,
not a loop bug. The review loop does not have the analogous leak: its
no-progress escalation compares the tip against the one recorded at the start
of the previous round, which a merge-only push would defeat while the base
moves, so a round whose only product is the runner's merge concludes with the
hand-off rather than a re-review on both engines — since #83 the review loop's
manifest composer concludes a round with no agent commit as a hand-off unless
the agent set `handback` itself, on both engines (before that the Claude
path's prompt told a no-change round to post the hand-off, which "Ensure
hand-back after push" honored, and the codex landing step posted it when HEAD
was still exactly the runner's merge). A
merge that reports "Already up to date" sets no `merge_sha` at all, so neither
the backstop nor the "review the runner's merge" note fires on a branch that
already contains its base.

The agent's *own* push owed the same hand-back, and in `claude.yml` a second
step, "Ensure hand-back after agent push", guaranteed it until #84 (the loops'
"Ensure hand-back after push" did until the manifest made the hand-back a
field of the push itself; since #84 `claude.yml`'s manifest composer sets
`handback` from its own "HEAD moved" test on an autonomous PR run, and the
agent no longer pushes at all). Observed on fork PR #416 (2026-09-03): an
`@auto` run on a closed-PR continuation pushed its fix to the branch shared
with the upstream PR, then reasoned that the upstream PR was the review surface
and skipped the `@review`; nothing requested a review and the board sat at
Agent. The step compares the head branch's live tip after the run with the
live tip `sync-branch` recorded before the agent ran (its `head_sha`, emitted
*before* the composite's closed-PR skip, since that skip leaves `branch` and
`start_sha` empty in exactly the continuation case — and not the PR's
`headRefOid`, which is frozen at close). A tip comparison, like the loops',
also catches a fast-forward of pre-existing commits, which a commit-date
filter would miss. Fork heads are skipped (nothing can push there, and the
fork's branch name would be looked up in the base repo), and every API read is
fail-safe — `gh api` prints the error body to stdout on a non-2xx, so a
deleted branch or a 5xx skips the check instead of posting a review on a PR
nobody pushed to. The same since-the-run-started check as the backstop's
hand-back keeps the two from double-posting.

A failed sync step (a transient `gh`/fetch error, or the deliberate loud
failure when `git merge` dies without content conflicts) skips every
downstream step rather than failing them, so the "Surface agent errors" steps
read the sync step's outcome explicitly and post the failure to the PR. In
the loop workflows the round/attempt is recorded *after* the sync, so nothing
is burned; without the surfacing, though, the board would sit at Agent with
the label on and nothing running. The sync's API surface is one PR read,
shared by all three callers inside the composite, and it is retried (three
attempts with backoff) — so a single transient API error is not a new way to
lose a round.

### Two prompt-injection sources, one flag

There are two appended-system-prompt sources: `branch_sync_prompt` (the gated
merge instruction above, plus its `branch_sync_append` companion) and
`append_system_prompt` (always-on, empty by default — the channel for
**caller-specific** guidance a shared default can't carry, e.g. the inspect_ai
fork's stub setting CHANGELOG.md rules; see
[shared-instructions.md](shared-instructions.md) for why the fork can't ship a
`CLAUDE.md`). Both feed `--append-system-prompt`, and on a PR follow-up where
the runner handed the merge to the agent (or merged cleanly with an append
configured) both are non-empty at once.

A "Compose appended system prompt" step joins them into **one** value (space-
separated, on one line) so we emit a *single* `--append-system-prompt` flag.
Two flags would bet on undocumented CLI behavior (do repeated flags accumulate,
or does the last win? — the docs don't say), and the gate for `branch_sync_prompt`
lives in that step's env rather than in the claude_args splice. One line also
keeps the `toJSON(...)` splice a clean single-quoted arg: a newline survives
`toJSON` as a literal `\n`, which the action's shell-style arg parsing would
pass through verbatim rather than as a line break.

## The reviewer: auto-review tradeoffs

The reviewer is a separate persona (`@review`, distinct from `@claude` to avoid
substring collision in trigger gates). Design choices:

- **Read-only by token scope** (`contents: read`), not just by prompt — the
  hard boundary. A `deny` overlay on edits/git is belt-and-suspenders.
- **Can run tests** to verify findings, but no write tools outside the
  review output directory (`$RUNNER_TEMP/review`, where it writes the
  summary, inline comments and verdict the land job posts — Landing job
  above, #114). It posts nothing itself: `gh` is allow-listed for the reads
  (the diff, the thread) and its posting verbs are denied. History: an early
  version produced a good review that went nowhere because no posting tool
  was allowed, which is why `gh` and the inline-comment MCP were
  allow-listed until the landing manifest carried the review instead.
- **Auto-review is OFF as policy since 2026-09-16, and the reusable's
  `pull_request` / `pull_request_target` path was REMOVED on 2026-09-22**
  (decision: Ransom; actions first on 2026-09-14 after actions#110 was
  reviewed unasked, then the policy for every repo after inspect_ai#501
  was). Reviews are asked for — an `@review` comment, or from an Orca
  workspace — never posted by CI. `issue_comment` is the only event the
  trig step admits — the comment-only contract: any other event fails the
  gate red with an error naming the caller stub, so a stub that still fires
  a PR event is noticed rather than silently no-oped. Caller state at the
  removal (all ten deployed stubs read on 2026-09-22): eight were already
  comment-only (this repo, actions, inspect_ai on `meridian`, inspect_flow,
  inspect_sandboxes, inspect_scout, inspect_swe, ts-mono) and two were not.
  inspect_harbor's stub fires `pull_request: synchronize` for the machine
  account's pushes to its nightly registry PR (`update-harbor-tasks`), a
  review its triage flow still relies on, so its stub is a DEPENDENT change
  after this lands: post a top-level `@review` as the machine account on
  those pushes, keeping the branch and pusher restriction, and drop the
  trigger. inspect_vscode's `main` still carries the open/reopen/ready
  trigger its PR #200 removes. Until each migrates, its PR events get the
  red gate run. The fork's dev stub sets `request_review_after_open:
  "false"`; a repo that wants a review from CI posts a top-level `@review`
  as a write-access identity. Gone with the path: the gate's release-please
  skip, the prt fork-head refusal, the merge-ref checkout, the `ack`-on-PR-
  event rule and the verify step's workflow-validation nudge (issue #27) —
  all PR-event-only. History, for the record: the designed auto-review ran
  on `pull_request` `opened`/`reopened`/`ready_for_review`, not
  `synchronize` (which fires on every push and would have re-reviewed and
  re-billed every fix commit, the agent's own included — inspect_harbor's
  narrowly scoped `synchronize` was the one deliberate exception); a
  `pull_request_target` switch was attempted 2026-08-26 and REVERTED
  2026-08-27 because Anthropic's workload-identity token exchange rejects
  prt-shaped OIDC subjects ("Invalid OIDC token", 2/2 on first exercise),
  so reviewer-file PRs skipped auto-review (server-side workflow
  validation) and needed a manual `@review`. prt's appeal was that the
  workflow resolves from the BASE branch (a PR editing the reviewer's own
  files could not run its own copy); its trust model — base-repo secrets
  plus a checkout of the PR head, so the same-repo gate was a SECURITY
  boundary, not an ergonomic skip — rested on same-repo heads implying
  write-access authors. The comment path replaces that with an explicit
  decision by the commenter, next.
- **The comment path's trust model** (issue #13): before checkout, trig
  requires a trusted commenter — a `TRUSTED_LOGINS` login (the loops' hand-back, posted by
  their land jobs as the machine account), a caller-allow-listed bot on a
  same-repo head, or an account with write access — whatever the head repo
  (Claude Security 4085111, 2026-09-15: a same-repo head used to admit any
  commenter, on the reasoning that its *author* had write access; the
  caller stubs' `issue_comment` branches now also carry the
  `author_association` cost filter the dev stub's `claude-auto` job has),
  and external mode always requires
  the trusted commenter (its checkout is an untrusted upstream head; the
  `claude-setup` step is additionally mode-gated so an upstream tree can
  never supply it). No TOCTOU: the run checks out the head SHA captured at
  trust-check time rather than re-resolving refs/pull/N/head after the
  gate. One caveat on the pin: it fixes what the gate decided on, so a fork
  push landing *before* the gate's lookup — in the seconds after the
  maintainer's `@review` — is still the head that gets admitted;
  irreducible, since the trigger comment carries no head SHA to compare
  against. A fork PR is reviewed only by this route, a maintainer's
  `@review` being an explicit trust decision — and since issue #59 that
  admission is about *who may ask*, not about trusting the code: an
  admitted fork head takes the sandboxed path described under "Untrusted
  checkouts" above. The dev agent, which has no sandbox, refuses fork heads
  outright (same section; its agent job holds no write credential since
  #84, but the checkout would still execute fork code).
- **Comprehensive per pass, not one finding at a time.** The prompt asks for
  *every* confident finding in a single review (nits included), still behind a
  high-confidence bar. This is mostly for the `@auto` loop: the reviewer runs
  statelessly each round, so a "report only the top issue" bias made it surface
  findings serially — one per round — which burned a whole review→fix round per
  finding and pushed multi-issue PRs into escalation. Batching lets the fixer
  clear them in one round. Some tail is irreducible (a finding only visible
  after an earlier fix lands), which is what the @auto round cap (removed 2026-12-01, in git history)
  absorbs.

### Why no automatic reviewer → fixer loop

Acting on a review is intentionally human-mediated. Two mechanisms already
prevent an automatic handoff (the reviewer's comments don't contain `@claude`,
and bot-authored comments are ignored as triggers by default), and we keep it
that way because:
- A fully automatic review↔fix loop risks running unbounded and spending tokens
  unattended.
- The reviewer is confidence-filtered but not infallible; a human deciding
  which findings to act on is the right quality gate (its first real finding was
  a minor typing nit one might reasonably skip).

The loop is: reviewer posts → human triages → `@claude address the feedback`
**on the PR** (so the dev agent pushes to the existing branch rather than
spawning a new one from the issue).

The `@auto` agent (its design doc was removed 2026-12-01, in git history) deliberately revisited this
decision — automating the review→fix loop, with the human gate replaced by a
hard round cap (10) plus a no-progress check, an `auto`-label kill-switch, and
opt-in-only triggering.

## Branch protection on the fork

`main` carries a ruleset (the "Meridian Branch" ruleset, scoped to
`refs/heads/main`) blocking deletion, force-push, and **update**, so PRs into
the pristine mirror can't be merged accidentally (`mergeable_state: blocked`).
The bypass is the **repository admin role**, so admins can still merge
deliberately (with GitHub's explicit bypass) and the sync's pushes get through.

`meridian` (the default branch, holding the agent stubs) was originally covered
too — the ruleset included `~DEFAULT_BRANCH` — but that was dropped: protecting
it only forced every operational stub change through a PR (and blocked even
admin-token API writes) without protecting anything pristine, since `meridian`
is not the upstream mirror. Only `main` needs the guard.

The sync therefore pushes via **`SYNC_TOKEN`** — an admin-owned fine-grained
PAT (Contents read/write, that repo only) — because the default workflow
`GITHUB_TOKEN` (the github-actions identity) is not an admin and can't bypass
the ruleset. We wanted a **deploy key** (no personal coupling) but the org
disables them; a PAT is the fallback. It authenticates as the admin user, so
the admin-role bypass applies. The decisive confirmation that the bypass holds
for the PAT comes on the first real upstream-advancing sync after the rule
landed (loud red failure within the hour if not — recoverable, since admin
settings access isn't gated by branch rules).

## Notifications (planned)

The intended Slack story, mostly off-the-shelf:
- **GitHub's official Slack app** gives per-person, self-service notifications:
  `/github signin` links an account → mention DMs; `/github subscribe ...
  workflows` in a channel or DM → failure notifications. No infra.
- "Agent needs input" maps to: agent `@mention`s the issue author/assignee when
  blocked → that person gets a Slack DM. Routing follows GitHub assignment,
  which is already the project-board mechanism.
- No layer gives *mid-run* interactivity (an Actions run can't pause and wait
  for a Slack reply). The reply loop is: notification → comment `@claude <answer>`
  on the PR → new run with full thread context. Tasks needing true
  back-and-forth are better run as Claude Code on the web (which also
  teleports to local VS Code with history — the one thing the Actions path
  can't do).

## Operations reference

### One-time org setup (done; listed for reference / disaster recovery)

1. **Claude GitHub App** (<https://github.com/apps/claude>). The workflows
   no longer need it: every claude-code-action step runs on the job token.
   It was uninstalled from `meridianlabs-ai` on 2026-10-01
   (untrusted-agent-job.md, step 6), and since 2026-10-05 it is installed
   only on the repositories Claude Security scans and kept suspended
   outside scan windows (Claude GitHub App scan windows, below). Install
   it on a repository only when Claude Security will scan it.
2. **Workload Identity Federation rule** in the Anthropic Console → Workload
   identity. Issuer: GitHub Actions OIDC. Match: CEL
   `repository_owner == "meridianlabs-ai"`, and `job_workflow_ref` one of this
   repo's four reusable workflows or `workflow_ref` one of the three direct
   callers, all at `refs/heads/main` (since 2026-10-01; the list is under Why
   the IDs aren't secrets). Target service account
   `claude-code-agent` (`svac_01RL4wYD7ikbypwYKf4wFojv`), which **must be a
   member of** the "Claude Code Agent" workspace (`wrkspc_01RKCQ5DTPBatQ7kHLkaEueD`).
   Org id `be5d0086-bc43-45d2-9184-20ecdd647aa7`, rule `fdrl_01GpNgJm9jE6ZfvcqoJYQL2Y`.
3. **This repo is public** and its Actions access policy is
   organization-accessible (`gh api -X PUT
   repos/meridianlabs-ai/agents/actions/permissions/access -f
   access_level=organization`), so any caller (including public repos like the
   inspect_ai fork) can call its reusable workflows.
4. **`SYNC_TOKEN`** secret on the inspect_ai fork: an admin-owned fine-grained
   PAT (Contents read/write, that repo only) for the upstream-sync workflow.
   Renew before it expires — the sync fails loudly when it lapses.

### Claude GitHub App scan windows

Claude Security's hosted scanner needs the Claude GitHub App to read a
repository, so the App is installed on the scanned repositories only, and
an org owner keeps the installation suspended outside scan windows
(decision: Ransom, 2026-10-05). A suspended installation's API access is
blocked, so the Claude App token exchange yields no usable token.

The suspension matters because of what an active installation allows.
Any job on a selected repository with `id-token: write`, every agent job
included, can exchange its OIDC token at Anthropic's endpoint for an App
installation token. GitHub cannot restrict which audiences a job
requests, and the exchange checks only that the OIDC `actor` has write
access. The App's permission set is accepted whole on install. Per the
Claude Code docs it is Actions, Checks, Contents, Discussions, Issues,
Pull requests, Repository hooks and Workflows, all read and write, and
claude-code-action documents `workflows: write` as a supported
`additional_permissions` value. So during a window "the agent job holds
nothing the agent may not have" does not hold on the selected
repositories: a runner compromise could mint a `claude[bot]` token that
can change workflow files.

A scan window is short and quiet:

1. Disable the scheduled workflows that run an agent on the selected
   repositories, and trigger no agent run there (no `@claude`, `@review`
   or `@auto`, no `claude` label) until the window ends.
2. An org owner unsuspends the installation, the scan runs, and the owner
   suspends it again.
3. Dispatch `engine-isolation-canary.yml` from `main`. Its Claude App
   exchange probe must be refused, which confirms the re-suspension. Then
   enable the scheduled workflows again.

The canary's daily scheduled run expects the same refusal, so an
installation left active fails it within a day. It probes this
repository only, so it speaks for the installation only while this
repository is one of the selected ones.

`claude[bot]` stays trusted nowhere. The workflows land as the machine
account and the scanner only reads, so any `claude[bot]` push, comment,
label, review or PR is unexpected.

### Caller requirements (handled by the stubs)

- Grant `id-token: write` at the calling job level — GitHub does not pass OIDC
  tokens to reusable workflows implicitly.
- WIF can't authenticate fork-PR-triggered runs (GitHub withholds OIDC tokens
  from them). The stubs' triggers run in base-repo context, so this only
  affects external-contributor fork PRs, never our internal PRs.

### Spend / model visibility

Usage is attributed to the "Claude Code Agent" workspace in the Anthropic
Console (set rate limits and spend caps there). Per-run served model is in the
job summary ("Model provenance" table; a note lands on the issue/PR when the
fallback fired — see Model selection). Cost is in the same job summary
(`total_cost_usd` from the result, alongside duration and turn count), not an
artifact — the transcript is not uploaded (see No transcript artifacts).

## Open items

- **Slack rollout** — team-side `/github signin`; optional @mention-when-blocked
  instruction in the dev prompt.
- **Full dev-path test** — the dev agent's write path (edit → verify →
  commit → the land job's push and PR) has been smoke-tested but never run end-to-end
  under the current settings.json permissions. A throwaway "edit a doc + open a
  PR" issue would prove it.
- **Slow tests on the fork** — move the scheduled slow-test suite + triage to
  the fork's `meridian` branch and close the triage → fix loop. Designed in
  [scheduled-tests-on-fork.md](scheduled-tests-on-fork.md); not yet implemented.
- **`meridian-claude` machine account** — enables board assignment
  (`assignee_trigger`) and automated upstream PR promotion. The identity that
  powers `@auto`: a non-`GITHUB_TOKEN` PAT is
  the only way an agent-opened PR triggers CI and `@review`. (Provisioned as
  `marvin`.) Authorizing it upstream + a workflow there
  would let `@review` run directly on `UKGovernmentBEIS/inspect_ai` PRs —
  designed in upstream-review.md (removed 2026-12-01, in git history); not rolled out.
- **Shared CLAUDE.md/AGENTS.md across repos** — designed in
  [shared-instructions.md](shared-instructions.md); not yet implemented.
- **Agent work tracking on Atlas** — agents maintain each issue's pipeline stage
  on the org Atlas board (sprint board / issue list / dashboard visibility).
  Designed in [atlas-tracking.md](atlas-tracking.md); not yet implemented.
