"""Running map.py with command-line arguments."""
import contextlib
import io
import runpy
from unittest import mock

import map as cli
from atlas.kinds import KINDS_FILE
from atlas.markers import MARKER_FILE
from tests.helpers import MARKER, ROOT, TempDirCase, dataset, markers_doc, page_config


class CliTest(TempDirCase):
    def setUp(self):
        super().setUp()
        self.put('01.json', dataset())

    def run_cli(self, *args, entry=cli.main):
        output = io.StringIO()
        with mock.patch('sys.argv', ['map.py', '--data', str(self.tmp), *args]), contextlib.redirect_stdout(output):
            entry()
        return output.getvalue()

    def test_default_data_folder(self):
        with mock.patch('sys.argv', ['map.py']):
            self.assertEqual(cli.parse_args().data, ROOT / 'data')

    def test_check(self):
        self.assertEqual(self.run_cli('--check'), 'OK: 1 dataset(s), 1 island(s).\n')

    def test_export(self):
        self.put(MARKER_FILE, markers_doc(MARKER))
        self.put(KINDS_FILE, {'schema_version': 1, 'kinds': {'custom_1': ['Amber', '🟡']}})
        target = self.tmp / 'out.html'
        self.assertEqual(self.run_cli('--export', str(target)).strip(), str(target.resolve()))
        config = page_config(target.read_text(encoding='utf-8'))
        self.assertEqual((config['live'], config['markers']), (False, [MARKER]))
        self.assertEqual(config['customKinds'], {'custom_1': ['Amber', '🟡']})

    def test_serve_arguments(self):
        with mock.patch.object(cli, 'serve') as serve_mock:
            self.run_cli('--port', '8765', '--no-browser')
            serve_mock.assert_called_once_with(self.tmp, 8765, open_browser=False)
            self.run_cli()
            serve_mock.assert_called_with(self.tmp, 0, open_browser=True)

    def test_bad_data_exits_with_message(self):
        for name, content in (('02.json', '{broken'), (MARKER_FILE, '[]'), (KINDS_FILE, '[]')):
            self.put(name, content)
            with self.assertRaisesRegex(SystemExit, 'Data error: '):
                self.run_cli('--check')
            (self.tmp / name).unlink()

    def test_check_and_export_need_an_existing_folder(self):
        missing = self.tmp / 'typo'
        for mode in (['--check'], ['--export', str(self.tmp / 'out.html')]):
            with mock.patch('sys.argv', ['map.py', '--data', str(missing), *mode]), \
                    self.assertRaisesRegex(SystemExit, 'Data error: no such folder'):
                cli.main()
        self.assertFalse(missing.exists() or (self.tmp / 'out.html').exists())

    def test_script_entry_point(self):
        def run_as_script():
            runpy.run_path(str(ROOT / 'map.py'), run_name='__main__')

        self.assertIn('OK: 1 dataset(s)', self.run_cli('--check', entry=run_as_script))
