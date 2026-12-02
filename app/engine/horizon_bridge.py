"""Import Horizon research leads or collect fresh ones with its optional RSS provider."""
import argparse
import asyncio
from datetime import datetime, timedelta, timezone
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from urllib.parse import urldefrag, urlsplit

SCHEMA = "thc.horizon.brief.v1"


def web_url(value):
    if not isinstance(value, str) or any(c.isspace() or ord(c) < 32 for c in value):
        return None
    try:
        parts = urlsplit(value)
        if parts.scheme in ("http", "https") and parts.hostname and parts.username is None:
            return urldefrag(value).url
    except ValueError:
        pass
    return None


def lead(row):
    if not isinstance(row, dict):
        return None
    url = web_url(row.get("url"))
    required = [row.get(field) for field in ("id", "title", "source_type", "published_at")]
    if not url or not all(isinstance(value, str) and value.strip() for value in required):
        return None
    item_id, title, source, published = required
    try:
        when = datetime.fromisoformat(published)
        if when.tzinfo is None:
            return None
    except ValueError:
        return None
    processing = row.get("processing") or {}
    if not isinstance(processing, dict):
        return None
    analysis = processing.get("analysis") or {}
    if not isinstance(analysis, dict):
        return None
    score = analysis.get("score")
    if type(score) not in (int, float) or not math.isfinite(score) or not 0 <= score <= 10:
        score = None
    classification = processing.get("classification") or {}
    profile = classification.get("profile") if isinstance(classification, dict) else None
    return {"id": item_id, "title": title.strip(), "source_type": source, "url": url,
            "published_at": when.astimezone(timezone.utc).isoformat(), "profile": profile,
            "horizon_score": score, "summary": analysis.get("summary") if isinstance(analysis.get("summary"), str) else None,
            "status": "NEEDS_SOURCE_REVIEW"}


def build(payload, *, origin, limit):
    if not 1 <= limit <= 200:
        raise ValueError("--limit must be between 1 and 200")
    items = payload.get("items") if isinstance(payload, dict) else payload
    if not isinstance(items, list):
        raise ValueError("Expected a Horizon *_items.json array or hz_get_run_stage result with an items array")
    meta = {"origin": origin}
    if isinstance(payload, dict):
        for key in ("stage", "run_id", "truncated", "count", "fetch_status"):
            if key in payload:
                meta[key] = payload[key]
    rows = [candidate for row in items if (candidate := lead(row)) is not None]
    if items and not rows:
        raise ValueError("No usable Horizon items with a title, ID, source, URL and dated timestamp")
    rows.sort(key=lambda row: (row["horizon_score"] if row["horizon_score"] is not None else -1,
                               row["published_at"], row["id"]), reverse=True)
    seen_ids, seen_urls, selected = set(), set(), []
    for row in rows:
        if row["id"] in seen_ids or row["url"] in seen_urls:
            continue
        seen_ids.add(row["id"])
        seen_urls.add(row["url"])
        selected.append(row)
    return {"schema": SCHEMA, "provider": "Horizon", "source": meta,
            "input_items": len(items), "invalid_items": len(items) - len(rows),
            "duplicate_items": len(rows) - len(selected), "available_leads": len(selected),
            "leads": selected[:limit]}


def write_brief(data, target):
    text = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    if target is None:
        print(text, end="")
        return
    if target.is_file():
        old = json.loads(target.read_text(encoding="utf-8-sig"))
        if not isinstance(old, dict) or old.get("schema") != SCHEMA:
            raise ValueError("Choose a new file or an existing THC Horizon brief for --out")
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=target.parent,
                                     delete=False) as temp:
        name = Path(temp.name)
        try:
            temp.write(text)
            temp.close()
            os.replace(name, target)
        finally:
            temp.close()
            name.unlink(missing_ok=True)
    print(str(target.resolve()))


async def upstream_rss(feed, days):
    import httpx
    from src.models import RSSSourceConfig
    from src.scrapers.rss import RSSScraper

    config = RSSSourceConfig(name=urlsplit(feed).hostname, url=feed)
    since = datetime.now(timezone.utc) - timedelta(days=days)
    async with httpx.AsyncClient(timeout=20, follow_redirects=True) as client:
        result = await RSSScraper([config], client).fetch(since)
    if result.status == "failure":
        raise ValueError("Horizon could not fetch or parse this feed")
    return {"stage": "raw", "fetch_status": result.status,
            "items": [item.model_dump(mode="json", include={"id", "title", "source_type", "url", "published_at"})
                      for item in result.items]}


def fetch(feed, days):
    if not web_url(feed) or any(c in feed for c in "${}"):
        raise ValueError("Supply a literal HTTP(S) feed URL")
    if not 1 <= days <= 366:
        raise ValueError("--days must be between 1 and 366")
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    executable = "Scripts/python.exe" if os.name == "nt" else "bin/python"
    python = Path(os.environ.get("CUTROOM_HORIZON_PYTHON") or home / "tools/horizon/venv" / executable)
    if not python.is_file():
        raise ValueError("Install the Horizon runtime and set CUTROOM_HORIZON_PYTHON, or use horizon import")
    process = subprocess.run([str(python), "-I", "-X", "utf8", "-B", __file__, feed, str(days)],
                             capture_output=True, text=True, encoding="utf-8", timeout=240)
    if process.returncode:
        raise ValueError("RSS provider failed. Check feed availability and the isolated Horizon installation.")
    return json.loads(process.stdout)


def run(argv):
    parser = argparse.ArgumentParser(prog="thc horizon", description="Prepare source-linked editorial leads for a THC project.")
    commands = parser.add_subparsers(dest="command", required=True)
    rss = commands.add_parser("rss", help="Fetch one public feed through Horizon")
    rss.add_argument("feed")
    rss.add_argument("--days", type=int, default=30)
    ingest = commands.add_parser("import", help="Read a Horizon stage or MCP stage response offline")
    ingest.add_argument("stage_file", type=Path)
    for command in (rss, ingest):
        command.add_argument("--limit", type=int, default=8)
        command.add_argument("--out", type=Path, help="Project brief JSON (defaults to stdout)")
    args = parser.parse_args(argv)
    try:
        if not 1 <= args.limit <= 200:
            raise ValueError("--limit must be between 1 and 200")
        if args.command == "import":
            if args.out and args.out.resolve() == args.stage_file.resolve():
                raise ValueError("Keep the source stage and destination brief in different files")
            payload = json.loads(args.stage_file.read_text(encoding="utf-8-sig"))
            source = args.stage_file.name
        else:
            payload = fetch(args.feed, args.days)
            source = args.feed
        write_brief(build(payload, origin=source, limit=args.limit), args.out)
    except (ValueError, OSError, subprocess.TimeoutExpired) as error:
        parser.exit(2, f"THC Horizon: {error}\n")
    return 0


if __name__ == "__main__":
    print(json.dumps(asyncio.run(upstream_rss(sys.argv[1], int(sys.argv[2]))), ensure_ascii=False))
