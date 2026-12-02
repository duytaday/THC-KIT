"""QTC Navy motion treatments. All offsets are relative to the current shot."""
from functools import lru_cache
import math
import re
from PIL import Image, ImageDraw, ImageOps
from navy_stage import centered, place_presenter


def ease(frame, start, length):
    return 1 - (1 - min(1, max(0, (frame - start) / length))) ** 3


@lru_cache(maxsize=1)
def lower_shade():
    shade = Image.new("RGBA", (720, 500))
    draw = ImageDraw.Draw(shade)
    for y in range(500):
        draw.line((0, y, 720, y), fill=(7, 24, 46, round(244 * min(1, y / 300))))
    return shade


def introduction(source, title, frame, palette):
    cut = re.split(r"[,，]", title, maxsplit=1)
    if len(cut) == 1:
        words = title.split()
        mid = max(1, len(words) // 2)
        cut = [" ".join(words[:mid]), " ".join(words[mid:])]
    image = source.copy()
    shade = lower_shade()
    image.paste(shade, (0, 780), shade)
    draw = ImageDraw.Draw(image)
    for start, y, copy, kind, size, color in [
            (0, 924, cut[0].upper(), "bold", 44, palette["white"]),
            (13, 1033, cut[1], "italic", 54, palette["ice"])]:
        t = ease(frame, start, 12)
        if t and copy:
            overlay = Image.new("RGBA", image.size)
            centered(ImageDraw.Draw(overlay), copy, y + round(24 * (1-t)), size, color, kind, 585)
            image.paste(overlay, mask=overlay.getchannel("A").point(lambda a: round(a*t)))
    width = round(175*ease(frame, 4, 14))
    draw.line((350-width, 963, 350+width, 963), fill=palette["ice"], width=3)
    return image


def number(value):
    return format(float(value), ".3f").rstrip("0").rstrip(".").replace(".", ",")


def assumptions(draw, scene, frame, p):
    c = scene["claim"]
    centered(draw, "VÍ DỤ GIẢ ĐỊNH", 300, 29, p["ice"])
    inputs = [("LẠM PHÁT MỖI NĂM", f'{number(c["rate_pct"])}%')]
    if "principal" in c and c.get("unit"):
        inputs.insert(0, ("SỐ TIỀN BAN ĐẦU", f'{number(c["principal"])} {c["unit"]}'))
    if "years" in c:
        inputs.append(("THỜI GIAN", f'{c["years"]} năm'))
    for index,(label,value) in enumerate(inputs):
        t = ease(frame, 10*index, 11)
        if not t:
            continue
        y = 350 + index*171 + round(20*(1-t))
        draw.rounded_rectangle((73,y,627,y+144),18,fill="#122e47",outline=p["line"],width=2)
        centered(draw,label,y+44,24,p["muted"])
        centered(draw,value,y+111,48,p["ice"] if index==1 else p["white"])


def demo(draw, scene, frame, p):
    c = scene["claim"]
    rate, years = float(c["rate_pct"]), int(c["years"])
    amount = float(c["principal"])
    centered(draw, "SỨC MUA  ·  VÍ DỤ GIẢ ĐỊNH", 291, 27, p["ice"])
    centered(draw, f'{number(amount)} {c["unit"]} hôm nay', 383, 51, p["white"])
    centered(draw, f'Lạm phát {number(rate)}%/năm', 442, 32, p["muted"], "regular")
    left, right, top, bottom = 103, 603, 504, 704
    factor = (1 + rate / 100) ** -years
    ceiling = max(1, factor)
    def point(t):
        return (left+round((right-left)*t), bottom-round((bottom-top)*(1+rate/100)**(-years*t)/ceiling))
    draw.line((left, top-12, left, bottom, right+5, bottom), fill=p["line"], width=3)
    progress = ease(frame, 0, 35)
    points = [point(min(i/100, progress)) for i in range(math.ceil(progress*100)+1)]
    if len(points)>1:
        draw.line(points, fill=p["ice"], width=5)
    x,y = point(progress)
    draw.ellipse((x-6,y-6,x+6,y+6), fill=p["white"])
    from navy_render import font
    face = font("Inter.ttf", 25, 500)
    draw.text((left, 728), "Năm 0", font=face, fill=p["muted"], anchor="lm")
    draw.text((right, 728), f"Năm {years}", font=face, fill=p["muted"], anchor="rm")
    if frame >= 28:
        draw.rounded_rectangle((85, 776, 615, 920), radius=18, fill="#122e47", outline=p["line"], width=2)
        centered(draw, f'≈ {number(scene["result"])} {c["unit"]}', 853, 55, p["ice"])
        centered(draw, "Quy về sức mua hôm nay", 898, 26, p["white"], "regular")


def call_to_action(image, source, scene, frame, theme):
    p = theme["palette"]
    place_presenter(image, source, 350, 652, 212, p)
    draw = ImageDraw.Draw(image)
    copy = scene.get("question", "")
    if copy:
        centered(draw, copy, 244, 53, p["ice"], "italic", 585, 3)
    text = scene["text"].lower()
    actions = [(text.index(key), key.upper()) for key in ("bình luận","theo dõi","đăng ký","subscribe","follow") if key in text]
    actions.sort()
    if not actions:
        return
    pos, action = actions[0]
    local = frame
    length = scene["output_frames"][1]-scene["output_frames"][0]
    for index, label in actions[1:]:
        onset = round(length*index/max(len(text),1))
        if frame >= onset:
            action, local = label, frame-onset
    t = ease(local, 0, 12)
    draw.arc((109,411,591,893), start=210, end=210+round(220*t), fill=p["ice"], width=3)
    if t:
        y = 966 + round(16*(1-t))
        draw.rounded_rectangle((139,y-57,561,y+23), radius=38, fill="#15314d", outline=p["ice"], width=2)
        centered(draw, action, y, 42, p["white"])
        if action=="BÌNH LUẬN":
            draw.rounded_rectangle((159,y-33,193,y-9), radius=7, outline=p["ice"], width=2)
            draw.line((166,y-10,165,y-3,174,y-9), fill=p["ice"], width=2)
        else:
            # A small damped ring around the bell, anchored to the follow cue.
            dx = round(4*math.sin(local*.65)*math.exp(-local/12))
            draw.arc((160+dx,y-35,188+dx,y-6),180,360,fill=p["ice"],width=3)
            draw.line((160+dx,y-21,158+dx,y-8,190+dx,y-8,188+dx,y-21),fill=p["ice"],width=2)
            draw.ellipse((171+dx,y-6,177+dx,y),fill=p["ice"])
