"""The queue of sandbox runs, shared by every sandbox server.

A run the student starts becomes a row in run_jobs. Sandbox servers take rows from the queue one at a time: the
portal server itself (unless RUN_SANDBOX_HERE=0) and any number of other machines running `python -m app.run_worker`,
which reach the portal over HTTPS with the worker key. A server that stops sending news has its run put back in the
queue, so a crash costs a retry, not a lost run. A team's runs go back to the server that ran it last when that
server is free, so a database kept between runs is found again.
"""
import logging
import shutil
import threading
import time
from datetime import timedelta

from sqlalchemy import func, update
from sqlalchemy.exc import IntegrityError

from . import config, workspace, workspace_run
from .db import SessionLocal, iso, now
from .models import RunJob, RunWorker, Team, User, WorkspaceEvent
from .workspace_run import LABEL, RunError

log = logging.getLogger("runqueue")

PREFER_SECONDS = 20  # how long a run waits for the team's last server before any server may take it
HEARTBEAT_SECONDS = 10
_local_lock = threading.Lock()
_local_threads: list[threading.Thread] = []
_wake = threading.Condition()


# ------------------------------------------------------------------ the student's side


def enqueue(team_id: int, user, mode: str, path: str | None, stdin: str) -> dict:
    path, needs = workspace_run.validate(team_id, mode, path)
    with SessionLocal() as db:
        busy = (db.query(RunJob).filter(RunJob.team_id == team_id, RunJob.mode != "check",
                                        RunJob.status.in_(("queued", "running")))
                .order_by(RunJob.id.desc()).first())
        if busy:
            raise RunError(f"{busy.user.name} is already running {LABEL[busy.mode].lower()}. Wait for it to finish.")
        if not _servers_for(db, needs):
            raise RunError("No sandbox server can run this right now. Ask your admin to start Docker or a sandbox server.")
        last = (db.query(RunJob.worker).filter(RunJob.team_id == team_id, RunJob.mode != "check",
                                               RunJob.worker.isnot(None))
                .order_by(RunJob.id.desc()).first())
        db.add(RunJob(team_id=team_id, user_id=user.id, mode=mode, path=path, stdin=(stdin or "")[:20_000], needs=needs,
                      prefer_worker=last[0] if last else None, note="Waiting for a free sandbox."))
        db.commit()
    with _wake:
        _wake.notify_all()
    return current(team_id)


def enqueue_check(team_id: int) -> bool:
    """Queue the live check of a team's files. False when no server can do it, so the caller checks itself."""
    with SessionLocal() as db:
        if not _servers_for(db, "check"):
            return False
        waiting = db.query(RunJob).filter(RunJob.team_id == team_id, RunJob.mode == "check",
                                          RunJob.status == "queued").first()
        if not waiting:  # a queued check fetches the files when it starts, so one is enough
            team = db.get(Team, team_id)
            db.add(RunJob(team_id=team_id, user_id=team.members[0].id, mode="check", needs="check",
                          note="Waiting for a free checker."))
            db.commit()
    from . import live_review
    live_review.mark_checking(team_id)
    with _wake:
        _wake.notify_all()
    return True


def _servers_for(db, needs: str) -> bool:
    """Is any server able to run it: one seen in the last minute, or this server (which starts on demand)?"""
    wanted = {n for n in needs.split(",") if n}
    if config.RUN_SANDBOX_HERE and wanted <= workspace_run.caps():
        ensure_local_workers()
        return True
    recent = db.query(RunWorker).filter(RunWorker.last_seen >= now() - timedelta(seconds=60)).all()
    # this server's own row can be up to a minute old: when it no longer runs anything, it does not count
    return any(wanted <= set(w.caps or []) for w in recent if w.name != config.WORKER_NAME)


def current(team_id: int) -> dict | None:
    with SessionLocal() as db:
        job = (db.query(RunJob).filter(RunJob.team_id == team_id, RunJob.mode != "check")
               .order_by(RunJob.id.desc()).first())
        if not job:
            return None
        state = dict(job.state or {})
        out = {"id": job.id, "mode": job.mode, "label": LABEL.get(job.mode, job.mode), "path": job.path,
               "by": job.user.name if job.user else "", "status": "waiting" if job.status == "queued" else job.status,
               "started_at": iso(job.created_at), "finished_at": iso(job.finished_at), "note": job.note,
               "ok": job.ok, "seconds": job.seconds, "server": job.worker, "output": state.get("output", ""),
               "result": state.get("result"), "log": state.get("log", []), "exit_code": state.get("exit_code"),
               "cut": state.get("cut", False)}
        if job.status == "queued":
            ahead = db.query(func.count(RunJob.id)).filter(RunJob.status == "queued", RunJob.id < job.id).scalar()
            out["ahead"] = ahead
            if ahead:
                out["note"] = f"Waiting for a free sandbox: {ahead} run{'s' if ahead != 1 else ''} ahead of yours."
        return out


# ------------------------------------------------------------------ the servers' side


def register(db, name: str, caps: list[str], slots: int, busy: int, cpus: int | None = None) -> None:
    values = {"last_seen": now(), "caps": sorted(caps), "slots": slots, "busy": busy, "cpus": cpus}
    if db.execute(update(RunWorker).where(RunWorker.name == name).values(**values)).rowcount == 0:
        try:
            db.add(RunWorker(name=name, **values))
            db.commit()
            return
        except IntegrityError:  # another thread of the same server said hello at the same moment
            db.rollback()
            db.execute(update(RunWorker).where(RunWorker.name == name).values(**values))
    db.commit()


def claim(db, name: str, caps: set[str]) -> RunJob | None:
    """Take the oldest run this server can do. Safe when many servers ask at once: only one update wins."""
    sweep(db)
    waited_enough = now() - timedelta(seconds=PREFER_SECONDS)
    queued = db.query(RunJob).filter(RunJob.status == "queued")
    for job in queued.order_by(RunJob.mode == "check", RunJob.id).limit(40).all():
        if not {n for n in job.needs.split(",") if n} <= caps:
            continue
        if job.prefer_worker and job.prefer_worker != name and job.created_at > waited_enough:
            continue
        won = db.execute(update(RunJob).where(RunJob.id == job.id, RunJob.status == "queued").values(
            status="running", worker=name, claimed_at=now(), heartbeat_at=now(), attempts=RunJob.attempts + 1,
            note="Preparing the sandbox.")).rowcount
        db.commit()
        if won == 1:
            db.refresh(job)
            return job
    return None


def heartbeat(db, job_id: int, name: str, note: str | None = None) -> bool:
    """News from the server running it. False when the run is no longer this server's."""
    values = {"heartbeat_at": now()}
    if note:
        values["note"] = note[:400]
    done = db.execute(update(RunJob).where(RunJob.id == job_id, RunJob.worker == name,
                                           RunJob.status == "running").values(**values)).rowcount
    db.commit()
    return done == 1


def finish(db, job_id: int, name: str, ok: bool, changes: dict, saved: list, seconds: float) -> bool:
    job = db.get(RunJob, job_id)
    if not job or job.worker != name or job.status != "running":
        return False  # it was given to another server after this one went quiet
    if job.mode == "check":
        return _finish_check(db, job, name, ok, changes, seconds)
    user = db.get(User, job.user_id)
    kept = []
    for path, data in saved:
        try:
            path = workspace.clean_path(path)
            if any(part in workspace.GENERATED for part in path.split("/")) or len(data) > workspace.DATASET_MAX:
                continue
            workspace.save_back(job.team_id, user, path, data)
            kept.append(path)
        except (workspace.WorkspaceError, OSError) as exc:
            log.warning("could not keep %s for team %s: %s", path, job.team_id, exc)
    state = {k: changes.get(k) for k in ("output", "log", "exit_code", "cut", "result") if k in changes}
    state["output"] = (state.get("output") or "")[-200_000:]
    job.status, job.ok, job.seconds, job.finished_at = "done", bool(ok), round(seconds, 1), now()
    job.note = (changes.get("note") or ("Finished." if ok else "The run did not finish."))[:400]
    job.state = state
    worker = db.get(RunWorker, name)
    if worker:
        worker.done = (worker.done or 0) + 1
    db.add(WorkspaceEvent(team_id=job.team_id, user_id=job.user_id, kind="run", path=job.path or "",
                          detail={"mode": job.mode, "ok": bool(ok), "seconds": job.seconds,
                                  "exit_code": changes.get("exit_code"), "note": job.note[:300],
                                  "output": state["output"][-3000:], "server": name, "kept": kept}))
    db.commit()
    return True


def _finish_check(db, job: RunJob, name: str, ok: bool, changes: dict, seconds: float) -> bool:
    from . import live_review
    version = (job.state or {}).get("version")
    result = changes.get("checks") if ok and isinstance(changes.get("checks"), dict) else None
    if result and version and isinstance(result.get("counts"), dict):
        result = {**result, "version": version}
    else:
        result = {"error": live_review.FAILED}
    job.status, job.ok, job.seconds, job.finished_at = "done", "error" not in result, round(seconds, 1), now()
    job.note = "Checked." if job.ok else live_review.FAILED
    worker = db.get(RunWorker, name)
    if worker:
        worker.done = (worker.done or 0) + 1
    db.commit()
    live_review.store(job.team_id, result)
    threading.Thread(target=live_review._maybe_ai, args=(job.team_id,), daemon=True).start()
    return True


def mark_version(job_id: int, team_id: int) -> None:
    """Note which version of the files a check is looking at, just before they are copied."""
    with SessionLocal() as db:
        job = db.get(RunJob, job_id)
        if job and job.mode == "check":
            job.state = {"version": workspace.head(team_id)}
            db.commit()


def sweep(db) -> None:
    """Runs whose server went quiet go back in the queue once; after that they end with a message."""
    stale = now() - timedelta(seconds=config.RUN_STALE_SECONDS)
    quiet = (RunJob.status == "running", RunJob.heartbeat_at < stale)
    for job_id, mode, team_id, attempts in db.query(RunJob.id, RunJob.mode, RunJob.team_id, RunJob.attempts) \
            .filter(*quiet).all():
        if attempts < 2:
            values = {"status": "queued", "worker": None, "prefer_worker": None,
                      "note": "The sandbox server running it stopped answering, so it is waiting for another one."}
        else:
            values = {"status": "done", "ok": False, "finished_at": now(),
                      "note": "The run was lost twice because the sandbox servers stopped answering. Start it again."}
        # Only if it is still quiet: another server's sweep may have put it back and a third server taken it since.
        won = db.execute(update(RunJob).where(RunJob.id == job_id, *quiet).values(**values)).rowcount
        db.commit()
        if won and attempts >= 2 and mode == "check":
            from . import live_review
            live_review.store(team_id, {"error": live_review.FAILED})


# ------------------------------------------------------------------ running on the portal server itself


def ensure_local_workers() -> None:
    """Start this server's own sandbox runners (once), unless the admin moved all runs to other servers."""
    if not config.RUN_SANDBOX_HERE:
        return
    with _local_lock:
        if _local_threads:
            return
        for index in range(config.WORKSPACE_PARALLEL_RUNS):
            thread = threading.Thread(target=_local_loop, args=(index,), daemon=True, name=f"run-slot-{index}")
            _local_threads.append(thread)
            thread.start()


_busy = 0
_busy_lock = threading.Lock()
_said_at = 0.0


def _local_loop(index: int) -> None:
    global _busy, _said_at
    name = config.WORKER_NAME
    my_caps, caps_at = set(), 0.0
    while True:
        try:
            if not config.RUN_SANDBOX_HERE:  # switched off: neither say hello nor take anything
                time.sleep(5)
                continue
            if time.time() - caps_at > 60:
                my_caps, caps_at = workspace_run.caps(refresh=True), time.time()
            with SessionLocal() as db:
                if time.time() - _said_at > 5:
                    _said_at = time.time()
                    register(db, name, list(my_caps), config.WORKSPACE_PARALLEL_RUNS, _busy,
                             __import__("os").cpu_count())
                job = claim(db, name, my_caps) if my_caps else None
                if job:
                    task = {"id": job.id, "team_id": job.team_id, "mode": job.mode, "path": job.path, "stdin": job.stdin}
            if not job:
                with _wake:
                    _wake.wait(2)
                continue
            with _busy_lock:
                _busy += 1
            try:
                run_here(task, name)
            finally:
                with _busy_lock:
                    _busy -= 1
        except Exception:
            log.exception("run slot %s", index)
            time.sleep(2)


def run_here(task: dict, name: str) -> None:
    """Run a claimed job on this machine, with the team's files straight from the workspace."""
    team_id, job_id = task["team_id"], task["id"]
    code = config.WORK_DIR / f"ws-{team_id}-{job_id}"
    data = config.WORK_DIR / f"ws-{team_id}-{job_id}-data"
    stop = threading.Event()
    note = {"text": None}

    def beat() -> None:
        while not stop.wait(HEARTBEAT_SECONDS):
            with SessionLocal() as db:
                heartbeat(db, job_id, name, note["text"])

    def progress(text: str) -> None:
        note["text"] = text
        with SessionLocal() as db:
            heartbeat(db, job_id, name, text)

    pulse = threading.Thread(target=beat, daemon=True)
    pulse.start()
    began = time.time()
    try:
        mark_version(job_id, team_id)
        apart, extra = workspace_run.prepare(team_id, task["mode"], code, data)
        ok, changes, saved = workspace_run.execute(task, code, data if apart else None,
                                                   workspace_run.shots_folder(team_id), progress)
        if extra:
            changes["note"] = f"{changes.get('note', '')} {extra}".strip()
    except Exception as exc:
        ok, changes, saved = False, {"note": f"The run stopped unexpectedly: {str(exc)[:200]}"}, []
    finally:
        stop.set()
        shutil.rmtree(code, ignore_errors=True)
        shutil.rmtree(data, ignore_errors=True)
    with SessionLocal() as db:
        finish(db, job_id, name, ok, changes, saved, time.time() - began)


# ------------------------------------------------------------------ what the admin sees


def overview(db) -> dict:
    cutoff = now() - timedelta(seconds=60)
    hour = now() - timedelta(hours=1)
    workers = db.query(RunWorker).order_by(RunWorker.name).all()
    finished = db.query(RunJob).filter(RunJob.status == "done", RunJob.finished_at >= hour).all()
    done = [j for j in finished if j.mode != "check"]
    checks = [j for j in finished if j.mode == "check"]
    waits = sorted((j.claimed_at - j.created_at).total_seconds() for j in done if j.claimed_at)
    return {
        "here": {"name": config.WORKER_NAME, "runs_here": config.RUN_SANDBOX_HERE},
        "servers": [{"name": w.name, "online": w.last_seen >= cutoff, "last_seen": iso(w.last_seen),
                     "sandboxes": w.caps or [], "slots": w.slots, "busy": w.busy if w.last_seen >= cutoff else 0,
                     "cpus": w.cpus, "done": w.done} for w in workers],
        "queued": db.query(func.count(RunJob.id)).filter(RunJob.status == "queued").scalar(),
        "running": db.query(func.count(RunJob.id)).filter(RunJob.status == "running").scalar(),
        "last_hour": {"runs": len(done), "worked": sum(1 for j in done if j.ok),
                      "median_wait_s": round(waits[len(waits) // 2], 1) if waits else None,
                      "slowest_wait_s": round(waits[-1], 1) if waits else None,
                      "checks": len(checks),
                      "check_seconds": round(sum(j.seconds or 0 for j in checks) / len(checks), 1) if checks else None},
    }
