"""Create the single clean professor-submission folder and matching ZIP.

The source worktree is never mutated. Credentials, databases, environments and
development backups are deliberately excluded from the shareable package.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import sys
import zipfile


ROOT = Path(__file__).resolve().parents[1]
DESKTOP = Path.home() / 'Desktop'
NAME = 'HumbleNutri_최종완성본'
DESTINATION = DESKTOP / NAME
ARCHIVE = DESKTOP / f'{NAME}.zip'
EXCLUDED_PARTS = {'.git', '.local', '__pycache__', '.pytest_cache', 'node_modules'}
EXCLUDED_NAMES = {'secrets.toml', '.env'}


def include(relative: Path) -> bool:
    if any(part in EXCLUDED_PARTS or part.startswith('.venv') for part in relative.parts):
        return False
    if relative.name in EXCLUDED_NAMES or relative.name.startswith('.env.'):
        return False
    # The cache directory can contain temporary databases, logs and downloaded models.
    if relative.parts and relative.parts[0] == '.cache':
        return relative.as_posix() == '.cache/korean_foods.json'
    return True


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def main() -> int:
    replace = sys.argv[1:] == ['--replace']
    if (DESTINATION.exists() or ARCHIVE.exists()) and not replace:
        print('Refusing to replace an existing final package:', DESTINATION if DESTINATION.exists() else ARCHIVE)
        return 2
    if replace:
        # Only regenerate the two exact artifacts this script itself owns.
        if DESTINATION.exists():
            shutil.rmtree(DESTINATION)
        if ARCHIVE.exists():
            ARCHIVE.unlink()
    manifest = {}
    for source in ROOT.rglob('*'):
        relative = source.relative_to(ROOT)
        if not source.is_file() or not include(relative):
            continue
        target = DESTINATION / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        manifest[relative.as_posix()] = sha256(target)
    (DESTINATION / 'SUBMISSION_MANIFEST.json').write_text(
        json.dumps({'version': '2026.12.02-final-submission', 'files': manifest}, ensure_ascii=False, indent=2),
        encoding='utf-8')
    with zipfile.ZipFile(ARCHIVE, 'x', zipfile.ZIP_DEFLATED) as archive:
        for path in DESTINATION.rglob('*'):
            if path.is_file():
                archive.write(path, (Path(NAME) / path.relative_to(DESTINATION)).as_posix())
    print('folder=', DESTINATION)
    print('zip=', ARCHIVE)
    print('files=', len(manifest), 'zip_bytes=', ARCHIVE.stat().st_size)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
