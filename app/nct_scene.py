"""Render one Người Cầm Tiền scene from its recording and timed transcript."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import unicodedata

from PIL import Image, ImageDraw, ImageFont

PROFILES = {"9:16": (1080, 1920), "16:9": (1920, 1080)}
AMBER = "#ffbf49"
WHITE = "#faf8ef"


def normalized(text):
    return " ".join(unicodedata.normalize("NFC", text).split())


def stamp(value):
    hours, minutes, seconds, millis = map(int, re.split("[:,.]", value))
    return hours * 3600 + minutes * 60 + seconds + millis / 1000


def cue_from(path, number):
    cues = re.split(r"\n\s*\n", path.read_text(encoding="utf-8-sig").strip())
    for block in cues:
        lines = block.splitlines()
        if len(lines) >= 3 and lines[0].strip() == str(number):
            start, end = lines[1].split(" --> ")
            return stamp(start), stamp(end), normalized(" ".join(lines[2:]))
    raise ValueError(f"Could not find cue {number} in {path.name}")


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def paint(style, text, size, font_file):
    width, height = size
    short = min(size)
    caption = style["component"] == "caption-keyword"
    base = Image.new("RGBA", size, (0, 0, 0, 0) if caption else "#191b1c")
    draw = ImageDraw.Draw(base)

    def font(px):
        return ImageFont.truetype(str(font_file), round(px * short / 1080))

    def lines(sentence, face, limit):
        result = []
        for word in sentence.split():
            if draw.textlength(word, font=face) > limit:
                raise ValueError("A word exceeds the safe text width")
            if result and draw.textlength(result[-1] + " " + word, font=face) <= limit:
                result[-1] += " " + word
            else:
                result.append(word)
        return result

    if caption:
        keyword = normalized(style["keyword"])
        words = text.split()
        clean = lambda s: s.strip(".,!?…:;“”()").casefold()
        tokens = list(map(clean, words))
        target = list(map(clean, keyword.split()))
        matches = [i for i in range(len(words)) if tokens[i:i+len(target)] == target]
        if not target or len(matches) != 1:
            raise ValueError("Keyword must occur exactly once in this cue")
        for px in (58, 54, 50, 46):
            face = font(px)
            rows = lines(text, face, width * .82)
            if len(rows) <= 3:
                break
        else:
            raise ValueError("Split this long caption at a speech boundary")
        index = 0
        y = height * .67 - (len(rows)-1) * face.size * .52
        for row in rows:
            x = (width - draw.textlength(row, font=face)) / 2
            for word in row.split():
                accent = matches[0] <= index < matches[0] + len(target)
                draw.text((x,y), word, font=face, fill=AMBER if accent else WHITE,
                          anchor="lt", stroke_width=3, stroke_fill="#191918")
                x += draw.textlength(word+" ", font=face)
                index += 1
            y += face.size * 1.26
    elif style["component"] == "source-excerpt":
        title = normalized(style["title"])
        source = normalized(style["source_label"])
        step = style.get("step")
        if not title or not source or (step is not None and (type(step) is not int or not 1 <= step <= 99)):
            raise ValueError("Supply title, source label and an optional step from 1 to 99")
        heading = f"BƯỚC {step:02d}" if step is not None else normalized(style.get("section", "Trích dẫn")).upper()
        left = round(width * .1)
        usable = width - left*2
        pad = round(short * .042)
        face = font(55 if width < height else 48)
        title_face = font(72 if width < height else 65)
        source_face = font(36 if width < height else 30)
        title_rows = lines(title,title_face,usable)
        rows = lines(text,face,usable-2*pad)
        source_rows = lines(source,source_face,usable)
        if not heading or draw.textlength(heading,font=font(34)) > usable:
            raise ValueError("Supply a short section label")
        title_lead = title_face.size*1.18
        content_height = (short*.11 + len(title_rows)*title_lead + 3*pad +
                          len(rows)*face.size*1.34 + len(source_rows)*source_face.size*1.25)
        y = max(height*.1, height*.46-content_height/2)
        if y + content_height > height*.88:
            raise ValueError("Shorten the excerpt or title to fit the text region")
        draw.text((left,y), heading, fill=AMBER,font=font(34),anchor="lt")
        y += short*.07
        for row in title_rows:
            draw.text((left,y),row,font=title_face,fill=WHITE,anchor="lt")
            y += title_lead
        y += short*.04
        bottom = y+2*pad+len(rows)*face.size*1.34
        draw.rounded_rectangle((left,y,width-left,bottom),radius=16,fill="#f5f1e6")
        for i,row in enumerate(rows):
            draw.text((left+pad,y+pad+i*face.size*1.34),row,font=face,fill="#222326",anchor="lt")
        for i,row in enumerate(source_rows):
            draw.text((left,bottom+pad+i*source_face.size*1.25),row,font=source_face,fill="#c7c5bd",anchor="lt")
    else:
        raise ValueError("Unknown scene component")
    return base


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("recording","srt","payload","output","font"):
        parser.add_argument("--"+key, required=True, type=Path)
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument("--ffprobe", default="ffprobe")
    parser.add_argument("--document", type=Path, help="UTF-8 text containing the exact excerpt for a source card")
    args = parser.parse_args(argv)
    if args.output.suffix.lower() != ".mp4" or args.output.resolve() in {p.resolve() for p in (args.recording,args.srt,args.font,args.payload)}:
        raise ValueError("Choose a distinct output MP4")
    settings = json.loads(args.payload.read_text(encoding="utf-8-sig"))
    start,end,text = cue_from(args.srt,settings["cue"])
    probe = json.loads(subprocess.check_output([str(args.ffprobe),"-v","error","-show_format","-show_streams","-of","json",str(args.recording)]))
    if not 0 <= start < end <= float(probe["format"]["duration"]) + .002:
        raise ValueError("Cue outside recording")
    if not any(s["codec_type"]=="audio" for s in probe["streams"]):
        raise ValueError("Expected the speaker's audio in this recording")
    size = PROFILES[settings["profile"]]
    shown = text
    if args.document:
        if settings["component"] != "source-excerpt":
            raise ValueError("Documents apply only to source-excerpt cards")
        shown = normalized(settings.get("quote", ""))
        if not shown or shown not in normalized(args.document.read_text(encoding="utf-8-sig")):
            raise ValueError("Quote must occur verbatim in the source document")
    elif settings.get("quote"):
        raise ValueError("Supply the source document for this quote")
    art = paint(settings,shown,size,args.font)
    w,h = size
    vf = f"[0:v]scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30[v];[v][1:v]overlay=format=auto,format=yuv420p"
    args.output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.output.parent) as temp:
        overlay = Path(temp)/"layer.png"
        video = Path(temp)/"scene.mp4"
        art.save(overlay)
        subprocess.run([str(args.ffmpeg),"-v","error","-nostdin","-ss",str(start),"-i",str(args.recording),
                        "-i",str(overlay),"-filter_complex",vf,"-map","0:a:0","-t",str(round(end-start,6)),
                        "-c:v","libx264","-preset","veryfast","-crf","18","-c:a","aac","-b:a","192k",
                        "-movflags","+faststart",str(video)],check=True)
        os.replace(video,args.output)
    receipt = {"component":settings["component"],"profile":settings["profile"],"cue":settings["cue"],
               "source_interval":[start,end],"text":text,"recording_sha256":sha(args.recording),
               "transcript_sha256":sha(args.srt),"payload_sha256":sha(args.payload),
               "render_sha256":sha(args.output),"review":"NEEDS_REVIEW"}
    receipt["shown_text"] = shown
    if args.document:
        receipt["document_sha256"] = sha(args.document)
    args.output.with_suffix(".receipt.json").write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding="utf8")


if __name__ == "__main__":
    main()
