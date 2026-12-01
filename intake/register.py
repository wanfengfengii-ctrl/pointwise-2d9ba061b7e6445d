from secrets import token_hex

from intake.custody import save_custody
from intake.features import build_feature_rows, save_item_features
from service_io import require_text


def register_item(db, description, location, features):
    description = require_text(description, 'missing_description').strip()
    location = require_text(location, 'missing_location').strip()
    rows = build_feature_rows(features)
    item_id = 'I-' + token_hex(12)
    db.execute('INSERT INTO items(item_id, description) VALUES (?, ?)', (item_id, description))
    save_custody(db, item_id, location)
    save_item_features(db, item_id, rows)
    return {'status': 'registered', 'item_id': item_id}
