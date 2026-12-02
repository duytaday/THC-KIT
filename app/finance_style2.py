"""Source-bound routing and native render adapters for Finance Style 2 v2."""
import json
import re
from decimal import Decimal
from pathlib import Path

from engine import media, planner
from revisions import Conflict, digest

KEY = "finance-demo-safe-v2"
ASSETS = Path(__file__).with_name("finance_style2_assets")
PACK_SHA256 = {
    "finance-style-2.json": "d653b1771db09f789416aff19ff5e4476804c4005d1467373be8174347ebcb79",
    "opening-B.json": "5bd84f25a80c64ffe6b18d2cc851198f1f8cfb23b38fd2adad906cd74cd946f0",
}
MONEY = re.compile(r"(?<![\d.,])(\d{1,6}(?:[,.]\d{1,2})?)\s+(triệu|tỷ)(?:\s+đồng)?\b", re.I)
PERIOD = re.compile(r"\b((?:sau\s+)?(\d{1,2})\s+năm(?:\s+sau)?)\b", re.I)
RATE = re.compile(r"(?<![\d.,])(\d{1,2}(?:[,.]\d{1,2})?)\s*%", re.I)
ACTION = re.compile(r"\b(bấm|nhấp|nhấn\s+nút|click|ấn\s+nút|tap)\b", re.I)
CTA = re.compile(r"\b(theo dõi|đăng ký|subscribe|follow|để lại bình luận)\b", re.I)


def preset_files():
    for name, expected in PACK_SHA256.items():
        if media.sha(ASSETS / name) != expected:
            raise ValueError("The installed Finance Style 2 pack changed: " + name)
    return ASSETS


def install(ws):
    """Add v2 to the existing Style 2 identity and keep version 1."""
    import copy
    import time
    import series_library as lib

    source = preset_files() / "finance-style-2.json"
    doc = json.loads(source.read_text(encoding="utf-8-sig"))
    with ws.lock:
        records = lib.migrate(ws)["styles"]
        known = [row for row in records.values() if row["name"] == "Finance Style 2"
                 and row["creator"] == "quantechcap" and row["series"] == "QuanTechCap Finance"]
        if len(known) > 1:
            raise Conflict("Resolve the duplicate Finance Style 2 profiles before installing v2.")
        record = known[0] if known else lib.create(ws, {**doc, "name": "Finance Style 2"})
        record = records[record["id"]]
        current = next((v for v in record["versions"] if v["version"] == 2), None)
        if current is None:
            current = dict(version=2, params=lib.params(doc["params"]), locked_fields=copy.deepcopy(doc["locked_fields"]),
                           moments=[], approved_by=None, reviewer_kind="imported", aesthetic_approved=False,
                           distribution_approved=False, training_approved=False, origin_sha256=PACK_SHA256[source.name],
                           origin_file=None, workflow=KEY, created=time.time())
            current["sha256"] = digest(current)
            record["versions"].append(current)
            ws.save()
        elif current.get("workflow") != KEY or current.get("origin_sha256") != PACK_SHA256[source.name]:
            raise Conflict("Finance Style 2 v2 already has a different identity.")
        lib.preset(ws, record["id"], 2)
        return dict(style=record["id"], name=record["name"], version=2, kind="preset", workflow=KEY)


def _clean(text):
    return " ".join(text.split())


def _dec(value):
    return Decimal(value.replace(",", "."))


def _number(value):
    return format(value.normalize(), "f").replace(".", ",")


def _card(title, before, after=None, note=None, reveal=None):
    return dict(title=title, before=before, after=after, note=note, reveal=reveal)


def _find_phrase(groups, requested, start, stop):
    """Match a supplied-SRT phrase and return its distributed word time."""
    words = [(s, e, w) for group in groups for s, e, w in group if start <= s < stop]
    keys = [planner.word_key(w) for _, _, w in words]
    phrase = [planner.word_key(w) for w in requested.split()]
    for i in range(len(words) - len(phrase) + 1):
        if keys[i:i + len(phrase)] == phrase:
            return words[i][0]
    return None


def _opening(groups, first_quote):
    quote = _clean(first_quote)
    amount, period = MONEY.search(quote), PERIOD.search(quote)
    if not amount or not period:
        return None
    amount = _clean(amount.group()).removesuffix(" đồng")
    contrast = _clean(period.group())
    emphasis = _find_phrase(groups, amount, 0, 3)
    timing = _find_phrase(groups, contrast, 0, 3)
    if emphasis is None or timing is None or not 0 <= emphasis < timing <= 2.85:
        return None
    return dict(content=dict(quote=quote, headline=amount.title().replace("Triệu", "triệu").replace("Tỷ", "tỷ"),
                             context="Hôm nay" if "hôm nay" in quote.casefold() else "Giá trị hiện tại", emphasis=amount, contrast=contrast,
                             emphasis_start=emphasis, contrast_start=timing),
                layout=dict(lane=[.074,.061,.852,.149], presenter_side=[.043,.213,.006,.24],
                            face=[.16,.212,.68,.48], captions=[.09,.74,.82,.12]))


def route(beat, groups):
    """Classify whole spoken clauses. Each beat gets one visual controller."""
    quote = _clean(beat["quote"])
    start, end = beat["start"], beat["end"]
    if start < 3:
        opening = _opening(groups, quote)
        return (dict(skill="Opening B", adapter="approved native ASS", reason="Spoken amount and time horizon within hook",
                     opening=opening) if opening else
                dict(skill="Presenter", adapter="native", reason="No two distinct spoken opening anchors within 3 seconds"))
    if CTA.search(quote):
        following = bool(re.search(r"\b(theo dõi|follow)\b", quote, re.I))
        commenting = "bình luận" in quote.casefold()
        label = "Bình luận" if commenting else "Theo dõi" if following else "Đăng ký"
        follow_at = _find_phrase(groups, "theo dõi", start-.05, end) if commenting and following else None
        if follow_at is None and commenting and following:
            follow_at = _find_phrase(groups, "follow", start-.05, end)
        brand = "QuanTechCap" if "quantechcap" in quote.casefold() else None
        return dict(skill="Spoken CTA", adapter="native ASS", reason="CTA is present in the episode",
                    card=_card("Cùng trao đổi", label, "Theo dõi" if follow_at is not None else None,
                               brand, follow_at if follow_at is not None else start))
    if ACTION.search(quote):
        return dict(skill="Shotcraft", adapter="native proof framing", reason="Needs current capture of target → action → visible result")
    amounts, rate, period = list(MONEY.finditer(quote)), RATE.search(quote), PERIOD.search(quote)
    annual = rate is not None and bool(re.search(
        r"^(?:\s*(?:/|mỗi|một|hằng|hàng)?\s*năm)\b", quote[rate.end():], re.I))
    if len(amounts) == 2 and annual and period and re.search(r"\b(giá|món)\b", quote, re.I):
        first, second = amounts
        initial, stated, yearly, years = _dec(first[1]), _dec(second[1]), _dec(rate[1]), int(period[2])
        if first[2].casefold() == second[2].casefold() and 0 < yearly <= 50 and 1 <= years <= 50:
            calculated = initial * (1 + yearly/100) ** years
            after = f"{_number(stated)} {second[2]}"
            at = _find_phrase(groups, after, start-.05, end)
            if abs(calculated-stated) <= Decimal("0.5") and at is not None and end-at >= .8:
                return dict(skill="Motion B-roll", adapter="native ASS", reason="One comparison checks out against the spoken inputs",
                            card=_card("Giá cùng một món đồ", f"{_number(initial)} {first[2]}", after,
                                       f"{years} năm · {_number(yearly)}% mỗi năm", at))
    if amounts and re.search(r"\b(không gửi ngân hàng|tiền mặt)\b", quote, re.I):
        first = amounts[0]
        value = f"{_number(_dec(first[1]))} {first[2]}"
        return dict(skill="Motion B-roll", adapter="native ASS", reason="Keep the negative claim visually clear",
                    card=_card("Tiền mặt giữ lại", value, reveal=start))
    if rate and re.search(r"\blạm phát\b", quote, re.I):
        cadence = " mỗi năm" if annual else ""
        return dict(skill="Motion B-roll", adapter="native ASS", reason="Highlight the spoken rate and its stated cadence",
                    card=_card("Lạm phát", f"{_number(_dec(rate[1]))}%{cadence}", reveal=start))
    return dict(skill="Presenter", adapter="native", reason="No distinct visual improves this spoken beat")


def group_beats(source, seconds, script, beats):
    """Join adjacent premises only when they produce one verified comparison."""
    groups, _ = planner.script_groups(script, seconds, Path(source))
    merged = []
    i = 0
    while i < len(beats):
        first = beats[i]
        i += 1
        if (CTA.search(first["quote"]) and i < len(beats) and CTA.search(beats[i]["quote"])
                and beats[i]["start"] - first["end"] <= .6 and beats[i]["end"] - first["start"] <= 6):
            second = beats[i]
            first = {**first, "quote": first["quote"] + " " + second["quote"],
                     "end": second["end"], "return_to_presenter": second["end"]}
            i += 1
        elif first["role"] == "explain" and MONEY.search(first["quote"]):
            combined = first
            for j in range(i, len(beats)):
                next_beat = beats[j]
                if (next_beat["role"] != "explain" or next_beat["start"] - combined["end"] > 1.25
                        or next_beat["end"] - first["start"] > 11):
                    break
                combined = {**combined, "quote": combined["quote"] + " " + next_beat["quote"],
                            "end": next_beat["end"], "return_to_presenter": next_beat["end"]}
                result = route(combined, groups)
                if result.get("card", {}).get("after"):
                    first = combined
                    i = j + 1
                    break
        merged.append(first)
    return merged


def routes_for(source, seconds, script, beats):
    groups, timing = planner.script_groups(script, seconds, Path(source))
    found = []
    for beat in beats:
        selected = route(beat, groups)
        found.append({**selected, "source_range":[beat["start"],beat["end"]], "timing":timing})
    return found


def bind(host, script, routing, profile):
    supported = profile == "9:16"
    return dict(workflow=KEY, runtime_sha256=identity(), source_sha256=host["source_sha256"],
                script_sha256=digest(script), routes=routing, profile_supported=supported)


def _event(start, end, layer, content):
    from opening_motion_component import stamp
    return f"Dialogue: {layer},{stamp(start)},{stamp(end)},Motion,,0,0,0,,{content}"


def panel_lines(routes, clock):
    """Project editorial body cards onto the kept output clock."""
    def safe(text):
        return text.replace("\\","＼").replace("{","｛").replace("}","｝").replace("\n"," ")
    lines=[]
    for scene in routes:
        card=scene.get("card")
        if not card or scene.get("skipped"):
            continue
        start,end=scene["source_range"]
        span=next(((a,b,o) for a,b,o in clock if a-.02<=start<end<=b+.02),None)
        if not span:
            continue
        left,right,offset=span
        start,end=offset+max(start,left)-left,offset+min(end,right)-left
        reveal=max(start,min(end-.03,offset+card["reveal"]-left))
        lines.append(_event(start,end,2,r"{\an7\move(78,171,78,151,0,233)\p1\bord0\1c&HFAF4EE&\fad(160,100)}m 0 0 l 924 0 924 264 0 264"))
        lines.append(_event(start,end,3,r"{\an7\move(78,171,78,151,0,233)\p1\bord0\1c&HFFDF53&\fad(160,100)}m 0 0 l 924 0 924 7 0 7"))
        for x,y,size,text in [(119,187,40,card["title"]),(119,254,64,card["before"]),(119,347,29,card.get("note"))]:
            if text:
                override=rf"{{\an7\move({x},{y+20},{x},{y},0,233)\fs{size}\bord0\1c&H381F10&\fad(160,100)}}"
                lines.append(_event(start,end,4,override+safe(text)))
        if card["after"]:
            indicator = "+ " if scene["skill"] == "Spoken CTA" else "→ "
            lines.append(_event(reveal,end,4,r"{\an9\move(964,254,950,254,0,233)\fs64\bord0\1c&HAD641C&\fad(160,100)}"+safe(indicator+card["after"])))
    return lines


def opening_ass(binding, clock, plan):
    if not binding.get("profile_supported") or not clock or clock[0][0] != 0 or clock[0][1] < 3 or plan.get("cover"):
        return None
    if any(q["start"] < 3 for q in plan.get("proof", [])):
        return None
    opening=next((row["opening"] for row in binding["routes"] if row.get("opening") and not row.get("skipped")),None)
    if not opening:
        return None
    from fractions import Fraction
    import opening_motion_component
    approved = opening_preset()
    return opening_motion_component.render(opening, approved["variant"], Fraction(30), 90)


def opening_preset():
    # The signed-off design is data. Bind the component and font used to
    # reproduce it, while the export recipe records the current encoder.
    import opening_motion_component as component
    approved = json.loads((preset_files() / "opening-B.json").read_text(encoding="utf-8"))
    runtime = approved["runtime"]
    font = Path(__file__).with_name("fonts") / "DejaVuSans-Bold.ttf"
    if (runtime["component_sha256"] != media.sha(component.__file__)
            or runtime["font"] != media.sha(font)
            or approved["variant"] not in component.STYLES
            or approved["tokens"] != component.TOKENS):
        raise ValueError("Finance Style 2 opening component or font differs from its reviewed design.")
    return approved


def dependencies():
    import opening_motion_component
    files = preset_files()
    return [Path(__file__), Path(opening_motion_component.__file__), files.parent / "motion_render.py",
            *(files / name for name in PACK_SHA256)]


def identity():
    opening_preset()
    return digest([media.sha(file) for file in dependencies()])




def apply(binding, host, settings, plan):
    if (binding['source_sha256'] != host['source_sha256']
            or binding['script_sha256'] != digest(settings['script'])
            or binding['runtime_sha256'] != identity()):
        raise Conflict('Finance Style 2 inputs changed. Plan the current recording and script again.')
    plan['finance_style2'] = binding
    plan['music'] = {'mode': 'off'}
    plan['insert_sound'] = 'none'
    authored = [scene['source_range'] for scene in binding['routes'] if scene.get('card') or scene.get('opening')]
    retained = []
    for event in plan['events']:
        anchor = event['anchor']
        when = anchor.get('timeline_source_pts', anchor['source_pts'])
        if event.get('visual_disabled') or not any(left <= when < right for left, right in authored):
            retained.append(event)
    plan['events'] = retained
