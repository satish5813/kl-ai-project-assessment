"""How sandbox servers on other machines take runs from the portal: claim a run, download its files, send news,
send the result. Every call carries the worker key."""
import base64
import hmac
import re
import shutil
import tarfile
import tempfile

from fastapi import APIRouter, Depends, Header, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from starlette.background import BackgroundTask

from .. import config, runqueue, workspace_run
from ..db import get_db
from ..models import RunJob, User
from ..security import audit, require_admin

router = APIRouter(prefix="/api", tags=["sandbox servers"])
NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,59}$")
SHOT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,80}\.png$")
KNOWN_CAPS = {"python", "javascript", "java", "php", "app", "check"}


def need_worker(x_worker_key: str | None = Header(default=None)) -> None:
    if not x_worker_key or not hmac.compare_digest(x_worker_key, config.worker_key()):
        raise HTTPException(401, "Wrong worker key")


class Hello(BaseModel):
    name: str
    caps: list[str] = []
    slots: int = Field(1, ge=1, le=256)
    busy: int = Field(0, ge=0, le=256)
    cpus: int | None = None


def _name(name: str) -> str:
    if not NAME.match(name):
        raise HTTPException(400, "Server names use letters, digits, dot, dash and underscore.")
    if name == config.WORKER_NAME and config.RUN_SANDBOX_HERE:
        raise HTTPException(409, "That name is the portal server's own. Give this sandbox server another name.")
    return name


@router.post("/worker/claim", dependencies=[Depends(need_worker)])
def claim(body: Hello, db: Session = Depends(get_db)):
    name = _name(body.name)
    caps = set(body.caps) & KNOWN_CAPS
    runqueue.register(db, name, sorted(caps), body.slots, body.busy, body.cpus)
    job = runqueue.claim(db, name, caps) if body.busy < body.slots else None
    if not job:
        return {"job": None}
    return {"job": {"id": job.id, "team_id": job.team_id, "mode": job.mode, "path": job.path, "stdin": job.stdin}}


def _mine(db: Session, job_id: int, name: str) -> RunJob:
    job = db.get(RunJob, job_id)
    if not job or job.worker != name or job.status != "running":
        raise HTTPException(409, "This run is not yours any more.")
    return job


@router.get("/worker/jobs/{job_id}/files", dependencies=[Depends(need_worker)])
def files(job_id: int, name: str, db: Session = Depends(get_db)):
    """The team's files for the run, as a .tar.gz with code/ and, when kept apart, data/."""
    job = _mine(db, job_id, name)
    temp = tempfile.mkdtemp(prefix=f"pa-bundle-{job_id}-", dir=config.WORK_DIR)
    code, data = f"{temp}/code", f"{temp}/data"
    from pathlib import Path
    runqueue.mark_version(job.id, job.team_id)
    apart, extra = workspace_run.prepare(job.team_id, job.mode, Path(code), Path(data))
    archive = f"{temp}.tar.gz"
    with tarfile.open(archive, "w:gz", compresslevel=3) as tar:
        tar.add(code, arcname="code")
        if apart:
            tar.add(data, arcname="data")
    shutil.rmtree(temp, ignore_errors=True)

    def clean() -> None:
        Path(archive).unlink(missing_ok=True)
    return FileResponse(archive, media_type="application/gzip", filename=f"run-{job_id}.tar.gz",
                        headers={"X-Data-Apart": "1" if apart else "0", "X-Note": extra[:200]},
                        background=BackgroundTask(clean))


class News(BaseModel):
    name: str
    note: str | None = Field(None, max_length=400)


@router.post("/worker/jobs/{job_id}/news", dependencies=[Depends(need_worker)])
def news(job_id: int, body: News, db: Session = Depends(get_db)):
    return {"yours": runqueue.heartbeat(db, job_id, body.name, body.note)}


class Saved(BaseModel):
    path: str
    data: str  # base64


class Shot(BaseModel):
    name: str
    data: str  # base64 PNG


class Result(BaseModel):
    name: str
    ok: bool
    seconds: float = Field(ge=0)
    changes: dict
    saved: list[Saved] = []
    shots: list[Shot] = Field([], max_length=40)


@router.post("/worker/jobs/{job_id}/finish", dependencies=[Depends(need_worker)])
def finish(job_id: int, body: Result, db: Session = Depends(get_db)):
    job = _mine(db, job_id, body.name)
    if job.mode == "app":
        out = workspace_run.shots_folder(job.team_id)
        shutil.rmtree(out, ignore_errors=True)
        out.mkdir(parents=True, exist_ok=True)
        for shot in body.shots:
            if SHOT.match(shot.name):
                (out / shot.name).write_bytes(base64.b64decode(shot.data))
    saved = [(item.path, base64.b64decode(item.data)) for item in body.saved]
    return {"recorded": runqueue.finish(db, job_id, body.name, body.ok, body.changes, saved, body.seconds)}


# ------------------------------------------------------------------ the admin's view


@router.get("/admin/run-servers")
def servers(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    return runqueue.overview(db)


@router.post("/admin/run-servers/key")
def reveal_key(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    audit(db, admin, "worker_key_shown")
    db.commit()
    return {"key": config.worker_key()}
