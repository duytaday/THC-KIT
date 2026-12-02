"""Source-bound finance contracts and acceptance checks for native Cutroom renders."""
import copy
import hashlib
import json
import math
from decimal import Decimal, InvalidOperation
from pathlib import Path

import finance_moments
import finance_rules
from revisions import Conflict, digest

POLICY = "thc-finance/1"
FIT = ("concept", "subject", "facts", "evidence_role", "timing", "explanatory_value")
WEIGHTS = {"finance": 15, "quant": 15, "risk": 10, "charts": 10, "demo": 15,
           "hook_pacing": 10, "motion_brand_broll": 10, "captions": 5, "audio": 7, "cta": 3}
GATES = ("numeric", "evidence_role", "claim_support", "charts", "demo_anchors",
         "speech_audio", "render_integrity", "locks")
ROLES = ("hook", "demo", "illustration", "broll", "cta", "presenter")
STYLE_KEYS = ("style", "fit", "caption_position", "motion_profile", "motion_intensity",
              "music_mode", "music_track", "music_gain_db", "brand_logo", "brand_clip")
EDITORIAL_RULES = (
    "Use exact spoken quotes and native source timestamps; keep negation, quantities and conditions.",
    "Open with one grounded question or contrast and name its later payoff.",
    "Show before, action or mechanism, after and meaning. Reserve actual proof for observed footage.",
    "Select contextual B-roll only after checking concept, subject, data, evidence role, time and added value.",
    "Keep chart scale, units and baselines stable. Reveal verified values on the correct spoken beat.",
    "Preserve safe areas, locked style, readable holds and presenter gestures.",
    "Anchor clicks to real actions and verify audibility and dialogue on the encoded mix.",
    "Use one creator-approved CTA. Keep editorial notes in metadata.",
)


def _obj(value, name):
    if not isinstance(value, dict):
        raise ValueError(f"{name} must be an object")
    return value


def _list(value, name):
    if not isinstance(value, list):
        raise ValueError(f"{name} must be an array")
    return value


def _text(value, name):
    if not isinstance(value, str) or not value.strip() or len(value) > 4000:
        raise ValueError(f"{name} needs explicit text")
    return value.strip()


def _num(value, name):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError(f"{name} needs a finite number")
    return value


def _hash(value):
    if not isinstance(value, str) or len(value) != 64 or any(c not in "0123456789abcdef" for c in value):
        raise ValueError("Use a lowercase SHA-256 digest")
    return value


def _file_hash(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _range(a, b, name):
    if not 0 <= _num(a, name) < _num(b, name):
        raise ValueError(f"Invalid {name} interval")
    return [a, b]


def _ids(rows, identifier):
    found = {}
    for r in rows:
        key = _text(_obj(r, identifier).get(identifier), identifier)
        if key in found:
            raise ValueError(f"Duplicate {identifier}: {key}")
        found[key] = r
    return found


def _rect(coords):
    if not isinstance(coords, list) or len(coords) != 4:
        raise ValueError("Region must be [x,y,width,height] normalized to the canvas")
    x, y, w, h = (_num(v, "region coordinate") for v in coords)
    if x < 0 or y < 0 or w <= 0 or h <= 0 or x+w > 1 or y+h > 1:
        raise ValueError("Region is outside the output canvas")
    return x,y,w,h


def collision(a, b):
    x,y,w,h = _rect(a)
    X,Y,W,H = _rect(b)
    return max(x,X) < min(x+w,X+W) and max(y,Y) < min(y+h,Y+H)


def arithmetic(check):
    """Compare a displayed result against explicit operands. Never infer market facts."""
    try:
        values = [Decimal(str(_num(x, "arithmetic operand"))) for x in _list(check.get("inputs"), "inputs")]
        op = check.get("operation")
        if op == "percentage_points" and len(values) == 2:
            actual = values[0]-values[1]
        elif op == "percent_change" and len(values) == 2 and values[0] != 0:
            actual = (values[1]/values[0]-1)*100
        elif op == "apply_percent" and len(values) == 2:
            actual = values[0]*(1+values[1]/100)
        elif op == "compound" and len(values) == 3 and values[2] == int(values[2]) and 0 <= values[2] <= 300:
            actual = values[0]*(1+values[1]/100)**int(values[2])
        elif op == "expectancy" and len(values) == 3 and 0 <= values[0] <= 100 and min(values[1:]) >= 0:
            p=values[0]/100
            actual = p*values[1]-(1-p)*values[2]
        else:
            raise ValueError("Unsupported arithmetic inputs")
        precision = check.get("decimals", 2)
        if type(precision) is not int or not 0 <= precision <= 6:
            raise ValueError("Use an explicit displayed precision between 0 and 6")
        shown = Decimal(str(_num(check.get("shown"), "displayed value")))
        return actual.quantize(Decimal(1).scaleb(-precision)) == shown
    except (InvalidOperation, OverflowError) as error:
        raise ValueError("Invalid arithmetic claim") from error


def validate(doc):
    """Validate the document shape without accepting producer assertions as evidence."""
    doc=_obj(doc,"Finance contract")
    if doc.get("schema") != POLICY or doc.get("profile") not in ("explainer","strategy"):
        raise ValueError("Choose thc-finance/1 with a controller-fixed explainer or strategy profile")
    source=_obj(doc.get("source"),"source")
    _text(source.get("asset_id"),"source asset")
    _hash(source.get("sha256"))
    claims=_ids(_list(doc.get("claims"),"claim ledger"),"claim_id")
    scenes=_ids(_list(doc.get("scenes"),"scenes"),"scene_id")
    if not scenes:
        raise ValueError("An episode needs timecoded scenes")
    for c in claims.values():
        _text(c.get("statement"),"claim statement")
        _text(c.get("unit"),"claim unit")
        _text(c.get("timeframe"),"claim timeframe")
        if c.get("class") not in ("live","paper","backtest","hypothetical","concept"):
            raise ValueError("Declare the claim's evidence class")
        _list(c.get("assumptions"),"claim assumptions")
        if "calculation" in c:
            arithmetic(_obj(c["calculation"],"calculation"))
        if c.get("strategy_performance") and doc["profile"] != "strategy":
            raise ValueError("Strategy performance requires the quant/backtest rubric")
    for s in scenes.values():
        if s.get("role") not in ROLES:
            raise ValueError("Unknown finance scene role")
        r=_obj(s.get("recording"),"scene recording")
        _range(r.get("source_start"),r.get("source_end"),"recording")
        _text(r.get("exact_quote"),"exact quote")
        if r.get("asset_id") != source["asset_id"] or r.get("sha256") != source["sha256"]:
            raise ValueError("Scene recording belongs to a different take")
        m=_obj(s.get("meaning"),"scene meaning")
        for k in ("concept","target_understanding"):
            _text(m.get(k),k)
        _list(m.get("forbidden_implications"),"forbidden implications")
        if set(_list(m.get("claim_ids"),"scene claims"))-set(claims):
            raise ValueError("Scene cites an unknown claim")
        v=_obj(s.get("visual"),"scene visual")
        if v.get("evidence_type") not in ("actual","simulated","illustrative","contextual","presenter"):
            raise ValueError("Declare visual evidence type")
        if v["evidence_type"]!="presenter":
            for k in ("concept","component_id","component_version","runtime","initial_state",
                      "action_or_transformation","final_state","selection_reason"):
                _text(v.get(k),k)
            payload=_obj(v.get("payload"),"visual payload")
            for reveal in _list(payload.get("numeric_reveals",[]),"numeric reveals"):
                if reveal.get("claim_id") not in claims or "calculation" not in claims[reveal["claim_id"]]:
                    raise ValueError("A numeric reveal requires a calculated claim")
                _num(reveal.get("shown"),"shown number")
                if type(reveal.get("output_frame")) is not int or reveal["output_frame"]<0:
                    raise ValueError("A reveal needs an output frame")
        elif s["role"]!="presenter":
            _text(_obj(s.get("fallback"),"presenter fallback").get("reason"),"fallback reason")
        timing=_obj(s.get("timing"),"scene timing")
        for key in ("entry","emphasis","readable_hold","exit"):
            _text(timing.get(key),key)
        for a in _list(timing.get("anchors"),"anchors"):
            _text(a.get("id"),"anchor id")
            if not r["source_start"] <= _num(a.get("source_pts"),"source PTS") < r["source_end"]:
                raise ValueError("Anchor lies outside its narrated scene")
            if type(a.get("output_frame")) is not int or a["output_frame"] < 0:
                raise ValueError("Anchor requires an output frame")
        _ids(timing["anchors"],"id")
        l=_obj(s.get("layout",{}),"layout")
        for box in [l[k] for k in ("presenter_region","visual_region","caption_region") if k in l]:
            _rect(box)
        for box in _list(l.get("protected_regions",[]),"protected regions"):
            _rect(box)
        a=_obj(s.get("audio",{}),"audio")
        for cue in _list(a.get("cues",[]),"audio cues"):
            for k in ("id","intent","anchor","asset","version","envelope"):
                _text(cue.get(k),k)
            _num(cue.get("gain_db"),"cue gain")
            if type(cue.get("output_frame")) is not int or cue["output_frame"] < 0:
                raise ValueError("Cue needs an output frame")
            if cue.get("kind","impact") not in ("impact","click","transition"):
                raise ValueError("Unknown cue kind")
            if cue.get("kind")=="transition":
                limits=cue.get("lead_frames")
                if not isinstance(limits,list) or len(limits)!=2 or not all(type(i) is int for i in limits) or not -90<=limits[0]<=limits[1]<=0:
                    raise ValueError("Declare the intentional transition lead in output frames")
    finance_moments.validate(doc)
    finance_rules.validate(doc)
    return doc


def prompt_request(doc, locked_style, *, dynamic=None):
    """Deterministic agent packet. It does not call a provider or claim a cache hit."""
    validate(doc)
    prefix={"policy":POLICY,"rules":EDITORIAL_RULES,"rubric":WEIGHTS,"fit":FIT,
            "tools":{"contract_schema": POLICY, "source_clock": "native keep spans"},
            "locked_style":locked_style,
            "creative":{"treatments":finance_moments.TREATMENTS,"intensities":finance_moments.LEVELS,
                        "diagnostics":finance_moments.DIAGNOSTICS,"review_questions":finance_moments.REVIEW_QUESTIONS}}
    if doc.get("editorial_policy"):
        prefix["editorial_policy"]={"id":finance_rules.POLICY_ID,"rules":finance_rules.RULES}
    prefix_text=json.dumps(prefix,sort_keys=True,ensure_ascii=False,separators=(",",":"))
    suffix={"profile":doc["profile"],"source":doc["source"],"claims":doc["claims"],
            "scenes":doc["scenes"],"attention_plan":doc.get("attention_plan",[]),
            "moments":doc.get("moments",[]),"episode_data":dynamic or {}}
    return {"prefix":prefix_text,"prefix_sha256":hashlib.sha256(prefix_text.encode()).hexdigest(),
            "episode_data":suffix,"provider_cache_hit":None}


def plan_variants(contracts):
    names=tuple(contracts)
    if names not in (("A","B"),("A","B","C")):
        raise ValueError("Supply ordered alternatives A/B or A/B/C")
    def scope(d):
        validate(d)
        return digest({"source":d["source"],"profile":d["profile"],"claims":d["claims"],
                       "scope":[[s["scene_id"],s["role"],s["recording"],s["meaning"]] for s in d["scenes"]]})
    key=scope(contracts["A"])
    if any(scope(d)!=key for d in contracts.values()):
        raise ValueError("Alternatives must carry the same facts and complete scene scope")
    return {"scope_sha256":key,"candidates":{k:digest(d) for k,d in contracts.items()},
            "selection":None,"status":"NEEDS_REVIEW"}


def changed_scenes(previous, current):
    if (previous["source"]!=current["source"]
            or previous.get("editorial_policy")!=current.get("editorial_policy")):
        return sorted({s["scene_id"] for d in (previous,current) for s in d["scenes"]})
    def scene_dependencies(doc):
        return {s["scene_id"]:digest([s,
                    [m for m in doc.get("moments",[]) if m["scene_id"]==s["scene_id"]],
                    [b for b in doc.get("attention_plan",[]) if b["scene_id"]==s["scene_id"]]])
                for s in doc["scenes"]}
    before=scene_dependencies(previous)
    after=scene_dependencies(current)
    if previous["claims"]!=current["claims"] or previous["profile"]!=current["profile"]:
        return sorted(set(before)|set(after))
    return sorted(k for k in set(before)|set(after) if before.get(k)!=after.get(k))


def _clock(plan,duration,fps):
    spans=plan.get("keep") or [[0,duration]]
    result=[]
    offset=0
    for a,b in spans:
        a,b=round(a*fps),round(b*fps)
        if not 0<=a<b<=round(duration*fps) or result and result[-1][1]>a:
            raise ValueError("Invalid native source clock")
        result.append((a,b,offset));offset+=b-a
    return result


def _point(clock,pts,fps):
    frame=round(pts*fps)
    return next((o+frame-a for a,b,o in clock if a<=frame<b),None)


def inspect(doc, plan, duration, fps=30, *, revision=None, master=None, assessment=None, technical=None):
    """Produce actual findings. A planner's text cannot declare PASS for its own visuals."""
    validate(doc)
    clock=_clock(plan,duration,fps)
    scenes={s["scene_id"]:s for s in doc["scenes"]}
    findings=[]
    def add(gate,status,scene,observation,remedy,*,evidence=None,claim=None):
        r=scene.get("recording",{}) if scene else {}
        a=r.get("source_start")
        findings.append(dict(scene_id=scene["scene_id"] if scene else None,claim_id=claim,
            criterion=gate,status=status,severity="critical" if status=="FAIL" else "unverified",
            source_seconds=a,output_frame=_point(clock,a,fps) if a is not None else None,
            revision=revision,master_sha256=master,observation=observation,
            evidence=evidence,remedy=remedy,recheck=["affected scene","exact master QC","full 1x review"]))

    assessments=assessment or {}
    valid_master=bool(master and assessments.get("master_sha256")==master and
                      assessments.get("revision")==revision and assessments.get("origin")=="human")
    if not valid_master:
        assessments={}
    for c in doc["claims"]:
        if "calculation" in c and not arithmetic(c["calculation"]):
            add("numeric","FAIL",None,"Displayed number does not match the declared arithmetic.",
                "Correct the result, units or inputs.",evidence=c["calculation"],claim=c["claim_id"])
        if c["class"] in ("backtest","live","paper") and not c.get("evidence"):
            add("claim_support","UNKNOWN",None,"Performance claim lacks attributable evidence.",
                "Bind the data, date, assumptions and method to this claim.",claim=c["claim_id"])
        if c.get("strategy_performance"):
            required={"signal_execution","costs","oos","leakage","trials","data_lineage","uncertainty"}
            if not required <= set(c.get("methodology",{})):
                add("claim_support","UNKNOWN",None,"Quant methodology is incomplete.",
                    "Supply methodology evidence for this performance claim.",claim=c["claim_id"])
    claims={c["claim_id"]:c for c in doc["claims"]}
    by_visual={q.get("id"):q for q in plan.get("proof",[]) if q.get("id")}
    for q in plan.get("motion_specs",[]):
        if q.get("id"):by_visual[q["id"]]=q
    declared=set()
    if not any(s["role"]=="hook" for s in scenes.values()):
        add("hook_payoff","UNKNOWN",None,"No hook is declared.","Ground a single question in the first three seconds.")
    if not any(s["role"]=="cta" for s in scenes.values()):
        add("cta","UNKNOWN",None,"No episode-specific CTA is declared.","Get approval or keep a draft.")
    total_frames=sum(b-a for a,b,_ in clock)
    def observed(row):
        return (isinstance(row,dict) and type(row.get("frame")) is int
                and 0<=row["frame"]<total_frames and isinstance(row.get("evidence"),str)
                and bool(row["evidence"].strip()))
    fit_rows=assessments.get("semantic_fit",{})
    resolved_audio={c["id"]:c for c in plan.get("finance_native_cues",[])}
    for s in scenes.values():
        role=s["role"];v=s["visual"];r=s["recording"];clocked=s["timing"]["anchors"]
        if not any(a<=round(r["source_start"]*fps)<round(r["source_end"]*fps)<=b for a,b,_ in clock):
            add("demo_anchors","FAIL",s,"Source scene was trimmed or crosses changed kept spans.",
                "Re-anchor the quote, crop, events and SFX on this edit clock.")
        if role=="hook":
            payoff=scenes.get(s.get("payoff_scene"))
            if not payoff or payoff["recording"]["source_start"]<=r["source_start"]:
                add("hook_payoff","FAIL",s,"Hook has no later payoff scene.","Link the scene that answers this episode’s question.")
        if role=="cta":
            cta=s.get("cta",{})
            if not cta.get("approved_action") or not cta.get("destination"):
                add("cta","UNKNOWN",s,"CTA action or destination has not been approved.",
                    "Get episode-specific approval or leave a draft.")
            elif cta.get("episode_id")!=doc["source"]["asset_id"] or cta.get("action")!=cta.get("approved_action"):
                add("cta","FAIL",s,"CTA uses a different episode or unapproved action.",
                    "Replace it with this episode's approved copy and destination.")
        for a in clocked:
            actual=_point(clock,a["source_pts"],fps)
            if actual!=a["output_frame"]:
                add("demo_anchors","FAIL",s,"Declared output frame does not match native source mapping.",
                    "Re-map this source cue.",evidence={"id":a["id"],"actual_frame":actual,"declared_frame":a["output_frame"]})
        layout=s.get("layout",{})
        if layout.get("visual_region"):
            protected=layout.get("protected_regions",[])+[layout[k] for k in ("caption_region","presenter_region") if k in layout]
            if any(collision(layout["visual_region"],q) for q in protected):
                add("charts","FAIL",s,"Planned visual overlaps a protected location.",
                    "Move or resize the insert before rendering.")
        if v["evidence_type"]!="presenter":
            cid=v["component_id"];declared.add(cid);binding=by_visual.get(cid)
            for reveal in v.get("payload",{}).get("numeric_reveals",[]):
                c=claims[reveal["claim_id"]]
                expected=c["calculation"]["shown"]
                if reveal["shown"]!=expected or reveal.get("baseline")!=c["calculation"]["inputs"][0]:
                    add("numeric","FAIL",s,"The displayed value or baseline differs from the bound claim.",
                        "Bind the chart value and baseline to the verified arithmetic.",
                        evidence=reveal,claim=c["claim_id"])
                if reveal["output_frame"] not in {a["output_frame"] for a in clocked}:
                    add("demo_anchors","FAIL",s,"Numeric reveal is outside the accepted cue frames.",
                        "Anchor the displayed result to this episode's voice.",evidence=reveal)
            if v["concept"]!=s["meaning"]["concept"]:
                add("semantic_fit","FAIL",s,"Visual concept differs from the recorded beat.",
                    "Use a matching diagram or keep the presenter.")
            if v.get("implies_actual") and v["evidence_type"]!="actual":
                add("evidence_role","FAIL",s,"An illustrative or simulated visual is presented as actual evidence.",
                    "Replace it or separate explanation from proof.")
            if v.get("contains_unrelated_pnl"):
                add("evidence_role","FAIL",s,"B-roll exposes unrelated PnL as apparent proof.",
                    "Crop safely or replace the clip with a contextual visual.")
            if not binding:
                add("render_integrity","UNKNOWN",s,"The component is absent from the native render plan.",
                    "Bind an installed component to the edit, or use a presenter fallback.")
            for criterion in FIT:
                observation=fit_rows.get(s["scene_id"],{}).get(criterion,{})
                status=observation.get("status","UNKNOWN")
                if status!="PASS" or not observed(observation):
                    add("semantic_fit","FAIL" if status=="FAIL" else "UNKNOWN",s,
                        f"Semantic fit has no passing observation for {criterion}.",
                        "Check this insert against the exact current master and narration.",
                        evidence=observation or None)
        if role=="demo" and s.get("requires_actual"):
            proof=v.get("proof",{})
            demanded=("asset_id","sha256","source_range","target","pre_state","action_pts","actual_result","result_pts")
            if v["evidence_type"]!="actual" or not all(proof.get(k) is not None and proof.get(k)!="" for k in demanded):
                add("demo_anchors","UNKNOWN",s,"A required real action/result is missing.",
                    "Record the actual control, action and result; keep the presenter in draft.")
            elif proof.get("episode_id")!=doc["source"]["asset_id"]:
                add("demo_anchors","FAIL",s,"Proof is bound to a different episode.",
                    "Replace proof with this episode's recording.")
            else:
                native=by_visual.get(v["component_id"],{})
                bound=native.get("anchors") or {}
                lo,hi=_range(*proof["source_range"],"proof source")
                valid=(lo<=_num(proof["action_pts"],"action")<_num(proof["result_pts"],"result")<=hi
                       and bound.get("contact")==proof["action_pts"] and bound.get("result")==proof["result_pts"])
                if not valid:
                    add("demo_anchors","FAIL",s,"Proof's action and result differ from native observed anchors.",
                        "Bind before, contact and after using this take.")
        for cue in s.get("audio",{}).get("cues",[]):
            anchor=next((a for a in clocked if a["id"]==cue["anchor"]),None)
            window=cue.get("lead_frames",[-2,2]) if cue.get("kind")=="transition" else [-2,2]
            if not anchor or not window[0]<=cue["output_frame"]-anchor["output_frame"]<=window[1]:
                add("speech_audio","FAIL",s,"Cue falls outside its declared anchor window.",
                    "Move the cue without changing picture, chart or caption pins.",evidence={"cue":cue["id"]})
            heard=assessments.get("cues",{}).get(cue["id"],{})
            if "finance_native_cues" in plan:
                native=resolved_audio.get(cue["id"])
                if native is None:
                    add("speech_audio","UNKNOWN",s,"The cue is absent from the native mix plan.",
                        "Bind this cue to a rendered sound event.",evidence={"cue":cue["id"]})
                elif native["frame"]!=cue["output_frame"]:
                    add("speech_audio","FAIL",s,"The native audio event uses a different output frame.",
                        "Align the bound cue to the frame in the contract.",evidence=native)
            if heard.get("status")!="PASS" or not observed(heard):
                add("speech_audio","FAIL" if heard.get("status")=="FAIL" else "UNKNOWN",s,
                    "The cue's audibility and dialogue balance are unresolved.",
                    "Listen to the final mix; adjust or remove a masked cue.",evidence=heard or None)
    for cid in sorted(set(by_visual)-declared):
        add("semantic_fit","UNKNOWN",None,"The native plan contains a visual absent from the contract.",
            "Record its purpose, evidence role and semantic fit.",evidence={"component_id":cid})
    if valid_master:
        for sample in assessments.get("layout_samples",[]):
            s=scenes.get(sample.get("scene_id"))
            n=sample.get("frame")
            if not s or type(n) is not int or not 0<=n<sum(b-a for a,b,_ in clock):
                raise ValueError("Layout observation requires a current scene and actual master frame")
            if any(collision(sample["visual"],box) for box in sample["protected"]):
                add("charts","FAIL",s,"A sampled rendered frame overlaps protected content.",
                    "Correct the collision throughout the move.",evidence=sample)
    if not technical or technical.get("full_decode") is not True:
        add("render_integrity","UNKNOWN",None,"No complete decode evidence for the exact master.",
            "Run native file integrity QC.")
    gate_observations=assessments.get("gates",{})
    for name in GATES:
        item=gate_observations.get(name,{})
        if item.get("status")!="PASS" or not observed(item):
            add(name,"FAIL" if item.get("status")=="FAIL" else "UNKNOWN",None,
                f"No passing exact-master review for {name}.","Record a concrete timecoded observation.",
                evidence=item or None)
    applicable={k:v for k,v in WEIGHTS.items() if k!="quant" or doc["profile"]=="strategy"}
    ratings=assessments.get("ratings",{})
    scores={}
    for name in applicable:
        row=ratings.get(name,{})
        points=row.get("score")
        if type(points) is int and 0<=points<=4 and observed(row):
            scores[name]=points
    total=round(100*sum(scores.get(k,0)*v/4 for k,v in applicable.items())/sum(applicable.values()),2)
    for moment in doc.get("moments",[]):
        cut=moment["creative"]
        if "reveal_output_frame" in cut and cut["reveal_output_frame"] is not None:
            source_end=cut["reveal_after_source_pts"]
            earliest=next((o+math.ceil(source_end*fps)-a for a,b,o in clock
                           if a<=math.ceil(source_end*fps)<b),None)
            reveal=cut["reveal_output_frame"]
            scene=scenes[moment["scene_id"]]
            scene_end=_point(clock,scene["recording"]["source_end"]-1/fps,fps)
            if earliest is None or scene_end is None or not earliest<=reveal<=scene_end:
                add("demo_anchors","FAIL",scene,
                    f"Moment {moment['moment_id']} reveals outside the intended post-speech window.",
                    "Place the reveal and its cue after the complete phrase, inside the scene.",
                    evidence={"earliest_output_frame":earliest,"declared_output_frame":reveal})
    moments=finance_moments.findings(doc,assessments,add,observed,scenes)
    finance_rules.check_hook(doc,plan,clock,fps,add)
    failed=any(f["status"]=="FAIL" for f in findings)
    hard={"numeric","evidence_role","claim_support","charts","demo_anchors","speech_audio","render_integrity","locks"}
    blocked=any(f["status"]=="FAIL" and f["criterion"] in hard for f in findings)
    status=("BLOCKED" if blocked else "NEEDS_REVISION" if failed else
            "NEEDS_REVIEW" if findings or len(scores)<len(applicable) else
            "NEEDS_REVISION" if total<85 or min(scores.values())<3 else "NEEDS_REVIEW")
    eligible=bool(not findings and len(scores)==len(applicable) and total>=85 and min(scores.values())>=3)
    return {"schema":POLICY,"status":status,"eligible_for_native_review":eligible,
            "revision":revision,"master_sha256":master,"score":total,"ratings":scores,
            "missing_ratings":sorted(set(applicable)-set(scores)),"threshold_status":"provisional",
            "findings":findings,"moments":moments}


def snapshot_style(settings):
    return {k:settings.get(k) for k in STYLE_KEYS}


def dispatch(ws, request):
    """Use from both the authenticated local CLI bridge and the exclusive workspace session."""
    operation=request.get("operation")
    with ws.lock:
        if operation=="variants" and not request.get("job"):
            return plan_variants(request["alternatives"])
        if operation=="style":
            query=_text(request.get("query"),"editorial query")
            policy=finance_rules.active(ws.root,"QuanTechCap")
            if policy is None:
                raise ValueError("Install the QuanTechCap workspace style before retrieval")
            index=Path(ws.root)/"finance-style"/"quantechcap.jsonl"
            return {"policy":policy,"rules":finance_rules.RULES,
                    "retrieved":finance_rules.retrieve([index],query)}
        job=ws.data["jobs"][request["job"]]
        source=ws.data["assets"][job["id"]]
        existing=job.get("finance_contract")
        if operation in ("variants","choose"):
            ws.artifacts._check_job(job)
            if request.get("revision")!=job["revision"]:
                raise Conflict("Open the current revision before auditioning")
            auditions=ws.data.setdefault("finance_auditions",{})
            if operation=="variants":
                alternatives=request["alternatives"]
                result=plan_variants(alternatives)
                if alternatives["A"]["source"]!={"asset_id":job["id"],"sha256":_file_hash(source["path"])}:
                    raise Conflict("An audition must use this recording")
                key=digest([job["id"],job["revision"],result["candidates"]])
                if key not in auditions:
                    auditions[key]={**result,"job":job["id"],"revision":job["revision"],"alternatives":copy.deepcopy(alternatives)}
                    ws.save()
                return {"audition":key,**result,"selection":auditions[key]["selection"]}
            saved=auditions[request["audition"]]
            if saved["job"]!=job["id"] or saved["revision"]!=job["revision"]:
                raise Conflict("This audition belongs to another recording or revision")
            option=request.get("option")
            if option not in saved["candidates"]:
                raise ValueError("Choose a planned alternative")
            reviewer=_text(request.get("reviewer"),"audition reviewer")
            saved["selection"]={"option":option,"candidate_sha256":saved["candidates"][option],"reviewer":reviewer}
            ws.save()
            return {"status":"NEEDS_REVIEW","selection":saved["selection"],
                    "contract":copy.deepcopy(saved["alternatives"][option])}
        if operation=="plan":
            ws.artifacts._check_job(job)
            if request.get("revision")!=job["revision"]:
                raise Conflict("The finance plan changed; reopen the current revision")
            doc=copy.deepcopy(request["contract"])
            collection=job.get("collection")
            policy=finance_rules.active(ws.root,collection) if collection else None
            if policy:
                doc["editorial_policy"]=policy
            validate(doc)
            if doc["source"]!={"asset_id":job["id"],"sha256":_file_hash(source["path"])}:
                raise Conflict("Verify against the exact current recording")
            if any(s["recording"]["source_end"]>source["duration"]+1/30 for s in doc["scenes"]):
                raise ValueError("Finance scene exceeds the source recording")
            if existing and doc["profile"]!=existing["document"]["profile"]:
                raise Conflict("Keep the controller's rubric profile for this episode")
            if existing and existing["style"]!=snapshot_style(job["settings"]):
                raise Conflict("Locked finance style changed; restore the preset before remapping")
            revisions=existing["revision"] if existing else None
            if existing and digest(doc)==existing["sha256"] and revisions==job["revision"]:
                return {"status":"UNCHANGED","revision":revisions,"sha256":existing["sha256"]}
            invalidated=changed_scenes(existing["document"],doc) if existing else [s["scene_id"] for s in doc["scenes"]]
            job["revision"]+=1
            job["status"]="Draft"
            job["finance_contract"]={"document":doc,"sha256":digest(doc),"revision":job["revision"],
                 "style":snapshot_style(job["settings"]),"invalidated":invalidated}
            ws.save()
            return {"status":"NEEDS_REVIEW","revision":job["revision"],"sha256":digest(doc),
                    "invalidated":invalidated}
        if not existing:
            raise ValueError("Attach a finance contract to this recording first")
        if operation=="candidates":
            contract=existing["document"]
            if existing["revision"]!=job["revision"] or contract["source"]["sha256"]!=_file_hash(source["path"]):
                raise Conflict("Re-anchor moments on the current recording and revision")
            return {"source":contract["source"],"candidates":finance_moments.candidates(
                [{**s["recording"],"scene_id":s["scene_id"]} for s in contract["scenes"]]),
                "status":"NEEDS_REVIEW"}
        if operation=="packet":
            doc=existing["document"]
            dynamic=copy.deepcopy(_obj(request.get("episode_data",{}),"episode data"))
            if doc.get("editorial_policy"):
                path=Path(ws.root)/"finance-style"/"quantechcap.jsonl"
                spoken=" ".join(s["recording"]["exact_quote"] for s in doc["scenes"])
                if path.is_file():
                    dynamic["style_retrieval"]=finance_rules.retrieve([path],spoken)
            return prompt_request(doc,existing["style"],dynamic=dynamic)
        entry=ws.export(request["export"])
        if entry["job"]!=job["id"]:
            raise ValueError("This export is for a different recording")
        folder=Path(entry["folder"])
        export_doc=_load(folder/"finance-plan.json")
        if (existing["revision"]!=job["revision"] or entry["revision"]!=job["revision"]
                or export_doc["contract_sha256"]!=existing["sha256"]
                or entry["sha256"]!=_file_hash(folder/"edit.mp4")):
            raise Conflict("Finance plan or master is stale; render the current revision")
        if operation=="status":
            return _load(folder/"finance-evaluation.json")
        if operation=="save_treatment":
            evaluation=_load(folder/"finance-evaluation.json")
            native=_load(folder/"edit-review.json")
            signoff=next((row for row in reversed(native.get("reviews",[]))
                         if row.get("verdict")=="READY" and row.get("sha256")==entry["sha256"]),None)
            if (entry.get("verdict")!="READY" or not signoff or
                    not evaluation.get("eligible_for_native_review") or
                    evaluation.get("master_sha256")!=entry["sha256"] or
                    evaluation.get("revision")!=entry["revision"]):
                raise Conflict("Saving a treatment requires human approval of the current master")
            moment=next((m for m in export_doc["document"].get("moments",[])
                         if m["moment_id"]==request.get("moment_id")),None)
            if moment is None:
                raise ValueError("Choose a verified creative moment from this master")
            treatment=finance_moments.recipe(moment)
            key=digest([treatment,entry["sha256"],moment["moment_id"]])
            ws.data.setdefault("finance_treatments",{})[key]={
                "treatment":treatment,"approved_by":signoff["reviewer"],"export":entry["id"],
                "master_sha256":entry["sha256"]}
            ws.save()
            return {"id":key,"treatment":treatment}
        if operation!="assessment":
            raise ValueError("Unknown finance operation")
        assessment=_obj(request.get("assessment"),"assessment")
        if (assessment.get("master_sha256")!=entry["sha256"] or assessment.get("revision")!=entry["revision"]
                or assessment.get("origin") not in ("human","model")):
            raise ValueError("Assessment must bind to this exact export and revision")
        _text(assessment.get("reviewer"),"reviewer")
        result=assess_export(folder,entry,export_doc,assessment)
        if assessment["origin"]=="human":
            _save(folder/"finance-assessment.json",assessment)
            _save(folder/"finance-evaluation.json",result)
        else:
            _save(folder/"finance-model-observation.json",assessment)
        return result


def _load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _save(path,value):
    from engine import media
    media.write_json(path,value)


def before_render(record, revision, host, settings, plan, folder, transcript=None):
    if not record:
        return
    if record["revision"]!=revision:
        raise Conflict("Recut changed the finance revision; rebind scene clocks and cues")
    if record["style"]!=snapshot_style(settings):
        raise Conflict("The locked finance style was changed")
    doc=validate(record["document"])
    if doc["source"]["sha256"]!=_file_hash(host["path"]):
        raise Conflict("The finance recording changed; reassign its own proof")
    for scene in doc["scenes"]:
        v=scene["visual"]
        proof=v.get("proof",{})
        if scene.get("requires_actual") and v.get("evidence_type")=="actual" and proof.get("sha256"):
            native=next((q for q in plan.get("proof",[]) if q.get("id")==v.get("component_id")),None)
            if not native or not (native.get("file") and _file_hash(native["file"])==proof["sha256"]):
                raise Conflict("The video's native demo proof differs from the finance contract")
    transcript_matches={}
    if transcript and transcript.get("source_sha256")==doc["source"]["sha256"] and transcript.get("words"):
        import speech
        for scene in doc["scenes"]:
            r=scene["recording"]
            transcript_matches[scene["scene_id"]]=bool(speech.find(
                transcript["words"],r["exact_quote"],r["source_start"],r["source_end"]))
    from engine.enhance import events_for, sound_asset
    clock=[(a/30,b/30,o/30) for a,b,o in _clock(plan,host["duration"],30)]
    comparable={k:copy.deepcopy(plan.get(k,[])) for k in ("keep","proof","motion_specs")}
    comparable["finance_native_cues"]=[]
    for event in events_for(plan,clock):
        sound=event["sound"]
        if not sound.get("id") or sound.get("muted"):
            continue
        offset=sound.get("offset_frames",0)
        cue={"id":event["id"],"frame":event["master_frame"]+offset,"asset":sound["id"]}
        if doc.get("editorial_policy"):
            _,marker,left,right=sound_asset(sound)
            start=event["sample"]+round(offset*1600)-(marker-left)
            cue.update(start_frame=math.floor(start/1600),end_frame=math.ceil((start+right-left)/1600))
        comparable["finance_native_cues"].append(cue)
    result=inspect(doc,comparable,host["duration"],revision=revision)
    if result["status"] in ("BLOCKED","NEEDS_REVISION"):
        failure=next(r for r in result["findings"] if r["status"]=="FAIL")
        raise ValueError(f"Finance {failure['criterion']}: {failure['observation']}")
    # Only native render coordinates and relevant component IDs are persisted here.
    data={"contract_sha256":record["sha256"],"document":doc,"duration":host["duration"],
          "prefix_sha256":prompt_request(doc,record["style"])["prefix_sha256"],
          "asr_quote_matches":transcript_matches,
          "plan":comparable}
    _save(Path(folder)/"finance-plan.json",data)


def assess_export(folder,entry,plan,assessment=None):
    verified=entry.get("technical",{}).get("verified",{})
    result=inspect(plan["document"],plan["plan"],plan["duration"],revision=entry["revision"],
                   master=entry["sha256"],assessment=assessment,technical=verified)
    result["asr_quote_matches"]=plan.get("asr_quote_matches",{})
    return result


def after_render(folder,entry):
    path=Path(folder)/"finance-plan.json"
    if path.exists():
        if _file_hash(Path(folder)/"edit.mp4")!=entry["sha256"]:
            raise ValueError("Finance receipt must describe the current render")
        _save(Path(folder)/"finance-evaluation.json",assess_export(folder,entry,_load(path)))


def before_approval(record,folder,entry,body):
    if not record:
        return
    folder=Path(folder)
    if not (folder/"finance-plan.json").is_file():
        raise Conflict("Render this finance revision before approval")
    stored=_load(folder/"finance-plan.json")
    if (digest(stored["document"])!=record["sha256"] or stored["contract_sha256"]!=record["sha256"]
            or entry["revision"]!=record["revision"]
            or stored["prefix_sha256"]!=prompt_request(record["document"],record["style"])["prefix_sha256"]):
        raise Conflict("The finance contract changed after this master")
    assessment_path=folder/"finance-assessment.json"
    assessment=_load(assessment_path) if assessment_path.exists() else None
    evaluation=assess_export(folder,entry,stored,assessment)
    if not evaluation["eligible_for_native_review"]:
        raise ValueError("Finance review remains "+evaluation["status"]+"; resolve timecoded findings first")
    if (assessment["reviewer"]!=body.get("reviewer")
            or body.get("attestation",{}).get("reviewer_kind","human")!="human"):
        raise ValueError("The named finance reviewer must submit the exact-master approval")




