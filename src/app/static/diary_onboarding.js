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
      card.append(element('summary',diary.label),element('p',diary.line));
      for (const reason of diary.reasons) card.append(element('small',reason));
      list.append(card);
    }
    if (stop.kind === 'diaries') {
      const add = nameControl(); add.dataset.nameDiary = ''; list.append(add);
    }
  }
  function present(target) {
    const row = target && target.closest('details');
    const focus = manualRow || row;
    const inlineTime = state && !expanded && ((!manualRow && timePanel.open) || !focus || focus.hasAttribute('data-time-row'));
    if (schedule) {
      if (inlineTime && schedule.parentNode !== timeEditor) timeEditor.append(schedule);
      if (!inlineTime && schedule.previousSibling !== scheduleHome) scheduleHome.after(schedule);
    }
    guide.parentElement.querySelectorAll('.diary-focused').forEach(n => n.classList.remove('diary-focused'));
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
  function render(next, target) {
    state = next && (next.stop.substep || '').startsWith('diary.') ? next : null;
    const id=state && state.stop.id;
    const arriving = !stopId;
    const changed = id !== stopId;
    if (changed) {
      picked.clear(); addingName=false; manualRow=null; expanded=false; stopId=id;
      suggested=[];
    }
    guide.hidden = !state;
    if (heading) heading.textContent=state && state.discovery ? 'Your diaries' : originalHeading;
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
      expanded=false;manualRow=null;present(null);section.open=true;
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
    active:()=>!!state, render, ready, offers, selected, target:currentTarget, sectionNames, rememberRequest, renderLinks, refreshLinks,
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
