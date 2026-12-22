"""Move reader: a video and the four board corners in, moves and states out.

Idea: whenever the board is still, compare it with the last known position, and
find the legal move whose pieces would change exactly those parts of the picture.
Moving a piece moves its shadow too, so the direction of the light is worked out
along the way: it is the one that explains all the changes seen so far.
"""
import chess
import cv2
import numpy as np

HEIGHT = {chess.PAWN: .85, chess.ROOK: 1.0, chess.KNIGHT: 1.2, chess.BISHOP: 1.3, chess.QUEEN: 1.55, chess.KING: 1.75}
RADIUS = .3
# possible shadows on the board: (x, y) reach per unit of piece height, or none
LIGHTS = [None] + [(n * np.cos(a), n * np.sin(a)) for n in (.4, .8, 1.4) for a in np.arange(16) * np.pi / 8]
CHANGED, SAME, SHADOW_SAME = 1.0, -.35, -.05     # evidence per pixel for a move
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
        self.light_votes = np.zeros(len(LIGHTS))
        self.moves, self.light_fit = [], None
        zone = np.zeros(self.size[::-1], np.uint8)
        box = [(x, y, z) for x in (-4.1, 4.1) for y in (-4.1, 4.1) for z in (0, 1.6)]
        cv2.fillConvexPoly(zone, cv2.convexHull(self.cam(box)).astype(np.int32), 1)
        self.zone = zone > 0
        self.square_area = self.zone.sum() / 64

    def draw(self, outlines):
        """Pixel numbers inside any of these outlines, given as 3D points."""
        hulls = [cv2.convexHull(self.cam(points)).astype(np.int32) for points in outlines]
        x, y, w, h = cv2.boundingRect(np.concatenate(hulls))
        x0, y0 = max(x, 0), max(y, 0)
        x1, y1 = min(x + w, self.size[0]), min(y + h, self.size[1])
        if x1 <= x0 or y1 <= y0:
            return np.empty(0, int)
        m = np.zeros((y1 - y0, x1 - x0), np.uint8)
        for hull in hulls:
            cv2.fillConvexPoly(m, hull - (x0, y0), 1)
        rows, cols = np.nonzero((m > 0) & self.zone[y0:y1, x0:x1])
        return (rows + y0) * self.size[0] + cols + x0

    def shape(self, square, kind):
        """Pixels a piece of this kind covers when standing on this square."""
        if (square, kind) not in self.shapes:
            x, y = chess.square_file(square) - 3.5, chess.square_rank(square) - 3.5
            a = np.linspace(0, 2 * np.pi, 16, endpoint=False)
            self.shapes[square, kind] = self.draw(
                [(x + r * np.cos(q), y + r * np.sin(q), z) for z, r in ends for q in a]
                for ends in (((0, RADIUS), (.3, .2)), ((.3, .17), (HEIGHT[kind], .17))))
        return self.shapes[square, kind]

    def shadow(self, square, kind, light):
        """Pixels its shadow covers under this light."""
        if light == 0:
            return np.empty(0, int)
        if (square, kind, light) not in self.shapes:
            x, y = chess.square_file(square) - 3.5, chess.square_rank(square) - 3.5
            dx, dy = (v * HEIGHT[kind] for v in LIGHTS[light])
            a = np.linspace(0, 2 * np.pi, 16, endpoint=False)
            self.shapes[square, kind, light] = self.draw([
                [(x + u * dx + r * np.cos(q), y + u * dy + r * np.sin(q), 0) for u, r in ((0, RADIUS), (1, .15)) for q in a]])
        return self.shapes[square, kind, light]

    def difference(self, a, b):
        """How much each pixel changed, ignoring slow changes in brightness."""
        d = a - b
        z = self.zone
        d = d - np.median(d[z], axis=0)
        d[..., 0] *= .6             # shadows change brightness more than colour
        return np.sqrt((d ** 2).sum(-1))

    def pieces(self, move):
        """The (square, kind) pairs that appear or disappear with this move."""
        b = self.board
        kind = b.piece_type_at(move.from_square)
        out = [(move.from_square, kind), (move.to_square, move.promotion or kind)]
        if b.is_en_passant(move):
            out.append((chess.square(chess.square_file(move.to_square), chess.square_rank(move.from_square)), chess.PAWN))
        elif b.is_capture(move):
            out.append((move.to_square, b.piece_type_at(move.to_square)))
        if b.is_castling(move):
            r = chess.square_rank(move.to_square)
            f0, f1 = (7, 5) if chess.square_file(move.to_square) == 6 else (0, 3)
            out += [(chess.square(f0, r), chess.ROOK), (chess.square(f1, r), chess.ROOK)]
        return out

    def footprint(self, pairs, light=0):
        """Pixels covered by these (square, kind) pieces, then by their shadows only."""
        solid = np.unique(np.concatenate([self.shape(*p) for p in pairs]))
        shade = np.unique(np.concatenate([self.shadow(*p, light) for p in pairs]))
        return solid, np.setdiff1d(shade, solid, assume_unique=True)

    def fit(self, flat, total, pairs, light):
        """How well these pieces changing explains the changed pixels; 1.0 is perfect."""
        solid, shade = self.footprint(pairs, light)
        hit, dark = flat[solid].sum(), flat[shade].sum()
        return float(CHANGED * (hit + dark) + SAME * (len(solid) - hit) + SHADOW_SAME * (len(shade) - dark)) / total

    def two_moves(self, changed, first):
        """Like candidates, for two moves played before the board was seen still."""
        flat, total = changed.ravel(), max(1, (changed & self.zone).sum())
        light = int(np.argmax(self.light_votes))
        out = []
        for _, one in first[:6]:
            pairs = self.pieces(one)
            self.board.push(one)
            for two in self.board.legal_moves:
                if two.promotion in (None, chess.QUEEN):
                    out.append((self.fit(flat, total, pairs + self.pieces(two), light), one, two))
            self.board.pop()
        return sorted(out, key=lambda c: -c[0])

    def candidates(self, changed):
        """Legal moves, best first, as (score, move); 1.0 would be a perfect match."""
        flat = changed.ravel()
        total = max(1, (changed & self.zone).sum())
        moves = [m for m in self.board.legal_moves if m.promotion in (None, chess.QUEEN)]
        if not moves:
            return []
        # after a few moves the light is known well enough to try only the best guesses
        tried = np.argsort(-self.light_votes)[:6] if self.light_votes.max() > 1.5 else range(len(LIGHTS))
        pairs = [self.pieces(m) for m in moves]
        scores = np.full((len(LIGHTS), len(moves)), -9.0)
        for light in tried:
            for i, m in enumerate(moves):
                scores[light, i] = self.fit(flat, total, pairs[i], light)
        self.light_fit = scores
        self.moves = moves
        light = int(np.argmax(self.light_votes + scores.max(1)))
        return sorted(((float(v), m) for v, m in zip(scores[light], moves)), key=lambda c: -c[0])

    def accept(self, move):
        """Play a move: the reader's own, or a person's answer to 'not sure'."""
        if move in self.moves:
            self.light_votes += np.clip(self.light_fit[:, self.moves.index(move)], 0, 1)
        self.board.push(move)
        self.known = self.last

    def feed(self, frame):
        """One video frame in; (state, moves just read, details) out."""
        small = cv2.resize(frame, self.size, interpolation=cv2.INTER_AREA)
        lab = cv2.cvtColor(cv2.GaussianBlur(small, (0, 0), 1.5), cv2.COLOR_BGR2LAB).astype(np.float32)
        if self.last is None:
            self.last = self.known = lab
            return STILL, [], {}
        motion = ((self.difference(lab, self.last) > 9) & self.zone).sum() / self.square_area
        self.last = lab
        self.quiet = 0 if motion > .06 else self.quiet + 1
        if self.quiet < self.wait:
            return MOVING, [], dict(motion=motion)
        changed = self.difference(lab, self.known) > self.CHANGE
        changed = cv2.morphologyEx(changed.astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8)) > 0
        amount = (changed & self.zone).sum() / self.square_area
        if amount < .12:
            self.known = .8 * self.known + .2 * lab      # follow slow light changes
            return STILL, [], dict(amount=amount)
        best = self.candidates(changed)
        if not best:
            return UNSURE, [], dict(amount=amount, best=[])
        lead = best[0][0] - (best[1][0] if len(best) > 1 else 0)
        info = dict(amount=amount, best=[(round(s, 2), self.board.san(m)) for s, m in best[:3]])
        if best[0][0] < .6 and self.light_votes.max() > 1.5:
            two = self.two_moves(changed, best)
            if two and two[0][0] > best[0][0] + .12:
                info["best"] = [(round(v, 2), a.uci() + " " + b.uci()) for v, a, b in two[:3]]
                if two[0][0] < .5 or (len(two) > 1 and two[0][0] - two[1][0] < self.MARGIN):
                    return UNSURE, [], info
                self.moves = []         # too mixed to learn the light from
                for move in two[0][1:]:
                    self.accept(move)
                return MOVED, list(two[0][1:]), info
        if best[0][0] < .3 or lead < self.MARGIN:
            return UNSURE, [], info
        self.accept(best[0][1])
        return MOVED, [best[0][1]], info
