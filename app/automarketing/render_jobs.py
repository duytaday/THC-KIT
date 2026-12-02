"""Submit one resumable local graphics render per campaign and immutable release."""
import json
import os
from pathlib import Path
import subprocess
import sys

from . import production
from .store import Store, utc


def job_folder(store, cid, rid):
    return store.folder(cid, rid) / "worker"


def read_status(store, cid, rid):
    job = store.db.execute(
        "SELECT j.*, r.sha FROM render_job j JOIN release r ON (r.campaign=j.campaign AND r.id=j.release) "
        "WHERE j.campaign=? AND j.release=?", (cid, rid)).fetchone()
    if not job:
        raise ValueError("No background render has been submitted for this version.")
    result = dict(job)
    sha = result.pop("sha")
    if result["state"] == "COMPLETED":
        result.update(mp4=str(store.folder(cid, rid) / "video.mp4"), sha256=sha)
    return result


def status(store, cid, rid):
    with store.tx():
        return worker_status(store, cid, rid)


def worker_status(store, cid, rid):
    result = read_status(store, cid, rid)
    if result["state"] == "RUNNING":
        try:
            with production.render_lock(job_folder(store, cid, rid)):
                # The worker may have completed between the database read and lock acquisition.
                result = read_status(store, cid, rid)
                if result["state"] == "RUNNING":
                    result.update(state="INTERRUPTED", worker_pid=None)
        except production.RenderBusy:
            pass
    return result


def set_state(store, cid, rid, state, *, pid=None, error=None):
    store.db.execute(
        "INSERT INTO render_job(campaign,release,state,worker_pid,error,updated) VALUES(?,?,?,?,?,?) "
        "ON CONFLICT(campaign,release) DO UPDATE SET state=excluded.state,worker_pid=excluded.worker_pid,"
        "error=excluded.error,updated=excluded.updated", (cid, rid, state, pid, error, utc()))


def launch_worker(log_path, module, *values):
    args = [sys.executable, "-B", "-X", "utf8", "-m", module, *values]
    options = ({"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP}
               if os.name == "nt" else {"start_new_session": True})
    with log_path.open("ab") as log:
        return subprocess.Popen(args, cwd=Path(__file__).resolve().parents[1], stdin=subprocess.DEVNULL,
                                stdout=log, stderr=subprocess.STDOUT, close_fds=True, **options).pid


def submit(store, cid, rid):
    release = store.release(cid, rid)
    if json.loads(release["spec"]).get("recipe") != "qtc-original-motion-v1":
        raise ValueError("Background rendering requires a planned AMOS video.")
    folder = job_folder(store, cid, rid)
    folder.mkdir(parents=True, exist_ok=True)
    with store.tx():
        release = store.release(cid, rid)
        if release["sha"]:
            production.validate_package(store.folder(cid, rid), release)
            set_state(store, cid, rid, "COMPLETED")
            return read_status(store, cid, rid)
        exists = store.db.execute("SELECT 1 FROM render_job WHERE campaign=? AND release=?", (cid, rid)).fetchone()
        if exists:
            previous = worker_status(store, cid, rid)
            if previous["state"] == "RUNNING":
                return previous
        set_state(store, cid, rid, "QUEUED")
        try:
            launch_worker(folder / "worker.log", "automarketing.render_jobs", str(store.root), cid, rid)
        except OSError as exc:
            set_state(store, cid, rid, "FAILED", error=str(exc))
    return read_status(store, cid, rid)


def work(store, cid, rid):
    with production.render_lock(job_folder(store, cid, rid), wait=True):
        if read_status(store, cid, rid)["state"] != "QUEUED":
            return
        set_state(store, cid, rid, "RUNNING", pid=os.getpid())
        try:
            production.render(store, cid, rid, wait=True)
        except Exception as exc:
            set_state(store, cid, rid, "FAILED", error=str(exc))
            raise
        set_state(store, cid, rid, "COMPLETED")
        from .dashboard import dashboard
        dashboard(store, cid)


if __name__ == "__main__":
    workspace, campaign, version = sys.argv[1:]
    ledger = Store(workspace)
    try:
        work(ledger, campaign, version)
    finally:
        ledger.close()
