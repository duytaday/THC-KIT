"""Acceptance cases for contract, the native renderer and approval invalidation."""

import copy
import json
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from engine import media
import opening_motion as motion
import opening_motion_component as component


class OpeningMotionTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root/"voice-source.mp4"
        self.source.write_bytes(b"episode bytes")
        self.transcript = self.root/"words.json"
        rows = [
            {"word":"Giá","start":0,"end":.2}, {"word":"vốn","start":.2,"end":.35},
            {"word":"hôm","start":.35,"end":.45}, {"word":"nay","start":.45,"end":.5},
            {"word":"sau","start":2.1,"end":2.25}, {"word":"thuế","start":2.25,"end":2.50},
        ]
        media.write_json(self.transcript,[{"words":rows}])
        self.request = self.root/"request.json"
        self.data = {
            "opening_hook":copy.deepcopy(motion.CONTRACT),
            "recording":self.source.name,"recording_sha256":media.sha(self.source),
            "transcript":self.transcript.name,"profile":"16:9",
            "content":{
                "quote":"Giá vốn hôm nay sau thuế","headline":"Giá vốn hôm nay","context":"Hôm nay",
                "emphasis":"Giá vốn","contrast":"Sau thuế?","emphasis_start":0,"contrast_start":2.1,
            },
            "layout":{"lane":[.53,.17,.43,.32],"presenter_side":[.48,.20,.006,.44],
                      "face":[.07,.15,.39,.65],"captions":[.09,.85,.80,.10]},
        }
        self.save()

    def save(self):
        media.write_json(self.request,self.data)

    def test_half_open_quantization(self):
        self.assertEqual(motion.frame_count(Fraction(30),3),90)
        self.assertEqual(motion.frame_count(Fraction(60),3),180)
        fps = Fraction(30000,1001)
        count = motion.frame_count(fps,3)
        self.assertLess((count-1)/fps,3)
        self.assertGreater(count/fps,3)

    def test_invalid_contract_missing_asset_and_runtime(self):
        self.data["opening_hook"]["added_timeline_duration_seconds"] = 3
        self.save()
        with self.assertRaisesRegex(ValueError,"Invalid opening_hook"):
            motion.episode(self.request)
        self.data["opening_hook"] = copy.deepcopy(motion.CONTRACT)
        self.data["transcript"] = "missing.json"
        self.save()
        with self.assertRaisesRegex(ValueError,"Missing opening asset"):
            motion.episode(self.request)
        with patch.object(motion,"FONT",self.root/"missing.ttf"):
            with self.assertRaisesRegex(ValueError,"Missing bundled"):
                motion.installed()

    def test_grounding_and_collision(self):
        self.assertEqual(motion.episode(self.request)[-1],self.data)
        self.data["content"]["emphasis"] = "25 triệu"
        self.save()
        with self.assertRaisesRegex(ValueError,"phrase from this recording"):
            motion.episode(self.request)
        self.data["content"]["emphasis"] = "Giá vốn"
        self.data["content"]["contrast_start"] = 1.2
        self.save()
        with self.assertRaisesRegex(ValueError,"word anchor"):
            motion.episode(self.request)
        self.data["content"]["contrast_start"] = 2.1
        self.data["layout"]["lane"] = [.06,.18,.45,.32]
        self.save()
        with self.assertRaisesRegex(ValueError,"protected face"):
            motion.episode(self.request)

    def test_static_or_late_graphic_fails(self):
        with self.assertRaisesRegex(ValueError,"lacks motion"):
            motion.verify_motion(["constant"]*90+["black"],90,Fraction(30))
        with self.assertRaisesRegex(ValueError,"lacks motion"):
            motion.verify_motion(["black"]+[str(n) for n in range(89)]+["black"],90,Fraction(30))

    def test_variant_events_and_second_episode_content(self):
        alternative = copy.deepcopy(self.data)
        alternative["content"].update(headline="Mức thay đổi của chi phí quản lý",context="Chi phí quản lý",
                                      emphasis="Chi phí",contrast="Sau thuế?",emphasis_start=.1)
        for name in component.STYLES:
            first = component.render(self.data,name,Fraction(30),90)
            second = component.render(alternative,name,Fraction(30000,1001),90)
            self.assertTrue("giá vốn" in first.casefold())
            self.assertTrue("chi phí" in second.casefold())
            self.assertTrue("giá vốn" not in second.casefold())
            self.assertIn("0:00:00.00",second)
            self.assertNotIn("0:00:03.01",second)
        self.assertEqual(len({component.render(self.data,n,Fraction(30),90) for n in component.STYLES}),3)

    def test_creator_selection_bound_to_current_input(self):
        runtime = {"test":1}
        signed = {"identity":{"request":str(self.request),"plan":self.data,
                              "recording":media.sha(self.source),"transcript":media.sha(self.transcript)},
                  "kind":"audition","id":"fake-audition-fixture","variants":{"C":{"sha256":"fixture"}}}
        with patch.object(motion,"receipt",return_value=copy.deepcopy(signed)), patch.object(
                motion,"installed",return_value=runtime):
            with self.assertRaisesRegex(ValueError,"reviewed MP4"):
                motion.select("fixture","C","Fixture creator","different",self.root)
            selected = motion.select("fixture","C","Fixture creator","fixture",self.root)
            approved = motion.preset(selected["preset"],runtime)
            self.assertEqual(approved["variant"],"C")
            self.assertNotIn("content",approved)
            self.data["content"]["headline"] = "Hôm nay"
            self.save()
            with self.assertRaisesRegex(ValueError,"changed after rendering"):
                motion.select("fixture","C","Fixture creator","fixture",self.root)
            with self.assertRaisesRegex(ValueError,"outdated"):
                motion.preset(selected["preset"],{"test":2})


if __name__=="__main__":
    unittest.main()
