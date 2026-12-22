// Check that the game is followed correctly when a question is answered late.
// node scripts/late.js <python with OpenCV> <folder> <clicks.json> <name> <seconds before answering>
import { spawnSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import { Chess } from "chess.js";
import { Reader, UNSURE } from "../src/reader.js";

const cv = await createRequire(import.meta.url)("@techstark/opencv-js");
const [python, folder, clicks, name, delay] = process.argv.slice(2), size = 1280 * 720 * 3;
const truth = JSON.parse(readFileSync(`${folder}/${name}.json`)), want = truth.moves.map((m) => m.uci);
const frames = spawnSync(python, [fileURLToPath(new URL("frames.py", import.meta.url)), `${folder}/${name}.mp4`], { maxBuffer: 2 ** 30 }).stdout;
const reader = new Reader(cv, Chess, JSON.parse(readFileSync(clicks))[name], [1280, 720], truth.fps), frame = new cv.Mat(720, 1280, cv.CV_8UC3);
reader.calm = true;
let askedAt = -1, asks = 0, due = [];
for (let i = 0; i < frames.length / size; i++) {
  frame.data.set(frames.subarray(i * size, (i + 1) * size));
  let out = reader.feed(frame);
  if (askedAt >= 0 && i - askedAt >= delay * truth.fps) {
    out = reader.answer(due);
    askedAt = -1;
    console.log(`${(i / truth.fps).toFixed(1)}s answered ${due}, then caught up: ${out.moves.slice(due.length).map((m) => m.san)}`);
  }
  if (out.state === UNSURE && askedAt < 0) {
    reader.hold();
    askedAt = i;
    asks++;
    const n = reader.board.history().length;
    due = want.slice(n, n + Math.max(1, out.best?.[0].moves.length ?? 1)).filter((_, k) => truth.moves[n + k].end - 0.3 < i / truth.fps);
    console.log(`${(i / truth.fps).toFixed(1)}s asked: ${out.best?.filter((b) => b.chance >= 0.1).map((b) => `${b.moves.map((m) => m.san)} ${Math.round(b.chance * 100)}%`)}`);
  }
}
const got = reader.board.history({ verbose: true }).map((m) => m.lan);
console.log(`${name}: asked ${asks}x, ${got.filter((m, k) => m === want[k]).length}/${want.length} moves right at the end`);
process.exit();
