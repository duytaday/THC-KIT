"""Produce review drafts from one finished body and two operator-supplied endings."""
from pathlib import Path
from tempfile import TemporaryDirectory

from creator_editor import caption_cues
from engine import media
from engine.edit import FPS, srt_time

from .autocheck_rules import spoken_key
from .experiments import cta_media, cta_proposal_id, verify_cta_pair
from .planning import required_text
from .production import render_lock
from .store import atomic_json, atomic_text, digest, load_json


RECIPE = "thc-cta-splice-v1"
LEAD_FRAMES = 4
SAMPLES_PER_FRAME = 1600
MEDIA_KEYS = {"mp4", "mp4_sha256", "srt", "srt_sha256"}


def _captions(path, seconds):
    raw = path.read_text(encoding="utf-8-sig")
    cues = caption_cues(raw)
    if (not cues or len(cues) != raw.count("-->") or cues[-1]["end"] > seconds + .0005
            or any(left["end"] > right["start"] for left, right in zip(cues, cues[1:]))):
        raise ValueError("Use ordered, nonoverlapping SRT cues on the source MP4 clock.")
    return cues


def _splice(source, tail, target, cut, tail_frames, layout):
    body_samples = cut * SAMPLES_PER_FRAME
    tail_samples = tail_frames * SAMPLES_PER_FRAME
    lead_samples = LEAD_FRAMES * SAMPLES_PER_FRAME
    filters = [
        f"[0:v:0]trim=end_frame={cut},setsar=1,setpts=N/({FPS}*TB)[bodyV]",
        f"[1:v:0]tpad=start={LEAD_FRAMES}:start_mode=clone,setsar=1,setpts=N/({FPS}*TB)[tailV]",
        "[bodyV][tailV]concat=n=2:v=1:a=0[v]",
        f"[0:a:0]atrim=end_sample={body_samples},apad=whole_len={body_samples},asetpts=N/SR/TB[bodyA]",
        f"[1:a:0]aformat=channel_layouts={layout},atrim=end_sample={tail_samples},"
        f"apad=whole_len={tail_samples},adelay={lead_samples}S:all=1,asetpts=N/SR/TB[tailA]",
        "[bodyA][tailA]concat=n=2:v=0:a=1[a]",
    ]
    # Disable video look-ahead and make the join independent of the closing picture.
    media.ff("-i", source, "-i", tail, "-filter_complex", ";".join(filters), "-map", "[v]", "-map", "[a]",
             "-c:v", "libx264", "-preset", "veryfast", "-tune", "zerolatency", "-bf", "0", "-sc_threshold", "0",
             "-force_key_frames", f"{cut / FPS:.8f}", "-r", FPS, "-pix_fmt", "yuv420p",
             "-c:a", "aac", "-ar", 48000, "-b:a", "192k", "-movflags", "+faststart", target)


def _caption_text(cues):
    return "".join(f"{i}\n{srt_time(left)} --> {srt_time(right)}\n{text}\n\n"
                   for i, (left, right, text) in enumerate(cues, 1))


def _check_inputs(request, root, proposal_id):
    if (not isinstance(request, dict) or set(request) != {"proposal_id", "cta_start_frame", "body", "endings"}
            or request["proposal_id"] != proposal_id or type(request["cta_start_frame"]) is not int
            or request["cta_start_frame"] < 1 or not isinstance(request["endings"], dict)
            or set(request["endings"]) != {"A", "B"}):
        raise ValueError("Pin the proposal, the cut frame, the source body and both endings.")
    for entry, keys in [(request["body"], MEDIA_KEYS),
                        *((item, MEDIA_KEYS | {"cta_line"}) for item in request["endings"].values())]:
        if not isinstance(entry, dict) or set(entry) != keys:
            raise ValueError("Provide the source MP4 and SRT with their SHA-256. Each ending also needs its CTA line.")
    return cta_media(request["body"], root), {arm: cta_media(request["endings"][arm], root) for arm in ("A", "B")}


def render(proposal, request, root, workspace):
    proposal_id = cta_proposal_id(proposal)
    (source, subtitles), endings = _check_inputs(request, root, proposal_id)
    job = "cta-build-" + digest({"recipe": RECIPE, "request": request})[:20]
    folder = workspace.resolve() / job
    final = folder / "drafts"
    receipt_path = final / "render.json"
    with render_lock(folder):
        if final.exists():
            receipt = load_json(receipt_path)
            report = receipt["report"]
            report_id = "cta-pair-" + digest({key: value for key, value in report.items() if key != "id"})[:20]
            if (receipt["job"] != job or receipt["recipe"] != RECIPE or receipt["request_sha256"] != digest(request)
                    or report["id"] != report_id or report["status"] != "NEEDS_REVIEW"):
                raise ValueError("Stored CTA render does not match this request.")
            if media.sha(final / "pair.json") != receipt["pair_sha256"]:
                raise ValueError("Saved CTA pair manifest changed.")
            for arm in ("A", "B"):
                entry = report["arms"][arm]
                actual = cta_media(entry, final)
                if actual != tuple(final / f"{arm}.{ext}" for ext in ("mp4", "srt")):
                    raise ValueError("Saved CTA draft points outside its render.")
            return {"file": str(receipt_path), "reused": True, **receipt}

        cut = request["cta_start_frame"]
        base = media.verify_av(source, decode=False)
        if cut > base["frames"]:
            raise ValueError("The CTA cut frame falls beyond the original video.")
        layout = media.stream(source, "audio")["channel_layout"]
        if layout not in {"mono", "stereo"}:
            raise ValueError("Prepare a mono or stereo programme mix for the source body.")
        body = _captions(subtitles, base["video_s"])
        at = cut / FPS
        if any(cue["start"] < at - .0005 and cue["end"] > at + .0005 for cue in body):
            raise ValueError("Move the CTA cut to a clean break between spoken captions.")
        common = [(cue["start"], cue["end"], cue["text"]) for cue in body if cue["start"] < at - .0005]
        ending_cues = {}
        lengths = set()
        for arm, (tail, srt) in endings.items():
            meta = media.verify_av(tail, decode=False)
            lengths.add(meta["frames"])
            cues = _captions(srt, meta["video_s"])
            line = required_text(request["endings"][arm], "cta_line", 190)
            if not spoken_key(line) or spoken_key(" ".join(c["text"] for c in cues)) != spoken_key(line):
                raise ValueError(f"Closing SRT differs from the submitted CTA line for {arm}.")
            ending_cues[arm] = (line, cues)
        if len(lengths) != 1:
            raise ValueError("Prepare equal-length CTA endings so both full videos have the same duration.")
        if spoken_key(ending_cues["A"][0]) == spoken_key(ending_cues["B"][0]):
            raise ValueError("Use two different closing lines.")
        frames = lengths.pop()

        with TemporaryDirectory(dir=folder) as scratch:
            stage = Path(scratch)
            pair = {"proposal_id": proposal_id, "cta_start_frame": cut, "arms": {}}
            offset = (cut + LEAD_FRAMES) / FPS
            for arm, (tail, _) in endings.items():
                line, cues = ending_cues[arm]
                mp4, srt = stage / f"{arm}.mp4", stage / f"{arm}.srt"
                _splice(source, tail, mp4, cut, frames, layout)
                atomic_text(srt, _caption_text(common + [(offset + cue["start"], offset + cue["end"], cue["text"])
                                                          for cue in cues]))
                pair["arms"][arm] = {"mp4": mp4.name, "mp4_sha256": media.sha(mp4), "srt": srt.name,
                                     "srt_sha256": media.sha(srt), "cta_line": line}
            _check_inputs(request, root, proposal_id)
            report = verify_cta_pair(proposal, pair, stage)
            if report["status"] != "NEEDS_REVIEW":
                failed = ", ".join(k for k, ok in report["checks"].items() if not ok)
                raise ValueError("CTA render changed a fixed element or produced an identical ending: " + failed)
            atomic_json(stage / "pair.json", pair)
            body_sha = media.sha(source)
            if body_sha != request["body"]["mp4_sha256"]:
                raise ValueError("Source body changed while rendering.")
            for arm, entry in report["arms"].items():
                entry.update(mp4=str(final / f"{arm}.mp4"), srt=str(final / f"{arm}.srt"))
            report.pop("id")
            report["id"] = "cta-pair-" + digest(report)[:20]
            receipt = {"job": job, "recipe": RECIPE, "request_sha256": digest(request), "body_sha256": body_sha,
                       "transition_frames": LEAD_FRAMES, "pair_sha256": media.sha(stage / "pair.json"),
                       "pair": str(final / "pair.json"), "report": report}
            atomic_json(stage / "render.json", receipt)
            stage.rename(final)
        return {"file": str(receipt_path), "reused": False, **receipt}
