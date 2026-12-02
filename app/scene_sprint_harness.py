
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from types import SimpleNamespace
from urllib.parse import urlsplit

from feature_harness import LocalClient, SCRIPT
from engine import media

p=argparse.ArgumentParser()
p.add_argument('--out',type=Path,required=True)
p.add_argument('--source',type=Path,required=True)
p.add_argument('--app',type=Path,default=Path(__file__).resolve().parent)
p.add_argument('--codex',type=Path)
args=p.parse_args()
out=args.out.resolve()
out.mkdir(parents=True)
app=args.app.resolve()
work=out/'workspace'
entry=[sys.executable,'-B','-X','utf8',str(app/'cli.py')]
report={'mode':'synthetic_fixture','cases':{}}
started=None

def record(key,**evidence):
    report['cases'][key]=dict(status='PASS',**evidence)
    (out/'report.json').write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')

def start():
    global started
    session=work/'session.url'
    previous=session.read_text(encoding='utf-8') if session.exists() else None
    started=subprocess.Popen([sys.executable,'-B','-X','utf8',str(app/'app.py'),
                              '--data',str(work),'--no-browser','--port','0'],cwd=app)
    deadline=time.monotonic()+20
    while time.monotonic()<deadline:
        try:
            url=session.read_text(encoding='utf8')
            if url!=previous:
                api=LocalClient(SimpleNamespace(host=urlsplit(url.strip()).netloc,secret=''))
                api.key=api.request('/api/state')['key']
                return api
        except OSError:
            pass
        time.sleep(.1)
    raise AssertionError('Service did not start')

def pilot(action,body,**kw):
    return api.request('/api/mvp',dict(action=action,request=body),**kw)

def cli(action,body):
    saved=out/f'{action}-{body.get("request_id","read")}.json'
    saved.write_text(json.dumps(body),encoding='utf-8')
    run=subprocess.run([*entry,'pilot',action,'--workspace',str(work),'--recording',rid,'--command',str(saved)],
                       capture_output=True,encoding='utf8',timeout=30,check=True)
    return json.loads(run.stdout)

def wait_job(ack, *, until_partial=False):
    deadline=time.monotonic()+120
    while time.monotonic()<deadline:
        item=pilot('status',dict(recording=rid,job=ack['job_id']))
        if until_partial and len(item['outputs'])==1 and item['status']=='Rendering':
            return item
        if not until_partial and item['status']=='COMPLETED':
            return item
        if item['status'] in ('Failed','Interrupted','Needs input'):
            raise AssertionError(item)
        time.sleep(.08 if until_partial else .2)
    raise AssertionError(item)

def absolute(export):
    return work/'exports'/export['id']/'edit.mp4'

def pcm(export):
    data=subprocess.run(['ffmpeg','-v','error','-i',str(absolute(export)),
                         '-map','0:a:0','-f','s16le','-'],capture_output=True,check=True).stdout
    return hashlib.sha256(data).hexdigest()

try:
    api=start()
    rid=api.upload(args.source.resolve(),'Sprint.mp4')['id']
    linked=api.request('/api/scripts',{'ids':[rid],'scripts':[{'name':'Sprint.srt','text':SCRIPT}]})
    assert linked['matched']==1,linked
    rev=api.request('/api/state')['jobs'][rid]['revision']
    submit=dict(recording=rid,revision=rev,profile='both',request_id='sprint-r1-restart')
    ack=pilot('submit',submit)
    partial=wait_job(ack,until_partial=True)
    crashed_pid=started.pid
    started.kill()
    started.wait(timeout=10)
    api=start()
    done=wait_job(ack)
    assert done['attempt']==2 and len(done['outputs'])==2
    old=partial['outputs'][0]
    assert old in done['outputs'] and media.sha(absolute(old))==old['sha256']
    assert pilot('submit',submit)['replayed']
    record('service_kill_after_first_profile',first_pid=crashed_pid,restarted_pid=started.pid,
           preserved=old,recovered=done,attempt=done['attempt'])

    anchor=dict(export=old['id'],sha256=old['sha256'],at=.528)
    roi=next(x['region'] for x in api.request('/api/annotations/regions',anchor)['regions'] if x['kind']=='caption')
    pin=api.request('/api/annotations/save',{**anchor,'region':roi,'region_origin':'layout',
        'kind':'caption','goal':'readability','domain':'finance','text':'Sửa thành Bấm nút lưu.'})
    patch=dict(recording=rid,export=old['id'],sha256=old['sha256'],frame=pin['frame'],annotation=pin['id'],
               decision=dict(action='caption',cue=0,text='Bấm nút lưu.'),request_id='sprint-r2-caption')
    proposal=cli('scene-preview',{k:v for k,v in patch.items() if k!='request_id'})
    assert proposal['source_frame']==pin['frame'] and proposal['region']==roi
    patch['preview_sha256'] = proposal['preview_sha256']
    assert len(patch['preview_sha256']) == 64
    changed = {**patch, 'decision': {**patch['decision'], 'text': 'Bấm nút khác.'}}
    before_rejected = api.request('/api/state')
    pilot('scene-apply', changed, expected=409)
    after_rejected = api.request('/api/state')
    assert after_rejected['jobs'][rid]['revision'] == before_rejected['jobs'][rid]['revision']
    assert after_rejected['exports'] == before_rejected['exports']
    other={**patch,'frame':52}
    pilot('scene-apply',other,expected=409)
    with ThreadPoolExecutor(2) as pool:
        one=pool.submit(cli,'scene-apply',patch)
        two=pool.submit(pilot,'scene-apply',patch)
        results=[one.result(),two.result()]
    assert {r['replayed'] for r in results}=={True,False}
    assert results[0]['job_id']==results[1]['job_id'] and results[0]['source_frame']==pin['frame']
    revised=wait_job(results[0])
    assert all(item['preview_sha256'] == patch['preview_sha256'] for item in (*results, revised))
    after=revised['outputs'][0]
    assert after['id']==revised['artifacts']['9:16']
    assert after['revision']==old['revision']+1 and after['sha256']!=old['sha256']
    assert cli('scene-apply',{**patch,'request_id':'sprint-r2-alias'})['job_id']==revised['job_id']
    pilot('scene-apply', {**patch, 'request_id': 'sprint-r2-unrelated-preview',
                          'preview_sha256': '0' * 64}, expected=409)
    pilot('scene-apply',{**patch,'decision':{**patch['decision'],'text':'Bấm nút khác.'}},expected=409)
    pilot('scene-apply',{**patch,'request_id':'sprint-r2-stale','decision':{**patch['decision'],'text':'Sai cut.'}},expected=409)
    assert 'Bấm nút lưu.' in api.request(f"/exports/{after['id']}/srt").decode()
    assert media.sha(absolute(old))==old['sha256']
    assert pcm(old)==pcm(after)
    record('caption_patch_and_retry',target=proposal,before=old,after=after,job=revised,
           identical_decoded_pcm=pcm(after),concurrent_ack_count=1,
           changed_patch_rejected_before_write=True, wrong_preview_on_replay_rejected=True)
    mark=api.request('/api/annotations/save',dict(export=after['id'],sha256=after['sha256'],at=1.2,
         region=dict(x=.2,y=.25,w=.28,h=.22),region_origin='drag',kind='other',goal='clarity',
         domain='finance',text='Viền cyan quanh chi tiết.'))
    visual=dict(recording=rid,export=after['id'],sha256=after['sha256'],frame=mark['frame'],annotation=mark['id'],
                decision=dict(action='region_emphasis',text='cyan'),request_id='sprint-r3-cyan')
    result=pilot('scene-preview',{k:v for k,v in visual.items() if k!='request_id'})
    assert result['region']==mark['region']
    visual['preview_sha256'] = result['preview_sha256']
    if args.codex:
        options=['-c','mcp_servers.thc_mvp.command='+json.dumps(sys.executable),
                 '-c','mcp_servers.thc_mvp.args='+json.dumps([*entry[1:],'mcp','serve','--workspace',str(work),
                         '--recording',rid]),
                 '-c','mcp_servers.thc_mvp.enabled_tools=["thc_scene_apply_v1"]',
                 '-c','mcp_servers.thc_mvp.tools.thc_scene_apply_v1.approval_mode="approve"']
        prompt='Call thc_mvp.thc_scene_apply_v1 exactly once with these arguments, then report job_id. Synthetic fixture. Do not use other tools.\n'+json.dumps(visual)
        run=subprocess.run([str(args.codex),*options,'exec','--ephemeral','--skip-git-repo-check','--json',
                            '--sandbox','read-only','--model','gpt-6.2-sol',prompt],
                           cwd=out,capture_output=True,timeout=90)
        (out/'codex.jsonl').write_bytes(run.stdout)
        (out/'codex.stderr.log').write_bytes(run.stderr)
        calls=[event['item'] for event in map(json.loads,run.stdout.splitlines())
               if event.get('type')=='item.completed' and event.get('item',{}).get('type')=='mcp_tool_call']
        assert run.returncode==0 and len(calls)==1 and calls[0]['status']=='completed',calls
        render=pilot('scene-apply',visual)
        assert render['replayed']
    else:
        render=pilot('scene-apply',visual)
    final=wait_job(render)['outputs'][0]
    assert final['sha256']!=after['sha256'] and pcm(after)==pcm(final)
    frames={}
    for version in (after,final):
        hashes=[]
        for frame in (5,40,85):
            png=out/f"{version['id']}-{frame}.png"
            media.ff('-i',absolute(version),'-vf',f'select=eq(n\\,{frame})','-frames:v','1',png)
            hashes.append(media.sha(png))
        frames[version['id']]=hashes
    a,b=frames.values()
    # Independently encoded frames outside the selected region can differ in compression.
    assert a[1]!=b[1]
    zipinfo=api.request('/api/posting/save',dict(export=final['id'],sha256=final['sha256'],
                                                at=.5,caption='Test sandbox'))
    import zipfile,io
    zipped=api.request(f"/posting/{final['id']}/{zipinfo['id']}/posting.zip")
    with zipfile.ZipFile(io.BytesIO(zipped)) as z:
        mp4=next(n for n in z.namelist() if n.endswith('.mp4'))
        assert hashlib.sha256(z.read(mp4)).hexdigest()==final['sha256']
        names=z.namelist()
    record('visual_and_package',real_codex=bool(args.codex),target=result,before=after,after=final,
           decoded_pcm_sha256=pcm(final),frames=frames,posting_files=names)
finally:
    if started is not None and started.poll() is None:
        try:
            api.request('/api/quit',{})
            started.wait(timeout=20)
        finally:
            if started.poll() is None:
                started.kill()
                started.wait(timeout=10)

