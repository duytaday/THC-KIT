"""Run the pack's render -> feedback -> targeted repair -> requalification loop."""
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from .reference_review import PROOF,evaluate,read,sha,write

def adjustments(report):
    changes={}
    for issue in report['issues']:
        rule=issue['rule']
        if rule.endswith('.rhythm'):
            scene=rule.split('.')[0];m=report['measurements'][scene]
            changes[scene] = 1.55 if m['candidate']['movement']<m['reference']['movement'] or m['candidate']['hold']>m['reference']['hold'] else .64
        elif rule.startswith('sfx.'):
            evidence=issue['observed']
            if not evidence or evidence.get('frame') is None:return {}
            changes[rule]= -3 if evidence.get('relative_db',-100)>-3 and evidence.get('dialogue_dbfs',-100)>-32 else 3
        else:
            return {}  # Requires an editorial or source change; never weaken a gate.
    return changes
def qualify(plan,render_candidate):
    plan=Path(plan).resolve();out=plan.parent;seen=set();repair={}
    for index in range(3):
        with tempfile.TemporaryDirectory(dir=out) as tmp:
            work=Path(tmp)
            try:
                render_candidate(plan,work,repair)
                movie=work/'candidate.mp4';report=evaluate(movie,plan,work/'qc.json')
            except (OSError,ValueError,KeyError,StopIteration,RuntimeError,subprocess.SubprocessError) as e:
                write(out/'reference-feedback.json',{'status':'REWORK','team':'THC AutoEdit','fix':str(e)})
                raise
            write(out/('reference-attempt-'+report['sha256']+'.json'),report)
            if report['status']=='PASS':
                # Keep a sealed handoff directory for each SHA. A concurrent render cannot
                # replace the episode or QC that belong to an already-qualified MP4.
                seal=out/'qualified'/report['sha256']/(report['rules_sha256'][:16]+'-'+report['evaluator_sha256'][:16]);seal.parent.mkdir(parents=True,exist_ok=True)
                stage=Path(tempfile.mkdtemp(dir=seal.parent))
                try:
                    shutil.copyfile(plan,stage/'episode.json');shutil.copyfile(work/'qc.json',stage/'qc.json')
                    shutil.copyfile(work/'auto-map.json',stage/'auto-map.json')
                    write(stage/PROOF,report);os.replace(movie,stage/'edit.mp4')
                    try:stage.rename(seal)
                    except OSError:
                        if not seal.exists() or sha(seal/'edit.mp4')!=report['sha256'] or read(seal/PROOF)!=report:raise
                finally:
                    if stage.exists():shutil.rmtree(stage)
                write(out/'reference-feedback.json',report)
                print('READY_FOR_HUMAN_REVIEW',seal/'edit.mp4',flush=True)
                return seal/'edit.mp4'
            write(out/'reference-feedback.json',report)
            print('REWORK',[(i['rule'],i['location']) for i in report['issues']],flush=True)
            if report['sha256'] in seen:break
            seen.add(report['sha256'])
            delta=adjustments(report)
            if not delta:break
            for k,v in delta.items():
                repair[k]=(repair.get(k,0)+v if k.startswith('sfx.') else repair.get(k,1)*v)
    raise ValueError('AutoCheck returned the cut to editing. Read reference-feedback.json')

