import { drawBoard } from "./board.js";
import { Corners } from "./corners.js";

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
let source = null, wake = null, fileUrl = null, shown = START;
const live = () => !!source?.camera;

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
  $("copy").disabled = $("fix").disabled = !history.length;
  $("sheet").scrollTop = $("sheet").scrollHeight;
}

function show(out) {
  if (out.skip) return;
  if (out.waiting) return; // a question is already open; the reader is saving what it sees
  if (out.fen !== shown) {
    shown = out.fen;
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
  if (!live()) {
    video.pause();
    $("play").disabled = true;
  }
  const answer = async (moves) => {
    $("question").hidden = true;
    $("play").disabled = false;
    const mine = game, result = await ask("answer", { moves });
    if (mine !== game) return;
    show(result);
    if (!live() && result.state !== "not sure" && !video.ended) video.play();
  };
  const likely = out.options.filter((o) => o.chance >= 0.1); // weaker guesses only mislead
  $("options").replaceChildren(...likely.map(({ moves, chance }) => {
    const b = document.createElement("button"), share = document.createElement("span");
    share.textContent = chance > 0.99 ? "over 99%" : `${Math.round(chance * 100)}%`;
    b.append(moves.map((m) => m.san).join(", then "), share);
    b.onclick = () => answer(moves.map((m) => m.lan));
    return b;
  }));
  $("about").textContent = likely.length ? "The percentages are an estimate, from how well each move fits the picture."
    : out.options.length ? "Nothing fits the picture well. If a hand is in the way, choose No move yet." : "Pick the move that was really played.";
  const other = $("other");
  other.replaceChildren(new Option("Another move…", ""), ...out.legal.map((san) => new Option(san, san)));
  other.onchange = () => other.value && answer([other.value]);
  $("none").onclick = () => answer([]);
  $("question").hidden = false;
}

$("fix").onclick = async () => {
  const mine = game, out = await ask("takeBack");
  if (mine === game && out.state === "not sure") show(out);
};

async function look(time) {
  if (busy || !demo || time - lastSeen < 0.18) return;
  busy = true;
  lastSeen = time;
  const mine = game;
  try {
    context.drawImage(video, 0, 0, canvas.width, canvas.height);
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
      look(live() ? performance.now() / 1000 : frame.mediaTime);
      video.requestVideoFrameCallback(next);
    };
    video.requestVideoFrameCallback(next);
  } else setInterval(() => !video.paused && look(live() ? performance.now() / 1000 : video.currentTime), 50);
}

// ---- choosing what to watch ----

function stopCamera() {
  video.srcObject?.getTracks().forEach((t) => t.stop());
  video.srcObject = null;
  wake?.release();
  wake = null;
}

/** Show a new picture source, ready for its corners. */
async function open(choice) {
  const mine = ++game;
  demo = null;
  source = choice;
  $("question").hidden = true;
  $("play").disabled = true;
  $("fix").disabled = true;
  corners.close();
  $("setup").hidden = true;
  setState("loading", "Getting ready…");
  stopCamera();
  if (choice.camera) {
    if (!navigator.mediaDevices) throw new Error("the camera needs a secure (https) address");
    const stream = await navigator.mediaDevices.getUserMedia({ audio: false, video: { facingMode: { ideal: "environment" }, width: { ideal: 1280 }, height: { ideal: 720 } } });
    if (mine !== game) return stream.getTracks().forEach((t) => t.stop());
    video.removeAttribute("src");
    video.srcObject = stream;
    video.play().catch(() => {}); // phones send no picture until it plays; a real failure shows below
  } else video.src = choice.video;
  await new Promise((resolve, reject) => {
    video.onloadeddata = resolve;
    video.onerror = () => reject(new Error("this browser can’t play that video. On an iPhone, set Camera, Formats to Most Compatible and film again"));
  });
  if (mine !== game) return;
  if (choice.camera) {
    await video.play();
    wake = await navigator.wakeLock?.request("screen").catch(() => null);
  }
  fitPicture();
  if (choice.corners && !choice.own) await start(choice.corners);
  else setup();
}

/** The reader works at up to 1280 pixels across the longer side. */
function fitPicture() {
  const shrink = Math.min(1, 1280 / Math.max(video.videoWidth, video.videoHeight));
  canvas.width = Math.round(video.videoWidth * shrink);
  canvas.height = Math.round(video.videoHeight * shrink);
  $("stage").style.setProperty("--shape", video.videoWidth / video.videoHeight);
}

function setup() {
  demo = null;
  $("play").disabled = true;
  $("fix").disabled = true;
  $("question").hidden = true;
  $("setup").hidden = false;
  $("seek").hidden = live();
  $("seek").max = video.duration || 0;
  $("seek").value = video.currentTime;
  if (!live()) video.pause();
  corners.open(canvas.width, canvas.height, source.corners);
}

async function start(points) {
  const mine = ++game;
  history = [];
  shown = START;
  drawBoard($("board"), START);
  showMoves();
  $("question").hidden = true;
  await ask("start", { corners: points, size: [canvas.width, canvas.height], fps: 5, live: live() });
  if (mine !== game) return;
  demo = source;
  lastSeen = -1;
  $("play").disabled = false;
  if (live()) {
    if (video.paused) await video.play();
    setState("ready", "Watching. Make the first move.");
  } else setState("ready", "Ready. Press play.");
}

const corners = new Corners($("corners"), $("loupe"), video, (text, ready) => {
  setState("setup", text);
  $("begin").disabled = !ready;
});
$("begin").onclick = () => {
  source.corners = corners.points.map((p) => [...p]);
  corners.close();
  $("setup").hidden = true;
  attempt(async () => {
    await start(source.corners);
    if (!live()) await video.play();
  });
};
$("clear").onclick = () => corners.clear();
$("seek").oninput = () => (video.currentTime = Number($("seek").value));
video.onseeked = () => corners.held >= 0 && corners.magnify();

const attempt = (job) =>
  job().catch((e) => fail(e.name === "NotAllowedError" ? "The camera is blocked. Allow it in your browser’s settings, then try again."
    : e.name === "NotFoundError" ? "No camera was found on this device." : `Couldn’t start: ${e.message}`));

$("play").onclick = () => {
  if (!video.ended) return video.paused ? video.play() : video.pause();
  attempt(async () => {
    if (source.own) return (video.currentTime = 0), setup();
    await open(source);
    await video.play();
  });
};
video.onplay = () => ($("play").textContent = "Pause");
video.onpause = () => ($("play").textContent = "Play");
video.onended = () => {
  $("play").textContent = "Play again";
  setState("done", `Finished: ${history.length} moves read`);
};

$("camera").onclick = () => {
  $("demo").value = "";
  attempt(() => open({ camera: true, own: true }));
};
$("open").onclick = () => $("file").click();
$("file").onchange = () => {
  const file = $("file").files[0];
  if (!file) return;
  if (fileUrl) URL.revokeObjectURL(fileUrl);
  fileUrl = URL.createObjectURL(file);
  $("file").value = "";
  $("demo").value = "";
  attempt(() => open({ video: fileUrl, own: true }));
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
$("demo").replaceChildren(new Option("Example videos", ""), ...demos.map((d, i) => new Option(d.name, i)));
$("demo").value = 0;
$("demo").onchange = () => $("demo").value !== "" && attempt(() => open(demos[$("demo").value]));
watch();
attempt(() => open(demos[0]));
