"""Prove which grant and package were checked when AutoPost claimed a target."""
import json

from .distribution import instant
from .store import digest


def latest_dispatch(target):
    history = target.get("history") or []
    submissions = [event for event in history if isinstance(event, dict) and event.get("status") == "submitting"]
    if not submissions or not any("amosDispatch" in event for event in submissions):
        return None
    return submissions[-1]


def verify_dispatch(store, cid, release, dest, key, calendar, post, target, submission):
    """Validate historical evidence with the ledger watermark from the claim."""
    trace = submission.get("amosDispatch")
    fields = {"schema_version", "operation_id", "target_key", "version", "destination", "technical_fingerprint",
              "payload_hash", "editorial_event", "grant_id", "grant_event", "checked_at", "ledger_seq"}
    if not isinstance(trace, dict) or set(trace) != fields:
        raise ValueError("Missing or invalid submission evidence.")
    rid = release["id"]
    operation = "op-" + digest([cid, rid, dest, key])[:24]
    if (trace["schema_version"] != "amos-dispatch/1" or trace["operation_id"] != operation
            or trace["version"] != rid or trace["destination"] != dest or trace["target_key"] != key):
        raise ValueError("Submission evidence belongs to a different target.")
    if not all(type(trace[k]) is int and trace[k] > 0 for k in ("ledger_seq", "grant_event", "editorial_event")):
        raise ValueError("Invalid references in submission evidence.")
    stop = trace["ledger_seq"]
    if not trace["editorial_event"] < trace["grant_event"] <= stop:
        raise ValueError("Review and grant are out of order.")
    if not store.db.execute("SELECT 1 FROM event WHERE campaign=? AND seq=?", (cid, stop)).fetchone():
        raise ValueError("Unknown ledger watermark.")
    claimed_at = instant(trace["checked_at"])
    if claimed_at > instant(submission.get("recordedAt")):
        raise ValueError("Submission evidence is later than the calendar claim.")
    grant_row = store.db.execute("SELECT payload,at FROM event WHERE campaign=? AND kind='publish.granted' AND seq=?",
                                 (cid, trace["grant_event"])).fetchone()
    if not grant_row:
        raise ValueError("Unknown publishing grant.")
    grant = json.loads(grant_row["payload"])
    granted = grant.get("releases", {}).get(rid, {})
    auth = granted.get("packages", {}).get(dest, {})
    revoked = store.db.execute(
        "SELECT 1 FROM event WHERE campaign=? AND kind='publish.revoked' AND seq<=? AND json_extract(payload,'$.id')=?",
        (cid, stop, trace["grant_id"])).fetchone()
    opening, closing = instant(grant.get("from")), instant(grant.get("until"))
    if (grant["id"] != trace["grant_id"] or grant.get("action") != "organic_publish" or grant.get("spend_vnd") != 0
            or grant.get("calendar") != str(calendar) or granted.get("fingerprint") != trace["technical_fingerprint"]
            or dest not in granted.get("destinations", [])
            or auth != {k: trace[k] for k in ("payload_hash", "editorial_event")}
            or revoked or not opening <= claimed_at < closing or instant(grant_row["at"]) > claimed_at):
        raise ValueError("The recorded claim does not match an authorized package at submission.")
    entries = {}
    for kind in ("publication.frozen", "autotest.reviewed"):
        query = ("SELECT seq,payload FROM event WHERE campaign=? AND kind=? AND seq<=? "
                 "AND json_extract(payload,'$.payload_hash')=?")
        params = [cid, kind, stop, trace["payload_hash"]]
        if kind == "publication.frozen":
            query += " AND json_extract(payload,'$.technical_fingerprint')=?"
            params.append(trace["technical_fingerprint"])
        row = store.db.execute(query + " ORDER BY seq DESC LIMIT 1", params).fetchone()
        if not row:
            raise ValueError("The submission is missing one of its review records.")
        entries[kind] = (row["seq"], json.loads(row["payload"]))
    event, review = entries["autotest.reviewed"]
    frozen = entries["publication.frozen"][1]
    payload = json.loads(frozen["snapshot_json"])
    scheduled = instant(payload["publish_at"])
    fingerprint = review.get("technical_fingerprint")
    if (review.get("verdict") != "PASS" or review.get("reviewer_type") != "agent" or event != trace["editorial_event"]
            or fingerprint is not None and (fingerprint != trace["technical_fingerprint"] or event <= entries["publication.frozen"][0])
            or digest(payload) != trace["payload_hash"] or payload.get("schema_version") != "amos-publication/1"
            or payload.get("campaign") != cid or payload.get("release") != rid or payload.get("destination") != dest
            or payload.get("asset_sha256") != release["sha"] or payload.get("manifest_sha256") != release["manifest_sha"]
            or payload.get("visibility") != "public"
            or not claimed_at < scheduled < closing or opening > scheduled):
        raise ValueError("The claim does not bind the frozen asset, time and review.")
    metadata = payload["metadata"]
    if (post.get("label") != metadata["label"] or target.get("caption") != metadata["caption"]
            or target.get("title") != metadata["title"] or target.get("visibility", "public") != payload["visibility"]
            or instant(target.get("publishAt")) != scheduled):
        raise ValueError("The current calendar entry differs from the dispatched payload.")
    return trace, payload
