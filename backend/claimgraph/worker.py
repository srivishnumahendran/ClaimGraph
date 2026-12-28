"""Background worker: ingestion jobs and retention clean-up."""

import logging
import os
import signal
import socket
import time
from pathlib import Path
from types import FrameType
from uuid import uuid4

from .db import close, connect
from .embeddings import get_embedder
from .library import delete_expired

log = logging.getLogger("claimgraph.worker")
HEARTBEAT = Path(os.environ.get("CLAIMGRAPH_WORKER_HEARTBEAT", "/tmp/claimgraph-worker"))


class Stop(Exception):
    pass


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    for noisy in ("httpx", "httpcore", "prefect"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    from .ingestion import claim_job, process

    owner = f"{socket.gethostname()}-{uuid4().hex[:8]}"
    stopping = False

    def stop(_sig: int, _frame: FrameType | None) -> None:
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    get_embedder()
    log.info("worker ready owner=%s", owner)
    next_cleanup = 0.0
    while not stopping:
        HEARTBEAT.touch()
        try:
            if time.monotonic() >= next_cleanup:
                with connect() as conn:
                    removed = delete_expired(conn)
                if removed:
                    log.info("removed %d expired sessions", removed)
                next_cleanup = time.monotonic() + 3600
            with connect() as conn:
                job = claim_job(conn, owner)
            if job:
                process(job, owner)
                continue
        except Exception as e:
            log.warning("worker loop error=%s", type(e).__name__)
            time.sleep(3)
        time.sleep(1)
    close()
    log.info("worker stopped")


if __name__ == "__main__":
    main()
