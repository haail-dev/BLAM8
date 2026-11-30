/* One durable decision, its existing card and its real owning page. */
(function () {
  'use strict';
  var state=null, panel=null, opener=null, busy=false, highlight=null, host=null, status=null, readyForDraft=false;
  var previews=window.Blam8ProposalForms;
  var associating={};
  var revealed=null;
  var acceptanceNotice=null, handledAcceptances=new Set();
  function questionKey(){
    if(!state || !state.stop)return '';
    return state.stop.id+(state.field_picker?':'+(state.field_picker.group || 'customer'):'');
  }
  function fieldAcceptance(card){
    const changes=card?.last_action?.changes;
    if(card?.page!=='dependants' || !card.id || !Number.isInteger(card.revision) ||
       card.last_action?.kind!=='accept' || !changes?.length)return null;
    if(!changes.every(change=>change.name==='field' && change.after?.label && change.fields?.kind &&
      card.lines?.some(line=>line.id===change.id && line.status==='applied')))return null;
    const groups=[...new Set(changes.map(change=>change.fields.kind))];
    if(groups.length!==1)return null;
    return {key:card.id+':'+card.revision,
      text:'Saved '+changes.map(change=>change.after.label).join(' and ')+' for '+groups[0]+'.'};
  }
  function showFieldAcceptance(data){
    const receipt=state.field_picker && (data.cards || []).map(fieldAcceptance).find(Boolean);
    if(!receipt){if(acceptanceNotice)acceptanceNotice.remove();acceptanceNotice=null;return;}
    if(!acceptanceNotice || acceptanceNotice.dataset.guideAcceptance!==receipt.key){
      if(acceptanceNotice)acceptanceNotice.remove();
      acceptanceNotice=el('p',receipt.text,'guided-acceptance');
      acceptanceNotice.dataset.guideAcceptance=receipt.key;
      acceptanceNotice.setAttribute('role','status');
    }
    // Restore the same receipt on read; never append a new transcript/save/model turn.
    if(acceptanceNotice.parentNode!==host)host.prepend(acceptanceNotice);
  }
  var sectionContext={
    'diary.activities':'Choose which activities the assistant can help arrange, and which you will arrange yourself.',
    'diary.time':'Set the times and capacity available for bookings. These rules apply only when booking is enabled.',
    'diary.conditions':'Choose what customers must provide before a booking can go ahead, such as answers or documents.',
    'records.relationships':'Keep separate records for people, places or items linked to a customer. Give each type a name that fits your business.',
    'records.information':'A field is a detail you want to keep, such as a phone number. Tell me what you collect and whether I should ask if it’s missing. You can leave a record type empty.',
    'records.progress':'Choose whether to track stages for customers or their related records, and what should happen when a stage changes.',
    'charges.responsibility':'Choose who is responsible for charges and which business details appear on quotes and invoices.',
    'charges.terms':'Review your charges, payment deadlines and any deposit rules.',
    'charges.methods':'Choose how customers can pay and which payment instructions to include.'
  };
  var stream=null, conversation=null, navigation=null, historyButton=null, tailSpace=null, messageObserver=null, navigating=false;
  var followingQuestion=true;
  function updateHistoryShortcut(){
    if(!stream || !host || !historyButton)return;
    var show=host.getBoundingClientRect().top>stream.getBoundingClientRect().top+12;
    var label=show?'Current question':'Earlier conversation';
    historyButton.firstElementChild.textContent=label;
    historyButton.title=label;
    historyButton.dataset.readingHistory=String(show);
  }
  function fitQuestionSpace(){
    if(!stream || !tailSpace || !stream.clientHeight)return 0;
    var questionTop=host.getBoundingClientRect().top;
    var contentHeight=tailSpace.getBoundingClientRect().top-questionTop;
    tailSpace.style.height=Math.max(0,Math.ceil(stream.clientHeight-contentHeight))+'px';
    return questionTop-stream.getBoundingClientRect().top+stream.scrollTop;
  }
  function scrollToQuestion(){
    if(!stream)return;
    followingQuestion=true;
    stream.scrollTop=fitQuestionSpace();
    updateHistoryShortcut();
  }
  function scrollToReply(reply){
    if(!stream || !stream.contains(reply))return;
    followingQuestion=false;
    stream.scrollTop+=reply.getBoundingClientRect().top-stream.getBoundingClientRect().top;
  }
  function savedRecordTypes(){
    const stop=state && state.stop;
    return stop && (stop.decision_id || stop.id)==='dependants/group' &&
      ['applied','partial'].includes(state.guide.decisions['dependants/group']);
  }
  function messagesChanged(){
    if(!conversation)return;
    var messages=document.getElementById('bc-messages'), earlier=0;
    messages.querySelectorAll(':scope > [data-bc-role]').forEach(function(item){
      var old=!!item.dataset.bcRole && item.dataset.guideStop!==(state&&state.stop?state.stop.id:'') &&
        item.dataset.guideStop!==(state&&state.stop?state.stop.decision_id:undefined);
      item.classList.toggle('guided-earlier',old);if(old)earlier++;
    });
    messages.querySelectorAll(':scope > .bc-setup-applied').forEach(function(record){
      record.classList.add('guided-earlier');
      earlier++;
    });
    if(historyButton)historyButton.hidden=!earlier;
    if(followingQuestion)scrollToQuestion();else fitQuestionSpace();
  }
  function arrange(){
    var parent=document.getElementById('bc-panel'), messages=document.getElementById('bc-messages');
    if(!parent||!messages)return;
    if(active()){
      if(!stream){
        stream=el('div',null,'guided-stream');
        tailSpace=el('div');tailSpace.setAttribute('aria-hidden','true');
        conversation=el('section',null,'guided-conversation');
        conversation.setAttribute('aria-label','Setup conversation');
        historyButton=button('',function(){
          var earlier=messages.querySelectorAll('.guided-earlier');
          if(historyButton.dataset.readingHistory==='true' || !earlier.length)scrollToQuestion();
          else {
            followingQuestion=false;
            stream.scrollTop=Math.max(0,stream.scrollTop+earlier[earlier.length-1].getBoundingClientRect().top-stream.getBoundingClientRect().top);
          }
          updateHistoryShortcut();
        });
        historyButton.className='guided-history rounded-lg text-white/80 hover:bg-white/10';
        historyButton.setAttribute('aria-controls','bc-messages');
        historyButton.appendChild(el('span','','sr-only'));
        ['wheel','touchstart','pointerdown','keydown'].forEach(function(event){
          stream.addEventListener(event,function(){followingQuestion=false;},{passive:true});
        });
        stream.addEventListener('scroll',updateHistoryShortcut,{passive:true});
        updateHistoryShortcut();
        var close=document.getElementById('bc-close');
        close.parentNode.insertBefore(historyButton,close);
        messageObserver=new MutationObserver(messagesChanged);messageObserver.observe(messages,{childList:true});
        parent.insertBefore(stream,parent.querySelector('#bc-form'));
      }
      if(messages.parentElement!==conversation)conversation.appendChild(messages);
      var sections=[host,conversation];
      if(panel)sections.push(panel.error,panel.tray);
      sections.push(tailSpace);
      sections.forEach(function(section,index){
        if(stream.children[index]!==section)stream.insertBefore(section,stream.children[index]||null);
      });
      // The step's actions and More options stay together above the composer.
      if(!navigation)navigation=el('div',null,'guided-navigation');parent.insertBefore(navigation,parent.querySelector('#bc-form'));
      messagesChanged();
      document.getElementById('bc-title').textContent='BLAM8 assistant — Setup';
      document.getElementById('bc-input').placeholder='Answer or ask a question…';
      var send=document.getElementById('bc-send');
      if(!send.dataset.guideOriginal){send.dataset.guideOriginal=send.innerHTML;send.dataset.guideLabel=send.getAttribute('aria-label') || '';}
      send.textContent='Next';send.setAttribute('aria-label','Next');
      parent.setAttribute('aria-live','off');
    }else if(stream){
      parent.insertBefore(host,parent.querySelector('#bc-form'));
      parent.insertBefore(messages,parent.querySelector('#bc-form'));
      if(panel){parent.insertBefore(panel.error,parent.querySelector('#bc-form'));parent.insertBefore(panel.tray,parent.querySelector('#bc-form'));}
      historyButton.remove();stream.remove();if(navigation)navigation.remove();stream=null;conversation=null;navigation=null;historyButton=null;tailSpace=null;
      if(messageObserver){messageObserver.disconnect();messageObserver=null;}
      parent.setAttribute('aria-live','polite');
      document.getElementById('bc-input').placeholder='Ask a question…';
      var send=document.getElementById('bc-send');
      if(send.dataset.guideOriginal){send.innerHTML=send.dataset.guideOriginal;send.setAttribute('aria-label',send.dataset.guideLabel);delete send.dataset.guideOriginal;delete send.dataset.guideLabel;}
      var main=document.querySelector('main');if(main)main.style.maxHeight='';
    }
  }
  function el(tag,text,cls){var n=document.createElement(tag);if(text)n.textContent=text;if(cls)n.className=cls;return n;}
  function button(text,work,primary){var b=el('button',text,primary?'guided-primary':'');b.type='button';b.disabled=busy;b.addEventListener('click',work);return b;}
  function hasOutstandingSuggestion(){
    if(!active()||!state.stop)return false;
    var decision=state.guide.decisions[state.stop.decision_id||state.stop.id];
    if(state.pending&&!['applied','cancelled','partial'].includes(decision))return true;
    return !!(panel&&panel.data&&(panel.data.cards||[]).some(function(card){return selection(card).length>0;}));
  }
  function syncNextAvailability(){
    var next=document.querySelector('#bc-form .guided-composer-next');
    if(next?.hasAttribute('data-requirements-next')){
      const form=window.Blam8DiaryForm, count=form.requirementLines().length;
      const disabled=busy || !form.requirementsReady();
      const submit=document.querySelector('[data-submit-requirements]');
      if(submit)submit.disabled=disabled;
      next.disabled=disabled;
      next.setAttribute('aria-disabled',String(disabled));
      const none=document.querySelector('[data-no-requirements]');
      if(none){none.hidden=count>0;none.setAttribute('aria-pressed',String(!count && form.requirementsReady()));}
      const ask=host.querySelector('.guided-ask');
      if(ask)ask.textContent=count ? count+' booking requirement'+(count===1?'':'s')+' entered. Submit when ready.' :
        form.requirementsReady()?'No requirements selected. Submit when ready.':state.stop.question;
      return;
    }
    if(next && next.hasAttribute('data-diary-next')){
      var ready=window.Blam8DiaryForm.ready();
      next.disabled=busy || !ready;
      next.setAttribute('aria-disabled',String(next.disabled));
      return;
    }
    if(next && next.hasAttribute('data-progress-choice')){
      if(!busy)window.Blam8ProgressPicker.sync();
      return;
    }
    if(next && next.hasAttribute('data-field-picker-next')){
      if(!busy)window.Blam8FieldPicker.sync();
      return;
    }
    if(next && next.hasAttribute('data-record-picker-next')){
      if(!busy)window.Blam8RecordPicker.sync();
      return;
    }
    var blocked=!!next&&hasOutstandingSuggestion();
    if(next){next.disabled=busy;next.setAttribute('aria-disabled',String(busy || blocked));}
    var notice=document.querySelector('#bc-form .guided-next-notice');
    if(notice&&(!blocked||notice.dataset.stop!==state.stop.id))notice.remove();
  }
  function clearSubmittedText(input, submitted){
    if(input.value.trim()===submitted){
      input.value='';
      input.dispatchEvent(new Event('input',{bubbles:true}));
    }
  }
  function advance(){
    if(!hasOutstandingSuggestion())return action('next');
    var form=document.getElementById('bc-form'), notice=form.querySelector('.guided-next-notice');
    if(!notice){
      notice=el('p',null,'guided-next-notice');notice.setAttribute('role','status');
      notice.dataset.stop=state.stop.id;form.prepend(notice);
    }
    notice.textContent='You still have suggested settings to review. Accept the changes, edit them, or choose Leave to dismiss them.';
  }
  function controlsBusy(on){if(host)document.querySelectorAll('.guided-question button,.guided-navigation button,.guided-composer-next,[data-submit-requirements]').forEach(function(b){b.disabled=on;});
    syncNextAvailability();
    document.querySelectorAll('[data-guided-start],[data-guided-entry]').forEach(function(b){b.disabled=on;});}
  function note(text){if(status)status.textContent=text;
    var intro=document.querySelector('[data-guided-intro-status]');if(intro&&!active())intro.textContent=text;}
  function csrf(){var m=document.cookie.match(/(?:^|;\s*)bl_csrf=([^;]+)/);return m?decodeURIComponent(m[1]):'';}
  async function request(path,body){var options={cache:'no-store',method:body?'POST':'GET',
    headers:{'Content-Type':'application/json','X-CSRF-Token':csrf()},body:body?JSON.stringify(body):undefined};
    var sync=window.Blam8DeviceSync;
    if(body && sync)options.recoverReceipt=true;
    var r=await (body && sync?sync.request('/app/setup/guide'+path,options):fetch('/app/setup/guide'+path,options));
    var result=await r.json();if(!r.ok){var failed=Error(typeof result.detail==='string'?result.detail:'The guide could not be confirmed. Reload its current state.');
      failed.status=r.status;throw failed;}return result;}
  function active(){return !!(state&&state.guide&&state.guide.status==='active'&&state.guide.intro_ack);}
  function clear(){if(previews)previews.clear();if(highlight)highlight.classList.remove('guided-target');highlight=null;}
  function confirmDiscard(reason){return !previews || !previews.anyDirty() || window.confirm('You have unsaved changes on this page. '+reason+' will discard those edits. Keep this page open to save or review them first, or continue and discard them.');}
  function navigate(){var path=state.stop.href.split('#')[0];if(path===location.pathname||navigating)return;
    if(!confirmDiscard('Opening the next guide page')){note('Your edits are kept here. Open the current guide page when you are ready.');return;}
    var sync=window.Blam8DeviceSync;
    navigating=true;
    Promise.resolve(sync?sync.flush():null).then(function(){location.assign(state.stop.href);}).catch(function(){navigating=false;note('Sync could not be confirmed. Your page is kept.');});}
  function resumeLocation(){
    if(active()&&state.stop.href.split('#')[0]!==location.pathname&&(!previews||!previews.anyDirty()))navigate();
  }
  async function refresh(accepted){var next=await request('/state');state=next;
    const receipt=fieldAcceptance(accepted);
    if(receipt && !handledAcceptances.has(receipt.key)){
      handledAcceptances.add(receipt.key);revealed=null;
    }
    paint();if(panel)panel.paint();return next;}
  async function action(operation,choice){
    if(busy)return;
    busy=true;
    controlsBusy(true);
    var composer=Array.from(document.querySelectorAll('#bc-input,#bc-form button[type="submit"]')).map(function(e){var prior=e.disabled;e.disabled=true;return [e,prior];});
    try{
      var body={revision:state.revision,stop:state.stop?state.stop.id:'intro',operation:operation};if(choice)body.choice=choice;
      state=operation==='answer'
        ? await request('/answer',{revision:state.revision,stop:state.stop.id,state:'answered',value:choice,advance:true})
        : await request('/action',body);
      clear();if(panel)await panel.load();
      if(operation==='knowledge_use_updated'||operation==='knowledge_keep_earlier')revealed=null;
      paint();
      if(operation==='pause'&&window.blam8ConciergeClose)window.blam8ConciergeClose();
      if(operation!=='pause')navigate();
      return true;
    }catch(e){note(e.message+' Your page and text are kept.');}
    finally{busy=false;controlsBusy(false);composer.forEach(function(pair){pair[0].disabled=pair[1];});}
  }
  function ensureHost(){
    if(host)return;
    var parent=document.getElementById('bc-panel');if(!parent)return;
    host=el('section',null,'guided-question');host.setAttribute('aria-label','Current setup decision');
    parent.insertBefore(host,parent.querySelector('#bc-messages'));
  }
  function moneyPage(){return !!document.querySelector('[data-money-choice],[data-money-preferences],[data-money-complete]');}
  var diaryCollapsed=false;
  function paint(){
    // Rebuilding the question can temporarily shrink the stream and clamp its
    // scrollTop. Keep the visible history item anchored unless this action
    // explicitly reveals a new question.
    const historyItem=stream && !followingQuestion &&
      Array.from(document.getElementById('bc-messages').children).find(item=>
        item.getBoundingClientRect().bottom>stream.getBoundingClientRect().top);
    const historyPosition=historyItem && {item:historyItem,top:historyItem.getBoundingClientRect().top};
    var section=state && state.section;
    var sectionText=section ? section.group+(section.number?' · Section '+section.number+' of '+section.total:'') : 'Guided setup';
    var formSection=document.querySelector('[data-records-section]');
    if(formSection){
      formSection.hidden=!(section && (state.stop.substep || '').startsWith('records.') && state.stop.href.split('#')[0]===location.pathname);
      if(!formSection.hidden)formSection.textContent=sectionText;
    }
    const group=state?.stop?.substep?.split('.')[0] ||
      ({'choice.records':'records','choice.diary':'diary','orientation.money':'charges'})[state?.stop?.id];
    if(group&&state.progress){
      document.dispatchEvent(new CustomEvent('onboarding:progress',{detail:{
        current:group,groups:state.progress,revision:state.revision}}));
    }
    var recordChoice=document.querySelector('[data-record-type-choice]');
    if(recordChoice && state){
      var onRecords=state.stop && state.stop.id==='relevance.records.relationships' &&
        state.guide && (state.guide.status==='active' || state.guide.status==='paused');
      recordChoice.hidden=!onRecords;
      var submit=document.querySelector('#dep-form [type="submit"]');
      if(onRecords){
        submit.setAttribute('formaction','/app/diary/dependants?guide_revision='+state.revision);
        document.getElementById('record-type-choice').action='/app/setup/guide/related-records?revision='+state.revision;
      } else submit.removeAttribute('formaction');
    }
    var picker=window.Blam8RecordPicker;
    if(picker)picker.show(Boolean(onRecords),state && state.revision,request);
    var progressPicker=window.Blam8ProgressPicker;
    var progressView=progressPicker && state && state.progress_picker;
    const progressDecision=state?.stop?.decision_id || state?.stop?.id;
    const progressReview=progressPicker && !progressView && active() &&
      ['crm_settings/stage','crm_settings/quiet_days'].includes(progressDecision);
    if(progressPicker)progressPicker.show(progressView || (progressReview?'review':null),state && state.revision,request);
    var fieldPicker=window.Blam8FieldPicker;
    var fieldView=fieldPicker && state && state.field_picker;
    if(fieldPicker)fieldPicker.show(fieldView,state && state.revision,request);
    ensureHost();if(!host)return;
    var oldNext=document.querySelector('#bc-form .guided-composer-next');
    if(oldNext)oldNext.remove();
    document.querySelector('[data-diary-selection-hint]')?.remove();
    var previousField=host.querySelector('.guided-answer-field .guided-direct-answer');
    host.replaceChildren();
    var hasGuide=!!(state&&state.guide), running=active();
    if (!(state?.stop?.substep || '').startsWith('diary.') && !moneyPage()) diaryCollapsed=false;
    document.body.classList.toggle('guided-running',running && !diaryCollapsed);
    arrange();
    var diaryForm=window.Blam8DiaryForm;
    if(diaryForm)diaryForm.render(running?state:null, running?target():null, WORDS);
    if(!running)syncNextAvailability();
    if(!hasGuide)return;
    status=el('p',null,'guided-status');status.setAttribute('role','status');status.setAttribute('aria-live','polite');
    if(!running){
      if(state.guide.status==='paused'){host.appendChild(el('p','Guided setup is paused. Your question and pending suggestions are kept.'));
        host.appendChild(button('Resume guided setup',function(){action('resume');}));host.appendChild(status);}
      return;
    }
    if(opener&&!diaryCollapsed&&(!window.Blam8DeviceSync||window.Blam8DeviceSync.isReady()))opener();
    var stop=state.stop;
    if(!stop.saved_choice)host.appendChild(el('p',sectionText,'guided-progress'));
    if(state.section&&!progressView&&state.section.label!==stop.title)host.appendChild(el('p',state.section.label,'guided-section'));
    var fieldSnapshot=state.field_review && document.getElementById('saved-record-field-review');
    var emptyFields=fieldSnapshot && !fieldSnapshot.content.querySelector('[data-saved-field]');
    if(!stop.saved_choice)host.appendChild(el('p',savedRecordTypes()?'Record types saved':progressView==='quiet'?'Follow-up reminders':progressView?'Progress and follow-up':emptyFields?'Choose what to track':stop.title,'guided-title'));
    var contextText=stop.description || (['relevance','fact'].includes(stop.kind) && sectionContext[stop.substep]);
    if(progressView){
      var records=(state.scopes||[]).filter(function(s){return s.type==='record_group';}).map(function(s){return s.label;});
      var goal=state.progress_goal && state.progress_goal.trim();
      contextText=progressView==='quiet'?'Choose when BLAM8 flags a quiet contact for you to follow up.':
        [goal && goal.length<=120?'Your goal: '+goal+'.':'',records.length?'You chose to track '+records.join(', ')+'.':''].filter(Boolean).join(' ') || 'Choose how you track an enquiry from first contact to its outcome.';
    }
    if(fieldView)contextText=fieldView.label?'You chose to keep a record for each '+fieldView.label+'.':'Choose the details to remember when a customer shares them.';
    if(contextText && !savedRecordTypes())host.appendChild(el('p',contextText,'guided-context'));
    var viewPage=button(document.body.classList.contains('guided-page-expanded')?'Return to conversation':'Expand page',function(){
      document.body.classList.toggle('guided-page-expanded');sheet(null);
      viewPage.textContent=document.body.classList.contains('guided-page-expanded')?'Return to conversation':'Expand page';
      fit();if(highlight)highlight.scrollIntoView({block:'start',behavior:'instant'});
    });viewPage.className='guided-page-toggle';host.appendChild(viewPage);
    const moneyStep=stop.id==='orientation.money' || (stop.substep || '').startsWith('charges.');
    if(moneyStep)host.prepend(host.querySelector('.guided-title'));
    var decision=state.guide.decisions[stop.decision_id||stop.id];
    var pending=!!state.pending && ['applied','cancelled','partial'].indexOf(decision)===-1;
    var choiceQuestion=stop.kind==='relevance'||stop.kind==='need';
    var prices=state.price_reference, pricingQuestion=prices&&prices.current;
    var reviewingExample=stop.question_id==='diary.example' && state.discovery && state.discovery.prefill && state.discovery.prefill.value!=null;
    var optedIntoCrm=state.guide.decisions['choice.records']==='needed';
    function addQuestion(text){
      var question=el('p',text,'guided-ask');
      if(moneyStep || stop.options || /^(records|diary)\./.test(stop.substep))host.appendChild(question);
      else host.prepend(question);
    }
    if(savedRecordTypes())host.appendChild(el('p','The form shows the record types and details you kept. Select Next to continue to the record fields question.'));
    else if(progressView)addQuestion(progressView==='stages'?'Which stages fit the way you handle enquiries?':'How long should a contact be quiet before I flag them for you?');
    else if(pricingQuestion)host.appendChild(el('p',prices.saved?'Review your saved prices':'Do these prices from your Knowledge note still apply?'));
    else if(reviewingExample)host.appendChild(el('p','Review your example entry'));
    else if((stop.decision_id||stop.id)==='crm_settings/quiet_days' && decision==='applied'){
      host.appendChild(el('p',state.guide.stages_first?'Your follow-up reminder is saved.':'Your follow-up reminder is saved. Next, review your pipeline stages.'));
    }
    else if(emptyFields){
      host.appendChild(el('p','You haven’t saved any fields. Add one if there’s a detail you use, such as a phone number for a contact or a budget for a deal. You can also leave these forms empty.'));
    }
    else if((!pending||stop.kind==='explanation')&&(!choiceQuestion||decision==='applied'||decision==='cancelled')){
      var promptText=stop.kind==='explanation'?stop.question:decision==='applied'?(stop.id==='crm_fields/contact_field'?'Your contact fields were saved. Next, review Companies.':'The displayed changes were saved.'):
        decision==='cancelled'?'You left these suggestions. Next moves on without saving them.':stop.question;
      if(promptText===stop.question){if(!choiceQuestion)addQuestion(promptText);}
      else host.appendChild(el('p',promptText));
    }
    if(choiceQuestion&&!progressView){
      var question=stop.question;
      if(onRecords && picker)question='Which record types would you like to keep?';
      if(fieldView)question=fieldView.label?'Which details would you like to keep about '+fieldView.label+' and your customers?':'Which customer details would you like to keep?';
      else if(stop.id==='relevance.records.information'){
        var types=(state.scopes || []).filter(function(scope){return scope.type==='record_group';});
        if(types.length)question='Would you like to keep extra details about customers or these records: '+
          types.map(function(type){return type.label;}).join(', ')+'?';
      }
      addQuestion(question);
    }
    if(stop.kind==='explanation'&&decision&&!savedRecordTypes())host.appendChild(el('p',decision==='applied'?'The displayed changes were saved.':
      decision==='cancelled'?'You left these suggestions. The page shows its current settings.':
      decision==='partial'?'Some choices were saved and others left. Review their receipts in the setup record.':'','guided-why'));
    if(stop.current_setting){
      var currentMode=el('p','Current booking mode: ');
      currentMode.appendChild(el('strong',stop.current_setting));host.appendChild(currentMode);
    }
    if(prices)host.appendChild(el('p',(prices.saved?'Your saved prices: ':'From Knowledge: ')+prices.text,'guided-why'));
    (stop.kind==='fact'&&!pricingQuestion?state.answers||[]:[]).forEach(function(a){
      var covered=a.provenance&&['knowledge_owner_review','about_you_owner_review'].includes(a.provenance.kind);
      var row=el('p',null,'guided-why');
      if(covered)row.appendChild(el('span','Already covered','guided-covered'));
      else row.append('Your answer');
      row.append(' — '+(typeof a.value==='boolean'?(a.value?'Yes':'No'):(stop.choice_labels||{})[a.value]||String(a.value)));
      host.appendChild(row);
    });
    (state.knowledge_conflicts||[]).forEach(function(conflict){
      var box=el('section',null,'guided-knowledge-conflict');box.setAttribute('role','status');
      box.appendChild(el('p',conflict.message));
      box.appendChild(el('p','Earlier answer: '+String(conflict.earlier.value==null?'Not applicable':conflict.earlier.value)));
      if(conflict.candidate&&conflict.candidate.state==='answered')box.appendChild(el('p','Updated Knowledge: '+String(conflict.candidate.answer)));
      box.appendChild(el('p','Choose which answer to use, or edit the suggestion. Settings still need explicit acceptance.'));
      if(['answered','not_applicable'].indexOf(conflict.earlier.state)!==-1)box.appendChild(button('Use earlier answer',function(){action('knowledge_keep_earlier',conflict.id);}));
      if(conflict.candidate&&['answered','not_applicable'].indexOf(conflict.candidate.state)!==-1)box.appendChild(button('Use updated answer',function(){action('knowledge_use_updated',conflict.id);}));
      host.appendChild(box);
    });
    if(stop.why && stop.why!==contextText && !pending && !stop.why.startsWith('The owner ')){var why=el('details',null,'guided-why');why.appendChild(el('summary','Why this matters'));why.appendChild(el('p',stop.why));host.appendChild(why);}
    var diaryFact=stop.kind==='fact' && stop.substep.startsWith('diary.');
    var diaryFixedChoice=diaryFact && ['boolean','choice'].includes(stop.answer_kind);
    if(diaryFixedChoice){
      var options=el('div',null,'guided-choices');
      var values=stop.answer_kind==='boolean'?[true,false]:stop.choices;
      var labels=stop.choice_labels||{};
      values.forEach(function(value){
        var label=stop.answer_kind==='boolean'?(value?'Yes':'No'):(labels[value]||value);
        options.appendChild(button(label,function(){action('answer',value);}));
      });
      host.appendChild(options);
    }
    if(stop.kind==='fact' && !diaryFact){
      var direct=el('label',pricingQuestion?'Review or edit prices':'Answer directly','guided-answer-field');
      var field;
      if(stop.answer_kind==='boolean'||stop.answer_kind==='choice'){
        field=el('select');var blank=el('option','Choose an answer');blank.value='';field.appendChild(blank);
        var choices=stop.answer_kind==='boolean'?['true','false']:stop.choices;
        choices.forEach(function(value){var words=stop.choice_labels||{true:'Yes',false:'No'};
          var option=el('option',words[value]||value);option.value=value;field.appendChild(option);});
      }else{field=el('textarea');field.rows=2;field.maxLength=2000;}
      var savedAnswer=(state.answers||[]).find(function(answer){return answer.question===stop.question_id;});
      if(!savedAnswer&&!pricingQuestion&&!(state.knowledge_conflicts||[]).length){
        var answerStatus={deferred:'Left for later.',not_applicable:'Marked not applicable.'}[stop.answer_state];
        direct.appendChild(el('span',answerStatus||'No answer saved yet.','guided-answer-status'));
      }
      var savedValue=savedAnswer?String(savedAnswer.value):pricingQuestion&&prices.saved?prices.text:'';
      field.value=pricingQuestion?prices.text:savedValue;
      field.dataset.key=JSON.stringify([stop.id,state.guide.scope_type,state.guide.scope_id,state.revision]);
      if(previousField && previousField.dataset.key===field.dataset.key)field.value=previousField.value;
      field.setAttribute('aria-label',stop.question);field.className='guided-direct-answer';direct.appendChild(field);
      host.appendChild(direct);
    }
    if(stop.kind==='fact'&&(state.scopes||[]).length>1){
      var label=el('label','Answer for '),select=el('select');select.setAttribute('aria-label','Answer scope');
      state.scopes.filter(function(s){return (stop.scopes||[]).indexOf(s.type)!==-1;}).forEach(function(s){
        var option=el('option',s.label);option.value=s.type+':'+s.id;option.selected=s.type===state.guide.scope_type&&s.id===state.guide.scope_id;select.appendChild(option);});
      select.addEventListener('change',async function(){try{state=await request('/action',{revision:state.revision,stop:stop.id,operation:'scope',
        scope_type:select.value.split(':')[0],scope_id:select.value.slice(select.value.indexOf(':')+1)});paint();}catch(e){note(e.message);}});
      label.appendChild(select);host.appendChild(label);
    }
    var actions=el('div',null,'guided-actions');
    function placeNext(control,inComposer){
      control.classList.toggle('guided-composer-next',inComposer);
      if(inComposer){
        var send=document.getElementById('bc-send');
        if(send.nextElementSibling!==control)send.after(control);
      }else if(control.parentNode!==actions)actions.prepend(control);
      syncNextAvailability();
    }
    var more=el('details',null,'guided-more');more.appendChild(el('summary','More options'));
    var secondary=el('div',null,'guided-actions');more.appendChild(secondary);
    if(stop.kind==='intro'){
      actions.appendChild(button('Start guided setup',function(){action('start');},true));
    }else if(stop.kind==='money_preferences'){
      const native=document.querySelector('[data-money-preferences] form');
      if(native){
        const fields=native.querySelector('[data-money-fields]').cloneNode(true);
        fields.querySelectorAll('input').forEach(input=>{
          const original=native.querySelector('input[name="'+input.name+'"][value="'+input.value+'"]');
          input.checked=original.checked;
          input.addEventListener('change',()=>{original.checked=input.checked;});
        });
        native.onsubmit=event=>{
          if(!native.querySelector('[name="documents"]:checked')){
            event.preventDefault();
            const first=native.querySelector('[name="documents"]');
            first.setCustomValidity('Choose at least one item.');first.reportValidity();first.setCustomValidity('');
          }
        };
        native.onchange=()=>{
          fields.querySelectorAll('input').forEach(input=>{
            input.checked=native.querySelector('input[name="'+input.name+'"][value="'+input.value+'"]').checked;
          });
        };
        host.appendChild(fields);
        placeNext(button('Next',()=>{
          if(!native.querySelector('[name="documents"]:checked') || !native.querySelector('[name="authority"]:checked')){
            note('Choose what you use and how BLAM8 should help.');return;
          }
          native.requestSubmit();
        },true),true);
      }
    }else if(stop.id==='orientation.money'){
      const options=el('div',null,'guided-actions');
      options.dataset.moneyOptions='';
      stop.options.forEach(([value,label])=>{
        options.appendChild(button(label,()=>action('relevance',value)));
      });
      host.appendChild(options);
    }else if(stop.options){
      stop.options.forEach(function(option){
        var setup = option[0] === 'needed';
        actions.appendChild(button(setup ? 'Set up' : option[1],function(){action('relevance',option[0]);},setup));
      });
    }else if(progressView){
      progressPicker.mount(host);
      var progressNext=button('Next',function(){progressPicker.submit('needed');},true);
      progressNext.dataset.progressChoice='needed';
      placeNext(progressNext,true);
      (optedIntoCrm?['off']:['off','deferred']).forEach(function(choice){
        var control=button(choice==='off'?progressPicker.secondaryLabel():'Decide later',function(){progressPicker.submit(choice);});
        control.dataset.progressChoice=choice;actions.appendChild(control);
      });
    }else if(fieldView){
      fieldPicker.mount(host);
      var fieldsNext=button('Next',function(){fieldPicker.submit('needed');},true);
      fieldsNext.dataset.fieldPickerNext='';
      placeNext(fieldsNext,true);
      if(!fieldView.review){
        actions.appendChild(button('No extra fields',function(){fieldPicker.submit('off');}));
      }
      if(fieldView.review || !optedIntoCrm)actions.appendChild(button('Decide later',function(){fieldPicker.submit('deferred');}));
    }else if(stop.kind==='relevance'||stop.kind==='need'){
      var operation=stop.kind==='need'?'need':'relevance';
      if(onRecords && picker){
        picker.mount(host);
        var pickerNext=button('Next',picker.submit,true);
        pickerNext.dataset.recordPickerNext='';
        placeNext(pickerNext,true);
      }else actions.appendChild(button('Needed',function(){action(operation,'needed');},true));
      actions.appendChild(button('Not needed',function(){action(operation,'off');}));
      if(!onRecords || !optedIntoCrm)actions.appendChild(button('Decide later',function(){action(operation,'deferred');}));
    }else if(stop.kind==='review'){
      var savedFields=fieldSnapshot;
      if(savedFields){
        var summary=savedFields.content.cloneNode(true);
        summary.querySelectorAll('[data-review-need]').forEach(function(row){
          var choice=state.guide.decisions['need.'+row.dataset.reviewNeed];
          row.textContent={needed:'Tracking requested',off:'Not needed',deferred:'Left for later'}[choice]||'Still to answer';
        });
        host.appendChild(summary);
      }
      (state.unresolved||[]).forEach(function(item){actions.appendChild(button(item.id==='need.company_fields'?'Choose whether to track companies':item.id==='need.deal_fields'?'Choose whether to track deals':'Review '+item.title,function(){action('revisit',item.id);}));});
      if(!state.review_blocked && (!state.field_review || savedFields))actions.appendChild(button(state.field_review?'Continue to Progress and follow-up':'Continue - reviewed',function(){action('review');},true));
      else host.appendChild(el('p','Some decisions are still open. Revisit them or defer this section to continue.','guided-why'));
      actions.appendChild(button('Defer this section',function(){action('later');},state.review_blocked));
    }else if(state.finish_progress){
      if(state.draft)secondary.appendChild(button('Suggest separate record stages',()=>requestDraft(stop)));
      const destination=state.guide.charges_before_diary?'Charges and payments':'Diary';
      actions.appendChild(button('Continue to '+destination,function(){
        if(confirmDiscard('Continuing to '+destination))action('finish_progress');
      },true));
      host.appendChild(el('p','Continuing keeps your current progress settings and completes Records and workflows.','guided-why'));
    }else if(stop.kind==='finished' && stop.saved_choice){
      const next=button('Next',()=>action('finish'),true);
      next.dataset.finishReview='';
      placeNext(next,true);
    }else if(stop.kind==='finished'){
      actions.appendChild(button(state.guide.final_knowledge?'Continue to Knowledge':'Finish and open Home',function(){action('finish');},true));
    }else if(DISCOVERY.indexOf(stop.kind)!==-1){
      discovery(stop,actions,secondary,placeNext);
    }else{
      var nextLabel=(stop.decision_id||stop.id)==='crm_settings/quiet_days' && decision==='applied' && !state.guide.stages_first?'Next: Pipeline stages':'Next';
      if(diaryFact && !diaryFixedChoice){
        var composer=document.getElementById('bc-input');
        var saveText=button('Save and continue',async function(){
          var text=composer.value.trim();
          if(text && await action('answer',text))clearSubmittedText(composer,text);
        },true);
        saveText.classList.add('guided-save-text');
        actions.appendChild(saveText);
        placeNext(button('Next',advance,true),true);
      }else if(field){
        var nextAnswer=button('Next',function(){
          if(field.value===savedValue)return advance();
          if(!field.value.trim()){note('Enter an answer or choose an option below.');field.focus();return;}
          return action('answer',stop.answer_kind==='boolean'?field.value==='true':field.value);
        },true);
        function labelNext(){
          var unchanged=field.value===savedValue;
          var label=unchanged?'Next':'Save and continue';
          if(nextAnswer.textContent!==label)nextAnswer.textContent=label;
          placeNext(nextAnswer,unchanged);
        }
        field.addEventListener('input',labelNext);
        field.addEventListener('change',labelNext);
        labelNext();
      }else{
        placeNext(button(nextLabel,advance,!pending),true);
      }
      if(stop.kind==='decision'||stop.kind==='fact'||(stop.kind==='explanation' && pending)){
        secondary.appendChild(button(pending?'Keep draft for later':'Decide later',function(){action('later');}));
        secondary.appendChild(button('Not needed',function(){action('not_needed');}));
        if(stop.kind==='decision'&&!pending&&decision!=='applied'){
          var keepLabel=stop.current_setting?'Keep “'+stop.current_setting+'”':'Keep current settings';
          actions.appendChild(button(keepLabel,function(){action('keep_current');}));
        }
        if(readyForDraft&&state.draft&&!pending&&drafting!==stop.id&&!busy && !(stop.page==='crm_settings' && ['applied','partial','cancelled'].includes(decision)))requestDraft(stop);
      }
    }
    if(state.guide.knowledge_unavailable){
      host.appendChild(el('p','Reviewed Knowledge could not be loaded. Your existing answers are kept.','guided-why'));
      secondary.appendChild(button('Retry Knowledge',function(){action('retry_knowledge');}));
    }
    var pinned=[actions];
    if(secondary.childElementCount)pinned.push(more);
    navigation.replaceChildren.apply(navigation,pinned);navigation.scrollTop=0;host.appendChild(status);
    showSuggestionLoading();
    syncNextAvailability();
    if(location.pathname!==stop.href.split('#')[0]){
      var link=el('a','Open '+stop.title);link.href=stop.href;link.className='guided-owning-link';
      link.addEventListener('click',function(e){e.preventDefault();navigate();});host.appendChild(link);
      note('The current question is on its owning page. Your position is kept.');
    }
    if(diaryForm)diaryForm.renderLinks(host);
    if(panel)project(panel.data);
    const questionIdentity=questionKey();
    if(stream&&revealed!==questionIdentity && (revealed===null || followingQuestion || !fieldView)){
      scrollToQuestion();
    }
    fit();
    if(panel&&revealed!==questionIdentity){revealed=questionIdentity;if(highlight)requestAnimationFrame(function(){
      if(highlight&&(stop.id==='diary_settings/stay_mode'||!document.activeElement||!/^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement.tagName)))highlight.scrollIntoView({block:'start',behavior:'instant'});
    });}
    if(historyPosition && !followingQuestion && historyPosition.item.isConnected){
      stream.scrollTop+=historyPosition.item.getBoundingClientRect().top-historyPosition.top;
      updateHistoryShortcut();
    }
  }
  // ── Diary discovery: answers first, settings after ─────────────────────────
  var DISCOVERY=['diaries','diary_fact','hours','profile','diary_card','diary_requirements'], suggesting=null, suggestRetried=null, drafting=null;
  // The first suggestion for a records or booking-requirements page, drafted once by the server
  // from the business's own facts. Its reply joins the conversation and the card loads beside it.
  var loadingSuggestions=null;
  function showSuggestionLoading(){
    if(!active() || !loadingSuggestions || loadingSuggestions.stop!==state.stop.id){
      document.querySelectorAll('.guided-suggestions-loading').forEach(node=>node.remove());
      return;
    }
    const text='Checking for suggestions…';
    if(!host.querySelector('.guided-suggestions-loading')){
      const chat=el('p',text,'guided-suggestions-loading');
      chat.setAttribute('role','status');
      (host.querySelector('.guided-ask') || host.lastElementChild)?.after(chat);
    }
    const form=document.querySelector('[data-diary-guide]:not([hidden]) [data-diary-list]');
    if(form && !form.querySelector('.guided-suggestions-loading')){
      const cue=el('p',text,'guided-suggestions-loading');
      cue.setAttribute('aria-hidden','true');
      const open=form.querySelector('[aria-current="step"]');
      if(open)open.querySelector('summary').after(cue);else form.prepend(cue);
    }
  }
  function requestSuggestions(path,stop,operation){
    const pending={stop:stop.id};
    loadingSuggestions=pending;
    showSuggestionLoading();
    return request(path,{revision:state.revision,stop:stop.id,operation}).finally(()=>{
      if(loadingSuggestions===pending){loadingSuggestions=null;showSuggestionLoading();}
    });
  }
  function requestDraft(stop){
    drafting=stop.id;
    const separate=(state.guide.decisions['dependants/group']==='applied' && ['dependants/field','dependants/ladder'].includes(stop.id));
    if(window.blam8ConciergeHasOwnerTurn?.(stop.decision_id||stop.id,stop.page,!separate))return;
    requestSuggestions('/draft',stop,'draft').then(function(next){
      if(state?.stop?.id!==stop.id)return;
      if(next.revision<state.revision)return;
      state=next;note('');
      if(next.reply&&window.blam8ConciergeAssistantSay)window.blam8ConciergeAssistantSay(next.reply);
      if(panel)panel.load();paint();
    }).catch(function(error){note(error.message || 'Suggestions could not be loaded. Your saved answers are kept.');});
  }
  // What the owner typed or ticked survives a repaint (suggestions arrive while they type).
  var DAYS=[['mon','Monday'],['tue','Tuesday'],['wed','Wednesday'],['thu','Thursday'],['fri','Friday'],['sat','Saturday'],['sun','Sunday']];
  var WORDS={'diary.starter':{customers:'Customers ask for it',we_arrange:'We arrange it',both:'Customers ask, or we arrange it',
      from_records:'It follows a date we already keep',internal:'Just us, no customer'},
    'diary.occupies':{people:'Someone’s time',places:'A place',equipment:'Equipment',nothing:'Nothing — it’s a date or a to-do'},
    'diary.time_shape':{set_time:'A set time',window:'An arrival window',days:'Over one or more days',due_by:'Done by a date'},
    'diary.repeats':{no:'One-off',weekly:'Weekly',fortnightly:'Fortnightly',monthly:'Monthly',six_weekly:'Every six weeks',
      quarterly:'Quarterly',depends:'It depends on something'},
    'diary.agreement':{no:'No',customer:'The customer confirms',someone_else:'Someone else'}};
  var SUPPORT={ready:'Ready to set up',from_records:'Shown from your records',noted:'Noted for later',
    unavailable:'Not available on this account',undecided:'Not decided yet'};
  async function diaryAction(operation,extra){
    if(busy)return;busy=true;controlsBusy(true);
    var stopId=state.stop.id;
    var picked=(extra && extra.suggestions || []).map(function(id){return state.discovery.suggestions.find(function(s){return s.id===id;});});
    var send=function(){return request('/diary',Object.assign({revision:state.revision,stop:stopId,operation:operation},extra||{}));};
    try{
      // Suggestions save in the background; a stale revision reloads once and resends the same choice.
      try{state=await send();}catch(e){
        if(e.status!==409 || operation==='save_card' || operation==='save_requirements')throw e;
        state=await request('/state');paint();
        if(state.stop.id!==stopId)throw Error('The question changed. Review it before continuing.');
        if(picked.length){
          extra.suggestions=picked.map(function(previous){
            var match=previous && state.discovery.suggestions.find(function(s){return s.label===previous.label && JSON.stringify(s.seed)===JSON.stringify(previous.seed);});
            if(!match)throw Error('The suggestions changed. Review your choices before continuing.');
            return match.id;
          });
        }
        state=await send();
      }
      clear();paint();navigate();return true;
    }catch(e){note(e.message+' Your answers so far are kept.');}
    finally{busy=false;controlsBusy(false);}
  }
  function answerWith(value,status){return diaryAction('answer',{state:status||'answered',value:value});}
  function hoursText(value){
    if(!value||!value.working)return '';
    return DAYS.filter(function(d){return value.working[d[0]];}).map(function(d){return d[1]+' '+value.working[d[0]].join('–');}).join(', ');
  }
  function shown(question,value){
    if(value==null)return '';
    if(question==='diary.starter'){
      var summary={we_arrange:'You arrange it',both:'Customers ask, or you arrange it',
        from_records:'It follows a date you already keep',internal:'It’s for your business only'};
      if(summary[value])return summary[value];
    }
    if(question==='diary.hours')return hoursText(value);
    if(question==='diary.length' && value.unit==='depends')return value.detail;
    if(question==='diary.date_source'){var source=(state.discovery.date_sources||[]).find(function(d){return d.id===value;});return source?source.label:String(value);}
    if(Array.isArray(value))return value.map(function(v){return (WORDS[question]||{})[v]||v;}).join(', ');
    if(typeof value==='object'&&value.amount)return value.amount+' '+value.unit;
    return (WORDS[question]||{})[value]||String(value);
  }
  function unsure(secondary,extra){
    secondary.appendChild(button('Not sure',function(){answerWith(null,'unknown');}));
    secondary.appendChild(button('Decide later',function(){answerWith(null,'deferred');}));
    secondary.appendChild(button(extra||'Doesn’t apply',function(){answerWith(null,'not_applicable');}));
  }
  function prefillBox(stop){
    var prefill=state.discovery.prefill;if(!prefill)return;
    var box=el('section',null,'guided-prefill');box.setAttribute('role','status');
    var source={conversation:'what you said',suggestion:'the suggestion you chose',context:'your setup'}[prefill.source]||'your setup';
    if(prefill.value!=null){
      var prefix=prefill.change?'You gave a different answer earlier. Change it to: ':prefill.source==='conversation'?'':'From '+source+': ';
      var statement=prefix+shown(stop.question_id,prefill.value);
      box.appendChild(el('p',/[.!?]$/.test(statement)?statement:statement+'.'));
      box.appendChild(el('p','Is that right?'));
      box.appendChild(button(prefill.change?'Use the new answer':'Confirm answer',function(){diaryAction('accept_prefill');},true));
      box.appendChild(button(prefill.change?'Keep the earlier answer':'Change it',function(){diaryAction('dismiss_prefill');}));
    }else if(prefill.words){box.appendChild(el('p','From your notes: “'+prefill.words+'”'));}
    host.appendChild(box);
  }
  function currentAnswer(stop){
    var a=state.discovery.answer;if(!a)return;
    host.appendChild(el('p','Your answer — '+(a.state==='answered'?shown(stop.question_id,a.value):
      {unknown:'Not sure',deferred:'Decide later',not_applicable:'Doesn’t apply'}[a.state]),'guided-why'));
  }
  function choices(stop,actions){
    var words=WORDS[stop.question_id]||{}, list=el('div',null,'guided-choices');
    if(stop.answer_kind==='choice'){
      stop.choices.forEach(function(value){list.appendChild(button(words[value]||value,function(){answerWith(value);}));});
    }else if(stop.answer_kind==='multi'){
      var boxes=stop.choices.map(function(value){var label=el('label'),box=el('input');box.type='checkbox';box.value=value;
        label.appendChild(box);label.appendChild(document.createTextNode(' '+(words[value]||value)));list.appendChild(label);return box;});
      actions.appendChild(button('Use answer',function(){var picked=boxes.filter(function(b){return b.checked;}).map(function(b){return b.value;});
        if(!picked.length){note('Choose at least one.');return;}answerWith(picked);},true));
    }else if(stop.answer_kind==='reference'){
      (state.discovery.date_sources||[]).forEach(function(d){list.appendChild(button(d.label,function(){answerWith(d.id);}));});
    }else{
      var field=document.getElementById('bc-input'),unit=null;
      field.placeholder=stop.answer_kind==='count' || stop.answer_kind==='length'?'Enter an amount or ask a question…':'Answer or ask a question…';
      if(stop.answer_kind==='length'){unit=el('select');unit.setAttribute('aria-label','Unit');
        ['minutes','hours','days'].forEach(function(u){var o=el('option',u);o.value=u;unit.appendChild(o);});list.appendChild(unit);}
      actions.appendChild(button('Use answer',async function(){
        var raw=field.value.trim(),value=raw;
        if(!raw){field.focus();return;}
        if(stop.answer_kind==='count'||stop.answer_kind==='length'){
          if(!/^\d+$/.test(raw)){note('Enter a whole number, or send a message to explain.');field.focus();return;}
          value=stop.answer_kind==='count'?Number(raw):{amount:Number(raw),unit:unit.value};
        }
        if(await answerWith(value))clearSubmittedText(field,raw);
      },true));
    }
    host.appendChild(list);
  }
  function weekRows(prefix,value){
    var rows=el('div',null,'guided-hours'),inputs={};
    DAYS.forEach(function(d){
      var row=el('div',null,'guided-hours-row'),label=el('label'),on=el('input'),open=el('input'),close=el('input');
      on.type='checkbox';open.type=close.type='time';open.step=close.step='900';
      var span=value&&value[d[0]];on.checked=!!span;open.value=span?span[0]:'09:00';close.value=span?span[1]:'17:00';
      open.setAttribute('aria-label',prefix+' '+d[1]+' opening');close.setAttribute('aria-label',prefix+' '+d[1]+' closing');
      label.appendChild(on);label.appendChild(document.createTextNode(' '+d[1]));
      row.appendChild(label);row.appendChild(open);row.appendChild(el('span','to'));row.appendChild(close);rows.appendChild(row);
      inputs[d[0]]=[on,open,close];
    });
    return {node:rows,read:function(){var week={};Object.keys(inputs).forEach(function(k){var i=inputs[k];if(i[0].checked)week[k]=[i[1].value,i[2].value];});return week;}};
  }
  function hours(stop,actions,secondary){
    var a=state.discovery.answer, prefill=state.discovery.prefill;
    var start=(a&&a.state==='answered'&&a.value)||(prefill&&prefill.value)||null;
    var editor=el('details');
    editor.open=!!start;
    editor.appendChild(el('summary','Set weekly hours'));
    host.appendChild(editor);
    var working=weekRows('Working',start&&start.working);editor.appendChild(el('p','When you’re working','guided-section'));editor.appendChild(working.node);
    var bank=el('label'),bankBox=el('input');bankBox.type='checkbox';bankBox.checked=!!(start&&start.bank_holidays_closed);
    bank.appendChild(bankBox);bank.appendChild(document.createTextNode(' We’re closed on bank holidays'));editor.appendChild(bank);
    var same=el('label'),sameBox=el('input');sameBox.type='checkbox';sameBox.checked=!start||start.contact_same!==false;
    same.appendChild(sameBox);same.appendChild(document.createTextNode(' People can reach us at the same times'));editor.appendChild(same);
    var contact=weekRows('Contact',start&&start.contact);contact.node.hidden=sameBox.checked;editor.appendChild(contact.node);
    sameBox.addEventListener('change',function(){contact.node.hidden=sameBox.checked;});
    editor.appendChild(button('Use these hours',function(){
      var value={working:working.read(),bank_holidays_closed:bankBox.checked,contact_same:sameBox.checked};
      if(!sameBox.checked)value.contact=contact.read();
      if(!Object.keys(value.working).length){note('Tick at least one working day, or choose We don’t keep set hours.');return;}
      answerWith(value);},true));
    actions.appendChild(button('We don’t keep set hours',function(){answerWith(null,'not_applicable');}));
    secondary.appendChild(button('Not sure',function(){answerWith(null,'unknown');}));
    secondary.appendChild(button('Decide later',function(){answerWith(null,'deferred');}));
  }
  function profile(actions,secondary){
    var p=state.discovery.profile,list=el('ul',null,'guided-diary-list');
    p.diaries.forEach(function(d){
      var item=el('li');item.appendChild(el('strong',d.label));item.appendChild(el('span',' — '+SUPPORT[d.support],'guided-badge guided-badge-'+d.support));
      item.appendChild(el('p',d.line.charAt(0).toUpperCase()+d.line.slice(1)+'.'));
      d.reasons.forEach(function(r){item.appendChild(el('p',r,'guided-why'));});
      var row=el('div',null,'guided-actions');
      row.appendChild(button('Edit',function(){diaryAction('edit',{diary:d.id});}));
      row.appendChild(button('Remove',function(){if(window.confirm('Remove '+d.label+'? Its answers are kept in the history.'))diaryAction('remove',{diary:d.id});}));
      item.appendChild(row);list.appendChild(item);
    });
    if(!p.diaries.length)list.appendChild(el('li','No diaries. That’s fine — Diary settings will be skipped.'));
    host.appendChild(list);host.appendChild(el('p',p.hours,'guided-why'));
    actions.appendChild(button('That’s right',function(){diaryAction('confirm');},true));
    actions.appendChild(button('Add a diary',function(){diaryAction('add_more');}));
    secondary.appendChild(button('Decide later',function(){diaryAction('later');}));
  }
  async function startDiaryReview(label){
    var form=window.Blam8DiaryForm;
    if(!form.ready())return false;
    return diaryAction('choose',{suggestions:form.selected(),cards:true,label:label || null});
  }
  var diaryCheck=null;
  function showDiaryCheck(){
    if(diaryCheck?.stop!==state.stop.id)return;
    const message={empty:'No additional suggestions from your earlier answers.',unavailable:'Suggestions could not be loaded. You can continue with your own answers.'}[diaryCheck.outcome];
    if(!message)return;
    host.querySelector('[data-diary-check]')?.remove();
    const status=el('p',message,'guided-why');
    status.dataset.diaryCheck='';
    status.setAttribute('role','status');
    (host.querySelector('.guided-ask') || host.lastElementChild).after(status);
    messagesChanged();
  }
  function diaries(placeNext){
    var form=window.Blam8DiaryForm;
    if(!form){note('Reload the Diary page to choose your diaries.');return;}
    var offers=form.offers();
    form.renderChoices(host, diaryAction);
    var next=button('Next',()=>startDiaryReview(),true);
    next.dataset.diaryNext='';
    placeNext(next,true);
    var hint=el('p',null,'diary-selection-hint');
    hint.dataset.diarySelectionHint='';
    hint.setAttribute('role','status');
    document.getElementById('bc-form').before(hint);
    form.onSelection=function(){
      var names=form.selectedLabels();
      hint.hidden=!names.length;
      hint.textContent=names.length ? 'You’ve chosen '+new Intl.ListFormat('en-GB').format(names)+
        '. Add another diary, or choose Next to set up '+names[0]+'.' : '';
      syncNextAvailability();
    };
    form.onSelection();
    showDiaryCheck();
    if(offers.length===1){
      var ask=host.querySelector('.guided-ask');
      if(ask)ask.textContent='Would you use a '+offers[0].label+' diary?';
    }
    if(state.guide.diary&&state.guide.diary.suggestions_source!=='model'&&suggesting!==state.stop.id&&!busy){
      suggesting=state.stop.id;
      requestSuggestions('/diary/suggest',state.stop,'suggest')
        .then(function(next){if(state?.stop?.kind==='diaries' && next.revision>=state.revision){diaryCheck={stop:state.stop.id,outcome:next.diary_check};state=next;paint();}})
        // One retry on the next paint: a failure must not leave the question without suggestions for good.
        .catch(function(){diaryCheck={stop:state.stop.id,outcome:'unavailable'};showDiaryCheck();if(suggestRetried!==suggesting){suggestRetried=suggesting;suggesting=null;}});
    }
  }
  function discovery(stop,actions,secondary,placeNext){
    if(!state.discovery)return;
    if(stop.kind==='diaries')return diaries(placeNext);
    if(state.discovery.card){
      if(stop.kind==='diary_card'){
        host.querySelector('.guided-title').textContent=window.Blam8DiaryForm.cardTitle();
        const ask=host.querySelector('.guided-ask');
        if(ask)ask.textContent=window.Blam8DiaryForm.cardQuestion();
      }
      if(suggesting!==stop.id){
        suggesting=stop.id;
        requestSuggestions('/diary/suggest',stop,'suggest')
          .then(next=>{
            if(busy || state.stop.id!==stop.id || next.revision!==state.revision)return;
            diaryCheck={stop:stop.id,outcome:next.diary_check};
            if(JSON.stringify(state.discovery.card)!==JSON.stringify(next.discovery.card)){
              const input=document.activeElement;
              const typing=input?.matches('[data-diary-list] textarea,[data-diary-list] input[id],[data-diary-list] select[id]');
              const start=typing?input.selectionStart:null, end=typing?input.selectionEnd:null;
              state.discovery.card=next.discovery.card;
              paint();
              if(typing){
                const field=input.id?document.getElementById(input.id):document.querySelector('[data-diary-list] textarea');
                field?.focus({preventScroll:true});
                if(field && start!=null)field.setSelectionRange(start,end);
              }
            }else showDiaryCheck();
          })
          .catch(()=>{if(state.stop.id===stop.id){diaryCheck={stop:stop.id,outcome:'unavailable'};showDiaryCheck();}});
      }
      showDiaryCheck();
      const summary=el('section',null,'guided-prefill diary-chat-suggestions');
      summary.dataset.diarySuggestions='';
      host.appendChild(summary);
      window.Blam8DiaryForm.showSuggestions(summary);
      const last=state.discovery.card.continues_to_charges || state.discovery.card.continues_to_knowledge;
      if(last){
        const skipped=state.discovery.diaries.filter(d=>d.takes_bookings===false).map(d=>d.label);
        if(skipped.length)host.appendChild(el('p','Skipping '+new Intl.ListFormat('en-GB').format(skipped)+
          ' because '+(skipped.length===1?'this diary takes':'these diaries take')+' no customer bookings.','guided-why'));
      }
      const form=window.Blam8DiaryForm;
      const submit=()=>form.submitCard(diaryAction,note);
      const next=button('Next',submit,true);
      if(stop.kind==='diary_requirements'){
        next.dataset.requirementsNext='';
        form.onRequirementsSubmit=submit;
        form.onRequirementsChange=syncNextAvailability;
      }
      placeNext(next,true);
      return;
    }
    if(state.discovery.diaries.length){
      actions.appendChild(button('Review one diary at a time',()=>diaryAction('review_cards')));
    }
    if(stop.kind==='profile')return profile(actions,secondary);
    prefillBox(stop);currentAnswer(stop);
    if(state.discovery.prefill && state.discovery.prefill.value!=null)return;
    if(stop.kind==='hours')return hours(stop,actions,secondary);
    choices(stop,actions);unsure(secondary);
  }
  function matches(card,line){
    if(!active() || !state.stop)return false;
    const review=state.field_picker?.review;
    if(review)return review.card_id===card.id && review.ids.includes(line.id);
    if(['decision','explanation'].indexOf(state.stop.kind)===-1)return false;
    var identity=card.page+'/'+(line.name==='setting'?line.fields.key:line.name);
    return (state.stop.catalogue||[]).indexOf(identity)!==-1;
  }
  function selection(card){return card.lines.filter(function(line){return matches(card,line)&&(line.status==='proposed'||line.status==='held');}).map(function(l){return l.id;});}
  function editor(){return document.querySelector('[data-guided-editor="'+CSS.escape(state.stop.page||'')+'"]');}
  function target(){
    var stop=state.stop;
    if(state.field_picker)return document.getElementById('field-picker');
    if(window.Blam8DiaryForm){
      var row=window.Blam8DiaryForm.target(stop);
      if(row)return row;
    }
    if(stop.substep==='records.progress'){
      const picker=document.getElementById('progress-picker');
      if(picker && !picker.hidden)return picker;
      if(stop.page==='dependants')return document.getElementById('progress');
      if(stop.id==='relevance.records.progress' || (stop.decision_id || stop.id)==='crm_settings/stage'){
        const stages=document.querySelector('[data-pending-stages]');
        if(stages)return stages.closest('[data-guided-editor]');
      }
    }
    if(stop.entity)return document.querySelector('[data-record-entity="'+CSS.escape(stop.entity)+'"]');
    var specific=document.querySelector('[data-guided-decision="'+CSS.escape(stop.focus_catalogue||stop.decision_id||stop.id)+'"]');
    if(specific)return specific;
    if(stop.page==='dependants'&&!document.querySelector('#dep-form .dep-group'))return document.getElementById('add-group')||editor();
    if(stop.anchor==='orientation.diary')return document.querySelector('[data-tour-diary]');
    if(stop.anchor==='orientation.money')return document.querySelector('[data-tour="sheet"]');
    if(stop.anchor&&stop.anchor.indexOf('setting.')===0){var key=stop.anchor.slice(8);
      var name=key==='stay_mode'?'booking_mode':key;return document.querySelector('main [name="'+CSS.escape(name)+'"]')||editor();}
    return editor();
  }
  function reveal(t){
    var p=t;while(p){if(p.tagName==='DETAILS')p.open=true;p=p.parentElement;}
    if(highlight&&highlight!==t)highlight.classList.remove('guided-target');highlight=t;t.classList.add('guided-target');
  }
  var failedAssociation=null;
  function recordReviewChanged(card,version){
    const pending=state && state.pending;
    if(!pending || pending.card_id!==card.id || pending.settings_version!==version ||
       (state.stop.decision_id || state.stop.id)!=='dependants/group')return false;
    const ids=selection(card);
    return failedAssociation!==state.revision && ids.length>0 && (pending.revision!==card.revision || ids.some(id=>!pending.ids.includes(id)));
  }
  function outdated(card, version){
    var pending=state && state.pending;
    return !!(pending && pending.card_id===card.id && (pending.revision!==card.revision || failedAssociation===state.revision ||
      (version && pending.settings_version!==version)));
  }
  function project(data){
    if(!active()||state.stop.href.split('#')[0]!==location.pathname)return;
    showFieldAcceptance(data);
    syncNextAvailability();
    clear();var t=target();if(t)reveal(t);else if(state.stop.anchor)note('This control is unavailable here. Use its owning page or defer this decision; it remains unresolved.');
    if((state.knowledge_conflicts||[]).length){note('Knowledge changed. Resolve the earlier answer before accepting or displaying it as a current proposal.');return;}
    var newCard=(data.cards||[]).find(function(card){return selection(card).length&&(!state.pending||card.id!==state.pending.card_id);});
    if(newCard){
      var key=newCard.id+':'+state.stop.id;
      if(!associating[key]&&!busy){associating[key]=true;
        request('/action',{revision:state.revision,stop:state.stop.id,operation:'associate'}).then(function(next){state=next;paint();})
          .catch(function(e){note(e.message);});}
      return;
    }
    if(['applied','cancelled','partial'].indexOf(state.guide.decisions[state.stop.decision_id||state.stop.id])!==-1)return;
    if(state.pending){var v=data.views[state.pending.page],c=(data.cards||[]).find(function(c){return c.id===state.pending.card_id;});
      var snapshot=v && (v.settings_version || (v.all && v.all.settings_version));
      if(c && recordReviewChanged(c,snapshot)){
        const key='records:'+c.id+':'+c.revision+':'+state.revision;
        if(!associating[key]){
          associating[key]=true;
          request('/action',{revision:state.revision,stop:state.stop.id,operation:'associate'})
            .then(function(next){if(next.revision>=state.revision){state=next;paint();if(panel)panel.paint();}})
            .catch(function(e){failedAssociation=state.revision;if(panel)panel.paint();note(e.message);});
        }
        return;
      }
      if(c&&outdated(c,snapshot)){
        note('The card or saved settings changed. Your suggestion is kept; review the current difference before accepting.');
        return;
      }
    }
    if(!previews)return;
    var projected=0, pending=0, why=null;
    (data.cards||[]).forEach(function(card){card.lines.forEach(function(line){
      if(!matches(card,line)||['proposed','held'].indexOf(line.status)===-1)return;
      pending++;
      var bind=card.id+':'+state.stop.id;
      if(!state.pending&&!associating[bind]&&!busy){associating[bind]=true;
        request('/action',{revision:state.revision,stop:state.stop.id,operation:'associate'}).then(function(next){state=next;paint();})
          .catch(function(e){note(e.message);});}
      if(line.name!=='setting')return;
      var key=line.fields.key, name=key==='stay_mode'?'booking_mode':key;
      var controls=document.querySelectorAll('main [name="'+CSS.escape(name)+'"]');
      var control=Array.from(controls).find(function(e){return e.type!=='hidden';});
      var row=document.querySelector('[data-line-id="'+CSS.escape(line.id)+'"]');
      var edit=function(){if(row){var buttons=Array.from(row.querySelectorAll('button'));var b=buttons.find(function(b){return b.textContent==='Edit';});if(b)b.click();}};
      var value=key==='stay_mode'?(line.fields.value?'stay':'appointment'):line.fields.value;
      if(control&&previews.projectNamed(controls,value,{id:line.id,field:'value',edit:edit,change:function(value,raw){
        if(key==='stay_mode')return;
        note('Checking your edit. It is not saved to settings.');
        panel.guidedDraft={control:control,raw:raw};
        panel.mutate(card,'/changes',{revision:card.revision,changes:[{op:'set',id:line.id,fields:{value:value},
          sources:{value:{kind:'owner_said',reference:'Owner edited the proposed control'}}}]});
      }})){projected++;reveal(control);
        if(!why)why=((line.reasons&&line.reasons.lines)||[]).filter(function(r){return r.text.indexOf('Suggested: ')===0;})[0];}
    });});
    if(pending&&!projected)note('Review the suggested changes, then choose Accept to save them.');
    else if(projected)note('Proposed — not saved.'+(why?' '+why.text.replace('Suggested: ','Suggested because: '):''));
    if(state.stop.kind==='explanation'&&t)reveal(t);
  }
  function fit(){
    if(!active())return;
    var vp=window.visualViewport, height=vp?vp.height:innerHeight;
    document.documentElement.style.setProperty('--guided-viewport',height+'px');
    var inset=vp?Math.max(0,innerHeight-vp.height-vp.offsetTop):0;
    document.documentElement.style.setProperty('--guided-keyboard-inset',inset+'px');
    document.body.classList.toggle('guided-keyboard',inset>100);
    var p=document.getElementById('bc-panel');if(p)document.documentElement.style.setProperty('--guided-panel',p.getBoundingClientRect().height+'px');
    var main=document.querySelector('main');if(main){main.style.maxHeight=!diaryCollapsed&&innerWidth<=767&&p?
      Math.max(0,p.getBoundingClientRect().top-main.getBoundingClientRect().top-12)+'px':'';}
    if(followingQuestion)scrollToQuestion();else fitQuestionSpace();
  }
  function startGuide(){
    if(!state){location.reload();return;}
    return action(state.guide&&state.guide.intro_ack?'resume':'start');
  }
  // A dragged assistant height is kept as a share of the viewport for the
  // session, so the next guide page opens at the size the owner chose.
  var SHEET_KEY='blam8-guided-sheet';
  function sheet(height){
    var ratio=null;
    try{if(height===undefined)ratio=parseFloat(sessionStorage.getItem(SHEET_KEY))||null;
      else if(height===null)sessionStorage.removeItem(SHEET_KEY);
      else{var vp=window.visualViewport;ratio=height/(vp?vp.height:innerHeight);sessionStorage.setItem(SHEET_KEY,String(ratio));}}catch(_){}
    if(ratio)document.documentElement.style.setProperty('--guided-sheet-height','calc(var(--guided-viewport,100dvh) * '+ratio+')');
    else document.documentElement.style.removeProperty('--guided-sheet-height');
    fit();
  }
  sheet();
  var api=window.Blam8GuidedSetup={ready:null,start:startGuide,sheet:sheet,active:active,exists:function(){return !!(state&&state.guide);},
    diaryPanel:function(open){
      diaryCollapsed=!open;
      if(open && moneyPage())document.querySelectorAll('.guided-question [data-money-fields] input').forEach(input=>{
        const native=document.querySelector('[data-money-preferences] form');
        if(native)input.checked=native.querySelector('input[name="'+input.name+'"][value="'+input.value+'"]').checked;
      });
      document.body.classList.toggle('guided-running',active() && open);
      fit();
    },
    currentStop:function(){
      if(active() && state.stop)return state.stop.id;
      return document.querySelector('[data-guided-intro]') ? 'intro' : '';
    },messagesChanged:messagesChanged,scrollToQuestion:scrollToQuestion,scrollToReply:scrollToReply,followCurrentStop:navigate,pause:function(){return action('pause');},
    attach:function(cards,open,recordSelection){panel=cards;opener=open;Promise.all([api.ready,
      window.Blam8DeviceSync?window.Blam8DeviceSync.ready:Promise.resolve()]).then(function(){
      readyForDraft=true;
      if(window.Blam8DiaryForm && state?.guide?.status==='paused' && state.stop?.substep?.startsWith('diary.')){
        return action('resume');
      }
      const selection=state?.guide?.money_selection;
      if(selection && selection.next_stop===state.stop.id && state.stop.href.split('#')[0]===location.pathname){
        recordSelection(selection);
      }
      paint();cards.paint();resumeLocation();
      if(state){
        document.documentElement.removeAttribute('data-guide-boot');
        document.querySelector('[data-guide-loading]')?.removeAttribute('data-guide-loading');
      }
    });},
    selection:selection,matches:matches,project:project,outdated:outdated,recordReviewChanged:recordReviewChanged,
    reviewDifference:function(){return action('refresh_preview');},
    beforeApply:function(){if((state.knowledge_conflicts||[]).length){note('Resolve the changed Knowledge answer before accepting.');return false;}return confirmDiscard('Accepting this suggestion');},
    changed:async function(accepted){try{await refresh(accepted);}catch(e){clear();note(e.message);}},
    turn:async function(question,history){
      if(busy)throw Error('Wait for the current guide action.');
      var form=window.Blam8DiaryForm;
      if(form && state.stop.kind==='diaries' && form.naming()){
        var saved=await diaryAction('add_names',{labels:question.split(/[,\n]/).map(function(s){return s.trim();}).filter(Boolean)});
        if(!saved){var input=document.getElementById('bc-input');if(!input.value){input.value=question;input.dispatchEvent(new Event('input',{bubbles:true}));}
          throw Error(status.textContent || 'Your diary name could not be saved.');}
        form.cancelNaming();paint();
        return {reply:'Added to Your diaries.'};
      }
      if(form && state.stop.kind==='diaries'){
        var review=form.reviewRequest(question);
        if(review){
          if(!form.ready())return {reply:'Choose or name a diary first so I can open its settings.'};
          if(!await startDiaryReview(review.label))throw Error(status.textContent || 'Review your diary list and try again.');
          return {reply:'The settings for '+state.stop.title+' are open.'};
        }
      }
      var sections=form?form.sectionNames():[];
      if(form)form.rememberRequest(question);
      busy=true;
      try{var result=await request('/turn',{revision:state.revision,stop:state.stop.id,question:question,path:location.pathname,diary_sections:sections,
        diary_suggestions:form && state.stop.kind==='diaries' ? form.selected() : [],
        history:history.slice(-12).map(function(t){return {role:t.role,content:String(t.content||'').slice(0,4000)};})});
        state=result;paint();
        if(form){
          form.rememberRequest(question);
          form.suggestSections(result.diary_sections || []);
          form.refreshLinks(host);
        }
        return result;
      }finally{busy=false;controlsBusy(false);}
    }};
  api.ready=(async function(){try{await refresh();}catch(_){state=null;note('The guide could not be loaded. Reload to try again; your saved setup is kept.');}
    if(!state){
      const loading=document.querySelector('[data-guide-loading-note]');
      if(loading)loading.textContent='Setup could not be loaded. Reload to try again. Your saved setup is kept.';
    }
    document.querySelectorAll('[data-guided-start]').forEach(function(b){b.disabled=false;b.addEventListener('click',startGuide);});return state;})();
  window.addEventListener('guided:submit-blocked',function(){note('These are proposed values. Use Accept in the card to save them, or Leave to restore the page.');});
  window.addEventListener('guided:projection-conflict',function(){note('Your restored edits differ from this preview. They are kept; reload the card and review before applying it.');});
  window.addEventListener('resize',fit);if(window.visualViewport)window.visualViewport.addEventListener('resize',fit);
  setInterval(async function(){
    if(!state||!state.guide||document.hidden||busy||panel&&(panel.busy||panel.editing)||
      window.Blam8ProgressPicker?.isSaving()||
      document.activeElement&&/^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement.tagName))return;
    try{var next=await request('/state');
      // A native save can start after this poll. Its response/navigation owns
      // the next question; do not start its suggestions from this old page.
      if(window.Blam8ProgressPicker?.isSaving())return;
      if(next.revision>state.revision||JSON.stringify(next.knowledge_conflicts)!==JSON.stringify(state.knowledge_conflicts)){state=next;clear();paint();if(panel)panel.load();resumeLocation();}}catch(_){}
  },2500);
})();
