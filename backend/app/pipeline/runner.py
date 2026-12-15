"""Runs one submission through every stage and records proof for each step."""
import logging
import threading
import traceback
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import update

from .. import config, interview
from ..ai.gateway import Gateway
from ..db import SessionLocal, now
from ..models import Interview, StageRun, Submission, User, Window
from ..security import get_settings
from . import (
    agents,
    ai_signals,
    apprun,
    code_review,
    improve,
    jplag,
    plagiarism,
    project_type,
    quality,
    repo_analysis,
    sandbox,
    scoring,
    snapshot,
    sonar,
    structure,
)
from .agents import AGENTS, SkipStep
from .files import NO_CODE, load_sources
from .snapshot import StepError

log = logging.getLogger("pipeline")


@dataclass
class Ctx:
    db: object
    sub: Submission
    members: list
    settings: dict
    gateway: Gateway
    repo_token: str | None = None
    root: Path | None = None
    sources: list = field(default_factory=list)
    facts: dict = field(default_factory=dict)
    rubric: dict | None = None


def _stage_plan(ai_on: bool) -> list[tuple]:
    ai_actor = f"Gemini ({config.GEMINI_MODEL})"
    plan = [
        ("snapshot", "Snapshot taken", "Git connector", "sys"),
        ("repo", "Branches and contribution", "Git history analysis", "tool"),
        ("type", "Project type identified", "Type identifier (file rules)", "tool"),
        ("structure", "Structure and technology map", "Structure mapper (files and dependencies)", "tool"),
        ("plagiarism", "Plagiarism check", "Fingerprint matcher" + (" + JPlag" if jplag.version() else ""), "tool"),
        ("review", "Code review", "Ruff, Bandit, Radon, " + ("Semgrep, " if code_review.semgrep_ready() else "") + "secrets scan", "tool"),
        ("tests", "Tests found and run" if sandbox.ready() else "Test detection", "Test detector" + (" + Docker sandbox" if sandbox.ready() else ""), "tool"),
        *([("run", "Project started and screenshots taken", "Docker sandbox + headless browser", "tool")] if apprun.ready() else []),
        *([("sonar", "SonarQube quality scan", "SonarQube Community Build", "tool")] if sonar.version() else []),
        ("ai", "AI-content estimate", "Rule engine" + (f" + {ai_actor}" if ai_on else ""), "ai" if ai_on else "tool"),
    ]
    plan += [(f"agent_{a['key']}", a["stage"], f"{a['name']} · {ai_actor}", "ai") for a in AGENTS]
    plan += [
        ("lead", "Rubric scored out of 100", "Lead reviewer (evidence check)", "sys"),
        ("interview", "Interview questions prepared", "Student capability agent" + (f" · {ai_actor}" if ai_on else " (code facts)"),
         "ai" if ai_on else "tool"),
        ("report", "Report ready", "Report builder", "sys"),
    ]
    return plan


def _prepare_interviews(ctx: Ctx) -> tuple[str, dict]:
    db, sub = ctx.db, ctx.sub
    existing = {i.student_id: i for i in sub.interviews}
    made, counts = 0, []
    for member in ctx.members:
        current = existing.get(member.id)
        if current and current.status != "ready":
            continue  # never replace an interview that was started or scored
        questions = interview.build_questions(ctx, member)
        if current:
            current.questions = questions
        else:
            db.add(Interview(submission_id=sub.id, student_id=member.id, questions=questions))
        made += 1
        counts.append(len(questions))
    mcqs = sum(1 for q in (questions if made else []) if q["type"] == "mcq")
    proof = f"{made} students · {min(counts) if counts else 0} questions each from their own code"
    return proof, {"students": made, "questions_each": counts, "mcq_in_last": mcqs}


def _sonar_scan(ctx: Ctx) -> tuple[str, dict]:
    result = sonar.run(ctx.root, ctx.sub.id)
    ctx.facts["sonar"] = result
    if not result.get("ran"):
        raise SkipStep(result.get("note", "SonarQube is not running"))
    proof = (f"{result['bugs']} bugs · {result['vulnerabilities']} vulnerabilities · {result['code_smells']} code smells · "
             f"{result['duplication_pct']}% duplicated · ratings {result['reliability']}/{result['security']}/"
             f"{result['maintainability']}")
    return proof, result


def _quality(ctx: Ctx, facts: dict) -> dict | None:
    try:
        return quality.build(ctx, facts)
    except Exception:  # the checklist is extra detail; a fault in it must not lose the report
        log.error("quality checklist failed: %s", traceback.format_exc())
        return None


def _build_report(ctx: Ctx) -> tuple[str, dict]:
    facts, sub = ctx.facts, ctx.sub
    review = dict(facts.get("review", {}))
    all_findings = review.get("findings", [])
    by_tool, by_file = {}, {}
    for finding in all_findings:
        by_tool[finding["tool"]] = by_tool.get(finding["tool"], 0) + 1
        by_file[finding["file"]] = by_file.get(finding["file"], 0) + 1
    review["by_tool"] = by_tool
    review["hot_files"] = [{"file": f, "findings": n} for f, n in sorted(by_file.items(), key=lambda kv: -kv[1])[:8]]
    review["findings"] = all_findings[:120]
    lead = facts.get("lead", {})
    sub.report = {
        "generated_at": now().isoformat() + "Z",
        "ai_mode": ctx.gateway.enabled,
        "model": config.GEMINI_MODEL if ctx.gateway.enabled else None,
        "type": facts.get("type"),
        "repo": facts.get("repo"),
        "structure": facts.get("structure"),
        "plagiarism": facts.get("plagiarism"),
        "ai": facts.get("ai"),
        "review": review,
        "tests": facts.get("tests"),
        "sonar": facts.get("sonar"),
        "run": facts.get("run"),
        "quality": _quality(ctx, facts),
        "strengths": [f for f in lead.get("kept", []) if f.get("kind") == "strength"],
        "weaknesses": [f for f in lead.get("kept", []) if f.get("kind") == "weakness"],
        "dropped_findings": len(lead.get("dropped", [])),
        "calc": lead.get("calc", []),
        "grade_bands": ctx.settings["grade_bands"],
        "improvements": improve.build(facts),
    }
    sub.stack = improve.stack_of(facts.get("structure"))
    return "Sent to the admin for approval", {}


def process(submission_id: int) -> None:
    db = SessionLocal()
    try:
        sub = db.get(Submission, submission_id)
        if not sub:
            return
        members = db.query(User).filter(User.team_id == sub.team_id, User.role == "student").all()
        owner_login = sub.repo_full_name.split("/", 1)[0].lower()
        owner = next((m for m in members if (m.github_login or "").lower() == owner_login), None)
        gateway = Gateway(names=[n for m in members for n in (m.name, m.login_id, m.github_login)])
        ctx = Ctx(db=db, sub=sub, members=members, settings=get_settings(db), gateway=gateway,
                  repo_token=owner.github_token if owner else None)
        for old in list(sub.stages):
            db.delete(old)
        sub.status, sub.error = "processing", None
        sub.tokens_in = sub.tokens_out = 0
        db.flush()
        stages = []
        for position, (key, name, actor, kind) in enumerate(_stage_plan(gateway.enabled)):
            stage = StageRun(submission_id=sub.id, position=position, key=key, name=name, actor=actor, kind=kind)
            db.add(stage)
            stages.append(stage)
        db.commit()

        steps = {
            "snapshot": snapshot.run, "repo": repo_analysis.run, "type": project_type.run,
            "structure": structure.run,
            "plagiarism": plagiarism.run, "review": code_review.run, "tests": code_review.run_tests,
            "ai": ai_signals.run, "sonar": _sonar_scan, "run": apprun.run, "lead": scoring.run, "interview": _prepare_interviews, "report": _build_report,
        }
        for agent in AGENTS:
            steps[f"agent_{agent['key']}"] = lambda c, a=agent: agents.run_agent(c, a)

        aborted = False
        for stage in stages:
            if aborted:
                stage.status, stage.proof = "skipped", "Not run because an earlier step failed"
                db.commit()
                continue
            if stage.key.startswith("agent_") and not gateway.enabled:
                stage.status, stage.proof = "skipped", "No Gemini key configured · scored from tool facts"
                db.commit()
                continue
            stage.status, stage.started_at = "running", now()
            db.commit()
            before_in, before_out = gateway.tokens_in, gateway.tokens_out
            try:
                proof, detail = steps[stage.key](ctx)
                stage.status, stage.proof, stage.detail = "done", proof, detail
            except SkipStep as exc:
                stage.status, stage.proof = "skipped", f"Skipped: {exc}"
            except StepError as exc:
                stage.status, stage.proof = "failed", str(exc)
            except Exception as exc:  # any unexpected failure is recorded, and the rest still runs
                log.error("stage %s failed: %s", stage.key, traceback.format_exc())
                db.rollback()
                stage.status, stage.proof = "failed", f"Internal error in this step ({type(exc).__name__})"
            stage.finished_at = now()
            stage.tokens_in = gateway.tokens_in - before_in
            stage.tokens_out = gateway.tokens_out - before_out
            sub.tokens_in, sub.tokens_out = gateway.tokens_in, gateway.tokens_out
            if stage.key == "snapshot":
                if stage.status != "done":
                    aborted, sub.status, sub.error = True, "failed", stage.proof
                else:
                    ctx.sources = load_sources(ctx.root)
                    if not ctx.sources:
                        stage.status, stage.proof = "failed", "The locked project has no code files."
                        aborted, sub.status, sub.error = True, "failed", (
                            f"The locked project {NO_CODE}. Ask the admin to reopen the lock, add the code, and lock again.")
            if stage.key == "type":
                ctx.rubric = scoring.load_rubric(ctx.facts.get("type", {}).get("family", "software"))
            if stage.key == "lead" and stage.status != "done":
                aborted, sub.status, sub.error = True, "failed", "Rubric scoring failed; an admin can run it again."
            db.commit()
        if not aborted:
            sub.status = "reviewed"
        db.commit()
    except Exception:
        log.error("pipeline crashed: %s", traceback.format_exc())
        db.rollback()
        sub = db.get(Submission, submission_id)
        if sub:
            sub.status, sub.error = "failed", "The pipeline stopped unexpectedly; an admin can run it again."
            db.commit()
    finally:
        try:
            snapshot.clean(config.WORK_DIR / str(submission_id))
        except OSError:
            pass
        db.close()


def refresh_run(submission_id: int) -> None:
    """Start the project and take the screenshots again, and rebuild the code quality checklist, for a project that
    already has a report. No AI is used and the marks do not change."""
    db = SessionLocal()
    try:
        sub = db.get(Submission, submission_id)
        if not sub or not sub.report:
            return
        members = db.query(User).filter(User.team_id == sub.team_id, User.role == "student").all()
        owner_login = sub.repo_full_name.split("/", 1)[0].lower()
        owner = next((m for m in members if (m.github_login or "").lower() == owner_login), None)
        ctx = Ctx(db=db, sub=sub, members=members, settings=get_settings(db), gateway=Gateway(names=[]),
                  repo_token=owner.github_token if owner else None)
        report = dict(sub.report)
        ctx.facts = {k: report.get(k) for k in ("review", "tests", "plagiarism", "sonar", "structure", "type") if report.get(k)}
        try:
            snapshot.run(ctx)
            ctx.sources = load_sources(ctx.root)
            try:
                apprun.run(ctx)
            except SkipStep as exc:
                ctx.facts.setdefault("run", {"started": False, "attempted": False, "note": str(exc), "pages": []})
            report["quality"] = _quality(ctx, ctx.facts) or report.get("quality")
        except StepError as exc:
            ctx.facts["run"] = {"started": False, "attempted": False, "note": str(exc), "pages": []}
        except Exception:
            log.error("project run failed: %s", traceback.format_exc())
            ctx.facts["run"] = {"started": False, "attempted": False, "pages": [],
                                "note": "The run stopped unexpectedly; it can be started again."}
        report["run"] = ctx.facts.get("run")
        sub.report = report
        db.commit()
    finally:
        try:
            snapshot.clean(config.WORK_DIR / str(submission_id))
        except OSError:
            pass
        db.close()


def queue_window(db, window: Window) -> int:
    subs = db.query(Submission).filter(Submission.window_id == window.id, Submission.status == "locked").all()
    for sub in subs:
        sub.status = "queued"
    if window.processing_started_at is None:
        window.processing_started_at = now()
    return len(subs)


def _recheck_when_batch_done(submission_id: int) -> None:
    """When the last queued project of an assessment finishes, compare all of them with each other."""
    try:
        with SessionLocal() as db:
            sub = db.get(Submission, submission_id)
            if not sub:
                return
            waiting = db.query(Submission).filter(Submission.window_id == sub.window_id,
                                                  Submission.status.in_(("queued", "processing"))).count()
            if not waiting and plagiarism.RECHECK_LOCK.acquire(blocking=False):
                try:
                    plagiarism.recheck(db, sub.window_id)
                    db.commit()
                finally:
                    plagiarism.RECHECK_LOCK.release()
    except Exception:
        log.error("plagiarism recheck error: %s", traceback.format_exc())


def claim_next(db) -> int | None:
    """Take the oldest queued project for this worker. Two workers can never get the same one:
    the status only changes if it is still 'queued' at the moment of the update."""
    for _ in range(8):
        row = (db.query(Submission.id).filter(Submission.status == "queued")
               .order_by(Submission.locked_at, Submission.id).first())
        if not row:
            return None
        taken = db.execute(update(Submission).where(Submission.id == row[0], Submission.status == "queued")
                           .values(status="processing")).rowcount
        db.commit()
        if taken:
            return row[0]
    return None


def start_workers(stop: threading.Event) -> list[threading.Thread]:
    with SessionLocal() as db:  # anything left mid-run by a restart goes back to the queue
        for sub in db.query(Submission).filter(Submission.status == "processing").all():
            sub.status = "queued"
        db.commit()
    threads = []
    for index in range(config.WORKERS):
        thread = threading.Thread(target=worker_loop, args=(stop, index == 0), daemon=True, name=f"review-worker-{index + 1}")
        thread.start()
        threads.append(thread)
    log.info("%s review workers started", config.WORKERS)
    return threads


def worker_loop(stop: threading.Event, lead: bool = True) -> None:
    while not stop.is_set():
        next_id = None
        try:
            with SessionLocal() as db:
                if lead:  # one worker watches for assessments set to start by themselves
                    due = db.query(Window).filter(Window.auto_process.is_(True), Window.closes_at <= now(),
                                                  Window.processing_started_at.is_(None)).all()
                    for window in due:
                        queue_window(db, window)
                    db.commit()
                next_id = claim_next(db)
        except Exception:
            log.error("worker loop error: %s", traceback.format_exc())
        if next_id:
            process(next_id)
            _recheck_when_batch_done(next_id)
        else:
            stop.wait(2)
