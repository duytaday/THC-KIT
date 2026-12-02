"""Pinned V11 series workflow. Collect one artifact-bound decision per requirement."""
from pathlib import Path
import json
import subprocess
import numpy as np
from PIL import Image
from . import identity_intro, cta_component, v11_series_body
from .presenter_check import check_panel
from .reference_review import read,sha,write
from .v11_review import samples,delta

PROFILE='qtc-v11-flow@1.0.0'
ROOT=Path(__file__).resolve().parents[2]
LOCK=ROOT/'app/navy_assets/qtc-v11-flow-1.0.0/lock.json'

def inputs(plan):
    j=read(plan)
    if j['style']!=PROFILE:raise ValueError('Wrong series flow')
    lock=read(LOCK)
    for f,h in lock['files'].items():
        if sha(ROOT/f)!=h:raise ValueError('Flow changed; version and test the candidate: '+f)
    for k in ('body_plan','intro_plan','cta_plan','source_manifest'):
        if sha(j[k])!=j[k+'_sha256']:raise ValueError('Changed '+k)
    return j,read(j['body_plan']),read(j['source_manifest'])

def evaluate(movie,plan):
    manifest,body,src=inputs(plan)
    cta=cta_component.evaluate(movie,manifest['cta_plan'])
    intro=identity_intro.evaluate(movie,manifest['intro_plan'])
    rows=[]
    def add(key,status,evidence,at='full'):
        rows.append(dict(requirement=key,status=status,at=at,evidence=evidence))
    def test(key,ok,evidence,at='full'):
        add(key,'PASS' if ok else 'REWORK',evidence,at)
    for group,proof in [('intro',intro),('close',cta)]:
        for k,v in proof['measurements'].items():
            test(group+'.'+k,k not in proof['issues'],v)
    test('recording.source',sha(src['raw'])==src['raw_sha256'] and sha(src['recording'])==src['recording_sha256'],dict(raw=src['raw_sha256'],conformed=src['recording_sha256'],offset_frames=src['offset_frames']))
    subtitles=v11_series_body.cues(src['srt'])
    test('caption.source',sha(src['srt'])==src['srt_sha256'] and bool(subtitles),src['srt_sha256'])
    scenes=body['scenes'];total=src['total']
    valid=all(143<=s['start']<s['end']<=body['cta_frames']['start'] for s in scenes)
    valid=valid and all(a['end']<=b['start'] for a,b in zip(scenes,scenes[1:]))
    demo=sum(s['end']-s['start'] for s in scenes if s['kind']=='demo')
    test('demo.coverage',valid and abs(demo-total/2)<=.5,dict(demo_frames=demo,total_frames=total))
    def graphic(n,box):
        x,y,w,h=box
        observed=samples(movie,n,1,[f'crop={w}:{h}:{x}:{y}'],144,44)[0]
        want=v11_series_body.frame(body,n,subtitles).crop((x,y,x+w,y+h)).convert('RGB').resize((144,44),Image.Resampling.BOX)
        return round(float(np.abs(observed-np.asarray(want)).mean()),3)
    points=[145]+[int((s['start']+s['end'])/2) for s in scenes]
    errors=[graphic(n,(20,18,664,180)) for n in points]
    test('hook.fixed',max(errors)<7,errors)
    caption_errors=[graphic((a+b)//2,(40,932,570,150)) for a,b,_ in subtitles if 143<=(a+b)//2<body['cta_frames']['start']]
    test('caption.encoded_safe_lane',bool(caption_errors) and max(caption_errors)<7,caption_errors)
    for i,s in enumerate(scenes):
        if s['kind']=='demo':
            errors=[graphic(min(s['end']-1,row[2]+19),(44,220,558,409)) for row in s.get('chart',s.get('rows',[]))]
            test('demo.reveal.'+str(i),bool(errors) and max(errors)<7,errors,[s['start'],s['end']])
            face=check_panel(movie,s['start'],s['end'],[193,639,260,260])
            test('demo.presenter.'+str(i),not face['failed_frames'],face,[s['start'],s['end']])
        else:
            asset=s['asset']; n=min(35,s['end']-s['start']-3)
            expect=samples(asset['path'],round(asset['in_seconds']*30)+n,1,['scale=606:680:force_original_aspect_ratio=increase','crop=606:680'],96,96)
            actual=samples(movie,s['start']+n,1,['crop=606:680:45:217:exact=1'],96,96)
            error=delta(actual,expect)
            test('broll.source.'+str(i),sha(asset['path'])==asset['sha256'] and error<10,dict(error=error,keyword=s['keyword'],source=asset['source']),[s['start'],s['end']])
    dry,fx,events=v11_series_body.cue_track(body,src)
    audio=identity_intro.pcm(movie,total/30)
    for at,pos,length in events:
        obs=audio[pos:pos+length]-dry[pos:pos+length];ref=fx[pos:pos+length]
        score=float(np.sum(obs*ref)/max(.000001,np.linalg.norm(obs)*np.linalg.norm(ref)))
        test('demo.sfx.'+str(at),score>.50,round(score,4),at)
    response=subprocess.run(['ffmpeg','-nostdin','-hide_banner','-i',str(movie),'-vn','-af','loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json','-f','null','-'],capture_output=True,check=True)
    log=response.stderr.decode('utf8',errors='replace'); level=json.loads(log[log.rfind('{'):log.rfind('}')+1])
    loud,peak=float(level['input_i']),float(level['input_tp'])
    test('mix.integrated_lufs',-18<=loud<=-14,loud)
    test('mix.true_peak_dbtp',peak<=-1,peak)
    from .reference_review import pixels
    for i,s in enumerate(scenes):
        if s['kind']!='demo':continue
        seq=pixels(movie,s['start']/30,(s['end']-s['start'])/30,[193,639,260,260],fps=6,w=64,h=64)
        motion=np.abs(np.diff(seq.astype(np.int16),axis=0)).mean(axis=(1,2,3))
        hold=run=0
        for diff in motion:
            run=run+1 if diff<.28 else 0
            hold=max(hold,run)
        test('avatar.longest_hold.'+str(i),hold<12,round(hold/6,2),[s['start'],s['end']])
    for key in ('question','comment','follow'):
        test('cta.anchor.'+key,body['cta_frames'][key]==read(manifest['cta_plan'])['frames'][key],
             {'mode':body['cta_mode'],'frame':body['cta_frames'][key]},body['cta_frames'][key])
    # Editorial checks stay open until somebody reviews these exact bytes.
    for key,expected in read(LOCK)['editorial'].items():add(key,'PENDING',expected)
    return dict(schema=1,profile=PROFILE,sha256=sha(movie),flow_sha256=sha(LOCK),episode_sha256=sha(plan),checkpoints=rows,
                status='REWORK' if any(r['status']=='REWORK' for r in rows) else 'PASS',
                issues=[r['requirement'] for r in rows if r['status']=='REWORK'],scope='INTERNAL_REVIEW_ONLY',
                open_items=[r['requirement'] for r in rows if r['status']=='PENDING'])

def compare(movie,plan,out):
    manifest,_,_=inputs(plan)
    return cta_component.compare(movie,manifest['cta_plan'],out)


def stamp_flow(movie):
    import tempfile
    movie=Path(movie)
    with tempfile.TemporaryDirectory(dir=movie.parent) as tmp:
        stamped=Path(tmp)/'flow.mp4'
        subprocess.run(['ffmpeg','-nostdin','-v','error','-i',str(movie),'-map','0','-c','copy','-metadata','comment=THC reference-review '+PROFILE,'-movflags','+faststart',str(stamped)],check=True)
        stamped.replace(movie)

def render(plan):
    manifest,body,src=inputs(plan)
    b=Path(manifest['body_plan']);intro=Path(manifest['intro_plan']);cta=Path(manifest['cta_plan'])
    if not b.with_name('edit.mp4').exists():v11_series_body.render(b)
    mixed=Path(read(intro)['body'])
    if not mixed.exists():v11_series_body.mix_body(b.with_name('edit.mp4'),body,src,mixed)
    if not intro.with_name('edit.mp4').exists():identity_intro.render(intro)
    ip=identity_intro.evaluate(intro.with_name('edit.mp4'),intro)
    if ip['status']!='PASS':raise ValueError('Intro needs rework: '+str(ip['issues']))
    write(intro.with_name('reference-review.json'),ip)
    cta_component.render(cta)
    stamp_flow(cta.with_name("edit.mp4"))
