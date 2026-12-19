// The normal forms stay usable if the browser does not support dialogs.
(function () {
  "use strict";
  const root = document.querySelector("[data-library]");
  if (!root) return;
  const rows = Array.from(root.querySelectorAll("[data-kb-row]"));
  const search = root.querySelector("[data-search]");
  if (search) {
    const field = search.querySelector("input");
    const tabs = search.querySelectorAll("[data-filter]");
    let filter = "All";
    function apply() {
      const text = field.value.toLowerCase().trim();
      let count = 0;
      rows.forEach(row => {
        const title = row.querySelector("[data-title]").textContent;
        row.hidden = (filter !== "All" && row.dataset.kind !== filter) || !title.toLowerCase().includes(text);
        if (!row.hidden) count++;
      });
      tabs.forEach(tab => tab.setAttribute("aria-pressed", String(tab.dataset.filter === filter)));
      search.querySelector("[data-results]").textContent = !count ? "No matching notes." :
        text ? count + (count === 1 ? " matching note" : " matching notes") : "";
    }
    field.addEventListener("input", apply);
    tabs.forEach(tab => tab.addEventListener("click", () => { filter = tab.dataset.filter; apply(); }));
    search.hidden = false;
    apply();
  }

  // Fetch text and its write version together, and only when expanded.
  rows.forEach(row => {
    const preview = row.querySelector("[data-preview]");
    const form = row.querySelector("[data-kb-form]");
    const edit = row.querySelector("[data-kb-edit]");
    let loading = false, saved = null;
    row.addEventListener("toggle", async () => {
      if (!row.open || saved || loading) return;
      loading = true;
      preview.textContent = "Loading note…";
      try {
        const q = new URLSearchParams({source: row.dataset.key, mailbox_id: row.dataset.box});
        const response = await fetch("/app/knowledge/note?" + q, {cache: "no-store"});
        if (!response.ok) throw Error();
        const data = await response.json();
        if (data.source !== row.dataset.key || typeof data.content !== "string") throw Error();
        preview.textContent = data.content;
        saved = data;
        if (edit) edit.disabled = false;
      } catch (_) {
        preview.textContent = "Couldn’t load this note. Close and reopen it to try again.";
      } finally { loading = false; }
    });
    if (!form) return;
    const box = form.querySelector("[data-kb-text]");
    const title = form.elements.label;
    const original = title.defaultValue;
    edit.addEventListener("click", () => {
      if (!saved) return;
      title.value = original;
      box.value = saved.content;
      box.disabled = false;
      form.elements.knowledge_versions.value = JSON.stringify(saved.knowledge_versions);
      form.classList.remove("hidden");
      row.querySelector(".edittext").hidden = true;
      form.dispatchEvent(new Event("dirty-save:reset"));
      box.focus();
    });
    // Display labels omit generated identifiers. A content-only edit must
    // address the exact saved source even if another note has this title.
    form.addEventListener("formdata", event => {
      if (title.value.trim() === original) event.formData.set("label", row.dataset.key);
    });
    form.addEventListener("submit", event => { if (!saved || box.disabled) event.preventDefault(); });
    form.querySelector("[data-kb-cancel]").addEventListener("click", () => {
      form.classList.add("hidden");
      row.querySelector(".edittext").hidden = false;
      edit.focus();
    });
  });

  const dialog = root.querySelector("[data-add-dialog]");
  if (!dialog || !dialog.showModal) return;
  const add = root.querySelector("[data-add]");
  const choices = dialog.querySelector("[data-options]");
  const back = dialog.querySelector("[data-back]");
  const panels = new Map();
  const website = root.querySelector('[data-panel="website"]');
  const previous = website && website.querySelector("[data-site-summary]");
  const anchor = document.createComment("Saved website");
  if (previous) website.before(anchor);
  root.querySelectorAll("[data-panel]").forEach(panel => {
    panels.set(panel.dataset.panel, panel);
    if (panel === website && previous) panel.classList.add("compact");
    else panel.hidden = true;
  });
  function show(key) {
    const current = panels.get(key);
    choices.hidden = !!current;
    back.hidden = !current;
    panels.forEach(panel => {
      if (panel === website && previous && panel !== current) {
        anchor.after(panel);
        panel.classList.add("compact");
        panel.hidden = false;
      } else {
        panel.hidden = panel !== current;
        if (panel === current) {
          panel.classList.remove("compact");
          dialog.append(panel);
        }
      }
    });
    if (!dialog.open) dialog.showModal();
    dialog.scrollTop = 0;
    const first = current ? current.querySelector("input:not([type=hidden]),textarea") : choices.querySelector("button");
    if (first) first.focus({preventScroll:true});
  }
  function close() {
    if (website && website.querySelector("[aria-busy=true]")) return;
    dialog.close();
  }
  dialog.querySelector("[data-close]").addEventListener("click", close);
  dialog.addEventListener("cancel", event => { event.preventDefault(); close(); });
  dialog.addEventListener("close", () => {
    if (previous) {
      // An address typed in the sheet must never change the one-tap rescan target.
      const address = website.querySelector("#website-address");
      address.value = address.dataset.previous;
      address.dispatchEvent(new Event("input"));
      anchor.after(website);
      website.classList.add("compact");
    }
  });
  back.addEventListener("click", () => {
    if (website && website.querySelector("[aria-busy=true]")) return;
    if (previous && dialog.contains(website)) {
      const address = website.querySelector("#website-address");
      address.value = address.dataset.previous;
      address.dispatchEvent(new Event("input"));
    }
    show();
  });
  choices.querySelectorAll("[data-open]").forEach(button =>
    button.addEventListener("click", () => show(button.dataset.open)));
  add.hidden = false;
  add.addEventListener("click", () => {
    if (!website || !website.querySelector("[aria-busy=true]")) show();
  });
  function followLink() {
    if (location.hash === "#paste" || root.querySelector("#paste [autofocus]")) show("paste");
    else if (location.hash === "#website-reader" && website && !previous) show("website");
  }
  window.addEventListener("hashchange", followLink);
  followLink();
})();
