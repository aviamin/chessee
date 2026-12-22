// Runs the reader away from the page, so the video and buttons stay smooth.
importScripts("../vendor/opencv.js");

const ready = Promise.all([Promise.resolve(self.cv), import("../vendor/chess.js"), import("./reader.js")]);
let reader = null;

const plain = (out) => ({
  state: out.state,
  moves: out.moves.map((m) => m.san),
  options: (out.best || []).map((b) => b.moves.map((m) => ({ san: m.san, lan: m.lan }))),
  legal: reader.board.moves(),
  fen: reader.board.fen(),
  history: reader.board.history({ verbose: true }).map((m) => ({ san: m.san, from: m.from, to: m.to })),
});

const jobs = {
  async start({ corners, size, fps }) {
    const [cv, { Chess }, { Reader }] = await ready;
    reader = new Reader(cv, Chess, corners, size, fps);
    return plain({ state: "ready", moves: [] });
  },
  async frame({ data, width, height }) {
    const [cv] = await ready, rgba = new cv.Mat(height, width, cv.CV_8UC4), bgr = new cv.Mat();
    rgba.data.set(new Uint8Array(data));
    cv.cvtColor(rgba, bgr, cv.COLOR_RGBA2BGR);
    try {
      return plain(reader.feed(bgr));
    } finally {
      rgba.delete();
      bgr.delete();
    }
  },
  async answer({ moves }) {
    if (moves.length) return plain({ state: "move made", moves: reader.accept(moves) });
    reader.puzzled = 0; // "no move yet": keep watching
    return plain({ state: "someone moving", moves: [] });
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
