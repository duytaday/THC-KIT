
import unittest
from pathlib import Path

import finance_contract as f
import finance_rules as r
from test_finance_contract import document, check

def demo():
    doc=document()
    doc["editorial_policy"]=r.POLICY_ID
    scene=doc["scenes"][1]
    scene["recording"]["exact_quote"]="100 triệu, nếu không gửi ngân hàng"
    scene["visual"]["keyword_binding"]={
        "quote":"không gửi ngân hàng","anchor_id":"demo-a","depicted_action":"presenter hands cash to the teller",
        "semantic_relation":"counterpoint","fit_mode":"cover","protected_roi":[.2,.2,.55,.50],
        "human_subject":"presenter","generated":True,"identity_reference_hashes":["a"*64,"b"*64],
        "concurrent_overlay":{"text":"Không gửi ngân hàng","frame":105},
    }
    return doc

class RulesDevelopment(unittest.TestCase):
    def test_same_frame_negation(self):
        doc=demo()
        f.validate(doc)
        row=doc["scenes"][1]["visual"]["keyword_binding"]
        row["concurrent_overlay"]["frame"]+=1
        with self.assertRaisesRegex(ValueError,"same frame"):
            f.validate(doc)

    def test_no_generic_broll_word(self):
        doc=demo()
        doc["scenes"][1]["visual"]["keyword_binding"]["quote"]="giao dịch chứng khoán"
        with self.assertRaisesRegex(ValueError,"recorded words"):
            f.validate(doc)

    def test_generated_needs_presenter_and_uniform_crop(self):
        doc=demo()
        row=doc["scenes"][1]["visual"]["keyword_binding"]
        row["human_subject"]="actor_in_real_footage"
        with self.assertRaisesRegex(ValueError,"presenter"):
            f.validate(doc)
        row.update(human_subject="presenter",fit_mode="stretch")
        with self.assertRaisesRegex(ValueError,"uniform"):
            f.validate(doc)

    def test_hook_rejects_cue_with_tail_even_if_peak_is_outside(self):
        doc=demo()
        plan={"proof":[{"id":"display"}],
              "finance_native_cues":[{"id":"coin","frame":62,"start_frame":59,"end_frame":65,"asset":"coin"}]}
        result=check(doc,plan=plan)
        self.assertEqual(result["status"],"BLOCKED")
        plan["finance_native_cues"][0]["start_frame"]=60
        result=check(doc,plan=plan)
        self.assertFalse(any("voice-only" in row["observation"] for row in result["findings"]))

    def test_prior_contract_is_supported(self):
        f.validate(document())

    def test_policy_invalidates_fresh_review(self):
        self.assertEqual(set(f.changed_scenes(document(),demo())),{"hook","demo","cta"})

