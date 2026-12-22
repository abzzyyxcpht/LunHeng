from __future__ import annotations

import unittest

from tools.record_v8_final_video import parse_ffmpeg_duration_seconds


class VideoHelperTests(unittest.TestCase):
    def test_parse_duration_from_ffmpeg_stderr(self):
        txt = 'Input #0, mov,mp4, from video.mp4:\n  Duration: 00:02:54.13, start: 0.000000, bitrate: 12000 kb/s'
        self.assertAlmostEqual(parse_ffmpeg_duration_seconds(txt), 174.13, places=2)
        with self.assertRaises(ValueError):
            parse_ffmpeg_duration_seconds('no duration line')


if __name__ == '__main__':
    unittest.main()
