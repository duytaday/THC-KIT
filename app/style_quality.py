"""Version-bound development checks for THC style candidates and media."""
from datetime import datetime, timezone
import html
import json
import math
from pathlib import Path
import re

from engine import media
from revisions import digest

GRADER = "thc-style-code/1"
CONTRACT = "thc-quality-contract/1"
RESULT = "thc-check-result/1"
HASH = re.compile(r"[a-f0-9]{64}")
STATES = {"PASS", "FAIL", "NEEDS_REVIEW", "INCONCLUSIVE", "ERROR", "NOT_APPLICABLE"}
CAPABILITY_STATES = {"SUPPORTED", "PROVISIONAL", "UNSUPPORTED"}
RUBRIC = ("semantic_fit", "style_fidelity", "readability", "motion", "demo_evidence", "audio", "restraint")
APPROVAL = {
    "separate_component_pack_master": True,
    "human_required": True,
    "min_dimension_rating": 3,
    "master_watch_listen_speed": 1,
}
CONTRACT_FIELDS = {
    "format", "style_pack_id", "candidate_version", "manifest_hash", "component_versions",
    "supported_workflows", "supported_scene_roles", "supported_aspect_ratios", "supported_languages",
    "payload_limits", "required_runtime_capabilities", "visual_invariants", "motion_invariants",
    "audio_rules", "editorial_rules", "required_evidence", "allowed_variations",
    "known_limitations", "required_eval_suites", "approval_policy", "capabilities", "tolerances",
}


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def save(path, value):
    from uuid import uuid4
    path = Path(path)
    temporary = path.with_name("." + path.name + "." + uuid4().hex)
    try:
        temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False), encoding="utf-8")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def validate_contract(contract):
    require(isinstance(contract, dict) and set(contract) == CONTRACT_FIELDS and
            contract["format"] == CONTRACT, "Use a complete versioned quality contract.")
    require(isinstance(contract["style_pack_id"], str) and bool(contract["style_pack_id"].strip()) and
            type(contract["candidate_version"]) is int and contract["candidate_version"] > 0 and
            isinstance(contract["manifest_hash"], str) and HASH.fullmatch(contract["manifest_hash"]),
            "Pin the style pack, candidate version and manifest hash.")
    for field in ("component_versions", "payload_limits", "capabilities", "tolerances"):
        require(isinstance(contract[field], dict) and bool(contract[field]), f"Declare {field}.")
    for field in ("supported_workflows", "supported_scene_roles", "supported_aspect_ratios",
                  "supported_languages", "required_runtime_capabilities", "visual_invariants",
                  "motion_invariants", "audio_rules", "editorial_rules", "required_evidence",
                  "allowed_variations", "known_limitations", "required_eval_suites"):
        seq = contract[field]
        require(isinstance(seq, list) and all(isinstance(v, str) and v.strip() for v in seq)
                and len(seq) == len(set(seq)), f"Use a list of distinct declarations for {field}.")
    require(set(contract["supported_aspect_ratios"]) <= {"9:16", "16:9"}, "Unknown video profile.")
    require(contract["approval_policy"] == APPROVAL, "This contract relaxes the minimum approval policy.")
    require(bool(contract["required_eval_suites"]), "Declare required suites.")
    for name, item in contract["capabilities"].items():
        require(isinstance(item, dict) and set(item) == {"status", "required_checks"} and
                item["status"] in CAPABILITY_STATES and isinstance(item["required_checks"], list) and
                all(isinstance(k, str) and k for k in item["required_checks"]),
                f"Invalid capability {name}.")
        if item["status"] == "SUPPORTED":
            require(bool(item["required_checks"]), f"Supported capability {name} needs required checks.")
    for name, item in contract["tolerances"].items():
        require(isinstance(item, dict) and set(item) == {"value", "unit", "fixture", "ground_truth", "owner", "version"}
                and type(item["value"]) in (float, int) and math.isfinite(item["value"]) and item["value"] >= 0
                and all(isinstance(item[k], str) and item[k].strip() for k in ("unit", "fixture", "ground_truth", "owner", "version")),
                f"Freeze the source, unit and scope of tolerance {name}.")
    return digest(contract)


def evidence(root, file):
    root, file = Path(root).resolve(strict=True), Path(file).resolve(strict=True)
    require(file.is_file() and file.is_relative_to(root), "Evidence must be a file in the trial workspace.")
    return {"path": file.relative_to(root).as_posix(), "sha256": media.sha(file), "bytes": file.stat().st_size}


def verify_evidence(root, artifact):
    return evidence(root, Path(root) / artifact["path"]) == artifact


def check(identity, check_id, gate, result, expected, observed, *, refs=(), ranges=(),
          reason=None, fix=None, metric=None, tolerance=None, severity="critical"):
    require(result in STATES and (result == "PASS" or reason), "Declare the check result and reason.")
    require(result != "PASS" or bool(refs), "A passing check needs inspectable evidence.")
    return dict(format=RESULT, **identity, check_id=check_id, gate=gate, grader_type="code",
                grader_version=GRADER, result=result, severity=severity, expected=expected,
                observed=observed, metric_name=metric[0] if metric else None,
                metric_value=metric[1] if metric else None, unit=metric[2] if metric else None,
                tolerance=tolerance, evidence_refs=list(refs), time_ranges=list(ranges),
                confidence="measured" if result in ("PASS", "FAIL") else "unresolved",
                failure_reason=reason, suggested_fix=fix, created_at=timestamp())


def matching_events(expected, predicted, window):
    """Maximum one-to-one matching, per event kind, within a predeclared window."""
    match = {}

    def assign(i, seen):
        actual = predicted[i]
        candidates = sorted(
            ((abs(actual["at"] - wanted["at"]), j) for j, wanted in enumerate(expected)
             if actual["kind"] == wanted["kind"] and abs(actual["at"] - wanted["at"]) <= window))
        for _, j in candidates:
            if j not in seen:
                seen.add(j)
                if j not in match or assign(match[j], seen):
                    match[j] = i
                    return True
        return False

    for i in range(len(predicted)):
        assign(i, set())
    tp = len(match)
    return dict(tp=tp, fp=len(predicted)-tp, fn=len(expected)-tp,
                precision=tp/len(predicted) if predicted else None,
                recall=tp/len(expected) if expected else None,
                predicted=len(predicted), expected=len(expected), window_seconds=window)


def summarize(contract, records):
    required = {key for c in contract["capabilities"].values() if c["status"] != "UNSUPPORTED"
                for key in c["required_checks"]}
    rows = [r for r in records if r.get("control") != "negative"]
    cases = {}
    for row in rows:
        cases.setdefault(row["case_id"], []).append(row["result"])
    outcomes = {case: ("failed" if "FAIL" in states else "passed" if all(s == "PASS" for s in states)
                       else "not_applicable" if all(s == "NOT_APPLICABLE" for s in states)
                       else "unresolved") for case, states in cases.items()}
    statuses = {key: [r["result"] for r in rows if r["check_id"] == key] for key in sorted(required)}
    unmet = [key for key, vals in statuses.items() if not vals or set(vals) != {"PASS"}]
    suites = sorted(set(contract["required_eval_suites"]) - {r["suite_id"] for r in rows})
    controls = [r for r in records if r.get("control") == "negative"]
    invalid_controls = [r["check_id"] for r in controls if r["result"] != "FAIL"]
    invalid_controls.extend("missing:"+s for s in sorted(set(contract["required_eval_suites"]) -
                                                        {r["suite_id"] for r in controls}))
    hard = [r["check_id"] for r in rows if r["severity"] == "critical" and r["result"] != "PASS"]
    return dict(cases=outcomes, counts={v: list(outcomes.values()).count(v)
                                     for v in ("passed", "failed", "unresolved", "not_applicable")},
                unmet_required=unmet, missing_suites=suites, critical_unresolved=hard,
                negative_control_errors=invalid_controls,
                technical_gate=(not (unmet or suites or hard or invalid_controls)),
                promotion="NEEDS_HUMAN_REVIEW" if not (unmet or suites or hard or invalid_controls)
                          else "BLOCKED")


def verify_report_target(root, report):
    contract = report["contract"]
    require(validate_contract(contract) == report["contract_sha256"], "Quality contract changed.")
    target = report["target"]
    require(target == {"id":contract["style_pack_id"], "version":contract["candidate_version"],
                       "hash":contract["manifest_hash"]}, "Evaluation belongs to a different candidate.")
    report_artifact = report["target_manifest"]
    require(verify_evidence(root, report_artifact) and report_artifact["sha256"] == target["hash"],
            "Candidate manifest bytes changed.")
    require(all((row["target_id"],row["target_version"],row["target_hash"],row["trial_id"]) ==
                (target["id"],target["version"],target["hash"],report["trial_id"]) for row in report["checks"]),
            "A check belongs to another candidate or trial.")


def validate_ratings(ratings, duration_seconds=None):
    require(isinstance(ratings, dict) and set(ratings) == set(RUBRIC),
            "Supply observations for every review dimension.")
    for dimension in RUBRIC:
        r = ratings[dimension]
        span = r.get("time_range", [])
        require(type(r.get("rating")) is int and APPROVAL["min_dimension_rating"] <= r["rating"] <= 4 and
                isinstance(span, list) and len(span) == 2
                and all(type(t) in (int, float) and math.isfinite(t) for t in span)
                and 0 <= span[0] < span[1] and (duration_seconds is None or span[1] <= duration_seconds)
                and all(isinstance(r.get(k), str) and r[k].strip() for k in ("observation", "impact", "suggested_fix")),
                f"Human rubric is missing, out of range or below threshold for {dimension}.")


def verify_check_evidence(root, report):
    for ref in report["dependencies"] + [e for check in report["checks"] for e in check["evidence_refs"]]:
        require(verify_evidence(root, ref), "Evaluation evidence or dependency changed.")


def before_promotion(root, target, report, review, *, duration_seconds=None):
    """Recheck target, report and evidence at time of an authenticated application call."""
    require(report.get("evaluated_scope") == "release-proving" and report.get("test_only") is False,
            "Development simulations cannot promote style packs.")
    verify_report_target(root, report)
    require(target == report["target"], "Evaluation belongs to a different candidate.")
    contract = report["contract"]
    require(summarize(contract, report["checks"])["technical_gate"], "Required quality checks are unresolved.")
    require(isinstance(review, dict) and review.get("verified_human_actor") is True and
            review.get("test_only") is False and review.get("scope") == "style_pack" and
            review.get("target") == target and review.get("contract_sha256") == report["contract_sha256"] and
            review.get("evaluation_sha256") == digest(report) and review.get("decision") == "APPROVE",
            "Approval needs an exact-pack decision from the application's human review surface.")
    validate_ratings(review.get("ratings"), duration_seconds)
    verify_check_evidence(root, report)
    return {"status": "ELIGIBLE", "target": target, "evaluation_sha256": digest(report)}


def view(report):
    esc = lambda value: html.escape(str(value))
    rows = []
    for r in report["checks"]:
        refs = " ".join(f'<a href="{esc(e["path"])}">{esc(e["path"])}</a>' for e in r["evidence_refs"])
        rows.append("<tr>" + "".join(f"<td>{esc(v)}</td>" for v in
            (r["case_id"], r.get("control", "positive"), r["gate"], r["check_id"], r["result"],
             r["time_ranges"], r["failure_reason"] or "", r["suggested_fix"] or "")) + f"<td>{refs}</td></tr>")
    return """<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Nghiệm thu style THC</title><style>
body{font:15px system-ui;background:#111723;color:#eef3f9;padding:clamp(12px,3vw,36px)}
main{max-width:1180px;margin:auto}.table{overflow:auto}table{border-collapse:collapse;width:100%}
td,th{text-align:left;vertical-align:top;padding:10px;border-bottom:1px solid #344050;overflow-wrap:anywhere}
a{color:#9ce7d7}caption{margin:12px 0;text-align:left}
</style><main><h1>Nghiệm thu style THC</h1>""" + (
        f"<p>Promotion · {esc(report['summary']['promotion'])}. Development fixtures · "
        f"{esc(report['summary']['counts'])}.</p>") + (
        "<div class=table><table><caption>Kiểm tra theo ca và mốc</caption>"
        "<tr><th>Ca</th><th>Control</th><th>Gate</th><th>Kiểm tra</th><th>Kết quả</th>"
        "<th>Mốc</th><th>Lý do</th><th>Cách sửa</th><th>Bằng chứng</th></tr>"
        + "".join(rows) + "</table></div></main>")
