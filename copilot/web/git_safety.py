"""Git settings for repository reads and knowledge hub writes (MEETONTRACK-309)."""
from __future__ import annotations

import os
import subprocess


def untrusted_git(repo) -> tuple[list[str], dict]:
    """argv prefix and env for git in a repository whose .git/config is not ours (MEETONTRACK-129).

    Its fsmonitor, hooks, external diff and every filter/diff/merge driver command it defines (in
    .git/config, config.worktree or anything they include) are blanked on the command line, which wins
    over repository config, and submodules (whose own config is not enumerated) are never entered, so
    reading status runs none of them. Callers also pass --ignore-submodules=all to status/diff.
    Same rule in copilot/config/refresh-repos.py and scripts/windows/refresh-repos.py."""
    env = {**os.environ, "GIT_CONFIG_NOSYSTEM": "1", "GIT_OPTIONAL_LOCKS": "0", "GIT_TERMINAL_PROMPT": "0"}
    base = ["git", "-C", str(repo), "--no-pager", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null",
            "-c", "diff.external=", "-c", "submodule.recurse=false", "-c", "diff.ignoreSubmodules=all",
            "-c", "status.submoduleSummary=false"]
    try:  # reading config runs nothing; --includes follows include.path as git itself would
        run = subprocess.run([*base, "config", "--show-scope", "--includes", "--name-only", "--get-regexp",
                              r"^(filter|diff|merge)\..+\.(clean|smudge|process|command|textconv|driver)$"],
                             capture_output=True, text=True, timeout=5, check=False,
                             stdin=subprocess.DEVNULL, env=env)
    except (OSError, subprocess.TimeoutExpired):
        return [], env  # drivers unknown: run no git there at all
    if run.returncode not in (0, 1):  # 1 = no driver at all; anything else (old git): drivers unknown
        return [], env
    # every scope but the user's own global config (local, worktree, ...) comes from the repository
    keys = [key for scope, _, key in (line.partition("\t") for line in run.stdout.splitlines()) if scope != "global"]
    return base + [arg for key in dict.fromkeys(keys) for arg in ("-c", f"{key}=")], env
