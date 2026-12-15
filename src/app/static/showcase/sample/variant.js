// Short, single-enquiry phone previews for the additional business types.
const sectorKey = window.frameElement.dataset.business;
const scenario =
  sectorKey !== "kennels" && Object.hasOwn(sectors, sectorKey) ? sectors[sectorKey] : null;
function profileSetup() {
  if (!scenario) return;
  let x = scenario;
  list[0] = {
    name: x.person,
    subject: x.subject,
    pet: x.task,
    time: "09:18",
    short: x.when,
    tint: "blue",
    status: "Slot held",
    message: x.message,
    policy: x.policy,
    rule: x.rule,
    phrase: x.phrase,
    draft: replyFor(x),
    summary: x.message,
  };
}
function variantWork(v) {
  const x = scenario;
  return (
    '<div class="work">' +
    wave("p" + v.j) +
    '<div class="row">' +
    logo +
    '<b class="grow">' +
    x.task +
    "</b>" +
    tag(0) +
    '</div><div class="dates"><div><b>' +
    x.date +
    '</b><small>Date</small></div><div></div><b class="stamp">' +
    x.span +
    '</b><div></div><div style="text-align:right"><b>' +
    x.when +
    "</b><small>Time</small></div></div>" +
    b("Knowledge", ico("book") + x.policy + ico("next"), "source") +
    "</div>"
  );
}
function variantPage(v) {
  const x = scenario;
  const base =
    wave("b" + v.j) +
    '<div class="mast"><div class="row">' +
    logo +
    '<b class="biz">' +
    x.company +
    "</b></div>" +
    b("Switch", ico("More"), "icon", "Change business") +
    '</div><div class="hero"><h1>' +
    v.page +
    "</h1><small>Tuesday, 9 March</small></div>";
  const line = row("thread0", face(0), x.person, x.subject, tag(0));
  const block =
    '<div class="card feature"><div class="row">' +
    face(0) +
    '<div class="grow"><h3>' +
    x.person +
    "</h3><small>" +
    x.task +
    "</small></div>" +
    tag(0) +
    '</div><p class="summary">' +
    x.message +
    '</p><div class="row">' +
    b("thread0", done[0] ? "View reply" : "Review reply", "primary") +
    "</div></div>";
  if (v.page === "Diary")
    return (
      base +
      '<div class="bar"><h2>' +
      x.date.replace("Mar", "March") +
      "</h2>" +
      tag(0) +
      "</div>" +
      variantWork(v) +
      line +
      '<p class="summary">' +
      (done[0] ? "Confirmed in the sample diary." : x.availability) +
      "</p>" +
      b("thread0", done[0] ? "View conversation" : "Review reply", "link")
    );
  if (v.page === "CRM")
    return (
      base +
      '<div class="card"><div class="row">' +
      face(0) +
      '<div class="grow"><h3>' +
      x.person +
      "</h3><small>" +
      x.person.split(" ")[0].toLowerCase() +
      '@example.com</small></div></div></div><div class="bar day"><h2>Booking</h2></div>' +
      line +
      row("Diary", sym("Diary", "purple"), x.task, x.date + " · " + x.when)
    );
  if (v.page === "Inbox")
    return (
      base +
      '<div class="bar"><h2>' +
      (done[0] ? "Booked" : "Drafts ready") +
      '</h2><b class="num">1</b></div>' +
      line +
      '<p class="summary">' +
      x.message +
      "</p>" +
      b("thread0", done[0] ? "Open thread" : "Review reply", "link")
    );
  return (
    base +
    '<div class="bar"><h2>' +
    (done[0] ? "Confirmed today" : "Needs you") +
    "</h2></div>" +
    block +
    '<div class="bar day"><h2>Diary</h2></div>' +
    row("Diary", sym("Diary", "blue"), x.task, x.date + " · " + x.when)
  );
}
function variantPanel(v) {
  const x = scenario;
  let a = v.sheet,
    title = "Workspace",
    inner =
      row("CRM", sym("CRM", "purple"), "Customer record", x.person) +
      row("Knowledge", sym("book", "mint"), "Your knowledge", x.policy) +
      row("Switch", sym("More", "blue"), "Change business", x.name) +
      b("reset", "Restart example", "link");
  if (a === "Knowledge") {
    title = "Your knowledge";
    inner =
      "<small>Matched from " +
      x.person.split(" ")[0] +
      "’s message</small><p>" +
      x.message +
      '</p><div class="card"><div class="row">' +
      sym("book", "mint") +
      "<b>" +
      x.policy +
      "</b></div><p>" +
      esc(x.rule).replace(x.phrase, '<mark style="cursor:text">' + x.phrase + "</mark>") +
      "</p><small>" +
      (drafts[0].includes(x.phrase) ? "Used in the reply" : "Saved policy") +
      "</small></div>";
  }
  if (a === "Empty reply") {
    title = "Empty reply";
    inner = "<p>Write a reply before sending.</p>";
  }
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
