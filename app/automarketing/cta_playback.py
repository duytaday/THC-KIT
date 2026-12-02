"""Bind a review of the actual public ending to one THC experiment arm."""
import json

from .autocheck_rules import spoken_key
from .autotest import nonempty
from .native import CTA_RECIPE
from .production import validate_package
from .publication_audit import publication_link
from .reconciliation import campaign_rows
from .store import digest


def binding_for(row, protocol, arm, release, post):
    dispatch = post.get("dispatch") or {}
    url = publication_link(post.get("platform"), post.get("permalink"))
    expected = protocol["media"][arm]
    if (post.get("scope") != "campaign" or post.get("status") != "VERIFIED_PUBLIC" or not url or not post.get("binding")
            or not post.get("provider_id") or not dispatch.get("payload_hash") or not dispatch.get("operation_id")
            or post["release"] != release["id"] or post["destination"] != protocol["destination"]
            or release["sha"] != expected["mp4_sha256"]):
        return None
    return {"format": "amos-cta-playback/1", "experiment": row["id"], "arm": arm, "release": release["id"],
            "asset_sha256": release["sha"], "manifest_sha256": release["manifest_sha"],
            "destination": protocol["destination"], "provider_id": post["provider_id"], "permalink": url,
            "provider_binding": post["binding"], "operation_id": dispatch["operation_id"],
            "payload_hash": dispatch["payload_hash"], "cta_line": expected["cta_line"],
            "range_seconds": [round(protocol["cta_start_frame"] / 30, 3), round(expected["frames"] / 30, 3)]}


def latest(store, cid, binding):
    record = store.db.execute(
        "SELECT seq,payload FROM event WHERE campaign=? AND kind='experiment.playback_reviewed' "
        "AND json_extract(payload,'$.binding_sha256')=? ORDER BY seq DESC LIMIT 1", (cid, digest(binding)),
    ).fetchone()
    return {**json.loads(record["payload"]), "receipt": record["seq"]} if record else None


def _request(store, cid, eid, arm):
    from .experiments import get_experiment, _exposures

    row = get_experiment(store, cid, eid)
    protocol = json.loads(row["protocol"])
    if protocol["design"] != CTA_RECIPE or protocol["scope"] != "campaign" or arm not in ("A", "B"):
        raise ValueError("Select arm A or B of a campaign THC CTA experiment.")
    release = store.release(cid, row["control" if arm == "A" else "variant"])
    native = campaign_rows(store, cid)
    exposures = _exposures(store, row, protocol, release["id"], native)
    if len(exposures) != 1:
        raise ValueError("Verify the unique public post sent for this arm after registering the experiment.")
    provider_id, _ = exposures[0]
    posts = [item for item in native if item["release"] == release["id"]
             and item["destination"] == protocol["destination"] and item.get("provider_id") == provider_id]
    binding = binding_for(row, protocol, arm, release, posts[0]) if len(posts) == 1 else None
    if binding is None:
        raise ValueError("A publication receipt must bind the public video to the exact CTA dispatch.")
    folder = store.folder(cid, release["id"])
    validate_package(folder, release)
    current = latest(store, cid, binding)
    request = {**binding, "previous_receipt": current["receipt"] if current else None}
    return request, current, folder


def prepare(store, cid, eid, arm):
    request, current, folder = _request(store, cid, eid, arm)
    form = {"request_sha256": digest(request), "reviewer": "", "playback_rate": 1, "watched_seconds": [],
            "observed_url": request["permalink"], "observed_line": None, "picture": "UNSURE", "note": ""}
    return {"request": request, "master": str(folder / "video.mp4"), "current": current, "form": form,
            "instructions": "Mở đúng bài, xem và nghe hết đoạn CTA ở 1×. Ghi lại câu nghe được và so hình với MP4."}


def record(store, cid, eid, arm, form):
    fields = {"request_sha256", "reviewer", "playback_rate", "watched_seconds", "observed_url",
              "observed_line", "picture", "note"}
    if (not isinstance(form, dict) or set(form) != fields or not nonempty(form["reviewer"], 120)
            or not nonempty(form["note"], 1000) or type(form["playback_rate"]) not in (int, float)
            or form["playback_rate"] != 1 or form["picture"] not in ("MATCH", "DIFFERS", "UNSURE")
            or form["observed_line"] is not None and not nonempty(form["observed_line"], 380)):
        raise ValueError("Submit a named 1× playback review with its observation and note.")
    with store.tx():
        request, current, _ = _request(store, cid, eid, arm)
        submission = digest(form)
        if current and current["submission_sha256"] == submission:
            return current
        if form["request_sha256"] != digest(request):
            raise ValueError("The playback request changed. Prepare a fresh review for the current post.")
        platform = request["destination"].partition(":")[0]
        if publication_link(platform, form["observed_url"]) != request["permalink"]:
            raise ValueError("The viewed URL differs from the verified public video.")
        span = form["watched_seconds"]
        start, end = request["range_seconds"]
        if (not isinstance(span, list) or len(span) != 2 or any(type(value) not in (int, float) for value in span)
                or not 0 <= span[0] <= start + .05 or not span[0] < span[1] <= end + 1 or span[1] < end - .5):
            raise ValueError("The watched interval must cover the complete closing CTA.")
        heard = spoken_key(form["observed_line"]) if form["observed_line"] else None
        expected = spoken_key(request["cta_line"])
        picture = form["picture"]
        verdict = "MISMATCH" if picture == "DIFFERS" or heard and heard != expected else "AWAITING"
        if picture == "MATCH" and heard == expected:
            verdict = "MATCH"
        binding = {k: v for k, v in request.items() if k != "previous_receipt"}
        store.event(cid, "experiment.playback_reviewed",
                    {**form, "binding_sha256": digest(binding), "binding": binding, "verdict": verdict,
                     "submission_sha256": submission, "previous_receipt": request["previous_receipt"]})
        return latest(store, cid, binding)
