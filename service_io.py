import json
import sqlite3
from contextlib import contextmanager
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from urllib.error import HTTPError, URLError
from urllib.parse import quote, unquote, urlsplit
from urllib.request import ProxyHandler, Request, build_opener


class Problem(Exception):
    def __init__(self, status, code):
        super().__init__(code)
        self.status = status
        self.code = code


class LinkUnavailable(Exception):
    pass


def require_text(value, code):
    if not isinstance(value, str) or not value.strip() or '\x00' in value:
        raise Problem(400, code)
    return value


def require_object(value, code):
    if not isinstance(value, dict):
        raise Problem(400, code)
    return value


def json_bytes(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False).encode('utf-8')


@contextmanager
def connection(path):
    db = sqlite3.connect(path, isolation_level=None, timeout=5)
    try:
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys = ON')
        yield db
    finally:
        db.close()


@contextmanager
def transaction(db, *, write=False):
    db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
    try:
        yield
        db.commit()
    except BaseException:
        db.rollback()
        raise


def segment(value):
    return quote(value, safe='')


class JsonHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.handle_json('GET')

    def do_POST(self):
        self.handle_json('POST')

    def log_message(self, format, *args):
        pass

    def read_body(self):
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= 65536:
                raise Problem(400, 'invalid_body_size')
            data = json.loads(self.rfile.read(size).decode('utf-8'))
            json_bytes(data)
        except (ValueError, UnicodeError, RecursionError) as error:
            raise Problem(400, 'invalid_json') from error
        return require_object(data, 'expected_object')

    def handle_json(self, method):
        try:
            raw_path = urlsplit(self.path).path
            parts = [unquote(part, errors='strict') for part in raw_path.strip('/').split('/')]
            body = self.read_body() if method == 'POST' else {}
            result = self.route(method, parts, body)
            if isinstance(result, tuple) and result and isinstance(result[0], int):
                status, payload = result
            else:
                status, payload = 200, result
        except UnicodeError:
            status, payload = 400, {'error': 'invalid_path'}
        except Problem as error:
            status, payload = error.status, {'error': error.code}
        data = json_bytes(payload)
        try:
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            return


def listen(handler, port):
    return ThreadingHTTPServer(('127.0.0.1', port), handler)


@contextmanager
def running(server):
    worker = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.05}, daemon=True)
    worker.start()
    try:
        yield server.server_address[1]
    finally:
        server.shutdown()
        worker.join()
        server.server_close()


class JsonClient:
    def __init__(self, port, key=None):
        self.origin = f'http://127.0.0.1:{port}'
        self.headers = {'Content-Type': 'application/json'}
        if key is not None:
            self.headers['X-Festival-Key'] = key
        self.opener = build_opener(ProxyHandler({}))

    def request(self, method, path, body=None):
        request = Request(self.origin + path, method=method, headers=self.headers,
                          data=json_bytes(body) if body is not None else None)
        try:
            with self.opener.open(request, timeout=3) as response:
                return json.load(response)
        except HTTPError as error:
            with error:
                if 400 <= error.code < 500:
                    raise Problem(error.code, json.load(error)['error']) from error
                raise LinkUnavailable('upstream HTTP failure') from error
        except (URLError, OSError, HTTPException, ValueError) as error:
            raise LinkUnavailable('unable to read upstream response') from error
