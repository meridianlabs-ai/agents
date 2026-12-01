"""Machine-account credentials in this tree, and the retired PAT.

The reusable agent workflows that minted the GitHub App's token in their
gate and land jobs were removed, and the Marvin credentials are leaving
GitHub Actions (decision: Ransom, 2026-12-01). What stays:

- the landing smoke example (examples/landing-smoke.yml), which exercises
  the kept `emit-landing` and `land` composites, needs no secret: its land
  job writes with its own job token, and only that job has write scopes;
- no workflow or composite hardcodes the User's identity in a `git config`;
- no tracked file outside `design/` (history) names the retired PAT.

The text helpers below (`jobs`, `steps`, `code_lines`) are shared with the
other structural checks. PyYAML is not a test dependency.
"""

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"
EXAMPLES = ROOT / "examples"

# Split so this file is not itself a hit for the retired secret's name.
PAT = "MARVIN_" + "TOKEN"


def jobs(text: str) -> dict:
    """Top-level jobs of a workflow, by name, as the text of each job block
    (from its `  <name>:` line to the next top-level job)."""
    body = text[text.index("\njobs:\n") + len("\njobs:\n"):]
    starts = [(m.start(), m.group(1)) for m in re.finditer(r"^  ([a-z_-]+):$", body, re.M)]
    return {name: body[s:(starts[i + 1][0] if i + 1 < len(starts) else len(body))]
            for i, (s, name) in enumerate(starts)}


def code_lines(block: str) -> list:
    """The block without comment lines (a comment may quote an expression)."""
    return [line for line in block.splitlines() if not line.lstrip().startswith("#")]


def steps(job: str) -> list:
    """The job's steps, as text blocks, in order."""
    body = job[job.index("    steps:\n") + len("    steps:\n"):]
    starts = [m.start() for m in re.finditer(r"^      - ", body, re.M)]
    return [body[s:(starts[i + 1] if i + 1 < len(starts) else len(body))] for i, s in enumerate(starts)]


def workflow(name: str) -> str:
    return (WORKFLOWS / name).read_text()


# --- the remaining checks ----------------------------------------------------


def test_no_workflow_or_composite_hardcodes_the_user_identity_in_git_config():
    files = list(WORKFLOWS.glob("*.yml")) + list((ROOT / ".github" / "actions").glob("*/action.yml"))
    offenders = [str(f.relative_to(ROOT)) for f in files
                 if re.search(r'git config user\.(name|email) "i-am-marvin', f.read_text())]
    assert offenders == []


def test_landing_smoke_runs_on_job_tokens_with_writes_only_in_land():
    text = (EXAMPLES / "landing-smoke.yml").read_text()
    assert not [line for line in code_lines(text) if "secrets." in line]
    assert "create-github-app-token" not in text
    top = text[:text.index("\njobs:\n")]
    assert "permissions:\n  contents: read\n  issues: read\n  pull-requests: read\n" in top
    by_name = jobs(text)
    land = by_name["land"]
    assert ("    permissions:\n      contents: write\n      issues: write\n"
            "      pull-requests: write\n") in land
    assert "          token: ${{ github.token }}\n" in land
    # The stand-in agent job and the gate keep the read-only default.
    for name in ("gate", "agent"):
        assert "    permissions:" not in by_name[name], name


def test_the_retired_pat_is_named_only_by_design_history():
    """No tracked file outside design/ names the PAT: the workflows stopped
    accepting it on 2026-09-18, and a mention anywhere else would claim it is
    still in use. design/ keeps the history (the transition and the
    retirement itself)."""
    tracked = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, check=True,
                             capture_output=True).stdout.decode().split("\0")
    # Regular files only: a tracked symlink to a directory is not a text.
    offenders = sorted(path for path in tracked
                       if path and not path.startswith("design/") and (ROOT / path).is_file()
                       and PAT in (ROOT / path).read_text(errors="replace"))
    assert offenders == []
