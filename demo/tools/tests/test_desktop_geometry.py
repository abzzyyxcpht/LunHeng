import unittest

from prototype.desktop_app import Desktop
from prototype.desktop_settings_store import DEFAULTS, clean_values


class FakeRoot:
    def __init__(self, width=1920, height=1080):
        self.width, self.height = width, height

    def winfo_screenwidth(self):
        return self.width

    def winfo_screenheight(self):
        return self.height


class GeometryTests(unittest.TestCase):
    def test_default_preference_exists_and_is_a_string(self):
        self.assertIsInstance(DEFAULTS['window_geometry'], str)
        self.assertEqual(clean_values({'window_geometry': ''})['window_geometry'], '')

    def test_valid_geometry_is_kept(self):
        self.assertEqual(Desktop.saved_geometry(object(), FakeRoot(), '1160x770+100+80'),
                         '1160x770+100+80')

    def test_offscreen_and_malformed_values_are_rejected_or_clamped(self):
        self.assertEqual(Desktop.saved_geometry(object(), FakeRoot(), 'not-a-rect'), '')
        self.assertEqual(Desktop.saved_geometry(object(), FakeRoot(), '5000x4000+99999+99999'),
                         '1880x1000+32+40')
        self.assertEqual(Desktop.saved_geometry(object(), FakeRoot(1366, 768), '1160x770+900+600'),
                         '1160x688+198+40')

    def test_untrusted_types_do_not_raise(self):
        for value in (None, 12, [], {}):
            self.assertEqual(Desktop.saved_geometry(object(), FakeRoot(), value), '')


if __name__ == '__main__':
    unittest.main()
