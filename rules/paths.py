import json

from intake.catalog import get_public_item
from intake.features import list_item_features
from service_io import Problem, require_object, require_text


def _canonical_paths(item_id, paths, features):
    if not isinstance(paths, list) or not paths:
        raise Problem(400, 'empty_path_set')
    canonical = []
    used_ids = set()
    for path in paths:
        path = require_object(path, 'invalid_path')
        path_id = require_text(path.get('path_id'), 'invalid_path_id')
        if path_id in used_ids:
            raise Problem(400, 'duplicate_path_id')
        used_ids.add(path_id)
        members = path.get('members')
        if not isinstance(members, list) or not members:
            raise Problem(400, 'empty_path')
        names = set()
        for member in members:
            member = require_object(member, 'invalid_feature_reference')
            feature_id = require_text(member.get('feature_id'), 'invalid_feature_id')
            if member.get('item_id') != item_id or feature_id not in features:
                raise Problem(400, 'invalid_feature_reference')
            names.add(feature_id)
        canonical.append({'path_id': path_id, 'members': sorted(names)})
    return canonical


def define_paths(db, item_id, paths):
    item_id = require_text(item_id, 'invalid_item_id')
    if get_public_item(db, item_id) is None:
        raise Problem(404, 'unknown_item')
    canonical = _canonical_paths(item_id, paths, list_item_features(db, item_id))
    existing = list_item_paths(db, item_id)
    if existing and existing != canonical:
        raise Problem(409, 'paths_already_fixed')
    if not existing:
        db.executemany(
            'INSERT INTO paths(item_id, path_id, ordinal, members) VALUES (?, ?, ?, ?)',
            [(item_id, path['path_id'], ordinal, json.dumps(path['members'], ensure_ascii=False))
             for ordinal, path in enumerate(canonical)],
        )
    return {'status': 'configured', 'item_id': item_id, 'paths': canonical}


def list_item_paths(db, item_id):
    rows = db.execute(
        'SELECT path_id, members FROM paths WHERE item_id = ? ORDER BY ordinal', (item_id,),
    )
    return [{'path_id': row['path_id'], 'members': json.loads(row['members'])} for row in rows]
