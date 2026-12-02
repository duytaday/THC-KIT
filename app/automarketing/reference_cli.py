"""CLI for THC reference-driven edits and requalification after a rule update."""
import argparse
import importlib.util
from pathlib import Path
from .reference_review import PACK,PROOF,PROFILE,read,evaluate,write
from .reference_compare import compare

def run(argv):
    parser=argparse.ArgumentParser(prog='thc reference-edit')
    subs=parser.add_subparsers(dest='command',required=True)
    sub=subs.add_parser('render');sub.add_argument('episode',type=Path)
    sub=subs.add_parser('recheck');sub.add_argument('bundle',type=Path)
    sub=subs.add_parser('compare');sub.add_argument('bundle',type=Path);sub.add_argument('output',type=Path)
    args=parser.parse_args(argv)
    from . import identity_intro,cta_component,v11_flow
    if args.command=='render':
        style=read(args.episode).get("style")
        component={m.PROFILE:m for m in (identity_intro,cta_component,v11_flow)}.get(style)
        if component:
            component.render(args.episode)
            return run(["recheck",str(args.episode.resolve().parent)])
        import sys
        from . import v11_review,v11_render
        if read(args.episode).get('style')==v11_review.PROFILE:
            v11_render.render(args.episode)
            return run(['recheck',str(args.episode.resolve().parent)])
        if read(args.episode).get('style')!=PROFILE:raise ValueError('Select a configured reference profile')
        sys.path.insert(0,str(PACK))
        spec=importlib.util.spec_from_file_location('thc_reference_pack',PACK/'render.py')
        mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod);mod.render(args.episode);return 0
    root=args.bundle.resolve();video=root/'edit.mp4'
    if args.command=='compare':
        compare(video,root/'episode.json',args.output,'VID3 / THC');return 0
    from . import v11_review
    component={m.PROFILE:m for m in (identity_intro,cta_component,v11_review,v11_flow)}.get(read(root/'episode.json').get('style'))
    report=(component.evaluate(video,root/'episode.json') if component else evaluate(video,root/'episode.json',root/'qc.json'))
    if "v11" in str(report.get("profile", "")).lower():
        from .editing_quality import inspect
        layout = root / "presenter-layout.json"
        if not layout.is_file():
            feedback = {"status":"REWORK", "sha256":report.get("sha256"),
                        "issues":[{"rule":"presenter.evidence","location":"presenter-layout.json"}]}
            write(root/"reference-feedback.json",feedback)
            print("REWORK", feedback["issues"])
            return 2
        crop = inspect(video, read(layout))
        if crop["findings"]:
            write(root/"reference-feedback.json",crop)
            print("REWORK",crop["findings"])
            return 2
    if report['status']!='PASS':
        write(root/'reference-feedback.json',report);print('REWORK',report['issues']);return 2
    if (root/PROOF).is_file():
        from .reference_review import sha
        old=read(root/PROOF)
        if old!=report:write(root/('previous-review-'+sha(root/PROOF)+'.json'),old)
    write(root/PROOF,report);print('PASS',report['sha256']);return 0

