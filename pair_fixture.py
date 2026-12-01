import argparse
import json
import os
from contextlib import ExitStack, contextmanager
from http.client import HTTPConnection
from pathlib import Path
from secrets import token_hex
from tempfile import TemporaryDirectory

from board.screen_http import serve_screen
from claims.desk_http import serve_desk
from seed import install_samples
from service_io import JsonClient, LinkUnavailable, Problem, json_bytes, running
from tests.support import path


def call(port, method, route, body=None, *, key=None, want=200):
    headers = {'Content-Type': 'application/json'}
    if key is not None:
        headers['X-Festival-Key'] = key
    connection = HTTPConnection('127.0.0.1', port, timeout=8)
    try:
        connection.request(method, route, json_bytes(body) if body is not None else None, headers)
        response = connection.getresponse()
        result = json.loads(response.read())
        assert response.status == want, (method, route, want, response.status, result)
        return result
    finally:
        connection.close()


class Wire:
    def __init__(self):
        self.client = None
        self.offline = False
        self.hold = set()
        self.held = {}
        self.drop_reply = None

    def request(self, method, route, body=None):
        if self.offline:
            raise LinkUnavailable('link disconnected')
        if (method, route) == ('POST', '/displays') and body['hint_id'] in self.hold:
            hint = body['hint_id']
            self.hold.remove(hint)
            self.held[hint] = dict(body)
            raise LinkUnavailable('display request held before delivery')
        result = self.client.request(method, route, body)
        if self.drop_reply is not None and self.drop_reply(method, route):
            self.drop_reply = None
            self.offline = True
            raise LinkUnavailable('response discarded after delivery')
        return result


class Fixture:
    def __init__(self, directory):
        self.directory = directory
        self.key = token_hex(24)
        self.wire = Wire()
        self.screen_stack = ExitStack()
        self.desk_stack = ExitStack()
        install_samples(directory)

    def start_screen(self):
        self.screen_stack.close()
        self.screen_port = self.screen_stack.enter_context(running(
            serve_screen(self.directory / 'screen.sqlite3', self.key)))
        self.wire.client = JsonClient(self.screen_port, self.key)

    def start_desk(self):
        self.desk_stack.close()
        self.desk_port = self.desk_stack.enter_context(running(
            serve_desk(self.directory / 'desk.sqlite3', self.wire)))

    def desk(self, method, route, body=None, want=200):
        return call(self.desk_port, method, route, body, want=want)

    def screen(self, method, route, body=None, want=200):
        return call(self.screen_port, method, route, body, key=self.key, want=want)


@contextmanager
def festival():
    with TemporaryDirectory(prefix='festival-pair-') as directory:
        fixture = Fixture(Path(directory))
        with fixture.screen_stack, fixture.desk_stack:
            fixture.start_screen()
            fixture.start_desk()
            yield fixture


ANSWERS = {'A': 'Star', 'B': '红绳', 'D': '双结', 'E': '蓝扣'}


def prepare(fixture):
    item = fixture.desk('POST', '/items', {
        'description': '蓝色帆布袋', 'location': '前台', 'features': ANSWERS,
    })['item_id']
    fixture.desk('POST', '/paths', {'item_id': item, 'paths': [
        path('P-A', item, 'A'), path('P-BD', item, 'B', 'D'), path('P-BE', item, 'B', 'E'),
    ]})
    hints = {}
    for name, feature in [('A', 'A'), ('B', 'B'), ('B2', 'B'), ('D', 'D'), ('E', 'E')]:
        hints[name] = fixture.desk('POST', '/hints', {
            'operation_id': 'queue-' + name, 'item_id': item, 'feature_id': feature,
        })['hint_id']
    return item, hints


def hold(fixture, hint):
    fixture.wire.hold.add(hint)
    result = fixture.desk('POST', '/displays', {'hint_id': hint})
    assert result['status'] == 'pending', result


def baseline():
    with festival() as fixture:
        item, hints = prepare(fixture)
        for name in ('A', 'B'):
            hold(fixture, hints[name])
        claim = fixture.desk('POST', '/claims', {
            'claim_id': 'ordinary', 'item_id': item, 'answers': ANSWERS,
        })
        assert claim['status'] == 'pending' and 'credential' not in claim, claim
        displays = [fixture.screen('POST', '/displays', fixture.wire.held[hints[name]])
                    for name in ('A', 'B')]
        assert [receipt['feature_id'] for receipt in displays] == ['A', 'B'], displays
        assert all(receipt['first_for_feature'] for receipt in displays), displays
        assert displays[0]['sequence'] < displays[1]['sequence'], displays
        print(json.dumps({'claim': claim, 'displays': displays}, ensure_ascii=False))


def exercise(choice):
    with festival() as fixture:
        item, hints = prepare(fixture)
        for name in ('A', 'B', 'B2'):
            hold(fixture, hints[name])
        root = '/hint-pairs/trial'
        group = {'pair_id': 'trial', 'item_id': item, 'hint_ids': [hints['A'], hints['B']]}
        assert fixture.desk('POST', '/hint-pairs', group)['status'] == 'armed'
        assert fixture.screen('GET', root)['status'] == 'armed'
        assert fixture.screen('GET', '/screen')['status'] == 'empty'
        fixture.wire.offline = True
        both = {'claim_id': 'both', 'item_id': item, 'answers': ANSWERS}
        one = {'claim_id': 'one', 'item_id': item, 'answers': {'A': 'Star'}}
        assert fixture.desk('POST', '/claims', one, want=202)['status'] == 'pending'
        grant = fixture.desk('POST', '/claims', both)
        assert (grant['status'], grant['pair_id'], grant['path_id']) == ('granted', 'trial', None), grant
        handout = {'return_id': 'handout', 'item_id': item, 'credential': grant['credential'], 'shift_id': 'front'}
        delivery = fixture.desk('POST', '/returns', handout)
        assert delivery['status'] == 'delivered' and delivery['replayed'] is False, delivery
        fixture.desk('POST', '/returns', {**handout, 'return_id': 'duplicate'}, want=409)
        before = fixture.desk('GET', '/shifts/front')['deliveries']
        assert len(before) == 1 and before[0]['claim']['pair_id'] == 'trial'
        assert before[0]['claim']['path_id'] is None and before[0]['receipt'] == delivery['receipt']

        fixture.desk_stack.close()
        selection = {'hint_id': hints[choice]}
        chosen = fixture.screen('POST', root + '/display', selection)
        assert chosen['status'] == 'selected' and chosen['receipt']['feature_id'] == choice
        fixture.start_screen()
        assert fixture.screen('POST', root + '/display', selection) == chosen
        loser = 'B' if choice == 'A' else 'A'
        fixture.screen('POST', root + '/display', {'hint_id': hints[loser]}, want=409)
        for name in (loser, 'B2'):
            fixture.screen('POST', '/displays', fixture.wire.held[hints[name]], want=409)
        assert fixture.screen('GET', '/screen') == chosen['receipt']

        fixture.wire.offline = False
        fixture.start_desk()
        if choice == 'A':
            for name in ('D', 'E'):
                assert fixture.desk('POST', '/displays', {'hint_id': hints[name]})['status'] == 'displayed'
        assert fixture.desk('POST', root + '/check', {})['receipt'] == chosen['receipt']
        final = fixture.desk('GET', '/claims/both')
        assert (final['status'], final['pair_id'], final['credential']) == ('granted', 'trial', grant['credential'])
        assert final['path_id'] in ({'P-BD', 'P-BE'} if choice == 'A' else {'P-A'}), final
        assert final['display_receipt_id'] == chosen['receipt']['receipt_id']
        assert fixture.desk('POST', '/claims', one)['status'] == ('denied' if choice == 'A' else 'granted')
        again = fixture.desk('POST', '/returns', handout)
        assert again['replayed'] is True and again['receipt'] == delivery['receipt'], again
        after = fixture.desk('GET', '/shifts/front')['deliveries']
        assert len(after) == 1 and after[0]['receipt'] == before[0]['receipt'], after
        assert after[0]['claim']['path_id'] == final['path_id'], after
        print(json.dumps({'choice': choice, 'before': before, 'after': after}, ensure_ascii=False))


def arm_boundaries():
    with festival() as fixture:
        item, hints = prepare(fixture)
        root = '/hint-pairs/lost-ack'
        group = {'pair_id': 'lost-ack', 'item_id': item, 'hint_ids': [hints['A'], hints['B']]}

        def screen_has_armed(method, route):
            if method != 'POST':
                return False
            try:
                return fixture.wire.client.request('GET', root)['status'] == 'armed'
            except Problem as error:
                if error.status == 404:
                    return False
                raise

        fixture.wire.drop_reply = screen_has_armed
        assert fixture.desk('POST', '/hint-pairs', group, want=202)['status'] == 'pending'
        assert fixture.wire.drop_reply is None and fixture.wire.offline
        assert fixture.screen('GET', root)['status'] == 'armed'
        claim = {'claim_id': 'during-arm', 'item_id': item, 'answers': ANSWERS}
        result = fixture.desk('POST', '/claims', claim, want=202)
        assert result['status'] == 'pending' and 'credential' not in result, result
        fixture.wire.offline = False
        fixture.start_desk()
        assert fixture.desk('POST', root + '/check', {})['status'] == 'armed'
        assert fixture.desk('POST', '/claims', claim)['status'] == 'granted'
        assert fixture.screen('GET', '/screen')['status'] == 'empty'
        print(json.dumps({'case': 'arm_ack_lost', 'claim': fixture.desk('GET', '/claims/during-arm')}))

    with festival() as fixture:
        item, hints = prepare(fixture)
        fixture.desk('POST', '/displays', {'hint_id': hints['B2']})
        fixture.desk('POST', '/hint-pairs', {
            'pair_id': 'too-late', 'item_id': item, 'hint_ids': [hints['A'], hints['B']],
        }, want=409)
        shown = fixture.desk('POST', '/displays', {'hint_id': hints['A']})
        assert shown['status'] == 'displayed' and shown['feature_id'] == 'A', shown
        print(json.dumps({'case': 'earlier_alias_displayed', 'later_ordinary_display': shown}))


def serve(port):
    with TemporaryDirectory(prefix='festival-api-') as name:
        directory = Path(name)
        install_samples(directory)
        key = os.environ.get('FESTIVAL_SCREEN_KEY') or token_hex(24)
        with running(serve_screen(directory / 'screen.sqlite3', key)) as screen_port:
            transport = JsonClient(screen_port, key)
            with serve_desk(directory / 'desk.sqlite3', transport, port) as server:
                print(json.dumps({'desk_port': server.server_address[1], 'screen_port': screen_port}), flush=True)
                server.serve_forever()


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--serve', action='store_true')
    mode.add_argument('--baseline', action='store_true')
    mode.add_argument('--exercise', choices=('A', 'B', 'arm'))
    parser.add_argument('--host', default='127.0.0.1', choices=('127.0.0.1',))
    parser.add_argument('--port', default=8765, type=int)
    args = parser.parse_args()
    if args.serve:
        serve(args.port)
    elif args.baseline:
        baseline()
    elif args.exercise == 'arm':
        arm_boundaries()
    else:
        exercise(args.exercise)


if __name__ == '__main__':
    main()
