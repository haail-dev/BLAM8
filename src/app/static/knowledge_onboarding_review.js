// Server-rendered escaped fragments; refresh is never a correction or approval.
(function () {
  'use strict';
  var go=document.getElementById('site-go'), input=document.getElementById('site-url');
  var lifecycle=document.getElementById('site-lifecycle'), busy=false;
  var knownSite={pending_notes:lifecycle ? Number(lifecycle.dataset.pendingNotes || 0) : 0,review_href:lifecycle && lifecycle.dataset.reviewHref};
  var navigation=[];
  function reading(on){
    busy=on;window.blam8KnowledgeImportBusy=on;
    if(on){
      navigation=Array.from(document.querySelectorAll('[data-onb-continue],[data-leave-knowledge]')).map(function(el){
        var previous={el:el,disabled:el.disabled,text:el.textContent};
        el.disabled=true;el.textContent='Reading website… Please wait';return previous;
      });
    }else{
      navigation.forEach(function(previous){previous.el.disabled=previous.disabled;previous.el.textContent=previous.text;});navigation=[];
    }
    ready();
  }
  function ready(){window.dispatchEvent(new Event('blam8:onboarding-readiness'));}
  function sampleChanged(){document.dispatchEvent(new Event('blam8:knowledge-sample'));ready();}
  function prepareExample(){
    var form=document.getElementById('knowledge-sample-arrival');
    if(!form)return;
    var box=form.closest('[data-knowledge-sample]'),status=box.querySelector('[data-sample-status]');
    var retry=form.querySelector('button');
    async function load(){
      retry.hidden=true;
      status.textContent='Preparing your example…';
      try{
        var response=await fetch(form.action,{method:'POST',body:new FormData(form),credentials:'same-origin'});
        if(!response.ok){
          var error=await response.json().catch(function(){return {};});
          throw new Error(typeof error.detail==='string'?error.detail:'The example could not be loaded. You can still add knowledge.');
        }
        var page=new DOMParser().parseFromString(await response.text(),'text/html');
        var updated=page.querySelector('[data-knowledge-sample]');
        if(!updated || updated.querySelector('#knowledge-sample-arrival'))throw new Error('The example could not be loaded. You can still add knowledge.');
        box.replaceWith(updated);
        compactShell();
      }catch(error){
        status.textContent=error.message;
        retry.hidden=false;
      }
      sampleChanged();
    }
    retry.addEventListener('click',load);
    load();
  }
  prepareExample();

  // Edits mirror between panels. Each Accept posts just that note.
  var setupForm=document.getElementById('setup-note-review');
  var manualForm=document.getElementById('kb-note');
  var manualKey=manualForm && 'blam8:setup-submit-manual:'+manualForm.dataset.scope;
  if(manualForm){
    try{
      var draft=JSON.parse(sessionStorage.getItem(manualKey));
      if(draft && !manualForm.elements.content.value && !manualForm.elements.label.value){
        manualForm.elements.content.value=draft.content;
        manualForm.elements.label.value=draft.label;
        manualForm.elements.answer_subject.value=draft.subject || '';
        manualForm.closest('details').open=true;
        var more=document.getElementById('knowledge-more');
        if(more)more.open=true;
      }
      sessionStorage.removeItem(manualKey);
    }catch(e){}
  }
  var setupDraftKey='blam8:setup-note:'+(manualForm ? manualForm.dataset.scope : '')+':';
  function syncCard(card,values){
    if(card.elements.title.value!==values.title)card.elements.title.value=values.title;
    if(card.elements.content.value!==values.content)card.elements.content.value=values.content;
    card.querySelector('[data-setup-title]').textContent=values.title;
    card.querySelector('[data-note-text]').textContent=values.content;
  }
  if(setupForm){
    var cards=Array.from(setupForm.querySelectorAll('[data-setup-note]'));
    cards.forEach(function(card){
      try{
        var draft=JSON.parse(sessionStorage.getItem(setupDraftKey+card.dataset.setupNote));
        if(draft)syncCard(card,draft);
      }catch(e){}
    });
    window.Blam8SetupNotes={mount:function(container){
      var mirror=document.createElement('section');
      cards.forEach(function(card){mirror.appendChild(card.cloneNode(true));});
      mirror.appendChild(setupForm.querySelector('[data-setup-progress]').cloneNode(true));
      container.appendChild(mirror);
    }};
  }
  if(manualForm){
    document.addEventListener('click',function(event){
      var edit=event.target.closest('[data-setup-edit]');
      if(!edit)return;
      var card=edit.closest('[data-setup-note]'), editing=card.elements.content.hidden;
      edit.setAttribute('aria-expanded',String(editing));
      edit.textContent=editing?'Done editing':'Edit';
      card.querySelector('[data-setup-title]').hidden=editing;
      card.querySelector('[data-note-text]').hidden=editing;
      card.elements.title.hidden=!editing;
      card.elements.content.hidden=!editing;
      if(editing){growEditor(card.elements.content);card.elements.content.focus();}
    });
    document.addEventListener('input',function(event){
      var card=event.target.closest('form[data-setup-note]');
      if(!card)return;
      var values={title:card.elements.title.value,content:card.elements.content.value};
      document.querySelectorAll('form[data-setup-note]').forEach(function(other){
        if(other.dataset.setupNote===card.dataset.setupNote)syncCard(other,values);
      });
      if(!card.elements.subject){
        try{sessionStorage.setItem(setupDraftKey+card.dataset.setupNote,JSON.stringify(values));}catch(e){}
      }
    });
    document.addEventListener('submit',function(event){
      var card=event.target;
      if(!card.matches('form[data-setup-note]'))return;
      var file=document.querySelector('#knowledge-manual-controls input[type=file]');
      var warning='';
      if(busy || window.blam8KnowledgeImportBusy || window.Blam8KnowledgeSourceReview?.working())
        warning='Wait for the current review to finish.';
      else if(file && file.files.length)
        warning='Review your selected file first to keep it.';
      else if(manualForm.elements.content.value || manualForm.elements.label.value){
        try{sessionStorage.setItem(manualKey,JSON.stringify({content:manualForm.elements.content.value,label:manualForm.elements.label.value,subject:manualForm.elements.answer_subject.value}));}
        catch(e){warning='Review your typed note first to keep its wording.';}
      }
      var status=card.parentElement.querySelector('[data-setup-progress]');
      if(status)status.textContent=warning || 'Saving the accepted note…';
      if(warning)event.preventDefault();
    });
  }
  function restoring(){return window.Blam8DeviceSync && window.Blam8DeviceSync.isRestoring();}
  function notice(form,text){if(!form)return;var el=form.querySelector('[data-review-status]');if(el)el.textContent=text;}
  function signature(form){return ['contentVersion','evidenceVersion','contextVersion'].map(function(k){return form.dataset[k] || '';}).join('/');}
  function showStored(old,next){
    var previous=old.querySelector('[data-review-incoming]');if(previous)previous.remove();
    var detail=document.createElement('details');detail.dataset.reviewIncoming='1';detail.open=true;
    var title=document.createElement('summary');title.textContent='Stored version changed — compare before reconciling local edits';detail.appendChild(title);
    next.querySelectorAll('[data-draft]').forEach(function(d){
      var id=d.dataset.draft,p=document.createElement('p');
      p.textContent=next.elements['label_'+id].value+': '+next.elements['content_'+id].value;detail.appendChild(p);
    });
    var button=document.createElement('button');button.type='button';button.textContent='Use stored version and replace my local review edits';
    button.addEventListener('click',function(){old.replaceWith(next);syncNotes(next);compactShell();notice(next,'Stored version loaded by your choice. Review its decisions before saving.');ready();});
    detail.appendChild(button);old.prepend(detail);
  }
  function compactShell(){
    var holder=document.getElementById('knowledge-pending-reviews'),manual=document.getElementById('knowledge-manual-controls');
    if(!holder || !manual)return;
    var heading=document.querySelector('[data-onboarding-heading]'),helper=document.querySelector('[data-onboarding-helper]');
    if(!heading || !Array.from(holder.querySelectorAll('[data-knowledge-review]')).some(function(form){return form.dataset.reviewClosed!=='1';}))return;
    var savedStatus=document.querySelector('[data-knowledge-saved-status]');if(savedStatus)savedStatus.remove();
    var sample=document.querySelector('[data-knowledge-sample]');
    if(sample && sample.querySelector('[data-sample-review-help]').hidden){
      sample.dataset.approved='no';
      sample.querySelector('[data-sample-review-help]').hidden=false;
      var reply=sample.querySelector('[data-sample-reply]'), approve=sample.querySelector('[data-sample-action]');
      if(reply)reply.hidden=true;
      if(approve)approve.remove();
      sampleChanged();
    }
    heading.textContent='Review Knowledge';if(helper)helper.hidden=true;
    // Keep the enquiry and source inputs in place when drafts arrive.
    var coverage=document.getElementById('knowledge-coverage-shell');
    if(coverage)coverage.hidden=true;
  }
  function replace(data, checkedId) {
    var parser=new DOMParser(), incoming=parser.parseFromString(data.review_html || '', 'text/html');
    var holder=document.getElementById('knowledge-pending-reviews');
    var oldForms=Array.from(document.querySelectorAll('[data-knowledge-review]'));
    incoming.querySelectorAll('[data-knowledge-review]').forEach(function(next){
      var old=oldForms.find(function(f){return f.dataset.knowledgeReview===next.dataset.knowledgeReview;});
      if(old){
        var changed=signature(old)!==signature(next);
        if(checkedId===old.dataset.knowledgeReview){
          var openNote=Array.from(old.querySelectorAll('[data-draft]')).find(function(section){var detail=section.querySelector('[data-note-details]');return detail && detail.open;});
          var opened=Array.from(old.querySelectorAll('details[open]')).map(function(d){return d.dataset.draft || d.dataset.sourceUnit;}).filter(Boolean);
          next.querySelectorAll('details').forEach(function(d){if(opened.includes(d.dataset.draft || d.dataset.sourceUnit))d.open=true;});
          old.replaceWith(next);if(openNote)focusNote(next,openNote.dataset.draft);
        }
        else if(changed && old.dataset.reviewDirty!=='1'){
          old.replaceWith(next);notice(next,'Review updated from the stored drafts. Nothing saved to Knowledge.');
        }else{
          notice(old,changed?'Stored review or evidence changed. Your local edits are preserved; check changes and overlaps before saving.':'Review refreshed: no new evidence or draft changes. Your edits are preserved.');
          if(changed)showStored(old,next);
        }
      }else if(holder){holder.appendChild(next);}
    });
    if(!checkedId){
      // Nodes appended/replaced above leave the detached document, so derive
      // presence from the original response too, not the moved node inventory.
      var responseDoc=parser.parseFromString(data.review_html || '', 'text/html');
      var incomingIds=Array.from(responseDoc.querySelectorAll('[data-knowledge-review]')).map(function(f){return f.dataset.knowledgeReview;});
      oldForms.forEach(function(f){if(!incomingIds.includes(f.dataset.knowledgeReview)){
        var wasClosed=f.dataset.reviewClosed==='1';
        f.dataset.reviewClosed='1';notice(f,'This batch is no longer pending in stored reviews. Local text is preserved; reload after copying any unsaved edits.');
        f.querySelectorAll('button:not([data-review-dismiss])').forEach(function(b){b.disabled=true;});
        if(!wasClosed){
          var dismiss=document.createElement('button');dismiss.type='button';dismiss.dataset.reviewDismiss='1';
          dismiss.textContent='Dismiss this local copy after preserving my unsaved text';
          dismiss.addEventListener('click',function(){f.remove();ready();});f.appendChild(dismiss);
        }
      }});
    }
    var coverage=parser.parseFromString(data.coverage_html || '', 'text/html').getElementById('knowledge-review-coverage');
    var current=document.getElementById('knowledge-review-coverage');
    if(current && coverage)current.replaceWith(coverage);
    if(data.site_state)present(data.site_state);
    document.querySelectorAll('[data-knowledge-review]').forEach(syncNotes);compactShell();
    ready();
  }
  function present(state){
    if(!lifecycle)return;
    lifecycle.hidden=state.state==='saved' && !!document.querySelector('[data-knowledge-saved-status]');
    if(state.pending_notes!==undefined){knownSite.pending_notes=state.pending_notes;knownSite.review_href=state.review_href;}
    lifecycle.dataset.state=state.state;
    var title={idle:'Start from your website',reading:'Reading your website',pending:'Website drafts ready to review',saved:'Website notes saved',error:'Website read failed',unconfirmed:'Website read outcome unconfirmed'};
    lifecycle.querySelector('[data-site-heading]').textContent=title[state.state];
    lifecycle.querySelector('[data-site-description]').textContent=state.message || (state.state==='pending' ? state.pending_notes+' drafts pending. Nothing from these drafts is saved to Knowledge.' : state.state==='saved' ? state.saved_notes+' website notes saved to Knowledge.'+(state.clarification_notes?' '+state.clarification_notes+' separate clarification notes saved.':'') : 'Read key pages and prepare notes for your review.');
    var link=lifecycle.querySelector('[data-site-review]');
    link.hidden=!knownSite.pending_notes;link.style.display=knownSite.pending_notes?'':'none';link.textContent='Review '+knownSite.pending_notes+' drafts';link.href=knownSite.review_href || '#knowledge-pending-reviews';
    if(go){go.disabled=state.state==='reading';go.textContent=state.state==='reading'?'Reading…':state.state==='unconfirmed'?'Check stored drafts':state.state==='error'?'Try again':state.state==='idle'?'Read my site':'Read again';}
  }
  function noteSections(form){return Array.from(form.querySelectorAll('[data-draft]'));}
  function noteTool(section,tool){
    section.querySelectorAll('[data-note-tool]').forEach(function(button){button.setAttribute('aria-expanded',button.dataset.noteTool===tool?'true':'false');});
    section.querySelectorAll('[data-note-panel]').forEach(function(panel){panel.hidden=panel.dataset.notePanel!==tool;});
    var editing=tool==='edit';
    section.querySelectorAll('[data-note-preview],[data-note-label-preview]').forEach(function(preview){preview.hidden=editing;});
    var button=section.querySelector('[data-note-tool="edit"]');if(button)button.textContent=editing?'Done editing':'Edit';
    if(editing){var field=section.querySelector('textarea[name^="content_"]');growEditor(field);}
  }
  function growEditor(field){
    if(!field || field.closest('[hidden]'))return;
    field.style.height='auto';field.style.height=Math.min(field.scrollHeight+2,window.innerHeight*.6)+'px';
  }
  function focusNote(form,id,tool){
    if(!form || !id)return false;
    var found=false;
    noteSections(form).forEach(function(section){var detail=section.querySelector('[data-note-details]');if(detail){detail.open=section.dataset.draft===id;if(detail.open){found=true;if(tool)noteTool(section,tool);}}});
    return found;
  }
  // Discarded drafts and the two sides of a merge no longer need a keep-both decision.
  // The server still recomputes matches against the final wording on Save.
  function needsOverlap(form,section,check){
    if(check.checked)return false;
    var action=form.elements['action_'+section.dataset.draft].value;
    var target=check.dataset && check.dataset.matchTarget;
    var other=target && form.elements['action_'+target];
    return action!=='discard' && !action.startsWith('merge_pending:') && action!=='merge_saved:'+target &&
      !(other && (other.value==='discard' || other.value.startsWith('merge_pending:')));
  }
  function updateRepeat(section,content,value,remaining,checking){
    var group=section.querySelector('[data-repeat]');
    if(!group)return;
    var changed=content.value!==content.defaultValue;
    var full=group.querySelector('[data-keep-full]');
    var extra=group.querySelector('[data-keep-extra]');
    var disabled=checking || value!=='keep' || changed;
    full.hidden=false;full.disabled=disabled || !remaining;
    if(extra){extra.hidden=false;extra.disabled=disabled;}
    group.querySelector('[data-repeat-message]').textContent=changed ? 'Check changes and overlaps to compare the edited wording.' :
      checking ? 'Checking your decision…' :
      !value ? 'Mark this note as reviewed to choose what to keep.' :
      value!=='keep' ? 'Your decision below applies instead.' :
      !remaining ? 'Full note selected. Save when you’re ready.' : 'You can check the wording before saving.';
  }
  function syncNotes(form){
    if(!form.dataset.reviewEnhanced){noteSections(form).forEach(function(section){if(section.querySelector('[data-note-status]'))noteTool(section,null);});form.dataset.reviewEnhanced='1';}
    var sections=noteSections(form);
    var left=sections.filter(function(section){return !form.elements['action_'+section.dataset.draft].value;}).length;
    var remaining=form.querySelector('[data-review-remaining]');if(remaining)remaining.textContent=left;
    var label=form.querySelector('[data-review-remaining-label]');if(label && remaining)label.textContent=Number(remaining.textContent)===1?'note remaining':'notes remaining';
    var pendingOverlaps=new Set(), openMatches=0;
    sections.forEach(function(section){
      var unresolved=Array.from(section.querySelectorAll('[data-duplicate-candidate] input[type="checkbox"]'))
        .filter(function(check){return needsOverlap(form,section,check);});
      unresolved.forEach(function(check){pendingOverlaps.add(check.name);});
      openMatches+=section.querySelector('[data-repeat]') ? Number(!!unresolved.length) : unresolved.length;
      var overlap=section.querySelector('[data-overlap-status]');
      if(overlap)overlap.textContent=unresolved.length?'Overlap to check':'Overlap reviewed';
      var id=section.dataset.draft,status=section.querySelector('[data-note-status]');
      if(!status)return;
      var action=form.elements['action_'+id],later=form.elements['review_later_'+id];
      var value=action && action.value || '';
      if(value && later)later.value='';
      status.textContent=value==='keep'?'Reviewed · not saved':value?'Decision selected · not saved':later && later.value?'For later · pending':'Pending';
      status.style.color=value==='keep'?'#047857':'';
      var preview=section.querySelector('[data-note-preview]'),content=form.elements['content_'+id];
      if(preview && content)preview.textContent=content.value;
      var title=section.querySelector('[data-note-label-preview]'),heading=form.elements['label_'+id];
      if(title && heading)title.textContent=heading.value;
      if(content)growEditor(content);
      updateRepeat(section,content,value,unresolved.length,form.dataset.reviewChecking==='1' || form.dataset.reviewClosed==='1');
      section.querySelectorAll('[data-note-reviewed],[data-note-later]').forEach(function(button){
        var keep=button.hasAttribute('data-note-reviewed');
        button.setAttribute('aria-pressed',String(keep ? value==='keep' : !value && !!(later && later.value)));
        if(keep)button.textContent=value==='keep'?'✓ Reviewed':'Mark as reviewed';
      });
    });
    var checking=form.dataset.reviewChecking==='1';
    var blocked=!!(left || pendingOverlaps.size || checking || form.dataset.reviewClosed==='1');
    var progress=form.querySelector('[data-review-progress]');
    if(progress)progress.textContent=form.dataset.reviewClosed==='1' ? 'This review is closed.' :
      checking ? 'Checking your decision…' :
      openMatches ? openMatches+(openMatches===1?' match needs a decision.':' matches need decisions.') :
      left ? 'Review each note, then Save once.' : 'Ready to save. Additional website details will stay unknown.';
    var save=form.querySelector('[data-save-review]'),hint=form.querySelector('[data-save-hint]');
    var find=form.querySelector('[data-find-overlap]');
    if(find)find.hidden=!openMatches || checking || form.dataset.reviewClosed==='1';
    if(save && !save.dataset.sourceWasDisabled)save.disabled=blocked;
    if(hint)hint.textContent=form.dataset.reviewClosed==='1' ? 'This review is closed.' :
      checking ? 'Checking your decision… Nothing saved yet.' :
      left ? 'Nothing saved yet. Review '+(left===1?'the last note':left+' remaining notes')+' to enable Save.' :
      openMatches ? 'Nothing saved yet. Review '+(openMatches===1?'the remaining overlap':openMatches+' remaining overlaps')+' to enable Save.' :
      'Ready to save. Your changes are still drafts.';
    return !blocked;
  }
  document.addEventListener('toggle',function(event){
    var detail=event.target;
    if(!detail.matches || !detail.matches('[data-note-details]') || !detail.open)return;
    var section=detail.closest('[data-draft]'),form=detail.closest('[data-knowledge-review]');
    if(section && form)focusNote(form,section.dataset.draft);
  },true);
  function browseNext(form,section,deferred){
    var matches=Array.from(section.querySelectorAll('[data-duplicate-candidate] input[type="checkbox"]'));
    if(!deferred && matches.some(function(input){return needsOverlap(form,section,input);})){noteTool(section,'more');return;}
    var all=noteSections(form),index=all.indexOf(section);
    var ordered=all.slice(index+1).concat(all.slice(0,index));
    var next=ordered.find(function(candidate){var id=candidate.dataset.draft,later=form.elements['review_later_'+id];return !form.elements['action_'+id].value && !(later && later.value);});
    if(next)focusNote(form,next.dataset.draft);
  }
  // Reuse the existing match controls and preview endpoint. Neither shortcut
  // saves Knowledge or authorises a decision about different wording.
  document.addEventListener('click',async function(event){
    var button=event.target.closest('[data-keep-extra],[data-keep-full],[data-find-overlap]');
    if(!button || !button.matches || busy || window.blam8KnowledgeImportBusy)return;
    var form=button.closest('[data-knowledge-review]');
    if(!form || form.dataset.reviewClosed==='1' || form.dataset.reviewChecking==='1')return;
    var selector='[data-duplicate-candidate] input[type="checkbox"]';
    if(button.hasAttribute('data-find-overlap')){
      var next=noteSections(form).find(function(item){
        return Array.from(item.querySelectorAll(selector)).some(function(c){return needsOverlap(form,item,c);});
      });
      if(next){
        focusNote(form,next.dataset.draft,'more');
        var missing=Array.from(next.querySelectorAll(selector)).find(function(c){return needsOverlap(form,next,c);});
        var target=next.querySelector('[data-repeat]') || missing.closest('[data-duplicate-candidate]');
        target.setAttribute('tabindex','-1');target.focus({preventScroll:true});
        target.scrollIntoView({block:'center'});
      }
      return;
    }
    var section=button.closest('[data-draft]'),id=section.dataset.draft;
    var content=form.elements['content_'+id];
    if(content.value!==content.defaultValue || form.elements['action_'+id].value!=='keep')return;
    var full=button.hasAttribute('data-keep-full');
    section.querySelectorAll(selector).forEach(function(box){
      if(box.checked!==full){box.checked=full;box.dispatchEvent(new Event('change',{bubbles:true}));}
    });
    if(!full){
      content.value=section.querySelector('[data-extra]').textContent;
      content.dispatchEvent(new Event('input',{bubbles:true}));
      var updated=await checkReview(form);
      if(updated){
        focusNote(updated,id);
        var item=noteSections(updated).find(function(n){return n.dataset.draft===id;});
        if(item)item.scrollIntoView({block:'center'});
        notice(updated,'Check the shorter wording and mark it as reviewed. Nothing saved yet.');
      }else{
        section.querySelector('[data-repeat-message]').textContent='Couldn’t recheck. Your edit is here. Check changes and overlaps before saving.';
      }
    }
  });
  // One writer per review. Later taps update the visible form straight away
  // and share the next checkpoint, without racing the current revision.
  var manualChecks=new WeakMap();
  document.addEventListener('click',async function(event){
    var tool=event.target.closest('[data-note-tool]');
    if(tool){var section=tool.closest('[data-draft]');noteTool(section,tool.getAttribute('aria-expanded')==='true'?null:tool.dataset.noteTool);if(tool.dataset.noteTool==='edit' && tool.getAttribute('aria-expanded')==='true'){var heading=section.querySelector('input[name^="label_"]');if(heading)heading.focus();}return;}
    var button=event.target.closest('[data-note-reviewed],[data-note-later]');
    if(!button)return;
    var form=button.closest('[data-knowledge-review]'),section=button.closest('[data-draft]');
    if(!form || !section || form.dataset.reviewClosed==='1' || busy)return;
    var pending=manualChecks.get(form);
    if(!pending && (window.blam8KnowledgeImportBusy || window.Blam8KnowledgeSourceReview && window.Blam8KnowledgeSourceReview.working())){
      var status=section.querySelector('[data-note-status]');
      if(status)status.textContent='Another check is running. Try again when it finishes.';
      return;
    }
    var id=section.dataset.draft,action=form.elements['action_'+id];
    if(!action)return;
    var later=form.elements['review_later_'+id];
    if(!later){later=document.createElement('input');later.type='hidden';later.name='review_later_'+id;form.appendChild(later);}
    var deferred=button.hasAttribute('data-note-later');
    if(pending && (deferred ? later.value : action.value==='keep'))return;
    action.value=deferred?'':'keep';later.value=deferred?'1':'';
    form.dataset.reviewDirty='1';
    action.dispatchEvent(new Event('change',{bubbles:true}));syncNotes(form);
    notice(form,deferred?'Left the last note pending for later. It has not been discarded; decide every draft before saving.':'Marked the last note reviewed to keep. Source and overlap decisions still apply; nothing saved.');
    var guide=window.Blam8KnowledgeGuide;
    if(pending || guide && guide.available(form) && !guide.working()){
      var ownerChoice={batch_id:form.dataset.knowledgeReview,action:deferred?'later':'keep',
        label:form.elements['label_'+id].value};
      if(pending){
        pending.delete(id);
        pending.set(id,ownerChoice);
        return;
      }
      pending=new Map([[id,ownerChoice]]);
      manualChecks.set(form,pending);
      form.dataset.reviewChecking='1';syncNotes(form);
      try{
        while(pending.size){
          var choices=Array.from(pending.entries());
          pending.clear();
          var data=await guide.ask('Show the current note',form,pending);
          if(window.blam8KnowledgeReviewChanged)choices.forEach(function(entry){
            window.blam8KnowledgeReviewChanged(data,entry[1]);
          });
        }
        var last=choices[choices.length-1];
        id=last[0];deferred=last[1].action==='later';
        section=noteSections(form).find(function(item){return item.dataset.draft===id;});
        if(!section || !section.querySelector('[data-note-details]').open)return;
        var focus=data.focus || {};
        if(focus.kind==='passage'){
          var sources=form.querySelector('.kr-source-coverage');
          if(sources)sources.open=true;
        }
        var next=focus.kind==='note'||focus.kind==='support'?focus.id:focus.note_id || focus.target;
        if(deferred && next===id){
          // A deferred note remains unresolved to the planner. Browsing another
          // draft does not pretend to approve or skip that pending decision.
          browseNext(form,section,true);
        }else if(next)focusNote(form,next,focus.kind==='overlap'?'more':focus.kind==='support'||focus.kind==='passage'?'source':null);
        if(!deferred && focus.kind!=='note' && focus.kind!=='ready')notice(form,'Note reviewed to keep. '+(focus.kind==='overlap'?'Review its possible overlap under More options.':'Check the highlighted decision before saving.'));
      }catch(error){notice(form,error.message || 'Your local choice remains. Show the current note with the Assistant to continue.');}
      finally{manualChecks.delete(form);delete form.dataset.reviewChecking;syncNotes(form);ready();}
    }else{browseNext(form,section,deferred);ready();}
  });
  document.querySelectorAll('[data-knowledge-review]').forEach(syncNotes);compactShell();
  document.addEventListener('change',function(event){var form=event.target.closest('[data-knowledge-review]');if(form)syncNotes(form);});
  document.addEventListener('input',function(event){
    // Hydration replays input/change for native controls. It is not an owner
    // edit: the stored review stamps still bind decisions to their exact text.
    if(restoring())return;
    var form=event.target.closest('[data-knowledge-review]');if(!form)return;
    var name=event.target.name || '';
    if(name.startsWith('content_') || name.startsWith('label_')){
      var id=name.slice(name.indexOf('_')+1),action=form.elements['action_'+id],stamp=form.elements['reviewed_'+id];
      if(action && action.value){action.value='';if(stamp)stamp.value='';notice(form,'This note changed. Review its new wording before Save. Other note decisions remain.');}
    }
    syncNotes(form);
  });
  window.Blam8KnowledgeReview={replace:replace,signature:signature,focusNote:focusNote,syncNotes:syncNotes,noteTool:noteTool,check:checkReview};
  document.addEventListener('submit',async function(event){
    var form=event.target,button=event.submitter;
    if(!form.matches('[data-knowledge-review]') || !button || button.value!=='save' || event.defaultPrevented)return;
    event.preventDefault();
    var hint=form.querySelector('[data-save-hint]');
    if(busy || window.blam8KnowledgeImportBusy){
      if(hint && !busy)hint.textContent='Wait for the current check to finish, then save.';
      return;
    }
    if(!syncNotes(form))return;
    var body=new FormData(form);body.set('operation','save');
    var controls=Array.from(form.querySelectorAll('input,textarea,select,button')),disabled=controls.map(function(el){return el.disabled;});
    busy=true;window.blam8KnowledgeImportBusy=true;controls.forEach(function(el){el.disabled=true;});ready();
    notice(form,'Saving your reviewed Knowledge…');
    if(hint)hint.textContent='Saving your reviewed Knowledge…';
    try{
      var response=await (window.Blam8DeviceSync ? window.Blam8DeviceSync.request : fetch)(form.action,{method:'POST',headers:{Accept:'application/json'},body:body});
      var data=await response.json().catch(function(){return {};});
      if(!response.ok)throw new Error(typeof data.detail==='string'?data.detail:'Save could not be confirmed. Your review remains on this page.');
      if(!data.saved)throw new Error('Save could not be confirmed. Reload to check before trying again.');
      window.location.assign(data.return_to);
    }catch(error){
      var message=error instanceof TypeError ? 'Save could not be confirmed. Check Knowledge before trying again.' : error.message;
      notice(form,message);
      if(hint)hint.textContent=response && response.status===400 ? 'Nothing saved. '+message : message;
      var status=hint || form.querySelector('[data-review-status]');
      if(status && status.scrollIntoView)status.scrollIntoView({block:'nearest'});
    }
    finally{controls.forEach(function(el,i){el.disabled=disabled[i];});busy=false;window.blam8KnowledgeImportBusy=false;ready();}
  },true);
  document.addEventListener('submit',async function(event){
    var form=event.target, button=event.submitter;
    if(!form.matches('[data-knowledge-review]') || !button || button.value!=='preview')return;
    if(event.defaultPrevented)return;
    event.preventDefault();
    await checkReview(form);
  },true);
  async function checkReview(form,expectedVersion){
    if(busy || window.blam8KnowledgeImportBusy || window.Blam8KnowledgeSourceReview && window.Blam8KnowledgeSourceReview.working())return null;
    var body=new FormData(form);body.set('operation','preview');
    if(expectedVersion)body.set('correction_recheck_version',expectedVersion);
    var controls=Array.from(form.querySelectorAll('input,textarea,select,button'));
    var disabled=controls.map(function(el){return el.disabled;});
    busy=true;window.blam8KnowledgeImportBusy=true;ready();
    controls.forEach(function(el){el.disabled=true;});notice(form,'Checking changes and overlaps… No facts are being saved.');
    try{
      var response=await (window.Blam8DeviceSync ? window.Blam8DeviceSync.request : fetch)(form.action,{method:'POST',headers:{Accept:'application/json'},body:body});
      var data=await response.json();if(!response.ok)throw new Error(typeof data.detail==='string'?data.detail:'The check failed. Your edits remain.');
      replace(data,form.dataset.knowledgeReview);
      var updated=document.querySelector('[data-knowledge-review="'+form.dataset.knowledgeReview+'"]');notice(updated,data.summary);
      return updated;
    }catch(e){notice(form,e.message || 'Check failed. Your local edits remain; no facts saved.');return null;}
    finally{controls.forEach(function(el,i){el.disabled=disabled[i];});busy=false;window.blam8KnowledgeImportBusy=false;ready();}
  }
  window.addEventListener('blam8:knowledge-review',async function(){
    try{var r=await fetch('/onboarding/knowledge/reviews',{cache:'no-store'});if(!r.ok)throw new Error();replace(await r.json());}
    catch(e){document.querySelectorAll('[data-knowledge-review]').forEach(function(f){notice(f,'Review refresh could not be confirmed. Your local edits remain; reload only after preserving them.');});}
  });
  document.addEventListener('input',function(e){if(restoring())return;var f=e.target.closest('[data-knowledge-review]');if(f)f.dataset.reviewDirty='1';ready();});
  document.addEventListener('change',function(e){if(restoring())return;var f=e.target.closest('[data-knowledge-review]');if(f)f.dataset.reviewDirty='1';ready();});
  if(!go || !input)return;
  var status=document.getElementById('site-status'), box=document.getElementById('site-box');
  function say(text){status.hidden=false;status.textContent=text;}
  function announce(ok){window.blam8SiteRead={done:true,ok:ok};document.dispatchEvent(new CustomEvent('blam8:site-read',{detail:{ok:ok}}));ready();}
  async function read(){
    if(lifecycle && lifecycle.dataset.state==='unconfirmed'){
      try{var stored=await fetch('/onboarding/knowledge/reviews',{cache:'no-store'});if(!stored.ok)throw new Error();replace(await stored.json());say('Stored reviews checked. Compare any changed version before starting another read.');}
      catch(e){say('Stored drafts could not be checked. Your local edits remain; do not repeat the read yet.');}return;
    }
    if(busy || window.blam8KnowledgeImportBusy || (window.Blam8KnowledgeSourceReview && window.Blam8KnowledgeSourceReview.working()))return;
    if(!input.value.trim()){say('Paste your website address first.');return;}
    reading(true);
    present({state:'reading',message:'Reading key pages and preparing pending drafts. Existing edits are preserved.'});ready();
    say('Reading website… Please wait before continuing. No facts are being saved.');
    var ok=false,received=false;
    try{
      var fd=new FormData();fd.append('url',input.value.trim());fd.append('csrf_token',document.getElementById('knowledge-review-csrf').value);
      var response=await (window.Blam8DeviceSync ? window.Blam8DeviceSync.request : fetch)('/onboarding/knowledge/website',{method:'POST',body:fd});
      var data=await response.json();received=true;
      if(!response.ok)throw new Error(data.error || data.detail || 'Could not read that site.');
      replace(data);ok=true;say('Read '+data.pages.length+' pages. Drafts are pending. Review capture limits and source gaps; no facts saved.');
    }catch(e){
      present({state:received?'error':'unconfirmed',message:received?e.message+' No new drafts were confirmed. Existing drafts remain.':'The response was not confirmed. Reload to check stored drafts before starting another read; preserve local edits first.'});
      say('Your existing review edits remain on this page.');
    }finally{reading(false);announce(ok);}
  }
  go.addEventListener('click',read);
  input.addEventListener('keydown',function(e){if(e.key==='Enter'){e.preventDefault();read();}});
  input.addEventListener('input',function(){if(!busy && lifecycle.dataset.state!=='unconfirmed')present({state:'idle',message:'Address changed. Read deliberately when ready; existing pending drafts remain below.'});});
  if(box.dataset.autoSite==='1' && input.value.trim() && (!lifecycle || lifecycle.dataset.state==='idle')){
    var stamp='blam8_site_autoread:'+box.dataset.scope+':'+input.value.trim(),attempted=false;
    try{attempted=sessionStorage.getItem(stamp)==='1';sessionStorage.setItem(stamp,'1');}catch(e){}
    if(attempted){present({state:'error',message:'A previous read was attempted in this tab. No completed website drafts are confirmed by this page. Review stored drafts before deliberately trying again.'});announce(false);}else read();
  }
})();
