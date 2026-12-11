"""Lifecycle tests for Hub observation clients."""

import http.client
import json
import os
import select
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, closing
from pathlib import Path
from unittest.mock import patch


@unittest.skipUnless(
    sys.platform == "linux" and hasattr(os, "pidfd_open"), "Linux pidfd lifecycle probe"
)
class HubReadShutdownTests(unittest.TestCase):
    def test_sigint_reaps_status_and_logs_clients(self):
        with tempfile.TemporaryDirectory() as directory:
            self.check_read_clients(Path(directory), shutdown=True)

    def test_timeout_reaps_status_helper_without_shutting_down_hub(self):
        with tempfile.TemporaryDirectory() as directory:
            self.check_read_clients(Path(directory), shutdown=False)

    def check_read_clients(self, directory, *, shutdown):
        import devmenu

        release = directory / "release"
        uv = directory / "fake-uv"
        uv.write_text(
            f"#!{sys.executable}\n"
            "import os, sys, time\n"
            "from pathlib import Path\n"
            "directory = Path.cwd()\n"
            "action = 'logs' if 'logs' in sys.argv[1:] else 'status'\n"
            # For status, the leader exits while a helper keeps the pipe open.
            "if action == 'status':\n"
            "    leader = os.getpid()\n"
            "    if os.fork():\n"
            "        sys.exit(0)\n"
            "    (directory / 'leader').write_text(str(leader), encoding='ascii')\n"
            "if action == 'logs':\n"
            "    os.close(1)\n"
            "    os.close(2)\n"
            "marker = directory / (action + '.tmp')\n"
            "marker.write_text(str(os.getpid()), encoding='ascii')\n"
            "marker.replace(directory / action)\n"
            "deadline = time.monotonic() + 15\n"
            "while not (directory / 'release').exists() and time.monotonic() < deadline:\n"
            "    time.sleep(0.01)\n",
            encoding="utf-8",
        )
        uv.chmod(0o700)
        service = {
            "id": "transcript",
            "backend": "yt-transcript",
            "url": "http://127.0.0.1:5001",
            "name": "Transcript",
            "description": "Fixture",
            "category": "Test",
            "icon": "T",
            "cwd": str(directory),
            "uv": str(uv),
            "data_dir": str(directory),
        }
        (directory / "services.json").write_text(
            json.dumps({"schema_version": 1, "services": [service]}), encoding="utf-8"
        )
        program = (
            "import sys\nfrom pathlib import Path\n"
            "from devmenu.hub.config import Store\n"
            "from devmenu.hub.server import HubServer\n"
            "from devmenu.hub.services import Controller\n"
            "store = Store(Path(sys.argv[1]))\n"
            "with HubServer(store, port=0, controller=Controller(store.services, "
            "probe=lambda _: False)) as server:\n"
            "    print(server.server_port, flush=True)\n"
            "    try: server.serve_forever()\n"
            "    except KeyboardInterrupt: pass\n"
        )
        source = str(Path(devmenu.__file__).resolve().parent.parent)
        hub = subprocess.Popen(
            [sys.executable, "-c", program, str(directory)],
            env={**os.environ, "PYTHONPATH": source},
            start_new_session=True,
            stdout=subprocess.PIPE,
            text=True,
        )
        fds = []
        try:
            assert hub.stdout is not None
            self.assertTrue(select.select([hub.stdout], [], [], 5)[0], "Hub not ready")
            port = int(hub.stdout.readline())
            with ExitStack() as stack:
                actions = ("status", "logs") if shutdown else ("status",)
                connections = {}
                for action in actions:
                    connection = http.client.HTTPConnection(
                        "127.0.0.1", port, timeout=5 if shutdown else 8
                    )
                    stack.callback(connection.close)
                    connections[action] = connection
                    connection.request("GET", f"/api/services/transcript/{action}")
                for action in actions:
                    marker = directory / action
                    deadline = time.monotonic() + 4
                    while not marker.exists() and time.monotonic() < deadline:
                        time.sleep(0.01)
                    self.assertTrue(marker.exists(), f"{action} client never started")
                    pid = int(marker.read_text(encoding="ascii"))
                    fd = os.pidfd_open(pid)
                    fds.append((action, fd))
                    self.assertFalse(select.select([fd], [], [], 0)[0], f"{action} already exited")

                if not shutdown:
                    # pidfds distinguish a dead/zombie process from a reused PID.
                    leader = int((directory / "leader").read_text(encoding="ascii"))
                    leader_fd = os.pidfd_open(leader)
                    stack.callback(os.close, leader_fd)
                    self.assertTrue(select.select([leader_fd], [], [], 2)[0], "leader still alive")
                    _, helper_fd = fds[0]
                    self.assertFalse(select.select([helper_fd], [], [], 0)[0], "helper died early")
                    with connections["status"].getresponse() as response:
                        self.assertEqual(response.status, 200)
                        body = json.load(response)
                    self.assertEqual(body["state"], "error")
                    self.assertIn("délai de contrôle", body["error"])
                    with closing(
                        http.client.HTTPConnection("127.0.0.1", port, timeout=2)
                    ) as health:
                        health.request("GET", "/api/session")
                        with health.getresponse() as response:
                            self.assertEqual(response.status, 200)
                    self.assertTrue(
                        select.select([helper_fd], [], [], 1)[0],
                        "status helper survived the timeout while the Hub was still serving",
                    )
                    return

                os.killpg(hub.pid, signal.SIGINT)
                self.assertEqual(hub.wait(timeout=4), 0)
                survivors = [action for action, fd in fds if not select.select([fd], [], [], 0)[0]]
                self.assertEqual(survivors, [], "read clients outlived the Hub")
        finally:
            release.touch()
            if hub.poll() is None:
                hub.kill()
                hub.wait(timeout=3)
            if hub.stdout is not None:
                hub.stdout.close()
            for _, fd in fds:
                try:
                    if not select.select([fd], [], [], 2)[0]:
                        signal.pidfd_send_signal(fd, signal.SIGKILL)
                        self.assertTrue(select.select([fd], [], [], 2)[0])
                finally:
                    os.close(fd)


@unittest.skipIf(os.name == "nt", "POSIX read client")
class ReadAdmissionRaceTests(unittest.TestCase):
    def test_child_returning_from_popen_after_shutdown_is_reaped(self):
        self.check_launch_race(stall_until_deadline=False)

    def test_close_is_bounded_even_if_popen_is_stalled(self):
        self.check_launch_race(stall_until_deadline=True)

    def check_launch_race(self, *, stall_until_deadline):
        from devmenu.hub.services import ControlError, _ReadControls

        reads = _ReadControls()
        real_popen = subprocess.Popen
        spawned = threading.Event()
        release = threading.Event()
        children = []

        def spawn(*args, **kwargs):
            child = real_popen(*args, **kwargs)
            children.append(child)
            spawned.set()
            release.wait(5)
            return child

        argv = [sys.executable, "-c", "import time; time.sleep(20)"]
        with (
            tempfile.TemporaryDirectory() as directory,
            patch("devmenu.hub.services.subprocess.Popen", side_effect=spawn) as popen,
            patch(
                "devmenu.hub.services._READ_SHUTDOWN_TIMEOUT",
                0.1 if stall_until_deadline else 3.0,
            ),
            ThreadPoolExecutor(max_workers=2) as pool,
        ):
            try:
                reader = pool.submit(reads.run, argv, Path(directory), 5)
                self.assertTrue(spawned.wait(3))
                shutdown = pool.submit(reads.close)
                self.assertTrue(reads.closing.wait(2))
                with self.assertRaisesRegex(ControlError, "Lecture annulée"):
                    reads.run(argv, Path(directory), 5)
                self.assertEqual(popen.call_count, 1)
                if stall_until_deadline:
                    # Deliberately keep Popen from returning until close has finished waiting.
                    self.assertFalse(shutdown.result(timeout=2))
                else:
                    self.assertFalse(shutdown.done())
                release.set()
                with self.assertRaisesRegex(ControlError, "Lecture annulée"):
                    reader.result(timeout=3)
                if not stall_until_deadline:
                    self.assertTrue(shutdown.result(timeout=2))
                self.assertTrue(reads.close())
                self.assertIsNotNone(children[0].poll())
            finally:
                release.set()
                for child in children:
                    if child.poll() is None:
                        child.kill()
                        child.wait(timeout=2)
