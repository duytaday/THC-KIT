"""Exercise both QTC presenter routes with offline, explicitly synthetic camera media."""
from contextlib import closing, redirect_stdout, redirect_stderr
from datetime import date
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from automarketing import autocheck, cli, distribution, editorial, planning, presenter_edit, presenters, production
from automarketing.dashboard import dashboard
from automarketing.store import Store, atomic_json, digest, load_json
from engine import media


def exercise(root):
    examples = Path(__file__).resolve().parents[1] / "examples" / "automarketing"
    brief = load_json(examples / "qtc-brief.json")
    brief["id"] = "qtc-presenter-fixture"
    brief["presenter_profiles"] = {route: {"presenter": route, "style_pack": "Finance Style 2",
                                    "direction": "Quay dọc, đọc lời từng cảnh, nghỉ một nhịp giữa các câu."}
                                   for route in brief["targets"]["tiktok_allocation"]}
    root.mkdir(parents=True, exist_ok=True)
    brief_path = root / "fixture-brief.json"
    atomic_json(brief_path, brief)
    def command(operation, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            scope = ["--brief", str(brief_path)] if operation == "week" else ["--campaign", brief["id"]]
            code = cli.run(["--workspace", str(root), operation, *scope, *map(str, args)])
        if code:
            raise ValueError(err.getvalue() or out.getvalue())
        return json.loads(out.getvalue())

    with closing(Store(root)) as store:
        cid = brief["id"]
        week = command("week", "--start", "2026-11-30", "--knowledge", examples / "qtc-preprocessing.json")
        rows = [r for r in week["slots"] if r.get("presenter")]
        assert len({r["account"] for r in rows}) == 2
        row = next(r for r in rows if r["destinations"])
        other = next(r for r in rows if not r["destinations"])
        slot = row["slot"]
        view = command("presenter-brief", "--slot", slot)
        assert Path(view["presenter_sheet"]).is_file()
        assert Path(view["read_aloud"]).read_text(encoding="utf-8").strip().split("\n\n") == [
            shot["say"] for shot in presenters.spoken_shots(load_json(view["script"]))
        ]
        assert command("week-produce", "--slot", slot, "--companion", root)["decision"] == "WAITING_FOR_SCRIPT_APPROVAL"
        assert not store.db.execute("SELECT 1 FROM release").fetchone()
        def rejected(call, expected):
            try:
                call()
            except ValueError as exc:
                assert expected in str(exc), str(exc)
            else:
                raise AssertionError("Accepted an invalid transition: " + expected)
        rejected(lambda: command("presenter-approve", "--slot", slot, "--operator", "fixture", "--script-sha256", "stale"), "exact script")
        rejected(lambda: planning.plan(store, cid, weekly_slot=slot), "presenter recording")
        sha = view["script_sha256"]
        args = ["--slot", slot, "--script-sha256", sha]
        assert command("presenter-approve", *args, "--operator", "fixture-reviewer")["status"] == "WAITING_FOR_RECORDING"
        assert command("presenter-approve", *args, "--operator", "fixture-reviewer")["status"] == "WAITING_FOR_RECORDING"
        ws = root / "fixture-thc"
        folder = ws / "export"
        folder.mkdir(parents=True, exist_ok=True)
        for route, color in (("one", "blue"), ("two", "red")):
            (ws / route).mkdir(exist_ok=True)
            media.ff("-f", "lavfi", "-i", "color=c=" + color + ":s=96x160:r=10", "-f", "lavfi", "-i", "sine=f=400",
                     "-t", "1", "-c:v", "libx264", "-c:a", "aac", ws / route / "recording.mp4")
        shot = ws / "one" / "recording.mp4"
        wrong = ws / "two" / "recording.mp4"
        receive = ["--recording", shot, "--rights-ref", "Generated local fixture"]
        rejected(lambda: command("presenter-receive", "--slot", other["slot"], "--script-sha256", sha, *receive), "Approve this exact script")
        assert command("presenter-receive", *args, *receive)["status"] == "EDITING"
        command("presenter-receive", *args, *receive)
        media.ff("-i", shot, "-vf", "scale=1080:1920", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "copy", folder / "edit.mp4")
        (folder / "captions.srt").write_text("1\n00:00:00,000 --> 00:00:00,900\nLocal fixture\n", encoding="utf-8")
        export_sha = media.sha(folder / "edit.mp4")
        state = {"exports":[{"id":"fixture-export","job":"camera","revision":1,"sha256":export_sha,"folder":"export"}],
                 "assets":{"camera":{"path":str(wrong),"source_sha256":media.sha(wrong)}}}
        atomic_json(ws / "workspace.json", state)
        adopt = ["--slot", slot, "--export", "fixture-export", "--sha256", export_sha, "--thc-workspace", ws]
        rejected(lambda: command("adopt-thc", *adopt), "accepted presenter recording")
        state["assets"]["camera"]["source_sha256"] = media.sha(shot)
        atomic_json(ws / "workspace.json", state)
        rejected(lambda: command("adopt-thc", *adopt), "recording bytes changed")
        state["assets"]["camera"]["path"] = str(shot)
        atomic_json(ws / "workspace.json", state)
        atomic_json(folder / "acceptance-profile.json", {"proof_followups":[
            {"id":"auto-pickup-0","subject":"Save","claim":"Local fixture",
             "intended_visual":"Supply the visible Save result.","status":"UNASSIGNED"}]})
        atomic_json(folder / "qc.json", {"bundle":{
            name:media.sha(folder/name) for name in ("edit.mp4","captions.srt","acceptance-profile.json")}})
        version = command("adopt-thc", *adopt)["version"]
        assert command("adopt-thc", *adopt)["version"] == version
        assert store.db.execute("SELECT count(*) FROM release").fetchone()[0] == 1
        assert command("presenter-brief", "--slot", slot)["version"] == version
        gate = autocheck.evaluate(store, cid, version)
        assert gate["decision"] != "PASS"
        assert not any(f["rule"] == "title.grounding" for f in gate["feedback"])
        assert any(f["rule"] == "scene.pickup" and f["location"] == "auto-pickup-0" for f in gate["feedback"])
        release = store.release(cid, version)
        rejected(lambda: distribution.review(store,cid,version,release["sha"],release["manifest_sha"],
                "fixture-reviewer","TEST_APPROVED","Review fixture"), "Resolve the listed pickups")
        events = {r[0]: r[1] for r in store.db.execute("SELECT kind,count(*) FROM event GROUP BY kind")}
        assert all(events[k] == 1 for k in ("presenter.script_approved", "presenter.recording_received", "presenter.media_qa", "thc.imported"))
        original_take_sha = media.sha(shot)
        new_take_sha = media.sha(wrong)
        inputs = {"campaign": cid, "slot": slot, "script_sha256": sha, "recording_sha256": original_take_sha}
        job_id = digest(inputs)[:24]
        atomic_json(presenter_edit.job_folder(store, job_id) / "plan.json", {"job_id": job_id, "inputs": inputs})
        assert command("presenter-status", "--job", job_id)["state"] == "PREPARED"
        retake = ["--recording", wrong, "--rights-ref", "Generated local fixture"]
        rejected(lambda: command("presenter-receive", *args, *retake), "current SHA-256")
        rejected(lambda: command("presenter-receive", *args, *retake, "--replace-sha256", original_take_sha), "brief reason")
        change = ["--replace-sha256", original_take_sha, "--reason", "Retake with revised delivery"]
        updated = command("presenter-receive", *args, *retake, *change)
        assert updated["status"] == "EDITING" and "version" not in updated
        assert updated["recording"]["sha256"] == new_take_sha
        assert command("presenter-receive", *args, *retake, *change)["recording"] == updated["recording"]
        assert command("presenter-status", "--job", job_id)["state"] == "SUPERSEDED"
        progress = command("workflow", "--version", version, "--companion", root)["workflow"]
        assert progress["action"] == "SUPERSEDED" and not progress["drafts"]
        rejected(lambda: command("adopt-thc", *adopt), "accepted presenter recording")
        rejected(lambda: distribution.review(store,cid,version,release["sha"],release["manifest_sha"],
                "fixture-reviewer","TEST_APPROVED","Review fixture"), "superseded presenter recording")
        rejected(lambda: command("presenter-receive", *args, *receive, "--replace-sha256", new_take_sha,
                                 "--reason", "Retry an old take"), "superseded earlier")
        stale = autocheck.evaluate(store, cid, version)
        assert stale["decision"] != "PASS"
        assert any(f["rule"] == "package.integrity" for f in stale["feedback"])
        previous = json.loads(store.db.execute("SELECT payload FROM event WHERE kind='presenter.recording_replaced'").fetchone()[0])
        assert previous["previous"]["sha256"] == original_take_sha and previous["sha256"] == new_take_sha
        assert store.db.execute("SELECT count(*) FROM event WHERE kind='presenter.recording_replaced'").fetchone()[0] == 1
        latest = ws / "new-export"
        latest.mkdir()
        media.ff("-i", wrong, "-vf", "scale=1080:1920", "-c:v", "libx264", "-preset", "ultrafast",
                 "-c:a", "copy", latest / "edit.mp4")
        (latest / "captions.srt").write_bytes((folder / "captions.srt").read_bytes())
        replacement_sha = media.sha(latest / "edit.mp4")
        state["assets"]["retake"] = {"path": str(wrong), "source_sha256": new_take_sha}
        state["exports"].append({"id": "fixture-replacement-export", "job": "retake", "revision": 1,
                                 "sha256": replacement_sha, "folder": latest.name})
        atomic_json(ws / "workspace.json", state)
        replaced = command("adopt-thc", "--slot", slot, "--export", "fixture-replacement-export",
                           "--sha256", replacement_sha, "--thc-workspace", ws)
        assert replaced["version"] != version and presenters.handoff(store, cid, slot)["version"] == replaced["version"]
        assert media.sha(store.folder(cid, version) / "video.mp4") == export_sha
        assert store.db.execute("SELECT count(*) FROM release").fetchone()[0] == 2
        assert not store.db.execute("SELECT 1 FROM destination").fetchone()
        report = {"mode":"LOCAL_FIXTURE", "routes":[r["account"] for r in rows],
                  "sheets":[presenters.handoff(store, cid, r["slot"])["presenter_sheet"] for r in rows],
                  "wrong_recording_rejected":True, "changed_bytes_rejected":True, "idempotent_import":True,
                  "autocheck":gate["decision"],
                  "release":version,"master":str(store.folder(cid, version) / "video.mp4"),"published":0,
                  "retake":{"active_recording":new_take_sha, "previous_recording":original_take_sha,
                            "previous_job_status":"SUPERSEDED", "new_version":replaced["version"],
                            "new_master":str(store.folder(cid, replaced["version"]) / "video.mp4"),
                            "new_master_sha256":replacement_sha,"previous_master_retained":True}}
        atomic_json(root / "presenter-acceptance.json", report)
        return report


class PresenterTest(unittest.TestCase):
    def test_visual_pack_selection_is_idempotent_and_script_bound(self):
        brief = load_json(Path(__file__).resolve().parents[1] / "examples/automarketing/qtc-brief.json")
        packet = {"opening": "Xét tám phiên.", "shots": [
            {"scene": "gap", "say": "Chừa phiên bốn.", "visual": "diagram", "title": "Phiên ở giữa"}
        ]}
        visual = {"gap": {"labels": ["4"], "roles": ["gap"]}}
        with tempfile.TemporaryDirectory() as temp, closing(Store(Path(temp))) as store:
            cid = planning.register(store, brief)

            def render_card(title, layout, brand, target):
                target.write_bytes(b"local chart test")

            with (patch.object(presenters, "script", return_value=packet),
                  patch.object(production, "illustration_png", side_effect=render_card)):
                args = store, cid, "slot", digest(packet), visual
                prepared = presenters.visual_pack(*args)
                self.assertIsNone(presenters.prepared_visual_pack(*args[:4]))
                bound = presenters.visual_pack(*args, bind=True)
                self.assertEqual(bound["catalog"], prepared["catalog"])
                self.assertEqual(presenters.visual_pack(*args, bind=True), bound)
                self.assertEqual(store.db.execute(
                    "SELECT count(*) FROM event WHERE kind='presenter.visual_pack_bound'"
                ).fetchone()[0], 1)
                self.assertIsNone(presenters.prepared_visual_pack(store, cid, "slot", "a" * 64))
                catalog = Path(bound["catalog"])
                card = catalog.with_name("gap.png")
                saved_card = card.read_bytes()
                card.unlink()
                missing = presenters.prepared_visual_pack(*args[:4])
                self.assertEqual(missing["issues"], [{"status": "VISUAL_PACK_MISSING", "path": str(card),
                                                     "scene": "gap", "expected_sha256": missing["cards"]["gap"]}])
                with patch.object(production, "illustration_png", side_effect=lambda *a: a[-1].write_bytes(b"different")):
                    with self.assertRaisesRegex(ValueError, "catalog or card bytes changed"):
                        presenters.visual_pack(*args, bind=True)
                self.assertFalse(card.exists())
                self.assertEqual(presenters.visual_pack(*args, bind=True), bound)
                self.assertEqual(card.read_bytes(), saved_card)
                self.assertEqual(store.db.execute(
                    "SELECT count(*) FROM event WHERE kind='presenter.visual_pack_bound'"
                ).fetchone()[0], 1)
                card.write_bytes(b"changed")
                broken = presenters.prepared_visual_pack(*args[:4])
                self.assertEqual(broken["status"], "VISUAL_PACK_CHANGED")
                with self.assertRaisesRegex(ValueError, "bound illustration pack"):
                    presenters.visual_pack_catalog(broken)
                catalog.unlink()
                with self.assertRaisesRegex(ValueError, "Restore the bound visual catalog"):
                    presenters.visual_pack(*args, bind=True)
                self.assertFalse(catalog.exists())
                self.assertEqual(card.read_bytes(), b"changed")

    def test_visual_pack_reuses_catalog_and_rejects_changed_cards(self):
        visual = {"gap": {"labels": ["4"], "roles": ["gap"]}}
        packet = {"opening": "Xét tám phiên.", "shots": [
            {"scene": "gap", "say": "Chừa phiên bốn.", "visual": "diagram", "title": "Phiên ở giữa"}
        ]}
        brief = load_json(Path(__file__).resolve().parents[1] / "examples/automarketing/qtc-brief.json")
        with tempfile.TemporaryDirectory() as temp, closing(Store(temp)) as store:
            cid = planning.register(store, brief)

            def render_card(title, layout, brand, target):
                target.write_bytes(b"local chart test")

            with (patch.object(presenters, "script", return_value=packet),
                  patch.object(production, "illustration_png", side_effect=render_card) as render):
                args = store, cid, "slot", digest(packet), visual
                first = presenters.visual_pack(*args)
                self.assertEqual(presenters.visual_pack(*args), {**first, "reused": True})
                self.assertEqual(render.call_count, 1)
                Path(first["catalog"]).with_name("gap.png").write_bytes(b"changed")
                with self.assertRaisesRegex(ValueError, "changed"):
                    presenters.visual_pack(*args)

    def test_preparing_saved_style_preserves_source_and_requires_exact_version(self):
        from revisions import digest as style_digest

        examples = Path(__file__).resolve().parents[1] / "examples/automarketing"
        brief = load_json(examples / "qtc-brief.json")
        brief["presenter_profiles"] = {
            route: {"presenter": route, "style_pack": "Finance Style 1", "direction": "Quay dọc."}
            for route in brief["targets"]["tiktok_allocation"]
        }
        with tempfile.TemporaryDirectory() as temp, closing(Store(Path(temp) / "campaign")) as store:
            cid = planning.register(store, brief)
            week = editorial.plan_week(store, cid, date(2026, 11, 30), [examples / "qtc-preprocessing.json"])
            slot = next(item["slot"] for item in week["slots"] if item.get("presenter"))
            current = presenters.handoff(store, cid, slot)
            workspace = Path(temp) / "original"
            source = workspace / "workspace.json"
            saved = {"version": 1, "params": {"theme": "charcoal"}, "locked_fields": ["theme"]}
            saved["sha256"] = style_digest(saved)
            style = {"name": "Finance Style 1", "creator": "quantechcap", "series": "QTC", "versions": [saved]}
            atomic_json(source, {"series_studio": {"styles": {"test-style": style}}})
            before = media.sha(source)
            args = (store, cid, slot, workspace, "test-style", 1, saved["sha256"])
            with self.assertRaisesRegex(ValueError, "SHA-256 does not match"):
                presenter_edit.stage_workspace_preset(*args[:-1], "0" * 64)
            with self.assertRaisesRegex(ValueError, "Select a saved"):
                presenter_edit.stage_workspace_preset(*args[:-2], 2, None)
            result = presenter_edit.stage_workspace_preset(*args)
            self.assertEqual(result, presenter_edit.stage_workspace_preset(*args))
            self.assertEqual(media.sha(source), before)
            self.assertEqual(result, presenters.handoff(store, cid, slot)["thc_preset"])
            self.assertEqual(presenters.handoff(store, cid, slot)["script_sha256"], current["script_sha256"])
            self.assertEqual(presenters.handoff(store, cid, slot)["status"], "WAITING_FOR_SCRIPT_APPROVAL")
            self.assertEqual(store.db.execute("SELECT count(*) FROM event WHERE kind='presenter.preset_prepared'").fetchone()[0], 1)
            path = Path(result["preset"])
            self.assertEqual(media.sha(path), result["preset_sha256"])
            self.assertEqual(load_json(path)["params"]["theme"], "charcoal")
            atomic_json(path, {"name": "Finance Style 1", "params": {"theme": "paper"}})
            self.assertEqual(presenters.prepared_preset(store, cid, slot)["status"], "PRESET_CHANGED")
            with self.assertRaisesRegex(ValueError, "selected preset changed"):
                presenter_edit.stage_workspace_preset(*args)
            saved["params"]["theme"] = "paper"
            atomic_json(source, {"series_studio": {"styles": {"test-style": style}}})
            with self.assertRaisesRegex(ValueError, "Immutable preset identity changed"):
                presenter_edit.stage_workspace_preset(*args)

    def test_revision_preserves_the_slot_and_invalidates_its_previous_approval(self):
        examples = Path(__file__).resolve().parents[1] / "examples" / "automarketing"
        brief = load_json(examples / "qtc-brief.json")
        brief["presenter_profiles"] = {
            route: {"presenter":route,"style_pack":"Finance Style 1","direction":"Quay dọc."}
            for route in brief["targets"]["tiktok_allocation"]
        }
        week = date(2026, 11, 30)
        with tempfile.TemporaryDirectory() as temp, closing(Store(temp)) as store:
            cid = planning.register(store, brief)
            plan = editorial.plan_week(store, cid, week, [examples / "qtc-preprocessing.json"])
            slot = next(item["slot"] for item in plan["slots"] if item.get("presenter"))
            before = editorial.produce_week(store, cid, week, [slot], store.root)
            old = before["items"][0]["handoff"]
            old_packet = load_json(old["script"])
            old_sha = old["script_sha256"]
            presenter = "Test reviewer"
            presenters.approve(store, cid, slot, old_sha, presenter)
            opening = "Mình kiểm từng bước trước khi chạy lại mô hình nhé."
            scene = old_packet["shots"][1]["scene"]
            scene_line = "Giữ một phần riêng để kiểm mô hình."
            with self.assertRaisesRegex(ValueError, "existing sources"):
                presenters.revise_script(store, cid, slot, old_sha, {"opening":"Kết quả chắc chắn tăng 987%."},
                                         presenter, "Unsupported fixture")
            self.assertEqual(presenters.handoff(store, cid, slot)["status"], "WAITING_FOR_RECORDING")
            changes = {"opening": opening, "scenes": {scene: scene_line}}
            revised = presenters.revise_script(store, cid, slot, old_sha, changes, presenter, "Shorten wording.")
            self.assertEqual(revised["status"], "WAITING_FOR_SCRIPT_APPROVAL")
            self.assertEqual(presenters.revise_script(store, cid, slot, old_sha, changes, presenter, "Retry."),
                             revised)
            with self.assertRaisesRegex(ValueError, "exact script revision"):
                presenters.approve(store, cid, slot, old_sha, presenter)
            with self.assertRaisesRegex(ValueError, "Approve this exact script"):
                presenters.receive(store, cid, slot, old_sha, store.root / "unused.mp4", "Fixture")
            self.assertEqual(load_json(old["script"]), old_packet)
            packet = load_json(revised["script"])
            self.assertEqual(packet["shots"], [
                dict(shot, say=scene_line) if shot["scene"] == scene else shot for shot in old_packet["shots"]
            ])
            self.assertEqual(packet["sources"], old_packet["sources"])
            with (patch.object(production, "render", return_value={"video_sha256":"test", "duration":8, "pickups":[]}),
                  patch.object(autocheck, "evaluate", return_value={"decision":"REWORK"})):
                preview = presenters.preview(store, cid, slot, {})
            spec = json.loads(store.release(cid, preview["version"])["spec"])
            self.assertEqual(spec["presenter_preview"]["script_sha256"], revised["script_sha256"])
            self.assertEqual(spec["scenes"][0]["caption"], opening)
            self.assertEqual(spec["scenes"][1]["caption"], scene_line)
            self.assertEqual(spec["destinations"], [])
            self.assertTrue(Path(revised["read_aloud"]).read_text(encoding="utf-8").startswith(opening + "\n"))
            version = preview["version"]
            store.db.execute("UPDATE release SET sha=?,state='NEEDS_REVIEW' WHERE campaign=? AND id=?",
                             ("test", cid, version))
            page = dashboard(store, cid, week_start=week).read_text(encoding="utf-8")
            self.assertIn(f'href="#{version}">Xem video nháp</a>', page)
            self.assertIn(f'<article id="{version}">', page)
            self.assertIn(f'src="versions/{version}/video.mp4"', page)
            self.assertIn(f'<code>{revised["script_sha256"]}</code>', page)
            self.assertIn("xác nhận kịch bản bằng presenter-approve", page)
            saved = load_json(store.folder(cid) / "report-week-2026-11-30.json")
            reviewed_slot = next(row for row in saved["editorial_week"]["slots"] if row["slot"] == slot)
            self.assertEqual(reviewed_slot["presenter_script_sha256"], revised["script_sha256"])
            reverted = presenters.revise_script(store, cid, slot, revised["script_sha256"],
                                                {"opening":old_packet["opening"],
                                                 "scenes":{scene:old_packet["shots"][1]["say"]}},
                                                presenter, "Restore wording.")
            self.assertNotEqual(reverted["script_sha256"], old_sha)
            sha = reverted["script_sha256"]
            presenters.approve(store, cid, slot, sha, presenter)
            page = dashboard(store, cid, week_start=week).read_text(encoding="utf-8")
            self.assertNotIn(f'href="#{version}">Xem video nháp</a>', page)
            self.assertIn(f'<article id="{version}">', page)
            self.assertIn(f'<code>{sha}</code>', page)
            self.assertIn("nộp bản quay bằng presenter-receive", page)
            resumed = editorial.produce_week(store, cid, week, None, store.root, resume=before["run_id"])
            self.assertEqual(resumed["run_id"], before["run_id"])
            self.assertEqual(resumed["items"][0]["status"], "WAITING_FOR_RECORDING")
            self.assertEqual(resumed["items"][0]["handoff"]["script_sha256"], sha)
            counts = dict(store.db.execute(
                "SELECT kind,count(*) FROM event WHERE campaign=? AND kind IN "
                "('presenter.script_revised','presenter.script_approved') GROUP BY kind", (cid,)
            ).fetchall())
            self.assertEqual(counts, {"presenter.script_revised":2, "presenter.script_approved":2})

    def test_recording_sheet_reads_the_exact_cue_order(self):
        cid, slot = "qtc-test", "slot-01"
        first = "Trước hết, nhìn vào bảng."
        last = "Sau đó, đọc kết quả."
        packet = {
            "campaign": cid, "slot": slot, "day": "2026-11-30", "topic": "Kiểm thử",
            "profile": {"route": "QTC", "presenter": "QTC", "direction": "Quay dọc.", "style_pack": "Finance Style 1"},
            "sources": [{"id": "source", "claim": "Ví dụ thử", "uri": ""}],
            "shots": [
                {"scene": "table", "title": "Bảng", "seconds": 2, "say": first, "visual": "presenter", "sources": ["source"]},
                {"scene": "demo", "title": "Kết quả", "seconds": 2, "say": last, "visual": "demo", "sources": ["source"]},
            ],
        }
        with tempfile.TemporaryDirectory() as temp, closing(Store(temp)) as store:
            for opening in (first, "Tại sao cần kiểm bước này?"):
                with self.subTest(opening=opening):
                    version = {**packet, "opening": opening}
                    with patch.object(presenters, "script", return_value=version):
                        brief = presenters.handoff(store, cid, slot)
                    words = Path(brief["read_aloud"]).read_text(encoding="utf-8").strip().split("\n\n")
                    expected = [first, last] if opening == first else [opening, first, last]
                    self.assertEqual(words, expected)
                    self.assertEqual(brief["status"], "WAITING_FOR_SCRIPT_APPROVAL")
                    self.assertEqual(brief["script_sha256"], digest(version))
                    sheet = Path(brief["presenter_sheet"]).read_text(encoding="utf-8")
                    self.assertEqual(sheet.count(first), 1)
                    self.assertIn(Path(brief["read_aloud"]).name, sheet)
                    self.assertIn("Quay clip màn hình riêng", sheet)
                    self.assertNotIn("Quay clip", "\n".join(words))
                    srt = "".join(
                        f"{i+1}\n{production.stamp(2*i, True)} --> {production.stamp(2*i+1.5, True)}\n{text}\n\n"
                        for i, text in enumerate(words)
                    )
                    beats = presenter_edit.fit_timing(version, srt, 2 * len(words))
                    self.assertEqual([beat["quote"] for beat in beats], expected)

    def test_week_to_native_master(self):
        with tempfile.TemporaryDirectory() as temp:
            exercise(Path(temp))

