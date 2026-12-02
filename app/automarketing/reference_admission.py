"""Enforce reference review on tagged THC handoffs; keep existing non-reference recipes."""
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

# Profile detection runs on every movie, including installs without the optional visual evaluator.

TAG='THC reference-review '
PROFILE='qtc-navy-ai-v6@1.7.0'
V11_PROFILES = frozenset({
    'qtc-bank-v11@1.0.0', 'v11-identity@1.0.0', 'v11-cta@1.0.0',
    'qtc-v11-flow@1.0.0', 'qtc-v11-finance-motion@1.1.0', 'qtc-v11-fx-handover@1.1.0',
})
SUPPORTED_PROFILES = V11_PROFILES | {PROFILE}

def sidecar(movie):
    movie=Path(movie)
    archived=movie.with_suffix('.qualification')
    return archived if archived.is_dir() else movie.parent
def container_tags(movie):
    return json.loads(subprocess.check_output(['ffprobe','-v','error','-show_entries','format_tags=comment','-of','json',str(movie)],timeout=30))

def declared(movie,tracks,spec=None):
    if isinstance(tracks,list):
        tracks=container_tags(movie)
    note=tracks.get('format',{}).get('tags',{}).get('comment','')
    profiles={note[len(TAG):]} if note.startswith(TAG) else set()
    if spec and spec.get('reference_profile'):profiles.add(spec['reference_profile'])
    root=sidecar(movie)
    for file,key in [('episode.json','style'),('qc.json','style'),('reference-review.json','profile')]:
        p=root/file
        if p.is_file():
            value=json.loads(p.read_text(encoding='utf-8-sig')).get(key)
            if file=='reference-review.json' or value in SUPPORTED_PROFILES:profiles.add(value)
    return profiles
def requires_review(movie,tracks,spec=None):
    profiles=declared(movie,tracks,spec)
    if profiles and (len(profiles) != 1 or not profiles <= SUPPORTED_PROFILES):raise ValueError('Unknown or conflicting reference qualification profile')
    return bool(profiles)
def verify_review(movie):
    from . import v11_review, identity_intro, cta_component, v11_flow, finance_motion, forex_handoff
    from .reference_review import PROOF,read,evaluate
    root=sidecar(movie)
    try:receipt=read(root/PROOF)
    except FileNotFoundError as e:raise ValueError('Reference AutoCheck receipt missing') from e
    if receipt.get('profile')==finance_motion.PROFILE:
        job = read(root/'episode.json')
        if job.get('presenter_revision'):
            from . import presenter_revision
            measured=presenter_revision.evaluate(movie,root/'episode.json')
        elif job.get('flow_plan'):
            from . import episode_motion_review
            measured=episode_motion_review.evaluate(movie,root/'episode.json')
        else:
            measured=finance_motion.evaluate(movie,root/'episode.json')
    elif receipt.get('profile')==forex_handoff.PROFILE:
        measured=forex_handoff.evaluate(movie,root/'episode.json')
    elif receipt.get('profile')==v11_flow.PROFILE:
        measured=v11_flow.evaluate(movie,root/'episode.json')
    elif receipt.get('profile')==cta_component.PROFILE:
        measured=cta_component.evaluate(movie,root/'episode.json')
    elif receipt.get('profile')==identity_intro.PROFILE:
        measured=identity_intro.evaluate(movie,root/'episode.json')
    elif receipt.get('profile')==v11_review.PROFILE:
        measured=v11_review.evaluate(movie,root/'episode.json')
    else:
        measured=evaluate(movie,root/'episode.json',root/'qc.json')
    if "v11" in str(receipt.get("profile", "")).lower():
        from .editing_quality import inspect
        findings = inspect(Path(movie), read(root / "presenter-layout.json"))["findings"]
        if findings:
            raise ValueError("Presenter crop needs review: " + json.dumps(findings, ensure_ascii=False))
    if measured['status']!='PASS' or measured!=receipt:raise ValueError('Stale or failed reference qualification')
def archive_evidence(source,target):
    from .reference_review import PROOF,sha,read,write
    root=sidecar(source);dest=Path(target).with_suffix('.qualification')
    files=['episode.json',PROOF] if read(root/PROOF).get('profile') in V11_PROFILES else ['episode.json','qc.json',PROOF]
    if (root/'presenter-layout.json').is_file():
        files.append('presenter-layout.json')
    if dest.exists():
        if all(sha(root/f)==sha(dest/f) for f in files):return
        if any(sha(root/f)!=sha(dest/f) for f in files if f!=PROOF):
            raise ValueError('Conflicting episode or technical evidence for identical media')
        from .reference_review import read,write
        write(dest/('previous-review-'+sha(dest/PROOF)+'.json'),read(dest/PROOF))
        write(dest/PROOF,read(root/PROOF))
        return
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        stage=Path(tmp)/'verified';stage.mkdir()
        for f in files:shutil.copyfile(root/f,stage/f)
        from .reference_compare import compare
        from .reference_review import read,write
        compare(source,root/'episode.json',stage/'comparison.mp4','THC')
        write(stage/'comparison.json',{'candidate_sha256':read(root/PROOF)['sha256'],'sha256':sha(stage/'comparison.mp4')})
        stage.rename(dest)
def campaign_findings(movie,spec):
    from engine import media
    from .autocheck_rules import issue
    try:
        if requires_review(movie,media.probe(movie),spec):
            verify_review(movie)
            from .reference_review import read,PROOF
            proof=read(sidecar(movie)/PROOF)
            if proof.get('scope')=='INTERNAL_REVIEW_ONLY':
                return [issue('THC AutoEdit','reference.preview_only','video.mp4',proof['open_items'],'Resolve the listed open items and review the exact master at normal speed.','Cleared release master')]
    except (OSError,KeyError,ValueError,RuntimeError,StopIteration,ImportError,subprocess.SubprocessError) as exc:
        return [issue('THC AutoEdit','reference.qualification','video.mp4',str(exc),'Return the exact MP4 and supporting reference evidence for requalification.','Current artifact-bound PASS')]
    return []

