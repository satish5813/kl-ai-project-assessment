import logging
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import IntegrityError

from . import config
from .db import SessionLocal, init_db
from .github import GitHubError
from .pipeline.runner import start_workers
from .routers import admin, auth, runworker, student, workspace
from .seed import ensure_admin

logging.basicConfig(level=logging.INFO)
STATIC = Path(__file__).resolve().parent / "static"


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    try:
        with SessionLocal() as db:
            ensure_admin(db)
    except IntegrityError:  # another server process created the admin at the same moment
        pass
    stop = threading.Event()
    if config.RUN_WORKER:
        start_workers(stop)
    from . import runqueue
    with SessionLocal() as db:
        waiting = db.query(runqueue.RunJob).filter(runqueue.RunJob.status != "done").count()
    if waiting:
        runqueue.ensure_local_workers()
    yield
    stop.set()


app = FastAPI(title="KL AI Project Assessment", lifespan=lifespan)
app.include_router(auth.router)
app.include_router(student.router)
app.include_router(admin.router)
app.include_router(workspace.router)
app.include_router(runworker.router)


@app.exception_handler(GitHubError)
async def github_error(_: Request, exc: GitHubError):
    return JSONResponse(status_code=exc.status, content={"detail": exc.message})


@app.get("/api/health")
def health():
    return {"ok": True, "ai": bool(config.GEMINI_API_KEY)}


if (STATIC / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=STATIC / "assets"), name="assets")


@app.get("/{path:path}", include_in_schema=False)
def spa(path: str):
    if path.startswith("api/"):
        raise HTTPException(404, "Not found")
    index = STATIC / "index.html"
    if not index.exists():
        return JSONResponse({"detail": "The web app is not built yet. Run 'npm run build' in the frontend folder."}, 503)
    # Asked for afresh each time, so an update reaches everyone at once; the files it names change names with each build.
    return FileResponse(index, headers={"Cache-Control": "no-cache"})
