"""Deterministic handoff checks. A result identifies the team and the smallest repair."""
from datetime import date, datetime, timezone
from difflib import SequenceMatcher
import math
import re
import unicodedata
from urllib.parse import urlsplit

TEAMS = ("AutoResearch", "AutoContent", "AutoDownload", "AutoVideo", "THC AutoEdit", "AutoDesign", "AutoPost")
RULESET = "amos-autocheck/1.2"
HOOKS = {
    "AutoResearch":["source.support","source.figure","source.conflict","source.context","news.primary"],
    "AutoContent":["script.grounding","title.grounding","copy.integrity","copy.grounding","copy.figure","copy.tags","copy.title","copy.title_match","copy.missing","native.transcript","release.hold"],
    "AutoDownload":["asset.rights","asset.rights_scope","demo.pickup"],
    "AutoVideo":["scene.timing","scene.pickup","duration.brief","native.demo_evidence"],
    "THC AutoEdit":["presenter.crop","presenter.evidence","master.format","master.decode","master.veto","visual.blank","captions.parse","captions.sync","audio.signal","native.audio_review"],
    "AutoDesign":["image.decode","visual.blank","design.text_match","design.fit","design.unverified"],
    "AutoPost":["target.account","target.adapter","receipt.current","target.copy_match","calendar.handoff","news.format","news.window"],
}
VALUE = r"[+−-]?\d+(?:[.,]\d+)*"
UNIT = r"(?:%|tỷ đồng|tỉ đồng|triệu đồng|nghìn đồng|vnd|usd|đồng|điểm phần trăm)"
NUMBER = re.compile(
    rf"(?<!\w)(?P<first>{VALUE})\s*(?:(?P<first_unit>{UNIT})?\s*(?:–|—|-|đến|tới)\s*"
    rf"(?P<last>{VALUE})\s*)?(?P<unit>{UNIT})(?!\w)", re.I)


def text_key(text):
    return " ".join(unicodedata.normalize("NFC",text).casefold().split()) if isinstance(text,str) else ""


def spoken_key(text):
    # Keep accents, negation, numbers, decimal marks and units. Ignore outer
    # sentence punctuation only. Split words preserve internal punctuation.
    return tuple(part.rstrip(".!?;:").lstrip("“\"‘'(").rstrip("”\"’')").rstrip(",")
                 for part in unicodedata.normalize("NFC", text.casefold()).split()
                 if part.strip(".!?;:“\"‘'()”\"’',"))


def requires_demo(shot):
    return (shot.get("visual") in {"demo", "screen", "screen_recording"}
            or bool(re.search(r"\b(bấm|nhấn|click)\b", shot["say"].casefold())))



NARRATION_RULE = "vi-narration-rates/1"
NARRATION_REVIEW = "vi-narration-review/1"
DIGITS = {word: value for value, word in enumerate(
    ("không", "một", "hai", "ba", "bốn", "năm", "sáu", "bảy", "tám", "chín"))}
LAST_DIGITS = {**DIGITS, "mốt": 1, "tư": 4, "lăm": 5}
SIGNS = {"âm": "-", "dương": "+"}
NUMERAL = re.compile(r"([+−-]?)([0-9]+)(?:[.,]([0-9]{1,2}))?")
NUMBER_WORDS = set(LAST_DIGITS) | set(SIGNS) | {"mười","mươi","chục","trăm","linh","lẻ","phẩy","chấm",
                                               "nghìn","ngàn","triệu","tỷ","tỉ"}


def vietnamese_integer(words):
    """Recognize complete units, tens and hundreds, leaving ambiguous forms literal."""
    if len(words) == 1:
        return 10 if words[0] == "mười" else DIGITS.get(words[0])
    if len(words) >= 2 and words[1] == "trăm" and DIGITS.get(words[0], 0) > 0:
        hundreds = 100 * DIGITS[words[0]]
        remainder = words[2:]
        if not remainder:
            return hundreds
        if len(remainder) == 2 and remainder[0] in ("linh", "lẻ") and DIGITS.get(remainder[1], 0) > 0:
            return hundreds + DIGITS[remainder[1]]
        if len(remainder) <= 3 and "trăm" not in remainder:
            tens = vietnamese_integer(remainder)
            if tens is not None and 10 <= tens < 100:
                return hundreds + tens
        return None
    if words[:1] == ["mười"] and len(words) == 2:
        unit = LAST_DIGITS.get(words[1], 0) if words[1] != "mốt" else 0
        return 10 + unit if unit else None
    if 2 <= len(words) <= 3 and words[1] in ("mươi", "chục") and DIGITS.get(words[0], 0) >= 2:
        unit = LAST_DIGITS.get(words[-1], 0) if len(words) == 3 else 0
        if len(words) == 2 or unit and words[1] == "mươi":
            return 10 * DIGITS[words[0]] + unit
    return None


def rate_amount(words):
    sign = SIGNS[words[0]] if words and words[0] in SIGNS else ""
    words = words[1:] if sign else words
    numeral = NUMERAL.fullmatch(words[0]) if len(words) == 1 else None
    if numeral:
        marker, whole, fraction = numeral.groups()
        if sign and marker:
            return None
        sign = sign or marker.replace("−", "-")
    else:
        separator = next((i for i, word in enumerate(words) if word in ("phẩy", "chấm")), len(words))
        whole = vietnamese_integer(words[:separator])
        if whole is None:
            return None
        whole = str(whole)
        fraction = ""
        if separator < len(words):
            digits = words[separator+1:]
            if not digits or any(word not in DIGITS for word in digits):
                return None
            fraction = "".join(str(DIGITS[word]) for word in digits)
    fraction = (fraction or "").rstrip("0")
    return sign + (whole.lstrip("0") or "0") + ("." + fraction if fraction else "")


def rate_tokens(segment):
    """Collapse rates for comparison while retaining the first and last input rows."""
    result = []
    for word, row in segment:
        result.append((word, row, row))
        if word == "trăm" and len(result) >= 2 and result[-2][0] == "phần":
            unit_start = len(result) - 2
            prefix = []
        elif word.endswith("%"):
            unit_start = len(result) - 1
            prefix = [word[:-1]] if word != "%" else []
        else:
            continue
        unit = "%"
        if unit_start > 0 and result[unit_start-1][0] == "điểm":
            unit_start -= 1
            unit = "điểm phần trăm"
        start = unit_start
        while start > 0:
            token = result[start-1][0]
            if not isinstance(token, str) or (token not in NUMBER_WORDS and not re.fullmatch(VALUE, token)):
                break
            # A written numeral with an attached sign is already a complete spelling.
            start -= 1
            if token.startswith(("+","−","-")):
                break
        amount = rate_amount([token for token, _, _ in result[start:unit_start]] + prefix)
        if amount is not None:
            result[start:] = [((amount, unit), result[start][1], row)]
    return result


def narration_tokens(rows, field):
    """Preserve an exact word sequence except for recognized numeric rate spellings."""
    result, segment = [], []
    previous_end = None
    for index, row in enumerate(rows):
        start = row.get("start")
        if start is None or previous_end is None or start > previous_end + .75:
            result.extend(rate_tokens(segment))
            segment = []
        for raw in row[field].split():
            segment.extend((word, index) for word in spoken_key(raw))
            if raw.rstrip("”\"’')").endswith((".", "!", "?", ";", ":", ",")):
                result.extend(rate_tokens(segment))
                segment = []
        previous_end = row.get("end")
    result.extend(rate_tokens(segment))
    return result


def narration_text(token):
    if not isinstance(token, tuple):
        return token
    amount, unit = token
    return amount + ("%" if unit == "%" else " " + unit)


def narration_review(expected_rows, expected_field, words, duration):
    """Locate candidate listening windows without relaxing exact-match approval."""
    expected = narration_tokens(expected_rows, expected_field)
    observed = narration_tokens(words, "text")
    matcher = SequenceMatcher(None, [t[0] for t in expected], [t[0] for t in observed], autojunk=False)
    rows = []
    for kind, i, j, k, end in matcher.get_opcodes():
        if kind == "equal":
            continue
        wanted, heard = expected[i:j], observed[k:end]
        timed = bool(heard)
        if timed:
            left, right = words[heard[0][1]]["start"], words[heard[-1][2]]["end"]
        else:
            left = words[observed[k-1][2]]["end"] if k else 0
            right = words[observed[k][1]]["start"] if k < len(observed) else duration
        start = max(0, min(left, right, duration) - .4)
        stop = min(duration, max(left, right) + .4)
        context = wanted or (expected[i:i+1] or expected[i-1:i])
        row_ids = dict.fromkeys(index for _, first, last in context for index in range(first, last+1))
        rows.append({
            "kind": kind,
            "expected": " ".join(narration_text(token) for token, _, _ in wanted),
            "observed": " ".join(narration_text(token) for token, _, _ in heard),
            "expected_rows": [expected_rows[index].get("scene", index+1) for index in row_ids],
            "listen_range_seconds": [round(start, 3), round(stop, 3)],
            "range_basis": "asr_words_with_context" if timed else "estimated_between_asr_words",
        })
    return {"format": NARRATION_REVIEW, "duration_seconds": duration,
            "normalized_tokens": {"expected": len(expected), "observed": len(observed)},
            "mismatch_groups": rows}


def copy_key(text):
    # Companions may append distribution hashtags. Only trailing hashtag groups are ignored here.
    return text_key(re.sub(r"(?:\s+#[\w]+)+\s*$", "", text or ""))


def issue(team, rule, at, observed, fix, expected):
    return dict(team=team, rule=rule, location=at, observed=observed, fix=fix, expected=expected)


def supported_source(source):
    if not isinstance(source, dict) or not text_key(source.get("claim")):
        return False
    if source.get("valid_until"):
        try:
            if date.fromisoformat(source["valid_until"]) < date.today():
                return False
        except (TypeError, ValueError):
            return False
    kind = source.get("kind")
    if kind == "illustration":
        return source.get("uri") == "local:illustration"
    if kind == "user_confirmed":
        try:
            return bool(text_key(source.get("relevance"))) and date.fromisoformat(source.get("verified_on",""))<=date.today()
        except (TypeError,ValueError):
            return False
    if kind == "primary":
        try:
            link = urlsplit(source.get("uri", ""))
            checked = date.fromisoformat(source.get("verified_on", ""))
            return bool(link.scheme == "https" and link.hostname and checked <= date.today())
        except (TypeError, ValueError):
            return False
    return False


def amount_key(value):
    value = value.replace("−", "-").lstrip("+")
    # A separator before three digits may be a thousands separator in the source locale.
    return value.replace(",", ".") if re.fullmatch(r"-?\d+[.,]\d{1,2}", value) else value


def figure_key(match):
    unit = text_key(match["unit"]).replace(" ", "")
    first_unit = text_key(match["first_unit"]).replace(" ", "") or unit
    value = amount_key(match["first"]) + first_unit
    if match["last"]:
        value += "–" + amount_key(match["last"]) + unit
    return value


def figures(text):
    return {figure_key(match) for match in NUMBER.finditer(text)}


def statements(text):
    return [s for s in re.split(r"(?<=[.!?])\s+|[\r\n]+", text.strip()) if s.strip()]


def statement_key(text):
    return text_key(NUMBER.sub(figure_key, text)).rstrip(".")


def amount_evidence(text, sources, *, channel=False):
    """Look for the same statement and unit, allowing exactly one scalar amount to vary."""
    if not isinstance(text, str):
        return None
    original = unicodedata.normalize("NFC", text)
    body = re.sub(r"(?:\s+#\w+)+\s*$", "", original) if channel else original

    def parts(sentence):
        matches = list(NUMBER.finditer(sentence))
        if len(matches) != 1 or matches[0]["last"] is not None:
            return None
        start, end = matches[0].span("first")
        return text_key(sentence[:start]), text_key(sentence[end:]).rstrip("."), start, end

    observed = parts(body)
    if not observed:
        return None
    candidates = {}
    for source in sources:
        if not supported_source(source):
            continue
        claim = unicodedata.normalize("NFC", source["claim"])
        for statement in statements(claim):
            candidate = parts(statement)
            if candidate and candidate[:2] == observed[:2]:
                amount = statement[candidate[2]:candidate[3]]
                candidates.setdefault(source["id"], set()).add(amount)
    values = {amount_key(amount) for amounts in candidates.values() for amount in amounts}
    if not values:
        return None
    if len(values) > 1:
        return {"conflict": {sid: sorted(amounts) for sid, amounts in candidates.items()}}
    if amount_key(body[observed[2]:observed[3]]) in values:
        return None
    amount = sorted(candidates[sorted(candidates)[0]])[0]
    corrected = original[:observed[2]] + amount + original[observed[3]:]
    return {"before": original, "after": corrected, "source_ids": sorted(candidates)}


def figure_issues(fields, sources, where, *, channel=False):
    claims = [s["claim"] for s in sources if supported_source(s)]
    cited = {statement_key(part) for claim in claims for part in statements(claim)}
    supported = set().union(*(figures(claim) for claim in claims))
    extra, ungrounded, conflicts = set(), set(), {}
    for field in fields:
        body = copy_key(field) if channel else field
        for part in statements(body):
            values = figures(part)
            if not values:
                continue
            missing = values - supported
            evidence = amount_evidence(part, sources)
            if evidence and "conflict" in evidence:
                conflicts[statement_key(part)] = evidence["conflict"]
            elif evidence or missing:
                extra.update(missing or values)
            elif statement_key(part) not in cited:
                ungrounded.add(part)
    findings = []
    for observed in conflicts.values():
        findings.append(issue("AutoResearch", "source.conflict", where, observed,
            "Đối chiếu kỳ, đơn vị và nguồn gốc của các số liệu trước khi sửa.",
            "Các nguồn cho cùng một câu thống nhất về giá trị."))
    if extra:
        team, code = ("AutoContent", "copy.figure") if channel else ("AutoResearch", "source.figure")
        findings.append(issue(team, code, where, sorted(extra),
            "Đối chiếu giá trị và đơn vị với nguồn của chính câu này.",
            "Giá trị, đơn vị và nội dung của câu khớp nguồn đã gắn."))
    if ungrounded:
        findings.append(issue("AutoResearch", "source.context", where, sorted(ungrounded),
            "Gắn trích dẫn cho đúng chỉ số, kỳ và ý nghĩa, rồi gửi lại câu đã kiểm.",
            "Câu chứa số liệu khớp một phát biểu đầy đủ trong nguồn của nội dung này."))
    return findings


def research_checks(refs, sources, fields, where):
    findings = []
    selected = [sources.get(ref) for ref in refs]
    if not selected or not all(supported_source(s) for s in selected):
        findings.append(issue("AutoResearch", "source.support", where, list(refs),
            "Gắn nguồn đã đối chiếu cho đoạn này, hoặc ghi rõ ví dụ tự dựng.",
            "Mỗi đoạn có nguồn cụ thể và có thể truy về phần nội dung hỗ trợ."))
        return findings
    return figure_issues(fields, selected, where)


def scene_checks(spec, brief):
    findings = []
    sources = {s["id"]: s for s in brief["sources"]}
    original = {s["id"]: s for s in brief["scenes"]}
    if spec["recipe"] != "qtc-original-motion-v1":
        title=spec["angle"]["hook"]
        refs=spec.get("source_ids",[])
        findings.extend(research_checks(refs,sources,[title],"tiêu đề"))
        allowed={text_key(a["hook"]) for a in brief["angles"]} | {text_key(brief["topic"])}
        allowed.update(text_key(sources[k]["claim"]) for k in refs if k in sources)
        if text_key(title) not in allowed:
            findings.append(issue("AutoContent","title.grounding","tiêu đề",title,
                "Đối chiếu tiêu đề với nguồn hoặc chọn tiêu đề trong brief.","Tiêu đề giữ đúng ý đã xác minh."))
        return findings
    elapsed = 0
    for s in spec["scenes"]:
        where = f'{s["id"]} @ {s["start"]:g}s'
        fields = [s["title"], s["line"], s["caption"]]
        findings.extend(research_checks(s["sources"], sources, fields, where))
        allowed = set(text_key(x) for x in original.get(s["id"], {}).values() if isinstance(x, str))
        allowed.update(text_key(sources[k]["claim"]) for k in s["sources"] if k in sources)
        if s is spec["scenes"][0]:
            allowed.update(text_key(a[k]) for a in brief["angles"] for k in ("hook","opening") if k in a)
        if any(text_key(value) not in allowed for value in fields):
            findings.append(issue("AutoContent", "script.grounding", where, fields,
                "Đối chiếu câu mới với brief hoặc bổ sung câu đã xác minh vào nguồn.",
                "Lời dùng khớp nội dung được duyệt trong brief hoặc trích dẫn của cảnh."))
        if s.get("treatment") == "demo" or s.get("needs_pickup") and any("recording" in str(v).lower() for v in s["needs_pickup"]):
            findings.append(issue("AutoDownload", "demo.pickup", where, s.get("needs_pickup") or s["treatment"],
                "Bổ sung recording thấy điều khiển, thao tác và kết quả, hoặc đổi lời và cách minh họa.",
                "Bằng chứng cho thao tác xuất hiện ngay trong bản dựng."))
        if s["start"] != elapsed or s["end"] != s["start"] + s["seconds"] or s["end"] <= s["start"]:
            findings.append(issue("AutoVideo", "scene.timing", where, [s["start"],s["end"]],
                "Tính lại mốc vào và ra của cảnh.", "Các cảnh nối tiếp và có thời lượng dương."))
        elapsed = s["end"]
    return findings


def news_window(news):
    """Native AutoPost accepts a calendar date and an expiry instant with an explicit timezone."""
    if not isinstance(news, dict) or set(news) != {"date", "expires_at"}:
        raise ValueError("Cần ngày sự kiện và hạn đăng có múi giờ.")
    day = news["date"]
    if not isinstance(day, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
        raise ValueError("Ngày sự kiện cần ở dạng YYYY-MM-DD.")
    date.fromisoformat(day)
    return news_instant(news["expires_at"])


def news_instant(raw):
    if not isinstance(raw, str) or not re.fullmatch(
            r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.000)?)?(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)", raw):
        raise ValueError("Hạn đăng cần có múi giờ và chính xác đến giây.")
    return datetime.fromisoformat(raw.replace("Z", "+00:00")).astimezone(timezone.utc)


def news_checks(news, sources, asset_format, now=None):
    findings = []
    if asset_format != "image":
        findings.append(issue("AutoPost", "news.format", "market_news", asset_format,
            "Chọn định dạng ảnh cho bản tin.", "Một ảnh có ngày sự kiện và hạn đăng."))
    try:
        expiry = news_window(news)
        clock = news_instant(now) if isinstance(now, str) else now
        if expiry <= (clock or datetime.now(timezone.utc)):
            raise ValueError("Đã tới hạn đăng của bản tin.")
    except (ValueError, OverflowError) as exc:
        findings.append(issue("AutoPost", "news.window", "market_news", str(exc),
            "Kiểm lại ngày sự kiện và hạn đăng với biên tập. Với tin đã cũ, chuẩn bị bản tin mới.",
            "Thời điểm kiểm và giờ đăng đều trước hạn hiệu lực."))
    if not any(s.get("kind") == "primary" and supported_source(s) for s in sources if isinstance(s, dict)):
        findings.append(issue("AutoResearch", "news.primary", "market_news", None,
            "Gắn nguồn gốc đã đối chiếu cho chính tin này.", "Tin có ít nhất một nguồn gốc còn hiệu lực."))
    return findings


def channel_checks(dest, entry, approved_copy, sources, allowed_destinations, asset_format, market_news=False):
    findings = []
    platform, sep, account = dest.partition(":")
    if not sep or not account.strip() or dest not in allowed_destinations:
        return [issue("AutoPost","target.account",dest,dest,"Chọn đúng nền tảng và tài khoản trong brief.",
                      "Đích đăng nằm trong chiến dịch.")]
    supported = {"video":{"tiktok","facebook_page","youtube","instagram"},
                 "text":{"facebook_page"}, "image":{"facebook_page","tiktok"} if market_news else {"facebook_page"}}[asset_format]
    if platform not in supported:
        findings.append(issue("AutoPost","target.adapter",dest,platform,
            "Bàn giao qua adapter đã hỗ trợ định dạng này.", "Có adapter cho định dạng và đích đã chọn."))
    caption = entry.get("caption") if isinstance(entry, dict) else None
    if not isinstance(caption, str) or not caption.strip() or entry.get("valid") is False:
        return findings + [issue("AutoContent","copy.missing",dest,caption,
            "Chuẩn bị caption dùng được cho đích này.", "Có caption đầy đủ cho đúng kênh.")]
    if platform == "youtube" and not text_key(entry.get("title")):
        findings.append(issue("AutoContent","copy.title",dest,None,"Thêm tiêu đề cho YouTube.","Có tiêu đề trong gói."))
    if market_news and platform == "tiktok":
        title = entry.get("title")
        if not text_key(title) or len(title.encode("utf-16-le", errors="surrogatepass")) // 2 > 90:
            findings.append(issue("AutoContent", "copy.title", dest, title,
                "Viết tiêu đề ảnh TikTok trong giới hạn 90 ký tự của adapter.", "Có tiêu đề đúng giới hạn."))
    brand_tags = {"#quantechcap","#dautu","#taichinh","#duongquantechcap","#quanttrading"}
    approved_tags = set(re.findall(r"#\w+",text_key(approved_copy))) | brand_tags
    extra_tags = set(re.findall(r"#\w+",text_key(caption))) - approved_tags
    if extra_tags:
        findings.append(issue("AutoContent","copy.tags",dest,sorted(extra_tags),
            "Bỏ hashtag chưa được chốt hoặc bổ sung vào brief.","Hashtag thuộc bộ nhận diện hoặc đã có trong brief của kênh."))
    allowed = {copy_key(approved_copy), *(copy_key(s["claim"]) for s in sources if supported_source(s))}
    if copy_key(caption) not in allowed:
        findings.append(issue("AutoContent","copy.grounding",dest,caption,
            "Đối chiếu caption với nội dung và nguồn đã chốt. Sửa đúng phiên bản của kênh này.",
            "Nội dung khớp brief hoặc trích dẫn được phép cho tập."))
    findings.extend(figure_issues([caption], sources, dest, channel=True))
    return findings


def image_signal(spread, at, team="AutoDesign"):
    if spread is not None and spread >= 12:
        return []
    return [issue(team,"visual.blank",at,spread,"Kiểm lại lớp hình và xuất lại khung có nội dung.",
                  "Khung lấy mẫu có chi tiết nhìn thấy được.")]


def audio_signal(peak, at="video.mp4"):
    if peak is not None and math.isfinite(peak) and -80 <= peak <= -.1:
        return []
    return [issue("THC AutoEdit","audio.signal",at,peak if peak is not None and math.isfinite(peak) else None,
                  "Kiểm track âm thanh và headroom rồi xuất lại.", "Có tín hiệu âm thanh và đỉnh dưới -0,1 dBTP.")]


def caption_checks(cues, expected, duration):
    previous = 0.0
    valid = len(cues) == len(expected) and bool(cues) and math.isfinite(duration)
    for cue, scene in zip(cues, expected):
        valid = (valid and 0 <= previous <= cue["start"] + .002 and cue["start"] < cue["end"] <= duration + .055
                 and abs(cue["start"]-scene["start"]) <= .055 and abs(cue["end"]-scene["end"]) <= .055
                 and text_key(cue["text"]) == text_key(scene.get("caption", scene.get("text"))))
        previous = cue["end"]
    return [] if valid else [issue("THC AutoEdit","captions.sync","captions.srt",len(cues),
        "Sửa chữ hoặc mốc SRT ở cảnh lệch, rồi xuất lại đúng revision.",
        "Từng câu và mốc khớp storyboard, trong thời lượng MP4.")]


def presenter_crop_checks(role, fps, result):
    frames = result.get("failed_frames")
    if not result.get("samples") or not isinstance(frames, list):
        return [issue("THC AutoEdit","presenter.evidence",role,result,
                      "Rerun the panel detector on the encoded MP4.","At least one measured frame")]
    if not frames:
        return []
    return [issue("THC AutoEdit","presenter.crop",f"{frames[0]/float(fps):.3f}s",
                  {"role":role, "failed_frames":frames},
                  "Review the flagged frames and adjust the crop before rendering again.",
                  "Visible head, chin and mouth with sufficient margin on both sides.")]
