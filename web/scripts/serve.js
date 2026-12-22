// A small local web server. Phones need byte ranges to play video, so it supports those.
// It may be reached through a tunnel, so it only hands out the page's own files.
import { createReadStream, readFileSync, statSync } from "node:fs";
import { createServer } from "node:http";
import { extname, join, normalize, sep } from "node:path";
import { fileURLToPath } from "node:url";
import { gzipSync } from "node:zlib";

const root = fileURLToPath(new URL("..", import.meta.url)), port = Number(process.env.PORT) || 8321;
const open = /^\/(index\.html|style\.css|(src|vendor|demo)\/[\w.-]+)?$/;
const zipped = new Map(); // path and version -> compressed file
const types = { ".html": "text/html; charset=utf-8", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".mp4": "video/mp4" };

createServer((req, res) => {
  try {
    const name = decodeURIComponent(new URL(req.url, "http://x").pathname);
    if (!open.test(name)) throw 0;
    const path = normalize(join(root, name === "/" ? "index.html" : name));
    if (!(path + sep).startsWith(root)) throw 0;
    const { size, mtimeMs } = statSync(path), tag = `"${size}-${Math.round(mtimeMs)}"`;
    if (req.headers["if-none-match"] === tag) return res.writeHead(304, { ETag: tag, "Cache-Control": "no-cache" }).end();
    if (extname(path) !== ".mp4" && /\bgzip\b/.test(req.headers["accept-encoding"] || "")) {
      if (!zipped.has(path + tag)) zipped.set(path + tag, gzipSync(readFileSync(path)));
      const body = zipped.get(path + tag);
      res.writeHead(200, { "Content-Type": types[extname(path)] || "application/octet-stream", "Content-Encoding": "gzip", "Content-Length": body.length, ETag: tag, "Cache-Control": "no-cache" });
      return res.end(body);
    }
    const range = /^bytes=(\d+)-(\d*)$/.exec(req.headers.range || "");
    const from = range ? Number(range[1]) : 0, to = range && range[2] ? Math.min(Number(range[2]), size - 1) : size - 1;
    const head = { "Content-Type": types[extname(path)] || "application/octet-stream", "Accept-Ranges": "bytes", "Content-Length": to - from + 1, ETag: tag, "Cache-Control": "no-cache" };
    if (range) head["Content-Range"] = `bytes ${from}-${to}/${size}`;
    res.writeHead(range ? 206 : 200, head);
    createReadStream(path, { start: from, end: to }).pipe(res);
  } catch {
    res.writeHead(404).end("Not found");
  }
}).listen(port, "127.0.0.1", () => console.log(`Chessee is at http://localhost:${port}`));
