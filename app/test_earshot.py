"""The native mixer must never silently substitute a different generated cue."""
import os
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

from engine import enhance, media


class EarshotCueTests(unittest.TestCase):
    def test_resolve_and_reject_replaced_audio(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {"CUTROOM_EARSHOT_LIBRARY": folder}):
            raw = Path(folder) / "fixture.wav"
            with wave.open(str(raw), "wb") as out:
                out.setparams((1, 2, 48000, 0, "NONE", ""))
                out.writeframes(b"\x00\x00\xff\x7f\x00\x00")
            key = "earshot-" + media.sha(raw)
            wav = raw.rename(Path(folder) / (key + ".wav"))
            self.assertEqual((wav, 1, 0, 3), enhance.sound_asset({"id": key}))
            with self.assertRaisesRegex(ValueError, "marker"):
                enhance.sound_asset({"id": key, "marker_sample": 3})
            wav.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "changed"):
                enhance.sound_asset({"id": key})
            with self.assertRaisesRegex(ValueError, "Missing"):
                enhance.sound_asset({"id": "earshot-" + "0" * 64})
            with self.assertRaisesRegex(ValueError, "Invalid"):
                enhance.sound_asset({"id": "earshot-../anything"})


if __name__ == "__main__":
    unittest.main()
