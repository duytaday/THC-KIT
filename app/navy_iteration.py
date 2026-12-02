"""Compare two version-locked treatments on the same edit, without promoting either."""
from navy_plan import read, style
from navy_review import inspect_artifact


def compare(baseline, candidate):
    results = []
    for folder in (baseline, candidate):
        qc = inspect_artifact(folder)
        timeline = read(folder / "timeline.json")
        plan = read(folder / "plan.json")
        if (qc["style_hash"] != timeline["style_lock"] or qc["style_hash"] != plan["style_lock"]
                or qc["technical_subset"] != "PASS" or not all(qc["checks"].values())):
            raise ValueError("COMPARISON_REQUIRES_VERIFIED_RENDER")
        pack = style(qc["style_hash"])
        results.append((pack, timeline, plan, qc))
    (a, ta, pa, qa), (b, tb, pb, qb) = results
    if a["id"].split("@")[0] != b["id"].split("@")[0] or b.get("parent") != qa["style_hash"]:
        raise ValueError("EXPECTED_PARENT_AND_CANDIDATE_OF_SAME_PACK")
    def anchors(timeline):
        return [(s["span"],s["text"],s["source_frames"],s["output_frames"]) for s in timeline["scenes"]]
    if (pa["episode"] != pb["episode"] or ta["source_sha256"] != tb["source_sha256"]
            or anchors(ta) != anchors(tb) or qa["source_map_pcm_sha256"] != qb["source_map_pcm_sha256"]):
        raise ValueError("DIFFERENT_EPISODE_OR_TIMING")
    def treatment_changed(x, y):
        if x != y or a.get("composition") != b.get("composition"):
            return True
        if y["component"] != "real-return":
            return False
        from engine import media
        from navy_components import pack_file
        return any(media.sha(pack_file(a["id"], name)) != media.sha(pack_file(b["id"], name))
                   for name in ("index.html","real-return.js","gsap.min.js"))
    changed = [dict(span=y["span"], output_frames=y["output_frames"], before=x["component"], after=y["component"])
               for x,y in zip(ta["scenes"],tb["scenes"]) if treatment_changed(x,y)]
    return dict(pack=a["id"].split("@")[0], episode=pb["episode"], source_sha256=tb["source_sha256"],
                baseline=dict(version=a["id"], sha256=qa["sha256"]), candidate=dict(version=b["id"],sha256=qb["sha256"]),
                fps=tb["fps"], scenes_changed=changed, editorial_decision="NEEDS_REVIEW")
