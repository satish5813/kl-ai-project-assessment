"""Static code review and test detection with free open-source tools. Nothing is executed."""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from . import sandbox
from .files import MARKUP

SECRET_PATTERNS = [
    ("AWS access key", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("Private key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----")),
    ("Google API key", re.compile(r"AIza[0-9A-Za-z_\-]{35}")),
    ("GitHub token", re.compile(r"gh[pousr]_[A-Za-z0-9]{36}")),
    ("API secret key", re.compile(r"sk-[A-Za-z0-9_\-]{32,}")),
    ("Hard-coded credential", re.compile(
        r"(?i)\b(?:password|passwd|secret|api[_-]?key|access[_-]?token)\b\s*[:=]\s*['\"]([^'\"\s]{8,})['\"]")),
]
PLACEHOLDER = re.compile(r"(?i)your|xxx|changeme|example|placeholder|<|\$\{|dummy|test|sample|todo")
TEST_FUNC = re.compile(r"^\s*(?:def test_\w+|(?:it|test)\s*\(|@Test\b|func Test\w+|\[(?:Fact|Theory|Test|TestMethod|TestCase)\b)", re.M)


def _tool(name: str) -> str | None:
    local = Path(sys.executable).parent / (name + (".exe" if sys.platform == "win32" else ""))
    return str(local) if local.exists() else shutil.which(name)


def _run(command: list[str], cwd: Path, timeout: int) -> str:
    try:
        result = subprocess.run(command, cwd=cwd, capture_output=True, timeout=timeout,
                                encoding="utf-8", errors="replace")
    except (subprocess.TimeoutExpired, OSError):
        return ""
    return result.stdout or ""


def _ruff(root: Path) -> list[dict]:
    ruff = _tool("ruff")
    if not ruff:
        return []
    raw = _run([ruff, "check", ".", "--isolated", "--exit-zero", "--output-format", "json",
                "--select", "F,B,C90,N,E7,E9"], root, 180)
    try:
        items = json.loads(raw or "[]")
    except ValueError:
        return []
    out = []
    for item in items:
        code = item.get("code") or "E999"
        path = Path(item.get("filename", ""))
        try:
            rel = path.resolve().relative_to(root.resolve()).as_posix()
        except ValueError:
            rel = path.as_posix()
        out.append({
            "tool": "Ruff", "rule": code, "file": rel, "line": (item.get("location") or {}).get("row", 1),
            "severity": "high" if code.startswith(("E9", "F82")) else "medium" if code.startswith(("F", "B", "C")) else "low",
            "message": item.get("message", ""),
        })
    return out


def _bandit(root: Path) -> list[dict]:
    raw = _run([sys.executable, "-m", "bandit", "-r", ".", "-f", "json", "-q",
                "-x", "./.git,./node_modules,./venv,./.venv,./tests,./test"], root, 240)
    try:
        items = json.loads(raw or "{}").get("results", [])
    except ValueError:
        return []
    return [{
        "tool": "Bandit", "rule": item.get("test_id", ""), "file": item.get("filename", "").lstrip("./").replace("\\", "/"),
        "line": item.get("line_number", 1), "severity": item.get("issue_severity", "LOW").lower(),
        "message": item.get("issue_text", ""),
    } for item in items]


SEMGREP_RULES = Path(__file__).resolve().parents[2] / "tools" / "semgrep" / "rules.yml"
SEMGREP_LEVEL = {"ERROR": "high", "CRITICAL": "high", "HIGH": "high", "WARNING": "medium", "MEDIUM": "medium"}


def _short_path(path: Path) -> str:
    """On Windows, return the space-free 8.3 form of a path (for tools that cannot handle spaces)."""
    text = str(path)
    if sys.platform != "win32" or " " not in text:
        return text
    import ctypes
    buffer = ctypes.create_unicode_buffer(600)
    size = ctypes.windll.kernel32.GetShortPathNameW(text, buffer, 600)
    return buffer.value if 0 < size < 600 else text


def semgrep_ready() -> str | None:
    return _tool("semgrep") if SEMGREP_RULES.is_file() else None


def _semgrep(root: Path) -> tuple[list[dict], bool]:
    """Security and bug rules for many languages. Rules are a local file, so nothing is sent anywhere."""
    semgrep = semgrep_ready()
    if not semgrep:
        return [], False
    # Semgrep's engine cannot open its sockets in the Windows user-profile temp folder, so it gets its own.
    temp = SEMGREP_RULES.parent / "tmp"
    temp.mkdir(parents=True, exist_ok=True)
    temp_path = _short_path(temp)
    env = dict(os.environ, PYTHONUTF8="1", SEMGREP_SEND_METRICS="off", SEMGREP_ENABLE_VERSION_CHECK="0",
               TMP=temp_path, TEMP=temp_path, TMPDIR=temp_path)
    command = [semgrep, "scan", "--config", str(SEMGREP_RULES), "--json", "--quiet", "--metrics", "off",
               "--disable-version-check", "--timeout", "20", "--max-target-bytes", "400000",
               "--exclude", "tests", "--exclude", "test", "--exclude", "node_modules", "."]
    try:
        done = subprocess.run(command, cwd=root, capture_output=True, timeout=900, env=env,
                              encoding="utf-8", errors="replace")
        items = json.loads(done.stdout or "{}").get("results", [])
    except (subprocess.TimeoutExpired, OSError, ValueError):
        return [], False
    out = []
    for item in items:
        extra = item.get("extra") or {}
        out.append({
            "tool": "Semgrep", "rule": item.get("check_id", "").rsplit(".", 1)[-1],
            "file": item.get("path", "").replace("\\", "/"), "line": (item.get("start") or {}).get("line", 1),
            "severity": SEMGREP_LEVEL.get(str(extra.get("severity", "")).upper(), "low"),
            "message": " ".join(str(extra.get("message", "")).split())[:240],
        })
    return out, True


def _complexity(sources) -> tuple[list[dict], float, int]:
    try:
        from radon.complexity import cc_visit
    except ImportError:
        return [], 0.0, 0
    findings, values = [], []
    for src in sources:
        if src.lang != "python" or src.path.endswith(".ipynb"):
            continue
        try:
            blocks = cc_visit(src.text)
        except Exception:  # radon raises on code it cannot parse
            continue
        for block in blocks:
            values.append(block.complexity)
            if block.complexity > 10:
                findings.append({"tool": "Radon", "rule": "complexity", "file": src.path, "line": block.lineno,
                                 "severity": "medium" if block.complexity <= 20 else "high",
                                 "message": f"{block.name} has complexity {block.complexity} (over 10 is hard to test)"})
    return findings, (sum(values) / len(values) if values else 0.0), (max(values) if values else 0)


def _generic(sources) -> tuple[list[dict], int]:
    findings, secrets = [], 0
    for src in sources:
        if len(src.lines) > 600 and src.lang not in MARKUP:
            findings.append({"tool": "Size check", "rule": "long-file", "file": src.path, "line": 1,
                             "severity": "low", "message": f"File has {len(src.lines)} lines; consider splitting it"})
        for number, line in enumerate(src.lines, 1):
            if len(line) > 400:
                continue
            for label, pattern in SECRET_PATTERNS:
                match = pattern.search(line)
                if not match:
                    continue
                if label == "Hard-coded credential" and PLACEHOLDER.search(match.group(1)):
                    continue
                secrets += 1
                findings.append({"tool": "Secrets scan", "rule": "secret", "file": src.path, "line": number,
                                 "severity": "high", "message": f"{label} committed in source (value hidden)"})
                break
    return findings, secrets


def run(ctx, semgrep: bool = True) -> tuple[str, dict]:
    """semgrep=False skips Semgrep, which takes about 20 seconds even on a small project (used by the live review)."""
    root, sources = ctx.root, ctx.sources
    code = [s for s in sources if s.lang not in MARKUP]
    code_lines = sum(len(s.lines) for s in code)
    code_paths = {s.path for s in code}
    has_python = any(s.lang == "python" for s in code)
    python_share = sum(len(s.lines) for s in code if s.lang == "python") / code_lines if code_lines else 0
    tools, findings = ["Secrets scan", "Size check"], []
    if has_python:
        findings += _ruff(root)
        findings += _bandit(root)
        tools += ["Ruff", "Bandit", "Radon"]
    semgrep_findings, semgrep_ran = _semgrep(root) if semgrep else ([], False)
    if semgrep_ran:
        findings += semgrep_findings
        tools.append("Semgrep")
    complex_findings, avg_cc, max_cc = _complexity(sources)
    generic, secrets = _generic(sources)
    findings += complex_findings + generic
    order = {"high": 0, "medium": 1, "low": 2}
    findings.sort(key=lambda f: (order.get(f["severity"], 3), f["file"], f["line"]))
    counts = {level: sum(1 for f in findings if f["severity"] == level) for level in ("high", "medium", "low")}
    largest = max(code, key=lambda s: len(s.lines), default=None)
    facts = {
        "tools": tools,
        "code_files": len(code),
        "code_lines": code_lines,
        "python_share_pct": round(100 * python_share),
        "limited_tools": python_share < 0.5 and not semgrep_ran,
        "findings_total": len(findings),
        "counts": counts,
        "per_kloc": round(len(findings) / max(code_lines / 1000, 0.2), 1),
        "avg_complexity": round(avg_cc, 1),
        "max_complexity": max_cc,
        "secrets": secrets,
        "security_high": sum(1 for f in findings if f["severity"] == "high" and (
            f["tool"] == "Bandit" or (f["tool"] == "Semgrep" and f["file"] in code_paths))),  # not README or config hits
        "semgrep_ran": semgrep_ran,
        "largest_file": {"path": largest.path, "lines": len(largest.lines),
                         "share_pct": round(100 * len(largest.lines) / code_lines)} if largest and code_lines else None,
        "top_dirs": len({s.path.split("/")[0] for s in code if "/" in s.path}),
        "findings": findings[:120],
    }
    ctx.facts["review"] = facts
    proof = f"{len(findings)} findings · {counts['high']} high severity · {code_lines:,} lines in {len(code)} files"
    if secrets:
        proof += f" · {secrets} secrets in code"
    return proof, facts


def run_tests(ctx) -> tuple[str, dict]:
    root, sources = ctx.root, ctx.sources
    test_files = [s for s in sources if s.is_test]
    functions = sum(len(TEST_FUNC.findall(s.text)) for s in test_files)
    code_files = [s for s in sources if not s.is_test and s.lang not in MARKUP]
    ci = (root / ".github" / "workflows").is_dir() or (root / ".gitlab-ci.yml").is_file()
    facts = {
        "test_files": len(test_files),
        "test_functions": functions,
        "ratio": round(len(test_files) / max(len(code_files), 1), 2),
        "ci_configured": ci,
        "executed": False,
        "files": [s.path for s in test_files[:30]],
    }
    # Run the team's own tests, but only inside the sandbox. Without it, tests are counted and not run.
    kinds = {"python": "python", "javascript": "javascript", "typescript": "javascript", "java": "java", "kotlin": "java",
             "php": "php", "csharp": "dotnet"}
    languages = [lang for lang in ("python", "javascript", "java", "php", "dotnet") if any(kinds.get(s.lang) == lang for s in test_files)]
    if languages and sandbox.ready():
        facts["sandbox"] = sandbox.run_tests(root, str(ctx.sub.id), languages)
        facts["executed"] = bool(facts["sandbox"].get("executed"))
    elif test_files and sandbox.ready():
        facts["sandbox"] = {"executed": False, "note": "The sandbox runs Python, JavaScript, TypeScript, Java, Kotlin, PHP and .NET (C#) tests."}
    ctx.facts["tests"] = facts
    proof = f"{functions} test cases in {len(test_files)} files · CI {'configured' if ci else 'not configured'}"
    box = facts.get("sandbox")
    if box and box.get("executed"):
        proof += f" · ran in sandbox: {box['passed']} passed, {box['failed']} failed"
    elif box:
        proof += f" · not run: {box['note']}"
    else:
        proof += " · not executed"
    return proof, facts
