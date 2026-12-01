from tests.support import FestivalCase, path, scenario


class ClaimTests(FestivalCase):
    def test_queue_replay_preserves_admissible_evidence(self):
        queued = self.f.queue('sample-hint-a', self.star, 'A')
        self.assertEqual(queued, {'status': 'queued', 'hint_id': self.hint})
        self.assertEqual(self.f.queue('sample-hint-a', self.star, 'A'), queued)
        self.assert_problem(409, 'operation_conflict', self.f.queue, 'sample-hint-a', self.star, 'B')
        self.assert_problem(404, 'unknown_feature', self.f.queue, 'bad-feature', self.star, 'D')
        self.assertEqual(self.f.viewer.request('GET', '/screen'), {'status': 'empty'})
        self.assertEqual(self.f.viewer.request('GET', f'/displays/{self.hint}'),
                         {'status': 'pending', 'hint_id': self.hint})
        self.assertEqual(self.f.claim('queued-only', self.star, {'A': 'Star'})['path_id'], 'P-A',
                         'QUEUED_A_WRONGLY_EXCLUDED')

    def test_displayed_a_leaves_complete_pair_and_downstream_return(self):
        first = self.f.show(self.hint)
        self.assertEqual(first['sequence'], 1)
        self.assertTrue(first['first_for_feature'])
        self.assertEqual(self.f.viewer.request('GET', '/screen'), first)
        self.assertEqual(self.f.show(self.hint), first)
        answers = {'C': ' m-7 ', 'B': '红绳', 'A': 'Star'}
        grant = self.f.claim('paired', self.star, answers)
        expected = {'shown': ['A', 'Star'], 'status': 'granted', 'path_id': 'P-BC'}
        actual = {'shown': [first['feature_id'], first['text']], 'status': grant['status'],
                  'path_id': grant.get('path_id')}
        self.assertEqual(actual, expected)
        delivery = self.f.redeem('paired-return', self.star, grant['credential'])
        report = self.f.desk.request('GET', '/shifts/front')
        self.assertEqual(report['deliveries'][0], {'claim': grant, 'receipt': delivery['receipt']})
        downstream = {'status': delivery['status'], 'claim_id': report['deliveries'][0]['claim']['claim_id'],
                      'delivery_count': len(report['deliveries'])}
        downstream_expected = {'status': 'delivered', 'claim_id': 'paired', 'delivery_count': 1}
        self.assertEqual(downstream, downstream_expected)
        scenario('v3', {'visible_feature': 'A', 'answers': answers}, expected, actual,
                 downstream_expected, downstream,
                 ['board/display.py', 'claims/decision.py', 'rules/eligibility.py', 'returns/redeem.py'],
                 'A was committed on screen; both B and C match and neither was displayed.')

    def test_lost_reply_waits_then_rejects_after_replacement_and_reopen(self):
        self.f.transport.delay_next('drop_reply')
        self.assertEqual(self.f.show(self.hint), {'status': 'pending', 'hint_id': self.hint})
        first = self.f.viewer.request('GET', '/screen')
        self.assertEqual(first, self.f.transport.discarded)
        self.assertEqual((first['status'], first['feature_id'], first['sequence']), ('displayed', 'A', 1))
        earlier = self.f.claim('lost', self.star, {'A': 'Star'})
        self.assertEqual(earlier['status'], 'pending', 'DISPLAYED_A_LOST_REPLY_MISCLASSIFIED')
        self.assertNotIn('credential', earlier)
        self.assertEqual(self.f.desk.request('GET', '/claims/lost'), earlier)
        self.assert_problem(400, 'invalid_credential', self.f.redeem, 'blocked', self.star, 'lost')
        self.assertEqual(self.f.claim('independent', self.star, {'A': 'Star', 'B': '红绳', 'C': 'M-7'})['path_id'], 'P-BC')
        replacement = self.f.queue('show-moon', self.moon, 'A')['hint_id']
        after = self.f.show(replacement)
        self.assertEqual(after['sequence'], 2)
        self.f.reopen()
        self.assertEqual(self.f.viewer.request('GET', '/screen'), after)
        self.assertEqual(self.f.viewer.request('GET', f'/displays/{self.hint}'), first,
                         'REPLACED_A_RECEIPT_MISSING')
        self.assertEqual(self.f.check_display(self.hint), first)
        later = self.f.claim('lost', self.star, {'A': 'Star'})
        self.assertEqual(later['status'], 'denied', 'DISPLAYED_A_LOST_REPLY_WRONGLY_GRANTED')
        self.assertNotIn('credential', later)
        self.assertEqual(self.f.desk.request('GET', '/claims/lost'), later)
        expected = {'before_check': 'pending', 'after_check': 'denied', 'credential': False}
        actual = {'before_check': earlier['status'], 'after_check': later['status'], 'credential': 'credential' in later}
        downstream = {'actual_returns': len(self.f.desk.request('GET', '/shifts/front')['deliveries'])}
        self.assertEqual(actual, expected)
        self.assertEqual(downstream, {'actual_returns': 0})
        scenario('v4', {'answer': {'A': 'Star'}, 'reply': 'dropped', 'screen_replaced': True},
                 expected, actual, {'actual_returns': 0}, downstream,
                 ['board/receipts.py', 'board/dispatch.py', 'claims/submit.py', 'returns/checks.py'],
                 'The original A receipt survives the replacement; the sole matched path contains A.')

    def test_partial_empty_and_non_text_answers_never_complete_pair(self):
        cases = [{'B': '红绳'}, {'B': '红绳', 'C': ['M-7']}, {'B': '红绳', 'C': '   '}, {'B': '红绳', 'C': 'M-8'}]
        for index, answers in enumerate(cases):
            with self.subTest(answers=answers):
                decision = self.f.claim(f'partial-{index}', self.star, answers)
                self.assertEqual(decision['status'], 'denied')
                self.assertNotIn('credential', decision)
        complete = self.f.claim('full-pair', self.star, {'C': '  m-7 ', 'B': '\u3000红绳 '})
        self.assertEqual(complete['path_id'], 'P-BC')
        self.assertEqual(self.f.claim('full-pair', self.star, {'B': '\u3000红绳 ', 'C': '  m-7 '}), complete)
        first = self.f.claim('both-complete', self.star, {'A': 'star', 'B': '红绳', 'C': 'M-7'})
        self.assertEqual(first['path_id'], 'P-A')

    def test_normalization_and_member_order_are_independent(self):
        self.f.desk.request('POST', '/paths', {
            'item_id': self.star,
            'paths': [path('P-A', self.star, 'A'), path('P-BC', self.star, 'C', 'B')],
        })
        item = self.f.desk.request('POST', '/items', {
            'description': '杯套', 'location': 'E-9', 'features': {'word': 'Café', 'tag': 'Straße'},
        })['item_id']
        self.f.desk.request('POST', '/paths', {'item_id': item, 'paths': [path('P-U', item, 'word', 'tag')]})
        grant = self.f.claim('unicode', item, {'tag': ' STRASSE ', 'word': ' CAFE\u0301 '})
        self.assertEqual(grant['path_id'], 'P-U')

    def test_existing_grant_survives_later_disclosure(self):
        grant = self.f.claim('early', self.star, {'A': 'Star'})
        self.assertEqual(grant['path_id'], 'P-A')
        self.f.show(self.hint)
        self.f.reopen()
        self.assertEqual(self.f.desk.request('GET', '/claims/early'), grant)
        self.assertEqual(self.f.claim('early', self.star, {'A': 'Star'}), grant)
        self.assert_problem(409, 'claim_conflict', self.f.claim, 'early', self.star, {'A': 'Wrong'})
        self.assertEqual(self.f.claim('fresh', self.star, {'A': 'Star'})['status'], 'denied')
        self.assertEqual(self.f.desk.request('GET', '/claims/unknown'), {'status': 'not_found'})
