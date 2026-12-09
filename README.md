# agents

This repository's CI and a few design docs. Agent work runs from
maintainers' workstations; the GitHub Actions agent workflows, the composite
actions they used and the Atlas sync were removed (decision: Ransom,
2026-12-01). The Dependabot merge job moved to
[meridianlabs-ai/actions](https://github.com/meridianlabs-ai/actions).

## Layout

- `.github/workflows/tests.yml` — this repository's CI: the unit tests in
  `tests/`.
- `design/` — design docs.

## Maintainers

- [SECURITY.md](SECURITY.md) — how to report a vulnerability.
- [THREAT_MODEL.md](THREAT_MODEL.md) — the trust boundaries of the
  workflows here.
- [design/architecture.md](design/architecture.md) — what this repository
  runs, the inspect_ai fork and the Claude GitHub App.
- [AGENTS.md](AGENTS.md) / [CLAUDE.md](CLAUDE.md) — instructions for agents
  making changes in this repo.
