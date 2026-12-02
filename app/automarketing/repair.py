"""Correct one channel from an immutable release and reuse its rendered media."""
import json
import os
import shutil
import tempfile
from pathlib import Path

from .autocheck import feedback, latest
from .production import render_lock, validate_package
from .store import atomic_json, digest, json_text, utc


def revise_copy(store,cid,rid,destination,caption,*,repair_evidence=None):
    if not isinstance(caption,str) or not caption.strip() or len(caption)>6000:
        raise ValueError("Provide the corrected channel caption.")
    old=store.release(cid,rid)
    folder=store.folder(cid,rid)
    manifest=validate_package(folder,old)
    decision=latest(store,cid,rid) or {}
    failures=decision.get("feedback",[])
    if (decision.get("destinations",{}).get(destination,{}).get("decision")!="REWORK"
            or not failures or any("destination" not in f for f in failures)
            or not any(f.get("destination")==destination and f["team"]=="AutoContent" for f in failures)):
        raise ValueError("This repair requires an open channel-copy issue. Shared failures need a new master.")
    spec=json.loads(old["spec"])
    platform=destination.partition(":")[0]
    spec.update(repair_of=rid,destinations=[destination],post_copy={platform:caption.strip()})
    version="c-"+digest(spec)[:16]
    target=store.folder(cid,version)
    with render_lock(target):
        known=store.db.execute("SELECT * FROM release WHERE campaign=? AND id=?",(cid,version)).fetchone()
        if known:
            validate_package(target,known)
            return version
        if not any(f.get("destination")==destination for f in feedback(store,cid,"AutoContent",rid)):
            raise ValueError("This channel already has a checked repair.")
        with tempfile.TemporaryDirectory(dir=target) as scratch:
            stage=Path(scratch)
            files=dict(manifest["files"])
            if spec.get("layout")=="source-card-v1":
                from .publications import render_card
                render_card(spec,stage)
            for name,sha in files.items():
                if spec.get("layout")=="source-card-v1" and name==spec["image_name"]:
                    continue
                if name in {"storyboard.json","post-copy.json","post.txt"}:
                    continue
                try:
                    os.link(folder/name,stage/name)
                except OSError:
                    shutil.copyfile(folder/name,stage/name)
            atomic_json(stage/"storyboard.json",spec)
            atomic_json(stage/"post-copy.json",spec["post_copy"])
            if "post.txt" in files:
                (stage/"post.txt").write_bytes(caption.strip().encode())
            from engine import media
            for name in files:
                value=media.sha(stage/name)
                designed=spec.get("layout")=="source-card-v1" and name==spec["image_name"]
                if not designed and name not in {"storyboard.json","post-copy.json","post.txt"} and value != files[name]:
                    raise ValueError("Source media changed during repair.")
                files[name]=value
                (stage/name).replace(target/name)
            updated={**manifest,"version":version,"files":files}
            if spec.get("format")=="image":
                updated["artifact_sha256"]=files[spec["image_name"]]
            elif spec.get("format")=="text":
                updated["artifact_sha256"]=files["post.txt"]
            sha=updated.get("artifact_sha256",updated.get("video_sha256"))
            atomic_json(target/"package.json",updated)
        with store.tx():
            store.db.execute("INSERT INTO release VALUES(?,?,?,?,?,?,?,?)",
                (cid,version,old["creative"],json_text(spec),"NEEDS_REVIEW",sha,digest(updated),utc()))
            store.event(cid,"copy.revised",{"release":version,"parent":rid,"destination":destination})
            if repair_evidence:
                if store.held_version(cid, rid):
                    raise ValueError("The requested version is on hold.")
                store.event(cid, "team.auto_repaired", {**repair_evidence, "version": version, "parent": rid})
    return version
