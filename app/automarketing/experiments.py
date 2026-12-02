"""Prospective one-scene marketing comparisons, tied to two releases and one account."""
from datetime import timedelta
import hashlib
import json
from pathlib import Path

from . import planning
from .distribution import instant
from .production import validate_package
from .reconciliation import campaign_rows
from .store import atomic_json, digest, identifier, json_text, load_json, utc


METRIC_SOURCE = {
    "verified_community_joins": "owned_verified",
    "qualified_participants": "owned_verified",
    "enrolments": "owned_verified",
    "clicks": "platform_reported",
    "engaged": "platform_reported",
}
ACTIONS = {
    "AWAITING_RENDER": "Dựng bản còn thiếu và kiểm đúng phiên bản trước khi bàn giao.",
    "AWAITING_REVIEW": "Xem, nghe và ghi quyết định cho đúng SHA của từng bản CTA.",
    "AMBIGUOUS_PUBLICATION": "Đối chiếu các lần đăng của phiên bản này. Cần xác định duy nhất một lần đăng để tính tỷ lệ.",
    "AWAITING_PUBLICATION": "Chờ bằng chứng đăng đúng tài khoản cho cả hai bản sau khi đăng ký thử nghiệm.",
    "PUBLIC_MEDIA_MISMATCH": "Đối chiếu lại bản đã đăng. Hình hoặc lời đoạn kết khác với đúng phiên bản CTA.",
    "AWAITING_PLAYBACK_REVIEW": "Mở đúng bài và đối chiếu hình, tiếng CTA trước khi nhập số đo.",
    "COLLECTING": "Chờ đủ kỳ đo tính từ thời điểm từng bài lên sóng.",
    "CONFLICTING_MEASUREMENTS": "Đối chiếu lại số đo mâu thuẫn của cùng bài, nhóm khán giả và kỳ đo.",
    "TRACKING_REQUIRED": "Bổ sung chỉ số còn thiếu cho đúng bài, nhóm khán giả và kỳ đo.",
    "INSUFFICIENT_VIEWS": "Lặp lại thử nghiệm với mức tiếp cận đủ lớn theo ngưỡng đã đăng ký.",
    "REPLICATE": "Lặp lại phép so sánh trên một nhóm mới trước khi thay đổi chiến lược.",
    "NO_SEPARATION": "Hai tỷ lệ bằng nhau. Lập giả thuyết mới và chỉ thay đổi một yếu tố.",
}


def draft_observed_cta(evidence_path, counters_path, key, design, *, archived_mp4=None):
    """Draft a prospective THC test using a native publication as dated reference evidence."""
    from engine import media
    from .measurement import native_post_metrics
    from .publication_audit import local_artifact, thc_media_links

    evidence_path, counters_path = (Path(path).resolve(strict=True) for path in (evidence_path, counters_path))
    observed_sha, counters_sha = media.sha(evidence_path), media.sha(counters_path)
    evidence, counters = load_json(evidence_path), load_json(counters_path)
    if (counters.get("format") != "amos-native-post-metrics/1" or counters.get("scope") != "native_post_counters"
            or counters.get("publication_evidence", {}).get("sha256") != observed_sha):
        raise ValueError("Use a counter report bound to this exact native publication evidence.")
    samples = [
        {"key": row["key"], "as_of": row["as_of"],
         "metrics": {name: {field: value[field] for field in ("value", "source_url", "label")}
                     for name, value in row["metrics"].items()}}
        for row in counters["rows"]
    ]
    validated = native_post_metrics(evidence, samples)["rows"]
    if counters["rows"] != validated:
        raise ValueError("The counters no longer match their recorded post, asset or observation schema.")
    result = next((row for row in validated if row["key"] == key), None)
    if not result or all(metric["status"] == "UNAVAILABLE" for metric in result["metrics"].values()):
        raise ValueError("Select a post with at least one dated, observed counter.")
    row = next(item for item in evidence["rows"] if item["key"] == key)
    if row["format"] != "video" or row["status"] != "REPORTED_PUBLISHED":
        raise ValueError("Select a video with a native publication record for a THC editing proposal.")
    if (not isinstance(design, dict) or set(design) !=
            {"hypothesis", "control_cta", "challenger_cta", "window_hours", "min_views"}):
        raise ValueError("Supply the hypothesis, two CTA choices, window_hours and min_views.")
    choices = {arm: planning.required_text(design, field, 190)
               for arm, field in (("A", "control_cta"), ("B", "challenger_cta"))}
    if choices["A"].casefold() == choices["B"].casefold():
        raise ValueError("Use two different CTA choices.")
    window, minimum = design["window_hours"], design["min_views"]
    if type(window) is not int or not 1 <= window <= 720 or (
            minimum is not None and (type(minimum) is not int or minimum < 1)):
        raise ValueError("Provide a 1–720 hour window and a positive minimum view count or null.")
    hypothesis = planning.required_text(design, "hypothesis", 500)
    verified_files = {}
    expected_sha = result["local_asset_sha256"]
    calendar_media = local_artifact(row["local_payload"].get("path"), expected_sha, {".mp4"}, verified_files)
    final = calendar_media
    if archived_mp4 is not None:
        archive = local_artifact(str(Path(archived_mp4).absolute()), expected_sha, {".mp4"}, verified_files)
        if archive["status"] != "MATCH":
            raise ValueError("The archived MP4 must match the posted SHA-256 (" + archive["status"] + ").")
        final = {**archive, "source": "archive_copy", "calendar_location": calendar_media}
    elif final["status"] != "MATCH":
        raise ValueError("The previously posted MP4 could not be verified locally. Supply an identical copy with --archived-mp4.")
    source = row.get("music_source")
    if source and (source["status"] != "MATCH" or
                   local_artifact(source.get("path"), source.get("sha256"), {".mp4"}, verified_files)["status"] != "MATCH"):
        raise ValueError("The pre-mix recording linked to the native post changed.")
    inventory = evidence.get("thc_registry")
    if not inventory or not inventory.get("workspace"):
        raise ValueError("Collect calendar evidence with the corresponding THC workspace.")
    registry = thc_media_links(inventory["workspace"], [row], verified_files)
    historical = {(item["kind"], item["id"], item["sha256"]) for item in inventory["links"] if item["status"] == "MATCH"}
    links = [item for item in registry["links"] if item["status"] == "MATCH"
             and (item["kind"], item["id"], item["sha256"]) in historical]
    if not links:
        raise ValueError("The bound THC source or export is unavailable in the registry.")
    if media.sha(evidence_path) != observed_sha or media.sha(counters_path) != counters_sha:
        raise ValueError("An observation report changed while preparing the proposal.")

    other_posts = [{"key": other["key"], "destination": other["destination"], "permalink": other["permalink"],
                    "as_of": other["as_of"]}
                   for other in validated if other["key"] != key
                   and other["local_asset_sha256"] == result["local_asset_sha256"]]
    proposal = {
        "scope": "historical_native_observation", "state": "DRAFT", "factor": "cta", "hypothesis": hypothesis,
        "reference": {**result, "visibility": row["browser"]["visibility"], "mp4": final, "thc_links": links},
        "other_posts_of_same_mp4": other_posts,
        "evidence": {"observation_sha256": observed_sha, "counters_sha256": counters_sha},
        "analysis": {"status": "BASELINE_ONLY", "winner": None, "verified_community_joins": None},
        "thc_request": {"variants": choices, "edit_scope": "closing_cta",
                        "keep_fixed": ["approved episode and body edit", "opening", "style pack", "mix"]},
        "measurement": {"destination": result["destination"], "source": METRIC_SOURCE["verified_community_joins"],
                        "primary_metric": "verified_community_joins_per_1000_views",
                        "window_hours": window, "min_views": minimum},
        "pending": ["Approve the destination and prepare the real CTA offer and tracking.",
                    "Approve the actual spoken CTA and render both versions for the selected episode.",
                    "Verify the two authorized publications and collect their own counts over the same window.",
                    *(["Set the minimum view count before running the test."] if minimum is None else [])],
    }
    return {"id": "cta-" + digest(proposal)[:20], **proposal}


def cta_proposal_id(proposal):
    if not isinstance(proposal, dict):
        raise ValueError("Supply the saved calendar-learning proposal.")
    expected = "cta-" + digest({k: v for k, v in proposal.items() if k != "id"})[:20]
    if (proposal.get("id") != expected or proposal.get("scope") != "historical_native_observation"
            or proposal.get("factor") != "cta" or proposal.get("state") != "DRAFT"):
        raise ValueError("Select the exact saved calendar-learning proposal.")
    return expected


def cta_media(entry, root):
    from engine import media

    mp4, srt = ((root / entry[name]).resolve(strict=True) for name in ("mp4", "srt"))
    if (mp4.suffix.lower() != ".mp4" or srt.suffix.lower() != ".srt"
            or media.sha(mp4) != entry["mp4_sha256"] or media.sha(srt) != entry["srt_sha256"]):
        raise ValueError("The MP4 or timed SRT does not match its submitted identity.")
    return mp4, srt


def verify_cta_pair(proposal, submission, root):
    """Qualify a rendered CTA pair for review using its decoded body and exact captions."""
    from creator_editor import caption_cues
    from engine import media
    from subprocess import TimeoutExpired
    from .autocheck_rules import spoken_key

    expected = cta_proposal_id(proposal)
    if (not isinstance(submission, dict) or set(submission) != {"proposal_id", "cta_start_frame", "arms"}
            or submission["proposal_id"] != expected or type(submission["cta_start_frame"]) is not int
            or submission["cta_start_frame"] < 1 or not isinstance(submission["arms"], dict)
            or set(submission["arms"]) != {"A", "B"}):
        raise ValueError("Pin the proposal, the first CTA frame and both rendered arms.")
    start = submission["cta_start_frame"]
    staged = {}
    for arm in ("A", "B"):
        entry = submission["arms"][arm]
        if not isinstance(entry, dict) or set(entry) != {"mp4", "mp4_sha256", "srt", "srt_sha256", "cta_line"}:
            raise ValueError("Each arm requires the MP4, timed SRT, their hashes and the intended CTA line.")
        mp4, srt = cta_media(entry, root)
        meta = media.verify_av(mp4, decode=False)
        if start >= meta["frames"] or abs(meta["video_s"] - meta["frames"] / 30) > .01:
            raise ValueError("Choose a CTA start inside the 30 fps rendered timeline.")
        seconds = start / 30
        script = srt.read_text(encoding="utf-8-sig")
        cues = caption_cues(script)
        if not cues or len(cues) != script.count("-->") or any(
                cue["start"] < seconds - .0005 and cue["end"] > seconds + .0005
                or cue["end"] > meta["video_s"] + .0005 for cue in cues):
            raise ValueError("Use valid SRT cues contained within each side of the CTA start.")
        body = [cue for cue in cues if cue["start"] < seconds - .0005]
        cta = planning.required_text(entry, "cta_line", 190)
        tail = " ".join(cue["text"] for cue in cues if cue["start"] >= seconds - .0005)
        if not spoken_key(cta) or spoken_key(tail) != spoken_key(cta):
            raise ValueError("The timed closing captions must match the intended CTA for arm " + arm + ".")
        staged[arm] = {"mp4": str(mp4), "srt": str(srt), "mp4_sha256": entry["mp4_sha256"],
                       "srt_sha256": entry["srt_sha256"], "frames": meta["frames"], "cta_line": cta,
                       "body_captions_sha256": digest([{k: c[k] for k in ("start", "end", "text")} for c in body])}
    a, b = staged.values()
    if spoken_key(a["cta_line"]) == spoken_key(b["cta_line"]):
        raise ValueError("Choose arms with different timed CTA lines.")
    for arm, entry in staged.items():
        try:
            entry.update(media.section_hashes(entry["mp4"], start, entry["frames"]))
        except TimeoutExpired as exc:
            raise ValueError(f"Media comparison timed out for arm {arm}. Retry the same pair.") from exc
        if media.sha(entry["mp4"]) != entry["mp4_sha256"] or media.sha(entry["srt"]) != entry["srt_sha256"]:
            raise ValueError("An arm changed while comparing its frames and audio.")
    checks = {"same_duration": (a["frames"], a["audio_samples"]) == (b["frames"], b["audio_samples"]),
              "same_body_video": a["body_v"] == b["body_v"],
              "same_body_audio": (a["body_a"], a["audio_layout"]) == (b["body_a"], b["audio_layout"]),
              "same_body_captions": a["body_captions_sha256"] == b["body_captions_sha256"],
              "different_cta_media": (a["tail_v"], a["tail_a"]) != (b["tail_v"], b["tail_a"])}
    report = {"proposal_id": expected, "cta_start_frame": start, "checks": checks, "arms": staged,
              "status": "NEEDS_REVIEW" if all(checks.values()) else "REWORK", "listening_review": "PENDING",
              "scope": "local_technical_cta_comparison"}
    return {"id": "cta-pair-" + digest(report)[:20], **report}


def register(store, cid, control, destination, *, cohort, window_hours, min_views, hypothesis, angle=None, cta=None):
    base = store.release(cid, control)
    spec = json.loads(base["spec"])
    brief = store.editorial_brief(cid, spec.get("weekly_slot"))
    if brief.get("kind") not in {"TEST_BRIEF", "CAMPAIGN_BRIEF"}:
        raise ValueError("Use a test or campaign brief with an explicit publication scope.")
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


def register_thc_cta(store, cid, proposal, pair, pair_root, destination, cohort, min_views):
    """Enroll both sealed MP4s under a single prospective, account-specific protocol."""
    from creator_editor import caption_cues
    from .native import CTA_RECIPE, store_master

    proposal_id = cta_proposal_id(proposal)
    brief = store.campaign(cid)
    if brief.get("kind") not in {"TEST_BRIEF", "CAMPAIGN_BRIEF"} or destination not in brief["destinations"]:
        raise ValueError("Choose one enrolled account in the test or campaign brief.")
    metric = "verified_community_joins"
    design = proposal["measurement"]
    if (brief["primary_metric"] != metric or design["primary_metric"] != "verified_community_joins_per_1000_views"
            or design["source"] != METRIC_SOURCE[metric]):
        raise ValueError("Use a campaign and a CTA design that measure verified community joins.")
    window = design["window_hours"]
    if (type(window) is not int or not 1 <= window <= 720 or type(min_views) is not int or min_views < 1
            or design["min_views"] not in (None, min_views)):
        raise ValueError("Use the proposal's time window and one positive, preselected minimum view count.")
    identifier(cohort)
    reference = proposal["reference"]
    report = verify_cta_pair(proposal, pair, pair_root)
    if report["status"] != "NEEDS_REVIEW":
        raise ValueError("Render a pair that keeps the same body and changes only the closing CTA.")
    provenance = {arm: {k: v for k, v in data.items() if k not in {"mp4", "srt"}}
                  for arm, data in report["arms"].items()}
    protocol = {"design": CTA_RECIPE, "campaign": cid, "proposal_id": proposal_id, "factor": "cta",
                "hypothesis": proposal["hypothesis"], "metric": metric, "cohort": cohort, "destination": destination,
                "window_hours": window, "min_views": min_views, "scope": "fixture" if brief["kind"] == "TEST_BRIEF" else "campaign",
                "historical_reference": {k: reference[k] for k in ("provider_post_id", "destination", "local_asset_sha256")},
                "cta_start_frame": report["cta_start_frame"], "technical_checks": report["checks"], "media": provenance}
    eid = "exp-" + digest(protocol)[:20]
    shared = provenance["A"]
    creative = "thc-body-" + digest([shared[key] for key in ("body_v", "body_a", "body_captions_sha256")])[:20]
    release_ids = {}
    platform = destination.partition(":")[0]
    for arm, entry in report["arms"].items():
        captions = Path(entry["srt"]).read_bytes()
        if hashlib.sha256(captions).hexdigest() != entry["srt_sha256"]:
            raise ValueError("CTA captions changed after comparison.")
        spec = {"creative": creative, "recipe": CTA_RECIPE, "topic": brief["topic"], "angle": brief["angles"][0],
                "brand": brief["brand"], "destinations": [destination], "post_copy": {platform: brief["post_copy"][platform]},
                "source_ids": sorted({key for scene in brief["scenes"] for key in scene["sources"]}),
                "scenes": caption_cues(captions.decode("utf-8-sig")), "experiment_id": eid, "experiment_arm": arm,
                "source": {"proposal_id": proposal_id, "mp4_sha256": entry["mp4_sha256"], "captions": entry["srt_sha256"]},
                "review_note": "Xem và nghe đúng MP4 ở 1×, kiểm lời CTA, phụ đề, bằng chứng và quyền dùng."}
        release_ids[arm] = store_master(store, cid, spec, Path(entry["mp4"]), entry["mp4_sha256"], captions,
                                        "NEEDS_REVIEW", "THC CTA pair", "thc.cta_imported",
                                        {"experiment": eid, "arm": arm, "proposal_id": proposal_id})
    with store.tx():
        written = store.db.execute("INSERT OR IGNORE INTO marketing_experiment VALUES(?,?,?,?,?,?)",
                                   (cid, eid, release_ids["A"], release_ids["B"], json_text(protocol), utc()))
        if written.rowcount:
            store.event(cid, "experiment.registered", {"id": eid, "control": release_ids["A"], "variant": release_ids["B"],
                                                        "factor": "cta", "proposal_id": proposal_id})
    return eid


def cta_review(store, cid, release, spec):
    """Find the most recent review for an enrolled arm with exactly these package bytes."""
    experiment = store.db.execute("SELECT control,variant,protocol FROM marketing_experiment WHERE campaign=? AND id=?",
                                  (cid, spec["experiment_id"])).fetchone()
    field = {"A": "control", "B": "variant"}[spec["experiment_arm"]]
    if not experiment or experiment[field] != release["id"]:
        return None
    protocol = json.loads(experiment["protocol"])
    if (protocol["media"][spec["experiment_arm"]]["mp4_sha256"] != release["sha"]
            or spec["destinations"] != [protocol["destination"]]):
        return None
    review = store.db.execute(
        "SELECT id,decision FROM review WHERE campaign=? AND release=? AND sha=? AND manifest_sha=? ORDER BY id DESC LIMIT 1",
        (cid, release["id"], release["sha"], release["manifest_sha"]),
    ).fetchone()
    allowed = {"APPROVED", "TEST_APPROVED"} if protocol["scope"] == "fixture" else {"APPROVED"}
    return review["id"] if review and review["decision"] in allowed else None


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


def _arm(store, row, protocol, rid, name, readings, native, now):
    metric = protocol["metric"]
    arm = {"release": rid, "evidence_ids": [], "views": None, metric: None, "per_1000_views": None}
    release = store.release(row["campaign"], rid)
    if not release["sha"]:
        return dict(arm, status="AWAITING_RENDER")
    posts = _exposures(store, row, protocol, rid, native)
    if "proposal_id" in protocol:
        approval = cta_review(store, row["campaign"], release, json.loads(release["spec"]))
        arm.update(sha256=release["sha"], manifest_sha=release["manifest_sha"], review_id=approval,
                   mp4=str(store.folder(row["campaign"], rid) / "video.mp4"))
        if not posts and approval is None:
            return dict(arm, status="AWAITING_REVIEW")
    if len(posts) != 1:
        return dict(arm, status="AMBIGUOUS_PUBLICATION" if posts else "AWAITING_PUBLICATION")
    reference, start = posts[0]
    end = start + timedelta(hours=protocol["window_hours"])
    arm.update(publication=reference, window_start=start.isoformat(), window_end=end.isoformat())
    simulated = protocol["scope"] == "fixture"
    if not simulated:
        public = [r for r in native if r["release"] == rid and r["destination"] == protocol["destination"]
                  and r["scope"] == "campaign" and r["status"] == "VERIFIED_PUBLIC" and r.get("provider_id") == reference]
        current = public[0] if len(public) == 1 else {}
        if current.get("provider_counters"):
            arm["latest_platform_counters"] = current["provider_counters"]
        if "proposal_id" in protocol:
            from . import cta_playback
            binding = cta_playback.binding_for(row, protocol, name, release, current)
            review = cta_playback.latest(store, row["campaign"], binding) if binding else None
            if review:
                arm["playback_review"] = {key: review[key] for key in ("receipt", "verdict", "reviewer")}
            if review and review["verdict"] == "MISMATCH":
                return dict(arm, status="PUBLIC_MEDIA_MISMATCH")
            if not review or review["verdict"] != "MATCH":
                return dict(arm, status="AWAITING_PLAYBACK_REVIEW")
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
    arms = {name: _arm(store, row, protocol, row[field], name, readings, native, at)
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
    owner = {"AWAITING_RENDER": "AutoVideo", "AWAITING_REVIEW": "THC AutoEdit",
             "AWAITING_PUBLICATION": "AutoPost", "AMBIGUOUS_PUBLICATION": "AutoPost",
             "PUBLIC_MEDIA_MISMATCH": "AutoPost", "AWAITING_PLAYBACK_REVIEW": "THC AutoEdit",
             "REPLICATE": "AutoContent", "NO_SEPARATION": "AutoContent"}.get(status, "Analyst")
    result = {**protocol, "id": row["id"], "variant": row["variant"], "registered": row["registered"], "owner": owner,
              "status": status, "decision": ACTIONS[status], "winner": None, "primary_metric": protocol["metric"],
              "arms": arms, "observed_delta_per_1000": difference if not simulated else None,
              "fixture_delta_per_1000": difference if simulated else None,
              "evidence_ids": [] if simulated else ids, "fixture_ids": ids if simulated else []}
    return {**result, "follow_up": follow_up(result)}


def follow_up(result):
    """Prepare one reviewable next test, with the resolved observations that motivated it."""
    if result["status"] not in {"REPLICATE", "NO_SEPARATION", "INSUFFICIENT_VIEWS"}:
        return None
    factor = result["factor"]
    hypothesis = result["hypothesis"]
    replicating = result["status"] != "NO_SEPARATION"
    if not replicating:
        if factor == "opening":
            factor = "cta"
            hypothesis = "Lời mời nêu rõ một hành động cụ thể sẽ tăng kết quả trên 1.000 lượt xem."
        else:
            factor = "opening"
            hypothesis = "Mở đầu bằng một tình huống cụ thể sẽ tăng kết quả trên 1.000 lượt xem."
    fixed = ["nội dung thân bài", "lời kêu gọi hành động" if factor == "opening" else "mở đầu",
             "tài khoản đăng", "kỳ đo và cách tính"]
    references = {arm: {key: data[key] for key in ("release","publication","window_start","window_end","evidence_ids")}
                  for arm, data in result["arms"].items()}
    proposal = {"state": "PROPOSED", "kind": "replication" if replicating else "new_factor",
                "scope": result["scope"], "campaign": result["campaign"], "based_on": result["id"],
                "reason": result["status"], "factor": factor, "hypothesis": hypothesis,
                "keep_fixed": fixed, "destination": result["destination"], "metric": result["metric"],
                "window_hours": result["window_hours"], "min_views": result["min_views"],
                "prior_cohort": result["cohort"], "next_cohort": None,
                "prior_arms": references, "evidence_ids": result["evidence_ids"], "fixture_ids": result["fixture_ids"]}
    return {"id":"follow-"+digest(proposal)[:20], **proposal}


def get_experiment(store, cid, eid):
    row = store.db.execute("SELECT * FROM marketing_experiment WHERE campaign=? AND id=?", (cid, identifier(eid))).fetchone()
    if not row:
        raise ValueError("The experiment is unknown in this campaign.")
    return row


def save_result(store, cid, eid):
    with store.tx():
        row = get_experiment(store, cid, eid)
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
