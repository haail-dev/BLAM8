"""Native shipped Voice and Assistant controls, with only HTTP responses stubbed."""
from html import unescape
import json
from pathlib import Path
import re
import subprocess
from types import SimpleNamespace

import pytest
from jinja2 import Environment, FileSystemLoader
from app import onboarding, voice_completion
from tests.test_knowledge_guidance_browser import chromium_binary

ROOT=Path(__file__).resolve().parents[1]


@pytest.mark.parametrize('theme',['light','dark'])
@pytest.mark.parametrize('width',[390,1440])
@pytest.mark.parametrize('step',['voice','interview'])
def test_guided_field_choices_history_and_save(tmp_path,theme,width,step):
    env=Environment(loader=FileSystemLoader(ROOT/'src/app/templates'),autoescape=True)
    request=SimpleNamespace(state=SimpleNamespace(tenant_id='offline',user_email='owner@example.test'),url=SimpleNamespace(path='/onboarding/'+step))
    html=env.get_template('onboarding/'+step+'.html').render(**onboarding._step_ctx(step),
        request=request,asset_rev='offline',cfg={},profile=None,learning_status='manual',
        voice_required=voice_completion.REQUIRED,csrf_token=lambda request:'offline',device_sync_enabled=lambda:False,
        onboarding_identity=lambda request:{'mailbox':None,'same':False})
    html=re.sub(r'<script\b[^>]*\bsrc=[^>]*>.*?</script>','',html,flags=re.S)
    html=re.sub(r'<link\b[^>]*>','',html)
    html=html.replace('<head>','<head><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; script-src \'unsafe-inline\'">'
        +'<style>'+(ROOT/'src/app/static/tw.css').read_text()+(ROOT/'src/app/static/guided_setup.css').read_text()+'</style>')
    prelude='''
    document.documentElement.dataset.theme=THEME;
    sessionStorage.clear();
    if (location.hash === '#voice') {
      sessionStorage.setItem('blam8_concierge_onb_step:offline','mailbox');
      sessionStorage.setItem('blam8_concierge_log:offline', JSON.stringify([
        {role:'user', content:'Manage bookings',field_selection:{step:'interview',question:'What would you like BLAM8 to help with?',
          choices:['Answer enquiries','Manage bookings','Follow up quotes'],answers:['Manage bookings'],answer:'Manage bookings'}},
        {role:'user',content:'Google',field_selection:{step:'mailbox',question:'Who hosts your customer inbox?',
          choices:['Google','Microsoft'],answer:'Google'}},
        {role:'user',content:'Just a typed reply'}
      ]));
    }
    var posts=0;
    window.fetch=async function(url,options){
      if(String(url).includes('/concierge/onboard') && JSON.parse(options.body).question==='I am unsure')
        return {ok:true,json:async()=>({reply:'Tell me about a typical customer.',form_fill:{}})};
      if(String(url).includes('/concierge/onboard'))return {ok:true,json:async()=>({reply:'Review your suggested values.',
        form_fill:location.hash==='#interview'?{industry:'Design',business_name:'Studio',business_brief:'Graphic design for shops',goals:'Handle enquiries',website:'studio.example'}:{agent_name:'Office team',tone:'Warm and professional',sign_off:'Kind regards, The team',voice_notes:'Short paragraphs'},ready_to_advance:true})};
      posts++;return {ok:false,status:503,json:async()=>({detail:'Synthetic save failure'})};
    };
    '''.replace('THEME',json.dumps(theme))
    scripts='\n'.join((ROOT/'src/app/static'/name).read_text(encoding='utf-8') for name in ['onboarding_journey.js','onboarding_field_guide.js','voice_completion.js','concierge.js'])
    assertions=r'''
    document.addEventListener('DOMContentLoaded',async function(){
      const failures=[];const check=(v,m)=>{if(!v)failures.push(m)};
      const wait=()=>new Promise(r=>setTimeout(r,50));
      try{
        await wait();
        if (!document.getElementById('bc-panel').getClientRects().length) document.getElementById('bc-bubble').click();
        if(location.hash==='#interview'){
          const form=document.getElementById('interview-form'),guide=()=>document.querySelector('[data-field-guide]');
          const pick=(root,label)=>Array.from(root.querySelectorAll('button')).find(b=>b.textContent===label).click();
          const next=document.querySelector('#bc-send + button');
          const page=form.querySelector('[data-onb-continue]');
          check(!page.getClientRects().length && next.getClientRects().length && next.classList.contains('opacity-50'),'Only muted Next is visible on an empty form');
          check(guide().closest('#bc-panel') && form.closest('main'),'Separate assistant and form');
          check(guide().innerText.includes('type of business') && next.getAttribute('aria-disabled')==='true','First question and gate');
          const intro=document.querySelector('[data-bc-greeting]');
          check(intro && !intro.closest('details') && intro.textContent.includes('customer inbox'),'Visible overview');
          const saveNote='Continue saves your answers.';
          const messages=document.getElementById('bc-messages'),input=document.getElementById('bc-input');
          check(intro.textContent.includes('answer here or edit the form') && !guide().textContent.includes('enter it in the form'),'Answer instructions appear in the introduction');
          input.value='I am unsure';input.dispatchEvent(new Event('input',{bubbles:true}));
          document.getElementById('bc-form').dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));
          for(let i=0;i<30 && !messages.textContent.includes('Tell me about a typical customer.');i++)await wait();
          check(messages.textContent.includes('Tell me about a typical customer.') && !messages.textContent.includes(saveNote) && !messages.textContent.includes('Form edits are for review') && !guide().querySelector('[data-field-suggestion]'),'An ordinary reply has no review card or save notice');
          form.elements.industry.value='Design';form.elements.industry.dispatchEvent(new Event('input',{bubbles:true}));
          next.click();
          check(guide().textContent.includes('What name') && document.querySelector('#bc-form [role=status]').textContent.includes('Business name'),'Next names the missing field');
          form.elements.industry.value='';form.elements.industry.dispatchEvent(new Event('input',{bubbles:true}));
          input.value='I run Studio. Our business type is Design. We do graphic design for shops. Handle enquiries for us.';
          input.dispatchEvent(new Event('input',{bubbles:true}));
          document.getElementById('bc-form').dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));
          for(let i=0;i<30 && !guide().querySelector('[data-field-suggestion]');i++)await wait();
          check(form.elements.industry.value==='Design' && form.elements.business_name.value==='Studio' && form.elements.goals.value==='Handle enquiries','One message fills all verbatim answers');
          const brief=()=>guide().querySelector('[data-field-suggestion="business_brief"]');
          const website=guide().querySelector('[data-field-suggestion="website"]');
          check(!form.elements.business_brief.value && brief() && website && guide().querySelectorAll('[data-field-suggestion]').length===2,'The rewritten brief and suggested website await review');
          check(Array.from(brief().querySelectorAll('button'),b=>b.textContent).join(',')==='Edit,Accept','A required suggestion has only Edit and Accept');
          pick(website,'Leave');
          check(!page.getClientRects().length,'Continue stays hidden until the brief is accepted');
          check(getComputedStyle(guide().querySelector('[data-field-suggestion]')).borderTopStyle==='solid' && guide().textContent.includes(saveNote),'Pending suggestions have a bordered card and save notice');
          next.click();check(document.querySelector('#bc-form [role=status]').textContent.includes('Accept'),'Review blocks Next');
          pick(brief(),'Edit');
          const editor=brief().querySelector('textarea');
          editor.value='  ';editor.dispatchEvent(new Event('input',{bubbles:true}));
          pick(brief(),'Accept');
          check(brief() && !form.elements.business_brief.value && next.getAttribute('aria-disabled')==='true' && !page.getClientRects().length,'A blank edit cannot resolve or skip the required answer');
          editor.value='Graphic design for shops';editor.dispatchEvent(new Event('input',{bubbles:true}));
          pick(brief(),'Accept');
          check(form.elements.business_brief.value==='Graphic design for shops' && !form.elements.website.value && next.getAttribute('aria-disabled')==='false','Optional website does not block a complete form');
          check(page.getClientRects().length && !page.disabled,'Continue is available with all four answers');
          check(!messages.textContent.includes(saveNote) && !guide().querySelector('[data-field-suggestion]'),'Resolving the last card removes the save notice');
          form.elements.goals.value='  ';form.elements.goals.dispatchEvent(new Event('input',{bubbles:true}));
          check(!page.getClientRects().length && next.getClientRects().length && next.classList.contains('opacity-50'),'Clearing a required answer hides Continue and mutes Next');
          const confirm=()=>Array.from(guide().querySelectorAll('button')).find(b=>b.textContent==='Use selected goals');
          check(confirm().disabled,'Empty selection cannot be confirmed');
          pick(guide(),'Manage bookings');pick(guide(),'Manage bookings');
          check(confirm().disabled && !form.elements.goals.value.trim(),'Deselecting the only goal leaves the draft empty');
          pick(guide(),'Follow up quotes');pick(guide(),'Answer enquiries');pick(guide(),'Manage bookings');pick(guide(),'Manage bookings');
          next.click();
          check(guide().querySelectorAll('[aria-pressed=true]').length===2 && !form.elements.goals.value.trim() && document.querySelector('#bc-form [role=status]').textContent.includes('Use selected goals'),'Multiple selections stay on the question until confirmed');
          pick(guide(),'Use selected goals');
          check(form.elements.goals.value==='Answer enquiries, Follow up quotes' && !page.disabled,'Confirmed goals fill one editable answer');
          document.getElementById('bc-close').click();document.getElementById('bc-bubble').click();
          const history=document.querySelectorAll('.field-guide-completed');
          check(history.length===2 && history[1].textContent.includes('What would you like') && Array.from(history[1].querySelectorAll('.field-guide-selected'),option=>option.textContent).join('|')==='Selected: Answer enquiries|Selected: Follow up quotes','Selected goals stay together in history when reopened');
          let submits=0;form.addEventListener('submit',e=>{e.preventDefault();submits++});next.click();
          check(submits===1,'Next uses the interview form');
        }else{
        const form=document.getElementById('voice-form'),page=form.querySelector('[data-onb-continue]');
        const panel=()=>document.querySelector('#bc-send + button');
        const press=(parent,label)=>Array.from(parent.querySelectorAll('button')).find(b=>b.textContent===label).click();
        check(page.disabled && panel() && panel().getAttribute('aria-disabled')==='true','Empty: both Continue controls disabled');
        ['agent_name','tone','sign_off'].forEach(k=>{form.elements[k].value=' \n\t ';form.elements[k].dispatchEvent(new Event('input',{bubbles:true}));});
        check(page.disabled && panel().getAttribute('aria-disabled')==='true','Whitespace: both Continue controls disabled');
        form.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));await wait();
        check(posts===0,'Whitespace cannot reach save transport');
        const guide=()=>document.querySelector('[data-field-guide]');
        const pending=key=>guide().querySelector('[data-field-suggestion="'+key+'"]');
        check(form.closest('main') && guide().closest('#bc-panel'),'Form and guide keep separate panels');
        press(guide(),'Friendly and casual');
        check(form.elements.tone.value==='Friendly and casual' && !pending('tone'),'One click fills the exact tone');
        check(guide().textContent.includes('call itself') && posts===0,'Choice advances to name without saving');
        document.getElementById('bc-close').click();document.getElementById('bc-bubble').click();
        const history=document.querySelectorAll('.field-guide-completed'),answered=history[2];
        const messages=document.getElementById('bc-messages');
        check(Math.abs(guide().getBoundingClientRect().top-messages.getBoundingClientRect().top)<20,'Current Voice question opens at the top');
        messages.scrollTop=0;
        check(history[0].querySelector('.guided-title').textContent.includes('BLAM8 to help') &&
          history[0].querySelector('.field-guide-selected').textContent==='Selected: Manage bookings' &&
          history[1].querySelector('.field-guide-selected').textContent==='Selected: Google' &&
          !history[0].closest('details') && !history[0].querySelector('button'),'Earlier selections remain read-only with their own questions');
        check(Array.from(messages.querySelectorAll('[data-bc-role=user]')).some(row=>row.textContent==='Just a typed reply'),'Typed history stays text');
        check(history.length===3 && answered.innerText.includes('How should your replies sound?'),'Question survives reopening the dock');
        check(answered.querySelectorAll('.field-guide-option').length===3 && answered.querySelector('.field-guide-selected').textContent.includes('Friendly and casual') && !answered.querySelector('button'),'Selected answer in read-only original choices');
        check(!Array.from(document.querySelectorAll('[data-bc-role=user]')).some(b=>b.textContent==='Friendly and casual'),'No duplicate answer bubble');
        const input=document.getElementById('bc-input');input.value='Use Office team, warm and professional, Kind regards, The team.';
        input.dispatchEvent(new Event('input',{bubbles:true}));
        check(panel().hidden && document.getElementById('bc-send').style.display!=='none','Typing switches to Send');
        document.getElementById('bc-form').dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));
        for(let i=0;i<30 && !pending('agent_name');i++)await wait();
        check(!form.elements.agent_name.value.trim(),'Typed proposal waits for review');
        panel().click();check(document.querySelector('#bc-form [role=status]').textContent.includes('Accept'),'Pending Next explains');
        check(!Array.from(pending('tone').querySelectorAll('button')).some(b=>b.textContent==='Leave'),'Required tone replacement cannot be skipped');
        press(pending('voice_notes'),'Leave');press(pending('tone'),'Accept');press(pending('agent_name'),'Accept');
        press(pending('sign_off'),'Edit');
        const edit=pending('sign_off').querySelector('textarea');
        edit.value='See you soon';edit.dispatchEvent(new Event('input',{bubbles:true}));
        press(pending('sign_off'),'Accept');
        check(form.elements.tone.value==='Warm and professional' && form.elements.agent_name.value==='Office team' && form.elements.sign_off.value==='See you soon','Typed suggestions keep their separate review actions');
        check(!page.disabled && panel() && panel().getAttribute('aria-disabled')==='false','Valid required fields: both Continue controls enabled');
        check(form.elements.voice_notes.value==='','Extra voice notes optional');
        panel().click();await wait();
        check(posts===1,'Assistant Continue uses one real form save');
        check(form.elements.agent_name.value==='Office team' && !page.disabled,'Failed save preserves edits and permits retry');
        check(document.getElementById('voice-completion-status').textContent.includes('could not be saved'),'Failure explanation visible');
        check(!Array.from(document.querySelectorAll('a,button')).some(e=>e.textContent.trim()==='Skip'),'No Voice Skip');
        check(document.documentElement.scrollWidth<=innerWidth+1,'No horizontal overflow');
        document.getElementById('bc-close').click();form.elements.tone.focus();
        check(getComputedStyle(form.elements.tone).outlineStyle!=='none' || getComputedStyle(form.elements.tone).boxShadow!=='none','Keyboard focus visible');
        }
      }catch(e){failures.push(e.stack || String(e));}
      const out=document.getElementById('voice-result');out.textContent=JSON.stringify({failures,width:innerWidth});
    });
    '''
    page=tmp_path/'content.html'
    page.write_text(html.replace('</body>','<pre id="voice-result">PENDING</pre><script>'+prelude+scripts+assertions+'</script></body>'),encoding='utf-8')
    frame=tmp_path/'frame.html'
    frame.write_text('<!doctype html><style>body{margin:0}iframe{display:block;border:0}</style>'+f'<iframe width="{width}" height="1100" src="content.html#{step}"></iframe><script>setInterval(function(){{var r=document.querySelector("iframe").contentDocument.getElementById("voice-result");if(r && r.textContent!=="PENDING" && !document.getElementById("voice-result"))document.body.appendChild(r.cloneNode(true));}},50)</script>',encoding='utf-8')
    result=subprocess.run([chromium_binary(),'--headless=new','--no-sandbox','--disable-gpu',
        '--allow-file-access-from-files','--disable-background-networking','--disable-component-update','--disable-sync',
        '--disable-default-apps','--no-first-run','--no-default-browser-check','--no-proxy-server',
        '--host-resolver-rules=MAP * ~NOTFOUND','--user-data-dir='+str(tmp_path/'profile'),
        '--virtual-time-budget=5000','--dump-dom',frame.as_uri()],capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=30)
    report=re.search(r'<pre id="voice-result"[^>]*>(.*?)</pre>',result.stdout,re.S)
    assert result.returncode==0 and report,result.stderr[-2000:]+result.stdout[-1000:]
    measured=json.loads(unescape(report.group(1)))
    assert measured['width']==width,measured
    assert not measured['failures'],measured
