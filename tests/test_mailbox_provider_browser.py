"""Exercise both provider selectors on the shipped mailbox page, without provider access."""
from html import unescape
import os
from pathlib import Path
import re
import subprocess
from types import SimpleNamespace

from jinja2 import Environment, FileSystemLoader
import pytest

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src/app/static"


@pytest.mark.parametrize("state,width", [
    ("invite", 1280), ("invite", 390), ("badcode", 390),
    ("direct", 1280), ("verified", 390), ("full", 390), ("connected", 1280),
])
def test_mailbox_provider_selection(tmp_path, state, width):
    request = SimpleNamespace(state=SimpleNamespace(tenant_id="offline", user_email="studio@example.test"),
                              url=SimpleNamespace(path="/onboarding/mailbox"),
                              query_params={"gmail": "badcode"} if state == "badcode" else {})
    env = Environment(loader=FileSystemLoader(ROOT / "src/app/templates"), autoescape=True)
    html = env.get_template("onboarding/mailbox.html").render(
        request=request, asset_rev="test", step="mailbox", stepper="mailbox", step_count=4, step_index=1,
        steps=["interview", "mailbox", "voice", "knowledge"], signer_email=request.state.user_email,
        gmail_slots=lambda: {"full": state == "full", "verified": state == "verified",
                             "remaining": 0 if state == "full" else 95, "cap": 100},
        gmail_connect_open=lambda _: state in {"verified", "direct"},
        device_sync_enabled=lambda: False, csrf_token=lambda _: "offline",
        connected=state == "connected", mailbox=request.state.user_email, same_as_login=True,
        backlog_status={"state": "not_started", "message": "Import older mail?", "retry": True})
    html = re.sub(r'<script\b[^>]*\bsrc=[^>]*>.*?</script>|<link\b[^>]*>', "", html, flags=re.S)
    css = "\n".join((STATIC / name).read_text(encoding="utf-8") for name in ["tw.css", "guided_setup.css"])
    prelude = """
      sessionStorage.clear();
      sessionStorage.setItem('blam8_concierge_onb_step:offline', 'interview');
      sessionStorage.setItem('blam8_concierge_log:offline', JSON.stringify([{role:'user',content:'Photography',
        field_selection:{step:'interview',question:'What do you do?',choices:[],answer:'Photography'}}]));
      let inviteChecks = 0;
      window.fetch = async (url, options) => {
        if (url === '/oauth/google-email-check') {
          inviteChecks++;
          await new Promise(resolve => setTimeout(resolve, 100));
          const eligible = new URLSearchParams(options.body).get('email') === 'studio@example.test';
          return {ok:true, json:async () => ({eligible})};
        }
        return {ok:false, status:503, json:async () => ({})};
      };
    """
    html = html.replace("<head>", """<head><meta http-equiv="Content-Security-Policy"
        content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'">"""
        + "<style>" + css + "</style><script>" + prelude + "</script>")
    scripts = "\n".join((STATIC / name).read_text(encoding="utf-8") for name in
                        ["onboarding_journey.js", "onboarding_field_guide.js", "concierge.js"])
    assertions = """
    document.addEventListener('DOMContentLoaded', async () => {
      const check = (ok, message) => { if (!ok) throw new Error(message); };
      const visible = el => Boolean(el?.getClientRects().length);
      const $ = selector => document.querySelector(selector);
      const later = ms => new Promise(resolve => setTimeout(resolve, ms));
      try {
        await later(30);
        if (!visible($('#bc-panel'))) $('#bc-bubble').click();
        const guide = $('[data-field-guide]');
        check(visible(guide), 'Guide mounted');
        const messages = $('#bc-messages'), earlier = messages.querySelector('.field-guide-completed');
        check(earlier?.querySelector('.field-guide-selected')?.textContent.includes('Photography'), 'Earlier answer keeps its selection');
        check(Math.abs(guide.getBoundingClientRect().top - messages.getBoundingClientRect().top) < 20, 'Current mailbox question opens at the top');
        messages.scrollTop = 0;
        check(earlier.getBoundingClientRect().top >= messages.getBoundingClientRect().top && !earlier.closest('details'), 'Scroll up to the original answer');
        const next = $('#bc-send + button');
        if (location.hash === '#connected') {
          check(visible($('[data-connected-inbox]')) && !$('[name=mailbox-provider]'), 'Connected inbox');
          check(visible($('[data-backlog-retry]')) && $('[data-onb-continue]').getAttribute('href') === '/onboarding/voice', 'Import and Continue');
          check(next.getAttribute('aria-disabled') === 'false', 'Connected Next');
        } else {
          const google = $('[data-provider-panel=google]'), microsoft = $('[data-provider-panel=microsoft]');
          const disclaimer = Array.from(google.querySelectorAll('summary')).find(el => el.textContent === 'Disclaimer');
          const chip = label => Array.from(guide.querySelectorAll('button')).find(b => b.textContent === label);
          check(next.getAttribute('aria-disabled') === 'true', 'Muted Next until connected');
          if (location.hash === '#badcode') {
            check(visible(google) && google.innerText.includes("wasn't recognised"), 'Returned error visible');
          } else {
            check(!visible(google) && !visible(microsoft) && !inviteChecks, 'Neutral start');
            chip('Microsoft').click();
            check(visible(microsoft) && !visible(google) && !inviteChecks, 'Microsoft needs no Google lookup');
          }
          $('[name=mailbox-provider][value=google]').click();
          check(chip('Google').getAttribute('aria-pressed') === 'true' && visible(google), 'Form selection updates chat');
          if (location.hash !== '#verified') {
            check(visible(disclaimer) && !disclaimer.parentElement.open, 'Google disclosure starts closed');
            disclaimer.click();
            check(disclaimer.parentElement.open && visible(disclaimer.parentElement.querySelector('p')), 'Explanation expands');
          } else check(!disclaimer, 'Verified Google has no invite warning');
          chip('Microsoft').click();
          await later(150);
          check(!visible(disclaimer) && !visible(google) && visible(microsoft.querySelector('a')), 'Switch hides even an expanded disclosure');
          check(microsoft.querySelector('a').getAttribute('href') === '/oauth/connect?provider=microsoft', 'Microsoft connection target');
          check(!guide.innerText.includes('invite') && chip('Microsoft').getAttribute('aria-pressed') === 'true', 'Late Google result cannot replace Microsoft guidance');
          chip('Google').click();
          await later(150);
          const providerHistory = Array.from(messages.querySelectorAll('.field-guide-completed'))
            .filter(row => row.querySelector('.guided-title')?.textContent === 'Who hosts your customer inbox?');
          check(providerHistory.at(-1)?.querySelector('.field-guide-selected')?.textContent === 'Selected: Google',
                'Provider choice is recorded with its original question');
          if ($('#gmail-invite-email')) {
            check(guide.innerText.includes('Your invite is ready') && !guide.querySelector('.guided-prefill'), 'Recognised invite has one next action');
            const email = $('#gmail-invite-email');
            const connect = chip('Connect Gmail');
            check(visible(connect) && connect.parentElement.previousElementSibling.textContent.includes('Your invite is ready'), 'Connect Gmail below the invite-ready message');
            let submits = 0;
            email.form.addEventListener('submit', event => {
              event.preventDefault();
              check(event.submitter === $('#gmail-invite-btn'), 'Same submitter as the form');
              submits++;
            });
            connect.click();
            check(submits === 1, 'One chat click submits the existing invite form once');
            chip('Microsoft').click();
            check(!chip('Connect Gmail'), 'Switching providers removes the Gmail action');
            chip('Google').click();
            check(!chip('Connect Gmail'), 'Await a fresh invite lookup');
            await later(150);
            check(visible(chip('Connect Gmail')), 'Confirmed invite restores the action');
            email.value = 'other@example.test'; email.dispatchEvent(new Event('input', {bubbles:true}));
            check(!chip('Connect Gmail'), 'Editing the address immediately clears the action');
            await later(650);
            check(!chip('Connect Gmail') && submits === 1, 'Unrecognised address has no chat connection action');
            email.value = ''; email.dispatchEvent(new Event('input', {bubbles:true}));
            check(visible(guide.querySelector('.guided-prefill')), 'Empty address offers a review card');
            chip('Accept').click();
            check(email.value === 'studio@example.test' && !guide.querySelector('.guided-prefill'), 'Accept fills the form only');
          } else if (location.hash === '#full') check(google.innerText.includes('temporarily full'), 'Capacity state');
          else check(visible(google.querySelector('a[href="/oauth/connect?provider=google"]')), 'Direct Google connection target');
        }
        $('#result').textContent = 'PASS';
      } catch (error) { $('#result').textContent = String(error); }
    });
    """
    page = tmp_path / "mailbox.html"
    page.write_text(html.replace("</body>", '<pre id="result">PENDING</pre><script>' +
                                 scripts + assertions + "</script></body>"), encoding="utf-8")
    binary = os.environ.get("BLAM8_TEST_CHROMIUM_BIN")
    if not binary:
        from tests.test_knowledge_guidance_browser import chromium_binary
        binary = chromium_binary()
    result = subprocess.run([binary, "--headless=new", "--no-sandbox", "--disable-gpu",
                             "--disable-background-networking", "--host-resolver-rules=MAP * ~NOTFOUND",
                             "--user-data-dir=" + str(tmp_path / "profile"), f"--window-size={width},960",
                             "--virtual-time-budget=5000", "--dump-dom", page.as_uri() + "#" + state],
                            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
    report = re.search(r'<pre id="result">(.*?)</pre>', result.stdout, re.S)
    assert result.returncode == 0 and report, result.stderr[-1500:]
    assert unescape(report.group(1)) == "PASS"
