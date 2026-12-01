from board.dispatch import read_display_observations
from claims.attempts import check_attempt_request, get_attempt, save_attempt, save_attempt_result
from claims.decision import evaluate_claim
from claims.handoff import issue_credential
from claims.lookup import lookup_claim
from intake.catalog import get_public_item
from service_io import Problem, require_object, require_text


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
    state, path_id = evaluate_claim(db, item_id, answers, shown, pending)
    save_attempt_result(db, claim_id, state, path_id)
    if state == 'granted':
        issue_credential(db, claim_id)
    return lookup_claim(db, claim_id)
