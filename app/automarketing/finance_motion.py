"""Render and qualify V11 series motion revisions against the cut actually delivered."""
import argparse
import json
import re
import subprocess
from pathlib import Path
import numpy as np
from .reference_review import read, sha, write
from .v11_review import samples, delta

PROFILE = 'qtc-v11-finance-motion@1.1.0'
ROOT = Path(__file__).resolve().parents[2]
ART = ROOT/'output/finance-motion-11'
PACK = ROOT/'src/templates/qtc-finance-motion'
CHARTS = {'vid4':['Outlook','Growth','Loss','Valuation'], 'vid5':['Horizon','Thesis','Price']}
STOCK = {'vid4':[('14609097',1),('6773873',2)], 'vid5':[('7580270',5),('6780083',3)]}
PARENTS = {'vid4':'619fa0b0f66e1d1099934634646e1eb15745b30c8e5385a7598f542e84e0771f',
           'vid5':'d9f285624df4859073616bd3da7576f617abb1d95e7d87b51dc0ed294b142ffc'}
RECTS = {'chart':(32,208,606,424),'broll':(45,217,606,680)}
def ff(*args):
    subprocess.run(['ffmpeg','-nostdin','-v','error',*map(str,args)],check=True)

def make_plan(ep, valuation=False):
    parent = ROOT/'output'/f'{ep}-v11-flow'
    old=read(parent/'body/episode.json')
    # Stock provenance lives alongside the originally ingested licensed files.
    asset_dir=Path(next(s['asset']['path'] for s in old['scenes'] if s['kind']=='broll')).parent
    library=read(asset_dir.parent/'asset-manifest.json')
    if valuation and ep!='vid5':raise ValueError('Valuation model belongs to vid5')
    chart_names=['Horizon','ValuationRange','Price'] if valuation else CHARTS[ep]
    charts=iter(chart_names); clips=iter(STOCK[ep]); edits=[]
    for s in old['scenes']:
        item=dict(start=s['start'],end=s['end'])
        if s['kind']=='demo':
            name=next(charts); path=ART/'boards'/f'{name}.mp4'
            item.update(kind='chart',name=name,engine='HyperFrames' if name in ('Loss','Thesis','ValuationRange') else 'Remotion',keyword=s['title'],offset=0)
        else:
            name,offset=next(clips); source=library[name]; path=asset_dir/source['file']
            if sha(path)!=source['sha256']:raise ValueError('Source changed: '+name)
            item.update(kind='broll',name=name,offset=offset,keyword=s['keyword'],action=source['action'],url=source['source'],license=source['license'])
        item.update(path=str(path),sha256=sha(path));edits.append(item)
    movie=parent/'final/edit.mp4'
    if sha(movie)!=PARENTS[ep]:raise ValueError('Wrong parent')
    extra={'valuation_html_sha256':sha(PACK/'valuation.html')} if valuation else {}
    return dict(**extra,style=PROFILE,episode=ep,parent=str(movie),parent_sha256=sha(movie),renderer_sha256=sha(PACK/'charts.js'),edits=edits)

def render(plan,out):
    args=['-i',plan['parent']]; graph=[]; prev='0:v'
    for i,e in enumerate(plan['edits'],1):
        x,y,w,h=RECTS[e['kind']]; a,b=e['start'],e['end']
        args.extend(['-ss',str(e['offset']),'-i',e['path']])
        vf=f'fps=30,scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1'
        graph.extend([f'[{i}:v]{vf},trim=end_frame={b-a},setpts=PTS-STARTPTS+{a}/30/TB[v{i}]',
                      f"[{prev}][v{i}]overlay={x}:{y}:enable='between(n,{a},{b-1})':eof_action=pass[cut{i}]"])
        prev=f'cut{i}'
    temp=out.with_name('rendering.mp4')
    ff('-y',*args,'-filter_complex_threads','2','-filter_complex',';'.join(graph),'-map',f'[{prev}]','-map','0:a:0','-map','0:s?',
       '-c:v','libx264','-crf','16','-preset','veryfast','-threads','4','-c:a','copy','-c:s','copy','-metadata','comment=THC reference-review '+PROFILE,'-movflags','+faststart',temp)
    temp.replace(out)

def stream_digest(path,stream):
    return subprocess.check_output(['ffmpeg','-nostdin','-v','error','-i',str(path),'-map',stream,'-c','copy','-f','hash','-hash','sha256','-']).decode().strip()

def components(name):
    # Read the emitted SVG, not the requested components in the plan.
    if name=='ValuationRange':
        receipt=read(ART/'boards/ValuationRange.receipt.json')
        if receipt['source_html_sha256']!=sha(PACK/'valuation.html') or receipt['sha256']!=sha(ART/'boards/ValuationRange.mp4'):raise ValueError('Stale HyperFrames render')
        return set(re.findall(r'data-component="([^"]+)"',(PACK/'valuation.html').read_text(encoding='utf8')))
    js="require(process.argv[1]);const x=globalThis.financeCharts;console.log(x.chart(process.argv[2],x.scenes[process.argv[2]][0]-1));"
    svg=subprocess.check_output(['node','-e',js,str(PACK/'charts.js'),name]).decode('utf8')
    return set(re.findall(r'data-component="([^"]+)"',svg))

def evaluate(movie,plan):
    j=read(plan); ep=j['episode']; old=Path(j['parent'])
    if j!=make_plan(ep,valuation=bool(j.get('valuation_html_sha256'))):raise ValueError('Inputs, chart version, parent or episode plan changed')
    old_report=read(old.parent/'reference-review.json')
    rows=[]
    def check(key,ok,data):rows.append(dict(requirement=key,status='PASS' if ok else 'REWORK',evidence=data))
    check('inherited.v11_qualification',old_report['sha256']==PARENTS[ep] and old_report['status']=='PASS',old_report['sha256'])
    check('mix.original_packet_hash',stream_digest(movie,'0:a:0')==stream_digest(old,'0:a:0'),stream_digest(movie,'0:a:0'))
    check('captions.original_track',stream_digest(movie,'0:s:0')==stream_digest(old,'0:s:0'),stream_digest(movie,'0:s:0'))
    probe=lambda p: json.loads(subprocess.check_output(['ffprobe','-v','error','-select_streams','v:0','-show_entries','stream=width,height,nb_frames,avg_frame_rate','-of','json',str(p)]))['streams'][0]
    info=probe(movie);check('picture.frame_count_and_format',info==probe(old),info)
    n=int(info['nb_frames']); ids=set(); types=set(); engines=set()
    # Decode the complete video at reduced resolution. Outside the replacement window
    # every retained region must match its qualified parent throughout the episode.
    def full(path):
        return samples(path,0,n,[],90,160)
    original=full(old); current=full(movie)
    largest=0
    for f in range(n):
        d=np.abs(original[f]-current[f]); e=next((e for e in j['edits'] if e['start']<=f<e['end']),None)
        if e:
            x,y,w,h=RECTS[e['kind']];d[max(0,y//8-2):(y+h)//8+3,max(0,x//8-2):(x+w)//8+3]=0
        largest=max(largest,float(d.mean()))
    check('v11.intro.cta.hook.captions.avatar_all_frames',largest<2.5,round(largest,3))
    del current,original
    for e in j['edits']:
        x,y,w,h=RECTS[e['kind']]; length=e['end']-e['start']; name=e['name']
        src_filters=[f'scale={w}:{h}:force_original_aspect_ratio=increase',f'crop={w}:{h}']
        values=[]; frames=[]; shifts=[]
        for local in (4,length//3,length*2//3,length-5):
            actual=samples(movie,e['start']+local,1,[f'crop={w}:{h}:{x}:{y}:exact=1'])
            expected=samples(e['path'],30*e['offset']+local,1,src_filters)
            values.append(delta(actual,expected));frames.append(actual)
        check('encoded.'+name,max(values)<11,dict(errors=values,keyword=e['keyword']))
        if e['kind']=='chart':
            # Measure animation inside the plot; headline and subtitle motion do not count.
            for a,b in zip(frames,frames[1:]):shifts.append(round(float(np.abs(a[:,17:55]-b[:,17:55]).mean()),3))
            active=max(shifts)>1
            check('motion.'+name,active,shifts)
            if active and max(values)<11:
                ids.update(components(name));types.add(name);engines.add(e['engine'])
    check('demo.distinct_components',len(ids)>=7,sorted(ids))
    check('demo.distinct_charts',len(types)>=3,sorted(types))
    check('demo.both_renderers',engines=={'Remotion','HyperFrames'},sorted(engines))
    # Compare the bytes of all selected B-roll across both episodes, including renamed duplicates.
    broll=[e for name in STOCK for e in make_plan(name)['edits'] if e['kind']=='broll']
    fingerprints=[e['sha256'] for e in broll]
    check('broll.no_repeated_source_in_pair',len(fingerprints)==len(set(fingerprints)),
          [dict(source=e['name'],sha256=e['sha256'],keyword=e['keyword'],action=e['action']) for e in broll])
    check('demo.half_runtime',abs(sum(e['end']-e['start'] for e in j['edits'] if e['kind']=='chart')-n/2)<=.5,n)
    failed=[r['requirement'] for r in rows if r['status']=='REWORK']
    return dict(schema=1,profile=PROFILE,sha256=sha(movie),episode_sha256=sha(plan),checkpoints=rows,status='REWORK' if failed else 'PASS',
                issues=failed,scope='INTERNAL_REVIEW_ONLY',open_items=['Xem và nghe đúng bản tại 1×; duyệt mức phù hợp của B-roll, chart và lời.'])

def compare(movie,plan,out):
    j=read(plan)
    revision=j.get('presenter_revision')
    start=0 if revision else next(e['start'] for e in j['edits'] if e['kind']=='chart')/30
    previous=revision['source'] if revision else j['parent']
    ff('-ss',start,'-i',previous,'-ss',start,'-i',movie,'-t',5,'-filter_complex','[0:v]scale=288:512[a];[1:v]scale=288:512[b];[a][b]hstack[out]','-map','[out]','-map','1:a:0','-c:v','libx264','-preset','veryfast','-c:a','aac',out)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('episode',choices=CHARTS);p.add_argument('--valuation',action='store_true');a=p.parse_args()
    folder=ART/(a.episode+'-valuation' if a.valuation else a.episode);folder.mkdir(parents=True,exist_ok=True)
    plan=folder/'episode.json';out=folder/'edit.mp4'
    j=make_plan(a.episode,a.valuation)
    if out.exists() and read(plan)!=j:raise ValueError('New inputs require a new revision')
    write(plan,j)
    if not out.exists():render(j,out)
    report=evaluate(out,plan);write(folder/'reference-review.json',report)
    print(report['status'],report['issues'],report['sha256'])
    raise SystemExit(bool(report['issues']))

