def classify_paths(paths, shown, pending):
    uncertain = False
    for path in paths:
        members = path['members']
        if shown.intersection(members):
            continue
        if pending.intersection(members):
            uncertain = True
            continue
        return 'granted', path['path_id']
    return ('pending' if uncertain else 'denied'), None
