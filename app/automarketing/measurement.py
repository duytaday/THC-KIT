"""Evidence-based reporting with explicit missing denominators and fixture separation."""
import json
from datetime import date, timedelta, timezone
from zoneinfo import ZoneInfo
from .distribution import instant
from .experiments import assess
from .reconciliation import campaign_rows
from .store import digest, identifier, json_text, utc

METRICS = {"views","engaged","clicks","verified_community_joins","qualified_participants",
           "members_total","spend_vnd","enrolments","revenue_vnd"}


def attach_snapshot(reading, snapshot):
    """Keep the aggregate row used in a comparison, including its source and time window."""
    if not isinstance(snapshot, dict) or not isinstance(snapshot.get("metrics"), dict):
        raise ValueError("Supply a normalized aggregate snapshot with a metrics object.")
    fields = ("provider_id", "destination", "cohort", "attribution", "source")
    if any(snapshot.get(k) != reading.get(k) for k in fields):
        raise ValueError("The aggregate snapshot must name the same post, account, cohort and source.")
    if any(instant(snapshot.get(k)) != instant(reading[k]) for k in ("window_start", "as_of")):
        raise ValueError("The aggregate snapshot does not cover this reading's window.")
    value = snapshot["metrics"].get(reading["metric"])
    if type(value) is not int or value != reading["value"]:
        raise ValueError("The aggregate snapshot does not support this metric value.")
    # Retain this aggregate only. A source file may contain other rows that the campaign does not need.
    return {"sha256": digest(snapshot), "source": snapshot["source"], "metric": reading["metric"], "value": value}


def record(store,cid,reading,*,snapshot=None):
    store.campaign(cid)
    identifier(reading["id"])
    metric = reading["metric"]
    if metric not in METRICS or reading["kind"] not in {"observed","fixture","unavailable"}:
        raise ValueError("Invalid metric or provenance.")
    value = reading.get("value")
    if reading["kind"] == "unavailable":
        if value is not None:
            raise ValueError("An unavailable metric must be null.")
    elif type(value) is not int or value < 0:
        raise ValueError("Count or VND must be a nonnegative integer.")
    if not isinstance(reading.get("source"),str) or not reading["source"].strip():
        raise ValueError("Provide the source or the reason for missing data.")
    end = instant(reading["as_of"])
    if "window_start" in reading or "cohort" in reading:
        identifier(reading.get("cohort"))
        if instant(reading.get("window_start")) >= end:
            raise ValueError("The measurement window must start before it ends.")
        if reading["kind"] == "observed" and end > instant(utc()):
            raise ValueError("An observed measurement window must already have ended.")
    if "source_snapshot" in reading:
        raise ValueError("The snapshot binding is generated when the aggregate export is imported.")
    if reading.get("cohort") and reading["kind"] == "observed" and reading.get("provider_id"):
        reading = {**reading, "source_snapshot": attach_snapshot(reading, snapshot)}
    elif snapshot is not None:
        raise ValueError("An aggregate snapshot belongs to a scoped observation of a verified post.")
    attribution = reading.get("attribution")
    if attribution not in {"owned_verified","platform_reported","unattributed"}:
        raise ValueError("Use an explicit attribution scope.")
    if metric == "verified_community_joins" and reading["kind"] == "observed" and attribution != "owned_verified":
        raise ValueError("Verified joins require owned evidence.")
    if metric == "qualified_participants" and value is not None and not store.campaign(cid)["targets"].get("qualification_rule"):
        raise ValueError("Define a qualification rule first.")
    dest = reading["destination"]
    if reading.get("provider_id"):
        if reading.get("batch") or reading["kind"] == "fixture" or not reading.get("release"):
            raise ValueError("Link a platform reading to one real release and provider ID.")
        matched = [r for r in campaign_rows(store, cid) if r.get("provider_id") == reading["provider_id"]
                   and r["destination"] == dest and r["release"] == reading["release"] and r["status"] == "VERIFIED_PUBLIC"]
        if len(matched) != 1:
            raise ValueError("No verified public post matches this release, destination and provider ID.")
        proof = store.db.execute("SELECT payload FROM provider_receipt WHERE campaign=? AND release=? AND dest=?",
                                 (cid, reading["release"], dest)).fetchone()
        if instant(reading["as_of"]) < instant(json.loads(proof[0])["created_time"]):
            raise ValueError("This measurement predates the platform post.")
    elif reading.get("batch"):
        row = store.db.execute("SELECT b.release,d.status FROM batch b JOIN destination d ON b.campaign=d.campaign AND b.id=d.batch WHERE b.campaign=? AND b.id=? AND d.dest=?",
                               (cid,reading["batch"],dest)).fetchone()
        if not row or reading.get("release") != row[0]:
            raise ValueError("The measurement does not identify a matching batch, release and destination.")
        if reading["kind"] == "observed":
            raise ValueError("This batch is simulated. Import actual growth as a separately sourced community observation.")
    elif metric not in {"members_total","verified_community_joins","qualified_participants"} or dest not in store.campaign(cid)["targets"]["community"]:
        raise ValueError("A publication measurement needs its batch, destination and version.")
    with store.tx():
        existing = store.db.execute("SELECT payload FROM measurement WHERE campaign=? AND id=?",(cid,reading["id"])).fetchone()
        if existing:
            if existing[0] != json_text(reading):
                raise ValueError("Measurement ID already has a different reading.")
            return reading["id"]
        if "supersedes" in reading:
            previous = identifier(reading["supersedes"])
            prior = store.db.execute("SELECT payload FROM measurement WHERE campaign=? AND id=?", (cid, previous)).fetchone()
            if not prior or not reading.get("cohort") or not (reading.get("provider_id") or reading.get("batch")):
                raise ValueError("A correction must identify an existing scoped publication reading.")
            prior = json.loads(prior[0])
            identity = ("metric", "kind", "destination", "attribution", "release", "provider_id", "batch", "cohort")
            if (any(prior.get(k) != reading.get(k) for k in identity)
                    or any(instant(prior.get(k)) != instant(reading[k]) for k in ("window_start", "as_of"))):
                raise ValueError("The corrected reading belongs to a different observation.")
            exists = store.db.execute("SELECT 1 FROM measurement WHERE campaign=? AND json_extract(payload,'$.supersedes')=?",
                                      (cid, previous)).fetchone()
            if exists:
                raise ValueError("That reading already has a correction. Identify its current replacement.")
            store.event(cid, "measurement.corrected", {"previous": previous, "replacement": reading["id"]})
        store.db.execute("INSERT INTO measurement VALUES(?,?,?)",(cid,reading["id"],json_text(reading)))
        store.event(cid,"measurement.recorded",{"id":reading["id"],"kind":reading["kind"],"metric":metric})
    return reading["id"]


def confirm_membership_target(store, cid, definition, note):
    targets = store.campaign(cid)["targets"]["community"]
    if definition not in {"total", "net_new"} or not note.strip():
        raise ValueError("Confirm the membership definition and record its source.")
    decision = {"definition":definition, "targets":{channel:goal["target"] for channel,goal in targets.items()}, "source":note}
    with store.tx():
        prior = store.db.execute("SELECT payload FROM event WHERE campaign=? AND kind='community.targets_confirmed' ORDER BY seq DESC LIMIT 1",(cid,)).fetchone()
        if not prior or json.loads(prior[0]) != decision:
            store.event(cid,"community.targets_confirmed",decision)
    return decision


def report(store,cid):
    brief = store.campaign(cid)
    db = store.db
    releases = [dict(x) for x in db.execute("SELECT id,creative,state,sha,manifest_sha,updated,"
                 "coalesce(json_extract(spec,'$.format'),'video') AS format FROM release WHERE campaign=? ORDER BY rowid",(cid,))]
    placements = [dict(x) for x in db.execute("SELECT b.release,d.* FROM destination d JOIN batch b ON b.id=d.batch AND b.campaign=d.campaign WHERE d.campaign=? ORDER BY d.batch,d.dest",(cid,))]
    readings = [json.loads(r[0]) for r in db.execute("SELECT payload FROM measurement WHERE campaign=?",(cid,))]
    observations = [r for r in readings if r["kind"]=="observed"]
    membership = {}
    measurement_targets = brief["targets"]
    confirmed = db.execute("SELECT payload FROM event WHERE campaign=? AND kind='community.targets_confirmed' ORDER BY seq DESC LIMIT 1",(cid,)).fetchone()
    if confirmed:
        measurement_targets["target_definition"] = json.loads(confirmed[0])["definition"]
    zone = measurement_targets.get("zone", "UTC")
    # The pilot runs in Vietnam. Windows installations do not always ship an IANA database.
    local_time = timezone(timedelta(hours=7)) if zone in {"Asia/Ho_Chi_Minh", "Asia/Saigon"} else timezone.utc if zone == "UTC" else ZoneInfo(zone)
    start = date.fromisoformat(measurement_targets["start"])
    end = date.fromisoformat(measurement_targets["end_exclusive"])
    totals = [r for r in observations if r["metric"] == "members_total" and
              start <= instant(r["as_of"]).astimezone(local_time).date() < end]
    for channel, goal in measurement_targets["community"].items():
        values = sorted((r for r in totals if r["destination"]==channel),
                        key=lambda r:instant(r["as_of"]))
        current = values[-1]["value"] if values else None
        baseline = goal.get("baseline")
        net = current-baseline if current is not None and baseline is not None else None
        definition = measurement_targets.get("target_definition")
        numerator = {"total":current,"net_new":net}.get(definition)
        membership[channel] = {"baseline":baseline,"latest":current,"net_change":net,"target":goal["target"],
                               "target_definition":definition,"target_progress":numerator/goal["target"] if numerator is not None and goal["target"] > 0 else None}
    native = campaign_rows(store, cid)
    production_rows = [r for r in native if r["scope"] == "campaign"]
    public = len({r["provider_id"] for r in production_rows if r["status"] == "VERIFIED_PUBLIC"})
    creative_by_release = {r["id"]: r["creative"] for r in releases}
    counted_states = {"QUEUED", "SUBMITTING", "SCHEDULED", "REPORTED_PUBLISHED", "VERIFIED_PUBLIC",
                      "UNDER_REVIEW", "AWAITING_REVIEW"}
    targets_by_state = {}
    for item in production_rows:
        target = (creative_by_release[item["release"]], item["destination"])
        targets_by_state.setdefault(item["status"], set()).add(target)
    native_targets = set().union(*(targets_by_state.get(state, set()) for state in counted_states))
    simulated_batches = db.execute("SELECT count(*) FROM batch WHERE campaign=?", (cid,)).fetchone()[0]
    is_production = brief.get("kind") == "CAMPAIGN_BRIEF"
    counts = {"original_videos":len({r["creative"] for r in releases if r["sha"] and r["format"]=="video"}),
              "original_posts":len({r["creative"] for r in releases if r["sha"] and r["format"]!="video"}),
              "versions":sum(bool(r["sha"]) for r in releases),
              "posting_batches":len({creative for creative, _ in native_targets}) if is_production else simulated_batches,
              "destination_rows":len(native_targets) if is_production else len(placements),
              "simulated_batches":simulated_batches,"simulated_destination_rows":len(placements),
              "public_confirmations":public,
              "native_scheduled":len(targets_by_state.get("SCHEDULED", set())),
              "native_reported_public":len(targets_by_state.get("REPORTED_PUBLISHED", set())),
              "simulated_confirmations":sum(d["status"]=="PUBLISHED_TEST" for d in placements)}
    decisions = [dict(r) for r in db.execute("SELECT release,decision,operator,note,at FROM review WHERE campaign=? ORDER BY id",(cid,))]
    events = [dict(r) for r in db.execute("SELECT seq,at,kind,payload FROM event WHERE campaign=? ORDER BY seq",(cid,))]
    costs = [dict(r) for r in db.execute("SELECT operation,estimate_vnd,reserved_vnd,actual_vnd,seconds,at FROM cost WHERE campaign=? ORDER BY seq",(cid,))]
    trials = [assess(store, row, readings, native) for row in db.execute(
        "SELECT * FROM marketing_experiment WHERE campaign=? ORDER BY rowid", (cid,))]
    next_test = trials[-1] if trials else {
        "status": "AWAITING_EXPERIMENT", "winner": None, "evidence_ids": [], "fixture_ids": [],
        "hypothesis": None, "primary_metric": brief["primary_metric"],
        "decision": "Chọn một giả thuyết, một yếu tố cần đổi, tài khoản và kỳ đo trước khi so sánh hai bản."}
    return {"campaign":cid,"objective":brief["objective"],"kind":brief.get("kind","BRIEF"),"counts":counts,"releases":releases,
            "destinations":placements,"reviews":decisions,"measurements":readings,"membership":membership,
            "targets":measurement_targets,"next_experiment":next_test,"experiments":trials,"costs":costs,"events":events,
            "native_destinations":native,"approved_cash_spend_vnd":0,"real_publications_verified_by_this_service":public}
