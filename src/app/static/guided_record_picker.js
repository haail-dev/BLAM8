/* The form and assistant edit the same draft. Only Next submits the selected names. */
(function () {
  'use strict';
  const root = document.getElementById('record-picker');
  if (!root) return;
  const saved = JSON.parse(root.dataset.saved);
  const limit = Number(root.dataset.max);
  const formView = root.querySelector('[data-picker-body]');
  const actions = root.querySelector('[data-picker-actions]');
  const choice = document.querySelector('[data-record-type-choice]');
  const originalParent = choice.parentElement;
  const rows = [];
  let assistantView, revision, loaded = false, saving = false, message = '';
  const normal = value => value.trim().toLocaleLowerCase().replace(/[\s_]+/g, ' ');
  const selected = () => rows.filter(row => row.selected);
  const views = () => [formView, assistantView].filter(view => view && view.isConnected);

  function button(label, handler) {
    const control = document.createElement('button');
    control.type = 'button';
    control.textContent = label;
    control.addEventListener('click', handler);
    return control;
  }

  const next = button('Next', submit);
  next.className = 'rounded-lg bg-brand px-4 py-2 text-sm font-semibold text-white';
  actions.append(next);

  function sync() {
    const count = selected().length + saved.length;
    const valid = count > 0 && count <= limit && selected().every(row => row.label.trim());
    const assistantNext = document.querySelector('#bc-form [data-record-picker-next]');
    [next, assistantNext].filter(Boolean).forEach(control => {
      control.disabled = saving || !valid;
      control.setAttribute('aria-disabled', String(control.disabled));
    });
    views().forEach(view => {
      view.querySelectorAll('[data-record-index]').forEach(input => {
        const row = rows[Number(input.dataset.recordIndex)];
        if (input.type === 'checkbox') {
          input.checked = row.selected;
          input.disabled = saving || (!row.selected && count >= limit);
        } else if (input.value !== row.label) input.value = row.label;
      });
      view.querySelector('[data-add-type]').hidden = count >= limit;
      view.querySelector('[role="status"]').textContent = message;
    });
  }

  function rowControl(row, index, view) {
    const line = document.createElement('div');
    const label = document.createElement('label');
    const check = document.createElement('input');
    check.type = 'checkbox';
    check.dataset.recordIndex = index;
    check.setAttribute('aria-label', 'Keep ' + (row.label || 'custom record type'));
    check.addEventListener('change', () => {
      row.selected = check.checked;
      message = '';
      if (row.custom && !row.selected && !row.label.trim()) {
        rows.splice(index, 1);
        redraw();
        view.querySelector('[data-add-type]').focus();
      } else {
        sync();
      }
    });
    label.append(check);
    if (row.custom) {
      const input = document.createElement('input');
      input.type = 'text';
      input.maxLength = 60;
      input.dataset.recordIndex = index;
      input.setAttribute('aria-label', 'Record type name');
      input.addEventListener('input', () => { row.label = input.value; message = ''; sync(); });
      line.append(label, input);
    } else {
      label.append(document.createTextNode(' ' + row.label));
      line.append(label);
    }
    if (row.reason) {
      const reason = document.createElement('p');
      reason.textContent = row.reason;
      line.append(reason);
    }
    return line;
  }

  function render(view) {
    view.replaceChildren();
    view.classList.add('record-options', 'record-options-card');
    if (saved.length) {
      const info = document.createElement('p');
      info.textContent = 'Already saved: ' + saved.join(', ');
      view.append(info);
    }
    const caption = document.createElement('strong');
    caption.textContent = 'Suggested from your setup';
    caption.hidden = !rows.some(row => row.reason);
    view.append(caption);
    rows.forEach((row, index) => view.append(rowControl(row, index, view)));
    const add = button('Add my own record type', () => {
      const index = rows.push({label: '', selected: true, custom: true}) - 1;
      redraw();
      view.querySelector('input[type="text"][data-record-index="' + index + '"]').focus();
    });
    add.dataset.addType = '';
    const status = document.createElement('p');
    status.setAttribute('role', 'status');
    view.append(add, status);
  }

  function redraw() { views().forEach(render); sync(); }

  async function submit() {
    if (saving || next.disabled) return;
    const names = selected().map(row => row.label.trim());
    const keys = [...saved, ...names].map(normal);
    if (new Set(keys).size !== keys.length) {
      message = 'Give each selected record type a distinct name.';
      sync();
      return;
    }
    const payload = new FormData();
    ['settings_snapshot', 'csrf_token'].forEach(key => {
      payload.append(key, document.querySelector('#dep-form [name="' + key + '"]').value);
    });
    names.forEach(name => payload.append('labels', name));
    saving = true;
    message = 'Saving your record types…';
    sync();
    try {
      const response = await fetch('/app/setup/guide/record-types?revision=' + revision, {method: 'POST', body: payload});
      if (response.redirected && response.ok) { location.assign(response.url); return; }
      const body = await response.json().catch(() => ({}));
      message = typeof body.detail === 'string' ? body.detail : 'Reload to check your saved record types.';
    } catch (_) { message = 'Could not confirm the save. Reload to check your record types.'; }
    saving = false;
    sync();
  }

  window.Blam8RecordPicker = {
    show(active, currentRevision, request) {
      revision = currentRevision;
      root.hidden = !active;
      if (!active) { originalParent.append(choice); return; }
      if (choice.parentElement !== actions) actions.prepend(choice);
      if (loaded) return;
      loaded = true;
      message = saved.length < limit ? 'Checking your setup for suggestions…' : '';
      redraw();
      if (saved.length >= limit) return;
      request('/record-type-options', {revision})
        .then(result => {
          const seen = new Set([...saved, ...rows.map(row => row.label)].map(normal));
          result.options.forEach(option => {
            if (seen.has(normal(option.label))) return;
            const row = {...option, selected: false};
            const index = rows.push(row) - 1;
            seen.add(normal(row.label));
            views().forEach(view => {
              view.querySelector('strong').hidden = false;
              view.querySelector('[data-add-type]').before(rowControl(row, index, view));
            });
          });
          message = '';
          sync();
        }).catch(() => { message = 'You can add a record type in your own words.'; sync(); });
    },
    mount(host) {
      assistantView = document.createElement('div');
      assistantView.className = 'record-options';
      host.append(assistantView);
      render(assistantView);
      sync();
    },
    sync, submit
  };
})();
