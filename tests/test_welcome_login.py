"""The public welcome screen preserves the account and inbox boundary."""
from fastapi.testclient import TestClient

from app import auth
from app.config import settings
from app.main import app
from app.templating import templates
from tests.html_markup import markup


def test_welcome_provider_order_help_and_compact_footer(monkeypatch):
    monkeypatch.setattr(settings, 'launch_schema', True)
    monkeypatch.setitem(templates.env.globals, "launch_schema", True)
    html = TestClient(app).get('/login').text
    page = markup(html)
    assert page.one('h1').text == 'Welcome'
    assert 'Sign in or create your workspace.' in page.one('main').text
    assert [(a.attrs['href'], a.text.strip()) for a in page.one('main').find_all('a')] == [
        ('/auth/sso/google', 'Continue with Google'),
        ('/auth/sso/azure', 'Continue with Microsoft'),
    ]
    assert 'Signing in doesn’t give BLAM8 access to your inbox.' in page.one('main').text
    assert [a.attrs['href'] for a in page.one('footer').find_all('a')] == ['/privacy', '/terms']
    help_panel = page.one('nav').one('details')
    assert help_panel.one('summary').text.strip() == 'Help'
    assert f'{settings.trial_email_cap} handled emails' in help_panel.text
    assert 'same address as your login or a different one' in help_panel.text
    assert help_panel.one('a', **{'data-concierge-ask': None}).attrs['href'] == '/help'
    assert '/partner/join' not in html
    assert '/static/login.css?' in html


def test_interrupted_session_shows_escaped_error_and_respects_blocked_continue(monkeypatch):
    async def user(_token):
        return {'email': 'owner@example.test'}

    monkeypatch.setattr(auth, 'get_user', user)
    client = TestClient(app)
    client.cookies.set(auth.AT_COOKIE, 'offline')
    params = {'error': '<em>Try again</em>', 'continue_blocked': '1'}
    html = client.get('/login', params=params).text
    page = markup(html)
    assert '&lt;em&gt;Try again&lt;/em&gt;' in html
    assert page.one('p', role='alert').text == params['error']
    assert 'owner@example.test' in page.one('section', **{'data-signed-in-already': None}).text
    assert page.one('a', href='/logout')
    assert not page.find_all('form', action='/auth/continue')
    form = markup(client.get('/login').text).one('form', action='/auth/continue')
    assert form.attrs['method'] == 'post'
    assert form.one('input', name='csrf_token').attrs['value']
    assert form.one('button').text == 'Continue as owner@example.test'
