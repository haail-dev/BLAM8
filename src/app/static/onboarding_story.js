// Browsing the desktop story never submits a form or advances the guide.
(function () {
  'use strict';
  const template = document.getElementById('onboarding-story');
  if (!template) return;
  const column = document.querySelector('[data-onboarding-column]');
  const card = column.querySelector('[data-onboarding-card]');
  const steps = Array.from(column.querySelectorAll('[data-step-name-toggle]'));
  const story = template.content.firstElementChild.cloneNode(true);
  const track = story.querySelector('#story-track');
  const slots = Array.from(track.querySelectorAll('[data-story-slot]'));
  if (steps.length !== slots.length) return;
  let expanded = null;
  let current = null;
  let wide = false;
  const links = track.querySelector('.story-links');
  const edges = slots.slice(1).map(() => {
    const path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
    path.setAttribute('fill', 'none');
    path.setAttribute('stroke', 'currentColor');
    path.setAttribute('marker-end', 'url(#story-arrow)');
    return links.appendChild(path);
  });

  function drawLinks() {
    if (!wide) return;
    const origin = links.getBoundingClientRect();
    const boxes = slots.map(slot => slot.getBoundingClientRect());
    edges.forEach((edge, i) => {
      const from = boxes[i], to = boxes[i+1];
      if (slots[i].parentElement === slots[i+1].parentElement) {
        const down = from.top < to.top;
        const startY = down ? from.bottom + 2 : from.top - 2;
        const endY = down ? to.top - 3 : to.bottom + 3;
        edge.setAttribute('d', 'M ' + (from.left-origin.left+from.width/2) + ' ' +
          (startY-origin.top) + ' V ' + (endY-origin.top));
      } else {
        const start = from.right-origin.left+2, end = to.left-origin.left-3;
        edge.setAttribute('d', 'M ' + start + ' ' + (from.top-origin.top+28) + ' H ' +
          (start+end)/2 + ' V ' + (to.top-origin.top+28) + ' H ' + end);
      }
    });
  }

  function expand(slot) {
    if (expanded === slot) return;
    expanded = slot;
    for (const item of slots) {
      const open = item === slot;
      item.querySelector('.story-toggle').setAttribute('aria-expanded', String(open));
      item.querySelector('.story-detail').hidden = !open;
    }
    drawLinks();
  }

  function syncStep() {
    if (!wide) return;
    const index = steps.findIndex(button => button.hasAttribute('data-current-step'));
    if (index < 0) return;
    slots.forEach((slot, i) => {
      const label = document.getElementById(steps[i].getAttribute('aria-controls')).textContent;
      slot.querySelector('[data-story-label]').textContent = label;
      slot.querySelector('.story-number').textContent = String(i + 1).padStart(2, '0');
      slot.classList.toggle('story-done', steps[i].parentElement.dataset.storyCompleted === 'yes' && i !== index);
    });
    const next = slots[index];
    if (current === next) return;
    if (current) current.removeAttribute('aria-current');
    current = next;
    current.setAttribute('aria-current', 'step');
    current.querySelector('.story-detail').appendChild(card);
    story.querySelector('[data-story-position]').textContent = 'Step ' + (index + 1) + ' of ' + slots.length;
    expand(current);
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
      column.insertBefore(card, story);
      story.remove();
      if (current) {
        current.removeAttribute('aria-current');
        expanded = null;
        current = null;
      }
    }
    document.dispatchEvent(new CustomEvent('onboarding:wide-layout', {detail:{wide}}));
  }

  story.addEventListener('click', event => {
    const toggle = event.target.closest('.story-toggle');
    if (toggle) expand(toggle.closest('.story-slot'));
  });
  // The assistant still owns the live step while the owner inspects another pill.
  function returnToForm(event) {
    if (wide && current && event.target.closest('#bc-messages button, #bc-cta button, #bc-form, .guided-question button')) expand(current);
  }
  document.addEventListener('click', returnToForm, true);
  document.addEventListener('submit', returnToForm, true);
  if (window.ResizeObserver) {
    const observer = new ResizeObserver(drawLinks);
    [track, ...slots].forEach(node => observer.observe(node));
  }
  window.addEventListener('resize', layout);
  document.addEventListener('onboarding:progress', syncStep);
  layout();
})();
