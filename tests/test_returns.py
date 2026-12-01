from seed import install_samples
from tests.support import FestivalCase, scenario


class ReturnTests(FestivalCase):
    def test_cross_item_and_unknown_credentials_cannot_record_delivery(self):
        first = self.f.claim('star-first', self.star, {'A': 'Star'})
        token = first['credential']
        self.assert_problem(400, 'credential_for_other_item', self.f.redeem, 'wrong-item', self.moon, token)
        self.assert_problem(400, 'invalid_credential', self.f.redeem, 'unknown-token', self.star, 'absent')
        self.assert_problem(404, 'unknown_shift', self.f.redeem, 'unknown-shift', self.star, token, 'missing')
        self.assert_problem(404, 'unknown_return', self.f.desk.request, 'GET', '/returns/wrong-item')
        self.assertEqual(self.f.desk.request('GET', '/shifts/front')['deliveries'], [])
        delivered = self.f.redeem('correct-item', self.star, token)
        self.assertEqual(delivered['receipt']['item_id'], self.star)
        self.assertEqual(delivered['receipt']['location'], '东台 E-1')
        self.assertFalse(delivered['replayed'])

    def test_reopen_replay_and_other_credential_preserve_original_links(self):
        first = self.f.claim('original', self.star, {'A': 'Star'})
        later = self.f.claim('subsequent', self.star, {'B': '红绳', 'C': 'M-7'})
        self.assertNotEqual(first['credential'], later['credential'])
        initial = self.f.redeem('handover', self.star, first['credential'])
        self.assertFalse(initial['replayed'])
        self.assertEqual(install_samples(self.root), self.f.refs)
        self.f.reopen()
        replayed = self.f.redeem('handover', self.star, first['credential'])
        self.assertTrue(replayed['replayed'])
        self.assertEqual(replayed['receipt'], initial['receipt'])
        self.assertEqual(self.f.desk.request('GET', '/returns/handover')['receipt'], initial['receipt'])
        self.assert_problem(409, 'return_conflict', self.f.redeem, 'handover', self.star, first['credential'], 'next')
        self.assert_problem(409, 'item_already_delivered', self.f.redeem, 'another', self.star, later['credential'])
        report = self.f.desk.request('GET', '/shifts/front')
        self.assertEqual(report['deliveries'], [{'claim': first, 'receipt': initial['receipt']}])
        self.assertEqual(report['still_held'], [{'item_id': self.moon, 'location': '东台 E-2'}])
        expected = {'replayed': True, 'receipt_unchanged': True}
        actual = {'replayed': replayed['replayed'], 'receipt_unchanged': replayed['receipt'] == initial['receipt']}
        downstream = {'deliveries': len(report['deliveries']),
                      'claim_id': report['deliveries'][0]['claim']['claim_id']}
        self.assertEqual(actual, expected)
        self.assertEqual(downstream, {'deliveries': 1, 'claim_id': 'original'})
        scenario('v8', {'original_claim': 'original', 'other_claim': 'subsequent', 'return_id': 'handover'},
                 expected, actual, {'deliveries': 1, 'claim_id': 'original'}, downstream,
                 ['returns/redeem.py', 'returns/ledger.py', 'returns/closeout.py'],
                 'One physical delivery used the first credential; retry and a second credential cannot add a row.')

    def test_shift_uses_actual_order_and_current_custody_snapshot(self):
        self.assertEqual(self.f.desk.request('GET', '/shifts/quiet')['deliveries'], [])
        self.assert_problem(404, 'unknown_shift', self.f.desk.request, 'GET', '/shifts/missing')
        a = self.f.claim('first-claim', self.star, {'A': 'Star'})
        b = self.f.claim('second-claim', self.moon, {'A': 'Moon'})
        self.f.redeem('Z-first-return', self.moon, b['credential'], 'front')
        self.f.redeem('A-second-return', self.star, a['credential'], 'front')
        self.f.reopen()
        report = self.f.desk.request('GET', '/shifts/front')
        self.assertEqual([(row['receipt']['sequence'], row['receipt']['return_id']) for row in report['deliveries']],
                         [(1, 'Z-first-return'), (2, 'A-second-return')])
        self.assertEqual([row['claim']['claim_id'] for row in report['deliveries']], ['second-claim', 'first-claim'])
        self.assertEqual(report['still_held'], [])
        self.assertEqual(self.f.desk.request('GET', '/shifts/quiet')['still_held'], [])
