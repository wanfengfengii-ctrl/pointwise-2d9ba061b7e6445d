import json
import unittest
from contextlib import ExitStack
from pathlib import Path
from secrets import token_hex
from tempfile import TemporaryDirectory
from threading import Lock

from board.screen_http import serve_screen
from claims.desk_http import serve_desk
from seed import install_samples
from service_io import JsonClient, LinkUnavailable, Problem, running


class ControlledDelivery:
    def __init__(self, client):
        self.client = client
        self.lock = Lock()
        self.next_display = None
        self.held = {}
        self.discarded = None
        self.offline = False
        self.drop_pair_ack = None

    def delay_next(self, mode):
        if mode not in {'hold', 'drop_reply'}:
            raise ValueError(mode)
        with self.lock:
            self.next_display = mode

    def drop_next_pair_ack(self):
        with self.lock:
            self.drop_pair_ack = True

    def request(self, method, path, body=None):
        if self.offline:
            raise LinkUnavailable('link disconnected')
        result = self._request(method, path, body)
        with self.lock:
            if self.drop_pair_ack and method == 'POST' and path == '/hint-pairs':
                self.drop_pair_ack = None
                self.offline = True
                raise LinkUnavailable('arm acknowledgement lost after submission')
        return result

    def _request(self, method, path, body=None):
        if (method, path) != ('POST', '/displays'):
            return self.client.request(method, path, body)
        with self.lock:
            mode = self.next_display
            self.next_display = None
            if mode == 'hold':
                self.held[body['hint_id']] = dict(body)
        if mode == 'hold':
            raise LinkUnavailable('display request held before delivery')
        result = self.client.request(method, path, body)
        if mode == 'drop_reply':
            with self.lock:
                self.discarded = result
            raise LinkUnavailable('display response discarded after submission')
        return result

    def deliver_held(self, hint_id):
        with self.lock:
            body = self.held.pop(hint_id)
        return self.client.request('POST', '/displays', body)


class Festival:
    def __init__(self, directory, *, install=True):
        self.directory = directory
        self.key = token_hex(24)
        self.refs = install_samples(directory) if install else None
        self.stack = None
        self.start()

    def start(self):
        with ExitStack() as stack:
            port = stack.enter_context(running(serve_screen(self.directory / 'screen.sqlite3', self.key)))
            self.screen = JsonClient(port, self.key)
            self.viewer = JsonClient(port)
            self.transport = ControlledDelivery(self.screen)
            desk_port = stack.enter_context(running(serve_desk(self.directory / 'desk.sqlite3', self.transport)))
            self.desk = JsonClient(desk_port)
            self.stack = stack.pop_all()

    def close(self):
        if self.stack is not None:
            self.stack.close()
            self.stack = None

    def reopen(self):
        self.close()
        self.start()

    def queue(self, operation_id, item_id, feature_id):
        return self.desk.request('POST', '/hints', {
            'operation_id': operation_id, 'item_id': item_id, 'feature_id': feature_id,
        })

    def show(self, hint_id):
        return self.desk.request('POST', '/displays', {'hint_id': hint_id})

    def check_display(self, hint_id):
        return self.desk.request('POST', '/display-checks', {'hint_id': hint_id})

    def claim(self, claim_id, item_id, answers):
        return self.desk.request('POST', '/claims', {
            'claim_id': claim_id, 'item_id': item_id, 'answers': answers,
        })

    def redeem(self, return_id, item_id, credential, shift_id='front'):
        return self.desk.request('POST', '/returns', {
            'return_id': return_id, 'item_id': item_id, 'credential': credential, 'shift_id': shift_id,
        })


class FestivalCase(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory(prefix='festival-test-'))
        self.root = Path(directory)
        self.f = Festival(self.root)
        self.addCleanup(self.f.close)
        self.star = self.f.refs['items']['star']
        self.moon = self.f.refs['items']['moon']
        self.hint = self.f.refs['hint_id']

    def assert_problem(self, status, code, call, *args):
        with self.assertRaises(Problem) as captured:
            call(*args)
        self.assertEqual((captured.exception.status, captured.exception.code), (status, code))


def path(path_id, item_id, *features):
    return {'path_id': path_id, 'members': [
        {'item_id': item_id, 'feature_id': feature} for feature in features
    ]}


def scenario(case_id, input_data, expected, actual, downstream_expected, downstream_actual, code_paths, oracle):
    print('POINTWISE_SCENARIO ' + json.dumps({
        'case_id': case_id, 'input': input_data, 'expected': expected, 'actual': actual,
        'downstream_expected': downstream_expected, 'downstream_actual': downstream_actual,
        'code_paths': code_paths, 'oracle': oracle,
    }, ensure_ascii=False, sort_keys=True))
