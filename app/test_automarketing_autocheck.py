from contextlib import closing
from datetime import date
import hashlib
import json
from pathlib import Path
from subprocess import CompletedProcess
import tempfile
import unittest
from unittest.mock import patch

from automarketing import autocheck, autocheck_eval, calendar_binding, planning, remediation, team_eval
from automarketing.store import Store, atomic_json, load_json


class AutoCheckTests(unittest.TestCase):
    def test_all_teams_have_passing_and_rejected_fixtures(self):
        for team in autocheck.TEAMS:
            with self.subTest(team=team):
                report=autocheck_eval.replay(team=team)
                self.assertTrue(report["passed"])
                cases=report["baseline"]["results"]
                self.assertTrue(any(not c["expected"] for c in cases))
                self.assertTrue(any(c["expected"] for c in cases))

    def test_license_is_bound_to_media_and_individual_accounts(self):
        destinations=["youtube:Q","facebook_page:Q"]
        spec={"rights_id":"local","destinations":destinations}
        record={"id":"local","basis":"owned","evidence":"original media record","sha256":"a"*64,
                "until":str(date.today()),"destinations":destinations[:1]}
        result=autocheck.media_rights({"media_rights":[record]},spec,record["sha256"])
        self.assertEqual([(r["rule"],r["destination"]) for r in result],[("asset.rights_scope",destinations[1])])
        self.assertEqual(autocheck.media_rights({"media_rights":[record]},spec,"b"*64)[0]["rule"],"asset.rights")
        self.assertEqual(autocheck.media_rights({"media_rights":[{**record,"until":"2000-01-01"}]},spec,record["sha256"])[0]["rule"],"asset.rights")

    def test_rendered_demo_requires_distinct_ordered_reference_regions(self):
        cue={"start":1,"end":4,"text":"App đã lưu"}
        payloads=[bytes([x,191,32])*(72*72) for x in (1,2,3)]
        stages={name:{"at":1+i,"roi":[10,10,100,120],"rgb_sha256":hashlib.sha256(payloads[i]).hexdigest()}
                for i,name in enumerate(("control","action","result"))}
        bundle={"cues":[{"start":1,"claim":cue["text"],**stages}]}
        with patch.object(autocheck.subprocess,"run",side_effect=[CompletedProcess([],0,p) for p in payloads]):
            self.assertTrue(autocheck.demo_matches(bundle,cue,Path("master.mp4"),(1080,1920),4))
        self.assertFalse(autocheck.demo_matches({"cues":[{"start":1,"claim":cue["text"],"action":stages["action"]}]},
                                               cue,Path("master.mp4"),(1080,1920),4))
        self.assertFalse(autocheck.reference_matches(Path("master.mp4"),{**stages["result"],"roi":[9000,0,5,6]},(1080,1920),4))

    def test_shared_calendar_requires_explicit_enrollment_before_first_handoff(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            calendar=root/"publishing.json"
            atomic_json(calendar,{"accounts":[],"posts":[{"id":"legacy","targets":[{"platform":"facebook_page","account":"QuanTechCap","status":"ready"}]}]})
            store=Store(root/"workspace")
            try:
                sample=load_json(Path(__file__).resolve().parents[1]/"examples/automarketing/qtc-brief.json")
                cid=planning.register(store,sample)
                with self.assertRaises(ValueError):
                    calendar_binding.bind(store,cid,calendar,True)
                cid=planning.register(store,{**sample,"id":"production-example","kind":"CAMPAIGN_BRIEF"})
                preview=calendar_binding.bind(store,cid,calendar)
                self.assertEqual(preview["existing_rows_without_receipt"],1)
                self.assertFalse(calendar.with_name(calendar.name+".autocheck.json").exists())
                calendar_binding.bind(store,cid,calendar,True)
                self.assertTrue(calendar_binding.calendar_file(store,cid).samefile(calendar))
                self.assertEqual(len(load_json(calendar)["posts"]),1)
            finally:
                store.close()

    def test_successive_scene_repairs_keep_other_edits_and_retries_are_idempotent(self):
        with tempfile.TemporaryDirectory() as temp:
            store = Store(Path(temp))
            try:
                brief = load_json(Path(__file__).resolve().parents[1] / "examples/automarketing/qtc-brief.json")
                campaign = planning.register(store, brief)
                original = planning.plan(store, campaign)
                first, second = brief["scenes"][:2]
                one = {"scene": first["id"], "set": {"line": "Mở đầu đã sửa.", "seconds": 7}}
                two = {"scene": second["id"], "set": {"caption": "Kiểm nguồn của kỳ báo cáo."}}
                revised = planning.plan(store, campaign, changes=one, base_version=original)
                final = planning.plan(store, campaign, changes=two, base_version=revised)
                self.assertEqual(final, planning.plan(store, campaign, changes=two, base_version=revised))
                self.assertEqual(final, planning.plan(store, campaign, changes=two, base_version=final))
                plan = json.loads(store.release(campaign, final)["spec"])
                self.assertEqual(plan["scene_repair_of"], revised)
                self.assertEqual(plan["scenes"][0]["line"], one["set"]["line"])
                self.assertEqual(plan["scenes"][1]["start"], 7)
                self.assertEqual(plan["scenes"][1]["caption"], two["set"]["caption"])
                self.assertEqual(store.db.execute("SELECT COUNT(*) FROM release").fetchone()[0], 3)
            finally:
                store.close()

    def test_numeric_repair_requires_one_scoped_answer_and_preserves_hashtags(self):
        a = {**autocheck_eval.SOURCE, "id": "a", "claim": "Tỷ lệ quý I là 4%."}
        other = {**a, "id": "b", "claim": "Tỷ lệ quý II là 14%."}
        before = "Tỷ lệ quý I là 14%. #taichinh"
        fix = remediation.single_amount(before, [other, a], channel=True)
        self.assertEqual(fix["after"], "Tỷ lệ quý I là 4%. #taichinh")
        self.assertEqual([r["id"] for r in fix["sources"]], ["a"])
        self.assertEqual(len(fix["sources"][0]["sha256"]), 64)
        self.assertIsNone(remediation.single_amount(before, [other], channel=True))
        for changed in ("Tỷ lệ quý I là 4–14%.", "Tỷ lệ quý I là 14 USD.",
                        "Tỷ lệ quý I là 14% và phí là 2%.", "Tỷ lệ quý I chưa đạt 14%."):
            with self.subTest(changed=changed):
                self.assertIsNone(remediation.single_amount(changed, [a]))
        disputed = {**a, "id": "b", "claim": "Tỷ lệ quý I là 8%."}
        self.assertIsNone(remediation.single_amount(before, [a, disputed], channel=True))
        conflict = autocheck.rules.figure_issues(["Tỷ lệ quý I là 4%."], [a, disputed], "scene")
        self.assertEqual([f["rule"] for f in conflict], ["source.conflict"])
        self.assertIsNone(remediation.single_amount(before, [{**a, "valid_until": "2000-01-01"}], channel=True))

    def test_workflow_leaves_conflicting_evidence_and_missing_demo_in_team_inbox(self):
        for missing_demo in (False, True):
            with self.subTest(missing_demo=missing_demo), tempfile.TemporaryDirectory() as temp, closing(Store(Path(temp))) as store:
                brief = load_json(Path(__file__).resolve().parents[1] / "examples/automarketing/qtc-brief.json")
                rate = {"id": "low", "claim": "Tỷ lệ minh họa là 4%.", "kind": "illustration",
                        "relevance": "Dữ liệu thử", "uri": "local:illustration"}
                brief["sources"] += [rate, {**rate, "id":"high", "claim":rate["claim"].replace("4%","14%")}]
                scene = brief["scenes"][1]
                scene.update(line=rate["claim"], sources=["low","high"] if not missing_demo else ["low"])
                if missing_demo:
                    scene["treatment"] = "demo"
                cid = planning.register(store, brief)
                rid = planning.plan(store, cid)
                with patch("automarketing.production.render") as render:
                    result = remediation.run(store, cid, rid, "unused")
                self.assertEqual(result["action"], "REWORK")
                render.assert_not_called()
                issues = autocheck.feedback(store, cid, rid=rid)
                self.assertIn("demo.pickup" if missing_demo else "source.conflict", {f["rule"] for f in issues})
                self.assertEqual(remediation.history(store,cid), [])
                self.assertEqual(store.db.execute("SELECT count(*) FROM release").fetchone()[0], 1)

    def test_automatic_repair_does_not_supersede_an_existing_manual_scene_change(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp))
            try:
                brief = load_json(Path(__file__).resolve().parents[1] / "examples/automarketing/qtc-brief.json")
                rate = {**autocheck_eval.SOURCE, "claim": "Tỷ lệ minh họa là 4%."}
                brief["sources"].append(rate)
                scene = brief["scenes"][1]
                scene.update(line=rate["claim"], sources=[rate["id"]])
                cid = planning.register(store, brief)
                seed = planning.plan(store, cid)
                broken = planning.plan(store, cid, changes={"scene": scene["id"], "set": {"line": "Tỷ lệ minh họa là 14%."}}, base_version=seed)
                chosen = planning.plan(store, cid, changes={"scene":scene["id"], "set":{"line":rate["claim"]}}, base_version=broken)
                self.assertEqual(remediation.manual_successor(store,cid,broken), chosen)
                result = remediation.run(store,cid,broken,"unused")
                self.assertEqual(result["action"], "REWORK")
                self.assertEqual(remediation.history(store,cid), [])
                self.assertEqual(store.db.execute("SELECT count(*) FROM release").fetchone()[0], 3)
            finally:
                store.close()

    def test_hill_climb_rejects_suite_without_independent_controls(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"suite.json"
            atomic_json(p,{"team":"AutoDesign","cases":{"easy":{"split":"development","expected":"PASS"}}})
            with self.assertRaisesRegex(ValueError,"held-out"):
                team_eval.compare("AutoDesign",p,p,p)
