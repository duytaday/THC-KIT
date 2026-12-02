"""Deterministic headless batch service over the existing Workspace/renderer/QC."""
import copy,contextlib,json,os,re,shutil,sys,time,uuid
from pathlib import Path
from engine import media
from assignments import match_scripts,stem
from revisions import Conflict,digest
import finance_style2
import series_library as lib,series_studio as studio

VERSION='headless-1'
VIDEO={'.mp4','.mov','.mkv','.m4v','.webm'}
ACTIONS={'export_video':('xuất video','xuất file','export video','export file','render video'),
         'add_subtitles':('phụ đề','subtitle','caption'), 'save':('lưu thay đổi','save changes','bấm save'),
         'open_file':('mở file','open file')}

def load(path):return json.loads(Path(path).read_text(encoding='utf-8-sig'))
def absolute(value,base):
    p=Path(value).expanduser();return p.resolve() if p.is_absolute() else (Path(base)/p).resolve()
def write(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True);temp=path.with_suffix(path.suffix+'.tmp');temp.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf8');os.replace(temp,path)
def is_under(path,parent):
    try:Path(path).resolve().relative_to(Path(parent).resolve());return True
    except ValueError:return False

def scan(directory,excluded=()):
    root=Path(directory).resolve(strict=True);files=[];skipped=[]
    for here,dirs,names in os.walk(root,followlinks=False):
        kept=[]
        for name in dirs:
            p=Path(here)/name
            if name in ('.git','.codex','node_modules','exports','outputs','cache','series-cache') or p.is_symlink() or (hasattr(p,'is_junction') and p.is_junction()) or any(is_under(p,e) for e in excluded):skipped.append(str(p))
            elif is_under(p,root):kept.append(name)
        dirs[:]=kept
        for name in names:
            p=Path(here)/name
            if p.suffix.casefold() in VIDEO and not p.is_symlink() and not any(is_under(p,e) for e in excluded):files.append(p.resolve())
    return sorted(files,key=lambda p:str(p).casefold()),skipped

def component_catalog(value):
    if not value:return []
    p=Path(value).resolve();file=p/'catalog.json' if p.is_dir() else p
    if not file.exists():return []
    doc=load(file);rows=doc if isinstance(doc,list) else doc.get('components',[]);result=[]
    for row in rows:
        r=copy.deepcopy(row)
        if not isinstance(r,dict) or not isinstance(r.get('id'),str):raise ValueError('Each component needs an ID')
        if r.get('file'):r['file']=str(absolute(r['file'],file.parent))
        r['catalog_file']=str(file);result.append(r)
    if len({r['id'] for r in result})!=len(result):raise ValueError('Component IDs must be unique')
    return result

def style_config(request,ws=None):
    selected=request.get('preset') or request.get('template')
    if not selected:raise ValueError('Choose --preset or --template')
    path=Path(selected)
    if path.is_file():
        doc=load(path);p=doc.get('params',doc.get('defaults',{}));kind='template' if request.get('template') else 'preset'
        if doc.get('format') in ('thc-reverse-style-candidate/1','thc-quality-contract/1'):
            raise ValueError('Use the associated preset settings to render a preview; a candidate or quality contract is not a preset.')
        signature = media.sha(path)
        bundled_finance = signature == finance_style2.PACK_SHA256["finance-style-2.json"]
        workflow = finance_style2.KEY if bundled_finance or doc.get('format') == 'thc-finance-demo-safe/2' else doc.get('workflow')
        lib.require_preset_runtime(workflow)
        p=lib.params(p);locks=doc.get('locked_fields',list(p))
        if not isinstance(locks,list) or any(not isinstance(k,str) or k not in lib.DEFAULT for k in locks):raise ValueError('locked_fields must name supported preset properties')
        if type(doc.get('version',1)) is not int or doc.get('version',1)<1:raise ValueError('Preset version must be a positive integer')
        return dict(name=doc.get('name',path.stem),version=doc.get('version',1),params=p,sha256=signature,file=str(path.resolve()),kind=kind,
                                  workflow=workflow,bundled_finance=bundled_finance,
                                  creator=doc.get('creator','local-creator'),series=doc.get('series','headless'),template=doc.get('template'),reference_moments=doc.get('moments',[]),
                                  locked_fields=locks,model_requested=doc.get('model','rules'),approval='Imported settings; no new human approval inferred')
    if ws:
        styles=lib.migrate(ws)['styles']
        matches=([styles[selected]] if selected in styles else
                 [s for s in styles.values() if s['versions'] and s['name'].casefold()==str(selected).casefold()])
        if len(matches)==1 and matches[0]['versions']:
            s=matches[0];v=max(s['versions'],key=lambda item:item['version']);_,p=lib.preset(ws,s['id'],v['version'])
            return dict(name=s['name'],version=v['version'],params=p,sha256=v['sha256'],kind='workspace_preset',style=s['id'],creator=s['creator'],series=s['series'],locked_fields=v['locked_fields'],workflow=v.get('workflow'))
    raise ValueError('Preset/template file or unique saved preset name not found: '+str(selected))

def discovered_episode_id(path):
    path = Path(path).resolve()
    return f"{path.stem}-{digest(str(path))[:8]}"


def recording_mappings(ws, collection, *, writable=False):
    if ws is None:
        return {}
    if not collection:
        return ws.data.setdefault('auto_mappings', {}) if writable else ws.data.get('auto_mappings', {})
    projects = ws.data.setdefault('auto_project_mappings', {}) if writable else ws.data.get('auto_project_mappings', {})
    return projects.setdefault(collection, {}) if writable else projects.get(collection, {})


def known_discovered_sources(ws, mappings):
    known = {}
    for path, binding in mappings.items():
        job = ws.data['jobs'].get(binding.get('job'), {})
        episode = job.get('auto_episode_id')
        if not episode or job.get('archived'):
            continue
        if binding.get('discovered', episode == discovered_episode_id(path)):
            known.setdefault(binding['source_sha256'], {})[episode] = binding
    return known


def collapse_recording_copies(rows, retained_ids):
    groups, skipped = {}, []
    for row in rows:
        source = row.get('source_sha256') or row['input_path']
        groups.setdefault(source, []).append(row)
    selected = []
    for copies in groups.values():
        already_queued = [row for row in copies if row['id'] in retained_ids]
        if len(already_queued) > 1:
            # An older batch can already own separate jobs for these copies.
            selected.extend(already_queued)
            continue
        # A named script attached to any copy is preferred to an ASR fallback.
        canonical = already_queued[0] if already_queued else min(
            copies, key=lambda row: (bool(row['issues']), not row.get('script_path')))
        scripts = {row['script_sha256'] for row in copies if row.get('script_sha256')}
        if len(scripts) > 1:
            canonical['issues'].append(
                'Exact copies match different scripts. Declare each intended episode in the manifest.'
            )
        canonical_ids = {row.get('previous_episode') for row in copies} - {None}
        if not already_queued and len(canonical_ids) == 1:
            canonical['id'] = next(iter(canonical_ids))
        selected.append(canonical)
        skipped.extend(dict(path=row['input_path'], retained_path=canonical['input_path'],
                            episode_id=canonical['id'], sha256=row.get('source_sha256'))
                       for row in copies if row is not canonical)
    return selected, skipped


def plan(request,ws=None,*,retained_ids=()):
    inputs=Path(request['inputs']).resolve(strict=True);out=Path(request['out']).resolve();workspace=Path(request['workspace']).resolve()
    if inputs==out or is_under(inputs,out):raise ValueError('Outputs must be a distinct directory, not an ancestor of inputs')
    excluded=[out,workspace]
    if request.get('components') and Path(request['components']).is_dir():excluded.append(Path(request['components']).resolve())
    if ws:
        excluded += [Path(r['request']['out']) for r in ws.data.get('auto_runs',{}).values()]
    recordings,skipped=scan(inputs,excluded);components=component_catalog(request.get('components'))
    component_paths={str(Path(c['file']).resolve()) for c in components if c.get('file')}
    recordings=[p for p in recordings if str(p) not in component_paths]
    manifest=Path(request['manifest']) if request.get('manifest') else inputs/'thc-manifest.json'
    declared=[]
    if manifest.is_file():
        doc=load(manifest)
        for e in doc.get('episodes',[]):
            e=copy.deepcopy(e)
            if not e.get('recording'):raise ValueError('Episode manifest needs recording path')
            e['recording']=str(absolute(e['recording'],manifest.parent))
            if e.get('script'):e['script']=str(absolute(e['script'],manifest.parent))
            e['mapping_basis']='creator_manifest';declared.append(e)
        if doc.get('components'):
            # Inline component paths use this manifest's directory, independently of caller CWD.
            for c in doc['components']:
                c=copy.deepcopy(c)
                if c.get('file'):c['file']=str(absolute(c['file'],manifest.parent))
                c['catalog_file']=str(manifest);components.append(c)
    if ws:
        for c in ws.data.get('personal_components',{}).values():
            c=copy.deepcopy(c);a=ws.data['assets'].get(c.get('asset'))
            if a:c.update(file=a['path'],rights=a.get('series_rights',{}),pinned=c['id'] in ws.data.get('selected_components',[]));components.append(c)
    duplicates={c['id'] for c in components if sum(x['id']==c['id'] for x in components)>1}
    for c in components:
        if c['id'] in duplicates:c['index_issue']='Duplicate component ID; clarify which source/version is intended'
    episodes=declared or [dict(recording=str(p),id=discovered_episode_id(p),mapping_basis='unique_filename',
                               discovered=True) for p in recordings]
    ids=[str(e.get('id') or Path(e['recording']).stem) for e in episodes]
    if len(set(ids))!=len(ids):raise ValueError('Episode IDs must be unique; duplicate filenames need distinct manifest IDs')
    scripts=[]
    if request.get('scripts'):
        directory=Path(request['scripts']);paths=[directory] if directory.is_file() else sorted(p for p in directory.rglob('*') if p.suffix.casefold() in ('.srt','.txt') and p.is_file() and not p.is_symlink())
        scripts=[dict(name=p.name,text=p.read_text(encoding='utf-8-sig'),path=str(p.resolve())) for p in paths]
    pseudo={key:dict(id=key) for key in ids};assets={key:dict(name=Path(e['recording']).name) for key,e in zip(ids,episodes)}
    assigned,ambiguous=match_scripts(pseudo,assets,ids,scripts) if scripts else ([],[]);matched=dict(assigned)
    config=style_config(request,ws);rows=[]
    collection = str(request.get('collection') or '').strip()[:80]
    mappings = recording_mappings(ws, collection)
    known = known_discovered_sources(ws, mappings) if not declared else {}
    if request.get('creator') and request['creator'] != config['creator']:
        raise ValueError('The selected preset belongs to a different creator.')
    for key,e in zip(ids,episodes):
        row={**e,'id':key,'issues':[],'input_path':e['recording'],'preset':dict(name=config['name'],version=config['version'],sha256=config['sha256']),
             'collection':collection,'discovered':not declared}
        source=Path(e['recording'])
        if not source.is_file() or source.suffix.casefold() not in VIDEO:row['issues'].append('Recording is missing or unsupported')
        else:
            try:
                v=media.stream(source,'video');media.stream(source,'audio');row.update(source_sha256=media.sha(source),duration=media.duration(v),width=v['width'],height=v['height'])
            except (ValueError,KeyError) as error:row['issues'].append(str(error))
        if e.get('expected_source_sha256') and row.get('source_sha256') != e['expected_source_sha256']:
            row['issues'].append('Recording bytes differ from the approved intake receipt')
        if e.get('takes'):row['issues'].append('Multi-take assembly is not supported by this command yet. Supply the explicitly selected take as recording and remove takes, or assemble a source EDL first; no take was discarded.')
        script=e.get('script');confirmed=mappings.get(str(source.resolve()), {})
        if confirmed and declared and ws.data['jobs'].get(confirmed.get('job'), {}).get('auto_episode_id') != key:
            confirmed = {}
        aliases = known.get(row.get('source_sha256'), {})
        if row.get('discovered') and len(aliases) == 1:
            row['previous_episode'], alias = next(iter(aliases.items()))
            if not confirmed and key not in matched:
                confirmed = alias
        if not script and confirmed.get('source_sha256')==row.get('source_sha256') and confirmed.get('script_path'):script=confirmed['script_path'];row['mapping_basis']='confirmed_mapping'
        if script:
            try:row.update(script_path=str(Path(script).resolve(strict=True)),script_text=Path(script).read_text(encoding='utf-8-sig'))
            except (OSError,UnicodeError):row['issues'].append('Declared script is unavailable or not UTF-8')
        elif key in matched:row.update(script_path=matched[key]['path'],script_text=matched[key]['text'])
        elif request.get('allow_transcribe'):row.update(script_path=None,script_text=None,script_origin='recording_transcript_requested')
        else:row['issues'].append('Script mapping is ambiguous or missing; provide manifest mapping or --allow-transcribe')
        if row.get('script_text'):row['script_sha256']=digest(row['script_text']);row.setdefault('script_origin','creator_supplied')
        rows.append(row)
    rows, duplicates = (rows, []) if declared else collapse_recording_copies(rows, retained_ids)
    return dict(version=VERSION,episodes=rows,components=components,config=config,excluded_directories=skipped,
                duplicate_recordings=duplicates,mapping_questions=ambiguous,
                model=dict(actual='rules + workspace-local scoped preference retrieval',adapter_loaded=False,external_provider_called=False),plan_only=request.get('plan_only',False))

def import_file(ws,path,kind,role=None,owner=None,expected=None,*,collection=''):
    path=Path(path).resolve(strict=True);sha=media.sha(path);ledger=ws.data.setdefault('auto_assets',{})
    identity = [str(path), sha, kind, role, owner]
    if collection:
        identity.append(collection)
    key = digest(identity)
    subject = 'Recording' if kind == 'host' else 'Component'
    if expected and sha != expected:
        raise ValueError(f'{subject} bytes changed before import')
    saved = ledger.get(key)
    asset = ws.data['assets'].get(saved)
    if asset and kind == 'host':
        job = ws.data.get('jobs', {}).get(saved, {})
        if (job.get('collection', '') != collection or job.get('auto_episode_id') not in (None, owner)
                or (owner is not None and (job.get('archived') or job.get('parent_source')))):
            asset = None
    if asset:
        if expected and media.sha(asset['path']) != expected:
            raise ValueError(f'Imported {subject.lower()} bytes changed')
        return saved
    incoming = ws.root/'work'/('intake-'+uuid.uuid4().hex+path.suffix)
    try:
        shutil.copyfile(path,incoming)
        if expected and media.sha(incoming) != expected:
            raise ValueError(f'{subject} bytes changed during import')
        asset=ws.import_asset(incoming,path.name,kind,source_role=role,owners=[owner] if owner and kind!='host' else (),
                              episode=owner if kind == 'host' else None, collection=collection)
    finally:
        incoming.unlink(missing_ok=True)
    ws.data['assets'][asset].setdefault('original_path', str(path));ledger[key]=asset;ws.save();return asset

def import_style(ws,config):
    if config.get('style'):return config['style'],config['version']
    if config.get('bundled_finance'):
        saved = finance_style2.install(ws)
        return saved['style'], saved['version']
    ledger=ws.data.setdefault('auto_presets',{});key=config['sha256']
    if key in ledger:return ledger[key]['style'],ledger[key]['version']
    s=lib.create(ws,dict(name=config['name'],creator=config['creator'],series=config['series'],params=config['params']))
    v=dict(version=config['version'],params=copy.deepcopy(config['params']),locked_fields=config['locked_fields'],moments=[],approved_by=None,reviewer_kind='imported',aesthetic_approved=False,
           distribution_approved=False,training_approved=False,origin_sha256=config['sha256'],origin_file=config.get('file'),created=time.time())
    if config.get('workflow'):v['workflow']=config['workflow']
    v['sha256']=digest(v);lib.migrate(ws)['styles'][s['id']]['versions'].append(v);ledger[key]=dict(style=s['id'],version=v['version']);ws.save();return s['id'],v['version']

def action_for(quote):
    q=quote.casefold();return next((action for action,words in ACTIONS.items() if any(word in q for word in words)),None)

def finance_demo_action(beat):
    quote = beat['quote'].casefold()
    if beat.get('action'):
        return beat['action']
    if re.search(r'\b(?:bấm|nhấp|nhấn|click|tap)\s+(?:nút\s+)?(?:lưu|save)\b', quote):
        return 'save'
    if 'xác nhận' in quote and re.search(r'\b(?:đã lưu|lưu thành công)\b', quote):
        return 'save'
    return action_for(quote)


def current_finance_proof(components, beat, episode):
    matched, excluded = [], []
    for component in components:
        if component.get('role') != 'screen_recording':
            continue
        if episode in (component.get('episodes') or []) or component['id'] == beat.get('component'):
            matched.append(component)
        else:
            excluded.append(dict(id=component['id'], reasons=['No proof binding to this episode']))
    return matched, excluded


def pickup_note(quote, action):
    return ('Quay bổ sung cho câu “'+quote+'”: đúng đối tượng '+str(action or 'trong lời nói')
            +', mục tiêu xuất hiện → thao tác thật → kết quả đủ lâu để đọc.')

def bind_demo(ws, job, beat, decision, candidates, action):
    beat.update(subject=action, claim=beat['quote'], proof=None)
    for component in candidates:
        try:
            proof = copy.deepcopy(component['anchors'])
            if not isinstance(proof, dict):
                raise ValueError('Proof anchors must describe the target, contact and result')
            proof.setdefault('offset', 0)
            if component.get('framing') and not component.get('baked_camera'):
                proof['framing'] = component['framing']
            if component.get('context_crop'):
                proof['context_crop'] = component['context_crop']
            if component.get('baked_camera'):
                proof.pop('framing', None)
            hold = max(.8, component.get('result_hold_seconds', .8))
            if proof['result'] - proof['offset'] + hold > beat['end'] - beat['start'] + 1e-6:
                raise ValueError('Readable result would overlap the adjacent spoken scene')
            asset = import_file(ws, component['file'], 'reference', 'broll', job,
                                expected=component.get('source_sha256'))
            record = ws.data['assets'][asset]
            record['technical_fixture'] = component.get('technical_fixture') is True
            lib.set_rights(ws, dict(asset=asset, source_sha256=record['source_sha256'],
                                    revision=record.get('series_rights', {}).get('revision', 0),
                                    rights=component['rights'],
                                    evidence=component.get('permission_evidence', 'Creator manifest explicitly declares usage scope'),
                                    reviewer='Creator manifest · declaration, not authenticated identity'))
            proof['asset'] = asset
            beat['proof'] = proof
            studio._proof(ws, beat, beat['end'] - beat['start'])
        except (ValueError, OSError, TypeError, KeyError) as error:
            decision['excluded'].append(dict(id=component['id'], reasons=[str(error)]))
            beat['proof'] = None
            continue
        if component.get('baked_camera'):
            decision['why'].append('Keep the camera motion recorded in the capture.')
        if component.get('baked_sfx'):
            beat.setdefault('scene_patch', {})['sfx_enabled'] = False
            decision['why'].append('Suppress the synthetic click cue for this capture.')
        decision.update(component=component['id'], asset=asset, component_sha256=media.sha(record['path']),
                        proof=copy.deepcopy(proof))
        decision['why'].append(f'Explicit action {action} matches the current script; rights/runtime/anchor/hold gates passed. Visible result still needs human review.')
        return True
    return False

def shortlist(components,role,quote,creator,action=None,episode_id=None,*,technical_fixture=False):
    eligible=[];excluded=[];words=set(re.findall(r'\w+',quote.casefold()))
    for c in components:
        if c.get('role')!=role:continue
        reasons=[];rights=c.get('rights',{})
        if c.get('index_issue'):reasons.append(c['index_issue'])
        if rights.get('output') is not True:reasons.append('No explicit output permission')
        if c.get('creator') not in (None,creator):reasons.append('Different creator scope')
        if c.get('episodes') and episode_id not in c['episodes']:reasons.append('Different episode scope')
        if not c.get('file') or not Path(c['file']).is_file():reasons.append('Source file unavailable')
        elif c.get('source_sha256') and media.sha(c['file'])!=c['source_sha256']:reasons.append('Changed source bytes; inspect and rebind its observations')
        if role=='screen_recording' and (not action or c.get('demonstrates')!=action):reasons.append('No matching action/result declaration; filenames are not proof')
        if role=='screen_recording' and not c.get('anchors'):reasons.append('Missing observed control/contact/result anchors')
        if role=='screen_recording' and (c.get('media_is_reusable_proof') is False or c.get('data_class') not in (None,'real_screen')):reasons.append('Illustration cannot supply real software proof')
        if role=='screen_recording' and c.get('technical_fixture') is True and not technical_fixture:
            reasons.append('Development fixture cannot supply proof for a production scene')
        if c.get('runtime','native')!='native':reasons.append('External runtime is not configured for this source')
        if reasons:excluded.append(dict(id=c['id'],reasons=reasons));continue
        tags=set(re.findall(r'\w+',' '.join(c.get('tags',[]))+' '+c.get('description','').casefold()));score=len(words&tags)
        if role in ('broll','image') and not score:excluded.append(dict(id=c['id'],reasons=['No declared content match']));continue
        eligible.append((score+(100 if c.get('pinned') else 0),c))
    eligible.sort(key=lambda x:(-x[0],x[1]['id']));return [c for _,c in eligible],excluded

def illustration(ws,c,duration,job):
    if c['role']=='image':
        if Path(c['file']).suffix.casefold() not in ('.png','.jpg','.jpeg'):raise ValueError('Image page must be rendered to a cleared PNG/JPEG first')
        image_asset = import_file(ws,c['file'],'graphic',owner=job,expected=c.get('source_sha256'))
        image = ws.data['assets'][image_asset]['path']
        image_sha = media.sha(image)
        folder=ws.root/'series-cache'/'stills';folder.mkdir(parents=True,exist_ok=True);path=folder/(digest([image_sha,duration,VERSION])+'.mp4')
        if not path.exists():media.ff('-loop','1','-framerate','30','-i',image,'-t',duration,'-vf','scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2','-an','-c:v','libx264','-preset','veryfast','-pix_fmt','yuv420p',path)
        asset=import_file(ws,path,'reference','broll',job);a=ws.data['assets'][asset];a.update(media_is_reusable_proof=False,data_class='reference_excerpt',original_image_sha256=image_sha,original_image=c['file'])
    else:asset=import_file(ws,c['file'],'reference','broll',job,expected=c.get('source_sha256'));a=ws.data['assets'][asset]
    if c.get('data_class')=='stock_illustration':
        a.update(data_class='stock_illustration',media_is_reusable_proof=False,source_kind='third_party',stock_provenance={k:c.get(k) for k in ('source_family_id','license','source_sha256')},default_audio='mute')
    lib.set_rights(ws,dict(asset=asset,source_sha256=a['source_sha256'],revision=a.get('series_rights',{}).get('revision',0),rights={**c['rights'],'train':False},evidence=c.get('permission_evidence','Creator-declared illustration permission; not software proof'),reviewer='Creator manifest declaration'))
    return asset

def prepare_episode(ws,row,config,components,*,stock_policy=None):
    if row['issues']:return dict(row=row,blockers=row['issues'])
    key=import_file(ws,row['recording'],'host',owner=row['id'],expected=row['source_sha256'],
                    collection=row.get('collection', ''))
    job=ws.data['jobs'][key];host=ws.data['assets'][key]
    starting_revision = job['revision']
    prior_finance = job.get('finance_style2')
    finance_v2 = config.get('workflow') == finance_style2.KEY
    expected = row.get('expected_source_sha256')
    if expected and (host['source_sha256'] != expected or media.sha(host['path']) != expected):
        return dict(row=row, blockers=['The copied recording differs from the approved intake receipt'])
    host['technical_fixture']=row.get('technical_fixture') is True
    script=row.get('script_text')
    if script is None:
        if ws.speech_setup.snapshot()['status']!='READY':return dict(row=row,blockers=['Local transcription is not configured; supply this recording’s TXT/SRT or set up local ASR. Other episodes can continue.'])
        import speech
        t=speech.load_or_transcribe(ws.root,host,language=None);script=speech.captions(t['words']);job['transcript']=t
    settings=copy.deepcopy(job['settings']);p=config['params'];settings.update(script=script,style=p['caption_style'],motion_intensity=.35,music_mode='off' if p['music_mode']=='off' else 'auto',music_track=p['music_track'],music_gain_db=p['music_gain_db'],planner_mode='built_in')
    settings.update(copy.deepcopy(job.get('auto_manual_settings',{})))
    if finance_v2:
        settings.update(music_mode='off', style=p['caption_style'], caption_position='bottom', insert_sound='none')
    settings['inserts']=[q for q in settings['inserts'] if not (q.get('origin')=='auto_edit' and q.get('auto_episode')==row['id'])]
    if settings!=job['settings']:ws.update([key],settings,{key:job['revision']})
    job=ws.data['jobs'][key];job['auto_episode_id']=row['id']
    mappings = recording_mappings(ws, row.get('collection', ''), writable=True)
    mappings[str(Path(row['recording']).resolve())] = dict(
        source_sha256=row['source_sha256'], script_path=row.get('script_path'), script_sha256=digest(script),
        job=key, discovered=row.get('discovered') is True)
    episode=studio.episode(ws,dict(job=key));beats=copy.deepcopy(row.get('beats') or episode['beats']);decisions=[];selected=[];end=0
    # A sparse editorial baseline preserves A-roll rather than filling every phrase with graphics.
    chosen_roles=set()
    finance_routes = []
    if finance_v2 and not row.get('beats'):
        beats = finance_style2.group_beats(host['path'], host['duration'], settings['script'], beats)
    routes = finance_style2.routes_for(host['path'], host['duration'], settings['script'], beats) if finance_v2 else [None]*len(beats)
    for beat, route in zip(beats, routes):
        beat=copy.deepcopy(beat);beat.setdefault('quote',next((b['quote'] for b in episode['beats'] if b['start']<=beat['start']<b['end']),''));beat.setdefault('id','beat-'+digest([row['source_sha256'],beat['start'],beat['quote']])[:16])
        beat.setdefault('title',beat['quote'] if len(beat['quote'])<=70 else '')
        beat.setdefault('requires_proof',beat['role']=='demo');beat.setdefault('proof',None)
        if route is not None:
            if beat['requires_proof'] or beat.get('action') or route['skill'] == 'Shotcraft':
                route.update(skill='Shotcraft', adapter='native proof framing',
                             reason='Show the current episode’s target, action and visible result.')
                route.pop('card', None)
                route.pop('opening', None)
                beat.update(role='demo', requires_proof=True)
            elif not beat.get('illustration_component'):
                beat['role'] = 'explain'
        if beat['requires_proof'] and beat['role']=='explain':beat['role']='demo'
        if (beat['role'] in chosen_roles and beat['role'] in ('hook','cta','showcase')) or beat['start']<end-.001:continue
        if beat['role'] not in ('hook','demo','cta','showcase','explain'):continue
        if beat['end']-beat['start']<1 and not (finance_v2 and beat['requires_proof']):continue
        action=finance_demo_action(beat) if finance_v2 else beat.get('action') or action_for(beat['quote'])
        decision=dict(beat=beat['id'],role=beat['role'],quote=beat['quote'],source_range=[beat['start'],beat['end']],why=[],excluded=[])
        if route is not None:
            decision.update(skill=route['skill'], adapter=route['adapter'])
            decision['why'].append(route['reason'])
        decision['sequence_context']=dict(previous_treatment=p['role_treatments'].get(selected[-1]['role'],p['treatment']) if selected else None,previous_camera='steady',demo_importance='high' if beat['role']=='demo' else 'normal')
        manual=[q for q in settings['inserts'] if q.get('origin')!='auto_edit' and q['at']<beat['end'] and q['at']+q['duration']>beat['start']]
        if manual:
            decision.update(fallback='Keep creator-assigned cutaway', assets=[q['asset'] for q in manual])
            decision['why'].append('Preserved the creator’s cutaway without stacking another scene.')
            if finance_v2 and beat['requires_proof']:
                decision.update(pickup=pickup_note(beat['quote'], action), proof_status='NEEDS_PICKUP')
                decision['why'].append('The existing cutaway needs to be cleared before replacing it with episode proof.')
            decisions.append(decision)
            continue
        if route is not None and not beat['requires_proof'] and not beat.get('illustration_component'):
            finance_routes.append(route)
            decision['treatment'] = route.get('card', {}).get('title', route['skill'])
            decisions.append(decision)
            end = beat['end']
            continue
        if beat['role']=='demo':
            pool, unbound = current_finance_proof(components, beat, row['id']) if finance_v2 else (components, [])
            candidates,excluded=shortlist(pool,'screen_recording',beat['quote'],config['creator'],action,row['id'],
                                          technical_fixture=host['technical_fixture'])
            decision['excluded']=unbound+excluded
            if beat.get('component'):candidates=[c for c in candidates if c['id']==beat['component']]
            if not bind_demo(ws,key,beat,decision,candidates,action):
                beat['pickup']=pickup_note(beat['quote'],action)
                if finance_v2:
                    # A source-bound beat survives in the receipt for revise_demo.
                    beat.update(subject=action, claim=beat['quote'])
                    decision.update(pickup=beat['pickup'], fallback='Presenter',
                                    proof_status='NEEDS_PICKUP', beat_binding=beat)
                    decisions.append(decision)
                    end = beat['end']
                    continue
                decision.update(pickup=beat['pickup'],fallback='Presenter + visibly labelled illustration');decision['why'].append('No eligible current-episode proof; draft continues honestly.')
            elif finance_v2:
                decision['proof_status'] = 'NEEDS_REVIEW'
        if beat['role']=='explain':
            exact_illustration = beat.get('illustration_component')
            eligible = [c for c in components if c['id'] == exact_illustration] if exact_illustration else [
                c for c in components if 'scene_binding' not in c
            ]
            videos,v_ex=shortlist(eligible,'broll',beat['quote'],config['creator'],episode_id=row['id']);images,i_ex=shortlist(eligible,'image',beat['quote'],config['creator'],episode_id=row['id'])
            candidates=videos+images;decision['excluded']=v_ex+i_ex
            if not candidates and exact_illustration:
                decision['why'].append('The scene-bound illustration could not be placed; retain the presenter.')
            elif not candidates and stock_policy == 'manifest_only':
                decision['stock_planner']=dict(status='MANIFEST_ONLY',reason='No matching asset declared for this edit request')
            elif not candidates:
                import asset_decisions
                stock,receipt=asset_decisions.select(ws,beat,config,job);decision['stock_planner']=receipt
                if stock:candidates=[stock]
            if candidates:
                c=candidates[0];duration=min(4,beat['end']-beat['start'],c.get('max_source_duration',4));asset=illustration(ws,c,duration,key);a=ws.data['assets'][asset];duration=min(duration,a['duration'])
                settings['inserts'].append(dict(id='auto-'+row['id']+'-'+beat['id'],asset=asset,at=c.get('timeline_at',beat['start']),offset=c.get('offset',0),duration=duration,origin='auto_edit',auto_episode=row['id'],**({'crop':c['crop']} if c.get('crop') else {})))
                decision.update(component=c['id'],asset=asset,component_sha256=a.get('original_image_sha256') or a['source_sha256'],source_range=[beat['start'],beat['start']+duration],illustration=True)
                decision['why'].append('Original illustration bound to this exact script scene.' if exact_illustration
                                       else 'Cleared declared tags match this spoken explanation; illustration only, not action/result proof.')
                decisions.append(decision);chosen_roles.add('explain');end=beat['end'];continue
        if beat['end']>host['duration']:beat['end']=host['duration']
        beat['start']=round(beat['start']*30)/30;beat['end']=round(beat['end']*30)/30
        if not beat['title']:
            words=beat['quote'].split()[:9]
            while words and len(' '.join(words))>60:words.pop()
            beat['title']=' '.join(words)
            if not beat['title']:decision['why'].append('No short label available; keep presenter and defer the graphic');decisions.append(decision);continue
            decision['why'].append('Short title copied from this spoken phrase; no new claim was invented.')
        decision['source_range']=[beat['start'],beat['end']];decision['beat_binding']=beat;decision['why'].append('Use the locked native style for this current spoken beat; keep original voice/captions and a hard cut, with no extra camera controller.')
        selected.append(beat);decisions.append(decision);end=beat['end'];chosen_roles.add(beat['role'])
    # Optional cleared logo and music are independent factual assets, not learned style changes.
    optional=[]
    for role in ('logo','music'):
        if role=='music' and (p['music_mode']=='off' or set(config['locked_fields'])&{'music_mode','music_track'}):continue
        candidates,excluded=shortlist(components,role,script,config['creator'],episode_id=row['id'])
        if candidates:
            c=candidates[0];asset=import_file(ws,c['file'],'graphic' if role=='logo' else 'music',owner=key,expected=c.get('source_sha256'))
            if role=='logo':settings['brand_logo']=asset
            else:settings.update(music_mode='my_track',music_asset=asset)
            optional.append(dict(role=role,component=c['id'],sha256=media.sha(ws.data['assets'][asset]['path']),why='Cleared creator-scoped '+role+' supplied in inventory'))
    if settings!=job['settings']:ws.update([key],settings,{key:job['revision']});job=ws.data['jobs'][key]
    if settings['music_mode']!='off' and not any(c['role']=='music' for c in optional):optional.append(dict(role='music',component='bundled:'+p['music_track'],sha256=media.sha(Path(__file__).parent/'music'/(p['music_track']+'.wav')),gain_db=settings['music_gain_db'],why='Locked preset music palette; existing native sidechain ducking under the original narration'))
    pins=[]
    for r in lib.migrate(ws)['rounds'].values():
        if r['job']==key and r.get('choices') and r['choices'][-1]['reviewer_kind'] in ('human','agent') and r['choices'][-1]['choice'] in r['variants']:
            choice=r['choices'][-1]['choice'];pins.append(dict(beat=r['beat']['id'],params=r['variants'][choice]['params']))
    if finance_v2:
        job['finance_style2'] = finance_style2.bind(host, settings['script'], finance_routes, '9:16')
    else:
        job.pop('finance_style2', None)
    if prior_finance != job.get('finance_style2') and job['revision'] == starting_revision:
        job.update(revision=starting_revision+1, status='Draft')
    ws.save()
    fingerprint=digest(dict(source=row['source_sha256'],script=digest(script),preset=config['sha256'],settings=settings,beats=selected,optional=optional,manual_pins=pins,runtime=studio.runtime_identity(),pipeline=VERSION,service_sha256=media.sha(__file__),
                            finance=job.get('finance_style2'), pickups=[d['pickup'] for d in decisions if d.get('pickup')]))
    return dict(row=row,job=key,revision=job['revision'],beats=selected,decisions=decisions,optional=optional,fingerprint=fingerprint,blockers=[],model=dict(mode='rules+local_retrieval',weights_loaded=False,provider_called=False,reason='Native baseline; no suitable configured adapter required',retrieval_scope='Prior scene choices from this style/job/beat and locked role preferences; no sealed/future targets'),transcript_status='ASR_WORD_TIMED' if job.get('transcript',{}).get('words') else 'SUPPLIED_SCRIPT_TIMING_UNVERIFIED_AUDIO')

def progress(ws,run,event):
    event={**event,'time':time.time()};file=ws.root/'auto-runs'/run['id']/'progress.jsonl';file.parent.mkdir(parents=True,exist_ok=True)
    with file.open('a',encoding='utf8') as f:f.write(json.dumps(event,ensure_ascii=False)+'\n')
    print(json.dumps(event,ensure_ascii=False),file=sys.stderr,flush=True)

def result(ws,run):
    return dict(run_id=run['id'],status=run['status'],workspace=str(ws.root),episodes=copy.deepcopy(run['episodes']),
                duplicate_recordings=copy.deepcopy(run.get('duplicate_recordings', [])),
                progress_log=str(ws.root/'auto-runs'/run['id']/'progress.jsonl'),model='rules + local scoped preference retrieval',human_approvals_created=0)

def publish_passage(ws, job, export):
    run = ws.data.get('auto_runs', {}).get(job.get('auto_run'))
    if not run:
        return
    entry = next((e for e in run['episodes'] if e.get('job') == job['id']), None)
    if not entry or entry.get('passage_revision') != export['revision']:
        return
    if entry.get('export_id') == export['id']:
        return
    if entry.get('export_id'):
        entry['history'].append({key: entry[key] for key in
                                 ('output_path', 'master_sha256', 'revision', 'export_id', 'fingerprint')
                                 if key in entry})
    entry.update(elapsed_seconds=export.get('technical', {}).get('performance', {}).get('elapsed_seconds'),
                 revision=export['revision'], export_id=export['id'],
                 master_sha256=export['sha256'], output_path=str(Path(export['folder'])/'edit.mp4'),
                 qc_path=str(Path(export['folder'])/'qc.json'), qc_status=export['verdict'],
                 status='QC_FAILED' if export['verdict'] in ('BLOCKED', 'REVISE') else 'NEEDS_REVIEW',
                 next_action='Watch and listen to this exact export at 1×.')



def master_inputs(row, config):
    inputs = {
        'recording': row['source_sha256'], 'path': row['recording'],
        'script': row.get('script_sha256'), 'script_path': row.get('script_path'),
        'beats': row.get('beats'), 'preset': config['sha256'],
        'technical_fixture': row.get('technical_fixture') is True,
    }
    if config.get('workflow') == finance_style2.KEY:
        inputs['style_runtime'] = finance_style2.identity()
    return digest(inputs)


def finish_master(ws, run, row, entry, config):
    pending = entry['pending_master']
    if row['issues'] or pending['inputs'] != master_inputs(row, config):
        raise Conflict('The source, script or preset changed after this revision was prepared. Start a new edit.')
    job = ws.data['jobs'][entry['job']]
    host = ws.data['assets'][job['id']]
    if (job['revision'] != pending['revision'] or job.get('auto_run') != run['id']
            or digest(job['settings']) != pending['settings_sha256']
            or digest(job.get('series_selection')) != pending['selection_sha256']
            or (pending.get('finance_sha256') is not None and digest(job.get('finance_style2')) != pending['finance_sha256'])
            or media.sha(host['path']) != row['source_sha256']):
        raise Conflict('The prepared episode changed. Open the current revision before continuing.')
    latest = ws.export(job['latest']) if job.get('latest') else None
    recovered = latest and latest.get('auto_render_binding') == pending['binding']
    if not recovered:
        with ws.lock:
            if job['status'] in ('Queued', 'Rendering') or job['revision'] != pending['revision']:
                raise Conflict('The prepared episode is already rendering or its revision changed.')
            job['auto_render_binding'] = pending['binding']
            ws.queue([job['id']], start=False)
            if job['status'] != 'Queued':
                raise ValueError(job.get('stage', 'The prepared episode could not be queued'))
        progress(ws, run, dict(episode=row['id'], event='MASTER_ENCODE', revision=pending['revision']))
        ws.run(job['id'])
        job = ws.data['jobs'][job['id']]
        if job["status"] == "BLOCKED_STORAGE":
            entry.update(status="BLOCKED_STORAGE", next_action=job["stage"], storage=job.get("storage"))
            ws.save()
            return
        latest = ws.export(job['latest']) if job.get('latest') else None
    if not latest or latest['revision'] != pending['revision'] or latest.get('auto_render_binding') != pending['binding']:
        raise ValueError(job.get('stage', 'Renderer did not commit this revision'))
    master = Path(latest['folder']) / 'edit.mp4'
    qc_path = master.with_name('qc.json')
    qc = load(qc_path)
    if media.sha(master) != latest['sha256'] or qc.get('bundle', {}).get('edit.mp4') != latest['sha256']:
        raise Conflict('The committed master or its QC binding changed.')
    safe = re.sub(r'[^\w .-]', '_', row['id'], flags=re.UNICODE).strip(' .')[:70] or 'episode'
    folder = Path(run['request']['out']) / ('episode-' + safe) / ('v'+str(latest['revision']).zfill(3)+'-'+latest['id'][:8])
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / 'edit.mp4'
    if out.exists():
        if media.sha(out) != latest['sha256']:
            raise Conflict('Keep prior output; choose a new revision')
    else:
        temp = out.with_suffix('.mp4.tmp')
        if temp.is_symlink():
            raise Conflict('The temporary export path points outside the job.')
        try:
            shutil.copyfile(master, temp)
            if media.sha(temp) != latest['sha256']:
                raise Conflict('The master changed during delivery.')
            os.replace(temp, out)
        finally:
            temp.unlink(missing_ok=True)
    pickups = [d['pickup'] for d in entry['decisions'] if d.get('pickup')]
    rounds = lib.migrate(ws)['rounds']
    previews, used = [], []
    for rid, label in pending['choices']:
        r = rounds[rid]
        previews.append(dict(round=rid, role=r['beat']['role'], variants={
            k: dict(path=str(studio.media_path(ws, rid, k, 'mp4')), url=v['url'],
                    sha256=v['sha256'], why=v['why']) for k, v in r['variants'].items()}))
        spec = r['variants'][label]['spec']
        used.append(dict(round=rid, role=r['beat']['role'], choice=label,
                         native_components=[o['component'] for o in spec['objects']],
                         sfx=[s['id'] for s in spec.get('sfx', [])], transition='hard_cut'))
    status = 'QC_FAILED' if qc['status'] in ('REVISE', 'BLOCKED') else 'NEEDS_REVIEW'
    new = {k: v for k, v in entry.items() if k not in ('pending_master', 'error', 'issues')}
    if entry.get('output_path') and entry.get('export_id') != latest['id']:
        new['history'] = [*entry['history'], {k: entry[k] for k in
                          ('output_path','master_sha256','revision','export_id','fingerprint') if k in entry}]
    new.update(status=status, draft=bool(pickups), pickups=pickups, revision=latest['revision'],
               export_id=latest['id'], output_path=str(out.resolve()), master_sha256=latest['sha256'],
               components_used=used, preview_paths=previews, qc_status=qc['status'], qc_path=str(qc_path),
               fingerprint=pending['fingerprint'], resumed_committed_master=bool(recovered),
               elapsed_seconds=latest['technical'].get('performance', {}).get('elapsed_seconds'),
               next_action=('Record the listed pickups, then watch/listen to the new whole master at 1×'
                            if pickups else 'Watch and listen to this exact whole master at 1×'))
    if pending.get('scoped_scene'):
        # Later batch resumes must keep this explicit scene choice.
        new['passage_revision'] = latest['revision']
    write(folder/'receipt.json', {k: v for k, v in new.items() if k != 'history'})
    entry.clear()
    entry.update(new)
    ws.save()
    progress(ws, run, dict(episode=row['id'], event='RECOVERED_EXPORT' if recovered else 'EXPORTED',
                           status=status, path=str(out), export_id=latest['id']))


def execute(ws,run,stop_after=None):
    retained_ids = {episode['episode_id'] for episode in run['episodes']}
    fresh=plan(run['request'],ws,retained_ids=retained_ids);config=fresh['config'];style,version=import_style(ws,config);completed=0
    run['duplicate_recordings'] = fresh.get('duplicate_recordings', [])
    run['status']='RUNNING';ws.save()
    by_id={e['episode_id']:e for e in run['episodes']}
    for row in fresh['episodes']:
        entry=by_id.setdefault(row['id'],dict(episode_id=row['id'],status='PENDING',history=[]))
        if entry not in run['episodes']:run['episodes'].append(entry)
        try:
            if entry.get('passage_revision') is not None:
                job = ws.data['jobs'][entry['job']]
                if entry['passage_revision'] != job['revision']:
                    raise Conflict('The edited passage revision changed. Review the current project before rendering.')
                if entry.get('revision') != job['revision']:
                    with ws.lock:
                        if job['revision'] != entry['passage_revision'] or job['status'] in ('Queued', 'Rendering'):
                            raise Conflict('The passage revision is already changing or rendering.')
                        ws.queue([job['id']], start=False)
                    ws.run(job['id'])
                    if entry.get('revision') != job['revision']:
                        raise ValueError(job.get('stage', 'Passage render failed'))
                    progress(ws, run, dict(episode=row['id'], event='PASSAGE_EXPORTED', export_id=entry['export_id']))
                    completed += 1
                if stop_after and completed >= stop_after:
                    run['status'] = 'INTERRUPTED'
                    ws.save()
                    return result(ws, run)
                continue
            if entry.get('pending_master'):
                finish_master(ws,run,row,entry,config)
                completed += 1
                if stop_after and completed >= stop_after:
                    run['status']='INTERRUPTED';ws.save();return result(ws,run)
                continue
            prepared=prepare_episode(ws,row,config,fresh['components'],stock_policy=run['request'].get('stock_policy'))
            if prepared['blockers']:
                entry.update(status='NEEDS_INPUT',issues=prepared['blockers'],next_action='Resolve mapping/source issues; other episodes continue');ws.save();continue
            if entry.get('fingerprint')==prepared['fingerprint'] and entry.get('output_path') and Path(entry['output_path']).is_file() and media.sha(entry['output_path'])==entry.get('master_sha256'):
                entry['resumed_without_render']=True;progress(ws,run,dict(episode=row['id'],event='REUSED_COMPLETED',export_id=entry['export_id']));continue
            entry.update(status='RENDERING',job=prepared['job'],script_path=row.get('script_path'),script_origin=row.get('script_origin'),transcript_status=prepared['transcript_status'],source_path=row['recording'],source_sha256=row['source_sha256'],script_sha256=row.get('script_sha256'),preset={k:config[k] for k in ('name','version','sha256')},model={**prepared['model'],'requested':run['request'].get('model','rules')},decisions=prepared['decisions'],optional_components=prepared['optional'])
            ws.save();progress(ws,run,dict(episode=row['id'],event='START_EPISODE',job=prepared['job']))
            rounds=[]
            for beat in prepared['beats']:
                try:
                    current=ws.data['jobs'][prepared['job']];mix_patch={**beat.get('scene_patch',{}),**{k:v for k,v in current.get('auto_manual_settings',{}).items() if k in lib.DEFAULT}}
                    if mix_patch.get('music_mode') in ('auto','my_track'):mix_patch['music_mode']='built_in'
                    r=studio.render_round(ws,dict(style=style,preset_version=version,job=prepared['job'],revision=current['revision'],beat=beat,axis='visual',require_reference=False,scene_patch=mix_patch))
                    first=next(iter(r['variants']));studio.select(ws,dict(round=r['id'],choice=first,scope='scene',reviewer='auto-edit baseline',reviewer_kind='auto',consent_train=False))
                    rounds.append(r['id'])
                except (ValueError,PermissionError) as error:
                    decision = next(d for d in prepared['decisions'] if d.get('beat_binding') is beat)
                    for key in ('asset','component','component_sha256','proof'):
                        decision.pop(key,None)
                    decision['fallback'] = 'Keep original presenter'
                    decision['why'].append(str(error))
                    if beat.get('requires_proof'):
                        decision['pickup'] = beat.get('pickup') or pickup_note(beat['quote'],beat.get('subject'))
                        if decision.get('proof_status'):
                            decision['proof_status'] = 'NEEDS_PICKUP'
            with ws.lock:
                job=ws.data['jobs'][prepared['job']]
                if rounds:
                    studio.apply_choices(ws,dict(rounds=rounds,revision=job['revision']))
                elif job.get('series_selection'):
                    job.setdefault('series_selection_history',[]).append(job.pop('series_selection'))
                    job['revision']+=1
                job['auto_requirements']=[d for d in prepared['decisions'] if d.get('pickup')]
                job['auto_run']=run['id']
                series_rounds=lib.migrate(ws)['rounds']
                entry['pending_master']=dict(
                    binding=uuid.uuid4().hex, revision=job['revision'], inputs=master_inputs(row,config),
                    settings_sha256=digest(job['settings']), selection_sha256=digest(job.get('series_selection')),
                    finance_sha256=digest(job.get('finance_style2')), fingerprint=prepared['fingerprint'],
                    choices=[[rid,series_rounds[rid]['choices'][-1]['choice']] for rid in rounds])
                ws.save()
            finish_master(ws,run,row,entry,config)
            completed+=1
            if stop_after and completed>=stop_after:run['status']='INTERRUPTED';ws.save();return result(ws,run)
        except KeyboardInterrupt:
            entry['status']='INTERRUPTED';run['status']='INTERRUPTED';ws.save();return result(ws,run)
        except Exception as error:
            entry.update(status='ERROR',error=str(error),next_action='Repair this episode, then resume the run');ws.save();progress(ws,run,dict(episode=row['id'],event='EPISODE_ERROR',error=str(error)))
    run['status']='COMPLETED_WITH_ISSUES' if any(e['status'] in ('ERROR','NEEDS_INPUT','QC_FAILED','BLOCKED_STORAGE') for e in run['episodes']) else 'COMPLETED';run['finished']=time.time();ws.save();return result(ws,run)

def auto_edit(ws,request):
    p=plan(request,ws)
    if request.get('plan_only'):return dict(status='PLAN_ONLY',**p)
    key=uuid.uuid4().hex;run=dict(id=key,version=VERSION,request=copy.deepcopy(request),created=time.time(),status='PENDING',episodes=[])
    ws.data.setdefault('auto_runs',{})[key]=run;ws.save();return execute(ws,run,request.get('stop_after'))

def resume(ws,run_id,stop_after=None):return execute(ws,ws.data['auto_runs'][run_id],stop_after)
def status(root,run_id):
    data=load(Path(root)/'workspace.json');run=data.get('auto_runs',{})[run_id];return dict(run_id=run_id,status=run['status'],episodes=run['episodes'],duplicate_recordings=run.get('duplicate_recordings', []),workspace=str(Path(root).resolve()))

def revise(ws, b):
    with ws.lock:
        return _revise(ws, b)


def revise_demo(ws, run, entry, job, body, revision, request, patch_hash):
    if (not isinstance(body, dict) or set(body) != {'export','sha256','beat','component'}
            or type(revision) is not int):
        raise ValueError('Pin the current export, SHA-256, scene and one demo component with --revision.')
    ws.artifacts._check_job(job)
    if (entry.get('pending_master') or job.get('auto_run') != run['id']
            or entry.get('revision') != revision or job.get('latest') != body['export']
            or entry.get('export_id') != body['export'] or entry.get('master_sha256') != body['sha256']):
        raise Conflict('Open the current settled export before repairing its demo.')
    master = ws.export(body['export'])
    if media.sha(Path(master['folder']) / 'edit.mp4') != body['sha256']:
        raise Conflict('The base MP4 changed after export.')
    decision = next((d for d in entry.get('decisions', []) if d.get('beat') == body['beat']), None)
    if not decision or decision.get('role') != 'demo' or not decision.get('pickup') or not decision.get('beat_binding'):
        raise ValueError('Choose a recorded pickup from this export.')
    component = body['component']
    if (not isinstance(component, dict) or not isinstance(component.get('id'), str) or not component['id'].strip()
            or not isinstance(component.get('file'), str) or not Path(component['file']).is_absolute()
            or not isinstance(component.get('source_sha256'), str) or not re.fullmatch('[a-f0-9]{64}',component['source_sha256'])
            or component['source_sha256'] == entry['source_sha256']
            or component.get('episodes') != [entry['episode_id']]
            or not isinstance(component.get('rights'), dict)
            or not isinstance(component.get('permission_evidence'), str) or not component['permission_evidence'].strip()):
        raise ValueError('Provide the separate clip’s absolute path, SHA-256, output permission evidence and exact episode.')
    fresh = plan(run['request'], ws)
    config = fresh['config']
    row = next(r for r in fresh['episodes'] if r['id'] == entry['episode_id'])
    if (row['issues'] or row['source_sha256'] != entry['source_sha256']
            or config['sha256'] != entry['preset']['sha256']):
        raise Conflict('The recording, script mapping or preset changed. Open the current episode.')
    selection = job.get('series_selection')
    rounds = lib.migrate(ws)['rounds']
    keep = []
    if selection:
        if selection['revision'] != revision:
            raise Conflict('The saved scene choices changed. Render the current draft first.')
        for choice in selection['scenes']:
            saved = rounds[choice['round']]
            if saved['choices'][-1]['choice'] != choice['choice']:
                raise Conflict('Apply or discard the new scene choice before repairing this demo.')
            if saved['beat']['id'] != body['beat']:
                keep.append(saved['id'])
    beat = copy.deepcopy(decision['beat_binding'])
    beat.pop('pickup', None)
    action = beat.get('subject') or action_for(beat['quote'])
    host = ws.data['assets'][job['id']]
    candidates, excluded = shortlist([component], 'screen_recording', beat['quote'], config['creator'], action,
                                     entry['episode_id'], technical_fixture=host.get('technical_fixture') is True)
    revised = {**decision, 'excluded': excluded, 'why': [], 'beat_binding': beat}
    if not bind_demo(ws, job['id'], beat, revised, candidates, action):
        raise ValueError('Demo remains a pickup: ' + json.dumps(revised['excluded'], ensure_ascii=False))
    style, version = import_style(ws, config)
    mix = {**beat.get('scene_patch', {}), **{k: v for k, v in job.get('auto_manual_settings', {}).items() if k in lib.DEFAULT}}
    if mix.get('music_mode') in ('auto', 'my_track'):
        mix['music_mode'] = 'built_in'
    trial = studio.render_round(ws, dict(style=style, preset_version=version, job=job['id'], revision=revision,
                                          beat=beat, axis='visual', require_reference=False, scene_patch=mix))
    if trial.get('pickup'):
        raise ValueError('The rendered demo still needs a pickup.')
    revised.pop('pickup', None)
    revised.pop('fallback', None)
    if revised.get('proof_status'):
        revised['proof_status'] = 'NEEDS_REVIEW'
    label = next(iter(trial['variants']))
    ordered = sorted([*keep, trial['id']], key=lambda rid: rounds[rid]['beat']['start'])
    previous = copy.deepcopy(ws.data)
    deferred = getattr(ws, '_save_deferred', False)
    ws._save_deferred = True
    try:
        studio.select(ws, dict(round=trial['id'], choice=label, scope='scene', reviewer='CLI demo repair',
                               reviewer_kind='agent', consent_train=False))
        studio.apply_choices(ws, dict(rounds=ordered, revision=revision))
        entry['decisions'] = [revised if item is decision else item for item in entry['decisions']]
        job['auto_requirements'] = [d for d in entry['decisions'] if d.get('pickup')]
        entry.pop('passage_revision', None)
        entry.update(status='DRAFT', next_action='Resume this run to render and QC the repaired master.')
        entry['pending_master'] = dict(binding=uuid.uuid4().hex, revision=job['revision'],
            inputs=master_inputs(row, config), settings_sha256=digest(job['settings']),
            selection_sha256=digest(job['series_selection']), finance_sha256=digest(job.get('finance_style2')),
            fingerprint=digest([entry['fingerprint'],patch_hash]),
            choices=[[rid,rounds[rid]['choices'][-1]['choice']] for rid in ordered], scoped_scene=body['beat'],
            pickup_repair=dict(scene=body['beat'], export=body['export'], sha256=body['sha256'], revision=revision))
        answer = dict(run_id=run['id'], episode_id=entry['episode_id'], revision=job['revision'], status='DRAFT',
                      repaired_scene=body['beat'], base_export=body['export'], prepared_round=trial['id'],
                      reused_rounds=keep, patch_sha256=patch_hash, preset_changed=False,
                      next_action=entry['next_action'])
        ws.data['auto_revision_requests'][request] = answer
        ws._save_deferred = deferred
        ws.save()
    except BaseException:
        ws.data = previous
        ws._save_deferred = deferred
        raise
    return answer


def _revise(ws,b):
    run=ws.data['auto_runs'][b['run']];entry=next(e for e in run['episodes'] if e['episode_id']==b['episode']);job=ws.data['jobs'][entry['job']]
    patch=copy.deepcopy(b['patch']);request=digest([run['id'],entry['episode_id'],b.get('request_id') or patch]);old=ws.data.setdefault('auto_revision_requests',{}).get(request)
    if old and old.get('patch_sha256')!=digest(patch):raise Conflict('Revision request ID reused with a different patch')
    if old:return {**copy.deepcopy(old),'replayed':True}
    if b.get('revision') is not None and b['revision']!=job['revision']:raise Conflict('Episode revision changed')
    if set(patch) == {'demo'}:
        return revise_demo(ws,run,entry,job,patch['demo'],b.get('revision'),request,digest(patch))
    if set(patch) == {'passage'}:
        import creator_editor
        body = patch['passage']
        if not isinstance(body, dict) or type(b.get('revision')) is not int or set(body) - {'export','sha256','beat','cues','asset'}:
            raise ValueError('Provide --revision and a passage bound to the saved export.')
        changed = creator_editor.revise(ws, {**body, 'id':job['id'], 'revision':b['revision']})
        answer = dict(run_id=run['id'], episode_id=entry['episode_id'], **changed,
                      patch_sha256=digest(patch), preset_changed=False)
        ws.data['auto_revision_requests'][request] = answer
        ws.save()
        return answer
    if 'round' in patch or 'choice' in patch:
        if set(patch)!={'round','choice'}:raise ValueError('Change a scene choice separately from mix settings')
        r=lib.migrate(ws)['rounds'][patch['round']]
        if r['job']!=job['id']:raise ValueError('Scene belongs to another episode')
        studio.select(ws,dict(round=r['id'],choice=patch['choice'],scope='scene',reviewer='CLI episode directive',reviewer_kind='agent',consent_train=False,note='Explicit terminal choice; not a human watch/listen attestation'))
        rounds=job.get('series_selection',{}).get('rounds',[r['id']]);studio.apply_choices(ws,dict(rounds=rounds,revision=job['revision']));entry.pop('fingerprint',None)
        if 'passage_revision' in entry:entry.update(passage_revision=job['revision'],status='DRAFT')
        answer=dict(run_id=run['id'],episode_id=entry['episode_id'],revision=job['revision'],status='DRAFT',preset_changed=False,next_action='resume this run to render and QC a new master')
        answer['patch_sha256']=digest(b['patch']);ws.data['auto_revision_requests'][request]=answer;ws.save();return answer
    if 'when_quote' in patch:
        quote=lib.text(patch.pop('when_quote'),240);delta=patch.pop('music_delta_db',None)
        import creator_editor
        matches=[c for c in creator_editor.caption_cues(job['settings']['script']) if quote.casefold() in c['text'].casefold()]
        if len(matches)!=1:raise ValueError('Scoped music needs one unique timed phrase in this episode; supply timed captions or a more specific quote')
        if type(delta) not in (int,float) or not -24<=delta<=6:raise ValueError('Use a bounded music_delta_db of -24…6')
        cue=matches[0];automation=copy.deepcopy(job['settings'].get('music_automation',[]));automation.append(dict(source_range=[cue['start'],cue['end']],gain_db=delta,reason='Explicit episode-only request: '+quote));patch['music_automation']=automation
    allowed={'music_gain_db','music_mode','music_track','music_automation','style','caption_position'}
    if set(patch)-allowed:raise ValueError('Unsupported episode setting; use a declared scene choice or scoped music/caption patch')
    config=style_config(run['request'],ws)
    mapped={'style':'caption_style'}
    for k,v in patch.items():
        key=mapped.get(k,k);value='built_in' if k=='music_mode' and v in ('auto','my_track') else v
        if key in config['locked_fields'] and value!=config['params'][key]:raise ValueError('Episode setting changes locked preset '+key+'; use a scoped music cue or explicitly fork the preset')
    ws.update([job['id']],patch,{job['id']:job['revision']});job.setdefault('auto_manual_settings',{}).update(copy.deepcopy(patch));entry.pop('fingerprint',None);entry['manual_settings']=copy.deepcopy(patch);ws.save()
    if 'passage_revision' in entry:entry.update(passage_revision=job['revision'],status='DRAFT')
    # Other completed episodes keep their exact export IDs and hashes.
    answer=dict(run_id=run['id'],episode_id=entry['episode_id'],revision=ws.data['jobs'][job['id']]['revision'],status='DRAFT',next_action='resume this run to export a new version',preset_changed=False)
    answer['patch_sha256']=digest(b['patch']);ws.data['auto_revision_requests'][request]=answer;ws.save();return answer

def library(ws):
    import motion_catalog
    return dict(presets=lib.snapshot(ws)['styles'],components=motion_catalog.inventory(),runs=[dict(id=r['id'],status=r['status'],episodes=len(r['episodes'])) for r in ws.data.get('auto_runs',{}).values()])
