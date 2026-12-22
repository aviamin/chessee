// Copy the two libraries the page loads into vendor/.
import { copyFileSync, mkdirSync } from "node:fs";

mkdirSync("vendor", { recursive: true });
copyFileSync("node_modules/@techstark/opencv-js/dist/opencv.js", "vendor/opencv.js");
copyFileSync("node_modules/chess.js/dist/esm/chess.js", "vendor/chess.js");
