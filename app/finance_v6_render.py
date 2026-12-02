"""Render each locked Canvas component from a local source range; reuse verified segments."""
import array
import json
import math
import os
import shutil
import subprocess
import tempfile
import wave
from fractions import Fraction
from engine.edit import srt_time
from pathlib import Path

from engine import media
from finance_v6 import BRIDGE, ROOT, THEME, compile_episode
from navy_plan import digest, read
from navy_render import check_motion, ffargs, mix, qc, run
from navy_review import inspect_artifact


def cue_stem(timeline,folder):
    rate=48000
    length=timeline['frames']*1600
    bed=array.array('h',[0])*length
    decoded={}; receipts=[]
    with wave.open(str(folder/'voice.wav'),'rb') as voice:
        for event in timeline['events']:
            name=event['cue']
            if name not in decoded:
                file=ROOT/'assets'/'sfx'/(name+'.wav')
                pcm=subprocess.check_output(ffargs('-i',file,'-ac','1','-ar',rate,'-f','s16le','pipe:1'),**media.launch_options())
                decoded[name]=(array.array('h',pcm),media.sha(file))
            samples,sha=decoded[name]
            begin=event['output_sample']
            voice.setpos(begin)
            local=array.array('h',voice.readframes(min(len(samples),rate//4)))
            rms=math.sqrt(sum(i*i for i in local)/max(1,len(local)))/32768
            gain=.80/(1+6*rms)
            for i,sample in enumerate(samples[:length-begin],begin):
                bed[i]=max(-32768,min(32767,bed[i]+round(sample*gain)))
            receipts.append(dict(id=event['id'],source_sha256=sha,first_sample=begin,voice_rms=rms,gain=gain))
    with wave.open(str(folder/'cues.wav'),'wb') as wav:
        wav.setparams((1,2,rate,length,'NONE','not compressed'))
        wav.writeframes(bed.tobytes())
    return receipts


def presenter_size(source):
    stream = media.stream(source, 'video')
    width,height = stream['width'],stream['height']
    sar = stream.get('sample_aspect_ratio')
    if sar and sar not in ('N/A','0:1'):
        width *= Fraction(sar.replace(':','/'))
    rotation = next((side['rotation'] for side in stream.get('side_data_list',[]) if 'rotation' in side),
                    stream.get('tags',{}).get('rotate',0))
    if int(rotation)%180 == 90:
        width,height = height,width
    scale = min(1,1280/max(width,height))
    return max(1,round(width*scale)),max(1,round(height*scale))


def segment(cache,source,scene,assets,previous,runtime):
    used={slot:assets[key] for slot,key in scene['assetIds'].items()}
    transition=scene['transition']['kind']!='cut'
    key=digest([scene,used,runtime,media.sha(previous) if transition else None])
    target=cache/key
    def verify():
        receipt=read(target/'receipt.json')
        if any(media.sha(target/k)!=v for k,v in receipt.items()):
            raise ValueError('CORRUPT_SCENE_CACHE')
        return target
    if target.exists():
        return verify()
    with tempfile.TemporaryDirectory(dir=cache) as tmp:
        tmp=Path(tmp); stage=tmp/'done';stage.mkdir()
        raw=None; width,height=540,960
        kind=scene['component']
        if kind in ('intro','brand_intro','cta','presenter','broll') or scene['presenter']:
            raw=tmp/'footage.rgba'
            start,end=scene['source_frames']
            width,height=presenter_size(source) if kind!='broll' else (580,546)
            vf=f'fps=30:start_time=0,trim=start_frame={start}:end_frame={end},setpts=PTS-STARTPTS,scale={width}:{height},setsar=1'
            input_args=['-i',source]
            if kind=='broll':
                asset=used['broll']
                input_args=['-ss',asset.get('in_seconds',0),'-i',asset['path']]
                crop=asset.get('crop')
                vf='fps=30,'+('crop='+':'.join(str(int(v)) for v in crop)+',' if crop else '')+f'scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height}'
            run(*input_args,'-map','0:v:0','-an','-vf',vf,'-frames:v',scene['durationFrames'],'-pix_fmt','rgba','-threads','1','-f','rawvideo',raw)
        config=dict(scene=scene,images={k:v['path'] for k,v in used.items() if k!='broll'},
                    raw=str(raw) if raw else None,width=width,height=height,tail=str(stage/'tail.png'),
                    previous=str(previous) if transition else None)
        media.write_json(tmp/'frame.json',config)
        with subprocess.Popen(['node',str(BRIDGE),str(tmp/'frame.json')],stdout=subprocess.PIPE,**media.launch_options()) as node:
            try:
                subprocess.run(ffargs('-f','rawvideo','-pixel_format','rgba','-video_size','720x1280','-framerate',30,
                               '-i','pipe:0','-an','-c:v','libx264','-preset','veryfast','-crf','18','-pix_fmt','yuv420p',
                               '-video_track_timescale','90000',stage/'shot.mp4'),stdin=node.stdout,check=True,**media.launch_options())
            finally:
                node.stdout.close()
            if node.wait():
                raise ValueError('CANVAS_RENDER_FAILED '+scene['id'])
        if int(media.stream(stage/'shot.mp4','video')['nb_frames'])!=scene['durationFrames']:
            raise ValueError('INCOMPLETE_SCENE '+scene['id'])
        media.write_json(stage/'receipt.json',{n:media.sha(stage/n) for n in ('shot.mp4','tail.png')})
        try:
            stage.rename(target)
        except OSError:
            if not target.exists():raise
    return verify()


def presenter_motion_report(source, exported, scenes, portrait_boxes=None):
    """Check the actual face area for each layout; skip the scene transition."""
    sw,sh=presenter_size(source)
    reports={}
    def sample(path,start,end,box,scale=''):
        rect=':'.join(str(round(v)) for v in box)
        vf=(f'fps=30:start_time=0,trim=start_frame={start}:end_frame={end},setpts=PTS-STARTPTS,'
            f'{scale}crop={rect},scale=16:8,format=gray')
        return subprocess.check_output(ffargs('-i',path,'-an','-vf',vf,'-threads','1','-f','rawvideo','pipe:1'),
                                       **media.launch_options())
    for s in scenes:
        kind=s['component']
        if portrait_boxes and kind in portrait_boxes:
            x,y,w,h=portrait_boxes[kind]
        elif kind=='cta':
            x,y,w,h=124,424,452,452
        elif s.get('presenter'):
            x,y,w,h=242,980,216,216
        elif kind in ('brand_intro','intro','presenter'):
            x,y,w,h=0,180,720,1012
        else:
            continue
        props=s['props']
        cam=props.get('presenterCamera' if s.get('presenter') else 'camera',{})
        if portrait_boxes and kind in portrait_boxes:
            cam=props['safeCamera']
        margin=props.get('edgeMargin',0) if kind=='intro' else 0
        mx,my=round(sw*margin),round(sh*margin)
        width,height=sw+2*mx,sh+2*my
        cx,cy=cam.get('center',[.5,.5])
        zoom=cam.get('fromZoom',1)
        cw=min(width,height*w/h)/zoom
        ch=cw*h/w
        left=max(0,min(width-cw,width*cx-cw/2))-mx
        top=max(0,min(height-ch,height*cy-ch/2))-my
        # Inside the circular matte, and above lower thirds on the full shot.
        a,b,c,d=.30,.33,.39,.20
        raw=(cw*c,ch*d,left+a*cw,top+b*ch)
        roi=(w*c,h*d,x+a*w,y+b*h)
        skip=s['transition']['frames']
        start,end=s['source_frames']
        begin,finish=s['output_frames']
        orig=sample(source,start+skip,end,raw,f'scale={sw}:{sh},')
        actual=sample(exported,begin+skip,finish,roi)
        count=end-start-skip
        if len(orig)!=count*128 or len(actual)!=count*128:
            raise ValueError('INCOMPLETE_PRESENTER_TRACK '+s['id'])
        report=check_motion(orig,actual,{'scenes':[{'source_frames':[0,count]}]})
        report['freeze_end_frames']=[begin+skip+f for f in report['freeze_end_frames']]
        reports[s['id']]=report
    return reports


def render(project,packet,brief):
    source=Path(read(project/'source.json')['recording'])
    if media.sha(source)!=packet['source_sha256']:
        raise ValueError('SOURCE_CHANGED')
    plan,timeline=compile_episode(packet,brief)
    runtime=dict(source=packet['source_sha256'],style=plan['style_lock'],node=subprocess.check_output(['node','--version']).decode().strip(),
                 ffmpeg=subprocess.check_output(['ffmpeg','-version']).splitlines()[0].decode(),
                 implementation=[media.sha(p) for p in (BRIDGE,Path(__file__),Path(__file__).with_name('navy_render.py'),
                                   Path(__file__).with_name('finance_v6.py'),BRIDGE.with_name('finance_basket_demo.cjs'),BRIDGE.with_name('finance_allocation_motion.cjs'),BRIDGE.with_name('finance_editorial_demo.cjs'),BRIDGE.with_name('finance_demo_cutaway.cjs'),BRIDGE.with_name('finance_episode_framing.cjs'),BRIDGE.with_name('finance_keyword_demo.cjs'),ROOT/'package-lock.json')])
    out=project/'outputs'; cache=project/'scene-cache'
    for p in (out,cache):p.mkdir(exist_ok=True)
    key=digest([timeline,runtime]); target=out/key
    if target.exists():
        inspect_artifact(target);return target
    previous=None; shots=[]
    for scene in plan['scenes']:
        shot=segment(cache,source,scene,plan['assets'],previous,runtime)
        shots.append(shot); previous=shot/'tail.png'
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        tmp=Path(tmp)
        # ffconcat paths are generated locally. Relative, hash-only cache paths avoid escaping user paths.
        # MP4 container durations round to milliseconds. Feed concat the exact
        # frame boundaries so non-integer millisecond scene lengths remain CFR.
        lines=[]
        for shot,scene in zip(shots,plan['scenes']):
            start,end=scene['output_frames']
            micros=round(Fraction(end*1000000,30))-round(Fraction(start*1000000,30))
            lines.append(f"file '../../scene-cache/{shot.name}/shot.mp4'\nduration {micros/1000000:.6f}\n")
        (tmp/'clips.txt').write_text(''.join(lines),encoding='utf8')
        run('-f','concat','-safe',0,'-i',tmp/'clips.txt','-c','copy',tmp/'picture.mp4')
        audio=mix(source,timeline,THEME,tmp,package_cues=cue_stem)
        captions='\n\n'.join(f"{i}\n{srt_time(float(Fraction(s['start'])))} --> {srt_time(float(Fraction(s['end'])))}\n{s['text']}"
                             for i,s in enumerate((packet['spans'][k] for k in packet['order']),1))
        subs=tmp/'captions.srt'
        subs.write_text(captions+'\n',encoding='utf8')
        run('-i',tmp/'edit.mp4','-i',subs,'-map','0:v:0','-map','0:a:0','-map','1:0','-c','copy',
            '-c:s','mov_text','-metadata:s:s:0','language=vie','-movflags','+faststart',tmp/'captioned.mp4')
        os.replace(tmp/'captioned.mp4',tmp/'edit.mp4')
        result=qc(tmp,timeline,THEME)
        report=presenter_motion_report(source,tmp/'edit.mp4',plan['scenes'])
        result['presenter_motion']=report
        result['checks']['presenter_motion']=all(r['status']=='PASS' for r in report.values())
        if not result['checks']['presenter_motion']:
            result.update(technical_subset='FAIL',status='REVISE')
        result['blockers']=timeline['blockers']
        result['release']='BLOCKED' if result['blockers'] or result['technical_subset']!='PASS' else 'AWAITING_REVIEW'
        result.update(render_key=key,timeline_hash=digest(timeline),runtime=runtime,**audio)
        hooks=dict(timeline['hooks'],visual_audio=dict(checks=result['checks'],sha256=result['sha256'],
                   cue_landings=audio['cue_landings'],editorial_visuals='NEEDS_REVIEW',voice_clarity='NEEDS_REVIEW'),
                   review=dict(status='NOT_RUN',sha256=result['sha256'],required='full watch and listen at 1x'))
        stage=tmp/'done';stage.mkdir();os.replace(tmp/'edit.mp4',stage/'edit.mp4')
        os.replace(subs,stage/'captions.srt')
        for name,obj in [('qc',result),('plan',plan),('timeline',timeline),('hooks',hooks)]:
            media.write_json(stage/(name+'.json'),obj)
        if media.sha(source)!=packet['source_sha256'] or compile_episode(packet,brief)[1]!=timeline:
            raise ValueError('INPUT_CHANGED_DURING_RENDER')
        try:
            stage.rename(target)
        except OSError:
            if not target.exists():raise
            inspect_artifact(target)
    return target
