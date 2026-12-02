import hashlib
import tempfile
from pathlib import Path
from types import SimpleNamespace
import threading
import unittest

from automarketing.native import thc_evidence
import qc_bridge
import series_library
from style_quality import before_promotion, evidence, matching_events, save, summarize, validate_contract, verify_report_target
from style_quality_harness import DEFAULTS, development_manifest, load


class StyleQualityTest(unittest.TestCase):
    def test_duplicate_predictions_do_not_inflate_recall(self):
        row = matching_events([{"kind":"entry","at":1.0}],
            [{"kind":"entry","at":1.0},{"kind":"entry","at":1.02},{"kind":"exit","at":1.0}], .034)
        self.assertEqual((row["tp"],row["fp"],row["fn"]), (1,2,0))
        self.assertEqual(row["precision"], 1/3)

    def test_missing_negative_and_unreviewed_editorial_block_promotion(self):
        contract = load(DEFAULTS/"contract.json")
        checks = [{"case_id":"A","suite_id":"extraction","check_id":"A.crop","result":"PASS","severity":"critical"},
                  {"case_id":"B","suite_id":"transfer","check_id":"B.editorial","result":"NEEDS_REVIEW","severity":"critical"}]
        result = summarize(contract,checks)
        self.assertIn("B.editorial",result["unmet_required"])
        self.assertIn("missing:extraction",result["negative_control_errors"])
        self.assertEqual(result["promotion"],"BLOCKED")

    def test_development_report_never_promotes(self):
        contract = load(DEFAULTS/"contract.json")
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            candidate = root/"candidate.json"
            save(candidate,{"test_only":True})
            target = dict(id=contract["style_pack_id"],version=1,hash=evidence(root,candidate)["sha256"])
            contract["manifest_hash"] = target["hash"]
            report = dict(contract=contract,contract_sha256=validate_contract(contract),target=target,
                          target_manifest=evidence(root,candidate),evaluated_scope="development",test_only=True)
            with self.assertRaisesRegex(ValueError,"Development simulations"):
                before_promotion(root,target,report,{"verified_human_actor":True})

    def test_summary_and_promotion_bind_candidate_and_trial(self):
        contract = load(DEFAULTS/"contract.json")
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            candidate = root/"candidate.json"
            save(candidate, {"test_only":True})
            artifact = evidence(root, candidate)
            contract["manifest_hash"] = artifact["sha256"]
            target = {"id":contract["style_pack_id"], "version":contract["candidate_version"],
                      "hash":artifact["sha256"]}
            check = dict(target_id=target["id"], target_version=target["version"],
                         target_hash=target["hash"], trial_id="this-trial")
            report = dict(contract=contract, contract_sha256=validate_contract(contract), target=target,
                          target_manifest=artifact, trial_id="this-trial", checks=[check],
                          evaluated_scope="release-proving", test_only=False)
            verify_report_target(root, report)
            wrong_target = {**target, "version":target["version"]+1}
            with self.assertRaisesRegex(ValueError, "different candidate"):
                before_promotion(root, wrong_target, {**report, "target":wrong_target}, {})
            check["trial_id"] = "previous-trial"
            with self.assertRaisesRegex(ValueError, "another candidate or trial"):
                verify_report_target(root, report)

    def test_style_snapshot_cannot_lock_a_governed_candidate(self):
        contract = load(DEFAULTS/"contract.json")
        ws = SimpleNamespace(lock=threading.RLock(),data={},save=lambda:None)
        record = series_library.create(ws,dict(name="Dev pack",creator="owner",series="finance",
                                               quality_contract=contract))
        series_library.migrate(ws)["rounds"]["example"] = dict(id="example",style=record["id"],choices=["B"])
        with self.assertRaisesRegex(ValueError,"quality promotion"):
            series_library.freeze(ws,dict(style=record["id"],revision=1,reviewer_kind="human",
                                           reviewer="Unverified client field",aesthetic_confirmed=True))
        self.assertEqual(series_library.migrate(ws)["styles"][record["id"]]["versions"],[])

    def test_dev_split_rejects_hidden_artifact_role(self):
        doc = load(DEFAULTS/"development.json")
        doc["cases"][0]["roles"].append("future_feedback")
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/"dataset.json"
            save(path,doc)
            with self.assertRaisesRegex(ValueError,"hidden or future"):
                development_manifest(path)

    def test_same_mp4_with_changed_evidence_is_not_the_same_review(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            found = {"id":"auto-pickup-0","status":"UNASSIGNED","subject":"Save",
                     "claim":"Bấm nút lưu.","intended_visual":"Cần thấy kết quả đã lưu."}
            (root/"edit.mp4").write_bytes(b"fixture, bytes only")
            captions = b"synthetic srt"
            (root/"captions.srt").write_bytes(captions)
            save(root/"render-project.json",{})
            save(root/"acceptance-profile.json",{"proof_followups":[found]})
            bundle = {p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in root.iterdir()}
            entry = {"sha256":bundle["edit.mp4"],"auto_render_binding":"bound"}
            save(root/"qc.json",{"bundle":bundle})
            with self.assertRaisesRegex(ValueError,"required demonstration"):
                qc_bridge.frozen_review_profile(root)
            rows, repair = thc_evidence(root,root,entry,captions,[{"text":"Bấm nút lưu.","start":1.2}])
            self.assertEqual([(v["scene"],v["at"]) for v in rows],[("auto-pickup-0",1.2)])
            self.assertIsNone(repair)
            save(root/"acceptance-profile.json",{"proof_followups":[]})
            with self.assertRaisesRegex(ValueError,"exact export"):
                thc_evidence(root,root,entry,captions,[])
            with self.assertRaisesRegex(ValueError,"QC bundle changed"):
                qc_bridge.frozen_review_profile(root)
