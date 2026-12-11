import tempfile
import unittest
from pathlib import Path

from prototype.desktop_settings_store import (
    archive_settings,
    delete_entry,
    import_settings,
    list_entries,
    load_settings,
    save_entry,
    save_settings,
)


class DesktopPreferencesTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)

    def test_independent_partial_updates_and_model_validation(self):
        save_settings(self.base, {'theme': 'dark'})
        save_settings(self.base, {'font_size': 13})
        self.assertEqual(load_settings(self.base)['theme'], 'dark')
        self.assertEqual(load_settings(self.base)['font_size'], 13)
        with self.assertRaises(ValueError):
            save_settings(self.base, {'model_config': {'api_key': 'sample'}})
        with self.assertRaises(ValueError):
            save_settings(self.base, {'font_size': 1})
        self.assertEqual(load_settings(self.base)['font_size'], 13)

    def test_registry_and_restore_are_atomic(self):
        ident = save_entry(self.base, 'memory', '写作', '先给摘要')
        save_entry(self.base, 'memory', '写作偏好', '先给结论', ident)
        self.assertEqual(len(list_entries(self.base, 'memory')), 1)
        archive = archive_settings(self.base)
        dest = self.base / '恢复'
        import_settings(dest, archive)
        self.assertEqual(list_entries(dest, 'memory')[0]['value'], '先给结论')
        archive['entries'].append({'id': 'bad', 'kind': 'plugin', 'name': '无效', 'value': ''})
        with self.assertRaises(ValueError):
            import_settings(dest, archive)
        self.assertEqual(len(list_entries(dest, 'memory')), 1)
        self.assertTrue(delete_entry(dest, 'memory', ident))
