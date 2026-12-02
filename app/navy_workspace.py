"""Bind a Navy preview to a standard THC Outputs workspace by content hash."""
import math
import sqlite3
from contextlib import closing
from pathlib import Path

from delivery_registry import admit, media_path
from navy_plan import digest, read
from navy_review import inspect_artifact


def attach(workspace, folder, episode):
    qc=inspect_artifact(folder)
    timeline=read(folder/"timeline.json")
    if (digest(timeline)!=qc.get("timeline_hash") or timeline["plan_hash"]!=qc["plan_hash"] or timeline["frames"]!=qc["frames"]
            or timeline["style_lock"]!=qc["style_hash"] or read(folder/"plan.json")["episode"]!=episode):
        raise ValueError("TIMELINE_ARTIFACT_MISMATCH")
    from finance_v6 import ID, LOCK
    series = ID if timeline["style_lock"] == LOCK else "QTC Navy Editorial"
    receipt=admit(workspace,folder/"edit.mp4",qc["sha256"],series,episode,episode,True)
    with closing(sqlite3.connect(workspace/"delivered-outputs.sqlite")) as db,db:
        db.execute("CREATE TABLE IF NOT EXISTS navy_binding(sha TEXT,series TEXT,episode TEXT,plan TEXT,"
                   "PRIMARY KEY(sha,series,episode))")
        db.execute("INSERT OR REPLACE INTO navy_binding VALUES(?,?,?,?)",
                   (qc["sha256"],receipt["series"],receipt["episode"],qc["plan_hash"]))
        db.execute("CREATE TABLE IF NOT EXISTS navy_scene(sha TEXT,plan TEXT,span TEXT,a INTEGER,b INTEGER,"
                   "PRIMARY KEY(sha,plan,a))")
        for s in timeline["scenes"]:
            db.execute("INSERT OR IGNORE INTO navy_scene VALUES(?,?,?,?,?)",
                       (qc["sha256"],qc["plan_hash"],s["span"],*s["output_frames"]))
    return receipt


def notes(workspace, sha, plan):
    file=workspace/"delivered-outputs.sqlite"
    if not file.exists():
        return []
    with closing(sqlite3.connect(file.resolve().as_uri()+"?mode=ro",uri=True)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='navy_note'").fetchone():
            return []
        db.row_factory=sqlite3.Row
        return [dict(r) for r in db.execute("SELECT sha,plan,frame,span,note FROM navy_note "
                "WHERE sha=? AND plan=? ORDER BY frame,rowid",(sha,plan))]


def feedback(ws, body):
    sha,plan=body["sha256"],body["plan_hash"]
    seconds,note=body["seconds"],body["note"]
    if (type(seconds) not in (int,float) or not math.isfinite(seconds) or seconds<0 or
            not isinstance(note,str) or not 0<len(note.strip())<=2000):
        raise ValueError("INVALID_TIMECODE_OR_NOTE")
    media_path(ws.root,sha,ws.evaluation_access)
    frame=math.floor(seconds*30+1e-7)
    with closing(sqlite3.connect(ws.root/"delivered-outputs.sqlite")) as db,db:
        row=db.execute("SELECT span FROM navy_scene WHERE sha=? AND plan=? AND a<=? AND b>?",
                       (sha,plan,frame,frame)).fetchone()
        if not row:
            raise ValueError("TIMECODE_OR_PLAN_OUTSIDE_ARTIFACT")
        db.execute("CREATE TABLE IF NOT EXISTS navy_note(id TEXT PRIMARY KEY,sha TEXT,plan TEXT,"
                   "frame INTEGER,span TEXT,note TEXT)")
        key=digest([sha,plan,frame,note.strip()])
        db.execute("INSERT OR IGNORE INTO navy_note VALUES(?,?,?,?,?,?)",(key,sha,plan,frame,row[0],note.strip()))
    return dict(id=key,frame=frame,span=row[0],sha256=sha)

def register_pair(workspace, baseline, candidate, at):
    from navy_iteration import compare
    from evaluation_access import Access
    report = compare(baseline, candidate)
    cuts = [report["baseline"], report["candidate"]]
    if not math.isfinite(at) or not 0 <= at < read(candidate/"qc.json")["duration_seconds"]:
        raise ValueError("INVALID_COMPARISON_TIMECODE")
    access = Access(workspace)
    for cut in cuts:
        media_path(workspace,cut["sha256"],access)
    key = digest([report["pack"], report["episode"], cuts, at])
    import json
    with closing(sqlite3.connect(workspace/"delivered-outputs.sqlite")) as db, db:
        for cut in cuts:
            if not db.execute("SELECT 1 FROM navy_binding WHERE sha=? AND series=? AND episode=?",
                              (cut["sha256"],"QTC Navy Editorial",report["episode"])).fetchone():
                raise ValueError("UNBOUND_COMPARISON_CUT")
        db.execute("CREATE TABLE IF NOT EXISTS navy_pair(id TEXT PRIMARY KEY,episode TEXT,payload TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS navy_style_choice(pack TEXT PRIMARY KEY,pair TEXT,sha TEXT,version TEXT)")
        payload = dict(id=key,at=at,pack=report["pack"],cuts=cuts)
        db.execute("INSERT OR IGNORE INTO navy_pair VALUES(?,?,?)",(key,report["episode"],json.dumps(payload)))
    return payload


def choose_style(ws, body):
    import json
    from navy_components import VERSIONS
    from navy_plan import style
    with closing(sqlite3.connect(ws.root/"delivered-outputs.sqlite")) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT payload FROM navy_pair WHERE id=?",(body["pair"],)).fetchone()
        if not row:
            raise ValueError("UNKNOWN_COMPARISON")
        pair = json.loads(row[0])
        selected = next((c for c in pair["cuts"] if c["sha256"]==body["sha256"]),None)
        if not selected:
            raise ValueError("WRONG_COMPARISON_CUT")
        media_path(ws.root,selected["sha256"],ws.evaluation_access)
        style(VERSIONS[selected["version"]])
        db.execute("INSERT OR REPLACE INTO navy_style_choice VALUES(?,?,?,?)",
                   (pair["pack"],pair["id"],selected["sha256"],selected["version"]))
    return selected
