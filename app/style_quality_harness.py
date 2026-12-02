"""Development-only runner around the installed THC entry points."""
import argparse
import copy
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time
from uuid import uuid4

from engine import media
from editing_evals import split_check
from style_quality import (GRADER, check, evidence, load, matching_events, require, save,
                           summarize, validate_contract, verify_evidence, verify_report_target, view)

HERE = Path(__file__).resolve().parent
DEFAULTS = HERE.parent / "examples" / "style-quality"
FIXTURE_ROLES = {"task_input", "allowed_reference_context", "development_label", "generated_output"}
CASES = ("A", "B", "C")
SUITES = ("extraction", "transfer", "trajectory")


def development_manifest(path):
    doc = load(path)
    require(doc.get("format") == "thc-style-development/1" and doc.get("scope") == "development",
            "The optimizer only accepts the public development manifest.")
    cases = doc["cases"]
    require([(c.get("id"),c.get("suite_id")) for c in cases] == list(zip(CASES, SUITES)),
            "Select the predeclared A/B/C development cases.")
    require(all(c["partition"] == "development" and set(c["roles"]) <= FIXTURE_ROLES and
                set(c) == {"id", "suite_id", "partition", "families", "roles", "turns", "negative_control"}
                for c in cases), "Final, hidden or future materials are outside this runner.")
    require(doc["budget"]["max_trials"] == 1 and doc["budget"]["max_paid_calls"] == 0 and
            0 < doc["budget"]["max_wall_seconds"] <= 600, "Use a bounded local development run.")
    return doc, split_check(cases)


def tool(name, *args, timeout=30, cwd=None):
    p = subprocess.run([str(name), *map(str, args)], capture_output=True, timeout=timeout, cwd=cwd,
                       **media.launch_options())
    if p.returncode:
        raise ValueError(p.stderr.decode("utf-8", "replace").strip()[-1000:] or
                         p.stdout.decode("utf-8", "replace").strip()[-1000:] or f"{name} exited {p.returncode}.")
    return p.stdout


def frame(file, at, x, y, width, height):
    return tool("ffmpeg", "-v", "error", "-nostdin", "-ss", str(at), "-i", file, "-vf",
                f"crop={width}:{height}:{x}:{y},format=rgb24", "-frames:v", 1, "-c:v", "rawvideo",
                "-threads", 1, "-f", "rawvideo", "-",
                timeout=25)


def verify_decode(file):
    tool("ffmpeg", "-v", "error", "-nostdin", "-xerror", "-i", file, "-map", "0:v:0",
         "-map", "0:a:0?", "-f", "null", "-", timeout=45)


def fixture(file, *, overlay=False, alternate=False):
    # Ground truth for this synthetic fixture is chosen independently of the analyzer.
    video = "testsrc2=size=320x240:rate=30" if alternate else "color=c=0x525b6b:size=320x240:rate=30"
    args = ["-f", "lavfi", "-i", video, "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000"]
    if overlay:
        args += ["-f", "lavfi", "-i", "color=c=yellow:size=92x78:rate=30",
                 "-filter_complex", "[0:v][2:v]overlay=x='108+18*clip((t-1)/0.3,0,1)':"
                 "y=66:enable='gte(t,1)*lt(t,2.8)'[picture]", "-map", "[picture]", "-map", "1:a:0"]
    media.ff(*args, "-t", 4, "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", file)
    return file


class Trial:
    def __init__(self, root, checkout, contract, target, budget):
        self.root, self.checkout, self.contract, self.target = root, checkout, contract, target
        self.deadline = time.monotonic() + budget
        self.id = uuid4().hex
        self.records = []
        self.calls = []
        self.current = None

    def native(self, name, *tokens, receipt=None):
        duration = min(100, self.deadline - time.monotonic())
        require(duration > 0, "The predeclared wall-clock budget has expired.")
        started = time.monotonic()
        status, exit_code = "ERROR", None
        command = [sys.executable, "-B", "-X", "utf8", str(self.checkout/"app/cli.py"), *map(str, tokens)]
        try:
            process = subprocess.run(command, capture_output=True, timeout=duration, cwd=self.root,
                                     **media.launch_options())
            exit_code = process.returncode
            if exit_code != 0:
                message = process.stderr.decode("utf-8","replace").strip()
                raise ValueError(message[-1000:] or f"Native command exited {exit_code}.")
            result = load(receipt) if receipt else json.loads(process.stdout)
            status = "COMPLETED"
            return result
        finally:
            self.calls.append(dict(case=self.current["id"], operation=name, status=status, command=command,
                                   exit_code=exit_code, elapsed_seconds=round(time.monotonic()-started, 3)))

    def record(self, name, gate, passed, expected, observed, files, *, times=(),
               metric=None, tolerance=None, control="positive", state=None, fix=None):
        target = self.target
        identity = dict(trial_id=self.id, suite_id=self.current["suite_id"], case_id=self.current["id"],
                        target_type="style_pack_candidate", target_id=target["id"],
                        target_version=target["version"], target_hash=target["hash"], control=control)
        status = state or ("PASS" if passed else "FAIL")
        self.records.append(check(identity, name, gate, status, expected, observed,
                                  refs=[evidence(self.root, f) for f in files if f.is_file()],
                                  ranges=times, metric=metric, tolerance=tolerance,
                                  reason=None if status == "PASS" else (
                                      observed if isinstance(observed,str) else json.dumps(observed,ensure_ascii=False)), fix=fix))


def visual_class(item):
    return (item.get("extraction_class") == "REGION_CROP" and item.get("transparent") is False and
            item.get("original_background_present") is True and item.get("usable_for_direct_edit") is False)


def extraction(trial, root):
    references = root/"references"
    references.mkdir()
    source = fixture(references/"continuous.mp4", overlay=True)
    sha = media.sha(source)
    window = trial.contract["tolerances"]["synthetic_source_pts"]
    edge_tolerance = trial.contract["tolerances"]["synthetic_edge_px"]
    focus = root/"focus.json"
    save(focus, {source.name: [[.4, 3.6]]})
    doc = trial.native("after_reference_analysis", "style", "reverse", "--references", references,
                       "--output", root/"analysis", "--focus", focus, "--group", "synthetic-continuous-motion")
    evidence_file = root/"analysis/reference-evidence.json"
    report = load(evidence_file)
    row = report["sources"][0]
    good = row["source_sha256"] == sha and all(
        all(sample["range"][0]-.001 <= pts <= sample["range"][1]+.001 for pts in sample["pts"])
        and bool(sample["pts"])
        and evidence(trial.root, evidence_file.parent/"evidence"/row["cache_key"]/sample["artifact"])["sha256"] == sample["sha256"]
        for sample in row["visual_samples"])
    verify_decode(source)
    trial.record("A.source", "G0", good and bool(doc), "Known source hash and sampled coverage",
                 dict(samples=len(row["visual_samples"]), coverage=[s["range"] for s in row["visual_samples"]]),
                 [source, evidence_file] + [evidence_file.parent/"evidence"/row["cache_key"]/s["artifact"]
                                            for s in row["visual_samples"]],
                 fix="Re-analyze the exact source and retain evidence PTS and hashes.")
    # Detect occupancy from decoded source pixels at fixture frames. This is the
    # fixture's bounded detector. Native reverse analysis supplies PTS/coverage.
    truth = [{"kind":"entry","at":1.0}, {"kind":"exit","at":2.8}]
    raw = tool("ffmpeg", "-v", "error", "-nostdin", "-i", source, "-vf",
               "crop=118:2:104:110,format=rgb24", "-c:v", "rawvideo", "-threads", 1, "-f", "rawvideo", "-")
    step = 118*2*3
    edges = [next((x+104 for x in range(118) if raw[i+x*3] > 170 and raw[i+x*3+1] > 170
                   and raw[i+x*3+2] < 70),None) for i in range(0,len(raw),step)]
    active = [x is not None for x in edges]
    events = [{"kind":"entry" if v else "exit","at":i/30} for i,v in enumerate(active)
              if i and v != active[i-1]]
    scores = matching_events(truth, events, window["value"])
    detector = root/"fixture-detector.json"
    trajectory = {str(i):edges[i] for i in (30,34,39,69)}
    expected_edges = {"30":108,"34":116,"39":126,"69":126}
    save(detector, {"truth": truth, "predictions": events, "frames_sampled": len(active), "scores": scores,
                    "expected_edges_px":expected_edges,"observed_edges_px":trajectory})
    event = root/"events.json"
    save(event, [dict(source_sha256=sha, range=[1,2.8], handles=[.35,.4], scene_role="explain",
                      style_cluster="development", components=[dict(kind="animation", range=[.80,3],
                      purpose="Inspect a timed overlay", region=[.325,.225,.37,.45],
                      original_background_present=True, overlapping_layers=True, occlusion="none in fixture")])])
    parsed = trial.native("after_excerpt_export", "style", "extract", "--evidence", evidence_file,
                          "--events", event, "--output", root/"library")
    catalog = Path(parsed["library"])
    data = load(catalog)
    part = data["components"][parsed["selected"][0]]
    excerpt = data["excerpts"][part["source_excerpt_id"]]
    clip = catalog.parent/"media"/excerpt["media"]["file"]
    crop = catalog.parent/"media"/part["media"]["file"]
    verify_decode(clip)
    verify_decode(crop)
    ex = excerpt["media"]
    trial.record("A.excerpt", "G1", ex["sha256"] == media.sha(clip) and
                 ex["source_first_pts"] <= .70 and ex["source_last_pts"] >= 3.15 and
                 bool(ex["audio_present"]) and "audio" in {s["codec_type"] for s in media.probe(clip)}
                 and scores["tp"] == 2 and scores["fp"] == scores["fn"] == 0,
                 "Keep entry, hold, exit and audio context", dict(pts=[ex["source_first_pts"],
                 ex["source_last_pts"]], scores=scores, observed_frames=len(active), x_px=trajectory), [clip, catalog, detector],
                 times=[[.65,3.2]], metric=("event_recall",scores["recall"],"ratio"), tolerance=window,
                 fix="Check fixture timing and original excerpt handles.")
    offsets = [abs(trajectory[k]-x) for k,x in expected_edges.items() if trajectory[k] is not None]
    trial.record("A.motion", "G1", len(offsets) == len(expected_edges) and max(offsets)<=edge_tolerance["value"],
                 "Changing edge reaches its intended settled position",
                 dict(expected=expected_edges,actual=trajectory,samples=len(offsets)),[source,detector],
                 times=[[1,2.8]], metric=("edge_max_error",max(offsets,default=None),"pixels"),
                 tolerance=edge_tolerance, fix="Check extraction geometry and source timestamps.")
    dimensions = media.stream(crop, "video")
    has_signal = frame(crop, .5, 52, 55, 2, 2)
    before_signal = frame(crop, .06, 52, 55, 2, 2)
    trial.record("A.crop", "G1", visual_class(part) and media.sha(crop) == part["media"]["sha256"]
                 and (dimensions["width"], dimensions["height"]) == (118, 108) and
                 len(has_signal) == len(before_signal) == 12 and has_signal[0] > 170 and before_signal[0] < 150,
                 "Actual region crop and retained background", dict(classification=part["extraction_class"],
                  dimensions=[dimensions["width"],dimensions["height"]], center=[list(before_signal[:3]), list(has_signal[:3])]),
                 [crop,catalog], times=[[.8,3]], fix="Keep region crops for analysis and preserve background metadata.")
    counterfeit = {**part, "transparent": True}
    false_claim = root/"false-transparency.json"
    save(false_claim, counterfeit)
    trial.record("A.crop", "G1", visual_class(counterfeit), "Reject transparent claim",
                 "The same decoded crop contains its original background.", [false_claim,crop],
                 control="negative", times=[[.8,3]], fix="Keep REGION_CROP with transparency false.")


def transfer_binding(receipt, payload, recording, transcript, document, clip, expected):
    return (receipt["component"] == "source-excerpt" and receipt["profile"] == expected["profile"]
            and receipt["shown_text"] == expected["quote"] and receipt["source_interval"] == expected["range"]
            and receipt["recording_sha256"] == media.sha(recording)
            and receipt["transcript_sha256"] == media.sha(transcript)
            and receipt["document_sha256"] == media.sha(document)
            and receipt["payload_sha256"] == media.sha(payload) and receipt["render_sha256"] == media.sha(clip))


def transfer(trial, root, font):
    variants = {
        "before": ("Nếu giá tăng 5% mỗi năm.", "00:00:00,400 --> 00:00:02,200", [.4,2.2]),
        "after": ("Nếu giá tăng 4% mỗi năm.", "00:00:01,000 --> 00:00:03,100", [1.0,3.1]),
    }
    render = {}
    for name, (text, stamps, times) in variants.items():
        subdir = root/name
        subdir.mkdir()
        recording = fixture(subdir/"recording.mp4", alternate=name=="after")
        transcript = subdir/"recording.srt"
        document = subdir/"source.txt"
        payload = subdir/"payload.json"
        clip = subdir/"render.mp4"
        transcript.write_text(f"1\n{stamps}\n{text}\n",encoding="utf-8")
        document.write_text(text,encoding="utf-8")
        data = dict(component="source-excerpt", profile="9:16", cue=1, section="Giả định",
                    title="Thông số minh họa", source_label="Lời ghi mẫu", quote=text)
        save(payload, data)
        receipt_path = clip.with_suffix(".receipt.json")
        rendered = trial.native("after_component_render", "style", "nct-scene", "--recording", recording,
                                "--srt", transcript, "--document", document, "--payload", payload,
                                "--font", font, "--output", clip, receipt=receipt_path)
        verify_decode(clip)
        expected = {**data, "range": times}
        render[name] = (rendered, payload, recording, transcript, document, clip, expected)
        actual = media.stream(clip,"video")
        trial.record("B.render-"+name, "G2", transfer_binding(*render[name]) and
                     (actual["width"],actual["height"]) == (1080,1920) and
                     abs(media.duration(actual)-(times[1]-times[0])) <= .04,
                     "Playable scene with versioned inputs and exact timing",
                     dict(source_range=times, payload_sha256=media.sha(payload)),
                     [recording, payload, transcript, document, receipt_path, clip], times=[times],
                     fix="Rebuild the component with its exact transcript and cited text.")
    before, after = render["before"], render["after"]
    # The full-screen card covers the source picture. Identical frames outside
    # the text with a changed glyph area distinguish a rendered change from a
    # receipt-only change. This does not perform OCR or grade the citation.
    first, second = (frame(r[5], .5, 40, 360, 1000, 900) for r in (before,after))
    outside_a, outside_b = (frame(r[5], .5, 44, 20, 16, 16) for r in (before,after))
    drift = sum(a!=b for a,b in zip(first,second))
    trial.record("B.transfer", "G3", transfer_binding(*after) and before[0]["recording_sha256"] !=
                 after[0]["recording_sha256"] and before[0]["source_interval"] != after[0]["source_interval"]
                 and drift > 100 and outside_a == outside_b and len(outside_a) == 16*16*3,
                 "New recording, fresh anchor and changed rendered text region",
                 dict(changed_bytes_in_pixel_region=drift, region=[40,360,1000,900], synthetic_coverage="one cue"),
                 [before[5], after[5], after[1], after[5].with_suffix(".receipt.json")],
                 times=[after[6]["range"]], metric=("changed_pixel_bytes",drift,"bytes"),
                 fix="Rebuild from the new episode cue and inspect the displayed result.")
    trial.record("B.transfer", "G3", transfer_binding(before[0], *after[1:]),
                 "Reject receipt copied from previous recording and anchor",
                 "Old 5% receipt and source interval do not bind the 4% scene.",
                 [before[5].with_suffix(".receipt.json"),after[5]], control="negative",
                 times=[after[6]["range"]], fix="Generate a fresh receipt from current payload and recording.")
    trial.record("B.editorial", "G4", False, "Read text and listen to a complete master at 1×",
                 "Synthetic scenes do not establish perceptual audio, fidelity or whole-episode readability.",
                 [after[5]], times=[after[6]["range"]], state="NEEDS_REVIEW",
                 fix="Record exact-version ratings on authorized development footage.")


def trajectory(trial, root):
    from style_quality_trajectory import execute_external
    result = execute_external(trial.checkout, root, max(1,min(120,trial.deadline-time.monotonic())))
    receipt = root/"trajectory.json"
    artifacts = [receipt, Path(result["before"]["path"]), Path(result["after"]["path"])]
    trial.record("C.revision", "G5", all(result["checks"].values()),
                 "Scope replacement, retain style, render new master and reject stale approval",
                 result["checks"], artifacts, times=[result["source_interval"]],
                 fix="Bind the edit to the current revision and rerun before approval.")
    trial.record("C.revision", "G5", result["old_review_accepted"],
                 "Reject exact bytes of an earlier revision as approval",
                 result["review_error"] or "Approval was incorrectly accepted.",
                 artifacts, control="negative", times=[result["source_interval"]],
                 fix="Re-open and review the current rendered revision.")


NATIVE_MODULES = ("cli.py", "reverse_edit.py", "reverse_extract.py", "nct_scene.py",
                  "workspace.py", "series_library.py")


def doctor(checkout):
    missing_modules = [f"app/{name}" for name in NATIVE_MODULES if not (checkout/"app"/name).is_file()]
    tools = {name: shutil.which(name) for name in ("ffmpeg", "ffprobe")}
    pillow = None
    try:
        from PIL import Image
        pillow = Image.__version__
    except (ImportError, OSError):
        pass
    issues = [f"Required native THC module is missing: {name}" for name in missing_modules]
    issues.extend(f"Install {name} or place it next to the other encoder binary in bin/." for name, executable in tools.items() if not executable)
    if not pillow:
        issues.append("The style-card renderer needs a working Pillow in this Python. Use the matching internal package or configure a local Python with Pillow.")
    return {"result": "NEEDS_SETUP" if issues else "PASS", "scope": "local development style eval",
            "python": sys.executable, "pillow": pillow, "tools": tools, "issues": issues}


def execute(checkout, out, manifest, template, font, *, case_ids=CASES, checkpoint=None):
    started = time.monotonic()
    doc, split = development_manifest(manifest)
    readiness = doctor(checkout)
    require(not readiness["issues"], "\n".join(readiness["issues"]))
    require(font.is_file(), "Pin a local font for the synthetic source-card test.")
    inputs = {"manifest":evidence(manifest.parent,manifest)["sha256"], "contract_template":media.sha(template),
              "font":media.sha(font)}
    # Pin dirty working bytes in addition to the Git revision. No sealed directory is inspected.
    release_manifest = checkout/"version-manifest.json"
    if release_manifest.is_file():
        packaged = load(release_manifest)
        revision = packaged["source_commit"]
        require(packaged["product"]=="Talking Head Cutroom" and isinstance(revision,str) and bool(revision.strip()),
                "The installed package has no readable source identity.")
    else:
        revision = tool("git","-C",checkout,"rev-parse","HEAD",timeout=15).decode().strip()
    native_files = [p for p in sorted((checkout/"app").glob("*.py"))] + sorted((checkout/"app/engine").glob("*.py"))
    hashes = {p.relative_to(checkout).as_posix():media.sha(p) for p in native_files}
    out.mkdir(parents=True, exist_ok=False)
    candidate_file = out/"target.json"
    save(candidate_file, {"id":"nguoi-cam-tien-dev","version":1,"scope":"synthetic_development","inputs":inputs})
    target = {"id":"nguoi-cam-tien-dev","version":1,"hash":media.sha(candidate_file)}
    contract = load(template)
    require(contract["style_pack_id"]==target["id"] and contract["candidate_version"]==target["version"],
            "The supplied contract names a different candidate.")
    contract["manifest_hash"] = target["hash"]
    contract_hash = validate_contract(contract)
    pinned_contract = out/"quality-contract.json"
    save(pinned_contract, contract)
    pinned_dataset = out/"development.json"
    save(pinned_dataset, doc)
    trial = Trial(out, checkout, contract, target, doc["budget"]["max_wall_seconds"])
    work = {"A":extraction, "B":lambda t, p: transfer(t,p,font), "C":trajectory}
    require(bool(case_ids) and set(case_ids) <= set(CASES), "Use the registered development case IDs.")
    selected = [case for case in doc["cases"] if case["id"] in case_ids]
    for case in selected:
        trial.current = case
        if checkpoint:
            checkpoint("check_started", case["id"])
        folder = out/case["id"]
        folder.mkdir()
        try:
            work[case["id"]](trial, folder)
        except (AssertionError, OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as exc:
            trial.record(case["id"]+".runtime", "runtime", False, "Complete the required native operations",
                         str(exc) or type(exc).__name__, [], state="ERROR", fix="Repair the dependency and rerun this development trial.")
        if checkpoint:
            checkpoint("check_finished", case["id"])
    changed = [name for name, sha in hashes.items() if not (checkout/name).is_file() or media.sha(checkout/name)!=sha]
    if changed:
        trial.record("code.changed", "G5", False, "Runtime code remains unchanged until the report is sealed",
                     changed, [], fix="Rerun on a single pinned checkout.")
    tools = {n: tool(n,"-version",timeout=15).decode().splitlines()[0] for n in ("ffmpeg","ffprobe")}
    result = dict(format="thc-style-eval/1", evaluated_scope="development", test_only=True,
                  trial_id=trial.id, target=target, target_manifest=evidence(out,candidate_file),
                  contract=contract, contract_sha256=contract_hash, split=split,
                  dependencies=[evidence(out,pinned_contract), evidence(out,pinned_dataset)],
                  pin=dict(code_commit=revision, working_files=hashes,
                           runner_sha256=media.sha(__file__), prompt_version=None, model=None,
                           provider=None, tools=tools, python=sys.version, grader=GRADER,
                           dataset_version=doc["dataset_version"], cache_mode="cold_isolated",
                           budget=doc["budget"], paid_calls=0, wall_seconds=round(time.monotonic()-started,3)),
                  attempts=dict(first=len(selected), bounded_repairs=0, retries=0, human_interventions=0),
                  calls=trial.calls, checks=trial.records, summary=summarize(contract,trial.records))
    save(out/"report.json", result)
    (out/"review.html").write_text(view(result),encoding="utf-8")
    return result


def rubric_request(report_path, artifact_path):
    """Prepare a blind, read-only request for an observer of a specific MP4."""
    report = load(report_path)
    root = report_path.parent.resolve(strict=True)
    require(report.get("test_only") is True and report.get("evaluated_scope") == "development",
            "This observer only accepts development reports.")
    verify_report_target(root, report)
    artifact = evidence(root, root/artifact_path)
    require(Path(artifact["path"]).suffix.lower() == ".mp4" and any(
        artifact in row["evidence_refs"] for row in report["checks"] if row.get("control") == "positive"),
        "Select a playable, unchanged artifact recorded by a positive development case.")
    source = root/artifact["path"]
    duration = media.duration(media.stream(source,"video"))
    prompt = DEFAULTS/"model-grader.md"
    return dict(format="thc-style-rubric-request/1", target_hash=artifact["sha256"],
                context="Synthetic working sample", media_path=str(source),
                visible_ranges=[[0,duration]], rubric_version="style-rubric/1",
                prompt=prompt.read_text(encoding="utf-8"), prompt_sha256=media.sha(prompt),
                allowed_actions=["observe","rate","abstain"], decision_authority="none")


def main(argv=None):
    import style_promotion

    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action",required=True)
    run = sub.add_parser("run")
    run.add_argument("--checkout",type=Path,default=HERE.parent)
    for option in ("out","font"):
        run.add_argument("--"+option, required=True, type=Path)
    run.add_argument("--manifest", type=Path, default=DEFAULTS/"development.json")
    run.add_argument("--contract", type=Path, default=DEFAULTS/"contract.json")
    setup = sub.add_parser("doctor", help="Check native style modules, encoder and the Pillow runtime.")
    setup.add_argument("--checkout", type=Path, default=HERE.parent)
    inspect = sub.add_parser("summary")
    inspect.add_argument("report",type=Path)
    inspect.add_argument("--require-technical-gate", action="store_true",
                         help="Exit nonzero for missing or unresolved required checks. Never approves a style pack.")
    observe = sub.add_parser("rubric-request")
    observe.add_argument("report",type=Path)
    observe.add_argument("--artifact",required=True,type=Path)
    style_promotion.add_commands(sub)
    a = parser.parse_args(argv)
    try:
        if a.action in style_promotion.COMMANDS:
            result = style_promotion.dispatch(a)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        if a.action=="doctor":
            result=doctor(a.checkout.resolve(strict=True))
            print(json.dumps(result, ensure_ascii=False))
            return 2 if result["issues"] else 0
        if a.action=="rubric-request":
            result=rubric_request(a.report,a.artifact)
        elif a.action=="summary":
            report=load(a.report)
            verify_report_target(a.report.parent, report)
            require(all(verify_evidence(a.report.parent,r) for r in report["dependencies"]),
                    "Trial dependencies changed.")
            for check_row in report["checks"]:
                for ref in check_row["evidence_refs"]:
                    require(ref == evidence(a.report.parent,a.report.parent/ref["path"]), "Trial artifact changed.")
            result=summarize(report["contract"],report["checks"])
        else:
            report=execute(a.checkout.resolve(strict=True),a.out.resolve(),a.manifest.resolve(),
                           a.contract.resolve(),a.font.resolve(strict=True))
            result=dict(report=str(a.out.resolve()/"report.json"), view=str(a.out.resolve()/"review.html"),
                        **report["summary"])
        print(json.dumps(result,ensure_ascii=False,indent=2))
        if a.action=="rubric-request":
            return 0
        if a.action == "summary" and a.require_technical_gate and not result["technical_gate"]:
            return 2
        return 1 if result["counts"]["failed"] or result["negative_control_errors"] or (
            a.action=="run" and any(r["result"]=="ERROR" for r in report["checks"])) else 0
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        print(json.dumps(dict(status="ERROR", error=str(exc)),ensure_ascii=False),file=sys.stderr)
        return 3
