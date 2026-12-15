import os
import subprocess
import tempfile
from pathlib import Path

_DATA = tempfile.mkdtemp(prefix="pa-test-")
# TEST_DATABASE_URL runs the tests on PostgreSQL (an empty database: every test drops and makes the tables).
os.environ.update(DATA_DIR=_DATA, RUN_WORKER="0", GEMINI_API_KEY="", GITHUB_CLIENT_ID="",
                  ADMIN_LOGIN="admin", ADMIN_PASSWORD="test-admin-pass",
                  DATABASE_URL=os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{_DATA}/t.db")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import github  # noqa: E402
from app.db import Base, SessionLocal, engine, now  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Team, User  # noqa: E402
from app.pipeline import snapshot  # noqa: E402
from app.security import hash_password  # noqa: E402
from app.seed import ensure_admin  # noqa: E402

CALC = '''import math


def add_numbers(first, second):
    """Add two numbers."""
    return first + second


def circle_area(radius):
    if radius < 0:
        raise ValueError("radius must be positive")
    return math.pi * radius * radius


def average(values):
    total = 0
    for value in values:
        total = add_numbers(total, value)
    return total / len(values)
'''
STORE = '''import json
from calc import average


class ScoreStore:
    def __init__(self, path):
        self.path = path
        self.scores = {}

    def record_score(self, student, marks):
        self.scores.setdefault(student, []).append(marks)

    def student_average(self, student):
        return average(self.scores[student])

    def save_scores(self):
        with open(self.path, "w") as handle:
            json.dump(self.scores, handle)


def load_store(path):
    store = ScoreStore(path)
    with open(path) as handle:
        store.scores = json.load(handle)
    return store
'''
REPORT = '''from store import load_store


def build_report(path, student):
    store = load_store(path)
    mean = store.student_average(student)
    return format_line(student, mean)


def format_line(student, mean):
    return f"{student}: {mean:.1f}"


def top_student(path):
    store = load_store(path)
    best = None
    for name in store.scores:
        if best is None or store.student_average(name) > store.student_average(best):
            best = name
    return best
'''
TESTS = '''from calc import add_numbers, average, circle_area


def test_add_numbers():
    assert add_numbers(2, 3) == 5


def test_average():
    assert average([2, 4]) == 3


def test_circle_area_zero():
    assert circle_area(0) == 0
'''
README = "# Score tracker\n\n## Features\nRecords marks and reports averages.\n\n## Install\npip install -r requirements.txt\n\n## Usage\npython report.py\n"


def _git(args, cwd, name="Alice", email="alice@users.noreply.github.com"):
    env = dict(os.environ, GIT_AUTHOR_NAME=name, GIT_AUTHOR_EMAIL=email, GIT_COMMITTER_NAME=name,
               GIT_COMMITTER_EMAIL=email)
    return subprocess.run(["git", *args], cwd=cwd, env=env, check=True, capture_output=True, text=True).stdout.strip()


def make_repo(root: Path, extra: str = "") -> str:
    root.mkdir(parents=True)
    _git(["init", "-q", "-b", "main"], root)
    (root / "README.md").write_text(README, encoding="utf-8")
    (root / "calc.py").write_text(CALC + extra, encoding="utf-8")
    _git(["add", "."], root)
    _git(["commit", "-q", "-m", "calc"], root)
    (root / "store.py").write_text(STORE, encoding="utf-8")
    (root / "report.py").write_text(REPORT, encoding="utf-8")
    _git(["add", "."], root)
    _git(["commit", "-q", "-m", "store and report"], root, "Bob", "bob@users.noreply.github.com")
    (root / "tests").mkdir()
    (root / "tests" / "test_calc.py").write_text(TESTS, encoding="utf-8")
    _git(["add", "."], root)
    _git(["commit", "-q", "-m", "tests"], root)
    return _git(["rev-parse", "HEAD"], root)


@pytest.fixture()
def world(tmp_path, monkeypatch):
    """A clean database, two teams, and GitHub replaced by local repositories."""
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    import shutil
    shutil.rmtree(Path(_DATA) / "corpus", ignore_errors=True)  # stored sources of the previous test
    repos = {"alice/tracker": tmp_path / "alice-tracker", "carol/tracker-copy": tmp_path / "carol-copy"}
    shas = {"alice/tracker": make_repo(repos["alice/tracker"]),
            "carol/tracker-copy": make_repo(repos["carol/tracker-copy"])}
    with SessionLocal() as db:
        ensure_admin(db)
        for team_name, people in (("Team 01", [("s1", "Alice Rao", "alice"), ("s2", "Bob Kumar", "bob")]),
                                  ("Team 02", [("s3", "Carol Devi", "carol")])):
            team = Team(name=team_name, section="A", branch="CSE")
            db.add(team)
            db.flush()
            for roll, name, _ in people:
                db.add(User(role="student", login_id=roll, name=name, team_id=team.id,
                            password_hash=hash_password("pw-" + roll)))
        db.commit()

    monkeypatch.setattr(github, "get_user", lambda login: {"login": login, "name": login})
    monkeypatch.setattr(github, "list_repos", lambda login, token=None: [
        {"full_name": name, "default_branch": "main"} for name in repos if name.startswith(login + "/")])
    monkeypatch.setattr(github, "repo_info", lambda name, token=None: {
        "full_name": name, "default_branch": "main", "size_kb": 10, "private": False, "fork": False, "parent": None})
    monkeypatch.setattr(github, "list_branches", lambda name, token=None: [{"name": "main", "sha": shas[name]}])
    monkeypatch.setattr(github, "has_code", lambda name, token=None: True)
    monkeypatch.setattr(github, "commit_author_login", lambda *a, **k: None)

    def local_snapshot(ctx):
        from app import config
        dest = config.WORK_DIR / str(ctx.sub.id)
        snapshot.clean(dest)
        subprocess.run(["git", "clone", "-q", str(repos[ctx.sub.repo_full_name]), str(dest)], check=True)
        ctx.root = dest
        return "local snapshot", {}

    monkeypatch.setattr(snapshot, "run", local_snapshot)
    from app.pipeline import sonar
    monkeypatch.setattr(sonar, "version", lambda: None)  # tests do not depend on a SonarQube server
    return {"repos": repos, "shas": shas, "now": now}


def login(roll: str, password: str | None = None) -> TestClient:
    client = TestClient(app)
    response = client.post("/api/auth/login", json={"login_id": roll, "password": password or "pw-" + roll})
    assert response.status_code == 200, response.text
    return client


@pytest.fixture()
def admin(world):
    return login("admin", "test-admin-pass")
