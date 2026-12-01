"""The run's trusted start (Claude Security finding 4628444, criterion 2).

The land job fetches a bundle's `start_sha` from origin by SHA, and origin
serves every reachable commit that way: a fork PR's head under `refs/pull/`,
an old base commit. Until this pin the value came from the manifest — the
agent job's word — so a forged manifest could have the landing build on
history the run never began from. Now each caller's GATE reads the run's
start from the API before the agent job runs (the base tip an issue run
branches from; the PR head's live tip a PR run checks out), the agent job
pins its own start to that value before the agent starts, and the land job
passes the same value to the validator as `start-sha`, which refuses a
manifest carrying commits under any other `start_sha` — before the fetch
step runs. So the checkout, the manifest and the push agree on one revision,
and an honest run always matches.

Tested here, against local repos and the real scripts lifted from the
actions and workflows (text extraction; PyYAML is not a test dependency):

- the validator refuses the two forged manifests the finding describes (a
  bundle built on a fork PR's head; one built on an old base commit), each
  of which the fetch step alone would have accepted — shown by fetching
  that SHA from the local origin into an empty repo, as the land job does;
  an honest run from the gate's tip validates and lands; a run that pushes
  nothing is not held to the pin (the callers' `github.sha` placeholder);
- the wiring: the landing smoke example pins its land step to its gate's
  read like a real caller, and the land composite hands the input to the
  validator, which runs before the fetch.

The checks on the removed agent workflows' gates, their `sync-branch`
composite and their land steps went with them (decision: Ransom,
2026-12-01).
"""

import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
VALIDATOR = ROOT / ".github" / "scripts" / "validate_manifest.py"
LAND = ROOT / ".github" / "actions" / "land" / "action.yml"

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_land_helpers import git, run_emit_landing, sh, step_block  # noqa: E402

BRANCH = "claude/issue-79-fix"


# --- the validator, against forged manifests over a local origin --------------


@pytest.fixture
def origin(tmp_path):
    """A local origin whose `main` is at B1 (B0 then "base advanced"), with a
    fork PR's head F — a child of B0 on no branch — reachable only under
    refs/pull/7/head, as GitHub keeps fork heads; plus a clone."""
    bare = tmp_path / "origin.git"
    work = tmp_path / "work"
    git("init", "-q", "--bare", str(bare), cwd=tmp_path)
    git("init", "-q", "-b", "main", str(work), cwd=tmp_path)
    git("config", "user.email", "a@b", cwd=work)
    git("config", "user.name", "a", cwd=work)
    (work / "f").write_text("1\n")
    git("add", "f", cwd=work)
    git("commit", "-qm", "B0", cwd=work)
    b0 = git("rev-parse", "HEAD", cwd=work).stdout.strip()
    git("remote", "add", "origin", str(bare), cwd=work)
    git("push", "-q", "origin", "main", cwd=work)
    git("checkout", "-qb", "fork", cwd=work)
    (work / "fork.txt").write_text("from a fork\n")
    git("add", "fork.txt", cwd=work)
    git("commit", "-qm", "F: the fork PR's head", cwd=work)
    f = git("rev-parse", "HEAD", cwd=work).stdout.strip()
    git("push", "-q", "origin", "fork:refs/pull/7/head", cwd=work)
    git("checkout", "-q", "main", cwd=work)
    git("branch", "-qD", "fork", cwd=work)
    (work / "f").write_text("2\n")
    git("commit", "-qam", "B1: base advanced", cwd=work)
    b1 = git("rev-parse", "HEAD", cwd=work).stdout.strip()
    git("push", "-q", "origin", "main", cwd=work)
    assert git("ls-remote", "--heads", str(bare), cwd=tmp_path).stdout.count("\n") == 1   # main only
    return {"bare": bare, "work": work, "b0": b0, "b1": b1, "f": f, "tmp": tmp_path}


def agent_run(o, start, *, commits=1):
    """The agent job: a branch cut at START with COMMITS on it, then the
    emit-landing step over it (its real script). Returns the landing dir."""
    work = o["work"]
    git("checkout", "-qB", BRANCH, start, cwd=work)
    for i in range(commits):
        (work / "agent.txt").write_text(f"agent {i}\n")
        git("add", "agent.txt", cwd=work)
        git("commit", "-qm", f"agent change {i}", cwd=work)
    r, landing, _ = run_emit_landing(o["tmp"], cwd=work, read_only=False, start_sha=start,
                                     branch=BRANCH, pr_number="", issue_number="79")
    assert r.returncode == 0, r.stderr
    manifest = json.loads((landing / "manifest.json").read_text())
    assert manifest["start_sha"] == start
    assert manifest["has_bundle"] == (commits > 0)
    return landing


def validate(landing, *, start_sha):
    """The land composite's validate step, as the composite calls the script
    on an issue run (branch-prefix, no PR), with its `start-sha` input."""
    return sh(sys.executable, str(VALIDATOR), "--dir", str(landing), "--repo", "meridianlabs-ai/agents",
              "--run-id", "123", "--default-branch", "main", "--refused-branches", "main",
              "--allowed-issue-repos", "", "--pr-head-ref", "", "--start-sha", start_sha,
              "--event-pr-number", "", "--event-issue-number", "79", "--branch-prefix", "claude/issue-79-",
              check=False)


def fetch_alone_accepts(o, sha) -> bool:
    """What the fetch step would do with a start SHA, on its own: fetch it
    from origin by SHA into an empty bare repo."""
    repo = o["tmp"] / f"landing-repo-{sha[:7]}"
    git("init", "-q", "--bare", str(repo), cwd=o["tmp"])
    return git("fetch", "--quiet", "--no-tags", str(o["bare"]), sha, cwd=repo, check=False).returncode == 0


def test_a_bundle_built_on_a_fork_prs_head_is_refused_before_the_fetch(origin):
    o = origin
    landing = agent_run(o, o["f"])
    # The fetch step alone would have taken it: the fork head is reachable
    # on origin, on no branch.
    assert fetch_alone_accepts(o, o["f"])
    r = validate(landing, start_sha=o["b1"])
    assert r.returncode == 1
    assert f"manifest violation: manifest: start_sha {o['f']} is not the run's start the caller's trusted context recorded ({o['b1']}); refusing the bundle" in r.stdout
    assert "manifest ok." not in r.stdout


def test_a_bundle_built_on_an_old_base_commit_is_refused_before_the_fetch(origin):
    o = origin
    landing = agent_run(o, o["b0"])
    assert fetch_alone_accepts(o, o["b0"])
    r = validate(landing, start_sha=o["b1"])
    assert r.returncode == 1
    assert f"start_sha {o['b0']} is not the run's start" in r.stdout


def test_a_land_job_without_a_trusted_start_refuses_every_bundle(origin):
    o = origin
    landing = agent_run(o, o["b1"])   # even an honest one
    r = validate(landing, start_sha="")
    assert r.returncode == 1
    assert "carries commits but this land job was given no trusted start SHA (--start-sha); refusing the bundle" in r.stdout


def test_an_honest_run_from_the_gates_tip_validates_and_lands(origin):
    o = origin
    landing = agent_run(o, o["b1"], commits=2)
    r = validate(landing, start_sha=o["b1"])
    assert r.returncode == 0, r.stdout
    assert "manifest ok." in r.stdout
    # ...and the fetch step's sequence lands exactly the bundle above it.
    manifest = json.loads((landing / "manifest.json").read_text())
    repo = o["tmp"] / "landing-repo"
    git("init", "-q", "--bare", str(repo), cwd=o["tmp"])
    git("fetch", "--quiet", "--no-tags", str(o["bare"]), o["b1"], cwd=repo)
    git("bundle", "verify", "--quiet", str(landing / "commits.bundle"), cwd=repo)
    git("fetch", "--quiet", "--no-tags", str(landing / "commits.bundle"), "HEAD", cwd=repo)
    assert git("rev-parse", "FETCH_HEAD", cwd=repo).stdout.strip() == manifest["head_sha"]
    git("merge-base", "--is-ancestor", o["b1"], manifest["head_sha"], cwd=repo)
    assert git("rev-list", "--count", f"{o['b1']}..{manifest['head_sha']}", cwd=repo).stdout.strip() == "2"


def test_a_run_that_pushes_nothing_is_not_held_to_the_start(origin):
    # The callers fall back to `github.sha` as start-sha when their own
    # start step failed, so the manifest carrying that error still lands;
    # nothing is pushed, so the value is never compared.
    o = origin
    landing = agent_run(o, o["b0"], commits=0)
    for trusted in ("", o["b1"]):
        r = validate(landing, start_sha=trusted)
        assert r.returncode == 0, r.stdout


# --- the wiring ------------------------------------------------------------------------


def test_the_landing_smoke_example_is_pinned_like_a_real_caller():
    # The copyable three-job example (review round 1, B1): its gate records
    # the start, its agent job's checkout must agree with it, its land job
    # passes it — the shape every direct `land@main` caller needs.
    text = (ROOT / "examples" / "landing-smoke.yml").read_text()
    assert "      start: ${{ steps.start.outputs.sha }}\n" in text
    assert "START: ${{ needs.gate.outputs.start }}" in step_block(text, "base")
    assert '[ "$sha" = "$START" ]' in step_block(text, "base")
    land = step_block(text, "land")
    assert "start-sha: ${{ needs.gate.outputs.start }}" in land
    assert "    needs: [gate, agent]\n" in text
    readme = (ROOT / ".github" / "actions" / "emit-landing" / "README.md").read_text()
    assert "          start-sha: ${{ needs.gate.outputs.start_sha }}\n" in readme


def test_land_hands_the_start_to_the_validator_before_the_fetch():
    text = LAND.read_text()
    validate_step = step_block(text, "validate", indent=4)
    assert "        START_SHA: ${{ inputs.start-sha }}\n" in validate_step
    assert '--start-sha "$START_SHA"' in validate_step
    # Validate, then plan (the manifest's fields, read only after it
    # passed), then the fetch — which reads start_sha from the plan step.
    order = [text.index(f"    - id: {s}\n") for s in ("validate", "plan", "fetch")]
    assert order == sorted(order)
    fetch = step_block(text, "fetch", indent=4)
    assert "START_SHA: ${{ steps.plan.outputs.start_sha }}" in fetch
    assert "inputs.start-sha" not in fetch
    # The input exists and defaults to empty (fail closed on a bundle).
    idx = text.index("  start-sha:\n")
    block = text[idx:re.compile(r"\n  \S").search(text, idx + 1).start()]      # up to the next input
    assert '    default: ""' in block and "required: false" in block
