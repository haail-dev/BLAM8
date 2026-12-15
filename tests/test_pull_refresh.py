"""Pull-to-refresh behaviour shared by the landing page and the app."""
import io
import re
import glob

from tests.html_markup import markup

SCRIPT = "src/app/static/pull_refresh.js"
LANDING = "src/app/templates/landing.html"
APP_BASE = "src/app/templates/app/base.html"
TAG = '<script src="/static/pull_refresh.js?v={{ asset_rev }}" defer></script>'


def _read(p):
    return io.open(p, encoding="utf-8").read()


def _shells():
    """Every template that is a whole document (owns <html>), bar the shared
    head fragment and the offline page (which has its own pin below)."""
    out = []
    for p in sorted(glob.glob("src/app/templates/**/*.html", recursive=True)):
        s = _read(p)
        # This intermediate document immediately posts to the active settings page.
        if p.replace("\\", "/") == "src/app/templates/app/guided_setup.html":
            assert 'action="/app/setup/guide"' in s and 'document.forms[0].requestSubmit()' in s
            continue
        if "<html" in s and "_theme_head" not in p and not p.endswith("offline.html"):
            out.append(p.replace("\\", "/"))
    return out


def test_every_shell_loads_the_pull():
    shells = _shells()
    assert len(shells) >= 13, shells
    missing = [p for p in shells if TAG not in _read(p)]
    assert not missing, "shells without the pull: " + ", ".join(missing)


def test_scrolling_landing_inherits_the_shared_pull():
    landing = _read(LANDING)
    assert '{% extends "base.html" %}' in landing
    assert "{% block pull_refresh %}" not in landing
    assert 'data-pull-bar' in landing
    assert 'data-pull-refresh="off"' in landing
    assert "{% block pull_refresh %}" + TAG + "{% endblock %}" in _read("src/app/templates/base.html")
    js = _read(SCRIPT)
    assert "var PULL_MAX = 60, PULL_FIRE = 60, RESIST = 0.5;" in js
    for words in ("'Pull to refresh'", "'Release to refresh'", "'Refreshing'"):
        assert words in js
    assert "window.location.reload()" in js


def test_the_pull_waits_for_every_scroller_to_be_at_its_top():
    js = _read(SCRIPT)
    walk = re.search(r"function atTop\(el\) \{(.*?)\n  \}", js, re.S)
    assert walk, "no atTop walk"
    assert "el.parentElement" in walk.group(1) and "scrollTop > 1" in walk.group(1)
    assert "window.scrollY" in walk.group(1)
    # …checked both when the finger lands and again as it moves.
    assert js.count("!atTop(") >= 2


def test_the_top_bar_is_a_handle_that_works_from_anywhere():
    js = _read(SCRIPT)
    assert "closest('[data-pull-bar]')" in js
    assert "if (!fromBar && !atTop(t)) return;" in js


def test_a_sideways_drag_is_not_a_pull():
    """The inbox rows swipe, the dock rail scrolls sideways."""
    js = _read(SCRIPT)
    assert "Math.abs(dx) > SLOP && Math.abs(dx) > Math.abs(dy)" in js


def test_the_browsers_own_pull_is_off_so_there_is_one_pull():
    js = _read(SCRIPT)
    assert "html, body { overscroll-behavior-y: none; }" in js
    assert "[data-pull-root] > main { overscroll-behavior-y: none; }" in js


def test_the_app_shell_says_what_moves_and_what_the_handle_is():
    base = _read(APP_BASE)
    assert '<div class="h-full flex flex-col" data-pull-root>' in base
    assert '<header id="app-bar"' in base
    bar = base[base.index('<header id="app-bar"'):]
    assert "data-pull-bar" in bar[:bar.index(">")]
    # The gap the pull opens is the body's canvas (slate-100, dark in dark mode),
    # not the html's navy: the label keeps the landing's slate ink.
    assert "--pull-refresh-ink" not in base
    assert TAG in base


def _assert_shell_drag_opt_outs(source):
    shell = markup(source)
    for attrs in ({'id': 'menu'}, {'aria-label': 'Diary rail'}, {'aria-label': 'Primary'}):
        assert shell.one(**attrs).attrs.get('data-pull-refresh') == 'off', attrs


def test_what_owns_its_own_drag_or_is_not_the_page_opts_out():
    js = _read(SCRIPT)
    assert """closest('[data-pull-refresh="off"]')""" in js
    off = 'data-pull-refresh="off"'
    base = _read(APP_BASE)
    _assert_shell_drag_opt_outs(base)
    stage = _read("src/app/templates/app/_thread.html")
    tag = stage[stage.index('<div id="thread-stage"'):]
    assert off in tag[:tag.index(">")], "the thread's stage pulls history, not the page"
    cx = _read("src/app/templates/_concierge.html")
    tag = cx[cx.index('<div id="blam8-concierge"'):]
    assert off in tag[:tag.index(">")]


def test_the_offline_page_has_the_pull_from_the_cache():
    offline = _read("src/app/templates/offline.html")
    assert '<script src="/static/pull_refresh.js" defer></script>' in offline
    sw = _read("src/app/static/sw.js")
    pre = sw[sw.index("const PRECACHE = ["):sw.index("];", sw.index("const PRECACHE = ["))]
    assert "'/static/pull_refresh.js'" in pre


def test_a_reload_that_never_comes_gives_the_page_back():
    js = _read(SCRIPT)
    assert "var STUCK = 10000;" in js
    assert "e.persisted" in js, "a page back from the bfcache must not be mid-pull"


def test_the_concierge_bar_pulls_its_card_and_reopens_after_the_reload():
    """Kris 2026-09-23: the Concierge's bar refreshes too. The modal opts out
    of the page's pull, but its own bar is a handle inside it: the card comes
    down, and the reload lands back in the Concierge."""
    js = _read(SCRIPT)
    assert "if (off && !(bar && off.contains(bar))) return;" in js
    assert "handle.getAttribute('data-pull-moves')" in js
    assert "handle.getAttribute('data-pull-reopen')" in js
    base = _read(APP_BASE)
    tag = base[base.index('<header id="cz-head"'):]
    tag = tag[:tag.index(">")]
    assert 'data-pull-bar data-pull-moves="#cz-card" data-pull-reopen="concierge"' in tag
    modal = base[base.index('<div id="cz-modal"'):]
    assert 'data-pull-refresh="off"' in modal[:modal.index(">")]   # the page's pull stays out
    panel = _read("src/app/static/concierge_panel.js")
    assert "location.hash === '#concierge'" in panel                 # ...and reopens it
