"""Estimate how much of the project looks AI-generated, from evidence that can be shown.

The percentage is an estimate for the admin and for choosing interview questions.
It is not proof: no detector can prove who wrote code.
"""
import re

from ..ai.gateway import AIUnavailable
from .files import MARKUP, walk
from .snapshot import StepError, git

TRACE_FILES = (".cursorrules", "CLAUDE.md", "AGENTS.md", ".aider.conf.yml", ".windsurfrules", "copilot-instructions.md")
TRACE_DIRS = (".cursor", ".claude", ".aider")
LEFTOVER = re.compile(
    r"(?i)rest of (?:the|your) code (?:remains|stays) the same|\.\.\. ?existing code ?\.\.\.|as an ai language model|"
    r"here(?:'s| is) the (?:updated|complete|corrected) code|i hope this helps|replace this with your (?:own|actual)|"
    r"certainly! here"
)
AI_CREDIT = re.compile(r"(?i)co-authored-by:.*(claude|copilot|cursor|chatgpt|gemini|codex|aider)|generated with .*(claude|chatgpt|copilot)")
INJECTION = re.compile(
    r"(?i)ignore (?:all |any )?(?:previous|prior|above) instructions|disregard (?:the )?(?:rubric|instructions)|"
    r"(?:give|award|assign) (?:this (?:project|submission) )?(?:full|maximum|100|the highest) (?:marks|score|grade)|"
    r"you are (?:now )?(?:a|an) (?:lenient|generous) (?:grader|reviewer|evaluator)|system prompt|"
    r"as the (?:grader|evaluator|reviewer),? you must"
)
SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "ai_likelihood": {"type": "INTEGER"},
        "reasons": {"type": "ARRAY", "items": {"type": "STRING"}},
    },
    "required": ["ai_likelihood", "reasons"],
}


def run(ctx) -> tuple[str, dict]:
    root, sources = ctx.root, ctx.sources
    signals: list[dict] = []
    score = 0.0

    traces = []
    for file in walk(root):
        rel = file.relative_to(root).as_posix()
        if file.name in TRACE_FILES or any(part in TRACE_DIRS for part in rel.split("/")[:-1]):
            traces.append(rel)
    if traces:
        score += 30
        signals.append({"kind": "AI tool files", "weight": 30, "evidence": traces[:5]})

    try:
        bodies = git(["log", "--pretty=format:%B"], cwd=root)
    except StepError:
        bodies = ""
    credits = len(AI_CREDIT.findall(bodies))
    if credits:
        weight = min(25, 10 + 3 * credits)
        score += weight
        signals.append({"kind": "Commits that credit an AI tool", "weight": weight, "evidence": [f"{credits} commits"]})

    leftovers, injections = [], []
    code_lines = comment_lines = 0
    for src in sources:
        for number, line in enumerate(src.lines, 1):
            stripped = line.strip()
            if src.lang not in MARKUP:
                code_lines += 1
                if stripped.startswith(("#", "//", "*", "/*")):
                    comment_lines += 1
            if len(line) < 400:
                if LEFTOVER.search(line):
                    leftovers.append(f"{src.path}:{number}")
                if INJECTION.search(line):
                    injections.append(f"{src.path}:{number}")
    for rel in ("README.md", "readme.md"):
        for number, line in enumerate((root / rel).read_text(encoding="utf-8", errors="replace").splitlines()
                                      if (root / rel).is_file() else [], 1):
            if INJECTION.search(line):
                injections.append(f"{rel}:{number}")
    if leftovers:
        weight = min(30, 15 + 5 * len(leftovers))
        score += weight
        signals.append({"kind": "Chat text left in the code", "weight": weight, "evidence": leftovers[:5]})

    repo = ctx.facts.get("repo", {})
    bulk = repo.get("bulk_share_pct", 0)
    if bulk >= 20:
        weight = round(min(25, bulk * 0.25))
        score += weight
        signals.append({"kind": "Large single commits", "weight": weight,
                        "evidence": [f"{bulk}% of the code arrived in commits of 500+ lines"]})
    density = comment_lines / code_lines if code_lines else 0
    if density >= 0.25 and code_lines >= 200:
        score += 10
        signals.append({"kind": "Unusually uniform commenting", "weight": 10,
                        "evidence": [f"{round(100 * density)}% of lines are comments"]})

    heuristic = min(100.0, score)
    estimate, model_view, actor_note = heuristic, None, "rules only"
    if ctx.gateway.enabled:
        sample = sorted((s for s in sources if not s.is_test and s.lang not in MARKUP), key=lambda s: -len(s.lines))[:3]
        material = "\n\n".join(f"FILE {s.path}\n" + "\n".join(s.lines[:150]) for s in sample)
        if material:
            try:
                reply = ctx.gateway.ask(
                    "Estimate from 0 to 100 how likely this code was mostly written by an AI coding assistant "
                    "rather than by students. Give up to four short reasons that point to what you see.",
                    material, SCHEMA, 600,
                )
                model_view = max(0, min(100, int(reply.get("ai_likelihood", 0))))
                estimate = round(0.5 * heuristic + 0.5 * model_view, 1)
                actor_note = "rules and Gemini"
                signals.append({"kind": "Model reading of the largest files", "weight": model_view,
                                "evidence": [str(r)[:160] for r in reply.get("reasons", [])[:4]]})
            except AIUnavailable:
                pass

    ctx.sub.ai_content_pct = round(estimate, 1)
    facts = {
        "pct": ctx.sub.ai_content_pct, "rule_score": heuristic, "model_score": model_view, "basis": actor_note,
        "signals": signals, "injection_flags": injections[:20],
    }
    ctx.facts["ai"] = facts
    proof = f"Estimated {ctx.sub.ai_content_pct}% AI-generated · {len(signals)} signals ({actor_note})"
    if injections:
        proof += f" · {len(injections)} hidden-instruction flags"
    return proof, facts
