"""Verify signed release-proving evidence and freeze a reviewed workspace preset."""
import copy
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from engine import media
from revisions import Conflict, digest
import series_library
import style_quality as quality

TRUST_FORMAT = "thc-style-approval-trust/1"
REVIEW_FORMAT = "thc-style-pack-review/1"
EVALUATOR_NAMESPACE = "thc-style-evaluation-v1"
OPERATOR_NAMESPACE = "thc-style-approval-v1"
COMMANDS = ("register", "review-request", "promote")
IDENTITY = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9@._-]{0,99}")
PUBLIC_KEY = re.compile(r"ssh-ed25519 [A-Za-z0-9+/]+={0,2}")


def read_signed(path):
    content = path.read_bytes()
    return content, json.loads(content.decode("utf-8-sig"))


def policy_path():
    if os.name == "nt":
        import ctypes
        common = ctypes.create_unicode_buffer(260)
        if ctypes.windll.shell32.SHGetFolderPathW(None, 35, None, 0, common) != 0:
            raise ValueError("Cannot locate the administrator-managed ProgramData folder.")
        return Path(common.value) / "Talking Head Cutroom" / "style-approval-trust.json"
    return Path("/etc/talking-head-cutroom/style-approval-trust.json")


def trust(workspace):
    path = policy_path()
    quality.require(path.is_file(), "The workspace owner must configure the style approval keys.")
    policy = quality.load(path)
    quality.require(policy.get("format") == TRUST_FORMAT and IDENTITY.fullmatch(policy["workspace_id"])
                    and Path(policy["workspace_path"]).resolve() == workspace.resolve(),
                    "Invalid workspace approval policy.")
    for role in ("operator", "evaluator"):
        principal = policy[role]
        quality.require(IDENTITY.fullmatch(principal["id"]) and PUBLIC_KEY.fullmatch(principal["public_key"]),
                        f"Use an exact {role} identity and Ed25519 public key.")
    evaluator, operator = policy["evaluator"], policy["operator"]
    quality.require(evaluator["id"] != operator["id"] and evaluator["public_key"] != operator["public_key"],
                    "The reviewer and independent evaluator must have different identities and keys.")
    return policy


def verify_signature(content, signature, signer, namespace):
    executable = shutil.which("ssh-keygen")
    quality.require(executable is not None, "Install OpenSSH with file signature verification.")
    raw = signature.read_bytes()
    quality.require(0 < len(raw) <= 16384, "Supply a detached OpenSSH signature.")
    with tempfile.TemporaryDirectory(prefix="thc-style-sign-") as directory:
        root = Path(directory)
        allowed, bound = root / "allowed_signers", root / "evidence.sig"
        allowed.write_text(f'{signer["id"]} {signer["public_key"]}\n', encoding="ascii")
        bound.write_bytes(raw)
        result = subprocess.run(
            [executable, "-Y", "verify", "-f", str(allowed), "-I", signer["id"], "-n", namespace,
             "-s", str(bound)], input=content, capture_output=True, timeout=10, **media.launch_options())
    quality.require(result.returncode == 0, f"Signature rejected for {signer['id']} in {namespace}.")
    return hashlib.sha256(raw).hexdigest()


def candidate_preset(candidate, contract):
    from reverse_edit import PACK

    quality.require(candidate.get("format") == PACK and candidate.get("locked") is False
                    and candidate.get("version") == contract["candidate_version"],
                    "Candidate identity differs from the declared pack version.")
    preset = candidate["preset"]
    quality.require(preset.get("version") == candidate["version"] and preset.get("name") == candidate.get("name"),
                    "Candidate preset version or name does not match the pack.")
    values = series_library.params(preset["params"])
    return {"name": series_library.text(preset["name"]), "creator": series_library.text(preset["creator"]),
            "series": series_library.text(preset["series"]), "params": values}


def register(workspace, candidate_path, contract_path):
    raw, candidate = read_signed(candidate_path)
    contract = quality.load(contract_path)
    contract_sha = quality.validate_contract(contract)
    quality.require(contract["manifest_hash"] == hashlib.sha256(raw).hexdigest(),
                    "The quality contract must pin the exact candidate file.")
    preset = candidate_preset(candidate, contract)
    with workspace.lock:
        styles = series_library.migrate(workspace)["styles"]
        exact = next((s for s in styles.values() if s.get("quality", {}).get("contract_sha256") == contract_sha), None)
        if exact is not None:
            return copy.deepcopy(exact)
        return series_library.create(workspace, {**preset, "quality_contract": contract})


def load_evaluation(ws, style_id, report_path, signature):
    # The signer registry belongs to the workspace owner, outside the submitted release packet.
    raw, report = read_signed(report_path)
    quality.require(report.get("evaluated_scope") == "release-proving" and report.get("test_only") is False,
                    "Development simulations cannot promote style packs.")
    quality.require(not ws.evaluation_access.active, "A development workspace cannot freeze production style packs.")
    policy = trust(ws.root)
    quality.require(report.get("format") == "thc-style-eval/1"
                    and report.get("workspace_id") == policy["workspace_id"] and
                    report.get("evaluator_id") == policy["evaluator"]["id"],
                    "Evaluation belongs to another workspace or evaluator.")
    evaluator_signature = verify_signature(raw, signature, policy["evaluator"], EVALUATOR_NAMESPACE)
    root = report_path.parent
    quality.verify_report_target(root, report)
    style = series_library.migrate(ws)["styles"][style_id]
    quality.require(style.get("quality", {}).get("contract_sha256") == report["contract_sha256"] and
                    quality.validate_contract(style["quality"]["contract"]) == report["contract_sha256"],
                    "Evaluation belongs to another registered quality contract.")
    candidate_ref = report["target_manifest"]
    manifest_raw, manifest = read_signed(root / candidate_ref["path"])
    quality.require(hashlib.sha256(manifest_raw).hexdigest() == candidate_ref["sha256"],
                    "Candidate changed while its evaluation was read.")
    preset = candidate_preset(manifest, report["contract"])
    quality.require(preset["creator"] == policy["creator"] and all(style[key] == preset[key] for key in ("name", "creator", "series"))
                    and style["draft"] == preset["params"], "The candidate's exact draft or owner changed.")
    quality.require(manifest.get("state") == "RECONSTRUCTED_NEEDS_REVIEW" and
                    manifest.get("extraction_lineage") and manifest.get("previews"),
                    "Promotion needs a reconstructed candidate bound to reference and transfer previews.")
    quality.require(quality.summarize(report["contract"], report["checks"])["technical_gate"],
                    "Required quality checks are unresolved.")
    artifact = report["review_artifact"]
    refs = report["dependencies"] + [ref for check in report["checks"] for ref in check["evidence_refs"]]
    available = {ref["sha256"] for ref in refs}
    before, after = (manifest["previews"][kind] for kind in ("equivalent", "transfer"))
    quality.require(before["sha256"] != after["sha256"] and before["props_sha256"] != after["props_sha256"]
                    and {before["sha256"], after["sha256"],
                         manifest["extraction_lineage"]["extracted_sha256"]} <= available,
                    "Release evidence must include the extracted component and both distinct candidate previews.")
    quality.require(Path(artifact["path"]).suffix.lower() == ".mp4" and any(
        record.get("control") != "negative" and record["result"] == "PASS" and record["suite_id"] == "transfer"
        and artifact in record["evidence_refs"] for record in report["checks"]
    ) and quality.verify_evidence(root, artifact), "The reviewed MP4 must be evidence of a passing check in this report.")
    movie = root / artifact["path"]
    duration = media.duration(media.stream(movie, "video"))
    media.stream(movie, "audio")
    quality.require(duration > 0, "The exact reviewed MP4 must have a playable duration.")
    return style, policy, report, artifact, duration, evaluator_signature


def review_request(ws, style_id, report_path, signature, observations):
    with ws.lock:
        style, policy, report, artifact, duration, _ = load_evaluation(ws, style_id, report_path, signature)
        quality.require(observations.get("decision") == "APPROVE" and observations.get("playback_speed") == 1
                        and observations.get("watched_entire_media") is True
                        and observations.get("listened_entire_media") is True,
                        "Record the operator's decision after watching and listening to the exact MP4 at 1×.")
        quality.validate_ratings(observations["ratings"], duration)
        quality.verify_check_evidence(report_path.parent, report)
        return {
            "format": REVIEW_FORMAT, "scope": "style_pack", "test_only": False, "decision": "APPROVE",
            "workspace_id": policy["workspace_id"], "operator_id": policy["operator"]["id"],
            "style_id": style_id, "style_revision": style["revision"], "target": report["target"],
            "contract_sha256": report["contract_sha256"], "evaluation_sha256": digest(report),
            "artifact": artifact, "duration_seconds": duration, "ratings": observations["ratings"],
            "playback_speed": 1, "watched_entire_media": True, "listened_entire_media": True,
        }


def promote(ws, style_id, report_path, evaluation_signature, review_path, review_signature):
    with ws.lock:
        style, policy, report, artifact, duration, eval_sig = load_evaluation(ws, style_id, report_path, evaluation_signature)
        raw, review = read_signed(review_path)
        review_sig = verify_signature(raw, review_signature, policy["operator"], OPERATOR_NAMESPACE)
        quality.require(review.get("format") == REVIEW_FORMAT and review.get("workspace_id") == policy["workspace_id"]
                        and review.get("operator_id") == policy["operator"]["id"]
                        and review.get("style_id") == style_id and review.get("style_revision") == style["revision"],
                        "The signed approval belongs to another workspace, owner or style revision.")
        quality.require(review.get("artifact") == artifact and review.get("duration_seconds") == duration and
                        review.get("playback_speed") == 1 and review.get("watched_entire_media") is True and
                        review.get("listened_entire_media") is True, "Approve the exact MP4 after watching and listening at 1×.")
        validated = quality.before_promotion(report_path.parent, report["target"], report,
                                             {**review, "verified_human_actor": True}, duration_seconds=duration)
        proof = {"target": validated["target"], "contract_sha256": report["contract_sha256"],
                 "evaluation_sha256": validated["evaluation_sha256"], "review_sha256": hashlib.sha256(raw).hexdigest(),
                 "evaluation_signature_sha256": eval_sig, "review_signature_sha256": review_sig,
                 "artifact": artifact, "operator": policy["operator"]["id"], "evaluator": policy["evaluator"]["id"],
                 "workspace_id": policy["workspace_id"], "review": review}
        for locked in style["versions"]:
            number = locked["version"]
            if locked.get("quality_evidence") == proof:
                series_library.preset(ws, style_id, number)
                return {"status": "LOCKED", "style": style_id, "preset": copy.deepcopy(locked), "replayed": True}
            if number == report["target"]["version"]:
                raise Conflict("This candidate version already has a distinct approval.")
        version = {"version": report["target"]["version"], "params": copy.deepcopy(style["draft"]),
                   "locked_fields": list(series_library.DEFAULT), "moments": [],
                   "approved_by": policy["operator"]["id"], "reviewer_kind": "human",
                   "aesthetic_approved": True, "distribution_approved": False, "training_approved": False,
                   "quality_evidence": proof, "created": quality.timestamp(), "rounds": []}
        version["sha256"] = digest(version)
        style["versions"].append(version)
        style["quality"]["state"] = "LOCKED"
        ws.save()
        return {"status": "LOCKED", "style": style_id, "preset": copy.deepcopy(version), "replayed": False}


def add_commands(sub):
    create = sub.add_parser("register", help="Register a draft bound to its exact candidate and quality contract.")
    create.add_argument("--candidate", required=True, type=Path)
    create.add_argument("--contract", required=True, type=Path)
    prepare = sub.add_parser("review-request", help="Prepare exact MP4 observations for the authorized operator to sign.")
    prepare.add_argument("--observations", required=True, type=Path)
    prepare.add_argument("--out", required=True, type=Path)
    commit = sub.add_parser("promote", help="Verify evaluation and approval signatures and save the locked workspace preset.")
    commit.add_argument("--review", required=True, type=Path)
    commit.add_argument("--review-signature", required=True, type=Path)
    for action in (prepare, commit):
        action.add_argument("--style", required=True)
        action.add_argument("--report", required=True, type=Path)
        action.add_argument("--evaluation-signature", required=True, type=Path)
    for action in (create, prepare, commit):
        action.add_argument("--workspace", required=True, type=Path)


def dispatch(args):
    from workspace_session import Session

    with Session(args.workspace) as ws:
        if args.action == "register":
            record = register(ws, args.candidate, args.contract)
            return {"status": "REGISTERED", "style": record["id"], "revision": record["revision"]}
        if args.action == "review-request":
            review = review_request(ws, args.style, args.report.resolve(strict=True),
                                    args.evaluation_signature, quality.load(args.observations))
            with args.out.open("x", encoding="utf-8") as stream:
                json.dump(review, stream, ensure_ascii=False, indent=2, allow_nan=False)
            return {"status": "AWAITING_OPERATOR_SIGNATURE", "review": str(args.out.resolve()),
                    "artifact": review["artifact"], "style": args.style}
        return promote(ws, args.style, args.report.resolve(strict=True), args.evaluation_signature,
                       args.review, args.review_signature)
