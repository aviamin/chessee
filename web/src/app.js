import { drawBoard } from "./board.js";

const $ = (id) => document.getElementById(id);
const START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";
const SAY = { "nothing moved": "Nothing moved", "someone moving": "Someone’s moving", "move made": "Move made", "not sure": "Not sure" };

const worker = new Worker("src/worker.js"), waiting = new Map();
let nextId = 0;
worker.onmessage = ({ data: { id, result, error } }) => {
  const { resolve, reject } = waiting.get(id);
  waiting.delete(id);
  error ? reject(new Error(error)) : resolve(result);
};
worker.onerror = () => fail("The reader couldn’t load. Check your connection and reload the page.");
const ask = (job, input = {}, transfer = []) =>
  new Promise((resolve, reject) => {
    waiting.set(++nextId, { resolve, reject });
    worker.postMessage({ id: nextId, job, ...input }, transfer);
  });

const video = $("video"), canvas = document.createElement("canvas");
const context = canvas.getContext("2d", { willReadFrequently: true });
let demo = null, game = 0, busy = false, lastSeen = -1, history = [];

function fail(message) {
  video.pause();
  setState("problem", message);
}

function setState(kind, text) {
  $("state").dataset.kind = kind;
  $("state").textContent = text;
}

function showMoves() {
  const rows = [];
  for (let i = 0; i < history.length; i += 2) {
    const row = document.createElement("tr");
    [i / 2 + 1 + ".", history[i].san, history[i + 1]?.san ?? ""].forEach((text, k) => {
      const cell = document.createElement(k ? "td" : "th");
      cell.textContent = text;
      if (k && i + k === history.length) cell.className = "latest";
      row.append(cell);
    });
    rows.push(row);
  }
  $("moves").replaceChildren(...rows);
  $("empty").hidden = history.length > 0;
  $("copy").disabled = !history.length;
  $("sheet").scrollTop = $("sheet").scrollHeight;
}

function show(out) {
  if (out.history.length !== history.length) {
    history = out.history;
    drawBoard($("board"), out.fen, history.at(-1));
    showMoves();
  }
  if (out.moves.length) setState("move made", `Move made: ${out.moves.join(", ")}`);
  // keep the latest move on show until the next hand comes in
  else if (!(out.state === "nothing moved" && $("state").dataset.kind === "move made")) setState(out.state, SAY[out.state] ?? out.state);
  if (out.state === "not sure") question(out);
}

function question(out) {
  video.pause();
  const answer = async (moves) => {
    $("question").hidden = true;
    $("play").disabled = false;
    const mine = game, result = await ask("answer", { moves });
    if (mine !== game) return;
    show(result);
    video.play();
  };
  $("options").replaceChildren(...out.options.map((moves) => {
    const b = document.createElement("button");
    b.textContent = moves.map((m) => m.san).join(", then ");
    b.onclick = () => answer(moves.map((m) => m.lan));
    return b;
  }));
  const other = $("other");
  other.replaceChildren(new Option("Another move…", ""), ...out.legal.map((san) => new Option(san, san)));
  other.onchange = () => other.value && answer([other.value]);
  $("none").onclick = () => answer([]);
  $("question").hidden = false;
  $("play").disabled = true;
}

async function look(time) {
  if (busy || !demo || time - lastSeen < 0.9 / demo.fps) return;
  busy = true;
  lastSeen = time;
  const mine = game;
  try {
    context.drawImage(video, 0, 0);
    const { data, width, height } = context.getImageData(0, 0, canvas.width, canvas.height);
    const out = await ask("frame", { data: data.buffer, width, height }, [data.buffer]);
    if (mine === game) show(out);
  } catch (error) {
    if (mine === game) fail(`Something went wrong: ${error.message}`);
  } finally {
    busy = false;
  }
}

function watch() {
  if (video.requestVideoFrameCallback) {
    const next = (_, frame) => {
      look(frame.mediaTime);
      video.requestVideoFrameCallback(next);
    };
    video.requestVideoFrameCallback(next);
  } else setInterval(() => !video.paused && look(video.currentTime), 50);
}

async function begin(choice) {
  const mine = ++game;
  demo = null;
  history = [];
  $("question").hidden = true;
  drawBoard($("board"), START);
  showMoves();
  setState("loading", "Getting ready…");
  $("play").disabled = true;
  video.src = choice.video;
  await new Promise((resolve, reject) => {
    video.onloadeddata = resolve;
    video.onerror = () => reject(new Error("this browser can’t play the video"));
  });
  if (mine !== game) return;
  canvas.width = video.videoWidth;
  canvas.height = video.videoHeight;
  await ask("start", { corners: choice.corners, size: [canvas.width, canvas.height], fps: choice.fps });
  if (mine !== game) return;
  demo = choice;
  lastSeen = -1;
  $("play").disabled = false;
  setState("ready", "Ready. Press play.");
}

$("play").onclick = () => {
  if (video.ended) begin(demo).then(() => video.play()).catch((e) => fail(`Couldn’t start: ${e.message}`));
  else video.paused ? video.play() : video.pause();
};
video.onplay = () => ($("play").textContent = "Pause");
video.onpause = () => ($("play").textContent = "Play");
video.onended = () => {
  $("play").textContent = "Play again";
  setState("done", `Finished: ${history.length} moves read`);
};

$("copy").onclick = async () => {
  const text = history.map((m, i) => (i % 2 ? m.san : `${i / 2 + 1}. ${m.san}`)).join(" ");
  try {
    await navigator.clipboard.writeText(text);
    $("copy").textContent = "Copied";
  } catch {
    $("copy").textContent = "Couldn’t copy";
  }
  setTimeout(() => ($("copy").textContent = "Copy moves"), 1800);
};

const demos = await (await fetch("demo/demos.json")).json();
$("demo").replaceChildren(...demos.map((d, i) => new Option(d.name, i)));
const pick = () => begin(demos[$("demo").value]).catch((e) => fail(`Couldn’t start: ${e.message}`));
$("demo").onchange = pick;
watch();
pick();
