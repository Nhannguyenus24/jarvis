// The core: concentric rings whose spin and glow follow state and sound level.
const COLORS = { offline: "255,107,94", thinking: "255,180,84", approval: "255,180,84" };
const SPEED = { thinking: 3.2, speaking: 1.4, listening: 1.6, ready: 0.7, transcribing: 2 };

export function startReactor(canvas, getState, getLevel) {
  const g = canvas.getContext("2d");
  const still = matchMedia("(prefers-reduced-motion: reduce)");
  let angle = 0, level = 0, last = performance.now();

  function ring(r, width, segments, gap, spin, color, alpha) {
    g.strokeStyle = `rgba(${color},${alpha})`;
    g.lineWidth = width;
    const step = (Math.PI * 2) / segments;
    for (let i = 0; i < segments; i++) {
      g.beginPath();
      g.arc(0, 0, r, spin + i * step + gap / 2, spin + (i + 1) * step - gap / 2);
      g.stroke();
    }
  }

  function draw(now) {
    const dt = Math.min(0.1, (now - last) / 1000);
    last = now;
    const w = canvas.clientWidth, h = canvas.clientHeight, dpr = devicePixelRatio || 1;
    if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
      canvas.width = Math.round(w * dpr);
      canvas.height = Math.round(h * dpr);
    }
    const state = getState();
    const color = COLORS[state] ?? "88,216,255";
    level += (Math.min(1, getLevel()) - level) * 0.25;
    if (!still.matches) angle += dt * 0.35 * (SPEED[state] ?? 0.5);

    g.setTransform(dpr, 0, 0, dpr, (w * dpr) / 2, (h * dpr) / 2);
    g.clearRect(-w / 2, -h / 2, w, h);
    const R = Math.min(w, h) * 0.42;
    if (R > 10) {
      const glow = g.createRadialGradient(0, 0, 0, 0, 0, R * (0.55 + level * 0.4));
      glow.addColorStop(0, `rgba(${color},${0.55 + level * 0.4})`);
      glow.addColorStop(0.3, `rgba(${color},.16)`);
      glow.addColorStop(1, `rgba(${color},0)`);
      g.fillStyle = glow;
      g.fillRect(-R, -R, R * 2, R * 2);

      ring(R, 1, 1, 0, 0, color, 0.3);
      ring(R * 0.95, 5, 72, 0.055, angle * 0.4, color, 0.35);
      ring(R * 0.84, 2, 3, 0.5, -angle, color, 0.8);
      ring(R * 0.76, 9, 4, 0.9, angle * 1.3, color, 0.4);
      ring(R * 0.36, 2, 1, 0, 0, color, 0.8);
      ring(R * 0.28, R * 0.09, 10, 0.16, -angle * 0.6, color, 0.75);

      g.strokeStyle = `rgba(${color},.85)`;
      g.lineWidth = 2;
      for (let i = 0; i < 96; i++) {
        const a = (i / 96) * Math.PI * 2;
        const wave = Math.abs(Math.sin(i * 0.7 + now / 130) * Math.cos(i * 0.31 - now / 210));
        const len = R * (0.02 + level * 0.24 * wave);
        g.beginPath();
        g.moveTo(Math.cos(a) * R * 0.45, Math.sin(a) * R * 0.45);
        g.lineTo(Math.cos(a) * (R * 0.45 + len), Math.sin(a) * (R * 0.45 + len));
        g.stroke();
      }
    }
    requestAnimationFrame(draw);
  }
  requestAnimationFrame(draw);
}
