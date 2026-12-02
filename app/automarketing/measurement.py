"""Evidence-based reporting with explicit missing denominators and fixture separation."""
import json
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from .distribution import instant
from .experiments import METRIC_SOURCE, assess, get_experiment
from .reconciliation import campaign_rows
from .store import digest, identifier, json_text, utc

METRICS = {"views","engaged","clicks","verified_community_joins","qualified_participants",
           "members_total","spend_vnd","enrolments","revenue_vnd"}
NATIVE_COUNTERS = ("views", "likes", "comments", "shares", "saves")


def native_post_metrics(evidence, samples):
    """Bind observed per-post counters without including them in a campaign experiment."""
    from .publication_audit import publication_link

    if not isinstance(evidence,dict) or evidence.get("scope") != "native_publication_observations":
        raise ValueError("Use a calendar-evidence report with observations of the exact native posts.")
    if (not isinstance(samples,list) or not samples or
            any(not isinstance(s,dict) or set(s) != {"key","as_of","metrics"} or not isinstance(s["key"],str)
                for s in samples)):
        raise ValueError("Supply one or more observations with key, as_of and metrics.")
    if len({s["key"] for s in samples}) != len(samples):
        raise ValueError("Supply one snapshot per selected post in this run.")
    rows = {row["key"]:row for row in evidence["rows"]}
    results = []
    now = datetime.now(timezone.utc)
    for sample in samples:
        row = rows.get(sample["key"])
        browser = (row or {}).get("browser") or {}
        permalink = browser.get("permalink")
        if (not row or browser.get("caption_status") != "MATCH" or not permalink
                or row["local_payload"]["status"] != "MATCH"):
            raise ValueError("Collect matching page and local media evidence before recording post counters.")
        as_of = instant(sample["as_of"])
        if not instant(browser["observed_at"]) <= as_of <= now:
            raise ValueError("Counter time must follow the recorded page check and cannot be in the future.")
        metrics = sample["metrics"]
        if not isinstance(metrics,dict) or not set(metrics) <= set(NATIVE_COUNTERS):
            raise ValueError("Record views, likes, comments, shares or saves from the named post.")
        counters = {}
        for name in NATIVE_COUNTERS:
            detail = metrics.get(name, {"value":None, "source_url":None, "label":None})
            if not isinstance(detail,dict) or set(detail) != {"value","source_url","label"}:
                raise ValueError("Each count needs value, source_url and label.")
            value, source, label = (detail[k] for k in ("value","source_url","label"))
            if value is not None:
                if type(value) is not int or value < 0 or not isinstance(label,str) or not label.strip():
                    raise ValueError("Use an exact nonnegative count and its displayed label.")
                profile = "https://www.tiktok.com/" + row["account"]
                is_profile_view = (row["platform"] == "tiktok" and row["account"].startswith("@")
                                   and name == "views" and source in (profile, profile + "/"))
                if not is_profile_view and publication_link(row["platform"],source) != permalink:
                    raise ValueError("The counter source must identify the post or the TikTok view tile on its account.")
            elif source is not None or (label is not None and not isinstance(label,str)):
                raise ValueError("For an unavailable count use null source_url and an optional reason.")
            counters[name] = {**detail, "status":"OBSERVED" if value is not None else "UNAVAILABLE"}
        results.append({"key":row["key"], "destination":row["destination"], "permalink":permalink,
                        "provider_post_id":permalink.rsplit("/",1)[-1],
                        "local_asset_sha256":row["local_payload"]["sha256"], "as_of":as_of.isoformat(), "metrics":counters})
    return {"format":"amos-native-post-metrics/1", "scope":"native_post_counters", "rows":results}


def campaign_zone(targets):
    zone = targets.get("zone", "UTC")
    if zone in {"Asia/Ho_Chi_Minh", "Asia/Saigon"}:
        return timezone(timedelta(hours=7))
    return timezone.utc if zone == "UTC" else ZoneInfo(zone)


def community_forms(store, cid):
    """Create operator-editable aggregate forms once. Reopening the command preserves entries."""
    brief = store.campaign(cid)
    folder = store.folder(cid) / "community-intake"
    folder.mkdir(parents=True, exist_ok=True)
    forms = {}
    for channel, goal in brief["targets"]["community"].items():
        path = folder / (identifier(channel) + ".json")
        blank = {"kind": "observed", "channel": channel, "community_id": goal.get("community_id"),
                 "as_of": None, "members_total": None, "source_ref": None}
        try:
            with path.open("x", encoding="utf-8") as f:
                json.dump(blank, f, ensure_ascii=False, indent=2)
        except FileExistsError:
            pass
        forms[channel] = str(path)
    return {"forms": forms, "opening_day": brief["targets"]["start"], "zone": brief["targets"].get("zone","UTC")}


def import_members(store, cid, snapshot, *, baseline=False, replaces=None):
    """Import a dated aggregate for one community. Retain only the evidence used in the report."""
    fields = {"kind", "channel", "community_id", "as_of", "members_total", "source_ref"}
    if not isinstance(snapshot, dict) or set(snapshot) != fields:
        raise ValueError("Supply only kind, channel, community_id, as_of, members_total and source_ref.")
    brief = store.campaign(cid)
    targets = brief["targets"]
    channel = snapshot["channel"]
    if not isinstance(channel, str) or channel not in targets["community"]:
        raise ValueError("Select a community in this campaign.")
    kind = snapshot["kind"]
    if kind not in ("fixture", "observed") or (kind == "fixture" and brief.get("kind") != "TEST_BRIEF"):
        raise ValueError("Fixture community counts require a test campaign.")
    if baseline and kind != "observed":
        raise ValueError("An opening balance needs an observed community count.")
    value = snapshot["members_total"]
    if type(value) is not int or value < 0:
        raise ValueError("The community count must be a nonnegative integer.")
    for field in ("source_ref", "community_id"):
        if not isinstance(snapshot[field], str) or not 0 < len(snapshot[field].strip()) <= 500:
            raise ValueError("Identify the exact community and its aggregate source.")
    community = snapshot["community_id"].strip()
    as_of = instant(snapshot["as_of"])
    day = as_of.astimezone(campaign_zone(targets)).date()
    start = date.fromisoformat(targets["start"])
    if not start <= day < date.fromisoformat(targets["end_exclusive"]) or baseline and day != start:
        raise ValueError("Use a date in the campaign. An opening count must be from its first local day.")
    if kind == "observed" and as_of > instant(utc()):
        raise ValueError("An observed membership count cannot be dated in the future.")
    canonical = {**snapshot, "as_of": as_of.isoformat(), "community_id": community, "source_ref": snapshot["source_ref"].strip()}
    proof = digest(canonical)
    key = "community-" + digest([cid, proof, baseline, replaces])[:32]
    reading = {"id": key, "kind": kind, "metric": "members_total", "destination": channel, "as_of": canonical["as_of"],
               "value": value, "attribution": "unattributed", "source": canonical["source_ref"],
               "community_snapshot": canonical, "snapshot_sha256": proof, "opening_balance": baseline}
    if replaces:
        reading["supersedes"] = identifier(replaces)
    with store.tx():
        if store.db.execute("SELECT 1 FROM measurement WHERE campaign=? AND id=?", (cid, key)).fetchone():
            return key
        rows = [json.loads(r[0]) for r in store.db.execute(
            "SELECT payload FROM measurement WHERE campaign=? AND json_extract(payload,'$.destination')=? "
            "AND json_extract(payload,'$.community_snapshot') IS NOT NULL AND json_extract(payload,'$.kind')=?",
            (cid, channel, kind))]
        configured = targets["community"][channel].get("community_id")
        if (configured and community != configured) or any(r["community_snapshot"]["community_id"] != community for r in rows):
            raise ValueError("This snapshot names a different community for the channel.")
        superseded = {r.get("supersedes") for r in rows}
        collisions = [r for r in rows if r["id"] not in superseded and
                      (r["as_of"] == canonical["as_of"] or baseline and r.get("opening_balance"))]
        if replaces or collisions:
            if (len(collisions) != 1 or collisions[0]["id"] != replaces or
                    collisions[0]["as_of"] != canonical["as_of"] or collisions[0]["opening_balance"] and not baseline):
                raise ValueError("To correct a count, identify the current reading for the same community and instant with --replaces.")
        initial = targets["community"][channel].get("baseline")
        if baseline and initial is not None and initial != value:
            raise ValueError("The opening observation conflicts with the campaign's declared baseline.")
        store.db.execute("INSERT INTO measurement VALUES(?,?,?)", (cid, key, json_text(reading)))
        store.event(cid, "community.count_imported", {"id":key,"channel":channel,"sha256":proof,"replaces":replaces,"baseline":baseline})
    return key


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
    with store.tx():
        return _record(store, cid, reading, snapshot)


def _record(store, cid, reading, snapshot, native=None):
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
    if {"community_snapshot", "snapshot_sha256", "opening_balance"} & reading.keys():
        raise ValueError("Import a community snapshot with community-import.")
    if metric == "members_total" and reading["kind"] == "observed" and end > instant(utc()):
        raise ValueError("An observed membership count cannot be dated in the future.")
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
        native = campaign_rows(store, cid) if native is None else native
        matched = [r for r in native if r.get("provider_id") == reading["provider_id"]
                   and r["destination"] == dest and r["release"] == reading["release"]
                   and r["scope"] == "campaign" and r["status"] == "VERIFIED_PUBLIC"]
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


def experiment_metrics(store, cid, eid, arm, packet=None):
    """Prepare or import an aggregate for the registered arm and its exact public exposure."""
    if arm not in {"A", "B"}:
        raise ValueError("Choose experiment arm A or B.")
    with store.tx():
        row = get_experiment(store, cid, eid)
        native = campaign_rows(store, cid)
        readings = [json.loads(r[0]) for r in store.db.execute("SELECT payload FROM measurement WHERE campaign=?", (cid,))]
        trial = assess(store, row, readings, native, now=utc())
        exposure = trial["arms"][arm]
        if trial["scope"] != "campaign":
            raise ValueError("Use a campaign experiment to import observations from real publications.")
        if not exposure.get("publication") or exposure["status"] in (
                "COLLECTING", "AWAITING_PLAYBACK_REVIEW", "PUBLIC_MEDIA_MISMATCH"):
            if packet is not None:
                raise ValueError(f"Metrics cannot be imported while arm {arm} is {exposure['status']}.")
            return {"status": exposure["status"], "form": None, "window_end": exposure.get("window_end")}

        release = exposure["release"]
        fields = {"campaign": cid, "experiment": eid, "arm": arm, "release": release,
                  "asset_sha256": store.release(cid, release)["sha"], "destination": trial["destination"],
                  "provider_id": exposure["publication"], "cohort": trial["cohort"],
                  "window_start": exposure["window_start"], "as_of": exposure["window_end"]}
        metrics = {"views": "platform_reported", trial["metric"]: METRIC_SOURCE[trial["metric"]]}
        form = {"publication": fields, "metrics": {name: {"value": None, "source": None} for name in metrics}}
        if packet is None:
            return {"status": exposure["status"], "form": form, "required_sources": metrics}
        if (not isinstance(packet, dict) or set(packet) != set(form) or packet["publication"] != fields
                or not isinstance(packet["metrics"], dict) or set(packet["metrics"]) != set(metrics)):
            raise ValueError("The form no longer matches the verified post, exact version, cohort or measurement window.")

        evidence_fields = {k: fields[k] for k in ("provider_id", "destination", "cohort", "window_start", "as_of")}
        saved = {}
        for name, attribution in metrics.items():
            entry = packet["metrics"][name]
            if not isinstance(entry, dict) or set(entry) - {"value", "source", "supersedes"} or not {"value", "source"} <= set(entry):
                raise ValueError(f"{name}: provide a value and source, or leave both null.")
            if entry == form["metrics"][name]:
                continue
            source = entry["source"]
            if not isinstance(source, str) or not source.strip():
                raise ValueError(f"{name}: provide a source for the aggregate count.")
            source = source.strip()
            value = entry["value"]
            reading = {**evidence_fields, "release": release, "kind": "observed", "metric": name,
                       "value": value, "source": source, "attribution": attribution}
            if "supersedes" in entry:
                reading["supersedes"] = entry["supersedes"]
            reading["id"] = "post-metric-" + digest(reading)[:32]
            snapshot = {**evidence_fields, "source": source, "attribution": attribution, "metrics": {name: value}}
            saved[name] = _record(store, cid, reading, snapshot, native)
        if not saved:
            raise ValueError("Enter at least one measured count and its source.")
    return {"status": "IMPORTED", "readings": saved}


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
                 "coalesce(json_extract(spec,'$.format'),'video') AS format,"
                 "json_extract(spec,'$.recipe') AS recipe,"
                 "json_extract(spec,'$.presenter_preview') IS NOT NULL AS presenter_preview "
                 "FROM release WHERE campaign=? ORDER BY rowid",(cid,))]
    placements = [dict(x) for x in db.execute("SELECT b.release,d.* FROM destination d JOIN batch b ON b.id=d.batch AND b.campaign=d.campaign WHERE d.campaign=? ORDER BY d.batch,d.dest",(cid,))]
    readings = [json.loads(r[0]) for r in db.execute("SELECT payload FROM measurement WHERE campaign=?",(cid,))]
    observations = [r for r in readings if r["kind"]=="observed"]
    membership = {}
    measurement_targets = brief["targets"]
    confirmed = db.execute("SELECT payload FROM event WHERE campaign=? AND kind='community.targets_confirmed' ORDER BY seq DESC LIMIT 1",(cid,)).fetchone()
    if confirmed:
        measurement_targets["target_definition"] = json.loads(confirmed[0])["definition"]
    local_time = campaign_zone(measurement_targets)
    start = date.fromisoformat(measurement_targets["start"])
    end = date.fromisoformat(measurement_targets["end_exclusive"])
    superseded = {r.get("supersedes") for r in observations}
    now = instant(utc())
    totals = [r for r in observations if r["metric"] == "members_total" and r["id"] not in superseded and instant(r["as_of"]) <= now and
              start <= instant(r["as_of"]).astimezone(local_time).date() < end]
    for channel, goal in measurement_targets["community"].items():
        values = sorted((r for r in totals if r["destination"]==channel),
                        key=lambda r:instant(r["as_of"]))
        scoped = [r for r in values if r.get("community_snapshot")]
        if scoped or goal.get("community_id"):
            values = scoped
        latest = values[-1] if values else None
        conflict = bool(latest and any(instant(r["as_of"]) == instant(latest["as_of"]) and r["value"] != latest["value"] for r in values))
        current = latest["value"] if latest and not conflict else None
        opening = next((r for r in scoped if r.get("opening_balance")), None)
        baseline = opening["value"] if opening else goal.get("baseline")
        net = current-baseline if current is not None and baseline is not None else None
        definition = measurement_targets.get("target_definition")
        numerator = {"total":current,"net_new":net}.get(definition)
        membership[channel] = {"baseline":baseline,"latest":current,"net_change":net,"target":goal["target"],
                               "community_id":scoped[-1]["community_snapshot"]["community_id"] if scoped else goal.get("community_id"),
                               "baseline_reading":opening["id"] if opening else None, "latest_as_of":latest["as_of"] if latest else None,
                               "latest_source":latest["source"] if current is not None else None,
                               "latest_reading":latest["id"] if current is not None else None, "conflicting_totals":conflict,
                               "target_definition":definition,"target_progress":numerator/goal["target"] if numerator is not None and goal["target"] > 0 else None}
    native = campaign_rows(store, cid)
    production_rows = [r for r in native if r["scope"] == "campaign"]
    public = len({(r["destination"], r["provider_id"]) for r in production_rows if r["status"] == "VERIFIED_PUBLIC"})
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
    counts = {"original_videos":len({r["creative"] for r in releases if r["sha"] and r["format"]=="video" and not r["presenter_preview"]}),
              "presenter_previews":sum(bool(r["sha"] and r["presenter_preview"]) for r in releases),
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
