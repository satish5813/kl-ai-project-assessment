"""Lead reviewer: check every citation mechanically, then score the 100-mark rubric.

Each criterion gets a level from measured facts. An agent may move that level by at most
one step, and only with evidence that survived the citation check.
"""
import re
from pathlib import Path

import yaml

from ..models import RubricScore
from ..security import get_settings, grade_for
from .files import find_readme

RUBRIC_DIR = Path(__file__).resolve().parent.parent / "rubrics"


def load_rubric(family: str) -> dict:
    file = RUBRIC_DIR / f"{family}.yaml"
    if not file.exists():
        file = RUBRIC_DIR / "software.yaml"
    return yaml.safe_load(file.read_text(encoding="utf-8"))


def _squash(text: str) -> str:
    return re.sub(r"\s+", "", text)


def validate_findings(ctx) -> tuple[list[dict], list[dict]]:
    """Keep only findings whose file exists, lines are in range and quote is really there."""
    by_path = {src.path: src for src in ctx.sources}
    readme_lines = find_readme(ctx.root).splitlines()
    kept, dropped = [], []
    for agent in ctx.facts.get("agents", {}).values():
        for finding in agent["findings"]:
            path = str(finding.get("file", "")).strip().lstrip("./")
            lines = by_path[path].lines if path in by_path else readme_lines if path.lower().startswith("readme") else None
            reason = None
            start, end = int(finding.get("line_start", 0) or 0), int(finding.get("line_end", 0) or 0)
            quote = _squash(str(finding.get("quote", "")))
            if lines is None:
                reason = "file does not exist"
            elif not (1 <= start <= end <= len(lines)):
                reason = "line numbers out of range"
            elif len(quote) < 6:
                reason = "no quote given"
            elif quote not in _squash("\n".join(lines[max(0, start - 4):end + 3])):
                reason = "quote not found at those lines"
            if reason:
                dropped.append(dict(finding, dropped_because=reason))
            else:
                kept.append(dict(finding, file=path))
    return kept, dropped


def rule_levels(ctx) -> dict[str, tuple[int, str]]:
    """Level 0-4 and the measured reason for each criterion."""
    facts = ctx.facts
    review, tests, repo = facts.get("review", {}), facts.get("tests", {}), facts.get("repo", {})
    readme = find_readme(ctx.root)
    readme_lines = len([line for line in readme.splitlines() if line.strip()])
    sections = sum(1 for word in ("install", "usage", "feature", "requirement", "setup", "how to run", "getting started")
                   if word in readme.lower())
    out: dict[str, tuple[int, str]] = {}

    level = 0 if readme_lines == 0 else 1 if readme_lines < 15 else 2 if readme_lines < 40 or sections < 2 else \
        3 if readme_lines < 80 or sections < 3 else 4
    out["requirements"] = (level, f"README has {readme_lines} lines and {sections} of the expected sections")

    level, notes = 4, []
    largest = review.get("largest_file") or {}
    if largest.get("share_pct", 0) > 40 and review.get("code_lines", 0) > 500:
        level -= 1
        notes.append(f"{largest['path']} holds {largest['share_pct']}% of the code")
    if review.get("top_dirs", 0) < 2 and review.get("code_files", 0) > 8:
        level -= 1
        notes.append("source files are not organised into folders")
    if review.get("secrets"):
        level -= 1
        notes.append(f"{review['secrets']} secrets committed in code")
    if review.get("security_high"):
        level -= 1
        notes.append(f"{review['security_high']} high-severity security findings")
    if review.get("code_files", 0) < 3:
        level = min(level, 2)
        notes.append("fewer than three source files")
    out["design"] = (max(level, 0), "; ".join(notes) or "no structural or security problems measured")

    per_kloc = review.get("per_kloc", 0)
    level = 4 if per_kloc < 5 else 3 if per_kloc < 15 else 2 if per_kloc < 30 else 1 if per_kloc < 60 else 0
    notes = [f"{per_kloc} findings per 1,000 lines"]
    if review.get("avg_complexity", 0) > 10:
        level -= 1
        notes.append(f"average complexity {review['avg_complexity']}")
    dup = facts.get("plagiarism", {}).get("internal_duplication_pct", 0)
    if dup > 25:
        level -= 1
        notes.append(f"{dup}% repeated blocks")
    lines = review.get("code_lines", 0)
    if lines < 150:
        level = min(level, 1)
        notes.append(f"only {lines} lines of code")
    elif lines < 400:
        level = min(level, 2)
        notes.append(f"only {lines} lines of code")
    if review.get("limited_tools"):
        level = min(level, 3)
        notes.append("full code review tools cover Python only; other languages get basic checks")
    ran = ctx.facts.get("run") or {}
    if ran.get("attempted") and not str(ran.get("note", "")).startswith("The sandbox"):  # a fault of the sandbox itself never costs marks
        home = (ran.get("pages") or [{}])[0]
        loads = ran.get("started") and (home.get("status") or 500) < 400 and (home.get("text_chars") or 0) > 20
        if loads:
            notes.append(f"the project starts in the sandbox and its first page loads ({ran.get('kind')})")
        else:
            level = min(level, 3)
            notes.append("the project could not be shown working in the sandbox"
                         + (f" ({ran['note']})" if ran.get("note") else " (its first page did not load)"))
    out["implementation"] = (max(level, 0), "; ".join(notes))

    count = tests.get("test_functions", 0)
    level = 0 if count == 0 else 1 if count < 5 else 2 if count < 15 else 3
    if level == 3 and tests.get("ratio", 0) >= 0.2 and tests.get("ci_configured"):
        level = 4
    box = tests.get("sandbox") or {}
    if box.get("executed"):
        ran_note = f"ran in sandbox: {box['passed']} passed, {box['failed']} failed"
        if box["pass_pct"] < 50:
            level = min(level, 1)
        elif box["pass_pct"] < 90:
            level = min(level, 3)
    else:
        ran_note = "tests not executed" + (f" ({box['note']})" if box.get("note") else "")
    out["testing"] = (level, f"{count} test cases in {tests.get('test_files', 0)} files; "
                             f"CI {'configured' if tests.get('ci_configured') else 'not configured'}; {ran_note}")

    level = (1 if readme_lines else 0) + (1 if sections >= 2 else 0) + (1 if readme_lines >= 100 or (ctx.root / "docs").is_dir() else 0)
    comment_lines = sum(1 for s in ctx.sources for line in s.lines if line.strip().startswith(("#", "//", "/*", "*", '"""')))
    ratio = comment_lines / max(lines, 1)
    if ratio >= 0.05:
        level += 1
    out["documentation"] = (min(level, 4), f"README {readme_lines} lines; {round(100 * ratio)}% comment lines")

    pct = ctx.sub.plagiarism_pct
    if pct is None:
        out["originality"] = (4, "no comparable project yet; marks are provisional until other projects are processed")
    else:
        level = 4 if pct < 10 else 3 if pct < 25 else 2 if pct < 40 else 1 if pct < 60 else 0
        out["originality"] = (level, f"highest match with another project is {pct}%")
    ai_pct = ctx.sub.ai_content_pct or 0
    if ctx.settings.get("ai_content_affects_marks") and ai_pct >= 60:
        level, why = out["originality"]
        out["originality"] = (max(level - (2 if ai_pct >= 80 else 1), 0), f"{why}; AI-content estimate {ai_pct}%")

    team = repo.get("team_size", 1)
    shares = [c["share_pct"] for c in repo.get("contributors", [])]
    level = (1 if repo.get("commits", 0) >= 20 else 0) + (1 if repo.get("active_days", 0) >= 5 else 0)
    level += 1 if not repo.get("members_without_commits") else 0
    level += 1 if team < 2 or (shares and max(shares) <= 60) else 0
    if repo.get("bulk_share_pct", 0) > 50:
        level -= 1
    out["teamwork"] = (max(min(level, 4), 0),
                       f"{repo.get('commits', 0)} commits over {repo.get('active_days', 0)} days; "
                       f"{len(shares)} of {team} members committed; "
                       f"largest share {max(shares) if shares else 0}%; "
                       f"{repo.get('bulk_share_pct', 0)}% in bulk commits")
    return out


def run(ctx) -> tuple[str, dict]:
    db, sub = ctx.db, ctx.sub
    kept, dropped = validate_findings(ctx)
    rules = rule_levels(ctx)
    agent_levels = {}
    for agent in ctx.facts.get("agents", {}).values():
        agent_levels.update(agent["levels"])
    injected = bool(ctx.facts.get("ai", {}).get("injection_flags"))

    for old in list(sub.scores):
        db.delete(old)
    db.flush()
    total = 0.0
    calc = []
    for position, criterion in enumerate(ctx.rubric["criteria"]):
        key = criterion["key"]
        rule_level, rule_reason = rules.get(key, (0, "not measured"))
        level, source, rationale = rule_level, "tools", f"Measured: {rule_reason}."
        evidence = [f for f in kept if f.get("criterion") == key]
        if key in agent_levels:
            proposed = agent_levels[key]["level"]
            level = max(rule_level - 1, min(rule_level + 1, proposed))
            if injected or (proposed > rule_level and not evidence):
                level = min(level, rule_level)
            source = "tools+ai"
            rationale += f" Agent view: {agent_levels[key]['rationale']}"
            if level != proposed:
                rationale += f" (Agent proposed level {proposed}; held to {level} by the measured facts.)"
        marks = round(criterion["marks"] * level / 4, 1)
        total += marks
        calc.append({"key": key, "title": criterion["title"], "max": criterion["marks"], "tool_level": rule_level,
                     "agent_level": agent_levels[key]["level"] if key in agent_levels else None,
                     "final_level": level, "marks": marks, "checked_evidence": len(evidence),
                     "level_meaning": (criterion.get("levels") or {}).get(level) if isinstance(criterion.get("levels"), dict)
                     else (criterion.get("levels") or [None] * 5)[level] if isinstance(criterion.get("levels"), list) else None})
        db.add(RubricScore(
            submission_id=sub.id, position=position, key=key, title=criterion["title"],
            max_marks=criterion["marks"], level=level, suggested_marks=marks, source=source,
            rationale=rationale, evidence=evidence,
        ))
    total = round(total, 1)
    sub.suggested_total = total
    sub.suggested_grade = grade_for(total, ctx.settings["grade_bands"])
    ctx.facts["lead"] = {"kept": kept, "dropped": dropped, "total": total, "grade": sub.suggested_grade,
                         "injection_held": injected, "calc": calc}
    proof = f"{total} of 100 suggested · grade {sub.suggested_grade}"
    if kept or dropped:
        proof += f" · {len(kept)} findings kept, {len(dropped)} dropped for bad evidence"
    if injected:
        proof += " · hidden instructions found, agent increases blocked"
    return proof, {"total": total, "grade": sub.suggested_grade, "kept": len(kept), "dropped": dropped}


def settings_for(db) -> dict:
    return get_settings(db)
