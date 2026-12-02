"""Parameterized V11 opener. All video and dialogue come from the caller's episode."""
import json
import math
import subprocess
import tempfile
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from .reference_review import read, sha
from .presenter_check import check_panel

ASSETS=Path(__file__).resolve().parents[1]/'navy_assets'
PACK=ASSETS/'v11-identity-1.0.0'
PROFILE='v11-identity@1.0.0'
W,H=720,1280
SR=48000

@lru_cache(maxsize=64)
def font(size,kind):
    family={'book':'Inter-Medium.ttf','bold':'Inter-ExtraBold.ttf','display':'PlayfairDisplay-SemiboldItalic.ttf'}[kind]
    return ImageFont.truetype(str(ASSETS/family),size)

def appear(frame,start,length=8):
    progress=min(1,max(0,(frame-start)/length))
    return 1-(1-progress)**3

def label(im,text,center,y,size,kind,color,alpha,max_width):
    if alpha<=0:return
    while size>14 and font(size,kind).getlength(text)>max_width:size-=1
    ImageDraw.Draw(im).text((center,y+round(10*(1-alpha))),text,font=font(size,kind),anchor='mt',fill=(*color,round(255*alpha)))

def badge(im,i,y,alpha):
    if alpha<=0:return
    tile=Image.new('RGBA',(106,116))
    d=ImageDraw.Draw(tile)
    c=(137,210,255);d.rounded_rectangle((1,1,104,114),14,fill=(9,32,53,244),outline=c,width=2)
    if i==0:
        for dy in [0,10,20]:d.arc((29,20+dy,77,38+dy),0,180,fill=c,width=3)
        d.ellipse((29,19,77,36),outline=c,width=3);d.line((29,28,29,49),fill=c,width=3);d.line((77,28,77,49),fill=c,width=3)
    elif i==1:
        pts=[(26,51),(45,25),(69,38),(82,19)];d.line(pts,fill=c,width=3)
        for x,z in pts:d.ellipse((x-4,z-4,x+4,z+4),fill='#a2efd7')
    elif i==2:
        for j,(top,bottom) in enumerate([(34,57),(22,47),(26,42),(15,34)]):
            x=28+j*15;d.line((x,top-7,x,bottom+6),fill=c,width=2);d.rectangle((x-4,top,x+4,bottom),fill=c)
    else:
        d.rounded_rectangle((21,26,85,62),5,outline='#abe9b9',width=3);d.ellipse((45,32,62,54),outline='#abe9b9',width=3)
    d.text((53,77),['DATA','MODEL','TRADING','CAPITAL'][i],anchor='mt',font=font(15,'bold'),fill='white')
    tile.putalpha(tile.getchannel('A').point(lambda x:round(x*alpha)))
    im.alpha_composite(tile,(565+round(12*(1-alpha)),y))

def plate(t,props,spec):
    canvas=Image.new('RGBA',(W,H))
    # Protect the recording's eye-line. Type only occupies a header and a shaded lower third.
    d=ImageDraw.Draw(canvas)
    d.rectangle((0,0,719,203),fill='#071b30')
    for y in range(685,H):
        a=min(250,round(251*(y-685)/480))
        d.line((0,y,719,y),fill=(6,23,41,a))
    for i,text in enumerate(props['headline']):
        label(canvas,text,348,47+i*58,43 if i==0 else 50,'bold',(240,246,250) if i==0 else (147,208,255),1,618)
    d.line((42,188,678,188),fill='#355673',width=2)
    for key,y,size,face,color in [
        ('name',842,103,'display',(150,209,255)),('brand',954,39,'bold',(255,255,255)),
        ('role',1015,26,'book',(255,255,255)),('specialty',1108,27,'bold',(194,216,234))]:
        label(canvas,props[key],350,y,size,face,color,appear(t,spec['entry'][key]),610)
    p=appear(t,spec['entry']['specialty'])
    if p:d.line((150,1070,150+round(416*p),1070),fill=(155,200,239,int(200*p)),width=2)
    for i,start in enumerate(spec['entry']['badges']):badge(canvas,i,265+i*153,appear(t,start))
    return canvas

def framing(job):
    offset=job['props'].get('cropOffsetY',0)
    if type(offset) is not int or not 0<=offset<=200 or offset%2:raise ValueError('cropOffsetY must be an even pixel offset in [0,200]')
    return ['scale=720:1280:force_original_aspect_ratio=increase','crop=720:1280',f'crop=720:{1280-offset}:0:{offset}','pad=720:1280:0:0']

def sources(job):
    spec=read(PACK/'component.json')
    if job['style']!=PROFILE or spec['id']!=PROFILE:raise ValueError('Incorrect intro component')
    for key in ('recording','body'):
        if sha(job[key])!=job[key+'_sha256']:raise ValueError('Changed '+key)
    for key in ['name','brand','role','specialty']:
        if not isinstance(job['props'].get(key),str) or not job['props'][key].strip():raise ValueError('Missing '+key)
    if len(job['props']['headline'])!=2 or not all(isinstance(x,str) and x.strip() for x in job['props']['headline']):raise ValueError('Supply two headline lines')
    for event in spec['events']:
        if sha(PACK/event['file'])!=event['sha256']:raise ValueError('Changed cue')
    return spec

def pcm(file,sec):
    return np.frombuffer(subprocess.check_output(['ffmpeg','-nostdin','-v','error','-i',str(file),'-t',str(sec),'-vn','-ac','2','-ar',str(SR),'-f','f32le','-']),'<f4').reshape(-1,2)

def mix(job,spec):
    n=spec['frames']*1600
    overlap=3200
    voice=pcm(job['recording'],(n+overlap)/SR)[:n+overlap].copy()
    base=pcm(job['body'],(n+overlap)/SR)
    if len(voice)!=n+overlap or len(base)<len(voice):raise ValueError('Recording or body shorter than intro')
    gain=float(np.clip(np.linalg.norm(base[n//2:n])/max(.001,np.linalg.norm(voice[n//2:n])),.5,1.8))
    dry=voice*gain
    fx=np.zeros_like(dry)
    for event in spec['events']:
        cue=pcm(PACK/event['file'],5)
        start=event['startFrame']*1600
        fx[start:start+len(cue)]+=cue
    scale=min(1,.94/max(.001,float(np.abs(dry+fx).max())))
    return dry*scale,fx*scale

def render(plan):
    job=read(plan); spec=sources(job);root=Path(plan).resolve().parent
    out=root/'edit.mp4'
    if out.exists():raise ValueError('Choose a fresh revision directory')
    total=spec['frames']; duration=total/30
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        d=Path(tmp);layer=d/'overlay.mov'
        proc=subprocess.Popen(['ffmpeg','-v','error','-f','rawvideo','-pixel_format','rgba','-video_size','720x1280','-framerate','30','-i','-','-c:v','qtrle',str(layer)],stdin=subprocess.PIPE)
        try:
            for t in range(total):proc.stdin.write(plate(t,job['props'],spec).tobytes())
        finally:
            proc.stdin.close()
            if proc.wait():raise RuntimeError('Overlay encode failed')
        dry,fx=mix(job,spec);(dry+fx).astype('<f4').tofile(d/'intro.pcm')
        graph=(f'[0:v]fps=30,trim=end_frame={total},{','.join(framing(job))},setsar=1,setpts=PTS-STARTPTS[p];'
               f'[p][2:v]overlay=shortest=1[open];[1:v]fps=30,trim=start_frame={total},scale=720:1280,setsar=1,setpts=PTS-STARTPTS[body];'
               f'[open][body]concat=n=2:v=1:a=0[v];[1:a]aresample=48000,atrim=start_sample={total*1600},asetpts=PTS-STARTPTS[a];[3:a][a]acrossfade=ns=3200[outa]')
        cmd=['ffmpeg','-nostdin','-v','error','-i',job['recording'],'-i',job['body'],'-i',str(layer),'-f','f32le','-ar','48000','-ac','2','-i',str(d/'intro.pcm'),'-filter_complex',graph,'-map','[v]','-map','[outa]','-map','1:s?','-c:s','copy','-c:v','libx264','-preset','veryfast','-crf','16','-pix_fmt','yuv420p','-c:a','aac','-b:a','192k','-map_metadata','-1','-metadata','comment=THC reference-review '+PROFILE,'-movflags','+faststart',str(d/'edit.mp4')]
        subprocess.run(cmd,check=True);(d/'edit.mp4').rename(out)

def evaluate(movie,plan):
    from .v11_review import samples,delta
    job=read(plan);spec=sources(job);total=spec['frames']
    issues=[];measure={}
    def record(k,v,ok):
        measure[k]=v
        if not ok:issues.append(k)
    def similarity(a,b):
        return float(np.sum(a*b)/max(.000001,np.linalg.norm(a)*np.linalg.norm(b)))
    # Forehead/eyes and jaw stay inside the visible (unshaded) recording panel.
    face=check_panel(movie,0,total,[0,204,560,635],step=5)
    record('face.clearance',face,not face['failed_frames'])
    roi=['crop=490:426:45:235']
    dif=delta(samples(movie,0,total,roi),samples(job['recording'],0,total,[*framing(job),*roi]))
    record('recording.picture',dif,dif<6)
    for key,y in [('name',842),('brand',954),('role',1015),('specialty',1108)]:
        start=spec['entry'][key]
        # Compare actual letters and their entrance against recording + authored overlay.
        seq=samples(movie,start,13,[f'crop=620:112:40:{y}'],124,28)
        rec=samples(job['recording'],start,13,[*framing(job),f'crop=620:112:40:{y}'],620,112)
        expected=[]
        for i,frame in enumerate(rec):
            im=Image.fromarray(frame.astype('uint8')).convert('RGBA')
            im.alpha_composite(plate(start+i,job['props'],spec).crop((40,y,660,y+112)))
            expected.append(np.array(im.convert('RGB').resize((124,28),Image.Resampling.BOX)))
        diff=delta(seq,np.array(expected).astype(np.float32));record('entry.'+key,diff,diff<9)
    dry,fx=mix(job,spec); encoded=pcm(movie,total/30)[:total*1600]
    voice=dry[:len(encoded)];score=similarity(voice,encoded)
    record('recording.dialogue',round(score,4),score>.96)
    for e in spec['events']:
        i=e['startFrame']*1600;j=i+len(pcm(PACK/e['file'],5))
        residual=encoded[i:j]-voice[i:j]
        score=similarity(residual,fx[i:j])
        record('sound.'+e['file'],round(score,4),score>.7)
    def probe(f):
        st=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(f)]))['streams']
        v=next(x for x in st if x['codec_type']=='video');a=next(x for x in st if x['codec_type']=='audio')
        return [v['width'],v['height'],v['r_frame_rate'],int(v['nb_frames']),round(float(a['duration']),3)]
    form=probe(movie);base=probe(job['body'])
    record('format',form,form[:3]==[720,1280,'30/1'] and form[3]==base[3] and abs(form[4]-base[4])<.05)
    subprocess.run(['ffmpeg','-nostdin','-v','error','-xerror','-i',str(movie),'-f','null','-'],check=True)
    return dict(schema=1,profile=PROFILE,sha256=sha(movie),episode_sha256=sha(plan),component_sha256=sha(PACK/'component.json'),renderer_sha256=sha(__file__),face_check_sha256=sha(Path(__file__).with_name('presenter_check.py')),measurements=measure,issues=issues,status='REWORK' if issues else 'PASS',scope='INTERNAL_REVIEW_ONLY',open_items=['FULL_HUMAN_PLAYBACK'])

