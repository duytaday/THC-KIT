from contextlib import closing
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from automarketing import moneyprinter, planning
from automarketing.store import Store, atomic_json, load_json


class LocalAutoVideoTest(unittest.TestCase):
    def test_small_footage_is_rejected_before_starting_renderer(self):
        with tempfile.TemporaryDirectory() as tmp, closing(Store(Path(tmp) / "workspace")) as store:
            root = Path(tmp)
            brief = Path(__file__).resolve().parents[1] / "examples/automarketing/qtc-brief.json"
            cid = planning.register(store, load_json(brief))
            inputs = {"creative_id": "small-clip", "title": "Small clip"}
            for name in moneyprinter.INPUTS:
                (root / name).write_bytes(b"fixture")
                inputs[name] = name
            atomic_json(root / "inputs.json", inputs)
            (root / "cli.py").touch()
            probe = subprocess.CompletedProcess([], 0, stdout=b"640,360\r\n")
            with patch.object(moneyprinter.subprocess, "run", return_value=probe) as run:
                with self.assertRaisesRegex(ValueError, "480 pixels"):
                    moneyprinter.produce(store, cid, root / "inputs.json", root)
                self.assertEqual(run.call_count, 1)
                self.assertEqual(run.call_args.args[0][0], "ffprobe")
            self.assertEqual(store.db.execute("SELECT count(*) FROM release").fetchone()[0], 0)
