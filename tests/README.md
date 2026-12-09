# tests/

The repo's unit tests, run by CI (`.github/workflows/tests.yml`) on every PR
and every push to main. Run them with `uv run python3 -m pytest -n auto`
from the repo root (AGENTS.md → Testing a change).

- `test_ci_workflow.py` — the CI workflow itself (`.github/workflows/tests.yml`):
  the full suite on every PR and push to main with no path filter, a
  read-only token, no `secrets.` reference, no `pull_request_target`, every
  checkout with `persist-credentials: false`, actions pinned by SHA and
  nothing that could start an agent.
- `test_app_token_minting.py` — no workflow hardcodes the machine
  account's User identity in a `git config`, and no tracked file names the
  retired PAT.
