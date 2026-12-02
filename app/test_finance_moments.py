
"""Development fixtures for the creative layer, independent of the sealed evaluation split."""
import copy
import unittest

import finance_contract as f
import finance_moments as m
from test_finance_contract import SOURCE, calculator_doc, check, document, review


def creative(base=None):
    doc=base or document()
    doc["attention_plan"]=[{"scene_id":key,"stage":stage}
                           for key,stage in [("hook","hook"),("demo","primary"),("cta","cta")]]
    doc["moments"]=[dict(moment_id="focus",scene_id="demo",episode_id="take-a",
        source=dict(recording_id="take-a",recording_hash=SOURCE,source_start=3.4,source_end=6.7,
                    exact_quote="Spoken demo",word_or_action_anchor=doc["scenes"][1]["timing"]["anchors"][0]["id"]),
        editorial_intent=dict(viewer_question="Are we back?",key_insight="The smaller base matters",
                           why_this_deserves_emphasis="Recovery is the new information",
                           expected_takeaway="Still below the high",forbidden_implications=["Peak recovered"]),
        creative=dict(treatment="common_scale",intensity="primary",comparison_unit="currency units",
                      comparison_scale="Shared fixed baseline",contrast_with_previous_beat="Calm to reveal",
                      focal_point="96 versus 100",setup="Show the base",reveal="Reveal after narration",
                      readable_hold="Through result",exit="Return to presenter",payoff_scene_id="cta"),
        audio=dict(voice_protection_span=[3.4,6.7],music_behavior="off",sfx_intent="silence"),
        fallback=dict(simpler_treatment="Presenter",trigger="Runtime missing"))]
    return doc


def assessment():
    a=review()
    a["moments"]={"focus":{k:{"score":4,"frame":112,"evidence":"Synthetic test frame"}
                            for k in m.DIAGNOSTICS}}
    return a


class CreativeDevelopment(unittest.TestCase):
    def test_variants_same_episode_with_and_without_moment(self):
        result=f.plan_variants({"A":document(),"B":creative(),"C":creative()})
        self.assertEqual(result["status"],"NEEDS_REVIEW")
        self.assertNotEqual(result["candidates"]["A"],result["candidates"]["B"])

    def test_semantic_gate_catches_wrong_concept_despite_pretty_motion(self):
        doc=creative()
        doc["scenes"][1]["visual"]["concept"]="win rate"
        self.assertEqual(check(doc,assessment=assessment())["status"],"NEEDS_REVISION")

    def test_hold_needs_to_be_readable(self):
        a=assessment()
        a["moments"]["focus"].update(hold_readable=False,hold_observation={"frame":112,"evidence":"Too brief"})
        self.assertEqual(check(creative(),assessment=a)["status"],"NEEDS_REVISION")

    def test_quiet_passage_depends_on_context(self):
        doc=creative()
        doc["moments"][0]["creative"]["treatment"]="quiet_emphasis"
        a=assessment()
        self.assertTrue(check(doc,assessment=a)["eligible_for_native_review"])
        a["moments"]["focus"]["contrast"]["score"]=1
        self.assertFalse(check(doc,assessment=a)["eligible_for_native_review"])

    def test_matching_cue_cannot_override_voice_gate(self):
        a=assessment()
        a["gates"]["speech_audio"].update(status="FAIL",evidence="Masked consonant at the cue")
        self.assertEqual(check(creative(),assessment=a)["status"],"BLOCKED")

    def test_payoff_required(self):
        doc=creative()
        doc["moments"][0]["creative"]["payoff_scene_id"]="other-episode"
        with self.assertRaisesRegex(ValueError,"same episode"):
            f.validate(doc)

    def test_callback_only_to_this_episodes_hook(self):
        doc=creative()
        c=doc["moments"][0]["creative"]
        c.update(treatment="callback",callback_scene_id="hook")
        f.validate(doc)
        c["callback_scene_id"]="previous-hook"
        with self.assertRaisesRegex(ValueError,"earlier hook"):
            f.validate(doc)

    def test_wrong_intermediate_number_blocks(self):
        doc=creative(calculator_doc())
        a=assessment()
        row=dict(frame=150,evidence="Intermediate decoded frame",claim_id="change-1",shown=100)
        a["moments"]["focus"]["overshoots"]=[row]
        self.assertEqual(check(doc,assessment=a)["status"],"BLOCKED")
        row["shown"]=96
        self.assertTrue(check(doc,assessment=a)["eligible_for_native_review"])

    def test_humor_needs_approval_and_clear_takeaway(self):
        doc=creative()
        c=doc["moments"][0]["creative"]
        c["treatment"]="humor"
        with self.assertRaisesRegex(ValueError,"approval"):
            f.validate(doc)
        c["creator_approved_humor"]=True
        a=assessment()
        a["moments"]["focus"]["clarity"]["score"]=1
        self.assertFalse(check(doc,assessment=a)["eligible_for_native_review"])

    def test_missing_runtime_keeps_draft(self):
        self.assertFalse(check(creative(),plan={},assessment=assessment())["eligible_for_native_review"])

    def test_reduce_intensity_invalidates_only_dependent_scene(self):
        before=creative()
        after=copy.deepcopy(before)
        after["moments"][0]["creative"]["intensity"]="subtle"
        self.assertEqual(f.changed_scenes(before,after),["demo"])
        self.assertEqual(f.plan_variants({"A":before,"B":after})["status"],"NEEDS_REVIEW")

    def test_recording_or_anchor_change_needs_remap(self):
        doc=creative()
        src=doc["moments"][0]["source"]
        src["recording_hash"]="e"*64
        with self.assertRaisesRegex(ValueError,"take"):
            f.validate(doc)
        src["recording_hash"]=SOURCE
        src["word_or_action_anchor"]="old-save-point"
        with self.assertRaisesRegex(ValueError,"scene anchor"):
            f.validate(doc)

    def test_model_scores_and_missing_human_evidence_never_approve(self):
        a=assessment()
        a["origin"]="model"
        self.assertFalse(check(creative(),assessment=a)["eligible_for_native_review"])
        a["origin"]="human"
        del a["moments"]["focus"]["recall"]
        checked=check(creative(),assessment=a)
        self.assertEqual(checked["moments"]["focus"]["recall"]["status"],"UNKNOWN")

    def test_after_speech_reveal_respects_source_clock(self):
        doc=creative()
        c=doc["moments"][0]["creative"]
        # Two seconds were removed upstream. 5.30s starts on source frame 159.
        for s in doc["scenes"][1:]:
            for anchor in s["timing"]["anchors"]:
                anchor["output_frame"]-=60
        clock={"keep":[[0,2],[4,10]],"proof":[{"id":"display"}]}
        # The hook and demo must each fit in one kept span.
        scene=doc["scenes"][1]
        scene["recording"]["source_start"]=4
        scene["timing"]["anchors"][0].update(source_pts=4.5,output_frame=75)
        doc["moments"][0]["source"]["source_start"]=4.25
        doc["moments"][0]["audio"]["voice_protection_span"]=[4.25,6.7]
        c.update(reveal_after_source_pts=5.30,reveal_output_frame=98)
        result=check(doc,plan=clock,assessment=assessment())
        self.assertTrue(any("post-speech" in x["observation"] for x in result["findings"]))
        c["reveal_output_frame"]=99
        result=check(doc,plan=clock,assessment=assessment())
        self.assertFalse(any("post-speech" in x["observation"] for x in result["findings"]))

    def test_approved_recipe_is_portable(self):
        recipe=m.recipe(creative()["moments"][0])
        self.assertEqual(recipe["treatment"],"common_scale")
        self.assertNotIn("focus",str(recipe))
        self.assertNotIn("96",str(recipe))
        self.assertNotIn(SOURCE,str(recipe))

    def test_candidates_preserve_words_and_source_position(self):
        sample=[dict(exact_quote="Nhưng sau 10 năm, sẽ là 148 triệu đồng.",source_start=20.02,source_end=20.98)]
        cand=m.candidates(sample)[0]
        self.assertEqual(cand["exact_quote"],sample[0]["exact_quote"])
        self.assertEqual(cand["candidate_reasons"],["contrast","quantity"])
        self.assertFalse(cand["selected"])


