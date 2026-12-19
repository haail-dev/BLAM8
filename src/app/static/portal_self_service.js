(() => {
  'use strict';
  const byId = id => document.getElementById(id);
  const root = byId('portal');
  if (!root) return;
  const base = '/api/portal/' + encodeURIComponent(root.dataset.slug) + '/';
  const key = 'blam8-portal-' + root.dataset.slug + ':s';
  const messages = {
    stale: 'This booking has changed or can no longer be edited. Refresh My bookings.',
    unavailable_time: 'That time is no longer available. Your original booking is unchanged.',
    uncertain_change: 'We couldn’t verify the change. Refresh My bookings before trying again.',
    verify: 'Check your customer reference or use the link in your email.',
    changed: 'We couldn’t confirm that booking. Check your bookings or choose another time.',
    already_booked: 'You already have a booking at this time. Check My bookings for the details.',
    booking_limit: 'You’ve reached the online booking limit. Please contact the business.',
    code: 'Check your code. If it has expired, request a new one.',
    delivery: 'We couldn’t send the code. Please contact the business.',
    limit: 'Please wait before trying again.',
    unavailable: 'This option is unavailable. Please contact the business.',
    processing: 'Your booking is still being checked. Wait a moment, then submit the same code again.',
    interrupted: 'Connection interrupted. Submit the same code again before it expires to check this booking. If it has expired, contact the business first.',
    uncertain: 'We couldn’t verify the outcome. Check with the business before booking again.'
  };
  async function post(path, payload) {
    const response = await fetch(base + path, {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(payload), cache: 'no-store'
    });
    if (response.status === 429) throw new Error(messages.limit);
    if (!response.ok) throw new Error(path === 'change' ? messages.uncertain_change : path === 'confirm' ? messages.uncertain : messages.unavailable);
    const result = await response.json();
    if (result.error) throw new Error(messages[result.error] || messages.unavailable);
    return result;
  }
  function text(tag, content) {
    const element = document.createElement(tag);
    element.textContent = content;
    return element;
  }
  function uk(day) {
    return new Date(day + 'T12:00:00Z').toLocaleDateString('en-GB', {
      weekday: 'short', month: 'short', day: 'numeric', year: 'numeric', timeZone: 'Europe/London'
    });
  }
  const login = byId('ps-login'), panel = byId('ps-verified');
  const feedback = byId('ps-feedback'), items = byId('ps-items');
  let session = root.dataset.session;
  if (!session) {
    try { session = sessionStorage.getItem(key); } catch (_) {}
  }
  function enter(result) {
    session = result.session;
    items.replaceChildren();
    login.reset();
    const intro = byId('pt-messages').firstElementChild;
    if (!root.dataset.session && intro) intro.textContent = 'You’re signed in. How can I help?';
    login.hidden = true;
    panel.hidden = false;
    feedback.textContent = '';
    byId('ps-greeting').textContent = result.name ? 'Welcome back, ' + result.name : 'Welcome back';
    root.dispatchEvent(new CustomEvent('portal-verified', {detail: session}));
  }
  root.addEventListener('portal-chat-session', e => enter(e.detail));
  async function identify(payload) {
    login.querySelector('button').disabled = true;
    try {
      enter(await post('account', {action: 'identify', ...payload}));
    } catch (err) {
      feedback.textContent = err.message;
      panel.hidden = true;
      login.hidden = false;
      try { sessionStorage.removeItem(key); } catch (_) {}
      root.dispatchEvent(new CustomEvent('portal-verified', {detail: ''}));
    } finally {
      login.querySelector('button').disabled = false;
    }
  }
  if (session && !root.dataset.session) identify({session});
  login.addEventListener('submit', e => {
    e.preventDefault();
    identify({ref: login.elements.ref.value.trim()});
  });
  byId('ps-leave').onclick = () => {
    try { sessionStorage.removeItem(key); } catch (_) {}
    location.replace(location.pathname);
  };
  byId('ps-help').onclick = () => {
    byId('ps-chat').open = true;
    byId('pt-input').focus();
  };
  let latestBookingRef;
  function reservationActions(card, row, owner) {
    const rights = row.manage;
    const identity = {session: owner, booking_ref: row.booking_ref, version: rights.version};
    const current = uk(row.date) + ' · ' + row.window;
    const size = 'Party of ' + rights.party_size;
    card.append(text('p', size));
    const actions = document.createElement('div'), editor = document.createElement('div');
    actions.className = 'ps-actions';
    editor.className = 'ps-editor';
    card.append(actions, editor);
    function button(parent, label, run, style = '') {
      const b = text('button', label);
      b.type = 'button';
      b.className = style;
      b.onclick = run;
      parent.append(b);
      return b;
    }
    function close() {
      editor.replaceChildren();
      actions.hidden = false;
      actions.firstChild.focus();
    }
    function reset() {
      actions.hidden = true;
      editor.replaceChildren();
      feedback.textContent = '';
    }
    function review(target) {
      reset();
      const moving = Boolean(target);
      const next = moving && uk(target.day) + ' · ' + target.window;
      const request = moving && rights.approval;
      const heading = moving ? (request ? 'Request this change?' : 'Move your booking?') : 'Cancel this booking?';
      editor.append(text('h3', heading));
      if (moving) {
        editor.append(text('p', 'From ' + current), text('strong', 'To ' + next));
        if (request) editor.append(text('p', 'Your original booking stays in place until the business approves. The new time is not held.'));
      } else {
        editor.append(text('p', current + ' · ' + size), text('p', 'This releases your booking and can’t be undone.'));
      }
      const error = text('p', '');
      error.setAttribute('role', 'alert');
      const confirm = button(editor, moving ? (request ? 'Send request' : 'Confirm new time') : 'Yes, cancel booking', async () => {
        if (session !== owner) return;
        editor.querySelectorAll('button').forEach(b => b.disabled = true);
        const expected = moving ? (request ? 'requested' : 'moved') : 'cancelled';
        try {
          const result = await post('change', {...identity, action: moving ? 'move' : 'cancel', confirm: true, ...target});
          if (session !== owner) return;
          if (!result[expected]) throw new Error(messages.uncertain_change);
          const title = request ? 'Change requested' : moving ? 'Booking moved' : 'Booking cancelled';
          const outcome = request ? 'Requested ' + next + '. Your booking remains at ' + current + ' until approved.' :
            moving ? uk(result.date) + ' · ' + result.window + ' · ' + size : current + ' has been released.';
          if (!request && latestBookingRef === row.booking_ref) {
            byId('ps-guest').querySelector('h2').textContent = title;
            byId('ps-message').textContent = row.booking_ref + ' · ' + outcome;
          }
          if (!request && root.dataset.session) {
            // Signed landing pages can include the old time in two server-rendered greetings.
            const nextBooking = panel.querySelector('#ps-greeting + p');
            if (nextBooking) nextBooking.remove();
            const greeting = byId('pt-messages').firstElementChild;
            if (greeting) greeting.textContent = 'You’re signed in. How can I help?';
          }
          card.replaceChildren(text('strong', title), text('p', row.booking_ref + ' · ' + outcome));
          card.setAttribute('role', 'status');
          button(card, 'Refresh my bookings', () => panel.querySelector('[data-read=bookings]').click(), 'ps-link');
        } catch (err) {
          if (session !== owner) return;
          error.textContent = err instanceof TypeError ? messages.uncertain_change : err.message;
          button(editor, 'Refresh my bookings', () => panel.querySelector('[data-read=bookings]').click(), 'ps-link');
        }
      }, moving ? 'ps-primary' : 'ps-primary ps-danger');
      button(editor, 'Keep current booking', close, 'ps-link');
      editor.append(error);
      confirm.focus();
    }
    function pick() {
      reset();
      const input = document.createElement('input');
      input.type = 'date';
      const dateBounds = byId('ps-check').elements.day;
      input.min = dateBounds.min;
      input.max = dateBounds.max;
      input.value = row.date;
      const label = text('label', 'New date');
      label.append(input);
      editor.append(label);
      const status = text('p', '');
      status.setAttribute('role', 'status');
      const grid = document.createElement('div');
      grid.className = 'ps-times';
      input.required = true;
      input.oninput = () => { grid.replaceChildren(); status.textContent = ''; };
      const search = button(editor, 'Find new times', async () => {
        if (!input.reportValidity() || session !== owner) return;
        const day = input.value;
        grid.replaceChildren();
        status.textContent = 'Checking…';
        search.disabled = input.disabled = true;
        try {
          const result = await post('alternatives', {...identity, day});
          status.textContent = result.times.length ? 'Choose a new time · UK time' : 'No other times available. Try another date.';
          for (const window of result.times) button(grid, window, () => review({day, window}));
        } catch (err) {
          status.textContent = err instanceof TypeError ? 'Connection interrupted. Please try again.' : err.message;
        } finally {
          search.disabled = input.disabled = false;
        }
      }, 'ps-primary');
      editor.append(status, grid);
      button(editor, 'Keep current booking', close, 'ps-link');
      input.focus();
    }
    button(actions, rights.approval ? 'Request new time' : 'Reschedule', pick);
    if (rights.can_cancel) button(actions, 'Cancel booking', () => review(null));
    else card.append(text('p', 'For cancellation, contact the business.'));
  }

  const reads = panel.querySelectorAll('[data-read]');
  reads.forEach(button => {
    button.onclick = async () => {
      const action = button.dataset.read;
      const current = session;
      reads.forEach(b => b.disabled = true);
      items.replaceChildren();
      feedback.textContent = 'Checking…';
      try {
        const result = await post('account', {session, action});
        if (session !== current) return;
        feedback.textContent = result.items.length ? '' : 'No ' + action + ' to show.';
        for (const row of result.items) {
          const card = document.createElement('article');
          if (action === 'bookings') {
            card.append(text('strong', uk(row.date) + ' · ' + (row.window || 'All day')),
                        text('p', [row.booking_ref, row.status].filter(Boolean).join(' · ')));
            if (row.manage && byId('ps-check')) reservationActions(card, row, current);
            else if (row.status === 'confirmed') card.append(text('p', 'For changes, contact the business.'));
          } else {
            const amount = row.total == null ? '' :
              Number(row.total).toLocaleString('en-GB', {style: 'currency', currency: 'GBP'});
            const until = row.due_date || row.valid_until;
            card.append(text('strong', [row.ref, amount].filter(Boolean).join(' · ')),
                        text('p', [row.status, until && uk(until)].filter(Boolean).join(' · ')));
            const url = row.pay_url || row.view_url;
            if (url && /^https:\/\//i.test(url)) {
              const link = text('a', row.pay_url ? 'View payment options' : 'View quote');
              link.href = url;
              link.rel = 'noreferrer';
              card.append(link);
            }
          }
          items.append(card);
        }
      } catch (err) {
        feedback.textContent = err.message;
        if (err.message === messages.verify) {
          // Clear any personalised landing content and the previous chat on expiry.
          byId('ps-leave').click();
        }
      } finally {
        reads.forEach(b => b.disabled = false);
      }
    };
  });

  const search = byId('ps-check');
  if (!search) return;
  const slots = byId('ps-slots'), grid = byId('ps-grid'), details = byId('ps-details');
  const review = byId('ps-confirm'), message = byId('ps-message');
  let choice, challenge;
  function clear() {
    choice = challenge = null;
    slots.hidden = details.hidden = review.hidden = true;
    review.reset();
    message.textContent = '';
    grid.replaceChildren();
  }
  function lock(value) {
    byId('ps-guest').querySelectorAll('input, button').forEach(el => el.disabled = value);
  }
  function submit(form, run) {
    form.addEventListener('submit', async e => {
      e.preventDefault();
      lock(true);
      message.textContent = 'Checking…';
      try {
        await run();
      } catch (err) {
        message.textContent = err instanceof TypeError ?
          (form === review ? messages.interrupted : 'Connection interrupted. Please try again.') : err.message;
      } finally {
        lock(false);
      }
    });
  }
  search.addEventListener('input', clear);
  submit(search, async () => {
    clear();
    const args = {day: search.elements.day.value, party_size: Number(search.elements.party_size.value)};
    message.textContent = 'Finding times…';
    const result = await post('times', args);
    message.textContent = result.times.length ? '' : 'No times available for this group. Try another date.';
    slots.hidden = !result.times.length;
    for (const time of result.times) {
      const option = text('button', time);
      option.setAttribute('aria-pressed', 'false');
      option.onclick = () => {
        grid.querySelectorAll('button').forEach(b => b.setAttribute('aria-pressed', String(b === option)));
        choice = {...args, window: time};
        const summary = uk(args.day) + ' · ' + time + ' · Party of ' + args.party_size;
        document.querySelectorAll('.ps-summary').forEach(p => p.textContent = summary);
        details.hidden = false;
        message.textContent = '';
        details.scrollIntoView({block: 'nearest'});
      };
      grid.append(option);
    }
  });
  submit(details, async () => {
    if (!choice) return clear();
    const email = details.elements.email.value.trim();
    const result = await post('code', {...choice, email, name: details.elements.name.value.trim()});
    message.textContent = '';
    challenge = result.challenge;
    search.hidden = slots.hidden = details.hidden = true;
    review.hidden = false;
    byId('ps-destination').textContent = 'Code sent to ' + email + '. Valid for 10 minutes.';
    requestAnimationFrame(() => review.elements.code.focus());
  });
  byId('ps-edit').onclick = () => {
    review.hidden = true;
    review.reset();
    search.hidden = slots.hidden = details.hidden = false;
    challenge = null;
    message.textContent = '';
  };
  submit(review, async () => {
    const result = await post('confirm', {challenge, code: review.elements.code.value});
    if (!result.booked) throw new Error(messages.uncertain);
    review.reset();
    details.reset();
    review.hidden = true;
    latestBookingRef = result.ref;
    byId('ps-guest').querySelector('h2').textContent = 'Booking confirmed';
    message.textContent = [uk(result.date), result.window, 'Party of ' + choice.party_size, result.ref].filter(Boolean).join(' · ');
    challenge = null;
  });
})();
