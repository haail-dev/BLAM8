import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';

const guide=fs.readFileSync('src/app/static/guided_setup.js','utf8');
const cards=fs.readFileSync('src/app/static/setup_cards.js','utf8');
function between(source,start,end){
  const a=source.indexOf(start),b=source.indexOf(end,a);
  assert(a>=0&&b>a,'Runtime source boundary changed');return source.slice(a,b);
}
const stop='relevance.records.information';
const receipt={id:'card-a',revision:9,page:'dependants',last_action:{kind:'accept',changes:[
  {id:'phone',name:'field',fields:{kind:'Occupant'},after:{label:'Phone number'}},
  {id:'access',name:'field',fields:{kind:'Occupant'},after:{label:'Access instructions'}}]},
  lines:[{id:'phone',status:'applied'},{id:'access',status:'applied'}]};
function environment(){
  const events=[],children=[];
  const host={prepend(node){node.remove();children.unshift(node);node.parentNode=this;}};
  const context={state:{stop:{id:stop},field_picker:{group:'occupant'}},
    stream:{},host,highlight:null,followingQuestion:false,fieldView:true,
    el(tag,text){return {textContent:text,dataset:{},setAttribute(){},remove(){
      const i=children.indexOf(this);if(i>=0)children.splice(i,1);this.parentNode=null;}};},
    scrollToQuestion(){events.push('reveal');context.followingQuestion=true;},
    fit(){},Panel:function(){},location:{pathname:'/app/crm/fields'},
    window:{Blam8GuidedSetup:{active:()=>true,beforeApply:()=>true,exists:()=>true,
      changed:async accepted=>{events.push('changed');await context.refresh(accepted);}}},
    request:async path=>path==='/state'?{stop:{id:stop},field_picker:{group:'supplier'}}:
      {card:receipt,next_href:'/app/crm/fields'}};
  vm.createContext(context);
  vm.runInContext(between(guide,'  var revealed=null;','  var sectionContext=')+
    between(guide,'  async function refresh(','  async function action(')+
    'function paint(){const historyPosition=null;fieldView=state.field_picker;'+between(guide,'    const questionIdentity=questionKey();','  // ── Diary discovery').replace(/\n  }\s*$/,'')+'}\n'+
    between(cards,'  Panel.prototype.mutate =','  Panel.prototype.accept ='),context);
  const panel=new context.Panel();
  Object.assign(panel,{busy:false,stale:false,waiting:false,generation:0,disable(){},onPage:()=>false,
    onApplied(){events.push('applied')},paint(){},load:async()=>context.showFieldAcceptance({cards:[receipt]}),
    fail(message){events.push('failure')}});
  context.panel=panel;
  vm.runInContext('revealed=questionKey()',context);
  return {context,panel,children,events};
}

const {context:c,panel,children,events}=environment();
const oldKey=c.questionKey();
await panel.mutate({page:'dependants'},'/accept',{revision:8});
assert.notEqual(oldKey,c.questionKey());
assert(events.includes('reveal'),'Explicit verified acceptance reveals the next record');
assert.equal(children.length,1);
assert.equal(children[0].textContent,'Saved Phone number and Access instructions for Occupant.');
const message=children[0];
c.followingQuestion=false;events.length=0;
await c.refresh(receipt);
c.showFieldAcceptance({cards:[receipt]});
assert.equal(children.length,1);assert.equal(children[0],message);
assert(!events.includes('reveal'),'Replay does not interrupt history');
await c.refresh();
assert(!events.includes('reveal'),'Unchanged refresh preserves history');
c.request=async()=>({stop:{id:stop},field_picker:{group:'another-record'}});
await c.refresh();
assert(!events.includes('reveal'),'Background record advancement preserves history reading');
c.followingQuestion=true;
c.request=async()=>({stop:{id:stop},field_picker:{group:'last-record'}});
await c.refresh();assert(events.includes('reveal'),'Following the question tracks record advancement');

const restored=environment();
restored.context.showFieldAcceptance({cards:[receipt]});
restored.context.showFieldAcceptance({cards:[receipt]});
assert.equal(restored.children.length,1,'Reload derives one message from saved receipt');
for(const bad of [null,{...receipt,last_action:{kind:'change'}},{...receipt,lines:[]},
  {...receipt,revision:null},{...receipt,last_action:{kind:'accept',changes:[]}}]){
  assert.equal(c.fieldAcceptance(bad),null,'Unverified/pending/failed cards cannot confirm acceptance');
}
const rejected=environment();
rejected.context.request=async()=>{throw Error('Unconfirmed save')};
await rejected.panel.mutate({page:'dependants'},'/accept',{revision:8});
assert.deepEqual(rejected.events,['failure']);assert.equal(rejected.children.length,0);
console.log('Record identity, verified acceptance, reload/replay deduplication and history reading passed.');
