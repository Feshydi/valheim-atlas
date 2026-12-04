"""Running map.py with command-line arguments."""
import contextlib
import io
import re
import runpy
from unittest import mock

import map as cli
from atlas.i18n import words
from tests.helpers import AMBER, ROOT, TempDirCase, dataset, kinds_doc, page_config, tree


class CliTest(TempDirCase):
    def setUp(self):
        super().setUp()
        self.root = self.tmp / 'worlds'
        self.put('worlds/North/01.json', dataset())
        (self.root / 'South').mkdir()

    def run_cli(self, *args, entry=cli.main):
        output = io.StringIO()
        with mock.patch('sys.argv', ['map.py', '--data', str(self.root), *args]), contextlib.redirect_stdout(output):
            entry()
        return output.getvalue()

    def test_worlds_are_kept_in_the_user_folder(self):
        with mock.patch.dict('os.environ', {'APPDATA': str(self.tmp / 'roaming')}), mock.patch('sys.argv', ['map.py']):
            args = cli.parse_args()
        self.assertEqual((args.data, args.app, args.world), (self.tmp / 'roaming' / 'ValheimAtlas' / 'worlds', False, None))
        with mock.patch.dict('os.environ', {'APPDATA': ''}):
            self.assertEqual(cli.app_dir('APPDATA'), cli.Path.home() / '.local' / 'share' / 'ValheimAtlas')

    def test_check_every_world_or_the_one_named(self):
        before = tree(self.tmp)
        self.assertEqual(self.run_cli('--check'), 'North: OK, 1 dataset(s), 1 island(s).\nSouth: OK, 0 dataset(s), 0 island(s).\n')
        self.assertEqual(self.run_cli('--check', '--world', 'South'), 'South: OK, 0 dataset(s), 0 island(s).\n')
        with self.assertRaisesRegex(SystemExit, '^Data error: No such world: Gone$'):
            self.run_cli('--check', '--world', 'Gone')
        with self.assertRaisesRegex(SystemExit, '^Data error: '):
            self.run_cli('--check', '--world', '../worlds/North')
        self.assertEqual((tree(self.tmp), sorted(p.name for p in self.root.iterdir())), (before, ['North', 'South']))

    def test_bad_data_exits_naming_the_world_and_the_file(self):
        for name, content in (('02.json', '{broken'), ('02.json', dataset()), ('markers.json', '[]'), ('kinds.json', '[]')):
            self.put(f'worlds/South/{name}', content)
            if name == '02.json' and content != '{broken':
                self.put('worlds/South/01.json', dataset())
            for args in (['--check'], ['--check', '--world', 'South'], ['--export', str(self.tmp / 'out.html'), '--world', 'South']):
                with self.assertRaisesRegex(SystemExit, f'^Data error: (South: )?{name}: ', msg=(name, args)):
                    self.run_cli(*args)
            self.assertEqual(self.run_cli('--check', '--world', 'North'), 'North: OK, 1 dataset(s), 1 island(s).\n')
            for file in (self.root / 'South').iterdir():
                file.unlink()
        self.assertFalse((self.tmp / 'out.html').exists())

    def test_export_is_a_page_that_stands_alone(self):
        self.put('worlds/South/01.json', dataset(id='south'))
        self.put('worlds/South/kinds.json', kinds_doc())
        target = self.tmp / 'out.html'
        self.assertEqual(self.run_cli('--export', str(target), '--world', 'south').strip(), str(target.resolve()))
        config = page_config(target.read_text(encoding='utf-8'))
        shown = config['scene']
        self.assertEqual((config['live'], shown['world'], shown['customKinds'], shown['areas'], shown['count']),
                         (False, 'South', AMBER, [], 1))
        self.assertIn('<g data-dataset="south"', shown['land'])
        self.assertIn('data-marker="h"', shown['pins'])  # the markers are drawn, only the datasets are left out
        with self.assertRaisesRegex(SystemExit, '^Data error: No such world: Gone$'):
            self.run_cli('--export', str(self.tmp / 'gone.html'), '--world', 'Gone')
        self.assertFalse((self.tmp / 'gone.html').exists())

    def test_export_without_a_name_takes_the_world_shown_last(self):
        target = self.tmp / 'out.html'
        self.run_cli('--export', str(target))
        self.assertEqual(page_config(target.read_text(encoding='utf-8'))['scene']['world'], 'North')
        self.put('worlds/.settings.json', {'world': 'South'})
        self.run_cli('--export', str(target))
        self.assertEqual(page_config(target.read_text(encoding='utf-8'))['scene']['world'], 'South')

    def test_export_speaks_the_language_asked_for_else_the_one_chosen_in_the_atlas(self):
        target = self.tmp / 'out.html'

        def exported(*args):
            self.run_cli('--export', str(target), *args)
            page = target.read_text(encoding='utf-8')
            config = page_config(page)
            self.assertIn(f'<html lang="{config["language"]}" data-theme="light" style="--ui: 1">', page)
            self.assertIn(f'<span>{words(config["language"])["biome.meadows"]}</span>', config['scene']['legend'])
            self.assertEqual(config['texts'], words(config['language']))
            return config['language']

        self.assertEqual([exported(), exported('--language', 'ru'), exported('--language', 'en')], ['en', 'ru', 'en'])
        self.put('worlds/.settings.json', {'language': 'ru'})
        self.assertEqual([exported(), exported('--language', 'en')], ['ru', 'en'])
        for damaged in ({'language': 'xx'}, {'language': 5}, {'language': ['ru']}, {'language': {'ru': 1}}, '{broken'):
            self.put('worlds/.settings.json', damaged)
            self.assertEqual(exported(), 'en', damaged)
        errors = io.StringIO()
        with contextlib.redirect_stderr(errors), self.assertRaises(SystemExit) as caught:
            self.run_cli('--export', str(self.tmp / 'other.html'), '--language', 'xx')
        self.assertEqual(caught.exception.code, 2)
        self.assertIn("invalid choice: 'xx'", errors.getvalue())
        self.assertFalse((self.tmp / 'other.html').exists())

    def test_serve_arguments(self):
        with mock.patch.object(cli, 'serve') as serve_mock:
            self.run_cli()
            serve_mock.assert_called_once_with(self.root, 0, open_browser=True, window=None, world=None)
            self.run_cli('--port', '8765', '--no-browser', '--world', 'South')
            serve_mock.assert_called_with(self.root, 8765, open_browser=False, window=None, world='South')

    def test_app_is_a_window(self):
        self.put('worlds/North/02.json', '{broken')  # the window shows data errors itself: nothing is checked first
        with mock.patch.object(cli, 'serve') as serve_mock:
            self.run_cli('--app')
        serve_mock.assert_called_once_with(self.root, 0, open_browser=True, window=cli.show_window, world=None)

    def test_window_is_drawn_by_the_web_view(self):
        webview, local = mock.Mock(), {'LOCALAPPDATA': str(self.tmp / 'local')}
        with mock.patch.dict('sys.modules', {'webview': webview}), mock.patch.dict('os.environ', local):
            cli.show_window('http://127.0.0.1:1/')
        self.assertEqual(webview.create_window.call_args[0], (cli.TITLE, 'http://127.0.0.1:1/'))
        webview.start.assert_called_once_with(storage_path=str(self.tmp / 'local' / 'ValheimAtlas' / 'window'),
                                              icon=str(cli.WEB / 'icon.ico'))
        self.assertTrue((cli.WEB / 'icon.ico').samefile(ROOT / 'atlas' / 'web' / 'icon.ico'))
        with mock.patch.dict('sys.modules', {'webview': None}), self.assertRaisesRegex(SystemExit, 'pip install pywebview'):
            cli.show_window('http://127.0.0.1:1/')

    def test_built_app_opens_its_window(self):
        with mock.patch.object(cli, 'FROZEN', True), mock.patch('sys.argv', ['atlas']), \
                mock.patch.dict('os.environ', {'APPDATA': str(self.tmp / 'roaming')}):
            self.assertTrue(cli.parse_args().app)

    def test_check_and_export_need_an_existing_folder(self):
        missing = self.tmp / 'typo'
        for mode in (['--check'], ['--check', '--world', 'North'], ['--export', str(self.tmp / 'out.html')]):
            with mock.patch('sys.argv', ['map.py', '--data', str(missing), *mode]), \
                    self.assertRaisesRegex(SystemExit, 'Data error: no such folder'):
                cli.main()
        self.assertFalse(missing.exists() or (self.tmp / 'out.html').exists())

    def test_check_and_export_need_a_world_and_make_none(self):
        empty = self.tmp / 'empty'
        (empty / '.deleted' / 'Old').mkdir(parents=True)
        for mode in (['--check'], ['--export', str(self.tmp / 'out.html')]):
            with mock.patch('sys.argv', ['map.py', '--data', str(empty), *mode]), \
                    self.assertRaisesRegex(SystemExit, f'^Data error: no worlds in {re.escape(str(empty))}$'):
                cli.main()
        self.assertEqual([p.name for p in empty.iterdir()], ['.deleted'])
        self.assertFalse((self.tmp / 'out.html').exists())

    def test_a_world_that_does_not_exist_is_said_so_in_every_mode(self):
        before = tree(self.tmp)
        with mock.patch.object(cli, 'serve') as serve_mock:
            for mode in ([], ['--app'], ['--no-browser'], ['--check'], ['--export', str(self.tmp / 'out.html')]):
                with self.assertRaisesRegex(SystemExit, '^Data error: No such world: Gone$', msg=mode):
                    self.run_cli('--world', 'Gone', *mode)
            serve_mock.assert_not_called()
        self.assertEqual(tree(self.tmp), before)

    def test_check_names_folders_that_cannot_be_worlds(self):
        for name in ('not a world!', 'a,b', '.hidden', '.deleted'):
            (self.root / name).mkdir()
        self.put('worlds/notes.txt', 'x')
        with self.assertRaisesRegex(SystemExit, '^Data error: not a world name, so not a world: a,b, not a world!$'):
            self.run_cli('--check')
        (self.root / 'not a world!').rmdir()
        (self.root / 'a,b').rmdir()
        self.assertIn('North: OK', self.run_cli('--check'))

    def test_check_and_export_cannot_be_asked_together(self):
        errors = io.StringIO()
        with contextlib.redirect_stderr(errors), self.assertRaises(SystemExit) as caught:
            self.run_cli('--check', '--export', str(self.tmp / 'out.html'))
        self.assertEqual(caught.exception.code, 2)
        self.assertIn('not allowed with argument', errors.getvalue())
        self.assertFalse((self.tmp / 'out.html').exists())

    def test_script_entry_point(self):
        def run_as_script():
            runpy.run_path(str(ROOT / 'map.py'), run_name='__main__')

        self.assertIn('North: OK, 1 dataset(s)', self.run_cli('--check', entry=run_as_script))
