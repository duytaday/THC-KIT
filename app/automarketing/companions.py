import json
import os
from pathlib import Path
import shutil
import subprocess

from .native import NATIVE_VIDEO_RECIPES
from .store import atomic_json, digest, load_json


def call_node(root,command,working,payload):
    root = Path(root).resolve(strict=True)
    bridge = Path(__file__).with_name("bridge.mjs")
    if not (root/"src/autocontent.mjs").is_file() or not (root/"src/posting-calendar.mjs").is_file():
        raise ValueError("Select the AutoContent/AutoPost source checkout.")
    working = Path(working).resolve()
    if working == root or root in working.parents:
        raise ValueError("Keep campaign drafts in the marketing workspace, outside the companion checkout.")
    node = shutil.which("node")
    if not node:
        raise ValueError("Node 22+ is required for the companion integration.")
    env = {k:v for k,v in os.environ.items() if k.upper() in {"PATH","SYSTEMROOT","WINDIR","COMSPEC","TMP","TEMP","PATHEXT"}}
    result = subprocess.run([node,str(bridge),command,str(root),str(working)],input=json.dumps(payload,ensure_ascii=False),
                            capture_output=True,text=True,encoding="utf-8",env=env,timeout=60)
    if result.returncode:
        detail = [line.strip() for line in result.stderr.splitlines() if line.startswith("Error:")]
        raise ValueError("Companion "+command+" failed. "+(" ".join(detail)[:350] or "Inspect the checkout and Node version."))
    return json.loads(result.stdout)


def channel_copy(editorial):
    entries = editorial["variants"][0]["editorial"]
    return {platform: {"caption": entry["caption"], "title": entry.get("title")} for platform, entry in entries.items()}


def prepare_editorial(store, cid, rid, root):
    """Pin the selected episode's copy before rendering or handing it off."""
    spec = json.loads(store.release(cid, rid)["spec"])
    folder = store.folder(cid, rid)
    path = folder / "autocontent.json"
    receipt_path = folder / "autopost-receipt.json"
    with store.tx():
        previous = store.db.execute(
            "SELECT payload FROM event WHERE campaign=? AND kind='content.prepared' AND json_extract(payload,'$.release')=? ORDER BY seq DESC LIMIT 1",
            (cid, rid),
        ).fetchone()
        if previous:
            editorial = load_json(path)
            if digest(editorial) != json.loads(previous[0])["editorial_sha"]:
                raise ValueError("Channel copy changed after preparation. Restore the saved copy or prepare a new version.")
            return editorial
        if path.is_file() and receipt_path.is_file():
            editorial = load_json(path)
            receipt = load_json(receipt_path)
            if receipt.get("release") != rid or digest(channel_copy(editorial)) != receipt.get("copy_sha"):
                raise ValueError("The stored AutoContent copy differs from the AutoPost receipt.")
        else:
            if (spec.get("format","video") == "video" and not spec.get("repair_of")
                    and spec["recipe"] not in NATIVE_VIDEO_RECIPES):
                editorial = call_node(root,"copy",store.root/"companion"/cid,editorial_input(spec))
            else:
                editorial = call_node(root,"post-copy",store.root/"companion"/cid,
                                      {"copy":spec["post_copy"],"destinations":spec["destinations"],
                                       "title":spec["angle"]["hook"],"news":bool(spec.get("market_news"))})
            atomic_json(path, editorial)
        store.event(cid, "content.prepared", {"release": rid, "editorial_sha": digest(editorial), "variants": len(editorial["variants"])})
    return editorial


def editorial_input(spec):
    copy = spec["post_copy"]
    title = spec["angle"]["hook"]
    return {"topic":spec["topic"],"title":title,"format":"video","caption":copy.get("tiktok"),"body":copy.get("facebook_page"),
            "instagramCaption":copy.get("instagram"),"youtubeTitle":title,"youtubeDescription":copy.get("youtube")}


def handoff(store, cid, rid, root, *, drafts_only=False):
    from . import autocheck
    spec = json.loads(store.release(cid,rid)["spec"])
    if spec.get("presenter_preview"):
        raise ValueError("A presenter preview stays in review until the recording is edited.")
    folder = store.folder(cid,rid)
    editorial = prepare_editorial(store,cid,rid,root)
    decision = autocheck.evaluate(store,cid,rid)
    targets = [dest for dest, entry in decision["destinations"].items() if entry["decision"] == "PASS"]
    waiting = [dest for dest in spec["destinations"] if dest not in targets]
    if not targets:
        return {"release":rid,"decision":decision["decision"],"waiting":waiting,"rows":[]}
    from .calendar_binding import calendar_file, workspace_draft_calendar
    working = store.root/"companion"/cid
    with store.tx():
        calendar = workspace_draft_calendar(store, cid) if drafts_only else calendar_file(store, cid)
        decision = autocheck.require_current(store,cid,rid,targets)
        posts = []
        kind = spec.get("format","video")
        for dest in targets:
            platform, _, account = dest.partition(":")
            checked = decision["destinations"][dest]
            post = {"id":"AC-"+digest([cid,rid,dest])[:28],"label":spec["angle"]["hook"],
                    "autoCheck":{"campaign":cid,"version":rid,"fingerprint":decision["fingerprint"]},
                    "targets":[{"id":"d1","platform":platform,"account":account,
                                "caption":checked["caption"],"title":checked["title"]}]}
            if kind == "video":
                post.update(videoPath=str(folder/"video.mp4"),thumbnailPath=str(folder/"thumbnail.jpg"))
            elif kind == "image":
                post["thumbnailPath"] = str(folder/spec["image_name"])
            if decision.get("market_news"):
                news = decision["market_news"]
                post["marketNews"] = {"date":news["date"], "expiresAt":news["expires_at"]}
            posts.append(post)
        response = call_node(root,"checked-stage",working,{"posts":posts,"calendar":str(calendar)})
        delivery_feedback = []
        for failure in response.get("rejected",[]):
            dest = failure["destination"]
            waiting.append(dest)
            item = autocheck.issue("AutoPost","calendar.handoff",dest,failure["reason"],
                "Kiểm tra dòng đã có trong lịch, cấu hình tài khoản hoặc hồ sơ quyền. Gửi lại sau khi xử lý.",
                "Lịch tiếp nhận đúng một bản cho mỗi tài khoản.")
            delivery_feedback.append({**item,"destination":dest})
        receipt = {**response,"release":rid,"waiting":waiting,"handoff_feedback":delivery_feedback,"decision":decision["decision"],
                   "fingerprint":decision["fingerprint"],"sha256":decision["asset_sha256"],
                   "calendar":str(calendar),"copy_sha":digest(channel_copy(editorial))}
        path = folder/"autopost-receipt.json"
        if not path.is_file() or load_json(path) != receipt:
            atomic_json(path,receipt)
            store.event(cid,"companions.staged",{"release":rid,"destinations":len(receipt["rows"]),"waiting":waiting})
            autocheck.route_feedback(store,cid)
        return receipt
