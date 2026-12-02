"""Campaign CLI. All commands are local; public provider actions have no entry point."""
import argparse
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
import sys

from . import autocheck, autotest, companions, distribution, intake, measurement, planning, production, publications, workflow
from .dashboard import dashboard
from .store import Store, atomic_json, digest, load_json, utc


def rehearse(store,cid,rid,batch="launch-rehearsal",destinations=None):
    brief = store.campaign(cid)
    row = store.release(cid,rid)
    if brief.get("kind") != "TEST_BRIEF":
        raise ValueError("Use a labeled TEST_BRIEF for simulated reviews and measurements.")
    spec = json.loads(row["spec"])
    requested = spec["destinations"] if destinations is None else destinations
    if not requested or len(set(requested)) != len(requested) or not set(requested) <= set(spec["destinations"]):
        raise ValueError("Select distinct rehearsal destinations from this version.")
    first = store.db.execute("SELECT release,policy FROM batch WHERE campaign=? AND id=?",(cid,batch)).fetchone()
    if first:
        saved = store.db.execute("SELECT dest,scheduled FROM destination WHERE campaign=? AND batch=? ORDER BY rowid",
                                (cid,batch)).fetchall()
        targets = [item["dest"] for item in saved]
        if (first["release"] != rid or not targets or
                destinations is not None and set(requested) != set(targets)):
            raise ValueError("Batch ID already belongs to a different rehearsal request.")
        policy = json.loads(first["policy"])
        when = saved[0]["scheduled"]
    else:
        checked = autocheck.latest(store,cid,rid)
        if checked:
            approved = {key for key, value in checked["destinations"].items() if value["decision"] == "PASS"}
            if destinations is not None and not set(requested) <= approved:
                raise ValueError("AutoCheck needs work on a requested rehearsal destination.")
            targets = [target for target in requested if target in approved]
            if not targets:
                raise ValueError("AutoCheck has no eligible rehearsal destination for this version.")
        else:
            from .native import NATIVE_VIDEO_RECIPES
            if spec["recipe"] in NATIVE_VIDEO_RECIPES:
                raise ValueError("Run AutoCheck on the final master before rehearsing.")
            targets = requested
        now = datetime.now(timezone.utc).replace(microsecond=0)
        when = now.isoformat()
        policy = {"mode":"sandbox","action":"simulate_publish","campaign":cid,"manifest_sha":row["manifest_sha"],
                  "copy_sha":digest(distribution.canonical_copy(store,cid,rid)),
                  "destinations":targets,"from":(now-timedelta(minutes=2)).isoformat(),
                  "until":(now+timedelta(days=1)).isoformat()}
        if not checked and not store.db.execute("SELECT 1 FROM review WHERE campaign=? AND release=?",(cid,rid)).fetchone():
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
    mpt = sub.add_parser("autovideo-mpt", help="Render supplied local footage, narration and captions with MoneyPrinterTurbo.")
    mpt.add_argument("--campaign", required=True)
    mpt.add_argument("--inputs", type=Path, required=True, help="UTF-8 JSON with paths to video, audio, script, brief and captions, plus title and creative_id.")
    mpt.add_argument("--repo", type=Path, default=Path.home()/"Projects/MoneyPrinterTurbo")
    mpt.add_argument("--uv", type=Path, help="Optional path to the installed uv executable.")
    rights = sub.add_parser("rights-import", help="Record usage rights for the SHA-256 of an exported MP4.")
    rights.add_argument("--campaign", required=True)
    rights.add_argument("--version", required=True)
    rights.add_argument("--file", required=True, type=Path)
    rights.add_argument("--replaces", type=int, help="Replace or revoke this specific current rights receipt.")
    package = sub.add_parser("publication-freeze", help="Freeze a version, channel and publication time for AutoTest.")
    for field in ("campaign", "version", "destination", "when"):
        package.add_argument("--" + field, required=True)
    agent_review = sub.add_parser("autotest-review", help="Record an independent agent review on a frozen publication package.")
    agent_review.add_argument("--campaign", required=True)
    agent_review.add_argument("--file", type=Path, required=True)
    grant = sub.add_parser("publish-grant", help="Record an operator policy for packages passed by AutoCheck and AutoTest.")
    grant.add_argument("--campaign", required=True)
    grant.add_argument("--file", type=Path, required=True)
    grant.add_argument("--companion", type=Path, required=True)
    suspend = sub.add_parser("publish-revoke", help="Revoke a campaign publishing grant.")
    suspend.add_argument("--campaign", required=True)
    suspend.add_argument("--id", required=True)
    for command, help_text in (("render-submit", "Start or resume a local video render in a background worker."),
                               ("render-status", "Read the state of the background render for this version.")):
        job = sub.add_parser(command, help=help_text)
        job.add_argument("--campaign", required=True)
        job.add_argument("--version", required=True)
    doctor = sub.add_parser("doctor", help="Check local tools and the companion binding without modifying either workspace.")
    doctor.add_argument("--companion", type=Path, required=True)
    rollout = sub.add_parser("companion-rollout", help="Plan, apply or restore a hash-bound AutoPost source update.")
    rollout.add_argument("--companion", type=Path, required=True)
    rollout_mode = rollout.add_mutually_exclusive_group()
    rollout_mode.add_argument("--apply-plan", help="Apply the exact rollout plan and save its backup.")
    rollout_mode.add_argument("--restore-plan", help="Restore the exact baseline from a saved rollout backup.")
    pilot = sub.add_parser("pilot-check", help="Inspect one saved version and AutoPost destination without submitting or scheduling.")
    pilot.add_argument("--campaign", required=True)
    pilot.add_argument("--version", required=True)
    pilot.add_argument("--destination", required=True)
    pilot.add_argument("--companion", type=Path, required=True)
    routes = sub.add_parser("route-check", help="Compare a campaign or weekly slot with the local AutoPost account names.")
    routes.add_argument("--campaign", required=True)
    routes.add_argument("--calendar", type=Path, required=True)
    routes.add_argument("--slot", help="Inspect the destinations frozen in one weekly slot.")
    presenter_preflight = sub.add_parser("presenter-preflight", help="Find the next action for one exact weekly presenter slot.")
    presenter_preflight.add_argument("--campaign", required=True)
    presenter_preflight.add_argument("--slot", required=True)
    presenter_preflight.add_argument("--calendar", type=Path, help="Optionally inspect exact account names from an AutoPost calendar.")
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
    evidence = sub.add_parser("calendar-evidence", help="Archive native publication and local media observations by exact calendar key.")
    evidence.add_argument("--calendar", type=Path, required=True)
    evidence.add_argument("--key", action="append", required=True, help="AutoPost post/target key. Repeat to compare destinations.")
    evidence.add_argument("--observations", type=Path, help="JSON array of separately observed provider page details.")
    evidence.add_argument("--thc-workspace", type=Path, help="Optional THC workspace for digest-bound source or export lookup.")
    preflight = sub.add_parser("calendar-thc-preflight", help="Compare pending AutoPost video rows with a specific THC version.")
    preflight.add_argument("--calendar", type=Path, required=True)
    preflight.add_argument("--key", action="append", required=True, help="AutoPost post/target key. Repeat for other destinations.")
    preflight.add_argument("--thc-workspace", type=Path, required=True)
    preflight.add_argument("--expected-source-sha256", required=True, help="SHA-256 of the intended THC video before any AutoPost mix.")
    preflight.add_argument("--expected-payload-sha256", help="SHA-256 of the intended MP4 for these exact destinations.")
    preflight.add_argument("--companion", type=Path, help="Also require a current native AutoPost review, using this checkout's verifier.")
    native_counters = sub.add_parser("calendar-metrics", help="Archive observed counters from previously matched native posts.")
    native_counters.add_argument("--evidence", type=Path, required=True, help="Output from calendar-evidence with browser observations.")
    native_counters.add_argument("--file", type=Path, required=True, help="JSON array of dated post-counter observations.")
    learning = sub.add_parser("calendar-learning", help="Prepare an evidence-bound THC CTA test from one historical post.")
    learning.add_argument("--evidence", type=Path, required=True, help="Native publication observations linked to a THC workspace.")
    learning.add_argument("--counters", type=Path, required=True, help="Dated calendar-metrics result.")
    learning.add_argument("--key", required=True, help="Reference AutoPost post/target key.")
    learning.add_argument("--design", type=Path, required=True, help="Proposed CTA choices, hypothesis and measurement bounds.")
    learning.add_argument("--archived-mp4", type=Path, help="Local copy of the posted MP4 with the exact SHA-256 recorded in the evidence.")
    cta_pair = sub.add_parser("calendar-cta-check", help="Check that two rendered CTA variants keep the same decoded body.")
    cta_pair.add_argument("--proposal", type=Path, required=True, help="Saved calendar-learning proposal.")
    cta_pair.add_argument("--pair", type=Path, required=True, help="Exact MP4 and SRT pair with the first CTA frame.")
    cta_render = sub.add_parser("calendar-cta-render", help="Build two review drafts from a shared cut and supplied CTA clips.")
    cta_render.add_argument("--proposal", type=Path, required=True)
    cta_render.add_argument("--inputs", type=Path, required=True, help="SHA-bound body, cut frame and two CTA MP4/SRT inputs.")
    news = sub.add_parser("audit-news", help="Compare approved AutoContent news images with existing calendar rows.")
    news.add_argument("--draft", type=Path, action="append", required=True)
    news.add_argument("--calendar", type=Path, required=True)
    news.add_argument("--companion", type=Path, required=True)
    news.add_argument("--destination", action="append", required=True)
    verify = sub.add_parser("verify-facebook", help="Read the published Page post and reconcile it to a campaign release.")
    for arg in ("campaign","version","destination","post-id"):
        verify.add_argument("--"+arg, required=True)
    verify.add_argument("--graph-version", default="v27.0")
    verify_tiktok = sub.add_parser("verify-tiktok", help="Confirm one dispatched TikTok video through the read-only Display API.")
    for arg in ("campaign", "version", "destination", "post-id"):
        verify_tiktok.add_argument("--" + arg, required=True)
    publication_audit = sub.add_parser("publication-audit", help="Checkpoint technical and editorial coverage of AMOS calendar posts.")
    for arg in ("campaign", "destination", "audit-id"):
        publication_audit.add_argument("--" + arg, required=True)
    publication_audit.add_argument("--limit", type=int, default=20)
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
    cta_trial = sub.add_parser("experiment-thc", help="Enroll a verified THC CTA pair as two reviewable campaign releases.")
    for field in ("campaign", "destination", "cohort"):
        cta_trial.add_argument("--" + field, required=True)
    cta_trial.add_argument("--proposal", type=Path, required=True)
    cta_trial.add_argument("--pair", type=Path, required=True)
    cta_trial.add_argument("--min-views", type=int, required=True)
    assess = sub.add_parser("experiment-result", help="Check both arms against the registered measurement protocol.")
    assess.add_argument("--campaign", required=True)
    assess.add_argument("--id", required=True)
    observed = sub.add_parser("experiment-metrics", help="Print or import aggregate counts for a verified experiment arm.")
    observed.add_argument("--campaign", required=True)
    observed.add_argument("--id", required=True)
    observed.add_argument("--arm", choices=["A", "B"], required=True)
    observed.add_argument("--file", type=Path, help="Completed form with measured counts and source references.")
    playback = sub.add_parser("cta-playback", help="Compare the published ending with the exact THC arm.")
    playback.add_argument("--campaign", required=True)
    playback.add_argument("--id", required=True)
    playback.add_argument("--arm", choices=["A", "B"], required=True)
    playback.add_argument("--review", type=Path, help="Completed playback review of the verified post.")
    slot = sub.add_parser("week-produce", help="Produce one assigned weekly item and run team checks and final AutoCheck.")
    members = sub.add_parser("community-import", help="Record an aggregate membership snapshot for one Facebook or Zalo community.")
    members.add_argument("--campaign", required=True)
    members.add_argument("--file", type=Path, required=True)
    members.add_argument("--baseline", action="store_true", help="Use this observation from the campaign's first local day as the opening count.")
    members.add_argument("--replaces", help="Correct this exact measurement while retaining its history.")
    forms = sub.add_parser("community-forms", help="Create editable aggregate forms for the campaign communities.")
    forms.add_argument("--campaign", required=True)
    slot.add_argument("--campaign", required=True)
    slot.add_argument("--slot", required=True, help="Assigned slot ID from the weekly plan.")
    slot.add_argument("--companion", type=Path, required=True)
    batch = sub.add_parser("week-run", help="Produce selected weekly slots locally and report each AutoCheck decision.")
    batch.add_argument("--campaign", required=True)
    batch.add_argument("--start", type=date.fromisoformat, required=True)
    selection = batch.add_mutually_exclusive_group(required=True)
    selection.add_argument("--slot", action="append", help="Repeat for each selected slot.")
    selection.add_argument("--resume", help="Resume the original run ID and its selected slots.")
    batch.add_argument("--companion", type=Path, required=True)
    batch.add_argument("--stage-drafts", action="store_true", help="Add eligible destinations to the isolated AutoPost draft calendar.")
    batch.add_argument("--thc-inputs", type=Path, help="Bind accepted takes and THC render inputs for selected presenter slots.")
    batch.add_argument("--background", action="store_true", help="Submit the batch to a detached local worker.")
    for command, help_text in (
        ("week-status", "Read a background weekly run and its saved slot progress."),
        ("week-pause", "Pause a background weekly run before its next slot."),
    ):
        control = sub.add_parser(command, help=help_text)
        control.add_argument("--campaign", required=True)
        control.add_argument("--run", required=True)
    inputs = sub.add_parser("week-bind-thc-inputs", help="Attach the first THC inputs to slots in a saved weekly run.")
    source = inputs.add_mutually_exclusive_group(required=True)
    source.add_argument("--thc-inputs", type=Path, help="JSON manifest for one or more slots.")
    source.add_argument("--slot", help="Use the approved script and accepted take of this slot.")
    timing = inputs.add_mutually_exclusive_group()
    timing.add_argument("--srt", type=Path, help="Reviewed captions for the slot's accepted take.")
    timing.add_argument("--asr-workspace", type=Path, help="Use the configured local Whisper workspace.")
    inputs.add_argument("--preset", type=Path, help="Defaults to the slot's prepared preset.")
    inputs.add_argument("--components", type=Path, help="Explicit THC catalog; otherwise use the slot's bound catalog on first binding.")
    correction = sub.add_parser("week-bind-transcript", help="Attach a reviewed SRT to a single weekly slot.")
    for command in (inputs, correction):
        command.add_argument("--campaign", required=True)
        command.add_argument("--start", type=date.fromisoformat, required=True)
        command.add_argument("--run", required=True)
    correction.add_argument("--slot", required=True)
    correction.add_argument("--srt", type=Path, required=True)
    correction.add_argument("--from-transcript-review", required=True)
    for operation in ("presenter-brief", "presenter-approve", "presenter-revise-script", "presenter-receive"):
        cmd = sub.add_parser(operation)
        cmd.add_argument("--campaign", required=True)
        cmd.add_argument("--slot", required=True)
        if operation != "presenter-brief":
            cmd.add_argument("--script-sha256", required=True)
        if operation in {"presenter-approve", "presenter-revise-script"}:
            cmd.add_argument("--operator", required=True)
        if operation == "presenter-revise-script":
            cmd.add_argument("--changes", type=Path, required=True)
            cmd.add_argument("--reason", required=True)
        if operation == "presenter-receive":
            cmd.add_argument("--recording", type=Path, required=True)
            cmd.add_argument("--rights-ref", required=True)
            cmd.add_argument("--replace-sha256", help="SHA-256 of the active recording being replaced.")
            cmd.add_argument("--reason", help="Why the active take is being replaced.")
            cmd.add_argument("--voice-pickup", type=Path, help="Accept a replacement for a current confirmed voice pickup.")
    style = sub.add_parser("presenter-preset", help="Prepare an exact saved THC workspace style for a presenter slot.")
    style.add_argument("--campaign", required=True)
    style.add_argument("--slot", required=True)
    style.add_argument("--style-workspace", type=Path, required=True)
    style.add_argument("--style-id", required=True)
    style.add_argument("--style-version", type=int, required=True)
    style.add_argument("--style-sha256", help="Expected SHA-256 of the saved workspace version.")
    edit = sub.add_parser("presenter-edit", help="Edit the accepted take using its approved script and THC preset.")
    edit.add_argument("--campaign", required=True)
    edit.add_argument("--slot", required=True)
    transcript = edit.add_mutually_exclusive_group(required=True)
    transcript.add_argument("--srt", type=Path, help="Use a supplied SRT timed to the accepted recording.")
    transcript.add_argument("--asr-workspace", type=Path, help="Use installed local Whisper to time the approved script.")
    edit.add_argument("--from-transcript-review", metavar="SHA256",
                      help="Bind the corrected --srt to an existing Whisper review for this take and script.")
    edit.add_argument("--preset", type=Path, help="Defaults to the staged presenter preset when available.")
    edit.add_argument("--components", type=Path, help="Explicit THC scene catalog; otherwise use the slot's bound catalog.")
    mode = edit.add_mutually_exclusive_group()
    mode.add_argument("--prepare-only", action="store_true", help="Validate and freeze the request without rendering.")
    mode.add_argument("--background", action="store_true", help="Submit or resume a render independently of this terminal.")
    draft_review = sub.add_parser("presenter-draft-review", help="Inspect or record a review of the exact local THC draft.")
    draft_review.add_argument("--campaign", required=True)
    draft_review.add_argument("--slot", required=True)
    draft_review.add_argument("--export", required=True)
    draft_review.add_argument("--sha256", required=True)
    draft_review.add_argument("--review", type=Path, help="Completed THC review JSON from the reviewer.")
    draft_repair = sub.add_parser("presenter-draft-repair", help="Repair a reviewed demo pickup in a local THC draft.")
    draft_repair.add_argument("--campaign", required=True)
    draft_repair.add_argument("--slot", required=True)
    draft_repair.add_argument("--job", required=True, help="Presenter edit job ID.")
    draft_repair.add_argument("--export", required=True, help="Base export marked REVISE.")
    draft_repair.add_argument("--sha256", required=True, help="SHA-256 of that MP4.")
    draft_repair.add_argument("--scene", required=True, help="ID of the demo pickup.")
    draft_repair.add_argument("--component", required=True, type=Path, help="JSON object for the replacement screen recording.")
    draft_handoff = sub.add_parser("presenter-draft-handoff", help="Route an exact local THC draft to campaign review.")
    draft_handoff.add_argument("--campaign", required=True)
    draft_handoff.add_argument("--slot", required=True)
    draft_handoff.add_argument("--export", required=True)
    draft_handoff.add_argument("--sha256", required=True)
    draft_handoff.add_argument("--destination", action="append", required=True)
    draft_handoff.add_argument("--calendar", type=Path, required=True, help="Read account registrations without editing the calendar.")
    draft_handoff.add_argument("--operator", required=True)
    draft_handoff.add_argument("--reason", required=True)
    edit_status = sub.add_parser("presenter-status", help="Inspect a submitted presenter render.")
    edit_status.add_argument("--campaign", required=True)
    edit_status.add_argument("--job", required=True)
    edit_resume = sub.add_parser("presenter-resume", help="Resume a presenter render using its frozen inputs.")
    edit_resume.add_argument("--campaign", required=True)
    edit_resume.add_argument("--job", required=True)
    captions = sub.add_parser("presenter-transcribe", help="Prepare an SRT from an approved recording before editing.")
    captions.add_argument("--campaign", required=True)
    captions.add_argument("--slot", required=True)
    captions.add_argument("--asr-workspace", required=True, type=Path)
    listen_source = sub.add_parser("presenter-transcript-review", help="Open a saved source transcript review without rerunning Whisper.")
    listen_source.add_argument("--campaign", required=True)
    listen_source.add_argument("--slot", required=True)
    listen_source.add_argument("--evidence-sha256", help="Select a saved recognition receipt for this script and take.")
    narration = sub.add_parser("presenter-audio-check", help="Check speech on the final MP4 using the installed local Whisper model.")
    narration.add_argument("--campaign", required=True)
    narration.add_argument("--version", required=True)
    narration.add_argument("--asr-workspace", type=Path, required=True)
    listen = sub.add_parser("presenter-listen", help="Prepare or record a named reviewer's listening verdict on an adopted THC master.")
    listen.add_argument("--campaign", required=True)
    listen.add_argument("--version", required=True)
    listen.add_argument("--review", type=Path, help="Completed listening-review form written by the person who heard the exact MP4.")
    voice_pickup = sub.add_parser("presenter-pickup", help="Prepare a retake request from confirmed narration feedback.")
    voice_pickup.add_argument("--campaign", required=True)
    voice_pickup.add_argument("--version", required=True)
    demo_check = sub.add_parser("presenter-demo-check", help="Prepare or record evidence for one demo in an adopted master.")
    demo_check.add_argument("--campaign", required=True)
    demo_check.add_argument("--version", required=True)
    demo_check.add_argument("--scene", required=True)
    mode = demo_check.add_mutually_exclusive_group(required=True)
    mode.add_argument("--thc-workspace", type=Path, help="Prepare paired frames from the selected THC workspace.")
    mode.add_argument("--review", type=Path, help="Record review observations and re-run AutoCheck.")
    preview = sub.add_parser("presenter-preview", help="Render a review-only storyboard while waiting for the recording.")
    preview.add_argument("--campaign", required=True)
    preview.add_argument("--slot", required=True)
    preview.add_argument("--visual-plan", type=Path)
    visuals = sub.add_parser("presenter-visual-pack", help="Prepare scene-bound illustrations before the presenter recording arrives.")
    visuals.add_argument("--campaign", required=True)
    visuals.add_argument("--slot", required=True)
    visuals.add_argument("--script-sha256", required=True)
    visuals.add_argument("--visual-plan", type=Path, required=True)
    visuals.add_argument("--bind", action="store_true", help="Select this exact pack as the default for the current script.")
    for name in ("intake","week","prepare","plan","render","adopt-thc","handoff","review","schedule","step","pause","pause-ads","metrics","community-target","ad-plan","report","demo","rehearse","guide","prepare-post","autocheck","feedback"):
        q = sub.add_parser(name)
        if name in {"prepare","demo"}:
            q.add_argument("--brief",type=Path,required=True)
        elif name == "week":
            source = q.add_mutually_exclusive_group(required=True)
            source.add_argument("--campaign", help="An existing campaign.")
            source.add_argument("--brief", type=Path, help="Register this campaign brief and plan its week.")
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
            q.add_argument("--knowledge", type=Path, action="append", default=[], help="Add a sourced editorial topic pack. Repeat for multiple topics.")
        if name=="report":
            q.add_argument("--week", type=date.fromisoformat, help="Open the exact saved weekly plan by its start date.")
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
            q.add_argument("--copy",type=Path,help="JSON with topic, title and platform-specific post_copy. Optional for weekly slots.")
            q.add_argument("--slot",help="Weekly presenter slot with a verified recording.")
        if name in {"demo","handoff"}:
            q.add_argument("--companion",type=Path,required=name=="handoff",help="Local tiktok-autoposting checkout.")
        if name=="handoff":
            q.add_argument("--drafts-only",action="store_true",help="Use only the isolated workspace draft calendar.")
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
            q.add_argument("--destination", action="append", help="Rehearse a specific eligible account. Repeat for multiple accounts.")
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
        if a.cmd == "presenter-edit" and a.from_transcript_review is not None and a.srt is None:
            raise ValueError("Use --from-transcript-review with --srt.")
        if a.cmd == "doctor":
            from .diagnostics import inspect
            report = inspect(a.workspace, a.companion)
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return 0 if report["result"] == "PASS" else 2
        if a.cmd == "companion-rollout":
            from .companion_rollout import run as rollout
            report = rollout(a.workspace, a.companion, apply=a.apply_plan, restore=a.restore_plan)
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return 0
        if a.cmd == "pilot-check":
            from .diagnostics import pilot_check
            store = Store(a.workspace, readonly=True)
            report = pilot_check(store, a.campaign, a.version, a.destination, a.companion)
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return 0 if report["result"] == "LOCAL_GATE_PASSED" else 2
        if a.cmd == "route-check":
            from .diagnostics import route_check
            store = Store(a.workspace, readonly=True)
            report = route_check(store, a.campaign, a.calendar, slot=a.slot)
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return 0 if report["status"] == "CONFIGURED" else 2
        if a.cmd == "presenter-preflight":
            from .diagnostics import presenter_preflight
            store = Store(a.workspace, readonly=True)
            report = presenter_preflight(store, a.campaign, a.slot, a.calendar)
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return 0
        if a.cmd in {"presenter-status", "presenter-resume"}:
            from . import presenter_edit
            store = Store(a.workspace, readonly=True)
            operation = presenter_edit.resume_job if a.cmd == "presenter-resume" else presenter_edit.status
            worker = operation(store, a.campaign, a.job)
            print(json.dumps(worker, ensure_ascii=False, indent=2))
            return 2 if a.cmd == "presenter-resume" and worker["state"] not in {"QUEUED", "RUNNING", "COMPLETED"} else 0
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
        if a.cmd == "calendar-evidence":
            from .publication_audit import native_evidence
            report = native_evidence(a.calendar, a.key, load_json(a.observations) if a.observations else [], a.thc_workspace)
            output = (a.workspace / ("calendar-evidence-" + digest(report)[:16] + ".json")).resolve()
            inputs = {path.resolve() for path in (a.calendar, a.observations) if path}
            if output in inputs:
                raise ValueError("Choose a reporting workspace separate from input files.")
            atomic_json(output, report)
            needs_review = any(check and check["status"] != "MATCH"
                               for row in report["rows"] for check in (row["local_payload"], row["music_source"], row["cover"]))
            needs_review |= any(row["browser"] and row["browser"]["caption_status"] != "MATCH" for row in report["rows"])
            needs_review |= any(row["status"] != "MATCH" for row in (report["thc_registry"] or {}).get("links", []))
            print(json.dumps({"file":str(output), "counts":report["counts"],
                              "result":"NEEDS_RECONCILIATION" if needs_review else "COLLECTED"}, ensure_ascii=False, indent=2))
            return 2 if needs_review else 0
        if a.cmd == "calendar-thc-preflight":
            from .publication_audit import calendar_thc_preflight
            report = calendar_thc_preflight(a.calendar, a.key, a.thc_workspace, a.expected_source_sha256,
                                            expected_payload_sha256=a.expected_payload_sha256, companion=a.companion)
            output = (a.workspace / ("calendar-thc-preflight-" + digest(report)[:16] + ".json")).resolve()
            if output in {a.calendar.resolve(), (a.thc_workspace / "workspace.json").resolve()}:
                raise ValueError("Choose a reporting workspace separate from input files.")
            atomic_json(output, report)
            print(json.dumps({"file": str(output), "result": report["result"],
                              "rows": [{k: row[k] for k in ("key", "status", "findings", "autopost_review_status") if k in row}
                                       for row in report["rows"]]},
                             ensure_ascii=False, indent=2))
            return 0 if report["result"] == "MATCH" else 2
        if a.cmd == "calendar-metrics":
            from engine import media
            evidence = a.evidence.resolve(strict=True)
            sha = media.sha(evidence)
            report = measurement.native_post_metrics(load_json(evidence), load_json(a.file))
            if media.sha(evidence) != sha:
                raise ValueError("The post evidence changed while reading its counters.")
            report["publication_evidence"] = {"file":str(evidence), "sha256":sha}
            output = (a.workspace / ("calendar-metrics-" + digest(report)[:16] + ".json")).resolve()
            if output in {evidence, a.file.resolve()}:
                raise ValueError("Choose a reporting workspace separate from input files.")
            atomic_json(output, report)
            print(json.dumps({"file":str(output), "rows":report["rows"]}, ensure_ascii=False, indent=2))
            return 0
        if a.cmd == "calendar-learning":
            from .experiments import draft_observed_cta

            proposal = draft_observed_cta(a.evidence, a.counters, a.key, load_json(a.design), archived_mp4=a.archived_mp4)
            output = (a.workspace / (proposal["id"] + ".json")).resolve()
            if output in {path.resolve() for path in (a.evidence, a.counters, a.design)}:
                raise ValueError("Choose a reporting workspace separate from input files.")
            atomic_json(output, proposal)
            print(json.dumps({"file": str(output), "proposal": proposal}, ensure_ascii=False, indent=2))
            return 0
        if a.cmd == "calendar-cta-render":
            from .cta_render import render

            inputs = a.inputs.resolve(strict=True)
            result = render(load_json(a.proposal), load_json(inputs), inputs.parent, a.workspace)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        if a.cmd == "calendar-cta-check":
            from .experiments import verify_cta_pair

            pair = a.pair.resolve(strict=True)
            report = verify_cta_pair(load_json(a.proposal), load_json(pair), pair.parent)
            output = (a.workspace / (report["id"] + ".json")).resolve()
            if output in {pair, a.proposal.resolve()}:
                raise ValueError("Choose a reporting workspace separate from input files.")
            atomic_json(output, report)
            print(json.dumps({"file": str(output), "report": report}, ensure_ascii=False, indent=2))
            return 0 if report["status"] == "NEEDS_REVIEW" else 2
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
        if a.cmd in {"week-status", "week-pause"}:
            from . import week_jobs
            store = Store(a.workspace, readonly=True)
            action = week_jobs.status if a.cmd == "week-status" else week_jobs.request_pause
            print(json.dumps(action(store, a.campaign, a.run), ensure_ascii=False, indent=2))
            return 0
        if a.cmd in {"week-bind-thc-inputs", "week-bind-transcript"}:
            from .editorial import bind_week_inputs, bind_week_transcript
            store = Store(a.workspace, readonly=True)
            if a.cmd == "week-bind-thc-inputs":
                files = {field: str(value) for field in ("srt", "asr_workspace", "preset", "components")
                         if (value := getattr(a, field)) is not None}
                if a.thc_inputs is not None and files:
                    raise ValueError("Use either the THC manifest or single-slot input options.")
                if a.slot and not (a.srt or a.asr_workspace):
                    raise ValueError("Supply --srt or --asr-workspace for the selected slot.")
                result = bind_week_inputs(store, a.campaign, a.start, a.run, a.thc_inputs, slot=a.slot, files=files)
            else:
                result = bind_week_transcript(store, a.campaign, a.start, a.run, a.slot, a.from_transcript_review, a.srt)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        if a.cmd == "presenter-visual-pack":
            from . import presenters
            store = Store(a.workspace, readonly=not a.bind)
            result = presenters.visual_pack(store, a.campaign, a.slot, a.script_sha256, load_json(a.visual_plan), bind=a.bind)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        store = Store(a.workspace)
        cid = planning.register(store,load_json(a.brief)) if getattr(a,"brief",None) else a.campaign
        rid = getattr(a,"version",None)
        if a.cmd in {"render-submit", "render-status"}:
            from . import render_jobs
            action = render_jobs.submit if a.cmd == "render-submit" else render_jobs.status
            job = action(store, cid, rid)
            print(json.dumps(job, ensure_ascii=False, indent=2))
            return 2 if job["state"] in {"FAILED", "INTERRUPTED"} else 0
        result = {}
        if a.cmd == "autovideo-mpt":
            from .moneyprinter import produce
            result = produce(store, cid, a.inputs, a.repo, a.uv)
        if a.cmd == "rights-import":
            from .native import record_rights
            result["rights"] = record_rights(store, cid, rid, load_json(a.file), a.replaces)
            result["autocheck"] = autocheck.evaluate(store, cid, rid)
        if a.cmd == "publish-grant":
            result["grant"] = distribution.grant_native(store, cid, load_json(a.file), a.companion)
        if a.cmd == "publication-freeze":
            result["publication"] = autotest.prepare(store, cid, rid, a.destination, a.when)
        if a.cmd == "autotest-review":
            result["review"] = autotest.record(store, cid, load_json(a.file))
        if a.cmd == "publish-revoke":
            result["grant"] = distribution.revoke_native(store, cid, a.id)
        if a.cmd == "community-forms":
            result = measurement.community_forms(store, cid)
        if a.cmd == "community-import":
            result["reading"] = measurement.import_members(store, cid, load_json(a.file), baseline=a.baseline, replaces=a.replaces)
            result["membership"] = measurement.report(store, cid)["membership"]
        if a.cmd.startswith("presenter-"):
            from . import presenters
            if a.cmd == "presenter-preview":
                result = presenters.preview(store, cid, a.slot, load_json(a.visual_plan) if a.visual_plan else {})
            elif a.cmd == "presenter-preset":
                from . import presenter_edit
                result = presenter_edit.stage_workspace_preset(store, cid, a.slot, a.style_workspace,
                                                               a.style_id, a.style_version, a.style_sha256)
            elif a.cmd == "presenter-draft-review":
                from . import presenter_edit
                result = presenter_edit.review_local_draft(store, cid, a.slot, a.export, a.sha256,
                                                            load_json(a.review) if a.review else None)
            elif a.cmd == "presenter-draft-repair":
                from . import presenter_edit
                result = presenter_edit.repair_local_draft(store, cid, a.slot, a.job, a.export, a.sha256,
                                                           a.scene, load_json(a.component))
            elif a.cmd == "presenter-draft-handoff":
                from . import presenter_edit
                result = presenter_edit.handoff_local_draft(store, cid, a.slot, a.export, a.sha256, a.destination,
                                                            a.calendar, a.operator, a.reason)
            elif a.cmd == "presenter-edit":
                from . import presenter_edit
                timing = None
                if a.asr_workspace:
                    from . import presenter_transcript
                    timing = presenter_transcript.prepare(store, cid, a.slot, a.asr_workspace)
                    if timing["status"] != "TRANSCRIPT_READY":
                        print(json.dumps(timing, ensure_ascii=False, indent=2))
                        return 2
                elif a.from_transcript_review is not None:
                    from . import presenter_transcript

                    timing = presenter_transcript.corrected_timing(store, cid, a.slot, a.from_transcript_review, a.srt)
                srt = a.srt if a.srt is not None else Path(timing["captions"])
                result = presenter_edit.edit(store, cid, a.slot, srt, a.preset,
                                             components_path=a.components, prepare_only=a.prepare_only,
                                             background=a.background, timing=timing)
                if timing:
                    result["transcription"] = timing
            elif a.cmd == "presenter-transcribe":
                from . import presenter_transcript
                result = presenter_transcript.prepare(store, cid, a.slot, a.asr_workspace)
            elif a.cmd == "presenter-transcript-review":
                from . import presenter_transcript
                result = presenter_transcript.open_review(store, cid, a.slot, a.evidence_sha256)
            elif a.cmd == "presenter-audio-check":
                result["audio"] = autocheck.record_presenter_audio(store, cid, rid, a.asr_workspace)
                result["autocheck"] = autocheck.evaluate(store, cid, rid)
            elif a.cmd == "presenter-listen":
                from . import presenter_listen
                if a.review:
                    result["listen_review"] = presenter_listen.record(store,cid,rid,load_json(a.review))
                    result["autocheck"] = autocheck.evaluate(store,cid,rid)
                else:
                    result["listen_request"] = presenter_listen.prepare(store,cid,rid)
            elif a.cmd == "presenter-pickup":
                from . import presenter_listen
                result = presenter_listen.prepare_pickup(store, cid, rid)
            elif a.cmd == "presenter-demo-check":
                from . import presenter_demo
                if a.review:
                    result["demo_review"] = presenter_demo.record(store, cid, rid, a.scene, load_json(a.review))
                    result["autocheck"] = autocheck.evaluate(store, cid, rid)
                else:
                    result["demo_request"] = presenter_demo.prepare(store, cid, rid, a.thc_workspace, a.scene)
            elif a.cmd == "presenter-approve":
                result = presenters.approve(store, cid, a.slot, a.script_sha256, a.operator)
            elif a.cmd == "presenter-revise-script":
                result = presenters.revise_script(store, cid, a.slot, a.script_sha256, load_json(a.changes),
                                                  a.operator, a.reason)
            elif a.cmd == "presenter-receive":
                pickup = load_json(a.voice_pickup) if a.voice_pickup else None
                if a.voice_pickup and not isinstance(pickup, dict):
                    raise ValueError("Supply the voice pickup JSON object.")
                result = presenters.receive(store, cid, a.slot, a.script_sha256, a.recording, a.rights_ref,
                                            replaces=a.replace_sha256, reason=a.reason, voice_pickup=pickup)
            else:
                result = presenters.handoff(store, cid, a.slot)
        if a.cmd in {"experiment", "experiment-thc", "experiment-result"}:
            from . import experiments
            if a.cmd == "experiment":
                eid, variant = experiments.register(
                    store, cid, a.control, a.destination, cohort=a.cohort, window_hours=a.window_hours,
                    min_views=a.min_views, hypothesis=a.hypothesis, angle=a.angle, cta=a.cta)
                if a.render:
                    production.render(store, cid, variant)
                    result["mp4"] = str(store.folder(cid, variant) / "video.mp4")
            elif a.cmd == "experiment-thc":
                pair = a.pair.resolve(strict=True)
                eid = experiments.register_thc_cta(store, cid, load_json(a.proposal), load_json(pair), pair.parent,
                                                   a.destination, a.cohort, a.min_views)
            else:
                eid = a.id
            result["experiment"] = experiments.save_result(store, cid, eid)
        if a.cmd=="verify-facebook":
            from .facebook_receipt import verify
            result["receipt"] = verify(store,cid,rid,a.destination,a.post_id,a.graph_version)
        if a.cmd == "verify-tiktok":
            from .tiktok_receipt import verify
            result["receipt"] = verify(store, cid, rid, a.destination, a.post_id)
        if a.cmd == "publication-audit":
            from .publication_audit import audit
            result["audit"] = audit(store, cid, a.destination, a.audit_id, a.limit)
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
            if not rid:
                from .editorial import planning_feedback
                result["planning_feedback"] = planning_feedback(store, cid, a.team)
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
            from .editorial import plan_week
            result = plan_week(store, cid, a.start, a.knowledge)
        elif a.cmd == "week-produce":
            from .editorial import produce
            result = produce(store, cid, a.slot, a.companion)
        elif a.cmd == "week-run":
            from . import week_jobs
            if a.background or a.resume and week_jobs.exists(store, cid, a.resume):
                job = week_jobs.submit(store, cid, a.start, a.slot, a.companion, stage_drafts=a.stage_drafts,
                                       resume=a.resume, thc_inputs=a.thc_inputs)
                print(json.dumps(job, ensure_ascii=False, indent=2))
                return 2 if job["state"] in {"FAILED", "INTERRUPTED"} or job.get("dispatch_overdue") else 0
            from .editorial import produce_week
            result = produce_week(store, cid, a.start, a.slot, a.companion, stage_drafts=a.stage_drafts,
                                  resume=a.resume, thc_inputs=a.thc_inputs)
        if a.cmd in {"prepare","plan","demo"}:
            patch = load_json(a.patch) if getattr(a,"patch",None) else None
            rid = planning.plan(store,cid,a.angle,patch,getattr(a,"base_version",None))
            result["version"] = rid
        if a.cmd in {"render","demo"}:
            m = production.render(store,cid,rid,getattr(a,"interrupt_after",None))
            result.update({"mp4":str(store.folder(cid,rid)/"video.mp4"),"sha256":m["video_sha256"],
                           "manifest_sha":store.release(cid,rid)["manifest_sha"]})
        if a.cmd=="handoff" or a.cmd=="demo" and a.companion:
            result["companion"] = companions.handoff(store,cid,rid,a.companion,
                                                     drafts_only=getattr(a,"drafts_only",False))
        if a.cmd=="adopt-thc":
            from .native import adopt
            if not a.slot and not a.copy:
                raise ValueError("Supply --copy for a standalone export or --slot for a presenter handoff.")
            result["version"] = adopt(store,cid,a.thc_workspace,a.export,a.sha256,load_json(a.copy) if a.copy else {},weekly_slot=a.slot)
        if a.cmd in {"demo","rehearse"}:
            result["rehearsal"] = rehearse(store,cid,rid,getattr(a,"batch","launch-rehearsal"),
                                           getattr(a,"destination",None))
        elif a.cmd=="review":
            result["decision"] = distribution.review(store,cid,rid,a.sha256,a.manifest_sha,a.operator,a.decision,a.note)
        elif a.cmd=="schedule":
            result["batch"] = distribution.schedule(store,cid,rid,a.batch,a.destination,a.when,load_json(a.policy))
        elif a.cmd=="step":
            result["status"] = distribution.dispatch(store,cid,a.batch,a.destination)
        elif a.cmd=="pause":
            distribution.revoke(store,cid,load_json(a.policy))
            result["status"]="REVOKED"
        elif a.cmd == "cta-playback":
            from . import cta_playback, experiments
            if a.review:
                result["playback"] = cta_playback.record(store, cid, a.id, a.arm, load_json(a.review))
                result["experiment"] = experiments.save_result(store, cid, a.id)
            else:
                result["playback"] = cta_playback.prepare(store, cid, a.id, a.arm)
        elif a.cmd == "experiment-metrics":
            from .experiments import save_result
            result = measurement.experiment_metrics(store, cid, a.id, a.arm, load_json(a.file) if a.file else None)
            if result["status"] == "IMPORTED":
                result["experiment_status"] = save_result(store, cid, a.id)["status"]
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
        result["dashboard"] = str(dashboard(store, cid, week_start=getattr(a, "week", None)))
        if a.cmd=="report":
            result["counts"] = measurement.report(store,cid)["counts"]
        print(json.dumps(result,ensure_ascii=False,indent=2))
        if a.cmd == "week-run" and result["status"] != "COMPLETE":
            return 2
        if a.cmd == "presenter-edit" and result["status"] not in {"EDIT_PREPARED", "NEEDS_REVIEW", "REVIEWABLE_NO_DESTINATION", "QUEUED", "RUNNING", "COMPLETED"}:
            return 2
        if a.cmd == "presenter-audio-check" and result["audio"]["verdict"] != "MATCH":
            return 2
        if a.cmd == "presenter-transcribe" and result["status"] != "TRANSCRIPT_READY":
            return 2
        if a.cmd == "autotest-review" and result["review"]["verdict"] != "PASS":
            return 2
        if a.cmd == "verify-tiktok" and not result["receipt"]["public"]:
            return 2
        return 0
    except (ValueError,KeyError,TypeError,OSError,sqlite3.Error) as exc:
        print(json.dumps({"error":str(exc)},ensure_ascii=False),file=sys.stderr)
        return 2
    finally:
        if store:
            store.close()
