"""Check the compact header against the real pages, including live update targets."""
import re

from fastapi.testclient import TestClient

from app.main import app
from tests.html_markup import markup
from tests.test_diary_tour_render import client as diary_client
from tests.test_home_dashboard import Env, client as home_client
from tests.test_inbox_mobile_chips import _env as inbox_env
from tests.test_thread_decision import ROW, _env as thread_env, client as thread_client


def header(response, title):
    assert response.status_code == 200
    assert response.text.count('/static/ribbon.js?') == 1
    page = markup(response.text)
    assert page.one('h1', id='app-heading').text.strip() == title
    intro = page.one('div', **{'class': 'workspace-intro'})
    assert intro.one('strong', **{'aria-hidden': 'true'}).text.strip() == title
    meta = intro.one('div', **{'class': 'workspace-meta'})
    meta.one('blam8-ribbon', **{'aria-hidden': 'true'})
    return meta.one('span')


def test_today_and_inbox_use_separate_text_and_decoration(home_client, monkeypatch):
    Env(monkeypatch)
    date = header(home_client.get('/app/'), 'Today')
    assert re.fullmatch(r'\w{3} \d{1,2} \w+', date.text)
    inbox_env(monkeypatch)
    count = header(home_client.get('/app/conversations'), 'Inbox')
    assert 'data-inbox-total' in count.attrs
    assert count.text.endswith(' awaiting review')


def test_diary_keeps_month_update_target(diary_client):
    month = header(diary_client.get('/app/diary'), 'Diary')
    assert 'data-current-month' in month.attrs and month.text.strip()


def test_thread_ribbon_stays_in_the_decision_card(thread_client, monkeypatch):
    thread_env(monkeypatch, [dict(ROW, draft_reply='Thanks for getting in touch.',
                                  draft_sources=[{'source': 'Opening hours', 'similarity': 0.89}])])
    page = markup(thread_client.get('/app/conversations/view?contact=sam@x.co').text)
    page.one(id='stage-decision').one('blam8-ribbon', **{'aria-hidden': 'true'})
    assert not page.find_all('div', **{'class': 'workspace-intro'})


def test_login_keeps_logo_in_front_of_decorative_ribbon():
    page = markup(TestClient(app).get('/login').text)
    art = page.one('div', **{'class': 'ribbon', 'aria-hidden': 'true'})
    assert art.one('blam8-ribbon').start < art.one('span', **{'data-assistant-glass-logo': 'large'}).start
