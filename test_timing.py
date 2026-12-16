"""Deterministic progress and history checks without real devices or sleeps."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import timing


class TimingTests(unittest.TestCase):
    def test_preview_files_packs_and_calibration(self):
        def span(size=10**9, files=10, packs=1, mode='disk', factors=None):
            return timing.preview(size, files, packs, mode, factors or {})
        self.assertIsNone(span(0, 0, 0))
        self.assertGreater(span(0)['low'], 0)
        self.assertLess(span()['low'], span()['high'])
        for larger in (span(files=20000), span(packs=5), span(mode='original'),
                       span(factors={'write': 2})):
            self.assertGreater(larger['low'], span()['low'])
        self.assertFalse(span(mode='fast', factors={'read': 2})['calibrated'])
        self.assertTrue(span(factors={'write': 2})['calibrated'])

    def test_packs_and_passes_use_separate_speeds(self):
        size = 6 * 10**9
        t = timing.BackupTimer([(size, 10), (size, 10)], 'disk', {})
        t.begin('write', 1, size, 0)
        self.assertGreater(t.remaining(0), 290)
        t.advance(size // 2, 100)  # Half the assumed write speed.
        self.assertGreater(t.remaining(100), 375)
        t.advance(size + 2048, 200)
        self.assertGreater(t.remaining(200), 280)
        t.begin('read', 1, size, 201)
        t.advance(size, 250)
        self.assertTrue(230 < t.remaining(250) < 255)
        t.begin('write', 2, size, 251)
        self.assertTrue(230 < t.remaining(251) < 255)
        t.advance(size, 451)
        t.begin('read', 2, size, 452)
        self.assertTrue(45 < t.remaining(452) < 55)
        t.advance(size, 502)
        self.assertEqual(t.remaining(502), 1)
        t.finish_phase(503)
        self.assertEqual(t.samples['write'][1], 402)
        self.assertEqual(t.samples['read'][1], 101)

    def test_stall_resume_and_opaque_phone_hash(self):
        size = 8 * 10**9
        t = timing.BackupTimer([(size, 1)], 'original', {})
        t.begin('write', 1, size, 0)
        self.assertIsNone(t.remaining(13))
        t.advance(10**9, 15)
        self.assertGreater(t.remaining(15), 0)
        self.assertIsNone(t.remaining(30))
        t.begin('hash', 1, size, 130)
        t.advance(size, 212)
        self.assertGreater(t.remaining(212), 45)
        t.begin('phone', 1, 0, 213)
        self.assertEqual(t.remaining(213) - t.remaining(233), 20)
        self.assertIsNone(t.remaining(290))

    def test_profile_is_optional_private_and_scoped(self):
        with tempfile.TemporaryDirectory() as dirname:
            path = Path(dirname)/'timing.json'
            def load(device='demo-phone'):
                return timing.Profile(path, device, dirname)
            path.write_text('invalid')
            self.assertEqual(load().factors, {})
            profile = load()
            profile.learn({'write': (100, 150), 'read': (.1, 1)})
            self.assertNotIn('demo-phone', path.read_text())
            self.assertEqual(load().factors, {'write': 1.5})
            self.assertFalse(load('different').factors)
            with patch.object(Path, 'replace', side_effect=OSError):
                profile.learn({'write': (100, 180)})
            self.assertEqual(load().factors, {'write': 1.5})
            with patch('timing.os.stat') as stat:
                stat.return_value.st_dev = 99999999999
                self.assertFalse(load().factors)
