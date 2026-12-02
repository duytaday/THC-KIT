"""Replace the existing V11 rate-board shot with the selected, continuous FX exchange take."""
import argparse
import subprocess
import tempfile
from pathlib import Path
import numpy as np
from . import finance_motion as motion
from .reference_review import read, write, sha
from .identity_intro import ASSETS, pcm
from .v11_review import samples, delta

PROFILE='qtc-v11-fx-handover@1.1.0'
BASE=motion.ROOT/'output/vid3-v11-cta'
START,END=1207,1298
IN_FRAME=18
# PIXTA 42855815: release both offered stacks, then receive the opposite stacks.
BEATS=[(1252,'air-whoosh-short.wav'),(1270,'paper-pencil-tap.wav')]
PARENT='e156341fbcf1f8fabc4ddcc1d28d7812044de44b7c61f1e7af871431b5921ceb'

def tracks():
    voice=pcm(read(BASE/'episode.json')['recording'],64)
    old=pcm(BASE/'edit.mp4',64); count=len(old)
    dry=old.copy()
    start=(START-5)*1600; stop=(END+4)*1600
    span=24000; x=voice[start-span:start]; y=old[start-span:start]
    gain=float(np.sum(x*y)/np.sum(x*x))
    if not (.3<gain<1.5 and np.corrcoef(x.ravel()[::4],y.ravel()[::4])[0,1]>.9):raise ValueError('Wrong dialogue clock')
    weight=np.ones((stop-start,1)); ramp=np.linspace(0,1,3200)
    weight[:3200,0]=ramp;weight[-3200:,0]=ramp[::-1]
    dry[start:stop]=old[start:stop]*(1-weight)+voice[start:stop]*gain*weight
    fx=np.zeros_like(old);folder=ASSETS/'qtc-navy-ai-v6-1.2.0/sfx'
    library={Path(m['file']).name:m for m in read(folder/'library.json')}
    windows=[]
    for at,name in BEATS:
        m=library[name]; source=folder/name
        if sha(source)!=m['wav_sha256']:raise ValueError('SFX library changed')
        s=pcm(source,2);p=at*1600-round(m['peak_s']*48000)
        rms=lambda v:float(np.sqrt(np.mean(v*v)))
        g=min(.28,.24*max(.045,rms(dry[p:p+len(s)]))/max(.001,rms(s)))
        fx[p:p+len(s)]+=s*g; windows.append((p,len(s)))
    return dry,fx,windows

def validate_source(path):
    # A licensed clean export must show the same performance and both cash stacks.
    ref=motion.ART/'pixta-review.mp4'
    for t in (21,63,81,99):
        ref_img=samples(ref,t,1,[],72,40)
        actual=samples(path,t,1,[],72,40)
        if delta(actual,ref_img)>20:raise ValueError('Source is not the reviewed take/clock')

def still_has_sample_mark(path):
    # Known distributor preview: compare the logo band against surrounding pixels.
    # Re-encoding the sample or renaming it must not turn it into a clean master.
    ref=motion.ART/'pixta-review.mp4'
    scores=[]
    for t in (20,53,78,105):
        a=samples(ref,t,1,[],160,90)[0]
        b=samples(path,t,1,[],160,90)[0]
        difference=np.abs(a-b).mean(axis=2)
        logo=difference[52:71,51:110]
        surround=difference[15:36,51:110]
        scores.append(float(np.percentile(logo,90)-np.percentile(surround,90)))
    return float(np.median(scores))<6

def render(plan,target):
    j=read(plan); film=j['footage']; validate_source(film)
    dry,fx,_=tracks()
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        wav=Path(tmp)/'mix.f32';(dry+fx).astype('<f4').tofile(wav)
        graph=("[1:v]fps=30,trim=start_frame=18:end_frame=109,scale=720:264:force_original_aspect_ratio=decrease,pad=720:264:(ow-iw)/2:(oh-ih)/2:color=0x091f34,setsar=1,settb=1/30,setpts=N+1207[fx];"
               "[0:v][fx]overlay=0:184:eof_action=pass:repeatlast=0[a];"
               "[2:v]scale=504:216,pad=720:216:46:0:color=0x091f34,settb=1/30,setpts=N+1207[plot];"
               "[a][plot]overlay=0:448:eof_action=pass:repeatlast=0[v]")
        motion.ff('-y','-i',BASE/'edit.mp4','-i',film,'-i',motion.ART/'boards/ForexCash.mp4','-f','f32le','-ar',48000,'-ac',2,'-i',wav,
                  '-filter_complex',graph,'-map','[v]','-map','3:a','-map','0:s?','-c:v','libx264','-crf',16,'-threads',4,'-preset','veryfast','-c:a','aac','-b:a','192k','-c:s','copy','-metadata','comment=THC reference-review '+PROFILE,'-movflags','+faststart',Path(tmp)/'new.mp4')
        (Path(tmp)/'new.mp4').replace(target)

def evaluate(movie,plan):
    j=read(plan); source=Path(j['footage']); board=motion.ART/'boards/ForexCash.mp4'
    validate_source(source)
    if sha(board)!=j['chart_sha256']:raise ValueError('FX chart bytes changed')
    checks=[]
    def check(k,v,data):checks.append(dict(requirement=k,status='PASS' if v else 'REWORK',evidence=data))
    check('parent.sha256',sha(BASE/'edit.mp4')==PARENT,PARENT)
    check('footage.bytes',sha(source)==j['source_sha256'],j['source_sha256'])
    check('fx.source_and_license',j['asset_id']=='PIXTA-42855815' and j['rights']=='user_confirmed',j['asset_id'])
    vf=['scale=720:264:force_original_aspect_ratio=decrease','pad=720:264:(ow-iw)/2:(oh-ih)/2:color=0x091f34']
    expected=samples(source,IN_FRAME,END-START,vf,96,40)
    actual=samples(movie,START,END-START,['crop=720:264:0:184'],96,40)
    err=delta(expected,actual);check('fx.two_hands_two_currencies.continuous_take',err<9,err)
    dry,fx,wins=tracks(); audio=pcm(movie,64)
    for (at,name),(pos,size) in zip(BEATS,wins):
        actual=audio[pos:pos+size]-dry[pos:pos+size];want=fx[pos:pos+size]
        score=float(np.sum(actual*want)/max(.000001,np.linalg.norm(actual)*np.linalg.norm(want)))
        check('fx.sfx.'+name,score>.5,dict(frame=at,correlation=round(score,4)))
    chart=delta(samples(movie,START,END-START,['crop=504:216:46:448']),samples(board,0,END-START,['scale=504:216']))
    check('fx.encoded_chart',chart<8,chart)
    check('fx.preview_not_release',not j['watermarked'] and not still_has_sample_mark(source),dict(watermarked=j['watermarked']))
    # Supporting visuals may replace only the two marked regions. Preserve avatar, 
    # captions, V11 intro and CTA from the accepted parent on every encoded frame.
    original=samples(BASE/'edit.mp4',0,1889,[],64,112)
    final=samples(movie,0,1889,[],64,112)
    diff=np.abs(original-final);diff[START:END,14:61]=0
    error=float(diff.mean(axis=(1,2,3)).max())
    check('v11.preserved_surrounding_picture',error<3,round(error,3))
    issues=[x['requirement'] for x in checks if x['status']=='REWORK']
    return dict(schema=1,profile=PROFILE,sha256=sha(movie),episode_sha256=sha(plan),checkpoints=checks,
                status='REWORK' if issues else 'PASS',issues=issues,scope='INTERNAL_REVIEW_ONLY',
                open_items=issues+['FULL_HUMAN_PLAYBACK'])

def compare(movie,plan,out):
    motion.ff('-ss',START/30,'-i',BASE/'edit.mp4','-ss',START/30,'-i',movie,'-t',(END-START)/30,'-filter_complex','[0:v]scale=270:480[a];[1:v]scale=270:480[b];[a][b]hstack[v]','-map','[v]','-map','1:a','-c:v','libx264','-c:a','aac',out)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('source',type=Path);p.add_argument('--preview',action='store_true');a=p.parse_args()
    preview=motion.ART/'pixta-review.mp4'
    wm=a.preview or sha(a.source)==sha(preview) or still_has_sample_mark(a.source)
    folder=motion.ART/('vid3-review' if wm else 'vid3');folder.mkdir(exist_ok=True)
    j=dict(style=PROFILE,episode='vid3',reference_url='https://www.pixtastock.com/footage/42855815',
           chart_sha256=sha(motion.ART/'boards/ForexCash.mp4'),asset_id='PIXTA-42855815',rights='user_confirmed',footage=str(a.source.resolve()),source_sha256=sha(a.source),watermarked=wm)
    plan=folder/'episode.json';out=folder/'edit.mp4'
    if out.exists() and read(plan)!=j:raise ValueError('Use a new revision')
    write(plan,j)
    if not out.exists():render(plan,out)
    review=evaluate(out,plan);write(folder/'reference-review.json',review)
    print(review['status'],review['issues'],review['sha256'])

