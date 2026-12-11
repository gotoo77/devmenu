"""Opt-in scoped launches; no real services or Windows programs in unit tests."""

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

from devmenu.hub.cli import main
from devmenu.hub.config import parse_registry
from devmenu.hub.native import NativeProcess, NativeStatus
from devmenu.hub.services import Controller
from test_hub_native_registry import native_definition, registry


def test_scoped_launch_contract_and_lifecycle():
    exe = Path("/mnt/i/dev/minoku/target/release/minoku.exe")
    process = NativeProcess(exe, exe.parent, systemd_scope=True)
    first, second = MagicMock(), MagicMock()
    first.poll.return_value = None
    second.poll.return_value = None
    environment = {"HOME": "/home/example"}
    with patch("devmenu.hub.native.subprocess.Popen", side_effect=[first, second]) as popen:
        assert process.launch(environment) == NativeStatus("active")
        assert process.launch(environment) == NativeStatus("active")
        popen.assert_called_once()
        argv = popen.call_args.args[0]
        assert argv[:3] == ["/usr/bin/systemd-run", "--user", "--scope"]
        assert argv[3].startswith("--unit=devmenu-native-")
        assert argv[3].endswith(".scope")
        assert argv[4:] == ["--", str(exe)]
        assert popen.call_args.kwargs["env"] == environment
        assert popen.call_args.kwargs["cwd"] == exe.parent
        assert popen.call_args.kwargs["shell"] is False
        assert popen.call_args.kwargs["start_new_session"] is True
        first.poll.return_value = 37
        assert process.status() == NativeStatus("error", 37)
        assert process.launch(environment) == NativeStatus("active")
        assert popen.call_args.args[0][3] != argv[3]
        second.poll.return_value = 0
        assert process.status() == NativeStatus("stopped", 0)


def test_scoped_controller_no_fallback():
    controller = Controller(
        parse_registry(registry(native_definition())), native_systemd_scope=True
    )
    with (
        patch("devmenu.hub.services.validate_native_target"),
        patch("devmenu.hub.native.subprocess.Popen") as popen,
    ):
        popen.return_value.poll.return_value = 1
        result = controller.action("minoku", "start")
        assert result["state"] == "error"
        assert result["exit_code"] == 1
        popen.assert_called_once()
        assert popen.call_args.args[0][0] == "/usr/bin/systemd-run"


def test_managed_cli_refuses_legacy_yt(tmp_path, capsys):
    args = ["--config-dir", str(tmp_path)]
    assert main([*args, "init"]) == 0
    with patch("devmenu.hub.cli.HubServer") as server:
        assert main([*args, "serve", "--systemd-managed"]) == 1
        server.assert_not_called()
    assert "migrer YT Transcript" in capsys.readouterr().err


def test_managed_cli_requires_scope_launcher(tmp_path, capsys):
    (tmp_path / "services.json").write_text(json.dumps(registry(native_definition())))
    with (
        patch("devmenu.hub.cli.os.access", return_value=False),
        patch("devmenu.hub.cli.HubServer") as server,
    ):
        assert main(["--config-dir", str(tmp_path), "serve", "--systemd-managed"]) == 1
        server.assert_not_called()
    assert "systemd-run indisponible" in capsys.readouterr().err


def test_managed_cli_passes_scoped_controller(tmp_path):
    (tmp_path / "services.json").write_text(json.dumps(registry(native_definition())))
    with (
        patch("devmenu.hub.cli.os.access", return_value=True),
        patch("devmenu.hub.cli.HubServer") as server,
    ):
        assert main(["--config-dir", str(tmp_path), "serve", "--systemd-managed"]) == 0
        controller = server.call_args.kwargs["controller"]
        assert controller.native["minoku"].systemd_scope is True
