"""Acceptance for AMOS handing a frozen presenter request to the real THC editor."""
from contextlib import closing, redirect_stdout, redirect_stderr
from datetime import datetime, timedelta, timezone
import io
import json
import os
import subprocess
import sys
import time
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from automarketing import cli, native, presenter_edit, presenter_transcript, production
from automarketing.store import Store, atomic_json, atomic_text, load_json
from engine import media
import headless


CAMPAIGN = "qtc-presenter-edit-fixture"
REPO = Path(__file__).resolve().parents[1]
EXAMPLES = REPO / "examples" / "automarketing"


def exercise(root, preset, interrupt_encode=False, background=False, proof_smoke=False, repair_smoke=False,
             companion=None, retake_smoke=False, asr_smoke=False, week_thc_smoke=False, week_background_smoke=False,
             local_repair_smoke=False):
    root = root.resolve()
    root.mkdir(parents=True, exist_ok=True)
    brief = load_json(EXAMPLES / "qtc-brief.json")
    brief["id"] = CAMPAIGN
    brief["presenter_profiles"] = {
        route: dict(presenter=route, style_pack="Finance Style 2", direction="Development fixture.")
        for route in brief["targets"]["tiktok_allocation"]
    }
    demo_smoke = proof_smoke or repair_smoke or week_thc_smoke or week_background_smoke or local_repair_smoke
    if demo_smoke and not local_repair_smoke:
        brief["destinations"].append("tiktok:Dương QuantechCap")
    if companion:
        brief["targets"]["video_seconds"] = [20, 120]
    brief_path = root / "brief.json"
    atomic_json(brief_path, brief)
    commands = []

    def call(operation, *args, error=None, expected_exit=0):
        flags = ["--brief", str(brief_path)] if operation == "week" else ["--campaign", CAMPAIGN]
        argv = ["--workspace", str(root), operation, *flags, *map(str, args)]
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.run(argv)
        result = json.loads(out.getvalue() if out.getvalue() else err.getvalue().splitlines()[-1])
        commands.append({"argv": ["app/cli.py", "automarketing", *argv], "exit_code": code})
        atomic_json(root / "commands.json", commands)
        if error:
            assert code == 2 and error in result.get("error", ""), result
        else:
            assert code == expected_exit, result
        return result

    knowledge = EXAMPLES / "qtc-preprocessing.json"
    if demo_smoke:
        pack = load_json(knowledge)
        shot = pack["scenes"][1]
        shot.update(title="Lưu thay đổi", spoken="Lưu thay đổi rồi xem kết quả.", treatment="demo")
        knowledge = root / "development-demo-pack.json"
        atomic_json(knowledge, pack)
    week = call("week", "--start", "2026-11-30", "--knowledge", knowledge)
    row = next(slot for slot in week["slots"] if slot.get("presenter")
               and bool(slot["destinations"]) != local_repair_smoke
               and (not demo_smoke or slot.get("demo_scenes")))
    slot = ["--slot", row["slot"]]
    packet = call("presenter-brief", *slot)
    story = load_json(packet["script"])
    sentences = [shot["say"] for shot in story["shots"]]
    if presenter_edit.spoken_key(sentences[0]) != presenter_edit.spoken_key(story["opening"]):
        sentences.insert(0, story["opening"])
    recording = root / "fixture-camera.mp4"
    duration = 3 * len(sentences) + 1
    media.ff("-f", "lavfi", "-i", "testsrc2=size=180x320:rate=30", "-f", "lavfi",
             "-i", "sine=frequency=440:sample_rate=48000", "-t", str(duration), "-c:v",
             "libx264", "-preset", "ultrafast", "-c:a", "aac", recording)
    transcript = root / "provided.srt"
    cues = [
        f"{i+1}\n{production.stamp(i*3+0.2, True)} --> {production.stamp(i*3+2.8, True)}\n{line}\n\n"
        for i, line in enumerate(sentences)
    ]
    atomic_text(transcript, "".join(cues))
    args = [*slot, "--srt", transcript, "--preset", preset]
    call("presenter-edit", *args, "--prepare-only", error="accept its recording")
    approval = [*slot, "--script-sha256", packet["script_sha256"]]
    call("presenter-approve", *approval, "--operator", "simulated-development-reviewer")
    call("presenter-receive", *approval, "--recording", recording, "--rights-ref", "Generated fixture for local editing only")
    if asr_smoke:
        return exercise_source_asr(root, call, slot, preset, recording, sentences, duration)
    if week_thc_smoke:
        return exercise_week_thc(root, call, companion, week, row["slot"], packet, recording, transcript, preset)
    if week_background_smoke:
        return exercise_week_background(root, companion, week, row["slot"], packet, recording, transcript, preset)

    atomic_text(transcript, cues[0].replace(sentences[0], "Nội dung khác với kịch bản.") + "".join(cues[1:]))
    call("presenter-edit", *args, "--prepare-only", error="does not match approved scene")
    atomic_text(transcript, "".join(cues))
    prepared = call("presenter-edit", *args, "--prepare-only")
    assert prepared["status"] == "EDIT_PREPARED"
    assert not Path(prepared["workspace"]).exists()
    plan = load_json(prepared["plan"])
    assert len(plan["scenes"]) == len(sentences), plan["scenes"]
    assert plan["scenes"][0]["start"] == 0 < plan["scenes"][0]["spoken_source_range"][0]
    request = {**plan["request"]}
    manifest = load_json(request["manifest"])
    wrong_manifest = root / "wrong-source.json"
    manifest["episodes"][0]["expected_source_sha256"] = "0" * 64
    atomic_json(wrong_manifest, manifest)
    wrong = headless.plan({**request, "manifest": str(wrong_manifest)})
    assert "Recording bytes differ from the approved intake receipt" in wrong["episodes"][0]["issues"]

    if proof_smoke:
        return exercise_proof(root, call, args, row["slot"], plan)
    if repair_smoke:
        return exercise_repair(root, call, args, row["slot"], plan, companion)
    if local_repair_smoke:
        result = exercise_local_repair(root, call, args, row["slot"], plan)
        return exercise_local_draft_handoff(root, call, companion, args, result) if companion else result

    state = Path(prepared["workspace"]) / "workspace.json"
    interruptions = {}
    if background:
        cli_args = ["--workspace", str(root), "presenter-edit", "--campaign", CAMPAIGN, *map(str, args), "--background"]

        def external(flags):
            command = [sys.executable, "-B", "-X", "utf8", "app/cli.py", "automarketing", *flags]
            run = subprocess.run(command, cwd=REPO, capture_output=True, text=True, encoding="utf-8",
                                 timeout=30, **media.launch_options())
            commands.append({"argv": command[4:], "exit_code": run.returncode})
            atomic_json(root / "commands.json", commands)
            assert run.returncode == 0, (run.stdout, run.stderr)
            return json.loads(run.stdout)

        job_id = prepared["job_id"]
        status_args = ["--workspace", str(root), "presenter-status", "--campaign", CAMPAIGN,
                       "--job", job_id]
        resume_args = [*status_args]
        resume_args[2] = "presenter-resume"
        folder = Path(prepared["plan"]).parent
        # A separate fixture process records RUNNING under the real lock, then exits abruptly.
        crash = subprocess.run([sys.executable, "-B", "-c", '''
import os, sys
from pathlib import Path
from automarketing.production import render_lock
from automarketing.store import atomic_json, digest, load_json, utc
folder = Path(sys.argv[1])
plan = load_json(folder / "plan.json")
with render_lock(folder):
    atomic_json(folder / "worker.json", dict(state="RUNNING", job_id=folder.name, slot=plan["inputs"]["slot"],
               plan_sha256=digest(plan), attempt="fixture-crash", updated=utc(), worker_pid=os.getpid()))
    os._exit(74)
''', str(folder)], cwd=REPO, timeout=30, **media.launch_options())
        assert crash.returncode == 74
        interrupted = call("presenter-preflight", *slot)
        assert interrupted["status"] == "THC_RENDER_WAITING_FOR_RETRY" and interrupted["next_job_id"] == job_id
        assert interrupted["next_command"] == "presenter-resume"
        assert interrupted["edit_jobs"][0]["state"] == "INTERRUPTED"
        frozen_srt = folder / "input" / "transcript.srt"
        exact_srt = frozen_srt.read_bytes()
        frozen_srt.write_bytes(exact_srt + b"\n")
        call("presenter-resume", "--job", job_id, error="frozen edit inputs changed")
        assert external(status_args)["attempt"] == "fixture-crash"
        frozen_srt.write_bytes(exact_srt)
        external_srt = transcript.with_suffix(".fixture-copy")
        transcript.rename(external_srt)
        submitted = external(resume_args)
        assert submitted["state"] == "QUEUED" and submitted["attempt"] != "fixture-crash"
        active = None
        until = time.monotonic() + 200
        while time.monotonic() < until:
            worker = external(status_args)
            if worker["state"] == "RUNNING" and active is None:
                active = worker
                lookup = call("presenter-preflight", *slot)
                assert lookup["status"] == "THC_RENDER_ACTIVE" and lookup["next_job_id"] == job_id
                assert lookup["next_command"] == "presenter-status"
                replay = external(resume_args)
                assert replay["attempt"] == active["attempt"] == submitted["attempt"]
            if worker["state"] not in ("QUEUED", "RUNNING"):
                break
            time.sleep(1)
        # A Windows venv launcher can hand execution to a different PID.
        assert active and active["attempt"] == submitted["attempt"], (active, submitted)
        assert active["worker_pid"] > 0 and submitted["launcher_pid"] > 0
        assert worker["state"] == "COMPLETED", worker
        assert not transcript.exists()
        assert external(resume_args)["result"] == worker["result"]
        external_srt.rename(transcript)
        assert external(cli_args)["result"] == worker["result"]
        interruptions = {"client_exited_before_completion": True, "worker_while_client_closed": active,
                         "interrupted_lookup": interrupted, "active_lookup": lookup, "resumed_with_frozen_srt": True,
                         "submission": submitted, "completion": worker}
    elif interrupt_encode:
        cli_args = ["--workspace", str(root), "presenter-edit", "--campaign", CAMPAIGN, *map(str, args)]
        for phase, code in (("encode", 74), ("delivery", 75)):
            fault_path = root / (phase + "-interrupt.json")
            process = subprocess.run(
                [sys.executable, "-B", "-X", "utf8", str(Path(__file__).resolve()),
                 "--fault", phase, str(state.parent), str(fault_path), *cli_args],
                cwd=REPO, capture_output=True, text=True, encoding="utf-8", timeout=250,
                **media.launch_options())
            commands.append({"argv": list(process.args[4:]), "exit_code": process.returncode})
            atomic_json(root / "commands.json", commands)
            assert process.returncode == code, (process.stdout, process.stderr)
            interruptions[phase] = load_json(fault_path)
            persisted = load_json(state)
            run, = persisted["auto_runs"].values()
            pending = run["episodes"][0]["pending_master"]
            if phase == "encode":
                assert not persisted["exports"]
                assert interruptions[phase]["encoder_was_live"] and interruptions[phase]["partial_bytes"] > 0
                encode_binding = pending["binding"]
                rounds_at_interrupt = list(pending["choices"])
                encode_revision = pending["revision"]
            else:
                assert pending["binding"] == encode_binding
                assert pending["revision"] == encode_revision
                assert pending["choices"] == rounds_at_interrupt
                assert len(persisted["exports"]) == 1
                assert Path(interruptions[phase]["temporary_copy"]).exists()
    else:
        # Interrupt after the real native renderer committed its export and receipt.
        with patch.object(native, "adopt", side_effect=OSError("SIMULATED_HANDOFF_INTERRUPTION")):
            call("presenter-edit", *args, error="SIMULATED_HANDOFF_INTERRUPTION")
    first = load_json(state)
    initial_run, = first["auto_runs"].values()
    initial_export, = first["exports"]
    with closing(Store(root)) as store:
        assert store.db.execute("SELECT count(*) FROM release").fetchone()[0] == int(background)
    if interrupt_encode:
        saved_srt = transcript.with_suffix(".fixture-copy")
        transcript.rename(saved_srt)
        job_id = prepared["job_id"]
        submitted = call("presenter-resume", "--job", job_id)
        worker = submitted
        until = time.monotonic() + 200
        while worker["state"] in ("QUEUED", "RUNNING") and time.monotonic() < until:
            time.sleep(1)
            worker = call("presenter-status", "--job", job_id)
        assert worker["state"] == "COMPLETED", worker
        resumed = worker["result"]
        saved_srt.rename(transcript)
        interruptions["worker_resume"] = {"submission": submitted, "completion": worker, "used_frozen_srt": True}
    else:
        resumed = call("presenter-edit", *args)
    repeated = call("presenter-edit", *args)
    assert resumed["job_id"] == prepared["job_id"]
    for field in ("job_id", "run_id", "export_id", "master_sha256", "version"):
        assert resumed[field] == repeated[field], (field, resumed[field], repeated[field])
    assert resumed["run_id"] == initial_run["id"]
    assert resumed["export_id"] == initial_export["id"]
    assert resumed["master_sha256"] == initial_export["sha256"] == media.sha(resumed["mp4"])
    stored_run = load_json(state)["auto_runs"][resumed["run_id"]]
    rendered_roles = [item["role"] for item in stored_run["episodes"][0]["components_used"]]
    if interrupt_encode:
        assert stored_run["episodes"][0]["resumed_committed_master"]
        assert not Path(interruptions["delivery"]["temporary_copy"]).exists()
        events = [json.loads(line)["event"] for line in (state.parent / "auto-runs" / initial_run["id"] / "progress.jsonl").read_text(encoding="utf-8").splitlines()]
        assert events.count("START_EPISODE") == 1 and events.count("MASTER_ENCODE") == 2
        assert events.count("RECOVERED_EXPORT") == 1
        interruptions["event_counts"] = {event: events.count(event) for event in dict.fromkeys(events)}
        interruptions["preserved_scene_choices"] = len(rounds_at_interrupt)
        interruptions["preserved_revision"] = encode_revision
    assert "hook" in rendered_roles
    assert resumed["status"] == "NEEDS_REVIEW"
    assert resumed["audio_match"] == "NEEDS_REVIEW"
    auto = call("autocheck", "--version", resumed["version"])["autocheck"]
    assert auto["decision"] != "PASS"
    with closing(Store(root)) as store:
        assert len(load_json(state)["exports"]) == 1
        assert store.db.execute("SELECT count(*) FROM release").fetchone()[0] == 1
        assert store.db.execute("SELECT count(*) FROM cost WHERE operation=?", ("presenter-edit:"+resumed["job_id"],)).fetchone()[0] == 1
        assert store.db.execute("SELECT count(*) FROM destination").fetchone()[0] == 0
        assert not store.db.execute("SELECT 1 FROM event WHERE kind='presenter.edit_rendered' GROUP BY campaign HAVING count(*) > 1").fetchone()
        adopted = store.folder(CAMPAIGN, resumed["version"]) / "video.mp4"
        assert media.sha(adopted) == resumed["master_sha256"]
    report = {**resumed, "mode": "TEST_BRIEF", "source": str(recording), "speech": "synthetic tone",
              "native_exports": 1, "ledger_releases": 1, "render_cost_rows": 1,
              "recovery": interruptions or "reused exact THC export after a simulated handoff failure",
              "autocheck_decision": auto["decision"],
              "autocheck_rules": sorted({f["rule"] for f in auto["feedback"]}),
              "published": 0, "adopted_mp4": str(adopted), "commands": str(root/"commands.json")}
    if retake_smoke:
        new_take = root / "fixture-retake.mp4"
        media.ff("-f", "lavfi", "-i", "testsrc2=size=180x320:rate=30", "-f", "lavfi",
                 "-i", "sine=frequency=620:sample_rate=48000", "-t", str(duration), "-c:v",
                 "libx264", "-preset", "ultrafast", "-c:a", "aac", new_take)
        recorded = call("presenter-receive", *approval, "--recording", new_take,
                        "--rights-ref", "Generated fixture for local editing only",
                        "--replace-sha256", media.sha(recording), "--reason", "Record a new take for the same script")
        assert recorded["status"] == "EDITING"
        superseded = call("presenter-status", "--job", resumed["job_id"])
        assert superseded["state"] == "SUPERSEDED"
        call("presenter-resume", "--job", resumed["job_id"], error="superseded script or recording")
        retake = call("presenter-edit", *args)
        retry = call("presenter-edit", *args)
        assert retake["status"] == "NEEDS_REVIEW"
        for field in ("job_id", "export_id", "master_sha256", "version"):
            assert retake[field] == retry[field] and retake[field] != resumed[field], field
        assert media.sha(resumed["mp4"]) == resumed["master_sha256"]
        assert media.sha(retake["mp4"]) == retake["master_sha256"]
        with closing(Store(root)) as store:
            assert store.db.execute("SELECT count(*) FROM release").fetchone()[0] == 2
            assert store.db.execute("SELECT count(*) FROM cost").fetchone()[0] == 2
            assert store.db.execute("SELECT count(*) FROM destination").fetchone()[0] == 0
        report.update(native_exports=2, ledger_releases=2, render_cost_rows=2)
        report["retake"] = {"result": retake, "old_job_state": superseded["state"],
                            "retry_same_export": True, "original_mp4_preserved": True,
                            "script_sha256": packet["script_sha256"], "recording_sha256": recorded["recording"]["sha256"]}
    atomic_json(root / "presenter-edit-acceptance.json", report)
    return report


def exercise_source_asr(root, call, slot, preset, recording, sentences, duration):
    from creator_editor import caption_cues

    model = root / "fixture-recognizer"
    model.mkdir()
    for name in ("config.json", "model.bin", "tokenizer.json", "vocabulary.txt"):
        atomic_text(model / name, "simulated recognizer")
    words = []
    for i, line in enumerate(sentences):
        parts = line.split()
        step = 2.5 / len(parts)
        words.extend({"start": 3*i+.2+j*step, "end": 3*i+.2+(j+1)*step, "text": item}
                     for j, item in enumerate(parts))
    observed = [{"start": 0, "end": .1, "text": "không"}, *words]
    cache_hit = False

    def fake_asr(_root, host, *, language, backend):
        assert language == "vi" and Path(host["path"]) == recording and backend["model"] == str(model)
        return {"source_sha256": media.sha(recording), "words": observed, "cache_hit": cache_hit,
                "worker_sha256": "fixture", "model_files": {}, "runtime_versions": {"source":"simulated"}}

    settings = [*slot, "--asr-workspace", root]
    args = [*settings, "--preset", preset]
    with patch.object(presenter_transcript.asr_setup, "configuration",
                      return_value={"model":str(model), "python":sys.executable}), \
            patch.object(presenter_transcript.speech, "load_or_transcribe", side_effect=fake_asr):
        stop = call("presenter-edit", *args, expected_exit=2)
        assert stop["status"] == "NEEDS_TRANSCRIPT_REVIEW" and stop["mismatch_count"] == 1
        assert not stop["captions"] and Path(stop["evidence"]).is_file()
        assert media.sha(stop["review_srt"]) == load_json(stop["evidence"])["review_srt_sha256"]
        assert not Path(stop["evidence"]).with_name("captions.srt").exists()
        assert "data-review-start=" in Path(stop["review_page"]).read_text(encoding="utf-8")
        assert not (root / "edits").exists()
        correction = [*slot, "--srt", root / "provided.srt", "--preset", preset]
        provenance = ["--from-transcript-review", stop["evidence_sha256"]]
        call("presenter-edit", *args, *provenance, error="with --srt")
        call("presenter-edit", *slot, "--srt", stop["review_srt"], "--preset", preset,
             *provenance, error="does not match approved scene")
        assert not (root / "edits").exists()
        corrected = call("presenter-edit", *correction, *provenance)
        corrected_retry = call("presenter-edit", *correction, *provenance)
        plain_retry = call("presenter-edit", *correction)
        assert corrected["status"] == "NEEDS_REVIEW" and corrected["audio_match"] == "NEEDS_REVIEW"
        assert corrected["transcription"]["status"] == "CORRECTED_SRT"
        assert corrected["transcription"]["caption_sha256"] == media.sha(root / "provided.srt")
        for field in ("job_id", "export_id", "master_sha256", "version"):
            assert corrected[field] == corrected_retry[field] == plain_retry[field], field
        observed = words
        prepared = call("presenter-transcribe", *settings)
        assert prepared["status"] == "TRANSCRIPT_READY" and prepared["mismatch_count"] == 0
        cache_hit = True
        result = call("presenter-edit", *args)
        repeated = call("presenter-edit", *args)
    review_args = [*slot, "--evidence-sha256", stop["evidence_sha256"]]
    assert call("presenter-transcript-review", *review_args)["review_page"] == stop["review_page"]
    call("presenter-transcript-review", *slot, error="current transcription is ready")
    srt = Path(stop["review_srt"])
    original_srt = srt.read_bytes()
    srt.write_bytes(original_srt + b"changed")
    call("presenter-transcript-review", *review_args, error="review SRT changed")
    srt.write_bytes(original_srt)
    original_recording = recording.read_bytes()
    recording.write_bytes(original_recording + b"changed")
    call("presenter-transcript-review", *review_args, error="recording no longer matches")
    recording.write_bytes(original_recording)
    cues = caption_cues(Path(prepared["captions"]).read_text(encoding="utf-8"))
    assert len(cues) >= len(sentences) and cues[-1]["end"] < duration
    assert result["status"] == "NEEDS_REVIEW" and result["audio_match"] == "NEEDS_REVIEW"
    assert result["transcription"]["evidence"] == prepared["evidence"] and result["transcription"]["cache_hit"]
    assert result["export_id"] == repeated["export_id"] and result["master_sha256"] == media.sha(result["mp4"])
    retake = root / "fixture-retake.mp4"
    media.ff("-i", recording, "-c", "copy", "-metadata", "title=Development retake", retake)
    assert media.sha(retake) != stop["recording_sha256"]
    call("presenter-receive", *slot, "--script-sha256", stop["script_sha256"], "--recording", retake,
         "--rights-ref", "Generated fixture for local editing only",
         "--replace-sha256", stop["recording_sha256"], "--reason", "Test a new accepted recording")
    call("presenter-edit", *correction, *provenance, error="No transcription evidence matches the current take")
    with closing(Store(root)) as store:
        assert store.db.execute("SELECT count(*) FROM release").fetchone()[0] == 2
        assert store.db.execute("SELECT count(*) FROM cost WHERE operation LIKE 'presenter-transcribe:%'").fetchone()[0] == 2
        assert store.db.execute("SELECT count(*) FROM destination").fetchone()[0] == 0
        saved, = store.db.execute("SELECT payload FROM event WHERE kind='presenter.transcript_corrected'").fetchall()
        binding = json.loads(saved["payload"])
        assert binding == {**corrected["transcription"], "slot": stop["slot"], "job_id": corrected["job_id"]}
    report = {"scope":"TEST_BRIEF", "recognition":"simulated words on a synthetic take",
              "mismatch_without_render":stop, "timing":prepared, "render":result, "retry_same_export":True,
              "changed_recording_blocked":True, "changed_review_srt_blocked":True,
              "corrected_render":corrected, "correction_binding":binding, "correction_retry_same_export":True,
              "uncorrected_srt_blocked":True, "stale_evidence_after_retake_blocked":True, "published":0}
    atomic_json(root / "source-asr-acceptance.json", report)
    return report


def exercise_week_thc(root, call, companion, week, slot, packet, recording, transcript, preset):
    from automarketing import companions, editorial, presenters

    second = next(row["slot"] for row in week["slots"] if row.get("presenter") and row["slot"] != slot)
    article = next(row["slot"] for row in week["slots"] if row["status"] == "PLANNED" and row["format"] == "text")
    other = call("presenter-brief", "--slot", second)
    scope = ["--slot", second, "--script-sha256", other["script_sha256"]]
    call("presenter-approve", *scope, "--operator", "development reviewer")
    second_take = root / "fixture-second.mp4"
    media.ff("-i", recording, "-c", "copy", "-metadata", "title=Development second take", second_take)
    model = root / "recognizer"
    model.mkdir()
    for name in ("config.json", "model.bin", "tokenizer.json", "vocabulary.txt"):
        atomic_text(model / name, "development recognizer")
    inputs = root / "weekly-thc.json"
    atomic_json(inputs, {"schema": 1, "slots": {
        slot: {"preset": str(preset), "srt": transcript.name, "recording_sha256": media.sha(recording),
               "script_sha256": packet["script_sha256"]},
    }})
    settings = ["--start", "2026-11-30", "--companion", companion]
    selected = [flag for sid in (slot, second, article) for flag in ("--slot", sid)]
    real_produce = editorial.produce

    def interrupt_second(store, cid, sid, peer, **options):
        if sid == second:
            raise KeyboardInterrupt()
        return real_produce(store, cid, sid, peer, **options)

    with patch.object(editorial, "produce", side_effect=interrupt_second):
        try:
            call("week-run", *settings, *selected, "--thc-inputs", inputs, "--stage-drafts")
        except KeyboardInterrupt:
            pass
        else:
            raise AssertionError("Expected interruption after the first checkpoint.")
    checkpoint, = (root / "campaigns" / CAMPAIGN / "weeks" / "runs").glob("*.json")
    partial = load_json(checkpoint)
    first, held, pending = partial["items"]
    assert first["edit"]["status"] == "NEEDS_REVIEW" and first["edit"]["pickups"]
    assert media.sha(first["edit"]["mp4"]) == first["edit"]["master_sha256"]
    assert held["status"] == "RUNNING" and pending["status"] == "PENDING"
    atomic_json(root / "week-checkpoint-before-resume.json", partial)
    atomic_json(inputs, {"schema": 1, "slots": {}})
    resume = [*settings, "--resume", checkpoint.stem]
    waiting = call("week-run", *resume, expected_exit=2)
    assert waiting["items"][1]["status"] == "WAITING_FOR_RECORDING"
    waiting_row, = waiting["items"][2]["handoff"]["rows"]
    late = root / "late-weekly-thc.json"
    second_cfg = {"preset": str(preset), "asr_workspace": ".", "recording_sha256": media.sha(second_take),
                  "script_sha256": other["script_sha256"]}
    atomic_json(late, {"schema": 1, "slots": {second: second_cfg}})
    bind = [*settings[:2], "--run", checkpoint.stem, "--thc-inputs", late]
    checkpoint_sha = media.sha(checkpoint)
    call("week-bind-thc-inputs", *bind, error="current approved script and accepted recording")
    assert media.sha(checkpoint) == checkpoint_sha
    call("presenter-receive", *scope, "--recording", second_take, "--rights-ref", "Local fixture")
    atomic_json(late, {"schema": 1, "slots": {second: {**second_cfg, "recording_sha256": media.sha(recording)}}})
    call("week-bind-thc-inputs", *bind, error="current approved script and accepted recording")
    assert media.sha(checkpoint) == checkpoint_sha
    atomic_json(late, {"schema": 1, "slots": {second: second_cfg}})
    late_binding = call("week-bind-thc-inputs", *bind)
    assert late_binding["status"] == "THC_INPUTS_BOUND" and late_binding["added"] == [second]
    assert call("week-bind-thc-inputs", *bind)["status"] == "ALREADY_BOUND"
    assert load_json(checkpoint)["items"] == waiting["items"]

    def recognize(_work, source, *, language, backend):
        assert Path(source["path"]) == second_take and language == "vi"
        return {"source_sha256": media.sha(second_take), "words": [{"start":.2,"end":1.6,"text":"Không khớp."}],
                "cache_hit": False, "worker_sha256": "fixture", "model_files": {}, "runtime_versions": {}}

    configuration = presenter_transcript.asr_setup.configuration(root)
    with patch.object(presenter_transcript.asr_setup, "configuration", return_value={**configuration, "model": str(model)}), \
            patch.object(presenter_transcript.speech, "load_or_transcribe", side_effect=recognize):
        result = call("week-run", *resume, expected_exit=2)
        current, needs_transcript, staged = result["items"]
        assert current["edit"]["export_id"] == first["edit"]["export_id"]
        assert current["status"] == "REWORK" and current["handoff_status"] == "WAITING"
        assert needs_transcript["status"] == "NEEDS_TRANSCRIPT_REVIEW"
        assert Path(needs_transcript["edit"]["review_page"]).is_file() and "version" not in needs_transcript
        assert staged["artifact"] and staged["handoff_status"] == "PARTIAL"
        assert staged["handoff"]["rows"] == [waiting_row]
        calendar = Path(result["calendar"])
        original_calendar = load_json(calendar)
        post, = original_calendar["posts"]
        original_calendar.pop("updatedAt", None)
        repeat = call("week-run", *resume, expected_exit=2)
        assert repeat["items"][0]["edit"]["export_id"] == first["edit"]["export_id"]
        assert repeat["items"][2]["handoff"]["rows"] == staged["handoff"]["rows"]
        assert {k: v for k, v in load_json(calendar).items() if k != "updatedAt"} == original_calendar
        prepare_editorial = companions.prepare_editorial

        def editorial_unavailable(store, cid, rid, peer):
            if rid == current["version"]:
                raise ValueError("Development: editorial companion unavailable for the video.")
            return prepare_editorial(store, cid, rid, peer)

        with patch.object(companions, "prepare_editorial", side_effect=editorial_unavailable):
            unavailable = call("week-run", *resume, expected_exit=2)
        assert unavailable["items"][0]["status"] == "THC_NEEDS_EDITORIAL"
        assert unavailable["items"][0]["edit"]["export_id"] == first["edit"]["export_id"]
        assert unavailable["items"][0]["handoff_status"] == "WAITING"

        correction = root / "weekly-reviewed.srt"
        shots = presenters.spoken_shots(load_json(other["script"]))
        take_seconds = media.duration(media.stream(second_take, "video"))
        span = (take_seconds - .5) / len(shots)
        corrected_text = "".join(
            f'{i+1}\n{production.stamp(i*span+.1, True)} --> {production.stamp((i+1)*span-.1, True)}\n{beat["say"]}\n\n'
            for i, beat in enumerate(shots)
        )
        evidence = repeat["items"][1]["edit"]["evidence_sha256"]
        repair_args = [*settings[:2], "--run", checkpoint.stem, "--slot", second, "--srt", correction]
        atomic_text(correction, corrected_text.replace(shots[0]["say"], "Lời thoại khác kịch bản.", 1))
        call("week-bind-transcript", *repair_args, "--from-transcript-review", evidence,
             error="does not match approved scene")
        atomic_text(correction, corrected_text)
        call("week-bind-transcript", *repair_args, "--from-transcript-review", "0" * 64,
             error="evidence saved for this exact weekly slot")
        bound = call("week-bind-transcript", *repair_args, "--from-transcript-review", evidence)
        assert call("week-bind-transcript", *repair_args, "--from-transcript-review", evidence) == bound
        assert bound["caption_sha256"] == media.sha(correction) == media.sha(bound["srt"])

        # The editor's original file can change once the run holds the approved bytes.
        atomic_text(correction, "Later unrelated content.")
        with patch.object(presenter_transcript.speech, "load_or_transcribe",
                          side_effect=AssertionError("A reviewed slot used Whisper again.")):
            repaired = call("week-run", *resume, expected_exit=2)
            replayed = call("week-run", *resume, expected_exit=2)
        assert repaired.get("run_id") == replayed.get("run_id") == checkpoint.stem, (repaired, replayed)
        repaired_slot = repaired["items"][1]
        assert repaired_slot["edit"]["status"] == "NEEDS_REVIEW"
        assert repaired_slot["edit"]["transcription"]["status"] == "CORRECTED_SRT"
        assert repaired_slot["edit"]["transcription"]["evidence_sha256"] == evidence
        assert repaired_slot["edit"]["export_id"] == replayed["items"][1]["edit"]["export_id"]
        assert media.sha(repaired_slot["edit"]["mp4"]) == repaired_slot["edit"]["master_sha256"]
        assert replayed["items"][0]["edit"]["export_id"] == current["edit"]["export_id"]
        assert replayed["items"][2]["handoff"]["rows"] == staged["handoff"]["rows"]

        replacement = root / "fixture-retake.mp4"
        media.ff("-i", recording, "-c", "copy", "-metadata", "title=Development retake", replacement)
        call("presenter-receive", "--slot", slot, "--script-sha256", packet["script_sha256"],
             "--recording", replacement, "--rights-ref", "Local fixture", "--replace-sha256", media.sha(recording),
             "--reason", "Verify a frozen batch does not render a changed take")
        changed = call("week-run", *resume, expected_exit=2)
    assert changed["items"][0]["status"] == "THC_RECORDING_CHANGED"
    assert changed["items"][2]["handoff"]["rows"] == staged["handoff"]["rows"]
    assert len(list((root / "edits").glob("*/receipt.json"))) == 2
    assert {k: v for k, v in load_json(calendar).items() if k != "updatedAt"} == original_calendar
    report = {"scope": "TEST_BRIEF", "interruption": partial, "resumed": result,
              "late_binding": late_binding, "draft_before_binding": waiting_row["key"],
              "transcript_correction": bound, "repaired_slot": repaired_slot,
              "editorial_failure_preserves_mp4": unavailable["items"][0],
              "replacement_detected": changed, "edit": current["edit"], "draft_id": post["id"],
              "same_export_on_retry": True, "calendar_rows_unchanged_after_retry": True, "live_posts": 0}
    atomic_json(root / "week-thc-acceptance.json", report)
    return report


def exercise_week_background(root, companion, week, slot, packet, recording, transcript, preset):
    article = next(row["slot"] for row in week["slots"] if row["status"] == "PLANNED" and row["format"] == "text")
    inputs = root / "weekly-thc.json"
    atomic_json(inputs, {"schema": 1, "slots": {slot: {
        "preset": str(preset), "srt": transcript.name, "recording_sha256": media.sha(recording),
        "script_sha256": packet["script_sha256"]}}})
    entry = Path(cli.__file__).resolve().parents[1] / "cli.py"
    base = [sys.executable, "-B", "-X", "utf8", str(entry), "automarketing", "--workspace", str(root)]
    settings = ["--campaign", CAMPAIGN, "--start", "2026-11-30", "--companion", str(companion)]
    selection = ["week-run", *settings, "--slot", slot, "--slot", article,
                 "--thc-inputs", str(inputs), "--stage-drafts", "--background"]
    commands = []

    def cli_process(*argv, code=0):
        result = subprocess.run([*base, *argv], cwd=REPO, capture_output=True, encoding="utf-8",
                                timeout=30, **media.launch_options())
        assert result.returncode == code, (result.stdout, result.stderr)
        commands.append({"argv": [*base, *argv], "exit_code": result.returncode})
        atomic_json(root/"background-commands.json", commands)
        return json.loads(result.stdout if code == 0 else result.stderr)

    def wait_for_state(expected, status_args):
        deadline = time.monotonic() + 180
        while time.monotonic() < deadline:
            result = cli_process(*status_args)
            if result["state"] == expected:
                return result
            assert result["state"] in ("QUEUED", "RUNNING"), result
            time.sleep(.5)
        raise AssertionError("The detached worker did not finish before the acceptance deadline.")

    first = cli_process(*selection)
    assert first["state"] in ("QUEUED", "RUNNING")
    run_id = first["run_id"]
    status_args = ["week-status", "--campaign", CAMPAIGN, "--run", run_id]
    # The submitter has exited by the time this separate process observes the job.
    after_submit = cli_process(*status_args)
    assert after_submit["state"] in ("QUEUED", "RUNNING")
    duplicate = cli_process(*selection)
    for key in ("run_id", "attempt_id", "launcher_pid"):
        assert duplicate[key] == first[key], key
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        active = cli_process(*status_args)
        if active["progress"]["items"][0]["status"] == "RUNNING":
            break
        assert active["state"] in ("QUEUED", "RUNNING"), active
        time.sleep(.25)
    else:
        raise AssertionError("The video slot did not enter RUNNING.")
    pause_args = ["week-pause", "--campaign", CAMPAIGN, "--run", run_id]
    request = cli_process(*pause_args)
    assert request["pause_target_attempt"] == first["attempt_id"]
    assert request["state"] == "PAUSED" or request["pause_requested"]
    assert cli_process(*pause_args)["state"] in ("RUNNING", "PAUSED")
    paused = wait_for_state("PAUSED", status_args)
    assert paused["worker_pid"] > 0 and paused["attempt_id"] == first["attempt_id"]
    assert paused["progress"]["paused_before_slot"] == article
    video, untouched = paused["progress"]["items"]
    assert video["edit"]["status"] == "NEEDS_REVIEW" and video["edit"]["pickups"]
    assert untouched == {"slot": article, "status": "PENDING"}
    assert not Path(paused["progress"]["calendar"]).exists()
    replay_paused = cli_process(*selection)
    assert replay_paused["state"] == "PAUSED" and replay_paused["attempt_id"] == first["attempt_id"]
    continuation = cli_process("week-run", *settings, "--resume", run_id)
    assert continuation["attempt_id"] != first["attempt_id"]
    finished = wait_for_state("COMPLETED", status_args)
    assert cli_process(*pause_args)["state"] == "COMPLETED"
    assert finished["result_status"] == "NEEDS_ATTENTION"
    assert cli_process(*selection)["attempt_id"] == finished["attempt_id"]
    retested, text = finished["progress"]["items"]
    assert retested["edit"]["export_id"] == video["edit"]["export_id"]
    assert text["handoff_status"] == "PARTIAL"
    calendar = Path(finished["progress"]["calendar"])
    before = load_json(calendar)["posts"]
    post, = before
    assert len(post["targets"]) == 1 and not post["targets"][0]["publishAt"]

    # Simulate a process loss after its checkpoint was persisted. No live worker is terminated.
    worker_file = Path(finished["log"]).with_name("worker.json")
    stopped = load_json(worker_file)
    stopped["state"] = "RUNNING"
    atomic_json(worker_file, stopped)
    assert cli_process(*status_args)["state"] == "INTERRUPTED"
    wrong_settings = [*settings[:-1], str(root)]
    cli_process("week-run", *wrong_settings, "--resume", run_id, code=2)
    retried = cli_process("week-run", *settings, "--resume", run_id)
    assert retried["run_id"] == run_id and retried["attempt_id"] != first["attempt_id"]
    resumed = wait_for_state("COMPLETED", status_args)
    assert resumed["progress"]["attempt"] == 3
    assert resumed["progress"]["items"][0]["edit"]["export_id"] == video["edit"]["export_id"]
    assert resumed["progress"]["items"][0]["edit"]["master_sha256"] == media.sha(video["edit"]["mp4"])
    assert load_json(calendar)["posts"] == before
    assert len(list((root/"edits").glob("*/receipt.json"))) == 1
    report = {"scope": "TEST_BRIEF", "after_submit_exit": after_submit["state"], "run_id": run_id,
              "same_attempt_on_duplicate": True, "same_export_after_resume": True, "simulated_worker_loss": True,
              "same_local_draft": post["id"], "paused": paused, "before_retry": finished, "after_retry": resumed,
              "public_posts": 0}
    atomic_json(root/"week-background-acceptance.json", report)
    return report


def demo_fixture(root, slot):
    from style_quality_trajectory import synthetic

    capture = root / "development-screen.mp4"
    synthetic(capture, "blue", screen=True)
    sha = media.sha(capture)
    return dict(id="correct-demo", role="screen_recording", file=str(capture),
                source_sha256=sha, episodes=[slot], demonstrates="save",
                rights={"output": True}, permission_evidence="Synthetic development fixture. Local test only.",
                technical_fixture=True, data_class="real_screen",
                anchors=dict(target=.2, contact=.6, result=.9, contact_point=[137,146],
                             target_roi=[60,90,200,210], result_roi=[75,330,195,165]))


def exercise_local_repair(root, call, args, slot, plan):
    original = call("presenter-edit", *args)
    assert original["status"] == "REVIEWABLE_NO_DESTINATION" and len(original["pickups"]) == 1
    scene, = [beat["id"] for beat in plan["scenes"] if beat["requires_proof"]]
    base_args = ["--slot", slot, "--export", original["export_id"], "--sha256", original["master_sha256"]]
    component = root / "replacement-component.json"
    proof = demo_fixture(root, slot)
    atomic_json(component, proof)
    repair_args = [*base_args, "--job", original["job_id"], "--scene", scene, "--component", component]
    state = Path(original["workspace"]) / "workspace.json"
    call("presenter-draft-repair", *repair_args, error="Record REVISE")
    review = root / "review.json"
    atomic_json(review, dict(verdict="REVISE", reviewer="Simulated fixture reviewer",
                            note="00:06.2 · Quay rõ thao tác lưu và màn hình xác nhận.", checks={}))
    original_review = call("presenter-draft-review", *base_args, "--review", review)["review"]
    before = load_json(state)
    old, = before["exports"]
    call("presenter-draft-repair", *base_args[:-1], "0" * 64, *repair_args[len(base_args):],
         error="exact MP4 SHA-256")
    late = {**proof, "anchors": {**proof["anchors"], "result": 2.45}}
    atomic_json(component, late)
    call("presenter-draft-repair", *repair_args, error="Readable result would overlap")
    assert load_json(state)["exports"] == before["exports"]
    atomic_json(component, proof)

    event = Store.event

    def interrupt_registration(store, cid, kind, payload):
        if kind == "presenter.edit_rendered" and payload.get("repair"):
            raise ValueError("Simulated interruption after native export")
        return event(store, cid, kind, payload)

    with patch.object(Store, "event", interrupt_registration):
        call("presenter-draft-repair", *repair_args, error="Simulated interruption")
    assert len(load_json(state)["exports"]) == 2
    call("presenter-edit", *args, error="Finish registering the local repair")
    repaired = call("presenter-draft-repair", *repair_args)
    replay = call("presenter-draft-repair", *repair_args)
    assert repaired["status"] == "REVIEWABLE_NO_DESTINATION" and repaired["review_required"]
    assert not repaired["replayed"] and replay["replayed"] and not repaired["pickups"]
    assert repaired["export_id"] == replay["export_id"] != original["export_id"]
    assert repaired["master_sha256"] == replay["master_sha256"] != original["master_sha256"]
    assert call("presenter-edit", *args)["export_id"] == repaired["export_id"]
    call("presenter-draft-review", *base_args, error="exact MP4 SHA-256")
    new_args = ["--slot", slot, "--export", repaired["export_id"], "--sha256", repaired["master_sha256"]]
    assert call("presenter-draft-review", *new_args)["review"] is None

    _, new = load_json(state)["exports"]
    assert new["verdict"] == "NEEDS_REVIEW"
    assert presenter_edit.saved_draft_decision(Path(old["folder"]), old["sha256"]) == original_review
    assert media.sha(original["mp4"]) == original["master_sha256"]
    assert media.sha(repaired["mp4"]) == repaired["master_sha256"]
    assert len(repaired["repair"]["reused_rounds"]) > 1
    for filename in ("captions.srt", "voice.wav"):
        assert media.sha(Path(old["folder"]) / filename) == media.sha(Path(new["folder"]) / filename)
    media.ff("-xerror", "-i", repaired["mp4"], "-map", "0:v", "-map", "0:a", "-f", "null", "-")
    profile = load_json(Path(repaired["qc"]).parent / "render-project.json")["plan"]
    demo, = [item for item in profile["proof"] if media.sha(item["file"]) == proof["source_sha256"]]
    assert demo["end"] > demo["start"]
    with closing(Store(root, readonly=True)) as store:
        assert store.db.execute("SELECT count(*) FROM release").fetchone()[0] == 0
        repairs = store.db.execute("SELECT count(*) FROM event WHERE kind='presenter.edit_rendered' "
                                   "AND json_extract(payload,'$.repair.id') IS NOT NULL").fetchone()[0]
        assert repairs == 1
    dashboard = Path(replay["dashboard"]).read_text(encoding="utf-8")
    assert f'thc-draft-{new["id"]}' in dashboard and f'thc-draft-{old["id"]}' not in dashboard
    result = dict(scope="TEST_BRIEF synthetic camera and screen", before=original, after=repaired,
                  review_status=new["verdict"], historical_review=original_review, resumed_after_interruption=True,
                  exact_duplicate_replayed=True, export_count=2, repair_events=1, release_count=0,
                  matching_voice_and_srt=True, full_decode=True)
    atomic_json(root / "local-repair-verification.json", result)
    return result


def exercise_local_draft_handoff(root, call, companion, edit_args, repair):
    repaired = repair["after"]
    slot = repaired["slot"]
    scene = repaired["repair"]["scene"]
    target = "facebook_page:QuanTechCap"
    calendar = root / "account-check.json"
    account = dict(platform="facebook_page", account="QuanTechCap", enabled=True, session="verified")
    atomic_json(calendar, dict(posts=[], accounts=[{**account, "account":"Quantechcap"}]))
    base = ["--slot", slot, "--export", repaired["export_id"], "--sha256", repaired["master_sha256"]]
    opts = ["--calendar", calendar, "--operator", "Local harness", "--reason", "Prove a route without allocated TikTok."]
    command = "presenter-draft-handoff"
    call(command, *base, *opts, "--destination", "tiktok:QuantechCap", error="permitted for this slot")
    call(command, *base, *opts, "--destination", target, error="CASE_MISMATCH")
    atomic_json(calendar, dict(posts=[], accounts=[account]))
    calendar_sha = media.sha(calendar)
    original = repair["before"]
    call(command, "--slot", slot, "--export", original["export_id"], "--sha256", original["master_sha256"],
         *opts, "--destination", target, error="current local THC draft")
    args = [*base, *opts, "--destination", target]

    with patch.object(native, "adopt", side_effect=ValueError("Simulated stop after the saved route")):
        call(command, *args, error="Simulated stop")
    routed = call("presenter-brief", "--slot", slot)
    assert routed.get("version") is None
    route = routed["route"]
    assert route["destinations"] == [target] and route["missing_accounts"] == ["tiktok:Dương QuantechCap"]
    output = call(command, *args)
    assert output == call(command, *args)
    assert output["status"] == "AUTO_CHECK_PENDING"
    assert media.sha(output["mp4"]) == media.sha(repaired["mp4"]) == repaired["master_sha256"]
    version = output["version"]
    assert call("presenter-edit", *edit_args)["version"] == version
    version_args = ["--version", version]
    checked = call("week-produce", "--slot", slot, "--companion", companion)
    assert (checked["version"], checked["decision"]) == (version, "REWORK")
    finding = {item["rule"] for item in checked["feedback"]}
    assert {"native.demo_evidence", "native.audio_review"} <= finding
    assert call("handoff", *version_args, "--companion", companion, "--drafts-only")["companion"]["rows"] == []
    scope = [*version_args, "--scene", scene]
    request = call("presenter-demo-check", *scope, "--thc-workspace", repaired["workspace"])["demo_request"]
    assert request["scope"] == "fixture"
    assert request["capture_sha256"] == repaired["repair"]["component_sha256"]
    review = dict(request_sha256=request["request_sha256"], reviewer="Harness fixture", reviewer_kind="fixture",
                  observations={role: dict(result="VISIBLE", note="Synthetic local scenario.")
                                for role in ("control", "action", "result")})
    visible = root / "visible-demo.json"
    failed = root / "obscured-demo.json"
    atomic_json(visible, review)
    atomic_json(failed, {**review, "observations": {**review["observations"],
                "result": {"result":"FAILED", "note":"Simulated unreadable result."}}})
    call("presenter-demo-check", *scope, "--review", visible)
    exercise_repaired_handoff(root, call, companion, slot, version, scene, visible, failed, edit_args,
                              waiting=(), continue_listening=False)
    downstream = load_json(root / "repaired-handoff.json")
    assert downstream["master_sha256"] == repaired["master_sha256"]
    assert media.sha(calendar) == calendar_sha
    assert len(load_json(Path(repaired["workspace"]) / "workspace.json")["exports"]) == 2
    with closing(Store(root, readonly=True)) as store:
        assert store.db.execute("SELECT count(*) FROM release").fetchone()[0] == 1
        assert store.db.execute("SELECT count(*) FROM event WHERE kind='presenter.route_configured'").fetchone()[0] == 1
        assert store.db.execute("SELECT count(*) FROM event WHERE kind='publish.granted'").fetchone()[0] == 0
    evidence = {"scope": "TEST_BRIEF synthetic camera/clip and simulated ASR/editorial observations",
                "handoff": output, "checks_before_new_evidence": sorted(finding), "downstream": downstream,
                "recovered_after_route_commit": True, "account_calendar_unchanged": True,
                "route_receipts": 1, "releases": 1, "export_count": 2}
    atomic_json(root / "local-draft-handoff-verification.json", evidence)
    return evidence


def exercise_proof(root, call, args, slot, plan):
    baseline = call("presenter-edit", *args)
    assert baseline["status"] == "NEEDS_REVIEW" and len(baseline["pickups"]) == 1, baseline
    scene, = [beat for beat in plan["scenes"] if beat["requires_proof"]]
    proof = demo_fixture(root, slot)
    sha = proof["source_sha256"]
    late = {**proof, "id": "a-result-too-late", "anchors": {**proof["anchors"], "result": 2.45}}
    catalog = root / "components.json"
    wrong = {**proof, "source_sha256": "0" * 64}
    atomic_json(catalog, {"components": [wrong]})
    full_args = [*args, "--components", catalog]
    call("presenter-edit", *full_args, "--prepare-only", error="Component file is unavailable or changed")
    atomic_json(catalog, {"components": [proof, late]})
    prepared = call("presenter-edit", *full_args, "--prepare-only")
    assert prepared["job_id"] != baseline["job_id"]
    result = call("presenter-edit", *full_args)
    assert result["status"] == "NEEDS_REVIEW" and not result["pickups"], result
    selected, = result["selected_components"]
    assert selected["component"] == proof["id"] and selected["component_sha256"] == sha
    atomic_json(catalog, {"components": [late, proof]})
    repeated = call("presenter-edit", *full_args)
    assert repeated["master_sha256"] == result["master_sha256"] != baseline["master_sha256"]
    assert repeated["export_id"] == result["export_id"]
    for delivery in (baseline, result):
        state = load_json(Path(delivery["workspace"]) / "workspace.json")
        assert len(state["exports"]) == 1
    state = load_json(Path(result["workspace"]) / "workspace.json")
    decision = next(d for d in state["auto_runs"][result["run_id"]]["episodes"][0]["decisions"]
                    if d.get("beat") == scene["id"])
    assert decision["excluded"][0]["id"] == late["id"]
    assert "Readable result would overlap" in decision["excluded"][0]["reasons"][0]
    asset = state["assets"][decision["asset"]]
    assert media.sha(asset["path"]) == sha and state["exports"][0]["verdict"] == "NEEDS_REVIEW"
    export_folder = Path(state["exports"][0]["folder"])
    project = load_json(export_folder / "render-project.json")
    matched, = [row for row in project["plan"]["proof"] if media.sha(row["file"]) == sha]
    assert matched["anchors"]["result_roi_source"] == proof["anchors"]["result_roi"]
    assert matched["anchors"]["result_roi"] == [225,990,585,495], matched
    assert matched["caption_result_at"] == scene["start"] + proof["anchors"]["result"]
    gate = call("autocheck", "--version", result["version"])["autocheck"]
    assert gate["decision"] != "PASS"
    report = dict(scope="TEST_BRIEF", baseline=baseline, with_demo=result, rejected_candidate=decision["excluded"][0],
                  scene=scene, source_sha256=sha, reused_export=True, autocheck=gate["decision"],
                  commands=str(root/"commands.json"))
    atomic_json(root / "presenter-proof-acceptance.json", report)
    return report


def exercise_repair(root, call, args, slot, plan, companion=None):
    baseline = call("presenter-edit", *args)
    assert baseline["status"] == "NEEDS_REVIEW" and len(baseline["pickups"]) == 1, baseline
    baseline_gate = call("autocheck", "--version", baseline["version"])["autocheck"]
    inbox = call("feedback", "--version", baseline["version"], "--team", "AutoVideo")["feedback"]
    ticket, = [finding for finding in inbox if finding["rule"] == "scene.pickup"]
    scene, = [beat for beat in plan["scenes"] if beat["requires_proof"]]
    assert ticket["location"] == scene["id"]
    assert ticket["master_ranges"] == [[round(scene["start"], 3), round(scene["end"], 3)]]
    assert ticket["decision_id"] == baseline_gate["fingerprint"]
    work = Path(baseline["workspace"])
    state = work / "workspace.json"
    before = load_json(state)
    source_export, = before["exports"]
    base = before["auto_runs"][baseline["run_id"]]["episodes"][0]
    repair = ticket["thc_repair"]
    binding = repair["patch"]["demo"]
    assert binding == dict(export=source_export["id"], sha256=source_export["sha256"], beat=scene["id"])
    assert repair["revision"] == source_export["revision"]
    proof = demo_fixture(root, slot)
    patch_file = root / "repair.json"
    opts = ["--workspace", str(work), "--run", baseline["run_id"], "--json"]
    revise = ["revise", *opts, "--episode", slot, "--revision", str(repair["revision"]),
              "--patch", str(patch_file), "--request-id", "demo-repair-fixture-1"]
    cli_log = []

    def thc(argv, error=None):
        command = [sys.executable, "-B", "-X", "utf8", "app/cli.py", *argv]
        process = subprocess.run(command, cwd=REPO, capture_output=True, text=True, encoding="utf-8",
                                 timeout=140, **media.launch_options())
        value = json.loads(process.stdout)
        cli_log.append(dict(argv=argv, exit_code=process.returncode))
        atomic_json(root / "repair-commands.json", cli_log)
        if error:
            assert process.returncode == 3 and error in value.get("error", ""), value
        else:
            assert process.returncode == 0, (value, process.stderr)
        return value

    atomic_json(patch_file, {"demo": {**binding, "sha256": "0"*64, "component": proof}})
    thc(revise, error="current settled export")
    late = {**proof, "anchors": {**proof["anchors"], "result": 2.45}}
    atomic_json(patch_file, {"demo": {**binding, "component": late}})
    thc(revise, error="Readable result would overlap")
    rejected = load_json(state)
    assert before["exports"] == rejected["exports"] and before["jobs"] == rejected["jobs"]
    atomic_json(patch_file, {"demo": {**binding, "component": proof}})
    staged = thc(revise)
    assert staged["status"] == "DRAFT" and staged["revision"] == source_export["revision"]+1
    assert len(load_json(state)["exports"]) == 1
    assert thc(revise)["replayed"]
    atomic_json(patch_file, {"demo": {**binding, "component": late}})
    thc(revise, error="different patch")
    atomic_json(patch_file, {"demo": {**binding, "component": proof}})
    repaired, = thc(["resume", *opts])["episodes"]
    replayed, = thc(["resume", *opts])["episodes"]
    assert repaired["status"] == "NEEDS_REVIEW" and not repaired["pickups"] and not repaired["draft"], repaired
    assert replayed["export_id"] == repaired["export_id"] and len(load_json(state)["exports"]) == 2
    assert thc(revise)["replayed"]
    assert repaired["job"] == base["job"] and repaired["master_sha256"] != source_export["sha256"]
    assert media.sha(baseline["mp4"]) == source_export["sha256"]
    assert repaired["history"][-1]["export_id"] == source_export["id"]
    frozen = load_json(state)
    after_export = frozen["exports"][-1]
    assert after_export["verdict"] == "NEEDS_REVIEW"
    before_rounds = {r["round"]: r for r in base["preview_paths"]}
    after_rounds = {r["round"]: r for r in repaired["preview_paths"]}
    assert set(staged["reused_rounds"]) == before_rounds.keys() & after_rounds.keys()
    assert all(before_rounds[rid] == preview for rid, preview in after_rounds.items() if rid in before_rounds)
    assert set(after_rounds) - set(before_rounds) == {staged["prepared_round"]}
    assert len(staged["reused_rounds"]) > 1

    original_plan = load_json(Path(source_export["folder"]) / "render-project.json")["plan"]
    repaired_plan = load_json(Path(after_export["folder"]) / "render-project.json")["plan"]
    for key in ("keep","captions","music"):
        assert original_plan.get(key) == repaired_plan.get(key), key
    for filename in ("captions.srt","voice.wav"):
        assert media.sha(Path(source_export["folder"]) / filename) == media.sha(Path(after_export["folder"]) / filename)
    matched, = [row for row in repaired_plan["proof"] if media.sha(row["file"]) == proof["source_sha256"]]
    assert [matched["start"],matched["end"]] == [scene["start"],scene["end"]]
    adoption = ["--slot", slot, "--thc-workspace", work, "--export", repaired["export_id"],
                "--sha256", repaired["master_sha256"]]
    new_version = call("adopt-thc", *adoption)["version"]
    assert new_version != baseline["version"]
    assert call("presenter-brief", "--slot", slot)["version"] == new_version
    assert call("adopt-thc", *adoption)["version"] == new_version
    def open_pickups():
        return [item for item in call("feedback", "--team", "AutoVideo")["feedback"]
                if item["rule"] == "scene.pickup"]
    assert open_pickups() == [ticket]
    new_gate = call("autocheck", "--version", new_version)["autocheck"]
    assert new_gate["decision"] != "PASS" and not any(f["rule"] == "scene.pickup" for f in new_gate["feedback"])
    assert not open_pickups()
    reviewed = call("feedback", "--version", baseline["version"], "--team", "AutoVideo")["feedback"]
    resolved, = [item for item in reviewed if item["rule"] == "scene.pickup"]
    assert resolved["state"] == "RESOLVED" and resolved["resolved_by"] == new_version
    assert "thc_repair" not in resolved
    pending_demo, = [f for f in new_gate["feedback"] if f["rule"] == "native.demo_evidence"]
    assert pending_demo["location"] == scene["id"]
    assert pending_demo["observed"]["evidence"] == "UNREVIEWED"
    assert pending_demo["master_ranges"] == ticket["master_ranges"]
    assert call("autocheck", "--version", new_version)["autocheck"]["fingerprint"] == new_gate["fingerprint"]
    assert not open_pickups()
    head = load_json(root/"campaigns"/CAMPAIGN/"feedback/AutoVideo.json")
    assert all(item["rule"] != "scene.pickup" for item in head["open"])
    scope = ["--version", new_version, "--scene", scene["id"]]
    call("presenter-demo-check", "--version", baseline["version"], "--scene", scene["id"],
         "--thc-workspace", work, error="no bound demo")
    request = call("presenter-demo-check", *scope, "--thc-workspace", work)["demo_request"]
    assert request["scope"] == "fixture" and request["capture_sha256"] == proof["source_sha256"]
    assert request["master_range"] == ticket["master_ranges"][0]
    assert len(request["cues"]) == 2
    assert call("presenter-demo-check", *scope, "--thc-workspace", work)["demo_request"] == request
    observations = {name: dict(result="VISIBLE", note="Simulated fixture observation of the paired frames.")
                    for name in ("control","action","result")}
    review_file = root / "demo-review-submission.json"
    review = dict(request_sha256=request["request_sha256"], reviewer="Harness fixture",
                  reviewer_kind="fixture", observations=observations)
    atomic_json(review_file, {**review, "reviewer_kind":"human"})
    call("presenter-demo-check", *scope, "--review", review_file, error="Record a visible or failed")
    atomic_json(review_file, review)
    call("presenter-demo-check", "--version", new_version, "--scene", "another-scene",
         "--review", review_file, error="belongs to a different scene")
    call("presenter-demo-check", "--version", baseline["version"], "--scene", scene["id"],
         "--review", review_file, error="Prepare the scene review")
    sample = Path(request["request"]).with_name("result-master.png")
    original_sample = sample.read_bytes()
    try:
        sample.write_bytes(b"tampered fixture frame")
        call("presenter-demo-check", *scope, "--review", review_file, error="paired scene frame has changed")
    finally:
        sample.write_bytes(original_sample)
    approved = call("presenter-demo-check", *scope, "--review", review_file)
    assert approved["demo_review"]["verdict"] == "PASS"
    assert call("presenter-demo-check", *scope, "--review", review_file) == approved
    remaining = {f["rule"] for f in approved["autocheck"]["feedback"]}
    assert "native.demo_evidence" not in remaining and "native.audio_review" in remaining
    assert approved["autocheck"]["decision"] == "REWORK"
    assert any(f["rule"] == "native.demo_evidence" for f in
               call("autocheck", "--version", baseline["version"])["autocheck"]["feedback"])
    failed_review_file = root / "demo-review-result-obscured.json"
    atomic_json(failed_review_file, {**review, "observations":{
        **observations, "result":{"result":"FAILED", "note":"Simulated unreadable result."}
    }})
    failed = call("presenter-demo-check", *scope, "--review", failed_review_file)
    assert failed["demo_review"]["verdict"] == "REWORK"
    failure, = [f for f in failed["autocheck"]["feedback"] if f["rule"] == "native.demo_evidence"]
    assert failure["location"] == scene["id"] and "result" in failure["observed"]["failed"]
    final = call("presenter-demo-check", *scope, "--review", review_file)
    assert final["demo_review"]["receipt"] > approved["demo_review"]["receipt"]
    report = dict(scope="TEST_BRIEF", original=baseline, repaired=repaired, staged=staged, scene=scene,
                  ticket=ticket,
                  new_version=new_version, previous_autocheck=baseline_gate["decision"],
                  new_autocheck=new_gate["decision"], old_ticket_before_check="OPEN",
                  old_ticket_after_check=resolved,
                  demo_required_before_review=pending_demo, demo_request=request, demo_review=final["demo_review"],
                  failed_demo_receipt=failed["demo_review"]["receipt"], remaining_rules=sorted(remaining),
                  native_exports=2, repaired_export_reused=True)
    atomic_json(root / "presenter-demo-repair.json", report)
    if companion:
        exercise_repaired_handoff(root, call, companion, slot, new_version, scene["id"], review_file,
                                  failed_review_file, args)
    return report


def exercise_repaired_handoff(root, call, companion, slot, version, scene, passed_review, failed_review, edit_args,
                               waiting=("youtube:QuanTechCap", "tiktok:Dương QuantechCap"), continue_listening=True):
    import asr_setup
    import speech
    from automarketing import companions, presenter_demo, presenter_listen

    target = "facebook_page:QuanTechCap"
    cid = CAMPAIGN
    folder = root/"campaigns"/cid/"versions"/version
    master_sha = media.sha(folder/"video.mp4")
    version_args = ["--version", version]
    handoff_args = [*version_args, "--companion", companion, "--drafts-only"]
    when = (datetime.now(timezone.utc) + timedelta(minutes=30)).isoformat(timespec="seconds")
    freeze_args = [*version_args, "--destination", target, "--when", when]
    rights = root/"fixture-rights.json"
    atomic_json(rights, dict(sha256=master_sha, basis="owned", destinations=[target],
                             operator="Harness fixture", evidence="Synthetic source for local regression only."))
    call("week-produce", "--slot", slot, "--companion", companion)
    call("rights-import", *version_args, "--file", rights)
    assert call("handoff", *handoff_args)["companion"]["rows"] == []
    call("publication-freeze", *freeze_args, error="yêu cầu sửa trước khi bàn giao")

    # The encoded MP4 contains a tone. Stub only the ASR provider to exercise the downstream positive contract.
    model = root/"fixture-asr"
    model.mkdir()
    for name in ("config.json", "model.bin", "tokenizer.json", "vocabulary.txt"):
        atomic_text(model/name, "ASR test double")
    words = presenter_edit.caption_cues((folder/"captions.srt").read_text(encoding="utf-8-sig"))

    def fixture_asr(_work, source, *, language, backend, use_cache):
        assert language == "vi" and not use_cache and backend["model"] == str(model)
        assert Path(source["path"]) == folder/"video.mp4" and media.sha(source["path"]) == master_sha
        return dict(language="vi", words=words, source_sha256=master_sha, cache_hit=False,
                    worker_sha256=media.sha(Path(__file__)), model_files={},
                    runtime_versions={"fixture": "Simulated ASR from SRT. Actual audio is synthetic tone."})

    with patch.object(asr_setup, "configuration", return_value={"model":str(model)}), \
            patch.object(speech, "load_or_transcribe", side_effect=fixture_asr):
        audio = call("presenter-audio-check", *version_args, "--asr-workspace", root)
    assert audio["audio"]["verdict"] == "MATCH"
    assert audio["autocheck"]["destinations"][target]["decision"] == "PASS", audio["autocheck"]["feedback"]

    first = call("handoff", *handoff_args)["companion"]
    assert len(first["rows"]) == 1 and not first["rejected"], first
    assert set(first["waiting"]) == set(waiting)
    calendar = Path(first["calendar"])
    post, = load_json(calendar)["posts"]
    assert media.sha(post["videoPath"]) == master_sha and post["targets"][0].get("publishAt") is None
    assert post["targets"][0]["status"] in {"ready", "awaiting_review"}
    calendar_sha = media.sha(calendar)
    package = call("publication-freeze", *freeze_args)["publication"]
    assert package["snapshot"]["asset_sha256"] == master_sha

    def fixture_review(package, run_id):
        submission = {key:package[key] for key in ("payload_hash","technical_fingerprint","rubric_version","prompt_sha256")}
        observations = {
            role: dict(result="PASS", evidence="Simulated observation for local regression only.", sha256=area["sha256"],
                       **({"intervals":[[0,area["duration"]]]} if "duration" in area else {}))
            for role, area in package["required_coverage"].items()
        }
        path = root/(run_id+".json")
        atomic_json(path, dict(submission, run_id=run_id, reviewer_type="agent", reviewer="Harness fixture",
                               model="test-double", findings=[], observations=observations))
        return path

    older_review = fixture_review(package, "fixture-editorial-before")
    assert call("autotest-review", "--file", older_review)["review"]["verdict"] == "PASS"
    # Simulate a process stop after the new receipt is committed, before the AutoCheck report is refreshed.
    with closing(Store(root)) as store:
        blocked_receipt = presenter_demo.record(store, cid, version, scene, load_json(failed_review))
    assert blocked_receipt["verdict"] == "REWORK"
    submitted = {**post, "targets":[{**t, "publishAt":None} for t in post["targets"]]}
    stale = companions.call_node(companion, "checked-stage", root/"companion"/cid,
                                 {"posts":[submitted], "calendar":str(calendar)})
    assert stale["rows"] == [] and len(stale["rejected"]) == 1
    assert "Biên nhận kiểm demo đã đổi" in stale["rejected"][0]["reason"], stale
    assert media.sha(calendar) == calendar_sha
    call("publication-freeze", *freeze_args, error="gói đã đổi")
    assert call("handoff", *handoff_args)["companion"]["rows"] == []
    call("publication-freeze", *freeze_args, error="yêu cầu sửa trước khi bàn giao")

    restored = call("presenter-demo-check", *version_args, "--scene", scene, "--review", passed_review)
    assert restored["demo_review"]["verdict"] == "PASS"
    final_package = call("publication-freeze", *freeze_args)["publication"]
    assert final_package["payload_hash"] == package["payload_hash"]
    assert final_package["technical_fingerprint"] != package["technical_fingerprint"]
    call("autotest-review", "--file", older_review, error="older technical check")
    final_review = call("autotest-review", "--file",
                        fixture_review(final_package, "fixture-editorial-after"))["review"]
    assert final_review["verdict"] == "PASS"
    staged = call("handoff", *handoff_args)["companion"]
    assert staged["rows"] == first["rows"] and not staged["rejected"], staged
    assert call("handoff", *handoff_args)["companion"] == staged
    final_post, = load_json(calendar)["posts"]
    assert final_post["autoCheck"]["fingerprint"] == final_package["technical_fingerprint"]
    final_target, = final_post["targets"]
    scheduled = int(bool(final_target.get("publishAt")))
    published = int(final_target["status"] == "published" or bool(final_target.get("url")))
    assert not scheduled and not published
    assert media.sha(final_post["videoPath"]) == master_sha
    live_gate = """
import {readFile} from 'node:fs/promises';
const [gate, calendar] = process.argv.slice(1);
const {verifyAutoCheck} = await import(gate);
const [post] = JSON.parse(await readFile(calendar, 'utf8')).posts;
try {
  await verifyAutoCheck(post, calendar, post.targets[0], true);
  throw new Error('Test brief incorrectly allowed live submission.');
} catch (error) {
  if (!error.message.includes('Bộ thử chỉ dùng trong lịch cục bộ')) throw error;
  console.log(error.message);
}
"""
    live_denied = subprocess.run(
        ["node", "--input-type=module", "-e", live_gate,
         (companion.resolve()/"src"/"automarketing-gate.mjs").as_uri(), str(calendar)],
        capture_output=True, encoding="utf-8", check=True, timeout=30,
    ).stdout.strip()
    atomic_json(root/"repaired-handoff.json", dict(
        scope="TEST_BRIEF", note="Actual synthetic FFmpeg MP4. ASR and editorial judgments simulated.",
        version=version, master_sha256=master_sha, calendar=str(calendar), local_rows=staged["rows"],
        waiting=staged["waiting"], blocked_receipt=blocked_receipt["receipt"], stale_gate=stale,
        first_fingerprint=package["technical_fingerprint"], final_fingerprint=final_package["technical_fingerprint"],
        payload_hash=final_package["payload_hash"], editorial_event=final_review["event"],
        latest_demo_receipt=restored["demo_review"]["receipt"], live_submission_denied=live_denied,
        scheduled=scheduled, published=published))
    if not continue_listening:
        return

    # A Whisper insertion may be emitted with coincident start and end timestamps.
    anchor = words[0]["end"]
    words = [words[0], {"text": "thêm", "start": anchor, "end": anchor}, *words[1:]]
    with patch.object(asr_setup, "configuration", return_value={"model":str(model)}), \
            patch.object(speech, "load_or_transcribe", side_effect=fixture_asr):
        mismatch = call("presenter-audio-check", *version_args, "--asr-workspace", root, expected_exit=2)
    assert mismatch["audio"]["verdict"] == "REWORK"
    assert call("handoff", *handoff_args)["companion"]["rows"] == []
    request = call("presenter-listen", *version_args)["listen_request"]
    call("presenter-pickup", *version_args, error="A current listening review must confirm")
    duration = request["request"]["duration_seconds"]
    group, = request["request"]["groups"]
    span = request["request"]["groups"][group]["listen_range_seconds"]
    assert span[0] < anchor < span[1]

    def listen_form(request, name, intervals, result):
        path = root/(name+".json")
        submission = {**request["form"], "reviewer":"Harness fixture only", "heard_intervals":intervals,
                      "decisions":{group:{"result":result,"note":"Simulated listening decision."}}}
        atomic_json(path, submission)
        return path

    partial = listen_form(request,"fixture-listen-partial",[span],"MATCHES_SCRIPT")
    unfinished = call("presenter-listen", *version_args, "--review", partial)
    assert unfinished["listen_review"]["verdict"] == "INCONCLUSIVE"
    assert unfinished["autocheck"]["destinations"][target]["decision"] == "REWORK"
    latest_request = call("presenter-listen", *version_args)["listen_request"]
    split = (span[0]+span[1])/2
    complete = listen_form(latest_request,"fixture-listen-full",[[0,split],[split,duration]],"MATCHES_SCRIPT")
    listened = call("presenter-listen", *version_args, "--review", complete)
    assert listened["listen_review"]["verdict"] == "MATCH"
    assert call("presenter-listen", *version_args, "--review", complete)["listen_review"] == listened["listen_review"]
    assert listened["autocheck"]["presenter_audio"]["listening_receipt"] == listened["listen_review"]["receipt"]
    assert listened["autocheck"]["destinations"][target]["decision"] == "PASS"
    recovered = call("handoff", *handoff_args)["companion"]
    assert recovered["rows"] == staged["rows"] and not recovered["rejected"]
    rehearse_args = [*version_args, "--batch", "thc-listening-rehearsal"]
    call("rehearse", *rehearse_args, "--destination", "youtube:QuanTechCap", error="requested rehearsal destination")
    rehearsal = call("rehearse", *rehearse_args)["rehearsal"]
    assert call("rehearse", *rehearse_args, "--destination", target)["rehearsal"] == rehearsal
    assert rehearsal["simulated_confirmations"] == 1 and rehearsal["public_confirmations"] == 0
    with closing(Store(root)) as store:
        exposure, = store.db.execute("SELECT b.release,d.dest,d.status,d.attempts FROM batch b "
                                     "JOIN destination d ON d.campaign=b.campaign AND d.batch=b.id WHERE b.campaign=?",
                                     (cid,)).fetchall()
        assert tuple(exposure) == (version,target,"PUBLISHED_TEST",1)
        simulated_readings = [json.loads(item[0]) for item in store.db.execute(
            "SELECT payload FROM measurement WHERE campaign=? ORDER BY rowid",(cid,))]
        assert [(item["metric"],item["value"],item["kind"]) for item in simulated_readings] == [
            ("views",120,"fixture"),("verified_community_joins",None,"unavailable")]
    revised_package = call("publication-freeze", *freeze_args)["publication"]
    assert revised_package["payload_hash"] == final_package["payload_hash"]
    assert revised_package["technical_fingerprint"] != final_package["technical_fingerprint"]

    current_post, = load_json(calendar)["posts"]
    calendar_sha = media.sha(calendar)
    latest_request = call("presenter-listen", *version_args)["listen_request"]
    wrong = listen_form(latest_request,"fixture-listen-needs-edit",[span],"DIFFERS_FROM_SCRIPT")
    with closing(Store(root)) as store:
        flagged = presenter_listen.record(store,cid,version,load_json(wrong))
        assert store.release(cid,version)["state"] == "NEEDS_REVIEW"
    assert flagged["verdict"] == "REWORK"
    stale = companions.call_node(companion, "checked-stage", root/"companion"/cid,
                                 {"posts":[current_post], "calendar":str(calendar)})
    assert stale["rows"] == [] and len(stale["rejected"]) == 1
    assert "Phiếu nghe lời thoại đã đổi" in stale["rejected"][0]["reason"], stale
    assert media.sha(calendar) == calendar_sha
    call("publication-freeze", *freeze_args, error="gói đã đổi")
    call("presenter-listen", *version_args, "--review", complete, error="listening request has changed")
    rejected = call("presenter-listen", *version_args, "--review", wrong)["autocheck"]
    finding, = [item for item in rejected["feedback"] if item["rule"] == "native.audio_review"]
    assert finding["observed"]["confirmed_differences"][0]["range_seconds"] == span
    old_pickup = call("presenter-pickup", *version_args)
    pickup = old_pickup["request"]
    assert pickup["master"]["sha256"] == master_sha
    assert pickup["confirmed"] == finding["voice_pickup"]["confirmed"]
    line, = pickup["confirmed"][0]["approved_lines"]
    assert line == request["request"]["script"][0]
    assert call("presenter-pickup", *version_args) == old_pickup
    assert call("handoff", *handoff_args)["companion"]["rows"] == []
    call("rehearse", *version_args, "--batch", "blocked-rehearsal", error="no eligible rehearsal destination")
    assert call("rehearse", *rehearse_args)["rehearsal"] == rehearsal

    words = [words[0], {**words[1], "text": "nữa"}, *words[2:]]
    with patch.object(asr_setup, "configuration", return_value={"model":str(model)}), \
            patch.object(speech, "load_or_transcribe", side_effect=fixture_asr):
        rerun = call("presenter-audio-check", *version_args, "--asr-workspace", root, expected_exit=2)
    assert rerun["audio"]["receipt"] != mismatch["audio"]["receipt"]
    assert call("presenter-listen", *version_args)["listen_request"]["current"] is None
    call("presenter-pickup", *version_args, error="A current listening review must confirm")
    call("presenter-listen", *version_args, "--review", wrong, error="listening request has changed")
    atomic_json(root/"presenter-listen-acceptance.json", dict(
        scope="TEST_BRIEF", note="The MP4 uses a test tone. ASR discrepancy and listening observations are simulated.",
        version=version, master_sha256=master_sha, asr_receipt=mismatch["audio"]["receipt"],
        asr_rerun_receipt=rerun["audio"]["receipt"], partial=unfinished["listen_review"], passed=listened["listen_review"],
        correction=flagged, stale_gate=stale, feedback=finding, calendar_sha256=calendar_sha,
        zero_duration_word_at_seconds=anchor, zero_duration_word_review_range_seconds=span,
        local_rows=recovered["rows"], scheduled=scheduled, published=published,
        rehearsal=dict(counts=rehearsal, exposure=dict(exposure), readings=simulated_readings)))

    words = presenter_edit.caption_cues((folder/"captions.srt").read_text(encoding="utf-8-sig"))
    with patch.object(asr_setup, "configuration", return_value={"model":str(model)}), \
            patch.object(speech, "load_or_transcribe", side_effect=fixture_asr):
        checked = call("presenter-audio-check", *version_args, "--asr-workspace", root)
    assert checked["autocheck"]["destinations"][target]["decision"] == "PASS"
    eligible = call("handoff", *handoff_args)["companion"]
    assert eligible["rows"] == first["rows"]
    eligible_post, = load_json(calendar)["posts"]
    unchanged_calendar = media.sha(calendar)
    delivery = call("presenter-brief", "--slot", slot)
    original = Path(delivery["recording"]["path"])
    replacement = root/"fixture-gate-retake.mp4"
    media.ff("-i", original, "-map", "0:v:0", "-map", "0:a:0", "-c:v", "copy",
             "-af", "volume=0.5", "-c:a", "aac", replacement)
    receive_args = ["--slot", slot, "--script-sha256", delivery["script_sha256"],
                    "--recording", replacement, "--rights-ref", "Local fixture only"]
    call("presenter-receive", *receive_args, "--voice-pickup", old_pickup["request_path"],
         error="select its unresolved word differences")
    words = [{**words[0], "text":words[0]["text"] + " khác"}, *words[1:]]
    with patch.object(asr_setup, "configuration", return_value={"model":str(model)}), \
            patch.object(speech, "load_or_transcribe", side_effect=fixture_asr):
        call("presenter-audio-check", *version_args, "--asr-workspace", root, expected_exit=2)
    active_request = call("presenter-listen", *version_args)["listen_request"]
    active_group, = active_request["request"]["groups"]
    assert active_group == group
    active_span = active_request["request"]["groups"][active_group]["listen_range_seconds"]
    reviewed = listen_form(active_request, "fixture-retake-confirmed", [active_span], "DIFFERS_FROM_SCRIPT")
    call("presenter-listen", *version_args, "--review", reviewed)
    active_pickup = call("presenter-pickup", *version_args)
    gate_sha = media.sha(folder/"autocheck.json")
    bad = root/"changed-voice-pickup.json"
    atomic_json(bad, {**active_pickup["request"], "listening_receipt": -1})
    call("presenter-receive", *receive_args, "--voice-pickup", bad, error="voice pickup changed")
    call("presenter-receive", *receive_args, "--voice-pickup", old_pickup["request_path"], error="voice pickup changed")
    changed = call("presenter-receive", *receive_args, "--voice-pickup", active_pickup["request_path"])
    assert call("presenter-receive", *receive_args, "--voice-pickup", active_pickup["request_path"]) == changed
    assert changed["status"] == "EDITING" and media.sha(folder/"autocheck.json") == gate_sha
    assert changed["recording"]["voice_pickup_sha256"] == active_pickup["request_sha256"]
    old = companions.call_node(companion, "checked-stage", root/"companion"/cid,
                               {"posts":[eligible_post], "calendar":str(calendar)})
    assert old["rows"] == [] and len(old["rejected"]) == 1, old
    assert "Phiếu đã hết hiệu lực" in old["rejected"][0]["reason"], old
    assert media.sha(calendar) == unchanged_calendar
    history = call("feedback", *version_args, "--team", "THC AutoEdit")["feedback"]
    assert any(item["state"] == "SUPERSEDED" for item in history if item.get("voice_pickup"))
    new_master = call("presenter-edit", *edit_args)
    assert new_master["version"] != version and new_master["master_sha256"] != master_sha
    assert new_master["status"] == "NEEDS_REVIEW" and media.sha(new_master["mp4"]) == new_master["master_sha256"]
    assert call("presenter-edit", *edit_args)["export_id"] == new_master["export_id"]
    new_gate = call("autocheck", "--version", new_master["version"])["autocheck"]
    assert "native.audio_review" in {item["rule"] for item in new_gate["feedback"]}
    assert "presenter_audio" not in new_gate
    atomic_json(root/"retake-gate-acceptance.json", dict(scope="TEST_BRIEF", previous_version=version,
        previous_gate_sha256=gate_sha, previous_recording=delivery["recording"]["sha256"],
        active_recording=changed["recording"]["sha256"], old_handoff=old,
        calendar_unchanged=True, scheduled=0, published=0, pickup=active_pickup,
        wrong_receipt_blocked=True, prior_listening_review_blocked=True, retry_same_export=True,
        previous_feedback_state="SUPERSEDED", replacement_master=new_master, replacement_gate=new_gate["decision"]))


class PresenterEditTest(unittest.TestCase):

    def test_local_review_links_only_the_matching_verified_export(self):
        from automarketing import planning
        from automarketing.store import digest

        brief = load_json(EXAMPLES / "qtc-brief.json")
        cid, slot = brief["id"], "test-slot"
        script_sha, take_sha = "a" * 64, "b" * 64
        inputs = {"campaign": cid, "slot": slot, "script_sha256": script_sha, "recording_sha256": take_sha}
        job_id = digest(inputs)[:24]
        export_id = "c" * 32
        delivery = {"script_sha256": script_sha, "recording": {"sha256": take_sha}}
        with tempfile.TemporaryDirectory() as tmp, closing(Store(tmp)) as store:
            planning.register(store, brief)
            folder = presenter_edit.job_folder(store, job_id)
            mp4 = folder / "outputs" / "take" / "edit.mp4"
            atomic_text(mp4, "fixture for validating the saved file identity")
            sha = media.sha(mp4)
            qc = folder / "thc" / "exports" / export_id / "qc.json"
            atomic_json(qc, {"bundle": {"edit.mp4": sha}})
            atomic_json(folder / "plan.json", {"job_id": job_id, "inputs": inputs})
            event = {"job_id": job_id, "export_id": export_id, "slot": slot, "master_sha256": sha,
                     "mp4": str(mp4), "qc": str(qc), "status": "REVIEWABLE_NO_DESTINATION"}
            atomic_json(folder / "receipt.json", event)
            with store.tx():
                store.event(cid, "presenter.edit_rendered", event)
            draft = presenter_edit.local_review_draft(store, cid, slot, delivery)
            self.assertEqual(draft["master_sha256"], sha)
            self.assertEqual(draft["qc"], str(qc))
            replacement = {**delivery, "recording": {"sha256": "d" * 64}}
            self.assertIsNone(presenter_edit.local_review_draft(store, cid, slot, replacement))
            atomic_json(qc, {"bundle": {"edit.mp4": "e" * 64}})
            unavailable = {"status": "LOCAL_DRAFT_UNAVAILABLE"}
            self.assertEqual(presenter_edit.local_review_draft(store, cid, slot, delivery), unavailable)
            atomic_json(qc, {"bundle": {"edit.mp4": sha}})
            atomic_text(mp4, "changed media")
            self.assertEqual(presenter_edit.local_review_draft(store, cid, slot, delivery), unavailable)
            self.assertIsNone(presenter_edit.local_review_draft(store, cid, slot, {}))

    def test_recording_asr_matches_numbers_and_rejects_changed_words(self):
        packet = {"opening": "Thử nghiệm.", "shots": [
            {"scene":"one", "title":"Mở đầu", "say":"Thử nghiệm.", "visual":"title", "sources":[]},
            {"scene":"two", "title":"Tỷ lệ", "say":"Không vượt 4%.", "visual":"title", "sources":["example"]},
        ]}
        words = [{"start":.25+i*.4, "end":.25+(i+1)*.4, "text": word}
                 for i, word in enumerate("Thử nghiệm. Không vượt bốn phần trăm.".split())]
        words[1]["end"] = 1.25
        # The two-word opening needs a full second before its next scene.
        words[0]["start"] = .1
        for row in words[2:]:
            row["start"] += .3
            row["end"] += .3
        srt, match = presenter_transcript.scene_captions(packet, words, 4)
        self.assertEqual(match["mismatch_groups"], [])
        self.assertEqual(len(presenter_edit.fit_timing(packet, srt, 4)), 2)
        changed = [{**item, "text":"mười bốn" if item["text"] == "bốn" else item["text"]} for item in words]
        srt, diff = presenter_transcript.scene_captions(packet, changed, 4)
        self.assertIsNone(srt)
        self.assertEqual(diff["mismatch_groups"][0]["expected_rows"], ["two"])
        self.assertEqual((diff["mismatch_groups"][0]["expected"],diff["mismatch_groups"][0]["observed"]), ("4%", "14%"))

    def test_text_and_source_timing(self):
        packet = {"opening": "Mở đầu.", "shots": [
            {"scene": "hook", "title": "Hook", "say": "Mở đầu!", "visual": "title", "sources": []},
            {"scene": "demo", "title": "Demo", "say": "Bấm Lưu ở 4%.", "visual": "tutorial", "sources": ["source"]},
        ]}
        srt = "1\n00:00:02,000 --> 00:00:03,500\nMở đầu!\n\n2\n00:00:03,600 --> 00:00:05,000\nBấm Lưu ở 4%.\n"
        beats = presenter_edit.fit_timing(packet, srt, 5)
        self.assertEqual([(beat["id"], beat["start"], beat["role"]) for beat in beats],
                         [("hook", 0, "hook"), ("demo", 3.6, "demo")])
        self.assertEqual(beats[0]["spoken_source_range"], [2, 3.5])
        self.assertEqual(beats[0]["end"], 3)
        self.assertTrue(beats[1]["requires_proof"])
        for corrupt in (srt.replace("4%", "14%"), srt.replace("Bấm", "Không bấm")):
            with self.assertRaisesRegex(ValueError, "does not match approved scene"):
                presenter_edit.fit_timing(packet, corrupt, 5)
        with self.assertRaisesRegex(ValueError, "overlaps"):
            presenter_edit.fit_timing(packet, srt.replace("03,600", "03,000"), 5)

    def test_component_requires_slot_and_immutable_media(self):
        with tempfile.TemporaryDirectory() as folder:
            video = Path(folder) / "proof.mp4"
            video.write_bytes(b"screen proof fixture")
            row = dict(id="demo", role="screen_recording", file=str(video), source_sha256=media.sha(video),
                       episodes=["slot"], rights={"output": True}, permission_evidence="Fixture")
            self.assertEqual(presenter_edit.checked_components([row], "slot", "source", False), [row])
            with self.assertRaisesRegex(ValueError, "exact presenter slot"):
                presenter_edit.checked_components([row], "other", "source", False)
            with self.assertRaisesRegex(ValueError, "development demo"):
                presenter_edit.checked_components([{**row, "technical_fixture": True}], "slot", "source", False)
            video.write_bytes(b"different capture")
            with self.assertRaisesRegex(ValueError, "unavailable or changed"):
                presenter_edit.checked_components([row], "slot", "source", False)

    def test_illustration_cannot_move_to_a_different_script_or_demo(self):
        inputs = {"campaign": "qtc", "slot": "week-slot", "script_sha256": "a" * 64}
        beat = {"id": "gap", "role": "explain", "intended_visual": "diagram"}
        card = {"id": "gap-card", "role": "image", "episodes": ["week-slot"],
                "media_is_reusable_proof": False, "scene_binding": {**inputs, "scene": "gap"}}
        for change in ({"script_sha256": "b" * 64}, {"slot": "different"}, {"campaign": "different"}):
            with self.assertRaisesRegex(ValueError, "different script or presenter slot"):
                presenter_edit.bind_illustrations([card], [dict(beat)], {**inputs, **change})
        with self.assertRaisesRegex(ValueError, "non-demo"):
            presenter_edit.bind_illustrations([card], [{**beat, "role": "demo"}], inputs)
        presenter_edit.bind_illustrations([card], [beat], inputs)
        self.assertEqual(beat["illustration_component"], "gap-card")
        with self.assertRaisesRegex(ValueError, "single illustration"):
            presenter_edit.bind_illustrations([card], [beat], inputs)

    def test_rate_split_across_cues_keeps_both_time_ranges_in_scene(self):
        packet = {"opening":"Thử nghiệm.", "shots":[
            {"scene":"one", "title":"Thử nghiệm", "say":"Thử nghiệm.", "visual":"title", "sources":[]},
            {"scene":"two", "title":"Tỷ lệ", "say":"Không vượt 4%.", "visual":"title", "sources":["example"]},
        ]}
        srt = ("1\n00:00:00,200 --> 00:00:02,000\nThử nghiệm.\n\n"
               "2\n00:00:02,000 --> 00:00:03,000\nKhông vượt bốn\n\n"
               "3\n00:00:03,100 --> 00:00:04,000\nphần trăm.\n")
        scene = presenter_edit.fit_timing(packet, srt, 4)[1]
        self.assertEqual(scene["srt_cue_range"], [2,3])
        self.assertEqual(scene["spoken_source_range"], [2,4])
        for changed in (srt.replace("bốn", "mười bốn"), srt.replace("phần trăm", "điểm phần trăm")):
            with self.assertRaisesRegex(ValueError, "does not match"):
                presenter_edit.fit_timing(packet, changed, 4)

    def test_frozen_inputs_keep_exact_hashes(self):
        from hashlib import sha256

        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            captions = "1\n00:00:00,000 --> 00:00:01,000\nBấm Lưu.\n"
            style = '{"params":{}}\n'
            captions = ("\ufeff" + captions.replace("\n", "\r\n")).encode("utf-8")
            style = style.encode("utf-8")
            request, path = presenter_edit.snapshot_inputs(folder, captions, style)
            self.assertEqual(media.sha(path), sha256(captions).hexdigest())
            self.assertEqual(media.sha(request["preset"]), sha256(style).hexdigest())
            atomic_text(path, "Changed after acceptance")
            with self.assertRaisesRegex(ValueError, "frozen THC input changed"):
                presenter_edit.snapshot_inputs(folder, captions, style)


def fault_process(phase, workspace, report_file, args):
    """Stop only this test process and the exact FFmpeg child it started."""
    if phase == "encode":
        original = subprocess.run
        def interrupt_encoder(command, *positional, **options):
            cwd = options.get("cwd")
            if (command[0] != "ffmpeg" or not cwd or Path(cwd).parent != workspace / "work"
                    or Path(command[-1]).name != "picture-and-voice.mov"):
                return original(command, *positional, **options)
            target = Path(cwd) / "picture-and-voice.mov"
            with subprocess.Popen(command, *positional, **options) as child:
                try:
                    limit = time.monotonic() + 12
                    while child.poll() is None and time.monotonic() < limit:
                        size = target.stat().st_size if target.exists() else 0
                        if size > 0 and child.poll() is None:
                            atomic_json(report_file, dict(encoder_was_live=True, encoder_pid=child.pid,
                                                         worker_pid=os.getpid(), partial_bytes=size))
                            child.terminate()
                            child.wait(timeout=10)
                            os._exit(74)
                        time.sleep(.005)
                    raise AssertionError("Timed out waiting for the live fixture encode")
                finally:
                    if child.poll() is None:
                        child.terminate()
        with patch.object(subprocess, "run", side_effect=interrupt_encoder):
            return cli.run(args)
    if phase != "delivery":
        raise ValueError("Unknown test fault")
    original = headless.shutil.copyfile
    def interrupt_copy(src, dst, *positional, **options):
        if Path(src).parent.parent == workspace / "exports" and Path(dst).name == "edit.mp4.tmp":
            Path(dst).write_bytes(b"incomplete delivery copy")
            atomic_json(report_file, dict(worker_pid=os.getpid(), committed_master=str(src),
                                         temporary_copy=str(dst), committed_sha256=media.sha(src)))
            os._exit(75)
        return original(src, dst, *positional, **options)
    with patch.object(headless.shutil, "copyfile", side_effect=interrupt_copy):
        return cli.run(args)


if __name__ == "__main__":
    import argparse

    if len(sys.argv) > 4 and sys.argv[1] == "--fault":
        sys.exit(fault_process(sys.argv[2], Path(sys.argv[3]), Path(sys.argv[4]), sys.argv[5:]))

    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--preset", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--interrupt-encode", action="store_true")
    mode.add_argument("--background-smoke", action="store_true")
    mode.add_argument("--proof-smoke", action="store_true")
    mode.add_argument("--repair-smoke", action="store_true")
    mode.add_argument("--local-repair-smoke", action="store_true")
    mode.add_argument("--retake-smoke", action="store_true")
    mode.add_argument("--asr-smoke", action="store_true")
    mode.add_argument("--week-thc-smoke", action="store_true")
    mode.add_argument("--week-background-smoke", action="store_true")
    parser.add_argument("--companion", type=Path, help="Isolated companion for repair or weekly acceptance.")
    args = parser.parse_args()
    if args.out.exists():
        parser.error("Choose a new acceptance folder.")
    if args.companion and not (args.repair_smoke or args.week_thc_smoke or args.week_background_smoke
                               or args.local_repair_smoke):
        parser.error("--companion requires repair or weekly acceptance.")
    if (args.week_thc_smoke or args.week_background_smoke) and not args.companion:
        parser.error("Weekly acceptance requires --companion.")
    print(json.dumps(exercise(args.out, args.preset.resolve(strict=True), args.interrupt_encode,
                              args.background_smoke, args.proof_smoke, args.repair_smoke, args.companion,
                              args.retake_smoke, args.asr_smoke, args.week_thc_smoke, args.week_background_smoke,
                              args.local_repair_smoke),
                     ensure_ascii=False, indent=2))

