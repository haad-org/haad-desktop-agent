from click.testing import CliRunner

from desktop_agent import cli
from desktop_agent.cli import main, render_service_unit


def test_service_unit_runs_the_config_from_its_directory():
    unit = render_service_unit(python="/venv/bin/python", config_path="/home/user/agent/config.py")
    assert "ExecStart=/venv/bin/python -m desktop_agent.cli run -c /home/user/agent/config.py\n" in unit
    # the .env file next to the config is read from the working directory
    assert "WorkingDirectory=/home/user/agent\n" in unit
    # started and stopped with the graphical session, which provides DISPLAY etc.
    assert "WantedBy=graphical-session.target\n" in unit
    assert "PartOf=graphical-session.target\n" in unit


def test_install_service_writes_the_unit_and_starts_it(tmp_path, monkeypatch):
    config = tmp_path / "config.py"
    config.write_text("")
    monkeypatch.setattr(cli.Path, "home", lambda: tmp_path)
    calls = []
    monkeypatch.setattr(cli.subprocess, "run", lambda args, check: calls.append(args))

    result = CliRunner().invoke(main, ["install-service", "-c", str(config)])

    assert result.exit_code == 0, result.output
    unit = (tmp_path / ".config/systemd/user/desktop-agent.service").read_text()
    assert f"-c {config}\n" in unit
    assert calls == [
        ["systemctl", "--user", "daemon-reload"],
        ["systemctl", "--user", "enable", "desktop-agent.service"],
        ["systemctl", "--user", "restart", "desktop-agent.service"],
    ]
