"""Artifact checks for the vid11 editorial correction."""
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image

from .episode_motion_review import video_info
from .reference_review import read, sha
from .v11_review import samples

SOURCE_SHA = '72bec535246876a9ced9868c6695bad87bff3dfbda9c140b5c22a546e2c5e60a'
WINDOWS = ((0, 211), (722, 1080))


def pcm(path, start, duration):
    pcm_bytes = subprocess.check_output(['ffmpeg', '-v', 'error', '-ss', str(start), '-i', str(path),
        '-map', '0:a:0', '-t', str(duration), '-ar', '48000', '-ac', '2', '-f', 'f32le', '-'])
    return np.frombuffer(pcm_bytes, dtype='<f4')


def verify_chart_cutaways(movie, revision):
    """Require a rendered chart over every frame with omitted on-screen speech."""
    charts = revision['chart_cutaways']
    mix = revision['original_voice_mix']
    opening = mix['opening']
    # Frames before the first spoken cue are left in the original intro.
    omitted = {t for a,b in mix['omissions'] for t in range(max(5,round(a*30)),round(b*30))}
    omitted -= set(range(opening['output_frame'],opening['output_frame']+opening['frames']))
    covered = set()
    results = {}
    for item in charts:
        path = Path(item['path'])
        a,b,top,height = (item[k] for k in ('start','end','top','height'))
        valid_area = (top,height)==(208,704) or ((top,height)==(208,1072) and b<=143)
        if not valid_area or sha(path)!=item['sha256'] or not 0<=a<b:
            raise ValueError('Invalid V11 chart cutaway')
        covered.update(range(a,b))
        with Image.open(path) as image:
            expected = np.asarray(image.convert('RGB').resize((90,height//8),Image.Resampling.BOX),dtype=np.float32)
        actual = samples(movie,a,b-a,[f'crop=720:{height}:0:{top}'],90,height//8)
        results['picture.cutaway.'+path.stem] = float(np.abs(actual-expected).mean(axis=(1,2,3)).max())<8
    results['picture.covers_all_omitted_dialogue'] = covered==omitted
    return results


def evaluate(movie, plan):
    job = read(plan)
    revision = job['claim_revision']
    if revision.get('insurance_motion'):
        from .vid11_insurance_motion import evaluate as evaluate_motion
        return evaluate_motion(movie,plan)
    if revision.get('pacing'):
        from .vid11_pacing import evaluate as evaluate_pacing
        return evaluate_pacing(movie,plan)
    source = Path(revision['source'])
    from .finance_motion import PROFILE
    if job['episode'] != 'vid11' or sha(source) != SOURCE_SHA:
        raise ValueError('Wrong baseline for the vid11 correction')
    checks = {}
    info = video_info(movie)
    checks['picture.format'] = info == video_info(source)
    restore_style = revision.get('restore_v11_picture')
    if restore_style:
        frames = int(info['nb_frames'])
        original = samples(source, 0, frames, [], 90, 160)
        changes = np.abs(samples(movie, 0, frames, [], 90, 160)-original)
        opening_picture = revision.get('opening_picture')
        if opening_picture:
            opening = revision['original_voice_mix']['opening']
            a,n = opening['output_frame'],opening['frames']
            if not 0<=a<a+n<=143 or sha(opening_picture['path'])!=opening_picture['sha256']:
                raise ValueError('Changed or invalid opening picture')
            expected = samples(opening_picture['path'],0,n,[],90,160)
            encoded = samples(movie,a,n,[],90,160)
            checks['picture.v11_intro_graphics'] = float(np.abs(encoded[:,22:]-expected[:,22:]).mean(axis=(1,2,3)).max())<5
            changes[a:a+n] = 0
    for item in revision['cards']:
        path = Path(item['path'])
        if sha(path) != item['sha256']:
            raise ValueError('Changed correction card')
        a, b, top, height = (item[k] for k in ('start', 'end', 'top', 'height'))
        with Image.open(path) as picture:
            expected = np.asarray(picture.convert('RGB').resize((90, height//8), Image.Resampling.BOX), dtype=np.float32)
        actual = samples(movie, a, b-a, [f'crop=720:{height}:0:{top}'], 90, height//8)
        checks['picture.'+path.stem] = float(np.abs(actual-expected).mean(axis=(1,2,3)).max()) < 8
        if restore_style:
            if (top,height) not in ((0,176),(920,160)):
                raise ValueError('Style restoration may only edit the hook and caption bands')
            changes[a:b, max(0,top//8-1):(top+height)//8+1] = 0
    if restore_style:
        if 'chart_cutaways' in revision:
            checks.update(verify_chart_cutaways(movie,revision))
            for item in revision['chart_cutaways']:
                changes[item['start']:item['end'],25:(item['top']+item['height'])//8+1] = 0
        checks['picture.original_v11_outside_copy'] = float(changes.mean(axis=(1,2,3)).max()) < 2.5
    narration = revision.get('narration')
    original_mix = revision.get('original_voice_mix')
    if original_mix:
        take = Path(original_mix['path'])
        if sha(take) != original_mix['sha256']:
            raise ValueError('Changed original voice mix')
        opening = original_mix.get('opening')
        if opening:
            from .opening_voice import verify, verify_picture
            flow = read(job['flow_plan'])
            recording = read(flow['source_manifest'])
            if sha(recording['recording']) != recording['recording_sha256']:
                raise ValueError('Changed presenter recording')
            speech = verify(movie,recording['recording'],opening['at'],opening['source_in'])
            checks['opening.recorded_voice'] = speech['passed']
            if revision.get('opening_picture'):
                visual = verify_picture(movie,recording['recording'],read(flow['intro_plan']),opening)
                checks['opening.picture_synced_to_recording'] = visual['passed']
            if any(a<=opening['source_in'] and b>=opening['source_out'] for a,b in original_mix['omissions']):
                start = opening['source_in']
                seconds = opening['source_out']-start
                repeated = pcm(movie,start,seconds)
                reference = pcm(recording['recording'],start,seconds)
                size = min(repeated.size,reference.size)
                signal = reference[:size]
                energy = float(signal @ signal)
                projection = abs(float(repeated[:size] @ signal))/max(energy,1e-8)
                checks['mix.no_repeated_opening_at_source_time'] = size>0 and energy>0 and projection<.08
    if narration:
        take = Path(narration['path'])
        if sha(take) != narration['sha256']:
            raise ValueError('Changed narration stem')
    for a,b in WINDOWS:
        start = a/30+.025
        duration = (b-a)/30-.05
        actual = pcm(movie, start, duration)
        if original_mix:
            expected = pcm(take, start, duration)
            same_length = expected.size == actual.size and actual.size > 0
            checks[f'mix.original_voice_{a}'] = bool(same_length and
                float(np.sqrt(np.mean((actual-expected)**2))) < .012)
        elif narration:
            expected = pcm(take, start, duration)
            same_length = expected.size == actual.size and actual.size > 0
            audible = same_length and float(np.sqrt(np.mean(expected**2))) > .025
            residual = float(np.sqrt(np.mean((actual-expected)**2))) if same_length else float('inf')
            checks[f'mix.narration_{a}'] = bool(audible and residual < .035)
        else:
            checks[f'mix.removed_original_{a}'] = actual.size > 0 and float(np.abs(actual).max()) < .002
    subs = subprocess.check_output(['ffmpeg','-v','error','-i',str(movie),'-map','0:s:0','-f','srt','-']).decode('utf-8').casefold()
    checks['captions.corrected'] = ('350 triệu' in subs and 'giả định' in subs
        and all(phrase not in subs for phrase in ('rủi ro bằng không','lãi cao nhất')))
    return dict(schema=1, profile=PROFILE, sha256=sha(movie), episode_sha256=sha(plan),
                status='PASS' if all(checks.values()) else 'REWORK', checkpoints=checks,
                issues=[k for k,v in checks.items() if not v], scope='INTERNAL_REVIEW_ONLY',
                open_items=['FULL_HUMAN_PLAYBACK'])
