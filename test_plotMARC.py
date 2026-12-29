import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from pymarc import Field, Record

import plotMARC


def write_record(path, year):
    record = Record()
    record.add_field(Field(tag='001', data=str(year)))
    record.add_field(Field(tag='008', data=f'230101s{year}' + ' ' * 29))
    lccn = Field(tag='010', indicators=[' ', ' '])
    lccn.add_subfield('a', '12345678')
    record.add_field(lccn)
    path.write_bytes(record.as_marc())


class TestInputSelection(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(folder.name)
        write_record(Path('old.mrc'), 1965)
        write_record(Path('new.mrc'), 2021)

    def run_cli(self, *args):
        with patch.object(plotMARC, 'plot') as plot, redirect_stdout(StringIO()):
            plotMARC.main(args)
        return {call.args[0]: (sum(call.args[1]), dict(call.args[2])) for call in plot.call_args_list}

    def test_single_path_skips_other_files(self):
        Path('sub').mkdir()
        write_record(Path('sub/one book.mrc'), 1984)
        reports = self.run_cli('sub/one book.mrc')
        self.assertEqual(reports, {'one book': (1, {0: 0, 1400: 0, 1980: 1})})
        self.assertEqual(list(self.run_cli('old.mrc', '--title', 'Custom')), ['Custom'])

    def test_directory_default_and_per_file_totals(self):
        combined = (2, {0: 0, 1400: 0, 1960: 1, 2020: 1})
        self.assertEqual(self.run_cli(), {Path.cwd().name.title(): combined})
        with patch.object(plotMARC, 'MARCReader', wraps=plotMARC.MARCReader) as reader:
            reports = self.run_cli('--per-file', '--title', 'Books')
        self.assertEqual(reader.call_count, 2)
        self.assertEqual(reports['Books - old'], (1, {0: 0, 1400: 0, 1960: 1}))
        self.assertEqual(reports['Books - new'], (1, {0: 0, 1400: 0, 2020: 1}))
        self.assertEqual(reports['Books'], combined)

    def test_invalid_inputs_are_cli_errors(self):
        for args in [('missing.mrc',), ('old.mrc', '--import', 'data.tsv'), ('old.mrc', '--per-file')]:
            with self.subTest(args=args), redirect_stderr(StringIO()):
                with self.assertRaises(SystemExit) as error:
                    self.run_cli(*args)
                self.assertEqual(error.exception.code, 2)

    def test_file_without_identifiers_still_produces_a_plot(self):
        record = Record()
        record.add_field(Field(tag='001', data='42'), Field(tag='008', data='230101s1975' + ' ' * 29))
        Path('no-ids.mrc').write_bytes(record.as_marc())
        with redirect_stdout(StringIO()):
            plotMARC.main(['no-ids.mrc'])
        self.assertTrue(Path('no-ids.png').is_file())
