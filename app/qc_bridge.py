"""Adapt actual Cutroom recipes and human observations to the kit release hooks."""
import copy,json,os,shutil,sys
from pathlib import Path
TOOLS=Path(__file__).resolve().parents[1]/'talking-head-qc/tools'
sys.path.insert(0,str(TOOLS))
from qc_profile import prepare
from qc_hook import inspect_and_save,release_receipt,preflight
from qc_gates import sha

BUNDLED=Path(__file__).resolve().parents[1]/'third_party/ffmpeg-skill'
SKILL=Path(os.environ.get('CUTROOM_QC_SKILL',BUNDLED if BUNDLED.is_dir() else Path.home()/'.agents/skills/ffmpeg-skill'))
def write(p,data):p.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')

def prepare_export(folder,host,settings,plan):
    keep=plan.get('keep') or [[0,host['duration']]];clock=[];duration=0
    for a,b in keep:
        a,b=round(a*30)/30,round(b*30)/30;clock.append([a,b,duration]);duration+=b-a
    def mapped(a,b):
        for left,right,offset in clock:
            if left-.00001<=a<b<=right+.017:return [offset+a-left,offset+b-left]
        raise ValueError('A trim crosses a required visual span; reassign that insert before export')
    (folder/'brief.md').write_text('Cutroom recorded-presenter edit. Preserve narration and meaning. Apply the selected caption treatment and framing, show each assigned cutaway with readable results, and preserve any spoken CTA.\n\nSpoken script supplied by creator:\n'+settings['script'],encoding='utf-8')
    from engine.media import output_size
    width,height = output_size(plan.get('output_profile','9:16'))
    write(folder/'delivery.json',dict(platform='youtube',width=width,height=height,min_seconds=max(.01,duration-.05),max_seconds=duration+.05,caption_mode='burned_in_and_sidecar',language='vi',required_beats=['presenter']+[f'cutaway-{i}' for i,_ in enumerate(plan['proof'])]))
    beats=[dict(id='presenter' if i==0 else 'presenter-'+str(i),source=host['path'],source_start=a,source_end=b,output_start=o,output_end=o+b-a) for i,(a,b,o) in enumerate(clock)]
    for i,q in enumerate(plan['proof']):
        x,y=mapped(q['start'],q['end']);beats.append(dict(id=f'cutaway-{i}',source=q['file'],source_start=q['source_start'],source_end=q['source_start']+q['end']-q['start'],output_start=x,output_end=y))
    write(folder/'timeline.json',dict(expected_frames=round(duration*30),beats=beats,settings=copy.deepcopy(settings)))
    if plan.get('creator'):
        timeline=json.loads((folder/'timeline.json').read_text(encoding='utf-8'));timeline['speech_beats']=plan['creator']['beats'];timeline['source_edit_map']=plan['creator']['keep'];write(folder/'timeline.json',timeline)
        (folder/'creator-brief.md').write_text(plan['creator'].get('brief_text') or '\n'.join(f'{k}: {v}' for k,v in plan['creator']['brief'].items()),encoding='utf-8')
    from engine.enhance import events_for,sound_asset
    dependencies={Path(__file__).parent/'engine'/name for name in ('edit.py','media.py','enhance.py','cues.py','layouts.py','planner.py')}
    dependencies.add(Path(__file__).parent/'proof_assignments.py')
    dependencies.add(Path(__file__).parent/'fonts/DejaVuSans-Bold.ttf')
    if (folder/'finance-plan.json').exists():
        dependencies.update(Path(__file__).parent/name for name in ('finance_contract.py','finance_moments.py','finance_rules.py'))
    if plan.get('motion_specs'):
        dependencies.update(Path(__file__).parent/name for name in ('motion_specs.py','motion_render.py','motion_hooks.py','source_context.py'))
    if plan.get('finance_style2'):
        import finance_style2
        dependencies.update(Path(__file__).parent/name for name in
                            ('finance_style2.py','opening_motion.py','opening_motion_component.py'))
        dependencies.update(finance_style2.preset_files()/name for name in finance_style2.PACK_SHA256)
    dependencies.update(Path(q['file']) for q in plan['proof'])
    dependencies.update(Path(d['file']) for d in plan.get('style_dependencies',[]))
    # Runtime changes invalidate cached frames just like changed source code.
    dependencies.update(Path(p).resolve() for name in ('ffmpeg','ffprobe') if (p:=shutil.which(name)))
    if plan.get('branding'):dependencies.add(Path(plan['branding']['file']))
    if plan.get('brand_clip'):
        brand = plan['brand_clip']
        dependencies.add(Path(brand['file']))
        a, b = mapped(brand['source_start'], brand['source_end'])
        timeline = json.loads((folder/'timeline.json').read_text(encoding='utf-8'))
        timeline['branding_clip'] = dict(source=brand['file'], source_sha256=sha(brand['file']),
                                         source_range=[brand['media_start'], brand['media_start']+b-a],
                                         master_range=[a,b], audio='excluded')
        write(folder/'timeline.json',timeline)
    if plan.get('cover'):
        dependencies.add(Path(plan['cover']['file']))
        timeline = json.loads((folder/'timeline.json').read_text(encoding='utf-8'))
        timeline['cover'] = dict(plan['cover'], output_start=0, output_end=plan['cover']['frames']/30)
        write(folder/'timeline.json',timeline)
    for e in events_for(plan,clock):
        if not e['sound'].get('muted') and e['sound'].get('id'):dependencies.add(sound_asset(e['sound'])[0])
    if plan.get('music',{}).get('mode','off')!='off':dependencies.add(Path(plan['music'].get('path') or Path(__file__).parent/'music'/(plan['music'].get('track','calm')+'.wav')))
    write(folder/'render-project.json',dict(source=host['path'],source_sha256=sha(host['path']),plan=copy.deepcopy(plan),renderer=str(Path(__file__).parent/'engine/edit.py'),renderer_sha256=sha(Path(__file__).parent/'engine/edit.py'),dependencies=[dict(path=str(p),sha256=sha(p)) for p in sorted(dependencies)]))
    profile=prepare(folder,expected_frames=round(duration*30))
    profile['project_hashes']={'render-project.json':sha(folder/'render-project.json')}
    if (folder/'finance-plan.json').exists():
        profile['project_hashes']['finance-plan.json']=sha(folder/'finance-plan.json')
    profile['demonstrations']=[dict(id=f'cutaway-{i}',claim='Original/generated/reference explanatory illustration; not real product-action proof. Verify its correspondence to the spoken idea.' if q.get('artifact_kind') in ('process','list','generated_video','reference_excerpt') else q.get('visual_claim') or 'Creator-assigned demonstration must show target, action and readable result.',source_asset=q['file'],source_sha256=sha(q['file']),source_range=[q['source_start'],q['source_start']+q['end']-q['start']],master_range=mapped(q['start'],q['end'])) for i,q in enumerate(plan['proof']) if q.get('artifact_type')!='introduction']
    from proof_assignments import candidates,followups,key
    requirements=copy.deepcopy(plan.get('capture_requirements',[]))
    import re
    if re.search(r'\b(5|năm)\s+repo',settings['script'],re.I):
        from storyboard import REPOS
        profile['required_repository_count']=5
        mentions=[(re.search(r'(?<!\w)'+re.escape(repo)+r'(?!\w)',settings['script'],re.I),repo) for repo in REPOS]
        promised=[repo for match,repo in sorted([(m,r) for m,r in mentions if m is not None],key=lambda item:item[0].start())]
        promised += ['UNASSIGNED REPO '+str(i+1) for i in range(len(promised),5)]
        for repo in promised:
            if not any(key(r['subject'])==key(repo) for r in requirements):requirements.append(dict(id='promised-'+repo.replace(' ','-'),subject=repo,claim='Verify this named repository’s own promised demo.',intended_visual='Assign or capture this repository’s own relevant demonstration.'))
            for i,q in enumerate(candidates(plan['proof'],repo) or [None]):
                profile['demonstrations'].append(dict(id='promised-'+repo.replace(' ','-')+'-'+str(i),repo_name=repo,claim='Verify this named repository’s own promised demo; a generic animation is not product proof.',source_asset=q['file'] if q else '',source_sha256=sha(q['file']) if q else '0'*64,source_range=[q['source_start'],q['source_start']+q['end']-q['start']] if q else None,master_range=mapped(q['start'],q['end']) if q else [0,duration]))
    for q in plan['proof']:
        subject=q.get('demonstrates')
        if subject and candidates([q],subject) and not any(key(r['subject'])==key(subject) for r in requirements):
            requirements.append(dict(id='assigned-'+str(q.get('id') or len(requirements)),subject=subject,claim=q.get('visual_claim') or 'Review the explicitly assigned demonstration.',intended_visual='Review the supplied source against its declared visible claim.'))
    profile['proof_followups']=followups(requirements,plan['proof'])
    profile['gates']['B']['evidence_ids']=[d['id'] for d in profile['demonstrations']] or ['presenter_visuals']
    profile['evidence_ranges']={d['id']:d['master_range'] for d in profile['demonstrations']}
    fx=settings.get('insert_sound','none')
    if fx!='none':
        sounds=Path(__file__).parent/'sounds';peak=json.loads((sounds/'peaks.json').read_text())[fx]['peak_sample']/48000;stem=sounds/(fx+'.wav')
        profile['motion_cues']=[dict(id=f'insert-{i}',frame_locked=True,visual_frame=round(q['start']*30),stem_path=str(stem),stem_sha256=sha(stem),stem_master_offset_seconds=round(q['start']*30)/30-peak,window_seconds=.1) for i,q in enumerate(plan['proof'])]
    events=events_for(plan,clock)
    profile['motion_cues']=[]
    for e in events:
        sound=e['sound']
        if sound.get('muted') or not sound.get('id'):continue
        stem,marker,left,right=sound_asset(sound);offset=sound.get('offset_frames',0)
        profile['motion_cues'].append(dict(id=e['id'],frame_locked=True,visual_frame=e['master_frame'],stem_path=str(stem),stem_sha256=sha(stem),stem_master_offset_seconds=e['sample']/48000+offset/30-marker/48000,window_seconds=max(.12,abs(offset)/30+.12),expected_offset_frames=offset if sound.get('offset_reason') else 0,editorial_exception=sound.get('offset_reason',''),landmark='peak_abs'))
        if e['kind'] in ('contact','result'):
            onset=copy.deepcopy(profile['motion_cues'][-1]);onset.update(id=e['id']+':onset',landmark='onset_rel_0.01',retained_source_samples=[left,right]);profile['motion_cues'].append(onset)
    write(folder/'acceptance-profile.json',profile)

def verify_reproduction(folder,host,plan,render):
    """Actually run the unchanged recipe twice; never infer reproducibility."""
    project=json.loads((folder/'render-project.json').read_text(encoding='utf-8'))
    for item in project.get('dependencies',[]):
        if sha(item['path'])!=item['sha256']:raise ValueError('A render dependency changed during the job: '+item['path'])
    rerun=folder/'reopened';rerun.mkdir();shutil.copytree(folder/'fonts',rerun/'fonts')
    render(Path(host['path']),copy.deepcopy(plan),rerun)
    output=rerun/'edit.mp4'
    write(folder/'repeatability.json',dict(master_sha256=sha(folder/'edit.mp4'),project_sha256=sha(folder/'render-project.json'),rerender_path=str(output),rerender_sha256=sha(output)))


def verify_dependencies(folder):
    project=json.loads((folder/'render-project.json').read_text(encoding='utf-8'))
    if sha(project['source'])!=project['source_sha256']:raise ValueError('Source changed during render; the prior export was preserved')
    for item in project.get('dependencies',[]):
        if sha(item['path'])!=item['sha256']:raise ValueError('A render dependency changed during the job: '+item['path'])
    write(folder/'dependency-check.json',dict(project_sha256=sha(folder/'render-project.json'),dependencies_verified=True,
          second_render_requested=False,note='Exact master decode/QC still runs. Full recipe rerender is an explicit reproducibility test.'))

def check(folder):return inspect_and_save(folder,SKILL)

def frozen_review_profile(folder):
    """Fail before review state is written if the accepted technical bundle drifted."""
    report=json.loads((folder/'qc.json').read_text(encoding='utf-8'))
    bundle=report.get('bundle',{})
    for name in ('edit.mp4','captions.srt','acceptance-profile.json','render-project.json'):
        if bundle.get(name)!=sha(folder/name):
            raise ValueError('QC bundle changed. Run technical checks on the current export before approval.')
    profile=json.loads((folder/'acceptance-profile.json').read_text(encoding='utf-8'))
    from proof_assignments import frozen_followups
    for item in frozen_followups(profile):
        if item['status']=='UNASSIGNED' or item.get('id','').startswith(('auto-pickup-','series-pickup-')):
            raise ValueError('A required demonstration is missing from this export: '+item['subject'])
    return report,profile

def approve(folder,body):
    import review_attestation
    attestation=review_attestation.validate(folder,body)
    report,profile=frozen_review_profile(folder)
    verify_dependencies(folder)
    duration=report['duration_seconds']
    reviewer=str(body.get('reviewer','')).strip()
    if not reviewer:raise ValueError('Enter the name of the person who actually watched and listened.')
    notes=body.get('gate_notes',{})
    import re
    for k in 'ABCDEF':
        if not isinstance(notes.get(k),str) or len(notes[k].strip())<12 or not re.search(r'\b\d{1,2}:[0-5]\d\b',notes[k]):raise ValueError('Add a timestamp and what you verified for each of the six review gates.')
    review=json.loads((folder/'review-form.json').read_text(encoding='utf-8'))
    review.update(reviewer=dict(id=reviewer,runtime='Cutroom local human review · self-attested identity',can_watch=attestation['full_watch'],can_listen=attestation['full_listen']),viewing=dict(speed=attestation['speed'],width_px=attestation['width_px']),listening_speed=attestation['speed'],watched_ranges=attestation['watched_ranges'],listened_ranges=attestation['listened_ranges'],approved_by=reviewer,attestation=attestation)
    for k in 'ABCDEF':
        ids=profile['gates'][k].get('evidence_ids',[]) or ['export']
        review['gates'][k]=dict(status='PASS',evidence=[dict(id=id_,master_range=[0,duration],expected='Gate '+k+' acceptance goal',actual=notes[k],evidence='Explicit human observation entered in Cutroom') for id_ in ids])
    review['sync_observations']=body.get('sync_observations',[])
    review['cue_observations']=body.get('cue_observations',[])
    review['warning_dispositions']={w:notes['F'] for w in review.get('warning_dispositions',{})}
    # Review is an operator attestation, not inferred from player progress.
    history=folder/'review-history';history.mkdir(exist_ok=True)
    if (folder/'review.json').exists():shutil.copy2(folder/'review.json',history/(__import__('uuid').uuid4().hex+'.json'))
    write(folder/'review.json',review)
    result=check(folder)
    if not release_receipt(folder,result):raise ValueError('Review saved, but release remains '+result['status']+'. Inspect the QC details and complete missing evidence.')
    return result
