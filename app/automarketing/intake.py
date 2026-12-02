"""Offline topic retrieval, campaign intake and capacity planning for QTC."""
import calendar
from copy import deepcopy
from datetime import date,timedelta
from pathlib import Path
import re
import unicodedata

from .planning import register, plan
from .store import atomic_json, digest, identifier, json_text, load_json, utc


def words(s):
    s=unicodedata.normalize("NFD",s.casefold()).replace("đ","d")
    return set(re.findall(r"[a-z0-9]+","".join(c for c in s if not unicodedata.combining(c))))


def intake(store,cid,objective,knowledge,brand=None):
    identifier(cid)
    if not objective.strip() or len(objective)>2000:
        raise ValueError("Provide a short business objective.")
    objective_words=words(objective)
    matches=[]
    for file in knowledge:
        brief=load_json(file)
        corpus=words(brief["topic"]) | words(" ".join(brief.get("keywords",[])))
        useful=(corpus & objective_words)-{"va","cho","cua","the","a","community","cong","dong","qtc","du","lieu","co","trong","theo","ve","mot","voi","nguoi","cac","nay","de","tu","la"}
        matches.append((len(useful),brief,str(file),sorted(useful)))
    if not matches or max(m[0] for m in matches)==0:
        folder=store.folder(cid)
        record={"status":"NEEDS_RESEARCH","campaign":cid,"objective":objective,
                "missing":"A relevant sourced topic pack and its usable assets.","received":utc()}
        atomic_json(folder/"research-request.json",record)
        return record
    _,source,path,matched=max(matches,key=lambda x:x[0])
    brief=deepcopy(source)
    # An objective typed by the operator does not change the provenance of a rehearsal.
    kind = "TEST_BRIEF" if source.get("kind") == "TEST_BRIEF" else "OPERATOR_BRIEF"
    brief.update({"id":cid,"objective":objective,"kind":kind})
    if brand:
        brief["brand"]=load_json(brand)
    source_hash = digest(source)
    if kind == "TEST_BRIEF":
        # Older intakes relabeled fixtures. Correct only an exact match with its original retrieval receipt.
        old_hash = digest({**brief, "kind": "OPERATOR_BRIEF"})
        with store.tx():
            corrected = store.db.execute(
                "UPDATE campaign SET brief=?, brief_hash=? WHERE id=? AND brief_hash=? "
                "AND EXISTS(SELECT 1 FROM event WHERE campaign=? AND kind='research.retrieved' "
                "AND json_extract(payload,'$.source_hash')=?)",
                (json_text(brief), digest(brief), cid, old_hash, cid, source_hash))
            if corrected.rowcount:
                store.event(cid, "research.fixture_restored", {"source_hash": source_hash})
    register(store,brief)
    angle=next((a["id"] for a in brief["angles"] if a["id"] in objective_words),brief["angles"][0]["id"])
    rid=plan(store,cid,angle)
    receipt={"campaign":cid,"version":rid,"status":"PLANNED","source_pack":Path(path).name,
             "source_hash":source_hash,"matched_terms":matched,"research":source["sources"]}
    atomic_json(store.folder(cid)/"research.json",receipt)
    with store.tx():
        payload = {"source_hash": source_hash, "terms": matched, "angle": angle}
        if not store.db.execute("SELECT 1 FROM event WHERE campaign=? AND kind='research.retrieved' AND payload=?",
                                (cid, json_text(payload))).fetchone():
            store.event(cid, "research.retrieved", payload)
    return receipt


def capacity(brief, start):
    targets=brief["targets"]
    anchor=date.fromisoformat(targets["start"])
    stop=date.fromisoformat(targets["end_exclusive"])
    if not anchor<=start<stop:
        raise ValueError("Weekly plan begins outside the campaign period.")
    limits=dict(targets["tiktok_allocation"])
    if sum(limits.values()) != targets["videos_per_month"]:
        raise ValueError("Channel allocation must match the original video count.")
    def month_after(d):
        year,month=d.year+(d.month==12),d.month%12+1
        return date(year,month,min(anchor.day,calendar.monthrange(year,month)[1]))
    period=anchor
    while month_after(period)<=start:
        period=month_after(period)
    rows=[]
    for offset in range(7):
        d=start+timedelta(days=offset)
        if d>=stop:break
        end=month_after(period)
        if d>=end:
            period=end
            end=month_after(period)
        day=(d-period).days
        span=(end-period).days
        def slots(quota):
            return ((day+1)*quota)//span-(day*quota)//span
        rows.append({"day":d.isoformat(),"original_videos":{k:slots(v) for k,v in limits.items()},
                     "written_posts_shared":slots(targets["written_posts_shared_per_month"])})
    return {"from":start.isoformat(),"through":rows[-1]["day"],"state":"PROPOSED",
            "written_channels":targets["written_channels"],"period_basis":"month from campaign start","days":rows}
