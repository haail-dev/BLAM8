// Runs the complete shipped panel controller in an isolated native document.
// Only HTTP response transport is substituted; no account or live browser is used.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {spawnSync} from 'node:child_process';
import {pathToFileURL} from 'node:url';

const candidates = [process.env.BLAM8_TEST_CHROMIUM_BIN,
  ...['PROGRAMFILES', 'PROGRAMFILES(X86)', 'LOCALAPPDATA'].map(key =>
    process.env[key] && path.join(process.env[key], 'Google/Chrome/Application/chrome.exe')),
  '/usr/bin/google-chrome', '/usr/bin/google-chrome-stable', '/usr/bin/chromium', '/usr/bin/chromium-browser'];
const chrome = candidates.find(p => p && fs.existsSync(p));
assert(chrome, 'Chromium is required; set BLAM8_TEST_CHROMIUM_BIN.');
const source = fs.readFileSync(process.argv[2] || 'src/app/static/concierge_panel.js', 'utf8');
const styles = [...fs.readFileSync('src/app/templates/app/_concierge_panel.html', 'utf8')
  .matchAll(/<style>([\s\S]*?)<\/style>/g)].map(m => m[0]).join('\n');
const cache = path.resolve('.cache'); fs.mkdirSync(cache, {recursive: true});
for (const width of [1440, 390]) {
  const dir = fs.mkdtempSync(path.join(cache, 'concierge-history-'));
  try {
    const html = `<!doctype html><meta charset="utf-8">${styles}
<style>#cz-root {width:${Math.min(width - 30, 720)}px} #cz-messages {height:440px;overflow:auto;overflow-anchor:none}
.cz-message-bubble {box-sizing:border-box;min-height:95px;padding:12px;white-space:pre-wrap}
.cz-mode-section {display:flow-root} .cz-origin-label {display:block} [hidden] {display:none!important}</style>
<div id="cz-root"><div id="cz-messages"></div><form id="cz-form"><textarea id="cz-input"></textarea>
<button id="cz-send">Send</button></form><button id="cz-clear">Clear</button></div><pre id="result">RUNNING</pre>
<script>
window.errors=[];window.addEventListener('error', e=>errors.push(e.message));
window.historyReads=0;window.releaseHistory=null;window.deferHistory=false;
window.rows=Array.from({length:35},(_,i)=>({id:i+1,text:'Saved message '+(i+1)}));
window.renderRows=()=>rows.map(r=>'<div class="cz-message-bubble cz-message-assistant" data-cz-message-id="m'+r.id+'" data-cz-created="2026-01-01T00:00:00Z" data-cz-order="'+r.id+'" data-cz-origin="typed" data-cz-role="assistant" data-cz-turn-id="t'+r.id+'">'+r.text+'</div>').join('');
document.querySelector('#cz-messages').innerHTML=renderRows();
window.fetch=async url=>{
  url=String(url);
  if(url==='/concierge/business/history'){
    historyReads++; const snapshot=renderRows();
    if(deferHistory){deferHistory=false;await new Promise(r=>releaseHistory=r);}
    return new Response(JSON.stringify({html:snapshot}),{status:200});
  }
  if(url.includes('context_only'))return new Response(JSON.stringify({messages:[]}),{status:200});
  return new Response(JSON.stringify({items:[],waiting:[],done:[],groups:[]}),{status:200});
};
</script><script>${source.replaceAll('</script', '<\\/script')}</script><script>
(async()=>{
 const pause=ms=>new Promise(r=>setTimeout(r,ms));
 const check=(yes,why)=>{if(!yes)throw Error(why);};
 const box=document.querySelector('#cz-messages');
 const message=id=>box.querySelector('[data-cz-message-id="m'+id+'"]');
 const near=(a,b)=>Math.abs(a-b)<2;
 const event=()=>window.dispatchEvent(new Event('blam8:concierge-message'));
 try {
  await pause(150);
  check(!errors.length,errors.join('; '));
  check(box.scrollHeight>box.clientHeight*3,'Fixture must have a long transcript');
  box.scrollTop=700;const top=box.scrollTop;const count=historyReads;
  await pause(6500);
  check(historyReads===count,'Idle panel polled history');
  check(near(box.scrollTop,top),'Idle panel moved the reader');
  window.dispatchEvent(new Event('blam8:device-sync'));await pause(100);
  check(historyReads===count,'Unrelated setup checkpoint fetched chat history');
  for(let i=0;i<3;i++){event();await pause(100);check(near(box.scrollTop,top),'Unchanged refresh moved the reader');}
  const anchor=Array.from(box.querySelectorAll('[data-cz-message-id]')).find(n=>n.getBoundingClientRect().bottom>box.getBoundingClientRect().top);
  const anchorY=anchor.getBoundingClientRect().top;
  rows.push({id:36,text:'New message from another device'});event();await pause(100);
  check(!!message(36),'New message missing');
  check(near(anchor.getBoundingClientRect().top,anchorY),'New message interrupted reading');
  rows.unshift({id:0,text:'Earlier persisted message'});event();await pause(100);
  check(near(anchor.getBoundingClientRect().top,anchorY),'Inserted history moved the visible message');
  box.scrollTop=box.scrollHeight;
  rows.push({id:37,text:'Follow this new message'});event();await pause(100);
  check(box.scrollHeight-box.scrollTop-box.clientHeight<2,'Reader at bottom stopped following');
  // A second event while the request is in flight must trigger another read.
  deferHistory=true;event();await pause(100);
  rows.push({id:38,text:'Persisted during history read'});event();releaseHistory();await pause(150);
  check(!!message(38),'Concurrent notification was dropped');
  rows.push({id:39,text:'Missed while disconnected'});
  window.dispatchEvent(new Event('blam8:stream-reconnected'));await pause(100);
  check(!!message(39),'Reconnect did not recover history');
  check(!errors.length,errors.join('; '));
  document.querySelector('#result').textContent='PASS: idle, unchanged, appended, inserted, following, in-flight, reconnect';
 }catch(e){document.querySelector('#result').textContent='FAIL: '+e.stack;}
})();
</script>`;
    const fixture = path.join(dir, 'fixture.html'); fs.writeFileSync(fixture, html);
    const run = spawnSync(chrome, ['--headless', '--disable-gpu', '--no-sandbox', '--disable-extensions',
      '--disable-background-networking', '--no-first-run', '--no-default-browser-check',
      '--host-resolver-rules=MAP * ~NOTFOUND', '--disable-sync', '--user-data-dir='+path.join(dir,'profile'),
      '--window-size='+width+',900', '--dump-dom', '--virtual-time-budget=12000', pathToFileURL(fixture).href],
      {encoding:'utf8',timeout:40000,windowsHide:true,maxBuffer:8*1024*1024});
    assert.ifError(run.error);
    const result = /<pre id="result">([\s\S]*?)<\/pre>/.exec(run.stdout)?.[1];
    assert(result?.startsWith('PASS:'), result || run.stderr || 'No browser result');
    console.log(width+'px '+result);
  } finally {
    assert.equal(path.dirname(dir),cache);
    fs.rmSync(dir,{recursive:true,force:true,maxRetries:5,retryDelay:150});
  }
}
