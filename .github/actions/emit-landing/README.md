# emit-landing / land — the landing manifest

Phase 1 of the credential-separation work (issue #79; design:
[design/architecture.md → Landing job](../../../design/architecture.md#landing-job)).
Two composites and a validator move every privileged write out of the job that
runs the agent:

```
gate job   (trusted: trigger check + pre-agent marvin writes; job token + the machine account's minted token; no checkout of PR code)
  -> agent job  (untrusted: checkout, provision, agent; job token ONLY; commits locally; emit-landing)
  -> land job   (trusted: fresh runner; land: download, validate, push, post, resolve, stage as marvin)
```

- **`emit-landing`** runs last in the agent job (`if: always()`). It bundles the
  commits above the run's start SHA, writes `manifest.json`, and uploads the
  landing directory as one artifact. It holds no token. The upload sets
  `overwrite: true`: artifacts belong to the run, not the attempt, so on a
  re-run from the Actions UI the new attempt's landing replaces the previous
  one instead of the land job re-landing the first attempt's manifest.
- **`.github/scripts/validate_manifest.py`** runs first in the land job. Stdlib
  only; one line per violation; any violation refuses the whole manifest.
  Tests: `tests/test_validate_manifest.py`.
- **`land`** is the land job's body: download → validate → push → PR → posts →
  hand-back / hand-off → stage → provenance → error report. It never checks
  out code; the manifest is data until the validator has passed it.

The manifest is the **trust boundary**. The agent job — where the agent, its
subagents and anything it left running had a shell and the job token — can
write anything into the artifact; the land job acts only on what the validator
accepts, and every body it posts passes through the de-fang sed (triggers lose
their `@`; loop markers, the codex reviewer's old `engine: codex` footer and
atlas_sync's `Reopened — upstream PR` record are split) except two fixed bodies no agent text
reaches: the hand-back, posted verbatim as exactly `@review`, and the
reviewer's verdict comment, chosen by `review_verdict`. One marker is `land`'s
own: the `<!-- claude-review-comment -->` it appends, after the de-fang, to a
`comments[]` body flagged `review` (the reviewer's top-level review).

## Manifest schema (version 1)

`landing/manifest.json`. Every `*_file` value is a path **relative to the
landing directory**; the workflow writes those files there before
`emit-landing` runs. Unknown keys at any level are a violation (fail closed on
schema drift): a new field must be added to the validator's `KNOWN_*` sets and
to this document together.

```json
{
  "schema": 1,
  "repo": "owner/name",
  "run_id": 123,
  "branch": "claude/issue-123-fix-thing",
  "start_sha": "<40 hex>",
  "head_sha": "<40 hex>",
  "has_bundle": true,
  "pr_number": 456,
  "issue_number": 123,
  "pr": { "open": true, "title": "…", "body_file": "pr-body.md", "base": "main", "labels": ["auto"], "issue": 123 },
  "comments": [ { "number": 456, "body_file": "c1.md", "review": true } ],
  "review_comments": [ { "path": "src/app.py", "line": 42, "side": "RIGHT", "body_file": "rc1.md" } ],
  "replies":  [ { "review_comment_id": 789, "body_file": "r1.md" } ],
  "resolve_threads": [ "PRRT_…" ],
  "issues":   [ { "repo": "owner/name", "title": "…", "body_file": "i1.md", "labels": ["auto"], "assignees": ["ransomr"], "comment_on": null } ],
  "slack":    { "text_file": "slack.txt" },
  "stage": "Review",
  "handback": true,
  "handoff_body_file": "handoff.md",
  "error": { "message": "…", "fail_run": true },
  "provenance_comment_file": "prov.md",
  "review_verdict": "suggestions"
}
```

| field | set by | rule |
| --- | --- | --- |
| `schema` | emit-landing | must be `1` |
| `repo` | emit-landing (`$GITHUB_REPOSITORY`) | must equal the repo the land job operates on (case-insensitive) |
| `run_id` | emit-landing (`$GITHUB_RUN_ID`) | must equal the land job's `$GITHUB_RUN_ID` — an artifact from another run cannot be replayed |
| `branch` | emit-landing (`branch` input) | `^[A-Za-z0-9._/-]{1,200}$`, no `..`, not `refs/…`, not the default branch (the land job's `default-branch` input, looked up with the read token when the event carries none; an empty default branch refuses the manifest rather than skip the rule), not on the land job's `refused-branches` list (`main` by default — so the inspect_ai fork's pristine `main`, which is not its default branch, is refused by the validator and not only by its ruleset), not `pr.base`; when `pr_number` is set, must equal that PR's live `headRefName`; when the run names no PR and the land job's `branch-prefix` is set, must start with it (an issue run's `claude/issue-N-`) — with no PR and no prefix the branch is agent-chosen within the bounds above. Under the land job's `refuse-bundle` (the reviewer) nothing is ever pushed to `branch`, so the shape, default-branch and refused-list rules do not apply — a fork-head PR's `main`, or any head ref git accepts, passes; only the head-ref pin / `branch-prefix` and a no-control-characters, ≤ 1000 chars check remain |
| `start_sha`, `head_sha` | emit-landing | 40 lowercase hex; equal iff `has_bundle` is false. When the manifest carries commits, `start_sha` **must equal the land job's `start-sha` input** — the run's start as the caller's TRUSTED context recorded it before the agent ran (the gate's API read of the base tip on an issue run, of the PR head's live tip on a PR run), which the agent job's own start step pinned itself to (claude.yml's Record base SHA, sync-branch's `head-sha`) — and is refused when that input is empty: `land` fetches `start_sha` from origin by SHA, which serves any reachable commit, so an agent job could otherwise name a fork PR's head or an old base commit as its start (Claude Security finding 4628444, criterion 2). A manifest without commits pushes nothing and its `start_sha` is not compared (the callers fall back to `github.sha` there when their own start step failed, so the error report still validates) |
| `has_bundle` | emit-landing | boolean; when true `commits.bundle` must exist and its tip must be `head_sha` and descend from `start_sha` (checked by `land`, in an empty repo) |
| `pr_number` | emit-landing (`pr-number` input) | positive integer or null; **must equal the land job's `pr-number` input** (null when that is empty) — the PR the run's trusted context names, so on a PR run an agent job cannot steer the push, replies, thread resolutions and hand-back at a PR of its choosing, nor drop the number to skip the head-ref rule and let `pr.open` adopt another PR (on a run that names no PR, `branch-prefix` is what keeps the push off the branches of PRs opened for other issues; a still-open PR from an earlier run on the same issue carries the prefix and is adopted). Required by `replies` and `resolve_threads` |
| `issue_number` | emit-landing (`issue-number` input) | positive integer or null; **must equal the land job's `issue-number` input** the same way; where `land` posts the error report / hand-off / provenance when there is no PR |
| `pr` | workflow | `open` (bool), `title` (≤ 256 chars), `body_file`; optional `base` (branch name; absent or empty means the land job's default branch, as `gh pr create` would default), `labels` (strings, applied whether `land` opened the PR or adopted an agent-opened one — the `auto` and `engine:*` labels must reach both; every entry must be on the land job's `allowed-pr-labels` (a JSON array; `[]`, the default, allows none, `*` is unrestricted) or the manifest is refused — claude.yml passes its gate's own label read, so a manifest rewritten after the composer cannot have the machine account label the PR `auto`; a label containing a comma is refused, since `gh pr edit --add-label` would split it) and `issue` (the originating issue, gets a "✅ Opened a pull request" comment only when `land` opened the PR; under the land job's `comment-numbers: event` it must be the `issue-number` input). Skipped when `pr_number` is already set; an existing open PR whose head is `branch` **in the target repository** (not cross-repository, head owner = the repo's owner) is adopted, and the adopt check runs inside the create retry so a create whose response was lost is adopted on the next attempt, not duplicated. A fork PR whose head branch merely shares the name is never adopted: `land` names it in the job log and opens a PR for the pushed branch. Draft status and assignees are **land inputs, not `pr` keys** (a `pr.draft` or `pr.assignees` is refused as unknown): the land job's `pr-draft` opens the PR as a draft (an adopted PR's draft state is never changed, either way — a maintainer may already have marked it ready), and its `pr-assignees` (comma-separated logins) is added to the PR on both paths, existing assignees kept; a failed assignment is recorded and reported like a lost comment. Refused under the land job's `refuse-bundle` (nothing lands there) and `refuse-pr` |
| `comments[]` | workflow | `number` (positive integer — an issue or a PR; the issues endpoint serves both), `body_file`; optional `review` (boolean): the reviewer's top-level review comment — `land` appends `<!-- claude-review-comment -->` to it after the de-fang (the anchor pr-feedback-context keys the next fix round on, and the marker the caller stubs skip), so the flag needs `review_verdict`, and is accepted only on a land job with **`allow-review`** (claude-review.yml's) — on every other caller the flag is refused, so no other agent's comment can pose as a review. The land job's `comment-numbers: event` refuses a `number` other than its `pr-number` or `issue-number` input (`*`, the default, allows any), and `max-comments` caps the entries (empty, the default, is no cap); the reusable workflows pass `event` and 5 |
| `review_comments[]` | workflow (claude-review.yml's Claude path) | the reviewer's inline (line-level) review comments: `path` (the file as the diff names it: no control characters, ≤ 1000 chars, no leading `/`, no `..` component), `line` (positive integer), optional `side` (`LEFT` \| `RIGHT`, default `RIGHT`), `body_file`; need `pr_number` and are accepted only on a land job with **`allow-review`** (claude-review.yml's). `land` posts each through the pull-request review-comments API, de-fanged and anchored to the PR's current head (looked up by `land`; the manifest names no commit). One that cannot anchor (422: the line is outside the PR's diff) or still fails after its retries is folded into ONE follow-up comment on the PR — no finding is lost and the verdict is not withheld over an anchor; only that follow-up comment failing counts as a lost post. The land job's `max-review-comments` caps the entries (the reviewer passes 50) |
| `replies[]` | workflow | `review_comment_id` positive integer, `body_file`; posted on `pr_number`, only to one of that PR's own review comments (`land` lists them first; another id is skipped and reported, a repeat dropped). Refused under `refuse-bundle`: a read-only reviewer answers no review thread |
| `resolve_threads[]` | workflow | `^PRRT_[A-Za-z0-9_-]+$`; `land` resolves only IDs that belong to `pr_number`. Dropped by `emit-landing` with the bundle (see `stage`), and refused under `refuse-bundle`: a thread is settled by the code that lands |
| `issues[]` | workflow | `repo` in the land job's `allowed-issue-repos`, `title` (≤ 256), `body_file`, optional `labels`, optional `assignees` (≤ 10 GitHub logins, no repeats), optional `comment_on` (positive integer: comment on that issue instead of creating one), optional `reopen` (boolean; needs `comment_on`). A create passes `labels` and `assignees` to `gh issue create`; a label containing a comma is refused (gh's `--label` would split it). When the land job sets `allowed-issue-labels` / `allowed-issue-assignees` (comma-separated; `*`, the default, is unrestricted, empty allows none) every entry's labels and assignees must be on those lists, a `comment_on` entry's included, and `max-issues` caps the number of entries; the triage workflow in the actions repo passes an empty label list, one assignee and a cap of one, so its manifest cannot commission the `auto` pipeline however the agent job produced it. On `comment_on`, `reopen` reopens the issue and `assignees` are added only when it has none (never over a human's ownership). Every issue `land` creates, reopens or assigns goes on Atlas by node ID with Status set to Todo when unset or Done (the board's own "item added → Todo" flow is unreliable; `atlas_todo` in lib.sh) |
| `slack` | workflow | `text_file`: the message `land` posts with `chat.postMessage` — de-fanged, with a `Tracking issue: <url>` line appended for each issue created in the same run — to the channel and thread the land job's **`slack-token` / `slack-channel` / `slack-thread-ts` inputs** name, from the caller's trusted context (a validated job output, a secret). The manifest never names the destination: a `channel` or `thread_ts` key is refused. On a land job without the inputs the text is reported as a failed post, not dropped |
| `stage` | workflow | one of `Contributor`, `Agent`, `Review`, `Sign-off`, `Merge`, or absent. Dropped by `emit-landing`, together with `handback`, `resolve_threads` and `handoff_body_file`, when HEAD moved past `start_sha` but the bundle could not be written (non-descendant HEAD, or a `git bundle` failure): nothing lands, so the stage stays where the gate put it; the drop is recorded in `error`. The land job's `stage-override` input replaces it (`none`: no move); the reviewer sets that from its own read of the `auto` label |
| `handback` | workflow | boolean; posts exactly `@review` on the PR (needs `pr_number` or `pr.open`). A hand-back is owed by a landed commit, so `emit-landing` drops it with the bundle (see `stage`) — the workflow composes it from its own "HEAD moved" test, and this is what keeps the push and the hand-back from coming apart. On a manifest with no bundle at all, `land` drops it too unless the caller's `allow-no-change-handback` input is "true" (the default; the `@auto` loops pass the agent step's success), so a round that landed nothing and whose agent step failed or never ran cannot re-arm the loop. `land` drops every hand-back when its `allow-handback` input is not "true" (claude.yml passes its gate's `auto` or the caller's `request_review_after_open`). Refused under `refuse-bundle` (nothing lands there; the reviewer's land job may not re-trigger the reviewer) and `refuse-pr` |
| `handoff_body_file` | workflow | posted on the PR (or issue) with `<!-- auto-handoff -->` as its first line. Dropped by `emit-landing` with the bundle (see `stage`) when HEAD moved: the hand-off concludes a round whose work must have landed; a no-change round's hand-off (HEAD never moved) is untouched. Refused under `refuse-bundle`: only a loop's fix agent concludes a round |
| `error` | workflow (or emit-landing on a packaging failure) | `message` (string), `fail_run` (bool); posted de-fanged on the PR/issue, and the land job exits non-zero after every other step when `fail_run` is true. The same final report names any landing step that failed after the push (a lost comment, reply or follow-up issue is recorded rather than allowed to block the hand-back, hand-off and stage move, and a failed hand-back does not withhold the hand-off or the stage move either) and every planned hand-back, hand-off or stage move that never ran because the PR step failed after the push (a failed fetch or push owes nothing — the work never landed), and posts that on the PR/issue too. When the manifest never validated, the report's target is the land job's `pr-number` / `issue-number` inputs (from the event payload — see below), so a refusal reaches the requester |
| `provenance_comment_file` | workflow | posted with `<!-- model-provenance -->` as its first line |
| `review_verdict` | workflow (claude-review.yml, both engines) | `clean` or `suggestions`; needs `pr_number`; accepted only on a land job with **`allow-review`** (claude-review.yml's) and refused on every other caller, so a forged manifest on the dev agent's or a loop's land job cannot post a verdict. `land` posts one of two FIXED bodies — the reviewer's `🔎 Review complete …` marker comment with the `claude-review-summary` / `claude-review-verdict:<value>` markers live — after `comments[]` (which carries the de-fanged review body) and `review_comments[]`, and only when the Post step lost nothing, so the @auto loop never sees a verdict over a review that did not land. The second body posted verbatim besides the hand-back; no agent text reaches it |

`land`'s `refuse-pr` input is for a caller whose agent may not touch pull
requests at all (the triage workflow in the actions repo): the validator then
refuses a manifest carrying `pr` or `handback: true`, since a `pr.open` needs
no push (it adopts or opens a PR for a branch already on origin and labels
it). `refuse-bundle` refuses both as well since 2026-09-22; `refuse-pr`
states the PR-side policy on its own. Callers that open PRs keep the default.

`land`'s `pr-draft` (`"true"`/`"false"`, default `"false"`) and
`pr-assignees` (comma-separated GitHub logins, no spaces, at most ten;
default empty) are the calling workflow's decision about the PR `land` opens
or adopts for `pr.open`, never the agent's, which is why they are inputs and
not manifest keys. `pr-draft` reaches the create only; `pr-assignees` is
added on create and on adopt (`gh pr edit --add-assignee`, idempotent). A
malformed value refuses the landing before anything is pushed. The defaults
leave the PR as `land` has always opened it: ready for review, unassigned.

`emit-landing`'s `withhold` input refuses the run's commits for a reason the
caller states: a HEAD that moved is packaged as if its bundle could not be
written (no bundle, `head_sha` = `start_sha`, the hand-back, hand-off,
thread resolutions and stage dropped) and the reason is appended to
`error` with `fail_run`. The six writing agent jobs pass it when
`qualify-commit-refs` did not report `ok`, so a commit message with a bare
issue reference never lands.

`emit-landing`'s `read-only` input and `land`'s `refuse-bundle` input are the
pair for a caller whose agent never commits (claude-review.yml, whose Claude
reviewer writes its summary, inline comments and verdict to files the review
job turns into `comments[]` + `review`, `review_comments[]` and
`review_verdict`, and whose codex reviewer's structured output becomes
`comments[]` and `review_verdict`): the former
runs no git at all and writes `head_sha` = `start_sha`, `has_bundle` false;
the latter makes the validator refuse any manifest that carries commits,
claims HEAD moved or ships a `commits.bundle` — whatever the agent job
uploaded — so the reviewer's land job cannot become the push channel its own
`contents: read` token denies it. With no push, `branch` is only the pin that
ties the manifest to the run's PR (its live head ref) or, in external mode,
to the `branch-prefix`: the push-side branch rules are off, so a review of a
fork-head PR whose branch is `main` lands (see the `branch` row above).
Because nothing lands there, `refuse-bundle` also refuses every field only a
landed commit or a loop's fix agent owes — `pr`, `replies`,
`resolve_threads`, `handoff_body_file` and `handback: true` — so a forged
review manifest cannot make the land job post the live `@review` (which
would start another review of the same PR, without bound), post the
`auto-handoff` stop marker or resolve a human's review threads (Claude
Security finding 4628439, 2026-09-22).

`land`'s `allow-review` input names the one caller whose manifest may carry
the review fields — `review_verdict`, `comments[].review` and
`review_comments[]` — and claude-review.yml is the only caller that sets it.
Every other land job refuses a manifest carrying any of them: the fields make
`land` post a review as the machine account, byte-identical to the reviewer's
(the fixed verdict body with the loop's live markers, the review-comment
anchor, inline comments), and the compose steps that keep other callers'
manifests free of them run in the agent job, so without this input a forged
manifest on the dev agent's or a loop's PR-run land job could converge the
@auto loop or feed it a fix round with no review having run (Claude Security
finding 4628442, 2026-09-22).

File references: relative, `^[A-Za-z0-9._/-]{1,200}$`, no `..`, no path
component starting with `.` (emit-landing uploads with
`include-hidden-files: false`, so a dot-named file or directory would be
silently dropped from the artifact — the validator refuses the name instead
of reporting a missing file), no symlink anywhere in the path, a regular file
inside the landing directory, under 64 KiB. `manifest.json` itself must be a
regular file under 1 MiB.

Core fields (everything emit-landing sets) **win** over the workflow's
`manifest-extra`: the extra supplies only what the core does not define.

## Using the pair

`pr-number` / `issue-number` go to **both** composites as the **same
expression**, evaluated in the caller's trusted context (the event payload,
or a gate-job output computed before any untrusted code ran): `emit-landing`
copies them into the manifest, and `land`'s validator refuses a manifest
whose numbers differ from its own inputs. That is what ties the landing to
the PR/issue the run is actually for.

Mind the PR-comment shape: on `issue_comment` events for a PR (the
`@claude`-on-a-PR and auto-loop runs) `github.event.pull_request.number` is
**empty** and the PR number is `github.event.issue.number`, so a snippet that
reads only the former passes an empty `pr-number` there, the validator forces
`pr_number: null`, and every manifest with `replies`, `resolve_threads` or
`handback` is refused ("need pr_number"). `github.event.issue.pull_request`
is present in the payload exactly when the issue is a PR — a trusted, API-free
discriminator — so one expression covers `pull_request*`,
`pull_request_review*` and PR-comment events, and its complement yields the
issue number only on a real issue:

```yaml
pr-number: ${{ github.event.pull_request.number || (github.event.issue.pull_request && github.event.issue.number) || '' }}
issue-number: ${{ !github.event.issue.pull_request && github.event.issue.number || '' }}
```

A `workflow_run` event (claude-auto.yml) names no PR in a usable shape
(`workflow_run.pull_requests` is empty for many runs), so there the trusted
value is the **gate job's** API lookup — `gh pr list --head <branch>` run
before any PR code was checked out — passed as `needs.gate.outputs.pr` to
both composites; `pr-head-ref` is the event's head branch, which is what the
gate resolved the PR by. `claude-auto-review.yml` runs on the reviewer's
`issue_comment`, so its trusted number is the caller's `pr_number` input
(`github.event.issue.number`), passed to both composites, and `pr-head-ref`
is the gate's `gh pr view … headRefName` lookup. That workflow is also the
first whose *agent* writes into the manifest: its fix prompt has the agent
compose `replies`, `resolve_threads`, `handback` and `handoff_body_file` in
a `manifest-extra.json` under the landing directory, and a runner step
whitelists and normalizes those four fields into the workflow's
`manifest-extra` before `emit-landing` runs (design/architecture.md →
Landing job, the #83 notes). `claude.yml` (#84) passes the event-payload
expressions above to both composites and the gate job's head-branch read as
`pr-head-ref`; its agent may write only `comments` into
`manifest-extra.json`, and the workflow's composer pins each entry's
`number` to the run's own issue/PR before merging it. Its issue runs are the
first `pr.open` manifests: title, body file, base, labels and issue composed
by the workflow from the tip commit and the gate's label read.

Agent job, last step. It runs git in the workspace, so on the codex path it
is gated on the reclaim step having **succeeded** — `== 'success'`, never
`!= 'failure'`: a reclaim cancelled mid-run must skip every later git call
(AGENTS.md → the codex path). The Claude path has no reclaim step, hence the
path-aware condition (`codexuser` / `codexreclaim` are claude.yml's step ids).
The converted workflows run the step `if: always()` instead and key
`read-only` on the unresolved-merge guard having succeeded (which implies the
reclaim did), so the Surface step's error still ships when the codex path
failed early:

```yaml
      - name: Emit landing manifest
        if: always() && (steps.codexuser.outcome != 'success' || steps.codexreclaim.outcome == 'success')
        uses: meridianlabs-ai/agents/.github/actions/emit-landing@main
        with:
          start-sha: ${{ steps.sync.outputs.start_sha || steps.base.outputs.sha }}
          branch: ${{ steps.sync.outputs.branch || steps.claude.outputs.branch_name }}
          pr-number: ${{ github.event.pull_request.number || (github.event.issue.pull_request && github.event.issue.number) || '' }}
          issue-number: ${{ !github.event.issue.pull_request && github.event.issue.number || '' }}
          manifest-extra: ${{ runner.temp }}/landing-extra.json   # composed by an earlier step
```

Land job (`needs: [gate, agent]`, `if: always()`, a fresh runner, **no
checkout**):

```yaml
      - uses: meridianlabs-ai/agents/.github/actions/land@main
        with:
          token: <the machine account's token — minted by the land job; the agent job never sees it>
          allowed-issue-repos: ${{ github.repository }}
          # The run's start as the GATE read it before the agent job ran (the
          # base tip an issue run branches from, the PR head's live tip a PR
          # run checks out) — never the agent job's own record: a manifest
          # that carries commits must name exactly it as start_sha, or the
          # validator refuses it before the fetch; a land job given none
          # refuses every bundle (finding 4628444, criterion 2). The agent
          # job pins its own start to the same value before the agent runs
          # (claude.yml's Record base SHA, sync-branch's `head-sha`).
          start-sha: ${{ needs.gate.outputs.start_sha }}
          # The same expressions as above: the validator pins the manifest's
          # pr_number / issue_number to them, and they are the trusted
          # fallback target for the final report when the manifest never
          # validated (missing artifact, tampered manifest) — from the EVENT
          # payload, never from the manifest.
          pr-number: ${{ github.event.pull_request.number || (github.event.issue.pull_request && github.event.issue.number) || '' }}
          issue-number: ${{ !github.event.issue.pull_request && github.event.issue.number || '' }}
          # Issue runs have no PR head ref to pin the branch to; the prefix
          # claude-code-action gives issue branches, composed from the
          # trusted issue number, keeps the push off the branches of PRs
          # opened for other issues. Ignored on PR runs.
          branch-prefix: ${{ !github.event.issue.pull_request && github.event.issue.number && format('claude/issue-{0}-', github.event.issue.number) || '' }}
```

(The land job's token is the caller's choice: the real land jobs mint the
machine account's token, `examples/landing-smoke.yml` passes its land job's
own job token. It is kept out of this directory so
`grep -rn 'secrets\.' .github/actions/emit-landing` stays empty — issue
#79's third verification.)

`examples/landing-smoke.yml` is a complete three-job workflow that exercises
the pair on a throwaway branch.
