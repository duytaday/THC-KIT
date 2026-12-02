"""Run a frozen weekly selection independently of the submitting terminal."""
from datetime import date
import os
from pathlib import Path
import sys
import time
from uuid import uuid4

from . import editorial, production
from .calendar_binding import workspace_draft_calendar
from .render_jobs import launch_worker
from .store import Store, atomic_json, digest, identifier, load_json, utc


def paths(store, cid, run_id):
    root = store.folder(cid) / "weeks"
    return root / "jobs" / identifier(run_id), root / "runs" / (run_id + ".json")


def exists(store, cid, run_id):
    folder, _ = paths(store, cid, run_id)
    return (folder / "worker.json").is_file()


def snapshot(folder, report_path):
    path = folder / "worker.json"
    if not path.is_file() or not report_path.is_file():
        raise ValueError("Select an existing background weekly run.")
    return {**load_json(path), "progress": load_json(report_path)}


def pause_marker(folder, attempt):
    return folder / ("pause-" + identifier(attempt))


def show_pause(folder, current):
    if current["state"] in {"QUEUED", "RUNNING"} and pause_marker(folder, current["attempt_id"]).is_file():
        current["pause_requested"] = True
    return current


def status(store, cid, run_id):
    folder, report_path = paths(store, cid, run_id)
    current = snapshot(folder, report_path)
    if current["state"] == "RUNNING":
        try:
            with production.render_lock(folder):
                current = snapshot(folder, report_path)
                if current["state"] == "RUNNING":
                    current.update(state="INTERRUPTED", worker_pid=None)
        except production.RenderBusy:
            pass
    if current["state"] == "QUEUED" and time.time() >= current["dispatch_deadline"]:
        current["dispatch_overdue"] = True
    return show_pause(folder, current)


def request_pause(store, cid, run_id):
    folder, report_path = paths(store, cid, run_id)
    current = status(store, cid, run_id)
    if current["state"] not in {"QUEUED", "RUNNING"}:
        return current
    marker = pause_marker(folder, current["attempt_id"])
    try:
        marker.open("xb").close()
    except FileExistsError:
        pass
    if current["state"] == "QUEUED":
        try:
            with production.render_lock(folder):
                job = snapshot(folder, report_path)
                report = job.pop("progress")
                if job["state"] == "QUEUED" and job["attempt_id"] == current["attempt_id"]:
                    report.update(status="PAUSED", paused_before_slot=report["items"][0]["slot"])
                    atomic_json(report_path, report)
                    job.update(state="PAUSED", result_status="PAUSED", updated=utc())
                    atomic_json(folder / "worker.json", job)
        except production.RenderBusy:
            pass
    result = status(store, cid, run_id)
    result["pause_target_attempt"] = current["attempt_id"]
    return result


def submit(store, cid, start, slots, companion, *, stage_drafts=False, resume=None, thc_inputs=None):
    if resume:
        if slots or thc_inputs is not None:
            raise ValueError("Resume with the saved weekly selection and THC inputs.")
        run_id = identifier(resume)
    else:
        _, by_id = editorial.week_slots(store, cid, start)
        prepared = editorial.initial_week_report(cid, start, by_id, slots, companion, stage_drafts, thc_inputs)
        run_id = digest(prepared)[:32]
    folder, report_path = paths(store, cid, run_id)
    worker_path = folder / "worker.json"
    if resume:
        prior = snapshot(folder, report_path)["progress"]
        if (prior["campaign"], prior["week"], prior["companion"]) != (cid, start.isoformat(), str(Path(companion).resolve())) \
                or stage_drafts and not prior["stage_drafts"]:
            raise ValueError("Use the saved campaign, week, companion and draft mode.")
    try:
        with production.render_lock(folder):
            if worker_path.is_file():
                previous = snapshot(folder, report_path)
                if not resume or previous["state"] == "QUEUED" and time.time() < previous["dispatch_deadline"]:
                    if previous["state"] == "RUNNING":
                        previous.update(state="INTERRUPTED", worker_pid=None)
                    if previous["state"] == "QUEUED" and time.time() >= previous["dispatch_deadline"]:
                        previous["dispatch_overdue"] = True
                    return show_pause(folder, previous)
            else:
                calendar = workspace_draft_calendar(store, cid) if stage_drafts else None
                prepared.update(run_id=run_id, report=str(report_path), status="PENDING",
                                calendar=str(calendar) if calendar else None)
                atomic_json(report_path, prepared)
            attempt = uuid4().hex
            worker = {"run_id": run_id, "state": "QUEUED", "attempt_id": attempt, "updated": utc(),
                      "dispatch_deadline": time.time() + 15, "log": str(folder / "worker.log")}
            atomic_json(worker_path, worker)
            try:
                worker["launcher_pid"] = launch_worker(folder / "worker.log", "automarketing.week_jobs",
                                                       str(store.root), cid, run_id, attempt)
            except OSError as exc:
                worker.update(state="FAILED", error=str(exc), updated=utc())
            atomic_json(worker_path, worker)
            return snapshot(folder, report_path)
    except production.RenderBusy:
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            if worker_path.is_file():
                return show_pause(folder, snapshot(folder, report_path))
            time.sleep(.05)
        raise


def work(store, cid, run_id, attempt):
    folder, report_path = paths(store, cid, run_id)
    worker_path = folder / "worker.json"
    with production.render_lock(folder, wait=True):
        job = snapshot(folder, report_path)
        report = job.pop("progress")
        if job["state"] != "QUEUED" or job["attempt_id"] != attempt:
            return
        job.update(state="RUNNING", worker_pid=os.getpid(), updated=utc())
        atomic_json(worker_path, job)
        try:
            result = editorial.produce_week(store, cid, date.fromisoformat(report["week"]), None,
                                            report["companion"], resume=run_id,
                                            pause_requested=pause_marker(folder, attempt).is_file)
            state = "PAUSED" if result["status"] == "PAUSED" else "COMPLETED"
            job.update(state=state, result_status=result["status"], updated=utc())
        except Exception as exc:
            job.update(state="FAILED", error=str(exc), updated=utc())
            raise
        finally:
            atomic_json(worker_path, job)
    from .dashboard import dashboard

    dashboard(store, cid)


if __name__ == "__main__":
    workspace, campaign, run, request = sys.argv[1:]
    ledger = Store(workspace)
    try:
        work(ledger, campaign, run, request)
    finally:
        ledger.close()
