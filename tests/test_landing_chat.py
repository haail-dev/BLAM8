"""Exercise the real public chat in Chromium without contacting a model."""
from pathlib import Path
import subprocess

from fastapi.testclient import TestClient

from app.main import app
from tests.test_knowledge_guidance_browser import chromium_binary


def test_public_examples_and_ordinary_questions(tmp_path):
    source = Path('src/app/static')
    page = TestClient(app).get('/').text
    assert page.index('showcase/chat.js?') < page.index('showcase/landing.js?') < page.index('/static/concierge.js?')
    assert 'showcase/chat.css?' in page
    assert 'showcase/chat.js?' not in TestClient(app).get('/login').text
    widget = page[page.index('<div id="blam8-concierge"'):].split('<script')[0]
    fixture = tmp_path / 'chat.html'
    scripts = ['showcase/businesses.js', 'showcase/chat.js', 'concierge.js']
    fixture.write_text(
        '<!doctype html><meta charset="utf-8"><body>' + widget +
        '''<script>
        const requests = [];
        window.fetch = async (url, options) => {
          if (url.endsWith('/ask-limit')) return {ok:true, json:async()=>({remaining:20,limit:20})};
          requests.push(JSON.parse(options.body));
          return {ok:true,json:async()=>({reply:"**Review** <b>this</b>",questions_remaining:19})};
        };
        </script>''' +
        ''.join('<script>' + (source / script).read_text(encoding='utf-8') + '</script>' for script in scripts) +
        '''<script>
        (async () => {
          const find = s => document.querySelector(s);
          const check = (ok, label) => { if (!ok) throw Error(label); };
          const pick = key => Blam8LandingChat.select(key, true, pick);
          pick(Object.keys(sectors)[0]);
          find('#bc-bubble').click();
          for (const [key, sample] of Object.entries(sectors)) {
            const select = find('.chat-type select');
            select.value = key;
            select.dispatchEvent(new Event('change'));
            check(find('.chat-question').textContent === sample.question, key);
            find('.chat-question').click();
            check(find('.chat-example').textContent.includes(sample.task), 'example booking');
            find('.chat-follow').click();
            check(find('#bc-messages').textContent.includes(sample.answer), 'policy');
            find('#bc-clear').click();
          }
          check(requests.length === 0, 'sample must stay local');
          find('.chat-question').click();
          find('#bc-input').value = 'Can I review replies?';
          find('#bc-form').requestSubmit();
          await new Promise(resolve => setTimeout(resolve, 25));
          check(requests.length === 1 && requests[0].question.endsWith('Can I review replies?'), 'real question');
          check(requests[0].history.length === 2 && !requests[0].history[1].example, 'plain history');
          check(find('.chat-meta summary').textContent.includes('19 questions'), 'allowance');
          check(!find('#bc-messages b') && find('#bc-messages').textContent.includes('<b>this</b>'), 'safe text');
          document.body.textContent = 'chat passed';
        })().catch(error => document.body.textContent = 'failure ' + error.message);
        </script>''', encoding='utf-8')
    result = subprocess.run([
        chromium_binary(), '--headless=new', '--no-sandbox', '--disable-gpu',
        '--disable-background-networking', '--no-first-run', '--no-proxy-server',
        '--host-resolver-rules=MAP * ~NOTFOUND', '--user-data-dir=' + str(tmp_path / 'profile'),
        '--virtual-time-budget=1000', '--dump-dom', fixture.as_uri()
    ], capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=30)
    assert result.returncode == 0, result.stderr[-1000:]
    assert '<body>chat passed</body>' in result.stdout, result.stdout[-600:]
