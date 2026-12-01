def save_custody(db, item_id, location):
    db.execute('INSERT INTO custody(item_id, location) VALUES (?, ?)', (item_id, location))


def get_custody_location(db, item_id):
    row = db.execute('SELECT location FROM custody WHERE item_id = ?', (item_id,)).fetchone()
    return row['location'] if row else None


def list_custody_entries(db):
    rows = db.execute(
        'SELECT custody.item_id, custody.location FROM custody '
        'JOIN items USING (item_id) ORDER BY items.rowid'
    )
    return [dict(row) for row in rows]
