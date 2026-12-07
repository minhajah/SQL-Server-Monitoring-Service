"""Build a checksum-verified development tree, not a production release."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import tempfile

ORDER = ('PY-004-Controlled-Runtime','PY-007-Persistent-Recovery','PY-005-Restricted-Collectors','WP-01-Core-Monitoring')

def build(source, destination):
    source=Path(source).resolve(strict=True); destination=Path(destination).resolve()
    if destination.exists() or destination.is_relative_to(source) or not destination.parent.is_dir():
        raise ValueError('Choose an unused destination outside the source repository.')
    manifest=json.loads(Path(__file__).with_name('overlay-manifest.json').read_text(encoding='utf-8'))
    if set(manifest)!=set(ORDER): raise ValueError('Unexpected overlay manifest.')
    module=source/'Monitoring-Service-Module-19/deployment/assemble.py'
    spec=importlib.util.spec_from_file_location('baseline_assembler',module)
    assembler=importlib.util.module_from_spec(spec); spec.loader.exec_module(assembler)
    with tempfile.TemporaryDirectory(dir=destination.parent) as temporary:
        stage=Path(temporary)/'application'
        assembler.assemble(source,stage)
        for name in ORDER:
            root=source/'Integration'/name/'overlay'
            expected=manifest[name]
            actual={p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_file() and '__pycache__' not in p.parts}
            if actual!=set(expected): raise ValueError(f'Overlay inventory mismatch: {name}')
            for relative,digest in expected.items():
                p=root/relative
                if p.resolve()!=p or not p.is_relative_to(root) or not p.is_file(): raise ValueError('Redirected overlay file.')
                data=p.read_bytes()
                if hashlib.sha256(data).hexdigest()!=digest: raise ValueError(f'Overlay checksum mismatch: {name}/{relative}')
                target=stage/relative; target.parent.mkdir(parents=True,exist_ok=True); target.write_bytes(data)
        destination.mkdir()
        try: shutil.copytree(stage,destination,dirs_exist_ok=True)
        except BaseException:
            shutil.rmtree(destination); raise

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('source'); p.add_argument('destination'); a=p.parse_args()
    build(a.source,a.destination); print('Core development assembly complete. Monitoring remains disabled by default.')
