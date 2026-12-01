import argparse
import os

from board.dispatch import (display_observation, forward_hint_request, get_dispatch,
                            queue_on_screen, refresh_display, stage_hint)
from board.hint_pairs import check_pair, create_pair, get_pair, read_pair
from claims.lookup import lookup_claim
from claims.submit import claim_item
from intake.catalog import get_public_item, list_public_items
from intake.features import get_item_feature
from intake.register import register_item
from returns.closeout import closeout
from returns.receipts import lookup_return_receipt
from returns.redeem import redeem_item
from rules.paths import define_paths, list_item_paths
from service_io import JsonClient, JsonHandler, Problem, connection, listen, require_text, transaction


DESK_SCHEMA = '''
CREATE TABLE IF NOT EXISTS items (
    item_id TEXT PRIMARY KEY,
    description TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS custody (
    item_id TEXT PRIMARY KEY REFERENCES items(item_id),
    location TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS features (
    item_id TEXT NOT NULL REFERENCES items(item_id),
    feature_id TEXT NOT NULL,
    text TEXT NOT NULL,
    normalized TEXT NOT NULL,
    normalization_id TEXT NOT NULL,
    PRIMARY KEY (item_id, feature_id)
);
CREATE TABLE IF NOT EXISTS paths (
    item_id TEXT NOT NULL REFERENCES items(item_id),
    path_id TEXT NOT NULL,
    ordinal INTEGER NOT NULL,
    members TEXT NOT NULL,
    PRIMARY KEY (item_id, path_id),
    UNIQUE (item_id, ordinal)
);
CREATE TABLE IF NOT EXISTS dispatches (
    hint_id TEXT PRIMARY KEY,
    operation_id TEXT NOT NULL UNIQUE,
    item_id TEXT NOT NULL,
    feature_id TEXT NOT NULL,
    text TEXT NOT NULL,
    permit TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('queued', 'pending', 'displayed')),
    receipt TEXT,
    CHECK ((state = 'displayed') = (receipt IS NOT NULL)),
    FOREIGN KEY (item_id, feature_id) REFERENCES features(item_id, feature_id)
);
CREATE INDEX IF NOT EXISTS dispatches_item ON dispatches(item_id, state);
CREATE TABLE IF NOT EXISTS attempts (
    claim_id TEXT PRIMARY KEY,
    item_id TEXT NOT NULL REFERENCES items(item_id),
    answers TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('pending', 'denied', 'granted')),
    path_id TEXT,
    pair_id TEXT,
    branch_paths TEXT,
    display_receipt_id TEXT,
    CHECK (state != 'granted' OR path_id IS NOT NULL OR branch_paths IS NOT NULL),
    FOREIGN KEY (item_id, path_id) REFERENCES paths(item_id, path_id)
);
CREATE TABLE IF NOT EXISTS credentials (
    token TEXT PRIMARY KEY,
    claim_id TEXT NOT NULL UNIQUE REFERENCES attempts(claim_id)
);
CREATE TABLE IF NOT EXISTS shifts (
    shift_id TEXT PRIMARY KEY
);
CREATE TABLE IF NOT EXISTS deliveries (
    sequence INTEGER PRIMARY KEY AUTOINCREMENT,
    return_id TEXT NOT NULL UNIQUE,
    item_id TEXT NOT NULL UNIQUE REFERENCES items(item_id),
    credential TEXT NOT NULL UNIQUE REFERENCES credentials(token),
    claim_id TEXT NOT NULL REFERENCES attempts(claim_id),
    shift_id TEXT NOT NULL REFERENCES shifts(shift_id),
    location TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS deliveries_shift ON deliveries(shift_id, sequence);
CREATE TABLE IF NOT EXISTS hint_pairs (
    pair_id TEXT PRIMARY KEY,
    item_id TEXT NOT NULL UNIQUE REFERENCES items(item_id),
    hint_ids TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('pending', 'armed', 'selected')),
    receipt TEXT,
    CHECK ((status = 'selected') = (receipt IS NOT NULL))
);
'''


def initialize_desk(database):
    with connection(database) as db:
        db.executescript(DESK_SCHEMA)


def _prepare_hint(db, body):
    item_id = require_text(body.get('item_id'), 'invalid_item_id')
    feature_id = require_text(body.get('feature_id'), 'invalid_feature_id')
    feature = get_item_feature(db, item_id, feature_id)
    if feature is None:
        raise Problem(404, 'unknown_feature')
    return stage_hint(db, body.get('operation_id'), item_id, feature_id, feature['text'])


def _read(db, parts):
    if parts == ['items']:
        return {'items': list_public_items(db)}
    if len(parts) in (2, 3) and parts[0] == 'items':
        item = get_public_item(db, parts[1])
        if item is None:
            raise Problem(404, 'unknown_item')
        if len(parts) == 2:
            return item
        if parts[2] == 'paths':
            return {'item_id': parts[1], 'paths': list_item_paths(db, parts[1])}
    if len(parts) == 2:
        resource, identifier = parts
        if resource == 'claims':
            return lookup_claim(db, identifier)
        if resource == 'hints':
            return display_observation(get_dispatch(db, identifier))
        if resource == 'returns':
            return lookup_return_receipt(db, identifier)
        if resource == 'shifts':
            return closeout(db, identifier)
    if len(parts) == 2 and parts[0] == 'hint-pairs':
        return read_pair(db, parts[1])
    raise Problem(404, 'unknown_route')


def _write(db, parts, body, transport):
    if parts == ['items']:
        return register_item(db, body.get('description'), body.get('location'), body.get('features'))
    if parts == ['paths']:
        return define_paths(db, body.get('item_id'), body.get('paths'))
    if parts == ['claims']:
        result = claim_item(db, body.get('claim_id'), body.get('item_id'), body.get('answers'))
        # Only a group claim awaiting arming/selection reports the intermediate 202.
        return (202, result) if result.get('status') == 'pending' and 'pair_id' in result else result
    if parts == ['returns']:
        return redeem_item(db, body.get('return_id'), body.get('item_id'),
                           body.get('credential'), body.get('shift_id'))
    if parts == ['hint-pairs']:
        return create_pair(db, transport, body.get('pair_id'), body.get('item_id'), body.get('hint_ids'))
    if len(parts) == 3 and parts[0] == 'hint-pairs' and parts[2] == 'check':
        return check_pair(db, transport, parts[1])
    raise Problem(404, 'unknown_route')


def make_desk_handler(database, transport):
    class DeskHandler(JsonHandler):
        def route(self, method, parts, body):
            with connection(database) as db:
                if method == 'GET':
                    with transaction(db):
                        return _read(db, parts)
                if parts == ['hints']:
                    with transaction(db, write=True):
                        row = _prepare_hint(db, body)
                    return queue_on_screen(transport, row)
                if parts == ['displays']:
                    return forward_hint_request(db, transport, body.get('hint_id'))
                if parts == ['display-checks']:
                    return refresh_display(db, transport, body.get('hint_id'))
                with transaction(db, write=True):
                    return _write(db, parts, body, transport)

    return DeskHandler


def serve_desk(database, transport, port=0):
    initialize_desk(database)
    return listen(make_desk_handler(database, transport), port)


def main():
    parser = argparse.ArgumentParser(description='Serve the festival lost-property desk')
    parser.add_argument('--db', required=True)
    parser.add_argument('--port', type=int, default=8765)
    parser.add_argument('--screen-port', type=int, default=8766)
    args = parser.parse_args()
    key = os.environ.get('FESTIVAL_SCREEN_KEY')
    if not key:
        parser.error('set FESTIVAL_SCREEN_KEY')
    with serve_desk(args.db, JsonClient(args.screen_port, key), args.port) as server:
        server.serve_forever()


if __name__ == '__main__':
    main()
