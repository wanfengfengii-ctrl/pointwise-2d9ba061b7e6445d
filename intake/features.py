from rules.normalize import NORMALIZATION_ID, normalize_feature_text
from service_io import Problem, require_object, require_text


def build_feature_rows(features):
    features = require_object(features, 'invalid_features')
    if not features:
        raise Problem(400, 'invalid_features')
    rows = []
    for feature_id, text in features.items():
        require_text(feature_id, 'invalid_feature_id')
        require_text(text, 'invalid_feature_text')
        normalized = normalize_feature_text(text)
        if not normalized:
            raise Problem(400, 'invalid_feature_text')
        rows.append((feature_id, text, normalized, NORMALIZATION_ID))
    return rows


def save_item_features(db, item_id, rows):
    db.executemany(
        'INSERT INTO features(item_id, feature_id, text, normalized, normalization_id) '
        'VALUES (?, ?, ?, ?, ?)',
        [(item_id, *row) for row in rows],
    )


def get_item_feature(db, item_id, feature_id):
    row = db.execute(
        'SELECT feature_id, text, normalized, normalization_id FROM features '
        'WHERE item_id = ? AND feature_id = ?', (item_id, feature_id),
    ).fetchone()
    return dict(row) if row else None


def list_item_features(db, item_id):
    rows = db.execute(
        'SELECT feature_id, text, normalized, normalization_id FROM features WHERE item_id = ?',
        (item_id,),
    )
    return {row['feature_id']: dict(row) for row in rows}
