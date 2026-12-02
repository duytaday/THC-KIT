"""Local exact-artifact reviews and stable one-scene revision records."""
import json
import os
import shutil
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

from engine import media
from navy_plan import compile_plan, digest, read
from review_attestation import validate


def current_plan(project):
    db_file = project/"revisions.sqlite"
    if db_file.exists():
        with closing(sqlite3.connect(db_file.as_uri()+"?mode=ro",uri=True)) as db:
            row=db.execute("SELECT plan FROM revisions ORDER BY rev DESC LIMIT 1").fetchone()
        if row:
            return json.loads(row[0])
    return read(project/"plan.json")


def revise(project, packet, expected, scene, patch, feedback):
    if not feedback.strip() or len(feedback)>2000:
        raise ValueError("FEEDBACK_REQUIRED")
    request_key=digest([digest(packet),expected,scene,patch,feedback])
    with closing(sqlite3.connect(project/"revisions.sqlite",timeout=10)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS revisions(rev INTEGER PRIMARY KEY, req TEXT UNIQUE, plan TEXT, feedback TEXT)")
        db.execute("BEGIN IMMEDIATE")
        prior=db.execute("SELECT rev FROM revisions WHERE req=?",(request_key,)).fetchone()
        if prior:
            return {"revision":prior[0],"reused":True}
        head=db.execute("SELECT rev,plan FROM revisions ORDER BY rev DESC LIMIT 1").fetchone()
        rev,plan=(head[0],json.loads(head[1])) if head else (0,read(project/"plan.json"))
        if rev!=expected:
            raise ValueError(f"REVISION_CONFLICT expected={expected} current={rev}")
        if patch.get("span")!=scene or scene not in packet["order"]:
            raise ValueError("SCENE_TARGET_CHANGED")
        plan["scenes"][packet["order"].index(scene)]=patch
        timeline=compile_plan(packet,plan)
        db.execute("INSERT INTO revisions VALUES(?,?,?,?)",(rev+1,request_key,json.dumps(plan),feedback))
        return {"revision":rev+1,"plan_hash":timeline["plan_hash"],"reused":False}


def inspect_artifact(folder):
    qc=read(folder/"qc.json")
    if qc["sha256"]!=media.sha(folder/"edit.mp4") or digest(read(folder/"plan.json"))!=qc["plan_hash"]:
        raise ValueError("STALE_ARTIFACT_OR_PLAN")
    if "timeline_hash" in qc and digest(read(folder/"timeline.json"))!=qc["timeline_hash"]:
        raise ValueError("STALE_TIMELINE")
    return qc


def before_ready(folder,body):
    qc=inspect_artifact(folder)
    validate(folder,body)
    from finance_v6 import LOCK
    if qc.get("style_hash")==LOCK:
        scores=body.get("editorial_scores",{})
        dims=("content","clarity","layout","motion","broll_camera","audio")
        if any(type(scores.get(k)) is not int or not 4<=scores[k]<=5 for k in dims) or body.get("critical_failures")!=[]:
            raise ValueError("EDITORIAL_REVIEW_REQUIRED")
    if qc.get("release")=="BLOCKED" or qc.get("blockers") or not qc.get("checks") or not all(x is True for x in qc["checks"].values()):
        raise ValueError("HARD_GATES_PENDING")
    return qc


def review(folder, body):
    qc=inspect_artifact(folder)
    if body.get("sha256")!=qc["sha256"]:
        raise ValueError("STALE_REVIEW")
    decision=body.get("verdict")
    if decision=="READY":
        before_ready(folder,body)
    elif decision!="REVISE" or not body.get("feedback","").strip() or not body.get("reviewer","").strip():
        raise ValueError("REVIEW_REQUIRES_DECISION_AND_FEEDBACK")
    with (folder/"review.json").open("x",encoding="utf8") as file:
        json.dump(body,file,ensure_ascii=False,indent=2)
    return {"sha256":qc["sha256"],"decision":decision}


def release(folder, destination):
    qc=before_ready(folder,read(folder/"review.json"))
    destination.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as stage:
        copy=Path(stage)/"release.mp4"
        shutil.copyfile(folder/"edit.mp4",copy)
        if media.sha(copy)!=qc["sha256"]:
            raise ValueError("RELEASE_BYTES_CHANGED")
        # Atomic, no overwrite. File lives on the destination volume.
        if os.name=="nt":
            copy.rename(destination)  # Windows refuses to replace an existing file.
        else:
            os.link(copy,destination)
    return {"sha256":qc["sha256"],"file":str(destination.resolve())}
