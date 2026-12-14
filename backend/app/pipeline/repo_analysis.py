"""Branches, commits and each team member's contribution, read from Git history."""
import re
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import PurePosixPath

from .. import github
from .files import CODE_EXT, SKIP_DIRS
from .snapshot import git

BULK_LINES = 500


def _is_code(path: str) -> bool:
    parts = PurePosixPath(path).parts
    if any(part in SKIP_DIRS for part in parts):
        return False
    name = parts[-1] if parts else ""
    if name.endswith((".min.js", ".lock")) or name in ("package-lock.json", "yarn.lock"):
        return False
    return PurePosixPath(path).suffix.lower() in CODE_EXT


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def match_student(email: str, name: str, members: list) -> int | None:
    local = email.split("@", 1)[0].lower()
    if "+" in local and email.lower().endswith("users.noreply.github.com"):
        local = local.split("+", 1)[1]
    for member in members:
        login = (member.github_login or "").lower()
        if login and (local == login or _norm(name) == _norm(login)):
            return member.id
    for member in members:
        if _norm(name) and _norm(name) == _norm(member.name):
            return member.id
        if local == member.login_id.lower():
            return member.id
    return None


def run(ctx) -> tuple[str, dict]:
    root, members = ctx.root, ctx.members
    log = git(["log", "--numstat", "--date=iso-strict", "--pretty=format:@@%H|%ae|%an|%aI|%P"], cwd=root)
    authors: dict[str, dict] = {}
    files_by_email: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    commits, merges, bulk = [], 0, []
    current = None
    for line in log.splitlines():
        if line.startswith("@@"):
            sha, email, name, when, parents = (line[2:].split("|", 4) + [""])[:5]
            if len(parents.split()) > 1:
                merges += 1
            current = {"sha": sha, "email": email.lower(), "name": name, "when": when, "added": 0, "deleted": 0}
            commits.append(current)
            entry = authors.setdefault(
                current["email"], {"email": current["email"], "name": name, "commits": 0, "added": 0,
                                   "deleted": 0, "days": set(), "sha": sha}
            )
            entry["commits"] += 1
            entry["days"].add(when[:10])
        elif line.strip() and current:
            parts = line.split("\t")
            if len(parts) == 3 and parts[0].isdigit() and _is_code(parts[2]):
                added, deleted = int(parts[0]), int(parts[1]) if parts[1].isdigit() else 0
                entry = authors[current["email"]]
                entry["added"] += added
                entry["deleted"] += deleted
                current["added"] += added
                current["deleted"] += deleted
                files_by_email[current["email"]][parts[2]] += added

    total_added = sum(a["added"] for a in authors.values()) or 1
    for commit in commits:
        if commit["added"] >= BULK_LINES:
            bulk.append({"sha": commit["sha"][:7], "added": commit["added"]})
    bulk_share = sum(b["added"] for b in bulk) / total_added

    # Map each author to a team member; ask GitHub about the few that do not match by name or email.
    lookups = 0
    for entry in authors.values():
        entry["student_id"] = match_student(entry["email"], entry["name"], members)
        if entry["student_id"] is None and lookups < 8 and not ctx.sub.repo_full_name.startswith("portal/"):
            lookups += 1
            login = github.commit_author_login(ctx.sub.repo_full_name, entry["sha"], ctx.repo_token)
            if login:
                for member in members:
                    if (member.github_login or "").lower() == login.lower():
                        entry["student_id"] = member.id

    by_id = {m.id: m for m in members}
    files_by_student: dict[int, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    contributors, unmapped = [], []
    per_student: dict[int, dict] = {}
    for entry in authors.values():
        sid = entry["student_id"]
        if sid is None:
            unmapped.append({"name": entry["name"], "commits": entry["commits"], "added": entry["added"]})
            continue
        row = per_student.setdefault(
            sid, {"student_id": sid, "name": by_id[sid].name, "commits": 0, "added": 0, "deleted": 0, "days": set()}
        )
        row["commits"] += entry["commits"]
        row["added"] += entry["added"]
        row["deleted"] += entry["deleted"]
        row["days"] |= entry["days"]
        for path, added in files_by_email[entry["email"]].items():
            files_by_student[sid][path] += added
    for row in per_student.values():
        row["active_days"] = len(row.pop("days"))
        row["share_pct"] = round(100 * row["added"] / total_added, 1)
        contributors.append(row)
    contributors.sort(key=lambda r: -r["added"])
    missing = [m.name for m in members if m.id not in per_student]

    branches = [
        b.strip().replace("origin/", "", 1)
        for b in git(["branch", "-r"], cwd=root).splitlines()
        if b.strip() and "->" not in b
    ]
    days = sorted({c["when"][:10] for c in commits})
    last_48h = 0.0
    if commits:
        last = max(datetime.fromisoformat(c["when"]) for c in commits)
        recent = sum(c["added"] for c in commits if datetime.fromisoformat(c["when"]) >= last - timedelta(hours=48))
        last_48h = recent / total_added

    # Month by month: how much code was added and removed, and by whom.
    name_by_email = {e["email"]: (by_id[e["student_id"]].name if e["student_id"] else "Others") for e in authors.values()}
    months: dict[str, dict] = {}
    for commit in commits:
        month = months.setdefault(commit["when"][:7], {"month": commit["when"][:7], "commits": 0, "added": 0,
                                                       "deleted": 0, "by_member": {}})
        month["commits"] += 1
        month["added"] += commit["added"]
        month["deleted"] += commit["deleted"]
        who = name_by_email[commit["email"]]
        month["by_member"][who] = month["by_member"].get(who, 0) + commit["added"]
    monthly = [months[key] for key in sorted(months)][-24:]

    ctx.facts["files_by_student"] = {sid: dict(paths) for sid, paths in files_by_student.items()}
    facts = {
        "branches": branches,
        "branch_count": len(branches),
        "commits": len(commits),
        "merges": merges,
        "first_commit": days[0] if days else None,
        "last_commit": days[-1] if days else None,
        "active_days": len(days),
        "team_size": len(members),
        "contributors": contributors,
        "unmapped_authors": unmapped,
        "members_without_commits": missing,
        "bulk_commits": bulk[:10],
        "bulk_share_pct": round(100 * bulk_share, 1),
        "last_48h_share_pct": round(100 * last_48h, 1),
        "monthly": monthly,
    }
    ctx.facts["repo"] = facts
    proof = f"{len(branches)} branches · {len(commits)} commits · {len(contributors)} of {len(members)} members committed"
    if missing:
        proof += f" · no commits from {len(missing)}"
    return proof, facts
