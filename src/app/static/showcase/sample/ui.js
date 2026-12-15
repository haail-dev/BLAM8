const paths = {
  plus: "M5 12h14M12 5v14",
  Today: "M3 10 12 3l9 7v9q0 2-2 2h-5v-7h-4v7H5q-2 0-2-2Z",
  Inbox: "M4 5h16q2 0 2 2v11q0 2-2 2H4q-2 0-2-2V7q0-2 2-2ZM3 7l9 7 9-7",
  Diary: "M5 5h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2V7q0-2 2-2ZM7 3v4m10-4v4M3 10h18M7 14h2m4 0h3m-9 3h2",
  Money: "M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M15 9c0-4-7-4-6 1s1 6-1 7h8M7 12h6",
  CRM: "M15 21v-2c0-6-13-6-13 0v2M12 7a3.5 3.5 0 1 1-7 0 3.5 3.5 0 1 1 7 0M16 4c4 0 5 6 0 7m1 4q5 0 5 6",
  More: "M4 3h5v6H3V4q0-1 1-1ZM15 3h5q1 0 1 1v5h-6ZM3 15h6v6H4q-1 0-1-1ZM15 15h6v5q0 1-1 1h-5Z",
  search: "M17.5 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 1 1 15 0ZM16 16l5.5 5.5",
  next: "M9 6l6 6-6 6",
  back: "M15 5l-7 7 7 7",
  down: "m6 9 6 6 6-6",
  close: "M6 6l12 12M18 6 6 18",
  time: "M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M12 6v6l4 2",
  hold: "M6 3h12M6 21h12M7 3v3q0 3 5 6 5-3 5-6V3M7 21v-3q0-3 5-6 5 3 5 6v3",
  tick: "m4 12 5 5L20 6",
  dots: "M5 12h.02m6.98 0h.02m6.98 0h.02",
  book: "M12 6Q8 3 2 5v14q6-2 10 1 4-3 10-1V5q-6-2-10 1v14",
  send: "M3 3l19 9-19 9 3-9Zm3 9h16",
  edit: "M4 16 16 4q2-2 4 0t0 4L8 20l-5 1ZM14 6l4 4",
  spark: "M10 4Q11 12 19 13 11 14 10 22 9 14 1 13 9 12 10 4ZM19 2v6m-3-3h6",
  sliders:
    "M3 7h3m5 0h10M3 17h10m5 0h3M11 7a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0ZM18 17a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0Z",
  chart: "M4 20v-7m8 7V4m8 16V9",
  layer: "m12 3 10 5-10 5L2 8ZM2 12l10 5 10-5M2 16l10 5 10-5",
  reset: "M3 4v6h6M3 10a9 9 0 1 1 1 8",
};
const ico = (n, c = "") =>
  '<svg class="' +
  c +
  '" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" stroke-width="' +
  (n === "dots" ? 3.4 : 1.8) +
  '" aria-hidden="true"><path d="' +
  paths[n] +
  '"/></svg>';
const b = (a, t, c = "", l = "") =>
  '<button type="button" data-a="' +
  a +
  '" class="' +
  c +
  '" ' +
  (l ? 'aria-label="' + l + '"' : "") +
  ">" +
  t +
  "</button>";
const esc = (x) => String(x).replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");
const icon = (a, n, l) => b(a, ico(n), "icon", l);
const logo = '<img class="logo" alt="BLAM8" src="b.png">';
const list = [
  {
    name: "Sam Riley",
    pet: "Pip",
    tint: "blue",
    time: "09:18",
    subject: "Boarding for Pip",
    short: "Pip · 3 nights",
    status: "Space held",
    summary: "Sam wants to book Pip in for three nights and asks about bringing her own food.",
    message: "Could I book Pip in from Friday 12 to Monday 15 March? Can I bring her usual food?",
    draft:
      "Hi Sam,\n\nPip’s booked in from 12 to 15 March. Yes, please bring her usual food in labelled portions.\n\nThanks, Jo",
    phrase: "labelled portions",
    policy: "Food from home",
    rule: "Owners can bring their dog’s usual food. Ask for each meal in labelled portions.",
    from: "Fri 12 Mar",
    to: "Mon 15 Mar",
    n: 3,
  },
  {
    name: "Lucy Bennett",
    pet: "Mabel",
    tint: "purple",
    time: "09:06",
    subject: "Collection time for Mabel",
    short: "Mabel · Sunday collection",
    status: "Reply ready",
    summary: "Lucy wants to know when she can collect Mabel on Sunday.",
    message: "Hi Jo, what time can I collect Mabel on Sunday morning?",
    draft:
      "Hi Lucy,\n\nYou can collect Mabel between 9 and 11 am on Sunday. See you then!\n\nThanks, Jo",
    phrase: "between 9 and 11 am",
    policy: "Sunday collections",
    rule: "On Sundays, owners may collect their dogs between 9 and 11 am.",
  },
  {
    name: "Owen Clarke",
    pet: "Bertie",
    tint: "mint",
    time: "08:54",
    subject: "First stay for Bertie",
    short: "Bertie · First stay",
    status: "Reply ready",
    summary: "Owen is planning Bertie’s first stay and asks about a trial night.",
    message: "Does Bertie need to stay for a trial night before I book a week?",
    draft:
      "Hi Owen,\n\nYes, we ask for a trial night first. Which dates work for you and Bertie?\n\nThanks, Jo",
    phrase: "a trial night",
    policy: "First stays",
    rule: "New dogs need a trial night before a longer stay.",
  },
];
list.push(...earlier);
profileSetup();
const plan = [
  ["10:30", "Alfie", "Meet & greet", "Anna West", "30 minutes in the welcome paddock."],
  ["12:00", "Willow", "Collection", "Tom Green", "Collection at reception."],
];
const face = (i) =>
  '<span class="face" style="--tint:var(--' +
  list[i].tint +
  ')">' +
  list[i].name
    .split(" ")
    .map((s) => s[0])
    .join("") +
  "</span>";
const sym = (n, t) => '<span class="symbol" style="--tint:var(--' + t + ')">' + ico(n) + "</span>";
const row = (a, s, t, d, r = ico("next")) =>
  b(a, s + '<span class="grow"><b>' + t + '</b><span class="meta">' + d + "</span></span>" + r, "item");
function wave(id) {
  let strokes = "",
    stars = "";
  for (let i = 0; i < 39; i++) {
    let v = i / 38,
      y = 120 + v * 39;
    strokes +=
      '<path d="M104 ' +
      y +
      " C182 " +
      (148 + v * 22) +
      " 209 " +
      (40 + v * 95) +
      " 265 " +
      (99 + v * 22) +
      " S352 " +
      (171 - v * 168) +
      " 430 " +
      (47 + v * 82) +
      '" stroke="url(#g' +
      id +
      ')" stroke-opacity="' +
      (0.07 + 0.54 * Math.pow(1 - v, 2) + 0.2 * Math.pow(v, 3)) +
      '" stroke-width="' +
      (i % 11 === 0 ? 1.2 : 0.65) +
      '"/>';
  }
  for (let i = 0; i < 64; i++)
    stars +=
      '<circle cx="' +
      (176 + ((i * 47.6) % 228)) +
      '" cy="' +
      (57 + ((i * i * 13.4) % 94)) +
      '" r="' +
      (i % 9 === 0 ? 1.2 : 0.65) +
      '" fill="#aedbff" opacity="' +
      (0.18 + 0.47 * Math.sin(i) ** 2) +
      '"/>';
  return (
    '<div class="sky"><svg viewBox="0 0 400 222" preserveAspectRatio="none" fill="none"><defs><linearGradient id="g' +
    id +
    '"><stop stop-color="#5588ee" stop-opacity="0"/><stop offset=".35" stop-color="#50abff"/><stop offset=".57" stop-color="#96ddff"/><stop offset=".78" stop-color="#a789ff"/><stop offset="1" stop-color="#825bff"/></linearGradient><filter id="f' +
    id +
    '" x="-50%" y="-100%" width="200%" height="300%"><feGaussianBlur stdDeviation="13"/></filter></defs><path d="M140 148C230 144 203 75 280 111S378 55 428 82" stroke="url(#g' +
    id +
    ')" filter="url(#f' +
    id +
    ')" stroke-width="19" opacity=".68"/>' +
    stars +
    strokes +
    "</svg></div>"
  );
}
const focus = () => "thread";
const trio = () => ["inbox", "diary"].includes(focus());
let label = [];
const el = document.querySelector("main");
let pin = "CRM",
  done = {},
  queue = [0, 1, 2],
  drafts = list.map((x) => x.draft),
  views = [];
function init(j) {
  let step =
    window.innerWidth >= 1000
      ? (trio() ? ["inbox", "thread", "diary"] : ["today", "thread", "nav"])[j]
      : focus();
  return {
    j,
    page: { thread: "Thread", inbox: "Inbox", diary: "Diary" }[step] || "Today",
    sheet: step === "nav" ? "More" : "",
    i: 0,
    edit: false,
    filter: 0,
    day: 12,
    back: trio() ? "Inbox" : "Today",
  };
}
function reset() {
  done = {};
  queue = scenario ? [0] : [0, 1, 2];
  pin = "CRM";
  drafts = list.map((x) => x.draft);
  extra = [];
  route();
  notifyDemo();
}
function route() {
  label = trio() ? ["Inbox", "Message thread", "Diary"] : ["Today", "Message thread", "Navigation"];
  document.querySelector("header a").href = trio() ? "#today" : "#inbox";
  document.querySelector("header a").textContent = trio() ? "Today & navigation" : "Inbox & diary";
  views = label.map((_, i) => init(i));
  el.innerHTML = label
    .map(
      (s, j) =>
        "<section><h3>" +
        s +
        b("restore", "Reset view") +
        '</h3><div class="phone" aria-label="' +
        s +
        '"></div></section>',
    )
    .join("");
  views.forEach(render);
}
const mast = () =>
  '<div class="mast"><div class="row">' +
  logo +
  '<b class="biz">Willowbrook Kennels</b></div><div class="row">' +
  icon("Search", "search", "Search") +
  b("Account", "JD", "initials", "Account and demo controls") +
  "</div></div>";
const tag = (i) =>
  '<span class="tag" style="color:var(--' +
  (done[i] ? "mint" : i ? "blue" : "amber") +
  ')">' +
  ico(done[i] ? "tick" : i ? "Inbox" : "hold") +
  (done[i] ? (i ? "Sent" : "Confirmed") : list[i].status) +
  "</span>";
function eventRow(p, i) {
  return b(
    "event" + i,
    '<span class="time">' +
      p[0] +
      '</span><div class="grow"><b>' +
      p[1] +
      " · " +
      p[2] +
      "</b><small>" +
      p[3] +
      "</small></div>" +
      ico("next", "chev"),
    "event",
  );
}
function today(v) {
  let [i, ...rest] = queue,
    p = list[i];
  return (
    wave("d" + v.j) +
    mast() +
    '<div class="hero"><h1>Today</h1><small>Tuesday, 9 March</small></div><div class="bar"><div class="row"><h2>Needs you</h2><b class="num">' +
    queue.length +
    "</b></div>" +
    b("Brief", "Morning brief " + ico("spark"), "link") +
    "</div>" +
    (p
      ? '<div class="card feature"><div class="row">' +
        face(i) +
        '<div class="grow"><h3>' +
        p.name +
        "</h3><small>" +
        p.short +
        "</small></div>" +
        tag(i) +
        '</div><p class="summary">' +
        p.summary +
        '</p><div class="row">' +
        b("thread" + i, "Review reply", "primary") +
        (rest.length ? b("later" + i, ico("time") + "Later", "later") : "") +
        "</div></div>" +
        rest
          .map((j) =>
            row(
              "thread" + j,
              face(j),
              list[j].name,
              list[j].subject,
              '<span class="stamp">' + list[j].time + "</span>" + ico("next"),
            ),
          )
          .join("")
      : '<div class="card"><h3>You’re up to date</h3><small>All three replies reviewed.</small></div>') +
    '<div class="bar day"><h2>Up next</h2>' +
    b("see9", "Open diary", "link") +
    "</div>" +
    plan.map(eventRow).join("") +
    row("Overview", sym("chart", "blue"), "Business overview", "Inbox, bookings and payments")
  );
}
function work(v) {
  if (scenario) return variantWork(v);
  const i = v.i,
    p = list[i];
  return (
    '<div class="work">' +
    wave("w" + v.j) +
    '<div class="row">' +
    logo +
    '<b class="grow">' +
    (i ? p.policy : "Pip’s stay") +
    "</b>" +
    tag(i) +
    "</div>" +
    (!i
      ? '<div class="dates"><div><b>Fri 12 Mar</b><small>Arrival</small></div><div></div><b class="stamp">3 nights</b><div></div><div style="text-align:right"><b>Mon 15 Mar</b><small>Collection</small></div></div>'
      : "") +
    b("Knowledge", ico("book") + (i ? p.policy : "5 knowledge matches") + ico("next"), "source") +
    "</div>"
  );
}
function thread(v) {
  let p = list[v.i],
    i = v.i;
  let copy = esc(drafts[i]).replace(
    p.phrase,
    '<mark tabindex="0" role="button" data-a="Knowledge">' + p.phrase + "</mark>",
  );
  return (
    '<div class="row top">' +
    icon("back", "back", "Back") +
    face(i) +
    '<div class="grow"><b>' +
    p.name +
    "</b><small>" +
    p.name.split(" ")[0].toLowerCase() +
    "@example.com</small></div>" +
    icon("Thread options", "dots", "Thread options") +
    "</div>" +
    '<div class="scroll thread"><div class="date">Today, ' +
    p.time +
    '</div><div class="msg"><b class="stamp">' +
    p.subject +
    "</b><p>" +
    p.message +
    "</p></div>" +
    work(v) +
    '<div class="draft"><div class="spread"><h3>' +
    (done[i] ? "Sent reply" : "Draft reply") +
    "</h3>" +
    (done[i]
      ? ico("tick")
      : b("edit", ico(v.edit ? "tick" : "edit") + (v.edit ? "Done" : "Edit"), "edit tiny")) +
    "</div>" +
    (v.edit
      ? '<textarea aria-label="Edit reply" rows="7">' + esc(drafts[i]) + "</textarea>"
      : "<p>" + copy + "</p>") +
    "</div></div>" +
    '<div class="row actions">' +
    (done[i]
      ? '<div class="success">' +
        ico("tick") +
        (i ? "Reply sent" : "Booked in the diary") +
        " · Demo</div>"
      : b("later" + i, "Later", "secondary") +
        b("send", ico("send") + (i ? "Send reply" : "Confirm & send"), "primary")) +
    "</div>"
  );
}
function contacts(crm = false) {
  return [...queue, ...Object.keys(done).map(Number)]
    .map((i) =>
      row(
        (crm ? "person" : "thread") + i,
        face(i),
        list[i].name,
        crm ? list[i].pet : list[i].subject,
        crm ? ico("next") : tag(i),
      ),
    )
    .join("");
}
function page(v) {
  if (scenario) return variantPage(v);
  const p = v.page;
  if (p === "Today") return today(v);
  if (p === "Diary") return schedule(v);
  if (p === "Inbox") return inbox(v);
  return (
    mast() +
    '<h1 class="pageTitle">' +
    p +
    "</h1>" +
    ({
      CRM: contacts(true),
      Money:
        '<div class="card"><small>Outstanding</small><h1>£85.00</h1></div>' +
        row("Invoice", sym("Money", "amber"), "Tom Green", "Willow · Due today", "<b>£85</b>"),
    }[p] || "")
  );
}
const tile = (a, n, t, d) =>
  b(a, sym(n, t) + ico("next", "chev") + "<div><b>" + a + "</b><small>" + d + "</small></div>", "tile");
function more() {
  let other = pin === "CRM" ? "Money" : "CRM";
  return (
    '<div class="tiles">' +
    tile(other, other, "mint", other === "Money" ? "Quotes & invoices" : "Customer records") +
    tile("Knowledge base", "book", "blue", "Saved policies") +
    tile("Concierge", "spark", "purple", "Morning brief") +
    tile("Overview", "chart", "amber", "Business activity") +
    '</div><div class="spread"><h3>Navigation bar</h3><span class="stamp">Fourth tab</span></div><div class="tab">' +
    ["CRM", "Money"]
      .map((s) => b("pin" + s, ico(s) + s + (pin === s ? ico("tick") : ""), pin === s ? "chosen" : ""))
      .join("") +
    '</div><div class="footer">' +
    b("Account", ico("sliders") + "Settings", "link") +
    b("reset", "Reset demo", "link") +
    "</div>"
  );
}
function panel(v) {
  if (scenario) return variantPanel(v);
  let a = v.sheet,
    i = v.i,
    p = list[i],
    title = a,
    inner;
  const extraView = extraPanel(v);
  if (extraView) [title, inner] = extraView;
  if (a === "More") {
    title = "Workspace";
    inner = more();
  }
  if (a === "Account") {
    title = "Settings";
    inner =
      '<div class="row"><span class="initials">JD</span><div><b>Jo Davis</b><small>Willowbrook Kennels · Demo</small></div></div>' +
      row("More", sym("More", "purple"), "Navigation bar", "Choose CRM or Money") +
      row("reset", sym("reset", "blue"), "Reset demo", "Restore the original sample data");
  }
  if (a === "Knowledge") {
    title = "Your knowledge";
    inner =
      "<small>Search from " +
      p.name +
      "’s email</small><p>" +
      (i ? p.subject : "Boarding availability for 12 to 15 March and bringing food from home.") +
      '</p><div class="card"><div class="row">' +
      sym("book", "mint") +
      "<b>" +
      p.policy +
      "</b></div><p>" +
      esc(p.rule).replace(p.phrase, '<mark style="cursor:text">' + p.phrase + "</mark>") +
      "</p><small>" +
      (drafts[i].includes(p.phrase)
        ? done[i]
          ? "Used in the reply"
          : "Used in this draft"
        : "Saved policy") +
      "</small></div>" +
      (i
        ? ""
        : "<h3>Other matches</h3>" +
          ["Boarding hours", "Collection times", "Overnight stays", "What to bring"]
            .map((x, j) => row("policy" + j, "", x, "Kennel handbook"))
            .join(""));
  }
  if (a === "Knowledge base")
    inner = list
      .slice(0, 3)
      .map((p, i) => row("rule" + i, sym("book", "mint"), p.policy, "Kennel handbook"))
      .join("");
  if (a.startsWith("rule")) {
    let p = list[+a.slice(-1)];
    title = p.policy;
    inner = "<p>" + p.rule + "</p>" + b("Knowledge base", "All policies", "link");
  }
  if (a.startsWith("policy")) {
    let j = +a.slice(-1);
    title = ["Boarding hours", "Collection times", "Overnight stays", "What to bring"][j];
    inner =
      "<p>" +
      [
        "Arrivals are between 9 and 11 am on weekdays.",
        "Weekday collection is from 9 am to noon.",
        "Three consecutive nights count as one continuous stay.",
        "Bring your dog’s food, vaccination record and lead.",
      ][j] +
      "</p>" +
      b("Knowledge", "Back to matches", "link");
  }
  if (a.startsWith("event")) {
    let e = plan[+a.slice(-1)];
    title = e[1] + " · " + e[2];
    inner =
      "<small>Today at " +
      e[0] +
      " with " +
      e[3] +
      "</small><p>" +
      e[4] +
      "</p>" +
      b("Diary", "Open diary", "primary");
  }
  if (a === "Brief" || a === "Concierge") {
    title = "Morning brief";
    inner =
      '<div class="row">' +
      logo +
      "<b>Willowbrook Kennels</b></div><p>" +
      (queue.length
        ? "You have " + queue.length + (queue.length === 1 ? " reply" : " replies") + " to review."
        : "Your inbox is up to date.") +
      " " +
      (done[0] ? "Pip’s stay is confirmed." : "A space is on hold for Pip from 12 to 15 March.") +
      "</p><p>Anna is bringing Alfie in at 10:30. Tom is collecting Willow at noon and has £85 due today.</p>" +
      b(
        queue.length ? "thread" + queue[0] : "Diary",
        queue.length ? "Review " + list[queue[0]].name.split(" ")[0] + "’s reply" : "Open diary",
        "primary",
      );
  }
  if (a === "Thread options")
    inner =
      row("person" + i, face(i), p.name, "Customer record") +
      row("Knowledge", sym("book", "mint"), "Your knowledge", p.policy) +
      row("Inbox", sym("Inbox", "blue"), "Inbox", "All conversations");
  if (a.startsWith("person")) {
    let j = +a.slice(-1),
      x = list[j];
    title = x.name;
    inner =
      '<div class="row">' +
      face(j) +
      "<div><b>" +
      x.pet +
      "</b><small>" +
      x.name.split(" ")[0].toLowerCase() +
      "@example.com</small></div></div>" +
      row("thread" + j, sym("Inbox", "blue"), x.subject, "View message");
  }
  if (a === "Overview")
    inner =
      row("Inbox", sym("Inbox", "blue"), "Inbox", queue.length + " awaiting review") +
      row("Diary", sym("Diary", "purple"), "Diary", "2 appointments today") +
      row("Money", sym("Money", "mint"), "Money", "£85 outstanding");
  if (a === "Invoice") {
    title = "Invoice for Tom Green";
    inner = "<p>Willow’s boarding · £85.00</p><small>Due on collection today at noon</small>";
  }
  if (a === "Search")
    inner =
      '<input type="search" aria-label="Search customers" placeholder="Search customers, pets or messages"><div class="results">' +
      contacts() +
      "</div>";
  if (a === "Empty reply") inner = "<p>Write a reply before sending.</p>";
  return (
    '<div class="shade" data-a="close"><div class="sheet" role="dialog" aria-label="' +
    title +
    '" data-a="noop"><div class="grab"></div><div class="bar"><h2>' +
    title +
    "</h2>" +
    icon("close", "close", "Close") +
    "</div>" +
    inner +
    "</div></div>"
  );
}
const root = (v) => el.children[v.j].querySelector(".phone");
function render(v, keep = false) {
  const r = root(v),
    s = r.querySelector(".scroll")?.scrollTop || 0;
  const main =
    v.page === "History"
      ? historyView(v)
      : v.page === "Thread"
        ? thread(v)
        : '<div class="scroll">' + page(v) + "</div>";
  r.innerHTML =
    main +
    (v.sheet ? panel(v) : "") +
    '<nav aria-label="Navigation">' +
    ["Today", "Inbox", "Diary", pin, "More"]
      .map((n) =>
        b(
          n,
          ico(n) + n + (n === "Inbox" && queue.length ? "<sup>" + queue.length + "</sup>" : ""),
          (v.sheet === "More" ? "More" : ["History", "Thread"].includes(v.page) ? "Inbox" : v.page) === n
            ? "on"
            : "",
        ),
      )
      .join("") +
    "</nav>";
  if (keep) r.querySelector(".scroll").scrollTop = s;
  if (v.sheet) {
    r.querySelector(".scroll").inert = true;
    if (v.sheet === "Search") r.querySelector("input").focus();
  }
}
function go(v, p) {
  v.page = p;
  v.sheet = "";
  v.edit = false;
  render(v);
}
function current(e) {
  return views[Array.from(el.children).indexOf(e.target.closest("section"))];
}
el.addEventListener("click", (e) => {
  const a = e.target.closest("[data-a]")?.dataset.a,
    v = current(e);
  if (!a || a === "noop") return;
  if (a === "Switch") {
    if (window.parent !== window && window.parent.pickType) window.parent.pickType();
    else location.href = "../";
    return;
  }
  if (scheduleClick(a, v)) return;
  if (a === "restore") {
    views[v.j] = init(v.j);
    render(views[v.j]);
    return;
  }
  if (a === "reset") return reset();
  if (a === "back") return go(v, v.back);
  if (a === "close" || (a === "More" && v.sheet === "More")) {
    v.sheet = "";
    return render(v, true);
  }
  if (["Today", "Inbox", "Diary", "CRM", "Money"].includes(a)) {
    if (a === "Diary" && v.page === "Today") v.day = 9;
    if (a === "Diary" && v.page === "Thread" && v.i === 0) v.day = 12;
    if (a === "Inbox") v.filter = 0;
    return go(v, a);
  }
  if (a.startsWith("thread")) {
    if (+a.slice(-1) > 2) {
      v.i = +a.slice(-1);
      v.back = v.page === "Thread" || v.page === "History" ? "Inbox" : v.page;
      return go(v, "History");
    }
    if (v.page !== "Thread") v.back = v.page;
    v.i = +a.slice(-1);
    return go(v, "Thread");
  }
  if (a.startsWith("pin")) {
    let old = pin;
    pin = a.slice(3);
    views.forEach((w) => {
      if (w.page === old) w.page = pin;
      render(w, true);
    });
    return;
  }
  if (a === "edit") {
    v.edit = !v.edit;
    render(v, true);
    let t = root(v).querySelector("textarea");
    if (t) t.focus();
    root(v).querySelector(".scroll").scrollTop = 9999;
    return;
  }
  if (a.startsWith("later")) {
    let i = +a.slice(-1);
    queue = queue.filter((j) => j !== i).concat([i]);
    v.page = "Today";
    v.sheet = "";
    v.edit = false;
    views.forEach((w) => render(w, w !== v));
    return;
  }
  if (a === "send" && drafts[v.i].trim()) {
    done[v.i] = true;
    notifyDemo();
    queue = queue.filter((i) => i !== v.i);
    views.forEach((w) => {
      if (w.i === v.i) w.edit = false;
      render(w, true);
    });
    return;
  }
  v.sheet = a === "send" ? "Empty reply" : a;
  render(v, true);
});
el.addEventListener("input", (e) => {
  let v = current(e);
  if (e.target.tagName === "TEXTAREA") drafts[v.i] = e.target.value;
  if (e.target.type === "search") {
    let q = e.target.value.toLowerCase(),
      result = root(v).querySelector(".results");
    result.innerHTML =
      list
        .map((p, i) =>
          (p.name + p.pet + p.subject + p.message).toLowerCase().includes(q)
            ? row("thread" + i, face(i), p.name, p.subject)
            : "",
        )
        .join("") || "<p>No matching messages.</p>";
  }
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape")
    views.forEach((v) => {
      if (v.sheet) {
        v.sheet = "";
        render(v, true);
      }
    });
  if (e.key === "Enter" && e.target.tagName === "MARK") e.target.click();
});

el.addEventListener("change", (e) => {
  if (e.target.name === "kind") {
    const fld = e.target.form.elements.nights;
    fld.disabled = e.target.value === "Meet & greet";
    fld.closest("label").hidden = fld.disabled;
  }
});
el.addEventListener("submit", (e) => {
  e.preventDefault();
  const v = current(e),
    form = e.target,
    data = new FormData(form),
    owner = data.get("owner").trim(),
    name = data.get("pet").trim(),
    time = data.get("at"),
    n = Number(data.get("nights")),
    warn = form.querySelector("small");
  if (!name || !owner) {
    warn.textContent = "Add the dog and owner names.";
    return;
  }
  for (let day = v.day; day < v.day + n; day++)
    if (stays(day).length >= 12) {
      warn.textContent = "No space left on " + shortDate(day);
      return;
    }
  if (n === 0 && agenda(v.day).some((a) => a[2] === "Meet & greet" && a[0] === time)) {
    warn.textContent = "That time is already booked.";
    return;
  }
  extra.push([name, owner, v.day, v.day + n, time]);
  v.sheet = "";
  views.forEach((w) => render(w, w !== v));
});
window.addEventListener("hashchange", route);
window.matchMedia("(min-width:1000px)").addEventListener("change", route);
reset();

function notifyDemo() {
  if (window.parent !== window && typeof window.parent.sampleSync === "function")
    window.parent.sampleSync(!!done[0], sectorKey);
}
function confirmSample() {
  const v = views[0];
  v.i = 0;
  if (!drafts[0].trim()) drafts[0] = list[0].draft;
  go(v, "Thread");
  const submit = root(v).querySelector("button[data-a=send]");
  if (submit) submit.click();
}
