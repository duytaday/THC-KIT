import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import headless
from workspace import Workspace
from engine import media

class ReleaseTests(unittest.TestCase):
    def test_current_project_revision_required_even_for_correct_master_hash(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);folder=root/'export';folder.mkdir();(folder/'edit.mp4').write_bytes(b'explicit unit fixture')
            h=media.sha(folder/'edit.mp4');(folder/'edit-review.json').write_text(json.dumps({'verified':{'sha256':h}}))
            ws=Workspace(root/'workspace')
            try:
                ws.data['jobs']['job']={'revision':2};ws.data['exports']=[dict(id='e',job='job',revision=1,folder=str(folder))]
                with self.assertRaisesRegex(ValueError,'project changed'):ws.review(dict(id='e',sha256=h,verdict='READY',checks=dict.fromkeys(['watched','content','captions','audio'],True)))
            finally:ws.pool.shutdown()

    def test_review_updates_only_the_requested_master_then_rolls_up_both_profiles(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            ws = Workspace(root/'workspace')
            self.addCleanup(ws.pool.shutdown)
            job = dict(id='job', revision=7, status='For review',
                       latest='landscape', output_profiles=['9:16','16:9'])
            ws.data['jobs']['job'] = job
            outputs = {}
            for profile, name in [('9:16','portrait'), ('16:9','landscape')]:
                folder = root/name
                folder.mkdir()
                (folder/'edit.mp4').write_bytes(name.encode())
                sha = media.sha(folder/'edit.mp4')
                (folder/'edit-review.json').write_text(json.dumps({'verified':{'sha256':sha}}))
                ws.data['exports'].append(dict(id=name, job='job', revision=7,
                    output_profile=profile, folder=str(folder), sha256=sha, verdict='NEEDS_REVIEW'))
                outputs[profile] = dict(export_id=name, revision=7, master_sha256=sha, qc_status='NEEDS_REVIEW')
            ws.data['auto_runs'] = {'run':dict(status='COMPLETED', request={'profile':'both'},
                episodes=[dict(episode_id='01', job='job', status='NEEDS_REVIEW', outputs=outputs)])}
            review = dict(verdict='READY', checks=dict.fromkeys(['watched','content','captions','audio'],True))
            with patch('qc_bridge.approve', return_value={'status':'READY'}) as approve:
                ws.review(dict(review, id='landscape', sha256=outputs['16:9']['master_sha256']))
                self.assertEqual(job['status'], 'For review')
                self.assertIn('9:16', job['stage'])
                status = headless.status(ws.root, 'run')['episodes'][0]
                self.assertEqual(status['status'], 'NEEDS_REVIEW')
                self.assertEqual(status['outputs']['9:16']['qc_status'], 'NEEDS_REVIEW')
                self.assertEqual(status['outputs']['16:9']['qc_status'], 'READY')
                ws.review(dict(review, id='portrait', sha256=outputs['9:16']['master_sha256']))
                self.assertEqual(job['status'], 'Approved')
                self.assertEqual(approve.call_count, 2)
            self.assertEqual(headless.status(ws.root, 'run')['episodes'][0]['status'], 'READY')

            retry = dict(ws.data['exports'][1], id='landscape-rerender', verdict='NEEDS_REVIEW')
            ws.data['exports'].append(retry)
            ws.save()
            status = headless.status(ws.root, 'run')['episodes'][0]
            self.assertEqual(status['outputs']['16:9']['qc_status'], 'READY')
            self.assertEqual(status['status'], 'NEEDS_REVIEW')


if __name__=='__main__':unittest.main()
