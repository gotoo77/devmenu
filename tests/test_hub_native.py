from pathlib import Path
from unittest.mock import patch

import pytest

from devmenu.hub.native import (
    NativeLaunchError,
    NativeProcess,
    NativeStatus,
)


def make_process() -> NativeProcess:
    return NativeProcess(
        Path("/mnt/i/dev/example/app.exe"),
        Path("/mnt/i/dev/example"),
    )


def test_initial_state_is_unknown() -> None:
    assert make_process().status() == NativeStatus("unknown")


def test_launch_and_normal_exit() -> None:
    process = make_process()

    with patch("devmenu.hub.native.subprocess.Popen") as popen:
        child = popen.return_value
        child.poll.return_value = None

        assert process.launch({}) == NativeStatus("active")
        assert process.status() == NativeStatus("active")

        child.poll.return_value = 0

        assert process.status() == NativeStatus("stopped", 0)


def test_duplicate_launch_is_ignored() -> None:
    process = make_process()

    with patch("devmenu.hub.native.subprocess.Popen") as popen:
        popen.return_value.poll.return_value = None

        process.launch({})
        process.launch({})

        popen.assert_called_once()


def test_nonzero_exit_is_reported() -> None:
    process = make_process()

    with patch("devmenu.hub.native.subprocess.Popen") as popen:
        popen.return_value.poll.return_value = 7

        assert process.launch({}) == NativeStatus("error", 7)


def test_relaunch_after_exit() -> None:
    process = make_process()

    with patch("devmenu.hub.native.subprocess.Popen") as popen:
        from unittest.mock import MagicMock

        first = MagicMock()
        second = MagicMock()

        first.poll.return_value = None
        second.poll.return_value = None

        popen.side_effect = [first, second]

        assert process.launch({}) == NativeStatus("active")

        first.poll.return_value = 0

        assert process.status() == NativeStatus("stopped", 0)
        assert process.launch({}) == NativeStatus("active")
        assert popen.call_count == 2


def test_launch_failure_and_recovery() -> None:
    process = make_process()

    with patch("devmenu.hub.native.subprocess.Popen") as popen:
        popen.side_effect = OSError("Private diagnostic")

        with pytest.raises(NativeLaunchError):
            process.launch({})

        assert process.status() == NativeStatus("error")

        popen.side_effect = None
        popen.return_value.poll.return_value = None

        assert process.launch({}) == NativeStatus("active")


def test_launch_contract() -> None:
    process = make_process()
    environment = {"WSL_TEST": "1"}

    with patch("devmenu.hub.native.subprocess.Popen") as popen:
        popen.return_value.poll.return_value = None

        process.launch(environment)

        args, kwargs = popen.call_args

        assert args == ([str(process.executable)],)
        assert kwargs["cwd"] == process.cwd
        assert kwargs["env"] == environment
        assert kwargs["shell"] is False
        assert kwargs["start_new_session"] is True
