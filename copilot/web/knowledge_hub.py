"""A call's outcome in the client's hub of the user's own knowledge base (MEETONTRACK-242).

Only a hub the call's memo or calendar event names ("Хаб: clients/acme/PROFILE.md", a GitLab or GitHub blob link)
and only inside a repository or folder MeetOnTrack already knows. Nothing is guessed: no named hub, no write.
Next to the hub goes one dated file; the hub gets one link line. In a git repository only those two files are
committed, and pushed when the branch has an upstream and the tree holds no other tracked change.
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

from git_safety import untrusted_git

BLOB = re.compile(r"https?://[^\s)>\"]+?/([\w.-]+?)(?:\.git)?/(?:-/)?blob/[^/\s]+/([^\s)>\"?#]+\.md)")
PLAIN = re.compile(r"(?<![\w/.:-])((?:[\w.-]+/)+[\w.-]+\.md)(?![\w/])")
DATED = re.compile(r"^\d{4}-\d{2}-\d{2}")  # a dated file (call prep, an earlier outcome) is not the hub


def candidates(text: str) -> list[tuple[str, str]]:
    """(repository name or "", relative path) for every Markdown file the text names."""
    found = [(repo, path) for repo, path in BLOB.findall(text or "")]
    without = BLOB.sub(" ", text or "")
    found += [("", path) for path in PLAIN.findall(without)]
    return list(dict.fromkeys((repo, path) for repo, path in found
                              if not DATED.match(Path(path).name) and ".." not in Path(path).parts))


def find_hub(text: str, roots: list[tuple[str, str]]) -> tuple[Path, Path] | None:
    """(root, hub file) when the text names exactly one existing hub inside a known root."""
    hubs: dict[Path, Path] = {}
    for repo, relative in candidates(text):
        parts = Path(relative).parts
        if any(part.startswith(".") for part in parts):
            continue
        for name, path in roots:
            root = Path(path).expanduser()
            if repo and name != repo:
                continue
            tries = [Path(*parts[1:])] if not repo and len(parts) > 1 and parts[0] == name else []
            tries.append(Path(*parts))
            for inside in tries:
                try:
                    target = (root / inside).resolve()
                    base = root.resolve()
                except (OSError, RuntimeError):
                    continue
                if base in target.parents and target.is_file():
                    hubs[target] = base
    if len({hub.parent for hub in hubs}) != 1:
        return None  # none, or two different client folders: never a guess
    hub = sorted(hubs, key=lambda item: (item.name.upper() != "PROFILE.MD", str(item)))[0]
    return hubs[hub], hub


def write(root: Path, hub: Path, meeting_id: str, day: str, title: str, markdown: str, *, push: bool = True) -> dict:
    """Write the outcome next to the hub and link it; commit, and push unless turned off (MEETONTRACK-256)."""
    marker = f"<!-- meetontrack:{meeting_id} -->"
    outcome = hub.parent / f"{day}-call.md"
    if outcome.exists() and marker not in outcome.read_text(encoding="utf-8", errors="ignore"):
        outcome = hub.parent / f"{day}-call-{re.sub(r'[^A-Za-z0-9]', '', meeting_id)[-8:].lower()}.md"
    outcome.write_text(f"{marker}\n{markdown.strip()}\n", encoding="utf-8")
    text = hub.read_text(encoding="utf-8", errors="ignore")
    if outcome.name not in text:
        line = f"- {day}: итоги звонка «{title}», [{outcome.name}]({outcome.name})"
        hub.write_text(text.rstrip("\n") + ("\n\n## Звонки\n" if "## Звонки" not in text else "\n") + line + "\n",
                       encoding="utf-8")
    result = {"kb_status": "written", "kb_path": str(outcome.relative_to(root))}
    if not (root / ".git").exists():
        return result
    base, env = untrusted_git(root)
    if not base:
        return result
    # The system config is this computer's, not the repository's, and holds the keychain login a push needs.
    env.pop("GIT_CONFIG_NOSYSTEM")
    files = [str(outcome.relative_to(root)), str(hub.relative_to(root))]

    def git(*args, timeout=30):
        return subprocess.run([*base, *args], capture_output=True, text=True, timeout=timeout,
                              stdin=subprocess.DEVNULL, env=env)
    try:
        git("add", "--", *files)
        if git("commit", "-m", f"MeetOnTrack: итоги звонка {day} {title}"[:200], "--", *files).returncode != 0:
            return result
        result["kb_status"] = "committed"
        clean = (git("diff", "--quiet", "--ignore-submodules=all").returncode == 0
                 and git("diff", "--cached", "--quiet", "--ignore-submodules=all").returncode == 0)
        if not push or not clean or git("rev-parse", "--abbrev-ref", "@{u}").returncode != 0:
            return result  # the person's own unfinished changes, or no upstream: their push, not ours
        if git("push", timeout=60).returncode != 0:
            if git("pull", "--rebase", timeout=60).returncode != 0:
                git("rebase", "--abort")
                return result
            if git("push", timeout=60).returncode != 0:
                return result
        result["kb_status"] = "pushed"
    except (OSError, subprocess.TimeoutExpired):
        pass
    return result


if __name__ == "__main__":
    text = ("Профиль: sales/clients/oleg/PROFILE.md https://git.example.com/me/sales/-/blob/main/clients/oleg/PROFILE.md"
            " Мемо: sales/clients/oleg/2026-12-08-call-prep.md")
    assert candidates(text) == [("sales", "clients/oleg/PROFILE.md"), ("", "sales/clients/oleg/PROFILE.md")]
    print("ok")
