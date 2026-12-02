import argparse
import json
import sys
import sqlite3
import subprocess
from fractions import Fraction
from pathlib import Path

from engine import media
from navy_plan import STYLE_HASH, compile_plan, default_plan, ingest, read, style


def join_spans(packet, groups):
    """Combine consecutive contiguous captions into an editorial sentence."""
    parts, order = packet["spans"], packet["order"]
    joined = {}
    for group in groups:
        ids = [value.strip() for value in group.split(",")]
        if len(ids) < 2 or any(key not in order or key in joined for key in ids):
            raise ValueError("UNKNOWN_OR_OVERLAPPING_JOIN")
        start = order.index(ids[0])
        if order[start:start + len(ids)] != ids:
            raise ValueError("JOIN_REQUIRES_ADJACENT_SPANS")
        members = [parts[key] for key in ids]
        if any(Fraction(a["end"]) != Fraction(b["start"]) for a, b in zip(members, members[1:])):
            raise ValueError("JOIN_REQUIRES_CONTIGUOUS_TIMECODES")
        joined[ids[0]] = dict(zip(ids, members))
        parts[ids[0]] = dict(start=members[0]["start"], end=members[-1]["end"],
                             text=" ".join(member["text"] for member in members))
        for key in ids[1:]:
            del parts[key]
        order[start:start + len(ids)] = [ids[0]]
    if joined:
        packet["joined_spans"] = joined


def run(argv):
    p=argparse.ArgumentParser(prog="thc navy")
    cmds=p.add_subparsers(dest="command",required=True)
    from navy_components import VERSIONS
    versions = {"qtc-navy-editorial@1.0.0": STYLE_HASH, **VERSIONS}
    import finance_v6 as finance
    versions[finance.ID] = finance.LOCK
    ins = cmds.add_parser("inspect")
    ins.add_argument("--style", choices=versions, default=next(iter(versions)))
    q=cmds.add_parser("compare-packs")
    q.add_argument("baseline",type=Path)
    q.add_argument("candidate",type=Path)
    q.add_argument("--workspace",type=Path)
    q.add_argument("--at",type=float,default=0)
    q=cmds.add_parser("ingest")
    q.add_argument("project",type=Path)
    q.add_argument("--recording",type=Path,required=True)
    q.add_argument("--srt",type=Path)
    q.add_argument("--spans",help="Ordered SRT IDs for the cut, e.g. 1,2,3")
    q.add_argument("--join-spans", action="append", default=[],
                   help="Treat adjacent, touching SRT IDs as one sentence, e.g. 19,20 (repeatable).")
    q.add_argument("--episode",required=True)
    q.add_argument("--style", choices=versions, default=next(iter(versions)))
    for name in ("compile","render","request","plan"):
        q=cmds.add_parser(name)
        q.add_argument("project",type=Path)
        q.add_argument("--plan",dest="plan_file",type=Path)
        if name in ("request","plan"):
            q.add_argument("--context",type=Path,help="Local episode facts and asset manifest for the model")
        if name=="plan":
            q.add_argument("--brief",type=Path,help="Local QTC Finance episode brief")
            q.add_argument("--model",default="gpt-6.2-sol")
            q.add_argument("--send-transcript",action="store_true")
            q.add_argument("--out",type=Path,required=True)
    for name in ("attach","notes"):
        q=cmds.add_parser(name)
        q.add_argument("artifact_dir",type=Path)
        q.add_argument("--workspace",type=Path,required=True)
    q=cmds.add_parser("revise")
    q.add_argument("project",type=Path)
    q.add_argument("--expected-revision",type=int,required=True)
    q.add_argument("--scene",required=True)
    q.add_argument("--patch",type=Path,required=True)
    q.add_argument("--feedback",required=True)
    for name in ("qa","review","release"):
        q=cmds.add_parser(name)
        q.add_argument("artifact_dir",type=Path)
        if name=="review":
            q.add_argument("--decision",type=Path,required=True)
        if name=="release":
            q.add_argument("--out",type=Path,required=True)
    q=cmds.add_parser("reference")
    for key in ("zip","plan","modules","out"):
        q.add_argument("--"+key,required=True,type=Path)
    q=cmds.add_parser("reference-plan")
    q.add_argument("--zip", required=True, type=Path)
    q.add_argument("--out", required=True, type=Path)
    q=cmds.add_parser("compare")
    for key in ("zip","artifact-dir","out"):
        q.add_argument("--"+key,required=True,type=Path)
    opt=p.parse_args(argv)
    try:
        if opt.command=="inspect":
            result={"style":(finance.preflight() if opt.style==finance.ID else style(versions[opt.style])),"sha256":versions[opt.style]}
        elif opt.command=="compare-packs":
            from navy_iteration import compare
            if opt.workspace:
                from navy_workspace import register_pair
                result=register_pair(opt.workspace.resolve(),opt.baseline,opt.candidate,opt.at)
            else:
                result=compare(opt.baseline,opt.candidate)
        elif opt.command in ("attach","notes"):
            from navy_workspace import attach, notes
            from navy_review import inspect_artifact
            if opt.command=="attach":
                result=attach(opt.workspace.resolve(),opt.artifact_dir,read(opt.artifact_dir/"plan.json")["episode"])
            else:
                qc=inspect_artifact(opt.artifact_dir)
                result={"notes":notes(opt.workspace,qc["sha256"],qc["plan_hash"])}
        elif opt.command in ("qa","review","release"):
            from navy_review import inspect_artifact, review, release
            if opt.command=="qa":
                from navy_render import qc
                existing=inspect_artifact(opt.artifact_dir)
                report=qc(opt.artifact_dir,{"frames":existing["frames"],"plan_hash":existing["plan_hash"],
                          "style_lock":existing["style_hash"],"blockers":[]},finance.THEME if existing["style_hash"]==finance.LOCK else style(existing["style_hash"]))
                result={"remeasured":report["checks"],"qc":existing}
                if not all(report["checks"].values()):
                    raise ValueError("QC_REGRESSION")
            elif opt.command=="review":
                result=review(opt.artifact_dir,read(opt.decision))
            else:
                result=release(opt.artifact_dir,opt.out)
        elif opt.command=="compare":
            from navy_reference import compare
            result=compare(opt.zip,opt.artifact_dir,opt.out)
        elif opt.command=="reference":
            from navy_reference import reproduce
            folder=reproduce(opt.zip,opt.plan,opt.modules,opt.out)
            result=read(folder/"qc.json")
        elif opt.command=="reference-plan":
            from navy_reference import fixture_plan
            result=fixture_plan(opt.zip,opt.out)
        elif opt.command=="ingest":
            if opt.style==finance.ID:
                finance.preflight()
            else:
                style(versions[opt.style])
            packet=ingest(opt.recording,opt.srt,opt.episode,opt.spans.split(",") if opt.spans else None)
            packet["style_lock"] = versions[opt.style]
            join_spans(packet,opt.join_spans)
            opt.project.mkdir(parents=True,exist_ok=False)
            media.write_json(opt.project/"packet.json",packet)
            media.write_json(opt.project/"source.json",{"recording":str(opt.recording.resolve())})
            if opt.style!=finance.ID:
                media.write_json(opt.project/"plan.json",default_plan(packet))
            result={"episode":opt.episode,"source_sha256":packet["source_sha256"],"spans":packet["order"]}
        else:
            packet=read(opt.project/"packet.json")
            if packet["style_lock"]==finance.LOCK:
                if opt.command=="request":
                    from finance_v6_planner import prepare
                    result=prepare(packet,read(opt.context)) if opt.context else finance.request(packet)
                elif opt.command=="plan":
                    provider={}
                    if opt.brief:
                        plan,timeline=finance.compile_episode(packet,read(opt.brief))
                    elif opt.context:
                        from finance_v6_planner import managed
                        plan,timeline,provider=managed(packet,read(opt.context),opt.model,opt.send_transcript)
                    else:
                        raise ValueError("Supply --brief for local planning or --context for managed planning")
                    media.write_json(opt.out,plan)
                    result={"plan":str(opt.out),"scenes":len(plan["scenes"]),"blockers":timeline["blockers"],**provider}
                elif opt.command in ("compile","render"):
                    plan=read(opt.plan_file or opt.project/"plan.json")
                    rebuilt,timeline=finance.compile_episode(packet,plan["brief"])
                    if plan!=rebuilt: raise ValueError("PLAN_CHANGED_RECOMPILE_BRIEF")
                    if opt.command=="compile": result=timeline
                    else:
                        from finance_v6_render import render
                        folder=render(opt.project.resolve(),packet,plan["brief"])
                        result={"file":str(folder/"edit.mp4"),"qc":read(folder/"qc.json")}
                else: raise ValueError("Revise the episode brief, then run plan and render")
            elif opt.command=="revise":
                from navy_review import revise
                result=revise(opt.project.resolve(),packet,opt.expected_revision,opt.scene,read(opt.patch),opt.feedback)
            elif opt.command in ("plan","request"):
                from navy_planner import request, managed
                if opt.command=="request":
                    result=request(packet)
                else:
                    result=managed(packet,opt.model,opt.send_transcript,opt.out)
            else:
                from navy_review import current_plan
                plan=read(opt.plan_file) if opt.plan_file else current_plan(opt.project.resolve())
                if opt.command=="compile":
                    result=compile_plan(packet,plan)
                else:
                    from navy_render import render
                    source=Path(read(opt.project/"source.json")["recording"])
                    folder=render(source,packet,plan,opt.project/"outputs")
                    result={"file":str(folder.resolve()/"edit.mp4"),"qc":read(folder/"qc.json")}
        print(json.dumps(result,ensure_ascii=False,indent=2))
        return 2 if result.get("qc",result).get("status")=="REVISE" else 0
    except (ValueError,KeyError,OSError,sqlite3.Error,subprocess.SubprocessError) as exc:
        print(str(exc),file=sys.stderr)
        return 3
