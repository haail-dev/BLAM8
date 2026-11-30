/* The guided form and assistant edit one draft until the owner chooses Next. */
(function () {
  'use strict';
  const root = document.getElementById('progress-picker');
  if (!root) return;
  let snapshot = JSON.parse(root.dataset.snapshot);
  const form = root.querySelector('[data-progress-view]');
  let phase, revision, send, chat, rows, days, suggestion, message, ticket, busy = false;
  const views = () => [form, chat].filter(view => view?.isConnected);
  const node = (tag, text) => {
    const element = document.createElement(tag);
    element.textContent = text || '';
    return element;
  };
  const selected = () => rows.filter(row => row.checked);
  const secondaryLabel = () => phase === 'quiet' ? 'Keep current setting' : 'Not needed';

  function sync() {
    if (!phase || phase==='review') return;
    const chosen = selected();
    const ready = phase === 'quiet' ? /^\d+$/.test(days) && Number(days) >= 1 && Number(days) <= 365 :
      (snapshot.stages.length || chosen.length) && chosen.every(row => row.label.trim());
    document.querySelectorAll('[data-progress-choice]').forEach(button => {
      button.disabled = busy || (button.dataset.progressChoice === 'needed' && !ready);
      button.setAttribute('aria-disabled', String(button.disabled));
      if (button.dataset.progressChoice === 'off') button.textContent = secondaryLabel();
    });
    for (const view of views()) {
      for (const control of view.querySelectorAll('[data-index]')) {
        const row = rows[Number(control.dataset.index)];
        if (control.type === 'checkbox') control.checked = row.checked;
        else if (control.tagName === 'SELECT') control.value = row.stage_type;
        else if (control.value !== row.label) control.value = row.label;
      }
      const input = view.querySelector('[data-days]');
      if (input && input.value !== days) input.value = days;
      const offer = view.querySelector('[data-suggest-days]');
      if (offer && suggestion) {
        offer.hidden = false;
        offer.textContent = 'Use ' + suggestion.days + ' days';
        offer.title = suggestion.reason;
      }
      view.querySelector('[role=status]').textContent = message;
    }
  }

  function stageRow(view, row) {
    const line = node('div'), label = node('label'), checkbox = node('input');
    checkbox.type = 'checkbox';
    const index = rows.indexOf(row);
    checkbox.dataset.index = index;
    checkbox.setAttribute('aria-label', 'Keep ' + (row.label || 'custom stage'));
    checkbox.onchange = () => {
      row.checked = checkbox.checked;
      if (row.custom && !row.checked && !row.label.trim()) {
        rows.splice(index, 1);
        draw();
        view.querySelector('[data-add-stage]').focus();
      } else sync();
    };
    label.append(checkbox);
    if (!row.custom) label.append(' ' + row.label);
    line.append(label);
    if (row.custom) {
      const input = node('input');
      input.type = 'text';
      input.maxLength = 60;
      input.placeholder = 'Stage name';
      input.setAttribute('aria-label', 'Stage name');
      input.dataset.index = index;
      input.oninput = () => { row.label = input.value; sync(); };
      line.append(input);
    }
    if (row.custom || row.stage_type !== 'active') {
      const type = node('select');
      type.setAttribute('aria-label', 'Stage outcome');
      type.dataset.index = index;
      for (const [value, name] of Object.entries({active:'Open',won:'Closes as won',lost:'Closes as lost',dormant:'Closes as dormant'})) {
        type.add(new Option(name, value));
      }
      type.onchange = () => { row.stage_type = type.value; sync(); };
      line.append(type);
    }
    if (row.reason) line.append(node('p', row.reason));
    view.querySelector('[data-rows]').append(line);
  }

  function render(view) {
    const template = root.querySelector(phase === 'stages' ? '[data-stage-template]' : '[data-quiet-template]');
    view.replaceChildren(template.content.cloneNode(true));
    if (view === chat) {
      view.querySelector('h2').remove();
      view.querySelector('p').remove();
    }
    if (phase === 'stages') {
      const saved = view.querySelector('[data-saved]');
      saved.hidden = !snapshot.stages.length;
      saved.textContent = 'Already saved: ' + snapshot.stages.map(stage => stage.name).join(', ');
      view.querySelector('[data-suggested]').hidden = !rows.some(row => !row.custom);
      rows.forEach(row => stageRow(view, row));
      view.querySelector('[data-add-stage]').onclick = () => {
        rows.push({custom:true, label:'', stage_type:'active', checked:true});
        draw();
        const inputs = view.querySelectorAll('input[type=text]');
        inputs[inputs.length-1].focus();
      };
    } else {
      view.querySelector('[data-current-days]').textContent = snapshot.quiet_days ?
        'Saved reminder: ' + snapshot.quiet_days + ' days.' : 'Current reminder: ' + root.dataset.defaultDays + ' days.';
      const input = view.querySelector('[data-days]');
      input.oninput = () => { days = input.value; sync(); };
      view.querySelector('[data-suggest-days]').onclick = () => { days = String(suggestion.days); sync(); };
    }
    const status = node('p');
    status.setAttribute('role', 'status');
    view.append(status);
  }

  function draw() { views().forEach(render); sync(); }

  function show(value, currentRevision, request) {
    revision = currentRevision;
    send = request;
    root.hidden = !value;
    root.dataset.phase=value || '';
    root.querySelector('.field-picker-actions').hidden=value==='review';
    if (value === phase) return;
    phase = value;
    ticket = {};
    if (!phase) return;
    if (phase==='review') {
      chat=null;
      form.replaceChildren();
      return;
    }
    const current = ticket;
    days = snapshot.quiet_days == null ? '' : String(snapshot.quiet_days);
    rows = [];
    suggestion = null;
    chat = null;
    message = 'Checking your earlier answers for suggestions.';
    draw();
    send('/progress-options', {phase,revision}).then(result => {
      if (current !== ticket) return;
      message = '';
      if (phase === 'quiet') suggestion = result.options[0];
      else for (const option of result.options) {
        if (rows.some(row => row.label.trim().toLowerCase() === option.label.toLowerCase())) continue;
        const row = {...option, checked:false};
        rows.push(row);
        for (const view of views()) {
          view.querySelector('[data-suggested]').hidden = false;
          stageRow(view, row);
        }
      }
      sync();
    }).catch(() => {
      if (current !== ticket) return;
      message = phase === 'stages' ? 'You can add your own stages.' : 'Choose a follow-up interval.';
      sync();
    });
  }

  async function submit(choice) {
    if (!phase || busy || root.querySelector('[data-progress-choice="' + choice + '"]').disabled) return;
    busy = true;
    message = 'Saving your choice.';
    sync();
    try {
      const data = {phase, revision, choice, settings_snapshot:root.dataset.snapshot};
      if (choice === 'needed' && phase === 'quiet') data.days = Number(days);
      if (choice === 'needed' && phase === 'stages') data.stages = selected().map(({label,stage_type}) => ({label,stage_type}));
      const result = await send('/progress-choice', data);
      location.assign(result.href);
    } catch (error) {
      busy = false;
      message = error.message;
      sync();
    }
  }

  root.querySelectorAll('[data-progress-choice]').forEach(button => {
    button.onclick = () => submit(button.dataset.progressChoice);
  });
  async function refreshSaved(){
    // Refresh only the confirmed CRM settings and their concurrency snapshot.
    const response=await fetch(location.pathname,{cache:'no-store'});
    if(!response.ok)throw Error('Could not load the saved CRM settings.');
    const doc=new DOMParser().parseFromString(await response.text(),'text/html');
    const picker=doc.getElementById('progress-picker');
    const native=doc.getElementById('native-crm-settings');
    if(!picker || !native)throw Error('Reload to view the saved CRM settings.');
    snapshot=JSON.parse(picker.dataset.snapshot);
    root.dataset.snapshot=picker.dataset.snapshot;
    root.dataset.defaultDays=picker.dataset.defaultDays;
    document.getElementById('native-crm-settings').replaceWith(native);
    document.dispatchEvent(new Event('live:swap'));
    phase=null;
  }
  window.Blam8ProgressPicker = {show, sync, submit, secondaryLabel, refreshSaved, isSaving:()=>busy, mount(host) {
    chat = node('div');
    chat.className = 'progress-picker-view';
    host.append(chat);
    render(chat);
    sync();
  }};
})();
