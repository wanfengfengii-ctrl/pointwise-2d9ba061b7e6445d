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


def save_attempt_result(db, claim_id, state, path_id):
    db.execute('UPDATE attempts SET state = ?, path_id = ? WHERE claim_id = ?',
               (state, path_id, claim_id))
