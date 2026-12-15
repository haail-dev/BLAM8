"""The public example is isolated. Workspace actions use existing tenant routes."""
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app
from tests.test_home_dashboard import Env, client

STATIC = Path("src/app/static/showcase")


def test_public_examples_use_local_media_and_the_current_catalogue():
    c = TestClient(app)
    r = c.get("/?business=wedding-venues")
    assert r.status_code == 200
    assert 'id="sample-page"' in r.text and 'id="choices"' in r.text
    assert 'id="business"' in r.text and 'src="/static/showcase/businesses.js?' in r.text
    assert 'data-product-plan="email"' in r.text and 'CRM' in r.text
    assert 'id="thread-live"' not in r.text and '/app/drafts/' not in r.text
    assert r.headers['x-frame-options'] == 'DENY'
    for stem in ('Boarding', 'Viewings'):
        assert (STATIC / (stem + '.vtt')).read_text(encoding='utf-8').startswith('WEBVTT')
        media = c.get('/static/showcase/' + stem + '.mp4', headers={'Range': 'bytes=0-31'})
        assert media.status_code == 206 and b'ftyp' in media.content


def test_workspace_uses_the_real_queue_and_has_no_demo_data(client, monkeypatch):
    Env(monkeypatch)
    html = client.get('/app/').text
    assert 'data-workspace="home"' in html
    assert 'data-more-menu' in html and 'data-pin="money"' in html
    assert 'Needs you' in html and 'Review reply' in html
    assert 'class="action-primary"' in html and '/app/conversations/view?contact=' in html
    assert 'sample-page' not in html and 'businesses.js' not in html


def test_avatar_escapes_names_and_supports_blank_values():
    from app.main import templates
    avatar = templates.env.get_template('app/_avatar.html').module.avatar
    assert '&lt;B' in avatar('<example B')
    assert '>JD<' in avatar('jo.dean@example.com')
    assert 'person-mark' in avatar(' ')
