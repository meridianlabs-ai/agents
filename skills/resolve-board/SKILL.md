---
name: resolve-board
description: Bring the Atlas board's issue↔PR chips current — run the local link-upstream-chips sweep (clickable issue↔PR chips). Use when the board's chips look stale or after a batch of agent/upstream activity.
---

# Resolve the Atlas board

Runs the chip sweep on demand (chips only land when the local sweep runs).
It is idempotent, so running it at any time is safe. It runs the sweep
and handles no outsider text; the other skills' rules are in
[the skills' trust model](../THREAT_MODEL.md).

This skill used to dispatch the hourly Atlas sync workflow first. That
workflow was removed (decision: Ransom, 2026-12-01), so the board's
upstream state is no longer synced automatically.

Set `SKILL_DIR` to the absolute directory containing this loaded `SKILL.md`. Resolve symlinks to find the agents checkout:

```sh
AGENTS=$(dirname "$(dirname "$(realpath "$SKILL_DIR")")")
```

## Step 1 — run the chip sweep

```sh
cd "$AGENTS/scripts/link-upstream-chips" && node index.mjs
```

- Links every pending chip: External proxies ↔ upstream PRs, and fork agent
  PRs (`claude/issue-N-*`) ↔ their issues (whose `Fixes` refs are inert on the
  fork — non-default base branch).
- If it exits with "Not signed in", the ~2-week browser session expired: run
  `node index.mjs --login`, let the user complete the GitHub sign-in in the
  window that opens, then rerun the sweep.
- `FAILED`/`WRONG LINK` lines need eyes — the script never clicks a
  non-matching result, so failures mean the Development-panel markup changed
  (`--headed` to debug) or a genuinely missing search result.

## Step 2 — report

One short summary: chips linked (or "none pending"), plus anything needing
the user (expired login, WRONG LINK).
