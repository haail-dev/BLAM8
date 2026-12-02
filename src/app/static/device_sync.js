/* Authenticated workspaces. Persisted-change events refresh active documents;
 * visibility, online and stream reconnection recover missed updates. */
(function () {
  'use strict';
  if (window.Blam8DeviceSync) return;
  var states = {}, queue = Promise.resolve(), adapter = null, applying = false;
  var initialized = false, dirty = false, conflict = false, timer, polling = false;
  var refreshPending = false, refreshRetry = null;
  var submissions = new WeakSet();
  // Operations this page submitted. A refresh hint that names one of them
  // describes this device's own completed work, not a change elsewhere.
  var sent = {};
  var here = location.pathname, flow = here.indexOf('/onboarding/') === 0;
  var guided = !!document.querySelector('[data-guided-active]');
  var tuningPaths = ['/app/diary/settings','/app/diary/intake','/app/diary/dependants','/app/crm/settings','/app/invoices/settings'];
  var notice;
  // Never captured or restored. settings_snapshot and invoice_snapshot are a
  // page's own optimistic-concurrency version and must always come from the render.
  var SKIP = /^(csrf_token|_sync_.*|version|revision|operation|settings_snapshot|invoice_snapshot)$/;
  function uuid() { return crypto.randomUUID(); }
  function own(operation) { sent[operation]=true; return operation; }
  // A review whose stored drafts this page advanced records that version for
  // its checkpoints while the form's own version waits for a fresh preview.
  function formVersion(f) { return f.dataset.syncVersion || (f.elements.version ? f.elements.version.value : ''); }
  function csrf() { var m = document.cookie.match(/(?:^|;\s*)bl_csrf=([^;]+)/); return m ? decodeURIComponent(m[1]) : ''; }
  function warn(message) {
    if (!notice) { notice = document.createElement('div'); notice.setAttribute('role','status'); notice.className='fixed top-14 left-4 right-4 z-50 rounded-xl border border-amber-300 bg-amber-50 p-3 text-sm text-slate-800'; document.body.appendChild(notice); }
    notice.textContent=message;
  }
  function channel() { return flow ? 'flow' : 'assistant'; }
  function fields(form) {
    if (window.Blam8ProposalForms && !window.Blam8ProposalForms.isQuiet()) {
      return window.Blam8ProposalForms.ordinary(form,function(){return fields(form);});
    }
    var values={};
    Array.from(form.elements).forEach(function(el){
      if (!el.name || SKIP.test(el.name) || /^(file|password|submit|button)$/.test(el.type)) return;
      if (!values[el.name]) values[el.name]=[];
      if ((el.type==='checkbox' || el.type==='radio') && !el.checked) return;
      if (el.tagName==='SELECT' && el.multiple) Array.from(el.selectedOptions).forEach(function(o){values[el.name].push(o.value);});
      else values[el.name].push(el.value);
    });
    return values;
  }
  function capture() {
    var forms={};
    document.querySelectorAll('main form').forEach(function(f,i){
      if (f.method.toLowerCase()!=='post') return;
      var action=new URL(f.action,location.href).pathname;
      // The page a form was captured on, as well as where it posts: a settings
      // page's forms can post elsewhere (Diary settings posts to
      // /app/settings/scheduling), and an accepted setup card drops that
      // page's drafts by this path.
      forms[action+':'+i]={action:action,page:here,version:formVersion(f),values:fields(f)};
    });
    return forms;
  }
  function restore(forms) {
    applying=true;
    try {
      document.querySelectorAll('main form').forEach(function(f,i){
        var action=new URL(f.action,location.href).pathname, saved=forms[action+':'+i];
        // The compact Diary reuses native forms in a different display order.
        // Older drafts use the former position. Match only an unambiguous editor.
        if (!saved && here==='/app/diary/settings' && f.closest('[data-guided-editor="diary_settings"]')) {
          var matches=Object.values(forms).filter(function(draft){return draft.page===here && draft.action===action;});
          var peers=Array.from(document.querySelectorAll('main form')).filter(function(peer){
            return new URL(peer.action,location.href).pathname===action;
          });
          if(matches.length===1 && peers.length===1)saved=matches[0];
        }
        if (!saved || saved.action!==action || saved.version!==formVersion(f)) return;
        Object.keys(saved.values || {}).forEach(function(name){
          var values=saved.values[name];
          if (!Array.isArray(values) || SKIP.test(name)) return;
          if(window.Blam8ProposalForms && window.Blam8ProposalForms.restoreField(f,name,values))return;
          var els=Array.from(f.elements).filter(function(el){return el.name===name;});
          if (!els.length && /^guided_(unknown|expand)_/.test(name)) {
            var hidden=document.createElement('input');hidden.type='hidden';hidden.name=name;f.appendChild(hidden);els=[hidden];
          }
          els.forEach(function(el,index){
            if (/^(file|password|submit|button)$/.test(el.type)) return;
            if (el.type==='checkbox' || el.type==='radio') el.checked=values.indexOf(el.value)!==-1;
            else if (el.multiple) Array.from(el.options).forEach(function(o){o.selected=values.indexOf(o.value)!==-1;});
            else el.value=values[Math.min(index,values.length-1)] || '';
            el.dispatchEvent(new Event('input',{bubbles:true}));
            el.dispatchEvent(new Event('change',{bubbles:true}));
          });
        });
      });
    } finally { applying=false; }
  }
  function supersededSetupPath(path) {
    // Knowledge is rendered only after its server-side prerequisite check. A settings
    // checkpoint can predate that handoff even when it is the latest device snapshot.
    return here==='/onboarding/knowledge' && path &&
      (path.startsWith('/app/setup/') || tuningPaths.includes(path) || path==='/app/crm/fields');
  }
  function apply(name,state) {
    // A read started while idle may finish during a guide turn. Keep its form
    // snapshot intact and retry the event read once local work has finished.
    if ((adapter && adapter.busy()) || (name==='flow' && window.blam8KnowledgeImportBusy)) {
      refreshPending=true;
      return;
    }
    var old=states[name];
    if (old && old.revision>=state.revision) return;
    states[name]=state;
    var data=state.payload || {};
    if (name==='flow' && flow) {
      if (dirty) { conflict=true; warn('This setup changed on another device. Your edits are still here. Reload to use the shared version before continuing.'); return; }
      if (supersededSetupPath(data.path))return;
      if (!guided && data.path && data.path!==here && !conflict) { location.replace(data.path); return; }
      // Stored drafts changed on another device: show them. The device that
      // sent the operation already holds its result and keeps its page.
      if(old && data.refresh && data.refresh!==old.payload.refresh && !sent[data.refresh]){location.reload();return;}
      restore(data.form || {});
      if (window.Blam8KnowledgeGuide && data.guide) window.Blam8KnowledgeGuide.restore(data.guide);
      window.dispatchEvent(new Event('blam8:onboarding-readiness'));
    }
    if (adapter && name===channel() && !adapter.busy()) adapter.set(data.messages || []);
  }
  async function read(name) {
    var r=await fetch('/device-sync/'+name,{cache:'no-store',credentials:'same-origin'});
    if (!r.ok) throw Error('Shared session unavailable');
    return r.json();
  }
  async function refresh() {
    refreshPending=true;
    clearTimeout(refreshRetry);
    if (polling || conflict || document.visibilityState==='hidden') return;
    if (!initialized || (adapter && adapter.busy()) || (flow && window.blam8KnowledgeImportBusy)) {
      // One requested read waits for local work; this never polls the server.
      refreshRetry=setTimeout(refresh,250);
      return;
    }
    polling=true;
    refreshPending=false;
    try {
      var names=flow ? ['flow'] : ['assistant'];
      var result=await Promise.all(names.map(read));
      names.forEach(function(name,i){apply(name,result[i]);});
    } catch (_) { /* The next visible read recovers; writes always fail closed. */ }
    finally { polling=false; if(refreshPending)refresh(); }
  }
  function serial(work) { var next=queue.catch(function(){}).then(work);queue=next;return next; }
  function waitForAssistant() {
    // A wizard Continue can be clicked while its automatic assistant turn owns
    // the flow revision. Submit only after that turn has read back its receipt.
    // The form and chosen submitter stay intact while waiting.
    var until=Date.now()+30000;
    return new Promise(function(resolve,reject){
      function check(){
        if(!adapter||!adapter.busy()){resolve();return;}
        if(Date.now()>=until){reject(Error('The assistant is still working.'));return;}
        setTimeout(check,50);
      }
      check();
    });
  }
  async function writeNow(name,patch) {
    if (conflict) throw Error('Reload the shared session before continuing.');
    var body={operation:uuid(),revision:states[name].revision,patch:patch};
    var options={method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':csrf()},body:JSON.stringify(body)};
    var r;
    try { r=await fetch('/device-sync/'+name,options); }
    catch (_) { r=await fetch('/device-sync/'+name,options); } // same operation; never a second write
    if (!r.ok) {
      if (r.status===409) { conflict=true; warn('This work changed on another device. Your edits are still here. Reload before continuing.'); }
      else warn('Your changes have not synced yet. Keep this page open and reconnect before continuing.');
      throw Error('Shared session could not be updated.');
    }
    states[name]=await r.json();
    return states[name];
  }
  function write(name,patch) { return serial(async function(){await api.ready;return writeNow(name,patch);}); }
  function changed(e) {
    if(window.Blam8ProposalForms && (window.Blam8ProposalForms.isQuiet() || window.Blam8ProposalForms.owns(e.target)))return;
    if (!flow || applying || !e.target.closest('main form') || /^_sync_/.test(e.target.name || '')) return;
    dirty=true; clearTimeout(timer);
    timer=setTimeout(function(){api.flush().catch(function(){});},350);
  }
  async function flushNow() {
    if (dirty) {
      var snapshot=capture();
      await writeNow('flow',{form:snapshot});
      // A second edit during the write must also be saved.
      dirty=JSON.stringify(snapshot)!==JSON.stringify(capture());
      if (dirty) await flushNow();
    }
  }
  var api=window.Blam8DeviceSync={
    ready:null,
    isReady:function(){return initialized && !conflict && !applying;},
    hasConflict:function(){return conflict;},
    isRestoring:function(){return applying;},
    isFlow:function(){return flow;},
    state:function(){return states[channel()] || {payload:{},revision:0};},
    register:function(a){adapter=a;api.ready.then(function(){a.set(api.state().payload.messages || []);});},
    transcript:function(messages){return write(channel(),{messages:JSON.parse(JSON.stringify(messages.slice(-80)))});},
    clear:function(){return write(channel(),{messages:[]});},
    flush:function(){clearTimeout(timer);return serial(async function(){await api.ready;await flushNow();});},
    refresh:refresh,
    request:function(url,options){
      return serial(function(){return syncedRequest(url,options);});
    }
  };
  async function syncedRequest(url,options){
    await api.ready;
    clearTimeout(timer);
    await flushNow();
    if (conflict) throw Error('Reload the shared session before continuing.');
    var path=new URL(url,location.href).pathname;
    var name=path.indexOf('/onboarding/')===0 || path==='/concierge/onboard' || path.indexOf('/app/setup/guide/')===0 ? 'flow' : flow && (path==='/concierge/help' || path.indexOf('/concierge/setup-cards/')===0) ? 'flow' : 'assistant';
    if (!states[name]) states[name]=await read(name);
    if(name==='flow' && JSON.stringify(capture())!==JSON.stringify(states.flow.payload.form || {})){dirty=true;await flushNow();}
    var operation=own(options.syncOperation || uuid());
    options=Object.assign({},options,{headers:Object.assign({},options.headers,{
      'X-CSRF-Token':csrf(),'X-Blam8-Operation':operation,
      'X-Blam8-Revision':String(states[name].revision),'X-Blam8-Channel':name,
      'X-Blam8-Automatic':api.automatic ? '1' : '0'})});
    var result;
    try {
      result=await fetch(url,options);
      if(options.recoverReceipt)await result.clone().arrayBuffer();
    }
    catch(error) {
      if(!options.recoverReceipt)throw error;
      // Same operation, fingerprint and revision: the server returns its receipt
      // or unresolved claim. Never mint a second operation after a lost response.
      result=await fetch(url,options);
    }
    if (result.headers.get('X-Blam8-Revision')) states[name]=await read(name);
    // Setup-card validation can reject a proposal after device sync has completed its own claim.
    var cardReceipt=path.indexOf('/concierge/setup-cards/')===0 && result.headers.has('X-Blam8-Revision');
    if (result.status===409 && !cardReceipt && !api.automatic && result.headers.get('X-Blam8-Review-Validation')!=='1') { conflict=true; warn('This work changed or is running on another device. Reload before continuing.'); }
    return result;
  }
  api.ready=(async function(){
    if (document.readyState==='loading') await new Promise(function(resolve){document.addEventListener('DOMContentLoaded',resolve,{once:true});});
    flow=flow || guided || (tuningPaths.indexOf(here)!==-1 && !!document.querySelector('[data-setup-strip]'));
    var name=channel(), state=await read(name);
    states[name]=state;
    if (flow && !state.payload.path) {
      try { state=await writeNow('flow',{path:here}); }
      catch (_) {
        for(var retry=0;retry<10;retry++){
          state=await read('flow');if(state.payload.path)break;
          await new Promise(function(resolve){setTimeout(resolve,100);});
        }
        if(!state.payload.path)throw Error('Session unavailable');
        conflict=false;if(notice)notice.remove();notice=null;
      }
    }
    // Navigation within a free app never subscribes to forced setup routing.
    apply(name,Object.assign({},state,{revision:state.revision}));
    if (flow) {
      var data=state.payload;
      if (supersededSetupPath(data.path)) {
        state=await writeNow('flow',{path:here});
      } else if (!guided && data.path && data.path!==here) location.replace(data.path);
      else { restore(data.form || {}); if(window.Blam8KnowledgeGuide && data.guide)window.Blam8KnowledgeGuide.restore(data.guide); }
    }
    // Input/change listeners must not start a guide from a partially hydrated form.
    initialized=true;
    window.dispatchEvent(new Event('blam8:onboarding-readiness'));
    return state;
  })();
  api.ready.catch(function(){warn('Shared session unavailable. Reconnect before continuing on this device.');});
  document.addEventListener('input',changed);
  document.addEventListener('change',changed);
  document.addEventListener('submit',function(e){
    var f=e.target;
    if (!flow || f.dataset.syncSubmitting==='1' || f.id==='bc-form' || f.method.toLowerCase()!=='post') return;
    e.preventDefault();e.stopImmediatePropagation();
    if (submissions.has(f)) return;
    submissions.add(f);
    var submitter=e.submitter;
    waitForAssistant().then(function(){return api.flush();}).then(function(){
      // Native submission still owns its reentrancy guard during microtasks.
      // Resume in a later task, after that original submit dispatch finishes.
      return new Promise(function(resolve){setTimeout(resolve,0);});
    }).then(function(){
      ['operation','revision','channel'].forEach(function(key){
        var el=f.elements['_sync_'+key];if(!el){el=document.createElement('input');el.type='hidden';el.name='_sync_'+key;f.appendChild(el);}
        el.value=key==='operation' ? own(uuid()) : key==='revision' ? states.flow.revision : 'flow';
      });
      f.dataset.syncSubmitting='1';
      try { f.requestSubmit(submitter); }
      finally { delete f.dataset.syncSubmitting; }
    }).catch(function(err){warn(err&&err.message==='The assistant is still working.'?
      'The assistant is still working. Your form is kept; try Continue when it finishes.':
      'This action has not been submitted. Reconnect or reload the shared session first.');})
      .finally(function(){submissions.delete(f);});
  },true);
  document.addEventListener('click',function(e){
    var a=e.target.closest('a[href]');
    if (!flow || !a || e.defaultPrevented || e.ctrlKey || e.metaKey || e.shiftKey || a.target==='_blank') return;
    var target=new URL(a.href,location.href);
    if (target.origin!==location.origin || (target.pathname.indexOf('/onboarding/')!==0 && !a.hasAttribute('data-setup-next'))) return;
    e.preventDefault();
    api.flush().then(function(){return write('flow',{path:target.pathname,form:{},guide:{}});}).then(function(){location.assign(target.href);}).catch(function(){});
  });
  document.addEventListener('visibilitychange',function(){if(document.visibilityState==='visible')refresh();else api.flush().catch(function(){});});
  window.addEventListener('online',refresh);
  window.addEventListener('pageshow',refresh);
  window.addEventListener('blam8:device-sync',refresh);
  window.addEventListener('blam8:stream-reconnected',refresh);
  // The app shell already owns its stream. The wizard needs its own listener.
  if(here.indexOf('/onboarding/')===0 && typeof EventSource!=='undefined'){
    var stream=new EventSource('/app/stream');
    stream.addEventListener('device_sync',refresh);
    stream.addEventListener('hello',refresh);
  }
  // Persisted changes and stream reconnection notify us; idle tabs need no poll.
})();
