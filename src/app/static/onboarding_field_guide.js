'use strict';
/* Field choices update wizard drafts. The visible form owns validation and saving. */
(() => {
  function line(parent, tag, text, classes) {
    const el = document.createElement(tag);
    el.className = classes;
    el.textContent = text;
    parent.append(el);
    return el;
  }
window.Blam8FieldGuide = function ({step, messages, composer, input, sendButton, scope, pageAction, choose}) {
  const interview = step === 'interview';
  const mailbox = step === 'mailbox';
  const providers = mailbox && document.getElementById('mailbox-providers');
  const inviteEmail = providers && document.getElementById('gmail-invite-email');
  const loginEmail = providers && document.querySelector('[data-signer-email]')?.textContent.trim();
  const form = document.getElementById(interview ? 'interview-form' : 'voice-form');
  const fields = mailbox ? {} : interview ? {
    industry: {label: 'Business type', question: 'How would you describe your type of business?'},
    business_name: {label: 'Business name', question: 'What name do your customers know you by?'},
    business_brief: {label: 'Business description', question: 'What do you offer, and who are your customers?'},
    goals: {label: 'What you want help with', question: 'What would you like BLAM8 to help with?',
      choices: ['Answer enquiries', 'Manage bookings', 'Follow up quotes']},
    website: {label: 'Website'}
  } : {
    tone: {label: 'Tone of voice', question: 'How should your replies sound?',
      choices: ['Warm and professional', 'Friendly and casual', 'Direct and concise']},
    agent_name: {label: 'Assistant name', question: 'What should the assistant call itself?',
      choices: ['The office team', 'Customer services']},
    sign_off: {label: 'Sign-off', question: 'How would you like to sign off?',
      choices: ['Kind regards', 'Best wishes', 'Thanks']},
    voice_notes: {label: 'Writing notes'}
  };
  const storageKey = 'blam8:' + step + '-review:' + scope;
  const version = interview && form
    ? JSON.stringify(Object.keys(fields).map(key => form.elements[key].defaultValue))
    : form?.elements.voice_expected.value;
  const card = document.createElement('section');
  card.className = 'guided-question';
  card.dataset.fieldGuide = '';
  messages.classList.add('field-guide-stream');
  const hint = document.createElement('p');
  hint.className = 'mb-2 text-xs text-slate-600';
  hint.setAttribute('role', 'status');
  hint.hidden = true;
  composer.prepend(hint);
  const nextButton = document.createElement('button');
  nextButton.type = 'button';
  nextButton.textContent = 'Next';
  nextButton.className = 'h-9 rounded-xl bg-brand px-3 text-sm font-semibold text-white';
  sendButton.textContent = 'Next';
  sendButton.setAttribute('aria-label', 'Next');
  sendButton.className = nextButton.className;
  sendButton.after(nextButton);
  nextButton.addEventListener('click', next);
  input.placeholder = 'Ask or answer…';
  let pending = {}, working = false, lastView = '';
  const selectedGoals = new Set();
  try {
    const saved = JSON.parse(sessionStorage.getItem(storageKey));
    if (form && saved?.version === version) {
      for (const key of Object.keys(fields)) {
        if (typeof saved.pending?.[key] === 'string') pending[key] = saved.pending[key];
      }
    }
  } catch (_) { /* Browser storage is optional. */ }
  function persist() {
    try {
      if (Object.keys(pending).length) sessionStorage.setItem(storageKey, JSON.stringify({version, pending}));
      else sessionStorage.removeItem(storageKey);
    } catch (_) { /* Keep the active review in memory. */ }
  }
  function current() {
    if (!form || form.classList.contains('hidden')) return null;
    return Object.keys(fields).find(key => fields[key].question && !form.elements[key].value.trim());
  }
  function question() {
    if (mailbox) return mailboxPrompt();
    const reviews = Object.entries(pending);
    if (reviews.length) return 'Suggestions awaiting review: ' + reviews.map(([key, value]) => fields[key].label + ': ' + value).join('; ');
    return fields[current()]?.question;
  }
  function say(message) {
    const status = document.getElementById(interview ? 'interview-guide-status' : 'voice-completion-status');
    if (status && status.textContent === hint.textContent && status.textContent) status.textContent = '';
    hint.hidden = !message;
    hint.textContent = message;
  }
  function action(parent, text, classes, handle) {
    const button = line(parent, 'button', text, classes);
    button.type = 'button';
    button.disabled = working;
    button.addEventListener('click', handle);
    return button;
  }
  function fillField(key, value) {
    if (!interview && form.classList.contains('hidden')) document.getElementById('voice-adjust')?.click();
    const field = form.elements[key];
    field.value = value;
    field.dispatchEvent(new Event('input', {bubbles:true}));
    field.dispatchEvent(new Event('change', {bubbles:true}));
  }
  function finish(key, accept) {
    const value = pending[key];
    if (accept && !value.trim()) { say('Enter a value before accepting this suggestion.'); return; }
    delete pending[key]; persist(); say('');
    if (accept) fillField(key, value);
    lastView = '';
    choose(accept ? 'Accepted ' + fields[key].label + ': ' + value : 'Left ' + fields[key].label + ' unchanged.', accept ? selection(key, value) : null);
  }
  function review(key) {
    const row = line(card, 'section', '', 'guided-prefill space-y-1');
    row.dataset.fieldSuggestion = key;
    row.setAttribute('aria-label', 'Suggested ' + fields[key].label);
    line(row, 'strong', fields[key].label, 'block text-sm text-navy');
    const value = line(row, 'p', pending[key], 'whitespace-pre-wrap break-words text-slate-700');
    const actions = line(row, 'div', '', 'flex items-center gap-3');
    action(actions, 'Edit', 'py-1 text-brand', () => {
      if (row.querySelector('textarea')) { row.querySelector('textarea').focus(); return; }
      const editor = document.createElement('textarea');
      editor.className = 'w-full rounded-lg border border-slate-300 p-2';
      editor.setAttribute('aria-label', 'Edit ' + fields[key].label);
      editor.value = pending[key];
      editor.addEventListener('input', () => { pending[key] = editor.value; persist(); });
      value.replaceWith(editor); editor.focus();
    });
    if (!form.elements[key].required) {
      action(actions, 'Leave', 'py-1 text-slate-600', () => finish(key, false));
    }
    action(actions, 'Accept', 'ml-auto py-1 text-brand', () => finish(key, true));
  }
  function containsPhrase(message, value) {
    const escaped = value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    return new RegExp('(?:^|[^\\p{L}\\p{N}_])' + escaped + '(?![\\p{L}\\p{N}_])', 'u').test(message);
  }
  function selection(key, answer) {
    const field = fields[key];
    return {step, question: field.question || field.label, choices: field.choices || [], answer};
  }
  function provider() {
    return providers && providers.querySelector('input[name="mailbox-provider"]:checked')?.value;
  }
  function mailboxPrompt() {
    if (!providers) return 'Your inbox is connected. Review the import status or continue to Voice.';
    if (!provider()) return 'Who hosts your customer inbox?';
    if (provider() === 'microsoft') return 'Choose Connect with Microsoft to approve access in Microsoft.';
    if (!inviteEmail) return providers.querySelector('a[href="/oauth/connect?provider=google"]')
      ? 'Choose Connect with Google to approve access in Google.' : 'Gmail connections are full. You can request access.';
    if (inviteEmail.form.dataset.inviteFound === 'true') return 'Your invite is ready. Choose Connect Gmail to approve access with Google.';
    return inviteEmail.value.trim() ? 'Review your invite details in the form to connect Gmail.' : 'Which email address is on your invite?';
  }
  function mailboxCard() {
    if (providers) {
      const picked = provider();
      line(card, 'h3', 'Who hosts your customer inbox?', 'guided-title');
      const actions = line(card, 'div', '', 'guided-actions');
      for (const radio of providers.querySelectorAll('[name="mailbox-provider"]')) {
        const active = radio.checked;
        const button = action(actions, radio.value === 'google' ? 'Google' : 'Microsoft',
          active ? 'field-guide-selected' : '', () => radio.click());
        button.setAttribute('aria-pressed', String(active));
      }
      if (!picked) return;
    }
    const consent = provider() === 'google' && providers.querySelector('[data-google-consent]');
    const link = provider() && providers.querySelector('[data-provider-panel="' + provider() + '"] a.mailbox-connect');
    line(card, 'p', consent && link ? consent.textContent : mailboxPrompt(), 'mt-3 text-sm');
    if (link) {
      const actions = line(card, 'div', '', 'mt-3');
      action(actions, link.textContent.trim(), 'mailbox-connect', () => link.click());
      return;
    }
    if (consent && inviteEmail?.form.dataset.inviteFound === 'true') {
      line(card, 'p', consent.textContent, 'mt-3 text-sm');
    }
    if (provider() !== 'google' || !inviteEmail) return;
    if (inviteEmail.form.dataset.inviteFound === 'true') {
      const connect = inviteEmail.form.elements.namedItem('gmail-invite-btn');
      const actions = line(card, 'div', '', 'mt-3');
      action(actions, connect.textContent.trim(), 'mailbox-connect', () => connect.click());
      return;
    }
    if (inviteEmail.value.trim() || !loginEmail) return;
    const row = line(card, 'section', '', 'guided-prefill');
    line(row, 'strong', 'Suggested email', 'block');
    line(row, 'p', loginEmail, 'break-words');
    line(row, 'p', 'From your BLAM8 login', 'text-xs text-slate-500');
    const actions = line(row, 'div', '', 'flex items-center justify-between');
    action(actions, 'Edit', 'text-brand', () => inviteEmail.focus());
    action(actions, 'Accept', 'text-brand', () => {
      inviteEmail.value = loginEmail;
      inviteEmail.dispatchEvent(new Event('input', {bubbles:true}));
    });
  }
  function goalChoices(parent) {
    const group = line(parent, 'div', '', 'guided-actions');
    group.setAttribute('role', 'group');
    group.setAttribute('aria-label', 'Select one or more goals');
    for (const goal of fields.goals.choices) {
      const button = action(group, goal, '', () => {
        if (selectedGoals.has(goal)) selectedGoals.delete(goal);
        else selectedGoals.add(goal);
        button.setAttribute('aria-pressed', String(selectedGoals.has(goal)));
        button.classList.toggle('field-guide-selected', selectedGoals.has(goal));
        confirm.disabled = !selectedGoals.size;
        say('');
      });
      button.setAttribute('aria-pressed', String(selectedGoals.has(goal)));
      button.classList.toggle('field-guide-selected', selectedGoals.has(goal));
    }
    const confirm = action(line(parent, 'div', '', 'guided-actions'), 'Use selected goals', 'guided-primary', () => {
      const answers = fields.goals.choices.filter(goal => selectedGoals.has(goal));
      const answer = answers.join(', ');
      say(''); fillField('goals', answer);
      choose(answer, {...selection('goals', answer), answers});
    });
    confirm.disabled = working || !selectedGoals.size;
  }
  function prompt(parent, key) {
    const field = fields[key];
    line(parent, 'h3', field.question, 'guided-title');
    if (key === 'goals') { goalChoices(parent); return; }
    const choices = line(parent, 'div', '', 'guided-actions');
    for (const answer of field.choices || []) {
      action(choices, answer, '', () => {
        say(''); fillField(key, answer); choose(answer, selection(key, answer));
      });
    }
  }
  function refresh() {
    const keys = Object.keys(pending), key = current();
    if (interview && form?.elements.goals.value.trim()) selectedGoals.clear();
    const typed = !!input.value.trim();
    sendButton.style.display = typed ? '' : 'none';
    nextButton.hidden = typed;
    const page = pageAction();
    const waiting = working || keys.length > 0;
    if (interview && page && page.disabled !== (waiting || !!key)) page.disabled = waiting || !!key;
    const blocked = waiting || !page || Boolean(page.disabled);
    nextButton.setAttribute('aria-disabled', String(blocked));
    nextButton.classList.toggle('opacity-50', blocked);
    const view = JSON.stringify([keys, key, working, !!form, form?.classList.contains('hidden'),
      mailbox && provider(), mailbox && mailboxPrompt()]);
    if (view === lastView) return;
    lastView = view;
    card.replaceChildren();
    if (mailbox) {
      mailboxCard();
    } else if (keys.length) {
      line(card, 'strong', 'Suggested changes', 'block text-navy');
      keys.forEach(review);
      if (interview) line(card, 'p', 'Accept adds a suggestion to the form. Continue saves your answers.', 'guided-section');
    } else if (key) {
      prompt(card, key);
    } else {
      line(card, 'p', interview ? 'Review your business details, then choose Next to continue to your customer inbox.' : !form ? 'Learning your voice from sent emails.' :
        form.classList.contains('hidden') ? 'Review the learned style in the form. Choose Next to use it, or adjust the settings.' :
        'Your reply style is ready. Choose Next to save and continue.', 'text-slate-700');
    }
  }
  function blocked() {
    if (Object.keys(pending).length) { say('Review the suggestions before continuing. Accept each required answer.'); return true; }
    if (working) { say('Waiting for the assistant’s reply.'); return true; }
    return false;
  }
  function next() {
    if (blocked()) return;
    const button = pageAction();
    const missing = interview && current();
    if (missing) {
      say(missing === 'goals' && selectedGoals.size ? 'Click “Use selected goals” to add your choices.' : 'Complete ' + fields[missing].label + ' before continuing.');
      return;
    }
    if (button && !button.disabled) button.click();
    else say(mailbox ? mailboxPrompt() : window.Blam8VoiceCompletion?.read().reason || 'Wait for the voice review or open manual setup.');
  }
  document.addEventListener('submit', event => {
    if ((event.target === form || event.target.matches('[data-voice-accept]')) && blocked()) {
      event.preventDefault(); event.stopImmediatePropagation();
      const status = document.getElementById(interview ? 'interview-guide-status' : 'voice-completion-status');
      if (status) status.textContent = hint.textContent;
    }
  }, true);
  input.addEventListener('input', () => { say(''); refresh(); });
  if (providers) {
    providers.addEventListener('change', event => {
      if (!event.target.matches('input[name="mailbox-provider"]')) return;
      const choices = Array.from(providers.querySelectorAll('.mailbox-provider strong'), label => label.textContent);
      const answer = event.target.closest('label').querySelector('strong').textContent;
      say('');
      choose(answer, {step, question: providers.querySelector('legend').textContent, choices, answer});
    });
    document.addEventListener('blam8:mailbox-invite', refresh);
  }
  return {
    question, refresh, next,
    mount() { messages.append(card); refresh(); return card; },
    beginTurn() { if (working) return false; working = true; say(''); refresh(); return true; },
    endTurn() { working = false; refresh(); },
    propose(fill, message, previous) {
      for (const key of Object.keys(fields)) {
        const value = typeof fill[key] === 'string' ? fill[key].trim() : '';
        const field = form?.elements[key];
        if (!field || !value || value === field.value) continue;
        // Copy a phrase the owner supplied into an empty draft. Rewrites and
        // replacements stay in review, including edits made during this turn.
        if (interview && !pending[key] && !field.value.trim() && !previous?.[key] &&
            message && containsPhrase(message, value)) {
          fillField(key, value);
        } else {
          pending[key] = value;
        }
      }
      persist(); lastView = '';
    }
  };
};

// The recorded choice owns its question and options, including after a page change.
window.Blam8FieldGuide.history = function (message) {
  const item = message.field_selection;
  if (message.role !== 'user' || !item || typeof item.question !== 'string' ||
      typeof item.answer !== 'string' || !Array.isArray(item.choices) ||
      !item.choices.every(value => typeof value === 'string')) return null;
  const answers = Array.isArray(item.answers) && item.answers.every(value => item.choices.includes(value)) &&
    item.answers.join(', ') === item.answer ? item.answers : [item.answer];
  const block = document.createElement('section');
  block.className = 'guided-question field-guide-completed';
  block.dataset.bcRole = 'user';
  block.dataset.guideStop = message.guide_stop || '';
  line(block, 'h3', item.question, 'guided-title');
  const group = line(block, 'div', '', 'guided-actions');
  for (const value of new Set([...item.choices, ...answers])) {
    const option = line(group, 'span', value, 'field-guide-option');
    if (answers.includes(value)) {
      option.classList.add('field-guide-selected');
      option.prepend(line(option, 'span', 'Selected: ', 'sr-only'));
    }
  }
  return block;
};
})();
