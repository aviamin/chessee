import { PIECES } from "./pieces.js";

const SVG = "http://www.w3.org/2000/svg";
const NAMES = { p: "pawn", n: "knight", b: "bishop", r: "rook", q: "queen", k: "king" };

/** Draw a position; `last` holds the from and to squares of the latest move. */
export function drawBoard(root, fen, last) {
  root.replaceChildren();
  fen.split(" ")[0].split("/").forEach((row, r) => {
    let f = 0;
    for (const c of row.replace(/\d/g, (n) => " ".repeat(n))) {
      const name = "abcdefgh"[f] + (8 - r), square = document.createElement("div");
      square.className = `square ${(r + f) % 2 ? "dark" : "light"}`;
      if (last && (last.from === name || last.to === name)) square.classList.add("last");
      if (f === 0) square.dataset.rank = 8 - r;
      if (r === 7) square.dataset.file = "abcdefgh"[f];
      if (c !== " ") {
        const white = c !== c.toLowerCase(), svg = document.createElementNS(SVG, "svg"), path = document.createElementNS(SVG, "path");
        svg.setAttribute("viewBox", "0 0 100 100");
        svg.setAttribute("class", white ? "white" : "black");
        svg.setAttribute("role", "img");
        svg.setAttribute("aria-label", `${white ? "White" : "Black"} ${NAMES[c.toLowerCase()]} on ${name}`);
        path.setAttribute("d", PIECES[c.toLowerCase()]);
        svg.append(path);
        square.append(svg);
      }
      root.append(square);
      f++;
    }
  });
}
