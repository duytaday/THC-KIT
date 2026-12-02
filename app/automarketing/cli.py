"""Campaign CLI. All commands are local; public provider actions have no entry point."""
import argparse
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
import sys

from . import autocheck, companions, distribution, intake, measurement, planning, production, publications, workflow
from .dashboard import dashboard
from .store import Store, atomic_json, digest, load_json, utc


def rehearse(store,cid,rid,batch="launch-rehearsal"):
    brief = store.campaign(cid)
    row = store.release(cid,rid)
    if brief.get("kind") != "TEST_BRIEF":
        raise ValueError("Use a labeled TEST_BRIEF for simulated reviews and measurements.")
    targets = json.loads(row["spec"])["destinations"]
    first = store.db.execute("SELECT policy FROM batch WHERE campaign=? AND id=?",(cid,batch)).fetchone()
    if first:
        policy = json.loads(first[0])
        when = store.db.execute("SELECT scheduled FROM destination WHERE campaign=? AND batch=? LIMIT 1",(cid,batch)).fetchone()[0]
    else:
        now = datetime.now(timezone.utc).replace(microsecond=0)
        when = now.isoformat()
        policy = {"mode":"sandbox","action":"simulate_publish","campaign":cid,"manifest_sha":row["manifest_sha"],
                  "copy_sha":digest(distribution.canonical_copy(store,cid,rid)),
                  "destinations":targets,"from":(now-timedelta(minutes=2)).isoformat(),
                  "until":(now+timedelta(days=1)).isoformat()}
        if not store.db.execute("SELECT 1 FROM review WHERE campaign=? AND release=?",(cid,rid)).fetchone():
            distribution.review(store,cid,rid,row["sha"],row["manifest_sha"],"fixture-runner","TEST_APPROVED",
                                "Synthetic decision used only in the local delivery simulator.")
    distribution.schedule(store,cid,rid,batch,targets,when,policy)
    for i,target in enumerate(targets):
        for attempt in range(5):
            try:
                state = distribution.dispatch(store,cid,batch,target,fault=i==0 and attempt==0)
            except InterruptedError:
                with store.tx():
                    store.event(cid,"sandbox.timeout_observed",{"target":target,"next":"reconcile the stable request key"})
                continue
            if state == "PUBLISHED_TEST":
                break
        else:
            raise ValueError("Sandbox status did not converge.")
    measurement.record(store,cid,{"id":batch+"-views","batch":batch,"release":rid,"destination":targets[0],
                                  "metric":"views","value":120,"attribution":"platform_reported","kind":"fixture",
                                  "as_of":when,"source":"Synthetic sandbox reading for the harness."})
    measurement.record(store,cid,{"id":batch+"-joins","batch":batch,"release":rid,"destination":targets[0],
                                  "metric":"verified_community_joins","value":None,"attribution":"unattributed","kind":"unavailable",
                                  "as_of":when,"source":"No owned join-event integration for this rehearsal."})
    return measurement.report(store,cid)["counts"]


def parser():
    p = argparse.ArgumentParser(prog="thc automarketing",description="Prepare, review and rehearse a local marketing campaign.")
    p.add_argument("--workspace",required=True,type=Path,help="Dedicated campaign state and artifact directory.")
    sub = p.add_subparsers(dest="cmd",required=True)
    flow = sub.add_parser("workflow", help="Check a release, route feedback and enqueue eligible destinations in AutoPost.")
    source = flow.add_mutually_exclusive_group(required=True)
    source.add_argument("--brief", type=Path, help="Start with a sourced campaign brief.")
    source.add_argument("--campaign", help="Resume a saved campaign.")
    flow.add_argument("--version", help="Select a specific revision when resuming.")
    flow.add_argument("--no-auto-repair", action="store_true", help="Leave returned tickets open for the teams to fix manually.")
    flow.add_argument("--companion", type=Path, required=True, help="Checkout containing AutoContent and AutoPost.")
    enroll=sub.add_parser("bind-autopost",help="Inspect or enroll campaign accounts in an existing AutoPost calendar before its first handoff.")
    enroll.add_argument("--campaign",required=True)
    enroll.add_argument("--calendar",type=Path,required=True)
    enroll.add_argument("--apply",action="store_true")
    observe = sub.add_parser("calendar-status", help="Read an existing AutoPost calendar by exact account.")
    observe.add_argument("--calendar", type=Path, required=True)
    observe.add_argument("--destination", action="append", required=True)
    news = sub.add_parser("audit-news", help="Compare approved AutoContent news images with existing calendar rows.")
    news.add_argument("--draft", type=Path, action="append", required=True)
    news.add_argument("--calendar", type=Path, required=True)
    news.add_argument("--companion", type=Path, required=True)
    news.add_argument("--destination", action="append", required=True)
    verify = sub.add_parser("verify-facebook", help="Read the published Page post and reconcile it to a campaign release.")
    for arg in ("campaign","version","destination","post-id"):
        verify.add_argument("--"+arg, required=True)
    verify.add_argument("--graph-version", default="v27.0")
    hook=sub.add_parser("tool-check",help="Run local tool handoff checks.")
    hook.add_argument("--campaign",required=True)
    hook.add_argument("--version",required=True)
    hook.add_argument("--team",choices=autocheck.TEAMS,required=True)
    rep = sub.add_parser("revise-copy",help="Repair only the returned caption and reuse the media.")
    for arg in ("campaign","version","destination","caption"):
        rep.add_argument("--"+arg,required=True)
    ev = sub.add_parser("autocheck-eval", help="Replay team rubric cases and compare a challenger.")
    ev.add_argument("--candidate",type=Path,help="Candidate autocheck_rules.py to evaluate on the same inputs.")
    ev.add_argument("--baseline-rules", type=Path, help="Prior trusted rule module. Compare with the installed rules or --candidate.")
    ev.add_argument("--team",choices=autocheck.TEAMS,help="Evaluate one team's handoff.")
    ev.add_argument("--team-pair",nargs=3,type=Path,metavar=("SUITE","BASELINE","CANDIDATE"),
                    help="Compare a team's actual outputs using an independently labeled suite.")
    ev.add_argument("--skill-pair",nargs=2,type=Path,metavar=("BASELINE","CANDIDATE"),help="Compare captured AutoContent outputs using the same editorial rubric.")
    trial = sub.add_parser("experiment", help="Register a controlled one-scene variation for an exact account and cohort.")
    for field in ("campaign", "control", "destination", "cohort", "hypothesis"):
        trial.add_argument("--" + field, required=True)
    trial.add_argument("--window-hours", type=int, required=True)
    trial.add_argument("--min-views", type=int, required=True)
    factor = trial.add_mutually_exclusive_group(required=True)
    factor.add_argument("--angle", help="Use the opening of another angle from the brief.")
    factor.add_argument("--cta", help="Replace the closing CTA with this wording.")
    trial.add_argument("--render", action="store_true", help="Render the variant locally.")
    assess = sub.add_parser("experiment-result", help="Check both arms against the registered measurement protocol.")
    assess.add_argument("--campaign", required=True)
    assess.add_argument("--id", required=True)
    for name in ("intake","week","prepare","plan","render","adopt-thc","handoff","review","schedule","step","pause","pause-ads","metrics","community-target","ad-plan","report","demo","rehearse","guide","prepare-post","autocheck","feedback"):
        q = sub.add_parser(name)
        if name in {"prepare","demo"}:
            q.add_argument("--brief",type=Path,required=True)
        elif name != "guide":
            q.add_argument("--campaign",required=True)
        if name=="prepare-post":
            q.add_argument("--file",type=Path,required=True)
        if name=="feedback":
            q.add_argument("--team",choices=autocheck.TEAMS)
            q.add_argument("--version")
        if name in {"render","handoff","review","schedule","rehearse","autocheck"}:
            q.add_argument("--version",required=True)
        if name in {"prepare","plan","demo"}:
            q.add_argument("--angle")
        if name=="intake":
            q.add_argument("--objective",required=True)
            q.add_argument("--knowledge",type=Path,action="append",required=True)
            q.add_argument("--brand",type=Path)
        if name=="week":
            q.add_argument("--start",type=date.fromisoformat,required=True)
        if name=="community-target":
            q.add_argument("--definition",choices=["total","net_new"],required=True)
            q.add_argument("--note",required=True)
        if name == "plan":
            q.add_argument("--patch",type=Path,help="JSON with one scene ID and replacement fields.")
            q.add_argument("--base-version",help="Apply the scene patch to this exact storyboard and track the repair.")
        if name=="render":
            q.add_argument("--interrupt-after",type=int,help="Harness fault injection after a saved scene.")
        if name=="adopt-thc":
            q.add_argument("--thc-workspace",type=Path,required=True)
            q.add_argument("--export",required=True)
            q.add_argument("--sha256",required=True)
            q.add_argument("--copy",type=Path,required=True,help="JSON with topic, title, and platform-specific post_copy.")
        if name in {"demo","handoff"}:
            q.add_argument("--companion",type=Path,required=name=="handoff",help="Local tiktok-autoposting checkout.")
        if name=="review":
            q.add_argument("--sha256",required=True)
            q.add_argument("--manifest-sha",required=True)
            q.add_argument("--operator",required=True)
            q.add_argument("--decision",required=True,choices=["APPROVED","CHANGES_REQUESTED"])
            q.add_argument("--note",required=True)
        if name in {"schedule","pause"}:
            q.add_argument("--policy",type=Path,required=True)
        if name=="schedule":
            q.add_argument("--when",required=True)
            q.add_argument("--destination",action="append",required=True)
        if name in {"schedule","step"}:
            q.add_argument("--batch",required=True)
        if name == "rehearse":
            q.add_argument("--batch", default="launch-rehearsal", help="Name this synthetic distribution batch.")
        if name=="step":
            q.add_argument("--destination",required=True)
        if name in {"metrics","ad-plan"}:
            q.add_argument("--file",type=Path,required=True)
        if name == "metrics":
            q.add_argument("--evidence", type=Path, help="Aggregate source JSON for an observed experimental reading.")
    return p


def run(argv=None):
    a = parser().parse_args(argv)
    store = None
    try:
        if a.cmd == "audit-news":
            from .news_audit import audit
            output = (a.workspace / "news-audit.json").resolve()
            if (output == a.calendar.resolve() or output.is_relative_to(a.companion.resolve())
                    or any(output.is_relative_to(p.resolve()) for p in a.draft)):
                raise ValueError("Choose a reporting workspace outside the source draft and companion.")
            report = audit(a.workspace, a.companion, a.draft, a.calendar, a.destination)
            atomic_json(output, report)
            print(json.dumps({"file": str(output), "result": report["result"], "images": report["images"],
                              "matched_scheduled": report["matched_scheduled"]}, ensure_ascii=False, indent=2))
            return 0 if report["result"] == "MATCHED" else 2
        if a.cmd=="calendar-status":
            from .reconciliation import inspect_calendar
            report = inspect_calendar(a.calendar, a.destination)
            output = a.workspace / "calendar-status.json"
            if output.resolve() == a.calendar.resolve():
                raise ValueError("Choose a reporting workspace separate from the input calendar.")
            atomic_json(output, report)
            print(json.dumps({"file":str(output),"counts":report["counts"]},ensure_ascii=False,indent=2))
            return 0
        if a.cmd=="guide":
            print("workflow --brief BRIEF --companion CHECKOUT → AutoCheck → lịch AutoPost. Dùng feedback để xem yêu cầu sửa theo team.")
            return 0
        if a.cmd=="autocheck-eval":
            from .autocheck_eval import compare_skills, replay
            if sum(bool(mode) for mode in (a.skill_pair, a.candidate or a.baseline_rules, a.team_pair)) > 1:
                raise ValueError("Choose one evaluation mode.")
            if a.team_pair:
                from .team_eval import compare
                report=compare(a.team,*a.team_pair)
            elif a.skill_pair:
                if a.team not in (None,"AutoContent"):
                    raise ValueError("For this team select --team-pair.")
                report=compare_skills(*a.skill_pair)
            else:
                report=replay(a.candidate,a.team,a.baseline_rules)
            atomic_json(a.workspace/"autocheck-eval.json",report)
            print(json.dumps(report,ensure_ascii=False,indent=2))
            return 0 if report["passed"] else 2
        store = Store(a.workspace)
        cid = planning.register(store,load_json(a.brief)) if getattr(a,"brief",None) else a.campaign
        rid = getattr(a,"version",None)
        result = {}
        if a.cmd in {"experiment", "experiment-result"}:
            from . import experiments
            if a.cmd == "experiment":
                eid, variant = experiments.register(
                    store, cid, a.control, a.destination, cohort=a.cohort, window_hours=a.window_hours,
                    min_views=a.min_views, hypothesis=a.hypothesis, angle=a.angle, cta=a.cta)
                if a.render:
                    production.render(store, cid, variant)
                    result["mp4"] = str(store.folder(cid, variant) / "video.mp4")
            else:
                eid = a.id
            result["experiment"] = experiments.save_result(store, cid, eid)
        if a.cmd=="verify-facebook":
            from .facebook_receipt import verify
            result["receipt"] = verify(store,cid,rid,a.destination,a.post_id,a.graph_version)
        if a.cmd=="bind-autopost":
            from .calendar_binding import bind
            result["binding"]=bind(store,cid,a.calendar,a.apply)
        if a.cmd=="tool-check":
            checks=autocheck.local_handoffs(store,cid,rid)
            result["tool"]=next(t for t in checks["teams"] if t["team"]==a.team)
            result["feedback"]=[f for f in checks["feedback"] if f["team"]==a.team]
        elif a.cmd=="revise-copy":
            from .repair import revise_copy
            result["version"]=revise_copy(store,cid,rid,a.destination,a.caption)
        elif a.cmd=="prepare-post":
            result["version"]=publications.create(store,cid,load_json(a.file),a.file.parent)
        elif a.cmd=="autocheck":
            result["autocheck"]=autocheck.evaluate(store,cid,rid)
        elif a.cmd=="feedback":
            result["feedback"]=autocheck.feedback(store,cid,a.team,rid)
        if a.cmd == "workflow":
            if a.brief and not rid:
                rid = planning.plan(store, cid)
            from . import remediation
            operation = workflow.advance if a.no_auto_repair else remediation.run
            result["workflow"] = operation(store, cid, rid, a.companion)
        if a.cmd=="intake":
            result = intake.intake(store,cid,a.objective,a.knowledge,a.brand)
            if result["status"]=="NEEDS_RESEARCH":
                print(json.dumps(result,ensure_ascii=False,indent=2))
                return 0
        elif a.cmd=="week":
            result=intake.capacity(store.campaign(cid),a.start)
            atomic_json(store.folder(cid)/"week-plan.json",result)
        if a.cmd in {"prepare","plan","demo"}:
            patch = load_json(a.patch) if getattr(a,"patch",None) else None
            rid = planning.plan(store,cid,a.angle,patch,getattr(a,"base_version",None))
            result["version"] = rid
        if a.cmd in {"render","demo"}:
            m = production.render(store,cid,rid,getattr(a,"interrupt_after",None))
            result.update({"mp4":str(store.folder(cid,rid)/"video.mp4"),"sha256":m["video_sha256"],
                           "manifest_sha":store.release(cid,rid)["manifest_sha"]})
        if a.cmd=="handoff" or a.cmd=="demo" and a.companion:
            result["companion"] = companions.handoff(store,cid,rid,a.companion)
        if a.cmd=="adopt-thc":
            from .native import adopt
            result["version"] = adopt(store,cid,a.thc_workspace,a.export,a.sha256,load_json(a.copy))
        if a.cmd in {"demo","rehearse"}:
            result["rehearsal"] = rehearse(store,cid,rid,getattr(a,"batch","launch-rehearsal"))
        elif a.cmd=="review":
            result["decision"] = distribution.review(store,cid,rid,a.sha256,a.manifest_sha,a.operator,a.decision,a.note)
        elif a.cmd=="schedule":
            result["batch"] = distribution.schedule(store,cid,rid,a.batch,a.destination,a.when,load_json(a.policy))
        elif a.cmd=="step":
            result["status"] = distribution.dispatch(store,cid,a.batch,a.destination)
        elif a.cmd=="pause":
            distribution.revoke(store,cid,load_json(a.policy))
            result["status"]="REVOKED"
        elif a.cmd=="metrics":
            reading = load_json(a.file)
            result["reading"] = measurement.record(store,cid,reading,snapshot=load_json(a.evidence) if a.evidence else None)
            if reading.get("release") and reading.get("cohort"):
                from .experiments import save_result
                tracked = store.db.execute(
                    "SELECT id FROM marketing_experiment WHERE campaign=? AND (control=? OR variant=?) "
                    "AND json_extract(protocol,'$.destination')=? AND json_extract(protocol,'$.cohort')=?",
                    (cid, reading["release"], reading["release"], reading["destination"], reading["cohort"])).fetchall()
                result["experiments"] = {r["id"]: save_result(store, cid, r["id"])["status"] for r in tracked}
        elif a.cmd=="community-target":
            result["membership"] = measurement.confirm_membership_target(store,cid,a.definition,a.note)
        elif a.cmd=="ad-plan":
            result["status"] = distribution.reserve_ad(store,cid,load_json(a.file))
        elif a.cmd=="pause-ads":
            store.campaign(cid)
            with store.tx():
                store.db.execute("INSERT OR IGNORE INTO ad_pause VALUES(?)",(cid,))
                store.event(cid,"ad.paused",{})
            result["status"]="PAUSED"
        result["dashboard"] = str(dashboard(store,cid))
        if a.cmd=="report":
            result["counts"] = measurement.report(store,cid)["counts"]
        print(json.dumps(result,ensure_ascii=False,indent=2))
        return 0
    except (ValueError,KeyError,TypeError,OSError,sqlite3.Error) as exc:
        print(json.dumps({"error":str(exc)},ensure_ascii=False),file=sys.stderr)
        return 2
    finally:
        if store:
            store.close()
