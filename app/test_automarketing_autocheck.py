from contextlib import closing
from datetime import date
import hashlib
import json
from pathlib import Path
from subprocess import CompletedProcess
import tempfile
import unittest
from unittest.mock import patch

from automarketing import autocheck, autocheck_eval, calendar_binding, native, planning, remediation, team_eval
from automarketing.store import Store, atomic_json, digest, json_text, load_json, utc


class AutoCheckTests(unittest.TestCase):

    def test_planned_demo_review_covers_only_the_exact_scene_cues(self):
        from automarketing.presenter_demo import cue_id

        say = "Đây là kết quả."
        shots = [{"scene":name, "say":say, "visual":"demo"} for name in ("first", "again")]
        cues = [{"start":1, "end":2, "text":"Đây là"}, {"start":2, "end":3, "text":"kết quả."},
                {"start":4, "end":5, "text":say}]

        def check(readings, captions=cues):
            return autocheck.native_demo_checks(captions,shots,readings,"CAMPAIGN_BRIEF",
                                               {},Path("master.mp4"),(1080,1920),6)

        findings = check({})
        self.assertEqual([(f["location"], f["master_ranges"]) for f in findings],
                         [("first",[[1,3]]), ("again",[[4,5]])])
        passed = {"scope":"capture", "verdict":"PASS", "cues":[cue_id(c) for c in cues[:2]]}
        self.assertEqual([f["location"] for f in check({"first":passed, "again":passed})], ["again"])
        self.assertEqual(len(check({"first":{**passed, "scope":"fixture"}})), 2)
        self.assertEqual(len(check({"first":{**passed, "cues":passed["cues"][:1]}})), 2)
        shared = [{"start":1, "end":5, "text":f"{say} {say}"}]
        self.assertEqual([f["observed"]["evidence"] for f in check({"first":passed}, shared)],
                         ["UNMAPPED", "UNMAPPED"])

    def test_pickup_resolution_is_bound_to_scene_and_checked_successor(self):
        with tempfile.TemporaryDirectory() as temp, closing(Store(temp)) as store:
            cid = "qtc-test"
            store.db.execute("INSERT INTO campaign VALUES(?,?,?,?)", (cid, "{}", digest({}), "fixture"))
            parent = dict(export="thc-parent", mp4_sha256="a"*64, revision=2, script_sha256="c"*64)
            child = {**parent, "export":"thc-child", "mp4_sha256":"b"*64, "revision":3}
            repair = dict(scene="save", export=parent["export"], sha256=parent["mp4_sha256"], revision=2)
            spec = dict(recipe="thc-existing-master", creative="clip")
            # Importing the child before the baseline must not affect lineage.
            for version, source, extra in (
                ("v-fixed", child, {"pickup_repair":repair}),
                ("v-base", parent, {}),
                ("v-other-script", {**parent, "script_sha256":"d"*64}, {}),
            ):
                store.db.execute("INSERT INTO release VALUES(?,?,?,?,?,?,?,?)", (
                    cid, version, "clip", json_text({**spec, **extra, "source":source}),
                    "NEEDS_REVIEW", source["mp4_sha256"], version+"-manifest", "fixture",
                ))

            def save_check(version, feedback):
                release = store.release(cid, version)
                report = dict(asset_sha256=release["sha"], manifest_sha=release["manifest_sha"],
                              feedback=feedback, destinations={}, decision="REWORK")
                fingerprint = digest(report)
                report["fingerprint"] = fingerprint
                store.db.execute(
                    "INSERT INTO autocheck_run(campaign,release,fingerprint,report,at) VALUES(?,?,?,?,?)",
                    (cid, version, fingerprint, json_text(report), "fixture"),
                )

            def finding(scene):
                return dict(team="AutoVideo", rule="scene.pickup", location=scene,
                            thc_repair=dict(revision=2, patch={"demo":{
                                "beat":scene, "export":parent["export"], "sha256":parent["mp4_sha256"]
                            }}))

            save_check("v-base", [finding("save"), finding("save-again")])
            save_check("v-other-script", [finding("save")])
            def open_items():
                return {(f["version"],f["location"]) for f in autocheck.feedback(store,cid,"AutoVideo")}

            self.assertIn(("v-base","save"), open_items())
            save_check("v-fixed", [dict(team="AutoVideo", rule="duration.brief", location="video.mp4")])
            self.assertEqual(open_items(), {
                ("v-base","save-again"), ("v-other-script","save"), ("v-fixed","video.mp4")
            })
            by_scene = {f["location"]:f for f in autocheck.feedback(store,cid,"AutoVideo","v-base")}
            self.assertEqual(by_scene["save"]["resolved_by"], "v-fixed")
            self.assertIn("thc_repair", by_scene["save-again"])

            save_check("v-fixed", [dict(team="THC AutoEdit", rule="package.integrity", location="package.json")])
            self.assertIn(("v-base","save"), open_items())

    def test_narration_compares_rate_value_sign_unit_and_word_order(self):
        def compare(script, observed):
            expected = autocheck.utterance_tokens([{"scene":"01", "say":script}], "say")
            actual = autocheck.utterance_tokens([{"start":1, "end":2, "text":observed}], "text")
            return autocheck.first_word_difference(expected, actual)

        for written, read in (
            ("4%", "bốn phần trăm"),
            ("14%", "mười bốn phần trăm"),
            ("24%", "hai mươi tư phần trăm"),
            ("115%", "một trăm mười lăm phần trăm"),
            ("−0,05%", "âm không phẩy không năm phần trăm"),
            ("+4,50 %", "dương bốn phẩy năm phần trăm"),
            ("5 điểm %", "năm điểm phần trăm"),
        ):
            with self.subTest(written=written, read=read):
                self.assertIsNone(compare("Giữ ở " + written, "Giữ ở " + read))
        for written, read in (
            ("4%", "mười bốn phần trăm"),
            ("4 điểm phần trăm", "bốn phần trăm"),
            ("4%", "âm bốn phần trăm"),
            ("4%", "bốn triệu đồng"),
            ("4.000%", "bốn phần trăm"),
            ("0,05%", "không phẩy năm phần trăm"),
            ("Không vượt 4%", "Vượt bốn phần trăm"),
            ("14%", "mười. Bốn phần trăm"),
            ("14%", "mười, bốn phần trăm"),
        ):
            with self.subTest(written=written, read=read):
                self.assertIsNotNone(compare(written, read))
        self.assertEqual(compare("Giữ ở 4%", "giữ ở mười bốn phần trăm"),
                         {"expected":"4%", "observed":"14%", "scene":"01", "at":1})

    def test_narration_preserves_start_of_rate_across_whisper_words(self):
        words = [
            {"text":"bốn", "start":3.8, "end":4.1},
            {"text":"phần", "start":4.15, "end":4.35},
            {"text":"trăm.", "start":4.4, "end":4.6},
        ]
        self.assertEqual(autocheck.utterance_tokens(words, "text"), [(("4", "%"), 3.8)])
        words[1]["start"] = 5.4
        words[1]["end"] = 5.7
        words[2]["start"] = 5.7
        words[2]["end"] = 5.9
        self.assertGreater(len(autocheck.utterance_tokens(words, "text")), 1)

    def test_presenter_checks_separate_caption_reflow_from_audio(self):
        from automarketing.store import atomic_text
        from engine import media

        with tempfile.TemporaryDirectory() as temp, closing(Store(temp)) as store:
            cid = "qtc-test"
            brief = {"id":cid, "sources":[{"id":"example", "kind":"illustration", "uri":"local:illustration",
                                          "claim":"Ví dụ không vượt 4%."}]}
            store.db.execute("INSERT INTO campaign VALUES(?,?,?,?)", (cid, json.dumps(brief), digest(brief), "fixture"))
            folder = store.folder(cid, "v-test")
            caption = "1\n00:00:00,000 --> 00:00:01,000\nVí dụ không\n\n2\n00:00:01,000 --> 00:00:02,000\nvượt 4%.\n"
            atomic_text(folder/"captions.srt", caption)
            binding = dict(sha256="a"*64, script_sha256="b"*64, captions_sha256=media.sha(folder/"captions.srt"))
            shots = [dict(scene="one", say="Ví dụ không vượt 4%.", sources=["example"])]
            with patch.object(autocheck, "presenter_binding", return_value=(binding, shots)):
                checks, evidence = autocheck.presenter_checks(store, cid, folder, {}, {}, brief)
                self.assertEqual([c["rule"] for c in checks], ["native.audio_review"])
                self.assertIsNone(evidence)
                artifact = store.folder(cid)/"observation"
                atomic_text(artifact, "Synthetic ASR fixture")
                sha = media.sha(artifact)
                evidence_file = autocheck.audio_evidence_file(store, cid, sha)
                evidence_file.parent.mkdir(parents=True)
                artifact.replace(evidence_file)
                reading = {**binding, "evidence_sha256":sha, "verdict":"MATCH", "observation":None}
                store.event(cid, "presenter.audio_checked", reading)
                checks, event = autocheck.presenter_checks(store, cid, folder, {}, {}, brief)
                self.assertIn("native.audio_review", [c["rule"] for c in checks])
                self.assertIsNone(event)
                store.event(cid, "presenter.audio_checked", {**reading, "normalizer":autocheck.rules.NARRATION_RULE})
                checks, event = autocheck.presenter_checks(store, cid, folder, {}, {}, brief)
                self.assertEqual(checks, [])
                self.assertEqual(event["evidence_sha256"], sha)
                for wrong in (caption.replace("vượt 4%", "vượt 14%"), caption.replace("Ví dụ không", "Ví dụ")):
                    atomic_text(folder/"captions.srt", wrong)
                    checks, _ = autocheck.presenter_checks(store, cid, folder, {}, {}, brief)
                    self.assertIn("native.transcript", [c["rule"] for c in checks])
                atomic_text(folder/"captions.srt", caption)
                atomic_text(evidence_file, "Changed evidence")
                checks, evidence = autocheck.presenter_checks(store, cid, folder, {}, {}, brief)
                self.assertIsNone(evidence)
                self.assertIn("native.audio_review", [c["rule"] for c in checks])

    def test_narration_review_realigns_after_omitted_negation(self):
        shots = [{"scene":"A", "say":"Không vượt 4%."}, {"scene":"B", "say":"Đọc lại báo cáo."}]
        heard = [
            {"text":text, "start":start, "end":start+.2}
            for text, start in (("vượt", .9), ("bốn", 1.2), ("phần", 1.4), ("trăm.", 1.6),
                                ("đọc", 2.5), ("lại", 2.9), ("báo", 3.1), ("giáo.", 3.4))
        ]
        report = autocheck.rules.narration_review(shots, "say", heard, 3.7)
        missing, wrong = report["mismatch_groups"]
        self.assertEqual((missing["expected"], missing["observed"], missing["expected_rows"]), ("không", "", ["A"]))
        self.assertEqual(missing["listen_range_seconds"], [0, 1.3])
        self.assertEqual(missing["range_basis"], "estimated_between_asr_words")
        self.assertEqual((wrong["expected"], wrong["observed"], wrong["expected_rows"]), ("cáo", "giáo", ["B"]))
        self.assertEqual(wrong["listen_range_seconds"], [3, 3.7])
        self.assertEqual(wrong["range_basis"], "asr_words_with_context")
        self.assertEqual(autocheck.rules.narration_review(shots[:1], "say",
            [{"text":"Không vượt bốn phần trăm.", "start":0, "end":2}], 2)["mismatch_groups"], [])

    def test_dashboard_audio_links_bind_to_current_release_and_review(self):
        from automarketing.dashboard import bound_narration, feedback_item
        from engine import media

        with tempfile.TemporaryDirectory() as temp, closing(Store(temp)) as store:
            cid, rid = "qtc-test", "v-audio"
            folder = store.folder(cid, rid)
            folder.mkdir(parents=True)
            master, captions = folder/"video.mp4", folder/"captions.srt"
            master.write_bytes(b"video identity fixture")
            captions.write_bytes(b"caption identity fixture")
            binding = dict(sha256=media.sha(master), script_sha256="b"*64, captions_sha256=media.sha(captions))
            spec = dict(source=dict(script_sha256=binding["script_sha256"], captions=binding["captions_sha256"]))
            store.db.execute("INSERT INTO campaign VALUES(?,?,?,?)", (cid, "{}", "fixture", "fixture"))
            store.db.execute("INSERT INTO release VALUES(?,?,?,?,?,?,?,?)",
                             (cid, rid, "creative", json_text(spec), "NEEDS_REVIEW", binding["sha256"], "fixture", utc()))
            review = autocheck.rules.narration_review([{"say":"Không vượt 4%."}], "say",
                                                     [{"text":"Vượt 14%.", "start":1, "end":2}], 3)
            payload = json_text({**binding, "listening_review":review}).encode()
            sha = hashlib.sha256(payload).hexdigest()
            evidence = autocheck.audio_evidence_file(store, cid, sha)
            evidence.parent.mkdir(parents=True)
            evidence.write_bytes(payload)
            receipt = {**binding, "evidence_sha256":sha, "verdict":"REWORK", "normalizer":autocheck.rules.NARRATION_RULE}
            store.event(cid, "presenter.audio_checked", receipt)
            finding = dict(rule="native.audio_review", team="THC AutoEdit", location="video.mp4", fix="Listen.",
                           observed=dict(evidence_sha256=sha, mismatch_count=len(review["mismatch_groups"])))
            release = dict(id=rid, sha=binding["sha256"])
            self.assertEqual(bound_narration(store,cid,release,finding), review)
            card = feedback_item(finding, "versions/v-audio/video.mp4", review)
            self.assertIn("versions/v-audio/video.mp4#t=", card)
            self.assertIn("Whisper nhận · 14%", card)
            self.assertIsNone(bound_narration(store,cid,{**release,"sha":"e"*64},finding))
            master.write_bytes(b"replaced video")
            self.assertIsNone(bound_narration(store,cid,release,finding))
            master.write_bytes(b"video identity fixture")
            evidence.write_bytes(b"replaced observation")
            self.assertIsNone(bound_narration(store,cid,release,finding))
            evidence.write_bytes(payload)
            store.event(cid, "presenter.audio_checked", {**receipt, "evidence_sha256":"f"*64})
            self.assertIsNone(bound_narration(store,cid,release,finding))
            self.assertNotIn("data-review-start", feedback_item(finding, "versions/v-audio/video.mp4"))
            finding["observed"]["confirmed_differences"] = [{"range_seconds":[1,2], "note":"Nghe ra 14%."}]
            self.assertNotIn("data-review-start", feedback_item(finding, "versions/v-audio/video.mp4"))
            self.assertIn("data-review-start", feedback_item(finding, "versions/v-audio/video.mp4", review))

    def test_all_teams_have_passing_and_rejected_fixtures(self):
        for team in autocheck.TEAMS:
            with self.subTest(team=team):
                report=autocheck_eval.replay(team=team)
                self.assertTrue(report["passed"])
                cases=report["baseline"]["results"]
                self.assertTrue(any(not c["expected"] for c in cases))
                self.assertTrue(any(c["expected"] for c in cases))

    def test_license_is_bound_to_media_and_individual_accounts(self):
        destinations=["youtube:Q","facebook_page:Q"]
        spec={"rights_id":"local","destinations":destinations}
        record={"id":"local","basis":"owned","evidence":"original media record","sha256":"a"*64,
                "until":str(date.today()),"destinations":destinations[:1]}
        result=autocheck.media_rights({"media_rights":[record]},spec,record["sha256"])
        self.assertEqual([(r["rule"],r["destination"]) for r in result],[("asset.rights_scope",destinations[1])])
        self.assertEqual(autocheck.media_rights({"media_rights":[record]},spec,"b"*64)[0]["rule"],"asset.rights")
        self.assertEqual(autocheck.media_rights({"media_rights":[{**record,"until":"2000-01-01"}]},spec,record["sha256"])[0]["rule"],"asset.rights")

    def test_post_render_rights_are_checked_against_the_master_and_record_history(self):
        with tempfile.TemporaryDirectory() as tmp, closing(Store(Path(tmp))) as store:
            brief = load_json(Path(__file__).resolve().parents[1] / "examples/automarketing/qtc-brief.json")
            cid = planning.register(store, brief)
            version = "mpt-draft"
            folder = store.folder(cid, version)
            folder.mkdir(parents=True)
            mp4 = folder / "video.mp4"
            mp4.write_bytes(b"package identity fixture")
            sha = hashlib.sha256(mp4.read_bytes()).hexdigest()
            spec = {"recipe": "moneyprinter-local-v1", "destinations": brief["destinations"]}
            manifest = {"video_sha256": sha, "files": {mp4.name: sha}}
            atomic_json(folder / "package.json", manifest)
            with store.tx():
                store.db.execute("INSERT INTO release VALUES(?,?,?,?,?,?,?,?)",
                                 (cid, version, "creative", json_text(spec), "NEEDS_REVIEW", sha, digest(manifest), utc()))
            record = {"sha256": sha, "basis": "owned", "operator": "fixture", "evidence": "Generated test file",
                      "destinations": brief["destinations"][:1]}
            with self.assertRaisesRegex(ValueError, "exact"):
                native.record_rights(store, cid, version, {**record, "sha256": "0" * 64})
            first = native.record_rights(store, cid, version, record)
            self.assertEqual(native.record_rights(store, cid, version, record), first)
            self.assertEqual(
                {item["destination"] for item in autocheck.media_rights(brief, spec, sha, first)},
                set(brief["destinations"][1:]),
            )
            revoked = {**record, "basis": "revoked", "destinations": [], "evidence": "Withdraw the test permission"}
            with self.assertRaisesRegex(ValueError, "current receipt"):
                native.record_rights(store, cid, version, revoked, first["receipt"] + 1)
            latest = native.record_rights(store, cid, version, revoked, first["receipt"])
            self.assertEqual(latest["replaces"], first["receipt"])
            self.assertEqual(autocheck.media_rights(brief, spec, sha, latest)[0]["rule"], "asset.rights")
            self.assertEqual(store.release(cid, version)["sha"], sha)
            mp4.write_bytes(b"tampered")
            with self.assertRaisesRegex(ValueError, "Changed or missing"):
                native.record_rights(store, cid, version, record, latest["receipt"])

    def test_rendered_demo_requires_distinct_ordered_reference_regions(self):
        cue={"start":1,"end":4,"text":"App đã lưu"}
        payloads=[bytes([x,191,32])*(72*72) for x in (1,2,3)]
        stages={name:{"at":1+i,"roi":[10,10,100,120],"rgb_sha256":hashlib.sha256(payloads[i]).hexdigest()}
                for i,name in enumerate(("control","action","result"))}
        bundle={"cues":[{"start":1,"claim":cue["text"],**stages}]}
        with patch.object(autocheck.subprocess,"run",side_effect=[CompletedProcess([],0,p) for p in payloads]):
            self.assertTrue(autocheck.demo_matches(bundle,cue,Path("master.mp4"),(1080,1920),4))
        self.assertFalse(autocheck.demo_matches({"cues":[{"start":1,"claim":cue["text"],"action":stages["action"]}]},
                                               cue,Path("master.mp4"),(1080,1920),4))
        self.assertFalse(autocheck.reference_matches(Path("master.mp4"),{**stages["result"],"roi":[9000,0,5,6]},(1080,1920),4))

    def test_shared_calendar_requires_explicit_enrollment_before_first_handoff(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            calendar=root/"publishing.json"
            atomic_json(calendar,{"accounts":[],"posts":[{"id":"legacy","targets":[{"platform":"facebook_page","account":"QuanTechCap","status":"ready"}]}]})
            store=Store(root/"workspace")
            try:
                sample=load_json(Path(__file__).resolve().parents[1]/"examples/automarketing/qtc-brief.json")
                cid=planning.register(store,sample)
                with self.assertRaises(ValueError):
                    calendar_binding.bind(store,cid,calendar,True)
                cid=planning.register(store,{**sample,"id":"production-example","kind":"CAMPAIGN_BRIEF"})
                preview=calendar_binding.bind(store,cid,calendar)
                self.assertEqual(preview["existing_rows_without_receipt"],1)
                self.assertFalse(calendar.with_name(calendar.name+".autocheck.json").exists())
                calendar_binding.bind(store,cid,calendar,True)
                self.assertTrue(calendar_binding.calendar_file(store,cid).samefile(calendar))
                self.assertEqual(len(load_json(calendar)["posts"]),1)
            finally:
                store.close()

    def test_calendar_binding_lists_pinned_drafts_and_refuses_a_scheduled_row(self):
        with tempfile.TemporaryDirectory() as tmp, closing(Store(Path(tmp) / "workspace")) as store:
            root = Path(tmp)
            sample = load_json(Path(__file__).resolve().parents[1] / "examples/automarketing/qtc-brief.json")
            cid = planning.register(store, {**sample, "kind": "CAMPAIGN_BRIEF"})
            isolated = calendar_binding.calendar_file(store, cid)
            version = "draft-version"
            sha = "a" * 64
            fingerprint = "b" * 64
            target = {"id": "d1", "platform": "facebook_page", "account": "QuanTechCap",
                      "status": "ready", "history": [], "publishAt": None}
            post = {"id": "draft", "targets": [target], "autoCheck":
                    {"campaign": cid, "version": version, "fingerprint": fingerprint}}
            atomic_json(isolated, {"posts": [post]})
            calendar = root / "private-calendar.json"
            atomic_json(calendar, {"posts": []})
            with store.tx():
                store.db.execute("INSERT INTO release VALUES(?,?,?,?,?,?,?,?)",
                                 (cid, version, "creative", "{}", "NEEDS_REVIEW", sha, "", utc()))
            atomic_json(store.folder(cid, version) / "autopost-receipt.json",
                        {"release": version, "calendar": str(isolated), "sha256": sha, "fingerprint": fingerprint,
                         "rows": [{"key": "draft/d1", "platform": "facebook_page", "account": "QuanTechCap"}]})
            self.assertEqual(calendar_binding.bind(store, cid, calendar)["draft_versions_to_recheck"], [version])
            target["publishAt"] = "2026-11-30T08:30:00+07:00"
            atomic_json(isolated, {"posts": [post]})
            with self.assertRaisesRegex(ValueError, "schedule"):
                calendar_binding.bind(store, cid, calendar, apply=True)
            self.assertFalse((store.folder(cid) / "autopost-binding.json").exists())
            self.assertFalse(calendar.with_name(calendar.name + ".autocheck.json").exists())

    def test_successive_scene_repairs_keep_other_edits_and_retries_are_idempotent(self):
        with tempfile.TemporaryDirectory() as temp:
            store = Store(Path(temp))
            try:
                brief = load_json(Path(__file__).resolve().parents[1] / "examples/automarketing/qtc-brief.json")
                campaign = planning.register(store, brief)
                original = planning.plan(store, campaign)
                first, second = brief["scenes"][:2]
                one = {"scene": first["id"], "set": {"line": "Mở đầu đã sửa.", "seconds": 7}}
                two = {"scene": second["id"], "set": {"caption": "Kiểm nguồn của kỳ báo cáo."}}
                revised = planning.plan(store, campaign, changes=one, base_version=original)
                final = planning.plan(store, campaign, changes=two, base_version=revised)
                self.assertEqual(final, planning.plan(store, campaign, changes=two, base_version=revised))
                self.assertEqual(final, planning.plan(store, campaign, changes=two, base_version=final))
                plan = json.loads(store.release(campaign, final)["spec"])
                self.assertEqual(plan["scene_repair_of"], revised)
                self.assertEqual(plan["scenes"][0]["line"], one["set"]["line"])
                self.assertEqual(plan["scenes"][1]["start"], 7)
                self.assertEqual(plan["scenes"][1]["caption"], two["set"]["caption"])
                self.assertEqual(store.db.execute("SELECT COUNT(*) FROM release").fetchone()[0], 3)
            finally:
                store.close()

    def test_numeric_repair_requires_one_scoped_answer_and_preserves_hashtags(self):
        a = {**autocheck_eval.SOURCE, "id": "a", "claim": "Tỷ lệ quý I là 4%."}
        other = {**a, "id": "b", "claim": "Tỷ lệ quý II là 14%."}
        before = "Tỷ lệ quý I là 14%. #taichinh"
        fix = remediation.single_amount(before, [other, a], channel=True)
        self.assertEqual(fix["after"], "Tỷ lệ quý I là 4%. #taichinh")
        self.assertEqual([r["id"] for r in fix["sources"]], ["a"])
        self.assertEqual(len(fix["sources"][0]["sha256"]), 64)
        self.assertIsNone(remediation.single_amount(before, [other], channel=True))
        for changed in ("Tỷ lệ quý I là 4–14%.", "Tỷ lệ quý I là 14 USD.",
                        "Tỷ lệ quý I là 14% và phí là 2%.", "Tỷ lệ quý I chưa đạt 14%."):
            with self.subTest(changed=changed):
                self.assertIsNone(remediation.single_amount(changed, [a]))
        disputed = {**a, "id": "b", "claim": "Tỷ lệ quý I là 8%."}
        self.assertIsNone(remediation.single_amount(before, [a, disputed], channel=True))
        conflict = autocheck.rules.figure_issues(["Tỷ lệ quý I là 4%."], [a, disputed], "scene")
        self.assertEqual([f["rule"] for f in conflict], ["source.conflict"])
        self.assertIsNone(remediation.single_amount(before, [{**a, "valid_until": "2000-01-01"}], channel=True))

    def test_workflow_leaves_conflicting_evidence_and_missing_demo_in_team_inbox(self):
        for missing_demo in (False, True):
            with self.subTest(missing_demo=missing_demo), tempfile.TemporaryDirectory() as temp, closing(Store(Path(temp))) as store:
                brief = load_json(Path(__file__).resolve().parents[1] / "examples/automarketing/qtc-brief.json")
                rate = {"id": "low", "claim": "Tỷ lệ minh họa là 4%.", "kind": "illustration",
                        "relevance": "Dữ liệu thử", "uri": "local:illustration"}
                brief["sources"] += [rate, {**rate, "id":"high", "claim":rate["claim"].replace("4%","14%")}]
                scene = brief["scenes"][1]
                scene.update(line=rate["claim"], sources=["low","high"] if not missing_demo else ["low"])
                if missing_demo:
                    scene["treatment"] = "demo"
                cid = planning.register(store, brief)
                rid = planning.plan(store, cid)
                with patch("automarketing.production.render") as render:
                    result = remediation.run(store, cid, rid, "unused")
                self.assertEqual(result["action"], "REWORK")
                render.assert_not_called()
                issues = autocheck.feedback(store, cid, rid=rid)
                self.assertIn("demo.pickup" if missing_demo else "source.conflict", {f["rule"] for f in issues})
                self.assertEqual(remediation.history(store,cid), [])
                self.assertEqual(store.db.execute("SELECT count(*) FROM release").fetchone()[0], 1)

    def test_automatic_repair_does_not_supersede_an_existing_manual_scene_change(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp))
            try:
                brief = load_json(Path(__file__).resolve().parents[1] / "examples/automarketing/qtc-brief.json")
                rate = {**autocheck_eval.SOURCE, "claim": "Tỷ lệ minh họa là 4%."}
                brief["sources"].append(rate)
                scene = brief["scenes"][1]
                scene.update(line=rate["claim"], sources=[rate["id"]])
                cid = planning.register(store, brief)
                seed = planning.plan(store, cid)
                broken = planning.plan(store, cid, changes={"scene": scene["id"], "set": {"line": "Tỷ lệ minh họa là 14%."}}, base_version=seed)
                chosen = planning.plan(store, cid, changes={"scene":scene["id"], "set":{"line":rate["claim"]}}, base_version=broken)
                self.assertEqual(remediation.manual_successor(store,cid,broken), chosen)
                result = remediation.run(store,cid,broken,"unused")
                self.assertEqual(result["action"], "REWORK")
                self.assertEqual(remediation.history(store,cid), [])
                self.assertEqual(store.db.execute("SELECT count(*) FROM release").fetchone()[0], 3)
            finally:
                store.close()

    def test_hill_climb_rejects_suite_without_independent_controls(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"suite.json"
            atomic_json(p,{"team":"AutoDesign","cases":{"easy":{"split":"development","expected":"PASS"}}})
            with self.assertRaisesRegex(ValueError,"held-out"):
                team_eval.compare("AutoDesign",p,p,p)
