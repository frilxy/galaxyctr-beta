import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

TOOLS = Path(__file__).resolve().parents[1] / 'tools'
with patch.object(sys, 'path', [str(TOOLS / 'beta'), str(TOOLS / '3ds'), *sys.path]):
    import galaxyctr_builder as builder
    import convert_smg_files as converter


class BuilderRegionTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.image = self.root / 'disc.iso'
        self.image.touch()
        for name in ('say', 'log', 'end_progress'):
            replacement = patch.object(builder, name)
            replacement.start()
            self.addCleanup(replacement.stop)

    def test_gui_and_console_accept_both_discs(self):
        for region in ('RMGJ01', 'RMGE01'):
            info = f'Game ID: {region}\nDisc 1 Revision 0\nGame ID: PARTITION'
            with self.subTest(region=region), patch.object(builder, 'run_tool', return_value=info) as tool:
                self.assertIsNone(builder.disc_problem(self.image))
                self.assertEqual(builder.choose_disc(str(self.image)), self.image)
                tool.reset_mock()
                self.assertEqual(builder.choose_disc_version(str(self.image)), (self.image, region))
                tool.assert_called_once_with('nodtool', 'info', self.image)

    def test_unsupported_disc_or_revision_is_rejected(self):
        for region, revision in [('RMGP01', 0), ('RMGJ01', 1), ('RMGE01', 1)]:
            info = f'Game ID: {region}\nDisc 1 Revision {revision}'
            with self.subTest(info=info), patch.object(builder, 'run_tool', return_value=info):
                self.assertTrue(builder.disc_problem(self.image))

    def test_cached_extraction_cannot_cross_regions(self):
        (self.root / 'files/ObjectData').mkdir(parents=True)
        japanese = builder.GAME_VERSIONS_BY_ID['RMGJ01']
        with patch.object(builder, 'game_version_from_extraction', return_value=japanese):
            self.assertTrue(builder.extraction_ok(self.root, 'RMGJ01'))
            self.assertFalse(builder.extraction_ok(self.root, 'RMGE01'))

    def test_extraction_returns_path_and_rejects_wrong_disc(self):
        def extract(*args):
            folder = args[-1]
            (folder / 'files/ObjectData').mkdir(parents=True)
            (folder / 'sys').mkdir()
            (folder / 'sys/main.dol').touch()

        japanese = builder.GAME_VERSIONS_BY_ID['RMGJ01']
        with patch.object(builder, 'run_tool', side_effect=extract), patch.object(
            builder, 'game_version_from_extraction', return_value=japanese
        ):
            with self.assertRaises(builder.BuildError):
                builder.extract_disc(self.image, self.root, check_space=False, expected_game_id='RMGE01')
            self.assertFalse((self.root / 'disc').exists())
            path = builder.extract_disc(self.image, self.root, check_space=False, expected_game_id='RMGJ01')
            self.assertEqual(path, self.root / 'disc')
            with self.assertRaises(builder.BuildError):
                builder.extract_disc(self.image, self.root, check_space=False)

    def test_missing_unknown_or_unreadable_dol_never_replaces_kept_files(self):
        settings = Mock()
        settings.get.return_value = str(self.root)
        self.assertIsNone(builder.kept_folder(settings))
        dol = self.root / 'original/sys/main.dol'
        dol.parent.mkdir(parents=True)
        (self.root / 'original/files/ObjectData').mkdir(parents=True)
        self.assertIsNone(builder.kept_folder(settings))
        dol.write_bytes(b'unrecognized')
        self.assertIsNone(builder.kept_folder(settings))
        with patch.object(Path, 'read_bytes', side_effect=PermissionError('denied')):
            self.assertIsNone(builder.kept_folder(settings))
        new = self.root / 'fresh'
        with patch.object(builder, 'ask', side_effect=[str(self.root), str(new)]), patch.object(
            builder, 'problem'
        ) as problem, patch.object(builder, 'free_space', return_value=builder.KEEP_SPACE):
            self.assertEqual(builder.choose_keep_folder(settings, new, 'RMGJ01'), new)
            self.assertIn('main.dol', problem.call_args.args[0])
        self.assertEqual(dol.read_bytes(), b'unrecognized')

    def test_converted_marker_must_match_original(self):
        marker = self.root / 'game/port/GameVersion.txt'
        marker.parent.mkdir(parents=True)
        (self.root / 'original/files/ObjectData').mkdir(parents=True)
        (self.root / 'game/files_version.txt').touch()
        japanese = builder.GAME_VERSIONS_BY_ID['RMGJ01']
        with patch.object(builder, 'game_version_from_extraction', return_value=japanese):
            with self.assertRaises(builder.BuildError):
                builder.kept_version(self.root)
            for bad in (b'RMGE01', b'', b'\xff', b'RMGJ01\n'):
                marker.write_bytes(bad)
                with self.assertRaises(builder.BuildError):
                    builder.kept_version(self.root)
            marker.write_bytes(b'RMGJ01')
            self.assertEqual(builder.kept_version(self.root), japanese)

    def test_wrong_region_prompts_for_another_folder(self):
        (self.root / 'original/files/ObjectData').mkdir(parents=True)
        new = self.root / 'fresh'
        japanese = builder.GAME_VERSIONS_BY_ID['RMGJ01']
        with patch.object(builder, 'game_version_from_extraction', return_value=japanese), patch.object(
            builder, 'ask', side_effect=[str(self.root), str(new)]
        ), patch.object(builder, 'problem') as problem, patch.object(
            builder, 'free_space', return_value=builder.KEEP_SPACE
        ):
            self.assertEqual(builder.choose_keep_folder(Mock(), new, 'RMGE01'), new)
            self.assertIn('RMGJ01', problem.call_args.args[0])

    def test_legacy_usa_cache_without_marker(self):
        (self.root / 'original/files/ObjectData').mkdir(parents=True)
        (self.root / 'game').mkdir()
        (self.root / 'game/files_version.txt').touch()
        usa = builder.GAME_VERSIONS_BY_ID['RMGE01']
        with patch.object(builder, 'game_version_from_extraction', return_value=usa):
            self.assertEqual(builder.kept_version(self.root), usa)

    def test_converter_receives_region_on_new_build_and_update(self):
        for item in builder.SD_ITEMS:
            (self.root / item).touch()
        for region in ('RMGJ01', 'RMGE01'):
            for originals in (None, self.root / 'original'):
                args = []
                with self.subTest(region=region, originals=originals), patch.object(
                    converter, 'main', side_effect=lambda: args.extend(sys.argv)
                ):
                    builder.convert_files(self.root, originals, region)
                    self.assertEqual(args[args.index('--version') + 1], region)
                    self.assertEqual('--originals' in args, originals is not None)
