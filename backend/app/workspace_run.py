"""The Run button of the portal editor.

Three kinds of run, all inside the same locked sandboxes the assessment uses:
- run one file (Python, JavaScript, Java or PHP), with optional typed input, and show what it prints;
- run the project's tests;
- start the project and photograph its pages in a headless browser.

Each run works on a copy of the team's files, so students can keep editing while it runs. Packages listed in
requirements.txt, package.json or composer.json are installed through the registry proxy first; then the
container is cut off from every network before the student's code starts. A team has one run at a time, and the
server does a few at once; the rest wait in line.
"""
import shutil
import subprocess
import time
from pathlib import Path

from . import config, workspace
from .pipeline import apprun, database, sandbox
from .pipeline.files import load_sources
from .pipeline.sandbox import ANSI, IMAGES, PROXY_URL, _docker

RUN_SECONDS = config.WORKSPACE_RUN_SECONDS
OUTPUT_LIMIT = 200_000
LANGUAGE = {".py": "python", ".js": "javascript", ".mjs": "javascript", ".cjs": "javascript", ".java": "java",
            ".php": "php"}
LABEL = {"file": "Run file", "tests": "Run tests", "app": "Start app"}
TMPFS = {
    "python": ["/work:rw,exec,size=400m,uid=1000,gid=1000", "/home/runner:rw,exec,size=900m,uid=1000,gid=1000",
               "/tmp:rw,exec,size=200m,uid=1000,gid=1000"],
    "javascript": ["/work:rw,exec,size=900m,uid=1000,gid=1000", "/tmp:rw,exec,size=300m,uid=1000,gid=1000"],
    "java": ["/work:rw,exec,size=400m,uid=1000,gid=1000", "/home/runner:rw,exec,size=300m,uid=1000,gid=1000",
             "/tmp:rw,exec,size=300m,uid=1000,gid=1000"],
    "php": ["/work:rw,exec,size=600m,uid=1000,gid=1000", "/tmp:rw,exec,size=300m,uid=1000,gid=1000"],
}
# Fixed commands. The file, its folder and the Java class travel as environment values, never inside the command.
RUN = {
    "python": 'cd "/work/$RUN_DIR" && timeout -k 2 "$RUN_LIMIT" python -u "$RUN_FILE"',
    "javascript": 'cd "/work/$RUN_DIR" && timeout -k 2 "$RUN_LIMIT" node "$RUN_FILE"',
    "php": 'cd "/work/$RUN_DIR" && timeout -k 2 "$RUN_LIMIT" php "$RUN_FILE"',
    "java": ('cd "/work/$RUN_ROOT" && find . -name "*.java" | while IFS= read -r f; do '
             'grep -qE "org\\.junit|org\\.testng" "$f" || printf "\\"%s\\"\\n" "$f"; done > /tmp/srcs && '
             'javac -encoding UTF-8 -d /tmp/classes @/tmp/srcs && cd "/work/$RUN_DIR" && '
             'timeout -k 2 "$RUN_LIMIT" java -cp /tmp/classes "$RUN_MAIN"'),
}
ENV = {"python": {"HOME": "/home/runner", "PYTHONDONTWRITEBYTECODE": "1"}, "javascript": {"HOME": "/tmp"},
       "java": {"HOME": "/home/runner"}, "php": {"HOME": "/tmp"}}

DATA_IN_COPY_MB = 150  # data files up to this size in all go into the copy used for tests and Start app
DB_FILES = "\\( -name '*.db' -o -name '*.sqlite' -o -name '*.sqlite3' \\)"
# Data files are linked in read-only; database files among them are copied so the program can write to them.
LINK_DATA = ("if [ -d /data-files ]; then cp -rs /data-files/. /work/ && "
             f"find /work -type l {DB_FILES} -exec sh -c 'cp --remove-destination \"$(readlink \"$1\")\" \"$1\"' _ {{}} \\; ; fi; true")
CHANGED_DBS = ("cd /work && find . -type f " + DB_FILES + " -size -" + str(config.WORKSPACE_DATASET_MAX_MB) + "M | "
               "while IFS= read -r f; do f=${f#./}; "
               "sum=$(cksum < \"$f\"); "  # cksum is in every image; cmp is not
               "if [ -f \"/src/$f\" ] && [ \"$sum\" = \"$(cksum < \"/src/$f\")\" ]; then continue; fi; "
               "if [ -f \"/data-files/$f\" ] && [ \"$sum\" = \"$(cksum < \"/data-files/$f\")\" ]; then continue; fi; "
               "printf '%s\\n' \"$f\"; done | head -n 10")

class RunError(Exception):
    """A problem with a message that is safe to show to the student."""


def current(team_id: int) -> dict | None:
    from . import runqueue
    return runqueue.current(team_id)


def start(team_id: int, user, mode: str, path: str | None = None, stdin: str = "") -> dict:
    from . import runqueue
    return runqueue.enqueue(team_id, user, mode, path, stdin)


def validate(team_id: int, mode: str, path: str | None) -> tuple[str | None, str]:
    """Check a run request against the workspace. Returns the clean path and the sandboxes the run needs."""
    if mode not in LABEL:
        raise RunError("Choose what to run.")
    if not workspace.exists(team_id) or not workspace.files(team_id):
        raise RunError("The workspace is empty. Add a file first.")
    if mode == "file":
        path = workspace.clean_path(path or "")
        language = LANGUAGE.get(Path(path).suffix.lower())
        if not language:
            raise RunError("Only Python, JavaScript, Java and PHP files can be run on their own. "
                           "For a web page, use Start app.")
        if not (workspace.folder(team_id) / path).is_file():
            raise RunError("That file does not exist any more.")
        return path, language
    if mode == "tests":
        return None, ",".join(_languages(workspace.folder(team_id))) or "python"
    return None, "app"


def prepare(team_id: int, mode: str, code: Path, data: Path) -> tuple[bool, str]:
    """Copy the team's files for a run: code into one folder, data files into another. For tests and the app, data
    files are added to the code when they are small enough. Returns (data kept apart, a note for the student)."""
    has_data = workspace.export_split(team_id, code, data)
    if mode == "check":  # the checks read code; data files are left out
        shutil.rmtree(data, ignore_errors=True)
        return False, ""
    if mode != "file" and has_data:
        if workspace.datasets_size(team_id) <= DATA_IN_COPY_MB * 1024 * 1024:
            shutil.copytree(data, code, dirs_exist_ok=True)
            return False, ""
        return False, f"Data files over {DATA_IN_COPY_MB} MB in all are only available to Run file."
    return has_data, ""


def caps(refresh: bool = False) -> set[str]:
    """The sandboxes this machine can run. refresh asks Docker again, so images built while it runs are found."""
    found = set(sandbox.available(refresh))
    if found and apprun.ready(refresh):
        found.add("app")
    found.add("check")  # the live checks need only this backend's own tools, no Docker
    return found


def execute(job: dict, code: Path, data: Path | None, shots: Path, progress) -> tuple[bool, dict, list]:
    """Run one job on this machine, in Docker. Touches neither the workspace nor the database, so it works the same
    on the portal server and on a separate sandbox server. Returns (worked, what to show, changed database files)."""
    team_id, mode, path = int(job["team_id"]), job["mode"], job.get("path")
    saved: list[tuple[str, bytes]] = []
    try:
        if mode == "check":
            from .live_review import _tool_checks
            return True, {"checks": _tool_checks(team_id, code)}, []
        if mode == "file":
            ok, changes = _run_file(team_id, str(job["id"]), code, path, job.get("stdin") or "", data, progress, saved)
        elif mode == "tests":
            ok, changes = _run_tests(team_id, code)
        else:
            ok, changes = _start_app(team_id, code, shots, saved)
    except Exception as exc:  # the run must always end, whatever went wrong
        ok, changes = False, {"note": f"The run stopped unexpectedly: {str(exc)[:200]}"}
    return ok, changes, saved


def _deps_step(language: str, root: Path, run_dir: str) -> tuple[str, str, dict] | None:
    """The install step for a file's packages, if its folder or the workspace lists any."""
    for base in dict.fromkeys([run_dir, ""]):
        here = root / base
        if language == "python" and (here / "requirements.txt").is_file():
            return base, apprun.PIP.format(what="-r requirements.txt"), {
                "HOME": "/home/runner", "HTTPS_PROXY": PROXY_URL, "PIP_NO_CACHE_DIR": "1"}
        if language == "javascript" and (here / "package.json").is_file():
            script, _, env = apprun._npm_install(root, base)
            return base, script, env
        if language == "php" and (here / "composer.json").is_file():
            return base, sandbox.COMPOSER, sandbox.composer_env()
    return None


def _java_class(source: str, file_name: str) -> tuple[str, str]:
    """The class to run and how many folders up its source root is, from the file's package line."""
    import re
    match = re.search(r"^\s*package\s+([A-Za-z_][\w.]*)\s*;", source, re.M)
    package = match.group(1) if match else ""
    name = Path(file_name).stem
    return (f"{package}.{name}" if package else name), package


def keep_name(team_id: int) -> str:
    """The name under which a team's MySQL, PostgreSQL or MongoDB data is kept between runs."""
    return f"pa-wsdb-{int(team_id)}"


def _save_databases(box, saved: list) -> None:
    """Collect the database files the run changed (SQLite and similar), to be kept in the workspace."""
    code, listing = box.run(CHANGED_DBS, 60)
    for line in listing.splitlines()[:10] if code == 0 else []:
        try:
            path = workspace.clean_path(line.strip())
        except workspace.WorkspaceError:
            continue
        if any(part in workspace.GENERATED for part in path.split("/")):
            continue
        done = subprocess.run(["docker", "exec", "-e", f"F={path}", box.name, "sh", "-c", 'cat -- "/work/$F"'],
                              capture_output=True, timeout=300)
        if done.returncode == 0 and len(done.stdout) <= workspace.DATASET_MAX:
            saved.append((path, done.stdout))


def _run_file(team_id: int, run_id: str, root: Path, path: str, stdin: str, data: Path | None,
              progress, saved: list) -> tuple[bool, dict]:
    language = LANGUAGE[Path(path).suffix.lower()]
    if language not in sandbox.available():
        return False, {"note": f"The {sandbox.LABELS[language]} sandbox is not built on this server."}
    run_dir = Path(path).parent.as_posix().strip(".")
    env = {**ENV[language], "RUN_DIR": run_dir, "RUN_FILE": Path(path).name, "RUN_LIMIT": f"{RUN_SECONDS}s"}
    if language == "java":
        main, package = _java_class((root / path).read_text(encoding="utf-8", errors="replace"), path)
        depth = len(package.split(".")) if package else 0
        parts = run_dir.split("/") if run_dir else []
        if depth and parts[-depth:] != package.split("."):
            return False, {"note": f"{path} says it is in package {package}, but its folder does not match. "
                                   "Move it into the matching folders."}
        env.update(RUN_MAIN=main, RUN_ROOT="/".join(parts[:len(parts) - depth]), RUN_DIR=run_dir)
    if not sandbox._ensure_proxy():
        return False, {"note": "The sandbox network could not be started."}
    name = f"pa-ws-{team_id}-{run_id}"
    box = sandbox._Box(name, IMAGES[language], root, "1g", TMPFS[language],
                       read_only={str(data): "/data-files"} if data else None)
    if not box.ok:
        return False, {"note": "The sandbox container could not be started."}
    db = database.Sidecar(box.name, None)
    try:
        log = []
        box.run(sandbox.COPY, 120)
        if data:
            box.run(LINK_DATA, 120)
        db = database.attach(root, box.name, keep_name(team_id))
        if db.facts:
            log.append(f"{db.facts['kind']} database {db.facts['name']} " + (
                ("started" + (", kept from earlier runs" if not db.facts.get("fresh") else
                              f", loaded {', '.join(db.facts['loaded'])}" if db.facts["loaded"] else ", empty"))
                if db.ok else "could not be started") + ".")
            env.update(db.env)
        deps = _deps_step(language, root, run_dir)
        if deps:
            progress("Installing the packages your project lists.")
            folder, script, deps_env = deps
            code, output = box.run(script, 300, "/work/" + folder if folder else "/work", deps_env)
            if code != 0:
                return False, {"note": "Installing packages failed, so the file was not run.",
                               "output": output[-4000:]}
            log.append("Packages installed.")
        if not box.cut_network():
            return False, {"note": "The sandbox could not be cut off from the network, so the file was not run."}
        progress(f"Running {path}.")
        flags = [part for key, value in env.items() for part in ("-e", f"{key}={value}")]
        script = f"{{ {RUN[language]}; echo $? > /tmp/rc; }} 2>&1 | head -c {OUTPUT_LIMIT}"
        try:
            # Bytes, not text: on Windows text mode would turn each typed line ending into \r\n.
            done = subprocess.run(["docker", "exec", "-i", *flags, box.name, "sh", "-c", script],
                                  input=stdin.replace("\r\n", "\n").encode("utf-8"), capture_output=True,
                                  timeout=RUN_SECONDS + 120)
            output = ANSI.sub("", (done.stdout + done.stderr).decode("utf-8", errors="replace"))
        except subprocess.TimeoutExpired:
            return False, {"note": f"Stopped after {RUN_SECONDS} seconds (time limit)."}
        code_text = (_docker(["exec", box.name, "cat", "/tmp/rc"], 20) or subprocess.CompletedProcess([], 1, "")).stdout
        code = int(code_text.strip()) if code_text and code_text.strip().lstrip("-").isdigit() else None
        cut = len(output) >= OUTPUT_LIMIT
        if code == 124:
            note = f"Stopped after {RUN_SECONDS} seconds (time limit). A program that waits for input needs it typed in the input box first."
        elif code is None:
            note = "The program's output was too long and was cut off." if cut else "The program was stopped."
        elif code == 0:
            note = "Finished without errors."
        else:
            note = f"Ended with an error (exit code {code})."
        _save_databases(box, saved)
        if saved:
            log.append("Database files kept for the next run: " + ", ".join(p for p, _ in saved) + ".")
        return code == 0, {"note": note, "exit_code": code, "output": output, "cut": cut, "log": log}
    finally:
        db.close()
        box.close()


def _languages(root: Path) -> list[str]:
    found = {LANGUAGE.get(p.suffix.lower()) for p in root.rglob("*") if p.is_file()}
    langs = []
    if "python" in found:
        langs.append("python")
    if list(root.glob("**/package.json")):
        langs.append("javascript")
    if list(root.glob("**/pom.xml")) or list(root.glob("**/build.gradle*")):
        langs.append("java")
    if list(root.glob("**/composer.json")) or list(root.glob("**/phpunit.xml*")):
        langs.append("php")
    if sandbox.dotnet_files(root, (".sln", ".slnx", ".csproj")):
        langs.append("dotnet")
    return langs


def _run_tests(team_id: int, root: Path) -> tuple[bool, dict]:
    languages = _languages(root)
    if not languages:
        return False, {"note": "No tests were found. Add pytest tests, a package.json with a test script, a Maven or "
                               "Gradle project, PHPUnit tests, or a .NET test project."}
    result = sandbox.run_tests(root, f"ws{team_id}", languages)
    ran = result.get("passed", 0) + result.get("failed", 0)
    if not result.get("executed"):
        note = result.get("note") or "The tests could not be run."
    else:
        note = f"{result['passed']} passed and {result['failed']} failed, out of {ran} tests."
    return bool(result.get("executed")) and not result.get("failed"), {
        "note": note, "output": result.get("output_tail", ""), "result": {
            key: result.get(key) for key in ("passed", "failed", "errors", "skipped", "pass_pct", "partial", "runs")}}


SHOTS = apprun.SHOTS_DIR


def shots_folder(team_id: int) -> Path:
    return SHOTS / f"ws-{int(team_id)}"


def _start_app(team_id: int, root: Path, out: Path, saved: list) -> tuple[bool, dict]:
    if not apprun.ready():
        return False, {"note": "The browser sandbox that takes screenshots is not built on this server."}
    spec, why = apprun.plan(root, load_sources(root))
    if not spec:
        return False, {"note": why}
    if spec["language"] not in sandbox.available() or not sandbox._ensure_proxy():
        return False, {"note": "The sandbox for this kind of project is not available."}
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True, exist_ok=True)
    facts = apprun._start(root, f"pa-ws-{team_id}-app", spec, out, keep_name(team_id),
                          before_close=lambda box: _save_databases(box, saved))
    pages = [p for p in facts.get("pages", []) if p.get("file")]
    if facts.get("started"):
        note = f"{spec['kind']} started in {facts.get('start_seconds')} s. {len(pages)} screenshots taken."
    else:
        note = facts.get("note") or "The project could not be started."
    if saved:
        note += " Database files kept for the next run: " + ", ".join(p for p, _ in saved) + "."
    return bool(facts.get("started")), {"note": note, "output": facts.get("log_tail", ""),
                                        "result": {"kind": spec["kind"], "how": spec["how"], "pages": facts.get("pages", []),
                                                   "database": facts.get("database"), "stamp": int(time.time())}}


# ------------------------------------------------------------------ where the project runs

OTHER_LANGS = {".ts": "TypeScript", ".tsx": "TypeScript", ".c": "C", ".cpp": "C++", ".cs": "C#", ".go": "Go",
               ".rs": "Rust", ".kt": "Kotlin", ".dart": "Dart", ".rb": "Ruby", ".swift": "Swift"}


def where_it_runs(team_id: int) -> dict:
    """Which sandbox each kind of run uses for the team's current files, and what will be started for the app.
    Read only: nothing is run."""
    root = workspace.folder(team_id)
    if not root.is_dir() or not workspace.files(team_id):
        return {"rows": [], "notes": ["Nothing to run yet: load or upload your project first."]}
    from .pipeline.files import load_sources
    sources = load_sources(root)
    ready = sandbox.available()
    suffixes = {s.path.rsplit(".", 1)[-1].lower() for s in sources if "." in s.path}
    run_langs = sorted({LANGUAGE[f".{x}"] for x in suffixes if f".{x}" in LANGUAGE})
    rows, notes = [], []
    for lang in run_langs:
        rows.append({"what": f"Run a {sandbox.LABELS[lang]} file", "where": f"{sandbox.LABELS[lang]} sandbox",
                     "image": IMAGES[lang], "ready": lang in ready,
                     "how": f"one file at a time, up to {RUN_SECONDS} s, 1 GB memory, no internet"})
    test_langs = [lang for lang in _languages(root) if any(s.is_test for s in sources)]
    if any(s.is_test for s in sources):
        if test_langs:
            rows.append({"what": "Run tests", "where": ", ".join(f"{sandbox.LABELS[x]} sandbox" for x in test_langs),
                         "image": ", ".join(IMAGES[x] for x in test_langs), "ready": all(x in ready for x in test_langs),
                         "how": "pytest, npm test, Maven or Gradle, PHPUnit, dotnet test, as the project sets up"})
        else:
            notes.append("Test files were found, but no package file (requirements, package.json, pom.xml, composer.json, .csproj) "
                         "says how to run them.")
    try:
        spec, reason = apprun.plan(root, sources)
    except Exception:  # detection must never break the editor
        spec, reason = None, "The app could not be examined."
    if spec:
        rows.append({"what": "Start the app", "where": f"{spec['kind']} in the {sandbox.LABELS.get(spec['language'], spec['language'])} sandbox",
                     "image": spec["image"], "ready": spec["language"] in ready and apprun.ready(),
                     "how": f"{spec.get('how', '')}; then a browser takes screenshots"})
    else:
        notes.append(f"Start app: {reason or 'no web app was found to start.'}")
    db = database.detect(root)
    if db:
        rows.append({"what": "Database", "where": f"{db['label']} beside the program", "image": database.IMAGES[db["kind"]],
                     "ready": True, "how": f"database {db['name']}, loaded from the project's .sql files, kept between runs"})
    others = sorted({OTHER_LANGS[f".{x}"] for x in suffixes if f".{x}" in OTHER_LANGS})
    if others:
        notes.append(f"{', '.join(others)} files can't be run one at a time here; they run as part of the app or tests if the "
                     "project's build sets that up.")
    if not run_langs and not spec:
        notes.append("Nothing runnable yet: add a Python, JavaScript, Java or PHP file, or import your project.")
    notes.append("Programs have no internet. Packages are installed first, through the portal's package proxy.")
    return {"rows": rows, "notes": notes}
