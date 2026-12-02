from datetime import datetime
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from automarketing import calendar_binding, diagnostics, facebook_receipt, measurement, planning, reconciliation, tiktok_receipt
from automarketing.store import Store, atomic_json, digest, json_text


class NativeOutcomes(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.store = Store(root / "workspace")
        self.addCleanup(self.store.close)
        brief = json.loads((Path(__file__).resolve().parents[1] / "examples/automarketing/qtc-brief.json").read_text("utf-8"))
        self.cid = planning.register(self.store, {**brief, "kind": "CAMPAIGN_BRIEF"})
        self.rid = planning.plan(self.store, self.cid)
        self.dest = "facebook_page:QuanTechCap"
        self.file = root / "calendar.json"
        self.data = {"accounts": [{"platform":"facebook_page","account":"QuanTechCap",
                                   "url":"https://business.facebook.com/latest/content_calendar?asset_id=123"}], "posts":[]}
        atomic_json(self.file, self.data)
        calendar_binding.bind(self.store, self.cid, self.file, True)
        self.post_id = "123_456"
        self.link = "https://www.facebook.com/QuanTechCap/posts/456"
        self.copy = "Ví dụ chia dữ liệu theo thời gian."
        sha = "a" * 64
        cover = "b" * 64
        gate = {"decision":"PASS", "format":"video", "scope":"campaign", "asset_sha256":sha,
                "files":{"thumbnail.jpg":cover}, "destinations":{self.dest:{"decision":"PASS","caption":self.copy,"title":None}}}
        fp = digest(gate)
        gate["fingerprint"] = fp
        self.store.db.execute("UPDATE release SET sha=? WHERE campaign=? AND id=?", (sha,self.cid,self.rid))
        self.store.db.execute("INSERT INTO autocheck_run(campaign,release,fingerprint,report,at) VALUES(?,?,?,?,?)",
                              (self.cid,self.rid,fp,json_text(gate),"2026-11-25T00:00:00Z"))
        pid = "AC-" + digest([self.cid,self.rid,self.dest])[:28]
        row = {"key":pid+"/d1","platform":"facebook_page","account":"QuanTechCap","status":"ready"}
        receipt = {"release":self.rid,"fingerprint":fp,"sha256":sha,"calendar":str(self.file),"rows":[row]}
        atomic_json(self.store.folder(self.cid,self.rid)/"autopost-receipt.json",receipt)
        self.target = {"id":"d1","platform":"facebook_page","account":"QuanTechCap","caption":self.copy,"title":None,
                       "publishAt":"2026-11-25T08:00:00Z"}
        self.post = {"id":pid,"sha256":sha,"thumbnailSha256":cover,"label":"QTC","targets":[self.target],
                     "autoCheck":{"campaign":self.cid,"version":self.rid,"fingerprint":fp}}
        self.data["posts"].append(self.post)
        self.update_status("scheduled",self.link)
        self.provider = {"id":self.post_id,"from":{"id":"123"},"message":self.copy,"is_published":True,
                         "is_hidden":False,"privacy":{"value":"EVERYONE"},"permalink_url":self.link,
                         "created_time":"2024-11-25T08:00:00Z"}

    def update_status(self, status, url):
        self.target.update(status=status, history=[{"status":status,"url":url,"recordedAt":"2026-11-25T08:02:00Z"}])
        atomic_json(self.file,self.data)

    def observe(self):
        return measurement.report(self.store,self.cid)

    def verify(self, response):
        with patch.object(facebook_receipt,"fetch_page_post",return_value=response):
            return facebook_receipt.verify(self.store,self.cid,self.rid,self.dest,self.post_id,"v27.0")

    def test_pending_thc_handoff_becomes_stale_after_retake(self):
        slot, script_hash, take = "presenter-slot", "1" * 64, "2" * 64
        spec = json.loads(self.store.release(self.cid, self.rid)["spec"])
        spec.update(recipe="thc-existing-master", weekly_slot=slot,
                    source={"script_sha256": script_hash, "recording_sha256": take})
        self.store.db.execute("UPDATE release SET spec=? WHERE campaign=? AND id=?",
                              (json_text(spec), self.cid, self.rid))
        self.store.db.execute(
            "INSERT INTO editorial_slot(campaign,id,day,format,topic_key,copy_key,assignment) VALUES(?,?,?,?,?,?,?)",
            (self.cid, slot, "2026-11-30", "video", slot, slot, "{}"),
        )
        self.store.db.execute(
            "INSERT INTO presenter_delivery(campaign,slot,script_hash,operator,receipt) VALUES(?,?,?,?,?)",
            (self.cid, slot, script_hash, "Fixture", json_text({"sha256": take})),
        )
        self.update_status("awaiting_review", None)
        current, = reconciliation.campaign_rows(self.store, self.cid)
        self.assertEqual(current["status"], "AWAITING_REVIEW")
        calendar_bytes = self.file.read_bytes()
        self.store.db.execute("UPDATE presenter_delivery SET receipt=? WHERE campaign=? AND slot=?",
                              (json_text({"sha256": "3" * 64}), self.cid, slot))
        stale, = reconciliation.campaign_rows(self.store, self.cid)
        self.assertEqual(stale["status"], "STALE_HANDOFF")
        self.assertEqual(stale["reason"], "SUPERSEDED_RECORDING")
        self.assertEqual(stale["key"], current["key"])
        self.assertEqual(self.file.read_bytes(), calendar_bytes)

    def test_pending_handoff_with_a_review_hold_is_stale(self):
        self.update_status("ready", None)
        queued, = reconciliation.campaign_rows(self.store, self.cid)
        self.assertEqual(queued["status"], "QUEUED")
        before = self.file.read_bytes()
        self.store.db.execute("UPDATE release SET state='CHANGES_REQUESTED' WHERE campaign=? AND id=?",
                              (self.cid, self.rid))
        held, = reconciliation.campaign_rows(self.store, self.cid)
        self.assertEqual((held["status"], held["reason"]), ("STALE_HANDOFF", "CHANGES_REQUESTED"))
        self.assertEqual(self.file.read_bytes(), before)

    def test_schedule_and_native_claim_never_count_as_provider_confirmation(self):
        before = self.file.read_bytes()
        snap = reconciliation.inspect_calendar(self.file,[self.dest])
        self.assertEqual(snap["counts"][self.dest],{"SCHEDULED":1})
        self.assertEqual(self.observe()["counts"]["native_scheduled"],1)
        with self.assertRaises(ValueError):
            self.verify(self.provider)
        self.assertEqual(self.file.read_bytes(),before)
        self.update_status("published","https://business.facebook.com/latest/content_calendar?asset_id=123")
        report = self.observe()
        self.assertEqual(report["counts"]["native_reported_public"],1)
        self.assertEqual(report["counts"]["public_confirmations"],0)
        with self.assertRaises(ValueError):
            self.verify(self.provider)

    def test_pilot_reports_stale_media_and_copy_on_an_already_scheduled_row(self):
        gate = diagnostics.autocheck.latest(self.store, self.cid, self.rid)
        self.post["sha256"] = "c" * 64
        self.target["caption"] = "Copy for a different version."
        atomic_json(self.file, self.data)
        before = self.file.read_bytes()
        with (patch.object(diagnostics, "inspect", return_value={"result": "PASS", "checks": {}}),
              patch.object(diagnostics.autocheck, "require_current", return_value=gate),
              patch.object(diagnostics, "call_node") as node):
            report = diagnostics.pilot_check(self.store, self.cid, self.rid, self.dest, self.file.parent)
        node.assert_not_called()
        self.assertEqual(report["result"], "ACTION_REQUIRED")
        self.assertEqual(report["checks"]["calendar_row"]["status"], "SCHEDULED")
        identity = report["checks"]["handoff_identity"]
        self.assertFalse(identity["ok"])
        self.assertEqual(identity["mismatches"], ["VIDEO_SHA256", "CAPTION"])
        self.assertEqual(identity["expected_video_sha256"], "a" * 64)
        self.assertEqual(identity["calendar_video_sha256"], "c" * 64)
        self.assertEqual(self.file.read_bytes(), before)

    def test_verified_post_and_reading_are_bound_and_idempotent(self):
        self.update_status("published",self.link)
        original = self.file.read_bytes()
        first = self.verify(self.provider)
        self.assertTrue(first["public"])
        self.assertEqual(first,self.verify(self.provider))
        count = self.store.db.execute("SELECT COUNT(*) FROM event WHERE kind='publication.observed'").fetchone()[0]
        self.assertEqual(count,1)
        report = self.observe()
        self.assertEqual(report["counts"]["public_confirmations"],1)
        self.assertEqual(report["native_destinations"][0]["provider_id"],self.post_id)
        reading = {"id":"real-views","kind":"observed","destination":self.dest,"release":self.rid,
                   "provider_id":self.post_id,"as_of":"2026-11-25T09:00:00Z","metric":"views","value":12,
                   "attribution":"platform_reported","source":"Lượt xem trong Meta Insights, đúng ID bài."}
        self.assertEqual(measurement.record(self.store,self.cid,reading),"real-views")
        for change in ({"as_of":"2020-01-01T00:00:00Z"},{"destination":"facebook_page:Other"},{"release":"other"},
                       {"kind":"fixture"},{"provider_id":"123_000"}):
            with self.subTest(change=change),self.assertRaises(ValueError):
                measurement.record(self.store,self.cid,{**reading,**change,"id":"bad"})
        self.assertEqual(original,self.file.read_bytes())
        self.assertFalse(self.verify({**self.provider,"is_published":False})["public"])
        self.assertEqual(self.observe()["counts"]["public_confirmations"],0)

    def test_three_account_deliveries_of_one_creative_are_one_distribution(self):
        rows = [{"release": self.rid, "scope": "campaign", "destination": dest, "status": "SCHEDULED"}
                for dest in (self.dest, "tiktok:Q", "youtube:Q")]
        rows.append(dict(rows[0]))
        rows.append({**rows[0], "scope": "test", "destination": "tiktok:Other"})
        with patch.object(measurement, "campaign_rows", return_value=rows):
            counts = self.observe()["counts"]
        self.assertEqual((counts["original_videos"], counts["posting_batches"], counts["destination_rows"]), (1, 1, 3))
        self.assertEqual((counts["native_scheduled"], counts["public_confirmations"]), (3, 0))

    def test_private_hidden_or_changed_copy_needs_reconciliation(self):
        self.update_status("published",self.link)
        for change in ({"privacy":{}},{"is_hidden":True},{"targeting":{"countries":["VN"]}},
                       {"message":"different"},{"is_published":False},{"created_time":"malformed"}):
            with self.subTest(change=change):
                receipt=self.verify({**self.provider,**change})
                self.assertFalse(receipt["public"])
                self.assertEqual(self.observe()["counts"]["public_confirmations"],0)
        for change in ({"from":{"id":"987"}},{"permalink_url":"https://www.facebook.com/Other/posts/655"},
                       {"permalink_url":"https://facebook.com.example.net/QuanTechCap/posts/456"},{"id":"123_999"}):
            with self.subTest(change=change),self.assertRaises(ValueError):
                self.verify({**self.provider,**change})

    def test_unrelated_history_scope_and_changed_handoff_never_leak(self):
        self.update_status("published",self.link)
        self.verify(self.provider)
        for obj,field,new in ((self.post,"sha256","c"*64),(self.post,"thumbnailSha256","d"*64),
                              (self.target,"account","Other"),(self.target,"caption","different")):
            old=obj[field]
            obj[field]=new
            atomic_json(self.file,self.data)
            report=self.observe()
            self.assertEqual(report["native_destinations"][0]["status"],"HANDOFF_MISMATCH")
            self.assertEqual(report["counts"]["public_confirmations"],0)
            obj[field]=old
        self.update_status("needs_review",self.link)
        self.assertEqual(self.observe()["counts"]["public_confirmations"],0)
        self.update_status("published",self.link)
        self.store.db.execute("UPDATE autocheck_run SET report=json_set(report,'$.scope','test')")
        self.assertEqual(self.observe()["counts"]["public_confirmations"],0)
        with self.assertRaises(ValueError):
            self.verify(self.provider)
        self.data["posts"]=[]
        atomic_json(self.file,self.data)
        self.assertEqual(self.observe()["native_destinations"][0]["status"],"MISSING_FROM_CALENDAR")
        self.file.unlink()
        self.assertEqual(self.observe()["native_destinations"][0]["status"],"CALENDAR_UNAVAILABLE")

    def test_unknown_account_or_duplicate_native_key_is_not_counted(self):
        with self.assertRaisesRegex(ValueError,"Unknown native account"):
            reconciliation.inspect_calendar(self.file,["facebook_page:Other"])
        self.data["posts"].append(self.post)
        atomic_json(self.file,self.data)
        with self.assertRaisesRegex(ValueError,"Ambiguous"):
            reconciliation.inspect_calendar(self.file,[self.dest])
        self.assertEqual(self.observe()["native_destinations"][0]["status"],"CALENDAR_UNAVAILABLE")

    def test_a_stale_status_in_the_journal_cannot_bind_provider_evidence(self):
        self.update_status("published", self.link)
        self.verify(self.provider)
        self.target["history"].append({"status": "needs_review", "url": self.link})
        atomic_json(self.file, self.data)
        self.assertEqual(self.observe()["counts"]["public_confirmations"], 0)
        with self.assertRaises(ValueError):
            self.verify(self.provider)
        self.assertIsNone(reconciliation.facebook_link("https://[bad/posts/42"))
        self.post["targets"] = [None]
        atomic_json(self.file, self.data)
        with self.assertRaises(ValueError):
            reconciliation.inspect_calendar(self.file, [self.dest])

    def test_older_receipt_without_account_or_native_key_is_reconcilable(self):
        from automarketing.workflow import progress
        path = self.store.folder(self.cid, self.rid) / "autopost-receipt.json"
        saved = json.loads(path.read_text(encoding="utf-8"))
        saved["rows"] = [{"platform": "facebook_page", "status": "ready"}]
        atomic_json(path, saved)
        observation = self.observe()
        self.assertEqual(observation["native_destinations"][0]["status"], "NEEDS_RECONCILIATION")
        self.assertEqual(observation["counts"]["public_confirmations"], 0)
        self.assertEqual(progress(self.store, self.cid, self.store.release(self.cid, self.rid))["action"], "RECONCILE")

    def test_read_api_validates_inputs_before_network(self):
        with patch.dict("os.environ",{},clear=True), patch.object(facebook_receipt,"build_opener") as client:
            for key,version in (("x/y","v27.0"),("123_456","v27.0/else"),("123_456","v27.0")):
                with self.assertRaises(ValueError):
                    facebook_receipt.fetch_page_post(key,version)
            client.assert_not_called()

    def tiktok_dispatch(self):
        dest = "tiktok:QuantechCap"
        post_id = "7180000000000000011"
        link = "https://www.tiktok.com/@quantechcap/video/" + post_id
        issued = "2026-11-25T07:58:00Z"
        sha, cover, manifest = "a" * 64, "b" * 64, "c" * 64
        fp = "d" * 64
        post = "AC-" + digest([self.cid, self.rid, dest])[:28]
        key = post + "/d1"
        target = {**self.target, "platform": "tiktok", "account": "QuantechCap"}
        snapshot = {"schema_version": "amos-publication/1", "campaign": self.cid, "release": self.rid,
                    "destination": dest, "asset_sha256": sha, "manifest_sha256": manifest, "format": "video",
                    "files": {"thumbnail.jpg": cover}, "metadata": {"caption": self.copy, "title": None, "label": "QTC"},
                    "publish_at": target["publishAt"], "visibility": "public", "market_news": None}
        payload_hash = digest(snapshot)
        with patch("automarketing.store.utc", return_value=issued):
            self.store.event(self.cid, "publication.frozen", {"payload_hash": payload_hash,
                             "snapshot_json": json_text(snapshot), "technical_fingerprint": fp})
            self.store.event(self.cid, "autotest.reviewed", {"payload_hash": payload_hash,
                             "technical_fingerprint": fp, "verdict": "PASS", "reviewer_type": "agent"})
            review = self.store.db.execute("SELECT max(seq) FROM event").fetchone()[0]
            self.store.event(self.cid, "publish.granted", {"id": "fixture-grant", "action": "organic_publish",
                             "spend_vnd": 0, "calendar": str(self.file),
                             "from": issued, "until": "2026-11-25T12:00:00Z",
                             "releases": {self.rid: {"fingerprint": fp, "destinations": [dest],
                                                    "packages": {dest: {"payload_hash": payload_hash, "editorial_event": review}}}}})
            grant = self.store.db.execute("SELECT max(seq) FROM event").fetchone()[0]
        self.store.db.execute("UPDATE release SET manifest_sha=? WHERE campaign=? AND id=?", (manifest, self.cid, self.rid))
        trace = {"schema_version": "amos-dispatch/1", "operation_id": "op-" + digest([self.cid, self.rid, dest, key])[:24],
                 "target_key": key, "version": self.rid, "destination": dest, "technical_fingerprint": fp,
                 "payload_hash": payload_hash, "editorial_event": review, "grant_id": "fixture-grant",
                 "grant_event": grant, "checked_at": issued, "ledger_seq": grant}
        published = {"status": "published", "url": link, "recordedAt": "2026-11-25T08:02:00Z"}
        target.update(status="published", history=[{"status": "submitting", "recordedAt": issued, "amosDispatch": trace}, published])
        body = {**self.post, "id": post, "targets": [target], "autoCheck": {**self.post["autoCheck"], "fingerprint": fp}}
        calendar = {"accounts": [{"platform": "tiktok", "account": "QuantechCap", "url": "https://www.tiktok.com/@quantechcap"}],
                    "posts": [body]}
        atomic_json(self.file, calendar)
        atomic_json(self.store.folder(self.cid, self.rid) / "autopost-receipt.json",
                    {"release": self.rid, "fingerprint": fp, "sha256": sha, "calendar": str(self.file),
                     "rows": [{"key": key, "platform": "tiktok", "account": "QuantechCap"}]})
        video = {"id": post_id, "share_url": link + "?share_app_id=123", "video_description": self.copy,
                 "create_time": int(datetime.fromisoformat("2026-11-25T08:01:00+00:00").timestamp()),
                 "view_count": 0, "like_count": 2, "comment_count": None}
        return calendar, dest, video

    def test_tiktok_provider_receipt_and_null_counters(self):
        calendar, dest, video = self.tiktok_dispatch()
        before = self.file.read_bytes()
        row, = reconciliation.campaign_rows(self.store, self.cid)
        self.assertEqual((row["status"], row["trace_status"]), ("REPORTED_PUBLISHED", "BOUND"))
        with patch.object(tiktok_receipt, "fetch_owned_video", return_value=video) as fetch:
            self.assertRaisesRegex(ValueError, "exact TikTok video", tiktok_receipt.verify, self.store, self.cid,
                                   self.rid, dest, "12345")
            fetch.assert_not_called()
            receipt = tiktok_receipt.verify(self.store, self.cid, self.rid, dest, video["id"])
            self.assertEqual(receipt, tiktok_receipt.verify(self.store, self.cid, self.rid, dest, video["id"]))
        self.assertTrue(receipt["public"])
        self.assertEqual(receipt["coverage"]["media"], "NOT_OBSERVED")
        verified, = reconciliation.campaign_rows(self.store, self.cid)
        self.assertEqual((verified["status"], verified["provider_id"]), ("VERIFIED_PUBLIC", video["id"]))
        self.assertEqual(verified["provider_counters"]["values"], {"views": 0, "likes": 2, "comments": None, "shares": None})
        self.assertEqual(verified["provider_counters"]["kind"], "lifetime_at_observation")
        self.assertEqual((self.observe()["counts"]["public_confirmations"], self.observe()["measurements"]), (1, []))
        self.assertEqual(before, self.file.read_bytes())
        with patch.object(tiktok_receipt, "fetch_owned_video", return_value=None):
            removed = tiktok_receipt.verify(self.store, self.cid, self.rid, dest, video["id"])
        self.assertEqual(removed["reasons"], ["video_not_returned"])
        self.assertEqual(self.observe()["counts"]["public_confirmations"], 0)

        calendar["posts"][0]["targets"][0]["history"].pop(0)
        atomic_json(self.file, calendar)
        with patch.object(tiktok_receipt, "fetch_owned_video") as fetch, self.assertRaises(ValueError):
            tiktok_receipt.verify(self.store, self.cid, self.rid, dest, video["id"])
        fetch.assert_not_called()

    def test_tiktok_display_requires_matching_profile_before_query(self):
        with (patch.dict("os.environ", {"AMOS_TIKTOK_READ_TOKEN": "test-read-token"}),
              patch.object(tiktok_receipt, "_read", return_value={"user": {"username": "other", "open_id": "test"}}) as read):
            with self.assertRaisesRegex(ValueError, "different or unidentified"):
                tiktok_receipt.fetch_owned_video("7180000000000000011", "quantechcap")
            read.assert_called_once_with("test-read-token", "user/info", "open_id,username")

    def test_tiktok_shared_post_id_keeps_its_original_release(self):
        _, dest, video = self.tiktok_dispatch()
        other = planning.plan(self.store, self.cid, angle="debug")
        self.store.db.execute("INSERT INTO provider_receipt VALUES(?,?,?,?,?)",
                              (self.cid, other, dest, video["id"], "{}"))
        with patch.object(tiktok_receipt, "fetch_owned_video", return_value=video):
            with self.assertRaisesRegex(ValueError, "already bound"):
                tiktok_receipt.verify(self.store, self.cid, self.rid, dest, video["id"])
        saved = self.store.db.execute("SELECT release FROM provider_receipt WHERE provider_id=?", (video["id"],)).fetchone()
        self.assertEqual(saved[0], other)
