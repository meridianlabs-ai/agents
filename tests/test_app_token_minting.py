"""Machine-account credentials in this tree, and the retired PAT.

The agent workflows that minted the machine account's token were removed,
and the Marvin credentials left GitHub Actions (decision: Ransom,
2026-12-01). What stays:

- no workflow hardcodes the User's identity in a `git config`;
- no tracked file names the retired PAT.
"""

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"

# Split so this file is not itself a hit for the retired secret's name.
PAT = "MARVIN_" + "TOKEN"


def test_no_workflow_hardcodes_the_user_identity_in_git_config():
    offenders = [str(f.relative_to(ROOT)) for f in WORKFLOWS.glob("*.yml")
                 if re.search(r'git config user\.(name|email) "i-am-marvin', f.read_text())]
    assert offenders == []


def test_no_tracked_file_names_the_retired_pat():
    """The workflows stopped accepting the PAT on 2026-09-18, and a mention
    would claim it is still in use."""
    tracked = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, check=True,
                             capture_output=True).stdout.decode().split("\0")
    # Regular files only: a tracked symlink to a directory is not a text.
    offenders = sorted(path for path in tracked
                       if path and (ROOT / path).is_file()
                       and PAT in (ROOT / path).read_text(errors="replace"))
    assert offenders == []
