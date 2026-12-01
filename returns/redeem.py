from returns.checks import check_credential
from returns.ledger import get_delivery, get_shift, record_delivery
from returns.receipts import make_return_receipt
from service_io import Problem, require_text


def redeem_item(db, return_id, item_id, credential, shift_id):
    return_id = require_text(return_id, 'invalid_return_id')
    item_id = require_text(item_id, 'invalid_item_id')
    credential = require_text(credential, 'invalid_credential')
    shift_id = require_text(shift_id, 'invalid_shift_id')
    existing = get_delivery(db, return_id)
    if existing is not None:
        original = (existing['item_id'], existing['credential'], existing['shift_id'])
        if original != (item_id, credential, shift_id):
            raise Problem(409, 'return_conflict')
        return {'status': 'delivered', 'replayed': True, 'receipt': make_return_receipt(existing)}
    if get_shift(db, shift_id) is None:
        raise Problem(404, 'unknown_shift')
    claim_id, location = check_credential(db, item_id, credential)
    delivery = record_delivery(db, return_id, item_id, credential, claim_id, shift_id, location)
    return {'status': 'delivered', 'replayed': False, 'receipt': make_return_receipt(delivery)}
