(() => {
  const one = (s, root = document) => root.querySelector(s);
  const all = (s, root = document) => Array.from(root.querySelectorAll(s));
  const nav = one(".strip-pinstripe");
  // Only choose between links the server has actually granted.
  const pins = all("[data-pin]");
  if (nav && pins.length) {
    const store = "blam8-fourth-tab";
    const select = (value) => {
      nav.dataset.pin = value === "money" ? "money" : "crm";
      for (const b of pins) b.setAttribute("aria-pressed", b.dataset.pin === nav.dataset.pin);
    };
    let pref;
    try {
      pref = localStorage.getItem(store);
    } catch {}
    select(pref);
    for (const b of pins)
      b.onclick = () => {
        select(b.dataset.pin);
        try {
          localStorage.setItem(store, b.dataset.pin);
        } catch {}
      };
  }
  function mirror(source, target, read) {
    const from = one(source),
      to = one(target);
    if (!from || !to) return;
    const paint = () => {
      to.textContent = read(from);
    };
    new MutationObserver(paint).observe(from, { childList: true, subtree: true });
    paint();
  }
  mirror("#nav-draft-badge", "[data-draft-total]", (el) => el.textContent.trim());
  mirror(
    "#convo-pills",
    "[data-inbox-total]",
    (el) => (one("[data-review-total]", el)?.dataset.reviewTotal || 0) + " awaiting review",
  );
  for (const b of all("[data-review-later]")) {
    b.hidden = false;
    b.title = "Move to the end of this list until you reload";
    b.onclick = () => {
      const card = b.closest(".deck-card");
      const stack = card.parentElement;
      stack.append(card);
      const first = one(".deck-card", stack);
      first.querySelector("[data-card-open]")?.focus({ preventScroll: true });
      one(".deck-stage").scrollTop = 0;
    };
  }

  const party = one("[data-party-form]");
  const quick = one("[data-quick-book]");
  function editParty(day) {
    const panel = document.getElementById("panel-" + day);
    if (!panel?.querySelector("[data-addday]")) {
      party.classList.add("hidden");
      if (quick) quick.hidden = false;
      return;
    }
    panel.before(party);
    panel.classList.add("hidden");
    const field = one("#booking_date", party);
    field.value = day;
    field.hidden = true;
    one("p", party).textContent = new Date(day + "T12:00:00").toLocaleDateString("en-GB", {
      weekday: "long", day: "numeric", month: "long",
    });
    party.classList.remove("hidden");
    if (quick) quick.hidden = true;
    field.dispatchEvent(new Event("input", {bubbles: true}));
  }
  if (party) {
    const form = one("form", party);
    const submit = one('button[type="submit"]', form);
    const feedback = one("[data-party-feedback]", form);
    let pending = false;
    let uncertain = false;
    function reset() {
      if (pending || uncertain) return;
      feedback.replaceChildren();
      feedback.hidden = true;
      submit.disabled = false;
    }
    for (const field of all("#party-count, #svc_time, #booking_date", form))
      field.addEventListener("input", reset);
    for (const b of all("[data-addday]"))
      b.addEventListener("click", () => editParty(b.dataset.addday));
    one("[data-addform-close]", party).addEventListener("click", () => {
      const panel = document.getElementById("panel-" + one("#booking_date", form).value);
      panel?.classList.remove("hidden");
      if (quick) quick.hidden = false;
    });
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (pending || uncertain || submit.disabled) return;
      const body = new FormData(form);
      body.set("inline_party", "1");
      const date = body.get("booking_date");
      const time = body.get("window");
      const count = one("#party-count", form).value;
      pending = submit.disabled = true;
      feedback.hidden = false;
      feedback.textContent = "Checking availability…";
      try {
        const response = await fetch(form.action, {method: "POST", body, redirect: "error"});
        const result = await response.json();
        if (response.ok && result.saved && result.day === date) {
          location.assign("/app/diary?msg=added&date=" + encodeURIComponent(date));
          return;
        }
        if (![409, 422].includes(response.status)) throw new Error();
        pending = false;
        if (date !== one("#booking_date", form).value || time !== one("#svc_time", form).value ||
            count !== one("#party-count", form).value) return reset();
        feedback.textContent = typeof result.detail === "string" ? result.detail : "Check your booking details.";
        if (Array.isArray(result.times)) {
          feedback.textContent = "No availability for " + count + " at " + time;
          const choices = document.createElement("div");
          for (const start of result.times) {
            const button = document.createElement("button");
            button.type = "button";
            button.textContent = start;
            button.onclick = () => {
              one("#svc_time", form).value = start;
              reset();
              one("#svc_time", form).focus();
            };
            choices.append(button);
          }
          if (!result.times.length) choices.textContent = "Choose another time or day.";
          feedback.append(choices);
        }
        feedback.scrollIntoView({block: "nearest"});
      } catch {
        uncertain = true;
        feedback.textContent = "Couldn’t verify the booking. Reload the diary and check before trying again.";
      }
    });
  }

  const controls = one(".diary-controls");
  if (!controls || one('[data-tour-page="diary"]')) return;
  // Use the rendered days, including their existing limits, forms and permissions.
  const days = all(".cal-day");
  const today = one('.cal-day[data-tour="today"]');
  const weeks = all("[data-calendar-week]").filter((w) => one(".cal-day", w));
  const gridOf = (day) => day.closest("[data-calendar-week]");
  const panelFor = (day) => document.getElementById("panel-" + day.dataset.day);
  let selected =
    days.find((d) => panelFor(d) && !panelFor(d).classList.contains("hidden")) || today || days[0];
  if (!selected) return;
  let compact = !location.search.includes("booking=") && !one("#lockin");
  const mode = one("[data-calendar-mode]");
  controls.hidden = false;
  one("[data-calendar-today]").disabled = !today;
  const heading = one("[data-current-month]");
  const initial = heading?.textContent;
  const weekDays = document.createElement("div");
  weekDays.className = "weekday-names";
  for (const name of ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]) {
    const label = document.createElement("span");
    label.textContent = name;
    weekDays.append(label);
  }
  controls.after(weekDays);
  function show(day) {
    selected = day;
    const week = gridOf(selected);
    const index = weeks.indexOf(week);
    mode.textContent = compact ? "Month" : "Week";
    weekDays.hidden = !compact;
    for (const el of all("[data-calendar-month]")) el.hidden = compact;
    for (const el of all("[data-calendar-week]")) {
      el.hidden = compact && el !== week;
      el.classList.toggle("compact-week", compact);
    }
    for (const b of all("[data-week-step]")) {
      b.hidden = !compact;
      b.disabled = !weeks[index + Number(b.dataset.weekStep)];
    }
    for (const d of days) {
      d.setAttribute("aria-pressed", String(d === day));
      panelFor(d)?.classList.toggle("hidden", d !== day);
    }
    if (heading) heading.textContent = compact ? week.dataset.calendarWeek : initial;
    if (quick) quick.disabled = !panelFor(day)?.querySelector("[data-addday]");
    if (party && !party.classList.contains("hidden") && !party.hasAttribute("data-prefilled"))
      editParty(day.dataset.day);
  }
  all("[data-week-step]").forEach(
    (b) =>
      (b.onclick = () => {
        const week = gridOf(selected);
        const next = weeks[weeks.indexOf(week) + Number(b.dataset.weekStep)];
        const offset = Array.from(week.children).indexOf(selected);
        if (next)
          show(
            next.children[offset]?.matches(".cal-day") ? next.children[offset] : one(".cal-day", next),
          );
      }),
  );
  one("[data-calendar-today]").onclick = () => {
    compact = true;
    show(today);
  };
  mode.onclick = () => {
    compact = !compact;
    show(selected);
  };
  if (quick) quick.onclick = () => panelFor(selected)?.querySelector("[data-addday]")?.click();
  for (const day of days) day.addEventListener("click", () => show(day));
  for (const close of all(".cal-panel [data-close]"))
    close.addEventListener("click", () => {
      selected.setAttribute("aria-pressed", "false");
    });
  show(selected);
})();
