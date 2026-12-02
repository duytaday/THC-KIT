"""THC reference qualification. Decode the candidate and the pinned exemplar before human handoff."""
import hashlib
import json
import math
import re
import subprocess
from pathlib import Path

import numpy as np
from .autocheck_rules import issue

PROFILE='qtc-navy-ai-v6@1.7.0'
STAMP='THC reference-review '+PROFILE
PACK=Path(__file__).resolve().parents[1]/'navy_assets/qtc-navy-ai-v6-1.7.0'
PROOF='reference-review.json'
REQUIRED=('full_decode','frame_count','canvas','fps','audio_duration','final_loudness','true_peak','safe_layout','encoded_sfx','presenter_motion')
def read(p):return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def sha(p):
    with Path(p).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def write(path,value):
    from .store import atomic_json
    atomic_json(path,value)
def pixels(movie,start,seconds,roi,fps=8,w=128,h=88):
    x,y,width,height=roi
    vf=f'fps={fps},crop={width}:{height}:{x}:{y},scale={w}:{h}:flags=area'
    raw=subprocess.check_output(['ffmpeg','-nostdin','-v','error','-ss',str(start),'-i',str(movie),'-t',str(seconds),'-vf',vf,'-an','-pix_fmt','rgb24','-f','rawvideo','pipe:1'],timeout=100)
    frames=np.frombuffer(raw,np.uint8).reshape(-1,h,w,3)
    if len(frames)<max(1,math.floor(seconds*fps)-1):raise ValueError('Incomplete decoded reference window')
    return frames
def signature(frames):
    a=frames.astype('float32')
    gray=a.mean(axis=3);n,h,w=gray.shape
    patches=gray.reshape(n,h//8,8,w//8,8).std(axis=(2,4))
    diff=np.abs(a[1:]-a[:-1]).mean(axis=3)
    active=(diff>10).mean(axis=(1,2))>.025
    longest=run=0
    for moving in active:
        run=0 if moving else run+1
        longest=max(longest,run)
    return dict(texture=round(float((patches>14).mean()),3),movement=round(float(active.mean()),3),hold=longest/8)
def receipt_ink(frame,value,x,y,angle):
    """Read the rate glyphs in rectified receipt coordinates with an independent font mask."""
    from PIL import Image,ImageFont,ImageDraw
    canvas=Image.fromarray(frame)
    a=math.cos(angle);b=math.sin(angle)
    paper=canvas.transform((205,117),Image.Transform.AFFINE,(a,-b,x,b,a,y),Image.Resampling.BILINEAR)
    observed=np.array(paper)[42:101,7:198].mean(axis=2)<100
    mask=Image.new('L',(205,117));font=ImageFont.truetype(str(PACK.parent/'Inter-ExtraBold.ttf'),58)
    ImageDraw.Draw(mask).text((13,93),f'{value:g}'.replace('.',',')+'%',font=font,fill=255,anchor='ls')
    expected=np.array(mask)[42:101,7:198]>127
    return round(max(float((np.roll(expected,(dy,dx),(0,1))&observed).sum()/(expected|observed).sum()) for dx in (-1,0,1) for dy in (-1,0,1)),3)
def travel(movie,start,color,span):
    positions=[]
    for fraction in (.28,.8):
        f=start+round(fraction*span)
        region=pixels(movie,f/30,.04,[52,396,500,66],fps=30,w=500,h=66)[0].astype(int)
        ys,xs=np.where(np.abs(region-color).max(axis=2)<23)
        positions.append(float(np.median(xs)) if len(xs)>=500 else None)
    return positions
def encoded_cues(movie,cues,expected):
    """Identify each transduced sound in the decoded phone band at its expected landing."""
    def audio(path):
        return np.frombuffer(subprocess.check_output(['ffmpeg','-v','error','-i',str(path),'-map','0:a:0','-ac','1','-ar','48000','-f','f32le','pipe:1']),np.float32)
    def band(x):
        bins=np.fft.rfftfreq(len(x),1/48000)
        return np.fft.irfft(np.fft.rfft(x)*((bins>=350)&(bins<=5000)),n=len(x))
    root=PACK.parent/'qtc-navy-ai-v6-1.2.0/sfx'
    catalog={Path(x['file']).name:x for x in read(root/'library.json')}
    master=audio(movie);assets={};matches={}
    for key,frame in expected.items():
        name=cues.get(key,{}).get('sound')
        if name not in catalog:continue
        if name not in assets:
            path=root/name
            if sha(path)!=catalog[name]['wav_sha256']:raise ValueError('Changed licensed cue')
            x=audio(path);assets[name]=np.tanh(7*x/max(.00001,np.max(abs(x))))
        wave=assets[name];start=frame*1600-round(catalog[name]['peak_s']*48000)
        lo=max(0,start);hi=min(len(master),start+len(wave))
        if hi-lo<100:continue
        ref=band(wave[lo-start:hi-start]);encoded=band(master[lo:hi])
        matches[key]=round(float(np.dot(ref,encoded)/max(1e-12,np.linalg.norm(ref)*np.linalg.norm(encoded))),3)
    return matches
def windows(job):
    scenes=job['scenes']
    spread=next(s for s in scenes if s['props'].get('demo')=='spread')
    fx=next(s for s in scenes if s['props'].get('demo')=='services')
    a,b=spread['output_frames'];i=fx['output_frames'][0];_,buy,end=fx['props']['reveal']
    return [('spread',a/30,(b-a)/30,18.0,[55,320,610,610]),('fx',(i+buy)/30,(end-buy)/30,5.2,[70,350,575,510])]
def evaluate(movie,job_path,qc_path):
    movie=Path(movie);job_path=Path(job_path);qc_path=Path(qc_path)
    job=read(job_path);profile=read(PACK/'style.json');policy=read(PACK/'qualification.json')
    digest=sha(movie);qc=read(qc_path);ref=Path(job['reference_video'])
    issues=[];measure={}
    def check(ok,key,at,observed,fix,expected):
        if not ok:issues.append(issue('THC AutoEdit',key,at,observed,fix,expected))
    if sha(ref)!=profile['reference_sha256'] or job['reference']!=profile['reference_sha256']:raise ValueError('Wrong reference MP4')
    check(qc.get('style')==job.get('style')==PROFILE and qc['sha256']==digest and all(qc.get('checks',{}).get(k) is True for k in REQUIRED),'technical','full',qc.get('checks'),'Rerender and measure all required checks against these bytes.','Passed technical QC for this SHA')
    check(qc.get('coverage',{}).get('demo_frames')==(qc.get('frames',0)+1)//2,'coverage','full',qc.get('coverage'),'Restore planned demonstration coverage.','Half of output frames')
    safety=qc['safe_layout']
    check(safety['frames_checked']==qc['frames'] and not safety['missing_caption_centers'] and safety['max_bright_pixels_outside']==0 and safety['intro_frames_compared']==job['scenes'][0]['durationFrames'],'safe.caption','full',safety,'Reflow captions and keep face unobstructed.','Entire canvas checked')
    for name,start,duration,reference_at,ref_roi in windows(job):
        reference=signature(pixels(ref,reference_at,duration,ref_roi))
        current=signature(pixels(movie,start,duration,[52,320,500,355]))
        measure[name]=dict(reference=reference,candidate=current,at=start,reference_at=reference_at,seconds=duration)
        check(current['texture']>=reference['texture']*policy['texture_ratio'],name+'.material',start,current,'Use the licensed photographed object in the scene and enlarge its visible detail.',reference)
        check(abs(current['movement']-reference['movement'])<=policy['activity_delta'] and current['hold']<=reference['hold']+policy['max_extra_hold_seconds'],name+'.rhythm',start,current,'Retune entrances and holds to the matched V6 interval and replay the comparison.',reference)
    # Reserved footer of the intro. Only one small credit line is allowed below the face.
    intro=pixels(movie,2.8,.6,[52,806,500,49],fps=8,w=250,h=25)
    rows=((intro.min(axis=3)>105).sum(axis=2)>=4).sum(axis=1)
    # Separate area formerly occupied by a second hook/clock. Compare to source portrait.
    measure['intro_credit_rows']=int(rows.max())
    check(rows.max()<=policy['intro_rows'],'intro.density',2.8,int(rows.max()),'Remove the duplicate question and stacked identity lines.','One credit row')
    # Verify the fixed hook does not change as scene graphics switch.
    headers=[pixels(movie,t,.15,[55,91,490,88],fps=8,w=128,h=32)[0].astype(float) for t in (3,10,20,30,41,50,58) if t<qc['frames']/30]
    check(len(headers)>=2 and all(np.abs(x-headers[0]).mean()<4 for x in headers[1:]),'fixed.hook','full','decoded header samples','Restore the shared episode hook.','Stable title')
    # Validate word evidence independently of generated card labels.
    words=read(job['wordTranscript'])
    if words['sha256']!=job['source'] or sha(job['recording'])!=job['source'] or sha(job['transcript'])!=job['transcript_sha256']:raise ValueError('Source or transcript binding changed')
    tokens=[w for seg in words['segments'] for w in seg['words']]
    spread=next(s for s in job['scenes'] if s['props'].get('demo')=='spread')
    fx=next(s for s in job['scenes'] if s['props'].get('demo')=='services')
    for val,frame in zip(spread['props']['rates'],spread['props']['reveal'][:2],strict=True):
        t=(spread['output_frames'][0]+frame)/30
        matched=False
        for i,w in enumerate(tokens):
            if abs(t-w['start'])>2/30:continue
            raw=w['word'].strip().rstrip('.,;')
            number=re.fullmatch(r'(\d+(?:[.,]\d+)?)(%)?',raw)
            if number and float(number[1].replace(',','.'))==val:
                matched=bool(number[2] or (i+1<len(tokens) and tokens[i+1]['word'].strip().rstrip('.,;')=='%'))
                if matched:break
        check(matched,'spoken.rate',t,val,'Bind each rate to its numeric word and percent unit.','Matching number within two frames')
    buy=fx['props']['reveal'][1];end=fx['props']['reveal'][2]
    fx_t=(fx['output_frames'][0]+buy)/30
    phrase=' '.join(w['word'].lower() for w in tokens if abs(w['start']-fx_t)<.65)
    check('ngoại hối' in phrase,'spoken.fx',fx_t,phrase,'Use the FX handoff at the actual FX phrase.','ngoại hối')
    result_at=(spread['output_frames'][0]+spread['props']['reveal'][2]+22)/30
    frame=pixels(movie,result_at,.04,[52,320,500,355],fps=30,w=500,h=355)[0]
    for idx,(x,y,angle) in enumerate([(31,50,-.045),(257,67,.035)]):
        val=spread['props']['rates'][idx];score=receipt_ink(frame,val,x,y,angle)
        measure['receipt_'+str(idx)]=score
        check(score>=.72,'picture.rate',result_at,score,'Restore the spoken rate on its receipt and hold both figures through the result.',str(val)+'% visible')
    pivot=min(40,round((end-buy)*.46));span=min(26,pivot-5);absolute=fx['output_frames'][0]+buy
    for name,offset,col,sign in [('buy',0,(236,226,184),1),('sell',pivot,(178,198,173),-1)]:
        positions=travel(movie,absolute+offset,col,span);measure['note_'+name]=positions
        check(None not in positions and sign*(positions[1]-positions[0])>100,'picture.fx.'+name,(absolute+offset)/30,positions,'Move the photographed-scene banknote between the two physical trays.','Visible note travels in the specified direction')
    expected={s['id']+'.'+str(i+1):s['output_frames'][0]+f for s in [spread,fx] for i,f in enumerate(s['props']['reveal'])}
    expected[fx['id']+'.sell']=fx['output_frames'][0]+buy+min(40,round((end-buy)*.46))
    intro_id=job['scenes'][0]['id'];cta=job['scenes'][-1]
    expected.update({intro_id+'.1':11,cta['id']+'.1':cta['output_frames'][0]+profile['motion']['commentFrame'],cta['id']+'.2':cta['output_frames'][0]+profile['motion']['followFrame']})
    cues={c['id']:c for c in qc.get('sfx',[])}
    measure['encoded_cue_matches']=encoded_cues(movie,cues,expected)
    for key,frame in expected.items():
        c=cues.get(key,{})
        ok=(measure['encoded_cue_matches'].get(key,0)>=policy['direct_phone_match'] and c.get('frame')==frame and c.get('encoded_correlation',0)>=policy['cue_correlation'] and c.get('phone_dbfs',-999)>=policy['phone_min_dbfs'] and c.get('effect_dbfs',-999)>=policy['fx_min_dbfs'])
        if c.get('dialogue_dbfs',-100)>-32:
            ok=ok and policy['min_relative_db']<=c.get('relative_db',999)<=policy['max_relative_db']
        check(ok,'sfx.'+key,frame/30,c,'Align and rebalance the cue against voice in the encoded mix.','Audible on phone, matched to action, voice clear')
    return dict(schema=1,profile=PROFILE,sha256=digest,reference_sha256=sha(ref),rules_sha256=sha(PACK/'qualification.json'),evaluator_sha256=sha(__file__),episode_sha256=sha(job_path),qc_sha256=sha(qc_path),measurements=measure,issues=issues,status='REWORK' if issues else 'PASS')
def handoff(movie):
    movie=Path(movie);out=movie.parent;receipt=read(out/PROOF)
    actual=evaluate(movie,out/'episode.json',out/'qc.json')
    if receipt!=actual or actual['status']!='PASS':raise ValueError('Reference AutoCheck requires a current PASS for these exact bytes')

