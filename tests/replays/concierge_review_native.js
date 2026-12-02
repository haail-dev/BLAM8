// Only transport is substituted. All cards and actions come from the shipped controllers.
const nativeFetch = window.fetch.bind(window), requests = [], errors = [];
window.addEventListener('error', e => errors.push(e.message));
const paragraph = 'Thank you for the update. Please send a photograph and let us know when this began. We have noted your availability but no visit is agreed.';
const ordinary = 'Dear Alex,\n\n'+paragraph+'\n\n'+paragraph+'\n\nKind regards,\nThe team';
let nextProposal, extraHistory = '';
const existing = {type:'draft',log_id:'existing-draft',summary:'Existing reply to Robin',contact:'robin@example.test',
  subject:'Progress update',status:'pending',text:ordinary,href:'/app/drafts/existing-draft'};
const revised = {type:'proposal',proposal_id:'revised',kind:'update_contact',summary:'Review revised contact',
  notice:'The saved values changed. Review the revised proposal.',details:['Save the revised access instructions.']};
const proposal = (id,text=ordinary) => ({proposal_id:id,kind:'draft_reply',summary:'Prepare reply '+id,
  details:['To: Alex <alex@example.test>','Subject: Progress update'],draft_text:text});
window.fetch = async (url,options={}) => {
  url=String(url); if(options.method==='POST')requests.push({url,body:options.body});
  if(url==='/concierge/business')return new Response(JSON.stringify({type:'done',reply:'Ready for your review.',proposal:nextProposal})+'\n');
  if(url.endsWith('/history'))return Response.json({html:savedHistory+extraHistory});
  if(url.includes('context_only'))return Response.json({messages:[]});
  if(url.endsWith('/waiting'))return Response.json({waiting:[existing,revised]});
  if(url.endsWith('/resurface'))return Response.json({ok:true,proposal:revised});
  if(url.includes('/status/'))return Response.json({proposal_id:url.split('/').pop(),state:'pending',ok:false,summary:'Awaiting approval.'});
  if(url.endsWith('/execute'))return Response.json({proposal_id:JSON.parse(options.body).proposal_id,state:'completed',ok:true,summary:'Draft saved.'});
  if(url.endsWith('/cancel'))return Response.json({proposal_id:JSON.parse(options.body).proposal_id,state:'cancelled',ok:false,summary:'Nothing changed.'});
  return Response.json({items:[],waiting:[],done:[],groups:[],messages:[]});
};
window.addEventListener('load',async()=>{
  const pause=ms=>new Promise(r=>setTimeout(r,ms));
  const check=(ok,why)=>{if(!ok)throw Error(why);};
  const one=s=>document.querySelector(s), rect=n=>n.getBoundingClientRect();
  async function until(fn) {for(let n=0;n<100;n++){if(fn())return;await pause(40);}throw Error('Condition timed out: '+fn);}
  async function ask(p) {
    nextProposal=p;const input=one('#cz-input');input.value='Prepare this reply';input.dispatchEvent(new Event('input',{bubbles:true}));
    one('#cz-form').dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));
    await until(()=>one('[data-proposal-id="'+p.proposal_id+'"]'));await pause(100);
    return one('[data-proposal-id="'+p.proposal_id+'"]');
  }
  const actionPosts=()=>requests.filter(r=>!r.url.endsWith('/business'));
  function geometry(card) {
    const t=card.querySelector('textarea'), dock=one('.cz-review-dock');
    check(rect(t).height>75,'Editor stayed at two lines');
    check(t.scrollTop===0,'New content did not start at top');
    check(rect(dock).bottom<=innerHeight+1,'Review outside viewport');
    check(card.querySelector('.cz-draft-acts').getBoundingClientRect().top>=rect(dock).top,'Actions outside dock');
    check(rect(t).right<=innerWidth+1 && rect(t).left>=0,'Editor horizontal overflow');
    check(card.scrollWidth<=card.clientWidth+1,'Card horizontal overflow');
    if(innerWidth<1100)check(rect(dock).bottom<=rect(one('#cz-form')).top,'Review must stay above composer');
    else check(dock.parentNode.classList.contains('cz-side'),'Wide review must use sidebar');
  }
  try {
    await until(()=>one('.cz-side'));
    const first=await ask(proposal('first')); geometry(first);
    const t=first.querySelector('textarea');t.value=ordinary+'\n\nAn exact local edit.';t.dispatchEvent(new Event('input',{bubbles:true}));
    const edited=t.value;
    one('.cz-review-bar button').click();check(one('.cz-review-body').hidden,'Collapse failed');
    one('.cz-review-reference').click();check(!one('.cz-review-body').hidden && t.value===edited,'Reopen lost edit');
    const second=await ask(proposal('second',ordinary+'\n\n'+Array(35).fill(paragraph).join('\n\n')));
    geometry(second);check(second.querySelector('textarea').scrollHeight>second.querySelector('textarea').clientHeight,'Long draft must scroll');
    check(first.hidden && !second.hidden,'More than one active card');
    const select=one('.cz-review-bar select');select.value='0';select.dispatchEvent(new Event('change'));
    check(!first.hidden && second.hidden && t.value===edited,'Switch lost draft');
    // Repeat the exact proposal identity: retain the edited node, never a second executable copy.
    await ask(proposal('first','Stale server text'));
    check(document.querySelectorAll('[data-proposal-id="first"]').length===1 && first.querySelector('textarea').value===edited,'Duplicate proposal replaced edits');
    const box=one('#cz-messages');box.scrollTop=300;
    const anchor=Array.from(box.querySelectorAll('[data-cz-message-id]')).find(n=>rect(n).bottom>rect(box).top);
    const reading=rect(anchor).top;
    extraHistory='<div data-cz-message-id="new" data-cz-role="assistant" data-cz-origin="typed" data-cz-order="99">A background update</div>';
    window.dispatchEvent(new Event('blam8:concierge-message'));await pause(250);
    check(first.querySelector('textarea').value===edited,'Background refresh lost edit');
    check(Math.abs(rect(anchor).top-reading)<2,'Background refresh moved history reader');
    check(actionPosts().length===0,'Opening/switching/collapsing executed an action');
    // A genuine existing-email renderer reached through the normal Waiting control.
    await until(()=>Array.from(document.querySelectorAll('.cz-side-row')).some(n=>n.textContent.includes(existing.summary)));
    Array.from(document.querySelectorAll('.cz-side-row')).find(n=>n.textContent.includes(existing.summary)).click();
    await until(()=>one('[data-log-id="existing-draft"]'));await pause(500);
    const old=one('[data-log-id="existing-draft"]'); geometry(old);
    check(one('#cz-pager').scrollLeft<2,'Waiting review left owner on the side page');
    old.querySelector('textarea').value='Short edited reply.';old.querySelector('textarea').dispatchEvent(new Event('input',{bubbles:true}));
    one('.cz-review-bar button').click();one('.cz-review-bar button').click();
    check(old.querySelector('textarea').value==='Short edited reply.','Existing draft edit lost');
    check(old.querySelector('textarea').clientHeight<100,'Short draft unnecessarily tall');
    check(actionPosts().length===0,'Reviewing existing draft submitted it');
    // Isolated mocked approval boundary: exact edits and original endpoints, never a live send.
    select.value='0';select.dispatchEvent(new Event('change'));
    first.querySelector('.cz-draft-send').click();await until(()=>actionPosts().length===1);await pause(50);
    const approved=actionPosts()[0];check(approved.url==='/concierge/business/execute','Proposal endpoint changed');
    const payload=JSON.parse(approved.body);check(payload.proposal_id==='first' && payload.draft_text===edited && payload.confirm_via==='tap','Proposal approval lost target or edit');
    select.value='2';select.dispatchEvent(new Event('change'));
    old.querySelector('.cz-draft-send').click();await until(()=>actionPosts().length===2);
    const sent=actionPosts()[1];check(sent.url==='/app/drafts/existing-draft/send' && new URLSearchParams(sent.body).get('draft_reply')==='Short edited reply.','Existing draft action changed');
    const suggestion=await ask({proposal_id:'suggestion',kind:'update_contact',summary:'Update a contact',details:['Save the revised access instructions.']});
    check(suggestion.getAttribute('data-open')==='true' && rect(suggestion.querySelector('.cz-proposal-detail')).height>0,'Suggestion did not open expanded');
    one('.cz-review-bar button').click();one('.cz-review-bar button').click();
    check(actionPosts().length===2,'Collapsing a suggestion dismissed it');
    suggestion.querySelector('.cz-draft-bin').click();await until(()=>actionPosts().length===3);await pause(50);
    check(actionPosts()[2].url==='/concierge/business/cancel','Dismissal endpoint changed');
    check(!suggestion.querySelector('button'),'Cancelled suggestion retained action controls');
    one('.cz-review-bar button').click();one('.cz-review-bar button').click();
    check(suggestion.isConnected && suggestion.textContent.includes('nothing changed'),'Settled receipt lost');
    await until(()=>Array.from(document.querySelectorAll('button.cz-side-row')).some(n=>n.textContent.includes(revised.summary)));
    Array.from(document.querySelectorAll('button.cz-side-row')).find(n=>n.textContent.includes(revised.summary)).click();
    await until(()=>one('[data-proposal-id="revised"]'));
    check(one('[data-proposal-id="revised"] .cz-side-hint').textContent===revised.notice,'Revised Waiting notice was lost');
    check(actionPosts().length===4 && actionPosts()[3].url.endsWith('/resurface'),'Reviewing revised card executed it');
    check(!errors.length,errors.join('; '));
    await nativeFetch('/browser-result',{method:'POST',body:JSON.stringify({status:'PASS',viewport:[innerWidth,innerHeight],requests})});
  } catch(e) {await nativeFetch('/browser-result',{method:'POST',body:JSON.stringify({status:'FAIL',error:e.stack,viewport:[innerWidth,innerHeight],errors,requests})});}
  window.reviewComplete=true;
});
