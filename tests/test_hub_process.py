"""The process backend runs registered argv in a transient user unit, never via a shell."""

import copy
import json
from pathlib import Path

import pytest

from devmenu.hub.config import ConfigError, Store, parse_registry, process_unit
from devmenu.hub.registration import check_collisions
from devmenu.hub.services import ControlError, Controller, Result

PRESENTATION = {"name": "Démon", "description": "Processus géré", "category": "Outils", "icon": "⚙"}


def definition(**change):
    base = {
        "id": "my-daemon",
        "backend": "process",
        "argv": ["/opt/app/bin/daemon", "--serve"],
        "cwd": "/opt/app",
        **PRESENTATION,
    }
    base.update(change)
    return base


def parse(**change):
    return parse_registry({"schema_version": 1, "services": [definition(**change)]})["my-daemon"]


def test_valid_process_without_url():
    service = parse(env={"APP_MODE": "dev"})
    assert service.backend == "process"
    assert service.url == ""
    assert service.unit == process_unit("my-daemon") == "devmenu-proc-my-daemon.service"
    assert service.argv == ("/opt/app/bin/daemon", "--serve")
    assert service.env == (("APP_MODE", "dev"),)


def test_valid_process_with_loopback_url():
    assert parse(url="http://127.0.0.1:9000").url == "http://127.0.0.1:9000"


@pytest.mark.parametrize(
    "change",
    [
        {"argv": []},
        {"argv": "daemon --serve"},
        {"argv": ["daemon"]},  # relative executable
        {"argv": ["/bin/x", 3]},
        {"argv": ["/bin/x"] * 33},
        {"cwd": "relative"},
        {"cwd": r"C:\opt\app"},
        {"user": "other"},  # no privilege delegation
        {"shell": "daemon &"},
        {"pattern": "daemon"},
        {"url": "http://example.com:9000"},
        {"env": {"LD_PRELOAD": "/x.so"}},
        {"env": {"PATH": "/tmp"}},
        {"env": {"lower": "x"}},
        {"env": {f"V{i}": "x" for i in range(17)}},
    ],
)
def test_process_rejects_unsafe_definitions(change):
    with pytest.raises(ConfigError):
        parse(**change)


def test_process_requires_argv_and_cwd():
    for key in ("argv", "cwd"):
        raw = definition()
        del raw[key]
        with pytest.raises(ConfigError):
            parse_registry({"schema_version": 1, "services": [raw]})


def test_restart_policy_validated_and_translated():
    assert parse().restart == "no"
    assert parse(restart="on-failure").restart == "on-failure"
    for bad in ("always", "", 1, None):
        with pytest.raises(ConfigError):
            parse(restart=bad)
    fake = Fake()
    Controller(
        {"my-daemon": parse(restart="on-failure")}, runner=fake, probe=lambda u: False
    ).action("my-daemon", "start")
    start = next(c for c in fake.calls if c[0].endswith("systemd-run"))
    assert "--property=Restart=on-failure" in start
    fake = Fake()
    controller(fake).action("my-daemon", "start")
    assert not any("Restart=" in part for c in fake.calls for part in c)


def test_id_cannot_target_real_unit_and_prefix_is_enforced():
    registry = parse_registry({"schema_version": 1, "services": [definition(id="sshd")]})
    assert registry["sshd"].unit == "devmenu-proc-sshd.service"


def test_unit_collision_detected():
    first = parse()
    other = copy.copy(first)
    with pytest.raises(ConfigError, match="Unité"):
        check_collisions({"a": first, "b": other})


def test_catalog_exposes_family(tmp_path: Path):
    (tmp_path / "services.json").write_text(
        '{"schema_version":1,"services":[' + __import__("json").dumps(definition()) + "]}"
    )
    entry = Store(tmp_path).catalog()[0]
    assert entry["backend"] == "process"
    assert entry["url"] is None


class Fake:
    """Simulates systemctl/systemd-run for one transient unit."""

    def __init__(self, active=False):
        self.active = active
        self.calls = []

    def __call__(self, argv, cwd, timeout):
        self.calls.append(argv)
        if argv[0].endswith("systemd-run"):
            self.active = True
            return Result(0, "")
        if argv[:3] == ["/usr/bin/systemctl", "--user", "show"]:
            if self.active:
                return Result(0, "LoadState=loaded\nActiveState=active\nSubState=running\n")
            return Result(0, "LoadState=not-found\nActiveState=inactive\nSubState=dead\n")
        if argv[:3] == ["/usr/bin/systemctl", "--user", "stop"]:
            self.active = False
            return Result(0, "")
        return Result(1, "unexpected")


def controller(fake):
    return Controller({"my-daemon": parse(env={"A": "1"})}, runner=fake, probe=lambda url: False)


def test_start_uses_systemd_run_without_shell():
    fake = Fake()
    state = controller(fake).action("my-daemon", "start")
    start = next(c for c in fake.calls if c[0].endswith("systemd-run"))
    assert start[start.index("--") + 1 :] == ["/opt/app/bin/daemon", "--serve"]
    assert "--unit=devmenu-proc-my-daemon" in start
    assert "--property=CollectMode=inactive" in start
    assert "--setenv=A=1" in start
    assert not any(part in ("sh", "bash", "-c") for part in start)
    assert state["process"] == "active"
    assert state["http"] is None
    assert state["state"] == "active"


def test_start_is_idempotent_when_active():
    fake = Fake(active=True)
    controller(fake).action("my-daemon", "start")
    assert not any(c[0].endswith("systemd-run") for c in fake.calls)


def test_stop_and_stop_when_already_stopped():
    fake = Fake(active=True)
    ctl = controller(fake)
    assert ctl.action("my-daemon", "stop")["state"] == "stopped"
    fake.calls.clear()
    assert ctl.action("my-daemon", "stop")["state"] == "stopped"
    assert not any(c[:3] == ["/usr/bin/systemctl", "--user", "stop"] for c in fake.calls)


def test_restart_stops_then_starts_and_never_kills_by_pattern():
    fake = Fake(active=True)
    state = controller(fake).action("my-daemon", "restart")
    kinds = [c[0].rsplit("/", 1)[-1] + ":" + (c[2] if len(c) > 2 else "") for c in fake.calls]
    assert kinds.index("systemctl:stop") < kinds.index("systemd-run:--quiet")
    assert state["process"] == "active"
    assert not any("pkill" in c[0] or "pgrep" in c[0] or "kill" in c[0] for c in fake.calls)


def test_restart_refuses_if_unit_remains_active():
    class Stuck(Fake):
        def __call__(self, argv, cwd, timeout):
            if argv[:3] == ["/usr/bin/systemctl", "--user", "stop"]:
                self.calls.append(argv)
                return Result(0, "")
            return super().__call__(argv, cwd, timeout)

    with pytest.raises(ControlError, match="encore active"):
        controller(Stuck(active=True)).action("my-daemon", "restart")


def test_failed_start_reports_without_output():
    class Failing(Fake):
        def __call__(self, argv, cwd, timeout):
            if argv[0].endswith("systemd-run"):
                return Result(1, "secret output")
            return super().__call__(argv, cwd, timeout)

    with pytest.raises(ControlError) as caught:
        controller(Failing()).action("my-daemon", "start")
    assert "secret" not in str(caught.value)


def test_external_listener_blocks_start():
    ctl = Controller(
        {"my-daemon": parse(url="http://127.0.0.1:9000")},
        runner=Fake(),
        probe=lambda url: True,
    )
    with pytest.raises(ControlError, match="hors du gestionnaire"):
        ctl.action("my-daemon", "start")


def test_dollar_in_argv_is_escaped_for_systemd():
    service = parse(argv=["/bin/echo", "$HOME", "${X}", "a$$b"])
    start = Controller._process_start_argv(service)
    assert start[start.index("--") + 1 :] == ["/bin/echo", "$$HOME", "$${X}", "a$$$$b"]
    assert "--property=Type=exec" in start
    assert "--working-directory=/opt/app" in start


def test_start_that_leaves_nothing_running_is_an_error():
    class Dies(Fake):
        def __call__(self, argv, cwd, timeout):
            if argv[0].endswith("systemd-run"):
                self.calls.append(argv)
                return Result(0, "")  # accepted, then gone and collected
            return super().__call__(argv, cwd, timeout)

    with pytest.raises(ControlError, match="dès le démarrage"):
        controller(Dies()).action("my-daemon", "start")


def test_noop_stop_and_start_return_fresh_status_without_stale_error():
    fake = Fake(active=True)
    ctl = controller(fake)
    ctl.errors["my-daemon"] = "ancienne erreur"
    state = ctl.action("my-daemon", "start")
    assert state["state"] == "active" and state["error"] == ""
    ctl.errors["my-daemon"] = "ancienne erreur"
    fake.active = False
    state = ctl.action("my-daemon", "stop")
    assert state["state"] == "stopped" and state["error"] == ""


def test_systemd_backend_cannot_claim_process_unit_prefix():
    raw = {
        "id": "x",
        "backend": "systemd",
        "unit": "devmenu-proc-foo.service",
        "url": "http://127.0.0.1:9100",
        **PRESENTATION,
    }
    with pytest.raises(ConfigError, match="réservé"):
        parse_registry({"schema_version": 1, "services": [raw]})


def test_stop_uses_longer_control_timeout():
    seen = []

    def run(argv, cwd, timeout):
        seen.append((argv[2] if len(argv) > 2 else "", timeout))
        return Fake(active=True)(argv, cwd, timeout)

    ctl = Controller({"my-daemon": parse()}, runner=run, probe=lambda u: False)
    ctl._run(ctl.services["my-daemon"], "stop")
    assert ("stop", 30) in seen


def test_stop_allowed_while_transitioning_but_not_start():
    class Stuck(Fake):
        def __call__(self, argv, cwd, timeout):
            if argv[:3] == ["/usr/bin/systemctl", "--user", "show"] and self.active:
                return Result(
                    0, "LoadState=loaded\nActiveState=deactivating\nSubState=stop-sigterm\n"
                )
            return super().__call__(argv, cwd, timeout)

    fake = Stuck(active=True)
    with pytest.raises(ControlError, match="non contrôlable"):
        controller(fake).action("my-daemon", "start")
    assert controller(fake).action("my-daemon", "stop")["state"] == "stopped"


def test_start_retries_only_while_unit_is_still_loaded(monkeypatch):
    monkeypatch.setattr("devmenu.hub.services.time.sleep", lambda s: None)

    class Late(Fake):
        attempts = 0

        def __call__(self, argv, cwd, timeout):
            if argv[0].endswith("systemd-run"):
                self.calls.append(argv)
                self.attempts += 1
                if self.attempts <= 2:
                    return Result(1, "already loaded")
                self.active = True
                return Result(0, "")
            if argv[:3] == ["/usr/bin/systemctl", "--user", "show"] and self.attempts < 3:
                self.calls.append(argv)
                return Result(0, "LoadState=loaded\nActiveState=inactive\nSubState=dead\n")
            return super().__call__(argv, cwd, timeout)

    fake = Late(active=False)
    assert controller(fake).action("my-daemon", "start")["state"] == "active"
    assert sum(c[0].endswith("systemd-run") for c in fake.calls) == 3


def test_missing_executable_is_not_retried():
    class Missing(Fake):
        def __call__(self, argv, cwd, timeout):
            if argv[0].endswith("systemd-run"):
                self.calls.append(argv)
                return Result(1, "")
            return super().__call__(argv, cwd, timeout)

    fake = Missing()
    with pytest.raises(ControlError, match="Échec de start"):
        controller(fake).action("my-daemon", "start")
    assert sum(c[0].endswith("systemd-run") for c in fake.calls) == 1


def test_empty_argument_and_env_value_allowed_but_not_empty_executable():
    assert parse(argv=["/bin/x", "", " "], env={"EMPTY": ""}).env == (("EMPTY", ""),)
    with pytest.raises(ConfigError):
        parse(argv=["/bin/x", "a\nb"])
    with pytest.raises(ConfigError):
        parse(argv=[""])


def test_register_round_trip_for_process_manifest(tmp_path, capsys):
    from devmenu.hub.cli import main
    from test_hub_config import registry

    directory = tmp_path / "config"
    directory.mkdir()
    (directory / "services.json").write_text(json.dumps(registry(tmp_path)), encoding="utf-8")
    manifest = tmp_path / ".devmenu-hub.json"
    manifest.write_text(
        json.dumps(
            {"schema_version": 1, "service": definition(restart="on-failure", env={"A": "1"})}
        ),
        encoding="utf-8",
    )
    before = (directory / "services.json").read_bytes()
    base = ["--config-dir", str(directory), "register", str(manifest)]
    assert main([*base, "--dry-run"]) == 0
    assert (directory / "services.json").read_bytes() == before
    assert main([*base, "--apply"]) == 0
    assert "AJOUT effectué" in capsys.readouterr().out
    assert main([*base, "--apply"]) == 0
    assert "NO-OP" in capsys.readouterr().out
    added = Store(directory).services["my-daemon"]
    assert (added.backend, added.restart, added.env, added.url) == (
        "process",
        "on-failure",
        (("A", "1"),),
        "",
    )


def test_serve_refuses_process_cards_without_systemd_run(tmp_path, monkeypatch, capsys):
    from devmenu.hub.cli import main

    (tmp_path / "services.json").write_text(
        json.dumps({"schema_version": 1, "services": [definition()]}), encoding="utf-8"
    )
    monkeypatch.setattr("devmenu.hub.cli.os.access", lambda path, mode: False)
    assert main(["--config-dir", str(tmp_path), "serve"]) == 1
    assert "systemd-run" in capsys.readouterr().err


def test_failed_unit_stays_visible_and_is_reset_before_start():
    class Crashed(Fake):
        failed = True

        def __call__(self, argv, cwd, timeout):
            if argv[:3] == ["/usr/bin/systemctl", "--user", "reset-failed"]:
                self.calls.append(argv)
                self.failed = False
                return Result(0, "")
            if argv[:3] == ["/usr/bin/systemctl", "--user", "show"] and self.failed:
                return Result(0, "LoadState=loaded\nActiveState=failed\nSubState=failed\n")
            return super().__call__(argv, cwd, timeout)

    fake = Crashed()
    ctl = controller(fake)
    assert ctl.status("my-daemon")["state"] == "error"
    assert ctl.action("my-daemon", "start")["state"] == "active"
    names = [c[2] if len(c) > 2 else "" for c in fake.calls]
    assert names.index("reset-failed") < names.index("--quiet")


def test_surrogate_and_dollar_in_executable_rejected():
    with pytest.raises(ConfigError):
        parse(argv=["/bin/x", "\ud800"])
    with pytest.raises(ConfigError):
        parse(argv=["/opt/a$b/x"])


def test_shipped_example_manifest_is_valid():
    from devmenu.hub.registration import parse_manifest

    path = Path(__file__).resolve().parents[1] / "examples" / "hub" / "process-manifest.json"
    assert parse_manifest(json.loads(path.read_text(encoding="utf-8"))).backend == "process"
