import re, shutil, subprocess
from pathlib import Path
import numpy as np
from PIL import ImageFont
from finance_v6 import ROOT

def cue_seconds(value):
    hours,minutes,seconds=value.replace(',','.').split(':')
    return int(hours)*3600+int(minutes)*60+float(seconds)

def ass_time(seconds):
    cs=round(seconds*100)
    return f'{cs//360000}:{cs//6000%60:02}:{cs//100%60:02}.{cs%100:02}'

def captions(srt,folder,layout):
    x,y,w,h=layout['caption']
    font_path=ROOT/'assets/fonts/Inter-ExtraBold.ttf'
    size=layout['captionSize']
    font=ImageFont.truetype(str(font_path),size)
    family=font.getname()[0]
    target=folder/'fonts';target.mkdir()
    shutil.copyfile(font_path,target/font_path.name)
    lines=['[Script Info]','ScriptType: v4.00+','PlayResX: 720','PlayResY: 1280','ScaledBorderAndShadow: yes','WrapStyle: 2','[V4+ Styles]',
           'Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding',
           f'Style: Speech,{family},{size},&H00FFFFFF,&H00FFFFFF,&H0013273B,&H0013273B,-1,0,0,0,100,100,0,0,1,2,0,5,0,0,0,1',
           '[Events]','Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text']
    cues=[]
    for block in re.split(r'\n\s*\n',srt.read_text(encoding='utf-8-sig').strip()):
        _,time,content=block.split('\n',2)
        a,b=map(cue_seconds,time.strip().split(' --> '))
        if b<=a or (cues and a<cues[-1][1]-.015): raise ValueError('Overlapping or empty captions')
        words=content.split(); wrapped=[' '.join(words)]
        if len(words)>1 and font.getlength(wrapped[0])>w-22:
            splits=[[' '.join(words[:i]),' '.join(words[i:])] for i in range(1,len(words))]
            wrapped=min(splits,key=lambda pair:max(font.getlength(line) for line in pair))
        if len(wrapped)>2 or any(font.getlength(t)>w-22 for t in wrapped):
            raise ValueError('Split this caption on the spoken beat: '+content)
        if any(c in content for c in '{}\\'): raise ValueError('Subtitle markup in input')
        caption=r'\N'.join(wrapped)
        lines.append(f'Dialogue: 0,{ass_time(a)},{ass_time(b)},Speech,,0,0,0,,{{\\an5\\pos({x+w//2},{y+h//2})}}{caption}')
        cues.append([a,b])
    (folder/'speech.ass').write_text('\n'.join(lines),encoding='utf-8-sig')
    return cues

def frame_checks(movie,layout,cues,raw,scene):
    def frames(path,filters,w,h,limit=None):
        cmd=['ffmpeg','-v','error','-i',str(path),'-an','-vf',filters,'-pix_fmt','rgb24']
        if limit:cmd+=['-frames:v',str(limit)]
        buf=subprocess.check_output(cmd+['-threads','1','-f','rawvideo','pipe:1'])
        return np.frombuffer(buf,np.uint8).reshape(-1,h,w,3).astype(np.int16)
    # Decode at quarter size and inspect reserved bands on every frame.
    video=frames(movie,'scale=180:320:flags=area',180,320)
    bounds=layout['safe'];x,y,r,b=[round(n/4) for n in bounds]
    bg=video[:,0:1,0:1,:]
    delta=np.max(abs(video-bg),axis=3)
    outside=delta.copy();outside[:,y-1:b+1,x-1:r+1]=0
    offscreen=int(np.max((outside>28).sum(axis=(1,2))))
    caption=video[:,layout['caption'][1]//4:round((layout['caption'][1]+layout['caption'][3])/4),14:137,:]
    visible=(caption.min(axis=3)>140).sum(axis=(1,2))
    missed=[a for a,b in cues if visible[round((a+b)*15)]<12]
    # Compare the actual intro pixels with the same crop of the original recording.
    # Rounded corners excluded. Graphics touching the face affect the central patch.
    px,py,pw,ph=layout['introFace']
    from finance_v6_render import presenter_size
    sw,sh=presenter_size(raw)
    cw=min(sw,sh*pw/ph);ch=cw*ph/pw
    cx,cy=scene['props']['safeCamera']['center']
    left=max(0,min(sw-cw,cx*sw-cw/2));top=max(0,min(sh-ch,cy*sh-ch/2))
    n=scene['durationFrames']
    ref=frames(raw,f'fps=30:start_time=0,scale={sw}:{sh},crop={round(cw)}:{round(ch)}:{round(left)}:{round(top)},scale=80:80:flags=area',80,80,n)
    actual=frames(movie,f'crop={pw}:{ph}:{px}:{py},scale=80:80:flags=area',80,80,n)
    difference=abs(ref[:,6:-6,6:-6]-actual[:,6:-6,6:-6])
    # Use a grid as well as the overall score to catch localized obstructions.
    tiles=difference[:,2:66,2:66].reshape(n,4,16,4,16,3).mean(axis=(2,4,5))
    worst=float(tiles.max())
    return dict(frames_checked=len(video),max_bright_pixels_outside=offscreen,missing_caption_centers=missed,
                intro_frames_compared=n,max_intro_tile_rgb_error=round(worst,2),
                passed=offscreen==0 and not missed and worst<18)
