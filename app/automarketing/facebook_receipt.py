"""Verify an already-reported Page publication through a read-only Graph request."""
import json
import os
import re
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .distribution import instant
from .reconciliation import campaign_rows, facebook_link
from .store import digest, json_text, utc


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def fetch_page_post(post_id, version):
    if not re.fullmatch(r"[1-9][0-9]*_[1-9][0-9]*", post_id) or not re.fullmatch(r"v[1-9][0-9]{0,2}\.[0-9]{1,2}", version):
        raise ValueError("Supply a numeric PAGEID_POSTID and a Graph API version such as v27.0.")
    token = os.environ.get("AMOS_META_READ_TOKEN")
    if not token:
        raise ValueError("Provide a Page access token in AMOS_META_READ_TOKEN for this read.")
    fields = "id,from,message,is_published,is_hidden,privacy,permalink_url,created_time,targeting"
    request = Request("https://graph.facebook.com/" + version + "/" + post_id + "?" + urlencode({"fields": fields}),
                      headers={"Authorization": "Bearer " + token}, method="GET")
    try:
        with build_opener(_NoRedirect()).open(request, timeout=12) as response:
            raw = response.read(262145)
    except HTTPError as exc:
        raise ValueError(f"Meta returned HTTP {exc.code}. No new publication evidence.") from None
    except (URLError, TimeoutError, OSError):
        raise ValueError("Meta could not be reached. No new publication evidence.") from None
    if len(raw) > 262144:
        raise ValueError("Unexpectedly large Meta response.")
    data = json.loads(raw)
    if not isinstance(data, dict) or data.get("error"):
        raise ValueError("No usable Page post returned.")
    return data


def matched_row(store, cid, rid, destination):
    rows = [r for r in campaign_rows(store, cid) if r["release"] == rid and r["destination"] == destination]
    if len(rows) != 1 or rows[0].get("scope") != "campaign" or not rows[0].get("binding"):
        raise ValueError("Select a production handoff with a published journal entry, Page ID and direct Facebook post link.")
    return rows[0]


def verify(store, cid, rid, destination, post_id, graph_version):
    row = matched_row(store, cid, rid, destination)
    if not re.fullmatch(re.escape(row["page_id"]) + r"_[1-9][0-9]*", post_id):
        raise ValueError("The supplied post ID belongs to a different Page.")
    post = fetch_page_post(post_id, graph_version)
    with store.tx():
        current = matched_row(store, cid, rid, destination)
        if current["binding"] != row["binding"]:
            raise ValueError("The handoff changed during verification. Read the current entry again.")
        link = facebook_link(post.get("permalink_url"))
        if (post.get("id") != post_id or (post.get("from") or {}).get("id") != row["page_id"] or not link
                or row["native_link"] not in {link, "/" + post_id}):
            raise ValueError("The returned Page, post or permalink differs from the native journal.")
        approved = current["checked_caption"]
        checked_at = utc()
        reasons = []
        message = post.get("message")
        if not isinstance(message, str) or message.replace("\r\n", "\n") != approved.replace("\r\n", "\n"):
            reasons.append("caption")
        if post.get("is_published") is not True or post.get("is_hidden") is not False:
            reasons.append("publication")
        if (post.get("privacy") or {}).get("value") != "EVERYONE" or post.get("targeting"):
            reasons.append("audience")
        dispatch = current.get("dispatch")
        try:
            created = instant(post.get("created_time"))
            if created > instant(checked_at) or dispatch and created < instant(dispatch["checked_at"]).replace(microsecond=0):
                reasons.append("created_time")
        except ValueError:
            reasons.append("created_time")
        receipt = {"provider": "facebook_page", "provider_id": post_id, "page_id": row["page_id"],
                   "permalink": "https://www.facebook.com" + link, "binding": row["binding"],
                   "public": not reasons, "reasons": reasons, "created_time": post.get("created_time"),
                   "response_sha256": digest(post), "checked_at": checked_at}
        if dispatch:
            receipt["dispatch"] = dispatch
        receipt["coverage"] = {"account_and_permalink": "VERIFIED", "caption": "MISMATCH" if "caption" in reasons else "VERIFIED",
                               "public_visibility": "MISMATCH" if {"publication", "audience"} & set(reasons) else "VERIFIED",
                               "media": "NOT_APPLICABLE" if current["format"] == "text" else "NOT_OBSERVED"}
        previous = store.db.execute("SELECT payload FROM provider_receipt WHERE campaign=? AND release=? AND dest=?",
                                    (cid, rid, destination)).fetchone()
        if previous:
            prior = json.loads(previous[0])
            if {**prior, "checked_at": checked_at} == receipt:
                return prior
        store.db.execute("INSERT INTO provider_receipt(campaign,release,dest,provider_id,payload) VALUES(?,?,?,?,?) "
                         "ON CONFLICT(campaign,release,dest) DO UPDATE SET provider_id=excluded.provider_id,payload=excluded.payload",
                         (cid, rid, destination, post_id, json_text(receipt)))
        store.event(cid, "publication.observed", {"release": rid, "destination": destination, **receipt})
    return receipt
