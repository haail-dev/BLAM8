// Step previews share the working column with the original live form.
(function () {
  'use strict';
  const template = document.getElementById('onboarding-story');
  if (!template) return;
  const column = document.querySelector('[data-onboarding-column]');
  const card = column.querySelector('[data-onboarding-card]');
  const steps = Array.from(column.querySelectorAll('[data-step-name-toggle]'));
  const story = template.content.firstElementChild.cloneNode(true);
  const track = story.querySelector('#story-track');
  const activeHost = track.querySelector('[data-story-active]');
  const preview = track.querySelector('.story-preview');
  const future = track.querySelector('.story-future');
  const past = track.querySelector('.story-past');
  const slots = Array.from(track.querySelectorAll('[data-story-slot]'));
  if (steps.length !== slots.length) return;
  const notice = story.querySelector('[data-story-notice]');
  const back = story.querySelector('[data-story-return]');
  const knowledge = slots.find(slot => slot.dataset.storySlot === 'knowledge');
  const brief = card.querySelector('#interview-form [name=business_brief]');
  let current, viewed, request;
  let wide = false, entries = [], savedBrief = brief?.defaultValue.trim() || '';
  let noteSignature = '', lastRevision;

  function showExcerpt(slot) {
    const excerpt = slot.querySelector('.story-excerpt').cloneNode(true);
    preview.querySelector('.story-excerpt')?.remove();
    preview.insertBefore(excerpt, back);
  }
  function inspect(slot) {
    viewed = slot;
    const peeking = viewed !== current;
    activeHost.hidden = peeking;
    preview.hidden = !peeking;
    for (const item of slots) {
      item.querySelector('.story-toggle').setAttribute('aria-expanded', String(item === viewed));
    }
    back.textContent = 'Return to ' + current.querySelector('[data-story-label]').textContent;
    if (peeking) {
      preview.querySelector('h3').textContent = slot.querySelector('[data-story-label]').textContent + ' · Preview';
      showExcerpt(slot);
    }
  }
  function renderNotes() {
    if (!wide || !current || current === knowledge) return;
    const draft = brief?.value.trim();
    const changed = brief && draft !== savedBrief;
    const items = entries.filter(note => !(changed && note.setup_brief));
    if (changed && draft) items.unshift({label:'Business description · unsaved draft', content:draft});
    const signature = JSON.stringify(items);
    if (signature === noteSignature) return;
    noteSignature = signature;
    const notes = knowledge.querySelector('[data-story-notes]');
    notes.replaceChildren();
    for (const item of items) {
      const row = document.createElement('section');
      const label = document.createElement('strong'), text = document.createElement('p');
      label.textContent = item.label;
      text.textContent = item.content;
      row.append(label, text);
      notes.append(row);
    }
    notice.textContent = items.length ? items.length + (items.length === 1 ? ' item to review' : ' items to review') : '';
    notice.hidden = !items.length;
    notice.classList.remove('story-pulse');
    if (!notice.hidden) { void notice.offsetWidth; notice.classList.add('story-pulse'); }
    if (viewed === knowledge) showExcerpt(knowledge);
  }
  async function refreshNotes() {
    if (!wide || !current || current === knowledge) return;
    if (request) request.abort();
    const controller = new AbortController();
    request = controller;
    try {
      const response = await fetch('/onboarding/knowledge/preview', {signal:controller.signal,cache:'no-store'});
      if (!response.ok) return;
      const data = await response.json();
      if (controller !== request || !Array.isArray(data.entries)) return;
      entries = data.entries;
      savedBrief = data.business_brief.trim();
      renderNotes();
    } catch (_) { /* Setup remains usable when its optional preview is unavailable. */ }
  }
  function syncStep(event) {
    if (!wide) return;
    const index = steps.findIndex(button => button.hasAttribute('data-current-step'));
    if (index < 0) return;
    const keyed = steps[index].parentElement.dataset.tuningStep;
    const next = keyed ? slots.find(slot => slot.dataset.storySlot === keyed) : slots[index];
    if (!next) return;
    const ordered = [];
    for (const [i, button] of steps.entries()) {
      const key = button.parentElement.dataset.tuningStep;
      const slot = key ? slots.find(item => item.dataset.storySlot === key) : slots[i];
      if (!slot) continue;
      ordered.push(slot);
      slot.querySelector('[data-story-label]').textContent = document.getElementById(button.getAttribute('aria-controls')).textContent;
      slot.querySelector('.story-number').textContent = String(i + 1).padStart(2, '0');
      slot.classList.toggle('story-done', button.parentElement.dataset.storyCompleted === 'yes' && i !== index);
    }
    if (current !== next) {
      if (current) current.removeAttribute('aria-current');
      current = next;
      for (const [i, slot] of ordered.entries()) {
        const host = i === index ? activeHost : (i < index ? past : future).lastElementChild;
        host.appendChild(slot);
        slot.querySelector('.story-toggle').setAttribute('aria-controls', i === index ? slot.querySelector('.story-detail').id : preview.id);
      }
      past.hidden = index === 0;
      future.hidden = index === ordered.length - 1;
      current.setAttribute('aria-current', 'step');
      current.querySelector('.story-detail').appendChild(card);
      story.querySelector('[data-story-position]').textContent = 'Step ' + (index + 1) + ' of ' + slots.length;
      inspect(current);
    }
    const revision = event?.detail?.revision;
    if (!event || revision !== lastRevision) refreshNotes();
    lastRevision = revision;
  }
  function layout() {
    const next = window.innerWidth >= Math.max(1152, window.screen.availWidth * 0.75);
    if (next === wide) return;
    wide = next;
    document.body.toggleAttribute('data-wide-story', wide);
    if (wide) {
      column.insertBefore(story, card);
      syncStep();
    } else {
      request?.abort();
      card.inert = false;
      column.insertBefore(card, story);
      story.remove();
      current?.removeAttribute('aria-current');
      current = viewed = null;
    }
    document.dispatchEvent(new CustomEvent('onboarding:wide-layout', {detail:{wide}}));
  }
  story.addEventListener('click', event => {
    const toggle = event.target.closest('.story-toggle');
    if (toggle) {
      inspect(toggle.closest('.story-slot'));
      if (viewed !== current) preview.querySelector('h3').focus({preventScroll:true});
    }
  });
  back.onclick = () => { inspect(current); current.querySelector('.story-toggle').focus({preventScroll:true}); };
  story.addEventListener('keydown', event => { if (event.key === 'Escape' && current !== viewed) back.click(); });
  function returnToForm(event) {
    if (wide && current && event.target.closest('#bc-messages button, #bc-cta button, #bc-form, .guided-question button')) inspect(current);
  }
  document.addEventListener('click', returnToForm, true);
  document.addEventListener('submit', returnToForm, true);
  brief?.addEventListener('change', renderNotes);
  brief?.addEventListener('input', renderNotes);
  window.addEventListener('resize', layout);
  document.addEventListener('onboarding:progress', syncStep);
  layout();
})();
