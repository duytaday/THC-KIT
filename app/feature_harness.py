
"""Run a synthetic end-to-end feature check against THC's real local HTTP routes."""

import argparse
import hashlib
import io
import json
from pathlib import Path
import secrets
import threading
import time
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
import zipfile

from app import Handler, LocalServer
from engine import media
import style_annotations
import style_harness
from workspace import Workspace, configure_tools

SCRIPT = ('1\n00:00:00,100 --> 00:00:01,000\nBấm nut lưu.\n\n'
          '2\n00:00:01,000 --> 00:00:02,500\nBấm nut lưu.\n')
RUN_STEPS = ('projects_and_import', 'scripts_and_queue', 'exports_and_qc', 'region_and_revision',
             'style_consent_and_holdout', 'graphic_effect', 'audio_audition', 'posting_package',
             'domain_style_feedback')


def require(condition, message):
    if not condition:
        raise AssertionError(message)


class LocalClient:
    def __init__(self, server):
        self.url = 'http://' + server.host
        self.key = server.secret

    def request(self, path, data=None, *, expected=200, auth=True):
        headers = {'X-Cutroom-Key': self.key} if auth else {}
        if isinstance(data, dict):
            headers['Content-Type'] = 'application/json'
            data = json.dumps(data, ensure_ascii=False).encode('utf-8')
        request = Request(self.url + path, data=data, headers=headers)
        try:
            with urlopen(request, timeout=120) as response:
                code, body, mime = response.status, response.read(), response.headers.get_content_type()
        except HTTPError as error:
            code, body, mime = error.code, error.read(), error.headers.get_content_type()
        if mime == 'application/json':
            body = json.loads(body)
        require(code == expected, f'{path}: expected HTTP {expected}, received {code}. '
                + (body.get('error', '') if isinstance(body, dict) else ''))
        return body

    def upload(self, file, filename, *, project='Finance', **options):
        expected = options.pop('expected', 201)
        query = urlencode(dict(kind='host', name=filename, collection=project, **options))
        return self.request('/api/import?' + query, file.read_bytes(), expected=expected)


def fixture(file, pitch):
    media.ff('-f', 'lavfi', '-i', 'testsrc2=size=360x640:rate=30:duration=3',
             '-f', 'lavfi', '-i', f'sine=frequency={pitch}:sample_rate=48000:duration=3',
             '-c:v', 'libx264', '-preset', 'ultrafast', '-c:a', 'aac', '-shortest', file)


def wait_for_exports(api, job, revision, profiles):
    deadline = time.monotonic() + 110
    while time.monotonic() < deadline:
        state = api.request('/api/state')
        cuts = {e['output_profile']: e for e in state['exports']
                if e['job'] == job and e['revision'] == revision}
        record = state['jobs'][job]
        if record['status'] in ('Failed', 'Interrupted', 'Needs input'):
            raise AssertionError(record['stage'])
        if set(profiles) <= cuts.keys() and record['status'] not in ('Queued', 'Rendering'):
            return cuts
        time.sleep(.35)
    raise AssertionError('Timed out waiting for the requested render revision.')


def export_file(ws, entry, name='edit.mp4'):
    return Path(ws.export(entry['id'])['folder']) / name


def run_flows(out, rows, use_codex):
    ws = Workspace(out / 'workspace')
    configure_tools(ws.root)
    server = LocalServer(('127.0.0.1', 0), Handler)
    server.ws, server.secret = ws, secrets.token_urlsafe(20)
    server.host = f'127.0.0.1:{server.server_port}'
    threading.Thread(target=server.serve_forever, daemon=True).start()
    api = LocalClient(server)

    def start(name):
        row = {'feature': name, 'status': 'RUNNING'}
        rows.append(row)
        return row

    try:
        case = start('projects_and_import')
        api.request('/api/projects', {'name':'Finance', 'tags':['finance']}, auth=False, expected=400)
        api.request('/api/projects', {'name':'Finance', 'tags':['finance']}, expected=201)
        api.request('/api/projects', {'name':'finance'}, expected=409)
        original, distinct = out / 'source-a.mp4', out / 'source-b.mp4'
        fixture(original, 450)
        fixture(distinct, 550)
        job = api.upload(original, 'Clip.mp4')['id']
        duplicate = api.upload(original, 'Renamed.mp4', expected=200)
        second = api.upload(distinct, 'clip.mp4')
        state = api.request('/api/state')
        require(duplicate['duplicate'] and duplicate['id'] == job
                and second['name'] == 'clip (2).mp4' and len(state['jobs']) == 2,
                'Expected skip of exact duplicate and numbering of distinct import.')
        require(all(j['collection'] == 'Finance' for j in state['jobs'].values()),
                'Recording went to a different project.')
        case.update(status='PASS', evidence={'recordings': 2, 'duplicate_skipped': True,
                                             'second_name': second['name']})

        case = start('scripts_and_queue')
        result = api.request('/api/scripts', {'ids':[job, second['id']],
                             'scripts':[{'name':'Clip.srt', 'text':SCRIPT}]})
        require(result['matched'] == 0 and len(result['unresolved'][0]['candidates']) == 2,
                'Same base name should require explicit script assignment.')
        api.request('/api/assign-script', {'script_id':result['unresolved'][0]['id'], 'job_id':job})
        current = api.request('/api/state')['jobs'][job]['revision']
        request = {'ids':[job], 'profiles':['9:16','16:9'], 'request_id':'fixture-first-export'}
        first_queue = api.request('/api/queue', request)
        require(first_queue['queued'] == 1 and api.request('/api/queue', request) == first_queue,
                'Queue replay should return the original receipt.')
        api.request('/api/queue', {**request,'profiles':['16:9']}, expected=409)
        case.update(status='PASS', evidence={'ambiguous_script': 'resolved explicitly', 'queue_replay': True})

        case = start('exports_and_qc')
        profiles = ('9:16','16:9')
        exports = wait_for_exports(api, job, current, profiles)
        for profile, shape in zip(profiles, ((1080,1920),(1920,1080))):
            entry = exports[profile]
            path = export_file(ws, entry)
            stream = media.stream(path, 'video')
            require((stream['width'], stream['height']) == shape
                    and entry['verdict'] == 'NEEDS_REVIEW' and media.sha(path) == entry['sha256'],
                    f'Invalid {profile} format, checksum or review status.')
        base = exports['9:16']
        require(hashlib.sha256(api.request(f"/exports/{base['id']}/mp4")).hexdigest() == base['sha256'],
                'Outputs served a different MP4.')
        case.update(status='PASS', evidence={'profiles':list(profiles), 'verdict':'NEEDS_REVIEW'})

        case = start('region_and_revision')
        anchor = {'export':base['id'], 'sha256':base['sha256'], 'at': .5}
        layout = api.request('/api/annotations/regions', anchor)
        box = next(r['region'] for r in layout['regions'] if r['kind'] == 'caption')
        api.request('/api/annotations/regions', {**anchor, 'sha256':'wrong'}, expected=409)
        api.request('/api/annotations/save', {**anchor, 'kind':'caption', 'text':'Sửa chữ',
                    'region':dict(x=.9,y=.5,w=.2,h=.1)}, expected=400)
        pin = api.request('/api/annotations/save', {**anchor, 'region':box, 'region_origin':'layout',
                          'kind':'caption', 'domain':'finance', 'goal':'readability',
                          'text':'Sửa đúng phụ đề tại mốc này thành Bấm nút lưu.'})
        decision = dict(action='caption', cue=0, text='Bấm nút lưu.', asset='', reason='Synthetic control')
        if use_codex:
            actual = api.request('/api/playhead/plan', {**anchor,'annotation':pin['id']})['decision']
            require(all(actual[k] == decision[k] for k in ('action','cue','text','asset')),
                    'Codex did not choose the expected cue and correction.')
            decision = actual
        request = {**anchor, 'annotation':pin['id'], 'decision':decision}
        apply = lambda change, **kw: api.request('/api/headless',
                                                {'action':'playhead-apply','request':change}, **kw)
        apply({**request,'decision':{**decision,'cue':1}}, expected=400)
        edited = apply(request)
        require(edited['queued'], 'Caption revision did not queue.')
        cut = wait_for_exports(api, job, edited['revision'], ['9:16'])['9:16']
        state = api.request('/api/state')
        require(state['jobs'][job]['settings']['script'] == SCRIPT.replace('Bấm nut lưu.','Bấm nút lưu.',1),
                'A neighboring cue was changed.')
        require(media.sha(export_file(ws, base)) == base['sha256'] and cut['verdict'] == 'NEEDS_REVIEW',
                'Old cut changed or new cut bypassed review.')
        apply(request, expected=409)
        case.update(status='PASS', evidence={'region':box, 'cue':pin['cue'], 'parent':base['id'],
                                             'revision':cut['revision'], 'planner':'codex' if use_codex else 'fixture'})

        case = start('style_consent_and_holdout')
        permission = {'annotation':pin['id'], 'after':cut['id'], 'sha256':cut['sha256'],
                      'reviewed':True, 'rag':True, 'training':True}
        api.request('/api/annotations/approve', {**permission,'reviewed':False}, expected=400)
        api.request('/api/annotations/approve', {**permission,'sha256':base['sha256']}, expected=409)
        require(not api.request('/api/state').get('style_examples'), 'Unreviewed style entered memory.')
        # Simulated reviewer and authorization are limited to this synthetic case.
        api.request('/api/annotations/approve', permission)
        row = api.request('/api/state')['style_examples'][pin['id']]
        dataset = style_annotations.dataset([row])
        require(dataset['total'] == 1 and dataset['rows'][0]['target']['action'] == 'caption'
                and not style_annotations.dataset([{**row,'training':False}])['total']
                and not style_annotations.dataset([row], [row['family']])['total']
                and not style_annotations.dataset([row], [], [row['source_sha256']])['total'],
                'Style or holdout isolation failed.')
        case.update(status='PASS', evidence={'rows':1, 'training_fixture_only':True,
                                             'dataset_sha256':dataset['sha256']})

        case = start('graphic_effect')
        at = {'export':cut['id'], 'sha256':cut['sha256'], 'at':1.3}
        graphic = api.request('/api/annotations/save', {**at,
                              'region':dict(x=.12,y=.20,w=.45,h=.15), 'region_origin':'drag',
                              'kind':'motion', 'domain':'finance', 'goal':'emphasis',
                              'text':'Thêm viền vàng nhạt quanh vùng đã khoanh.'})
        change = dict(action='region_emphasis', cue=-1, text='amber', asset='', reason='Synthetic control')
        apply({**at,'decision':change}, expected=400)
        applied = apply({**at,'annotation':graphic['id'],'decision':change})
        rendered = wait_for_exports(api, job, applied['revision'], ['9:16'])['9:16']
        filter_graph = export_file(ws, rendered, 'filters.txt').read_text(encoding='utf-8')
        require('regionoutline' in filter_graph and 'color=0xFFD98D' in filter_graph,
                'Expected amber outline in the new renderer graph.')
        for filename in ('voice.wav','sfx.wav','music.wav','captions.srt'):
            require(media.sha(export_file(ws, cut, filename)) == media.sha(export_file(ws, rendered, filename)),
                    'Graphic effect changed the soundtrack or captions.')
        case.update(status='PASS', evidence={'mode':'amber', 'revision':rendered['revision'],
                                             'stems_and_subtitles_unchanged':True})
        cut = rendered

        case = start('audio_audition')
        prefix = f"/exports/{cut['id']}"
        for mode in ('voice','voice_sfx','full'):
            audio = api.request(f'{prefix}/audition-{mode}')
            path = out / (mode + '.m4a')
            path.write_bytes(audio)
            require([stream['codec_type'] for stream in media.probe(path)] == ['audio'],
                    f'Invalid audition stream for {mode}.')
        require(media.sha(export_file(ws, cut)) == cut['sha256'], 'Audition changed the video master.')
        case.update(status='PASS', evidence={'modes':['voice','voice_sfx','full'], 'original_hash_unchanged':True})

        case = start('posting_package')
        posted = api.request('/api/posting/save', {'export':cut['id'], 'sha256':cut['sha256'],
                             'caption':'Fixture dùng để kiểm thử.', 'title':'', 'at':.5})
        signed = api.request(f"/posting/{cut['id']}/{posted['id']}/posting.zip")
        with zipfile.ZipFile(io.BytesIO(signed)) as bundle:
            require(set(bundle.namelist()) == {'edit.mp4','caption.txt','thumbnail.png','manifest.json'},
                    'Posting package is missing a deliverable.')
            require(hashlib.sha256(bundle.read('edit.mp4')).hexdigest() == cut['sha256'],
                    'Posting package does not use the chosen MP4.')
        case.update(status='PASS', evidence={'files':4, 'master_sha256':cut['sha256']})
        case = start('domain_style_feedback')
        anchor = {'export':cut['id'], 'sha256':cut['sha256'], 'at':1.3}
        edited = apply({**anchor, 'decision':{**decision, 'cue':1, 'text':'Bấm nút lưu.'},
                        'style_instruction':'Chỉnh chữ ở phụ đề đoạn đang xem.'})
        candidate = edited['style_candidate']
        require(candidate and candidate not in api.request('/api/state')['style_examples'],
                'A plain prompt should wait for style review.')
        learned = wait_for_exports(api, job, edited['revision'], ['9:16'])['9:16']
        api.request('/api/headless', {'action':'style-approve',
                    'request':dict(annotation=candidate, after=learned['id'], sha256=learned['sha256'],
                                   reviewed=True, rag=True, training=False)})
        state = api.request('/api/state')
        sample = state['style_examples'][candidate]
        candidate_rows = [sample]
        query = ('finance', '', 'caption', '9:16', second['id'],
                 state['assets'][second['id']]['source_sha256'], 'readability')
        require(style_annotations.retrieve(candidate_rows, *query)
                and not style_annotations.retrieve(candidate_rows, *query, creator='other')
                and not style_annotations.dataset(candidate_rows)['total'],
                'Reviewed prompt should feed scoped RAG while respecting separate training consent.')
        case.update(status='PASS', evidence={'recorded_from_prompt': True, 'domain':sample['domain'],
                                             'rag': True, 'training': False})
    finally:
        server.shutdown()
        server.server_close()
        ws.pool.shutdown()


def run(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', required=True, type=Path, help='Fresh output directory for fixture and report')
    parser.add_argument('--codex', action='store_true', help='Use the installed Codex CLI for one synthetic caption edit')
    args = parser.parse_args(argv)
    args.out = args.out.resolve()
    args.out.mkdir(parents=True, exist_ok=False)
    rows = []
    start = time.monotonic()
    try:
        run_flows(args.out, rows, args.codex)
    except Exception as error:
        if rows and rows[-1]['status'] == 'RUNNING':
            rows[-1].update(status='FAIL', error=f'{type(error).__name__}: {error}')
        else:
            rows.append({'feature':'setup', 'status':'FAIL', 'error':f'{type(error).__name__}: {error}'})
    seen = {row['feature'] for row in rows}
    rows.extend({'feature':name, 'status':'NOT_RUN'} for name in RUN_STEPS if name not in seen)
    try:
        style = style_harness.evaluate(SimpleNamespace(domain=None, codex=False, out=None))
        rows.append({'feature':'style_contracts', 'status':'PASS' if style['passed'] else 'FAIL',
                     'evidence':style})
    except Exception as error:
        rows.append({'feature':'style_contracts','status':'FAIL','error':f'{type(error).__name__}: {error}'})
    passed = all(row['status'] == 'PASS' for row in rows)
    report = {'schema':1, 'scope':'synthetic_development', 'passed':passed,
              'elapsed_seconds':round(time.monotonic()-start, 2),
              'harness_sha256':media.sha(Path(__file__)), 'features':rows}
    path = args.out / 'report.json'
    media.write_json(path, report)
    for row in rows:
        print(f"{row['status']} {row['feature']}" + (f": {row['error']}" if 'error' in row else ''))
    print(path)
    return 0 if passed else 1

