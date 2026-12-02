import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import asr_setup
import openai_speech
import speech


class OfficialWhisperTests(unittest.TestCase):
    def test_caption_keeps_percentage_together_at_a_cue_boundary(self):
        words = [
            {"text": "Tăng", "start": 0.0, "end": 0.2},
            {"text": "4", "start": 3.9, "end": 4.0},
            {"text": "%,", "start": 4.0, "end": 4.1},
        ]
        srt = openai_speech.caption_text(words)
        self.assertIn("4%,", srt)
        self.assertIn("00:00:03,900 --> 00:00:04,100", srt)
        self.assertEqual(words[1]["text"], "4")

    def test_opt_in_preserves_existing_faster_whisper_config(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {"CUTROOM_ASR_ENGINE": ""}):
            root = Path(folder)
            (root/"asr").mkdir()
            config = {"python":"legacy-python", "model":"ct2", "site":"legacy-site", "prefer_local":True}
            (root/"asr/config.json").write_text(json.dumps(config), encoding="utf8")
            self.assertEqual(asr_setup.configuration(root), config)
            self.assertEqual(asr_setup.configuration(root,"openai-whisper")["engine"], "openai-whisper")
            self.assertEqual(asr_setup.configuration(root), config)

    def test_shared_path_cache_and_failed_run(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source, model = root/"take.mp4", root/"base.pt"
            source.write_bytes(b"test recording")
            model.write_bytes(b"fixture")
            host = {"path": str(source)}
            response = {"words":[{"start":0.3,"end":0.62,"text":"tiền","probability":0.9}],
                        "segments":[{"start":0.3,"end":0.62,"text":"tiền"}],"listening_review":"UNVERIFIED"}
            process = subprocess.CompletedProcess([], 0, json.dumps(response), "")
            env = {"CUTROOM_ASR_ENGINE":"openai-whisper", "CUTROOM_OPENAI_WHISPER_MODEL":str(model)}
            with patch.dict(os.environ,env), patch.object(openai_speech,"versions",return_value={"torch":"test"}), patch.object(openai_speech.subprocess,"run",return_value=process) as worker:
                first = speech.load_or_transcribe(root,host)
                srt = Path(first["srt_path"])
                self.assertIn("00:00:00,300 --> 00:00:00,620",srt.read_text(encoding="utf8"))
                srt.unlink()
                self.assertTrue(speech.load_or_transcribe(root,host)["cache_hit"])
                self.assertTrue(srt.is_file())
                self.assertEqual(worker.call_count,1)
                second = speech.load_or_transcribe(root,host,terminology=["quỹ"])
                self.assertNotEqual(first["transcript_path"],second["transcript_path"])
                source.write_bytes(b"different recording")
                worker.return_value = subprocess.CompletedProcess([],1,"","decode failed")
                with self.assertRaisesRegex(ValueError,"decode failed"):
                    speech.load_or_transcribe(root,host)
                self.assertEqual(len(list(root.rglob("transcript.json"))),2)


if __name__ == "__main__":
    unittest.main()
