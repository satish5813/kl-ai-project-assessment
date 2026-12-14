"""SonarQube (Community Build) as an extra quality check. Optional: used only when it is set up and running.

SonarQube runs in Docker on this machine (http://127.0.0.1:9000). Each project is scanned by the official
scanner container, which only reads the files; nothing from the project is executed.

    python -m app.pipeline.sonar --setup     # one time: secure the admin account and create a token
"""
import json
import secrets
import string
import subprocess
import sys
import time
from pathlib import Path

import httpx

from .. import config

URL = "http://127.0.0.1:9000"
INSIDE_URL = "http://pa-sonarqube:9000"   # how the scanner container reaches the server
NETWORK = "pa-net"
SCANNER = "sonarsource/sonar-scanner-cli:latest"
STATE = config.DATA_DIR / "sonarqube.json"
METRICS = ("bugs,vulnerabilities,code_smells,security_hotspots,duplicated_lines_density,ncloc,"
           "reliability_rating,security_rating,sqale_rating,cognitive_complexity")
RATING = {"1.0": "A", "2.0": "B", "3.0": "C", "4.0": "D", "5.0": "E"}
EXCLUDE = "**/node_modules/**,**/venv/**,**/.venv/**,**/dist/**,**/build/**,**/vendor/**,**/*.min.js,**/*.ipynb"


def _token() -> str | None:
    try:
        return json.loads(STATE.read_text(encoding="utf-8")).get("token")
    except (OSError, ValueError):
        return None


def version() -> str | None:
    """SonarQube's version when it is set up and answering, else None."""
    if not _token():
        return None
    try:
        data = httpx.get(f"{URL}/api/system/status", timeout=4).json()
    except (httpx.HTTPError, ValueError):
        return None
    return data.get("version") if data.get("status") == "UP" else None


def setup() -> str:
    if _token():
        return "Already set up."
    alphabet = string.ascii_letters + string.digits
    password = "Pa!" + "".join(secrets.choice(alphabet) for _ in range(20)) + "7x"
    changed = httpx.post(f"{URL}/api/users/change_password", auth=("admin", "admin"), timeout=30,
                         data={"login": "admin", "previousPassword": "admin", "password": password})
    if changed.status_code not in (200, 204):
        return f"Could not secure the admin account ({changed.status_code}). Was its password already changed?"
    made = httpx.post(f"{URL}/api/user_tokens/generate", auth=("admin", password), timeout=30,
                      data={"name": f"assessment-platform-{int(time.time())}"})
    made.raise_for_status()
    STATE.write_text(json.dumps({"admin_login": "admin", "admin_password": password, "token": made.json()["token"]},
                                indent=1), encoding="utf-8")
    return f"SonarQube is set up. Its admin sign-in and token are saved in {STATE}"


def run(root: Path, submission_id: int) -> dict:
    token = _token()
    if not token or not version():
        return {}
    key = f"pa-submission-{submission_id}"
    auth = (token, "")
    command = [
        "docker", "run", "--rm", "--network", NETWORK, "--memory", "2g", "--cpus", "2",
        "-e", f"SONAR_HOST_URL={INSIDE_URL}", "-e", f"SONAR_TOKEN={token}",
        "-v", f"{root.resolve()}:/usr/src:ro", SCANNER,
        f"-Dsonar.projectKey={key}", f"-Dsonar.projectName=Submission {submission_id}", "-Dsonar.sources=.",
        "-Dsonar.working.directory=/tmp/scannerwork", "-Dsonar.scm.disabled=true", f"-Dsonar.exclusions={EXCLUDE}",
        "-Dsonar.java.binaries=.", "-Dsonar.sourceEncoding=UTF-8",
    ]
    try:
        done = subprocess.run(command, capture_output=True, timeout=900, encoding="utf-8", errors="replace")
    except (OSError, subprocess.TimeoutExpired):
        return {"ran": False, "note": "The SonarQube scan did not finish in time."}
    if done.returncode != 0:
        tail = [line for line in (done.stdout or "").splitlines() if "ERROR" in line][-1:]
        return {"ran": False, "note": "The SonarQube scan failed." + (f" {tail[0][:160]}" if tail else "")}
    try:
        for _ in range(90):  # the server processes the uploaded report in the background
            state = httpx.get(f"{URL}/api/ce/component", params={"component": key}, auth=auth, timeout=15).json()
            if not state.get("queue") and (state.get("current") or {}).get("status") in ("SUCCESS", "FAILED", "CANCELED"):
                break
            time.sleep(2)
        if (state.get("current") or {}).get("status") != "SUCCESS":
            return {"ran": False, "note": "SonarQube could not process the scan."}
        data = httpx.get(f"{URL}/api/measures/component", params={"component": key, "metricKeys": METRICS},
                         auth=auth, timeout=15).json()
    except (httpx.HTTPError, ValueError):
        return {"ran": False, "note": "SonarQube stopped answering."}
    values = {m["metric"]: m.get("value") for m in data.get("component", {}).get("measures", [])}
    number = lambda name: int(float(values.get(name) or 0))  # noqa: E731
    return {
        "ran": True, "version": version(), "project_key": key, "url": f"{URL}/dashboard?id={key}",
        "bugs": number("bugs"), "vulnerabilities": number("vulnerabilities"), "code_smells": number("code_smells"),
        "security_hotspots": number("security_hotspots"), "lines": number("ncloc"),
        "duplication_pct": round(float(values.get("duplicated_lines_density") or 0), 1),
        "reliability": RATING.get(values.get("reliability_rating"), "—"),
        "security": RATING.get(values.get("security_rating"), "—"),
        "maintainability": RATING.get(values.get("sqale_rating"), "—"),
    }


if __name__ == "__main__":
    if "--setup" in sys.argv:
        print(setup())
