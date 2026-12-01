import unittest
import tempfile
from pathlib import Path
import json
import hashlib
from script_library.library import Library, ROOT

class LibraryTests(unittest.TestCase):
    def test_verified(self): self.assertGreaterEqual(Library().verify(),44)
    def test_search(self): self.assertTrue(Library().search('cpu'))
    def test_category(self): self.assertGreaterEqual(len(Library().search(category='30-Centralized-Monitoring')),12)
    def test_unknown(self): self.assertEqual(Library().search('zzzznotfound'),[])
    def test_export(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'out.sql'; lib=Library(); lib.export('OPT-26-03',p)
            self.assertEqual(p.read_bytes(),lib.read('OPT-26-03'))
            with self.assertRaises(FileExistsError): lib.export('OPT-26-03',p)
            with self.assertRaises(ValueError): lib.export('OPT-26-03',Path(t)/'out.exe')
    def test_html(self):
        page=Library().render();self.assertEqual(page.count('<article '),len(Library().entries)); self.assertIn('no SQL execution',page)
    def test_tamper_and_escape(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t); entry=dict(Library().entries[0]); entry['path']='a.sql'; data=b'<script>alert(1)</script>';entry['sha256']=hashlib.sha256(data).hexdigest(); (p/'a.sql').write_bytes(data);(p/'catalog.json').write_text(json.dumps({'scripts':[entry]}));lib=Library(p)
            self.assertIn('&lt;script&gt;alert(1)&lt;/script&gt;',lib.render()); (p/'a.sql').write_bytes(b'changed')
            with self.assertRaises(ValueError):lib.read(entry['id'])
    def test_traversal(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);entry=dict(Library().entries[0]);entry['path']='../a.sql';(p/'catalog.json').write_text(json.dumps({'scripts':[entry]}))
            with self.assertRaises(ValueError):Library(p)

class TagAndRegistrationTests(unittest.TestCase):
    def test_tags(self):
        lib=Library();self.assertTrue(lib.search('high cpu',tag='cpu')); self.assertTrue(lib.search('always on'));self.assertEqual(lib.search(tag='not-existing'),[])
    def test_filters(self):
        self.assertGreaterEqual(len(Library().search(risk='CENTRAL DEPLOYMENT')),12)
    def test_register(self):
        from script_library.add import register,rebuild
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)/'library';root.mkdir();(root/'catalog.json').write_text('{"scripts":[]}'); src=Path(t)/'new.sql';src.write_bytes(b'SELECT 1;')
            kw=dict(key='TEST-001',title='New query',category='Queries',description='Test',source='Example',risk='UNREVIEWED',prerequisites='Review first',tags=['query-performance','cpu'])
            register(root,src,**kw);lib=Library(root);self.assertEqual(lib.verify(),1);self.assertEqual(len(lib.search('query performance')),1)
            with self.assertRaises(ValueError):register(root,src,**kw)
            rebuild(root);self.assertIn('TEST-001',(root.parent/'SQL-Script-Library.html').read_text())
    def test_ui(self):
        page=Library().render();self.assertIn('id="tag"',page);self.assertIn('id="risk"',page);self.assertIn('Copy SQL',page)
