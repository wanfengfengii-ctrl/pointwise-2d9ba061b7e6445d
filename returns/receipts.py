from returns.ledger import get_delivery
from service_io import Problem


def make_return_receipt(delivery):
    return {'receipt_id': 'return:' + delivery['return_id'], **delivery}


def lookup_return_receipt(db, return_id):
    delivery = get_delivery(db, return_id)
    if delivery is None:
        raise Problem(404, 'unknown_return')
    return {'status': 'delivered', 'receipt': make_return_receipt(delivery)}
