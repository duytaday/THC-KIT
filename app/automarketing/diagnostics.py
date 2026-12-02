"""Read-only checks for a local AMOS and AutoPost installation."""
import json
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import autocheck
from .companions import call_node
from .distribution import instant
from .editorial import presenter_destinations, routes as editorial_routes
from .install_companion import HERE, pending_changes
from .reconciliation import calendar_index, handoff_mismatches, native_status
from .store import digest, load_json


def executable(name, args, minimum=0):
    path = shutil.which(name)
    if not path:
        return {"ok": False, "reason": f"{name} is missing from PATH"}
    try:
        run = subprocess.run([path, *args], capture_output=True, text=True, encoding="utf-8",
                             errors="replace", timeout=10, check=True)
        version = run.stdout.splitlines()[0].strip()
        if minimum and int(version.lstrip("v").split(".")[0]) < minimum:
            return {"ok": False, "path": path, "version": version, "reason": f"Requires {name} {minimum}+"}
        return {"ok": True, "path": path, "version": version}
    except (OSError, subprocess.SubprocessError, IndexError, ValueError) as exc:
        return {"ok": False, "path": path, "reason": str(exc)}


def inspect(workspace, companion):
    root = Path(companion).resolve()
    state = Path(workspace).resolve()
    probe_sqlite = "import { DatabaseSync } from 'node:sqlite'; new DatabaseSync(':memory:').close(); console.log(process.version)"
    checks = {"node": executable("node", ["--input-type=module", "-e", probe_sqlite], 22),
              "ffmpeg": executable("ffmpeg", ["-version"]), "ffprobe": executable("ffprobe", ["-version"])}
    try:
        changes = [p.name for p in pending_changes(root)]
        checks["companion"] = {"ok": not changes, "files_to_update": changes}
    except (ValueError, OSError) as exc:
        checks["companion"] = {"ok": False, "reason": str(exc)}
    checks["workspace"] = {"ok": not state.is_relative_to(root) and
                           all(not p.exists() or p.is_dir() for p in (state, *state.parents)),
                           "path": str(state)}
    return {"result": "PASS" if all(c["ok"] for c in checks.values()) else "NEEDS_SETUP",
            "grader": str(HERE), "python": sys.executable, "companion": str(root), "checks": checks}


def account_route(accounts, destination):
    platform, _, name = destination.partition(":")
    if not name:
        raise ValueError(f"Expected platform:account for {destination}.")
    similar = [account for account in accounts if account.get("platform") == platform
               and isinstance(account.get("account"), str) and account["account"].casefold() == name.casefold()]
    route = {"destination": destination}
    if len(similar) > 1:
        route["status"] = "AMBIGUOUS_ACCOUNT"
    elif not similar:
        route["status"] = "ACCOUNT_MISSING"
    elif similar[0]["account"] != name:
        route.update(status="CASE_MISMATCH", registered_destination=platform + ":" + similar[0]["account"])
    elif similar[0].get("enabled") is not True:
        route["status"] = "ACCOUNT_DISABLED"
    elif similar[0].get("session") != "verified":
        route["status"] = "SESSION_UNVERIFIED"
    else:
        route["status"] = "CONFIGURED"
    return route


def route_check(store, cid, calendar, *, slot=None):
    """Inspect the exact campaign names against local connector account registrations."""
    brief = store.campaign(cid)
    scope = store.editorial_brief(cid, slot) if slot else brief
    path = Path(calendar).resolve(strict=True)
    state, _ = calendar_index(path)
    routes = [account_route(state.get("accounts", []), destination) for destination in scope["destinations"]]
    _, written = editorial_routes(brief, "text", "")
    return {"campaign": cid, "slot": slot, "calendar": str(path), "mode": "read_only_local",
            "status": "CONFIGURED" if routes and all(r["status"] == "CONFIGURED" for r in routes) else "ACTION_REQUIRED",
            "routes": routes, "written_channels_without_destination": written}


def presenter_preflight(store, cid, slot, calendar=None):
    """Find the next operator action for this exact weekly presenter slot."""
    from engine import media
    from . import presenter_edit, presenters
    from .production import validate_package

    brief = store.editorial_brief(cid, slot)
    packet = presenters.script(store, cid, slot)
    delivery = presenters.handoff_status(store, cid, slot, packet)
    words = "\n\n".join(shot["say"] for shot in presenters.spoken_shots(packet)) + "\n"
    read_aloud = Path(delivery["read_aloud"])
    try:
        prompt_current = (read_aloud.read_text(encoding="utf-8-sig") == words
                          and digest(load_json(delivery["script"])) == delivery["script_sha256"])
    except (OSError, ValueError):
        prompt_current = False
    if calendar is not None:
        calendar = Path(calendar).resolve(strict=True)
        state, _ = calendar_index(calendar)
        accounts = state.get("accounts", [])
    else:
        accounts = None
    allocated = "tiktok:" + packet["profile"]["route"]
    assigned = brief["destinations"]
    eligible = presenter_destinations(store.campaign(cid), packet["profile"]["route"])
    routes = []
    for destination in dict.fromkeys([*assigned, allocated, *eligible]):
        route = (account_route(accounts, destination) if accounts is not None
                 else {"destination": destination, "status": "UNCHECKED"})
        routes.append({**route, "assigned": destination in assigned, "allocated": destination == allocated,
                       "eligible_for_unassigned_slot": not assigned and destination in eligible})
    result = {"mode": "read_only_local", "campaign": cid, "slot": slot, "scope": brief["kind"],
              "title": packet["title"], "day": packet["day"], "status": delivery["status"],
              "script_sha256": delivery["script_sha256"], "script": delivery["script"] if prompt_current else None,
              "read_aloud": str(read_aloud) if prompt_current else None, "approved_by": delivery.get("approved_by"),
              "demos_to_capture": [{"scene": shot["scene"], "title": shot["title"]} for shot in packet["shots"]
                                   if shot["visual"] == "demo"],
              "thc_preset": delivery.get("thc_preset"), "routes": routes, "calendar": str(calendar) if calendar else None}
    if "thc_visual_pack" in delivery:
        result["thc_visual_pack"] = delivery["thc_visual_pack"]
    input_issues = presenters.edit_input_issues(delivery)
    if input_issues:
        result["edit_input_issues"] = input_issues
    if not prompt_current:
        return {**result, "status": "RECORDING_SHEET_UNAVAILABLE", "next_command": "presenter-brief"}
    if delivery["status"] == "WAITING_FOR_SCRIPT_APPROVAL":
        return {**result, "next_command": "presenter-approve"}
    if delivery["status"] == "WAITING_FOR_RECORDING":
        return {**result, "next_command": "presenter-receive"}
    recording = delivery["recording"]
    try:
        source_ok = media.sha(recording["path"]) == recording["sha256"]
    except OSError:
        source_ok = False
    result["recording"] = {key: recording[key] for key in ("path", "sha256", "seconds") if key in recording}
    result["recording"]["verified"] = source_ok
    jobs = presenter_edit.outstanding_jobs(store, cid, slot, delivery["script_sha256"], recording["sha256"]) if source_ok else []
    if jobs:
        result["edit_jobs"] = jobs
    active = [job for job in jobs if job["state"] == "RUNNING" or
              (job["state"] == "QUEUED" and not job.get("dispatch_overdue"))]
    if active:
        state = "THC_RENDER_ACTIVE" if any(job["state"] == "RUNNING" for job in active) else "THC_RENDER_QUEUED"
        return {**result, "status": state, "next_command": "presenter-status",
                **({"next_job_id": active[0]["job_id"]} if len(active) == 1 else {})}
    if delivery.get("version"):
        version = delivery["version"]
        row = store.release(cid, version)
        folder = store.folder(cid, version)
        try:
            validate_package(folder, row)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            return {**result, "version": version, "status": "CAMPAIGN_MASTER_UNAVAILABLE",
                    "reason": str(exc), "next_action": "Khôi phục bộ bàn giao đúng SHA hoặc xuất bản sửa mới."}
        gate = autocheck.latest(store, cid, version)
        result["master"] = {"version": version, "sha256": row["sha"], "mp4": str(folder / "video.mp4"),
                            "saved_autocheck": gate["decision"] if gate else None,
                            "saved_fingerprint": gate["fingerprint"] if gate else None}
        result["next_command"] = ("pilot-check" if brief["kind"] == "CAMPAIGN_BRIEF" and gate
                                  and gate["decision"] in {"PASS", "PARTIAL"} else "week-produce")
        return result
    draft = presenter_edit.local_review_draft(store, cid, slot, delivery)
    if draft:
        result["draft"] = draft
        if draft["status"] == "LOCAL_DRAFT_UNAVAILABLE":
            return {**result, "status": draft["status"],
                    "next_action": "Đối chiếu MP4, QC và biên nhận trong workspace của lượt dựng."}
        if draft["status"] == "QC_FAILED" or (draft["review"] or {}).get("verdict") == "REVISE":
            return {**result, "status": "LOCAL_DRAFT_NEEDS_REPAIR",
                    "next_action": "Mở báo cáo QC và yêu cầu sửa của đúng bản dựng THC."}
        verified_route = any(route["status"] == "CONFIGURED" and route["eligible_for_unassigned_slot"]
                             for route in routes)
        return {**result, "status": "REVIEWABLE_LOCAL_DRAFT", "next_command": "presenter-draft-review",
                **({"optional_handoff_command": "presenter-draft-handoff"} if verified_route else {})}
    if not source_ok:
        return {**result, "status": "RECORDING_UNAVAILABLE", "next_command": "presenter-receive"}
    if jobs:
        job = jobs[0]
        retry = job["state"] in {"INTERRUPTED", "QUEUED"}
        return {**result, "status": "THC_RENDER_WAITING_FOR_RETRY" if retry else "THC_RENDER_NEEDS_ATTENTION",
                "next_job_id": job["job_id"], "next_command": "presenter-resume" if retry else "presenter-status"}
    if input_issues:
        return {**result, "status": "EDIT_INPUTS_NEED_ATTENTION",
                "next_action": "Khôi phục tệp đúng SHA-256 hoặc cung cấp đầu vào thay thế bằng đối số được ghi."}
    return {**result, "status": "RECORDING_READY_TO_EDIT", "next_command": "presenter-edit"}


def pilot_check(store, cid, version, destination, companion):
    brief = store.campaign(cid)
    release = store.release(cid, version)
    spec = json.loads(release["spec"])
    report = {"campaign": cid, "version": version, "destination": destination,
              "asset_sha256": release["sha"], "release_state": release["state"],
              "mode": "read_only_local", "checks": {}}
    checks = report["checks"]
    scope_ok = brief.get("kind") == "CAMPAIGN_BRIEF" and destination in spec["destinations"]
    checks["scope"] = {"ok": scope_ok, "kind": brief.get("kind")}
    if not scope_ok:
        checks["scope"]["reason"] = "Bản này chưa nằm trong chiến dịch vận hành cho tài khoản đã chọn."

    setup = inspect(store.root, companion)
    checks["installation"] = {"ok": setup["result"] == "PASS", "checks": setup["checks"]}
    try:
        if store.held_version(cid, version):
            raise ValueError("Phiên bản đang được yêu cầu chỉnh sửa.")
        gate = autocheck.require_current(store, cid, version, [destination])
        checks["autocheck"] = {"ok": True, "fingerprint": gate["fingerprint"]}
    except (ValueError, OSError) as exc:
        gate = None
        checks["autocheck"] = {"ok": False, "reason": str(exc)}

    try:
        binding = load_json(store.folder(cid) / "autopost-binding.json")
        calendar = Path(binding["calendar"]).resolve(strict=True)
        policy = load_json(calendar.with_name(calendar.name + ".autocheck.json"))
        expected = {"calendar": str(calendar), "campaign": cid, "workspace": str(store.root),
                    "destinations": brief["destinations"]}
        if (binding != expected or not isinstance(policy, dict) or policy.get("schema") != 1
                or not isinstance(policy.get("campaigns"), dict) or policy["campaigns"].get(cid) != expected):
            raise ValueError("Hồ sơ gắn lịch không khớp với chiến dịch.")
        state, entries = calendar_index(calendar)
        checks["calendar"] = {"ok": True, "path": str(calendar)}
    except FileNotFoundError as exc:
        checks["calendar"] = {"ok": False, "reason": "Thiếu lịch hoặc hồ sơ gắn lịch.", "missing": exc.filename}
        return {**report, "result": "ACTION_REQUIRED"}
    except (OSError, ValueError, KeyError, TypeError) as exc:
        checks["calendar"] = {"ok": False, "reason": str(exc)}
        return {**report, "result": "ACTION_REQUIRED"}

    accounts = state.get("accounts", [])
    route = account_route(accounts, destination)
    matching = [account for account in accounts
                if destination == f'{account.get("platform")}:{account.get("account")}']
    checks["account"] = {**route, "ok": route["status"] == "CONFIGURED", "matching_records": len(matching)}
    key = "AC-" + digest([cid, version, destination])[:28] + "/d1"
    if key not in entries:
        checks["calendar_row"] = {"ok": False, "key": key, "reason": "Chưa có dòng bàn giao cho phiên bản và tài khoản này."}
        return {**report, "result": "ACTION_REQUIRED"}

    post, target = entries[key]
    row = native_status(key, post, target)
    if gate:
        mismatches = handoff_mismatches(cid, release, gate, destination, key, post, target)
        checks["handoff_identity"] = {"ok": not mismatches, "mismatches": mismatches}
        if mismatches:
            checks["handoff_identity"]["reason"] = "Dòng lịch lệch nội dung hoặc phiên bản đã qua AutoCheck."
            if gate["format"] == "video":
                checks["handoff_identity"]["expected_video_sha256"] = release["sha"]
                checks["handoff_identity"]["calendar_video_sha256"] = post.get("sha256")
    if row["destination"] != destination:
        checks["calendar_row"] = {"ok": False, "key": key, "reason": "Tài khoản trên dòng lịch không khớp."}
        return {**report, "result": "ACTION_REQUIRED"}
    if row["status"] != "QUEUED":
        checks["calendar_row"] = {"ok": False, **row, "reason": "Đối chiếu trạng thái hiện tại của dòng lịch trước khi gửi."}
        return {**report, "result": "ACTION_REQUIRED"}
    try:
        future = instant(row["scheduled_at"]) > datetime.now(timezone.utc)
    except ValueError:
        future = False
    checks["calendar_row"] = {"ok": future, **row}
    if not future:
        checks["calendar_row"]["reason"] = "Cần giờ đăng hợp lệ trong tương lai."
    if not all(check["ok"] for check in checks.values()):
        return {**report, "result": "ACTION_REQUIRED"}

    try:
        checks["submission_gate"] = call_node(companion, "pilot-check", store.root, {
            "calendar": str(calendar), "key": key, "destination": destination,
            "publishAt": row["scheduled_at"],
            "marker": {"campaign": cid, "version": version, "fingerprint": gate["fingerprint"]},
        })
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        checks["submission_gate"] = {"ok": False, "reason": str(exc)}
    return {**report, "result": "LOCAL_GATE_PASSED" if checks["submission_gate"]["ok"] else "ACTION_REQUIRED"}
