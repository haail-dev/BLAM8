"""Exercise the real setup shell, form and assistant across desktop breakpoints."""
from html import unescape
from pathlib import Path
import re
import subprocess

import pytest

from app import guided_setup, onboarding
from tests.test_knowledge_guidance_browser import chromium_binary
from tests.test_onboarding_app_shell import render

STATIC = Path(__file__).resolve().parents[1] / 'src/app/static'


@pytest.mark.parametrize('step', ['interview', 'charges', 'knowledge'])
def test_wide_story(tmp_path, step):
    if step == 'charges':
        page = render('/app/setup/charges', done=('records', 'diary'), template='app/crm_setup_choice.html',
                      group_choice=guided_setup.money_choice_stop(), choice_area='charges', revision=2)
    else:
        page = render('/onboarding/' + step, template='onboarding/' + step + '.html',
                      cfg={'business_brief':'We photograph weddings.'}, configured=True, **onboarding._step_ctx(step))
    page = re.sub(r'<script\b[^>]*\bsrc=[^>]*></script>|<link\b[^>]*>', '', page)
    css = '\n'.join((STATIC / name).read_text(encoding='utf8') for name in
                    ('tw.css', 'guided_setup.css', 'onboarding_story.css'))
    scripts = '\n'.join((STATIC / name).read_text(encoding='utf8') for name in
                        ('onboarding_story.js', 'onboarding_field_guide.js', 'concierge.js'))
    page = page.replace('<head>', '''<head><meta http-equiv="Content-Security-Policy"
        content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'">'''
                        + '<style>' + css + '</style><script>Object.defineProperty(screen,"availWidth",{value:1920,configurable:true});'
                          'window.addEventListener("error",event=>window.pageError=event.message)</script>')
    page = page.replace('</body>', '<script>' + scripts + '</script></body>')
    (tmp_path / 'content.html').write_text(page, encoding='utf8')
    outer = '''<!doctype html><body style="margin:0"><pre id="result">pending</pre>
      <iframe width="960" height="900" src="content.html"></iframe><script>
      const frame=document.querySelector('iframe');
      frame.onload=async()=>{
        const wait=()=>new Promise(resolve=>setTimeout(resolve,100));
        const check=(ok,message)=>{if(!ok) throw Error(message)};
        try {
          const w=frame.contentWindow,d=w.document;
          async function size(px) {frame.width=px; await wait(); w.dispatchEvent(new Event('resize')); await wait();}
          const card=d.querySelector('[data-onboarding-card]'), native=card.querySelector('form');
          const field=card.querySelector('textarea,input:not([type=hidden])');
          if(field)field.value='Keep this draft';
          check(!d.querySelector('.setup-story'),'half-screen stays compact');
          await size(1439); check(!d.body.hasAttribute('data-wide-story'),'under 75 percent');
          await size(1440);
          let track=d.querySelector('#story-track'), panel=d.querySelector('#bc-panel');
          let slot=d.querySelector('.story-slot[aria-current=step]');
          check(slot && slot.dataset.storySlot==='STEP' && slot.contains(native),'original form in the correct step');
          check(track.querySelectorAll('.story-slot').length===7 && w.document.documentElement.scrollWidth<=w.innerWidth+1,'no document overflow');
          check(!panel.classList.contains('hidden') && track.getBoundingClientRect().right <= panel.getBoundingClientRect().left+1,
                'assistant dock fit '+[panel.classList.contains('hidden'),track.getBoundingClientRect().right,panel.getBoundingClientRect().left,w.pageError]);
          const centred=()=>{const lane=track.querySelector('[data-inspected]').parentElement.getBoundingClientRect(),box=track.getBoundingClientRect();
            return Math.abs(lane.left+lane.right-box.left-box.right)<3;};
          check(centred(),'current lane centred');
          const getSlot=key=>track.querySelector('[data-story-slot="'+key+'"]');
          check(getSlot('mailbox').parentElement===getSlot('voice').parentElement,'stacked inbox and voice');
          if('STEP'!=='charges'){
            check(getSlot('records').parentElement===getSlot('charges').parentElement && getSlot('diary').parentElement.children.length===1,'stacked records and charges with separate diary');
          }
          if('STEP'==='interview'){
            const intro=d.querySelector('[data-bc-greeting]'), question=d.querySelector('[data-field-guide]');
            check(intro && question && (intro.compareDocumentPosition(question)&4),'assistant introduces itself before the question');
            const brief=card.querySelector('[name=business_brief]');brief.value='We handle enquiries on weekdays.';brief.dispatchEvent(new Event('change'));
            const notice=d.querySelector('[data-story-notice]');check(!notice.hidden,'future Knowledge cue');notice.click();
            check(getSlot('knowledge').textContent.includes(brief.value)&&centred()&&slot.contains(native),'peek shows actual draft and preserves current form');
            d.querySelector('[data-story-return]').click();
          }
          Object.defineProperty(w.screen,'availWidth',{value:1536,configurable:true});await size(1152);
          for(const toggle of track.querySelectorAll('.story-toggle')){
            toggle.click();check(centred() && slot.contains(native),'inspecting a step centres its lane without moving the form');
          }
          slot.querySelector('.story-toggle').click();
          check(!card.inert && card.getClientRects().length && (!field||field.value==='Keep this draft'),'return restores active form');
          d.querySelector('#bc-close').click(); await wait();
          check(panel.classList.contains('hidden') && !d.querySelector('#bc-bubble').classList.contains('hidden'),'close exposes B launcher');
          await size(1920); check(panel.classList.contains('hidden'),'stays closed on resize');
          d.querySelector('#bc-bubble').click(); check(!panel.classList.contains('hidden'),'B reopens same panel');
          await size(390);
          check(!d.querySelector('.setup-story') && d.querySelector('[data-onboarding-column] > [data-onboarding-card]')===card,'mobile layout restored');
          check(card.contains(native) && (!field||field.value==='Keep this draft'),'form and draft survive resize');
          document.querySelector('#result').textContent='pass';
        } catch(error){document.querySelector('#result').textContent=error.message}
      }</script>'''.replace('STEP', step)
    fixture = tmp_path / 'index.html'
    fixture.write_text(outer, encoding='utf8')
    run = subprocess.run([chromium_binary(), '--headless=new', '--no-sandbox', '--disable-gpu',
                          '--allow-file-access-from-files', '--disable-background-networking', '--force-prefers-reduced-motion',
                          '--window-size=1920,1040', '--user-data-dir=' + str(tmp_path / 'profile'),
                          '--virtual-time-budget=5000', '--dump-dom', fixture.as_uri()],
                         capture_output=True, text=True, encoding='utf8', errors='replace', timeout=40)
    result = re.search(r'<pre id="result">(.*?)</pre>', run.stdout, re.S)
    assert result and run.returncode == 0, run.stderr[-1000:]
    assert unescape(result.group(1)) == 'pass'
