"""Opening motion audition, versioned creator selection, and final render."""

import argparse
import json
import math
import re
import shutil
import subprocess
import sys
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory

from engine import media
from motion_specs import clean_text
from revisions import digest
from revision_cache import payloads, probe, same_packets

import opening_motion_component as component

CONTRACT = {
    "required": True, "placement": "overlay_existing_opening",
    "start_seconds": 0, "duration_seconds": 3,
    "voice_policy": "preserve_original_continuous",
    "added_timeline_duration_seconds": 0, "downstream_time_offset_seconds": 0,
    "presenter_visibility": "visible_by_default", "content_source": "current_episode_opening",
    "style_source": "approved_preset", "variants_requested": 3,
    "selection_policy": "creator_selection", "missing_component_behavior": "explicit_failure",
}
ROOT = Path(__file__).parent
FONT = ROOT / "fonts/DejaVuSans-Bold.ttf"


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def bound_path(value, folder):
    if not isinstance(value,str) or not value.strip():
        raise ValueError("Provide an existing source or transcript path.")
    path = (folder / value).resolve()
    if not path.is_file():
        raise ValueError(f"Missing opening asset: {path}")
    return path


def number(value, low, high):
    return type(value) in (int,float) and math.isfinite(value) and low<=value<=high


def rect(value):
    if (not isinstance(value,list) or len(value)!=4 or not all(number(x,0,1) for x in value)
            or not value[2] or not value[3] or value[0]+value[2]>1 or value[1]+value[3]>1):
        raise ValueError("Use a normalized rectangle [x,y,width,height] inside the frame.")
    return value


def overlaps(a,b):
    return a[0]<b[0]+b[2] and b[0]<a[0]+a[2] and a[1]<b[1]+b[3] and b[1]<a[1]+a[3]


def words(value):
    return re.findall(r"\w+",value.casefold())


def subsequence(phrase, quoted):
    return any(quoted[i:i+len(phrase)]==phrase for i in range(len(quoted)))


def episode(path):
    path = Path(path).resolve()
    data = load(path)
    configured = data.get("opening_hook",{})
    if (not isinstance(configured,dict) or configured.keys()!=CONTRACT.keys()
            or any(type(configured[key]) is not type(val) or configured[key]!=val for key,val in CONTRACT.items())):
        raise ValueError("Invalid opening_hook contract. It must overlay existing time [0,3) and preserve the voice and downstream clock.")
    source = bound_path(data.get("recording"),path.parent)
    transcript = bound_path(data.get("transcript"),path.parent)
    if media.sha(source)!=data.get("recording_sha256"):
        raise ValueError("Recording identity changed. Realign the opening transcript to the current recording.")
    content = data["content"]
    quote = clean_text(content["quote"])
    supplied = load(transcript)
    if not isinstance(supplied,list) or not supplied or not isinstance(supplied[0].get("words"),list):
        raise ValueError("Supply a word-aligned opening transcript (segments with words/start/end).")
    word_rows = supplied[0]["words"]
    audible = words(" ".join(row["word"].strip() for row in word_rows))
    if words(quote)!=audible or not number(word_rows[0]["start"],0,2.9):
        raise ValueError("The exact quote must match the first aligned transcript segment.")
    for key,limit in (("headline",38),("context",24),("emphasis",18),("contrast",24)):
        text = content[key]
        if text!=clean_text(text) or "\n" in text or not words(text) or len(text)>limit:
            raise ValueError(f"{key} must be a clean short caption of at most {limit} characters.")
        if not subsequence(words(text),audible):
            raise ValueError(f"{key} needs a phrase from this recording's opening.")
    for key in ("emphasis","contrast"):
        t = content[key+"_start"]
        fragments = [words(row["word"].strip()) for row in word_rows]
        phrase = words(content[key])
        for i,row in enumerate(word_rows):
            leading = [word for part in fragments[i:] for word in part][:len(phrase)]
            if number(t,0,2.85) and abs(row["start"]-t)<=.05 and leading==phrase:
                break
        else:
            raise ValueError(f"{key} timing does not match its recorded word anchor.")
    layout = data["layout"]
    lane,side = rect(layout["lane"]),rect(layout["presenter_side"])
    face,caption = rect(layout["face"]),rect(layout["captions"])
    if lane[2]<.42 or lane[3]<.13 or side[2]>.02 or any(
            overlaps(target,protect) for target in (lane,side) for protect in (face,caption)):
        raise ValueError("Opening graphics need a usable lane and side rail outside the protected face and captions.")
    profile = data.get("profile")
    media.output_size(profile)
    return source,transcript,data


def clock(path):
    video = media.stream(path,"video")
    fps = Fraction(video["avg_frame_rate"])
    if not 20<=fps<=60 or video.get("pix_fmt")!="yuv420p":
        raise ValueError("Use a constant-frame-rate 20–60 fps yuv420p THC delivery recording.")
    tick = Fraction(video["time_base"])
    rows = probe(path,"-select_streams","v:0","-show_frames","-show_entries",
                 "frame=best_effort_timestamp")["frames"]
    stamps = [int(row["best_effort_timestamp"])*tick for row in rows]
    if not stamps or any(abs(pts-i/fps)>tick/2 for i,pts in enumerate(stamps)):
        raise ValueError("The video must have a zero-based, constant frame clock. Export a CFR base first.")
    return video,fps,stamps


def installed():
    if not FONT.is_file():
        raise ValueError("Opening motion cannot render. Missing bundled DejaVu Sans font.")
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        raise ValueError("Opening motion cannot render. Install FFmpeg and FFprobe.")
    filters = subprocess.check_output(["ffmpeg","-hide_banner","-filters"],
                                      stderr=subprocess.STDOUT,**media.launch_options())
    if not re.search(rb"\bass\s+V->V",filters):
        raise ValueError("Opening motion cannot render. FFmpeg requires the libass filter.")
    engine = subprocess.check_output(["ffmpeg","-version"],**media.launch_options()).splitlines()[0]
    return {
        "version":component.VERSION,"engine":engine.decode(errors="replace"),"font":media.sha(FONT),
        "component_sha256":media.sha(Path(component.__file__)),"driver_sha256":media.sha(Path(__file__)),
        "base_clock":media.sha(ROOT/"revision_cache.py"),
        "ass_primitives":media.sha(ROOT/"motion_render.py"),
    }


def frame_count(fps, seconds):
    # Sample on [0, seconds); the first excluded frame is ceil(seconds*fps).
    return math.ceil(fps*seconds)


def frame_hashes(path):
    raw = subprocess.check_output(["ffmpeg","-v","error","-i",str(path),"-an","-f","framemd5","-"],
                                  **media.launch_options()).decode("ascii")
    return [line.rsplit(",",1)[1].strip() for line in raw.splitlines() if not line.startswith("#")]


def isolate(folder, rate, n, w, h):
    # Downscaled isolated stream still uses the exact same ASS and fonts.
    target = folder/"isolated.mp4"
    media.ff("-f","lavfi","-i",f"color=black:size={w//2}x{h//2}:rate={rate}",
             "-vf","ass=overlay.ass:fontsdir=fonts","-frames:v",n+1,"-c:v","libx264","-crf",0,
             target,cwd=folder)
    hashes = frame_hashes(target)
    # YUV420 black produced by the color source (limited-range Y and neutral UV).
    import hashlib
    pixels = (w//2)*(h//2)
    black = hashlib.md5(bytes([16])*pixels+bytes([128])*(pixels//2),usedforsecurity=False).hexdigest()
    if not hashes or hashes[-1]!=black:
        raise ValueError("Opening overlay is still visible on the frame after its contracted end.")
    return hashes


def verify_motion(hashes, n, fps):
    if (len(hashes)!=n+1 or hashes[0]==hashes[n]
            or len(set(hashes[:frame_count(fps,Fraction(3,10))]))<3
            or len(set(hashes[:n]))<max(8,n//5)):
        raise ValueError("Opening motion failed: isolated graphic lacks motion, onset or a clean boundary.")


def encode(source, target, folder, seconds=None):
    arguments = ["-i",source,"-map","0:v:0","-map","0:a","-map","0:s?",
                 "-vf","ass=overlay.ass:fontsdir=fonts","-fps_mode","passthrough",
                 "-c:v","libx264","-preset","veryfast","-crf",17,"-pix_fmt","yuv420p",
                 "-c:a","copy","-c:s","copy","-movflags","+faststart"]
    if seconds is not None:
        arguments += ["-t",float(seconds)]
    media.ff(*arguments,target,cwd=folder)


def verify_output(source, target, source_pts, fps, preview_frames, audio_streams):
    video,output_fps,actual = clock(target)
    if output_fps!=fps or len(actual)!=preview_frames or any(
            abs(a-b)>Fraction(video["time_base"])/2 for a,b in zip(source_pts,actual)):
        raise ValueError("Opening render changed downstream picture timestamps.")
    for index in range(audio_streams):
        kind = f"a:{index}"
        new_audio = payloads(target,kind)
        base_audio = payloads(source,kind)
        expected = base_audio if preview_frames==len(source_pts) else [
            row for row in base_audio if row[0]<float(preview_frames/fps)-.0000001]
        if not new_audio or not same_packets(new_audio,expected):
            raise ValueError("Opening render changed original audio packets or their timestamps.")
    media.ff("-xerror","-i",target,"-f","null","-")


def verify_join(source,target,n,lane):
    def pictures(path):
        return subprocess.check_output([
            "ffmpeg","-v","error","-i",str(path),"-an","-vf",
            f"select='eq(n,0)+eq(n,{n})',scale=216:384,format=gray","-fps_mode","passthrough","-frames:v","2",
            "-pix_fmt","gray","-f","rawvideo","-",
        ], **media.launch_options())

    size = 216*384
    original,rendered = pictures(source),pictures(target)
    if len(original)!=len(rendered) or len(rendered)!=2*size:
        raise ValueError("Could not compare the first frame and the overlay boundary.")
    onset = sum(abs(a-b)>=16 for a,b in zip(original[:size],rendered[:size]))/size
    boundary = sum(abs(a-b)>=16 for a,b in zip(original[size:],rendered[size:]))/size
    if onset<.006*lane[2]*lane[3] or boundary>=.003:
        raise ValueError(f"Integrated graphic onset or visual return failed on decoded frames "
                         f"(first-frame change {onset:.3%}, boundary change {boundary:.3%}).")
    return {"onset_changed_fraction":round(onset,5),"boundary_changed_fraction":round(boundary,5)}


def preset(path,runtime):
    approved = load(path)
    body = {key:value for key,value in approved.items() if key!="id"}
    if (approved.get("id")!=digest(body) or approved.get("state")!="APPROVED_PRESET"
            or approved.get("variant") not in component.STYLES or approved.get("runtime")!=runtime
            or approved.get("tokens")!=component.TOKENS or approved.get("opening_hook")!=CONTRACT):
        raise ValueError("Invalid or outdated approved preset. Render candidates and request a fresh creator selection.")
    return approved


def contact(folder, variants):
    rows = []
    for i,variant in enumerate(variants):
        rows += ["-i",folder/variant/"view.mp4"]
    labels = "".join(
        f"[{i}:v]fps=5,select='eq(n,0)+eq(n,4)+eq(n,9)+eq(n,13)+eq(n,15)+eq(n,19)',"
        f"scale=216:384:force_original_aspect_ratio=decrease,pad=216:384:(ow-iw)/2:(oh-ih)/2,"
        f"setsar=1,tile=6x1[r{i}];" for i in range(len(variants)))
    labels += "".join(f"[r{i}]" for i in range(len(variants)))+f"vstack=inputs={len(variants)}"
    media.ff(*rows,"-filter_complex",labels,"-frames:v",1,"-update",1,folder/"contact.jpg")


def render(request, output, approved_path=None):
    source,transcript,data = episode(request)
    runtime = installed()
    approved = preset(approved_path,runtime) if approved_path else None
    video,fps,pts = clock(source)
    w,h = media.output_size(data["profile"])
    if (video["width"],video["height"])!=(w,h) or video.get("sample_aspect_ratio","1:1")!="1:1":
        raise ValueError("Base recording and opening layout must use the same native output profile.")
    audio = [s for s in media.probe(source) if s["codec_type"]=="audio"]
    if not audio or any(s["codec_name"]!="aac" for s in audio):
        raise ValueError("A delivery baseline with original AAC voice is required to preserve audio without a transcode.")
    n = frame_count(fps,3)
    if len(pts)<frame_count(fps,5):
        raise ValueError("Supply at least five seconds of recording to review the return after the hook.")
    variants = [approved["variant"]] if approved else list(component.STYLES)
    identity = {
        "plan":data,"request":str(Path(request).resolve()),"recording":media.sha(source),"transcript":media.sha(transcript),
        "runtime":runtime,"style_tokens":component.TOKENS,"preset":approved and approved["id"],
        "size":[w,h],"fps":str(fps),"audio":"all_original_aac_packets",
    }
    key = digest(identity)
    output = Path(output).resolve()
    output.mkdir(parents=True,exist_ok=True)
    destination = output/key[:20]
    if destination.is_dir():
        return receipt(destination/"receipt.json", runtime)
    with TemporaryDirectory(dir=output,prefix=".opening-") as tmp:
        folder = Path(tmp)/key[:20]
        folder.mkdir()
        state = {"status":"PLANNED","identity":identity}
        media.write_json(folder/"receipt.json",state)
        entries = {}
        for variant in variants:
            take = folder/variant
            (take/"fonts").mkdir(parents=True)
            shutil.copy2(FONT,take/"fonts"/FONT.name)
            ass = take/"overlay.ass"
            ass.write_text(component.render(data,variant,fps,n),encoding="utf-8")
            hashes = isolate(take,str(fps),n,w,h)
            verify_motion(hashes,n,fps)
            target = take/"view.mp4"
            count = len(pts) if approved else frame_count(fps,6)
            count = min(count,len(pts))
            encode(source,target,take,None if approved else (count/fps if count<len(pts) else None))
            verify_output(source,target,pts,fps,count,len(audio))
            try:
                join = verify_join(source,target,n,data["layout"]["lane"])
            except ValueError as error:
                raise ValueError(f"Variant {variant}: {error}") from error
            entries[variant] = {"file":f"{variant}/view.mp4","sha256":media.sha(target),
                                "isolated":f"{variant}/isolated.mp4","isolated_sha256":media.sha(take/"isolated.mp4"),
                                "ass_sha256":media.sha(ass),"distinct_graphic_frames":len(set(hashes[:n])),
                                "first_frame_visible":True,"frame_after_overlay_clear":True,
                                "decoded_join":join,
                                "unchanged_audio_packets":True,"verified_video_frames":count,
                                "states":["PLANNED","RENDERED","TECHNICAL_PASS","NEEDS_CREATIVE_REVIEW"]}
        if not approved:
            contact(folder,variants)
        report = {"status":"NEEDS_CREATIVE_REVIEW","id":key,"identity":identity,
                  "timeline":{"first_frame":0,"end_exclusive":n,"effective_resume_seconds":float(n/fps),
                              "quantization":"frame sample < 3.000; first excluded frame = ceil(3 × fps)",
                              "added_seconds":0,"downstream_offset_seconds":0},
                  "variants":entries,"kind":"master" if approved else "audition"}
        media.write_json(folder/"receipt.json",report)
        if media.sha(source)!=identity["recording"] or media.sha(transcript)!=identity["transcript"]:
            raise ValueError("Source or transcript changed during rendering. Rebuild from the new revision.")
        try:
            folder.rename(destination)
        except FileExistsError:
            return receipt(destination/"receipt.json",runtime)
    return receipt(destination/"receipt.json",runtime)


def receipt(path,runtime):
    path = Path(path).resolve()
    row = load(path)
    if (row["id"]!=digest(row["identity"]) or row["identity"]["runtime"]!=runtime
            or row["status"]!="NEEDS_CREATIVE_REVIEW"):
        raise ValueError("Opening receipt is stale or incomplete. Re-render before using it.")
    for variant,record in row["variants"].items():
        if variant not in component.STYLES or record["file"]!=f"{variant}/view.mp4":
            raise ValueError("Invalid opening variant receipt.")
        if any(media.sha(path.parent/rel)!=record[expected] for rel,expected in (
                (record["file"],"sha256"),(f"{variant}/isolated.mp4","isolated_sha256"),
                (f"{variant}/overlay.ass","ass_sha256"))):
            raise ValueError("Preview, component or evidence changed. Re-render before selection.")
    return {**row,"receipt":str(path)}


def select(path,variant,reviewer,sha,out):
    runtime = installed()
    review = receipt(path,runtime)
    if (review["kind"]!="audition" or variant not in review["variants"]
            or review["variants"][variant]["sha256"]!=sha):
        raise ValueError("Selection must name an audition candidate and its reviewed MP4 SHA-256.")
    if not reviewer.strip() or len(reviewer)>120:
        raise ValueError("Name the creator who selected the opening style.")
    identity = review["identity"]
    source,transcript,current = episode(identity["request"])
    if (current!=identity["plan"] or media.sha(source)!=identity["recording"]
            or media.sha(transcript)!=identity["transcript"]):
        raise ValueError("Opening inputs changed after rendering. Refresh the audition before approval.")
    approved = {"schema_version":1,"state":"APPROVED_PRESET","variant":variant,"tokens":component.TOKENS,
                "version":1,"opening_hook":CONTRACT,"runtime":runtime,"reviewer":reviewer.strip(),
                "selection":{"audition":review["id"],"preview_sha256":sha}}
    approved["id"] = digest(approved)
    out = Path(out)
    out.mkdir(parents=True,exist_ok=True)
    target = out/f"opening-{variant}-v1-{approved['id'][:12]}.json"
    if not target.exists():
        media.write_json(target,approved)
    return {**approved,"preset":str(target.resolve())}


def cli(argv=None):
    parser = argparse.ArgumentParser(prog="thc opening-motion",description=__doc__)
    commands = parser.add_subparsers(dest="action",required=True)
    make = commands.add_parser("render")
    make.add_argument("--request",type=Path,required=True)
    make.add_argument("--out",type=Path,required=True)
    make.add_argument("--preset",type=Path)
    choose = commands.add_parser("select")
    choose.add_argument("--receipt",type=Path,required=True)
    choose.add_argument("--variant",choices=component.STYLES,required=True)
    choose.add_argument("--reviewer",required=True)
    choose.add_argument("--preview-sha256",required=True)
    choose.add_argument("--out",type=Path,required=True)
    args = parser.parse_args(argv)
    try:
        result = (render(args.request,args.out,args.preset) if args.action=="render" else
                  select(args.receipt,args.variant,args.reviewer,args.preview_sha256,args.out))
        print(json.dumps(result,ensure_ascii=False,indent=2))
        return 0
    except (OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError) as error:
        print(json.dumps({"status":"ERROR","error":str(error)},ensure_ascii=False),file=sys.stderr)
        return 3


if __name__=="__main__":
    sys.exit(cli())
