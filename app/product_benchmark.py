
"""Evidence and scoring for the local THC product progress page."""

from functools import lru_cache
import importlib.metadata
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys

from engine import media
from revisions import digest
from style_quality import load

APP = Path(__file__).resolve().parent
ROOT = APP.parent
BASELINE = APP / "benchmarks/product-v2.json"
ID = re.compile(r"[a-f0-9]{32}")
SCOPES = ("CORE", "RELEASE", "OPTIONAL")
STATES = {"NOT_RUN", "PASS", "FAIL", "BLOCKED", "ERROR", "INCONCLUSIVE", "NOT_APPLICABLE"}
IMPLEMENTATION = {"NOT_STARTED", "DESIGNED", "IN_PROGRESS", "IMPLEMENTED"}
EVIDENCE_SUFFIXES = {".mp4", ".png", ".jpg", ".jpeg", ".json", ".srt", ".txt"}


def manifest():
    baseline = load(BASELINE)
    criteria = baseline["criteria"]
    ids = {row["criterion_id"] for row in criteria}
    if (baseline["format"] != "thc-product-baseline/1" or type(baseline["benchmark_version"]) is not int
            or len(ids) != len(criteria)):
        raise ValueError("Invalid benchmark baseline identity.")
    if set(baseline["suites"]) != {"smoke", "core-e2e", "context"}:
        raise ValueError("Benchmark suites must be explicitly registered.")
    registered = {case for suite in baseline["suites"].values() for case in suite["cases"]}
    if registered != {"A", "B", "C", "P"}:
        raise ValueError("The development runner only supports the registered style and prefix cases.")
    prior = set()
    for row in criteria:
        if (not re.fullmatch(r"[a-z][a-z0-9.]+", row["criterion_id"]) or row["scope"] not in SCOPES or row["implementation_state"] not in IMPLEMENTATION
                or type(row["weight"]) is not int or row["weight"] < 1
                or type(row["critical_gate"]) is not bool or type(row["requires_human_review"]) is not bool
                or row["benchmark_version"] != baseline["benchmark_version"]
                or not set(row["dependency_ids"]) <= prior or not row["required_evidence"]
                or (row["case_id"] is not None and (row["case_id"] not in registered or not row["required_checks"]))):
            raise ValueError("Invalid criterion or dependency order: " + row["criterion_id"])
        prior.add(row["criterion_id"])
    for item in baseline["journeys"]:
        if not item["criteria"] or not set(item["criteria"]) <= ids:
            raise ValueError("Journey refers to an unknown criterion.")
    return baseline


def root_for(workspace):
    root = Path(workspace).resolve()
    folder = root / "benchmarks" / "product-progress"
    if folder.resolve() != folder:
        raise ValueError("Benchmark directory must be inside the workspace.")
    return folder


def run_folder(workspace, run_id):
    if not isinstance(run_id, str) or not ID.fullmatch(run_id):
        raise ValueError("Invalid benchmark run ID.")
    folder = root_for(workspace) / run_id
    if folder.resolve() != folder:
        raise ValueError("Invalid benchmark run directory.")
    return folder


@lru_cache(maxsize=96)
def _hashed_file(path, device, inode, length, modified, changed):
    return media.sha(path)


def file_identity(path):
    info = path.stat()
    return _hashed_file(path, info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def runtime():
    resolved = {name: shutil.which(name) for name in ("ffmpeg", "ffprobe")}
    try:
        pillow = importlib.metadata.version("Pillow")
    except importlib.metadata.PackageNotFoundError:
        pillow = None
    return dict(python=platform.python_version(), platform=sys.platform, architecture=platform.machine(),
                pillow=pillow, tools={name: file_identity(Path(executable).resolve()) if executable else None
                                     for name, executable in resolved.items()})


def commit():
    package = ROOT / "version-manifest.json"
    if package.is_file():
        return load(package).get("source_commit")
    try:
        answer = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True,
                                timeout=5, text=True, check=True, **media.launch_options())
        return answer.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None


def dependency_fingerprint(criterion, environment):
    files = {}
    for name in criterion["dependency_paths"]:
        path = (ROOT / name).resolve()
        if not path.is_relative_to(ROOT):
            raise ValueError("A benchmark dependency is outside the checkout.")
        if name.endswith("/"):
            for member in sorted(path.glob("*.py")):
                files[member.relative_to(ROOT).as_posix()] = file_identity(member)
            if not path.is_dir():
                files[name] = None
        else:
            files[name] = file_identity(path) if path.is_file() else None
    required = {"python","platform","architecture"}
    if criterion["case_id"] in ("A","B","C"):
        required.add("tools")
    if criterion["case_id"] in ("B","C"):
        required.add("pillow")
    tools = {key: environment[key] for key in sorted(required)}
    return dict(files=files, runtime=tools, sha256=digest([criterion, files, tools]))


def source_link(criterion):
    entry = criterion["source"]
    file = ROOT / entry["path"]
    number = None
    if file.is_file():
        with file.open(encoding="utf-8") as source:
            number = next((line for line, text in enumerate(source, 1) if entry["anchor"] in text), None)
    return dict(path=entry["path"], line=number)


def safe_evidence_file(folder, reference):
    relative = Path(reference["path"])
    parent = folder / "trial"
    if relative.is_absolute() or ".." in relative.parts or relative.suffix.lower() not in EVIDENCE_SUFFIXES:
        raise ValueError("Unsupported benchmark evidence path.")
    file = (parent / relative).resolve(strict=True)
    if not file.is_relative_to(parent) or not file.is_file():
        raise ValueError("Benchmark evidence is outside the run.")
    if file.stat().st_size != reference["bytes"] or file_identity(file) != reference["sha256"]:
        raise ValueError("Benchmark evidence changed.")
    return file


def read_runs(workspace):
    # Read only the registered public attempt records. No search of media or sealed fixtures.
    root = root_for(workspace)
    if not root.is_dir():
        return []
    from product_benchmark_jobs import read_attempt
    attempts = []
    for folder in root.iterdir():
        if ID.fullmatch(folder.name) and folder.resolve() == folder and (folder/"request.json").is_file():
            attempts.append(read_attempt(folder))
    return sorted(attempts, key=lambda attempt: (attempt["request"]["submitted"], attempt["request"]["id"]))


def rows_for(criterion, report):
    wanted = set(criterion["required_checks"])
    return [row for row in report.get("checks", [])
            if row["check_id"] in wanted or row["check_id"] in (criterion["case_id"]+".runtime", "code.changed")]


def read_criterion(criterion, attempts, fingerprints, baseline):
    ident, case = criterion["criterion_id"], criterion["case_id"]
    relevant = [a for a in attempts if case in a["request"]["cases"]]
    terminal = [a for a in relevant if a["state"] in {"COMPLETED", "ERROR", "BLOCKED", "CANCELLED", "INTERRUPTED"}]
    current = terminal[-1] if terminal else None
    result = dict(criterion, source=source_link(criterion), verification_result="NOT_RUN",
                  evidence_freshness="UNKNOWN", human_review="PENDING" if criterion["requires_human_review"] else "NOT_REQUIRED",
                  checks=[], run_id=None, details=criterion["next_action"] or "Chạy bộ benchmark để thu bằng chứng.",
                  history=[dict(run_id=a["request"]["id"], state=a["state"], at=a["request"]["submitted"],
                                result=a.get("completion", {}).get("criteria", {}).get(ident, {}).get("verification_result"))
                           for a in relevant])
    if not current:
        return result
    request, completion = current["request"], current.get("completion", {})
    result["run_id"] = request["id"]
    result["details"] = completion.get("message") or result["details"]
    if current["state"] != "COMPLETED":
        result["verification_result"] = {"BLOCKED": "BLOCKED", "ERROR": "ERROR"}.get(current["state"], "INCONCLUSIVE")
        return result
    outcome = completion.get("criteria", {}).get(ident)
    if not outcome:
        result.update(evidence_freshness="STALE", details="Tiêu chí này chưa có trong lần chạy trước.")
        return result
    result.update(verification_result=outcome["verification_result"], details=outcome["details"],
                  commands=outcome["commands"], checks=outcome["checks"])
    previous = completion["fingerprints"].get(ident)
    result["commands"] = outcome["commands"]
    if request["baseline_sha256"] != digest(baseline):
        result.update(evidence_freshness="STALE", freshness_reason="Phạm vi benchmark đã đổi.")
    elif previous and previous["sha256"] != fingerprints[ident]["sha256"]:
        old, new = previous["files"], fingerprints[ident]["files"]
        changed = [name for name in sorted(set(old) | set(new)) if old.get(name) != new.get(name)]
        result.update(evidence_freshness="STALE", freshness_reason="Dependency đã đổi.",
                      changed_dependencies=changed or ["Runtime hoặc cấu hình tiêu chí"])
    else:
        result["evidence_freshness"] = "CURRENT" if previous else "UNKNOWN"
    for check in result["checks"]:
        for artifact in check["evidence_refs"]:
            try:
                safe_evidence_file(current["folder"], artifact)
            except (OSError, ValueError):
                result.update(evidence_freshness="STALE", freshness_reason="Tệp bằng chứng đã đổi hoặc bị thiếu.")
                continue
            from urllib.parse import quote
            artifact["url"] = "/api/benchmark/evidence/" + request["id"] + "?file=" + quote(artifact["path"], safe="")
    return result


def score(rows):
    selected = [r for r in rows if not (r["verification_result"] == "NOT_APPLICABLE" and r.get("approved_na_reason"))]
    achieved = [r for r in selected if r["eligible_pass"]]
    total_weight = sum(r["weight"] for r in selected)
    passed_weight = sum(r["weight"] for r in achieved)
    return dict(passed=len(achieved), total=len(selected), assessed=sum(r["verification_result"] in {"PASS","FAIL"} for r in selected),
                stale=sum(r["evidence_freshness"]=="STALE" for r in selected),
                not_run=sum(r["verification_result"]=="NOT_RUN" for r in selected),
                unresolved=len(selected)-len(achieved), passed_weight=passed_weight, total_weight=total_weight,
                percent=round(100*passed_weight/total_weight,1) if total_weight else None)


def status(workspace):
    baseline = manifest()
    environment = runtime()
    attempts = read_runs(workspace)
    fingerprints = {c["criterion_id"]: dependency_fingerprint(c, environment) for c in baseline["criteria"] if c["case_id"]}
    rows = [read_criterion(c, attempts, fingerprints, baseline) for c in baseline["criteria"]]
    passed = set()
    for row in rows:
        row["eligible_pass"] = (row["verification_result"] == "PASS" and row["evidence_freshness"] == "CURRENT"
                                and row["human_review"] in {"NOT_REQUIRED", "APPROVED"}
                                and set(row["dependency_ids"]) <= passed)
        if row["eligible_pass"]:
            passed.add(row["criterion_id"])
    summaries = {scope: score([r for r in rows if r["scope"]==scope]) for scope in SCOPES}
    mandatory = [row for row in rows if row["scope"] != "OPTIONAL"]
    gates = [row for row in mandatory if row["critical_gate"]]
    journeys = [dict(j, passed=all(key in passed for key in j["criteria"])) for j in baseline["journeys"]]
    remaining = [row for row in gates if not row["eligible_pass"]]
    next_steps = sorted(remaining, key=lambda r: (
        r["verification_result"] not in {"FAIL","BLOCKED","ERROR"}, r["scope"] != "CORE"
    ))[:3]
    stored = Path(workspace)/"workspace.json"
    exports = load(stored).get("exports",[]) if stored.is_file() else []
    used_versions = sorted({a["request"]["benchmark_version"] for a in attempts} | {baseline["benchmark_version"]})
    return dict(format="thc-product-status/1", benchmark_version=baseline["benchmark_version"],
                current_baseline_sha256=digest(baseline), scope_change=baseline["scope_change"],
                checkout=dict(commit=commit(), root=str(ROOT), runtime=environment),
                counts=summaries, mvp=score(mandatory), critical=score(gates),
                latest_success=next((r["title"] for r in sorted(rows, key=lambda r: r["history"][-1]["at"] if r["history"] else "", reverse=True) if r["eligible_pass"]), None),
                journeys=journeys, criteria=rows, suites=baseline["suites"], versions=used_versions,
                tasks=observed_tasks(workspace),
                runs=[dict(a["request"], state=a["state"], events=a["events"], heartbeat=a["heartbeat"],
                           result=a.get("completion", {}).get("summary"), message=a.get("completion", {}).get("message"),
                           ended=a.get("completion", {}).get("ended"), duration_seconds=a.get("completion", {}).get("duration_seconds"))
                      for a in reversed(attempts)],
                implementation={state:sum(r["implementation_state"]==state for r in rows) for state in sorted(IMPLEMENTATION)},
                media_pending=sum(e.get("verdict")=="NEEDS_REVIEW" for e in exports),
                blocker=next_steps[0]["title"] if next_steps else None,
                next_steps=[dict(title=r["title"], action=r["next_action"] or "Điều tra kết quả và chạy lại ca.", criterion_id=r["criterion_id"]) for r in next_steps],
                final_evaluation="NOT_RUN",
                updated_at=attempts[-1]["events"][-1]["at"] if attempts and attempts[-1]["events"] else None)


def observed_tasks(workspace):
    from product_benchmark_jobs import observed_tasks as read_tasks
    return read_tasks(workspace)


def attempt_details(workspace, run_id):
    from product_benchmark_jobs import read_attempt
    attempt = read_attempt(run_folder(workspace, run_id))
    completion = attempt["completion"]
    results = completion.get("criteria", {})
    from urllib.parse import quote
    for value in results.values():
        for check in value["checks"]:
            for artifact in check["evidence_refs"]:
                try:
                    safe_evidence_file(attempt["folder"], artifact)
                except (OSError, ValueError):
                    continue
                artifact["url"] = "/api/benchmark/evidence/" + run_id + "?file=" + quote(artifact["path"], safe="")
    return dict(request=attempt["request"], state=attempt["state"], events=attempt["events"],
                results=results, message=completion.get("message"), duration_seconds=completion.get("duration_seconds"))


def evidence_path(workspace, run_id, name):
    folder = run_folder(workspace, run_id)
    from product_benchmark_jobs import read_attempt
    attempt = read_attempt(folder)
    if attempt["state"] != "COMPLETED":
        raise FileNotFoundError("No completed evidence.")
    for criterion in attempt["completion"]["criteria"].values():
        for check in criterion["checks"]:
            for reference in check["evidence_refs"]:
                if name == reference["path"]:
                    return safe_evidence_file(folder, reference)
    raise FileNotFoundError("Unknown evidence.")


def compare(workspace, before_id, after_id):
    from product_benchmark_jobs import read_attempt
    first, second = [read_attempt(run_folder(workspace, item)) for item in (before_id, after_id)]
    controls = ("baseline_sha256", "suite", "cases", "runtime")
    differences = [key for key in controls if first["request"][key] != second["request"][key]]
    left, right = (item["completion"].get("input_hashes") for item in (first, second))
    if not left or left != right:
        differences.append("fixture_hashes")
    if differences or any(item["state"] != "COMPLETED" for item in (first, second)):
        return dict(comparable=False, differences=differences, reason="Cần hai lần chạy hoàn tất với cùng baseline, ca và runtime.")
    one, two = [item["completion"]["criteria"] for item in (first,second)]
    return dict(comparable=True, before=before_id, after=after_id, changes=[
        dict(criterion_id=key,before=one[key]["verification_result"],after=two[key]["verification_result"])
        for key in one if key in two and one[key]["verification_result"] != two[key]["verification_result"]
    ])

