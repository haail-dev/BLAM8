/* Shared draft for section two. Each field belongs to exactly one record. */
(function () {
  'use strict';
  const root = document.getElementById('field-picker');
  if (!root) return;
  const form = root.querySelector('[data-field-cards]');
  const names = { contact: 'Customer', company: 'Company', deal: 'Deal' };
  let state, revision, snapshot, request, lastKey, pending, busy = false, opened = false;
  let records = [], message = '', chat;
  const norm = label => label.trim().toLowerCase();
  const selected = () => records.flatMap(record => record.rows.filter(row => row.checked));
  const element = (tag, text) => {
    const node = document.createElement(tag);
    if (text) node.textContent = text;
    return node;
  };
  const views = () => [form, chat].filter(view => view && view.isConnected);

  function sync() {
    if (!state) return;
    const chosen = selected();
    const ready = chosen.every(row => row.label.trim()) &&
      (chosen.length > 0 || records.some(record => record.saved.length));
    const next = document.querySelector('#bc-form [data-field-picker-next]');
    for (const button of [root.querySelector('[data-field-choice="needed"]'), next]) {
      if (button) {
        button.disabled = busy || !!state.review || !ready;
        button.setAttribute('aria-disabled', String(button.disabled));
      }
    }
    root.querySelectorAll('[data-field-choice]').forEach(button => {
      button.hidden = !!state.review && button.dataset.fieldChoice !== 'deferred';
    });
    for (const view of views()) {
      for (const node of view.querySelectorAll('[data-row]')) {
        const choice = node.choice;
        if (node.type === 'checkbox') {
          node.checked = choice.checked;
          node.disabled = busy;
          node.setAttribute('aria-label', 'Keep ' + (choice.label || 'custom field'));
        } else if (node.value !== choice.label) node.value = choice.label;
      }
      const status=view.querySelector('[role="status"]');
      const text=message || (pending?'Loading field suggestions…':'');
      if(status.textContent!==text)status.textContent=text;
      status.hidden=!text;
    }
  }

  function fieldRow(choice, record) {
    const line = element('div');
    line.className = 'field-option';
    const label = element('label');
    const checkbox = element('input');
    checkbox.type = 'checkbox';
    checkbox.dataset.row = '';
    checkbox.choice = choice;
    checkbox.addEventListener('change', () => {
      choice.checked = checkbox.checked;
      message = '';
      if (!choice.checked && choice.custom && !choice.label.trim()) {
        const currentView = checkbox.closest('.field-picker-view');
        record.rows.splice(record.rows.indexOf(choice), 1);
        redraw();
        currentView.querySelector('[data-scope="' + record.scope + '"] [data-add-field]').focus();
      } else sync();
    });
    label.append(checkbox);
    line.append(label);
    if (choice.custom) {
      const input = element('input');
      input.type = 'text';
      input.placeholder = 'Field name';
      input.setAttribute('aria-label', record.label + ' field name');
      input.maxLength = 60;
      input.dataset.row = '';
      input.choice = choice;
      input.addEventListener('input', () => { choice.label = input.value; message = ''; sync(); });
      line.append(input);
    } else {
      label.append(' ' + choice.label);
      if (choice.origin === 'common') line.append(element('small', 'Common option'));
    }
    return line;
  }

  function renderCard(view, record) {
    const isGroup = record.scope === 'related';
    const card = element('section');
    card.dataset.scope = record.scope;
    card.className = 'record-options record-options-card';
    card.append(element('h3', record.label + ' details'));
    if (view === form && ['contact', 'related'].includes(record.scope)) {
      card.append(element('p', isGroup ? 'Which details would you like to keep for each record?' :
        'Which details should BLAM8 keep when a customer shares them?'));
    }
    if (record.saved.length) card.append(element('p', 'Already saved: ' + record.saved.join(', ')));
    if(state.review){
      card.append(element('p', 'Proposed fields are ready to review in the assistant. Edit, Accept or Leave each change, or decide later.'));
      return card;
    }
    for (const row of record.rows) card.append(fieldRow(row, record));
    const add = element('button', '+ Add my own field');
    add.type = 'button';
    add.dataset.addField = '';
    add.addEventListener('click', () => {
      record.rows.push({label: '', checked: true, custom: true});
      redraw();
      const inputs = view.querySelectorAll('[data-scope="' + record.scope + '"] input[type=text]');
      inputs[inputs.length - 1].focus();
    });
    card.append(add);
    return card;
  }

  function render(view) {
    view.classList.add('field-picker-view');
    view.replaceChildren();
    const status = element('p');
    status.setAttribute('role', 'status');
    view.append(status);
    const other = element('details');
    const summary = element('summary', 'Other record fields');
    summary.append(element('small', 'Companies and deals'));
    other.append(summary);
    other.open = opened;
    other.addEventListener('toggle', () => {
      if (!other.isConnected || opened === other.open) return;
      opened = other.open;
      for (const target of views()) target.querySelector('details').open = opened;
    });
    for (const record of records) {
      const parent = ['deal', 'company'].includes(record.scope) ? other : view;
      parent.append(renderCard(view, record));
    }
    if(!state.review)view.append(other);
  }

  function redraw() { views().forEach(render); sync(); }

  function addOptions(options) {
    for (const record of records) {
      const seen = new Set([...record.saved, ...record.rows.map(row => row.label)].map(norm));
      for (const item of options[record.scope] || []) {
        if (seen.has(norm(item.label))) continue;
        seen.add(norm(item.label));
        const row = {...item, checked: false};
        record.rows.push(row);
        for (const view of views()) {
          view.querySelector('[data-scope="' + record.scope + '"] [data-add-field]').before(fieldRow(row, record));
        }
      }
    }
    sync();
  }

  function show(layout, currentRevision, send) {
    state = layout;
    root.hidden = !layout;
    if (!layout) { lastKey = null; pending = null; return; }
    request = send;
    revision = currentRevision;
    const key = JSON.stringify([layout.group, layout.version, layout.number, layout.review]);
    if (key === lastKey) return;
    lastKey = key;
    const saved = document.querySelector('#native-record-fields [name=settings_snapshot]');
    snapshot = saved.value;
    const definitions = JSON.parse(snapshot).definitions;
    records = Object.entries(names).map(([scope, label]) => ({scope, label, rows: [],
      saved: definitions.filter(field => field.entity === scope).map(field => field.label)}));
    if (layout.group) records.unshift({scope: 'related', label: layout.label, saved: layout.saved, rows: []});
    root.querySelector('[data-field-intro]').textContent = layout.group ?
      'You chose ' + layout.label + ' in section 1.' + (layout.total > 1 ? ' Record ' + layout.number + ' of ' + layout.total + '.' : '') :
      'Choose what to keep on each customer record.';
    message = '';
    opened = false;
    if(layout.review){
      pending = null;
      records = records.filter(record => record.scope === 'related');
      redraw();
      return;
    }
    const ticket = {};
    pending = ticket;
    redraw();
    send('/field-options', {revision, group: layout.group, version: layout.version}).then(result => {
      if (pending !== ticket) return;
      pending = null;
      if(!busy)message = '';
      addOptions(result.options);
    }).catch(() => {
      if (pending !== ticket) return;
      pending = null;
      if(!busy)message = 'Suggestions are unavailable. You can still add your own fields.';
      sync();
    });
  }

  async function submit(choice) {
    if (busy || !state || (state.review && choice !== 'deferred')) return;
    const fields = {};
    if (choice === 'needed') {
      if (root.querySelector('[data-field-choice="needed"]').disabled) return;
      for (const record of records) {
        fields[record.scope] = record.rows.filter(row => row.checked).map(row => row.label.trim());
      }
    }
    busy = true;
    message = choice === 'needed' ? 'Saving fields…' : 'Continuing…';
    sync();
    try {
      const result = await request('/record-fields', {revision, group: state.group, version: state.version,
        settings_snapshot: snapshot, fields, choice});
      location.assign(result.href);
    } catch (error) {
      busy = false;
      message = error.message;
      sync();
    }
  }

  root.querySelectorAll('[data-field-choice]').forEach(button =>
    button.addEventListener('click', () => submit(button.dataset.fieldChoice)));
  window.Blam8FieldPicker = {show, sync, submit, mount(host) {
    chat = element('div');
    host.append(chat);
    render(chat);
    sync();
  }};
})();
