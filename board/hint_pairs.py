import json

from board.pair_sync import (arm_on_screen, screen_pair, selected_receipt, validate_receipt)
from board.dispatch import find_dispatch
from intake.catalog import get_public_item
from service_io import Problem, require_text

ARMED = ('armed', 'selected')


def normalize_hint_ids(value):
    if not isinstance(value, list) or len(value) != 2:
        raise Problem(400, 'invalid_pair_hints')
    hints = [require_text(item, 'invalid_hint_id') for item in value]
    if len(set(hints)) != 2:
        raise Problem(400, 'invalid_pair_hints')
    return hints


def get_pair(db, pair_id):
    pair_id = require_text(pair_id, 'invalid_pair_id')
    return db.execute('SELECT * FROM hint_pairs WHERE pair_id = ?', (pair_id,)).fetchone()


def find_pair_for_item(db, item_id):
    return db.execute('SELECT * FROM hint_pairs WHERE item_id = ?', (item_id,)).fetchone()


def stored_receipt(row):
    return json.loads(row['receipt']) if row['receipt'] is not None else None


def pair_hint_ids(row):
    return json.loads(row['hint_ids'])


def pair_feature_ids(db, row):
    return {find_dispatch(db, hint_id)['feature_id'] for hint_id in pair_hint_ids(row)}


def pair_view(row):
    view = {
        'pair_id': row['pair_id'],
        'item_id': row['item_id'],
        'hint_ids': pair_hint_ids(row),
        'status': row['status'],
    }
    receipt = stored_receipt(row)
    if receipt is not None:
        view['receipt'] = receipt
    return view


def _set_status(db, pair_id, status, receipt):
    db.execute(
        'UPDATE hint_pairs SET status = ?, receipt = ? WHERE pair_id = ?',
        (status, json.dumps(receipt, ensure_ascii=False) if receipt is not None else None, pair_id),
    )


def _validate_hints(db, item_id, hint_ids):
    features = set()
    for hint_id in hint_ids:
        request = find_dispatch(db, hint_id)
        if request is None:
            raise Problem(404, 'unknown_hint')
        if request['item_id'] != item_id:
            raise Problem(400, 'invalid_pair_hints')
        features.add(request['feature_id'])
    if len(features) != 2:
        raise Problem(400, 'invalid_pair_hints')
    return features


def _disclosed_on_desk(db, item_id, features):
    if not features:
        return False
    marks = ','.join('?' for _ in features)
    row = db.execute(
        "SELECT 1 FROM dispatches WHERE item_id = ? AND state = 'displayed' "
        f'AND feature_id IN ({marks}) LIMIT 1',
        (item_id, *sorted(features)),
    ).fetchone()
    return row is not None


def create_pair(db, transport, pair_id, item_id, hint_ids):
    pair_id = require_text(pair_id, 'invalid_pair_id')
    item_id = require_text(item_id, 'invalid_item_id')
    hint_ids = normalize_hint_ids(hint_ids)
    existing = get_pair(db, pair_id)
    if existing is not None:
        if existing['item_id'] != item_id or pair_hint_ids(existing) != hint_ids:
            raise Problem(409, 'pair_conflict')
        return _reconcile(db, transport, existing)
    if get_public_item(db, item_id) is None:
        raise Problem(404, 'unknown_item')
    features = _validate_hints(db, item_id, hint_ids)
    if db.execute('SELECT 1 FROM hint_pairs WHERE item_id = ?', (item_id,)).fetchone():
        raise Problem(409, 'item_already_grouped')
    if _disclosed_on_desk(db, item_id, features):
        raise Problem(409, 'group_conflict')
    db.execute(
        "INSERT INTO hint_pairs(pair_id, item_id, hint_ids, status) VALUES (?, ?, ?, 'pending')",
        (pair_id, item_id, json.dumps(hint_ids, ensure_ascii=False)),
    )
    return _reconcile(db, transport, get_pair(db, pair_id))


def check_pair(db, transport, pair_id):
    row = get_pair(db, pair_id)
    if row is None:
        raise Problem(404, 'unknown_pair')
    return _reconcile(db, transport, row)


def _reconcile(db, transport, row):
    hint_ids = pair_hint_ids(row)
    stored = stored_receipt(row)
    screen_view = arm_on_screen(transport, row['pair_id'], row['item_id'], hint_ids)
    if screen_view is None:
        screen_view = screen_pair(transport, row['pair_id'])
    receipt = selected_receipt(screen_view) if screen_view is not None else None
    if receipt is not None:
        validate_receipt(receipt, row['item_id'], hint_ids)
    if stored is not None:
        # A receipt already recorded on the desk stays authoritative.
        if receipt is not None and receipt['receipt_id'] != stored['receipt_id']:
            raise Problem(502, 'invalid_pair_receipt')
        if row['status'] != 'selected':
            _set_status(db, row['pair_id'], 'selected', stored)
            row = get_pair(db, row['pair_id'])
        return 200, pair_view(row)
    if receipt is not None:
        _set_status(db, row['pair_id'], 'selected', receipt)
        row = get_pair(db, row['pair_id'])
        _settle_pending_claims(db, row, receipt)
        return 200, pair_view(row)
    if isinstance(screen_view, dict) and screen_view.get('status') in ARMED:
        was_pending = row['status'] == 'pending'
        _set_status(db, row['pair_id'], 'armed', None)
        row = get_pair(db, row['pair_id'])
        if was_pending:
            from claims.submit import reevaluate_armed_claims
            reevaluate_armed_claims(db, row)
        return 200, pair_view(row)
    if row['status'] in ARMED:
        # The screen cannot be reached now, but arming was already confirmed.
        return 200, pair_view(row)
    return 202, pair_view(row)


def _settle_pending_claims(db, pair, receipt):
    from claims.submit import settle_pair_claims
    settle_pair_claims(db, pair, receipt)


def read_pair(db, pair_id):
    row = get_pair(db, pair_id)
    if row is None:
        raise Problem(404, 'unknown_pair')
    if row['status'] == 'pending':
        return 202, pair_view(row)
    return pair_view(row)


def interior_feature_ids(db, item_id):
    """Features controlled by a confirmed group on the item."""
    row = find_pair_for_item(db, item_id)
    if row is None or row['status'] not in ARMED:
        return set()
    return pair_feature_ids(db, row)
