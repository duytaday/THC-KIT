"""Verify the short chart transition against the approved timeline source."""
import json
import subprocess

import numpy as np

from .episode_motion_review import video_info
from .reference_review import read, sha
from .v11_review import samples

# Retain the start, the full insurance chart, and the closing dialogue.
KEPT = ((0,790),(896,971),(993,1733))
FEEDBACK_CUT = ((0,774),(896,971),(996,1733))


def evaluate(movie, plan):
    from .vid11_claim_revision import evaluate as base_evaluate, pcm

    job = read(plan)
    pacing = job['claim_revision']['pacing']
    source = pacing['source']
    kept = tuple(map(tuple,pacing['kept']))
    if sha(source)!=pacing['sha256'] or kept not in (KEPT,FEEDBACK_CUT):
        raise ValueError('Changed vid11 pacing source or edit decisions')
    base = base_evaluate(source,pacing['plan'])
    if base['status']!='PASS':
        raise ValueError('The source of the pacing edit failed AutoCheck')
    checks = {}
    cursor = 0
    for i,(start,end) in enumerate(kept):
        n = end-start
        expected = samples(source,start,n,[],90,160)
        got = samples(movie,cursor,n,[],90,160)
        checks[f'pacing.picture_{i}'] = float(np.abs(expected-got).mean(axis=(1,2,3)).max())<4
        # Both AAC streams may differ slightly at a splice. Compare the interior.
        seconds = n/30-.05
        dry = pcm(source,start/30+.025,seconds)
        actual = pcm(movie,cursor/30+.025,seconds)
        common = min(dry.size,actual.size)
        checks[f'pacing.original_mix_{i}'] = abs(dry.size-actual.size)<=4 and common>0 and (
            float(np.sqrt(np.mean((dry[:common]-actual[:common])**2)))<.02
        )
        cursor += n
    checks['pacing.runtime'] = int(video_info(movie)['nb_frames'])==cursor
    if kept == FEEDBACK_CUT:
        cue = pacing['insurance_cue']
        if sha(cue['path'])!=cue['sha256']:
            raise ValueError('Changed V11 transition cue')
        switch = kept[0][1]/30
        n = int(.044*48000)*2
        dry = pcm(source,kept[1][0]/30,.044)[:n]
        actual = pcm(movie,switch,.044)[:n]
        expected = pcm(cue['path'],0,.044)[:n]*cue['gain']
        if dry.size==actual.size==expected.size==n:
            residual = actual-dry
            similarity = float(residual @ expected)/max(float(expected @ expected),1e-8)
            checks['pacing.insurance_sfx_on_cut'] = .75<similarity<1.25
        else:
            checks['pacing.insurance_sfx_on_cut'] = False
        raw = subprocess.check_output(['ffprobe','-v','error','-select_streams','s:0','-show_packets',
                                        '-show_entries','packet=pts_time,duration_time','-of','json',str(movie)])
        packets = [(float(x['pts_time']),float(x['duration_time'])) for x in json.loads(raw)['packets']]
        end = switch+(kept[1][1]-kept[1][0])/30
        edges = [switch,end]
        checks['pacing.subtitle_frames'] = all(any(abs(at-edge)<.0011 and duration>=.1
            for at,duration in packets) for edge in edges) and all(duration>.01 for _,duration in packets)
    failed = [k for k,v in checks.items() if not v]
    return dict(base,sha256=sha(movie),episode_sha256=sha(plan),
                checkpoints={**base['checkpoints'],**checks},
                status='REWORK' if failed else 'PASS',issues=failed)
