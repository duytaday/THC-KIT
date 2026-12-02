"""Version written and image posts in the same campaign ledger as videos."""
from pathlib import Path
import shutil
import tempfile

from engine import media
from .production import render_lock, validate_package
from .store import atomic_json, digest, identifier, json_text, utc


def render_card(spec,stage):
    from .production import scene_ass
    caption=next(iter(spec["post_copy"].values()))
    line={"seconds":4,"title":spec["angle"]["hook"],"line":spec["topic"],"caption":caption,
          "needs_pickup":[],"visual":{"labels":[]}}
    with tempfile.TemporaryDirectory(dir=stage) as tmp:
        canvas=Path(tmp)
        (canvas/"art.ass").write_text(scene_ass(line,spec["brand"],1,1),encoding="utf-8")
        media.ff("-f","lavfi","-i","color=c=0x10232a:s=1080x1920:r=1","-vf","ass=art.ass",
                 "-ss","1","-frames:v","1","-q:v","3",stage/spec["image_name"],cwd=canvas)


def create(store, cid, payload, base, *, weekly_slot=None):
    brief = store.editorial_brief(cid, weekly_slot)
    kind = payload.get("format")
    if kind not in {"text", "image"}:
        raise ValueError("Choose text or image for a standalone post.")
    creative = identifier(payload["creative_id"])
    destinations = payload.get("destinations")
    if (not isinstance(destinations, list) or not destinations or len(destinations) != len(set(destinations))
            or not set(destinations) <= set(brief["destinations"])):
        raise ValueError("Choose distinct campaign destinations for this post.")
    title = payload.get("title")
    copies = payload.get("post_copy")
    if not isinstance(title, str) or not title.strip() or not isinstance(copies, dict):
        raise ValueError("Provide a title and platform copy.")
    if any(not isinstance(copies.get(t.partition(":")[0]),str) for t in destinations):
        raise ValueError("Provide text for each intended platform.")
    refs = payload.get("source_ids", [])
    if not isinstance(refs, list) or any(not isinstance(ref,str) for ref in refs):
        raise ValueError("Provide a list of source IDs.")
    image = None
    spec = {"creative":creative, "recipe":"campaign-post-v1", "format":kind, "brand":brief["brand"],
            "topic":brief["topic"],"angle":{"hook":title.strip()},"source_ids":refs,"post_copy":copies,
            "destinations":destinations,"scenes":[]}
    if weekly_slot:
        spec["weekly_slot"] = weekly_slot
    if "market_news" in payload:
        from .autocheck_rules import news_window
        news = payload["market_news"]
        # Keep expired inputs reviewable so AutoPost receives a precise ticket.
        expiry = news_window(news)
        if kind != "image":
            raise ValueError("Market news requires an image.")
        spec["market_news"] = {"date": news["date"], "expires_at": expiry.isoformat(timespec="seconds").replace("+00:00", "Z")}
    if kind=="image" and not payload.get("image"):
        from .production import RECIPE
        spec.update(image_name="design.jpg",design_recipe=RECIPE,layout="source-card-v1")
    elif kind == "image":
        image = (Path(base)/payload["image"]).resolve(strict=True)
        ext = image.suffix.lower()
        if ext not in {".jpg",".jpeg",".png"} or not image.is_file():
            raise ValueError("Provide a JPEG or PNG design.")
        spec.update(image_name="design.png" if ext == ".png" else "design.jpg",
                    image_sha256=media.sha(image),rights_id=payload.get("rights_id"))
        if payload.get("visual_evidence_id"):
            spec["visual_evidence_id"]=payload["visual_evidence_id"]
    rid = "p-" + digest(spec)[:16]
    folder = store.folder(cid,rid)
    with render_lock(folder):
        prior = store.db.execute("SELECT * FROM release WHERE campaign=? AND id=?",(cid,rid)).fetchone()
        if prior:
            validate_package(folder,prior)
            return rid
        with tempfile.TemporaryDirectory(dir=folder) as scratch:
            stage = Path(scratch)
            (stage/"post.txt").write_bytes(copies[destinations[0].partition(":")[0]].encode("utf-8"))
            member = spec.get("image_name","post.txt")
            if spec.get("layout")=="source-card-v1":
                render_card(spec,stage)
            elif image:
                shutil.copyfile(image,stage/member)
                if media.sha(stage/member) != spec["image_sha256"]:
                    raise ValueError("Image changed during intake.")
            atomic_json(stage/"post-copy.json",copies)
            atomic_json(stage/"storyboard.json",spec)
            files = {p.name:media.sha(p) for p in stage.iterdir()}
            manifest = {"campaign":cid,"version":rid,"creative":creative,"format":kind,
                        "artifact_sha256":files[member],"files":files,"pickups":[]}
            for name in files:
                (stage/name).replace(folder/name)
            atomic_json(folder/"package.json",manifest)
        with store.tx():
            store.db.execute("INSERT INTO release VALUES(?,?,?,?,?,?,?,?)",
                (cid,rid,creative,json_text(spec),"NEEDS_REVIEW",files[member],digest(manifest),utc()))
            store.event(cid,"publication.prepared",{"release":rid,"format":kind})
    return rid
