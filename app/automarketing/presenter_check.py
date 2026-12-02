"""Measure face margins in the decoded presenter panel (normalized panel coordinates)."""
from functools import lru_cache
from pathlib import Path
import subprocess
import numpy as np
from PIL import Image

MODEL = Path(__file__).resolve().parents[1] / "navy_assets/face-qc/yunet.onnx"

@lru_cache(maxsize=1)
def detector():
    from .reference_review import sha
    if sha(MODEL)!='8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4':
        raise ValueError('Unexpected YuNet landmark model')
    import onnxruntime as ort
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    return ort.InferenceSession(str(MODEL), options, providers=["CPUExecutionProvider"])

def margins(frame):
    h, w = frame.shape[:2]
    scale = 500 / max(w, h)
    width, height = round(w * scale), round(h * scale)
    x, y = (640 - width) // 2, (640 - height) // 2
    canvas = np.zeros((640, 640, 3), dtype=np.float32)
    canvas[y:y+height, x:x+width] = np.asarray(Image.fromarray(frame).resize((width, height),Image.Resampling.BILINEAR))[:,:,::-1]
    session = detector()
    outputs = dict(zip([o.name for o in session.get_outputs()],
                       session.run(None, {session.get_inputs()[0].name:canvas.transpose(2,0,1)[None]})))
    best = None
    for step in (8, 16, 32):
        scores = np.sqrt(np.clip(outputs[f'cls_{step}'][0,:,0],0,1)*np.clip(outputs[f'obj_{step}'][0,:,0],0,1))
        i = int(scores.argmax())
        score = float(scores[i])
        if score < .72 or (best and score <= best[0]): continue
        cy, cx = divmod(i,640//step)
        dx,dy,lw,lh = outputs[f'bbox_{step}'][0,i]
        mid = (cy+dy)*step
        half = np.exp(lh)*step/2
        marks = outputs[f'kps_{step}'][0,i].reshape(5,2)
        mouth = (cy+max(marks[3:,1]))*step
        best = (score,(mid-half-y)/height,1-(mid+half-y)/height,1-(mouth-y)/height)
    return best

def check_panel(movie,start,end,rect,step=10):
    """Sample every ten frames and the last frame. Missing detections fail closed."""
    x,y,w,h=rect
    filt=f"trim=start_frame={start}:end_frame={end},select='not(mod(n,{step}))+eq(n,{end-start-1})',crop={w}:{h}:{x}:{y},scale=240:-2"
    target_h=round(240*h/w/2)*2
    filt=filt.rsplit(',',1)[0]+f',scale=240:{target_h}'
    raw=subprocess.check_output(['ffmpeg','-nostdin','-v','error','-i',str(movie),'-vf',filt,'-fps_mode','passthrough','-an','-pix_fmt','rgb24','-f','rawvideo','pipe:1'])
    frames=np.frombuffer(raw,np.uint8).reshape(-1,target_h,240,3)
    expected=list(range(start,end,step))
    if expected[-1]!=end-1:expected.append(end-1)
    if len(frames)!=len(expected):raise ValueError('Presenter sample count mismatch')
    misses=[]; values=[]
    for t,frame in zip(expected,frames):
        row=margins(frame)
        if row is not None:values.append(row)
        if row is None or row[1]<.07 or row[2]<.055 or row[3]<.16:misses.append(t)
    mins=np.min(values,axis=0).round(3).tolist() if values else []
    return {'samples':len(frames),'min_score_top_chin_mouth':mins,'failed_frames':misses}

