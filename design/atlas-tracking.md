# Agent work tracking on Atlas (design)

> **Status, 2026-12-01:** the reusable agent workflows (`claude.yml`,
> `claude-review.yml`, `claude-auto.yml`, `claude-auto-review.yml`), their
> caller stubs, the hourly Atlas sync and the local skills under `skills/`
> (`/import`, `/promote`, `/checkout`, `/post-upstream-review`,
> `/merge-approved-prs`, `/resolve-board` and its chip sweep) were removed
> (decision: Ransom, 2026-12-01). Board stages no longer move
> automatically. This document is history.

This document designs how agent-driven work becomes **visible** — on a board, an
issue list, and a dashboard — by maintaining each issue's pipeline stage on the
org's **Atlas** GitHub Project as work progresses. It builds on the existing
agents (`claude.yml`, `claude-review.yml`, `claude-auto.yml`); most stage
transitions hang off the same lifecycle events that drove `@auto`.

Status: **designed, not built.** Recorded so implementation doesn't relitigate
the model.

## Goal

Today an issue's agent state is only legible by reading its comments and hunting
for the PR. We want, at a glance across every Meridian repo:

- a **board** — columns = pipeline stage (one pile of issues, no iterations);
- an **issue list** view — the stage readable in each repo's native issue list;
- a **dashboard** — counts / flow over time.

All three come from one signal if we put it in the right place.

## Substrate: Atlas already fits

Atlas is an **org-level GitHub Projects v2 board** (`meridianlabs-ai` project #1,
`PVT_kwDOC7YMCM4BU68p`) that already spans every repo agents touch (ts-mono,
inspect_ai, inspect_flow, the fork, agents, …) and already carries the fields we
need: a single-select **Status**, **Labels**, **Linked pull requests**,
**Priority/Size**, and **Parent/Sub-issue**. So this is a *layer on Atlas*, not
new infrastructure.

## The stage model

Six states in a mostly-linear pipeline. (We deliberately fold the finer pipeline
— separate design vs. implement phases, and separate design-review vs.
implementation-review gates — into one "Agent" and one "Review";
see [Deferred](#deferred).)

```
Todo ─▶ Agent ─▶ Review ─▶ Sign-off ─▶ Merge ─▶ Done
              ▲                │
              └─── re-engage ──┘   (@claude / @auto again)
```

| Stage | Meaning | Ball is in… |
|---|---|---|
| **Todo** | On the board, no agent has picked it up (the existing `Status: Todo`) | — |
| **Agent** | An agent is designing/implementing — including opening the PR and running the automated `@review` loop to get it green | agent |
| **Review** | The agent has handed back and *you* (the driver) review: re-engage the agent, or send it onward. Always the post-agent gate | driver |
| **Sign-off** | You've sent it to an **independent second reviewer**; awaiting their approval. On the fork: promoted upstream, awaiting upstream | second reviewer |
| **Merge** | Approved; waiting for the merge action. `hold:release` (below) marks a deliberate hold vs. just-not-merged-yet | whoever merges |
| **Done** | Issue closed / PR merged | — |
| **Contributor** | *Off the main pipeline* — an upstream PR you're reviewing, waiting on the (external) contributor. See [External review tracking](#external-review-tracking). | contributor |

Two things that were easy to get wrong:

- **There is no `Agent → Sign-off`.** Every `@auto` exit — *converged*
  (CI green, bot-review clean) *or* *escalated* (couldn't converge) — hands back
  to **Review**. From there *you* decide: re-engage the agent (back to
  Agent) or send it to a reviewer (Sign-off). The automated `@review`
  loop is part of **Agent**, not a stage — it's the agent iterating on
  its own PR.
- **`Sign-off` and `Merge` are separated by the approval.** `Sign-off` =
  *awaiting* the reviewer; `Merge` = *got* the approval, awaiting the
  merge. This split is what lets you distinguish "held for a stable release
  point" from "just haven't merged yet" — see [Flags](#orthogonal-flags-human-set).

## Data model: track the issue, link the PR

- **The issue is the unit of work** and the thing on the board. It carries the
  stage through its whole life.
- **The PR is not a separate board item.** Two rows would drift. Link it to the
  issue with a fully-qualified `Fixes owner/repo#N` (the fork already mandates
  this; make it universal). That populates Atlas's **Linked pull requests**
  field, and — because it's a *same-repo* reference — merging the PR auto-closes
  the issue, giving `Merge → Done` for free. (Genuinely cross-repo
  issue↔PR pairs don't auto-close; those are rare and fall to the fork-style
  sync or a manual close.)
- **Closing keywords are only processed on PRs that target the DEFAULT
  branch.** Verified on the fork: agent PRs carry a correct fully-qualified
  `Fixes meridianlabs-ai/inspect_ai#N`, but they base on pristine `main` while
  the default branch is `meridian` — so the ref is **inert**: no linked-PR chip,
  no auto-close, ever. (Identical convention on inspect_flow, whose default IS
  `main`, links automatically.) Fork-internal issue↔PR chips therefore need the
  same UI route as external PRs — `link-upstream-chips --pair` covers it.
- **In practice, agent PRs are usually NOT linked** (learned reconciling by
  hand — do not assume the link exists). claude-code-action's "Claude finished"
  comment opens a *draft* PR (or offers a "Create PR" link) with a generic body
  and **no `Fixes` ref**, so most agent PRs have no native issue link and won't
  auto-`Done` on merge. Two consequences for the build:
  - **Enforce the closing ref at PR-open** — the dev agent (or the PR-event
    hook) must add `Fixes owner/repo#N`, or `merge → Done` silently never fires.
    There is **no public API for a non-closing link** (the UI's Development-panel
    link uses a private mutation; verified by schema introspection). The only
    scriptable link is the closing keyword — which also auto-closes, so it's
    correct only for a PR that actually *resolves* the issue, not a design-only
    PR.
  - **The reliable join key is the branch name** `claude/issue-<N>-<timestamp>`,
    which embeds the issue number — use it to associate a PR with its issue when
    no `Fixes` link exists (the same key the fork upstream sync already relies on).
- **Board membership needs no new mechanism.** The team already files most work
  items on Atlas directly, and `set-stage` adds any agent-touched issue itself
  (its `addProjectV2ItemById` step is idempotent). So an issue is on the board
  either because it was filed there or the moment an agent first engages it — no
  dependency on anyone remembering to add it. (A Projects *auto-add workflow* is
  optional; see Prerequisites.)

## Two surfaces for the stage

Put the stage in **two places** that stay in sync, because no single GitHub
surface gives all three views:

1. A dedicated single-select project field **`Stage`** (do **not** overload
   `Status` — it's the org-wide `Todo/In progress/Done` used by lots of
   non-agent work; reshaping it would disrupt everyone). `Status` stays the
   coarse rollup; `Stage` is the agent pipeline. A saved **board view grouped by
   `Stage`** gives the columns-by-stage board over the whole issue pile; Insights
   over `Stage` is the dashboard.
2. A **`stage:*` label** on the issue, because project fields don't render in a
   repo's native issue list but labels do — and agents already manage labels
   fluently. The label is the issue-list view and the agent's cheap write
   surface.

Concrete mapping:

| Stage | `Status` (existing) | `Stage` field (new) | Label |
|---|---|---|---|
| Todo | Todo | *(empty)* | *(none)* |
| Agent | In progress | Agent | `stage:agent` |
| Review | In progress | Review | `stage:review` |
| Sign-off | In progress | Sign-off | `stage:sign-off` |
| Merge | In progress | Merge | `stage:merge` |
| Done | Done | *(empty)* | *(none)* |

Todo = open + no `stage:*` label; Done = closed. Only the four active middle
stages carry a label. Human-only items that never involve an agent simply never
get a `Stage`/label and keep using `Status` as before — this overlay is opt-in
by virtue of an agent (or the local promote skill) touching the issue.

## Orthogonal flags (human-set)

Two situations aren't pipeline *positions* — they're pauses/holds that can
overlay whatever stage the work is in. Model them as **labels with a distinct
prefix** (`blocked:` / `hold:`) so they read as modifiers, not stages. Both are
set by a human, not the agent:

- **`blocked:input`** — waiting on another human's input before proceeding
  (common right after Review). Overlays the current stage. The agent
  **respects** it: `@claude`/`@auto` no-op while it's present, so pinging the
  agent doesn't resume work until you clear it.
- **`hold:release`** — overlays `Merge`: approved, but deliberately held
  for a stable release point. Its presence is the differentiator:

  | Situation | How it looks |
  |---|---|
  | Just haven't merged yet | `Merge`, no hold label |
  | Deliberately waiting for a stable point | `Merge` + `hold:release` |

## Who moves the card, and when

| Transition | Trigger | Driven by |
|---|---|---|
| Todo → Agent | kickoff run starts | the `gate` job (`claude.yml`/`@auto`) |
| Agent → Review | the loop ends: `@auto` converges or escalates, a fix round's hand-off lands, or a one-shot dev run ends (a re-review request is mid-flight and moves nothing) | `claude-auto-review.yml`: the `gate` job (converged / escalated), the `land` job (the manifest's `stage`); `claude.yml`: the `land` job (the manifest's `stage`) |
| Review → Agent | you re-engage (`@claude`/`@auto`) | agent post-step, next run |
| Review → Sign-off | you request a second reviewer on the PR | **PR-event hook** (`review_requested`) |
| Sign-off → Merge | that reviewer approves | **PR-event hook** (`pull_request_review` approved) |
| Merge → Done | PR merged → issue auto-closes | native Projects automation |

- **Native Projects automations** handle the endpoints: item added → `Status:
  Todo`; issue closed / linked PR merged → `Status: Done` + clear `Stage`.
- **Agent post-steps** call `set-stage` at the `@auto` lifecycle events that
  already exist (kickoff, hand-back).
- **The PR-event hook is new.** `review_requested` and `approved` are events on
  the *PR*, but the board item is the *issue* — so a small workflow resolves the
  PR's linked issue and calls `set-stage`. Merge → Done needs no hook (native via
  issue-close).

## The fork: promotion and the terminal sync

The fork is the exception, because its PRs are never merged locally — a human
promotes work by opening an **upstream** PR (`UKGovernmentBEIS/inspect_ai`), and
`Done` comes from upstream merging.

- **`Review → Sign-off` = the promotion, driven from the local session.**
  You do fork review-and-promote from your local Claude Code session, so that
  session updates Atlas directly: a **skill/instructions** has the local agent,
  when it opens the upstream PR, (a) set the issue to `Sign-off`, (b) put the
  fully-qualified **`Fixes meridianlabs-ai/inspect_ai#N`** in the upstream PR
  body, (c) **post the upstream PR URL as a comment on the fork issue**, and
  (d) **write the URL into the item's `Upstream PR` field** (the machine join
  key — see [External review tracking](#external-review-tracking)). No
  GitHub `@promote` workflow is needed (see [Deferred](#deferred)). This is why
  the owned-repo `review_requested` hook doesn't apply on the fork — there's no
  fork PR reviewer request; the promotion is the signal, and it's set locally.
  - **Why (b) matters — a closing keyword links cross-org.** `Fixes owner/repo#N`
    in the PR body populates the fork issue's native **"Linked pull requests"**
    sidebar/field even across orgs (it just doesn't auto-*close* cross-org). That
    is exactly why #36/#109 show their upstream PR in the sidebar and #70 — whose
    upstream PR used a plain mention, not `Fixes` — does not. So the fork
    convention's fully-qualified `Fixes` does double duty: the sidebar link **and**
    discoverability via `closedByPullRequestsReferences` (how the Atlas sync
    finds it). (c) the comment is a secondary human-visible pointer.
  - **This only works when we author the PR.** For our promotions we control the
    upstream PR body, so `Fixes` is ours to add. For **external contributors'**
    PRs (the [External review tracking](#external-review-tracking) case) we don't
    author the PR and shouldn't edit its description — and the *manual* "Link a
    pull request" (Development panel) has **no public API** (only a private UI
    mutation). So those must be linked by hand in the UI.
- **The upstream tail needs a poll, not events.** Upstream isn't our repo, so we
  can't hook its reviews/merge (and can't push workflows into it — even the
  narrower authorize-marvin-upstream idea in
  upstream-review.md, removed 2026-12-01, in git history, was never built). Instead a scheduled job
  in the fork (reuse the existing **Sync upstream** cadence) reads upstream's
  *public* PR state — matching on the shared head branch `meridianlabs-ai:<branch>`
  as the join key — and advances the fork issue's stage from the upstream PR's
  **`reviewDecision` + merge state**: open & unapproved → `Sign-off`,
  **`APPROVED` → `Merge`**, merged → `Done`. An upstream merge does
  **not** auto-close the fork issue (cross-org, no `Fixes` link), so the sync
  sets `Done` / closes it explicitly. This is a backstop and can come after the
  initial rollout.
  - **The sync reads state; it does not create the issue↔PR link.** There is no
    API to link a PR to an issue — the *only* programmatic mechanism is a closing
    keyword in the PR body (verified: no linking mutation exists;
    `create/updatePullRequest` have no closing-issue field). For our promotions
    that's fine — *we* author the upstream PR and the fork convention's `Fixes
    meridianlabs-ai/inspect_ai#N` populates the Linked-PR sidebar at promotion
    time (so the sync inherits a linked PR, e.g. #36/#109). It follows that the
    sync **cannot** link an [external-review](#external-review-tracking) PR — we
    don't author those and won't edit them — so those remain manual-UI links.
  - **Don't auto-discover the upstream PR via the issue's closing-PR
    references** (learned the hard way). Once promoted, the fork PR is typically
    *closed* (superseded), and the upstream PR usually references the fork issue
    *non-closingly* — so it never appears in `closedByPullRequestsReferences`
    (which surfaces the stale closed fork PR instead). Match on the **recorded
    upstream URL** (from the promote step) or the **head branch**, and read the
    live upstream PR — don't trust the issue's link graph here.

The fork therefore runs the **full** `Sign-off → Merge → Done` tail —
driven by the upstream PR's review state, not merge alone (so the poll must read
`reviewDecision`, not just open/merged). Only `hold:release` stays an owned-repo
concept — we don't control upstream's merge timing.

## External review tracking

> **Retired 2026-09-11 (decision: Ransom): discovery and auto-`@review`.**
> The hourly sync no longer seeds proxy issues for external contributors'
> upstream PRs, and no longer posts `@review` — neither on a new proxy nor
> on the Contributor → Review flip. Automated external reviews moved to a
> local Orca workflow: `orca-pr-sync` mirrors every PR Ransom authors, is
> assigned, or reviews into an Orca workspace with a board column derived
> from PR facts, and a local review skill runs the review there.
> **Existing proxies are still synced**: anything with an `Upstream PR`
> field keeps the lifecycle below (Contributor → Review on contributor
> activity, Merge on approval, close on upstream merge/close). A new proxy,
> when one is wanted, is seeded by hand (issue + `External` label + board
> item + `Upstream PR` field), and a manual `@review` on a proxy still runs
> the CI reviewer's external mode. The rest of this section describes the
> proxy model as it still applies, with the retired pieces marked.

Separate from the issue pipeline: **upstream PRs you review** (as an
`inspect_ai` maintainer) should show up as in-progress work too. These live in
`UKGovernmentBEIS/inspect_ai`, which can't be a board item directly, so each is
tracked by a **proxy issue in the fork** (`meridianlabs-ai/inspect_ai`):

- **Label `External`** — marks the proxy as an upstream PR under review (vs. our
  own work).
- **`@review` on a proxy issue reviews the upstream PR** (external mode, built
  into `claude-review.yml`): the reviewer checks out the upstream PR head
  (public read; no claude-setup provisioning — it self-provisions and runs
  tests inside an OS-level Bash sandbox, see architecture.md → External
  reviews: sandboxed execution of untrusted code), reviews the diff **under the
  caller's normal review guidance** (`review_prompt` + `append_system_prompt`
  apply — Meridian maintains upstream, so its standards do too; only the
  mechanics are overridden), and posts ONE findings comment on the **proxy
  issue** — never anything on the contributor's upstream PR (the maintainer
  decides what to relay; the post-upstream-review skill relays only a
  findings comment by the machine account or a write-access author) and never the `claude-review-summary` marker (it's
  for the human, not the `@auto` loop). Eyes ack + `Agent` while
  running; back to `Review` when the findings post.
- **Auto-requested reviews — retired 2026-09-11.** Discovery used to post
  `@review` on each proxy it created, and the Contributor → Review
  transition posted a fresh `@review` once per contributor round (added
  after #360's contributor update went back to Review unreviewed,
  2026-08-31). Both are gone with discovery; the Orca local workflow owns
  automated external reviews. A manual `@review` remains the re-run path.
- **Stage lifecycle** (decided when the hourly sync was specced): a new proxy
  starts in **Review** — a review request means the ball is with *you*.
  After you review, *you* move it to **Contributor** (waiting on them
  to address feedback). The sync flips it back to **Review** when the
  contributor responds — deterministically approximated as *any contributor
  activity (comment or re-review request) newer than your last activity on the
  PR* (no intent-parsing of comment text). Merged/closed upstream → proxy
  closes → **Done**.
- **Approval queues at Merge**: upstream `reviewDecision == APPROVED` moves
  the proxy to **Merge**, the same queue the merge-approved-prs skill drains
  for promotions. The skill's external mode drives the contributor's branch
  home (conflict-merge + push via `maintainerCanModify` — its prereq; PRs
  without it are skipped and reported; never rebase/force-push a contributor
  branch). Its `external.sh` checks the approved commit out detached, runs
  every git command on the contributor's tree with hooks, fsmonitor, filter
  drivers and submodule recursion pinned off, and pushes with an explicit
  `HEAD:refs/heads/<branch>`, creating no local branch and no `branch.*`
  config (2026-09-30, findings 4773883 and 4773882; skills/THREAT_MODEL.md). Before it checks any queued PR out, external or promotion, the
  skill binds the approval to the commit (`approval_at_head.py` next to it,
  2026-09-15, finding 4122327): a reviewer with write access must have an
  APPROVED review naming the current head, with no later changes-requested
  or dismissal from them — because `reviewDecision` is PR-level and survives
  a contributor's push unless upstream dismisses stale approvals, which the
  queue does not assume. The checkout is of that literal commit, the
  auto-merge request carries `--match-head-commit` for the commit the queue
  pushed, and a re-approval names it — so a head pushed after the check is
  refused at every later step, and a head pushed after its approval is
  skipped and reported, never re-approved. For External items the queue
  also runs nothing from the contributor's tree (2026-09-16, finding
  4122327 criterion 2): the local ruff / mypy / pytest / `schema.py` steps
  are promotions-only, `checks_at_head.py` (next to the skill) requires
  upstream CI on the approved commit to be complete and green — the base
  branch's required checks plus every other check run and commit status —
  before the checkout, and a viewer-schema regeneration is skip-and-report
  rather than run in the session. APPROVED is sticky, so a queued
  card that gets moved re-queues hourly — dismissing the approval or
  requesting changes upstream is the way to pull one back, and a proxy in
  Merge without a standing approval drops to **Review** (the ball is the
  maintainer's to re-decide, not the contributor's).
- The proxy issue is assigned to the reviewer, links the upstream PR by URL (no
  `@`-mention of the contributor), and is added to Atlas + staged like any item.
- **The native "Linked pull requests" sidebar can't be populated by script here.**
  It's fed by a closing keyword in the *PR* body — but these are external
  contributors' PRs we don't author and shouldn't edit — and the manual
  Development-panel "Link a pull request" (which does work cross-org) has no
  public API. So linking the proxy issue to its upstream PR in the sidebar is a
  **manual UI step** per issue (unlike our own promotions, where the `Fixes` in
  the PR body populates it automatically). The body URL / a comment is the
  scriptable fallback.
- **A closing keyword in a PR *comment* does NOT create the link** (verified in
  the ts-mono-test sandbox, same-repo: `Closes #N` in a comment yields only a
  `cross-referenced` timeline event; `closedByPullRequestsReferences` stays
  empty). So "have marvin comment on the external PR" is not a linking
  route — the keyword must be in the PR **body or a commit message**.
- **Once manually linked, the link IS machine-readable** (verified on
  #120↔upstream#2615: the manual link emits a `connected` timeline event and the
  PR appears in the issue's `closedByPullRequestsReferences` — same bucket as a
  closing keyword). So a future external-review sweep can discover each proxy's
  upstream PR from the issue's link graph and advance/close the proxy on
  upstream merge. GitHub's linked-PR rule suggests the merge may even auto-close
  the proxy (→ `Done`) — unverified cross-org; observe on the first merge.

**The `Upstream PR` field — canonical machine join key.** A custom **text**
field on Atlas (`PVTF_lADOC7YMCM4BU68pzhYZp9Q`) holds the upstream PR URL for
every item with an upstream leg — external-review proxies *and* our promotions.
Fully API-writable (`updateProjectV2ItemFieldValue` with `text`), so seeding,
the promote skill, and the sync all read/write one place instead of parsing
bodies. **Rendering caveat (verified on the board):** Projects text fields
render as *filter chips*, not hyperlinks — clicking filters the view. So the
field is the automation/at-a-glance surface only; **click-through comes from
the native linked-PR chip** (the `Fixes` ref on PRs we author; the manual
Development-panel link on external ones). The two mechanisms are complementary,
not redundant: field = machine-readable everywhere; native link = clickable
where it exists.

**Scope (of the retired discovery):** open upstream PRs where you're a
requested reviewer or assignee, authored by **external community
contributors** — *not* teammates' upstream PRs (determined by org membership,
not a hardcoded name list), and *not* our own promotions (those are already
tracked via their fork issue). The same population is what `orca-pr-sync`
now mirrors into Orca's `review-external` column.

## The hourly Atlas sync

**Design rule — every stored fact needs a staleness rule.** The sync acts
hourly on records that were written once: the `Upstream PR` field, a
CLOSED state, a parked stage. Each is a point-in-time claim, and every
incident in this system's history has been the sync enforcing one after
the world moved on: re-closing an issue a human deliberately closed
(reopen guard, #15/#31 — a close is only the panel-auto-close signature
until the ClosedEvent's `closer` says otherwise), leaving a Sign-off item
parked after the upstream reviewer responded (#43 — "awaiting approval"
expires the moment the other side acts), and re-closing a reopened issue
because the field still named a PR merged weeks earlier (#46 — the field
is *generational*: it describes one promotion, and a reopen after that
PR's terminal state starts a new generation the field no longer
represents — except the sync's *own* recovery reopen, which exists to
decide that same PR's fate. The sync posts its marker comment right
after the reopen, then edits it to add a line naming the new
ReopenedEvent and the comment's own id. The reopen counts as the sync's
only when the event's actor is the machine account and a machine-account
comment after it carries that line and was last edited by the machine
account. The land composite posts agent-written comments as the machine
account, and the fork reviewer's land job can reopen an issue through its
manifest, but land never edits a comment. The loops' counter comments are
the only other machine-account edits, and they write fixed text (finding
4773875).
Retiring the stale field also resets the old generation's Stage to
Agent (Review for External proxies, whose lifecycle has no Agent): a
parked Sign-off/Merge is the same kind of stale claim, and with the
field cleared the row leaves the hourly scan, so nothing else would
ever correct it. Accepted cost of the guard: an issue whose new
generation genuinely finished (companion merge was the correct final
close, but no promotion refreshed the field) bounces open once and
needs a manual re-close — consistent with the model that a companion
merge never implies the upstream half is done, and both comments on the
issue say what happened. When adding a sync behavior keyed on stored
state, name the event that invalidates that state and check for it
before acting.

A single scheduled workflow hosted in the agents repo (migrated from the
fork's `meridian` branch 2026-08-26 — org-wide board infrastructure;
hosting only provides cron + script + secret visibility), hourly cron +
`workflow_dispatch`, running as the machine account. Fully deterministic
(`gh` + a script) — no agent invocation. One task per run (two until
2026-09-11):

**1. Discovery — retired 2026-09-11 (decision: Ransom).** It found open
upstream PRs review-requested-to / assigned-to the reviewer, excluded org
members' PRs and our own, deduped against already-tracked upstream URLs (open
*and closed* proxies, so a Done proxy was never recreated), and seeded each
new one: proxy issue (template body with the upstream URL), `External` label,
assignee, Atlas item, `Stage = Review`, `Status = In progress`, `Upstream PR`
field, plus an `@review` comment. Replaced by the Orca local workflow — see
[External review tracking](#external-review-tracking). Removed from the
script rather than switched off; `git log` on `atlas_sync.py` has the code
if it is ever wanted back.

**2. State sync** — enumerate open issues on Atlas with a non-empty
`Upstream PR` field (this is the field's core job), read each upstream PR, and
apply the population-specific mapping:

| Upstream event | External proxy | Promotion |
|---|---|---|
| `APPROVED` | — | → Merge |
| `CHANGES_REQUESTED` | — | → Review |
| approval dismissed (review required again) | — | Merge → Sign-off only (the dismissed review — and its inline comments, e.g. an approve-with-nits — doesn't count as reviewer activity, so the item rests there) |
| review re-requested after changes (sticky `CHANGES_REQUESTED` + pending request) | — | Review → Sign-off (the ONE transition out of Review — it's the driver's "handed back upstream" act; a fresh promotion parked in Review stays parked). Gated on the same ball-possession predicate as the row below, so a reviewer reply after the re-request holds the item in Review (logged as a holding action) instead of flipping it hourly |
| reviewer responds at Sign-off with no verdict (comment, comment-only review, thread reply) | — | Sign-off → Review — the ball is back with us. Predicate: outside-HUMAN activity newer than our side's latest comment/review AND our side's latest review request; bot activity and dismissed reviews (incl. their inline comments) are excluded |
| contributor activity newer than reviewer's last | Contributor → Review | — |
| merged | close, clear Stage → Done | close w/ comment, clear Stage → Done |
| closed unmerged | close w/ comment → Done | → Review w/ comment |

Rules: never touch stages a human parked outside the mapping's domain (e.g. a
promotion sitting in Review stays there on `REVIEW_REQUIRED`); per-item
failures warn and continue; every write is idempotent (skip when already at the
target). One deliberate limit on parking (2026-09-01, the Sign-off yank): with
an unanswered reviewer response outstanding, Sign-off is no longer sticky —
re-parking a yanked card there without responding upstream gets re-yanked the
next hour (analogous to sticky-APPROVED re-queueing a card moved out of Merge).
The rest paths are replying upstream or re-requesting review; both advance our
side's timestamp.

**Preflight:** the job's first steps mint the machine account's app tokens
(the fork token and the ts-mono read token; architecture.md → Landing job),
then a preflight reads the Atlas project and the ts-mono repository with
them and fails with a clear message if either read fails — Atlas writes
silently 403 otherwise. (Until 2026-09-18 this step checked the
`MARVIN_TOKEN` PAT's `project` scope via the `X-OAuth-Scopes` header;
installation tokens report no scopes, and the PAT is retired.)

Constants the script needs (all recorded above): project id, `Stage` field +
option ids, `Status` field + `In progress` `47fc9ee4` / `Done` `98236657`
option ids, `Upstream PR` field id.

## Duplicates of upstream work

When a fork PR turns out to duplicate an upstream PR (upstream fixed it
independently), closing the fork PR strands the issue: fork closing refs
are inert, and the sync's terminal transitions only fire for issues with
an `Upstream PR` field (observed: #306, closed by hand after its fork PR
was closed as a duplicate of upstream #4992). The zero-code path: at
duplicate-declaration time, set the issue's `Upstream PR` field to the
DUPLICATING upstream PR — the sync then closes the issue and cleans the
board when that PR merges, exactly as for our own promotions. If the
upstream PR already merged, just close the issue with an attributing
comment and clear the stage by hand.

## Imported upstream issues

The inverse of promotion's entry point: an issue reported **upstream** that we
want `@auto` to work. The agents have no upstream write access and the
workflows live on the fork, so the work must anchor on a fork issue. The
`/import` skill (`skills/import/SKILL.md`, removed 2026-12-01 and in git history) creates
that mirror:

- Title copied; body = machine-readable first line `Upstream issue: <url>`
  plus a snapshot of the upstream body with bare `#N` refs qualified (in fork
  context they'd rebind to unrelated fork issue numbers). Snapshot only — no
  comment/state syncing; canonical discussion stays upstream.
- Title and snapshot are de-fanged (`@claude` → `` `claude` ``, likewise
  `@i-am-marvin`, `@auto`, `@review`; the loops' markers split), the land
  composite's rewrite: the issue is posted under the importer's login and the
  fork's stubs read an opened issue's body and title as its author's
  directive, so an outsider's trigger phrase upstream would otherwise run the
  agent — or arm the `@auto` loop — as the maintainer the moment they imported
  it (Claude Security 4629154, fixed 2026-09-22). Behind that, claude.yml's
  gate declines body/title text triggers on an opened issue whose first line
  is `Upstream issue:`; a `claude`/`auto` label or a later comment, judged by
  its own actor, starts work on an import.
- Added to Atlas with `Status = Todo`; Stage stays unset (the agent post-step
  owns `Todo → Agent`).
- Dedup key: the upstream URL in the body line (issue search, open *and*
  closed — a Done import is never recreated).
- Deliberately does **not** kick `@auto` — the human usually has guidance to
  add to that comment — and does not comment on the upstream issue.

**The loop closes at promotion.** promote.sh reads the `Upstream issue:` line
and adds a second closing ref — bare `Fixes #<up>` — to the upstream PR body
it creates. Bare refs resolve fine there (upstream PRs base on upstream
`main`), so the upstream issue gets the native linked-PR chip and auto-closes
on merge; the fork issue closes via the hourly sync as usual. Creation-time
only: an adopted (pre-existing) upstream PR's body is never edited. The line
is honoured only as the import header — the body's literal first line,
with the `---` rule below it — and only when the fork issue's author is a trusted login or
has write access on the fork (the same rule the fork PR passes; a failed
lookup is untrusted), since the fork is public and an issue body stays
editable by its author; any other occurrence is ignored and reported. For
the same reason the fork PR body's refs must not reach upstream bare: a
`#M` at a line start or after whitespace is qualified to
`meridianlabs-ai/inspect_ai#M`, then the body is rendered by GitHub's
Markdown API in upstream's context and promote refuses (exit 5, before any
write) if it resolves any upstream issue or PR other than `<up>` — so the
only upstream reference the PR carries is that `Fixes #<up>`, which a trusted
header always prepends (a copy in the body may be quoted and close nothing).
It also refuses when the rewrite changed anything else — the fork PR body
and its qualified text must render identically in the fork's context, so a
`#M` in code, a link destination or naming no fork issue is never altered
silently (agents#127 review, 2026-09-23). GitHub's own
parser decides what is a reference; a hand-written Markdown scanner was
tried first and did not converge under review (agents#127, 2026-09-23).
The script prints the body as it will be published, in `--dry-run` and in
the real run (findings 4629156 and 4629152, fixed 2026-09-22).

**Not the External-proxy mechanism.** Imports are our own work in the normal
`Todo → Agent → Review → Sign-off → …` pipeline — no `External` label, no
proxy lifecycle. External proxies track *someone else's PR*; an import tracks
*our work on someone's issue report*.

## Multi-repo issues (ts-mono companions)

An issue that touches the embedded viewer spans two repos: the inspect_ai
change plus a companion PR in meridianlabs-ai/ts-mono (schema/types, viewer
code, pointer bump at merge time — see the merge-queue skill's "PRs that
need a ts-mono change"). The board deliberately does NOT grow per-repo
items for these: Projects v2 has no rollups over custom fields, so child
items would mean hand-built aggregation plus stale rows. Instead the fork
issue stays the single anchor and the companion is an *input* to its
stage, resolved by the hourly sync:

- **Join key**: the companion is discovered by branch-name convention —
  the ts-mono PR whose head equals the upstream PR's `headRefName` (the
  dev agent names companion branches identically, e.g.
  `claude/issue-251-20260818-2127` in both repos). The name matches PRs
  from forks of ts-mono too, so a candidate counts only when its head is
  in ts-mono itself and its author is trusted (the machine account, or
  write access on ts-mono), the rule the companion-loop reflection uses
  (finding 4773874). Two qualifying open PRs, or more candidates than the
  query's one page, are ambiguous and hold the Merge move (2026-09-30).
  An explicit
  `Companion PR: <url>` line in the anchor issue body overrides the
  convention for human-named branches — but only when the issue's author
  is a trusted identity or has write access (the machine account by login,
  or a write permission looked up on the fork; the payload's
  `author_association` decides nothing, since MEMBER and COLLABORATOR are
  reported at any repository permission — finding 4628443, fixed
  2026-09-22) and the URL is a ts-mono PR — and, on an imported issue,
  only above the import's `---` rule, since the snapshot below it is the
  upstream author's text copied verbatim under the importer's name. Any
  other line is treated as absent: an issue body stays editable by its
  author forever (security finding 4121986, fixed 2026-09-15). Like `Upstream PR`, the recorded
  line is the durable form; chips are cosmetic.
- **Merge gate**: `upstream approved -> Merge` additionally requires the
  companion (when one exists) to be merged or approved *at its current
  head*: an APPROVED review among the per-reviewer latest opinionated
  reviews whose commit is `headRefOid`, by a write-access reviewer, with no
  standing CHANGES_REQUESTED (`companion_approved`, 2026-09-16).
  `reviewDecision` alone never clears it — it is null on ts-mono, which has
  no required-review rule, and PR-level everywhere, so it survives a push.
  An open companion without such an approval holds the item at Sign-off
  with a "waiting on companion" summary line — the merge queue can merge an
  open companion (it sequences ts-mono first), but a substantive viewer
  change should pass ts-mono's own review before the queue slams it in;
  regenerate-style companions authored *during* a queue run never have a
  board item in flight and are unaffected. The queue does not trust the
  stage for this: immediately before merging a companion it re-verifies it
  with `companion_mergeable.py` (approved at head by the same rule, or
  regenerate-only — a trusted author's same-repo PR modifying nothing but
  `packages/inspect-common/src/types/generated.ts`) and pins the merge to
  the SHA that check returned (finding 4121986 criterion 2, 2026-09-16).
- **Done sanity check**: upstream CI (`submodule-on-main`) forces the
  companion onto ts-mono main before the upstream PR can merge, so
  `upstream merged` implies the companion landed. If the companion PR is
  somehow still open at that point the sync warns in its summary (a
  leftover to close by hand) but still closes the issue — the upstream
  merge is ground truth.
- **Lifecycle reflection**: pre-promotion, a companion being driven by
  the @auto loop is the active work — the sync enumerates open
  auto-labeled ts-mono PRs named `claude/issue-N-*` and sets the anchor
  to Agent while the loop owns the ball, Review when it hands back,
  reading ownership from the loop's ending-contract markers (continue:
  re-review trigger / verdict:suggestions; stop: auto-handoff /
  auto-converged / verdict:clean). Only items already in Agent/Review
  move; parked stages stay parked. ts-mono is public, so a PR counts as
  the companion only when its head is in ts-mono itself (not a fork),
  its author is trusted (the machine account or a write-access human,
  looked up on ts-mono) and its branch name has the dev agent's exact
  shape before it goes into the fork-branch lookup; a marker counts only
  from a commenter trusted the same way (finding 4773874).
- **Single-writer discipline**: ts-mono's own agent workflows (dev,
  reviewer, auto loop) run on ts-mono PRs but never write Atlas stage;
  the sync is the only component that folds companion state into the
  board. This avoids adding event-time stage writers that race the
  existing ones. Caveat that follows: labeling a companion `auto` AFTER
  its review posted does not engage the loop (the loop keys on the
  marker comment's creation event). To light it, post an `@auto` comment
  asking to address the standing review — one dev-agent run that acts on
  the findings and hands back naturally. A bare re-review trigger also
  works but burns a full review pass re-deriving findings that already
  exist (preference: Ransom, 2026-08-27); reserve it for when no usable
  review posted at all.

## Stage signals (from hand-reconciling the backlog)

Reconciling existing issues by hand surfaced which signals actually carry the
stage — useful both for the reconcile pass below and as a cross-check for the
event-driven transitions:

- **Don't infer stage from PR draft/open state.** Agents open *draft* PRs and
  then hand off while still draft, so "draft" does not mean Agent. The
  authoritative signal is the **handoff comment**, not the PR's status.
- **Handoff signals, and where they live** (they differ by trigger):
  - `@claude` one-shot → **`Claude finished @<user>'s task`** comment on the
    **issue** (often with a "Draft PR #NN" / "Create PR" link) → **Review**.
  - `@auto` converged → **`<!-- auto-converged -->`** comment on the **PR** →
    **Review**.
  - `@auto` self-handoff → **`<!-- auto-handoff -->`** comment on the **PR** →
    **Review**. The review-fix agent ends the loop itself (no `@review`)
    when a round was documentation-only nits, or when everything remaining was
    declined with rationale; since #83 it names the hand-off body in its
    landing manifest and the land job posts the marker comment and sets the
    stage (before that it posted the comment and the workflow detected the
    marker).
  - `@auto` escalated (review-round / fix-attempt cap, or no-progress) → the
    "**handing this to a human**" comment on the **PR** **and the `auto` label
    removed** → **Review**.
  - Loop still running → the **`auto` label is still present** and the last
    agent action is a bare **`@review`** (reviewer verdict `suggestions`) →
    **Agent**.
  - Review started (`@review` posted) → the
    **reviewer workflow itself** sets **Agent** immediately (and 👀-acks
    the `@review` comment) — the loop is engaged from the moment the review
    begins, not from the first fix round. Its machine-account token (minted
    in the gate) is consumed only by these deterministic steps; the review
    agent stays read-only.
  - **The `auto` label is the reliable discriminator.** A loop that looks active
    (`@review`, verdict `suggestions`) can hit its cap and escalate between
    glances — so don't infer Agent-working from a mid-loop comment alone; if the
    `auto` label is gone, it has handed off (→ Review), even if the last
    visible agent comment was `@review`.
  - Promoted upstream → an **open upstream PR** matches the branch → **Sign-off**.
  A reconcile must read **both** the issue and the PR — `@claude` posts its
  handoff on the issue, `@auto` on the PR.
- **Scan ALL agent comments for the PR, not just the last one.** Issues often
  accumulate several agent runs; the PR may be referenced by an *earlier*
  "Claude finished" comment (a later run reuses or replaces the branch), and an
  older PR may be closed/superseded by a newer one. Extract every
  `/pull/N` reference from every machine-account comment, then keep the PR
  that is still open (e.g. #81 had superseded #83 and current #115; keying on
  the last comment's branch alone found nothing).
- **Not every in-progress item is agent work.** Some carry a human-authored WIP
  PR (e.g. a design doc you drafted); those correctly get **no** stage — the
  overlay is opt-in to agent-touched work.

## Reconcile / backfill

The transitions above are event-driven and only fire *going forward*. Existing
issues (and any that drift) need a **reconcile pass** that derives the current
stage from the signals above — handoff comments, the reviewer verdict, the
branch-name join, and upstream branch-match. Worth keeping as a re-runnable
sweep (not just a one-time backfill) to catch items that predate the automation
or slip through. The manual reconcile that seeded the board is exactly this
logic done by hand.

## Implementation sketch

**`set-stage`** — a composite action in this repo
(`.github/actions/set-stage/action.yml`), referenced fully-qualified
(`meridianlabs-ai/agents/.github/actions/set-stage@main`) so the reusable
workflows can call it as a step. Given `issue` (or a PR to resolve to its linked
issue) and `stage`:

1. Ensure the board item: `addProjectV2ItemById` (idempotent) → item id.
2. Set the field: `updateProjectV2ItemFieldValue(projectId, itemId, StageFieldId,
   {singleSelectOptionId})`, and nudge `Status` to `In progress`.
3. Reconcile labels: remove other `stage:*`, add the one for `stage`.

Best-effort/non-fatal: a board-sync hiccup emits a `::warning::` but does not
fail the agent's real work.

**Built**, with one v1 scoping: it writes the **field only** (step 3's
`stage:*` labels were deliberately deferred at pilot time — they don't exist in
the repos). The agents stage **every** issue they touch; per-person scoping
(issues assigned to `ransomr`) applies only to the **hourly sync**, which
filters on its own side (the action's `require-assignee` input exists for
callers that want narrower scoping, but defaults to off). PR→issue resolution
follows the reconcile
rules: `claude/issue-N-*` head branch, then a same-repo `Fixes` ref in the
body, then a same-repo Development-panel link (`closingIssuesReferences`,
which also covers panel links made by hand — added after fork PR #76
converged with its panel-linked issue parked at Agent, 2026-08-31). A
**standalone PR** — no anchor resolves — stages **its own board card**,
but only in repos opted in via `STANDALONE_CARD_REPOS` inside the action
(currently `meridianlabs-ai/agents`, where infra PRs are the unit of work and
rarely have an anchor issue). The gate exists because the action runs `@main`
for every caller's stage steps: fleet-wide, the fallback would mint an
unassigned card for any plain human PR that gets an `@review`, and nothing
reconciles those afterward (the hourly sync's lifecycle does not cover
PR-content items — see [Deferred](#deferred)). The same trap exists inside
the opted-in repo: set-stage mints the card but assigns no one, and the
working views filter `assignee:@me` — so the convention is that authors
**self-assign standalone PRs**, or the card is invisible where people
actually look. Wired:
one rule for every loop (decision: Ransom, 2026-09-18): a card stays at
**Agent** while any agent of the loop is still to run, and moves to
**Review** only when the loop has ended — converged, escalated to a human,
or stopped. A re-review request (the manifest's `handback: true`, the
`@review` that asks the reviewer for the next round) is mid-flight and sets
no stage; until 2026-09-18 the fix loops' hand-backs set Review, and the
reviewer's gate moved the card back to Agent a minute later. That gate step
stays as a belt-and-braces reset. So: `claude.yml` sets Agent at run start
(its `gate` job) and Review when a run ends without handing its PR back to
the loop — a one-shot run, an errored or refused run, a no-change run that
requested nothing (its `land` job, from the manifest's `stage`, since #84)
— and nothing on the `@review` hand-back of an `auto` PR, whatever the
trigger phrase; `claude-auto.yml` sets Agent per CI-fix round, Review on
escalation; `claude-auto-review.yml` sets Agent per review-fix round,
Review on both the converged and escalated handoffs and — from its land
job — on a fix round's hand-off. Known accepted noise: the stub's substring
gate can start a run the action then declines (word-boundary), briefly
staging an unengaged issue.

**PR-event hook** — a small workflow (in the reusable set, or a caller stub)
triggered on `pull_request` `review_requested` and `pull_request_review`
`submitted`(approved); it resolves the PR's linked issue and calls `set-stage`
(`Sign-off` / `Merge`).

Stable IDs to bake in as constants (queried at setup, not per-run):
- project `PVT_kwDOC7YMCM4BU68p`
- `Status` `PVTSSF_lADOC7YMCM4BU68pzhKizZM` + its `In progress` option id.
- `Stage` field `PVTSSF_lADOC7YMCM4BU68pzhYZEwY` — options: Agent
  `18c9cd89`, Review `d261eb6b`, Sign-off `da6137e6`, Merge
  `add17478`, Contributor `39c05a50`. (Add options via
  `updateProjectV2Field` **passing the existing options back with their `id`s** —
  the option input carries `id`, so existing values are preserved; omit `id`
  only on the new option.)

## Prerequisites

- **The machine account's token needs org-project write.** The built-in
  `GITHUB_TOKEN` cannot mutate an org Projects v2 board; the agents already
  run as the machine account, so reuse that identity — since Phase 2 an
  installation token minted with `permission-organization-projects: write`
  (the `MARVIN_TOKEN` PAT with `project` scope until its retirement on
  2026-09-18).
- **Create the `Stage` field** on Atlas with the four active options
  (Agent / Review / Sign-off / Merge) and capture its
  field id + option ids.
- **Create the labels** in each participating repo (labels must exist per-repo to
  be applied): the four `stage:*` labels, the `blocked:input` and `hold:release`
  flags, and `External` (upstream PR under review; see
  [External review tracking](#external-review-tracking)). A one-time script — or
  fold into
  `scripts/enable-claude.sh` (removed 2026-12-01) so newly-onboarded
  repos get them.
- **No auto-add workflow needed.** `set-stage` puts agent-touched issues on the
  board itself, and most items are created on Atlas directly anyway. A Projects
  *auto-add workflow* (Atlas → Settings → Workflows) is optional — its only extra
  value is putting a brand-new issue on the board (as *Todo*) before any agent
  touches it — and on GitHub Team a project is capped at **5** auto-add workflows
  (one repo each), fewer than the repos on the board. Skipping it for now.

## Rollout

1. Prereqs above; add `set-stage`.
2. Wire the agent post-step transitions (`Todo`/`Agent`/`Review`)
   into the reusable workflows so every caller gets them via `@main`. Pilot on
   one repo (inspect_flow), confirm the board tracks a lifecycle end-to-end.
3. Add the PR-event hook (`Sign-off`/`Merge`).
4. Fork: the local promote skill (updates `Sign-off`), then the upstream `→ Done`
   sync as a backstop. **Both built**: the sync is the hourly `atlas-sync.yml`
   in THIS repo (migrated from the fork 2026-08-26); the promote skill is
   `skills/promote/SKILL.md`, removed 2026-12-01 and in git history (canonical here,
   available in either reader through the links the README described)). The skill is idempotent — running it on an already-promoted issue
   verifies/heals the four bookkeeping items instead of duplicating.

## Deferred

- **KNOWN GAP — ts-mono-native and agents-repo items get no hourly
  reconciliation.** (agents-repo items are added to the board by
  instruction — see that repo's AGENTS.md Conventions — or minted by
  set-stage for standalone PRs, and staged by its agent workflows, but
  the sync's lifecycle management does not cover them; standalone-PR
  cards are additionally invisible to the sync's board query, which
  reads Issue content only.) The
  sync assumes fork-anchored work: `FORK` is
  hardcoded as the anchor repo (proxies live there,
  `lifecycle_item()` resolves issue numbers against it, pilot scoping
  checks fork assignees). A ts-mono issue on the Atlas board gets
  event-time staging (the agent workflows are installed there) and
  closes natively on merge (ts-mono PRs base on the default branch, so
  `Fixes` refs work — no chip sweep needed), but no sync pass: no stage
  cleanup on close, no stranded-stage healing, and no companion
  reflection in the ts-mono→inspect_ai direction. The relocation half landed
  2026-08-26 (the sync now runs from the agents repo's cron); remaining
  when a native ts-mono issue shows up: parameterize the anchor repo
  into a per-repo list with per-repo rules — ts-mono anchors skip the upstream tail
  entirely, and native closing refs leave less to reconcile.
  (Anchor-in-fork shadow issues were considered and rejected: the anchor
  should live where the work is.)
- **Fork `@promote` GitHub automation.** Initially the promotion is driven from
  the local session via a skill (above). A repo-triggered `@promote` command
  (issue interaction → workflow opens the upstream PR + advances the stage) is a
  possible later convenience, not part of the initial implementation.
- **Designing vs. Implementing.** Needs a distinct design phase in the agent flow
  (agent produces a design, not just code). Today it's all "Agent"; the
  `Stage` single-select can gain options without breaking anything.
- **Design review vs. Implementation review.** Needs a pre-implementation human
  gate (e.g. a `design-approved` label the agent waits on before coding).

## Open questions

- **Draft issues.** Atlas carries many draft items (project-only, no repo issue).
  Agents can't be triggered from them and can't be `Fixes`-linked; treat as out
  of scope — a draft must graduate to a real issue to enter the pipeline.
- **Field vs. label as source of truth.** The `set-stage` step writes both
  atomically, so neither drifts. If they ever disagree, the `Stage` field wins
  (the label is a projection for the issue-list view).
- **Small-team role overlap.** `Review` (you) and `Sign-off` (a second
  reviewer) may be the same person; the states still read correctly because they
  differ by what's being asked (resume the agent vs. approve to merge), not by
  identity.
