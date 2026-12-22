"""The scripted game and its timeline: where every piece and hand is at time t.

Units: one board square = 1.0. a1's centre is (-3.5, -3.5); White sits at -y.
"""
import math
import random

import chess

MOVES = ("e4 e5 Nf3 Nc6 Bb5 a6 Bxc6 dxc6 O-O Bg4 "
         "h3 Bxf3 Qxf3 Nf6 d3 Bd6 Bg5 Qe7 Nd2 O-O-O").split()
FPS = 5
GAMES = {
    "main": MOVES,
    # en passant and promotion by White, then by Black
    "promote": "e4 d5 e5 f5 exf6 e5 fxg7 Nf6 gxh8=Q Bf5 d4 exd4 Qxd4 Nc6 Qhxf6 Qxf6 Qxf6 Nb4 Bb5 c6".split(),
    "promote_black": "a3 e5 h3 e4 d4 exd3 Nf3 dxc2 Nc3 cxd1=Q Nxd1 Nf6 Bf4 d5 e3 Bd6 Bxd6 Qxd6 Be2 O-O".split(),
    "trades": "e4 e5 d4 exd4 Qxd4 Nc6 Qe3 Nf6 Nc3 Bb4 Bd2 O-O O-O-O Re8 Qg3 Nxe4 Nxe4 Rxe4 Bxb4 Nxb4".split(),
    "gambit": "d4 d5 c4 e6 Nc3 Nf6 cxd5 exd5 Bg5 Be7 e3 O-O Bd3 Nbd7 Qc2 Re8 Nge2 Nf8 O-O-O Be6".split(),
    "najdorf": "e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 a6 Be3 e5 Nb3 Be6 f3 Be7 Qd2 O-O O-O-O Nbd7".split(),
}
HEIGHT = {"P": .86, "R": .98, "N": 1.2, "B": 1.3, "Q": 1.55, "K": 1.75}


def xy(square):
    return chess.square_file(square) - 3.5, chess.square_rank(square) - 3.5


def ease(u):
    u = min(1, max(0, u))
    return u * u * (3 - 2 * u)


class Game:
    def __init__(self, seed, name="main", quirks=()):
        """quirks: slide, offset, fast, nudge, rest (see the messy views in render.py)."""
        rng = random.Random(seed)
        odd = random.Random(seed + 1000)    # separate, so quirks leave the rest unchanged
        spread = .1 if "offset" in quirks else .05
        self.nudges = []       # (piece, time, dx, dy)
        self.slides = set()    # carries, by number, that stay on the board
        board = chess.Board()
        self.kind, self.color, self.start, self.spin = [], [], [], []
        self.carries = []      # (piece, t0, t1, from, to)
        self.hands = {True: [], False: []}   # colour -> [(t, (x, y, z))]
        self.moves = []        # truth: san, uci, start and end time
        at, tray = {}, {True: 0, False: 0}

        def place(sq):
            x, y = xy(sq)
            return tuple(v + min(.2, max(-.2, rng.gauss(0, spread))) for v in (x, y))

        for sq, p in board.piece_map().items():
            at[sq] = len(self.kind)
            self.kind.append(p.symbol().upper())
            self.color.append(p.color)
            self.start.append(place(sq))
            self.spin.append(rng.gauss(0, .2) + (0 if p.color else math.pi))

        # spare queens wait beside the board for promotions
        spare = {}
        for c in (True, False):
            if any("=Q" in san for san in GAMES[name][0 if c else 1::2]):
                spare[c] = len(self.kind)
                self.kind.append("Q")
                self.color.append(c)
                self.start.append((5.6, 3.4) if c else (-5.6, -3.4))
                self.spin.append(0)

        t = 2.0
        for san in GAMES[name]:
            move, me = board.parse_san(san), board.turn
            jobs = []
            if board.is_capture(move):
                taken = move.to_square
                if board.is_en_passant(move):
                    taken = chess.square(chess.square_file(taken), chess.square_rank(move.from_square))
                victim = at.pop(taken)
                n = tray[me]
                tray[me] += 1
                side = 1 if me else -1
                jobs.append((victim, xy(taken), (side * (5.4 + .8 * (n % 2)), side * (-3 + .9 * n))))
            jobs.append((at.pop(move.from_square), xy(move.from_square), place(move.to_square)))
            at[move.to_square] = jobs[-1][0]
            if move.promotion:      # the pawn leaves and a queen takes its place
                pawn, _, spot = jobs.pop()
                side = 1 if me else -1
                jobs.append((pawn, None, (side * 6.2, side * 1.5)))
                jobs.append((spare[me], None, spot))
                at[move.to_square] = spare[me]
            if board.is_castling(move):
                r = chess.square_rank(move.to_square)
                f0, f1 = (7, 5) if chess.square_file(move.to_square) == 6 else (0, 3)
                rook = at.pop(chess.square(f0, r))
                at[chess.square(f1, r)] = rook
                jobs.append((rook, xy(chess.square(f0, r)), place(chess.square(f1, r))))
            t0, rest = t, (1.5, -11, 3) if me else (-1.5, 11, 3)
            keys = self.hands[me]
            keys.append((t, rest))
            quick = .6 if "fast" in quirks else 1
            t += quick * rng.uniform(.45, .65)
            for i, (piece, a, b) in enumerate(jobs):
                z = HEIGHT[self.kind[piece]] - .12
                if i:
                    t += .3
                a = self.position(piece, t)[:2]
                capture_or_swap = abs(b[0]) > 5 or abs(a[0]) > 5
                if "slide" in quirks and not capture_or_swap and self.kind[piece] != "N" and odd.random() < .6:
                    self.slides.add(len(self.carries))
                keys += [(t, (*a, z)), (t + .15, (*a, z))]
                t1 = t + .15 + quick * rng.uniform(.4, .6)
                self.carries.append((piece, t + .15, t1, a, b))
                keys += [(t1, (*b, z)), (t1 + .12, (*b, z))]
                t = t1 + .12
            if "nudge" in quirks and odd.random() < .3:
                near = [p for sq, p in at.items() if p != jobs[-1][0] and chess.square_distance(sq, move.to_square) == 1]
                if near:
                    self.nudges.append((odd.choice(near), t, odd.uniform(-.12, .12), odd.uniform(-.12, .12)))
            if "rest" in quirks and odd.random() < .3:
                # the hand stops and lies still over the player's own edge of the board
                spot = (odd.uniform(-2, 3), -3.4 if me else 3.4, 1.9)
                keys += [(t + .4, spot), (t + .4 + odd.uniform(1.2, 2), spot)]
                t = keys[-1][0]
            t += quick * rng.uniform(.4, .55)
            keys.append((t, rest))
            self.moves.append(dict(san=san, uci=move.uci(), start=t0, end=t))
            board.push(move)
            t += rng.uniform(.6, 1.1) if quick == 1 else odd.choice((.25, .5, .7, .9))
        self.duration = t + .5
        self.frames = int(self.duration * FPS)

    def position(self, piece, t):
        x, y = self.start[piece]
        z, last = 0, -1
        for i, (p, t0, t1, a, b) in enumerate(self.carries):
            if p == piece and t >= t0:
                u = ease((t - t0) / (t1 - t0))
                x, y = a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u
                z = 1.5 * math.sin(math.pi * u) ** .7 if 0 < u < 1 and i not in self.slides else 0
                last = t1
        for p, when, dx, dy in self.nudges:
            if p == piece and last < when <= t:
                x, y = x + dx, y + dy
        return x, y, z

    def hand(self, color, t):
        """Fingertip position, or None while the hand is away."""
        for (t0, a), (t1, b) in zip(self.hands[color], self.hands[color][1:]):
            if t0 <= t < t1:
                if math.dist(a[:2], b[:2]) < 1e-6 and abs(a[1]) > 10:
                    return None
                if abs(a[1]) > 10 and abs(b[1]) > 10:
                    return None
                u = ease((t - t0) / (t1 - t0))
                x, y, z = (p + (q - p) * u for p, q in zip(a, b))
                away = abs(a[1]) > 10 or abs(b[1]) > 10
                return x, y, z + (0 if away else 1.5 * math.sin(math.pi * u) ** .7 if 0 < u < 1 else 0)
        return None
