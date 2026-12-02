"""Exercise the shipping entry points with a real render and an isolated native AutoPost calendar."""
import argparse
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
import shutil
from pathlib import Path
import subprocess
import sys
import tempfile

from engine import media
from . import autocheck, autocheck_eval, companions, measurement, planning, publications, remediation, repair, workflow
from .install_companion import install
from .store import Store, atomic_json, load_json


def check_standalone_news(store, cid, rid, companion, root, window, story, expect):
    # Exercise the native default-calendar branch in a private copy containing only code and brand assets.
    native = root / "native-news-companion"
    companion = Path(companion).resolve()
    shutil.copytree(companion / "src", native / "src")
    brand = Path("assets/branding/quantechcap")
    (native / brand).mkdir(parents=True)
    shutil.copyfile(companion / brand / "profile.json", native / brand / "profile.json")
    logo = brand / load_json(native / brand / "profile.json")["defaults"]["newsCard"]
    shutil.copyfile(companion / logo, native / logo)
    install(native)
    state = native / "state"
    pub = "QTC-AC-1234567890abcdef"
    folder = state / "autocontent" / pub
    folder.mkdir(parents=True)
    for name in ("source.jpg", "cover.jpg"):
        shutil.copyfile(store.folder(cid,rid) / "design.jpg", folder / name)
    sha = media.sha(folder / "cover.jpg")
    url = "https://example.test/acceptance"
    news = {"date": window["date"], "expiresAt": window["expires_at"], "coverFact": story}
    title = "Bản tin thử"
    platforms = ("facebook_page", "tiktok")
    draft = {"id":pub, "format":"image", "title":title, "marketNews":news, "coverSha256":sha,
             "brandLogo":{"sha256":media.sha(native / logo)}, "credit":"Ảnh minh họa tự dựng.",
             "factSources":[url], "factChecks":[{"claim":story,"sourceUrl":url}],
             "asset":{"provider":"owned","localFile":"source.jpg","originalSha256":sha,"rightsNote":"Tự tạo khi thử."},
             "channelCopy":{p:{"text":story, "title":title} for p in platforms}}
    atomic_json(folder / "draft.json", draft)
    atomic_json(folder / "review.json", {"mode":"market-news-automatic","approvedAt":datetime.now(timezone.utc).isoformat(),
                "sha256":media.sha(folder / "draft.json"),"checks":{"preview":True,"rights":True,"facts":True}})
    editorial = companions.call_node(native, "inspect-news-copy", root, {"draft":draft})["editorial"]
    targets = [{"id":p,"platform":p,"account":"test-account","status":"ready","marketNews":True,
                "publishAt":(datetime.now(timezone.utc)+timedelta(hours=1)).replace(microsecond=0).isoformat(),
                "title":editorial[p]["title"],"caption":editorial[p]["caption"],
                "shareTopics":["tài chính"] if p == "facebook_page" else []} for p in platforms]
    post = {"id":pub,"label":title,"thumbnailPath":str(folder / "cover.jpg"),"thumbnailSha256":sha,
            "marketNews":news,"targets":targets}
    calendar = state / "posting-calendar.json"
    atomic_json(calendar, {"posts":[post],"accounts":[{"platform":p,"account":"test-account",
                "session":"verified","enabled":True} for p in platforms]})
    probe = """import fs from 'node:fs/promises';
const [module,calendar]=process.argv.slice(1); const {verifyAutoCheck}=await import(module);
const [post]=JSON.parse(await fs.readFile(calendar)).posts;
await verifyAutoCheck(post,calendar);
const tt=post.targets[1], fb=post.targets[0]; const caption=tt.caption;
tt.caption += ' stale';
try {await verifyAutoCheck(post,calendar,tt,true); throw Error('Changed caption passed')} catch(e) {if(!e.message.startsWith('AutoCheck: AutoPost')) throw e}
await verifyAutoCheck(post,calendar,fb,true);
tt.caption=caption; await verifyAutoCheck(post,calendar,tt,true);
delete post.marketNews; for(const t of post.targets) delete t.marketNews;
try {await verifyAutoCheck(post,calendar,tt,true); throw Error('Removed marker passed')} catch(e) {if(!e.message.startsWith('AutoCheck: AutoPost')) throw e}
"""
    before = media.sha(calendar)
    subprocess.run(["node","--input-type=module","-e",probe,(native/"src/automarketing-gate.mjs").as_uri(),str(calendar)],
                   check=True,timeout=90)
    expect("Native AutoContent news is checked again before dispatch and an altered TikTok copy leaves Facebook eligible",
           media.sha(calendar) == before)
    receipts = [load_json(p) for p in (state / "autocheck-news").glob("*.json")]
    expect("Removing native news markers still produces a persistent team ticket without a duplicate handoff",
           len(receipts) == 3 and any(r["decision"] == "REWORK" and r["target_id"] == "tiktok" for r in receipts))


def check_news_workflow(store, brief, companion, root, expect):
    story = "Bản tin minh họa đối chiếu hai phiên quan sát."
    now = datetime.now(timezone.utc).replace(microsecond=0)
    window = {"date": now.date().isoformat(), "expires_at": (now + timedelta(days=2)).isoformat()}
    news_brief = deepcopy(brief)
    news_brief.update(id="news-image-test", destinations=["facebook_page:QuanTechCap","tiktok:QuantechCap"])
    news_brief["post_copy"].update(facebook_page=story, tiktok=story)
    news_brief["sources"].append({"id":"news-source","kind":"primary","uri":"https://example.test/news-harness",
                                 "claim":story,"verified_on":now.date().isoformat(),"relevance":"Nguồn fixture của bản tin kiểm thử."})
    cid = planning.register(store,news_brief)
    payload = {"format":"image","creative_id":"news","title":news_brief["angles"][0]["hook"],
               "market_news":window, "source_ids":["news-source"], "post_copy":{"facebook_page":story,"tiktok":story},
               "destinations":news_brief["destinations"]}
    rid = publications.create(store,cid,payload,root)
    first = workflow.advance(store,cid,rid,companion)
    again = workflow.advance(store,cid,rid,companion)
    file = root/"companion"/cid/"autopost-drafts.json"
    posts = load_json(file)["posts"]
    expect("One sourced news image reaches two native accounts and an identical retry adds no row",
           first["action"] == again["action"] == "READY" and first["drafts"] == again["drafts"] and len(posts) == 2
           and {p["thumbnailSha256"] for p in posts} == {store.release(cid,rid)["sha"]}
           and {p["targets"][0]["platform"] for p in posts} == {"facebook_page","tiktok"}
           and all(p["marketNews"]["date"] == window["date"] for p in posts))
    script = """import fs from 'node:fs/promises';
const [module,file]=process.argv.slice(1);const {verifyAutoCheck}=await import(module);
const sample=JSON.parse(await fs.readFile(file)).posts.find(p=>p.targets[0].platform==='tiktok');
await verifyAutoCheck(sample,file);
for (const change of ['removed','headline','window','late']) {
  const post=structuredClone(sample);
  if(change==='removed') delete post.marketNews;
  if(change==='headline') post.targets[0].title += ' changed';
  if(change==='window') post.marketNews.expiresAt='2099-11-25T19:00:00Z';
  if(change==='late') post.targets[0].publishAt=post.marketNews.expiresAt;
  try {await verifyAutoCheck(post,file)} catch(e) {if(e.message.startsWith('AutoCheck:')) continue;throw e}
  throw new Error('Unchecked mutation: '+change);
}"""
    probe = subprocess.run(["node","--input-type=module","-e",script,
                            (Path(companion).resolve()/"src/automarketing-gate.mjs").as_uri(),str(file)],
                           capture_output=True,encoding="utf-8",timeout=30)
    expect("Native gate rejects removed news metadata, altered TikTok title, extended expiry and a slot at expiry",
           probe.returncode == 0)
    stale = publications.create(store,cid,{**payload,"market_news":{**window,"expires_at":(now-timedelta(days=1)).isoformat()}},root)
    stopped = workflow.advance(store,cid,stale,companion)
    expect("An expired shared news image returns to AutoPost and keeps the two existing rows",
           stopped["action"] == "REWORK" and not stopped["drafts"] and len(load_json(file)["posts"]) == 2
           and any(f["rule"] == "news.window" for f in autocheck.feedback(store,cid,"AutoPost",stale)))
    check_standalone_news(store,cid,rid,companion,root,window,story,expect)
    return {"workspace":str(root),"version":rid,"expired_version":stale,"accounts":first["drafts"]}


def check_experiment_workflow(store, brief_path, companion, expect):
    from . import experiments, production
    from .cli import rehearse
    from .dashboard import dashboard

    brief = load_json(brief_path)
    brief["id"] = "qtc-opening-comparison"
    cid = planning.register(store, brief)
    dest = "facebook_page:QuanTechCap"
    control = planning.plan(store, cid)
    production.render(store, cid, control)
    args = dict(cohort="beginner", window_hours=24, min_views=100,
                hypothesis="Một ví dụ về lỗi chia dữ liệu giúp tăng số lượt tham gia cộng đồng trên 1.000 lượt xem.",
                angle=brief["angles"][1]["id"])
    eid, variant = experiments.register(store, cid, control, dest, **args)
    production.render(store, cid, variant)
    expect("Registering the same experiment uses the same pair and leaves default routing on the control",
           experiments.register(store, cid, control, dest, **args) == (eid, variant)
           and workflow.select_version(store, cid, None) == control)
    paths = [store.folder(cid, rid) / "video.mp4" for rid in (control, variant)]
    def frame(video, at):
        return subprocess.check_output(["ffmpeg", "-v", "error", "-ss", str(at), "-i", str(video),
                                        "-map", "0:v:0", "-frames:v", "1", "-f", "hash", "-hash", "sha256", "-"])
    body_time = brief["scenes"][0]["seconds"] + 1
    expect("Opening pixels differ and the next scene is identical in the actual MP4s",
           frame(paths[0], 2) != frame(paths[1], 2) and frame(paths[0], body_time) == frame(paths[1], body_time))
    first_gate = autocheck.evaluate(store, cid, variant)
    expect("Rendering an experiment never authorizes distribution without channel copy",
           first_gate["decision"] == "REWORK" and any(t["team"] == "AutoContent" for t in first_gate["feedback"]))
    for name, rid in (("a", control), ("b", variant)):
        gate = workflow.advance(store, cid, rid, companion)
        expect("AutoCheck grades the prepared experiment arm " + name,
               gate["action"] == "READY" and autocheck.latest(store, cid, rid)["scope"] == "test"
               and (name == "a" or [d["platform"] + ":" + d["account"] for d in gate["drafts"]] == [dest]))
        rehearse(store, cid, rid, "experiment-" + name)
    before = experiments.save_result(store, cid, eid)
    expect("Unscoped simulator readings do not establish performance", before["status"] == "TRACKING_REQUIRED")
    for name, arm in before["arms"].items():
        for metric, value, source in (("views", 1000, "platform_reported"),
                                      ("verified_community_joins", 8 if name == "A" else 12, "owned_verified")):
            measurement.record(store, cid, {"id": name + "-" + metric, "batch": arm["publication"], "release": arm["release"],
                "destination": dest, "cohort": "beginner", "window_start": arm["window_start"], "as_of": arm["window_end"],
                "metric": metric, "value": value, "attribution": source, "kind": "fixture", "source": "Local acceptance fixture."})
    outcome = experiments.save_result(store, cid, eid)
    expect("Synthetic outcome recommends replication without reporting real growth",
           outcome["status"] == "REPLICATE" and outcome["fixture_delta_per_1000"] == 4
           and outcome["observed_delta_per_1000"] is None and outcome["winner"] is None and not outcome["evidence_ids"]
           and len(outcome["fixture_ids"]) == 4 and measurement.report(store, cid)["counts"]["public_confirmations"] == 0)
    dashboard(store, cid)
    return {"id": eid, "control": str(paths[0]), "variant": str(paths[1]), "status": outcome["status"],
            "result": str(store.folder(cid) / "experiments" / (eid + ".json"))}


def run(brief_path,companion,parent):
    parent=Path(parent).resolve()
    parent.mkdir(parents=True,exist_ok=True)
    root=Path(tempfile.mkdtemp(prefix="autocheck-",dir=parent))
    brief=deepcopy(load_json(brief_path))
    if brief.get("kind")!="TEST_BRIEF":
        raise ValueError("Use a TEST_BRIEF for this harness.")
    dest="facebook_page:QuanTechCap"
    claim="Trong ví dụ chia dữ liệu theo thời gian, tỷ lệ minh họa là 4%."
    brief["sources"].append({"id":"harness-rate","kind":"illustration","uri":"local:illustration",
                             "claim":claim,"relevance":"Số liệu thử dành riêng cho ca hồi quy."})
    brief["scenes"][0]["sources"].append("harness-rate")
    brief["post_copy"]["facebook_page"]=claim.replace("4%","14%")
    checks=[]
    def expect(name,predicate):
        if not predicate: raise ValueError("Acceptance failed: "+name)
        checks.append(name)
    store=Store(root)
    try:
        cid=planning.register(store,brief)
        rid=planning.plan(store,cid)
        partial=workflow.advance(store,cid,rid,companion)
        receipt=autocheck.latest(store,cid,rid)
        expect("Only Facebook held, other two accounts accepted",partial["action"]=="PARTIAL" and partial["waiting"]==[dest]
               and len(partial["drafts"])==2)
        inbox=autocheck.feedback(store,cid,"AutoContent",rid)
        expect("Exact figure returned to AutoContent",any(f["rule"]=="copy.figure" and f["destination"]==dest and "14%" in f["observed"] for f in inbox))
        managed = remediation.run(store, cid, rid, companion)
        expect("Workflow consumes the team's ticket and releases the repaired destination",
               managed["action"] == "READY" and not managed["waiting"] and len(managed["repairs"]) == 1
               and managed["repairs"][0]["sources"][0]["id"] == "harness-rate")
        fixed = managed["versions_by_destination"][dest]
        expect("Other accounts keep the checked parent",
               all(v == rid for d, v in managed["versions_by_destination"].items() if d != dest))
        resumed = remediation.run(store, cid, None, companion)
        expect("Resuming without a version finds the full campaign before its automatic child",
               resumed["versions_by_destination"] == managed["versions_by_destination"]
               and len(remediation.history(store, cid)) == 1 and len(resumed["drafts"]) == 3)
        result=workflow.advance(store,cid,fixed,companion)
        expect("Repaired caption reuses identical master",result["action"]=="READY" and result["mp4_sha256"]==partial["mp4_sha256"]
               and len(result["drafts"])==1 and result["drafts"][0]["platform"]=="facebook_page")
        expect("Original feedback resolved by checked repair",not autocheck.feedback(store,cid,"AutoContent",rid))
        store.close()
        store=Store(root)
        again=workflow.advance(store,cid,fixed,companion)
        expect("Restart resumes same handoff",again["drafts"]==result["drafts"])
        calendar=root/"companion"/cid/"autopost-drafts.json"
        expect("Three unique native rows after retry",len(load_json(calendar)["posts"])==3)
        recorded=store.db.execute("SELECT count(*) FROM review").fetchone()[0]
        expect("No synthetic human approval",recorded==0)
        folder=store.folder(cid,fixed)
        art=folder/"thumbnail.jpg"
        saved=folder/"thumbnail.harness-original"
        art.replace(saved)
        try:
            art.write_bytes(b"broken harness fixture")
            bad=autocheck.evaluate(store,cid,fixed)
            expect("Changed shared file revokes release",bad["decision"]=="REWORK" and any(
                f["rule"]=="package.integrity" for f in bad["feedback"]))
        finally:
            saved.replace(art)
        expect("Restored exact bytes can qualify again",autocheck.evaluate(store,cid,fixed)["decision"]=="PASS")
        output=workflow.advance(store,cid,fixed,companion)
        key=output["drafts"][0]["key"]
        probe="""const [src,key,file]=process.argv.slice(1);const m=await import(src);
try { await m.recordPostingStatus(key,'submitting','fixture',null,file);process.exitCode=1 }
catch(e){console.log(e.message);if(!e.message.includes('Bộ thử'))process.exitCode=2}"""
        native=subprocess.run(["node","--input-type=module","-e",probe,(Path(companion).resolve()/"src/posting-calendar.mjs").as_uri(),
                               key,str(calendar)],capture_output=True,encoding="utf-8",timeout=30)
        expect("Native submit refuses a test receipt",native.returncode==0)
        row={"creative_id":"written-test","format":"text","source_ids":["harness-rate"],
             "title":brief["angles"][0]["hook"],"post_copy":{"facebook_page":claim},"destinations":[dest]}
        text_id=publications.create(store,cid,row,root)
        text_flow=workflow.advance(store,cid,text_id,companion)
        expect("Written post passes applicable hooks",text_flow["action"]=="READY"
               and any(s["name"]=="THC AutoEdit" and s["evidence"]=="NOT_APPLICABLE" for s in text_flow["stages"]))
        image_id=publications.create(store,cid,{**row,"format":"image","creative_id":"design-test"},root)
        duplicate=workflow.advance(store,cid,image_id,companion)
        expect("Native duplicate returns actionable AutoPost feedback",duplicate["action"]=="REWORK"
               and any(f["rule"]=="calendar.handoff" and f["destination"]==dest for f in autocheck.feedback(store,cid,"AutoPost",image_id)))
        art_row={**row,"format":"image","creative_id":"design-test","source_ids":["example"],
                 "post_copy":{"facebook_page":next(s["claim"] for s in brief["sources"] if s["id"]=="example")}}
        image_id=publications.create(store,cid,art_row,root)
        image_flow=workflow.advance(store,cid,image_id,companion)
        expect("Rendered graphic matches the sourced design",image_flow["action"]=="READY")
        from .dashboard import dashboard
        counts=measurement.report(store,cid)["counts"]
        expect("One original video, two written/image pieces, zero live posts",counts["original_videos"]==1 and
               counts["original_posts"]==2 and counts["public_confirmations"]==0)
        rules=autocheck_eval.replay()
        expect("Every labeled rule case passes",rules["passed"])
        samples={key:{"caption":source,"title":"Ví dụ có nguồn"} for key,_,source in autocheck_eval.SKILL_TASKS}
        old=deepcopy(samples)
        old["facebook-rate"]["caption"]=old["facebook-rate"]["caption"].replace("4%","14%")
        baseline=root/"baseline-capture.json"
        candidate=root/"candidate-capture.json"
        atomic_json(baseline,{"skill_version":"fixture-v1","outputs":old})
        atomic_json(candidate,{"skill_version":"fixture-v2","outputs":samples})
        climb=autocheck_eval.compare_skills(baseline,candidate)
        expect("Candidate improves without regression on four fixed captures",climb["recommendation"]=="ELIGIBLE_FOR_PILOT"
               and autocheck_eval.compare_skills(candidate,baseline)["recommendation"]=="KEEP_BASELINE")
        atomic_json(root/"hill-climb.json",climb)
        from .team_eval import compare
        suite={"team":"AutoContent","cases":{
            "corrected":{"expected":"PASS","split":"development","destination":dest},
            "bad-figure":{"expected":"REWORK","split":"holdout","destination":dest,"rules":["copy.figure"]},
            "written":{"expected":"PASS","split":"holdout","destination":dest}}}
        suite_path=root/"team-suite.json"
        atomic_json(suite_path,suite)
        old_path=root/"team-baseline.json"
        new_path=root/"team-candidate.json"
        for path,label,selected in ((old_path,"fixture-v1",rid),(new_path,"fixture-v2",fixed)):
            versions={"corrected":selected,"bad-figure":rid,"written":text_id}
            atomic_json(path,{"skill_version":label,"outputs":{k:{"workspace":".","campaign":cid,"version":v} for k,v in versions.items()}})
        actual=compare("AutoContent",suite_path,old_path,new_path)
        expect("Per-team harness regrades actual artifacts and a held-out bad caption",
               actual["recommendation"]=="ELIGIBLE_FOR_PILOT" and not actual["regressions"])
        atomic_json(root/"team-hill-climb.json",actual)
        from .calendar_binding import bind
        # Exercise the production guard on an empty local calendar. No provider or worker is involved.
        policy_calendar=root/"private-calendar.json"
        atomic_json(policy_calendar,{"posts":[],"accounts":[]})
        bound=planning.register(store,{**brief,"kind":"CAMPAIGN_BRIEF","id":"routing-policy-fixture"})
        bind(store,bound,policy_calendar,apply=True)
        item=publications.create(store,bound,row,root)
        sample=workflow.advance(store,bound,item,companion)
        expect("Bound calendar accepts an eligible campaign without an operator review",sample["action"]=="READY")
        check="""import fs from 'node:fs/promises';
const [src,file]=process.argv.slice(1);const api=await import(src);
const post=JSON.parse(await fs.readFile(file)).posts[0];const target=post.targets[0];
target.publishAt=new Date(Date.now()+60000).toISOString();
await api.verifyAutoCheck(post,file,target,true);
for(const variation of ['legacy','changed']){
  const p=structuredClone(post);
  if(variation==='legacy'){p.id='manual-entry';delete p.autoCheck}else p.targets[0].caption+=' changed';
  try{await api.verifyAutoCheck(p,file,p.targets[0],true);process.exit(1)}catch(e){if(!e.message.startsWith('AutoCheck:'))throw e}
}"""
        probe=subprocess.run(["node","--input-type=module","-e",check,(Path(companion).resolve()/"src/automarketing-gate.mjs").as_uri(),
                              str(policy_calendar)],capture_output=True,encoding="utf-8",timeout=30)
        expect("Bound pre-submit gate accepts exact artifacts, rejects a missing receipt or changed caption",probe.returncode==0)
        from .reconciliation import campaign_rows
        staged = load_json(policy_calendar)
        target = staged["posts"][0]["targets"][0]
        target.update(status="scheduled", history=[{"status":"scheduled","url":"https://business.facebook.com/latest/content_calendar/",
                                                     "recordedAt":"2026-11-25T08:00:00Z"}])
        atomic_json(policy_calendar, staged)
        scheduled = measurement.report(store, bound)["counts"]
        expect("A native schedule updates the report and does not certify publication",
               scheduled["native_scheduled"] == 1 and scheduled["public_confirmations"] == 0
               and scheduled["posting_batches"] == 1 and scheduled["destination_rows"] == 1)
        target.update(status="published", history=[{"status":"published","url":"https://business.facebook.com/latest/content_calendar/"}])
        atomic_json(policy_calendar, staged)
        expect("A journal claim with a planner URL still needs platform verification",
               campaign_rows(store, bound)[0]["status"] == "REPORTED_PUBLISHED" and measurement.report(store, bound)["counts"]["public_confirmations"] == 0)
        scene = brief["scenes"][1]
        bad_scene = planning.plan(store,cid,changes={"scene":scene["id"],"set":{"line":"Tỷ lệ là −94%."}},base_version=rid)
        stopped = workflow.advance(store,cid,bad_scene,companion)
        expect("An unsupported figure in the shared video holds all destinations before rendering",
               stopped["action"]=="REWORK" and not stopped["drafts"] and
               any(f["rule"]=="source.figure" and scene["id"] in f["location"] for f in stopped["feedback"]))
        restore={"scene":scene["id"],"set":{"line":scene["line"]}}
        fixed_scene=planning.plan(store,cid,changes=restore,base_version=bad_scene)
        expect("Repeated scene repair returns the same version",fixed_scene==planning.plan(store,cid,changes=restore,base_version=bad_scene))
        companions.prepare_editorial(store,cid,fixed_scene,companion)
        from .production import render
        render(store,cid,fixed_scene)
        autocheck.local_handoffs(store,cid,fixed_scene)
        checked_scene = autocheck.evaluate(store,cid,fixed_scene)
        expect("A checked scene repair closes the shared issue and retains outstanding channel issues",
               checked_scene["decision"]=="PARTIAL" and not autocheck.feedback(store,cid,"AutoResearch",bad_scene)
               and any(f.get("destination")==dest for f in autocheck.feedback(store,cid,"AutoContent",fixed_scene)))
        final_copy = repair.revise_copy(store, cid, fixed_scene, dest, claim)
        companions.prepare_editorial(store, cid, final_copy, companion)
        autocheck.local_handoffs(store, cid, final_copy)
        checked_copy = autocheck.evaluate(store, cid, final_copy)
        expect("A channel repair after a scene repair closes the correct parent's ticket",
               checked_copy["decision"] == "PASS" and checked_copy["asset_sha256"] == checked_scene["asset_sha256"]
               and not autocheck.feedback(store, cid, "AutoContent", fixed_scene))
        # Use the shipping CLI, a separate campaign and its own native draft calendar.
        scene_brief = deepcopy(brief)
        scene_brief["id"] = "qtc-scene-correction"
        scene_cid = planning.register(store, scene_brief)
        seed = planning.plan(store, scene_cid)
        wrong = planning.plan(store, scene_cid, changes={"scene":scene_brief["scenes"][0]["id"],
                              "set":{"line":claim.replace("4%", "14%")}}, base_version=seed)
        command = [sys.executable, "-X", "utf8", "-B", str(Path(__file__).resolve().parents[1]/"cli.py"),
                   "automarketing", "--workspace", str(root), "workflow", "--campaign", scene_cid,
                   "--version", wrong, "--companion", str(Path(companion).resolve())]
        def run_cli():
            cli = subprocess.run(command, capture_output=True, encoding="utf-8", timeout=240)
            if cli.returncode:
                raise ValueError("Acceptance CLI failed: " + cli.stderr[-1200:])
            return json.loads(cli.stdout)["workflow"]
        cli_flow = run_cli()
        expect("CLI repairs a sourced scene before rendering, then fixes only the Facebook caption",
               cli_flow["action"] == "READY" and len(cli_flow["drafts"]) == 3 and not cli_flow["feedback"]
               and {f["rule"] for f in cli_flow["repairs"]} == {"source.figure", "copy.figure"}
               and not (store.folder(scene_cid,wrong)/"video.mp4").exists())
        expect("Campaign summary matches the final receipt for each account",
               all(s["evidence"] == "PASS" for s in cli_flow["stages"])
               and all(v["decision"] == "PASS" and v["fingerprint"] == autocheck.latest(store, scene_cid, v["version"])["fingerprint"]
                       for v in cli_flow["checks_by_destination"].values()))
        replayed = run_cli()
        expect("A second CLI process neither renders a second master nor adds a row",
               replayed["versions_by_destination"] == cli_flow["versions_by_destination"]
               and len(remediation.history(store,scene_cid)) == 2
               and store.db.execute("SELECT COUNT(*) FROM event WHERE campaign=? AND kind='render.completed'",
                                    (scene_cid,)).fetchone()[0] == 1
               and len(load_json(root/"companion"/scene_cid/"autopost-drafts.json")["posts"]) == 3)
        page = dashboard(store, scene_cid).read_text(encoding="utf-8")
        expect("Dashboard shows resolved tickets, links to corrected versions, and all three isolated accounts",
               "Đã sửa ở phiên bản sau" in page and "Lịch AutoPost dùng để thử" in page
               and all(f'href="#{e["version"]}"' in page for e in cli_flow["repairs"])
               and all(d in page for d in cli_flow["checks_by_destination"])
               and not load_json(store.folder(scene_cid)/"report.json")["open_feedback"])
        atomic_json(root/"automatic-repairs.json", cli_flow)
        # A veto on a parent must also reach its already queued automatic child.
        from .distribution import review
        original = store.release(cid, rid)
        review(store,cid,rid,original["sha"],original["manifest_sha"],"harness","CHANGES_REQUESTED","Stop the parent release.")
        blocked = workflow.advance(store, cid, fixed, companion)
        expect("A parent hold interrupts an automatic child", blocked["action"] == "REVISE")
        veto_probe = """import fs from 'node:fs/promises';
const [src,file,version]=process.argv.slice(1);const api=await import(src);
const post=JSON.parse(await fs.readFile(file)).posts.find(p=>p.autoCheck?.version===version);
try{await api.verifyAutoCheck(post,file,post.targets[0],true);process.exitCode=1}
catch(e){if(!e.message.includes('yêu cầu chỉnh sửa'))throw e}"""
        verify = subprocess.run(["node","--input-type=module","-e",veto_probe,
                                (Path(companion).resolve()/"src/automarketing-gate.mjs").as_uri(),str(calendar),fixed],
                               capture_output=True,encoding="utf-8",timeout=30)
        expect("Native AutoPost also refuses the previously eligible descendant at dispatch", verify.returncode == 0)
        news = check_news_workflow(store,brief,companion,root,expect)
        experiment = check_experiment_workflow(store, brief_path, companion, expect)
        output={"news":news,"experiment":experiment,"automatic_repairs":"automatic-repairs.json","result":"PASS","checks":checks,"rule_cases":rules["baseline"]["cases"],"campaign":cid,"version":rid,
                "returned_scene":bad_scene, "repaired_scene":fixed_scene, "native_observation":scheduled,
                "initial":receipt["decision"],"returned_to_team":inbox,"corrected_version":fixed,"mp4_sha256":result["mp4_sha256"],
                "video":str(store.folder(cid,rid)/"video.mp4"),"calendar":str(calendar),"dashboard":str(dashboard(store,cid)),
                "public_posts":measurement.report(store,cid)["counts"]["public_confirmations"]}
        atomic_json(root/"acceptance.json",output)
        return root/"acceptance.json"
    finally:
        store.close()


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--brief",type=Path,required=True)
    p.add_argument("--companion",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    print(run(a.brief,a.companion,a.output))
