"""Portrait editorial layouts measured from the QTC V6 contact sheet."""
from functools import lru_cache
from PIL import Image, ImageDraw, ImageOps

DATA = {"compound", "buying-power", "cpi-source", "real-return", "editorial-quote"}


@lru_cache(maxsize=6)
def circle_mask(size):
    mask = Image.new("L", (size*2, size*2))
    ImageDraw.Draw(mask).ellipse((0,0,size*2-1,size*2-1), fill=255)
    return mask.resize((size,size),Image.Resampling.LANCZOS)


def place_presenter(output, source, cx, cy, radius, palette):
    # A square face crop from the portrait recording, above chest level.
    face = ImageOps.fit(source.crop((0,210,720,930)), (2*radius,2*radius), method=Image.Resampling.BILINEAR)
    ImageDraw.Draw(output).ellipse((cx-radius-3,cy-radius-3,cx+radius+2,cy+radius+2), fill=palette["ice"])
    output.paste(face,(cx-radius,cy-radius),circle_mask(2*radius))


def centered(draw, text, y, size, color, kind="bold", width=580, rows=2):
    from navy_render import font, lines
    for actual in range(size,20,-1):
        face = font("Playfair-Italic.ttf" if kind=="italic" else "Inter.ttf", actual,500 if kind=="regular" else 800)
        try:
            wrapped = lines(text,face,width,rows)
            break
        except ValueError:
            continue
    else:
        raise ValueError("EDITORIAL_TEXT_OVERFLOW")
    for i,line in enumerate(wrapped):
        draw.text((350,y+i*(actual+7)),line,font=face,anchor="ms",fill=color)


def plate(scene, theme, title, photo):
    p = theme["palette"]
    stage = Image.new("RGB",(720,1280),p["navy"])
    d = ImageDraw.Draw(stage)
    words = title.split()
    split = min(range(1,len(words)),key=lambda i: abs(len(" ".join(words[:i]))-len(" ".join(words[i:])))) if len(words)>1 else len(words)
    centered(d," ".join(words[:split]).upper(),126,37,p["white"],rows=1)
    centered(d," ".join(words[split:]).upper(),181,42,p["ice"],rows=1)
    d.line((50,211,650,211),fill=p["line"],width=2)
    kind = scene["component"]
    if kind not in DATA or kind=="real-return":
        return stage
    def card(box):
        d.rounded_rectangle(box, radius=17,fill="#122e47",outline=p["line"],width=2)
    def tag(text, accent):
        card((70,253,630,311))
        centered(d,text,293,28,accent,rows=1)
    if kind=="cpi-source":
        label,value,comparison,attribution=scene["lines"]
        hypothetical=scene["claim"].get("kind")=="HYPOTHETICAL"
        accent=p["ice"] if hypothetical else p["verified_source"]
        tag("VÍ DỤ GIẢ ĐỊNH" if hypothetical else "THAM CHIẾU THỰC TẾ",accent)
        if hypothetical and photo:
            stage.paste(ImageOps.fit(photo,(548,297)),(76,329))
        else:
            centered(d,label,489,42,p["white"])
        card((72,650,628,870))
        centered(d,value,752,67,accent)
        centered(d,comparison,819,28,p["white"],"regular")
        centered(d,attribution,935,25,p["muted"],"regular")
    elif kind in ("compound","buying-power"):
        c=scene["claim"]
        tag("VÍ DỤ TÍNH TOÁN",p["ice"])
        centered(d,f'{c["rate_pct"]}%/năm · {c["years"]} năm',365,30,p["muted"],"regular")
        labels=("Sức mua ban đầu","Sức mua còn lại") if kind=="buying-power" else ("Giá ban đầu","Giá sau kỳ tính")
        nums=[float(c["principal"]),float(scene["result"])]
        for i,(label,val) in enumerate(zip(labels,nums)):
            y=405+205*i
            card((70,y,630,y+180))
            centered(d,label,y+48,29,p["muted"])
            amount=format(val,"g").replace(".",",")
            centered(d,f'{amount} {c["unit"]}',y+112,49,p["white"] if i==0 else p["ice"])
            d.rounded_rectangle((95,y+139,605,y+153),7,fill=p["line"])
            d.rounded_rectangle((95,y+139,95+max(1,round(510*val/max(nums))),y+153),7,fill=p["ice"] if i else p["white"])
        centered(d,"Quy về sức mua hôm nay" if kind=="buying-power" else "Cùng hàng hóa qua hai thời điểm",906,29,p["muted"],"regular")
    else:
        card((65,414,635,823))
        centered(d,scene["text"],540,48,p["ice"],"italic",518,4)
    return stage


def paint(source, plate, scene, theme, panel, local_frame):
    p=theme["palette"]
    kind=scene["component"]
    frame=plate.copy()
    d=ImageDraw.Draw(frame)
    if kind in DATA:
        if panel is not None:
            frame.paste(panel.crop((60,0,654,532)).resize((690,618),Image.Resampling.BICUBIC),(10,304))
        place_presenter(frame,source,*theme["layout"]["circle"],p)
    elif kind=="cta":
        place_presenter(frame,source,350,652,222,p)
        centered(d,scene["text"],316,53,p["ice"],"italic",580,2)
        progress=min(1,(local_frame+1)/12)
        d.line((350-int(148*progress),951,350+int(148*progress),951),fill=p["ice"],width=3)
    else:
        frame.paste(ImageOps.fit(source,(720,1065),method=Image.Resampling.BILINEAR,centering=(.5,.35)),(0,215))
    return frame
