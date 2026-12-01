"""Validate a trusted Module 01–19 source tree in an isolated temporary build.
No installation, service registration, SQL probe or production authorization.
Run only against reviewed source: the regression suite executes Python code.
"""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile


def check_collectors(root):
    folder = root / 'sql' / 'collectors'
    entries = json.loads((folder / 'manifest.json').read_text(encoding='utf-8'))['collectors']
    if set(entries) != {f'COL-{n:02d}' for n in range(1, 17)}:
        raise ValueError('Unexpected collector IDs')
    names = set()
    for entry in entries.values():
        name = entry['file']
        if Path(name).name != name or name in names or not name.endswith('.sql'):
            raise ValueError('Invalid collector path')
        names.add(name)
        path = folder / name
        if path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest() != entry['sha256']:
            raise ValueError('Collector integrity failure')
    if names != {p.name for p in folder.glob('*.sql')}:
        raise ValueError('Unexpected SQL collector files')
    return len(names)


def check_safety(root):
    settings = json.loads((root / 'config/settings.example.json').read_text(encoding='utf-8'))
    expected = {'monitoring_enabled': False, 'production_collection_enabled': False,
                'pilot_mode_enabled': True, 'email_enabled': False}
    if any(settings['safety'].get(k) is not v for k, v in expected.items()):
        raise ValueError('Unsafe example settings')
    if settings['maximum_concurrent_connections'] != 2:
        raise ValueError('Unexpected initial connection limit')
    if settings['repository']['driver'] not in ('ODBC Driver 17 for SQL Server', 'ODBC Driver 18 for SQL Server'):
        raise ValueError('Unsupported driver')
    if settings['repository']['authentication'] != 'WINDOWS':
        raise ValueError('Unexpected authentication mode')


def run(source):
    if sys.version_info[:2] != (3, 13) or struct.calcsize('P') != 8:
        raise ValueError('Python 3.13 x64 required')
    source = Path(source).resolve(strict=True)
    assembler = source / 'Monitoring-Service-Module-19/deployment/assemble.py'
    with tempfile.TemporaryDirectory(prefix='monitoring-validation-') as tmp:
        app = Path(tmp) / 'app'
        subprocess.run([sys.executable, str(assembler), str(source), str(app)], check=True, timeout=120)
        count = check_collectors(app)
        check_safety(app)
        commands = [ ['-m', 'compileall', '-q', 'monitoring_service', 'tests'],
                     ['-m', 'unittest', 'discover', '-s', 'tests', '-v'],
                     ['-m', 'monitoring_service', '--check'],
                     ['-m', 'monitoring_service', '--validate-config', 'config/settings.example.json'] ]
        for command in commands:
            subprocess.run([sys.executable, *command], cwd=app, check=True, timeout=180)
    return {'development_validation': 'PASS', 'collector_files_verified': count,
            'production_ready': False, 'live_sql_validation': 'NOT_RUN',
            'windows_deployment_validation': 'NOT_RUN'}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', help='Trusted repository root containing Modules 01–19')
    args = parser.parse_args()
    try:
        print(json.dumps(run(args.source), indent=2))
    except (ValueError, OSError, KeyError, subprocess.SubprocessError) as exc:
        print('Validation failed: ' + type(exc).__name__, file=sys.stderr)
        raise SystemExit(1)
