import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from logrot import main


class QuietCliTest(unittest.TestCase):
    def test_quiet_rotation_prints_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            active = Path(tmp) / 'access.log'
            active.write_text('fresh')
            output = io.StringIO()
            with redirect_stdout(output):
                code = main(['--dir', tmp, '--max-bytes', '1', '--keep', '2', '--quiet'])
            self.assertEqual(code, 0)
            self.assertEqual(output.getvalue(), '')
            self.assertEqual(active.read_text(), '')
