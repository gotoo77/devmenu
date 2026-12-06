"""Controllers use registered argv and report evidence rather than assumed health."""

import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

import pytest

from devmenu.hub.config import Service
from devmenu.hub.services import Busy, ControlError, Controller, Result, run_bounded


def service(backend="systemd"):
    return Service(
        "video",
        backend,
        "http://127.0.0.1:8780",
        {},
        unit="devmenu-vid2txt.service",
        cwd=Path("/tmp/app"),
        uv=Path("/opt/uv"),
        data_dir=Path("/tmp/data"),
    )


@pytest.mark.skipif(os.name == "nt", reason="POSIX control clients; Hub targets WSL/Linux")
def test_output_and_time_are_bounded(tmp_path):
    result = run_bounded(
        [sys.executable, "-c", "import sys; sys.stdout.write('x'*200000+'END')"], tmp_path, 3
    )
    assert result.code == 0
    assert len(result.output.encode()) <= 16384
    assert result.output.endswith("END")
    assert result.truncated
    before = time.monotonic()
    with pytest.raises(ControlError, match="délai"):
        run_bounded([sys.executable, "-c", "import time; time.sleep(20)"], tmp_path, 0.1)
    assert time.monotonic() - before < 3


@pytest.mark.skipif(os.name == "nt", reason="POSIX control clients; Hub targets WSL/Linux")
def test_missing_executable_is_readable(tmp_path):
    with pytest.raises(ControlError, match="exécutable"):
        run_bounded([str(tmp_path / "missing")], tmp_path, 1)


@pytest.mark.parametrize(
    "output,code,expected",
    [
        ("LoadState=loaded\nActiveState=active\nSubState=running\n", 0, "active"),
        ("LoadState=loaded\nActiveState=inactive\nSubState=dead\n", 0, "stopped"),
        ("LoadState=loaded\nActiveState=activating\nSubState=start\n", 0, "transitioning"),
        ("LoadState=loaded\nActiveState=failed\nSubState=failed\n", 0, "error"),
        ("LoadState=not-found\nActiveState=inactive\nSubState=dead\n", 0, "unavailable"),
        ("", 1, "error"),
        ("surprise", 0, "error"),
    ],
)
def test_systemd_status(output, code, expected):
    calls = []

    def run(argv, cwd, timeout):
        calls.append(argv)
        return Result(code, output)

    controller = Controller({"video": service()}, runner=run, probe=lambda url: False)
    state = controller.status("video")
    assert state["process"] == expected
    assert state["http"] is False
    assert calls == [
        [
            "/usr/bin/systemctl",
            "--user",
            "show",
            "devmenu-vid2txt.service",
            "--property=LoadState,ActiveState,SubState",
            "--no-pager",
        ]
    ]
    if expected == "active":
        assert state["state"] == "unavailable"


@pytest.mark.parametrize(
    "code,output,expected",
    [
        (0, "Serveur actif (PID 123).\n", "active"),
        (1, "Serveur arrêté.\n", "stopped"),
        (1, "Erreur : failed\n", "error"),
        (0, "unexpected", "error"),
    ],
)
def test_yt_exit_code_alone_is_not_enough(code, output, expected):
    calls = []

    def run(argv, cwd, timeout):
        calls.append((argv, cwd))
        return Result(code, output)

    controller = Controller({"video": service("yt-transcript")}, runner=run, probe=lambda url: True)
    assert controller.status("video")["process"] == expected
    argv, cwd = calls[0]
    assert argv == [
        str(Path("/opt/uv")),
        "run",
        "--offline",
        "--no-sync",
        "--project",
        str(Path("/tmp/app")),
        "yt-transcript",
        "--data-dir",
        str(Path("/tmp/data")),
        "status",
    ]
    assert cwd == Path("/tmp/app")


def test_actions_serialize_and_polling_observes_transition():
    entered, finish = threading.Event(), threading.Event()
    calls = []

    def run(argv, cwd, timeout):
        calls.append(argv)
        if "start" in argv:
            entered.set()
            assert finish.wait(3)
        if not finish.is_set():
            return Result(0, "LoadState=loaded\nActiveState=inactive\nSubState=dead\n")
        return Result(0, "LoadState=loaded\nActiveState=active\nSubState=running\n")

    controller = Controller({"video": service()}, runner=run, probe=lambda url: finish.is_set())
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(controller.action, "video", "start")
        try:
            assert entered.wait(2)
            assert controller.status("video")["state"] == "transitioning"
            with pytest.raises(Busy):
                controller.action("video", "restart")
        finally:
            finish.set()
        future.result()
    assert sum("start" in call for call in calls) == 1


def test_active_start_is_idempotent_and_stop_never_uses_port():
    calls = []

    def run(argv, cwd, timeout):
        calls.append(argv)
        return Result(0, "LoadState=loaded\nActiveState=active\nSubState=running\n")

    controller = Controller({"video": service()}, runner=run, probe=lambda url: True)
    controller.action("video", "start")
    assert all("start" not in call for call in calls)
    controller.action("video", "stop")
    assert ["/usr/bin/systemctl", "--user", "stop", "devmenu-vid2txt.service"] in calls
    assert all("kill" not in " ".join(call) for call in calls)


def test_unknown_service_action_and_control_errors():
    def run(argv, cwd, timeout):
        raise ControlError("délai dépassé")

    controller = Controller({"video": service()}, runner=run, probe=lambda url: False)
    with pytest.raises(KeyError):
        controller.action("unknown", "start")
    with pytest.raises(ValueError):
        controller.action("video", "exec")
    assert controller.status("video")["process"] == "error"
    with pytest.raises(ControlError):
        controller.action("video", "stop")
    assert controller.status("video")["error"]


def test_log_output_is_bounded_and_html_is_inert_text():
    calls = []

    def run(argv, cwd, timeout):
        calls.append(argv)
        return Result(0, "x" * 20000 + '<script>alert("XSS")</script>\x1b[31m')

    controller = Controller({"video": service()}, runner=run, probe=lambda url: False)
    logs = controller.logs("video")
    assert len(logs["text"].encode()) <= 16384
    assert logs["truncated"] is True
    assert "\x1b" not in logs["text"]
    assert "--follow" not in calls[0]
    assert "--lines=100" in calls[0]
    yt = Controller(
        {"video": replace(service("yt-transcript"))}, runner=run, probe=lambda url: False
    )
    yt.logs("video")
    assert calls[-1][-3:] == ["logs", "--lines", "100"]


def test_failed_operation_does_not_expose_raw_stderr():
    def run(argv, cwd, timeout):
        return Result(1, "SECRET_KEY=private-token")

    controller = Controller({"video": service()}, runner=run, probe=lambda url: False)
    with pytest.raises(ControlError) as error:
        controller.action("video", "stop")
    assert "private-token" not in str(error.value)
    with pytest.raises(ControlError):
        controller.logs("video")


def test_log_credentials_are_redacted_before_returning():
    raw = "SECRET_KEY=private-token\nAuthorization: Bearer abc123\npassword: hunter2\nhttps://user:pass@example.com/path\nnormal line"

    def run(argv, cwd, timeout):
        return Result(0, raw)

    controller = Controller({"video": service()}, runner=run, probe=lambda url: False)
    text = controller.logs("video")["text"]
    for secret in ("private-token", "abc123", "hunter2", "user:pass"):
        assert secret not in text
    assert "normal line" in text


@pytest.mark.skipif(os.name == "nt", reason="POSIX control clients; Hub targets WSL/Linux")
def test_control_environment_is_explicit_and_does_not_inherit_secrets(tmp_path, monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "do-not-inherit")
    monkeypatch.setenv("YT_TRANSCRIPT_HOST", "0.0.0.0")
    monkeypatch.setenv("PYTHONPATH", "/untrusted")
    result = run_bounded(
        [sys.executable, "-c", "import os,json; print(json.dumps(dict(os.environ)))"], tmp_path, 3
    )
    assert "do-not-inherit" not in result.output
    assert "YT_TRANSCRIPT_HOST" not in result.output
    assert "PYTHONPATH" not in result.output
    assert '"UV_NO_SYNC": "1"' in result.output


def test_conflicting_http_listener_prevents_start_and_restart():
    calls = []

    def run(argv, cwd, timeout):
        calls.append(argv)
        return Result(0, "LoadState=loaded\nActiveState=inactive\nSubState=dead\n")

    controller = Controller({"video": service()}, runner=run, probe=lambda url: True)
    for action in ("start", "restart"):
        with pytest.raises(ControlError, match="hors du gestionnaire"):
            controller.action("video", action)
    assert all("start" not in call and "restart" not in call for call in calls)


@pytest.mark.skipif(os.name == "nt", reason="POSIX process groups")
def test_control_client_is_isolated_from_hub_terminal_signals(tmp_path):
    result = run_bounded([sys.executable, "-c", "import os; print(os.getpgrp())"], tmp_path, 3)
    assert int(result.output.strip()) != os.getpgrp()


@pytest.mark.skipif(os.name == "nt", reason="POSIX pipe deadline")
def test_inherited_pipe_has_a_deadline_without_leaking_reader_threads(tmp_path):
    before_threads = threading.active_count()
    before = time.monotonic()
    code = "import subprocess,sys; subprocess.Popen([sys.executable,'-c','import time; time.sleep(1.5)'])"
    with pytest.raises(ControlError):
        run_bounded([sys.executable, "-c", code], tmp_path, 0.1)
    assert time.monotonic() - before < 0.8
    assert threading.active_count() == before_threads


def test_failed_systemd_start_can_be_retried_without_restarting_hub():
    starts = 0

    def run(argv, cwd, timeout):
        nonlocal starts
        if "start" in argv:
            starts += 1
            return Result(1 if starts == 1 else 0, "")
        if starts == 0:
            state = "ActiveState=inactive\nSubState=dead\n"
        elif starts == 1:
            state = "ActiveState=failed\nSubState=failed\n"
        else:
            state = "ActiveState=active\nSubState=running\n"
        return Result(0, "LoadState=loaded\n" + state)

    controller = Controller({"video": service()}, runner=run, probe=lambda url: starts > 1)
    with pytest.raises(ControlError):
        controller.action("video", "start")
    assert controller.action("video", "start")["process"] == "active"
    assert starts == 2
