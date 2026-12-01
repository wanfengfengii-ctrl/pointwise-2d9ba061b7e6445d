import json

from service_io import Problem


def get_attempt(db, claim_id):
    row = db.execute('SELECT * FROM attempts WHERE claim_id = ?', (claim_id,)).fetchone()
    return dict(row) if row else None


def _answer_key(answers):
    return json.dumps(answers, ensure_ascii=False, sort_keys=True, allow_nan=False)


def save_attempt(db, claim_id, item_id, answers):
    db.execute(
        "INSERT INTO attempts(claim_id, item_id, answers, state) VALUES (?, ?, ?, 'pending')",
        (claim_id, item_id, _answer_key(answers)),
    )


def check_attempt_request(attempt, item_id, answers):
    if attempt['item_id'] != item_id or attempt['answers'] != _answer_key(answers):
        raise Problem(409, 'claim_conflict')


def save_attempt_result(db, claim_id, state, path_id, *, pair_id=None, branch_paths=None,
                        display_receipt_id=None):
    db.execute(
        'UPDATE attempts SET state = ?, path_id = ?, pair_id = ?, branch_paths = ?, '
        'display_receipt_id = ? WHERE claim_id = ?',
        (state, path_id, pair_id,
         json.dumps(branch_paths, ensure_ascii=False) if branch_paths is not None else None,
         display_receipt_id, claim_id),
    )


def get_branch_paths(attempt):
    raw = attempt['branch_paths']
    return json.loads(raw) if raw is not None else None
