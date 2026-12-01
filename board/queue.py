from service_io import Problem, require_text


def queue_hint(db, operation_id, hint_id, item_id, feature_id, text, permit_digest):
    values = (
        require_text(operation_id, 'invalid_operation_id'),
        require_text(hint_id, 'invalid_hint_id'),
        require_text(item_id, 'invalid_item_id'),
        require_text(feature_id, 'invalid_feature_id'),
        require_text(text, 'invalid_feature_text'),
        require_text(permit_digest, 'invalid_permit_digest'),
    )
    existing = db.execute(
        'SELECT operation_id, hint_id, item_id, feature_id, text, permit_digest '
        'FROM hints WHERE operation_id = ?', (operation_id,),
    ).fetchone()
    if existing is not None:
        if tuple(existing) != values:
            raise Problem(409, 'operation_conflict')
    else:
        if get_hint_request(db, hint_id) is not None:
            raise Problem(409, 'hint_conflict')
        db.execute(
            'INSERT INTO hints(operation_id, hint_id, item_id, feature_id, text, permit_digest) '
            'VALUES (?, ?, ?, ?, ?, ?)', values,
        )
    return {'status': 'queued', 'hint_id': hint_id}


def get_hint_request(db, hint_id):
    row = db.execute('SELECT * FROM hints WHERE hint_id = ?', (hint_id,)).fetchone()
    return dict(row) if row else None
