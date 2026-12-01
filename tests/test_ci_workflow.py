"""The repo's own CI workflow (.github/workflows/tests.yml) and the canary
step that stages the caller fixtures.

tests.yml runs this suite on every PR and push to main with no secrets: a
read-only job token, no `secrets.` reference, no `pull_request_target`, a
checkout that persists no credential (AGENTS.md → No git credential is ever
written to the workspace), and nothing that could start an agent. The
dogfood stubs that watched it were removed with the agent workflows they
called (decision: Ransom, 2026-12-01).
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"
TESTS_YML = WORKFLOWS / "tests.yml"


def code_lines(text):
    return [line for line in text.splitlines() if line.strip() and not line.lstrip().startswith("#")]


def top_level_block(text, key):
    """The lines of the top-level `key:` block, comments dropped."""
    lines = code_lines(text)
    start = lines.index(f"{key}:")
    block = []
    for line in lines[start + 1:]:
        if not line.startswith(" "):
            break
        block.append(line)
    return block


def test_tests_workflow_runs_the_suite_on_every_pr_and_push_to_main():
    text = TESTS_YML.read_text()
    # no path filter and no other event: the full suite on every PR and on
    # every push to main
    assert top_level_block(text, "on") == [
        "  pull_request:",
        "  push:",
        "    branches: [main]",
    ]
    # the command tests/README.md and AGENTS.md document
    assert "      - run: uv run --no-sync python3 -m pytest -n auto" in code_lines(text)


def test_tests_workflow_holds_no_secret_and_a_read_only_token():
    text = TESTS_YML.read_text()
    code = "\n".join(code_lines(text))
    assert top_level_block(text, "permissions") == ["  contents: read"]
    # no job widens the token
    assert code.count("permissions:") == 1
    assert "write" not in code
    assert "secrets." not in code and "secrets:" not in code
    assert "pull_request_target" not in code
    assert "id-token" not in code


def test_tests_workflow_checkouts_persist_no_credential():
    lines = code_lines(TESTS_YML.read_text())
    checkouts = [i for i, line in enumerate(lines) if "uses: actions/checkout@" in line]
    assert checkouts
    for i in checkouts:
        assert lines[i + 1:i + 3] == ["        with:", "          persist-credentials: false"]


def test_tests_workflow_pins_actions_by_sha_and_starts_no_agent():
    code = code_lines(TESTS_YML.read_text())
    uses = [line.split("uses:", 1)[1].strip() for line in code if "uses:" in line]
    assert uses
    # pinned the way the other workflows pin: a third-party action at a
    # commit SHA with its version in a comment, never a branch; nothing from
    # this repo, so no reusable agent workflow and no composite runs
    for ref in uses:
        assert re.fullmatch(r"(actions/[a-z-]+|astral-sh/setup-uv)@[0-9a-f]{40} # v\S+", ref), ref
    assert not [line for line in code if re.search(r"\bgh\b|@claude|@review|@auto", line)]


def stage_fixture_script() -> str:
    """The run: body of engine-isolation-canary.yml's "Stage the fixture"."""
    lines = (WORKFLOWS / "engine-isolation-canary.yml").read_text().splitlines()
    i = lines.index("      - name: Stage the fixture")
    j = lines.index("        run: |", i)
    body = []
    for line in lines[j + 1:]:
        if line and not line.startswith("          "):
            break
        body.append(line[10:])
    return "\n".join(body) + "\n"


def test_caller_fixtures_are_staged_without_this_repositorys_manifests(tmp_path):
    # This repository has a pyproject.toml and uv.lock for its test tools; the
    # caller-recipes canary overlays each fixture on the checkout, so a
    # fixture without one must not inherit it (ts-mono-like checks it has no
    # pyproject.toml; inspect-ai-like brings no uv.lock).
    import shutil
    import subprocess

    shutil.copytree(ROOT / "tests" / "fixtures" / "callers", tmp_path / "tests" / "fixtures" / "callers")
    # The step hashes the staged lockfile; a stand-in keeps this portable
    # (macOS has no sha256sum).
    bins = tmp_path / "bin"
    bins.mkdir()
    (bins / "sha256sum").write_text("#!/bin/sh\necho hash\n")
    (bins / "sha256sum").chmod(0o755)
    for fixture, expected in (("ts-mono-like", set()), ("inspect-ai-like", {"pyproject.toml"})):
        ws = tmp_path / fixture
        shutil.copytree(tmp_path / "tests", ws / "tests")
        (ws / "pyproject.toml").write_text("[project]\nname = 'meridian-agents'\n")
        (ws / "uv.lock").write_text("version = 1\n")
        out = tmp_path / f"{fixture}.out"
        subprocess.run(["bash", "-c", stage_fixture_script()], cwd=ws, check=True, capture_output=True,
                       env={"PATH": f"{bins}:/usr/bin:/bin", "FIXTURE": fixture, "GITHUB_OUTPUT": str(out)})
        assert {f for f in ("pyproject.toml", "uv.lock") if (ws / f).exists()} == expected, fixture
        if expected:
            assert "meridian-agents" not in (ws / "pyproject.toml").read_text(), fixture
