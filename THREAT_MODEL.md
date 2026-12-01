# Threat model

The trust boundaries, guarantees and by-design decisions of the workflows in
this repository. To report a vulnerability, see [SECURITY.md](SECURITY.md).

## Trust boundaries

Untrusted: the content of any pull request and every fork head; the text of
issues and comments; the content of Dependabot's PRs in the repositories
the merge job serves, beyond the facts it checks.

Trusted: the default branches of Meridian repositories and upstream `main`
of `UKGovernmentBEIS/inspect_ai`; the GitHub App
`meridian-dependabot-merger`; accounts with write access.

## Guarantees

Each holds on `main`. The test named with each checks what the workflow
text and the script show; an environment's branch policy is a repository
setting.

- `tests.yml` holds no secret: a read-only job token, no `secrets.`
  reference, no `id-token`, never `pull_request_target`, and a checkout that
  persists no credential. A PR's code runs only with that token
  (`tests/test_ci_workflow.py`).
- The merge job's App key is a secret of the `dependabot-merger`
  environment, which only `main` may use, and it is the job's only secret.
  A run on any other branch cannot read it (`tests/test_dependabot_merge.py`).
- The merge job approves and merges only what the policy in
  `.github/dependabot-merge-policy.yml` allows, pinned to the head commit
  it checked. It merges only once the repository's required checks pass,
  itself or through auto-merge. Its rules are in
  [design/dependabot-merge.md](design/dependabot-merge.md)
  (`tests/test_dependabot_merge.py`).

## By design, not a finding

- The merge job's App has no Workflows permission, so it cannot merge a
  change under `.github/workflows/`, and the policy leaves out GitHub
  Actions updates.
- The App is never installed on this repository: the job would then merge
  bumps of the code it runs with its own token.
- The Claude GitHub App is installed on the repositories Claude Security
  scans and is not suspended between scans (decision: Ransom, 2026-12-01).
  While it is installed, any job there with `id-token: write` can mint its
  token, which has Workflows write. No workflow here requests
  `id-token: write`. `claude[bot]` is trusted nowhere
  ([design/architecture.md](design/architecture.md) → The Claude GitHub
  App).

## Adding or changing a workflow

The rules are in [AGENTS.md](AGENTS.md) → Adding or changing a workflow.
