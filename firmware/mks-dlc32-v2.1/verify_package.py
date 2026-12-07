"""Offline integrity check only. Never opens serial or invokes a flash tool."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
manifest = json.loads((ROOT / 'manifest.json').read_text(encoding='utf-8'))
for entry in manifest['files']:
    path = (ROOT / entry['path']).resolve()
    assert path.is_relative_to(ROOT), entry['path']
    assert hashlib.sha256(path.read_bytes()).hexdigest() == entry['sha256'], path
    if 'bytes' in entry:
        assert path.stat().st_size == entry['bytes'], path
for path in (ROOT / 'local-settings-backup').glob('*.json'):
    json.loads(path.read_bytes())
draft = json.loads((ROOT / 'DRAFT-not-installable.json').read_text())
assert draft['installable'] is False
assert draft['missing_controller_settings']
print(f"Verified {len(manifest['files'])} staged files. No serial access. Configuration still requires live capture.")
