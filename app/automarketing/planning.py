"""Resolve a business brief into an editable script, plan and repeatable scene inputs."""
from copy import deepcopy
import json
from urllib.parse import urlparse

from .store import atomic_json, digest, identifier, json_text, utc


TOOLS = {
    "research": {"reads": ["brief", "sources"], "writes": ["research"], "external": False},
    "creative": {"reads": ["brand", "research", "angles"], "writes": ["script", "storyboard"], "external": False},
    "producer": {"reads": ["storyboard"], "writes": ["mp4", "subtitles", "qa"], "external": False},
    "AutoCheck": {"reads": ["team checks","artifact","sources","rights","channels"], "writes": ["per-destination decisions","team feedback"], "mode":"automatic"},
    "publisher": {"reads": ["AutoCheck decision", "account policy"], "writes": ["calendar entries", "destination receipts"], "mode": "account calendar"},
    "analyst": {"reads": ["measurement", "publication"], "writes": ["next experiment"], "external": False},
}


def required_text(obj, key, limit=2000):
    value = obj.get(key)
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError(f"Missing or oversized text: {key}")
    return value.strip()


def validate(brief):
    identifier(brief["id"])
    for key in ("objective", "audience", "offer", "topic", "primary_metric"):
        required_text(brief, key)
    for key in ("name", "voice"):
        required_text(brief["brand"], key)
    targets=brief["targets"]
    from datetime import date
    if date.fromisoformat(targets["start"]) >= date.fromisoformat(targets["end_exclusive"]):
        raise ValueError("The campaign must end after its start.")
    limits=[targets["videos_per_month"],targets["written_posts_shared_per_month"],targets["ad_planning_vnd_per_month"],*targets["tiktok_allocation"].values()]
    if any(type(v) is not int or v<0 for v in limits) or sum(targets["tiktok_allocation"].values())!=targets["videos_per_month"]:
        raise ValueError("Monthly production and planning limits are invalid.")
    if targets.get("target_definition") not in {None,"total","net_new"}:
        raise ValueError("Membership target definition must be total, net_new or unknown.")
    if "creative_id" in brief:
        identifier(brief["creative_id"])
    sources = {}
    for source in brief["sources"]:
        sid = identifier(source["id"])
        if sid in sources or source.get("kind") not in ("primary", "user_confirmed", "illustration", "assumption"):
            raise ValueError("Duplicate or invalid source.")
        if source["kind"] == "primary" and urlparse(source.get("uri", "")).scheme != "https":
            raise ValueError("A primary source needs an HTTPS citation.")
        for key in ("claim", "relevance"):
            required_text(source, key)
        sources[sid] = source
    angles = brief["angles"]
    if not 3 <= len(angles) <= 12 or len({identifier(a["id"]) for a in angles}) != len(angles):
        raise ValueError("Provide at least three distinct creative angles.")
    if len({required_text(a, "hook", 160).casefold() for a in angles}) != len(angles):
        raise ValueError("Creative hooks must differ.")
    for a in angles:
        for k in ("format", "hypothesis"):
            required_text(a, k)
    scenes = brief["scenes"]
    if not 1 <= len(scenes) <= 24 or len({identifier(s["id"]) for s in scenes}) != len(scenes):
        raise ValueError("Provide 1–24 uniquely identified scenes.")
    for s in scenes:
        for key in ("title", "line", "caption"):
            required_text(s, key, 190)
        if type(s["seconds"]) is not int or not 2 <= s["seconds"] <= 30:
            raise ValueError("Scene duration must be 2–30 seconds.")
        if s["treatment"] not in ("title", "timeline", "diagram", "cta", "demo"):
            raise ValueError("Unknown scene treatment.")
        if not isinstance(s.get("sources"), list) or any(k not in sources for k in s["sources"]):
            raise ValueError("Unknown scene evidence.")
    if sum(s["seconds"] for s in scenes) > 180:
        raise ValueError("This production profile supports up to 180 seconds.")
    destinations = brief["destinations"]
    if not destinations or not all(isinstance(k, str) and 0 < len(k) <= 100 for k in destinations):
        raise ValueError("Use explicit platform/account destinations.")
    if len(set(destinations)) != len(destinations):
        raise ValueError("Each destination occurs once.")


def register(store, brief):
    validate(brief)
    cid = brief["id"]
    with store.tx():
        prior = store.db.execute("SELECT brief_hash FROM campaign WHERE id=?", (cid,)).fetchone()
        if prior and prior[0] != digest(brief):
            raise ValueError("This campaign ID already names a different brief. Use a new campaign ID.")
        if not prior:
            store.db.execute("INSERT INTO campaign VALUES(?,?,?,?)", (cid, json_text(brief), digest(brief), utc()))
            store.event(cid, "brief.accepted", {"brand": brief["brand"]["name"], "objective": brief["objective"]})
    return cid


def plan(store, cid, angle=None, changes=None, base_version=None, *, repair_evidence=None, experiment=None):
    brief = store.campaign(cid)
    parent = None
    if base_version:
        if not changes:
            raise ValueError("Supply a scene patch when choosing a base version.")
        parent = json.loads(store.release(cid, base_version)["spec"])
        if parent.get("recipe") != "qtc-original-motion-v1" or parent.get("repair_of"):
            raise ValueError("Select a rendered-scene storyboard. For an imported THC master, revise the scene in THC.")
        if angle and angle != parent["angle"]["id"]:
            raise ValueError("Change one scene of the selected angle at a time.")
        angle = parent["angle"]["id"]
    angle = angle or brief["angles"][0]["id"]
    chosen = next((a for a in brief["angles"] if a["id"] == angle), None)
    if chosen is None:
        raise ValueError("Select an angle from this campaign.")
    scenes = deepcopy(parent["scenes"] if parent else brief["scenes"])
    if not parent:
        scenes[0]["title"] = chosen["hook"]
        scenes[0]["caption"] = chosen.get("opening", chosen["hook"])
    if changes:
        target = next((s for s in scenes if s["id"] == changes.get("scene")), None)
        fields = changes.get("set")
        if target is None or not isinstance(fields, dict) or not fields or set(fields) - {"title","line","caption","seconds","treatment","sources"}:
            raise ValueError("Use one known scene and supported replacement fields.")
        if parent and all(target.get(k) == v for k, v in fields.items()):
            return base_version
        target.update(fields)
    validate({**brief, "scenes": scenes})
    evidence = {s["id"]: s for s in brief["sources"]}
    t = 0
    storyboard = []
    for scene in scenes:
        missing = []
        if scene["treatment"] == "demo":
            missing.append("Supply a recording showing the control, action and visible result.")
        if not scene["sources"] or any(evidence[k]["kind"] == "assumption" for k in scene["sources"]):
            missing.append("Supply a source supporting this scene.")
        storyboard.append({**scene, "start": t, "end": t + scene["seconds"], "needs_pickup": missing})
        t += scene["seconds"]
    spec = {"recipe": "qtc-original-motion-v1", "brand": brief["brand"], "topic": brief["topic"], "angle": chosen,
            "creative": brief.get("creative_id","video-" + brief["angles"][0]["id"]), "scenes": storyboard, "sources": brief["sources"],
            "destinations": brief["destinations"], "offer": brief["offer"], "post_copy": brief["post_copy"]}
    if experiment:
        trial_id, destination = experiment
        if not parent or destination not in parent["destinations"]:
            raise ValueError("The trial must use an account on its control release.")
        spec.update(experiment_id=identifier(trial_id), experiment_of=base_version, destinations=[destination])
    elif parent:
        spec.update(scene_repair_of=base_version, repaired_scene=changes["scene"])
        if parent.get("experiment_id"):
            spec.update(experiment_id=parent["experiment_id"], destinations=parent["destinations"])
    rid = "v-" + digest(spec)[:16]
    with store.tx():
        if not store.db.execute("SELECT 1 FROM release WHERE campaign=? AND id=?", (cid,rid)).fetchone():
            store.db.execute("INSERT INTO release VALUES(?,?,?,?,?,?,?,?)",
                             (cid,rid,spec["creative"],json_text(spec),"PLANNED",None,None,utc()))
            store.event(cid, "plan.selected", {"release":rid,"angle":angle,"seconds":t})
            if repair_evidence:
                if store.held_version(cid, base_version):
                    raise ValueError("The requested version is on hold.")
                store.event(cid, "team.auto_repaired", {**repair_evidence, "version": rid, "parent": base_version})
    folder = store.folder(cid, rid)
    committed = store.release(cid, rid)
    if committed["state"] == "PLANNED" and not (folder / "storyboard.json").exists():
        atomic_json(folder / "storyboard.json", json.loads(committed["spec"]))
    atomic_json(folder / "campaign-plan.json", {
        "objective": brief["objective"], "audience": brief["audience"], "offer": brief["offer"],
        "targets": brief["targets"], "channels": brief["destinations"], "metric": brief["primary_metric"],
        "research": brief["sources"], "angles": brief["angles"], "experiment": chosen,
        "assumptions": brief.get("assumptions", []), "unknowns": brief.get("unknowns", []),
        "agents": TOOLS, "execution": "AutoCheck grades the release per destination. AutoPost uses the campaign calendar and authorized accounts."
    })
    return rid
