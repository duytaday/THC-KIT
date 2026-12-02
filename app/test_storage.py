import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

import storage
from storage import MIB, Storage, dump
from workspace import Workspace


@unittest.skipUnless(os.name == "nt", "Native same-handle deletion is Windows-only.")
class StorageHarnessTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.ws = Workspace(Path(self.temp.name))
        self.addCleanup(self.ws.pool.shutdown)
        self.gc = Storage(self.ws)
        self.root = self.ws.root
        self.source = self.file("assets/raw.mp4")
        self.ws.data["assets"]["job"] = {"path": str(self.source), "duration": 60}
        self.ws.data["jobs"]["job"] = {"status": "For review"}
        self.policy()

    def file(self, name, data=b"artifact fixture"):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def policy(self, **changes):
        dump(self.root / "storage-policy.json", {"retention_seconds": dict.fromkeys(storage.COST, 0), **changes})

    def generated(self, kind, name):
        rel = f"disposable/{kind}/{name}.mp4"
        path = self.file(rel)
        self.gc.register(rel, kind, [self.source], job="job", artifact_id=name)
        return rel, path

    def export(self, verdict, eid):
        target = self.file(f"exports/{eid}/edit.mp4")
        digest = storage.sha(target)
        self.file(f"exports/{eid}/qc.json", json.dumps({"bundle": {"edit.mp4": digest}}).encode())
        self.ws.data["exports"].append(dict(id=eid, verdict=verdict, sha256=digest, job="job",
            folder=str(target.parent), created=1, technical={"verified":{"full_decode":True,"sha256":digest}}))
        return target

    def test_safe_cache_preview_scratch_and_protected_groups(self):
        cache_row, cache = self.generated("cache", "free")
        preview_row, preview = self.generated("preview", "outdated")
        ref_row, ref = self.generated("preview", "kept-component")
        self.ws.data["series_studio"] = {"style": {"linked_component": "kept-component"}}
        master = self.export("READY", "a" * 32)
        pending = self.export("NEEDS_REVIEW", "b" * 32)
        scratch = self.file("exports/" + "b" * 32 + "/mixed.mov")
        failed_id = "c" * 32
        failed = self.file("failed/" + failed_id + "/picture-and-voice.mov")
        self.gc.record_failed(failed_id, "job", self.ws.data["assets"]["job"])
        kept = [self.source, master, pending, ref, self.file("unmapped.mov"), self.file("rag/labels.jsonl"),
                self.file("datasets/edit-feedback.json"), self.file("checkpoints/resume.pt"), self.file("models/adapter.bin")]
        plan = self.gc.plan()
        expected = {cache_row, preview_row, scratch.relative_to(self.root).as_posix(), failed.relative_to(self.root).as_posix()}
        self.assertEqual({row["path"] for row in plan["rows"]}, expected)
        result = self.gc.apply(plan["id"])
        self.assertEqual(result["status"], "DONE")
        self.assertEqual(set(result["evicted"]), expected)
        self.assertTrue(all(path.exists() for path in kept))
        self.assertFalse(any(path.exists() for path in (cache, preview, scratch, failed)))
        self.assertEqual(self.ws.data["storage_artifacts"][cache_row]["state"], "EVICTED")
        self.assertTrue(self.gc.verify(plan["id"])["verified_absent"])
        self.assertEqual(self.gc.apply(plan["id"])["new_logical_deleted"], 0)
        self.assertEqual(len(self.gc.history()), 1)

    def test_protect_new_pin_reference_and_replaced_file(self):
        pinned, p = self.generated("cache", "pin")
        replaced, r = self.generated("cache", "replace")
        referenced, x = self.generated("preview", "evidence")
        plan = self.gc.plan()
        self.ws.data["storage_artifacts"][pinned]["pinned"] = True
        self.ws.data["review_evidence"] = {"artifact": str(x)}
        old = r.with_suffix(".old")
        r.rename(old)
        r.write_bytes(b"new")
        self.assertEqual(self.gc.apply(plan["id"])["status"], "PARTIAL")
        self.assertEqual(r.read_bytes(), b"new")
        self.assertTrue(p.exists() and x.exists())

    def test_active_race_uses_workspace_lock(self):
        _, target = self.generated("cache", "race")
        plan = self.gc.plan()
        events = []
        def cleanup():
            events.append(self.gc.apply(plan["id"])["status"])
        with self.ws.lock:
            worker = threading.Thread(target=cleanup)
            worker.start()
            self.ws.data["jobs"]["job"]["status"] = "Queued"
            self.assertTrue(target.exists())
        worker.join(10)
        self.assertEqual(events, ["PARTIAL"])
        self.assertTrue(target.exists())

    def test_open_file_hardlink_and_reparse(self):
        _, busy = self.generated("cache", "busy")
        rel, linked = self.generated("cache", "linked")
        os.link(linked, self.root / "hardlink.mp4")
        plan = self.gc.plan()
        self.assertNotIn(rel, [row["path"] for row in plan["rows"]])
        with busy.open("rb"):
            self.assertEqual(self.gc.apply(plan["id"])["status"], "PARTIAL")
        self.assertTrue(busy.exists() and linked.exists())
        self.assertRaises(ValueError, storage.bounded, self.root, "../outside")

    def test_permission_error_never_forces_delete(self):
        _, target = self.generated("cache", "permission")
        plan = self.gc.plan()
        with patch("storage.WindowsFile.delete", side_effect=PermissionError("access denied")):
            self.assertEqual(self.gc.apply(plan["id"])["status"], "PARTIAL")
        self.assertTrue(target.exists())

    def test_junction_to_external_path(self):
        import subprocess
        with tempfile.TemporaryDirectory() as outside:
            secret = Path(outside) / "keep.mp4"
            secret.write_bytes(b"outside")
            self.file("disposable/cache/placeholder")
            link = self.root / "disposable/cache/junction"
            made = subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/J", str(link), outside], capture_output=True)
            if made.returncode:
                self.skipTest("OS did not permit creating a test-only directory junction.")
            with self.assertRaises(ValueError):
                storage.bounded(self.root, "disposable/cache/junction/keep.mp4")
            inventory = self.gc.status(scan=True)["logical_bytes"]
            self.assertEqual(inventory["UNKNOWN"], len(b"artifact fixture"))
            self.assertTrue(secret.exists())
            link.rmdir()

    def test_ledger_write_failure_and_recovery(self):
        rel, path = self.generated("cache", "recover")
        plan = self.gc.plan()
        with patch("storage.dump", side_effect=OSError("disk full")):
            with self.assertRaises(RuntimeError):
                self.gc.apply(plan["id"])
        self.assertTrue(path.exists())
        real = storage.dump

        def interrupt(filename, value):
            if filename.suffix == ".json" and filename.name.endswith(".journal.json"):
                if value["files"][rel]["status"] == "EVICTED":
                    raise OSError("crashed after unlink")
            real(filename, value)

        with patch("storage.dump", side_effect=interrupt):
            with self.assertRaises(OSError):
                self.gc.apply(plan["id"])
        self.assertFalse(path.exists())
        result = self.gc.apply(plan["id"])
        self.assertEqual(result["status"], "PARTIAL")
        self.assertEqual(result["logical_deleted"], 0)
        self.assertEqual(result["skipped"][rel]["status"], "MISSING_AFTER_INTENT")
        self.assertEqual(self.ws.data["storage_artifacts"][rel]["state"], "EVICTED")

    def test_same_free_space_unlink_and_low_space_admission(self):
        _, target = self.generated("cache", "same-free")
        plan = self.gc.plan()
        with patch("storage.free", return_value=10 * MIB):
            result = self.gc.apply(plan["id"])
        self.assertEqual(result["filesystem_free_delta"], 0)
        self.assertGreater(result["logical_deleted"], 0)
        self.assertFalse(target.exists())
        self.ws.data["jobs"]["job"]["status"] = "Queued"
        self.ws.storage_reservations["other"] = 128 * MIB
        with patch("storage.free", return_value=32 * MIB):
            self.ws.run("job")
        self.assertEqual(self.ws.data["jobs"]["job"]["status"], "BLOCKED_STORAGE")
        self.assertGreater(self.ws.data["jobs"]["job"]["storage"]["shortfall_bytes"], 0)
        self.assertEqual(self.ws.data["jobs"]["job"]["storage"]["reserved_bytes"], 128 * MIB)

    def test_retention_touch_and_source_loss(self):
        rel, target = self.generated("preview", "new")
        self.policy(retention_seconds={"preview": 3600})
        self.assertTrue(self.gc.touch(rel))
        self.assertEqual(self.gc.plan()["rows"], [])
        self.policy()
        self.source.unlink()
        self.assertEqual(self.gc.plan()["rows"], [])
        self.assertTrue(target.exists())

    def test_local_training_blocks_before_spawning_worker(self):
        import asset_models
        folder = self.root / "models/local/fixture"
        folder.mkdir(parents=True)
        configuration = folder / "configuration.json"
        dump(configuration, {"recipe": {"steps": 4}, "code_files": {}})
        dump(self.root / "models/registry.json", {"revision": 0, "runs": {"fixture": {
            "folder": str(folder), "state": "prepared", "configuration_sha256": storage.sha(configuration),
        }}})
        with patch("storage.free", return_value=32 * MIB), patch("asset_models.subprocess.run") as spawn:
            result = asset_models.train(self.root, "fixture", "python")
        self.assertEqual(result["status"], "BLOCKED_STORAGE")
        self.assertEqual(asset_models.registry(self.root)["runs"]["fixture"]["state"], "BLOCKED_STORAGE")
        spawn.assert_not_called()


if __name__ == "__main__":
    unittest.main()
