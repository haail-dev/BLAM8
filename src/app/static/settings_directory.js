// Filter the tenant's rendered links only. Keep every editor in its original
// form so changing sections never drops folded fields from a submission.
(() => {
  const directory = document.getElementById('settings-directory');
  if (!directory) return;
  const back = document.getElementById('directory-back');
  const panels = document.querySelectorAll('[data-settings-panel]');
  const groups = directory.querySelectorAll('section');
  const search = directory.querySelector('input');
  const empty = directory.querySelector('[role="status"]');
  const main = directory.closest('main');
  search.parentElement.hidden = false;
  search.addEventListener('input', () => {
    const words = search.value.toLowerCase().trim().split(/\s+/);
    let matches = 0;
    for (const group of groups) {
      const title = group.querySelector('h2').textContent;
      for (const link of group.querySelectorAll('a')) {
        const text = (title + ' ' + link.textContent).toLowerCase();
        link.hidden = !words.every(word => text.includes(word));
      }
      group.hidden = !group.querySelector('a:not([hidden])');
      if (!group.hidden) matches++;
    }
    empty.hidden = matches > 0;
  });

  // A full-page save must not silently discard changes in the other editor.
  const automation = document.getElementById('automation');
  automation?.addEventListener('submit', event => {
    const other = Array.from(automation.querySelectorAll('form')).find(form =>
      form !== event.target && form.querySelector('[data-dirty-watched]:not([hidden])'));
    if (other && !window.confirm('Save this section and discard unsaved changes in the other section?')) {
      event.preventDefault();
    }
  });

  function show() {
    const arrival = document.querySelector('[data-arrival]');
    const id = location.hash.slice(1) || arrival?.dataset.arrival;
    const target = document.getElementById(id) || (!location.hash && arrival);
    const panel = target && target.closest('[data-settings-panel]');
    directory.hidden = !!panel;
    back.hidden = !panel;
    for (const section of panels) section.hidden = section !== panel;
    main.scrollTop = 0;
    if (!panel) {
      if (location.hash === '#settings-directory') search.focus({preventScroll: true});
      return;
    }
    // Show the Automation overview first. Deep links open just the requested row.
    if (target === panel && panel.id === 'automation') {
      back.focus({preventScroll: true});
      return;
    }
    const focus = target === panel ? panel.querySelector('details') : target;
    for (let node = focus; node && node !== panel; node = node.parentElement) {
      if (node.tagName === 'DETAILS') node.open = true;
    }
    if (location.hash && focus) {
      const label = focus.querySelector('summary') || back;
      label.focus({preventScroll: true});
      if (target !== panel) focus.scrollIntoView({block: 'start'});
    } else back.focus({preventScroll: true});
  }
  window.addEventListener('hashchange', show);
  show();
})();
