import json

from service_io import LinkUnavailable, Problem, segment


def _screen_call(transport, method, route, body=None):
    try:
        return transport.request(method, route, body)
    except LinkUnavailable:
        return None
    except Problem as error:
        if error.code == 'unknown_pair':
            return None
        raise


def arm_on_screen(transport, pair_id, item_id, hint_ids):
    payload = {'pair_id': pair_id, 'item_id': item_id, 'hint_ids': hint_ids}
    return _screen_call(transport, 'POST', '/hint-pairs', payload)


def screen_pair(transport, pair_id):
    return _screen_call(transport, 'GET', '/hint-pairs/' + segment(pair_id))


def screen_receipt(transport, pair_id, hint_id):
    """Ask the screen to select a member; fall back to reading an existing selection."""
    receipt = _screen_call(transport, 'POST', '/hint-pairs/' + segment(pair_id) + '/display',
                           {'hint_id': hint_id})
    if receipt is not None:
        return receipt
    view = screen_pair(transport, pair_id)
    if isinstance(view, dict) and view.get('status') == 'selected':
        return view.get('receipt')
    return None


def selected_receipt(view):
    if isinstance(view, dict) and view.get('status') == 'selected':
        return view.get('receipt')
    return None


def validate_receipt(receipt, item_id, hint_ids):
    if not isinstance(receipt, dict) or receipt.get('status') != 'displayed':
        raise Problem(502, 'invalid_pair_receipt')
    if receipt.get('hint_id') not in hint_ids or receipt.get('item_id') != item_id:
        raise Problem(502, 'invalid_pair_receipt')
    if (type(receipt.get('sequence')) is not int or receipt['sequence'] < 1
            or not isinstance(receipt.get('receipt_id'), str) or not receipt['receipt_id']):
        raise Problem(502, 'invalid_pair_receipt')
    return receipt
