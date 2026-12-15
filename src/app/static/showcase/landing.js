(() => {
  const $ = (s) => document.querySelector(s),
    all = (s) => [...document.querySelectorAll(s)];
  const picker = $("#choices"),
    player = $(".reel video"),
    toggle = $("#hamburger"),
    frame = $(".display iframe"),
    reel = $(".reel");
  // Keep the floating help launcher clear of the phone controls on narrow screens.
  if ("IntersectionObserver" in window) {
    new IntersectionObserver(([entry]) => {
      document.body.classList.toggle("demo-visible", entry.isIntersecting);
    }).observe($("#demo"));
  }
  let key = "",
    x,
    current = 0,
    sampleBooked = false;
  function menu(open) {
    toggle.setAttribute("aria-expanded", String(open));
    $("#nav").classList.toggle("open", open);
  }
  toggle.onclick = () => menu(toggle.getAttribute("aria-expanded") !== "true");
  document.addEventListener("click", (e) => {
    if (!e.target.closest("#hamburger")) menu(false);
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      menu(false);
      if (!reel.hidden && !picker.open) stopFilm();
    }
  });
  const svg = (n) => '<svg><use href="#' + n + '"/></svg>';
  const pict = (d) => '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="' + d + '"/></svg>';
  const play = '<span class="play">' + svg("play") + "</span>";
  function pickType() {
    if (!reel.hidden) player.pause();
    picker.showModal();
    const selected = $('#options [aria-pressed="true"]');
    selected?.focus({ preventScroll: true });
    selected?.scrollIntoView({ block: "nearest", behavior: "instant" });
  }
  all("[data-pick]").forEach((b) => (b.onclick = pickType));
  $("#cancel").onclick = () => picker.close();
  picker.onclick = (e) => {
    const r = picker.getBoundingClientRect();
    if (
      e.target === picker &&
      (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom)
    )
      picker.close();
  };
  $("#options").innerHTML = Object.entries(sectors)
    .map(
      ([k, s]) =>
        '<button data-sector="' +
        k +
        '"><span>' +
        pict(s.icon) +
        "</span>" +
        s.name +
        (s.film ? play : "") +
        '<span class="checked">' +
        svg("check") +
        "</span></button>",
    )
    .join("");
  function alignDemo() {
    const phone = $("#demo"),
      r = phone.getBoundingClientRect();
    if (r.top < 0 || r.bottom > innerHeight)
      phone.scrollIntoView({ block: r.height > innerHeight ? "start" : "center" });
  }
  function selectBusiness(value) {
    const url = new URL(location.href);
    if (value === key && url.searchParams.get("business") === value) return;
    url.searchParams.set("business", value);
    url.hash = "";
    history.pushState(null, "", url);
    previousPath = location.search;
    loadBusiness();
  }
  all("[data-sector]").forEach(
    (b) =>
      (b.onclick = () => {
        picker.close();
        selectBusiness(b.dataset.sector);
        if (window.innerWidth <= 750) window.scrollTo({ top: 0 });
        else $("#demo").scrollIntoView({ block: "nearest" });
      }),
  );
  function stopFilm() {
    player.pause();
    player.removeAttribute("src");
    player.replaceChildren();
    player.load();
    reel.hidden = true;
    frame.hidden = false;
    $("#mode").textContent = "Interactive sample";
    $("#restart").textContent = "Start again";
  }
  function watch() {
    if (!x.film) {
      $("#how").scrollIntoView({ block: "start" });
      step(0);
      return;
    }
    if (reel.hidden) {
      frame.hidden = true;
      reel.hidden = false;
      player.innerHTML =
        '<track kind="captions" label="English" srclang="en" src="/static/showcase/' + x.film + '.vtt">';
      player.src = "/static/showcase/" + x.film + ".mp4";
      $("#mode").textContent = "38-second video";
      $("#restart").textContent = "Try the demo";
    }
    alignDemo();
    player.play().catch(() => {});
  }
  all("[data-watch]").forEach((b) => (b.onclick = watch));
  player.onended = () => {
    $("#restart").focus({ preventScroll: true });
  };
  $("#return").onclick = stopFilm;
  $("#restart").onclick = () => {
    if (!reel.hidden) stopFilm();
    else resetPhone();
  };
  function resetPhone() {
    sampleBooked = false;
    frame.dataset.business = key;
    frame.srcdoc = "<!doctype html>" + $("#sample-page").innerHTML;
    frame.title = x.name + " · interactive sample booking";
    step(0);
  }
  function sampleSync(value, from) {
    if (from !== key) return;
    sampleBooked = value;
    if (current === 2 || current === 0) step(current);
  }
  function step(j) {
    current = j;
    all("[data-step]").forEach((btn, i) => btn.setAttribute("aria-pressed", i === j));
    const atStay = key === "kennels",
      first = x.person.split(" ")[0];
    const mark = (s) => s.replace(x.phrase, "<strong>" + x.phrase + "</strong>");
    const held = sampleBooked
      ? "<strong>Confirmed</strong>"
      : '<span class="tag">' + svg("calendar") + (atStay ? "Space held" : "Slot held") + "</span>";
    const spot = $(".spot");
    const booked = "<p>" + x.confirmation + "</p>";
    if (j === 0)
      spot.innerHTML =
        '<div class="spread"><h3>' +
        x.task +
        "</h3>" +
        held +
        '</div><div class="spread slot"><div><b>' +
        x.date +
        "</b><small>" +
        (atStay ? "Arrival" : "Date") +
        "</small></div><i></i><small>" +
        x.span +
        "</small><i></i><div><b>" +
        x.when +
        "</b><small>" +
        (atStay ? "Collection" : "Time") +
        "</small></div></div>" +
        (sampleBooked ? "<p>" + x.confirmation + "</p>" : "<p>" + x.availability + "</p>");
    if (j === 1)
      spot.innerHTML =
        "<small>Saved knowledge · " +
        x.company +
        '</small><h3 style="margin-top:7px">' +
        x.policy +
        "</h3><p>" +
        mark(x.rule) +
        '</p><div style="margin-top:19px;border-top:1px solid var(--line);padding-top:18px"><small>In ' +
        first +
        "’s reply</small><p>“" +
        mark(x.answer) +
        "”</p></div>";
    if (j === 2 && !sampleBooked) {
      spot.innerHTML =
        "<small>Draft reply to " +
        x.person +
        "</small><p>Hi " +
        first +
        ",</p><p>" +
        x.confirmation +
        " " +
        mark(x.answer) +
        "</p><p>Thanks, " +
        x.sender +
        '</p><button class="btn primary" id="simulate">' +
        svg("send") +
        'Confirm &amp; send</button><small style="text-align:center;margin-top:10px">Sample only. No email will be sent.</small>';
      $("#simulate").onclick = () => {
        if (!reel.hidden) stopFilm();
        frame.contentWindow.confirmSample?.();
      };
    } else if (j === 2) {
      spot.innerHTML =
        '<div class="spread"><h3>' +
        x.task +
        "</h3><strong>Confirmed</strong></div>" +
        booked +
        "<p><small>" +
        x.person +
        ' · Reply approved</small></p><button class="btn ghost" id="repeat">' +
        svg("again") +
        "Try again</button>";
      $("#repeat").onclick = () => {
        stopFilm();
        resetPhone();
      };
    }
  }
  function loadBusiness() {
    let type = new URLSearchParams(location.search).get("business");
    const specific = Object.hasOwn(sectors, type);
    key = specific ? type : "kennels";
    x = sectors[key];
    window.Blam8LandingChat?.select(key, specific, selectBusiness);
    stopFilm();
    document.title = specific
      ? "BLAM8 for " + x.category + " | From enquiry " + x.headline
      : "BLAM8 | From enquiry to booking";
    $("#choice").textContent = x.name;
    $("#tradeIcon").innerHTML = pict(x.icon);
    $("#business").setAttribute("aria-label", "Choose business type, currently " + x.name);
    all("[data-sector]").forEach((b) => b.setAttribute("aria-pressed", b.dataset.sector === key));
    $(".copy .kicker").innerHTML =
      svg("spark") + "AI front desk for " + (specific ? x.category : "service businesses");
    $("#headline em").textContent = specific ? x.headline : "to booking.";
    $(".copy p").textContent = specific
      ? x.benefit
      : "BLAM8 checks your diary, holds the space and prepares a reply using your prices and policies. Review and confirm in one tap.";
    $(".buttons [data-watch]").innerHTML = x.film
      ? play + 'Watch demo <span class="runtime">38s</span>'
      : svg("spark") + "Try example";
    $(".intro p").textContent = "“" + x.message + "”";
    $(".intro .kicker").textContent = x.name + " · Sample enquiry";
    $('[data-step="0"]').innerHTML = svg("calendar") + x.check;
    $('[data-step="1"]').innerHTML = svg("book") + x.lookup;
    $(".film").innerHTML = x.film ? play + "Watch the 38-second demo" : "";
    $(".film").hidden = !x.film;
    $("#examples .kicker").textContent = x.name;
    $("#examples h2").textContent = x.extra;
    $("#examples p").textContent = x.detail;
    resetPhone();
  }
  all("[data-step]").forEach((btn, i) => (btn.onclick = () => step(i)));
  let previousPath = location.search;
  addEventListener("popstate", () => {
    if (previousPath !== location.search) {
      previousPath = location.search;
      loadBusiness();
    }
  });
  window.pickType = pickType;
  window.sampleSync = sampleSync;
  loadBusiness();
  const canvas = $("#silk"),
    ctx = canvas.getContext("2d");
  function silk() {
    const w = canvas.offsetWidth,
      h = canvas.offsetHeight,
      d = Math.min(2, Math.max(1.3, window.devicePixelRatio));
    canvas.width = w * d;
    canvas.height = h * d;
    ctx.scale(d, d);
    const mobile = w <= 750;
    let seed = 271;
    const rand = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
    const fade = (x) => (mobile ? 1 : Math.min(1, Math.max(0.03, (x - 0.25) * 3.6)));
    function trail(x, t, j) {
      if (mobile)
        return j === 0
          ? 0.32 + 0.16 * Math.sin(6 * x - 0.8 + t * 1.1) + 0.06 * t
          : 0.48 + 0.16 * Math.sin(6 * x + 2.3 + t) + 0.15 * t;
      if (j === 0)
        return (
          0.82 +
          0.125 * Math.sin(8.5 * x - 0.4 + t * 1.8) -
          0.4 * x +
          0.085 * t -
          0.07 * Math.sin(14 * x - 0.3 + t * 2)
        );
      if (j === 1)
        return (
          0.72 +
          0.14 * Math.sin(8.4 * x - 1.3 - 1.1 * t) -
          0.38 * x +
          0.11 * t +
          0.07 * Math.sin(18 * x + 1 + t)
        );
      return (
        0.84 - 0.05 * Math.sin(12 * x + 3 * t) - 0.5 * x + 0.22 * t - 0.12 * Math.cos(8 * x - 3 * t)
      );
    }
    let grad = ctx.createLinearGradient(0, 0, w, 0);
    [
      [0, "#684ee7"],
      [0.28, "#4e5ee2"],
      [0.48, "#549fff"],
      [0.59, "#7edbff"],
      [0.73, "#5984fc"],
      [0.85, "#aa85fe"],
      [1, "#995dff"],
    ].forEach(([p, c]) => grad.addColorStop(p, c));
    function path(j, t) {
      ctx.beginPath();
      for (let i = 0; i <= 280; i++) {
        let x = i / 280,
          y = h * trail(x, t, j);
        if (i === 0) ctx.moveTo(0, y);
        else ctx.lineTo(w * x, y);
      }
    }
    ctx.globalCompositeOperation = "lighter";
    ctx.strokeStyle = grad;
    for (let j = 0; j < 3; j++) {
      ctx.save();
      ctx.filter = "blur(27px)";
      ctx.lineWidth = 36;
      ctx.globalAlpha = [0.29, 0.18, 0.09][j];
      path(j, 0.36);
      ctx.stroke();
      ctx.restore();
      for (let i = 0; i <= 67; i++) {
        let t = i / 67;
        path(j, t);
        ctx.lineWidth = i % 13 === 0 ? 1 : 0.57;
        ctx.globalAlpha = (0.045 + 0.27 * (1 - t) ** 4 + 0.14 * t ** 6) * [1, 0.7, 0.36][j];
        ctx.stroke();
      }
    }
    for (let i = 0; i < 2550; i++) {
      let x = rand(),
        y = rand(),
        r = rand() ** 3;
      if (i > 870) y = trail(x, rand(), Math.floor(rand() * 2)) + (rand() - 0.5) * 0.15;
      ctx.globalAlpha = (0.1 + 0.67 * r) * fade(x);
      ctx.fillStyle = x > 0.8 ? "#cbaaff" : "#87c7ff";
      ctx.beginPath();
      ctx.arc(w * x, h * y, 0.2 + 0.85 * r, 0, Math.PI * 2);
      ctx.fill();
      if (r > 0.95) {
        let m = ctx.createRadialGradient(w * x, h * y, 0, w * x, h * y, 7);
        m.addColorStop(0, "#85b4ff77");
        m.addColorStop(1, "#85b4ff00");
        ctx.fillStyle = m;
        ctx.fillRect(w * x - 7, h * y - 7, 14, 14);
      }
    }
    ctx.globalCompositeOperation = "destination-in";
    ctx.globalAlpha = 1;
    if (!mobile) {
      let mask = ctx.createLinearGradient(0, 0, w, 0);
      [
        [0, 0.5],
        [0.12, 0.28],
        [0.32, 0.09],
        [0.45, 0.33],
        [0.56, 1],
        [1, 0.95],
      ].forEach(([p, a]) => mask.addColorStop(p, "rgba(0,0,0," + a + ")"));
      ctx.fillStyle = mask;
      ctx.fillRect(0, 0, w, h);
    }
    const maskY = ctx.createLinearGradient(0, 0, 0, h);
    [
      [0, 0],
      [0.17, 0.95],
      [0.63, 1],
      [0.87, 0.9],
      [1, 0],
    ].forEach(([p, a]) => maskY.addColorStop(p, "rgba(0,0,0," + a + ")"));
    ctx.fillStyle = maskY;
    ctx.fillRect(0, 0, w, h);
  }
  new ResizeObserver(silk).observe(canvas);
})();
