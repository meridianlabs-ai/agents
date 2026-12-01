# Security

## Reporting a vulnerability

Use GitHub's private vulnerability reporting on this repository:
[Report a vulnerability](https://github.com/meridianlabs-ai/agents/security/advisories/new)
(enabled 2026-09-18). Never open a public issue or pull request for a
security problem: this repository is public, and its Dependabot merge job
approves and merges PRs in other Meridian repositories, so a public report
is a public exploit window.

Include what you can of: the workflow or script involved; the event or
trigger that reaches it; what an attacker controls (a PR head, a comment, a
Dependabot PR); the write or credential it reaches; and a run link if you
have one. Do not include a live token. A maintainer acknowledges the report
in the advisory thread, confirms or disputes it against `main`, and fixes it
through a pull request from a maintainer's machine. Disclosure is
coordinated with you in the same thread.

## What this repository is

The Dependabot merge job, this repository's CI and design docs. The agent
workflows and the composite actions they used were removed on 2026-12-01.

## The Claude GitHub App

The Claude GitHub App is installed only on the repositories Claude Security
scans. Since 2026-12-01 it is no longer kept suspended between scans.
Nothing acts as `claude[bot]`: the scanner only reads. A push, comment,
label, review or pull request by `claude[bot]` is unexpected; report it as
above.

## Threat model

The trust boundaries, the guarantees and what is by design, not a finding,
are in [THREAT_MODEL.md](THREAT_MODEL.md).
