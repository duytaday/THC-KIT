"""Render and check motion at the V11 insurance cut."""

import numpy as np
from PIL import Image, ImageDraw

from .finance_motion import stream_digest
from .reference_review import read, sha
from .v11_review import samples

START = 774
FRAMES = 18
TOP = 208
HEIGHT = 704
NUMBER_TOP = 667
NUMBER_SIZE = 45
NUMBER_PEAK_FRAME = 3
NUMBER_SETTLE_FRAME = 11


def chart_frame(chart, frame, pulse_number=False):
    image = chart.copy()
    draw = ImageDraw.Draw(image)
    bars = ((555,524,.80,9,'#91d0fd'),(733,183,.12,16,'#81e2c3'))
    for y,length,initial,duration,color in bars:
        y -= TOP
        progress = min(1,frame/duration)
        fraction = initial+(1-initial)*(1-(1-progress)**3)
        draw.rounded_rectangle((86,y,610,y+17),radius=8,fill='#203951')
        draw.rounded_rectangle((86,y,86+round(length*fraction),y+17),radius=8,fill=color)
    if pulse_number and frame < NUMBER_SETTLE_FRAME:
        from .identity_intro import label
        if frame<=NUMBER_PEAK_FRAME:
            scale = 1.04+.07*frame/NUMBER_PEAK_FRAME
        else:
            progress = (frame-NUMBER_PEAK_FRAME)/(NUMBER_SETTLE_FRAME-NUMBER_PEAK_FRAME)
            scale = 1+.11*(1-progress)**2
        size = round(NUMBER_SIZE*scale)
        if size>NUMBER_SIZE:
            y = NUMBER_TOP-TOP
            draw.rectangle((158,y-10,538,y+57),fill='#0c2338')
            label(image,'350 triệu đồng',348,y-(size-NUMBER_SIZE)//2,size,'bold',(129,226,195),1,550)
    return image


def verify_frames(movie, chart, pulse_number=False):
    with Image.open(chart) as image:
        board = image.convert('RGB')
        expected = np.stack([np.asarray(chart_frame(board,i,pulse_number).resize((180,176),Image.Resampling.BOX),
                                        dtype=np.float32) for i in range(FRAMES)])
    actual = samples(movie,START,FRAMES,[f'crop=720:{HEIGHT}:0:{TOP}'],180,176)
    top = (733-TOP)//4-1
    lane = slice(top,top+7)
    error = np.abs(expected[:,lane]-actual[:,lane]).mean(axis=(1,2,3))
    changed = float(np.abs(actual[0,lane]-actual[-1,lane]).mean())
    result = dict(matched_frames=float(error.max())<8,motion_visible=changed>4,
                  max_error=round(float(error.max()),3),motion=round(changed,3))
    if pulse_number:
        lane = slice((NUMBER_TOP-TOP-6)//4,(NUMBER_TOP-TOP+49)//4)
        number = actual[:,lane,46:129]
        wanted = expected[:,lane,46:129]
        error = float(np.abs(number-wanted).mean(axis=(1,2,3)).max())
        change = float(np.abs(number[NUMBER_PEAK_FRAME]-number[NUMBER_SETTLE_FRAME]).mean())
        result.update(number_pulse=error<8 and change>3,number_error=round(error,3),number_motion=round(change,3))
    return result


def evaluate(movie, plan):
    from .vid11_pacing import evaluate as pacing_evaluate
    from .episode_motion_review import video_info

    job = read(plan)
    motion = job['claim_revision']['insurance_motion']
    source = motion['source']
    if sha(source)!=motion['sha256'] or sha(motion['chart'])!=motion['chart_sha256']:
        raise ValueError('Changed source or insurance chart')
    base = pacing_evaluate(source,motion['plan'])
    if base['status']!='PASS' or not base['checkpoints'].get('pacing.insurance_sfx_on_cut'):
        raise ValueError('Missing qualified V11 SFX at the chart cut')
    pulse_number = motion.get('pulse_number',False)
    visual = verify_frames(movie,motion['chart'],pulse_number)
    count = int(video_info(source)['nb_frames'])
    before = samples(source,0,count,[],90,160)
    after = samples(movie,0,count,[],90,160)
    diff = np.abs(before-after)
    diff[START:START+FRAMES,TOP//8-1:(TOP+HEIGHT)//8+1] = 0
    checks = {
        'insurance_motion.starts_on_verified_sfx_frame':visual['matched_frames'] and visual['motion_visible'],
        'insurance_motion.preserved_picture':float(diff.mean(axis=(1,2,3)).max())<3,
        'insurance_motion.preserved_original_voice_and_sfx':stream_digest(movie,'0:a:0')==stream_digest(source,'0:a:0'),
        'insurance_motion.preserved_subtitles':stream_digest(movie,'0:s:0')==stream_digest(source,'0:s:0'),
        'insurance_motion.frame_count':video_info(movie)==video_info(source),
    }
    if pulse_number:
        checks['insurance_motion.number_pulse_on_tick'] = visual['number_pulse']
    failed = [key for key,passed in checks.items() if not passed]
    return dict(base,sha256=sha(movie),episode_sha256=sha(plan),
                checkpoints={**base['checkpoints'],**checks},issues=failed,status='REWORK' if failed else 'PASS')
