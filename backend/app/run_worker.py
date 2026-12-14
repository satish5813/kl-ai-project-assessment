"""A sandbox server: takes student runs from the portal's queue and runs them in Docker on this machine.

Start one on each extra machine (it needs Docker, the sandbox images and this backend's code, but no database):

    python -m app.run_worker --portal https://portal.example.edu --key <worker key> --name lab-server-2

The worker key is in the portal under Checking tools → Sandbox servers. The machine only needs to reach the portal
over HTTPS; the portal never connects to it.
"""
import argparse
import base64
import logging
import os
import shutil
import tarfile
import threading
import time
from pathlib import Path

import httpx

from . import config, workspace_run

log = logging.getLogger("run_worker")
SAVED_LIMIT = 50 * 1024 * 1024  # database files bigger than this are not sent back


class Link:
    def __init__(self, portal: str, key: str, name: str):
        self.base, self.name = portal.rstrip("/") + "/api/worker", name
        self.http = httpx.Client(headers={"X-Worker-Key": key}, timeout=httpx.Timeout(30, read=600))

    def claim(self, caps: set[str], slots: int, busy: int) -> dict | None:
        reply = self.http.post(f"{self.base}/claim", json={"name": self.name, "caps": sorted(caps), "slots": slots,
                                                           "busy": busy, "cpus": os.cpu_count()})
        reply.raise_for_status()
        return reply.json()["job"]

    def files(self, job_id: int, into: Path) -> tuple[bool, str]:
        archive = into.with_suffix(".tar.gz")
        with self.http.stream("GET", f"{self.base}/jobs/{job_id}/files", params={"name": self.name}) as reply:
            reply.raise_for_status()
            apart, note = reply.headers.get("x-data-apart") == "1", reply.headers.get("x-note", "")
            with archive.open("wb") as out:
                for chunk in reply.iter_bytes(1 << 20):
                    out.write(chunk)
        into.mkdir(parents=True, exist_ok=True)
        with tarfile.open(archive) as tar:
            tar.extractall(into, filter="data")  # refuses links and paths that leave the folder
        archive.unlink(missing_ok=True)
        return apart, note

    def news(self, job_id: int, note: str | None) -> bool:
        try:
            reply = self.http.post(f"{self.base}/jobs/{job_id}/news", json={"name": self.name, "note": note})
            return reply.status_code == 200 and reply.json().get("yours", False)
        except httpx.HTTPError:
            return True  # a lost message is not a reason to stop; the portal decides

    def finish(self, job_id: int, ok: bool, seconds: float, changes: dict, saved: list, shots: Path | None) -> None:
        pictures = []
        if shots and shots.is_dir():
            pictures = [{"name": p.name, "data": base64.b64encode(p.read_bytes()).decode()}
                        for p in sorted(shots.glob("*.png"))[:40]]
        body = {"name": self.name, "ok": ok, "seconds": seconds, "changes": changes, "shots": pictures,
                "saved": [{"path": p, "data": base64.b64encode(d).decode()} for p, d in saved if len(d) <= SAVED_LIMIT]}
        for attempt in range(5):
            try:
                self.http.post(f"{self.base}/jobs/{job_id}/finish", json=body).raise_for_status()
                return
            except httpx.HTTPError as exc:
                log.warning("sending the result of run %s failed (%s), trying again", job_id, exc)
                time.sleep(3 * (attempt + 1))


class Worker:
    def __init__(self, link: Link, slots: int):
        self.link, self.slots, self.busy = link, slots, 0
        self.lock = threading.Lock()
        self.caps, self.caps_at = set(), 0.0

    def loop(self, index: int) -> None:
        while True:
            try:
                if time.time() - self.caps_at > 60:
                    self.caps, self.caps_at = workspace_run.caps(refresh=True), time.time()
                job = self.link.claim(self.caps, self.slots, self.busy) if self.caps else None
            except httpx.HTTPError as exc:
                log.warning("the portal could not be reached: %s", exc)
                time.sleep(5)
                continue
            if not job:
                time.sleep(2 + index * 0.1)
                continue
            with self.lock:
                self.busy += 1
            try:
                self.run(job)
            except Exception:
                log.exception("run %s", job["id"])
            finally:
                with self.lock:
                    self.busy -= 1

    def run(self, job: dict) -> None:
        job_id = job["id"]
        folder = config.WORK_DIR / f"remote-{job_id}"
        shutil.rmtree(folder, ignore_errors=True)
        note = {"text": None}
        stop = threading.Event()

        def beat() -> None:
            while not stop.wait(10):
                self.link.news(job_id, note["text"])

        def progress(text: str) -> None:
            note["text"] = text
            self.link.news(job_id, text)

        threading.Thread(target=beat, daemon=True).start()
        began = time.time()
        saved, shots = [], folder / "shots"
        try:
            apart, extra = self.link.files(job_id, folder)
            log.info("run %s: %s for team %s", job_id, job["mode"], job["team_id"])
            ok, changes, saved = workspace_run.execute(job, folder / "code", folder / "data" if apart else None,
                                                       shots, progress)
            if extra:
                changes["note"] = f"{changes.get('note', '')} {extra}".strip()
        except Exception as exc:
            ok, changes = False, {"note": f"The run stopped unexpectedly on {self.link.name}: {str(exc)[:200]}"}
        finally:
            stop.set()
        self.link.finish(job_id, ok, round(time.time() - began, 1), changes, saved, shots if job["mode"] == "app" else None)
        shutil.rmtree(folder, ignore_errors=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Take student runs from the portal and run them in Docker here.")
    parser.add_argument("--portal", default=os.environ.get("PORTAL_URL"), help="the portal's address")
    parser.add_argument("--key", default=os.environ.get("WORKER_KEY"), help="the worker key from the portal")
    parser.add_argument("--name", default=os.environ.get("WORKER_NAME") or __import__("socket").gethostname(),
                        help="this server's name in the admin's list")
    parser.add_argument("--slots", type=int, default=config.WORKSPACE_PARALLEL_RUNS, help="runs at once")
    args = parser.parse_args()
    if not args.portal or not args.key:
        parser.error("give --portal and --key (or PORTAL_URL and WORKER_KEY)")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    config.WORK_DIR.mkdir(parents=True, exist_ok=True)
    worker = Worker(Link(args.portal, args.key, args.name[:60]), args.slots)
    log.info("%s: up to %s runs at once, sandboxes %s", args.name, args.slots, sorted(workspace_run.caps()) or "none")
    threads = [threading.Thread(target=worker.loop, args=(i,), daemon=True) for i in range(args.slots)]
    for thread in threads:
        thread.start()
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
