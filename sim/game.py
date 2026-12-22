"""The scripted game and its timeline: where every piece and hand is at time t.

Units: one board square = 1.0. a1's centre is (-3.5, -3.5); White sits at -y.
"""
import math
import random

import chess

MOVES = ("e4 e5 Nf3 Nc6 Bb5 a6 Bxc6 dxc6 O-O Bg4 "
         "h3 Bxf3 Qxf3 Nf6 d3 Bd6 Bg5 Qe7 Nd2 O-O-O").split()
FPS = 5
HEIGHT = {"P": .86, "R": .98, "N": 1.2, "B": 1.3, "Q": 1.55, "K": 1.75}


def xy(square):
    return chess.square_file(square) - 3.5, chess.square_rank(square) - 3.5


def ease(u):
    u = min(1, max(0, u))
    return u * u * (3 - 2 * u)


class Game:
    def __init__(self, seed):
        rng = random.Random(seed)
        board = chess.Board()
        self.kind, self.color, self.start, self.spin = [], [], [], []
        self.carries = []      # (piece, t0, t1, from, to)
        self.hands = {True: [], False: []}   # colour -> [(t, (x, y, z))]
        self.moves = []        # truth: san, uci, start and end time
        at, tray = {}, {True: 0, False: 0}

        def place(sq):
            x, y = xy(sq)
            return x + rng.gauss(0, .05), y + rng.gauss(0, .05)

        for sq, p in board.piece_map().items():
            at[sq] = len(self.kind)
            self.kind.append(p.symbol().upper())
            self.color.append(p.color)
            self.start.append(place(sq))
            self.spin.append(rng.gauss(0, .2) + (0 if p.color else math.pi))

        t = 2.0
        for san in MOVES:
            move, me = board.parse_san(san), board.turn
            jobs = []
            if board.is_capture(move):
                victim = at.pop(move.to_square)
                n = tray[me]
                tray[me] += 1
                side = 1 if me else -1
                jobs.append((victim, xy(move.to_square), (side * (5.4 + .8 * (n % 2)), side * (-3 + .9 * n))))
            jobs.append((at.pop(move.from_square), xy(move.from_square), place(move.to_square)))
            at[move.to_square] = jobs[-1][0]
            if board.is_castling(move):
                r = chess.square_rank(move.to_square)
                f0, f1 = (7, 5) if chess.square_file(move.to_square) == 6 else (0, 3)
                rook = at.pop(chess.square(f0, r))
                at[chess.square(f1, r)] = rook
                jobs.append((rook, xy(chess.square(f0, r)), place(chess.square(f1, r))))
            t0, rest = t, (1.5, -11, 3) if me else (-1.5, 11, 3)
            keys = self.hands[me]
            keys.append((t, rest))
            t += rng.uniform(.45, .65)
            for i, (piece, a, b) in enumerate(jobs):
                z = HEIGHT[self.kind[piece]] - .12
                if i:
                    t += .3
                a = self.position(piece, t)[:2]
                keys += [(t, (*a, z)), (t + .15, (*a, z))]
                t1 = t + .15 + rng.uniform(.4, .6)
                self.carries.append((piece, t + .15, t1, a, b))
                keys += [(t1, (*b, z)), (t1 + .12, (*b, z))]
                t = t1 + .12
            t += rng.uniform(.4, .55)
            keys.append((t, rest))
            self.moves.append(dict(san=san, uci=move.uci(), start=t0, end=t))
            board.push(move)
            t += rng.uniform(.6, 1.1)
        self.duration = t + .5
        self.frames = int(self.duration * FPS)

    def position(self, piece, t):
        x, y = self.start[piece]
        z = 0
        for p, t0, t1, a, b in self.carries:
            if p == piece and t >= t0:
                u = ease((t - t0) / (t1 - t0))
                x, y = a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u
                z = 1.5 * math.sin(math.pi * u) ** .7 if 0 < u < 1 else 0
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
