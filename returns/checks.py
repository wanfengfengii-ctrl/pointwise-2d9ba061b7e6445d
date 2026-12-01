from claims.handoff import get_credential
from intake.custody import get_custody_location
from service_io import Problem


def check_credential(db, item_id, token):
    credential = get_credential(db, token)
    if credential is None or credential['state'] != 'granted':
        raise Problem(400, 'invalid_credential')
    if credential['item_id'] != item_id:
        raise Problem(400, 'credential_for_other_item')
    location = get_custody_location(db, item_id)
    if location is None:
        raise Problem(404, 'unknown_custody')
    return credential['claim_id'], location
