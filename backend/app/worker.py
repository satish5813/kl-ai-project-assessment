"""Runs the review workers on their own, without the web server.

On a real server, start the web app with RUN_WORKER=0 (as many processes as you like) and start
this once:  python -m app.worker
"""
import logging
import threading
import time

from .db import init_db
from .pipeline.runner import start_workers

logging.basicConfig(level=logging.INFO)


def main() -> None:
    init_db()
    stop = threading.Event()
    start_workers(stop)
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        stop.set()


if __name__ == "__main__":
    main()
