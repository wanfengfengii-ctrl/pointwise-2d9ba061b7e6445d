from service_io import Problem


def open_shift(db, shift_id):
    db.execute('INSERT OR IGNORE INTO shifts(shift_id) VALUES (?)', (shift_id,))


def get_shift(db, shift_id):
    row = db.execute('SELECT shift_id FROM shifts WHERE shift_id = ?', (shift_id,)).fetchone()
    return row['shift_id'] if row else None


def get_delivery(db, return_id):
    row = db.execute('SELECT * FROM deliveries WHERE return_id = ?', (return_id,)).fetchone()
    return dict(row) if row else None


def record_delivery(db, return_id, item_id, credential, claim_id, shift_id, location):
    if db.execute('SELECT 1 FROM deliveries WHERE item_id = ?', (item_id,)).fetchone():
        raise Problem(409, 'item_already_delivered')
    db.execute(
        'INSERT INTO deliveries(return_id, item_id, credential, claim_id, shift_id, location) '
        'VALUES (?, ?, ?, ?, ?, ?)',
        (return_id, item_id, credential, claim_id, shift_id, location),
    )
    return get_delivery(db, return_id)


def list_shift_deliveries(db, shift_id):
    rows = db.execute('SELECT * FROM deliveries WHERE shift_id = ? ORDER BY sequence', (shift_id,))
    return [dict(row) for row in rows]


def list_delivered_item_ids(db):
    return {row['item_id'] for row in db.execute('SELECT item_id FROM deliveries')}
