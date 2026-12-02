"""Persist additive portrait overlay tracks and register rendered media with THC Outputs."""
import copy
import hashlib
import json
import math
import re
import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path

from delivery_registry import admit

TEMPLATES = Path(__file__).resolve().parents[1] / "src/templates"
CATALOG = {x["id"]: x for x in json.loads((TEMPLATES / "talking-head/catalog.json").read_text(encoding="utf8"))}


def recording(ws, key):
    asset = ws.data["assets"][key]
    if asset["kind"] != "host" or ws.data["jobs"][key].get("archived"):
        raise ValueError("Chọn bản quay đang dùng.")
    ws.evaluation_access.asset(asset)
    return asset


def validate(clips, frames):
    if not isinstance(clips, list) or len(clips) > 10000:
        raise ValueError("Timeline không hợp lệ.")
    for clip in clips:
        item = CATALOG[clip["id"]]
        start, duration = clip["start"], clip["duration"]
        if not all(type(x) is int for x in (start, duration)) or start < 0 or duration < 1 or start + duration > frames:
            raise ValueError("Lớp nằm ngoài bản quay.")
        props, defaults = clip["props"], item["defaultProps"]
        if "transitionFrames" in defaults:
            props.setdefault("transitionFrames", defaults["transitionFrames"])
        if props.keys() != defaults.keys():
            raise ValueError("Props không khớp component.")
        for k, default in defaults.items():
            v = props[k]
            if isinstance(default, str):
                if not isinstance(v, str) or len(v) > 2000:
                    raise ValueError("Chữ quá dài hoặc sai kiểu.")
            elif type(v) not in (int, float) or not math.isfinite(v):
                raise ValueError("Giá trị phải là số hữu hạn.")
        if props["position"] not in ("top","middle","bottom") or not re.fullmatch(r"#[\da-fA-F]{6}", props["accent"]):
            raise ValueError("Màu hoặc vị trí không hợp lệ.")
        if not 1 <= props.get("scale", 1) <= 3 or min(props.get("valueA", 0),props.get("valueB", 0)) < 0:
            raise ValueError("Kiểm tra mức zoom hoặc giá trị cột.")
        timing = props.get("transitionFrames", 0)
        if type(timing) is not int or not 0 <= timing <= 60:
            raise ValueError("Chuyển mềm cần từ 0 đến 60 frame.")
        last = 0
        for word in clip.get("words", []):
            if (not isinstance(word.get("text"), str) or not word["text"].strip()
                or not all(type(word.get(k)) is int for k in ("start", "end"))
                or not last <= word["start"] < word["end"] <= duration):
                raise ValueError("Mốc từ ngoài phạm vi lớp phụ đề.")
            last = word["end"]


def save(ws, body):
    with ws.lock:
        key = body["host"]
        src = recording(ws, key)
        frames = max(1, math.floor(src["duration"] * 30 + .5))
        validate(body["clips"], frames)
        for clip in body["clips"]:
            image_id = clip["props"].get("assetId")
            if image_id:
                image = ws.data["assets"][image_id]
                if image["kind"] != "graphic":
                    raise ValueError("Chọn ảnh minh họa trong project.")
                ws.evaluation_access.asset(image)
        tracks = ws.data.setdefault("portrait_tracks", {})
        old = tracks.get(key, {"revision":0, "clips":[]})
        if old["revision"] != body["revision"]:
            raise ValueError("Timeline đã thay đổi. Tải lại trang trước khi sửa.")
        if old["clips"] == body["clips"]:
            return old
        tracks[key] = {"revision":old["revision"]+1, "clips":body["clips"]}
        ws.save()
        return tracks[key]


def queue(ws, body):
    with ws.lock:
        key = body["host"]
        asset = recording(ws, key)
        track = ws.data["portrait_tracks"][key]
        if not track["clips"] or track["revision"] != body["revision"]:
            raise ValueError("Hãy lưu timeline hiện tại trước khi xuất.")
        jobs = ws.data.setdefault("portrait_renders", {})
        for jid, item in jobs.items():
            if item["host"] == key and item["revision"] == track["revision"] and (not item["done"] or item.get("media_url")):
                return {"id":jid}
        jid = uuid.uuid4().hex
        jobs[jid] = dict(host=key, revision=track["revision"], done=False, message="Đang dựng MP4…")
        ws.save()
        ids = {clip["props"].get("assetId") for clip in track["clips"]}
        images = {k:ws.data["assets"][k]["path"] for k in ids if k}
        ws.pool.submit(render, ws, jid, copy.deepcopy(asset), copy.deepcopy(track), images)
        return {"id":jid}


def render(ws, jid, asset, track, images):
    result = {}
    try:
        node = shutil.which("node")
        if not node:
            raise ValueError("Cần cài Node cho renderer.")
        with tempfile.TemporaryDirectory(dir=ws.root/"work") as directory:
            folder = Path(directory)
            plan = folder/"plan.json"
            plan.write_text(json.dumps(dict(frames=max(1, math.floor(asset["duration"]*30+.5)), clips=track["clips"], images=images)), encoding="utf8")
            mp4 = folder/"edit.mp4"
            p = subprocess.run([node,"batch.mjs","render",str(plan),asset["path"],str(mp4)], cwd=TEMPLATES,
                               capture_output=True, text=True, encoding="utf8", errors="replace", timeout=7200)
            if p.returncode:
                raise ValueError((p.stderr or p.stdout)[-1400:])
            with mp4.open("rb") as stream:
                digest=hashlib.file_digest(stream,"sha256").hexdigest()
            result = admit(ws.root, mp4, digest, "Talking Head", asset["id"], asset["name"], write=True)
            result["message"] = "Đã xuất MP4. Mở Outputs để xem lại."
    except Exception as exc:
        result["message"] = "Dựng lỗi. " + str(exc)
    with ws.lock:
        ws.data["portrait_renders"][jid].update(result,done=True)
        ws.save()

