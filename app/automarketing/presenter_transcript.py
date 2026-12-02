"""Prepare a timed SRT from the accepted camera recording with local Whisper."""
import base64
import hashlib
import json
from pathlib import Path
import re
import subprocess
import time

import asr_setup
import speech
from creator_editor import caption_cues
from engine import media

from . import autocheck_rules as rules, presenter_edit, presenters
from .production import render_lock, stamp
from .store import atomic_json, atomic_text, digest, load_json, utc


def timing_is_valid(words, duration):
    return (bool(words) and all(0 <= row["start"] <= row["end"] <= duration + .05 for row in words)
            and all(a["start"] <= b["start"] and a["end"] <= b["end"] for a, b in zip(words, words[1:])))


def scene_captions(packet, words, duration):
    if not timing_is_valid(words, duration):
        return None, {"reason": "Mốc từ nhận dạng bị thiếu, sai thứ tự hoặc ngoài độ dài bản quay."}
    shots = presenters.spoken_shots(packet)
    findings = rules.narration_review(shots, "say", words, duration)
    if findings["mismatch_groups"]:
        return None, findings
    tokens = rules.narration_tokens(words, "text")
    cues = []
    offset = 0
    next_word = 0
    for shot in shots:
        count = len(rules.narration_tokens([shot], "say"))
        segment = tokens[offset:offset + count]
        if not segment or segment[0][1] < next_word:
            return None, {"reason": "Mốc nhận dạng chung cho hai cảnh.", "scene": shot["scene"]}
        stop = segment[-1][2] + 1
        # Keep each scene on separate cues. The same word may never time two scenes.
        cues.extend(caption_cues(speech.captions(words[next_word:stop])))
        offset += count
        next_word = stop
    srt = "\n".join(
        f'{i}\n{stamp(cue["start"], True)} --> {stamp(cue["end"], True)}\n{cue["text"]}\n'
        for i, cue in enumerate(cues, 1)
    )
    try:
        presenter_edit.fit_timing(packet, srt, duration)
    except ValueError as exc:
        return None, {"reason": str(exc)}
    return srt, findings


def review_evidence(store, cid, slot, evidence_sha=None):
    packet = presenters.script(store, cid, slot)
    script_sha = digest(packet)
    approved = store.db.execute(
        "SELECT receipt FROM presenter_delivery WHERE campaign=? AND slot=? AND script_hash=?",
        (cid, slot, script_sha),
    ).fetchone()
    if not approved or not approved["receipt"]:
        raise ValueError("This slot is waiting for an accepted recording.")
    recording = json.loads(approved["receipt"])
    recording_sha = recording["sha256"]
    if evidence_sha is not None and not re.fullmatch(r"[a-f0-9]{64}", evidence_sha):
        raise ValueError("Select the full transcription evidence SHA-256.")
    event = store.db.execute(
        "SELECT payload FROM event WHERE campaign=? AND kind='presenter.transcript_prepared' "
        "AND json_extract(payload,'$.slot')=? AND json_extract(payload,'$.script_sha256')=? "
        "AND json_extract(payload,'$.recording_sha256')=? "
        "AND (? IS NULL OR json_extract(payload,'$.evidence')=?) ORDER BY seq DESC LIMIT 1",
        (cid, slot, script_sha, recording_sha, evidence_sha, evidence_sha),
    ).fetchone()
    if not event:
        raise ValueError("No transcription evidence matches the current take and script.")
    metadata = json.loads(event["payload"])
    evidence_sha = metadata["evidence"]
    if not re.fullmatch(r"[a-f0-9]{64}", evidence_sha):
        raise ValueError("The saved transcription evidence ID is invalid.")
    if metadata["status"] != "NEEDS_TRANSCRIPT_REVIEW":
        raise ValueError("The current transcription is ready. Select a receipt that needs review to reopen it.")
    folder = store.folder(cid) / "recording-asr" / slot / "evidence" / evidence_sha
    evidence_file = folder / "transcription.json"
    evidence = load_json(evidence_file)
    if (digest(evidence) != evidence_sha or evidence["slot"] != slot or evidence["script_sha256"] != script_sha
            or evidence["recording_sha256"] != recording_sha or evidence["status"] != metadata["status"]):
        raise ValueError("The local transcription receipt changed. Transcribe again to create verified review evidence.")
    source = Path(recording["path"]).resolve(strict=True)
    if media.sha(source) != recording_sha:
        raise ValueError("The accepted recording no longer matches the transcription receipt.")
    draft = None
    draft_bytes = None
    if evidence.get("review_srt_sha256"):
        draft = folder / "observed-for-review.srt"
        draft_bytes = draft.read_bytes()
        if hashlib.sha256(draft_bytes).hexdigest() != evidence["review_srt_sha256"]:
            raise ValueError("The saved review SRT changed. Keep corrections in a separate file.")
    if not presenters.current_recording(store, cid, slot, script_sha, recording_sha):
        raise ValueError("The take changed while preparing the review. Open the current take's evidence.")
    # Keep browser-facing paths out of the nested campaign evidence folders on Windows.
    return ({"status": "NEEDS_TRANSCRIPT_REVIEW", "slot": slot, "recording_sha256": recording_sha,
             "script_sha256": script_sha, "evidence_sha256": evidence_sha,
             "review_srt": str(draft) if draft else None, "evidence": str(evidence_file)},
            packet["topic"], source, evidence["findings"], draft_bytes)


def open_review(store, cid, slot, evidence_sha=None):
    receipt, topic, source, findings, draft = review_evidence(store, cid, slot, evidence_sha)
    page = store.root / "review" / f"asr-{digest([cid, receipt['evidence_sha256']])}.html"
    review_page(page, topic, source, receipt["recording_sha256"], findings, draft)
    return {**receipt, "review_page": str(page)}


def corrected_timing(store, cid, slot, evidence_sha, srt):
    receipt, *_ = review_evidence(store, cid, slot, evidence_sha)
    return {"status": "CORRECTED_SRT", "evidence_sha256": receipt["evidence_sha256"],
            "script_sha256": receipt["script_sha256"], "recording_sha256": receipt["recording_sha256"],
            "caption_sha256": media.sha(srt)}


def record_correction(store, cid, slot, job_id, timing):
    body = {"job_id": job_id, "slot": slot, **timing}
    with store.tx():
        if not presenters.current_recording(store, cid, slot, timing["script_sha256"], timing["recording_sha256"]):
            raise ValueError("The accepted take changed. Correct the transcript for the current recording.")
        saved = store.db.execute("SELECT 1 FROM event WHERE campaign=? AND kind='presenter.transcript_corrected' "
                                 "AND json_extract(payload,'$.job_id')=? "
                                 "AND json_extract(payload,'$.evidence_sha256')=?",
                                 (cid, job_id, timing["evidence_sha256"])).fetchone()
        if not saved:
            store.event(cid, "presenter.transcript_corrected", body)


def review_page(page, title, source, recording_sha, findings, draft_bytes):
    from .dashboard import REVIEW_NAVIGATION, esc, narration_panel

    uri = source.as_uri()
    timeline = narration_panel(findings, uri, initially_open=True)
    if not timeline:
        timeline = f'<p>{esc(findings.get("reason") or "Mở bản quay ở tốc độ 1× để kiểm mốc phụ đề.")}</p>'
    download = ""
    if draft_bytes is not None:
        encoded = base64.b64encode(draft_bytes).decode("ascii")
        download = (f'<a href="data:application/octet-stream;base64,{encoded}" '
                    'download="observed-for-review.srt">Tải SRT nháp</a>')
    styles = """*{box-sizing:border-box}body{margin:0;background:#10151b;color:#edf1f7;font:16px/1.55 'Segoe UI',sans-serif}
main{max-width:70rem;margin:auto;padding:clamp(16px,4vw,48px)}article{display:grid;gap:24px;
grid-template-columns:minmax(0,1fr) minmax(0,1.4fr);align-items:start}video{width:100%;max-height:65vh;background:#080c10}
h2{margin-block-start:0}a{color:#9addff;text-underline-offset:3px}a:hover,a:focus-visible{color:#ffee9d}
:focus-visible{outline:2px solid #ffee9d;outline-offset:3px}code{overflow-wrap:anywhere}li{margin:.75rem 0}
summary{cursor:pointer;font-weight:600}@media(max-width:650px){article{grid-template-columns:1fr}video{max-height:48vh}}"""

    atomic_text(page, f"""<!doctype html><html lang="vi"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Nghe lại bản quay · {esc(title)}</title>
<style>{styles}</style><main><h1>Nghe lại bản quay</h1><p>{esc(title)}</p>
<article><video controls playsinline preload="metadata" aria-label="Bản quay trong biên nhận" src="{esc(uri)}"></video>
<section><h2>Đối chiếu lời và mốc phụ đề</h2>{download}{timeline}
<details><summary>Định danh bản quay</summary><p>SHA-256 <code>{esc(recording_sha)}</code></p>
</details></section></article>
</main><script>{REVIEW_NAVIGATION}</script></html>""")


def prepare(store, cid, slot, asr_workspace):
    delivery = presenters.handoff(store, cid, slot)
    recording = delivery.get("recording")
    if not recording:
        raise ValueError("Approve the presenter script and accept its recording first.")
    packet = presenters.script(store, cid, slot)
    script_sha = digest(packet)
    source = Path(recording["path"])
    source_sha = recording["sha256"]
    if script_sha != delivery["script_sha256"] or media.sha(source) != source_sha:
        raise ValueError("The approved script or accepted recording changed.")
    backend = asr_setup.configuration(Path(asr_workspace).resolve(strict=True))
    model = Path(backend["model"])
    if (not model.is_dir() or not all((model/name).is_file() for name in ("config.json", "model.bin", "tokenizer.json"))
            or not any((model/name).is_file() for name in ("vocabulary.txt", "vocabulary.json"))):
        raise ValueError("Select a workspace with an installed local Whisper model.")
    backend = {**backend, "model": str(model.resolve(strict=True))}
    root = store.folder(cid) / "recording-asr" / slot
    elapsed_from = time.monotonic()
    with render_lock(root):
        try:
            recognized = speech.load_or_transcribe(root, {"path": str(source)}, language="vi", backend=backend)
        except subprocess.SubprocessError as exc:
            raise ValueError("Local Whisper did not finish. Retry transcription or supply a checked SRT.") from exc
        if recognized["source_sha256"] != source_sha or recognized.get("terminology_prompt") or media.sha(source) != source_sha:
            raise ValueError("Whisper output does not match the exact recording without a script hint.")
        words = recognized["words"]
        duration = recording["seconds"]
        srt, findings = scene_captions(packet, words, duration)
        review_srt = speech.captions(words) if srt is None and timing_is_valid(words, duration) else None
        srt_sha = hashlib.sha256(srt.encode("utf-8")).hexdigest() if srt is not None else None
        state = "TRANSCRIPT_READY" if srt is not None else "NEEDS_TRANSCRIPT_REVIEW"
        evidence = {"schema": 1, "slot": slot, "script_sha256": script_sha, "recording_sha256": source_sha,
                    "caption_sha256": srt_sha, "basis": "whisper_local_recording", "status": state,
                    "findings": findings, "words": words,
                    **{key: recognized[key] for key in ("worker_sha256", "model_files", "runtime_versions")}}
        if review_srt:
            evidence["review_srt_sha256"] = hashlib.sha256(review_srt.encode("utf-8")).hexdigest()
        key = digest(evidence)
        folder = root / "evidence" / key
        receipt = folder / "transcription.json"
        captions = folder / "captions.srt"
        review_captions = folder / "observed-for-review.srt"
        with store.tx():
            if not presenters.current_recording(store, cid, slot, script_sha, source_sha):
                raise ValueError("The accepted take changed. Transcribe the current recording.")
            if srt is not None:
                atomic_text(captions, srt, newline="")
            if review_srt:
                atomic_text(review_captions, review_srt, newline="")
            atomic_json(receipt, evidence)
            saved = store.db.execute("SELECT 1 FROM event WHERE campaign=? AND kind='presenter.transcript_prepared' "
                                     "AND json_extract(payload,'$.evidence')=?", (cid, key)).fetchone()
            if not saved:
                store.event(cid, "presenter.transcript_prepared", {"slot": slot, "evidence": key, "status": state,
                            "script_sha256": script_sha, "recording_sha256": source_sha, "caption_sha256": srt_sha})
                store.db.execute("INSERT INTO cost(campaign,operation,estimate_vnd,reserved_vnd,actual_vnd,seconds,at) "
                                 "VALUES(?,?,?,?,?,?,?)", (cid, "presenter-transcribe:"+key, 0, 0, 0,
                                                           round(time.monotonic()-elapsed_from, 3), utc()))
    review = open_review(store, cid, slot, key) if state == "NEEDS_TRANSCRIPT_REVIEW" else None
    return {"status": state, "slot": slot, "script_sha256": script_sha, "recording_sha256": source_sha,
            "caption_sha256": srt_sha, "captions": str(captions) if srt is not None else None,
            "review_srt": str(review_captions) if review_srt else None,
            "evidence": str(receipt), "evidence_sha256": key, "review_page": review["review_page"] if review else None,
            "cache_hit": bool(recognized["cache_hit"]),
            "mismatch_count": len(findings.get("mismatch_groups", [])), "reason": findings.get("reason")}
