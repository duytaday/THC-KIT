"""Consume actionable AutoCheck tickets and submit bounded, source-backed repairs for regrading."""
from copy import deepcopy
import json

from . import autocheck, planning, repair, workflow
from . import autocheck_rules as rules
from .store import digest


def single_amount(text, sources, *, channel=False):
    evidence = rules.amount_evidence(text, sources, channel=channel)
    if not evidence or "after" not in evidence:
        return None
    refs = {s["id"]: s for s in sources}
    return {"before": evidence["before"], "after": evidence["after"],
            "sources": [{"id": sid, "sha256": digest(refs[sid])} for sid in evidence["source_ids"]]}


def manual_successor(store, cid, parent, destination=None):
    rows = store.db.execute(
        "SELECT id,spec FROM release WHERE campaign=? AND "
        "(json_extract(spec,'$.repair_of')=? OR json_extract(spec,'$.scene_repair_of')=?)",
        (cid, parent, parent),
    )
    for row in rows:
        spec = json.loads(row["spec"])
        if destination and (spec.get("repair_of") != parent or destination not in spec["destinations"]):
            continue
        if not store.automatic_parents(cid, row["id"]):
            return row["id"]
    return None


def correct_scene(store, cid, rid, flow, spec, brief):
    issues = flow["feedback"]
    allowed = {"source.figure", "script.grounding"}
    if (spec["recipe"] != "qtc-original-motion-v1" or spec.get("repair_of") or not issues
            or {f["rule"] for f in issues} - allowed or not any(f["rule"] == "source.figure" for f in issues)):
        return None
    locations = {f["location"] for f in issues}
    for index, scene in enumerate(spec["scenes"]):
        if locations != {f'{scene["id"]} @ {scene["start"]:g}s'}:
            continue
        sources = [s for s in brief["sources"] if s["id"] in scene["sources"]]
        fixes = [(field, change) for field in ("title", "line", "caption")
                 if (change := single_amount(scene[field], sources))]
        if len(fixes) != 1 or manual_successor(store, cid, rid):
            return None
        field, change = fixes[0]
        proposed = deepcopy(spec)
        proposed["scenes"][index][field] = change["after"]
        if rules.scene_checks(proposed, brief):
            return None
        evidence = {**change, "team": "AutoContent", "rule": "source.figure",
                    "location": next(iter(locations)), "field": field}
        patch = {"scene": scene["id"], "set": {field: change["after"]}}
        return planning.plan(store, cid, changes=patch, base_version=rid, repair_evidence=evidence)
    return None


def correct_channels(store, cid, rid, flow, brief, spec):
    if any(not f.get("destination") for f in flow["feedback"]):
        return
    gate = autocheck.latest(store, cid, rid)
    if not gate:
        return
    refs = spec.get("source_ids") or {k for scene in spec["scenes"] for k in scene.get("sources", [])}
    sources = [s for s in brief["sources"] if s["id"] in refs]
    for dest, checked in gate["destinations"].items():
        codes = {f["rule"] for f in flow["feedback"] if f.get("destination") == dest}
        if (checked["decision"] != "REWORK" or "copy.figure" not in codes
                or codes - {"copy.figure", "copy.grounding"} or manual_successor(store, cid, rid, dest)):
            continue
        fix = single_amount(checked["caption"], sources, channel=True)
        if not fix:
            continue
        evidence = {**fix, "team": "AutoContent", "rule": "copy.figure", "location": dest, "field": "caption"}
        child = repair.revise_copy(store, cid, rid, dest, fix["after"], repair_evidence=evidence)
        yield dest, child


def history(store, cid):
    rows = store.db.execute("SELECT payload FROM event WHERE campaign=? AND kind='team.auto_repaired' ORDER BY seq", (cid,))
    return [json.loads(row[0]) for row in rows]


def delivery_checks(store, cid, destinations):
    """Read the final decision for each exact account, even when its siblings use another revision."""
    receipts = {rid: autocheck.latest(store, cid, rid) or {}
                for rid in {state["version"] for state in destinations.values()}}
    checks = {}
    team_results = {team: set() for team in autocheck.TEAMS}
    for dest, state in destinations.items():
        version = state["version"]
        receipt = receipts[version]
        checked = receipt.get("destinations", {}).get(dest, {})
        checks[dest] = {"version": version, "decision": checked.get("decision", "PENDING"),
                        "fingerprint": receipt.get("fingerprint")}
        for stage in state["stages"]:
            team, status = stage["name"], stage["evidence"]
            if team not in team_results:
                continue
            issues = [f for f in state["feedback"] if f["team"] == team]
            if status == "REWORK" and issues and all(f.get("destination") not in (None, dest) for f in issues):
                status = "PASS"
            team_results[team].add(status)
    stages = []
    for team, values in team_results.items():
        status = next((v for v in ("REWORK", "Chờ kiểm", "PASS", "NOT_APPLICABLE") if v in values), "Chờ kiểm")
        stages.append({"name": team, "evidence": status})
    passed = sum(item["decision"] == "PASS" for item in checks.values())
    decision = "PASS" if passed == len(checks) else "PARTIAL" if passed else "REWORK"
    stages.append({"name": "AutoCheck", "evidence": decision})
    return checks, stages


def run(store, cid, rid, companion):
    """One source-backed scene repair and at most one caption repair per destination."""
    requested = workflow.select_version(store, cid, rid)
    if rid is None:
        parents = store.automatic_parents(cid, requested)
        if parents:
            requested = parents[-1]
    first = workflow.advance(store, cid, requested, companion)
    if first["action"] not in {"PARTIAL", "REWORK"}:
        return first
    spec = json.loads(store.release(cid, requested)["spec"])
    brief = store.editorial_brief(cid, spec.get("weekly_slot"))
    shared = correct_scene(store, cid, requested, first, spec, brief)
    base = first
    if shared:
        base = workflow.advance(store, cid, shared, companion)
        spec = json.loads(store.release(cid, shared)["spec"])
    destinations = {dest: base for dest in spec["destinations"]}
    if base["action"] in {"PARTIAL", "REWORK"}:
        for dest, child in correct_channels(store, cid, base["version"], base, brief, spec):
            destinations[dest] = workflow.advance(store, cid, child, companion)
    versions = {dest: state["version"] for dest, state in destinations.items()}
    if not shared and set(versions.values()) == {requested}:
        return first
    drafts, waiting, by_issue = [], [], {}
    for dest, state in destinations.items():
        rows = [row for row in state["drafts"] if f'{row["platform"]}:{row["account"]}' == dest]
        if not rows or dest in state["waiting"] or state["action"] == "REVISE":
            waiting.append(dest)
        drafts.extend(rows)
        for issue in state["feedback"]:
            if issue.get("destination") in (None, dest):
                by_issue[digest(issue)] = issue
    if any(s["action"] == "RECONCILE" for s in destinations.values()):
        action = "RECONCILE"
    elif len(waiting) == len(destinations):
        action = "REVISE" if any(s["action"] == "REVISE" for s in destinations.values()) else "REWORK"
    else:
        action = "PARTIAL" if waiting else "READY"
    title, instruction = workflow.ACTIONS[action]
    checks, stages = delivery_checks(store, cid, destinations)
    related = {base["version"], *versions.values()} - {requested}
    return {**base, "action": action, "title": title, "instruction": instruction, "requested_version": requested,
            "initial_action": first["action"], "stages": stages, "checks_by_destination": checks,
            "versions_by_destination": versions,
            "repairs": [row for row in history(store, cid) if row["version"] in related],
            "drafts": drafts, "waiting": waiting, "feedback": list(by_issue.values())}
