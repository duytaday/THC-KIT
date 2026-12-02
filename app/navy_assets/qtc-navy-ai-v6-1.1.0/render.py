"""Render a continuous talking-head episode with the versioned AI-reference style."""
import argparse
import json
import os
import sys
import tempfile
from fractions import Fraction
from pathlib import Path

pack = Path(__file__).resolve().parent
sys.path.insert(0, str(pack.parents[1]))
import finance_v6_render as renderer
from engine import media
from finance_v6 import LOCK, THEME, node_events, preflight
from navy_plan import digest
from navy_render import mix, qc, run

def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))

def render(episode_file):
    episode_file = Path(episode_file).resolve()
    out = episode_file.parent
    job = read(episode_file)
    profile = read(pack/'style.json')
    preflight()
    assert profile['base_lock'] == LOCK and profile['id'] == job['style']
    raw, srt = Path(job['recording']), Path(job['transcript'])
    assert media.sha(raw) == job['source'] and media.sha(srt) == job['transcript_sha256']
    scenes, assets = job['scenes'], job['assets']
    if job['reference'] != profile['reference_sha256']:
        raise ValueError('Unexpected reference master')
    for scene, role, field in [(scenes[0],'intro','introFrames'),(scenes[-1],'cta','ctaFrames')]:
        if scene['component'] != role or scene['durationFrames'] != profile['motion'][field] or scene.get('timeMap'):
            raise ValueError('Use the original reference timing for '+role)
    for scene in scenes:
        label = str(scene['props'].get('label','')).strip().casefold()
        if label == 'minh họa theo lời người nói':
            raise ValueError('Replace generic illustration label')
        if scene['component']=='broll':
            asset = assets[scene['assetIds']['broll']]
            if not all(asset.get(key) for key in ('keyword','action','source','license')):
                raise ValueError('Missing B-roll evidence for '+scene['id'])
        if scene['props'].get('demo')=='spread':
            timing=scene['props']['reveal']
            if len(timing)!=3 or not 0<=timing[0]<timing[1]<timing[2]<=scene['durationFrames']-45:
                raise ValueError('Rate demo needs three ordered beats and a readable result hold')
    for asset in assets.values():
        assert media.sha(asset['path']) == asset['sha256']
    frames = scenes[-1]['output_frames'][1]
    assert all(s['source_frames'] == s['output_frames'] and s['durationFrames'] == s['output_frames'][1]-s['output_frames'][0] for s in scenes)
    assert [i for s in scenes for i in range(*s['source_frames'])] == list(range(frames))
    assert frames == round(float(media.stream(raw,'video')['duration'])*profile['fps'])
    events = []
    for s,cues in zip(scenes,node_events(scenes)):
        if s['props'].get('demo') == 'spread':
            cues = [dict(id=s['id']+':'+name,localFrame=s['props']['reveal'][i],sound=sound)
                    for i,(name,sound) in enumerate([('deposit','paper'),('loan','tick'),('spread','landing')])]
        if s['props'].get('plate'):
            n = 16 if s['props']['plate'] == 'receipt' else 20
            cues = [dict(id=s['id']+':landing',localFrame=n,sound='paper')]
        for cue in cues:
            frame=s['output_frames'][0]+cue['localFrame']
            events.append(dict(id=cue['id'],cue=cue['sound'],local_frame=cue['localFrame'],output_frame=frame,output_sample=frame*1600))
    wrapper=pack/'reference-plates.cjs'
    style_hash=digest([profile,media.sha(wrapper),media.sha(Path(__file__))])
    timeline=dict(frames=frames,source_end_frame=frames,max_tail_pad_samples=4800,scenes=scenes,
                  events=events,style_lock=style_hash,plan_hash=digest(job),blockers=[])
    native=renderer.BRIDGE
    runtime=dict(source=job['source'],native=media.sha(native),wrapper=media.sha(wrapper),style=style_hash)
    revision=job.get('revision')
    if revision:
        assert media.sha(revision['file']) == revision['parent_sha256']
        old=read(revision['plan'])
        assert old['source'] == job['source'] and old['scenes'] == scenes and old['assets'] == assets
    shots=[]
    with tempfile.TemporaryDirectory(dir=out) as folder:
        tmp=Path(folder)
        cache=tmp/'cache'
        cache.mkdir()
        for s in scenes:
            if revision and s['id'] != revision['changed_scene']:
                used={slot:assets[key] for slot,key in s['assetIds'].items()}
                assert s['transition']['kind']=='cut'
                target=Path(revision['cache'])/digest([s,used,old['runtime'],None])
                assert media.sha(target/'shot.mp4') == read(target/'receipt.json')['shot.mp4']
            else:
                renderer.BRIDGE=wrapper
                target=renderer.segment(cache,raw,s,assets,shots[-1]/'tail.png' if shots else None,runtime)
            shots.append(target)
            print(s['id'],flush=True)
        lines=[]
        for shot,s in zip(shots,scenes):
            a,b=s['output_frames']
            micros=round(Fraction(b*1000000,30))-round(Fraction(a*1000000,30))
            lines.append(f"file '{(shot/'shot.mp4').as_posix()}'\nduration {micros/1000000:.6f}\n")
        (tmp/'list.txt').write_text(''.join(lines),encoding='utf8')
        run('-f','concat','-safe',0,'-i',tmp/'list.txt','-c','copy',tmp/'picture.mp4')
        if revision:
            run('-i',tmp/'picture.mp4','-i',revision['file'],'-map','0:v:0','-map','1:a:0','-map','1:s:0','-c','copy','-movflags','+faststart',tmp/'edit.mp4')
        else:
            mix(raw,timeline,THEME,tmp,package_cues=renderer.cue_stem)
            run('-i',tmp/'edit.mp4','-i',srt,'-map','0:v:0','-map','0:a:0','-map','1:0','-c','copy','-c:s','mov_text','-metadata:s:s:0','language=vie','-movflags','+faststart',tmp/'captioned.mp4')
            os.replace(tmp/'captioned.mp4',tmp/'edit.mp4')
        result=qc(tmp,timeline,THEME)
        motion=renderer.presenter_motion_report(raw,tmp/'edit.mp4',scenes)
        result['presenter_motion']=motion
        result['checks']['presenter_motion']=all(r['status']=='PASS' for r in motion.values())
        result.update(style=profile['id'],scene_count=len(scenes),cue_count=len(events))
        if not all(result['checks'].values()):
            result['status']='REVISE'
        media.write_json(out/'qc.json',result)
        if result['status']=='REVISE':
            raise ValueError(result['checks'])
        os.replace(tmp/'edit.mp4',out/'edit.mp4')
        print(result['sha256'],flush=True)
if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('episode_json')
    render(parser.parse_args().episode_json)
