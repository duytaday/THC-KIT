"""Take an existing THC master into a campaign without transcoding it."""
from datetime import date, datetime, timezone
from pathlib import Path
import hashlib
import json
import re
import shutil
import tempfile

from creator_editor import caption_cues
from engine import media
from .production import render_lock, validate_package
from .store import atomic_json, digest, json_text, load_json, utc


CTA_RECIPE = "thc-cta-experiment-v1"
NATIVE_VIDEO_RECIPES = {"thc-existing-master", "moneyprinter-local-v1", CTA_RECIPE}


def thc_evidence(root, folder, entry, caption_bytes, cues):
    """Read findings frozen with the selected export, independently of today's scene plan."""
    root = root.resolve(strict=True)
    qc_file, profile_file = folder / "qc.json", folder / "acceptance-profile.json"
    if not any(p.exists() for p in (qc_file, profile_file)):
        if entry.get("auto_render_binding"):
            raise ValueError("The THC auto-edit export is missing its frozen QC bundle.")
        return [], None
    if not all(p.resolve(strict=True).is_relative_to(root) for p in (qc_file, profile_file)):
        raise ValueError("THC quality evidence must live in the selected workspace.")
    bundle = load_json(qc_file).get("bundle", {})
    profile_bytes = profile_file.read_bytes()
    if (bundle.get("edit.mp4") != entry["sha256"] or
            bundle.get("captions.srt") != hashlib.sha256(caption_bytes).hexdigest() or
            bundle.get(profile_file.name) != hashlib.sha256(profile_bytes).hexdigest()):
        raise ValueError("THC QC, captions and proof requirements must belong to this exact export.")
    from proof_assignments import frozen_followups
    profile = json.loads(profile_bytes)
    pickups = []
    for followup in frozen_followups(profile):
        capture_id = followup.get("id", followup["subject"])
        if followup["status"] != "UNASSIGNED" and not capture_id.startswith(("auto-pickup-", "series-pickup-")):
            continue
        claim = followup.get("claim", "")
        requirement = followup.get("intended_visual") or "Quay đúng đối tượng, thao tác và kết quả nhìn thấy."
        scene_id = followup.get("scene_id")
        result = dict(scene=scene_id or capture_id, needs=requirement, claim=claim, clock="master")
        if scene_id and capture_id.startswith("auto-pickup-") and entry.get("auto_render_binding"):
            result["beat"] = scene_id
            result["master_ranges"] = followup.get("master_ranges", [])
            if result["master_ranges"]:
                result["at"] = result["master_ranges"][0][0]
            pickups.append(result)
            continue
        matching = [c for c in cues if " ".join(c["text"].split()).casefold() ==
                    " ".join(claim.split()).casefold()]
        if len(matching) == 1:
            result["at"] = matching[0]["start"]
        pickups.append(result)
    repair = profile.get("pickup_repair")
    if repair is not None and (
        not entry.get("auto_render_binding") or not isinstance(repair, dict)
        or set(repair) != {"scene", "export", "sha256", "revision"}
        or not isinstance(repair["scene"], str) or not repair["scene"]
        or not isinstance(repair["export"], str) or not repair["export"] or repair["export"] == entry["id"]
        or not isinstance(repair["sha256"], str) or not re.fullmatch(r"[a-f0-9]{64}", repair["sha256"])
        or repair["sha256"] == entry["sha256"]
        or type(repair["revision"]) is not int or not 0 <= repair["revision"] < entry["revision"]
    ):
        raise ValueError("Invalid pickup lineage in the frozen THC evidence.")
    return pickups, repair


def latest_rights(store, campaign, sha):
    if not sha:
        return None
    row = store.db.execute(
        "SELECT seq,payload FROM event WHERE campaign=? AND kind='asset.rights_recorded' "
        "AND json_extract(payload,'$.sha256')=? ORDER BY seq DESC LIMIT 1",
        (campaign, sha),
    ).fetchone()
    return {**json.loads(row["payload"]), "receipt": row["seq"]} if row else None


def record_rights(store, campaign, version, data, replaces=None):
    """Record an operator's evidence for the bytes after the native export exists."""
    expected = {"sha256", "basis", "destinations", "operator", "evidence"}
    if not isinstance(data, dict) or not expected <= data.keys() or data.keys() - expected - {"until"}:
        raise ValueError("Provide SHA-256, basis, destinations, operator and evidence, with optional until.")
    data = {**data}
    for key, limit in (("operator", 120), ("evidence", 1600)):
        value = data[key]
        if not isinstance(value, str) or not value.strip() or len(value.strip()) > limit:
            raise ValueError(f"Provide a nonempty {key}, at most {limit} characters.")
        data[key] = value.strip()
    row = store.release(campaign, version)
    spec = json.loads(row["spec"])
    if spec["recipe"] not in NATIVE_VIDEO_RECIPES or not row["sha"] or data["sha256"] != row["sha"]:
        raise ValueError("Use the SHA-256 of the exact imported or AutoVideo MP4.")
    allowed = store.campaign(campaign)["destinations"]
    destinations = data["destinations"]
    if not isinstance(destinations, list) or any(not isinstance(d, str) or d not in allowed for d in destinations):
        raise ValueError("Every destination must be an account in the campaign.")
    if len(destinations) != len(set(destinations)):
        raise ValueError("List each eligible account once.")
    basis = data["basis"]
    until = data.get("until")
    if basis == "revoked":
        if destinations or until or replaces is None:
            raise ValueError("Revocation requires the current receipt, empty destinations and no date.")
    elif basis not in ("owned", "licensed") or not destinations:
        raise ValueError("Use owned or licensed with at least one permitted destination.")
    if until is not None and (not isinstance(until, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", until)
                              or date.fromisoformat(until) < datetime.now(timezone.utc).date()):
        raise ValueError("Use an unexpired date in YYYY-MM-DD UTC, or omit until.")
    data.update(destinations=sorted(destinations), until=until, release=version)
    with store.tx():
        validate_package(store.folder(campaign, version), row)
        current = latest_rights(store, campaign, row["sha"])
        if current and all(current[key] == value for key, value in data.items() if key != "release"):
            return current
        if replaces != (current["receipt"] if current else None):
            raise ValueError("Rights evidence already exists or changed. Supply the current receipt with --replaces.")
        data["replaces"] = replaces
        store.event(campaign, "asset.rights_recorded", data)
        return latest_rights(store, campaign, row["sha"])


def adopt(store, cid, workspace, export_id, expected, copy, *, weekly_slot=None, current_draft=False):
    brief = store.editorial_brief(cid, weekly_slot)
    root = Path(workspace).resolve(strict=True)
    if not re.fullmatch(r"[a-f0-9]{64}",expected):
        raise ValueError("Pin the full SHA-256 of the selected THC export.")
    state = load_json(root/"workspace.json")
    entry = next((r for r in state["exports"] if r["id"] == export_id),None)
    if not entry or entry["sha256"] != expected:
        raise ValueError("Export and requested SHA-256 do not match this workspace.")
    if current_draft:
        job = state["jobs"][entry["job"]]
        if job.get("latest") != export_id or job["revision"] != entry["revision"]:
            raise ValueError("The THC workspace has a newer edit. Select the current export.")
        if entry.get("verdict") not in {"NEEDS_REVIEW", "READY"}:
            raise ValueError("THC still requests changes to this export.")
    folder = Path(entry["folder"])
    if not folder.is_absolute():
        folder = root/folder
    source = (folder/"edit.mp4").resolve(strict=True)
    subtitles = (folder/"captions.srt").resolve(strict=True)
    if not all(p.is_relative_to(root) for p in (source,subtitles)):
        raise ValueError("The export must live within the selected THC workspace.")
    if media.sha(source) != expected:
        raise ValueError("The master bytes no longer match its THC receipt.")
    presenter_source = {}
    if weekly_slot:
        from .presenters import handoff, script
        delivery = handoff(store, cid, weekly_slot)
        receipt = delivery.get("recording")
        asset = state.get("assets", {}).get(entry["job"], {})
        if not receipt or not asset.get("path") or asset.get("source_sha256") != receipt["sha256"]:
            raise ValueError("THC job source must match the accepted presenter recording.")
        if media.sha(root / asset["path"]) != receipt["sha256"]:
            raise ValueError("THC job recording bytes changed.")
        if not brief["destinations"]:
            raise ValueError("The presenter can record. Configure the route account before channel handoff.")
        presenter_source = {"recording_sha256": receipt["sha256"], "script_sha256": delivery["script_sha256"]}
        copy = {**copy, "title": script(store, cid, weekly_slot)["title"], "topic": brief["topic"],
                "post_copy": brief["post_copy"], "source_ids": sorted({k for s in brief["scenes"] for k in s["sources"]})}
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
    pickups, repair = thc_evidence(root, source.parent, entry, caption_bytes, cues)
    spec = {"creative":"thc-"+str(entry["job"]), "recipe":"thc-existing-master","topic":topic,"angle":{"hook":title},
            "brand":brief["brand"],"post_copy":channel_copy,"destinations":brief["destinations"],"scenes":cues,
            "source":{"export":export_id,"revision":entry["revision"],"mp4_sha256":expected,"captions":hashlib.sha256(caption_bytes).hexdigest()},
            "review_note":copy.get("review_note","Check claims, asset rights and the selected MP4 at 1×.")}
    for key in ("source_ids","rights_id","visual_evidence_id"):
        if key in copy:
            spec[key] = copy[key]
    if weekly_slot:
        spec.update(weekly_slot=weekly_slot, creative=brief["creative_id"])
        spec["source"].update(presenter_source)
    if pickups:
        spec["pickups"] = pickups
    if repair:
        spec["pickup_repair"] = repair
    return store_master(store, cid, spec, source, expected, caption_bytes, entry.get("verdict"),
                        "THC native export", "thc.imported", {"export": export_id, "revision": entry["revision"]})


def is_current_take(store, cid, spec):
    if spec.get("weekly_slot") and spec["recipe"] == "thc-existing-master":
        from .presenters import current_recording
        binding = spec["source"]
        return current_recording(store, cid, spec["weekly_slot"], binding["script_sha256"], binding["recording_sha256"])
    return True


def require_current_take(store, cid, spec):
    if not is_current_take(store, cid, spec):
        raise ValueError("This THC master belongs to a superseded presenter recording.")


def store_master(store, cid, spec, source, expected, caption_bytes, verdict, origin, event, provenance):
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
            require_current_take(store, cid, spec)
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
                raise ValueError("Expected a synchronized portrait or landscape H.264/AAC master.")
            media.ff("-xerror","-i",mp4,"-map","0:v:0","-map","0:a:0","-f","null","-",cwd=tmp)
            media.ff("-ss",min(.9,seconds/2),"-i",mp4,"-frames:v","1","-q:v","3",tmp/"thumbnail.jpg")
            (tmp/"captions.srt").write_bytes(caption_bytes)
            atomic_json(tmp/"post-copy.json",spec["post_copy"])
            atomic_json(tmp/"storyboard.json",spec)
            atomic_json(tmp/"qa.json",{"origin":origin,"video_sha256":expected,"seconds":seconds,
                "width":video["width"],"height":video["height"],"full_decode":True,"source_verdict":verdict,
                "manual_review":"NEEDS_REVIEW","note":spec["review_note"],"pickups":spec.get("pickups", [])})
            files={p.name:media.sha(p) for p in tmp.iterdir()}
            manifest={"campaign":cid,"version":rid,"creative":spec["creative"],"video_sha256":expected,
                      "duration":seconds,"files":files,"pickups":spec.get("pickups", [])}
            with store.tx():
                require_current_take(store, cid, spec)
                for name in files:
                    (tmp/name).replace(target/name)
                atomic_json(target/"package.json",manifest)
                store.db.execute("INSERT INTO release VALUES(?,?,?,?,?,?,?,?)",
                    (cid,rid,spec["creative"],json_text(spec),"NEEDS_REVIEW",expected,digest(manifest),utc()))
                store.event(cid,event,{"release":rid,**provenance,"sha256":expected})
    return rid
