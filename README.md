# agents

Shared agent infrastructure for Meridian repos: composite actions that other
repositories' workflows call, the Dependabot merge job, the hosted canaries
that check the composites, local skills, and design docs.

The GitHub Actions agent workflows (`@claude`, `@review`, `@auto`), their
caller stubs and the hourly Atlas sync were removed from this repository
(decision: Ransom, 2026-12-01). Agent work now runs from maintainers'
workstations. The design docs under `design/` still describe those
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
- `skills/` — local maintainer skills (below).
- `scripts/link-upstream-chips/` — the local issue↔PR chip sweep.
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

## Local skills

`skills/` holds the six shared skills. Both `.agents/skills` and `.claude/skills` link to it, so Codex and Claude Code discover the same files when working in this repo. Use `$skill-name` in Codex or `/skill-name` in Claude Code.

The skills act with your `gh` login on text and branches outsiders control. [skills/THREAT_MODEL.md](skills/THREAT_MODEL.md) says what they trust and the rules they follow. `skills/lib/` holds the helpers the skills' scripts share; it is not a skill and needs no link. The scripts find it through their real path, so link whole skill directories as below rather than copying them.

For use from other repos, link each desired skill into both user skill directories. For example, from this checkout:

```sh
mkdir -p ~/.agents/skills ~/.claude/skills
ln -s "$PWD/skills/checkout" ~/.agents/skills/checkout
ln -s "$PWD/skills/checkout" ~/.claude/skills/checkout
```

Run each `ln` command only when that destination name is absent. Preserve existing links and directories from other sources. Both links must point at the same stable checkout.

## Maintainers

- [SECURITY.md](SECURITY.md) — how to report a vulnerability.
- [THREAT_MODEL.md](THREAT_MODEL.md) and
  [design/credential-separation.md](design/credential-separation.md) — the
  trust boundaries of the gate/agent/land pattern the composites implement.
- [design/architecture.md](design/architecture.md) — the rationale and
  history behind the design.
- [AGENTS.md](AGENTS.md) / [CLAUDE.md](CLAUDE.md) — instructions for agents
  making changes in this repo.
