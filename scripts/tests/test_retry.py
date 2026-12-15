from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import trials
import stl_import


class RetryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.run = self.root / "base"
        (self.run / "output").mkdir(parents=True)
        self.log = self.run / "stderr.log"
        self.log.touch()
        (self.run / "stdout.log").touch()
        self.fail = (dict(status="process_failed",exit_code=3221225477),4)
        self.args = SimpleNamespace(run_dir=self.run,accepted_sha256="abc",plates="4")

    @patch("trials.time.sleep")
    def test_one_retry_with_unchanged_scope_and_no_more(self, _sleep):
        with patch("trials.run_slice",return_value=self.fail) as runner:
            state,code,folder = trials._checked_slice(self.args)
            self.assertEqual(runner.call_count,2)
            self.assertEqual(folder,self.run / "retry")
            self.assertEqual(code,4)
            self.assertEqual(runner.call_args.args[0].accepted_sha256,"abc")
            self.assertEqual(runner.call_args.args[0].plates,"4")

    def test_no_retry_on_timeout_warning_log_or_partial_output(self):
        for failed in [(dict(status="timeout_check_existing_process"),4),
                       (dict(status="process_failed",exit_code=1),4),(dict(status="needs_review"),3)]:
            with patch("trials.run_slice",return_value=failed) as runner:
                trials._checked_slice(self.args)
                runner.assert_called_once()
        self.log.write_bytes(b"warning")
        with patch("trials.run_slice",return_value=self.fail) as runner:
            trials._checked_slice(self.args)
            runner.assert_called_once()
        self.log.write_bytes(b"")
        (self.run / "output" / "result.json").touch()
        with patch("trials.run_slice",return_value=self.fail) as runner:
            trials._checked_slice(self.args)
            runner.assert_called_once()

    @patch("stl_import.time.sleep")
    def test_bootstrap_retry_does_not_loop(self,_sleep):
        part = self.root / "piece.stl"
        part.write_bytes(b"fixture")
        first = self.root / "boot"
        with patch("stl_import.subprocess.run",return_value=SimpleNamespace(returncode=3221225477)) as runner:
            with self.assertRaises(ValueError):
                stl_import.bootstrap("trusted.exe", [(part,"original")], {}, "plate", first, 1)
            self.assertEqual(runner.call_count,2)
        self.assertTrue((first/"first-exit.json").is_file())
        self.assertEqual((first/"retry"/"in"/"part_001.stl").read_bytes(),part.read_bytes())
