"""Render a local MoneyPrinterTurbo job and register its exact master with AMOS."""
from pathlib import Path
import shutil
import subprocess
import sys
import time

from creator_editor import caption_cues
from engine import media
from .native import store_master
from .production import render_lock, validate_package
from .store import atomic_json, digest, identifier, load_json, utc


ADAPTER = Path(__file__).resolve().parents[2] / "talking-head-qc/tools/moneyprinter.py"
INPUTS = ("video", "audio", "script", "brief", "captions")


def produce(store, cid, inputs, repo, uv=None):
    settings = load_json(inputs)
    allowed = {*INPUTS, "title", "creative_id", "aspect", "qc_platform", "rights_id", "visual_evidence_id", "source_ids"}
    required = {*INPUTS, "title", "creative_id"}
    if not isinstance(settings, dict) or not required <= settings.keys() or settings.keys() - allowed:
        raise ValueError("Supply only local media paths and documented creative metadata.")
    if any(not isinstance(settings[key], str) or not settings[key].strip() for key in required):
        raise ValueError("Supply nonempty text for the creative ID, title and local input paths.")
    creative = identifier(settings["creative_id"])
    title = settings["title"]
    aspect = settings.get("aspect", "9:16")
    platform = settings.get("qc_platform", "tiktok" if aspect == "9:16" else "youtube")
    if platform not in ("youtube", "shorts", "tiktok", "facebook", "instagram", "custom"):
        raise ValueError("Select a supported delivery QC platform.")
    if not isinstance(title, str) or not title.strip() or len(title) > 160 or aspect not in ("9:16", "16:9"):
        raise ValueError("Choose a title of 1–160 characters and a supported video aspect.")
    brief = store.campaign(cid)
    refs = settings.get("source_ids", [])
    if not isinstance(refs, list) or any(r not in [s["id"] for s in brief["sources"]] for r in refs):
        raise ValueError("Each source ID must identify evidence in the campaign brief.")
    if any(not brief.get("post_copy", {}).get(d.partition(":")[0]) for d in brief["destinations"]):
        raise ValueError("The campaign needs posting copy for each target.")
    paths = {k: (inputs.parent / settings[k]).resolve(strict=True) for k in INPUTS}
    if any(not p.is_file() for p in paths.values()):
        raise ValueError("Each input must be a local file.")
    repo = repo.resolve(strict=True)
    cli = repo / "cli.py"
    if not cli.is_file():
        raise ValueError("Select an installed MoneyPrinterTurbo checkout containing cli.py.")
    identity = {"inputs": {k: media.sha(p) for k, p in paths.items()}, "qc_platform":platform,
                "options": {k:v for k,v in settings.items() if k not in INPUTS},
                "adapter_sha256":media.sha(ADAPTER), "cli_sha256":media.sha(cli)}
    job = digest(identity)
    work = store.folder(cid) / "autovideo" / job
    with render_lock(work):
        saved = work / "release.json"
        if saved.is_file():
            result = load_json(saved)
            release = store.release(cid, result["version"])
            validate_package(store.folder(cid, result["version"]), release)
            return {**result, "review_state": release["state"]}
        # Freeze the actual bytes passed to the renderer before spending compute.
        for key, path in paths.items():
            target = work / (key + path.suffix.lower())
            if not target.exists() or media.sha(target) != identity["inputs"][key]:
                shutil.copyfile(path, target)
            if media.sha(target) != identity["inputs"][key]:
                raise ValueError("Input changed during snapshot: " + key)
            paths[key] = target
        for key, stream in (("video","v:0"),("audio","a:0")):
            fields = "width,height" if key == "video" else "index"
            try:
                info = subprocess.run(["ffprobe","-v","error","-protocol_whitelist","file,pipe",
                                       "-format_whitelist","mov,matroska,webm,wav,mp3,aac,flac,ogg,avi,mpegts",
                                       "-select_streams",stream,"-show_entries","stream="+fields,"-of","csv=p=0",
                                       str(paths[key])],capture_output=True,timeout=60)
            except subprocess.TimeoutExpired as exc:
                raise ValueError("Timed out while probing the supplied " + key + " file.") from exc
            if info.returncode or not info.stdout.strip():
                raise ValueError("Supply a standalone local " + key + " file containing the expected stream.")
            if key == "video" and min(map(int, info.stdout.splitlines()[0].strip().rstrip(b",").split(b","))) < 480:
                raise ValueError("MoneyPrinterTurbo requires footage at least 480 pixels on each side.")
        if not paths["script"].read_text(encoding="utf-8-sig").strip():
            raise ValueError("A prepared narration script is required.")
        captions = paths["captions"].read_bytes()
        srt = captions.decode("utf-8-sig")
        cues = caption_cues(srt)
        if not cues or len(cues) != srt.count("-->"):
            raise ValueError("Supply readable timed SRT captions.")
        atomic_json(work/"request.json", identity)
        start = time.monotonic()
        # An interrupted render gets a fresh attempt. A completed QC receipt is recoverable.
        previous = sorted(work.glob("attempt-*/integration-result.json"), key=lambda p:p.stat().st_mtime_ns, reverse=True)
        finished = None
        for receipt in previous:
            if not (receipt.parent / "qc.json").is_file():
                continue
            try:
                complete = load_json(receipt).get("qc_report")
            except ValueError:
                continue
            if complete:
                finished = receipt
                break
        if finished:
            attempt = finished.parent
        else:
            attempt = work / ("attempt-" + str(time.time_ns()))
            args = [sys.executable, str(ADAPTER), "--repo", str(repo), "--out", str(attempt),
                    "--beat", creative, "--platform", platform, "--aspect", aspect, "--language", "vi"]
            if uv:
                args.extend(["--uv", str(uv.resolve(strict=True))])
            packaged_checker = ADAPTER.parents[2] / "third_party/ffmpeg-skill"
            if (packaged_checker / "scripts/check.py").is_file():
                args.extend(["--qc-skill-root", str(packaged_checker)])
            for k,p in paths.items():
                args.extend(["--"+k,str(p)])
            with (work/"adapter.log").open("a", encoding="utf-8") as log:
                run = subprocess.run(args, stdout=log, stderr=subprocess.STDOUT)
            if not (attempt/"integration-result.json").is_file() or not (attempt/"qc.json").is_file():
                raise ValueError(f"MoneyPrinterTurbo ended before QC (exit {run.returncode}). See {work/'adapter.log'}")
        report = load_json(attempt/"integration-result.json")
        master = attempt/"edit.mp4"
        if report.get("status") not in {"READY","NEEDS_REVIEW","REVISE","BLOCKED"} or not report.get("qc_report"):
            raise ValueError("Missing final MoneyPrinterTurbo quality receipt.")
        sha = media.sha(master)
        if sha != report["master_sha256"]:
            raise ValueError("MoneyPrinterTurbo master differs from its receipt.")
        if load_json(attempt/"qc.json").get("status") != report["status"]:
            raise ValueError("Renderer and QC receipts disagree.")
        stream = media.stream(master, "video")
        dimensions = (1080, 1920) if aspect == "9:16" else (1920, 1080)
        if (stream["width"], stream["height"]) != dimensions:
            raise ValueError("Rendered frame size differs from the requested aspect.")
        spec = {"recipe":"moneyprinter-local-v1","creative":creative,"topic":brief["topic"],"brand":brief["brand"],
                "angle":{"hook":title},"source_ids":refs,"scenes":cues,"post_copy":brief["post_copy"],
                "destinations":brief["destinations"],"source":{"job":job,"task_id":report["task_id"],"mp4_sha256":sha,
                "captions":identity["inputs"]["captions"]},"review_note":"Check the recorded voice, captions, visuals and usage rights."}
        for key in ("rights_id","visual_evidence_id"):
            if key in settings:
                spec[key]=settings[key]
        rid = store_master(store,cid,spec,master,sha,captions,report["status"],"MoneyPrinterTurbo local",
                           "autovideo.mpt_imported",{"job":job,"task_id":report["task_id"]})
        result = {"version":rid,"artifact":str(store.folder(cid,rid)/"video.mp4"),"sha256":sha,
                  "review_state":"NEEDS_REVIEW","renderer_qc":report["status"],"job":job,
                  "qc_report":str(attempt/"qc.json")}
        with store.tx():
            operation = "mpt_local:" + job
            if not store.db.execute("SELECT 1 FROM cost WHERE campaign=? AND operation=?", (cid,operation)).fetchone():
                store.db.execute("INSERT INTO cost(campaign,operation,estimate_vnd,reserved_vnd,actual_vnd,seconds,at) VALUES(?,?,?,?,?,?,?)",
                                 (cid,operation,0,0,0,round(time.monotonic()-start,3),utc()))
        atomic_json(saved,result)
        return result
