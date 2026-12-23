import runpy
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
set_version = runpy.run_path(str(ROOT / 'packaging/set_release_version.py'))['set_version']


class ReleaseVersionTests(unittest.TestCase):
    def test_mismatched_versions(self):
        info = (ROOT / 'packaging/version_info.txt').read_text('utf-8')
        with (
            patch.object(Path, 'read_text', side_effect=["__version__ = '1.0.2'", info]),
            patch.object(Path, 'write_text') as write,
        ):
            set_version(ROOT, 'v2.3.4')
        resource = write.call_args_list[0].args[0]
        for field in ('filevers', 'prodvers'):
            self.assertIn(f'{field}=(2, 3, 4, 0)', resource)
        for field in ('FileVersion', 'ProductVersion'):
            self.assertIn(f"StringStruct('{field}', '2.3.4.0')", resource)
        self.assertEqual(write.call_args.args[0], "__version__ = '2.3.4'")
