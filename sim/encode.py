"""Turn rendered frames into a phone-like video: sensor noise, slight blur, compression."""
import glob
import json
import sys

import cv2
import numpy as np

src, out = sys.argv[1:3]
truth = json.load(open(src + "/truth.json"))
files = sorted(glob.glob(src + "/0*.jpg"))
assert len(files) == truth["frames"], f"{len(files)} of {truth['frames']} frames"
rng = np.random.default_rng(1)
video = None
phone = "phone" in truth.get("quirks", ())
gain, warm = 1.0, 0.0
for i, f in enumerate(files):
    im, blur = cv2.imread(f), .7
    if phone:       # auto exposure and white balance chase the hand, then settle back slowly
        t = i / truth["fps"]
        hand = any(m["start"] < t < m["end"] for m in truth["moves"])
        since = min((t - m["end"] for m in truth["moves"] if t >= m["end"]), default=9)
        gain += .45 * ((1.22 if hand else 1.0) - gain)
        warm += .3 * ((1 if hand else 0) - warm)
        blur = 2.2 if since < .5 else .7      # out of focus just after the hand leaves
    im = cv2.GaussianBlur(im, (0, 0), blur).astype(np.float32)
    im *= gain * np.float32([1 - .06 * warm, 1, 1 + .05 * warm])
    im += rng.normal(0, 4, im.shape[:2])[..., None] + rng.normal(0, 2.5, im.shape)
    im = np.clip(im, 0, 255).astype(np.uint8)
    if video is None:
        video = cv2.VideoWriter(out, cv2.VideoWriter_fourcc(*"mp4v"), truth["fps"], im.shape[1::-1])
        assert video.isOpened()
    video.write(im)
video.release()
