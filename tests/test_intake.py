from tempfile import TemporaryDirectory
from pathlib import Path

from seed import install_desk, install_samples, load_sample
from service_io import segment
from tests.support import Festival, FestivalCase, path


class IntakeTests(FestivalCase):
    def test_same_description_has_independent_identity_and_public_projection(self):
        items = self.f.desk.request('GET', '/items')['items']
        self.assertNotEqual(self.star, self.moon)
        self.assertEqual(items, [
            {'item_id': self.star, 'description': '蓝色帆布袋'},
            {'item_id': self.moon, 'description': '蓝色帆布袋'},
        ])
        self.assertEqual(self.f.desk.request('GET', '/items/' + segment(self.star)), items[0])
        self.assertEqual(self.f.desk.request('GET', '/shifts/front')['still_held'], [
            {'item_id': self.star, 'location': '东台 E-1'},
            {'item_id': self.moon, 'location': '东台 E-2'},
        ])
        self.assertEqual(self.f.claim('wrong-bag', self.moon, {'A': 'Star'})['status'], 'denied')
        self.assertEqual(self.f.claim('right-bag', self.moon, {'A': 'Moon'})['path_id'], 'P-M')

    def test_bad_registration_leaves_no_item(self):
        valid = {'description': '围巾', 'location': 'E-3', 'features': {'Knots': 'two'}}
        before = self.f.desk.request('GET', '/items')
        cases = [
            ({'description': ' '}, 'missing_description'),
            ({'location': ''}, 'missing_location'),
            ({'features': {}}, 'invalid_features'),
            ({'features': {'Knots': '\u3000'}}, 'invalid_feature_text'),
            ({'features': {'Knots': None}}, 'invalid_feature_text'),
        ]
        for modification, code in cases:
            with self.subTest(modification=modification):
                self.assert_problem(400, code, self.f.desk.request, 'POST', '/items', {**valid, **modification})
        self.assertEqual(self.f.desk.request('GET', '/items'), before)
        self.assertEqual(len(self.f.desk.request('GET', '/shifts/front')['still_held']), 2)

    def test_cross_item_and_empty_paths_reject_entire_definition(self):
        endpoint = f'/items/{self.star}/paths'
        before = self.f.desk.request('GET', endpoint)
        bad_definitions = [
            ([path('P-New', self.star, 'B'), path('P-Foreign', self.moon, 'A')], 'invalid_feature_reference'),
            ([path('P-Unknown', self.star, 'D')], 'invalid_feature_reference'),
            ([path('P-Empty', self.star)], 'empty_path'),
            ([], 'empty_path_set'),
        ]
        for paths, code in bad_definitions:
            with self.subTest(code=code):
                self.assert_problem(400, code, self.f.desk.request, 'POST', '/paths',
                                    {'item_id': self.star, 'paths': paths})
                self.assertEqual(self.f.desk.request('GET', endpoint), before)
        self.assertEqual(self.f.claim('original-path', self.star, {'A': 'Star'})['path_id'], 'P-A')

    def test_repeat_initialization_preserves_business_additions(self):
        item = self.f.desk.request('POST', '/items', {
            'description': '帆布笔袋', 'location': 'E-3', 'features': {'mark': '三角'},
        })['item_id']
        configured = self.f.desk.request('POST', '/paths', {'item_id': item, 'paths': [path('P-3', item, 'mark')]})
        displayed = self.f.show(self.hint)
        self.assertEqual(displayed['status'], 'displayed')
        self.assertEqual(install_samples(self.root), self.f.refs)
        self.f.reopen()
        self.assertEqual(self.f.desk.request('GET', f'/items/{item}/paths')['paths'], configured['paths'])
        self.assertEqual(self.f.claim('added', item, {'mark': '三角'})['path_id'], 'P-3')
        self.assertEqual(self.f.viewer.request('GET', '/screen'), displayed)
        self.assertEqual(len(self.f.desk.request('GET', '/items')['items']), 3)

    def test_interrupted_installation_completes_missing_screen_sample(self):
        with TemporaryDirectory(prefix='festival-partial-') as directory:
            root = Path(directory)
            refs = install_desk(root / 'desk.sqlite3', load_sample())
            self.assertFalse((root / 'screen.sqlite3').exists())
            instance = Festival(root, install=False)
            try:
                extra = instance.desk.request('POST', '/items', {
                    'description': '徽章', 'location': 'E-4', 'features': {'edge': '金边'},
                })['item_id']
                self.assert_problem(404, 'unknown_hint', instance.viewer.request, 'GET', f"/displays/{refs['hint_id']}")
                self.assertEqual(install_samples(root), refs)
                self.assertEqual(instance.viewer.request('GET', f"/displays/{refs['hint_id']}")['status'], 'pending')
                self.assertEqual(instance.desk.request('GET', f'/items/{extra}')['description'], '徽章')
                shown = instance.show(refs['hint_id'])
                self.assertEqual(shown['status'], 'displayed')
                self.assertEqual(install_samples(root), refs)
                self.assertEqual(instance.viewer.request('GET', '/screen'), shown)
                self.assertEqual(len(instance.desk.request('GET', '/items')['items']), 3)
            finally:
                instance.close()
