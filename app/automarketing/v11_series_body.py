"""Render the QTC V11 body from an aligned talking-head recording and a scene plan."""
import re
import subprocess
import tempfile
from pathlib import Path
from PIL import Image, ImageDraw
from .identity_intro import font, label, appear
from .reference_review import read, sha
from .cta_component import backdrop

def cues(path):
    def stamp(s):
        h,m,sec,ms=map(int,re.split('[:,]',s))
        return round(((h*60+m)*60+sec+ms/1000)*30)
    rows=[]
    for block in re.split(r'\n\s*\n',Path(path).read_text(encoding='utf-8-sig').strip()):
        lines=block.splitlines()
        a,b=lines[1].split(' --> ')
        rows.append((stamp(a),stamp(b),' '.join(lines[2:])))
    return rows

def line(draw,xy,text,size=32,color='#eef4ff',family='bold',limit=540):
    while size>16 and font(size,family).getlength(text)>limit:size-=1
    draw.text(xy,text,font=font(size,family),fill=color,anchor='lt')

def frame(plan,t,subs):
    pic=backdrop().copy()
    draw=ImageDraw.Draw(pic)
    for i,s in enumerate(plan['headline']):
        label(pic,s,348,53+58*i,43 if not i else 49,'bold',(245,247,252) if not i else (145,208,253),1,615)
    draw.line((44,189,676,189),fill='#34516c',width=2)
    # The shell composites either the live speaker or the selected B-roll into this window.
    scene=next((s for s in plan['scenes'] if s['start']<=t<s['end']),None)
    if scene and scene['kind']=='demo':
        line(draw,(55,232),scene['kicker'],22,'#91cded')
        line(draw,(55,281),scene['title'],47,'#f2f4f8','display',560)
        if scene.get('chart'):
            for k,(name,value,at) in enumerate(scene['chart']):
                y=392+105*k
                line(draw,(56,y),name,27)
                draw.rounded_rectangle((56,y+42,584,y+64),11,fill='#203951')
                a=appear(t,at,22)
                if a:
                    x=56+max(3,round(526*value/30*a))
                    draw.rounded_rectangle((56,y+42,x,y+64),10,fill=['#95d6fe','#e8bd7e'][k])
                    line(draw,(478,y),f'{value}%',32,['#95d6fe','#e8bd7e'][k])
        else:
            for k,(name,detail,at) in enumerate(scene['rows']):
                y=367+k*88
                draw.rounded_rectangle((56,y,590,y+73),12,fill='#102e48',outline='#27455b',width=2)
                a=appear(t,at,8)
                if a:
                    color=tuple(round(v*a) for v in (155,217,255))
                    draw.rounded_rectangle((57,y+12,62,y+61),2,fill=color)
                    line(draw,(79,y+7),name,28,color)
                    line(draw,(79,y+42),detail,22,'#ccddea','book',488)
        # Live, bordered presenter occupies the same area in all demo scenes.
        draw.rectangle((193,639,452,898),fill=(0,0,0,0))
    else:
        draw.rectangle((45,217,650,897),fill=(0,0,0,0))
    sub=next((s for a,b,s in subs if a<=t<b),'')
    if sub:
        lines=['']
        for word in sub.split():
            if lines[-1] and font(33,'bold').getlength(lines[-1]+' '+word)>531:lines.append(word)
            else:lines[-1]=(lines[-1]+' '+word).strip()
        for k,s in enumerate(lines):label(pic,s,330,940+47*k,33,'bold',(243,247,251),1,530)
    return pic

def render(plan_path):
    plan=read(plan_path);src=read(plan['source_manifest']);output=Path(plan_path).parent/'edit.mp4'
    if output.exists():raise ValueError('Choose a fresh revision')
    if sha(src['recording'])!=src['recording_sha256'] or sha(src['srt'])!=src['srt_sha256']:raise ValueError('Input changed')
    subs=cues(src['srt'])
    for s in plan['scenes']:
        if s['kind']=='broll' and sha(s['asset']['path'])!=s['asset']['sha256']:raise ValueError('B-roll changed')
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        d=Path(tmp)
        arguments=['ffmpeg','-nostdin','-v','error','-i',src['recording'],'-f','rawvideo','-pix_fmt','rgba','-s','720x1280','-r','30','-i','pipe:0']
        bg="color=c=0x091f34:s=720x1280:r=30[bg];[0:v]fps=30,split=2[p][av];[p]crop=606:754:0:165,scale=606:680:force_original_aspect_ratio=increase,crop=606:680[large];[bg][large]overlay=45:217:shortest=1[b0];[av]pad=860:1280:140:0,fillborders=left=140:mode=smear,crop=860:860:0:156,scale=260:260[small]"
        demo='+'.join(f"between(n,{s['start']},{s['end']-1})" for s in plan['scenes'] if s['kind']=='demo')
        graph=[bg,f"[b0][small]overlay=193:639:enable='{demo}'[stage0]"]
        assets=[s for s in plan['scenes'] if s['kind']=='broll']
        for i,s in enumerate(assets):
            a=s['asset']; dur=s['end']-s['start']
            arguments+=['-stream_loop','-1','-ss',str(a.get('in_seconds',1)),'-i',a['path']]
            graph+=[f"[{i+2}:v]fps=30,trim=end_frame={dur},scale=606:680:force_original_aspect_ratio=increase,crop=606:680,setsar=1,settb=1/30,setpts=N+{s['start']}[stock{i}]",
                    f"[stage{i}][stock{i}]overlay=45:217:eof_action=pass:repeatlast=0[stage{i+1}]"]
        graph += [f"[stage{len(assets)}][1:v]overlay=shortest=1[v]"]
        arguments+=['-i',src['srt'],'-filter_complex',';'.join(graph),'-map','[v]','-map','0:a:0','-map',f'{len(assets)+2}:0','-c:s','mov_text','-metadata:s:s:0','language=vie','-disposition:s:0','0','-c:v','libx264','-crf','16','-preset','veryfast','-c:a','copy','-frames:v',str(src['total']),'-movflags','+faststart',str(d/'body.mp4')]
        with subprocess.Popen(arguments,stdin=subprocess.PIPE) as proc:
            try:
                for n in range(src['total']):proc.stdin.write(frame(plan,n,subs).tobytes())
            finally:proc.stdin.close()
            if proc.wait():raise RuntimeError('Body render failed')
        (d/'body.mp4').rename(output)


def cue_track(plan,src):
    import numpy as np
    from .identity_intro import pcm, ASSETS
    dry=pcm(src['recording'],src['total']/30)[:src['total']*1600]
    fx=np.zeros_like(dry);events=[]
    folder=ASSETS/'qtc-navy-ai-v6-1.2.0/sfx'
    library={Path(x['file']).name:x for x in read(folder/'library.json')}
    for scene in plan['scenes']:
        if scene['kind']!='demo':continue
        for row in scene.get('rows',scene.get('chart',[])):
            at=row[2];name='quant-data-pulse.wav' if scene.get('chart') else 'ui-tick-dry.wav'
            meta=library[name]; file=folder/name
            if sha(file)!=meta['wav_sha256']:raise ValueError('Changed body cue')
            sound=pcm(file,2)
            offset=at*1600-round(meta['peak_s']*48000)
            size=len(sound);voice=dry[offset:offset+size]
            rms=lambda a:float(np.sqrt(np.mean(a*a)))
            gain=min(.25,.22*max(.04,rms(voice))/max(.001,rms(sound)))
            fx[offset:offset+size]+=sound*gain
            events.append((at,offset,size))
    return dry,fx,events

def mix_body(movie,plan,src,target):
    dry,fx,_=cue_track(plan,src)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        wav=Path(tmp)/'mixed.f32'
        (dry+fx).astype('<f4').tofile(wav)
        subprocess.run(['ffmpeg','-nostdin','-v','error','-n','-i',str(movie),'-f','f32le','-ar','48000','-ac','2','-i',str(wav),'-map','0:v:0','-map','1:a:0','-map','0:s?','-c:v','copy','-c:s','copy','-c:a','aac','-b:a','192k','-movflags','+faststart',str(target)],check=True)

