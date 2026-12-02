
"""Local benchmark jobs using the existing AMOS worker launcher and OS locks."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import subprocess
import threading
from engine import media
import time
from uuid import uuid4

from automarketing.production import RenderBusy, render_lock
from automarketing.render_jobs import launch_worker
from product_benchmark import (APP, ID, ROOT, STATES, commit, compare, dependency_fingerprint,
                               manifest, read_runs, root_for, rows_for, run_folder, runtime, status)
from revisions import digest
from style_quality import load, save, timestamp

EVENTS = {"task_started", "check_started", "check_finished", "artifact_created", "task_blocked", "task_finished"}
TERMINAL = {"COMPLETED", "ERROR", "BLOCKED", "CANCELLED", "INTERRUPTED"}
HEARTBEAT_SECONDS = 10
LOST_AFTER_SECONDS = 35


class Cancelled(Exception):
    pass


def age(value):
    return (datetime.now(timezone.utc) - datetime.fromisoformat(value)).total_seconds()


def optional(path, default):
    return load(path) if path.is_file() else default


def read_attempt(folder):
    request = load(folder/"request.json")
    if request["id"] != folder.name or request["format"] != "thc-product-run/1":
        raise ValueError("Benchmark attempt identity changed.")
    if not set(request["cases"]) <= {"A","B","C","P"} or not request["cases"]:
        raise ValueError("Benchmark attempt has unknown development case IDs.")
    completion = optional(folder/"result.json", {})
    if completion and (completion["run_id"] != request["id"] or completion["state"] not in TERMINAL):
        raise ValueError("Invalid benchmark result identity.")
    heartbeat = optional(folder/"heartbeat.json", {}).get("at")
    events = [load(file) for file in sorted((folder/"events").glob("*.json"))]
    if any(event["task_id"]!=request["id"] or event["type"] not in EVENTS for event in events):
        raise ValueError("Invalid benchmark event.")
    state = completion.get("state")
    if state is None:
        state = "QUEUED" if age(request["submitted"]) <= LOST_AFTER_SECONDS else "INTERRUPTED"
        if events and events[0]["type"] == "task_started":
            try:
                with render_lock(folder):
                    state = optional(folder/"result.json", {}).get("state", "INTERRUPTED")
            except RenderBusy:
                state = "RUNNING" if heartbeat and age(heartbeat) <= LOST_AFTER_SECONDS else "DISCONNECTED"
            if state in TERMINAL:
                completion = optional(folder/"result.json", {})
    return dict(request=request, state=state, events=events, heartbeat=heartbeat, completion=completion, folder=folder)


def submit(workspace, args):
    if not isinstance(args, dict) or set(args) - {"suite","retry_of","rerun_unresolved"}:
        raise ValueError("Send a registered suite ID or a retry run ID.")
    if type(args.get("rerun_unresolved", False)) is not bool:
        raise ValueError("Invalid rerun selection.")
    baseline = manifest()
    root = root_for(workspace)
    root.mkdir(parents=True, exist_ok=True)
    with render_lock(root):
        prior = read_runs(workspace)
        if any(run["state"] in {"QUEUED","RUNNING","DISCONNECTED"} for run in prior):
            raise RenderBusy("Workspace đã có một benchmark đang chạy.")
        previous = None
        if args.get("retry_of"):
            previous = read_attempt(run_folder(workspace, args["retry_of"]))
            if previous["state"] not in TERMINAL:
                raise ValueError("Wait for the current attempt before retrying.")
        suite = previous["request"]["suite"] if previous else args.get("suite")
        if not isinstance(suite,str) or suite not in baseline["suites"]:
            raise ValueError("Unknown benchmark suite.")
        cases = list(previous["request"]["cases"] if previous else baseline["suites"][suite]["cases"])
        if args.get("rerun_unresolved"):
            current = status(workspace)
            pending = {c["case_id"] for c in current["criteria"]
                       if c["evidence_freshness"] == "STALE" or c["verification_result"] in {"FAIL","ERROR","BLOCKED","INCONCLUSIVE","NOT_RUN"}}
            cases = [case for case in cases if case in pending]
            if not cases:
                raise ValueError("Không có ca tự động nào cần chạy lại trong bộ này.")
        run_id = uuid4().hex
        run = run_folder(workspace,run_id)
        run.mkdir()
        (run/"events").mkdir()
        attempt = 1 + max((a["request"]["attempt"] for a in prior if a["request"]["first_id"] ==
                           previous["request"]["first_id"]), default=0) if previous else 1
        request = dict(format="thc-product-run/1", id=run_id, suite=suite, cases=cases, attempt=attempt,
                       first_id=previous["request"]["first_id"] if previous else run_id,
                       retry_of=previous["request"]["id"] if previous else None, submitted=timestamp(),
                       benchmark_version=baseline["benchmark_version"], baseline_sha256=digest(baseline),
                       scope_change=baseline["scope_change"], runtime=runtime(), source_commit=commit(),
                       budget=baseline["suites"][suite], context="development")
        save(run/"request.json", request)
        try:
            launch_worker(run/"worker.log", "product_benchmark_jobs", "worker", "--workspace", str(Path(workspace).resolve()), run_id)
        except OSError as error:
            save(run/"result.json", dict(run_id=run_id,state="ERROR",message=str(error),ended=timestamp()))
    return read_attempt(run)["request"]


def cancel(workspace, run_id):
    folder = run_folder(workspace,run_id)
    current = read_attempt(folder)
    if current["state"] not in TERMINAL:
        save(folder/"cancel.json", {"run_id":run_id, "requested_at":timestamp()})
        return dict(run_id=run_id, state="CANCEL_REQUESTED")
    return dict(run_id=run_id, state=current["state"])


def grade(row, report):
    selected = rows_for(row, report)
    check_statuses = {r["check_id"]:r["result"] for r in selected if r["control"]=="positive"}
    required_controls = {"A.crop", "B.transfer", "C.revision"} & set(row["required_checks"])
    negative = {r["check_id"]:r["result"] for r in selected if r["control"]=="negative"}
    negative_valid = required_controls <= set(negative) and all(value=="FAIL" for value in negative.values())
    if any(r["result"]=="ERROR" for r in selected):
        outcome, reason = "ERROR", "Harness hoặc renderer gặp lỗi."
    elif not negative_valid or any(r["result"]=="FAIL" for r in selected if r["control"]=="positive"):
        outcome, reason = "FAIL", "Kết quả sai điều kiện hoặc đối chứng lỗi được chấp nhận."
    elif not set(row["required_checks"]) <= set(check_statuses):
        outcome, reason = "INCONCLUSIVE", "Thiếu kiểm tra bắt buộc."
    elif all(check_statuses[key]=="PASS" for key in row["required_checks"]):
        outcome, reason = "PASS", "Các kiểm tra đã chạy trên dữ liệu development."
    else:
        outcome, reason = "INCONCLUSIVE", "Cần thêm bằng chứng hoặc lượt xem và nghe."
    if outcome not in STATES or (outcome=="PASS" and any(not check["evidence_refs"] for check in selected)):
        raise ValueError("Invalid benchmark outcome or missing evidence.")
    return dict(verification_result=outcome, details=reason, checks=selected,
                commands=[cmd for cmd in report["calls"] if cmd["case"]==row["case_id"]])


def fixture_hashes(report, directory, cases):
    inputs = {entry["path"]:entry["sha256"] for entry in report.get("dependencies", [])}
    names = {
        "A": ("A/references/continuous.mp4",),
        "B": tuple(f"B/{take}/{name}" for take in ("before","after")
                   for name in ("payload.json","recording.mp4","recording.srt","source.txt")),
        "C": ("C/preset.json", "C/sources/episode-a.mp4", "C/sources/episode-b.mp4",
              "C/sources/demo-before.mp4", "C/sources/demo-after.mp4"),
        "P": ("prefix-inputs.json",),
    }
    for case in cases:
        for name in names[case]:
            file = directory/name
            inputs[name] = media.sha(file) if file.is_file() else None
    return inputs


def prefix_suite(directory, checkpoint, seconds):
    """Use the production serializer and the existing no-provider restart probe."""
    import cache_probe
    from style_quality import check, evidence
    from request_observability import sha
    checkpoint("check_started","P")
    directory.mkdir()
    inputs = [{"case":name,"input_sha256":sha(value),"prompt_version":version}
              for name,value,version in cache_probe.contexts()]
    save(directory/"prefix-inputs.json", inputs)
    path = directory/"prefix-report.json"
    argv = [sys.executable,"-B","-X","utf8",str(APP/"cache_probe.py"),"--out",str(path)]
    process = subprocess.run(argv,capture_output=True,timeout=seconds,**media.launch_options())
    report = load(path) if path.is_file() else None
    if report is None:
        raise ValueError("The production request serializer did not write a result.")
    first, changed = (report["cases"][index]["receipt"] for index in (0,2))
    matched = (process.returncode==0 and all(report["checks"].values())
               and first["stable_message_prefix_sha256"] == changed["stable_message_prefix_sha256"]
               and first["messages_sha256"] != changed["messages_sha256"])
    refs = [evidence(directory,file) for file in (path,directory/"prefix-inputs.json")]
    record = check({"control":"positive","case_id":"P"},"P.prefix","request", "PASS" if matched else "FAIL",
                   "The fixed prefix persists when the episode changes; a new process reproduces the request ID.",
                   {"prefix_matched":matched,"provider_cache":"UNKNOWN","checks":report["checks"]},
                   refs=refs,reason=None if matched else "The fixed prefix no longer matches.")
    checkpoint("check_finished","P")
    return dict(checks=[record], calls=[dict(case="P",operation="serialize-and-restart",command=argv,exit_code=process.returncode)],
                dependencies=[], trial_id=uuid4().hex)


def work(workspace, run_id):
    from style_quality_harness import DEFAULTS, doctor, execute

    folder = run_folder(workspace,run_id)
    with render_lock(folder, wait=True):
        if (folder/"result.json").exists() or (folder/"events/000-task_started.json").exists():
            return
        request = load(folder/"request.json")
        baseline = manifest()
        started = time.monotonic()
        stop = threading.Event()
        counter = 0

        def event(kind, case=None, message=None):
            nonlocal counter
            assert kind in EVENTS
            save(folder/"events"/f"{counter:03}-{kind}.json", dict(
                task_id=run_id, at=timestamp(), type=kind, case_id=case, message=message,
                criterion_ids=[r["criterion_id"] for r in baseline["criteria"] if case and r["case_id"]==case]))
            counter += 1

        def heartbeat():
            while not stop.is_set():
                save(folder/"heartbeat.json", {"run_id":run_id, "at":timestamp()})
                if stop.wait(HEARTBEAT_SECONDS):
                    break

        def checkpoint(kind, case=None):
            if (folder/"cancel.json").is_file():
                raise Cancelled("Đã dừng sau checkpoint. Các file xuất thử vẫn còn.")
            if time.monotonic()-started > request["budget"]["max_wall_seconds"]:
                raise TimeoutError("Benchmark vượt thời gian cho phép.")
            if kind:
                event(kind, case)

        worker = threading.Thread(target=heartbeat, daemon=True)
        save(folder/"heartbeat.json", {"run_id":run_id, "at":timestamp()})
        event("task_started", message="THC benchmark worker")
        worker.start()
        end = dict(run_id=run_id)
        try:
            checkpoint(None)
            if request["baseline_sha256"] != digest(baseline) or request["runtime"] != runtime():
                raise ValueError("Runtime hoặc baseline đã đổi sau khi tạo yêu cầu.")
            context = request["cases"]==["P"]
            setup = {"issues":[]} if context else doctor(ROOT)
            if setup["issues"]:
                end.update(state="BLOCKED", message=" ".join(setup["issues"]))
                event("task_blocked", message=end["message"])
            else:
                registered = [c for c in baseline["criteria"] if c["case_id"] in request["cases"]]
                pin = {c["criterion_id"]:dependency_fingerprint(c,request["runtime"]) for c in registered}
                if context:
                    report = prefix_suite(folder/"trial",checkpoint,request["budget"]["max_wall_seconds"])
                else:
                    report = execute(ROOT,folder/"trial",DEFAULTS/"development.json",DEFAULTS/"contract.json",
                                     APP/"fonts/DejaVuSans-Bold.ttf",case_ids=request["cases"],checkpoint=checkpoint)
                checkpoint(None)
                results = {c["criterion_id"]:grade(c,report) for c in registered}
                end.update(state="COMPLETED", criteria=results, fingerprints=pin,
                           summary={state:sum(r["verification_result"]==state for r in results.values())
                                    for state in ("PASS","FAIL","ERROR","INCONCLUSIVE")},
                           input_hashes=fixture_hashes(report,folder/"trial",request["cases"]), trial_id=report["trial_id"])
                event("artifact_created", message="Lưu biên nhận và clip thử từ trình dựng THC.")
        except Cancelled as error:
            end.update(state="CANCELLED",message=str(error))
        except Exception as error:
            end.update(state="ERROR",message=f"{type(error).__name__}: {error}")
        finally:
            stop.set()
            worker.join()
        end.update(ended=timestamp(), duration_seconds=round(time.monotonic()-started,3))
        event("task_finished",message=end["state"])
        save(folder/"result.json",end)


def task_event(workspace, action, value):
    root = root_for(workspace)/"tasks"
    root.mkdir(parents=True,exist_ok=True)
    if root.resolve()!=root:
        raise ValueError("Invalid task event directory.")
    path = root/(value+".json")
    with render_lock(root):
        if action=="start":
            baseline = manifest()
            criterion = next((row for row in baseline["criteria"] if row["criterion_id"]==value),None)
            if not criterion:
                raise ValueError("Choose a criterion from the current benchmark baseline.")
            task_id = uuid4().hex
            event = "task_started"
            task = dict(id=task_id,criterion=value,title=criterion["title"],source="explicit-codex-worklog",events=[])
            path = root/(task_id+".json")
        else:
            if not ID.fullmatch(value) or path.resolve()!=path or not path.is_file():
                raise ValueError("Choose a task ID from the active workspace.")
            task = load(path)
            if task["events"][-1]["type"] in ("task_finished","task_blocked"):
                return task
            event = {"heartbeat":"heartbeat","finish":"task_finished","block":"task_blocked"}[action]
        task["events"].append(dict(type=event,at=timestamp(),task_id=task["id"],criterion_id=task["criterion"]))
        save(path,task)
        return task


def observed_tasks(workspace):
    root = root_for(workspace)/"tasks"
    if not root.is_dir() or root.resolve()!=root:
        return []
    tasks = []
    for file in root.glob("*.json"):
        if not ID.fullmatch(file.stem) or file.resolve()!=file:
            continue
        task = load(file)
        last = task["events"][-1]
        if last["type"] in ("task_finished","task_blocked"):
            state = "BLOCKED" if last["type"]=="task_blocked" else "COMPLETED"
        else:
            state = "RUNNING" if age(last["at"]) <= LOST_AFTER_SECONDS else "DISCONNECTED"
        tasks.append({**task,"state":state,"updated_at":last["at"]})
    return sorted(tasks,key=lambda task:task["updated_at"],reverse=True)


def run(argv=None):
    from headless_cli import workspace as resolve
    parser = argparse.ArgumentParser(prog="thc benchmark", description=__doc__)
    actions = parser.add_subparsers(dest="action",required=True)
    for action in ("status","report","run","compare","cancel","resume","task","worker"):
        sub = actions.add_parser(action)
        sub.add_argument("--workspace")
        if action=="run":
            sub.add_argument("--suite",choices=("smoke","core-e2e","context"),default="smoke")
            sub.add_argument("--rerun-unresolved",action="store_true")
        if action=="report":
            sub.add_argument("--format",choices=("json",),default="json")
        if action in ("run","resume"):
            sub.add_argument("--wait",action="store_true")
        if action in ("resume","worker","cancel"):
            sub.add_argument("run_id")
        if action=="task":
            sub.add_argument("operation",choices=("start","heartbeat","finish","block"))
            sub.add_argument("id")
        if action=="compare":
            sub.add_argument("before")
            sub.add_argument("after")
    a = parser.parse_args(argv)
    workspace = resolve(a.workspace)
    if a.action=="worker":
        work(workspace,a.run_id)
        return 0
    if a.action in ("status","report"):
        result = status(workspace)
    elif a.action=="compare":
        result = compare(workspace,a.before,a.after)
    elif a.action=="cancel":
        result = cancel(workspace,a.run_id)
    elif a.action=="task":
        result = task_event(workspace,a.operation,a.id)
    else:
        body = dict(suite=a.suite,rerun_unresolved=a.rerun_unresolved) if a.action=="run" else dict(retry_of=a.run_id)
        result = submit(workspace,body)
        if a.wait:
            while True:
                check = read_attempt(run_folder(workspace,result["id"]))
                if check["state"] in TERMINAL or check["state"]=="DISCONNECTED":
                    result = dict(check["request"],state=check["state"],result=check["completion"].get("summary"),
                                  message=check["completion"].get("message"))
                    break
                time.sleep(.5)
    print(json.dumps(result,ensure_ascii=False,indent=2))
    return {"ERROR":1, "BLOCKED":3, "CANCELLED":130, "DISCONNECTED":4, "INTERRUPTED":4}.get(result.get("state"),0)


if __name__=="__main__":
    sys.exit(run())

