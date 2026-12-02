"""Read AutoPost outcomes and bind provider evidence to the checked campaign release."""
from collections import Counter
from pathlib import Path
import json
import re
from urllib.parse import parse_qs, urlsplit

from . import autocheck
from .calendar_binding import calendar_file
from .store import digest, load_json

STATUS = {
    "ready": "QUEUED", "submitting": "SUBMITTING", "scheduled": "SCHEDULED",
    "published": "REPORTED_PUBLISHED", "awaiting_review": "AWAITING_REVIEW",
    "under_review": "UNDER_REVIEW", "needs_review": "NEEDS_RECONCILIATION",
    "blocked": "BLOCKED", "failed": "FAILED", "excluded": "EXCLUDED",
}


def calendar_index(path):
    state = load_json(path)
    if not isinstance(state, dict) or not isinstance(state.get("posts"), list):
        raise ValueError("Expected an AutoPost calendar with a posts list.")
    if not isinstance(state.get("accounts", []), list) or any(not isinstance(a, dict) for a in state.get("accounts", [])):
        raise ValueError("Invalid account list in AutoPost calendar.")
    rows = {}
    for post in state["posts"]:
        if not isinstance(post, dict) or not isinstance(post.get("targets"), list):
            raise ValueError("Incomplete post in AutoPost calendar.")
        for t in post["targets"]:
            if not isinstance(t, dict) or not all(isinstance(value, str) and value for value in
                       (post.get("id"), t.get("id"), t.get("platform"), t.get("account"))):
                raise ValueError("Incomplete publication identity in AutoPost calendar.")
            key = post["id"] + "/" + t["id"]
            if key in rows:
                raise ValueError("Ambiguous AutoPost key: " + key)
            rows[key] = (post, t)
    return state, rows


def current_event(target):
    history = target.get("history")
    if isinstance(history, list):
        for event in reversed(history):
            if isinstance(event, dict) and isinstance(event.get("status"), str):
                return event if event["status"] == target.get("status") else {}
    return {}


def native_status(key, post, target):
    status = target.get("status")
    last = current_event(target)
    return {"key": key, "platform": target["platform"], "account": target["account"],
            "destination": target["platform"] + ":" + target["account"],
            "format": "video" if post.get("sha256") else "image" if post.get("thumbnailSha256") else "text",
            "label": post.get("label"), "status": STATUS.get(status, "UNKNOWN"),
            "scheduled_at": target.get("publishAt"), "reported_at": last.get("recordedAt")}


def inspect_calendar(path, destinations):
    """Read selected accounts even when older posts have no AutoMarketing release."""
    path = Path(path).resolve(strict=True)
    state, entries = calendar_index(path)
    selected = set(destinations)
    if not selected:
        raise ValueError("Select at least one platform:account.")
    known = {t["platform"] + ":" + t["account"] for _, t in entries.values()}
    known.update(str(a.get("platform")) + ":" + str(a.get("account")) for a in state.get("accounts", []))
    if selected - known:
        raise ValueError("Unknown native account: " + ", ".join(sorted(selected - known)))
    rows = [native_status(k, p, t) for k, (p, t) in entries.items()
            if t["platform"] + ":" + t["account"] in selected]
    return {"calendar": str(path), "scope": "native_calendar", "accounts": sorted(selected),
            "counts": {d: dict(Counter(r["status"] for r in rows if r["destination"] == d)) for d in sorted(selected)},
            "rows": rows}


def page_id(state, destination):
    page_ids = set()
    for a in state.get("accounts", []):
        if a.get("platform") != "facebook_page" or destination != "facebook_page:" + a.get("account", ""):
            continue
        try:
            url = urlsplit(a.get("url") or "")
        except (TypeError, ValueError):
            continue
        if url.scheme == "https" and url.netloc.lower() == "business.facebook.com":
            page_ids.update(x for x in parse_qs(url.query).get("asset_id", []) if re.fullmatch(r"[1-9][0-9]+", x))
    return next(iter(page_ids)) if len(page_ids) == 1 else None


def facebook_link(url):
    """Canonical identity of a direct Page post, video or reel. Dashboard links have none."""
    if not isinstance(url, str):
        return None
    try:
        parsed = urlsplit(url)
    except ValueError:
        return None
    if parsed.scheme != "https" or parsed.netloc.lower() not in {"facebook.com", "www.facebook.com", "m.facebook.com"}:
        return None
    path = parsed.path.rstrip("/")
    if re.fullmatch(r"/(?:[1-9][0-9]*_[1-9][0-9]*|reel/[1-9][0-9]*|[A-Za-z0-9.]+/(?:posts|videos)/(?:[1-9][0-9]*|pfbid[A-Za-z0-9]+))", path):
        return path
    if path in {"/permalink.php", "/story.php"}:
        params = parse_qs(parsed.query)
        ids = [params.get(x, []) for x in ("id", "story_fbid")]
        if all(len(v) == 1 and re.fullmatch(r"[1-9][0-9]*", v[0]) for v in ids):
            return "/" + ids[0][0] + "_" + ids[1][0]
    return None


def news_matches(news, post, target):
    actual = post.get("marketNews")
    if news is None:
        return actual is None and not target.get("marketNews")
    if (not isinstance(news, dict) or not isinstance(actual, dict) or target.get("marketNews") is not True
            or actual.get("date") != news.get("date")):
        return False
    try:
        expiry = autocheck.rules.news_window(news)
        same = autocheck.rules.news_instant(actual.get("expiresAt")) == expiry
        at = target.get("publishAt")
        return same and (at is None or autocheck.rules.news_instant(at) < expiry)
    except (ValueError, OverflowError):
        return False


def handoff_inspection(store, cid, row, gate, saved, entries, state, enrolled):
    dest = saved["platform"] + ":" + saved["account"]
    key = saved["key"]
    scope = gate["scope"] if gate["scope"] != "campaign" or dest in enrolled else "workspace"
    base = {"key": key, "release": row["id"], "destination": dest, "platform": saved["platform"],
            "account": saved["account"], "scope": scope}
    if key not in entries:
        return {**base, "status": "MISSING_FROM_CALENDAR"}
    post, t = entries[key]
    marker = {"campaign": cid, "version": row["id"], "fingerprint": gate["fingerprint"]}
    checked = gate["destinations"].get(dest) or {}
    kind = gate["format"]
    portrait = gate["files"].get("thumbnail.jpg") if kind == "video" else row["sha"] if kind == "image" else None
    if (key != "AC-" + digest([cid, row["id"], dest])[:28] + "/d1" or post.get("autoCheck") != marker
            or dest != t["platform"] + ":" + t["account"] or checked.get("decision") != "PASS"
            or post.get("sha256") != (row["sha"] if kind == "video" else None)
            or post.get("thumbnailSha256") != portrait or t.get("caption") != checked.get("caption")
            or t.get("title") != checked.get("title") or not news_matches(gate.get("market_news"), post, t)):
        return {**base, "status": "HANDOFF_MISMATCH"}
    observation = {**native_status(key, post, t), **base}
    if observation["status"] == "REPORTED_PUBLISHED" and scope == "campaign" and t["platform"] == "facebook_page":
        last = current_event(t)
        permalink = facebook_link(last.get("url"))
        owner = page_id(state, dest)
        if permalink and owner:
            observation.update(page_id=owner, native_link=permalink,
                               binding=digest([cid, row["id"], dest, gate["fingerprint"], row["sha"], checked, owner,
                                               permalink, last.get("recordedAt")]))
            proof = store.db.execute("SELECT payload FROM provider_receipt WHERE campaign=? AND release=? AND dest=?",
                                     (cid, row["id"], dest)).fetchone()
            if proof:
                receipt = json.loads(proof[0])
                if receipt.get("binding") == observation["binding"] and receipt["public"]:
                    observation.update(status="VERIFIED_PUBLIC", provider_id=receipt["provider_id"],
                                       verified_at=receipt["checked_at"], permalink=receipt["permalink"])
    return observation


def campaign_rows(store, cid):
    """Reconcile only keys actually handed off. No changes to the publishing calendar."""
    calendar = calendar_file(store, cid)
    binding_file = store.folder(cid) / "autopost-binding.json"
    binding = load_json(binding_file) if binding_file.is_file() else {}
    enrolled = set(binding.get("destinations", [])) if (binding.get("campaign") == cid
               and binding.get("workspace") == str(store.root) and store.campaign(cid).get("kind") == "CAMPAIGN_BRIEF") else set()
    state, entries = {}, {}
    calendar_error = None
    try:
        state, entries = calendar_index(calendar)
    except (OSError, ValueError, TypeError, AttributeError, KeyError):
        calendar_error = "CALENDAR_UNAVAILABLE"
    results = []
    for row in store.db.execute("SELECT id,sha FROM release WHERE campaign=? AND sha IS NOT NULL ORDER BY rowid", (cid,)):
        path = store.folder(cid, row["id"]) / "autopost-receipt.json"
        if not path.is_file():
            continue
        receipt = load_json(path)
        gate = autocheck.latest(store, cid, row["id"])
        current = (gate and gate["asset_sha256"] == row["sha"] == receipt.get("sha256")
                   and receipt.get("release") == row["id"] and receipt.get("fingerprint") == gate["fingerprint"]
                   and Path(receipt.get("calendar") or ".").resolve() == calendar.resolve())
        seen = set()
        for saved in receipt.get("rows", []):
            if not isinstance(saved, dict):
                saved = {}
            if not all(isinstance(saved.get(field), str) and saved[field] for field in ("key", "platform", "account")):
                results.append({"key": None, "release": row["id"], "platform": saved.get("platform") or "",
                                "account": saved.get("account") or "", "destination": saved.get("platform") or "unknown",
                                "scope": (gate or {}).get("scope", "unknown"), "status": "NEEDS_RECONCILIATION"})
                continue
            key = saved["key"]
            if key in seen:
                continue
            seen.add(key)
            if not current or calendar_error:
                results.append({**saved, "scope": (gate or {}).get("scope", "unknown"), "release": row["id"],
                                "destination": saved["platform"] + ":" + saved["account"],
                                "status": "STALE_HANDOFF" if not current else calendar_error})
            else:
                results.append(handoff_inspection(store, cid, row, gate, saved, entries, state, enrolled))
    return results
