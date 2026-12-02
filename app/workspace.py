import copy
import json
import math
import os
import shutil

import subprocess
import threading
import time
import uuid
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from engine import edit, media, planner
from assignments import match_scripts

HERE = Path(__file__).resolve().parent
ACTIVE = {"Queued", "Rendering"}
DEFAULT = dict(
    script="",
    style="clean",
    fit="contain",
    caption_position="bottom",
    style_ref="",
    insert_sound="none",
    inserts=[],
    motion_profile='baseline',motion_intensity=.5,events=[],
    music_mode='off',music_track='calm',music_gain_db=-20,music_asset='',music_automation=[],
    planner_mode='built_in',
    niche='',story_format='auto',
    brand_logo='',brand_clip='',brand_from=0.,brand_to=0.,
    opening_mode='current', posting_cover=None, posting_covers={}, region_emphasis=[],
)


def ident():
    return uuid.uuid4().hex


def clock():
    return time.time()


def atomic(path, value):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf8")
    os.replace(temp, path)


def configure_tools(root):
    configured = os.environ.get('CUTROOM_FFMPEG_BIN')
    if configured:
        folder = str(Path(configured).expanduser().resolve())
        if not all(shutil.which(name, path=folder) for name in ('ffmpeg', 'ffprobe')):
            return False
        search_dirs = os.environ.get('PATH', '').split(os.pathsep)
        os.environ['PATH'] = os.pathsep.join([folder, *[p for p in search_dirs if p != folder]])
        return True
    candidates = [root/'tools/ffmpeg-8.1.2/bin',root / "bin",HERE / "bin", HERE.parent / "bin"]
    if os.name == "nt":
        local = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft/WinGet"
        candidates.extend(
            [
                local / "Links",
                *sorted((local / "Packages").glob("Gyan.FFmpeg*/*/bin"), reverse=True),
            ]
        )
    for p in reversed(candidates):
        if p.is_dir() and str(p) not in os.environ.get("PATH", "").split(os.pathsep):
            os.environ["PATH"] = str(p) + os.pathsep + os.environ.get("PATH", "")
    return bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))


class DuplicateVideo(ValueError):
    def __init__(self, asset):
        self.asset = asset
        super().__init__(f"Identical video already exists: {asset['name']}")


class Workspace:
    def __init__(self, root, *, recover_pilot=False):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        for d in ["assets", "exports", "work"]:
            (self.root / d).mkdir(exist_ok=True)
        self.archive_lock = threading.Lock()
        self.project_import_lock = threading.Lock()
        self.auto_run_lock = threading.Lock()
        self.doc = self.root / "workspace.json"
        self.lock = threading.RLock()
        from evaluation_access import Access
        self.evaluation_access=Access(self.root)
        self.data = (
            json.loads(self.doc.read_text(encoding="utf8"))
            if self.doc.exists()
            else {"assets": {}, "jobs": {}, "exports": []}
        )
        import series_library
        series_library.migrate(self)
        self.pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="cutroom")
        for asset in self.data['assets'].values():self.evaluation_access.asset(asset)
        for task in self.data.get("portrait_renders", {}).values():
            if not task.get("done"):
                task.update(done=True, message="Lần dựng trước bị ngắt. Có thể xuất lại timeline đã lưu.")
        self.setup = ""
        self.installing = False
        for j in self.data["jobs"].values():
            j["settings"] = {**copy.deepcopy(DEFAULT), **j["settings"]}
            for insert in j['settings']['inserts']:insert.setdefault('id',ident())
            if j["status"] in ACTIVE:
                if recover_pilot and self._recover_pilot(j):
                    continue
                j.update(status="Interrupted", stage="Render stopped. Queue this clip again.")
        self.save()
        self.tools = configure_tools(self.root)
        from artifact_store import ArtifactStore
        self.artifacts=ArtifactStore(self)
        from generative import GenerativeStore
        self.generative=GenerativeStore(self)
        import asr_setup
        self.speech_setup=asr_setup.Setup(self.root)

    def _recover_pilot(self, job):
        """Recover only an accepted pilot command at its unchanged revision."""
        job_id = job.get('pilot_job_id')
        if (not job_id or job.get('pilot_job_revision') != job['revision']
                or not any(record['job_id'] == job_id and record['recording'] == job['id']
                           and record['revision'] == job['revision']
                           for record in self.data.get('pilot_requests', {}).values())
                or job.get('pilot_attempt', 1) >= 3):
            return False
        job.update(status='Queued', stage='Recovered accepted command after service restart')
        return True

    def start_recovered_jobs(self):
        for job in self.data['jobs'].values():
            if job['status'] == 'Queued' and job.get('pilot_job_id'):
                self.pool.submit(self.run, job['id'])

    def save(self):
        if getattr(self,'_save_deferred',False):return
        atomic(self.doc, self.data)

    def snapshot(self):
        with self.lock:
            d = copy.deepcopy(self.data)
            from delivery_registry import indexed
            d["delivered_outputs"] = indexed(self.root, d)
            if d.get("portrait_renders"):
                from portrait_delivery import indexed as portrait_outputs
                d["delivered_outputs"] += [item for item in portrait_outputs(self.root, d, self.evaluation_access)
                                           if item.get("media_url", "").startswith("/delivered-media/")]
            d['scene_generating']=sorted(self.artifacts.generating)
            model_file=self.root/'models/animation-spec/candidate.json'
            d['animation_model']=({k:v for k,v in json.loads(model_file.read_text(encoding='utf-8')).items() if k!='folder'} if model_file.exists() else None)
            for v in d["assets"].values():
                v.pop("path", None)
            for e in d["exports"]:
                e.pop("folder", None)
            for artifact in d.get('artifacts',{}).values():
                artifact.pop('folder',None)
                for version in artifact.get('versions',[]):version.pop('folder',None)
            for item in d.get('animation_library',{}).values():item.pop('folder',None)
            for item in d.get('benchmarks',{}).values():item.pop('folder',None)
            for item in d.get('opening_auditions',{}).values():item.pop('folder',None)
            return {
                **d,
                "tools": self.tools,
                "setup": self.setup,
                "installing": self.installing,
                "platform": os.name,
                "workers": 2,
                "auto_run_active": self.auto_run_lock.locked(),
                "thc_license": __import__('entitlements').status(self.root),
                "thc_python": __import__('asr_setup').python_executable(),
                "thc_cli": str(HERE/'cli.py'),
                "version":__import__('version').VERSION,
                "speech_setup":self.speech_setup.snapshot(),
                "data_folder": str(self.root),
                "capabilities": {'local_renderer':self.tools,'openbot':{'cli_found':bool(shutil.which('openbot')),'connected':False},'mausbot':{'cli_found':bool(shutil.which('mausbot')),'connected':False},'trained_presets':False,'review_drafts':True},
            }

    def import_asset(self, path, name, kind, parent_source=None, collection='',source_role=None,owners=(),
                     *, project_role=None):
        if kind == 'host' or (kind == 'reference' and project_role):
            with self.project_import_lock:
                return self._import_asset(path, name, kind, parent_source, collection, source_role, owners, project_role)
        return self._import_asset(path, name, kind, parent_source, collection, source_role, owners, project_role)

    def _import_asset(self, path, name, kind, parent_source, collection, source_role, owners, project_role):
        self.evaluation_access.import_media(path)
        project_fields = {}
        if project_role is not None:
            import project_media
            if project_media.KINDS.get(project_role) != kind:
                raise ValueError('Choose a file matching the project media type.')
            if collection not in project_media.names(self.data) or collection in self.data.get('archived_projects', []):
                raise ValueError('Choose an active project for the media.')
            source_role = 'broll' if project_role == 'broll' else None
            project_fields = dict(project_collection=collection, project_role=project_role)
        if source_role not in (None,'broll','style_reference'):raise ValueError('Choose B-roll or style reference')
        with self.lock:
            if parent_source and (kind!='host' or parent_source not in self.data['jobs']):raise ValueError('Choose an existing source recording for a new take.')
            parent=copy.deepcopy(self.data['jobs'].get(parent_source)) if parent_source else None
        self.tools = configure_tools(self.root)
        if not self.tools:
            raise ValueError("Install FFmpeg and FFprobe using the setup panel first.")
        streams = media.probe(path)
        if kind=='graphic':
            video=next((s for s in streams if s['codec_type']=='video'),None)
            if not video:raise ValueError('Choose a decodable PNG or JPEG image.')
            asset_id=ident();dest=self.root/'assets'/(asset_id+Path(name).suffix.lower());path.replace(dest);thumb=self.root/'assets'/(asset_id+'.jpg')
            media.ff('-i',dest,'-frames:v','1','-vf','scale=300:200:force_original_aspect_ratio=decrease,pad=300:200:(ow-iw)/2:(oh-ih)/2',thumb)
            with self.lock:self.data['assets'][asset_id]=dict(id=asset_id,kind='graphic',name=name,path=str(dest),duration=0,width=video['width'],height=video['height'],thumb=True,created=clock(),**project_fields);self.save()
            return asset_id
        if kind=='music':
            audio=next((s for s in streams if s['codec_type']=='audio'),None)
            if not audio:raise ValueError('Choose a decodable audio track.')
            asset_id=ident();dest=self.root/'assets'/(asset_id+Path(name).suffix.lower());path.replace(dest)
            with self.lock:
                self.data['assets'][asset_id]=dict(id=asset_id,kind='music',name=name,path=str(dest),duration=media.duration(audio),width=0,height=0,thumb=False,created=clock(),permitted_use='Music explicitly assigned by local operator; clearance declaration recorded in UI')
                self.save()
            return asset_id
        video = next(
            (
                s
                for s in streams
                if s["codec_type"] == "video" and not s.get("disposition", {}).get("attached_pic")
            ),
            None,
        )
        if video is None:
            raise ValueError("This file has no video track.")
        if kind == "host" and not any(s["codec_type"] == "audio" for s in streams):
            raise ValueError("A talking-head recording needs an audio track.")
        source_hash = media.sha(path)
        if kind == 'host':
            with self.lock:
                if any(entry.get('sha256') == source_hash for entry in self.data['exports']):
                    raise ValueError('This MP4 is already a Cutroom export. Open it in Outputs.')
        original_name = name
        if kind == 'host' or (kind == 'reference' and project_role):
            scope = parent['collection'] if parent else collection
            with self.lock:
                scoped = [asset for asset in self.data['assets'].values()
                          if (asset.get('kind') == 'host' and self.data['jobs'].get(asset['id'], {}).get('collection') == scope)
                          or (asset.get('kind') == 'reference' and asset.get('project_collection') == scope)]
                for asset in scoped:
                    same_role = asset.get('kind') == kind and asset.get('project_role') == project_role
                    if same_role and asset.get('source_sha256') == source_hash:
                        raise DuplicateVideo(asset)
                names = {unicodedata.normalize('NFC', asset['name']).casefold() for asset in scoped}
                base, suffix = Path(name).stem, Path(name).suffix
                number = 2
                while unicodedata.normalize('NFC', name).casefold() in names:
                    name = f'{base} ({number}){suffix}'
                    number += 1
        asset_id = ident()
        length = media.duration(video)
        source_dir=self.root/'assets'/'sources'/asset_id
        source_dir.mkdir(parents=True,exist_ok=True)
        fname=source_dir/(Path(name).stem[:70]+Path(name).suffix.lower())
        path.replace(fname)
        thumb = self.root / "assets" / (asset_id + ".jpg")
        try:
            media.ff(
                "-ss",
                str(min(length * 0.15, 0.7)),
                "-i",
                fname,
                "-frames:v",
                "1",
                "-vf",
                "scale=300:200:force_original_aspect_ratio=decrease,pad=300:200:(ow-iw)/2:(oh-ih)/2",
                "-threads",
                "1",
                thumb,
            )
        except (OSError, ValueError):
            pass
        out = {
            "id": asset_id,
            "kind": kind,
            "name": name,
            "original_name": original_name,
            "duration": length,
            "width": video["width"],
            "height": video["height"],
            "path": str(fname),
            "source_sha256": source_hash,
            "created": clock(),
            "thumb": thumb.exists(),
            "source_role":source_role,"owner_jobs":list(owners),
            **project_fields,
        }
        with self.lock:
            self.data["assets"][asset_id] = out
            if kind == "host":
                family=parent.get('source_family',parent['id']) if parent else asset_id
                take=max([j.get('take_number',1) for j in self.data['jobs'].values() if j.get('source_family',j['id'])==family]+[0])+1
                settings=copy.deepcopy(DEFAULT)
                if parent:
                    for k in DEFAULT:
                        if k not in ('script','inserts','events','posting_cover','posting_covers','region_emphasis'):settings[k]=copy.deepcopy(parent['settings'].get(k,DEFAULT[k]))
                self.data["jobs"][asset_id] = {
                    "id": asset_id,
                    "settings": settings,
                    "source_family":family,"parent_source":parent_source,"take_number":take,
                    "collection":parent.get('collection','') if parent else str(collection)[:80],
                    "label":parent.get('label','') if parent else '',
                    "reference_script":parent['settings']['script'] if parent else '',
                    "status": "Draft",
                    "stage": "New take: attach and align this recording’s own script." if parent else '',
                    "revision": 0,
                    "latest": "",
                    "updated": clock(),
                }
            self.save()
        return asset_id

    def valid(self, j, opts):
        import creator
        if not isinstance(opts.get('niche',''),str) or len(opts.get('niche',''))>500:raise ValueError('Describe the niche in up to500characters')
        if opts.get('story_format','auto') not in ('auto',*creator.FORMATS):raise ValueError('Choose an editorial recipe')
        if opts.get('opening_mode','current') not in ('current','host_first','proof_first'):raise ValueError('Choose an available opening')
        configured = opts.get('posting_covers', {})
        if not isinstance(configured, dict) or set(configured)-set(media.OUTPUT_PROFILES):
            raise ValueError('Choose a cover for a supported output profile.')
        covers = dict(configured)
        if opts.get('posting_cover') is not None:
            covers.setdefault('9:16', opts['posting_cover'])
        for profile, cover in covers.items():
            if (not isinstance(cover, dict) or set(cover) != {'export', 'id'}
                    or not all(isinstance(value, str) for value in cover.values())
                    or not any(e['id'] == cover['export'] and e['job'] == j['id']
                               and e.get('output_profile','9:16') == profile for e in self.data['exports'])):
                raise ValueError('The cover must come from an export of this recording.')
        import project_media
        if opts.get('brand_logo'):
            logo=self.data['assets'].get(opts['brand_logo'])
            if (not logo or logo['kind'] != 'graphic' or logo.get('project_role') not in (None, 'logo')
                    or not project_media.belongs(logo, j)):
                raise ValueError('Choose a logo from this project.')
        if opts.get('brand_clip'):
            clip = self.data['assets'].get(opts['brand_clip'])
            if not clip or clip['kind'] != 'reference' or clip.get('source_role') == 'style_reference':
                raise ValueError('Choose an imported clip cleared for use as branding.')
            if not project_media.belongs(clip, j) or clip.get('project_role') not in (None, 'logo-animation'):
                raise ValueError('Choose a branding animation from this project.')
            if clip.get('owner_jobs') and j['id'] not in clip['owner_jobs']:
                raise ValueError('The branding clip is assigned to a different recording.')
        for field in ('brand_from','brand_to'):
            if type(opts.get(field,0)) not in (float,int) or not math.isfinite(opts.get(field,0)) or opts.get(field,0)<0:raise ValueError('Logo times must be nonnegative seconds')
        if opts.get('brand_to',0) and opts['brand_to']<=opts.get('brand_from',0):raise ValueError('Logo end must follow its start')
        if opts.get('planner_mode','built_in') not in ('built_in','base','base_rag','fine_tuned'):raise ValueError('Choose an available decision planner.')
        if set(opts) - set(DEFAULT):
            raise ValueError("Unknown project setting.")
        effects = opts.get('region_emphasis', [])
        if not isinstance(effects, list) or len(effects) > 48:
            raise ValueError('Use up to 48 region effects on a recording.')
        if effects:
            from playhead import REGION_COLORS
            from style_annotations import region_geometry
            for effect in effects:
                if (not isinstance(effect, dict)
                        or set(effect) != {'source_start', 'source_end', 'profile', 'region', 'palette'}
                        or effect['profile'] not in media.OUTPUT_PROFILES or effect['palette'] not in REGION_COLORS):
                    raise ValueError('Invalid graphic effect.')
                start, end = effect['source_start'], effect['source_end']
                if any(type(t) not in (int, float) or not math.isfinite(t) for t in (start, end)):
                    raise ValueError('Use numeric times for the graphic effect.')
                if not (0 <= start < end <= self.data['assets'][j['id']]['duration'] + .001 and .199 <= end-start <= .801):
                    raise ValueError('Use a short graphic effect within the recording.')
                region_geometry(effect['region'])
        if opts['motion_profile'] not in ('baseline','reference','calm','focus','reference_badges'):raise ValueError('Choose an available built-in motion profile.')
        if not isinstance(opts['motion_intensity'],(float,int)) or not math.isfinite(opts['motion_intensity']) or not 0<=opts['motion_intensity']<=1:raise ValueError('Motion intensity must be0–1.')
        if not isinstance(opts.get('music_automation',[]),list):raise ValueError('Use bounded source-bound music cues')
        for cue in opts.get('music_automation',[]):
            span=cue.get('source_range',[])
            if len(span)!=2 or any(type(v) not in (int,float) or not math.isfinite(v) for v in span) or not 0<=span[0]<span[1]<=self.data['assets'][j['id']]['duration']+.001:raise ValueError('Music cue leaves recording')
            if type(cue.get('gain_db')) not in (int,float) or not math.isfinite(cue['gain_db']) or not -24<=cue['gain_db']<=6:raise ValueError('Music cue gain is out of bounds')
        if opts['music_mode'] not in ('off','auto','my_track'):raise ValueError('Choose Music Off, Choose automatically, or My track.')
        if opts['music_track'] not in ('calm','tutorial'):raise ValueError('Choose an available instrumental bed.')
        if not isinstance(opts['music_gain_db'],(int,float)) or not math.isfinite(opts['music_gain_db']) or not -60<=opts['music_gain_db']<=0:raise ValueError('Music gain must be−60–0dB.')
        if not isinstance(opts['events'],list) or len(opts['events'])>100:raise ValueError('Use up to100independent cues.')
        if opts["insert_sound"] not in ("none", "click", "slide", "chime"):
            raise ValueError("Choose an available cutaway sound.")
        if (
            opts["style"] not in ("clean", "focus")
            or opts["fit"] not in ("contain", "cover")
            or opts["caption_position"] not in ("top", "bottom")
        ):
            raise ValueError("Invalid visual settings.")
        if not isinstance(opts["script"], str) or len(opts["script"]) > 200000:
            raise ValueError("Use a script of up to 200,000 characters.")

        def ref(aid):
            a = self.data["assets"].get(aid)
            if (not a or a['kind'] != 'reference' or not project_media.belongs(a, j)
                    or a.get('project_role') == 'logo-animation'):
                raise ValueError('Choose footage available to this project.')
            return a

        if opts["style_ref"]:
            ref(opts["style_ref"])
        if not isinstance(opts["inserts"], list) or len(opts["inserts"]) > 32:
            raise ValueError("Use up to 32 cutaways per video.")
        end = 0
        length = self.data["assets"][j["id"]]["duration"]
        for q in sorted(opts["inserts"], key=lambda x: x["at"]):
            from engine.layouts import options
            options(q)
            a = ref(q["asset"])
            from proof_assignments import assignment
            assignment(q,a)
            if 'landscape_crop' in q:
                crop = q['landscape_crop']
                if (not isinstance(crop, list) or len(crop)!=4
                        or any(type(n) is not int for n in crop)):
                    raise ValueError('Landscape crop must be [width,height,x,y] in source pixels.')
                w,h,x,y = crop
                if min(w,h)<2 or min(x,y)<0 or x+w>a['width'] or y+h>a['height']:
                    raise ValueError('Landscape crop extends outside its source.')
            if not all(
                isinstance(q.get(k), (float, int)) and math.isfinite(q[k])
                for k in ("at", "offset", "duration")
            ):
                raise ValueError("Cutaway times must be numbers.")
            cue = q.get("cue", "")
            if not isinstance(cue, str) or len(cue) > 240:
                raise ValueError("Use a short phrase for the spoken cue.")
            if (
                q["offset"] < 0
                or q["duration"] < 1 / 30
                or q["offset"] + q["duration"] > a["duration"] + 0.00001
            ):
                raise ValueError("The cutaway must fit its source footage.")
            if not cue.strip():
                if q["at"] < end-0.000001 or q["at"] + q["duration"] > length + 0.00001:
                    raise ValueError("Cutaways must fit the recording without overlapping.")
                end = q["at"] + q["duration"]

    def update(self, ids, changes, expected_revisions=None):
        with self.lock:
            import revisions
            if not isinstance(ids,list) or not ids or any(not isinstance(k,str) for k in ids):
                raise ValueError('Select one or more recording IDs.')
            if not isinstance(changes,dict):raise ValueError('Supply changed settings as an object.')
            jobs = [self.data["jobs"][key] for key in dict.fromkeys(ids)]
            if expected_revisions is not None:
                if not isinstance(expected_revisions,dict) or set(expected_revisions)!=set(ids) or any(type(v) is not int for v in expected_revisions.values()):
                    raise ValueError('Supply an integer revision for every selected recording.')
                if any(j['revision']!=expected_revisions[j['id']] for j in jobs):
                    raise revisions.Conflict('A selected recording changed. Reopen its settings before saving; your unsaved changes are preserved.')
            prepared = []
            for j in jobs:
                if j["status"] in ACTIVE:
                    raise ValueError("A queued or rendering clip is locked until it finishes.")
                if any(k in j.get('style_locks',{}) and changes[k]!=j['style_locks'][k] for k in changes):
                    raise ValueError('Unlock the selected style field before changing it')
                opts = {**j["settings"], **copy.deepcopy(changes)}
                for insert in opts['inserts']:insert.setdefault('id',ident())
                self.valid(j, opts)
                prepared.append(opts)
            previous=copy.deepcopy(self.data)
            try:
                for j, opts in zip(jobs, prepared):
                    if opts != j["settings"]:
                        if any(k in changes for k in ('events','inserts')):
                            self.data.setdefault('corrections',[]).append(dict(id=ident(),job=j['id'],source=self.data['assets'][j['id']]['path'],source_sha256=media.sha(self.data['assets'][j['id']]['path']),before={k:copy.deepcopy(j['settings'][k]) for k in changes},after=copy.deepcopy(changes),reason=None,editor_confirmed=False,created=clock(),alignment='stable source anchors; not a training label until reviewed'))
                        j.update(
                            settings=opts,
                            status="Draft",
                            stage="",
                            updated=clock(),
                            revision=j["revision"] + 1,
                        )
                        if 'script' in changes:j.pop('script_issue',None)
                        if 'script' in changes:self.artifacts.invalidate_script(j['id'],opts['script'])
                        import revisions
                        j['manual_style_fields']=sorted(set(j.get('manual_style_fields',[])) | (set(changes)&set(revisions.STYLE_FIELDS)))
                self.save()
                return {j['id']:j['revision'] for j in jobs}
            except BaseException:
                self.data=previous
                raise

    def assign_scripts(self,ids,scripts):
        with self.lock:
            assigned,unresolved=match_scripts(self.data['jobs'],self.data['assets'],ids,scripts)
            if any(self.data['jobs'][key]['status'] in ACTIVE for key in ids):raise ValueError('Wait for these recordings to finish rendering before importing scripts.')
            # All matches are resolved first; duplicates never win by import order.
            for key,script in assigned:self.update([key],{'script':script['text']})
            for item in unresolved:
                item['id']=ident()
                for key in item['candidates']:
                    if not self.data['jobs'][key]['settings']['script'].strip():self.data['jobs'][key].update(script_issue='Ambiguous script · assign manually',status='Needs input')
            self.data['script_inbox']=self.data.get('script_inbox',[])+unresolved
            self.save()
            return {'matched':len(assigned),'unresolved':unresolved}

    def resolve_script(self,script_id,job_id):
        with self.lock:
            entry=next(x for x in self.data.get('script_inbox',[]) if x['id']==script_id)
            self.update([job_id],{'script':entry['text']})
            self.data['script_inbox']=[x for x in self.data['script_inbox'] if x['id']!=script_id]
            self.save()

    def phrase_matches(self,key,phrase):
        with self.lock:
            job=copy.deepcopy(self.data['jobs'][key]);host=copy.deepcopy(self.data['assets'][key])
        groups,timing=planner.script_groups(job['settings']['script'],host['duration'],Path(host['path']))
        words=[w for g in groups for w in g];hits=planner.hits([planner.word_key(w[2]) for w in words],[planner.word_key(w) for w in phrase.split()])
        return {'timing':timing,'matches':[{'occurrence':n,'at':words[i][0],'context':' '.join(w[2] for w in words[max(0,i-4):i+len(phrase.split())+4])} for n,i in enumerate(hits)]}

    def analyze_reference(self,key,full=False,metadata=None):
        from engine.references import analyze
        with self.lock:asset=copy.deepcopy(self.data['assets'][key])
        if asset['kind']!='reference':raise ValueError('Choose reference footage to analyze.')
        result=analyze(asset['path'],asset['duration'],full)
        with self.lock:
            self.data['assets'][key]['analysis']=result
            if metadata:self.data['assets'][key]['provenance']={k:metadata.get(k) for k in ('creator','series','language','permitted_uses')}
            self.save()
        return result

    def correct_observation(self,key,index,observation,start,end,reviewer):
        with self.lock:
            asset=self.data['assets'][key]
            if not reviewer.strip() or not observation.strip() or not 0<=start<end<=asset['duration']:raise ValueError('Add reviewer, observation and an in-range source interval.')
            old=asset['analysis']['observations'][index]
            asset['analysis'].setdefault('review_history',[]).append(copy.deepcopy(old))
            old.update(observation=observation,source_range=[start,end],status='human_confirmed',reviewer=reviewer,confidence=1)
            self.save()

    def preview_cues(self,key,settings=None):
        with self.lock:
            job=self.data['jobs'][key];host=copy.deepcopy(self.data['assets'][key]);assets=copy.deepcopy(self.data['assets']);settings=copy.deepcopy(settings or job['settings'])
        plan,notes=planner.build(host,settings,assets)
        with self.lock:self.artifacts.apply(key,plan)
        import planner_policy
        notes['planner']=planner_policy.apply(self.root,host,settings,plan,assets)
        from engine.enhance import events_for
        return {'events':events_for(plan,[[0,host['duration'],0]]),'analysis':notes,'plan':plan}

    def queue(self, ids, request_id=None, *, profiles=None, remember_profiles=True, start=True):
        with self.lock:
            import revisions
            if not isinstance(ids,list) or any(not isinstance(k,str) for k in ids):raise ValueError('Choose recording IDs.')
            ids_key = sorted(set(ids))
            selected = media.output_profiles(profiles) if profiles is not None else None
            choices = [(k, selected or media.output_profiles(self.data['jobs'].get(k, {}).get('output_profiles')))
                       for k in ids_key]
            request_payload = revisions.digest(ids_key if all(p == ['9:16'] for _, p in choices) else choices)
            if request_id:
                if not isinstance(request_id,str) or not 8<=len(request_id)<=128:raise ValueError('Use a stable queue request ID of 8–128 characters.')
                if request_id in self.data.get('queue_requests',{}):
                    if self.data.get('queue_request_payloads',{}).get(request_id)!=request_payload:
                        raise revisions.Conflict('This queue ID has a different or legacy unverified payload. Inspect its prior job; use a new ID for a deliberate new render.')
                    return copy.deepcopy(self.data['queue_requests'][request_id])
            from entitlements import require
            require(self.root)
            self.tools = configure_tools(self.root)
            if not self.tools:
                raise ValueError("FFmpeg and FFprobe must be installed before rendering.")
            jobs = [self.data["jobs"][key] for key in dict.fromkeys(ids)]
            before=copy.deepcopy(self.data)
            try:
                pending = []
                skipped = []
                for j in jobs:
                    if j["status"] in ACTIVE:
                        continue
                    if j.get('archived'):
                        skipped.append(self.data['assets'][j['id']]['name']);continue
                    try:
                        if not j["settings"]["script"].strip() and not j.get('creator_requested'):
                            raise ValueError("Add a script to render this recording.")
                        if j.get('script_issue'):raise ValueError(j['script_issue'])
                        self.valid(j, j["settings"])
                    except ValueError as err:
                        j.update(status="Needs input", stage=str(err))
                        skipped.append(self.data["assets"][j["id"]]["name"])
                        continue
                    pending.append(j)
                for j in pending:
                    active_profiles = selected or media.output_profiles(j.get('output_profiles'))
                    j.pop('pilot_job_id',None)
                    j.pop('pilot_job_revision',None)
                    j.pop('pilot_attempt',None)
                    j.pop('pilot_artifacts',None)
                    j.update(status="Queued", stage="Waiting for an encoder", queued_profiles=active_profiles)
                    if selected is not None and remember_profiles:
                        j['output_profiles'] = selected
                result={"queued": len(pending), "skipped": skipped}
                if request_id:
                    requests=self.data.setdefault('queue_requests',{});requests[request_id]=result
                    self.data.setdefault('queue_request_payloads',{})[request_id]=request_payload
                self.save()
            except BaseException:
                self.data=before
                raise
            if start:
                for j in pending:
                    self.pool.submit(self.run, j["id"])
            return result

    def stage(self, key, s):
        with self.lock:
            self.data["jobs"][key]["stage"] = s
            self.save()

    def run(self, key):
        with self.lock:
            job = self.data['jobs'][key]
            if job['status'] != 'Queued':
                return
            profiles = media.output_profiles(job.get('queued_profiles'))
            job.update(status='Rendering', stage='Analyzing speech')
            pilot_id = job.get('pilot_job_id')
            saved = {}
            if pilot_id:
                job['pilot_attempt'] = job.get('pilot_attempt', 0) + 1
                for entry in self.data['exports']:
                    if (entry.get('pilot_job_id') == pilot_id and entry['revision'] == job['revision']
                            and entry['job'] == key):
                        saved[entry['output_profile']] = entry
            self.save()
        results = {}
        for profile in profiles:
            entry = saved.get(profile)
            try:
                if entry is None and pilot_id:
                    entry = self._reconcile_pilot_export(job, profile)
                if not entry:
                    results[profile] = self._render_profile(key, profile)
                    continue
                master = (Path(entry['folder']) / 'edit.mp4').resolve(strict=True)
                master.relative_to(self.root / 'exports' / entry['id'])
                if media.sha(master) != entry['sha256']:
                    raise ValueError('Published master hash changed.')
            except (OSError, ValueError, TypeError, KeyError) as error:
                results[profile] = dict(status='Failed', stage=f'Recovery needs input: {error}')
                continue
            verdict = {'BLOCKED': 'Failed', 'REVISE': 'Needs revision'}.get(entry['verdict'], 'For review')
            results[profile] = dict(status=verdict, stage='Preserved verified export from earlier attempt',
                                    export_id=entry['id'], revision=entry['revision'])
        with self.lock:
            statuses = {result['status'] for result in results.values()}
            status = next(s for s in ('Failed', 'Needs revision', 'For review') if s in statuses)
            stage = (' · '.join(f"{p} {r['stage']}" for p, r in results.items())
                     if len(profiles) > 1 else results[profiles[0]]['stage'])
            job.update(status=status, stage=stage, profile_results=results)
            job.pop('queued_profiles', None)
            self.save()

    def _reconcile_pilot_export(self, job, profile):
        eid = job.get('pilot_artifacts', {}).get(profile)
        if not eid:
            return None
        folder = self.root / 'exports' / eid
        if not folder.exists():
            return None
        if folder.resolve() != folder:
            raise ValueError('Published export folder points outside its reserved location.')
        journal = json.loads((folder / 'publish-manifest.json').read_text(encoding='utf-8'))
        entry = journal['entry']
        expected = (eid, job['id'], job['revision'], profile, job['pilot_job_id'])
        if (journal['schema'] != 1
                or tuple(entry[k] for k in ('id', 'job', 'revision', 'output_profile', 'pilot_job_id')) != expected
                or media.sha(folder / 'edit.mp4') != entry['sha256']
                or media.sha(folder / 'qc.json') != journal['qc_sha256']):
            raise ValueError('Published draft does not match the reserved artifact.')
        entry['folder'] = str(folder)
        with self.lock:
            self.data['exports'].append(entry)
            job['latest'] = eid
            try:
                self.save()
            except BaseException:
                self.data['exports'].pop()
                raise
        return entry

    def _render_profile(self, key, profile):
        started = time.monotonic()
        with self.lock:
            j = self.data['jobs'][key]
            j['stage'] = f'Analyzing speech · {profile}'
            self.save()
            settings = copy.deepcopy(j["settings"])
            revision = j["revision"]
            assets = copy.deepcopy(self.data["assets"])
            host = assets[key]
            finance_record = copy.deepcopy(j.get('finance_contract'))
            reserved = j.get('pilot_artifacts', {}).get(profile)
            pilot_id = j.get('pilot_job_id') if j.get('pilot_job_revision') == revision else None
            previous=next((copy.deepcopy(e) for e in reversed(self.data['exports']) if e['job']==key
                           and e.get('output_profile','9:16')==profile),None)
        eid = reserved or ident()
        temp = self.root / "work" / (f'{eid}-{ident()}' if reserved else eid)
        try:
            temp.mkdir()
            if host.get('source_sha256') and media.sha(host['path'])!=host['source_sha256']:raise ValueError('The original source file changed. Import it as a new take; prior timings were preserved.')
            creator_context=None
            if j.get('creator_requested'):
                import creator
                settings,creator_context=creator.prepare(self,key,settings,host,assets)
            elif j.get('creator'):
                import creator
                creator_context=creator.refresh(j['creator'],j.get('transcript'),settings,host,assets,key)
            refid=settings.get('style_ref')
            reused_ref=bool(refid and assets[refid].get('analysis'))
            if refid and media.sha(assets[refid]['path'])!=assets[refid].get('source_sha256'):raise ValueError('Style reference changed. Import the replacement; prior analysis and edits were preserved.')
            if refid and not reused_ref:
                self.stage(key,'Analyzing reference pacing locally')
                assets[refid]['analysis']=self.analyze_reference(refid)
            plan, notes = planner.build(host, settings, assets)
            if creator_context:
                import creator
                creator.apply(plan,creator_context,j.get('transcript'),settings['script'],host)
                creator_context=copy.deepcopy(plan['creator']);notes['creator']=creator_context
                with self.lock:j['creator']=copy.deepcopy(creator_context);self.save()
            with self.lock:self.artifacts.apply(key,plan)
            import series_studio,series_library
            series_library.validate_output(self,key,settings)
            series_studio.assemble(self,key,plan)
            if creator_context:
                import openings
                openings.apply(plan,settings,assets)
            import planner_policy
            notes['planner']=planner_policy.apply(self.root,host,settings,plan,assets)
            if settings.get('brand_clip'):
                notes['brand_clip'] = edit.attach_brand_clip(plan, assets[settings['brand_clip']], host['duration'])
            notes['profile_layout'] = edit.adapt_profile(plan, profile)
            binding=j.get('finance_style2')
            if binding:
                import finance_style2
                if binding['source_sha256']==host['source_sha256'] and binding['script_sha256']==finance_style2.digest(settings['script']):
                    if binding['renderer_sha256']!=media.sha(finance_style2.__file__):
                        raise ValueError('Finance Style 2 routing changed. Run auto-edit again for this recording.')
                    notes['finance_style2']={**binding,'profile_supported':profile=='9:16'}
                    if profile=='9:16':
                        plan['finance_style2']=notes['finance_style2']
                    plan['music']={'mode':'off'}
                    plan['insert_sound']='none'
                    plan['events']=[e for e in plan['events']
                                    if e['anchor'].get('timeline_source_pts',e['anchor']['source_pts'])>=3]
            media.write_json(temp/'planner-receipt.json',notes['planner'])
            fonts = temp / "fonts"
            fonts.mkdir()
            shutil.copy2(HERE / "fonts/DejaVuSans-Bold.ttf", fonts)
            if settings.get('posting_cover') or settings.get('posting_covers'):
                import publish
                publish.apply(self, settings, plan)
            import qc_bridge
            if finance_record:
                import finance_contract
                finance_contract.before_render(finance_record,revision,host,settings,plan,temp,j.get('transcript'))
            qc_bridge.prepare_export(temp,host,settings,plan)
            qc_bridge.preflight(temp)
            self.stage(key, "Encoding and checking playback")
            import revision_cache
            reused=bool(previous and revision_cache.reuse(previous['folder'],previous['sha256'],host['path'],plan,temp))
            # The post-render six-gate checker fully decodes the exact master.
            if not reused:edit.render(Path(host["path"]), plan, temp,verify_decode=False)
            self.stage(key,'Verifying exact master and render dependencies')
            qc_bridge.verify_dependencies(temp)
            if os.environ.get('CUTROOM_VERIFY_REPRODUCTION')=='1':qc_bridge.verify_reproduction(temp,host,plan,edit.render)
            report = json.loads((temp / "edit-review.json").read_text(encoding="utf8"))
            report.update(notes)
            report["review_required"] = [
                "Listen to the full narration",
                "Check caption timing and visual proof on a phone",
            ]
            media.write_json(temp / "edit-review.json", report)
            asset_by_path = {a["path"]: a for a in assets.values()}
            for cue in plan["proof"]:
                source_path=cue.pop('file');a=asset_by_path.get(source_path)
                if a is None and cue.get('artifact_id'):
                    scene=self.data['artifacts'][cue['artifact_id']];a={'id':scene['id'],'name':scene['plan']['title']+' · original artifact'}
                if a is None:raise ValueError('A planned source asset is no longer available: '+source_path)
                cue.update(asset_id=a["id"], source_name=a["name"])
            ref_ids = {q["asset"] for q in settings["inserts"]}
            if settings.get("style_ref"):
                ref_ids.add(settings["style_ref"])
            ref_ids.update(settings[k] for k in ('brand_logo','brand_clip') if settings.get(k))
            sources = {aid: assets[aid]["name"] for aid in sorted(ref_ids)}
            media.write_json(
                temp / "project.json",
                {
                    "job": key,
                    "source": host["name"],
                    "revision": revision,
                    "settings": settings,
                    "references": sources,
                    "plan": plan,
                    "analysis": notes,
                },
            )
            folder = self.root / "exports" / eid
            self.stage(key,'Running six-gate QC')
            kit_report=qc_bridge.check(temp)
            report['verified']['full_decode']=any(c.get('id')=='full_decode' and c.get('status')=='PASS' for c in kit_report.get('gates',{}).get('F',{}).get('checks',[]))
            report['kit_qc']={k:kit_report.get(k) for k in ('status','gates','issues','pending','measurements')}
            report['performance']=dict(elapsed_seconds=round(time.monotonic()-started,3),clip_seconds=host['duration'],
                reused_transcript=bool(creator_context and creator_context.get('reused_transcript')),
                reused_encoded_tail=reused, reused_reference_analysis=reused_ref,
                disk_bytes=sum(f.stat().st_size for f in temp.rglob('*') if f.is_file()),
                automatic_second_render=os.environ.get('CUTROOM_VERIFY_REPRODUCTION')=='1')
            media.write_json(temp/'edit-review.json',report)
            if (temp/'repeatability.json').exists():
                repeated=json.loads((temp/'repeatability.json').read_text(encoding='utf-8'))
                repeated['rerender_path']=str(folder/'reopened/edit.mp4')
                media.write_json(temp/'repeatability.json',repeated)
            entry = dict(id=eid, job=key, name=host['name'], revision=revision,
                         output_profile=profile, auto_render_binding=j.get('auto_render_binding'),
                         pilot_job_id=pilot_id, created=clock(), duration=report['verified']['video_s'],
                         timing=notes['timing'], sha256=report['verified']['sha256'],
                         verdict=kit_report['status'], technical=report)
            if finance_record:
                finance_contract.after_render(temp,entry)
            if reserved:
                media.write_json(temp/'publish-manifest.json',
                                 dict(schema=1, entry=entry, qc_sha256=media.sha(temp/'qc.json')))
            with self.lock:
                if reserved and (j.get('pilot_job_id') != pilot_id or j.get('pilot_artifacts', {}).get(profile) != eid):
                    raise ValueError('The worker is no longer responsible for this artifact.')
                temp.rename(folder)
                entry['folder'] = str(folder)
                self.data['exports'].append(entry)
                status = {'BLOCKED':'Failed', 'REVISE':'Needs revision'}.get(kit_report['status'], 'For review')
                stage = ('QC needs attention: '+kit_report.get('error','Confirmed defect')
                         if status != 'For review' else 'Technical checks passed · editorial review needed')
                j['latest'] = eid
                j['planner_receipt']=notes['planner']
                if status == 'For review' and notes['planner'].get('fallback'):
                    stage = 'Planner fallback: '+notes['planner']['fallback']+' · editorial review needed'
                self.save()
                export = self.data['exports'][-1]
            if j.get('auto_run'):
                import headless
                headless.publish_passage(self, j, export)
                with self.lock:
                    self.save()
            import project_storage
            try:
                project_storage.cleanup_render_intermediates(self.root, export)
            except (OSError, ValueError):
                import logging
                logging.getLogger(__name__).warning('Render scratch cleanup was incomplete for %s', eid, exc_info=True)
            return dict(status=status, stage=stage, export_id=eid, revision=revision)
        except Exception as e:
            if temp.exists():
                failed_root=self.root/'failed';failed_root.mkdir(exist_ok=True);failed=failed_root/temp.name
                temp.resolve().relative_to((self.root/'work').resolve());failed.resolve().relative_to(failed_root.resolve())
                temp.rename(failed)
            return dict(status='Failed', stage=str(e)[-1200:] or type(e).__name__, revision=revision)
        finally:
            if temp.exists():
                shutil.rmtree(temp, ignore_errors=True)

    def first_cut(self,ids,niche=None,story_format=None,request_id=None,expected_revisions=None,*,profiles=None):
        if request_id is not None:
            import revisions
            if not isinstance(request_id,str) or not 8<=len(request_id)<=128:raise ValueError('Use a stable request ID of 8–128 characters.')
            intent = dict(ids=ids,niche=niche,story_format=story_format,revisions=expected_revisions)
            if profiles is not None:
                intent['profiles'] = media.output_profiles(profiles)
            payload = revisions.digest(intent)
            with self.lock:
                previous_request=self.data.get('first_cut_requests',{}).get(request_id)
                if previous_request:
                    if previous_request['payload']!=payload:raise revisions.Conflict('This request ID belongs to a different first-cut command.')
                    return {**copy.deepcopy(previous_request['result']),'replayed':True}
                if not isinstance(ids,list) or not ids or any(not isinstance(k,str) for k in ids):raise ValueError('Select recording IDs.')
                if not isinstance(expected_revisions,dict) or set(expected_revisions)!=set(ids) or any(type(v) is not int for v in expected_revisions.values()):raise ValueError('Supply the revision of every selected recording.')
                if any(self.data['jobs'][k]['revision']!=expected_revisions[k] for k in ids):raise revisions.Conflict('A selected recording changed. Reopen it before creating a new cut.')
                if getattr(self,'_save_deferred',False):raise RuntimeError('Nested first-cut transaction')
                before=copy.deepcopy(self.data);self._save_deferred=True
                try:
                    result=self._prepare_first_cut(ids,niche,story_format,profiles=profiles,start=False)
                    result['replayed']=False
                    self.data.setdefault('first_cut_requests',{})[request_id]=dict(payload=payload,result=copy.deepcopy(result))
                    pending=[k for k in dict.fromkeys(ids) if before['jobs'][k]['status'] not in ACTIVE and self.data['jobs'][k]['status']=='Queued']
                    self._save_deferred=False;self.save()
                except BaseException:
                    self.data=before;self._save_deferred=False;raise
                for key in pending:self.pool.submit(self.run,key)
                return result
        return self._prepare_first_cut(ids,niche,story_format,profiles=profiles)

    def _prepare_first_cut(self,ids,niche=None,story_format=None,*,profiles=None,start=True):
        if profiles is not None:
            profiles = media.output_profiles(profiles)
        with self.lock:
            jobs=[self.data['jobs'][key] for key in dict.fromkeys(ids)]
            if not jobs:raise ValueError('Add and select a recording first')
            missing=[];ready=[];prepared=[]
            for j in jobs:
                if j['status'] in ACTIVE or j.get('archived'):continue
                updated=copy.deepcopy(j['settings'])
                if niche is not None:updated['niche']=niche
                if story_format is not None:updated['story_format']=story_format
                self.valid(j,updated)
                prepared.append((j,updated))
            for j,updated in prepared:
                if self.speech_setup.snapshot()['status']!='READY' and not updated['script'].strip():
                    j.update(status='Needs input',stage='Set up local captions or attach this recording’s TXT/SRT');missing.append(j['id']);continue
                if updated!=j['settings']:j.update(settings=updated,revision=j['revision']+1,status='Draft')
                if not j.get('creator'):
                    j['creator_requested']=True
                    j['creator_preserve_script']=any(e['job']==j['id'] for e in self.data['exports']) or any(r['job']==j['id'] and (r.get('inserted') or r.get('locked')) for r in self.data.get('artifacts',{}).values())
                ready.append(j['id'])
            self.save()
        queue_options = {'profiles':profiles} if profiles is not None else {}
        if not start:
            queue_options['start'] = False
        result = self.queue(ready, **queue_options) if ready else dict(queued=0,skipped=[])
        if missing:result.update(setup_required=True,speech_setup=self.speech_setup.snapshot(),needs_script_or_setup=missing)
        return result

    def match(self, ids):
        count = 0
        for key in dict.fromkeys(ids):
            with self.lock:
                j = self.data["jobs"][key]
                if (
                    j["status"] in ACTIVE
                    or j["settings"]["inserts"]
                    or not j["settings"]["script"].strip()
                ):
                    continue
                settings = copy.deepcopy(j["settings"])
                revision = j["revision"]
                assets = copy.deepcopy(self.data["assets"])
            matches = planner.match_references(assets[key], settings, assets)
            if matches:
                with self.lock:
                    if j["revision"] != revision or j["status"] in ACTIVE:
                        continue
                    self.update([key], {"inserts": matches})
                    count += len(matches)
        return count

    def review(self, body):
        with self.lock:
            entry = next(x for x in self.data["exports"] if x["id"] == body["id"])
            folder = Path(entry["folder"])
            report = json.loads((folder / "edit-review.json").read_text(encoding="utf8"))
            digest = report["verified"]["sha256"]
            if body.get("sha256") != digest or media.sha(folder / "edit.mp4") != digest:
                raise ValueError("This master has changed. Reopen the correct export.")
            verdict = body.get("verdict")
            note = str(body.get("note", "")).strip()[:2000]
            if verdict not in ("READY", "REVISE"):
                raise ValueError("Choose a review result.")
            checks = body.get("checks", {})
            required = ("watched", "content", "captions", "audio")
            if verdict == "READY" and not all(checks.get(k) is True for k in required):
                raise ValueError("Complete all four viewing and listening checks before approving.")
            if verdict=='READY':
                import series_studio
                series_studio.validate_release(self,entry['job'])
                if entry.get('verdict')=='REVISE' or any(r.get('verdict')=='REVISE' for r in report.get('reviews',[])):
                    raise ValueError('A confirmed defect remains on this master; render and review a new version')
                current=self.data['jobs'][entry['job']]
                if current['revision']!=entry['revision']:raise ValueError('The project changed after this export. Render the current revision before release; the prior cut is preserved.')
                if current.get('finance_contract'):
                    import finance_contract
                    finance_contract.before_approval(current['finance_contract'],folder,entry,body)
                if body.get('validate_only') is True:
                    import review_attestation
                    review_attestation.validate(folder,body,run_id=entry['id'],allow_test=True)
                    import qc_bridge
                    qc_bridge.frozen_review_profile(folder)
                    qc_bridge.verify_dependencies(folder)
                    return dict(validated=True,approval_recorded=False,release=entry['verdict'],scope='Validation only; no human sign-off or release receipt')
                import qc_bridge
                result=qc_bridge.approve(folder,body)
                report['kit_qc']={k:result.get(k) for k in ('status','gates','issues','pending','measurements')}
            if verdict == "REVISE" and not note:
                raise ValueError("Describe the defect with a timecode.")
            if verdict=='REVISE' and not __import__('re').search(r'\b\d{1,2}:[0-5]\d\b',note):raise ValueError('Include a timecode such as00:12 and a concrete correction.')
            record = {
                "verdict": verdict,
                "sha256": digest,
                "time": clock(),
                "reviewer": body.get('reviewer','Local operator'),
                "checks": {k: checks.get(k) is True for k in required},
                "note": note,
                "attestation": copy.deepcopy(body.get('attestation')),
            }
            report.setdefault("reviews", []).append(record)
            report["verdict"] = verdict
            atomic(folder / "edit-review.json", report)
            entry.update(verdict=verdict, sha256=digest)
            j = self.data["jobs"][entry["job"]]
            if (
                j["revision"] == entry["revision"]
                and j["status"] not in ACTIVE
            ):
                profiles = media.output_profiles(j.get('output_profiles'))
                latest = {e.get('output_profile','9:16'):e for e in self.data['exports']
                          if e['job']==j['id'] and e['revision']==j['revision']}
                if latest.get(entry.get('output_profile','9:16')) is entry:
                    decisions = {p:latest.get(p, {}).get('verdict') for p in profiles}
                    if all(value=='READY' for value in decisions.values()):
                        j.update(status='Approved', stage=note or 'All requested masters reviewed')
                    elif 'REVISE' in decisions.values():
                        j.update(status='Needs revision', stage=note or 'A requested master needs revision')
                    elif 'BLOCKED' in decisions.values():
                        j.update(status='Failed', stage='A requested master is blocked by QC')
                    else:
                        pending = ', '.join(p for p, value in decisions.items() if value!='READY')
                        j.update(status='For review', stage=f'Awaiting review or render: {pending}')
            self.save()

    def queued_cancel(self, ids):
        with self.lock:
            for key in ids:
                j = self.data["jobs"][key]
                if j["status"] == "Queued":
                    j.update(status="Draft", stage="Removed from queue")
            self.save()

    def export(self, eid):
        with self.lock:
            return copy.deepcopy(next(e for e in self.data["exports"] if e["id"] == eid))

    def install(self):
        if os.name != "nt":
            raise ValueError("Install FFmpeg and FFprobe with the package manager for this system.")
        with self.lock:
            if self.installing:
                return
            self.installing = True
            self.setup = "Downloading pinned FFmpeg8.1.2 (~104MB) into this workspace…"

        def action():
            try:
                import encoder_setup
                encoder_setup.install(self.root,lambda message:setattr(self,'setup',message))
                self.tools = configure_tools(self.root)
                self.setup = (
                    "FFmpeg is ready."
                    if self.tools
                    else "Installation did not finish. See START_HERE.md for manual local setup."
                )
            except Exception as exc:
                self.setup = str(exc)
            finally:
                self.installing = False

        threading.Thread(target=action, daemon=True).start()
