"""A portable, offline review page generated from the same SQLite ledger as the CLI."""
from html import escape
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import tempfile
from urllib.parse import quote
from engine import media
from . import autocheck, presenter_demo
from .measurement import report
from .store import atomic_json, atomic_text, digest, load_json
from .workflow import progress


NATIVE_LABELS = {
    "QUEUED":"Đã nhận vào lịch", "SUBMITTING":"Đang gửi", "SCHEDULED":"Đã hẹn giờ",
    "REPORTED_PUBLISHED":"AutoPost ghi đã đăng · chờ đối chiếu", "VERIFIED_PUBLIC":"Nền tảng xác nhận đã đăng",
    "BLOCKED":"Đang bị chặn", "FAILED":"Gửi lỗi", "EXCLUDED":"Đã loại", "AWAITING_REVIEW":"Chờ duyệt",
    "UNDER_REVIEW":"Nền tảng đang xét", "NEEDS_RECONCILIATION":"Cần đối chiếu", "UNKNOWN":"Chưa rõ",
    "CALENDAR_UNAVAILABLE":"Chưa đọc được lịch", "MISSING_FROM_CALENDAR":"Thiếu dòng trong lịch",
    "HANDOFF_MISMATCH":"Nội dung hoặc tài khoản khác phiếu", "STALE_HANDOFF":"Phiếu bàn giao đã cũ",
}

STALE_HANDOFF_LABELS = {
    "SUPERSEDED_RECORDING": "Phiếu đã cũ · đã thay bản quay",
    "CHANGES_REQUESTED": "Phiếu đã cũ · phiên bản cần sửa",
}


def native_status_label(row):
    if row["status"] == "STALE_HANDOFF" and row.get("reason") in STALE_HANDOFF_LABELS:
        return STALE_HANDOFF_LABELS[row["reason"]]
    return NATIVE_LABELS.get(row["status"], row["status"])


def esc(v):
    return escape(str(v),quote=True)


DEMO_STAGES = {"control": "Mục tiêu", "action": "Thao tác", "result": "Kết quả", "result_hold": "Giữ kết quả"}


LOCAL_DRAFT_LABELS = {
    "REVIEWABLE_NO_DESTINATION": "Bản dựng THC · chờ xem",
    "QC_FAILED": "Bản dựng THC cần sửa kỹ thuật",
    "LOCAL_DRAFT_UNAVAILABLE": "Cần kiểm lại tệp bản dựng THC",
}


def local_draft_label(draft):
    decision = draft.get("review")
    if decision:
        return {"READY": "Đã duyệt bản dựng THC", "REVISE": "Bản dựng THC cần sửa"}[decision["verdict"]]
    return LOCAL_DRAFT_LABELS[draft["status"]]


def local_draft_card(slot, draft):
    export = draft["export_id"]
    decision = draft.get("review")
    note = (f'<p><b>{esc(decision["reviewer"])}</b> · {esc(decision["note"])}</p>' if decision else "")
    repair = draft.get("repair")
    history = f'<p>Đã dựng lại cảnh <code>{esc(repair["scene"])}</code>.</p>' if repair else ""
    return (
        f'<article id="thc-draft-{esc(export)}">'
        f'<video controls preload="none" playsinline src="{esc(draft["mp4"])}"></video>'
        f'<div><h3>{esc(slot["title"])}</h3>'
        f'<p>{esc(local_draft_label(draft))}</p>{history}{note}'
        f'<p><small>Mã xuất <code>{esc(export)}</code><br>SHA-256 <code>{esc(draft["master_sha256"])}</code></small></p>'
        f'<a href="{esc(draft["mp4"])}">Mở MP4</a><a href="{esc(draft["qc"])}">Báo cáo kỹ thuật</a>'
        '</div></article>'
    )


def timecode(seconds):
    minutes, remainder = divmod(round(seconds*1000),60000)
    second, millis = divmod(remainder,1000)
    return f"{minutes:02d}:{second:02d}.{millis:03d}".rstrip("0").rstrip(".")


def video_range(value):
    return (isinstance(value,list) and len(value)==2
            and all(type(v) in (int,float) and math.isfinite(v) for v in value)
            and 0<=value[0]<value[1])


def review_jump(video_url, span, label):
    start, end = span
    href = f"{video_url}#t={start:.6f},{end:.6f}"
    return (f'<a class="review-jump" href="{esc(href)}" data-review-start="{start:.6f}">'
            f'{label} {timecode(start)}–{timecode(end)}</a>')


def narration_panel(review, video_url, expected_label="Kịch bản", *, initially_open=False):
    rows = []
    duration = review.get("duration_seconds")
    if type(duration) not in (int, float) or not math.isfinite(duration) or duration <= 0:
        return ""
    for group in review.get("mismatch_groups", []):
        if not isinstance(group, dict):
            continue
        span = group.get("listen_range_seconds")
        if not video_range(span) or span[0] >= duration:
            continue
        span = [span[0],min(span[1],duration)]
        estimated = " · Mốc ước lượng" if group.get("range_basis") == "estimated_between_asr_words" else ""
        rows.append(f'<li>{review_jump(video_url, span, "Nghe")}{estimated}<br>'
                    f'{esc(expected_label)} · {esc(group.get("expected") or "—")}<br>'
                    f'Whisper nhận · {esc(group.get("observed") or "—")}</li>')
    if not rows:
        return ""
    open_attribute = " open" if initially_open else ""
    return (f'<details class="narration-review"{open_attribute}><summary>{len(rows)} đoạn cần nghe lại</summary>'
            '<p>Whisper đánh dấu chỗ lệch. Nghe ở 1× để xác định nguyên nhân.</p>'
            f'<ol>{"".join(rows)}</ol></details>')


def bound_narration(store, cid, release, finding):
    observed = finding["observed"]
    if finding["rule"] != "native.audio_review" or not isinstance(observed, dict):
        return None
    evidence_sha = observed.get("evidence_sha256")
    if not isinstance(evidence_sha, str) or not re.fullmatch(r"[0-9a-f]{64}", evidence_sha):
        return None
    try:
        evidence = autocheck.audio_evidence_file(store, cid, evidence_sha).read_bytes()
        if sha256(evidence).hexdigest() != evidence_sha:
            return None
        packet = json.loads(evidence)
        review = packet["listening_review"]
        if (packet["sha256"] != release["sha"] or review["format"] != autocheck.rules.NARRATION_REVIEW
                or len(review["mismatch_groups"]) != observed["mismatch_count"]):
            return None
        source = json.loads(store.release(cid, release["id"])["spec"])["source"]
        if (packet["script_sha256"] != source["script_sha256"] or packet["captions_sha256"] != source["captions"]):
            return None
        current = autocheck.latest_presenter_audio(store, cid, packet)
        if (not current or current["evidence_sha256"] != evidence_sha
                or current.get("normalizer") != autocheck.rules.NARRATION_RULE or current["verdict"] != "REWORK"):
            return None
        version_folder = store.folder(cid, release["id"])
        if (media.sha(version_folder/"video.mp4") != release["sha"]
                or media.sha(version_folder/"captions.srt") != packet["captions_sha256"]):
            return None
        return review
    except (OSError, ValueError, KeyError, TypeError):
        return None


def feedback_item(finding, video_url, narration=None):
    observed = finding["observed"]
    text = ""
    details = ""
    if finding["rule"] == "native.demo_evidence" and isinstance(observed,dict):
        label = {"UNREVIEWED":"Chờ kiểm hình", "UNMAPPED":"Chưa xác định mốc của cảnh",
                 "REWORK":"Cần sửa demo"}.get(observed.get("evidence"),"Cần kiểm demo")
        text = f'<strong>{label}</strong> · {esc(observed.get("claim",""))}'
        for stage, note in observed.get("failed",{}).items():
            text += f'<br>{esc(DEMO_STAGES.get(stage,stage))} · {esc(note)}'
    elif finding["rule"] == "native.audio_review" and isinstance(observed, dict):
        text = "<strong>Cần nghe lại lời thoại</strong>"
        differences = observed.get("confirmed_differences", [])
        if differences:
            text = "<strong>Cần sửa lời thoại</strong>"
            pickup = finding.get("voice_pickup", {}).get("confirmed")
            for item in pickup or differences:
                span = item.get("master_range_seconds") or item["range_seconds"]
                jump = review_jump(video_url, span, "Tới") if narration and video_url and video_range(span) else ""
                text += f'<br>{jump} {esc(item["note"])}'
                for shot in item.get("approved_lines", []):
                    text += f'<br>{esc(shot["scene"])} · {esc(shot["say"])}'
        elif observed.get("review_status") == "INCONCLUSIVE":
            text = "<strong>Phiếu nghe còn đoạn chưa chốt</strong>"
        details = narration_panel(narration, video_url) if narration and video_url else ""
        if not details:
            details = "<p>Chạy lại kiểm lời để lấy mốc nghe từ đúng bản xuất.</p>"
    elif observed is not None:
        details = f'<details><summary>Chi tiết phiếu</summary>{esc(observed)}</details>'
    ranges = finding.get("master_ranges",[])
    links = []
    if video_url and isinstance(ranges,list):
        for span in ranges:
            if video_range(span):
                links.append(review_jump(video_url, span, "Tới"))
    navigation = f'<div class="scene-times">{" ".join(links)}</div>' if links else ""
    observation = f'<div>{text}</div>' if text else ""
    return (f'<li><b>{esc(finding["team"])}</b> · {esc(finding["location"])}{observation}'
            f'{navigation}<div><small>{esc(finding["fix"])}</small></div>{details}</li>')


def review_resource(folder, relative, filename, packet_sha, expected):
    href = relative+filename
    source = folder/href
    if not source.is_file():
        raise FileNotFoundError(source)
    # Chrome's Windows file handler can reject absolute paths at MAX_PATH.
    if os.name != "nt" or len(str(source)) < 260:
        return href
    payload = source.read_bytes()
    if sha256(payload).hexdigest() != expected:
        raise ValueError("Scene review image changed.")
    short_href = f"review-assets/{packet_sha}/{filename}"
    target = folder/short_href
    if not target.is_file() or target.read_bytes() != payload:
        target.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=target.parent,delete=False) as handle:
            temp = target.parent/handle.name
            try:
                handle.write(payload)
                handle.close()
                temp.replace(target)
            finally:
                temp.unlink(missing_ok=True)
    return short_href


def demo_packets(folder, base, release, requests, reviews):
    rows = []
    for scene, prepared in requests.items():
        checked = reviews.get(scene,{})
        sha = checked.get("request_sha256") or prepared["request_sha256"]
        if not isinstance(sha,str) or not re.fullmatch(r"[a-f0-9]{64}",sha):
            continue
        relative = f"{base}demo-review/{sha}/"
        try:
            packet = load_json(folder/relative/"request.json")
            if (digest(packet)!=sha or packet["scene"]!=scene or packet["version"]!=release["id"]
                    or packet["sha256"]!=release["sha"] or packet["manifest_sha256"]!=release["manifest_sha"]):
                continue
        except (OSError,ValueError):
            continue
        state = {"PASS":"Đã kiểm hình", "REWORK":"Cần sửa hình"}.get(checked.get("verdict"),"Chờ kiểm hình")
        if packet["scope"]=="fixture":
            state += " · thử nghiệm"
        pairs = []
        for stage in presenter_demo.SAMPLES:
            sample = packet["samples"][stage]
            try:
                source, master = [review_resource(folder,relative,name,sha,sample["files"][name])
                                  for name in (f"{stage}-source.png",f"{stage}-master.png")]
                pair = f'<a href="{source}">Ảnh nguồn</a><a href="{master}">Ảnh trên MP4</a>'
            except (OSError,ValueError):
                pair = "Ảnh cần được tạo lại."
            pairs.append(f'<li>{DEMO_STAGES[stage]} · {timecode(sample["master_at"])} · {pair}</li>')
        rows.append(f'<details class="demo-packet"><summary>{esc(scene)} · {esc(state)}</summary>'
                    f'<ul>{"".join(pairs)}</ul><a href="{relative}request.json">Hồ sơ kiểm cảnh</a></details>')
    return "".join(rows)


REVIEW_NAVIGATION = """
document.addEventListener('click', event => {
  const link = event.target.closest('a[data-review-start]');
  if (!link || event.defaultPrevented || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
  const player = link.closest('article')?.querySelector('video');
  if (!player) return;
  event.preventDefault();
  const start = Number(link.dataset.reviewStart);
  player.dataset.reviewStart = link.dataset.reviewStart;
  const seek = () => {
    if (player.dataset.reviewStart !== link.dataset.reviewStart) return;
    if (!Number.isFinite(start) || start < 0 || start >= player.duration) return;
    player.pause();
    player.currentTime = start;
    player.focus({preventScroll:true});
    player.scrollIntoView({block:'nearest'});
  };
  if (player.readyState >= 1) seek();
  else player.addEventListener('loadedmetadata', seek, {once:true});
});
"""


def dashboard(store, cid, *, week_start=None):
    folder = store.folder(cid)
    week_key = week_start.isoformat() if week_start else None
    week_path = folder / "weeks" / (week_key + ".json") if week_key else folder / "week-plan.json"
    if week_key and not week_path.is_file():
        raise ValueError("No saved weekly plan for " + week_key + ".")
    report_name = f"report-week-{week_key}.json" if week_key else "report.json"
    info = report(store,cid)
    info["workflow"] = {r["id"]: progress(store, cid, r, info["native_destinations"]) for r in info["releases"]}
    changes = [json.loads(e["payload"]) for e in info["events"] if e["kind"] == "team.auto_repaired"]
    info["automatic_repairs"] = changes
    info["open_feedback"] = autocheck.feedback(store, cid)
    pending = {}
    for item in info["open_feedback"]:
        pending.setdefault(item["version"], []).append(item)
    requests, reviews = {}, {}
    for event in info["events"]:
        if event["kind"] in {"presenter.demo_prepared","presenter.demo_checked"}:
            row = json.loads(event["payload"])
            collection = requests if event["kind"] == "presenter.demo_prepared" else reviews
            collection.setdefault(row["version"], {})[row["scene"]] = row
    week = load_json(week_path) if week_path.is_file() else {}
    if "slots" in week:
        originals = {r["slot"]: r["id"] for r in store.db.execute(
            "SELECT id, json_extract(spec,'$.weekly_slot') AS slot FROM release WHERE campaign=? AND sha IS NOT NULL "
            "AND json_extract(spec,'$.weekly_slot') IS NOT NULL AND json_extract(spec,'$.experiment_id') IS NULL "
            "AND json_extract(spec,'$.repair_of') IS NULL AND json_extract(spec,'$.scene_repair_of') IS NULL "
            "AND json_extract(spec,'$.presenter_preview') IS NULL", (cid,))}
        previews = {(r["slot"], r["script_sha"]): r["id"] for r in store.db.execute(
            "SELECT id,json_extract(spec,'$.weekly_slot') AS slot,"
            "json_extract(spec,'$.presenter_preview.script_sha256') AS script_sha FROM release WHERE campaign=? AND sha IS NOT NULL "
            "AND json_extract(spec,'$.presenter_preview') IS NOT NULL ORDER BY rowid", (cid,))}
        for item in week["slots"]:
            if item.get("presenter"):
                from .presenters import edit_input_issues, handoff
                delivery = handoff(store, cid, item["slot"])
                item["presenter_status"] = delivery["status"]
                item["presenter_script_sha256"] = delivery["script_sha256"]
                if delivery.get("route"):
                    for key in ("destinations", "missing_accounts"):
                        item[key] = delivery["route"][key]
                for key in ("presenter_sheet", "read_aloud"):
                    item[key] = Path(delivery[key]).relative_to(folder).as_posix()
                preset = delivery.get("thc_preset")
                if preset and preset["status"] == "PRESET_PREPARED":
                    item["thc_preset"] = {**preset, "preset": Path(preset["preset"]).relative_to(folder).as_posix()}
                pack = delivery.get("thc_visual_pack")
                if pack:
                    catalog = Path(pack["catalog"]).relative_to(folder).as_posix()
                    item["thc_visual_pack"] = {**pack, "catalog": catalog}
                issues = edit_input_issues(delivery)
                if issues:
                    item["thc_input_issues"] = [{**issue, "path": Path(issue["path"]).relative_to(folder).as_posix()}
                                               for issue in issues]
                item.pop("release", None)
                if delivery.get("version"):
                    item["release"] = delivery["version"]
                elif delivery.get("recording"):
                    from .presenter_edit import local_review_draft

                    draft = local_review_draft(store, cid, item["slot"], delivery)
                    if draft:
                        item["thc_review"] = {**draft, **{
                            key: quote(Path(os.path.relpath(draft[key], folder)).as_posix())
                            for key in ("mp4", "qc") if key in draft
                        }}
                preview = previews.get((item["slot"], delivery["script_sha256"]))
                if preview:
                    item["preview"] = preview
            elif item["slot"] in originals:
                item["release"] = originals[item["slot"]]
        info["editorial_week"] = week
    atomic_json(folder / report_name, info)
    if not week_key:
        atomic_json(folder / "next-experiment.json", info["next_experiment"])
    cards = []
    for r in reversed(info["releases"]):
        base = "versions/" + r["id"] + "/"
        video_url = base+"video.mp4" if r["sha"] and r["format"]=="video" else ""
        media = (f'<video controls preload="metadata" playsinline poster="{base}thumbnail.jpg" src="{video_url}"></video>'
                 if video_url else "")
        links = [("storyboard.json","Kịch bản và phân cảnh")]
        if r["sha"]:
            links.extend([("post-copy.json","Nội dung đăng"),("package.json","Bộ bàn giao")])
            if r["format"]=="video":
                links.extend([("qa.json","Kiểm tra MP4"),("thumbnail.jpg","Ảnh bìa")])
            elif r["format"]=="text":
                links.insert(0, ("post.txt", "Đọc bài viết"))
            elif r["format"]=="image":
                design=next((name for name in ("design.jpg","design.png") if (folder/base/name).is_file()),None)
                if design:
                    media=f'<img width="240" alt="Thiết kế bài đăng" src="{base}{design}">'
        folder_version = store.folder(cid, r["id"])
        if (folder_version/"autocheck.json").is_file():
            links.append(("autocheck.json","Phiếu AutoCheck"))
        if (folder_version / "autocontent.json").is_file():
            links.append(("autocontent.json","Caption từng kênh"))
        if (folder_version / "autopost-receipt.json").is_file():
            links.append(("autopost-receipt.json","Phiếu nhận của AutoPost"))
        flow = info["workflow"][r["id"]]
        steps = "".join(f'<li><b>{esc(item["name"])}</b> · {esc(item["evidence"])}</li>' for item in flow["stages"])
        open_items = pending.get(r["id"], [])
        repairs = "".join(feedback_item(f,video_url,bound_narration(store,cid,r,f)) for f in open_items)
        packets = demo_packets(folder,base,r,requests.get(r["id"],{}),reviews.get(r["id"],{}))
        targets="".join(f'<li>{esc(t["destination"])} · {esc(NATIVE_LABELS.get(t["status"], t["status"]))}</li>'
                        for t in info["native_destinations"] if t["release"] == r["id"] and t["scope"] == "campaign")
        successors = [v["version"] for v in changes if v["parent"] == r["id"]]
        follow = " ".join(f'<a href="#{esc(v)}">Xem bản sửa {esc(v)}</a>' for v in successors)
        resolved = successors and not open_items and flow["action"] in {"PARTIAL", "REWORK"}
        heading = "Đã sửa ở phiên bản sau" if resolved else flow["title"]
        instruction = "" if resolved else f'<p>{esc(flow["instruction"])}</p>'
        cards.append(f'<article id="{esc(r["id"])}">{media}<div><h3>{esc(heading)}</h3>{instruction}{follow}'
                     + (f'<ul>{repairs}</ul>' if repairs else '') + (f'<ul>{targets}</ul>' if targets else '')
                     + packets
                     + f'<p><small>{esc(r["creative"])} · {esc(r["id"])}</small></p>'
                     + " ".join(f'<a href="{base}{href}">{label}</a>' for href,label in links)
                     + f'<details><summary>Luồng của phiên bản này</summary><ol>{steps}</ol></details></div></article>')
    def table(head,rows):
        if not rows:
            return "<p>Chưa có dữ liệu.</p>"
        return "<div class=scroll><table><thead><tr>" + "".join("<th>"+esc(h)+"</th>" for h in head) + "</tr></thead><tbody>" + "".join(
            "<tr>"+"".join("<td>"+esc(x if x is not None else "Chưa có số liệu")+"</td>" for x in row)+"</tr>" for row in rows)+"</tbody></table></div>"
    week_panel = ""
    local_drafts = []
    if "slots" in week:
        rows = []
        sheets = []
        for slot in week["slots"]:
            if slot["status"] == "PLANNED":
                version = slot.get("release")
                status = info["workflow"][version]["title"] if version else "Chờ sản xuất"
                if slot.get("presenter"):
                    if not version:
                        status = {"WAITING_FOR_SCRIPT_APPROVAL":"Chờ duyệt kịch bản", "WAITING_FOR_RECORDING":"Chờ bản quay",
                                  "EDITING":"Đã nhận bản quay · chờ bản dựng THC"}.get(slot["presenter_status"], status)
                    draft = slot.get("thc_review")
                    review_link = ""
                    if draft:
                        status = local_draft_label(draft)
                        if draft.get("export_id"):
                            review_link = f' · <a href="#thc-draft-{esc(draft["export_id"])}">Xem bản dựng THC</a>'
                            local_drafts.append(local_draft_card(slot, draft))
                    elif version:
                        review_link = f' · <a href="#{esc(version)}">Xem bản dựng THC</a>'
                    issues = slot.get("thc_input_issues", [])
                    if issues and not (version or draft) and slot["presenter_status"] == "EDITING":
                        status = "Cần kiểm đầu vào dựng THC"
                    label = slot["presenter"]["presenter"] + " · " + slot["title"]
                    preview = f' · <a href="#{esc(slot["preview"])}">Xem video nháp</a>' if slot.get("preview") else ""
                    preset = slot.get("thc_preset")
                    style = (f' · <a href="{esc(preset["preset"])}">{esc(preset["name"])} v{preset["version"]}</a>'
                             if preset else "")
                    pack = slot.get("thc_visual_pack")
                    visual_pack_link = ""
                    if pack and pack["status"] == "VISUAL_PACK_BOUND":
                        visual_pack_link = f' · <a href="{esc(pack["catalog"])}">Thẻ minh họa ({len(pack["cards"])} cảnh)</a>'
                    input_details = ""
                    if issues:
                        unavailable = {"MISSING": "Thiếu tệp", "CHANGED": "Tệp đã thay đổi", "UNAVAILABLE": "Không đọc được tệp"}
                        items = "".join(f'<li>{esc(unavailable[issue["status"].rsplit("_", 1)[-1]])} · '
                                        f'<code>{esc(issue["path"])}</code></li>' for issue in issues)
                        input_details = f'<details><summary>Kiểm đầu vào dựng</summary><ul>{items}</ul></details>'
                    next_step = {
                        "WAITING_FOR_SCRIPT_APPROVAL": "Kiểm lời đọc rồi xác nhận kịch bản bằng presenter-approve.",
                        "WAITING_FOR_RECORDING": "Quay theo lời đã duyệt rồi nộp bản quay bằng presenter-receive.",
                    }.get(slot["presenter_status"])
                    recording_details = ""
                    if next_step:
                        recording_details = (f'<details><summary>{esc(status)}</summary><p>{esc(next_step)}</p>'
                                             f'<p>Suất quay · <code>{esc(slot["slot"])}</code><br>'
                                             f'SHA-256 kịch bản · <code>{esc(slot["presenter_script_sha256"])}</code></p></details>')
                    sheets.append(f'<li><a href="{esc(slot["presenter_sheet"])}">{esc(label)}</a>'
                                  f' · <a href="{esc(slot["read_aloud"])}">Lời đọc (.txt)</a>{preview}{style}'
                                  f'{visual_pack_link}{review_link}{recording_details}{input_details}</li>')
                rows.append([slot["day"], "Video" if slot["format"] == "video" else "Bài viết", slot["title"],
                             ", ".join(slot["destinations"]), status])
        count = week["coverage"]
        week_panel = (f'<section><h2>Lịch nội dung từ {esc(week["from"])} đến {esc(week["through"])}</h2>'
                      f'<p>{len(rows)} mục đã có chủ đề · {count.get("NEEDS_RESEARCH", 0)} mục chờ nguồn · '
                      f'{count.get("NEEDS_ACCOUNT", 0)} mục chờ tài khoản</p>'
                      + table(["Ngày", "Loại", "Nội dung", "Kênh đã khai báo", "Trạng thái"], rows))
        missing = sorted({d for s in week["slots"] for d in s["missing_accounts"]})
        if sheets:
            week_panel += "<h3>Kịch bản cho người quay</h3><ul>" + "".join(sheets) + "</ul>"
        if missing:
            week_panel += '<p>AutoPost cần xác nhận tài khoản cho ' + esc(", ".join(missing)) + '.</p>'
        work_items = []
        for slot in week["slots"]:
            medium = "Video" if slot["format"] == "video" else "Bài viết"
            if slot["status"] != "PLANNED":
                work_items.append([slot["day"], medium, slot["slot"], slot["owner"], slot["action"],
                                   (", ".join(slot["missing_accounts"]) if slot["owner"] == "AutoPost" else slot.get("account")) or "—"])
            if slot["missing_accounts"] and slot.get("owner") != "AutoPost":
                work_items.append([slot["day"], medium, slot["slot"], "AutoPost", "Bổ sung tài khoản còn thiếu.",
                                   ", ".join(slot["missing_accounts"])])
        if work_items:
            week_panel += '<details><summary>Việc cần xử lý theo ngày</summary>' + table(
                ["Ngày", "Loại", "Mã mục", "Team", "Việc cần làm", "Tài khoản"], work_items) + '</details>'
        if week["deferred"]:
            week_panel += '<details><summary>Hồ sơ chủ đề cần bổ sung</summary>' + table(
                ["Hồ sơ", "Loại", "Team", "Cần bổ sung"],
                [[r["pack"], r["format"], r["owner"], r["reason"]] for r in week["deferred"]]) + '</details>'
        source_url = quote(week_path.relative_to(folder).as_posix())
        week_panel += f'<a href="{esc(source_url)}">Xem nguồn, các góc tiếp cận và mã từng mục</a></section>'
    corrected = ""
    if changes:
        corrected = "<h2>Phiếu đã được team sửa tự động</h2>" + table(
            ["Team", "Vị trí", "Trước", "Sau", "Nguồn đối chiếu", "Bản sửa"],
            [[e["team"], e["location"], e["before"], e["after"], ", ".join(r["id"] for r in e["sources"]), e["version"]]
             for e in changes])
    ks = info["counts"]
    stats = "".join(f'<div><b>{ks[k]}</b><span>{label}</span></div>' for k,label in [
        ("original_videos","Video gốc đã dựng"),("native_scheduled","Đích đã hẹn giờ"),
        ("native_reported_public","Đích chờ đối chiếu bài đăng"),("public_confirmations","Bài công khai đã xác minh")])
    trial_states = {"PENDING":"Chờ diễn tập","ACCEPTED_TEST":"Đã nhận trong mô phỏng","PROCESSING_TEST":"Đang xử lý trong mô phỏng","PUBLISHED_TEST":"Đã hoàn tất diễn tập"}
    dest = table(["Đợt","Đích","Kết quả diễn tập","Lần gửi"],[[x["batch"],x["dest"],trial_states.get(x["status"],x["status"]),x["attempts"]] for x in info["destinations"]])
    native = table(["Phiên bản","Tài khoản","Trạng thái","Giờ hẹn","ID bài","Lần xác minh"],
                   [[r["release"],r["destination"],native_status_label(r),
                     r.get("scheduled_at") or "—",r.get("provider_id") or "—",r.get("verified_at") or "—"]
                    for r in info["native_destinations"] if r["scope"] == "campaign"])
    native_test_rows = [[r["release"], r["destination"], native_status_label(r)]
                        for r in info["native_destinations"] if r["scope"] == "test"]
    draft_rows = [[r["release"], r["destination"], native_status_label(r)]
                  for r in info["native_destinations"] if r["scope"] == "workspace"]
    draft_panel = ("<h3>Bản nháp trong lịch cục bộ</h3>"
                   + table(["Phiên bản", "Tài khoản dự kiến", "Trạng thái"], draft_rows)) if draft_rows else ""
    test_calendar = ""
    if native_test_rows:
        test_calendar = "<h3>Lịch AutoPost dùng để thử</h3>" + table(["Phiên bản", "Tài khoản", "Trạng thái"], native_test_rows)
    experiment_cards = []
    for trial in info["experiments"]:
        scope = "Diễn tập" if trial["scope"] == "fixture" else "Chiến dịch"
        outcome = {"verified_community_joins": "Thành viên đã xác minh", "qualified_participants": "Người đủ điều kiện",
                   "clicks": "Lượt nhấp", "engaged": "Lượt tương tác", "enrolments": "Lượt đăng ký"}[trial["metric"]]
        rows = [[arm, data["release"], data.get("publication"), data.get("window_end"), data["status"],
                 data["views"], data[trial["metric"]], data["per_1000_views"]]
                for arm, data in trial["arms"].items()]
        comparisons = " ".join(f'<a href="#{esc(data["release"])}">Xem bản {arm}</a>'
                               for arm, data in trial["arms"].items())
        follow = trial["follow_up"]
        next_step = ""
        if follow:
            factor = {"opening":"Mở đầu","cta":"Lời kêu gọi hành động"}[follow["factor"]]
            next_step = (f'<details><summary>Đề xuất thử tiếp · {factor}</summary><p>{esc(follow["hypothesis"])}</p>'
                         f'<p>Giữ cố định {esc(", ".join(follow["keep_fixed"]))}. Xác định nhóm đo mới trước khi chạy.</p></details>')
        experiment_cards.append(
            f'<section><h3>{esc(scope)} · {esc(trial["destination"])}</h3><p>{esc(trial["hypothesis"])}</p>'
            f'<p>{esc(trial["cohort"])} · {trial["window_hours"]} giờ · tối thiểu {trial["min_views"]} lượt xem mỗi bản</p>'
            f'<p>Mã thử nghiệm <code>{esc(trial["id"])}</code></p>'
            + table(["Bản", "Phiên bản", "Mã bài", "Kết thúc kỳ đo", "Trạng thái", "Lượt xem", outcome, "Trên 1.000 lượt xem"], rows)
            + f'<p><strong>{esc(trial["owner"])}</strong> · {esc(trial["decision"])}</p>{comparisons}{next_step}</section>')
    experiment_panel = "".join(experiment_cards) or f'<p>{esc(info["next_experiment"]["decision"])}</p>'
    basis = {"total":"Tổng thành viên", "net_new":"Tăng ròng"}
    obs = table(["Kênh","Số đầu kỳ","Mới nhất","Tăng ròng","Mục tiêu","Cách tính","Tiến độ","Ngày đo","Nguồn"],[
        [k,v["baseline"],v["latest"],v["net_change"],v["target"],basis.get(v["target_definition"],"Chưa chốt"),
         f'{v["target_progress"]:.1%}' if v["target_progress"] is not None else None, v["latest_as_of"],
         "Các nguồn ghi số khác nhau" if v["conflicting_totals"] else v["latest_source"]] for k,v in info["membership"].items()])
    metrics = table(["Đích","Chỉ số","Giá trị","Loại bằng chứng"],[[x["destination"],x["metric"],x.get("value"),x["kind"]] for x in info["measurements"]])
    review_labels = {"TEST_APPROVED":"Duyệt giả lập","APPROVED":"Người xem đã duyệt","CHANGES_REQUESTED":"Cần chỉnh sửa"}
    decisions = table(["Phiên bản","Quyết định","Người ghi"],[[x["release"],review_labels.get(x["decision"],x["decision"]),x["operator"]] for x in info["reviews"]])
    costs = table(["Hạng mục","Ước tính VND","Dự trù VND","Đã chi bên ngoài VND"],[[x["operation"],x["estimate_vnd"],x["reserved_vnd"],x["actual_vnd"]] for x in info["costs"]])
    styles = """*{box-sizing:border-box}body{margin:0;background:#f1f3ed;color:#172e29;font:16px/1.5 'Segoe UI',Arial,sans-serif}main{max-width:1100px;margin:auto;padding:28px 5vw 70px}header{border-bottom:2px solid #34584d;padding-bottom:18px}h1{font-size:clamp(32px,6vw,64px);line-height:1.05;margin:.3em 0}h2{margin:2rem 0 .6rem}h3{margin-top:0}nav a,a{color:#185d48;margin-right:1em;text-underline-offset:.2em}a:hover,a:focus-visible{color:#9b4017}a:focus-visible{outline:2px solid}small,span{color:#425f56}.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(135px,1fr));gap:1px;background:#c6d6c9;border:1px solid #c6d6c9;margin-top:24px}.stats div{padding:16px;background:#fafff6}.stats b,.stats span{display:block}.stats b{font-size:30px}article{display:flex;align-items:flex-start;gap:1.5rem;border:1px solid #c6d6c9;padding:14px;border-radius:12px;background:white;overflow-wrap:anywhere;margin:1rem 0}video{width:min(260px,100%);border-radius:8px;background:#10232a}article div{min-width:0}.scroll{overflow:auto}table{border-collapse:collapse;width:100%;font-size:.95rem;text-align:left}th,td{padding:.55rem;border-bottom:1px solid #c6d6c9;vertical-align:top}th{color:#35584a}footer{margin-top:32px}@media(max-width:600px){article{flex-direction:column}video{align-self:center}main{padding:18px}}"""
    page = f"""<!doctype html><html lang="vi"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>AutoMarketing · QuanTechCap</title><style>{styles}</style><main><header><small>QuanTechCap / AutoMarketing</small>
<h1>Chiến dịch cộng đồng</h1><p>{esc(info["objective"])}</p><nav><a href="#videos">Bản dựng</a><a href="#calendar">Lịch đăng</a><a href="#measurement">Kết quả</a></nav></header>
<section class="stats">{stats}</section>{week_panel}<h2 id="videos">Bản dựng</h2>{''.join(local_drafts)}{''.join(cards)}
{corrected}<details><summary>Lịch sử duyệt thủ công</summary>{decisions}</details><h2 id="calendar">Trạng thái từng đích đăng</h2>{native}{draft_panel}
<details><summary>Lịch đăng thử nghiệm</summary>{test_calendar}{dest}</details>
<h2 id="measurement">Cộng đồng</h2>{obs}<h2>Số liệu theo nguồn</h2>{metrics}
<h2>Chi phí</h2>{costs}<p>CPU và điện máy cục bộ chưa quy đổi ra VND.</p>
<h2>Thử nghiệm tiếp theo</h2>{experiment_panel}
<footer><a href="{report_name}">Sổ chiến dịch và nhật ký</a><a href="{'index.html' if week_key else 'next-experiment.json'}">{'Tổng quan chiến dịch' if week_key else 'Thiết kế thử nghiệm'}</a></footer></main>
<script>{REVIEW_NAVIGATION}</script></html>"""
    path = folder / (f"week-{week_key}.html" if week_key else "index.html")
    atomic_text(path, page)
    return path
