"""Reconciliation of existing AutoContent posts must never schedule a replacement."""
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from automarketing import news_audit
from automarketing.store import atomic_json


class NewsAuditTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.folder = self.root / "QTC-AC-0123456789abcdef"
        self.folder.mkdir()
        source = self.folder / "source.jpg"
        self.cover = self.folder / "cover.jpg"
        source.write_bytes(b"source fixture")
        self.cover.write_bytes(b"cover fixture")
        cover_sha = hashlib.sha256(self.cover.read_bytes()).hexdigest()
        title, caption = "Bản tin kiểm thử", "Nội dung của bản tin"
        self.copy = {"currentLogoSha256": "a" * 64, "editorial": {
            "facebook_page": {"valid": True, "title": None, "caption": caption},
            "tiktok": {"valid": True, "title": title, "caption": caption},
        }}
        url = "https://example.test/primary"
        self.draft = {"id": self.folder.name, "format": "image", "title": title, "coverSha256": cover_sha,
                      "brandLogo": {"sha256": "a" * 64}, "factSources": [url],
                      "factChecks": [{"claim": caption, "sourceUrl": url}],
                      "asset": {"provider": "owned", "localFile": source.name, "rightsNote": "Fixture produced locally",
                                "originalSha256": hashlib.sha256(source.read_bytes()).hexdigest()},
                      "marketNews": {"coverFact": caption, "date": "2024-01-10", "expiresAt": "2024-01-11T00:00:00Z"}}
        manifest = self.folder / "draft.json"
        atomic_json(manifest, self.draft)
        atomic_json(self.folder / "review.json", {"sha256": hashlib.sha256(manifest.read_bytes()).hexdigest(),
                    "mode": "market-news-automatic", "approvedAt": "2024-01-10T08:00:00Z",
                    "checks": {"facts": True, "rights": True, "preview": True}})
        self.calendar = self.root / "calendar.json"
        self.targets = [{"platform": platform, "account": "News", "id": platform, "status": "scheduled",
                         "marketNews": True, "publishAt": "2024-01-10T11:00:00+07:00", "caption": caption,
                         "title": entry["title"], "shareTopics": ["tài chính"] if platform == "facebook_page" else []}
                        for platform, entry in self.copy["editorial"].items()]
        self.post = {"id": self.folder.name, "label": title, "thumbnailPath": str(self.cover),
                     "thumbnailSha256": cover_sha, "marketNews": self.draft["marketNews"], "targets": self.targets}

    def observe(self):
        atomic_json(self.calendar, {"posts": [self.post]})
        before = self.calendar.read_bytes()
        with patch.object(news_audit.autocheck, "image_checks", return_value=[]), patch.object(
                news_audit.companions, "call_node", return_value=self.copy):
            report = news_audit.audit(self.root, self.root, [self.folder], self.calendar, ["facebook_page:News", "tiktok:News"])
        self.assertEqual(self.calendar.read_bytes(), before)
        return report

    def test_expired_news_is_still_an_exact_match_to_an_earlier_schedule(self):
        report = self.observe()
        self.assertEqual((report["result"], report["matched_scheduled"]), ("MATCHED", 2))
        item = report["items"][0]
        self.assertTrue(item["expired_now"])
        self.assertEqual({row["status"] for row in item["rows"]}, {"SCHEDULED"})

    def test_slot_at_expiry_or_altered_copy_only_affects_one_account(self):
        for key, value in (("publishAt", self.post["marketNews"]["expiresAt"]), ("title", "Sai tiêu đề"),
                           ("caption", "Sai caption"), ("account", "Khác")):
            with self.subTest(key=key), patch.dict(self.targets[1], {key: value}):
                report = self.observe()
                item = report["items"][0]
                self.assertEqual((item["result"], report["matched_scheduled"]), ("PARTIAL", 1))
                self.assertEqual([i["destination"] for i in item["feedback"]], ["tiktok:News"])

    def test_ambiguous_native_rows_are_identified_by_account(self):
        self.targets.append({**self.targets[0], "id": "duplicate"})
        report = self.observe()
        self.assertEqual(report["matched_scheduled"], 1)
        row = report["items"][0]["rows"][0]
        self.assertEqual((row["status"], row["match"]), ("AMBIGUOUS", "MISMATCH"))

    def test_changed_cover_or_approval_invalidates_both_matches(self):
        self.cover.write_bytes(b"different bytes")
        report = self.observe()
        self.assertEqual(report["matched_scheduled"], 0)
        self.assertEqual(report["items"][0]["feedback"][0]["team"], "AutoDesign")
        manifest = self.folder / "draft.json"
        atomic_json(manifest, {**self.draft, "title": "Updated after review"})
        item = self.observe()["items"][0]
        self.assertEqual((item["result"], item["feedback"][0]["team"]), ("NEEDS_ATTENTION", "AutoContent"))
