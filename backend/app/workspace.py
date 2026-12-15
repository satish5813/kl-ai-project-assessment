"""Each team's project files in the portal editor.

A team's workspace is a Git repository on the server. Every save is committed under the name of the student who
made it, so the history shows who wrote what and when. Saves of the same file by the same student within a few
minutes are folded into one version, which keeps the history readable without losing who did the work.
"""
import base64
from collections import Counter
import hashlib
import os
import re
import shutil
import threading
import time
from pathlib import Path

from . import config
from .pipeline.snapshot import StepError, git

ROOT = config.WORKSPACES_DIR
MAX_FILE = config.WORKSPACE_MAX_FILE_KB * 1024
MAX_FILES = config.WORKSPACE_MAX_FILES
MAX_BYTES = config.WORKSPACE_MAX_MB * 1024 * 1024
DATASET_MAX = config.WORKSPACE_DATASET_MAX_MB * 1024 * 1024
DATASETS_TOTAL = config.WORKSPACE_DATASETS_TOTAL_MB * 1024 * 1024
FOLD_SECONDS = 300
PART = re.compile(r"^[A-Za-z0-9_.][A-Za-z0-9._@+ ()-]{0,99}$")
RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}
# Folders that are made by tools, not written by students. They are skipped when files are uploaded.
GENERATED = {".git", "node_modules", "__pycache__", ".venv", "venv", "env", ".idea", ".vscode", "target", "build",
             "dist", ".gradle", ".next", "vendor", ".mypy_cache", ".pytest_cache", ".DS_Store", "coverage", ".angular",
             ".nuxt", ".svelte-kit", ".expo", ".dart_tool", "Pods", ".turbo", ".cache", ".parcel-cache",
             "bower_components", "site-packages", ".ipynb_checkpoints", ".tox"}

_locks: dict[int, threading.Lock] = {}
_locks_guard = threading.Lock()


class WorkspaceError(Exception):
    """A problem with a message that is safe to show to the student."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def lock(team_id: int) -> threading.Lock:
    with _locks_guard:
        return _locks.setdefault(team_id, threading.Lock())


def folder(team_id: int) -> Path:
    return ROOT / f"team-{int(team_id)}"


def repo_name(team_id: int) -> str:
    """How a locked workspace is named on a submission, in place of a GitHub repository."""
    return f"portal/team-{int(team_id)}"


def team_of_repo(name: str) -> int | None:
    match = re.fullmatch(r"portal/team-(\d+)", name or "")
    return int(match.group(1)) if match else None


def clean_path(raw: str) -> str:
    """A safe relative path inside the workspace, with forward slashes, or an error."""
    path = (raw or "").replace("\\", "/").strip().strip("/")
    path = re.sub(r"/+", "/", path)
    parts = path.split("/")
    if not path or len(parts) > 12 or len(path) > 300:
        raise WorkspaceError("Give a file name, for example src/app.py.")
    for part in parts:
        if (part in (".", "..") or not PART.match(part) or part.endswith((" ", "."))
                or part.lower() == ".git" or part.split(".")[0].lower() in RESERVED):
            raise WorkspaceError(f"“{part}” can't be used as a file or folder name. Use letters, numbers, dots, "
                                 "dashes and underscores.")
    return path


def _identity(name: str, login_id: str) -> list[str]:
    safe_name = re.sub(r"[<>\n\r\x00]", "", name or login_id).strip() or "student"
    safe_mail = re.sub(r"[^A-Za-z0-9._-]", "", login_id or "student") or "student"
    return ["-c", f"user.name={safe_name}", "-c", f"user.email={safe_mail}@students.portal"]


def ensure(team_id: int, name: str, login_id: str) -> Path:
    """The team's workspace, created with an empty first version on first use."""
    root = folder(team_id)
    if (root / ".git").is_dir():
        return root
    root.mkdir(parents=True, exist_ok=True)
    git(["init", "--quiet", "-b", "main"], cwd=root)
    git(["config", "core.autocrlf", "false"], cwd=root)
    git(["config", "core.longpaths", "true"], cwd=root)
    git([*_identity(name, login_id), "commit", "--quiet", "--allow-empty", "-m", "Workspace created"], cwd=root)
    return root


def exists(team_id: int) -> bool:
    return (folder(team_id) / ".git").is_dir()


def _target(root: Path, path: str) -> Path:
    target = (root / path).resolve()
    if root.resolve() not in target.parents:
        raise WorkspaceError("That path is outside the workspace.")
    return target


def files(team_id: int) -> list[dict]:
    root = folder(team_id)
    if not root.is_dir():
        return []
    out = []
    for item in root.rglob("*"):
        rel = item.relative_to(root).as_posix()
        if rel == ".git" or rel.startswith(".git/") or not item.is_file() or item.is_symlink():
            continue
        size = item.stat().st_size
        out.append({"path": rel, "size": size, "dataset": size > MAX_FILE})
    out.sort(key=lambda f: f["path"].lower())
    return out


def _digest(data: bytes) -> str:
    return hashlib.sha1(data).hexdigest()


def _is_text(data: bytes) -> bool:
    if b"\x00" in data[:8000]:
        return False
    try:
        data.decode("utf-8")
        return True
    except UnicodeDecodeError:
        return False


def read(team_id: int, raw_path: str) -> dict:
    path = clean_path(raw_path)
    target = _target(folder(team_id), path)
    if not target.is_file():
        raise WorkspaceError("That file does not exist any more.", 404)
    size = target.stat().st_size
    if size > MAX_FILE:  # a dataset: too large to edit here; the first lines are shown when it is text
        with target.open("rb") as handle:
            head = handle.read(4000)
        preview = head.decode("utf-8", errors="replace").splitlines()[:15] if _is_text(head[:3000]) else None
        return {"path": path, "hash": None, "size": size, "binary": True, "dataset": True, "content": None,
                "preview": preview}
    data = target.read_bytes()
    text = _is_text(data)
    return {"path": path, "hash": _digest(data), "size": len(data), "binary": not text, "dataset": False,
            "content": data.decode("utf-8") if text else None}


def _check_room(team_id: int, path: str, size: int) -> None:
    current = files(team_id)
    if size > MAX_FILE:
        raise WorkspaceError(f"{path} is larger than {config.WORKSPACE_MAX_FILE_KB} KB. Keep data files and "
                             "build output out of the workspace.", 413)
    others = [f for f in current if f["path"] != path and not f["dataset"]]
    if len(others) + 1 > MAX_FILES:
        raise WorkspaceError(f"A workspace can hold at most {MAX_FILES} files.", 413)
    if sum(f["size"] for f in others) + size > MAX_BYTES:
        raise WorkspaceError(f"The workspace would go over {config.WORKSPACE_MAX_MB} MB.", 413)
    lower = path.lower()
    clash = next((f["path"] for f in others if f["path"].lower() == lower), None)
    if clash:
        raise WorkspaceError(f"{clash} already exists with different capital letters. Use that name.", 409)
    for f in current:  # a file can't share its name with a folder
        if f["path"] == path:
            continue
        if f["path"].lower().startswith(lower + "/") or lower.startswith(f["path"].lower() + "/"):
            raise WorkspaceError(f"{path} clashes with {f['path']}: a name can't be both a file and a folder.", 409)


def _commit(root: Path, who: list[str], paths: list[str], message: str, fold: bool) -> str | None:
    """Commit the given paths. A quick follow-up save of the same file by the same student is folded into the
    previous version. Returns the new version id, or None when nothing changed."""
    exclude = root / ".git" / "info" / "exclude"
    data = {line[1:] for line in exclude.read_text(encoding="utf-8").splitlines() if line.startswith("/")} if exclude.is_file() else set()
    # Git refuses to add a data file by name; its folder is added instead, which leaves the data file out
    paths = sorted({(p.rsplit("/", 1)[0] if "/" in p else ".") if p in data else p for p in paths})
    # a folder that held only data files is not known to Git, and once moved it no longer exists either
    paths = [p for p in paths if (root / p).exists() or git(["ls-files", "--", p], cwd=root).strip()] or ["."]
    git(["add", "-A", "--", *paths], cwd=root)
    if not git(["status", "--porcelain", "--", *paths], cwd=root).strip():
        return None
    email = next(item.split("=", 1)[1] for item in who if item.startswith("user.email="))
    amend = False
    if fold:
        head = git(["log", "-1", "--format=%ae%x00%ct%x00%s%x00%P"], cwd=root).strip().split("\x00")
        if (len(head) == 4 and head[0] == email and head[2] == message and head[3]
                and time.time() - int(head[1]) < FOLD_SECONDS
                and not git(["tag", "--points-at", "HEAD"], cwd=root).strip()):
            amend = True
    if amend and git(["write-tree"], cwd=root).strip() == git(["rev-parse", "HEAD^^{tree}"], cwd=root).strip():
        # the quick follow-up save undid the previous one: that version goes away instead of becoming empty
        git(["reset", "--soft", "--quiet", "HEAD^"], cwd=root)
        return git(["rev-parse", "HEAD"], cwd=root).strip()
    # A folded save keeps the time the work on that version began; its save time moves on.
    extra = ["--amend", "--no-edit"] if amend else ["-m", message]
    git([*who, "commit", "--quiet", "--no-verify", *extra], cwd=root)
    return git(["rev-parse", "HEAD"], cwd=root).strip()


def write(team_id: int, user, raw_path: str, content: str, base_hash: str | None) -> dict:
    """Save a text file. base_hash is the version the editor started from: if someone else saved the file in the
    meantime, the save is refused so their work is not overwritten. None means the file is new."""
    path = clean_path(raw_path)
    data = content.encode("utf-8")
    with lock(team_id):
        root = ensure(team_id, user.name, user.login_id)
        target = _target(root, path)
        if target.exists() and not target.is_file():
            raise WorkspaceError(f"{path} is a folder.", 409)
        if base_hash is None and target.exists():
            raise WorkspaceError(f"{path} already exists.", 409)
        if base_hash is not None:
            if not target.exists():
                raise WorkspaceError(f"{path} was deleted by a team member. Save it under a new name or create it again.", 409)
            current = _digest(target.read_bytes())
            if current != base_hash:
                raise WorkspaceError(f"A team member saved a newer version of {path} while you were editing. "
                                     "Reload it to see their changes.", 409)
        _check_room(team_id, path, len(data))
        created = not target.exists()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        try:
            version = _commit(root, _identity(user.name, user.login_id), [path],
                              f"{'Add' if created else 'Edit'} {path}", fold=not created)
        except StepError as exc:
            raise WorkspaceError(f"The file was saved, but its version could not be recorded: {exc}", 500) from exc
    return {"path": path, "hash": _digest(data), "created": created, "version": version}


def upload(team_id: int, user, items: list[dict]) -> list[str]:
    """Add several files at once (from the student's computer). Files in generated folders are skipped."""
    prepared = []
    for item in items:
        raw = str(item.get("path", "")).replace("\\", "/")
        if any(part in GENERATED for part in raw.split("/")):
            continue
        path = clean_path(raw)
        try:
            data = base64.b64decode(str(item.get("data", "")), validate=True)
        except ValueError as exc:
            raise WorkspaceError(f"{path} could not be read.") from exc
        prepared.append((path, data))
    if not prepared:
        raise WorkspaceError("No files to add. Build folders such as node_modules are left out.")
    with lock(team_id):
        root = ensure(team_id, user.name, user.login_id)
        current = {f["path"]: f["size"] for f in files(team_id) if not f["dataset"]}
        incoming = dict(prepared)
        sizes = {**current, **{p: len(d) for p, d in incoming.items()}}
        for path, data in incoming.items():
            if len(data) > MAX_FILE:
                raise WorkspaceError(f"{path} is larger than {config.WORKSPACE_MAX_FILE_KB} KB.", 413)
        if len(sizes) > MAX_FILES or sum(sizes.values()) > MAX_BYTES:
            raise WorkspaceError(f"That would go over the workspace limit of {MAX_FILES} files or "
                                 f"{config.WORKSPACE_MAX_MB} MB.", 413)
        lower = {p.lower(): p for p in current}
        for path in incoming:
            if path.lower() in lower and lower[path.lower()] != path:
                raise WorkspaceError(f"{lower[path.lower()]} already exists with different capital letters.", 409)
        for path, data in incoming.items():
            target = _target(root, path)
            if target.exists() and not target.is_file():
                raise WorkspaceError(f"{path} is a folder.", 409)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        label = next(iter(incoming)) if len(incoming) == 1 else f"{len(incoming)} files"
        _commit(root, _identity(user.name, user.login_id), list(incoming), f"Upload {label}", fold=False)
    return list(incoming)


def _matching(team_id: int, path: str) -> list[str]:
    """The files at a path: the file itself, or everything inside a folder."""
    return [f["path"] for f in files(team_id) if f["path"] == path or f["path"].startswith(path + "/")]


def delete(team_id: int, user, raw_path: str) -> list[str]:
    path = clean_path(raw_path)
    with lock(team_id):
        root = ensure(team_id, user.name, user.login_id)
        gone = _matching(team_id, path)
        if not gone:
            raise WorkspaceError("Nothing to delete there.", 404)
        for item in gone:
            _target(root, item).unlink()
        _prune(root, _target(root, path).parent)
        target = _target(root, path)
        if target.is_dir():
            shutil.rmtree(target, ignore_errors=True)
        _sync_excludes(root)
        _commit(root, _identity(user.name, user.login_id), gone, f"Delete {path}", fold=False)
    return gone


def rename(team_id: int, user, raw_from: str, raw_to: str) -> list[str]:
    old, new = clean_path(raw_from), clean_path(raw_to)
    if old == new:
        return []
    with lock(team_id):
        root = ensure(team_id, user.name, user.login_id)
        moving = _matching(team_id, old)
        if not moving:
            raise WorkspaceError("Nothing to rename there.", 404)
        if new.lower().startswith(old.lower() + "/"):
            raise WorkspaceError("A folder can't be moved inside itself.")
        staying = [f["path"].lower() for f in files(team_id) if f["path"] not in moving]
        pairs = [(item, new + item[len(old):]) for item in moving]
        for _, dest in pairs:
            clean_path(dest)
            low = dest.lower()
            if low in staying or any(s.startswith(low + "/") or low.startswith(s + "/") for s in staying):
                raise WorkspaceError(f"{dest} already exists.", 409)
        for src, dest in pairs:
            target = _target(root, dest)
            target.parent.mkdir(parents=True, exist_ok=True)
            _target(root, src).rename(target)
        _prune(root, _target(root, old).parent)
        if _target(root, old).is_dir():
            shutil.rmtree(_target(root, old), ignore_errors=True)
        _sync_excludes(root)  # before committing, so a moved dataset stays out of the versions
        _commit(root, _identity(user.name, user.login_id), [old, new], f"Rename {old} to {new}", fold=False)
    return [dest for _, dest in pairs]


def _prune(root: Path, start: Path) -> None:
    """Remove folders left empty, up to the workspace root."""
    current = start
    while current != root.resolve() and root.resolve() in current.parents:
        try:
            current.rmdir()
        except OSError:
            break
        current = current.parent


def head(team_id: int) -> str | None:
    if not exists(team_id):
        return None
    return git(["rev-parse", "HEAD"], cwd=folder(team_id)).strip()


def _count(stat: str, word: str) -> int:
    match = re.search(rf"(\d+) {word}", stat)
    return int(match.group(1)) if match else 0


def history(team_id: int, limit: int = 80) -> list[dict]:
    if not exists(team_id):
        return []
    raw = git(["log", f"-n{int(limit)}", "--format=%x1e%H%x00%an%x00%ae%x00%aI%x00%cI%x00%s", "--shortstat"],
              cwd=folder(team_id))
    out = []
    for block in raw.split("\x1e")[1:]:
        lines = block.strip().splitlines()
        sha, name, email, started, saved, subject = (lines[0].split("\x00") + [""] * 6)[:6]
        stat = " ".join(lines[1:])
        out.append({"version": sha, "author": name, "login_id": email.split("@", 1)[0], "started": started,
                    "saved": saved, "message": subject, "files": _count(stat, "file"),
                    "added": _count(stat, "insertion"), "removed": _count(stat, "deletion")})
    return out


def tag(team_id: int, name: str, version: str) -> None:
    """Keep a version reachable for ever, for example the one that was locked for assessment."""
    git(["tag", "-f", name, version], cwd=folder(team_id))


def export(team_id: int, dest: Path) -> Path:
    """A plain copy of the current files, without the version history, for running in the sandbox."""
    if dest.exists():
        shutil.rmtree(dest, ignore_errors=True)
    shutil.copytree(folder(team_id), dest, ignore=shutil.ignore_patterns(".git"))
    return dest


def archive(team_id: int) -> bytes:
    """The latest version as a zip file, to carry on working on a computer."""
    import subprocess
    done = subprocess.run(["git", "-c", "core.hooksPath=", "archive", "--format=zip", "HEAD"], cwd=folder(team_id),
                          capture_output=True, timeout=120)
    if done.returncode != 0:
        raise WorkspaceError("The download could not be prepared.", 500)
    return done.stdout


# ------------------------------------------------------------------ datasets and other large data files


def _sync_excludes(root: Path) -> None:
    """Keep files over the version limit out of Git: they are datasets, stored but not versioned."""
    big = sorted(f.relative_to(root).as_posix() for f in root.rglob("*")
                 if f.is_file() and not f.is_symlink() and ".git" not in f.relative_to(root).parts
                 and f.stat().st_size > MAX_FILE)
    info = root / ".git" / "info"
    info.mkdir(parents=True, exist_ok=True)
    lines = ["# Data files larger than the version limit, kept beside the code (written by the portal)"]
    lines += ["/" + path for path in big]  # file names allowed here have no pattern characters
    (info / "exclude").write_text("\n".join(lines) + "\n", encoding="utf-8")
    tracked = set(git(["ls-files", "-z"], cwd=root).split("\0")) & set(big)
    if tracked:
        git(["rm", "--cached", "--quiet", "--", *tracked], cwd=root)


def datasets_size(team_id: int) -> int:
    return sum(f["size"] for f in files(team_id) if f["dataset"])


def save_dataset(team_id: int, user, raw_path: str, chunks) -> dict:
    """Store a large data file sent in pieces. It is kept outside the version history."""
    path = clean_path(raw_path)
    with lock(team_id):
        root = ensure(team_id, user.name, user.login_id)
        target = _target(root, path)
        if target.exists() and not target.is_file():
            raise WorkspaceError(f"{path} is a folder.", 409)
        lower = path.lower()
        for f in files(team_id):
            if f["path"] != path and (f["path"].lower() == lower or f["path"].lower().startswith(lower + "/")
                                      or lower.startswith(f["path"].lower() + "/")):
                raise WorkspaceError(f"{path} clashes with {f['path']}.", 409)
        room = DATASETS_TOTAL - (datasets_size(team_id) - (target.stat().st_size if target.is_file() else 0))
        part = target.with_name(target.name + ".part")
        target.parent.mkdir(parents=True, exist_ok=True)
        size = 0
        try:
            with part.open("wb") as handle:
                for chunk in chunks:
                    size += len(chunk)
                    if size > DATASET_MAX:
                        raise WorkspaceError(f"{path} is larger than {config.WORKSPACE_DATASET_MAX_MB} MB.", 413)
                    if size > room:
                        raise WorkspaceError(f"Data files can take {config.WORKSPACE_DATASETS_TOTAL_MB} MB in all, "
                                             "and this one does not fit. Delete data you no longer need.", 413)
                    handle.write(chunk)
            part.replace(target)
        finally:
            part.unlink(missing_ok=True)
        _sync_excludes(root)
        if size <= MAX_FILE:  # small enough to be an ordinary versioned file after all
            _commit(root, _identity(user.name, user.login_id), [path], f"Add {path}", fold=False)
        else:
            _commit(root, _identity(user.name, user.login_id), [path], f"Move {path} out of the versions", fold=False)
    return {"path": path, "size": size, "dataset": size > MAX_FILE}


def save_back(team_id: int, user, raw_path: str, data: bytes) -> str:
    """Keep a database file that a run changed (for example SQLite), so the next run starts from it."""
    path = clean_path(raw_path)
    with lock(team_id):
        root = ensure(team_id, user.name, user.login_id)
        target = _target(root, path)
        if target.exists() and not target.is_file():
            return "skipped"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        _sync_excludes(root)
        if len(data) <= MAX_FILE:
            _commit(root, _identity(user.name, user.login_id), [path], f"Update {path} after a run", fold=True)
            return "versioned"
    return "kept"


def export_split(team_id: int, code: Path, data: Path) -> bool:
    """Copy the code to one folder and link the data files into another, so large datasets are not copied for
    every run. Returns whether there are data files."""
    root = folder(team_id)
    for dest in (code, data):
        if dest.exists():
            shutil.rmtree(dest, ignore_errors=True)
        dest.mkdir(parents=True)
    found = False
    for item in files(team_id):
        source = root / item["path"]
        dest = (data if item["dataset"] else code) / item["path"]
        dest.parent.mkdir(parents=True, exist_ok=True)
        if item["dataset"]:
            found = True
            try:
                os.link(source, dest)
            except OSError:
                shutil.copy2(source, dest)
        else:
            shutil.copy2(source, dest)
    return found


# ------------------------------------------------------------------ importing from GitHub


def import_github(team_id: int, user, full_name: str, branch: str | None, into: str = "") -> dict:
    """Copy a public GitHub repository into the workspace as one version by this student."""
    into = clean_path(into) if into.strip(" /") else ""
    temp = config.WORK_DIR / f"import-{team_id}-{int(time.time())}"
    from .pipeline.snapshot import clean
    clean(temp)
    try:
        args = ["-c", "core.symlinks=false", "clone", "--quiet", "--depth", "1", "--no-recurse-submodules",
                "--single-branch"]
        if branch:
            args += ["--branch", branch]
        try:
            git([*args, f"https://github.com/{full_name}.git", str(temp)], timeout=300)
        except StepError as exc:
            raise WorkspaceError(f"The repository could not be downloaded: {exc}", 400) from exc
        picked, skipped, data_bytes = [], [], 0
        for item in sorted(temp.rglob("*")):
            rel = item.relative_to(temp).as_posix()
            parts = rel.split("/")
            if not item.is_file() or item.is_symlink() or any(p in GENERATED for p in parts):
                continue
            dest_rel = f"{into}/{rel}" if into else rel
            try:
                dest_rel = clean_path(dest_rel)
            except WorkspaceError:
                skipped.append(rel)
                continue
            size = item.stat().st_size
            if size > DATASET_MAX:
                skipped.append(rel)
                continue
            if size > MAX_FILE:
                data_bytes += size
            picked.append((item, dest_rel, size))
        if not picked:
            raise WorkspaceError("This GitHub project is empty: it has no files yet. Push your code to GitHub "
                                 "(check the branch too), then load it again.")
        from .pipeline.files import NO_CODE, has_code
        if not has_code(d for _, d, _ in picked) and not has_code(f["path"] for f in files(team_id)):
            examples = ", ".join(d for _, d, _ in picked[:2])
            raise WorkspaceError(f"This GitHub project {NO_CODE}, push it to GitHub, then load it again. "
                                 f"It holds only {len(picked)} other file{'s' * (len(picked) != 1)}, such as {examples}.")
        with lock(team_id):
            root = ensure(team_id, user.name, user.login_id)
            existing = {f["path"].lower(): f for f in files(team_id)}
            clash = [d for _, d, _ in picked if d.lower() in existing]
            if clash:
                raise WorkspaceError(f"{len(clash)} files would replace files already in the workspace, for example "
                                     f"{clash[0]}. Import into a new folder instead.", 409)
            code = [(s, d, n) for s, d, n in picked if n <= MAX_FILE]
            code_now = [f for f in existing.values() if not f["dataset"]]
            code_bytes = sum(n for *_, n in code)
            if len(code_now) + len(code) > MAX_FILES or sum(f["size"] for f in code_now) + code_bytes > MAX_BYTES:
                tops = (s.relative_to(temp).parts for s, _, _ in code)
                biggest = Counter(parts[0] for parts in tops if len(parts) > 1)
                where = ", ".join(f"{name}/ ({count} file{'s' * (count != 1)})" for name, count in biggest.most_common(3))
                already = f", plus {len(code_now)} files already in the workspace" if code_now else ""
                raise WorkspaceError(
                    f"The repository has {len(code)} code files ({code_bytes / 1048576:.1f} MB){already}. A workspace "
                    f"holds at most {MAX_FILES} files or {config.WORKSPACE_MAX_MB} MB of code. Build folders such as "
                    f"node_modules are already left out.{f' The biggest folders are {where}.' if where else ''} "
                    "Remove folders that tools made (downloaded libraries, build output) from the repository and "
                    "try again.", 413)
            if datasets_size(team_id) + data_bytes > DATASETS_TOTAL:
                raise WorkspaceError(f"The repository's data files are over the {config.WORKSPACE_DATASETS_TOTAL_MB} MB "
                                     "limit for data.", 413)
            for source, dest_rel, _ in picked:
                target = _target(root, dest_rel)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, target)
            _sync_excludes(root)
            _commit(root, _identity(user.name, user.login_id), [into or "."],
                    f"Import {full_name}{f' ({branch})' if branch else ''}", fold=False)
        return {"files": len(picked), "data_files": sum(1 for *_, n in picked if n > MAX_FILE), "skipped": skipped[:20],
                "into": into}
    finally:
        clean(temp)
