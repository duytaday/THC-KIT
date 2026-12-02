from pathlib import Path
import json
from .reference_review import read,sha
PROFILE='qtc-bank-v11@1.0.0'
REFERENCE='1d955bb3b79aa534581c913dfaa60c764c618c4fc0fdafc7d6134cb5489f57ed'
ROOT=Path(__file__).resolve().parents[2]
POLICY=ROOT/'src/templates/vid3-reference-study/v11-policy.json'
def sources(job):
    policy=read(POLICY)
    if job['style']!=PROFILE or job['episode']!='vid3':raise ValueError('Wrong V11 episode or style')
    paths={k:Path(v) for k,v in job['assets'].items()}
    for key,digest in policy['assets'].items():
        if sha(paths[key])!=digest:raise ValueError('Source changed: '+key)
    return paths


import json
import subprocess
import numpy as np
from .reference_review import encoded_cues

def samples(path, start, count, filters, w=96, h=64):
    """Read a source-aligned interval as consecutive decoded frames, ignoring metadata claims."""
    stack = [*filters, f'scale={w}:{h}:flags=area']
    buf=subprocess.check_output(['ffmpeg','-nostdin','-v','error','-ss',f'{start/30:.8f}','-i',str(path),
        '-an','-vf',','.join(stack),'-frames:v',str(count),'-pix_fmt','rgb24','-f','rawvideo','pipe:1'],timeout=90)
    if len(buf)!=count*w*h*3:raise ValueError('Incomplete frame interval')
    return np.frombuffer(buf,np.uint8).reshape(count,h,w,3).astype(np.float32)

def sound(path,start,frames):
    raw=subprocess.check_output(['ffmpeg','-nostdin','-v','error','-ss',f'{start/30:.8f}','-i',str(path),'-t',f'{frames/30:.8f}',
        '-vn','-ac','1','-ar','16000','-f','f32le','pipe:1'])
    return np.frombuffer(raw,np.float32)
def delta(a,b):
    return round(float(np.abs(a-b).mean(axis=(1,2,3)).max()),3)

def evaluate(movie,plan):
    job=read(plan)
    a=sources(job)
    stats={}
    issues=[]
    def check(name,value,passed):
        stats[name]=value
        if not passed:issues.append(name)
    def match(key,frame,count,roi,source,offset,other,limit):
        one=samples(movie,frame,count,roi)
        two=samples(a[source],offset,count,other)
        value=delta(one,two)
        check(key,value,value<=limit)
    streams=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(movie)]))['streams']
    video=next(s for s in streams if s['codec_type']=='video')
    audio=next(s for s in streams if s['codec_type']=='audio')
    check('format',[video['width'],video['height'],video['r_frame_rate'],video['nb_frames']],
          (video['width'],video['height'],video['r_frame_rate'],video['nb_frames'])==(720,1280,'30/1','1889') and abs(float(audio['duration'])-1889/30)<.04)
    subprocess.run(['ffmpeg','-v','error','-xerror','-nostdin','-i',str(movie),'-f','null','-'],check=True)
    # Same recording and time origin as V11. Compare complete entrances, including the
    # empty frames before each reveal; a still of the finished lower third cannot pass.
    match('intro.frame_zero',0,143,[],'reference',0,[],6)
    for key,rect in {
        'name':'crop=348:112:186:836', 'brand':'crop=296:40:210:951',
        'role':'crop=311:30:207:1006', 'topic':'crop=431:36:132:1102',
        'face':'crop=390:460:84:284', 'finance_graphics':'crop=140:610:557:259'
    }.items():
        match('intro.'+key,0,143,[rect],'reference',0,[rect],7)

    expected=sound(a['reference'],0,143)
    actual=sound(movie,0,143)
    def correlation(x,y):
        if len(x)!=len(y) or not len(x):return 0.
        return float(np.dot(x,y)/max(1e-10,np.linalg.norm(x)*np.linalg.norm(y)))
    score=correlation(expected,actual)
    check('intro.soundtrack',round(score,4),score>.985)
    # Short, time-aligned high-frequency windows catch shifted/omitted attacks even
    # when the continuous dialogue dominates whole-track correlation.
    transient_scores=[]
    for start in range(0,len(expected)-1600,1600):
        left=np.diff(expected[start:start+1600])
        right=np.diff(actual[start:start+1600])
        if np.linalg.norm(left)<.01:continue
        similarity=correlation(left,right)
        gain=np.linalg.norm(right)/np.linalg.norm(left)
        transient_scores.append(min(similarity,float(gain),1/max(float(gain),1e-10)))
    worst=round(min(transient_scores,default=0),4)
    check('intro.sound_transients',worst,worst>.85)

    feedback_path=POLICY.with_name('v11-feedback.json')
    feedback=read(feedback_path)
    scene_path=a.get('scene_plan',ROOT/'output/vid3-v6-reel/episode.json')
    if sha(scene_path)!=feedback['scene_plan_sha256']:raise ValueError('Scene map differs from pinned vid3 timeline')
    scenes=read(scene_path)['scenes']
    demo=sum(end-start for s in scenes if s['component']=='explain' for start,end in [s['output_frames']])
    check('demo.coverage',[demo,1889],demo==945)
    # Across the full body compare the header and caption lane against the authored
    # master. Creative and language review of these baseline pixels remains open.
    for key,rect in [('hook','crop=720:180:0:0'),('captions','crop=720:416:0:864')]:
        diffs=[]
        for scene in scenes[1:-1]:
            start,end=scene['output_frames']
            diffs.append(delta(samples(movie,start,end-start,[rect],72,24),
                               samples(a['base'],start,end-start,[rect],72,24)))
        check('body.'+key,round(max(diffs),3),max(diffs)<=6)
    from .reference_review import pixels
    frames=pixels(movie,0,1889/30,[40,224,600,600],fps=6,w=96,h=64)
    changes=np.abs(np.diff(frames.astype(np.int16),axis=0)).mean(axis=(1,2,3))
    run=longest=0
    for value in changes:
        run=run+1 if value<.28 else 0
        longest=max(longest,run)
    check('body.frozen_image',round(longest/6,3),longest<12)
    from .presenter_check import check_panel
    for name,start,end,rect in [
        ('flow',143,321,[180,584,244,278]),('spread',392,647,[148,532,306,330]),
        ('cost',775,941,[182,622,244,218]),('result',1395,1561,[180,584,244,278])
    ]:
        observed=check_panel(movie,start,end,rect)
        check('presenter.clearance.'+name,observed,not observed['failed_frames'])
    # Authored size is compared to the subject actually present in V11. Both use this same recording.
    window=range(412,646,40)
    def skin_width(frame):
        px=frame.astype(float)
        red,green,blue=np.moveaxis(px,-1,0)
        mask=(red>77)&(red>green+11)&(green>blue+4)&(red-blue>20)
        _,xs=np.where(mask)
        return float(np.quantile(xs,.95)-np.quantile(xs,.05)) if len(xs)>50 else 0.
    sizes=[]
    for f in window:
        match('presenter.source.'+str(f),f,3,['crop=306:330:148:532'],'presenter',f,['crop=720:776:0:176'],7)
        one=samples(movie,f,1,['crop=720:330:0:532'],180,72)[0]
        exemplar=samples(a['reference'],f,1,['crop=720:525:0:725'],180,131)[0]
        sizes.append(round(skin_width(one)/max(1.,skin_width(exemplar)),2))
    check('presenter.relative_width',sizes,min(sizes)>=.70)
    for f in (31,106,181):
        match('spread.chart.'+str(f),392+f,4,['crop=572:348:46:184'],'spread',f,['scale=572:348','crop=572:348:0:0'],5)
    for key,local,y in [('staff',87,109),('ops',107,212),('risk',130,313)]:
        for offset in (-3,8):
            match(f'cost.{key}.{offset}',775+local+offset,3,[f'crop=510:95:46:{184+y}'],'expenses',local+offset,['format=yuva420p',f'crop=510:95:46:{y}'],6)
    for name,f,source_at,total in [('buy',1207,115,40),('sell',1247,216,51)]:
        match('fx.filmed_office.'+name,f,total,['crop=720:191:0:184'],'office',source_at,['scale=720:405','crop=720:191:0:60'],5)
    cues={'buy':{'sound':'air-whoosh-short.wav'},'sell':{'sound':'paper-pencil-tap.wav'}}
    events={'buy':1207,'sell':1247}
    scores=encoded_cues(movie,cues,events)
    for key,frame in events.items():
        score=scores.get(key,0)
        match('fx.visual_event.'+key,frame,37,['crop=500:94:52:516'],'base',frame,['crop=500:94:52:516'],5)
        check('fx.encoded_sfx.'+key,score,score>=.12)
    # V11's original close, including the lead-in, every motion phase, and its audio.
    match('v11.close.all_frames',1561,328,[],'reference',1561,[],6)
    ref=sound(a['reference'],1565,310); test=sound(movie,1565,310)
    corr=float(np.corrcoef(ref,test)[0,1]) if len(test)==len(ref) else 0
    check('v11.close.audio',round(corr,4),corr>.97)
    feedback_results={}
    for name,rule in feedback['rules'].items():
        keys=rule['checks']
        def related(prefix):
            return [k for k in stats if k.startswith(prefix)] if prefix.endswith('.') else [prefix] if prefix in stats else []
        failed=[key for key in keys if not related(key) or any(k in issues for k in related(key))]
        if failed and not any(k in issues for key in failed for k in related(key)):issues.append('feedback.'+name)
        feedback_results[name]={'time':rule['at'],'automation':'REWORK' if failed else 'PASS',
                                'failed':failed,'action':rule.get('instruction',rule.get('review')),
                                'editorial':'PENDING' if 'review' in rule else 'REFERENCE_MATCH'}
    return dict(schema=2,feedback=feedback_results,feedback_sha256=sha(feedback_path),profile=PROFILE,sha256=sha(movie),reference_sha256=sha(a['reference']),
        rules_sha256=sha(POLICY),face_check_sha256=sha(Path(__file__).with_name("presenter_check.py")),evaluator_sha256=sha(__file__),episode_sha256=sha(plan),status='REWORK' if issues else 'PASS',
        scope='INTERNAL_REVIEW_ONLY',open_items=['FOOTAGE_OF_CASH_HANDOVER','FULL_HUMAN_PLAYBACK'],measurements=stats,issues=issues)

