"""Starts the team's project inside the sandbox and photographs it with a headless browser.

The project runs in the same kind of locked container as the tests (read-only, no privileges, limits on
memory, CPU and time) on the closed sandbox network, where the only way out is the package-registry proxy.
The browser runs in a second locked container that shares the project's network, so it can open the project
and nothing else, apart from well-known public style and script libraries that pages load.

What can be started: built web front ends (React, Vue, Angular, Vite, Next.js), Python web apps (Django,
Flask, FastAPI, Streamlit, Gradio), Node servers, Spring Boot (Maven or Gradle), PHP (plain or Laravel) and plain
HTML sites. One process is started. A project that uses MySQL, PostgreSQL or MongoDB gets an empty throwaway
database beside it (see database.py); other services, such as a second server of its own, are not provided.
"""
import json
import re
import shutil
import time
from pathlib import Path

from .. import config
from . import database, sandbox
from .agents import SkipStep
from .sandbox import GRADLE_IMAGE, HARDEN, IMAGES, PROXY_URL, _docker, _find, _folder, _has_image, _safe

BROWSER_IMAGE = "pa-sandbox-browser:1"
SHOTS_DIR = config.DATA_DIR / "shots"
SHOT_NAMES = ("home.jpg", "page1.jpg", "page2.jpg", "page3.jpg", "phone.jpg")
PORTS = "8080 3000 5000 8000 5173 4200 4173 8501 7860 8081 3001 5001 4000 8888 9000"
PROBE = f"for p in {PORTS}; do (echo > /dev/tcp/127.0.0.1/$p) 2>/dev/null && echo $p && exit 0; done; exit 1"
FRONT = ("next", "vite", "react-scripts", "@angular/core", "@vue/cli-service", "nuxt", "@sveltejs/kit", "parcel",
         "astro", "webpack", "react", "vue", "svelte")
NODE_TMPFS = ["/work:rw,exec,size=1100m,uid=1000,gid=1000", "/tmp:rw,exec,size=500m,uid=1000,gid=1000"]
HOME_TMPFS = ["/work:rw,exec,size=400m,uid=1000,gid=1000", "/home/runner:rw,exec,size=1200m,uid=1000,gid=1000",
              "/tmp:rw,exec,size=200m,uid=1000,gid=1000"]
PIP = ("python -m pip install --user --no-warn-script-location --disable-pip-version-check --only-binary :all: {what} "
       "> /tmp/pip.log 2>&1; tail -n 6 /tmp/pip.log")
MAVEN = "mvn -B -ntp -Dmaven.repo.local=/home/runner/.m2/repository"
MODULE = re.compile(r"^[A-Za-z_]\w*$")
_ready: bool | None = None


def ready(refresh: bool = False) -> bool:
    global _ready
    if _ready is None or refresh:
        _ready = bool(sandbox.available(refresh)) and _has_image(BROWSER_IMAGE)
    return _ready


def _packages(root: Path) -> list[tuple[str, dict]]:
    out = []
    for path in _find(root, "package.json"):
        try:
            data = json.loads((path / "package.json").read_text(encoding="utf-8", errors="replace"))
        except (OSError, ValueError):
            continue
        folder = _folder(root, path)
        if isinstance(data, dict) and _safe(folder):
            out.append((folder, data))
    return out


def _deps(package: dict) -> dict:
    return {**(package.get("dependencies") or {}), **(package.get("devDependencies") or {})}


def _text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")[:200_000]
    except OSError:
        return ""


def _npm_install(root: Path, folder: str) -> tuple[str, int, dict]:
    lock = (root / folder / "package-lock.json").is_file()
    script = ("rm -rf node_modules; " + ("npm ci" if lock else "npm install") +
              " --ignore-scripts --no-audit --no-fund --loglevel=error > /tmp/install.log 2>&1; code=$?; "
              "tail -n 12 /tmp/install.log; rm -rf /tmp/.npm; exit $code")
    return script, 300, {"HOME": "/tmp", "npm_config_proxy": PROXY_URL, "npm_config_https_proxy": PROXY_URL}


def plan(root: Path, sources: list) -> tuple[dict | None, str]:
    """Decide how to start the project. Every command is fixed here; names from the project travel as
    environment values or the working folder, never as part of a command."""
    packages = _packages(root)
    for path in _find(root, "artisan"):
        folder = _folder(root, path)
        if _safe(folder) and (path / "composer.json").is_file():
            env = {"HOME": "/tmp", "APP_ENV": "local", "APP_DEBUG": "true"}
            return {"kind": "Laravel app (PHP)", "image": IMAGES["php"], "language": "php", "folder": folder, "tmpfs": NODE_TMPFS,
                    "prepare": [("Install packages", sandbox.COMPOSER, 300, sandbox.composer_env(), True),
                                ("Set up Laravel", sandbox.LARAVEL_SETUP + "; php artisan migrate --force > /tmp/migrate.log 2>&1; true", 120, env, False)],
                    "start": "php artisan serve --host=0.0.0.0 --port=8080", "env": env, "wait": 60,
                    "how": "composer install (scripts off), artisan migrate, then artisan serve"}, ""
    fronts = [(f, p) for f, p in packages if (p.get("scripts") or {}).get("build") and any(d in _deps(p) for d in FRONT)]
    fronts.sort(key=lambda item: not re.search(r"front|client|web|ui", item[0], re.I))
    if fronts:
        folder, package = fronts[0]
        is_next = "next" in _deps(package)
        build_env = {"HOME": "/tmp", "CI": "false", "NODE_OPTIONS": "--max-old-space-size=1536", "NEXT_TELEMETRY_DISABLED": "1"}
        return {
            "kind": "Next.js app" if is_next else "Web front end", "image": IMAGES["javascript"], "language": "javascript",
            "folder": folder, "tmpfs": NODE_TMPFS,
            "prepare": [("Install packages", *_npm_install(root, folder), True),
                        ("Build", "npm run build > /tmp/build.log 2>&1; code=$?; tail -n 15 /tmp/build.log; exit $code", 300, build_env, True)],
            "start": "npx --no-install next start -p 8080" if is_next else "node /opt/serve.js",
            "env": {"HOME": "/tmp", "PORT": "8080"}, "wait": 90,
            "how": "npm install (install scripts off), npm run build, then " + ("next start" if is_next else "the built pages are served"),
        }, ""

    python = [s for s in sources if s.lang == "python" and not s.is_test and not s.path.endswith(".ipynb")]

    def python_plan(kind, folder, start, env, extra="", how=""):
        needs = (root / folder / "requirements.txt").is_file()
        prepare = []
        if needs:
            prepare.append(("Install packages", PIP.format(what="-r requirements.txt"), 300, None, False))
        if extra:
            prepare.append(("Install " + extra, PIP.format(what=extra), 240, None, False))
        pip_env = {"HOME": "/home/runner", "HTTPS_PROXY": PROXY_URL, "PIP_NO_CACHE_DIR": "1"}
        return {"kind": kind, "image": IMAGES["python"], "language": "python", "folder": folder, "tmpfs": HOME_TMPFS,
                "prepare": [(label, script, limit, pip_env, fatal) for label, script, limit, _, fatal in prepare],
                "start": start, "env": {"HOME": "/home/runner", "PYTHONUNBUFFERED": "1", "PYTHONDONTWRITEBYTECODE": "1",
                                        "PORT": "8080", **env},
                "wait": 90, "how": ("pip install -r requirements.txt, then " if needs else "") + how}, ""

    manage = [p for p in _find(root, "manage.py") if _safe(_folder(root, p))]
    if manage:
        return python_plan("Django app", _folder(root, manage[0]),
                           "python manage.py migrate --noinput; python manage.py runserver 0.0.0.0:8080 --noreload",
                           {}, how="manage.py migrate and runserver")

    def pick(pattern):
        hits = [s for s in python if re.search(pattern, s.text)]
        hits.sort(key=lambda s: (s.path.rsplit("/", 1)[-1] not in ("app.py", "main.py", "streamlit_app.py", "server.py"), s.path.count("/")))
        return hits[0] if hits else None

    def where(src):
        folder, _, name = src.path.rpartition("/")
        return (folder, name) if _safe(folder) and re.match(r"^[\w.\- ]+\.py$", name) else (None, None)

    for kind, pattern, extra in (("Streamlit app", r"^\s*import streamlit|^\s*from streamlit", "streamlit"),
                                 ("Gradio app", r"^\s*import gradio|^\s*from gradio", "gradio")):
        src = pick("(?m)" + pattern)
        folder, name = where(src) if src else (None, None)
        if name:
            start = ('python -m streamlit run "$APP_FILE" --server.port 8080 --server.address 0.0.0.0 --server.headless true '
                     "--browser.gatherUsageStats false") if extra == "streamlit" else 'python "$APP_FILE"'
            listed = extra in _text(root / folder / "requirements.txt").lower()
            return python_plan(kind, folder, start, {"APP_FILE": name, "GRADIO_SERVER_NAME": "0.0.0.0"},
                               "" if listed else extra, how=f"{extra} run {name}")
    src = pick(r"\bFastAPI\s*\(")
    if src:
        folder, name = where(src)
        variable = re.search(r"(?m)^(\w+)\s*(?::\s*FastAPI\s*)?=\s*FastAPI\s*\(", src.text)
        if name and variable and MODULE.match(name[:-3]):
            return python_plan("FastAPI app", folder, 'python -m uvicorn "$APP_TARGET" --host 0.0.0.0 --port 8080',
                               {"APP_TARGET": f"{name[:-3]}:{variable.group(1)}"}, "uvicorn", how=f"uvicorn {name[:-3]}:{variable.group(1)}")
    src = pick(r"\bFlask\s*\(")
    if src:
        folder, name = where(src)
        if name:
            runs_itself = bool(re.search(r"\.run\s*\(", src.text))
            start = 'python "$APP_FILE"' if runs_itself else 'python -m flask --app "$APP_FILE" run --host 0.0.0.0 --port 8080'
            return python_plan("Flask app", folder, start, {"APP_FILE": name}, how=("python " if runs_itself else "flask run ") + name)

    php = [s for s in sources if s.lang == "php" and not s.is_test]
    if php and len(php) >= sum(1 for s in sources if s.lang in ("javascript", "typescript") and not s.is_test) / 4:
        by_folder: dict[str, list[str]] = {}
        for src in php:
            folder, _, name = src.path.rpartition("/")
            by_folder.setdefault(folder, []).append(name.lower())
        homes = sorted((f for f, names in by_folder.items() if "index.php" in names and _safe(f)),
                       key=lambda f: (f.rsplit("/", 1)[-1] != "public", f.count("/") if f else -1))
        folder = homes[0] if homes else max((f for f in by_folder if _safe(f)), key=lambda f: len(by_folder[f]), default=None)
        if folder is not None:
            entry = "" if homes else next((n for n in ("home.php", "login.php", "main.php", "dashboard.php", "welcome.php")
                                           if n in by_folder[folder]), sorted(by_folder[folder])[0])
            if not homes and not re.match(r"^[\w.-]+\.php$", entry):
                entry = ""
            return {"kind": "PHP site", "image": IMAGES["php"], "language": "php", "folder": folder, "tmpfs": NODE_TMPFS,
                    "prepare": [], "start": "php -S 0.0.0.0:8080", "env": {"HOME": "/tmp"}, "wait": 30,
                    "path": "/" + entry, "how": "PHP's built-in web server" + (f", opening {entry}" if entry else "")}, ""

    for folder, package in packages:
        script = str((package.get("scripts") or {}).get("start") or "")
        entry = next((n for n in ("server.js", "index.js", "app.js", "src/server.js", "src/index.js", "src/app.js")
                      if (root / folder / n).is_file()), None)
        if (script and "react-scripts" not in script) or (entry and any(d in _deps(package) for d in ("express", "koa", "fastify", "hapi", "@nestjs/core"))):
            return {"kind": "Node server", "image": IMAGES["javascript"], "language": "javascript", "folder": folder,
                    "tmpfs": NODE_TMPFS, "prepare": [("Install packages", *_npm_install(root, folder), True)],
                    "start": "npm start" if script else 'node "$APP_FILE"',
                    "env": {"HOME": "/tmp", "PORT": "8080", "APP_FILE": entry or ""}, "wait": 90,
                    "how": "npm install (install scripts off), then " + ("npm start" if script else f"node {entry}")}, ""

    for path in _find(root, "pom.xml"):
        folder = _folder(root, path)
        if _safe(folder) and "spring-boot" in _text(path / "pom.xml"):
            return {"kind": "Spring Boot app (Maven)", "image": IMAGES["java"], "language": "java", "folder": folder,
                    "tmpfs": HOME_TMPFS, "prepare": [], "start": f"{MAVEN} -Dspring-boot.run.jvmArguments=-Xmx512m spring-boot:run",
                    "env": {"HOME": "/home/runner"}, "wait": 330, "how": "mvn spring-boot:run"}, ""
    for path in _find(root, "build.gradle") + _find(root, "build.gradle.kts"):
        folder = _folder(root, path)
        build = _text(path / "build.gradle") + _text(path / "build.gradle.kts")
        if _safe(folder) and "org.springframework.boot" in build and _has_image(GRADLE_IMAGE):
            env = {"HOME": "/home/runner", "GRADLE_USER_HOME": "/home/runner/.gradle"}
            return {"kind": "Spring Boot app (Gradle)", "image": GRADLE_IMAGE, "language": "java", "folder": folder,
                    "tmpfs": HOME_TMPFS, "prepare": [("Set up Gradle", sandbox.GRADLE_SETUP, 30, env, True)],
                    "start": "gradle --console=plain bootRun", "env": env, "wait": 330, "how": "gradle bootRun"}, ""

    for path in sandbox.dotnet_files(root, (".csproj",)):
        folder, text = _folder(root, path.parent), _text(path)
        if _safe(folder) and "Microsoft.NET.Sdk.Web" in text and not any(sdk in text for sdk in sandbox.TEST_SDKS):
            env = {"HOME": "/home/runner", "DOTNET_TARGET": path.name}
            # A web API has no home page; its Swagger or Scalar page shows what it offers.
            page = ("/swagger" if re.search(r"Swashbuckle|NSwag|FastEndpoints\.Swagger", text) else
                    "/scalar" if "Scalar.AspNetCore" in text else "/")
            return {"kind": "ASP.NET app (.NET)", "image": IMAGES["dotnet"], "language": "dotnet", "folder": folder, "path": page,
                    "tmpfs": sandbox.DOTNET_TMPFS,
                    "prepare": [("Check the .NET version", sandbox.DOTNET_SDK_PIN, 60, env, False),
                                ("Restore packages", sandbox.DOTNET_RESTORE, 300, {**sandbox.dotnet_env(), **env}, True)],
                    "start": 'dotnet run --no-restore --no-launch-profile --project "$DOTNET_TARGET"',
                    "env": {**env, "ASPNETCORE_URLS": "http://0.0.0.0:8080", "ASPNETCORE_ENVIRONMENT": "Development"},
                    "wait": 240, "how": "dotnet restore, then dotnet run"}, ""

    taken = {f for f, _ in packages}
    pages = [p for p in _find(root, "index.html", depth=2) if _safe(_folder(root, p))]
    pages.sort(key=lambda p: (_folder(root, p) in taken, len(p.parts)))
    if pages:
        return {"kind": "Website (plain HTML)", "image": IMAGES["javascript"], "language": "javascript",
                "folder": _folder(root, pages[0]), "tmpfs": NODE_TMPFS, "prepare": [], "start": "node /opt/serve.js",
                "env": {"HOME": "/tmp"}, "wait": 30, "how": "the HTML files are served as they are"}, ""
    return None, ("This project has no web page to open (for example a command-line program, a library, a notebook or "
                  "a mobile app), so there are no screenshots.")


def _start(root: Path, name: str, spec: dict, out: Path, keep_db: str | None = None, before_close=None) -> dict:
    facts = {"started": False, "kind": spec["kind"], "folder": spec["folder"] or ".", "how": spec["how"], "pages": []}
    box = sandbox._Box(name, spec["image"], root, "3g", spec["tmpfs"])
    if not box.ok:
        return {**facts, "note": "The sandbox container could not be started."}
    db = database.Sidecar(box.name, None)
    try:
        workdir = "/work/" + spec["folder"] if spec["folder"] else "/work"
        box.run(sandbox.COPY, 180)
        db = database.attach(root, box.name, keep_db)
        if db.facts:
            facts["database"] = db.facts
        for label, script, limit, env, fatal in spec["prepare"]:
            code, output = box.run(script, limit, workdir, {**(env or {}), **db.env})
            if code == -1:
                return {**facts, "note": f"{label} took longer than {limit} seconds.", "log_tail": ""}
            if code != 0 and fatal:
                return {**facts, "note": f"{label} failed, so the project could not be started.", "log_tail": output[-900:]}
        flags = [part for key, value in {**spec["env"], **db.env}.items() for part in ("-e", f"{key}={value}")]
        began = time.time()
        launched = _docker(["exec", "-d", "-w", workdir, *flags, box.name, "sh", "-c",
                            f"({spec['start']}) > /tmp/app.log 2>&1; echo $? > /tmp/app.exit"], 60)
        if not launched or launched.returncode != 0:
            return {**facts, "note": "The start command could not be run."}
        port = None
        while time.time() - began < spec["wait"]:
            time.sleep(2)
            probe = _docker(["exec", box.name, "bash", "-c", PROBE], 30)
            if probe and probe.returncode == 0 and probe.stdout.strip().isdigit():
                port = int(probe.stdout.strip())
                break
            if box.run("test -f /tmp/app.exit", 20)[0] == 0:
                break
        log_tail = box.run("tail -c 900 /tmp/app.log", 20)[1]
        if not port:
            stopped = box.run("test -f /tmp/app.exit", 20)[0] == 0
            hint = ""
            if re.search(r"ECONNREFUSED|Connection refused|Communications link failure|could not connect to server|"
                         r"MongoNetworkError|MongooseServerSelectionError|OperationalError|Access denied for user|"
                         r"JDBC|DataSource|redis", log_tail, re.I):
                hint = (" It could not reach its database even though one was provided; the sign-in details or the database "
                        "name in the code may differ from what was found." if db.ok else
                        " It looks for a database or another service, which the sandbox could not provide.")
            elif re.search(r"ModuleNotFoundError|No module named|Cannot find module", log_tail):
                hint = " A package it needs is not listed in its dependency file."
            return {**facts, "log_tail": log_tail,
                    "note": ("The project stopped right after starting." if stopped else
                             f"The project did not open a web port within {spec['wait']} seconds.") + hint}
        facts.update(started=True, port=port, start_seconds=round(time.time() - began), log_tail=log_tail)
        time.sleep(2)
        eye = f"{name}-eye"
        _docker(["rm", "-f", eye], 30)
        shot = _docker(["run", "--rm", "--name", eye, "--network", f"container:{box.name}", "--memory", "2g",
                        "--memory-swap", "2g", "--cpus", "2", "--pids-limit", "512", *HARDEN,
                        "--tmpfs", "/tmp:rw,exec,size=400m,uid=1000,gid=1000",
                        "--tmpfs", "/home/node:rw,size=200m,uid=1000,gid=1000",
                        "-v", f"{out.resolve()}:/out", BROWSER_IMAGE, "node", "/opt/shoot.js", f"http://127.0.0.1:{port}", spec.get("path", "/")], 200)
        if shot is None:
            _docker(["rm", "-f", eye], 30)
        try:
            result = json.loads((out / "result.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            result = {"pages": []}
        (out / "result.json").unlink(missing_ok=True)
        pages = []
        for page in result.get("pages", [])[:6]:
            file = page.get("file")
            path = out / file if file in SHOT_NAMES else None
            if not path or not page.get("shot") or not path.is_file() or path.stat().st_size > 4_000_000:
                page["file"] = None
            pages.append({k: v for k, v in page.items() if k not in ("shot", "links")})
        facts["pages"] = pages
        if not any(p.get("file") for p in pages):
            facts["note"] = "The project started, but the browser could not take a screenshot."
        return facts
    finally:
        _docker(["rm", "-f", f"{name}-eye"], 30)
        if before_close:
            try:
                before_close(box)
            except Exception:  # saving files back must never stop the clean-up
                pass
        db.close()
        box.close()


def run(ctx) -> tuple[str, dict]:
    if not ready():
        raise SkipStep("the screenshot sandbox is not built")
    out = SHOTS_DIR / str(ctx.sub.id)
    shutil.rmtree(out, ignore_errors=True)
    spec, why = plan(ctx.root, ctx.sources)
    if not spec:
        ctx.facts["run"] = {"started": False, "attempted": False, "note": why, "pages": []}
        raise SkipStep(why)
    if spec["language"] not in sandbox.available() or not sandbox._ensure_proxy():
        ctx.facts["run"] = {"started": False, "attempted": False, "kind": spec["kind"], "pages": [],
                            "note": "The sandbox for this kind of project is not available."}
        raise SkipStep(ctx.facts["run"]["note"])
    out.mkdir(parents=True, exist_ok=True)
    facts = {"attempted": True, **_start(ctx.root, f"pa-run-{ctx.sub.id}", spec, out)}
    ctx.facts["run"] = facts
    shots = sum(1 for p in facts["pages"] if p.get("file"))
    if not facts["started"]:
        return f"{spec['kind']} · could not be started: {facts.get('note', '')}", facts
    home = facts["pages"][0] if facts["pages"] else {}
    with_db = f" with {facts['database']['kind']}" if (facts.get("database") or {}).get("started") else ""
    return (f"{spec['kind']} started{with_db} in {facts['start_seconds']} s on port {facts['port']} · {shots} screenshots · "
            f"{home.get('console_errors', 0)} browser errors on the first page"), facts
