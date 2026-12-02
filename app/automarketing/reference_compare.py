"""Produce real-time, phase-aligned side-by-side proofs for a reference review."""
import subprocess,tempfile
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
from .reference_review import read,windows
def compare(movie,plan,out,label='VID3'):
    job=read(plan)
    from . import cta_component,v11_flow,finance_motion,forex_handoff
    if job.get("style")==finance_motion.PROFILE:return finance_motion.compare(movie,plan,out)
    if job.get("style")==forex_handoff.PROFILE:return forex_handoff.compare(movie,plan,out)
    if job.get("style")==v11_flow.PROFILE:return v11_flow.compare(movie,plan,out)
    if job.get("style")==cta_component.PROFILE:
        return cta_component.compare(movie,plan,out)
    from . import v11_review,identity_intro
    if job.get('style') in (v11_review.PROFILE,identity_intro.PROFILE):
        if job['style']==identity_intro.PROFILE:
            from .reference_review import sha
            inputs={'reference':job['reference_video']}
            if sha(inputs['reference'])!=read(identity_intro.PACK/'component.json')['reference_sha256']:raise ValueError('Wrong comparison reference')
        else:
            inputs=v11_review.sources(job)
        with tempfile.TemporaryDirectory(dir=Path(out).parent) as folder:
            header=Image.new('RGB',(720,40),'#081e34')
            font=ImageFont.truetype(str(Path(__file__).resolve().parents[1]/'navy_assets/Inter-ExtraBold.ttf'),20)
            draw=ImageDraw.Draw(header)
            for x,text in [(12,'V11'),(372,'THC')]:
                draw.text((x,7),text,font=font,fill='white')
            label=Path(folder)/'labels.png'
            header.save(label)
            graph='[0:v]fps=30,scale=360:640,setsar=1[l];[1:v]fps=30,scale=360:640,setsar=1[r];[l][r]hstack=shortest=1,pad=720:680:0:40[b];[b][2:v]overlay=0:0[v]'
            subprocess.run(['ffmpeg','-nostdin','-v','error','-n','-i',str(inputs['reference']),'-i',str(movie),'-i',str(label),'-filter_complex',graph,'-map','[v]','-map','1:a:0',*(['-t','4.766667'] if job['style']==identity_intro.PROFILE else []),'-c:v','libx264','-preset','veryfast','-crf','18','-c:a','copy','-movflags','+faststart',str(out)],check=True)
        return
    with tempfile.TemporaryDirectory(dir=Path(out).parent) as tmp:
        tmp=Path(tmp);parts=[]
        for name,at,duration,ref_at,_ in windows(job):
            img=Image.new('RGB',(720,45),'#112235')
            font=ImageFont.truetype(str(Path(__file__).resolve().parents[1]/'navy_assets/Inter-ExtraBold.ttf'),18)
            draw=ImageDraw.Draw(img);draw.text((10,10),f'V6   {ref_at:.1f}s',font=font,fill='white')
            draw.text((370,10),f'{label}   {at:.1f}s',font=font,fill='#a9d9ff')
            img.save(tmp/'labels.png')
            file=tmp/(name+'.mp4')
            cmd=['ffmpeg','-v','error','-y','-ss',str(ref_at),'-i',job['reference_video'],'-ss',str(at),'-i',str(movie),'-i',str(tmp/'labels.png'),'-t',str(duration),'-filter_complex','[0:v]fps=30,scale=360:640,setsar=1[l];[1:v]fps=30,scale=360:640,setsar=1[r];[l][r]hstack,pad=720:686:0:46[body];[body][2:v]overlay=0:0[v]','-map','[v]','-map','1:a:0','-c:a','aac','-c:v','libx264','-preset','fast','-crf','18','-pix_fmt','yuv420p',str(file)]
            subprocess.run(cmd,check=True);parts.append(file)
        (tmp/'parts.txt').write_text(''.join("file '"+p.name+"'\n" for p in parts),encoding='ascii')
        subprocess.run(['ffmpeg','-v','error','-y','-f','concat','-safe','1','-i',str(tmp/'parts.txt'),'-c','copy','-movflags','+faststart',str(out)],check=True)

