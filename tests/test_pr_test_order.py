from types import SimpleNamespace

from tests import pr_test_order as order


def test_changed_first_preserves_every_case_and_order_within_groups():
    items = [SimpleNamespace(nodeid=name) for name in (
        "tests/test_other.py::test_a", "tests/test_older.py::test_b",
        "tests/test_ledger.py::test_c", "tests/test_setup_browser.py::test_d[phone]",
        "tests/test_latest.py::test_e", "tests/test_setup_browser.py::test_d[tablet]",
        "tests/test_other.py::test_f",
    )]
    original = items.copy()
    latest = {"tests/test_latest.py", "tests/replays/setup_native.mjs"}
    order.prioritise(items, latest, latest | {"tests/test_older.py", "src/app/ledger.py"})
    assert items == [original[i] for i in (4, 3, 5, 1, 2, 0, 6)]


def test_missing_history_preserves_collection(monkeypatch):
    def unavailable(*args, **kwargs):
        raise FileNotFoundError

    monkeypatch.setattr(order.subprocess, "check_output", unavailable)
    items = [SimpleNamespace(nodeid=name) for name in ("z.py::test_z", "a.py::test_a")]
    original = items.copy()
    order.pytest_collection_modifyitems(items)
    assert items == original
