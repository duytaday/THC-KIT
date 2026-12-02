"""Review the source capture and rendered result for one frozen presenter scene."""
import json
from pathlib import Path
import re
import tempfile

from creator_editor import caption_cues
from engine import media
from .autocheck_rules import narration_tokens, requires_demo
from .production import validate_package
from .store import atomic_json, digest, load_json


STAGES = ("control", "action", "result")
SAMPLES = (*STAGES, "result_hold")
REVIEW_INSTRUCTIONS = (
    "Watch the named master range at 1× and compare it with the original capture. "
    "Describe the readable control, the actual action and the visible result, including the hold. "
    "Use FAILED if a stage is missing or obscured. The paired frames are navigation aids."
)


def cue_id(cue):
    return digest([cue["start"], cue["end"], cue["text"]])


def scene_cues(shots, cues):
    """Align complete scene utterances in order and omit cues shared across scenes."""
    expected = narration_tokens(shots, "say")
    actual = narration_tokens(cues, "text")
    if [token for token, _, _ in actual] != [token for token, _, _ in expected]:
        return {}
    spans = {}
    for (_, shot, _), (_, first, last) in zip(expected, actual):
        start, _ = spans.get(shot, (first, last))
        spans[shot] = (start, last)
    windows = {}
    ordered = list(spans.items())
    for position, (shot, (first, last)) in enumerate(ordered):
        if position and ordered[position-1][1][1] >= first:
            continue
        if position+1 < len(ordered) and ordered[position+1][1][0] <= last:
            continue
        windows[shots[shot]["scene"]] = cues[first:last+1]
    return windows


def playback_file(root, path):
    path = (root / path).resolve(strict=True)
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError("The THC evidence must live in the selected workspace.")
    return path


def prepare(store, cid, version, workspace, scene):
    from .autocheck import presenter_binding

    row = store.release(cid, version)
    folder = store.folder(cid, version)
    spec = json.loads(row["spec"])
    if spec["recipe"] != "thc-existing-master" or not spec.get("weekly_slot"):
        raise ValueError("Select an adopted THC presenter master.")
    manifest = validate_package(folder, row)
    binding, shots = presenter_binding(store, cid, spec, manifest)
    shot = next((s for s in shots if s["scene"] == scene and requires_demo(s)), None)
    if not shot:
        raise ValueError("Select a demo scene in the approved script.")

    root = Path(workspace).resolve(strict=True)
    state = load_json(playback_file(root, "workspace.json"))
    export = next((e for e in state["exports"] if e["id"] == spec["source"]["export"]), None)
    if (not export or export["sha256"] != row["sha"] or export["revision"] != spec["source"]["revision"]):
        raise ValueError("THC workspace does not contain the exact adopted master.")
    export_dir = root / export["folder"]
    bundle = load_json(playback_file(root, export_dir / "qc.json"))["bundle"]
    project = playback_file(root, export_dir / "render-project.json")
    profile_file = playback_file(root, export_dir / "acceptance-profile.json")
    if (bundle.get("edit.mp4") != row["sha"] or bundle.get("captions.srt") != binding["captions_sha256"]
            or media.sha(project) != bundle.get(project.name) or media.sha(profile_file) != bundle.get(profile_file.name)):
        raise ValueError("The frozen THC scene evidence has changed.")
    recipe = load_json(project)
    if recipe["source_sha256"] != spec["source"]["recording_sha256"]:
        raise ValueError("The render recipe belongs to another recording.")
    plan = recipe["plan"]
    scene_plan = next((s for s in plan.get("motion_specs", []) if s["id"] == "series-" + scene
                       and s["context"]["request"] == "demo"), None)
    if not scene_plan:
        raise ValueError("This export has no bound demo for that scene. Supply the pickup in THC.")
    matches = [(index, clip) for index, clip in enumerate(plan["proof"]) if clip.get("anchors")
               and abs(clip["start"]-scene_plan["source_start"]) < .001
               and abs(clip["end"]-scene_plan["source_end"]) < .001]
    if len(matches) != 1:
        raise ValueError("Expected one source capture with anchors for this exact demo scene.")
    index, clip = matches[0]
    demo = next((d for d in load_json(profile_file)["demonstrations"] if d["id"] == f"cutaway-{index}"), None)
    capture = playback_file(root, clip["file"])
    capture_sha = media.sha(capture)
    asset = next((a for a in state["assets"].values() if root / a["path"] == capture), None)
    if (not demo or demo["source_sha256"] != capture_sha or capture_sha == recipe["source_sha256"]
            or not asset or asset.get("kind") != "reference" or asset.get("source_role") == "style_reference"
            or asset.get("media_is_reusable_proof") is False or asset.get("data_class") not in (None, "real_screen")
            or not asset.get("series_rights", {}).get("output")):
        raise ValueError("The exact authorized screen capture is required.")
    scope = "fixture" if asset.get("technical_fixture") or state["assets"][export["job"]].get("technical_fixture") else "capture"
    if scope == "fixture" and store.campaign(cid).get("kind") != "TEST_BRIEF":
        raise ValueError("Technical fixtures are available for test campaigns only.")

    start, end = demo["master_range"]
    source_start, source_end = demo["source_range"]
    proof = clip["anchors"]
    hold_sample = min(proof["result"]+.7, source_end-1/30)
    times = [proof["target"], proof["contact"], proof["result"], hold_sample]
    if not (0 <= start < end <= manifest["duration"] + .001
            and abs((end-start)-(source_end-source_start)) < .001
            and source_start <= times[0] < times[1] < times[2] < times[3]
            and source_end - times[2] >= .7 - .001):
        raise ValueError("Retain separate target, action and result frames with a readable result hold.")

    cues = caption_cues((folder/"captions.srt").read_text(encoding="utf-8-sig"))
    assigned = scene_cues(shots, cues).get(scene)
    visible = [c for c in cues if c["start"] < end-.001 and c["end"] > start+.001]
    if (not assigned or assigned != visible
            or assigned[0]["start"] < start-.035 or assigned[-1]["end"] > end+.035):
        raise ValueError("The rendered caption range must match this exact spoken scene.")

    review = dict(
        version=version, sha256=row["sha"], manifest_sha256=row["manifest_sha"], scene=scene,
        scope=scope, claim=shot["say"], action=clip["demonstrates"], capture_sha256=capture_sha,
        master_range=[round(start,3),round(end,3)], cues=[cue_id(c) for c in assigned], samples={},
    )
    master = folder / "video.mp4"
    with tempfile.TemporaryDirectory(dir=folder) as scratch:
        tmp = Path(scratch)
        for stage, source_at in zip(SAMPLES, times):
            master_at = round(start + source_at - source_start, 6)
            sample = dict(source_at=source_at, master_at=master_at, files={})
            for name, path, at in (("source", capture, source_at), ("master", master, master_at)):
                filename = f"{stage}-{name}.png"
                frame = tmp / filename
                media.ff("-ss", str(at), "-i", path, "-map", "0:v:0", "-frames:v", "1", "-c:v", "png", frame)
                sample["files"][filename] = media.sha(frame)
            review["samples"][stage] = sample
        if media.sha(master) != row["sha"] or media.sha(capture) != capture_sha:
            raise ValueError("One of the videos changed while preparing review.")
        request_sha = digest(review)
        out = folder / "demo-review" / request_sha
        with store.tx():
            out.mkdir(parents=True, exist_ok=True)
            for frame in tmp.iterdir():
                frame.replace(out/frame.name)
            atomic_json(out/"request.json", review)
            if not prepared(store, cid, version, request_sha):
                store.event(cid,"presenter.demo_prepared", {
                    "version":version, "scene":scene, "request_sha256":request_sha,
                })
    return dict(request_sha256=request_sha, request=str(out/"request.json"), instructions=REVIEW_INSTRUCTIONS,
                master=str(master),
                capture=str(capture), **review)


def prepared(store, cid, version, request_sha):
    return store.db.execute(
        "SELECT 1 FROM event WHERE campaign=? AND kind='presenter.demo_prepared' "
        "AND json_extract(payload,'$.version')=? AND json_extract(payload,'$.request_sha256')=?",
        (cid, version, request_sha),
    ).fetchone()


def record(store, cid, version, scene, submission):
    if (not isinstance(submission, dict)
            or set(submission) != {"request_sha256", "reviewer", "reviewer_kind", "observations"}
            or not isinstance(submission["request_sha256"], str)
            or not re.fullmatch("[0-9a-f]{64}", submission["request_sha256"])
            or not isinstance(submission["reviewer"], str) or not 0 < len(submission["reviewer"].strip()) <= 120):
        raise ValueError("Supply the request SHA, reviewer and observations.")
    folder = store.folder(cid, version)
    path = folder / "demo-review" / submission["request_sha256"]
    observations = submission["observations"]
    reviewer_kind = submission["reviewer_kind"]
    with store.tx():
        if not prepared(store, cid, version, submission["request_sha256"]):
            raise ValueError("Prepare the scene review in this workspace before importing observations.")
        review = load_json(path/"request.json")
        row = store.release(cid, version)
        validate_package(folder, row)
        if (digest(review) != submission["request_sha256"] or review["version"] != version
                or review["scene"] != scene or review["sha256"] != row["sha"]
                or review["manifest_sha256"] != row["manifest_sha"]):
            raise ValueError("The review request belongs to a different scene or master.")
        if (reviewer_kind not in (("fixture",) if review["scope"] == "fixture" else ("human", "agent"))
                or not isinstance(observations, dict) or set(observations) != set(STAGES)
                or any(not isinstance(item, dict) or set(item) != {"result", "note"}
                       or item["result"] not in ("VISIBLE", "FAILED")
                       or not isinstance(item["note"], str) or not 0 < len(item["note"].strip()) <= 1000
                       for item in observations.values())):
            raise ValueError("Record a visible or failed observation and a note for each stage.")
        for sample in review["samples"].values():
            for file, sha in sample["files"].items():
                if media.sha(path/file) != sha:
                    raise ValueError("A paired scene frame has changed.")
        evidence = {**submission, **{k:review[k] for k in
                    ("version","scene","scope","sha256","manifest_sha256","capture_sha256","cues")},
                    "verdict":"PASS" if all(item["result"] == "VISIBLE" for item in observations.values()) else "REWORK"}
        current = latest(store, cid, row).get(scene)
        if current and {k:v for k,v in current.items() if k != "receipt"} == evidence:
            return current
        store.event(cid,"presenter.demo_checked", evidence)
        return latest(store, cid, row)[scene]


def latest(store, cid, row):
    result = {}
    for saved in store.db.execute(
        "SELECT seq,payload FROM event WHERE campaign=? AND kind='presenter.demo_checked' "
        "AND json_extract(payload,'$.version')=? ORDER BY seq DESC", (cid, row["id"]),
    ):
        evidence = json.loads(saved["payload"])
        if evidence["sha256"] == row["sha"] and evidence["manifest_sha256"] == row["manifest_sha"]:
            result.setdefault(evidence["scene"], {**evidence, "receipt":saved["seq"]})
    return result
