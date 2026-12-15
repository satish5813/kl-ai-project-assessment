"""Runs a team's own tests (Python, JavaScript/TypeScript, Java/Kotlin, PHP, .NET/C#) inside locked-down Docker containers.

Student code is untrusted, so every container gets: a read-only file system, the project mounted read-only,
small in-memory work folders, no Linux capabilities, a non-root user, and limits on memory, CPU, process
count and time. It is ordinary Docker isolation (runc), not gVisor.

Network:
- Python tests run with no network at all (the image carries the common packages).
- JavaScript: packages are installed first with install scripts switched off, so no project code runs. The
  container is then cut off from the network before the tests start.
- Java and Kotlin (Maven or Gradle): the build tool downloads what it needs while it runs, so the container
  stays on the sandbox network for the whole run.
- PHP: Composer installs packages with its scripts and plugins switched off, then the container is cut off
  from the network before PHPUnit starts.
- .NET (C#): NuGet restores the packages first, then the container is cut off from the network before the
  project is built and `dotnet test` runs.
A project that uses MySQL, PostgreSQL or MongoDB gets an empty throwaway database beside it (see database.py).
The sandbox network has no route to the internet or to this machine. Its only way out is a proxy that opens
connections to the public package registries (npm, Maven Central, Gradle plugins, PyPI, Packagist, NuGet) and to nothing else.
"""
import json
import re
import shutil
import subprocess
import threading
from pathlib import Path

from .. import config
from . import database
from .files import SKIP_DIRS

IMAGES = {"python": "pa-sandbox-python:1", "javascript": "pa-sandbox-node:2", "java": "pa-sandbox-java:1",
          "php": "pa-sandbox-php:1", "dotnet": "pa-sandbox-dotnet:1"}
LABELS = {"python": "Python", "javascript": "JavaScript", "java": "Java", "php": "PHP", "dotnet": ".NET"}
# Names a project may use for its database server; each points back at the project's own container.
DB_HOSTS = ("db", "database", "mysql", "mariadb", "postgres", "postgresql", "mongo", "mongodb")
PROXY_IMAGE, PROXY, NETWORK = "pa-sandbox-proxy:5", "pa-sandbox-proxy", "pa-sandbox-net"
GRADLE_IMAGE = "pa-sandbox-gradle:1"
PROXY_URL = f"http://{PROXY}:3128"
IMAGE = IMAGES["python"]
TIME_LIMIT = config.SANDBOX_TEST_SECONDS
INSTALL_LIMIT, JS_LIMIT, JAVA_LIMIT = 300, config.SANDBOX_TEST_SECONDS, config.SANDBOX_TEST_SECONDS + 240
SUMMARY = re.compile(r"(\d+) (passed|failed|errors?|skipped|xfailed|xpassed)")
ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
HARDEN = ["--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--user", "1000:1000"]
JS_RUNNERS = ("vitest", "jest", "mocha")
_available: set[str] | None = None
_proxy_lock = threading.Lock()


def _docker(args: list[str], timeout: int = 60) -> subprocess.CompletedProcess | None:
    try:
        return subprocess.run(["docker", *args], capture_output=True, timeout=timeout,
                              encoding="utf-8", errors="replace")
    except (OSError, subprocess.TimeoutExpired):
        return None


def _has_image(image: str) -> bool:
    done = _docker(["image", "inspect", image, "--format", "{{.Id}}"], 20)
    return bool(done and done.returncode == 0)


def available(refresh: bool = False) -> set[str]:
    """The languages whose tests can be run now: Docker is running and the image is built."""
    global _available
    if _available is None or refresh:
        found: set[str] = set()
        if shutil.which("docker"):
            found = {lang for lang, image in IMAGES.items() if _has_image(image)}
            if found - {"python"} and not _has_image(PROXY_IMAGE):
                found &= {"python"}  # JavaScript and Java need the registry proxy
        _available = found
    return _available


def ready(refresh: bool = False) -> bool:
    return bool(available(refresh))


def _ensure_proxy() -> bool:
    """Start the registry proxy and the closed sandbox network if they are not already up."""
    with _proxy_lock:
        state = _docker(["inspect", "-f", "{{.State.Running}} {{.Config.Image}} {{json .NetworkSettings.Networks}}", PROXY], 20)
        if state and state.returncode == 0 and state.stdout.startswith(f"true {PROXY_IMAGE} ") and f'"{NETWORK}"' in state.stdout:
            return True
        net = _docker(["network", "inspect", NETWORK, "--format", "{{.Internal}}"], 20)
        if not net or net.returncode != 0:
            made = _docker(["network", "create", "--internal", NETWORK], 30)
            if not made or made.returncode != 0:
                return False
        elif net.stdout.strip() != "true":
            return False  # a network of this name exists but is not closed: refuse to use it
        _docker(["rm", "-f", PROXY], 30)
        started = _docker(["run", "-d", "--name", PROXY, "--restart", "unless-stopped", "--memory", "128m",
                           "--cpus", "0.5", "--pids-limit", "64", *HARDEN, PROXY_IMAGE], 60)
        if not started or started.returncode != 0:
            return False
        joined = _docker(["network", "connect", NETWORK, PROXY], 30)
        return bool(joined and joined.returncode == 0)


class _Box:
    """One long-lived container that commands are run in, removed at the end."""

    def __init__(self, name: str, image: str, root: Path, memory: str, tmpfs: list[str], read_only: dict | None = None):
        self.name = name
        _docker(["rm", "-f", name], 30)
        mounts = [part for spec in tmpfs for part in ("--tmpfs", spec)]
        mounts += [part for host, inside in (read_only or {}).items() for part in ("-v", f"{Path(host).resolve()}:{inside}:ro")]
        done = _docker(["run", "-d", "--rm", "--name", name, "--network", NETWORK, "--memory", memory,
                        "--memory-swap", memory, "--cpus", "2", "--pids-limit", "512", *HARDEN, *mounts,
                        *[part for host in DB_HOSTS for part in ("--add-host", f"{host}:127.0.0.1")],
                        "-v", f"{root.resolve()}:/src:ro", "-w", "/work", image, "sleep", "1800"], 90)
        self.ok = bool(done and done.returncode == 0)

    def run(self, script: str, timeout: int, workdir: str = "/work", env: dict | None = None) -> tuple[int, str]:
        """Returns (exit code, output). Exit code -1 means the time limit was reached."""
        flags = [part for key, value in (env or {}).items() for part in ("-e", f"{key}={value}")]
        done = _docker(["exec", "-w", workdir, *flags, self.name, "sh", "-c", script], timeout)
        if done is None:
            _docker(["kill", self.name], 30)
            return -1, ""
        return done.returncode, ANSI.sub("", (done.stdout or "") + (done.stderr or ""))

    def cut_network(self) -> bool:
        _docker(["network", "disconnect", "-f", NETWORK, self.name], 30)
        left = _docker(["inspect", "-f", "{{len .NetworkSettings.Networks}}", self.name], 20)
        return bool(left and left.returncode == 0 and left.stdout.strip() == "0")

    def close(self) -> None:
        _docker(["rm", "-f", self.name], 30)


COPY = "cp -r /src/. /work/ 2>/dev/null; rm -rf /work/.git; true"


def _result(language: str, folder: str, counts: dict | None = None, note: str = "", output: str = "") -> dict:
    counts = counts or {}
    out = {"language": LABELS[language], "folder": folder or ".", "executed": False,
           "passed": counts.get("passed", 0), "failed": counts.get("failed", 0),
           "errors": counts.get("errors", 0), "skipped": counts.get("skipped", 0),
           "note": note, "output_tail": output[-600:]}
    ran = out["passed"] + out["failed"]
    if counts and ran:
        out["executed"] = True
        out["pass_pct"] = round(100 * out["passed"] / ran)
        out["note"] = note or f"{out['passed']} passed, {out['failed']} failed"
    return out


def _find(root: Path, filename: str, depth: int = 3) -> list[Path]:
    """Folders that hold `filename`, nearest to the top first. Nothing inside dependency folders."""
    found, level = [], [root]
    for _ in range(depth + 1):
        following = []
        for folder in level:
            try:
                entries = sorted(folder.iterdir())
            except OSError:
                continue
            if any(e.name == filename and e.is_file() for e in entries):
                found.append(folder)
            following += [e for e in entries if e.is_dir() and not e.is_symlink() and e.name not in SKIP_DIRS]
        level = following
    return found


def _folder(root: Path, path: Path) -> str:
    return path.resolve().relative_to(root.resolve()).as_posix().strip(".")


def _safe(folder: str) -> bool:
    return not folder or all(part not in ("", ".", "..") for part in folder.split("/"))


# ---------------------------------------------------------------- Python

def run_python_tests(root: Path, name: str) -> dict:
    container = f"pa-sbx-{name}"
    script = (
        "cp -r /src/. /work/ 2>/dev/null; rm -rf /work/.git; cd /work; "
        "export PYTHONPATH=/work:/work/src PYTHONDONTWRITEBYTECODE=1 HOME=/tmp; "
        # pytest is interrupted a little before the limit, so it still prints how many tests passed up to then
        f"timeout -s INT {TIME_LIMIT}s python -m pytest -q -p no:cacheprovider --timeout=20 -o addopts='' --no-header -rN "
        "> /tmp/pytest.log 2>&1; echo EXIT:$? >> /tmp/pytest.log; tail -n 26 /tmp/pytest.log"
    )
    command = [
        "docker", "run", "--rm", "--name", container, "--network", "none", "--read-only",
        "--memory", "768m", "--memory-swap", "768m", "--cpus", "1", "--pids-limit", "128",
        "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--user", "1000:1000",
        "--tmpfs", "/work:rw,exec,size=300m,uid=1000,gid=1000", "--tmpfs", "/tmp:rw,size=64m,uid=1000,gid=1000",
        "-v", f"{root.resolve()}:/src:ro", "-w", "/work", IMAGE, "sh", "-c", script,
    ]
    try:
        done = subprocess.run(command, capture_output=True, timeout=TIME_LIMIT + 90, encoding="utf-8", errors="replace")
    except subprocess.TimeoutExpired:
        subprocess.run(["docker", "kill", container], capture_output=True, timeout=30, check=False)
        return {"executed": False, "note": f"Stopped after {TIME_LIMIT} seconds (time limit)."}
    except OSError:
        return {"executed": False, "note": "Docker could not be started."}
    output = (done.stdout or "")[-3000:]
    cut_short = "EXIT:124" in output or "KeyboardInterrupt" in output
    output = re.sub(r"\n?EXIT:\d+\s*$", "\n", output)
    counts = {"passed": 0, "failed": 0, "errors": 0, "skipped": 0}
    last = next((line for line in reversed(output.splitlines()) if SUMMARY.search(line) and " in " in line), "")
    for number, word in SUMMARY.findall(last):
        key = "errors" if word.startswith("error") else word
        if key in counts:
            counts[key] = int(number)
    ran = counts["passed"] + counts["failed"]
    if not last or (ran == 0 and counts["errors"]):
        missing = sorted(set(re.findall(r"No module named '([\w.]+)'", output)))[:6]
        note = ("Tests could not start: missing packages " + ", ".join(missing)) if missing else \
            "Tests could not start in the sandbox."
        return {"executed": False, "note": note, **counts, "output_tail": output[-600:]}
    note = last.strip(" =")
    if cut_short:
        note = (f"Stopped at the time limit of {TIME_LIMIT} seconds, so not every test was run. "
                f"Of the {ran} that ran, {counts['passed']} passed and {counts['failed']} failed.")
    return {"executed": True, "partial": cut_short, **counts, "pass_pct": round(100 * counts["passed"] / ran) if ran else 0,
            "note": note, "output_tail": output[-600:]}


# ---------------------------------------------------------------- JavaScript and TypeScript

def _js_command(package: dict) -> tuple[str | None, str]:
    """The fixed command that runs this package's tests, or (None, why not)."""
    script = str((package.get("scripts") or {}).get("test") or "")
    deps = {**(package.get("dependencies") or {}), **(package.get("devDependencies") or {})}
    if "ng test" in script or "karma" in script:
        return None, "These tests need a web browser, which the sandbox does not have."
    if script and "no test specified" not in script:
        if "react-scripts" in script or "craco" in script:
            return "npm test --silent -- --watchAll=false", ""
        return "npm test --silent", ""
    for runner in JS_RUNNERS:
        if runner in deps:
            return f"npx --no-install {runner}{' run' if runner == 'vitest' else ''}", ""
    return None, "No test command in package.json (add a \"test\" script)."


def _js_counts(output: str) -> dict | None:
    counts = {"passed": 0, "failed": 0, "errors": 0, "skipped": 0}
    lines = output.splitlines()
    line = next((x for x in reversed(lines) if re.match(r"\s*Tests:?\s+.*\d", x)), None)  # Jest and Vitest
    if line:
        for number, word in re.findall(r"(\d+) (passed|failed|skipped)", line):
            counts[word] = int(number)
        return counts
    mocha = {word: int(number) for number, word in re.findall(r"(\d+) (passing|failing|pending)\b", output)}
    if mocha:
        return {**counts, "passed": mocha.get("passing", 0), "failed": mocha.get("failing", 0),
                "skipped": mocha.get("pending", 0)}
    node = {word: int(number) for word, number in re.findall(r"^[#ℹ] (pass|fail|skipped) (\d+)\s*$", output, re.M)}
    if node:
        return {**counts, "passed": node.get("pass", 0), "failed": node.get("fail", 0), "skipped": node.get("skipped", 0)}
    return None


def _run_js_package(root: Path, name: str, folder: str, package: dict, command: str) -> dict:
    box = _Box(name, IMAGES["javascript"], root, "2500m", [
        "/work:rw,exec,size=900m,uid=1000,gid=1000", "/tmp:rw,exec,size=500m,uid=1000,gid=1000"])
    if not box.ok:
        return _result("javascript", folder, note="The sandbox container could not be started.")
    db = database.Sidecar(box.name, None)
    try:
        workdir = "/work/" + folder if folder else "/work"
        box.run(COPY, 120)
        db = database.attach(root, box.name)
        lock = (root / folder / "package-lock.json").is_file()
        install = ("rm -rf node_modules; " + ("npm ci" if lock else "npm install") +
                   " --ignore-scripts --no-audit --no-fund --loglevel=error > /tmp/install.log 2>&1; code=$?; "
                   "tail -n 15 /tmp/install.log; rm -rf /tmp/.npm; exit $code")
        code, output = box.run(install, INSTALL_LIMIT, workdir, {
            "HOME": "/tmp", "npm_config_proxy": PROXY_URL, "npm_config_https_proxy": PROXY_URL})
        if code == -1:
            return _result("javascript", folder, note=f"Installing packages took longer than {INSTALL_LIMIT} seconds.")
        if code != 0:
            return _result("javascript", folder, output=output,
                           note="Packages could not be installed from the npm registry (check package.json).")
        if not box.cut_network():
            return _result("javascript", folder, note="The sandbox could not be cut off from the network, so tests were not run.")
        code, output = box.run(command + " 2>&1 | tail -n 60", JS_LIMIT, workdir, {"HOME": "/tmp", "CI": "true", **db.env})
        if code == -1:
            return _result("javascript", folder, note=f"Stopped after {JS_LIMIT} seconds (time limit).")
        counts = _js_counts(output)
        if not counts or not (counts["passed"] + counts["failed"]):
            missing = sorted(set(re.findall(r"Cannot find (?:module|package) '([^']+)'", output)))[:4]
            note = ("Tests could not start: missing " + ", ".join(missing)) if missing else \
                "Tests could not start in the sandbox."
            return _result("javascript", folder, note=note, output=output)
        return _result("javascript", folder, counts, output=output)
    finally:
        db.close()
        box.close()


def run_javascript_tests(root: Path, name: str) -> list[dict]:
    runs, reasons = [], []
    for index, path in enumerate(_find(root, "package.json")):
        folder = _folder(root, path)
        try:
            package = json.loads((path / "package.json").read_text(encoding="utf-8", errors="replace"))
        except (OSError, ValueError):
            continue
        if not isinstance(package, dict) or not _safe(folder):
            continue
        command, why = _js_command(package)
        if not command:
            reasons.append((folder, why))
            continue
        runs.append(_run_js_package(root, f"pa-sbx-{name}-js{index}", folder, package, command))
        if len(runs) == 2:
            break
    if not runs:
        folder, why = reasons[0] if reasons else ("", "No package.json was found, so the tests cannot be started.")
        runs.append(_result("javascript", folder, note=why))
    return runs


# ---------------------------------------------------------------- Java (Maven)

MAVEN_TOTAL = re.compile(r"Tests run: (\d+), Failures: (\d+), Errors: (\d+), Skipped: (\d+)\s*$")


def _run_maven(root: Path, name: str, folder: str) -> dict:
    box = _Box(name, IMAGES["java"], root, "3g", [
        "/work:rw,exec,size=400m,uid=1000,gid=1000", "/home/runner:rw,exec,size=900m,uid=1000,gid=1000",
        "/tmp:rw,exec,size=200m,uid=1000,gid=1000"])
    if not box.ok:
        return _result("java", folder, note="The sandbox container could not be started.")
    db = database.Sidecar(box.name, None)
    try:
        box.run(COPY, 120)
        db = database.attach(root, box.name)
        script = ("mvn -B -ntp -Dmaven.repo.local=/home/runner/.m2/repository test > /tmp/mvn.log 2>&1; "
                  "grep -E 'Tests run:|<<<|COMPILATION ERROR|Could not resolve|Could not transfer|Non-resolvable|BUILD ' "
                  "/tmp/mvn.log | tail -n 60; echo ----; tail -n 25 /tmp/mvn.log")
        code, output = box.run(script, JAVA_LIMIT, "/work/" + folder if folder else "/work", {"HOME": "/home/runner", **db.env})
        if code == -1:
            return _result("java", folder, note=f"Stopped after {JAVA_LIMIT} seconds (time limit).")
        head, _, tail = output.partition("----")
        counts = {"passed": 0, "failed": 0, "errors": 0, "skipped": 0}
        total = 0
        for line in head.splitlines():
            match = MAVEN_TOTAL.search(line)  # module totals only: per-class lines end with the time and class
            if match:
                ran, failures, errors, skipped = map(int, match.groups())
                total += ran
                counts["failed"] += failures + errors
                counts["skipped"] += skipped
                counts["passed"] += ran - failures - errors - skipped
        if not total:
            if "COMPILATION ERROR" in head:
                note = "The project does not compile, so the tests could not run."
            elif re.search(r"Could not (resolve|transfer)|Non-resolvable", head):
                note = "Maven could not download what the build needs from Maven Central."
            elif "BUILD SUCCESS" in head:
                note = "Maven ran but found no tests to run."
            else:
                note = "Tests could not start in the sandbox."
            return _result("java", folder, note=note, output=tail)
        return _result("java", folder, counts, output=head.strip() if counts["failed"] else tail)
    finally:
        db.close()
        box.close()


SUITE = re.compile(r"<testsuite\b[^>]*>")
GRADLE_SETUP = (
    "mkdir -p \"$GRADLE_USER_HOME\" && printf '%s\\n' "
    f"'systemProp.https.proxyHost={PROXY}' 'systemProp.https.proxyPort=3128' "
    "'org.gradle.jvmargs=-Xmx768m' 'org.gradle.daemon=false' 'org.gradle.welcome=never' "
    "> \"$GRADLE_USER_HOME/gradle.properties\""
)


def _run_gradle(root: Path, name: str, folder: str) -> dict:
    if not _has_image(GRADLE_IMAGE):
        return _result("java", folder, note="The sandbox image for Gradle is not built.")
    box = _Box(name, GRADLE_IMAGE, root, "3g", [
        "/work:rw,exec,size=400m,uid=1000,gid=1000", "/home/runner:rw,exec,size=1100m,uid=1000,gid=1000",
        "/tmp:rw,exec,size=200m,uid=1000,gid=1000"])
    if not box.ok:
        return _result("java", folder, note="The sandbox container could not be started.")
    db = database.Sidecar(box.name, None)
    try:
        env = {"HOME": "/home/runner", "GRADLE_USER_HOME": "/home/runner/.gradle"}
        box.run(COPY, 120)
        db = database.attach(root, box.name)
        box.run(GRADLE_SETUP, 30, env=env)
        # The image's own Gradle is used, not the project's wrapper. Results are read from the JUnit report files.
        script = ("gradle --console=plain --continue test > /tmp/gradle.log 2>&1; "
                  "find . -path '*/build/test-results/*' -name 'TEST-*.xml' -exec head -c 800 {} \\; 2>/dev/null "
                  "| grep -o '<testsuite [^>]*>'; echo ----; "
                  "grep -E 'FAILED|error:|e: |What went wrong|Could not resolve|Could not GET|Could not find|"
                  "not found|BUILD ' /tmp/gradle.log | head -n 40; echo ----; tail -n 20 /tmp/gradle.log")
        code, output = box.run(script, JAVA_LIMIT, "/work/" + folder if folder else "/work", {**env, **db.env})
        if code == -1:
            return _result("java", folder, note=f"Stopped after {JAVA_LIMIT} seconds (time limit).")
        reports, _, rest = output.partition("----")
        signs, _, tail = rest.partition("----")
        counts = {"passed": 0, "failed": 0, "errors": 0, "skipped": 0}
        total = 0
        for suite in SUITE.findall(reports):
            number = {key: int(value) for key, value in re.findall(r'\b(tests|skipped|failures|errors)="(\d+)"', suite)}
            ran, bad, skipped = number.get("tests", 0), number.get("failures", 0) + number.get("errors", 0), number.get("skipped", 0)
            total += ran
            counts["failed"] += bad
            counts["skipped"] += skipped
            counts["passed"] += max(ran - bad - skipped, 0)
        if not total:
            if re.search(r"Compilation failed|compileJava FAILED|compileTestJava FAILED|compile\w*Kotlin FAILED", signs):
                note = "The project does not compile, so the tests could not run."
            elif re.search(r"Could not (resolve|GET|find)", signs):
                note = "Gradle could not download what the build needs from Maven Central or the Gradle plugin registry."
            elif "BUILD SUCCESSFUL" in signs:
                note = "Gradle ran but found no tests to run."
            else:
                note = "Tests could not start in the sandbox (the build may need a different Gradle version)."
            return _result("java", folder, note=note, output=signs.strip() or tail)
        return _result("java", folder, counts, output=signs.strip() if counts["failed"] else tail)
    finally:
        db.close()
        box.close()


def _uses_android(path: Path) -> bool:
    for name in ("build.gradle", "build.gradle.kts", "settings.gradle", "settings.gradle.kts", "app/build.gradle", "app/build.gradle.kts"):
        try:
            if "com.android" in (path / name).read_text(encoding="utf-8", errors="replace"):
                return True
        except OSError:
            continue
    return False


def _topmost(folders: list[Path]) -> list[Path]:
    return [p for p in folders if not any(other != p and other in p.parents for other in folders)]


def run_java_tests(root: Path, name: str) -> list[dict]:
    """Maven projects (pom.xml) and Gradle projects (build.gradle). Modules run as part of their parent."""
    poms = _topmost(_find(root, "pom.xml"))
    gradles = _topmost(sorted(set(_find(root, "settings.gradle") + _find(root, "settings.gradle.kts")
                                  + _find(root, "build.gradle") + _find(root, "build.gradle.kts"))))
    gradles = [g for g in gradles if g not in poms and not any(p in g.parents for p in poms)]
    builds = sorted([(p, "maven") for p in poms] + [(g, "gradle") for g in gradles], key=lambda b: len(b[0].parts))
    runs = []
    for index, (path, tool) in enumerate(builds[:2]):
        folder = _folder(root, path)
        if not _safe(folder):
            continue
        if tool == "maven":
            runs.append(_run_maven(root, f"pa-sbx-{name}-java{index}", folder))
        elif _uses_android(path):
            runs.append(_result("java", folder, note="Android projects need the Android SDK, which the sandbox does not have."))
        else:
            runs.append(_run_gradle(root, f"pa-sbx-{name}-java{index}", folder))
    if not runs:
        runs.append(_result("java", "", note="No pom.xml or build.gradle was found, so the tests cannot be started."))
    return runs


# ---------------------------------------------------------------- PHP (PHPUnit)

# Laravel reads its database settings from the .env file, not from the environment of the web server it starts, so
# the throwaway database's details are written into that file. Without a database, the default SQLite file is made.
LARAVEL_SETUP = (
    "if [ -f artisan ]; then [ -f .env ] || cp .env.example .env 2>/dev/null; touch .env; "
    "if [ -n \"$DB_CONNECTION\" ]; then "
    "sed -i -E '/^[# ]*DB_(CONNECTION|HOST|PORT|DATABASE|USERNAME|PASSWORD)=/d' .env; "
    "printf 'DB_CONNECTION=%s\\nDB_HOST=%s\\nDB_PORT=%s\\nDB_DATABASE=%s\\nDB_USERNAME=%s\\nDB_PASSWORD=\"%s\"\\n' "
    "\"$DB_CONNECTION\" \"$DB_HOST\" \"$DB_PORT\" \"$DB_DATABASE\" \"$DB_USERNAME\" \"$DB_PASSWORD\" >> .env; "
    "else mkdir -p database; touch database/database.sqlite; fi; "
    "php artisan key:generate --force >/dev/null 2>&1; fi; true")
# Composer refuses packages that have a known security advisory. The sandbox is thrown away after the run and the
# security review reports such problems separately, so an older project is still installed and shown running.
COMPOSER = ("composer config --global policy.advisories.block false >/dev/null 2>&1; "
            "composer config --global audit.block-insecure false >/dev/null 2>&1; "
            "composer install --no-scripts --no-plugins --no-interaction --prefer-dist --no-progress "
            "> /tmp/composer.log 2>&1; code=$?; tail -n 12 /tmp/composer.log; exit $code")


def composer_env() -> dict:
    return {"HOME": "/tmp", "COMPOSER_HOME": "/tmp/composer", "COMPOSER_ALLOW_SUPERUSER": "1", "COMPOSER_NO_AUDIT": "1", "COMPOSER_NO_SECURITY_BLOCKING": "1", "HTTPS_PROXY": PROXY_URL,
            "https_proxy": PROXY_URL, "HTTP_PROXY": PROXY_URL, "http_proxy": PROXY_URL}


def _php_counts(output: str) -> dict | None:
    counts = {"passed": 0, "failed": 0, "errors": 0, "skipped": 0}
    ok = re.search(r"OK \((\d+) tests?,", output)
    if ok:
        return {**counts, "passed": int(ok.group(1))}
    line = next((x for x in reversed(output.splitlines()) if re.match(r"\s*Tests: \d+", x)), None)
    if not line:
        return None
    number = {key.lower(): int(value) for key, value in re.findall(r"(Tests|Errors|Failures|Skipped|Incomplete|Risky): (\d+)", line)}
    bad = number.get("errors", 0) + number.get("failures", 0)
    skipped = number.get("skipped", 0) + number.get("incomplete", 0)
    return {**counts, "failed": bad, "skipped": skipped, "passed": max(number.get("tests", 0) - bad - skipped, 0)}


def _run_phpunit(root: Path, name: str, folder: str) -> dict:
    box = _Box(name, IMAGES["php"], root, "2500m", [
        "/work:rw,exec,size=900m,uid=1000,gid=1000", "/tmp:rw,exec,size=500m,uid=1000,gid=1000"])
    if not box.ok:
        return _result("php", folder, note="The sandbox container could not be started.")
    db = database.Sidecar(box.name, None)
    try:
        workdir = "/work/" + folder if folder else "/work"
        box.run(COPY, 120)
        db = database.attach(root, box.name)
        code, output = box.run(COMPOSER, INSTALL_LIMIT, workdir, composer_env())
        if code == -1:
            return _result("php", folder, note=f"Installing packages took longer than {INSTALL_LIMIT} seconds.")
        if code != 0:
            return _result("php", folder, output=output, note="Composer could not install the packages (check composer.json).")
        if not box.cut_network():
            return _result("php", folder, note="The sandbox could not be cut off from the network, so tests were not run.")
        env = {"HOME": "/tmp", "APP_ENV": "testing", **db.env}
        box.run(LARAVEL_SETUP, 60, workdir, env)
        code, output = box.run("if [ -x vendor/bin/phpunit ]; then vendor/bin/phpunit --colors=never 2>&1 | tail -n 40; "
                               "else echo NO_PHPUNIT; fi", JS_LIMIT, workdir, env)
        if code == -1:
            return _result("php", folder, note=f"Stopped after {JS_LIMIT} seconds (time limit).")
        if "NO_PHPUNIT" in output:
            return _result("php", folder, note="PHPUnit is not listed in composer.json (add it under require-dev).")
        counts = _php_counts(output)
        if not counts or not (counts["passed"] + counts["failed"]):
            return _result("php", folder, note="Tests could not start in the sandbox.", output=output)
        return _result("php", folder, counts, output=output)
    finally:
        db.close()
        box.close()


def run_php_tests(root: Path, name: str) -> list[dict]:
    runs = [_run_phpunit(root, f"pa-sbx-{name}-php{i}", _folder(root, p))
            for i, p in enumerate(_topmost(_find(root, "composer.json"))[:1]) if _safe(_folder(root, p))]
    return runs or [_result("php", "", note="No composer.json was found, so PHPUnit cannot be installed or started.")]


# ---------------------------------------------------------------- .NET (dotnet test)

DOTNET_TMPFS = ["/work:rw,exec,size=700m,uid=1000,gid=1000", "/home/runner:rw,exec,size=1500m,uid=1000,gid=1000",
                "/tmp:rw,exec,size=300m,uid=1000,gid=1000"]
# A global.json that pins an older SDK stops every dotnet command; the sandbox's SDK builds older targets anyway.
DOTNET_SDK_PIN = ("dotnet --version >/dev/null 2>&1 || find /work -maxdepth 4 -name global.json "
                  "-exec sh -c 'mv \"$1\" \"$1.off\"' _ {} \\; ; true")
# NuGet's audit can turn a package with a known advisory into a restore error. The sandbox is thrown away after the run
# and the security review reports such packages separately, so an older project is still built and shown running.
DOTNET_RESTORE = ("dotnet restore \"$DOTNET_TARGET\" -p:NuGetAudit=false > /tmp/restore.log 2>&1; code=$?; "
                  "grep -E 'error' /tmp/restore.log | tail -n 8; tail -n 6 /tmp/restore.log; exit $code")
# The classic runner prints "Passed!  - Failed: 0, Passed: 5, Skipped: 0, Total: 5" for each test project; the newer
# Microsoft.Testing.Platform runner ends with "total: 5 failed: 0 succeeded: 5 skipped: 0".
DOTNET_TOTAL = re.compile(r"(?:Passed|Failed)!\s*-\s*Failed:\s*(\d+),\s*Passed:\s*(\d+),\s*Skipped:\s*(\d+),\s*Total:\s*(\d+)")
DOTNET_MTP = re.compile(r"total:\s*(\d+)\s+failed:\s*(\d+)\s+succeeded:\s*(\d+)\s+skipped:\s*(\d+)", re.I)
TEST_SDKS = ("Microsoft.NET.Test.Sdk", "MSTest.Sdk", "TUnit", "xunit.v3")


def dotnet_env() -> dict:
    return {"HOME": "/home/runner", "HTTPS_PROXY": PROXY_URL, "https_proxy": PROXY_URL,
            "HTTP_PROXY": PROXY_URL, "http_proxy": PROXY_URL}


def dotnet_files(root: Path, suffixes: tuple[str, ...], depth: int = 4) -> list[Path]:
    """Solution or project files, nearest to the top first. Nothing inside dependency or build folders."""
    found, level = [], [root]
    for _ in range(depth + 1):
        following = []
        for folder in level:
            try:
                entries = sorted(folder.iterdir())
            except OSError:
                continue
            found += [e for e in entries if e.is_file() and e.suffix.lower() in suffixes]
            following += [e for e in entries if e.is_dir() and not e.is_symlink() and e.name not in SKIP_DIRS
                          and e.name not in ("bin", "obj")]
        level = following
    return found


def _dotnet_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")[:100_000]
    except OSError:
        return ""


def _dotnet_counts(output: str) -> dict | None:
    counts = {"passed": 0, "failed": 0, "errors": 0, "skipped": 0}
    rows = DOTNET_TOTAL.findall(output)
    for failed, passed, skipped, _ in rows:
        counts["failed"] += int(failed)
        counts["passed"] += int(passed)
        counts["skipped"] += int(skipped)
    if not rows:
        last = DOTNET_MTP.findall(output)
        if not last:
            return None
        total, failed, passed, skipped = map(int, last[-1])
        counts.update(failed=failed, passed=passed, skipped=skipped)
    return counts


def _run_dotnet(root: Path, name: str, target: Path) -> dict:
    folder, file = _folder(root, target.parent), target.name
    box = _Box(name, IMAGES["dotnet"], root, "3g", DOTNET_TMPFS)
    if not box.ok:
        return _result("dotnet", folder, note="The sandbox container could not be started.")
    db = database.Sidecar(box.name, None)
    try:
        workdir = "/work/" + folder if folder else "/work"
        box.run(COPY, 120)
        db = database.attach(root, box.name)
        box.run(DOTNET_SDK_PIN, 60, workdir, {"HOME": "/home/runner"})
        env = {"DOTNET_TARGET": file}
        code, output = box.run(DOTNET_RESTORE, INSTALL_LIMIT, workdir, {**dotnet_env(), **env})
        if code == -1:
            return _result("dotnet", folder, note=f"Restoring packages took longer than {INSTALL_LIMIT} seconds.")
        if code != 0:
            note = ("This .NET SDK cannot build the project's target framework." if "NETSDK1045" in output else
                    "NuGet could not restore the packages (check the .csproj files).")
            return _result("dotnet", folder, note=note, output=output)
        if not box.cut_network():
            return _result("dotnet", folder, note="The sandbox could not be cut off from the network, so tests were not run.")
        script = ("dotnet test \"$DOTNET_TARGET\" --no-restore --nologo > /tmp/test.log 2>&1; "
                  "grep -E 'Passed!|Failed!|total:|error CS|error MSB|error NETSDK|  Failed ' /tmp/test.log | tail -n 40; "
                  "echo ----; tail -n 25 /tmp/test.log")
        code, output = box.run(script, JAVA_LIMIT, workdir, {"HOME": "/home/runner", **env, **db.env})
        if code == -1:
            return _result("dotnet", folder, note=f"Stopped after {JAVA_LIMIT} seconds (time limit).")
        head, _, tail = output.partition("----")
        counts = _dotnet_counts(head)
        if not counts or not (counts["passed"] + counts["failed"]):
            if "error CS" in head:
                note = "The project does not compile, so the tests could not run."
            elif "NETSDK" in head:
                note = "This .NET SDK cannot build the project's target framework."
            else:
                note = "dotnet test ran but found no tests to run." if counts is not None else "Tests could not start in the sandbox."
            return _result("dotnet", folder, note=note, output=tail)
        return _result("dotnet", folder, counts, output=head.strip() if counts["failed"] else tail)
    finally:
        db.close()
        box.close()


def run_dotnet_tests(root: Path, name: str) -> list[dict]:
    """One solution (.sln or .slnx) runs all its test projects; without one, each test project runs on its own."""
    solutions = [p for p in dotnet_files(root, (".sln", ".slnx")) if _safe(_folder(root, p.parent))]
    if solutions:
        targets = solutions[:1]
    else:
        targets = [p for p in dotnet_files(root, (".csproj", ".fsproj", ".vbproj"))
                   if _safe(_folder(root, p.parent)) and any(sdk in _dotnet_text(p) for sdk in TEST_SDKS)][:3]
    runs = [_run_dotnet(root, f"pa-sbx-{name}-dotnet{i}", target) for i, target in enumerate(targets)]
    return runs or [_result("dotnet", "", note="No .NET test project was found (a .csproj that uses Microsoft.NET.Test.Sdk).")]


# ---------------------------------------------------------------- All languages

def run_tests(root: Path, name: str, languages: list[str]) -> dict:
    """Run the tests of each language in turn and add the results up."""
    have, runs = available(), []
    needs_proxy = [lang for lang in languages if lang != "python" and lang in have]
    proxy_up = _ensure_proxy() if needs_proxy else True
    for language in languages:
        if language not in have:
            runs.append(_result(language, "", note=f"The sandbox image for {LABELS[language]} is not built."))
        elif language == "python":
            first = run_python_tests(root, name)
            runs.append({"language": "Python", "folder": ".", "passed": 0, "failed": 0, "errors": 0, "skipped": 0, **first})
        elif not proxy_up:
            runs.append(_result(language, "", note="The sandbox network could not be started."))
        elif language == "javascript":
            runs += run_javascript_tests(root, name)
        elif language == "php":
            runs += run_php_tests(root, name)
        elif language == "dotnet":
            runs += run_dotnet_tests(root, name)
        else:
            runs += run_java_tests(root, name)
    done = [r for r in runs if r["executed"]]
    out = {key: sum(r.get(key, 0) for r in done) for key in ("passed", "failed", "errors", "skipped")}
    ran = out["passed"] + out["failed"]
    out["executed"] = bool(done)
    out["partial"] = any(r.get("partial") for r in done)
    out["pass_pct"] = round(100 * out["passed"] / ran) if ran else 0
    out["note"] = "; ".join(f"{r['language']}: {r['note']}" for r in runs if r.get("note"))
    worst = next((r for r in runs if r.get("failed")), None) or next((r for r in runs if not r["executed"]), None) or runs[0]
    out["output_tail"] = worst.get("output_tail", "")
    out["runs"] = [{k: v for k, v in r.items() if k != "output_tail"} for r in runs]
    return out
