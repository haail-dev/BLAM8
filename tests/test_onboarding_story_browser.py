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
                        ('onboarding_story.js', 'concierge.js'))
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
          check(track.querySelectorAll('.story-slot').length===7 && track.scrollWidth<=track.clientWidth+1,'seven cards fit without horizontal scrolling');
          check(!panel.classList.contains('hidden') && track.getBoundingClientRect().right <= panel.getBoundingClientRect().left+1,
                'assistant dock fit '+[panel.classList.contains('hidden'),track.getBoundingClientRect().right,panel.getBoundingClientRect().left,w.pageError]);
          check(Math.abs(slot.getBoundingClientRect().height-track.querySelector('[data-story-slot=diary]').offsetHeight)>5,'cards fit content');
          check(track.querySelectorAll('.story-links path[marker-end]').length===6,'path connects seven steps');
          check(slot.getBoundingClientRect().left>=track.getBoundingClientRect().left-1 &&
                slot.getBoundingClientRect().right<=track.getBoundingClientRect().right+1,'active step in view');
          const toggles=Array.from(track.querySelectorAll('.story-toggle'));
          check(slot.querySelector('.story-toggle').getAttribute('aria-expanded')==='true','opens current step on arrival');
          const rect=i=>toggles[i].getBoundingClientRect();
          check(rect(0).top<rect(1).top && rect(1).top<rect(2).top && rect(2).right<rect(3).left &&
                rect(3).top>rect(4).top && rect(4).right<rect(5).left && rect(5).top<rect(6).top,'down, across, up, across and down');
          Object.defineProperty(w.screen,'availWidth',{value:1536,configurable:true});
          await size(1152);
          for(const toggle of toggles){
            toggle.click();
            const shown=track.querySelectorAll('.story-detail:not([hidden])');
            check(shown.length===1 && shown[0].id===toggle.getAttribute('aria-controls'),'one expanded card');
            check(toggles.every((button,i)=>rect(i).left>=0 && rect(i).right<=panel.getBoundingClientRect().left &&
                  rect(i).bottom<=w.innerHeight),'all seven headers remain visible');
            check(track.scrollWidth<=track.clientWidth+1 && slot.contains(native),'inspecting steps preserves form and width');
          }
          if('STEP'==='knowledge'){
            toggles[0].click();
            check(track.querySelector('.story-detail:not([hidden])').textContent.includes('We photograph weddings.'),'previous setup details');
          }
          slot.querySelector('.story-toggle').click();
          check(card.getClientRects().length && (!field||field.value==='Keep this draft'),'reopening restores draft');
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
