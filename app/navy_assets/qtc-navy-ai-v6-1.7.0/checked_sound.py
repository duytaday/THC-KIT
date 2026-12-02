from pathlib import Path
import json, math, subprocess, wave
import numpy as np
from engine import media

ROOT=Path(__file__).resolve().parent.parent/'qtc-navy-ai-v6-1.2.0/sfx'
def decode(path):
    data=subprocess.check_output(['ffmpeg','-v','error','-i',str(path),'-map','0:a:0','-ac','1','-ar','48000','-f','f32le','pipe:1'])
    return np.frombuffer(data,dtype='<f4')

def rms(a):
    return float(np.sqrt(np.mean(a*a)))

def build_stem(timeline,folder):
    catalog={Path(e['file']).stem:e for e in json.loads((ROOT/'library.json').read_text(encoding='utf-8-sig'))}
    voice=decode(folder/'voice.wav')
    bed=np.zeros(timeline['frames']*1600,dtype='float32')
    records=[]
    for e in timeline['events']:
        entry=catalog[e['cue']]
        path=ROOT/Path(entry['file']).name
        if media.sha(path)!=entry['wav_sha256']: raise ValueError('Changed SFX asset: '+path.name)
        wavelet=decode(path)
        # Soften very short sample spikes before setting the level. The body of a
        # switch or coin stays audible on a small speaker under programme gain.
        wavelet=np.tanh(7*wavelet/max(.00001,np.max(abs(wavelet))))
        peak=e['output_frame']*1600
        start=peak-round(entry['peak_s']*48000)
        lo=max(0,start); hi=min(len(bed),start+len(wavelet))
        snd=wavelet[lo-start:hi-start]
        speech=rms(voice[max(0,peak-2400):peak+4800])
        # A local RMS target leaves room for speech; peak caps keep quiet gaps quiet.
        target=max(.047,min(.095,speech*.58))
        gain=min(target/max(.00001,rms(snd)),10**(e['peak_dbfs']/20)/max(abs(snd)))
        gain*=10**(max(-9,min(6,e.get('adjust_db',0)))/20)
        bed[lo:hi]+=snd*gain
        records.append(dict(id=e['id'],frame=e['output_frame'],sound=path.name,start=lo,end=hi,peak_dbfs=e['peak_dbfs'],gain=float(gain)))
    if np.max(np.abs(bed))>=1: raise ValueError('Clipped SFX stem')
    with wave.open(str(folder/'cues.wav'),'wb') as dest:
        dest.setparams((1,2,48000,len(bed),'NONE','not compressed'))
        dest.writeframes(np.round(32767*bed).astype('<i2').tobytes())
    return records

def verify_encode(path,voice,fx,records):
    # Remove the correlated dialogue from the actual AAC, then look for each known cue waveform.
    actual=decode(path)
    checks=[]
    for r in records:
        a,b=r['start'],r['end']
        v=voice[a:b].astype('float64'); s=fx[a:b].astype('float64'); y=actual[a:b].astype('float64')
        if len(v)!=len(y) or len(v)!=len(s): raise ValueError('Truncated cue window')
        norm=max(1e-12,np.dot(v,v))
        sr=s-v*(np.dot(v,s)/norm); yr=y-v*(np.dot(v,y)/norm)
        strength=np.dot(sr,yr)/max(1e-12,np.dot(sr,sr))
        corr=np.dot(sr,yr)/max(1e-12,np.linalg.norm(sr)*np.linalg.norm(yr))
        effect=rms(s)*max(0,strength)
        speech=rms(v)*max(0,np.dot(v,y-strength*s)/norm)
        freq=np.fft.rfftfreq(len(s),1/48000)
        spectrum=np.fft.rfft(s*max(0,strength))
        phone=rms(np.fft.irfft(spectrum*((freq>=350)&(freq<=5000)),n=len(s)))
        checks.append(dict(**r,phone_dbfs=round(20*math.log10(max(phone,1e-10)),1),dialogue_dbfs=round(20*math.log10(max(speech,1e-10)),1),relative_db=round(20*math.log10(max(effect,1e-10)/max(speech,1e-10)),1),encoded_correlation=round(float(corr),3),effect_dbfs=round(20*math.log10(max(1e-10,rms(s)*max(0,strength))),1)))
    return checks
