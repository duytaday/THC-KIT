"""Original local educational reels and verifiable versioned posting packages."""
from contextlib import contextmanager
import errno
import json
import os
from pathlib import Path
import tempfile
import textwrap
import time

from engine import media
from .store import atomic_json, digest, load_json, utc

RECIPE = "qtc-visual-lesson-2"
W, H = 1080, 1920
FONT = "DejaVu Sans"


class RenderBusy(ValueError):
    pass


@contextmanager
def render_lock(folder, *, wait=False):
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "render.lock").open("a+b") as handle:
        handle.seek(0)
        while True:
            try:
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError as exc:
                if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                    raise
                if not wait:
                    raise RenderBusy("This campaign is rendering. Reopen its status or retry after it finishes.") from exc
                time.sleep(0.2)
        yield  # Closing the handle releases the OS lock, including after process exit.


def stamp(seconds, srt=False):
    stamp_ms = round(seconds * 1000)
    hours, rest = divmod(stamp_ms, 3600000)
    minutes, rest = divmod(rest, 60000)
    sec, ms = divmod(rest, 1000)
    if srt:
        return f"{hours:02}:{minutes:02}:{sec:02},{ms:03}"
    return f"{hours}:{minutes:02}:{sec:02}.{ms // 10:02}"


def safe_text(value, width):
    value = str(value).replace("\\", " ").replace("{", "(").replace("}", ")")
    return r"\N".join(textwrap.wrap(" ".join(value.split()), width=width, break_long_words=True))


def scene_ass(scene, brand, index, count):
    length = scene["seconds"]
    illustration = scene.get("illustration", False)
    events = []
    def draw(layer, start, tag, body):
        events.append(f"Dialogue: {layer},{stamp(start)},{stamp(length)},Default,,0,0,0,,{{{tag}}}{body}")

    def label(x, y, value, size=52, color="F6F3E6", width=29, bold=False, start=0):
        bgr = color[4:6] + color[2:4] + color[0:2]
        tag = rf"\an7\pos({x},{y})\fs{size}\1c&H{bgr}&\b{int(bold)}\fad(140,0)"
        draw(2,start,tag,safe_text(value,width))

    def rect(x,y,w,h,color,start=0):
        bgr = color[4:6] + color[2:4] + color[0:2]
        draw(0,start,rf"\an7\pos(0,0)\1c&H{bgr}&\p1",f"m {x} {y} l {x+w} {y} {x+w} {y+h} {x} {y+h}")

    rect(80,195,920,3,"48625F")
    label(80,104,brand["name"],55,bold=True)
    label(770,132,"MINH HỌA" if illustration else f"{index:02} / {count:02}",35,"A3BCB9")
    label(80,294,scene["title"],76,width=21,bold=True)
    if not illustration:
        label(80,630,scene["line"],48,"ABE6CF",width=32,start=.30)
    labels = scene.get("visual",{}).get("labels",[]) or ["QUAN SÁT"]
    labels = labels[:8]
    train, test = (scene.get("visual",{}).get(key,0) for key in ("train","test"))
    roles = scene.get("visual", {}).get("roles") if scene.get("preview") or illustration else None
    role_colors = {"train":"174E45", "gap":"4B405F", "test":"8D5930", "other":"233840"}
    columns = min(4, len(labels)) if illustration else len(labels)
    cell = 920 // columns
    for i, value in enumerate(labels):
        x = 80 + (i % columns) * cell
        y = 645 + (i // columns) * 180 if illustration else 909
        color = role_colors[roles[i]] if roles else ("174E45" if i < train else ("8D5930" if i < train+test else "233840"))
        start = .5 + .14*i
        rect(x,y,cell-6,150,color,start)
        label(x+11,y+52,value,32,"FFFFFF",width=max(3,cell//20),bold=True,start=start)
    if train or test:
        label(80,1105,f"LUYỆN   {train} PHIÊN",36,"81DDBF")
        label(560,1105,f"KIỂM   {test} PHIÊN",36,"F5B87F")
    if roles:
        for i, (role, title) in enumerate((("train", "LUYỆN"), ("gap", "CHỪA"), ("test", "KIỂM"))):
            x = 80 + 292*i
            rect(x,1110,40,34,role_colors[role])
            label(x+55,1108,title,33,"E8EEE9")
    if not illustration:
        rect(80,1320,8,218,"82D7B7")
        label(118,1320,scene["caption"],47,width=32,bold=True,start=.3)
        footer = ("XEM TRƯỚC · CHỜ BẢN QUAY" if scene.get("preview") else
                  "CẦN BỔ SUNG TƯ LIỆU" if scene["needs_pickup"] else "BÀI TẬP MINH HỌA")
        label(80,1700,footer,31,"B6C9C6")
        rect(80,1770,int(920*index/count),5,"86D7B8")
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 2
ScaledBorderAndShadow: yes
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{FONT},48,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    return header + "\n".join(events) + "\n"


def illustration_png(title, visual, brand, target):
    scene = {"seconds": 3, "title": title, "visual": visual, "illustration": True}
    artwork = scene_ass(scene, brand, 1, 1)
    with tempfile.TemporaryDirectory(dir=target.parent) as work:
        work = Path(work)
        (work / "art.ass").write_text(artwork, encoding="utf-8")
        media.ff("-f", "lavfi", "-i", f"color=c=0x10232a:s={W}x{H}:r=30",
                 "-vf", "ass=art.ass", "-ss", "2", "-frames:v", "1",
                 "-c:v", "png", "-threads", "1", "-update", "1", "card.png", cwd=work)
        card = work / "card.png"
        stream = media.stream(card, "video")
        if (stream["width"], stream["height"], stream["codec_name"]) != (W, H, "png"):
            raise ValueError("Unexpected illustration dimensions or format.")
        card.replace(target)


def scene_video(scene, brand, index, total, cache):
    artwork = scene_ass(scene,brand,index,total)
    key = digest([RECIPE,artwork,scene["seconds"]])
    target = cache / (key + ".mp4")
    proof = cache / (key + ".json")
    if target.is_file() and proof.is_file() and media.sha(target) == load_json(proof)["sha256"]:
        return target, True
    with tempfile.TemporaryDirectory(dir=cache) as scratch:
        scratch = Path(scratch)
        (scratch / "art.ass").write_text(artwork,encoding="utf-8")
        # A low-volume original two-note tone marks each new slide. No external audio.
        audio = "aevalsrc=0.036*sin(2*PI*330*t)*exp(-1.8*t)+0.018*sin(2*PI*495*t)*exp(-1.5*t):s=48000"
        media.ff("-f","lavfi","-i",f"color=c=0x10232a:s={W}x{H}:r=30",
                 "-f","lavfi","-i",audio,"-t",scene["seconds"],"-vf","ass=art.ass",
                 "-af","afade=t=in:d=0.05","-c:v","libx264","-threads","3","-preset","veryfast",
                 "-crf","21","-pix_fmt","yuv420p","-c:a","aac","-ar","48000","-ac","2",
                 "-movflags","+faststart","part.mp4",cwd=scratch)
        encoded = scratch / "part.mp4"
        media.verify_av(encoded,expected=scene["seconds"],decode=False)
        encoded.replace(target)
        atomic_json(proof,{"sha256":media.sha(target)})
    return target, False


def validate_package(folder, row):
    manifest = load_json(folder / "package.json")
    if digest(manifest) != row["manifest_sha"] or manifest.get("artifact_sha256", manifest.get("video_sha256")) != row["sha"]:
        raise ValueError("Release manifest changed. Review the version again.")
    for name, expected in manifest["files"].items():
        if name not in ("video.mp4","thumbnail.jpg","captions.srt","post-copy.json","qa.json","storyboard.json",
                        "post.txt","design.jpg","design.png"):
            raise ValueError("Unexpected package member.")
        file = folder / name
        if not file.is_file() or media.sha(file) != expected:
            raise ValueError("Changed or missing package member: " + name)
    return manifest


def render(store, cid, rid, interrupt_after=None, *, wait=False):
    folder = store.folder(cid,rid)
    cache = store.folder(cid) / "scene-cache"
    cache.mkdir(parents=True,exist_ok=True)
    start = time.monotonic()
    with render_lock(cache, wait=wait):
        row = store.release(cid,rid)
        spec = json.loads(row["spec"])
        if row["sha"]:
            return validate_package(folder,row)
        with store.tx():
            store.db.execute("UPDATE release SET state='RENDERING',updated=? WHERE campaign=? AND id=?",(utc(),cid,rid))
            store.event(cid,"render.started",{"release":rid})
        reused = 0
        parts = []
        try:
            for index, scene in enumerate(spec["scenes"],1):
                part, hit = scene_video(scene,spec["brand"],index,len(spec["scenes"]),cache)
                parts.append(part)
                reused += int(hit)
                with store.tx():
                    store.event(cid,"scene.reused" if hit else "scene.rendered",{"release":rid,"scene":scene["id"]})
                if interrupt_after is not None and index == interrupt_after:
                    raise InterruptedError("Simulated worker interruption after durable scene checkpoint.")
            duration = spec["scenes"][-1]["end"]
            with tempfile.TemporaryDirectory(dir=folder) as scratch:
                scratch = Path(scratch)
                # Paths use only controlled hex names; the concat list stays next to its inputs.
                listing = cache / "concat.txt"
                listing.write_text("".join("file '"+p.name+"'\n" for p in parts),encoding="ascii")
                output = scratch / "video.mp4"
                media.ff("-f","concat","-safe","1","-i",listing,"-c:v","copy","-af","aresample=async=1:first_pts=0",
                         "-t",duration,"-c:a","aac","-ar","48000","-movflags","+faststart",output)
                qc = media.verify_av(output,expected=duration)
                media.ff("-ss","0.9","-i",output,"-frames:v","1","-q:v","3",scratch/"thumbnail.jpg")
                srt = "\n\n".join(f"{i}\n{stamp(s['start'],True)} --> {stamp(s['end'],True)}\n{s['caption']}"
                                  for i,s in enumerate(spec["scenes"],1))
                (scratch/"captions.srt").write_text(srt+"\n",encoding="utf-8")
                atomic_json(scratch/"post-copy.json",spec["post_copy"])
                atomic_json(scratch/"storyboard.json",spec)
                pickups = [{"scene":s["id"],"at":s["start"],"needs":s["needs_pickup"]} for s in spec["scenes"] if s["needs_pickup"]]
                atomic_json(scratch/"qa.json",{"technical":qc,"profile":"1080x1920 / H.264 / AAC / 30 fps",
                    "audio":"Original quiet chapter cues. Caption-led lesson without narration.",
                    "rights":"Original programmatic visuals and synthesized sound. Citations are listed in the storyboard.",
                    "manual_review":"NEEDS_REVIEW","pickups":pickups,"evidence":spec["sources"]})
                files = {p.name:media.sha(p) for p in scratch.iterdir() if p.is_file()}
                manifest = {"campaign":cid,"version":rid,"creative":spec["creative"],"video_sha256":qc["sha256"],
                            "duration":duration,"files":files,"pickups":pickups}
                for name in files:
                    (scratch/name).replace(folder/name)
                atomic_json(folder/"package.json",manifest)
            with store.tx():
                store.db.execute("UPDATE release SET state='NEEDS_REVIEW',sha=?,manifest_sha=?,updated=? WHERE campaign=? AND id=?",
                                 (qc["sha256"],digest(manifest),utc(),cid,rid))
                cost = store.db.execute("INSERT INTO cost(campaign,operation,estimate_vnd,reserved_vnd,actual_vnd,seconds,at) VALUES(?,?,?,?,?,?,?)",
                                 (cid,"render_local_external_fee",0,0,0,round(time.monotonic()-start,3),utc()))
                store.event(cid,"render.completed",{"release":rid,"cached_scenes":reused,"total":len(parts),
                                                    "cost_entry":cost.lastrowid})
            return manifest
        except BaseException as exc:
            with store.tx():
                store.db.execute("UPDATE release SET state='INTERRUPTED',updated=? WHERE campaign=? AND id=?",(utc(),cid,rid))
                store.event(cid,"render.interrupted",{"release":rid,"reason":type(exc).__name__,"complete_scenes":len(parts)})
            raise
