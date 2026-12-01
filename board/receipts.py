from board.history import get_first_display


def save_display_receipt(db, hint_id):
    db.execute('INSERT INTO display_receipts(hint_id, receipt_id) VALUES (?, ?)',
               (hint_id, 'display:' + hint_id))


def lookup_display_receipt(db, hint_id):
    receipt = db.execute('SELECT receipt_id FROM display_receipts WHERE hint_id = ?',
                         (hint_id,)).fetchone()
    if receipt is None:
        return {'status': 'pending', 'hint_id': hint_id}
    return {
        'status': 'displayed',
        **get_first_display(db, hint_id),
        'receipt_id': receipt['receipt_id'],
    }
