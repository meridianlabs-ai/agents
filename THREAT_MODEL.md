# Threat model

The trust boundaries, guarantees and by-design decisions of the workflows in
this repository. To report a vulnerability, see [SECURITY.md](SECURITY.md).

## Trust boundaries

Untrusted: the content of any pull request and every fork head; the text of
issues and comments.

Trusted: the default branches of Meridian repositories and upstream `main`
of `UKGovernmentBEIS/inspect_ai`; accounts with write access.

## Guarantees

Each holds on `main`. The test named with each checks what the workflow
text shows.

- `tests.yml` holds no secret: a read-only job token, no `secrets.`
  reference, no `id-token`, never `pull_request_target`, and a checkout that
  persists no credential. A PR's code runs only with that token
  (`tests/test_ci_workflow.py`).

## By design, not a finding

- The Claude GitHub App is installed on the repositories Claude Security
  scans and is not suspended between scans (decision: Ransom, 2026-12-01).
  While it is installed, any job there with `id-token: write` can mint its
  token, which has Workflows write. No workflow here requests
  `id-token: write`. `claude[bot]` is trusted nowhere
  ([design/architecture.md](design/architecture.md) → The Claude GitHub
  App).

## Adding or changing a workflow

The rules are in [AGENTS.md](AGENTS.md) → Adding or changing a workflow.
