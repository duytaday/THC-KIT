"""Frame-aligned cuts, proof footage, word emphasis and punch-ins on one speech clock."""

import json
import math
from pathlib import Path

from .media import duration, ff, finish_audio, output_size, sha, stream, verify_av, write_json,video_encoder_args

FPS, WIDTH, HEIGHT = 30, 1080, 1920


def timestamp(seconds):
    centis = round(seconds * 100)
    return f"{centis // 360000}:{centis // 6000 % 60:02}:{centis // 100 % 60:02}.{centis % 100:02}"


def literal(text):
    if not isinstance(text, str) or not text.strip() or any(c in text for c in "\r\n"):
        raise ValueError("Caption and title text must be plain, single-line text")
    return text.strip()


def srt_time(seconds):
    millis = round(seconds * 1000)
    return f"{millis // 3600000:02}:{millis // 60000 % 60:02}:{millis // 1000 % 60:02},{millis % 1000:03}"


def event(start, end, style, body):
    return f"Dialogue: 0,{timestamp(start)},{timestamp(end)},{style},,0,0,0,,{body}"


def caption_y(plan,start,end,preferred):
    boxes=[q['anchors'][key] for q in plan.get('proof',[]) if q['start']<end and q['end']>start
           for key in ('roi','result_roi','contact_roi') if q.get('anchors',{}).get(key)]
    for y in dict.fromkeys((preferred,390 if preferred>900 else 1500)):
        if not any(x<1020 and x+w>60 and top<y+85 and top+h>y-85 for x,top,w,h in boxes):return y
    raise ValueError('Captions overlap the supplied target/result at both positions. Adjust the source crop or insert before exporting.')


def attach_brand_clip(plan, asset, source_duration):
    """Use a clear presenter span after the hook, on the shared source clock."""
    if asset.get('source_sha256') and sha(asset['path']) != asset['source_sha256']:
        raise ValueError('The supplied branding clip changed; import the new source.')
    start_frame = 90
    hold = min(60, math.floor(asset['duration']*FPS + 1e-6))
    if hold < 24:
        return {'status':'omitted', 'reason':'Branding clip has less than 0.8 seconds of video.'}
    occupied = [(q['start'], q['end']) for q in [*plan['proof'], *plan.get('punches', [])]]
    occupied += [(q['source_start'], q['source_end']) for q in plan.get('motion_specs', [])]
    for left, right in plan.get('keep') or [[0, source_duration]]:
        cursor = max(start_frame, math.ceil(left*FPS - 1e-6))
        limit = math.floor(right*FPS + 1e-6)
        for a, b in sorted(occupied) + [(right, right)]:
            before, after = math.floor(a*FPS + 1e-6), math.ceil(b*FPS - 1e-6)
            if after <= cursor:
                continue
            if min(before, limit) >= cursor+hold:
                plan['brand_clip'] = dict(file=asset['path'], asset=asset['id'],
                                         source_start=cursor/FPS, source_end=(cursor+hold)/FPS,
                                         media_start=0, role='branding')
                return {'status':'used', **plan['brand_clip']}
            cursor = max(cursor, after)
    return {'status':'omitted', 'reason':'No clear presenter interval after the opening and outside proof or motion.'}


def adapt_profile(plan, profile):
    """Prepare final geometry while retaining the shared source and audio clocks."""
    width, height = output_size(profile)
    if profile == '9:16':
        return {'profile': profile, 'adaptations': []}
    from . import layouts
    plan['output_profile'] = profile
    notes = []
    scenes = plan.get('motion_specs', [])
    if any(not scene.get('allow_profile_fallback') for scene in scenes) or plan.get('presenter_scenes'):
        raise ValueError('An authored portrait scene needs a checked 16:9 treatment before export.')
    if scenes:
        notes.extend(dict(scene=scene['id'], treatment='Keep base picture and narration; omit the automatic portrait motion')
                     for scene in scenes)
        plan['motion_specs'] = []
    for clip in plan['proof']:
        portrait_crop = clip.get('crop')
        if 'landscape_crop' in clip:
            clip['crop'] = clip.pop('landscape_crop')
            notes.append(dict(scene=clip['id'], treatment='Creator-defined landscape window in source pixels',
                              crop=clip['crop']))
        if clip.get('framing'):
            if not clip.pop('allow_profile_fallback', False):
                raise ValueError('An authored proof crop needs an explicit 16:9 treatment.')
            del clip['framing']
            notes.append(dict(scene=clip['id'], treatment='Fit the real screen recording without stretching'))
        anchors = clip.get('anchors', {})
        if anchors:
            video = stream(clip['file'], 'video')
            cw, ch, cx, cy = clip.get('crop', [video['width'], video['height'], 0, 0])
            scale = min(width/cw, height/ch)
            pw, ph, px0, py0 = portrait_crop or [video['width'], video['height'], 0, 0]
            portrait_scale = min(1080/pw, 1920/ph)
            for key, source_keys in (
                ('roi', ('roi_source', 'target_roi')),
                ('result_roi', ('result_roi_source',)),
                ('contact_roi', ()),
            ):
                box = next((anchors[k] for k in source_keys if anchors.get(k)), None)
                if key == 'result_roi' and box is None and anchors.get('target_roi'):
                    box = anchors.get('result_roi')
                if key == 'contact_roi' and anchors.get('contact_point_source'):
                    x, y = anchors['contact_point_source']
                    if not (cx<=x<cx+cw and cy<=y<cy+ch):
                        raise ValueError(f"Landscape crop removes the contact point in {clip['id']}.")
                    px = round((width-cw*scale)/2+(x-cx)*scale)
                    py = round((height-ch*scale)/2+(y-cy)*scale)
                    anchors[key] = [px-8, py-8, 16, 16]
                    continue
                if box is None and anchors.get(key):
                    x, y, w, h = anchors[key]
                    box = ((x-(1080-pw*portrait_scale)/2)/portrait_scale+px0,
                           (y-(1920-ph*portrait_scale)/2)/portrait_scale+py0,
                           w/portrait_scale, h/portrait_scale)
                if box is not None:
                    x, y, w, h = box
                    if x<cx-.01 or y<cy-.01 or x+w>cx+cw+.01 or y+h>cy+ch+.01:
                        raise ValueError(f"Landscape crop removes part of the {key} in {clip['id']}.")
                    anchors[key] = [round((width-cw*scale)/2+(x-cx)*scale),
                                    round((height-ch*scale)/2+(y-cy)*scale),
                                    round(w*scale), round(h*scale)]
        protected = [anchors[k] for k in ('roi','result_roi','contact_roi') if anchors.get(k)]
        protected += [[width//4, round(height*y)-65, width//2, 130] for y in (.18, .84)]
        clip['layout_decision'] = layouts.resolve(clip, protected, canvas=(width, height))

    anchors_by_kind = {'ui_focus':'roi', 'contact':'contact_roi', 'result':'result_roi'}
    for cue in plan.get('events', []):
        kind, anchor = cue['kind'], cue['anchor']
        cue.pop('protected_regions', None)
        if kind in anchors_by_kind:
            t = anchor.get('timeline_source_pts', anchor.get('source_pts'))
            box = next((clip.get('anchors', {}).get(anchors_by_kind[kind]) for clip in plan['proof']
                        if clip['start'] <= t < clip['end']), None)
            if box and min(box[2:]) >= 8:
                cue['roi'] = box
                continue
        elif kind in ('chapter', 'speaker', 'keyword'):
            if cue.get('roi'):
                x, y, w, h = cue['roi']
                cue['roi'] = [round(x*width/1080), round(y*height/1920),
                              round(w*width/1080), max(8, round(h*height/1920))]
            continue
        cue.pop('roi', None)
        if not cue.get('visual_disabled'):
            notes.append(dict(cue=cue['id'], treatment='Retain sound timing; omit unbound portrait graphic'))
        cue['visual_disabled'] = True
    return {'profile': profile, 'adaptations': notes}


def render(source, plan, out, *, scene_preview=False, verify_decode=True, prefix_seconds=None):
    out=out.resolve()
    source = source.resolve(strict=True)
    profile = plan.get('output_profile','9:16')
    width,height = output_size(profile)
    landscape = profile=='16:9'
    if landscape and (plan.get('motion_specs') or plan.get('presenter_scenes')
                      or any(q.get('framing') for q in plan.get('proof',[]))):
        raise ValueError('This scene uses a portrait-only motion or layout. Choose a checked landscape treatment.')
    input_seconds = duration(stream(source, "video"))
    stream(source, "audio")
    spans = plan.get("keep") or [[0, input_seconds]]
    if plan.get('motion_specs'):
        import motion_hooks
        motion_hooks.before_render(plan,input_seconds,FPS)
        import source_context
        for entry in plan['motion_specs']:source_context.verify_entry(entry,source,input_seconds,plan.get('fit','contain'),plan.get('punches',[]))
        for dependency in plan.get('style_dependencies',[]):
            if sha(dependency['file'])!=dependency['source_sha256']:raise ValueError('Style reference changed after its source observations; inspect it again')
    graph, clock = [], []
    total = 0.0
    for i, (start, end) in enumerate(spans):
        start, end = round(start * FPS) / FPS, round(end * FPS) / FPS
        if not 0 <= start < end <= input_seconds + 0.5 / FPS or (clock and start < clock[-1][1]):
            raise ValueError("keep intervals must be ordered, disjoint and within the source")
        clock.append((start, end, total))
        graph += [
            f"[0:v]fps=30,trim=start={start}:end={end},setpts=PTS-STARTPTS[v{i}]",
            f"[0:a]atrim=start={start}:end={end},asetpts=PTS-STARTPTS[a{i}]",
        ]
        total += end - start
    pairs = "".join(f"[v{i}][a{i}]" for i in range(len(clock)))
    graph.append(f"{pairs}concat=n={len(clock)}:v=1:a=1[body][speech]")

    def interval(start, end):
        if not math.isfinite(start) or not math.isfinite(end) or start >= end:
            raise ValueError("Invalid cue interval")
        for left, right, offset in clock:
            if left - 0.00001 <= start < right and start < end <= right + 0.5 / FPS + 0.00001:
                return offset + start - left, offset + min(end, right) - left
        raise ValueError(f"Cue {start}..{end} falls outside a kept interval; revise the edit plan")

    ass = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0
ScaledBorderAndShadow: yes
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cue,DejaVu Sans,64,&H00FFFFFF,&H00FFFFFF,&H00121010,&H60000000,-1,0,0,0,100,100,0,0,1,4,1,5,90,90,0,1
Style: Title,DejaVu Sans,68,&H00FFFFFF,&H00FFFFFF,&H00121010,&H60000000,-1,0,0,0,100,100,0,0,1,5,1,5,90,90,0,1
Style: Badge,DejaVu Sans,58,&H00FFFFFF,&H00FFFFFF,&H00BA0021,&H00BA0021,-1,0,0,0,100,100,0,0,3,14,0,5,90,90,0,1
Style: Motion,DejaVu Sans,54,&H00FFFFFF,&H00FFFFFF,&H00101010,&H00101010,-1,0,0,0,100,100,0,0,1,0,0,8,0,0,0,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    if landscape:
        ass = ass.replace('PlayResX: 1080','PlayResX: 1920').replace('PlayResY: 1920','PlayResY: 1080')
        ass = ass.replace('Style: Cue,DejaVu Sans,64','Style: Cue,DejaVu Sans,52')
    mode = plan.get("caption_mode", "reel")
    if mode not in {"reel", "guide"}:
        raise ValueError("caption_mode must be reel or guide")
    position = {"bottom": 1500, "top": 390}[plan.get("caption_position", "bottom")]
    clean = plan.get("style") == "clean"

    def for_ass(text):
        return text.replace("\\", "＼").replace("{", "｛").replace("}", "｝")

    lines, subtitles = [], []
    previous = -1
    for page in plan.get("captions", []):
        if not 1 <= len(page) <= 4:
            raise ValueError("Use 1 to 4 spoken words per caption page")
        words = [literal(word) for _, _, word in page]
        page_start, page_end = interval(page[0][0], page[-1][1])
        if landscape:
            page_position=round(height*(.18 if mode!='reel' and position<900 else .84))
            # Landscape captions can switch bands when a measured result would be obscured.
            boxes = []
            for clip in plan.get('proof', []):
                if clip['start'] >= page[-1][1] or clip['end'] <= page[0][0]:
                    continue
                anchors = clip.get('anchors', {})
                for key in ('roi','result_roi','contact_roi'):
                    if not anchors.get(key):
                        continue
                    if key == 'result_roi' and 'result' in anchors:
                        result_at = clip['start'] + anchors['result'] - clip['source_start']
                        if result_at >= page[-1][1]:
                            continue
                    boxes.append(anchors[key])
            candidates=(page_position,round(height*(.84 if page_position<height/2 else .18)))
            page_position=next((y for y in candidates if not any(top<y+65 and top+h>y-65 for _,top,_,h in boxes)),None)
            if page_position is None:
                raise ValueError('Landscape captions would hide protected proof in both caption bands.')
        else:
            page_position=caption_y(plan,page[0][0],page[-1][1],1536 if mode=='reel' else position)
        subtitles.extend(
            [
                str(len(subtitles) // 4 + 1),
                f"{srt_time(page_start)} --> {srt_time(page_end)}",
                " ".join(words),
                "",
            ]
        )
        for i, (s, e, _) in enumerate(page):
            s, e = interval(s, e)
            if s < previous - 0.00001:
                raise ValueError("Caption words overlap or are out of order")
            previous = e
            display = [for_ass(w) for w in words]
            display[i] = r"{\c&H23A6F5&}" + display[i] + r"{\c&HFFFFFF&}"
            x = width//2
            if mode == "reel":
                body = r"{\pos("+str(x)+","+str(page_position)+")}" + words[i].upper()
            else:
                prefix = r"{\pos(" +str(x)+","+ str(page_position) + ")}"
                if clean:
                    if i:
                        continue
                    lines.append(
                        event(
                            page_start,
                            page_end,
                            "Cue",
                            prefix + " ".join(for_ass(w) for w in words),
                        )
                    )
                    continue
                body = prefix + " ".join(display)
            lines.append(event(s, e, "Cue", body))

    (out / "captions.srt").write_text("\n".join(subtitles), encoding="utf-8")
    pulses = []
    last = -1
    for punch in plan.get("punches", []):
        start, end = interval(punch["start"], punch["end"])
        if start < last or end - start < 0.2:
            raise ValueError("Punches must be ordered, separated and last at least 0.2 seconds")
        last = end
        ramp = min(0.4, (end - start) / 2)
        pulses.append(f"max(0,min(1,min((ot-{start})/{ramp},({end}-ot)/{ramp})))")
        if punch.get("zoom_only"):
            continue
        title = for_ass(literal(punch["title"]))
        pop = r"{\pos("+str(width//2)+","+str(round(height*.22))+r")\fscx85\fscy85\t(0,140,\fscx104\fscy104)\t(140,240,\fscx100\fscy100)}"
        lines.append(event(start, end, "Title", pop + title))
    finance=plan.get('finance_style2')
    opening_text=None
    if plan.get('motion_specs') or finance:
        lines=[line.replace('Dialogue: 0,','Dialogue: 10,',1) for line in lines]
    if finance:
        import finance_style2
        opening_text=finance_style2.opening_ass(finance,clock,plan)
        if opening_text:
            (out/'finance-opening.ass').write_text(opening_text,encoding='utf-8-sig')
        lines.extend(finance_style2.panel_lines(finance['routes'],clock))
    (out / "captions.ass").write_text(ass + "\n".join(lines) + "\n", encoding="utf-8-sig")
    if plan.get('motion_specs'):
        import motion_render
        (out/'motion.ass').write_text(ass,encoding='utf-8-sig')
        receipts=[]
        for scene in plan['motion_specs']:
            start,end=interval(scene['source_start'],scene['source_end'])
            if abs((end-start)*FPS-scene['context']['frames'])>1:raise ValueError('Trim changed an animation span; reassign its source cues before render.')
            receipts.append(motion_render.append_ass(out/'motion.ass',scene,round(start*FPS),show_status=scene_preview))
        write_json(out/'motion-render-receipt.json',receipts)
    z = "1" + "".join("+0.08*" + p for p in pulses)
    fit = (
        f"scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2"
        if plan.get("fit") == "contain" or landscape
        else f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height}"
    )
    graph.append(
        "[body]" + fit + ",setsar=1,"
        f"zoompan=z='{z}':x='(iw-iw/zoom)*0.5':y='(ih-ih/zoom)*0.38':"
        f"d=1:s={width}x{height}:fps={FPS}[face]"
    )
    args = ["-i", source]
    picture = "face"
    from . import layouts
    presenter_scenes=[dict(start=q['start'],end=q['end'],decision=q['layout_decision']) for q in plan.get('proof',[]) if q.get('layout_decision',{}).get('resolved')=='presenter_pip']
    presenter_scenes += list(plan.get('presenter_scenes',[]))
    presenter_scenes.sort(key=lambda q:q['start'])
    if any(a['end']>b['start']+1e-6 for a,b in zip(presenter_scenes,presenter_scenes[1:])):raise ValueError('Presenter layouts overlap. Keep one presenter layout per scene.')
    if presenter_scenes:
        graph.append('[face]split='+str(len(presenter_scenes)+1)+'[baseface]'+''.join(f'[hostpip{i}]' for i in range(len(presenter_scenes))))
        picture='baseface'
    prev_end = 0
    for i, clip in enumerate(plan.get("proof", []), 1):
        start, end = interval(clip["start"], clip["end"])
        offset = float(clip.get("source_start", 0))
        file = Path(clip["file"]).expanduser().resolve(strict=True)
        if (
            start < prev_end-0.000001
            or offset < 0
            or duration(stream(file, "video")) < offset + end - start - 0.01
        ):
            raise ValueError("Check proof clip duration, order or overlap")
        prev_end = end
        args.extend(["-i", file])
        crop = ""
        if "crop" in clip:
            # Crop in source coordinates before fitting a screen recording to the vertical canvas.
            w, h, x, y = clip["crop"]
            if not all(type(n) is int for n in (w, h, x, y)):
                raise ValueError("Proof crop must use integer pixels [width,height,x,y]")
            video = stream(file, "video")
            if min(w, h) < 2 or min(x, y) < 0 or x + w > video["width"] or y + h > video["height"]:
                raise ValueError("Proof crop extends beyond the screen recording")
            crop = f"crop={w}:{h}:{x}:{y},"
        fit=f"{crop}scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2"
        if clip.get('framing'):
            if crop:raise ValueError('Keep one proof crop controller')
            import demo_framing
            video=stream(file,'video')
            fit=demo_framing.filter(clip['framing'],video['width'],video['height'])+f",setpts=PTS-STARTPTS+{start}/TB"
        graph.append(
            f"[{i}:v]trim=start={offset}:duration={end - start},setpts=PTS-STARTPTS+{start}/TB,"
            f"fps=30,{fit},setsar=1[proof{i}]"
        )
        graph.append(
            f"[{picture}][proof{i}]overlay=eof_action=pass:enable='gte(t,{start})*lt(t,{end})'[mix{i}]"
        )
        picture = f"mix{i}"
    from . import enhance
    resolved_events=enhance.events_for(plan,clock)
    picture=enhance.visuals(graph,picture,plan,resolved_events,out,total,args)
    # Explanatory backgrounds are authored illustration, never product proof.
    for i,scene in enumerate(plan.get('presenter_scenes',[])):
        start,end=interval(scene['start'],scene['end'])
        graph.append(f"[{picture}]drawbox=x=0:y=0:w=iw:h=ih:color=0xf8f4eb:t=fill:enable='gte(t,{start})*lt(t,{end})'[explain{i}]")
        picture=f'explain{i}'
    if plan.get('motion_specs'):
        graph.append(f'[{picture}]ass=motion.ass:fontsdir=fonts[motionpicture]');picture='motionpicture'
    for i,scene in enumerate(presenter_scenes):
        start,end=interval(scene['start'],scene['end']);decision=scene['decision'];x,y,w,h=decision['rect']
        graph.append(layouts.presenter_filter(f'hostpip{i}',decision,f'pip{i}'))
        graph.append(f"[{picture}][pip{i}]overlay=x={x}:y={y}:eof_action=pass:enable='gte(t,{start})*lt(t,{end})'[pipmix{i}]")
        picture=f'pipmix{i}'
    cover = plan.get('cover')
    if cover:
        if cover['frames'] != 12 or sha(cover['file']) != cover['sha256']:
            raise ValueError('Cover changed. Select the original posting asset again.')
        index = args.count('-i')
        args.extend(['-loop','1','-framerate','30','-i',cover['file']])
        graph.append(f"[{index}:v]scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1[coverpic]")
        graph.append(f"[{picture}][coverpic]overlay=shortest=1:enable='lt(t,0.4)'[covered]")
        picture = "covered"
    for i, effect in enumerate(plan.get('region_emphasis', [])):
        if effect['profile'] != profile:
            continue
        from playhead import REGION_COLORS
        from style_annotations import region_geometry
        box = region_geometry(effect['region'])
        start, end = interval(effect['source_start'], effect['source_end'])
        x, y, w, h = (round(box['x']*width), round(box['y']*height),
                       round(box['w']*width), round(box['h']*height))
        color = REGION_COLORS[effect['palette']]
        thickness = max(3, round(min(width,height)*.005))
        steps = ((start, min(end,start+.1), .5),
                 (min(end,start+.1), max(min(end,start+.1),end-.13), .92),
                 (max(min(end,start+.1),end-.13), end, .55))
        for step, (left, right, alpha) in enumerate(steps):
            if right <= left:
                continue
            output = f'regionoutline{i}_{step}'
            graph.append(f"[{picture}]drawbox=x={x}:y={y}:w={w}:h={h}:t={thickness}:"
                         f"color=0x{color}@{alpha}:enable='gte(t,{left:.6f})*lt(t,{right:.6f})'[{output}]")
            picture = output
    audio = "speech"
    if opening_text:
        graph.append(f"[{picture}]ass=finance-opening.ass:fontsdir=fonts[financehook]")
        picture="financehook"
    graph.append(f"[{picture}]ass=captions.ass:fontsdir=fonts[captioned]")
    clip = plan.get('brand_clip')
    if clip:
        start, end = interval(clip['source_start'], clip['source_end'])
        index = args.count('-i')
        args.extend(['-i', clip['file']])
        max_w, max_h = round(width*.28/2)*2, round(height*.22/2)*2
        graph.append(f"[{index}:v]fps={FPS},trim=start={clip['media_start']}:duration={end-start},"
                     f"setpts=PTS-STARTPTS+{start}/TB,scale={max_w}:{max_h}:force_original_aspect_ratio=decrease:"
                     "force_divisible_by=2,setsar=1[brandvideo]")
        graph.append(f"[captioned][brandvideo]overlay=x=W-w-36:y=36:eof_action=pass:enable='gte(t,{start})*lt(t,{end})'[branded]")
        brand_base = 'branded'
    else:
        brand_base = 'captioned'
    brand=plan.get('branding')
    if brand:
        ranges=[]
        for left,right,offset in clock:
            a,b=max(left,brand['source_start']),min(right,brand['source_end'])
            if a<b:ranges.append((offset+a-left,offset+b-left))
        if not ranges:raise ValueError('Logo interval was removed; reassign its source times')
        enabled='('+ '+'.join(f'gte(t,{a})*lt(t,{b})' for a,b in ranges)+')'
        for span in [*plan.get('proof',[]),*plan.get('motion_specs',[])]:
            a,b=interval(span.get('start',span.get('source_start')),span.get('end',span.get('source_end')))
            enabled+=f'*not(gte(t,{a})*lt(t,{b}))'
        index=sum(1 for a in args if a=='-i');args.extend(['-loop','1','-framerate','30','-i',brand['file']])
        graph.append(f"[{index}:v]scale={brand['width']}:{brand['height']},format=rgba[logo]")
        graph.append(f"[{brand_base}][logo]overlay=x={brand['x']}:y={brand['y']}:shortest=1:enable='{enabled}'[final]")
    else:graph.append(f'[{brand_base}]null[final]')
    (out / "filters.txt").write_text(";\n".join(graph), encoding="utf-8")
    target = out / "edit.mp4"
    intermediate = out / "picture-and-voice.mov"
    limit=[]
    render_seconds=total
    if prefix_seconds is not None:
        if not 0<float(prefix_seconds)<total:raise ValueError('Prefix must end inside the full timeline')
        render_seconds=round(float(prefix_seconds)*FPS)/FPS;limit=['-t',render_seconds]
    ff(
        *args,
        "-filter_complex_threads",
        "2",
        "-filter_complex_script",
        "filters.txt",
        "-map",
        "[final]",
        "-map",
        f"[{audio}]",
        *video_encoder_args(),
        '-r','30','-fps_mode','cfr','-video_track_timescale','15360',
        "-threads",
        "4",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "pcm_s24le",
        "-ar",
        "48000",
        *limit,
        intermediate,
        cwd=out,
    )
    mix_plan=plan
    if plan.get('music',{}).get('automation'):
        import copy
        mix_plan=copy.deepcopy(plan);mapped=[]
        for cue in plan['music']['automation']:
            a,b=cue['source_range']
            for left,right,offset in clock:
                lo,hi=max(a,left),min(b,right)
                if hi>lo:mapped.append(dict(start=offset+lo-left,end=offset+hi-left,gain_db=cue['gain_db'],reason=cue.get('reason','')))
        mix_plan['music']['automation']=mapped
    levels = enhance.mix(intermediate,target,mix_plan,[e for e in resolved_events if e['master_frame']<round(render_seconds*FPS)],out,render_seconds,scene_preview=scene_preview)
    intermediate.unlink()
    write_json(
        out / "edit-review.json",
        {
            "verdict": "NEEDS_REVIEW",
            "source_sha256": sha(source),
            "output_audio": levels,
            "scene_preview": scene_preview,
            "video_encoding": json.loads((out/'ffmpeg-encode.jsonl').read_text(encoding='utf-8').splitlines()[-1]) if (out/'ffmpeg-encode.jsonl').exists() else None,
            "time_map_source_in_out_master_in": clock,
            "verified": verify_av(target, render_seconds, FPS,decode=verify_decode,profile=profile),
        },
    )
