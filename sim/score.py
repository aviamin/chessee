"""Score the reader on simulated videos. The answers are used only for scoring.

python sim/score.py <folder with name.mp4 + name.json> name [name ...]
"""
import json
import os
import random
import sys

import chess
import cv2

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from chessee.reader import MOVED, MOVING, STILL, UNSURE, Reader


def score(folder, name, verbose=False):
    truth = json.load(open(f"{folder}/{name}.json"))
    video = cv2.VideoCapture(f"{folder}/{name}.mp4")
    size = int(video.get(3)), int(video.get(4))
    fps = video.get(cv2.CAP_PROP_FPS)
    rng = random.Random(name)       # a person's clicks are a few pixels off
    clicks = [[v + rng.uniform(-2.5, 2.5) for v in truth["corners"][c]] for c in ("a1", "h1", "h8", "a8")]
    reader, i = Reader(clicks, size, fps), 0
    answered = []
    got, asks, asked, hand_ok, hand_n, rest_ok, rest_n = [], 0, False, 0, 0, 0, 0
    while True:
        ok, frame = video.read()
        if not ok:
            break
        t = i / fps
        state, moves, info = reader.feed(frame)
        busy = any(m["start"] + .3 < t < m["end"] - .3 for m in truth["moves"])
        # at rest: the hand has been gone long enough for the reader to settle
        rest = not any(m["start"] - .05 <= t < m["end"] + .7 for m in truth["moves"])
        hand_n += busy
        hand_ok += busy and state in (MOVING, UNSURE)
        rest_n += rest
        rest_ok += rest and state == STILL
        for move in moves:
            got.append((move.uci(), round(t, 1)))
            if verbose:
                print("  ", round(t, 1), move.uci(), info)
        if state == UNSURE and not asked:
            asks += 1
            if verbose:
                print("   ASK", round(t, 1), info)
        asked = state == UNSURE
        # a person answers the question with every move really played so far
        n = len(got) + len(answered)
        if asked:
            due = [k for k in range(n, len(truth["moves"])) if t > truth["moves"][k]["end"] - .3]
            if due:
                answered += due
                reader.accept(*(chess.Move.from_uci(truth["moves"][k]["uci"]) for k in due))
        # one wrong move spoils the rest of the game, so stop there
        real = [m["uci"] for k, m in enumerate(truth["moves"]) if k not in answered]
        if [g for g, _ in got] != real[:len(got)]:
            break
        i += 1
    want = [m["uci"] for n, m in enumerate(truth["moves"]) if n not in answered]
    right = 0
    for (g, _), w in zip(got, want):
        if g != w:
            break
        right += 1
    wrong = "" if right == len(got) else f" FIRST WRONG: read {got[right][0]} for {want[right] if right < len(want) else '-'}"
    print(f"{name:13s} {right}/{len(truth['moves'])} read right by itself, {len(got) - right} wrong, asked {asks}x (answered {len(answered)} moves), "
          f"hand seen {hand_ok}/{hand_n}, still seen {rest_ok}/{rest_n}{wrong}", flush=True)


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "-v"]
    for n in args[1:]:
        score(args[0], n, "-v" in sys.argv)
