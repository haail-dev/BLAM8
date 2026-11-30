"""Production acceptance/focus controllers with synthetic DOM and no browser/model."""
from pathlib import Path
import shutil
import subprocess


def test_record_scoped_feedback_replay_and_history():
    root = Path(__file__).resolve().parents[1]
    run = subprocess.run([shutil.which('node'), str(root/'tests/replays/guided_acceptance_feedback.mjs')],
                         cwd=root, capture_output=True, text=True, timeout=15)
    assert run.returncode == 0, run.stdout + run.stderr
