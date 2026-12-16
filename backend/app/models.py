from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base, now


class Team(Base):
    __tablename__ = "teams"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    section: Mapped[str] = mapped_column(String(40), default="")
    branch: Mapped[str] = mapped_column(String(40), default="")
    batch: Mapped[str] = mapped_column(String(40), default="")
    project_title: Mapped[str] = mapped_column(String(200), default="")
    leader_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    members: Mapped[list["User"]] = relationship(back_populates="team")


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    role: Mapped[str] = mapped_column(String(16))  # student | admin
    login_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(200))
    team_id: Mapped[int | None] = mapped_column(ForeignKey("teams.id"), nullable=True)
    github_login: Mapped[str | None] = mapped_column(String(64), nullable=True)
    github_token: Mapped[str | None] = mapped_column(String(200), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    team: Mapped[Team | None] = relationship(back_populates="members")


class Window(Base):
    """An assessment window. Only an admin creates it and sets its times."""

    __tablename__ = "windows"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(160))
    opens_at: Mapped[datetime] = mapped_column(DateTime)
    closes_at: Mapped[datetime] = mapped_column(DateTime)
    auto_process: Mapped[bool] = mapped_column(Boolean, default=False)
    processing_started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    interviews_open: Mapped[bool] = mapped_column(Boolean, default=False)
    interview_minutes: Mapped[int] = mapped_column(Integer, default=30)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Submission(Base):
    __tablename__ = "submissions"
    __table_args__ = (UniqueConstraint("team_id", "window_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    team_id: Mapped[int] = mapped_column(ForeignKey("teams.id"))
    window_id: Mapped[int] = mapped_column(ForeignKey("windows.id"))
    repo_full_name: Mapped[str] = mapped_column(String(160))
    branch: Mapped[str] = mapped_column(String(160))
    commit_sha: Mapped[str] = mapped_column(String(40))
    locked_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    locked_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    # locked (submitted) | queued | processing | reviewed | approved | failed | reopened (admin asked for changes;
    # `error` then holds the admin's note, and the team submits again into this same row)
    status: Mapped[str] = mapped_column(String(16), default="locked", index=True)
    project_type: Mapped[str | None] = mapped_column(String(60), nullable=True)
    plagiarism_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    ai_content_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    suggested_total: Mapped[float | None] = mapped_column(Float, nullable=True)
    suggested_grade: Mapped[str | None] = mapped_column(String(2), nullable=True)
    final_total: Mapped[float | None] = mapped_column(Float, nullable=True)
    final_grade: Mapped[str | None] = mapped_column(String(2), nullable=True)
    approved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    override_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    report: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)
    stack: Mapped[list | None] = mapped_column(JSON, nullable=True)  # what the project is built with, for the list
    team: Mapped[Team] = relationship()
    window: Mapped[Window] = relationship()
    stages: Mapped[list["StageRun"]] = relationship(
        back_populates="submission", cascade="all, delete-orphan", order_by="StageRun.position"
    )
    scores: Mapped[list["RubricScore"]] = relationship(
        back_populates="submission", cascade="all, delete-orphan", order_by="RubricScore.position"
    )
    interviews: Mapped[list["Interview"]] = relationship(back_populates="submission", cascade="all, delete-orphan")


class StageRun(Base):
    """One pipeline step for one submission: who did it, its status and its proof."""

    __tablename__ = "stage_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    submission_id: Mapped[int] = mapped_column(ForeignKey("submissions.id"), index=True)
    position: Mapped[int] = mapped_column(Integer)
    key: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(80))
    actor: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(8))  # sys | tool | ai
    status: Mapped[str] = mapped_column(String(12), default="queued")  # queued|running|done|failed|skipped
    proof: Mapped[str | None] = mapped_column(Text, nullable=True)
    detail: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    submission: Mapped[Submission] = relationship(back_populates="stages")


class RubricScore(Base):
    __tablename__ = "rubric_scores"
    id: Mapped[int] = mapped_column(primary_key=True)
    submission_id: Mapped[int] = mapped_column(ForeignKey("submissions.id"), index=True)
    position: Mapped[int] = mapped_column(Integer)
    key: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(120))
    max_marks: Mapped[float] = mapped_column(Float)
    level: Mapped[int] = mapped_column(Integer)  # 0..4
    suggested_marks: Mapped[float] = mapped_column(Float)
    final_marks: Mapped[float | None] = mapped_column(Float, nullable=True)
    source: Mapped[str] = mapped_column(String(40))  # tools | tools+ai
    rationale: Mapped[str] = mapped_column(Text, default="")
    evidence: Mapped[list | None] = mapped_column(JSON, nullable=True)
    submission: Mapped[Submission] = relationship(back_populates="scores")


class Fingerprint(Base):
    __tablename__ = "fingerprints"
    submission_id: Mapped[int] = mapped_column(ForeignKey("submissions.id"), primary_key=True)
    hashes: Mapped[list] = mapped_column(JSON)


class Interview(Base):
    __tablename__ = "interviews"
    __table_args__ = (UniqueConstraint("submission_id", "student_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    submission_id: Mapped[int] = mapped_column(ForeignKey("submissions.id"), index=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    status: Mapped[str] = mapped_column(String(16), default="ready")  # ready|in_progress|scored
    questions: Mapped[list] = mapped_column(JSON)  # includes answer keys; never sent to students
    answers: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    deadline_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    mcq_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    written_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    total: Mapped[float | None] = mapped_column(Float, nullable=True)
    verdict: Mapped[str | None] = mapped_column(String(40), nullable=True)
    grading: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    submission: Mapped[Submission] = relationship(back_populates="interviews")
    student: Mapped[User] = relationship()


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime, default=now)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    action: Mapped[str] = mapped_column(String(60))
    target: Mapped[str] = mapped_column(String(80), default="")
    detail: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class Setting(Base):
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON)


class WorkspaceEvent(Base):
    """What each student did in the portal editor: saves, pastes, runs. Teachers see it as evidence of how the project
    was built."""
    __tablename__ = "workspace_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    team_id: Mapped[int] = mapped_column(ForeignKey("teams.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)
    kind: Mapped[str] = mapped_column(String(16))  # save | create | delete | rename | run | lock
    path: Mapped[str] = mapped_column(String(300), default="")
    detail: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    user: Mapped["User"] = relationship()


class ExtensionToken(Base):
    """A sign-in key for the KL VS Code extension. Only its SHA-256 is stored; the student sees the key once."""
    __tablename__ = "extension_tokens"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    label: Mapped[str] = mapped_column(String(80), default="VS Code")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)


class LiveReview(Base):
    """The rolling review of a team's workspace: quick tool checks after every change, an AI review now and then."""
    __tablename__ = "live_reviews"
    team_id: Mapped[int] = mapped_column(ForeignKey("teams.id"), primary_key=True)
    status: Mapped[str] = mapped_column(String(16), default="idle")  # idle | checking | reviewing
    version: Mapped[str | None] = mapped_column(String(40), nullable=True)
    checked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    checks: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    ai: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    ai_version: Mapped[str | None] = mapped_column(String(40), nullable=True)
    ai_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    ai_day: Mapped[str] = mapped_column(String(10), default="")
    ai_today: Mapped[int] = mapped_column(Integer, default=0)
    history: Mapped[list | None] = mapped_column(JSON, nullable=True)  # [{at, version, high, medium, low, score}]


class RunJob(Base):
    """One sandbox run (a file, the tests or the app) waiting for, or done by, a sandbox server."""
    __tablename__ = "run_jobs"
    id: Mapped[int] = mapped_column(primary_key=True)
    team_id: Mapped[int] = mapped_column(ForeignKey("teams.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    mode: Mapped[str] = mapped_column(String(8))  # file | tests | app
    path: Mapped[str | None] = mapped_column(String(300), nullable=True)
    stdin: Mapped[str] = mapped_column(Text, default="")
    needs: Mapped[str] = mapped_column(String(80), default="")  # sandboxes the run needs, comma separated
    status: Mapped[str] = mapped_column(String(8), default="queued", index=True)  # queued | running | done
    worker: Mapped[str | None] = mapped_column(String(80), nullable=True)
    prefer_worker: Mapped[str | None] = mapped_column(String(80), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    note: Mapped[str] = mapped_column(String(400), default="")
    ok: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    state: Mapped[dict | None] = mapped_column(JSON, nullable=True)  # output, log, exit code, result
    user: Mapped["User"] = relationship()


class RunWorker(Base):
    """A sandbox server that takes runs from the queue (the portal server itself, or another machine)."""
    __tablename__ = "run_workers"
    name: Mapped[str] = mapped_column(String(80), primary_key=True)
    last_seen: Mapped[datetime] = mapped_column(DateTime, default=now)
    caps: Mapped[list | None] = mapped_column(JSON, nullable=True)
    slots: Mapped[int] = mapped_column(Integer, default=1)
    busy: Mapped[int] = mapped_column(Integer, default=0)
    cpus: Mapped[int | None] = mapped_column(Integer, nullable=True)
    done: Mapped[int] = mapped_column(Integer, default=0)
