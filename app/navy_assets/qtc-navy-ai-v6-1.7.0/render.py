import argparse, importlib.util, os, subprocess, sys, tempfile
from pathlib import Path
pack=Path(__file__).resolve().parent
oldpack=pack.parent/'qtc-navy-ai-v6-1.2.0'
sys.path.insert(0,str(oldpack))
spec=importlib.util.spec_from_file_location('qtc_v12_renderer',oldpack/'render.py')
base=importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)
from engine import media
import finance_v6_render as renderer
from finance_v6 import THEME, preflight
from navy_plan import digest
from navy_render import mix,qc,run
from checked_sound import build_stem,verify_encode,decode
from safe_layout import captions,frame_checks
validate,cues_for,read=base.validate,base.cues_for,base.read

def render_candidate(plan,out,repair):
    job=read(plan); profile=read(pack/'style.json')
    coverage=validate(job,profile); preflight()
    raw=Path(job['recording']); srt=Path(job['transcript'])
    for path,expected in [(raw,job['source']),(srt,job['transcript_sha256'])]+[(a['path'],a['sha256']) for a in job['assets'].values()]:
        if media.sha(path)!=expected: raise ValueError('Source asset changed: '+str(path))
    frames=coverage['frames']; scenes=job['scenes']; events=cues_for(scenes,profile)
    if frames!=round(30*float(media.stream(raw,'video')['duration'])): raise ValueError('Incomplete recording')
    # The player, batch CLI and this native renderer all consume the same Auto-Map.
    templates=pack.parents[2]/'src/templates'
    transcript=Path(job.get('wordTranscript') or srt)
    args=['node',str(templates/'handpick-plan.mjs'),str(transcript),str(frames),str(out/'auto-map.json')]
    if job.get('wordTranscript'): args.append(job['source'])
    subprocess.run(args,check=True)
    clips=read(out/'auto-map.json')['clips']
    for scene in scenes:
        if scene['component']!='explain': continue
        a,b=scene['output_frames']
        scene['financeClips']=[]
        for clip in clips:
            if clip['id'] not in ('bars','number') and not clip['id'].startswith('fin-'): continue
            demo=scene['props']['demo']
            # Keep the full flow diagram and the closing causal diagram.
            if demo in ('flow','drivers') and clip['id']!='fin-candles': continue
            if demo=='spread' and clip['id'] not in ('bars','number','fin-candles'): continue
            if demo=='services' and clip['id'] not in ('fin-credit-card','fin-arrows-exchange','fin-chart-line','fin-candles'): continue
            if demo=='costs' and clip['id'] not in ('fin-users','fin-receipt','fin-shield','fin-candles'): continue
            start=max(a,clip['start']); end=min(b,clip['start']+clip['duration'])
            if end-start>=6:
                scene['financeClips'].append(dict(clip,start=start-a,duration=end-start))
    for scene in scenes:
        if scene['component']=='intro':
            events=[e for e in events if e['id']!=scene['id']+'.3']
        if scene['props'].get('demo')=='services':
            fx=next((c for c in scene['financeClips'] if c['id']=='fin-arrows-exchange'),None)
            if fx:
                pivot=min(40,round((scene['props']['reveal'][2]-fx['start'])*.46))
                events.append(dict(id=scene['id']+'.sell',cue='paper-pencil-tap',output_frame=scene['output_frames'][0]+fx['start']+pivot,peak_dbfs=-11))
    for event in events:
        event['adjust_db']=repair.get('sfx.'+event['id'],0)
    for scene in scenes:
        demo=scene['props'].get('demo')
        scene['props']['photoMotion']=repair.get('fx' if demo=='services' else 'spread',1)
    bridge=pack/'reference-plates.cjs'
    deps=[pack/'dealing-desk.cjs',pack/'checked_sound.py',templates/'package-lock.json',bridge,pack/'finance.cjs',templates/'talking-head/finance/paths.json',oldpack/'sound.py',oldpack/'render.py',pack/'safe_layout.py',Path(__file__),oldpack/'sfx/library.json',renderer.BRIDGE]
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
        spans=captions(srt,tmp,profile['layout'])
        subprocess.run(['ffmpeg','-v','error','-nostdin','-i','edit.mp4','-vf','ass=speech.ass:fontsdir=fonts','-map','0:v','-map','0:a','-c:v','libx264','-preset','fast','-crf','17','-pix_fmt','yuv420p','-c:a','copy','-metadata','comment=THC reference-review qtc-navy-ai-v6@1.7.0','-movflags','+faststart','captioned.mp4'],cwd=tmp,check=True)
        os.replace(tmp/'captioned.mp4',tmp/'edit.mp4')
        result=qc(tmp,timeline,THEME); final=tmp/'edit.mp4'
        encoded=verify_encode(final,decode(tmp/'voice.wav'),decode(tmp/'cues.wav'),stems['cue_landings'])
        boxes=dict(intro=profile['layout']['introFace'],explain=profile['layout']['demoFace'],cta=profile['layout']['ctaFace'])
        motion=renderer.presenter_motion_report(raw,final,scenes,boxes)
        safety=frame_checks(final,profile['layout'],spans,raw,scenes[0])
        result['safe_layout']=safety
        result['checks']['safe_layout']=safety['passed']
        result.update(style=profile['id'],coverage=coverage,sfx=encoded,presenter_motion=motion)
        result['checks'].update(encoded_sfx=all(e['encoded_correlation']>=.45 and e['effect_dbfs']>=-39 for e in encoded),presenter_motion=all(e['status']=='PASS' for e in motion.values()))
        if not all(result['checks'].values()):
            result.update(status='REVISE',technical_subset='FAIL')
            media.write_json(out/'qc.json',result)
            raise ValueError(result['checks'])
        media.write_json(out/'qc.json',result)
        os.replace(final,out/'candidate.mp4')
        print(result['sha256'],flush=True)
def render(plan):
    from automarketing.reference_workflow import qualify
    return qualify(plan,render_candidate)
if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('episode',type=Path)
    render(parser.parse_args().episode)
