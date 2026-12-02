"""Record a named reviewer's 1× resolution of Whisper differences on a frozen THC master."""
import json
import re

from .autocheck_rules import NARRATION_REVIEW, NARRATION_RULE
from .production import validate_package
from .store import atomic_json, digest


FORMAT = "amos-presenter-listen/1"
PICKUP_FORMAT = "amos-presenter-pickup/1"
DECISIONS = {"MATCHES_SCRIPT", "DIFFERS_FROM_SCRIPT", "UNSURE"}


def latest(store, cid, rid, manifest_sha, audio):
    row = store.db.execute(
        """SELECT seq,payload FROM event WHERE campaign=? AND kind='presenter.listening_reviewed'
        AND json_extract(payload,'$.version')=? AND json_extract(payload,'$.manifest_sha256')=?
        AND json_extract(payload,'$.asr_receipt')=? AND json_extract(payload,'$.asr_evidence_sha256')=?
        ORDER BY seq DESC LIMIT 1""", (cid, rid, manifest_sha, audio["receipt"], audio["evidence_sha256"]),
    ).fetchone()
    return {**json.loads(row["payload"]), "receipt":row["seq"]} if row else None


def packet(store, cid, rid):
    from . import autocheck

    row = store.release(cid, rid)
    spec = json.loads(row["spec"])
    if spec["recipe"] != "thc-existing-master" or not spec.get("weekly_slot"):
        raise ValueError("Select an adopted THC master with an approved script.")
    folder = store.folder(cid, rid)
    manifest = validate_package(folder, row)
    binding, shots = autocheck.presenter_binding(store, cid, spec, manifest)
    audio = autocheck.latest_presenter_audio(store, cid, binding)
    if not audio or audio.get("normalizer") != NARRATION_RULE or audio["verdict"] != "REWORK":
        raise ValueError("Run presenter-audio-check and select its unresolved word differences.")
    evidence = autocheck.read_audio_evidence(store, cid, audio)
    review = evidence and evidence.get("listening_review")
    if (not review or review["format"] != NARRATION_REVIEW or not review["mismatch_groups"]
            or review["duration_seconds"] != manifest["duration"]):
        raise ValueError("Current Whisper evidence is missing or changed.")
    duration = manifest["duration"]
    groups = {}
    for index, group in enumerate(review["mismatch_groups"],1):
        start, stop = group["listen_range_seconds"]
        groups[str(index)] = {**group, "listen_range_seconds":[start, min(stop,duration)]}
    request = dict(format=FORMAT, campaign=cid, version=rid, **binding, manifest_sha256=row["manifest_sha"],
                   asr_receipt=audio["receipt"], asr_evidence_sha256=audio["evidence_sha256"],
                   duration_seconds=duration,
                   script=[{key:shot[key] for key in ("scene","say")} for shot in shots],
                   groups=groups)
    current = latest(store, cid, rid, row["manifest_sha"], audio)
    request["previous_receipt"] = current["receipt"] if current else None
    return request, current


def prepare(store, cid, rid):
    with store.tx():
        request, current = packet(store, cid, rid)
        request_sha = digest(request)
        folder = store.folder(cid, rid)
        path = folder/"listen"/(request_sha + ".json")
        form = dict(request_sha256=request_sha, reviewer="", playback_rate=1, heard_intervals=[],
                    decisions={group:{"result":"UNSURE","note":""} for group in request["groups"]})
        response = dict(request=request, request_sha256=request_sha, master=str(folder/"video.mp4"),
                        captions=str(folder/"captions.srt"), form=form, current=current,
                        instructions="Nghe đúng MP4 ở 1×, đối chiếu kịch bản và ghi đoạn đã nghe cùng kết luận từng mốc.")
        atomic_json(path, response)
    return {**response, "request_path":str(path)}


def pickup_groups(shots, groups, decisions):
    confirmed = []
    for group, evidence in groups.items():
        decision = decisions[group]
        if decision["result"] != "DIFFERS_FROM_SCRIPT":
            continue
        confirmed.append({
            "group": group, "master_range_seconds": decision["range_seconds"],
            "approved_lines": [shot for shot in shots if shot["scene"] in evidence["expected_rows"]],
            "whisper_expected": evidence["expected"], "whisper_observed": evidence["observed"],
            "note": decision["note"],
        })
    return confirmed


def pickup_request(store, cid, rid):
    request, current = packet(store, cid, rid)
    if not current or current["verdict"] != "REWORK":
        raise ValueError("A current listening review must confirm speech that differs from the approved script.")
    source = json.loads(store.release(cid, rid)["spec"])
    return {
        "format": PICKUP_FORMAT, "scope": "REPLACE_RECORDING", "campaign": cid, "version": rid,
        "slot": source["weekly_slot"], "script_sha256": request["script_sha256"],
        "replaces_sha256": source["source"]["recording_sha256"],
        "master": {"export": source["source"]["export"], "revision": source["source"]["revision"],
                   "sha256": request["sha256"], "manifest_sha256": request["manifest_sha256"]},
        "asr_evidence_sha256": request["asr_evidence_sha256"], "listening_receipt": current["receipt"],
        "confirmed": pickup_groups(request["script"], request["groups"], current["decisions"]),
    }


def prepare_pickup(store, cid, rid):
    request = pickup_request(store, cid, rid)
    key = digest(request)
    path = store.root / "review" / f"voice-{key}.json"
    atomic_json(path, request)
    return {"request": request, "request_sha256": key, "request_path": str(path)}


def require_current_pickup(store, cid, pickup):
    if pickup != pickup_request(store, cid, pickup["version"]):
        raise ValueError("The voice pickup changed. Prepare it from the latest listening review.")


def record(store, cid, rid, submission):
    from .autotest import full_duration, nonempty

    fields = {"request_sha256","reviewer","playback_rate","heard_intervals","decisions"}
    if (not isinstance(submission, dict) or set(submission) != fields
            or not isinstance(submission["request_sha256"], str)
            or not re.fullmatch(r"[0-9a-f]{64}", submission["request_sha256"])
            or not nonempty(submission["reviewer"],120) or type(submission["playback_rate"]) not in (int,float)
            or submission["playback_rate"] != 1):
        raise ValueError("Supply the request hash, named reviewer and playback at 1×.")
    with store.tx():
        request, current = packet(store, cid, rid)
        submission_sha = digest(submission)
        if current and current["submission_sha256"] == submission_sha:
            return current
        if submission["request_sha256"] != digest(request):
            raise ValueError("The listening request has changed. Prepare a new request for this version.")
        duration = request["duration_seconds"]
        intervals = submission["heard_intervals"]
        decisions = submission["decisions"]
        if (not isinstance(intervals,list) or not intervals or len(intervals)>100
                or any(not isinstance(span,list) or len(span)!=2
                       or any(type(t) not in (int,float) for t in span)
                       or not 0 <= span[0] < span[1] <= duration for span in intervals)
                or not isinstance(decisions,dict) or set(decisions) != set(request["groups"])):
            raise ValueError("Record the intervals heard and one decision for each flagged group.")
        ordered = sorted(intervals)
        covered = []
        for start, stop in ordered:
            if covered and start <= covered[-1][1]:
                covered[-1][1] = max(covered[-1][1],stop)
            else:
                covered.append([start,stop])
        outcomes = {}
        for group, item in decisions.items():
            span = request["groups"][group]["listen_range_seconds"]
            if (not isinstance(item,dict) or set(item)!={"result","note"} or not isinstance(item["result"],str)
                    or item["result"] not in DECISIONS or not nonempty(item["note"],1000)
                    or item["result"] != "UNSURE" and not any(a<=span[0] and b>=span[1] for a,b in covered)):
                raise ValueError("Decisions require a note and a heard interval covering each resolved warning.")
            outcomes[group] = {**item, "range_seconds":span}
        verdict = "INCONCLUSIVE"
        if any(item["result"] == "DIFFERS_FROM_SCRIPT" for item in outcomes.values()):
            verdict = "REWORK"
        elif (all(item["result"] == "MATCHES_SCRIPT" for item in outcomes.values())
              and full_duration(ordered,duration)):
            verdict = "MATCH"
        saved = {key:request[key] for key in ("format","version","sha256","manifest_sha256","script_sha256",
                                             "captions_sha256","asr_receipt","asr_evidence_sha256")}
        store.event(cid,"presenter.listening_reviewed",{**saved, **submission, "decisions":outcomes,
                    "submission_sha256":submission_sha, "verdict":verdict})
        audio = {"receipt":request["asr_receipt"], "evidence_sha256":request["asr_evidence_sha256"]}
        return latest(store,cid,rid,request["manifest_sha256"],audio)
