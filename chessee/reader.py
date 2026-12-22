"""Move reader: a video and the four board corners in, moves and states out.

Idea: whenever the board is still, compare it with the last known position, and
find the legal move whose pieces would change exactly those parts of the picture.
"""
import chess
import cv2
import numpy as np

HEIGHT = {chess.PAWN: .85, chess.ROOK: 1.0, chess.KNIGHT: 1.2, chess.BISHOP: 1.3, chess.QUEEN: 1.55, chess.KING: 1.75}
RADIUS = .3
STILL, MOVING, MOVED, UNSURE = "nothing moved", "someone moving", "move made", "not sure"


class Camera:
    """Where the camera is, worked out from the corners a1, h1, h8, a8."""

    def __init__(self, corners, size):
        w, h = size
        world = np.float32([(-4, -4), (4, -4), (4, 4), (-4, 4)])
        H = cv2.getPerspectiveTransform(world, np.float32(corners)).astype(float)
        c = np.array([w / 2, h / 2])
        A = np.array([[1, 0, -c[0]], [0, 1, -c[1]], [0, 0, 1]]) @ H
        a, b = A[:, 0], A[:, 1]
        # the board's two directions are square to each other and equally long
        rows = np.array([[a[0] * b[0] + a[1] * b[1]], [a[0]**2 + a[1]**2 - b[0]**2 - b[1]**2]])
        rhs = np.array([-a[2] * b[2], b[2]**2 - a[2]**2])
        inv = np.linalg.lstsq(rows, rhs, rcond=None)[0][0]
        f = 1 / np.sqrt(inv) if inv > 0 else w * .8
        f = float(np.clip(f, w * .5, w * 2))
        K = np.array([[f, 0, c[0]], [0, f, c[1]], [0, 0, 1]])
        obj = np.float32([(*p, 0) for p in world])
        _, r, t = cv2.solvePnP(obj, np.float32(corners), K, None, flags=cv2.SOLVEPNP_IPPE)
        self.r, self.t, self.K = r, t, K

    def __call__(self, points):
        return cv2.projectPoints(np.float32(points), self.r, self.t, self.K, None)[0][:, 0]


class Reader:
    SCALE = .5          # work at half size
    CHANGE = 14         # colour difference that counts as a change
    MARGIN = .10        # lead over the runner-up needed to accept a move

    def __init__(self, corners, size, fps):
        s = self.SCALE
        self.size = int(size[0] * s), int(size[1] * s)
        self.cam = Camera(np.float32(corners) * s, self.size)
        self.board = chess.Board()
        self.wait = max(2, round(.4 * fps))
        self.last = self.known = None
        self.quiet = 0
        self.shapes = {}
        zone = np.zeros(self.size[::-1], np.uint8)
        box = [(x, y, z) for x in (-4.1, 4.1) for y in (-4.1, 4.1) for z in (0, 1.6)]
        cv2.fillConvexPoly(zone, cv2.convexHull(self.cam(box)).astype(np.int32), 1)
        self.zone = zone > 0
        self.square_area = self.zone.sum() / 64

    def shape(self, square, kind):
        """Pixels a piece of this kind covers when standing on this square."""
        if (square, kind) not in self.shapes:
            x, y = chess.square_file(square) - 3.5, chess.square_rank(square) - 3.5
            a = np.linspace(0, 2 * np.pi, 16, endpoint=False)
            m = np.zeros(self.size[::-1], np.uint8)
            top = HEIGHT[kind]
            for z0, z1, r0, r1 in ((0, .3, RADIUS, .2), (.3, top, .17, .17)):
                ring = [(x + r * np.cos(q), y + r * np.sin(q), z) for z, r in ((z0, r0), (z1, r1)) for q in a]
                cv2.fillConvexPoly(m, cv2.convexHull(self.cam(ring)).astype(np.int32), 1)
            self.shapes[square, kind] = m > 0
        return self.shapes[square, kind]

    def difference(self, a, b):
        """How much each pixel changed, ignoring slow changes in brightness."""
        d = a - b
        z = self.zone
        d = d - np.median(d[z], axis=0)
        d[..., 0] *= .6             # shadows change brightness more than colour
        return np.sqrt((d ** 2).sum(-1))

    def footprint(self, move):
        b = self.board
        kind = b.piece_type_at(move.from_square)
        m = self.shape(move.from_square, kind) | self.shape(move.to_square, move.promotion or kind)
        if b.is_en_passant(move):
            m = m | self.shape(chess.square(chess.square_file(move.to_square), chess.square_rank(move.from_square)), chess.PAWN)
        elif b.is_capture(move):
            m = m | self.shape(move.to_square, b.piece_type_at(move.to_square))
        if b.is_castling(move):
            r = chess.square_rank(move.to_square)
            f0, f1 = (7, 5) if chess.square_file(move.to_square) == 6 else (0, 3)
            m = m | self.shape(chess.square(f0, r), chess.ROOK) | self.shape(chess.square(f1, r), chess.ROOK)
        return m

    def candidates(self, changed):
        """Legal moves, best first, as (score, move); 1.0 would be a perfect match."""
        gain = np.where(changed, 2.6, -1.15) * self.zone
        out = []
        for m in self.board.legal_moves:
            if m.promotion and m.promotion != chess.QUEEN:
                continue
            f = self.footprint(m)
            out.append((float(gain[f].sum()) / (2.6 * max(1, (changed & self.zone).sum())), m))
        return sorted(out, key=lambda c: -c[0])

    def feed(self, frame):
        """One video frame in; (state, move or None, details) out."""
        small = cv2.resize(frame, self.size, interpolation=cv2.INTER_AREA)
        lab = cv2.cvtColor(cv2.GaussianBlur(small, (0, 0), 1.5), cv2.COLOR_BGR2LAB).astype(np.float32)
        if self.last is None:
            self.last = self.known = lab
            return STILL, None, {}
        motion = ((self.difference(lab, self.last) > 9) & self.zone).sum() / self.square_area
        self.last = lab
        self.quiet = 0 if motion > .06 else self.quiet + 1
        if self.quiet < self.wait:
            return MOVING, None, dict(motion=motion)
        changed = self.difference(lab, self.known) > self.CHANGE
        changed = cv2.morphologyEx(changed.astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8)) > 0
        amount = (changed & self.zone).sum() / self.square_area
        if amount < .12:
            self.known = .8 * self.known + .2 * lab      # follow slow light changes
            return STILL, None, dict(amount=amount)
        best = self.candidates(changed)
        lead = best[0][0] - (best[1][0] if len(best) > 1 else 0)
        info = dict(amount=amount, best=[(round(s, 2), self.board.san(m)) for s, m in best[:3]])
        if best[0][0] < .3 or lead < self.MARGIN:
            return UNSURE, None, info
        move = best[0][1]
        self.board.push(move)
        self.known = lab
        return MOVED, move, info
