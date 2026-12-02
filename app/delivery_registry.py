"""Index a documented handoff against immutable media already admitted to a THC workspace."""
import argparse
import csv
from contextlib import closing
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import sys
from urllib.parse import urlsplit


def signature(root):
    parts = []
    for name in ("workspace.json","delivered-outputs.sqlite"):
        try:
            st = (Path(root)/name).stat()
            parts.append([st.st_mtime_ns,st.st_size])
        except FileNotFoundError:
            parts.append(None)
    # The timestamp can exceed JavaScript integer precision.
    return hashlib.sha256(repr(parts).encode()).hexdigest()[:24]


def indexed(root, data):
    file = Path(root)/"delivered-outputs.sqlite"
    if not file.is_file():
        return []
    with closing(sqlite3.connect(file.resolve().as_uri()+"?mode=ro",uri=True,timeout=3)) as db:
        db.row_factory = sqlite3.Row
        rows = db.execute("SELECT * FROM delivered ORDER BY created DESC, rowid DESC").fetchall()
    native = {r.get("sha256") for r in data.get("exports",[])}
    seen = set()
    output = []
    for row in rows:
        asset = data.get("assets",{}).get(row["asset"],{})
        job = data.get("jobs",{}).get(row["asset"],{})
        profile = "9:16" if asset.get("height",0)>asset.get("width",0) else "16:9"
        group = (row["series"],row["episode"],profile)
        if group in seen or asset.get("source_sha256") != row["sha"] or job.get("archived"):
            continue
        seen.add(group)
        if row["sha"] in native:
            continue
        native.add(row["sha"])
        output.append({"asset":row["asset"],"sha256":row["sha"],"title":row["title"],"episode":row["episode"],
                       "series":row["series"],"project":job.get("collection") or "",
                       "profile":profile})
    return output


def scan(root,manifest,series,write=False):
    root = Path(root).resolve()
    data = json.loads((root/"workspace.json").read_text(encoding="utf-8-sig"))
    if not series.strip():
        raise ValueError("Supply a series name to identify versions across handoffs.")
    accepted,skipped = [],[]
    with Path(manifest).open(encoding="utf-8-sig",newline="") as f:
        reader = csv.DictReader(f)
        for number,row in enumerate(reader,2):
            try:
                url = urlsplit(row.get("thc_url") or row.get("url") or "")
                match = re.fullmatch(r"/assets/([a-f0-9]{32})/media",url.path)
                if url.hostname not in {"localhost","127.0.0.1","::1"} or not match:
                    raise ValueError("No registered local THC media URL")
                aid = match[1]
                asset = data["assets"].get(aid,{})
                expected = (row.get("sha256") or "").strip().lower()
                if not re.fullmatch("[0-9a-f]{64}",expected) or expected != asset.get("source_sha256"):
                    raise ValueError("Manifest and THC asset lack a matching SHA-256")
                file = Path(asset["path"]).resolve(strict=True)
                if not file.is_relative_to(root) or file.suffix.lower() != ".mp4":
                    raise ValueError("Registered MP4 lies outside this THC workspace")
                with file.open("rb") as source:
                    if hashlib.file_digest(source,"sha256").hexdigest()!=expected:
                        raise ValueError("Registered MP4 bytes have changed")
                episode = (row.get("episode") or "").strip()
                numbered = re.fullmatch(r"(\d{1,3})(?:\s*/\s*\d{1,3})?",episode)
                if numbered:
                    episode = f"{int(numbered[1]):02d}"
                title = (row.get("title") or asset["name"]).strip()
                if not episode or len(episode)>100 or not title or len(title)>400:
                    raise ValueError("Missing episode or title")
                accepted.append((aid,expected,series,episode,title,str(asset.get("created") or "")))
            except (ValueError,OSError,KeyError) as error:
                skipped.append({"row":number,"reason":str(error)})
    if write and accepted:
        with closing(sqlite3.connect(root/"delivered-outputs.sqlite",timeout=15)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS delivered(asset TEXT,sha TEXT,series TEXT,episode TEXT,title TEXT,created TEXT,PRIMARY KEY(series,episode,sha))")
            db.executemany("INSERT INTO delivered VALUES(?,?,?,?,?,?) ON CONFLICT(series,episode,sha) DO UPDATE SET asset=excluded.asset,title=excluded.title,created=excluded.created",accepted)
    return {"matched":len(accepted),"skipped":skipped,"indexed":len(indexed(root,data)),"applied":write}


def run(argv):
    p=argparse.ArgumentParser(prog="thc sync-outputs")
    p.add_argument("--workspace",type=Path,required=True)
    p.add_argument("--manifest",type=Path,required=True)
    p.add_argument("--series",required=True)
    p.add_argument("--apply",action="store_true",help="Index validated receipts. The default is a read-only audit.")
    a=p.parse_args(argv)
    try:
        result=scan(a.workspace,a.manifest,a.series,a.apply)
        print(json.dumps(result,ensure_ascii=False,indent=2))
        return 0 if not result["skipped"] else 2
    except (ValueError,OSError,sqlite3.Error) as exc:
        print(str(exc),file=sys.stderr)
        return 2
