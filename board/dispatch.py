import json
from hashlib import sha256
from secrets import token_hex

from service_io import LinkUnavailable, Problem, require_text, segment, transaction


def stage_hint(db, operation_id, item_id, feature_id, text):
    operation_id = require_text(operation_id, 'invalid_operation_id')
    row = db.execute('SELECT * FROM dispatches WHERE operation_id = ?', (operation_id,)).fetchone()
    if row is not None:
        if (row['item_id'], row['feature_id']) != (item_id, feature_id):
            raise Problem(409, 'operation_conflict')
        return dict(row)
    hint_id = 'H-' + token_hex(12)
    db.execute(
        'INSERT INTO dispatches(hint_id, operation_id, item_id, feature_id, text, permit, state) '
        "VALUES (?, ?, ?, ?, ?, ?, 'queued')",
        (hint_id, operation_id, item_id, feature_id, text, token_hex(32)),
    )
    return get_dispatch(db, hint_id)


def get_dispatch(db, hint_id):
    hint_id = require_text(hint_id, 'invalid_hint_id')
    row = db.execute('SELECT * FROM dispatches WHERE hint_id = ?', (hint_id,)).fetchone()
    if row is None:
        raise Problem(404, 'unknown_hint')
    return dict(row)


def find_dispatch(db, hint_id):
    if not isinstance(hint_id, str) or not hint_id:
        return None
    row = db.execute('SELECT * FROM dispatches WHERE hint_id = ?', (hint_id,)).fetchone()
    return dict(row) if row else None


def screen_queue_payload(row):
    fields = ('operation_id', 'hint_id', 'item_id', 'feature_id', 'text')
    payload = {field: row[field] for field in fields}
    payload['permit_digest'] = sha256(row['permit'].encode('ascii')).hexdigest()
    return payload


def _pending(hint_id):
    return {'status': 'pending', 'hint_id': hint_id}


def queue_on_screen(transport, row):
    try:
        return transport.request('POST', '/hints', screen_queue_payload(row))
    except LinkUnavailable:
        return _pending(row['hint_id'])


def display_observation(row):
    if row['receipt'] is not None:
        return json.loads(row['receipt'])
    return {'status': row['state'], 'hint_id': row['hint_id']}


def _remember_display(db, row, receipt):
    if receipt.get('status') != 'displayed':
        return _pending(row['hint_id'])
    for field in ('hint_id', 'item_id', 'feature_id', 'text'):
        if receipt.get(field) != row[field]:
            raise Problem(502, 'invalid_display_receipt')
    if (type(receipt.get('sequence')) is not int or receipt['sequence'] < 1
            or not isinstance(receipt.get('receipt_id'), str) or not receipt['receipt_id']):
        raise Problem(502, 'invalid_display_receipt')
    with transaction(db, write=True):
        db.execute(
            "UPDATE dispatches SET state = 'displayed', receipt = ? WHERE hint_id = ? AND state = 'pending'",
            (json.dumps(receipt, ensure_ascii=False), row['hint_id']),
        )
        return display_observation(get_dispatch(db, row['hint_id']))


def forward_hint_request(db, transport, hint_id):
    row = get_dispatch(db, hint_id)
    if row['state'] == 'displayed':
        return display_observation(row)
    if queue_on_screen(transport, row)['status'] != 'queued':
        return _pending(hint_id)
    # Commit the observation before any copy of the first display request can leave.
    with transaction(db, write=True):
        row = get_dispatch(db, hint_id)
        if row['state'] == 'displayed':
            return display_observation(row)
        db.execute("UPDATE dispatches SET state = 'pending' WHERE hint_id = ? AND state = 'queued'",
                   (hint_id,))
    try:
        receipt = transport.request('POST', '/displays', {'hint_id': hint_id, 'permit': row['permit']})
    except LinkUnavailable:
        return _pending(hint_id)
    return _remember_display(db, row, receipt)


def refresh_display(db, transport, hint_id):
    row = get_dispatch(db, hint_id)
    if row['state'] != 'pending':
        return display_observation(row)
    try:
        receipt = transport.request('GET', '/displays/' + segment(hint_id))
    except LinkUnavailable:
        return _pending(hint_id)
    except Problem as error:
        if error.code == 'unknown_hint':
            return _pending(hint_id)
        raise
    return _remember_display(db, row, receipt)


def read_display_observations(db, item_id):
    rows = db.execute(
        "SELECT feature_id, state FROM dispatches WHERE item_id = ? AND state != 'queued'",
        (item_id,),
    )
    shown, pending = set(), set()
    for row in rows:
        target = shown if row['state'] == 'displayed' else pending
        target.add(row['feature_id'])
    # Group-interior features are governed by the group; a late or alias delivery
    # of theirs must not change the ordinary evidence picture.
    from board.hint_pairs import interior_feature_ids
    interior = interior_feature_ids(db, item_id)
    return shown - interior, pending - interior
