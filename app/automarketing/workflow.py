"""Resume content production and route checked campaign deliverables to AutoPost."""
import json

from . import autocheck, companions, production
from .store import atomic_json, digest, load_json


ACTIONS = {
    "RENDER": ("Dựng video", "Chạy workflow để dựng các cảnh còn thiếu."),
    "CHECK": ("Chạy AutoCheck", "Kiểm nội dung, bản xuất và đích đăng của phiên bản này."),
    "REWORK": ("Sửa theo phản hồi", "Mở phiếu của team để xem vị trí lỗi và điều kiện đạt."),
    "READY": ("Đã bàn giao cho AutoPost", "Mở lịch để xem từng tài khoản và trạng thái đăng."),
    "PARTIAL": ("Một số kênh cần sửa", "Các kênh đạt đã được bàn giao. Mở phiếu của những kênh còn lại."),
    "REVISE": ("Sửa bản dựng", "Mở ghi chú của người duyệt, sửa cảnh được nêu rồi dựng phiên bản mới."),
    "RECONCILE": ("Đối chiếu lịch AutoPost", "Kiểm tra đúng tài khoản và dòng lịch đã nhận bản này."),
    "HANDOFF": ("Bàn giao cho AutoPost", "Chạy workflow để ghi các đích đạt vào lịch AutoPost."),
}


def select_version(store, cid, rid):
    if rid:
        return store.release(cid, rid)["id"]
    rows = store.db.execute(
        "SELECT id,creative FROM release WHERE campaign=? AND json_extract(spec,'$.experiment_id') IS NULL "
        "ORDER BY rowid DESC", (cid,)
    ).fetchall()
    if not rows:
        raise ValueError("Plan an episode first, or supply its brief.")
    if len({row["creative"] for row in rows}) != 1:
        raise ValueError("This campaign has several original videos. Select --version from the campaign report.")
    return rows[0]["id"]


def progress(store, cid, row, native_destinations=None):
    """Read recorded handoffs for this exact release; rendering and scheduling are separate."""
    rid = row["id"]
    folder = store.folder(cid, rid)
    try:
        package = load_json(folder / "package.json") if row["sha"] else {}
        if not isinstance(package,dict):
            package = {}
    except (OSError,ValueError):
        package = {}
    receipt_file = folder / "autopost-receipt.json"
    receipt = load_json(receipt_file) if receipt_file.is_file() else {}
    if receipt and (receipt.get("sha256") != row["sha"] or receipt.get("release") != rid):
        raise ValueError("AutoPost receipt belongs to different media or a different version.")
    gate = autocheck.latest(store,cid,rid)
    preflight_path = folder/"preflight.json"
    preflight = load_json(preflight_path) if preflight_path.is_file() else {}
    feedback = (gate or preflight).get("feedback",[])
    waiting = [dest for dest, value in (gate or {}).get("destinations",{}).items() if value["decision"] != "PASS"]
    current = receipt if gate and receipt.get("fingerprint") == gate["fingerprint"] else {}
    if current:
        feedback = feedback + current.get("handoff_feedback",[])
        waiting = current.get("waiting",waiting)
    if store.held_version(cid, rid):
        action = "REVISE"
    elif (gate and gate["decision"] == "REWORK") or (not gate and feedback) or (current and not current.get("rows") and waiting):
        action = "REWORK"
    elif current:
        action = "PARTIAL" if waiting else "READY"
    elif gate:
        action = "HANDOFF"
    else:
        action = "CHECK" if row["sha"] else "RENDER"
    checks = {x["team"]:x["status"] for x in (gate or preflight).get("teams",[])}
    if current.get("handoff_feedback"):
        checks["AutoPost"] = "REWORK"
    stages = [(team,checks.get(team,"Chờ kiểm")) for team in autocheck.TEAMS]
    stages.append(("AutoCheck",(gate or {}).get("decision","Chờ kiểm cuối")))
    drafts = current.get("rows", [])
    if drafts:
        if native_destinations is None:
            from .reconciliation import campaign_rows
            native_destinations = campaign_rows(store, cid)
        drafts = [{key: r[key] for key in ("key", "platform", "account", "status", "scope")}
                  for r in native_destinations if r["release"] == rid]
        if action in {"READY", "PARTIAL"} and any(r["status"] in {
                "CALENDAR_UNAVAILABLE", "STALE_HANDOFF", "NEEDS_RECONCILIATION", "HANDOFF_MISMATCH",
                "MISSING_FROM_CALENDAR", "UNKNOWN", "BLOCKED", "FAILED"} for r in drafts):
            action = "RECONCILE"
    title, instruction = ACTIONS[action]
    return {"version": rid, "action": action, "title": title, "instruction": instruction,
            "stages": [{"name": name, "evidence": label} for name, label in stages],
            "pickups": package.get("pickups",[]), "drafts": drafts, "waiting":waiting, "feedback": feedback,
            "mp4_sha256": row["sha"], "manifest_sha": row["manifest_sha"]}


def advance(store, cid, rid, companion):
    rid = select_version(store, cid, rid)
    row = store.release(cid, rid)
    spec = json.loads(row["spec"])
    folder = store.folder(cid,rid)
    brief = store.campaign(cid)
    pre = autocheck.rules.scene_checks(spec,brief)
    preparation = {"version":rid,"feedback":pre,"teams":[
        {"team":team,"status":"REWORK" if any(f["team"]==team for f in pre) else "PASS"}
        for team in ("AutoResearch","AutoContent","AutoDownload","AutoVideo") if spec.get("format","video")=="video"
        or team in ("AutoResearch","AutoContent")]}
    with store.tx():
        path = folder/"preflight.json"
        if not path.is_file() or load_json(path) != preparation:
            atomic_json(path,preparation)
            store.event(cid,"tools.preflight",{"release":rid,"sha":digest(preparation),"failures":len(pre)})
            if pre:
                autocheck.route_feedback(store,cid)
    if store.held_version(cid, rid) or pre and not row["sha"]:
        return progress(store,cid,row)
    try:
        companions.prepare_editorial(store,cid,rid,companion)
    except (ValueError,KeyError,OSError):
        prepared=store.db.execute("SELECT 1 FROM event WHERE campaign=? AND kind='content.prepared' AND json_extract(payload,'$.release')=?",(cid,rid)).fetchone()
        if prepared or (folder/"autocontent.json").is_file():
            autocheck.evaluate(store,cid,rid)
            return progress(store,cid,store.release(cid,rid))
        raise
    if not row["sha"] and spec.get("format","video")=="video":
        production.render(store,cid,rid)
    companions.handoff(store,cid,rid,companion)
    return progress(store,cid,store.release(cid,rid))
