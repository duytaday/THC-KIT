"""Allowlisted, deterministic Windows x64 internal candidate. No customer media."""
import argparse,ast,hashlib,io,json,shutil,subprocess,zipfile
from pathlib import Path, PurePosixPath
from engine import media
from version import VERSION

MODULES='asset_cli asset_embed_worker asset_embeddings asset_evals asset_features asset_http asset_ingest asset_learning asset_library asset_models asset_planner asset_quality asset_retrieval asset_sources asset_store asset_train_worker cli library_service headless headless_cli workspace_session demo_framing series_library reference_moments series_studio animation_library app artifact_store artifacts asr_setup assignments audition author_audio benchmark_ui cache_probe components creator creator_editor editing_conversations editing_evals editing_styles encoder_setup evaluation_access generative generative_data generative_infer generative_package generative_train hook_review hyperframes_bridge motion_bridge motion_catalog openshot_bridge openshot_worker learning learning_inventory motion_decisions motion_decode motion_hooks motion_learning motion_policy motion_render motion_specs motion_storyboard motion_worker openings planner_policy planner_worker publish proof_assignments qc_bridge reference_motion request_observability review_attestation retakes revision_cache revisions scene_plan source_context speech speech_worker storyboard train_motion train_planner version video_benchmark viewer_quiz workspace asset_decisions asset_audit'.split()
ENGINE='__init__ cues edit enhance layouts media planner references'.split()
MODULES += ['workspace_binding','delivery_registry','product_benchmark','product_benchmark_jobs']
MODULES += ['style_quality','style_quality_harness','style_quality_trajectory','style_promotion']
MODULES += ['storage','storage_files']
MODULES += ['finance_v6','finance_v6_planner','finance_v6_render','navy_plan','navy_render','navy_reference','navy_cli','navy_planner','navy_review','navy_workspace','navy_components','navy_iteration','navy_stage','navy_motion']
STYLE_MODULES = ('nct_scene', 'reverse_edit', 'reverse_extract', 'finance_style2', 'opening_motion_component')
MODULES.extend(STYLE_MODULES)
MARKETING = '__init__ cli store intake editorial native planning production companions distribution measurement experiments dashboard workflow autocheck autocheck_rules autocheck_eval publications team_eval calendar_binding repair remediation install_companion acceptance reconciliation facebook_receipt news_audit'.split()
UI='retakes-ui.js posting-ui.js stock-library.js library.html library.js outputs-batch.js series.html series.js series.css series-proof.js Be-Vietnam-Pro-OFL.txt app.js benchmark-review.html benchmark-review.js DM-Sans-LICENSE.txt dm-sans.woff2 icon.svg index.html style.css'.split()
STAMP=(2026,11,12,0,0,0)
UI += ['feature-help.js','progress.html','progress.js','progress.css']
UI += ['progress-storage.js']
MARKETING.extend(['diagnostics','companion_rollout','render_jobs','render_job_acceptance','presenters','moneyprinter',
                  'autotest','dispatch_trace','publication_audit','presenter_edit','presenter_demo','presenter_listen',
                  'presenter_transcript','week_jobs','cta_render','cta_playback','tiktok_receipt'])


MARKETING += ['cta_component', 'editing_quality', 'episode_motion_review', 'finance_motion', 'forex_handoff', 'identity_intro', 'opening_voice', 'presenter_check', 'presenter_margin_check', 'presenter_revision', 'reference_admission', 'reference_cli', 'reference_compare', 'reference_review', 'reference_workflow', 'trading_cutaway_review', 'trading_journal', 'v11_flow', 'v11_render', 'v11_review', 'v11_series_body', 'vid11_claim_revision', 'vid11_insurance_motion', 'vid11_pacing']
MODULES += [name for name in ('portrait_delivery','portrait_tracks') if Path(__file__).with_name(name+'.py').is_file() and name not in MODULES]

def validate_modules(repo):
    """Catch missing app-owned imports, including imports deferred inside a render."""
    app=Path(repo)/'app'
    missing={name for name in STYLE_MODULES if name not in MODULES or not (app/(name+'.py')).is_file()}
    if missing:
        raise ValueError('Release is missing required style modules: '+', '.join(sorted(missing)))
    packages = {'engine': set(ENGINE), 'automarketing': set(MARKETING)}
    for file in [app/(n+'.py') for n in MODULES]+[app/'engine'/(n+'.py') for n in ENGINE]+[app/'automarketing'/(n+'.py') for n in MARKETING]:
        for node in ast.walk(ast.parse(file.read_text(encoding='utf-8'))):
            names=[a.name.split('.')[0] for a in node.names] if isinstance(node,ast.Import) else [node.module.split('.')[0]] if isinstance(node,ast.ImportFrom) and not node.level and node.module else []
            missing.update(n for n in names if n not in MODULES and (n in STYLE_MODULES or (app/(n+'.py')).is_file()))
            references = []
            if isinstance(node, ast.Import):
                references = [alias.name.split('.')[:2] for alias in node.names if '.' in alias.name]
            elif isinstance(node, ast.ImportFrom) and node.level <= 1:
                parts = node.module.split('.') if node.module else []
                package = file.parent.name if node.level else parts.pop(0)
                references = [(package, name) for name in (parts[:1] or [alias.name for alias in node.names])]
            for package, name in references:
                if package in packages and name not in packages[package] and (app/package/(name+'.py')).is_file():
                    missing.add(f'{package}.{name}')
    if missing:raise ValueError('Release allowlist misses app-owned imports: '+', '.join(sorted(missing)))


def pillow_payload(path, expected_sha):
    """Select runtime code and notices from a pinned Windows wheel before packaging."""
    wheel_bytes = path.read_bytes()
    if hashlib.sha256(wheel_bytes).hexdigest() != expected_sha:
        raise ValueError('Pillow wheel SHA-256 does not match the declared value.')
    name = path.name
    tag = '-cp312-cp312-win_amd64.whl'
    if not name.startswith('pillow-') or not name.endswith(tag):
        raise ValueError('Pillow must match the bundled Windows x64 CPython 3.12 runtime.')
    version = name.removeprefix('pillow-').removesuffix(tag)
    dist = f'pillow-{version}.dist-info'
    payload = {}
    with zipfile.ZipFile(io.BytesIO(wheel_bytes)) as wheel:
        if 'Tag: cp312-cp312-win_amd64' not in wheel.read(f'{dist}/WHEEL').decode('utf-8').splitlines():
            raise ValueError('Pillow wheel metadata does not match Windows x64 CPython 3.12.')
        for item_name in wheel.namelist():
            item = PurePosixPath(item_name)
            files = item.parts
            if item.is_absolute() or '..' in files or '\\' in item_name or ':' in item_name:
                raise ValueError('Unsafe member in Pillow wheel.')
            allowed = len(files) == 2 and files[0] == 'PIL' and (
                item.suffix in {'.py', '.pyi', '.pyd'} or item.name == 'py.typed'
            )
            allowed = allowed or (len(files) == 2 and files[0] == 'pillow.libs' and item.suffix == '.dll')
            allowed = allowed or files in {
                (dist, 'licenses', 'LICENSE'), (dist, 'METADATA'), (dist, 'WHEEL')
            }
            if allowed:
                payload[item.as_posix()] = wheel.read(item_name)
    required = {'PIL/__init__.py', 'PIL/_imaging.cp312-win_amd64.pyd', f'{dist}/licenses/LICENSE'}
    if not required.issubset(payload):
        raise ValueError('Pillow wheel is missing required runtime or license files.')
    return version, payload

BOOTSTRAP='''import os,sys
from pathlib import Path
root=Path(sys.argv[0]).resolve().parent
cache=root/'.cache';cache.mkdir(parents=True,exist_ok=True)
os.environ['TEMP']=str(cache);os.environ['TMP']=str(cache);sys.pycache_prefix=str(cache/'python')
os.environ['PYTHONUTF8']='1';os.environ['PYTHONIOENCODING']='utf-8'
for name,sub in [('HF_HOME','huggingface'),('HF_HUB_CACHE','huggingface/hub'),('TORCH_HOME','torch'),('CUDA_CACHE_PATH','cuda'),('XDG_CACHE_HOME','')]:os.environ[name]=str(cache/sub)
os.environ.setdefault('CUTROOM_DATA',str(root/'workspace'))
os.environ.setdefault('CUTROOM_QC_SKILL',str(root/'third_party/ffmpeg-skill'))
try:
    sys.path.insert(0,str(root/'app'))
    from app import run
    run()
except Exception:
    import traceback,ctypes
    log=cache/'launch-error.txt';log.write_text(traceback.format_exc(),encoding='utf-8')
    ctypes.windll.user32.MessageBoxW(0,'See '+str(log),'Talking Head Cutroom',16)
'''


def archive_files(destination,files):
    with zipfile.ZipFile(destination,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for name,data in sorted(files.items()):
            info=zipfile.ZipInfo(name,STAMP);info.compress_type=zipfile.ZIP_DEFLATED;info.external_attr=0o100644<<16;z.writestr(info,data)


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--starter',type=Path,required=True);p.add_argument('--qc-skill',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    p.add_argument('--pillow-wheel', type=Path, help='Bundle a CPython 3.12 Windows x64 Pillow wheel.')
    p.add_argument('--pillow-sha256', help='Expected SHA-256 of the selected wheel.')
    a=p.parse_args()
    if bool(a.pillow_wheel) != bool(a.pillow_sha256):
        p.error('--pillow-wheel and --pillow-sha256 must be supplied together')
    repo=Path(__file__).resolve().parents[1];out=a.out.resolve()
    validate_modules(repo)
    if out.drive.upper()!='D:':raise ValueError('This session stores builds on D:')
    pillow_version, pillow_files = pillow_payload(a.pillow_wheel, a.pillow_sha256.lower()) if a.pillow_wheel else (None, {})
    out.mkdir(parents=True,exist_ok=False)
    def copy(source,name):
        dest=out/name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(source,dest)
    for name in MODULES:copy(repo/'app'/(name+'.py'),'app/'+name+'.py')
    for name in ('style.json','editplan.schema.json','Inter-Medium.ttf','Inter-ExtraBold.ttf',
                 'PlayfairDisplay-SemiboldItalic.ttf','Inter-OFL.txt','playfairdisplay-OFL.txt'):
        copy(repo/'app/navy_assets'/name,'app/navy_assets/'+name)
    from navy_components import VERSIONS, pack_directory
    from navy_plan import style
    for version, signature in VERSIONS.items():
        style(signature)
        directory = pack_directory(version)
        manifest = json.loads((directory/"manifest.json").read_text(encoding="utf8"))
        for name in ("manifest.json", *manifest["files"]):
            copy(directory/name,str(Path("app")/(directory/name).relative_to(repo/"app")))
    package = repo/'app/navy_assets/finance-v6-0.2.0'
    for filename in [*json.loads((package/'CHECKSUMS.json').read_text()),'CHECKSUMS.json','package-lock.json']:
        file=package/filename
        copy(file,str(file.relative_to(repo)))
    for filename in ('app/navy_assets/finance-v6-brief.schema.json','app/navy_assets/qtc-navy-speech-cuts-1.0.0.json','app/finance_v6_bridge.cjs','app/finance_basket_demo.cjs','app/finance_allocation_motion.cjs','app/finance_editorial_demo.cjs','app/finance_demo_cutaway.cjs','app/finance_episode_framing.cjs','app/finance_keyword_demo.cjs'):
        copy(repo/filename,filename)
    for name in ENGINE:copy(repo/'app/engine'/(name+'.py'),'app/engine/'+name+'.py')
    for name in ('LICENSE','yunet.onnx'):
        copy(repo/'app/navy_assets/face-qc'/name,'app/navy_assets/face-qc/'+name)
    for name in MARKETING:copy(repo/'app/automarketing'/(name+'.py'),'app/automarketing/'+name+'.py')
    for name in ('app/automarketing/bridge.mjs','app/automarketing/companion_gate.mjs','AutoMarketing.cmd','examples/automarketing/qtc-brief.json',
                 'examples/automarketing/qtc-preprocessing.json','examples/automarketing/qtc-rare-signal.json',
                 'docs/operations/DEPLOYMENT_GUIDE.md',
                 'docs/operations/AUTOCHECK.md','.agents/skills/automarketing-hill-climb/SKILL.md','THC.cmd'):
        copy(repo/name,name)
    for name in UI:copy(repo/'app/ui'/name,'app/ui/'+name)
    for name in ('comparison.tsx', 'render.mjs'):
        relative = 'app/reverse_edit_assets/' + name
        copy(repo/relative, relative)
    import finance_style2
    for name in finance_style2.PACK_SHA256:
        relative = 'app/finance_style2_assets/' + name
        copy(repo/relative, relative)
    finance_style2.opening_preset()
    for name in ('development.json', 'contract.json', 'model-grader.md'):
        copy(repo/'examples/style-quality'/name,'examples/style-quality/'+name)
    for name in ('quality-contract.schema.json', 'check-result.schema.json', 'development-case.schema.json'):
        copy(repo/'specs/style-quality'/name,'specs/style-quality/'+name)
    for name in ('docs/THC-STYLE-QUALITY.vi.md','docs/THC-STYLE-QUALITY-RUBRIC.vi.md'):
        copy(repo/name,name)
    for directory,names in [('fonts',['DejaVuSans-Bold.ttf','LICENSE.txt']),('sounds',['catalog.json','peaks.json','chapter.wav','chime.wav','chime_fast.wav','click.wav','slide.wav','tap.wav']),('music',['catalog.json','calm.wav','tutorial.wav']),('benchmarks',['full-video-v1.json','product-v1.json','product-v2.json'])]:
        for name in names:copy(repo/'app'/directory/name,'app/'+directory+'/'+name)
    for name in ('sample-motion.cjs','sources.json','source-index.json','package.json','package-lock.json','vendor/motion.cjs','vendor/MOTION-LICENSE.txt','vendor/provenance.json'):
        copy(repo/'app/animation_runtime'/name,'app/animation_runtime/'+name)
    copy(repo/'app/THIRD_PARTY.txt','THIRD_PARTY.txt')
    runtime=a.starter/'runtime'
    allowed={'.pyd','.dll','.exe','.zip','._pth','.cat'}
    for file in sorted(runtime.iterdir()):
        if file.is_file() and (file.suffix in allowed or file.name=='LICENSE.txt'):copy(file,'runtime/'+file.name)
    for name, data in pillow_files.items():
        resource = out/'runtime/style-dependencies'/name
        resource.parent.mkdir(parents=True, exist_ok=True)
        resource.write_bytes(data)
    if pillow_files:
        path_config = out/'runtime/python312._pth'
        path_config.write_text(path_config.read_text(encoding='utf-8').rstrip()+'\nstyle-dependencies\n', encoding='utf-8')
    copy(a.starter/'notices/distlib-launcher.txt','notices/distlib-launcher.txt')
    for name in ('verify_edit.py','qc_profile.py','qc_hook.py','qc_gates.py','moneyprinter.py'):copy(repo/'talking-head-qc/tools'/name,'talking-head-qc/tools/'+name)
    copy(repo/'talking-head-qc/integrations/moneyprinterturbo.md','docs/MoneyPrinterTurbo.md')
    # Only the upstream delivery checker and its shared library, never its models,
    # media, installer, user configuration or unrelated editing commands.
    for name in ('check.py','_platforms.py','_contract.py'):copy(a.qc_skill/'scripts'/name,'third_party/ffmpeg-skill/scripts/'+name)
    for file in sorted((a.qc_skill/'scripts/_common').glob('*.py')):copy(file,'third_party/ffmpeg-skill/scripts/_common/'+file.name)
    copy(repo/'app/licenses/ffmpeg-skill-MIT.txt','third_party/ffmpeg-skill/LICENSE')
    copy(a.qc_skill/'package.json','third_party/ffmpeg-skill/package.json')
    copy(repo/'docs/CREATOR-QUICKSTART.vi.md','START_HERE.md')
    copy(repo/'docs/V6_BASELINE_AUDIT.md','docs/V6_BASELINE_AUDIT.md')
    copy(repo/'docs/THC-PRODUCT-BENCHMARK.vi.md','docs/THC-PRODUCT-BENCHMARK.vi.md')
    copy(repo/'docs/TALKING-HEAD-PRODUCTION-CONTRACT.vi.md','docs/PRODUCTION-CONTRACT.vi.md')
    copy(repo/'docs/FULL-VIDEO-BENCHMARK.vi.md','docs/BENCHMARK.vi.md')
    copy(repo/'docs/EDITING-EVALS.vi.md','docs/EDITING-EVALS.vi.md')
    copy(repo/'docs/MOTION-PLANNER-V005.vi.md','docs/MOTION-PLANNER-V005.vi.md')
    executable=a.starter/'Cutroom.exe';binary=executable.read_bytes()
    with zipfile.ZipFile(executable) as z:offset=z.getinfo('__main__.py').header_offset
    prefix=binary[:offset]
    if not prefix.endswith(b'#!<launcher_dir>\\runtime\\pythonw.exe\n'):raise ValueError('Unexpected launcher format')
    payload=io.BytesIO();archive_files(payload,{'__main__.py':BOOTSTRAP.encode()})
    (out/'Talking Head Cutroom.exe').write_bytes(prefix+payload.getvalue())
    # Original generated technical fixture, not a real presenter or product proof.
    example=out/'Example';example.mkdir()
    media.ff('-f','lavfi','-i','testsrc2=size=720x1280:rate=30:duration=8','-f','lavfi','-i','sine=frequency=330:sample_rate=48000:duration=8',
             '-vf',"drawbox=x=30:y=30:w=660:h=160:color=black@0.8:t=fill",'-af','volume=0.25','-c:v','libx264','-preset','veryfast','-crf','23','-threads','2','-c:a','aac','-b:a','128k','-pix_fmt','yuv420p','-movflags','+faststart',example/'Technical example.mp4')
    (example/'ffmpeg-encode.jsonl').unlink()
    (example/'Technical example.srt').write_text('1\n00:00:00,300 --> 00:00:04,000\nVí dụ kỹ thuật — không có lời nói.\n\n2\n00:00:04,000 --> 00:00:07,800\nThêm bản quay và phụ đề của bạn.\n',encoding='utf-8')
    (example/'README.txt').write_text('Original Cutroom-generated color/test-signal fixture. No speech, customer footage, reference pixels, third-party music or product result. You may redistribute this example with Cutroom. Import MP4 + matching SRT to verify the local encoder; it does not validate transcription or editorial quality.\n',encoding='utf-8')
    commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=repo,text=True).strip();dirty=bool(subprocess.check_output(['git','status','--porcelain'],cwd=repo,text=True).strip())
    (out/'component-status.json').write_text(json.dumps(dict(core='Local stdlib editor + CPython3.12.10 x64',encoder='FFmpeg6.1+ / FFprobe installed separately; GUI setup or place binaries in bin/',asr='Optional faster-whisper1.2.1 + small multilingual model; downloaded explicitly on first use, not included',style_development=dict(pillow=pillow_version, wheel_sha256=a.pillow_sha256, bundled=pillow_version is not None, remotion='separate runtime'),experimental='Optional model/style adapters require separate runtimes and remain unapproved',starter_distribution_grant='UNRESOLVED: internal candidate only; owner must confirm before publishing',customer_media=False,downloaded_references=False,model_weights=False,clean_windows_tested=False),indent=2),encoding='utf-8')
    files={p.relative_to(out).as_posix():media.sha(p) for p in sorted(out.rglob('*')) if p.is_file()}
    source_files={n:h for n,h in files.items() if n.startswith(('app/','talking-head-qc/'))}
    source_hash=hashlib.sha256(json.dumps(source_files,sort_keys=True).encode()).hexdigest()
    manifest=dict(product='Talking Head Cutroom',version=VERSION,channel='internal release candidate',source_commit=commit,source_dirty=dirty,source_tree_sha256=source_hash,platform='Windows x64',files=files,
                  license_status='Starter distribution grant unresolved; do not publicly publish',clean_windows_tested=False,archive_policy='Sorted allowlist, fixed ZIP timestamps, no machine configuration or customer media')
    (out/'version-manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    archive=Path(str(out)+'.zip');archive_files(archive,{p.relative_to(out).as_posix():p.read_bytes() for p in out.rglob('*') if p.is_file()})
    media.write_json(Path(str(out)+'.receipt.json'),dict(version=VERSION,package=archive.name,sha256=media.sha(archive),bytes=archive.stat().st_size,source_commit=commit,source_dirty=dirty,source_tree_sha256=source_hash,files=len(files)+1))
    print(str(archive),flush=True)


if __name__=='__main__':main()
