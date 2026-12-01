import json

from board.dispatch import read_display_observations
from board.hint_pairs import (find_pair_for_item, pair_feature_ids, pair_hint_ids,
                              stored_receipt)
from claims.attempts import (check_attempt_request, get_attempt, get_branch_paths, save_attempt,
                             save_attempt_result)
from claims.decision import evaluate_claim, evaluate_pair_claim, evaluate_selected
from claims.handoff import issue_credential
from claims.lookup import lookup_claim
from intake.catalog import get_public_item
from service_io import Problem, require_object, require_text


def _group_context(db, item_id):
    """Return the group row on the item, whatever its arming state."""
    return find_pair_for_item(db, item_id)


def claim_item(db, claim_id, item_id, answers):
    claim_id = require_text(claim_id, 'invalid_claim_id')
    item_id = require_text(item_id, 'invalid_item_id')
    answers = require_object(answers, 'invalid_answers')
    attempt = get_attempt(db, claim_id)
    if attempt is not None:
        check_attempt_request(attempt, item_id, answers)
        if attempt['state'] != 'pending':
            return lookup_claim(db, claim_id)
    else:
        if get_public_item(db, item_id) is None:
            raise Problem(404, 'unknown_item')
        save_attempt(db, claim_id, item_id, answers)
    shown, pending = read_display_observations(db, item_id)
    pair = _group_context(db, item_id)
    if pair is None:
        state, path_id = evaluate_claim(db, item_id, answers, shown, pending)
        save_attempt_result(db, claim_id, state, path_id)
        if state == 'granted':
            issue_credential(db, claim_id)
        return lookup_claim(db, claim_id)
    if pair['status'] == 'pending':
        # The group is being armed but not yet verified on the screen: wait.
        save_attempt_result(db, claim_id, 'pending', None, pair_id=pair['pair_id'])
        return lookup_claim(db, claim_id)
    if pair['status'] == 'selected':
        receipt = stored_receipt(pair)
        state, path_id = _resolve_selection(db, item_id, answers, pair, receipt)
        save_attempt_result(db, claim_id, state, path_id, pair_id=pair['pair_id'],
                            display_receipt_id=receipt['receipt_id'])
        if state == 'granted':
            issue_credential(db, claim_id)
        return lookup_claim(db, claim_id)
    state, path_id, qualified = evaluate_pair_claim(
        db, item_id, answers, pair_hint_ids(pair), pair_feature_ids(db, pair), shown, pending,
    )
    save_attempt_result(db, claim_id, state, path_id, pair_id=pair['pair_id'],
                        branch_paths=qualified)
    if state == 'granted':
        issue_credential(db, claim_id)
    return lookup_claim(db, claim_id)


def _resolve_selection(db, item_id, answers, pair, receipt):
    interior = pair_feature_ids(db, pair)
    shown, pending = read_display_observations(db, item_id)
    state, path_id = evaluate_selected(
        db, item_id, answers, receipt['feature_id'], interior, shown, pending)
    return state, path_id


def reevaluate_armed_claims(db, pair):
    """Once the group is verified armed, settle claims taken before confirmation."""
    interior = pair_feature_ids(db, pair)
    hint_ids = pair_hint_ids(pair)
    rows = db.execute(
        "SELECT * FROM attempts WHERE item_id = ? AND pair_id = ? AND state = 'pending' "
        'AND branch_paths IS NULL',
        (pair['item_id'], pair['pair_id']),
    ).fetchall()
    for row in rows:
        shown, pending = read_display_observations(db, pair['item_id'])
        state, path_id, qualified = evaluate_pair_claim(
            db, row['item_id'], json.loads(row['answers']), hint_ids, interior, shown, pending)
        save_attempt_result(db, row['claim_id'], state, path_id, pair_id=pair['pair_id'],
                            branch_paths=qualified)
        if state == 'granted':
            issue_credential(db, row['claim_id'])


def settle_pair_claims(db, pair, receipt):
    """Reconcile claims once the actual selection is known.

    Granted claims still lacking a path adopt only the path that already qualified
    for the actual selection when the credential was issued; later disclosures never
    change it. Claims still pending are judged solely against the actual selection.
    """
    interior = pair_feature_ids(db, pair)
    hint_id = receipt['hint_id']
    granted = db.execute(
        "SELECT * FROM attempts WHERE item_id = ? AND pair_id = ? AND state = 'granted' "
        'AND path_id IS NULL AND branch_paths IS NOT NULL',
        (pair['item_id'], pair['pair_id']),
    ).fetchall()
    for row in granted:
        qualified = get_branch_paths(row) or {}
        path_id = qualified.get(hint_id)
        if path_id is None:
            continue
        save_attempt_result(db, row['claim_id'], 'granted', path_id, pair_id=pair['pair_id'],
                            display_receipt_id=receipt['receipt_id'])
    pending = db.execute(
        "SELECT * FROM attempts WHERE item_id = ? AND pair_id = ? AND state = 'pending'",
        (pair['item_id'], pair['pair_id']),
    ).fetchall()
    for row in pending:
        shown, pending_obs = read_display_observations(db, pair['item_id'])
        state, path_id = evaluate_selected(
            db, row['item_id'], json.loads(row['answers']), receipt['feature_id'],
            interior, shown, pending_obs)
        save_attempt_result(db, row['claim_id'], state, path_id, pair_id=pair['pair_id'],
                            display_receipt_id=receipt['receipt_id'])
        if state == 'granted':
            issue_credential(db, row['claim_id'])
