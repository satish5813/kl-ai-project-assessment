"""Admin only: set the window and its times, start processing, open interviews, approve marks."""
import csv
import io
import secrets
import threading

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, defer, selectinload

from .. import config, live_review
from ..db import SessionLocal, get_db, iso, now, parse_iso
from ..models import AuditLog, Submission, Team, User, Window
from ..pipeline import apprun, code_review, database, improve, jplag, sandbox, sonar
from ..pipeline.runner import queue_window, refresh_run
from ..security import (
    DEFAULT_SETTINGS,
    audit,
    get_settings,
    grade_for,
    hash_password,
    require_admin,
    save_setting,
)
from .student import shot_file, window_json

router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(require_admin)])


class WindowBody(BaseModel):
    title: str | None = None
    opens_at: str | None = None
    closes_at: str | None = None
    auto_process: bool | None = None
    interview_minutes: int | None = None


def _apply(window: Window, body: WindowBody) -> None:
    if body.title is not None:
        if not body.title.strip():
            raise HTTPException(400, "Give the window a title.")
        window.title = body.title.strip()[:160]
    try:
        if body.opens_at is not None:
            window.opens_at = parse_iso(body.opens_at)
        if body.closes_at is not None:
            window.closes_at = parse_iso(body.closes_at)
    except ValueError as exc:
        raise HTTPException(400, "Enter valid opening and closing times.") from exc
    if body.auto_process is not None:
        window.auto_process = body.auto_process
    if body.interview_minutes is not None:
        if not 5 <= body.interview_minutes <= 180:
            raise HTTPException(400, "Interview time must be between 5 and 180 minutes.")
        window.interview_minutes = body.interview_minutes
    if window.opens_at is None or window.closes_at is None or window.closes_at <= window.opens_at:
        raise HTTPException(400, "The closing time must be after the opening time.")


def _counts(db: Session, window_id: int) -> dict:
    counts = {key: 0 for key in ("locked", "queued", "processing", "reviewed", "approved", "failed")}
    for sub in db.query(Submission).filter(Submission.window_id == window_id).all():
        counts[sub.status] = counts.get(sub.status, 0) + 1
    return counts


@router.get("/overview")
def overview(db: Session = Depends(get_db)):
    return {
        "server_time": iso(now()),
        "ai": {"enabled": bool(config.GEMINI_API_KEY), "model": config.GEMINI_MODEL},
        "github_oauth": bool(config.GITHUB_CLIENT_ID),
        "students": db.query(User).filter(User.role == "student").count(),
        "teams": db.query(Team).count(),
        "windows": [dict(window_json(w), counts=_counts(db, w.id))
                    for w in db.query(Window).order_by(Window.opens_at.desc()).all()],
    }


def _version(package: str) -> str | None:
    from importlib import metadata
    try:
        return metadata.version(package)
    except metadata.PackageNotFoundError:
        return None


@router.get("/tools")
def tools():
    """Which checking tools are really installed on this server, and which are not yet."""
    import shutil
    import subprocess
    git_version = None
    if shutil.which("git"):
        git_version = subprocess.run(["git", "--version"], capture_output=True, text=True).stdout.strip().replace("git version ", "")
    rows = [
        ("Code input", "Git", "Takes the locked commit; reads branches, commits and each member's work", git_version, "installed"),
        ("Code review", "Ruff", "Bugs, unused code and complexity (Python)", _version("ruff"), "installed"),
        ("Code review", "Bandit", "Security problems (Python)", _version("bandit"), "installed"),
        ("Code review", "Radon", "Function complexity (Python)", _version("radon"), "installed"),
        ("Code review", "Secrets scan", "Passwords and keys left in code (all languages)", "built in", "installed"),
        ("Plagiarism", "Fingerprint matcher", "Compares every project with the others (winnowing, all languages)", "built in", "installed"),
        ("AI detection", "AI-signal rule engine", "AI tool traces, pasted chat text, very large single commits", "built in", "installed"),
        ("AI detection", f"Gemini ({config.GEMINI_MODEL})", "Second estimate of AI-written code, and the four review agents",
         "key set" if config.GEMINI_API_KEY else None, "needs_key"),
        ("Structure", "Structure mapper", "Folders, languages, frameworks, infrastructure", "built in", "installed"),
        ("Code difference", "Git history analysis", "Code added and removed month by month, per member", "built in", "installed"),
        ("Plagiarism", "JPlag", "Structure-based matching that survives renamed variables (Java, Python, C/C++, JS and more)",
         jplag.version(), "planned"),
        ("Code review", "Semgrep", "Security and bug rules for many languages",
         _version("semgrep") if code_review.semgrep_ready() else None, "planned"),
        ("Code review", "SonarQube", "Bugs, vulnerabilities, code smells and duplication for many languages (shown to the admin; does not change marks)",
         sonar.version(), "planned"),
        *_sandbox_rows(),
    ]
    out = []
    for purpose, name, does, version, kind in rows:
        state = "installed" if version else ("needs_key" if kind == "needs_key" else "planned" if kind == "planned" else "missing")
        out.append({"purpose": purpose, "name": name, "does": does, "version": version, "state": state})
    return out


@router.post("/windows")
def create_window(body: WindowBody, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    if not body.title or not body.opens_at or not body.closes_at:
        raise HTTPException(400, "Enter a title, an opening time and a closing time.")
    window = Window(title="", opens_at=None, closes_at=None, created_by=admin.id)
    _apply(window, body)
    db.add(window)
    db.flush()
    audit(db, admin, "window_created", f"window:{window.id}", body.model_dump(exclude_none=True))
    db.commit()
    return window_json(window)


def _window(db: Session, window_id: int) -> Window:
    window = db.get(Window, window_id)
    if not window:
        raise HTTPException(404, "Window not found.")
    return window


@router.patch("/windows/{window_id}")
def update_window(window_id: int, body: WindowBody, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    window = _window(db, window_id)
    _apply(window, body)
    audit(db, admin, "window_updated", f"window:{window.id}", body.model_dump(exclude_none=True))
    db.commit()
    return window_json(window)


@router.post("/windows/{window_id}/start-processing")
def start_processing(window_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    window = _window(db, window_id)
    queued = queue_window(db, window)
    audit(db, admin, "processing_started", f"window:{window.id}", {"queued": queued})
    db.commit()
    return {"queued": queued}


@router.post("/windows/{window_id}/recheck-plagiarism")
def recheck_plagiarism(window_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    """Compare every reviewed project of this assessment with every other one again."""
    from ..pipeline import plagiarism
    window = _window(db, window_id)
    reviewed = db.query(Submission).filter(Submission.window_id == window.id,
                                           Submission.status.in_(("reviewed", "approved"))).count()
    if reviewed > config.PLAGIARISM_INLINE_LIMIT:
        # A large batch takes minutes (JPlag reads every project), so it runs in the background.
        admin_id = admin.id

        def work():
            if not plagiarism.RECHECK_LOCK.acquire(blocking=False):
                return
            try:
                with SessionLocal() as session:
                    result = plagiarism.recheck(session, window_id)
                    session.add(AuditLog(user_id=admin_id, action="plagiarism_rechecked", target=f"window:{window_id}", detail=result))
                    session.commit()
            finally:
                plagiarism.RECHECK_LOCK.release()
        threading.Thread(target=work, daemon=True, name="plagiarism-recheck").start()
        return {"started": True, "projects": reviewed}
    result = plagiarism.recheck(db, window.id)
    audit(db, admin, "plagiarism_rechecked", f"window:{window.id}", result)
    db.commit()
    return result


class OpenBody(BaseModel):
    open: bool


@router.post("/windows/{window_id}/interviews")
def set_interviews(window_id: int, body: OpenBody, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    window = _window(db, window_id)
    window.interviews_open = body.open
    audit(db, admin, "interviews_opened" if body.open else "interviews_closed", f"window:{window.id}")
    db.commit()
    return window_json(window)


def _cost(sub: Submission, prices: dict) -> dict:
    usd = (sub.tokens_in or 0) / 1e6 * prices["input_usd_per_million"] + \
        (sub.tokens_out or 0) / 1e6 * prices["output_usd_per_million"]
    return {"tokens_in": sub.tokens_in or 0, "tokens_out": sub.tokens_out or 0, "usd": round(usd, 4),
            "inr": round(usd * prices["usd_to_inr"], 2)}


def _row(sub: Submission, prices: dict) -> dict:
    scored = [i for i in sub.interviews if i.status == "scored"]
    return {
        "cost": _cost(sub, prices),
        "project_title": sub.team.project_title, "batch": sub.team.batch,
        "leader": next((m.name for m in sub.team.members if m.id == sub.team.leader_id), None),
        "id": sub.id, "team": sub.team.name, "section": sub.team.section, "branch_name": sub.team.branch,
        "repo": sub.repo_full_name, "branch": sub.branch, "commit": sub.commit_sha[:7], "status": sub.status,
        "locked_at": iso(sub.locked_at), "project_type": sub.project_type,
        "plagiarism_pct": sub.plagiarism_pct, "ai_content_pct": sub.ai_content_pct,
        "suggested_total": sub.suggested_total, "suggested_grade": sub.suggested_grade,
        "final_total": sub.final_total, "final_grade": sub.final_grade,
        "interviews_done": len(scored), "interviews_total": len(sub.interviews),
        "interview_avg": round(sum(i.total for i in scored) / len(scored), 1) if scored else None,
        "stages_done": sum(1 for s in sub.stages if s.status in ("done", "skipped", "failed")),
        "stages_total": len(sub.stages),
        "current_stage": next((s.name for s in sub.stages if s.status == "running"), None),
        "error": sub.error,
    }


@router.get("/submissions")
def submissions(window_id: int, db: Session = Depends(get_db)):
    subs = db.query(Submission).filter(Submission.window_id == window_id).order_by(Submission.locked_at).all()
    locked_teams = {s.team_id for s in subs}
    missing = [t.name for t in db.query(Team).order_by(Team.name).all() if t.id not in locked_teams]
    prices = get_settings(db)["ai_prices"]
    rows = [_row(s, prices) for s in subs]
    return {"rows": rows, "teams_not_locked": missing,
            "cost_total": {"usd": round(sum(r["cost"]["usd"] for r in rows), 4),
                           "inr": round(sum(r["cost"]["inr"] for r in rows), 2)}}


SORTS = {
    "recent": (Submission.locked_at.desc(), Submission.id.desc()),
    "team": (Team.name, Submission.id),
    "score_high": (func.coalesce(Submission.final_total, Submission.suggested_total, -1).desc(), Submission.id),
    "score_low": (func.coalesce(Submission.final_total, Submission.suggested_total, 1000), Submission.id),
    "plagiarism": (func.coalesce(Submission.plagiarism_pct, -1).desc(), Submission.id),
    "ai": (func.coalesce(Submission.ai_content_pct, -1).desc(), Submission.id),
}


@router.get("/projects")
def projects(window_id: int, q: str = "", branch: str = "", batch: str = "", section: str = "", status: str = "",
             sort: str = "recent", page: int = 1, size: int = 24, db: Session = Depends(get_db)):
    """One page of projects. Searching and filtering happen in the database, so 1,000+ teams stay fast."""
    size = max(6, min(size, 96))
    base = db.query(Submission).join(Team, Team.id == Submission.team_id).filter(Submission.window_id == window_id)

    def narrowed(query, with_branch=True):
        text = q.strip()
        if text:
            like = f"%{text}%"
            people = select(User.team_id).where(User.role == "student",
                                                or_(User.login_id.ilike(like), User.name.ilike(like)))
            query = query.filter(or_(Team.name.ilike(like), Team.project_title.ilike(like), Team.batch.ilike(like),
                                     Submission.repo_full_name.ilike(like), Team.id.in_(people)))
        if batch:
            query = query.filter(Team.batch == batch)
        if section:
            query = query.filter(Team.section == section)
        if status:
            query = query.filter(Submission.status == status)
        if with_branch and branch:
            query = query.filter(Team.branch == branch)
        return query

    per_branch = dict(narrowed(base, with_branch=False).with_entities(Team.branch, func.count(Submission.id))
                      .group_by(Team.branch).all())
    total = narrowed(base).count()
    pages = max(1, -(-total // size))
    page = max(1, min(page, pages))
    found = (narrowed(base).options(selectinload(Submission.team).selectinload(Team.members),
                                    selectinload(Submission.interviews), selectinload(Submission.stages),
                                    defer(Submission.report))
             .order_by(*SORTS.get(sort, SORTS["recent"])).offset((page - 1) * size).limit(size).all())
    prices = get_settings(db)["ai_prices"]
    needle = q.strip().lower()
    rows = []
    for sub in found:
        if sub.stack is None and sub.status in ("reviewed", "approved"):  # reviewed before this was recorded
            sub.stack = improve.stack_of((sub.report or {}).get("structure"))
            db.commit()
        row = _row(sub, prices)
        row["stack"] = sub.stack or []
        students = [m for m in sub.team.members if m.role == "student"]
        row["members"] = [{"roll": m.login_id, "name": m.name, "is_leader": m.id == sub.team.leader_id,
                           "match": bool(needle) and (needle in m.login_id.lower() or needle in m.name.lower())}
                          for m in sorted(students, key=lambda m: (m.id != sub.team.leader_id, m.login_id))]
        rows.append(row)
    everything = db.query(Team.branch, Team.batch, Team.section).join(Submission, Submission.team_id == Team.id) \
        .filter(Submission.window_id == window_id).distinct().all()
    return {
        "rows": rows, "total": total, "page": page, "pages": pages, "size": size,
        "locked": base.count(),
        "branches": [{"name": name, "count": per_branch.get(name, 0)}
                     for name in sorted({b for b, _, _ in everything} | set(per_branch))],
        "all_branches": sum(per_branch.values()),
        "batches": sorted({b for _, b, _ in everything if b}),
        "sections": sorted({s for _, _, s in everything if s}),
    }


def _sub(db: Session, submission_id: int) -> Submission:
    sub = db.get(Submission, submission_id)
    if not sub:
        raise HTTPException(404, "Submission not found.")
    return sub


def _sandbox_rows() -> list[tuple]:
    """One row for each sandbox image, so the screen shows exactly which are built on this server."""
    have = sandbox.available(refresh=True)
    apprun.ready(refresh=True)
    built = lambda image: "Image built" if sandbox._has_image(image) else None  # noqa: E731
    rows = [
        ("Sandbox", "Python sandbox", "Runs Python tests (pytest); starts Django, Flask, FastAPI, Streamlit and Gradio projects",
         "Image built" if "python" in have else None, "planned"),
        ("Sandbox", "Node sandbox", "Runs JavaScript and TypeScript tests; builds and serves React, Vue, Angular, Vite and Next.js, Node servers and HTML sites",
         "Image built" if "javascript" in have else None, "planned"),
        ("Sandbox", "Java sandbox (Maven)", "Runs Java tests with Maven; starts Spring Boot projects",
         "Image built" if "java" in have else None, "planned"),
        ("Sandbox", "Gradle sandbox", "Runs Java and Kotlin tests with Gradle; starts Spring Boot projects", built(sandbox.GRADLE_IMAGE), "planned"),
        ("Sandbox", "PHP sandbox", "Runs PHP tests (PHPUnit); starts plain PHP sites and Laravel projects",
         "Image built" if "php" in have else None, "planned"),
        ("Sandbox", ".NET sandbox", "Runs C# tests (dotnet test, xUnit, NUnit, MSTest); starts ASP.NET projects",
         "Image built" if "dotnet" in have else None, "planned"),
        ("Sandbox", "Browser sandbox", "Opens each running project and takes the screenshots for the report", built(apprun.BROWSER_IMAGE), "planned"),
        ("Sandbox", "Registry proxy", "The only way out of the sandbox network: package registries and page libraries, nothing else",
         built(sandbox.PROXY_IMAGE), "planned"),
    ]
    rows += [("Sandbox", f"Throwaway database: {database.LABELS[kind]}", "An empty database started beside a project that needs one, then deleted",
              built(image), "planned") for kind, image in database.IMAGES.items()]
    rows.append(("Sandbox", "Test time limit", "Tests are stopped at this limit and the results up to then are kept (SANDBOX_TEST_SECONDS)",
                 f"{config.SANDBOX_TEST_SECONDS} seconds", "installed"))
    return rows


@router.get("/submissions/{submission_id}/shots/{name}")
def screenshot(submission_id: int, name: str, db: Session = Depends(get_db)):
    return shot_file(_sub(db, submission_id).id, name)


@router.get("/submissions/{submission_id}")
def submission_detail(submission_id: int, db: Session = Depends(get_db)):
    sub = _sub(db, submission_id)
    approver = db.get(User, sub.approved_by) if sub.approved_by else None
    return dict(
        _row(sub, get_settings(db)["ai_prices"]),
        commit_full=sub.commit_sha, team_id=sub.team_id,
        tokens_in=sub.tokens_in, tokens_out=sub.tokens_out,
        approved_at=iso(sub.approved_at), approved_by=approver.name if approver else None,
        override_reason=sub.override_reason,
        members=[{"name": m.name, "login_id": m.login_id, "github_login": m.github_login,
                  "is_leader": m.id == sub.team.leader_id} for m in sub.team.members if m.role == "student"],
        stack=sub.stack if sub.stack is not None else improve.stack_of((sub.report or {}).get("structure")),
        stages=[{"key": s.key, "name": s.name, "actor": s.actor, "kind": s.kind, "status": s.status, "proof": s.proof,
                 "tokens": s.tokens_in + s.tokens_out, "started_at": iso(s.started_at),
                 "finished_at": iso(s.finished_at)} for s in sub.stages],
        rubric=[{"key": s.key, "title": s.title, "max": s.max_marks, "level": s.level, "suggested": s.suggested_marks,
                 "final": s.final_marks, "source": s.source, "rationale": s.rationale, "evidence": s.evidence or []}
                for s in sub.scores],
        report=improve.for_report(sub.report),
        interviews=[{"student": i.student.name, "login_id": i.student.login_id, "status": i.status, "total": i.total,
                     "mcq": i.mcq_score, "written": i.written_score, "verdict": i.verdict,
                     "started_at": iso(i.started_at), "submitted_at": iso(i.submitted_at),
                     "questions": i.questions, "answers": i.answers, "grading": i.grading} for i in sub.interviews],
    )


@router.get("/submissions/{submission_id}/review-points")
def review_points(submission_id: int, db: Session = Depends(get_db)):
    """The review's points and how far the team has got with them since."""
    return live_review.review_points(db, _sub(db, submission_id))


class ApproveBody(BaseModel):
    marks: dict[str, float] | None = None
    reason: str | None = None


@router.post("/submissions/{submission_id}/approve")
def approve(submission_id: int, body: ApproveBody, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    sub = _sub(db, submission_id)
    if sub.status not in ("reviewed", "approved"):
        raise HTTPException(409, "Only a reviewed project can be approved.")
    changed = {}
    for score in sub.scores:
        value = (body.marks or {}).get(score.key, score.suggested_marks)
        if not 0 <= value <= score.max_marks:
            raise HTTPException(400, f"{score.title}: marks must be between 0 and {score.max_marks:g}.")
        if abs(value - score.suggested_marks) > 1e-9:
            changed[score.key] = {"suggested": score.suggested_marks, "final": value}
        score.final_marks = round(value, 1)
    if changed and not (body.reason or "").strip():
        raise HTTPException(400, "Give a reason for changing the suggested marks.")
    sub.final_total = round(sum(s.final_marks for s in sub.scores), 1)
    sub.final_grade = grade_for(sub.final_total, get_settings(db)["grade_bands"])
    sub.status, sub.approved_by, sub.approved_at = "approved", admin.id, now()
    sub.override_reason = (body.reason or "").strip() or None
    audit(db, admin, "marks_approved", f"submission:{sub.id}",
          {"total": sub.final_total, "grade": sub.final_grade, "changed": changed, "reason": sub.override_reason})
    db.commit()
    return {"total": sub.final_total, "grade": sub.final_grade}


@router.post("/submissions/{submission_id}/reprocess")
def reprocess(submission_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    sub = _sub(db, submission_id)
    if sub.status not in ("reviewed", "failed"):
        raise HTTPException(409, "Only a reviewed or failed project can be run again.")
    sub.status = "queued"
    audit(db, admin, "reprocess", f"submission:{sub.id}")
    db.commit()
    return {"ok": True}


_running_projects: set[int] = set()


@router.post("/submissions/{submission_id}/run-project")
def run_project(submission_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    """Start the project in the sandbox and take its screenshots again, without a new review. Marks do not change."""
    sub = _sub(db, submission_id)
    if sub.status not in ("reviewed", "approved") or not sub.report:
        raise HTTPException(409, "The project needs a finished review first.")
    if not apprun.ready(refresh=True):
        raise HTTPException(409, "The sandbox images are not built on this server.")
    if submission_id in _running_projects:
        raise HTTPException(409, "The project is already being started. Reload in a few minutes.")
    _running_projects.add(submission_id)
    sub.report = {**sub.report, "run": {"started": False, "attempted": False, "pages": [], "in_progress": True,
                                        "note": "The project is being started now. Reload this page in a few minutes."}}
    audit(db, admin, "run_project", f"submission:{sub.id}")
    db.commit()

    def work():
        try:
            refresh_run(submission_id)
        finally:
            _running_projects.discard(submission_id)

    threading.Thread(target=work, daemon=True, name=f"run-project-{submission_id}").start()
    return {"ok": True}


@router.post("/submissions/{submission_id}/start")
def start_one(submission_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    """Start the review of one locked project, without waiting for the rest of the batch."""
    sub = _sub(db, submission_id)
    if sub.status != "locked":
        raise HTTPException(409, "This project's review has already been started.")
    sub.status = "queued"
    if sub.window.processing_started_at is None:
        sub.window.processing_started_at = now()
    audit(db, admin, "review_started", f"submission:{sub.id}", {"team": sub.team.name, "repo": sub.repo_full_name})
    db.commit()
    return {"ok": True}


@router.post("/submissions/{submission_id}/unlock")
def unlock(submission_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    sub = _sub(db, submission_id)
    if sub.status != "locked":
        raise HTTPException(409, "A project can only be unlocked before processing starts.")
    audit(db, admin, "project_unlocked", f"submission:{sub.id}", {"team": sub.team.name, "repo": sub.repo_full_name})
    db.delete(sub)
    db.commit()
    return {"ok": True}


class RosterBody(BaseModel):
    csv_text: str


@router.post("/roster")
def import_roster(body: RosterBody, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    """Columns: roll_no, name, team, section, branch, password (password optional)."""
    reader = csv.DictReader(io.StringIO(body.csv_text.strip()))
    if not reader.fieldnames or not {"roll_no", "name", "team"} <= {f.strip() for f in reader.fieldnames}:
        raise HTTPException(400, "The first line must have the columns roll_no, name and team.")
    created, updated, new_passwords = 0, 0, []
    for raw in reader:
        row = {k.strip(): (v or "").strip() for k, v in raw.items() if k}
        if not row.get("roll_no") or not row.get("name") or not row.get("team"):
            continue
        team = db.query(Team).filter(Team.name == row["team"]).first()
        if not team:
            team = Team(name=row["team"], section=row.get("section", ""), branch=row.get("branch", ""),
                        batch=row.get("batch", ""), project_title=row.get("project_title", ""))
            db.add(team)
            db.flush()
        else:
            for field in ("section", "branch", "batch", "project_title"):
                if row.get(field):
                    setattr(team, field, row[field])
        is_leader = row.get("leader", "").lower() in ("yes", "y", "1", "true", "leader")
        user = db.query(User).filter(User.login_id == row["roll_no"]).first()
        if user:
            if user.role != "student":
                continue
            user.name, user.team_id = row["name"], team.id
            if is_leader or team.leader_id is None:
                team.leader_id = user.id
            if row.get("password"):
                user.password_hash = hash_password(row["password"])
            updated += 1
        else:
            password = row.get("password") or secrets.token_urlsafe(8)
            if not row.get("password"):
                new_passwords.append({"roll_no": row["roll_no"], "password": password})
            user = User(role="student", login_id=row["roll_no"], name=row["name"], team_id=team.id,
                        password_hash=hash_password(password))
            db.add(user)
            db.flush()
            if is_leader or team.leader_id is None:
                team.leader_id = user.id
            created += 1
    audit(db, admin, "roster_imported", "", {"created": created, "updated": updated})
    db.commit()
    return {"created": created, "updated": updated, "generated_passwords": new_passwords}


@router.get("/teams")
def teams(q: str = "", branch: str = "", batch: str = "", section: str = "", page: int = 1, size: int = 24,
          db: Session = Depends(get_db)):
    """One page of teams with their students. Searching and filtering happen in the database."""
    size = max(6, min(size, 96))
    base = db.query(Team)
    text = q.strip()

    def narrowed(query, with_branch=True):
        if text:
            like = f"%{text}%"
            people = select(User.team_id).where(User.role == "student",
                                                or_(User.login_id.ilike(like), User.name.ilike(like)))
            query = query.filter(or_(Team.name.ilike(like), Team.project_title.ilike(like), Team.batch.ilike(like),
                                     Team.id.in_(people)))
        if batch:
            query = query.filter(Team.batch == batch)
        if section:
            query = query.filter(Team.section == section)
        if with_branch and branch:
            query = query.filter(Team.branch == branch)
        return query

    per_branch = dict(narrowed(base, with_branch=False).with_entities(Team.branch, func.count(Team.id))
                      .group_by(Team.branch).all())
    total = narrowed(base).count()
    pages = max(1, -(-total // size))
    page = max(1, min(page, pages))
    found = (narrowed(base).options(selectinload(Team.members))
             .order_by(Team.batch, Team.branch, Team.section, Team.name, Team.id)
             .offset((page - 1) * size).limit(size).all())
    latest = {}  # each team's newest project
    for sub in (db.query(Submission).options(defer(Submission.report))
                .filter(Submission.team_id.in_([t.id for t in found])).order_by(Submission.id).all()):
        latest[sub.team_id] = sub
    needle = text.lower()
    rows = []
    for t in found:
        sub = latest.get(t.id)
        students = sorted((m for m in t.members if m.role == "student"), key=lambda m: (m.id != t.leader_id, m.login_id))
        rows.append({
            "id": t.id, "name": t.name, "section": t.section, "branch": t.branch, "batch": t.batch,
            "project_title": t.project_title, "leader_id": t.leader_id,
            "project": sub and {"id": sub.id, "status": sub.status, "repo": sub.repo_full_name,
                                "score": sub.final_total if sub.final_total is not None else sub.suggested_total,
                                "grade": sub.final_grade or sub.suggested_grade},
            "members": [{"id": m.id, "name": m.name, "login_id": m.login_id, "github_login": m.github_login,
                         "is_leader": m.id == t.leader_id,
                         "match": bool(needle) and (needle in m.login_id.lower() or needle in m.name.lower())}
                        for m in students],
        })
    everything = db.query(Team.branch, Team.batch, Team.section).distinct().all()
    students = db.query(User).filter(User.role == "student", User.team_id.isnot(None))
    return {
        "rows": rows, "total": total, "page": page, "pages": pages, "size": size,
        "teams": base.count(), "students": students.count(),
        "connected": students.filter(User.github_login.isnot(None), User.github_login != "").count(),
        "branches": [{"name": name, "count": per_branch.get(name, 0)}
                     for name in sorted({b for b, _, _ in everything} | set(per_branch))],
        "all_branches": sum(per_branch.values()),
        "batches": sorted({b for _, b, _ in everything if b}),
        "sections": sorted({s for _, _, s in everything if s}),
    }


class TeamBody(BaseModel):
    project_title: str | None = None
    section: str | None = None
    branch: str | None = None
    batch: str | None = None
    leader_id: int | None = None


@router.patch("/teams/{team_id}")
def update_team(team_id: int, body: TeamBody, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    team = db.get(Team, team_id)
    if not team:
        raise HTTPException(404, "Team not found.")
    for field in ("project_title", "section", "branch", "batch"):
        value = getattr(body, field)
        if value is not None:
            setattr(team, field, value.strip()[:200])
    if body.leader_id is not None:
        if body.leader_id not in {m.id for m in team.members if m.role == "student"}:
            raise HTTPException(400, "The leader must be a member of this team.")
        team.leader_id = body.leader_id
    audit(db, admin, "team_updated", f"team:{team.id}", body.model_dump(exclude_none=True))
    db.commit()
    return {"ok": True}


class DeleteBody(BaseModel):
    reason: str


class ReopenBody(BaseModel):
    note: str


@router.post("/submissions/{submission_id}/reopen")
def reopen_submission(submission_id: int, body: ReopenBody, admin: User = Depends(require_admin),
                      db: Session = Depends(get_db)):
    """Send a submitted project back to the team for changes. The team works on, submits again into the same
    submission, and that version is reviewed afresh. The version submitted before stays tagged in the workspace."""
    sub = _sub(db, submission_id)
    note = body.note.strip()
    if not note:
        raise HTTPException(400, "Write what the team should change, so they know what to do.")
    if sub.status in ("queued", "processing"):
        raise HTTPException(409, "This project is being reviewed right now. Wait for it to finish, then reopen it.")
    if sub.status == "reopened":
        raise HTTPException(409, "This project is already open for changes.")
    if now() > sub.window.closes_at:
        raise HTTPException(409, "The assessment window has closed, so the team could not submit again. "
                                 "Extend the window's closing date first, then reopen.")
    from .. import workspace
    if sub.repo_full_name == workspace.repo_name(sub.team_id):
        workspace.tag(sub.team_id, f"submitted-{sub.id}-{int(now().timestamp())}", sub.commit_sha)
    audit(db, admin, "project_reopened", f"submission:{sub.id}",
          {"team": sub.team.name, "status": sub.status, "commit": sub.commit_sha, "note": note})
    sub.status, sub.error = "reopened", note[:2000]
    db.commit()
    return {"ok": True}


@router.post("/submissions/{submission_id}/delete")
def delete_submission(submission_id: int, body: DeleteBody, admin: User = Depends(require_admin),
                      db: Session = Depends(get_db)):
    """Remove a team's project completely (on request), so the team can select again while the window is open."""
    sub = _sub(db, submission_id)
    if not body.reason.strip():
        raise HTTPException(400, "Give the reason for deleting this project.")
    if sub.status == "processing":
        raise HTTPException(409, "This project is being reviewed right now. Wait for it to finish, then delete it.")
    import shutil

    from ..models import Fingerprint
    audit(db, admin, "project_deleted", f"submission:{sub.id}",
          {"team": sub.team.name, "repo": sub.repo_full_name, "status": sub.status, "reason": body.reason.strip()})
    fingerprint = db.get(Fingerprint, sub.id)
    if fingerprint:
        db.delete(fingerprint)
    shutil.rmtree(config.DATA_DIR / "corpus" / str(sub.window_id) / "all" / f"s{sub.id}", ignore_errors=True)
    db.delete(sub)
    db.commit()
    return {"ok": True}


def _avg(values: list) -> float | None:
    values = [v for v in values if v is not None]
    return round(sum(values) / len(values), 1) if values else None


@router.get("/analytics")
def analytics(window_id: int, db: Session = Depends(get_db)):
    """Performance of one assessment, grouped by section, branch and batch."""
    subs = db.query(Submission).filter(Submission.window_id == window_id).all()
    teams_all = db.query(Team).all()
    prices = get_settings(db)["ai_prices"]

    def score(sub):
        return sub.final_total if sub.final_total is not None else sub.suggested_total

    def grade(sub):
        return sub.final_grade or sub.suggested_grade

    def group(label_of):
        groups: dict[str, dict] = {}
        for team in teams_all:
            groups.setdefault(label_of(team) or "Not set", {"teams": 0, "subs": []})["teams"] += 1
        for sub in subs:
            groups.setdefault(label_of(sub.team) or "Not set", {"teams": 0, "subs": []})["subs"].append(sub)
        rows = []
        for label, data in sorted(groups.items()):
            done = [s for s in data["subs"] if score(s) is not None]
            interviews = [i.total for s in data["subs"] for i in s.interviews if i.status == "scored"]
            rows.append({
                "label": label, "teams": data["teams"], "locked": len(data["subs"]), "reviewed": len(done),
                "avg_score": _avg([score(s) for s in done]), "avg_plagiarism": _avg([s.plagiarism_pct for s in done]),
                "avg_ai": _avg([s.ai_content_pct for s in done]), "avg_interview": _avg(interviews),
                "grades": {g: sum(1 for s in done if grade(s) == g) for g in "ABCD"},
            })
        return rows

    done = [s for s in subs if score(s) is not None]
    histogram = [0] * 10
    for sub in done:
        histogram[min(9, int(score(sub) // 10))] += 1
    criteria: dict[str, list] = {}
    for sub in done:
        for row in sub.scores:
            marks = row.final_marks if row.final_marks is not None else row.suggested_marks
            criteria.setdefault(row.title, []).append(100 * marks / row.max_marks if row.max_marks else 0)
    verdicts: dict[str, int] = {}
    for sub in subs:
        for interview in sub.interviews:
            if interview.status == "scored":
                verdicts[interview.verdict] = verdicts.get(interview.verdict, 0) + 1
    ranked = sorted(done, key=lambda s: -score(s))
    brief = lambda s: {"id": s.id, "team": s.team.name, "title": s.team.project_title, "score": score(s),  # noqa: E731
                       "grade": grade(s)}
    return {
        "teams": len(teams_all), "locked": len(subs), "reviewed": len(done),
        "approved": sum(1 for s in subs if s.status == "approved"),
        "avg_score": _avg([score(s) for s in done]),
        "avg_plagiarism": _avg([s.plagiarism_pct for s in done]), "avg_ai": _avg([s.ai_content_pct for s in done]),
        "grades": {g: sum(1 for s in done if grade(s) == g) for g in "ABCD"},
        "histogram": [{"range": f"{i * 10}-{i * 10 + 9 if i < 9 else 100}", "count": n} for i, n in enumerate(histogram)],
        "criteria": [{"title": title, "pct": _avg(values)} for title, values in criteria.items()],
        "by_section": group(lambda t: " ".join(x for x in (t.branch, t.section) if x)),
        "by_branch": group(lambda t: t.branch), "by_batch": group(lambda t: t.batch),
        "cost_total": {"inr": round(sum(_cost(x, prices)["inr"] for x in subs), 2)},
        "not_locked": [t.name for t in teams_all if t.id not in {x.team_id for x in subs}][:200],
        "verdicts": verdicts,
        "flags": {"plagiarism_25_plus": sum(1 for s in done if (s.plagiarism_pct or 0) >= 25),
                  "ai_60_plus": sum(1 for s in done if (s.ai_content_pct or 0) >= 60),
                  "failed": sum(1 for s in subs if s.status == "failed")},
        "top": [brief(s) for s in ranked[:5]], "bottom": [brief(s) for s in ranked[-5:][::-1]] if len(ranked) > 5 else [],
    }


@router.get("/settings")
def read_settings(db: Session = Depends(get_db)):
    return get_settings(db)


class SettingsBody(BaseModel):
    grade_bands: dict[str, float] | None = None
    interview_bands: dict[str, float] | None = None
    ai_content_affects_marks: bool | None = None
    ai_prices: dict[str, float] | None = None
    live_review: dict[str, int] | None = None


@router.put("/settings")
def write_settings(body: SettingsBody, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    if body.grade_bands is not None:
        bands = body.grade_bands
        if set(bands) != {"A", "B", "C"} or not (100 >= bands["A"] > bands["B"] > bands["C"] > 0):
            raise HTTPException(400, "Grade limits must run A above B above C, between 0 and 100.")
        save_setting(db, "grade_bands", bands)
    if body.interview_bands is not None:
        bands = body.interview_bands
        if set(bands) != set(DEFAULT_SETTINGS["interview_bands"]) or not (100 >= bands["own_work"] > bands["needs_viva"] > 0):
            raise HTTPException(400, "Interview limits must have 'own work' above 'needs viva'.")
        save_setting(db, "interview_bands", bands)
    if body.ai_prices is not None:
        prices = body.ai_prices
        if set(prices) != set(DEFAULT_SETTINGS["ai_prices"]) or any(v < 0 for v in prices.values()) or prices["usd_to_inr"] <= 0:
            raise HTTPException(400, "Enter the two token prices and the rupee rate as positive numbers.")
        save_setting(db, "ai_prices", prices)
    if body.live_review is not None:
        live = body.live_review
        if set(live) != set(DEFAULT_SETTINGS["live_review"]) or not (0 <= live["ai_every_minutes"] <= 1440) \
                or not (0 <= live["ai_daily_per_team"] <= 500):
            raise HTTPException(400, "Enter minutes between AI reviews (0 to switch it off) and a daily limit per team.")
        save_setting(db, "live_review", live)
    if body.ai_content_affects_marks is not None:
        save_setting(db, "ai_content_affects_marks", body.ai_content_affects_marks)
    audit(db, admin, "settings_changed", "", body.model_dump(exclude_none=True))
    db.commit()
    return get_settings(db)


def _ai_status() -> dict:
    key = config.GEMINI_API_KEY or ""
    return {"enabled": bool(key), "model": config.GEMINI_MODEL, "key_hint": f"…{key[-4:]}" if key else None}


@router.get("/ai")
def ai_status():
    return _ai_status()


class AIKeyBody(BaseModel):
    api_key: str


@router.put("/ai")
def set_ai_key(body: AIKeyBody, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    """Save or remove the Gemini key. It is kept in backend/.env and never sent back to the browser."""
    key = body.api_key.strip()
    if key and (len(key) < 20 or any(ch.isspace() for ch in key)):
        raise HTTPException(400, "That does not look like a Gemini API key.")
    config.save_env_value("GEMINI_API_KEY", key)
    config.GEMINI_API_KEY = key
    audit(db, admin, "gemini_key_saved" if key else "gemini_key_removed")
    db.commit()
    return _ai_status()


@router.post("/ai/test")
def test_ai_key():
    from ..ai.gateway import AIUnavailable, Gateway
    gateway = Gateway(names=[])
    try:
        gateway.ask("Reply with ok set to true.", "Connection test.",
                    {"type": "OBJECT", "properties": {"ok": {"type": "BOOLEAN"}}, "required": ["ok"]}, 50)
    except AIUnavailable as exc:
        return {"ok": False, "message": str(exc)}
    return {"ok": True, "message": f"Gemini answered ({config.GEMINI_MODEL})."}


@router.get("/audit")
def audit_log(limit: int = 100, db: Session = Depends(get_db)):
    rows = db.query(AuditLog).order_by(AuditLog.id.desc()).limit(min(limit, 500)).all()
    names = {u.id: u.name for u in db.query(User).filter(User.id.in_({r.user_id for r in rows if r.user_id})).all()}
    return [{"at": iso(r.at), "user": names.get(r.user_id, ""), "action": r.action, "target": r.target,
             "detail": r.detail} for r in rows]
