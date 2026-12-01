from claims.lookup import lookup_claim
from intake.custody import list_custody_entries
from returns.ledger import get_shift, list_delivered_item_ids, list_shift_deliveries
from returns.receipts import make_return_receipt
from service_io import Problem


def closeout(db, shift_id):
    if get_shift(db, shift_id) is None:
        raise Problem(404, 'unknown_shift')
    deliveries = [
        {'claim': lookup_claim(db, row['claim_id']), 'receipt': make_return_receipt(row)}
        for row in list_shift_deliveries(db, shift_id)
    ]
    delivered = list_delivered_item_ids(db)
    still_held = [entry for entry in list_custody_entries(db) if entry['item_id'] not in delivered]
    return {'shift_id': shift_id, 'deliveries': deliveries, 'still_held': still_held}
