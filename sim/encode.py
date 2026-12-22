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
for f in files:
    im = cv2.GaussianBlur(cv2.imread(f), (0, 0), .7).astype(np.float32)
    im += rng.normal(0, 4, im.shape[:2])[..., None] + rng.normal(0, 2.5, im.shape)
    im = np.clip(im, 0, 255).astype(np.uint8)
    if video is None:
        video = cv2.VideoWriter(out, cv2.VideoWriter_fourcc(*"mp4v"), truth["fps"], im.shape[1::-1])
        assert video.isOpened()
    video.write(im)
video.release()
