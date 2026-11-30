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


@pytest.mark.parametrize('step', ['interview', 'mailbox', 'charges', 'knowledge'])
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
          const card=d.querySelector('[data-onboarding-card]'), native=card.querySelector('form,fieldset');
          const field=card.querySelector('textarea,input:not([type=hidden])');
          if(field)field.value='Keep this draft';
          check(!d.querySelector('.setup-story'),'half-screen stays compact');
          await size(1439); check(!d.body.hasAttribute('data-wide-story'),'under 75 percent');
          await size(1440);
          let track=d.querySelector('#story-track'), panel=d.querySelector('#bc-panel');
          let slot=d.querySelector('.story-slot[aria-current=step]');
          check(slot && slot.dataset.storySlot==='STEP' && slot.contains(native),'original form in the correct step');
          check(track.querySelectorAll('[data-story-slot]').length===7 && w.document.documentElement.scrollWidth<=w.innerWidth+1,'no document overflow');
          check(!panel.classList.contains('hidden') && track.getBoundingClientRect().right <= panel.getBoundingClientRect().left+1,
                'assistant dock fit '+[panel.classList.contains('hidden'),track.getBoundingClientRect().right,panel.getBoundingClientRect().left,w.pageError]);
          const past=track.querySelector('.story-past'),future=track.querySelector('.story-future');
          const previous=past.querySelectorAll('.story-toggle').length,upcoming=future.querySelectorAll('.story-toggle').length;
          check(previous+upcoming===6 && past.hidden===!previous && future.hidden===!upcoming,'all inactive steps are listed exactly once');
          if('STEP'==='mailbox')check(previous===1 && upcoming===5,'only About you precedes inbox');
          for(const width of [1920,1728,1536]){
            await size(width);
            const form=slot.getBoundingClientRect(),p=past.getBoundingClientRect(),f=future.getBoundingClientRect();
            if(upcoming)check(f.left>=form.right-1,'coming up on the right at '+width);
            if(previous && width===1920)check(p.right<=form.left+1,'previous on the left at full width');
            if(previous && width<1920)check(p.left>=form.right-1 && (!upcoming || p.top>=f.bottom-1),'previous below coming up at '+width);
            if(!previous)check(Math.abs(form.left-track.getBoundingClientRect().left)<2,'first form starts on left');
            check(w.document.documentElement.scrollWidth<=w.innerWidth+1,'fits at '+width);
          }
          if('STEP'==='interview'){
            const input=d.querySelector('#bc-input'),send=d.querySelector('#bc-send');
            input.value='My answer';input.dispatchEvent(new Event('input',{bubbles:true}));
            check(send.textContent==='Next' && send.getAttribute('aria-label')==='Next' && send.getBoundingClientRect().width<90,'typed answer keeps compact Next');
            input.value='';input.dispatchEvent(new Event('input',{bubbles:true}));
            const intro=d.querySelector('[data-bc-greeting]'), question=d.querySelector('[data-field-guide]');
            check(intro && question && (intro.compareDocumentPosition(question)&4),'assistant introduces itself before the question');
            const brief=card.querySelector('[name=business_brief]');brief.value='We handle enquiries on weekdays.';brief.dispatchEvent(new Event('change'));
            const notice=d.querySelector('[data-story-notice]');check(!notice.hidden,'future Knowledge cue');notice.click();
            check(track.querySelector('.story-preview').innerText.includes(brief.value)&&slot.contains(native)&&!card.getClientRects().length,'peek shows actual draft and preserves current form');
            d.querySelector('[data-story-return]').click();
          }
          Object.defineProperty(w.screen,'availWidth',{value:1536,configurable:true});await size(1152);
          for(const toggle of track.querySelectorAll('.story-list .story-toggle')){
            toggle.click();check(!track.querySelector('.story-preview').hidden && slot.contains(native),'peek preserves live form');
          }
          track.querySelector('[data-story-return]').click();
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
