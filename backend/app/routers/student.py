"""What a student can do: connect GitHub, pick and lock one project inside the admin's window,
watch processing, take the interview, and read the report once an admin has approved it."""
import re
import secrets

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, RedirectResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import config, github, interview, live_review, workspace
from ..ai.gateway import Gateway
from ..db import get_db, iso, now
from ..models import Interview, Submission, User, Window, WorkspaceEvent
from ..pipeline import apprun, improve
from ..pipeline.files import NO_CODE
from ..security import audit, current_user, get_settings, require_student

def shot_file(submission_id: int, name: str) -> FileResponse:
    path = apprun.SHOTS_DIR / str(submission_id) / name
    if name not in apprun.SHOT_NAMES or not path.is_file():
        raise HTTPException(404, "Screenshot not found.")
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=300"})


router = APIRouter(prefix="/api", tags=["student"])
NEUTRAL_STAGES = {"snapshot", "repo", "type", "structure", "tests", "run", "interview", "report"}
_oauth_states: dict[str, int] = {}


def pick_window(db: Session, team_id: int | None) -> Window | None:
    windows = db.query(Window).order_by(Window.opens_at.desc()).all()
    current = now()
    for window in windows:
        if window.opens_at <= current <= window.closes_at:
            return window
    if team_id:
        submitted = {s.window_id for s in db.query(Submission).filter(Submission.team_id == team_id).all()}
        for window in windows:
            if window.id in submitted:
                return window
    upcoming = [w for w in windows if w.opens_at > current]
    return upcoming[-1] if upcoming else (windows[0] if windows else None)


def window_json(window: Window) -> dict:
    return {"id": window.id, "title": window.title, "opens_at": iso(window.opens_at), "closes_at": iso(window.closes_at),
            "interviews_open": window.interviews_open, "interview_minutes": window.interview_minutes,
            "auto_process": window.auto_process, "processing_started_at": iso(window.processing_started_at)}


def _submission(db: Session, user: User, window: Window | None) -> Submission | None:
    if not window or not user.team_id:
        return None
    return db.query(Submission).filter(Submission.team_id == user.team_id, Submission.window_id == window.id).first()


def _phase(window: Window | None, sub: Submission | None) -> str:
    if sub and sub.status != "reopened":  # reopened: the team can work and submit again while the window is open
        return {"locked": "locked", "queued": "locked"}.get(sub.status, sub.status)
    if not window:
        return "none"
    current = now()
    if current < window.opens_at:
        return "not_open"
    return "select" if current <= window.closes_at else "missed"


def _has_code(root) -> bool:
    return root.is_dir() and any(item.name != ".git" for item in root.iterdir())


@router.get("/student/state")
def state(user: User = Depends(require_student), db: Session = Depends(get_db)):
    window = pick_window(db, user.team_id)
    sub = _submission(db, user, window)
    team = user.team
    out = {
        "server_time": iso(now()),
        "user": {"name": user.name, "login_id": user.login_id},
        "team": {"name": team.name, "section": team.section, "branch": team.branch, "batch": team.batch,
                 "project_title": team.project_title, "is_leader": team.leader_id in (None, user.id),
                 "leader": next((m.name for m in team.members if m.id == team.leader_id), None),
                 "members": [{"name": m.name, "login_id": m.login_id, "github_login": m.github_login}
                             for m in team.members if m.role == "student"]} if team else None,
        "github": {"oauth": bool(config.GITHUB_CLIENT_ID), "login": user.github_login},
        "workspace_has_code": bool(team) and _has_code(workspace.folder(team.id)),
        "window": window_json(window) if window else None,
        "phase": _phase(window, sub),
        "submission": None, "interview": None, "result": None,
        "reopened": {"note": sub.error or "", "at": iso(sub.locked_at)} if sub and sub.status == "reopened" else None,
    }
    if sub:
        locker = db.get(User, sub.locked_by)
        out["submission"] = {"repo": sub.repo_full_name, "branch": sub.branch, "commit": sub.commit_sha,
                             "locked_at": iso(sub.locked_at), "locked_by": locker.name if locker else "",
                             "status": sub.status, "project_type": sub.project_type}
        released = sub.status == "approved"  # marks and percentages are shown to students only after approval
        people = sorted((m for m in team.members if m.role == "student"), key=lambda m: (m.id != team.leader_id, m.login_id))
        out["submission"]["card"] = {
            "id": sub.id, "team": team.name, "project_title": team.project_title, "repo": sub.repo_full_name,
            "branch": sub.branch, "commit": sub.commit_sha[:7], "branch_name": team.branch, "section": team.section,
            "batch": team.batch, "project_type": sub.project_type, "status": sub.status, "error": None,
            "stack": sub.stack or [],
            "stages_done": sum(1 for s in sub.stages if s.status in ("done", "skipped", "failed")),
            "stages_total": len(sub.stages),
            "current_stage": next((s.name for s in sub.stages if s.status == "running"), None),
            "final_total": sub.final_total if released else None, "final_grade": sub.final_grade if released else None,
            "plagiarism_pct": sub.plagiarism_pct if released else None,
            "ai_content_pct": sub.ai_content_pct if released else None,
            "interview_avg": None, "interviews_done": 0, "interviews_total": 0, "interview_text": "Not ready",
            "members": [{"roll": m.login_id, "name": m.name, "is_leader": m.id == team.leader_id, "match": False}
                        for m in people],
        }
        mine = db.query(Interview).filter(Interview.submission_id == sub.id, Interview.student_id == user.id).first()
        if mine:
            out["submission"]["card"]["interview_text"] = (
                (f"{mine.total} of 100" if released and mine.total is not None else "Submitted") if mine.status == "scored"
                else "In progress" if mine.status == "in_progress" else "Not taken yet")
            if released and mine.status == "scored":
                out["submission"]["card"]["interview_avg"] = mine.total
            out["interview"] = {"status": mine.status, "deadline_at": iso(mine.deadline_at),
                                "can_start": mine.status == "ready" and window.interviews_open
                                and sub.status in ("reviewed", "approved"),
                                "questions": len(mine.questions), "minutes": window.interview_minutes}
        if sub.status == "approved":
            out["result"] = {"total": sub.final_total, "grade": sub.final_grade}
    return out


class ConnectBody(BaseModel):
    username: str


def _claim(db: Session, user: User, login: str, token: str | None) -> None:
    taken = db.query(User).filter(User.github_login.ilike(login), User.id != user.id).first()
    if taken:
        raise HTTPException(409, "That GitHub account is already connected to another student.")
    user.github_login, user.github_token = login, token
    audit(db, user, "github_connected", login)
    db.commit()


@router.post("/student/github/connect")
def connect_by_username(body: ConnectBody, user: User = Depends(require_student), db: Session = Depends(get_db)):
    if config.GITHUB_CLIENT_ID:
        raise HTTPException(400, "Use the Connect GitHub button to sign in with GitHub.")
    if user.github_login and _submission(db, user, pick_window(db, user.team_id)):
        raise HTTPException(409, "Your project is locked, so the GitHub account can't be changed now.")
    text = body.username.strip().removesuffix("/").removesuffix(".git")
    pasted = re.search(r"(?:github\.com/)?([A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100})$", text)
    if pasted:  # a repository link: checked with plain git, so GitHub's hourly API limit does not matter
        full_name = pasted.group(1)
        if not github.list_branches(full_name):
            raise HTTPException(404, "That repository has no branches yet.")
        _claim(db, user, full_name.split("/", 1)[0], None)
        return {"login": user.github_login, "repo": full_name}
    info = github.get_user(text)
    _claim(db, user, info["login"], None)
    return {"login": info["login"], "repo": None}


@router.post("/student/github/disconnect")
def disconnect(user: User = Depends(require_student), db: Session = Depends(get_db)):
    if _submission(db, user, pick_window(db, user.team_id)):
        raise HTTPException(409, "Your project is locked, so the GitHub account can't be changed now.")
    audit(db, user, "github_disconnected", user.github_login or "")
    user.github_login, user.github_token = None, None
    db.commit()
    return {"ok": True}


@router.get("/github/oauth/start")
def oauth_start(user: User = Depends(current_user)):
    if not config.GITHUB_CLIENT_ID:
        raise HTTPException(400, "GitHub sign-in is not configured.")
    state_value = secrets.token_urlsafe(24)
    _oauth_states[state_value] = user.id
    return RedirectResponse(
        "https://github.com/login/oauth/authorize"
        f"?client_id={config.GITHUB_CLIENT_ID}&scope={config.GITHUB_OAUTH_SCOPE}&state={state_value}"
        f"&redirect_uri={config.PUBLIC_URL}/api/github/oauth/callback"
    )


@router.get("/github/oauth/callback")
def oauth_callback(code: str, state: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if _oauth_states.pop(state, None) != user.id:
        raise HTTPException(400, "The GitHub sign-in expired. Start again from the portal.")
    token = github.exchange_code(code)
    _claim(db, user, github.token_user(token)["login"], token)
    return RedirectResponse("/")


def _need_open_window(db: Session, user: User) -> Window:
    if not user.team_id:
        raise HTTPException(403, "You are not in a team yet. Ask your admin to add you.")
    window = pick_window(db, user.team_id)
    current = now()
    if not window or current < window.opens_at:
        raise HTTPException(403, "Project selection has not been opened by the admin yet.")
    if current > window.closes_at:
        raise HTTPException(403, "The selection window has closed.")
    existing = _submission(db, user, window)
    if existing and existing.status != "reopened":
        raise HTTPException(409, "Your team's project is already submitted for review.")
    return window


def place_submission(db: Session, team_id: int, window: Window, **fields) -> Submission:
    """A new submission, or a reopened one submitted again. There is one row per team and window, so a reopened row
    takes the new version and starts afresh: the old review, marks and interviews are cleared."""
    sub = db.query(Submission).filter(Submission.team_id == team_id, Submission.window_id == window.id).first()
    if sub is None:
        sub = Submission(team_id=team_id, window_id=window.id, **fields)
        db.add(sub)
    else:
        for key, value in fields.items():
            setattr(sub, key, value)
        sub.status, sub.error, sub.report, sub.stack, sub.project_type = "locked", None, None, None, None
        sub.plagiarism_pct = sub.ai_content_pct = sub.suggested_total = sub.final_total = None
        sub.suggested_grade = sub.final_grade = sub.override_reason = None
        sub.approved_by = sub.approved_at = None
        sub.stages.clear()
        sub.scores.clear()
        sub.interviews.clear()
    db.flush()
    return sub


def _need_leader(user: User) -> None:
    team = user.team
    if team.leader_id and team.leader_id != user.id:
        leader = next((m.name for m in team.members if m.id == team.leader_id), "your team leader")
        raise HTTPException(403, f"Only the team leader ({leader}) can select and lock the project.")


def _team_logins(user: User) -> dict[str, User]:
    return {m.github_login.lower(): m for m in user.team.members if m.github_login}


@router.get("/student/repos")
def repos(user: User = Depends(require_student), db: Session = Depends(get_db)):
    _need_open_window(db, user)
    if not user.github_login:
        raise HTTPException(400, "Connect your GitHub account first.")
    return github.list_repos(user.github_login, user.github_token)


@router.get("/student/branches")
def branches(repo: str, user: User = Depends(require_student), db: Session = Depends(get_db)):
    _need_open_window(db, user)
    owner = repo.split("/", 1)[0].lower()
    if owner not in _team_logins(user):
        raise HTTPException(403, "Pick a repository owned by a member of your team.")
    return github.list_branches(repo, _team_logins(user)[owner].github_token)


class LockBody(BaseModel):
    repo: str
    branch: str


@router.post("/student/lock")
def lock(body: LockBody, user: User = Depends(require_student), db: Session = Depends(get_db)):
    window = _need_open_window(db, user)
    _need_leader(user)
    owner = body.repo.split("/", 1)[0].lower()
    logins = _team_logins(user)
    if owner not in logins:
        raise HTTPException(403, "Pick a repository owned by a member of your team.")
    token = logins[owner].github_token
    info = github.repo_info(body.repo, token)
    if info["size_kb"] > config.MAX_REPO_SIZE_KB:
        raise HTTPException(400, "This repository is too large to assess. Remove datasets and build output.")
    head = next((b for b in github.list_branches(info["full_name"], token) if b["name"] == body.branch), None)
    if not head:
        raise HTTPException(404, "That branch does not exist in the repository.")
    if not github.has_code(info["full_name"], token):
        raise HTTPException(400, f"This GitHub project {NO_CODE}, push it to GitHub, then lock.")
    sub = place_submission(db, user.team_id, window, repo_full_name=info["full_name"], branch=head["name"],
                           commit_sha=head["sha"], locked_by=user.id, locked_at=now())
    audit(db, user, "project_locked", f"submission:{sub.id}",
          {"repo": info["full_name"], "branch": head["name"], "commit": head["sha"]})
    db.commit()
    return {"ok": True, "commit": head["sha"]}


@router.get("/student/progress")
def progress(user: User = Depends(require_student), db: Session = Depends(get_db)):
    sub = _submission(db, user, pick_window(db, user.team_id))
    if not sub:
        raise HTTPException(404, "No locked project.")
    released = sub.status == "approved"
    return {
        "status": sub.status,
        "stages": [{"key": s.key, "name": s.name, "actor": s.actor, "kind": s.kind, "status": s.status,
                    "proof": s.proof if (released or s.key in NEUTRAL_STAGES or s.status == "failed") else None,
                    "started_at": iso(s.started_at), "finished_at": iso(s.finished_at)} for s in sub.stages],
    }


def _reviewed(db: Session, user: User) -> Submission:
    sub = _submission(db, user, pick_window(db, user.team_id))
    if not sub or sub.status != "approved":
        raise HTTPException(404, "Review points come with your result, after the admin approves the review.")
    return sub


@router.get("/student/review-points")
def review_points(user: User = Depends(require_student), db: Session = Depends(get_db)):
    """What the review asked the team to fix, each re-checked as they keep working in the workspace."""
    return live_review.review_points(db, _reviewed(db, user))


class PointBody(BaseModel):
    done: bool


@router.post("/student/review-points/{key}")
def mark_point(key: str, body: PointBody, user: User = Depends(require_student), db: Session = Depends(get_db)):
    sub = _reviewed(db, user)
    point = next((p for p in live_review.review_points(db, sub)["points"] if p["key"] == key), None)
    if not point:
        raise HTTPException(404, "No such review point.")
    if point["check"] == "auto":
        raise HTTPException(400, "This point ticks itself once the fix is saved and checked.")
    db.add(WorkspaceEvent(team_id=sub.team_id, user_id=user.id, kind="point", path=key,
                          detail={"done": body.done, "title": point["title"][:140]}))
    db.commit()
    return live_review.review_points(db, sub)


@router.get("/student/shots/{name}")
def screenshot(name: str, user: User = Depends(require_student), db: Session = Depends(get_db)):
    """A screenshot of the team's own running project, once the report is released."""
    sub = _submission(db, user, pick_window(db, user.team_id))
    if not sub or sub.status != "approved":
        raise HTTPException(403, "The report is released after the admin approves it.")
    return shot_file(sub.id, name)


@router.get("/student/report")
def report(user: User = Depends(require_student), db: Session = Depends(get_db)):
    sub = _submission(db, user, pick_window(db, user.team_id))
    if not sub or sub.status != "approved":
        raise HTTPException(403, "The report is released after the admin approves it.")
    data = dict(improve.for_report(sub.report) or {})
    plag = dict(data.get("plagiarism") or {})
    plag["matches"] = [{"pct": m["pct"], "tool": m.get("tool")} for m in plag.get("matches", [])]  # never name another team
    if plag.get("jplag"):
        plag["jplag"] = {k: v for k, v in plag["jplag"].items() if k != "matches"}
    data["plagiarism"] = plag
    mine = db.query(Interview).filter(Interview.submission_id == sub.id, Interview.student_id == user.id).first()
    return {
        "repo": sub.repo_full_name, "branch": sub.branch, "commit": sub.commit_sha, "project_type": sub.project_type,
        "total": sub.final_total, "grade": sub.final_grade,
        "plagiarism_pct": sub.plagiarism_pct, "ai_content_pct": sub.ai_content_pct,
        "team": sub.team.name, "project_title": sub.team.project_title,
        "rubric": [{"key": s.key, "title": s.title, "max": s.max_marks, "marks": s.final_marks, "level": s.level,
                    "suggested": s.suggested_marks, "rationale": s.rationale,
                    "evidence": s.evidence or []} for s in sub.scores],
        "report": data,
        "interview": {"total": mine.total, "verdict": mine.verdict, "mcq": mine.mcq_score,
                      "written": mine.written_score} if mine and mine.status == "scored" else None,
    }


def _my_interview(db: Session, user: User) -> tuple[Interview, Submission, Window]:
    window = pick_window(db, user.team_id)
    sub = _submission(db, user, window)
    row = db.query(Interview).filter(Interview.submission_id == sub.id, Interview.student_id == user.id).first() if sub else None
    if not row:
        raise HTTPException(404, "No interview is ready for you yet.")
    return row, sub, window


def _finish(db: Session, row: Interview, user: User) -> None:
    result = interview.grade(row.questions, row.answers or {}, Gateway(names=[user.name, user.login_id]),
                             get_settings(db)["interview_bands"])
    row.status, row.submitted_at = "scored", now()
    row.mcq_score, row.written_score = result["mcq_score"], result["written_score"]
    row.total, row.verdict, row.grading = result["total"], result["verdict"], result
    audit(db, user, "interview_submitted", f"interview:{row.id}")
    db.commit()


def _clean_answers(row: Interview, raw: dict) -> dict:
    kinds = {q["id"]: q for q in row.questions}
    clean = {}
    for key, value in (raw or {}).items():
        question = kinds.get(key)
        if not question:
            continue
        if question["type"] == "mcq" and isinstance(value, int) and 0 <= value < len(question["options"]):
            clean[key] = value
        elif question["type"] == "written" and isinstance(value, str):
            clean[key] = value[:3000]
    return clean


@router.post("/student/interview/start")
def interview_start(user: User = Depends(require_student), db: Session = Depends(get_db)):
    row, sub, window = _my_interview(db, user)
    if row.status == "ready":
        if not window.interviews_open or sub.status not in ("reviewed", "approved"):
            raise HTTPException(403, "The interview has not been opened by the admin yet.")
        from datetime import timedelta
        row.status, row.started_at, row.answers = "in_progress", now(), {}
        row.deadline_at = row.started_at + timedelta(minutes=window.interview_minutes)
        audit(db, user, "interview_started", f"interview:{row.id}")
        db.commit()
    return interview_get(user, db)


@router.get("/student/interview")
def interview_get(user: User = Depends(require_student), db: Session = Depends(get_db)):
    row, _, _ = _my_interview(db, user)
    if row.status == "in_progress" and now() > row.deadline_at:
        _finish(db, row, user)
    if row.status == "ready":
        raise HTTPException(409, "Start the interview first.")
    if row.status == "scored":
        return {"status": "scored"}
    return {"status": row.status, "deadline_at": iso(row.deadline_at), "server_time": iso(now()),
            "questions": interview.public_questions(row.questions), "answers": row.answers or {}}


class AnswersBody(BaseModel):
    answers: dict


@router.post("/student/interview/save")
def interview_save(body: AnswersBody, user: User = Depends(require_student), db: Session = Depends(get_db)):
    row, _, _ = _my_interview(db, user)
    if row.status != "in_progress" or now() > row.deadline_at:
        raise HTTPException(409, "The interview is no longer open.")
    row.answers = _clean_answers(row, body.answers)
    db.commit()
    return {"ok": True}


@router.post("/student/interview/submit")
def interview_submit(body: AnswersBody, user: User = Depends(require_student), db: Session = Depends(get_db)):
    from datetime import timedelta
    row, _, _ = _my_interview(db, user)
    if row.status != "in_progress":
        raise HTTPException(409, "The interview was already submitted.")
    if now() <= row.deadline_at + timedelta(seconds=45):
        row.answers = _clean_answers(row, body.answers)  # after the deadline only autosaved answers count
    _finish(db, row, user)
    return {"status": "scored"}
