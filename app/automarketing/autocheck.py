"""Review the sealed deliverable, record team feedback and bind each eligible destination."""
from . import editing_quality
from datetime import date, datetime, timezone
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
from . import presenter_demo, presenter_listen
from .native import CTA_RECIPE, NATIVE_VIDEO_RECIPES, is_current_take, latest_rights
from .production import validate_package
from .store import atomic_json, digest, json_text, load_json, utc

TEAMS = rules.TEAMS
RULESET = rules.RULESET
issue = rules.issue


def latest(store, cid, rid):
    row = store.db.execute("SELECT report FROM autocheck_run WHERE campaign=? AND release=? ORDER BY id DESC LIMIT 1",
                           (cid,rid)).fetchone()
    return json.loads(row[0]) if row else None


def rights_are_current(store, cid, report, recipe):
    if recipe not in NATIVE_VIDEO_RECIPES:
        return True
    current = latest_rights(store, cid, report["asset_sha256"])
    if (current or {}).get("receipt") != report.get("rights_receipt"):
        return False
    return not current or not current["until"] or current["until"] >= datetime.now(timezone.utc).date().isoformat()


def media_rights(brief, spec, sha, receipt=None):
    entry = receipt if receipt is not None else next(
        (x for x in brief.get("media_rights",[]) if x.get("id") == spec.get("rights_id")
         and x.get("sha256") == sha), {})
    reference = entry.get("receipt", spec.get("rights_id"))
    until = entry.get("until")
    today = datetime.now(timezone.utc).date() if receipt else date.today()
    if entry.get("basis") in {"owned","licensed"} and rules.text_key(entry.get("evidence")):
        try:
            if not until or date.fromisoformat(until) >= today:
                return [{**issue("AutoDownload","asset.rights_scope",dest,reference,
                    "Bổ sung quyền phát cho tài khoản này hoặc chọn tư liệu khác.","Giấy phép bao phủ đúng đích đăng."),
                    "destination":dest} for dest in spec["destinations"] if dest not in (entry.get("destinations") or [])]
        except (TypeError,ValueError):
            pass
    return [issue("AutoDownload","asset.rights",spec.get("image_name","video.mp4"),reference,
                  "Gắn chứng từ quyền sử dụng cho đúng SHA và đích đăng.",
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


def presenter_binding(store, cid, spec, manifest):
    from . import presenters

    slot = spec["weekly_slot"]
    packet = presenters.script(store, cid, slot)
    source = spec["source"]
    approved = store.db.execute(
        "SELECT script_hash,receipt FROM presenter_delivery WHERE campaign=? AND slot=?",
        (cid, slot)).fetchone()
    if (not approved or not approved["receipt"] or digest(packet) != source["script_sha256"]
            or approved["script_hash"] != source["script_sha256"]
            or json.loads(approved["receipt"])["sha256"] != source["recording_sha256"]
            or manifest["files"]["captions.srt"] != source["captions"]):
        raise ValueError("Kịch bản, recording hoặc phụ đề khác biên nhận của suất quay.")
    binding = {"sha256": manifest["video_sha256"], "script_sha256": source["script_sha256"],
               "captions_sha256": source["captions"]}
    return binding, presenters.spoken_shots(packet)


def utterance_tokens(rows, field):
    return [(token, rows[first].get("start", rows[first].get("scene")))
            for token, first, _ in rules.narration_tokens(rows, field)]


def first_word_difference(expected, observed):
    from itertools import zip_longest

    for (before, scene), (after, at) in zip_longest(expected, observed, fillvalue=(None, None)):
        if before != after:
            return {"expected": rules.narration_text(before), "observed": rules.narration_text(after),
                    "scene": scene, "at": at}
    return None


def latest_presenter_audio(store, cid, binding):
    row = store.db.execute(
        "SELECT seq,payload FROM event WHERE campaign=? AND kind='presenter.audio_checked' "
        "AND json_extract(payload,'$.sha256')=? AND json_extract(payload,'$.script_sha256')=? "
        "AND json_extract(payload,'$.captions_sha256')=? ORDER BY seq DESC LIMIT 1",
        (cid, binding["sha256"], binding["script_sha256"], binding["captions_sha256"])).fetchone()
    return {**json.loads(row["payload"]), "receipt": row["seq"]} if row else None


def audio_evidence_file(store, cid, sha):
    if not re.fullmatch(r"[0-9a-f]{64}", sha):
        raise ValueError("Audio evidence has an invalid hash.")
    return store.folder(cid) / "narration" / (sha + ".json")


def read_audio_evidence(store, cid, audio):
    sha = audio["evidence_sha256"]
    try:
        content = audio_evidence_file(store, cid, sha).read_bytes()
        if hashlib.sha256(content).hexdigest() != sha:
            return None
        evidence = json.loads(content)
        if all(evidence[key] == audio[key] for key in ("sha256","script_sha256","captions_sha256")):
            return evidence
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def presenter_checks(store, cid, folder, spec, manifest, brief, *, bound=None, release=None):
    binding, shots = bound or presenter_binding(store, cid, spec, manifest)
    cues = caption_cues((folder/"captions.srt").read_text(encoding="utf-8-sig"))
    difference = first_word_difference(utterance_tokens(shots, "say"), utterance_tokens(cues, "text"))
    findings = []
    if difference:
        findings.append(issue("AutoContent","native.transcript",difference.get("scene") or "captions.srt",difference,
            "Sửa phần chữ ở cảnh này và xuất đúng kịch bản đã duyệt.",
            "Toàn bộ chữ theo đúng thứ tự câu đã duyệt, kể cả số liệu và phủ định."))
    sources = {s["id"]: s for s in brief["sources"]}
    for shot in shots:
        refs = shot["sources"] or spec.get("source_ids", [])
        findings.extend(rules.research_checks(refs, sources, [shot["say"]], shot["scene"]))
    audio = latest_presenter_audio(store, cid, binding)
    evidence_ok = (audio and audio.get("normalizer") == rules.NARRATION_RULE
                   and (file := audio_evidence_file(store, cid, audio["evidence_sha256"])).is_file()
                   and media.sha(file) == audio["evidence_sha256"])
    listening = (presenter_listen.latest(store,cid,release["id"],release["manifest_sha"],audio)
                 if evidence_ok and release and audio["verdict"] == "REWORK" else None)
    heard_match = listening and listening["format"] == presenter_listen.FORMAT and listening["verdict"] == "MATCH"
    if not evidence_ok or (audio["verdict"] != "MATCH" and not heard_match):
        observed = audio["observation"] if evidence_ok else "Chưa có đối chiếu lời trực tiếp từ MP4."
        fix = "Chạy presenter-audio-check. Dùng presenter-listen để lưu kết quả nghe khi có chỗ lệch."
        if evidence_ok and audio.get("listening_review"):
            observed = {"first_difference": observed, **audio["listening_review"],
                        "evidence_sha256": audio["evidence_sha256"]}
            if listening:
                observed["confirmed_differences"] = [item for item in listening["decisions"].values()
                                                     if item["result"] == "DIFFERS_FROM_SCRIPT"]
                observed["review_status"] = listening["verdict"]
                if listening["verdict"] == "REWORK":
                    fix = "Dùng presenter-pickup để lấy phiếu thu lại lời, rồi nhận take mới bằng presenter-receive."
        finding = issue("THC AutoEdit","native.audio_review","video.mp4",observed,fix,
                        "Có bằng chứng lời thoại khớp kịch bản trên đúng MP4.")
        if listening and listening["verdict"] == "REWORK":
            evidence = read_audio_evidence(store, cid, audio)
            if evidence:
                groups = {str(i): group for i, group in enumerate(evidence["listening_review"]["mismatch_groups"], 1)}
                finding["voice_pickup"] = {
                    "version": release["id"], "slot": spec["weekly_slot"], "listening_receipt": listening["receipt"],
                    "master_sha256": binding["sha256"], "replaces_sha256": spec["source"]["recording_sha256"],
                    "confirmed": presenter_listen.pickup_groups(
                        [{key: shot[key] for key in ("scene", "say")} for shot in shots], groups, listening["decisions"]),
                }
        findings.append(finding)
    return findings, ({"receipt":audio["receipt"], "evidence_sha256":audio["evidence_sha256"],
                       "normalizer":rules.NARRATION_RULE,
                       **({"listening_receipt":listening["receipt"]} if listening else {})} if evidence_ok else None)


def record_presenter_audio(store, cid, rid, asr_workspace):
    """Run offline ASR on the final MP4 with no script hint and record its scoped evidence."""
    import asr_setup
    import speech
    from .presenter_transcript import timing_is_valid

    row = store.release(cid, rid)
    spec = json.loads(row["spec"])
    if spec["recipe"] != "thc-existing-master" or not spec.get("weekly_slot"):
        raise ValueError("Select a THC master adopted for an approved presenter slot.")
    folder = store.folder(cid, rid)
    manifest = validate_package(folder, row)
    binding, shots = presenter_binding(store, cid, spec, manifest)
    backend = asr_setup.configuration(Path(asr_workspace).resolve(strict=True))
    model = Path(backend["model"])
    model_parts = ("config.json", "model.bin", "tokenizer.json")
    if (not model.is_dir() or not all((model/name).is_file() for name in model_parts)
            or not any((model/name).is_file() for name in ("vocabulary.txt", "vocabulary.json"))):
        raise ValueError("Select an installed local Whisper model. This check does not download models.")
    backend = {**backend, "model":str(model.resolve(strict=True))}
    master = (folder/"video.mp4").resolve(strict=True)
    listening_review = None
    try:
        recognized = speech.load_or_transcribe(store.folder(cid)/"narration-work", {"path":str(master)},
                                               language="vi", backend=backend, use_cache=False)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        evidence = {"source_sha256":binding["sha256"], "status":"ASR_FAILED", "message":str(exc)[-750:]}
        observation = "Không nhận dạng được lời từ MP4. Kiểm tra âm thanh và runtime cục bộ."
        verdict = "INCONCLUSIVE"
    else:
        if (recognized["source_sha256"] != binding["sha256"] or recognized.get("terminology_prompt")
                or recognized.get("cache_hit") is not False):
            raise ValueError("The recognition result is not bound to an independent pass over this master.")
        words = recognized["words"]
        duration = manifest["duration"]
        # Whisper can assign a single timestamp to a recognized word.
        if not timing_is_valid(words, duration):
            raise ValueError("Recognized words have missing or invalid timing.")
        expected, observed = utterance_tokens(shots, "say"), utterance_tokens(words, "text")
        observation = first_word_difference(expected, observed)
        verdict = "REWORK" if observation else "MATCH"
        evidence = {**binding, "method":"local_whisper_no_script_hint",
                    **{k:recognized[k] for k in ("language", "words", "worker_sha256", "model_files", "runtime_versions")}}
        if observation:
            review = rules.narration_review(shots, "say", words, duration)
            evidence["listening_review"] = review
            listening_review = {"format":review["format"], "mismatch_count":len(review["mismatch_groups"]),
                                "first_listen_range_seconds":review["mismatch_groups"][0]["listen_range_seconds"]}
    evidence = json.dumps(evidence, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    sha = hashlib.sha256(evidence.encode("utf-8")).hexdigest()
    file = audio_evidence_file(store, cid, sha)
    from .store import atomic_text
    atomic_text(file, evidence, newline="")
    attestation = {**binding, "release":rid, "evidence_sha256":sha, "method":"local_whisper",
                   "normalizer":rules.NARRATION_RULE,
                   "observation":observation, "verdict":verdict}
    if listening_review is not None:
        attestation["listening_review"] = listening_review
    with store.tx():
        validate_package(folder, store.release(cid,rid))
        current, _ = presenter_binding(store, cid, spec, manifest)
        if current != binding:
            raise ValueError("Presenter inputs changed during audio verification.")
        previous = latest_presenter_audio(store, cid, binding)
        if not previous or {k:v for k,v in previous.items() if k not in {"receipt", "release"}} != {
                k:v for k,v in attestation.items() if k != "release"}:
            store.event(cid,"presenter.audio_checked",attestation)
        return {**latest_presenter_audio(store, cid, binding), "artifact":str(file)}


def native_demo_checks(cues, shots, reviews, brief_kind, visual, path, dims, duration):
    findings = []
    covered = set()
    required = [shot for shot in shots if rules.requires_demo(shot)]
    windows = presenter_demo.scene_cues(shots, cues) if required else {}
    for shot in required:
        scene = shot["scene"]
        window = windows.get(scene, [])
        keys = [presenter_demo.cue_id(cue) for cue in window]
        covered.update(keys)
        review = reviews.get(scene, {})
        if (not keys or review.get("cues") != keys
                or (review.get("scope") != "capture"
                    and (review.get("scope"), brief_kind) != ("fixture", "TEST_BRIEF"))):
            review = {}
        if review.get("verdict") == "PASS":
            continue
        if not review and len(window) == 1 and visual and demo_matches(visual,window[0],path,dims,duration):
            continue
        observed = {"claim":shot["say"], "evidence":"UNREVIEWED" if window else "UNMAPPED"}
        if review.get("verdict") == "REWORK":
            observed.update(evidence="REWORK", failed={stage: item["note"] for stage, item in
                            review["observations"].items() if item["result"] == "FAILED"})
        finding = issue("AutoVideo","native.demo_evidence",scene,observed,
            "Đối chiếu phụ đề với cảnh đã duyệt rồi kiểm demo trên đúng MP4 bằng presenter-demo-check.",
            "Thấy rõ mục tiêu, thao tác thật và kết quả đủ lâu để đọc.")
        if window:
            finding["master_ranges"] = [[window[0]["start"],window[-1]["end"]]]
        findings.append(finding)

    # Imported or undeclared actions still need the existing cue-level visual proof.
    for cue in cues:
        words = rules.text_key(cue["text"])
        if (any(term in words for term in ("bấm ","nhấn ","đã lưu","click ","changes saved"))
                and presenter_demo.cue_id(cue) not in covered
                and not demo_matches(visual,cue,path,dims,duration)):
            findings.append(issue("AutoVideo","native.demo_evidence",f'{cue["start"]:g}s',cue["text"],
                "Chuyển cảnh cần chứng minh thao tác sang bộ kiểm demo có mốc điều khiển, cú bấm và kết quả.",
                "Đủ bằng chứng trực quan cho thao tác trong master."))
    return findings


def video_checks(folder, spec, manifest, brief, rights_receipt=None, demo_reviews=None, presenter_shots=()):
    findings = []
    findings.extend(editing_quality.campaign_findings(folder, spec))
    qa = load_json(folder/"qa.json")
    from .reference_admission import campaign_findings
    findings.extend(campaign_findings(folder/'video.mp4',spec))
    native = spec["recipe"] in NATIVE_VIDEO_RECIPES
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
        findings.extend(media_rights(brief,spec,manifest["video_sha256"],rights_receipt))
        # A native package may have imported captions but no independent evidence of its words.
        supported = {rules.text_key(s["claim"]) for s in brief["sources"] if s["id"] in spec.get("source_ids",[]) and rules.supported_source(s)}
        visual=verified_visual(brief,spec,manifest["video_sha256"])
        findings.extend(native_demo_checks(cues,presenter_shots,demo_reviews or {},brief.get("kind"),
                                           visual,folder/"video.mp4",dims,duration))
        for cue in cues:
            words = rules.text_key(cue["text"])
            if not (spec["recipe"] == "thc-existing-master" and spec.get("weekly_slot")) and words not in supported:
                findings.append(issue("AutoContent","native.transcript",f'{cue["start"]:g}s',cue["text"],
                    "Đối chiếu câu với nội dung nguồn của tập và bổ sung bằng chứng cho câu này.",
                    "Câu trong master nhập vào khớp nội dung có nguồn."))
        if qa.get("source_verdict") in {"CHANGES_REQUESTED","NEEDS_PICKUP","REJECTED","BLOCKED","REVISE"}:
            findings.append(issue("THC AutoEdit","master.veto","qa.json",qa["source_verdict"],
                "Sửa lỗi trong báo cáo của bộ dựng và chuyển bản mới.", "Bản nguồn đã xử lý lỗi."))
    for pickup in manifest.get("pickups", []):
        finding = issue("AutoVideo","scene.pickup",str(pickup.get("scene","video")),pickup.get("needs"),
            "Bổ sung tư liệu hoặc sửa cảnh đã đánh dấu.", "Bản dựng hết cảnh chờ tư liệu.")
        source = spec.get("source", {})
        if (spec["recipe"] == "thc-existing-master" and pickup.get("beat") and pickup.get("master_ranges")
                and source.get("mp4_sha256") == manifest["video_sha256"] and source.get("export")
                and isinstance(source.get("revision"), int)):
            finding["master_ranges"] = pickup["master_ranges"]
            finding["thc_repair"] = {
                "revision": source["revision"],
                "patch": {"demo": {"export": source["export"], "sha256": source["mp4_sha256"],
                                   "beat": pickup["beat"]}},
            }
        findings.append(finding)
    return findings


def inspect(store, cid, rid):
    row = store.release(cid,rid)
    spec = json.loads(row["spec"])
    brief = store.editorial_brief(cid, spec.get("weekly_slot"))
    folder = store.folder(cid,rid)
    kind = spec.get("format","video")
    rights_receipt = latest_rights(store, cid, row["sha"]) if spec["recipe"] in NATIVE_VIDEO_RECIPES else None
    findings = rules.scene_checks(spec,brief)
    sources = [s for s in brief["sources"] if s["id"] in
               (spec.get("source_ids") or {ref for scene in spec["scenes"] for ref in scene.get("sources",[])})]
    news = spec.get("market_news")
    if news is not None:
        findings.extend(rules.news_checks(news, sources, kind))
    files = {}
    evidence_files = {}
    prepared = {}
    presenter_audio = None
    demo_reviews = {}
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
            bound = None
            if spec["recipe"] == "thc-existing-master" and spec.get("weekly_slot"):
                bound = presenter_binding(store, cid, spec, manifest)
                demo_reviews = presenter_demo.latest(store, cid, row)
            findings.extend(video_checks(folder,spec,manifest,brief,rights_receipt,demo_reviews,bound[1] if bound else ()))
            if bound:
                checks, presenter_audio = presenter_checks(store,cid,folder,spec,manifest,brief,bound=bound,release=row)
                findings.extend(checks)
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
    if not spec.get("presenter_preview"):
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
    cta_review_id = None
    if spec["recipe"] == CTA_RECIPE:
        from .experiments import cta_review
        cta_review_id = cta_review(store, cid, row, spec)
        if cta_review_id is None:
            findings.append(issue("THC AutoEdit", "cta.review", rid, spec["experiment_arm"],
                "Ghi quyết định cho nhánh A hoặc B sau khi xem và nghe đúng MP4 ở 1×.",
                "Bản CTA đã đăng ký đúng thử nghiệm và có phiếu duyệt gắn với MP4 và gói nội dung."))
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
    if spec.get("presenter_preview"):
        skipped["AutoPost"] = "Bản xem thử dùng để duyệt trước khi quay."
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
    graders = [Path(__file__), Path(rules.__file__)]
    if spec["recipe"] == CTA_RECIPE:
        from . import experiments
        graders.append(Path(experiments.__file__))
    if spec["recipe"] == "thc-existing-master" and spec.get("weekly_slot"):
        from . import presenters
        graders.extend([Path(presenters.__file__), Path(presenter_demo.__file__), Path(presenter_listen.__file__)])
    return {"campaign":cid,"version":rid,"format":kind,"asset_sha256":row["sha"],"manifest_sha":row["manifest_sha"],
            **({"rights_receipt": rights_receipt["receipt"]} if rights_receipt else {}),
            **({"cta_review_id": cta_review_id} if cta_review_id else {}),
            **({"presenter_audio":presenter_audio} if presenter_audio else {}),
            **({"presenter_demo_reviews":{scene: {k: v[k] for k in ("request_sha256","verdict","scope","receipt")}
                                        for scene, v in demo_reviews.items()}} if demo_reviews else {}),
            "ruleset":RULESET,"grader_sha256":digest([media.sha(path) for path in graders] + editing_quality.grader_hashes()),
            "market_news":news,"scope":"campaign" if brief.get("kind")=="CAMPAIGN_BRIEF" else "test",
            "decision":"PASS" if len(passed)==len(deliveries) and passed else "PARTIAL" if passed else "REWORK",
            "files":{**files,**evidence_files},"teams":checks,"destinations":deliveries,"feedback":findings}


def record_handoffs(store, cid, rid, report):
    checks = {"version": rid, "grader": report["grader_sha256"], "asset": report["asset_sha256"],
              "files": report["files"], "teams": report["teams"], "destinations": report["destinations"],
              "feedback": report["feedback"]}
    path = store.folder(cid, rid) / "team-checks.json"
    try:
        saved = load_json(path)
    except (FileNotFoundError, ValueError):
        saved = None
    if saved != checks:
        atomic_json(path, checks)
        store.event(cid, "tools.checked", {"release": rid, "sha": digest(checks), "teams": report["teams"]})
    return checks


def local_handoffs(store, cid, rid):
    """Run every applicable tool's output hook without authorizing distribution."""
    with store.tx():
        return record_handoffs(store, cid, rid, inspect(store, cid, rid))


def evaluate(store,cid,rid):
    folder = store.folder(cid,rid)
    with store.tx():
        report = inspect(store,cid,rid)
        record_handoffs(store, cid, rid, report)
        report["team_checks_sha256"] = media.sha(folder / "team-checks.json")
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


def matches_decision(folder, report, fingerprint):
    """Compare fresh inspection and the team receipt on disk with a recorded decision."""
    receipt = folder / "team-checks.json"
    if not fingerprint or not receipt.is_file():
        return False
    return digest({**report, "team_checks_sha256": media.sha(receipt)}) == fingerprint


def require_current(store,cid,rid,targets):
    """Called inside the handoff/dispatch transaction. Recheck the actual artifact and policy."""
    old = latest(store,cid,rid)
    current = inspect(store,cid,rid)
    if not old or not matches_decision(store.folder(cid, rid), current, old["fingerprint"]):
        raise ValueError("AutoCheck thiếu quyết định hiện hành hoặc gói đã đổi. Chạy lại autocheck.")
    if not targets or any(current["destinations"].get(t,{}).get("decision")!="PASS" for t in targets):
        raise ValueError("AutoCheck yêu cầu sửa trước khi bàn giao cho đích đã chọn.")
    return old


def pickup_binding(spec, export, sha, revision, scene):
    source = spec["source"]
    return (spec["creative"], spec.get("weekly_slot"), source.get("script_sha256"),
            source.get("recording_sha256"), export, sha, revision, scene)


def feedback(store,cid,team=None,rid=None):
    store.campaign(cid)
    rows=store.db.execute(
        "SELECT id,spec,sha,manifest_sha FROM release WHERE campaign=? ORDER BY rowid DESC",(cid,)
    ).fetchall()
    releases = [(row, json.loads(row["spec"]), latest(store,cid,row["id"])) for row in rows]
    fixed_pickups = {}
    for row, spec, report in releases:
        repair = spec.get("pickup_repair")
        if (not repair or spec.get("recipe") != "thc-existing-master" or not report
                or not row["sha"] or report.get("asset_sha256") != row["sha"]
                or report.get("manifest_sha") != row["manifest_sha"]):
            continue
        scene = repair["scene"]
        if any(f["rule"] in {"package.integrity","master.decode","master.format","master.veto"}
               or (f["rule"] == "scene.pickup" and f["location"] == scene) for f in report["feedback"]):
            continue
        binding = pickup_binding(spec, repair["export"], repair["sha256"], repair["revision"], scene)
        fixed_pickups.setdefault(binding, row["id"])
    resolved=set()
    shared_resolved=set()
    result=[]
    for row, spec, report in releases:
        version=row["id"]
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
            item = {"version":version,"decision_id":report.get("fingerprint",digest(report)),**f}
            if f.get("voice_pickup") and not is_current_take(store, cid, spec):
                if rid is None:
                    continue
                item.update(state="SUPERSEDED", fix="Đã nhận bản quay mới cho suất này.")
            if f["rule"] == "scene.pickup" and f.get("thc_repair"):
                repair = f["thc_repair"]
                demo = repair["patch"]["demo"]
                binding = pickup_binding(spec, demo["export"], demo["sha256"], repair["revision"], demo["beat"])
                if successor := fixed_pickups.get(binding):
                    if rid is None:
                        continue
                    item.pop("thc_repair")
                    item.update(state="RESOLVED", resolved_by=successor)
            result.append(item)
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
