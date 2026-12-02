"""Check for recorded dialogue in the first second of a V11 episode."""
import subprocess

import numpy as np


def verify(movie, recording, output_start, source_start):
    def decode(path, start):
        raw = subprocess.check_output(['ffmpeg','-nostdin','-v','error','-ss',str(start),'-i',str(path),
            '-map','0:a:0','-t','1','-ac','1','-ar','16000','-f','f32le','-'],timeout=30)
        return np.frombuffer(raw,dtype='<f4')
    observed, reference = decode(movie,output_start), decode(recording,source_start)
    same_size = observed.size == reference.size == 16000
    score = float(np.corrcoef(observed,reference)[0,1]) if same_size and observed.std() and reference.std() else 0.
    rms = float(np.sqrt(np.mean(observed**2))) if observed.size else 0.
    return dict(passed=0<=output_start<=.35 and rms>=.025 and score>=.82,
                output_start=output_start,source_start=source_start,rms=round(rms,4),correlation=round(score,4))


def verify_picture(movie, recording, intro, opening):
    """Compare the speaking face with the recording at the same offset as the voice."""
    from .identity_intro import framing
    from .v11_review import samples

    out_frame = opening['output_frame']
    source_frame = opening['source_frame']
    count = opening['frames']
    if (opening['at'] != out_frame/30 or opening['source_in'] != source_frame/30
            or round((opening['source_out']-opening['source_in'])*30) != count):
        raise ValueError('Video and recorded voice must use the same source mapping')
    face = 'crop=410:280:118:372:exact=1'
    reference = samples(recording,source_frame,count,[*framing(intro),face],96,64)
    actual = samples(movie,out_frame,count,[face],96,64)
    error = np.abs(reference-actual).mean(axis=(1,2,3))
    return dict(passed=float(error.max())<3, max_pixel_error=round(float(error.max()),3),
                source_frame=source_frame,output_frame=out_frame,frames=count)
