"""The cohort and publication boundary where a rehearsal could be mistaken for growth."""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from automarketing import cli, cta_playback, experiments, measurement, planning, workflow
from automarketing.store import Store, atomic_json, digest, json_text, load_json

BRIEF = Path(__file__).resolve().parents[1] / "examples/automarketing/qtc-brief.json"
START = "2024-02-02T12:00:00+00:00"
END = "2024-02-03T12:00:00+00:00"
ACCOUNT = "facebook_page:QuanTechCap"


class ExperimentTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Store(Path(temp.name))
        self.addCleanup(self.store.close)
        self.brief = load_json(BRIEF)
        self.cid = planning.register(self.store, self.brief)
        self.control = planning.plan(self.store, self.cid)
        self.seal(self.control)

    def seal(self, rid):
        # The integration harness renders both real masters. These unit cases exercise the ledger.
        manifest = {"video_sha256": digest(rid), "files": {}}
        atomic_json(self.store.folder(self.cid, rid) / "package.json", manifest)
        self.store.db.execute("UPDATE release SET sha=?, manifest_sha=? WHERE campaign=? AND id=?",
                              (manifest["video_sha256"], digest(manifest), self.cid, rid))

    def enroll(self, **changes):
        args = {"angle": "debug", "cohort": "beginner", "window_hours": 24, "min_views": 100,
                "hypothesis": "Opening with an error increases verified joins."}
        args.update(changes)
        with patch.object(experiments, "utc", return_value="2024-02-01T00:00:00+00:00"):
            self.eid, self.variant = experiments.register(self.store, self.cid, self.control, ACCOUNT, **args)
        return self.eid, self.variant

    def exposure(self, rid, batch, when=START):
        self.store.db.execute("INSERT INTO batch VALUES(?,?,?,?,?,?,?)", (self.cid, batch, rid, "f", "f", "{}", when))
        self.store.db.execute("INSERT INTO destination VALUES(?,?,?,?,?,?,?)",
                              (self.cid, batch, ACCOUNT, "PUBLISHED_TEST", when, "synthetic", 1))

    def read(self, rid, batch_id, metric, value, *, source_export=False, **changes):
        item = {"id": f"{batch_id}-{metric}", "kind": "fixture", "release": rid, "batch": batch_id, "destination": ACCOUNT,
                "metric": metric, "value": value, "window_start": START, "as_of": END, "cohort": "beginner",
                "attribution": "platform_reported" if metric == "views" else "owned_verified", "source": "Unit fixture"}
        item.update(changes)
        snapshot = None
        if source_export:
            snapshot = {k: item[k] for k in ("provider_id", "destination", "cohort", "attribution", "source", "window_start", "as_of")}
            snapshot["metrics"] = {metric: value}
        return measurement.record(self.store, self.cid, item, snapshot=snapshot)

    def result(self):
        return experiments.save_result(self.store, self.cid, self.eid)

    def start(self):
        self.enroll()
        self.seal(self.variant)
        self.exposure(self.control, "batch-a")
        self.exposure(self.variant, "batch-b")

    def test_controlled_change_and_idempotent_registration(self):
        self.assertEqual(measurement.report(self.store, self.cid)["next_experiment"]["status"], "AWAITING_EXPERIMENT")
        self.assertEqual(self.enroll(), self.enroll())
        a, b = [json.loads(self.store.release(self.cid, r)["spec"]) for r in (self.control, self.variant)]
        self.assertEqual(a["scenes"][1:], b["scenes"][1:])
        self.assertEqual(a["post_copy"], b["post_copy"])
        self.assertEqual(b["destinations"], [ACCOUNT])
        self.assertEqual({k for k in a["scenes"][0] if a["scenes"][0][k] != b["scenes"][0][k]}, {"title", "caption"})
        self.assertEqual(self.result()["status"], "AWAITING_RENDER")
        self.assertEqual(workflow.select_version(self.store, self.cid, None), self.control)
        follow = planning.plan(self.store, self.cid, base_version=self.variant,
                               changes={"scene": b["scenes"][1]["id"], "set": {"line": "Edited."}})
        inherited = json.loads(self.store.release(self.cid, follow)["spec"])
        self.assertEqual((inherited["experiment_id"], inherited["destinations"]), (self.eid, [ACCOUNT]))
        self.assertEqual(workflow.select_version(self.store, self.cid, None), self.control)
        self.assertEqual(workflow.select_version(self.store, self.cid, self.variant), self.variant)
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM batch").fetchone()[0], 0)

    def test_cta_factor_and_invalid_protocol(self):
        for kw in ({"angle": "timeline"}, {"window_hours": 0}, {"min_views": 0}, {"cta": "Also change this."}):
            with self.subTest(kw=kw), self.assertRaises(ValueError):
                self.enroll(**kw)
        self.enroll(angle=None, cta="Try the exercise and share your result.")
        a, b = [json.loads(self.store.release(self.cid, r)["spec"]) for r in (self.control, self.variant)]
        self.assertEqual(a["scenes"][:-1], b["scenes"][:-1])
        self.assertEqual(self.result()["factor"], "cta")

    def test_prospective_only_and_repeated_posts(self):
        self.enroll()
        self.seal(self.variant)
        self.exposure(self.control, "old", "2024-01-01T00:00:00Z")
        self.exposure(self.variant, "second")
        self.assertEqual(self.result()["arms"]["A"]["status"], "AWAITING_PUBLICATION")
        self.exposure(self.control, "first")
        self.assertEqual(self.result()["status"], "TRACKING_REQUIRED")
        self.exposure(self.control, "repost")
        self.assertEqual(self.result()["status"], "AMBIGUOUS_PUBLICATION")

    def test_unrelated_cohort_period_and_unattributed_join_are_excluded(self):
        self.start()
        self.read(self.control, "batch-a", "views", 300)
        for key, change in (("different", {"cohort": "returning"}), ("longer", {"as_of": "2024-02-04T12:00:00Z"}),
                            ("unattributed", {"attribution": "unattributed"})):
            self.read(self.control, "batch-a", "verified_community_joins", 30, id=key, **change)
        self.read(self.control, "batch-a", "verified_community_joins", None, id="missing", kind="unavailable")
        with self.assertRaises(ValueError):
            self.read(self.control, "batch-a", "views", 2, id="wrong-account", destination="youtube:Other")
        with self.assertRaises(ValueError):
            self.read(self.control, "batch-a", "views", 2, id="wrong-release", release=self.variant)
        with self.assertRaises(ValueError):
            self.read(self.control, "batch-a", "views", 2, id="zero-window", as_of=START)
        result = self.result()
        self.assertEqual(result["arms"]["A"]["evidence_ids"], ["batch-a-views"])
        self.assertEqual(result["arms"]["A"]["verified_community_joins"], None)
        self.assertEqual(result["status"], "TRACKING_REQUIRED")

    def test_counts_denominators_and_evidence_conflicts(self):
        self.start()
        for rid, batch, views, joins in [(self.control, "batch-a", 1000, 8), (self.variant, "batch-b", 500, 6)]:
            self.read(rid, batch, "views", views)
            self.read(rid, batch, "verified_community_joins", joins)
        self.read(self.control, "batch-a", "views", 1000, id="repeat")
        trial = self.result()
        self.assertEqual(trial["fixture_delta_per_1000"], 4)
        self.assertIsNone(trial["observed_delta_per_1000"])
        self.assertEqual(trial["evidence_ids"], [])
        self.assertEqual(len(trial["fixture_ids"]), 5)
        self.assertIsNone(trial["winner"])
        self.assertEqual(trial["status"], "REPLICATE")
        follow = trial["follow_up"]
        self.assertEqual((follow["factor"], follow["state"], follow["scope"]), ("opening", "PROPOSED", "fixture"))
        self.assertEqual(follow["based_on"], self.eid)
        self.assertEqual(follow["fixture_ids"], trial["fixture_ids"])
        self.assertEqual(follow["evidence_ids"], [])
        self.assertEqual(follow["prior_arms"]["B"]["publication"], "batch-b")
        self.assertEqual(self.result()["follow_up"], follow)
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM event WHERE kind='experiment.assessed'").fetchone()[0], 1)
        self.read(self.variant, "batch-b", "views", 700, id="conflicting-snapshot")
        conflicted = self.result()
        self.assertEqual(conflicted["status"], "CONFLICTING_MEASUREMENTS")
        self.assertIsNone(conflicted["follow_up"])
        with self.assertRaisesRegex(ValueError, "different observation"):
            self.read(self.variant, "batch-b", "views", 500, id="bad-correction", supersedes="batch-a-views")
        self.read(self.variant, "batch-b", "views", 500, id="correct", supersedes="conflicting-snapshot")
        corrected = self.result()
        self.assertEqual(corrected["status"], "REPLICATE")
        self.assertNotEqual(corrected["follow_up"]["id"], follow["id"])
        self.assertNotIn("conflicting-snapshot", corrected["fixture_ids"])
        self.read(self.variant, "batch-b", "views", 500, id="correct", supersedes="conflicting-snapshot")
        with self.assertRaisesRegex(ValueError, "already has a correction"):
            self.read(self.variant, "batch-b", "views", 500, id="late", supersedes="conflicting-snapshot")

    def test_zero_measurement_is_distinct_from_small_or_missing_denominator(self):
        self.start()
        for rid, batch in ((self.control, "batch-a"), (self.variant, "batch-b")):
            self.read(rid, batch, "verified_community_joins", 0)
        self.read(self.control, "batch-a", "views", 100)
        self.read(self.variant, "batch-b", "views", 0)
        trial = self.result()
        self.assertEqual(trial["arms"]["A"]["per_1000_views"], 0)
        self.assertIsNone(trial["arms"]["B"]["per_1000_views"])
        self.assertEqual(trial["status"], "INSUFFICIENT_VIEWS")

    def test_observed_snapshot_must_match_post_cohort_window_source_and_value(self):
        reading = {"provider_id": "page_123", "destination": ACCOUNT, "cohort": "beginner",
                   "attribution": "owned_verified", "source": "Community aggregate export",
                   "window_start": START, "as_of": END, "metric": "verified_community_joins", "value": 0}
        evidence = {**{k: v for k, v in reading.items() if k not in {"metric", "value"}},
                    "metrics": {"verified_community_joins": 0}}
        bound = measurement.attach_snapshot(reading, evidence)
        self.assertEqual(bound["sha256"], digest(evidence))
        for change in ({"provider_id": "other"}, {"destination": "other"}, {"cohort": "other"},
                       {"source": "other"}, {"attribution": "unattributed"}, {"as_of": START},
                       {"metrics": {"verified_community_joins": 1}}, {"metrics": {"verified_community_joins": False}}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                measurement.attach_snapshot(reading, {**evidence, **change})
        self.assertRaises(ValueError, measurement.attach_snapshot, reading, None)

    def test_live_requires_current_platform_verification_and_complete_window(self):
        brief = {**self.brief, "id": "campaign-live", "kind": "CAMPAIGN_BRIEF"}
        self.cid = planning.register(self.store, brief)
        self.control = planning.plan(self.store, self.cid)
        self.seal(self.control)
        self.start()  # Simulator batches exist in the ledger. Live scopes ignore them.
        self.assertEqual(self.result()["status"], "AWAITING_PUBLICATION")
        native = []
        for n, rid in enumerate((self.control, self.variant)):
            pid = "page_" + str(n)
            proof = {"provider_id": pid, "public": True, "created_time": START}
            self.store.db.execute("INSERT INTO provider_receipt VALUES(?,?,?,?,?)", (self.cid, rid, ACCOUNT, pid, json_text(proof)))
            native.append({"release": rid, "destination": ACCOUNT, "scope": "campaign", "status": "VERIFIED_PUBLIC", "provider_id": pid})
        row = self.store.db.execute("SELECT * FROM marketing_experiment WHERE campaign=?", (self.cid,)).fetchone()
        self.assertEqual(experiments.assess(self.store, row, [], native, START)["status"], "COLLECTING")
        with patch.object(measurement, "campaign_rows", return_value=native):
            for n, rid in enumerate((self.control, self.variant)):
                for name, value in (("views", 1000), ("verified_community_joins", 8)):
                    self.read(rid, f"observed-{n}", name, value, batch=None, provider_id="page_" + str(n),
                              kind="observed", source_export=True)
        with patch.object(experiments, "campaign_rows", return_value=native):
            trial = self.result()
        self.assertEqual(trial["observed_delta_per_1000"], 0)
        self.assertEqual(trial["status"], "NO_SEPARATION")
        self.assertEqual(len(trial["evidence_ids"]), 4)
        self.assertEqual(trial["fixture_ids"], [])
        self.assertEqual((trial["follow_up"]["factor"], trial["follow_up"]["scope"]), ("cta","campaign"))
        self.assertEqual(trial["follow_up"]["evidence_ids"], trial["evidence_ids"])
        self.assertEqual(self.result()["status"], "AWAITING_PUBLICATION")

    def test_experiment_metrics_imports_only_verified_scope_and_commits_both_counts_together(self):
        self.cid = planning.register(self.store, {**self.brief, "id": "campaign-import", "kind": "CAMPAIGN_BRIEF"})
        self.control = planning.plan(self.store, self.cid)
        self.seal(self.control)
        self.start()
        native = []
        for n, release in enumerate((self.control, self.variant)):
            pid = f"post_{n}"
            proof = {"provider_id": pid, "public": True, "created_time": START}
            self.store.db.execute("INSERT INTO provider_receipt VALUES(?,?,?,?,?)",
                                  (self.cid, release, ACCOUNT, pid, json_text(proof)))
            native.append({"release": release, "destination": ACCOUNT, "scope": "campaign",
                           "status": "VERIFIED_PUBLIC", "provider_id": pid,
                           "provider_counters": {"kind": "lifetime_at_observation", "values": {"views": 5000}}})

        def intake(arm, packet=None):
            return measurement.experiment_metrics(self.store, self.cid, self.eid, arm, packet)

        blocked = intake("A")
        self.assertEqual((blocked["status"], blocked["form"]), ("AWAITING_PUBLICATION", None))
        with patch.object(measurement, "campaign_rows", return_value=native), patch.object(measurement, "utc", return_value=START):
            self.assertEqual(intake("A")["status"], "COLLECTING")
        with patch.object(measurement, "campaign_rows", return_value=native):
            packet = intake("A")["form"]
            initial = measurement.report(self.store, self.cid)["next_experiment"]
            self.assertEqual(initial["arms"]["A"]["latest_platform_counters"]["values"]["views"], 5000)
            self.assertIsNone(initial["arms"]["A"]["views"])
            self.assertEqual((packet["publication"]["provider_id"], packet["publication"]["asset_sha256"]),
                             ("post_0", digest(self.control)))
            packet["metrics"]["views"] = {"value": 1000, "source": "Example platform export"}
            packet["metrics"]["verified_community_joins"] = {"value": -1, "source": "Example owned link totals"}
            with self.assertRaises(ValueError):
                intake("A", packet)
            self.assertEqual(self.store.db.execute("SELECT count(*) FROM measurement").fetchone()[0], 0)
            packet["metrics"]["verified_community_joins"]["value"] = 0
            bad = {**packet, "publication": {**packet["publication"], "destination": "youtube:QuanTechCap"}}
            with self.assertRaisesRegex(ValueError, "no longer matches"):
                intake("A", bad)
            imported = intake("A", packet)
            self.assertEqual(len(imported["readings"]), 2)
            self.assertEqual(intake("A", packet), imported)

            partial = intake("B")["form"]
            partial["metrics"]["views"] = {"value": 500, "source": "Example platform export"}
            self.assertEqual(len(intake("B", partial)["readings"]), 1)
            report = measurement.report(self.store, self.cid)["next_experiment"]
            self.assertEqual(report["status"], "TRACKING_REQUIRED")
            self.assertEqual(report["arms"]["A"]["verified_community_joins"], 0)
            self.assertIsNone(report["arms"]["B"]["verified_community_joins"])
            partial["metrics"]["verified_community_joins"] = {"value": 6, "source": "Example owned link totals"}
            file = self.store.root / "arm-b.json"
            atomic_json(file, partial)
            with patch.object(experiments, "campaign_rows", return_value=native), redirect_stdout(io.StringIO()) as stdout:
                code = cli.run(["--workspace", str(self.store.root), "experiment-metrics", "--campaign", self.cid,
                                "--id", self.eid, "--arm", "B", "--file", str(file)])
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(stdout.getvalue())["experiment_status"], "REPLICATE")
            report = measurement.report(self.store, self.cid)["next_experiment"]
            self.assertEqual((report["status"], report["observed_delta_per_1000"]), ("REPLICATE", 12))
            self.assertEqual(self.store.db.execute("SELECT count(*) FROM measurement").fetchone()[0], 4)
        with patch.object(measurement, "campaign_rows", return_value=[dict(native[0], scope="workspace")]):
            with self.assertRaisesRegex(ValueError, "AWAITING_PUBLICATION"):
                intake("A", packet)

    def test_verified_public_counts_are_scoped_to_destination(self):
        public = {"scope": "campaign", "status": "VERIFIED_PUBLIC", "provider_id": "shared", "release": self.control}
        native = [dict(public, destination=dest) for dest in (ACCOUNT, ACCOUNT, "youtube:QuanTechCap")]
        with patch.object(measurement, "campaign_rows", return_value=native):
            counts = measurement.report(self.store, self.cid)["counts"]
        self.assertEqual(counts["public_confirmations"], 2)

    def test_thc_cta_compares_exact_public_playback_before_importing(self):
        self.cid = planning.register(self.store, {**self.brief, "id": "campaign-playback", "kind": "CAMPAIGN_BRIEF"})
        self.control = planning.plan(self.store, self.cid)
        self.seal(self.control)
        self.enroll(angle=None, cta="Mở bài tập trong nhóm.")
        self.seal(self.variant)
        protocol = json.loads(experiments.get_experiment(self.store, self.cid, self.eid)["protocol"])
        protocol.update(design="thc-cta-experiment-v1", proposal_id="cta-fixture", cta_start_frame=1650, media={})
        native = []
        for name, rid, line, pid in (("A", self.control, "Cách nào hợp với bạn?", "123_456"),
                                      ("B", self.variant, "Mở bài tập trong nhóm.", "123_789")):
            row = self.store.release(self.cid, rid)
            spec = {**json.loads(row["spec"]), "recipe": protocol["design"],
                    "experiment_id": self.eid, "experiment_arm": name, "destinations": [ACCOUNT]}
            self.store.db.execute("UPDATE release SET spec=? WHERE campaign=? AND id=?",
                                  (json_text(spec), self.cid, rid))
            protocol["media"][name] = {"mp4_sha256": row["sha"], "cta_line": line, "frames": 1800}
            post = {"release": rid, "scope": "campaign", "destination": ACCOUNT, "platform": "facebook_page",
                    "status": "VERIFIED_PUBLIC", "provider_id": pid, "permalink": "https://www.facebook.com/" + pid,
                    "binding": digest([pid, rid]), "dispatch": {"operation_id": "op-" + name, "payload_hash": digest(rid)}}
            native.append(post)
            self.store.db.execute("INSERT INTO provider_receipt VALUES(?,?,?,?,?)",
                                  (self.cid, rid, ACCOUNT, pid,
                                   json_text({"provider_id": pid, "public": True, "created_time": START})))
        self.store.db.execute("UPDATE marketing_experiment SET protocol=? WHERE campaign=? AND id=?",
                              (json_text(protocol), self.cid, self.eid))
        with (patch.object(experiments, "campaign_rows", return_value=native),
              patch.object(cta_playback, "campaign_rows", return_value=native),
              patch.object(measurement, "campaign_rows", return_value=native)):
            def prepare(name):
                return cta_playback.prepare(self.store, self.cid, self.eid, name)["form"]

            def record(name, packet):
                return cta_playback.record(self.store, self.cid, self.eid, name, packet)

            def metrics(name):
                return measurement.experiment_metrics(self.store, self.cid, self.eid, name)

            a, b = prepare("A"), prepare("B")
            self.assertEqual(metrics("B")["status"], "AWAITING_PLAYBACK_REVIEW")
            form = {**b, "reviewer": "Fixture reviewer", "picture": "MATCH", "watched_seconds": [54, 60],
                    "observed_line": protocol["media"]["A"]["cta_line"], "note": "Synthetic playback observation."}
            with self.assertRaisesRegex(ValueError, "viewed URL"):
                record("B", {**form, "observed_url": a["observed_url"]})
            with self.assertRaisesRegex(ValueError, "complete closing CTA"):
                record("B", {**form, "watched_seconds": [57, 60]})
            wrong_arm = record("B", form)
            self.assertEqual((wrong_arm["verdict"], metrics("B")["form"]), ("MISMATCH", None))
            with self.assertRaisesRegex(ValueError, "request changed"):
                record("B", {**form, "observed_line": protocol["media"]["B"]["cta_line"]})
            corrected = {**form, **{key: prepare("B")[key] for key in ("request_sha256",)},
                         "observed_line": protocol["media"]["B"]["cta_line"]}
            right_arm = record("B", corrected)
            self.assertEqual(right_arm["verdict"], "MATCH")
            self.assertEqual(right_arm, record("B", corrected))
            native[1]["provider_counters"] = {"kind": "lifetime_at_observation", "values": {"views": 50}}
            draft = metrics("B")["form"]
            self.assertEqual(draft["publication"]["asset_sha256"], protocol["media"]["B"]["mp4_sha256"])
            self.assertIsNone(metrics("A")["form"])
            report = self.result()
            self.assertIsNone(report["arms"]["B"]["views"])
            self.assertEqual(report["arms"]["B"]["playback_review"]["receipt"], right_arm["receipt"])
            native[1]["binding"] = digest("different dispatch")
            self.assertEqual(metrics("B")["status"], "AWAITING_PLAYBACK_REVIEW")
