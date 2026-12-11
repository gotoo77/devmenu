import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from devmenu.hub.services import ControlError, Result
from devmenu.hub.vid2txt_identity import BINARY, observe


class IdentityTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        mock_home = patch.object(Path, "home", return_value=home)
        mock_home.start()
        self.addCleanup(mock_home.stop)
        self.root = home / "dev/gotoo_vid2txt"
        (self.root / ".git").mkdir(parents=True)
        self.git = Result(0, "# branch.oid " + "a" * 40 + "\n# branch.head main\n")
        self.cwd = self.root

    def run_probe(self, argv, cwd, timeout):
        self.assertLessEqual(timeout, 3)
        if argv[0] == "/usr/bin/systemctl":
            return Result(0, f"LoadState=loaded\nMainPID=0\nWorkingDirectory={self.cwd}\n")
        self.assertEqual(cwd, self.root)
        self.assertIn("--no-optional-locks", argv)
        self.assertIn("status", argv)
        return self.git

    def test_local_tracking_is_not_deployed_identity(self):
        self.git = Result(
            0, self.git.output + "# branch.upstream origin/main\n# branch.ab +2 -10\n? private\n"
        )
        data = observe(self.run_probe)
        self.assertEqual(data["source"]["behind"], 10)
        self.assertEqual(data["source"]["ahead"], 2)
        self.assertTrue(data["source"]["dirty"])
        self.assertNotIn("private", str(data))
        self.assertIsNone(data["build"]["commit"])
        self.assertIsNone(data["process"]["pid"])

    def test_no_upstream_or_detached(self):
        self.assertNotIn("behind", observe(self.run_probe)["source"])
        self.git = Result(0, self.git.output.replace("main", "(detached)"))
        source = observe(self.run_probe)["source"]
        self.assertTrue(source["detached"])
        self.assertNotIn("behind", source)

    def test_untrusted_root_and_truncation(self):
        self.cwd = self.root.parent / "gotoo_vid2txt-diar"
        self.assertIsNone(observe(self.run_probe)["source"])
        self.cwd = self.root
        self.git = Result(0, self.git.output, truncated=True)
        self.assertNotIn("dirty", observe(self.run_probe)["source"])

    def test_failure_is_unknown(self):
        def fail(*args):
            raise ControlError("private")

        data = observe(fail)
        self.assertIsNone(data["source"])
        self.assertNotIn("private", str(data))

    @unittest.skipUnless(Path("/proc/self/exe").exists(), "Linux procfs")
    def test_replaced_binary(self):
        binary = self.root / "target/release" / BINARY
        binary.parent.mkdir(parents=True)
        binary.touch()

        def run(argv, cwd, timeout):
            result = self.run_probe(argv, cwd, timeout)
            return Result(0, result.output.replace("MainPID=0", f"MainPID={os.getpid()}"))

        process = observe(run)["process"]
        self.assertEqual(process["pid"], os.getpid())
        self.assertIs(process["same_file_as_candidate"], False)
        self.assertIsNone(process["identity"])
