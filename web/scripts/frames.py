"""Send a video to stdout as raw BGR frames, for score.js."""
import sys

import cv2

video = cv2.VideoCapture(sys.argv[1])
while True:
    ok, frame = video.read()
    if not ok:
        break
    sys.stdout.buffer.write(frame.tobytes())
