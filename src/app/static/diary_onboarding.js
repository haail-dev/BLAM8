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
  let requestText = '', suggested = [];
  const settings = new Map();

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
        (!row.classList.contains('group/row') && !row.closest('#booking-mode') && !row.querySelector('#cancel-all-form'))) return;
    const title = row.hasAttribute('data-booking-setting') ? 'Booking availability · '+label : label;
    settings.set(title, row);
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
    native.querySelectorAll('.diary-focused').forEach(n => n.classList.remove('diary-focused'));
    native.hidden = !!state && !expanded && !focus;
    native.toggleAttribute('data-focused', !!state && !expanded && !!focus);
    if (focus && state) {
      focus.classList.add('diary-focused');
      for (let parent=focus; native.contains(parent); parent=parent.parentElement) {
        if (parent.tagName==='DETAILS') parent.open=true;
      }
    }
    toggle.textContent = expanded ? 'Back to guided settings' : 'All Diary settings';
    toggle.setAttribute('aria-expanded',String(expanded));
  }
  function currentTarget(stop) {
    if (!stop || stop.page !== 'diary_settings') return null;
    const key=(stop.focus_catalogue || stop.decision_id || stop.id).split('/').pop();
    const specific = native.querySelector('[data-guided-decision="'+CSS.escape('diary_settings/'+key)+'"]');
    if (specific) return specific;
    const names={stay_mode:'booking_mode', resource:'resource_name', service:'service_name'};
    return native.querySelector('[name="'+CSS.escape(names[key] || key)+'"]');
  }
  function render(next, target) {
    state = next && (next.stop.substep || '').startsWith('diary.') ? next : null;
    const id=state && state.stop.id;
    if (id !== stopId) {
      picked.clear(); addingName=false; manualRow=null; expanded=false; stopId=id;
      suggested=[]; requestText='';
    }
    guide.hidden = !state;
    if (heading) heading.textContent=state && state.discovery ? 'Your diaries' : originalHeading;
    present(state && target && native.contains(target) ? target : null);
    if (!state) return;
    const section=state.section;
    guide.querySelector('[data-diary-section]').textContent=section ? 'Diary · Section '+section.number+' of '+section.total : 'Diary';
    renderList();
    const profile=state.discovery?.profile || state.diary_summary;
    const hours=profile && ['answered','not_applicable'].includes(profile.hours_state) ? profile.hours : 'Review working days, hours and what each booking reserves.';
    guide.querySelector('[data-diary-hours]').textContent=hours;
    const timeLinks=guide.querySelector('[data-time-links]');
    timeLinks.replaceChildren();
    for(const name of ['Opening hours','Hours by day','Resource types','Notice, holds & capacity']){
      if(settings.has(name))timeLinks.append(control(name,()=>openRow(name)));
    }
    guide.querySelector('[data-diary-time]').open=state.stop.substep==='diary.time';
    guide.querySelector('[data-diary-requirements]').open=state.stop.substep==='diary.conditions';
    renderLinks(guide.querySelector('[data-diary-links]'),true);
  }
  toggle.addEventListener('click', () => {
    expanded=!expanded; manualRow=null;present(currentTarget(state.stop));
    renderLinks(guide.querySelector('[data-diary-links]'),true);
  });
  async function openRequirements() {
    if(await window.Blam8GuidedSetup.pause()) location.assign('/app/diary/intake');
  }
  guide.querySelector('[data-open-requirements]').addEventListener('click',openRequirements);
  function openRow(name) {
    if (name==='Booking requirements') {openRequirements();return;}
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
  function sectionNames() {return state ? [...settings.keys(),'Booking requirements'] : [];}
  function rememberRequest(text) {
    requestText=text;
    suggested=sectionNames().filter(name=>text.toLowerCase().includes(name.toLowerCase()) || aliases[name]?.test(text));
  }
  function refreshLinks(host) {
    host.querySelector('.diary-setting-links')?.remove();
    renderLinks(host);
    renderLinks(guide.querySelector('[data-diary-links]'),true);
  }
  function renderLinks(container, replace) {
    if(replace)container.replaceChildren();
    if(!state || (!suggested.length && !(expanded && replace)))return;
    const links=element('div','','diary-setting-links');
    for(const name of suggested)links.append(control(name,()=>openRow(name)));
    if(requestText || (expanded && replace))links.append(control('Discuss in full settings',async ()=>{
      const message=requestText || 'Help me with these Diary settings.';
      if(await window.Blam8GuidedSetup.pause())window.blam8ConciergeAsk(message);
    }));
    container.append(links);
  }
  const api = window.Blam8DiaryForm = {
    render, ready, offers, selected, target:currentTarget, sectionNames, rememberRequest, renderLinks, refreshLinks,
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
