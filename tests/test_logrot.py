import gzip
import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from logrot import DEFAULT_KEEP, RotationConfig, archive_path, build_parser, existing_archives, main, rotate


class ConfigTest(unittest.TestCase):
    def test_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = RotationConfig(Path(tmp))
        self.assertEqual(config.max_bytes, 10 * 1024 * 1024)
        self.assertEqual(config.keep, DEFAULT_KEEP)

    def test_rejects_zero_max_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                RotationConfig(Path(tmp), max_bytes=0)

    def test_rejects_negative_keep(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                RotationConfig(Path(tmp), keep=-1)


class ArchiveTest(unittest.TestCase):
    def test_archive_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = RotationConfig(Path(tmp), keep=3)
            self.assertEqual(archive_path(config, 2), Path(tmp) / 'access.log.2.gz')

    def test_existing_archives_are_sorted(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'access.log.2.gz').write_bytes(b'')
            (root / 'access.log.1.gz').write_bytes(b'')
            (root / 'access.log.notes.gz').write_bytes(b'')
            config = RotationConfig(root)
            self.assertEqual([p.name for p in existing_archives(config)], ['access.log.1.gz', 'access.log.2.gz'])


class RotateTest(unittest.TestCase):
    def test_missing_log_is_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = rotate(RotationConfig(Path(tmp)))
        self.assertFalse(result.rotated)
        self.assertEqual(result.reason, 'active log is missing')

    def test_small_log_is_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            active = Path(tmp) / 'access.log'
            active.write_text('small')
            result = rotate(RotationConfig(Path(tmp), max_bytes=100))
        self.assertFalse(result.rotated)
        self.assertEqual(result.reason, 'active log is below threshold')

    def test_rotation_gzips_and_truncates(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            active = root / 'access.log'
            active.write_text('line one\nline two\n')
            result = rotate(RotationConfig(root, max_bytes=4, keep=2))
            self.assertTrue(result.rotated)
            self.assertEqual(active.read_text(), '')
            with gzip.open(root / 'access.log.1.gz', 'rt') as handle:
                self.assertEqual(handle.read(), 'line one\nline two\n')

    def test_rotation_shifts_archives(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            old_one = b'old one'
            old_two = b'old two'
            (root / 'access.log.1.gz').write_bytes(old_one)
            (root / 'access.log.2.gz').write_bytes(old_two)
            (root / 'access.log').write_text('fresh')
            result = rotate(RotationConfig(root, max_bytes=1, keep=3))
            self.assertTrue(result.rotated)
            self.assertEqual([p.name for p in result.removed], [])
            with gzip.open(root / 'access.log.1.gz', 'rt') as handle:
                self.assertEqual(handle.read(), 'fresh')
            self.assertEqual((root / 'access.log.2.gz').read_bytes(), old_one)
            self.assertEqual((root / 'access.log.3.gz').read_bytes(), old_two)

    def test_rotation_prunes_old_archives(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'access.log.1.gz').write_bytes(b'one')
            (root / 'access.log.2.gz').write_bytes(b'two')
            (root / 'access.log').write_text('fresh')
            result = rotate(RotationConfig(root, max_bytes=1, keep=2))
            self.assertTrue(result.rotated)
            self.assertEqual([p.name for p in result.removed], ['access.log.2.gz'])
            self.assertFalse((root / 'access.log.3.gz').exists())

    def test_keep_zero_truncates_without_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            active = root / 'access.log'
            active.write_text('fresh')
            result = rotate(RotationConfig(root, max_bytes=1, keep=0))
            self.assertTrue(result.rotated)
            self.assertIsNone(result.archive)
            self.assertEqual(active.read_text(), '')
            self.assertFalse((root / 'access.log.1.gz').exists())


class CliTest(unittest.TestCase):
    def test_parser_defaults(self):
        parser = build_parser()
        args = parser.parse_args(['--dir', '/tmp'])
        self.assertEqual(args.max_bytes, 10 * 1024 * 1024)
        self.assertEqual(args.keep, DEFAULT_KEEP)

    def test_missing_directory_returns_two(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / 'missing'
            output = io.StringIO()
            with redirect_stdout(output):
                code = main(['--dir', str(missing)])
            self.assertEqual(code, 2)
            self.assertIn('not a directory', output.getvalue())

    def test_below_threshold_returns_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / 'access.log').write_text('tiny')
            code = main(['--dir', tmp, '--max-bytes', '100', '--quiet'])
        self.assertEqual(code, 0)
