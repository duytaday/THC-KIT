"""Index finished media in Outputs without creating a recording or render job."""
import argparse
import csv
from contextlib import closing
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re
import shutil
import sqlite3
import sys
import subprocess
import tempfile
import time
from urllib.parse import urlsplit


def _workspace(root):
    return json.loads((root / "workspace.json").read_text(encoding="utf-8-sig"))


def _database(root):
    return root / "delivered-outputs.sqlite"


def _labels(series, episode, title):
    series, episode, title = series.strip(), episode.strip(), title.strip()
    if not series:
        raise ValueError("Supply a series name to identify versions across handoffs.")
    numbered = re.fullmatch(r"(\d{1,3})(?:\s*/\s*\d{1,3})?", episode)
    if numbered:
        episode = f"{int(numbered[1]):02d}"
    if not episode or len(episode) > 100 or not title or len(title) > 400:
        raise ValueError("Missing or invalid episode or title")
    return series, episode, title


def _schema(db):
    db.execute(
        "CREATE TABLE IF NOT EXISTS delivered(asset TEXT,sha TEXT,series TEXT,episode TEXT,title TEXT,"
        "created TEXT,PRIMARY KEY(series,episode,sha))"
    )


def _managed_path(root, sha):
    if not re.fullmatch("[a-f0-9]{64}", sha):
        raise ValueError("Invalid delivery SHA-256")
    path = root / "delivered-media" / (sha + ".mp4")
    if path.resolve() != path:
        raise ValueError("Delivery path redirected outside the managed location")
    return path


@lru_cache(maxsize=256)
def _digest(path, fingerprint):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def _verified(path, sha):
    try:
        st = path.stat()
        fingerprint = (st.st_size, st.st_mtime_ns, st.st_ctime_ns, st.st_dev, st.st_ino)
        return path.is_file() and _digest(path, fingerprint) == sha
    except OSError:
        return False


def _has_table(db, name):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone()


def media_path(root, sha, access):
    root = Path(root).resolve()
    path = _managed_path(root, sha)
    file = _database(root)
    if not file.is_file():
        raise FileNotFoundError("Delivery is not indexed")
    with closing(sqlite3.connect(file.as_uri() + "?mode=ro", uri=True, timeout=3)) as db:
        if not _has_table(db, "delivered") or not db.execute(
            "SELECT 1 FROM delivered WHERE sha=? AND asset=''", (sha,)
        ).fetchone():
            raise FileNotFoundError("Delivery is not indexed")
    if not _verified(path, sha):
        raise FileNotFoundError("Delivered MP4 is missing or has changed")
    access.asset({"path": str(path)})
    return path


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


def indexed(root, data, access=None):
    root = Path(root).resolve()
    file = _database(root)
    if not file.is_file():
        return []
    with closing(sqlite3.connect(file.resolve().as_uri()+"?mode=ro",uri=True,timeout=3)) as db:
        db.row_factory = sqlite3.Row
        if not _has_table(db, "delivered"):
            return []
        rows = db.execute("SELECT * FROM delivered ORDER BY created DESC, rowid DESC").fetchall()
        approved_edits = (set(db.execute("SELECT series, episode, sha FROM delivery_edit_approval").fetchall())
                          if _has_table(db, "delivery_edit_approval") else set())
        approved_edits = {tuple(key) for key in approved_edits}
        navy_plans = ({(r["sha"],r["series"],r["episode"]):r["plan"] for r in db.execute("SELECT * FROM navy_binding")}
                      if _has_table(db,"navy_binding") else {})
        pairs = {}
        if _has_table(db,"navy_pair"):
            for entry in db.execute("SELECT p.episode,p.payload,c.sha FROM navy_pair p LEFT JOIN navy_style_choice c ON c.pair=p.id ORDER BY p.rowid"):
                pair = json.loads(entry["payload"])
                if all((not access or not access.active or c["sha256"] in access.allowed) and
                       _verified(_managed_path(root,c["sha256"]),c["sha256"]) for c in pair["cuts"]):
                    pairs.setdefault(entry["episode"],[]).append({**pair,"choice":entry["sha"]})
        dimensions = (
            {r["sha"]: r for r in db.execute("SELECT sha, width, height FROM delivered_video")}
            if _has_table(db, "delivered_video") else {}
        )
    native = {r.get("sha256") for r in data.get("exports",[])}
    seen = set()
    output = []
    for row in rows:
        aid, sha = row["asset"], row["sha"]
        job = data.get("jobs", {}).get(aid, {})
        if aid:
            asset = data.get("assets", {}).get(aid, {})
            if asset.get("source_sha256") != sha or job.get("archived"):
                continue
            profile = "9:16" if asset.get("height", 0) > asset.get("width", 0) else "16:9"
            url = "/assets/" + aid + "/media"
        else:
            video = dimensions.get(sha)
            if not video or (access and access.active and sha not in access.allowed):
                continue
            try:
                if not _verified(_managed_path(root, sha), sha):
                    continue
            except (OSError, ValueError):
                continue
            profile = "9:16" if video["height"] > video["width"] else "16:9"
            url = "/delivered-media/" + sha + ".mp4"
        group = (row["series"],row["episode"],profile)
        if group in seen:
            continue
        seen.add(group)
        if row["sha"] in native:
            continue
        native.add(row["sha"])
        output.append({"asset":aid,"media_url":url,"sha256":sha,"title":row["title"],"episode":row["episode"],
                       "series":row["series"],"project":job.get("collection") or "",
                       "profile":profile,"verdict":"APPROVED_EDIT" if (row["series"], row["episode"], sha) in approved_edits else "NEEDS_REVIEW"})
        if not aid and (_managed_path(Path(root),sha).with_suffix('.qualification')/'comparison.json').is_file():
            output[-1]['reference_comparison']='/delivered-reference/'+sha+'.mp4'
        if (key := (sha,row["series"],row["episode"])) in navy_plans:
            output[-1]["navy_plan_hash"] = navy_plans[key]
            output[-1]["navy_pairs"] = pairs.get(row["episode"],[])
    return output


def _series_review(root,series,episode=None):
    policy=Path(root)/'reference-qualification.json'
    if not policy.is_file():return None
    rules=json.loads(policy.read_text(encoding='utf-8-sig'))
    return rules.get('required_episodes',{}).get(series,{}).get(episode) or rules.get('required_series',{}).get(series)


def scan(root,manifest,series,write=False):
    root = Path(root).resolve()
    data = _workspace(root)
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
                labels = _labels(series, row.get("episode") or "", row.get("title") or asset["name"])
                from automarketing.reference_admission import verify_review,requires_review
                if requires_review(file,[],{'reference_profile':_series_review(root,series,labels[1])}):verify_review(file)
                accepted.append((aid,expected,*labels,str(asset.get("created") or "")))
            except (ValueError,OSError,KeyError) as error:
                skipped.append({"row":number,"reason":str(error)})
    if write and accepted:
        with closing(sqlite3.connect(_database(root),timeout=15)) as db, db:
            _schema(db)
            db.executemany("INSERT INTO delivered VALUES(?,?,?,?,?,?) ON CONFLICT(series,episode,sha) "
                           "DO UPDATE SET asset=excluded.asset,title=excluded.title,created=excluded.created "
                           "WHERE delivered.asset<>''",accepted)
    return {"matched":len(accepted),"skipped":skipped,"indexed":len(indexed(root,data)),"applied":write}


def admit(root, video, sha, series, episode, title, write=False):
    from engine import media
    from evaluation_access import Access
    from workspace import configure_tools

    root = Path(root).resolve()
    data = _workspace(root)
    source = Path(video).resolve(strict=True)
    sha = sha.strip().lower()
    labels = _labels(series, episode, title)
    target = _managed_path(root, sha)
    if source.suffix.lower() != ".mp4" or media.sha(source) != sha:
        raise ValueError("Expected SHA-256 does not match an MP4 input")
    access = Access(root)
    if access.active:
        access.unchanged()
        if sha not in access.allowed:
            raise PermissionError("Media is outside the predeclared development import set")
    if not configure_tools(root):
        raise ValueError("Install FFmpeg and FFprobe before checking the delivery.")
    tracks = media.probe(source)
    from automarketing.reference_admission import requires_review, verify_review
    mandatory=_series_review(root,series,labels[1])
    gated=requires_review(source,tracks,{'reference_profile':mandatory})
    if gated:verify_review(source)
    picture = next((s for s in tracks if s["codec_type"] == "video"
                    and not s.get("disposition", {}).get("attached_pic")), None)
    if not picture or not any(s["codec_type"] == "audio" for s in tracks):
        raise ValueError("A finished talking-head MP4 needs both video and audio tracks.")
    width, height = picture.get("width", 0), picture.get("height", 0)
    if not width or not height:
        raise ValueError("The video frame size is unavailable.")
    seconds = media.duration(picture)
    result = dict(sha256=sha, series=labels[0], episode=labels[1], title=labels[2],
                  width=width, height=height, seconds=seconds, verdict="NEEDS_REVIEW", applied=write)
    if not write:
        return {**result, "status": "VALIDATED"}

    with closing(sqlite3.connect(_database(root), timeout=30)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        _schema(db)
        db.execute("CREATE TABLE IF NOT EXISTS delivered_video(sha TEXT PRIMARY KEY,width INTEGER,height INTEGER)")
        target.parent.mkdir(exist_ok=True)
        if not _verified(target, sha):
            if target.exists():
                raise ValueError("Managed delivery has changed. Inspect it before resyncing.")
            with tempfile.TemporaryDirectory(dir=target.parent) as staging:
                staged = Path(staging) / target.name
                shutil.copyfile(source, staged)
                if media.sha(staged) != sha:
                    raise ValueError("Input changed while copying. Retry with the matching MP4.")
                staged.rename(target)
        if gated:
            from automarketing.reference_admission import archive_evidence
            archive_evidence(source,target)
        db.execute("INSERT OR IGNORE INTO delivered_video VALUES(?,?,?)", (sha, width, height))
        changed = db.execute(
            "INSERT INTO delivered VALUES('',?,?,?,?,?) ON CONFLICT(series,episode,sha) "
            "DO UPDATE SET asset='',title=excluded.title WHERE delivered.asset<>''",
            (sha, *labels, f"{time.time():.6f}"),
        ).rowcount
    url = "/delivered-media/" + sha + ".mp4"
    visible = any(row["media_url"] == url for row in indexed(root, data, access))
    return {**result, "status": "INDEXED" if changed else "ALREADY_INDEXED",
            "media_url": url, "visible_in_latest": visible}


def run(argv):
    p=argparse.ArgumentParser(prog="thc sync-outputs")
    p.add_argument("--workspace",type=Path,required=True)
    target = p.add_mutually_exclusive_group(required=True)
    target.add_argument("--manifest", type=Path)
    target.add_argument("--video", type=Path)
    p.add_argument("--series",required=True)
    p.add_argument("--sha256")
    p.add_argument("--episode")
    p.add_argument("--title")
    p.add_argument("--apply",action="store_true",help="Index a validated handoff. The default is a read-only audit.")
    a=p.parse_args(argv)
    if a.video and not all((a.sha256, a.episode, a.title)):
        p.error("--video requires --sha256, --episode and --title")
    if a.manifest and any(v is not None for v in (a.sha256, a.episode, a.title)):
        p.error("--sha256, --episode and --title are for --video")
    try:
        if a.video:
            result = admit(a.workspace, a.video, a.sha256, a.series, a.episode, a.title, a.apply)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        result=scan(a.workspace,a.manifest,a.series,a.apply)
        print(json.dumps(result,ensure_ascii=False,indent=2))
        return 0 if not result["skipped"] else 2
    except (ValueError,OSError,sqlite3.Error) as exc:
        print(str(exc),file=sys.stderr)
        return 2
