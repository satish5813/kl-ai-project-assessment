"""The live review of a team's workspace, kept up to date while the students work (in the portal or in VS Code).

After a change, the free tool checks run once things go quiet for a few seconds: the same code review tools and
quality checklist as the full review, without the sandbox. Now and then, and when a student asks, Gemini looks at
what changed since its last look and says what is good and what to fix next. How often is set in Settings, so the
cost stays bounded whatever the number of students.
"""
import logging
import shutil
import threading
import traceback
from types import SimpleNamespace

from . import config, workspace
from .ai.gateway import AIUnavailable, Gateway
from .db import SessionLocal, iso, now
from .models import LiveReview, Team, WorkspaceEvent
from .pipeline import code_review, quality, structure
from .pipeline.files import load_sources
from .pipeline.snapshot import StepError, git
from .security import get_settings

log = logging.getLogger("live_review")

CHECK_DELAY = config.LIVE_CHECK_DELAY  # seconds of quiet after a change before the checks run
_guard = threading.Lock()
_check_timers: dict[int, threading.Timer] = {}
_ai_timers: dict[int, threading.Timer] = {}
_running: set[int] = set()
_again: set[int] = set()
_slots = threading.BoundedSemaphore(config.LIVE_PARALLEL)

AI_TASK = (
    "You review a university student team's project while they are still building it. You get what changed since "
    "your last review (or the main files, the first time), the findings of the code checking tools, and the results "
    "of their latest runs. Write a short review a student can act on in the next hour: what is good, the most "
    "important problems with the file and line and how to fix each one, and the next steps. Prefer the few things "
    "that matter most over a long list. Do not write the project for them: a fix is a hint or a few lines at most. "
    "Keep it under 300 words in all."
)
FIRST_LOOK = (
    " This is your first look at the project (often just imported from GitHub). In the summary, say what the "
    "project is and how far it has got. In next_steps, give the first things to do in order, including how to run "
    "it here (name the sandbox from 'Where the portal runs it') and anything missing for that, such as a "
    "requirements.txt or package.json, tests or a README."
)
AI_SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string", "description": "Two or three sentences on where the project stands."},
        "strengths": {"type": "array", "items": {"type": "string"}},
        "issues": {"type": "array", "items": {"type": "object", "properties": {
            "file": {"type": "string"}, "line": {"type": "integer"},
            "severity": {"type": "string", "enum": ["high", "medium", "low"]},
            "problem": {"type": "string"}, "fix": {"type": "string"}}, "required": ["severity", "problem", "fix"]}},
        "next_steps": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["summary", "strengths", "issues", "next_steps"],
}


def _settings(db) -> dict:
    return get_settings(db)["live_review"]


def _row(db, team_id: int) -> LiveReview:
    row = db.get(LiveReview, team_id)
    if not row:
        row = LiveReview(team_id=team_id, status="idle", history=[])
        db.add(row)
        db.flush()
    return row


# ------------------------------------------------------------------ scheduling


def touch(team_id: int) -> None:
    """A file changed: check again once the team has been quiet for CHECK_DELAY seconds."""
    with _guard:
        old = _check_timers.pop(team_id, None)
        if old:
            old.cancel()
        timer = threading.Timer(CHECK_DELAY, _check_soon, args=(team_id,))
        timer.daemon = True
        _check_timers[team_id] = timer
        timer.start()


def _check_soon(team_id: int) -> None:
    """The team has gone quiet: put a check in the shared queue, where any sandbox server can do it. When no server
    can take it (none running, or none has the tools), check here as before."""
    with _guard:
        _check_timers.pop(team_id, None)
    from . import runqueue
    try:
        if runqueue.enqueue_check(team_id):
            return
    except Exception:
        log.exception("could not queue the live check for team %s", team_id)
    _check_here(team_id)


def _check_here(team_id: int) -> None:
    with _guard:
        if team_id in _running:
            _again.add(team_id)  # a check is under way: run once more when it ends
            return
        _running.add(team_id)
    try:
        while True:
            check(team_id)
            with _guard:
                if team_id not in _again:
                    _running.discard(team_id)
                    break
                _again.discard(team_id)
    except Exception:
        with _guard:
            _running.discard(team_id)
        raise
    _maybe_ai(team_id)


def _schedule_ai(team_id: int, seconds: float) -> None:
    with _guard:
        if team_id in _ai_timers:
            return
        timer = threading.Timer(max(seconds, 1), _ai_due, args=(team_id,))
        timer.daemon = True
        _ai_timers[team_id] = timer
        timer.start()


def _ai_due(team_id: int) -> None:
    with _guard:
        _ai_timers.pop(team_id, None)
    _maybe_ai(team_id)


def _maybe_ai(team_id: int) -> None:
    """Start the automatic AI review when it is due, or set a timer for when it will be."""
    if not config.GEMINI_API_KEY:
        return
    with SessionLocal() as db:
        every = int(_settings(db).get("ai_every_minutes") or 0)
        row = db.get(LiveReview, team_id)
        if every <= 0 or not row or not row.version or row.version == row.ai_version or row.status != "idle":
            return
        if not _has_room(db, row):
            return
        waited = (now() - row.ai_at).total_seconds() if row.ai_at else None
        if waited is not None and waited < every * 60:
            _schedule_ai(team_id, every * 60 - waited)
            return
    ai_review(team_id, asked_by=None)


def _has_room(db, row: LiveReview) -> bool:
    today = now().strftime("%Y-%m-%d")
    used = row.ai_today if row.ai_day == today else 0
    return used < int(_settings(db).get("ai_daily_per_team") or 0)


# ------------------------------------------------------------------ the tool checks


def check(team_id: int) -> dict | None:
    """Run the free tool checks on the team's current files and store the result."""
    copy = config.WORK_DIR / f"live-{team_id}"
    data = config.WORK_DIR / f"live-{team_id}-data"
    with SessionLocal() as db:
        row = _row(db, team_id)
        row.status = "checking"
        db.commit()
    result = None
    try:
        with _slots:
            version = workspace.head(team_id)
            workspace.export_split(team_id, copy, data)
            result = _tool_checks(team_id, copy)
            result["version"] = version
    except Exception:
        log.error("live check failed for team %s: %s", team_id, traceback.format_exc())
        result = {"error": FAILED}
    finally:
        shutil.rmtree(copy, ignore_errors=True)
        shutil.rmtree(data, ignore_errors=True)
    store(team_id, result)
    return result


FAILED = "The checks could not run this time. They will run again after the next change."


def mark_checking(team_id: int) -> None:
    with SessionLocal() as db:
        row = _row(db, team_id)
        if row.status == "idle":
            row.status = "checking"
        db.commit()


def store(team_id: int, result: dict) -> None:
    """Keep a check's result (from this server or another one) and add it to the team's trend."""
    with SessionLocal() as db:
        row = _row(db, team_id)
        if row.status == "checking":
            row.status = "idle"
        if "error" not in result:
            row.version = result.pop("version")
            row.checks = result
            row.checked_at = now()
            counts = result["counts"]
            history = list(row.history or [])
            if not history or history[-1]["version"] != row.version:
                history.append({"at": iso(row.checked_at), "version": row.version, **counts,
                                "quality_pct": result["quality"]["met_pct"] if result.get("quality") else None})
            row.history = history[-60:]
        else:
            row.checks = {**(row.checks or {}), "error": result["error"]}
        db.commit()


def _tool_checks(team_id: int, root) -> dict:
    sources = load_sources(root)
    ctx = SimpleNamespace(root=root, sources=sources, facts={}, sub=SimpleNamespace(id=f"live{team_id}"))
    _, review = code_review.run(ctx, semgrep=False)  # Semgrep runs in the full review; it is too slow here
    try:
        _, shape = structure.run(ctx)
    except Exception:
        shape = {}
    tests = [s for s in sources if s.is_test]
    test_facts = {"test_files": len(tests), "executed": False, "files": [s.path for s in tests[:30]],
                  "test_functions": sum(len(code_review.TEST_FUNC.findall(s.text)) for s in tests)}
    try:
        checklist = quality.build(ctx, {"review": review, "tests": test_facts, "structure": shape})
    except Exception:
        checklist = None
    findings = review.get("findings", [])
    return {
        "counts": review["counts"],
        "code_files": review["code_files"],
        "code_lines": review["code_lines"],
        "tools": review["tools"],
        "secrets": review["secrets"],
        "avg_complexity": review["avg_complexity"],
        "findings": findings[:60],
        "test_files": len(tests),
        "languages": shape.get("languages") if isinstance(shape, dict) else None,
        "quality": {"met_pct": checklist["met_pct"], "met": checklist["met"], "partly": checklist["partly"],
                    "missed": checklist["missed"], "checked": checklist["checked"],
                    "items": [i for g in checklist["groups"] for i in g.get("items", [])
                              if i.get("status") in ("bad", "warn")][:12],
                    "completeness": {k: checklist["completeness"][k] for k in
                                     ("functions", "implemented", "implemented_pct", "not_implemented_count")}}
        if checklist else None,
    }


# ------------------------------------------------------------------ the AI review


class LiveReviewError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def request_ai(team_id: int, user) -> None:
    """A student asked for an AI review now. Runs in the background."""
    if not config.GEMINI_API_KEY:
        raise LiveReviewError("AI review is switched off on this server.", 503)
    with SessionLocal() as db:
        row = _row(db, team_id)
        if row.status != "idle":
            raise LiveReviewError("A review is already running. It will show here when it is done.", 409)
        if not row.version:
            raise LiveReviewError("Nothing to review yet: add your project's files first.", 409)
        if row.version == row.ai_version:
            raise LiveReviewError("Nothing has changed since the last AI review.", 409)
        if not _has_room(db, row):
            raise LiveReviewError("Your team has used today's AI reviews. The tool checks still run after every change.", 429)
        if row.ai_at and (now() - row.ai_at).total_seconds() < 120:
            raise LiveReviewError("Wait two minutes between AI reviews.", 429)
        row.status = "reviewing"
        db.commit()
    threading.Thread(target=ai_review, args=(team_id, user.id, True), daemon=True).start()


def ai_review(team_id: int, asked_by: int | None, claimed: bool = False) -> None:
    with SessionLocal() as db:
        row = _row(db, team_id)
        if not claimed:
            if row.status != "idle":
                return
            row.status = "reviewing"
            db.commit()
        team = db.get(Team, team_id)
        title = team.project_title if team else ""
        names = [n for m in team.members for n in (m.name, m.login_id, m.github_login)] if team else []
        previous, checks = row.ai_version, row.checks or {}
        runs = (db.query(WorkspaceEvent).filter(WorkspaceEvent.team_id == team_id,
                                                WorkspaceEvent.kind.in_(("run", "local_run")))
                .order_by(WorkspaceEvent.at.desc()).limit(5).all())
        run_text = "\n\n".join(_run_line(e) for e in runs) or "No runs yet."
    version = workspace.head(team_id)
    gateway = Gateway(names=names)
    outcome, error = None, None
    try:
        from .workspace_run import where_it_runs
        plan = where_it_runs(team_id)
        runs_in = "\n".join(f"- {r['what']}: {r['where']} ({r['how']})" for r in plan["rows"]) or "- nothing runnable yet"
        runs_in += "".join(f"\n- note: {n}" for n in plan["notes"])
        material = (f"Project title: {title or 'not given'}\n\nWhere the portal runs it:\n{runs_in}\n\n"
                    f"{_changes(team_id, previous)}\n\nTool findings ({checks.get('counts')}):\n"
                    + "\n".join(f"{f['file']}:{f['line']} [{f['severity']}] {f['tool']} {f['rule']}: {f['message']}"
                                for f in (checks.get("findings") or [])[:20])
                    + f"\n\nLatest runs:\n{run_text}")
        outcome = gateway.ask(AI_TASK + (FIRST_LOOK if previous is None else ""), material, AI_SCHEMA,
                              max_output_tokens=1800)
    except (AIUnavailable, StepError, OSError) as exc:
        error = str(exc)[:200]
    with SessionLocal() as db:
        row = _row(db, team_id)
        row.status = "idle"
        if outcome:
            today = now().strftime("%Y-%m-%d")
            row.ai_today = (row.ai_today if row.ai_day == today else 0) + 1
            row.ai_day = today
            row.ai_version, row.ai_at = version, now()
            prices = get_settings(db)["ai_prices"]
            usd = (gateway.tokens_in * prices["input_usd_per_million"]
                   + gateway.tokens_out * prices["output_usd_per_million"]) / 1e6
            row.ai = {**outcome, "asked_by": asked_by, "first": previous is None, "tokens_in": gateway.tokens_in,
                      "tokens_out": gateway.tokens_out, "inr": round(usd * prices["usd_to_inr"], 2)}
        elif error:
            row.ai = {**(row.ai or {}), "error": f"The AI review did not finish: {error}"}
        db.commit()


def _run_line(event: WorkspaceEvent) -> str:
    d = event.detail or {}
    where = "on the student's computer" if event.kind == "local_run" else "in the portal sandbox"
    what = d.get("command") or f"{d.get('mode', 'run')} {event.path}".strip()
    return (f"{what} ({where}) exit code {d.get('exit_code')}, ok={d.get('ok')}\n"
            f"{(d.get('output') or d.get('note') or '')[-1500:]}")


def _changes(team_id: int, since: str | None) -> str:
    root = workspace.folder(team_id)
    if since:
        try:
            diff = git(["diff", "--no-color", "-U2", f"{since}..HEAD", "--", "."], cwd=root)
            if diff.strip():
                return "What changed since the last review (git diff):\n" + diff[:40_000]
        except StepError:
            pass  # that version was folded into a later one: look at the files instead
    parts, used = [], 0
    files = [f for f in workspace.files(team_id) if not f["dataset"]]
    files.sort(key=lambda f: (f["path"].count("/"), -f["size"]))
    for item in files:
        if used > 40_000:
            break
        try:
            current = workspace.read(team_id, item["path"])
        except workspace.WorkspaceError:
            continue
        if current["content"] is None:
            continue
        text = current["content"][:12_000]
        parts.append(f"--- {item['path']}\n{text}")
        used += len(text)
    return "The project's main files:\n" + "\n\n".join(parts)


# ------------------------------------------------------------------ what the screens show


def _latest_test_run(db, team_id: int) -> bool | None:
    for e in (db.query(WorkspaceEvent).filter(WorkspaceEvent.team_id == team_id, WorkspaceEvent.kind == "run")
              .order_by(WorkspaceEvent.at.desc()).limit(50)):
        if (e.detail or {}).get("mode") == "tests":
            return (e.detail or {}).get("ok")
    return None


def review_points(db, sub) -> dict:
    """The review's "what to fix" list as points the team works through after the review. Each point the tools can
    see is re-checked against the latest check of the workspace, so it ticks itself once the fix is saved; the rest
    the team marks done by hand."""
    from .pipeline import improve
    report = improve.for_report(sub.report) or {}
    reviewed = report.get("review", {}).get("findings", [])
    row = db.get(LiveReview, sub.team_id)
    checks = (row.checks or {}) if row else {}
    live = checks.get("findings") if checks.get("counts") else None
    # ponytail: live keeps the first 60 findings; a point whose findings all fall past them shows as fixed
    live_keys = {(f["tool"], f["rule"], f["file"]) for f in live or []}
    marks = {}
    events = db.query(WorkspaceEvent).filter(WorkspaceEvent.team_id == sub.team_id, WorkspaceEvent.kind == "point")
    if getattr(sub, "locked_at", None):  # ticks from before a submission belong to an earlier review
        events = events.filter(WorkspaceEvent.at >= sub.locked_at)
    for e in events.order_by(WorkspaceEvent.at):
        marks[e.path] = {"done": (e.detail or {}).get("done"), "by": e.user.name if e.user else None, "at": iso(e.at)}
    tests_ok = _latest_test_run(db, sub.team_id)
    points = []
    for i, item in enumerate(report.get("improvements") or []):
        key = f"{sub.id}-{i}"
        spots = {(w.rsplit(":", 1)[0], w.rsplit(":", 1)[-1]) for w in item.get("where") or []}
        found = {(f["tool"], f["rule"], f["file"]) for f in reviewed
                 if (f["file"], str(f.get("line", f.get("line_start", 1)))) in spots}
        title = item["title"].lower()
        check, left = "manual", None
        if found and live is not None:
            check, left = "auto", len(found & live_keys)
        elif title == "add automated tests" and live is not None:
            check, left = "auto", 0 if checks.get("test_files") else 1
        elif ("failing test" in title or "tests runnable" in title) and tests_ok is not None:
            check, left = "auto", 0 if tests_ok else 1
        mark = marks.get(key) or {}
        status = ("fixed" if left == 0 else "open") if check == "auto" else ("done" if mark.get("done") else "open")
        points.append(dict(item, key=key, check=check, status=status, left=left,
                           marked_by=mark.get("by") if mark.get("done") else None))
    return {"points": points, "closed": sum(p["status"] != "open" for p in points), "total": len(points),
            "checked_at": iso(row.checked_at) if row else None,
            "checking": bool(row and row.status == "checking")}


def lock_blockers(db, team_id: int) -> list[str]:
    """What still stands between the team and locking its workspace: the same rules as the student's Steps.
    The latest version must be checked with no "must fix" (high) problem left, and the project must have run."""
    row = db.get(LiveReview, team_id)
    left = []
    with _guard:
        checking = team_id in _check_timers or team_id in _running
    if checking or not row or row.status == "checking" or not (row.checks or {}).get("counts") \
            or row.version != workspace.head(team_id):
        left.append("wait for the check of your latest change")
    else:
        fresh = (row.ai or {}).get("issues", []) if row.ai_version == row.version else []
        must = row.checks["counts"]["high"] + sum(1 for i in fresh if i.get("severity") == "high")
        if must:
            left.append(f'fix the {must} "must fix" problem{"" if must == 1 else "s"} and save')
    latest = {}
    for e in (db.query(WorkspaceEvent).filter(WorkspaceEvent.team_id == team_id, WorkspaceEvent.kind == "run")
              .order_by(WorkspaceEvent.at.desc()).limit(50)):
        mode = (e.detail or {}).get("mode")
        if mode in ("tests", "app"):
            latest.setdefault(mode, (e.detail or {}).get("ok"))
    if any(ok is False for ok in latest.values()):
        left.append("make the tests or the app run without failing")
    elif not any(latest.values()):
        left.append("run the tests or start the app once")
    return left


def state(db, team_id: int) -> dict:
    row = db.get(LiveReview, team_id)
    runs = (db.query(WorkspaceEvent).filter(WorkspaceEvent.team_id == team_id,
                                            WorkspaceEvent.kind.in_(("run", "local_run")))
            .order_by(WorkspaceEvent.at.desc()).limit(8).all())
    settings = _settings(db)
    today = now().strftime("%Y-%m-%d")
    pending = None
    with _guard:
        if team_id in _check_timers or team_id in _running:
            pending = "checking"
    return {
        "status": pending or (row.status if row else "idle"),
        "version": row.version if row else None,
        "checked_at": iso(row.checked_at) if row and row.checked_at else None,
        "checks": row.checks if row else None,
        "ai": row.ai if row else None,
        "ai_at": iso(row.ai_at) if row and row.ai_at else None,
        "ai_current": bool(row and row.version and row.version == row.ai_version),
        "ai_enabled": bool(config.GEMINI_API_KEY),
        "ai_every_minutes": settings.get("ai_every_minutes"),
        "ai_used_today": (row.ai_today if row and row.ai_day == today else 0),
        "ai_daily": settings.get("ai_daily_per_team"),
        "history": (row.history or [])[-30:] if row else [],
        "runs": [{"at": iso(e.at), "kind": e.kind, "by": e.user.name if e.user else "",
                  "path": e.path, **{k: (e.detail or {}).get(k) for k in
                                     ("command", "exit_code", "ok", "seconds", "mode", "note")},
                  "output": ((e.detail or {}).get("output") or "")[-2000:]} for e in runs],
        "server_time": iso(now()),
    }
