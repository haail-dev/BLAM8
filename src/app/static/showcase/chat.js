// Only the public homepage has the example catalogue. Keep real enquiries on
// the normal concierge path. No sample action reserves space or sends email.
(() => {
  const panel = document.querySelector('#blam8-concierge[data-authed="false"] #bc-panel');
  if (!panel || typeof sectors === "undefined") return;
  const messages = panel.querySelector("#bc-messages");
  const input = panel.querySelector("#bc-input");
  const usage = panel.querySelector("#bc-usage");
  const select = document.createElement("select");
  const paths = {
    down: "M6 9l6 6 6-6",
    arrow: "M5 19 19 5H7m12 0v12",
    next: "M4 12h16m-6-6 6 6-6 6",
    tag: "M3 3h9l9 9a1.5 1.5 0 0 1 0 2l-7 7a1.5 1.5 0 0 1-2 0l-9-9Z M9 8a1 1 0 1 1-2 0 1 1 0 0 1 2 0",
    info: "M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M12 11v5m0-9v.2",
    ok: "M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M7.5 12l3 3 6-6",
    clock: "M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M12 6v6l4 2",
  };
  // Markup is fixed. Visitor input and restored messages never enter HTML.
  const icon = (name) => '<svg aria-hidden="true" viewBox="0 0 24 24">' +
    (paths[name] ? '<path d="' + paths[name] + '"/>' : '<use href="#' + name + '"/>') + '</svg>';
  const label = document.createElement("label");
  label.className = "chat-type";
  label.innerHTML = "<span></span>" + icon("down");
  select.setAttribute("aria-label", "Business type for examples");
  for (const [id, item] of Object.entries(sectors)) select.add(new Option(item.name, id));
  label.append(select);
  panel.querySelector("#bc-title").after(label);
  panel.classList.add("landing-chat");
  input.placeholder = "Ask BLAM8 anything…";
  input.maxLength = 1000;
  panel.querySelector("#bc-send path").setAttribute("d", "M12 20V4M5 11l7-7 7 7");
  const footer = document.createElement("div");
  footer.className = "chat-meta";
  footer.innerHTML = '<span>AI can make mistakes</span><details><summary><span></span>' +
    icon("info") + '</summary></details>';
  const details = footer.querySelector("details");
  details.append(usage);
  panel.append(footer);
  panel.addEventListener("click", (event) => {
    if (!details.contains(event.target)) details.open = false;
  });
  panel.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && details.open) {
      details.open = false;
      details.querySelector("summary").focus();
      event.stopPropagation();
    }
  });

  let current, explicit, respond;
  const price = "How much does it cost?";
  const policy = "How does it use my policies?";
  const follow = "What would the reply say?";
  const starter = () => sectors[current].question;
  function welcome() {
    const intro = document.createElement("div");
    intro.className = "chat-welcome";
    intro.innerHTML = '<h2>How can I <em>help?</em></h2><p>Tell me how you handle enquiries or choose a question to get started.</p>';
    for (const [name, text] of [["calendar", starter()], ["book", policy], ["tag", price]]) {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "chat-question";
      button.innerHTML = "<span>" + icon(name) + "</span>" + icon("arrow");
      button.lastElementChild.before(text);
      button.onclick = () => respond(text, name);
      intro.append(button);
    }
    return intro;
  }
  function decorate(el, entry, last) {
    if (!Object.hasOwn(sectors, entry.example)) return;
    const x = sectors[entry.example];
    const card = document.createElement("section");
    card.className = "chat-example";
    const booking = entry.kind === "calendar";
    card.innerHTML = "<small>" + icon("spark") + (booking ? "Example booking" : "Sample reply") + "</small>";
    function line(tag, text, symbol) {
      const row = document.createElement(tag);
      if (symbol) row.innerHTML = icon(symbol);
      row.append(text);
      card.append(row);
    }
    if (booking) {
      line("strong", x.task);
      line("p", x.date + " → " + x.when + "  ·  " + x.span);
      line("div", x.hold || "Space held in the diary", "ok");
      line("div", "Used your policy on " + x.policy.toLowerCase(), "ok");
      line("div", "Waiting for your approval", "clock");
    } else {
      line("p", "“" + x.answer + "”");
      line("div", x.policy, "book");
    }
    el.append(card);
    if (!last || current !== entry.example) return;
    const button = document.createElement("button");
    button.className = "chat-follow";
    button.type = "button";
    button.innerHTML = icon("next");
    const text = booking ? follow : "Who sends the reply?";
    button.prepend(text);
    button.onclick = () => respond(text, booking ? "book" : "ask");
    el.append(button);
  }
  window.Blam8LandingChat = {
    select(key, specific, change) {
      current = key;
      explicit = specific;
      select.value = key;
      select.onchange = () => change(select.value);
      label.querySelector("span").textContent = sectors[key].name;
      const intro = messages.querySelector(".chat-welcome");
      if (intro) intro.replaceWith(welcome());
      else if (respond && !panel.hasAttribute("data-scenario")) {
        messages.querySelector(".chat-follow")?.remove();
        messages.append(welcome());
        messages.scrollTop = messages.scrollHeight;
      }
    },
    welcome, decorate,
    connect(handler) { respond = handler; },
    example(kind) {
      const x = sectors[current];
      return { role: "assistant", example: current, kind,
        content: kind === "calendar" ? x.benefit :
          "BLAM8 uses your saved policies when it drafts a reply. In this example, the rule is simple. " + x.rule };
    },
    question(text) {
      // Public API accepts at most 1,000 characters. Never truncate a visitor's question.
      const context = explicit ? "Business type: " + sectors[current].name + ". " : "";
      return context.length + text.length <= 1000 ? context + text : text;
    },
    allowance(left, scenario) {
      const count = left === null ? "Question limits" : left + (left === 1 ? " question left" : " questions left");
      footer.querySelector("summary span").textContent = scenario ? "Chat limits" : count;
      panel.toggleAttribute("data-scenario", scenario);
      panel.toggleAttribute("data-exhausted", !scenario && left === 0);
    },
    beforeTurn() {
      messages.querySelector(".chat-welcome")?.remove();
      messages.querySelector(".chat-follow")?.remove();
    },
    busy(busy) {
      select.disabled = busy;
      panel.querySelector("#bc-clear").disabled = busy;
    },
  };
})();
