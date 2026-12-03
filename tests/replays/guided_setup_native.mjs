// Trusted native input; only disposable loopback HTTP and DevTools endpoints.
import assert from 'node:assert/strict';
import fs from 'node:fs';
const [debugPort,appPort,widthText,heightText,output,theme,area,race]=process.argv.slice(2);
for(const p of [debugPort,appPort])assert(+p>0&&+p<65536);
const targets=await(await fetch(`http://127.0.0.1:${debugPort}/json/list`)).json();
const target=targets.find(t=>t.type==='page');
const address=new URL(target.webSocketDebuggerUrl);assert.equal(address.hostname,'127.0.0.1');
const socket=new WebSocket(address);await new Promise((r,j)=>{socket.onopen=r;socket.onerror=j;});
let sequence=0;const pending=new Map();
socket.onmessage=e=>{const m=JSON.parse(e.data),p=pending.get(m.id);if(m.method==='Page.javascriptDialogOpening')fs.appendFileSync(output+'/dialogs.jsonl',JSON.stringify(m)+'\n');if(p){pending.delete(m.id);clearTimeout(p.t);m.error?p.j(Error(JSON.stringify(m.error))):p.r(m.result);}};
function cdp(method,params={},session){return new Promise((r,j)=>{const id=++sequence,t=setTimeout(()=>j(Error('CDP timeout '+method+' '+String(params.expression||'').slice(0,250))),8000);pending.set(id,{r,j,t});socket.send(JSON.stringify({id,method,params,...(session?{sessionId:session}:{})}));});}
async function evaluate(expression,session){const r=await cdp('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true},session);assert(!r.exceptionDetails,JSON.stringify(r.exceptionDetails));return r.result.value;}
async function until(expression,session){const end=Date.now()+14000;while(Date.now()<end){if(await evaluate(expression,session))return;await new Promise(r=>setTimeout(r,50));}
 throw Error('Timed out '+expression+' '+await evaluate('document.body.innerText.slice(-6500)',session));}
async function click(selector, toggleSummary=false){const p=await evaluate(`(()=>{const e=document.querySelector(${JSON.stringify(selector)});for(let p=e.parentElement;p;p=p.parentElement)if(p.tagName==='DETAILS'&&!(${toggleSummary}&&e.tagName==='SUMMARY'&&p===e.parentElement))p.open=true;e.scrollIntoView({block:'nearest'});const r=e.getBoundingClientRect();const x=r.x+r.width/2,y=r.y+r.height/2;if(!e.contains(document.elementFromPoint(x,y))&&document.elementFromPoint(x,y)!==e)throw Error('Control covered: '+${JSON.stringify(selector)}+' by '+document.elementFromPoint(x,y)?.outerHTML.slice(0,200));return {x,y};})()`);
 for(const type of ['mousePressed','mouseReleased'])await cdp('Input.dispatchMouseEvent',{type,button:'left',clickCount:1,...p});}
async function button(text){await until(`[...document.querySelectorAll('button')].some(e=>e.textContent===${JSON.stringify(text)}&&!e.disabled&&e.getClientRects().length)`);await evaluate(`(()=>{const e=[...document.querySelectorAll('button')].find(e=>e.textContent===${JSON.stringify(text)}&&!e.disabled&&e.getClientRects().length);e.dataset.nativeTarget='';})()`);await click('[data-native-target]');await evaluate("document.querySelector('[data-native-target]')?.removeAttribute('data-native-target')");}
async function key(key,code,vk,modifiers=0){for(const type of ['keyDown','keyUp'])await cdp('Input.dispatchKeyEvent',{type,key,code,windowsVirtualKeyCode:vk,nativeVirtualKeyCode:vk,modifiers,...(key==='Enter'&&type==='keyDown'?{text:'\r',unmodifiedText:'\r'}:{})});}
async function type(selector,text){await until(`document.querySelector(${JSON.stringify(selector)})&&!document.querySelector(${JSON.stringify(selector)}).disabled`);await click(selector);await key('a','KeyA',65,2);await cdp('Input.insertText',{text});}
async function shot(name){
 const screenshot=await cdp('Page.captureScreenshot',{format:'png'});fs.writeFileSync(output+'/'+name+'.png',Buffer.from(screenshot.data,'base64'));
 const geometry=await evaluate(`(()=>{
   const rect=s=>document.querySelector(s)?.getBoundingClientRect();
   const panel=rect('#bc-panel'),form=rect('#bc-form'),stream=rect('.guided-stream'),nav=rect('nav[aria-label="Primary"]');
   const messages=document.querySelector('#bc-messages'),tray=document.querySelector('.bc-setup-tray');
   const header=rect('header[data-bc-full-width]'),progress=rect('[data-stepper-total]');
   return {fits:panel.top>=0&&panel.bottom<=innerHeight+1&&panel.left>=0&&panel.right<=innerWidth+1,
     separate:stream.bottom<=form.top+1&&form.bottom<=panel.bottom+1,
     navClear:!nav||nav.height===0||panel.bottom<=nav.top+1,
     singleScroll:getComputedStyle(messages).overflowY==='visible'&&getComputedStyle(tray).overflowY==='visible',
     title:document.querySelector('#bc-title').textContent,
     shell:document.querySelectorAll('[data-onboarding-shell]').length===1&&document.querySelectorAll('main').length===1&&
       document.querySelectorAll('[data-step-name-toggle]').length===7&&document.querySelectorAll('[data-step-name-toggle][aria-current="step"]').length===1&&
       !document.querySelector('[data-setup-strip],main.app-sky')&&!!document.querySelector('[data-onboarding-card]')&&
       document.querySelector('[data-onboarding-brand]').textContent==='BLAM8Automate'&&
       !!document.querySelector('header[data-bc-full-width] img[src*="blam8-assistant-glass"]'),
     noOverflow:document.documentElement.scrollWidth<=innerWidth+1,
     chromeVisible:header.top>=-1&&!!progress,
     greetingHidden:[...document.querySelectorAll('[data-bc-greeting]')].every(e=>!e.getClientRects().length)};
 })()`);
 assert(geometry.fits&&geometry.separate&&geometry.navClear&&geometry.singleScroll&&geometry.greetingHidden&&geometry.shell&&geometry.noOverflow&&geometry.chromeVisible,JSON.stringify(geometry));
 assert(geometry.title.includes('Setup'));
 const expectedGroup=['records','picker','contact_fields','pipeline','held_pipeline'].includes(area)||area.startsWith('field_')||area.startsWith('recovery_')||name.includes('records')?'records':['charges','knowledge_conflict'].includes(area)?'charges':'diary';
 assert.equal(await evaluate('document.querySelector("[data-current-step]").closest("[data-tuning-step]").dataset.tuningStep'),expectedGroup);
 }
async function reviewBookingDiary(label, bookable){
 const root='[data-diary-list] details[open]';
 await until('document.querySelector("'+root+' summary")?.textContent==='+JSON.stringify(label));
 assert.equal(await evaluate('location.pathname'),'/app/diary/settings');
 await click(root+' [data-card-booking]');
 await key('Home','Home',36);
 await key('ArrowDown','ArrowDown',40);
 if(!bookable)await key('ArrowDown','ArrowDown',40);
 await key('Enter','Enter',13);
 await until('document.querySelector("[data-card-booking]").value==='+JSON.stringify(String(bookable)));
 await button('Next');
}
async function replay(){
try{
 await cdp('Page.enable');await cdp('Emulation.setDeviceMetricsOverride',{width:+widthText,height:+heightText,deviceScaleFactor:1,mobile:false});
 await cdp('Page.bringToFront');await cdp('Emulation.setFocusEmulationEnabled',{enabled:true});
 if(race?.startsWith('progress-race'))await cdp('Page.addScriptToEvaluateOnNewDocument',{source:`
   const interval=window.setInterval;
   window.setInterval=function(work,delay,...args){
     if(delay!==2500)return interval(work,delay,...args);
     return interval(async function(){try{await work(...args);}finally{
       if(window.progressRace)progressRace.polls.push({at:Date.now(),stop:Blam8GuidedSetup.currentStop()});
     }},delay);
   };`});
 if(area.startsWith('recovery_')){
   await until('document.readyState==="complete" && !!window.Blam8GuidedSetup');
   const draftFailed='document.querySelector(".guided-status")?.textContent.includes("saved conversation could not be checked")';
   // Reloading during the response body triggers device sync's lost-receipt
   // retry. This scenario exercises a received rejection on each document.
   if(area==='recovery_draft_failure')await until(draftFailed);
   await cdp('Page.addScriptToEvaluateOnNewDocument',{source:`
     localStorage.setItem('blam8-theme',${JSON.stringify(theme)});
     window.recoveryFrames=[];
     function sample(){
       const title=document.querySelector('#bc-title'), form=document.querySelector('#dep-form');
       if(title)recoveryFrames.push({title:title.textContent,boot:document.documentElement.hasAttribute('data-guide-boot'),theme:document.documentElement.dataset.theme,
         clearVisible:!!document.querySelector('#bc-clear')?.checkVisibility(),
         nativeVisible:!!form?.checkVisibility(),loading:!!document.querySelector('[data-guide-loading-note]')?.checkVisibility(),
         composer:document.querySelector('#bc-send')?.getAttribute('aria-label')});
       if(recoveryFrames.length<500)requestAnimationFrame(sample);
     }requestAnimationFrame(sample);`});
   await cdp('Page.reload',{ignoreCache:true});
   // Page.reload can return while the old document still satisfies active().
   await until('!!window.recoveryFrames');
   if(area==='recovery_loading_failure'){
     await until('document.querySelector("[data-guide-loading-note]")?.textContent.includes("could not be loaded")');
   }else{
     await until('window.Blam8GuidedSetup?.active() && !document.documentElement.hasAttribute("data-guide-boot")');
   }
   const frames=await evaluate('recoveryFrames');
   fs.writeFileSync(output+'/first-paint-frames.json',JSON.stringify(frames,null,2));
   assert(frames.some(f=>f.boot && f.loading),'Loading state was never observed');
   assert(frames.every(f=>f.title==='BLAM8 assistant — Setup'),JSON.stringify(frames));
   assert(frames.every(f=>f.theme===theme),JSON.stringify(frames));
   assert(frames.filter(f=>f.boot).every(f=>!f.nativeVisible && !f.clearVisible),JSON.stringify(frames));
   if(area==='recovery_loading_failure'){
     const image=await cdp('Page.captureScreenshot',{format:'png'});
     fs.writeFileSync(output+'/00-loading-failure.png',Buffer.from(image.data,'base64'));
     return;
   }
   await shot('00-recovered-first-paint');
   if(area==='recovery_draft_failure'){
     await until(draftFailed);
     assert(!await evaluate('document.querySelector(".guided-suggestions-loading")'));
     await shot('01-visible-draft-failure');
     return;
   }
   assert(!await evaluate('document.querySelector(".bc-setup-accept")'));
   await type('#bc-input','Keep many Property, Resident and Contractor records per customer.');
   assert.equal(await evaluate('document.querySelector("#bc-send").getAttribute("aria-label")'),'Next');
   await click('#bc-send');
   await until('document.querySelector(".bc-setup-accept")?.checkVisibility()');
   await shot('01-group-only-proposal');
   const submitted=await evaluate('recoveryFrames');
   assert(submitted.every(f=>f.title==='BLAM8 assistant — Setup'),JSON.stringify(submitted));
   fs.writeFileSync(output+'/submit-frames.json',JSON.stringify(submitted,null,2));
   await button('Accept changes');
   await until('window.Blam8GuidedSetup?.currentStop() && Blam8GuidedSetup.currentStop()!=="dependants/group"');
   await until('!document.documentElement.hasAttribute("data-guide-boot")');
   await shot('02-group-only-saved');
   const accepted=await evaluate('recoveryFrames');
   assert(accepted.length && accepted.every(f=>f.title==='BLAM8 assistant — Setup'),JSON.stringify(accepted));
   fs.writeFileSync(output+'/accept-frames.json',JSON.stringify(accepted,null,2));
   return;
 }
 if(area==='deposit_resume'){
   // The tray can render before the restored panel accepts pointer input.
   // Wait for the actual invoice consent target, then issue one native click.
   const consent='.bc-setup-tray .bc-setup-line:has(+ .bc-setup-accept) label input[type=checkbox]';
   await until(`(()=>{
     if(!window.Blam8DeviceSync?.isReady() || document.documentElement.hasAttribute('data-guide-boot'))return false;
     const box=document.querySelector(${JSON.stringify(consent)});
     if(!box || box.disabled || !box.checkVisibility())return false;
     box.scrollIntoView({block:'center',behavior:'instant'});
     const r=box.getBoundingClientRect();
     return document.elementFromPoint(r.left+r.width/2,r.top+r.height/2)===box;
   })()`);
   assert(await evaluate('document.querySelector(".bc-setup-accept").disabled'));
   assert(await evaluate('document.querySelector("[name=deposit_on_confirm][data-proposed]")?.checked===false'));
   await click(consent);
   await until('document.querySelector('+JSON.stringify(consent)+')?.checked && !document.querySelector(".bc-setup-accept").disabled');
   await button('Accept changes');
   await until('document.querySelector(".guided-title")?.textContent==="Document choices" && !document.querySelector("[name=deposit_on_confirm]").checked');
   return;
 }
 if(area==='two_diaries'){
   await until('window.Blam8DeviceSync?.isReady() && document.querySelector("[data-diary-offer]")');
   assert(await evaluate('!document.querySelector(".guided-navigation").checkVisibility()'));
   await type('#bc-input','I have two diaries and get lost sometimes.');
   await key('Enter','Enter',13);
   await until('document.querySelector("#bc-messages").textContent.includes("What would you like to keep a diary for?")');
   await type('#bc-input','My Weddings diary holds one wedding per date. I also track editing and gallery deadlines.');
   await key('Enter','Enter',13);
   await until('document.querySelector("[data-diary-selection-hint]")?.textContent.includes("choose Next to set up Weddings")');
   assert(!(await evaluate('document.querySelector("#bc-messages").innerText.includes("Who enters each wedding")')));
   await until(`(() => {
     const replies = document.querySelectorAll('#bc-messages [data-bc-role="assistant"]');
     const reply = replies[replies.length-1].getBoundingClientRect();
     const stream = document.querySelector('.guided-stream').getBoundingClientRect();
     return reply.top >= stream.top-1 && reply.top < stream.bottom;
   })()`);
   const dock = await evaluate(`(() => {
     const rect = selector => document.querySelector(selector).getBoundingClientRect();
     const panel = rect('#bc-panel'), title = rect('#bc-title'), form = rect('#bc-form');
     return {titleOffset: title.top-panel.top, bottomGap: panel.bottom-form.bottom,
       panelOverflow: getComputedStyle(document.getElementById('bc-panel')).overflowY};
   })()`);
   assert(dock.titleOffset >= 0 && Math.abs(dock.bottomGap) <= 2, JSON.stringify(dock));
   assert.equal(dock.panelOverflow,'clip');
   await button('Add “Editing & delivery”');
   await until('document.querySelector("[data-diary-list]").innerText.includes("Editing & delivery")');
   await shot('two-diaries');
   await click('[data-diary-list] [data-name-diary]');
   await type('#bc-input','Client consultations');await key('Enter','Enter',13);
   await until('document.querySelector("[data-diary-list]").innerText.includes("Client consultations")');
   assert((await evaluate('document.querySelector("[data-diary-selection-hint]").textContent')).includes('Weddings, Editing & delivery and Client consultations'));
   if(+widthText===390){
     await type('#bc-input','That’s all');await key('Enter','Enter',13);
   }else await button('Next');
   await until('document.querySelector(".guided-title")?.textContent==="Setting up Weddings · 1 of 3"');
   assert.equal(await evaluate(`document.querySelector('.diary-summary[aria-current="step"] [data-card-key="diary.capacity"] input')?.value`),'1');
   assert(!(await evaluate('document.querySelector("[data-diary-selection-hint]")')));
   const summary='[data-diary-suggestions]', example=summary+' [data-diary-proposal="diary.example"]';
   await until('document.querySelector('+JSON.stringify(example)+')?.innerText.includes("About you")');
   assert.equal(await evaluate('document.querySelectorAll("[data-diary-proposal]").length'),2);
   assert.equal(await evaluate(`document.querySelector('[data-diary-list] [data-card-key="diary.repeats"] select').value`),'no');
   assert(!(await evaluate('document.querySelector(\'[data-diary-proposal="diary.repeats"]\')')));
   assert(!(await evaluate('document.querySelector(\'[data-diary-proposal="diary.capacity"]\')')));
   assert(!(await evaluate('[...document.querySelectorAll("button")].some(b=>b.textContent==="Review Weddings")')));
   await button('Next');
   await until('document.querySelector(".guided-status").textContent.includes("suggestions")');
   await click(example+' button:first-child');
   await type(example+' input','Edited booking details');
   const nativeField='[data-diary-list] [data-card-key="diary.example"] input';
   assert.equal(await evaluate('document.querySelector('+JSON.stringify(nativeField)+').value'),'');
   await click(example+' button:last-child');
   assert.equal(await evaluate('document.querySelector('+JSON.stringify(nativeField)+').value'),'Edited booking details');
   await click(summary+' [data-diary-proposal="diary.time_shape"] button:nth-child(2)');
   assert(await evaluate('document.querySelector("[data-diary-suggestions]").hidden'));
   await reviewBookingDiary('Weddings', true);
   await until('document.querySelector(".guided-title")?.textContent==="Setting up Editing & delivery · 2 of 3"');
   await until('!document.querySelector(".guided-suggestions-loading")');
   await click('[data-diary-list] details[open] [data-card-key="diary.starter"] select');
   await key('Home','Home',36);
   await key('ArrowDown','ArrowDown',40);
   await key('ArrowDown','ArrowDown',40);
   await key('Enter','Enter',13);
   assert.equal(await evaluate('document.querySelector(\'[data-diary-list] details[open] [data-card-key="diary.starter"] select\').value'),'we_arrange');
   assert.equal(await evaluate('document.querySelector("[data-diary-list] details[open] [data-card-booking]").value'),'');
   await button('Next');
   await until('document.querySelector(".guided-status").textContent.includes("Choose whether this diary takes customer bookings")');
   assert.equal(await evaluate('document.querySelector(".guided-title").textContent'),'Setting up Editing & delivery · 2 of 3');
   await reviewBookingDiary('Editing & delivery', false);
   await until('document.querySelector(".guided-title")?.textContent==="Setting up Client consultations · 3 of 3"');
   await until('!document.querySelector(".guided-suggestions-loading")');
   await evaluate('window.Blam8DeviceSync.flush().then(()=>true)');
   await cdp('Page.reload');
   await until('window.Blam8DeviceSync?.isReady() && document.querySelector(".guided-title")?.textContent==="Setting up Client consultations · 3 of 3"');
   await until('!document.querySelector(".guided-suggestions-loading")');
   await evaluate(`(() => {
     const gate=new Promise(resolve=>{window.releaseRequirements=resolve;});
     const original=window.fetch;
     window.fetch=async (...args)=>{
       if(String(args[0]).endsWith('/diary/suggest') && JSON.parse(args[1].body).stop.startsWith('diary.requirements.'))await gate;
       return original(...args);
     };
   })()`);
   await reviewBookingDiary('Client consultations', false);
   await until('document.querySelector("[data-diary-list] textarea")');
   assert.equal(await evaluate('document.querySelectorAll(".diary-muted").length'),2);
   assert.equal(await evaluate('document.querySelector("[data-diary-list] details[open] summary").textContent'),'Weddings');
   await until('document.querySelectorAll(".guided-suggestions-loading").length===2');
   assert(await evaluate('document.querySelector(".guided-question .guided-suggestions-loading").checkVisibility()'));
   assert(await evaluate('document.querySelector("[data-diary-list] .guided-suggestions-loading").checkVisibility()'));
   assert(await evaluate('document.querySelector(".guided-question").innerText.includes("Skipping Editing & delivery and Client consultations")'));
   const manual=+widthText===390, textarea='[data-diary-list] textarea';
   if(manual)await type(textarea,'Access notes');else await click(textarea);
   await evaluate('window.releaseRequirements()');
   const venue=summary+' [data-diary-proposal="requirement:Venue address"]';
   await until('document.querySelector('+JSON.stringify(venue)+')');
   assert.equal(await evaluate('document.querySelector("[data-diary-list] textarea").value'),manual?'Access notes':'Contact number');
   assert(await evaluate('document.activeElement.matches("[data-diary-list] textarea")'));
   assert.equal(await evaluate('document.querySelectorAll(".guided-suggestions-loading").length'),0);
   const chip='[data-requirement="Venue address"]';
   await click(chip);
   assert.equal(await evaluate('document.querySelector('+JSON.stringify(chip)+').getAttribute("aria-pressed")'),'true');
   assert(!(await evaluate('document.querySelector('+JSON.stringify(venue)+')')));
   await type(textarea,(manual?'Access notes':'Contact number')+'\nVENUE ADDRESS');
   assert.equal(await evaluate('document.querySelector('+JSON.stringify(chip)+').getAttribute("aria-pressed")'),'true');
   await click(chip);
   assert.equal(await evaluate('document.querySelector('+JSON.stringify(chip)+').getAttribute("aria-pressed")'),'false');
   assert.equal(await evaluate('document.querySelectorAll("[data-diary-proposal]").length'),1);
   await click(venue+' button:first-child');
   await type(venue+' input','Venue');
   await click(venue+' button:last-child');
   assert(await evaluate('document.querySelector(\'[data-requirement="Venue"][aria-pressed="true"]\')'));
   await button('Next');
   await until('location.pathname==="/app/setup/charges" && document.querySelector("[data-setup-choice]")');
   assert(await evaluate('document.querySelector("[data-setup-choice]").innerText.includes("Handle outside BLAM8")'));
   await until('document.querySelector("#bc-panel")?.checkVisibility() && document.querySelector(".guided-question .guided-ask")?.textContent.includes("handle quotes, invoices and payments")');
   assert(await evaluate('document.querySelector(".guided-question").firstElementChild.matches(".guided-title")'));
   assert(await evaluate('["Set up in BLAM8","Handle outside BLAM8","Decide later"].every(label=>[...document.querySelectorAll(".guided-question [data-money-options] button")].some(b=>b.textContent===label && b.checkVisibility()))'));
   if(+widthText===390)assert(await evaluate('document.querySelector("#bc-panel").getBoundingClientRect().top>document.querySelector("[data-setup-choice]").getBoundingClientRect().top'));
   if(+widthText===390){
     await click('#bc-close');
     await until('!document.querySelector("#bc-panel").checkVisibility() && document.querySelector("[data-money-choice] form").checkVisibility()');
     await click('[data-money-choice] [value="needed"]');
   }else await click('[data-money-options] button:first-child');
   await until('document.querySelector(".guided-question [data-money-fields]") && document.querySelector("#bc-panel").checkVisibility()');
   const savedChoice='[data-guide-stop="orientation.money"].field-guide-completed';
   const selected='document.querySelector('+JSON.stringify(savedChoice+' .field-guide-selected')+')?.textContent';
   await until(selected+'?.includes("Set up in BLAM8")');
   await evaluate('window.Blam8DeviceSync.flush().then(()=>true)');
   await cdp('Page.reload');
   await until(selected+'?.includes("Set up in BLAM8")');
   assert.equal(await evaluate('document.querySelectorAll('+JSON.stringify(savedChoice)+').length'),1);
   assert.equal(await evaluate('document.querySelectorAll('+JSON.stringify(savedChoice+' .field-guide-option')+').length'),3);
   assert(!await evaluate('document.querySelector('+JSON.stringify(savedChoice+' button')+')'));
   await click('.guided-question [value="quotes"]');
   await click('.guided-question [value="review"]');
   if(+widthText===390){
     await click('#bc-close');
     await until('document.querySelector("[data-money-preferences] form").checkVisibility()');
     assert(await evaluate('document.querySelector("[data-money-preferences] [value=quotes]").checked && document.querySelector("[data-money-preferences] [value=review]").checked'));
     await click('[data-money-preferences] button[type=submit]');
   }else await click('#bc-form .guided-composer-next');
   await until('!location.pathname.endsWith("/preferences")');
   return;
 }
 if(area==='records_empty'){
   const text='document.querySelector(".bc-setup-tray")?.innerText';
   await until(text+'?.includes("Accept changes") && !'+text+'.includes("Updating")');
   assert.equal(await evaluate('document.querySelectorAll(".bc-setup-tray .bc-setup-problem").length'),0);
   assert.equal(await evaluate('document.querySelectorAll(".bc-setup-record").length'),3);
   await button('Accept changes');
   await until('window.Blam8GuidedSetup?.currentStop() && Blam8GuidedSetup.currentStop()!=="dependants/group"');
   return;
 }
 if(area==='records_resume'){
   const tray='document.querySelector(".bc-setup-tray")';
   await until(tray+'?.innerText.includes("Accept changes")');
   assert.equal(await evaluate(tray+'.querySelectorAll("[data-line-id]").length'),7);
   assert(!await evaluate(tray+'.innerText.includes("Open page") || '+tray+'.innerText.includes("Review current difference")'));
   const summary=await evaluate('[...document.querySelectorAll("[data-pending-rows~=group] ul")].map(row=>row.innerText)');
   assert.deepEqual(summary.map(row=>row.split('\n').length),[1,2,1]);
   const layout=await evaluate(`(() => {
     const tray=document.querySelector('.bc-setup-tray');
     const blocks=[...tray.querySelectorAll('.bc-setup-record')];
     const accept=tray.querySelector('.bc-setup-accept');
     const rect=accept.getBoundingClientRect(), last=blocks.at(-1).getBoundingClientRect();
     return {titles:blocks.map(block=>[...block.querySelectorAll('article > p:first-child strong')].map(el=>el.textContent)),
       aligned:Math.abs(last.right-rect.right)<2 && rect.top-last.bottom>=10,
       dividers:[...tray.querySelectorAll('.bc-setup-line+.bc-setup-line,.bc-setup-record+.bc-setup-record')]
          .every(el=>parseFloat(getComputedStyle(el).borderTopWidth)>=1)};
   })()`);
   assert.deepEqual(layout.titles,[['Property','Address'],['Resident','Visit preference','Property'],['Contractor','Trade']]);
   assert(layout.aligned && layout.dividers,JSON.stringify(layout));
   await evaluate(`(() => {
     const resident=document.querySelector('.bc-setup-record[aria-label="Resident"]');
     const row=[...resident.querySelectorAll('article')].find(el=>el.querySelector('strong').textContent==='Property');
     [...row.querySelectorAll('button')].find(button=>button.textContent==='Leave').click();
   })()`);
   await until(tray+'.querySelectorAll("[data-line-id]").length===6 && '+tray+'.innerText.includes("Accept changes")');
   await button('Accept changes');
   await until('window.Blam8GuidedSetup?.currentStop() && Blam8GuidedSetup.currentStop()!=="dependants/group"');
   return;
 }
 if(area==='picker'){
   const form='#record-picker', chat='.guided-question .record-options';
   await until('document.querySelectorAll("#record-picker input[type=checkbox]").length===2 && window.Blam8DeviceSync?.isReady()');
   assert(await evaluate(`(()=>{const question=document.querySelector('.guided-ask');
     return document.querySelector('.guided-context').compareDocumentPosition(question)&Node.DOCUMENT_POSITION_FOLLOWING;})()`));
   assert(await evaluate('!document.querySelector("#progress").checkVisibility()'));
   const nextDisabled = `[document.querySelector('#record-picker [data-picker-actions] > button'),
     document.querySelector('#bc-form .guided-composer-next')].every(b=>b.disabled && b.getAttribute('aria-disabled')==='true')`;
   assert(await evaluate(nextDisabled));
   await click(form+' [data-add-type]');
   await type(form+' input[type=text]', '   ');
   await click(chat+' input[type=checkbox][data-record-index="2"]');
   assert(await evaluate(`!document.querySelector('.record-options input[type=text]') && `+nextDisabled));
   const layout=await evaluate(`(()=>{
     const bar=document.querySelector('#record-picker [data-picker-actions]');
     const bounds=s=>bar.querySelector(s).getBoundingClientRect();
     return !bar.querySelector('[value=deferred]') && bounds('[value=off]').right<=bounds(':scope > button').left;
   })()`);
   assert(layout,'A CRM opt-in leaves the record-type choice and Next');
   await click(chat+' input[data-record-index="0"]');
   assert(await evaluate('document.querySelector("#record-picker input").checked'));
   assert.deepEqual(await evaluate(`Array.from(document.querySelectorAll('.record-options'),
     view=>Array.from(view.querySelectorAll('button'), b=>b.textContent))`),
     [['Add my own record type'], ['Add my own record type']]);
   await click(form+' input[data-record-index="1"]');
   await click(chat+' input[data-record-index="1"]');
   await click(chat+' [data-add-type]');
   await type(chat+' input[type=text][data-record-index="2"]','Equipment');
   await click(form+' input[type=checkbox][data-record-index="2"]');
   assert.deepEqual(await evaluate(`Array.from(document.querySelectorAll('.record-options input[type=text][data-record-index="2"]'),
     input=>input.value)`), ['Equipment','Equipment']);
   await click(chat+' input[type=checkbox][data-record-index="2"]');
   await cdp('Page.addScriptToEvaluateOnNewDocument',{source:`
     const originalFetch=window.fetch;
     window.fetch=async function(url,...args){
       const response=await originalFetch.call(this,url,...args);
       if(String(url).endsWith('/app/setup/guide/state') && !sessionStorage.getItem('checkedOpening') && location.pathname==='/app/crm/fields'){
         await new Promise(resolve=>{window.releaseFieldGuide=resolve;});
       }
       if(String(url).endsWith('/field-options') && !sessionStorage.getItem('checkedFieldLoading')){
         await new Promise(resolve=>{window.releaseFieldOptions=resolve;});
       }
       return response;
     };`});
   await click('#bc-form .guided-composer-next');
   await until('window.releaseFieldGuide && document.querySelector("[data-guide-loading]")');
   assert(await evaluate('document.querySelector("[data-guide-loading-note]").checkVisibility() && !document.querySelector("#native-record-fields").checkVisibility()'));
   await evaluate("sessionStorage.setItem('checkedOpening','1');window.releaseFieldGuide();");
   await until('location.pathname==="/app/crm/fields" && window.Blam8GuidedSetup?.currentStop()==="relevance.records.information"');
   const fieldForm='#field-picker', fieldChat='.guided-question .field-picker-view';
   await until('window.releaseFieldOptions && document.querySelector(".guided-question .field-picker-view [role=status]")');
   for(const selector of ['#field-picker .field-picker-view','.guided-question .field-picker-view']){
     assert(await evaluate(`(()=>{const view=document.querySelector(${JSON.stringify(selector)});
       return view.firstElementChild.checkVisibility() && view.firstElementChild.textContent.includes('Loading field suggestions');})()`));
   }
   await evaluate("sessionStorage.setItem('checkedFieldLoading','1');window.releaseFieldOptions();");
   await until(`document.querySelector('#field-picker [aria-label="Keep Access point"]')`);
   assert(await evaluate('!document.querySelector("#native-record-fields").checkVisibility() && !document.querySelector("#field-picker details").open'));
   const originalOptions=await evaluate('Array.from(document.querySelectorAll("#field-picker input[type=checkbox]"),n=>n.getAttribute("aria-label"))');
   for(const restore of ['reload','navigation']){
     await evaluate('window.beforeFieldRestore=true');
     if(restore==='reload')await cdp('Page.reload');
     else{
       await cdp('Page.navigate',{url:'about:blank'});
       await until('location.href==="about:blank"');
       await cdp('Page.navigate',{url:`http://127.0.0.1:${appPort}/app/crm/fields`});
     }
     await until(`!window.beforeFieldRestore && document.querySelector('#field-picker [aria-label="Keep Access point"]') && window.Blam8DeviceSync?.isReady()`);
     assert.deepEqual(await evaluate('Array.from(document.querySelectorAll("#field-picker input[type=checkbox]"),n=>n.getAttribute("aria-label"))'),originalOptions);
     await shot('field-options-'+restore);
   }
   await click(fieldChat+' [aria-label="Keep Access point"]');
   await click(fieldForm+' [aria-label="Keep Phone number"]');
   assert(await evaluate('document.querySelector("#field-picker [data-scope=related] input").checked && document.querySelector(".guided-question [data-scope=contact] input").checked'));
   await click('#bc-form [data-field-picker-next]');
   await until('document.querySelector("#field-picker [data-field-intro]")?.textContent.includes("Equipment") && document.querySelector("#field-picker [data-scope=related] input")');
   await click(fieldForm+' [data-scope=related] [data-add-field]');
   await type(fieldChat+' [data-scope=related] input[type=text]', 'Asset tag');
   await click(fieldForm+' [data-field-choice=needed]');
   await until('location.pathname==="/app/crm/settings" && window.Blam8GuidedSetup?.currentStop()==="relevance.records.progress"');
   await until('document.querySelector("#progress-picker.guided-target") && document.querySelector(".guided-ask")?.textContent.includes("stages")');
   return;
 }else if(area.startsWith('handoff')){
   await until('document.querySelector("[data-onb-continue]") && window.Blam8DeviceSync?.isReady() && window.Blam8OnboardingJourney?.read(0).ready');
   const chrome=await evaluate(`(()=>{const header=document.querySelector('header[data-bc-full-width]');return {brand:header.querySelector('[data-onboarding-brand]').textContent,height:header.getBoundingClientRect().height,background:getComputedStyle(document.body).backgroundColor,steps:document.querySelectorAll('[data-step-name-toggle]').length};})()`);
   if(area==='handoff_assistant'){
     if(await evaluate('document.querySelector("#bc-panel").classList.contains("hidden")'))await click('#bc-bubble');
     await until('document.querySelector("#bc-send + button")?.checkVisibility() && document.querySelector("#bc-send + button").getAttribute("aria-disabled")!=="true"');
     await click('#bc-send + button');
   }else{
     if(await evaluate('!document.querySelector("#bc-panel").classList.contains("hidden")'))await click('#bc-close');
     await click('[data-onb-continue]');
   }
   await until('location.pathname==="/app/setup/records" && window.Blam8GuidedSetup?.currentStop()==="choice.records"');
   assert(await evaluate('document.querySelector("[data-setup-choice]").innerText.includes("CRM")'));
   assert(!await evaluate('document.querySelector("#record-picker")'));
   assert.equal(await evaluate('window.initialTranscriptVisibility'),'hidden');
   assert.deepEqual(await evaluate(`(()=>{const header=document.querySelector('header[data-bc-full-width]');return {brand:header.querySelector('[data-onboarding-brand]').textContent,height:header.getBoundingClientRect().height,background:getComputedStyle(document.body).backgroundColor,steps:document.querySelectorAll('[data-step-name-toggle]').length};})()`),chrome);
   assert(await evaluate(`!document.querySelector('[data-guided-intro]')`));
   const layout = await evaluate(`({
     first: window.firstSetupLayout,
     width: document.querySelector('[data-onboarding-column]').getBoundingClientRect().width,
     padding: parseFloat(getComputedStyle(document.body).paddingRight)
   })`);
   assert.equal(layout.first.padding, layout.padding, 'Records dock space must be reserved before the widget loads');
   assert(Math.abs(layout.first.width-layout.width)<=1, JSON.stringify(layout));
   assert(+widthText>=768 ? layout.padding>300 : layout.padding===0, JSON.stringify(layout));
   await shot('00-records-handoff');
   async function checkRecordsSection(number) {
     const labels = await evaluate(`['[data-records-section]', '.guided-question .guided-progress'].map(selector => {
       const label = document.querySelector(selector);
       return label?.checkVisibility() ? label.textContent : '';
     })`);
     const expected = 'Records and workflows · Section ' + number + ' of 4';
     assert.deepEqual(labels, [expected, expected]);
   }
   if(area==='handoff') {
     await click('[data-setup-choice] [value=deferred]');
   } else {
     const choices = await evaluate(`Array.from(document.querySelectorAll('.guided-navigation .guided-actions button'), button => ({
       label: button.textContent, top: button.getBoundingClientRect().top
     }))`);
     assert.deepEqual(choices.map(choice => choice.label), ['Set up', 'Not needed', 'Decide later']);
     assert(choices.every(choice => choice.top === choices[0].top), 'CRM choices share one row in the assistant');
     assert.equal(await evaluate(`document.querySelector('[data-setup-choice] [value=needed]').textContent`),'Set up records and workflows');
     await click('.guided-navigation .guided-actions button');
   }
   for(const [stop,next] of (area==='handoff'?[]:[['relevance.records.relationships','/app/crm/fields'],['relevance.records.information','/app/crm/settings'],
                             ['relevance.records.progress','/app/setup/charges']])){
     const path = {'relevance.records.relationships':'/app/diary/dependants','relevance.records.information':'/app/crm/fields','relevance.records.progress':'/app/crm/settings'}[stop];
     await until('location.pathname==='+JSON.stringify(path)+' && window.Blam8GuidedSetup?.currentStop()==='+JSON.stringify(stop)+' && window.Blam8DeviceSync?.isReady()');
     await checkRecordsSection({'relevance.records.relationships':1,'relevance.records.information':2,'relevance.records.progress':3}[stop]);
     if(stop==='relevance.records.progress'){
       assert(await evaluate(`(()=>{
         const card=document.querySelector('[data-onboarding-card]'), title=card.querySelector('h1');
         const help=title.parentElement.querySelector('a[href="/help"]');
         if(!help || title.textContent.trim()!=='Progress and follow-up' || card.querySelector('a[href="/app/crm/fields"]'))return false;
         const heading=title.getBoundingClientRect(), link=help.getBoundingClientRect();
         return link.left>=heading.right && link.top<heading.bottom && link.bottom>heading.top;
       })()`),'CRM heading and Help share a row, without a Fields detour');
     }
     if(stop==='relevance.records.progress' && area==='handoff_assistant'){
       await until(`document.querySelector('.guided-question [aria-label="Keep Request received"]')`);
       assert(!await evaluate('document.querySelector("#progress-picker").innerText.includes("Gone-quiet nudges")'));
       assert(!await evaluate('document.querySelector("[href*=\'/crm/export\']") || document.body.innerText.includes("Review record fields again")'));
       await click('.guided-question [aria-label="Keep Request received"]');
       assert(await evaluate('document.querySelector("#progress-picker input[type=checkbox]").checked'));
       if(race?.startsWith('progress-race'))await evaluate(`(()=>{
         window.progressRace={queued:[],polls:[],reads:[],autosaves:[],started:Date.now(),stop:Blam8GuidedSetup.currentStop()};
         const request=Blam8DeviceSync.request.bind(Blam8DeviceSync),original=window.fetch;
         Blam8DeviceSync.request=function(url,options){
           if(url.endsWith('/progress-options'))progressRace.queued.push({at:Date.now(),body:JSON.parse(options.body)});
           return request(url,options);
         };
         window.fetch=async function(url,options){
           if(${race==='progress-race-inflight'} && String(url).endsWith('/app/setup/guide/state') && !progressRace.pollHeld){
             progressRace.pollHeld=Date.now();await new Promise(resolve=>{window.releaseProgressPoll=resolve;});
           }
           if(String(url)==='/device-sync/flow' && options?.method==='POST' && progressRace.committed)
             progressRace.autosaves.push({at:Date.now(),body:JSON.parse(options.body)});
           const response=await original(url,options);
           if(String(url).endsWith('/app/setup/guide/state')){
             const read=await response.clone().json();progressRace.reads.push({at:Date.now(),revision:read.revision,stop:read.stop.id});
           }
           if(String(url).endsWith('/progress-choice') && JSON.parse(options.body).phase==='stages'){
             Object.assign(progressRace,{committed:Date.now(),operation:options.headers['X-Blam8-Operation'],
               expectedWorkspace:options.headers['X-Blam8-Revision'],expectedGuide:JSON.parse(options.body).revision,
               committedWorkspace:response.headers.get('X-Blam8-Revision'),response:await response.clone().json()});
             window.replayProgressSave=async()=>{const replay=await original(url,options);
               progressRace.replay={status:replay.status,revision:replay.headers.get('X-Blam8-Revision'),body:await replay.json()};};
             await new Promise(resolve=>{window.releaseProgressSave=resolve;});
           }
           return response;
         };
       })()`);
       if(race==='progress-race-inflight'){
         // The real poll deliberately pauses while an input is focused.
         await click('.guided-title');
         await until('!!window.releaseProgressPoll');
       }
       await click('#progress-picker [data-progress-choice=needed]');
       if(race==='progress-race-inflight'){
         await until('!!window.releaseProgressSave');
         await evaluate('releaseProgressPoll();true');
       }
       if(race?.startsWith('progress-race')){
         await until('!!window.releaseProgressSave && progressRace.polls.some(p=>p.at>progressRace.committed)');
         await evaluate('replayProgressSave()');
         const observed=await evaluate('progressRace');
         fs.writeFileSync(output+'/progress-race.json',JSON.stringify(observed,null,2));
         assert.equal(observed.queued.length,0,'Polling must not start the next options request while this page is saving/navigating');
         assert.equal(observed.autosaves.length,0);
         assert(observed.polls.every(p=>p.stop===observed.stop));
         assert.equal(observed.replay.status,200);
         assert.equal(observed.replay.revision,observed.committedWorkspace);
         assert.deepEqual(observed.replay.body,observed.response);
         await evaluate('releaseProgressSave();true');
       }
       await until('document.querySelector("#progress-picker [data-suggest-days]")?.checkVisibility()');
       await checkRecordsSection(4);
       await click('#progress-picker [data-suggest-days]');
       assert.equal(await evaluate('document.querySelector(".guided-question [data-days]").value'),'9');
       await click('#bc-form [data-progress-choice=needed]');
     }else {
       assert(!await evaluate('document.querySelector(".guided-navigation").innerText.includes("Decide later")'));
       await button(stop==='relevance.records.relationships'?'Not needed':'No extra fields');
     }
     await until('location.pathname==='+JSON.stringify(next)+' && document.querySelector(".guided-title")');
   }
   await until('location.pathname==="/app/setup/charges" && document.querySelector("[data-setup-choice]")?.innerText.includes("Handle outside BLAM8")');
   assert(await evaluate('document.querySelector("[data-setup-choice]").innerText.includes("Handle outside BLAM8")'));
   if(race?.startsWith('progress-race')){
     await cdp('Page.reload');
     await until('window.Blam8DeviceSync?.isReady() && document.querySelector("[data-setup-choice]")?.innerText.includes("Handle outside BLAM8")');
     assert.equal(await evaluate('location.pathname'),'/app/setup/charges');
   }
   if(await evaluate('document.querySelector("#bc-panel").classList.contains("hidden")'))await click('#bc-bubble');
   await until('document.querySelector("#bc-panel")?.checkVisibility() && document.querySelector(".guided-question .guided-ask")?.textContent.includes("handle quotes, invoices and payments")');
   assert(await evaluate('document.querySelector(".guided-question").firstElementChild.matches(".guided-title")'));
   assert(await evaluate('["Set up in BLAM8","Handle outside BLAM8","Decide later"].every(label=>[...document.querySelectorAll(".guided-question [data-money-options] button")].some(b=>b.textContent===label && b.checkVisibility()))'));
   if(+widthText===390)assert(await evaluate('document.querySelector("#bc-panel").getBoundingClientRect().top>document.querySelector("[data-setup-choice]").getBoundingClientRect().top'));
   const deferred=area==='handoff';
   const choice=deferred?'Decide later':'Handle outside BLAM8';
   if(deferred){
     await click('#bc-close');
     await click('[data-money-choice] [value="deferred"]');
   }else await button(choice);
   await until('location.pathname==="/app/setup/diary" && window.Blam8GuidedSetup?.currentStop()==="choice.diary"');
   assert(await evaluate('document.querySelector("[data-setup-choice]").innerText.includes("separate diaries")'));
   if(area==='handoff')await click('[data-setup-choice] [value=needed]');
   else await click('.guided-navigation .guided-actions button');
   // Once opted in, discovery starts on the real settings page.
   await until('location.pathname==="/app/diary/settings" && document.querySelector(".guided-title")?.textContent==="Your diaries"');
   assert.equal(await evaluate('window.initialDiaryHidden'),true,'Native settings visible during diary startup');
   async function checkDiaryQuestionOrder() {
     const rows = await evaluate(`['.guided-progress', '.guided-section', '.guided-title', '.guided-ask'].map(selector => {
       const row = document.querySelector('.guided-question ' + selector);
       const rect = row.getBoundingClientRect();
       return { text: row.innerText, top: rect.top, bottom: rect.bottom, height: rect.height };
     })`);
     assert(rows.every((row, i) => row.height > 0 && (!i || row.top >= rows[i - 1].bottom)), JSON.stringify(rows));
   }
   await checkDiaryQuestionOrder();
   await shot('00-diary-handoff');
   // Test resume navigation after the arrival operation has settled; aborting
   // that request tests uncertain transport, not the handoff destination.
   await until('document.querySelector("[data-diary-list] [data-diary-offer]") && !document.querySelector(".guided-suggestions-loading")');
   await click('#bc-close');
   await until('Blam8GuidedSetup.active() && !document.querySelector("#bc-panel").checkVisibility()');
   await cdp('Page.navigate',{url:`http://127.0.0.1:${appPort}/app/setup/guide`});
   await until('location.pathname==="/app/diary/settings" && document.querySelector(".guided-title")?.textContent==="Your diaries"');
   // Discovery runs on the real Diary settings page, under its own heading.
   assert.equal(await evaluate(`document.querySelector('[data-onboarding-heading]').textContent`),'Your diaries');
   assert(!await evaluate(`document.querySelector('.guided-context')`));
   // The owner can drag the assistant taller; the guide keeps that size on its next page.
   const sheet=()=>evaluate(`Math.round(document.querySelector('#bc-panel').getBoundingClientRect().height)`);
   if (+widthText<768) {
     assert(await evaluate(`getComputedStyle(document.querySelector('#bc-resize-handle')).display!=='none'`));
     const before=await sheet(),grip=await evaluate(`(()=>{const r=document.querySelector('#bc-title').getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2};})()`);
     await cdp('Input.dispatchMouseEvent',{type:'mousePressed',button:'left',buttons:1,clickCount:1,...grip});
     for(const step of [50,100,150])await cdp('Input.dispatchMouseEvent',{type:'mouseMoved',button:'left',buttons:1,x:grip.x,y:grip.y-step});
     await cdp('Input.dispatchMouseEvent',{type:'mouseReleased',button:'left',buttons:0,clickCount:1,x:grip.x,y:grip.y-150});
     const resized=await sheet();assert(resized>=before+140,JSON.stringify({before,resized}));
     assert(await evaluate(`(()=>{const m=document.querySelector('main').getBoundingClientRect(),p=document.querySelector('#bc-panel').getBoundingClientRect();return m.bottom<=p.top+1;})()`));
   } else {
     assert(await evaluate(`document.querySelector('main').getBoundingClientRect().right <= document.querySelector('#bc-panel').getBoundingClientRect().left + 1`));
   }
   const dragged=await sheet();
   await cdp('Page.reload');
   await until('window.Blam8DeviceSync?.isReady() && document.querySelector(".guided-title")?.textContent==="Your diaries"');
   assert(Math.abs(await sheet()-dragged)<=2,JSON.stringify({dragged,next:await sheet()}));
   // Answers first: name a diary, describe it with the controls, give hours, confirm.
   assert(!await evaluate('document.querySelector(".guided-question textarea")'));
   assert(await evaluate('document.querySelector("#bc-form [data-diary-next]").disabled'));
   await until('document.querySelector("[data-diary-list] [data-diary-offer]")');
   await click('[data-diary-list] [data-diary-offer]');
   assert(await evaluate('document.querySelector(".guided-question [data-diary-offer]").checked && !document.querySelector("[data-diary-next]").disabled'));
   await click('.guided-question [data-diary-offer]');
   assert(await evaluate('!document.querySelector("[data-diary-list] [data-diary-offer]").checked && document.querySelector("[data-diary-next]").disabled'));
   assert(!await evaluate('document.querySelector("#diary-native-settings").checkVisibility()'));
   await type('#bc-input','How do I set a guest limit across two rooms?');await key('Enter','Enter',13);
   await until('document.querySelector(".guided-question .diary-setting-links")?.innerText.includes("Party size")');
   const guestReply = `[...document.querySelectorAll('#bc-messages [data-bc-role=assistant]')].findLast(row=>row.textContent.includes('guest limit'))`;
   await until(`(${guestReply}) && !document.querySelector("#bc-send").disabled`);
   await until(`(()=>{const reply=(${guestReply})?.getBoundingClientRect(),stream=document.querySelector('.guided-stream').getBoundingClientRect();return reply && reply.top>=stream.top-2 && reply.bottom<=stream.bottom+2})()`);
   const replyLayout=await evaluate(`(async()=>{
     await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
     const panel=document.querySelector('#bc-panel'), stream=panel.querySelector('.guided-stream');
     const box=element=>element.getBoundingClientRect();
     const reply=${guestReply};
     if (!reply) throw Error('Guest limit reply disappeared after rendering: '+stream.innerText.slice(-900));
     return {
       headerVisible:box(panel.querySelector('header')).top>=box(panel).top-1,
       composerAtBottom:Math.abs(box(panel.querySelector('#bc-form')).bottom-box(panel).bottom)<=2,
       actionsVisible:box(panel.querySelector('.guided-navigation')).bottom<=box(panel.querySelector('#bc-form')).top+1,
       replyVisible:box(reply).top>=box(stream).top-2 && box(reply).bottom<=box(stream).bottom+2,
       contextFirst:box(panel.querySelector('.guided-progress')).top<box(panel.querySelector('.guided-ask')).top,
       plainReply:getComputedStyle(reply.firstElementChild).borderTopWidth==='0px'
     };
   })()`);
   assert(Object.values(replyLayout).every(Boolean),JSON.stringify(replyLayout));
   await shot('00-diary-chat-reply');
   assert(await evaluate('document.querySelector("[data-diary-time]").hidden && document.querySelector("[data-diary-requirements]").hidden'));
   await button('Party size');
   assert(await evaluate('document.querySelector("[name=party_enabled]").checkVisibility() && document.querySelector("[data-diary-next]").disabled'));
   await button('All Diary settings');
   assert(await evaluate('document.querySelector("#diary-native-settings").checkVisibility()'));
   await button('Back to guided settings');
   await click('[data-diary-list] [data-name-diary]');
   await type('#bc-input','Inspections');await key('Enter','Enter',13);
   await until('document.querySelector("[data-diary-list]").innerText.includes("Inspections") && !document.querySelector("[data-diary-next]").disabled');
   await click('#bc-form [data-diary-next]');
   await until('document.querySelector(".guided-title")?.textContent==="Setting up Inspections · 1 of 1"');
   await checkDiaryQuestionOrder();
   await reviewBookingDiary('Inspections', true);
   await until('document.querySelector("[data-diary-list] textarea")');
   await until('document.querySelector("[data-submit-requirements]")?.disabled && document.querySelector("[data-requirements-next]")?.disabled');
   await button('No requirements');
   assert(await evaluate('!document.querySelector("[data-requirements-next]").disabled'));
   await type('[data-diary-list] textarea','Access document');
   assert(await evaluate('document.querySelector(".guided-ask").textContent.includes("1 booking requirement")'));
   await evaluate(`(async()=>{
     await window.Blam8DeviceSync.flush();
     const state=await (await fetch('/device-sync/flow')).json();
     const result=await fetch('/device-sync/flow',{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':'test-csrf'},
       body:JSON.stringify({operation:crypto.randomUUID(),revision:state.revision,patch:{path:'/app/setup/charges'}})});
     if(!result.ok)throw Error('Could not seed the earlier Charges checkpoint');
   })()`);
   // The synthetic external checkpoint has its own workspace revision. Read it
   // through the real sync controller before the next ordinary form save.
   await until('(async()=>{await Blam8DeviceSync.refresh();return Blam8DeviceSync.state().payload.path==="/app/setup/charges";})()');
   await until('document.querySelector("[data-requirements-next]")?.disabled===false');
   await button('Submit requirements');
   await until('location.pathname==="/onboarding/knowledge"');
   await until('window.Blam8DeviceSync?.isReady()');
   assert.equal(await evaluate("(async()=>(await (await fetch('/device-sync/flow')).json()).payload.path)()"),'/onboarding/knowledge');
   const savedChoice='[data-guide-stop="orientation.money"] .field-guide-selected';
   const selected='document.querySelector('+JSON.stringify(savedChoice)+')?.textContent?.includes('+JSON.stringify(choice)+')';
   await until(selected);
   await evaluate('Promise.resolve(window.Blam8DeviceSync?.flush()).then(()=>true)');
   await cdp('Page.reload');
   await until(selected);
   await until('window.Blam8DeviceSync?.isReady()');
   assert.equal(await evaluate('location.pathname'),'/onboarding/knowledge');
   assert.equal(await evaluate('Blam8DeviceSync.state().payload.path'),'/onboarding/knowledge');
   assert.equal(await evaluate('Blam8DeviceSync.state().payload.complete'),false);
   assert.equal(await evaluate('document.querySelectorAll('+JSON.stringify(savedChoice)+').length'),1);
   return;
 }
 await until('window.Blam8DeviceSync?.isReady() && document.querySelector(".guided-question .guided-title")');
 // Restore the real cross-page transcript, including settled and unsettled
 // Knowledge cards. Earlier tests started empty and missed orphaned controls.
 const priorReview=[
   {role:'user',content:'Manage bookings',field_selection:{step:'interview',question:'What would you like BLAM8 to help with?',
    choices:['Manage bookings','Follow up quotes'],answer:'Manage bookings'}},
   {role:'assistant',content:'Service exclusions: We do not offer short stays. Does this look right?',
    knowledge_card:{batch_id:'review',version:'v1',focus_hash:'exclusions',focus:{kind:'note',id:'exclusions'},
      actions:[{action:'keep',label:'Keep note'},{action:'discard',label:'Leave out'}],selected:'keep',state:'prepared'}},
   {role:'assistant',content:'Service area: Please provide a postcode. Does this look right?',
    knowledge_card:{batch_id:'review',version:'v1',focus_hash:'area',focus:{kind:'note',id:'area'},
      actions:[{action:'keep',label:'Keep note'},{action:'discard',label:'Leave out'}]}},
   {role:'user',content:'Your choice: Service area — Reviewed to keep (review choice; not final Save).'},
   {role:'assistant',content:'Knowledge review finished.',trail:[{label:'Reviewed source'}],links:[{label:'Previous settings',href:'/app/crm/settings'}]}
 ];
 // The Records page generates a first suggestion on arrival. Let that turn
 // finish writing before adding the earlier conversation to the checkpoint.
 if(area==='records'){
   await until('Blam8DeviceSync.state().payload.messages?.some(m=>m.role==="assistant" && m.guide_stop==="dependants/field")');
   priorReview.push(...await evaluate('Blam8DeviceSync.state().payload.messages'));
 }
 await evaluate('Blam8DeviceSync.transcript('+JSON.stringify(priorReview)+')');
 assert.deepEqual(await evaluate('Blam8DeviceSync.state().payload.messages'),priorReview);
 await cdp('Page.reload');
 await until('window.Blam8DeviceSync?.isReady() && document.querySelector(".guided-question .guided-title") && document.querySelector(".guided-history:not([hidden])")');
 assert(await evaluate('document.querySelector(".guided-question").innerText.trim().length>30'));
 const placement = await evaluate(`(()=>{
   const stream=document.querySelector('.guided-stream'), question=document.querySelector('[aria-label*=decision].guided-question');
   return {offset:question.getBoundingClientRect().top-stream.getBoundingClientRect().top,scroll:stream.scrollTop,
     height:stream.clientHeight,total:stream.scrollHeight, spacer:stream.lastElementChild.offsetHeight};
 })()`);
 assert(Math.abs(placement.offset)<20, JSON.stringify(placement));
 await button('Earlier conversation');
 const priorChoice=await evaluate(`(()=>{
   const selected=[...document.querySelectorAll('.field-guide-completed .field-guide-selected')]
     .find(item=>item.textContent==='Selected: Manage bookings');
   const question=document.querySelector('[aria-label*=decision].guided-question');
   return {above:!!selected && selected.getBoundingClientRect().top<question.getBoundingClientRect().top,
     history:document.querySelector('#bc-messages').innerText.slice(0,800)};
 })()`);
 assert(priorChoice.above,JSON.stringify(priorChoice));
 await button('Current question');
 await button('Earlier conversation');
 assert(await evaluate('document.querySelector("#bc-messages").innerText.includes("Service exclusions") && document.querySelector("#bc-messages").innerText.includes("Your choice: Keep note.")'));
 assert(await evaluate('!document.querySelector("#bc-messages [data-knowledge-guide-actions]") && !document.querySelector("#bc-messages").textContent.includes("Chosen during review") && !document.querySelector("#bc-messages").textContent.includes("review choice; not final Save")'));
 assert.deepEqual(await evaluate('Blam8DeviceSync.state().payload.messages'),priorReview);
 await shot('00-history-context');
 await button('Current question');
 await evaluate(`localStorage.setItem('blam8-theme',${JSON.stringify(theme)});document.documentElement.dataset.theme=${JSON.stringify(theme)};true`);
 await evaluate("window.trustedEvents=[];document.addEventListener('click',e=>trustedEvents.push(e.isTrusted));true");
 await shot('01-question');
 if(area==='pipeline'||area==='held_pipeline'){
   if(area==='pipeline'){
     await type('#bc-input',"Yes. I'd like to track each enquiry as New enquiry, Quote sent, Booked or Declined.");
     await key('Enter','Enter',13);
   }else{
     await until('document.querySelector(".bc-setup-tray").innerText.includes("Review current difference")');
     assert(!await evaluate('document.querySelector(".bc-setup-tray").innerText.includes("Accept changes")'));
     const rejected=await evaluate(`(async()=>{
       const id=document.querySelector('.bc-setup-tray [data-line-id]').dataset.lineId;
       const response=await Blam8DeviceSync.request('/concierge/setup-cards/crm_settings/preview',{
         method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({revision:1,ids:[id]})});
       return {status:response.status,conflict:Blam8DeviceSync.hasConflict()};
     })()`);
     assert.deepEqual(rejected,{status:409,conflict:false});
     await button('Review current difference');
   }
   await until('Blam8GuidedSetup.currentStop()==="crm_settings/stage" && document.querySelector(".bc-setup-tray").innerText.includes("Accept changes")');
   assert(await evaluate(`(() => {
     const row=document.querySelector('.bc-setup-tray [data-line-id]');
     const group=row.parentElement, accept=group.lastElementChild;
     return accept.textContent==='Accept changes' && [...group.querySelectorAll('[data-line-id]')].every(line =>
       (line.compareDocumentPosition(accept) & Node.DOCUMENT_POSITION_FOLLOWING) &&
       ['Edit','Leave'].every(text => [...line.querySelectorAll('button')].some(button => button.textContent===text)));
   })()`));
   const summary=await evaluate('document.querySelector("#progress-picker [data-progress-view]").innerText');
   for(const label of ['New enquiry','Quote sent','Booked','Declined','Proposed changes'])assert(summary.includes(label),summary);
   assert(await evaluate('document.querySelectorAll("[data-stage-row]").length===0'));
   await button('Accept changes');
   if(area==='pipeline'){
     await until('document.querySelectorAll("[data-stage-row]").length===4 && document.querySelector("[data-pending-stages]").hidden');
     assert.deepEqual((await evaluate('Array.from(document.querySelectorAll("[data-stage-row] [name=name]"),el=>el.value)')).sort(),['Booked','Declined','New enquiry','Quote sent']);
     await until('Blam8GuidedSetup.currentStop()==="crm_settings/quiet_days"');
     await until('document.querySelector("#progress-picker [data-days]")?.checkVisibility()');
   }else{
     await until('window.Blam8GuidedSetup?.currentStop()==="dependants/ladder"');
   }
 }else if(area.startsWith('field_review_')){
   await until('window.Blam8DeviceSync?.isReady() && document.querySelector("#field-picker")?.checkVisibility()');
   if(area==='field_review_chat')await until('document.querySelector("#field-picker [data-scope=related] input[type=checkbox]")');
   await evaluate('Blam8DeviceSync.flush()');
   await cdp('Page.addScriptToEvaluateOnNewDocument',{source:`
     window.fieldFrames=[];
     function sampleFields(){
       const picker=document.querySelector('#field-picker'), legacy=document.querySelector('#native-record-fields');
       if(picker)fieldFrames.push({at:Date.now(),boot:document.documentElement.hasAttribute('data-guide-boot'),
         picker:picker.checkVisibility(),legacy:legacy.checkVisibility(),title:document.querySelector('#bc-title')?.textContent,
         record:picker.querySelector('[data-field-intro]')?.textContent});
       if(fieldFrames.length<2000)requestAnimationFrame(sampleFields);
     }requestAnimationFrame(sampleFields);
     const original=window.fetch;
     window.fetch=async function(url,options){
       const result=await original.call(this,url,options);
       if(options?.method==='POST' && ['/concierge/setup-cards/dependants/accept','/app/setup/guide/turn'].some(path=>String(url).endsWith(path))){
         if(String(url).endsWith('/accept'))window.acceptedFieldCard=(await result.clone().json()).card;
         const replay=await original.call(this,url,options);
         window.fieldReplay={status:replay.status,same:JSON.stringify(await replay.json())===JSON.stringify(await result.clone().json())};
       }
       return result;
     };`});
   await evaluate('window.beforeFieldRestore=true');
   await cdp('Page.reload');
   await until('!window.beforeFieldRestore && window.Blam8DeviceSync?.isReady() && document.querySelector("#field-picker")?.checkVisibility()');
   if(area==='field_review_chat'){
     await until('document.querySelector("#field-picker [data-scope=related] input[type=checkbox]")');
     await shot('field-review-before-chat');
     await type('#bc-input','Keep optional phone and access instructions from explicitly supplied emails. Booking requirements are separate.');
     await key('Enter','Enter',13);
   }
   await until('document.querySelector(".bc-setup-tray")?.innerText.includes("Accept changes")');
   assert(await evaluate('document.querySelector("#field-picker [data-field-intro]").textContent.includes("Occupant") && !document.querySelector("#native-record-fields").checkVisibility()'));
   assert(await evaluate('!document.querySelector(".bc-setup-tray .bc-setup-problem") && [...document.querySelectorAll("button")].some(b=>b.textContent==="Decide later")'));
   assert(await evaluate('!document.querySelector("#field-picker [data-add-field]") && !document.querySelector("#field-picker [data-field-choice=needed]").checkVisibility()'));
   assert(await evaluate('document.querySelector("#bc-form [data-field-picker-next]").disabled'));
   await shot('field-review-pending');
   await button('Edit');
   await type('[data-field=label]','Contact phone');
   await button('Keep changes');
   await until('document.querySelector(".bc-setup-tray")?.innerText.includes("Contact phone") && !document.querySelector(".bc-setup-editor")');
   await shot('field-review-edited');
   await button('Accept changes');
   await until('document.querySelector("#field-picker [data-field-intro]")?.textContent.includes("Supplier") && document.querySelector("#field-picker [data-scope=related] input[type=checkbox]")');
   assert(await evaluate('fieldReplay.status===200 && fieldReplay.same'));
   const feedbackVisible=`(() => {
     const message=document.querySelector('[data-guide-acceptance]'), question=document.querySelector('.guided-question');
     const stream=document.querySelector('.guided-stream').getBoundingClientRect();
     const rect=message?.getBoundingClientRect();
     return document.querySelectorAll('[data-guide-acceptance]').length===1 &&
       message.textContent==='Saved Contact phone and Access instructions for Occupant.' &&
       rect.top>=stream.top-1 && rect.bottom<=stream.bottom+1 && question.innerText.includes('Supplier');
   })()`;
   await until(feedbackVisible);
   await shot('field-review-accepted');
   await click('.guided-history');
   const historyTop=await evaluate('document.querySelector(".bc-setup-applied").getBoundingClientRect().top');
   const historyGeometry=()=>evaluate(`(() => {
     const s=document.querySelector('.guided-stream'), q=document.querySelector('.guided-question');
     return {scroll:s.scrollTop,height:s.scrollHeight,viewport:s.clientHeight,question:q.getBoundingClientRect().height,
       anchor:document.querySelector('.bc-setup-applied').getBoundingClientRect().top,
       history:document.querySelector('.guided-history').dataset.readingHistory};})()`);
   const historyTrace=[await historyGeometry()];
   assert(await evaluate('document.querySelector(".guided-history").dataset.readingHistory==="true"'));
   // An unchanged refresh and duplicate verified response must not pull a
   // reader away from history or append another acknowledgement.
   await evaluate('Blam8GuidedSetup.changed()');
   historyTrace.push(await historyGeometry());
   await evaluate('Blam8GuidedSetup.changed(window.acceptedFieldCard)');
   historyTrace.push(await historyGeometry());
   fs.writeFileSync(output+'/history-geometry.json',JSON.stringify(historyTrace,null,2));
   assert(Math.abs(historyTrace.at(-1).anchor-historyTop)<=1,JSON.stringify(historyTrace));
   assert.equal(await evaluate('document.querySelectorAll("[data-guide-acceptance]").length'),1);
   await click('.guided-history');
   await until(feedbackVisible);
   const frames=await evaluate('fieldFrames');
   assert(frames.length>0 && frames.every(f=>!f.legacy && (f.title==="BLAM8 assistant — Setup" || (f.boot && !f.title)) && (f.boot || f.picker)),JSON.stringify(frames.filter(f=>f.legacy || (!f.boot && !f.picker))));
   fs.writeFileSync(output+'/field-review-transitions.json',JSON.stringify(frames,null,2));
   await evaluate('window.beforeFieldRestore=true');
   await cdp('Page.reload');
   await until('!window.beforeFieldRestore && window.Blam8DeviceSync?.isReady() && document.querySelector("#field-picker [data-field-intro]")?.textContent.includes("Supplier") && document.querySelector("#field-picker [data-scope=related] input[type=checkbox]")');
   assert(!await evaluate('document.querySelector(".bc-setup-tray")?.innerText.includes("Accept changes")'));
   await until(feedbackVisible);
   await shot('field-review-restored');
   return;
 }else if(area==='field_empty'||area==='field_failure'){
   const settled=area==='field_failure'?
     'document.querySelector("#field-picker [role=status]")?.textContent.includes("unavailable")':
     'document.querySelector("#field-picker .field-picker-view") && document.querySelector("#field-picker [role=status]").hidden';
   for(let turn=0;turn<2;turn++){
     await until('!window.beforeFieldRestore && window.Blam8DeviceSync?.isReady() && '+settled);
     assert.equal(await evaluate('document.querySelectorAll("#field-picker input[type=checkbox]").length'),0);
     assert(await evaluate('document.querySelector("#field-picker [data-add-field]").checkVisibility()'));
     assert(await evaluate('document.querySelector("#field-picker [data-field-choice=needed]").disabled'));
     await shot('field-'+area+'-'+turn);
     if(!turn){await evaluate('window.beforeFieldRestore=true');await cdp('Page.reload');}
   }
   return;
 }else if(area==='contact_fields'){
   await type('#bc-input',"Yes. I'd like to keep a phone number. It's optional and only I should see it.");
   await key('Enter','Enter',13);
   await until('Blam8GuidedSetup.currentStop()==="crm_fields/contact_field" && document.querySelector(".bc-setup-tray").innerText.includes("Accept changes")');
   const summary = '[data-pending-contact-fields]';
   assert(await evaluate(`document.querySelector('${summary}').innerText.includes('Phone number') && document.querySelector('${summary}').innerText.includes('Hidden from other staff')`));
   assert(!await evaluate('document.querySelector(".guided-navigation").innerText.includes("Not needed") && document.querySelector(".guided-navigation").innerText.includes("Needed")'));
   const card = '.bc-setup-line';
   const changes = await evaluate(`document.querySelector('${card} details').textContent`);
   assert(changes.includes('When missing: Never ask') && changes.includes('Requirement: Optional'), changes);
   assert(changes.includes('Staff visibility: Private-detail access required'), changes);
   assert(!/Recall days|valid months|Not set|passive|durability|Reminder|Choices:/.test(changes), changes);
   const defaults = await evaluate(`Array.from(document.querySelectorAll('${card} details')).find(el=>el.querySelector('summary').textContent==='Defaults used')?.textContent`);
   assert(defaults && defaults.includes('Format: Text') && defaults.includes('Expiry: Does not expire'), defaults);
   assert.equal(await evaluate(`getComputedStyle(document.querySelector('${card}')).borderTopWidth`),'0px');
   await until('document.querySelector(".bc-setup-applied")?.classList.contains("guided-earlier") && !document.querySelector(".guided-history").hidden');
   await click('.guided-history');
   await click('.bc-setup-applied summary',true);
   await until('document.querySelector(".bc-setup-applied[open]")?.innerText.includes("Pending review: Phone number")');
   await click('.guided-history');
   await shot('02-contact-proposed');
   const peerTab=await cdp('Target.createTarget',{url:`http://127.0.0.1:${appPort}/app/crm/fields`});
   const peer=(await cdp('Target.attachToTarget',{targetId:peerTab.targetId,flatten:true})).sessionId;
   await until('window.Blam8DeviceSync?.isReady() && document.querySelector("[data-pending-contact-fields]:not([hidden])")',peer);
   // Record even a short-lived warning on the old document before the refresh.
   const watchWarnings=`new MutationObserver(()=>{if(document.querySelector('[data-setup-reload]'))
     sessionStorage.setItem('testSawReloadWarning','yes');}).observe(document.body,{subtree:true,childList:true});true`;
   await evaluate(watchWarnings,peer);
   await cdp('Page.bringToFront');
   await evaluate(watchWarnings);
   await evaluate('window.beforeContactSave=true');
   await button('Accept changes');
   await until('!window.beforeContactSave && window.Blam8GuidedSetup?.currentStop() && Blam8GuidedSetup.currentStop()!=="crm_fields/contact_field" && document.querySelector("[data-pending-contact-fields]").hidden');
   assert.equal(await evaluate('sessionStorage.getItem("testSawReloadWarning")'),null);
   assert(!await evaluate('!!document.querySelector("[data-setup-reload]")'));
   await until('sessionStorage.getItem("testSawReloadWarning")==="yes" || [...document.querySelectorAll("input[name=label]")].some(e=>e.value==="Phone number")',peer);
   await cdp('Target.closeTarget',{targetId:peerTab.targetId});
   const fieldsLayout = await evaluate(`Array.from(document.querySelectorAll('.add-field')).map(form=>{
     const panel=form.closest('.field-panel'), card=form.closest('[data-onboarding-card]');
     const left=form.getBoundingClientRect().left-card.getBoundingClientRect().left;
     const hint=form.querySelector('[name=extraction_hint]').getBoundingClientRect();
     return {entity:form.elements.entity.value, left, hint:hint.width, form:form.clientWidth,
       fits:panel.scrollWidth<=panel.clientWidth+1};
   })`);
   assert.deepEqual(fieldsLayout.map(row=>row.entity),['contact','company','deal']);
   assert(fieldsLayout.every(row=>row.left<=28 && row.hint>=row.form-2 && row.fits),JSON.stringify(fieldsLayout));
   const visibility=await evaluate(`(()=>{
     const form=document.querySelector('[data-record-entity=contact] .add-field');
     const {field_type,durability,options,recall_days,valid_months}=form.elements;
     function visible(control){return !control.disabled && !!control.getClientRects().length;}
     function choose(control,value){control.value=value;control.dispatchEvent(new Event('change',{bubbles:true}));}
     const textOnly=!visible(options)&&!visible(durability)&&!visible(recall_days);
     choose(field_type,'dropdown');const dropdown=visible(options)&&!visible(durability);
     choose(field_type,'date');const date=visible(durability)&&!visible(options)&&!visible(recall_days);
     choose(durability,'expires');const expires=visible(recall_days)&&visible(valid_months);
     choose(durability,'once');choose(field_type,'text');
     return {textOnly,dropdown,date,expires};
   })()`);
   assert.deepEqual(visibility,{textOnly:true,dropdown:true,date:true,expires:true});
   await evaluate(`document.querySelector('.add-field input[value=company]').closest('.field-panel').scrollIntoView({block:'start'})`);
   await shot('05-companies-and-deals');
   await until('Blam8GuidedSetup.currentStop()==="need.company_fields" && document.querySelector(".guided-target")?.dataset.recordEntity==="company"');
   assert.equal(await evaluate('location.pathname'),'/app/crm/fields');
   await click('#bc-close');await until('!document.body.classList.contains("guided-running") && document.querySelector("#bc-panel").classList.contains("hidden")');
   assert.equal(await evaluate('!!document.querySelector(".guided-resume")'),false);
   // Closing the dock animates the page width. The help link moves with its header.
   await evaluate('new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))).then(()=>Promise.all(document.getAnimations().filter(a=>a.transitionProperty==="padding-right").map(a=>a.finished.catch(()=>{}))))');
   await click('main a[href="/help"]');
   await until('!document.querySelector("#bc-panel").classList.contains("hidden")');
   await button('Resume guided setup');await until('document.body.classList.contains("guided-running")');
   await button('Needed');await until('Blam8GuidedSetup.currentStop()==="editor.company_fields"');
   await button('Next');await until('Blam8GuidedSetup.currentStop()==="need.deal_fields" && document.querySelector(".guided-target")?.dataset.recordEntity==="deal"');
   await button('Not needed');await until('window.Blam8GuidedSetup?.currentStop()==="relevance.records.progress" && location.pathname==="/app/crm/settings"');
 }else if(area==='knowledge_conflict'){
   await until('document.querySelector(".guided-knowledge-conflict")?.innerText.includes("Within 14 days")');
   assert(await evaluate('document.querySelector(".guided-knowledge-conflict").innerText.includes("Before work begins") && !document.querySelector("[name=payment_terms][data-proposed]")'));
   await shot('02-knowledge-conflict');
   await button('Use updated answer');
   await until('!document.querySelector(".guided-knowledge-conflict") && document.querySelector("[name=payment_terms][data-proposed]")?.value==="Before work begins"');
   await until('(()=>{const r=document.querySelector("[name=payment_terms]").getBoundingClientRect();return r.top>=0&&r.bottom<=document.querySelector("#bc-panel").getBoundingClientRect().top})()');
   assert(await evaluate('!document.querySelector("[data-guided-refresh]")'));
   await shot('03-resolved-proposal');
   await evaluate('window.beforeKnowledgeAccept=true');await button('Accept changes');
   await until('!window.beforeKnowledgeAccept && window.Blam8GuidedSetup?.currentStop() && Blam8GuidedSetup.currentStop()!=="invoice_settings/default_quote_valid_days" && document.querySelector("[name=payment_terms]")?.value==="Before work begins"');
   await shot('04-resolved-saved');
 }else if(area==='hours'){
   const original=await evaluate('Array.from(Blam8ProposalForms.data(document.querySelector("#scheduling")).getAll("working_days"))');
   await type('#bc-input','Bookings are available on Mondays and Wednesdays only.');await key('Enter','Enter',13);
   await until('document.querySelectorAll("[name=working_days][data-proposed]").length===7 && document.querySelector(".bc-setup-tray")?.textContent.includes("Accept changes")');
   assert.deepEqual(await evaluate('[...document.querySelectorAll("[name=working_days]:checked")].map(e=>e.value)'),['mon','wed']);
   assert.deepEqual(await evaluate('Array.from(Blam8ProposalForms.data(document.querySelector("#scheduling")).getAll("working_days"))'),original);
   assert(await evaluate('[...document.querySelectorAll("[name=working_days]")].every(e=>e.disabled)'));
   await shot('02-exact-weekdays');
   await evaluate("window.nativeBeforeAccept='old-document'");
   await button('Accept changes');
   // The checked boxes can render before the guide is restored. A missing
   // stop during reload must not count as advancing to the next question.
   await until(`window.nativeBeforeAccept!=="old-document" && window.Blam8DeviceSync?.isReady()
     && window.Blam8GuidedSetup?.currentStop() && Blam8GuidedSetup.currentStop()!=="diary_settings/working_days"
     && document.querySelector(".guided-stream") && !document.querySelector("[data-proposed]")
     && [...document.querySelectorAll("[name=working_days]:checked")].map(e=>e.value).join(",")==="mon,wed"`);
   assert.deepEqual(await evaluate('[...document.querySelectorAll("[name=working_days]:checked")].map(e=>e.value)'),['mon','wed']);
   await shot('04-weekdays-saved');
 }else if(area!=='diary'){
   if(area==='records'){
     const saveVisible="document.querySelector('#dep-form [type=submit]').getClientRects().length > 0";
     async function checkSave(expected) { await until('('+saveVisible+') === '+expected); }
     const editForm=async(selector,value)=>evaluate(`(()=>{const field=document.querySelector(${JSON.stringify(selector)});field.value=${JSON.stringify(value)};field.dispatchEvent(new Event('input',{bubbles:true}));})()`);
     await checkSave(false);
     await evaluate("document.querySelector('#add-ladder').click()");
     await checkSave(false);
     const widths=await evaluate(`(()=>{
       const form=document.querySelector('#dep-form');
       const label=form.querySelector('[name=l_label]'),notify=form.querySelector('[name=l_notify]');
       return [form.clientWidth,label.offsetWidth,notify.offsetWidth,form.scrollWidth];
     })()`);
     assert(widths[1]>=widths[0]-36 && widths[2]>=widths[0]-36 && widths[3]<=widths[0]+1,JSON.stringify(widths));
     await shot('01-progress-editor');
     await editForm('[name=l_label]','Booking status');await editForm('[name=l_levels]','Enquiry, Confirmed');
     await checkSave(true);await editForm('[name=l_label]','');await checkSave(false);
     await evaluate("document.querySelector('.remove-ladder').click();document.querySelector('#add-group').click()");
     await checkSave(false);await editForm('[name=g_label]','Item');await editForm('[name=f_label]','Reference');
     await checkSave(true);
     await shot('01-record-type-editor');
     await evaluate("document.querySelector('.remove-group').click()");
     await checkSave(false);
   }
   await type('#bc-input',area==='records'?'Track Items with an optional text Reference, remembered once. It never blocks a booking.':
      'No VAT, no business details printed; payment terms On completion, quotes valid 30 days. Prices exclude VAT.');
   await key('Enter','Enter',13);await until('document.querySelector(".bc-setup-tray")?.innerText.includes("Accept changes")');
   await shot('02-proposed');
   if(area==='records'){
     assert(await evaluate('!document.querySelector(".bc-setup-tray .bc-setup-problem") && document.querySelector("#add-group.guided-target")'));
     const cards=await(await fetch(`http://127.0.0.1:${appPort}/concierge/setup-cards`)).json();
     const card=cards.cards.find(c=>c.page==='dependants'),line=card.lines.find(l=>l.name==='field');
     const selector='.bc-setup-tray [data-line-id="'+line.id+'"] .bc-setup-actions > button:first-child';
     assert.equal(await evaluate('document.querySelector('+JSON.stringify(selector)+').textContent'),'Edit');
     await evaluate('document.querySelector('+JSON.stringify(selector)+').scrollIntoView({block:"center"})');
     await click(selector);
     await type('[data-field=label]','Owner reference');await button('Keep changes');
     await until('document.querySelector(".bc-setup-tray").innerText.includes("Owner reference")');
     await until('document.querySelector("[data-pending-rows~=group]")?.innerText.includes("Owner reference")');
   }else{
     await type('[name=payment_terms]','After completion');await key('Tab','Tab',9);
     await until('document.querySelector(".bc-setup-tray").innerText.includes("After completion")');
   }
   await shot('03-edited');
   const acceptedStop=await evaluate('Blam8GuidedSetup.currentStop()');
   await evaluate("window.nativeBeforeAccept='old-document'");await button('Accept changes');
   await until(`window.nativeBeforeAccept!=="old-document" && window.Blam8DeviceSync?.isReady() && window.Blam8GuidedSetup?.currentStop() && Blam8GuidedSetup.currentStop()!==${JSON.stringify(acceptedStop)}`);
   await shot('04-saved');
   assert(await evaluate('document.documentElement.scrollWidth<=innerWidth+1 && document.getElementById("bc-input").getBoundingClientRect().bottom<=innerHeight+1'));
   console.log('Native '+area+' question, existing card edit, exact Accept and saved receipt passed');
 }else{
 const composerNext='document.querySelector("#bc-form .guided-composer-next")?.checkVisibility()';
 const composerSend='document.querySelector("#bc-send").checkVisibility()';
 await until(composerNext+' && !'+composerSend);
 assert(!await evaluate('[...document.querySelectorAll(".guided-navigation button")].some(b=>b.textContent==="Next")'));
 await type('#bc-input','A draft');
 assert(await evaluate(composerSend+' && !'+composerNext));
 assert(await evaluate('document.querySelector("#bc-send").textContent==="Next" && document.querySelector("#bc-send").getBoundingClientRect().width<90'));
 await key('a','KeyA',65,2);await key('Backspace','Backspace',8);
 assert(await evaluate(composerNext+' && !'+composerSend));
 await type('#bc-input','  ');await key('Enter','Enter',13);
 assert(await evaluate(composerNext+' && Blam8GuidedSetup.currentStop()==="diary_settings/min_notice_hours"'));
 // Lose a completed response at transport level. Only the original operation
 // may be replayed; observe the assistant on every animation frame meanwhile.
 await evaluate(`(() => {
   const original=window.fetch.bind(window), panel=document.querySelector('#bc-panel');
   const style=getComputedStyle(panel).backgroundColor;
   window.recoveryFrames=[];window.recoveryOperations=[];window.observeRecovery=true;
   function frame(){
     recoveryFrames.push({current:document.body.classList.contains('guided-running'),
       stream:!!document.querySelector('.guided-stream #bc-messages'),
       style:getComputedStyle(panel).backgroundColor===style,
       label:document.querySelector('#bc-send').textContent==='Next'});
     if(observeRecovery)requestAnimationFrame(frame);
   }requestAnimationFrame(frame);
   window.fetch=async function(url,options){
     const result=await original(url,options);
     if(String(url).endsWith('/app/setup/guide/turn') && options?.method==='POST'){
       recoveryOperations.push(options.headers['X-Blam8-Operation']);
       if(recoveryOperations.length===1){
         await result.arrayBuffer();
         if(${+widthText===320})return new Response(new ReadableStream({start(controller){controller.error(new TypeError('Synthetic body lost'));}}),{status:result.status,headers:result.headers});
         throw new TypeError('Synthetic response lost');
       }
     }
     return result;
   };
 })()`);
 await type('#bc-input','We need 24 hours notice and allow bookings 60 days ahead.');await click('#bc-send');
 await until(composerNext+' && !'+composerSend);
 await until('document.querySelector("[name=horizon_days]")?.value==="60" && document.querySelectorAll("[data-proposed]").length===2 && document.querySelector(".bc-setup-tray")?.textContent.includes("Accept changes")');
 assert(await evaluate('document.querySelector("[name=min_notice_hours]").value==="24"'));
 const recovery=await evaluate('observeRecovery=false;({frames:recoveryFrames,operations:recoveryOperations})');
 assert(recovery.frames.length>0 && recovery.frames.every(f=>f.current&&f.stream&&f.style&&f.label));
 assert.equal(recovery.operations.length,2);assert.equal(recovery.operations[0],recovery.operations[1]);
 assert(await evaluate('document.querySelector(".guided-composer-next").getAttribute("aria-disabled")==="true"'));
 fs.writeFileSync(output+'/recovery-transitions.json',JSON.stringify(recovery,null,2));
 await shot('02-proposed');
 if(+widthText===390){
   await button('Expand page');
   assert(await evaluate('document.body.classList.contains("guided-page-expanded")'));
   await shot('02-expanded-page');
   await button('Return to conversation');
   await cdp('Emulation.setDeviceMetricsOverride',{width:390,height:420,deviceScaleFactor:1,mobile:false});
   await until('innerHeight===420 && getComputedStyle(document.documentElement).getPropertyValue("--guided-viewport")==="420px"');
   await evaluate('new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))');
   await shot('02-reduced-viewport');
   assert(await evaluate('document.querySelector("main").getBoundingClientRect().bottom<=document.querySelector("#bc-panel").getBoundingClientRect().top+1'));
   await cdp('Emulation.setDeviceMetricsOverride',{width:390,height:+heightText,deviceScaleFactor:1,mobile:false});
   await until('getComputedStyle(document.documentElement).getPropertyValue("--guided-viewport")==='+JSON.stringify(heightText+'px'));
 }
 assert.equal(await evaluate('document.documentElement.dataset.theme'),theme);
 if(theme==='dark')assert(await evaluate('parseInt(getComputedStyle(document.querySelector(".bc-setup-tray")).backgroundColor.match(/\\d+/)[0],10)<80'));
 // The real sync checkpoint contains pre-projection native values, never 24/60.
 await evaluate('Blam8DeviceSync.flush()');
 const snapshot=await evaluate('Blam8DeviceSync.state().payload.form');
 assert(!Object.values(snapshot||{}).some(f=>f.values?.horizon_days?.[0]==='60'));
 assert(await evaluate('document.querySelector("#scheduling [data-save-row]").hidden'));
 const other=await cdp('Target.createTarget',{url:`http://127.0.0.1:${appPort}/app/diary/settings`});
 const follower=(await cdp('Target.attachToTarget',{targetId:other.targetId,flatten:true})).sessionId;
 await cdp('Page.enable',{},follower);
 await until('window.Blam8DeviceSync?.isReady() && document.querySelector("[name=horizon_days]")?.value==="60"',follower);
 assert(await evaluate('Blam8ProposalForms.data(document.querySelector("#scheduling")).get("horizon_days")!=="60"',follower));
 await cdp('Page.bringToFront');
 // Native Enter on the real proposed input must not submit its owning form.
 await click('[name=horizon_days]');await key('Enter','Enter',13);
 assert(await evaluate('location.pathname==="/app/diary/settings" && document.querySelector("[name=horizon_days]").value==="60"'));
 await type('[name=horizon_days]','45');await key('Tab','Tab',9);
 await until('document.querySelector("[data-line-id]") && document.querySelector("[name=horizon_days]").value==="45" && document.querySelector(".bc-setup-tray").innerText.includes("45")');
 await shot('03-edited');
 // Real follower restore retains unrelated local work and never restores a
 // projected value as an approved native value.
 const originalBuffer=await evaluate('document.querySelector("[name=buffer_minutes]").value');
 await button('All Diary settings');
 await type('[name=buffer_minutes]','10');await key('Tab','Tab',9);await evaluate('Blam8DeviceSync.flush()');
 await cdp('Page.reload',{},follower);
 await until('window.Blam8DeviceSync?.isReady() && document.querySelector("[name=buffer_minutes]")?.value==="10"',follower);
 assert(await evaluate('document.querySelector("[name=horizon_days]").value!=="60" && Blam8ProposalForms.data(document.querySelector("#scheduling")).get("buffer_minutes")==="10"',follower));
 await type('[name=buffer_minutes]',originalBuffer);await key('Tab','Tab',9);await evaluate('Blam8DeviceSync.flush()');
 await cdp('Page.reload',{},follower);
 await until('window.Blam8DeviceSync?.isReady() && document.querySelector("[name=horizon_days]")?.value==="45"',follower);
 assert(await evaluate(`![...document.querySelectorAll('.guided-navigation button')].some(b=>b.textContent==='Back')`));
 const closeStop=await evaluate('Blam8GuidedSetup.currentStop()');
 await click('#bc-close');await until('!document.querySelector("#bc-panel").checkVisibility()');
 await click('#bc-bubble');await until('Blam8GuidedSetup.active() && document.querySelectorAll("[data-proposed]").length===2');
 assert.equal(await evaluate('Blam8GuidedSetup.currentStop()'),closeStop);
 const trusted=await evaluate('window.trustedEvents.length>=7 && window.trustedEvents.every(Boolean)');assert(trusted);
 await evaluate("window.nativeBeforeAccept='old-document'");
 await button('Accept changes');
 await until('window.nativeBeforeAccept!=="old-document" && window.Blam8DeviceSync?.isReady() && window.Blam8GuidedSetup?.currentStop() && Blam8GuidedSetup.currentStop()!=="diary_settings/min_notice_hours"');
 assert(await evaluate('document.querySelector("[name=horizon_days]").value==="45" && document.querySelector("[name=min_notice_hours]").value==="24"'));
 await shot('04-saved');
 // Device sync defers refresh while the follower tab is hidden.
 await cdp('Page.bringToFront',{},follower);
 // The visibility handler refreshes and can replace the document. Wait for
 // the restored page instead of calling into the outgoing document.
 await until('document.visibilityState==="visible" && window.Blam8DeviceSync?.isReady() && window.Blam8GuidedSetup?.currentStop() && Blam8GuidedSetup.currentStop()!=="diary_settings/min_notice_hours"',follower);
 assert(await evaluate('document.querySelector("[name=horizon_days]").value==="45" && document.querySelectorAll("[data-proposed]").length===0',follower));
 await cdp('Target.closeTarget',{targetId:other.targetId});
 const measured=await evaluate('({overflow:document.documentElement.scrollWidth>innerWidth+1,composer:document.getElementById("bc-input").getBoundingClientRect().toJSON(),viewport:{width:innerWidth,height:innerHeight}})');
 measured.trusted=trusted;
 assert.equal(measured.overflow,false);assert.equal(measured.trusted,true);
 assert(measured.composer.bottom<=+heightText+1);
 fs.writeFileSync(output+'/native-measurements.json',JSON.stringify(measured,null,2));
 console.log('Trusted answer, projection, native submit guard, direct edit, Next/Back, same-thread reopen and exact Accept passed');
 }
 // A new section on the same native page updates display state only.
 const beforeProgress=await evaluate('location.href');
 await evaluate(`document.dispatchEvent(new CustomEvent('onboarding:progress',{detail:{current:'charges',groups:[{key:'diary',done:true},{key:'records',done:false},{key:'charges',done:false}]}}))`);
 assert(await evaluate(`document.querySelector('[data-current-step]').getAttribute('aria-label')==='Step 6: Charges and payments, current step' && document.querySelector('[data-tuning-step="diary"] .onboarding-step-toggle').getAttribute('aria-label').endsWith(', completed') && !document.querySelector('[data-tuning-step="records"] .onboarding-step-toggle').getAttribute('aria-label').includes('completed')`));
 if(await evaluate('document.body.hasAttribute("data-wide-story")')){
   await click('[data-story-slot="diary"] .story-toggle');
 }else{
   await click('[data-tuning-step="diary"] [data-step-name-toggle]');
 assert(await evaluate(`document.querySelector('[data-tuning-step="diary"] [data-step-name-toggle]').getAttribute('aria-expanded')==='true' && document.querySelectorAll('[data-current-step]').length===1`));
 }
 assert.equal(await evaluate('location.href'),beforeProgress);
}catch(e){try{await shot('failure');fs.writeFileSync(output+'/failure-geometry.json',JSON.stringify(await evaluate('({main:document.querySelector("main")?.getBoundingClientRect().toJSON(),panel:document.getElementById("bc-panel")?.getBoundingClientRect().toJSON(),height:innerHeight,width:innerWidth})'),null,2));}catch(_){}throw e;}finally{socket.close();}
}
await replay();
