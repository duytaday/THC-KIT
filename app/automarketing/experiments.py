"""Prospective one-scene marketing comparisons, tied to two releases and one account."""
from datetime import timedelta
import json

from . import planning
from .distribution import instant
from .production import validate_package
from .reconciliation import campaign_rows
from .store import atomic_json, digest, identifier, json_text, utc


METRIC_SOURCE = {
    "verified_community_joins": "owned_verified",
    "qualified_participants": "owned_verified",
    "enrolments": "owned_verified",
    "clicks": "platform_reported",
    "engaged": "platform_reported",
}
ACTIONS = {
    "AWAITING_RENDER": "Dựng bản còn thiếu và kiểm đúng phiên bản trước khi bàn giao.",
    "AMBIGUOUS_PUBLICATION": "Đối chiếu các lần đăng của phiên bản này. Cần xác định duy nhất một lần đăng để tính tỷ lệ.",
    "AWAITING_PUBLICATION": "Chờ bằng chứng đăng đúng tài khoản cho cả hai bản sau khi đăng ký thử nghiệm.",
    "COLLECTING": "Chờ đủ kỳ đo tính từ thời điểm từng bài lên sóng.",
    "CONFLICTING_MEASUREMENTS": "Đối chiếu lại số đo mâu thuẫn của cùng bài, nhóm khán giả và kỳ đo.",
    "TRACKING_REQUIRED": "Bổ sung chỉ số còn thiếu cho đúng bài, nhóm khán giả và kỳ đo.",
    "INSUFFICIENT_VIEWS": "Lặp lại thử nghiệm với mức tiếp cận đủ lớn theo ngưỡng đã đăng ký.",
    "REPLICATE": "Lặp lại phép so sánh trên một nhóm mới trước khi thay đổi chiến lược.",
    "NO_SEPARATION": "Hai tỷ lệ bằng nhau. Lập giả thuyết mới và chỉ thay đổi một yếu tố.",
}


def register(store, cid, control, destination, *, cohort, window_hours, min_views, hypothesis, angle=None, cta=None):
    brief = store.campaign(cid)
    if brief.get("kind") not in {"TEST_BRIEF", "CAMPAIGN_BRIEF"}:
        raise ValueError("Use a test or campaign brief with an explicit publication scope.")
    base = store.release(cid, control)
    spec = json.loads(base["spec"])
    if not base["sha"] or store.held_version(cid, control):
        raise ValueError("Select a rendered control version that is available for use.")
    if spec.get("recipe") != "qtc-original-motion-v1" or spec.get("repair_of") or spec.get("experiment_id"):
        raise ValueError("This experiment builder needs a local video storyboard as its control.")
    validate_package(store.folder(cid, control), base)
    metric = brief["primary_metric"]
    if metric not in METRIC_SOURCE or (metric == "qualified_participants" and not brief["targets"].get("qualification_rule")):
        raise ValueError("Select a countable primary outcome with a defined attribution or qualification rule.")
    if destination not in spec["destinations"] or bool(angle) == bool(cta):
        raise ValueError("Select one enrolled destination and change either the opening or the CTA.")
    identifier(cohort)
    hypothesis = planning.required_text({"hypothesis": hypothesis}, "hypothesis", 500)
    if type(window_hours) is not int or not 1 <= window_hours <= 720 or type(min_views) is not int or min_views < 1:
        raise ValueError("Use a 1–720 hour observation window and a positive minimum view count for each arm.")
    if angle:
        choice = next((a for a in brief["angles"] if a["id"] == angle), None)
        if choice is None:
            raise ValueError("Choose an opening angle from the brief.")
        scene = spec["scenes"][0]
        fields = {"title": choice["hook"], "caption": choice.get("opening", choice["hook"])}
        factor = "opening"
    else:
        scene = spec["scenes"][-1]
        if scene["treatment"] != "cta":
            raise ValueError("Select a video with a closing CTA.")
        wording = planning.required_text({"cta": cta}, "cta", 190)
        fields = {"line": wording, "caption": wording}
        factor = "cta"
    if all(scene[k] == v for k, v in fields.items()):
        raise ValueError("The challenger must differ from the control.")
    protocol = {"design": "single-scene-single-account-v1", "campaign": cid, "control": control,
                "control_sha": base["sha"], "destination": destination,
                "cohort": cohort, "window_hours": window_hours, "min_views": min_views, "metric": metric,
                "hypothesis": hypothesis, "factor": factor, "scene": scene["id"], "replacement": fields,
                "scope": "fixture" if brief["kind"] == "TEST_BRIEF" else "campaign"}
    eid = "exp-" + digest(protocol)[:20]
    variant = planning.plan(store, cid, changes={"scene": scene["id"], "set": fields},
                            base_version=control, experiment=(eid, destination))
    with store.tx():
        written = store.db.execute("INSERT OR IGNORE INTO marketing_experiment VALUES(?,?,?,?,?,?)",
                                   (cid, eid, control, variant, json_text(protocol), utc()))
        if written.rowcount:
            store.event(cid, "experiment.registered", {"id": eid, "control": control, "variant": variant, "factor": factor})
    return eid, variant


def _exposures(store, row, protocol, rid, native):
    cid, dest = row["campaign"], protocol["destination"]
    if protocol["scope"] == "fixture":
        trials = store.db.execute(
            "SELECT d.batch,d.scheduled FROM destination d JOIN batch b ON d.campaign=b.campaign AND d.batch=b.id "
            "WHERE b.campaign=? AND b.release=? AND d.dest=? AND d.status='PUBLISHED_TEST'", (cid, rid, dest))
        posts = [(r["batch"], instant(r["scheduled"])) for r in trials]
    else:
        ids = {r.get("provider_id") for r in native if r["release"] == rid and r["destination"] == dest
               and r["scope"] == "campaign" and r["status"] == "VERIFIED_PUBLIC"}
        receipt = store.db.execute("SELECT payload FROM provider_receipt WHERE campaign=? AND release=? AND dest=?",
                                   (cid, rid, dest)).fetchone()
        proof = json.loads(receipt[0]) if receipt else {}
        posts = [(proof["provider_id"], instant(proof["created_time"]))] if proof.get("provider_id") in ids and proof.get("public") else []
    return [(key, start) for key, start in posts if start >= instant(row["registered"])]


def _arm(store, row, protocol, rid, readings, native, now):
    metric = protocol["metric"]
    arm = {"release": rid, "evidence_ids": [], "views": None, metric: None, "per_1000_views": None}
    if not store.release(row["campaign"], rid)["sha"]:
        return dict(arm, status="AWAITING_RENDER")
    posts = _exposures(store, row, protocol, rid, native)
    if len(posts) != 1:
        return dict(arm, status="AMBIGUOUS_PUBLICATION" if posts else "AWAITING_PUBLICATION")
    reference, start = posts[0]
    end = start + timedelta(hours=protocol["window_hours"])
    arm.update(publication=reference, window_start=start.isoformat(), window_end=end.isoformat())
    simulated = protocol["scope"] == "fixture"
    if not simulated and now < end:
        return dict(arm, status="COLLECTING")
    key, kind = ("batch", "fixture") if simulated else ("provider_id", "observed")
    samples = [r for r in readings if r["kind"] == kind and r.get(key) == reference and r.get("release") == rid
               and (simulated or isinstance(r.get("source_snapshot"), dict) and r["source_snapshot"].get("sha256"))
               and r["destination"] == protocol["destination"] and r.get("cohort") == protocol["cohort"]
               and r.get("window_start") and instant(r["window_start"]) == start and instant(r["as_of"]) == end]
    retired_ids = {r["supersedes"] for r in samples if r.get("supersedes")}
    samples = [r for r in samples if r["id"] not in retired_ids]
    for name, provenance in [("views", "platform_reported"), (metric, METRIC_SOURCE[metric])]:
        matching = [r for r in samples if r["metric"] == name and r["attribution"] == provenance]
        arm["evidence_ids"].extend(sorted(r["id"] for r in matching))
        values = {r["value"] for r in matching}
        if len(values) > 1:
            return dict(arm, status="CONFLICTING_MEASUREMENTS")
        if values:
            arm[name] = values.pop()
    if arm["views"] is None or arm[metric] is None:
        return dict(arm, status="TRACKING_REQUIRED")
    if arm["views"] < protocol["min_views"]:
        return dict(arm, status="INSUFFICIENT_VIEWS")
    arm["per_1000_views"] = round(1000 * arm[metric] / arm["views"], 3)
    return dict(arm, status="MEASURED")


def assess(store, row, readings, native, now=None):
    protocol = json.loads(row["protocol"])
    at = instant(now or utc())
    arms = {name: _arm(store, row, protocol, row[field], readings, native, at)
            for name, field in (("A", "control"), ("B", "variant"))}
    statuses = {a["status"] for a in arms.values()}
    status = next((s for s in ACTIONS if s in statuses), None)
    difference = None
    if status is None:
        a, b = arms.values()
        metric = protocol["metric"]
        difference = round(1000 * (b[metric] / b["views"] - a[metric] / a["views"]), 3)
        status = "NO_SEPARATION" if a[metric] * b["views"] == b[metric] * a["views"] else "REPLICATE"
    ids = sorted({i for arm in arms.values() for i in arm["evidence_ids"]})
    simulated = protocol["scope"] == "fixture"
    owner = {"AWAITING_RENDER": "AutoVideo", "AWAITING_PUBLICATION": "AutoPost", "AMBIGUOUS_PUBLICATION": "AutoPost",
             "REPLICATE": "AutoContent", "NO_SEPARATION": "AutoContent"}.get(status, "Analyst")
    return {**protocol, "id": row["id"], "variant": row["variant"], "registered": row["registered"], "owner": owner,
            "status": status, "decision": ACTIONS[status], "winner": None, "primary_metric": protocol["metric"],
            "arms": arms, "observed_delta_per_1000": difference if not simulated else None,
            "fixture_delta_per_1000": difference if simulated else None,
            "evidence_ids": [] if simulated else ids, "fixture_ids": ids if simulated else []}


def save_result(store, cid, eid):
    with store.tx():
        row = store.db.execute("SELECT * FROM marketing_experiment WHERE campaign=? AND id=?", (cid, identifier(eid))).fetchone()
        if not row:
            raise ValueError("The experiment is unknown in this campaign.")
        readings = [json.loads(r[0]) for r in store.db.execute("SELECT payload FROM measurement WHERE campaign=?", (cid,))]
        result = assess(store, row, readings, campaign_rows(store, cid))
        fingerprint = digest(result)
        latest = store.db.execute(
            "SELECT json_extract(payload,'$.fingerprint') FROM event WHERE campaign=? AND kind='experiment.assessed' "
            "AND json_extract(payload,'$.id')=? ORDER BY seq DESC LIMIT 1", (cid, eid)).fetchone()
        if not latest or latest[0] != fingerprint:
            store.event(cid, "experiment.assessed", {"id": eid, "status": result["status"], "fingerprint": fingerprint,
                                                     "evidence_ids": result["evidence_ids"], "fixture_ids": result["fixture_ids"]})
        atomic_json(store.folder(cid) / "experiments" / (eid + ".json"), result)
    return result
