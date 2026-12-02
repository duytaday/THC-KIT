"""Bind an approved presenter slot to a resumable native THC edit."""
import hashlib
import json
import os
from pathlib import Path
import re
import time
from types import SimpleNamespace
import uuid

from creator_editor import caption_cues
from engine import media
import headless
import series_library
from series_studio import has_spoken_cta
from workspace_session import BusyWorkspace, Session, remote

from . import native, presenters, production
from . import autocheck_rules as rules
from .autocheck_rules import spoken_key
from .store import Store, atomic_json, atomic_text, digest, json_text, load_json, utc


FORMAT = "amos-presenter-edit/1"
FRAME = 1 / 30
PRESET_ALIASES = {"finance style 2": {"finance style 2 · demo safe"}}
COMPONENT_ROLES = {"screen_recording", "broll", "image", "logo", "music"}


def fit_timing(packet, srt, seconds):
    cues = caption_cues(srt)
    if not cues or len(cues) != srt.count("-->") or any(not spoken_key(c["text"]) for c in cues):
        raise ValueError("Supply a timed SRT with every cue readable.")
    previous = 0
    for cue in cues:
        if not previous <= cue["start"] < cue["end"] <= seconds + FRAME:
            raise ValueError(f"Caption cue {cue['index']+1} overlaps or leaves the accepted recording.")
        previous = cue["end"]

    shots = presenters.spoken_shots(packet)

    tokens = rules.narration_tokens(cues, "text")
    offset = 0
    next_cue = 0
    beats = []
    for i, shot in enumerate(shots):
        expected = [word for word, _, _ in rules.narration_tokens([shot], "say")]
        actual = tokens[offset:offset+len(expected)]
        if not actual:
            raise ValueError("Caption timing is missing for approved scene " + shot["scene"] + ".")
        before, end_cue = actual[0][1], actual[-1][2] + 1
        if before != next_cue or [word for word, _, _ in actual] != expected:
            raise ValueError(f"Caption cue {before+1} does not match approved scene {shot['scene']}. "
                             "Correct the transcript or have the changed script reviewed first.")
        offset += len(actual)
        next_cue = end_cue
        start, end = cues[before]["start"], min(cues[end_cue-1]["end"], seconds)
        if end - start < 1:
            raise ValueError("This THC editor needs a timed scene of at least one second: " + shot["scene"])

        demo = rules.requires_demo(shot)
        spoken_range = [start, end]
        role = "explain"
        if demo:
            role = "demo"
        elif i == 0 and start < 3:
            # The opening audition is bound to the first three output seconds.
            # Keep the actual spoken start separately for evidence and captions.
            start, end, role = 0, min(end, 3), "hook"
        elif shot["visual"] == "cta" and has_spoken_cta(shot["say"]):
            role = "cta"
        beats.append(dict(id=shot["scene"], title=shot["title"], quote=shot["say"],
                          start=start, end=end, role=role, requires_proof=demo,
                          intended_visual=shot["visual"], source_ids=shot["sources"],
                          spoken_source_range=spoken_range, srt_cue_range=[before+1, end_cue]))
    if offset < len(tokens) or next_cue < len(cues):
        extra = tokens[offset][1] if offset < len(tokens) else next_cue
        raise ValueError(f"Caption cue {extra+1} contains speech outside the approved script.")
    return beats


def preset_path(requested, path, expected_sha):
    if media.sha(path) != expected_sha:
        raise ValueError("The selected preset changed before it could be frozen.")
    config = headless.style_config({"preset": str(path)})
    if config["sha256"] != expected_sha:
        raise ValueError("The selected preset changed before it could be frozen.")
    require_preset_name(requested, config["name"])
    return {k:config[k] for k in ("name","version","sha256")}


def require_preset_name(requested, selected):
    approved = requested.casefold().strip()
    if selected.casefold().strip() not in ({approved} | PRESET_ALIASES.get(approved, set())):
        raise ValueError("Choose a THC preset matching this presenter's selected style pack.")


def stage_workspace_preset(store, cid, slot, workspace, style_id, version, expected_sha):
    source = workspace.resolve(strict=True) / "workspace.json"
    snapshot = SimpleNamespace(data=load_json(source))
    styles = series_library.migrate(snapshot)["styles"]
    style = styles.get(style_id)
    if not style:
        raise ValueError("The selected style ID is missing from this THC workspace.")
    saved = next((entry for entry in style["versions"] if entry["version"] == version), None)
    if saved is None:
        raise ValueError("Select a saved THC style version.")
    if expected_sha is not None and saved["sha256"] != expected_sha:
        raise ValueError("The selected workspace style SHA-256 does not match.")
    _, params = series_library.preset(snapshot, style_id, version)
    document = {
        "format": "thc-series-preset/1", "name": style["name"], "version": version, "params": params,
        "locked_fields": saved["locked_fields"], "creator": style["creator"], "series": style["series"],
        "origin_style": {"id": style_id, "version_sha256": saved["sha256"]},
    }
    if saved.get("workflow"):
        document["workflow"] = saved["workflow"]
    payload = json_text(document)
    sha = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    path = presenters.preset_copy_path(store, cid, slot, sha)
    receipt = {"slot": slot, "name": style["name"], "version": version, "preset_sha256": sha,
               "style_id": style_id, "style_sha256": saved["sha256"], "style_workspace": str(source.parent)}
    with store.tx():
        packet = presenters.script(store, cid, slot)
        require_preset_name(packet["profile"]["style_pack"], style["name"])
        if not path.exists():
            atomic_text(path, payload, newline="")
        preset_path(packet["profile"]["style_pack"], path, sha)
        active = presenters.prepared_preset(store, cid, slot)
        if active is None or any(active[key] != value for key, value in receipt.items()):
            store.event(cid, "presenter.preset_prepared", receipt)
    return {**receipt, "preset": str(path), "status": "PRESET_PREPARED"}


def snapshot_inputs(folder, srt, preset):
    incoming = folder/"input"
    incoming.mkdir(exist_ok=True)
    # Put only text and metadata in this directory. THC imports the recording
    # through its normal asset intake from the explicitly declared source.
    captions = incoming/"transcript.srt"
    style = incoming/"preset.json"
    for target, payload in ((captions,srt),(style,preset)):
        expected = hashlib.sha256(payload).hexdigest()
        if target.exists():
            if media.sha(target) != expected:
                raise ValueError("A frozen THC input changed: " + target.name)
        else:
            atomic_text(target, payload.decode("utf-8"), newline="")
            if media.sha(target) != expected:
                raise ValueError("The frozen text input changed on disk: " + target.name)
    request = dict(inputs=str(incoming), out=str(folder/"outputs"),
                   workspace=str(folder/"thc"), preset=str(style),
                   manifest=str(incoming/"thc-manifest.json"), no_remember=True,
                   stock_policy="manifest_only")
    return request, captions


def native_run(request):
    with Session(request["workspace"]) as ws:
        runs = list(ws.data.get("auto_runs",{}).values())
        if not runs:
            return headless.auto_edit(ws,request)
        if len(runs) != 1 or runs[0]["request"] != request:
            raise ValueError("The isolated edit workspace contains a different request.")
        run = runs[0]
        entries = run["episodes"]
        if len(entries) == 1 and entries[0]["status"] in {"NEEDS_REVIEW","QC_FAILED"}:
            row = entries[0]
            export = ws.export(row["export_id"])
            asset = ws.data["assets"][export["job"]]
            source = Path(asset["original_path"])
            if (export["revision"] != ws.data["jobs"][export["job"]]["revision"]
                or media.sha(Path(export["folder"])/"edit.mp4") != export["sha256"]
                or media.sha(Path(row["output_path"])) != export["sha256"]
                or media.sha(source) != row["source_sha256"]
                or asset["source_sha256"] != row["source_sha256"]
                or media.sha(asset["path"]) != row["source_sha256"]):
                raise ValueError("The saved THC export or its source changed. Open it in THC before resuming.")
            return headless.result(ws,run)
        return headless.resume(ws,run["id"])


def checked_components(rows, slot, take_sha, technical_fixture):
    for row in rows:
        name = row["id"]
        if row.get("role") not in COMPONENT_ROLES:
            raise ValueError("Unsupported episode component role: " + name)
        expected = row.get("source_sha256")
        if not isinstance(expected, str) or not re.fullmatch(r"[a-f0-9]{64}", expected):
            raise ValueError("Pin the SHA-256 of component " + name)
        path = Path(row.get("file") or "")
        if not path.is_file() or media.sha(path) != expected:
            raise ValueError("Component file is unavailable or changed: " + name)
        rights = row.get("rights", {})
        evidence = row.get("permission_evidence")
        if (not isinstance(rights, dict)
                or (rights.get("output") is True and (not isinstance(evidence, str) or not evidence.strip()))):
            raise ValueError("Record the output permission evidence for component " + name)
        if row["role"] == "screen_recording":
            if row.get("episodes") != [slot] or expected == take_sha:
                raise ValueError("Bind the separate demo recording to this exact presenter slot: " + name)
            if row.get("technical_fixture") is True and not technical_fixture:
                raise ValueError("A development demo cannot verify a production scene: " + name)
    return rows


def read_components(path, *, expected=None):
    if path is None:
        return []
    catalog = path / "catalog.json" if path.is_dir() else path
    rows = headless.component_catalog(catalog.resolve(strict=True))
    if expected is not None and media.sha(catalog) != expected:
        raise ValueError("The selected illustration catalog changed during intake.")
    return sorted(({k: v for k, v in row.items() if k != "catalog_file"} for row in rows),
                  key=lambda row: row["id"])


def bind_illustrations(components, beats, inputs):
    by_scene = {beat["id"]: beat for beat in beats}
    for row in components:
        if "scene_binding" not in row:
            continue
        binding = row["scene_binding"]
        scene = binding.get("scene") if isinstance(binding, dict) else None
        required = {key: inputs[key] for key in ("campaign", "slot", "script_sha256")}
        if not isinstance(scene, str) or scene not in by_scene or binding != {**required, "scene": scene}:
            raise ValueError("The illustration belongs to a different script or presenter slot: " + row["id"])
        beat = by_scene[scene]
        if (row["role"] != "image" or row.get("media_is_reusable_proof") is not False
                or row.get("episodes") != [inputs["slot"]] or beat["role"] != "explain"
                or beat["intended_visual"] not in presenters.ILLUSTRATION_TYPES or "illustration_component" in beat):
            raise ValueError("Bind a single illustration to a non-demo explanation scene: " + scene)
        beat["illustration_component"] = row["id"]


def prepare_inputs(store, cid, slot, srt_path, style_path, components):
    delivery = presenters.handoff(store,cid,slot)
    recording = delivery.get("recording")
    if not recording:
        raise ValueError("Approve the presenter script and accept its recording first.")
    packet = load_json(delivery["script"])
    if digest(packet) != delivery["script_sha256"]:
        raise ValueError("The saved presenter packet differs from the approved script.")
    take = Path(recording["path"])
    if media.sha(take) != recording["sha256"]:
        raise ValueError("The accepted presenter recording changed.")
    staged = delivery.get("thc_preset")
    if style_path is None:
        if not staged or staged["status"] != "PRESET_PREPARED":
            raise ValueError("Supply --preset or prepare the saved workspace style first.")
        style_path = Path(staged["preset"])
    srt = srt_path.read_bytes()
    style = style_path.read_bytes()
    observed_sha = hashlib.sha256(style).hexdigest()
    if staged and style_path.resolve() == Path(staged["preset"]) and observed_sha != staged["preset_sha256"]:
        raise ValueError("The prepared THC preset changed after it was saved.")
    config = preset_path(packet["profile"]["style_pack"], style_path, observed_sha)
    beats = fit_timing(packet,srt.decode("utf-8-sig"),recording["seconds"])
    inputs = dict(format=FORMAT, campaign=cid, slot=slot, script_sha256=delivery["script_sha256"],
                  recording_sha256=recording["sha256"], transcript_sha256=hashlib.sha256(srt).hexdigest(),
                  preset=config, stock_policy="manifest_only",
                  transcript_basis="provided_srt_matches_approved_text", audio_match="NEEDS_REVIEW",
                  output_profile="9:16", technical_fixture=store.campaign(cid).get("kind")=="TEST_BRIEF")
    if components is None:
        pack = delivery.get("thc_visual_pack")
        components = read_components(presenters.visual_pack_catalog(pack),
                                     expected=pack["catalog_sha256"] if pack else None)
    if components:
        checked_components(components, slot, recording["sha256"], inputs["technical_fixture"])
        bind_illustrations(components, beats, inputs)
        inputs["components_sha256"] = digest(components)
    return inputs, take, beats, srt, style, components


def freeze(folder, inputs, take, beats, srt, style, components):
    job_id = folder.name
    slot = inputs["slot"]
    config = inputs["preset"]
    request, captions = snapshot_inputs(folder,srt,style)
    if preset_path(config["name"], Path(request["preset"]), config["sha256"]) != config:
        raise ValueError("The frozen preset differs from the version read during preparation.")
    request_file = Path(request["manifest"])
    manifest = dict(episodes=[dict(id=slot, recording=str(take), script=str(captions), beats=beats,
                                  expected_source_sha256=inputs["recording_sha256"],
                                  technical_fixture=inputs["technical_fixture"])])
    if components:
        manifest["components"] = components
    if request_file.is_file() and load_json(request_file) != manifest:
        raise ValueError("The frozen scene manifest changed. Preserve the original render evidence.")
    if not request_file.is_file():
        atomic_json(request_file,manifest)
    plan_file = folder/"plan.json"
    plan = dict(job_id=job_id,inputs=inputs,request=request,scenes=beats)
    if plan_file.is_file() and load_json(plan_file) != plan:
        raise ValueError("The frozen presenter edit plan changed.")
    if not plan_file.is_file():
        atomic_json(plan_file,plan)
    return plan


def render(store, folder, plan):
    request = plan["request"]
    inputs = plan["inputs"]
    cid, slot, job_id = inputs["campaign"], inputs["slot"], plan["job_id"]
    components = load_json(Path(request["manifest"])).get("components", [])
    if (digest(components) if components else None) != inputs.get("components_sha256"):
        raise ValueError("The frozen component catalog changed. Submit a new presenter edit.")
    checked_components(components, slot, inputs["recording_sha256"], inputs["technical_fixture"])
    started = time.monotonic()
    run = native_run(request)
    row, = run["episodes"]
    if row.get("source_sha256") != inputs["recording_sha256"] and row.get("export_id"):
        raise ValueError("THC exported a different recording.")
    saved = latest_local_result(store, cid, job_id)
    if saved and saved["export_id"] == row.get("export_id"):
        receipt_path = folder / "receipt.json"
        if ("repair" not in saved and not receipt_path.exists() and
                (saved["master_sha256"], saved["mp4"], saved["qc"]) ==
                (row["master_sha256"], row["output_path"], row["qc_path"])):
            atomic_json(receipt_path, saved)
        verified_local_output(folder, saved)
        return campaign_result(store, cid, saved)
    if saved and row.get("history"):
        raise ValueError("Finish registering the local repair with presenter-draft-repair.")
    receipt_path = folder/"receipt.json"
    result = dict(job_id=job_id,slot=slot,status=row["status"],run_id=run["run_id"],
                  workspace=request["workspace"],plan=str(folder / 'plan.json'),receipt=str(receipt_path),
                  pickups=row.get("pickups",[]),error=row.get("error"),issues=row.get("issues",[]),
                  transcript_basis=inputs["transcript_basis"],audio_match=inputs["audio_match"])
    if components:
        result["components_sha256"] = inputs["components_sha256"]
        result["selected_components"] = [{key: decision[key] for key in
                                         ("beat", "role", "component", "component_sha256", "source_range")}
                                        for decision in row.get("decisions", []) if "component" in decision]
        result["selected_components"].extend(row.get("optional_components", []))
    if not row.get("export_id"):
        atomic_json(receipt_path,result)
        return result
    result.update(export_id=row["export_id"],master_sha256=row["master_sha256"],
                  mp4=row["output_path"],qc=row["qc_path"])
    if row["status"] == "NEEDS_REVIEW" and store.editorial_brief(cid,slot)["destinations"]:
        result["version"] = native.adopt(store,cid,request["workspace"],row["export_id"],
                                         row["master_sha256"],{},weekly_slot=slot)
    elif row["status"] == "NEEDS_REVIEW":
        result["status"] = "REVIEWABLE_NO_DESTINATION"
    atomic_json(receipt_path,result)
    with store.tx():
        logged = store.db.execute("SELECT 1 FROM event WHERE campaign=? AND kind='presenter.edit_rendered' "
                                  "AND json_extract(payload,'$.job_id')=?", (cid,job_id)).fetchone()
        if not logged:
            seconds = row.get("elapsed_seconds") or round(time.monotonic()-started,3)
            store.db.execute("INSERT INTO cost(campaign,operation,estimate_vnd,reserved_vnd,actual_vnd,seconds,at)"
                             " VALUES(?,?,?,?,?,?,?)",(cid,"presenter-edit:"+job_id,0,0,0,seconds,utc()))
            store.event(cid,"presenter.edit_rendered",result)
    return result

def job_folder(store, job_id):
    if not isinstance(job_id, str) or not re.fullmatch(r"[0-9a-f]{24}", job_id):
        raise ValueError("Choose the job ID returned by presenter-edit.")
    # Keep FFmpeg's per-render working directory short for Windows.
    return store.root / "edits" / job_id


def checked_plan(folder, cid):
    plan = load_json(folder / "plan.json")
    inputs = plan["inputs"]
    if (inputs["campaign"] != cid or plan["job_id"] != folder.name
            or digest(inputs)[:24] != folder.name):
        raise ValueError("The frozen job does not belong to this campaign.")
    return plan


def latest_local_result(store, cid, job_id):
    row = store.db.execute(
        "SELECT payload FROM event WHERE campaign=? AND kind='presenter.edit_rendered' "
        "AND json_extract(payload,'$.job_id')=? AND json_extract(payload,'$.status') "
        "IN ('REVIEWABLE_NO_DESTINATION', 'QC_FAILED') ORDER BY seq DESC LIMIT 1", (cid, job_id),
    ).fetchone()
    return json.loads(row["payload"]) if row else None


def campaign_result(store, cid, saved):
    adopted = store.db.execute(
        "SELECT id FROM release WHERE campaign=? AND sha=? AND json_extract(spec,'$.weekly_slot')=? "
        "AND json_extract(spec,'$.recipe')='thc-existing-master' "
        "AND json_extract(spec,'$.source.export')=? AND json_extract(spec,'$.repair_of') IS NULL "
        "ORDER BY rowid DESC LIMIT 1", (cid, saved["master_sha256"], saved["slot"], saved["export_id"]),
    ).fetchone()
    return {**saved, "version": adopted["id"], "status": "NEEDS_REVIEW"} if adopted else saved


def local_review_draft(store, cid, slot, delivery):
    """Find the newest recorded local output for the current script and take."""
    recording = delivery.get("recording")
    if not recording:
        return None
    current = delivery["script_sha256"], recording["sha256"]
    rows = store.db.execute(
        "SELECT payload FROM event WHERE campaign=? AND kind='presenter.edit_rendered' "
        "AND json_extract(payload,'$.slot')=? AND json_extract(payload,'$.status') "
        "IN ('REVIEWABLE_NO_DESTINATION', 'QC_FAILED') ORDER BY seq DESC", (cid, slot),
    )
    unavailable = {"status": "LOCAL_DRAFT_UNAVAILABLE"}
    for row in rows:
        try:
            saved = json.loads(row["payload"])
            folder = job_folder(store, saved["job_id"])
            if folder.resolve(strict=True) != folder:
                return unavailable
            plan = checked_plan(folder, cid)
            inputs = plan["inputs"]
            if (inputs["script_sha256"], inputs["recording_sha256"]) != current or inputs["slot"] != slot:
                continue
            export = saved["export_id"]
            expected = saved["master_sha256"]
            mp4, qc = verified_local_output(folder, saved)
            return {"status": saved["status"], "export_id": export, "master_sha256": expected,
                    "mp4": str(mp4), "qc": str(qc), "script_sha256": current[0], "recording_sha256": current[1],
                    "job_id": folder.name, "review": saved_draft_decision(qc.parent, expected),
                    **({"repair": saved["repair"]} if "repair" in saved else {})}
        except (KeyError, OSError, TypeError, ValueError):
            return unavailable
    return None


def verified_local_output(folder, saved):
    export, expected = saved["export_id"], saved["master_sha256"]
    if not re.fullmatch(r"[a-f0-9]{32}", export):
        raise ValueError("Invalid local THC export ID.")
    mp4 = Path(saved["mp4"]).resolve(strict=True)
    qc = folder / "thc" / "exports" / export / "qc.json"
    receipt_path = folder / "receipts" / (export + ".json") if "repair" in saved else folder / "receipt.json"
    if receipt_path.resolve(strict=True) != receipt_path:
        raise ValueError("The local review receipt moved outside this job.")
    receipt = load_json(receipt_path)
    identity = ("job_id", "export_id", "master_sha256", "mp4", "qc")
    if ((not mp4.is_relative_to(folder / "outputs") and mp4 != qc.with_name("edit.mp4"))
            or mp4.suffix.casefold() != ".mp4"
            or qc.resolve(strict=True) != qc or Path(saved["qc"]) != qc
            or any(receipt[key] != saved[key] for key in identity)
            or receipt.get("repair") != saved.get("repair")
            or load_json(qc).get("bundle", {}).get("edit.mp4") != expected
            or media.sha(mp4) != expected):
        raise ValueError("The local draft no longer matches its render receipt.")
    return mp4, qc


def repair_local_draft(store, cid, slot, job_id, export, expected, scene, component):
    """Repair one reviewed demo pickup and register the resulting local draft."""
    folder = job_folder(store, job_id)
    if folder.resolve(strict=True) != folder:
        raise ValueError("The local job folder moved.")
    plan = checked_plan(folder, cid)
    inputs = plan["inputs"]

    def require_current_take():
        if (inputs["slot"] != slot or not presenters.current_recording(
                store, cid, slot, inputs["script_sha256"], inputs["recording_sha256"])):
            raise ValueError("The script or recording changed. Open the current take.")

    if not isinstance(component, dict) or component.get("role") != "screen_recording":
        raise ValueError("Supply a separate screen recording component for this pickup.")
    patch = {"demo": {"export": export, "sha256": expected, "beat": scene, "component": component}}
    repair_id = digest([job_id, patch])
    with production.render_lock(folder):
        require_current_take()
        replay = store.db.execute(
            "SELECT payload FROM event WHERE campaign=? AND kind='presenter.edit_rendered' "
            "AND json_extract(payload,'$.repair.id')=?", (cid, repair_id),
        ).fetchone()
        if replay:
            saved = json.loads(replay["payload"])
            verified_local_output(folder, saved)
            return {**saved, "replayed": True}
        draft = local_review_draft(store, cid, slot, presenters.handoff(store, cid, slot))
        if not draft or (draft.get("job_id"), draft.get("export_id"), draft.get("master_sha256")) != (
                job_id, export, expected):
            raise ValueError("Select the current local THC draft and its exact MP4 SHA-256.")
        if (draft.get("review") or {}).get("verdict") != "REVISE":
            raise ValueError("Record REVISE for this exact MP4 before repairing its demo.")
        checked_components([component], slot, inputs["recording_sha256"], inputs["technical_fixture"])
        workspace = folder / "thc"
        if workspace.resolve(strict=True) != workspace:
            raise ValueError("The isolated THC workspace moved.")
        state = load_json(workspace / "workspace.json")
        run, = state["auto_runs"].values()
        if run["request"] != plan["request"]:
            raise ValueError("The isolated edit workspace contains a different request.")
        base = next((item for item in state["exports"] if (item["id"], item["sha256"]) == (export, expected)), None)
        if base is None:
            raise ValueError("The reviewed local draft is missing from THC.")
        request = dict(run=run["id"], episode=slot, revision=base["revision"], patch=patch, request_id=repair_id)
        try:
            with Session(workspace) as ws:
                staged = headless.revise(ws, request)
                run_result = headless.resume(ws, request["run"])
        except BusyWorkspace:
            staged = remote(workspace, "revise", request)
            run_result = remote(workspace, "resume", {"run": request["run"]})
        row, = run_result["episodes"]
        previous = (row.get("history") or [{}])[-1]
        if (row["status"] not in {"NEEDS_REVIEW", "QC_FAILED"} or row.get("episode_id") != slot
                or row.get("source_sha256") != inputs["recording_sha256"]
                or row.get("revision") != staged["revision"]
                or (previous.get("export_id"), previous.get("master_sha256")) != (export, expected)
                or any(item.get("pickup") for item in row.get("decisions", []) if item.get("beat") == scene)):
            raise ValueError(row.get("error") or "THC did not finish the requested scene revision.")
        new_export = row["export_id"]
        if not re.fullmatch(r"[a-f0-9]{32}", new_export) or new_export == export:
            raise ValueError("THC did not register a new export for this scene.")
        receipt = folder / "receipts" / (new_export + ".json")
        result = dict(job_id=job_id, slot=slot, status="QC_FAILED" if row["status"] == "QC_FAILED"
                      else "REVIEWABLE_NO_DESTINATION", run_id=request["run"], workspace=str(workspace),
                      plan=str(folder / "plan.json"), receipt=str(receipt), pickups=row["pickups"],
                      export_id=new_export, master_sha256=row["master_sha256"], mp4=row["output_path"],
                      qc=row["qc_path"], transcript_basis=inputs["transcript_basis"], audio_match=inputs["audio_match"],
                      review_required=True, repair=dict(id=repair_id, scene=scene, base_export=export,
                          base_sha256=expected, component_sha256=component["source_sha256"],
                          revision=row["revision"], reused_rounds=staged["reused_rounds"]))
        with store.tx():
            require_current_take()
            if receipt.resolve() != receipt:
                raise ValueError("The repair receipt path moved outside this job.")
            atomic_json(receipt, result)
            verified_local_output(folder, result)
            store.db.execute("INSERT INTO cost(campaign,operation,estimate_vnd,reserved_vnd,actual_vnd,seconds,at)"
                             " VALUES(?,?,?,?,?,?,?)",
                             (cid, "presenter-draft-repair:" + repair_id, 0, 0, 0, row["elapsed_seconds"] or 0, utc()))
            store.event(cid, "presenter.edit_rendered", result)
        return {**result, "replayed": False}


def saved_draft_decision(folder, sha):
    try:
        report = load_json(folder / "edit-review.json")
        if report["verified"]["sha256"] != sha or report["verdict"] not in {"READY", "REVISE"}:
            return None
        latest = report["reviews"][-1]
        if latest["sha256"] != sha or latest["verdict"] != report["verdict"]:
            return None
        return {key: latest[key] for key in ("verdict", "sha256", "reviewer", "note", "time", "checks", "attestation")}
    except (IndexError, KeyError, OSError, TypeError, ValueError):
        return None


def handoff_local_draft(store, cid, slot, export, expected, destinations, calendar, operator, reason):
    """Promote the current local MP4 into the campaign review queue without encoding again."""
    from .editorial import configure_presenter_route

    def current():
        delivery = presenters.handoff(store, cid, slot)
        draft = local_review_draft(store, cid, slot, delivery)
        if not draft or (draft.get("export_id"), draft.get("master_sha256")) != (export, expected):
            raise ValueError("Select the current local THC draft and its exact MP4 SHA-256.")
        if draft["status"] != "REVIEWABLE_NO_DESTINATION" or (draft.get("review") or {}).get("verdict") == "REVISE":
            raise ValueError("Repair the local THC draft before handing it to AutoCheck.")
        if delivery.get("version"):
            source = json.loads(store.release(cid, delivery["version"])["spec"])["source"]
            if (source["export"], source["mp4_sha256"]) != (export, expected):
                raise ValueError("This slot already has a different campaign master.")
        return draft

    draft = current()
    folder = job_folder(store, draft["job_id"])
    with production.render_lock(folder):
        current()
        route = configure_presenter_route(store, cid, slot, destinations, calendar, operator, reason)
        version = native.adopt(store, cid, folder / "thc", export, expected, {}, weekly_slot=slot, current_draft=True)
    return {"status": "AUTO_CHECK_PENDING", "slot": slot, "version": version, "export_id": export,
            "master_sha256": expected, "mp4": str(store.folder(cid, version) / "video.mp4"), "route": route}


def review_local_draft(store, cid, slot, export, expected, submission=None):
    def current():
        draft = local_review_draft(store, cid, slot, presenters.handoff(store, cid, slot))
        if not draft or (draft.get("export_id"), draft.get("master_sha256")) != (export, expected):
            raise ValueError("Select the current local THC draft and its exact MP4 SHA-256.")
        return draft

    draft = current()
    folder = job_folder(store, draft["job_id"])
    workspace = folder / "thc"
    form = {"id": export, "sha256": expected, "verdict": None, "reviewer": "", "note": "", "checks": {}}
    if submission is None:
        return {**draft, "workspace": str(workspace), "review_form": form}
    if (not isinstance(submission, dict) or set(submission) - {*form, "attestation", "validate_only"}
            or any(submission.get(key, form[key]) != form[key] for key in ("id", "sha256"))):
        raise ValueError("Use a review for the selected export and SHA-256.")
    reviewer = submission.get("reviewer")
    verdict = submission.get("verdict")
    if not isinstance(reviewer, str) or not reviewer.strip() or len(reviewer.strip()) > 120:
        raise ValueError("Identify the person who reviewed this MP4.")
    if verdict not in ("READY", "REVISE"):
        raise ValueError("Choose READY or REVISE after reviewing the MP4.")
    checks = submission.get("checks", {})
    note = submission.get("note", "")
    if not isinstance(checks, dict) or not isinstance(note, str) or len(note.strip()) > 2000:
        raise ValueError("Supply the review checks and a note of at most 2,000 characters.")
    if "validate_only" in submission and (type(submission["validate_only"]) is not bool
                                           or verdict != "READY"):
        raise ValueError("Use validate_only only to check a READY attestation.")
    body = {**submission, "id": export, "sha256": expected, "reviewer": reviewer.strip(), "note": note.strip()}

    with production.render_lock(folder), store.tx():
        draft = current()
        previous = draft["review"]
        comparable = {key: body.get(key) for key in ("verdict", "reviewer", "sha256", "note", "attestation")}
        comparable["checks"] = {key: checks.get(key) is True for key in ("watched", "content", "captions", "audio")}
        if (previous and not body.get("validate_only")
                and all(previous.get(key) == value for key, value in comparable.items())):
            return {**draft, "workspace": str(workspace), "review_replayed": True}
        try:
            with Session(workspace) as ws:
                result = ws.review(body)
        except BusyWorkspace:
            result = remote(workspace, "review", body)
        if body.get("validate_only"):
            return {**draft, "workspace": str(workspace), "validation": result}
        recorded = saved_draft_decision(Path(draft["qc"]).parent, expected)
        if not recorded or recorded["verdict"] != verdict:
            raise ValueError("THC did not return a recorded decision for this MP4.")
        return {**draft, "workspace": str(workspace), "review": recorded, "review_replayed": False}


def read_worker(folder, plan):
    worker_path = folder / "worker.json"
    if not worker_path.is_file():
        return dict(state="PREPARED", job_id=plan["job_id"], slot=plan["inputs"]["slot"])
    worker = load_json(worker_path)
    if worker["plan_sha256"] != digest(plan):
        raise ValueError("The frozen plan changed after job submission.")
    return worker


def current_worker_output(store, cid, folder, worker):
    if worker["state"] not in {"PREPARED", "COMPLETED", "QC_FAILED"}:
        return worker
    saved = latest_local_result(store, cid, folder.name)
    if saved:
        verified_local_output(folder, saved)
        saved = campaign_result(store, cid, saved)
        state = "QC_FAILED" if saved["status"] == "QC_FAILED" else "COMPLETED"
        return {**worker, "state": state, "result": saved}
    return worker


def status(store, cid, job_id):
    folder = job_folder(store, job_id)
    plan = checked_plan(folder, cid)
    worker = read_worker(folder, plan)
    inputs = plan["inputs"]
    if not presenters.current_recording(store, cid, inputs["slot"], inputs["script_sha256"], inputs["recording_sha256"]):
        return {**worker, "state": "SUPERSEDED", "prior_worker_state": worker["state"]}
    if worker["state"] == "RUNNING":
        try:
            with production.render_lock(folder):
                worker = read_worker(folder, plan)
                if worker["state"] == "RUNNING":
                    worker.update(state="INTERRUPTED", worker_pid=None)
        except production.RenderBusy:
            pass
    elif worker["state"] == "QUEUED" and time.time() >= worker["dispatch_deadline"]:
        worker["dispatch_overdue"] = True
    return current_worker_output(store, cid, folder, worker)


def outstanding_jobs(store, cid, slot, script_sha, recording_sha):
    jobs = []
    for worker_path in (store.root / "edits").glob("*/worker.json"):
        folder = worker_path.parent
        try:
            if folder.resolve(strict=True) != folder:
                continue
            inputs = checked_plan(folder, cid)["inputs"]
            identity = inputs["slot"], inputs["script_sha256"], inputs["recording_sha256"]
        except (OSError, TypeError, KeyError, ValueError):
            continue  # The directory cannot be attributed to this slot.
        if identity != (slot, script_sha, recording_sha):
            continue
        try:
            worker = status(store, cid, folder.name)
        except (OSError, TypeError, KeyError, ValueError) as exc:
            worker = {"state": "UNAVAILABLE", "job_id": folder.name, "error": str(exc)}
        if worker["state"] not in {"COMPLETED", "SUPERSEDED"}:
            jobs.append({key: worker[key] for key in ("job_id", "state", "attempt", "updated", "log", "error",
                                                    "dispatch_overdue") if key in worker})
    return sorted(jobs, key=lambda job: (job.get("updated", ""), job["job_id"]), reverse=True)


def validate_frozen_job(store, folder, plan):
    files = folder / "input"
    components = load_json(files / "thc-manifest.json").get("components", [])
    current = prepare_inputs(store, plan["inputs"]["campaign"], plan["inputs"]["slot"],
                             files / "transcript.srt", files / "preset.json", components)
    if digest(current[0])[:24] != plan["job_id"]:
        raise ValueError("The approved script, recording or frozen edit inputs changed.")
    freeze(folder, *current)


def resume_job(store, cid, job_id):
    folder = job_folder(store, job_id)
    if not (folder / "plan.json").is_file():
        raise ValueError("Choose an existing presenter edit job.")
    try:
        with production.render_lock(folder):
            plan = checked_plan(folder, cid)
            inputs = plan["inputs"]
            if not presenters.current_recording(store, cid, inputs["slot"], inputs["script_sha256"], inputs["recording_sha256"]):
                raise ValueError("This render job belongs to a superseded script or recording.")
            worker = current_worker_output(store, cid, folder, read_worker(folder, plan))
            if worker["state"] == "COMPLETED" or (worker["state"] == "QUEUED" and time.time() < worker["dispatch_deadline"]):
                return submit(store, cid, folder, plan)
            if worker["state"] not in {"PREPARED", "QUEUED", "RUNNING", "FAILED", "INTERRUPTED"}:
                return worker
            validate_frozen_job(store, folder, plan)
            return submit(store, cid, folder, plan)
    except production.RenderBusy:
        return status(store, cid, job_id)


def submit(store, cid, folder, plan):
    from .render_jobs import launch_worker

    worker = current_worker_output(store, cid, folder, read_worker(folder, plan))
    if worker["state"] == "COMPLETED":
        receipt = worker["result"]
        if media.sha(receipt["mp4"]) != receipt["master_sha256"]:
            raise ValueError("The completed output no longer matches this job.")
        return worker
    if worker["state"] == "QUEUED" and time.time() < worker["dispatch_deadline"]:
        return worker
    attempt = uuid.uuid4().hex
    worker = dict(state="QUEUED", job_id=folder.name, slot=plan["inputs"]["slot"], attempt=attempt,
                  plan_sha256=digest(plan), dispatch_deadline=time.time() + 15, updated=utc(),
                  log=str(folder / "worker.log"))
    worker_path = folder / "worker.json"
    atomic_json(worker_path, worker)
    try:
        worker["launcher_pid"] = launch_worker(folder / "worker.log", "automarketing.presenter_edit",
                                             str(store.root), cid, folder.name, attempt)
    except OSError as exc:
        worker.update(state="FAILED", error=str(exc))
    atomic_json(worker_path, worker)
    return worker


def edit(store, cid, slot, srt_path, style_path, *, components_path=None, prepare_only=False, background=False,
         timing=None, batch_binding=None):
    components = (read_components(components_path)
                  if components_path is not None or batch_binding is not None else None)
    prepared = prepare_inputs(store, cid, slot, srt_path, style_path, components)
    inputs = prepared[0]
    if batch_binding is not None:
        actual = {**inputs, "preset_sha256": inputs["preset"]["sha256"]}
        if any(actual.get(field) != expected for field, expected in batch_binding.items()):
            raise ValueError("THC inputs changed since the weekly run was prepared.")
    if timing and any(prepared[0][field] != timing[key] for field, key in (
        ("script_sha256", "script_sha256"), ("recording_sha256", "recording_sha256"),
        ("transcript_sha256", "caption_sha256"),
    )):
        raise ValueError("The take, script or SRT changed after local transcription.")
    job_id = digest(inputs)[:24]
    folder = job_folder(store, job_id)
    try:
        with production.render_lock(folder):
            plan = freeze(folder, *prepared)
            if timing and timing.get("status") == "CORRECTED_SRT":
                from .presenter_transcript import record_correction

                record_correction(store, cid, slot, job_id, timing)
            if prepare_only:
                return dict(job_id=job_id, slot=slot, status="EDIT_PREPARED",
                            plan=str(folder / "plan.json"), workspace=plan["request"]["workspace"])
            if background:
                worker = submit(store, cid, folder, plan)
                return {**worker, "status": worker["state"]}
            return render(store, folder, plan)
    except production.RenderBusy:
        if not background or not (folder / "worker.json").is_file():
            raise
        worker = status(store, cid, job_id)
        return {**worker, "status": worker["state"]}


def work(store, cid, job_id, attempt):
    folder = job_folder(store, job_id)
    worker_path = folder / "worker.json"
    with production.render_lock(folder, wait=True):
        plan = checked_plan(folder, cid)
        worker = read_worker(folder, plan)
        if worker["state"] != "QUEUED" or worker["attempt"] != attempt:
            return
        worker.update(state="RUNNING", worker_pid=os.getpid(), updated=utc())
        atomic_json(worker_path, worker)
        try:
            validate_frozen_job(store, folder, plan)
            result = render(store, folder, plan)
            verdict = result["status"]
            state = "COMPLETED" if verdict in {"NEEDS_REVIEW", "REVIEWABLE_NO_DESTINATION"} else verdict
            worker.update(state=state, result=result, updated=utc())
        except Exception as exc:
            worker.update(state="FAILED", error=str(exc), updated=utc())
            raise
        finally:
            atomic_json(worker_path, worker)
    if worker["state"] == "COMPLETED":
        from .dashboard import dashboard
        dashboard(store, cid)


if __name__ == "__main__":
    import sys

    workspace, campaign, job_id, attempt = sys.argv[1:]
    store = Store(workspace)
    try:
        work(store, campaign, job_id, attempt)
    finally:
        store.close()
