"""Automatic tests for the command line."""
import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from fitcompare import cli
from support import make_run


class CliTest(unittest.TestCase):
    def call(self, argv, runs):
        output = io.StringIO()
        with mock.patch.object(cli, "load_run", side_effect=runs):
            with contextlib.redirect_stdout(output):
                code = cli.main(argv)
        return code, output.getvalue()

    def test_one_file_is_a_usage_error(self):
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as raised:
                cli.main(["one.fit"])

        self.assertEqual(raised.exception.code, 2)

    def test_two_runs_write_both_reports(self):
        runs = [make_run("one", "2025-02-01"), make_run("two", "2025-03-02")]
        with tempfile.TemporaryDirectory() as folder:
            report = Path(folder) / "report"

            code, output = self.call(
                ["one.fit", "two.fit", "--html", str(report), "--markdown", str(report)],
                runs,
            )

            self.assertEqual(code, 0)
            self.assertTrue(report.with_suffix(".html").is_file())
            self.assertTrue(report.with_suffix(".md").is_file())
            self.assertIn("median", output)

    def test_a_different_course_returns_one_and_writes_no_report(self):
        runs = [make_run("one", "2025-02-01"), make_run("two", "2025-03-02", 0.002)]
        with tempfile.TemporaryDirectory() as folder:
            report = Path(folder) / "report.html"

            with contextlib.redirect_stderr(io.StringIO()):
                code, _ = self.call(
                    ["one.fit", "two.fit", "--html", str(report)], runs
                )

            self.assertEqual(code, 1)
            self.assertFalse(report.exists())

    def test_no_output_flag_prints_the_markdown_report(self):
        runs = [make_run("one", "2025-02-01"), make_run("two", "2025-03-02")]

        code, output = self.call(["one.fit", "two.fit"], runs)

        self.assertEqual(code, 0)
        self.assertIn("## Comparison", output)


if __name__ == "__main__":
    unittest.main()
