from board.dispatch import find_dispatch
from intake.features import list_item_features
from rules.eligibility import classify_paths
from rules.match import matching_paths
from rules.paths import list_item_paths


def evaluate_claim(db, item_id, answers, shown, pending):
    paths = list_item_paths(db, item_id)
    features = list_item_features(db, item_id)
    return classify_paths(matching_paths(paths, features, answers), shown, pending)


def _branch(db, item_id, answers, chosen_feature, exterior_shown, exterior_pending):
    paths = list_item_paths(db, item_id)
    features = list_item_features(db, item_id)
    matching = matching_paths(paths, features, answers)
    return classify_paths(matching, exterior_shown | {chosen_feature}, exterior_pending)


def evaluate_selected(db, item_id, answers, chosen_feature, interior, shown, pending):
    """Judge a claim against one known selection: it is disclosed, the other group
    feature is only available if matched, and outside features keep ordinary rules."""
    return _branch(db, item_id, answers, chosen_feature,
                   set(shown) - set(interior), set(pending) - set(interior))


def evaluate_pair_claim(db, item_id, answers, hint_ids, interior, shown, pending):
    """Decide a claim while a confirmed group awaits its selection.

    Each still-possible selection is judged independently: the chosen feature is
    treated as disclosed, the other group feature may only be matched (not
    restricted by any late ordinary delivery), and features outside the group
    follow the ordinary shown/pending rules. Only paths qualified at this moment
    are remembered for later adoption.
    """
    chosen = {hint_id: find_dispatch(db, hint_id)['feature_id'] for hint_id in hint_ids}
    exterior_shown = set(shown) - set(interior)
    exterior_pending = set(pending) - set(interior)
    statuses = {}
    qualified = {}
    for hint_id in hint_ids:
        state, path_id = _branch(
            db, item_id, answers, chosen[hint_id], exterior_shown, exterior_pending)
        statuses[hint_id] = state
        if state == 'granted':
            qualified[hint_id] = path_id
    if all(state == 'granted' for state in statuses.values()):
        return 'granted', None, qualified
    if all(state == 'denied' for state in statuses.values()):
        return 'denied', None, None
    return 'pending', None, qualified or None
