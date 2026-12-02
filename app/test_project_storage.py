import contextlib
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
from threading import Lock, RLock
import unittest
from unittest.mock import patch

from engine import media
from project_storage import cleanup_render_intermediates, mark_posted, prune, report, resume_posted
from revisions import Conflict


class ProjectStorageTests(unittest.TestCase):
    def test_only_reviewed_past_media_is_removed_and_version_ids_stay_stable(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch).resolve()
            (root/'work').mkdir()
            versions = []
            for number, text in enumerate((b'one', b'two', b'two', b'three'), 1):
                identifier = str(number) * 32
                path = root/'exports'/identifier
                path.mkdir(parents=True)
                file = path/'edit.mp4'
                file.write_bytes(text)
                versions.append(dict(id=identifier, job='a', folder=str(path), sha256=media.sha(file),
                                     output_profile='9:16', verdict='NEEDS_REVIEW'))
            state = dict(jobs={'a':dict(status='Draft')}, assets={'a':dict(name='test.mp4')},
                         exports=versions, element_annotations=[{'export': versions[2]['id'], 'sha256':versions[2]['sha256']}])
            def save():
                (root/'workspace.json').write_text(json.dumps(state),encoding='utf8')
            save()
            first = report(root)
            approved = {versions[index]['id'] for index in (0, 1)}
            names_before = [entry['version'] for entry in first['exports']]
            manifest = root/'storage-plan.json'
            manifest.write_text(json.dumps(first), encoding='utf8')
            ws = SimpleNamespace(data=state, save=save, evaluation_access=SimpleNamespace(active=False))
            with patch('workspace_session.Session', return_value=contextlib.nullcontext(ws)):
                result = prune(root, manifest, approved)
            self.assertEqual([row['status'] for row in result['results']], ['REMOVED', 'REMOVED'])
            self.assertEqual([row['version'] for row in report(root)['exports']], names_before[2:])
            self.assertTrue((root/'exports'/versions[2]['id']/'edit.mp4').is_file())
            self.assertTrue(all(v.get('storage_removed') for v in versions[:2]))

    def test_render_cleanup_waits_for_verified_master_and_leaves_deliverables(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch).resolve()
            key = 'a' * 32
            folder = root / 'exports' / key
            filenames = {
                'intermediate': ('caption-prefix/edit.mp4', 'caption-prefix/tail.mp4',
                                 'rejected-cache-master.mp4', 'picture-and-voice.mov'),
                'retained': ('edit.mp4', 'posting/thumbnail.jpg', 'captions.srt', 'auditions/full.wav',
                             'reopened/edit.mp4', 'review-preview.mp4', 'revision-cache.json'),
            }
            for relative in (*filenames['intermediate'], *filenames['retained']):
                path = folder / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(relative.encode())
            sha256 = media.sha(folder / 'edit.mp4')
            verified = dict(sha256=sha256, full_decode=False)
            entry = dict(id=key, folder=str(folder), verdict='NEEDS_REVIEW', sha256=sha256,
                         technical={'verified': verified})
            cleanup_render_intermediates(root, entry)
            self.assertTrue(all((folder / f).exists() for f in filenames['intermediate']))
            verified['full_decode'] = True
            entry['verdict'] = 'REVISE'
            cleanup_render_intermediates(root, entry)
            self.assertTrue(all((folder / f).exists() for f in filenames['intermediate']))
            entry['verdict'] = 'NEEDS_REVIEW'
            cleanup_render_intermediates(root, entry)
            self.assertFalse(any((folder / f).exists() for f in filenames['intermediate']))
            self.assertTrue(all((folder / f).exists() for f in filenames['retained']))
            receipt = json.loads((folder / 'render-cleanup.json').read_text(encoding='utf-8'))
            self.assertEqual({item['path'] for item in receipt['removed']}, set(filenames['intermediate']))
            self.assertEqual(receipt['export_sha256'], sha256)

    def test_render_cleanup_refuses_a_different_master_or_linked_scratch_file(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch).resolve()
            key = 'a' * 32
            folder = root / 'exports' / key
            folder.mkdir(parents=True)
            master = folder / 'edit.mp4'
            master.write_bytes(b'first')
            intermediate = folder / 'rejected-cache-master.mp4'
            intermediate.write_bytes(b'intermediate')
            digest = media.sha(master)
            entry = dict(id=key, folder=str(folder), verdict='NEEDS_REVIEW', sha256=digest,
                         technical={'verified': {'sha256': digest, 'full_decode': True}})
            master.write_bytes(b'different')
            with self.assertRaisesRegex(ValueError, 'Master no longer matches'):
                cleanup_render_intermediates(root, entry)
            self.assertTrue(intermediate.exists())
            master.write_bytes(b'first')
            (root / 'another-link.mp4').hardlink_to(intermediate)
            cleanup_render_intermediates(root, entry)
            self.assertTrue(intermediate.exists())
            self.assertTrue((root / 'another-link.mp4').exists())

    def posted_fixture(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        root = Path(scratch.name).resolve()
        export = 'a' * 32
        package = 'f' * 64
        folder = root / 'exports' / export
        cache = folder / 'posting' / package
        cache.mkdir(parents=True)
        master = folder / 'edit.mp4'
        master.write_bytes(b'master')
        (folder/'captions.srt').write_bytes(b'caption source')
        (folder/'qc.json').write_bytes(b'QC')
        (cache/'posting.zip').write_bytes(b'packaged master')
        (cache/'posting.sha256').write_bytes(b'packaged checksum')
        (cache/'thumbnail.png').write_bytes(b'thumbnail')
        (cache/'caption.txt').write_bytes(b'caption')
        original = root / 'footage.mp4'
        original.write_bytes(b'original take')
        other = folder.with_name('b' * 32)
        other.mkdir()
        (other/'edit.mp4').write_bytes(b'other profile')
        entry = dict(id=export, job='host', folder=str(folder), revision=7, verdict='READY',
                     sha256=media.sha(master), output_profile='9:16')
        state = dict(jobs={'host': dict(status='Approved', settings={})}, exports=[entry],
                     assets={'host': dict(path=str(original))})
        ws = SimpleNamespace(root=root, data=state, lock=RLock(), archive_lock=Lock(),
                             auto_run_lock=Lock(), evaluation_access=SimpleNamespace(active=False),
                             save=lambda: (root/'workspace.json').write_text(json.dumps(state), encoding='utf-8'))
        body = dict(export=export, sha256=entry['sha256'], package=package, confirmed=True)
        return ws, entry, folder, cache, original, other, body

    def test_posted_cleanup_reclaims_only_the_confirmed_master_and_package_cache(self):
        ws, entry, folder, cache, original, other, body = self.posted_fixture()
        with patch('publish.selection', return_value={'id': body['package']}):
            with self.assertRaises(ValueError):
                mark_posted(ws, {**body, 'confirmed': False})
            with self.assertRaises(Conflict):
                mark_posted(ws, {**body, 'sha256': 'different'})
            ws.data['jobs']['host']['settings'] = {'posting_cover': {'export': entry['id']}}
            with self.assertRaises(Conflict):
                mark_posted(ws, body)
            self.assertTrue((folder/'edit.mp4').exists())
            del ws.data['jobs']['host']['settings']['posting_cover']
            result = mark_posted(ws, body)
            self.assertEqual(mark_posted(ws, body), result)
            with self.assertRaises(Conflict):
                mark_posted(ws, {**body, 'package': '0' * 64})
        self.assertEqual(result['status'], 'REMOVED')
        self.assertEqual(entry['verdict'], 'READY')
        self.assertEqual(result['revision'], 7)
        self.assertFalse((folder/'edit.mp4').exists())
        self.assertFalse((cache/'posting.zip').exists())
        for file in (original, other/'edit.mp4', folder/'qc.json', folder/'captions.srt',
                     cache/'thumbnail.png', cache/'caption.txt'):
            self.assertTrue(file.is_file())

    def test_posted_cleanup_resumes_confirmed_locked_file_without_removing_altered_bytes(self):
        ws, entry, folder, cache, _, _, body = self.posted_fixture()
        with patch('publish.selection', return_value={'id': body['package']}), patch(
                'project_storage.ensure_idle', side_effect=OSError('file is open')):
            result = mark_posted(ws, body)
        self.assertEqual(result['status'], 'PENDING_RECLAIM')
        self.assertEqual(result['reclaimed_bytes'], 0)
        self.assertTrue(entry['storage_removed'])
        master = folder / 'edit.mp4'
        master.write_bytes(b'altered bytes')
        resume_posted(ws)
        self.assertEqual(master.read_bytes(), b'altered bytes')
        self.assertFalse((cache/'posting.zip').exists())
        self.assertEqual(entry['posted_cleanup']['status'], 'PENDING_RECLAIM')
        master.write_bytes(b'master')
        resume_posted(ws)
        self.assertFalse(master.exists())
        self.assertEqual(entry['posted_cleanup']['status'], 'REMOVED')

    def test_changed_and_latest_are_skipped(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch).resolve()
            (root/'work').mkdir()
            versions = []
            for number in (1, 2):
                key = str(number)*32
                path = root/'exports'/key
                path.mkdir(parents=True)
                file = path/'edit.mp4'
                file.write_bytes(b'edited')
                versions.append(dict(id=key, job='a', folder=str(path), sha256=media.sha(file),
                                     output_profile='9:16', verdict='NEEDS_REVIEW'))
            state = dict(jobs={'a':dict(status='Draft')}, assets={'a':dict(name='test.mp4')}, exports=versions)
            (root/'workspace.json').write_text(json.dumps(state),encoding='utf8')
            manifest = root/'storage-plan.json'
            manifest.write_text(json.dumps(report(root)),encoding='utf8')
            (root/'exports'/versions[0]['id']/'edit.mp4').write_bytes(b'updated source')
            ws = SimpleNamespace(data=state, evaluation_access=SimpleNamespace(active=False))
            with patch('workspace_session.Session', return_value=contextlib.nullcontext(ws)):
                result = prune(root, manifest, {entry['id'] for entry in versions})
            self.assertTrue(all(row['status'] == 'SKIPPED' for row in result['results']))

