import unittest

from tests.support import FestivalCase, path


ANSWERS = {'A': 'Star', 'B': '红绳', 'D': '双结', 'E': '蓝扣'}


class PairCase(FestivalCase):
    def setUp(self):
        super().setUp()
        self.item = self.f.desk.request('POST', '/items', {
            'description': '蓝色帆布袋', 'location': '前台', 'features': ANSWERS,
        })['item_id']
        self.f.desk.request('POST', '/paths', {'item_id': self.item, 'paths': [
            path('P-A', self.item, 'A'),
            path('P-BD', self.item, 'B', 'D'),
            path('P-BE', self.item, 'B', 'E'),
        ]})
        self.hints = {}
        for name, feature in (('A', 'A'), ('B', 'B'), ('B2', 'B'), ('D', 'D'), ('E', 'E')):
            self.hints[name] = self.f.queue('queue-' + name, self.item, feature)['hint_id']

    def hold(self, name):
        self.f.transport.delay_next('hold')
        result = self.f.show(self.hints[name])
        self.assertEqual(result['status'], 'pending')
        return self.f.transport.held[self.hints[name]]

    def group(self, pair_id='trial', members=('A', 'B')):
        return self.f.desk.request('POST', '/hint-pairs', {
            'pair_id': pair_id, 'item_id': self.item,
            'hint_ids': [self.hints[name] for name in members],
        })

    def choose(self, name, pair_id='trial'):
        return self.f.screen.request('POST', f'/hint-pairs/{pair_id}/display',
                                     {'hint_id': self.hints[name]})


class HintPairTests(PairCase):
    def test_arming_requires_two_queued_distinct_pending_features(self):
        self.hold('A')
        self.hold('B')
        armed = self.group()
        self.assertEqual(armed['status'], 'armed')
        self.assertEqual(armed['pair_id'], 'trial')
        self.assertNotIn('receipt', armed)
        # Re-sending the same group is idempotent.
        self.assertEqual(self.group(), armed)
        self.assertEqual(self.f.desk.request('GET', '/hint-pairs/trial'), armed)
        self.assertEqual(self.f.screen.request('GET', '/hint-pairs/trial')['status'], 'armed')
        self.assert_problem(404, 'unknown_pair', self.f.desk.request, 'GET', '/hint-pairs/nope')

    def test_grouping_uses_distinct_features_from_same_item(self):
        self.hold('A')
        self.hold('B')
        self.assert_problem(400, 'invalid_pair_hints', self.f.desk.request, 'POST', '/hint-pairs', {
            'pair_id': 'same-feature', 'item_id': self.item,
            'hint_ids': [self.hints['B'], self.hints['B2']],
        })
        self.assert_problem(400, 'invalid_pair_hints', self.f.desk.request, 'POST', '/hint-pairs', {
            'pair_id': 'one', 'item_id': self.item, 'hint_ids': [self.hints['A']],
        })
        self.assert_problem(404, 'unknown_hint', self.f.desk.request, 'POST', '/hint-pairs', {
            'pair_id': 'ghost', 'item_id': self.item, 'hint_ids': [self.hints['A'], 'H-none'],
        })
        self.assertEqual(self.f.desk.request('POST', '/hint-pairs', {
            'pair_id': 'trial', 'item_id': self.item, 'hint_ids': [self.hints['A'], self.hints['B']],
        })['status'], 'armed')

    def test_one_group_per_item(self):
        self.hold('A')
        self.hold('B')
        self.hold('D')
        self.group()
        self.assert_problem(409, 'item_already_grouped', self.f.desk.request, 'POST', '/hint-pairs', {
            'pair_id': 'second', 'item_id': self.item,
            'hint_ids': [self.hints['A'], self.hints['D']],
        })

    def test_displayed_feature_blocks_arming(self):
        # Only a group-member feature being disclosed blocks arming.
        shown = self.f.show(self.hints['A'])
        self.assertEqual(shown['status'], 'displayed')
        self.hold('B')
        self.assert_problem(409, 'group_conflict', self.f.desk.request, 'POST', '/hint-pairs', {
            'pair_id': 'trial', 'item_id': self.item,
            'hint_ids': [self.hints['A'], self.hints['B']],
        })

    def test_selection_is_exclusive_and_stable(self):
        self.hold('A')
        self.hold('B')
        self.hold('B2')
        self.group()
        chosen = self.choose('A')
        self.assertEqual(chosen['status'], 'selected')
        self.assertEqual(chosen['receipt']['feature_id'], 'A')
        self.assertEqual(self.choose('A'), chosen)
        self.assert_problem(409, 'pair_selection_conflict', self.choose, 'B')
        # Group-interior ordinary deliveries and the losing alias are barred.
        for held in (self.f.transport.held[self.hints['B']], self.f.transport.held[self.hints['B2']]):
            self.assert_problem(409, 'group_hint_blocked', self.f.screen.request,
                                'POST', '/displays', held)
        self.assertEqual(self.f.viewer.request('GET', '/screen'), chosen['receipt'])

    def test_grouped_claim_waits_then_adopts_path_qualified_at_issue(self):
        self.hold('A')
        self.hold('B')
        self.group()
        both = self.f.claim('both', self.item, ANSWERS)
        self.assertEqual((both['status'], both['pair_id'], both['path_id']),
                         ('granted', 'trial', None))
        self.assertIn('credential', both)
        # One answer alone cannot cover both possible selections.
        one = self.f.desk.request('POST', '/claims', {
            'claim_id': 'one', 'item_id': self.item, 'answers': {'A': 'Star'},
        })
        self.assertEqual((one['status'], one['path_id']), ('pending', None))
        # The grant is redeemable while the selection is unverified.
        delivered = self.f.redeem('handout', self.item, both['credential'])
        self.assertFalse(delivered['replayed'])
        self.assert_problem(409, 'item_already_delivered',
                            self.f.redeem, 'duplicate', self.item, both['credential'])

        chosen = self.choose('A')
        checked = self.f.desk.request('POST', '/hint-pairs/trial/check', {})
        self.assertEqual(checked['receipt'], chosen['receipt'])
        final = self.f.desk.request('GET', '/claims/both')
        self.assertIn(final['path_id'], {'P-BD', 'P-BE'})
        self.assertEqual(final['display_receipt_id'], chosen['receipt']['receipt_id'])
        self.assertEqual(final['credential'], both['credential'])
        # The one-answer claimant must be refused when A is disclosed.
        denied = self.f.desk.request('POST', '/claims', {
            'claim_id': 'one', 'item_id': self.item, 'answers': {'A': 'Star'},
        })
        self.assertEqual(denied['status'], 'denied')
        again = self.f.redeem('handout', self.item, both['credential'])
        self.assertTrue(again['replayed'])
        self.assertEqual(again['receipt'], delivered['receipt'])

    def test_late_ordinary_display_cannot_change_pair_evidence(self):
        self.hold('A')
        self.hold('B')
        self.group()
        both = self.f.claim('both', self.item, ANSWERS)
        self.assertEqual((both['status'], both['path_id']), ('granted', None))
        # D and E stay ordinary: their held displays commit independently afterwards.
        self.hold('D')
        self.hold('E')
        for name in ('D', 'E'):
            receipt = self.f.transport.deliver_held(self.hints[name])
            self.assertEqual(receipt['status'], 'displayed')
        chosen = self.choose('B')
        self.assertEqual(self.f.desk.request('POST', '/hint-pairs/trial/check', {})['receipt'],
                         chosen['receipt'])
        # B is disclosed, so only P-A remains; D and E being shown is irrelevant.
        final = self.f.desk.request('GET', '/claims/both')
        self.assertEqual(final['path_id'], 'P-A')

    def test_arming_ack_lost_keeps_group_pending_until_verified(self):
        self.hold('A')
        self.hold('B')
        self.f.transport.drop_next_pair_ack()
        result = self.f.desk.request('POST', '/hint-pairs', {
            'pair_id': 'trial', 'item_id': self.item,
            'hint_ids': [self.hints['A'], self.hints['B']],
        })
        self.assertEqual(result['status'], 'pending')
        # The screen armed even though the desk lost the acknowledgement.
        self.assertEqual(self.f.screen.request('GET', '/hint-pairs/trial')['status'], 'armed')
        during = self.f.desk.request('POST', '/claims', {
            'claim_id': 'during', 'item_id': self.item, 'answers': ANSWERS,
        })
        self.assertEqual((during['status'], during['pair_id'], during['path_id']),
                         ('pending', 'trial', None))
        self.assertNotIn('credential', during)
        self.f.transport.offline = False
        self.f.reopen()
        checked = self.f.desk.request('POST', '/hint-pairs/trial/check', {})
        self.assertEqual(checked['status'], 'armed')
        settled = self.f.desk.request('GET', '/claims/during')
        self.assertEqual((settled['status'], settled['pair_id']), ('granted', 'trial'))
        # The screen has not shown anything yet.
        self.assertEqual(self.f.viewer.request('GET', '/screen'), {'status': 'empty'})


if __name__ == '__main__':
    unittest.main()
