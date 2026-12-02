"""Read existing TikTok videos through the authorized Display API."""
from datetime import datetime, timezone
import json
import os
import re
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, build_opener

from .distribution import instant
from .facebook_receipt import _NoRedirect
from .reconciliation import campaign_rows, tiktok_link
from .store import digest, json_text, utc


def _read(token, route, fields, payload=None):
    request = Request("https://open.tiktokapis.com/v2/" + route + "/?" + urlencode({"fields": fields}),
                      data=json.dumps(payload).encode("utf-8") if payload is not None else None,
                      headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
    try:
        with build_opener(_NoRedirect()).open(request, timeout=12) as response:
            raw = response.read(262145)
    except HTTPError as exc:
        raise ValueError(f"TikTok returned HTTP {exc.code}. No new publication evidence.") from None
    except (URLError, TimeoutError, OSError):
        raise ValueError("TikTok could not be reached. No new publication evidence.") from None
    if len(raw) > 262144:
        raise ValueError("Unexpectedly large TikTok response.")
    data = json.loads(raw)
    if (not isinstance(data, dict) or not isinstance(data.get("error"), dict)
            or data["error"].get("code") != "ok" or not isinstance(data.get("data"), dict)):
        raise ValueError("No usable TikTok response. Check the Display API account and read scopes.")
    return data["data"]


def fetch_owned_video(post_id, handle):
    if not isinstance(post_id, str) or not re.fullmatch(r"[1-9][0-9]{0,24}", post_id):
        raise ValueError("Supply the numeric ID of the TikTok video.")
    token = os.environ.get("AMOS_TIKTOK_READ_TOKEN")
    if not token:
        raise ValueError("Provide an authorized Display API token in AMOS_TIKTOK_READ_TOKEN.")
    user = _read(token, "user/info", "open_id,username").get("user")
    if (not isinstance(user, dict) or not isinstance(user.get("username"), str)
            or user["username"].casefold() != handle or not isinstance(user.get("open_id"), str) or not user["open_id"]):
        raise ValueError("The Display API token belongs to a different or unidentified account.")
    fields = "id,create_time,share_url,video_description,view_count,like_count,comment_count,share_count"
    videos = _read(token, "video/query", fields, {"filters": {"video_ids": [post_id]}}).get("videos")
    if (not isinstance(videos, list) or len(videos) > 1
            or videos and (not isinstance(videos[0], dict) or videos[0].get("id") != post_id)):
        raise ValueError("TikTok returned a different video identity.")
    return videos[0] if videos else None


def _matched_row(store, cid, rid, destination, post_id):
    rows = [row for row in campaign_rows(store, cid)
            if row["release"] == rid and row["destination"] == destination]
    if (len(rows) != 1 or rows[0]["scope"] != "campaign" or rows[0].get("trace_status") != "BOUND"
            or rows[0].get("platform") != "tiktok" or not rows[0].get("handle") or not rows[0].get("binding")
            or rows[0]["native_link"].rsplit("/", 1)[-1] != post_id):
        raise ValueError("Select the exact TikTok video from a bound campaign dispatch and its direct publication URL.")
    return rows[0]


def verify(store, cid, rid, destination, post_id):
    if not isinstance(post_id, str) or not re.fullmatch(r"[1-9][0-9]{0,24}", post_id):
        raise ValueError("Supply the numeric ID of the TikTok video.")
    row = _matched_row(store, cid, rid, destination, post_id)
    video = fetch_owned_video(post_id, row["handle"])
    with store.tx():
        current = _matched_row(store, cid, rid, destination, post_id)
        if current["binding"] != row["binding"]:
            raise ValueError("The handoff changed during verification. Check the current journal entry.")
        if store.db.execute("SELECT 1 FROM provider_receipt WHERE provider_id=? "
                            "AND (campaign<>? OR release<>? OR dest<>?)", (post_id, cid, rid, destination)).fetchone():
            raise ValueError("This provider post ID is already bound to a different campaign release or account.")
        checked_at = utc()
        created, reasons, counters = None, [], {}
        if video is None:
            reasons.append("video_not_returned")
        else:
            link = tiktok_link(video.get("share_url"))
            if video.get("id") != post_id or not link or link.casefold() != current["native_link"].casefold():
                raise ValueError("The Display API returned a different TikTok post or account.")
            message = video.get("video_description")
            if not isinstance(message, str) or message.replace("\r\n", "\n") != current["checked_caption"].replace("\r\n", "\n"):
                reasons.append("caption")
            raw_time = video.get("create_time")
            if type(raw_time) is int and 0 < raw_time <= instant(checked_at).timestamp():
                created = datetime.fromtimestamp(raw_time, timezone.utc)
            if created is None or created < instant(current["dispatch"]["checked_at"]).replace(microsecond=0):
                reasons.append("created_time")
            for metric, key in (("views", "view_count"), ("likes", "like_count"),
                                ("comments", "comment_count"), ("shares", "share_count")):
                value = video.get(key)
                counters[metric] = value if type(value) is int and value >= 0 else None
        receipt = {
            "provider": "tiktok", "provider_id": post_id, "handle": current["handle"],
            "permalink": current["native_link"], "binding": current["binding"], "asset_sha256": current["asset_sha256"],
            "public": not reasons, "reasons": reasons, "created_time": created.isoformat() if created else None,
            "checked_at": checked_at, "response_sha256": digest(video), "dispatch": current["dispatch"],
            "coverage": {"account_and_permalink": "VERIFIED" if video is not None else "NOT_OBSERVED",
                         "caption": "NOT_OBSERVED" if video is None else "MISMATCH" if "caption" in reasons else "VERIFIED",
                         "public_visibility": "VERIFIED" if video is not None else "NOT_OBSERVED",
                         "media": "NOT_OBSERVED"},
        }
        previous = store.db.execute("SELECT payload FROM provider_receipt WHERE campaign=? AND release=? AND dest=?",
                                    (cid, rid, destination)).fetchone()
        if previous:
            prior = json.loads(previous[0])
            comparable = {key: value for key, value in prior.items() if key != "counters"}
            if {**comparable, "checked_at": checked_at} == receipt:
                return prior
        if receipt["public"]:
            receipt["counters"] = {"kind": "lifetime_at_observation", "as_of": checked_at, "values": counters}
        store.db.execute("INSERT INTO provider_receipt(campaign,release,dest,provider_id,payload) VALUES(?,?,?,?,?) "
                         "ON CONFLICT(campaign,release,dest) DO UPDATE SET provider_id=excluded.provider_id,payload=excluded.payload",
                         (cid, rid, destination, post_id, json_text(receipt)))
        store.event(cid, "publication.observed", {"release": rid, "destination": destination, **receipt})
    return receipt
