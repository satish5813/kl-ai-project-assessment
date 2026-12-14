"""Load test: many students signing in and watching their page at the same time.

    python tools/loadtest.py seed 5000          # make 5,000 test students in the database of DATABASE_URL
    python tools/loadtest.py run http://127.0.0.1:8011 5000 300

"run" signs in every student (300 at the same moment) and has each one load their page three times.
Use a separate test database: "seed" adds students named LT00001, LT00002, ...
"""
import asyncio
import statistics
import sys
import time

PASSWORD = "loadtest-only-pass"


def seed(count: int) -> None:
    sys.path.insert(0, ".")
    from datetime import timedelta

    from app.db import SessionLocal, init_db, now
    from app.models import Team, User, Window
    from app.security import hash_password

    init_db()
    hashed = hash_password(PASSWORD)  # one hash for all test students, so seeding takes seconds
    with SessionLocal() as db:
        if db.query(User).filter(User.login_id == "LT00001").first():
            print("already seeded")
            return
        db.add(Window(title="Load test", opens_at=now() - timedelta(days=1), closes_at=now() + timedelta(days=7)))
        for start in range(0, count, 4):
            number = start // 4 + 1
            team = Team(name=f"LT Team {number:04d}", section=f"S{number % 20 + 1}", branch=("CSE", "ECE", "IT")[number % 3],
                        batch="2023", project_title=f"Project {number}")
            db.add(team)
            db.flush()
            people = [User(role="student", login_id=f"LT{start + k + 1:05d}", name=f"Student {start + k + 1}",
                           team_id=team.id, password_hash=hashed) for k in range(min(4, count - start))]
            db.add_all(people)
            db.flush()
            team.leader_id = people[0].id
        db.commit()
    print(f"seeded {count} students")


def projects() -> None:
    """Give every seeded team a locked project with made-up results, to try the Projects page at full size."""
    import random

    sys.path.insert(0, ".")
    from datetime import timedelta

    from app.db import SessionLocal, now
    from app.models import Submission, Team, Window

    rng = random.Random(5)
    with SessionLocal() as db:
        window = db.query(Window).first()
        for team in db.query(Team).all():
            status = rng.choices(["approved", "reviewed", "processing", "queued", "locked", "failed"], [30, 45, 3, 8, 12, 2])[0]
            scored = status in ("approved", "reviewed")
            total = round(min(98, max(20, rng.gauss(64, 14))), 1) if scored else None
            grade = None if total is None else "A" if total >= 80 else "B" if total >= 65 else "C" if total >= 50 else "D"
            db.add(Submission(
                window_id=window.id, team_id=team.id, repo_full_name=f"student{team.id}/project-{team.id}", branch="main",
                commit_sha=f"{rng.getrandbits(160):040x}", locked_by=team.leader_id, status=status,
                locked_at=now() - timedelta(minutes=rng.randint(1, 5000)),
                project_type="Software engineering" if scored else None,
                suggested_total=total, suggested_grade=grade,
                final_total=total if status == "approved" else None, final_grade=grade if status == "approved" else None,
                plagiarism_pct=round(abs(rng.gauss(0, 14)), 1) if scored else None,
                ai_content_pct=round(rng.uniform(0, 90), 1) if scored else None,
                tokens_in=rng.randint(200000, 900000) if scored else 0, tokens_out=rng.randint(10000, 40000) if scored else 0))
        db.commit()
    print("projects added")


async def run(base: str, count: int, together: int) -> None:
    import httpx

    gate = asyncio.Semaphore(together)
    shared = httpx.AsyncHTTPTransport(limits=httpx.Limits(max_connections=together, max_keepalive_connections=together))
    timings: dict[str, list[float]] = {"sign in": [], "load page": []}
    errors: dict[str, int] = {}

    async def one(index: int) -> None:
        async with gate:
            client = httpx.AsyncClient(base_url=base, timeout=60, transport=shared)  # own cookies, shared connections
            for label, call in [("sign in", lambda: client.post("/api/auth/login", json={
                    "login_id": f"LT{index:05d}", "password": PASSWORD}))] + [
                    ("load page", lambda: client.get("/api/student/state"))] * 3:
                started = time.perf_counter()
                try:
                    response = await call()
                    if response.status_code != 200:
                        errors[f"{label}: {response.status_code}"] = errors.get(f"{label}: {response.status_code}", 0) + 1
                        continue
                except httpx.HTTPError as exc:
                    errors[f"{label}: {type(exc).__name__}"] = errors.get(f"{label}: {type(exc).__name__}", 0) + 1
                    continue
                timings[label].append(time.perf_counter() - started)

    started = time.perf_counter()
    await asyncio.gather(*(one(i) for i in range(1, count + 1)))
    total = time.perf_counter() - started
    print(f"{count} students, {together} at the same moment, finished in {total:.0f} s")
    for label, values in timings.items():
        if values:
            values.sort()
            print(f"  {label}: {len(values)} ok, typical {statistics.median(values):.2f} s, "
                  f"slowest 5% above {values[int(len(values) * 0.95)]:.2f} s, worst {values[-1]:.2f} s")
    print(f"  errors: {errors or 'none'}")


if __name__ == "__main__":
    if sys.argv[1] == "seed":
        seed(int(sys.argv[2]))
    elif sys.argv[1] == "projects":
        projects()
    else:
        asyncio.run(run(sys.argv[2], int(sys.argv[3]), int(sys.argv[4]) if len(sys.argv) > 4 else 300))
