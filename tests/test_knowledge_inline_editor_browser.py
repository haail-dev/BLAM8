"""Real Chromium: one visible note, in-place editing, focus and review invalidation."""
from html import unescape
import json
from pathlib import Path
import re
import subprocess

import pytest
from jinja2 import Environment, FileSystemLoader
from app import knowledge_review
from tests.test_knowledge_review import context, entry
from tests.test_knowledge_guidance_browser import chromium_binary

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize('width,theme', [(390, 'dark'), (940, 'light'), (1440, 'dark')])
def test_inline_edit_keeps_one_copy_and_other_review_decisions(tmp_path, width, theme):
    ctx, row = context([entry('one', 'Request process', 'We review requests before confirming a date. ' * 10),
                        entry('two', 'Opening hours', 'We open at nine.')])
    view = knowledge_review.review_view(ctx, row, {'action_one': 'keep', 'action_two': 'keep'})
    env = Environment(loader=FileSystemLoader(ROOT/'src/app/templates'), autoescape=True)
    body = env.get_template('_knowledge_review.html').render(review=view, request={}, csrf_token=lambda _: 'offline')
    controller = (ROOT/'src/app/static/knowledge_onboarding_review.js').read_text(encoding='utf-8')
    controller += '\n' + (ROOT/'src/app/static/knowledge_guidance.js').read_text(encoding='utf-8')
    css = (ROOT/'src/app/static/tw.css').read_text(encoding='utf-8')
    script = r'''
    (async()=>{
    const failures=[],check=(v,m)=>{if(!v)failures.push(m)};
    const form=document.querySelector('form'),section=form.querySelector('[data-draft="one"]');
    const content=form.elements.content_one,heading=form.elements.label_one,preview=section.querySelector('[data-note-preview]');
    const tool=section.querySelector('[data-note-tool="edit"]'),bar=section.querySelector('.kr-toolbar');
    const visible=n=>n.getClientRects().length>0;
    check(visible(preview)&&!visible(content)&&!visible(heading),'initial readable note');
    const save=form.querySelector('button[value=save]'),hint=form.querySelector('[data-save-hint]');
    const mark=section.querySelector('[data-note-reviewed]');
    check(!save.disabled && mark.textContent==='✓ Reviewed','restored keep decision is visible');
    function decide(field,value) {
      field.value=value;
      field.dispatchEvent(new Event('change',{bubbles:true}));
    }
    decide(form.elements.action_one,'');decide(form.elements.action_two,'');
    check(mark.textContent==='Mark as reviewed' && mark.getAttribute('aria-pressed')==='false','pending has no tick');
    check(save.disabled && hint.textContent.includes('2 remaining notes'),'unreviewed batch explains disabled save');
    let requests=0;
    window.fetch=async()=>{requests++;throw Error('Unexpected request');};
    save.click();form.requestSubmit(save);await new Promise(r=>setTimeout(r,0));
    check(!requests && !location.hash && !tool.disabled,'incomplete Save stays on the page without a request');
    // Hold the real guide transport open while the owner moves ahead.
    const second=form.querySelector('[data-draft="two"]'),secondMark=second.querySelector('[data-note-reviewed]');
    const sent=[],receipts=[],replies=[];
    window.blam8KnowledgeReviewChanged=(data,choice)=>receipts.push(choice.label);
    window.fetch=(url,options)=>new Promise(resolve=>{
      check(url.endsWith('/guide'),'only checkpoint requests');
      sent.push(JSON.parse(options.body).form);
      replies.push(resolve);
    });
    const settle=()=>new Promise(r=>setTimeout(r,0));
    async function respond(version,ok=true){
      const resolve=replies.shift();
      if(!resolve){failures.push('missing checkpoint');return;}
      resolve({ok,json:async()=>({batch_id:form.dataset.knowledgeReview,focus:{kind:'note',id:'two'},
        checkpoint:{version,reviewed:{}},patches:{},detail:'Review changed.'})});
      await settle();
    }
    check(getComputedStyle(mark).touchAction==='manipulation' && mark.offsetHeight>=44,'touch target');
    mark.click();
    second.querySelector('summary').click();await settle();
    secondMark.click();secondMark.click();
    check(secondMark.textContent==='✓ Reviewed' && sent.length===1 && save.disabled,'rapid tap accepted once while busy');
    section.querySelector('summary').click();await settle();
    await respond('v2');
    check(sent.length===2 && sent[1].version==='v2' && sent[1].action_two==='keep' && sent[1].action_one==='keep','next check uses confirmed version');
    check(section.querySelector('details').open && save.disabled,'late response cannot change open note or release Save');
    await respond('v3');
    check(section.querySelector('details').open && !save.disabled && receipts.length===2 && sent.length===2,'manual navigation and both confirmed choices survive');
    section.querySelector('[data-note-later]').click();
    second.querySelector('[data-note-later]').click();
    await respond('conflict',false);
    check(sent.length===3 && form.elements.version.value==='v3' && receipts.length===2 && save.disabled,'no retry or receipt on rejected checkpoint');
    mark.click();secondMark.click();
    const original=content.value;
    content.value+=' changed';content.dispatchEvent(new Event('input',{bubbles:true}));
    await respond('v4');
    check(sent.length===4 && receipts.length===2 && !form.elements.action_one.value && save.disabled,'newer edits never approved or retried');
    content.value=original;content.dispatchEvent(new Event('input',{bubbles:true}));
    window.fetch=async()=>{throw Error('Unexpected request');};
    decide(form.elements.action_two,'keep');
    check(save.disabled && hint.textContent.includes('last note'),'partial review stays pending');
    decide(form.elements.action_one,'keep');
    const match=document.createElement('div');
    match.dataset.duplicateCandidate='';
    match.innerHTML='<input type="checkbox" name="match_test" data-match-target="two">';
    section.appendChild(match);
    const box=match.firstElementChild;
    decide(form.elements.action_two,'keep');
    check(save.disabled && hint.textContent.includes('overlap'),'unresolved match blocks save');
    decide(form.elements.action_two,'discard');
    check(!save.disabled,'discarded peer does not block save');
    decide(form.elements.action_two,'merge_pending:one');
    check(!save.disabled,'merged peer needs no keep-both decision');
    decide(form.elements.action_two,'keep');
    box.click();
    check(!save.disabled && hint.textContent.includes('Ready to save'),'acknowledged overlap enables save');
    match.remove();
    const oldY=preview.getBoundingClientRect().top;
    tool.click();
    check(document.activeElement===heading,'Edit focuses heading');
    check(visible(content)&&visible(heading)&&!visible(preview),'one visible content copy');
    check(!visible(section.querySelector('[data-note-label-preview]')),'one visible title');
    check(content.getBoundingClientRect().top<bar.getBoundingClientRect().top,'editor precedes toolbar');
    check(Math.abs(content.getBoundingClientRect().top-oldY)<35,'content stays in original area');
    check(content.getBoundingClientRect().height>=100,'editor has usable height');
    heading.value='Updated subject';heading.dispatchEvent(new Event('input',{bubbles:true}));
    content.value='We confirm only after review.';content.dispatchEvent(new Event('input',{bubbles:true}));
    check(form.elements.action_one.value==='','edited note requires review');
    check(save.disabled && mark.textContent==='Mark as reviewed','edited wording loses tick and disables save');
    check(form.elements.action_two.value==='keep','other decision remains');
    check(new FormData(form).getAll('content_one').length===1,'one submitted content field');
    check(new FormData(form).getAll('label_one').length===1,'one submitted heading field');
    check(section.querySelector('[data-note-details]').open,'typing title keeps card open');
    tool.click();
    check(!visible(content)&&visible(preview)&&preview.textContent==='We confirm only after review.','Done restores edited preview');
    check(section.querySelector('[data-note-label-preview]').textContent==='Updated subject','title updates');
    check(tool.textContent==='Edit','Edit label returns');
    tool.click();check(content.value==='We confirm only after review.','reopen preserves draft');
    section.querySelector('[data-note-tool="source"]').click();
    check(!visible(content)&&visible(preview),'source view restores readable content');
    tool.click();
    check(document.documentElement.scrollWidth<=WIDTH,'no horizontal overflow');
    const decisions=[];
    let failGuide=false;
    window.Blam8KnowledgeGuide={available:()=>true,working:()=>false,ask:async()=>{
      check(save.disabled && hint.textContent.includes('Checking your decision'),'Save waits for the guide');
      check(form.querySelector('[data-review-progress]').textContent==='Checking your decision…','header agrees with Save while checking');
      if(failGuide)throw Error('Checkpoint unavailable');
      return {batch_id:form.dataset.knowledgeReview,focus:{kind:'ready'}};
    }};
    window.blam8KnowledgeReviewChanged=(data,choice)=>decisions.push(choice);
    const reviewed=section.querySelector('[data-note-reviewed]'),later=section.querySelector('[data-note-later]');
    reviewed.click();await new Promise(r=>setTimeout(r,0));
    check(mark.textContent==='✓ Reviewed' && !save.disabled,'review restores tick and enables save');
    check(decisions.length===1&&decisions[0].label==='Updated subject'&&decisions[0].action==='keep','real Reviewed click records named owner choice');
    later.click();await new Promise(r=>setTimeout(r,0));
    check(save.disabled && mark.textContent==='Mark as reviewed','later does not count as reviewed');
    check(decisions.length===2&&decisions[1].action==='later','real Leave for later is distinguished from discard');
    failGuide=true;reviewed.click();await new Promise(r=>setTimeout(r,0));
    check(decisions.length===2,'failed checkpoint does not record confirmed choice');
    window.Blam8KnowledgeGuide=null;
    let attempts=0,submitted;
    window.fetch=async(url,options)=>{attempts++;submitted=options.body;return {ok:attempts>1,status:attempts===1?400:200,json:async()=>attempts===1?{detail:'Review the changed note before saving.'}:{saved:true,return_to:'#saved'}};};
    form.requestSubmit(save);await new Promise(r=>setTimeout(r,0));
    check(form.querySelector('[data-review-status]').textContent==='Review the changed note before saving.','Save error stays visible');
    check(hint.textContent==='Nothing saved. Review the changed note before saving.','server feedback appears beside Save');
    check(content.value==='We confirm only after review.','failed Save preserves edited text');
    check(!save.disabled,'failed Save releases control');
    check(submitted.get('review_scope')==='notes','visible Save scope reaches admission');
    form.requestSubmit(save);await new Promise(r=>setTimeout(r,0));
    check(location.hash==='#saved','confirmed Save follows success destination');
    const result=document.createElement('pre');result.id='result';result.dataset.status=failures.length?'FAIL':'PASS';result.textContent=JSON.stringify(failures);document.body.appendChild(result);
    })();
    '''.replace('WIDTH', str(width))
    page = '<html data-theme='+json.dumps(theme)+'><head><style>'+css+'</style></head><body>'+body+'<script>'+controller+'</script><script>'+script+'</script></body></html>'
    (tmp_path/'page.html').write_text(page, encoding='utf-8')
    wrapper=tmp_path/'frame.html'
    wrapper.write_text('<style>body{margin:0}iframe{border:0}</style><iframe id="frame" width="'+str(width)+'" height="1000" src="page.html"></iframe><script>const timer=setInterval(()=>{const r=document.getElementById("frame").contentDocument.getElementById("result");if(r){document.body.appendChild(r.cloneNode(true));clearInterval(timer);}},20);</script>',encoding='utf-8')
    result=subprocess.run([chromium_binary(),'--headless=new','--no-sandbox','--disable-gpu','--allow-file-access-from-files','--no-first-run','--disable-background-networking','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND','--user-data-dir='+str(tmp_path/'profile'),'--window-size='+str(max(width,500))+',1050','--screenshot='+str(tmp_path/'inline.png'),'--virtual-time-budget=3000','--dump-dom',wrapper.as_uri()],capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=30)
    report=re.search(r'<pre id="result"[^>]*>(.*?)</pre>',result.stdout,re.S)
    assert result.returncode==0 and report and 'data-status="PASS"' in report.group(0), unescape(report.group(0)) if report else result.stderr[-1500:]
