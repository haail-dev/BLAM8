"""Real browser layout and event-driven history, without a tenant or service."""
from pathlib import Path
import subprocess


def test_native_history_preserves_reading_and_only_refreshes_on_changes():
    result = subprocess.run(
        ["node", "tests/replays/concierge_history_native.mjs"],
        cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True, timeout=90,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "1440px PASS" in result.stdout and "390px PASS" in result.stdout


def test_workspace_event_reads_wait_for_busy_and_inflight_work():
    result = subprocess.run(
        ["node", "tests/replays/device_sync_refresh.mjs"],
        cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True, timeout=15,
    )
    assert result.returncode == 0, result.stdout + result.stderr
