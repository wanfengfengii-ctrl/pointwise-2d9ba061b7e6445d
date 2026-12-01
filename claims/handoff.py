from secrets import token_urlsafe


def issue_credential(db, claim_id):
    token = token_urlsafe(32)
    db.execute('INSERT INTO credentials(token, claim_id) VALUES (?, ?)', (token, claim_id))
    return token


def get_credential(db, token):
    row = db.execute(
        'SELECT credentials.token, attempts.claim_id, attempts.item_id, attempts.state '
        'FROM credentials JOIN attempts USING (claim_id) WHERE credentials.token = ?', (token,),
    ).fetchone()
    return dict(row) if row else None


def get_claim_credential(db, claim_id):
    row = db.execute('SELECT token FROM credentials WHERE claim_id = ?', (claim_id,)).fetchone()
    return row['token'] if row else None
