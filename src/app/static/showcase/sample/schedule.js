// The same sample records drive the inbox and diary.
const earlier = [
  {
    name: "Anna West",
    pet: "Alfie",
    tint: "mint",
    time: "16:42",
    subject: "Meet & greet for Alfie",
    message: "Could I bring Alfie in on Tuesday morning to meet the team?",
    draft:
      "Hi Anna,\n\nWe’ve booked Alfie in for Tuesday 9 March at 10:30. Meet us in the welcome paddock.\n\nThanks, Jo",
    booked: true,
    day: 9,
    when: "Tue 9 Mar · 10:30",
    kind: "Meet & greet",
  },
  {
    name: "Tom Green",
    pet: "Willow",
    tint: "amber",
    time: "14:15",
    subject: "Collecting Willow at noon",
    message: "Can I collect Willow at noon on Tuesday?",
    draft:
      "Hi Tom,\n\nYes, you can collect Willow at noon. We’ll have her ready for you at reception.\n\nThanks, Jo",
    booked: true,
    day: 9,
    when: "Tue 9 Mar · 12:00",
    kind: "Collection",
  },
  {
    name: "Nina Patel",
    pet: "Scout",
    tint: "purple",
    time: "11:30",
    subject: "What to pack for Scout",
    message: "Should I bring a blanket for Scout?",
    draft:
      "Hi Nina,\n\nWe have bedding here. You’re welcome to bring Scout’s own blanket too.\n\nThanks, Jo",
    booked: false,
  },
];
const days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const dt = (n) => new Date(Date.UTC(2027, 2, n, 12));
const fmt = (n, o) => dt(n).toLocaleDateString("en-GB", { ...o, timeZone: "UTC" });
const dateName = (n) => fmt(n, { weekday: "long", day: "numeric", month: "long" });
const shortDate = (n) => fmt(n, { day: "numeric", month: "short" });
const monthName = (n) => fmt(n, { month: "long", year: "numeric" });
const monday = (n) => n - ((dt(n).getUTCDay() + 6) % 7);
const monthStart = (n) => n - dt(n).getUTCDate() + 1;
const isPip = (n) => n >= 12 && n < 15;
const animals = [
  ["Jasper", "Sally Hill", 7, 12],
  ["Ruby", "Eli Jones", 7, 14],
  ["Luna", "Beth King", 8, 16],
  ["Max", "Alex Wood", 9, 18],
  ["Dot", "Ellie Webb", 10, 14],
  ["Oscar", "Henry Cole", 10, 17],
  ["Poppy", "Alex Fox", 11, 16],
  ["Teddy", "Jess Hart", 12, 15],
  ["Willow", "Tom Green", 6, 9],
  ["Pip", "Sam Riley", 12, 15],
  ["Buddy", "Ben Shaw", 11, 17],
];
let extra = [];
function stays(n) {
  return [...animals, ...extra.filter((a) => a[3] > a[2])].filter((a) => n >= a[2] && n < a[3]);
}
const held = (n) => (isPip(n) && !done[0] ? 1 : 0);
function agenda(n) {
  let rows = n === 9 ? plan.map((p, i) => [p[0], p[1], p[2], p[3], "history" + (3 + i)]) : [];
  if (n === 12) rows.push(["13:30", "Rosie", "Meet & greet", "Jack Ellis", "detailsRosie"]);
  for (const [i, a] of [...animals, ...extra].entries()) {
    const [pet, owner, arrival, end, at] = a;
    if (pet === "Willow" && i === 8) continue;
    if (i === 9 && !done[0]) continue;
    let link = i === 9 ? "thread0" : "details" + i;
    if (arrival === n)
      rows.push([
        at || (i === 9 ? "Time TBC" : "09:00"),
        pet,
        end === n ? "Meet & greet" : "Arrival",
        owner,
        link,
      ]);
    if (end === n && end > arrival) rows.push(["11:00", pet, "Collection", owner, link]);
  }
  return rows.sort((a, b) => a[0].localeCompare(b[0]));
}
const booked = (i) => (i === 0 ? !!done[0] : !!list[i].booked);
function states(i) {
  const flags = [];
  if (i < 3 && !done[i]) flags.push(["edit", "Draft ready", "blue"]);
  if (!i && !done[0]) flags.push(["hold", "Space held", "amber"]);
  if (booked(i)) flags.push(["tick", "Booked", "mint"]);
  if (!flags.length) flags.push(["send", "Replied", "sub"]);
  return flags
    .map(([k, l, c]) => '<span style="color:var(--' + c + ')">' + ico(k) + l + "</span>")
    .join("");
}
const mailRows = (items) =>
  items
    .map((i) => {
      const p = list[i];
      return b(
        (i > 2 ? "history" : "thread") + i,
        face(i) +
          '<span class="grow"><span class="spread"><strong>' +
          p.name +
          '</strong><span class="stamp">' +
          p.time +
          '</span></span><span class="subj">' +
          p.subject +
          '</span><span class="states">' +
          states(i) +
          "</span></span>",
        "mail",
      );
    })
    .join("");
function inbox(v) {
  const mail = [0, 1, 2, 3, 4, 5],
    groups = [mail, mail.filter((i) => queue.includes(i)), done[0] ? [] : [0], mail.filter(booked)];
  const f = v.filter;
  const tabs = ["All", "Drafts", "Held", "Booked"]
    .map((t, i) =>
      b("filter" + i, t + " <span>" + groups[i].length + "</span>", i === f ? "selected" : ""),
    )
    .join("");
  let rows = groups[f],
    content = ["Today", "Yesterday"]
      .map((d, j) => {
        let matches = rows.filter((i) => (j ? i > 2 : i < 3));
        return matches.length
          ? '<div class="dategroup"><b>' +
              d +
              "</b><span>" +
              shortDate(9 - j) +
              "</span></div>" +
              mailRows(matches)
          : "";
      })
      .join("");
  return (
    wave("i" + v.j) +
    mast() +
    '<div class="hero mailhero"><h1>Inbox</h1><small>' +
    (queue.length
      ? queue.length + (queue.length === 1 ? " draft" : " drafts") + " ready"
      : "All replies reviewed") +
    '</small></div><div class="mailtabs">' +
    tabs +
    '</div><div class="mailbody">' +
    (content ||
      '<div class="empty"><p>' +
        (f === 2 ? "No spaces on hold." : "No drafts waiting.") +
        "</p>" +
        b("filter0", "Show all messages", "link") +
        "</div>") +
    "</div>"
  );
}
function historyView(v) {
  const p = list[v.i];
  return (
    '<div class="row top">' +
    icon("back", "back", "Back") +
    face(v.i) +
    '<div class="grow"><b>' +
    p.name +
    "</b><small>" +
    p.name.split(" ")[0].toLowerCase() +
    '@example.com</small></div></div><div class="scroll thread"><div class="date">Yesterday, ' +
    p.time +
    '</div><div class="msg"><b class="stamp">' +
    p.subject +
    "</b><p>" +
    p.message +
    "</p></div>" +
    (p.booked
      ? '<div class="work historic"><div class="row">' +
        logo +
        '<b class="grow">' +
        p.kind +
        '</b><span class="tag" style="color:var(--mint)">' +
        ico("tick") +
        "Booked</span></div><p>" +
        p.when +
        "</p>" +
        b("see" + p.day, ico("Diary") + "View in diary", "source") +
        "</div>"
      : "<br>") +
    '<div class="draft"><div class="spread"><h3>Sent reply</h3>' +
    ico("tick") +
    "</div><p>" +
    p.draft +
    "</p></div></div>"
  );
}
function dayBtn(v, n, grid = false) {
  let count = agenda(n).length || stays(n).length;
  let style =
    "cell" +
    (n === v.day ? " picked" : "") +
    (n === 9 ? " now" : "") +
    (held(n) ? " hasHold" : "") +
    (count ? " busy" : "");
  return b(
    "day:" + n,
    (grid ? "" : "<span>" + days[n - monday(n)] + "</span>") +
      "<b>" +
      dt(n).getUTCDate() +
      "</b><i></i>",
    style,
    dateName(n) + (n === 9 ? ", today" : "") + (held(n) ? ", space held" : ""),
  );
}
function monthSheet(v) {
  let first = v.month,
    daysCount = monthStart(first + 32) - first,
    shift = first - monday(first);
  return (
    '<div class="spread monthhead">' +
    icon("month-", "back", "Previous month") +
    "<h3>" +
    monthName(first) +
    "</h3>" +
    icon("month+", "next", "Next month") +
    '</div><div class="monthgrid">' +
    days.map((x) => "<span>" + x + "</span>").join("") +
    "<div></div>".repeat(shift) +
    Array.from({ length: daysCount }, (_, i) => dayBtn(v, first + i, true)).join("") +
    "</div>" +
    b("day:9", "Back to today", "primary")
  );
}
function capacity(n) {
  let used = stays(n).length,
    h = held(n),
    filled = used - h;
  return b(
    "Occupancy",
    '<div class="spread"><h3>Overnight stays</h3><span><b>' +
      used +
      '</b> / 12 spaces</span></div><div class="segments">' +
      Array.from(
        { length: 12 },
        (_, j) => '<i class="' + (j < filled ? "solid" : j < used ? "reserved" : "") + '"></i>',
      ).join("") +
      '</div><div class="legend"><span>' +
      filled +
      " booked</span><span>" +
      h +
      " held</span><span>" +
      (12 - used) +
      " free</span></div>",
    "occupancy card",
  );
}
function schedule(v) {
  const n = v.day,
    week = monday(n),
    events = agenda(n);
  const weekTabs =
    '<div class="week">' + Array.from({ length: 7 }, (_, i) => dayBtn(v, week + i)).join("") + "</div>";
  const hero =
    wave("c" + v.j) +
    mast() +
    '<div class="hero dhero"><h1>Diary</h1>' +
    b("Calendar", monthName(n) + ico("down"), "monthlink") +
    "</div>";
  const controls =
    '<div class="spread tools"><div class="row">' +
    icon("week-", "back", "Previous week") +
    b("day:9", "Today", "todaybtn") +
    icon("week+", "next", "Next week") +
    "</div>" +
    b("Add booking", ico("plus") + "Add booking", "add") +
    "</div>";
  const pip = held(n)
    ? b(
        "thread0",
        '<span class="symbol">' +
          ico("hold") +
          '</span><span class="grow"><strong>Pip · Space held</strong><small>Sam Riley · 12 to 15 Mar</small></span><span class="review">Review ' +
          ico("next") +
          "</span>",
        "holdrow",
      )
    : "";
  return (
    hero +
    controls +
    weekTabs +
    capacity(n) +
    '<div class="spread dayhead"><h2>' +
    dateName(n) +
    "</h2>" +
    b("Calendar", ico("Diary"), "icon", "Open month") +
    "</div>" +
    pip +
    (events.length
      ? '<div class="agenda">' +
        events
          .map(([at, x, y, z, a]) =>
            b(
              a,
              '<span class="clock">' +
                at +
                '</span><span class="rail"><i></i></span><span class="grow"><b>' +
                esc(x) +
                " · " +
                y +
                "</b><small>" +
                esc(z) +
                "</small></span>" +
                ico("next"),
              "appt " + (y === "Arrival" ? "arrive" : y === "Collection" ? "leave" : "meet"),
            ),
          )
          .join("") +
        "</div>"
      : !pip
        ? '<div class="empty">No arrivals, collections or visits.</div>'
        : "")
  );
}
function bookingForm(v) {
  return (
    "<small>" +
    dateName(v.day) +
    ' · Sample diary</small><form class="bookform"><label>Booking type<select name="kind"><option>Overnight stay</option><option>Meet & greet</option></select></label><label>Dog’s name<input name="pet" required maxlength="25" placeholder="e.g. Archie"></label><label>Owner<input name="owner" maxlength="40" required placeholder="e.g. Jamie Hill"></label><div class="row"><label>Start time<input name="at" type="time" required value="10:00"></label><label>Nights<input name="nights" type="number" value="1" min="1" max="28" required></label></div><small role="alert"></small><button class="primary" type="submit">Add to sample diary</button></form>'
  );
}
function extraPanel(v) {
  const a = v.sheet;
  if (a === "Calendar") return ["Choose a date", monthSheet(v)];
  if (a === "Add booking") return [a, bookingForm(v)];
  if (a === "Occupancy") {
    let rows = stays(v.day)
      .map((x) => {
        let i = [...animals, ...extra].indexOf(x);
        return row(
          i === 9 ? "thread0" : "details" + i,
          "",
          esc(x[0]),
          esc(x[1]),
          i === 9 ? tag(0) : '<span class="tag" style="color:var(--mint)">Booked</span>',
        );
      })
      .join("");
    return [
      "Overnight stays",
      "<small>" + dateName(v.day) + "</small>" + (rows || "<p>All 12 spaces are free.</p>"),
    ];
  }
  if (a === "detailsRosie")
    return [
      "Rosie · Meet & greet",
      "<p>Jack Ellis</p><small>Friday, 12 March · 13:30</small><p>30 minutes in the welcome paddock.</p>",
    ];
  if (a.startsWith("details")) {
    let [name, owner, start, end, time] = [...animals, ...extra][Number(a.slice(7))];
    return [
      esc(name),
      "<small>" +
        esc(owner) +
        "</small><p>" +
        (start === end
          ? "Meet & greet · " + shortDate(start) + " at " + time
          : "Arrival · " +
            shortDate(start) +
            " at " +
            (time || "09:00") +
            "<br>Collection · " +
            shortDate(end) +
            " at 11:00") +
        '</p><div class="success">' +
        ico("tick") +
        "Confirmed · Demo</div>",
    ];
  }
}
function scheduleClick(a, v) {
  if (a.startsWith("filter")) {
    v.filter = Number(a.slice(-1));
    render(v);
    return true;
  }
  if (a.startsWith("history")) {
    v.back = v.page;
    v.i = +a.slice(-1);
    go(v, "History");
    return true;
  }
  if (a.startsWith("day:") || a.startsWith("see") || a.startsWith("week")) {
    v.day = a.startsWith("week")
      ? v.day + (a === "week+" ? 7 : -7)
      : Number(a.replace(/^(day:|see)/, ""));
    go(v, "Diary");
    return true;
  }
  if (a === "Calendar") v.month = monthStart(v.day);
  if (a === "month+" || a === "month-") {
    v.month = monthStart(v.month + (a === "month+" ? 32 : -1));
    render(v, true);
    return true;
  }
  return false;
}
