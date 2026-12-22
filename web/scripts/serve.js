// A small local web server. Phones need byte ranges to play video, so it supports those.
import { createReadStream, statSync } from "node:fs";
import { createServer } from "node:http";
import { extname, join, normalize, sep } from "node:path";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("..", import.meta.url)), port = Number(process.env.PORT) || 8321;
const types = { ".html": "text/html; charset=utf-8", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".mp4": "video/mp4" };

createServer((req, res) => {
  try {
    let path = normalize(join(root, decodeURIComponent(new URL(req.url, "http://x").pathname)));
    if (!(path + sep).startsWith(root)) throw 0;
    if (statSync(path).isDirectory()) path = join(path, "index.html");
    const size = statSync(path).size, range = /^bytes=(\d+)-(\d*)$/.exec(req.headers.range || "");
    const from = range ? Number(range[1]) : 0, to = range && range[2] ? Math.min(Number(range[2]), size - 1) : size - 1;
    const head = { "Content-Type": types[extname(path)] || "application/octet-stream", "Accept-Ranges": "bytes", "Content-Length": to - from + 1, "Cache-Control": "no-cache" };
    if (range) head["Content-Range"] = `bytes ${from}-${to}/${size}`;
    res.writeHead(range ? 206 : 200, head);
    createReadStream(path, { start: from, end: to }).pipe(res);
  } catch {
    res.writeHead(404).end("Not found");
  }
}).listen(port, "127.0.0.1", () => console.log(`Chessee is at http://localhost:${port}`));
