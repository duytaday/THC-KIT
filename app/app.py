import tempfile, zipfile
import argparse, json, logging, os, re, secrets, shutil, sys, threading, traceback, urllib.parse, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from workspace import Workspace, HERE, ACTIVE, ident, DuplicateVideo
from engine import media

UI = HERE / "ui"
MIME = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".mp4": "video/mp4",
    ".wav": "audio/wav",
    ".m4a": "audio/mp4",
    ".mov": "video/quicktime",
    ".webm": "video/webm",
    ".mkv": "video/x-matroska",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".svg": "image/svg+xml",
    ".srt": "application/x-subrip",
    ".txt": "text/plain; charset=utf-8",
    ".json": "application/json",
    ".woff2": "font/woff2",
    ".zip": "application/zip",
}
EXPORT_NAMES = {
    "mp4": "edit.mp4",
    "srt": "captions.srt",
    "qc": "qc.json",
    "project": "project.json",
    'voice_stem':'voice.wav','sfx_stem':'sfx.wav','music_stem':'music.wav','cues':'cue-sheet.json',
}


class LocalServer(ThreadingHTTPServer):
    daemon_threads = True
    playhead_planning = threading.Lock()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send_bytes(self, code, body, kind):
        self._response_code=code
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; media-src 'self'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'",
        )
        self.end_headers()
        self.wfile.write(body)

    def result(self, value, code=200):
        self.send_bytes(
            code, json.dumps(value, ensure_ascii=False).encode(), "application/json; charset=utf-8"
        )

    def local(self, mutating=False):
        if self.headers.get("Host") != self.server.host:
            raise ValueError("Invalid local host.")
        if mutating and self.headers.get("X-Cutroom-Key", "") != self.server.secret:
            raise ValueError("Reload this local workspace to reconnect.")
        if self.headers.get("Origin") not in (None, "http://" + self.server.host):
            raise ValueError("Only this local workspace can access the editor.")

    def file(self, f, label=None):
        size = f.stat().st_size
        start = 0
        end = size - 1
        code = 200
        header = self.headers.get("Range")
        if header:
            m = re.fullmatch(r"bytes=(\d*)-(\d*)", header)
            if not m or not any(m.groups()):
                return self.result({"error": "Invalid byte range"}, 416)
            if m[1]:
                start = int(m[1])
                end = min(end, int(m[2])) if m[2] else end
            else:
                start = max(0, size - int(m[2]))
            if start > end:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.end_headers()
                return
            code = 206
        self.send_response(code)
        self.send_header("Content-Type", MIME.get(f.suffix, "application/octet-stream"))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("X-Content-Type-Options", "nosniff")
        if code == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        if label:
            self.send_header(
                "Content-Disposition",
                "attachment; filename*=UTF-8''" + urllib.parse.quote(label, safe=""),
            )
        self.end_headers()
        with f.open("rb") as reader:
            reader.seek(start)
            remaining = end - start + 1
            while remaining:
                data = reader.read(min(remaining, 512 * 1024))
                if not data:
                    break
                self.wfile.write(data)
                remaining -= len(data)

    def do_GET(self):
        try:
            self.local()
            u = urllib.parse.urlsplit(self.path)
            p = u.path
            ws = self.server.ws
            if p == '/api/stock/library':
                import asset_library
                return self.result(asset_library.snapshot(ws,urllib.parse.parse_qs(u.query).get('q',[None])[0]))
            if p.startswith('/stock-media/'):
                import asset_library
                _,_,asset_id,kind=p.split('/')
                return self.file(asset_library.media_path(ws,asset_id,kind))
            if p == '/reference-library':
                import reverse_extract
                root=reverse_extract.root_for(ws.root)
                return self.send_bytes(200, reverse_extract.gallery(root).encode('utf8'), 'text/html; charset=utf-8')
            if p == '/reference-library/filter.js':
                import reverse_extract
                return self.send_bytes(200, reverse_extract.GALLERY_SCRIPT.encode('utf8'), MIME['.js'])
            if p.startswith('/reference-library/media/'):
                import reverse_extract
                filename=p.removeprefix('/reference-library/media/')
                return self.file(reverse_extract.served_media(reverse_extract.root_for(ws.root),filename))
            if p.startswith('/style-preview/'):
                import library_service
                return self.file(library_service.preview_file(ws, p.removeprefix('/style-preview/')))
            if p.startswith("/api/portrait/jobs/"):
                with ws.lock:
                    return self.result(ws.data.get("portrait_renders", {})[p.rsplit("/", 1)[1]])
            if p.startswith("/delivered-media/"):
                import portrait_delivery
                matched = re.fullmatch(r"/delivered-media/([a-f0-9]{64})\.mp4", p)
                if not matched:
                    raise ValueError("Invalid delivery URL")
                return self.file(portrait_delivery.media_path(ws.root,matched[1],ws.evaluation_access))
            if p == '/api/library':
                import library_service
                return self.result(library_service.snapshot(ws))
            if p == '/api/series':
                import series_library
                return self.result(series_library.snapshot(ws))
            if p.startswith('/series-media/'):
                import series_studio
                _,_,rid,label,kind=p.split('/')
                return self.file(series_studio.media_path(ws,rid,label,kind))
            if p.startswith('/series-reference/'):
                import series_studio
                _,_,asset,mode=p.split('/')
                return self.file(series_studio.reference_path(ws,asset,mode))
            if p == '/api/scene-plan':
                import scene_plan
                return self.result(scene_plan.read(ws,urllib.parse.parse_qs(u.query)['id'][0]))
            if p == '/api/style-board':
                import scene_plan
                return self.result(scene_plan.board(ws))
            if p == '/api/creator/editor':
                import creator_editor
                query=urllib.parse.parse_qs(u.query)
                return self.result(creator_editor.read(ws,query['id'][0],query['export'][0]))
            if p.startswith('/comparisons/'):
                import output_comparisons
                _, _, identifier, filename = p.split('/')
                if filename not in ('a.mp4', 'b.mp4'):
                    raise FileNotFoundError(filename)
                file = output_comparisons.player_file(ws, identifier, filename[0])
                label = f'Cutroom-{identifier[:8]}-{filename[0].upper()}.mp4' if u.query == 'download=1' else None
                return self.file(file, label)
            if p == "/api/output-revision":
                from delivery_registry import signature
                return self.result({"revision": signature(ws.root)})
            if p == "/api/state":
                import output_comparisons
                return self.result({**ws.snapshot(), 'comparisons': output_comparisons.snapshot(ws),
                                    "key": self.server.secret})
            if p=='/api/evals/gallery/search':
                return self.result(ws.evaluation_access.search(urllib.parse.parse_qs(u.query).get('q',[''])[0]))
            if p.startswith('/api/evals/gallery/clip/'):
                return self.file(ws.evaluation_access.clip(p.rsplit('/',1)[-1]))
            if p == '/api/motion-library':
                import motion_catalog
                return self.result(motion_catalog.inventory())
            if p == '/api/motion-library/search':
                import motion_catalog
                return self.result(dict(sources=motion_catalog.search_sources(urllib.parse.parse_qs(u.query).get('q',[''])[0])))
            if p == '/api/components':
                from components import inventory
                return self.result(inventory())
            if p.startswith('/benchmarks/'):
                _,_,id_,name=p.split('/')
                if not re.fullmatch(r'[a-f0-9]{32}',id_) or name not in ('index.html','review.js','review-data.json','report.vi.md','results.json') and not re.fullmatch(r'(video|reference)-\d+\.mp4',name):raise ValueError('Unknown benchmark file')
                return self.file(ws.root/'benchmarks'/id_/name)
            if p.startswith('/artifacts/'):
                _,_,id_,kind=p.split('/');record=ws.data.get('artifacts',{})[id_]
                name={'preview':'preview.mp4','thumb':'thumbnail.jpg','source':'scene.json','timeline':'timeline.json'}[kind]
                return self.file(Path(record['folder'])/name,(record['plan']['title']+'-'+str(record['version'])+Path(name).suffix) if 'download' in urllib.parse.parse_qs(u.query) else None)
            if p.startswith('/animations/'):
                _,_,id_,kind=p.split('/');record=ws.data['animation_library'][id_]
                return self.file(Path(record['folder'])/({'preview':'preview.mp4','template':'template.json'}[kind]))
            if p.startswith('/openings/'):
                _,_,id_,kind=p.split('/');record=ws.data.get('opening_auditions',{})[id_]
                return self.file(Path(record['folder'])/{'host':'host.mp4','proof':'proof.mp4','receipt':'receipt.json'}[kind])
            if p.startswith('/generated/'):
                _,_,run_id,index=p.split('/');run=ws.data['generative_runs'][run_id];output=run['receipt']['outputs'][int(index)]
                return self.file(Path(run['folder'])/output['file'])
            if p in ('/sounds/click.wav','/sounds/slide.wav','/sounds/chime.wav'):
                return self.file(HERE/'sounds'/Path(p).name)
            if p.startswith("/assets/"):
                _, _, aid, view = p.split("/")
                assert view in ("thumb", "media")
                a = ws.data["assets"][aid]
                ws.evaluation_access.asset(a)
                f = Path(a["path"])
                return self.file(ws.root/'assets'/(aid+'.jpg') if view == "thumb" else f)
            if p == "/downloads/latest.zip":
                # Build one archive at a time, using disk space instead of retaining video bytes in memory.
                with ws.archive_lock:
                    with ws.lock:
                        latest = {(e['job'],e.get('output_profile','9:16')): dict(e) for e in ws.data['exports']}
                        latest = {key: entry for key, entry in latest.items() if not entry.get('storage_removed')}
                    filters = urllib.parse.parse_qs(u.query)
                    requested = filters.get('jobs')
                    if requested:
                        chosen = set(requested[0].split(","))
                        latest = {k: v for k, v in latest.items() if k[0] in chosen}
                    if filters.get('profile'):
                        selected = media.output_profiles(filters['profile'][0])
                        latest = {k: v for k, v in latest.items() if k[1] in selected}
                    if not latest:
                        raise ValueError("Render a recording first.")
                    with tempfile.TemporaryDirectory(dir=ws.root / "work") as work:
                        dest = Path(work) / "batch.zip"
                        with zipfile.ZipFile(dest, "w", allowZip64=True) as archive:
                            for entry in latest.values():
                                safe = (
                                    re.sub(
                                        r"[^\w .-]", "_", Path(entry["name"]).stem, flags=re.UNICODE
                                    )[:75].strip(" .")
                                    or "Clip"
                                )
                                sub = "Edit " + entry["id"][:8] + " - " + safe + "/"
                                for name in EXPORT_NAMES.values():
                                    source=Path(entry['folder'])/name
                                    if not source.exists() and name=='qc.json':source=Path(entry['folder'])/'edit-review.json'
                                    if source.exists():archive.write(source,sub+name)
                        return self.file(dest, "Cutroom-latest-edits.zip")
            if p.startswith('/retakes/'):
                _, _, export, key, name = p.split('/')
                import retakes
                return self.file(retakes.preview_file(ws,export,key,name))
            if p.startswith('/posting/'):
                _, _, export_id, package, kind = p.split('/')
                import publish
                file = publish.download(ws, export_id, package, kind)
                label = f'Cutroom-{export_id[:8]}-{kind}' if kind == 'posting.zip' or u.query else None
                return self.file(file, label)
            if p.startswith("/exports/"):
                _, _, eid, kind = p.split("/")
                entry = ws.export(eid)
                if entry.get('storage_removed'):
                    return self.result({"error": "Media for this past export was removed from storage."}, 410)
                if kind=='hook':
                    import hook_review
                    with ws.archive_lock:f=hook_review.render(entry)
                    return self.file(f)
                if kind in ('audition-voice','audition-voice_sfx','audition-full'):
                    import audition
                    with ws.archive_lock:f=audition.render(Path(entry['folder']),kind.removeprefix('audition-'))
                    return self.file(f)
                f = Path(entry["folder"]) / EXPORT_NAMES[kind]
                if kind=='qc' and not f.exists():f=Path(entry['folder'])/'edit-review.json'
                label = (
                    Path(ws.data['jobs'][entry['job']].get('label') or entry["name"]).stem + '-v'+str([e['id'] for e in ws.data['exports'] if e['job']==entry['job']].index(eid)+1).zfill(3)+"-" + eid[:6] + f.suffix
                    if "download" in urllib.parse.parse_qs(u.query)
                    else None
                )
                return self.file(f, label)
            if p == "/":
                p = "/index.html"
            if p == "/feature-help.js":
                return self.send_bytes(200,(UI / "feature-help.js").read_bytes(),MIME[".js"])
            if p not in ("/index.html", "/app.js", "/style.css", "/icon.svg", "/dm-sans.woff2", "/series.html", "/series.js", "/series.css", "/series-proof.js", "/library.html", "/library.js", "/stock-library.js", "/talking-head.js", "/talking-head.css", "/outputs-batch.js", "/posting-ui.js", "/retakes-ui.js", "/mvp-ui.js"):
                return self.result({"error": "Not found"}, 404)
            f = UI / p[1:]
            self.send_bytes(200, f.read_bytes(), MIME[f.suffix])
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass
        except PermissionError as e:
            self.result({'error':str(e)},403)
        except (ValueError, KeyError, AssertionError, FileNotFoundError, StopIteration):
            self.result({"error": "Item not found or invalid request"}, 404)

    def do_POST(self):
        try:
            self.local(True)
            ws = self.server.ws
            u = urllib.parse.urlsplit(self.path)
            if self.headers.get('X-Cutroom-Turn') and not u.path.startswith('/api/conversations/'):
                import editing_conversations
                self._public_turn=self.headers['X-Cutroom-Turn'];self._before_turn=editing_conversations.require_open(ws,self._public_turn)
            p = u.path
            n = int(self.headers.get("Content-Length", "-1"))
            if p=='/api/generative-package':
                if not 0<n<=300*1024**2:raise ValueError('Import a compact ZIP under300MB containing one completed run, adapter and previews.')
                tmp=ws.root/'work'/(ident()+'.zip')
                try:
                    with tmp.open('wb') as f:
                        left=n
                        while left:
                            block=self.rfile.read(min(1024**2,left))
                            if not block:raise ValueError('Upload interrupted.')
                            f.write(block);left-=len(block)
                    query=urllib.parse.parse_qs(u.query);return self.result({'id':ws.generative.import_package(tmp,query.get('kernel',[''])[0])})
                finally:tmp.unlink(missing_ok=True)
            if p=='/api/motion-package':
                if not 0<n<=100*1024**2:raise ValueError('Import a compact animation-spec adapter ZIP under 100MB')
                tmp=ws.root/'work'/(ident()+'.zip')
                try:
                    with tmp.open('wb') as f:
                        left=n
                        while left:
                            block=self.rfile.read(min(1024**2,left))
                            if not block:raise ValueError('Upload interrupted')
                            f.write(block);left-=len(block)
                    import motion_policy
                    return self.result(motion_policy.import_package(ws.root,tmp))
                finally:tmp.unlink(missing_ok=True)
            if p == "/api/import":
                if not 0 < n <= 8 * 1024**3:
                    raise ValueError("Select a video smaller than 8 GB.")
                q = urllib.parse.parse_qs(u.query)
                kind = q["kind"][0]
                name = q["name"][0].replace("\\", "/").split("/")[-1][:180]
                permitted=('.png','.jpg','.jpeg') if kind=='graphic' else ('.wav','.mp3','.m4a','.flac','.ogg') if kind=='music' else (
                    ".mp4",
                    ".mov",
                    ".m4v",
                    ".mkv",
                    ".webm",
                )
                if kind not in ('host','reference','music','graphic') or Path(name).suffix.lower() not in permitted:
                    raise ValueError("Use MP4, MOV, M4V, MKV or WebM.")
                tmp = ws.root / "work" / (ident() + ".upload")
                try:
                    with tmp.open("wb") as f:
                        left = n
                        while left:
                            block = self.rfile.read(min(1024 * 1024, left))
                            if not block:
                                raise ValueError("Upload was interrupted.")
                            f.write(block)
                            left -= len(block)
                    collection = q.get('collection', [''])[0]
                    project_role = q.get('project_role', [None])[0]
                    if project_role is not None:
                        asset_id = ws.import_asset(tmp, name, kind, collection=collection,
                                                   project_role=project_role)
                    else:
                        asset_id = ws.import_asset(
                            tmp, name, kind, q.get('parent_source', [None])[0], collection,
                            q.get('role', [None])[0], q.get('owners', [''])[0].split(',')
                            if q.get('owners', [''])[0] else [],
                        )
                    return self.result({'id': asset_id, 'name': ws.data['assets'][asset_id]['name']}, 201)
                except DuplicateVideo as error:
                    return self.result({'id': error.asset['id'], 'name': error.asset['name'],
                                        'duplicate': True})
                finally:
                    tmp.unlink(missing_ok=True)
            if not 0 <= n <= 2 * 1024**2:
                raise ValueError("Request is too large.")
            b = json.loads(self.rfile.read(n) or "{}")
            self._turn_request=b
            if p in ("/api/portrait/save", "/api/portrait/render"):
                import portrait_tracks
                return self.result((portrait_tracks.save if p.endswith("/save") else portrait_tracks.queue)(ws,b))
            if p == '/api/retakes':
                import retakes
                return self.result(retakes.dispatch(ws,b))
            if p == '/api/posting/posted':
                import project_storage
                return self.result(project_storage.mark_posted(ws, b))
            if p in ('/api/posting/info', '/api/posting/save', '/api/posting/cover'):
                import publish
                if p.endswith('/info'):
                    return self.result(dict(info=publish.info(ws,b['export']),
                                            selection=publish.selection(ws,b['export'])))
                if p.endswith('/save'):
                    return self.result(publish.save(ws,b))
                with ws.lock:
                    result = publish.set_cover(ws,b)
                    job = ws.data['jobs'][result['job']]
                    import creator_editor
                    profiles = [result['output_profile']]
                    creator_editor.mark_export_revision(ws, job, profiles)
                    ws.save()
                    return self.result({**result, **ws.queue([job['id']], profiles=profiles, remember_profiles=False)})
            if p == '/api/stock/use':
                import asset_library
                return self.result(asset_library.use(ws,b))
            if p in ('/api/library/import','/api/library/choose'):
                import library_service
                return self.result(library_service.save(ws,b) if p.endswith('/import') else library_service.choose(ws,b))
            if p == '/api/mvp':
                import mvp_service
                from entitlements import LicenseError
                try:
                    return self.result(mvp_service.dispatch(ws,b['action'],b.get('request',{})))
                except LicenseError as error:
                    return self.result(dict(error=str(error),code=error.code),403)
            if p == '/api/headless':
                import headless
                action=b['action'];request=b.get('request',{})
                if action=='auto-edit':return self.result(headless.auto_edit(ws,request))
                if action=='resume':return self.result(headless.resume(ws,request['run'],request.get('stop_after')))
                if action=='revise':return self.result(headless.revise(ws,request))
                if action=='library':return self.result(__import__('library_service').snapshot(ws))
                if action == 'style-approve':
                    import style_annotations
                    return self.result(style_annotations.approve(ws, request))
                if action == 'playhead-apply':
                    import playhead
                    return self.result(playhead.apply(ws, request))
                if action=='finance':return self.result(__import__('finance_contract').dispatch(ws,request['finance']))
                if action=='retakes':return self.result(__import__('retakes').dispatch(ws,request['retake']))
                raise ValueError('Unsupported headless API action')
            if p == '/api/annotations/regions':
                import style_annotations
                return self.result(style_annotations.regions(ws, b))
            if p in ('/api/annotations/save', '/api/annotations/approve'):
                import style_annotations
                operation = style_annotations.create if p.endswith('/save') else style_annotations.approve
                return self.result(operation(ws, b))
            if p == '/api/playhead/plan':
                import playhead_cli
                from revisions import Conflict
                if not self.server.playhead_planning.acquire(blocking=False):
                    raise Conflict('An AI edit is already being planned. Try again shortly.')
                try:
                    return self.result(playhead_cli.web_plan(ws, b))
                finally:
                    self.server.playhead_planning.release()
            if p.startswith('/api/series/'):
                import series_studio,series_library
                try:return self.result(series_studio.dispatch(ws,p.rsplit('/',1)[-1],b))
                except series_library.StudioConflict as error:return self.result(dict(error=str(error),conflict=error.payload),409)
            if p == "/api/update":
                if 'revisions' not in b:raise ValueError('Supply revisions for every selected recording.')
                committed=ws.update(b["ids"], b["changes"], b['revisions'])
                return self.result({'ok':True,'revisions':committed})
            elif p=='/api/feedback':
                import revisions
                return self.result(revisions.submit(ws,b))
            elif p=='/api/conversations/begin':
                import editing_conversations
                return self.result(editing_conversations.begin(ws,b))
            elif p=='/api/conversations/complete':
                import editing_conversations
                return self.result(editing_conversations.complete(ws,b['turn']))
            elif p=='/api/style-locks':
                import revisions
                return self.result(revisions.lock_style(ws,b['job'],b['fields'],b['revision']))
            elif p=='/api/style-transfer':
                import revisions
                return self.result(revisions.transfer_style(ws,b['source'],b['targets']))
            elif p=='/api/hook-response':
                import hook_review
                return self.result(hook_review.answer(ws,b))
            elif p=='/api/hook-payoff':
                import hook_review
                return self.result(hook_review.payoff(ws,b))
            elif p=='/api/generative-scene':
                return self.result({'id':ws.generative.create_scene(b['run'],b['video'],b['job'],b['passage'],b['at'],b['title'])})
            elif p=='/api/generative-passages':
                import storyboard
                job=ws.data['jobs'][b['id']];asset=ws.data['assets'][b['id']];parts,timing=storyboard.passages(job['settings']['script'],asset['duration'],Path(asset['path']))
                return self.result({'passages':parts,'timing':timing})
            elif p=='/api/generative-submit':
                return self.result({'id':ws.generative.submit(b['run'],b['prompt'],b.get('seed',3407))})
            elif p=='/api/generative-check':
                return self.result(ws.generative.check(b['id']))
            elif p == '/api/artifacts/generate':
                return self.result({'ids':ws.artifacts.generate(b['ids'],b.get('evidence'),bool(b.get('spoken_confirmed',False)),b.get('design'),b.get('animation_mode'),b.get('animation_style'),b.get('intro_layout'),b.get('observations'),b.get('reference_guidance',True),b.get('intro_headline'))})
            elif p == '/api/benchmarks/create':
                import video_benchmark
                return self.result(video_benchmark.from_workspace(ws,b['ids'],b.get('references',[]),b.get('quiz_by_job')))
            elif p == '/api/benchmarks/review':
                import video_benchmark
                return self.result(video_benchmark.save_review(ws,b['id'],b['review']))
            elif p in ('/api/style-board/save','/api/scene-plan/create'):
                import scene_plan
                return self.result((scene_plan.save_observation if p.endswith('/save') else scene_plan.create)(ws,b))
            elif p in ('/api/creator/caption','/api/creator/shot','/api/creator/passage'):
                import creator_editor
                handlers = {'caption': creator_editor.caption, 'shot': creator_editor.shot,
                            'passage': creator_editor.revise}
                return self.result(handlers[p.rsplit('/', 1)[1]](ws, b))
            elif p == '/api/creator/first-cut':
                __import__('entitlements').require(ws.root)
                return self.result(ws.first_cut(b['ids'],b.get('niche'),b.get('story_format'),b['request_id'],b['revisions'],profiles=b.get('profiles')))
            elif p == '/api/creator/setup':
                ws.speech_setup.start();return self.result(ws.speech_setup.snapshot())
            elif p == '/api/creator/openings':
                import openings
                with ws.archive_lock:return self.result(openings.render(ws,b['id']))
            elif p == '/api/creator/opening-choice':
                with ws.lock:
                    audition=ws.data.get('opening_auditions',{})[b['audition']];job=ws.data['jobs'][audition['job']];ws.artifacts._check_job(job)
                    if job['revision']!=audition['receipt']['revision']:raise ValueError('Audition belongs to a previous revision; render the current opening again')
                    if b['mode'] not in ('host_first','proof_first'):raise ValueError('Choose host-first or proof-first')
                    ws.update([job['id']],dict(opening_mode=b['mode']))
            elif p == '/api/creator/brief':
                with ws.lock:
                    job=ws.data['jobs'][b['id']];ws.artifacts._check_job(job)
                    if job['revision']!=b['revision'] or not job.get('creator'):raise ValueError('Reopen the current first cut before changing its brief')
                    if not isinstance(b.get('text'),str) or len(b['text'])>12000:raise ValueError('Use a brief of up to12000characters')
                    job['creator']['brief_text']=b['text'];job.update(revision=job['revision']+1,status='Draft');ws.save()
            elif p == '/api/creator/trim':
                import math
                with ws.lock:
                    job=ws.data['jobs'][b['id']];ws.artifacts._check_job(job);length=ws.data['assets'][b['id']]['duration']
                    if job['revision']!=b['revision'] or not job.get('creator'):raise ValueError('Reopen the current first cut')
                    start,end=b['start'],b['end']
                    if any(type(x) not in (int,float) or not math.isfinite(x) for x in (start,end)) or not 0<=start<end<=length+.034:raise ValueError('Keep an in-range interval')
                    for word in job.get('transcript',{}).get('words',[]):
                        if word['start']+.02<start<word['end']+.06 or word['start']-.06<end<word['end']-.02:raise ValueError('This cut may clip a word. Move it into the adjacent pause.')
                    job['creator']['keep']=[[round(start*30)/30,round(end*30)/30]];job['creator']['manual_cut_locked']=True
                    job.update(revision=job['revision']+1,status='Draft');ws.save()
            elif p == '/api/creator/asset-label':
                with ws.lock:
                    asset=ws.data['assets'][b['id']]
                    if asset['kind']!='reference' or not isinstance(b.get('description'),str) or len(b['description'])>1000:raise ValueError('Add a short label for the supplied footage')
                    owners=b.get('owners',[])
                    if not isinstance(owners,list) or any(k not in ws.data['jobs'] for k in owners):raise ValueError('Choose existing recordings for this footage')
                    asset['description']=b['description'];asset['owner_jobs']=owners
                    ws.save()
            elif p == '/api/transcribe':
                import speech,copy
                with ws.lock:
                    job=ws.data['jobs'][b['id']];ws.artifacts._check_job(job);host=copy.deepcopy(ws.data['assets'][b['id']])
                transcript=speech.load_or_transcribe(ws.root,host)
                with ws.lock:
                    ws.data['jobs'][b['id']]['transcript']=transcript;ws.save()
                return self.result(transcript)
            elif p == '/api/artifacts/edit':
                ws.artifacts.edit(b['id'],b.get('changes',{}),b['version'])
            elif p == '/api/artifacts/insert':
                ws.artifacts.insert(b['id'],bool(b['enabled']))
            elif p == '/api/motion-library/recommend':
                import motion_catalog
                return self.result(motion_catalog.recommend(b))
            elif p == '/api/animations/register-external':
                import motion_catalog
                return self.result(motion_catalog.register_render(ws,b))
            elif p == '/api/animations/save':
                import animation_library
                return self.result({'id':animation_library.save(ws,b['id'])})
            elif p == '/api/animations/excerpt':
                import animation_library
                return self.result({'id':animation_library.excerpt(ws,b['asset'],b['start'],b['end'],b['title'],b.get('crop'),b.get('permission',''))})
            elif p == '/api/animations/reuse':
                ws.artifacts.reuse(b['id'],b['library'],b['version'])
            elif p == '/api/animations/import':
                import animation_library
                return self.result({'id':animation_library.import_illustration(ws,b['id'])})
            elif p == '/api/animations/review':
                import animation_library
                animation_library.review(ws,b['id'],b.get('sha256'),b.get('reviewer'),b.get('evidence'),b.get('clear'),b.get('layout_clear'),b.get('defects',''))
            elif p == '/api/artifacts/toggle':
                ws.artifacts.toggle(b['id'],bool(b['enabled']))
            elif p == '/api/training-intake':
                import learning
                with ws.lock:
                    asset=ws.data['assets'][b['id']]
                    if asset['kind']!='reference':raise ValueError('Only a supplied reference can enter this training intake.')
                    asset['training']=learning.intake(asset,b['metadata']);ws.save()
            elif p == '/api/training-label':
                import learning
                with ws.lock:
                    asset=ws.data['assets'][b['asset']];asset['training']=learning.annotate(asset,b['label']);ws.save()
            elif p == '/api/training-export':
                import learning
                with ws.lock:assets=__import__('copy').deepcopy(ws.data['assets'])
                folder=ws.root/'datasets'/ident();report=learning.export(assets,folder)
                return self.result(dict(folder=str(folder),report=report))
            elif p == '/api/training-report':
                import learning
                with ws.lock:assets=__import__('copy').deepcopy(ws.data['assets'])
                return self.result(learning.dataset(assets))
            elif p == '/api/correction-review':
                if not str(b.get('reviewer','')).strip():raise ValueError('Name the editor who confirmed this correction.')
                with ws.lock:
                    correction=next(c for c in ws.data.get('corrections',[]) if c['id']==b['id'])
                    correction.setdefault('review_history',[]).append(dict(reviewer=b['reviewer'],reason=b.get('reason') or None,confirmed=bool(b.get('confirmed')),time=__import__('time').time()))
                    correction.update(editor_confirmed=bool(b.get('confirmed')),reason=b.get('reason') or None,reviewer=b['reviewer']);ws.save()
            elif p == '/api/source-info':
                with ws.lock:
                    asset=__import__('copy').deepcopy(ws.data['assets'][b['id']]);job=__import__('copy').deepcopy(ws.data['jobs'][b['id']]);exports=[e['id'] for e in ws.data['exports'] if e['job']==job['id']]
                return self.result(dict(id=asset['id'],original_name=asset['name'],local_copy=asset['path'],sha256=__import__('engine.media',fromlist=['sha']).sha(asset['path']),label=job.get('label',asset['name']),collection=job.get('collection',''),archived=job.get('archived',False),exports=exports))
            elif p == '/api/projects':
                import project_media
                tags = project_media.tags(b.get('tags', []))
                name = b.get('name')
                if not isinstance(name, str) or not 1 <= len(name.strip()) <= 80:
                    raise ValueError('Enter a project name of 1–80 characters.')
                name = name.strip()
                with ws.lock:
                    projects = ws.data.get('projects', [])
                    existing = {value.casefold() for value in projects}
                    existing.update(j.get('collection', '').casefold() for j in ws.data['jobs'].values())
                    if name.casefold() in existing:
                        raise __import__('revisions').Conflict('This project name already exists.')
                    ws.data['projects'] = [*projects, name]
                    ws.data.setdefault('project_tags', {})[name] = tags
                    ws.save()
                return self.result({'name': name}, 201)
            elif p == '/api/projects/update':
                import project_media
                tags = project_media.tags(b['tags']) if 'tags' in b else None
                current = b['project']
                if not isinstance(current, str) or not current:
                    raise ValueError('Choose an existing project.')
                updating_name = 'name' in b
                name = b.get('name', current)
                archived = b.get('archived')
                if not isinstance(name, str) or not 1 <= len(name.strip()) <= 80:
                    raise ValueError('Enter a project name of 1–80 characters.')
                if not updating_name and tags is None and type(archived) is not bool:
                    raise ValueError('Choose whether to archive or restore the project.')
                name = name.strip()
                with ws.lock:
                    projects = ws.data.get('projects', [])
                    jobs = list(ws.data['jobs'].values())
                    existing = set(projects) | {job.get('collection', '') for job in jobs}
                    if current not in existing:
                        raise ValueError('Project no longer exists.')
                    members = [job for job in jobs if job.get('collection') == current]
                    if ws.auto_run_lock.locked() or any(job['status'] in ACTIVE for job in members):
                        raise __import__('revisions').Conflict('Wait for this project’s render to finish.')
                    if any(other != current and other.casefold() == name.casefold() for other in existing):
                        raise __import__('revisions').Conflict('This project name already exists.')
                    archive = set(ws.data.get('archived_projects', []))
                    was_archived = current in archive
                    archive.discard(current)
                    is_archived = archived if type(archived) is bool else was_archived
                    if is_archived:
                        archive.add(name)
                    for job in members:
                        job['collection'] = name
                    for asset in ws.data['assets'].values():
                        if asset.get('project_collection') == current:
                            asset['project_collection'] = name
                    project_tags = ws.data.setdefault('project_tags', {})
                    previous_tags = project_tags.pop(current, [])
                    project_tags[name] = previous_tags if tags is None else tags
                    ws.data['projects'] = list(dict.fromkeys([p for p in projects if p != current] + [name]))
                    ws.data['archived_projects'] = sorted(archive)
                    ws.save()
                return self.result({'name': name, 'archived': name in archive})
            elif p == '/api/source-organize':
                with ws.lock:
                    job=ws.data['jobs'][b['id']]
                    if job['status'] in ACTIVE:raise ValueError('Wait for this recording’s render before organizing it.')
                    label=str(b.get('label',job.get('label',''))).strip();collection=str(b.get('collection',job.get('collection',''))).strip()
                    if len(label)>100 or len(collection)>80:raise ValueError('Use a shorter display name or project name.')
                    if collection != job.get('collection', ''):
                        settings = job['settings']
                        attached = [settings.get(key) for key in ('brand_logo', 'brand_clip', 'style_ref')]
                        attached.extend(shot['asset'] for shot in settings.get('inserts', []))
                        if any((ws.data['assets'].get(aid) or {}).get('project_collection') not in (None, '', collection)
                               for aid in attached):
                            raise ValueError('Remove the linked project media before moving this recording.')
                    job.update(label=label,collection=collection,archived=bool(b.get('archived',job.get('archived',False))))
                    ws.save()
            elif p == '/api/reveal':
                if os.name!='nt':raise ValueError('Reveal in Explorer is available on Windows.')
                if b['kind']=='source':path=Path(ws.data['assets'][b['id']]['path'])
                elif b['kind']=='export':path=Path(ws.export(b['id'])['folder'])/'edit.mp4'
                elif b['kind']=='animation':path=Path(ws.data['animation_library'][b['id']]['folder'])/'preview.mp4'
                else:raise ValueError('Choose a source recording or an export.')
                if not path.is_file():raise ValueError('The selected local file is missing.')
                __import__('subprocess').Popen(['explorer.exe','/select,',str(path)])
            elif p == '/api/scripts':
                return self.result(ws.assign_scripts(b['ids'],b['scripts']))
            elif p == '/api/phrases':
                return self.result(ws.phrase_matches(b['id'],b['phrase']))
            elif p == '/api/assign-script':
                ws.resolve_script(b['script_id'],b['job_id'])
            elif p == '/api/analyze-reference':
                return self.result(ws.analyze_reference(b['id'],bool(b.get('full')),b.get('metadata')))
            elif p == '/api/reference-observation':
                ws.correct_observation(b['id'],b['index'],b['observation'],float(b['start']),float(b['end']),b['reviewer'])
            elif p == '/api/preview-cues':
                return self.result(ws.preview_cues(b['id']))
            elif p == "/api/queue":
                return self.result(ws.queue(b["ids"],b.get('request_id'),profiles=b.get('profiles')))
            elif p == "/api/cancel":
                ws.queued_cancel(b["ids"])
            elif p == "/api/match":
                return self.result({"matches": ws.match(b["ids"])})
            elif p == "/api/review":
                return self.result(ws.review(b) or {'ok':True})
            elif p == "/api/setup":
                ws.install()
            elif p == "/api/check":
                from workspace import configure_tools

                ws.tools = configure_tools(ws.root)
            elif p == "/api/quit":
                if (ws.auto_run_lock.locked() or ws.artifacts.generating
                        or any(j["status"] in ACTIVE for j in ws.data["jobs"].values())):
                    raise ValueError("Let the active batch finish before quitting.")
                threading.Thread(target=self.server.shutdown, daemon=True).start()
            else:
                return self.result({"error": "Not found"}, 404)
            self.result({"ok": True})
        except __import__('entitlements').LicenseError as e:
            self.result({'error':str(e),'code':e.code},403)
        except PermissionError as e:
            self.result({'error':str(e)},403)
        except __import__('revisions').Conflict as e:
            self.result({'error':str(e)},409)
        except (ValueError, TypeError, KeyError, StopIteration, IndexError) as e:
            self.result({"error": str(e) or "Invalid request"}, 400)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:
            logging.exception("Local request failed")
            self.result({"error": str(e)}, 500)
        finally:
            if getattr(self,'_public_turn',None) and hasattr(self,'_before_turn'):
                import editing_conversations
                editing_conversations.trace(ws,self._public_turn,u.path,getattr(self,'_turn_request',{'uploaded_bytes':locals().get('n',0)}),getattr(self,'_response_code',500),self._before_turn)


def run():
    pa = argparse.ArgumentParser()
    pa.add_argument("--data")
    pa.add_argument("--no-browser", action="store_true")
    pa.add_argument("--port", type=int, default=0)
    args = pa.parse_args()
    root = Path(
        args.data
        or os.environ.get("CUTROOM_DATA")
        or ((HERE.parent/'output/cutroom-workspace') if HERE.parent.drive.upper()=='D:' else (Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local/share")) / "Cutroom"))
    )
    root.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(filename=root / "cutroom.log", level=logging.WARNING)
    # Hold an OS lock for the entire session, including unfinished batch writes.
    lock = (root / "session.lock").open("a+b")
    lock.seek(0, 2)
    if lock.tell() == 0:
        lock.write(b"0")
        lock.flush()
    lock.seek(0)
    try:
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        if not args.no_browser and (root / "session.url").exists():
            webbrowser.open((root / "session.url").read_text().strip())
        return
    ws = Workspace(root, recover_pilot=True)
    import project_storage
    project_storage.resume_posted(ws)
    server = LocalServer(("127.0.0.1", args.port), Handler)
    server.ws = ws
    server.secret = secrets.token_urlsafe(30)
    server.host = "127.0.0.1:" + str(server.server_port)
    url = "http://" + server.host
    (root / "session.url").write_text(url, encoding="utf8")
    if sys.stdout:
        print(url, flush=True)
    if not args.no_browser:
        threading.Timer(0.22, lambda: webbrowser.open(url)).start()
    try:
        ws.start_recovered_jobs()
        server.serve_forever()
    finally:
        server.server_close()
        ws.pool.shutdown()
        lock.close()


if __name__ == "__main__":
    run()
