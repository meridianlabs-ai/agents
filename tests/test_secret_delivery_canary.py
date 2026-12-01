"""The engine-isolation canary's own shape (Claude Security finding 4629153).

The canary's `probe` job (engine-isolation-canary-reusable.yml) measures,
with synthetic sentinels only, which secrets GitHub delivers to which job of
a called workflow. Its pipeline probe and the Claude App token-exchange
probe were removed with the agent workflows they stood in for (decision:
Ransom, 2026-12-01). These checks hold what is left:

- the canary reads no secret but the two sentinels, and never
  `secrets: inherit`;
- it runs daily (off the hour) as well as on its push paths and by hand;
- it skips every job, by one job-level condition and no other, when
  Dependabot triggered the run (its runs get no sentinels).

Run with `python3 -m pytest` from the repo root.
"""

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_app_token_minting import code_lines, jobs, workflow  # noqa: E402

CANARY = "engine-isolation-canary.yml"


def secret_refs(block: str) -> set:
    return set(re.findall(r"secrets\.([A-Za-z0-9_]+)", "\n".join(code_lines(block))))


def test_the_canary_reads_the_sentinels_only():
    assert secret_refs(workflow(CANARY)) == {"CANARY_SENTINEL_A", "CANARY_SENTINEL_B"}
    assert "secrets: inherit" not in "\n".join(code_lines(workflow(CANARY)))


def test_the_canary_runs_daily_as_well_as_on_push_and_by_hand():
    # Per-job delivery is measured platform behaviour, not a contract, and no
    # push here would reveal a change in it (decision: Ransom, 2026-09-23).
    text = workflow(CANARY)
    on = text[text.index("\non:\n"):text.index("\npermissions:\n")]
    assert "\n  workflow_dispatch:\n" in on
    assert "\n  push:\n    paths:\n" in on
    cron = re.findall(r'^    - cron: "([^"]+)"', on, re.M)
    assert len(cron) == 1
    minute, hour, dom, month, dow = cron[0].split()
    assert minute.isdigit() and minute != "0", "off the top of the hour"
    assert hour.isdigit() and (dom, month, dow) == ("*", "*", "*"), "once a day"


def test_the_canary_skips_every_job_for_dependabot_and_only_for_dependabot():
    # A run Dependabot triggers gets Dependabot's secrets, not the sentinels,
    # and codex-action refuses its actor, so every job is skipped for it
    # (run 41790251511). No other condition may gate a job: every other
    # actor and event runs every check.
    conditions = {name: [line for line in code_lines(block) if line.startswith("    if: ")]
                  for name, block in jobs(workflow(CANARY)).items()}
    assert conditions and all(c == ["    if: github.actor != 'dependabot[bot]'"]
                              for c in conditions.values()), conditions
