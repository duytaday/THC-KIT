import csv
from datetime import date, timedelta
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from automarketing import companions, distribution as dist, intake, measurement, planning, production, workflow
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

    def test_membership_uses_only_observed_counts_inside_local_campaign_dates(self):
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

    def test_receipt_index_is_scoped_and_idempotent(self):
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
