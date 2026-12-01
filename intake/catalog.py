def list_public_items(db):
    rows = db.execute('SELECT item_id, description FROM items ORDER BY rowid')
    return [dict(row) for row in rows]


def get_public_item(db, item_id):
    row = db.execute('SELECT item_id, description FROM items WHERE item_id = ?', (item_id,)).fetchone()
    return dict(row) if row else None
