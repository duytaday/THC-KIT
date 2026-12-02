"""The same local reference, renderer and QC commands used by Cutroom."""
import argparse,json,shutil,sys
from pathlib import Path
from engine import media,edit
from engine.references import analyze,inventory,inventory_delta
import qc_bridge

def main():
    if sys.argv[1:2] == ['editing-check']:
        from automarketing.editing_quality import run
        return run(sys.argv[2:])
    if len(sys.argv)>1 and sys.argv[1]=='style-quality':
        from style_quality_harness import main as quality_cli
        return quality_cli(sys.argv[2:])
    if len(sys.argv)>1 and sys.argv[1]=='workspace':
        from workspace_binding import run
        return run(sys.argv[2:])
    if len(sys.argv)>1 and sys.argv[1]=='sync-outputs':
        from delivery_registry import run
        return run(sys.argv[2:])
    if len(sys.argv)>1 and sys.argv[1] in ('automarketing','marketing'):
        from automarketing.cli import run
        return run(sys.argv[2:])
    # Preserve Vietnamese labels in terminal output and redirected JSON.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8')
    if len(sys.argv)>1 and sys.argv[1] in ('license','mcp','pilot'):
        modules={'license':'entitlements','mcp':'mvp_mcp','pilot':'mvp_cli'}
        return __import__(modules[sys.argv[1]]).run(sys.argv[2:])
    if sys.argv[1:2] == ['whisper']:
        import openai_speech
        return openai_speech.cli(sys.argv[2:])
    if sys.argv[1:2] == ['horizon']:
        from engine import horizon_bridge
        return horizon_bridge.run(sys.argv[2:])
    if sys.argv[1:2] == ['earshot']:
        from engine import earshot_bridge
        return earshot_bridge.run(sys.argv[2:])
    if len(sys.argv) > 1 and sys.argv[1] == 'opening-motion':
        from opening_motion import cli
        return cli(sys.argv[2:])
    if len(sys.argv) > 1 and sys.argv[1] == 'doctor':
        import doctor
        return doctor.run(sys.argv[2:])
    if len(sys.argv) > 1 and sys.argv[1] == 'storage':
        import project_storage
        return project_storage.run(sys.argv[2:])
    if len(sys.argv) > 1 and sys.argv[1] == 'compare':
        import output_comparisons
        return output_comparisons.run(sys.argv[2:])
    if len(sys.argv) > 1 and sys.argv[1] == 'harness':
        import feature_harness
        return feature_harness.run(sys.argv[2:])
    if len(sys.argv) > 1 and sys.argv[1] == 'style':
        import style_harness
        return style_harness.run(sys.argv[2:])
    if len(sys.argv) > 1 and sys.argv[1] == "edit-prompt":
        import codex_edit_cli
        return codex_edit_cli.run(sys.argv[2:])
    if len(sys.argv)>1 and sys.argv[1]=='assets':
        import asset_cli
        return asset_cli.run(sys.argv[2:])
    if len(sys.argv)>1 and sys.argv[1] in ('auto-edit','status','resume','revise','library','retakes'):
        import headless_cli
        return headless_cli.run(sys.argv[1:])
    p=argparse.ArgumentParser(description=__doc__, epilog="Use whisper --help for offline captions, horizon --help to prepare a research brief, earshot cue --help to generate a reusable sound, edit-prompt --help for revisions or opening-motion --help for three-second overlays.");sub=p.add_subparsers(dest='action',required=True)
    q=sub.add_parser('inventory');q.add_argument('directory',type=Path);q.add_argument('--out',type=Path,required=True);q.add_argument('--requested',type=int,default=50);q.add_argument('--previous',type=Path,help='Previous inventory JSON; compare hashes without training or changing presets')
    q=sub.add_parser('analyze');q.add_argument('video',type=Path);q.add_argument('--full',action='store_true');q.add_argument('--out',type=Path,required=True)
    q=sub.add_parser('render');q.add_argument('project',type=Path);q.add_argument('--out',type=Path,required=True)
    q=sub.add_parser('qc');q.add_argument('version',type=Path)
    a=p.parse_args()
    if a.action=='inventory':
        result=inventory(a.directory,a.requested)
        if a.previous:result['delta']=inventory_delta(json.loads(a.previous.read_text(encoding='utf-8')),result)
    elif a.action=='analyze':result=analyze(a.video,media.duration(media.stream(a.video,'video')),a.full)
    elif a.action=='render':
        from entitlements import PILOT, require
        for parent in a.project.resolve().parents:
            if (parent/PILOT).is_file():
                require(parent)
                break
        data=json.loads(a.project.read_text(encoding='utf-8'));source=Path(data['source'])
        if media.sha(source)!=data['source_sha256']:raise ValueError('Original media changed; create a new project revision.')
        if media.sha(Path(__file__).parent/'engine/edit.py')!=data['renderer_sha256']:raise ValueError('Renderer changed; regenerate this project with the current app before comparing outputs.')
        for item in data.get('dependencies',[]):
            if media.sha(item['path'])!=item['sha256']:raise ValueError('Project dependency changed: '+item['path'])
        a.out.mkdir(parents=True,exist_ok=False);shutil.copytree(Path(__file__).parent/'fonts',a.out/'fonts')
        for name in ('brief.md','timeline.json','delivery.json','acceptance-profile.json','render-project.json'):shutil.copy2(a.project.parent/name,a.out/name)
        edit.render(source,data['plan'],a.out)
        qc_bridge.verify_reproduction(a.out,{'path':str(source)},data['plan'],edit.render)
        result=qc_bridge.check(a.out)
    else:result=qc_bridge.check(a.version)
    if a.action in ('inventory','analyze'):
        a.out.parent.mkdir(parents=True,exist_ok=True)
        with a.out.open('x',encoding='utf-8') as f:json.dump(result,f,ensure_ascii=False,indent=2)
    print(json.dumps(result,ensure_ascii=False,indent=2))
    return {'READY':0,'REVISE':1,'NEEDS_REVIEW':2,'BLOCKED':3}.get(result.get('status'),0)
if __name__=='__main__':sys.exit(main())
