from rules.normalize import normalize_feature_text


def matching_paths(paths, features, answers):
    matched = set()
    for feature_id, feature in features.items():
        answer = normalize_feature_text(answers.get(feature_id), feature['normalization_id'])
        if answer and answer == feature['normalized']:
            matched.add(feature_id)
    return [path for path in paths if matched.issuperset(path['members'])]
