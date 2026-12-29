// Draw the welcome illustration locally. Each thread follows a different
// cross-section of a twisted ribbon. No network request or animation loop.
export function paint(canvas) {
  const ctx = canvas.getContext("2d");
  ctx.scale(2.5, 2.5);
  const grad = ctx.createLinearGradient(16, 0, 384, 0);
  ["#ffb35a", "#ff8a28", "#ff6827", "#ff5028", "#f34621", "#ff8825", "#ffa937"].forEach((color, i) =>
    grad.addColorStop(i / 6, color),
  );
  ctx.lineWidth = 0.68;
  ctx.strokeStyle = grad;
  for (let j = 0; j <= 93; j++) {
    const v = j / 93,
      t = v * 2 - 1;
    ctx.globalAlpha = 0.48 + 0.31 * Math.pow(Math.cos(v * Math.PI), 2);
    ctx.beginPath();
    for (let i = 0; i <= 400; i++) {
      const u = i / 400,
        s = Math.sin(Math.PI * u),
        a = 2 * Math.PI * u;
      const x = 17 + 366 * u + 18 * t * Math.sin(2 * a + 0.5) * s;
      const y =
        86 +
        Math.pow(s, 0.58) *
          (41 * Math.sin(1.47 * a - 0.67 + 1.52 * t) +
            21 * t * Math.sin(2.12 * a - 1.6) +
            12 * t * t * Math.cos(a + 0.6) -
            9);
      if (i === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    }
    ctx.stroke();
  }
}
