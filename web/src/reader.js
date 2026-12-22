// The move reader: video frames and the four board corners in, moves and states out.
// This is the browser version of chessee/reader.py; keep the two in step.

const HEIGHT = { p: 0.85, r: 1.0, n: 1.2, b: 1.3, q: 1.55, k: 1.75 };
const RADIUS = 0.3;
// possible shadows on the board: [x, y] reach per unit of piece height, or none
const LIGHTS = [null];
for (const n of [0.4, 0.8, 1.4])
  for (let i = 0; i < 16; i++) LIGHTS.push([n * Math.cos((i * Math.PI) / 8), n * Math.sin((i * Math.PI) / 8)]);
const CHANGED = 1.0, SAME = -0.35, SHADOW_SAME = -0.05; // evidence per pixel for a move
const RING = Array.from({ length: 16 }, (_, i) => [Math.cos((i * Math.PI) / 8), Math.sin((i * Math.PI) / 8)]);

export const STILL = "nothing moved", MOVING = "someone moving", MOVED = "move made", UNSURE = "not sure";

const SCALE = 0.5;        // work at half size
const CHANGE = [5, 14];   // colour difference where a change starts to count, and counts fully
const TOUCHED = 0.2;      // share of a piece's outline that must change on every square of a move
const PATIENCE = 0.6;     // seconds of puzzling pictures, over one or more pauses, before asking
const MARGIN = 0.1;       // lead over the runner-up needed to accept a move

const SHARPNESS = 20;     // turns fit scores into chances; a cautious guess, since the best fit was always right in tests

const squareXY = (s) => [s.charCodeAt(0) - 97 - 3.5, s.charCodeAt(1) - 49 - 3.5];
const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));

/** The k-th smallest value; reorders the array. */
function select(v, k) {
  let lo = 0, hi = v.length - 1;
  while (lo < hi) {
    const pivot = v[(lo + hi) >> 1];
    let i = lo, j = hi;
    while (i <= j) {
      while (v[i] < pivot) i++;
      while (v[j] > pivot) j--;
      if (i <= j) {
        const swap = v[i];
        v[i++] = v[j];
        v[j--] = swap;
      }
    }
    if (k <= j) hi = j;
    else if (k >= i) lo = i;
    else break;
  }
  return v[k];
}

function median(v) {
  const m = v.length >> 1;
  return v.length % 2 ? select(v, m) : (select(v, m - 1) + select(v, m)) / 2;
}

/** a * x + b * y, pixel by pixel. */
function blend(x, a, y, b) {
  const out = new Float32Array(x.length);
  for (let i = 0; i < out.length; i++) out[i] = a * x[i] + b * y[i];
  return out;
}

/** Give every option its chance of being the right one, from how well each fits. */
function addChances(options) {
  const top = options[0]?.score ?? 0;
  let total = 0;
  for (const o of options) total += o.chance = Math.exp(SHARPNESS * (o.score - top));
  for (const o of options) o.chance /= total;
  return options;
}

export class Reader {
  /**
   * @param cv OpenCV.js   @param Chess the chess.js class
   * @param corners [[x, y] of a1, h1, h8, a8] in full-size pixels
   * @param size [width, height] of the video   @param fps frames per second that will be fed in
   */
  constructor(cv, Chess, corners, size, fps) {
    this.cv = cv;
    this.w = Math.trunc(size[0] * SCALE);
    this.h = Math.trunc(size[1] * SCALE);
    this.findCamera(corners.map((c) => c.map((v) => v * SCALE)));
    this.board = new Chess();
    this.wait = Math.max(2, Math.round(0.4 * fps));
    this.patience = Math.round(PATIENCE * fps);
    this.last = this.known = this.steady = this.shift = null;
    this.quiet = this.puzzled = 0;
    this.asking = false; // while a person decides, still pictures wait in `later`
    this.later = [];
    this.calm = false;   // in a live game, be slower to ask when nothing fits
    this.shapes = new Map();
    this.lightVotes = new Float64Array(LIGHTS.length);
    this.light = 0;
    this.moves = [];
    this.lightFit = null;
    const box = [];
    for (const x of [-4.1, 4.1]) for (const y of [-4.1, 4.1]) for (const z of [0, 1.6]) box.push([x, y, z]);
    this.zone = null;
    this.zoneIndex = this.draw([box]);
    this.zone = new Uint8Array(this.w * this.h);
    for (const i of this.zoneIndex) this.zone[i] = 1;
    this.squareArea = this.zoneIndex.length / 64;
    const coarse = this.coarse(Float32Array.from(this.zone), 1);
    this.coarseIndex = Int32Array.from([...coarse.keys()].filter((i) => coarse[i] > 0.5));
  }

  // ---- geometry ----

  findCamera(corners) {
    const cv = this.cv, flat = corners.flat();
    const world = cv.matFromArray(4, 1, cv.CV_32FC2, [-4, -4, 4, -4, 4, 4, -4, 4]);
    const image = cv.matFromArray(4, 1, cv.CV_32FC2, flat);
    const Hm = cv.getPerspectiveTransform(world, image), H = Hm.data64F;
    const cx = this.w / 2, cy = this.h / 2;
    const col = (j) => [H[j] - cx * H[6 + j], H[3 + j] - cy * H[6 + j], H[6 + j]];
    const a = col(0), b = col(1);
    // the board's two directions are square to each other and equally long
    const r0 = a[0] * b[0] + a[1] * b[1], r1 = a[0] ** 2 + a[1] ** 2 - b[0] ** 2 - b[1] ** 2;
    const inv = (r0 * -a[2] * b[2] + r1 * (b[2] ** 2 - a[2] ** 2)) / (r0 * r0 + r1 * r1 || 1e-12);
    const f = clamp(inv > 0 ? 1 / Math.sqrt(inv) : this.w * 0.8, this.w * 0.5, this.w * 2);
    const object = cv.matFromArray(4, 1, cv.CV_32FC3, [-4, -4, 0, 4, -4, 0, 4, 4, 0, -4, 4, 0]);
    const K = cv.matFromArray(3, 3, cv.CV_64F, [f, 0, cx, 0, f, cy, 0, 0, 1]);
    const none = new cv.Mat(), rvec = new cv.Mat(), tvec = new cv.Mat();
    cv.solvePnP(object, image, K, none, rvec, tvec, false, 6 /* SOLVEPNP_IPPE */);
    const [x, y, z] = rvec.data64F, angle = Math.hypot(x, y, z) || 1e-12;
    const [u, v, w] = [x / angle, y / angle, z / angle], c = Math.cos(angle), s = Math.sin(angle), k = 1 - c;
    this.R = [c + u * u * k, u * v * k - w * s, u * w * k + v * s,
              v * u * k + w * s, c + v * v * k, v * w * k - u * s,
              w * u * k - v * s, w * v * k + u * s, c + w * w * k];
    this.T = Array.from(tvec.data64F);
    this.focal = f;
    for (const m of [world, image, Hm, object, K, none, rvec, tvec]) m.delete();
  }

  /** Where a point above the board appears in the half-size picture. */
  project([x, y, z]) {
    const { R, T, focal } = this;
    const d = R[6] * x + R[7] * y + R[8] * z + T[2];
    return [(focal * (R[0] * x + R[1] * y + R[2] * z + T[0])) / d + this.w / 2,
            (focal * (R[3] * x + R[4] * y + R[5] * z + T[1])) / d + this.h / 2];
  }

  /** Pixel numbers inside any of these outlines, given as 3D points. */
  draw(outlines) {
    const cv = this.cv;
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    const hulls = outlines.map((points) => {
      const m = cv.matFromArray(points.length, 1, cv.CV_32FC2, points.flatMap((p) => this.project(p)));
      const hull = new cv.Mat();
      cv.convexHull(m, hull);
      const out = Array.from(hull.data32F, Math.trunc);
      m.delete(); hull.delete();
      for (let i = 0; i < out.length; i += 2) {
        x0 = Math.min(x0, out[i]); x1 = Math.max(x1, out[i] + 1);
        y0 = Math.min(y0, out[i + 1]); y1 = Math.max(y1, out[i + 1] + 1);
      }
      return out;
    });
    x0 = Math.max(x0, 0); y0 = Math.max(y0, 0); x1 = Math.min(x1, this.w); y1 = Math.min(y1, this.h);
    if (x1 <= x0 || y1 <= y0) return new Int32Array(0);
    const mask = cv.Mat.zeros(y1 - y0, x1 - x0, cv.CV_8U);
    for (const hull of hulls) {
      const m = cv.matFromArray(hull.length / 2, 1, cv.CV_32SC2, hull.map((v, i) => v - (i % 2 ? y0 : x0)));
      cv.fillConvexPoly(mask, m, new cv.Scalar(1));
      m.delete();
    }
    const out = [], w = x1 - x0;
    for (let i = 0; i < mask.data.length; i++) {
      if (!mask.data[i]) continue;
      const p = (Math.floor(i / w) + y0) * this.w + (i % w) + x0;
      if (!this.zone || this.zone[p]) out.push(p);
    }
    mask.delete();
    return Int32Array.from(out);
  }

  remember(key, make) {
    if (!this.shapes.has(key)) this.shapes.set(key, make());
    return this.shapes.get(key);
  }

  /** Pixels a piece of this kind covers when standing on this square. */
  shape(square, kind) {
    return this.remember(square + kind, () => {
      const [x, y] = squareXY(square);
      const part = (ends) => ends.flatMap(([z, r]) => RING.map(([c, s]) => [x + r * c, y + r * s, z]));
      return this.draw([part([[0, RADIUS], [0.3, 0.2]]), part([[0.3, 0.17], [HEIGHT[kind], 0.17]])]);
    });
  }

  /** Pixels its shadow covers under this light. */
  shadow(square, kind, light) {
    if (light === 0) return new Int32Array(0);
    return this.remember(square + kind + light, () => {
      const [x, y] = squareXY(square), [dx, dy] = LIGHTS[light].map((v) => v * HEIGHT[kind]);
      return this.draw([[[0, RADIUS], [1, 0.15]].flatMap(([u, r]) =>
        RING.map(([c, s]) => [x + u * dx + r * c, y + u * dy + r * s, 0]))]);
    });
  }

  // ---- comparing pictures ----

  coarse(data, channels) {
    const cv = this.cv, type = channels === 3 ? cv.CV_32FC3 : cv.CV_32F;
    const m = new cv.Mat(this.h, this.w, type), out = new cv.Mat();
    m.data32F.set(data);
    cv.resize(m, out, new cv.Size(0, 0), 0.25, 0.25, cv.INTER_AREA);
    const small = out.data32F.slice();
    this.coarseSize = [out.cols, out.rows];
    m.delete(); out.delete();
    return small;
  }

  /** How much each pixel changed, ignoring overall brightness and tint. */
  difference(a, b, index = this.zoneIndex, [w, h] = [this.w, this.h]) {
    const cv = this.cv, gain = [0, 1, 2].map((c) => {
      const ratio = new Float32Array(index.length);
      for (let i = 0; i < index.length; i++) ratio[i] = (a[index[i] * 3 + c] + 1) / (b[index[i] * 3 + c] + 1);
      return median(ratio);
    });
    const [la, lb] = [[a, [1, 1, 1]], [b, gain]].map(([v, g]) => {
      const m = new cv.Mat(h, w, cv.CV_32FC3), d = m.data32F;
      for (let c = 0; c < 3; c++) {
        const k = g[c] / 255;
        for (let i = c; i < d.length; i += 3) {
          const n = v[i] * k;
          d[i] = n > 1 ? 1 : n < 0 ? 0 : n;
        }
      }
      cv.cvtColor(m, m, cv.COLOR_BGR2Lab);
      return m;
    });
    const p = la.data32F, q = lb.data32F, out = new Float32Array(w * h);
    for (let i = 0, j = 0; i < out.length; i++, j += 3) {
      const x = 1.5 * (p[j] - q[j]), y = p[j + 1] - q[j + 1], z = p[j + 2] - q[j + 2];
      out[i] = Math.sqrt(x * x + y * y + z * z);
    }
    la.delete(); lb.delete();
    return out;
  }

  gray(picture) {
    const cv = this.cv, m = new cv.Mat(this.h, this.w, cv.CV_8UC3);
    m.data.set(picture); // values are already 0 to 255
    cv.cvtColor(m, m, cv.COLOR_BGR2GRAY);
    return m;
  }

  /** Undo camera movement, so squares stay where the clicked corners put them. */
  align(picture) {
    const cv = this.cv, trash = [], keep = (m) => (trash.push(m), m);
    try {
      const old = keep(this.gray(this.known)), now = keep(this.gray(picture));
      const mask = keep(cv.matFromArray(this.h, this.w, cv.CV_8U, this.zone)), spots = keep(new cv.Mat());
      cv.goodFeaturesToTrack(old, spots, 400, 0.01, 6, mask);
      if (!spots.rows) return picture;
      // start from the last known shift, so a knocked camera stays corrected
      const moved = keep(new cv.Mat());
      spots.copyTo(moved); // not clone(): in this build it shares memory with the original
      if (this.shift) {
        const H = this.shift, d = moved.data32F;
        for (let i = 0; i < d.length; i += 2) {
          const [x, y] = [d[i], d[i + 1]], s = H[6] * x + H[7] * y + H[8];
          d[i] = (H[0] * x + H[1] * y + H[2]) / s;
          d[i + 1] = (H[3] * x + H[4] * y + H[5]) / s;
        }
      }
      const found = keep(new cv.Mat()), error = keep(new cv.Mat());
      cv.calcOpticalFlowPyrLK(old, now, spots, moved, found, error, new cv.Size(21, 21), 3,
        new cv.TermCriteria(cv.TermCriteria_COUNT + cv.TermCriteria_EPS, 30, 0.01), cv.OPTFLOW_USE_INITIAL_FLOW);
      const from = [], to = [];
      for (let i = 0; i < found.rows; i++) {
        if (found.data[i] !== 1) continue;
        from.push(spots.data32F[2 * i], spots.data32F[2 * i + 1]);
        to.push(moved.data32F[2 * i], moved.data32F[2 * i + 1]);
      }
      const n = from.length / 2;
      if (n < 30) return picture;
      // several estimates, keeping whichever makes the two pictures agree best
      const A = keep(cv.matFromArray(n, 1, cv.CV_32FC2, from)), B = keep(cv.matFromArray(n, 1, cv.CV_32FC2, to));
      const options = this.shift ? [this.shift] : [];
      for (const [method, reach] of [[cv.RANSAC, 1], [cv.RANSAC, 0.4], [cv.LMEDS, 1]]) {
        const inliers = keep(new cv.Mat()), H = keep(cv.findHomography(A, B, method, reach, inliers));
        if (!H.empty() && cv.countNonZero(inliers) >= Math.max(25, 0.4 * n)) options.push(Array.from(H.data64F));
      }
      if (!options.length) return picture;
      let least = Infinity;
      for (const H of options) {
        const moved = keep(new cv.Mat());
        cv.warpPerspective(now, moved, keep(cv.matFromArray(3, 3, cv.CV_64F, H)), new cv.Size(this.w, this.h),
          cv.INTER_LINEAR | cv.WARP_INVERSE_MAP, cv.BORDER_REPLICATE);
        cv.absdiff(old, moved, moved);
        const error = cv.mean(moved, mask)[0];
        if (error < least) [least, this.shift] = [error, H];
      }
      const source = keep(new cv.Mat(this.h, this.w, cv.CV_32FC3)), out = keep(new cv.Mat());
      source.data32F.set(picture);
      cv.warpPerspective(source, out, keep(cv.matFromArray(3, 3, cv.CV_64F, this.shift)), new cv.Size(this.w, this.h),
        cv.INTER_LINEAR | cv.WARP_INVERSE_MAP, cv.BORDER_REPLICATE);
      return out.data32F.slice();
    } finally {
      trash.forEach((m) => m.delete());
    }
  }

  /** Per pixel, 0 (same as the known position) to 1 (clearly changed). */
  changes() {
    const cv = this.cv, d = this.difference(this.known, this.steady);
    const m = new cv.Mat(this.h, this.w, cv.CV_32F), kernel = cv.Mat.ones(3, 3, cv.CV_8U);
    const input = m.data32F, span = CHANGE[1] - CHANGE[0];
    for (let i = 0; i < d.length; i++) input[i] = clamp((d[i] - CHANGE[0]) / span, 0, 1);
    const opened = new cv.Mat();
    cv.morphologyEx(m, opened, cv.MORPH_OPEN, kernel);
    const out = opened.data32F.slice();
    for (let i = 0; i < out.length; i++) out[i] *= this.zone[i];
    m.delete(); kernel.delete(); opened.delete();
    return out;
  }

  // ---- matching moves ----

  legal() {
    return this.board.moves({ verbose: true }).filter((m) => !m.promotion || m.promotion === "q");
  }

  /** The [square, kind] pairs that appear or disappear with this move. */
  pieces(m) {
    const out = [[m.from, m.piece], [m.to, m.promotion || m.piece]];
    if (m.isEnPassant()) out.push([m.to[0] + m.from[1], "p"]);
    else if (m.captured) out.push([m.to, m.captured]);
    if (m.isKingsideCastle()) out.push(["h" + m.to[1], "r"], ["f" + m.to[1], "r"]);
    if (m.isQueensideCastle()) out.push(["a" + m.to[1], "r"], ["d" + m.to[1], "r"]);
    return out;
  }

  /** How well these pieces changing explains the changed pixels; 1.0 is perfect. */
  fit(changed, total, pairs, light) {
    const seen = (this.seen ??= new Int32Array(this.w * this.h)), mark = (this.mark = (this.mark || 0) + 1);
    let score = 0;
    for (const [s, k] of pairs)
      for (const i of this.shape(s, k)) {
        if (seen[i] === mark) continue;
        seen[i] = mark;
        score += CHANGED * changed[i] + SAME * (1 - changed[i]);
      }
    for (const [s, k] of pairs)
      for (const i of this.shadow(s, k, light)) {
        if (seen[i] === mark) continue;
        seen[i] = mark;
        score += CHANGED * changed[i] + SHADOW_SAME * (1 - changed[i]);
      }
    return score / total;
  }

  /**
   * The smallest share changed among the squares this move involves. Near zero means the
   * move is only half done: a captured piece is lifted off but its capturer has not moved.
   */
  leastTouched(changed, move) {
    return Math.min(...this.pieces(move).map((p) => {
      const shape = this.shape(...p);
      let sum = 0;
      for (const i of shape) sum += changed[i];
      return shape.length ? sum / shape.length : 0;
    }));
  }

  /** Legal moves, best first; a score of 1.0 would be a perfect match. */
  candidates(changed, total) {
    const moves = this.legal();
    if (!moves.length) return [];
    // after a few moves the light is known well enough to try only the best guesses
    let tried = LIGHTS.map((_, i) => i);
    if (Math.max(...this.lightVotes) > 1.5) tried = tried.sort((a, b) => this.lightVotes[b] - this.lightVotes[a]).slice(0, 6);
    const pairs = moves.map((m) => this.pieces(m));
    const scores = LIGHTS.map(() => new Float64Array(moves.length).fill(-9));
    for (const l of tried) pairs.forEach((p, i) => (scores[l][i] = this.fit(changed, total, p, l)));
    this.lightFit = scores;
    this.moves = moves.map((m) => m.lan);
    const value = (l) => this.lightVotes[l] + Math.max(...scores[l]);
    this.light = LIGHTS.reduce((best, _, l) => (value(l) > value(best) ? l : best), 0);
    return moves.map((move, i) => ({ score: scores[this.light][i], moves: [move] })).sort((a, b) => b.score - a.score);
  }

  /** Like candidates, for two moves played before the board was seen still. */
  twoMoves(changed, total, first) {
    const out = [];
    for (const { moves: [one] } of first.slice(0, 6)) {
      const pairs = this.pieces(one);
      this.board.move(one);
      for (const two of this.legal())
        out.push({ score: this.fit(changed, total, pairs.concat(this.pieces(two)), this.light), moves: [one, two] });
      this.board.undo();
    }
    return out.sort((a, b) => b.score - a.score);
  }

  /** Play the moves seen so far: the reader's own, or a person's answer to "not sure". */
  accept(moves) {
    const i = moves.length === 1 ? this.moves.indexOf(moves[0].lan ?? moves[0]) : -1;
    if (i >= 0) this.lightFit.forEach((s, l) => (this.lightVotes[l] += clamp(s[i], 0, 1)));
    this.known = this.steady;
    this.puzzled = 0;
    return moves.map((m) => this.board.move(m.san ?? m));
  }

  /** Two moves fit equally: ask soon. Nothing fits: wait longer, a hand may be in the way. */
  puzzle(info) {
    const fit = info.best[0]?.score ?? 0;
    this.puzzled += fit >= 0.5 ? 2 : this.calm && fit < 0.3 ? 0.3 : fit > 0 ? 1 : 0.5;
    return { state: this.puzzled > this.patience ? UNSURE : MOVING, moves: [], ...info };
  }

  /** One full-size video frame in, as a cv.Mat in BGR order. */
  feed(frame) {
    const cv = this.cv, small = new cv.Mat();
    cv.resize(frame, small, new cv.Size(this.w, this.h), 0, 0, cv.INTER_AREA);
    cv.GaussianBlur(small, small, new cv.Size(0, 0), 1.5);
    const picture = new Float32Array(small.data);
    small.delete();
    if (!this.last) {
      this.last = this.known = this.steady = picture;
      this.lastCoarse = this.coarse(picture, 3);
      return { state: STILL, moves: [] };
    }
    // a coarse picture shows hands moving but not the camera refocusing
    const coarse = this.coarse(picture, 3);
    const d = this.difference(this.lastCoarse, coarse, this.coarseIndex, this.coarseSize);
    let count = 0;
    for (const i of this.coarseIndex) count += d[i] > 10;
    const before = this.last;
    this.last = picture;
    this.lastCoarse = coarse;
    this.quiet = (16 * count) / this.squareArea > 0.2 ? 0 : this.quiet + 1;
    if (!this.quiet) return { state: MOVING, moves: [] };
    const still = blend(picture, 0.5, before, 0.5);
    if (this.asking) {
      if (this.quiet === this.wait && this.later.length < 80) this.later.push(Uint8Array.from(still));
      return { state: UNSURE, moves: [] };
    }
    return this.judge(still, this.quiet < this.wait);
  }

  /** Stop and wait for a person's answer; the game may go on meanwhile. */
  hold() {
    this.asking = true;
  }

  /** Take back the last move so a person can correct it. */
  takeBack() {
    if (!this.board.undo()) return false;
    this.steady = this.known; // the picture was right, only the move was not
    this.later = [];
    this.hold();
    return true;
  }

  /** A person's answer; an empty list means nothing was played yet. Then catch up. */
  answer(moves) {
    const played = moves.length ? this.accept(moves) : [];
    this.asking = false;
    this.puzzled = 0;
    let out = { state: played.length ? MOVED : MOVING, moves: played };
    while (this.later.length) {
      const next = this.judge(new Float32Array(this.later.shift()), false);
      played.push(...next.moves);
      out = { ...next, moves: played };
      if (next.state === UNSURE) break;
    }
    return out;
  }

  /** Decide what happened in a still picture. A glimpse is one that has only just become still. */
  judge(still, glimpse) {
    this.steady = this.align(still);
    const changed = this.changes();
    let sum = 0;
    for (const v of changed) sum += v;
    const amount = sum / this.squareArea, total = Math.max(1, sum);
    if (amount < 0.12) {
      if (glimpse) return { state: MOVING, moves: [] };
      this.known = blend(this.known, 0.8, this.steady, 0.2); // follow slow light changes
      this.puzzled = 0;
      return { state: STILL, moves: [] };
    }
    const best = addChances(this.candidates(changed, total)), info = { amount, best: best.slice(0, 3) };
    if (!best.length) return this.puzzle(info);
    const top = best[0].score, lead = top - (best[1]?.score ?? 0);
    const touched = this.leastTouched(changed, best[0].moves[0]);
    if (glimpse) {
      // take only a very clear move from a glimpse
      if (top < 0.6 || lead < 0.25 || touched < TOUCHED) return { state: MOVING, moves: [], ...info };
    } else if (top < 0.6) {
      const two = addChances(this.twoMoves(changed, total, best));
      if (two.length && two[0].score > top + 0.12) {
        info.best = two.slice(0, 3);
        if (two[0].score < 0.6 || (two[1] && two[0].score - two[1].score < 1.5 * MARGIN)) return this.puzzle(info);
        return { state: MOVED, moves: this.accept(two[0].moves), ...info };
      }
    }
    // a promotion swaps pieces, so even the right move explains less: allow that if nothing else is close
    if (top < (lead > 0.25 ? 0.25 : 0.3) || lead < MARGIN || touched < TOUCHED) {
      if (top < -0.5 && amount < 0.3 && this.quiet > this.wait + 2) {
        this.known = this.steady; // a piece was only nudged
        this.puzzled = 0;
        return { state: STILL, moves: [], ...info };
      }
      return this.puzzle(info);
    }
    return { state: MOVED, moves: this.accept(best[0].moves), ...info };
  }
}
