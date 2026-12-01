from tests.support import FestivalCase


class ServiceFlowTests(FestivalCase):
    def test_held_display_has_no_receipt_and_only_dependent_path_waits(self):
        self.f.transport.delay_next('hold')
        sent = self.f.show(self.hint)
        self.assertEqual(sent['status'], 'pending')
        self.assertEqual(self.f.viewer.request('GET', '/screen'), {'status': 'empty'})
        self.assertEqual(self.f.check_display(self.hint), sent)
        dependent = self.f.claim('held-a', self.star, {'A': 'Star'})
        self.assertEqual(dependent['status'], 'pending')
        self.assertNotIn('credential', dependent)
        self.assert_problem(409, 'claim_conflict', self.f.claim, 'held-a', self.star, {'A': 'Moon'})
        self.assertEqual(self.f.claim('held-b', self.star, {'B': '红绳'})['status'], 'denied')
        alternate = self.f.claim('held-bc', self.star, {'A': 'Star', 'B': '红绳', 'C': 'M-7'})
        self.assertEqual(alternate['path_id'], 'P-BC')
        self.assert_problem(400, 'invalid_credential', self.f.redeem, 'from-pending', self.star, 'held-a')
        receipt = self.f.transport.deliver_held(self.hint)
        self.assertEqual(receipt['status'], 'displayed')
        self.assertEqual(self.f.claim('held-a', self.star, {'A': 'Star'}), dependent)
        self.assertEqual(self.f.check_display(self.hint), receipt)
        self.assertEqual(self.f.claim('held-a', self.star, {'A': 'Star'})['status'], 'denied')
        self.assertEqual(self.f.redeem('independent-return', self.star, alternate['credential'])['status'], 'delivered')

    def test_grant_before_first_delivery_attempt_remains_redeemable_after_reopen(self):
        grant = self.f.claim('before', self.star, {'A': 'Star'})
        self.assertEqual(grant['path_id'], 'P-A')
        self.f.transport.delay_next('hold')
        self.assertEqual(self.f.show(self.hint)['status'], 'pending')
        self.assertEqual(self.f.transport.deliver_held(self.hint)['feature_id'], 'A')
        self.f.reopen()
        self.assertEqual(self.f.claim('before', self.star, {'A': 'Star'}), grant)
        self.assertEqual(self.f.check_display(self.hint)['status'], 'displayed')
        self.assertEqual(self.f.claim('after', self.star, {'A': 'Star'})['status'], 'denied')
        first = self.f.redeem('after-reopen', self.star, grant['credential'])
        again = self.f.redeem('after-reopen', self.star, grant['credential'])
        self.assertEqual(first['receipt'], again['receipt'])
        self.assertFalse(first['replayed'])
        self.assertTrue(again['replayed'])

    def test_screen_needs_correct_first_display_permit_and_replay_keeps_current_view(self):
        self.assert_problem(403, 'invalid_service_key', self.f.viewer.request,
                            'POST', '/displays', {'hint_id': self.hint, 'permit': 'guess'})
        self.assert_problem(403, 'invalid_display_permit', self.f.screen.request,
                            'POST', '/displays', {'hint_id': self.hint, 'permit': 'guess'})
        self.assertEqual(self.f.viewer.request('GET', '/screen'), {'status': 'empty'})
        first = self.f.show(self.hint)
        second_id = self.f.queue('second-a', self.star, 'A')['hint_id']
        second = self.f.show(second_id)
        self.assertEqual((second['sequence'], second['first_for_feature']), (2, False))
        self.assertEqual(self.f.show(self.hint), first)
        self.assertEqual(self.f.viewer.request('GET', '/screen'), second)
        self.assertEqual(self.f.viewer.request('GET', f'/displays/{self.hint}'), first)
