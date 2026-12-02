"""The compact Library surface uses the same workspace records as the terminal."""
import copy,re,time
from revisions import digest
import headless,series_library as lib

PACK_NAMES = ("Finance Style 1", "Finance Style 2", "Finance Style 3 · Người Cầm Tiền")


def preview_file(ws, filename):
    if not re.fullmatch(r"[0-9a-f]{64}\.(?:mp4|jpg)", filename):
        raise ValueError("Invalid style preview")
    root = ws.root.resolve()
    directory = root / "style-previews"
    file = directory / filename
    if directory.resolve() != directory or file.resolve() != file or not file.is_file():
        raise FileNotFoundError(filename)
    return file


def style_packs(ws, presets):
    packs = []
    for name in PACK_NAMES:
        matches = [row for row in presets.values() if row["name"] == name
                   and row["series"] == "QuanTechCap Finance" and row["creator"] == "quantechcap"]
        if len(matches) != 1:
            continue
        saved = matches[0]
        version = max(saved["versions"], key=lambda item: item["version"], default=None)
        if not version or (name == "Finance Style 2" and version["version"] < 2):
            continue
        signature = version["sha256"]
        preview = None
        try:
            preview_file(ws, signature + ".jpg")
            preview_file(ws, signature + ".mp4")
        except (FileNotFoundError, ValueError):
            pass
        else:
            preview = "/style-preview/" + signature
        workflow = version.get("workflow")
        packs.append(dict(name=name, style=saved["id"], version=version["version"], preview=preview,
                          workflow=workflow, runtime_ready=lib.preset_runtime_issue(workflow) is None))
    return packs


def snapshot(ws):
    from navy_plan import style
    try:
        from navy_components import VERSIONS
        contract=style()
        navy={"id":contract["id"],"canvas":contract["canvas"],"fps":contract["fps"],"stage":"development"}
        navy["versions"] = [contract["id"], *(style(signature)["id"] for signature in VERSIONS.values())]
        from finance_v6 import ID
        navy["templates"] = [ID]
        navy["candidate"] = navy["versions"][-1]
        import sqlite3
        from contextlib import closing
        from delivery_registry import _has_table
        dbfile = ws.root/"delivered-outputs.sqlite"
        if dbfile.is_file():
            with closing(sqlite3.connect(dbfile.resolve().as_uri()+"?mode=ro", uri=True)) as db:
                if _has_table(db,"navy_style_choice"):
                    choice = db.execute("SELECT version FROM navy_style_choice WHERE pack=?",("qtc-navy-editorial",)).fetchone()
                    if choice and choice[0] in navy["versions"]:
                        navy["chosen"] = choice[0]
    except (OSError,ValueError):
        navy=None
    data=headless.library(ws)
    ready = {version.get('workflow') for style in data['presets'].values() for version in style['versions']}
    readiness = {workflow: lib.preset_runtime_issue(workflow) is None for workflow in ready}
    for style in data['presets'].values():
        for version in style['versions']:
            version['runtime_ready'] = readiness[version.get('workflow')]
    return {**data,'development_style':navy,'style_packs':style_packs(ws, data['presets']),'templates':copy.deepcopy(ws.data.get('personal_templates',{})),'selected_preset':ws.data.get('selected_preset'),
            'personal_components':copy.deepcopy(ws.data.get('personal_components',{})),'selected_components':ws.data.get('selected_components',[])}

def save(ws,b):
    doc=b['document'];kind=b.get('kind','preset')
    if isinstance(doc,dict) and doc.get('format') in ('thc-reverse-style-candidate/1','thc-quality-contract/1'):
        raise ValueError('This document describes a style candidate. Import its explicit preset settings for local previews.')
    if kind=='component':return component(ws,doc)
    if not isinstance(doc,dict) or kind not in ('preset','template'):raise ValueError('Import a preset or template JSON document')
    import finance_style2
    import json
    bundled = json.loads((finance_style2.ASSETS / 'finance-style-2.json').read_text(encoding='utf-8')) if kind == 'preset' else None
    if kind == 'preset' and (doc == bundled or doc.get('format') == 'thc-finance-demo-safe/2'):
        return finance_style2.install(ws)
    workflow = doc.get('workflow')
    lib.require_preset_runtime(workflow)
    p=lib.params(doc.get('params',doc.get('defaults',{})));name=lib.text(doc.get('name','Imported style'));version=doc.get('version',1)
    if type(version) is not int or version<1:raise ValueError('Version must be a positive integer')
    if not isinstance(doc.get('locked_fields',list(p)),list) or any(k not in lib.DEFAULT for k in doc.get('locked_fields',list(p))):raise ValueError('locked_fields must name supported preset properties')
    if kind=='template':
        key=digest(doc);ws.data.setdefault('personal_templates',{})[key]=dict(id=key,name=name,version=version,defaults=p,slots=copy.deepcopy(doc.get('slots',[])),
                       runtime='native schema',source='Creator-imported data; no generated code execution',created=time.time());ws.save()
    config=dict(name=name,version=version,params=p,sha256=digest(doc),file=None,kind=kind,workflow=workflow,creator=doc.get('creator','local-creator'),series=doc.get('series','personal'),locked_fields=doc.get('locked_fields',list(p)))
    style,ver=headless.import_style(ws,config);return dict(style=style,version=ver,name=name,kind=kind,training_started=False)

def choose(ws,b):
    if b.get('component'):
        key=b['component'];c=ws.data.get('personal_components',{})[key];asset=ws.data['assets'][c['asset']];lib.permission(ws,asset,'output')
        selected=ws.data.setdefault('selected_components',[])
        if key not in selected:selected.append(key)
        ws.save();return dict(id=key,name=c['name'],version=1)
    s,p=lib.preset(ws,b['style'],b['version']);ws.data['selected_preset']=dict(style=s['id'],name=s['name'],version=b['version']);ws.save();return ws.data['selected_preset']

def component(ws,doc):
    """Save a declarative recipe for an existing Files asset, never executable code."""
    from engine import media
    asset=ws.data['assets'][doc['asset']];role=doc['role'];expected={'broll':'reference','screen_recording':'reference','image':'graphic','logo':'graphic','music':'music'}
    if role not in expected or asset['kind']!=expected[role]:raise ValueError('Choose an existing Files source matching the component role')
    if doc.get('output_permission') is not True:raise ValueError('Confirm permission to include this source in your output')
    evidence=lib.text(doc.get('permission_evidence',''),1000);sha=media.sha(asset['path']);asset.setdefault('source_sha256',sha)
    fields={'demonstrates','anchors','framing','context_crop','baked_camera','baked_sfx','result_hold_seconds','creator','episodes','tags','description'}
    c={k:copy.deepcopy(v) for k,v in doc.items() if k in fields};key=digest([asset['id'],role,c]);name=lib.text(doc.get('name',asset['name']))
    if not isinstance(c.get('tags',[]),list) or any(not isinstance(v,str) for v in c.get('tags',[])):raise ValueError('Use a list of descriptive tags')
    if role=='screen_recording' and (c.get('demonstrates') not in headless.ACTIONS or not c.get('anchors')):raise ValueError('Screen demos need a declared action and observed control/contact/result anchors; use the advanced proof picker')
    lib.set_rights(ws,dict(asset=asset['id'],source_sha256=sha,revision=asset.get('series_rights',{}).get('revision',0),rights={'output':True},evidence=evidence,reviewer='Creator Library declaration'))
    c.update(id=key,name=name,asset=asset['id'],role=role,source_sha256=sha,runtime='native',created=time.time())
    ws.data.setdefault('personal_components',{})[key]=c;ws.save();return dict(id=key,name=name,kind='component',version=1,training_started=False)
