"""Plan and recover the exact source-file changes in an AutoPost integration rollout."""
from base64 import b64decode, b64encode
from hashlib import sha256
from pathlib import Path
import re

from .install_companion import pending_changes, replace_file
from .production import render_lock
from .store import atomic_json, digest, load_json


FILES = ("autocontent.mjs", "automarketing-gate.mjs", "automarketing-grader.json", "posting-calendar.mjs")


def current_bytes(path):
    if path.is_symlink() or path.resolve() != path:
        raise ValueError(f"The rollout path must be a local file: {path}")
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def identity(data):
    return sha256(data).hexdigest() if data is not None else None


def plan(root):
    src = root / "src"
    originals = {name: current_bytes(src / name) for name in FILES}
    proposed = pending_changes(root)
    if any(current_bytes(src / name) != original for name, original in originals.items()):
        raise ValueError("Companion files changed while building the rollout plan. Run the plan again.")
    if any(path.parent != src or path.name not in originals for path in proposed):
        raise ValueError("The installer requested a file outside its source allowlist.")
    changes = {name: (originals[name], proposed[src / name]) for name in FILES if src / name in proposed}
    manifest = {
        "schema": 1,
        "companion": str(root),
        "changes": {name: {"before": identity(before), "after": identity(after)}
                    for name, (before, after) in changes.items()},
    }
    return manifest, changes


def encoded(changes):
    return {name: [b64encode(item).decode("ascii") if item is not None else None for item in pair]
            for name, pair in changes.items()}


def read_backup(receipt, root, plan_id):
    saved = load_json(receipt)
    manifest = saved["manifest"]
    if manifest["schema"] != 1 or manifest["companion"] != str(root) or digest(manifest) != plan_id:
        raise ValueError("The rollout backup belongs to a different plan or companion.")
    changes = {}
    if saved["bytes"].keys() != manifest["changes"].keys() or not set(saved["bytes"]) <= set(FILES):
        raise ValueError("Unexpected files in the rollout backup.")
    for name, (old, new) in saved["bytes"].items():
        before = b64decode(old, validate=True) if old is not None else None
        after = b64decode(new, validate=True)
        if manifest["changes"][name] != {"before": identity(before), "after": identity(after)}:
            raise ValueError(f"The rollout backup failed its hash check: {name}")
        changes[name] = (before, after)
    return manifest, changes


def apply_changes(src, changes, *, restore):
    desired_index = 0 if restore else 1
    names = reversed(FILES) if restore else iter(FILES)
    states = {}
    for name, pair in changes.items():
        current = current_bytes(src / name)
        if current not in pair:
            raise ValueError(f"Local changes detected in {name}. The rollout stopped without overwriting them.")
        states[name] = current
    touched = []
    for name in names:
        if name not in changes:
            continue
        path = src / name
        if current_bytes(path) != states[name]:
            raise ValueError(f"{name} changed during rollout. Inspect the companion and use the same plan to resume.")
        desired = changes[name][desired_index]
        if states[name] == desired:
            continue
        if desired is None:
            path.unlink()
        else:
            replace_file(path, desired)
        if current_bytes(path) != desired:
            raise ValueError(f"{name} did not match the rollout bytes after writing.")
        touched.append(name)
    return touched


def run(workspace, companion, *, apply=None, restore=None):
    root = Path(companion).resolve(strict=True)
    if apply is None and restore is None:
        manifest, changes = plan(root)
        return {**manifest, "plan_sha256": digest(manifest), "status": "PLANNED" if changes else "CURRENT"}

    plan_id = apply if apply is not None else restore
    if not re.fullmatch(r"[a-f0-9]{64}", plan_id):
        raise ValueError("Use the exact plan_sha256 from the rollout plan.")
    state = Path(workspace).resolve()
    if state.is_relative_to(root):
        raise ValueError("Keep rollout backups outside the companion checkout.")
    backup_dir = state / "companion-rollouts"
    receipt = backup_dir / f"{plan_id}.json"
    if receipt.resolve() != receipt:
        raise ValueError("Choose a rollout backup path without a symlink or junction.")
    lock = root / ".amos-rollout"
    if lock.resolve() != lock or (lock / "render.lock").resolve() != lock / "render.lock":
        raise ValueError("Choose a local companion with a regular rollout lock.")
    with render_lock(lock):
        if receipt.is_file():
            manifest, changes = read_backup(receipt, root, plan_id)
        elif restore is not None:
            raise ValueError("The selected rollout backup is missing.")
        else:
            manifest, changes = plan(root)
            if digest(manifest) != plan_id:
                raise ValueError("Companion files or the installer changed. Run a fresh rollout plan.")
            if changes:
                atomic_json(receipt, {"manifest": manifest, "bytes": encoded(changes)})
        touched = apply_changes(root / "src", changes, restore=restore is not None)
    return {**manifest, "plan_sha256": plan_id, "changed_files": touched,
            "status": ("RESTORED" if restore is not None else "APPLIED") if changes else "CURRENT",
            "backup": str(receipt) if changes else None}
