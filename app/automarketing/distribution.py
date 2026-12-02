"""Bounded local distribution, publishing grants and spend planning."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from .production import validate_package
from .store import digest, identifier, json_text, load_json, utc


def instant(value):
    try:
        t = datetime.fromisoformat(value.replace("Z","+00:00"))
    except (ValueError, AttributeError, TypeError) as exc:
        raise ValueError("An ISO date with a timezone is required.") from exc
    if t.utcoffset() is None:
        raise ValueError("A timezone is required.")
    return t.astimezone(timezone.utc)


def review(store,cid,rid,sha,manifest_sha,operator,decision,note):
    if decision not in {"CHANGES_REQUESTED","APPROVED","TEST_APPROVED"} or not operator.strip() or not note.strip():
        raise ValueError("Give an operator, decision and evidence from the exact release.")
    row = store.release(cid,rid)
    manifest = validate_package(store.folder(cid,rid),row)
    if sha != row["sha"] or manifest_sha != row["manifest_sha"]:
        raise ValueError("The decision names different release bytes or posting copy.")
    with store.tx():
        if decision.endswith("APPROVED"):
            from .native import require_current_take
            require_current_take(store, cid, json.loads(row["spec"]))
            if manifest["pickups"]:
                raise ValueError("Resolve the listed pickups before approving a master.")
        store.db.execute("INSERT INTO review(campaign,release,sha,manifest_sha,operator,decision,note,at) VALUES(?,?,?,?,?,?,?,?)",
                         (cid,rid,sha,manifest_sha,operator,decision,note,utc()))
        state = "NEEDS_REVIEW" if decision == "TEST_APPROVED" else decision
        store.db.execute("UPDATE release SET state=?,updated=? WHERE campaign=? AND id=?",(state,utc(),cid,rid))
        store.event(cid,"review.recorded",{"release":rid,"decision":decision,"operator":operator})
    return state


def canonical_copy(store,cid,rid):
    folder = store.folder(cid,rid)
    if (folder/"autocontent.json").is_file():
        entries = load_json(folder/"autocontent.json")["variants"][0]["editorial"]
        return {platform:{"caption":entry["caption"],"title":entry.get("title")} for platform,entry in entries.items()}
    return {platform:{"caption":caption,"title":None} for platform,caption in load_json(folder/"post-copy.json").items()}


def grant_native(store, cid, policy, companion):
    """Bind an operator's grant to a reviewed publication payload for each target."""
    from .autocheck import require_current
    from .autotest import require_pass
    from .calendar_binding import calendar_file
    from .install_companion import pending_changes

    keys = {"id", "action", "from", "until", "spend_vnd", "operator", "evidence", "releases", "packages"}
    if not isinstance(policy, dict) or policy.keys() != keys:
        raise ValueError("Supply id, action, from, until, spend_vnd, operator, evidence, releases and reviewed packages.")
    grant_id = identifier(policy["id"])
    if policy["action"] != "organic_publish" or type(policy["spend_vnd"]) is not int or policy["spend_vnd"] != 0:
        raise ValueError("The AutoPost grant covers organic publication with zero spending.")
    if any(not isinstance(policy[key], str) or not policy[key].strip() or len(policy[key]) > 1000
           for key in ("operator", "evidence")):
        raise ValueError("Record the operator and the authorization reference.")
    opening, closing = instant(policy["from"]), instant(policy["until"])
    if opening >= closing:
        raise ValueError("The authorization window must have a positive duration.")
    if store.campaign(cid).get("kind") != "CAMPAIGN_BRIEF":
        raise ValueError("Only an explicit campaign brief can receive an AutoPost publishing grant.")
    companion = Path(companion).resolve(strict=True)
    if pending_changes(companion):
        raise ValueError("AutoPost must use the current two-review gate. Run doctor before granting authority.")
    binding = load_json(store.folder(cid) / "autopost-binding.json")
    calendar = calendar_file(store, cid)
    sidecar = load_json(calendar.with_name(calendar.name + ".autocheck.json"))
    if sidecar.get("campaigns", {}).get(cid) != binding or not calendar.is_file():
        raise ValueError("The calendar enrollment is missing or differs from the campaign.")
    releases = policy["releases"]
    packages = policy["packages"]
    if not isinstance(releases, dict) or not releases or not isinstance(packages, dict) or releases.keys() != packages.keys():
        raise ValueError("Name each version, its destinations and the exact reviewed payloads.")
    request_sha = digest([str(calendar), str(companion), policy])
    with store.tx():
        previous = store.db.execute(
            "SELECT payload FROM event WHERE campaign=? AND kind='publish.granted' AND json_extract(payload,'$.id')=?",
            (cid, grant_id),
        ).fetchone()
        if previous:
            prior = json.loads(previous["payload"])
            if prior["request_sha256"] != request_sha:
                raise ValueError("Grant ID belongs to a different request.")
            revoked = store.db.execute(
                "SELECT 1 FROM event WHERE campaign=? AND kind='publish.revoked' AND json_extract(payload,'$.id')=?",
                (cid, grant_id),
            ).fetchone()
            if revoked or closing <= datetime.now(timezone.utc):
                raise ValueError("This grant is revoked or expired. Use a new grant ID.")
        if closing <= datetime.now(timezone.utc):
            raise ValueError("The authorization window has already expired.")
        approved = {}
        for version, targets in releases.items():
            if (not isinstance(targets, list) or not targets
                    or any(not isinstance(target, str) or target not in binding["destinations"] for target in targets)
                    or len(targets) != len(set(targets))):
                raise ValueError("Each version needs unique destinations in the enrolled campaign.")
            check = require_current(store, cid, version, targets)
            provided = packages[version]
            if not isinstance(provided, dict) or set(provided) != set(targets) or not all(
                    isinstance(sha, str) and len(sha) == 64 and set(sha) <= set("0123456789abcdef")
                    for sha in provided.values()):
                raise ValueError("Supply one frozen payload SHA-256 for each destination.")
            refs = {target: require_pass(store, cid, version, target, provided[target], check["fingerprint"], opening, closing)
                    for target in targets}
            approved[version] = {"fingerprint": check["fingerprint"], "destinations": sorted(targets), "packages": refs}
        if previous:
            if prior["releases"] != approved:
                raise ValueError("The review changed. Use a new authorization ID after reviewing the current package.")
            return prior
        saved = {**policy, "from": opening.isoformat(), "until": closing.isoformat(), "releases": approved,
                 "calendar": str(calendar), "companion": str(companion), "request_sha256": request_sha}
        store.event(cid, "publish.granted", saved)
        return saved


def revoke_native(store, cid, grant_id):
    identifier(grant_id)
    with store.tx():
        rows = store.db.execute(
            "SELECT kind FROM event WHERE campaign=? AND kind IN ('publish.granted','publish.revoked') "
            "AND json_extract(payload,'$.id')=?", (cid, grant_id),
        ).fetchall()
        kinds = {row["kind"] for row in rows}
        if "publish.granted" not in kinds:
            raise ValueError("Publishing grant is unknown.")
        if "publish.revoked" not in kinds:
            store.event(cid, "publish.revoked", {"id": grant_id})
    return {"id": grant_id, "status": "REVOKED"}


def check_scope(store,cid,row,policy,targets,scheduled,now):
    if policy.get("mode") != "sandbox" or policy.get("action") != "simulate_publish":
        raise ValueError("Only local simulated distribution is enabled.")
    if policy.get("campaign") != cid or policy.get("manifest_sha") != row["manifest_sha"]:
        raise ValueError("Policy does not cover this release and its copy.")
    from .native import CTA_RECIPE
    spec = json.loads(row["spec"])
    if spec["recipe"] == CTA_RECIPE and targets != spec["destinations"]:
        raise ValueError("Both CTA arms must use their registered experiment account.")
    prepared = canonical_copy(store,cid,row["id"])
    if policy.get("copy_sha") != digest(prepared) or any(t.split(":",1)[0] not in prepared for t in targets):
        raise ValueError("The posting policy must bind the prepared copy for every selected channel.")
    if store.db.execute("SELECT 1 FROM stopped_policy WHERE hash=?",(digest(policy),)).fetchone():
        raise ValueError("Policy has been revoked.")
    allowed = set(store.campaign(cid)["destinations"]) & set(policy["destinations"])
    if not targets or not set(targets) <= allowed or len(set(targets)) != len(targets):
        raise ValueError("A destination is missing, duplicated or outside the policy.")
    start, end = instant(policy["from"]), instant(policy["until"])
    if not start <= instant(now) < end or not start <= instant(scheduled) < end:
        raise ValueError("Outside the policy window.")
    decision = store.db.execute("SELECT decision FROM review WHERE campaign=? AND release=? AND sha=? AND manifest_sha=? ORDER BY id DESC LIMIT 1",
                                (cid,row["id"],row["sha"],row["manifest_sha"])).fetchone()
    if (decision and decision[0] == "TEST_APPROVED" and store.campaign(cid).get("kind") == "TEST_BRIEF"
            and not store.db.execute("SELECT 1 FROM autocheck_run WHERE campaign=? AND release=?",(cid,row["id"])).fetchone()):
        return
    from .autocheck import require_current
    require_current(store,cid,row["id"],targets)


def schedule(store,cid,rid,batch,targets,scheduled,policy,now=None):
    identifier(batch)
    now = now or utc()
    row = store.release(cid,rid)
    validate_package(store.folder(cid,rid),row)
    key = digest([rid,sorted(targets),instant(scheduled).isoformat(),digest(policy)])
    with store.tx():
        prior = store.db.execute("SELECT payload_hash FROM batch WHERE campaign=? AND id=?",(cid,batch)).fetchone()
        if prior:
            if prior[0] != key:
                raise ValueError("Batch ID already belongs to a different request.")
            return batch
        check_scope(store,cid,row,policy,targets,scheduled,now)
        store.db.execute("INSERT INTO batch VALUES(?,?,?,?,?,?,?)",
                         (cid,batch,rid,key,digest(policy),json_text(policy),now))
        for target in targets:
            store.db.execute("INSERT INTO destination(campaign,batch,dest,status,scheduled) VALUES(?,?,?,'SCHEDULED',?)",
                             (cid,batch,target,instant(scheduled).isoformat()))
        store.event(cid,"batch.scheduled",{"batch":batch,"release":rid,"destinations":targets,"mode":"sandbox"})
    return batch


def revoke(store,cid,policy):
    if policy.get("campaign") != cid:
        raise ValueError("Campaign mismatch.")
    with store.tx():
        store.db.execute("INSERT OR IGNORE INTO stopped_policy VALUES(?,?)",(digest(policy),utc()))
        store.event(cid,"policy.revoked",{"hash":digest(policy)})


def dispatch(store,cid,batch,target,now=None,fault=False):
    now = now or utc()
    b = store.db.execute("SELECT * FROM batch WHERE campaign=? AND id=?",(cid,batch)).fetchone()
    if not b:
        raise ValueError("Unknown batch.")
    row = store.release(cid,b["release"])
    validate_package(store.folder(cid,b["release"]),row)
    policy = json.loads(b["policy"])
    # The remote table models an independent service that honors a stable idempotency key.
    # Its receipt commits separately from the caller acknowledgement to exercise uncertain delivery.
    key = digest([cid,batch,target,b["payload_hash"]])
    with store.tx():
        d = store.db.execute("SELECT * FROM destination WHERE campaign=? AND batch=? AND dest=?",(cid,batch,target)).fetchone()
        if not d:
            raise ValueError("Unknown destination.")
        if d["status"] == "PUBLISHED_TEST":
            return d["status"]
        check_scope(store,cid,row,policy,[target],d["scheduled"],now)
        if instant(now) < instant(d["scheduled"]):
            return "SCHEDULED"
        known = store.db.execute("SELECT receipt FROM sandbox_remote WHERE request_key=?",(key,)).fetchone()
        if not known:
            receipt = "sandbox-" + key[:20]
            store.db.execute("INSERT INTO sandbox_remote VALUES(?,?,?)",(key,receipt,now))
            store.db.execute("UPDATE destination SET status='UNCERTAIN',attempts=attempts+1 WHERE campaign=? AND batch=? AND dest=?",(cid,batch,target))
            store.event(cid,"sandbox.submitted",{"batch":batch,"target":target,"key":key})
        else:
            receipt = known[0]
    if fault and not known:
        raise InterruptedError("Simulated timeout after acceptance. Reconcile using the same request.")
    with store.tx():
        current = store.db.execute("SELECT status FROM destination WHERE campaign=? AND batch=? AND dest=?",(cid,batch,target)).fetchone()[0]
        check_scope(store,cid,row,policy,[target],d["scheduled"],now)
        if current == "PUBLISHED_TEST":
            return current
        if current == "UNCERTAIN":
            state = "ACCEPTED_TEST"
        elif current == "ACCEPTED_TEST":
            state = "PROCESSING_TEST"
        else:
            state = "PUBLISHED_TEST"
        store.db.execute("UPDATE destination SET status=?,receipt=? WHERE campaign=? AND batch=? AND dest=?",
                         (state,receipt,cid,batch,target))
        store.event(cid,"sandbox."+state.lower(),{"batch":batch,"target":target,"receipt":receipt})
    return state


def reserve_ad(store,cid,request):
    brief = store.campaign(cid)
    identifier(request["id"])
    amount = request["vnd"]
    if request.get("mode") != "simulation" or type(amount) is not int or amount <= 0:
        raise ValueError("Ad planning accepts a positive whole VND simulation only.")
    policy = brief.get("ad_policy",{})
    if request["destination"] not in set(brief["destinations"]).intersection(policy.get("allowed",[])):
        raise ValueError("Ad destination is outside the campaign.")
    at = instant(request["at"]).astimezone(timezone(timedelta(minutes=policy["utc_offset_minutes"])))
    if not brief["targets"]["start"] <= at.date().isoformat() < brief["targets"]["end_exclusive"]:
        raise ValueError("Ad plan date is outside the campaign.")
    limit = min(brief["targets"]["ad_planning_vnd_per_month"],policy["monthly_vnd"])
    day = at.date().isoformat()
    period = day[:7]
    fingerprint = digest(request)
    draft = identifier(request.get("adjusts") or request["id"])
    with store.tx():
        prior = store.db.execute("SELECT fingerprint FROM ad_entry WHERE campaign=? AND id=?",(cid,request["id"])).fetchone()
        if prior:
            if prior[0] != fingerprint:
                raise ValueError("Ad draft ID conflict.")
            return "DRAFT_ONLY"
        if store.db.execute("SELECT 1 FROM ad_pause WHERE campaign=?",(cid,)).fetchone():
            raise ValueError("Ad planning is paused.")
        original = store.db.execute("SELECT * FROM ad_entry WHERE campaign=? AND draft=? ORDER BY rowid DESC LIMIT 1",(cid,draft)).fetchone()
        previous = 0
        if request.get("adjusts"):
            if not original or request.get("previous") != original["id"] or original["destination"] != request["destination"] or original["day"] != day:
                raise ValueError("An adjustment must bind the latest draft revision, destination and planned day.")
            previous = original["amount"]
            changes = store.db.execute("SELECT count(*) FROM ad_entry WHERE campaign=? AND day=? AND id!=draft",(cid,day)).fetchone()[0]
            if changes >= policy["max_adjustments_per_day"] or abs(amount-previous)*100 > policy["max_adjustment_percent"]*previous:
                raise ValueError("Adjustment exceeds the per-day count or percentage limit.")
        delta = amount-previous
        daily = store.db.execute("SELECT coalesce(sum(delta),0) FROM ad_entry WHERE campaign=? AND day=?",(cid,day)).fetchone()[0]
        campaign_total = store.db.execute("SELECT coalesce(sum(delta),0) FROM ad_entry WHERE campaign=?",(cid,)).fetchone()[0]
        if daily+delta > policy["daily_vnd"] or campaign_total+delta > policy["campaign_vnd"]:
            raise ValueError("The daily or campaign planning budget would be exceeded.")
        total = store.db.execute("SELECT coalesce(sum(amount),0) FROM ad_reservation WHERE campaign=? AND period=?",(cid,period)).fetchone()[0]
        if total + delta > limit:
            raise ValueError("This reservation would exceed the monthly planning budget.")
        store.db.execute("INSERT INTO ad_entry VALUES(?,?,?,?,?,?,?,?)",(cid,request["id"],draft,day,request["destination"],delta,amount,fingerprint))
        store.db.execute("INSERT INTO ad_reservation VALUES(?,?,?,?,?,?) ON CONFLICT(campaign,id) DO UPDATE SET amount=excluded.amount,payload_hash=excluded.payload_hash",
                         (cid,draft,period,amount,fingerprint,"DRAFT_ONLY"))
        store.db.execute("INSERT INTO cost(campaign,operation,estimate_vnd,reserved_vnd,actual_vnd,at) VALUES(?,?,?,?,?,?)",
                         (cid,"ad_planning_only",delta,delta,0,utc()))
        store.event(cid,"ad.drafted",{"id":request["id"],"destination":request["destination"],"vnd":amount,"external_spend":0})
    return "DRAFT_ONLY"
