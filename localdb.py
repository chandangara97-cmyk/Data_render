"""Local replacement for the Firebase database: rules in db_rules.json, saved data in data/store.json."""
import json, threading
from pathlib import Path
from urllib.parse import unquote
ROOT = Path(__file__).parent
STORE = ROOT / 'data' / 'store.json'
LOCK = threading.Lock()

def load():
    db = json.loads((ROOT / 'db_rules.json').read_text(encoding='utf-8'))
    if STORE.exists():
        db.update(json.loads(STORE.read_text(encoding='utf-8')))
    return db

def parts(path):
    return [unquote(p) for p in path.split('?')[0].removesuffix('.json').split('/') if p]

def get(path):
    node = load()
    for p in parts(path):
        node = node.get(p) if isinstance(node, dict) else (node[int(p)] if isinstance(node, list) and p.isdigit() and int(p) < len(node) else None)
    return node

def write(method, path, value=None):
    keys = parts(path)
    if not keys:
        raise ValueError('No path')
    with LOCK:
        db = load()
        node = db
        for k in keys[:-1]:
            if not isinstance(node.get(k), dict):
                node[k] = {}
            node = node[k]
        k = keys[-1]
        if method == 'DELETE':
            node.pop(k, None)
        elif method == 'PATCH':
            node[k] = {**(node.get(k) if isinstance(node.get(k), dict) else {}), **value}
        else:
            node[k] = value
        STORE.parent.mkdir(exist_ok=True)
        old = json.loads(STORE.read_text(encoding='utf-8')) if STORE.exists() else {}
        old[keys[0]] = db.get(keys[0])
        tmp = STORE.with_suffix('.tmp')
        tmp.write_text(json.dumps(old, ensure_ascii=False), encoding='utf-8')
        tmp.replace(STORE)
    return value
