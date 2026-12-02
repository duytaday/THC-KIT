"""Review the sealed deliverable, record team feedback and bind each eligible destination."""
from . import editing_quality
from datetime import date
from functools import lru_cache
import hashlib
import json
import math
import re
from pathlib import Path
import subprocess

from creator_editor import caption_cues
from engine import media
from . import autocheck_rules as rules
from .production import validate_package
from .store import atomic_json, digest, json_text, load_json, utc

TEAMS = rules.TEAMS
RULESET = rules.RULESET
issue = rules.issue


def latest(store, cid, rid):
    row = store.db.execute("SELECT report FROM autocheck_run WHERE campaign=? AND release=? ORDER BY id DESC LIMIT 1",
                           (cid,rid)).fetchone()
    return json.loads(row[0]) if row else None


def media_rights(brief, spec, sha):
    entry = next((x for x in brief.get("media_rights",[]) if x.get("id") == spec.get("rights_id")
                  and x.get("sha256") == sha), {})
    until = entry.get("until")
    if entry.get("basis") in {"owned","licensed"} and rules.text_key(entry.get("evidence")):
        try:
            if not until or date.fromisoformat(until) >= date.today():
                return [{**issue("AutoDownload","asset.rights_scope",dest,spec.get("rights_id"),
                    "Bổ sung quyền phát cho tài khoản này hoặc chọn tư liệu khác.","Giấy phép bao phủ đúng đích đăng."),
                    "destination":dest} for dest in spec["destinations"] if dest not in (entry.get("destinations") or [])]
        except (TypeError,ValueError):
            pass
    return [issue("AutoDownload","asset.rights",spec.get("image_name","video.mp4"),spec.get("rights_id"),
                  "Gắn chứng từ quyền sử dụng cho đúng SHA và đích đăng trong hồ sơ chiến dịch.",
                  "Asset có quyền còn hiệu lực cho các kênh đã chọn.")]


def frame_spread(path, at=0):
    seek=["-ss",str(at)] if at else []
    cmd=["ffmpeg","-v","error","-nostdin",*seek,"-i",str(path),"-map","0:v:0",
         "-frames:v","1","-vf","scale=72:72,format=gray","-f","rawvideo","pipe:1"]
    run=subprocess.run(cmd,capture_output=True,timeout=40,**media.launch_options())
    if run.returncode or len(run.stdout)!=72*72:
        return None
    pixels=sorted(run.stdout)
    return pixels[-len(pixels)//100] - pixels[len(pixels)//100]


@lru_cache(maxsize=12)
def sampled_video(path, verified_sha, times):
    # validate_package recomputes the file hash before this cache is consulted.
    findings=[]
    for at in times:
        findings.extend(rules.image_signal(frame_spread(path,at),f"{at:g}s","THC AutoEdit"))
    try:
        peak=media.loudness(path,allow_silent=True).get("input_tp")
    except ValueError:
        peak=None
    findings.extend(rules.audio_signal(peak))
    return findings


def reference_matches(path, sample, bounds, duration):
    """Compare a reference region collected independently against decoded output pixels."""
    if not isinstance(sample,dict):
        return False
    at, roi, expected = sample.get("at"),sample.get("roi"),sample.get("rgb_sha256")
    if (type(at) not in (int,float) or not math.isfinite(at) or not 0<=at<duration
            or not isinstance(roi,list) or len(roi)!=4 or any(type(v) is not int for v in roi)
            or not isinstance(expected,str) or not re.fullmatch(r"[a-f0-9]{64}",expected)):
        return False
    x,y,width,height=roi
    if (x<0 or y<0 or min(width,height)<8 or x+width>bounds[0] or y+height>bounds[1]):
        return False
    seek=["-ss",str(at)] if at else []
    vf=f"crop={width}:{height}:{x}:{y},scale=72:72,format=rgb24"
    run=subprocess.run(["ffmpeg","-v","error","-nostdin",*seek,"-i",str(path),"-frames:v","1","-vf",vf,
                        "-f","rawvideo","pipe:1"],capture_output=True,timeout=40,**media.launch_options())
    return (run.returncode==0 and len(run.stdout)==72*72*3 and max(run.stdout)-min(run.stdout)>=12
            and hashlib.sha256(run.stdout).hexdigest()==expected)


def verified_visual(brief,spec,media_sha):
    return next((v for v in brief.get("visual_evidence",[]) if isinstance(v,dict) and v.get("id")
                 and v["id"]==spec.get("visual_evidence_id") and v.get("asset_sha256")==media_sha
                 and rules.text_key(v.get("reference"))),{})


def demo_matches(bundle,cue,path,dims,duration):
    if not dims:
        return False
    item=next((i for i in bundle.get("cues",[]) if isinstance(i,dict) and i.get("start")==cue["start"]
               and rules.text_key(i.get("claim"))==rules.text_key(cue["text"])),{})
    samples=[item.get(k) for k in ("control","action","result")]
    if not all(isinstance(s,dict) and type(s.get("at")) in (int,float) and isinstance(s.get("rgb_sha256"),str) for s in samples):
        return False
    times=[s["at"] for s in samples]
    return (cue["start"]<=times[0]<times[1]<times[2]<=cue["end"] and len({s["rgb_sha256"] for s in samples})==3
            and all(reference_matches(path,s,dims,duration) for s in samples))


def image_checks(path, expected=None):
    try:
        stream = media.stream(path,"video")
        dims = stream["width"],stream["height"]
        if min(dims) <= 0 or expected and dims != expected:
            raise ValueError("Kích thước ảnh " + str(dims))
        return rules.image_signal(frame_spread(path),path.name)
    except (OSError,ValueError) as exc:
        return [issue("AutoDesign","image.decode",path.name,str(exc),"Xuất lại ảnh đúng kích thước và kiểm tra tệp.",
                      "Ảnh giải mã được, đúng kích thước của gói.")]


def video_checks(folder, spec, manifest, brief):
    findings = []
    findings.extend(editing_quality.campaign_findings(folder, spec))
    qa = load_json(folder/"qa.json")
    native = spec["recipe"] == "thc-existing-master"
    proof = qa if native else qa.get("technical", {})
    duration = manifest["duration"]
    if (proof.get("full_decode") is not True or proof.get("video_sha256",proof.get("sha256")) != manifest["video_sha256"]
            or abs(proof.get("seconds",proof.get("video_s",-1))-duration) > .055):
        findings.append(issue("THC AutoEdit","master.decode","video.mp4",proof.get("full_decode"),
            "Giải mã toàn bộ MP4 và ghi QA cho đúng SHA.", "Có biên nhận giải mã đủ hình và tiếng của MP4 này."))
    try:
        video = media.stream(folder/"video.mp4","video")
        audio = media.stream(folder/"video.mp4","audio")
        dims = video["width"],video["height"]
        if (dims not in {(1080,1920),(1920,1080)} or video["codec_name"] != "h264" or audio["codec_name"] != "aac"
                or abs(media.duration(video)-duration) > .1 or abs(media.duration(audio)-duration) > .1):
            raise ValueError("Sai định dạng hoặc lệch thời lượng.")
    except (ValueError,OSError) as exc:
        dims = None
        findings.append(issue("THC AutoEdit","master.format","video.mp4",str(exc),
            "Xuất lại MP4 với hình và tiếng đồng bộ.", "MP4 H.264/AAC dọc hoặc ngang, thời lượng đúng."))
    if dims:
        scenes = spec["scenes"]
        if native and len(scenes)>12:
            scenes = [scenes[round(i*(len(scenes)-1)/11)] for i in range(12)]
        times=tuple(round((s["start"]+s["end"])/2,3) for s in scenes)
        findings.extend(sampled_video(folder/"video.mp4",manifest["video_sha256"],times))
    limits = brief["targets"].get("video_seconds")
    if limits and not limits[0]-.055 <= duration <= limits[1]+.055:
        findings.append(issue("AutoVideo","duration.brief","video.mp4",duration,
            "Điều chỉnh nhịp hoặc độ dài theo brief.", f"Thời lượng trong khoảng {limits[0]}–{limits[1]} giây."))
    script = (folder/"captions.srt").read_text(encoding="utf-8-sig")
    cues = caption_cues(script)
    if len(cues) != script.count("-->"):
        findings.append(issue("THC AutoEdit","captions.parse","captions.srt",len(cues),
            "Sửa cue SRT lỗi.", "Mọi dòng thời gian phải đọc được."))
    findings.extend(rules.caption_checks(cues,spec["scenes"],duration))
    findings.extend(image_checks(folder/"thumbnail.jpg",dims))
    if native:
        findings.extend(media_rights(brief,spec,manifest["video_sha256"]))
        # A native package may have imported captions but no independent evidence of its words.
        supported = {rules.text_key(s["claim"]) for s in brief["sources"] if s["id"] in spec.get("source_ids",[]) and rules.supported_source(s)}
        visual=verified_visual(brief,spec,manifest["video_sha256"])
        for cue in cues:
            words = rules.text_key(cue["text"])
            if (any(term in words for term in ("bấm ","nhấn ","đã lưu","click ","changes saved"))
                    and not demo_matches(visual,cue,folder/"video.mp4",dims,duration)):
                findings.append(issue("AutoVideo","native.demo_evidence",f'{cue["start"]:g}s',cue["text"],
                    "Chuyển cảnh cần chứng minh thao tác sang bộ kiểm demo có mốc điều khiển, cú bấm và kết quả.",
                    "Đủ bằng chứng trực quan cho thao tác trong master."))
            if words not in supported:
                findings.append(issue("AutoContent","native.transcript",f'{cue["start"]:g}s',cue["text"],
                    "Đối chiếu câu với nội dung nguồn của tập và bổ sung bằng chứng cho câu này.",
                    "Câu trong master nhập vào khớp nội dung có nguồn."))
        if qa.get("source_verdict") in {"CHANGES_REQUESTED","NEEDS_PICKUP","REJECTED","BLOCKED"}:
            findings.append(issue("THC AutoEdit","master.veto","qa.json",qa["source_verdict"],
                "Sửa lỗi đã được ghi tại THC và chuyển revision mới.", "Bản nguồn đã xử lý lỗi."))
    for pickup in manifest.get("pickups", []):
        findings.append(issue("AutoVideo","scene.pickup",str(pickup.get("scene","video")),pickup.get("needs"),
            "Bổ sung tư liệu hoặc sửa cảnh đã đánh dấu.", "Bản dựng hết cảnh chờ tư liệu."))
    return findings


def inspect(store, cid, rid):
    row = store.release(cid,rid)
    spec = json.loads(row["spec"])
    brief = store.campaign(cid)
    folder = store.folder(cid,rid)
    kind = spec.get("format","video")
    findings = rules.scene_checks(spec,brief)
    sources = [s for s in brief["sources"] if s["id"] in
               (spec.get("source_ids") or {ref for scene in spec["scenes"] for ref in scene.get("sources",[])})]
    news = spec.get("market_news")
    if news is not None:
        findings.extend(rules.news_checks(news, sources, kind))
    files = {}
    evidence_files = {}
    prepared = {}
    try:
        if not row["sha"]:
            raise ValueError("Phiên bản chưa có sản phẩm.")
        manifest = validate_package(folder,row)
        files = manifest["files"]
        required = {"post-copy.json","storyboard.json"}
        if kind == "video":
            required |= {"video.mp4","captions.srt","qa.json","thumbnail.jpg"}
        elif kind == "image":
            required |= {"post.txt",spec["image_name"]}
        else:
            required.add("post.txt")
        if (not required <= set(files) or load_json(folder/"storyboard.json") != spec
                or load_json(folder/"post-copy.json") != spec["post_copy"]):
            raise ValueError("Thiếu tệp bàn giao hoặc nội dung khác bản đã chốt.")
        evidence_files["package.json"] = media.sha(folder/"package.json")
        if kind == "video":
            findings.extend(video_checks(folder,spec,manifest,brief))
        elif kind == "image":
            findings.extend(image_checks(folder/spec["image_name"]))
            if spec.get("layout") == "source-card-v1":
                import tempfile
                from .publications import render_card
                if len(spec["angle"]["hook"])>80 or len(next(iter(spec["post_copy"].values())))>125:
                    findings.append(issue("AutoDesign","design.fit","design.jpg",None,
                        "Rút ngắn tiêu đề hoặc nội dung trên thẻ.","Tiêu đề tối đa 80 ký tự, phần chữ trên ảnh tối đa 125 ký tự."))
                with tempfile.TemporaryDirectory() as tmp:
                    render_card(spec,Path(tmp))
                    if media.sha(Path(tmp)/spec["image_name"])!=files[spec["image_name"]]:
                        findings.append(issue("AutoDesign","design.text_match",spec["image_name"],None,
                            "Dựng lại thẻ từ tiêu đề và nội dung đã chốt.","Ảnh xuất khớp thẻ có nguồn."))
            else:
                findings.extend(media_rights(brief,spec,files[spec["image_name"]]))
                evidence=verified_visual(brief,spec,files[spec["image_name"]])
                expected_text=next(iter(spec["post_copy"].values()))
                if (rules.text_key(evidence.get("title"))!=rules.text_key(spec["angle"]["hook"])
                        or rules.text_key(evidence.get("copy"))!=rules.text_key(expected_text)
                        or evidence.get("reference_image_sha256")!=files[spec["image_name"]]):
                    findings.append(issue("AutoDesign","design.unverified",spec["image_name"],None,
                        "Dùng thẻ dựng từ nội dung có nguồn hoặc đăng ký ảnh tham chiếu cùng tiêu đề và nội dung.",
                        "Toàn bộ ảnh xuất khớp bản tham chiếu độc lập đã đối chiếu với lời đăng."))
    except (OSError,ValueError,KeyError,TypeError,subprocess.TimeoutExpired) as exc:
        findings.append(issue("THC AutoEdit" if kind == "video" else "AutoDesign" if kind == "image" else "AutoContent",
            "package.integrity","package.json",str(exc),"Khôi phục các tệp đúng SHA hoặc xuất một revision mới.",
            "Bộ bàn giao đầy đủ và khớp phiên bản đã ghi."))
    try:
        editorial_path = folder/"autocontent.json"
        editorial = load_json(editorial_path)
        saved = store.db.execute("SELECT payload FROM event WHERE campaign=? AND kind='content.prepared' AND json_extract(payload,'$.release')=? ORDER BY seq DESC LIMIT 1",(cid,rid)).fetchone()
        if not saved or digest(editorial) != json.loads(saved[0])["editorial_sha"]:
            raise ValueError("Bản nội dung theo kênh chưa được ghim hoặc đã đổi.")
        prepared = editorial["variants"][0]["editorial"]
        if not isinstance(prepared,dict):
            raise ValueError("Thiếu nội dung theo kênh.")
        evidence_files["autocontent.json"] = media.sha(editorial_path)
    except (OSError,ValueError,KeyError,IndexError,TypeError) as exc:
        findings.append(issue("AutoContent","copy.integrity","autocontent.json",str(exc),
            "Chạy AutoContent cho đúng revision.", "Nội dung theo kênh khớp phiếu bàn giao."))
    held = store.held_version(cid, rid)
    if held:
        findings.append(issue("AutoContent","release.hold",held,"CHANGES_REQUESTED",
            "Xử lý yêu cầu dừng và xuất bản sửa.", "Phiên bản đang được phép bàn giao."))
    shared = [f for f in findings if not f.get("destination")]
    restricted = {f["destination"] for f in findings if f.get("destination")}
    deliveries = {}
    for dest in spec["destinations"]:
        platform = dest.partition(":")[0]
        entry = prepared.get(platform) or {}
        local = rules.channel_checks(dest,entry,brief["post_copy"].get(platform),sources,brief["destinations"],kind, news is not None)
        needs_title = platform == "youtube" or news is not None and platform == "tiktok"
        if needs_title and entry.get("title") and rules.text_key(entry["title"]) != rules.text_key(spec["angle"]["hook"]):
            local.append(issue("AutoContent","copy.title_match",dest,entry["title"],"Sửa tiêu đề về đúng nội dung đã chốt.",
                               "Tiêu đề của kênh khớp phiên bản."))
        for f in local:
            f["destination"] = dest
        findings.extend(local)
        deliveries[dest] = {"decision":"REWORK" if shared or local or dest in restricted else "PASS",
            "caption":entry.get("caption"),"title":entry.get("title") if needs_title else None}
    passed = [d for d,v in deliveries.items() if v["decision"]=="PASS"]
    skipped = {}
    if kind != "video":
        skipped.update({"THC AutoEdit":"Định dạng này không có timeline hay bản phối.",
                        "AutoVideo":"Định dạng này không dùng cảnh video."})
    if kind == "text":
        skipped.update({"AutoDesign":"Bài đăng chỉ có chữ.","AutoDownload":"Bài đăng không dùng tư liệu ngoài."})
    checks = []
    for team in TEAMS:
        issues = [f for f in findings if f["team"]==team]
        checks.append({"team":team,"hooks":rules.HOOKS[team],"status":"REWORK" if issues else "NOT_APPLICABLE" if team in skipped else "PASS",
                       "reason":skipped.get(team),"failures":len(issues)})
    return {"campaign":cid,"version":rid,"format":kind,"asset_sha256":row["sha"],"manifest_sha":row["manifest_sha"],
            "ruleset":RULESET,"grader_sha256":digest([media.sha(Path(__file__)),media.sha(Path(rules.__file__)), *editing_quality.grader_hashes()]),
            "market_news":news,"scope":"campaign" if brief.get("kind")=="CAMPAIGN_BRIEF" else "test",
            "decision":"PASS" if len(passed)==len(deliveries) and passed else "PARTIAL" if passed else "REWORK",
            "files":{**files,**evidence_files},"teams":checks,"destinations":deliveries,"feedback":findings}


def local_handoffs(store,cid,rid):
    """Run every applicable tool's output hook before final marketing review."""
    with store.tx():
        report=inspect(store,cid,rid)
        checks={"version":rid,"grader":report["grader_sha256"],"asset":report["asset_sha256"],
                "files":report["files"],"teams":report["teams"],"destinations":report["destinations"],
                "feedback":report["feedback"]}
        path=store.folder(cid,rid)/"team-checks.json"
        if not path.is_file() or load_json(path)!=checks:
            atomic_json(path,checks)
            store.event(cid,"tools.checked",{"release":rid,"sha":digest(checks),"teams":report["teams"]})
    return checks


def evaluate(store,cid,rid):
    folder = store.folder(cid,rid)
    with store.tx():
        report = inspect(store,cid,rid)
        fingerprint = digest(report)
        old = latest(store,cid,rid)
        if old and old["fingerprint"] == fingerprint:
            report = old
        else:
            report.update(fingerprint=fingerprint,checked_at=utc())
            store.db.execute("INSERT INTO autocheck_run(campaign,release,fingerprint,report,at) VALUES(?,?,?,?,?)",
                             (cid,rid,fingerprint,json_text(report),report["checked_at"]))
            store.event(cid,"autocheck.decided",{"release":rid,"decision":report["decision"],"fingerprint":fingerprint,
                                                 "repairs":len(report["feedback"])})
        atomic_json(folder/"autocheck.json",report)
        route_feedback(store,cid)
    return report


def require_current(store,cid,rid,targets):
    """Called inside the handoff/dispatch transaction. Recheck the actual artifact and policy."""
    old = latest(store,cid,rid)
    current = inspect(store,cid,rid)
    if not old or old["fingerprint"] != digest(current):
        raise ValueError("AutoCheck thiếu quyết định hiện hành hoặc gói đã đổi. Chạy lại autocheck.")
    if not targets or any(current["destinations"].get(t,{}).get("decision")!="PASS" for t in targets):
        raise ValueError("AutoCheck yêu cầu sửa trước khi bàn giao cho đích đã chọn.")
    return old


def feedback(store,cid,team=None,rid=None):
    store.campaign(cid)
    rows=store.db.execute("SELECT id,spec FROM release WHERE campaign=? ORDER BY rowid DESC",(cid,)).fetchall()
    resolved=set()
    shared_resolved=set()
    result=[]
    for row in rows:
        version=row["id"]
        report=latest(store,cid,version)
        spec=json.loads(row["spec"])
        copy_parent = spec.get("repair_of")
        scene_parent = spec.get("scene_repair_of") if not copy_parent else None
        parent = copy_parent or scene_parent
        if report and parent:
            for dest,item in report["destinations"].items():
                if item["decision"]=="PASS" or (version,dest) in resolved:
                    resolved.add((parent,dest))
        if scene_parent and (version in shared_resolved or
                report and report.get("asset_sha256") and not any(not f.get("destination") for f in report["feedback"])):
            shared_resolved.add(parent)
        if rid is not None and rid!=version:
            continue
        if not report:
            path=store.folder(cid,version)/"preflight.json"
            report=load_json(path) if path.is_file() else {}
        issues=list(report.get("feedback",[]))
        path=store.folder(cid,version)/"autopost-receipt.json"
        if path.is_file():
            handoff=load_json(path)
            if handoff.get("fingerprint")==report.get("fingerprint"):
                issues.extend(handoff.get("handoff_feedback",[]))
        for f in issues:
            if (version in shared_resolved and not f.get("destination")) or (version,f.get("destination")) in resolved or team and f["team"]!=team:
                continue
            result.append({"version":version,"decision_id":report.get("fingerprint",digest(report)),**f})
    return result


def route_feedback(store,cid):
    issues=feedback(store,cid)
    inbox=store.folder(cid)/"feedback"
    for team in TEAMS:
        path=inbox/(team.replace(" ","-")+".json")
        items=[f for f in issues if f["team"]==team]
        payload={"campaign":cid,"team":team,"open":items}
        if not path.is_file() or load_json(path)!=payload:
            atomic_json(path,payload)
            store.event(cid,"team.inbox_updated",{"team":team,"open":len(items),"sha":digest(payload)})
