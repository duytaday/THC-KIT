from contextlib import closing
from datetime import date
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from automarketing import companion_rollout, diagnostics, editorial, planning, presenters
from automarketing.dashboard import dashboard
from automarketing.install_companion import HERE
from automarketing.store import Store, atomic_json, load_json


class MarketingInstallationTest(unittest.TestCase):
    def test_presenter_preflight_reports_the_current_sheet_and_source_read_only(self):
        examples = HERE.parents[1] / "examples/automarketing"
        with tempfile.TemporaryDirectory() as temporary, closing(Store(temporary)) as store:
            brief = load_json(examples / "qtc-brief.json")
            brief["presenter_profiles"] = {account: {"presenter": account, "style_pack": "Finance Style 2",
                                                        "direction": "Quay theo từng cảnh."}
                                           for account in brief["targets"]["tiktok_allocation"]}
            cid = planning.register(store, brief)
            week = editorial.plan_week(store, cid, date(2026, 11, 30), [examples / "qtc-preprocessing.json"])
            slot = next(row["slot"] for row in week["slots"] if row.get("presenter") and not row["destinations"])
            calendar = store.root / "calendar.json"
            atomic_json(calendar, {"posts": [], "accounts": [
                {"platform": "facebook_page", "account": "QuanTechCap", "enabled": True, "session": "verified"}
            ]})
            calendar_bytes = calendar.read_bytes()

            def report():
                with closing(Store(store.root, readonly=True)) as db:
                    return diagnostics.presenter_preflight(db, cid, slot, calendar)

            missing = report()
            self.assertEqual(missing["next_command"], "presenter-brief")
            self.assertFalse((store.folder(cid) / "presenters").exists())
            handoff = presenters.handoff(store, cid, slot)
            pending = report()
            self.assertEqual(pending["next_command"], "presenter-approve")
            self.assertEqual(pending["script_sha256"], handoff["script_sha256"])
            facebook = next(route for route in pending["routes"] if route["destination"] == "facebook_page:QuanTechCap")
            self.assertTrue(facebook["eligible_for_unassigned_slot"])
            self.assertFalse(facebook["assigned"])
            self.assertEqual(facebook["status"], "CONFIGURED")
            self.assertEqual(next(route for route in pending["routes"] if route["allocated"])["status"], "ACCOUNT_MISSING")
            presenter = Path(handoff["read_aloud"])
            words = presenter.read_bytes()
            presenter.write_bytes(b"stale test sheet")
            self.assertEqual(report()["status"], "RECORDING_SHEET_UNAVAILABLE")
            self.assertEqual(presenter.read_bytes(), b"stale test sheet")
            presenter.write_bytes(words)
            presenters.approve(store, cid, slot, handoff["script_sha256"], "fixture")
            self.assertEqual(report()["next_command"], "presenter-receive")
            source = store.root / "accepted-recording.mp4"
            source.write_bytes(b"identity fixture; media QA is tested separately")
            from engine import media

            store.db.execute("UPDATE presenter_delivery SET receipt=? WHERE campaign=? AND slot=?",
                             (json.dumps({"path": str(source), "sha256": media.sha(source)}), cid, slot))
            self.assertEqual(report()["status"], "RECORDING_READY_TO_EDIT")
            preset_sha = "0" * 64
            preset = presenters.preset_copy_path(store, cid, slot, preset_sha)
            store.event(cid, "presenter.preset_prepared", {"slot": slot, "preset_sha256": preset_sha})
            count = store.db.execute("SELECT count(*) FROM event").fetchone()[0]
            blocked = report()
            self.assertEqual(blocked["status"], "EDIT_INPUTS_NEED_ATTENTION")
            self.assertEqual(blocked["edit_input_issues"], [{"status": "PRESET_MISSING", "path": str(preset),
                                                           "expected_sha256": preset_sha, "option": "--preset"}])
            self.assertNotIn("next_command", blocked)
            page = dashboard(store, cid, week_start=date(2026, 11, 30)).read_text(encoding="utf-8")
            self.assertIn("Cần kiểm đầu vào dựng THC", page)
            self.assertIn(f"Thiếu tệp · <code>{preset.relative_to(store.folder(cid)).as_posix()}", page)
            source.write_bytes(b"modified take")
            self.assertEqual(report()["status"], "RECORDING_UNAVAILABLE")
            self.assertEqual(store.db.execute("SELECT count(*) FROM event").fetchone()[0], count)
            self.assertEqual(calendar.read_bytes(), calendar_bytes)

    def test_route_check_reports_exact_names_without_assigning_an_account(self):
        with tempfile.TemporaryDirectory() as temporary, closing(Store(Path(temporary) / "campaigns")) as store:
            root = Path(temporary)
            brief = load_json(HERE.parents[1] / "examples/automarketing/qtc-brief.json")
            brief["destinations"] = ["facebook_page:QuanTechCap", "tiktok:QuantechCap", "youtube:example"]
            cid = planning.register(store, brief)
            calendar = root / "calendar.json"
            accounts = [{"platform": "facebook_page", "account": "Quantechcap", "enabled": True, "session": "verified"},
                        {"platform": "tiktok", "account": "@different", "enabled": True, "session": "verified"},
                        {"platform": "youtube", "account": "example", "enabled": False, "session": "verified"}]
            atomic_json(calendar, {"posts": [], "accounts": accounts})
            before = calendar.read_bytes()
            report = diagnostics.route_check(store, cid, calendar)
            self.assertEqual(report["status"], "ACTION_REQUIRED")
            self.assertEqual([item["status"] for item in report["routes"]],
                             ["CASE_MISMATCH", "ACCOUNT_MISSING", "ACCOUNT_DISABLED"])
            self.assertEqual(report["routes"][0]["registered_destination"], "facebook_page:Quantechcap")
            self.assertEqual(calendar.read_bytes(), before)
            self.assertEqual(store.campaign(cid)["destinations"], brief["destinations"])
            accounts[0]["account"] = "QuanTechCap"
            accounts[1]["account"] = "QuantechCap"
            accounts[1]["session"] = "unverified"
            atomic_json(calendar, {"posts": [], "accounts": [*accounts, {**accounts[0], "account": "quantechcap"}]})
            report = diagnostics.route_check(store, cid, calendar)
            self.assertEqual([item["status"] for item in report["routes"]],
                             ["AMBIGUOUS_ACCOUNT", "SESSION_UNVERIFIED", "ACCOUNT_DISABLED"])
            accounts[1]["session"] = "verified"
            accounts[2]["enabled"] = True
            atomic_json(calendar, {"posts": [], "accounts": accounts})
            self.assertEqual(diagnostics.route_check(store, cid, calendar)["status"], "CONFIGURED")

    def test_rollout_refuses_drift_and_recovers_an_interrupted_update(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            src = root / "companion" / "src"
            src.mkdir(parents=True)
            calendar = src.parent / "posting-calendar.json"
            calendar.write_bytes(b'{"posts":[{"id":"keep"}]}')
            original = src / "posting-calendar.mjs"
            original.write_bytes(b"old")
            new_file = src / "automarketing-gate.mjs"
            state = root / "campaigns"
            def rollout(**mode):
                return companion_rollout.run(state, src.parent, **mode)

            with patch.object(companion_rollout, "pending_changes", return_value={original: b"new", new_file: b"gate"}):
                planned = rollout()
                self.assertEqual(planned["status"], "PLANNED")
                self.assertFalse(state.exists())
                selected = planned["plan_sha256"]
                original.write_bytes(b"modified after planning")
                with self.assertRaisesRegex(ValueError, "fresh rollout plan"):
                    rollout(apply=selected)
                self.assertFalse(new_file.exists())
                original.write_bytes(b"old")
                replace = companion_rollout.replace_file
                def interrupted(path, payload):
                    if path == original:
                        raise OSError("interrupted source write")
                    replace(path, payload)

                with patch.object(companion_rollout, "replace_file", side_effect=interrupted):
                    with self.assertRaisesRegex(OSError, "interrupted source write"):
                        rollout(apply=selected)
                self.assertEqual(new_file.read_bytes(), b"gate")
                self.assertEqual(original.read_bytes(), b"old")
                self.assertEqual(rollout(apply=selected)["changed_files"], [original.name])
                self.assertEqual(rollout(apply=selected)["changed_files"], [])
                new_file.write_bytes(b"local changes")
                with self.assertRaisesRegex(ValueError, "Local changes"):
                    rollout(restore=selected)
                self.assertEqual(original.read_bytes(), b"new")
                new_file.write_bytes(b"gate")
                self.assertEqual(rollout(restore=selected)["status"], "RESTORED")
                self.assertEqual(original.read_bytes(), b"old")
                self.assertFalse(new_file.exists())
                self.assertEqual(rollout(restore=selected)["changed_files"], [])
                self.assertEqual(calendar.read_bytes(), b'{"posts":[{"id":"keep"}]}')

    def test_missing_companion_does_not_create_a_workspace(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            report = diagnostics.inspect(root / "campaigns", root / "missing-companion")
            self.assertEqual(report["result"], "NEEDS_SETUP")
            self.assertFalse(report["checks"]["companion"]["ok"])
            self.assertEqual(list(root.iterdir()), [])

    @unittest.skipUnless(shutil.which("node"), "Node required for the native bridge")
    def test_old_gate_is_rejected_before_it_can_create_calendar_rows(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            src = root / "companion" / "src"
            src.mkdir(parents=True)
            (src / "posting-calendar.mjs").write_text("export const autoCheckVersion = 1;", encoding="utf-8")
            run = subprocess.run(["node", str(HERE / "bridge.mjs"), "checked-stage", str(src.parent),
                                  str(root / "working")], input=json.dumps({"posts": []}), text=True,
                                 capture_output=True, timeout=30)
            self.assertNotEqual(run.returncode, 0)
            self.assertIn("different AutoCheck versions", run.stderr)
            self.assertFalse((root / "working").exists())
