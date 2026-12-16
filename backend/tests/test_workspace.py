"""The portal editor: saving with version history, conflicts, renames, uploads, locking a workspace as the team's
project, the activity teachers see, and real runs in the sandbox when Docker is available."""
import base64
import io
import shutil
import tarfile
import time
import zipfile
from types import SimpleNamespace

import pytest

from app import config, workspace, workspace_run
from app.db import SessionLocal
from app.models import Submission, Team
from app.pipeline import sandbox
from app.pipeline.snapshot import clean
from app.pipeline.snapshot import run as real_snapshot

from .conftest import login
from .test_flow import make_window


@pytest.fixture()
def ws(world):
    clean(config.WORKSPACES_DIR)  # Git keeps its objects read-only on Windows
    yield world
    clean(config.WORKSPACES_DIR)


def team_id(name="Team 01") -> int:
    with SessionLocal() as db:
        return db.query(Team).filter(Team.name == name).one().id


def test_sandbox_images_built_while_the_portal_runs_are_found(monkeypatch):
    """The run servers ask Docker again every minute, so an image the admin builds later is offered without a restart."""
    from app.pipeline import apprun
    built = {"pa-sandbox-python:1"}
    monkeypatch.setattr(sandbox, "_available", None)  # the real cached answers come back after the test
    monkeypatch.setattr(apprun, "_ready", None)
    monkeypatch.setattr(sandbox, "_has_image", lambda image: image in built)
    monkeypatch.setattr(apprun, "_has_image", lambda image: image in built)
    monkeypatch.setattr(sandbox.shutil, "which", lambda name: "/usr/bin/docker")
    assert workspace_run.caps(refresh=True) == {"python", "check"}
    built |= {"pa-sandbox-java:1", sandbox.PROXY_IMAGE}
    assert workspace_run.caps() == {"python", "check"}  # between the minute checks the answer is kept
    assert workspace_run.caps(refresh=True) == {"python", "java", "check"}


def test_unsafe_paths_are_refused():
    for bad in ("../x.py", "a/../../x", ".git/config", "CON.txt", "", "x" * 400, "a/b./c", "nul"):
        with pytest.raises(workspace.WorkspaceError):
            workspace.clean_path(bad)
    assert workspace.clean_path("\\src\\main.py") == "src/main.py"
    assert workspace.clean_path(".gitignore") == ".gitignore"


def test_saves_are_versions_by_the_student_who_made_them(ws):
    alice, bob = login("s1"), login("s2")
    made = alice.put("/api/student/workspace/file", json={"path": "app/main.py", "content": "print('hi')\n", "typed": 12})
    assert made.status_code == 200, made.text
    first = made.json()["hash"]
    # a second save soon after is folded into the same version
    again = alice.put("/api/student/workspace/file", json={"path": "app/main.py", "content": "print('hello')\n",
                                                           "base_hash": first, "typed": 3}).json()
    again2 = alice.put("/api/student/workspace/file", json={"path": "app/main.py", "content": "print('hello!')\n",
                                                            "base_hash": again["hash"]}).json()
    # Bob still has the first version open: his save is refused instead of overwriting Alice's work
    clash = bob.put("/api/student/workspace/file", json={"path": "app/main.py", "content": "x = 1\n", "base_hash": first})
    assert clash.status_code == 409 and "newer version" in clash.json()["detail"]
    assert bob.put("/api/student/workspace/file", json={"path": "app/util.py", "content": "def f():\n    return 1\n"}).status_code == 200
    # creating a file that exists is refused
    assert bob.put("/api/student/workspace/file", json={"path": "APP/main.py", "content": ""}).status_code == 409
    history = alice.get("/api/student/workspace/history").json()
    messages = [h["message"] for h in history]
    assert messages[:3] == ["Add app/util.py", "Edit app/main.py", "Add app/main.py"]
    assert history[0]["login_id"] == "s2" and history[1]["login_id"] == "s1"
    read = alice.get("/api/student/workspace/file", params={"path": "app/main.py"}).json()
    assert read["content"] == "print('hello!')\n" and read["hash"] == again2["hash"]


def test_rename_delete_upload_and_download(ws):
    alice = login("s1")
    alice.put("/api/student/workspace/file", json={"path": "src/a.py", "content": "A = 1\n"})
    alice.put("/api/student/workspace/file", json={"path": "src/b.py", "content": "B = 2\n"})
    assert alice.post("/api/student/workspace/rename", json={"path": "src", "to": "lib"}).json()["moved"] == ["lib/a.py", "lib/b.py"]
    png = base64.b64encode(b"\x89PNG\r\n\x1a\n" + bytes(range(256))).decode()
    added = alice.post("/api/student/workspace/upload", json={"files": [
        {"path": "static/logo.png", "data": png},
        {"path": "node_modules/left-pad/index.js", "data": base64.b64encode(b"x").decode()},
        {"path": "README.md", "data": base64.b64encode(b"# Shop\n").decode()}]}).json()["added"]
    assert sorted(added) == ["README.md", "static/logo.png"]
    assert alice.get("/api/student/workspace/file", params={"path": "static/logo.png"}).json()["binary"] is True
    assert alice.post("/api/student/workspace/delete", json={"path": "lib/a.py"}).status_code == 200
    names = [f["path"] for f in alice.get("/api/student/workspace").json()["files"]]
    assert names == ["lib/b.py", "README.md", "static/logo.png"]
    zipped = zipfile.ZipFile(io.BytesIO(alice.get("/api/student/workspace/download").content))
    assert sorted(n for n in zipped.namelist() if not n.endswith("/")) == ["README.md", "lib/b.py", "static/logo.png"]
    # a file can't take the name of a folder
    assert alice.put("/api/student/workspace/file", json={"path": "lib", "content": ""}).status_code == 409


def test_limits_are_enforced(ws, monkeypatch):
    monkeypatch.setattr(workspace, "MAX_FILE", 100)
    alice = login("s1")
    big = alice.put("/api/student/workspace/file", json={"path": "big.txt", "content": "x" * 200})
    assert big.status_code == 413


def test_team_locks_its_workspace_and_the_review_reads_it(ws, admin, monkeypatch):
    from app import live_review
    monkeypatch.setattr(live_review, "touch", lambda team: None)  # the test says when a version is checked
    monkeypatch.setattr(live_review, "_check_timers", {})  # not the earlier tests' pending checks
    monkeypatch.setattr(live_review, "_running", set())

    def why(response):
        return response.json()["detail"]
    make_window(admin)
    with SessionLocal() as db:
        from app.models import User
        db.get(Team, team_id()).leader_id = db.query(User).filter(User.login_id == "s1").one().id
        db.commit()
    leader, member = login("s1"), login("s2")
    assert leader.post("/api/student/workspace/lock").status_code == 400  # empty
    leader.put("/api/student/workspace/file", json={"path": "README.md", "content": "# Calculator\n"})
    refused = leader.post("/api/student/workspace/lock")  # a project still being built: no code yet
    assert refused.status_code == 400 and "no code files yet" in why(refused)
    leader.put("/api/student/workspace/file", json={"path": "calc.py", "content": "def add(a, b):\n    return a + b\n"})
    member.put("/api/student/workspace/file", json={"path": "test_calc.py",
                                                    "content": "from calc import add\n\n\ndef test_add():\n    assert add(1, 2) == 3\n"})
    assert member.post("/api/student/workspace/lock").status_code == 403  # only the leader
    # submitting is not gated by the steps: what is still open comes back as advice
    tid = team_id()
    live_review.store(tid, {"version": workspace.head(tid), "counts": {"high": 2, "medium": 1, "low": 0}})
    done = leader.post("/api/student/workspace/lock")
    assert done.status_code == 200, done.text
    assert any('"must fix"' in step for step in done.json()["open_steps"])
    version = done.json()["commit"]
    state = leader.get("/api/student/state").json()
    assert state["phase"] == "locked" and state["submission"]["repo"] == f"portal/team-{tid}" and not state["reopened"]
    refused = leader.post("/api/student/workspace/lock")
    assert refused.status_code == 409 and "already submitted" in why(refused)
    # work carries on after submitting; the submitted version stays as it was
    leader.put("/api/student/workspace/file", json={"path": "later.py", "content": "LATER = True\n"})
    with SessionLocal() as db:
        sub = db.query(Submission).one()
        sub_id = sub.id
        ctx = SimpleNamespace(sub=sub, repo_token=None, root=None)
        real_snapshot(ctx)
        names = sorted(p.name for p in ctx.root.iterdir() if p.name != ".git")
    assert names == ["README.md", "calc.py", "test_calc.py"] and sub.commit_sha == version
    shutil.rmtree(ctx.root, ignore_errors=True)
    # the admin sends it back for changes, with a note; the team submits again into the same submission
    assert admin.post(f"/api/admin/submissions/{sub_id}/reopen", json={"note": " "}).status_code == 400
    assert admin.post(f"/api/admin/submissions/{sub_id}/reopen", json={"note": "Add input checks to add()."}).status_code == 200
    assert admin.post(f"/api/admin/submissions/{sub_id}/reopen", json={"note": "Again"}).status_code == 409
    state = leader.get("/api/student/state").json()
    assert state["phase"] == "select" and state["reopened"]["note"] == "Add input checks to add()."
    again = leader.post("/api/student/workspace/lock")
    assert again.status_code == 200, again.text
    with SessionLocal() as db:
        sub = db.query(Submission).one()
        assert (sub.id, sub.status, sub.error) == (sub_id, "locked", None)
        assert sub.commit_sha == again.json()["commit"] != version
    assert leader.get("/api/student/state").json()["phase"] == "locked"


def test_teachers_see_how_the_project_was_built(ws, admin):
    alice, bob = login("s1"), login("s2")
    alice.put("/api/student/workspace/file", json={"path": "a.py", "content": "x = 1\n" * 10, "typed": 3000, "pasted": 200,
                                                   "largest_paste": 200})
    bob.put("/api/student/workspace/file", json={"path": "b.py", "content": "y = 2\n" * 900, "typed": 100, "pasted": 5400,
                                                 "largest_paste": 5400})
    data = admin.get(f"/api/admin/teams/{team_id()}/workspace").json()
    people = {p["login_id"]: p for p in data["people"]}
    assert people["s1"]["saves"] == 1 and people["s1"]["flags"] == []
    assert people["s2"]["paste_pct"] == 98 and people["s2"]["flags"] and people["s2"]["lines_added"] == 900
    assert data["used"] and data["files"] == 2 and data["recent"][0]["who"] == "Bob Kumar"
    assert login("s3").get("/api/student/workspace").json()["files"] == []  # other teams see their own workspace


def _wait(client, seconds=240):
    end = time.time() + seconds
    while time.time() < end:
        state = client.get("/api/student/workspace/run").json()
        if state and state["status"] == "done":
            return state
        time.sleep(1)
    raise AssertionError("the run did not finish")


needs_docker = pytest.mark.skipif(not {"python", "java"} <= sandbox.available(), reason="sandbox images not built")


@needs_docker
def test_run_a_python_file_with_input_and_no_network(ws):
    alice = login("s1")
    alice.put("/api/student/workspace/file", json={"path": "tools/greet.py", "content": (
        "import helper, socket\n"
        "name = input()\n"
        "print(helper.shout(name))\n"
        "try:\n    socket.create_connection(('pypi.org', 443), timeout=3)\n    print('online')\n"
        "except OSError:\n    print('offline')\n")})
    alice.put("/api/student/workspace/file", json={"path": "tools/helper.py", "content": "def shout(s):\n    return s.upper() + '!'\n"})
    started = alice.post("/api/student/workspace/run", json={"mode": "file", "path": "tools/greet.py", "stdin": "asha\n"})
    assert started.status_code == 200, started.text
    assert alice.post("/api/student/workspace/run", json={"mode": "tests"}).status_code == 400  # one at a time
    state = _wait(alice)
    assert state["ok"], state
    assert "ASHA!" in state["output"] and "offline" in state["output"]


@needs_docker
def test_run_java_in_a_package_and_a_runaway_program(ws, monkeypatch):
    alice = login("s1")
    alice.put("/api/student/workspace/file", json={"path": "src/shop/Main.java", "content": (
        "package shop;\n\npublic class Main {\n    public static void main(String[] a) {\n"
        "        System.out.println(\"Total \" + Cart.total(new int[]{2, 3}));\n    }\n}\n")})
    alice.put("/api/student/workspace/file", json={"path": "src/shop/Cart.java", "content": (
        "package shop;\n\npublic class Cart {\n    static int total(int[] p) {\n        int t = 0;\n"
        "        for (int x : p) t += x;\n        return t;\n    }\n}\n")})
    alice.post("/api/student/workspace/run", json={"mode": "file", "path": "src/shop/Main.java"})
    state = _wait(alice)
    assert state["ok"] and "Total 5" in state["output"], state
    monkeypatch.setattr(workspace_run, "RUN_SECONDS", 3)
    alice.put("/api/student/workspace/file", json={"path": "loop.py", "content": "while True:\n    pass\n"})
    alice.post("/api/student/workspace/run", json={"mode": "file", "path": "loop.py"})
    state = _wait(alice)
    assert not state["ok"] and "time limit" in state["note"]


def test_large_data_files_stay_out_of_the_versions(ws, monkeypatch):
    monkeypatch.setattr(workspace, "MAX_FILE", 1024)
    alice = login("s1")
    alice.put("/api/student/workspace/file", json={"path": "train.py", "content": "print(1)\n"})
    big = ("id,price\n" + "".join(f"{i},{i * 3}\n" for i in range(400))).encode()
    saved = alice.put("/api/student/workspace/dataset", params={"path": "data/sales.csv"}, content=big)
    assert saved.status_code == 200, saved.text
    assert saved.json()["dataset"] is True
    listing = {f["path"]: f for f in alice.get("/api/student/workspace").json()["files"]}
    assert listing["data/sales.csv"]["dataset"] is True and listing["train.py"]["dataset"] is False
    opened = alice.get("/api/student/workspace/file", params={"path": "data/sales.csv"}).json()
    assert opened["dataset"] and opened["preview"][0] == "id,price"
    root = workspace.folder(team_id())
    tracked = workspace.git(["ls-files"], cwd=root).split()
    assert "train.py" in tracked and "data/sales.csv" not in tracked
    # a moved dataset stays outside the versions
    alice.post("/api/student/workspace/rename", json={"path": "data", "to": "datasets"})
    assert "datasets/sales.csv" not in workspace.git(["ls-files"], cwd=root).split()
    assert (root / "datasets" / "sales.csv").read_bytes() == big


def test_import_a_repository_with_all_its_folders(ws, monkeypatch, tmp_path):
    source = tmp_path / "upstream"
    (source / "src" / "pages").mkdir(parents=True)
    (source / "src" / "pages" / "Home.jsx").write_text("export default () => null\n")
    (source / "package.json").write_text('{"name": "shop"}\n')
    (source / "node_modules" / "x").mkdir(parents=True)
    (source / "node_modules" / "x" / "i.js").write_text("x\n")
    (source / "coverage").mkdir()
    (source / "coverage" / "lcov.js").write_text("x\n")  # made by a test tool, so left out too
    workspace.git(["init", "-q", "-b", "main"], cwd=source)
    workspace.git(["add", "-A"], cwd=source)
    workspace.git(["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "x"], cwd=source)
    real_git = workspace.git

    def fake_git(args, **kw):  # stand in for GitHub with a local repository
        if "clone" in args:
            args = ["-c", "protocol.file.allow=always", *[str(source) if a.startswith("https://github.com/") else a for a in args]]
        return real_git(args, **kw)
    monkeypatch.setattr(workspace, "git", fake_git)
    alice = login("s1")
    assert alice.post("/api/student/workspace/import", json={"repo": "not a link"}).status_code == 400
    assert alice.get("/api/student/state").json()["workspace_has_code"] is False
    done = alice.post("/api/student/workspace/import", json={"repo": "https://github.com/someone/shop", "into": ""})
    assert done.status_code == 200, done.text
    assert alice.get("/api/student/state").json()["workspace_has_code"] is True  # the dashboard moves on to "Lock project"
    names = sorted(f["path"] for f in alice.get("/api/student/workspace").json()["files"])
    assert names == ["package.json", "src/pages/Home.jsx"]
    assert alice.get("/api/student/workspace/history").json()[0]["message"] == "Import someone/shop"
    again = alice.post("/api/student/workspace/import", json={"repo": "someone/shop"})
    assert again.status_code == 409  # would replace files
    assert alice.post("/api/student/workspace/import", json={"repo": "someone/shop", "into": "copy"}).status_code == 200
    monkeypatch.setattr(workspace, "MAX_FILES", 5)  # 4 files are in the workspace now; 2 more would be too many
    big = alice.post("/api/student/workspace/import", json={"repo": "someone/shop", "into": "third"})
    assert big.status_code == 413
    assert "has 2 code files" in big.text and "plus 4 files already" in big.text and "src/ (1 file)" in big.text


def test_ai_help_answers_and_is_limited(ws, monkeypatch):
    seen = {}

    def fake_ask(self, task, material, schema, max_output_tokens=2048):
        seen["material"] = self.redact(material)
        return {"answer": "Line 1 divides by zero.", "steps": ["Check the divisor"], "snippets": []}
    monkeypatch.setattr("app.routers.workspace.Gateway.ask", fake_ask)
    monkeypatch.setattr(config, "GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(config, "WORKSPACE_AI_DAILY", 2)
    alice = login("s1")
    alice.put("/api/student/workspace/file", json={"path": "calc.py", "content": "print(1 / 0)\n"})
    reply = alice.post("/api/student/workspace/ai", json={"question": "Why does it crash?", "path": "calc.py"})
    assert reply.status_code == 200, reply.text
    assert reply.json()["answer"].startswith("Line 1") and reply.json()["used_today"] == 1
    assert "1: print(1 / 0)" in seen["material"] and "Why does it crash?" in seen["material"]
    alice.post("/api/student/workspace/ai", json={"question": "And now?"})
    assert alice.post("/api/student/workspace/ai", json={"question": "Third?"}).status_code == 429
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    assert alice.post("/api/student/workspace/ai", json={"question": "Off?"}).status_code == 503


@needs_docker
def test_sqlite_files_and_datasets_in_runs(ws, monkeypatch):
    monkeypatch.setattr(workspace, "MAX_FILE", 1024)
    alice = login("s1")
    alice.put("/api/student/workspace/dataset", params={"path": "data/big.csv"}, content=b"n\n" + b"7\n" * 1000)
    alice.put("/api/student/workspace/file", json={"path": "app.py", "content": (
        "import sqlite3\n"
        "rows = open('data/big.csv').read().split()\n"
        "db = sqlite3.connect('shop.db')\n"
        "db.execute('create table if not exists visits (n int)')\n"
        "db.execute('insert into visits values (1)')\n"
        "db.commit()\n"
        "print('rows', len(rows), 'visits', db.execute('select count(*) from visits').fetchone()[0])\n")})
    for expected in ("visits 1", "visits 2"):
        alice.post("/api/student/workspace/run", json={"mode": "file", "path": "app.py"})
        state = _wait(alice)
        assert state["ok"] and "rows 1001" in state["output"] and expected in state["output"], state
    assert (workspace.folder(team_id()) / "shop.db").is_file()


def test_dataset_from_a_google_drive_link(ws, monkeypatch):
    import httpx

    from app import drive
    asked = []
    csv = b"city,sales\n" + b"Vijayawada,10\n" * 200

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(str(request.url))
        if request.url.host == "docs.google.com":
            return httpx.Response(307, headers={"location": "https://doc-0s-sheets.googleusercontent.com/export/x.csv"})
        if request.url.host.endswith("googleusercontent.com") and "export" in request.url.path:
            return httpx.Response(200, content=b"a,b\n1,2\n", headers={"content-disposition": 'attachment; filename="Marks"'})
        file_id = request.url.params.get("id")
        if file_id == "PRIVATEfile123":
            return httpx.Response(200, content=b"<html>Sign in</html>", headers={"content-type": "text/html"})
        if file_id == "EVILredirect1":
            return httpx.Response(302, headers={"location": "http://169.254.169.254/latest"})
        return httpx.Response(200, content=csv, headers={
            "content-type": "text/csv", "content-disposition": "attachment; filename*=UTF-8''sales%202024.csv"})
    monkeypatch.setattr(drive, "client", lambda: httpx.Client(transport=httpx.MockTransport(answer), follow_redirects=False))
    monkeypatch.setattr(workspace, "MAX_FILE", 1024)

    assert drive.parse("https://drive.google.com/open?id=ABCdef123456")["id"] == "ABCdef123456"
    assert drive.parse("https://docs.google.com/spreadsheets/d/SHEETid12345/edit#gid=77") == {
        "kind": "sheet", "id": "SHEETid12345", "gid": "77"}
    alice = login("s1")
    done = alice.post("/api/student/workspace/drive", json={"link": "https://drive.google.com/file/d/FILEid123456/view?usp=sharing"})
    assert done.status_code == 200, done.text
    assert done.json() == {"path": "data/sales 2024.csv", "size": len(csv), "dataset": True}
    assert asked[-1].startswith("https://drive.usercontent.google.com/download?id=FILEid123456")
    sheet = alice.post("/api/student/workspace/drive", json={
        "link": "https://docs.google.com/spreadsheets/d/SHEETid12345/edit#gid=77", "folder": "", "name": ""}).json()
    assert sheet["path"] == "Marks.csv" and "gid=77" in asked[-2]
    assert alice.get("/api/student/workspace/file", params={"path": "Marks.csv"}).json()["content"] == "a,b\n1,2\n"
    private = alice.post("/api/student/workspace/drive", json={"link": "https://drive.google.com/file/d/PRIVATEfile123/view"})
    assert private.status_code == 400 and "Anyone with the link" in private.json()["detail"]
    evil = alice.post("/api/student/workspace/drive", json={"link": "https://drive.google.com/file/d/EVILredirect1/view"})
    assert evil.status_code == 400 and "unexpected" in evil.json()["detail"]
    assert not any("169.254" in url for url in asked)
    for bad in ("https://example.com/file/d/ABCdef123456", "https://drive.google.com/drive/folders/ABCdef123456"):
        assert alice.post("/api/student/workspace/drive", json={"link": bad}).status_code == 400
    monkeypatch.setattr(workspace, "DATASET_MAX", 100)
    big = alice.post("/api/student/workspace/drive", json={"link": "https://drive.google.com/file/d/FILEid123456/view"})
    assert big.status_code == 413


def test_vscode_key_reaches_only_the_workspace(ws, admin):
    from fastapi.testclient import TestClient

    from app.main import app
    alice = login("s1")
    made = alice.post("/api/student/extension-tokens", json={"label": "Laptop"})
    assert made.status_code == 200, made.text
    key = made.json()["token"]
    assert key.startswith("klx_")
    code = TestClient(app, headers={"Authorization": f"Bearer {key}"})
    me = code.get("/api/ext/me").json()
    assert me["login_id"] == "s1" and me["team"] == "Team 01"
    assert code.get("/api/student/state").status_code == 403  # the rest of the account is out of reach
    assert code.post("/api/student/extension-tokens", json={"label": "x"}).status_code == 403
    saved = code.put("/api/student/workspace/file", json={"path": "src/app.py", "content": "print('vs')\n", "source": "vscode"})
    assert saved.status_code == 200, saved.text
    listing = code.get("/api/student/workspace/manifest").json()
    entry = next(f for f in listing["files"] if f["path"] == "src/app.py")
    assert entry["hash"] == saved.json()["hash"]
    assert code.get("/api/student/workspace/raw", params={"path": "src/app.py"}).content == b"print('vs')\n"
    assert code.get("/api/student/workspace/raw", params={"path": "../x"}).status_code == 400
    ran = code.post("/api/student/workspace/local-run", json={
        "command": "python src/app.py", "exit_code": 1, "seconds": 0.4, "output": "Traceback: NameError"})
    assert ran.json() == {"recorded": True}
    assert code.post("/api/student/workspace/local-run", json={"command": "ls -la", "exit_code": 0}).json() == {"recorded": False}
    tokens = alice.get("/api/student/extension-tokens").json()
    assert tokens[0]["label"] == "Laptop" and tokens[0]["last_used_at"]
    people = {p["login_id"]: p for p in admin.get(f"/api/admin/teams/{team_id()}/workspace").json()["people"]}
    assert people["s1"]["local_runs"] == 1 and people["s1"]["local_runs_ok"] == 0
    alice.delete(f"/api/student/extension-tokens/{tokens[0]['id']}")
    assert code.get("/api/ext/me").status_code == 401
    # each "Open in VS Code" makes a key; past five, the oldest is removed instead of refusing
    first = alice.post("/api/student/extension-tokens", json={"label": "Opened from the portal"}).json()["token"]
    for _ in range(5):
        assert alice.post("/api/student/extension-tokens", json={"label": "Opened from the portal"}).status_code == 200
    assert len(alice.get("/api/student/extension-tokens").json()) == 5
    assert TestClient(app, headers={"Authorization": f"Bearer {first}"}).get("/api/ext/me").status_code == 401


def edit(client, path, content):
    current = client.get("/api/student/workspace/file", params={"path": path}).json()["hash"]
    done = client.put("/api/student/workspace/file", json={"path": path, "content": content, "base_hash": current})
    assert done.status_code == 200, done.text


def _wait_for(client, ready, seconds=120):
    end = time.time() + seconds
    while time.time() < end:
        state = client.get("/api/student/workspace/live-review").json()
        if ready(state):
            return state
        time.sleep(0.3)
    raise AssertionError(f"the live review did not get there: {state}")


def test_live_review_follows_the_work(ws, admin, monkeypatch):
    from app import live_review
    monkeypatch.setattr(live_review, "CHECK_DELAY", 0.2)
    calls = []

    def fake_ask(self, task, material, schema, max_output_tokens=2048):
        calls.append(material)
        self.tokens_in, self.tokens_out = 900, 200
        return {"summary": "A start.", "strengths": ["Small functions"], "next_steps": ["Add tests"],
                "issues": [{"file": "app.py", "line": 1, "severity": "high", "problem": "os is unused", "fix": "Remove it"}]}
    monkeypatch.setattr("app.live_review.Gateway.ask", fake_ask)
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    alice = login("s1")
    alice.put("/api/student/workspace/file", json={"path": "app.py", "content": "import os\n\ndef add(a, b):\n    return a + b\n"})
    first = _wait_for(alice, lambda s: s["status"] == "idle" and s["checks"])
    assert first["checks"]["code_files"] == 1 and first["checks"]["quality"]["checked"] > 0
    assert any(f["rule"] == "F401" for f in first["checks"]["findings"])  # Ruff saw the unused import
    assert first["ai"] is None and not first["ai_enabled"]
    # with the key set, the first AI review runs by itself after the next change
    monkeypatch.setattr(config, "GEMINI_API_KEY", "test-key")
    alice.put("/api/student/workspace/file", json={"path": "test_app.py", "content": "from app import add\n\ndef test_add():\n    assert add(1, 2) == 3\n"})
    second = _wait_for(alice, lambda s: s["status"] == "idle" and s["ai"] and s["checks"]["test_files"] == 1)
    assert second["ai"]["summary"] == "A start." and second["ai"]["asked_by"] is None and second["ai_current"]
    assert second["ai"]["inr"] > 0 and second["ai_used_today"] == 1
    assert "test_app.py" in calls[0] and "F401" in calls[0]
    counted = next(i for i in second["checks"]["quality"]["items"] if i["name"] == "Automated test cases")
    assert counted["measured"] == 1  # the live checklist counts the test cases, as the full review does
    # nothing changed since: asking again is refused; the next automatic one waits for the interval
    again = alice.post("/api/student/workspace/live-review/ai")
    assert again.status_code == 409
    edit(alice, "app.py", "def add(a, b):\n    return a + b\n")
    third = _wait_for(alice, lambda s: s["status"] == "idle" and not any(f["rule"] == "F401" for f in s["checks"]["findings"]))
    assert len(calls) == 1 and not third["ai_current"] and len(third["history"]) == 3
    # a student may ask for one now; it looks at what changed since the last one
    from app.db import SessionLocal as S
    from app.models import LiveReview
    with S() as db:
        row = db.get(LiveReview, team_id())
        row.ai_at = row.ai_at.replace(year=row.ai_at.year - 1)
        db.commit()
    asked = alice.post("/api/student/workspace/live-review/ai")
    assert asked.status_code == 200, asked.text
    _wait_for(alice, lambda s: s["status"] == "idle" and s["ai_current"])
    assert len(calls) == 2 and "-import os" in calls[1]
    teacher = admin.get(f"/api/admin/teams/{team_id()}/live-review").json()
    assert teacher["ai"]["summary"] == "A start." and teacher["ai_used_today"] == 2
    # the admin limits the AI reviews
    done = admin.put("/api/admin/settings", json={"live_review": {"ai_every_minutes": 0, "ai_daily_per_team": 2}})
    assert done.status_code == 200, done.text
    edit(alice, "app.py", "def add(a, b):\n    return b + a\n")
    _wait_for(alice, lambda s: s["status"] == "idle" and not s["ai_current"])
    with S() as db:
        row = db.get(LiveReview, team_id())
        row.ai_at = row.ai_at.replace(year=row.ai_at.year - 1)
        db.commit()
    assert alice.post("/api/student/workspace/live-review/ai").status_code == 429


def test_first_open_offers_the_teams_github_project_and_says_where_it_runs(ws, admin, monkeypatch):
    from app import live_review
    alice = login("s1")
    window = make_window(admin)
    with SessionLocal() as db:
        db.add(Submission(team_id=team_id(), window_id=window, repo_full_name="alice/tracker", branch="main",
                          commit_sha="x" * 40, status="done",
                          locked_by=db.get(Team, team_id()).members[0].id))
        db.commit()
    options = alice.get("/api/student/workspace/start-options").json()
    assert options["empty"] and options["suggestions"][0] == {"repo": "alice/tracker", "branch": "main",
                                                              "why": "the project your team chose"}
    alice.put("/api/student/workspace/file", json={"path": "app.py", "content": "from flask import Flask\napp = Flask(__name__)\n"})
    alice.put("/api/student/workspace/file", json={"path": "requirements.txt", "content": "flask\n"})
    alice.put("/api/student/workspace/file", json={"path": "tests/test_app.py", "content": "def test_x():\n    assert True\n"})
    alice.put("/api/student/workspace/file", json={"path": "schema.sql", "content": "CREATE TABLE users (id INT);\n"})
    alice.put("/api/student/workspace/file", json={"path": "ui/App.tsx", "content": "export {}\n"})
    plan = alice.get("/api/student/workspace/where-it-runs").json()
    what = {r["what"]: r for r in plan["rows"]}
    assert what["Run a Python file"]["image"] == "pa-sandbox-python:1"
    assert "Python sandbox" in what["Run tests"]["where"]
    assert any("TypeScript" in n for n in plan["notes"]) and any("no internet" in n for n in plan["notes"])
    assert alice.get("/api/student/workspace/start-options").json()["empty"] is False
    # the first AI review is told it is the first look, and where the project runs
    seen = {}

    def fake_ask(self, task, material, schema, max_output_tokens=2048):
        seen["task"], seen["material"] = task, material
        return {"summary": "A Flask app.", "strengths": [], "issues": [], "next_steps": ["Run app.py in the Python sandbox"]}
    monkeypatch.setattr("app.live_review.Gateway.ask", fake_ask)
    monkeypatch.setattr(config, "GEMINI_API_KEY", "test-key")
    live_review.check(team_id())
    live_review.ai_review(team_id(), asked_by=None)
    assert "first look" in seen["task"] and "Python sandbox" in seen["material"]


def test_runs_wait_in_one_queue_that_other_servers_take_from(ws, monkeypatch):
    """A second machine takes a run over HTTP, sends news and the result, and the student sees it. A server that goes
    quiet loses its run to another one."""
    from datetime import timedelta

    from app import runqueue
    from app.main import app
    from app.models import RunJob
    from fastapi.testclient import TestClient

    monkeypatch.setattr(config, "RUN_SANDBOX_HERE", False)  # only the "other machines" below run anything
    monkeypatch.setenv("WORKER_KEY", "test-worker-key")
    alice = login("s1")
    alice.put("/api/student/workspace/file", json={"path": "app.py", "content": "print('hi')\n"})
    # no sandbox server has been seen yet, so the run is refused with a clear reason
    refused = alice.post("/api/student/workspace/run", json={"mode": "file", "path": "app.py"})
    assert refused.status_code == 400 and "No sandbox server" in refused.json()["detail"]

    lab = TestClient(app, headers={"X-Worker-Key": "test-worker-key"})
    assert TestClient(app).post("/api/worker/claim", json={"name": "lab-2"}).status_code == 401
    hello = {"name": "lab-2", "caps": ["python"], "slots": 4, "busy": 0, "cpus": 8}
    assert lab.post("/api/worker/claim", json=hello).json() == {"job": None}  # nothing to do yet

    assert alice.post("/api/student/workspace/run", json={"mode": "file", "path": "app.py"}).status_code == 200
    waiting = alice.get("/api/student/workspace/run").json()
    assert waiting["status"] == "waiting"
    # a second run for the same team is refused while the first one waits
    assert alice.post("/api/student/workspace/run", json={"mode": "file", "path": "app.py"}).status_code == 400
    # a server without the Python sandbox does not take it
    assert lab.post("/api/worker/claim", json={**hello, "name": "java-box", "caps": ["java"]}).json()["job"] is None

    job = lab.post("/api/worker/claim", json=hello).json()["job"]
    assert job["mode"] == "file" and job["path"] == "app.py"
    files = lab.get(f"/api/worker/jobs/{job['id']}/files", params={"name": "lab-2"})
    assert files.status_code == 200
    with tarfile.open(fileobj=io.BytesIO(files.content)) as tar:
        assert "code/app.py" in tar.getnames()
    # only the server that holds the run may download it or finish it
    assert lab.get(f"/api/worker/jobs/{job['id']}/files", params={"name": "other"}).status_code == 409
    assert lab.post(f"/api/worker/jobs/{job['id']}/news", json={"name": "lab-2", "note": "Running app.py."}).json()["yours"]
    assert alice.get("/api/student/workspace/run").json()["note"] == "Running app.py."

    shop_db = b"SQLite format 3\x00" + bytes(100)
    done = lab.post(f"/api/worker/jobs/{job['id']}/finish", json={
        "name": "lab-2", "ok": True, "seconds": 2.5,
        "changes": {"note": "Finished without errors.", "output": "hi\n", "exit_code": 0},
        "saved": [{"path": "shop.db", "data": base64.b64encode(shop_db).decode()},
                  {"path": "../escape.db", "data": base64.b64encode(b"x").decode()}]})
    assert done.json() == {"recorded": True}
    state = alice.get("/api/student/workspace/run").json()
    assert state["status"] == "done" and state["ok"] and state["output"] == "hi\n" and state["server"] == "lab-2"
    root = workspace.folder(team_id())
    assert (root / "shop.db").read_bytes() == shop_db and not (root.parent / "escape.db").exists()

    # the team's next run waits a little for lab-2 (its kept database is there) before another server may take it
    alice.post("/api/student/workspace/run", json={"mode": "file", "path": "app.py"})
    assert lab.post("/api/worker/claim", json={**hello, "name": "lab-3"}).json()["job"] is None
    job = lab.post("/api/worker/claim", json=hello).json()["job"]
    assert job is not None
    # lab-2 goes quiet: after RUN_STALE_SECONDS the run goes back in the queue and lab-3 takes it
    with SessionLocal() as db:
        db.get(RunJob, job["id"]).heartbeat_at -= timedelta(seconds=config.RUN_STALE_SECONDS + 5)
        db.commit()
    taken = lab.post("/api/worker/claim", json={**hello, "name": "lab-3"}).json()["job"]
    assert taken["id"] == job["id"]
    late = lab.post(f"/api/worker/jobs/{job['id']}/finish", json={"name": "lab-2", "ok": True, "seconds": 1, "changes": {}})
    assert late.status_code == 409  # lab-2's late result is ignored

    admin_view = login("admin", "test-admin-pass").get("/api/admin/run-servers").json()
    names = {s["name"]: s for s in admin_view["servers"]}
    assert names["lab-2"]["done"] == 1 and names["lab-3"]["online"] and admin_view["running"] == 1
    with SessionLocal() as db:
        assert runqueue.overview(db)["last_hour"]["runs"] == 1


def test_many_servers_asking_at_once_never_share_a_run(ws):
    """Twelve servers ask for runs at the same moment, again and again, while some runs wait to be taken back from a
    server that went quiet: every run goes to exactly one server, once. With TEST_DATABASE_URL set to PostgreSQL this
    is the real claim race between machines."""
    import threading
    from datetime import timedelta

    from app import runqueue
    from app.db import now
    from app.models import RunJob, User

    with SessionLocal() as db:
        user = db.query(User).filter(User.login_id == "s1").one()
        quiet = now() - timedelta(seconds=config.RUN_STALE_SECONDS + 5)
        db.add_all([RunJob(team_id=user.team_id, user_id=user.id, mode="file", path="app.py", needs="python")
                    for _ in range(80)])
        db.add_all([RunJob(team_id=user.team_id, user_id=user.id, mode="file", path="app.py", needs="python",
                           status="running", worker="gone", heartbeat_at=quiet, attempts=1) for _ in range(20)])
        db.commit()
    taken, start = [], threading.Barrier(12)

    def server(name):
        start.wait()
        with SessionLocal() as db:
            while True:
                job = runqueue.claim(db, name, {"python"})
                if job:
                    taken.append((job.id, name))
                elif not db.query(RunJob).filter(RunJob.status != "running").count() and \
                        not db.query(RunJob).filter(RunJob.worker == "gone").count():
                    return

    threads = [threading.Thread(target=server, args=(f"lab-{n}",)) for n in range(12)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(60)
    ids = [job_id for job_id, _ in taken]
    assert len(ids) == 100 == len(set(ids)), "a run was given to two servers"
    with SessionLocal() as db:
        jobs = {j.id: j for j in db.query(RunJob).all()}
    assert all(jobs[job_id].worker == name and jobs[job_id].status == "running" for job_id, name in taken)
    assert sorted(j.attempts for j in jobs.values()) == [1] * 80 + [2] * 20


def test_live_checks_go_through_the_queue_to_any_server(ws, monkeypatch):
    """After a save, the live check waits in the shared queue. Another server runs the tools on its own copy and
    sends the findings back; the team's live review shows them. Students' runs are taken before checks."""
    from app import live_review
    from app.main import app
    from app.models import RunJob
    from fastapi.testclient import TestClient

    monkeypatch.setattr(config, "RUN_SANDBOX_HERE", False)
    monkeypatch.setenv("WORKER_KEY", "test-worker-key")
    lab = TestClient(app, headers={"X-Worker-Key": "test-worker-key"})
    hello = {"name": "lab-2", "caps": ["python", "check"], "slots": 4, "busy": 0}
    lab.post("/api/worker/claim", json=hello)  # lab-2 is now known to be online
    alice = login("s1")
    alice.put("/api/student/workspace/file", json={"path": "app.py", "content": "import os\nos.system(input())\n"})
    team = team_id()
    live_review._check_soon(team)  # what the timer does once the team has gone quiet
    live_review._check_soon(team)  # a second save before the check starts adds no second check
    with SessionLocal() as db:
        assert db.query(RunJob).filter(RunJob.mode == "check", RunJob.status == "queued").count() == 1
    assert alice.get("/api/student/workspace/live-review").json()["status"] == "checking"
    # a student's run, asked for later, is taken first
    alice.post("/api/student/workspace/run", json={"mode": "file", "path": "app.py"})
    first = lab.post("/api/worker/claim", json=hello).json()["job"]
    assert first["mode"] == "file"
    job = lab.post("/api/worker/claim", json=hello).json()["job"]
    assert job["mode"] == "check"
    # the run's own state is not replaced by the check
    assert alice.get("/api/student/workspace/run").json()["mode"] == "file"

    # lab-2 downloads the files and runs the same tools the portal would
    files = lab.get(f"/api/worker/jobs/{job['id']}/files", params={"name": "lab-2"})
    folder = config.WORK_DIR / "lab-copy"
    shutil.rmtree(folder, ignore_errors=True)
    with tarfile.open(fileobj=io.BytesIO(files.content)) as tar:
        tar.extractall(folder, filter="data")
    ok, changes, _ = workspace_run.execute(job, folder / "code", None, folder / "shots", lambda _: None)
    shutil.rmtree(folder, ignore_errors=True)
    assert ok and changes["checks"]["code_files"] == 1
    sent = lab.post(f"/api/worker/jobs/{job['id']}/finish",
                    json={"name": "lab-2", "ok": True, "seconds": 1.2, "changes": changes})
    assert sent.json() == {"recorded": True}
    review = alice.get("/api/student/workspace/live-review").json()
    assert review["status"] == "idle" and review["checks"]["code_files"] == 1
    assert review["version"] == workspace.head(team)
    # a server that sends nothing useful does not wipe the last good result
    live_review._check_soon(team)
    bad = lab.post("/api/worker/claim", json=hello).json()["job"]
    lab.post(f"/api/worker/jobs/{bad['id']}/finish", json={"name": "lab-2", "ok": True, "seconds": 1, "changes": {}})
    review = alice.get("/api/student/workspace/live-review").json()
    assert review["checks"]["code_files"] == 1 and "could not run" in review["checks"]["error"]
    assert login("admin", "test-admin-pass").get("/api/admin/run-servers").json()["last_hour"]["checks"] == 2


def test_undoing_a_save_soon_after_removes_that_version(ws):
    alice = login("s1")
    first = alice.put("/api/student/workspace/file", json={"path": "a.py", "content": "x = 1\n"}).json()
    other = alice.put("/api/student/workspace/file", json={"path": "b.py", "content": "y = 2\n"}).json()
    edited = alice.put("/api/student/workspace/file", json={"path": "a.py", "content": "x = 2\n", "base_hash": first["hash"]}).json()
    undone = alice.put("/api/student/workspace/file", json={"path": "a.py", "content": "x = 1\n", "base_hash": edited["hash"]})
    assert undone.status_code == 200, undone.text
    messages = [h["message"] for h in alice.get("/api/student/workspace/history").json()]
    assert messages[:2] == ["Add b.py", "Add a.py"] and other["hash"]
    assert alice.get("/api/student/workspace/file", params={"path": "a.py"}).json()["content"] == "x = 1\n"


def test_review_points_tick_themselves_when_the_check_stops_finding_them(ws):
    """After the review, each point the tools can see is re-checked against the team's latest workspace check."""
    from app import live_review
    finding = {"tool": "Bandit", "rule": "B104", "file": "web/app.py", "line": 12, "severity": "medium", "message": "x"}
    report = {"review": {"findings": [finding]}, "improvements": [
        {"area": "Security", "priority": "medium", "title": "Review 1 medium-severity security warnings", "why": "",
         "how": "", "where": ["web/app.py:12"]},
        {"area": "Testing", "priority": "high", "title": "Add automated tests", "why": "", "how": "", "where": []},
        {"area": "Testing", "priority": "low", "title": "Run the tests automatically on every push", "why": "", "how": "",
         "where": []}]}
    sub = SimpleNamespace(id=7, team_id=team_id(), report=report)
    head = workspace.head(team_id())
    moved = dict(finding, line=20)  # the code above it changed: still the same problem
    live_review.store(team_id(), {"version": head, "counts": {"high": 0, "medium": 1, "low": 0}, "findings": [moved],
                                  "test_files": 0})
    with SessionLocal() as db:
        points = live_review.review_points(db, sub)["points"]
    assert [(p["check"], p["status"]) for p in points] == [("auto", "open"), ("auto", "open"), ("manual", "open")]
    live_review.store(team_id(), {"version": head, "counts": {"high": 0, "medium": 0, "low": 0}, "findings": [],
                                  "test_files": 1})
    with SessionLocal() as db:
        result = live_review.review_points(db, sub)
    assert [p["status"] for p in result["points"]] == ["fixed", "fixed", "open"] and result["closed"] == 2
