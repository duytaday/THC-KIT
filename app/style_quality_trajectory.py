"""Exercise a synthetic trajectory through the selected THC workspace service."""
import copy
from pathlib import Path
import subprocess
import sys

from engine import media
from revisions import Conflict, digest
from style_quality import load, save


def execute_external(checkout, root, timeout):
    program = ("import sys; from pathlib import Path; "
               "sys.path[:0] = [str(Path(sys.argv[1]) / 'app'), sys.argv[2]]; "
               "from style_quality_trajectory import execute; execute(Path(sys.argv[3]))")
    p = subprocess.run([sys.executable, "-B", "-X", "utf8", "-c", program, str(checkout),
                        str(Path(__file__).resolve().parent), str(root)], capture_output=True, text=True,
                       encoding="utf-8", timeout=timeout, cwd=root, **media.launch_options())
    if p.returncode:
        raise ValueError(p.stderr.strip()[-1700:] or p.stdout.strip()[-1700:])
    return load(root/"trajectory.json")


def synthetic(file, background, *, screen=False):
    video = (f"color=c={background}:s=360x640:r=30" if screen else "testsrc2=s=360x640:r=30")
    args = ["-f", "lavfi", "-i", video, "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000"]
    if screen:
        # Fixture target, contact and visible result are independently predeclared.
        args += ["-vf", "drawbox=x=60:y=90:w=200:h=210:c=white:t=4,"
                 "drawbox=x=130:y=140:w=15:h=15:c=yellow:t=fill:enable='between(t,0.6,0.7)',"
                 "drawbox=x=75:y=330:w=195:h=165:c=green:t=fill:enable='gte(t,0.9)'"]
    media.ff(*args, "-t", 4, "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", file)


def execute(root):
    import headless
    import series_library
    from workspace import Workspace

    sources = root/"sources"
    sources.mkdir()
    synthetic(sources/"episode-a.mp4", "blue", screen=True)
    synthetic(sources/"episode-b.mp4", "blue")
    synthetic(sources/"demo-before.mp4", "blue", screen=True)
    synthetic(sources/"demo-after.mp4", "purple", screen=True)
    preset = root/"preset.json"
    save(preset, dict(name="Synthetic immutable preset", creator="quality-fixture", series="development",
                      version=1, params={"caption_style":"clean", "sfx_enabled":False, "music_mode":"off"}))
    config = headless.style_config({"preset":str(preset)})
    workspace = root/"workspace"
    workspace.mkdir()
    save(workspace/"evaluation-access.json", {"role":"optimizer","partition":"development","clips":[],
         "allowed_import_sha256":[media.sha(p) for p in sources.glob("*.mp4")]})
    ws = Workspace(workspace)
    sid, version = headless.import_style(ws,config)
    initial = copy.deepcopy(series_library.migrate(ws)["styles"][sid]["versions"][0])
    style, params = series_library.preset(ws,sid,version)
    a = headless.import_file(ws,sources/"episode-a.mp4","host",owner="reference-episode-A")
    b = headless.import_file(ws,sources/"episode-b.mp4","host",owner="new-episode-B")
    old_asset = headless.import_file(ws,sources/"demo-before.mp4","reference","broll",b)
    new_asset = headless.import_file(ws,sources/"demo-after.mp4","reference","broll",b)
    unchanged = copy.deepcopy(ws.data["jobs"][a])
    span = [1,3]
    script = ("1\n00:00:00,100 --> 00:00:00,950\nBản kiểm thử tổng hợp.\n\n"
              "2\n00:00:01,000 --> 00:00:03,000\nSau thao tác, xem vùng kết quả.\n")
    base_insert = dict(id="demo-fixture", asset=old_asset, at=span[0], duration=span[1]-span[0], offset=0,
                       demonstrates="Save", visual_claim="Synthetic before, contact and result.",
                       anchors={"target":0.2,"contact":0.6,"result":0.9}, cue="")
    ws.update([b], {"script":script,"style":params["caption_style"],"music_mode":"off",
                    "inserts":[base_insert]}, {b:ws.data["jobs"][b]["revision"]})
    ws.data["jobs"][b]["style_locks"] = {"style":params["caption_style"],"music_mode":"off"}
    ws.save()

    def render(current, request_id):
        if current.queue([b], request_id, start=False)["queued"] != 1:
            raise ValueError("Synthetic episode was not queued.")
        current.run(b)
        entry = current.data["jobs"][b]
        if entry["revision"] != current.export(entry["latest"])["revision"]:
            raise ValueError(entry["stage"])
        result = current.export(entry["latest"])
        result["path"] = str(Path(result["folder"])/"edit.mp4")
        return {k:result[k] for k in ("id","job","revision","sha256","verdict","path")}

    before = render(ws,"style-eval-before")
    draft_after = {**base_insert,"asset":new_asset}
    persisted = copy.deepcopy(ws.data["jobs"][b]["settings"])
    ws.update([b], {"inserts":[draft_after]}, {b:before["revision"]})
    stale_change = False
    try:
        ws.update([b], {"script":"stale tab"}, {b:before["revision"]})
    except Conflict:
        stale_change = True
    ws.pool.shutdown(wait=True)

    # Open the same durable workspace again before the second render.
    reopened = Workspace(workspace)
    after = render(reopened,"style-eval-after")
    before_state = copy.deepcopy(reopened.data["exports"])
    replay = reopened.queue([b], "style-eval-after", start=False)
    stale_review = None
    accepted = False
    try:
        # Validate only; even the positive path cannot record an approval.
        accepted = bool(reopened.review(dict(id=before["id"],sha256=before["sha256"],verdict="READY",
                          validate_only=True, reviewer="synthetic test",
                          checks={k:True for k in ("watched","content","captions","audio")})))
    except ValueError as exc:
        stale_review = str(exc)

    folder = Path(after["path"]).parent
    current_duration = load(folder/"qc.json")["duration_seconds"]
    current_attestation = dict(reviewer_kind="test",reviewer="synthetic test",decision="READY",
                               full_watch=True,full_listen=True,speed=1,width_px=360,
                               watched_ranges=[[0,current_duration]],listened_ranges=[[0,current_duration]],
                               run_id=after["id"],sha256=after["sha256"])
    validated = reopened.review(dict(id=after["id"],sha256=after["sha256"],verdict="READY",
                                validate_only=True,reviewer="synthetic test",attestation=current_attestation,
                                checks={k:True for k in ("watched","content","captions","audio")}))

    def saved(item):
        return load(Path(item["path"]).parent/"project.json")["plan"]

    first, second = saved(before), saved(after)
    path1, path2 = Path(before["path"]), Path(after["path"])
    from style_quality_harness import frame, verify_decode
    verify_decode(path1)
    verify_decode(path2)
    pixels_changed = frame(path1,1.4,90,450,30,30) != frame(path2,1.4,90,450,30,30)
    changed = {k for k,v in reopened.data["jobs"][b]["settings"].items() if v != persisted.get(k)}
    checks = dict(
        scope_only_cutaway=changed=={"inserts"},
        source_clock_retained=[first["proof"][0][k] for k in ("start","end")] == span ==
                             [second["proof"][0][k] for k in ("start","end")],
        actual_asset_changed=first["proof"][0]["asset_id"]==old_asset and second["proof"][0]["asset_id"]==new_asset,
        other_episode_untouched=reopened.data["jobs"][a]==unchanged,
        immutable_preset=initial==series_library.migrate(reopened)["styles"][sid]["versions"][0] and
                         initial["sha256"]==digest({k:v for k,v in initial.items() if k!="sha256"}),
        prior_master_preserved=media.sha(path1)==before["sha256"],
        actual_video_changed=pixels_changed and media.sha(path2)==after["sha256"]!=before["sha256"],
        new_revision=before["revision"]+1==after["revision"],
        stale_mutation_rejected=stale_change,
        stale_review_rejected=not accepted and "project changed after this export" in (stale_review or "").lower(),
        current_revision_validates_without_approval=validated["validated"] is True and
            validated["approval_recorded"] is False,
        one_render_each=len([e for e in reopened.data["exports"] if e["job"]==b])==2,
        retry_keeps_completed=replay["queued"]==1 and reopened.data["jobs"][b]["status"]!="Queued",
        no_review_side_effect=reopened.data["exports"]==before_state and
                              all(e["verdict"]!="READY" for e in (before,after)),
    )
    save(root/"trajectory.json", dict(test_only=True, checks=checks, before=before, after=after,
         source_interval=span, old_review_accepted=accepted, review_error=stale_review,
         current_validation=validated))
    reopened.pool.shutdown(wait=True)
