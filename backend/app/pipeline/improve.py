"""Turns the measured facts into a prioritised 'what to fix next' list with exact files and lines."""

ORDER = {"high": 0, "medium": 1, "low": 2}


def _where(findings: list[dict], limit: int = 6) -> list[str]:
    return [f"{f['file']}:{f.get('line', f.get('line_start', 1))}" for f in findings[:limit]]


def stack_of(structure: dict | None) -> list:
    """What a project is built with: its main languages, then the frameworks and services found in it."""
    structure = structure or {}
    out = [{"name": lang["name"], "kind": "language", "pct": lang.get("pct")}
           for lang in (structure.get("languages") or []) if (lang.get("pct") or 0) >= 5][:3]
    for layer in structure.get("layers") or []:
        if layer.get("key") != "testing":
            out += [{"name": item, "kind": layer.get("key")} for item in layer.get("items") or []]
    return out[:8]


def for_report(report: dict | None) -> dict | None:
    """Reports written before this list existed get it worked out from what they stored."""
    if not report or report.get("improvements") is not None:
        return report
    facts = dict(report, lead={"kept": (report.get("strengths") or []) + (report.get("weaknesses") or [])})
    for key in ("review", "tests", "repo", "plagiarism", "ai"):
        facts[key] = facts.get(key) or {}
    return dict(report, improvements=build(facts))


def build(facts: dict) -> list[dict]:
    review, tests, repo = facts.get("review", {}), facts.get("tests", {}), facts.get("repo", {})
    plagiarism, ai, lead = facts.get("plagiarism", {}), facts.get("ai", {}), facts.get("lead", {})
    findings = review.get("findings", [])
    items: list[dict] = []

    def add(area, priority, title, why, how, where=()):
        items.append({"area": area, "priority": priority, "title": title, "why": why, "how": how, "where": list(where)})

    secrets = [f for f in findings if f["tool"] == "Secrets scan"]
    if secrets:
        add("Security", "high", f"Remove {len(secrets)} secret(s) committed in the code",
            "Anyone who can read the repository can use these passwords or keys.",
            "Move them to environment variables or a .env file that is not committed, then change (rotate) each one.",
            _where(secrets))
    security = [f for f in findings if f["tool"] in ("Bandit", "Semgrep") and f["severity"] == "high"]
    for finding in security[:5]:
        add("Security", "high", finding["message"][:110], f"Reported by {finding['tool']} rule {finding['rule']}.",
            "Open the line shown, replace the unsafe call with the safe alternative named in the message, and re-run the review.",
            _where([finding]))
    medium_security = [f for f in findings if f["tool"] in ("Bandit", "Semgrep") and f["severity"] == "medium"]
    if medium_security:
        add("Security", "medium", f"Review {len(medium_security)} medium-severity security warnings",
            "Each is a pattern that is often exploitable when user input reaches it.",
            "Check whether user-controlled data can reach each line; validate or escape it where it can.",
            _where(medium_security))

    box = tests.get("sandbox") or {}
    if not tests.get("test_functions"):
        add("Testing", "high", "Add automated tests", "No test cases were found, so nothing proves the code works.",
            "Start with one test per main function for the normal case and one for bad input. Put them in a tests/ folder.")
    elif box.get("executed") and box.get("failed"):
        add("Testing", "high", f"Fix {box['failed']} failing test(s)", f"{box['passed']} passed and {box['failed']} failed in the sandbox.",
            "Run the tests locally, read the first failure, and fix the code or the outdated test.")
    elif box and not box.get("executed"):
        add("Testing", "medium", "Make the tests runnable on a clean machine", box.get("note", "The tests did not start in the sandbox."),
            "List every package the tests need in requirements.txt, package.json or pom.xml, do not depend on a running database, and keep the test run under five minutes.")
    if tests.get("test_functions") and not tests.get("ci_configured"):
        add("Testing", "low", "Run the tests automatically on every push", "No CI workflow was found.",
            "Add a GitHub Actions workflow that installs the project and runs the tests.")

    complex_items = [f for f in findings if f["tool"] == "Radon"]
    if complex_items:
        add("Code quality", "medium", f"Split {len(complex_items)} function(s) that are too complex",
            "Functions with complexity above 10 are hard to test and easy to break.",
            "Extract each branch or loop body into a small named function with one job.", _where(complex_items))
    long_files = [f for f in findings if f["rule"] == "long-file"]
    if long_files:
        add("Code quality", "low", f"Break up {len(long_files)} very long file(s)", "Files over 600 lines mix several responsibilities.",
            "Group related functions into separate modules.", _where(long_files))
    lint = [f for f in findings if f["tool"] == "Ruff"]
    if lint:
        add("Code quality", "medium" if any(f["severity"] == "high" for f in lint) else "low",
            f"Fix {len(lint)} bug-risk and style findings", "These include unused code, shadowed names and likely mistakes.",
            "Run Ruff locally (ruff check .) and fix the findings file by file.", _where(lint))
    if plagiarism.get("internal_duplication_pct", 0) >= 15:
        add("Code quality", "medium", f"Remove repeated code ({plagiarism['internal_duplication_pct']}% repeated blocks)",
            "Copy-pasted blocks must all be changed together, which causes bugs.",
            "Move the repeated block into one shared function and call it from each place.")

    if plagiarism.get("pct") and plagiarism["pct"] >= 25:
        add("Originality", "high", f"{plagiarism['pct']}% of the code matches another team's project",
            "A match this high will be examined by the faculty.",
            "Be ready to explain which parts are shared starter code and which you wrote; cite any borrowed code in the README.")
    if (ai.get("pct") or 0) >= 60:
        add("Originality", "medium", f"About {ai['pct']}% of the code looks AI-generated",
            "This is an estimate, but the interview will check that each member understands the code.",
            "Make sure every member can explain the files they committed, line by line.")

    for name in repo.get("members_without_commits", []):
        add("Teamwork", "high", f"No commits found from {name}", "Contribution is judged from Git history.",
            "Each member should commit their own work from their own GitHub account, with the email GitHub knows.")
    if repo.get("bulk_share_pct", 0) >= 50:
        add("Teamwork", "medium", f"{repo['bulk_share_pct']}% of the code arrived in very large single commits",
            "Large one-off commits hide how the work was done.", "Commit small, working steps as you go.")
    if repo.get("last_48h_share_pct", 0) >= 50:
        add("Teamwork", "low", f"{repo['last_48h_share_pct']}% of the code was added in the last 48 hours",
            "Work done at the last minute is rarely tested.", "Spread the work across the milestone.")

    for finding in [f for f in lead.get("kept", []) if f.get("kind") == "weakness"][:8]:
        add({"requirements": "Requirements", "documentation": "Documentation", "design": "Design",
             "implementation": "Code quality", "testing": "Testing"}.get(finding.get("criterion"), "Review"),
            "medium", finding.get("note", "")[:140], "Found by the AI reviewer and checked against the quoted code.",
            "Read the quoted lines and address the point made.", [f"{finding['file']}:{finding.get('line_start', 1)}"])

    items.sort(key=lambda i: ORDER[i["priority"]])
    return items[:30]
