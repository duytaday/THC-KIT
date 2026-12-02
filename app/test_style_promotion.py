import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import headless
import series_library
import style_promotion as promotion
import style_quality as quality
from reverse_edit import PACK
from workspace_session import Session


@unittest.skipUnless(shutil.which("ssh-keygen"), "OpenSSH file signing is unavailable")
class SimulatedStyleApproval(unittest.TestCase):
    """Disposable fixture keys exercise the verifier without provisioning any trusted user."""
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.workspace = self.root / "test-workspace"
        self.evaluation, self.review = self.root / "report.json", self.root / "review.json"
        self.policy_path = self.root / "test-only-policy.json"
        self.keys = {}
        policy = {"format": promotion.TRUST_FORMAT, "workspace_id": "TEST-ONLY-STYLE",
                  "workspace_path": str(self.workspace), "creator": "test-fixture-creator"}
        for role in ("evaluator", "operator"):
            key = self.root / (role + "-test-only")
            subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key)],
                           check=True, capture_output=True, timeout=10)
            self.keys[role] = key
            policy[role] = {"id": role + "-test-only",
                            "public_key": " ".join(key.with_suffix(".pub").read_text().split()[:2])}
        quality.save(self.policy_path, policy)
        for mock in (patch.object(promotion, "policy_path", return_value=self.policy_path),
                     patch.object(promotion.media, "stream", return_value={"duration": 4})):
            mock.start()
            self.addCleanup(mock.stop)
        self.policy = policy
        self.contract_path = self.root / "contract.json"
        template = Path(__file__).parents[1] / "examples/style-quality/contract.json"
        self.contract = quality.load(template)
        refs = []
        for name in ("extract.mp4", "equivalent.mp4", "transfer.mp4"):
            file = self.root / name
            file.write_bytes(f"Unit fixture only {name}".encode())
            refs.append(quality.evidence(self.root, file))
        manifest = {"format": PACK, "state": "RECONSTRUCTED_NEEDS_REVIEW", "locked": False,
                    "name": "Review signature fixture", "version": 1,
                    "preset": {"name": "Review signature fixture", "version": 1, "creator": policy["creator"],
                               "series": "TEST", "params": {"theme": "brand"}},
                    "extraction_lineage": {"extracted_sha256": refs[0]["sha256"]},
                    "previews": {"equivalent": {"sha256": refs[1]["sha256"], "props_sha256": "1"*64},
                                 "transfer": {"sha256": refs[2]["sha256"], "props_sha256": "2"*64}}}
        self.candidate = self.root / "candidate.json"
        quality.save(self.candidate, manifest)
        manifest_evidence = quality.evidence(self.root, self.candidate)
        self.contract["manifest_hash"] = manifest_evidence["sha256"]
        quality.save(self.contract_path, self.contract)
        target = {"id": self.contract["style_pack_id"], "version": 1, "hash": manifest_evidence["sha256"]}
        identity = {"target_id": target["id"], "target_version": 1, "target_hash": target["hash"],
                    "trial_id": "unit-test-only"}
        checks = []
        for suite, test_case, check_ids in (("extraction", "A", ["A.source", "A.excerpt", "A.motion", "A.crop"]),
                                           ("transfer", "B", ["B.transfer", "B.editorial"]),
                                           ("trajectory", "C", ["C.revision"])):
            for check_id in check_ids:
                checks.append(quality.check({**identity, "suite_id": suite, "case_id": test_case,
                                             "control": "positive"}, check_id, "fixture", "PASS",
                                            "unit fixture only", True, refs=refs))
            checks.append(quality.check({**identity, "suite_id": suite, "case_id": test_case, "control": "negative"},
                                        test_case+".controls", "fixture", "FAIL", "unit fixture only",
                                        False, refs=refs, reason="synthetic control"))
        self.report = {"format": "thc-style-eval/1", "evaluated_scope": "release-proving", "test_only": False,
                       "workspace_id": policy["workspace_id"], "evaluator_id": policy["evaluator"]["id"],
                       "trial_id": identity["trial_id"], "target": target, "target_manifest": manifest_evidence,
                       "contract": self.contract, "contract_sha256": quality.validate_contract(self.contract),
                       "checks": checks, "dependencies": refs, "review_artifact": refs[2]}
        quality.save(self.evaluation, self.report)
        self.eval_signature = self.sign("evaluator", self.evaluation, promotion.EVALUATOR_NAMESPACE)
        self.observations = {"decision": "APPROVE", "playback_speed": 1, "watched_entire_media": True,
                             "listened_entire_media": True,
                             "ratings": {d: {"rating": 3, "time_range": [1, 2], "observation": "unit fixture",
                                             "impact": "unit fixture", "suggested_fix": "unit fixture"}
                                         for d in quality.RUBRIC}}
        with Session(self.workspace) as ws:
            self.style = promotion.register(ws, self.candidate, self.contract_path)["id"]

    def sign(self, role, path, namespace):
        signature = Path(str(path) + ".sig")
        subprocess.run(["ssh-keygen", "-Y", "sign", "-f", str(self.keys[role]), "-n", namespace, str(path)],
                       check=True, capture_output=True, timeout=10)
        return signature

    def review_document(self, ws):
        return promotion.review_request(ws, self.style, self.evaluation, self.eval_signature, self.observations)

    def test_exact_signatures_lock_one_version_and_cli_can_select_it(self):
        with Session(self.workspace) as ws:
            quality.save(self.review, self.review_document(ws))
            sig = self.sign("operator", self.review, promotion.OPERATOR_NAMESPACE)
            result = promotion.promote(ws, self.style, self.evaluation, self.eval_signature, self.review, sig)
            self.assertEqual(result["status"], "LOCKED")
            self.assertFalse(result["replayed"])
            self.assertFalse(result["preset"]["distribution_approved"])
            self.assertFalse(result["preset"]["training_approved"])
        digest = result["preset"]["sha256"]
        with Session(self.workspace) as ws:
            again = promotion.promote(ws, self.style, self.evaluation, self.eval_signature, self.review, sig)
            self.assertTrue(again["replayed"])
            self.assertEqual(headless.style_config({"preset":self.style}, ws)["sha256"], digest)
            self.assertEqual(len(series_library.migrate(ws)["styles"][self.style]["versions"]), 1)

    def test_wrong_signer_wrong_mp4_and_old_revision_are_refused(self):
        with Session(self.workspace) as ws:
            approved = self.review_document(ws)
            quality.save(self.review, approved)
            wrong = self.sign("evaluator", self.review, promotion.OPERATOR_NAMESPACE)
            args = (ws, self.style, self.evaluation, self.eval_signature)
            with self.assertRaisesRegex(ValueError, "Signature rejected"):
                promotion.promote(*args, self.review, wrong)
            mismatched = self.root / "different-mp4.json"
            quality.save(mismatched, {**approved, "artifact":self.report["dependencies"][1]})
            wrong_mp4 = self.sign("operator", mismatched, promotion.OPERATOR_NAMESPACE)
            with self.assertRaisesRegex(ValueError, "exact MP4"):
                promotion.promote(*args, mismatched, wrong_mp4)
            stale_file = self.root / "before-revision.json"
            quality.save(stale_file, approved)
            stale = self.sign("operator", stale_file, promotion.OPERATOR_NAMESPACE)
            series_library.update(ws, {"style":self.style, "revision":1, "patch":{"theme":"brand"}})
            with self.assertRaisesRegex(ValueError, "style revision"):
                promotion.promote(*args, stale_file, stale)
            self.assertEqual(series_library.migrate(ws)["styles"][self.style]["versions"], [])

    def test_development_report_and_changed_artifact_are_refused(self):
        with Session(self.workspace) as ws:
            dev = self.root / "development.json"
            quality.save(dev, {**self.report, "evaluated_scope":"development", "test_only":True})
            signature = self.sign("evaluator", dev, promotion.EVALUATOR_NAMESPACE)
            with self.assertRaisesRegex(ValueError, "Development simulations"):
                promotion.review_request(ws, self.style, dev, signature, self.observations)
            altered = self.root / "edited-report.json"
            quality.save(altered, {**self.report, "modified":True})
            with self.assertRaisesRegex(ValueError, "Signature rejected"):
                promotion.review_request(ws, self.style, altered, self.eval_signature, self.observations)
            quality.save(self.review, self.review_document(ws))
            sig = self.sign("operator", self.review, promotion.OPERATOR_NAMESPACE)
            (self.root/"equivalent.mp4").write_bytes(b"modified dependency")
            with self.assertRaisesRegex(ValueError, "evidence or dependency changed"):
                promotion.promote(ws, self.style, self.evaluation, self.eval_signature, self.review, sig)
            self.assertFalse(series_library.migrate(ws)["styles"][self.style]["versions"])
