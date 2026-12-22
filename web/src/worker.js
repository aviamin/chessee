// Runs the reader away from the page, so the video and buttons stay smooth.
importScripts("../vendor/opencv.js");

const ready = Promise.all([Promise.resolve(self.cv), import("../vendor/chess.js"), import("./reader.js")]);
let reader = null, before = null;

const plain = (out) => ({
  state: out.state,
  moves: out.moves.map((m) => m.san),
  options: (out.best || []).map((b) => ({ chance: b.chance, moves: b.moves.map((m) => ({ san: m.san, lan: m.lan })) })),
  legal: reader.board.moves(),
  fen: reader.board.fen(),
  history: reader.board.history({ verbose: true }).map((m) => ({ san: m.san, from: m.from, to: m.to })),
});

/** The same frame twice says nothing about whether the board is still. Real cameras never match exactly. */
function repeated(a, b) {
  let different = 0;
  for (let i = 0; i < a.length; i += 1009) different += a[i] !== b[i];
  return different < 5;
}

/** Once a question is asked, wait for the answer before judging anything else. */
function hold(out) {
  const already = reader.asking;
  if (out.state === "not sure" && !already) reader.hold();
  return { ...plain(out), waiting: already };
}

const jobs = {
  async start({ corners, size, fps, live }) {
    const [cv, { Chess }, { Reader }] = await ready;
    reader = new Reader(cv, Chess, corners, size, fps);
    reader.calm = live;
    before = null;
    return plain({ state: "ready", moves: [] });
  },
  async frame({ data, width, height }) {
    const pixels = new Uint8Array(data), old = before;
    before = pixels;
    if (old && repeated(old, pixels)) return { skip: true };
    const [cv] = await ready, rgba = new cv.Mat(height, width, cv.CV_8UC4), bgr = new cv.Mat();
    rgba.data.set(pixels);
    cv.cvtColor(rgba, bgr, cv.COLOR_RGBA2BGR);
    try {
      return hold(reader.feed(bgr));
    } finally {
      rgba.delete();
      bgr.delete();
    }
  },
  async answer({ moves }) {
    return hold(reader.answer(moves));
  },
  async takeBack() {
    return reader.takeBack() ? plain({ state: "not sure", moves: [] }) : plain({ state: "nothing moved", moves: [] });
  },
};

// one job at a time, in order
let queue = Promise.resolve();
self.onmessage = ({ data: { id, job, ...input } }) => {
  queue = queue.then(async () => {
    try {
      self.postMessage({ id, result: await jobs[job](input) });
    } catch (error) {
      self.postMessage({ id, error: String(error?.message ?? error) });
    }
  });
};
