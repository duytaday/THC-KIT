"""THC workspace storage policy, durable cleanup plans and render admission."""
from collections import defaultdict
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import time
from uuid import uuid4

from storage_files import WindowsFile, bounded, fs_identity, local

MIB = 1024 ** 2
POLICY_VERSION = 1
# These exact intermediates are also recognized by the older THC project_storage module.
SCRATCH = (
    "picture-and-voice.mov", "mixed.mov", "rejected-cache-master.mp4",
    "caption-prefix/edit.mp4", "caption-prefix/video.mp4",
    "caption-prefix/tail.mp4", "caption-prefix/joined.mp4",
)
ACTIVE = {"Queued", "Rendering", "RUNNING", "PENDING", "RENDERING"}
RESUMABLE = ACTIVE | {"Interrupted", "INTERRUPTED"}
COST = {"scratch": 0, "cache": 1, "proxy": 2, "preview": 3}
DEFAULT = {
    "managed_roots": ["exports", "failed", "disposable"],
    "protected_roots": [],
    "retention_seconds": {"scratch": 3600, "cache": 86400, "proxy": 86400, "preview": 604800},
    "pins": [], "reserve_bytes": 512 * MIB, "batch_bytes": 2048 * MIB,
    "batch_files": 100, "max_regeneration_cost": 3, "auto_types": ["scratch"],
}
PROTECTED = {"assets", "exports", "transcripts", "series-cache", "comparisons",
             "benchmarks", "reference-library", "animations", "style-previews",
             "datasets", "rag", "style-packs", "auto-runs", ".storage"}
EXPENSIVE = {"asr", "models", "adapters", "checkpoints", "embeddings"}


def dump(path, value):
    raw = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    tmp = path.with_name("." + uuid4().hex + ".tmp")
    try:
        with tmp.open("xb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def key(value):
    return str(value).replace("\\", "/").rstrip("/").casefold()


def path_match(path, root):
    return path == root or path.startswith(root + "/")


def strings(value):
    if isinstance(value, dict):
        for child in value.values():
            yield from strings(child)
    elif isinstance(value, (list, tuple)):
        for child in value:
            yield from strings(child)
    elif isinstance(value, str):
        yield key(value)


def free(root):
    return shutil.disk_usage(root).free


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def frames_estimate(asset):
    seconds = max(1, float(asset.get("duration") or 0))
    # 20 Mbit/s aggregate encoded scratch, plus four 48 kHz stereo PCM buses.
    return 64 * MIB + round(seconds * (2_500_000 + 4 * 192_000))


def capacity(destination, estimate, reservations=0, reserve=DEFAULT["reserve_bytes"]):
    available = free(destination)
    required = estimate + reservations + reserve
    return {"required_bytes": required, "available_bytes": available, "estimate_bytes": estimate,
            "reserved_bytes": reservations, "shortfall_bytes": max(0, required - available)}


class Storage:
    def __init__(self, ws):
        self.ws = ws
        self.root = ws.root
        self.ledger = self.root / ".storage"

    def _ledger(self, create=False):
        info = self.root.lstat()
        if not local(info):
            raise ValueError("Workspace is a reparse point.")
        if create:
            self.ledger.mkdir(exist_ok=True)
        if self.ledger.exists() or self.ledger.is_symlink():
            entry = self.ledger.lstat()
            if not local(entry) or entry.st_dev != info.st_dev or not stat.S_ISDIR(entry.st_mode):
                raise ValueError("Storage ledger must be local.")
        return self.ledger

    def policy(self):
        self._ledger()
        custom = self.root / "storage-policy.json"
        value = load(bounded(self.root, custom.name)) if custom.exists() else {}
        config = DEFAULT | value
        config["retention_seconds"] = DEFAULT["retention_seconds"] | value.get("retention_seconds", {})
        for name in ("reserve_bytes", "batch_bytes", "batch_files", "max_regeneration_cost"):
            if type(config[name]) is not int or config[name] < 0:
                raise ValueError("Invalid storage policy " + name)
        if not 1 <= config["batch_files"] <= 500:
            raise ValueError("batch_files must be between 1 and 500.")
        for name in ("managed_roots", "protected_roots", "pins", "auto_types"):
            if not isinstance(config[name], list) or any(not isinstance(x, str) or not x for x in config[name]):
                raise ValueError("Invalid storage policy " + name)
        if not set(config["managed_roots"]) <= set(DEFAULT["managed_roots"]):
            raise ValueError("Managed roots must be owned by a supported THC producer.")
        if not set(config["auto_types"]) <= COST.keys() or any(
            type(config["retention_seconds"][kind]) is not int or config["retention_seconds"][kind] < 0
            for kind in COST
        ):
            raise ValueError("Invalid automatic cleanup or retention policy.")
        return config

    def active(self, *, include_interrupted=False, ignore_queued=None):
        selected = RESUMABLE if include_interrupted else ACTIVE
        data = self.ws.data
        return ([{"id": jid, "state": job["status"]} for jid, job in data["jobs"].items() if job["status"] in selected
                 and not (jid == ignore_queued and job["status"] == "Queued")]
                + [{"id": rid, "state": run["status"]} for rid, run in data.get("auto_runs", {}).items()
                   if run["status"] in selected])

    def record_failed(self, export_id, job_id, source):
        """Register only outputs the render worker owns and can regenerate."""
        folder = self.root / "failed" / export_id
        if not folder.is_dir():
            return
        source_path = Path(source["path"])
        for name in SCRATCH:
            path = folder / name
            if path.is_file():
                relative = path.relative_to(self.root).as_posix()
                self.ws.data.setdefault("storage_artifacts", {})[relative] = {
                    "kind": "scratch", "owner": "thc.failed-render", "job": job_id,
                    "created": time.time(), "state": "AVAILABLE",
                    "inputs": [{"path": str(source_path), "identity": fs_identity(source_path)}],
                }

    def register(self, name, kind, inputs, *, job=None, artifact_id=None):
        """Call from a trusted producer after closing an optional disposable derivative."""
        with self.ws.lock:
            target = bounded(self.root, name)
            relative = target.relative_to(self.root).as_posix()
            if kind not in {"cache", "proxy", "preview"} or not relative.startswith(f"disposable/{kind}/"):
                raise ValueError("The producer must use its dedicated disposable folder.")
            if not inputs or (job is not None and job not in self.ws.data["jobs"]):
                raise ValueError("Record the inputs and a valid job.")
            item = {"kind": kind, "owner": f"thc.{kind}", "job": job, "id": artifact_id,
                    "created": time.time(), "state": "AVAILABLE",
                    "inputs": [{"path": str(Path(path).resolve()), "identity": fs_identity(Path(path))}
                               for path in inputs]}
            self.ws.data.setdefault("storage_artifacts", {})[relative] = item
            self.ws.save()

    def touch(self, name):
        """Refresh retention before a producer reads a derivative it can regenerate."""
        with self.ws.lock:
            item = self.ws.data.get("storage_artifacts", {}).get(name)
            if not item or item["state"] != "AVAILABLE":
                return False
            item["last_used"] = time.time()
            self.ws.save()
            return True

    def artifacts(self):
        registered = {}
        for entry in self.ws.data["exports"]:
            eid = entry["id"]
            verified = entry.get("technical", {}).get("verified", {})
            expected = self.root / "exports" / eid
            if (re.fullmatch(r"[0-9a-f]{32}", eid) and key(entry.get("folder", "")) == key(expected)
                    and entry.get("verdict") in {"READY", "NEEDS_REVIEW"}
                    and verified.get("full_decode") and verified.get("sha256") == entry.get("sha256")
                    and entry.get("sha256")):
                for name in SCRATCH:
                    registered[f"exports/{eid}/{name}"] = {
                        "kind": "scratch", "owner": "thc.verified-render", "job": entry["job"],
                        "created": entry.get("created", 0), "export": eid, "sha256": entry["sha256"],
                        "state": "AVAILABLE", "inputs": [],
                    }
        for name, item in self.ws.data.get("storage_artifacts", {}).items():
            kind = item.get("kind")
            path = key(name)
            if (item.get("owner") == "thc.failed-render" and kind == "scratch"
                    and re.fullmatch(r"failed/[a-f0-9]{32}/(.+)", path)
                    and path.split("/", 2)[2] in SCRATCH):
                registered[name] = item
            elif (kind in {"cache", "proxy", "preview"} and item.get("owner") == f"thc.{kind}"
                  and path.startswith(f"disposable/{kind}/")):
                registered[name] = item
        return registered

    def references(self):
        # Actual project/evidence roots, not incidental mentions in diagnostics or utterances.
        ignore = {"storage_artifacts", "logs"}
        return set(strings({k: v for k, v in self.ws.data.items() if k not in ignore}))

    def protection(self, name, item, config, refs, active, *, master_checks=None):
        path = key(name)
        absolute = key(self.root / name)
        kind = item["kind"]
        job = self.ws.data["jobs"].get(item.get("job"))
        pins = {key(p) for p in config["pins"] + config["protected_roots"]}
        if item.get("pinned") or item.get("required_evidence") or any(
            path_match(path, p) or path_match(absolute, p) for p in pins
        ):
            return "PIN_OR_REQUIRED_EVIDENCE"
        prefix = path.split("/")[0]
        if prefix not in config["managed_roots"]:
            return "OUTSIDE_POLICY"
        if active or (job and job["status"] in RESUMABLE) or item.get("lease"):
            return "ACTIVE_OR_RESUMABLE_JOB"
        if item.get("job") and not job:
            return "UNKNOWN_JOB"
        if item.get("state") != "AVAILABLE":
            return item.get("state", "UNKNOWN_STATE")
        aliases = [path, absolute]
        if item.get("id"):
            aliases.append(key(item["id"]))
        if any(ref in refs for ref in aliases):
            return "REFERENCED"
        if kind == "preview" and any(ref.startswith(absolute.rsplit("/", 1)[0] + "/")
                                     for ref in refs):
            return "RELATED_PREVIEW_EVIDENCE"
        if COST[kind] > config["max_regeneration_cost"]:
            return "EXPENSIVE"
        if time.time() - item.get("last_used", item.get("created", time.time())) < config["retention_seconds"][kind]:
            return "RETENTION"
        if item.get("export"):
            try:
                master = bounded(self.root, f"exports/{item['export']}/edit.mp4")
                qc = load(bounded(self.root, f"exports/{item['export']}/qc.json"))
                relative = name.split("/", 2)[2]
                if qc.get("bundle", {}).get("edit.mp4") != item["sha256"]:
                    return "QC_BINDING_CHANGED"
                if relative in qc["bundle"] or key(relative) in strings(qc.get("dependencies", [])):
                    return "REQUIRED_QC_FILE"
                if master_checks is not None:
                    identity = fs_identity(master)
                    binding = (tuple(identity), item["sha256"])
                    if binding not in master_checks:
                        master_checks[binding] = sha(master) == item["sha256"] and fs_identity(master) == identity
                    if not master_checks[binding]:
                        return "MASTER_CHANGED"
            except (OSError, ValueError):
                return "MASTER_UNAVAILABLE"
        elif not item.get("inputs"):
            return "REGENERATION_INPUTS_UNKNOWN"
        for source in item.get("inputs", []):
            try:
                if fs_identity(Path(source["path"])) != source["identity"]:
                    return "SOURCE_CHANGED"
            except (OSError, ValueError):
                return "SOURCE_UNAVAILABLE"
        return None

    def _candidate(self, name, item, config, refs, active):
        closure = self.protection(name, item, config, refs, active)
        disposition = "EXPENSIVE_TO_RECREATE" if closure == "EXPENSIVE" else "PROTECTED"
        row = {"path": name, "kind": item["kind"], "owner": item["owner"], "job": item.get("job"),
               "export": item.get("export"), "dependencies": len(item.get("inputs", [])) + bool(item.get("export")),
               "retention_seconds": config["retention_seconds"][item["kind"]],
               "regeneration_cost": COST[item["kind"]], "lease": bool(active or item.get("lease")),
               "pinned": bool(item.get("pinned") or closure == "PIN_OR_REQUIRED_EVIDENCE"),
               "reason": closure, "class": disposition}
        try:
            target = bounded(self.root, name)
            info = target.stat()
            row["logical_bytes"] = info.st_size
            if closure:
                return row
            if os.name != "nt" or info.st_nlink != 1 or not info.st_ino:
                row["reason"] = "UNSUPPORTED_IDENTITY_OR_HARDLINK"
                return row
            with WindowsFile(target) as handle:
                if handle.identity[10] != 1:
                    raise ValueError("Hard link.")
                row.update(identity=handle.identity, allocated_bytes=handle.allocated,
                           reason="VERIFIED_REGENERABLE", **{"class": "SAFE_REGENERABLE"})
        except FileNotFoundError:
            return None
        except (OSError, ValueError):
            row.update(reason="IDENTITY_UNAVAILABLE", **{"class": "UNKNOWN"})
        return row

    def candidates(self, config, *, ignore_queued=None):
        refs = self.references()
        active = self.active(include_interrupted=True, ignore_queued=ignore_queued)
        artifacts = self.artifacts()
        rows = [self._candidate(name, item, config, refs, active) for name, item in artifacts.items()]
        return sorted((row for row in rows if row is not None),
                      key=lambda row: (row["regeneration_cost"], -row.get("logical_bytes", 0), row["path"]))

    def inventory(self, rows):
        registered = {key(row["path"]): row["class"] for row in rows}
        base = self.root.lstat().st_dev
        todo = [self.root]
        seen = set()
        groups = defaultdict(int)
        errors = 0
        while todo:
            folder = todo.pop()
            try:
                with os.scandir(folder) as scan:
                    for child in scan:
                        path = Path(child.path)
                        try:
                            info = path.lstat()
                            if not local(info) or info.st_dev != base:
                                continue
                            if stat.S_ISDIR(info.st_mode):
                                todo.append(path)
                            elif stat.S_ISREG(info.st_mode):
                                fid = (info.st_dev, info.st_ino)
                                if info.st_nlink > 1 and info.st_ino:
                                    if fid in seen:
                                        continue
                                    seen.add(fid)
                                name = path.relative_to(self.root)
                                group = name.parts[0].casefold()
                                category = ("EXPENSIVE_TO_RECREATE" if group in EXPENSIVE else
                                            "PROTECTED" if group in PROTECTED or group in {
                                                "workspace.json", "session.lock", "session.url", "storage-policy.json",
                                                "delivered-outputs.sqlite", "delivered-outputs.sqlite-wal",
                                                "delivered-outputs.sqlite-shm",
                                            } else "UNKNOWN")
                                groups[registered.get(key(name), category)] += info.st_size
                        except OSError:
                            errors += 1
            except OSError:
                errors += 1
        categories = ("SAFE_REGENERABLE", "PROTECTED", "EXPENSIVE_TO_RECREATE", "UNKNOWN")
        return {kind: groups[kind] for kind in categories}, errors

    def history(self):
        folder = self._ledger()
        output = []
        for path in sorted(folder.glob("*.result.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:20]:
            try:
                output.append(load(bounded(self.root, path.relative_to(self.root))))
            except (OSError, ValueError):
                continue
        return output

    def status(self, *, scan=False):
        config = self.policy()
        with self.ws.lock:
            roots = {self.root.anchor}
            if os.name == "nt":
                roots.update(p.anchor for asset in self.ws.data["assets"].values()
                             if re.fullmatch(r"[A-Za-z]:", (p := Path(asset.get("path", ""))).drive))
            drives = []
            for root in sorted(roots):
                try:
                    drives.append({"drive": root, **shutil.disk_usage(root)._asdict()})
                except OSError:
                    drives.append({"drive": root, "status": "UNAVAILABLE"})
            result = {"policy_version": POLICY_VERSION, "drives": drives,
                      "active_jobs": self.active(include_interrupted=True), "history": self.history()}
        if scan:
            with self.ws.lock:
                rows = self.candidates(config)
            result["logical_bytes"], result["scan_errors"] = self.inventory(rows)
            result["rows"] = rows[:500]
            result["candidate_count"] = len(rows)
        return result

    def plan(self, *, automatic=False, ignore_queued=None):
        with self.ws.lock:
            config = self.policy()
            rows = self.candidates(config, ignore_queued=ignore_queued)
            selected, excluded = [], []
            total = 0
            for row in rows:
                size = row.get("logical_bytes", 0)
                if (row["class"] == "SAFE_REGENERABLE" and (not automatic or row["kind"] in config["auto_types"])
                        and len(selected) < config["batch_files"] and total + size <= config["batch_bytes"]):
                    selected.append(row)
                    total += size
                else:
                    excluded.append({"path": row["path"], "reason": row["reason"]
                                     if row["class"] != "SAFE_REGENERABLE" else "BATCH_OR_AUTO_LIMIT"})
            pid = uuid4().hex
            result = {"id": pid, "workspace": str(self.root), "policy_version": POLICY_VERSION,
                      "policy": config, "planned_at": time.time(), "rows": selected,
                      "estimated_allocated_bytes": sum(row.get("allocated_bytes") or 0 for row in selected),
                      "logical_bytes": total, "excluded_count": len(excluded), "excluded": excluded[:500],
                      "active_jobs": self.active(include_interrupted=True),
                      "dependency_snapshot": hashlib.sha256(json.dumps(sorted(self.references())).encode()).hexdigest()}
            dump(self._ledger(create=True) / f"{pid}.plan.json", result)
            return result

    def _plan(self, pid):
        if not isinstance(pid, str) or not re.fullmatch(r"[0-9a-f]{32}", pid):
            raise ValueError("Invalid cleanup plan ID.")
        plan = load(bounded(self.root, f".storage/{pid}.plan.json"))
        if plan["workspace"] != str(self.root) or plan["policy_version"] != POLICY_VERSION:
            raise ValueError("Cleanup plan belongs to another workspace or policy.")
        return plan

    def _evicted(self, name):
        item = self.ws.data.get("storage_artifacts", {}).get(name)
        if item is not None and item.get("state") != "EVICTED":
            item["state"] = "EVICTED"
            try:
                self.ws.save()
            except BaseException:
                item["state"] = "AVAILABLE"
                raise

    def apply(self, pid, *, target=None, ignore_queued=None):
        with self.ws.lock:
            plan = self._plan(pid)
            if self._ledger().joinpath(f"{pid}.result.json").exists():
                return self.verify(pid) | {"replayed": True, "new_logical_deleted": 0}
            journal = self._ledger() / f"{pid}.journal.json"
            state = load(bounded(self.root, journal.relative_to(self.root))) if journal.exists() else {
                "before_free": free(self.root), "files": {},
            }
            config = self.policy()
            if plan["policy"] != config:
                raise ValueError("Storage policy changed. Preview a new plan.")
            artifacts = self.artifacts()
            refs = self.references()
            master_checks = {}
            for row in plan["rows"]:
                if target is not None and free(self.root) >= target:
                    break
                name = row["path"]
                old = state["files"].get(name, {})
                if old.get("status") in ("EVICTED", "MISSING_AFTER_INTENT"):
                    self._evicted(name)
                    continue
                try:
                    if self.policy() != config:
                        raise ValueError("Storage policy changed after plan.")
                    artifact = artifacts.get(name)
                    if artifact is None or artifact["owner"] != row["owner"]:
                        raise ValueError("Producer record changed.")
                    reason = self.protection(name, artifact, config, refs,
                                             self.active(include_interrupted=True, ignore_queued=ignore_queued),
                                             master_checks=master_checks)
                    if reason:
                        raise ValueError(reason)
                    path = bounded(self.root, name)
                    with WindowsFile(path, exclusive=True) as handle:
                        if handle.identity != row["identity"] or handle.identity[10] != 1:
                            raise ValueError("Candidate changed after plan.")
                        state["files"][name] = {"status": "INTENT"}
                        try:
                            dump(journal, state)
                        except OSError as exc:
                            raise RuntimeError("Cleanup stopped before deletion: ledger write failed.") from exc
                        handle.delete(row["identity"])
                except FileNotFoundError:
                    outcome = {"status": "MISSING_AFTER_INTENT" if old.get("status") == "INTENT" else "SKIPPED",
                               "reason": "File unavailable on recheck"}
                except (OSError, ValueError) as exc:
                    outcome = {"status": "SKIPPED", "reason": str(exc)[:260]}
                else:
                    outcome = {"status": "EVICTED", "logical_bytes": row["logical_bytes"]}
                state["files"][name] = outcome
                dump(journal, state)
                if outcome["status"] in {"EVICTED", "MISSING_AFTER_INTENT"}:
                    self._evicted(name)
            after = free(self.root)
            removed = sum(row.get("logical_bytes", 0) for row in state["files"].values())
            skipped = {name: row for name, row in state["files"].items() if row["status"] != "EVICTED"}
            remaining = len(plan["rows"]) - len(state["files"])
            result = {"id": pid, "status": "PARTIAL" if skipped or remaining else "DONE",
                      "before_free": state["before_free"], "after_free": after,
                      "filesystem_free_delta": after - state["before_free"],
                      "logical_deleted": removed, "estimated_allocated_bytes": plan["estimated_allocated_bytes"],
                      "skipped": skipped, "not_attempted": remaining,
                      "evicted": [name for name, row in state["files"].items() if row["status"] == "EVICTED"],
                      "finished_at": time.time()}
            dump(self._ledger() / f"{pid}.result.json", result)
            return result

    def verify(self, pid):
        self._plan(pid)
        result = load(bounded(self.root, f".storage/{pid}.result.json"))
        restored = [name for name in result["evicted"] if os.path.lexists(self.root / name)]
        return result | {"verified_absent": not restored, "present_again": restored}

    def admit_render(self, job_id, asset):
        config = self.policy()
        needed = frames_estimate(asset)
        reservations = sum(self.ws.storage_reservations.values())
        required = config["reserve_bytes"] + reservations + needed
        if free(self.root) < required and config["auto_types"] and not self.active(
            include_interrupted=True, ignore_queued=job_id
        ):
            plan = self.plan(automatic=True, ignore_queued=job_id)
            if plan["rows"]:
                self.apply(plan["id"], target=required, ignore_queued=job_id)
        return capacity(self.root, needed, reservations, config["reserve_bytes"])


def action(ws, name, body):
    storage = Storage(ws)
    if name in ("status", "scan"):
        return storage.status(scan=name == "scan")
    with ws.lock:
        if name == "plan":
            return storage.plan()
        if name == "apply":
            return storage.apply(body.get("plan"))
        if name == "verify":
            return storage.verify(body.get("plan"))
        if name == "history":
            return {"history": storage.history()}
    raise ValueError("Unknown storage action.")


def run(argv):
    import argparse
    from headless_cli import workspace
    from workspace_session import Session, BusyWorkspace, remote
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for name in ("status", "scan", "plan", "apply", "history", "verify"):
        command = sub.add_parser(name)
        command.add_argument("--workspace")
        if name in ("apply", "verify"):
            command.add_argument("--plan", required=True)
        if name == "plan":
            command.add_argument("--safe-only", action="store_true")
    args = parser.parse_args(argv)
    root = workspace(args.workspace)
    body = vars(args).copy()
    try:
        try:
            with Session(root) as ws:
                result = action(ws, args.action, body)
        except BusyWorkspace:
            result = remote(root, "storage", body)
    except (OSError, ValueError, RuntimeError) as exc:
        result = {"status": "ERROR", "error": str(exc)}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 2 if result.get("status") in ("ERROR", "PARTIAL") else 0
