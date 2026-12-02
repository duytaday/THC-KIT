"""Source-bound development plans for the QTC Navy renderer."""
import hashlib
import json
import re
import unicodedata
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from fractions import Fraction
from pathlib import Path

from engine import media, planner

ASSETS = Path(__file__).with_name("navy_assets")
STYLE_HASH = "9583678593ebe6d97e59b93b6ab30f421f328e426c618d1873f556c146ebd8eb"
SCHEMA = ASSETS / "editplan.schema.json"


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def style(lock=STYLE_HASH):
    raw = (ASSETS / "style.json").read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(raw).hexdigest() != STYLE_HASH:
        raise ValueError("STYLE_LOCK_CHANGED")
    contract = json.loads(raw)
    for name, expected in contract["fonts"].items():
        if media.sha(ASSETS / name) != expected:
            raise ValueError("FONT_CHANGED " + name)
    if lock == STYLE_HASH:
        return contract
    import navy_components
    for version, signature in navy_components.VERSIONS.items():
        if lock == signature:
            manifest = read(navy_components.pack_directory(version) / "manifest.json")
            parent = manifest["parent"]
            if parent != STYLE_HASH:
                earlier = list(navy_components.VERSIONS.values())
                if parent not in earlier[:earlier.index(lock)]:
                    raise ValueError("UNKNOWN_OR_CYCLIC_PACK_PARENT")
            return navy_components.contract(version, style(parent), parent)
    raise ValueError("UNKNOWN_STYLE_LOCK")


def schema_for(theme):
    schema = read(SCHEMA)
    schema["properties"]["scenes"]["items"]["properties"]["component"]["enum"] = list(theme["catalog"])
    return schema


def validate(value, schema, at="$"):
    """Closed subset used by the shipped editplan JSON Schema."""
    kind = {"integer": int, "object": dict, "string": str, "array": list}[schema["type"]]
    if type(value) is not kind or ("enum" in schema and value not in schema["enum"]):
        raise ValueError("INVALID_PLAN " + at)
    if kind is dict:
        props = schema["properties"]
        if set(value) != set(props):
            raise ValueError("INVALID_FIELDS " + at)
        for key in props:
            validate(value[key], props[key], at + "." + key)
    if kind is str and (not schema.get("minLength", 0) <= len(value) <= schema.get("maxLength", 4096)
                        or not re.fullmatch(schema.get("pattern", "(?s).*"), value)):
        raise ValueError("INVALID_STRING " + at)
    if kind is list:
        if not schema["minItems"] <= len(value) <= schema["maxItems"]:
            raise ValueError("INVALID_COUNT " + at)
        for i, item in enumerate(value):
            validate(item, schema["items"], f"{at}[{i}]")


def rounded(value):
    """Round nonnegative rational timestamps to nearest frame, ties forward."""
    if value < 0:
        raise ValueError("NEGATIVE_TIME")
    return (2 * value.numerator + value.denominator) // (2 * value.denominator)


def transcript(path):
    spans = {}
    for block in re.split(r"\n\s*\n", Path(path).read_text(encoding="utf-8-sig").strip()):
        lines = block.splitlines()
        if len(lines) < 3 or not lines[0].isdigit():
            raise ValueError("INVALID_SRT_BLOCK")
        match = planner.RANGE.fullmatch(lines[1].strip())
        if not match or lines[0] in spans:
            raise ValueError("INVALID_OR_DUPLICATE_SPAN " + lines[0])
        begin, end = (Fraction(str(planner.seconds(parts))) for parts in (match.groups()[:4], match.groups()[4:]))
        spans[lines[0]] = dict(start=str(begin), end=str(end),
                               text=unicodedata.normalize("NFC", " ".join(" ".join(lines[2:]).split())))
    return spans


def ingest(source, srt, episode, ids):
    video = media.stream(source, "video")
    audio = media.stream(source, "audio")
    if Fraction(video.get("start_time", "0")) != Fraction(audio.get("start_time", "0")):
        raise ValueError("UNSUPPORTED_STREAM_OFFSET")
    length = Fraction(video["duration"])
    all_spans = transcript(srt) if srt else {"take": dict(start="0", end=str(length), text="")}
    keep_gaps = ids is None
    ids = ids or list(all_spans)
    if len(set(ids)) != len(ids) or set(ids) - all_spans.keys():
        raise ValueError("UNKNOWN_OR_DUPLICATE_SPAN")
    return dict(episode=episode, source_sha256=media.sha(source), use="local-development-preview",
                transcript_sha256=media.sha(srt) if srt else None, style_lock=STYLE_HASH,
                source=dict(width=video["width"], height=video["height"], time_base=video["time_base"],
                            avg_frame_rate=video["avg_frame_rate"], start_time=video.get("start_time","0"),
                            duration=str(length), rotation=next((d["rotation"] for d in video.get("side_data_list", [])
                                                                 if "rotation" in d), 0)),
                audio_duration=str(Fraction(audio["duration"])),
                spans={i: all_spans[i] for i in ids}, order=ids, claims={},
                cut_policy="continuous" if keep_gaps else "selected-spans")


def default_plan(packet):
    return dict(version=1, episode=packet["episode"], style_lock=packet["style_lock"], packet_hash=digest(packet),
                scenes=[dict(span=i, component="presenter", props=dict(claim_id="", cue="none"))
                        for i in packet["order"]])


def compound(claim, span, spans):
    anchors = claim.get("spans", [])
    if (claim.get("kind") != "HYPOTHETICAL" or span not in anchors
            or any(a not in spans for a in anchors) or not isinstance(claim.get("unit"),str)):
        raise ValueError("CLAIM_MISMATCH")
    try:
        base, rate = (Decimal(str(claim[k])) for k in ("principal", "rate_pct"))
    except (KeyError,InvalidOperation) as exc:
        raise ValueError("INVALID_CLAIM_NUMBER") from exc
    years = claim.get("years")
    if (not base.is_finite() or not rate.is_finite() or type(years) is not int or not 1 <= years <= 100
            or not (0 < base <= 10**12 and 0 <= rate <= 100)):
        raise ValueError("CLAIM_RANGE")
    evidence = " ".join(spans[key]["text"].casefold() for key in anchors).replace(",",".")
    unit = claim["unit"].strip().casefold()
    def contains(value, suffix):
        number = format(value.normalize(),"f")
        return re.search(r"(?<![\d.])"+re.escape(number)+r"\s*"+re.escape(suffix)+r"(?!\w)",evidence)
    if (not unit or not contains(base,unit) or not contains(rate,"%") or not contains(Decimal(years),"năm")
            or not re.search(r"giả sử|giả định|ví dụ|nếu",evidence)
            or not re.search(r"lạm phát|giá|tăng trưởng|lãi kép",evidence)
            or not re.search(r"\d|lạm phát|giá|tăng trưởng|lãi kép",spans[span]["text"].casefold())):
        raise ValueError("CLAIM_EVIDENCE_MISMATCH")
    value = base * (1 + rate / 100) ** years
    if value.adjusted() > 20:
        raise ValueError("CLAIM_DISPLAY_RANGE")
    return format(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP), "f")


def compile_plan(packet, plan):
    theme = style(packet["style_lock"])
    validate(plan, schema_for(theme))
    if (plan["packet_hash"] != digest(packet) or plan["episode"] != packet["episode"]
            or plan["style_lock"] != packet["style_lock"]):
        raise ValueError("STALE_PLAN_OR_STYLE")
    if [s["span"] for s in plan["scenes"]] != packet["order"]:
        raise ValueError("SPAN_COVERAGE_OR_ORDER")
    cursor = last = 0
    scenes, events, blockers = [], [], []
    if not packet.get("transcript_sha256"):
        blockers.append(dict(reason="MISSING_TRANSCRIPT",needs="Timed transcript for speech-bound overlays"))
    fps = theme["fps"]
    def add_gap(a,b):
        nonlocal cursor
        if b>a:
            scenes.append(dict(span=None, component="presenter", text="", source_frames=[a,b],
                               output_frames=[cursor,cursor+b-a], output_samples=[cursor*1600,(cursor+b-a)*1600]))
            cursor += b-a
    for s in plan["scenes"]:
        span = packet["spans"][s["span"]]
        a, b = (rounded(Fraction(span[k]) * fps) for k in ("start", "end"))
        if a < last or b <= a or b > rounded(Fraction(packet["source"]["duration"]) * fps):
            raise ValueError("INVALID_SPAN " + s["span"])
        if packet.get("cut_policy")=="continuous":
            add_gap(last,a)
        name, props, text = s["component"], s["props"], span["text"]
        action = re.search(r"\b(bấm|nhấn nút|click|save changes)\b", text, re.I)
        if action:
            blockers.append(dict(reason="NEEDS_PICKUP", span=s["span"], text=text, source_frame=a,
                                 output_frame=cursor, needs="target, actual action and visible result"))
        if not text and name != "presenter":
            raise ValueError("MISSING_TRANSCRIPT")
        if name == "cta" and not re.search(r"\b(đăng ký|theo dõi|bình luận|subscribe|follow)\b", text, re.I):
            raise ValueError("CTA_WITHOUT_SPOKEN_ANCHOR")
        scene = dict(span=s["span"], component=name, text=text, source_frames=[a,b],
                     output_frames=[cursor,cursor+b-a], output_samples=[cursor*1600,(cursor+b-a)*1600])
        if name in ("compound", "buying-power"):
            claim = packet["claims"].get(props["claim_id"])
            if not claim:
                raise ValueError("MISSING_CLAIM")
            scene["result"] = compound(claim, s["span"], packet["spans"])
            scene["claim"] = claim
            if name == "buying-power":
                if "sức mua" not in text.lower():
                    raise ValueError("PURCHASING_POWER_ANCHOR_REQUIRED")
                factor = (1 + Decimal(str(claim["rate_pct"])) / 100) ** claim["years"]
                scene["result"] = str((Decimal(str(claim["principal"])) / factor).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP))
        elif name == "field-roll":
            asset = packet.get("cutaways", {}).get(s["span"])
            if not asset or not re.fullmatch(r"[0-9a-f]{64}",asset.get("sha256","")):
                raise ValueError("MISSING_CUTAWAY " + s["span"])
            if not re.fullmatch(r"[a-zA-Z0-9_-]+\.(mp4|webm|mov)",asset.get("file","")):
                raise ValueError("INVALID_CUTAWAY_FILE")
            if not asset.get("source_url") or not asset.get("license") or not asset.get("credit"):
                raise ValueError("CUTAWAY_ORIGIN_REQUIRED")
            if len(asset.get("crop",[]))!=4 or any(type(i)!=int or i<0 for i in asset["crop"]) or min(asset["crop"][:2])<1:
                raise ValueError("INVALID_CUTAWAY_CROP")
            if type(asset.get("in_ms"))!=int or asset["in_ms"]<0:
                raise ValueError("INVALID_CUTAWAY_OFFSET")
            scene["cutaway"]=asset
        elif name == "cpi-source":
            from navy_components import cpi_props
            claim = packet["claims"].get(props["claim_id"])
            scene["lines"] = cpi_props(claim, s["span"], text)
            scene["claim"] = claim
        elif name == "real-return" and not ("lợi nhuận thực" in text.lower() and "lạm phát" in text.lower()):
            raise ValueError("REAL_RETURN_ANCHOR_REQUIRED")
        elif props["claim_id"]:
            raise ValueError("UNUSED_CLAIM")
        if name=="cta" and theme.get("composition")=="v6-motion":
            scene["question"] = packet.get("closing_question","")
        if props["cue"] == "tick" and (name == "presenter" or action):
            raise ValueError("CUE_WITHOUT_VISUAL_ANCHOR")
        if name != "presenter":
            landing = theme["motion"]["reveal_frames"]
            if b-a < landing + 20:
                raise ValueError("INSUFFICIENT_READING_TIME " + s["span"])
            event = dict(id=s["span"] + ".land", component=name, local_frame=landing, output_frame=cursor+landing,
                         output_sample=(cursor+landing)*1600, cue=props["cue"])
            events.append(event)
            scene["event"] = event["id"]
        scenes.append(scene)
        last, cursor = b, cursor + b-a
    if packet.get("cut_policy")=="continuous":
        add_gap(last,rounded(Fraction(packet["source"]["duration"])*fps))
    source_end = rounded(Fraction(packet["source"]["duration"])*fps)
    # Permit only a small, measured end-of-file audio shortfall under 100 ms.
    audio_end = rounded(Fraction(packet.get("audio_duration",packet["source"]["duration"]))*48000)
    tail = max(0,source_end*1600-audio_end)
    return dict(plan_hash=digest(plan), style_lock=packet["style_lock"], source_sha256=packet["source_sha256"],
                source_end_frame=source_end, max_tail_pad_samples=min(tail+32,4800),
                frames=cursor, fps=[fps,1], sample_rate=48000, scenes=scenes, events=events, blockers=blockers)
