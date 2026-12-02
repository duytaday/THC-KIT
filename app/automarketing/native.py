"""Take an existing THC master into a campaign without transcoding it."""
from pathlib import Path
import hashlib
import re
import shutil
import tempfile

from creator_editor import caption_cues
from engine import media
from .production import render_lock, validate_package
from .store import atomic_json, digest, json_text, load_json, utc


def adopt(store, cid, workspace, export_id, expected, copy):
    brief = store.campaign(cid)
    root = Path(workspace).resolve(strict=True)
    if not re.fullmatch(r"[a-f0-9]{64}",expected):
        raise ValueError("Pin the full SHA-256 of the selected THC export.")
    state = load_json(root/"workspace.json")
    entry = next((r for r in state["exports"] if r["id"] == export_id),None)
    if not entry or entry["sha256"] != expected:
        raise ValueError("Export and requested SHA-256 do not match this workspace.")
    folder = Path(entry["folder"])
    if not folder.is_absolute():
        folder = root/folder
    source = (folder/"edit.mp4").resolve(strict=True)
    subtitles = (folder/"captions.srt").resolve(strict=True)
    if not all(p.is_relative_to(root) for p in (source,subtitles)):
        raise ValueError("The export must live within the selected THC workspace.")
    if media.sha(source) != expected:
        raise ValueError("The master bytes no longer match its THC receipt.")
    title,topic = (copy.get(k) for k in ("title","topic"))
    if not all(isinstance(v,str) and 0<len(v.strip())<=400 for v in (title,topic)):
        raise ValueError("Supply the verified topic and posting title for this video.")
    channel_copy = copy.get("post_copy")
    platforms={t.partition(":")[0] for t in brief["destinations"]}
    if not isinstance(channel_copy,dict) or not all(isinstance(channel_copy.get(k),str) and channel_copy[k].strip() for k in platforms):
        raise ValueError("Supply caption text for each destination in the brief.")
    caption_bytes = subtitles.read_bytes()
    cues = caption_cues(caption_bytes.decode("utf-8-sig"))
    if not cues:
        raise ValueError("The selected master has no readable caption cues.")
    spec = {"creative":"thc-"+str(entry["job"]), "recipe":"thc-existing-master","topic":topic,"angle":{"hook":title},
            "brand":brief["brand"],"post_copy":channel_copy,"destinations":brief["destinations"],"scenes":cues,
            "source":{"export":export_id,"revision":entry["revision"],"mp4_sha256":expected,"captions":hashlib.sha256(caption_bytes).hexdigest()},
            "review_note":copy.get("review_note","Check claims, asset rights and the selected MP4 at 1×.")}
    for key in ("source_ids","rights_id","visual_evidence_id"):
        if key in copy:
            spec[key] = copy[key]
    source_path = Path(source)
    layout_path = source_path.with_suffix(".qualification") / "presenter-layout.json"
    if not layout_path.is_file():
        layout_path = source_path.parent / "presenter-layout.json"
    if layout_path.is_file():
        spec = {**spec, "presenter_layout_sha256": media.sha(layout_path)}
    rid="v-"+digest(spec)[:16]
    target=store.folder(cid,rid)
    with render_lock(target):
        existing=store.db.execute("SELECT * FROM release WHERE campaign=? AND id=?",(cid,rid)).fetchone()
        if existing:
            validate_package(target,existing)
            return rid
        with tempfile.TemporaryDirectory(dir=target) as scratch:
            tmp=Path(scratch)
            mp4=tmp/"video.mp4"
            shutil.copyfile(source,mp4)
            if "presenter_layout_sha256" in spec:
                copied_layout = tmp / "presenter-layout.json"
                shutil.copyfile(layout_path, copied_layout)
                if media.sha(copied_layout) != spec["presenter_layout_sha256"]:
                    raise ValueError("Presenter layout changed during handoff")
            if media.sha(mp4)!=expected: raise ValueError("The source changed during import.")
            video=media.stream(mp4,"video")
            audio=media.stream(mp4,"audio")
            seconds=media.duration(video)
            if ((video["width"],video["height"]) not in {(1080,1920),(1920,1080)} or
                video["codec_name"]!="h264" or audio["codec_name"]!="aac" or abs(seconds-media.duration(audio))>.1):
                raise ValueError("Expected a synchronized portrait or landscape THC H.264/AAC master.")
            media.ff("-xerror","-i",mp4,"-map","0:v:0","-map","0:a:0","-f","null","-",cwd=tmp)
            media.ff("-ss",min(.9,seconds/2),"-i",mp4,"-frames:v","1","-q:v","3",tmp/"thumbnail.jpg")
            (tmp/"captions.srt").write_bytes(caption_bytes)
            atomic_json(tmp/"post-copy.json",channel_copy)
            atomic_json(tmp/"storyboard.json",spec)
            atomic_json(tmp/"qa.json",{"origin":"THC native export","video_sha256":expected,"seconds":seconds,
                "width":video["width"],"height":video["height"],"full_decode":True,"source_verdict":entry.get("verdict"),
                "manual_review":"NEEDS_REVIEW","note":spec["review_note"]})
            files={p.name:media.sha(p) for p in tmp.iterdir()}
            manifest={"campaign":cid,"version":rid,"creative":spec["creative"],"video_sha256":expected,
                      "duration":seconds,"files":files,"pickups":[]}
            for name in files: (tmp/name).replace(target/name)
            atomic_json(target/"package.json",manifest)
        with store.tx():
            store.db.execute("INSERT INTO release VALUES(?,?,?,?,?,?,?,?)",
                (cid,rid,spec["creative"],json_text(spec),"NEEDS_REVIEW",expected,digest(manifest),utc()))
            store.event(cid,"thc.imported",{"release":rid,"export":export_id,"revision":entry["revision"],"sha256":expected})
    return rid
