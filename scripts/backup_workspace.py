"""Local snapshot; exclude credentials, environments and model downloads."""
from datetime import datetime, timezone, timedelta
from pathlib import Path
import hashlib
import json
import sqlite3
import zipfile
from contextlib import closing

ROOT = Path(__file__).resolve().parents[1]


def backup():
    stamp = datetime.now(timezone(timedelta(hours=9))).strftime('%Y%m%d_%H%M%S')
    destination = ROOT / '.local' / 'backups' / stamp
    destination.mkdir(parents=True, exist_ok=True)
    excluded = {'.git', '.local', '.cache', '__pycache__', '.pytest_cache', 'node_modules'}
    hashes = {}
    with zipfile.ZipFile(destination / 'project.zip', 'w', zipfile.ZIP_DEFLATED) as archive:
        for path in ROOT.rglob('*'):
            rel = path.relative_to(ROOT)
            if (not path.is_file() or any(part in excluded or part.startswith('.venv') for part in rel.parts)
                    or path.name in {'secrets.toml', '.env'} or path.name.startswith('.env.')):
                continue
            archive.write(path, rel.as_posix())
            hashes[rel.as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
        cache = ROOT / '.cache' / 'korean_foods.json'
        if cache.exists():
            archive.write(cache, 'public_data/korean_foods.json')
    database = ROOT / '.local' / 'patients.sqlite3'
    if database.exists():
        with closing(sqlite3.connect(database)) as source, closing(sqlite3.connect(destination / 'patients.sqlite3')) as target:
            source.backup(target)
    (destination / 'manifest.json').write_text(json.dumps(hashes, ensure_ascii=False, indent=2), encoding='utf-8')
    print('Backup:', destination, 'files:', len(hashes), 'credentials excluded')
    return destination


if __name__ == '__main__':
    backup()
