"""Exercise the actual CLI client, detached worker and FFmpeg in a fresh workspace."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys
import time

from engine import media
from . import production, render_jobs
from .store import Store, atomic_json, load_json


def crash_fixture(root, cid, version):
    """Exit this harness-owned worker before scene two, after the scene-one checkpoint."""
    import os
    from unittest.mock import patch
    store = Store(root)
    render_jobs.set_state(store, cid, version, "QUEUED")
    original = production.scene_video
    def scene(scene_spec, brand, index, total, cache):
        if index == 2:
            os._exit(42)
        return original(scene_spec, brand, index, total, cache)
    with patch.object(production, "scene_video", scene):
        render_jobs.work(store, cid, version)


def verify(root, brief, crash=False):
    root = root.resolve()
    root.mkdir(parents=True, exist_ok=False)
    cid = load_json(brief)["id"]
    app = Path(__file__).resolve().parents[1]
    command = [sys.executable, "-B", "-X", "utf8", str(app / "cli.py"), "automarketing", "--workspace", str(root)]

    def client(*args):
        # run() waits for this client to exit and for its stdout/stderr pipes to close.
        result = subprocess.run([*command, *args], capture_output=True, encoding="utf-8", timeout=30, check=True)
        return json.loads(result.stdout)

    version = client("prepare", "--brief", str(brief.resolve()))["version"]
    target = ["--campaign", cid, "--version", version]
    interrupted = None
    if crash:
        fixture = subprocess.run([sys.executable, "-B", "-X", "utf8", "-c",
            "import sys; from automarketing.render_job_acceptance import crash_fixture; crash_fixture(*sys.argv[1:])",
            str(root), cid, version], cwd=app, timeout=120)
        result = subprocess.run([*command, "render-status", *target], capture_output=True, encoding="utf-8", timeout=30)
        interrupted = json.loads(result.stdout)
        if fixture.returncode != 42 or result.returncode != 2 or interrupted["state"] != "INTERRUPTED":
            raise AssertionError(f"Worker interruption was not detected: {interrupted}")
    accepted = client("render-submit", *target)
    deadline = time.monotonic() + 240

    def observe(until):
        while time.monotonic() < deadline:
            item = client("render-status", *target)
            if item["state"] == until:
                return item
            if item["state"] not in {"RUNNING", "QUEUED"}:
                raise RuntimeError(f"Worker reached an unexpected state: {item}")
            time.sleep(0.2)
        raise TimeoutError(f"Worker did not reach {until}")

    active = observe("RUNNING")
    with ThreadPoolExecutor(max_workers=2) as clients:
        repeats = list(clients.map(lambda _: client("render-submit", *target), range(2)))
    completed = observe("COMPLETED")
    replay = client("render-submit", *target)
    store = Store(root)
    try:
        row = store.release(cid, version)
        folder = store.folder(cid, version)
        package = production.validate_package(folder, row)
        technical = media.verify_av(folder / "video.mp4", expected=package["duration"])
        def count(sql, *params):
            return store.db.execute(sql, params).fetchone()[0]
        counts = {
            "jobs": count("SELECT count(*) FROM render_job"),
            "release_versions": count("SELECT count(*) FROM release"),
            "final_mp4s": len(list(store.folder(cid).glob("versions/*/video.mp4"))),
            "starts": count("SELECT count(*) FROM event WHERE kind='render.started'"),
            "completions": count("SELECT count(*) FROM event WHERE kind='render.completed'"),
            "cost_rows": count("SELECT count(*) FROM cost WHERE operation='render_local_external_fee'"),
        }
        expected = dict.fromkeys(counts, 1)
        expected["starts"] += int(crash)
        completion = json.loads(store.db.execute("SELECT payload FROM event WHERE kind='render.completed'").fetchone()[0])
        fee = store.db.execute("SELECT operation, actual_vnd FROM cost WHERE seq=? AND campaign=?",
                               (completion["cost_entry"], cid)).fetchone()
        if counts != expected or replay.get("sha256") != technical["sha256"]:
            raise AssertionError(f"Duplicate or inconsistent output: {counts}")
        if completion["release"] != version or tuple(fee) != ("render_local_external_fee", 0):
            raise AssertionError("Cost does not reconcile to the completed version")
        if crash and completion["cached_scenes"] < 1:
            raise AssertionError("Completed scene was not reused after worker exit")
        report = {"campaign": cid, "version": version, "initial_client_exited": True, "submission": accepted,
                  "worker_after_client_exit": active, "concurrent_replays": repeats, "completion": completed,
                  "sealed_replay": replay, "counts": counts, "media": technical,
                  "interrupted_worker": interrupted, "reused_scenes": completion["cached_scenes"],
                  "external_fee_vnd": fee["actual_vnd"], "cost_entry": completion["cost_entry"]}
        atomic_json(root / "render-job-acceptance.json", report)
        return counts
    finally:
        store.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--brief", required=True, type=Path)
    parser.add_argument("--crash-worker", action="store_true")
    args = parser.parse_args()
    print(json.dumps(verify(args.workspace, args.brief, args.crash_worker), indent=2))
