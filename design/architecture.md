# Architecture

What this repository runs, and two pieces of Meridian's GitHub setup that
the rest of the org relies on: the inspect_ai fork and the Claude GitHub
App.

## This repository

Agent work runs from maintainers' workstations, not from GitHub Actions
(decision: Ransom, 2026-12-01). No workflow here runs an agent or holds a
model credential. Two workflows remain:

- `dependabot-merge.yml`, the hourly Dependabot merge job, acting as the
  GitHub App `meridian-dependabot-merger`
  ([dependabot-merge.md](dependabot-merge.md)).
- `tests.yml`, this repository's CI: the unit tests, with a read-only token
  and no secrets.

## The inspect_ai fork

Meridian cannot add workflows or secrets to `UKGovernmentBEIS/inspect_ai`,
so its automation runs on the fork, `meridianlabs-ai/inspect_ai`. Work
branches are pushed to the fork, and their PRs are opened upstream.

### Branch layout: `main` pristine, `meridian` default

Event and scheduled workflows fire only from the default branch. If the
default branch were a mirror of upstream `main`, adding workflows to it
would make it diverge from upstream and put Meridian's files into every
branch cut from it. So the fork has two branches:

- `main` is a byte-pristine mirror of upstream `main`. Work branches are
  cut from it, so their diff against it is what upstream sees.
- `meridian` is the default branch: `main` plus the Meridian-only
  workflows.

The delta branch is named for who owns it, not for what it holds today.

### Keeping the fork in sync

`sync-upstream.yml`, on `meridian`, runs hourly and on dispatch: it
fast-forwards `main` to upstream `main` and merges upstream into
`meridian`. A conflict fails the run for a person to resolve. The
workflow's header describes its identity and credentials.

Two rulesets guard both branches. "Sync branch integrity" blocks deletion
and force-push; "Sync branch updates" also blocks updates, so a PR into the
mirror cannot be merged by accident. Repository admins may bypass both;
the sync's App may bypass the second.

## The Claude GitHub App

Claude Security's hosted scanner needs the Claude GitHub App to read a
repository, so the App is installed only on the repositories Claude
Security scans (decision: Ransom, 2026-10-05). It is no longer suspended
between scans (decision: Ransom, 2026-12-01).

While the installation is active, any job on a selected repository that
has `id-token: write` can exchange its OIDC token at Anthropic's endpoint
for an installation token. GitHub cannot limit which audiences a job
requests, and the exchange checks only that the OIDC `actor` has write
access. The App's permissions include Contents, Pull requests and
Workflows, all read and write. So on those repositories, a job that runs
untrusted code must not have `id-token: write`.

`claude[bot]` is trusted nowhere. The scanner only reads, so any push,
comment, label, review or PR by `claude[bot]` is unexpected.
