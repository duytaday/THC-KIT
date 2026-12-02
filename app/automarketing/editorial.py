"""Plan unique weekly deliverables from attributable topics and produce an exact planned slot."""
from collections import Counter
from contextlib import nullcontext
import hashlib
import json
from pathlib import Path
import re
import subprocess
from uuid import uuid4

from engine import media
from . import autocheck, autocheck_rules as rules, companions, intake, planning, production, publications
from .calendar_binding import workspace_draft_calendar
from .store import atomic_json, atomic_text, digest, identifier, json_text, load_json


STOP = set("va cho cua the a community cong dong qtc du lieu co trong theo ve mot voi nguoi cac nay de tu la hoc cach nhung lam viet nam minh hay quan tam".split())
PLATFORM = {"facebook": "facebook_page"}
VIDEO_PLATFORMS = {"facebook_page", "youtube", "instagram"}


def normal(text):
    return rules.text_key(text)


def reject(team, reason):
    return None, {"owner": team, "reason": reason}


def copy_identity(genre, scenes, copies):
    if genre == "video":
        material = [normal(s.get("line") or s.get("caption")) for s in scenes]
    else:
        material = sorted(set(normal(value) for value in copies.values()))
    return digest(material)


def presenter_destinations(campaign, account):
    return [d for d in campaign["destinations"]
            if d == "tiktok:" + account or d.partition(":")[0] in VIDEO_PLATFORMS]


def routes(campaign, genre, account):
    declared = campaign["destinations"]
    if genre == "video":
        allocated = "tiktok:" + account
        if allocated not in declared:
            return [], [allocated]
        return presenter_destinations(campaign, account), []
    wanted = [PLATFORM.get(v, v) for v in campaign["targets"]["written_channels"]]
    selected = [d for d in declared if d.partition(":")[0] in wanted]
    return selected, [p for p in wanted if all(d.partition(":")[0] != p for d in selected)]


def configure_presenter_route(store, cid, slot, destinations, calendar, operator, reason):
    """Add an explicitly selected editorial route to a presenter slot with no destinations."""
    from .diagnostics import account_route
    from .reconciliation import calendar_index

    operator, reason = operator.strip(), reason.strip()
    if not operator or not reason or len(operator) > 120 or len(reason) > 1000:
        raise ValueError("Identify the operator and reason for the slot route.")
    if not destinations or len(set(destinations)) != len(destinations):
        raise ValueError("Select distinct destinations for this presenter slot.")
    calendar = Path(calendar).resolve(strict=True)
    calendar_sha = media.sha(calendar)
    state, _ = calendar_index(calendar)
    brief = store.campaign(cid)
    with store.tx():
        row = store.db.execute("SELECT assignment FROM editorial_slot WHERE campaign=? AND id=?",
                               (cid, identifier(slot))).fetchone()
        assignment = json.loads(row["assignment"]) if row else {}
        if not assignment.get("presenter") or assignment["format"] != "video":
            raise ValueError("Select a planned presenter video slot.")
        eligible = set(presenter_destinations(brief, assignment["presenter"]["route"]))
        if not set(destinations) <= eligible:
            raise ValueError("Use a campaign account permitted for this slot and its presenter.")
        destinations = [d for d in brief["destinations"] if d in destinations]
        if assignment["destinations"]:
            prior = store.db.execute(
                "SELECT payload FROM event WHERE campaign=? AND kind='presenter.route_configured' "
                "AND json_extract(payload,'$.slot')=? ORDER BY seq DESC LIMIT 1", (cid, slot),
            ).fetchone()
            if prior and assignment["destinations"] == destinations:
                return json.loads(prior["payload"])
            raise ValueError("This slot already has a route. Use its assigned accounts.")
        copy = assignment["content"]["post_copy"]
        if any(not str(copy.get(d.partition(":")[0]) or "").strip() for d in destinations):
            raise ValueError("Prepare posting copy for every selected account before routing this slot.")
        checks = [account_route(state.get("accounts", []), target) for target in destinations]
        invalid = [f'{check["destination"]} ({check["status"]})' for check in checks if check["status"] != "CONFIGURED"]
        if invalid:
            raise ValueError("Verify the exact account in the calendar: " + ", ".join(invalid))
        if media.sha(calendar) != calendar_sha:
            raise ValueError("The account calendar changed. Inspect it again.")
        assignment["destinations"] = destinations
        assignment["missing_accounts"] = [item for item in assignment["missing_accounts"] if item not in destinations]
        receipt = {"slot": slot, "destinations": destinations, "missing_accounts": assignment["missing_accounts"],
                   "calendar": str(calendar), "calendar_sha256": calendar_sha, "operator": operator, "reason": reason}
        store.db.execute("UPDATE editorial_slot SET assignment=? WHERE campaign=? AND id=?",
                         (json_text(assignment), cid, slot))
        store.event(cid, "presenter.route_configured", receipt)
        return receipt


def consider(campaign, pack, genre):
    pid = identifier(pack["id"])
    if pack.get("brand", {}).get("name", "").strip().casefold() != campaign["brand"]["name"].strip().casefold():
        return reject("AutoResearch", "Chủ đề thuộc thương hiệu khác.")
    if pack.get("kind") == "TEST_BRIEF" and campaign.get("kind") != "TEST_BRIEF":
        return reject("AutoResearch", "Gói diễn tập chỉ được dùng trong chiến dịch thử.")
    if pack.get("kind") not in {"TEST_BRIEF", "CAMPAIGN_BRIEF", "EDITORIAL_PACK", "OPERATOR_BRIEF"}:
        return reject("AutoResearch", "Thiếu loại hồ sơ nguồn.")
    terms = intake.words(pack["topic"] + " " + " ".join(pack.get("keywords", []))) - STOP
    objective_terms = sorted(terms & intake.words(campaign["objective"]))
    audience_terms = sorted(terms & intake.words(campaign["audience"]))
    if not objective_terms and not audience_terms:
        return reject("AutoResearch", "Chủ đề chưa khớp mục tiêu hoặc nhu cầu người xem.")
    content = {key: pack[key] for key in ("topic", "angles", "sources")}
    content.update(scenes=[], post_copy={})
    article = pack.get("written_post", {})
    demo_scenes = []
    if genre == "text":
        wanted = [PLATFORM.get(x, x) for x in campaign["targets"]["written_channels"]]
        copies = article.get("post_copy", {})
        if (not article.get("title") or not wanted or not isinstance(copies, dict)
                or any(not isinstance(copies.get(p), str) or not copies[p].strip() for p in wanted)):
            return reject("AutoContent", "Thiếu bài viết độc lập cho các kênh trong brief.")
        if normal(article["title"]) not in {normal(pack["topic"]), *(normal(a["hook"]) for a in pack["angles"])}:
            return reject("AutoContent", "Tiêu đề bài viết cần gắn với chủ đề hoặc một hook đã duyệt.")
        content["post_copy"] = {p: copies[p] for p in wanted}
        references = set(article.get("source_ids", []))
    else:
        content.update(scenes=pack.get("scenes", []), post_copy=pack.get("post_copy", {}))
        if not content["scenes"]:
            return reject("AutoContent", "Thiếu kịch bản video.")
        demo_scenes = [s["id"] for s in content["scenes"] if s["treatment"] == "demo"]
        if demo_scenes and not campaign.get("presenter_profiles"):
            return reject("AutoDownload", "Cần recording thể hiện thao tác và kết quả cho cảnh demo.")
        if any(not s["sources"] for s in content["scenes"]):
            return reject("AutoResearch", "Còn cảnh chưa có nguồn.")
        duration = sum(s["seconds"] for s in content["scenes"])
        bounds = campaign["targets"].get("video_seconds")
        if bounds and not bounds[0] <= duration <= bounds[1]:
            return reject("AutoVideo", "Thời lượng kịch bản nằm ngoài khoảng của chiến dịch.")
        references = {sid for scene in content["scenes"] for sid in scene["sources"]}
    planning.validate({**campaign, **content}, allow_text_only=genre == "text")
    sources = {s["id"]: s for s in content["sources"]}
    if (not references or any(not rules.supported_source(sources.get(k)) for k in references)
            or not any(sources[k]["kind"] in {"primary", "user_confirmed"} for k in references)):
        return reject("AutoResearch", "Thiếu nguồn đã đối chiếu cho nội dung.")
    expiry = min((sources[k]["valid_until"] for k in references if sources[k].get("valid_until")), default=None)
    angle = max(content["angles"], key=lambda a: len(intake.words(a["hook"]) & set(objective_terms)))
    return {"pack": pid, "pack_sha256": digest(pack), "content": content, "source_ids": sorted(references),
            **({"demo_scenes": demo_scenes} if demo_scenes else {}),
            "topic_key": normal(content["topic"]), "copy_key": copy_identity(genre, content["scenes"], content["post_copy"]),
            "objective_terms": objective_terms, "audience_terms": audience_terms, "expires": expiry,
            "score": 3 * len(objective_terms) + len(audience_terms), "angle": angle["id"],
            "title": article["title"] if genre == "text" else angle["hook"]}, None


def slots(days):
    for day in days:
        groups = [("video", account, n) for account, n in sorted(day["original_videos"].items())]
        groups.append(("text", "", day["written_posts_shared"]))
        for genre, account, count in groups:
            for i in range(1, count + 1):
                sid = f'{day["day"]}-{genre}-{digest(account)[:10]}-{i}'
                yield sid, day["day"], genre, account


def brief_slot(row, assignment):
    return {**row, **({"presenter": assignment["presenter"]} if "presenter" in assignment else {}),
            "status": "PLANNED", "pack": assignment["pack"], "pack_sha256": assignment["pack_sha256"],
            **({"demo_scenes": assignment["demo_scenes"]} if assignment.get("demo_scenes") else {}),
            "topic": assignment["content"]["topic"], "title": assignment["title"], "selected_angle": assignment["angle"],
            "angles": assignment["content"]["angles"], "source_ids": assignment["source_ids"],
            "sources": [{k: s[k] for k in ("id","kind","uri","claim","verified_on") if k in s}
                        for s in assignment["content"]["sources"] if s["id"] in assignment["source_ids"]],
            "matched_objective": assignment["objective_terms"], "matched_audience": assignment["audience_terms"],
            "destinations": assignment["destinations"], "missing_accounts": assignment["missing_accounts"]}


def plan_week(store, cid, start, files=()):
    campaign = store.campaign(cid)
    week = intake.capacity(campaign, start)
    offers = {"video": [], "text": []}
    deferred = []
    packs = [campaign]
    for path in files:
        try:
            packs.append(load_json(path))
        except (OSError, ValueError) as exc:
            deferred.append({"pack": str(path), "format": "all", "owner": "AutoResearch",
                             "reason": "Không đọc được hồ sơ nguồn: " + str(exc)})
    seen = set()
    for pack in packs:
        sha = digest(pack)
        if sha in seen:
            continue
        seen.add(sha)
        for genre, candidates in offers.items():
            try:
                candidate, reason = consider(campaign, pack, genre)
            except (KeyError, ValueError, TypeError, AttributeError) as exc:
                candidate, reason = reject("AutoResearch", "Hồ sơ chủ đề chưa dùng được: " + str(exc))
            if candidate:
                candidates.append(candidate)
            else:
                name = pack.get("id", "?") if isinstance(pack, dict) else "?"
                deferred.append({"pack": name, "format": genre, **reason})
    for candidates in offers.values():
        candidates.sort(key=lambda c: (-c["score"], c["topic_key"], c["pack_sha256"]))
    output = []
    with store.tx():
        saved = {r["id"]: json.loads(r["assignment"]) for r in store.db.execute(
            "SELECT id,assignment FROM editorial_slot WHERE campaign=?", (cid,))}
        used_names, used_copies = set(), set()
        for assignment in saved.values():
            used_names.add((assignment["format"], assignment["topic_key"]))
            used_copies.add((assignment["format"], assignment["copy_key"]))
        for release in store.db.execute("SELECT spec FROM release WHERE campaign=? AND sha IS NOT NULL "
                                        "AND json_extract(spec,'$.presenter_preview') IS NULL", (cid,)):
            spec = json.loads(release["spec"])
            genre = spec.get("format","video")
            used_names.add((genre, normal(spec["topic"])))
            used_copies.add((genre, copy_identity(genre, spec["scenes"], spec["post_copy"])))
        for sid, day, genre, account in slots(week["days"]):
            assigned = saved.get(sid)
            dest, missing = routes(campaign, genre, account)
            profile = campaign.get("presenter_profiles", {}).get(account) if genre == "video" else None
            row = {"slot": sid, "day": day, "format": genre, "account": account or None}
            if not assigned:
                candidates = [c for c in offers[genre] if (genre, c["topic_key"]) not in used_names
                              and (genre, c["copy_key"]) not in used_copies
                              and (profile or not c.get("demo_scenes"))]
                usable = [c for c in candidates if not c["expires"] or c["expires"] >= day]
                for c in candidates:
                    if c not in usable:
                        ticket = {"pack": c["pack"], "format": genre, "owner": "AutoResearch",
                                  "reason": "Nguồn hết hiệu lực trước ngày sản xuất.", "expires": c["expires"]}
                        if ticket not in deferred:
                            deferred.append(ticket)
                if (not dest and not profile) or not usable:
                    needs_account = not dest and not profile
                    reason = "Bổ sung tài khoản trong phạm vi chiến dịch." if needs_account else "Bổ sung một chủ đề khác có nguồn cho suất này."
                    output.append({**row, "status": "NEEDS_ACCOUNT" if needs_account else "NEEDS_RESEARCH",
                                   "owner": "AutoPost" if needs_account else "AutoResearch", "action": reason, "missing_accounts": missing})
                    continue
                candidate = usable[0]
                assigned = {**candidate, "format": genre, "destinations": dest, "missing_accounts": missing}
                if profile:
                    assigned["presenter"] = {**profile, "route": account}
                store.db.execute("INSERT INTO editorial_slot VALUES(?,?,?,?,?,?,?)",
                                 (cid, sid, day, genre, assigned["topic_key"], assigned["copy_key"], json_text(assigned)))
                store.event(cid, "editorial.assigned", {"slot": sid, "pack_sha256": assigned["pack_sha256"], "format": genre})
                used_names.add((genre, assigned["topic_key"]))
                used_copies.add((genre, assigned["copy_key"]))
            output.append(brief_slot(row, assigned))
        coverage = dict(Counter(row["status"] for row in output))
        delivery = {**week, "campaign": cid, "kind": campaign.get("kind"), "slots": output, "coverage": coverage,
                    "deferred": deferred, "objective": campaign["objective"], "primary_metric": campaign["primary_metric"]}
        atomic_json(store.folder(cid) / "weeks" / (start.isoformat() + ".json"), delivery)
        atomic_json(store.folder(cid) / "week-plan.json", delivery)
    return delivery


def planning_feedback(store, cid, team=None):
    """Open planning issues for the most recently selected week, grouped by the action required."""
    path = store.folder(cid) / "week-plan.json"
    if not path.is_file():
        return []
    week = load_json(path)
    issues = [{**f, "week": week["from"]} for f in week.get("deferred", [])]
    grouped = {}
    for row in week.get("slots", []):
        if row["status"] == "NEEDS_RESEARCH":
            key = ("AutoResearch", row["format"], row["account"] or "")
            grouped.setdefault(key, []).append(row["slot"])
        for account in row["missing_accounts"]:
            grouped.setdefault(("AutoPost", row["format"], account), []).append(row["slot"])
    for (owner, genre, account), ids in grouped.items():
        issues.append({"owner": owner, "format": genre, "account": account, "slots": ids, "week": week["from"],
                       "reason": ("Bổ sung tài khoản đích trong brief." if owner == "AutoPost"
                                  else "Bổ sung chủ đề có nguồn cho các mục còn trống.")})
    return [i for i in issues if not team or i["owner"] == team]


def edit_input_config(slot, row, folder, *, catalog_sha=None):
    from .presenter_edit import read_components

    identities = {"script_sha256", "recording_sha256"}
    if (not isinstance(row, dict) or any(not isinstance(row.get(k), str)
                                         or not re.fullmatch(r"[0-9a-f]{64}", row[k]) for k in identities)):
        raise ValueError("Supply the approved script and recording SHA-256 for " + slot)
    keys = set(row) - identities
    if ("preset" not in keys
            or len({"srt", "asr_workspace"} & keys) != 1
            or keys - {"preset", "srt", "asr_workspace", "components"}
            or any(not isinstance(row[k], str) or not row[k].strip() for k in keys)):
        raise ValueError("For " + slot + ", specify preset, exactly one timing source and optional components.")
    files = {k: str((folder / row[k]).resolve(strict=True)) for k in keys}
    binding = {**{k: row[k] for k in identities}, "preset_sha256": media.sha(files["preset"])}
    if "srt" in files:
        binding["transcript_sha256"] = media.sha(files["srt"])
    components = read_components(Path(files["components"]), expected=catalog_sha) if "components" in files else []
    binding["components_sha256"] = digest(components) if components else None
    return {**files, "binding": binding}


def batch_edit_inputs(path, slots):
    path = Path(path).resolve(strict=True)
    data = load_json(path)
    if (not isinstance(data, dict) or set(data) != {"schema", "slots"} or type(data["schema"]) is not int or data["schema"] != 1
            or not isinstance(data["slots"], dict) or not data["slots"]
            or set(data["slots"]) - set(slots)):
        raise ValueError("Supply a THC inputs manifest with schema 1 and entries for selected presenter slots.")
    return {slot: edit_input_config(slot, row, path.parent) for slot, row in data["slots"].items()}


def single_edit_input(store, cid, slot, files, prior, frozen_folder):
    from . import presenter_edit, presenters

    packet = presenters.script(store, cid, slot)
    script_sha = digest(packet)
    row = store.db.execute(
        "SELECT receipt FROM presenter_delivery WHERE campaign=? AND slot=? AND script_hash=?",
        (cid, slot, script_sha),
    ).fetchone()
    if row is None or not row["receipt"]:
        raise ValueError("Use the current approved script and accepted recording for " + slot)
    recording = json.loads(row["receipt"])
    staged = None
    if not files.get("preset"):
        if prior:
            files = {**files, "preset": prior["preset"]}
        else:
            staged = presenters.prepared_preset(store, cid, slot)
            if not staged or staged["status"] != "PRESET_PREPARED":
                raise ValueError("Supply --preset or prepare the saved THC workspace style first.")
            files = {**files, "preset": staged["preset"]}
    catalog_sha = None
    if not files.get("components"):
        if prior is not None:
            if "components" in prior:
                files = {**files, "components": prior["components"]}
        else:
            pack = presenters.prepared_visual_pack(store, cid, slot, script_sha)
            catalog = presenters.visual_pack_catalog(pack)
            if catalog is not None:
                files = {**files, "components": str(catalog)}
                catalog_sha = pack["catalog_sha256"]
    cfg = edit_input_config(slot, {**files, "script_sha256": script_sha, "recording_sha256": recording["sha256"]},
                            Path.cwd(), catalog_sha=catalog_sha)
    expected = cfg["binding"]["preset_sha256"]
    if staged and staged["preset_sha256"] != expected:
        raise ValueError("The prepared THC preset changed after it was saved.")
    presenter_edit.preset_path(packet["profile"]["style_pack"], Path(cfg["preset"]), expected)
    if "srt" not in cfg:
        return cfg, None
    source = Path(cfg["srt"]).read_bytes()
    sha = cfg["binding"]["transcript_sha256"]
    if hashlib.sha256(source).hexdigest() != sha:
        raise ValueError("The SRT changed while being read.")
    presenter_edit.fit_timing(packet, source.decode("utf-8-sig"), recording["seconds"])
    if prior and prior["binding"].get("transcript_sha256") == sha:
        return {**cfg, "srt": prior["srt"]}, None
    target = frozen_folder / (sha + ".srt")
    return {**cfg, "srt": str(target)}, (target, source, sha)


def run_presenter_edit(store, cid, slot, delivery, cfg):
    from . import presenter_edit, presenter_transcript

    binding = cfg["binding"]
    if delivery["script_sha256"] != binding["script_sha256"]:
        return {"status": "THC_SCRIPT_CHANGED", "script_sha256": delivery["script_sha256"],
                "requested_script_sha256": binding["script_sha256"]}
    if delivery["recording"]["sha256"] != binding["recording_sha256"]:
        return {"status": "THC_RECORDING_CHANGED", "recording_sha256": delivery["recording"]["sha256"],
                "requested_recording_sha256": binding["recording_sha256"]}
    timing = None
    correction = cfg.get("transcript_repair")
    if correction:
        srt = Path(correction["srt"])
        timing = presenter_transcript.corrected_timing(store, cid, slot, correction["evidence_sha256"], srt)
        binding = {**binding, "transcript_sha256": correction["caption_sha256"]}
    elif "asr_workspace" in cfg:
        timing = presenter_transcript.prepare(store, cid, slot, Path(cfg["asr_workspace"]))
        if timing["status"] != "TRANSCRIPT_READY":
            return timing
        srt = Path(timing["captions"])
    else:
        srt = Path(cfg["srt"])
    components = Path(cfg["components"]) if "components" in cfg else None
    result = presenter_edit.edit(store, cid, slot, srt, Path(cfg["preset"]), components_path=components,
                                 timing=timing, batch_binding=binding)
    if timing:
        result["transcription"] = timing
    return result


def produce(store, cid, slot, companion, *, thc=None):
    row = store.db.execute("SELECT assignment FROM editorial_slot WHERE campaign=? AND id=?",
                           (cid, identifier(slot))).fetchone()
    if row is None:
        raise ValueError("Select a planned weekly slot. Resolve its feedback first.")
    selected = json.loads(row["assignment"])
    brief = store.editorial_brief(cid, slot)
    edit = None
    if selected["format"] == "text":
        payload = {"format": "text", "creative_id": brief["creative_id"], "title": selected["title"],
                   "source_ids": selected["source_ids"], "destinations": brief["destinations"], "post_copy": brief["post_copy"]}
        version = publications.create(store, cid, payload, store.root, weekly_slot=slot)
    elif "presenter" in selected:
        from .presenters import handoff
        delivery = handoff(store, cid, slot)
        version = delivery.get("version")
        correction = (thc or {}).get("transcript_repair", {})
        correction_pending = correction and not correction.get("applied_version")
        if (not version or correction_pending) and thc and delivery.get("recording"):
            edit = run_presenter_edit(store, cid, slot, delivery, thc)
            version = edit.get("version")
        elif version and thc:
            saved = store.db.execute("SELECT payload FROM event WHERE campaign=? AND kind='presenter.edit_rendered' "
                                     "AND json_extract(payload,'$.version')=? ORDER BY seq DESC LIMIT 1",
                                     (cid, version)).fetchone()
            if saved:
                edit = json.loads(saved["payload"])
        if not version:
            return {"slot": slot, "format": "video", "decision": edit["status"] if edit else delivery["status"],
                    **({"edit": edit} if edit else {}), "handoff": delivery,
                    "destinations": {}, "missing_accounts": selected["missing_accounts"]}
    else:
        version = planning.plan(store, cid, selected["angle"], weekly_slot=slot)
        production.render(store, cid, version)
    outcome = {"slot": slot, "version": version, "format": selected["format"],
               **({"edit": edit} if edit else {}), "missing_accounts": selected["missing_accounts"],
               "artifact": str(store.folder(cid, version) / ("post.txt" if selected["format"] == "text" else "video.mp4"))}
    try:
        companions.prepare_editorial(store, cid, version, companion)
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        if not edit or not edit.get("mp4"):
            raise
        return {**outcome, "decision": "THC_NEEDS_EDITORIAL", "destinations": {}, "error": str(exc)}
    gate = autocheck.evaluate(store, cid, version)
    return {**outcome, "decision": gate["decision"], "feedback": gate["feedback"],
            "destinations": {d: v["decision"] for d, v in gate["destinations"].items()}}


def week_slots(store, cid, start):
    store.campaign(cid)
    plan_path = store.folder(cid) / "weeks" / (start.isoformat() + ".json")
    if not plan_path.is_file():
        raise ValueError("Create the weekly plan with week --start first.")
    plan = load_json(plan_path)
    return plan_path.parent / "runs", {row["slot"]: row for row in plan["slots"]}


def initial_week_report(cid, start, slots, selected, companion, stage_drafts, thc_inputs):
    ids = list(dict.fromkeys(selected))
    if not ids or any(sid not in slots for sid in ids):
        raise ValueError("Select slot IDs from this campaign and week.")
    report = {"campaign": cid, "week": start.isoformat(), "companion": str(Path(companion).resolve()),
              "stage_drafts": stage_drafts, "items": [{"slot": sid, "status": "PENDING"} for sid in ids]}
    if thc_inputs is not None:
        report["thc_inputs"] = batch_edit_inputs(thc_inputs, [sid for sid in ids if slots[sid].get("presenter")])
    return report


def bind_week_inputs(store, cid, start, run_id, manifest=None, *, slot=None, files=None):
    """Add the first THC inputs for a selected, unfinished presenter slot."""
    from . import presenters

    runs, slots = week_slots(store, cid, start)
    run_id = identifier(run_id)
    path = runs / (run_id + ".json")
    if not path.is_file():
        raise ValueError("Select an existing weekly run.")
    worker = runs.parent / "jobs" / run_id
    job_file = worker / "worker.json"
    worker_lock = production.render_lock(worker) if job_file.is_file() else nullcontext()
    with worker_lock, production.render_lock(runs / "locks" / run_id):
        if job_file.is_file() and load_json(job_file)["state"] == "QUEUED":
            raise ValueError("The weekly worker is queued. Wait for it to finish before binding inputs.")
        report = load_json(path)
        if (report["campaign"], report["week"], report["run_id"]) != (cid, start.isoformat(), run_id):
            raise ValueError("The weekly report does not match this campaign and run.")
        selected = {row["slot"]: row for row in report["items"]}
        presenter_slots = [sid for sid in selected if slots.get(sid, {}).get("presenter")]
        saved = report.setdefault("thc_inputs", {})
        snapshot = None
        if manifest is not None:
            configs = batch_edit_inputs(manifest, presenter_slots)
        else:
            if slot not in presenter_slots:
                raise ValueError("Select a presenter slot in the saved weekly run.")
            cfg, snapshot = single_edit_input(store, cid, slot, files, saved.get(slot),
                                              runs / "transcripts" / run_id / slot)
            configs = {slot: cfg}
        added = {}
        for sid, cfg in configs.items():
            binding = cfg["binding"]
            script_sha = binding["script_sha256"]
            if (digest(presenters.script(store, cid, sid)) != script_sha
                    or not presenters.current_recording(store, cid, sid, script_sha, binding["recording_sha256"])):
                raise ValueError("Use the current approved script and accepted recording for " + sid)
            if sid in saved:
                original = {key: value for key, value in saved[sid].items() if key != "transcript_repair"}
                if original != cfg:
                    raise ValueError("This run already has different THC inputs for " + sid)
                continue
            if selected[sid]["status"] not in {"PENDING", "WAITING_FOR_SCRIPT_APPROVAL", "WAITING_FOR_RECORDING", "EDITING"}:
                raise ValueError("Select a slot still waiting for its first THC inputs: " + sid)
            added[sid] = cfg
        if added:
            if snapshot:
                target, source, sha = snapshot
                if not target.exists():
                    atomic_text(target, source.decode("utf-8"), newline="")
                if media.sha(target) != sha:
                    raise ValueError("The saved SRT differs from the bound transcript.")
            saved.update(added)
            atomic_json(path, report)
    return {"status": "THC_INPUTS_BOUND" if added else "ALREADY_BOUND", "run_id": run_id,
            "slots": list(configs), "added": list(added), "report": str(path)}


def bind_week_transcript(store, cid, start, run_id, slot, evidence, srt):
    """Attach a corrected SRT to the failed transcription in one saved weekly run."""
    from . import presenter_edit, presenter_transcript, presenters

    runs, slots = week_slots(store, cid, start)
    run_id, slot = identifier(run_id), identifier(slot)
    path = runs / (run_id + ".json")
    if slot not in slots or not path.is_file():
        raise ValueError("Select the weekly run and a presenter slot in that week.")
    worker = runs.parent / "jobs" / run_id
    worker_lock = production.render_lock(worker) if (worker / "worker.json").is_file() else nullcontext()
    with worker_lock, production.render_lock(runs / "locks" / run_id):
        report = load_json(path)
        if (report["campaign"], report["week"], report["run_id"]) != (cid, start.isoformat(), run_id):
            raise ValueError("The weekly report does not match this campaign and run.")
        cfg = report.get("thc_inputs", {}).get(slot)
        item = next((row for row in report["items"] if row["slot"] == slot), None)
        if not cfg or "asr_workspace" not in cfg or not item:
            raise ValueError("This slot has no saved Whisper input in the weekly run.")

        saved = cfg.get("transcript_repair", {})
        expected = saved.get("evidence_sha256") or item.get("edit", {}).get("evidence_sha256")
        if evidence != expected:
            raise ValueError("Select the Whisper evidence saved for this exact weekly slot.")
        source = Path(srt).read_bytes()
        caption_sha = hashlib.sha256(source).hexdigest()
        timing = presenter_transcript.corrected_timing(store, cid, slot, evidence, srt)
        binding = cfg["binding"]
        if any(timing[key] != binding[key] for key in ("script_sha256", "recording_sha256")):
            raise ValueError("The saved review belongs to a different script or recording.")
        if timing["caption_sha256"] != caption_sha:
            raise ValueError("The corrected SRT changed while being read.")
        if saved and saved["caption_sha256"] == caption_sha:
            if media.sha(saved["srt"]) != caption_sha:
                raise ValueError("The saved correction changed since it was bound.")
            return {"status": "TRANSCRIPT_BOUND", "run_id": run_id, "slot": slot,
                    "srt": saved["srt"], "caption_sha256": caption_sha, "evidence_sha256": evidence}
        if item["status"] != "NEEDS_TRANSCRIPT_REVIEW" and not (saved and item["status"] == "ERROR"):
            raise ValueError("Select a slot waiting for transcript review in this run.")
        delivery = presenters.handoff(store, cid, slot)
        if (delivery.get("version") or delivery["script_sha256"] != timing["script_sha256"]
                or delivery.get("recording", {}).get("sha256") != timing["recording_sha256"]):
            raise ValueError("Open the current presenter slot before binding a correction.")
        presenter_edit.fit_timing(load_json(delivery["script"]), source.decode("utf-8-sig"),
                                  delivery["recording"]["seconds"])
        frozen = runs / "transcripts" / run_id / slot / (caption_sha + ".srt")
        atomic_text(frozen, source.decode("utf-8"), newline="")
        bound = {"srt": str(frozen), "caption_sha256": caption_sha, "evidence_sha256": evidence}
        cfg["transcript_repair"] = bound
        atomic_json(path, report)
    return {"status": "TRANSCRIPT_BOUND", "run_id": run_id, "slot": slot, **bound}


def produce_week(store, cid, start, selected, companion, *, stage_drafts=False, resume=None, thc_inputs=None,
                 pause_requested=None):
    """Produce the selected weekly work and checkpoint it after every slot."""
    runs, by_id = week_slots(store, cid, start)
    run_id = identifier(resume) if resume else uuid4().hex
    path = runs / (run_id + ".json")
    companion = Path(companion).resolve()
    with production.render_lock(runs / "locks" / run_id):
        if resume:
            if selected or thc_inputs is not None or not path.is_file():
                raise ValueError("Resume an existing run by ID without changing its slot selection.")
            report = load_json(path)
            if (report["campaign"] != cid or report["week"] != start.isoformat()
                    or report.get("companion", str(companion)) != str(companion)
                    or stage_drafts and not report.get("stage_drafts", False)):
                raise ValueError("Use the original campaign, week, companion and mode when resuming.")
            ids = [row["slot"] for row in report["items"]]
            stage_drafts = report.get("stage_drafts", False)
        else:
            report = initial_week_report(cid, start, by_id, selected, companion, stage_drafts, thc_inputs)
            ids = [row["slot"] for row in report["items"]]
        if not ids or any(sid not in by_id for sid in ids):
            raise ValueError("Select slot IDs from this campaign and week.")
        calendar = workspace_draft_calendar(store, cid) if stage_drafts else None
        report.update(run_id=run_id, report=str(path), companion=str(companion), stage_drafts=stage_drafts,
                      calendar=str(calendar) if calendar else None, status="RUNNING",
                      attempt=report.get("attempt", 0) + 1)
        report.pop("counts", None)
        report.pop("handoff_counts", None)
        report.pop("paused_before_slot", None)
        atomic_json(path, report)
        for index, sid in enumerate(ids):
            if pause_requested and pause_requested():
                report["paused_before_slot"] = sid
                break
            slot = by_id[sid]
            item = report["items"][index] = {"slot": sid, "status": "RUNNING"}
            if slot["status"] != "PLANNED":
                item.update(status=slot["status"], owner=slot["owner"], action=slot["action"])
            else:
                atomic_json(path, report)
                try:
                    thc = report.get("thc_inputs", {}).get(sid)
                    result = produce(store, cid, sid, companion, **({"thc": thc} if thc else {}))
                except (ValueError, OSError, subprocess.SubprocessError) as exc:
                    item.update(status="ERROR", error=str(exc))
                else:
                    item.update(result, status=result["decision"])
                    applied = result.get("edit", {}).get("transcription", {})
                    if thc and result.get("version") and applied.get("status") == "CORRECTED_SRT":
                        thc["transcript_repair"]["applied_version"] = result["version"]
            if stage_drafts:
                item["handoff_status"] = "WAITING"
                if item["status"] in {"PASS", "PARTIAL"}:
                    atomic_json(path, report)
                    try:
                        staged = companions.handoff(store, cid, item["version"], companion, drafts_only=True)
                    except (ValueError, OSError, subprocess.SubprocessError) as exc:
                        item.update(handoff_status="ERROR", handoff_error=str(exc))
                    else:
                        item["handoff"] = staged
                        if staged["rows"]:
                            item["handoff_status"] = "PARTIAL" if staged["waiting"] or item["missing_accounts"] else "STAGED"
            atomic_json(path, report)
        rows = report["items"]
        report["counts"] = dict(Counter(item["status"] for item in rows))
        if stage_drafts:
            report["handoff_counts"] = dict(Counter(item.get("handoff_status", "PENDING") for item in rows))
        complete = all(item["status"] == "PASS" and (not stage_drafts or item["handoff_status"] == "STAGED") for item in rows)
        report["status"] = "PAUSED" if "paused_before_slot" in report else "COMPLETE" if complete else "NEEDS_ATTENTION"
        atomic_json(path, report)
    return report
