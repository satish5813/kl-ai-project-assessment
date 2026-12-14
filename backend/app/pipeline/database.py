"""A throwaway database that runs beside a project in the sandbox.

Many student projects only work with a database. When the code shows that a project uses MySQL, PostgreSQL
or MongoDB, an empty database of that kind is started in its own locked container. It shares the project
container's network, so the project finds it at localhost exactly as on the student's own computer, and
nothing else can reach it. The user name, password and database name the project expects are read from its
configuration and created, any .sql files in the repository are loaded, and everything is deleted afterwards.
"""
import re
import subprocess
import time
from pathlib import Path

from .files import walk

IMAGES = {"mysql": "mysql:8.0", "postgres": "postgres:16-alpine", "mongo": "mongo:7"}
LABELS = {"mysql": "MySQL 8.0", "postgres": "PostgreSQL 16", "mongo": "MongoDB 7"}
SIGNS = {
    "mysql": re.compile(r"mysqli|\bmysql2?\b|pymysql|mysqlclient|mysql-connector|jdbc:mysql|mariadb|DB_CONNECTION\s*=\s*mysql", re.I),
    "postgres": re.compile(r"psycopg|jdbc:postgresql|postgres(?:ql)?://|org\.postgresql|DB_CONNECTION\s*=\s*pgsql|\"pg\"\s*:|pg_connect|pgsql:", re.I),
    "mongo": re.compile(r"mongoose|pymongo|mongodb(?:\+srv)?://|data-mongodb|MongoClient|\"mongodb\"\s*:", re.I),
}
READ = (".php", ".js", ".ts", ".mjs", ".cjs", ".py", ".properties", ".yml", ".yaml", ".json", ".xml", ".gradle", ".kts",
        ".txt", ".toml", ".env", ".example", ".ini", ".cfg")
NAME = re.compile(r"^[A-Za-z0-9_]{1,48}$")
PASSWORD = re.compile(r"^[A-Za-z0-9_@#%^&*()+=.,:;!?~\-\[\]{}<>|/]{0,48}$")  # no quotes, spaces, backslashes or $
Q = r"""["']([^"'\n]*)["']"""
USER_PATTERNS = [
    r"spring\.datasource\.username\s*[=:]\s*(\S+)", r"(?m)^\s*(?:DB_USER(?:NAME)?|MYSQL_USER|POSTGRES_USER|PGUSER)\s*=\s*[\"']?([^\"'\s#]+)",
    r"(?:mysql|postgres(?:ql)?)://([^:/@\s]+):[^@\s]*@", rf"(?:mysqli_connect|new\s+mysqli)\s*\(\s*{Q}\s*,\s*{Q}",
    rf"\$(?:db_?)?(?:user|username|uname)\s*=\s*{Q}", rf"""['"]?(?:user|username)['"]?\s*[:=]>?\s*{Q}""",
]
PASSWORD_PATTERNS = [
    r"spring\.datasource\.password\s*[=:][ \t]*(\S*)", r"(?m)^\s*(?:DB_PASS(?:WORD)?|MYSQL_PASSWORD|MYSQL_ROOT_PASSWORD|POSTGRES_PASSWORD|PGPASSWORD)\s*=[ \t]*[\"']?([^\"'\s#]*)",
    r"(?:mysql|postgres(?:ql)?)://[^:/@\s]+:([^@\s]*)@", rf"(?:mysqli_connect|new\s+mysqli)\s*\(\s*{Q}\s*,\s*{Q}\s*,\s*{Q}",
    rf"\$(?:db_?)?(?:pass|password|pwd)\s*=\s*{Q}", rf"""['"]?password['"]?\s*[:=]>?\s*{Q}""",
]
NAME_PATTERNS = [
    r"jdbc:(?:mysql|postgresql)://[^/\s]+/(\w+)", r"(?m)^\s*(?:DB_(?:NAME|DATABASE)|MYSQL_DATABASE|POSTGRES_DB|PGDATABASE)\s*=\s*[\"']?(\w+)",
    r"(?:mysql|postgres(?:ql)?)://[^/\s]+/(\w+)", rf"(?:mysqli_connect|new\s+mysqli)\s*\(\s*{Q}\s*,\s*{Q}\s*,\s*{Q}\s*,\s*{Q}",
    r"dbname=(\w+)", rf"\$(?:db_?)?(?:name|database|dbname)\s*=\s*{Q}", rf"mysqli_select_db\s*\([^,]+,\s*{Q}",
    rf"""['"]?database['"]?\s*[:=]>?\s*{Q}""", r"mongodb://[^/\s]+/(\w+)",
]


def _docker(args: list[str], timeout: int = 60, data: bytes | None = None) -> subprocess.CompletedProcess | None:
    try:
        return subprocess.run(["docker", *args], capture_output=True, timeout=timeout, input=data)
    except (OSError, subprocess.TimeoutExpired):
        return None


def _first(patterns: list[str], texts: list[str], valid: re.Pattern) -> str | None:
    for pattern in patterns:
        compiled = re.compile(pattern, re.I)
        for text in texts:
            for match in compiled.finditer(text):
                value = match.group(match.lastindex).strip()
                if valid.match(value) and "${" not in value and not value.startswith(("process.", "os.", "getenv", "env(")):
                    return value
    return None


def detect(root: Path) -> dict | None:
    """Which database the project uses, and the sign-in details and database name it expects."""
    counts = {kind: 0 for kind in SIGNS}
    texts: dict[str, list[str]] = {kind: [] for kind in SIGNS}
    settings: list[str] = []
    sql_files: list[Path] = []
    seen = 0
    for file in walk(root):
        name = file.name.lower()
        if name.endswith(".sql"):
            sql_files.append(file)
            continue
        if not (name.endswith(READ) or name.startswith(".env") or name in ("pom.xml", "dockerfile")) or name == "package-lock.json":
            continue
        seen += 1
        if seen > 1500:
            break
        try:
            if file.stat().st_size > 300_000:
                continue
            text = file.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if name.startswith(".env") or name.endswith((".properties", ".yml", ".yaml")):
            settings.append(text)
        for kind, sign in SIGNS.items():
            if sign.search(text):
                counts[kind] += 1
                texts[kind].append(text)
    kind = max(counts, key=lambda k: counts[k])
    if not counts[kind]:
        if not sql_files:
            return None
        kind = "mysql"  # .sql files and no driver named: a MySQL dump is by far the most common
    sources = settings + texts[kind]
    default_user = {"mysql": "root", "postgres": "postgres", "mongo": ""}[kind]
    sql_files = sorted((f for f in sql_files if f.stat().st_size <= 20_000_000),
                       key=lambda f: (not re.search(r"schema|database|db|dump|create", f.name, re.I), len(f.parts), f.name))[:3]
    return {
        "kind": kind, "label": LABELS[kind],
        "user": _first(USER_PATTERNS, sources, NAME) or default_user,
        "password": _first(PASSWORD_PATTERNS, sources, PASSWORD) or "",
        "name": _first(NAME_PATTERNS, sources, NAME) or "app",
        "sql_files": sql_files if kind != "mongo" else [],
    }


class Sidecar:
    """The database container beside one project container. `env` holds the settings handed to the project."""

    def __init__(self, box_name: str, spec: dict | None, root: Path | None = None, keep: str | None = None):
        """keep: a name under which the database's data is kept between runs (a Docker volume), for a team's
        portal workspace. Without it the data lives in memory and is gone when the run ends."""
        self.spec, self.name, self.env, self.facts, self.ok = spec, f"{box_name}-db", {}, None, False
        if not spec:
            return
        kind, user, password, database = spec["kind"], spec["user"], spec["password"], spec["name"]
        self.facts = {"kind": spec["label"], "name": database, "started": False, "loaded": [], "kept": bool(keep)}
        volume = f"{keep}-{kind}" if keep else None
        fresh = True
        if volume:
            fresh = not (_docker(["volume", "inspect", volume], 20) or subprocess.CompletedProcess([], 1)).returncode == 0
            if fresh:
                _docker(["volume", "create", "--label", "pa-workspace-db=1", volume], 30)
        data_dir = {"mysql": "/var/lib/mysql", "postgres": "/var/lib/postgresql/data", "mongo": "/data/db"}[kind]

        def data(tmpfs: str) -> list[str]:
            return ["-v", f"{volume}:{data_dir}"] if volume else ["--tmpfs", tmpfs]
        have = _docker(["image", "inspect", IMAGES[kind], "--format", "{{.Id}}"], 20)
        if not have or have.returncode != 0:
            self.facts["note"] = f"The {spec['label']} image is not on this machine, so no database was provided."
            return
        _docker(["rm", "-f", self.name], 30)
        base = ["run", "-d", "--rm", "--name", self.name, "--network", f"container:{box_name}", "--memory", "1500m",
                "--memory-swap", "1500m", "--cpus", "1", "--pids-limit", "300", "--read-only", "--cap-drop", "ALL",
                "--security-opt", "no-new-privileges"]
        if kind == "mysql":
            root_password = password if user == "root" else ""
            command = [*base, "--user", "999:999", *data("/var/lib/mysql:rw,size=800m,uid=999,gid=999"),
                       "--tmpfs", "/tmp:rw,size=100m,uid=999,gid=999", "--tmpfs", "/run/mysqld:rw,size=8m,uid=999,gid=999",
                       "-e", f"MYSQL_DATABASE={database}", "-e", "MYSQL_ROOT_HOST=%",
                       *(["-e", f"MYSQL_ROOT_PASSWORD={root_password}"] if root_password else ["-e", "MYSQL_ALLOW_EMPTY_PASSWORD=yes"]),
                       IMAGES[kind], "--default-authentication-plugin=mysql_native_password", "--innodb-buffer-pool-size=64M",
                       "--performance-schema=OFF", "--skip-log-bin", "--max-connections=60", "--sql-mode="]
            ping = ["exec", "-e", f"MYSQL_PWD={root_password}", self.name, "mysqladmin", "-h127.0.0.1", "-uroot", "ping"]
        elif kind == "postgres":
            command = [*base, "--user", "70:70", *data("/var/lib/postgresql/data:rw,size=600m,uid=70,gid=70,mode=0700"),
                       "--tmpfs", "/var/run/postgresql:rw,size=8m,uid=70,gid=70", "--tmpfs", "/tmp:rw,size=100m,uid=70,gid=70",
                       "-e", f"POSTGRES_USER={user}", "-e", f"POSTGRES_DB={database}", "-e", "POSTGRES_HOST_AUTH_METHOD=trust",
                       IMAGES[kind]]
            ping = ["exec", self.name, "pg_isready", "-h", "127.0.0.1", "-U", user, "-d", database]
        else:
            command = [*base, "--user", "999:999", *data("/data/db:rw,size=700m,uid=999,gid=999"),
                       "--tmpfs", "/data/configdb:rw,size=16m,uid=999,gid=999", "--tmpfs", "/tmp:rw,size=100m,uid=999,gid=999",
                       "-e", "HOME=/tmp", IMAGES[kind], "mongod", "--bind_ip_all", "--wiredTigerCacheSizeGB", "0.25"]
            ping = ["exec", self.name, "mongosh", "--quiet", "--eval", "db.runCommand({ping:1}).ok"]
        started = _docker(command, 90)
        if not started or started.returncode != 0:
            self.facts["note"] = "The database container could not be started."
            return
        deadline, steady = time.time() + 120, 0
        while time.time() < deadline and steady < 2:
            time.sleep(2)
            answer = _docker(ping, 20)
            steady = steady + 1 if answer and answer.returncode == 0 else 0  # two in a row: past the set-up restart
        if steady < 2:
            self.facts["note"] = "The database did not become ready in time."
            self.close()
            return
        self.ok = True
        self.facts["started"] = True
        if kind == "mysql":
            # PHP and some other clients reach "localhost" through a socket file, not the network. Where the project's
            # image has socat, that file is linked to the database.
            _docker(["exec", "-d", box_name, "sh", "-c", "command -v socat >/dev/null 2>&1 && "
                     "exec socat UNIX-LISTEN:/tmp/mysqld.sock,fork,mode=777 TCP:127.0.0.1:3306"], 30)
            admin = ["exec", "-i", "-e", f"MYSQL_PWD={root_password}", self.name, "mysql", "-h127.0.0.1", "-uroot", "--force"]
            if user != "root":  # names and password were checked against NAME and PASSWORD above
                _docker(admin, 30, (f"CREATE USER IF NOT EXISTS '{user}'@'%' IDENTIFIED WITH mysql_native_password BY '{password}';"
                                    f"GRANT ALL PRIVILEGES ON *.* TO '{user}'@'%' WITH GRANT OPTION;").encode())
            load = [*admin, database]
        elif kind == "postgres":
            load = ["exec", "-i", self.name, "psql", "-h", "127.0.0.1", "-U", user, "-d", database, "-q"]
        self.facts["fresh"] = fresh
        for file in (spec["sql_files"] if fresh else []):  # a kept database already holds them
            try:
                done = _docker(load, 180, file.read_bytes())
            except OSError:
                continue
            if done is not None:
                self.facts["loaded"].append(file.relative_to(root).as_posix() if root else file.name)
        self.env = self._env(kind, user, password, database)

    @staticmethod
    def _env(kind: str, user: str, password: str, database: str) -> dict:
        if kind == "mongo":
            uri = f"mongodb://127.0.0.1:27017/{database}"
            return {"MONGO_URI": uri, "MONGODB_URI": uri, "MONGO_URL": uri, "MONGODB_URL": uri, "DATABASE_URL": uri,
                    "DB_URI": uri, "SPRING_DATA_MONGODB_URI": uri}
        port = "3306" if kind == "mysql" else "5432"
        scheme = "mysql" if kind == "mysql" else "postgresql"
        jdbc = (f"jdbc:mysql://127.0.0.1:3306/{database}?useSSL=false&allowPublicKeyRetrieval=true&serverTimezone=UTC"
                if kind == "mysql" else f"jdbc:postgresql://127.0.0.1:5432/{database}")
        env = {"DB_HOST": "127.0.0.1", "DB_PORT": port, "DB_USER": user, "DB_USERNAME": user, "DB_PASSWORD": password,
               "DB_PASS": password, "DB_NAME": database, "DB_DATABASE": database,
               "DB_CONNECTION": "mysql" if kind == "mysql" else "pgsql",
               "DATABASE_URL": f"{scheme}://{user}:{password}@127.0.0.1:{port}/{database}",
               "SPRING_DATASOURCE_URL": jdbc, "SPRING_DATASOURCE_USERNAME": user, "SPRING_DATASOURCE_PASSWORD": password}
        if kind == "mysql":
            env.update(MYSQL_HOST="127.0.0.1", MYSQL_USER=user, MYSQL_PASSWORD=password, MYSQL_DATABASE=database)
        else:
            env.update(PGHOST="127.0.0.1", PGPORT=port, PGUSER=user, PGPASSWORD=password, PGDATABASE=database)
        return env

    def close(self) -> None:
        if self.spec:
            _docker(["rm", "-f", self.name], 30)


def attach(root: Path, box_name: str, keep: str | None = None) -> Sidecar:
    """Start the database this project needs beside its container. Always returns an object; check `.facts`."""
    return Sidecar(box_name, detect(root), root, keep)


def forget(keep: str) -> int:
    """Delete the kept databases under this name, so the next run starts from the project's .sql files again."""
    removed = 0
    for kind in IMAGES:
        done = _docker(["volume", "rm", "-f", f"{keep}-{kind}"], 60)
        removed += 1 if done and done.returncode == 0 and done.stdout.strip() else 0
    return removed
