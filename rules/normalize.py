import unicodedata


NORMALIZATION_ID = 'nfc-strip-casefold-nfc-v1'


def normalize_feature_text(value, normalization_id=NORMALIZATION_ID):
    if normalization_id != NORMALIZATION_ID:
        raise ValueError(f'unknown feature normalization: {normalization_id}')
    if not isinstance(value, str):
        return None
    composed = unicodedata.normalize('NFC', value)
    return unicodedata.normalize('NFC', composed.strip().casefold())
