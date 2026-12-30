"""run_command.py of envelope-algorithm-fields-v1 must finish when the runner's command
prints bytes that are not valid UTF-8, or runs under a non-UTF-8 locale."""
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

SET = Path(__file__).resolve().parent.parent / "examples" / "conformance" / "envelope-algorithm-fields-v1"
PY = shlex.quote(sys.executable)


@pytest.mark.parametrize("stream", ["stdout", "stderr"])
def test_non_utf8_output_does_not_stop_the_run(tmp_path, stream):
    command = PY + " -c 'import sys; sys.stdin.read(); sys.%s.buffer.write(bytes([0xe9])); sys.exit(1)'" % stream
    report = tmp_path / "report.json"
    proc = subprocess.run([sys.executable, str(SET / "run_command.py"), "--command", command,
                           "--report", str(report)], capture_output=True, timeout=120)
    assert b"Traceback" not in proc.stderr
    assert proc.returncode == 1
    assert len(json.loads(report.read_text(encoding="utf-8"))["results"]) == 10


def test_reference_command_under_cp1252(tmp_path):
    env = dict(os.environ, PYTHONIOENCODING="cp1252", PYTHONUTF8="0", LC_ALL="C")
    command = PY + " " + shlex.quote(str(SET / "reference_command.py"))
    proc = subprocess.run([sys.executable, str(SET / "run_command.py"), "--command", command,
                           "--report", str(tmp_path / "report.json")], capture_output=True, timeout=120, env=env)
    assert proc.returncode == 0, proc.stdout
