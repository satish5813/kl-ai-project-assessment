"""The portal editor: students write, save, run and lock their project here; admins see how it was built."""
import base64
import os
import tempfile
from collections import defaultdict
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import config, drive, github, live_review, workspace, workspace_run
from ..ai.gateway import AIUnavailable, Gateway
from ..db import get_db, iso, now
from ..models import ExtensionToken, Submission, Team, User, WorkspaceEvent
from ..pipeline import apprun, database
from ..pipeline.files import NO_CODE, has_code
from ..security import audit, extension_expiry, new_extension_token, require_admin, require_student
from . import student
from .student import _need_leader, _need_open_window

router = APIRouter(prefix="/api", tags=["workspace"])
PASTE_FLAG = 0.6  # share of the written text that arrived by pasting, above which teachers are told


def _team(user: User) -> int:
    if not user.team_id:
        raise HTTPException(403, "You are not in a team yet. Ask your admin to add you.")
    return user.team_id


def _fail(exc: Exception) -> HTTPException:
    if isinstance(exc, workspace.WorkspaceError):
        return HTTPException(exc.status, str(exc))
    return HTTPException(400, str(exc))


CHANGES = {"save", "create", "delete", "rename", "upload", "import"}


def _event(db: Session, user: User, kind: str, path: str = "", detail: dict | None = None) -> None:
    db.add(WorkspaceEvent(team_id=user.team_id, user_id=user.id, kind=kind, path=path[:300], detail=detail))
    db.commit()
    if kind in CHANGES:
        live_review.touch(user.team_id)


def _locked(db: Session, team_id: int) -> list[dict]:
    rows = db.query(Submission).filter(Submission.team_id == team_id,
                                       Submission.repo_full_name == workspace.repo_name(team_id)).all()
    return [{"submission": s.id, "version": s.commit_sha, "at": iso(s.locked_at)} for s in rows]


@router.get("/student/workspace")
def overview(user: User = Depends(require_student), db: Session = Depends(get_db)):
    team_id = _team(user)
    return {
        "files": workspace.files(team_id),
        "version": workspace.head(team_id),
        "run": workspace_run.current(team_id),
        "limits": {"file_kb": config.WORKSPACE_MAX_FILE_KB, "files": config.WORKSPACE_MAX_FILES,
                   "mb": config.WORKSPACE_MAX_MB, "run_seconds": config.WORKSPACE_RUN_SECONDS,
                   "dataset_mb": config.WORKSPACE_DATASET_MAX_MB, "datasets_mb": config.WORKSPACE_DATASETS_TOTAL_MB,
                   "ai_daily": config.WORKSPACE_AI_DAILY},
        "datasets_bytes": workspace.datasets_size(team_id),
        "ai": {"enabled": bool(config.GEMINI_API_KEY), "used_today": _ai_today(db, user)},
        "locked": _locked(db, team_id),
        "server_time": iso(now()),
    }


@router.get("/student/workspace/file")
def read_file(path: str, user: User = Depends(require_student)):
    try:
        return workspace.read(_team(user), path)
    except workspace.WorkspaceError as exc:
        raise _fail(exc) from exc


class SaveBody(BaseModel):
    path: str
    content: str = Field(max_length=4_000_000)
    base_hash: str | None = None
    typed: int = Field(0, ge=0, le=10_000_000)  # characters typed since the last save, counted by the editor
    pasted: int = Field(0, ge=0, le=10_000_000)  # characters pasted since the last save
    largest_paste: int = Field(0, ge=0, le=10_000_000)
    source: str = Field("portal", pattern="^(portal|vscode)$")


@router.put("/student/workspace/file")
def save_file(body: SaveBody, user: User = Depends(require_student), db: Session = Depends(get_db)):
    team_id = _team(user)
    try:
        saved = workspace.write(team_id, user, body.path, body.content, body.base_hash)
    except workspace.WorkspaceError as exc:
        raise _fail(exc) from exc
    _event(db, user, "create" if saved["created"] else "save", saved["path"],
           {"bytes": len(body.content.encode("utf-8")), "typed": body.typed, "pasted": body.pasted,
            "largest_paste": body.largest_paste, "source": body.source})
    return saved


class PathBody(BaseModel):
    path: str


@router.post("/student/workspace/delete")
def delete_path(body: PathBody, user: User = Depends(require_student), db: Session = Depends(get_db)):
    try:
        gone = workspace.delete(_team(user), user, body.path)
    except workspace.WorkspaceError as exc:
        raise _fail(exc) from exc
    _event(db, user, "delete", body.path, {"files": len(gone)})
    return {"deleted": gone}


class RenameBody(BaseModel):
    path: str
    to: str


@router.post("/student/workspace/rename")
def rename_path(body: RenameBody, user: User = Depends(require_student), db: Session = Depends(get_db)):
    try:
        moved = workspace.rename(_team(user), user, body.path, body.to)
    except workspace.WorkspaceError as exc:
        raise _fail(exc) from exc
    _event(db, user, "rename", body.to, {"from": body.path, "files": len(moved)})
    return {"moved": moved}


class UploadItem(BaseModel):
    path: str
    data: str  # base64


class UploadBody(BaseModel):
    files: list[UploadItem] = Field(max_length=2000)


@router.post("/student/workspace/upload")
def upload_files(body: UploadBody, user: User = Depends(require_student), db: Session = Depends(get_db)):
    try:
        added = workspace.upload(_team(user), user, [item.model_dump() for item in body.files])
    except workspace.WorkspaceError as exc:
        raise _fail(exc) from exc
    size = sum(len(base64.b64decode(item.data)) for item in body.files)
    _event(db, user, "upload", added[0] if len(added) == 1 else f"{len(added)} files",
           {"files": len(added), "bytes": size})
    return {"added": added}


async def _body_to_file(request: Request, limit: int) -> str:
    handle, name = tempfile.mkstemp(prefix="pa-upload-", dir=config.WORK_DIR)
    size = 0
    try:
        with os.fdopen(handle, "wb") as out:
            async for chunk in request.stream():
                size += len(chunk)
                if size > limit:
                    raise HTTPException(413, f"The file is larger than {config.WORKSPACE_DATASET_MAX_MB} MB.")
                out.write(chunk)
    except BaseException:
        os.unlink(name)
        raise
    return name


def _chunks(name: str):
    with open(name, "rb") as handle:
        while chunk := handle.read(1 << 20):
            yield chunk


@router.put("/student/workspace/dataset")
async def upload_dataset(path: str, request: Request, user: User = Depends(require_student),
                         db: Session = Depends(get_db)):
    """A large data file (a dataset), sent as the raw request body. Kept beside the code, outside the versions."""
    team_id = _team(user)
    name = await _body_to_file(request, workspace.DATASET_MAX)
    try:
        saved = await run_in_threadpool(workspace.save_dataset, team_id, user, path, _chunks(name))
    except workspace.WorkspaceError as exc:
        raise _fail(exc) from exc
    finally:
        os.unlink(name)
    _event(db, user, "upload", saved["path"], {"files": 1, "bytes": saved["size"], "dataset": saved["dataset"]})
    return saved


class DriveBody(BaseModel):
    link: str = Field(min_length=10, max_length=2000)
    folder: str = Field("data", max_length=200)
    name: str = Field("", max_length=100)


@router.post("/student/workspace/drive")
def import_drive(body: DriveBody, user: User = Depends(require_student), db: Session = Depends(get_db)):
    """A dataset from a Google Drive share link or a Google Sheet."""
    team_id = _team(user)
    try:
        temp, name, size = drive.download(body.link, workspace.DATASET_MAX, str(config.WORK_DIR))
    except drive.DriveError as exc:
        raise HTTPException(exc.status, str(exc)) from exc
    try:
        name = drive.safe_name(body.name) if body.name.strip() else name
        folder = body.folder.strip(" /")
        try:
            path = workspace.clean_path(f"{folder}/{name}" if folder else name)
            saved = workspace.save_dataset(team_id, user, path, _chunks(temp))
        except workspace.WorkspaceError as exc:
            raise _fail(exc) from exc
    finally:
        os.unlink(temp)
    _event(db, user, "upload", saved["path"], {"files": 1, "bytes": size, "dataset": saved["dataset"], "source": "drive"})
    return saved


class ImportBody(BaseModel):
    repo: str
    branch: str | None = None
    into: str = ""


@router.post("/student/workspace/import")
def import_repo(body: ImportBody, user: User = Depends(require_student), db: Session = Depends(get_db)):
    import re
    team_id = _team(user)
    text = body.repo.strip().removesuffix("/").removesuffix(".git")
    match = re.search(r"(?:github\.com/)?([A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100})$", text)
    if not match or not github.REPO_RE.match(match.group(1)):
        raise HTTPException(400, "Paste a GitHub link like https://github.com/your-name/your-project")
    branch = (body.branch or "").strip() or None
    if branch and not re.fullmatch(r"[A-Za-z0-9._/-]{1,100}", branch):
        raise HTTPException(400, "That branch name is not valid.")
    try:
        done = workspace.import_github(team_id, user, match.group(1), branch, body.into)
    except workspace.WorkspaceError as exc:
        raise _fail(exc) from exc
    _event(db, user, "import", match.group(1), {"files": done["files"], "branch": branch, "into": done["into"]})
    return done


@router.post("/student/workspace/reset-database")
def reset_database(user: User = Depends(require_student), db: Session = Depends(get_db)):
    team_id = _team(user)
    running = workspace_run.current(team_id)
    if running and running["status"] != "done":
        raise HTTPException(409, "Wait for the current run to finish.")
    removed = database.forget(workspace_run.keep_name(team_id))
    _event(db, user, "reset_db", "", {"removed": removed})
    return {"removed": removed}


# ------------------------------------------------------------------ AI help

AI_TASK = (
    "Act as a patient programming tutor for a university student who is building their own project in a browser "
    "editor. Answer the student's question about their code. Explain the cause of any error in plain words, point "
    "to the file and line, and suggest the smallest change that fixes it, with a short code snippet. Teach rather "
    "than take over: do not rewrite whole files or write large new features; give the next step and let the "
    "student write it. If the question asks for something unrelated to their project, say you can only help with "
    "their project. Keep the answer under 250 words."
)
AI_SCHEMA = {
    "type": "object",
    "properties": {
        "answer": {"type": "string", "description": "The explanation, in plain words."},
        "steps": {"type": "array", "items": {"type": "string"}, "description": "What to do next, in order."},
        "snippets": {"type": "array", "items": {"type": "object", "properties": {
            "file": {"type": "string"}, "line": {"type": "integer"}, "code": {"type": "string"},
            "why": {"type": "string"}}, "required": ["code", "why"]}},
    },
    "required": ["answer", "steps", "snippets"],
}


def _ai_today(db: Session, user: User) -> int:
    start = now().replace(hour=0, minute=0, second=0, microsecond=0)
    return db.query(WorkspaceEvent).filter(WorkspaceEvent.user_id == user.id, WorkspaceEvent.kind == "ai",
                                           WorkspaceEvent.at >= start).count()


class AskBody(BaseModel):
    question: str = Field(min_length=3, max_length=2000)
    path: str | None = None
    selection: str = Field("", max_length=20_000)
    include_run: bool = True


@router.post("/student/workspace/ai")
def ask_ai(body: AskBody, user: User = Depends(require_student), db: Session = Depends(get_db)):
    team_id = _team(user)
    if not config.GEMINI_API_KEY:
        raise HTTPException(503, "AI help is switched off on this server. Ask your admin to add the Gemini key.")
    if _ai_today(db, user) >= config.WORKSPACE_AI_DAILY:
        raise HTTPException(429, f"You have used today's {config.WORKSPACE_AI_DAILY} AI questions. Try again tomorrow.")
    parts = ["Files in the project: " + ", ".join(f["path"] for f in workspace.files(team_id)[:200])]
    if body.path:
        try:
            current = workspace.read(team_id, body.path)
        except workspace.WorkspaceError as exc:
            raise _fail(exc) from exc
        if current["content"] is not None:
            numbered = "\n".join(f"{i + 1}: {line}" for i, line in enumerate(current["content"][:60_000].splitlines()))
            parts.append(f"Open file {current['path']} (with line numbers):\n{numbered}")
    if body.selection.strip():
        parts.append(f"The part the student selected:\n{body.selection}")
    run_state = workspace_run.current(team_id) if body.include_run else None
    if run_state and run_state.get("status") == "done":
        parts.append(f"Last run ({run_state['label']} {run_state.get('path') or ''}): {run_state.get('note', '')}\n"
                     f"Output:\n{(run_state.get('output') or '')[-4000:]}")
    parts.append(f"The student's question: {body.question}")
    team = db.get(Team, team_id)
    gateway = Gateway(names=[n for m in team.members for n in (m.name, m.login_id)])
    try:
        reply = gateway.ask(AI_TASK, "\n\n".join(parts), AI_SCHEMA, max_output_tokens=1500)
    except AIUnavailable as exc:
        raise HTTPException(503, f"AI help is not available right now: {exc}") from exc
    _event(db, user, "ai", body.path or "", {"question": body.question[:300], "tokens_in": gateway.tokens_in,
                                              "tokens_out": gateway.tokens_out})
    return {**reply, "used_today": _ai_today(db, user), "daily": config.WORKSPACE_AI_DAILY}


# ------------------------------------------------------------------ VS Code and the live review


@router.get("/student/workspace/where-it-runs")
def where_it_runs(user: User = Depends(require_student)):
    return workspace_run.where_it_runs(_team(user))


@router.get("/student/workspace/start-options")
def start_options(user: User = Depends(require_student), db: Session = Depends(get_db)):
    """What a team can start its project space from: the GitHub project it chose for assessment, if any."""
    team_id = _team(user)
    suggestions, seen = [], set()
    subs = (db.query(Submission).filter(Submission.team_id == team_id).order_by(Submission.id.desc()).limit(10).all())
    for sub in subs:
        if sub.repo_full_name.startswith("portal/") or sub.repo_full_name in seen:
            continue
        seen.add(sub.repo_full_name)
        suggestions.append({"repo": sub.repo_full_name, "branch": sub.branch, "why": "the project your team chose"})
    return {"empty": not workspace.files(team_id), "suggestions": suggestions[:3],
            "github_connected": bool(user.github_login)}


@router.get("/student/workspace/manifest")
def manifest(user: User = Depends(require_student)):
    """Every file with its content hash, so VS Code can tell what changed on either side."""
    team_id = _team(user)
    out = []
    root = workspace.folder(team_id)
    for item in workspace.files(team_id):
        digest = None
        if not item["dataset"]:
            try:
                digest = workspace._digest((root / item["path"]).read_bytes())
            except OSError:
                continue
        out.append({**item, "hash": digest})
    return {"version": workspace.head(team_id), "files": out,
            "limits": {"file_kb": config.WORKSPACE_MAX_FILE_KB, "dataset_mb": config.WORKSPACE_DATASET_MAX_MB}}


@router.get("/student/workspace/raw")
def raw_file(path: str, user: User = Depends(require_student)):
    """The file's bytes as they are, for VS Code to write to disk (data files included)."""
    team_id = _team(user)
    try:
        rel = workspace.clean_path(path)
        target = workspace._target(workspace.folder(team_id), rel)
    except workspace.WorkspaceError as exc:
        raise _fail(exc) from exc
    if not target.is_file():
        raise HTTPException(404, f"{rel} is not in the workspace.")
    return FileResponse(target, media_type="application/octet-stream")


@router.get("/ext/me")
def extension_me(user: User = Depends(require_student), db: Session = Depends(get_db)):
    team = db.get(Team, user.team_id) if user.team_id else None
    return {"name": user.name, "login_id": user.login_id, "team": team.name if team else None,
            "team_id": team.id if team else None}


class LocalRun(BaseModel):
    command: str = Field(min_length=1, max_length=2000)
    exit_code: int | None = None
    seconds: float | None = Field(None, ge=0, le=86_400)
    output: str = Field("", max_length=200_000)
    source: str = Field("terminal", pattern="^(terminal|task|debug)$")


IGNORED_COMMANDS = {"cd", "ls", "dir", "pwd", "clear", "cls", "git", "echo", "cat", "type", "code", "mkdir", "rm", "del",
                    "cp", "mv", "copy", "move", "exit", "history", "which", "where", "set", "export"}


@router.post("/student/workspace/local-run")
def local_run(body: LocalRun, user: User = Depends(require_student), db: Session = Depends(get_db)):
    """A compile or run on the student's own computer, reported by the VS Code extension. Shown as reported by
    the student's computer: it is feedback, never a mark."""
    _team(user)
    first = body.command.strip().split()[0].lower().rsplit("/", 1)[-1].rsplit("\\", 1)[-1] if body.command.strip() else ""
    if first in IGNORED_COMMANDS:
        return {"recorded": False}
    recent = (db.query(WorkspaceEvent).filter(WorkspaceEvent.user_id == user.id, WorkspaceEvent.kind == "local_run",
                                              WorkspaceEvent.at >= now() - timedelta(minutes=1)).count())
    if recent >= 30:
        return {"recorded": False}
    _event(db, user, "local_run", "", {"command": body.command[:500], "exit_code": body.exit_code,
                                       "ok": body.exit_code == 0 if body.exit_code is not None else None,
                                       "seconds": body.seconds, "source": body.source,
                                       "output": body.output[-3000:]})
    return {"recorded": True}


@router.get("/student/workspace/live-review")
def read_live_review(user: User = Depends(require_student), db: Session = Depends(get_db)):
    return live_review.state(db, _team(user))


@router.post("/student/workspace/live-review/check")
def check_now(user: User = Depends(require_student)):
    live_review.touch(_team(user))
    return {"queued": True}


@router.post("/student/workspace/live-review/ai")
def ai_now(user: User = Depends(require_student), db: Session = Depends(get_db)):
    team_id = _team(user)
    try:
        live_review.request_ai(team_id, user)
    except live_review.LiveReviewError as exc:
        raise HTTPException(exc.status, str(exc)) from exc
    return live_review.state(db, team_id)


@router.get("/admin/teams/{team_id}/live-review")
def admin_live_review(team_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    if not db.get(Team, team_id):
        raise HTTPException(404, "No such team")
    return live_review.state(db, team_id)


# ------------------------------------------------------------------ VS Code keys


class TokenBody(BaseModel):
    label: str = Field("VS Code", min_length=1, max_length=80)


@router.get("/student/extension-tokens")
def list_tokens(user: User = Depends(require_student), db: Session = Depends(get_db)):
    rows = (db.query(ExtensionToken).filter(ExtensionToken.user_id == user.id, ExtensionToken.revoked.is_(False))
            .order_by(ExtensionToken.created_at.desc()).all())
    return [{"id": r.id, "label": r.label, "created_at": iso(r.created_at), "expires_at": iso(r.expires_at),
             "last_used_at": iso(r.last_used_at), "expired": r.expires_at < now()} for r in rows]


@router.post("/student/extension-tokens")
def make_token(body: TokenBody, user: User = Depends(require_student), db: Session = Depends(get_db)):
    _team(user)
    active = (db.query(ExtensionToken).filter(ExtensionToken.user_id == user.id, ExtensionToken.revoked.is_(False),
                                              ExtensionToken.expires_at > now()).order_by(ExtensionToken.created_at).all())
    for old in active[:max(0, len(active) - 4)]:  # at most 5 keys: each "Open in VS Code" makes one, the oldest goes
        old.revoked = True
    token, digest = new_extension_token()
    row = ExtensionToken(user_id=user.id, token_hash=digest, label=body.label.strip(), expires_at=extension_expiry())
    db.add(row)
    audit(db, user, "extension_key_made", str(user.team_id), {"label": row.label})
    db.commit()
    return {"id": row.id, "token": token, "expires_at": iso(row.expires_at)}


@router.delete("/student/extension-tokens/{token_id}")
def remove_token(token_id: int, user: User = Depends(require_student), db: Session = Depends(get_db)):
    row = db.get(ExtensionToken, token_id)
    if not row or row.user_id != user.id:
        raise HTTPException(404, "No such key")
    row.revoked = True
    audit(db, user, "extension_key_removed", str(user.team_id), {"label": row.label})
    db.commit()
    return {"removed": True}


@router.get("/extension/kl-portal.vsix")
def download_extension():
    if not config.EXTENSION_FILE.is_file():
        raise HTTPException(404, "The VS Code extension has not been packaged on this server yet.")
    return FileResponse(config.EXTENSION_FILE, filename="kl-portal.vsix", media_type="application/octet-stream")


@router.get("/student/workspace/history")
def versions(user: User = Depends(require_student)):
    return workspace.history(_team(user))


@router.get("/student/workspace/download")
def download(user: User = Depends(require_student)):
    team_id = _team(user)
    if not workspace.exists(team_id):
        raise HTTPException(404, "The workspace is empty.")
    try:
        data = workspace.archive(team_id)
    except workspace.WorkspaceError as exc:
        raise _fail(exc) from exc
    stamp = now().strftime("%Y%m%d-%H%M")
    return Response(data, media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="workspace-{stamp}.zip"'})


class RunBody(BaseModel):
    mode: str
    path: str | None = None
    stdin: str = Field("", max_length=20_000)


@router.post("/student/workspace/run")
def run(body: RunBody, user: User = Depends(require_student)):
    try:
        return workspace_run.start(_team(user), user, body.mode, body.path, body.stdin)
    except (workspace_run.RunError, workspace.WorkspaceError) as exc:
        raise _fail(exc) from exc


@router.get("/student/workspace/run")
def run_state(user: User = Depends(require_student)):
    return workspace_run.current(_team(user))


def _shot(team_id: int, name: str) -> FileResponse:
    path = workspace_run.shots_folder(team_id) / name
    if name not in apprun.SHOT_NAMES or not path.is_file():
        raise HTTPException(404, "Screenshot not found.")
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@router.get("/student/workspace/shots/{name}")
def shot(name: str, user: User = Depends(require_student)):
    return _shot(_team(user), name)


@router.post("/student/workspace/lock")
def lock_workspace(user: User = Depends(require_student), db: Session = Depends(get_db)):
    """Lock the latest version of the workspace as the team's project, in place of a GitHub repository."""
    window = _need_open_window(db, user)
    _need_leader(user)
    team_id = user.team_id
    if not workspace.files(team_id):
        raise HTTPException(400, "The workspace is empty. Write or upload your project first.")
    if not has_code(f["path"] for f in workspace.files(team_id)):
        raise HTTPException(400, f"Your workspace {NO_CODE}, then lock.")
    # The steps are advice, not a gate: the review checks everything again, and an admin can reopen the project
    # for changes. What is still open is returned, so the student sees it after submitting.
    left = live_review.lock_blockers(db, team_id)
    with workspace.lock(team_id):
        version = workspace.head(team_id)
        sub = student.place_submission(db, team_id, window, repo_full_name=workspace.repo_name(team_id),
                                       branch="main", commit_sha=version, locked_by=user.id, locked_at=now())
        workspace.tag(team_id, f"locked-{sub.id}", version)
    audit(db, user, "project_locked", f"submission:{sub.id}", {"repo": sub.repo_full_name, "commit": version})
    _event(db, user, "lock", "", {"version": version, "submission": sub.id})
    return {"ok": True, "commit": version, "open_steps": left}


# ------------------------------------------------------------------ what teachers see


def _bucket(at: datetime) -> tuple:
    return (at.date(), at.hour, at.minute // 5)


def summary(db: Session, team_id: int) -> dict:
    """How the team built the project in the portal editor, per student."""
    team = db.get(Team, team_id)
    members = {m.id: m for m in (team.members if team else []) if m.role == "student"}
    events = db.query(WorkspaceEvent).filter(WorkspaceEvent.team_id == team_id).order_by(WorkspaceEvent.at).all()
    people: dict[int, dict] = defaultdict(lambda: {"saves": 0, "files": set(), "buckets": set(), "days": set(),
                                                   "typed": 0, "pasted": 0, "largest_paste": 0, "runs": 0,
                                                   "runs_ok": 0, "uploads": 0, "ai": 0, "imports": 0, "local_runs": 0, "local_ok": 0,
                                    "first": None, "last": None})
    daily: dict[str, int] = defaultdict(int)
    for event in events:
        person = people[event.user_id]
        detail = event.detail or {}
        person["buckets"].add(_bucket(event.at))
        person["days"].add(event.at.date().isoformat())
        person["first"] = person["first"] or event.at
        person["last"] = event.at
        daily[event.at.date().isoformat()] += 1
        if event.kind in ("save", "create"):
            person["saves"] += 1
            person["files"].add(event.path)
            person["typed"] += int(detail.get("typed", 0))
            person["pasted"] += int(detail.get("pasted", 0))
            person["largest_paste"] = max(person["largest_paste"], int(detail.get("largest_paste", 0)))
        elif event.kind == "run":
            person["runs"] += 1
            person["runs_ok"] += 1 if detail.get("ok") else 0
        elif event.kind == "upload":
            person["uploads"] += int(detail.get("files", 0))
        elif event.kind == "ai":
            person["ai"] += 1
        elif event.kind == "local_run":
            person["local_runs"] += 1
            person["local_ok"] += 1 if detail.get("ok") else 0
        elif event.kind == "import":
            person["imports"] += int(detail.get("files", 0))
    history = workspace.history(team_id, 400)
    lines_by_login: dict[str, int] = defaultdict(int)
    for version in history:
        lines_by_login[version["login_id"].lower()] += version["added"]
    rows = []
    for uid, member in members.items():
        person = people.get(uid)
        written = (person["typed"] + person["pasted"]) if person else 0
        share = round(100 * person["pasted"] / written) if person and written else 0
        flags = []
        if person and written >= 2000 and share >= PASTE_FLAG * 100:
            flags.append(f"{share}% of what they wrote was pasted in")
        if person and (person["uploads"] or person["imports"]) and not person["saves"]:
            flags.append("only uploaded or imported files, wrote nothing in the editor")
        rows.append({
            "name": member.name, "login_id": member.login_id, "is_leader": team.leader_id == uid,
            "active": bool(person), "saves": person["saves"] if person else 0,
            "files": len(person["files"]) if person else 0,
            "active_minutes": len(person["buckets"]) * 5 if person else 0,
            "days": len(person["days"]) if person else 0,
            "typed": person["typed"] if person else 0, "pasted": person["pasted"] if person else 0,
            "paste_pct": share, "largest_paste": person["largest_paste"] if person else 0,
            "runs": person["runs"] if person else 0, "runs_ok": person["runs_ok"] if person else 0,
            "uploaded_files": person["uploads"] if person else 0,
            "imported_files": person["imports"] if person else 0,
            "ai_questions": person["ai"] if person else 0,
            "local_runs": person["local_runs"] if person else 0,
            "local_runs_ok": person["local_ok"] if person else 0,
            "lines_added": lines_by_login.get(member.login_id.lower(), 0),
            "first": iso(person["first"]) if person else None, "last": iso(person["last"]) if person else None,
            "flags": flags,
        })
    rows.sort(key=lambda r: (not r["is_leader"], r["login_id"]))
    names = {m.id: m.name for m in members.values()}
    recent = [{"at": iso(e.at), "who": names.get(e.user_id, "Someone"), "kind": e.kind, "path": e.path,
               "detail": e.detail or {}} for e in events[-60:]][::-1]
    return {"team_id": team_id, "used": bool(events), "people": rows, "daily": sorted(daily.items()), "versions": len(history),
            "history": history[:40], "files": len(workspace.files(team_id)), "recent": recent,
            "locked": _locked(db, team_id)}


@router.get("/admin/teams/{team_id}/workspace", dependencies=[Depends(require_admin)])
def admin_summary(team_id: int, db: Session = Depends(get_db)):
    if not db.get(Team, team_id):
        raise HTTPException(404, "Team not found.")
    return summary(db, team_id)
