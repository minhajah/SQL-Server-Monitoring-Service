"""Register a reviewed UTF-8 SQL script and rebuild the offline catalog. No SQL execution."""
import argparse
import hashlib
import json
from pathlib import Path
import re
from .library import Library, ROOT


def register(root, source_file, *, key, title, category, description, source, risk, prerequisites, tags):
    root = Path(root).resolve(strict=True)
    lib = Library(root)
    lib.verify()
    if not re.fullmatch(r'[A-Z0-9-]{1,80}', key) or key in lib.by_id:
        raise ValueError('Invalid or duplicate script ID')
    if risk not in ('ASSESSMENT', 'COLLECTOR', 'CHANGE', 'CENTRAL DEPLOYMENT', 'UNREVIEWED'):
        raise ValueError('Invalid risk')
    if not all(isinstance(v,str) and v.strip() for v in (title,category,description,source,prerequisites)):
        raise ValueError('Metadata is required')
    tags = sorted(set(t.strip().lower() for t in tags))
    if not tags or any(not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', t) for t in tags):
        raise ValueError('Tags must be lowercase hyphenated words')
    file = Path(source_file)
    if file.suffix.lower() != '.sql': raise ValueError('Expected a .sql file')
    data = file.read_bytes()
    if not data or len(data)>2_000_000: raise ValueError('Empty or oversized script')
    data.decode('utf-8-sig')
    digest = hashlib.sha256(data).hexdigest()
    if any(e['sha256']==digest for e in lib.entries): raise ValueError('Identical script already registered')
    dest = root/'scripts'/'Contributed'/f'{key}.sql'
    dest.parent.mkdir(parents=True,exist_ok=True)
    if dest.parent.resolve()!=dest.parent: raise ValueError('Invalid directory')
    entry = dict(id=key,title=title,category=category,description=description,source=source,risk=risk+' — review and approval required',prerequisites=prerequisites,tags=tags,path=dest.relative_to(root).as_posix(),sha256=digest)
    catalog = root/'catalog.json'
    tmp = root/'catalog.json.pending'
    with tmp.open('x',encoding='utf-8') as f: json.dump({'scripts':lib.entries+[entry]},f,indent=2,ensure_ascii=False);f.write('\n')
    created = False
    try:
        with dest.open('xb') as f:
            created=True
            f.write(data)
        tmp.replace(catalog)
    except BaseException:
        if created: dest.unlink(missing_ok=True)
        tmp.unlink(missing_ok=True)
        raise
    return entry


def rebuild(root=ROOT, destination=None):
    root=Path(root).resolve(strict=True)
    target=Path(destination) if destination else root.parent/'SQL-Script-Library.html'
    page=Library(root).render()
    tmp=target.with_name(target.name+'.pending')
    with tmp.open('x',encoding='utf-8') as f: f.write(page)
    tmp.replace(target)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest='command',required=True)
    a=sub.add_parser('register');a.add_argument('file');a.add_argument('--id',required=True);a.add_argument('--title',required=True);a.add_argument('--category',required=True);a.add_argument('--description',required=True);a.add_argument('--source',required=True);a.add_argument('--risk',required=True,choices=['ASSESSMENT','COLLECTOR','CHANGE','CENTRAL DEPLOYMENT','UNREVIEWED']);a.add_argument('--prerequisites',required=True);a.add_argument('--tags',required=True);a.add_argument('--approved-for-library',action='store_true',required=True)
    sub.add_parser('rebuild')
    args=p.parse_args()
    if args.command=='register':
        register(ROOT,args.file,key=args.id,title=args.title,category=args.category,description=args.description,source=args.source,risk=args.risk,prerequisites=args.prerequisites,tags=args.tags.split(','))
        print('Registered. Run rebuild to refresh the HTML.')
    else:
        rebuild(); print('HTML rebuilt.')

if __name__=='__main__': main()
