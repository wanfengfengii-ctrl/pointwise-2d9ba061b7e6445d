from intake.features import list_item_features
from rules.eligibility import classify_paths
from rules.match import matching_paths
from rules.paths import list_item_paths


def evaluate_claim(db, item_id, answers, shown, pending):
    paths = list_item_paths(db, item_id)
    features = list_item_features(db, item_id)
    return classify_paths(matching_paths(paths, features, answers), shown, pending)
