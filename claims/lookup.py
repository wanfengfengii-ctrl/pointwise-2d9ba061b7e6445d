from claims.attempts import get_attempt
from claims.handoff import get_claim_credential


def lookup_claim(db, claim_id):
    attempt = get_attempt(db, claim_id)
    if attempt is None:
        return {'status': 'not_found'}
    result = {'status': attempt['state'], 'claim_id': claim_id, 'item_id': attempt['item_id']}
    if attempt['pair_id'] is not None:
        result['pair_id'] = attempt['pair_id']
        result['path_id'] = attempt['path_id']
        if attempt['display_receipt_id'] is not None:
            result['display_receipt_id'] = attempt['display_receipt_id']
    elif attempt['state'] == 'granted':
        result['path_id'] = attempt['path_id']
    if attempt['state'] == 'granted':
        result['credential'] = get_claim_credential(db, claim_id)
    if attempt['state'] == 'denied':
        result['reason'] = 'insufficient_evidence'
    return result
