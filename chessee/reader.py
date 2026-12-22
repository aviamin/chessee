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
    CHANGE = 5, 14      # colour difference where a change starts to count, and counts fully
    TOUCHED = .2        # share of a piece's outline that must change on every square of a move
    PATIENCE = .6       # seconds of puzzling pictures, over one or more pauses, before asking
    MARGIN = .10        # lead over the runner-up needed to accept a move

    def __init__(self, corners, size, fps):
        s = self.SCALE
        self.size = int(size[0] * s), int(size[1] * s)
        self.cam = Camera(np.float32(corners) * s, self.size)
        self.board = chess.Board()
        self.wait = max(2, round(.4 * fps))
        self.last = self.known = self.steady = self.shift = None
        self.quiet = self.puzzled = 0
        self.patience = round(self.PATIENCE * fps)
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

    def difference(self, a, b, zone=None):
        """How much each pixel changed, ignoring overall brightness and tint."""
        z = self.zone if zone is None else zone
        b = b * np.median((a[z] + 1) / (b[z] + 1), axis=0)
        a, b = (cv2.cvtColor(np.clip(v / 255, 0, 1).astype(np.float32), cv2.COLOR_BGR2LAB) for v in (a, b))
        d = a - b
        d[..., 0] *= 1.5            # shadows change brightness more than colour
        return np.sqrt((d ** 2).sum(-1))

    def align(self, picture):
        """Undo camera movement, so squares stay where the clicked corners put them."""
        old, new = (cv2.cvtColor(np.clip(v, 0, 255).astype(np.uint8), cv2.COLOR_BGR2GRAY) for v in (self.known, picture))
        spots = cv2.goodFeaturesToTrack(old, 400, .01, 6, mask=self.zone.astype(np.uint8))
        if spots is None:
            return picture
        # start from the last known shift, so a knocked camera stays corrected
        start = spots if self.shift is None else cv2.perspectiveTransform(spots, self.shift)
        moved, found, _ = cv2.calcOpticalFlowPyrLK(old, new, spots, start.copy(), winSize=(21, 21), maxLevel=3,
                                                   flags=cv2.OPTFLOW_USE_INITIAL_FLOW)
        ok = found.ravel() == 1
        if ok.sum() < 30:
            return picture
        # several estimates, keeping whichever makes the two pictures agree best
        options = [] if self.shift is None else [self.shift]
        for method, reach in ((cv2.RANSAC, 1.0), (cv2.RANSAC, .4), (cv2.LMEDS, 1.0)):
            H, inliers = cv2.findHomography(spots[ok], moved[ok], method, reach)
            if H is not None and inliers.sum() >= max(25, .4 * ok.sum()):
                options.append(H)
        if not options:
            return picture

        def error(H):
            again = cv2.warpPerspective(new, H, self.size, flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP,
                                        borderMode=cv2.BORDER_REPLICATE)
            return cv2.mean(cv2.absdiff(old, again), self.zone.astype(np.uint8))[0]
        self.shift = H = min(options, key=error)
        return cv2.warpPerspective(picture, H, self.size, flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP,
                                   borderMode=cv2.BORDER_REPLICATE)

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

    def least_touched(self, changed, move):
        """The smallest share changed among the squares this move involves.

        Near zero means the move is only half done, for example when a captured
        piece has been lifted off but its capturer has not moved yet.
        """
        flat = changed.ravel()
        return min(float(flat[self.shape(*p)].mean()) for p in self.pieces(move))

    def two_moves(self, changed, first):
        """Like candidates, for two moves played before the board was seen still."""
        flat, total = changed.ravel(), max(1, (changed * self.zone).sum())
        light, out = self.light, []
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
        total = max(1, (changed * self.zone).sum())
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
        self.light = light = int(np.argmax(self.light_votes + scores.max(1)))
        return sorted(((float(v), m) for v, m in zip(scores[light], moves)), key=lambda c: -c[0])

    def accept(self, *moves):
        """Play the moves seen so far: the reader's own, or a person's answer to 'not sure'."""
        if len(moves) == 1 and moves[0] in self.moves:      # two at once are too mixed to learn the light from
            self.light_votes += np.clip(self.light_fit[:, self.moves.index(moves[0])], 0, 1)
        for move in moves:
            self.board.push(move)
        self.known, self.puzzled = self.steady, 0

    def puzzle(self, info):
        """Two moves fit equally: ask soon. Nothing fits: wait longer, a hand may be in the way."""
        fit = info["best"][0][0] if info["best"] else 0
        self.puzzled += 2 if fit >= .5 else 1 if fit > 0 else .5
        return (UNSURE if self.puzzled > self.patience else MOVING), [], info

    def feed(self, frame):
        """One video frame in; (state, moves just read, details) out."""
        small = cv2.resize(frame, self.size, interpolation=cv2.INTER_AREA)
        picture = cv2.GaussianBlur(small, (0, 0), 1.5).astype(np.float32)
        if self.last is None:
            self.last = self.known = self.steady = picture
            return STILL, [], {}
        # a coarse picture shows hands moving but not the camera refocusing
        a, b, zone = (cv2.resize(v, None, fx=.25, fy=.25, interpolation=cv2.INTER_AREA)
                      for v in (self.last, picture, self.zone.astype(np.float32)))
        motion = 16 * ((self.difference(a, b, zone > .5) > 10) & (zone > .5)).sum() / self.square_area
        before, self.last = self.last, picture
        self.quiet = 0 if motion > .2 else self.quiet + 1
        glimpse = self.quiet < self.wait        # still so far, but only just
        if not self.quiet:
            return MOVING, [], dict(motion=motion)
        self.steady = self.align((picture + before) / 2)
        low, high = self.CHANGE
        changed = np.clip((self.difference(self.known, self.steady) - low) / (high - low), 0, 1).astype(np.float32)
        changed = cv2.morphologyEx(changed, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8)) * self.zone
        amount = changed.sum() / self.square_area
        if amount < .12:
            if glimpse:
                return MOVING, [], dict(amount=amount)
            self.known = .8 * self.known + .2 * self.steady      # follow slow light changes
            self.puzzled = 0
            return STILL, [], dict(amount=amount)
        best = self.candidates(changed)
        if not best:
            return self.puzzle(dict(amount=amount, best=[]))
        lead = best[0][0] - (best[1][0] if len(best) > 1 else 0)
        info = dict(amount=amount, best=[(round(s, 2), self.board.san(m)) for s, m in best[:3]])
        info["touched"] = touched = round(self.least_touched(changed, best[0][1]), 2)
        if glimpse:         # take only a very clear move from a glimpse
            if best[0][0] < .6 or lead < .25 or touched < self.TOUCHED:
                return MOVING, [], info
        elif best[0][0] < .6:
            two = self.two_moves(changed, best)
            if two and two[0][0] > best[0][0] + .12:
                info["best"] = [(round(v, 2), a.uci() + " " + b.uci()) for v, a, b in two[:3]]
                if two[0][0] < .6 or (len(two) > 1 and two[0][0] - two[1][0] < 1.5 * self.MARGIN):
                    return self.puzzle(info)
                self.accept(*two[0][1:])
                return MOVED, list(two[0][1:]), info
        # a promotion swaps pieces, so even the right move explains less: allow that if nothing else is close
        if best[0][0] < (.25 if lead > .25 else .3) or lead < self.MARGIN or touched < self.TOUCHED:
            if best[0][0] < -.5 and amount < .3 and self.quiet > self.wait + 2:
                self.known, self.puzzled = self.steady, 0        # a piece was only nudged
                return STILL, [], info
            return self.puzzle(info)
        self.accept(best[0][1])
        return MOVED, [best[0][1]], info
