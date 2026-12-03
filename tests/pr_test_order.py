"""Order the full PR collection without selecting, duplicating or skipping tests."""
from pathlib import PurePosixPath
import subprocess


def changed(before, after):
    try:
        names = subprocess.check_output(
            ["git", "diff", "--name-only", "-z", before, after, "--"],
            stderr=subprocess.DEVNULL,
        )
    except (OSError, subprocess.CalledProcessError):
        return set()  # Missing history only affects ordering.
    return set(names.decode("utf-8", errors="replace").split("\0")) - {""}


def related_prefixes(paths):
    prefixes = set()
    for name in paths:
        path = PurePosixPath(name)
        if name.startswith("tests/replays/"):
            stem = path.stem.removesuffix("_native").removesuffix("_replay").removesuffix("_trace")
        elif name.startswith("src/"):
            stem = path.stem
        else:
            continue
        prefixes.add("test_" + stem + "_")
    return tuple(prefixes)


def prioritise(items, latest, overall):
    recent, related = related_prefixes(latest), related_prefixes(overall)

    def rank(item):
        name = item.nodeid.split("::", 1)[0]
        stem = PurePosixPath(name).stem + "_"
        if name in latest:
            return 0
        if stem.startswith(recent):
            return 1
        if name in overall:
            return 2
        return 3 if stem.startswith(related) else 4

    items.sort(key=rank)  # Stable within each group, including parametrised cases.


def pytest_collection_modifyitems(items):
    # Actions checks out a merge of the base (first parent) and PR head (second).
    prioritise(items, changed("HEAD^2~1", "HEAD^2"), changed("HEAD^1", "HEAD"))
