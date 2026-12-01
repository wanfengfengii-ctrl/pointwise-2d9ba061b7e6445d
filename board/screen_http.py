import argparse
import os
from hmac import compare_digest

from board.display import display_hint, get_current_display
from board.queue import get_hint_request, queue_hint
from board.receipts import lookup_display_receipt
from board.screen_pairs import enroll_pair, get_pair, pair_view, select_pair
from service_io import JsonHandler, Problem, connection, listen, transaction


SCREEN_SCHEMA = '''
CREATE TABLE IF NOT EXISTS hints (
    hint_id TEXT PRIMARY KEY,
    operation_id TEXT NOT NULL UNIQUE,
    item_id TEXT NOT NULL,
    feature_id TEXT NOT NULL,
    text TEXT NOT NULL,
    permit_digest TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS hints_item ON hints(item_id, feature_id);
CREATE TABLE IF NOT EXISTS display_history (
    sequence INTEGER PRIMARY KEY AUTOINCREMENT,
    hint_id TEXT NOT NULL UNIQUE REFERENCES hints(hint_id),
    first_for_feature INTEGER NOT NULL CHECK (first_for_feature IN (0, 1))
);
CREATE TABLE IF NOT EXISTS display_receipts (
    hint_id TEXT PRIMARY KEY REFERENCES display_history(hint_id),
    receipt_id TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS screen_state (
    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
    hint_id TEXT REFERENCES display_history(hint_id)
);
INSERT OR IGNORE INTO screen_state(singleton) VALUES (1);
CREATE TABLE IF NOT EXISTS hint_pairs (
    pair_id TEXT PRIMARY KEY,
    item_id TEXT NOT NULL,
    hint_ids TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('armed', 'selected')),
    receipt TEXT,
    CHECK ((status = 'selected') = (receipt IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS hint_pairs_item ON hint_pairs(item_id);
'''


def initialize_screen(database):
    with connection(database) as db:
        db.executescript(SCREEN_SCHEMA)


def make_screen_handler(database, key):
    if not key:
        raise ValueError('a screen service key is required')
    secret = key.encode('utf-8')

    class ScreenHandler(JsonHandler):
        def route(self, method, parts, body):
            if method == 'POST':
                supplied = self.headers.get('X-Festival-Key', '').encode('utf-8')
                if not compare_digest(secret, supplied):
                    raise Problem(403, 'invalid_service_key')
            with connection(database) as db, transaction(db, write=method == 'POST'):
                if method == 'POST' and parts == ['hints']:
                    fields = ('operation_id', 'hint_id', 'item_id', 'feature_id', 'text', 'permit_digest')
                    return queue_hint(db, *(body.get(field) for field in fields))
                if method == 'POST' and parts == ['displays']:
                    return display_hint(db, body.get('hint_id'), body.get('permit'))
                if method == 'GET' and parts == ['screen']:
                    return get_current_display(db)
                if method == 'GET' and len(parts) == 2 and parts[0] == 'displays':
                    hint_id = parts[1]
                    if get_hint_request(db, hint_id) is None:
                        raise Problem(404, 'unknown_hint')
                    return lookup_display_receipt(db, hint_id)
                if method == 'POST' and parts == ['hint-pairs']:
                    return 200, enroll_pair(db, body.get('pair_id'), body.get('item_id'),
                                            body.get('hint_ids'))
                if method == 'GET' and len(parts) == 2 and parts[0] == 'hint-pairs':
                    row = get_pair(db, parts[1])
                    if row is None:
                        raise Problem(404, 'unknown_pair')
                    return pair_view(row)
                if method == 'POST' and len(parts) == 3 and parts[0] == 'hint-pairs' \
                        and parts[2] == 'display':
                    return 200, select_pair(db, parts[1], body.get('hint_id'))
                raise Problem(404, 'unknown_route')

    return ScreenHandler


def serve_screen(database, key, port=0):
    initialize_screen(database)
    return listen(make_screen_handler(database, key), port)


def main():
    parser = argparse.ArgumentParser(description='Serve the festival announcement screen')
    parser.add_argument('--db', required=True)
    parser.add_argument('--port', type=int, default=8766)
    args = parser.parse_args()
    key = os.environ.get('FESTIVAL_SCREEN_KEY')
    if not key:
        parser.error('set FESTIVAL_SCREEN_KEY')
    with serve_screen(args.db, key, args.port) as server:
        server.serve_forever()


if __name__ == '__main__':
    main()
