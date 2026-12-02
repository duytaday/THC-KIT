import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from automarketing import reference_admission as admission
from automarketing import reference_workflow as flow

class ReferenceGuardrails(unittest.TestCase):
    def test_missing_receipt_blocks_tagged_video(self):
        with tempfile.TemporaryDirectory() as d:
            file=Path(d)/'cut.mp4'
            self.assertTrue(admission.requires_review(file,{'format':{'tags':{'comment':admission.TAG+admission.PROFILE}}}))
            with self.assertRaises(ValueError):admission.verify_review(file)

    def test_policy_survives_missing_container_tag(self):
        with tempfile.TemporaryDirectory() as d:
            file=Path(d)/'cut.mp4'
            self.assertTrue(admission.requires_review(file,{},dict(reference_profile=admission.PROFILE)))
            self.assertFalse(admission.requires_review(file,{}))
            with self.assertRaises(ValueError):admission.requires_review(file,{},dict(reference_profile='unknown'))

    def test_wrong_bytes_or_rules_block_review(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);receipt={'status':'PASS','sha256':'old','rules_sha256':'v1'}
            (root/'reference-review.json').write_text(json.dumps(receipt))
            for field,value in [('sha256','new'),('rules_sha256','v2'),('status','REWORK')]:
                with patch('automarketing.reference_review.evaluate',return_value={**receipt,field:value}):
                    with self.assertRaises(ValueError):admission.verify_review(root/'cut.mp4')

    def test_rework_retries_but_never_promotes_repeated_failure(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);plan=root/'episode.json';plan.write_text('{}')
            feedback={'status':'REWORK','sha256':'same','issues':[dict(rule='sfx.fx.sell',location=40,observed=dict(frame=1200,relative_db=-21))]}
            calls=[]
            def attempt(plan,work,settings):calls.append(dict(settings))
            with patch.object(flow,'evaluate',return_value=feedback):
                with self.assertRaises(ValueError):flow.qualify(plan,attempt)
            self.assertEqual(calls,[{},{'sfx.fx.sell':3}])
            self.assertFalse((root/'qualified').exists())

    def test_unrepairable_finding_returns_to_editor(self):
        self.assertEqual(flow.adjustments({'issues':[dict(rule='spoken.rate',observed='14%')]}),{})

if __name__=='__main__':unittest.main()

