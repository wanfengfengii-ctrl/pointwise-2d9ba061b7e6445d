from hashlib import sha256
from hmac import compare_digest

from board.history import list_disclosed_features, record_first_display
from board.queue import get_hint_request
from board.receipts import lookup_display_receipt, save_display_receipt
from service_io import Problem, require_text


def commit_display(db, hint_id):
    """Record one first display of a queued hint and return its receipt."""
    request = get_hint_request(db, hint_id)
    disclosed = list_disclosed_features(db, request['item_id'])
    record_first_display(db, hint_id, request['feature_id'] not in disclosed)
    save_display_receipt(db, hint_id)
    db.execute('UPDATE screen_state SET hint_id = ? WHERE singleton = 1', (hint_id,))
    return lookup_display_receipt(db, hint_id)


def _interior_features(db, item_id):
    # Imported lazily to avoid a module cycle with board.screen_pairs.
    from board.screen_pairs import interior_features
    return interior_features(db, item_id)


def display_hint(db, hint_id, permit):
    hint_id = require_text(hint_id, 'invalid_hint_id')
    request = get_hint_request(db, hint_id)
    if request is None:
        raise Problem(404, 'unknown_hint')
    if not isinstance(permit, str):
        raise Problem(403, 'invalid_display_permit')
    digest = sha256(permit.encode('utf-8')).hexdigest()
    if not compare_digest(digest, request['permit_digest'].encode('utf-8').decode('utf-8')):
        raise Problem(403, 'invalid_display_permit')
    receipt = lookup_display_receipt(db, hint_id)
    if receipt['status'] == 'displayed':
        return receipt
    interior = _interior_features(db, request['item_id'])
    if request['feature_id'] in interior:
        # A group-interior feature may only be revealed through the group itself;
        # late deliveries and other hint numbers cannot disclose it independently.
        raise Problem(409, 'group_hint_blocked')
    return commit_display(db, hint_id)

def get_current_display(db):
    row = db.execute('SELECT hint_id FROM screen_state WHERE singleton = 1').fetchone()
    if row['hint_id'] is None:
        return {'status': 'empty'}
    return lookup_display_receipt(db, row['hint_id'])
