"""Evidence-first reverse editing on Cutroom's existing media and render pipeline."""
import argparse
import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import sys

from engine import media, references
from revisions import digest

HERE = Path(__file__).parent
FORMAT = 'thc-reverse-evidence/1'
PACK = 'thc-reverse-style-candidate/1'
MEDIA_TYPES = {'.mp4', '.mov', '.webm', '.mkv', '.m4v'}
KINDS = {'visually_observed', 'model_inferred', 'measured'}
COMPONENT = 'source-comparison@1'
ASSETS = HERE / 'reverse_edit_assets'


def load(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def finite(number):
    return type(number) in (int, float) and math.isfinite(number)


def source_span(start, end, duration):
    if not finite(start) or not finite(end) or not 0 <= start < end <= duration:
        raise ValueError('Evidence interval must be finite and inside the original recording.')
    return [start, end]


def tool_version(name):
    proc = subprocess.run([name, '-version'], capture_output=True, text=True, timeout=15,
                          **media.launch_options())
    if proc.returncode or not proc.stdout:
        raise ValueError(f'{name} is unavailable.')
    return proc.stdout.splitlines()[0]


def measure_source(path, folder, full, focus, tools):
    from reference_motion import contact_sheet

    checksum = media.sha(path)
    video = media.stream(path, 'video')
    seconds = media.duration(video)
    windows = [source_span(t[0], t[1], seconds) for t in focus]
    if any(b-a > 8 for a,b in windows):
        raise ValueError('Focus windows may span up to 8 seconds each.')
    key = digest([FORMAT, checksum, full, windows, tools, media.sha(__file__),
                  media.sha(Path(references.__file__)), media.sha(HERE/'reference_motion.py')])
    cache = folder / key
    record = cache / 'evidence.json'
    if record.is_file():
        cached = load(record)
        if cached['source_sha256'] == checksum and all((cache / a['artifact']).is_file()
           and media.sha(cache / a['artifact']) == a['sha256'] for a in cached['visual_samples']):
            return {**cached, 'source_path':str(path), 'cache_key':key, 'cache_hit':True}
    cache.mkdir(parents=True, exist_ok=True)
    measured = references.analyze(path, seconds, full=full)
    if measured['source_sha256'] != checksum:
        raise ValueError('Source changed during analysis.')
    # Broad samples make no claim about frames between them. Focus strips retain original PTS.
    ranges = [(0, min(4,seconds)), (max(0,seconds/2-2), min(seconds,seconds/2+2)),
              (max(0,seconds-4), seconds)]
    sampling = [(a,b,2,'overview') for a,b in dict.fromkeys(ranges)]
    sampling.extend((a,b,4,'focus') for a,b in windows)
    visuals = []
    for i,(a,b,hz,coverage) in enumerate(sampling,1):
        p = cache / f'frames-{i}.jpg'
        sheet = contact_sheet(path, p, a, b, hz, 180, 8, 4)
        visuals.append(dict(id=f'{checksum[:12]}-visual-{i}', kind='measured', range=[a,b],
                            pts=sheet['source_pts_seconds'], artifact=p.name, sha256=sheet['image_sha256'],
                            method='decode original PTS; sample pictures', coverage=coverage))
    try:
        loudness = media.loudness(path, allow_silent=True)
        loudness = {k:v for k,v in loudness.items() if finite(v)}
    except (ValueError, OSError):
        loudness = {}
    if media.sha(path) != checksum:
        raise ValueError('Source changed during analysis.')
    observed = dict(source_sha256=checksum, duration=seconds, width=video['width'], height=video['height'],
                    time_base=video['time_base'], average_fps=video['avg_frame_rate'],
                    visual_samples=visuals, shot_candidates=measured['observations'],
                    audio=dict(status='MEASURED' if loudness else 'NOT_MEASURED', measurements=loudness,
                               listening='UNVERIFIED_LISTENING', source='mixed audio'),
                    skipped=['automatic OCR', 'audio stem separation', 'explicit motion classification'])
    media.write_json(record, observed)
    return {**observed,'source_path':str(path),'cache_key':key,'cache_hit':False}


def reverse(args):
    root = args.references.resolve(strict=True)
    out = args.output.resolve()
    if not root.is_dir() or out == root or root in out.parents:
        raise ValueError('Reference folder and analysis outputs must be separate.')
    focus = load(args.focus) if args.focus else {}
    if not isinstance(focus, dict):
        raise ValueError('Focus must map local filenames to source time ranges.')
    tools = {name:tool_version(name) for name in ('ffmpeg','ffprobe')}
    sources, duplicates, errors = [], [], []
    seen = set()
    for source in sorted(root.iterdir()):
        if source.is_symlink() or not source.is_file() or source.suffix.lower() not in MEDIA_TYPES:
            continue
        try:
            checksum = media.sha(source)
            if checksum in seen:
                duplicates.append(dict(filename=source.name,sha256=checksum))
                continue
            row = measure_source(source, out/'evidence', args.full, focus.get(source.name, []), tools)
            row['source_group'] = args.group
            if args.asr_workspace:
                import speech
                try:
                    t = speech.load_or_transcribe(args.asr_workspace, dict(path=str(source)), language=args.language)
                    if t['source_sha256'] != checksum:
                        raise ValueError('ASR returned a different source hash.')
                    transcript = out/'evidence'/row['cache_key']/'transcript.srt'
                    transcript.write_text(t['srt'], encoding='utf8')
                    row['transcript'] = dict(artifact=transcript.name, sha256=media.sha(transcript), status='ASR_DRAFT')
                except (ValueError, OSError, subprocess.SubprocessError) as ex:
                    row['transcript'] = dict(status='NOT_MEASURED', reason=str(ex))
            else:
                row['transcript'] = dict(status='NOT_REQUESTED')
            sources.append(row)
            seen.add(checksum)
        except (ValueError, OSError, KeyError, TypeError, IndexError, subprocess.SubprocessError) as ex:
            errors.append(dict(filename=source.name, error=str(ex)))
    if not sources:
        raise ValueError('No reference could be decoded: ' + json.dumps(errors, ensure_ascii=False))
    report = dict(format=FORMAT, state='ANALYZED', backend='THC FFmpeg native', version=media.sha(__file__),
                  tools=tools, split='development', source_group=args.group, sha_group=digest(sorted(seen)),
                  local_preprocessing=True, inference_route='optional local ASR; editorial interpretation separate',
                  measured_peak_memory=None, sources=sources, duplicates=duplicates, errors=errors,
                  human_approved=False, rag_eligible=False, training_eligible=False)
    target = out/'reference-evidence.json'
    media.write_json(target, report)
    return dict(report=str(target), unique=len(sources), duplicates=len(duplicates),
                errors=errors, cache_hits=sum(r['cache_hit'] for r in sources), state='ANALYZED')


def inspect(args):
    doc = load(args.evidence)
    if doc.get('format') != FORMAT:
        raise ValueError('Choose a THC reverse-evidence/1 package.')
    rows = doc['sources']
    if args.sha256:
        rows = [r for r in rows if r['source_sha256'] == args.sha256]
        if not rows:
            raise ValueError('Source hash not found.')
    return {**doc,'sources':rows}


def candidate(args):
    doc = load(args.evidence)
    if doc.get('format') != FORMAT or doc.get('split')!='development':
        raise ValueError('Use a development THC evidence package.')
    sources = {r['source_sha256']:r for r in doc['sources']}
    source = load(args.rules)
    if not isinstance(source, list) or not source:
        raise ValueError('Supply rules with explicit observations, trigger and counterexample.')
    rules = []
    ids = set()
    for rule in source:
        for field in ('id','statement','trigger','counterexample','proposal'):
            if not isinstance(rule.get(field),str) or not rule[field].strip():
                raise ValueError('Each rule needs id, statement, trigger, counterexample and proposal.')
        if rule['id'] in ids:
            raise ValueError('Rule identifiers must be unique.')
        if rule.get('component') != COMPONENT:
            raise ValueError('The installed reconstruction supports source-comparison@1.')
        ids.add(rule['id'])
        observed = rule.get('evidence',[])
        if not observed:
            raise ValueError('Each proposal must refer to at least one observed sample.')
        for entry in observed:
            row = sources[entry['source_sha256']]
            span = source_span(*entry['range'],row['duration'])
            sample = next((q for q in row['visual_samples'] if q['id']==entry['sample_id']), None)
            if (sample is None or not any(span[0]<=t<=span[1] for t in sample['pts'])
                    or entry.get('kind') not in KINDS or not entry.get('observed')):
                raise ValueError('Each observation needs a matching sampled PTS, method and description.')
            image = args.evidence.parent/'evidence'/row['cache_key']/sample['artifact']
            if media.sha(image) != sample['sha256']:
                raise ValueError('Observation evidence changed after analysis.')
        rules.append(dict(id=rule['id'],statement=rule['statement'],trigger=rule['trigger'],
                          counterexample=rule['counterexample'],proposal=rule['proposal'],evidence=observed,
                          component=COMPONENT,confidence='provisional',review_status='NEEDS_REVIEW'))
    import series_library as lib
    preset = load(args.preset)
    lib.params(preset['params'])
    if type(preset.get('version')) is not int or preset['version']<1:
        raise ValueError('Specify a positive preset version.')
    result = dict(format=PACK, state='CANDIDATE', name=lib.text(preset['name']), version=preset['version'],
                  evidence_sha256=media.sha(args.evidence), rules=rules, preset=preset,
                  component=dict(id=COMPONENT, profile='9:16', frames=120, fps=30,
                                 files={name:media.sha(ASSETS/name) for name in ('comparison.tsx','render.mjs')}),
                  approval=None, locked=False, training_eligible=False, rag_eligible=False)
    if args.extraction_library:
        from reverse_extract import SCHEMA, served_media
        extracted = load(args.extraction_library)
        if extracted.get('format')!=SCHEMA or not args.extracted_id:
            raise ValueError('Supply a reference extraction library and a candidate ID.')
        clip = extracted['components'][args.extracted_id]
        parent = extracted['excerpts'][clip['source_excerpt_id']]
        if (clip['kind'] not in ('animation','graphic') or clip['review_status']=='STALE_SOURCE'
            or not clip['usable_for_analysis'] or clip['usable_for_direct_edit']
            or not any(x['source_sha256']==clip['source_sha256'] and
                       clip['source_range'][0]<=x['range'][0]<x['range'][1]<=clip['source_range'][1]
                       for rule in rules for x in rule['evidence'])):
            raise ValueError('The extracted component does not support the cited comparison.')
        if media.sha(parent['source_locator'])!=clip['source_sha256']:
            raise ValueError('Reference changed. Rebuild analysis and extraction.')
        file=served_media(args.extraction_library.parent,clip['media']['file'])
        if media.sha(file)!=clip['media']['sha256']:
            raise ValueError('Extracted media changed after review.')
        result['extraction_lineage']=dict(source_sha256=clip['source_sha256'],
             parent_excerpt=clip['source_excerpt_id'], reference_component=clip['id'],
             extraction_class=clip['extraction_class'], region=clip['region'],
             source_interval=clip['source_range'], extracted_sha256=clip['media']['sha256'],
             usable_for_direct_edit=False)
    if args.preview or args.transfer:
        if not args.preview or not args.transfer or 'extraction_lineage' not in result:
            raise ValueError('Supply both renders and bind the extracted reference component.')
        result['previews'] = {}
        for kind,path in [('equivalent',args.preview),('transfer',args.transfer)]:
            receipt = load(path)
            if receipt['component']!=COMPONENT or media.sha(receipt['clip'])!=receipt['sha256']:
                raise ValueError('Recorded Remotion preview does not match its media.')
            result['previews'][kind] = receipt
        if result['previews']['equivalent']['props_sha256']==result['previews']['transfer']['props_sha256']:
            raise ValueError('Transfer requires a distinct payload.')
        result['state']='RECONSTRUCTED_NEEDS_REVIEW'
    args.output.parent.mkdir(parents=True, exist_ok=True)
    media.write_json(args.output,result)
    return dict(pack=str(args.output), name=result['name'], state=result['state'], rules=len(rules))


def render_component(args):
    node = shutil.which('node')
    if node is None:
        raise ValueError('Install Node and supply the pinned Remotion runtime.')
    cmd = [node, str(ASSETS/'render.mjs'),str(args.runtime.resolve(strict=True)),
           str(args.browser.resolve(strict=True)),str(args.props.resolve(strict=True)),str(args.output.resolve())]
    if args.stills:
        cmd.append('stills')
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', timeout=360,
                          **media.launch_options())
    if proc.returncode:
        raise ValueError('Remotion did not finish: ' + proc.stderr[-1500:])
    v = media.stream(args.output, 'video')
    if (v['width'],v['height'])!=(1080,1920) or abs(media.duration(v)-4)>.034:
        raise ValueError('Unexpected comparison output profile or duration.')
    receipt = dict(renderer='Remotion 4.0.484', component=COMPONENT, clip=str(args.output.resolve()),
                   sha256=media.sha(args.output), props_sha256=media.sha(args.props), state='RENDERED',
                   review_status='NEEDS_REVIEW')
    media.write_json(args.output.with_suffix('.receipt.json'),receipt)
    return receipt


def apply(args):
    import headless_cli
    return headless_cli.run(['auto-edit','--inputs',str(args.inputs),'--manifest',str(args.manifest),
          '--preset',args.preset,'--creator',args.creator,'--domain','finance','--profile','9:16',
          '--workspace',str(args.workspace),'--out',str(args.output),'--no-remember','--json'])


def evaluate(args):
    result = load(args.result)
    if len(result.get('episodes',[])) != 1:
        raise ValueError('Supply the structured result from a one-episode development run.')
    row = result['episodes'][0]
    master = Path(row['output_path'])
    q = load(row['qc_path'])
    rendered = media.stream(master,'video')
    decisions = row['decisions']
    receipt = load(args.component)
    checks = dict(
        source_identity=media.sha(args.source)==row['source_sha256'],
        new_recording=not args.previous_sha or args.previous_sha!=row['source_sha256'],
        attached_component=any(d.get('illustration') and d.get('component_sha256')==receipt['sha256'] for d in decisions),
        component_bytes=media.sha(receipt['clip'])==receipt['sha256'],
        exact_master=media.sha(master)==row['master_sha256'],
        full_duration=abs(media.duration(rendered)-media.duration(media.stream(args.source,'video')))<.15,
        vertical=(rendered['width'],rendered['height'])==(1080,1920),
        pending_human=q['status']=='NEEDS_REVIEW')
    return dict(grader='thc-reverse-transfer/1',split='development',checks=checks,
                passed=all(checks.values()),master_sha256=row['master_sha256'],listening='UNVERIFIED_LISTENING')


def run(argv):
    p=argparse.ArgumentParser(prog='thc style',description=__doc__)
    sub=p.add_subparsers(dest='command',required=True)
    a=sub.add_parser('reverse')
    for name in ('references','output'):
        a.add_argument('--'+name,type=Path,required=True)
    a.add_argument('--group',required=True)
    a.add_argument('--full',action='store_true')
    a.add_argument('--focus',type=Path)
    a.add_argument('--asr-workspace',type=Path)
    a.add_argument('--language',default='vi')
    i=sub.add_parser('inspect')
    i.add_argument('--evidence',type=Path,required=True)
    i.add_argument('--sha256')
    b=sub.add_parser('build')
    for name in ('evidence','rules','preset','output'):
        b.add_argument('--'+name,type=Path,required=True)
    b.add_argument('--extraction-library',type=Path)
    b.add_argument('--extracted-id')
    b.add_argument('--preview',type=Path)
    b.add_argument('--transfer',type=Path)
    r=sub.add_parser('render-component')
    for name in ('props','runtime','browser','output'):
        r.add_argument('--'+name,type=Path,required=True)
    r.add_argument('--stills',action='store_true')
    t=sub.add_parser('apply')
    for name in ('inputs','manifest','workspace','output'):
        t.add_argument('--'+name,type=Path,required=True)
    t.add_argument('--preset',required=True)
    t.add_argument('--creator',default='quantechcap')
    v=sub.add_parser('transfer-eval')
    for name in ('result','component','source'):
        v.add_argument('--'+name,type=Path,required=True)
    v.add_argument('--previous-sha')
    args=p.parse_args(argv)
    try:
        if args.command=='apply':
            return apply(args)
        result={'reverse':reverse,'inspect':inspect,'build':candidate,
                'render-component':render_component,'transfer-eval':evaluate}[args.command](args)
    except (ValueError,OSError,KeyError,TypeError,subprocess.SubprocessError) as ex:
        p.exit(3,f'THC style: {ex}\n')
    print(json.dumps(result,ensure_ascii=False,indent=2))
    return 0 if result.get('passed',True) else 1

