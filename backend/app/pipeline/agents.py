"""The review agents. Each is one narrow call: tool facts and numbered code in, levels and cited findings out.

Agents do not see each other's output. The lead reviewer (scoring.py) checks every citation.
"""
import json

from ..ai.gateway import AIUnavailable
from .files import MARKUP, find_readme

REPLY_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "criteria": {"type": "ARRAY", "items": {"type": "OBJECT", "properties": {
            "key": {"type": "STRING"},
            "rationale": {"type": "STRING"},
            "level": {"type": "INTEGER"},
        }, "required": ["key", "rationale", "level"]}},
        "findings": {"type": "ARRAY", "items": {"type": "OBJECT", "properties": {
            "criterion": {"type": "STRING"},
            "kind": {"type": "STRING", "enum": ["strength", "weakness"]},
            "file": {"type": "STRING"},
            "line_start": {"type": "INTEGER"},
            "line_end": {"type": "INTEGER"},
            "quote": {"type": "STRING"},
            "note": {"type": "STRING"},
        }, "required": ["criterion", "kind", "file", "line_start", "line_end", "quote", "note"]}},
    },
    "required": ["criteria", "findings"],
}

AGENTS = [
    {"key": "business_analyst", "name": "Business analyst agent", "stage": "Requirements and documentation",
     "criteria": ["requirements", "documentation"],
     "focus": "Judge whether the project states a clear problem, which requirements are visibly built in the code, "
              "and whether the README lets someone set up and use the project.",
     "facts": ["type", "tests"], "readme": True, "tests_only": False},
    {"key": "code_quality", "name": "Code quality agent", "stage": "Code quality",
     "criteria": ["implementation"],
     "focus": "Judge readability, naming, function size, duplication and error handling. The tool findings are "
              "measured facts; group and explain them, and add only what tools cannot see.",
     "facts": ["review", "plagiarism"], "readme": False, "tests_only": False},
    {"key": "architecture", "name": "Architecture and security agent", "stage": "Architecture and security",
     "criteria": ["design"],
     "focus": "Judge the separation into modules and layers, dependency direction, and unsafe handling of input "
              "or secrets. For ML projects also look for data leakage between training and test data.",
     "facts": ["review", "type"], "readme": False, "tests_only": False},
    {"key": "testing", "name": "Testing agent", "stage": "Tests",
     "criteria": ["testing"],
     "focus": "Judge what the tests actually check and which main features have no test. Tests were detected, "
              "not executed, so do not claim that any test passes or fails.",
     "facts": ["tests"], "readme": False, "tests_only": True},
]


def _slim(facts: dict) -> dict:
    slim = {k: v for k, v in facts.items() if k not in ("findings", "files")}
    if "findings" in facts:
        slim["top_findings"] = [
            {k: f[k] for k in ("tool", "rule", "file", "line", "severity", "message")} for f in facts["findings"][:40]
        ]
    return slim


def _code(sources, tests_only: bool, budget: int = 90_000) -> str:
    chosen = [s for s in sources if s.lang not in MARKUP and (s.is_test or not tests_only)]
    chosen.sort(key=lambda s: (not s.is_test if tests_only else s.is_test, -len(s.lines)))
    parts, used = [], 0
    for src in chosen:
        body = "\n".join(f"{n}| {line[:220]}" for n, line in enumerate(src.lines[:220], 1))
        block = f"FILE {src.path} ({len(src.lines)} lines)\n{body}"
        if used + len(block) > budget:
            break
        parts.append(block)
        used += len(block)
    return "\n\n".join(parts)


def run_agent(ctx, agent: dict) -> tuple[str, dict]:
    rubric = {c["key"]: c for c in ctx.rubric["criteria"]}
    wanted = [rubric[key] for key in agent["criteria"] if key in rubric]
    criteria_text = "\n".join(
        f"- {c['key']} ({c['title']}): " + " ".join(f"[{i}] {text}" for i, text in enumerate(c["levels"]))
        for c in wanted
    )
    task = (
        f"Your role: {agent['name']}. {agent['focus']}\n"
        f"Score each criterion below from level 0 to 4 using its descriptors, with a rationale of at most 60 words:\n"
        f"{criteria_text}\n"
        "Then list up to 8 findings. Each finding must name a real file, real line numbers, and a quote copied "
        "exactly from those lines (one line is enough). Findings without an exact quote are thrown away."
    )
    material = "TOOL FACTS\n" + json.dumps({k: _slim(ctx.facts.get(k, {})) for k in agent["facts"]}, indent=1)[:20_000]
    if agent["readme"]:
        readme = find_readme(ctx.root)
        material += "\n\nFILE README.md\n" + "\n".join(
            f"{n}| {line[:220]}" for n, line in enumerate(readme.splitlines()[:200], 1))
    material += "\n\n" + _code(ctx.sources, agent["tests_only"])
    try:
        reply = ctx.gateway.ask(task, material, REPLY_SCHEMA, 3000)
    except AIUnavailable as exc:
        raise SkipStep(str(exc)) from exc
    allowed = set(agent["criteria"])
    levels = {c["key"]: {"level": max(0, min(4, int(c.get("level", 0)))), "rationale": str(c.get("rationale", ""))[:500]}
              for c in reply.get("criteria", []) if c.get("key") in allowed}
    findings = [dict(f, agent=agent["name"]) for f in reply.get("findings", [])[:8] if f.get("criterion") in allowed]
    ctx.facts.setdefault("agents", {})[agent["key"]] = {"levels": levels, "findings": findings}
    summary = " · ".join(f"{key} level {value['level']}" for key, value in levels.items())
    return f"{len(findings)} findings · {summary or 'no level returned'}", {"levels": levels, "findings": findings}


class SkipStep(Exception):
    """The step could not run and the pipeline carries on without it."""
