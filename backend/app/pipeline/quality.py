"""The code quality checklist: every parameter that is measured, its target, and whether the project meets it.

Everything here is measured from the code as text or taken from the tools that already ran. Nothing is run.
The checklist explains the review in detail; it does not change the marks.
"""
import ast
import re
from pathlib import Path

from .files import MARKUP

BRACE_LANGS = {"javascript", "typescript", "java", "kotlin", "c", "cpp", "csharp", "go", "php", "swift", "rust", "dart"}
CONTROL = re.compile(r"^\s*(?:\}?\s*(?:else\s+)?(?:if|for|while|switch|catch|else|do|try|finally|synchronized|return|new)\b)")
HEADER = re.compile(r"\)\s*(?:throws\s+[\w.,\s]+|:\s*[\w<>\[\]?.,\s|]+|->\s*[\w<>\[\]?.,\s]+|=>)?\s*\{\s*$")
EMPTY_HANDLER = [
    re.compile(r"^\s*except\s*:\s*(?:pass\s*)?$", re.M),
    re.compile(r"^\s*except\s+[\w.,() ]+:\s*\n\s*pass\s*$", re.M),
    re.compile(r"catch\s*(?:\([^)]*\))?\s*\{\s*\}"),
]
DEBUG = {"javascript": re.compile(r"\bconsole\.(?:log|debug)\s*\("), "typescript": re.compile(r"\bconsole\.(?:log|debug)\s*\("),
         "java": re.compile(r"\bSystem\.(?:out|err)\.print|\.printStackTrace\s*\("), "kotlin": re.compile(r"\bprintln\s*\("),
         "php": re.compile(r"\bvar_dump\s*\(|\bprint_r\s*\(")}
TODO = re.compile(r"\b(?:TODO|FIXME|HACK|XXX)\b")
COMMENT = ("#", "//", "/*", "*", '"""', "'''", "<!--")
LINT_CONFIG = (".eslintrc", ".eslintrc.js", ".eslintrc.json", ".eslintrc.cjs", ".eslintrc.yml", "eslint.config.js",
               "eslint.config.mjs", ".prettierrc", ".prettierrc.json", "prettier.config.js", "ruff.toml", ".flake8",
               ".pylintrc", ".editorconfig", "checkstyle.xml", "biome.json", ".stylelintrc", "tslint.json")
JUNK_DIRS = ("node_modules", "__pycache__", "target", "venv", ".venv", ".idea", ".vscode", "dist", "build", ".gradle")


PLACEHOLDER_TEXT = re.compile(r"lorem ipsum|coming soon|under construction|not (?:yet )?implemented|to be implemented|"
                              r"work in progress|yet to implement|implement (?:this|later|here)", re.I)
NOT_DONE = re.compile(r"NotImplemented|UnsupportedOperation|not (?:yet )?implemented|TODO", re.I)


def _python_stub(node) -> bool:
    """A function whose body is only pass, ... or raise NotImplementedError (a docstring does not count as logic)."""
    if any(word in ast.dump(d) for d in node.decorator_list for word in ("abstractmethod", "overload")):  # declarations, not unfinished work
        return False
    body = [n for n in node.body if not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str))]
    if not body:
        return True
    if len(body) > 1:
        return False
    only = body[0]
    return (isinstance(only, ast.Pass) or (isinstance(only, ast.Expr) and isinstance(only.value, ast.Constant) and only.value.value is Ellipsis)
            or (isinstance(only, ast.Raise) and "NotImplemented" in ast.dump(only)))


def _python_functions(text: str) -> list[tuple[str, int, int, int, bool]]:
    """(name, length in lines, deepest nesting, first line, is a stub) for each function."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError):
        return []
    nest = (ast.If, ast.For, ast.AsyncFor, ast.While, ast.With, ast.AsyncWith, ast.Try, ast.Match)

    def depth(node, level=0):
        deepest = level
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            deepest = max(deepest, depth(child, level + 1 if isinstance(child, nest) else level))
        return deepest

    out = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            out.append((node.name, (node.end_lineno or node.lineno) - node.lineno + 1, depth(node), node.lineno, _python_stub(node)))
    return out


def _brace_stub(body: list[str]) -> bool:
    """Empty, only comments, or a single statement that says the work is not done."""
    code = [x.strip() for x in body if x.strip() and not x.strip().startswith(("//", "/*", "*", "#"))]
    if not code:
        return True
    return len(code) == 1 and bool(NOT_DONE.search(code[0])) and code[0].startswith(("throw", "return", "console.", "System.", "alert", "die", "echo", "print"))


def _brace_functions(lines: list[str]) -> list[tuple[str, int, int, int, bool]]:
    """An estimate for languages with braces: a function starts on a line that ends `) {` and is not a control line."""
    out, index = [], 0
    while index < len(lines):
        line = lines[index]
        if len(line) < 400 and HEADER.search(line) and not CONTROL.match(line):
            name = (re.findall(r"([A-Za-z_$][\w$]*)\s*(?:=\s*(?:async\s*)?)?\(", line) or ["function"])[0]
            level, deepest, end = 0, 0, index
            for end in range(index, min(index + 1500, len(lines))):
                text = lines[end]
                level += text.count("{") - text.count("}")
                deepest = max(deepest, level)
                if level <= 0:
                    break
            out.append((name, end - index + 1, max(deepest - 1, 0), index + 1, _brace_stub(lines[index + 1:end])))
        index += 1
    return out


def _item(name, measured, target, status, tool, why, where=None):
    return {"name": name, "measured": measured, "target": target, "status": status, "tool": tool, "why": why,
            "where": where}


def _grade(value, good, warn, lower_is_better=True):
    if value is None:
        return "na"
    if lower_is_better:
        return "ok" if value <= good else "warn" if value <= warn else "bad"
    return "ok" if value >= good else "warn" if value >= warn else "bad"


def build(ctx, facts: dict) -> dict:
    root: Path = ctx.root
    review, tests = facts.get("review") or {}, facts.get("tests") or {}
    plagiarism, sonar = facts.get("plagiarism") or {}, facts.get("sonar") or {}
    structure = facts.get("structure") or {}
    code = [s for s in ctx.sources if s.lang not in MARKUP and not s.is_test]
    lines_total = sum(len(s.lines) for s in code) or 1
    findings = review.get("findings") or []
    rule_count = lambda *prefix: sum(1 for f in findings if f["tool"] == "Ruff" and f["rule"].startswith(prefix))  # noqa: E731
    has_python = "Ruff" in (review.get("tools") or [])
    python_only = "Python only"

    functions, long_lines, comments, handlers, debug, todos, blanks, placeholders = [], 0, 0, 0, 0, 0, 0, []
    for src in code:
        found = _python_functions(src.text) if src.lang == "python" and not src.path.endswith(".ipynb") else \
            _brace_functions(src.lines) if src.lang in BRACE_LANGS else []
        functions += [(src.path, *f) for f in found]
        pattern = DEBUG.get(src.lang)
        for line in src.lines:
            stripped = line.strip()
            blanks += not stripped
            long_lines += len(line) > 120
            comments += stripped.startswith(COMMENT)
            todos += bool(TODO.search(line)) if len(line) < 400 else 0
            debug += bool(pattern and len(line) < 400 and pattern.search(line))
        handlers += sum(len(p.findall(src.text)) for p in EMPTY_HANDLER)
    for src in ctx.sources:
        if src.is_test or len(placeholders) >= 20:
            continue
        for number, line in enumerate(src.lines, 1):
            if len(line) < 300 and PLACEHOLDER_TEXT.search(line):
                placeholders.append({"file": src.path, "line": number, "text": line.strip()[:120]})
                if len(placeholders) >= 20:
                    break
    stubs = [{"file": f[0], "name": f[1], "line": f[4]} for f in functions if f[5]]
    done = len(functions) - len(stubs)
    done_pct = round(100 * done / len(functions)) if functions else None
    logic_lines = lines_total - comments - blanks
    longest = max(functions, key=lambda f: f[2], default=None)
    deepest = max(functions, key=lambda f: f[3], default=None)
    over_50 = sum(1 for f in functions if f[2] > 50)
    big_files = [s for s in code if len(s.lines) > 600]
    comment_pct = round(100 * comments / lines_total, 1)
    long_pct = round(100 * long_lines / lines_total, 1)

    def exists(*names):
        return any((root / name).exists() for name in names)

    readme = next((p for p in root.glob("*") if p.is_file() and p.name.lower().startswith("readme")), None)
    try:
        readme_lines = len(readme.read_text(encoding="utf-8", errors="replace").splitlines()) if readme else 0
    except OSError:
        readme_lines = 0
    pyproject = ""
    try:
        pyproject = (root / "pyproject.toml").read_text(encoding="utf-8", errors="replace")
    except OSError:
        pass
    lint_set = exists(*LINT_CONFIG) or any(k in pyproject for k in ("[tool.ruff", "[tool.black", "[tool.pylint", "[tool.flake8"))
    junk = [name for name in JUNK_DIRS if (root / name).is_dir()]
    try:
        for child in root.iterdir():
            if child.is_dir() and not child.name.startswith("."):
                junk += [f"{child.name}/{name}" for name in ("node_modules", "__pycache__", "target", "venv") if (child / name).is_dir()]
    except OSError:
        pass
    env_file = exists(".env")
    lock = exists("package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock", "Pipfile.lock", "uv.lock", "gradle.lockfile")
    manifests = structure.get("manifests") or []
    box = tests.get("sandbox") or {}
    medium_security = sum(1 for f in findings if f["tool"] in ("Bandit", "Semgrep") and f["severity"] == "medium")
    dup = sonar.get("duplication_pct") if sonar.get("ran") else plagiarism.get("internal_duplication_pct")

    groups = [
        ("Completeness", "How much of the code that was started is actually finished?", [
            _item("Functions with real logic", f"{done} of {len(functions)} ({done_pct}%)" if functions else None, "All of them",
                  ("ok" if not stubs else "warn" if done_pct >= 90 else "bad") if functions else "na", "Function scan (estimate)",
                  "A function counts as implemented when its body does something."),
            _item("Functions not yet implemented (empty or placeholder body)", len(stubs) if functions else None, "0",
                  _grade(len(stubs), 0, 3) if functions else "na", "Function scan (estimate)",
                  "Empty bodies, pass, or 'not implemented' errors: the feature was declared but not written.",
                  ", ".join(f"{x['name']} ({x['file']}:{x['line']})" for x in stubs[:3]) or None),
            _item("Lines that carry logic", f"{logic_lines:,} of {lines_total:,}", "—", "na", "Line scan",
                  f"The rest is {comments:,} comment lines and {blanks:,} blank lines."),
            _item("Placeholder text ('coming soon', 'lorem ipsum', 'not implemented')", len(placeholders), "0",
                  _grade(len(placeholders), 0, 3), "Pattern check", "Shows pages or branches that were left unfinished.",
                  ", ".join(f"{x['file']}:{x['line']}" for x in placeholders[:3]) or None),
            _item("Unfinished notes (TODO, FIXME)", todos, "3 or fewer", _grade(todos, 3, 10), "Pattern check",
                  "Each note is work that was not finished."),
        ]),
        ("Reliability", "Will the code do the right thing?", [
            _item("Tool findings per 1,000 lines", review.get("per_kloc"), "5 or fewer",
                  _grade(review.get("per_kloc"), 5, 15), ", ".join(review.get("tools") or []) or "—",
                  "A high rate means many small defects that add up to bugs."),
            _item("Code that cannot be parsed (syntax errors)", rule_count("E9") if has_python else None, "0",
                  _grade(rule_count("E9"), 0, 0) if has_python else "na", "Ruff" if has_python else python_only,
                  "A file with a syntax error cannot run at all."),
            _item("Likely bugs (undefined names, wrong comparisons, risky defaults)", rule_count("F8", "B") if has_python else None,
                  "0", _grade(rule_count("F8", "B"), 0, 5) if has_python else "na", "Ruff" if has_python else python_only,
                  "These patterns usually fail when the code is used in a new way."),
            _item("Errors that are silently ignored (empty catch / bare except)", handlers, "0", _grade(handlers, 0, 3),
                  "Pattern check", "A swallowed error hides the real cause of a failure."),
            *([_item("Bugs reported by SonarQube", sonar.get("bugs"), "0", _grade(sonar.get("bugs"), 0, 5), "SonarQube",
                     f"Reliability rating {sonar.get('reliability')}.")] if sonar.get("ran") else []),
        ]),
        ("Maintainability", "Can another developer change the code safely?", [
            _item("Average function complexity", review.get("avg_complexity") if has_python else None, "10 or less (McCabe)",
                  _grade(review.get("avg_complexity"), 10, 15) if has_python else "na", "Radon" if has_python else python_only,
                  "Complexity counts the paths through a function; each path needs a test."),
            _item("Most complex function", review.get("max_complexity") if has_python else None, "10 or less; over 20 is risky",
                  _grade(review.get("max_complexity"), 10, 20) if has_python else "na", "Radon" if has_python else python_only,
                  "One very complex function is where bugs collect."),
            _item("Longest function", f"{longest[2]} lines" if longest else None, "50 lines or fewer",
                  _grade(longest[2], 50, 100) if longest else "na", "Function scan (estimate)",
                  "Long functions do several jobs at once and are hard to test.",
                  f"{longest[1]} in {longest[0]}" if longest else None),
            _item("Functions longer than 50 lines", over_50 if functions else None, "0",
                  _grade(over_50, 0, 3) if functions else "na", "Function scan (estimate)",
                  f"{len(functions)} functions were measured."),
            _item("Deepest nesting inside a function", f"{deepest[3]} levels" if deepest else None, "4 levels or fewer",
                  _grade(deepest[3], 4, 6) if deepest else "na", "Function scan (estimate)",
                  "Deeply nested if/for blocks are hard to follow.", f"{deepest[1]} in {deepest[0]}" if deepest else None),
            _item("Files longer than 600 lines", len(big_files), "0", _grade(len(big_files), 0, 2), "Size check",
                  "Very large files mix unrelated responsibilities.", ", ".join(s.path for s in big_files[:3]) or None),
            _item("Repeated (copy-pasted) code", f"{dup}%" if dup is not None else None, "5% or less",
                  _grade(dup, 5, 15), "SonarQube" if sonar.get("ran") else "Fingerprint matcher",
                  "Repeated code must be fixed in several places every time."),
            *([_item("Code smells reported by SonarQube", sonar.get("code_smells"), "Maintainability rating A",
                     "ok" if sonar.get("maintainability") == "A" else "warn" if sonar.get("maintainability") in ("B", "C") else "bad",
                     "SonarQube", f"Maintainability rating {sonar.get('maintainability')}.")] if sonar.get("ran") else []),
        ]),
        ("Readability", "Is the code easy to read?", [
            _item("Comment lines", f"{comment_pct}%", "5% or more of the code", _grade(comment_pct, 5, 2, lower_is_better=False),
                  "Line scan", "Comments explain why the code is written the way it is."),
            _item("Lines longer than 120 characters", f"{long_pct}%", "2% or less", _grade(long_pct, 2, 10), "Line scan",
                  "Very long lines need sideways scrolling and hide logic."),
            _item("Naming rule breaks (PEP 8)", rule_count("N") if has_python else None, "0",
                  _grade(rule_count("N"), 0, 10) if has_python else "na", "Ruff" if has_python else python_only,
                  "Consistent names make the code predictable."),
            _item("Unused imports and variables", rule_count("F401", "F841", "F811") if has_python else None, "0",
                  _grade(rule_count("F401", "F841", "F811"), 0, 5) if has_python else "na", "Ruff" if has_python else python_only,
                  "Dead code misleads the reader."),
            _item("Leftover debug output (console.log, System.out.println)", debug, "5 or fewer", _grade(debug, 5, 25),
                  "Pattern check", "Debug prints should be removed or replaced with logging."),
        ]),
        ("Security", "Could the code be misused?", [
            _item("Passwords or keys written in the code", review.get("secrets"), "0", _grade(review.get("secrets"), 0, 0),
                  "Secrets scan", "Anyone who can read the repository can use them."),
            _item("High-severity security findings", review.get("security_high"), "0", _grade(review.get("security_high"), 0, 0),
                  "Bandit, Semgrep", "Patterns such as SQL injection or running shell commands from user input."),
            _item("Medium-severity security findings", medium_security, "3 or fewer", _grade(medium_security, 3, 10),
                  "Bandit, Semgrep", "Often exploitable when user input reaches the line."),
            _item("A .env file committed to the repository", "Yes" if env_file else "No", "No", "bad" if env_file else "ok",
                  "File check", "Environment files usually hold real passwords and keys."),
            *([_item("Vulnerabilities reported by SonarQube", sonar.get("vulnerabilities"), "0",
                     _grade(sonar.get("vulnerabilities"), 0, 2), "SonarQube", f"Security rating {sonar.get('security')}.")]
              if sonar.get("ran") else []),
        ]),
        ("Testing", "Is there proof that the code works?", [
            _item("Automated test cases", tests.get("test_functions", 0), "15 or more",
                  _grade(tests.get("test_functions", 0), 15, 1, lower_is_better=False), "Test detector",
                  "Tests are the only repeatable proof that a feature works."),
            _item("Tests that pass in the sandbox", f"{box['pass_pct']}%" if box.get("executed") else None, "90% or more",
                  _grade(box.get("pass_pct"), 90, 50, lower_is_better=False) if box.get("executed") else "na", "Docker sandbox",
                  box.get("note") or "Tests are run on a clean machine with no open internet."),
            _item("Test files for each code file", tests.get("ratio"), "0.2 or more",
                  _grade(tests.get("ratio"), 0.2, 0.05, lower_is_better=False), "Test detector",
                  "Shows how much of the code has any test at all."),
            _item("Tests run automatically on every push (CI)", "Yes" if tests.get("ci_configured") else "No", "Yes",
                  "ok" if tests.get("ci_configured") else "warn", "File check", "CI catches a broken change before it is merged."),
        ]),
        ("Project hygiene", "Is the repository set up the way a team would expect?", [
            _item("README", f"{readme_lines} lines" if readme else "Missing", "30 lines or more",
                  "ok" if readme_lines >= 30 else "warn" if readme else "bad", "File check",
                  "The README tells a new person what the project does and how to run it."),
            _item(".gitignore file", "Yes" if exists(".gitignore") else "No", "Yes", "ok" if exists(".gitignore") else "warn",
                  "File check", "Keeps generated files and secrets out of the repository."),
            _item("Dependencies listed in a manifest", ", ".join(str(m.get("file", m)) if isinstance(m, dict) else str(m) for m in manifests[:4]) or "None found",
                  "Yes", "ok" if manifests else "warn", "Structure mapper", "Without it nobody else can install the project."),
            _item("Dependency versions locked", "Yes" if lock else "No", "Yes", "ok" if lock else "warn", "File check",
                  "A lock file makes every install use the same versions."),
            _item("Linter or formatter configured", "Yes" if lint_set else "No", "Yes", "ok" if lint_set else "warn",
                  "File check", "Shows the team agreed on a code style and checks it."),
            _item("Generated or dependency folders committed", ", ".join(junk[:4]) or "None", "None", "bad" if junk else "ok",
                  "File check", "Folders such as node_modules do not belong in the repository."),
            _item("Largest file's share of all code", f"{review['largest_file']['share_pct']}%" if review.get("largest_file") else None,
                  "40% or less", _grade(review["largest_file"]["share_pct"], 40, 70)
                  if review.get("largest_file") and review.get("code_files", 0) >= 4 else "na", "Size check",
                  "Most of the code in one file means the work was not split into modules.",
                  review["largest_file"]["path"] if review.get("largest_file") else None),
        ]),
    ]
    out_groups, met, partly, missed, skipped = [], 0, 0, 0, 0
    for title, question, items in groups:
        met += sum(1 for i in items if i["status"] == "ok")
        partly += sum(1 for i in items if i["status"] == "warn")
        missed += sum(1 for i in items if i["status"] == "bad")
        skipped += sum(1 for i in items if i["status"] == "na")
        out_groups.append({"title": title, "question": question, "items": items,
                           "met": sum(1 for i in items if i["status"] == "ok"),
                           "checked": sum(1 for i in items if i["status"] != "na")})
    checked = met + partly + missed
    return {"groups": out_groups, "met": met, "partly": partly, "missed": missed, "not_measured": skipped,
            "checked": checked, "met_pct": round(100 * (met + 0.5 * partly) / checked) if checked else 0,
            "functions_measured": len(functions),
            "completeness": {"functions": len(functions), "implemented": done, "implemented_pct": done_pct,
                             "not_implemented": stubs[:40], "not_implemented_count": len(stubs),
                             "lines": {"total": lines_total, "logic": logic_lines, "comments": comments, "blank": blanks},
                             "placeholders": placeholders, "todos": todos}}
