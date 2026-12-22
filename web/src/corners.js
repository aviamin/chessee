// Marking the four corners of the board on top of the video.
const SVG = "http://www.w3.org/2000/svg";
const STEPS = [
  "Tap White’s left corner (a1)",
  "Tap White’s right corner (h1)",
  "Tap Black’s corner on that same side (h8)",
  "Tap the last corner (a8)",
];
const NAMES = ["a1", "h1", "h8", "a8"];

/** Maps board positions (0 to 8 each way) to the picture. */
function boardToPicture([a, b, c, d]) {
  const sx = a[0] - b[0] + c[0] - d[0], sy = a[1] - b[1] + c[1] - d[1];
  const dx1 = b[0] - c[0], dx2 = d[0] - c[0], dy1 = b[1] - c[1], dy2 = d[1] - c[1], det = dx1 * dy2 - dx2 * dy1;
  const g = (sx * dy2 - dx2 * sy) / det, h = (dx1 * sy - sx * dy1) / det;
  return (x, y) => {
    const u = x / 8, v = y / 8, w = g * u + h * v + 1;
    return [((b[0] - a[0] + g * b[0]) * u + (d[0] - a[0] + h * d[0]) * v + a[0]) / w,
            ((b[1] - a[1] + g * b[1]) * u + (d[1] - a[1] + h * d[1]) * v + a[1]) / w];
  };
}

/** Four corners in order, none folded over or mirrored. */
function sensible(p) {
  return p.every((_, i) => {
    const [a, b, c] = [p[i], p[(i + 1) % 4], p[(i + 2) % 4]];
    return (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0]) < 0;
  });
}

export class Corners {
  /** svg covers the video; loupe is a small canvas; changed(text, ready) is called after every change. */
  constructor(svg, loupe, video, changed) {
    Object.assign(this, { svg, loupe, video, changed, points: [], held: -1 });
    svg.onpointerdown = (e) => {
      const p = this.at(e), reach = 26 * this.unit();
      this.held = this.points.findIndex((q) => Math.hypot(p[0] - q[0], p[1] - q[1]) < reach);
      if (this.held < 0) {
        if (this.points.length === 4) return;
        this.held = this.points.push(p) - 1;
      }
      svg.setPointerCapture(e.pointerId);
      e.preventDefault();
      this.draw();
    };
    svg.onpointermove = (e) => {
      if (this.held < 0) return;
      this.points[this.held] = this.at(e);
      this.draw();
    };
    svg.onpointerup = svg.onpointercancel = () => {
      this.held = -1;
      this.draw();
    };
  }

  open(width, height, points = []) {
    Object.assign(this, { width, height, points: points.map((p) => [...p]), held: -1 });
    this.svg.setAttribute("viewBox", `0 0 ${width} ${height}`);
    this.svg.toggleAttribute("hidden", false);
    this.draw();
  }

  close() {
    this.svg.toggleAttribute("hidden", true);
    this.loupe.hidden = true;
  }

  clear() {
    this.points = [];
    this.draw();
  }

  unit() {
    return this.width / this.svg.getBoundingClientRect().width;
  }

  at(e) {
    const r = this.svg.getBoundingClientRect();
    return [Math.min(this.width, Math.max(0, ((e.clientX - r.left) / r.width) * this.width)),
            Math.min(this.height, Math.max(0, ((e.clientY - r.top) / r.height) * this.height))];
  }

  draw() {
    const { points, svg } = this, u = this.unit(), parts = [], good = points.length === 4 && sensible(points);
    const add = (tag, attributes, text) => {
      const e = document.createElementNS(SVG, tag);
      for (const [k, v] of Object.entries(attributes)) e.setAttribute(k, v);
      if (text) e.textContent = text;
      parts.push(e);
    };
    if (good) {
      const map = boardToPicture(points);
      let d = "";
      for (let i = 0; i <= 8; i++) d += `M${map(i, 0)}L${map(i, 8)}M${map(0, i)}L${map(8, i)}`;
      add("path", { d, class: "grid" });
    } else if (points.length > 1) add("path", { d: `M${points.join("L")}`, class: "grid" });
    points.forEach(([x, y], i) => {
      add("circle", { cx: x, cy: y, r: 9 * u, class: "corner" });
      add("circle", { cx: x, cy: y, r: 1.5 * u, class: "point" });
      add("text", { x: x + 13 * u, y: y - 10 * u, "font-size": 15 * u, "stroke-width": 4 * u }, NAMES[i]);
    });
    svg.replaceChildren(...parts);
    this.magnify();
    if (points.length < 4) this.changed(STEPS[points.length], false);
    else if (!good) this.changed("Those corners are out of order. Clear them and try again.", false);
    else this.changed("Drag a corner if the lines don’t match the squares.", true);
  }

  /** A close-up of the spot under the finger. */
  magnify() {
    const { loupe, held, video } = this;
    loupe.hidden = held < 0;
    if (held < 0) return;
    const [x, y] = this.points[held], size = loupe.width, across = this.width / 14;
    const scale = video.videoWidth / this.width, c = loupe.getContext("2d");
    c.fillStyle = "#000";
    c.fillRect(0, 0, size, size);
    c.drawImage(video, (x - across / 2) * scale, (y - across / 2) * scale, across * scale, across * scale, 0, 0, size, size);
    c.strokeStyle = "#ffcf3f";
    c.lineWidth = 2;
    c.beginPath();
    c.moveTo(size / 2, 0); c.lineTo(size / 2, size); c.moveTo(0, size / 2); c.lineTo(size, size / 2);
    c.stroke();
    loupe.dataset.side = x < this.width / 2 ? "right" : "left";
  }
}
