"""Pinned, local V6 comparison fixture. Its legacy components stay episode-scoped."""
import json
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from io import BytesIO
from pathlib import Path

from engine import media
from navy_plan import STYLE_HASH, digest, read, style
from navy_render import qc


def fixture_plan(archive, output):
    """Materialize the hand-authored development fixture using local episode data."""
    if media.sha(archive) != style()["origin"]["zip_sha256"]:
        raise ValueError("REFERENCE_HASH_MISMATCH")
    prefix = "QTC_Vid3_Editable_Project_v6/"
    with zipfile.ZipFile(archive) as source:
        manifest = json.loads(source.read(prefix + "project_manifest.json"))
        script = source.read(prefix + "render.cjs").decode("utf8")
    headline = re.search(r"STYLE\.drawHeader\(c,\{lines:\['([^']+)','([^']+)'\]", script)
    if not headline or manifest["frames"] != 1774:
        raise ValueError("UNSUPPORTED_REFERENCE_FIXTURE")
    cuts = (0, 143, 294, 437, 960, 1020, 1174, 1304, 1446, 1774)
    roles = ("hero", "cash", "produce", "inflation", "portrait", "baskets", "evidence", "return", "cta")
    plan = dict(version=1, frames=manifest["frames"], headline=list(headline.groups()),
                source_sha256=manifest["source_sha256"],
                scenes={role: list(pair) for role, pair in zip(roles, zip(cuts, cuts[1:]))})
    with output.open("x", encoding="utf8") as file:
        json.dump(plan, file, ensure_ascii=False, indent=2)
    return {"file": str(output.absolute()), "plan_hash": digest(plan)}


def compare(archive, artifact, dest):
    """Measure each original encoded proof at its labelled seek time."""
    from PIL import Image, ImageChops, ImageDraw, ImageStat
    from navy_review import inspect_artifact
    report=inspect_artifact(artifact)
    if media.sha(archive)!=style()["origin"]["zip_sha256"]:
        raise ValueError("REFERENCE_HASH_MISMATCH")
    dest.mkdir(parents=True,exist_ok=False)
    results=[]
    with zipfile.ZipFile(archive) as z:
        prefix="QTC_Vid3_Editable_Project_v6/review/v6_visual_encoded_"
        samples=[(float(n[len(prefix):-4]),n) for n in z.namelist()
                 if n.startswith(prefix) and n.endswith(".png") and n[len(prefix):-4].replace(".","",1).isdigit()]
        if not samples:
            raise ValueError("NO_REFERENCE_PROOFS")
        sheet=Image.new("RGB",(4*180,((len(samples)+3)//4)*178),"#10182a")
        draw=ImageDraw.Draw(sheet)
        for i,(t,name) in enumerate(sorted(samples)):
            original=Image.open(BytesIO(z.read(name))).convert("RGB")
            stream=subprocess.check_output(["ffmpeg","-v","error","-ss",str(t),"-i",str(artifact/"edit.mp4"),
                                            "-frames:v","1","-c:v","png","-f","image2pipe","pipe:1"],
                                           **media.launch_options())
            actual=Image.open(BytesIO(stream)).convert("RGB")
            if original.size!=actual.size:
                raise ValueError("REFERENCE_FRAME_SIZE")
            diff=ImageChops.difference(original,actual)
            mae=sum(ImageStat.Stat(diff).mean)/3
            results.append({"seconds":t,"proof":name.split("/")[-1],"rgb_mae_0_to_255":round(mae,4)})
            x,y=(i%4)*180,(i//4)*178
            sheet.paste(original.resize((90,160)),(x,y))
            sheet.paste(actual.resize((90,160)),(x+90,y))
            draw.text((x+4,y+160),f"{t:g}s  ref | render",fill="white")
        sheet.save(dest/"comparison.jpg",quality=90)
    result={"sha256":report["sha256"],"comparison":"encoded proof pairs at labelled seek times",
            "frames_compared":len(results),"worst_mae":max(r["rgb_mae_0_to_255"] for r in results),
            "frames":results,"continuous_playback":"UNREVIEWED"}
    media.write_json(dest/"comparison.json",result)
    return result


def reproduce(archive, plan_file, modules, out):
    pack = style()
    if media.sha(archive) != pack["origin"]["zip_sha256"]:
        raise ValueError("REFERENCE_HASH_MISMATCH")
    if read(modules/"@napi-rs/canvas/package.json").get("version") != "0.1.100":
        raise ValueError("REFERENCE_RUNTIME_MISMATCH")
    plan = read(plan_file)
    if set(plan) != {"version","frames","scenes","headline","source_sha256"} or plan["version"] != 1:
        raise ValueError("INVALID_REFERENCE_PLAN")
    names = ["hero","cash","produce","inflation","portrait","baskets","evidence","return","cta"]
    scenes = plan["scenes"]
    if (list(scenes) != names or scenes[names[0]][0] != 0 or scenes[names[-1]][1] != plan["frames"]
            or any(type(x) is not int or x<0 for a in scenes.values() for x in a)
            or any(len(v)!=2 or v[0]>=v[1] for v in scenes.values())
            or any(scenes[a][1]!=scenes[b][0] for a,b in zip(names,names[1:]))):
        raise ValueError("INVALID_REFERENCE_CLOCK")
    if not isinstance(plan["headline"],list) or len(plan["headline"])!=2 or not all(isinstance(s,str) and len(s)<=80 for s in plan["headline"]):
        raise ValueError("INVALID_HEADLINE")
    out.mkdir(parents=True,exist_ok=False)
    with tempfile.TemporaryDirectory(dir=out) as staging:
        root=Path(staging)
        with zipfile.ZipFile(archive) as z:
            z.extractall(root)  # Entire archive matched the preconfigured immutable digest.
        project=root/"QTC_Vid3_Editable_Project_v6"
        if (media.sha(project/"assets/source.mp4")!=plan["source_sha256"] or
                int(media.stream(project/"assets/source.mp4","video")["nb_frames"])!=plan["frames"]):
            raise ValueError("REFERENCE_SOURCE_CHANGED")
        # Replace only the fixed reference clock and header in a disposable working copy.
        script=(project/"render.cjs").read_text(encoding="utf8")
        lo,hi=script.index("function sceneId(t)"),script.index("function drawBody")
        clock="""const plan=JSON.parse(fs.readFileSync(path.join(R,'fixture-plan.json')));
const sceneBounds=Object.fromEntries(Object.entries(plan.scenes).map(([id,[a,b]])=>[id,[a/30,b/30]]));
function sceneId(t){const f=Math.round(t*30);return Object.keys(plan.scenes).find(id=>{const [a,b]=plan.scenes[id];return a<=f&&f<b})}
"""
        script=script[:lo]+clock+script[hi:]
        script=script.replace("lines:['100 TRIỆU SAU 10 NĂM','CÒN MUA ĐƯỢC GÌ?']","lines:plan.headline")
        script=script.replace("'-t','59.133333'","'-t',String(plan.frames/30)").replace("i!==1774","i!==plan.frames")
        media.write_json(project/"fixture-plan.json",plan)
        runner=project/"fixture.cjs"
        runner.write_text(script,encoding="utf8")
        env={**os.environ,"NODE_PATH":str(modules.resolve())}
        with (out/"reference-render.log").open("wb") as log:
            subprocess.run(["node","--expose-gc",runner],cwd=project,env=env,stdout=log,stderr=log,check=True)
        target=out/"edit.mp4"
        shutil.copyfile(project/"output/QuanTechCap_Vid3_Demo_Redesign_v6.mp4",target)
    timeline=dict(frames=plan["frames"],plan_hash=digest(plan),style_lock=STYLE_HASH,blockers=[])
    result=qc(out,timeline,pack)
    result["mode"]="legacy reference fixture with plan-driven dispatch and original mixed stem"
    result["matches_reference_mp4_hash"]=result["sha256"]==pack["origin"]["mp4_sha256"]
    media.write_json(out/"qc.json",result)
    media.write_json(out/"plan.json",plan)
    return out
