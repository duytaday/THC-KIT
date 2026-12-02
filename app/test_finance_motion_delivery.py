"""Media regressions for the V11 handoff; run against the rendered local fixtures."""
import unittest
from automarketing import finance_motion as fm, forex_handoff as fx
from automarketing.reference_review import read

class FinanceMotionDelivery(unittest.TestCase):
    @unittest.skipUnless((fm.ART/"vid4/episode.json").is_file(), "Requires local QTC vid4 reference media")
    def test_old_cut_fails_new_charts(self):
        plan=fm.ART/'vid4/episode.json'
        result=fm.evaluate(read(plan)['parent'],plan)
        self.assertEqual(result['status'],'REWORK')
        self.assertIn('demo.distinct_charts',result['issues'])

    @unittest.skipUnless((fm.ART/"vid3-review/episode.json").is_file(), "Requires local licensed review footage")
    def test_usable_preview_still_blocks_master(self):
        folder=fm.ART/'vid3-review'
        result=fx.evaluate(folder/'edit.mp4',folder/'episode.json')
        self.assertEqual(result['issues'],['fx.preview_not_release'])
        self.assertTrue(fx.still_has_sample_mark(fm.ART/'pixta-review.mp4'))

    @unittest.skipUnless(all((fm.ROOT/"output"/f"{ep}-v11-flow/body/episode.json").is_file() for ep in fm.STOCK), "Requires episode source manifests")
    def test_no_stock_reuse_between_episodes(self):
        clips=[e for ep in fm.STOCK for e in fm.make_plan(ep)['edits'] if e['kind']=='broll']
        self.assertEqual(len({e['sha256'] for e in clips}),len(clips))

if __name__=='__main__':
    unittest.main()

