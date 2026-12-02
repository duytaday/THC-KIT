"""Admission for episode-specific chart boards over a qualified V11 cut."""
import json
import re
import subprocess
from pathlib import Path

import numpy as np

from . import finance_motion as motion, v11_flow
from .reference_review import read, sha
from .v11_review import samples


def video_info(path):
    raw = subprocess.check_output(['ffprobe', '-v', 'error', '-select_streams', 'v:0',
        '-show_entries', 'stream=width,height,nb_frames,avg_frame_rate', '-of', 'json', str(path)])
    return json.loads(raw)['streams'][0]


def evaluate(movie, plan):
    job = read(plan)
    if job.get('claim_revision'):
        from . import vid11_claim_revision
        return vid11_claim_revision.evaluate(movie, plan)
    parent = Path(job['parent'])
    flow_plan = Path(job['flow_plan'])
    flow, body, source = v11_flow.inputs(flow_plan)
    proof = read(flow_plan.with_name('reference-review.json'))
    if (flow_plan.parent != parent.parent or flow['episode'] != job['episode']
            or job['style'] != motion.PROFILE or sha(parent) != job['parent_sha256']
            or proof['status'] != 'PASS' or proof['profile'] != v11_flow.PROFILE
            or proof['sha256'] != sha(parent) or proof['episode_sha256'] != sha(flow_plan)
            or proof['flow_sha256'] != sha(v11_flow.LOCK)):
        raise ValueError('Episode does not match qualified V11 parent')
    demos = [s for s in body['scenes'] if s['kind'] == 'demo']
    graphics = Path(job['graphics'])
    charts = [edit for edit in job['edits'] if edit['kind']=='chart']
    cutaways = [edit for edit in job['edits'] if edit['kind']=='broll']
    if len(charts)+len(cutaways)!=len(job['edits']) or (cutaways and job.get('design')!='trading-study-1'):
        raise ValueError('Unexpected overlay type')
    windows=sorted((edit['start'],edit['end']) for edit in job['edits'])
    if any(b>c for (_,b),(c,_) in zip(windows, windows[1:])):
        raise ValueError('Overlapping overlay windows')
    if sha(graphics) != job['renderer_sha256'] or len(charts) != len(demos):
        raise ValueError('Chart source or demo list changed')
    rows = []

    def check(key, ok, evidence):
        rows.append(dict(requirement=key, status='PASS' if ok else 'REWORK', evidence=evidence))

    check('parent.v11', True, {'sha256': proof['sha256'], 'autoCheck': sha(flow_plan.with_name('reference-review.json'))})
    if job.get('opening_voice_policy'):
        from .opening_voice import verify
        from .v11_series_body import cues
        start = cues(source['srt'])[0][0]/30
        speech = verify(movie,source['recording'],start,start)
        check('opening.recorded_voice',speech['passed'],speech)
    for field, stream in [('mix', '0:a:0'), ('captions', '0:s:0')]:
        digest = motion.stream_digest(movie, stream)
        check(field+'.stream', digest == motion.stream_digest(parent, stream), digest)
    info = video_info(movie)
    n = int(info['nb_frames'])
    check('picture.format', info == video_info(parent) and n == source['total'], info)
    base = samples(parent, 0, n, [], 90, 160)
    final = samples(movie, 0, n, [], 90, 160)
    changed = np.abs(base-final)
    del base, final
    x,y,w,h = motion.RECTS['chart']
    ids, names, engines = set(), set(), set()
    chart_frames = []
    for demo, edit in zip(demos, charts):
        a,b = demo['start'],demo['end']
        if (edit['kind'] != 'chart' or (a,b) != (edit['start'],edit['end'])
                or edit['offset'] != 0 or sha(edit['path']) != edit['sha256']):
            raise ValueError('Invalid chart window or changed board')
        name = edit['name']
        changed[a:b, y//8-2:(y+h)//8+3, x//8-2:(x+w)//8+3] = 0
        expected = samples(edit['path'],0,b-a,[],96,64)
        actual = samples(movie,a,b-a,[f'crop={w}:{h}:{x}:{y}:exact=1'],96,64)
        errors = np.abs(expected-actual).mean(axis=(1,2,3))
        check('encoded.'+name, float(errors.max())<11 and int(video_info(edit['path'])['nb_frames'])==b-a, round(float(errors.max()),3))
        shifts = [float(np.abs(actual[i,17:55]-actual[3,17:55]).mean()) for i in range(7,b-a,7)]
        check('motion.'+name, max(shifts)>1, round(max(shifts),3))
        js = "require(process.argv[1]);const x=globalThis.financeCharts;console.log(x.chart(process.argv[2],x.scenes[process.argv[2]][0]-1))"
        svg = subprocess.check_output(['node','-e',js,str(graphics),name]).decode('utf8')
        chart_frames.append(svg)
        ids.update(re.findall(r'data-component="([^"]+)"',svg))
        if edit['engine']=='HyperFrames':
            receipt = read(Path(edit['path']).with_suffix('.receipt.json'))
            check('hyperframes.'+name, receipt['sha256']==edit['sha256'] and
                  receipt['source_html_sha256']==sha(Path(receipt['project'])/'index.html') and
                  sha(Path(receipt['project'])/'charts.js')==sha(graphics), receipt['sha256'])
        names.add(name)
        engines.add(edit['engine'])
    if cutaways:
        from .trading_cutaway_review import verify
        for edit in cutaways:
            verify(movie,edit,source,body,n,check,changed)
    if job.get('design') == 'trading-study-1':
        from .trading_cutaway_review import check_style
        check_style(job,cutaways,source,check,chart_frames)
    worst=float(changed.mean(axis=(1,2,3)).max())
    check('v11.remaining_picture_all_frames', worst<2.5, round(worst,3))
    check('distinct.components', len(ids)>=7, sorted(ids))
    check('distinct.charts', len(names)>=3, sorted(names))
    check('both.engines', engines=={'Remotion','HyperFrames'},sorted(engines))
    failed=[r['requirement'] for r in rows if r['status']=='REWORK']
    return dict(schema=1,profile=motion.PROFILE,sha256=sha(movie),episode_sha256=sha(plan),
        checkpoints=rows,status='REWORK' if failed else 'PASS',issues=failed,
        scope='INTERNAL_REVIEW_ONLY',open_items=proof['open_items'])

