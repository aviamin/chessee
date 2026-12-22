// Score the browser reader on simulated videos, the same way sim/score.py scores the Python one.
// node scripts/score.js <python with OpenCV> <folder with name.mp4 + name.json> <answers.json> name [name ...]
// answers.json holds the corner clicks to use: {name: [[x, y] of a1, h1, h8, a8]}
import { spawn } from "node:child_process";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { Chess } from "chess.js";
import { MOVING, Reader, STILL, UNSURE } from "../src/reader.js";

const cv = await createRequire(import.meta.url)("@techstark/opencv-js");
const [python, folder, clicksFile, ...names] = process.argv.slice(2);
const clicks = JSON.parse(readFileSync(clicksFile));

for (const name of names) {
  const truth = JSON.parse(readFileSync(`${folder}/${name}.json`)), [w, h] = [1280, 720];
  const reader = new Reader(cv, Chess, clicks[name], [w, h], truth.fps);
  const child = spawn(python, [new URL("frames.py", import.meta.url).pathname.replace(/^\/(\w:)/, "$1").replaceAll("%20", " "), `${folder}/${name}.mp4`]);
  child.stderr.pipe(process.stderr);
  const frame = new cv.Mat(h, w, cv.CV_8UC3), need = w * h * 3;
  const want = truth.moves.map((m) => m.uci), got = [], answered = new Set();
  let filled = 0, i = 0, asks = 0, asked = false, wrong = "", spent = 0, slowest = 0;
  const step = () => {
    const t = i++ / truth.fps, start = performance.now(), out = reader.feed(frame), took = performance.now() - start;
    spent += took;
    slowest = Math.max(slowest, took);
    out.moves.forEach((m) => got.push(m.lan));
    if (process.env.VERBOSE && out.best?.length)
      console.log(t.toFixed(1), out.state, out.amount.toFixed(2), out.best.map((b) => `${b.moves.map((m) => m.san)} ${b.score.toFixed(2)}`).join(" | "));
    if (out.state === UNSURE && !asked) asks++;
    asked = out.state === UNSURE;
    if (asked) {
      const due = [];
      for (let k = got.length + answered.size; k < want.length; k++) if (t > truth.moves[k].end - 0.3) due.push(k);
      if (due.length) {
        due.forEach((k) => answered.add(k));
        reader.accept(due.map((k) => want[k]));
      }
    }
    const real = want.filter((_, k) => !answered.has(k)), bad = got.findIndex((g, k) => g !== real[k]);
    if (bad >= 0) wrong = ` FIRST WRONG: read ${got[bad]} for ${real[bad]}`;
  };
  outer: for await (const chunk of child.stdout) {
    for (let at = 0; at < chunk.length; ) {
      const n = Math.min(need - filled, chunk.length - at);
      frame.data.set(chunk.subarray(at, at + n), filled);
      filled += n;
      at += n;
      if (filled === need) {
        filled = 0;
        step();
        if (wrong) break outer;
      }
    }
  }
  child.kill();
  frame.delete();
  console.log(`${name.padEnd(13)} ${got.length - (wrong ? 1 : 0)}/${want.length} read right by itself, ${wrong ? 1 : 0} wrong, ` +
    `asked ${asks}x (answered ${answered.size} moves), ${(spent / i).toFixed(0)} ms a frame, slowest ${slowest.toFixed(0)}${wrong}`);
}
process.exit();
