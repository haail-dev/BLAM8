// Decorative only. A thread fragment can be replaced while its page stays open.
(() => {
  if (!window.customElements || !window.ResizeObserver || !window.IntersectionObserver) return;

  const reduce = matchMedia("(prefers-reduced-motion: reduce)");
  const { sin, cos, PI } = Math;
  const turn = 2 * PI;
  const smooth = x => x <= 0 ? 0 : x >= 1 ? 1 : x * x * (3 - 2 * x);
  const envelope = new Path2D("M-11 -7H11V7H-11Z M-11 -7L0 1L11 -7 M-11 7L-4 -2 M11 7L4 -2");
  const plane = new Path2D("M-11 -2L11 -9L4 10L-1 3Z M-1 3L11 -9");
  const calendar = new Path2D("M-9 -7H9V9H-9Z M-9 -2H9 M-5 -9V-5 M5 -9V-5 M-3 3L-1 5L4 0");

  function paint(ctx, width, height, mode, caption, time) {
    const welcome = mode === "welcome";
    const thread = mode === "conversation";
    const diary = mode === "diary" || mode === "requirements";
    const phase = time * turn / (welcome ? 8000 : 12000);
    // Keep both icons visible even when the date occupies half a phone header.
    const changeAt = welcome ? .5 : (1 + caption / width) / 2;
    const amplitude = height * (welcome ? .23 : .30);
    const ribbon = ctx.createLinearGradient(0, 0, width, 0);
    ribbon.addColorStop(0, "#ff62c0");
    ribbon.addColorStop(welcome ? .2 : .39, "#ff75cc");
    ribbon.addColorStop(.55, "#b789ff");
    ribbon.addColorStop(.72, "#66adff");
    ribbon.addColorStop(.93, "#74e3ff");
    ribbon.addColorStop(1, "#509dff");

    ctx.clearRect(0, 0, width, height);
    ctx.save();
    ctx.globalCompositeOperation = "lighter";
    ctx.fillStyle = ctx.strokeStyle = ribbon;
    for (let i = 0; i < (welcome ? 114 : 56); i++) {
      const x = width * ((i * .618) % 1) + 4 * cos(phase + i);
      const y = height * (.5 + .42 * sin(71 * i) + .045 * sin(phase + i));
      ctx.globalAlpha = .25 + .19 * cos(phase * 2 + i);
      ctx.fillRect(x, y, i % 3 ? 1 : 1.6, 1.2);
    }

    for (const back of [true, false]) {
      // Sample each fold once and interpolate the fine strands between its edges.
      function fold(u) {
        const q = turn * u * (welcome ? 1.22 : 1.13) - phase + (welcome ? .21 : 2.6);
        const bend = .17 * sin(3.7 * u + phase) + .095 * cos(11 * u - 2 * phase);
        const arc = back
          ? -.67 * sin(q + .76 + .48 * cos(phase + 3 * u)) + .14 * cos(2 * q + phase)
          : .67 * sin(q) + .15 * sin(2 * q + phase + .38);
        const twist = cos(5.7 * u - (back ? 4 : 2) * phase / 3 + (back ? 1.73 : .63));
        const scale = amplitude * (welcome ? 1 : .18 + .82 * smooth(u / .25));
        const y = height / 2 + scale * (arc + bend + (welcome ? 0 : .5 - u * .95));
        return [y, scale * .41 * twist * (1 + .25 * sin(5.5 * u + phase))];
      }
      const segments = Math.min(120, Math.ceil(width / 4));
      const points = Array.from({length: segments + 1}, (_, i) => fold(i / segments));
      const stroke = (edge, thickness, opacity) => {
        ctx.lineWidth = thickness;
        ctx.globalAlpha = opacity * (back ? .69 : 1);
        ctx.beginPath();
        points.forEach(([y, spread], i) => ctx.lineTo(width * i / segments, y + edge * spread));
        ctx.stroke();
      };
      ctx.strokeStyle = ribbon;
      stroke(0, amplitude * 1.35, .036);
      stroke(0, amplitude * .84, .075);
      for (let i = 0; i <= 18; i++) {
        const v = i / 18;
        stroke(2 * v - 1, .72, .09 + .35 * (1 - v) ** 5 + .19 * v ** 9);
      }

      // Lights follow the same curves. At Welcome the change happens behind the B.
      const count = welcome ? 4 : 2;
      for (let i = back ? 1 : 0; i < count; i += 2) {
        const u = ((phase / turn + .17 + i / count) % 1) * 1.2 - .1;
        if (u <= 0 || u >= 1) continue;
        const x = width * u;
        const [mid, spread] = fold(u);
        const y = mid + (back ? spread : -spread);
        const visibility = smooth(u / .09) * smooth((1 - u) / .09);
        const colour = u < .48 ? "#ff8cdb" : "#82dcff";
        const glow = ctx.createRadialGradient(x, y, 0, x, y, 11);
        glow.addColorStop(0, "white");
        glow.addColorStop(.18, colour);
        glow.addColorStop(1, colour + "00");
        ctx.globalAlpha = .63 * visibility;
        ctx.fillStyle = glow;
        ctx.fillRect(x - 11, y - 11, 22, 22);
        ctx.fillStyle = "white";
        ctx.fillRect(x - 1, y - 1, 2, 2);

        if (thread || height < 44) continue;
        const clear = welcome ? smooth((Math.abs(u - .5) - .12) / .07)
          : smooth((x - caption - 8) / 22);
        const morph = diary ? 1 : smooth(Math.abs(u - changeAt) / .055);
        const size = welcome ? 1 : .77;
        ctx.save();
        ctx.globalAlpha = .58 * clear * visibility * morph;
        const baseline = y + (back ? 1 : -1) * (welcome ? 17 : 11);
        ctx.translate(x, Math.min(height - 10, Math.max(10, baseline)));
        ctx.rotate(.14 * sin(phase + u * turn));
        ctx.scale(size, size);
        ctx.strokeStyle = colour;
        ctx.lineWidth = 1.35;
        ctx.lineJoin = ctx.lineCap = "round";
        ctx.stroke(diary ? calendar : u < changeAt ? envelope : plane);
        ctx.restore();
      }
    }
    if (caption) {
      // Keep moving highlights dim until they have cleared the actual label.
      const mask = ctx.createLinearGradient(0, 0, caption + 42, 0);
      mask.addColorStop(0, "transparent");
      mask.addColorStop(.45 * caption / (caption + 42), "rgba(0,0,0,.17)");
      mask.addColorStop(caption / (caption + 42), "rgba(0,0,0,.32)");
      mask.addColorStop(1, "black");
      ctx.globalAlpha = 1;
      ctx.globalCompositeOperation = "destination-in";
      ctx.fillStyle = mask;
      ctx.fillRect(0, 0, width, height);
    }
    ctx.restore();
  }

  class Ribbon extends HTMLElement {
    connectedCallback() {
      const canvas = document.createElement("canvas");
      const ctx = canvas.getContext("2d");
      if (!ctx) return;
      canvas.style.cssText = "display:block;width:100%;height:100%";
      this.replaceChildren(canvas);
      const mode = document.body.dataset.workspace || "welcome";
      const label = this.parentElement.querySelector(".workspace-meta > span");
      let visible = false, frame, last, width, height, caption;
      const draw = time => {
        if (last == null || time - last >= 1000 / 24) {
          paint(ctx, width, height, mode, caption, time);
          last = time;
        }
        if (!reduce.matches) frame = requestAnimationFrame(draw);
      };
      const refresh = () => {
        cancelAnimationFrame(frame);
        if (!this.isConnected || !visible || document.hidden || !this.clientWidth || !this.clientHeight) return;
        width = this.clientWidth;
        height = this.clientHeight;
        caption = label ? label.offsetLeft + label.offsetWidth : 0;
        const ratio = Math.min(devicePixelRatio, 2);
        canvas.width = Math.round(width * ratio);
        canvas.height = Math.round(height * ratio);
        ctx.scale(ratio, ratio);
        last = null;
        draw(reduce.matches ? 2200 : performance.now());
      };
      const resize = new ResizeObserver(refresh);
      resize.observe(this);
      if (label) resize.observe(label);
      const intersection = new IntersectionObserver(([entry]) => {
        visible = entry.isIntersecting;
        refresh();
      });
      intersection.observe(this);
      document.addEventListener("visibilitychange", refresh);
      reduce.addEventListener("change", refresh);
      this.cleanup = () => {
        cancelAnimationFrame(frame);
        resize.disconnect();
        intersection.disconnect();
        document.removeEventListener("visibilitychange", refresh);
        reduce.removeEventListener("change", refresh);
      };
    }
    disconnectedCallback() {
      this.cleanup?.();
    }
  }
  customElements.define("blam8-ribbon", Ribbon);
})();
