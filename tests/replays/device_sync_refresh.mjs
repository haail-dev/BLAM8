// Exercise the shipped event-read scheduler without starting the application.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
const source=fs.readFileSync('src/app/static/device_sync.js','utf8');
const start=source.indexOf('  async function refresh() {');
const refresh=source.slice(start,source.indexOf('  function serial(',start));
const timers=new Map();let timer=0,reads=0,applied=0,release=null;
const context=vm.createContext({polling:false,initialized:true,conflict:false,adapter:null,flow:false,
  refreshPending:false,refreshRetry:null,document:{visibilityState:'visible'},window:{},Promise,
  setTimeout:fn=>{timers.set(++timer,fn);return timer;},clearTimeout:id=>timers.delete(id),
  read:()=>{reads++;return release===null?Promise.resolve({revision:reads}):new Promise(r=>release=r);},
  apply:()=>applied++,
});
vm.runInContext(refresh,context);
await context.refresh();assert.equal(reads,1);assert.equal(applied,1);assert.equal(timers.size,0);
context.adapter={busy:()=>true};await context.refresh();await context.refresh();
assert.equal(reads,1);assert.equal(timers.size,1,'Only one pending local-work retry');
context.adapter.busy=()=>false;const retry=[...timers.values()][0];timers.clear();await retry();
assert.equal(reads,2);assert.equal(applied,2);assert.equal(timers.size,0);
release=true;const first=context.refresh();await Promise.resolve();await context.refresh();
assert.equal(reads,3);const resolve=release;release=null;resolve({revision:3});await first;
for(let i=0;i<5;i++)await Promise.resolve();
assert.equal(reads,4);assert.equal(applied,4,'Change during read must not be dropped');
context.document.visibilityState='hidden';await context.refresh();assert.equal(reads,4);
context.document.visibilityState='visible';await context.refresh();assert.equal(reads,5);
assert(!source.includes('setInterval('),'No idle workspace polling timer');
// A request can begin idle and finish after local work starts. Exercise the
// production apply guard, not a stub that always consumes the response.
context.states={};context.window={};context.channel=()=> 'assistant';
vm.runInContext(source.slice(source.indexOf('  function apply('),source.indexOf('  async function read(')),context);
context.adapter={busy:()=>false,set:()=>{}};
release=true;const raced=context.refresh();await Promise.resolve();
context.adapter.busy=()=>true;
const finish=release;release=null;finish({revision:6,payload:{messages:[]}});await raced;
assert.equal(context.states.assistant,undefined,'Busy form must not consume the read');
assert.equal(timers.size,1,'Read discarded during local work must schedule recovery');
context.adapter.busy=()=>false;const recover=[...timers.values()][0];timers.clear();await recover();
assert(context.states.assistant,'Deferred read must reach the workspace after local work');
console.log('Workspace event reads: idle, busy, coalescing, hidden and resumed states passed.');
