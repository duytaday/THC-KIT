"""Episode-driven CTA and exterior avatar trim for QTC V11, on the episode's 30 fps clock."""
import math
import subprocess
import tempfile
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from .identity_intro import ASSETS, appear, font, label, pcm
from .reference_review import read, sha
from .presenter_check import check_panel

PROFILE = 'v11-cta@1.0.0'
PACK = ASSETS/'v11-cta-1.0.0'
FPS, SAMPLES = 30, 1600
SIZE = (720, 1280)
CX, CY, DIAMETER = 348, 626, 448

def config(plan):
    job, spec = read(plan), read(PACK/'component.json')
    if job['style'] != spec['id'] or spec['id'] != PROFILE:
        raise ValueError('Unknown CTA style')
    for key in ('recording','body'):
        if sha(job[key]) != job[key+'_sha256']:
            raise ValueError('Changed asset: '+key)
    parent=job.get('parent_review')
    if parent:
        receipt=read(parent)
        if sha(parent)!=job['parent_review_sha256'] or receipt.get('sha256')!=job['body_sha256'] or receipt.get('status')!='PASS':
            raise ValueError('Parent cut has no matching current review receipt')
        if not set(receipt.get('open_items',[])).issubset(job.get('open_items',[])):
            raise ValueError('Parent cut has unresolved review items')
    t, p = job['frames'], job['props']
    if not (2 <= t['start'] <= t['question'] < t['comment'] < t['follow'] < t['end']):
        raise ValueError('Expected episode-frame anchors in question, comment, follow order')
    for key in ('headline','question'):
        if not isinstance(p[key],list) or len(p[key])!=2:
            raise ValueError(key+' requires two lines')
    for value in [*p['headline'], *p['question'], p['comment'], p['follow'], p['commentHint'], p['followHint']]:
        if not isinstance(value,str) or not value.strip() or len(value)>80:
            raise ValueError('Empty or oversized CTA copy')
    side=p.get('portraitSize',720)
    if type(side) is not int or side<720 or side>960 or (side-720)%4:raise ValueError('Invalid portrait square')
    if not 0 <= p['portraitTop'] <= 1280-side or p['portraitTop']%2:
        raise ValueError('portraitTop must be an even source pixel on the conformed portrait')
    for panel in job.get('avatars',[]):
        x,y,w,h=panel['rect']
        if not (0<=panel['start']<panel['end']<=t['start'] and x>=8 and y>=8 and x+w<=712 and y+h<=1272 and w>12 and h>12 and panel['shape'] in ('circle','rect')):
            raise ValueError('Invalid avatar placement')
    for cue in spec['events']:
        if sha(PACK/cue['file']) != cue['sha256']:raise ValueError('Changed cue')
    return job, spec

def outline(layer, rect, shape, colors):
    x,y,w,h=rect
    draw=ImageDraw.Draw(layer)
    for margin,color,width in [(8,colors['shadow'],3),(6,colors['rim'],3),(4,colors['edge'],4)]:
        box=(x-margin,y-margin,x+w-1+margin,y+h-1+margin)
        if shape=='circle':draw.ellipse(box,outline=color,width=width)
        else:draw.rounded_rectangle(box,radius=margin+1,outline=color,width=width)

@lru_cache(maxsize=1)
def backdrop():
    y,x=np.ogrid[0:1280,0:720]
    glow=np.exp(-((x-485)**2/220000+(y-350)**2/200000))
    rgb=np.array([5,23,41])+glow[:,:,None]*np.array([7,18,30])
    rgb[:201]=[6,24,43]
    return Image.fromarray(rgb.astype('uint8')).convert('RGBA')

@lru_cache(maxsize=32)
def arc_text(text):
    layer=Image.new('RGBA',(720,125))
    size=39
    while size>15 and font(size,'bold').getlength(text)>370:size-=1
    face=font(size,'bold')
    advances=[face.getlength(ch) for ch in text]
    at=-sum(advances)/2
    for ch,width in zip(text,advances):
        pos=at+width/2;at+=width
        angle=pos/273
        glyph=Image.new('RGBA',(70,74))
        ImageDraw.Draw(glyph).text((35,34),ch,font=face,anchor='mm',fill='#f2f5fa')
        glyph=glyph.rotate(math.degrees(angle),Image.Resampling.BICUBIC)
        layer.alpha_composite(glyph,(round(CX+273*math.sin(angle)-35),round(56-273*(1-math.cos(angle))-37)))
    return layer

def bell(layer,age):
    glyph=Image.new('RGBA',(82,86))
    d=ImageDraw.Draw(glyph)
    c='#93cfff'
    d.arc((19,15,61,53),180,360,fill=c,width=4)
    d.line([(19,34),(17,53),(11,63),(70,63),(63,53),(61,34)],fill=c,width=4)
    d.arc((32,62,49,77),0,180,fill=c,width=4)
    d.line((40,10,40,15),fill=c,width=4)
    angle=15*math.exp(-age/12)*math.sin(age*.62)
    layer.alpha_composite(glyph.rotate(angle,Image.Resampling.BICUBIC),(77,741))

def shot(frame, portrait, job, spec):
    p,t=job['props'],job['frames']
    pic=backdrop().copy()
    for i,line in enumerate(p['headline']):
        label(pic,line,CX,53+58*i,43 if i==0 else 49,'bold',(245,247,252) if not i else (145,208,253),1,622)
    ImageDraw.Draw(pic).line((44,189,676,189),fill='#34516c',width=2)
    age=frame-t['question']
    reveal=appear(frame,t['question'],10)
    label(pic,p['question'][0],CX,239,38,'bold',(242,244,249),reveal,594)
    label(pic,p['question'][1],CX,287,65,'display',(144,206,253),appear(frame,t['question']+3,12),604)
    size=DIAMETER+round(8*(1-reveal)) if age>=0 else DIAMETER
    x,y=CX-size//2,CY-size//2
    mask=Image.new('L',(size,size));ImageDraw.Draw(mask).ellipse((0,0,size-1,size-1),fill=255)
    pic.paste(portrait.resize((size,size),Image.Resampling.LANCZOS),(x,y),mask)
    outline(pic,(x,y,size,size),'circle',spec['border'])
    if frame>=t['comment']:
        follow=frame>=t['follow']
        start=t['follow'] if follow else t['comment']
        strength=appear(frame,start-1,3)
        action=arc_text(p['follow' if follow else 'comment']).copy()
        action.putalpha(action.getchannel('A').point(lambda a:round(a*strength)))
        pic.alpha_composite(action,(0,849+round(6*(1-strength))))
        label(pic,p['followHint' if follow else 'commentHint'],CX,966,27,'book',(192,211,225),strength,548)
        if follow:bell(pic,frame-start)
    return pic.convert('RGB')

def audio_mix(job,spec):
    t=job['frames']
    end=t['end']; start=t['start']-2
    dry=pcm(job['recording'],end/FPS+.05)[start*SAMPLES:end*SAMPLES].copy()
    if len(dry)!=(end-start)*SAMPLES:raise ValueError('Recording ends before CTA')
    prev=pcm(job['body'],t['start']/FPS)[-24000:]
    raw=pcm(job['recording'],t['start']/FPS)[-24000:]
    gain=np.clip(np.linalg.norm(prev)/max(.001,np.linalg.norm(raw)),.5,1.65)
    dry*=gain
    fx=np.zeros_like(dry)
    for e in spec['events']:
        cue=pcm(PACK/e['file'],3)
        offset=(t[e['anchor']]+e['offsetFrames']-start)*SAMPLES
        lo,hi=max(0,offset),min(len(dry),offset+len(cue))
        if hi<=lo:raise ValueError('CTA cue outside episode')
        fx[lo:hi]+=cue[lo-offset:hi-offset]*10**(e.get("gain_db",0)/20)
    scale=min(1,.95/max(.001,float(np.abs(dry+fx).max())))
    return dry*scale,fx*scale

def portrait_filters(props):
    side=props.get('portraitSize',720)
    margin=(side-720)//2
    filters=['scale=720:1280:force_original_aspect_ratio=increase','crop=720:1280']
    if margin:
        filters.extend([f'pad={side}:1280:{margin}:0',f'fillborders=left={margin}:right={margin}:mode=mirror'])
    return filters+[f"crop={side}:{side}:0:{props['portraitTop']}",'scale=448:448:flags=lanczos']

def render(plan):
    job,spec=config(plan); t=job['frames']; out=Path(plan).resolve().with_name('edit.mp4')
    if out.exists():raise ValueError('Choose a fresh revision directory')
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        d=Path(tmp); start,end=t['start'],t['end']
        filt=','.join([f'fps=30,trim=start_frame={start}:end_frame={end},setpts=PTS-STARTPTS',*portrait_filters(job['props'])])
        raw=subprocess.check_output(['ffmpeg','-v','error','-i',job['recording'],'-vf',filt,'-an','-pix_fmt','rgb24','-f','rawvideo','-'])
        portraits=np.frombuffer(raw,'uint8').reshape(-1,448,448,3)
        if len(portraits)!=end-start:raise ValueError('Missing source portrait frames')
        dry,fx=audio_mix(job,spec)
        (dry+fx).astype('<f4').tofile(d/'mix.pcm')
        cmd=['ffmpeg','-nostdin','-v','error','-i',job['body'],'-f','rawvideo','-pixel_format','rgb24','-video_size','720x1280','-framerate','30','-i','pipe:0','-f','f32le','-ar','48000','-ac','2','-i',str(d/'mix.pcm')]
        layers={}
        for panel in job.get('avatars',[]):
            key=(tuple(panel['rect']),panel['shape'])
            layers.setdefault(key,[]).append(f"between(n,{panel['start']},{panel['end']-1})")
        filters=[f'[0:v]fps=30,trim=end_frame={start},setsar=1,setpts=PTS-STARTPTS[b0]']
        for n,((rect,shape),windows) in enumerate(layers.items()):
            image=Image.new('RGBA',SIZE)
            outline(image,rect,shape,spec['border'])
            file=d/f'border{n}.png';image.save(file);cmd+=['-i',str(file)]
            expr='+'.join(windows)
            filters.append(f"[b{n}][{n+3}:v]overlay=enable='{expr}'[b{n+1}]")
        filters += [f'[b{len(layers)}][1:v]concat=n=2:v=1:a=0[v]',f'[0:a]aresample=48000,atrim=end_sample={start*SAMPLES},asetpts=PTS-STARTPTS[a]','[a][2:a]acrossfade=ns=3200[out]']
        cmd+=['-filter_complex',';'.join(filters),'-map','[v]','-map','[out]','-map','0:s?','-c:s','copy','-c:v','libx264','-preset','veryfast','-crf','16','-pix_fmt','yuv420p','-c:a','aac','-b:a','192k','-metadata','comment=THC reference-review '+PROFILE,'-movflags','+faststart',str(d/'edit.mp4')]
        with subprocess.Popen(cmd,stdin=subprocess.PIPE) as proc:
            try:
                for i,img in enumerate(portraits):
                    proc.stdin.write(shot(start+i,Image.fromarray(img),job,spec).tobytes())
            finally:proc.stdin.close()
            if proc.wait():raise RuntimeError('CTA encode failed')
        (d/'edit.mp4').rename(out)


def evaluate(movie,plan):
    from .v11_review import samples,delta
    job,spec=config(plan);t=job['frames']; q=t['question']
    stats={};issues=[]
    def check(key,value,ok):
        stats[key]=value
        if not ok:issues.append(key)
    def stream_info(path):
        import json
        result=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(path)]))
        v=next(s for s in result['streams'] if s['codec_type']=='video')
        a=next(s for s in result['streams'] if s['codec_type']=='audio')
        return [v['width'],v['height'],v['r_frame_rate'],int(v['nb_frames']),round(float(a['duration']),3)]
    result=stream_info(movie); original=stream_info(job['body'])
    check('format',result,result[:4]==original[:4] and result[:4]==[720,1280,'30/1',t['end']] and abs(result[4]-original[4])<.06)
    subprocess.run(['ffmpeg','-nostdin','-v','error','-xerror','-i',str(movie),'-f','null','-'],check=True)
    rect=[CX-DIAMETER//2,CY-DIAMETER//2,DIAMETER,DIAMETER]
    face=check_panel(movie,q,t['end'],rect,5)
    check('cta.face_clearance',face,not face['failed_frames'])
    # Central pixels are entirely inside the portrait. Match them to the moving episode recording.
    settled=q+16
    roi=['crop=226:258:235:494']
    source=[*portrait_filters(job['props']),'crop=226:258:111:92']
    value=delta(samples(movie,settled,t['end']-settled,roi),samples(job['recording'],settled,t['end']-settled,source))
    check('cta.recording_pixels',value,value<7)
    blank=Image.new('RGB',(448,448))
    # Compare decoded text, action and bell with episode props at their entrances AND holds.
    for phase,roi_box,frames in [
        ('question',(42,222,660,376),range(q,min(q+35,t['end']),2)),
        ('comment',(95,844,622,1035),range(t['comment']-2,t['follow'],3)),
        ('follow',(64,734,626,1028),range(t['follow']-2,min(t['follow']+40,t['end']),2))]:
        x,y,x2,y2=roi_box;start=frames[0];count=frames[-1]-start+1
        # At the bell's height exclude the portrait, whose content is tested separately.
        clip=samples(movie,start,count,[f'crop={x2-x}:{y2-y}:{x}:{y}'],150,72)
        diffs=[]
        for frame in frames:
            expected=np.asarray(shot(frame,blank,job,spec).crop(roi_box).resize((150,72),Image.Resampling.BOX),dtype=float)
            distance=np.abs(clip[frame-start]-expected)
            if phase=='follow':distance[:32,18:]=0
            diffs.append(float(distance.mean()))
        error=round(max(diffs),3);check('cta.'+phase,error,error<7)
    intervals=job.get('avatars',[])+[dict(start=settled,end=t['end'],rect=rect,shape='circle')]
    for index,panel in enumerate(intervals):
        layer=Image.new('RGBA',SIZE);outline(layer,panel['rect'],panel['shape'],spec['border'])
        # Only the bright strip outside the original crop contributes to this measurement.
        x,y,w,h=panel['rect'];bounds=(x-7,y-7,x+w+7,y+h+7)
        target=np.array(layer.crop(bounds));mask=(target[:,:,0]>120)&(target[:,:,3]>230)
        sample_at=sorted({panel['start'],(panel['start']+panel['end'])//2,panel['end']-1})
        diffs=[]
        for n in sample_at:
            observed=samples(movie,n,1,[f'crop={w+14}:{h+14}:{x-7}:{y-7}:exact=1'],w+14,h+14)[0]
            diffs.append(float(np.median(np.abs(observed[mask]-target[:,:,:3][mask]).mean(axis=1))))
        error=round(max(diffs),3);check('avatar.exterior_edge.'+str(index),error,error<34)
    dry,fx=audio_mix(job,spec)
    start=t['start']-2
    encoded=pcm(movie,t['end']/FPS+.1)[start*SAMPLES:t['end']*SAMPLES]
    def sim(x,y):return float(np.sum(x*y)/max(1e-9,np.linalg.norm(x)*np.linalg.norm(y)))
    voice=sim(encoded[4*SAMPLES:],dry[4*SAMPLES:])
    check('cta.episode_dialogue',round(voice,4),voice>.96)
    for cue in spec['events']:
        pos=(t[cue['anchor']]+cue['offsetFrames']-start)*SAMPLES
        lo=max(2*SAMPLES,pos);hi=min(len(dry),pos+len(pcm(PACK/cue['file'],3)))
        s=sim(encoded[lo:hi]-dry[lo:hi],fx[lo:hi])
        check('cta.sfx.'+cue['anchor'],round(s,4),s>.65)
    return dict(schema=1,profile=PROFILE,sha256=sha(movie),component_sha256=sha(PACK/'component.json'),renderer_sha256=sha(__file__),
                episode_sha256=sha(plan),measurements=stats,issues=issues,status='REWORK' if issues else 'PASS',scope='INTERNAL_REVIEW_ONLY',
                open_items=sorted(set(job.get('open_items',[]))|{'FULL_HUMAN_PLAYBACK'}))


def compare(movie,plan,out):
    """Align each spoken action separately; both panels play at original speed."""
    job,spec=config(plan)
    if sha(job['reference_video'])!=spec['reference_sha256']:
        raise ValueError('Incorrect CTA exemplar')
    ref=spec['referenceFrames'];t=job['frames']
    with tempfile.TemporaryDirectory(dir=Path(out).parent) as tmp:
        d=Path(tmp); clips=[]
        for event,next_event,cap,title in [('question','comment',90,'Câu hỏi'),('comment','follow',60,'Bình luận'),('follow','end',75,'Theo dõi')]:
            length=min(cap,ref[next_event]-ref[event],t[next_event]-t[event])/FPS
            header=Image.new('RGB',(720,40),'#0a1d30');pen=ImageDraw.Draw(header)
            for x,tag in [(12,'V11'),(374,job['episode'].upper())]:
                pen.text((x,6),tag+'  ·  '+title,font=font(21,'bold'),fill='#daeaff')
            path=d/(event+'.png');header.save(path)
            clip=d/(event+'.mp4')
            g='[0:v]scale=360:640,setsar=1[l];[1:v]scale=360:640,setsar=1[r];[l][r]hstack,pad=720:680:0:40[b];[b][2:v]overlay[v]'
            subprocess.run(['ffmpeg','-nostdin','-v','error','-ss',str(ref[event]/FPS),'-i',job['reference_video'],'-ss',str(t[event]/FPS),'-i',str(movie),'-i',str(path),'-filter_complex',g,'-map','[v]','-map','1:a:0','-t',str(length),'-c:v','libx264','-preset','veryfast','-c:a','aac',str(clip)],check=True)
            clips.append("file '"+clip.name+"'")
        (d/'list.txt').write_text('\n'.join(clips)+'\n',encoding='ascii')
        subprocess.run(['ffmpeg','-nostdin','-v','error','-n','-f','concat','-safe','1','-i',str(d/'list.txt'),'-c','copy','-movflags','+faststart',str(out)],check=True)

