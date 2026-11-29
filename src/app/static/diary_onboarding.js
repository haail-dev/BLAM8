/* The compact guide and full editor share the native scheduling forms and save routes. */
(function () {
  'use strict';
  const guide = document.querySelector('[data-diary-guide]');
  if (!guide) return;
  const native = document.getElementById('diary-native-settings');
  const list = guide.querySelector('[data-diary-list]');
  const toggle = guide.querySelector('[data-diary-toggle]');
  const heading = document.querySelector('[data-onboarding-heading]');
  const originalHeading = heading && heading.textContent;
  const picked = new Set();
  let state, stopId, addingName = false, expanded = false, manualRow = null;
  let suggested = [];
  const settings = new Map();
  const edits = new Map();
  let words = {};
  const timePanel = guide.querySelector('[data-diary-time]');
  const requirements = guide.querySelector('[data-diary-requirements]');
  const timeEditor = guide.querySelector('[data-time-editor]');
  const schedule = native.querySelector('#scheduling');
  const scheduleHome = document.createComment('Scheduling form');
  if (schedule) schedule.before(scheduleHome);
  const timeRows = new Set(['Working days', 'Opening hours', 'Blackout dates', 'Hours by day',
    'Notice, holds & capacity', 'Appointments', 'Resource types', 'Party size']);

  function element(tag, text, cls) {
    const node = document.createElement(tag);
    if (text) node.textContent = text;
    if (cls) node.className = cls;
    return node;
  }
  function control(label, click) {
    const b = element('button', label, 'diary-guide-action');
    b.type = 'button';
    b.addEventListener('click', click);
    return b;
  }
  function rowCaption(row) {
    const summary = row.querySelector(':scope > summary');
    return summary && (summary.firstElementChild || summary).textContent.trim();
  }
  // Read the controls actually rendered for this account, including module-specific rows.
  native.querySelectorAll('details').forEach(row => {
    if (row.parentElement.closest('details.group\\/row')) return;
    const label = rowCaption(row);
    if (!label || row.id === 'scheduling' || row.querySelector('section details') ||
        (!row.classList.contains('group/row') && !row.closest('#booking-mode'))) return;
    const title = row.hasAttribute('data-booking-setting') ? 'Booking availability · '+label : label;
    settings.set(title, row);
    if (row.hasAttribute('data-booking-setting') || timeRows.has(label)) row.dataset.timeRow = '';
  });
  function identity(item) { return JSON.stringify([item.label,item.seed || {}]); }
  function offers() {
    const d = state && state.discovery;
    if (!d) return [];
    const existing = new Set(d.diaries.map(item => item.label.toLowerCase()));
    return d.suggestions.filter(item => !existing.has(item.label.toLowerCase()));
  }
  function selected() { return offers().filter(item => picked.has(identity(item))).map(item => item.id); }
  function selectedLabels() {
    const labels = state.discovery.diaries.map(diary => diary.label);
    return labels.concat(offers().filter(offer => picked.has(identity(offer))).map(offer => offer.label));
  }
  function reviewRequest(text) {
    const normal = value => value.trim().toLowerCase().replace(/[’‘]/g,"'").replace(/\s+/g,' ');
    const command = normal(text).replace(/[.!]+$/, '').replace(/,? please$/, '');
    if (/^(?:(?:yes|ok|okay),? )?(?:that's (?:all|it)|that is all|those are all(?: my diaries)?|no more diaries|(?:i'm|i am) done|next|let's (?:continue|move on))$/.test(command)) {
      return {label:null};
    }
    const match = command.match(/^(?:let(?:'s| us) |please )?(?:set up|start with|review|open) (.+)$/);
    if (!match) return null;
    const label = selectedLabels().find(name => [normal(name),normal(name)+' diary','the '+normal(name)+' diary'].includes(match[1]));
    return label ? {label} : null;
  }
  function ready() {
    if(!state?.discovery)return false;
    const total=state.discovery.diaries.length+selected().length;
    return total>0 && total<=state.discovery.limit;
  }
  function focusComposer() {
    const input = document.getElementById('bc-input');
    input.placeholder = addingName ? 'Enter a diary name…' : 'Answer or ask a question…';
    input.focus();
  }
  function setNaming(value) {
    addingName=value;
    renderList();
    document.querySelectorAll('[data-name-diary]').forEach(b => {
      b.textContent = addingName ? 'Cancel adding a name' : '+ Add my own';
    });
    focusComposer();
  }
  function nameControl() {
    return control(addingName ? 'Cancel adding a name' : '+ Add my own', () => {
      setNaming(!addingName);
    });
  }
  function choices(container) {
    for (const offer of offers()) {
      const label = element('label', '', 'diary-offer');
      const box = element('input'); box.type = 'checkbox'; box.dataset.diaryOffer = offer.id;
      box.checked = picked.has(identity(offer));
      box.addEventListener('change', () => {
        if(box.checked && state.discovery.diaries.length+selected().length>=state.discovery.limit){
          box.checked=false;
          const notice=document.querySelector('.guided-status');
          if(notice)notice.textContent='You can choose up to '+state.discovery.limit+' diaries.';
          return;
        }
        if (box.checked) picked.add(identity(offer)); else picked.delete(identity(offer));
        document.querySelectorAll('[data-diary-offer]').forEach(peer => {
          if (peer.dataset.diaryOffer === offer.id) peer.checked = box.checked;
        });
        if (api.onSelection) api.onSelection();
      });
      const copy = element('span');
      copy.append(element('strong', offer.label), element('small', offer.reason));
      label.append(box, copy); container.append(label);
    }
  }
  function fieldValue(field) {
    return edits.has(field.key) ? edits.get(field.key) : field.value ?? field.suggestion;
  }
  function visible(key, values) {
    const starter=values['diary.starter'], shape=values['diary.time_shape'];
    const nothing=(values['diary.occupies'] || []).includes('nothing');
    if (key==='diary.example' || key==='diary.starter') return true;
    if (starter==='from_records' || key==='diary.date_source') return starter==='from_records' && key==='diary.date_source';
    if (key==='diary.capacity') return !nothing;
    if (key==='diary.length') return shape!=='due_by';
    if (key==='diary.repeats_detail') return values['diary.repeats']==='depends';
    if (key.startsWith('diary.agreement')) return starter!=='internal' && !nothing &&
      (key==='diary.agreement' || values['diary.agreement']==='someone_else');
    return true;
  }
  function option(select,value,label) {
    const opt=element('option',label);opt.value=value;select.append(opt);
  }
  function values() {
    return Object.fromEntries(state.discovery.card.fields.map(f=>[f.key,fieldValue(f)]));
  }
  function cardTitle() {
    const diaries=state.discovery.diaries;
    const position=diaries.findIndex(d=>d.id===state.stop.diary)+1;
    return 'Setting up '+state.stop.title+' · '+position+' of '+diaries.length;
  }
  function cardQuestion() {
    const fields = state.discovery.card.fields;
    const current = values();
    const missing = fields.find(f => visible(f.key,current) && current[f.key] == null);
    if (missing) return missing.label;
    if (bookingValue(current) == null) return 'Does this diary take customer bookings?';
    return 'Review these details and choose Next when they look right.';
  }
  function bookingValue(v) {
    const explicit=edits.get('booking') ?? state.discovery.card.takes_bookings;
    if (explicit!=null) return explicit;
    if (['internal','from_records'].includes(v['diary.starter']) || v['diary.time_shape']==='due_by' ||
        v['diary.occupies']?.includes('nothing')) return false;
    return ['customers','we_arrange','both'].includes(v['diary.starter']) ? true : null;
  }
  function suggestedValue(field) {
    const value=field.suggestion;
    if(field.kind==='reference')return state.discovery.date_sources.find(s=>s.id===value)?.label || value;
    if(field.kind==='length')return value.unit==='depends' ? value.detail : value.amount+' '+value.unit;
    const label=v=>words[field.key]?.[v] || String(v);
    return Array.isArray(value) ? value.map(label).join(', ') : label(value);
  }
  function showSuggestions(box) {
    box.replaceChildren();
    const card=state.discovery.card, requirements=state.stop.kind==='diary_requirements';
    const entries=element('dl');
    const add=(label,value,source)=>{
      entries.append(element('dt',label));
      const detail=element('dd',value);
      if(source)detail.append(element('small',source));
      entries.append(detail);
    };
    if(requirements){
      const chosen=(edits.get('requirements') ?? card.requirements.join('\n')).split('\n').map(s=>s.trim().toLowerCase());
      const available=card.requirement_suggestions.filter(s=>!chosen.includes(s.toLowerCase()));
      if(available.length)add('Details you could ask for',available.join(', '));
    }else{
      const current=values();
      for(const field of card.fields){
        if(field.value!=null || field.suggestion==null || edits.has(field.key) || !visible(field.key,current))continue;
        add(field.label,suggestedValue(field),field.suggestion_source==='conversation' ? 'From your Diary answers' : 'From your setup');
      }
      if(!edits.has('services') && card.takes_bookings==null && bookingValue(current)===true){
        const selected=card.services.filter(name=>card.selected_services.includes(name));
        if(selected.length)add('Services booked here',selected.join(', '),'From your setup');
      }
    }
    box.hidden=!entries.childElementCount;
    if(box.hidden)return;
    box.append(element('strong','Suggestions for '+state.stop.title),entries,
      element('p',requirements ? 'Add the ones you need in the open diary.' : 'These are filled in on the form. Edit them there or choose Next to save.'));
  }
  function refreshSuggestions() {
    const box=document.querySelector('[data-diary-suggestions]');
    if(box && state?.discovery?.card)showSuggestions(box);
  }
  function rowsChanged() {
    const v=values(), booking=bookingValue(v);
    list.querySelectorAll('[data-card-key]').forEach(n=>{n.hidden=!visible(n.dataset.cardKey,v);});
    const select=list.querySelector('[data-card-booking]');
    if(select)select.value=booking==null?'':String(booking);
    const services=list.querySelector('[data-card-services]');
    if(services)services.hidden=booking!==true;
    refreshSuggestions();
  }
  function fieldRow(field) {
    const row=element('div','', 'diary-card-field'), label=element('label',field.label);
    row.dataset.cardKey=field.key;
    row.append(label);
    const val=fieldValue(field), id='card-'+field.key;
    label.htmlFor=id;
    if(field.suggestion!=null && field.value==null)label.append(element('small','Suggested from your setup'));
    const changed=value=>{edits.set(field.key,value);rowsChanged();};
    if (field.kind==='multi') {
      for(const key of field.choices){
        const l=element('label'), box=element('input');box.type='checkbox';box.value=key;
        box.checked=(val || []).includes(key);
        box.addEventListener('change',()=>{
          if(box.checked)row.querySelectorAll('input').forEach(b=>{if(b!==box && (key==='nothing'||b.value==='nothing'))b.checked=false;});
          const picked=[...row.querySelectorAll('input:checked')].map(b=>b.value);
          changed(picked.length?picked:null);
        });
        l.append(box,document.createTextNode(' '+(words[field.key]?.[key] || key)));row.append(l);
      }
    } else if(field.kind==='choice' || field.kind==='reference') {
      const select=element('select');select.id=id;option(select,'','Decide later');
      const options=field.kind==='reference'?state.discovery.date_sources:
        field.choices.map(k=>({id:k,label:words[field.key]?.[k] || k}));
      options.forEach(o=>option(select,o.id,o.label));
      select.value=val ?? '';select.addEventListener('change',()=>changed(select.value || null));row.append(select);
    } else if(field.kind==='length') {
      const number=element('input'), unit=element('select'), detail=element('input');
      number.type='number';number.min=1;number.max=999;number.id=id;number.value=val?.amount ?? '';
      unit.setAttribute('aria-label','Duration unit');['minutes','hours','days','depends'].forEach(k=>option(unit,k,k));
      unit.value=val?.unit || 'minutes';detail.setAttribute('aria-label','What the duration depends on');
      detail.value=val?.detail || '';
      const sync=()=>{detail.hidden=unit.value!=='depends';number.hidden=!detail.hidden;};
      const change=()=>{sync();changed(detail.hidden?(number.value?{amount:Number(number.value),unit:unit.value}:null):
        (detail.value.trim()?{unit:'depends',detail:detail.value.trim()}:null));};
      number.oninput=detail.oninput=unit.onchange=change;sync();row.append(number,unit,detail);
    } else {
      const input=element('input');input.id=id;input.value=val ?? '';
      if(field.kind==='count'){input.type='number';input.min=1;input.max=999;}else input.maxLength=200;
      input.oninput=()=>changed(input.value?(field.kind==='count'?Number(input.value):input.value):null);row.append(input);
    }
    return row;
  }
  function cardEditor(card) {
    const data=state.discovery.card;
    if(state.stop.kind==='diary_requirements'){
      const label=element('label','Details required before confirming');
      const area=element('textarea');area.rows=4;area.placeholder='One requirement per line';
      area.value=edits.get('requirements') ?? data.requirements.join('\n');
      area.oninput=()=>{edits.set('requirements',area.value);refreshSuggestions();};
      label.append(area);card.append(label);
      for(const hint of data.requirement_suggestions)card.append(control('+ '+hint,()=>{
        const lines=area.value.split(/\n/).map(s=>s.trim()).filter(Boolean);
        if(!lines.includes(hint))lines.push(hint);
        area.value=lines.join('\n');area.oninput();
      }));
      card.append(element('small','Add up to eight details. Leave empty if this diary needs none.'));
      return;
    }
    data.fields.forEach(f=>card.append(fieldRow(f)));
    const label=element('label','Does this diary take customer bookings?'), booking=element('select');
    booking.dataset.cardBooking='';option(booking,'','Choose');option(booking,'true','Yes');option(booking,'false','No');
    booking.onchange=()=>{edits.set('booking',booking.value===''?null:booking.value==='true');rowsChanged();};
    label.append(booking);card.append(label);
    if(data.services.length){
      const links=element('fieldset');links.dataset.cardServices='';
      links.append(element('legend','Services booked in this diary'));
      for(const name of data.services){
        const label=element('label'), box=element('input');box.type='checkbox';box.value=name;
        box.checked=(edits.get('services') || data.selected_services).includes(name);
        box.onchange=()=>{edits.set('services',[...links.querySelectorAll('input:checked')].map(b=>b.value));refreshSuggestions();};
        label.append(box,document.createTextNode(' '+name));links.append(label);
      }
      card.append(links);
    }
  }
  function submitCard(act, note) {
    if(state.stop.kind==='diary_requirements'){
      const raw=edits.get('requirements') ?? state.discovery.card.requirements.join('\n');
      return act('save_requirements',{labels:raw.split(/\n/).map(s=>s.trim()).filter(Boolean)});
    }
    const fields=values(), booking=bookingValue(fields);
    if(booking==null){note('Choose whether this diary takes customer bookings.');list.querySelector('[data-card-booking]').focus();return;}
    return act('save_card',{value:{fields,takes_bookings:booking,services:booking?
      (edits.get('services') || state.discovery.card.selected_services).filter(n=>state.discovery.card.services.includes(n)):[]}});
  }
  function renderList() {
    list.replaceChildren();
    if (!state) return;
    const stop = state.stop, d = state.discovery;
    if (stop.kind === 'diaries') {
      list.append(element('p','Choose what you’d like to keep on your calendar.'));
      if (offers().length) list.append(element('h3','Suggested for you'));
      choices(list);
    }
    const profile = (d && d.profile) || state.diary_summary;
    for (const diary of (profile && profile.diaries) || []) {
      const card = element('details','','diary-summary');
      card.open = diary.id === stop.diary;
      const entry=d?.diaries.find(row=>row.id===diary.id);
      if(stop.kind==='diary_requirements' && entry?.takes_bookings===false){
        const muted=element('div',diary.label,'diary-summary diary-muted');
        muted.append(element('small','No customer bookings'));list.append(muted);continue;
      }
      card.append(element('summary',diary.label));
      if(card.open && d?.card){
        card.setAttribute('aria-current','step');
        cardEditor(card);
      }
      else if(stop.kind!=='diaries'){
        card.append(element('p',diary.line));
        for(const reason of diary.reasons)card.append(element('small',reason));
      }
      list.append(card);
    }
    if(d?.card && stop.kind==='diary_card')rowsChanged();
    if (stop.kind === 'diaries') {
      const add = nameControl(); add.dataset.nameDiary = ''; list.append(add);
    }
  }
  function present(target) {
    const row = target && target.closest('details');
    const focus = manualRow || row;
    const inlineTime = state && !timePanel.hidden && !expanded && ((!manualRow && timePanel.open) || !focus || focus.hasAttribute('data-time-row'));
    if (schedule) {
      if (inlineTime && schedule.parentNode !== timeEditor) timeEditor.append(schedule);
      if (!inlineTime && schedule.previousSibling !== scheduleHome) scheduleHome.after(schedule);
    }
    guide.parentElement.querySelectorAll('.diary-focused').forEach(n => n.classList.remove('diary-focused'));
    if (focus?.hasAttribute('data-time-row') && !expanded)timePanel.hidden=false;
    native.hidden = !!state && !expanded && (!focus || timeEditor.contains(focus));
    native.toggleAttribute('data-focused', !!state && !expanded && !!focus);
    if (focus && state) {
      focus.classList.add('diary-focused');
      for (let parent=focus; parent && (native.contains(parent) || timePanel.contains(parent)); parent=parent.parentElement) {
        if (parent.tagName==='DETAILS') parent.open=true;
      }
    }
    toggle.textContent = expanded ? 'Back to guided settings' : 'All Diary settings';
    toggle.setAttribute('aria-expanded',String(expanded));
  }
  function currentTarget(stop) {
    if (!stop || stop.page !== 'diary_settings') return null;
    const key=(stop.focus_catalogue || stop.decision_id || stop.id).split('/').pop();
    const root = guide.parentElement;
    const specific = root.querySelector('[data-guided-decision="'+CSS.escape('diary_settings/'+key)+'"]');
    if (specific) return specific;
    const names={stay_mode:'booking_mode', resource:'resource_name', service:'service_name'};
    return root.querySelector('[name="'+CSS.escape(names[key] || key)+'"]');
  }
  function render(next, target, labels) {
    words=labels || {};
    state = next && (next.stop.substep || '').startsWith('diary.') ? next : null;
    const id=state && state.stop.id;
    const arriving = !stopId;
    const changed = id !== stopId;
    if (changed) {
      edits.clear();picked.clear(); addingName=false; manualRow=null; expanded=false; stopId=id;
      suggested=[];
    }
    guide.hidden = !state;
    const compact=!!state && (state.stop.kind==='diaries' || !!state.discovery?.card);
    timePanel.hidden=requirements.hidden=compact;
    if (heading) heading.textContent=state?.stop.kind==='diary_card' ? cardTitle() :
      state && state.discovery ? 'Your diaries' : originalHeading;
    if (state && changed) {
      timePanel.open = state.stop.substep === 'diary.time' || (arriving &&
        (location.hash === '#time-availability' || new URLSearchParams(location.search).get('sched') === 'saved'));
      requirements.open = state.stop.substep === 'diary.conditions' || (arriving && location.hash === '#booking-requirements');
    }
    present(state && target && (native.contains(target) || timeEditor.contains(target)) ? target : null);
    if (!state) return;
    const section=state.section;
    guide.querySelector('[data-diary-section]').textContent=section ? 'Diary · Section '+section.number+' of '+section.total : 'Diary';
    renderList();
    if (changed && state.stop.kind==='diary_card') {
      const summary=list.querySelector('[aria-current="step"] > summary');
      if (summary) requestAnimationFrame(()=>summary.scrollIntoView({block:'nearest'}));
    }
    const profile=state.discovery?.profile || state.diary_summary;
    const hours=profile && ['answered','not_applicable'].includes(profile.hours_state) ? profile.hours : 'Review working days, hours and what each booking reserves.';
    guide.querySelector('[data-diary-hours]').textContent=hours;
    renderLinks(guide.querySelector('[data-diary-links]'),true);
  }
  timePanel.addEventListener('toggle', () => {
    if (timePanel.open && state && schedule && !timeEditor.contains(schedule)) {
      expanded=false;manualRow=null;present(null);
    }
  });
  toggle.addEventListener('click', () => {
    expanded=!expanded; manualRow=null;
    if(state && (state.stop.kind==='diaries' || state.discovery?.card))timePanel.hidden=requirements.hidden=!expanded;
    if (expanded) timePanel.open=false;
    present(expanded ? null : currentTarget(state.stop));
    renderLinks(guide.querySelector('[data-diary-links]'),true);
  });
  guide.querySelectorAll('[data-diary-discuss]').forEach(button => {
    button.addEventListener('click', () => {
      if (addingName) setNaming(false);
      const input = document.getElementById('bc-input');
      if (input.value.trim()) { window.blam8ConciergeAsk(''); input.focus(); return; }
      window.blam8ConciergeAsk('Talk me through '+button.dataset.diaryDiscuss+' for my diaries.');
    });
  });
  function openRow(name) {
    if (name==='Booking requirements' || name==='Time and availability') {
      const section = name==='Booking requirements' ? requirements : timePanel;
      expanded=false;manualRow=null;section.hidden=false;present(null);section.open=true;
      section.querySelector('summary').focus();return;
    }
    const row=settings.get(name);
    if(!row)return;
    manualRow=row;expanded=false;present(null);
    row.querySelector('summary').focus();
    row.scrollIntoView({block:'nearest'});
  }
  const aliases = {
    'Party size': /\b(guests?|party size|covers|headcount)\b/i,
    'Resource types': /\b(resources?|studios?|rooms?|equipment)\b/i,
    'Opening hours': /\b(opening hours|open hours|booking time|slots?)\b/i,
    'Hours by day': /\b(mondays?|tuesdays?|wednesdays?|thursdays?|fridays?|saturdays?|sundays?)\b/i,
    'Notice, holds & capacity': /\b(capacity|notice|horizon|holds?)\b/i,
    'Booking requirements': /\b(documents?|booking requirements|customer answers)\b/i
  };
  function sectionNames() {return state ? [...settings.keys(),'Booking requirements','Time and availability'] : [];}
  function rememberRequest(text) {
    suggested=sectionNames().filter(name=>text.toLowerCase().includes(name.toLowerCase()) || aliases[name]?.test(text));
  }
  function refreshLinks(host) {
    host.querySelector('.diary-setting-links')?.remove();
    renderLinks(host);
    renderLinks(guide.querySelector('[data-diary-links]'),true);
  }
  function renderLinks(container, replace) {
    if(replace)container.replaceChildren();
    if(!state || !suggested.length)return;
    const links=element('div','','diary-setting-links');
    for(const name of suggested)links.append(control(name,()=>openRow(name)));
    container.append(links);
  }
  const api = window.Blam8DiaryForm = {
    active:()=>!!state, render, ready, submitCard, showSuggestions, offers, selected, selectedLabels, reviewRequest, cardTitle, cardQuestion, target:currentTarget, sectionNames, rememberRequest, renderLinks, refreshLinks,
    suggestSections(names){suggested=[...new Set([...suggested,...names.filter(n=>sectionNames().includes(n))])];},
    naming:()=>addingName, cancelNaming(){setNaming(false);},
    renderChoices(host, act){
      choices(host);
      for(const diary of state.discovery.diaries)host.append(control('Remove '+diary.label,()=>act('remove',{diary:diary.id})));
      for(const item of state.discovery.proposed_labels || [])host.append(control('Add “'+item.label+'”',()=>act('accept_label',{label:item.label})));
      const add=nameControl();add.dataset.nameDiary='';host.append(add);
      if(addingName)document.getElementById('bc-input').placeholder='Enter a diary name…';
    }
  };
})();
