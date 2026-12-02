
"""QuanTechCap's versioned editorial rules and lexical retrieval for Cutroom."""
import json
import re
import unicodedata
from pathlib import Path

POLICY_ID="quantechcap-keywords-v2"
RULES=(
    "Use presenter voice only in the bound opening. Exclude logo, coin and transition effects in that range.",
    "Read the entire timed phrase, including negation and conditions. Each visual needs a matching action and role.",
    "Prefer this episode's real footage for observed actions. Illustrated presenters cannot establish observed proof.",
    "For a counterpoint image, keep the narrated negation legible from the first displayed frame.",
    "Scale uniformly and verify that the face, hands or target remain inside the approved phone crop.",
)

def normalized(text):
    return " ".join(unicodedata.normalize("NFC",text).casefold().split())

def active(root,collection):
    if normalized(collection).split(" · ",1)[0]!="quantechcap":
        return None
    file=Path(root)/"finance-style"/"quantechcap.json"
    if not file.is_file():
        return None
    policy=json.loads(file.read_text(encoding="utf-8"))
    if policy.get("id")!=POLICY_ID or policy.get("hook_audio")!="voice_only":
        raise ValueError("Unknown QuanTechCap policy version")
    return POLICY_ID

def retrieve(paths,query,limit=4):
    from asset_retrieval import query_vector
    text=normalized(query)
    vector=query_vector(text)
    scored=[]
    seen=set()
    for file in paths:
        for raw in file.read_text(encoding="utf-8-sig").splitlines():
            if not raw.strip():
                continue
            row=json.loads(raw)
            key=row["id"]
            if key in seen:
                raise ValueError(f"Duplicate RAG entry {key}")
            seen.add(key)
            terms=query_vector(row["keywords"])
            similarity=sum(value*terms.get(k,0) for k,value in vector.items())
            if similarity>0:
                priority=.22 if row.get("priority")=="current" else 0
                scored.append((-(similarity+priority),key,row))
    return [row for _,_,row in sorted(scored)[:max(1,min(12,limit))]]

def _finite_box(box):
    return (isinstance(box,list) and len(box)==4 and all(type(x) in (int,float) and 0<=x<=1 for x in box)
            and min(box[2:])>0 and box[0]+box[2]<=1.000001 and box[1]+box[3]<=1.000001)

def validate(doc):
    policy=doc.get("editorial_policy")
    if policy is None:
        return
    if policy!=POLICY_ID:
        raise ValueError("Unknown finance editorial policy")
    for scene in doc["scenes"]:
        visual=scene["visual"]
        if visual["evidence_type"]=="presenter":
            continue
        row=visual.get("keyword_binding")
        if not isinstance(row,dict):
            raise ValueError(f"{scene['scene_id']}: attach a spoken-phrase and action binding")
        for key in ("quote","anchor_id","depicted_action","semantic_relation","fit_mode","human_subject"):
            if not isinstance(row.get(key),str) or not row[key].strip():
                raise ValueError(f"{scene['scene_id']}: keyword binding requires {key}")
        if normalized(row["quote"]) not in normalized(scene["recording"]["exact_quote"]):
            raise ValueError("The keyword is not part of this scene's recorded words")
        anchor=next((x for x in scene["timing"]["anchors"] if x["id"]==row["anchor_id"]),None)
        if anchor is None:
            raise ValueError("Attach the visual to a current source/output anchor")
        if row["semantic_relation"] not in ("literal","mechanism","context","counterpoint"):
            raise ValueError("Declare how the image relates to the narration")
        if row["semantic_relation"]=="counterpoint":
            overlay=row.get("concurrent_overlay",{})
            label=overlay.get("text","") if isinstance(overlay,dict) else ""
            if (not isinstance(label,str) or not re.search(r"\b(không|chưa|chẳng)\b",normalized(label))
                    or overlay.get("frame")!=anchor["output_frame"]):
                raise ValueError("A counterpoint needs visible negation on the same frame as the picture")
        if row["fit_mode"] not in ("cover","contain") or not _finite_box(row.get("protected_roi")):
            raise ValueError("Use a uniform crop with a valid protected subject or action region")
        if row["human_subject"] not in ("none","actor_in_real_footage","presenter"):
            raise ValueError("Declare whose image is used in the visual")
        if row.get("generated") is True:
            refs=row.get("identity_reference_hashes",[])
            if visual["evidence_type"]=="actual":
                raise ValueError("A generated picture cannot establish observed action")
            if row["human_subject"] not in ("none","presenter"):
                raise ValueError("Generated images with people must use the presenter as the focal subject")
            if row["human_subject"]=="presenter" and (
                not isinstance(refs,list) or any(
                    not isinstance(x,str) or not re.fullmatch(r"[0-9a-f]{64}",x) for x in refs) or len(set(refs))<2):
                raise ValueError("Bind a real presenter frame and an approved look for the generated visual")

def check_hook(doc,plan,clock,fps,add):
    if doc.get("editorial_policy")!=POLICY_ID:
        return
    for scene in doc["scenes"]:
        if scene["role"]!="hook":
            continue
        r=scene["recording"]
        lo,hi=round(r["source_start"]*fps),round(r["source_end"]*fps)
        for source_a,source_b,output_a in clock:
            start,end=max(source_a,lo),min(source_b,hi)
            if end<=start:
                continue
            first=output_a+start-source_a
            after=output_a+end-source_a
            for cue in plan.get("finance_native_cues",[]):
                a=cue.get("start_frame",cue["frame"])
                b=cue.get("end_frame",cue["frame"]+1)
                if a<after and b>first:
                    add("speech_audio","FAIL",scene,
                        f"QuanTechCap voice-only hook overlaps cue {cue['id']}.",
                        "Mute the cue within the hook, preserving the voiced opening and later demo cues.",
                        evidence=cue)

