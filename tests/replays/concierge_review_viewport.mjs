// Set exact CSS viewport sizes in the disposable local test browser, then navigate.
// Chrome's --window-size alone clamps narrow windows and includes browser chrome.
import assert from 'node:assert/strict';
const [debugPort, appPort, width, height] = process.argv.slice(2).map(Number);
for(const n of [debugPort,appPort])assert(Number.isInteger(n)&&n>0&&n<65536);
assert([390,960,1440].includes(width)&&[500,844,1040].includes(height));
const targets=await(await fetch(`http://127.0.0.1:${debugPort}/json/list`)).json();
const address=new URL(targets.find(t=>t.type==='page').webSocketDebuggerUrl);
assert.equal(address.hostname,'127.0.0.1');assert.equal(address.port,String(debugPort));
const socket=new WebSocket(address);await new Promise((r,j)=>{socket.onopen=r;socket.onerror=j;});
let seq=0;const pending=new Map();
socket.onmessage=e=>{const d=JSON.parse(e.data),p=pending.get(d.id);if(p){pending.delete(d.id);d.error?p.reject(d.error):p.resolve(d.result);}};
const call=(method,params)=>new Promise((resolve,reject)=>{const id=++seq;pending.set(id,{resolve,reject});socket.send(JSON.stringify({id,method,params}));});
try {
  await call('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:1,mobile:false});
  await call('Page.navigate',{url:`http://127.0.0.1:${appPort}/`});
  // Emulation belongs to this attachment; keep it until the assertions finish.
  const deadline=Date.now()+20000;
  while(Date.now()<deadline) {
    const r=await call('Runtime.evaluate',{expression:'Boolean(window.reviewComplete)',returnByValue:true});
    if(r.result.value)break;
    await new Promise(r=>setTimeout(r,50));
  }
} finally {socket.close();}
