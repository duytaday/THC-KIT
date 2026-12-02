"""Local episode adapter for the immutable QTC Finance workflow."""
import copy
import json
import math
import subprocess
from fractions import Fraction
from pathlib import Path

from engine import media
from navy_plan import digest, read, rounded

ROOT = Path(__file__).parent / 'navy_assets' / 'finance-v6-0.2.0'
BRIDGE = Path(__file__).with_name('finance_v6_bridge.cjs')
LOCK = '3eb86d9975887e9ce9dd17587134fb7a8b5dbfb9578aac16eceb1576d72c6c73'
ID = 'thc-qtc-finance-v6@0.2.0'
THEME = dict(id=ID, canvas=[720,1280], fps=30,
             audio=dict(target_lufs=-16, range_lufs=[-17,-15], max_dbtp=-1.8))


def node_events(scenes):
    data = subprocess.check_output(['node',str(BRIDGE),'events'],input=json.dumps(scenes).encode(),
                                   **media.launch_options())
    return json.loads(data)


def preflight():
    if media.sha(ROOT/'CHECKSUMS.json') != LOCK:
        raise ValueError('TEMPLATE_LOCK_CHANGED')
    for name, signature in read(ROOT/'CHECKSUMS.json').items():
        if not name.startswith('preview/') and media.sha(ROOT/name) != signature:
            raise ValueError('PACKAGE_CHANGED '+name)
    node_events([])  # loads native canvas and registers shipped fonts
    return dict(package=ID, checksums=LOCK, native_canvas=True)


def validate_schema(value, spec, name="brief"):
    types={"string":str,"integer":int,"array":list,"object":dict}
    if ("type" in spec and type(value) is not types[spec["type"]]) or ("const" in spec and value!=spec["const"]) or ("enum" in spec and value not in spec["enum"]):
        raise ValueError("INVALID_FIELD "+name)
    if isinstance(value,dict):
        if set(spec.get("required",[]))-set(value):
            raise ValueError("MISSING_FIELDS "+name)
        for key,item in value.items():
            sub=spec.get("properties",{}).get(key,spec.get("additionalProperties",True))
            if sub is False:raise ValueError("UNKNOWN_FIELD "+name+"."+key)
            if isinstance(sub,dict):validate_schema(item,sub,name+"."+key)
    if isinstance(value,list):
        if len(value)<spec.get("minItems",0):raise ValueError("TOO_FEW_ITEMS "+name)
        for item in value:validate_schema(item,spec.get("items",{}),name+"[]")


def speech_cut_profile():
    return read(ROOT.parent/'qtc-navy-speech-cuts-1.0.0.json')


def adapter_workflow():
    workflow = read(ROOT/'workflow.json')
    introduction = next(role for role in workflow['roles'] if role['id'] == 'introduction')
    introduction['components'].append('intro')
    introduction['referenceIntro'] = 'Use intro for an episode-bound hypothetical cash amount and horizon. Supply factId and question. Use brand_intro for the identity and specialties sequence.'
    workflow['styleProfile'] = speech_cut_profile()
    return workflow


def request(packet):
    preflight()
    return dict(template=ID, episode=packet['episode'], source_sha256=packet['source_sha256'],
                transcript_sha256=packet['transcript_sha256'], spans=packet['spans'],
                schema=read(ROOT.parent/'finance-v6-brief.schema.json'),
                workflow=adapter_workflow(), components=read(ROOT/'template.json')['catalog'])


def numbers(fact):
    principal,rate,years=(fact[k] for k in ('principal','rate','years'))
    if (type(years) is not int or not 2<=years<=30 or type(principal) not in (int,float)
        or not math.isfinite(principal) or principal<=0 or type(rate) not in (int,float) or not 0<rate<=.3):
        raise ValueError('INVALID_SCENARIO')
    return [dict(label=f'Năm {year}',value=round(principal/(1+rate)**year)) for year in range(years+1)]


def compile_episode(packet,brief):
    check=preflight()
    validate_schema(brief,read(ROOT.parent/"finance-v6-brief.schema.json"))
    if brief['template']!=ID or packet['style_lock']!=LOCK or brief['episode']!=packet['episode'] or any(
            brief[k]!=packet[k] for k in ('source_sha256','transcript_sha256')):
        raise ValueError('EPISODE_BINDING_MISMATCH')
    if packet['cut_policy']!='continuous' or not packet['transcript_sha256']:
        raise ValueError('CONTINUOUS_ALIGNED_TRANSCRIPT_REQUIRED')
    workflow=adapter_workflow()
    catalog=read(ROOT/'template.json')['catalog']
    roles={r['id']:r['components'] for r in workflow['roles']}
    assets=brief['assets']
    facts=brief['facts']
    profile = workflow['styleProfile'] if brief.get('styleProfile') else None
    available={name for name,a in assets.items() if a.get('provenance') and a.get('license')
               and Path(a['path']).is_file() and media.sha(Path(a['path']))==a['sha256']}
    total=rounded(Fraction(packet['source']['duration'])*30)
    scenes=[]; blockers=[]; cursor=0; order=[]; ids=set()
    for row in brief['scenes']:
        sid,role,component,span=(row[k] for k in ('id','role','component','span'))
        if sid in ids or not sid or not row['reason'].strip() or span not in packet['spans']:
            raise ValueError('INVALID_SCENE_OR_TRANSCRIPT_ANCHOR')
        ids.add(sid)
        if role in roles:
            if component not in roles[role]:
                raise ValueError('COMPONENT_ROLE_MISMATCH '+sid)
            if not order or order[-1]!=role:
                order.append(role)
        elif (role,component) not in [('cutaway','broll'),('presenter','presenter')]:
            raise ValueError('UNKNOWN_ROLE '+sid)
        end=row['endFrame']
        if type(end) is not int or not cursor<end<=total:
            raise ValueError('INVALID_SCENE_RANGE '+sid)
        anchor=packet['spans'][span]
        if rounded(Fraction(anchor['end'])*30)<=cursor or rounded(Fraction(anchor['start'])*30)>=end:
            raise ValueError('WRONG_ANCHOR_OCCURRENCE '+sid)
        p=copy.deepcopy(row['props'])
        camera_beats = p.pop('cameraBeats', None)
        if camera_beats is not None:
            maximum = {'intro':1.15,'cta':1.15,'presenter':1.15,'broll':1.15,
                       'chart_demo':1.18,'explain':1.32}.get(component, 0)
            last = -1
            if not isinstance(camera_beats,list) or not camera_beats:
                raise ValueError('INVALID_CAMERA_BEATS '+sid)
            for beat in camera_beats:
                if not isinstance(beat,dict) or set(beat)!={'startFrame','fromZoom','toZoom','center'}:
                    raise ValueError('INVALID_CAMERA_BEAT '+sid)
                start,center = beat['startFrame'],beat['center']
                if (type(start) is not int or not last < start < end-cursor or (last==-1 and start!=0)
                    or not isinstance(center,list) or len(center)!=2
                    or not all(type(n) in (int,float) and 0<=n<=1 for n in center)
                    or not all(type(n) in (int,float) and 1<=n<=maximum for n in (beat['fromZoom'],beat['toZoom']))):
                    raise ValueError('INVALID_CAMERA_BEAT '+sid)
                last=start
        if profile and component=='chart_demo' and facts.get(row.get('factId'),{}).get('formula')==profile['demo']['requiresFormula']:
            p.update(treatment=profile['demo']['treatment'], pacing=profile['demo']['pacing'])
        problems=[]; asset_ids=dict(row.get('assetIds',{}))
        if set(p)&{'crop','presenterCrop','angle','sourceAngle'}:
            raise ValueError('UNVERIFIED_CAMERA_SOURCE '+sid)
        for key in ('camera','presenterCamera'):
            cam=p.get(key,{})
            center = cam.get('center', [.5,.5]) if isinstance(cam,dict) else None
            if (not isinstance(center,list) or len(center)!=2 or
                not all(type(v) in (int,float) and 0<=v<=1 for v in center) or
                not set(cam)<= {'fromZoom','toZoom','center'} or
                not all(type(cam.get(k,1)) in (int,float) and 1<=cam.get(k,1)<=1.15 for k in ('fromZoom','toZoom'))):
                raise ValueError('INVALID_CAMERA_PROFILE')
        if component=='intro':
            fact = facts.get(row.get('factId'), {})
            amount, years = fact.get('principal'), fact.get('years')
            if (fact.get('classification')!='HYPOTHETICAL' or not fact.get('spans') or
                any(k not in packet['spans'] for k in fact['spans']) or
                type(amount) not in (int,float) or not math.isfinite(amount) or amount<=0 or
                type(years) is not int or years<=0 or not fact.get('unit') or
                not isinstance(p.get('question'),str) or not p['question'].strip()):
                problems.append('INTRO_SCENARIO_REQUIRED')
            else:
                unit = fact['unit']
                if unit=='triệu đồng' and amount>=1000 and amount%1000==0:
                    amount, unit = amount/1000, 'tỷ đồng'
                number = format(amount, ',f').rstrip('0').rstrip('.').translate(str.maketrans(',.','.,'))
                brand = workflow['brand']
                margin = p.get('edgeMargin',0)
                if type(margin) not in (float,int) or not 0<=margin<=.12:
                    raise ValueError('INVALID_INTRO_EDGE_MARGIN')
                intro_framing = {'framing': 'editorial-shots'} if p.get('framing')=='editorial-shots' else {}
                p = dict(**intro_framing,question=p['question'],camera=p.get('camera',{}),edgeMargin=margin,name=brand['name'],
                         role=brand['role'].split()[0]+' · '+' · '.join(s.title() for s in brand['specialties'] if s.startswith('QUANT ')),
                         amountLabel=f'{number} {unit}',horizonLabel=f'{years} NĂM',endLabel=f'{years} NĂM SAU')
        if component=='brand_intro':
            for key in ('name','role','specialties'):
                p[key]=workflow['brand'][key]
        if component=='cta' and (not isinstance(p.get('question'),list) or len(p['question'])!=2 or
                                 not row.get('actionSpans') or any(k not in packet['spans'] for k in row['actionSpans'])):
            problems.append('CTA_VOICE_ANCHOR_REQUIRED')
        if component=='cta' and not problems:
            words=' '.join(packet['spans'][k]['text'] for k in row['actionSpans']).casefold()
            if not all(word in words for word in ('bình luận','theo dõi')):
                problems.append('SPOKEN_ACTIONS_MISSING')
        if component=='explain' and (not p.get('title') or len(p.get('steps',[]))!=3 or
                                     not all(i.get('title') and i.get('detail') for i in p['steps'])):
            problems.append('THREE_STEPS_REQUIRED')
        if component=='broll':
            fit=row.get('selection',{})
            if not (type(fit.get('score')) is int and 4<=fit['score']<=5 and
                    all(fit.get(k) for k in ('keyword','concept','reason')) and 'broll' in asset_ids):
                problems.append('BROLL_FIT_OR_SOURCE_REQUIRED')
        if role=='demo':
            fact=facts.get(row.get('factId'),{})
            classification=fact.get('classification')
            if not fact.get('spans') or any(k not in packet['spans'] for k in fact['spans']):
                problems.append('CLAIM_TRANSCRIPT_REQUIRED')
            if classification=='HISTORICAL':
                evidence=fact.get('evidence',{})
                if not (evidence.get('source') and evidence.get('period') and evidence.get('unit')
                        and evidence.get('file') and Path(evidence['file']).is_file()
                        and media.sha(Path(evidence['file']))==evidence.get('sha256') and evidence.get('verified') is True):
                    problems.append('HISTORICAL_EVIDENCE_REQUIRED')
                p.update(source=evidence.get('source'),period=evidence.get('period'),evidenceId=evidence.get('sha256'))
            elif classification!='HYPOTHETICAL':
                problems.append('CLASSIFICATION_REQUIRED')
            if classification=='HISTORICAL' and not problems:
                verified=read(Path(evidence['file']))
                fields=('metric','displayValue','comparator') if component=='fact' else ('points','unit')
                if (any(fact.get(k)!=verified.get(k) for k in fields) or
                    any(evidence[k]!=verified.get(k) for k in ('source','period','unit'))):
                    problems.append('EVIDENCE_VALUES_DO_NOT_MATCH')
            p['classification']=classification
            if component=='chart_demo':
                data_only = (p.get('artDirection')=='keyword-ledger' and p.get('treatment')=='basket-window' and
                             fact.get('formula')=='discount_purchasing_power' and classification=='HYPOTHETICAL')
                if not all(k in fact for k in ('unit','title')) or (not data_only and not p.get('imageKeys')):
                    problems.append('CHART_INPUT_OR_IMAGE_REQUIRED')
                elif fact.get('formula')=='discount_purchasing_power':
                    p.update(title=fact['title'],unit=fact['unit'],points=numbers(fact))
                elif fact.get('points'):
                    p.update(title=fact['title'],unit=fact['unit'],points=fact['points'])
                else:
                    problems.append('CHART_DATA_REQUIRED')
                if p.get('treatment')=='basket-window' and (classification!='HYPOTHETICAL' or
                        fact.get('formula')!='discount_purchasing_power' or not p.get('points') or
                        p['points'][0]['value']<=0):
                    problems.append('PURCHASING_POWER_SCENARIO_REQUIRED')
                if any(k not in asset_ids for k in p.get('imageKeys',[])):
                    problems.append('CHART_IMAGE_MISSING')
            if component in ('cash','inflation','purchasing_power'):
                if classification!='HYPOTHETICAL' or not all(k in fact for k in ('principal','rate','years')):
                    problems.append('SCENARIO_REQUIRED')
                else:
                    numbers(fact); p['scenario']={k:fact[k] for k in ('principal','rate','years')}
                if ('usd' if component=='cash' else 'goods') not in asset_ids:
                    problems.append('DEMO_ASSET_REQUIRED')
            if component=='fact':
                if classification!='HISTORICAL' or not all(fact.get(k) for k in ('metric','displayValue','comparator')):
                    problems.append('FACT_CARD_DATA_REQUIRED')
                else:
                    p.update({k:fact[k] for k in ('metric','displayValue','comparator')})
        if component=='purchasing_power' and role=='explanation':
            fact=facts.get(row.get('factId'),{})
            if fact.get('classification')!='HYPOTHETICAL' or not all(k in fact for k in ('principal','rate','years')) or 'goods' not in asset_ids:
                problems.append('SCENARIO_AND_GOODS_REQUIRED')
            else:
                numbers(fact)
                p['scenario']={k:fact[k] for k in ('principal','rate','years')}
        if any(i not in available for i in asset_ids.values()):
            problems.append('ASSET_OR_RIGHTS_MISSING')
        duration=end-cursor
        if component in catalog and duration<catalog[component]['minimumFrames']:
            problems.append('INSUFFICIENT_READ_TIME')
        if len(row['headline'])!=2 or not all(isinstance(v,str) and v.strip() for v in row['headline']):
            raise ValueError('TWO_HEADLINE_LINES_REQUIRED')
        transition=row.get('transition',{'kind':'cut','frames':0})
        if (transition['kind'] not in ('cut','panel','focus') or type(transition['frames']) is not int
            or not 0<=transition['frames']<duration or
            (transition['kind']=='cut' and transition['frames']!=0) or
            (transition['kind']!='cut' and (not cursor or transition['frames']<2))):
            raise ValueError('INVALID_TRANSITION '+sid)
        if problems:
            blockers.append(dict(scene=sid,source_frame=cursor,span=span,reasons=problems))
            component='presenter'; p={}; asset_ids={}
        phase=catalog.get(component,{'range':[0,1]})['range']
        time_map=row.get('timeMap',[[0,phase[0]],[duration,phase[1]]]) if not problems else [[0,0],[duration,1]]
        speech = row.get('speechSpans')
        if component == 'explain' and 'allocationCues' in p:
            cue_names = ('allocate','deposit','stock','bond','property','return','risk','liquidity')
            cues = p['allocationCues']
            if not isinstance(cues,dict) or set(cues)!=set(cue_names):
                raise ValueError('INVALID_ALLOCATION_CUES '+sid)
            beat_frames={}
            for key in cue_names:
                cue=cues[key]
                anchor=packet['spans'].get(cue.get('span')) if isinstance(cue,dict) else None
                phrase=cue.get('phrase','') if isinstance(cue,dict) else ''
                words=anchor['text'].casefold().split() if anchor else []
                tokens=phrase.casefold().split() if isinstance(phrase,str) else []
                matches=[i for i in range(len(words)) if tokens and words[i:i+len(tokens)]==tokens]
                if len(matches)!=1:
                    raise ValueError('UNBOUND_ALLOCATION_PHRASE '+key)
                t0,t1=Fraction(anchor['start']),Fraction(anchor['end'])
                beat_frames[key]=rounded(30*(t0+(t1-t0)*matches[0]/len(words)))-cursor
            frames=list(beat_frames.values())
            if not (0 <= frames[0] and all(a < b for a,b in zip(frames,frames[1:])) and frames[-1]<duration):
                raise ValueError('INVALID_ALLOCATION_ORDER '+sid)
            p['allocationFrames']=beat_frames
            time_map=[[0,0],[frames[0],.4],[beat_frames['return'],1.55],[beat_frames['risk'],2.7],[duration,5]]
            if frames[0]==0:
                time_map=time_map[1:]
        quick_demo = p.get('pacing') == 'cut-sequence'
        if quick_demo and (component != 'chart_demo' or p.get('treatment') != 'basket-window' or speech is None):
            raise ValueError('CUT_SEQUENCE_REQUIRES_ANCHORED_BASKET '+sid)
        if component == 'chart_demo' and p.get('treatment') == 'basket-window' and speech is not None:
            beats = ('horizon', 'inflation', 'result', 'interpretation')
            if not isinstance(speech, dict) or set(speech) != set(beats) or any(
                    speech[b] not in packet['spans'] for b in beats):
                raise ValueError('INVALID_BASKET_SPEECH_SPANS '+sid)
            frames = [rounded(Fraction(packet['spans'][speech[b]]['start'])*30)-cursor for b in beats]
            if not 0 < frames[0] < frames[1] < frames[2] < frames[3] < duration:
                raise ValueError('INVALID_BASKET_SPEECH_ORDER '+sid)
            p['speechFrames'] = dict(zip(beats, frames))
            p['horizonLabel'] = f"{fact['years']} năm"
            if quick_demo:
                horizon, inflation, result, interpretation = frames
                cuts = [0, horizon, inflation, (inflation+result)//2, result, interpretation,
                        (interpretation+duration)//2]
                if min(b-a for a,b in zip(cuts, cuts[1:]+[duration])) < 24:
                    raise ValueError('CUT_SEQUENCE_INSUFFICIENT_READ_TIME '+sid)
                p['shotStarts'] = cuts
                p['annualRate'] = fact['rate']
            time_map = [[0, phase[0]], [frames[1], 0.6], [frames[2], 3.4], [duration, phase[1]]]
        scenes.append(dict(id=sid,role=role,component=component,requestedComponent=row['component'],durationFrames=duration,
                           span=span,occurrence=span,source_frames=[cursor,end],output_frames=[cursor,end],
                           headline=row['headline'],props=p,timeMap=time_map,assetIds=asset_ids,transition=transition,
                           reason=row['reason'],selection=row.get('selection'),presenter=component=='explain'))
        if camera_beats and not problems:
            scenes[-1]['cameraBeats'] = camera_beats
        cursor=end
    # Demo/explanation may repeat between the opening and closing actions.
    if cursor!=total or not order or order[0]!='introduction' or order[-1]!='cta' or not all(
        s in ('demo','explanation') for s in order[1:-1]) or order[1:3]!=['demo','explanation']:
        raise ValueError('INCOMPLETE_EPISODE_OR_ROLE_ORDER')
    if not any(s['component']=='chart_demo' for s in scenes):
        blockers.append(dict(reasons=['REQUIRED_CHART_MISSING']))
    if profile:
        for scene in scenes:
            scene['styleProfile'] = profile['id']
            scene['showScenarioBadge'] = profile['showScenarioBadge']
    if (profile['headerPolicy'] if profile else brief.get('headerPolicy')) == 'fixed-opening-hook':
        for scene in scenes:
            scene['fixedHook'] = list(scenes[0]['headline'])
    events=[]
    for scene,cues in zip(scenes,node_events(scenes)):
        start=scene['output_frames'][0]
        if scene['transition']['kind']!='cut':
            cues.append(dict(id=scene['id']+':transition',localFrame=0,sound=scene['transition']['kind']))
        for cue in cues:
            frame=start+cue['localFrame']
            events.append(dict(id=cue['id'],cue=cue['sound'],local_frame=cue['localFrame'],
                               output_frame=frame,output_sample=frame*1600))
    plan=dict(template=ID,style_lock=LOCK,episode=packet['episode'],source_sha256=packet['source_sha256'],
              transcript_sha256=packet['transcript_sha256'],facts=facts,assets=assets,scenes=scenes,
              events=events,review_status='DRAFT',brief=brief)
    timeline=dict(plan_hash=digest(plan),style_lock=LOCK,source_sha256=packet['source_sha256'],
                  scenes=scenes,events=events,frames=total,source_end_frame=total,max_tail_pad_samples=4800,
                  blockers=blockers,hooks=dict(preflight=check,semantic={'roles':order,'anchors':[s['span'] for s in scenes]},
                  facts={'claims':list(facts),'blockers':blockers},timeline={'fps':30,'samples_per_frame':1600}))
    return plan,timeline
