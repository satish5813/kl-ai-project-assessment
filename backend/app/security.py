import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from datetime import timedelta

from fastapi import Cookie, Depends, Header, HTTPException, Request
from sqlalchemy.orm import Session

from . import config
from .db import get_db, now
from .models import AuditLog, ExtensionToken, Setting, User

COOKIE = "pa_session"

DEFAULT_SETTINGS = {
    # Lower bound of each grade, out of 100. Anything below C is D.
    "grade_bands": {"A": 80, "B": 65, "C": 50},
    # Interview verdicts, out of 100.
    "interview_bands": {"own_work": 70, "needs_viva": 40},
    # Gemini prices in US dollars per million tokens, and the rupee rate used to show cost per project.
    "ai_prices": {"input_usd_per_million": 0.30, "output_usd_per_million": 2.50, "usd_to_inr": 90.0},
    # If true, the AI-content estimate lowers the originality marks. Off by default:
    # the estimate is evidence for the admin, not proof.
    "ai_content_affects_marks": False,
    # The live review of portal and VS Code workspaces. Tool checks run after every change and cost nothing.
    # The AI review runs at most every `ai_every_minutes` (0 switches the automatic review off) and at most
    # `ai_daily_per_team` times a day per team, counting the reviews students ask for.
    "live_review": {"ai_every_minutes": 15, "ai_daily_per_team": 20},
}

EXTENSION_PREFIX = "klx_"
EXTENSION_DAYS = 120
# A VS Code key reaches only the workspace, never the rest of the student's account.
EXTENSION_PATHS = ("/api/student/workspace", "/api/ext/")


def new_extension_token() -> tuple[str, str]:
    token = EXTENSION_PREFIX + secrets.token_urlsafe(32)
    return token, hashlib.sha256(token.encode()).hexdigest()


def extension_expiry():
    return now() + timedelta(days=EXTENSION_DAYS)


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return base64.b64encode(salt + digest).decode()


def verify_password(password: str, stored: str) -> bool:
    try:
        raw = base64.b64decode(stored)
    except ValueError:
        return False
    salt, digest = raw[:16], raw[16:]
    return hmac.compare_digest(digest, hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1))


def make_token(user_id: int, hours: int = 12) -> str:
    payload = base64.urlsafe_b64encode(
        json.dumps({"u": user_id, "e": int(time.time()) + hours * 3600}).encode()
    ).decode()
    signature = hmac.new(config.SECRET_KEY, payload.encode(), "sha256").hexdigest()
    return f"{payload}.{signature}"


def read_token(token: str | None) -> int | None:
    if not token or "." not in token:
        return None
    payload, signature = token.rsplit(".", 1)
    expected = hmac.new(config.SECRET_KEY, payload.encode(), "sha256").hexdigest()
    if not hmac.compare_digest(signature, expected):
        return None
    try:
        data = json.loads(base64.urlsafe_b64decode(payload.encode()))
    except ValueError:
        return None
    if data.get("e", 0) < time.time():
        return None
    return data.get("u")


def _extension_user(request: Request, authorization: str, db: Session) -> User | None:
    token = authorization[7:].strip()
    if not token.startswith(EXTENSION_PREFIX):
        return None
    if not request.url.path.startswith(EXTENSION_PATHS):
        raise HTTPException(403, "A VS Code key only works for the project workspace.")
    row = db.query(ExtensionToken).filter(
        ExtensionToken.token_hash == hashlib.sha256(token.encode()).hexdigest()).one_or_none()
    if not row or row.revoked or row.expires_at < now():
        raise HTTPException(401, "This VS Code key is not valid any more. Make a new one in the portal.")
    if not row.last_used_at or (now() - row.last_used_at).total_seconds() > 300:
        row.last_used_at = now()
        db.commit()
    return db.get(User, row.user_id)


def current_user(request: Request, pa_session: str | None = Cookie(default=None),
                 authorization: str | None = Header(default=None), db: Session = Depends(get_db)) -> User:
    if authorization and authorization.lower().startswith("bearer "):
        user = _extension_user(request, authorization, db)
        if user:
            return user
    user_id = read_token(pa_session)
    user = db.get(User, user_id) if user_id else None
    if not user:
        raise HTTPException(401, "Sign in to continue")
    return user


def require_student(user: User = Depends(current_user)) -> User:
    if user.role != "student":
        raise HTTPException(403, "Students only")
    return user


def require_admin(user: User = Depends(current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(403, "Admins only")
    return user


def audit(db: Session, user: User | None, action: str, target: str = "", detail: dict | None = None) -> None:
    db.add(AuditLog(user_id=user.id if user else None, action=action, target=target, detail=detail))


def get_settings(db: Session) -> dict:
    merged = json.loads(json.dumps(DEFAULT_SETTINGS))
    for row in db.query(Setting).all():
        if row.key in merged:
            merged[row.key] = row.value["v"]
    return merged


def save_setting(db: Session, key: str, value) -> None:
    if key not in DEFAULT_SETTINGS:
        raise HTTPException(400, f"Unknown setting {key}")
    row = db.get(Setting, key)
    if row:
        row.value = {"v": value}
    else:
        db.add(Setting(key=key, value={"v": value}))


def grade_for(total: float, bands: dict) -> str:
    for letter in ("A", "B", "C"):
        if total >= bands[letter]:
            return letter
    return "D"
