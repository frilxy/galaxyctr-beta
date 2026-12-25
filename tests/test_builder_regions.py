import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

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
            with self.subTest(region=region), patch.object(builder, 'run_tool', return_value=info):
                self.assertIsNone(builder.disc_problem(self.image))
                self.assertEqual(builder.choose_disc(str(self.image)), (self.image, region))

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
