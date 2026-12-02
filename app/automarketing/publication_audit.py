"""Checkpoint verification of the declared AMOS calendar scope."""
import json
from datetime import datetime, timezone
from pathlib import Path
import re
from urllib.parse import urlsplit

from engine import media
from .autocheck_rules import copy_key, text_key
from .distribution import instant
from .reconciliation import calendar_index, campaign_rows, current_event, facebook_link, native_status, tiktok_link
from .store import atomic_json, digest, identifier, load_json


def local_artifact(path, expected, suffixes, hashes):
    """Check the local bytes named by a native AutoPost row."""
    if not isinstance(expected, str) or not re.fullmatch(r"[0-9a-f]{64}", expected):
        return {"expected_sha256": expected, "status": "MISSING_IDENTITY"}
    candidate = Path(path) if isinstance(path, str) else None
    if not candidate or not candidate.is_absolute() or candidate.suffix.lower() not in suffixes:
        return {"expected_sha256": expected, "status": "INVALID_MEDIA_PATH"}
    record = {"path":str(candidate), "expected_sha256":expected}
    try:
        file = candidate.resolve(strict=True)
        if not file.is_file() or file.suffix.lower() not in suffixes:
            return {**record, "status":"INVALID_MEDIA_PATH"}
        if file not in hashes:
            hashes[file] = media.sha(file)
        actual = hashes[file]
    except FileNotFoundError:
        return {**record, "status":"FILE_NOT_FOUND"}
    except OSError:
        return {**record, "status":"FILE_UNREADABLE"}
    return {**record, "sha256":actual, "status":"MATCH" if actual == expected else "HASH_MISMATCH"}


def publication_link(platform, url):
    if platform == "facebook_page":
        identity = facebook_link(url)
        return "https://www.facebook.com" + identity if identity else None
    return tiktok_link(url) if platform == "tiktok" else None


def browser_evidence(observation, target, permalink):
    fields = {"key", "account", "url", "observed_at", "caption", "caption_scope", "visibility"}
    if (not isinstance(observation, dict) or observation.keys() != fields
            or not all(isinstance(value,str) and value.strip() for value in observation.values())
            or observation["caption_scope"] not in {"full", "body"} or observation["visibility"] not in {"public", "unknown"}):
        raise ValueError("Supply the observed post URL, account, time, caption, caption scope and visibility.")
    if (not permalink or publication_link(target["platform"], observation["url"]) != permalink
            or text_key(observation["account"]) != text_key(target["account"])):
        raise ValueError("The observed account or direct post URL differs from the calendar.")
    if (target["platform"] == "tiktok" and target["account"].startswith("@")
            and text_key(urlsplit(permalink).path.split("/")[1]) != text_key(target["account"])):
        raise ValueError("The TikTok permalink belongs to a different handle.")
    if instant(observation["observed_at"]) > datetime.now(timezone.utc):
        raise ValueError("Provide the time this post was actually observed.")
    caption = observation["caption"]
    normalize = copy_key if observation["caption_scope"] == "body" else text_key
    matches = normalize(caption) == normalize(target.get("caption"))
    return {"method":"recorded_browser_observation", "observed_at":observation["observed_at"],
            "permalink":permalink, "visibility":observation["visibility"], "caption_scope":observation["caption_scope"],
            "caption_status":"MATCH" if matches else "MISMATCH", "observed_caption_sha256":digest(caption)}


def thc_media_links(workspace, rows, hashes):
    root = Path(workspace).resolve(strict=True)
    registry = root / "workspace.json"
    snapshot = media.sha(registry)
    state = load_json(registry)
    wanted = {artifact["sha256"] for row in rows for artifact in (row["local_payload"], row["music_source"])
              if artifact and artifact["status"] == "MATCH" and row["format"] == "video"}
    registered = [("SOURCE_ASSET", key, item.get("path"), item.get("source_sha256"))
                  for key,item in state["assets"].items()]
    registered.extend(("EXPORT", item["id"], str(Path(item["folder"])/"edit.mp4"), item.get("sha256"))
                      for item in state["exports"] if item.get("sha256") in wanted and item.get("folder"))
    links = []
    for kind, key, path, sha in registered:
        if sha not in wanted or not path:
            continue
        candidate = (root/path).resolve()
        if candidate.is_relative_to(root):
            check = local_artifact(str(candidate),sha,{".mp4"},hashes)
            links.append({"kind":kind, "id":key, **check})
    if media.sha(registry) != snapshot:
        raise ValueError("The THC workspace changed during collection. Run again against a stable registry.")
    return {"workspace":str(root), "workspace_sha256":snapshot, "links":links}


def video_artifacts(post, hashes):
    primary = local_artifact(post.get("videoPath"), post.get("sha256"), {".mp4"}, hashes)
    source = None
    if post.get("music"):
        mix = post["music"]
        source = local_artifact(mix.get("sourceVideoPath"), mix.get("sourceSha256"), {".mp4"}, hashes)
        source["track_sha256_declared"] = mix.get("trackSha256")
    cover = None
    if post.get("thumbnailSha256") or post.get("thumbnailPath"):
        cover = local_artifact(post.get("thumbnailPath"), post.get("thumbnailSha256"),
                               {".jpg", ".jpeg", ".png", ".webp"}, hashes)
    return primary, source, cover


def calendar_thc_preflight(calendar, keys, thc_workspace, expected_source_sha256, *,
                           expected_payload_sha256=None, companion=None):
    """Compare exact pending video rows with a pinned THC source or export."""
    if not 1 <= len(keys) <= 100 or len(set(keys)) != len(keys):
        raise ValueError("Choose 1–100 distinct native post/target keys.")
    if not re.fullmatch(r"[0-9a-f]{64}", expected_source_sha256):
        raise ValueError("Provide the SHA-256 of the intended THC video.")
    if expected_payload_sha256 is not None and not re.fullmatch(r"[0-9a-f]{64}", expected_payload_sha256):
        raise ValueError("Provide the SHA-256 of the intended delivery MP4.")
    path = Path(calendar).resolve(strict=True)
    snapshot = media.sha(path)
    _, entries = calendar_index(path)
    hashes = {}
    rows = []
    selected_posts = {}
    for key in keys:
        if key not in entries:
            raise ValueError("Missing selected native calendar row: " + key)
        post, target = entries[key]
        row = native_status(key, post, target)
        if row["status"] not in {"AWAITING_REVIEW", "UNDER_REVIEW", "QUEUED", "SCHEDULED"}:
            raise ValueError("Select a video pending review, submission or publication: " + key)
        if not post.get("videoPath"):
            raise ValueError("Select a calendar row with a video path: " + key)
        selected_posts[post["id"]] = post
        primary, source, cover = video_artifacts(post, hashes)
        review = post.get("localReview") or {}
        rows.append({**row, "format": "video", "local_payload": primary, "music_source": source, "cover": cover,
                     "native_review_verdict": review.get("verdict"),
                     "native_review_sha256": review.get("sha256")})
    # Also verify the requested THC digest when the calendar points to a different edition.
    requested = {"local_payload": {"sha256": expected_source_sha256, "status": "MATCH"},
                 "music_source": None, "format": "video"}
    thc = thc_media_links(thc_workspace, [*rows, requested], hashes)
    verified_thc = {link["sha256"] for link in thc["links"] if link["status"] == "MATCH"}
    reviews = None
    if companion is not None:
        from .companions import call_node

        observations = call_node(companion, "check-native-video-reviews", thc_workspace,
                                 {"posts": list(selected_posts.values())})
        reviews = {entry["id"]: entry["status"] for entry in observations}
    for row in rows:
        source = row["music_source"] or row["local_payload"]
        findings = [label + "_" + check["status"] for label, check in (
            ("PAYLOAD", row["local_payload"]), ("MUSIC_SOURCE", row["music_source"]), ("COVER", row["cover"]))
            if check and check["status"] != "MATCH"]
        if source["expected_sha256"] != expected_source_sha256:
            findings.append("DIFFERENT_THC_VERSION")
        if expected_source_sha256 not in verified_thc:
            findings.append("INTENDED_THC_VERSION_UNVERIFIED")
        payload = row["local_payload"]
        if expected_payload_sha256 is not None and payload["expected_sha256"] != expected_payload_sha256:
            findings.append("DIFFERENT_DELIVERY_MP4")
        if reviews is not None:
            status = reviews[row["key"].split("/", 1)[0]]
            if status == "CURRENT" and payload["status"] != "MATCH":
                status = "PAYLOAD_UNVERIFIED"
            row["autopost_review_status"] = status
            if status != "CURRENT":
                findings.append("AUTOPOST_REVIEW_" + status)
        row["findings"] = findings
    if media.sha(path) != snapshot:
        raise ValueError("The calendar changed during collection. Run again to bind a stable snapshot.")
    return {"scope": "native_prepublication_media_identity", "calendar": str(path), "calendar_sha256": snapshot,
            "intended_thc_sha256": expected_source_sha256, "thc_registry": thc, "rows": rows,
            **({"intended_payload_sha256": expected_payload_sha256} if expected_payload_sha256 is not None else {}),
            **({"review_verifier": "autopost_local_review"} if reviews is not None else {}),
            "result": "ACTION_REQUIRED" if any(row["findings"] for row in rows) else "MATCH"}


def native_evidence(calendar, keys, observations, thc_workspace=None):
    """Archive exact native calendar observations without a release, grant or provider receipt."""
    if not 1 <= len(keys) <= 100 or len(set(keys)) != len(keys):
        raise ValueError("Choose 1–100 distinct native post/target keys.")
    if not isinstance(observations,list) or any(not isinstance(o,dict) for o in observations):
        raise ValueError("Supply observations as an array of post observations.")
    by_key = {o.get("key"):o for o in observations if isinstance(o.get("key"),str)}
    if len(by_key) != len(observations) or not set(by_key) <= set(keys):
        raise ValueError("Browser observations must name distinct selected calendar rows.")
    path = Path(calendar).resolve(strict=True)
    snapshot = media.sha(path)
    _, entries = calendar_index(path)
    rows = []
    hashes = {}
    for key in keys:
        if key not in entries:
            raise ValueError("Missing selected native calendar row: " + key)
        post, target = entries[key]
        event = current_event(target)
        row = native_status(key, post, target)
        if row["status"] != "REPORTED_PUBLISHED" or not event.get("recordedAt"):
            raise ValueError("Select a row with a recorded publication event: " + key)
        instant(event["recordedAt"])
        video = row["format"] == "video"
        image_ext = {".jpg", ".jpeg", ".png", ".webp"}
        if video:
            primary, source, cover = video_artifacts(post, hashes)
            if not post.get("thumbnailSha256"):
                cover = None
        else:
            primary = local_artifact(post.get("thumbnailPath"), post.get("thumbnailSha256"), image_ext, hashes)
            source = cover = None
        permalink = publication_link(target["platform"], event.get("url"))
        observed = browser_evidence(by_key[key],target,permalink) if key in by_key else None
        review = post.get("localReview") or {}
        metadata = ({"verdict":review.get("verdict"), "sha256":review.get("sha256"),
                     "fingerprint":review.get("fingerprint"), "recorded_at":review.get("recordedAt")} if review else None)
        rows.append({**row, "permalink_from_journal":permalink, "native_caption_sha256":digest(target.get("caption")),
                     "local_payload":primary, "music_source":source, "cover":cover, "native_review_record":metadata,
                     "browser":observed, "amos_release":(post.get("autoCheck") or {}).get("version")})
    thc = thc_media_links(thc_workspace,rows,hashes) if thc_workspace else None
    if media.sha(path) != snapshot:
        raise ValueError("The calendar changed during collection. Run again to bind a stable snapshot.")
    verified = [row for row in rows if row["local_payload"]["status"] == "MATCH"]
    return {"scope":"native_publication_observations", "calendar":str(path), "calendar_sha256":snapshot,
            "rows":rows, "thc_registry":thc, "counts":{"journal_rows":len(rows), "local_payload_rows":len(verified),
                                  "distinct_local_video_payloads":len({r["local_payload"]["sha256"] for r in verified
                                                                       if r["format"] == "video"}),
                                  "browser_caption_matches":sum(bool(r["browser"] and r["browser"]["caption_status"] == "MATCH")
                                                                for r in rows)}}


def audit(store, cid, destination, audit_id, limit):
    brief = store.campaign(cid)
    if destination not in brief["destinations"] or type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("Select an enrolled campaign destination and a page size from 1 to 100.")
    identifier(audit_id)
    path = store.folder(cid) / "audits" / (audit_id + ".json")
    binding_path = store.folder(cid) / "autopost-binding.json"
    if not binding_path.is_file():
        return {"id": audit_id, "scope": "amos_calendar", "destination": destination,
                "status": "NEEDS_ENROLLMENT", "total": None, "items": []}
    binding = load_json(binding_path)
    if binding.get("campaign") != cid or binding.get("workspace") != str(store.root) or destination not in binding["destinations"]:
        raise ValueError("The destination is outside this calendar enrollment.")
    with store.tx():
        rows = [r for r in campaign_rows(store, cid) if r["scope"] == "campaign" and r["destination"] == destination]
        if any(r["status"] == "CALENDAR_UNAVAILABLE" for r in rows):
            return {"id": audit_id, "scope": "amos_calendar", "destination": destination,
                    "status": "CALENDAR_UNAVAILABLE", "total": None, "items": []}
        current = {r["key"]: r for r in rows if r.get("key")}
        if path.is_file():
            report = load_json(path)
            if report["destination"] != destination or report["calendar"] != binding["calendar"]:
                raise ValueError("This audit ID belongs to another destination or calendar.")
        else:
            selected = sorted(({"key": r["key"], "release": r["release"]} for r in current.values()
                               if r["status"] in {"REPORTED_PUBLISHED", "VERIFIED_PUBLIC"}
                               or r.get("journal_status") == "published"), key=lambda r: r["key"])
            report = {"id": audit_id, "campaign": cid, "scope": "amos_calendar", "calendar": binding["calendar"],
                      "destination": destination, "total": len(selected), "selection": selected,
                      "next_offset": 0, "items": []}
        start = report["next_offset"]
        for selected in report["selection"][start:start + limit]:
            row = current.get(selected["key"], {})
            item = {**selected, "technical": row.get("status", "MISSING_FROM_CALENDAR"), "editorial": "AWAITING_PROVIDER"}
            if row.get("release") != selected["release"]:
                item.update(technical="NEEDS_RECONCILIATION")
            elif row.get("provider_mismatches"):
                item.update(technical="MISMATCH", findings=row["provider_mismatches"])
            elif row.get("status") == "VERIFIED_PUBLIC":
                receipt = store.db.execute("SELECT payload FROM provider_receipt WHERE campaign=? AND release=? AND dest=?",
                                           (cid, row["release"], destination)).fetchone()
                proof = json.loads(receipt["payload"])
                item.update(coverage=proof.get("coverage", {}), provider_id=proof["provider_id"],
                            permalink=proof["permalink"], response_sha256=proof["response_sha256"],
                            editorial="NEEDS_AGENT_REVIEW" if row.get("dispatch") else "NEEDS_HISTORICAL_BINDING")
                if row.get("dispatch"):
                    item.update(payload_hash=proof["dispatch"]["payload_hash"], operation_id=proof["dispatch"]["operation_id"])
            report["items"].append(item)
        report["next_offset"] = len(report["items"])
        report["status"] = ("MORE_PAGES" if report["next_offset"] < report["total"]
                            else "PAGES_CHECKED" if report["total"] else "NO_REPORTED_PUBLICATIONS")
        report["provider_verified"] = sum(item["technical"] == "VERIFIED_PUBLIC" for item in report["items"])
        report["editorial_reviewed"] = 0
        atomic_json(path, report)
    return {**report, "file": str(path)}
