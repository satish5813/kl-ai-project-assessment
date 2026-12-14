"""Clone the locked repository and check out the exact locked commit."""
import os
import shutil
import stat
import subprocess
from pathlib import Path

from .. import config
from ..github import REPO_RE
from .files import walk


def team_of_repo(name: str) -> int | None:
    from ..workspace import team_of_repo as find
    return find(name)


def workspace_folder(team_id: int) -> Path:
    from ..workspace import folder
    return folder(team_id)


class StepError(Exception):
    """A failure with a message that is safe to show on screen."""


def git(args: list[str], cwd: Path | None = None, timeout: int = 300) -> str:
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_CONFIG_NOSYSTEM="1")
    command = ["git", "-c", "core.hooksPath=", "-c", "protocol.file.allow=never", "-c", "core.quotePath=false", *args]
    try:
        result = subprocess.run(
            command, cwd=cwd, env=env, capture_output=True, timeout=timeout, encoding="utf-8", errors="replace"
        )
    except subprocess.TimeoutExpired as exc:
        raise StepError("Git took too long and was stopped.") from exc
    if result.returncode != 0:
        raise StepError((result.stderr or "git failed").strip().splitlines()[-1][:300])
    return result.stdout


def _force_remove(func, path, _exc):
    os.chmod(path, stat.S_IWRITE)
    func(path)


def clean(dest: Path) -> None:
    if dest.exists():
        shutil.rmtree(dest, onexc=_force_remove)


def run(ctx) -> tuple[str, dict]:
    sub = ctx.sub
    if not REPO_RE.match(sub.repo_full_name):
        raise StepError("The repository name is not valid.")
    dest = config.WORK_DIR / str(sub.id)
    clean(dest)
    url = f"https://github.com/{sub.repo_full_name}.git"
    extra = []
    if ctx.repo_token:
        extra = ["-c", f"http.extraheader=Authorization: Bearer {ctx.repo_token}"]
    portal_team = team_of_repo(sub.repo_full_name)
    if portal_team is not None:  # written in the portal editor: cloned from the team's workspace on this server
        source = workspace_folder(portal_team)
        if portal_team != sub.team_id or not (source / ".git").is_dir():
            raise StepError("The team's portal workspace was not found.")
        url, extra = str(source.resolve()), ["-c", "protocol.file.allow=always"]
    try:
        git([*extra, "clone", "--quiet", "--no-recurse-submodules", "--no-checkout", url, str(dest)])
    except StepError as exc:
        raise StepError(f"Could not download the repository: {exc}") from exc
    try:
        git(["checkout", "--quiet", "--detach", sub.commit_sha], cwd=dest)
    except StepError as exc:
        raise StepError(
            "The locked commit is no longer in the repository. History may have been rewritten after the lock."
        ) from exc
    ctx.root = dest
    file_count = sum(1 for _ in walk(dest))
    return (
        f"Commit {sub.commit_sha[:7]} on {sub.branch} · {file_count} files",
        {"commit": sub.commit_sha, "branch": sub.branch, "files": file_count},
    )
