"""Build the named local development original and the professor submission ZIP."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import sys
import zipfile


ROOT = Path(__file__).resolve().parents[1]
DESKTOP = Path.home() / 'Desktop'
NAME = '장안대학교_1학년B반_3조_HumbleNutri'
DEVELOPMENT = DESKTOP / NAME
ARCHIVE = DESKTOP / f'{NAME}.zip'
EXCLUDED_PARTS = {'.git', '.local', '__pycache__', '.pytest_cache', 'node_modules'}


def include(relative: Path, *, secrets: bool) -> bool:
    if any(part in EXCLUDED_PARTS or part.startswith('.venv') for part in relative.parts):
        return False
    if relative.name == 'secrets.toml':
        return secrets
    if relative.name == '.env' or relative.name.startswith('.env.'):
        return False
    return not relative.parts or relative.parts[0] != '.cache' or relative.as_posix() == '.cache/korean_foods.json'


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def source_files(*, secrets: bool):
    for source in ROOT.rglob('*'):
        relative = source.relative_to(ROOT)
        if source.is_file() and include(relative, secrets=secrets):
            yield source, relative


def main() -> int:
    replace = sys.argv[1:] == ['--replace']
    if (DEVELOPMENT.exists() or ARCHIVE.exists()) and not replace:
        print('Target already exists; refusing to overwrite:', DEVELOPMENT if DEVELOPMENT.exists() else ARCHIVE)
        return 2
    if replace:
        if DEVELOPMENT.exists():
            shutil.rmtree(DEVELOPMENT)
        if ARCHIVE.exists():
            ARCHIVE.unlink()
    if not (ROOT / '.streamlit' / 'secrets.toml').is_file():
        print('Local development credentials are missing; no final original was created.')
        return 3
    development_manifest, submission_manifest = {}, {}
    for source, relative in source_files(secrets=True):
        destination = DEVELOPMENT / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
        development_manifest[relative.as_posix()] = sha256(destination)
    for source, relative in source_files(secrets=False):
        submission_manifest[relative.as_posix()] = sha256(source)
    (DEVELOPMENT / 'DEVELOPMENT_MANIFEST.json').write_text(json.dumps({
        'version': '2026.12.02-final-submission', 'contains_local_api_configuration': True,
        'files': development_manifest}, ensure_ascii=False, indent=2), encoding='utf-8')
    with zipfile.ZipFile(ARCHIVE, 'x', zipfile.ZIP_DEFLATED) as archive:
        for source, relative in source_files(secrets=False):
            archive.write(source, (Path(NAME) / relative).as_posix())
        archive.writestr(f'{NAME}/SUBMISSION_MANIFEST.json', json.dumps({
            'version': '2026.12.02-final-submission', 'contains_local_api_configuration': False,
            'files': submission_manifest}, ensure_ascii=False, indent=2))
    print('development=', DEVELOPMENT)
    print('zip=', ARCHIVE)
    print('development_files=', len(development_manifest), 'submission_files=', len(submission_manifest))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
