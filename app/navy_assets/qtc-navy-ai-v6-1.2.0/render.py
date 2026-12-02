import argparse, json, os, sys, tempfile, wave
from pathlib import Path

pack=Path(__file__).resolve().parent
sys.path.insert(0,str(pack.parents[1]))
import finance_v6_render as renderer
from finance_v6 import preflight,LOCK,THEME,node_events
from engine import media
from navy_render import run,mix,qc
from navy_plan import digest
from sound import build_stem,verify_encode,decode

def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))

def validate(job,profile):
    if (job['style'],job['reference'],profile['base_lock'])!=(profile['id'],profile['reference_sha256'],LOCK):
        raise ValueError('Unexpected profile or reference master')
    scenes=job['scenes']
    for s,role,k in [(scenes[0],'intro','introFrames'),(scenes[-1],'cta','ctaFrames')]:
        if (s['component'],s['durationFrames'])!=(role,profile['motion'][k]) or s.get('timeMap'):
            raise ValueError('Reference timing: '+role)
    frame=0; demos=0; counts={}
    for index,s in enumerate(scenes):
        kind=s['component']; p=s['props']; n=s['durationFrames']; a,b=s['output_frames']
        if a!=frame or b-a!=n or n<=0 or s['source_frames']!=[a,b]: raise ValueError('Discontinuous scene '+s['id'])
        frame=b; counts[kind]=counts.get(kind,0)+n
        if kind=='explain':
            if p.get('demo') not in profile['coverage']['demoTypes']: raise ValueError('Unsupported demo')
            marks=p['reveal']
            if len(marks)!=3 or not (0<=marks[0]<marks[1]<marks[2]<=n-30): raise ValueError('Three timed graphic beats and one second to read required')
            if not s['presenter']: raise ValueError('Demo needs live presenter inset')
            if p['demo']!='spread' and len(p['items'])!=3: raise ValueError('Three items required')
            demos+=n
        elif kind=='broll':
            asset=job['assets'][s['assetIds']['broll']]
            if not all(asset.get(k) for k in ('source','license','keyword','action')): raise ValueError('Missing B-roll evidence')
        elif index not in (0,len(scenes)-1) or kind not in ('intro','cta'):
            raise ValueError('Only demo, B-roll and the two bookends allowed')
        if 'minh họa theo lời người nói' in str(p).casefold(): raise ValueError('Generic illustration label')
    policy=profile['coverage']
    expected=(2*frame*policy['numerator']+policy['denominator'])//(2*policy['denominator'])
    if demos!=expected: raise ValueError(f'Demo coverage {demos} frames; expected {expected}')
    return dict(frames=frame,demo_frames=demos,counts=counts,percent=round(100*demos/frame,3))

def cues_for(scenes,profile):
    events=[]
    for s,base in zip(scenes,node_events(scenes)):
        p=s['props']; role=p.get('demo',s['component'])
        if role=='broll' and s.get('soundAction'):
            role=s['soundAction']
        recipe=profile['sound'][role]
        if s['component']=='explain': marks=p['reveal']
        elif s['component']=='broll': marks=[s.get('soundFrame',4)]
        else: marks=[c['localFrame'] for c in base]
        if len(recipe)!=len(marks): raise ValueError('Sound recipe mismatch for '+role)
        for i,((sound,level),mark) in enumerate(zip(recipe,marks)):
            if not 0<=mark<s['durationFrames']: raise ValueError('Cue outside scene')
            frame=s['output_frames'][0]+mark
            events.append(dict(id=f"{s['id']}.{i+1}",cue=sound,output_frame=frame,peak_dbfs=level))
    return events

def render(plan):
    out=plan.resolve().parent; job=read(plan); profile=read(pack/'style.json')
    coverage=validate(job,profile); preflight()
    raw=Path(job['recording']); srt=Path(job['transcript'])
    for path,expected in [(raw,job['source']),(srt,job['transcript_sha256'])]+[(a['path'],a['sha256']) for a in job['assets'].values()]:
        if media.sha(path)!=expected: raise ValueError('Source asset changed: '+str(path))
    frames=coverage['frames']; scenes=job['scenes']; events=cues_for(scenes,profile)
    if frames!=round(30*float(media.stream(raw,'video')['duration'])): raise ValueError('Incomplete recording')
    bridge=pack/'reference-plates.cjs'
    deps=[bridge,pack/'sound.py',Path(__file__),pack/'sfx/library.json',pack.parent/'qtc-navy-ai-v6-1.1.0/reference-plates.cjs',renderer.BRIDGE]
    style_hash=digest([profile,*map(media.sha,deps)])
    timeline=dict(frames=frames,source_end_frame=frames,max_tail_pad_samples=4800,scenes=scenes,events=events,style_lock=style_hash,plan_hash=digest(job),blockers=[])
    with tempfile.TemporaryDirectory(dir=out) as temp:
        tmp=Path(temp); cache=tmp/'cache'; cache.mkdir(); shots=[]; lines=[]
        native=renderer.BRIDGE
        try:
            renderer.BRIDGE=bridge
            for scene in scenes:
                shot=renderer.segment(cache,raw,scene,job['assets'],shots[-1]/'tail.png' if shots else None,dict(style=style_hash,source=job['source']))
                shots.append(shot)
                a,b=scene['output_frames']; micro=round(b*1e6/30)-round(a*1e6/30)
                lines.append(f"file '{(shot/'shot.mp4').as_posix()}'\nduration {micro/1e6:.6f}\n")
                print(scene['id'],flush=True)
        finally:
            renderer.BRIDGE=native
        (tmp/'list.txt').write_text(''.join(lines),encoding='utf8')
        run('-f','concat','-safe',0,'-i',tmp/'list.txt','-c','copy',tmp/'picture.mp4')
        stems=mix(raw,timeline,THEME,tmp,package_cues=build_stem)
        run('-i',tmp/'edit.mp4','-i',srt,'-map','0:v','-map','0:a','-map','1:0','-c','copy','-c:s','mov_text','-metadata:s:s:0','language=vie','-movflags','+faststart',tmp/'captioned.mp4')
        os.replace(tmp/'captioned.mp4',tmp/'edit.mp4')
        result=qc(tmp,timeline,THEME); final=tmp/'edit.mp4'
        encoded=verify_encode(final,decode(tmp/'voice.wav'),decode(tmp/'cues.wav'),stems['cue_landings'])
        motion=renderer.presenter_motion_report(raw,final,scenes)
        result.update(style=profile['id'],coverage=coverage,sfx=encoded,presenter_motion=motion)
        result['checks'].update(encoded_sfx=all(e['encoded_correlation']>=.45 and e['effect_dbfs']>=-39 for e in encoded),presenter_motion=all(e['status']=='PASS' for e in motion.values()))
        if not all(result['checks'].values()):
            result.update(status='REVISE',technical_subset='FAIL')
            media.write_json(out/'qc.json',result)
            raise ValueError(result['checks'])
        media.write_json(out/'qc.json',result)
        os.replace(final,out/'edit.mp4')
        print(result['sha256'],flush=True)
if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('episode',type=Path)
    render(parser.parse_args().episode)
