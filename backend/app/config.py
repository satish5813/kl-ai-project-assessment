"""Settings read from environment variables or backend/.env."""
import os
import secrets
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent


def _load_env() -> None:
    env_file = BASE / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


_load_env()

DATA_DIR = Path(os.environ.get("DATA_DIR", BASE / "data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)
WORK_DIR = DATA_DIR / "work"
WORK_DIR.mkdir(parents=True, exist_ok=True)

DATABASE_URL = os.environ.get("DATABASE_URL", f"sqlite:///{(DATA_DIR / 'app.db').as_posix()}")


def _secret_key() -> bytes:
    value = os.environ.get("SECRET_KEY")
    if value:
        return value.encode()
    key_file = DATA_DIR / "secret.key"
    try:  # "x" fails if the file is already there, so two processes starting together share one key
        with key_file.open("x", encoding="utf-8") as handle:
            handle.write(secrets.token_hex(32))
    except FileExistsError:
        pass
    return key_file.read_text(encoding="utf-8").strip().encode()


SECRET_KEY = _secret_key()

PUBLIC_URL = os.environ.get("PUBLIC_URL", "http://localhost:8000").rstrip("/")

# Gemini. With no key the platform still runs: scoring falls back to tool-based rules.
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
GEMINI_ENDPOINT = os.environ.get("GEMINI_ENDPOINT", "https://generativelanguage.googleapis.com/v1beta")
AI_INPUT_TOKEN_CAP = int(os.environ.get("AI_INPUT_TOKEN_CAP", "2500000"))
AI_OUTPUT_TOKEN_CAP = int(os.environ.get("AI_OUTPUT_TOKEN_CAP", "250000"))

# GitHub. With no OAuth app, students connect by username (public repositories only).
GITHUB_CLIENT_ID = os.environ.get("GITHUB_CLIENT_ID", "")
GITHUB_CLIENT_SECRET = os.environ.get("GITHUB_CLIENT_SECRET", "")
GITHUB_OAUTH_SCOPE = os.environ.get("GITHUB_OAUTH_SCOPE", "read:user")
GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN", "")  # optional server token for higher API limits
MAX_REPO_SIZE_KB = int(os.environ.get("MAX_REPO_SIZE_KB", "300000"))

ADMIN_LOGIN = os.environ.get("ADMIN_LOGIN", "admin")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")

RUN_WORKER = os.environ.get("RUN_WORKER", "1") == "1"
# How many projects are reviewed at the same time. Each one uses about one CPU core and 1-2 GB of memory.
WORKERS = max(1, int(os.environ.get("WORKERS", "4")))
# Gemini calls allowed at the same moment, across all reviews (keeps under the provider's rate limit).
GEMINI_MAX_PARALLEL = max(1, int(os.environ.get("GEMINI_MAX_PARALLEL", "4")))
# Above this many other projects, plagiarism is compared once for the whole batch instead of per project.
PLAGIARISM_INLINE_LIMIT = int(os.environ.get("PLAGIARISM_INLINE_LIMIT", "40"))
DB_POOL = int(os.environ.get("DB_POOL", "20"))


def save_env_value(key: str, value: str) -> None:
    """Write one setting into backend/.env (replacing any earlier line) so it survives a restart."""
    env_file = BASE / ".env"
    lines = env_file.read_text(encoding="utf-8").splitlines() if env_file.exists() else []
    lines = [line for line in lines if not line.strip().startswith(f"{key}=")]
    if value:
        lines.append(f"{key}={value}")
    env_file.write_text("\n".join(lines) + "\n", encoding="utf-8")

# How long a team's tests may run in the sandbox before they are stopped (seconds). Results up to then are kept.
SANDBOX_TEST_SECONDS = max(120, int(os.environ.get("SANDBOX_TEST_SECONDS", "600")))

# Portal editor: each team's project files, kept as a Git repository so every save is a version.
WORKSPACES_DIR = DATA_DIR / "workspaces"
WORKSPACE_MAX_FILE_KB = int(os.environ.get("WORKSPACE_MAX_FILE_KB", "2048"))
WORKSPACE_MAX_FILES = int(os.environ.get("WORKSPACE_MAX_FILES", "2000"))
WORKSPACE_MAX_MB = int(os.environ.get("WORKSPACE_MAX_MB", "60"))
# Time limit for "Run this file", and how many runs the server does at once (the rest wait in line).
WORKSPACE_RUN_SECONDS = max(5, int(os.environ.get("WORKSPACE_RUN_SECONDS", "30")))
# Runs at once. Measured on an 8-CPU machine: about 55 one-second runs a minute at 4 to 8 at once; more at once only
# makes each run slower. So the default is one run per two CPUs; extra runs wait their turn.
WORKSPACE_PARALLEL_RUNS = max(1, int(os.environ.get("WORKSPACE_PARALLEL_RUNS", str(max(2, (os.cpu_count() or 4) // 2)))))
# Data files (datasets, large databases) bigger than WORKSPACE_MAX_FILE_KB are kept beside the code but outside the
# version history, and are not part of the locked project.
WORKSPACE_DATASET_MAX_MB = int(os.environ.get("WORKSPACE_DATASET_MAX_MB", "200"))
WORKSPACE_DATASETS_TOTAL_MB = int(os.environ.get("WORKSPACE_DATASETS_TOTAL_MB", "1000"))
# AI help in the editor: questions per student per day (each one uses the Gemini key).
WORKSPACE_AI_DAILY = int(os.environ.get("WORKSPACE_AI_DAILY", "40"))
# Live review: seconds of quiet after a change before the tool checks run, and how many teams are checked at once.
LIVE_CHECK_DELAY = max(1, int(os.environ.get("LIVE_CHECK_DELAY", "10")))
LIVE_PARALLEL = max(1, int(os.environ.get("LIVE_PARALLEL", "2")))
# The packaged VS Code extension that students download from the portal.
EXTENSION_FILE = Path(os.environ.get("EXTENSION_FILE", str(Path(__file__).resolve().parents[2] / "vscode-extension" / "kl-portal.vsix")))
# The run queue. RUN_SANDBOX_HERE=0 makes the portal server only queue runs, leaving them to sandbox servers started
# with `python -m app.run_worker`. WORKER_NAME names this machine in the admin's list.
RUN_SANDBOX_HERE = os.environ.get("RUN_SANDBOX_HERE", "1") != "0"
WORKER_NAME = os.environ.get("WORKER_NAME", "") or f"{__import__('socket').gethostname()}"[:60]
RUN_STALE_SECONDS = int(os.environ.get("RUN_STALE_SECONDS", "90"))  # no news from a server for this long: run again


def worker_key() -> str:
    """The shared key sandbox servers use to take runs. From WORKER_KEY, or made once and kept in data/."""
    import secrets
    if os.environ.get("WORKER_KEY"):
        return os.environ["WORKER_KEY"]
    path = DATA_DIR / "worker_key.txt"
    if not path.is_file():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(secrets.token_urlsafe(32), encoding="utf-8")
    return path.read_text(encoding="utf-8").strip()
