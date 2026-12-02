import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from engine import media
import output_comparisons as comparisons


class OutputComparisonsTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.asset = {'source_sha256': 'a' * 64}
        self.data = {'assets': {'source': self.asset}, 'jobs': {'source': {'id': 'source'}}}
        (self.root / 'workspace.json').write_text(json.dumps(self.data), encoding='utf8')
        self.ws = SimpleNamespace(root=self.root, data=self.data,
                                  evaluation_access=SimpleNamespace(active=False))
        self.versions = []
        for arm in ('a', 'b'):
            file = self.root / f'source-{arm}.mp4'
            file.write_bytes(arm.encode())
            self.versions.append(dict(file=file, sha256=media.sha(file), source='a' * 64,
                                      clock=[[0, 10, 0]], duration=10, frames=300,
                                      dimensions=[1080, 1920], profile='9:16'))

    def test_pair_serves_exact_bytes_without_editing_the_workspace(self):
        pair = comparisons.attach(self.root, 'source', self.versions, ('Control', 'RAG'))
        self.assertEqual(comparisons.attach(self.root, 'source', self.versions, ('Control', 'RAG')), pair)
        self.assertEqual(comparisons.snapshot(self.ws), [pair])
        self.assertEqual(comparisons.player_file(self.ws, pair['id'], 'b').read_bytes(), b'b')
        with self.assertRaises(FileNotFoundError):
            comparisons.player_file(self.ws, pair['id'], '../weather')
        self.assertEqual(json.loads((self.root / 'workspace.json').read_text()), self.data)

    def test_same_source_and_clock_required(self):
        a, b = self.versions
        for changed in ({'clock': [[.5, 10.5, 0]]}, {'sha256': a['sha256']}, {'frames': 299}):
            with self.assertRaises(ValueError):
                comparisons.attach(self.root, 'source', [a, {**b, **changed}], ('Control', 'RAG'))
        self.assertFalse(comparisons.snapshot(self.ws))

    def test_changed_media_never_partially_appears(self):
        self.versions[1]['file'].write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, 'verified render'):
            comparisons.attach(self.root, 'source', self.versions, ('Control', 'RAG'))
        self.assertEqual(comparisons.snapshot(self.ws), [])

