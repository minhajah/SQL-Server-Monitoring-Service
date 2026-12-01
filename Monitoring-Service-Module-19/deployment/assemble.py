"""Assemble verified increments into a new directory; never activate monitoring."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import tempfile


def assemble(source, destination):
    source = Path(source).resolve()
    destination = Path(destination).resolve()
    if destination.exists() or destination.is_relative_to(source):
        raise ValueError('Choose a new destination outside the source repository.')
    if not destination.parent.is_dir():
        raise ValueError('Destination parent must exist.')
    manifest = json.loads(Path(__file__).with_name('manifest.json').read_text(encoding='utf-8'))
    with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
        staged = Path(temp) / 'application'
        staged.mkdir()
        for module, files in sorted(manifest.items()):
            for relative, digest in files.items():
                original = source / module / relative
                if not original.is_file() or original.resolve() != original or not original.is_relative_to(source):
                    raise ValueError(f'Missing or redirected source: {module}/{relative}')
                content = original.read_bytes()
                if hashlib.sha256(content).hexdigest() != digest:
                    raise ValueError(f'Source checksum mismatch: {module}/{relative}')
                target = staged / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(content)
        # Create destination exclusively: never replace an existing installation.
        destination.mkdir()
        try:
            shutil.copytree(staged, destination, dirs_exist_ok=True)
        except Exception:
            shutil.rmtree(destination)
            raise

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source')
    parser.add_argument('destination')
    args = parser.parse_args()
    assemble(args.source, args.destination)
    print('Assembly complete. Monitoring remains disabled.')
