import unittest

from style_policy_model import fit, predict
from style_annotations import TREATMENTS


class StylePolicyTests(unittest.TestCase):
    def fixture(self):
        rows = []
        for number in range(1, 13):
            topic = 'lạm phát' if number <= 7 else 'trái phiếu'
            action = 'presenter' if number <= 5 or number == 7 else 'broll'
            rows.append(dict(id=str(number), schema=1, creator='ali', domain='finance',
                             topic=topic, goal='pace', element='broll', profile='9:16',
                             action=action, treatment=TREATMENTS[action], family=f'family-{number}',
                             source_sha256=f'{number:064x}', before='b' * 64, after='c' * 64,
                             status='APPROVED', training=True, rag=True, partition='train'))
        split = {'validation_families': ['family-7', 'family-12'],
                 'sealed_families': [], 'sealed_source_sha256': []}
        return rows, split

    def test_personal_model_learns_context_on_other_families(self):
        rows, split = self.fixture()
        model = fit(rows, 'ali', 'finance', split)
        self.assertEqual(model['status'], 'CANDIDATE_FOR_REVIEW')
        self.assertEqual(model['metrics']['correct'], {
            'rules': 1, 'rag': 1, 'learned_with_rag_fallback': 2})
        query = ('ali', 'finance', 'lạm phát', '9:16', 'unseen', 'e' * 64)
        self.assertEqual(predict(model, *query)['action'], 'presenter')
        self.assertFalse(model['released'])
        self.assertIsNone(predict(model, *query[:3], '16:9', *query[4:])['action'])
        with self.assertRaisesRegex(ValueError, 'scope'):
            predict(model, 'other', *query[1:])

    def test_consent_and_independent_source_boundary(self):
        rows, split = self.fixture()
        without_permission = [{**row, 'training':False} for row in rows]
        with self.assertRaisesRegex(ValueError, 'training permission'):
            fit(without_permission, 'ali', 'finance', split)
        rows[6]['source_sha256'] = rows[0]['source_sha256']
        with self.assertRaisesRegex(ValueError, 'both training and validation'):
            fit(rows, 'ali', 'finance', split)

    def test_fit_does_not_count_repeated_revisions_as_new_families(self):
        rows, split = self.fixture()
        repeat = [{**rows[0], 'id':f'repeat-{idx}'} for idx in range(20)]
        self.assertEqual(fit(rows, 'ali', 'finance', split)['contexts'],
                         fit(rows+repeat, 'ali', 'finance', split)['contexts'])

