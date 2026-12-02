"""Regression for editorial coverage and immutable reviews."""
from pathlib import Path
from contextlib import closing
from datetime import datetime, timedelta, timezone
import tempfile
import unittest
from unittest.mock import patch

from automarketing import autotest, planning
from automarketing.store import Store, digest, json_text, load_json


BRIEF = Path(__file__).resolve().parents[1] / "examples" / "automarketing" / "qtc-brief.json"


class AutoTestCoverage(unittest.TestCase):
    def test_old_editorial_evidence_cannot_authorize_new_technical_evidence(self):
        with tempfile.TemporaryDirectory() as folder, closing(Store(folder)) as store:
            cid = planning.register(store, load_json(BRIEF))
            old, current = "a"*64, "b"*64
            opening = datetime.now(timezone.utc)
            at = opening + timedelta(minutes=15)
            closing_at = at + timedelta(minutes=15)
            snapshot = {"release":"fixture-revision", "destination":"facebook_page:QuanTechCap",
                        "publish_at":at.isoformat()}
            payload_hash = digest(snapshot)
            frozen = {"payload_hash":payload_hash, "snapshot_json":json_text(snapshot)}
            store.event(cid, "publication.frozen", {**frozen, "technical_fingerprint":old})
            store.event(cid, "autotest.reviewed", {"payload_hash":payload_hash, "technical_fingerprint":old,
                "verdict":"PASS", "rubric_version":autotest.RUBRIC, "prompt_sha256":autotest.PROMPT_SHA,
                "grader_sha256":autotest.media.sha(Path(autotest.__file__))})
            store.event(cid, "publication.frozen", {**frozen, "technical_fingerprint":current})
            with self.assertRaisesRegex(ValueError, "AutoTest PASS"):
                autotest.require_pass(store, cid, snapshot["release"], snapshot["destination"],
                                      payload_hash, current, opening, closing_at)

    def test_video_requires_visual_and_audio_coverage_and_exact_artifacts(self):
        with tempfile.TemporaryDirectory() as folder, closing(Store(folder)) as store:
            cid = planning.register(store, load_json(BRIEF))
            fp = "a" * 64
            files = {name: digest(name) for name in ("video.mp4", "storyboard.json", "autocontent.json", "thumbnail.jpg")}
            snapshot = {"format": "video", "duration": 60, "files": files, "release": "fixture-revision",
                        "destination": "facebook_page:QuanTechCap", "publish_at": "2999-01-01T00:00:00Z"}
            payload_hash = digest(snapshot)
            store.event(cid, "publication.frozen", {"payload_hash": payload_hash, "technical_fingerprint": fp,
                                                    "snapshot_json": json_text(snapshot)})
            observations = {area: {"result": "PASS", "evidence": "Synthetic contract observation", "sha256": source["sha256"]}
                            for area, source in autotest.review_scope(snapshot).items()}
            observations["video"]["intervals"] = [[0, 1], [10, 11], [59, 60]]
            observations["audio"]["intervals"] = []
            submission = {"payload_hash": payload_hash, "technical_fingerprint": fp,
                          "reviewer_type": "agent", "reviewer": "test fixture",
                          "run_id": "first", "model": "fixture", "rubric_version": autotest.RUBRIC,
                          "prompt_sha256": autotest.PROMPT_SHA, "observations": observations, "findings": []}
            with patch.object(autotest.autocheck, "require_current", return_value={"fingerprint": fp}):
                first = autotest.record(store, cid, submission)
                self.assertEqual(first["verdict"], "INCONCLUSIVE")
                self.assertEqual(first, autotest.record(store, cid, submission))
                observations["audio"]["intervals"] = [[0, 60]]
                observations["video"]["intervals"] = [[0, 24], [24, 60]]
                with self.assertRaisesRegex(ValueError, "different observations"):
                    autotest.record(store, cid, submission)
                observations["image"]["sha256"] = files["video.mp4"]
                with self.assertRaisesRegex(ValueError, "Invalid image"):
                    autotest.record(store, cid, {**submission, "run_id": "stale"})
                observations["image"]["sha256"] = files["thumbnail.jpg"]
                full = autotest.record(store, cid, {**submission, "run_id": "second"})
                self.assertEqual(full["verdict"], "PASS")
                self.assertEqual(full["technical_fingerprint"], fp)
                hard = {"area": "video", "severity": "hard", "location": "0:14", "evidence": "Wrong figure",
                        "fix": "Correct the published chart labels."}
                fail = autotest.record(store, cid, {**submission, "run_id": "third", "findings": [hard]})
                self.assertEqual((fail["verdict"], fail["findings"][0]["owner"], fail["findings"][0]["version"]),
                                 ("FAIL", "THC", snapshot["release"]))

            updated = "b" * 64
            store.event(cid, "publication.frozen", {"payload_hash":payload_hash,
                "technical_fingerprint":updated, "snapshot_json":json_text(snapshot)})
            delayed = {**submission, "run_id":"delayed"}
            with patch.object(autotest.autocheck, "require_current", return_value={"fingerprint":updated}):
                with self.assertRaisesRegex(ValueError, "older technical check"):
                    autotest.record(store, cid, delayed)
                self.assertEqual(autotest.publication_event(store, cid, "autotest.reviewed", payload_hash)["event"],
                                 fail["event"])
                fresh = autotest.record(store, cid, {**delayed, "technical_fingerprint":updated})
                self.assertEqual((fresh["verdict"], fresh["technical_fingerprint"]), ("PASS", updated))
