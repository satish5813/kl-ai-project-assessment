import time

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import User
from ..security import COOKIE, audit, current_user, make_token, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])
_attempts: dict[str, list[float]] = {}


class LoginBody(BaseModel):
    login_id: str
    password: str


def user_json(user: User) -> dict:
    return {"id": user.id, "role": user.role, "login_id": user.login_id, "name": user.name,
            "github_login": user.github_login}


@router.post("/login")
def login(body: LoginBody, response: Response, db: Session = Depends(get_db)):
    key = body.login_id.strip().lower()
    recent = [t for t in _attempts.get(key, []) if t > time.time() - 300]
    if len(recent) >= 8:
        raise HTTPException(429, "Too many attempts. Wait five minutes and try again.")
    user = db.query(User).filter(User.login_id == body.login_id.strip()).first()
    if not user or not verify_password(body.password, user.password_hash):
        _attempts[key] = recent + [time.time()]
        raise HTTPException(401, "That ID and password don't match.")
    _attempts.pop(key, None)
    response.set_cookie(COOKIE, make_token(user.id), httponly=True, samesite="lax", max_age=12 * 3600)
    audit(db, user, "login")
    db.commit()
    return user_json(user)


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie(COOKIE)
    return {"ok": True}


@router.get("/me")
def me(user: User = Depends(current_user)):
    return user_json(user)
