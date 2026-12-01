import argparse
import json
from pathlib import Path
from secrets import token_hex
from tempfile import TemporaryDirectory

from board.dispatch import get_dispatch, screen_queue_payload, stage_hint
from board.queue import queue_hint
from board.screen_http import initialize_screen, serve_screen
from claims.desk_http import initialize_desk, serve_desk
from intake.features import get_item_feature
from intake.register import register_item
from returns.ledger import open_shift
from rules.paths import define_paths
from service_io import JsonClient, connection, running, transaction


SAMPLE_FILE = Path(__file__).resolve().parent / 'samples' / 'festival.json'


def load_sample():
    return json.loads(SAMPLE_FILE.read_text(encoding='utf-8'))


def _read_installation(db):
    db.execute('CREATE TABLE IF NOT EXISTS sample_installation (name TEXT PRIMARY KEY, refs TEXT NOT NULL)')
    row = db.execute('SELECT refs FROM sample_installation WHERE name = ?', ('festival-v1',)).fetchone()
    return json.loads(row['refs']) if row else None


def _mark_installation(db, refs):
    db.execute('INSERT INTO sample_installation(name, refs) VALUES (?, ?)',
               ('festival-v1', json.dumps(refs, ensure_ascii=False)))


def install_desk(database, sample):
    initialize_desk(database)
    with connection(database) as db, transaction(db, write=True):
        existing = _read_installation(db)
        if existing is not None:
            return existing
        items = {}
        for item in sample['items']:
            registered = register_item(db, item['description'], item['location'], item['features'])
            item_id = registered['item_id']
            paths = [
                {'path_id': path['path_id'], 'members': [
                    {'item_id': item_id, 'feature_id': feature_id} for feature_id in path['members']
                ]}
                for path in item['paths']
            ]
            define_paths(db, item_id, paths)
            items[item['name']] = item_id
        for shift in sample['shifts']:
            open_shift(db, shift)
        hint = sample['queued_hint']
        item_id = items[hint['item']]
        feature = get_item_feature(db, item_id, hint['feature_id'])
        record = stage_hint(db, hint['operation_id'], item_id, hint['feature_id'], feature['text'])
        refs = {'items': items, 'hint_id': record['hint_id']}
        _mark_installation(db, refs)
        return refs


def install_screen(database, desk_database, refs):
    initialize_screen(database)
    with connection(desk_database) as desk:
        payload = screen_queue_payload(get_dispatch(desk, refs['hint_id']))
    with connection(database) as db, transaction(db, write=True):
        if _read_installation(db) is None:
            result = queue_hint(db, **payload)
            _mark_installation(db, {'hint_id': result['hint_id']})


def install_samples(directory):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    desk_database = directory / 'desk.sqlite3'
    refs = install_desk(desk_database, load_sample())
    install_screen(directory / 'screen.sqlite3', desk_database, refs)
    return refs


def demo(directory):
    refs = install_samples(directory)
    key = token_hex(24)
    with running(serve_screen(directory / 'screen.sqlite3', key)) as screen_port:
        screen = JsonClient(screen_port, key)
        with running(serve_desk(directory / 'desk.sqlite3', screen)) as desk_port:
            desk = JsonClient(desk_port)
            items = desk.request('GET', '/items')['items']
            item_id = refs['items']['star']
            shown = desk.request('POST', '/displays', {'hint_id': refs['hint_id']})
            answers = {'C': '  m-7  ', 'B': '红绳'}
            grant = desk.request('POST', '/claims', {
                'claim_id': 'demo-claim', 'item_id': item_id, 'answers': answers,
            })
            returned = desk.request('POST', '/returns', {
                'return_id': 'demo-return', 'item_id': item_id, 'credential': grant['credential'],
                'shift_id': 'front',
            })
            report = desk.request('GET', '/shifts/front')
            screen_view = screen.request('GET', '/screen')
            assert len(items) == 2 and items[0]['item_id'] != items[1]['item_id']
            assert (shown['status'], shown['feature_id'], shown['text']) == ('displayed', 'A', 'Star')
            assert screen_view == shown and grant['status'] == 'granted' and grant['path_id'] == 'P-BC'
            assert returned['status'] == 'delivered' and returned['replayed'] is False
            assert report['deliveries'] == [{'claim': grant, 'receipt': returned['receipt']}]
            assert [row['item_id'] for row in report['still_held']] == [refs['items']['moon']]
            print(json.dumps({'catalog': items, 'screen': screen_view, 'closeout': report}, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description='Install or demonstrate the festival sample')
    parser.add_argument('--data-dir', type=Path, default=Path('work-data'))
    parser.add_argument('--demo', action='store_true')
    args = parser.parse_args()
    if args.demo:
        with TemporaryDirectory(prefix='festival-demo-') as directory:
            demo(Path(directory))
    else:
        print(json.dumps(install_samples(args.data_dir), ensure_ascii=False))


if __name__ == '__main__':
    main()
