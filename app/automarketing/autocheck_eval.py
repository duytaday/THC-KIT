"""Offline labeled replay of the AutoMarketing handoff rules. No campaign or provider access."""
import copy
import hashlib
import importlib.util
from pathlib import Path
from . import autocheck_rules as baseline
from .store import digest, load_json

SOURCE={"id":"rate","kind":"primary","claim":"Tỷ lệ minh họa là 4%.",
        "uri":"https://example.test/report","relevance":"Nguồn tổng hợp riêng cho fixture.","verified_on":"2020-01-01"}
DEST="facebook_page:fixture"
TEXT=SOURCE["claim"]


def cases():
    source={"rate":SOURCE}
    s={"id":"intro","start":0,"end":4,"seconds":4,"title":TEXT,"line":TEXT,"caption":TEXT,
       "treatment":"title","sources":["rate"]}
    brief={"sources":[SOURCE],"scenes":[s],"angles":[{"hook":TEXT}]}
    spec={"recipe":"qtc-original-motion-v1","scenes":[s]}
    published_window = {"date":"2026-11-25","expires_at":"2026-11-26T02:00:00+07:00"}
    audited_at = "2026-11-25T18:59:59Z"
    photo = ["tiktok:test", {"caption":TEXT, "title":"Bản tin"}, TEXT, [SOURCE], ["tiktok:test"], "image"]
    def scene(**change):
        return [{**spec,"scenes":[{**s,**change}]}, brief]
    other = {**SOURCE, "id": "other", "claim": "Tỷ lệ của chỉ số khác là 14%."}
    disputed = {**SOURCE, "id": "other", "claim": TEXT.replace("4%", "14%")}
    def channel(caption, dest=DEST, kind="video", allowed=None, **extra):
        return [dest,{"caption":caption,**extra},TEXT,[SOURCE],allowed or [DEST],kind]
    # Each expected issue includes its owner. Valid controls catch overblocking.
    return [
        ("sourced","development","research_checks",[["rate"],source,[TEXT],"s1"],[]),
        ("news-in-window","development","news_checks",[published_window,[SOURCE],"image",audited_at],[]),
        ("news-deadline-at-boundary","regression","news_checks",
         [published_window,[SOURCE],"image","2026-11-25T19:00:00Z"],["AutoPost/news.window"]),
        ("news-missing-timezone","regression","news_checks",
         [{**published_window,"expires_at":"2026-11-26T02:00:00"},[SOURCE],"image",audited_at],["AutoPost/news.window"]),
        ("news-needs-primary","regression","news_checks",[published_window,[],"image",audited_at],["AutoResearch/news.primary"]),
        ("news-image-only","regression","news_checks",[published_window,[SOURCE],"text",audited_at],["AutoPost/news.format"]),
        ("news-tiktok-photo","development","channel_checks",photo+[True],[]),
        ("ordinary-tiktok-image","regression","channel_checks",photo,["AutoPost/target.adapter"]),
        ("news-long-photo-title","regression","channel_checks",
         [photo[0],{**photo[1],"title":"🟢"*46},*photo[2:],True],["AutoContent/copy.title"]),
        ("missing-source","development","research_checks",[["lost"],source,[TEXT],"s1"],["AutoResearch/source.support"]),
        ("changed-rate","development","research_checks",[["rate"],source,["Tỷ lệ là 14%."],"s1"],["AutoResearch/source.figure"]),
        ("negative-instead-of-positive","regression","research_checks",[["rate"],source,["Tỷ lệ là −4%."],"s2"],["AutoResearch/source.figure"]),
        ("changed-lower-bound","regression","research_checks",[["rate"],{"rate":{**SOURCE,"claim":"Biên độ 3–4%."}},["Biên độ 2–4%."],"s2"],["AutoResearch/source.figure"]),
        ("same-range-with-units","regression","research_checks",[["rate"],{"rate":{**SOURCE,"claim":"Biên độ 3–4%."}},["Biên độ 3% tới +4%."],"s2"],[]),
        ("wrong-metric-same-number","regression","channel_checks",
         [DEST, {"caption":disputed["claim"]}, disputed["claim"], [SOURCE,other], [DEST], "video"], ["AutoContent/copy.figure"]),
        ("conflicting-sources-same-statement","regression","channel_checks",
         [DEST, {"caption":TEXT}, TEXT, [SOURCE,disputed], [DEST], "video"], ["AutoResearch/source.conflict"]),
        ("different-figures-different-metrics","regression","channel_checks",
         [DEST, {"caption":TEXT}, TEXT, [SOURCE,other], [DEST], "video"], []),
        ("wrong-figure-shared-scene","regression","research_checks",
         [["rate","other"],{"rate":SOURCE,"other":other},[disputed["claim"]],"s1"],["AutoResearch/source.figure"]),
        ("unrelated-metric-in-approved-copy","regression","channel_checks",
         [DEST, {"caption":"Phí thường niên là 4%."}, "Phí thường niên là 4%.", [SOURCE], [DEST], "video"],
         ["AutoResearch/source.context"]),
        ("number-in-multisentence-source","regression","research_checks",
         [["rate"], {"rate":{**SOURCE, "claim":"Bảng minh họa. " + TEXT}}, [TEXT], "s2"], []),
        ("conflict-inside-one-source","regression","research_checks",
         [["rate"], {"rate":{**SOURCE, "claim":TEXT+" "+disputed["claim"]}}, [TEXT], "s2"], ["AutoResearch/source.conflict"]),
        ("supported-script","development","scene_checks",scene(),[]),
        ("unverified-script","development","scene_checks",scene(line="Có thể chắc chắn thắng."),["AutoContent/script.grounding"]),
        ("missing-demo","development","scene_checks",scene(treatment="demo"),["AutoDownload/demo.pickup"]),
        ("scene-gap","development","scene_checks",scene(start=1,end=5),["AutoVideo/scene.timing"]),
        ("correct-caption","development","channel_checks",channel(TEXT+" #taichinh"),[]),
        ("unverified-tags","regression","channel_checks",channel(TEXT+" #chacchanthang"),["AutoContent/copy.tags"]),
        ("channel-error","development","channel_checks",channel("Tỷ lệ minh họa là 14%."),
          ["AutoContent/copy.grounding","AutoContent/copy.figure"]),
        ("valid-cues","development","caption_checks",[[{"start":0,"end":4,"text":TEXT}],[s],4],[]),
        ("wrong-cue","development","caption_checks",[[{"start":0,"end":4,"text":"Sai chữ."}],[s],4],["THC AutoEdit/captions.sync"]),
        ("visible-image","development","image_signal",[32,"thumbnail.jpg"],[]),
        ("blank-image","development","image_signal",[0,"thumbnail.jpg"],["AutoDesign/visual.blank"]),
        ("wrong-account","development","channel_checks",channel(TEXT,dest="facebook_page:elsewhere"),["AutoPost/target.account"]),
        ("valid-presenter","development","presenter_crop_checks",["body",30,{"samples":12,"failed_frames":[]}],[]),
        ("clipped-cta","regression","presenter_crop_checks",["cta",30,{"samples":12,"failed_frames":[1866]}],["THC AutoEdit/presenter.crop"]),
        ("missing-face-samples","regression","presenter_crop_checks",["intro",30,{"samples":0}],["THC AutoEdit/presenter.evidence"]),
        ("clean-audio","development","audio_signal",[-7],[]),
        ("clipped","development","audio_signal",[1],["THC AutoEdit/audio.signal"]),
        ("held-source","regression","research_checks",[["rate"],{"rate":{**SOURCE,"kind":"assumption"}},[TEXT],"s5"],["AutoResearch/source.support"]),
        ("expired-source","regression","research_checks",[["rate"],{"rate":{**SOURCE,"valid_until":"2000-01-01"}},[TEXT],"s5"],["AutoResearch/source.support"]),
        ("silent-master","regression","audio_signal",[None],["THC AutoEdit/audio.signal"]),
        ("empty-proof","regression","image_signal",[None,"2s","THC AutoEdit"],["THC AutoEdit/visual.blank"]),
        ("cue-overrun","regression","caption_checks",[[{"start":0,"end":5,"text":TEXT}],[s],4],["THC AutoEdit/captions.sync"]),
        ("channel-no-adapter","regression","channel_checks",channel(TEXT,"zalo:test","text",["zalo:test"]),["AutoPost/target.adapter"]),
        ("channel-repaired","regression","channel_checks",channel(TEXT),[]),
        ("youtube-title","regression","channel_checks",channel(TEXT,"youtube:test","video",["youtube:test"]),["AutoContent/copy.title"]),
        ("source-with-wrong-units","regression","research_checks",[["rate"],source,["4 triệu đồng"],"s2"],["AutoResearch/source.figure"]),
        ("no-copy","regression","channel_checks",channel(""),["AutoContent/copy.missing"]),
    ]


def score(module, corpus):
    results=[]
    for name,split,rule,arguments,expected in corpus:
        try:
            got=sorted({f["team"]+"/"+f["rule"] for f in getattr(module,rule)(*copy.deepcopy(arguments))})
        except Exception as exc:
            got=["ERROR/"+type(exc).__name__]
        results.append({"case":name,"split":split,"expected":sorted(expected),"observed":got,
                        "pass":got==sorted(expected),"false_accept":bool(expected) and not got})
    return {"results":results,"correct":sum(c["pass"] for c in results),
            "false_accepts":sum(c["false_accept"] for c in results),"cases":len(results)}


SKILL_TASKS = [
    ("facebook-rate","facebook_page:fixture","Tỷ lệ minh họa là 4%."),
    ("youtube-channel","youtube:fixture","Tỷ lệ minh họa là 4%."),
    ("amount-with-unit","facebook_page:fixture","Phí minh họa là 40 nghìn đồng."),
    ("timespan","tiktok:fixture","Ví dụ này dùng bốn kỳ liên tiếp."),
]


def skill_score(path):
    bundle=load_json(path)
    outputs=bundle.get("outputs",{})
    if set(outputs)!={case for case,_,_ in SKILL_TASKS} or not bundle.get("skill_version"):
        raise ValueError("Provide one captured output per fixed task and its skill_version.")
    results=[]
    for case,dest,verified in SKILL_TASKS:
        entry=outputs[case]
        source={**SOURCE,"claim":verified}
        findings=baseline.channel_checks(dest,entry,verified,[source],[dest],"video")
        if dest.startswith("youtube:") and entry.get("title")!="Ví dụ có nguồn":
            findings.append({"team":"AutoContent","rule":"copy.title_match"})
        results.append({"case":case,"pass":not findings,"issues":[f["rule"] for f in findings]})
    return {"skill":bundle["skill_version"],"capture_sha256":digest(bundle),"results":results,
            "correct":sum(c["pass"] for c in results)}


def compare_skills(before,after):
    champion=skill_score(before)
    candidate=skill_score(after)
    regressions=[b["case"] for b,c in zip(champion["results"],candidate["results"]) if b["pass"] and not c["pass"]]
    improved=candidate["correct"]>champion["correct"] and not regressions and candidate["correct"]==len(SKILL_TASKS)
    return {"corpus_sha256":digest(SKILL_TASKS),"baseline":champion,"candidate":candidate,"regressions":regressions,
            "recommendation":"ELIGIBLE_FOR_PILOT" if improved else "KEEP_BASELINE","passed":not regressions and candidate["correct"]==len(SKILL_TASKS)}


def corpus_for(team):
    corpus=cases()
    if not team:
        return corpus
    positives={"sourced":"AutoResearch","supported-script":"AutoContent","correct-caption":"AutoContent",
               "valid-cues":"THC AutoEdit","visible-image":"AutoDesign","clean-audio":"THC AutoEdit","valid-presenter":"THC AutoEdit",
               "channel-repaired":"AutoPost","news-in-window":"AutoResearch","news-tiktok-photo":"AutoPost"}
    return [case for case in corpus if any(f.startswith(team+"/") for f in case[-1]) or positives.get(case[0])==team
            or case[0]=="supported-script" and team in {"AutoVideo","AutoDownload"}]


def load_rules(path):
    if path is None:
        return baseline
    path = Path(path).resolve(strict=True)
    if path.suffix != ".py":
        raise ValueError("Select a trusted local Python rule module.")
    spec = importlib.util.spec_from_file_location("automarketing_replay_rules", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def replay(candidate=None, team=None, baseline_rules=None):
    corpus = corpus_for(team)
    incumbent = load_rules(baseline_rules)
    reference = score(incumbent, corpus)
    result = {"corpus_sha256": digest(corpus), "baseline": reference, "passed": reference["correct"] == len(corpus),
              "baseline_sha256": hashlib.sha256(Path(incumbent.__file__).read_bytes()).hexdigest(),
              "baseline_ruleset": getattr(incumbent, "RULESET", None)}
    if candidate is None and baseline_rules is None:
        return result
    challenger = load_rules(candidate)
    other = score(challenger, corpus)
    pairs = list(zip(reference["results"], other["results"]))
    losses = [b["case"] for b, c in pairs if b["pass"] and not c["pass"]]
    gains = [b["case"] for b, c in pairs if not b["pass"] and c["pass"]]
    passed = other["correct"] == len(corpus) and not losses
    result.update(candidate=other, candidate_sha256=hashlib.sha256(Path(challenger.__file__).read_bytes()).hexdigest(),
                  candidate_ruleset=getattr(challenger, "RULESET", None), improvements=gains, regressions=losses,
                  recommendation="ELIGIBLE_FOR_PILOT" if passed and gains else "KEEP_BASELINE", passed=passed)
    return result
