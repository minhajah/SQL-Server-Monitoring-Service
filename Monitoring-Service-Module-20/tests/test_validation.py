import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location('validation_tool', Path(__file__).resolve().parents[1] / 'validation/validate.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

class ValidationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.folder = self.root / 'sql/collectors'
        self.folder.mkdir(parents=True)
        entries = {}
        for i in range(1,17):
            name = f'{i}.sql'
            data = b'SELECT 1;'
            (self.folder / name).write_bytes(data)
            entries[f'COL-{i:02d}'] = {'file': name, 'sha256': hashlib.sha256(data).hexdigest()}
        (self.folder / 'manifest.json').write_text(json.dumps({'collectors': entries}))
        self.settings = {'safety': {'monitoring_enabled': False, 'production_collection_enabled': False, 'pilot_mode_enabled': True, 'email_enabled': False}, 'maximum_concurrent_connections': 2, 'repository': {'driver':'ODBC Driver 17 for SQL Server','authentication':'WINDOWS'}}
        (self.root / 'config').mkdir()
        self.save()
    def save(self):
        (self.root / 'config/settings.example.json').write_text(json.dumps(self.settings))
    def test_valid(self):
        self.assertEqual(module.check_collectors(self.root), 16)
        module.check_safety(self.root)
    def test_modified(self):
        (self.folder / '1.sql').write_text('changed')
        with self.assertRaises(ValueError): module.check_collectors(self.root)
    def test_extra(self):
        (self.folder / 'extra.sql').touch()
        with self.assertRaises(ValueError): module.check_collectors(self.root)
    def test_enabled(self):
        self.settings['safety']['monitoring_enabled'] = True
        self.save()
        with self.assertRaises(ValueError): module.check_safety(self.root)
    def test_numeric_boolean(self):
        self.settings['safety']['email_enabled'] = 0
        self.save()
        with self.assertRaises(ValueError): module.check_safety(self.root)
    def test_connection_limit(self):
        self.settings['maximum_concurrent_connections'] = 5
        self.save()
        with self.assertRaises(ValueError): module.check_safety(self.root)
