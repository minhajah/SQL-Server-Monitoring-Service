"""Search, view and export a trusted, versioned local SQL catalog. No database access."""
import argparse
import hashlib
import html
import json
from pathlib import Path, PurePosixPath
import re
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent / 'library'

class Library:
    def __init__(self, root=ROOT):
        self.root = Path(root).resolve(strict=True)
        self.entries = json.loads((self.root / 'catalog.json').read_text(encoding='utf-8'))['scripts']
        self.by_id = {}
        paths = set()
        for entry in self.entries:
            key, relative = entry['id'], entry['path']
            p = PurePosixPath(relative)
            if (not re.fullmatch(r'[A-Z0-9-]+', key) or key in self.by_id or relative in paths
                or p.is_absolute() or '..' in p.parts or '\\' in relative or ':' in relative
                or p.suffix.lower() != '.sql' or not re.fullmatch(r'[0-9a-f]{64}', entry['sha256'])):
                raise ValueError('Invalid catalog entry')
            self.by_id[key] = entry
            paths.add(relative)

    def read(self, key):
        entry = self.by_id[key]
        path = self.root / entry['path']
        if path.resolve(strict=True) != path or not path.is_relative_to(self.root) or not path.is_file():
            raise ValueError('Invalid script location')
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != entry['sha256']:
            raise ValueError('Script checksum mismatch')
        return data

    def search(self, query='', category=None, tag=None, risk=None):
        terms = query.casefold().replace('-', ' ').split()
        return [e for e in self.entries if (category is None or e['category']==category)
                and (tag is None or tag in e.get('tags', []))
                and (risk is None or e['risk'].startswith(risk))
                and all(t in (' '.join(str(e[k]) for k in ('id','title','description','category','source','risk','path')) + ' ' + ' '.join(e.get('tags', []))).casefold().replace('-', ' ') for t in terms)]

    def verify(self):
        for key in self.by_id:
            self.read(key)
        return len(self.by_id)

    def export(self, key, destination):
        data = self.read(key)
        path = Path(destination)
        if path.suffix.lower() != '.sql':
            raise ValueError('Destination must end in .sql')
        with path.open('xb') as output:
            output.write(data)

    def render(self):
        esc = lambda x: html.escape(str(x), quote=True)
        sections = []
        for e in self.entries:
            source = self.read(e['id']).decode('utf-8-sig')
            tags = e.get('tags', [])
            fields = ' '.join(str(e[k]) for k in ('id','title','category','description','risk','source','path')) + ' ' + ' '.join(tags)
            chips = ''.join(f'<button class="chip" data-tag="{esc(t)}">{esc(t)}</button>' for t in tags)
            sections.append(f'<article data-search="{esc(fields.lower().replace("-", " "))}" data-category="{esc(e["category"])}" data-risk="{esc(e["risk"])}" data-tags="{esc(" ".join(tags))}" data-source="{esc(e["source"])}"><details><summary>{esc(e["title"])} <small>{esc(e["id"])}</small></summary><p>{esc(e["description"])}</p><p><b>Risk:</b> {esc(e["risk"])}</p><div>{chips}</div><p>{esc(e["prerequisites"])}</p><p>Source: {esc(e["source"])} · SHA-256: <code>{esc(e["sha256"])}</code></p><button class="copy">Copy SQL</button> <a href="{esc(quote("library/"+e["path"], safe="/"))}" download>Original .sql (package)</a><pre>{esc(source)}</pre></details></article>')
        template = (Path(__file__).parent / 'template.html').read_text(encoding='utf-8')
        return template.replace('<!-- SCRIPTS -->', ''.join(sections))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest='command',required=True)
    s=sub.add_parser('search');s.add_argument('query',nargs='?',default='');s.add_argument('--category');s.add_argument('--tag');s.add_argument('--risk')
    s=sub.add_parser('view');s.add_argument('id')
    s=sub.add_parser('export');s.add_argument('id');s.add_argument('destination')
    sub.add_parser('verify')
    s=sub.add_parser('html');s.add_argument('destination')
    args=p.parse_args()
    lib=Library()
    if args.command=='search':
        for e in lib.search(args.query,args.category,args.tag,args.risk): print(f'{e["id"]} | {e["title"]} | {e["risk"]}')
    elif args.command=='view': print(lib.read(args.id).decode('utf-8-sig'))
    elif args.command=='export': lib.export(args.id,args.destination)
    elif args.command=='verify': print(f'{lib.verify()} scripts verified')
    elif args.command=='html':
        with Path(args.destination).open('x',encoding='utf-8') as f: f.write(lib.render())

if __name__=='__main__': main()
