import json

from board.display import commit_display
from board.history import list_disclosed_features
from board.queue import get_hint_request
from service_io import Problem, require_text

ACTIVE = ('armed', 'selected')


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


def pair_view(row):
    view = {
        'pair_id': row['pair_id'],
        'item_id': row['item_id'],
        'hint_ids': json.loads(row['hint_ids']),
        'status': row['status'],
    }
    if row['receipt'] is not None:
        view['receipt'] = json.loads(row['receipt'])
    return view


def pair_features(db, hint_ids):
    features = set()
    for hint_id in hint_ids:
        request = get_hint_request(db, hint_id)
        if request is None:
            raise Problem(404, 'unknown_hint')
        features.add(request['feature_id'])
    return features


def enroll_pair(db, pair_id, item_id, hint_ids):
    pair_id = require_text(pair_id, 'invalid_pair_id')
    item_id = require_text(item_id, 'invalid_item_id')
    hint_ids = normalize_hint_ids(hint_ids)
    existing = get_pair(db, pair_id)
    if existing is not None:
        if existing['item_id'] != item_id or json.loads(existing['hint_ids']) != hint_ids:
            raise Problem(409, 'pair_conflict')
        return pair_view(existing)
    features = pair_features(db, hint_ids)
    if len(features) != 2:
        raise Problem(400, 'invalid_pair_hints')
    for hint_id in hint_ids:
        if get_hint_request(db, hint_id)['item_id'] != item_id:
            raise Problem(400, 'invalid_pair_hints')
    disclosed = list_disclosed_features(db, item_id)
    if disclosed & features:
        # An interior feature was already disclosed by some hint; the group cannot arm.
        raise Problem(409, 'group_conflict')
    if db.execute('SELECT 1 FROM hint_pairs WHERE item_id = ?', (item_id,)).fetchone():
        raise Problem(409, 'item_already_grouped')
    db.execute(
        "INSERT INTO hint_pairs(pair_id, item_id, hint_ids, status) VALUES (?, ?, ?, 'armed')",
        (pair_id, item_id, json.dumps(hint_ids, ensure_ascii=False)),
    )
    return pair_view(get_pair(db, pair_id))


def select_pair(db, pair_id, hint_id):
    row = get_pair(db, pair_id)
    if row is None:
        raise Problem(404, 'unknown_pair')
    hint_id = require_text(hint_id, 'invalid_hint_id')
    if hint_id not in json.loads(row['hint_ids']):
        raise Problem(400, 'invalid_pair_hint')
    if row['status'] == 'selected':
        if json.loads(row['receipt'])['hint_id'] != hint_id:
            raise Problem(409, 'pair_selection_conflict')
        return pair_view(row)
    receipt = commit_display(db, hint_id)
    db.execute(
        "UPDATE hint_pairs SET status = 'selected', receipt = ? WHERE pair_id = ?",
        (json.dumps(receipt, ensure_ascii=False), pair_id),
    )
    return pair_view(get_pair(db, pair_id))


def interior_features(db, item_id):
    """Features of any active group on the item, barred from ordinary display."""
    rows = db.execute(
        'SELECT hint_ids FROM hint_pairs WHERE item_id = ? AND status IN (?, ?)',
        (item_id, *ACTIVE),
    ).fetchall()
    features = set()
    for row in rows:
        for hint_id in json.loads(row['hint_ids']):
            hint = db.execute('SELECT feature_id FROM hints WHERE hint_id = ?', (hint_id,)).fetchone()
            if hint is not None:
                features.add(hint['feature_id'])
    return features
