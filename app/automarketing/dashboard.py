"""A portable, offline review page generated from the same SQLite ledger as the CLI."""
from html import escape
import json
from . import autocheck
from .measurement import report
from .store import atomic_json
from .workflow import progress


NATIVE_LABELS = {
    "QUEUED":"Đã nhận vào lịch", "SUBMITTING":"Đang gửi", "SCHEDULED":"Đã hẹn giờ",
    "REPORTED_PUBLISHED":"AutoPost ghi đã đăng · chờ đối chiếu", "VERIFIED_PUBLIC":"Nền tảng xác nhận đã đăng",
    "BLOCKED":"Đang bị chặn", "FAILED":"Gửi lỗi", "EXCLUDED":"Đã loại", "AWAITING_REVIEW":"Chờ duyệt",
    "UNDER_REVIEW":"Nền tảng đang xét", "NEEDS_RECONCILIATION":"Cần đối chiếu", "UNKNOWN":"Chưa rõ",
    "CALENDAR_UNAVAILABLE":"Chưa đọc được lịch", "MISSING_FROM_CALENDAR":"Thiếu dòng trong lịch",
    "HANDOFF_MISMATCH":"Nội dung hoặc tài khoản khác phiếu", "STALE_HANDOFF":"Phiếu bàn giao đã cũ",
}


def esc(v):
    return escape(str(v),quote=True)


def dashboard(store,cid):
    info = report(store,cid)
    info["workflow"] = {r["id"]: progress(store, cid, r, info["native_destinations"]) for r in info["releases"]}
    changes = [json.loads(e["payload"]) for e in info["events"] if e["kind"] == "team.auto_repaired"]
    info["automatic_repairs"] = changes
    info["open_feedback"] = autocheck.feedback(store, cid)
    pending = {}
    for item in info["open_feedback"]:
        pending.setdefault(item["version"], []).append(item)
    folder = store.folder(cid)
    atomic_json(folder/"report.json",info)
    atomic_json(folder/"next-experiment.json",info["next_experiment"])
    cards = []
    for r in reversed(info["releases"]):
        base = "versions/" + r["id"] + "/"
        media = (f'<video controls preload="metadata" playsinline poster="{base}thumbnail.jpg" src="{base}video.mp4"></video>'
                 if r["sha"] and r["format"]=="video" else "")
        links = [("storyboard.json","Kịch bản và phân cảnh")]
        if r["sha"]:
            links.extend([("post-copy.json","Nội dung đăng"),("package.json","Bộ bàn giao")])
            if r["format"]=="video":
                links.extend([("qa.json","Kiểm tra MP4"),("thumbnail.jpg","Ảnh bìa")])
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
        repairs="".join(f'<li><b>{esc(f["team"])}</b> · {esc(f["location"])} · {esc(f["observed"])}. {esc(f["fix"])}</li>' for f in open_items)
        targets="".join(f'<li>{esc(t["destination"])} · {esc(NATIVE_LABELS.get(t["status"], t["status"]))}</li>'
                        for t in info["native_destinations"] if t["release"] == r["id"] and t["scope"] == "campaign")
        successors = [v["version"] for v in changes if v["parent"] == r["id"]]
        follow = " ".join(f'<a href="#{esc(v)}">Xem bản sửa {esc(v)}</a>' for v in successors)
        resolved = successors and not open_items and flow["action"] in {"PARTIAL", "REWORK"}
        heading = "Đã sửa ở phiên bản sau" if resolved else flow["title"]
        instruction = "" if resolved else f'<p>{esc(flow["instruction"])}</p>'
        cards.append(f'<article id="{esc(r["id"])}">{media}<div><h3>{esc(heading)}</h3>{instruction}{follow}'
                     + (f'<ul>{repairs}</ul>' if repairs else '') + (f'<ul>{targets}</ul>' if targets else '')
                     + f'<p><small>{esc(r["creative"])} · {esc(r["id"])}</small></p>'
                     + " ".join(f'<a href="{base}{href}">{label}</a>' for href,label in links)
                     + f'<details><summary>Luồng của phiên bản này</summary><ol>{steps}</ol></details></div></article>')
    def table(head,rows):
        if not rows:
            return "<p>Chưa có dữ liệu.</p>"
        return "<div class=scroll><table><thead><tr>" + "".join("<th>"+esc(h)+"</th>" for h in head) + "</tr></thead><tbody>" + "".join(
            "<tr>"+"".join("<td>"+esc(x if x is not None else "Chưa có số liệu")+"</td>" for x in row)+"</tr>" for row in rows)+"</tbody></table></div>"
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
                   [[r["release"],r["destination"],NATIVE_LABELS.get(r["status"],r["status"]),
                     r.get("scheduled_at") or "—",r.get("provider_id") or "—",r.get("verified_at") or "—"]
                    for r in info["native_destinations"] if r["scope"] == "campaign"])
    native_test_rows = [[r["release"], r["destination"], NATIVE_LABELS.get(r["status"], r["status"])]
                        for r in info["native_destinations"] if r["scope"] == "test"]
    test_calendar = ""
    if native_test_rows:
        test_calendar = "<h3>Lịch AutoPost dùng để thử</h3>" + table(["Phiên bản", "Tài khoản", "Trạng thái"], native_test_rows)
    experiment_cards = []
    for trial in info["experiments"]:
        scope = "Diễn tập" if trial["scope"] == "fixture" else "Chiến dịch"
        outcome = {"verified_community_joins": "Thành viên đã xác minh", "qualified_participants": "Người đủ điều kiện",
                   "clicks": "Lượt nhấp", "engaged": "Lượt tương tác", "enrolments": "Lượt đăng ký"}[trial["metric"]]
        rows = [[arm, data["release"], data["status"], data["views"], data[trial["metric"]], data["per_1000_views"]]
                for arm, data in trial["arms"].items()]
        comparisons = " ".join(f'<a href="#{esc(data["release"])}">Xem bản {arm}</a>'
                               for arm, data in trial["arms"].items())
        experiment_cards.append(
            f'<section><h3>{esc(scope)} · {esc(trial["destination"])}</h3><p>{esc(trial["hypothesis"])}</p>'
            f'<p>{esc(trial["cohort"])} · {trial["window_hours"]} giờ · tối thiểu {trial["min_views"]} lượt xem mỗi bản</p>'
            + table(["Bản", "Phiên bản", "Trạng thái", "Lượt xem", outcome, "Trên 1.000 lượt xem"], rows)
            + f'<p><strong>{esc(trial["owner"])}</strong> · {esc(trial["decision"])}</p>{comparisons}</section>')
    experiment_panel = "".join(experiment_cards) or f'<p>{esc(info["next_experiment"]["decision"])}</p>'
    basis = {"total":"Tổng thành viên", "net_new":"Tăng ròng"}
    obs = table(["Kênh","Số đầu kỳ","Mới nhất","Mục tiêu","Cách tính","Tiến độ"],[
        [k,v["baseline"],v["latest"],v["target"],basis.get(v["target_definition"],"Chưa chốt"),
         f'{v["target_progress"]:.1%}' if v["target_progress"] is not None else None] for k,v in info["membership"].items()])
    metrics = table(["Đích","Chỉ số","Giá trị","Loại bằng chứng"],[[x["destination"],x["metric"],x.get("value"),x["kind"]] for x in info["measurements"]])
    review_labels = {"TEST_APPROVED":"Duyệt giả lập","APPROVED":"Người xem đã duyệt","CHANGES_REQUESTED":"Cần chỉnh sửa"}
    decisions = table(["Phiên bản","Quyết định","Người ghi"],[[x["release"],review_labels.get(x["decision"],x["decision"]),x["operator"]] for x in info["reviews"]])
    costs = table(["Hạng mục","Ước tính VND","Dự trù VND","Đã chi bên ngoài VND"],[[x["operation"],x["estimate_vnd"],x["reserved_vnd"],x["actual_vnd"]] for x in info["costs"]])
    styles = """*{box-sizing:border-box}body{margin:0;background:#f1f3ed;color:#172e29;font:16px/1.5 'Segoe UI',Arial,sans-serif}main{max-width:1100px;margin:auto;padding:28px 5vw 70px}header{border-bottom:2px solid #34584d;padding-bottom:18px}h1{font-size:clamp(32px,6vw,64px);line-height:1.05;margin:.3em 0}h2{margin:2rem 0 .6rem}h3{margin-top:0}nav a,a{color:#185d48;margin-right:1em;text-underline-offset:.2em}a:hover,a:focus-visible{color:#9b4017}a:focus-visible{outline:2px solid}small,span{color:#425f56}.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(135px,1fr));gap:1px;background:#c6d6c9;border:1px solid #c6d6c9;margin-top:24px}.stats div{padding:16px;background:#fafff6}.stats b,.stats span{display:block}.stats b{font-size:30px}article{display:flex;align-items:flex-start;gap:1.5rem;border:1px solid #c6d6c9;padding:14px;border-radius:12px;background:white;overflow-wrap:anywhere;margin:1rem 0}video{width:min(260px,100%);border-radius:8px;background:#10232a}article div{min-width:0}.scroll{overflow:auto}table{border-collapse:collapse;width:100%;font-size:.95rem;text-align:left}th,td{padding:.55rem;border-bottom:1px solid #c6d6c9;vertical-align:top}th{color:#35584a}footer{margin-top:32px}@media(max-width:600px){article{flex-direction:column}video{align-self:center}main{padding:18px}}"""
    page = f"""<!doctype html><html lang="vi"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>AutoMarketing · QuanTechCap</title><style>{styles}</style><main><header><small>QuanTechCap / AutoMarketing</small>
<h1>Chiến dịch cộng đồng</h1><p>{esc(info["objective"])}</p><nav><a href="#videos">Bản dựng</a><a href="#calendar">Lịch đăng</a><a href="#measurement">Kết quả</a></nav></header>
<section class="stats">{stats}</section><h2 id="videos">Bản dựng</h2>{''.join(cards)}
{corrected}<details><summary>Lịch sử duyệt thủ công</summary>{decisions}</details><h2 id="calendar">Trạng thái từng đích đăng</h2>{native}
<details><summary>Lịch đăng thử nghiệm</summary>{test_calendar}{dest}</details>
<h2 id="measurement">Cộng đồng</h2>{obs}<h2>Số liệu theo nguồn</h2>{metrics}
<h2>Chi phí</h2>{costs}<p>CPU và điện máy cục bộ chưa quy đổi ra VND.</p>
<h2>Thử nghiệm tiếp theo</h2>{experiment_panel}
<footer><a href="report.json">Sổ chiến dịch và nhật ký</a><a href="next-experiment.json">Thiết kế thử nghiệm</a></footer></main></html>"""
    path = folder/"index.html"
    path.write_text(page,encoding="utf-8")
    return path
