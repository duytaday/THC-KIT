"""Checks at the boundary between a weekly plan, an actual creative and permission to distribute."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date, timedelta
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from automarketing import autocheck, companions, editorial, intake, planning, publications, week_jobs
from automarketing.dashboard import dashboard
from automarketing.store import Store, atomic_json, digest, load_json

EXAMPLES = Path(__file__).resolve().parents[1] / "examples" / "automarketing"
BRIEF = EXAMPLES / "qtc-brief.json"
PACK = EXAMPLES / "qtc-preprocessing.json"
START = date(2026, 11, 30)


class WeeklyEditorialTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.store = Store(self.root)
        self.addCleanup(self.store.close)
        self.campaign = load_json(BRIEF)
        self.cid = planning.register(self.store, self.campaign)

    def save_pack(self, changes, name="extra"):
        p = load_json(PACK)
        changes(p)
        path = self.root / (name + ".json")
        atomic_json(path, p)
        return path

    def test_capacity_counts_each_format_and_names_unresolved_accounts(self):
        plan = editorial.plan_week(self.store, self.cid, START, [PACK])
        self.assertEqual(plan["coverage"], {"PLANNED": 3, "NEEDS_ACCOUNT": 9, "NEEDS_RESEARCH": 10})
        assigned = [r for r in plan["slots"] if r["status"] == "PLANNED"]
        self.assertEqual(sorted(s["format"] for s in assigned), ["text", "video", "video"])
        article = next(s for s in assigned if s["format"] == "text")
        self.assertEqual(article["destinations"], ["facebook_page:QuanTechCap"])
        self.assertEqual(article["missing_accounts"], ["zalo"])
        self.assertEqual(len(article["angles"]), 3)
        self.assertTrue(article["sources"][0]["uri"].startswith("https://scikit-learn.org/"))
        self.assertTrue(any(r.get("account") == "zalo" for r in editorial.planning_feedback(self.store, self.cid, "AutoPost")))
        self.assertTrue(all(r["owner"] == "AutoResearch" for r in editorial.planning_feedback(self.store, self.cid, "AutoResearch")))

    def test_open_saved_week_preserves_the_latest_dashboard(self):
        earlier = editorial.plan_week(self.store, self.cid, START, [PACK])
        latest = editorial.plan_week(self.store, self.cid, START + timedelta(days=7), [PACK])
        folder = self.store.folder(self.cid)
        index = dashboard(self.store, self.cid)
        overview = folder / "report.json"
        saved = (index.read_bytes(), overview.read_bytes())
        historical = dashboard(self.store, self.cid, week_start=START)
        self.assertEqual(historical.name, "week-2026-11-30.html")
        self.assertIn("Lịch nội dung từ " + earlier["from"], historical.read_text(encoding="utf-8"))
        self.assertIn("Lịch nội dung từ " + latest["from"], index.read_text(encoding="utf-8"))
        self.assertEqual((index.read_bytes(), overview.read_bytes()), saved)
        self.assertEqual(load_json(folder / "report-week-2026-11-30.json")["editorial_week"]["from"], earlier["from"])
        with self.assertRaisesRegex(ValueError, "No saved weekly plan"):
            dashboard(self.store, self.cid, week_start=START - timedelta(days=7))

    def test_selection_validates_ids_before_producing_and_preserves_interrupted_progress(self):
        plan = editorial.plan_week(self.store, self.cid, START, [PACK])
        ids = [r["slot"] for r in plan["slots"] if r["status"] == "PLANNED"]
        with patch.object(editorial, "produce", side_effect=[{"decision": "PASS"}, KeyboardInterrupt()]) as work:
            with self.assertRaises(ValueError):
                editorial.produce_week(self.store, self.cid, START, [ids[0], "unknown"], self.root)
            work.assert_not_called()
            with self.assertRaises(KeyboardInterrupt):
                editorial.produce_week(self.store, self.cid, START, ids, self.root)
        runs = list((self.store.folder(self.cid) / "weeks" / "runs").glob("*.json"))
        self.assertEqual(len(runs), 1)
        self.assertEqual([r["status"] for r in load_json(runs[0])["items"]], ["PASS", "RUNNING", "PENDING"])
        with patch.object(editorial, "produce", return_value={"decision": "PASS"}) as work:
            resumed = editorial.produce_week(self.store, self.cid, START, None, self.root, resume=runs[0].stem)
        self.assertEqual([call.args[2] for call in work.call_args_list], ids)
        self.assertEqual((resumed["attempt"], resumed["status"], resumed["counts"]), (2, "COMPLETE", {"PASS": 3}))
        self.assertEqual(Path(resumed["report"]), runs[0])

    def test_staged_run_preserves_production_and_handoff_results_when_one_slot_fails(self):
        plan = editorial.plan_week(self.store, self.cid, START, [PACK])
        ids = [r["slot"] for r in plan["slots"] if r["status"] == "PLANNED"]
        outcomes = [{"decision": "PASS", "version": "first", "missing_accounts": []},
                    {"decision": "REWORK", "version": "second"},
                    {"decision": "PASS", "version": "third", "missing_accounts": ["zalo"]}]
        row = {"rows": [{"key": "local-row", "status": "ready"}], "waiting": []}
        with patch.object(editorial, "produce", side_effect=outcomes), patch.object(
                companions, "handoff", side_effect=[ValueError("Calendar error"), row]) as handoff:
            report = editorial.produce_week(self.store, self.cid, START, ids, self.root, stage_drafts=True)
        self.assertEqual(report["counts"], {"PASS": 2, "REWORK": 1})
        self.assertEqual(report["handoff_counts"], {"ERROR": 1, "WAITING": 1, "PARTIAL": 1})
        self.assertEqual(report["status"], "NEEDS_ATTENTION")
        self.assertEqual([i["version"] for i in report["items"]], ["first", "second", "third"])
        self.assertEqual([call.args[2] for call in handoff.call_args_list], ["first", "third"])
        self.assertTrue(all(call.kwargs["drafts_only"] for call in handoff.call_args_list))

    def test_batch_drafts_reject_a_bound_calendar_or_automatic_schedule(self):
        article = next(s for s in editorial.plan_week(self.store, self.cid, START, [PACK])["slots"] if s["format"] == "text")
        local = self.store.root / "companion" / self.cid / "autopost-drafts.json"
        binding = self.store.folder(self.cid) / "autopost-binding.json"
        cases = [(binding, {"calendar": str(self.root / "live.json")}, "isolated workspace"),
                 (local, {"posts": [], "accounts": [{"dailySlots": ["08:00"]}]}, "scheduling settings")]
        for path, payload, reason in cases:
            with self.subTest(path=path):
                atomic_json(path, payload)
                with patch.object(editorial, "produce") as work, self.assertRaisesRegex(ValueError, reason):
                    editorial.produce_week(self.store, self.cid, START, [article["slot"]], self.root, stage_drafts=True)
                work.assert_not_called()
                self.assertEqual(load_json(path), payload)
                path.unlink()

    def test_pause_queued_worker_prevents_it_from_starting_and_resume_has_new_attempt(self):
        plan = editorial.plan_week(self.store, self.cid, START, [PACK])
        sid = next(row["slot"] for row in plan["slots"] if row["status"] == "PLANNED")
        with patch.object(week_jobs, "launch_worker", return_value=123) as launcher:
            first = week_jobs.submit(self.store, self.cid, START, [sid], self.root)
            run_id = first["run_id"]
            paused = week_jobs.request_pause(self.store, self.cid, run_id)
            self.assertEqual(paused["state"], "PAUSED")
            self.assertEqual(paused["progress"]["paused_before_slot"], sid)
            self.assertEqual(paused["progress"]["items"], [{"slot": sid, "status": "PENDING"}])
            self.assertEqual(week_jobs.request_pause(self.store, self.cid, run_id)["state"], "PAUSED")
            with patch.object(editorial, "produce_week") as produce:
                week_jobs.work(self.store, self.cid, run_id, first["attempt_id"])
                produce.assert_not_called()
            resumed = week_jobs.submit(self.store, self.cid, START, None, self.root, resume=run_id)
        self.assertEqual(launcher.call_count, 2)
        self.assertEqual(resumed["run_id"], run_id)
        self.assertNotEqual(resumed["attempt_id"], first["attempt_id"])
        self.assertNotIn("pause_requested", week_jobs.status(self.store, self.cid, run_id))

    def test_reordered_and_concurrent_requests_reuse_slots(self):
        files = [PACK, self.save_pack(lambda p: p.update(id="renamed", topic="Kiểm tra phiên bản backtest khác"))]
        def run(paths):
            with closing(Store(self.root)) as store:
                return editorial.plan_week(store, self.cid, START, paths)
        with ThreadPoolExecutor(max_workers=2) as pool:
            a, b = list(pool.map(run, [files, list(reversed(files))]))
        self.assertEqual(a["slots"], b["slots"])
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM editorial_slot").fetchone()[0], 3)
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM event WHERE kind='editorial.assigned'").fetchone()[0], 3)
        overlapping = editorial.plan_week(self.store, self.cid, date(2026, 12, 1), files)
        shared = {r["slot"]: r for r in a["slots"] if r["status"] == "PLANNED"}
        for row in overlapping["slots"]:
            if row["slot"] in shared:
                self.assertEqual(row, shared[row["slot"]])

    def test_snapshot_retains_campaign_scope_for_edits_and_distinct_pack_sources(self):
        file = self.save_pack(lambda p: p.update(destinations=["zalo:extra"], kind="CAMPAIGN_BRIEF",
                                      targets={"authorized_spend_vnd": 9000}, primary_metric="clicks"))
        slots = editorial.plan_week(self.store, self.cid, START, [file])["slots"]
        pick = next(r for r in slots if r.get("pack") == "qtc-preprocessing" and r["format"] == "video")
        atomic_json(file, {})
        brief = self.store.editorial_brief(self.cid, pick["slot"])
        self.assertEqual(brief["kind"], "TEST_BRIEF")
        self.assertEqual(brief["targets"]["authorized_spend_vnd"], 0)
        self.assertEqual(brief["primary_metric"], self.campaign["primary_metric"])
        self.assertNotIn("zalo:extra", brief["destinations"])
        self.assertEqual([s["id"] for s in brief["sources"]], ["sklearn-leakage"])
        vid = planning.plan(self.store, self.cid, pick["selected_angle"], weekly_slot=pick["slot"])
        child = planning.plan(self.store, self.cid, base_version=vid, changes={"scene":"split","set":{"seconds":12}})
        spec = json.loads(self.store.release(self.cid, child)["spec"])
        self.assertEqual((spec["weekly_slot"], spec["topic"]), (pick["slot"], brief["topic"]))
        self.assertEqual(spec["sources"], brief["sources"])

    def test_text_can_progress_while_demo_needs_actual_footage(self):
        file = self.save_pack(lambda p: p["scenes"][1].update(treatment="demo"))
        plan = editorial.plan_week(self.store, self.cid, START, [file])
        self.assertEqual([s["format"] for s in plan["slots"] if s.get("pack") == "qtc-preprocessing"], ["text"])
        self.assertTrue(any(f["owner"] == "AutoDownload" and f["pack"] == "qtc-preprocessing" for f in plan["deferred"]))
        file = self.save_pack(lambda p: p.pop("scenes"))
        self.assertIsNotNone(editorial.consider(self.campaign, load_json(file), "text")[0])

    def test_malformed_off_topic_fixture_and_expired_sources_return_to_team(self):
        expired = self.save_pack(lambda p: p["sources"][0].update(valid_until="2026-11-28"))
        other = self.save_pack(lambda p: p.update(brand={"name":"Other"}), "owner")
        unrelated = self.save_pack(lambda p: p.update(topic="Xé giấy làm thiệp", keywords=[]), "paper")
        plan = editorial.plan_week(self.store, self.cid, START, [expired, other, unrelated, self.root / "missing.json"])
        self.assertFalse(any(s.get("pack") == "qtc-preprocessing" for s in plan["slots"]))
        self.assertEqual({r["owner"] for r in plan["deferred"]}, {"AutoContent", "AutoResearch"})
        self.assertTrue(any("hết hiệu lực" in r["reason"] or "đối chiếu" in r["reason"] for r in plan["deferred"]))
        _, reason = editorial.consider({**self.campaign, "kind":"CAMPAIGN_BRIEF"}, self.campaign, "video")
        self.assertEqual(reason["owner"], "AutoResearch")
        self.assertIn("diễn tập", reason["reason"])

    def test_intake_restores_known_legacy_fixture_and_is_idempotent(self):
        cid = "old-objective"
        objective = self.campaign["objective"]
        old = {**self.campaign, "id":cid, "kind":"OPERATOR_BRIEF"}
        planning.register(self.store, old)
        with self.assertRaises(ValueError):
            intake.intake(self.store, cid, objective, [BRIEF])
        with self.store.tx():
            self.store.event(cid,"research.retrieved",{"source_hash":digest(self.campaign),"terms":["historical"],"angle":"debug"})
        a = intake.intake(self.store, cid, objective, [BRIEF])
        count = self.store.db.execute("SELECT count(*) FROM event WHERE campaign=?", (cid,)).fetchone()[0]
        self.assertEqual(a, intake.intake(self.store, cid, objective, [BRIEF]))
        self.assertEqual(self.store.campaign(cid)["kind"], "TEST_BRIEF")
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM event WHERE campaign=?", (cid,)).fetchone()[0], count)

    def test_final_review_records_team_receipt_and_refuses_changed_handoff(self):
        article = next(r for r in editorial.plan_week(self.store, self.cid, START, [PACK])["slots"]
                       if r.get("pack") and r["format"] == "text")
        brief = self.store.editorial_brief(self.cid, article["slot"])
        payload = {"format":"text", "creative_id":brief["creative_id"], "title":article["title"], "source_ids":article["source_ids"],
                   "destinations":brief["destinations"], "post_copy":brief["post_copy"]}
        rid = publications.create(self.store, self.cid, payload, self.root, weekly_slot=article["slot"])
        gate = autocheck.evaluate(self.store, self.cid, rid)
        self.assertEqual({t["team"] for t in gate["teams"]}, set(autocheck.TEAMS))
        events = [r[0] for r in self.store.db.execute("SELECT kind FROM event ORDER BY seq")]
        self.assertLess(events.index("tools.checked"), events.index("autocheck.decided"))
        receipt = self.store.folder(self.cid, rid) / "team-checks.json"
        atomic_json(receipt, {"different": True})
        with self.assertRaisesRegex(ValueError, "AutoCheck"):
            autocheck.require_current(self.store, self.cid, rid, article["destinations"])
        receipt.write_text("damaged", encoding="utf-8")
        self.assertEqual(autocheck.evaluate(self.store, self.cid, rid)["fingerprint"], gate["fingerprint"])
        self.assertTrue(load_json(receipt)["teams"])
