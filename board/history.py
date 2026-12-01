def record_first_display(db, hint_id, first_for_feature):
    db.execute(
        'INSERT INTO display_history(hint_id, first_for_feature) VALUES (?, ?)',
        (hint_id, int(first_for_feature)),
    )


def get_first_display(db, hint_id):
    row = db.execute(
        'SELECT hints.hint_id, hints.item_id, hints.feature_id, hints.text, '
        'display_history.sequence, display_history.first_for_feature '
        'FROM display_history JOIN hints USING (hint_id) WHERE hint_id = ?', (hint_id,),
    ).fetchone()
    if row is None:
        return None
    result = dict(row)
    result['first_for_feature'] = bool(result['first_for_feature'])
    return result


def list_disclosed_features(db, item_id):
    rows = db.execute(
        'SELECT DISTINCT hints.feature_id FROM display_history '
        'JOIN hints USING (hint_id) WHERE hints.item_id = ?', (item_id,),
    )
    return {row['feature_id'] for row in rows}
