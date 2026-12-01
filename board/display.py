from hashlib import sha256
from hmac import compare_digest

from board.history import list_disclosed_features, record_first_display
from board.queue import get_hint_request
from board.receipts import lookup_display_receipt, save_display_receipt
from service_io import Problem, require_text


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
    disclosed = list_disclosed_features(db, request['item_id'])
    record_first_display(db, hint_id, request['feature_id'] not in disclosed)
    save_display_receipt(db, hint_id)
    db.execute('UPDATE screen_state SET hint_id = ? WHERE singleton = 1', (hint_id,))
    return lookup_display_receipt(db, hint_id)


def get_current_display(db):
    row = db.execute('SELECT hint_id FROM screen_state WHERE singleton = 1').fetchone()
    if row['hint_id'] is None:
        return {'status': 'empty'}
    return lookup_display_receipt(db, row['hint_id'])
