"""Task R3: the watcher's alive check. Made-up pid files, no real bot touched."""

import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
WATCH = REPO / "tools" / "watch-gym-coach.ps1"

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="PowerShell watcher")


def check(project: Path) -> str:
    out = subprocess.run(
        ["powershell", "-NoProfile", "-File", str(WATCH), "-CheckOnly", "-Project", str(project)],
        check=False, capture_output=True, text=True, timeout=60)
    return out.stdout.strip()


def test_dead_without_pid_file(tmp_path):
    assert check(tmp_path) == "DEAD"


def test_dead_with_garbage_or_unrelated_pid(tmp_path):
    (tmp_path / "data").mkdir()
    pidfile = tmp_path / "data" / "bot.pid"
    pidfile.write_text("not a number")
    assert check(tmp_path) == "DEAD"
    pidfile.write_text("999999")
    assert check(tmp_path) == "DEAD"


def test_dead_when_pid_is_some_other_process(tmp_path):
    # this pytest process is python, but not running gym_coach
    (tmp_path / "data").mkdir()
    import os
    (tmp_path / "data" / "bot.pid").write_text(str(os.getpid()))
    assert check(tmp_path) == "DEAD"


def test_alive_when_pid_is_a_gym_coach_process(tmp_path):
    (tmp_path / "data").mkdir()
    proc = subprocess.Popen([sys.executable, "-c",
                             "import time; time.sleep(60)  # -m gym_coach"])
    try:
        (tmp_path / "data" / "bot.pid").write_text(str(proc.pid))
        assert check(tmp_path) == "ALIVE"
    finally:
        proc.kill()
