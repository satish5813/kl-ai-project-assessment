"""Create the first admin, and optionally load a roster CSV.

    python -m app.seed --roster seed/roster.example.csv
"""
import argparse
import csv
import secrets
from pathlib import Path

from . import config
from .db import SessionLocal, init_db
from .models import Team, User
from .security import hash_password


def ensure_admin(db) -> None:
    if db.query(User).filter(User.role == "admin").first():
        return
    password = config.ADMIN_PASSWORD or secrets.token_urlsafe(12)
    db.add(User(role="admin", login_id=config.ADMIN_LOGIN, name="Administrator", password_hash=hash_password(password)))
    db.commit()
    if not config.ADMIN_PASSWORD:
        note = config.DATA_DIR / "initial_admin.txt"
        note.write_text(f"login: {config.ADMIN_LOGIN}\npassword: {password}\n", encoding="utf-8")
        print(f"First admin created. Its sign-in details are in {note}")


def load_roster(db, path: Path) -> int:
    count = 0
    with path.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            row = {k.strip(): (v or "").strip() for k, v in row.items() if k}
            if not row.get("roll_no") or db.query(User).filter(User.login_id == row["roll_no"]).first():
                continue
            team = db.query(Team).filter(Team.name == row["team"]).first()
            if not team:
                team = Team(name=row["team"], section=row.get("section", ""), branch=row.get("branch", ""))
                db.add(team)
                db.flush()
            db.add(User(role="student", login_id=row["roll_no"], name=row["name"], team_id=team.id,
                        password_hash=hash_password(row["password"])))
            count += 1
    db.commit()
    return count


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--roster", type=Path)
    args = parser.parse_args()
    init_db()
    with SessionLocal() as session:
        ensure_admin(session)
        if args.roster:
            print(f"{load_roster(session, args.roster)} students added from {args.roster}")
