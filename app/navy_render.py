"""QTC Navy development renderer. Inputs are local and commands use argv arrays."""
import array
import functools
import hashlib
from fractions import Fraction
import os
import shutil
import subprocess
import tempfile
import wave
from contextlib import ExitStack
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, __version__ as pillow_version
from engine import media
import navy_components
import navy_stage
import navy_motion
from navy_plan import ASSETS, compile_plan, digest, read, style

CLICK = ASSETS.parent / "sounds" / "click.wav"
IMPLEMENTATION = (Path(__file__),Path(__file__).with_name("navy_plan.py"),Path(media.__file__),Path(navy_components.__file__),Path(navy_stage.__file__),Path(navy_motion.__file__))
LOADED_HASHES = tuple(media.sha(path) for path in IMPLEMENTATION)


def ffargs(*args):
    return ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", *map(str,args)]


def run(*args):
    subprocess.run(ffargs(*args), check=True, **media.launch_options())


@functools.lru_cache(maxsize=16)
def font(name, size, weight):
    filename = "PlayfairDisplay-SemiboldItalic.ttf" if name == "Playfair-Italic.ttf" else {
        500: "Inter-Medium.ttf", 800: "Inter-ExtraBold.ttf"}[weight]
    return ImageFont.truetype(str(ASSETS / filename), size)


def lines(text, face, width, maximum):
    rows = []
    for word in text.split():
        if face.getlength(word) > width:
            raise ValueError("TEXT_OVERFLOW")
        if not rows or face.getlength(rows[-1] + " " + word) > width:
            rows.append(word)
        else:
            rows[-1] += " " + word
    if len(rows) > maximum:
        raise ValueError("TEXT_OVERFLOW")
    return rows


def overlay(scene, theme):
    if scene["component"] in ("presenter", "real-return"):
        return None
    typ, palette, layout = theme["type"], theme["palette"], theme["layout"]
    width = layout["text_width"]
    height = 384 if scene["component"] in ("compound", "cpi-source") else layout["hook_height"]
    layer = Image.new("RGB", (theme["canvas"][0],height), palette["navy"])
    draw = ImageDraw.Draw(layer)
    x = (layer.width-width)//2
    if scene["component"] == "cpi-source":
        label, value, comparison, attribution = scene["lines"]
        y = 34
        for text, size, color, weight in [(label,30,"verified_source",800),(value,60,"white",800),
                                          (comparison,31,"ice",500),(attribution,25,"muted",500)]:
            face = font("Inter.ttf",size,weight)
            for row in lines(text,face,width,2):
                draw.text((x,y),row,font=face,fill=palette[color])
                y += size+10
            y += 8
        if y > height:
            raise ValueError("CPI_TEXT_OVERFLOW")
        return layer
    if scene["component"] == "compound":
        c = scene["claim"]
        label = f'Giả định · {c["rate_pct"]}%/năm · {c["years"]} năm'
        text = f'{c["principal"]} → {scene["result"].replace(".",",")} {c["unit"]}'
        face = font("Playfair-Italic.ttf", typ["headline"], typ["emphasis_weight"])
        label_face = font("Inter.ttf", typ["min_footnote"], typ["label_weight"])
        lines(label,label_face,width,1)
        draw.text((x,23),label,font=label_face,fill=palette["muted"])
        top = 69
    elif scene["component"] == "cta":
        text = scene["text"]
        face = font("Playfair-Italic.ttf",typ["headline"],typ["emphasis_weight"])
        top = 104
    else:
        text = scene["text"]
        face = font("Inter.ttf", typ["headline"], typ["heading_weight"])
        top = 125
    rows = lines(text,face,width,3)
    if scene["component"]=="compound":
        for i, row in enumerate(rows):
            draw.text((x,top+i*typ["leading"]),row,font=face,fill=palette["white"])
        start, end = float(c["principal"]), float(scene["result"])
        scale = width/max(start,end)
        for row, label, value in [(0,"Hôm nay",start),(1,f'Sau {c["years"]} năm',end)]:
            y = 215 + row*65
            draw.text((x,y-29),label,font=label_face,fill=palette["muted"])
            draw.rectangle((x,y+6,x+max(1,round(value*scale)),y+15),
                           fill=palette["ice"] if row else palette["white"])
    elif scene["component"] == "cta":
        for i,row in enumerate(rows):
            draw.text((layer.width//2,top+i*typ["leading"]),row,font=face,anchor="ms",fill=palette["ice"])
    else:
        # Port of V6 style/components.cjs drawHeader. Reserve a third line for long Vietnamese.
        top -= max(0,len(rows)-2)*typ["leading"]
        for i,row in enumerate(rows):
            draw.text((350,top+i*typ["leading"]),row,font=face,anchor="ms",
                      fill=palette["white"] if i==0 else palette["ice"])
    draw.line((x,layer.height-12,x+width,layer.height-12), fill=palette["line"], width=2)
    return layer


def composite(frame, layer, local_frame, event, theme):
    if layer is None:
        return
    is_cta = event["component"] == "cta"
    width = theme["layout"]["text_width"]
    x = (frame.width-width)//2
    t = min(1, local_frame / event["local_frame"])
    edge = round(width * (1-(1-t)**3))
    y0 = frame.height-layer.height-75+round(28*(1-t)**3) if is_cta else 0
    frame.paste(layer, (0,y0))
    if edge:
        y = y0+layer.height-12
        ImageDraw.Draw(frame).line((x,y,x+edge,y),fill=theme["palette"]["ice"],width=4)


def video(source, timeline, theme, folder, photo=None, project=None):
    motion = theme.get("composition") == "v6-motion"
    editorial = motion or theme.get("composition") == "v6-editorial"
    title = next((s["text"] for s in timeline["scenes"] if s["component"]=="headline"),"")
    w,h = theme["canvas"]
    filt = f"fps=30:start_time=0,scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1"
    decode = ffargs("-i",source,"-map","0:v:0","-an","-vf",filt,"-pix_fmt","rgb24","-f","rawvideo","pipe:1")
    encode = ffargs("-f","rawvideo","-pixel_format","rgb24","-video_size",f"{w}x{h}","-framerate","30",
                    "-i","pipe:0","-an","-c:v","libx264","-preset","veryfast","-crf","18","-pix_fmt","yuv420p",folder/"picture.mp4")
    panels = {s["event"]: navy_components.render_panel(s,theme,folder) for s in timeline["scenes"]
              if s["component"] == "real-return"}
    events = {e["id"]:e for e in timeline["events"]}
    with ExitStack() as stack:
        log = stack.enter_context((folder/"codec.log").open("wb"))
        dec = stack.enter_context(subprocess.Popen(decode,stdout=subprocess.PIPE,stderr=log,**media.launch_options()))
        enc = stack.enter_context(subprocess.Popen(encode,stdin=subprocess.PIPE,stderr=log,**media.launch_options()))
        index = 0
        try:
            opening = next((s for s in timeline["scenes"] if s["component"]=="headline"),None)
            for shot_index, scene in enumerate(timeline["scenes"]):
                # Carry the closing composition over the uncut recording tail.
                # The source keeps moving; only the last editorial action holds.
                previous = timeline["scenes"][shot_index-1] if shot_index else None
                tail_cta = (motion and previous and previous["component"]=="cta"
                            and not scene["span"] and shot_index==len(timeline["scenes"])-1)
                cutaway = None
                if scene.get("cutaway"):
                    asset = scene["cutaway"]
                    path = project / asset["file"]
                    if media.sha(path) != asset["sha256"]:
                        raise ValueError("CUTAWAY_CHANGED")
                    crop = ":".join(str(n) for n in asset["crop"])
                    duration = scene["source_frames"][1]-scene["source_frames"][0]
                    args = ffargs("-ss",asset["in_ms"]/1000,"-i",path,"-an","-vf",
                                  f"fps=30,crop={crop},scale=592:440:force_original_aspect_ratio=increase,crop=592:440",
                                  "-frames:v",duration,"-pix_fmt","rgb24","-f","rawvideo","pipe:1")
                    cutaway = stack.enter_context(subprocess.Popen(args, stdout=subprocess.PIPE, stderr=log, **media.launch_options()))
                panel = None
                if scene.get("event") in panels:
                    args = ffargs("-i",panels[scene["event"]],"-an","-pix_fmt","rgb24","-f","rawvideo","pipe:1")
                    panel = stack.enter_context(subprocess.Popen(args, stdout=subprocess.PIPE, stderr=log, **media.launch_options()))
                layer = navy_stage.plate(scene,theme,title,photo) if editorial else overlay(scene,theme)
                start,end = scene["source_frames"]
                while index < end:
                    pixels = dec.stdout.read(w*h*3)
                    if len(pixels) != w*h*3:
                        raise ValueError(f"MISSING_VIDEO_FRAME {index}")
                    if index >= start:
                        frame = Image.frombytes("RGB",(w,h),pixels)
                        panel_image = None
                        if panel:
                            chunk = panel.stdout.read(720*532*3)
                            if len(chunk) != 720*532*3:
                                raise ValueError("INCOMPLETE_HYPERFRAMES_PANEL")
                            panel_image = Image.frombytes("RGB",(720,532),chunk)
                        local = index-start
                        if motion and opening and (scene is opening or (not scene["span"] and index < opening["source_frames"][0] and end==opening["source_frames"][0] and start==0)):
                            opening_start = opening["source_frames"][0]
                            if timeline["scenes"][0]["span"] is None and timeline["scenes"][0]["source_frames"] == [0,opening_start]:
                                opening_start=0
                            frame = navy_motion.introduction(frame,title,index-max(0,opening_start),theme["palette"])
                        elif tail_cta:
                            original = frame
                            frame = Image.new("RGB",(w,h),theme["palette"]["navy"])
                            navy_motion.call_to_action(frame,original,previous,index-previous["source_frames"][0],theme)
                        elif motion and (cutaway or scene["component"] in ("buying-power","cta") or (scene["component"]=="cpi-source" and scene["claim"].get("kind")=="HYPOTHETICAL")):
                            source_frame = frame
                            frame = layer.copy()
                            d = ImageDraw.Draw(frame)
                            palette = theme["palette"]
                            if scene["component"]=="cta":
                                d.rectangle((0,0,719,1279),fill=palette["navy"])
                                navy_motion.call_to_action(frame,source_frame,scene,local,theme)
                            else:
                                d.rectangle((0,220,719,998),fill=palette["navy"])
                                if cutaway:
                                    chunk=cutaway.stdout.read(592*440*3)
                                    if len(chunk)!=592*440*3:
                                        raise ValueError("INCOMPLETE_CUTAWAY " + scene["span"])
                                    frame.paste(Image.frombytes("RGB",(592,440),chunk),(54,397))
                                    navy_stage.centered(d,scene["cutaway"]["label"],347,35,palette["white"])
                                    navy_stage.centered(d,scene["cutaway"]["credit"],891,25,palette["muted"],"regular",590,2)
                                elif scene["component"]=="cpi-source":
                                    navy_motion.assumptions(d,scene,local,palette)
                                else:
                                    navy_motion.demo(d,scene,local,palette)
                                navy_stage.place_presenter(frame,source_frame,*theme["layout"]["circle"],palette)
                        elif editorial:
                            frame = navy_stage.paint(frame,layer,scene,theme,panel_image,index-start)
                        else:
                            composite(frame,layer,index-start,events.get(scene.get("event")),theme)
                            if panel_image:
                                frame.paste(panel_image,(0,0))
                        enc.stdin.write(frame.tobytes())
                    index += 1
            enc.stdin.close()
            if enc.wait():
                raise ValueError("ENCODE_FAILED")
        finally:
            if enc.poll() is None:
                enc.kill()
            if dec.poll() is None:
                dec.kill()


def cue_evidence(samples, events, rate=48000, fps=30):
    evidence=[]
    for event in events:
        if event["cue"] != "tick":
            continue
        expected=event["output_frame"]*rate//fps
        first=max(0,expected-4*rate//fps)
        window=samples[first:expected+4*rate//fps+1]
        if not window or not any(window):
            raise ValueError("CUE_SIGNAL_MISSING")
        measured=first+max(range(len(window)),key=lambda i:abs(window[i]))
        if abs(measured-expected)>rate//fps:
            raise ValueError("CUE_VISUAL_DRIFT")
        evidence.append(dict(event=event["id"],expected=expected,measured=measured,delta_samples=measured-expected))
    return evidence


def mix(source, timeline, theme, folder, package_cues=None):
    # Use a common stereo 48 kHz source before taking sample-exact cuts.
    run("-i",source,"-map","0:a:0","-vn","-ar","48000","-ac","2","-c:a","pcm_s16le",folder/"conform.wav")
    with wave.open(str(folder/"conform.wav"),"rb") as original, wave.open(str(folder/"voice.wav"),"wb") as voice:
        voice.setparams(original.getparams())
        for scene in timeline["scenes"]:
            a,b = scene["source_frames"]
            original.setpos(min(a*1600,original.getnframes()))
            count = (b-a)*1600
            buf = original.readframes(count)
            if len(buf) != count*4:
                missing = count-len(buf)//4
                if b != timeline["source_end_frame"] or missing > timeline["max_tail_pad_samples"]:
                    raise ValueError("MISSING_AUDIO_SAMPLES")
                buf += bytes(missing*4)
            voice.writeframesraw(buf)
    # Independently replay the map in bounded chunks; compare PCM, including
    # declared tail silence, before applying gain or mixing effects.
    expected = hashlib.sha256()
    padded = 0
    with wave.open(str(folder/"conform.wav"),"rb") as src:
        for scene in timeline["scenes"]:
            a,b = scene["source_frames"]
            src.setpos(min(a*1600,src.getnframes()))
            left = (b-a)*1600
            while left:
                count = min(left,48000)
                block = src.readframes(count)
                missing = count - len(block)//4
                padded += missing
                expected.update(block + bytes(missing*4))
                left -= count
    actual=hashlib.sha256()
    with wave.open(str(folder/"voice.wav"),"rb") as output:
        for block in iter(lambda:output.readframes(48000),b""):
            actual.update(block)
    if actual.digest()!=expected.digest():
        raise ValueError("VOICE_SOURCE_MAP_MISMATCH")
    length = timeline["frames"]*1600
    policy = theme["audio"]
    if package_cues:
        checks = package_cues(timeline,folder)
    else:
        with wave.open(str(CLICK),"rb") as wav:
            if (wav.getframerate(),wav.getsampwidth(),wav.getnchannels()) != (48000,2,1):
                raise ValueError("CUE_FORMAT_CHANGED")
            samples = array.array("h",wav.readframes(wav.getnframes()))
        bed = array.array("h",[0])*length
        for event in timeline["events"]:
            if event["cue"] == "tick":
                begin = event["output_sample"] - policy["click_peak_sample"]
                for idx,sample in enumerate(samples[:length-begin],begin):
                    bed[idx] = round(policy["click_gain"]*sample)
        with wave.open(str(folder/"cues.wav"),"wb") as wav:
            wav.setparams((1,2,48000,length,"NONE","not compressed"))
            wav.writeframes(bed.tobytes())
        checks=cue_evidence(bed,timeline["events"])
    run("-i",folder/"voice.wav","-i",folder/"cues.wav","-filter_complex",
        "[0:a][1:a]amix=inputs=2:normalize=0:duration=first","-c:a","pcm_f32le",folder/"mix.wav")
    m = media.loudness(folder/"mix.wav")
    target = policy["target_lufs"]
    normalize = (f"loudnorm=I={target}:TP=-2.2:LRA=11:measured_I={m['input_i']}:measured_TP={m['input_tp']}:"
                 f"measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}:linear=true")
    run("-i",folder/"picture.mp4","-i",folder/"mix.wav","-map","0:v:0","-map","1:a:0",
        "-af",normalize,"-ar","48000","-c:v","copy","-c:a","aac","-b:a","192k","-movflags","+faststart",folder/"edit.mp4")
    return dict(cue_landings=checks,voice_pcm_sha256=actual.hexdigest(),source_map_pcm_sha256=expected.hexdigest(),
                tail_silence_samples=padded,voice_pcm_wav_sha256=media.sha(folder/"voice.wav"),
                cue_stem_wav_sha256=media.sha(folder/"cues.wav"))


def qc(folder,timeline,theme):
    path = folder/"edit.mp4"
    run("-xerror","-i",path,"-map","0:v:0","-map","0:a:0","-f","null","-")
    v = media.stream(path,"video")
    a = media.stream(path,"audio")
    level = media.loudness(path)
    p = theme["audio"]
    frames = timeline["frames"]
    checks = dict(full_decode=True, frame_count=int(v["nb_frames"])==frames,
                  canvas=[v["width"],v["height"]]==theme["canvas"],fps=v["avg_frame_rate"]=="30/1",
                  audio_duration=abs(float(a["duration"])-frames/30)<=1/30,
                  final_loudness=p["range_lufs"][0]<=level["input_i"]<=p["range_lufs"][1],
                  true_peak=level["input_tp"]<=p["max_dbtp"])
    return dict(sha256=media.sha(path),plan_hash=timeline["plan_hash"],style_hash=timeline["style_lock"],
                checks=checks,integrated_lufs=level["input_i"],true_peak_dbtp=level["input_tp"],
                frames=frames,duration_seconds=frames/30, technical_subset="PASS" if all(checks.values()) else "FAIL",
                status="NEEDS_REVIEW" if all(checks.values()) else "REVISE",
                release="BLOCKED", blockers=timeline["blockers"]+["V6_PARITY_PENDING","EDITORIAL_AND_AUDIO_REVIEW_PENDING",
                 "FULL_GATE_COVERAGE_PENDING"])


def moving_presenter(source, exported, timeline, theme):
    """Compare an unobstructed presenter band with its mapped source, at 30fps.

    Only valid for current core layouts; full-frame inserts need their own mask.
    A one-second static interval in both recordings is a valid presenter hold.
    """
    w,h=theme["canvas"]
    conform=f"fps=30:start_time=0,scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,"
    band="crop=iw:trunc(ih/5):0:trunc(ih*0.42),scale=16:8,format=gray"
    def signatures(path,filt):
        return subprocess.check_output(ffargs("-i",path,"-an","-vf",filt,"-f","rawvideo","pipe:1"),**media.launch_options())
    original=signatures(source,conform+band)
    output=signatures(exported,band)
    if theme.get("composition") in ("v6-editorial","v6-motion"):
        # Sample the face inside the circle wherever the master switches layout.
        amended=bytearray(output)
        for kind,roi in [("data","crop=130:130:285:1023"),("cta","crop=260:260:220:522")]:
            relevant=[s for s in timeline["scenes"] if (s["component"] in (navy_stage.DATA | {"field-roll"}) if kind=="data" else s["component"]=="cta")]
            last=timeline["scenes"][-1]
            if (theme.get("composition")=="v6-motion" and kind=="cta" and not last["span"]
                    and len(timeline["scenes"])>1 and timeline["scenes"][-2]["component"]=="cta"):
                relevant.append(last)
            if relevant:
                track=signatures(exported,roi+",scale=16:8,format=gray")
                for scene in relevant:
                    a,b=scene["output_frames"]
                    amended[a*128:b*128]=track[a*128:b*128]
        output=bytes(amended)
    return check_motion(original,output,timeline)


def check_motion(original,output,timeline):
    stride=128
    def change(data,i,j):
        left=data[i*stride:(i+1)*stride]
        right=data[j*stride:(j+1)*stride]
        if min(len(left),len(right))!=stride:
            raise ValueError("INCOMPLETE_MOTION_SAMPLE")
        return sum(abs(a-b) for a,b in zip(left,right))/stride
    failures=[]
    compared=0
    mapped=[i for scene in timeline["scenes"] for i in range(*scene["source_frames"])]
    for j in range(30,len(mapped),15):
        indices=(j-30,j-20,j-10,j)
        if mapped[j]-mapped[j-30]!=30:
            continue
        original_motion=max(change(original,mapped[indices[0]],mapped[k]) for k in indices[1:])
        encoded_motion=max(change(output,indices[0],k) for k in indices[1:])
        compared+=1
        if original_motion>=3 and encoded_motion<=0.25:
            failures.append(j)
    return dict(checked_windows=compared,freeze_end_frames=failures,
                status="FAIL" if failures else ("PASS" if compared else "UNKNOWN"))


def render(source,packet,plan,out):
    timeline = compile_plan(packet,plan)
    theme = style(timeline["style_lock"])
    if media.sha(source)!=timeline["source_sha256"]:
        raise ValueError("SOURCE_CHANGED")
    if media.sha(CLICK)!=theme["audio"]["click_sha256"]:
        raise ValueError("CUE_CHANGED")
    if LOADED_HASHES != tuple(media.sha(path) for path in IMPLEMENTATION):
        raise ValueError("ENGINE_CHANGED_RESTART_WORKER")
    runtime = dict(pillow=pillow_version,ffmpeg=subprocess.check_output(["ffmpeg","-version"]).splitlines()[0].decode(),
                   code=list(LOADED_HASHES))
    key = digest(dict(timeline=timeline,runtime=runtime))
    out.mkdir(parents=True,exist_ok=True)
    version = out/key
    if version.exists():
        old = read(version/"qc.json")
        if (old["sha256"] != media.sha(version/"edit.mp4") or old["render_key"] != key
                or digest(read(version/"timeline.json"))!=digest(timeline)
                or digest(read(version/"plan.json"))!=timeline["plan_hash"]):
            raise ValueError("CACHE_CORRUPT")
        return version
    if shutil.disk_usage(out).free < 512*1024**2 + float(Fraction(packet["source"]["duration"]))*192000 + timeline["frames"]*50000:
        raise ValueError("BLOCKED_STORAGE")
    with tempfile.TemporaryDirectory(dir=out,prefix=".navy-") as temp:
        root = Path(temp)
        photo=None
        if theme.get("composition")=="v6-editorial" and packet.get("illustration_sha256"):
            import io
            blob=(out.parent/"illustration.jpg").read_bytes()
            if hashlib.sha256(blob).hexdigest()!=packet["illustration_sha256"]:
                raise ValueError("ILLUSTRATION_CHANGED")
            photo=Image.open(io.BytesIO(blob)).convert("RGB")
        video(source,timeline,theme,root,photo,out.parent)
        audio_evidence = mix(source,timeline,theme,root)
        result = qc(root,timeline,theme)
        movement=moving_presenter(source,root/"edit.mp4",timeline,theme)
        result["presenter_motion"]=movement
        if movement["status"]=="FAIL":
            result["technical_subset"]="FAIL"
            result["status"]="REVISE"
            result["blockers"].append("PRESENTER_FREEZE")
        if media.sha(source)!=timeline["source_sha256"]:
            raise ValueError("SOURCE_CHANGED_DURING_RENDER")
        if LOADED_HASHES != tuple(media.sha(path) for path in IMPLEMENTATION):
            raise ValueError("ENGINE_CHANGED_RESTART_WORKER")
        publish = root/"complete"
        publish.mkdir()
        if (root/"components").exists():
            os.replace(root/"components",publish/"components")
        os.replace(root/"edit.mp4",publish/"edit.mp4")
        result.update(render_key=key,runtime=runtime,timeline_hash=digest(timeline),**audio_evidence)
        for name,value in [("qc",result),("timeline",timeline),("plan",plan)]:
            media.write_json(publish/(name+".json"),value)
        try:
            publish.rename(version)
        except OSError:
            if not version.exists() or read(version/"qc.json")["sha256"] != media.sha(version/"edit.mp4"):
                raise
    return version
