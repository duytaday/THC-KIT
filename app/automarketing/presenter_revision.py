"""AutoCheck for a presenter-only revision of the vid5 V11 export."""
import numpy as np

from .finance_motion import PROFILE, stream_digest
from .episode_motion_review import video_info
from .presenter_margin_check import check_panel
from .reference_review import read, sha
from .v11_review import samples

INTRO_FRAMES = 143
INTRO_FACE = (0,204,720,620)


def evaluate(movie, plan):
    from .cta_component import CX, CY, DIAMETER
    job = read(plan)
    spec = job['presenter_revision']
    original = spec['source']
    intro = spec['intro']
    if sha(original)!=spec['source_sha256'] or sha(intro)!=spec['intro_sha256']:
        raise ValueError('Changed V11 presenter revision sources')
    checks = {}

    def record(key, passed, evidence):
        checks[key] = dict(passed=bool(passed), evidence=evidence)

    info = video_info(movie)
    total = int(info['nb_frames'])
    record('format',info==video_info(original),info)
    for field,stream in [('audio','0:a:0'),('captions','0:s:0')]:
        digest = stream_digest(movie,stream)
        record(field,digest==stream_digest(original,stream),digest)
    intro_pixels = samples(movie,0,INTRO_FRAMES,[],90,160)
    intro_reference = samples(intro,0,INTRO_FRAMES,[],90,160)
    intro_error = float(np.abs(intro_pixels-intro_reference).mean(axis=(1,2,3)).max())
    record('intro.v11_composite',intro_error<4,round(intro_error,3))
    remaining = total-INTRO_FRAMES
    error = float(np.abs(samples(movie,INTRO_FRAMES,remaining,[],90,160)-
        samples(original,INTRO_FRAMES,remaining,[],90,160)).mean(axis=(1,2,3)).max())
    record('body_and_cta',error<4,round(error,3))

    cta = read(spec['cta_plan'])
    windows = [('intro',0,INTRO_FRAMES,INTRO_FACE)]
    cursor = INTRO_FRAMES
    for edit in job['edits']:
        a,b = edit['start'],edit['end']
        if a>cursor:
            windows.append((f'body.{cursor}',cursor,a,(45,217,606,680)))
        if edit['kind']=='chart':
            windows.append((f'avatar.{a}',a,b,(193,639,260,260)))
        cursor = b
    if cursor<cta['frames']['start']:
        windows.append((f'body.{cursor}',cursor,cta['frames']['start'],(45,217,606,680)))
    windows.append(('cta',cta['frames']['question'],total,
                    (CX-DIAMETER//2,CY-DIAMETER//2,DIAMETER,DIAMETER)))
    for name,a,b,rect in windows:
        detail = check_panel(movie,a,b,rect,5,horizontal=True)
        record('presenter.'+name,not detail['failed_frames'],detail)
    issues = [key for key,item in checks.items() if not item['passed']]
    return dict(schema=1,profile=PROFILE,sha256=sha(movie),episode_sha256=sha(plan),checkpoints=checks,
                status='REWORK' if issues else 'PASS',issues=issues,scope='INTERNAL_REVIEW_ONLY',
                open_items=['FULL_HUMAN_PLAYBACK'])
