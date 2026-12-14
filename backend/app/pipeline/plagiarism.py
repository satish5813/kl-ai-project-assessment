"""Code similarity between projects by winnowed fingerprints.

Comments and spacing are removed and names are replaced by placeholders, so renaming
variables or reordering functions does not hide copying. This is the same family of
method as MOSS and Dolos. JPlag, when installed, gives a second, structure-based result.
"""
import re
import threading
import zlib
from collections import Counter

import numpy as np

from .. import config
from ..models import Fingerprint, Submission
from . import jplag
from .files import MARKUP

K = 10        # tokens per fingerprint
WINDOW = 6    # winnowing window
MIN_HASHES = 40
MAX_HASHES = 60_000
COMMON_LIMIT = 25   # a fingerprint found in this many projects is shared starter code, not copying
RECHECK_LOCK = threading.Lock()

TOKEN_RE = re.compile(r"[A-Za-z_]\w*|\d+(?:\.\d+)?|\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])*'|[^\s\w]")
KEYWORDS = set(
    "if else elif for while do switch case break continue return def class function var let const new try "
    "catch except finally throw raise import from export default public private protected static void int "
    "float double char string bool boolean true false null none and or not in is lambda async await yield "
    "with as struct enum interface extends implements module always assign begin end wire reg input output".split()
)
HASH_COMMENT = {"python", "ruby"}
PLAIN = re.compile(r"/\*.*?\*/", re.S)


def tokens(text: str, lang: str) -> list[str]:
    if lang in HASH_COMMENT:
        text = re.sub(r"#[^\n]*", "", text)
        text = re.sub(r'"""(?:.|\n)*?"""|\'\'\'(?:.|\n)*?\'\'\'', '""', text)
    else:
        text = PLAIN.sub("", text)
        text = re.sub(r"//[^\n]*", "", text)
    out = []
    for token in TOKEN_RE.findall(text):
        head = token[0]
        if head.isalpha() or head == "_":
            out.append(token.lower() if token.lower() in KEYWORDS else "I")
        elif head.isdigit():
            out.append("N")
        elif head in "\"'":
            out.append("S")
        else:
            out.append(token)
    return out


def fingerprints(sources) -> tuple[set[int], float]:
    """Return the winnowed fingerprint set and the share of repeated blocks inside the project."""
    selected: set[int] = set()
    all_grams: Counter = Counter()
    for src in sources:
        if src.lang in MARKUP:
            continue
        toks = tokens(src.text, src.lang)
        if len(toks) < K:
            continue
        grams = [zlib.crc32(" ".join(toks[i:i + K]).encode()) for i in range(len(toks) - K + 1)]
        all_grams.update(grams)
        for i in range(max(1, len(grams) - WINDOW + 1)):
            selected.add(min(grams[i:i + WINDOW]))
    total = sum(all_grams.values())
    duplicated = sum(count - 1 for count in all_grams.values() if count > 1)
    return selected, (duplicated / total if total else 0.0)


def run(ctx) -> tuple[str, dict]:
    db, sub = ctx.db, ctx.sub
    mine, dup_share = fingerprints(ctx.sources)
    stored = sorted(mine)[:MAX_HASHES]
    row = db.get(Fingerprint, sub.id)
    if row:
        row.hashes = stored
    else:
        db.add(Fingerprint(submission_id=sub.id, hashes=stored))
    db.commit()  # stored before the slow comparison, so other reviews are not kept waiting

    waiting = (db.query(Fingerprint.submission_id).join(Submission, Submission.id == Fingerprint.submission_id)
               .filter(Submission.team_id != sub.team_id).count())
    if waiting > config.PLAGIARISM_INLINE_LIMIT:
        # A large batch: comparing one by one would repeat the same work thousands of times.
        # Everything is compared once, together, when the last project of the batch is reviewed.
        detail = {"compared_with": 0, "fingerprints": len(mine), "internal_duplication_pct": round(100 * dup_share, 1),
                  "matches": [], "pct": None, "note": "Compared with all projects when the whole batch has been reviewed."}
        try:
            detail["jplag"] = jplag.store(ctx)
        except Exception:
            detail["jplag"] = {"ran": False, "note": "JPlag could not store this project."}
        ctx.facts["plagiarism"] = detail
        sub.plagiarism_pct = None
        return "Fingerprints stored · compared with all projects at the end of the batch", detail

    others = (
        db.query(Fingerprint, Submission)
        .join(Submission, Submission.id == Fingerprint.submission_id)
        .filter(Submission.team_id != sub.team_id)
        .all()
    )
    other_sets = [(other, set(fp.hashes)) for fp, other in others]

    # Fingerprints shared by many projects are framework scaffolding, not copying.
    boilerplate: set[int] = set()
    if len(other_sets) >= 4:
        seen: Counter = Counter()
        for _, hashes in other_sets:
            seen.update(hashes)
        limit = max(3, int(0.3 * (len(other_sets) + 1)))
        boilerplate = {h for h, count in seen.items() if count >= limit}
    base = mine - boilerplate

    detail = {"compared_with": len(other_sets), "fingerprints": len(mine), "internal_duplication_pct": round(100 * dup_share, 1)}
    ctx.facts["plagiarism"] = detail

    # JPlag (if installed) compares code structure, so renamed variables do not hide a copy.
    team_of = {other.id: {"team": other.team.name, "repo": other.repo_full_name}
               for other in db.query(Submission).filter(Submission.window_id == sub.window_id,
                                                        Submission.team_id != sub.team_id).all()}
    try:
        jp = jplag.run(ctx, team_of)
    except Exception:  # JPlag is an extra check; the fingerprint result still stands without it
        jp = {"ran": False, "note": "JPlag could not run on this project."}
    detail["jplag"] = jp
    jp_pct = jp.get("pct") if jp.get("ran") else None

    matches = []
    if len(base) >= MIN_HASHES:
        for other, hashes in other_sets:
            share = len(base & (hashes - boilerplate)) / len(base)
            if share >= 0.05:
                matches.append({"submission_id": other.id, "team": other.team.name, "repo": other.repo_full_name,
                                "pct": round(100 * share, 1), "tool": "Fingerprint"})
    for match in jp.get("matches", []):
        matches.append({**match, "tool": "JPlag"})
    matches.sort(key=lambda m: -m["pct"])
    detail["matches"] = matches[:6]
    detail["fingerprint_pct"] = max((m["pct"] for m in matches if m["tool"] == "Fingerprint"), default=0.0)

    if len(base) < MIN_HASHES and jp_pct is None:
        sub.plagiarism_pct = None
        detail["note"] = "Too little code to compare reliably."
        return "Too little code to compare reliably", detail
    if not other_sets and jp_pct is None:
        sub.plagiarism_pct = None
        detail["pct"] = None
        detail["note"] = "No other projects to compare with yet."
        return "No other projects to compare with yet · fingerprints stored", detail
    top = max(detail["fingerprint_pct"], jp_pct or 0.0)
    sub.plagiarism_pct = detail["pct"] = top
    proof = f"Compared with {max(len(other_sets), jp.get('compared_with', 0))} projects · highest match {top}%"
    proof += f" · fingerprint {detail['fingerprint_pct']}%"
    proof += f" · JPlag {jp_pct}%" if jp_pct is not None else " · JPlag not run"
    return proof, detail



def pair_counts(sets: list) -> tuple:
    """Shared fingerprints for every pair of projects, in one pass.

    All fingerprints are sorted together; equal neighbours belong to different projects that share
    that piece of code. Returns (usable fingerprints per project, first, second, shared)."""
    n = len(sets)
    empty = np.zeros(0, dtype=np.int64)
    if n < 2:
        return np.array([len(s) for s in sets], dtype=np.int64), empty, empty, empty
    hashes = np.concatenate(sets)
    owner = np.repeat(np.arange(n, dtype=np.int32), [len(s) for s in sets])
    order = np.argsort(hashes, kind="stable")
    hashes, owner = hashes[order], owner[order]
    starts = np.flatnonzero(np.r_[True, hashes[1:] != hashes[:-1]])
    run = np.diff(np.r_[starts, len(hashes)])
    limit = max(3, min(int(0.3 * n), COMMON_LIMIT)) if n >= 5 else n + 1
    keep = np.repeat(run, run) < limit
    base = np.bincount(owner[keep], minlength=n)
    hashes, owner = hashes[keep], owner[keep]
    keys, counts = [], []
    for gap in range(1, limit):
        if len(hashes) <= gap:
            break
        same = hashes[:-gap] == hashes[gap:]
        if not same.any():
            break
        a, b = owner[:-gap][same].astype(np.int64), owner[gap:][same].astype(np.int64)
        key, count = np.unique(np.minimum(a, b) * n + np.maximum(a, b), return_counts=True)
        keys.append(key)
        counts.append(count)
    if not keys:
        return base, empty, empty, empty
    key, inverse = np.unique(np.concatenate(keys), return_inverse=True)
    shared = np.bincount(inverse, weights=np.concatenate(counts)).astype(np.int64)
    return base, key // n, key % n, shared


def recheck(db, window_id: int, batch_jplag: bool | None = None) -> dict:
    """Compare every reviewed project of an assessment with every other project.

    During the review a project is compared only with those reviewed before it (or, in a large batch,
    with none). This pass makes the result the same whatever the order was. Approved marks are never
    changed; the new figure is still shown so the admin can see it.
    """
    from ..security import get_settings, grade_for

    subs = {s.id: s for s in db.query(Submission).all()}
    rows = [(sid, hashes) for sid, hashes in db.query(Fingerprint.submission_id, Fingerprint.hashes).all() if sid in subs]
    ids = [sid for sid, _ in rows]
    base, first, second, shared = pair_counts([np.asarray(h, dtype=np.uint32) for _, h in rows])
    fp_matches: dict[int, list] = {}
    team = np.array([subs[sid].team_id for sid in ids]) if ids else np.zeros(0)
    if len(first):
        other_team = team[first] != team[second]
        for me, them in ((first, second), (second, first)):
            share = shared / np.maximum(base[me], 1)
            ok = other_team & (base[me] >= MIN_HASHES) & (share >= 0.05)
            for i, j, value in zip(me[ok].tolist(), them[ok].tolist(), share[ok].tolist(), strict=True):
                fp_matches.setdefault(ids[i], []).append((ids[j], round(100 * min(value, 1.0), 1)))

    mine = [s for s in subs.values() if s.window_id == window_id and s.status in ("reviewed", "approved") and s.report]
    if batch_jplag is None:
        batch_jplag = len(mine) > config.PLAGIARISM_INLINE_LIMIT
    jp_found = None
    if batch_jplag:
        language_of = {s.id: ((s.report.get("plagiarism") or {}).get("jplag") or {}).get("language") for s in mine}
        try:
            jp_found = jplag.run_window(window_id, {k: v for k, v in language_of.items() if v})
        except Exception:
            jp_found = None

    def name(other_id: int, pct: float, tool: str) -> dict:
        other = subs[other_id]
        return {"submission_id": other_id, "team": other.team.name, "repo": other.repo_full_name, "pct": pct, "tool": tool}

    index_of = {sid: i for i, sid in enumerate(ids)}
    settings = get_settings(db)
    bands = settings["grade_bands"]
    changed = 0
    for sub in mine:
        if sub.id not in index_of:
            continue
        detail = dict(sub.report.get("plagiarism") or {})
        jp = dict(detail.get("jplag") or {})
        if jp_found is not None and jp.get("language"):
            pairs = sorted((p for p in jp_found.get(sub.id, []) if p[0] in subs and subs[p[0]].team_id != sub.team_id),
                           key=lambda p: -p[1])
            jp = {"ran": True, "language": jp["language"], "version": jplag.version(),
                  "compared_with": sum(1 for s in mine if ((s.report.get("plagiarism") or {}).get("jplag") or {})
                                       .get("language") == jp["language"]) - 1,
                  "pct": pairs[0][1] if pairs else 0.0,
                  "matches": [{k: v for k, v in name(o, pct, "JPlag").items() if k != "tool"} for o, pct in pairs[:5]]}
            detail["jplag"] = jp
        jp_pct = jp.get("pct") if jp.get("ran") else None
        enough = int(base[index_of[sub.id]]) >= MIN_HASHES
        others = sum(1 for sid in ids if subs[sid].team_id != sub.team_id)
        if (not enough and jp_pct is None) or (not others and jp_pct is None):
            continue
        matches = [name(o, pct, "Fingerprint") for o, pct in fp_matches.get(sub.id, [])]
        matches += [{**m, "tool": "JPlag"} for m in jp.get("matches", [])]
        matches.sort(key=lambda m: -m["pct"])
        fp_pct = max((m["pct"] for m in matches if m["tool"] == "Fingerprint"), default=0.0)
        top = max(fp_pct, jp_pct or 0.0)
        detail.update(compared_with=others, matches=matches[:6], fingerprint_pct=fp_pct, pct=top, note=None)
        if sub.plagiarism_pct != top:
            changed += 1
        sub.plagiarism_pct = top
        report = dict(sub.report, plagiarism=detail)
        if sub.status == "reviewed":
            level = 4 if top < 10 else 3 if top < 25 else 2 if top < 40 else 1 if top < 60 else 0
            why = f"highest match with another project is {top}%"
            ai_pct = sub.ai_content_pct or 0
            if settings.get("ai_content_affects_marks") and ai_pct >= 60:  # same rule as the first scoring
                level = max(level - (2 if ai_pct >= 80 else 1), 0)
                why += f"; AI-content estimate {ai_pct}%"
            for score in sub.scores:
                if score.key == "originality" and score.level != level:
                    score.level = level
                    score.suggested_marks = round(score.max_marks * level / 4, 1)
                    score.rationale = f"Measured: {why}."
                    report["calc"] = [dict(c, tool_level=level, final_level=level, marks=score.suggested_marks)
                                      if c.get("key") == "originality" else c for c in report.get("calc") or []]
            sub.suggested_total = round(sum(x.suggested_marks for x in sub.scores), 1)
            sub.suggested_grade = grade_for(sub.suggested_total, bands)
        sub.report = report
    db.flush()
    return {"projects": len(mine), "changed": changed, "jplag_batch": jp_found is not None}
