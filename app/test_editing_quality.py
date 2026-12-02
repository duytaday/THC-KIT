"""Public development/regression fixtures for the editing gate."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from automarketing import editing_quality as gate
from engine import media


class EditingGateTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.movie = self.root / "video.mp4"
        self.movie.write_bytes(b"only used by the deterministic rule fixture")
        self.stream = dict(width=720, height=1280, nb_frames="60", avg_frame_rate="30/1")
        self.shot = dict(start=0, end=60, role="cta", rect=[124,402,448,448])
        self.layout = dict(sha256=media.sha(self.movie), windows=[self.shot])

    def replay(self, failures):
        with patch.object(media,"stream",return_value=self.stream), patch(
                "automarketing.presenter_margin_check.check_panel",
                return_value={"samples":13,"failed_frames":failures}):
            return gate.inspect(self.movie, self.layout)

    def test_good_face_is_accepted(self):
        self.assertEqual(self.replay([])["status"], "PASS")

    def test_crop_report_contains_exact_frame_and_time(self):
        finding, = self.replay([30,35])["findings"]
        self.assertEqual((finding["rule"], finding["location"]), ("presenter.crop", "1.000s"))
        self.assertEqual(finding["observed"]["failed_frames"], [30,35])

    def test_invalid_layouts_fail_closed(self):
        for override in (dict(start=1),dict(end=61),dict(end=59),dict(rect=[710,0,100,100]),dict(role="cutaway")):
            with self.subTest(override=override):
                self.layout["windows"] = [{**self.shot, **override}]
                self.assertEqual(self.replay([])["findings"][0]["rule"], "presenter.evidence")

    def test_stale_master_rejected(self):
        self.movie.write_bytes(b"other master")
        self.assertEqual(self.replay([])["status"], "REWORK")

    def test_missing_layout_for_v11_holds_campaign(self):
        findings = gate.campaign_findings(self.root, {"reference_profile":"qtc-v11-flow@1.0.0"})
        self.assertEqual(findings[0]["rule"],"presenter.evidence")

    def test_handoff_layout_change_is_caught(self):
        (self.root/"presenter-layout.json").write_text(json.dumps(self.layout))
        findings = gate.campaign_findings(self.root, {"presenter_layout_sha256":"0"*64})
        self.assertEqual(findings[0]["rule"],"presenter.evidence")

