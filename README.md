# agents

Shared agent infrastructure for Meridian repos: composite actions that other
repositories' workflows call, the Dependabot merge job, the hosted canaries
that check the composites, and design docs.

The GitHub Actions agent workflows (`@claude`, `@review`, `@auto`), their
caller stubs, the hourly Atlas sync and the local skills that depended on
it were removed from this repository (decision: Ransom, 2026-12-01). Agent
work now runs from maintainers' workstations. The design docs under `design/` still describe those
workflows; read them as history.

## Layout

- `.github/actions/` — composite actions, called fully qualified
  (`meridianlabs-ai/agents/.github/actions/<name>@main`) by workflows in
  other repositories. See [Composite actions still in use](#composite-actions-still-in-use).
- `.github/workflows/dependabot-merge.yml` — the hourly Dependabot merge job
  ([design/dependabot-merge.md](design/dependabot-merge.md)).
- `.github/workflows/tests.yml` — this repository's CI: the unit tests in
  `tests/`.
- `.github/workflows/engine-isolation-canary.yml`, `codex-path-smoke.yml`,
  `root-boundary-smoke.yml`, `cache-mode-canary.yml` — hosted checks of the
  composites and of the platform behaviour they rely on.
- `examples/landing-smoke.yml` — a smoke test for the `emit-landing` and
  `land` composites, copied to a branch to run.
- `design/` — design rationale and history.

## Composite actions still in use

Four workflows in other repositories still run on GitHub and call these
composites at `@main`:

- `meridianlabs-ai/actions`: `inspect-ai-ci-perf.yml` and
  `triage-test-failures.yml`
- `meridianlabs-ai/inspect_flow`: `inspect-update.yml`
- `meridianlabs-ai/ts-mono`: `dependabot-fix.yml`

They use `assert-no-persisted-credential`, `create-codex-user`,
`provision-fallback`, `claude-agent-launcher`, `reclaim-codex-workspace`,
`import-codex-final`, `model-provenance`, `emit-landing` and `land`, which
in turn use `assert-runner-only-path`, `post-pr-comment` and `set-stage`.
A change merged here reaches those workflows on their next run. The
composites will be removed once those workflows are replaced.

## Maintainers

- [SECURITY.md](SECURITY.md) — how to report a vulnerability.
- [THREAT_MODEL.md](THREAT_MODEL.md) and
  [design/credential-separation.md](design/credential-separation.md) — the
  trust boundaries of the gate/agent/land pattern the composites implement.
- [design/architecture.md](design/architecture.md) — the rationale and
  history behind the design.
- [AGENTS.md](AGENTS.md) / [CLAUDE.md](CLAUDE.md) — instructions for agents
  making changes in this repo.
