"""Extract playable reference excerpts and editorial component candidates."""
import argparse
import html
import json
from pathlib import Path
import re
import subprocess
import uuid

from engine import media
from revisions import digest
from reverse_edit import FORMAT, finite, load, source_span, tool_version

SCHEMA = 'thc-reference-extracts/1'
KINDS = {'broll', 'demo', 'animation', 'caption', 'graphic', 'layout', 'transition', 'audio_cue'}
MEDIA_NAME = re.compile(r'[0-9a-f]{64}\.(?:mp4|jpg|m4a)')
PTS_TOLERANCE = .003
GALLERY_SCRIPT = '''const q=document.querySelector('#q'),k=document.querySelector('#kind');
function filter(){
 const term=q.value.toLocaleLowerCase('vi').trim();
 for(const c of document.querySelectorAll('article')) {
  c.hidden=!!((k.value&&c.dataset.kind!==k.value)||!c.textContent.toLocaleLowerCase('vi').includes(term));
 }
}
q.addEventListener('input',filter); k.addEventListener('change',filter);'''


def root_for(workspace):
    return Path(workspace) / 'reference-library'


def catalog(root):
    file = root / 'library.json'
    return load(file) if file.is_file() else dict(format=SCHEMA, excerpts={}, components={})


def frames(file, start=None, end=None):
    args = ['ffprobe','-v','error','-select_streams','v:0']
    if start is not None:
        args.extend(['-read_intervals',f'{max(0,start-1):.6f}%{end+.5:.6f}'])
    args.extend(['-show_frames','-show_entries','frame=best_effort_timestamp_time','-of','json',str(file)])
    done = subprocess.run(args, capture_output=True, text=True, timeout=120, **media.launch_options())
    if done.returncode:
        raise ValueError('Could not decode frame timestamps.')
    times = [float(f['best_effort_timestamp_time']) for f in json.loads(done.stdout)['frames']
             if 'best_effort_timestamp_time' in f]
    return times if start is None else [t for t in times if start-1e-6 <= t < end-1e-6]


def command(args, *, capture=False):
    done = subprocess.run(['ffmpeg','-hide_banner','-v','error','-nostdin','-y',*map(str,args)],
                          capture_output=True, timeout=180, **media.launch_options())
    if done.returncode:
        raise ValueError(done.stderr.decode(errors='replace')[-1200:])
    return done.stdout if capture else None


def crop_filter(region, track, interval, width, height):
    if region is None:
        if track:
            raise ValueError('Tracked crop also needs a base region and fixed width and height.')
        return None
    if len(region)!=4 or not all(finite(x) for x in region):
        raise ValueError('Supply a normalized crop region [x,y,width,height].')
    x,y,w,h = region
    def valid(x,y):
        return 0<=x<=1-w+1e-6 and 0<=y<=1-h+1e-6
    if min(w,h)<=0 or not valid(x,y) or w*width<2 or h*height<2:
        raise ValueError('Crop region falls outside the frame.')
    ww, hh = int(w*width)//2*2, int(h*height)//2*2
    if not track:
        return f'crop={ww}:{hh}:{int(x*width)}:{int(y*height)}'
    positions = [(p['at'],p['x'],p['y']) for p in track]
    if (len(positions)<2 or any(not all(finite(q) for q in point) for point in positions)
            or any(not valid(a,b) or not interval[0]<=t<=interval[1] for t,a,b in positions)
            or any(right[0]<=left[0] for left,right in zip(positions,positions[1:]))):
        raise ValueError('Track positions must be strictly ordered and stay inside interval and frame.')
    # The window stays at the first or last measured point beyond the supplied track.
    def expression(axis, scale):
        values=[(point[0],point[axis]*scale) for point in positions]
        expr=f'{values[-1][1]:.6f}'
        for (a,left),(b,right) in reversed(list(zip(values,values[1:]))):
            expr=f'if(lt(t,{b:.6f}),{left:.6f}+({right-left:.6f})*max(0,min(1,(t-{a:.6f})/{b-a:.6f})),{expr})'
        return expr
    return f"crop={ww}:{hh}:'{expression(1,width)}':'{expression(2,height)}'"


def make_video(out, path, checksum, interval, video, has_audio, tools, region=None, track=None):
    start, end = interval
    crop = crop_filter(region, track, interval, int(video['width']), int(video['height']))
    key = digest([checksum, interval, region, track, has_audio, tools, media.sha(__file__)])
    dest = out/f'{key}.mp4'
    thumb = out/f'{key}.jpg'
    report = out/f'{key}.json'
    if report.is_file() and dest.is_file() and thumb.is_file():
        prior = load(report)
        if prior['sha256']==media.sha(dest) and prior['thumbnail_sha256']==media.sha(thumb):
            return {**prior,'cache_hit':True}
    selected = frames(path,start,end)
    if len(selected)<2:
        raise ValueError('Excerpt needs at least two decodable frames.')
    origin = selected[0]
    chain = f'trim=start={start:.9f}:end={end:.9f}'
    if crop:
        chain += ','+crop
    chain += f',setpts=PTS-{origin:.9f}/TB'
    opts = ['-copyts','-noautorotate','-i',path,'-map','0:v:0','-vf',chain,
            '-fps_mode','vfr','-enc_time_base','1:90000','-video_track_timescale',90000,
            '-c:v','libx264','-preset','veryfast','-crf',19,'-pix_fmt','yuv420p']
    if has_audio:
        opts += ['-map','0:a:0','-af',f'atrim=start={origin:.9f}:end={end:.9f},asetpts=PTS-{origin:.9f}/TB',
                 '-c:a','aac','-b:a','128k']
    else:
        opts += ['-an']
    temp=out/f'{key}.{uuid.uuid4().hex}.tmp.mp4'
    try:
        command([*opts,'-movflags','+faststart',temp])
        decoded=frames(temp)
        if len(decoded)!=len(selected):
            raise ValueError(f'Frame count mismatch on excerpt ({len(decoded)} vs {len(selected)}).')
        delta = max(abs((a-origin)-b) for a,b in zip(selected,decoded))
        if delta > PTS_TOLERANCE:
            raise ValueError(f'Excerpt timestamp mismatch {delta:.6f}s > {PTS_TOLERANCE:.3f}s.')
        has_output_audio = any(q['codec_type']=='audio' for q in media.probe(temp))
        if has_output_audio != has_audio:
            raise ValueError('Unexpected audio presence in extracted video.')
        # Verify boundary frames against the exact original before encoding.
        def boundary_flags(args):
            raw=command([*args, '-an','-vf',"select='eq(n,0)+eq(n,"+str(len(selected)-1)+")',scale=32:32,format=gray",
                         '-fps_mode','passthrough','-c:v','rawvideo','-threads','1','-f','rawvideo','-'],capture=True)
            return [max(raw[i:i+1024])<20 for i in range(0,len(raw),1024)]
        # The uncropped path can detect accidental black boundaries without inferring scene content.
        checked=False
        if not crop:
            original=command(['-copyts','-noautorotate','-i',path,'-an','-vf',
                f"trim=start={start:.9f}:end={end:.9f},select='eq(n,0)+eq(n,{len(selected)-1})',scale=32:32,format=gray",
                '-fps_mode','passthrough','-c:v','rawvideo','-threads','1','-f','rawvideo','-'],capture=True)
            orig_flags=[max(original[i:i+1024])<20 for i in range(0,len(original),1024)]
            target_flags=boundary_flags(['-i',temp])
            if len(orig_flags)!=2 or len(target_flags)!=2 or any(b and not a for a,b in zip(orig_flags,target_flags)):
                raise ValueError('Unexpected black boundary in excerpt.')
            checked=True
        command(['-ss',f'{decoded[len(decoded)//2]:.6f}','-i',temp,'-frames:v',1,'-vf','scale=320:-2',thumb])
        details=dict(file=dest.name,sha256=media.sha(temp),thumbnail=thumb.name,thumbnail_sha256=media.sha(thumb),
            source_first_pts=origin,source_last_pts=selected[-1],source_frames=selected,output_frames=decoded,
            max_pts_error_seconds=round(delta,6),pts_tolerance_seconds=PTS_TOLERANCE,audio_present=has_audio,
            boundary_check='PASS' if checked else 'CROP_REVIEW_REQUIRED',cache_hit=False)
        temp.replace(dest)
        media.write_json(report,details)
        return details
    finally:
        temp.unlink(missing_ok=True)


def extraction(args):
    evidence=load(args.evidence)
    plan=load(args.events)
    if evidence.get('format')!=FORMAT or evidence.get('split')!='development':
        raise ValueError('Use a THC development evidence package.')
    if not isinstance(plan,list) or not plan:
        raise ValueError('Supply a nonempty list of observed events.')
    root = root_for(args.workspace) if args.workspace else args.output
    root = root.resolve()
    file_dir = root/'media'
    file_dir.mkdir(parents=True,exist_ok=True)
    original=catalog(root)
    library={**original,'excerpts':dict(original['excerpts']),'components':dict(original['components'])}
    tools={x:tool_version(x) for x in ('ffmpeg','ffprobe')}
    sources={r['source_sha256']:r for r in evidence['sources']}
    ids=[]
    for row in plan:
        checksum=row['source_sha256']
        s=sources[checksum]
        source=Path(s['source_path']).resolve(strict=True)
        if media.sha(source)!=checksum:
            raise ValueError('Reference bytes changed. Analyze the replacement before extracting.')
        times=source_span(*row['range'],s['duration'])
        children=row.get('components')
        if not children or not isinstance(children,list):
            raise ValueError('Declare the candidate components observed in the excerpt.')
        handles=row.get('handles',[0,0])
        if len(handles)!=2 or any(not finite(v) or v<0 for v in handles):
            raise ValueError('Handles must be nonnegative before/after seconds.')
        start,end=max(0,times[0]-handles[0]),min(s['duration'],times[1]+handles[1])
        # Every child lies within the parent; allow overlapping features in a single shot.
        if any(c['kind']=='transition' and (
            c['range'][0]-start<.1 or end-c['range'][1]<.1) for c in children):
            raise ValueError('Transition excerpts need pictures before and after the transition.')
        v=media.stream(source,'video')
        has_audio=any(q['codec_type']=='audio' for q in media.probe(source))
        parent=make_video(file_dir,source,checksum,[start,end],v,has_audio,tools)
        parent_id=digest([checksum,start,end])
        excerpt_time=[t-parent['source_first_pts'] for t in times]
        library['excerpts'][parent_id]=dict(id=parent_id,source_sha256=checksum,source_group=s.get('source_group'),
            source_locator=str(source),requested_source_in_out=[start,end],event_source_in_out=times,
            event_excerpt_in_out=excerpt_time,source_timebase=s['time_base'],scene_role=row['scene_role'],
            style_cluster=row['style_cluster'],spoken_context=row.get('spoken_context'),
            extraction_status='EXPORTED',usage='LOCAL_REFERENCE_ONLY',
            media=parent,components=[])
        if parent['source_first_pts']>times[0]+.05 or parent['source_last_pts']<times[1]-.05:
            raise ValueError('Parent excerpt did not retain the declared event interval.')
        for c in children:
            kind=c['kind']
            if kind not in KINDS:
                raise ValueError('Unknown extracted component category.')
            span=source_span(*c['range'],s['duration'])
            if span[0]<start or span[1]>end:
                raise ValueError('Child component falls outside the parent excerpt.')
            region, track=c.get('region'),c.get('track')
            klass=('TRACKED_REGION' if track else 'REGION_CROP' if region else
                   'COMPOSITE_REFERENCE' if c.get('overlapping_layers') else 'DIRECT_SEGMENT')
            if kind=='audio_cue':
                if not has_audio:
                    raise ValueError('This source has no mixed audio to extract.')
                media_key=digest([checksum,span,'mixed-audio',tools,media.sha(__file__)])
                audio=file_dir/f'{media_key}.m4a'
                if not audio.is_file():
                    command(['-copyts','-i',source,'-map','0:a:0','-vn','-af',
                             f'atrim=start={span[0]:.9f}:end={span[1]:.9f},asetpts=PTS-STARTPTS',
                             '-c:a','aac','-b:a','128k',audio])
                result=dict(file=audio.name,sha256=media.sha(audio),thumbnail=parent['thumbnail'],
                            audio_present=True,duration=media.duration(media.stream(audio,'audio')))
                if abs(result['duration']-(span[1]-span[0]))>.12:
                    raise ValueError('Audio cue excerpt duration differs from its declared interval.')
            else:
                result=make_video(file_dir,source,checksum,span,v,has_audio,tools,region,track)
            candidate_id=digest([parent_id,kind,result['file'],c['purpose']])
            library['components'][candidate_id]=dict(id=candidate_id,kind=kind,source_excerpt_id=parent_id,
                source_sha256=checksum,source_range=span,excerpt_range=[t-parent['source_first_pts'] for t in span],
                style_cluster=row['style_cluster'],scene_role=row['scene_role'],family=c.get('family'),
                workflow=c.get('workflow'),spoken_context=c.get('spoken_context') or row.get('spoken_context'),
                purpose=c['purpose'],observed_motion=c.get('observed_motion'),observed_layout=c.get('observed_layout'),
                extraction_class=klass,media=result,region=region,track=track,
                original_background_present=c.get('original_background_present'),
                overlapping_layers=c.get('overlapping_layers'),baked_text_or_logo=c.get('baked_text_or_logo'),
                occlusion=c.get('occlusion'),confidence=c.get('confidence','candidate'),
                source_audio='ORIGINAL_MIXED' if result['audio_present'] else None,
                review_status='NEEDS_REVIEW',reconstruction_status='NOT_RECONSTRUCTED',
                usable_for_analysis=True,usable_for_direct_edit=False,transparent=False)
            library['excerpts'][parent_id]['components'].append(candidate_id)
            ids.append(candidate_id)
        if media.sha(source)!=checksum:
            raise ValueError('Source changed during extraction.')
        for entry in library['excerpts'].values():
            if entry['source_locator']==str(source) and entry['source_sha256']!=checksum:
                entry['extraction_status']='STALE_SOURCE'
                for key in entry['components']:
                    library['components'][key]['review_status']='STALE_SOURCE'
    library['tools']=tools
    media.write_json(root/'library.json',library)
    (root/'gallery.html').write_text(gallery(root, online=False),encoding='utf8')
    return dict(status='EXTRACTED_NEEDS_REVIEW',library=str(root/'library.json'),
                gallery=str(root/'gallery.html'),excerpts=len(library['excerpts']),
                components=len(library['components']),selected=ids,
                media_files=len({c['media']['file'] for c in library['components'].values()}))


def served_media(root, filename):
    if not MEDIA_NAME.fullmatch(filename):
        raise FileNotFoundError(filename)
    rows=catalog(root)
    allowed={r['media'][kind] for group in ('excerpts','components') for r in rows[group].values()
             for kind in ('file','thumbnail') if kind in r['media']}
    if filename not in allowed:
        raise FileNotFoundError(filename)
    source=(root/'media'/filename).resolve(strict=True)
    if source.parent!=root.resolve()/'media' or not source.is_file():
        raise FileNotFoundError(filename)
    return source


def gallery(root, online=True):
    store=catalog(root)
    escape=lambda value: html.escape(str(value if value is not None else ''),quote=True)
    prefix='/reference-library/media/' if online else 'media/'
    def url(name):
        return prefix+name if MEDIA_NAME.fullmatch(name) else ''
    cards=[]
    for r in store['components'].values():
        parent=store['excerpts'][r['source_excerpt_id']]
        clip=r['media']
        if clip['file'].endswith('.m4a'):
            player=f'<audio controls preload="none" src="{url(clip["file"])}"></audio>'
        else:
            player=f'<video controls playsinline preload="none" poster="{url(clip["thumbnail"])}" src="{url(clip["file"])}"></video>'
        info=f'{r["kind"]} · {r["extraction_class"]} · {r["style_cluster"]}'
        s,e=r['source_range']
        cards.append(f'<article data-kind="{escape(r["kind"])}"><h2>{escape(r["purpose"])}</h2>'
          f'<small>{escape(info)} · {s:.2f}–{e:.2f}s</small>{player}'
          f'<p>{escape(r["spoken_context"])}</p><small>{escape(r["review_status"])} · Tư liệu tham chiếu</small>'
          f'<p><a href="{url(parent["media"]["file"])}">Xem đoạn có ngữ cảnh</a></p></article>')
    kinds=''.join(f'<option value="{escape(k)}">{escape(k)}</option>' for k in sorted(KINDS))
    backlink='<a href="/library.html">Library</a>' if online else ''
    script='<script src="/reference-library/filter.js"></script>' if online else '<script>'+GALLERY_SCRIPT+'</script>'
    return '''<!doctype html><html lang="vi"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Thư viện tham chiếu · THC</title><style>
:root{color-scheme:dark;font:16px system-ui;background:#14171c;color:#edf1f4}body{margin:auto;max-width:1180px;padding:22px}
header{display:flex;align-items:center;justify-content:space-between;gap:14px}a{color:#ffd2ab}h1{font-size:1.75rem}
.controls{display:flex;gap:12px;margin:0 0 20px;flex-wrap:wrap}input,select{font:inherit;padding:12px;background:#22272e;border:1px solid #606b77;border-radius:8px}
input{flex:1;min-width:190px}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,235px),1fr));gap:16px}
article{border:1px solid #3e4854;border-radius:12px;padding:14px;background:#1e242a;min-width:0}article h2{font-size:1.08rem;margin:0 0 8px}
video{width:100%;height:300px;object-fit:contain;background:#101318;margin-top:10px}audio{width:100%;margin-top:10px}
small{color:#bdc7d1}a:focus-visible,input:focus-visible,select:focus-visible{outline:2px solid #ffa159;outline-offset:4px}
</style><body><header><h1>Thư viện tham chiếu</h1>'''+backlink+'''</header>
<div class="controls"><input id="q" type="search" aria-label="Tìm clip" placeholder="Tìm theo mục đích, style hoặc lời nói">
<select id="kind" aria-label="Loại clip"><option value="">Mọi loại</option>'''+kinds+'''</select></div>
<div class="grid">'''+(''.join(cards) or '<p>Chưa có đoạn tham chiếu.</p>')+'''</div>
'''+script+'</body></html>'


def run(argv):
    p=argparse.ArgumentParser(prog='thc style extract',description=__doc__)
    p.add_argument('--evidence',type=Path,required=True)
    p.add_argument('--events',type=Path,required=True)
    group=p.add_mutually_exclusive_group(required=True)
    group.add_argument('--output',type=Path)
    group.add_argument('--workspace',type=Path)
    args=p.parse_args(argv)
    try:
        result=extraction(args)
    except (ValueError,OSError,KeyError,TypeError,IndexError,subprocess.SubprocessError) as ex:
        p.exit(3,f'THC extract: {ex}\n')
    print(json.dumps(result,ensure_ascii=False,indent=2))
    return 0

