"""Creative attention planning built on the finance scene and review contracts."""
import re

TREATMENTS = {
    "expectation_flip": "Contradict an expectation with source data and clear assumptions.",
    "predict_reveal": "Hold a grounded question through a natural pause, then answer on the spoken result.",
    "evidence_zoom": "Show context, expose the observed detail and return without losing labels.",
    "decompose": "Reveal verified contributors and recombine them on the conclusion.",
    "common_scale": "Compare like-for-like states with one matching scale, units and timing labels.",
    "mechanism": "Make the spoken relationship visible with a precise diagram.",
    "quiet_emphasis": "Lower visual or audio intensity without removing spoken information.",
    "audio_bridge": "Use a documented J/L cut with intelligible narration.",
    "gesture": "Bind the motion to the presenter's actual recorded gesture.",
    "pace_contrast": "Compress familiar parts and allow the new relationship time to read.",
    "callback": "Return to this episode's opening after the promise has been answered.",
    "humor": "Use creator-compatible humor only if the claim and tone remain clear.",
}
LEVELS = ("subtle", "medium", "primary")
ATTENTION = ("hook", "explain", "primary", "support", "breath", "payoff", "cta")
DIAGNOSTICS = {"fit":"demo", "contrast":"hook_pacing", "clarity":"demo",
               "recall":"hook_pacing", "polish":"motion_brand_broll", "branding":"motion_brand_broll"}
REVIEW_QUESTIONS = (
    "What was this passage explaining?",
    "What number or difference mattered?",
    "Was it an illustrative example or an observed result?",
    "Which passage needed a replay to understand?",
    "What drew your attention without helping you understand?",
)


def candidates(beats):
    """Nominate explainable beats from supplied source ranges. Human selection is separate."""
    result=[]
    for beat in beats:
        quote=beat.get("exact_quote","")
        start,end=beat.get("source_start"),beat.get("source_end")
        if not isinstance(quote,str) or not quote.strip() or type(start) not in (int,float) or type(end) not in (int,float) or not 0<=start<end:
            raise ValueError("Candidates need source-timed recorded words")
        labels=[]
        low=quote.casefold()
        if re.search(r"\b(?:nhưng|vẫn|ngược lại|tuy nhiên)\b",low):labels.append("contrast")
        if re.search(r"\d+(?:[,.]\d+)?\s*(?:%|triệu|tỷ|r\b|lệnh)",low):labels.append("quantity")
        if beat.get("observed_action") is True:labels.append("observed action")
        if beat.get("observed_gesture") is True:labels.append("observed gesture")
        if labels:
            result.append({"scene_id":beat.get("scene_id"),"exact_quote":quote,"source_start":start,"source_end":end,
                           "candidate_reasons":labels,"selected":False})
    return result


def validate(doc):
    """No default quota. Legacy scene contracts may omit the creative layer."""
    if "moments" not in doc and "attention_plan" not in doc:
        return
    from finance_contract import _hash, _list, _obj, _range, _text, _ids
    scenes={s["scene_id"]:s for s in doc["scenes"]}
    moments=_ids(_list(doc.get("moments"),"moments"),"moment_id")
    plan=_list(doc.get("attention_plan"),"attention plan")
    last=-1
    seen=set()
    for beat in plan:
        beat=_obj(beat,"attention beat")
        s=scenes.get(beat.get("scene_id"))
        if not s or beat.get("stage") not in ATTENTION or s["scene_id"] in seen:
            raise ValueError("Each attention beat needs a different current scene and a valid stage")
        if s["recording"]["source_start"]<last:
            raise ValueError("Attention beats must follow the episode's source chronology")
        seen.add(s["scene_id"])
        last=s["recording"]["source_start"]
    if set(scenes)!=seen:
        raise ValueError("Cover every scene in the attention plan, including calm passages")
    for m in moments.values():
        s=scenes.get(m.get("scene_id"))
        if not s:
            raise ValueError("A moment must belong to a current scene")
        src=_obj(m.get("source"),"moment source")
        expected=s["recording"]
        if (m.get("episode_id")!=doc["source"]["asset_id"]
                or src.get("recording_id")!=expected["asset_id"]
                or _hash(src.get("recording_hash"))!=expected["sha256"]):
            raise ValueError("A moment cannot reuse another episode or take")
        a,b=_range(src.get("source_start"),src.get("source_end"),"moment source")
        if not expected["source_start"]<=a<b<=expected["source_end"]:
            raise ValueError("Moment source range must be contained in its scene")
        quote=_text(src.get("exact_quote"),"moment quote")
        if " ".join(quote.split()) not in " ".join(expected["exact_quote"].split()):
            raise ValueError("Use a verbatim quote within the chosen scene")
        anchor=_text(src.get("word_or_action_anchor"),"moment anchor")
        if anchor not in {row["id"] for row in s["timing"]["anchors"]}:
            raise ValueError("Bind the creative moment to a scene anchor")
        intent=_obj(m.get("editorial_intent"),"moment intent")
        for k in ("viewer_question","key_insight","why_this_deserves_emphasis","expected_takeaway"):
            _text(intent.get(k),k)
        _list(intent.get("forbidden_implications"),"forbidden implications")
        c=_obj(m.get("creative"),"creative")
        if c.get("treatment") not in TREATMENTS or c.get("intensity") not in LEVELS:
            raise ValueError("Choose a known creative treatment and intensity")
        for k in ("contrast_with_previous_beat","focal_point","setup","reveal","readable_hold","exit"):
            _text(c.get(k),k)
        pay=scenes.get(c.get("payoff_scene_id"))
        if not pay or pay["recording"]["source_end"]<b:
            raise ValueError("The payoff must be in the same episode and no earlier than this moment")
        if c["treatment"]=="callback":
            earlier=scenes.get(c.get("callback_scene_id"))
            if not earlier or earlier["role"]!="hook" or earlier["recording"]["source_end"]>a:
                raise ValueError("A callback must refer to this episode's earlier hook")
        if c["treatment"]=="gesture" and src.get("observed_gesture") is not True:
            raise ValueError("Use a gesture treatment only for a recorded gesture")
        if c["treatment"]=="humor" and c.get("creator_approved_humor") is not True:
            raise ValueError("Creator approval is required for the humor treatment")
        if c.get("treatment")=="common_scale":
            _text(c.get("comparison_unit"),"comparison unit")
            _text(c.get("comparison_scale"),"shared scale")
        has_frame=c.get("reveal_output_frame") is not None
        has_onset=c.get("reveal_after_source_pts") is not None
        if has_frame!=has_onset:
            raise ValueError("Declare both the reveal frame and the final spoken timestamp")
        if has_frame and (type(c["reveal_output_frame"]) is not int or c["reveal_output_frame"]<0
                          or type(c["reveal_after_source_pts"]) not in (int,float)
                          or not a<c["reveal_after_source_pts"]<b):
            raise ValueError("Use a reveal frame and a final spoken timestamp within the moment")
        audio=_obj(m.get("audio"),"moment audio plan")
        span=audio.get("voice_protection_span")
        if not isinstance(span,list) or len(span)!=2:
            raise ValueError("Specify a start and end for voice protection")
        voice_a,voice_b=_range(*span,"voice protection")
        if not expected["source_start"]<=voice_a<voice_b<=expected["source_end"]:
            raise ValueError("Protect a real spoken span inside this scene")
        _text(audio.get("music_behavior"),"music behavior")
        _text(audio.get("sfx_intent"),"SFX intent or declared silence")
        if audio.get("cue_id") is not None:
            cue=next((i for i in s.get("audio",{}).get("cues",[]) if i["id"]==audio["cue_id"]),None)
            if not cue or cue["output_frame"]!=audio.get("target_output_frame"):
                raise ValueError("Moment SFX must bind to this scene's output cue")
        if has_frame and audio.get("cue_id") is not None and audio["target_output_frame"]!=c["reveal_output_frame"]:
            raise ValueError("A reveal cue must share the intended reveal frame")
        fall=_obj(m.get("fallback"),"moment fallback")
        for k in ("simpler_treatment","trigger"):
            _text(fall.get(k),k)


def findings(doc, assessment, add, observed, scenes):
    """Attach diagnostics to the existing finance evaluation. They add no rubric weights."""
    diagnostics={}
    observations=assessment.get("moments",{})
    for m in doc.get("moments",[]):
        s=scenes[m["scene_id"]];key=m["moment_id"];c=m["creative"]
        diagnostics[key]={}
        review=observations.get(key,{})
        for name,group in DIAGNOSTICS.items():
            row=review.get(name,{})
            score=row.get("score")
            status="UNKNOWN"
            if type(score) is int and 0<=score<=4 and observed(row):
                status="PASS" if score>=3 else "FAIL"
            diagnostics[key][name]={"status":status,"rubric_group":group,"score":score if status!="UNKNOWN" else None}
            if status!="PASS":
                add("creative_"+group,status,s,f"Moment {key}: {name} needs exact-master evidence or revision.",
                    "Inspect the complete sequence in context; adjust only the relevant treatment.",
                    evidence=row or None)
        if review.get("hold_readable") is False:
            add("creative_motion_brand_broll","FAIL",s,f"Moment {key}: the result cannot be read in the available hold.",
                "Hold the result through the spoken conclusion.",evidence=review.get("hold_observation"))
        if review.get("overshoots"):
            for sample in review["overshoots"]:
                if observed(sample) and sample.get("claim_id") in s["meaning"]["claim_ids"]:
                    expected=next((x.get("calculation",{}).get("shown") for x in doc["claims"] if x["claim_id"]==sample["claim_id"]),None)
                    if expected is not None and sample.get("shown")!=expected:
                        add("numeric","FAIL",s,f"Moment {key} shows the wrong value during the animation.",
                            "Avoid overshoot; keep displayed values bound to the verified number.",evidence=sample)
        if c["treatment"]=="evidence_zoom" and s["visual"]["evidence_type"]!="actual":
            add("evidence_role","FAIL",s,"Evidence zoom requires a verified actual source.",
                "Use an explanatory diagram or describe the shot as contextual.")
    return diagnostics


def recipe(moment):
    """Return only cross-episode rules. No quote, geometry, evidence, offer, or anchor."""
    c=moment["creative"]
    return {"schema":"thc-creative-treatment/1","treatment":c["treatment"],
            "intensity":c["intensity"],"rule":TREATMENTS[c["treatment"]],
            "phases":["setup","enter","reveal","readable_hold","exit"]}

