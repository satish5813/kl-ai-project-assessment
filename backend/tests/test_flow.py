from datetime import timedelta

import httpx

from app import config
from app.ai.gateway import Gateway
from app.db import SessionLocal, iso, now
from app.models import Interview, StageRun, Submission
from app.pipeline import runner, scoring
from app.pipeline.files import SourceFile

from .conftest import login


def make_window(admin, opens_in_minutes=-5, closes_in_minutes=60):
    body = {"title": "Final milestone", "opens_at": iso(now() + timedelta(minutes=opens_in_minutes)),
            "closes_at": iso(now() + timedelta(minutes=closes_in_minutes)), "interview_minutes": 20}
    response = admin.post("/api/admin/windows", json=body)
    assert response.status_code == 200, response.text
    return response.json()["id"]


def lock(roll, github_login, repo):
    student = login(roll)
    assert student.post("/api/student/github/connect", json={"username": github_login}).status_code == 200
    response = student.post("/api/student/lock", json={"repo": repo, "branch": "main"})
    return student, response


def run_queue():
    with SessionLocal() as db:
        ids = [s.id for s in db.query(Submission).filter(Submission.status == "queued").order_by(Submission.id)]
    for submission_id in ids:
        runner.process(submission_id)


def test_only_admin_opens_the_window(world, admin):
    student = login("s1")
    assert student.post("/api/admin/windows", json={}).status_code == 403
    assert student.get("/api/student/state").json()["phase"] == "none"

    make_window(admin, opens_in_minutes=30)
    assert student.get("/api/student/state").json()["phase"] == "not_open"
    student.post("/api/student/github/connect", json={"username": "alice"})
    assert student.get("/api/student/repos").status_code == 403
    assert student.post("/api/student/lock", json={"repo": "alice/tracker", "branch": "main"}).status_code == 403


def test_lock_is_once_per_team_and_owned_by_team(world, admin):
    make_window(admin)
    student, response = lock("s1", "alice", "alice/tracker")
    assert response.status_code == 200
    assert response.json()["commit"] == world["shas"]["alice/tracker"]
    assert student.post("/api/student/lock", json={"repo": "alice/tracker", "branch": "main"}).status_code == 409
    teammate = login("s2")
    assert teammate.get("/api/student/state").json()["phase"] == "locked"
    assert teammate.post("/api/student/github/connect", json={"username": "bob"}).status_code == 200
    assert teammate.post("/api/student/github/connect", json={"username": "bobby"}).status_code == 409
    assert teammate.post("/api/student/github/connect", json={"username": "alice"}).status_code == 409

    outsider, response = lock("s3", "carol", "alice/tracker")
    assert response.status_code == 403  # not a repository of their own team


def test_student_can_paste_a_repository_link(world, admin):
    make_window(admin)
    student = login("s1")
    done = student.post("/api/student/github/connect", json={"username": "https://github.com/alice/tracker.git"})
    assert done.status_code == 200 and done.json() == {"login": "alice", "repo": "alice/tracker"}
    assert student.post("/api/student/lock", json={"repo": "alice/tracker", "branch": "main"}).status_code == 200


def test_only_the_team_leader_locks_and_admin_can_delete(world, admin):
    from app.models import Team, User
    with SessionLocal() as db:
        team = db.query(Team).filter(Team.name == "Team 01").one()
        team.leader_id = db.query(User).filter(User.login_id == "s2").one().id
        db.commit()
    window_id = make_window(admin)
    member, response = lock("s1", "alice", "alice/tracker")
    assert response.status_code == 403 and "team leader" in response.json()["detail"]
    assert member.get("/api/student/state").json()["team"]["is_leader"] is False
    leader = login("s2")
    assert leader.post("/api/student/lock", json={"repo": "alice/tracker", "branch": "main"}).status_code == 200
    admin.post(f"/api/admin/windows/{window_id}/start-processing")
    run_queue()
    row = admin.get(f"/api/admin/submissions?window_id={window_id}").json()["rows"][0]
    detail = admin.get(f"/api/admin/submissions/{row['id']}").json()
    assert len(detail["report"]["calc"]) == 7 and all(abs(c["marks"] - c["max"] * c["final_level"] / 4) <= 0.05 for c in detail["report"]["calc"])
    assert any(i["title"].startswith("No commits found") or i["area"] for i in detail["report"]["improvements"])
    stats = admin.get(f"/api/admin/analytics?window_id={window_id}").json()
    assert stats["reviewed"] == 1 and stats["by_section"][0]["label"] == "CSE A" and sum(stats["grades"].values()) == 1
    assert admin.post(f"/api/admin/submissions/{row['id']}/delete", json={"reason": ""}).status_code == 400
    assert admin.post(f"/api/admin/submissions/{row['id']}/delete", json={"reason": "Team asked to change project"}).status_code == 200
    assert admin.get(f"/api/admin/submissions?window_id={window_id}").json()["rows"] == []
    assert leader.get("/api/student/state").json()["phase"] == "select"


def test_closed_window_rejects_lock(world, admin):
    make_window(admin, opens_in_minutes=-60, closes_in_minutes=-1)
    _, response = lock("s1", "alice", "alice/tracker")
    assert response.status_code == 403
    assert login("s1").get("/api/student/state").json()["phase"] == "missed"


def test_full_review_interview_and_release(world, admin):
    window_id = make_window(admin)
    alice, response = lock("s1", "alice", "alice/tracker")
    assert response.status_code == 200
    login("s2").post("/api/student/github/connect", json={"username": "bob"})

    # Nothing is processed until the admin starts it.
    run_queue()
    assert alice.get("/api/student/state").json()["submission"]["status"] == "locked"
    assert admin.post(f"/api/admin/windows/{window_id}/start-processing").json() == {"queued": 1}
    run_queue()

    row = admin.get(f"/api/admin/submissions?window_id={window_id}").json()["rows"][0]
    assert row["status"] == "reviewed", row
    detail = admin.get(f"/api/admin/submissions/{row['id']}").json()
    assert [s["status"] for s in detail["stages"] if s["key"] not in
            ("agent_business_analyst", "agent_code_quality", "agent_architecture", "agent_testing", "sonar", "run")] == ["done"] * 11
    assert sum(c["max"] for c in detail["rubric"]) == 100
    assert abs(sum(c["suggested"] for c in detail["rubric"]) - detail["suggested_total"]) < 0.01
    assert detail["suggested_grade"] in "ABCD"
    assert detail["project_type"] == "Software engineering"
    assert detail["ai_content_pct"] is not None
    contributors = {c["name"]: c for c in detail["report"]["repo"]["contributors"]}
    assert set(contributors) == {"Alice Rao", "Bob Kumar"}
    assert detail["report"]["tests"]["test_functions"] == 3
    box = detail["report"]["tests"].get("sandbox")
    if box:  # only when Docker and the sandbox image are available
        assert box["executed"] and (box["passed"], box["failed"]) == (3, 0), box
    structure = detail["report"]["structure"]
    assert structure["languages"][0]["name"] == "Python" and structure["total_files"] == 5
    assert {n["name"] for n in structure["tree"]} == {"tests", "README.md", "calc.py", "store.py", "report.py"}
    monthly = detail["report"]["repo"]["monthly"]
    assert sum(m["commits"] for m in monthly) == 3 and set(monthly[0]["by_member"]) == {"Alice Rao", "Bob Kumar"}

    # Students see steps but no results before approval.
    progress = alice.get("/api/student/progress").json()
    hidden = [s for s in progress["stages"] if s["name"] in ("Rubric scored out of 100", "Plagiarism check")]
    assert hidden and all(s["proof"] is None for s in hidden)
    assert alice.get("/api/student/report").status_code == 403

    # Interview opens only when the admin opens it.
    assert alice.post("/api/student/interview/start").status_code == 403
    admin.post(f"/api/admin/windows/{window_id}/interviews", json={"open": True})
    paper = alice.post("/api/student/interview/start").json()
    assert paper["status"] == "in_progress"
    mcqs = [q for q in paper["questions"] if q["type"] == "mcq"]
    written = [q for q in paper["questions"] if q["type"] == "written"]
    assert len(mcqs) >= 6 and len(written) >= 3
    assert all(set(q) == {"id", "type", "text", "options"} for q in mcqs)
    assert all(set(q) == {"id", "type", "text"} for q in written)

    with SessionLocal() as db:
        stored = db.query(Interview).filter(Interview.status == "in_progress").one()
        key = {q["id"]: q["answer"] for q in stored.questions if q["type"] == "mcq"}
    answers = dict(key)
    answers.update({q["id"]: "I do not know." for q in written})
    assert alice.post("/api/student/interview/submit", json={"answers": answers}).json() == {"status": "scored"}
    assert alice.post("/api/student/interview/submit", json={"answers": answers}).status_code == 409
    scored = admin.get(f"/api/admin/submissions/{row['id']}").json()["interviews"]
    mine = next(i for i in scored if i["login_id"] == "s1")
    assert mine["mcq"] == 50 and mine["total"] <= 100 and mine["verdict"]

    # Changing marks needs a reason; approval releases the report.
    first = detail["rubric"][0]
    changed = {first["key"]: max(first["suggested"] - 1, 0) if first["suggested"] else 1}
    assert admin.post(f"/api/admin/submissions/{row['id']}/approve", json={"marks": changed}).status_code == 400
    assert admin.post(f"/api/admin/submissions/{row['id']}/approve",
                      json={"marks": {first["key"]: 99}, "reason": "x"}).status_code == 400
    assert alice.get("/api/student/review-points").status_code == 404  # they come with the result
    approved = admin.post(f"/api/admin/submissions/{row['id']}/approve", json={}).json()
    points = alice.get("/api/student/review-points").json()
    assert points["total"] == len(points["points"]) > 0 and points["closed"] == 0
    assert admin.get(f"/api/admin/submissions/{row['id']}/review-points").json()["total"] == points["total"]
    manual = next(p for p in points["points"] if p["check"] == "manual")
    ticked = alice.post(f"/api/student/review-points/{manual['key']}", json={"done": True}).json()
    assert next(p for p in ticked["points"] if p["key"] == manual["key"])["status"] == "done" and ticked["closed"] == 1
    assert alice.post("/api/student/review-points/999-0", json={"done": True}).status_code == 404
    assert approved["total"] == detail["suggested_total"]
    report = alice.get("/api/student/report").json()
    assert report["grade"] == approved["grade"] and report["interview"]["total"] == mine["total"]
    assert all("team" not in m for m in report["report"]["plagiarism"]["matches"])


def test_copied_project_is_flagged(world, admin):
    window_id = make_window(admin)
    assert lock("s1", "alice", "alice/tracker")[1].status_code == 200
    assert lock("s3", "carol", "carol/tracker-copy")[1].status_code == 200
    admin.post(f"/api/admin/windows/{window_id}/start-processing")
    run_queue()
    rows = {r["team"]: r for r in admin.get(f"/api/admin/submissions?window_id={window_id}").json()["rows"]}
    assert rows["Team 01"]["plagiarism_pct"] is None  # nothing to compare with when it ran
    assert rows["Team 02"]["plagiarism_pct"] >= 90
    detail = admin.get(f"/api/admin/submissions/{rows['Team 02']['id']}").json()
    plagiarism = detail["report"]["plagiarism"]
    if plagiarism["jplag"]:  # only when Java and the JPlag jar are installed
        assert plagiarism["jplag"]["ran"] and plagiarism["jplag"]["pct"] >= 90
    print("TOOLS", detail["report"]["review"]["tools"])
    originality = next(c for c in detail["rubric"] if c["key"] == "originality")
    assert originality["suggested"] == 0
    # The full recheck gives the first-reviewed project the same result as the second.
    before = rows["Team 01"]["suggested_total"]
    assert admin.post(f"/api/admin/windows/{window_id}/recheck-plagiarism").json()["changed"] >= 1
    first = admin.get(f"/api/admin/submissions/{rows['Team 01']['id']}").json()
    assert first["plagiarism_pct"] >= 90 and first["suggested_total"] == before - 10
    assert next(c for c in first["rubric"] if c["key"] == "originality")["suggested"] == 0
    assert first["report"]["plagiarism"]["matches"][0]["team"] == "Team 02"


class FakeCtx:
    def __init__(self, root, sources, findings):
        self.root, self.sources = root, sources
        self.facts = {"agents": {"a": {"levels": {}, "findings": findings}}}


def test_lead_reviewer_drops_bad_citations(tmp_path):
    text = "def pay(amount):\n    return amount * 2\n"
    ctx = FakeCtx(tmp_path, [SourceFile("pay.py", "python", text, text.splitlines())], [
        {"criterion": "design", "kind": "weakness", "file": "pay.py", "line_start": 2, "line_end": 2,
         "quote": "return amount * 2", "note": "real"},
        {"criterion": "design", "kind": "weakness", "file": "ghost.py", "line_start": 1, "line_end": 1,
         "quote": "return amount * 2", "note": "no such file"},
        {"criterion": "design", "kind": "weakness", "file": "pay.py", "line_start": 90, "line_end": 91,
         "quote": "return amount * 2", "note": "bad lines"},
        {"criterion": "design", "kind": "strength", "file": "pay.py", "line_start": 1, "line_end": 2,
         "quote": "validates the amount carefully", "note": "invented quote"},
    ])
    kept, dropped = scoring.validate_findings(ctx)
    assert [f["note"] for f in kept] == ["real"]
    assert sorted(f["dropped_because"] for f in dropped) == [
        "file does not exist", "line numbers out of range", "quote not found at those lines"]


def test_gateway_redacts_names_and_counts_tokens(monkeypatch):
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = request.content.decode()
        seen["key"] = request.headers.get("x-goog-api-key")
        return httpx.Response(200, json={
            "candidates": [{"content": {"parts": [{"text": '{"ok": true}'}]}}],
            "usageMetadata": {"promptTokenCount": 120, "candidatesTokenCount": 8},
        })

    monkeypatch.setattr(config, "GEMINI_API_KEY", "test-key")
    gateway = Gateway(names=["Alice Rao", "s1"], transport=httpx.MockTransport(handler))
    reply = gateway.ask("Task", "Written by Alice Rao <alice.rao@example.com>", {"type": "OBJECT"})
    assert reply == {"ok": True}
    assert "Alice Rao" not in seen["body"] and "alice.rao@example.com" not in seen["body"]
    assert seen["key"] == "test-key" and '"temperature":0' in seen["body"].replace(" ", "")
    assert (gateway.tokens_in, gateway.tokens_out) == (120, 8)


def test_pair_counts_match_a_plain_comparison():
    import random

    import numpy as np

    from app.pipeline.plagiarism import pair_counts
    rng = random.Random(7)
    common = set(rng.sample(range(1, 10**9), 300))
    sets = [set(rng.sample(range(1, 10**9), 400)) | (common if i < 3 else set()) for i in range(4)]
    base, first, second, shared = pair_counts([np.array(sorted(s), dtype=np.uint32) for s in sets])
    got = {(int(a), int(b)): int(c) for a, b, c in zip(first, second, shared, strict=True)}
    want = {(i, j): len(sets[i] & sets[j]) for i in range(4) for j in range(i + 1, 4) if sets[i] & sets[j]}
    assert got == want and [int(x) for x in base] == [len(s) for s in sets]


def test_two_workers_never_take_the_same_project(world, admin):
    import threading

    from app.pipeline.runner import claim_next
    window_id = make_window(admin)
    lock("s1", "alice", "alice/tracker")
    lock("s3", "carol", "carol/tracker-copy")
    admin.post(f"/api/admin/windows/{window_id}/start-processing")
    taken, gate = [], threading.Barrier(6)

    def grab():
        gate.wait()
        with SessionLocal() as db:
            taken.append(claim_next(db))
    threads = [threading.Thread(target=grab) for _ in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    got = [t for t in taken if t is not None]
    assert len(got) == 2 and len(set(got)) == 2


def test_large_batch_compares_everything_at_the_end(world, admin, monkeypatch):
    from app import config
    from app.pipeline import plagiarism
    monkeypatch.setattr(config, "PLAGIARISM_INLINE_LIMIT", 0)  # behave as a large batch
    window_id = make_window(admin)
    lock("s1", "alice", "alice/tracker")
    lock("s3", "carol", "carol/tracker-copy")
    admin.post(f"/api/admin/windows/{window_id}/start-processing")
    run_queue()
    rows = admin.get(f"/api/admin/submissions?window_id={window_id}").json()["rows"]
    assert all(r["plagiarism_pct"] is None for r in rows), [(r["team"], r["plagiarism_pct"], r["status"]) for r in rows]
    with SessionLocal() as db:
        result = plagiarism.recheck(db, window_id)
        db.commit()
    assert result["changed"] == 2
    for row in admin.get(f"/api/admin/submissions?window_id={window_id}").json()["rows"]:
        detail = admin.get(f"/api/admin/submissions/{row['id']}").json()
        assert detail["plagiarism_pct"] >= 90
        assert next(c for c in detail["rubric"] if c["key"] == "originality")["suggested"] == 0
        if result["jplag_batch"] and detail["report"]["plagiarism"]["jplag"].get("ran"):
            assert detail["report"]["plagiarism"]["jplag"]["pct"] >= 90


def test_two_reviews_run_side_by_side(world, admin, monkeypatch):
    import threading
    import time

    from app import config
    from app.pipeline.runner import start_workers
    monkeypatch.setattr(config, "WORKERS", 2)
    window_id = make_window(admin)
    lock("s1", "alice", "alice/tracker")
    lock("s3", "carol", "carol/tracker-copy")
    admin.post(f"/api/admin/windows/{window_id}/start-processing")
    stop = threading.Event()
    threads = start_workers(stop)
    try:
        for _ in range(240):
            rows = admin.get(f"/api/admin/submissions?window_id={window_id}").json()["rows"]
            if all(r["status"] == "reviewed" and r["plagiarism_pct"] is not None for r in rows):
                break
            time.sleep(1)
    finally:
        stop.set()
        [t.join(timeout=10) for t in threads]
    assert [r["status"] for r in rows] == ["reviewed", "reviewed"]
    with SessionLocal() as db:
        runs = db.query(StageRun).filter(StageRun.key == "review").all()
    first, second = sorted(runs, key=lambda r: r.started_at)
    assert second.started_at < first.finished_at  # they overlapped, not one after the other
    # the automatic end-of-batch comparison flagged the copy on both sides
    assert all(r["plagiarism_pct"] >= 90 for r in rows), rows


def test_projects_page_searches_filters_and_pages(world, admin):
    window_id = make_window(admin)
    lock("s1", "alice", "alice/tracker")
    lock("s3", "carol", "carol/tracker-copy")
    url = f"/api/admin/projects?window_id={window_id}"
    everything = admin.get(url).json()
    assert everything["total"] == 2 and everything["branches"] == [{"name": "CSE", "count": 2}]
    by_roll = admin.get(url + "&q=s2").json()  # s2 is Bob, a member (not the leader) of Team 01
    assert [r["team"] for r in by_roll["rows"]] == ["Team 01"]
    assert [m["roll"] for m in by_roll["rows"][0]["members"] if m["match"]] == ["s2"]
    assert [r["team"] for r in admin.get(url + "&q=carol devi").json()["rows"]] == ["Team 02"]
    assert admin.get(url + "&branch=ECE").json()["total"] == 0
    paged = admin.get(url + "&size=6&page=9&sort=team").json()
    assert paged["page"] == 1 and [r["team"] for r in paged["rows"]] == ["Team 01", "Team 02"]
    assert login("s1").get(url).status_code == 403


def test_student_card_hides_marks_until_approval(world, admin):
    window_id = make_window(admin)
    lock("s1", "alice", "alice/tracker")
    admin.post(f"/api/admin/windows/{window_id}/start-processing")
    run_queue()
    student = login("s2")
    card = student.get("/api/student/state").json()["submission"]["card"]
    assert card["status"] == "reviewed" and card["final_total"] is None and card["plagiarism_pct"] is None
    assert card["ai_content_pct"] is None and "suggested_total" not in card and "cost" not in card
    assert [m["roll"] for m in card["members"]] == ["s1", "s2"] and card["stack"][0]["name"] == "Python"
    sub_id = admin.get(f"/api/admin/submissions?window_id={window_id}").json()["rows"][0]["id"]
    detail = admin.get(f"/api/admin/submissions/{sub_id}").json()
    assert admin.post(f"/api/admin/submissions/{sub_id}/approve",
                      json={"scores": {c["key"]: c["suggested"] for c in detail["rubric"]}}).status_code == 200
    card = student.get("/api/student/state").json()["submission"]["card"]
    assert card["final_total"] is not None and card["final_grade"] and card["ai_content_pct"] is not None


def test_teams_page_searches_filters_and_pages(world, admin):
    make_window(admin)
    lock("s1", "alice", "alice/tracker")
    everything = admin.get("/api/admin/teams").json()
    assert everything["total"] == everything["teams"] == 2 and everything["branches"] == [{"name": "CSE", "count": 2}]
    first = everything["rows"][0]
    assert first["name"] == "Team 01" and first["project"]["status"] == "locked" and first["project"]["repo"] == "alice/tracker"
    assert [m["login_id"] for m in first["members"]] == ["s1", "s2"] and first["leader_id"] is None
    assert everything["rows"][1]["project"] is None
    by_roll = admin.get("/api/admin/teams?q=s2").json()
    assert [t["name"] for t in by_roll["rows"]] == ["Team 01"]
    assert [m["login_id"] for m in by_roll["rows"][0]["members"] if m["match"]] == ["s2"]
    assert admin.get("/api/admin/teams?branch=ECE").json()["total"] == 0
    assert admin.get("/api/admin/teams?size=6&page=9").json()["page"] == 1
    assert login("s1").get("/api/admin/teams").status_code == 403


def test_admin_starts_the_review_of_one_project(world, admin):
    window_id = make_window(admin)
    lock("s1", "alice", "alice/tracker")
    lock("s3", "carol", "carol/tracker-copy")
    rows = admin.get(f"/api/admin/submissions?window_id={window_id}").json()["rows"]
    first = next(r["id"] for r in rows if r["team"] == "Team 01")
    assert admin.post(f"/api/admin/submissions/{first}/start").status_code == 200
    assert admin.post(f"/api/admin/submissions/{first}/start").status_code == 409
    run_queue()
    status = {r["team"]: r["status"] for r in admin.get(f"/api/admin/submissions?window_id={window_id}").json()["rows"]}
    assert status == {"Team 01": "reviewed", "Team 02": "locked"}
    assert login("s1").post(f"/api/admin/submissions/{first}/start").status_code == 403
