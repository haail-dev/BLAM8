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
  const back = story.querySelector('[data-story-back]');
  const forward = story.querySelector('[data-story-forward]');
  let current = null;
  let wide = false;
  let frame = 0;
  const lanes = Array.from(track.querySelectorAll('.story-lane'));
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
        edge.setAttribute('d', 'M ' + (from.left-origin.left+from.width/2) + ' ' +
          (from.bottom-origin.top+2) + ' V ' + (to.top-origin.top-3));
      } else {
        const start = from.right-origin.left+2, end = to.left-origin.left-3;
        edge.setAttribute('d', 'M ' + start + ' ' + (from.top-origin.top+28) + ' H ' +
          (start+end)/2 + ' V ' + (to.top-origin.top+28) + ' H ' + end);
      }
    });
    updatePaging();
  }

  function updatePaging() {
    back.disabled = track.scrollLeft < 2;
    forward.disabled = track.scrollLeft + track.clientWidth >= track.scrollWidth - 2;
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
    if (current) {
      current.removeAttribute('aria-current');
      current.parentElement.classList.remove('story-live-lane');
    }
    current = next;
    current.setAttribute('aria-current', 'step');
    current.parentElement.classList.add('story-live-lane');
    current.appendChild(card);
    card.dataset.storyNumber = String(index + 1).padStart(2, '0');
    story.querySelector('[data-story-position]').textContent = 'Step ' + (index + 1) + ' of ' + slots.length;
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(() => {
      const bounds = track.getBoundingClientRect();
      const active = current.getBoundingClientRect();
      if (active.left < bounds.left || active.right > bounds.right)
        track.scrollLeft += active.left - bounds.left - 8;
      track.scrollTop = Math.max(0, track.scrollTop + active.top - bounds.top - 8);
      updatePaging();
    });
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
      cancelAnimationFrame(frame);
      column.insertBefore(card, story);
      story.remove();
      if (current) {
        current.removeAttribute('aria-current');
        current.parentElement.classList.remove('story-live-lane');
        current = null;
      }
      delete card.dataset.storyNumber;
    }
    document.dispatchEvent(new CustomEvent('onboarding:wide-layout', {detail:{wide}}));
  }

  function pan(direction) {
    const left = track.getBoundingClientRect().left;
    const offsets = lanes.map(lane => lane.getBoundingClientRect().left - left - 8);
    const delta = direction > 0 ? offsets.find(x => x > 3) : offsets.reverse().find(x => x < -3);
    track.scrollBy({left:delta ?? direction * track.clientWidth,
      behavior:window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth'});
  }
  back.addEventListener('click', () => pan(-1));
  forward.addEventListener('click', () => pan(1));
  track.addEventListener('scroll', updatePaging, {passive:true});
  if (window.ResizeObserver) {
    const observer = new ResizeObserver(drawLinks);
    [track, ...slots].forEach(node => observer.observe(node));
  }
  window.addEventListener('resize', layout);
  document.addEventListener('onboarding:progress', syncStep);
  layout();
})();
