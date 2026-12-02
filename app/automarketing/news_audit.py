"""Read an existing market-news image and reconcile its exact AutoContent copy to selected calendar rows."""
import hashlib
import json
import re
import stat
import sys
from datetime import datetime, timezone
from pathlib import Path
import tempfile
from urllib.parse import urlsplit

from engine import media
from . import autocheck, companions
from .autocheck_rules import issue, news_window
from .reconciliation import calendar_index, native_status, news_matches
from .store import atomic_json, digest


def regular(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError("Cần tệp cục bộ thường: " + path.name)
    return path


def https(value):
    try:
        parsed = urlsplit(value) if isinstance(value, str) else None
        return bool(parsed and parsed.scheme == "https" and parsed.hostname and not parsed.username and not parsed.password)
    except ValueError:
        return False


def review_news(folder, companion, workspace, entries, destinations):
    owner = "AutoContent"
    name = folder.name
    findings, rows = [], []
    report = {"draft": name, "scope": "native_observation", "rows": rows, "feedback": findings}
    try:
        if not re.fullmatch(r"QTC-AC-[a-f0-9]{16}", name) or folder.resolve(strict=True) != folder.absolute():
            raise ValueError("Chọn trực tiếp thư mục bản tin AutoContent.")
        raw = regular(folder/"draft.json").read_bytes()
        draft = json.loads(raw)
        pub = draft.get("publicationId", name)
        if draft.get("id") != name or not isinstance(pub, str) or not re.fullmatch(r"QTC-AC-[a-f0-9]{16}", pub):
            raise ValueError("Mã bản dựng hoặc mã bài khác hồ sơ.")
        if draft.get("format") != "image" or draft.get("videoSha256") or not isinstance(draft.get("marketNews"), dict):
            raise ValueError("Bản này cần là tin thị trường dạng ảnh.")
        manifest_sha = hashlib.sha256(raw).hexdigest()
        report.update(publication_id=pub, title=draft["title"], draft_sha256=manifest_sha)
        review = json.loads(regular(folder/"review.json").read_bytes())
        checks = review.get("checks")
        if (review.get("sha256") != manifest_sha or review.get("mode") != "market-news-automatic"
                or not review.get("approvedAt") or not isinstance(checks, dict)
                or not all(checks.get(k) is True for k in ("facts", "rights", "preview"))):
            raise ValueError("Cần phiếu đã kiểm nguồn, quyền và ảnh của đúng bản tin.")
        report["upstream_review_at"] = review["approvedAt"]
        owner = "AutoResearch"
        news = draft["marketNews"]
        fact_sources, facts = draft.get("factSources"), draft.get("factChecks")
        if (not isinstance(fact_sources, list) or not fact_sources or not all(https(url) for url in fact_sources)
                or not isinstance(facts, list) or not facts or not all(isinstance(f, dict) and
                    isinstance(f.get("claim"), str) and f["claim"].strip() and f.get("sourceUrl") in fact_sources for f in facts)
                or news.get("coverFact") not in [f["claim"] for f in facts]):
            raise ValueError("Cần dữ kiện trên ảnh và địa chỉ nguồn tương ứng trong hồ sơ đã duyệt.")
        report["fact_sources"] = fact_sources
        owner = "AutoDownload"
        asset = draft["asset"]
        filename = asset.get("localFile")
        if not isinstance(filename, str) or not re.fullmatch(r"source\.(?:jpe?g|png)", filename, re.I):
            raise ValueError("Thiếu tệp ảnh gốc trong thư mục của bản tin.")
        source_sha = media.sha(regular(folder/filename))
        if source_sha != asset.get("originalSha256"):
            raise ValueError("Ảnh gốc khác dấu vân tay của bản tin đã duyệt.")
        if asset.get("provider") == "owned":
            documented = bool(asset.get("rightsNote"))
        else:
            documented = (asset.get("provider") == "wikimedia-commons" and https(asset.get("sourceUrl"))
                          and https(asset.get("licenseUrl")) and bool(asset.get("license") and draft.get("credit")))
        if not documented:
            raise ValueError("Thiếu hồ sơ sử dụng ảnh hoặc nguồn ghi công.")
        report.update(source_sha256=source_sha, recorded_license=asset.get("license"))
        owner = "AutoDesign"
        cover = regular(folder/"cover.jpg")
        cover_sha = media.sha(cover)
        if cover_sha != draft.get("coverSha256"):
            raise ValueError("Ảnh đăng đã đổi sau lần duyệt.")
        report["cover_sha256"] = cover_sha
        findings.extend(autocheck.image_checks(cover))
        owner = "AutoContent"
        copy = companions.call_node(companion, "inspect-news-copy", workspace, {"draft": draft})
        if draft.get("brandLogo", {}).get("sha256") != copy["currentLogoSha256"]:
            findings.append(issue("AutoDesign", "news.logo", name, draft.get("brandLogo"), "Đối chiếu logo với bộ nhận diện hiện hành.", "Logo khớp hồ sơ bản tin."))
        owner = "AutoPost"
        window = {"date": news.get("date"), "expires_at": news.get("expiresAt")}
        expiry = news_window(window)
        report.update(event_date=window["date"], expires_at=expiry.isoformat(), expired_now=datetime.now(timezone.utc) >= expiry)
        # An expired item can still be an exact match to a previously scheduled, on-time row.
        for dest in destinations:
            platform, _, account = dest.partition(":")
            editorial = copy["editorial"][platform]
            matches = [(key, p, t) for key, (p, t) in entries.items() if p["id"] == pub and
                       t["platform"] == platform and t["account"] == account]
            problems = []
            if len(matches) != 1:
                problems.append("thiếu dòng đúng đích" if not matches else "trùng dòng cùng đích")
                row = {"destination": dest, "status": "MISSING" if not matches else "AMBIGUOUS"}
            else:
                key, p, t = matches[0]
                row = native_status(key, p, t)
                if p.get("sha256") or p.get("videoPath") or p.get("thumbnailSha256") != cover_sha:
                    problems.append("dấu vân tay media")
                scheduled_cover = p.get("thumbnailPath")
                if not isinstance(scheduled_cover, str) or Path(scheduled_cover).absolute() != cover.absolute():
                    problems.append("đường dẫn ảnh")
                if p.get("label") != draft["title"] or t.get("title") != editorial.get("title"):
                    problems.append("tiêu đề")
                if t.get("caption") != editorial.get("caption") or editorial.get("valid") is not True:
                    problems.append("caption hoặc ghi công")
                if not news_matches(window, p, t) or (row["status"] == "SCHEDULED" and not t.get("publishAt")):
                    problems.append("ngày sự kiện, hạn hoặc giờ đăng")
                topics = (news.get("shareTopics") or ["tài chính"]) if platform == "facebook_page" else []
                intros = (draft.get("groupIntros") or {}) if platform == "facebook_page" else {}
                if t.get("group") or set(t.get("shareTopics") or []) != set(topics) or (t.get("groupIntros") or {}) != intros:
                    problems.append("phạm vi hoặc lời giới thiệu khi chia sẻ")
            row["match"] = "MISMATCH" if problems else "MATCHED"
            rows.append(row)
            if problems:
                findings.append({**issue("AutoPost", "news.calendar_match", dest, problems,
                    "Đối chiếu dòng lịch gốc bằng mã bài và tài khoản trước khi xử lý.",
                    "Có một dòng khớp phiên bản, nội dung, thời hạn và đích."), "destination": dest})
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError) as exc:
        findings.append(issue(owner, "news.artifact", name, str(exc), "Đối chiếu lại hồ sơ của bản tin đã chọn.", "Đủ bằng chứng cho đúng bản tin."))
    report["result"] = "NEEDS_ATTENTION" if findings else "MATCHED"
    if findings and all(f.get("destination") for f in findings) and any(row["match"] == "MATCHED" for row in rows):
        report["result"] = "PARTIAL"
    return report


def audit(workspace, companion, folders, calendar, destinations):
    if not destinations or len(destinations) != len(set(destinations)) or any(
            not re.fullmatch(r"(?:facebook_page|tiktok):\S.*", d) for d in destinations):
        raise ValueError("Chọn tài khoản Facebook Page hoặc TikTok cụ thể, mỗi đích một lần.")
    if not folders:
        raise ValueError("Cần chọn ít nhất một bản tin.")
    if len({p.resolve() for p in folders}) != len(folders):
        raise ValueError("Một thư mục bản tin chỉ được chọn một lần.")
    _, entries = calendar_index(calendar)
    results = [review_news(f, companion, workspace, entries, destinations) for f in folders]
    return {"scope": "read_only_native_calendar", "calendar": str(Path(calendar).resolve()),
            "result": "MATCHED" if all(r["result"] == "MATCHED" for r in results) else "NEEDS_ATTENTION",
            "items": results, "images": len(results),
            "matched_scheduled": sum(t["status"] == "SCHEDULED" and t["match"] == "MATCHED"
                                     for r in results if r["result"] in {"MATCHED", "PARTIAL"} for t in r["rows"])}


def native_decision(root, post, target_id=None, submitting=False):
    """Check the candidate row itself before the native calendar queues or submits it."""
    root = root.resolve(strict=True)
    pub = post.get("id")
    collection = root / "state" / "autocontent"
    targets = post.get("targets") or []
    marked = bool(post.get("marketNews") or any(t.get("marketNews") for t in targets))
    def failure(reason):
        finding = issue("AutoPost", "news.identity", pub, reason,
                        "Lấy lại đúng bản tin và tài khoản từ AutoContent.", "Hồ sơ gốc khớp đích bàn giao.")
        return {"decision": "REWORK", "feedback": [finding]}

    if not isinstance(pub, str) or not re.fullmatch(r"QTC-AC-[a-f0-9]{16}", pub):
        return failure("Thiếu mã bản tin AutoContent.")
    cover = Path(post.get("thumbnailPath") or "")
    folder = cover.parent
    valid_location = (cover.is_absolute() and cover.name == "cover.jpg" and folder.parent == collection
                      and re.fullmatch(r"QTC-AC-[a-f0-9]{16}", folder.name) and folder.resolve() == folder)
    if not valid_location:
        return failure("Ảnh bìa nằm ngoài thư mục bản dựng AutoContent.")
    manifest = json.loads(regular(folder / "draft.json").read_bytes())
    if manifest.get("id") != folder.name or manifest.get("publicationId", folder.name) != pub:
        return failure("Mã bài khác mã đã ghi trên bản dựng.")
    if not manifest.get("marketNews") and not marked:
        return {"decision": "NOT_APPLICABLE", "feedback": []}
    selected = targets if target_id is None else [t for t in targets if t.get("id") == target_id]
    if not selected or (target_id is not None and len(selected) != 1):
        return failure("Đích bàn giao thiếu hoặc trùng mã.")
    calendar = json.loads(regular(root / "state" / "posting-calendar.json").read_bytes())
    accounts = {(a.get("platform"), a.get("account")) for a in calendar.get("accounts", [])
                if a.get("enabled") is True and a.get("session") == "verified"}
    entries = {}
    destinations = []
    for t in selected:
        platform, account = t.get("platform"), t.get("account")
        if platform not in {"facebook_page", "tiktok"} or (platform, account) not in accounts:
            return failure("Cần tài khoản đã xác minh trong lịch cho đúng nền tảng.")
        destination = platform + ":" + account
        if destination in destinations or not isinstance(t.get("id"), str) or (submitting and not t.get("publishAt")):
            return failure("Đích trùng hoặc chưa có giờ gửi.")
        destinations.append(destination)
        entries[pub + "/" + t["id"]] = (post, t)
    item = review_news(folder, root, Path(tempfile.gettempdir()), entries, destinations)
    findings = item["feedback"]
    if item.get("expired_now"):
        findings.append(issue("AutoPost", "news.window", pub, item["expires_at"], "Chọn một tin còn hiệu lực.", "Thời điểm gửi trước hạn."))
    return {"decision": "REWORK" if findings else "PASS", "feedback": findings, "draft": item.get("draft"),
            "draft_sha256": item.get("draft_sha256"), "cover_sha256": item.get("cover_sha256"), "destinations": destinations}


def check_native_input(root, payload):
    post = payload["post"]
    try:
        outcome = native_decision(root, post, payload.get("target_id"), payload.get("submitting", False))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        finding = issue("AutoContent", "news.artifact", post.get("id"), str(exc),
                        "Kiểm lại hồ sơ và tư liệu của bản tin.", "Mở được đúng bản tin đã duyệt.")
        outcome = {"decision": "REWORK", "feedback": [finding]}
    if outcome["decision"] != "NOT_APPLICABLE":
        key = digest([post["id"], payload.get("target_id"), sorted(
            (t.get("platform", ""), t.get("account", "")) for t in post.get("targets", []))])[:24]
        ticket = root / "state" / "autocheck-news" / (key + ".json")
        record = {"publication_id": post["id"], "target_id": payload.get("target_id"), **outcome}
        if not ticket.exists() or json.loads(ticket.read_bytes()) != record:
            atomic_json(ticket, record)
    return outcome


if __name__ == "__main__":
    print(json.dumps(check_native_input(Path(sys.argv[1]), json.load(sys.stdin)), ensure_ascii=False))
