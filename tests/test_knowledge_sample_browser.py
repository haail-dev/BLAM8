"""Exercise the Knowledge arrival UI with a local response and no provider access."""
import json
import os
from pathlib import Path
import re
import subprocess
from types import SimpleNamespace

from jinja2 import Environment, FileSystemLoader
import pytest

ROOT = Path(__file__).resolve().parents[1] / 'src/app'


@pytest.mark.parametrize('mode,width', [('arrival', 390), ('arrival', 1280), ('return', 390), ('retry', 1280), ('answered', 390), ('setup', 390), ('setup', 1280)])
def test_enquiry_on_arrival(tmp_path, mode, width):
    env = Environment(loader=FileSystemLoader(ROOT / 'templates'), autoescape=True)
    sample = dict(id='saved', subject='Half-day coverage', enquiry='Hello,\n\nDo you offer half days?',
                  question='How many hours are included?', approved=False)
    if mode == 'answered':
        sample.update(question='', owner_question=sample['question'], owner_answer='Four hours.',
                      reply='Our half-day coverage includes four hours.')
    context = dict(request=SimpleNamespace(state=SimpleNamespace(tenant_id='offline', user_email=''),
                                           url=SimpleNamespace(path='/onboarding/knowledge')),
                   step='knowledge', stepper='knowledge', step_count=4, step_index=3,
                   steps=['interview', 'mailbox', 'voice', 'knowledge'], csrf_token=lambda _: 'offline',
                   device_sync_enabled=lambda: False, configured=True, previous_sample={},
                   sample=sample if mode in ('return', 'answered') else {})
    if mode == 'answered':
        context.update(sources=[dict(source='Consultations', chunks=1)],
                       reviewed_setup_notes=[dict(label='Consultation length', content='Four hours.', decision='keep'),
                                             dict(label='Previous offer', content='Two hours.', decision='discard')])
    if mode == 'setup':
        context.update(setup_version='v1', setup_notes=[dict(label='Consultations', content='Consultations last one hour.')])
    html = env.get_template('onboarding/knowledge.html').render(**context)
    html = re.sub(r'<script\b[^>]*\bsrc=[^>]*>.*?</script>|<link\b[^>]*>', '', html, flags=re.S)
    css = '\n'.join((ROOT / 'static' / name).read_text(encoding='utf-8') for name in ('tw.css', 'guided_setup.css'))
    html = html.replace('<head>', """<head><meta http-equiv="Content-Security-Policy"
        content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'"><style>""" + css + '</style>')
    fragment = env.get_template('onboarding/_sample_enquiry.html').render(**dict(context, sample=sample))
    prelude = """
      sessionStorage.clear();
      let requests = 0;
      const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
      window.fetch = async (url, options) => {
        if (!String(url).endsWith('/onboarding/knowledge/sample')) return {ok:false,json:async()=>({})};
        if (options.method !== 'POST' || options.body.get('operation') !== 'ensure' ||
            options.body.get('csrf_token') !== 'offline') throw Error('Wrong request');
        requests++;
        await wait(80);
        if (location.hash === '#retry' && requests === 1) return {ok:false,json:async()=>({detail:'Please retry.'})};
        return {ok:true,text:async()=>FRAGMENT};
      };
    """.replace('FRAGMENT', json.dumps(fragment))
    assertions = """
      document.addEventListener('DOMContentLoaded', async () => {
        const check = (ok, label) => { if (!ok) throw Error(label); };
        try {
          const notes = document.querySelector('#kb-note textarea');
          notes.value = 'Unsubmitted note';
          await wait(170);
          if (location.hash === '#setup') {
            const form = document.querySelector('[data-setup-suggestions]');
            const chat = document.querySelector('#bc-messages');
            const prompt = chat.querySelector('[data-bc-greeting]');
            check(prompt.matches('.guided-question') && !prompt.querySelector('.rounded-2xl'), 'Guided opening');
            check(prompt.textContent.includes('accept, edit or reject') && !chat.querySelector('[data-bc-sample]'), 'One current question');
            const sample = document.querySelector('[data-knowledge-sample]');
            check(sample.compareDocumentPosition(notes) & Node.DOCUMENT_POSITION_FOLLOWING, 'Enquiry first');
            check(document.querySelector('#site-url').compareDocumentPosition(form) & Node.DOCUMENT_POSITION_FOLLOWING, 'Source inputs before suggestions');
            const button = (panel, choice) => panel.querySelector('[data-note-choice="'+choice+'"]');
            button(chat,'keep').click();
            check(button(form,'keep').getAttribute('aria-pressed') === 'true', 'Accepted from chat');
            button(form,'edit').click();
            const input = chat.querySelector('[data-setup-note] textarea');
            input.value='Consultations last 45 minutes.';
            input.dispatchEvent(new Event('input',{bubbles:true}));
            check(form.elements.text_0.value === input.value && form.elements.decision_0.value === '' && chat.querySelector('[data-submit-setup]').disabled, 'Edits need acceptance');
            button(chat,'discard').click();
            check(button(form,'discard').getAttribute('aria-pressed') === 'true', 'Rejected shown in both views');
            button(form,'keep').click();
            let submitted;
            form.addEventListener('submit', event => {
              event.preventDefault();
              submitted = new FormData(form,event.submitter);
            });
            chat.querySelector('[data-submit-setup]').click();
            check(submitted.get('decision_0') === 'keep' && submitted.get('text_0') === input.value &&
                  submitted.get('operation') === 'submit_notes' && submitted.get('version') === 'v1','Single shared submission');
            result.textContent = 'PASS';
            return;
          }
          if (location.hash === '#retry') {
            const retry = document.querySelector('#knowledge-sample-arrival button');
            check(!retry.hidden && requests === 1, 'Failure offers retry without looping');
            retry.click(); await wait(150);
          }
          check(requests === ({'#return':0,'#answered':0,'#retry':2,'#arrival':1})[location.hash], 'One automatic request per missing example');
          if (location.hash === '#answered') {
            const history = document.querySelector('#bc-messages .field-guide-completed');
            check(history && history.textContent.includes('Accepted') && history.textContent.includes('Rejected') &&
                  !history.querySelector('button'), 'Saved decisions remain readable in the thread');
            check(document.querySelector('[data-onboarding-heading]').textContent.includes('Explore') &&
                  !document.querySelector('#knowledge-more').open, 'Explore follows submission');
          }
          for (const selector of ['[data-knowledge-sample]', '[data-bc-sample]']) {
            const section = document.querySelector(selector);
            check(section.querySelector('article h2').textContent === 'Half-day coverage', 'Email subject');
            const body = section.querySelector('article > p');
            check(body.innerText.includes('Hello,\\n\\nDo you offer half days?') && getComputedStyle(body).whiteSpace === 'pre-line', 'Email paragraphs');
            check(!section.querySelector('[data-sample-question]') && !document.querySelector('[name=answer_to]'), 'Owner adds Knowledge without a quiz');
            if (location.hash === '#answered') {
              check(section.querySelector('[data-sample-reply]').innerText.includes('Our half-day coverage includes four hours.'), 'Draft based on saved answer');
              check(section.querySelector('button').textContent.includes('Approve'), 'Evidence and approval in both views');
            }
          }
          check(notes.value === 'Unsubmitted note' && !document.querySelector('[name=enquiry], [value=try]'), 'No page reload or example picker');
          result.textContent = 'PASS';
        } catch(error) {result.textContent = String(error);}
      });
    """
    scripts = '\n'.join((ROOT / 'static' / name).read_text(encoding='utf-8') for name in
                        ('knowledge_onboarding_review.js', 'onboarding_field_guide.js', 'concierge.js'))
    page = tmp_path / 'knowledge.html'
    page.write_text(html.replace('</body>', '<pre id="result">PENDING</pre><script>' + prelude +
                                 scripts + assertions + '</script></body>'), encoding='utf-8')
    binary = os.environ.get('BLAM8_TEST_CHROMIUM_BIN')
    if not binary:
        from tests.test_knowledge_guidance_browser import chromium_binary
        binary = chromium_binary()
    run = subprocess.run([binary, '--headless=new', '--no-sandbox', '--disable-gpu', '--disable-background-networking',
                          '--host-resolver-rules=MAP * ~NOTFOUND', '--user-data-dir=' + str(tmp_path / 'profile'),
                          f'--window-size={width},900', '--virtual-time-budget=3000', '--dump-dom', page.as_uri() + '#' + mode],
                         capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=30)
    result = re.search(r'<pre id="result">(.*?)</pre>', run.stdout, re.S)
    assert run.returncode == 0 and result, run.stderr[-1000:]
    assert result.group(1) == 'PASS'
