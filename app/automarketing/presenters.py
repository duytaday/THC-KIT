"""Version-bound presenter scripts and receipts for weekly talking-head slots."""
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from engine import media
from .autocheck_rules import figure_issues, requires_demo, spoken_key
from .store import atomic_json, atomic_text, digest, identifier, json_text, load_json


def script(store, cid, slot):
    row = store.db.execute("SELECT day,assignment FROM editorial_slot WHERE campaign=? AND id=?",
                           (cid, identifier(slot))).fetchone()
    if not row:
        raise ValueError("Unknown weekly slot.")
    assignment = json.loads(row["assignment"])
    if not assignment.get("presenter"):
        raise ValueError("Select a slot assigned to a presenter.")
    revision = latest_script_revision(store, cid, slot)
    if revision:
        packet = revision["packet"]
        if ((packet["campaign"], packet["slot"], packet["pack_sha256"]) != (cid, slot, assignment["pack_sha256"])
                or digest(packet) != revision["script_sha256"]):
            raise ValueError("The saved script revision does not match the weekly slot.")
        return packet
    content = assignment["content"]
    angle = next(a for a in content["angles"] if a["id"] == assignment["angle"])
    shots = [{"scene": s["id"], "seconds": s["seconds"], "say": s.get("spoken") or s["line"],
              "visual": s["treatment"], "title": s["title"], "sources": s["sources"],
              **({"shot_note": s["shot_note"]} if s.get("shot_note") else {})} for s in content["scenes"]]
    return {"campaign": cid, "slot": slot, "day": row["day"], "profile": assignment["presenter"],
            "topic": content["topic"], "title": assignment["title"], "opening": angle.get("opening") or angle["hook"],
            "shots": shots, "sources": content["sources"], "pack_sha256": assignment["pack_sha256"]}


def spoken_shots(packet):
    shots = list(packet["shots"])
    if not shots:
        raise ValueError("The approved script has no scenes.")
    opening = packet["opening"]
    if spoken_key(opening) != spoken_key(shots[0]["say"]):
        opening_id = "approved-opening"
        if any(s["scene"] == opening_id for s in shots):
            raise ValueError("The approved scene ID conflicts with the separate opening.")
        shots.insert(0, dict(scene=opening_id, say=opening, title="Mở đầu",
                             visual="title", sources=[]))
    return shots


def latest_script_revision(store, cid, slot):
    row = store.db.execute(
        "SELECT payload FROM event WHERE campaign=? AND kind='presenter.script_revised' "
        "AND json_extract(payload,'$.slot')=? ORDER BY seq DESC LIMIT 1", (cid, slot),
    ).fetchone()
    return json.loads(row["payload"]) if row else None


def revise_script(store, cid, slot, expected, changes, operator, reason):
    """Record a revision of the spoken copy before a recording has been accepted."""
    from .planning import required_text

    reviewer = required_text({"operator":operator}, "operator")
    reason = required_text({"reason":reason}, "reason")
    if not isinstance(changes, dict) or not changes or set(changes) - {"opening", "scenes"}:
        raise ValueError("Specify new spoken text under opening or scenes.")
    scenes = changes.get("scenes", {})
    if not isinstance(scenes, dict) or not scenes and "opening" not in changes:
        raise ValueError("Use a scenes object keyed by scene ID.")
    patch = {"scenes": {scene: required_text(scenes, scene) for scene in scenes}}
    if "opening" in changes:
        patch["opening"] = required_text(changes, "opening")
    patch_sha = digest(patch)

    with store.tx():
        packet = script(store, cid, slot)
        current_sha = digest(packet)
        if expected != current_sha:
            latest = latest_script_revision(store, cid, slot)
            if (not latest or (latest["previous_script_sha256"], latest["patch_sha256"]) != (expected, patch_sha)):
                raise ValueError("Select the current script SHA-256 before revising its wording.")
        else:
            revised = revised_packet(packet, patch)
            if revised != packet:
                delivery = store.db.execute(
                    "SELECT script_hash,receipt FROM presenter_delivery WHERE campaign=? AND slot=?", (cid, slot),
                ).fetchone()
                if delivery and delivery["receipt"]:
                    raise ValueError("This script already has a recording. Plan the revised script as a new slot.")
                if delivery and delivery["script_hash"] != current_sha:
                    raise ValueError("The current script and last approval disagree.")
                revised["previous_script_sha256"] = current_sha
                sha = digest(revised)
                # The approval event retains the old decision. Only its active row is cleared.
                store.db.execute("DELETE FROM presenter_delivery WHERE campaign=? AND slot=?", (cid, slot))
                store.event(cid, "presenter.script_revised", {
                    "slot": slot, "previous_script_sha256": current_sha, "script_sha256": sha,
                    "patch_sha256": patch_sha, "packet": revised, "operator": reviewer, "reason": reason,
                })
    return handoff(store, cid, slot)


def revised_packet(packet, patch):
    scenes = patch["scenes"]
    shots = packet["shots"]
    if set(scenes) - {shot["scene"] for shot in shots}:
        raise ValueError("Use scene IDs from the selected script.")
    sources = {source["id"]: source for source in packet["sources"]}
    replacements = [(shot["scene"], scenes[shot["scene"]], shot["sources"])
                    for shot in shots if shot["scene"] in scenes and scenes[shot["scene"]] != shot["say"]]
    opening = patch.get("opening", packet["opening"])
    if opening != packet["opening"]:
        replacements.append(("opening", opening, {reference for shot in shots for reference in shot["sources"]}))
    for label, text, refs in replacements:
        if not spoken_key(text) or figure_issues([text], [sources[ref] for ref in refs], label):
            raise ValueError("Review the wording and its numbers against the existing sources for " + label + ".")
    revised = {**packet, "opening": opening,
               "shots": [dict(shot, say=scenes.get(shot["scene"], shot["say"])) for shot in shots]}
    spoken_shots(revised)
    return revised


def prepared_preset(store, cid, slot):
    row = store.db.execute(
        "SELECT payload FROM event WHERE campaign=? AND kind='presenter.preset_prepared' "
        "AND json_extract(payload,'$.slot')=? ORDER BY seq DESC LIMIT 1", (cid, slot),
    ).fetchone()
    if row is None:
        return None
    receipt = json.loads(row["payload"])
    path = preset_copy_path(store, cid, slot, receipt["preset_sha256"])
    try:
        status = "PRESET_PREPARED" if media.sha(path) == receipt["preset_sha256"] else "PRESET_CHANGED"
    except FileNotFoundError:
        status = "PRESET_MISSING"
    except OSError:
        status = "PRESET_UNAVAILABLE"
    return {**receipt, "preset": str(path), "status": status}


def preset_copy_path(store, cid, slot, sha):
    if not re.fullmatch(r"[a-f0-9]{64}", sha):
        raise ValueError("Use the exact SHA-256 for the saved THC preset.")
    return store.folder(cid) / "presenters" / identifier(slot) / "presets" / (sha + ".json")


def visual_catalog_path(store, cid, slot, pack_id):
    if not re.fullmatch(r"[a-f0-9]{24}", pack_id):
        raise ValueError("Use the exact ID of a prepared visual pack.")
    return store.folder(cid) / "presenters" / identifier(slot) / "visual-packs" / pack_id / "catalog.json"


def visual_pack_receipt(store, cid, slot, sha, pack_id=None):
    row = store.db.execute(
        "SELECT payload FROM event WHERE campaign=? AND kind='presenter.visual_pack_bound' "
        "AND json_extract(payload,'$.slot')=? AND json_extract(payload,'$.script_sha256')=? "
        "AND (? IS NULL OR json_extract(payload,'$.pack_id')=?) "
        "ORDER BY seq DESC LIMIT 1", (cid, slot, sha, pack_id, pack_id),
    ).fetchone()
    return json.loads(row["payload"]) if row else None


def prepared_visual_pack(store, cid, slot, sha):
    receipt = visual_pack_receipt(store, cid, slot, sha)
    if receipt is None:
        return None
    catalog = visual_catalog_path(store, cid, slot, receipt["pack_id"])
    files = [(None, catalog, receipt["catalog_sha256"])] + [
        (scene, catalog.with_name(identifier(scene) + ".png"), expected)
        for scene, expected in receipt["cards"].items()
    ]
    issues = []
    for scene, path, expected in files:
        try:
            if media.sha(path) == expected:
                continue
            status = "VISUAL_PACK_CHANGED"
        except FileNotFoundError:
            status = "VISUAL_PACK_MISSING"
        except OSError:
            status = "VISUAL_PACK_UNAVAILABLE"
        issues.append({"status": status, "path": str(path), "scene": scene, "expected_sha256": expected})
    return {**receipt, "catalog": str(catalog), "status": issues[0]["status"] if issues else "VISUAL_PACK_BOUND",
            **({"issues": issues} if issues else {})}


def edit_input_issues(delivery):
    """Report checked defaults; explicit edit inputs and frozen batch inputs have their own checks."""
    issues = []
    preset = delivery.get("thc_preset")
    if preset and preset["status"] != "PRESET_PREPARED":
        issues.append({"status": preset["status"], "path": preset["preset"],
                       "expected_sha256": preset["preset_sha256"], "option": "--preset"})
    pack = delivery.get("thc_visual_pack")
    if pack:
        issues.extend({**issue, "option": "--components"} for issue in pack.get("issues", []))
    return issues


def visual_pack_catalog(pack):
    if pack is None:
        return None
    if pack["status"] != "VISUAL_PACK_BOUND":
        issue = pack["issues"][0]
        raise ValueError(f'The slot\'s bound illustration pack is unavailable or changed: {issue["status"]} · {issue["path"]}')
    return Path(pack["catalog"])


def handoff(store, cid, slot):
    packet = script(store, cid, slot)
    result = handoff_status(store, cid, slot, packet)
    shots = spoken_shots(packet)
    sha = result["script_sha256"]
    path = Path(result["script"])
    read_aloud = Path(result["read_aloud"])
    atomic_json(path, packet)
    atomic_text(read_aloud, "\n\n".join(shot["say"] for shot in shots) + "\n", newline="\n")
    profile = packet["profile"]
    lines = ["# " + packet["topic"], "", f'{packet["day"]} · {profile["route"]} · {profile["presenter"]}',
             "", profile["direction"], "", "Phong cách dựng · " + profile["style_pack"], "",
             "Suất quay · " + slot, "SHA-256 kịch bản · `" + sha + "`",
             "", f"[Lời đọc cho teleprompter]({read_aloud.name})"]
    pack = result.get("thc_visual_pack")
    if pack and pack["status"] == "VISUAL_PACK_BOUND":
        catalog = Path(pack["catalog"]).relative_to(path.parent).as_posix()
        lines.extend(["", f"[Thẻ minh họa cho {len(pack['cards'])} cảnh]({catalog})"])
    lines.extend(["", "## Thứ tự đọc và chỉ dẫn quay"])
    for index, shot in enumerate(shots, 1):
        title = f'### {index}. {shot["title"]}'
        if "seconds" in shot:
            title += f' · {shot["seconds"]} giây dự kiến'
        lines.extend(["", title, "", shot["say"], ""])
        if "seconds" not in shot:
            lines.append("Hình dự kiến · Người dẫn đọc mở đầu.")
        else:
            lines.append(f'Hình dự kiến · {shot.get("shot_note", shot["visual"])} · Nguồn {" / ".join(shot["sources"])}')
        if shot["visual"] == "demo":
            lines.append("Quay clip màn hình riêng cho cảnh này. Giữ rõ mục tiêu, thao tác thật và kết quả đủ lâu để đọc.")
    lines.extend(["", "## Nguồn đối chiếu", ""])
    lines.extend(f'- {s["id"]} · {s["claim"]} · {s.get("uri", "")}' for s in packet["sources"])
    atomic_text(path.with_suffix(".md"), "\n".join(lines) + "\n")
    return result


def handoff_status(store, cid, slot, packet):
    """Read presenter state and expected paths without materializing the recording sheet."""
    sha = digest(packet)
    path = store.folder(cid) / "presenters" / slot / (sha + ".json")
    row = store.db.execute("SELECT * FROM presenter_delivery WHERE campaign=? AND slot=?", (cid, slot)).fetchone()
    result = {"slot": slot, "script_sha256": sha, "script": str(path), "presenter_sheet": str(path.with_suffix(".md")),
              "read_aloud": str(path.with_suffix(".read.txt")), "profile": packet["profile"],
              "status": "WAITING_FOR_SCRIPT_APPROVAL"}
    route = store.db.execute("SELECT payload FROM event WHERE campaign=? AND kind='presenter.route_configured' "
                             "AND json_extract(payload,'$.slot')=? ORDER BY seq DESC LIMIT 1", (cid, slot)).fetchone()
    if route:
        result["route"] = json.loads(route["payload"])
    preset = prepared_preset(store, cid, slot)
    if preset is not None:
        result["thc_preset"] = preset
    visual_pack = prepared_visual_pack(store, cid, slot, sha)
    if visual_pack is not None:
        result["thc_visual_pack"] = visual_pack
    if row:
        if row["script_hash"] != sha:
            raise ValueError("Presenter packet changed since approval.")
        result.update(status="WAITING_FOR_RECORDING", approved_by=row["operator"])
        if row["receipt"]:
            result.update(status="EDITING", recording=json.loads(row["receipt"]))
            version = store.db.execute("SELECT id FROM release WHERE campaign=? AND json_extract(spec,'$.weekly_slot')=? "
                                       "AND json_extract(spec,'$.recipe')='thc-existing-master' AND sha IS NOT NULL "
                                       "AND json_extract(spec,'$.source.script_sha256')=? "
                                       "AND json_extract(spec,'$.source.recording_sha256')=? "
                                       "ORDER BY rowid DESC LIMIT 1", (cid, slot, sha, result["recording"]["sha256"])).fetchone()
            if version:
                result.update(status="MASTER_RECEIVED", version=version["id"])
    return result


ILLUSTRATION_TYPES = {"timeline", "diagram", "chart"}
ILLUSTRATION_FORMAT = "amos-presenter-illustrations/1"


def validate_visuals(packet, visuals):
    if not isinstance(visuals, dict) or set(visuals) - {shot["scene"] for shot in packet["shots"]}:
        raise ValueError("Use a visual plan keyed by the scene IDs of this exact presenter script.")
    for visual in visuals.values():
        if not isinstance(visual, dict) or set(visual) != {"labels", "roles"}:
            raise ValueError("Each visual requires labels and roles.")
        labels, roles = visual["labels"], visual["roles"]
        if (not isinstance(labels, list) or not isinstance(roles, list) or not 1 <= len(labels) <= 8
                or len(labels) != len(roles)
                or any(not isinstance(label, str) or not label.strip() or len(label) > 18 for label in labels)
                or any(role not in ("train", "gap", "test", "other") for role in roles)):
            raise ValueError("Use 1–8 cells with a label and a train, gap, test or other role per cell.")


def visual_pack(store, cid, slot, expected, visuals, *, bind=False):
    """Render local editorial cards tied to the exact script and scene, ready for native THC."""
    from . import production

    packet = script(store, cid, slot)
    if digest(packet) != expected:
        raise ValueError("Use the current presenter script SHA-256 to prepare a visual pack.")
    validate_visuals(packet, visuals)
    if not visuals:
        raise ValueError("Choose at least one illustration scene.")
    shots = [shot for shot in packet["shots"] if shot["scene"] in visuals]
    if any(shot["visual"] not in ILLUSTRATION_TYPES or requires_demo(shot) for shot in shots):
        raise ValueError("Choose timeline, diagram or chart scenes without required software proof.")
    if spoken_shots(packet)[0]["scene"] in visuals:
        raise ValueError("Keep the opening shot for the presenter.")
    brand = store.campaign(cid)["brand"]
    pack_id = digest([ILLUSTRATION_FORMAT, expected, brand["name"], visuals])[:24]
    catalog = visual_catalog_path(store, cid, slot, pack_id)
    with production.render_lock(catalog.parent, wait=True), TemporaryDirectory(dir=catalog.parent) as temporary:
        receipt = visual_pack_receipt(store, cid, slot, expected, pack_id)
        if receipt and (not catalog.is_file() or media.sha(catalog) != receipt["catalog_sha256"]):
            raise ValueError("Restore the bound visual catalog with its recorded SHA-256: " + str(catalog))
        previous = load_json(catalog) if catalog.is_file() else None
        rows = []
        staged = []
        for shot in shots:
            scene_id = shot["scene"]
            picture = catalog.with_name(identifier(scene_id) + ".png")
            checked_picture = picture
            if previous is None or not picture.exists():
                checked_picture = Path(temporary) / picture.name
                production.illustration_png(shot["title"], visuals[scene_id], brand, checked_picture)
                staged.append((checked_picture, picture))
            rows.append({
                "id": "visual-" + digest([pack_id, scene_id])[:24], "role": "image", "file": picture.name,
                "source_sha256": media.sha(checked_picture), "episodes": [slot], "tags": [shot["say"]],
                "rights": {"output": True}, "permission_evidence": "Original AMOS illustration rendered from the supplied cell plan.",
                "scene_binding": {"campaign": cid, "slot": slot, "script_sha256": expected, "scene": scene_id},
                "media_is_reusable_proof": False,
            })
        content = {"format": ILLUSTRATION_FORMAT, "script_sha256": expected, "components": rows}
        if previous is not None and previous != content:
            raise ValueError("The prepared visual catalog or card bytes changed.")
        if digest(script(store, cid, slot)) != expected:
            raise ValueError("The presenter script changed while preparing illustrations.")
        for source, target in staged:
            if previous is not None and target.exists():
                raise ValueError("An illustration reappeared while recovering the pack: " + str(target))
            source.replace(target)
        if previous is None:
            atomic_json(catalog, content)
        catalog_sha = media.sha(catalog)
        if bind:
            receipt = {"slot": slot, "script_sha256": expected, "pack_id": pack_id, "catalog_sha256": catalog_sha,
                       "cards": {row["scene_binding"]["scene"]: row["source_sha256"] for row in rows}}
            with store.tx():
                if digest(script(store, cid, slot)) != expected:
                    raise ValueError("The presenter script changed before binding the visual pack.")
                saved = prepared_visual_pack(store, cid, slot, expected)
                if not saved or saved["status"] != "VISUAL_PACK_BOUND" or saved["catalog_sha256"] != catalog_sha:
                    store.event(cid, "presenter.visual_pack_bound", receipt)
    return {"status": "VISUAL_PACK_BOUND" if bind else "VISUAL_PACK_PREPARED", "slot": slot,
            "script_sha256": expected, "pack_id": pack_id, "catalog_sha256": catalog_sha, "catalog": str(catalog),
            "scenes": [shot["scene"] for shot in shots], "reused": previous is not None}


def preview(store, cid, slot, visuals):
    from . import autocheck, planning, production

    packet = script(store, cid, slot)
    validate_visuals(packet, visuals)
    stored = json.loads(store.db.execute("SELECT assignment FROM editorial_slot WHERE campaign=? AND id=?",
                                        (cid, slot)).fetchone()[0])
    preview = {"script_sha256": digest(packet), "visuals": visuals}
    if packet.get("previous_script_sha256"):
        preview["revised_wording"] = {
            "opening": packet["opening"], "scenes": {shot["scene"]: shot["say"] for shot in packet["shots"]},
        }
    version = planning.plan(store, cid, stored["angle"], weekly_slot=slot, presenter_preview=preview)
    manifest = production.render(store, cid, version)
    gate = autocheck.evaluate(store, cid, version)
    return {"version": version, "slot": slot, "status": "PRESENTER_PREVIEW", "decision": gate["decision"],
            "artifact": str(store.folder(cid, version)/"video.mp4"), "sha256": manifest["video_sha256"],
            "seconds": manifest["duration"], "script_sha256": digest(packet), "pickups": manifest["pickups"]}


def approve(store, cid, slot, expected, operator):
    if not operator.strip():
        raise ValueError("Select the exact script revision and identify its reviewer.")
    with store.tx():
        if digest(script(store, cid, slot)) != expected:
            raise ValueError("Select the exact script revision and identify its reviewer.")
        cur = store.db.execute("INSERT OR IGNORE INTO presenter_delivery VALUES(?,?,?,?,NULL)",
                               (cid, slot, expected, operator.strip()))
        if cur.rowcount:
            store.event(cid, "presenter.script_approved", {"slot": slot, "script_sha256": expected, "operator": operator.strip()})
    return handoff(store, cid, slot)


def current_recording(store, cid, slot, script_sha, recording_sha):
    return store.db.execute(
        "SELECT 1 FROM presenter_delivery WHERE campaign=? AND slot=? AND script_hash=? "
        "AND json_extract(receipt,'$.sha256')=?", (cid, slot, script_sha, recording_sha),
    ).fetchone() is not None


def receive(store, cid, slot, expected, path, rights_ref, *, replaces=None, reason=None, voice_pickup=None):
    current = handoff(store, cid, slot)
    if not current.get("approved_by") or current["script_sha256"] != expected:
        raise ValueError("Approve this exact script before receiving footage.")
    rights_ref = rights_ref.strip()
    if not rights_ref:
        raise ValueError("Identify the permission covering local editing of this recording.")
    pickup_sha = None
    if voice_pickup is not None:
        from . import presenter_listen

        if (not isinstance(voice_pickup, dict) or voice_pickup.get("format") != presenter_listen.PICKUP_FORMAT
                or (voice_pickup.get("campaign"), voice_pickup.get("slot"), voice_pickup.get("script_sha256"))
                != (cid, slot, expected)
                or not isinstance(voice_pickup.get("version"), str)
                or not isinstance(voice_pickup.get("replaces_sha256"), str)
                or replaces not in (None, voice_pickup["replaces_sha256"])):
            raise ValueError("Select a voice pickup for this exact campaign, slot, script and recording.")
        replaces = voice_pickup["replaces_sha256"]
        pickup_sha = digest(voice_pickup)
        reason = reason or "Thu lại lời theo phiếu " + pickup_sha
    reason = reason.strip() if reason is not None else None
    if (replaces is not None or reason is not None) and (
        not re.fullmatch(r"[a-f0-9]{64}", replaces or "") or not reason or len(reason) > 1000
    ):
        raise ValueError("Provide the replaced recording SHA-256 and a brief reason together.")
    source = Path(path).resolve(strict=True)
    sha = media.sha(source)
    if replaces == sha:
        raise ValueError("The replacement must have different recording bytes.")
    previous = current.get("recording")
    if previous and (previous["sha256"], previous["path"], previous["rights_ref"]) == (sha, str(source), rights_ref):
        if replaces is not None and (previous.get("replaces_sha256"), previous.get("replacement_reason")) != (replaces, reason):
            raise ValueError("The recording is already current under a different receipt.")
        if pickup_sha and previous.get("voice_pickup_sha256") != pickup_sha:
            raise ValueError("The recording is already current under a different voice pickup.")
        return current
    if (previous or {}).get("sha256") != replaces:
        raise ValueError("The approved slot has a different recording receipt. Use its current SHA-256 to replace it.")
    if pickup_sha:
        presenter_listen.require_current_pickup(store, cid, voice_pickup)
    video = media.stream(source, "video")
    media.stream(source, "audio")
    media.ff("-xerror", "-i", source, "-map", "0:v:0", "-map", "0:a:0", "-f", "null", "-")
    if media.sha(source) != sha:
        raise ValueError("Recording changed during media QA.")
    receipt = {"path": str(source), "sha256": sha, "seconds": media.duration(video),
               "width": video["width"], "height": video["height"], "rights_ref": rights_ref,
               "scope": "local_edit", "full_decode": True}
    if replaces is not None:
        receipt.update(replaces_sha256=replaces, replacement_reason=reason)
    if pickup_sha:
        receipt.update(voice_pickup_sha256=pickup_sha, voice_pickup_version=voice_pickup["version"],
                       voice_pickup_listening_receipt=voice_pickup["listening_receipt"])
    with store.tx():
        row = store.db.execute("SELECT receipt FROM presenter_delivery WHERE campaign=? AND slot=? AND script_hash=?",
                               (cid, slot, expected)).fetchone()
        if not row:
            raise ValueError("The approved script changed while checking the recording.")
        active = json.loads(row["receipt"]) if row["receipt"] else None
        if active != receipt:
            if active != previous:
                raise ValueError("The current recording changed while checking this take.")
            if pickup_sha:
                presenter_listen.require_current_pickup(store, cid, voice_pickup)
            if replaces is not None and store.db.execute(
                "SELECT 1 FROM event WHERE campaign=? AND kind='presenter.recording_replaced' "
                "AND json_extract(payload,'$.slot')=? AND json_extract(payload,'$.previous.sha256')=?",
                (cid, slot, sha),
            ).fetchone():
                raise ValueError("This recording was superseded earlier. Supply a fresh take.")
            store.db.execute("UPDATE presenter_delivery SET receipt=? WHERE campaign=? AND slot=?",
                             (json_text(receipt), cid, slot))
            lineage = {"slot": slot, "script_sha256": expected, "sha256": sha}
            if replaces is not None:
                lineage.update(previous=active, reason=reason)
                if pickup_sha:
                    lineage["voice_pickup_sha256"] = pickup_sha
                store.event(cid, "presenter.recording_replaced", lineage)
            else:
                store.event(cid, "presenter.recording_received", lineage)
            store.event(cid, "presenter.media_qa", {"slot": slot, **receipt})
            if pickup_sha:
                from .autocheck import route_feedback

                route_feedback(store, cid)
    return handoff(store, cid, slot)
