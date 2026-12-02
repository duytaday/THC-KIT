import csv
from datetime import date, timedelta
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from automarketing import companions, distribution as dist, experiments, intake, measurement, planning, production, publication_audit, workflow
from automarketing.store import Store, atomic_json, digest, load_json
import delivery_registry
from engine import media
from workspace_binding import remember

BRIEF=Path(__file__).resolve().parents[1]/"examples/automarketing/qtc-brief.json"
AT="2026-11-25T09:00:00+00:00"


class MarketingTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.s=Store(self.root)
        self.addCleanup(self.s.close)
        self.brief=load_json(BRIEF)
        self.cid=planning.register(self.s,self.brief)
        self.rid=planning.plan(self.s,self.cid)
        self.folder=self.s.folder(self.cid,self.rid)
        self.targets=self.brief["destinations"]

    def ready(self):
        # Stub bytes here exercise the ledger only. The separate public CLI acceptance decodes a real MP4.
        (self.folder/"video.mp4").write_bytes(b"media-fixture")
        atomic_json(self.folder/"post-copy.json",self.brief["post_copy"])
        files={k:media.sha(self.folder/k) for k in ("video.mp4","post-copy.json")}
        m={"files":files,"pickups":[],"video_sha256":files["video.mp4"]}
        atomic_json(self.folder/"package.json",m)
        self.sha=m["video_sha256"]
        self.msha=digest(m)
        self.s.db.execute("UPDATE release SET sha=?, manifest_sha=?, state='NEEDS_REVIEW'",(self.sha,self.msha))
        self.policy={"from":"2026-11-24T00:00:00Z","until":"2026-11-27T00:00:00Z",
                     "campaign":self.cid,"manifest_sha":self.msha,"mode":"sandbox","action":"simulate_publish",
                     "destinations":self.targets,"copy_sha":digest(dist.canonical_copy(self.s,self.cid,self.rid))}

    def approve(self):
        return dist.review(self.s,self.cid,self.rid,self.sha,self.msha,"test","TEST_APPROVED","Harness decision")

    def batch(self,targets=None):
        return dist.schedule(self.s,self.cid,self.rid,"batch1",targets or self.targets,AT,self.policy,AT)

    def test_native_evidence_keeps_one_local_video_and_two_unmanaged_publications(self):
        source, mix = self.root/"thc.mp4", self.root/"mix.mp4"
        source.write_bytes(b"source fixture")
        mix.write_bytes(b"mixed fixture")
        path = self.root/"native-calendar.json"
        targets = [
            {"id":"fb", "platform":"facebook_page", "account":"Quantechcap",
             "caption":"Bài kiểm thử. #qtc", "status":"published",
             "history":[{"status":"published","url":"https://www.facebook.com/reel/123","recordedAt":AT}]},
            {"id":"tt", "platform":"tiktok", "account":"@qtc",
             "caption":"Bài kiểm thử. #qtc", "status":"published",
             "history":[{"status":"published","url":"https://www.tiktok.com/@qtc/video/456","recordedAt":AT}]},
        ]
        atomic_json(path, {"posts":[{"id":"episode","videoPath":str(mix),"sha256":media.sha(mix),
            "music":{"sourceVideoPath":str(source),"sourceSha256":media.sha(source)}, "targets":targets}]})
        keys = ["episode/fb","episode/tt"]
        observed = [{"key":keys[0],"account":"Quantechcap","url":targets[0]["history"][0]["url"],
                     "observed_at":AT, "caption":"Bài kiểm thử.", "caption_scope":"body", "visibility":"public"}]
        initial = path.read_bytes()
        atomic_json(self.root/"workspace.json", {"assets":{"thc-source":{"path":str(source),
            "source_sha256":media.sha(source)}}, "exports":[]})
        result = publication_audit.native_evidence(path, keys, observed, self.root)
        self.assertEqual(result["counts"], {"journal_rows":2,"local_payload_rows":2,
            "distinct_local_video_payloads":1,"browser_caption_matches":1})
        self.assertEqual(result["rows"][0]["music_source"]["status"],"MATCH")
        self.assertIsNone(result["rows"][0]["amos_release"])
        self.assertIsNone(result["rows"][1]["browser"])
        links = result["thc_registry"]["links"]
        self.assertEqual([(v["kind"], v["id"], v["status"]) for v in links], [("SOURCE_ASSET","thc-source","MATCH")])
        self.assertEqual(result, publication_audit.native_evidence(path, keys, observed, self.root))
        with self.assertRaisesRegex(ValueError, "account or direct post URL"):
            publication_audit.native_evidence(path, keys, [{**observed[0],"url":"https://www.facebook.com/reel/124"}])
        mix.write_bytes(b"replaced only on disk")
        wrong = publication_audit.native_evidence(path, keys, [{**observed[0],"caption":"Sai nội dung."}])
        self.assertEqual(wrong["rows"][0]["local_payload"]["status"],"HASH_MISMATCH")
        self.assertEqual(wrong["rows"][0]["browser"]["caption_status"],"MISMATCH")
        self.assertEqual(path.read_bytes(),initial)
        self.assertEqual(self.s.db.execute("SELECT count(*) FROM provider_receipt").fetchone()[0],0)

    def test_pending_calendar_checks_the_pinned_thc_version_separately_from_its_mix_and_review(self):
        source = self.root / "thc.mp4"
        mix = self.root / "mix.mp4"
        cover = self.root / "cover.jpg"
        source.write_bytes(b"intended THC version")
        mix.write_bytes(b"mixed payload")
        cover.write_bytes(b"cover fixture")
        calendar = self.root / "native-calendar.json"
        sha = media.sha(source)
        atomic_json(self.root / "workspace.json", {"assets": {
            "thc-source": {"path": str(source), "source_sha256": sha}}, "exports": []})
        target = {"id": "fb", "platform": "facebook_page", "account": "Quantechcap",
                  "status": "scheduled", "publishAt": AT}
        post = {"id": "episode", "targets": [target], "videoPath": str(mix), "sha256": media.sha(mix),
                "thumbnailPath": str(cover), "thumbnailSha256": media.sha(cover),
                "music": {"sourceVideoPath": str(source), "sourceSha256": sha},
                "localReview": {"verdict": "READY", "sha256": media.sha(mix)}}
        atomic_json(calendar, {"posts": [post]})
        initial = calendar.read_bytes()
        report = publication_audit.calendar_thc_preflight(calendar, ["episode/fb"], self.root, sha)
        self.assertEqual(report["result"], "MATCH")
        self.assertEqual(report["rows"][0]["status"], "SCHEDULED")
        self.assertEqual(report["rows"][0]["native_review_sha256"], media.sha(mix))
        self.assertEqual(calendar.read_bytes(), initial)
        exact = publication_audit.calendar_thc_preflight(
            calendar, ["episode/fb"], self.root, sha, expected_payload_sha256=media.sha(mix))
        self.assertEqual(exact["result"], "MATCH")
        wrong_mix = publication_audit.calendar_thc_preflight(
            calendar, ["episode/fb"], self.root, sha, expected_payload_sha256=sha)
        self.assertEqual(wrong_mix["result"], "ACTION_REQUIRED")
        self.assertEqual(wrong_mix["rows"][0]["findings"], ["DIFFERENT_DELIVERY_MP4"])
        self.assertEqual(calendar.read_bytes(), initial)
        with self.assertRaisesRegex(ValueError, "recorded publication event"):
            publication_audit.native_evidence(calendar, ["episode/fb"], [])

        stale = self.root / "stale.mp4"
        stale.write_bytes(b"older THC version")
        post["music"] = {"sourceVideoPath": str(stale), "sourceSha256": media.sha(stale)}
        atomic_json(calendar, {"posts": [post]})
        report = publication_audit.calendar_thc_preflight(calendar, ["episode/fb"], self.root, sha)
        self.assertEqual(report["result"], "ACTION_REQUIRED")
        self.assertEqual(report["rows"][0]["findings"], ["DIFFERENT_THC_VERSION"])
        self.assertEqual(report["rows"][0]["local_payload"]["status"], "MATCH")
        mix.write_bytes(b"payload replaced under same filename")
        source.unlink()
        report = publication_audit.calendar_thc_preflight(calendar, ["episode/fb"], self.root, sha)
        self.assertEqual(set(report["rows"][0]["findings"]),
                         {"PAYLOAD_HASH_MISMATCH", "DIFFERENT_THC_VERSION", "INTENDED_THC_VERSION_UNVERIFIED"})
        target["status"] = "published"
        atomic_json(calendar, {"posts": [post]})
        with self.assertRaisesRegex(ValueError, "pending review, submission or publication"):
            publication_audit.calendar_thc_preflight(calendar, ["episode/fb"], self.root, sha)

    def test_native_metrics_binds_exact_post_and_distinguishes_zero_from_missing(self):
        url = "https://www.tiktok.com/@qtc/video/456"
        row = {"key":"episode/tt", "platform":"tiktok", "account":"@qtc", "destination":"tiktok:@qtc",
               "local_payload":{"status":"MATCH", "sha256":"a"*64},
               "browser":{"permalink":url, "caption_status":"MATCH", "observed_at":AT}}
        evidence = {"scope":"native_publication_observations", "rows":[row]}
        sample = {"key":"episode/tt", "as_of":AT,
                  "metrics":{"views":{"value":12,"label":"Views on exact video tile","source_url":"https://www.tiktok.com/@qtc"},
                             "comments":{"value":0,"label":"Comments","source_url":url}}}
        report = measurement.native_post_metrics(evidence,[sample])
        result = report["rows"][0]
        self.assertEqual(result["provider_post_id"], "456")
        self.assertEqual(result["local_asset_sha256"], "a"*64)
        self.assertEqual(result["metrics"]["comments"]["value"], 0)
        self.assertEqual(result["metrics"]["comments"]["status"], "OBSERVED")
        self.assertIsNone(result["metrics"]["saves"]["value"])
        self.assertEqual(result["metrics"]["saves"]["status"], "UNAVAILABLE")
        sample["metrics"]["comments"]["source_url"] = "https://www.tiktok.com/@qtc/video/457"
        with self.assertRaisesRegex(ValueError, "counter source"):
            measurement.native_post_metrics(evidence,[sample])
        row["browser"]["caption_status"] = "MISMATCH"
        with self.assertRaisesRegex(ValueError, "before recording"):
            measurement.native_post_metrics(evidence,[sample])

    def test_native_cta_draft_requires_the_exact_counter_receipt_and_current_thc_bytes(self):
        source = self.root / "before-mix.mp4"
        master = self.root / "released-mix.mp4"
        source.write_bytes(b"bytes before mixing")
        master.write_bytes(b"bytes used by calendar")
        source_sha, master_sha = media.sha(source), media.sha(master)
        atomic_json(self.root / "workspace.json", {"assets":{"source": {
            "path":str(source), "source_sha256":source_sha}}, "exports":[]})
        key, url = "episode/tt", "https://www.tiktok.com/@qtc/video/456"
        row = {"key":key, "platform":"tiktok", "account":"@qtc", "destination":"tiktok:@qtc",
               "format":"video", "status":"REPORTED_PUBLISHED",
               "local_payload":{"status":"MATCH", "sha256":master_sha, "path":str(master)},
               "music_source":{"status":"MATCH", "sha256":source_sha, "path":str(source)},
               "browser":{"permalink":url, "caption_status":"MATCH", "observed_at":AT, "visibility":"unknown"}}
        facebook = {**row, "key":"episode/fb", "platform":"facebook_page", "account":"QTC",
                    "destination":"facebook_page:QTC",
                    "browser":{**row["browser"], "permalink":"https://www.facebook.com/reel/123"}}
        evidence = {"scope":"native_publication_observations", "rows":[row, facebook],
                    "thc_registry":publication_audit.thc_media_links(self.root, [row], {})}
        evidence_file, counters_file = self.root/"evidence.json", self.root/"counters.json"
        atomic_json(evidence_file, evidence)
        counters = measurement.native_post_metrics(evidence, [
            {"key":key, "as_of":AT, "metrics":{"views":{"value":12,"source_url":url,"label":"Views"}}},
            {"key":facebook["key"], "as_of":AT, "metrics":{}},
        ])
        atomic_json(counters_file, {**counters, "publication_evidence":{"sha256":media.sha(evidence_file)}})
        design = dict(hypothesis="A specific exercise may help.", control_cta="Ask a question.",
                      challenger_cta="Invite to an exercise.", min_views=None, window_hours=72)
        def draft(**options):
            return experiments.draft_observed_cta(evidence_file, counters_file, key, design, **options)

        result = draft()
        self.assertEqual(result, draft())
        self.assertEqual(result["reference"]["local_asset_sha256"], master_sha)
        self.assertEqual(result["reference"]["thc_links"][0]["sha256"], source_sha)
        self.assertEqual(result["reference"]["metrics"]["views"]["value"], 12)
        self.assertIsNone(result["analysis"]["winner"])
        self.assertIsNone(result["analysis"]["verified_community_joins"])
        self.assertEqual([post["key"] for post in result["other_posts_of_same_mp4"]], [facebook["key"]])
        self.assertEqual(result["measurement"]["destination"], "tiktok:@qtc")
        invalid = load_json(counters_file)
        invalid["rows"][0]["local_asset_sha256"] = source_sha
        original = counters_file.read_bytes()
        atomic_json(counters_file, invalid)
        with self.assertRaisesRegex(ValueError, "counters no longer match"):
            draft()
        counters_file.write_bytes(original)
        archived = self.root / "delivered-copy.mp4"
        archived.write_bytes(master.read_bytes())
        master.write_bytes(b"replaced mix")
        with self.assertRaisesRegex(ValueError, "MP4 could not be verified"):
            draft()
        with self.assertRaisesRegex(ValueError, "archived MP4 must match.*HASH_MISMATCH"):
            draft(archived_mp4=source)
        master.unlink()
        recovered = draft(archived_mp4=archived)
        self.assertEqual(recovered, draft(archived_mp4=archived))
        self.assertEqual(recovered["reference"]["mp4"]["path"], str(archived))
        self.assertEqual(recovered["reference"]["mp4"]["sha256"], master_sha)
        self.assertEqual(recovered["reference"]["mp4"]["calendar_location"]["path"], str(master))
        self.assertEqual(recovered["reference"]["mp4"]["calendar_location"]["status"], "FILE_NOT_FOUND")
        self.assertEqual(recovered["reference"]["metrics"], result["reference"]["metrics"])
        self.assertEqual(recovered["reference"]["thc_links"], result["reference"]["thc_links"])
        self.assertNotEqual(recovered["id"], result["id"])

    def test_intake_identity_and_scene_patch(self):
        self.assertEqual(self.rid,planning.plan(self.s,self.cid))
        self.assertNotEqual(self.rid,planning.plan(self.s,self.cid,changes={"scene":"first","set":{"caption":"Một thay đổi."}}))
        self.assertRaises(ValueError,planning.register,self.s,{**self.brief,"objective":"Khác"})
        self.assertRaises(ValueError,planning.plan,self.s,self.cid,changes={"scene":"unknown","set":{"line":"New"}})
        self.assertEqual("NEEDS_RESEARCH",intake.intake(self.s,"unknown","Trồng nấm hữu cơ",[BRIEF])["status"])
        self.assertEqual("PLANNED",intake.intake(self.s,"new","Backtest theo thời gian",[BRIEF])["status"])

    def test_replanning_cannot_rewrite_a_sealed_storyboard(self):
        self.ready()
        file=self.folder/"storyboard.json"
        sealed=file.read_bytes()
        planning.plan(self.s,self.cid)
        self.assertEqual(file.read_bytes(),sealed)

    def test_auto_workflow_prepares_then_holds_unverified_media(self):
        editorial={"variants":[{"editorial":{"tiktok":{"caption":"Đã kiểm"}}}]}
        calls=[]
        def prepare(*args):
            calls.append("content")
            return editorial
        def render(*args):
            calls.append("render")
            self.ready()
            return production.validate_package(self.folder,self.s.release(self.cid,self.rid))
        with patch.object(companions,"call_node",side_effect=prepare), patch.object(production,"render",side_effect=render):
            result=workflow.advance(self.s,self.cid,self.rid,"unused")
            self.assertEqual(calls,["content","render"])
            self.assertEqual(result["action"],"REWORK")
            self.approve()
            again=workflow.advance(self.s,self.cid,self.rid,"unused")
            self.assertEqual(again["action"],"REWORK")
            self.assertEqual(calls,["content","render"])
        atomic_json(self.folder/"autocontent.json",{"variants":[]})
        with self.assertRaisesRegex(ValueError,"changed"):
            companions.prepare_editorial(self.s,self.cid,self.rid,"unused")

    def test_workflow_resumes_checked_release_without_human_approval(self):
        from automarketing import publications
        caption=self.brief["post_copy"]["facebook_page"]
        rid=publications.create(self.s,self.cid,{"format":"text","creative_id":"article","source_ids":["timeseries"],
            "title":self.brief["angles"][0]["hook"],"post_copy":{"facebook_page":caption},
            "destinations":["facebook_page:QuanTechCap"]},self.root)
        def node(root,action,working,payload):
            if action=="post-copy":
                return {"variants":[{"editorial":{"facebook_page":{"caption":caption}}}]}
            self.assertEqual(action,"checked-stage")
            rows = []
            for post in payload["posts"]:
                target = post["targets"][0]
                target["status"] = "ready"
                rows.append({"key":post["id"]+"/"+target["id"],"platform":target["platform"],
                             "account":target["account"],"status":"ready"})
            atomic_json(Path(payload["calendar"]), {"accounts":[], "posts":payload["posts"]})
            return {"mode":"local_checked_calendar","rows":rows}
        with patch.object(companions,"call_node",side_effect=node):
            first=workflow.advance(self.s,self.cid,rid,"unused")
            again=workflow.advance(self.s,self.cid,rid,"unused")
        self.assertEqual(first,again)
        self.assertEqual((first["action"],len(first["drafts"])),("READY",1))
        self.assertEqual(len(first["stages"]),8)
        self.assertEqual(self.s.db.execute("SELECT count(*) FROM event WHERE kind='companions.staged'").fetchone()[0],1)
        self.assertEqual(self.s.db.execute("SELECT count(*) FROM review").fetchone()[0],0)
        row=self.s.release(self.cid,rid)
        dist.review(self.s,self.cid,rid,row["sha"],row["manifest_sha"],"editor","CHANGES_REQUESTED","Sửa tiêu đề")
        self.assertEqual(workflow.advance(self.s,self.cid,rid,"unused")["action"],"REVISE")

    @patch("automarketing.measurement.utc", return_value="2027-02-24T12:00:00Z")
    def test_membership_uses_only_observed_counts_inside_local_campaign_dates(self, clock):
        measurement.confirm_membership_target(self.s,self.cid,"total","End of quarter")
        rows = [
            ("before","2026-11-23T16:59:59Z",200,"observed"),
            ("start","2026-11-23T17:00:00Z",300,"observed"),
            ("last","2027-02-23T16:59:59Z",450,"observed"),
            ("next","2027-02-23T17:00:00Z",501,"observed"),
            ("fixture","2027-02-23T16:59:59Z",900,"fixture"),
        ]
        for key,when,value,kind in rows:
            measurement.record(self.s,self.cid,{"id":key,"destination":"facebook","kind":kind,
                "metric":"members_total","value":value,"source":"Operator test snapshot","as_of":when,"attribution":"owned_verified"})
        observed=measurement.report(self.s,self.cid)["membership"]
        self.assertEqual(observed["facebook"]["latest"],450)
        self.assertEqual(observed["facebook"]["target_progress"],.45)
        self.assertIsNone(observed["zalo"]["latest"])

    def test_quota_80_videos_20_shared_posts(self):
        membership = measurement.confirm_membership_target(self.s,self.cid,"total","Operator decision")
        self.assertEqual(membership["targets"],{"facebook":1000,"zalo":300})
        measurement.record(self.s,self.cid,{"id":"point","destination":"facebook","kind":"observed","metric":"members_total","value":250,"source":"Operator's membership count (test)","as_of":AT,"attribution":"owned_verified"})
        observed=measurement.report(self.s,self.cid)["membership"]["facebook"]
        self.assertEqual(observed["target_progress"],0.25)
        self.assertIsNone(observed["net_change"])
        days={}
        for i in range(0,30,7):
            for r in intake.capacity(self.brief,date(2026,11,24)+timedelta(days=i))["days"]:
                if r["day"]<"2026-12-24":days[r["day"]]=r
        self.assertEqual(len(days),30)
        self.assertEqual([sum(r["original_videos"][k] for r in days.values()) for k in self.brief["targets"]["tiktok_allocation"]],[40,40])
        self.assertEqual(sum(r["written_posts_shared"] for r in days.values()),20)

    def test_one_video_one_batch_three_destinations(self):
        self.ready()
        self.approve()
        self.batch()
        self.batch(list(reversed(self.targets)))
        self.assertRaises(ValueError,self.batch,self.targets[:2])
        counts=measurement.report(self.s,self.cid)["counts"]
        self.assertEqual((counts["original_videos"],counts["posting_batches"],counts["destination_rows"],counts["public_confirmations"]),(1,1,3,0))

    def test_timeout_reconciles_on_restart_and_is_channel_local(self):
        self.ready()
        self.approve()
        self.batch()
        self.assertRaises(InterruptedError,dist.dispatch,self.s,self.cid,"batch1",self.targets[0],AT,True)
        other=Store(self.root)
        try:
            for state in ("ACCEPTED_TEST","PROCESSING_TEST","PUBLISHED_TEST","PUBLISHED_TEST"):
                self.assertEqual(dist.dispatch(other,self.cid,"batch1",self.targets[0],AT),state)
            rows=measurement.report(other,self.cid)["destinations"]
            self.assertEqual(sum(d["attempts"] for d in rows),1)
            self.assertEqual(sum(d["status"]=="SCHEDULED" for d in rows),2)
        finally:other.close()

    def test_gates_and_tampering(self):
        self.ready()
        self.assertRaises(ValueError,self.batch)
        self.approve()
        for delta in ({"mode":"live"},{"copy_sha":"changed"},{"until":AT}):
            self.assertRaises(ValueError,dist.schedule,self.s,self.cid,self.rid,"new",self.targets,AT,{**self.policy,**delta},AT)
        self.assertRaises(ValueError,dist.schedule,self.s,self.cid,self.rid,"new",["youtube:Other"],AT,self.policy,AT)
        self.batch()
        self.assertEqual(dist.dispatch(self.s,self.cid,"batch1",self.targets[0],"2026-11-25T08:00:00Z"),"SCHEDULED")
        dist.revoke(self.s,self.cid,self.policy)
        self.assertRaises(ValueError,dist.dispatch,self.s,self.cid,"batch1",self.targets[0],AT)
        (self.folder/"video.mp4").write_bytes(b"different")
        self.assertRaises(ValueError,self.approve)

    def test_unapproved_replacement_and_missing_demo(self):
        self.ready()
        self.approve()
        self.batch()
        dist.review(self.s,self.cid,self.rid,self.sha,self.msha,"operator","CHANGES_REQUESTED","The subtitles need a correction.")
        self.assertRaises(ValueError,dist.dispatch,self.s,self.cid,"batch1",self.targets[0],AT)
        rev=planning.plan(self.s,self.cid,changes={"scene":"first","set":{"treatment":"demo"}})
        missing=load_json(self.s.folder(self.cid,rev)/"storyboard.json")["scenes"][2]["needs_pickup"]
        self.assertTrue(missing)
        m=load_json(self.folder/"package.json")
        m["pickups"]=[{"scene":"first"}]
        atomic_json(self.folder/"package.json",m)
        self.msha=digest(m)
        self.s.db.execute("UPDATE release SET manifest_sha=? WHERE id=?",(self.msha,self.rid))
        self.assertRaises(ValueError,self.approve)

    def test_measurements_preserve_unknown_and_fixture(self):
        self.ready();self.approve();self.batch()
        d={"id":"v1","kind":"fixture","value":100,"metric":"views","source":"fixture","as_of":AT,"destination":self.targets[0],"batch":"batch1","release":self.rid,"attribution":"platform_reported"}
        measurement.record(self.s,self.cid,d)
        measurement.record(self.s,self.cid,d)
        self.assertRaises(ValueError,measurement.record,self.s,self.cid,{**d,"value":101})
        self.assertRaises(ValueError,measurement.record,self.s,self.cid,{**d,"id":"bad","kind":"observed"})
        membership={"id":"survey","kind":"observed","value":17,"metric":"members_total","source":"owned roster example","as_of":AT,"destination":"zalo","attribution":"owned_verified"}
        measurement.record(self.s,self.cid,membership)
        self.assertRaises(ValueError,measurement.record,self.s,self.cid,{**membership,"id":"q","metric":"qualified_participants"})
        report=measurement.report(self.s,self.cid)
        self.assertIsNone(report["membership"]["zalo"]["net_change"])
        self.assertIsNone(report["membership"]["zalo"]["target_progress"])
        self.assertIsNone(report["next_experiment"]["winner"])

    def test_paid_planning_caps_concurrent_and_emergency_pause(self):
        request={"id":"ad1","mode":"simulation","at":AT,"vnd":110000,"destination":self.targets[1]}
        barrier=threading.Barrier(2)
        outcomes=[]
        def reserve(rid):
            connection=Store(self.root)
            try:
                barrier.wait(timeout=4)
                outcomes.append(dist.reserve_ad(connection,self.cid,{**request,"id":rid}))
            except ValueError:outcomes.append("over")
            finally:connection.close()
        threads=[threading.Thread(target=reserve,args=(f"ad{i}",)) for i in (1,2)]
        for t in threads:t.start()
        for t in threads:t.join(8)
        self.assertCountEqual(outcomes,["DRAFT_ONLY","over"])
        original=self.s.db.execute("SELECT id FROM ad_entry").fetchone()[0]
        change={**request,"id":"chg","adjusts":original,"previous":original,"vnd":120000}
        self.assertEqual(dist.reserve_ad(self.s,self.cid,change),"DRAFT_ONLY")
        self.assertRaises(ValueError,dist.reserve_ad,self.s,self.cid,{**change,"id":"repeat"})
        self.assertRaises(ValueError,dist.reserve_ad,self.s,self.cid,{**change,"previous":"chg","id":"jump","vnd":150000})
        self.s.db.execute("INSERT INTO ad_pause VALUES(?)",(self.cid,))
        self.assertRaises(ValueError,dist.reserve_ad,self.s,self.cid,{**request,"id":"later","vnd":100})
        self.assertEqual(self.s.db.execute("SELECT sum(actual_vnd) FROM cost").fetchone()[0],0)

    @patch("automarketing.reference_admission.container_tags", return_value={})
    def test_receipt_index_is_scoped_and_idempotent(self, _tags):
        aid="1"*32
        video=self.root/"sample.mp4";video.write_bytes(b"video")
        sha=media.sha(video)
        data={"assets":{aid:{"path":str(video),"source_sha256":sha,"created":7,"name":"one.mp4","height":1920,"width":1080}},"jobs":{aid:{"collection":"demo"}},"exports":[]}
        atomic_json(self.root/"workspace.json",data)
        doc=self.root/"receipt.csv"
        with doc.open("w",encoding="utf-8",newline="") as f:
            writer=csv.writer(f);writer.writerow(["thc_url","episode","title","sha256"])
            writer.writerow(["http://127.0.0.1/assets/"+aid+"/media","04/11","Example",sha])
            writer.writerow(["https://example.org/assets/"+aid+"/media","05","Unknown",sha])
        self.assertEqual(delivery_registry.scan(self.root,doc,"series")["indexed"],0)
        for i in range(2):
            result=delivery_registry.scan(self.root,doc,"series",True)
            self.assertEqual((result["matched"],len(result["skipped"]),result["indexed"]),(1,1,1))
        self.assertEqual(delivery_registry.indexed(self.root,data)[0]["episode"],"04")
        self.assertEqual(delivery_registry.indexed(self.root,{**data,"exports":[{"sha256":sha}]}),[])
        video.write_bytes(b"changed")
        self.assertEqual(delivery_registry.scan(self.root,doc,"series")["matched"],0)

    def test_external_delivery_keeps_source_roles_and_exact_bytes_across_retries(self):
        from evaluation_access import Access

        doc = self.root / "workspace.json"
        data = {"assets": {}, "jobs": {}, "exports": []}
        atomic_json(doc, data)
        before = doc.read_bytes()
        video = self.root / "finished.mp4"
        video.write_bytes(b"final mix fixture")
        sha = media.sha(video)
        tracks = [
            {"codec_type": "video", "width": 1080, "height": 1920, "duration": "2"},
            {"codec_type": "audio"},
        ]
        args = (self.root, video, sha, "QTC", "04/11", "Final mix")
        with patch("workspace.configure_tools", return_value=True), patch.object(media, "probe", return_value=tracks), patch("automarketing.reference_admission.container_tags", return_value={}):
            self.assertEqual(delivery_registry.admit(*args)["status"], "VALIDATED")
            self.assertFalse((self.root / "delivered-outputs.sqlite").exists())
            self.assertFalse((self.root / "delivered-media").exists())
            self.assertEqual(delivery_registry.admit(*args, write=True)["status"], "INDEXED")
            self.assertEqual(delivery_registry.admit(*args, write=True)["status"], "ALREADY_INDEXED")
            video.write_bytes(b"different mix")
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                delivery_registry.admit(*args, write=True)
        rows = delivery_registry.indexed(self.root, data)
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["asset"], rows[0]["episode"], rows[0]["profile"], rows[0]["verdict"]),
                         ("", "04", "9:16", "NEEDS_REVIEW"))
        stored = delivery_registry.media_path(self.root, sha, Access(self.root))
        self.assertEqual(stored.read_bytes(), b"final mix fixture")
        self.assertEqual(doc.read_bytes(), before)
        stored.write_bytes(b"wrong bytes at original digest path")
        self.assertEqual(delivery_registry.indexed(self.root, data), [])
        with self.assertRaises(FileNotFoundError):
            delivery_registry.media_path(self.root, sha, Access(self.root))

    def test_explicit_workspace_does_not_steal_saved_workspace(self):
        a,b=self.root/"a",self.root/"b"
        for folder in (a,b):
            folder.mkdir()
            atomic_json(folder/"workspace.json",{})
        self.assertTrue(remember(a,base=self.root))
        self.assertFalse(remember(b,base=self.root))
        self.assertEqual(Path(load_json(self.root/".thc-workspace.json")["workspace"]),a.resolve())
        self.assertTrue(remember(b,explicit=True,base=self.root))
        self.assertEqual(Path(load_json(self.root/".thc-workspace.json")["workspace"]),b.resolve())
