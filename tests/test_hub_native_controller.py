import json
import threading
from unittest.mock import Mock, patch

import pytest

from devmenu.hub.config import Store, parse_registry
from devmenu.hub.server import HubServer
from devmenu.hub.services import (
    Busy,
    ControlError,
    Controller,
    validate_native_target,
)
from test_hub_http import authenticated, request
from test_hub_native_registry import native_definition, registry


def make_controller():
    return Controller(
        parse_registry(registry(native_definition())),
        runner=Mock(side_effect=AssertionError("Unexpected service runner")),
        probe=Mock(side_effect=AssertionError("Unexpected HTTP probe")),
    )


def test_native_initial_status_is_unknown():
    controller = make_controller()

    assert controller.status("minoku") == {
        "process": "unknown",
        "process_observed": False,
        "http": None,
        "state": "unknown",
        "error": "",
        "exit_code": None,
    }


def test_native_controller_lifecycle():
    controller = make_controller()

    with (
        patch("devmenu.hub.services.validate_native_target"),
        patch("devmenu.hub.native.subprocess.Popen") as popen,
    ):
        child = popen.return_value
        child.poll.return_value = None

        assert controller.action("minoku", "start")["state"] == "active"
        assert controller.action("minoku", "start")["state"] == "active"

        popen.assert_called_once()

        child.poll.return_value = 0

        result = controller.status("minoku")

        assert result["state"] == "stopped"
        assert result["exit_code"] == 0
        assert result["http"] is None


def test_native_exit_failure():
    controller = make_controller()

    with (
        patch("devmenu.hub.services.validate_native_target"),
        patch("devmenu.hub.native.subprocess.Popen") as popen,
    ):
        popen.return_value.poll.return_value = 7

        result = controller.action("minoku", "start")

        assert result["state"] == "error"
        assert result["exit_code"] == 7
        assert result["error"]


def test_native_launch_failure_is_recoverable():
    controller = make_controller()

    with (
        patch("devmenu.hub.services.validate_native_target"),
        patch("devmenu.hub.native.subprocess.Popen") as popen,
    ):
        popen.side_effect = OSError("private diagnostic")

        with pytest.raises(ControlError) as error:
            controller.action("minoku", "start")

        assert "private diagnostic" not in str(error.value)
        assert controller.status("minoku")["state"] == "error"

        popen.side_effect = None
        popen.return_value.poll.return_value = None

        assert controller.action("minoku", "start")["state"] == "active"
        assert not controller.status("minoku")["error"]


@pytest.mark.parametrize("action", ["stop", "restart", "logs"])
def test_unsupported_native_controls_are_rejected(action):
    controller = make_controller()

    with patch("devmenu.hub.native.subprocess.Popen") as popen:
        with pytest.raises(ControlError):
            if action == "logs":
                controller.logs("minoku")
            else:
                controller.action("minoku", action)

        popen.assert_not_called()


def test_native_target_requires_wsl(tmp_path):
    with (
        patch("devmenu.hub.services.platform.system", return_value="Linux"),
        patch("devmenu.hub.services.platform.release", return_value="generic"),
        pytest.raises(ControlError, match="WSL"),
    ):
        validate_native_target(tmp_path / "app.exe", tmp_path)


def test_native_target_requires_pe(tmp_path):
    cwd = tmp_path.resolve()
    exe = cwd / "app.exe"

    with (
        patch("devmenu.hub.services.platform.system", return_value="Linux"),
        patch(
            "devmenu.hub.services.platform.release",
            return_value="microsoft",
        ),
    ):
        exe.write_bytes(b"not an executable")

        with pytest.raises(ControlError):
            validate_native_target(exe, cwd)

        header = bytearray(64)
        header[:2] = b"MZ"
        header[60:64] = (64).to_bytes(4, "little")

        exe.write_bytes(header + b"PE\x00\x00")

        validate_native_target(exe, cwd)


def test_native_http_boundary(tmp_path):
    (tmp_path / "services.json").write_text(json.dumps(registry(native_definition())))

    controller = make_controller()

    with (
        patch("devmenu.hub.services.validate_native_target"),
        patch("devmenu.hub.native.subprocess.Popen") as popen,
        HubServer(Store(tmp_path), port=0, controller=controller) as server,
    ):
        popen.return_value.poll.return_value = None

        thread = threading.Thread(
            target=server.serve_forever,
            kwargs={"poll_interval": 0.01},
            daemon=True,
        )
        thread.start()

        base = "/api/services/minoku"

        try:
            status, _, raw = request(server, base + "/status")

            assert status == 200
            assert json.loads(raw)["state"] == "unknown"

            headers = authenticated(server)

            assert request(server, base + "/start", "POST", "{}")[0] == 403

            assert (
                request(
                    server,
                    base + "/start",
                    "POST",
                    '{"args":["bad"]}',
                    headers,
                )[0]
                == 400
            )

            for action in ("stop", "restart"):
                assert request(server, base + "/" + action, "POST", "{}", headers)[0] == 405

            assert request(server, base + "/logs")[0] == 405

            popen.assert_not_called()

            status, _, raw = request(server, base + "/start", "POST", "{}", headers)

            assert status == 200
            assert json.loads(raw)["state"] == "active"

            popen.assert_called_once()

            popen.return_value.poll.return_value = 0

            status, _, raw = request(server, base + "/status")

            assert status == 200
            assert json.loads(raw)["exit_code"] == 0

        finally:
            server.shutdown()
            thread.join(3)


def test_native_concurrent_launch_is_serialized():
    controller = make_controller()
    entered = threading.Event()
    release = threading.Event()
    results = []
    failures = []

    def delayed_validation(*args):
        entered.set()
        assert release.wait(5)

    def launch():
        try:
            results.append(controller.action("minoku", "start"))
        except Exception as error:
            failures.append(error)

    with (
        patch(
            "devmenu.hub.services.validate_native_target",
            side_effect=delayed_validation,
        ),
        patch("devmenu.hub.native.subprocess.Popen") as popen,
    ):
        popen.return_value.poll.return_value = None
        thread = threading.Thread(target=launch)
        thread.start()
        try:
            assert entered.wait(5)
            assert controller.status("minoku")["state"] == "transitioning"
            with pytest.raises(Busy):
                controller.action("minoku", "start")
            popen.assert_not_called()
        finally:
            release.set()
            thread.join(5)

        assert not thread.is_alive()
        assert not failures
        assert len(results) == 1
        assert results[0]["state"] == "active"
        popen.assert_called_once()


def test_native_validation_failure_is_recoverable():
    controller = make_controller()

    with (
        patch("devmenu.hub.services.validate_native_target") as validate,
        patch("devmenu.hub.native.subprocess.Popen") as popen,
    ):
        validate.side_effect = ControlError("Invalid target")
        with pytest.raises(ControlError, match="Invalid target"):
            controller.action("minoku", "start")
        popen.assert_not_called()
        assert controller.status("minoku")["state"] == "error"

        validate.side_effect = None
        popen.return_value.poll.return_value = None
        result = controller.action("minoku", "start")
        assert result["state"] == "active"
        assert result["error"] == ""
        popen.assert_called_once()
