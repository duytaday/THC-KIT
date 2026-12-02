"""Verify the footage, worksheet and delivery frames of an illustrated stock cutaway."""
import re
import unicodedata
from pathlib import Path
from PIL import Image
import numpy as np
from .reference_review import read, sha
from .v11_review import samples
from .v11_series_body import cues

def tokens(text):
    return set(re.findall(r'[a-z0-9]+',unicodedata.normalize('NFD',text.casefold().replace('đ','d')).encode('ascii','ignore').decode()))

def check_style(job, cuts, source, check, chart_frames):
    from .finance_motion import ROOT
    spec = read(ROOT/'src/templates/qtc-trading-study/episodes.json')[job['episode'].removeprefix('vid')]
    required = [item for item in spec['cuts'] if isinstance(item,dict) and item.get('role')=='trade-journal']
    stocks = [c['stock_sha256'] for c in cuts if c.get('stock_sha256')]
    check('style.broll.distinct_assets',len(stocks)==len(set(stocks)),stocks)
    check('style.broll.planned_windows',[(c['start'],c['end']) for c in cuts]==[
        (s['start'],s['end']) if isinstance(s,dict) else tuple(s[:2]) for s in spec['cuts']],len(cuts))
    for rule in required:
        matches = [c for c in cuts if c.get('role')=='trade-journal' and all(c.get(k)==v for k,v in rule.items())]
        relevant = [t for a,b,t in cues(source['srt']) if a<rule['end'] and b>rule['start']]
        speech = ' '.join(relevant).casefold()
        check('style.journal.matches_brief_and_speech',len(matches)==1 and rule['keyword'].casefold() in speech,
              {'frames':[rule['start'],rule['end']],'spoken':speech,'example':rule['example']})
        from xml.etree import ElementTree as ET
        data=rule['example']
        pnl=next((svg for mode,svg in zip(spec['scenes'],chart_frames) if mode[0]=='pnl'),'<svg/>')
        # The renderer inserts SVG into HTML, where a literal P&L label is valid.
        graph=ET.fromstring(re.sub(r'&(?!#\d+;|#x[\da-fA-F]+;|\w+;)', '&amp;', pnl))
        points=graph.findall(".//*[@data-component='closed-fill']/{*}circle")
        zero=graph.find(".//*[@data-component='break-even']/{*}line")
        wins,gain,losses,loss=(data[k] for k in ('wins','gain','losses','loss'))
        peak=wins*gain
        targets=[gain*i for i in range(1,wins+1)]+[peak-loss*i for i in range(1,losses+1)]
        observed=[]
        if zero is not None and points:
            y0=float(zero.get('y1'))
            scale=(y0-float(points[0].get('cy')))/gain
            if scale>0 and all(float(p.get('cx'))<float(q.get('cx')) for p,q in zip(points,points[1:])):
                observed=[round((y0-float(p.get('cy')))/scale,2) for p in points]
        labels=' '.join(graph.itertext())
        check('style.chart.ledger_reconciliation',observed==targets and f'+{peak} triệu' in labels
              and f'{targets[-1]} triệu'.replace('-','−') in labels,{'expected':targets,'observed':observed})

def verify_journal(movie,edit,check):
    from .trading_journal import frame
    a,b=edit['start'],edit['end']
    if sha(edit['path'])!=edit['sha256']:
        raise ValueError('Changed journal board')
    # The yuv420p overlay snaps its origin to the even chroma sample.
    from .finance_motion import RECTS
    x,y,w,h=RECTS['broll']
    rendered=samples(movie,a,b-a,[f'crop={w}:{h}:{x//2*2}:{y//2*2}:exact=1'],303,340)
    regions={'credit':(14,122,146,222),'debit':(155,122,288,222),'result':(16,253,279,318)}
    worst={k:0. for k in regions}
    for i,actual in enumerate(rendered):
        target=np.asarray(frame(edit['example'],i).resize((303,340),Image.Resampling.BOX),dtype=np.float32)
        for k,(x,y,r,s) in regions.items():
            expected=target[y:s,x:r]
            # Evaluate glyphs and rule strokes independently of flat card fill.
            edges=np.max(np.abs(np.diff(expected,axis=1)),axis=2)>28
            err=np.abs(actual[y:s,x:r-1]-expected[:,:-1]).mean(axis=2)
            worst[k]=max(worst[k],float(err[edges].mean()))
    for k,v in worst.items():
        check('style.journal.visible.'+k,v<30,round(v,3))

def verify(movie, edit, source, body, n, check, changed):
    a,b = edit['start'],edit['end']
    if not (143<=a<b<=body['cta_frames']['start'] and edit['offset']==0):
        raise ValueError('Cutaway outside body')
    changed[a:b,217//8-2:(217+680)//8+3,45//8-2:(45+606)//8+3] = 0
    if edit.get('role')=='trade-journal':
        verify_journal(movie,edit,check)
        return
    stock=Path(edit['stock'])
    manifest=read(stock.parent.parent/'asset-manifest.json')
    asset=next((v for v in manifest.values() if v['file']==stock.name),None)
    if not asset or sha(stock)!=asset['sha256'] or asset['sha256']!=edit['stock_sha256'] or asset['source']!=edit['source'] or asset['license']!=edit['license']:
        raise ValueError('Unrecognized or changed stock')
    path=Path(edit['path'])
    if sha(path)!=edit['sha256'] or sha(edit['layer'])!=edit['layer_sha256']:
        raise ValueError('Cutaway or analysis panel changed')
    name=edit['name']
    want=samples(path,0,b-a,[],96,96)
    got=samples(movie,a,b-a,['crop=606:680:45:217:exact=1'],96,96)
    error=float(np.abs(want-got).mean(axis=(1,2,3)).max())
    check('cutaway.encoded.'+name,error<11,round(error,3))
    # Compare the visible camera strip to the original clip at its declared source time.
    import subprocess
    raw=subprocess.check_output(['ffmpeg','-v','error','-ss',str(edit['stock_in']),'-i',str(stock),'-vf','fps=30,scale=606:344:force_original_aspect_ratio=increase,crop=606:344,crop=606:336:0:0:exact=1,scale=96:54:flags=area','-frames:v',str(b-a),'-an','-pix_fmt','rgb24','-f','rawvideo','-'])
    reference=np.frombuffer(raw,np.uint8).reshape(-1,54,96,3).astype(np.float32)
    visible=samples(movie,a,b-a,['crop=606:336:45:217:exact=1'],96,54)
    error=float(np.abs(reference-visible).mean(axis=(1,2,3)).max())
    check('cutaway.stock.'+name,error<11,{'error':round(error,3),'source':edit['source'],'keyword':edit['keyword']})
    caption=' '.join(t for lo,hi,t in cues(source['srt']) if lo<b+15 and hi>a-15)
    overlap=tokens(caption)&tokens(edit['keyword'])
    check('cutaway.speech.'+name,len(overlap)>=2,{'spoken':caption,'matched':sorted(overlap)})
    with Image.open(edit['layer']) as pic:
        panel=np.asarray(pic.convert('RGB').crop((0,346,606,680)).resize((96,54),Image.Resampling.BOX),dtype=np.float32)
    panel_error=float(np.abs(samples(movie,(a+b)//2,1,['crop=606:334:45:563:exact=1'],96,54)[0]-panel).mean())
    check('cutaway.worksheet.'+name,panel_error<11,round(panel_error,3))

