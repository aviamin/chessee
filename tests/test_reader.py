import math

import chess
import cv2
import numpy as np
import pytest

from chessee.reader import MOVED, MOVING, STILL, Camera, Reader
from game import MOVES, Game

SIZE = (1280, 720)


def corners(elevation, turn, distance=18, focal=1067):
    """Where a camera at this angle sees a1, h1, h8 and a8."""
    e, a = math.radians(elevation), math.radians(turn)
    eye = distance * np.array([math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e)])
    forward = -eye / distance
    right = np.cross(forward, (0, 0, 1))
    right /= np.linalg.norm(right)
    R = np.array([right, np.cross(forward, right), forward])
    p = (np.array([(-4, -4, 0), (4, -4, 0), (4, 4, 0), (-4, 4, 0)]) - eye) @ R.T
    return p[:, :2] / p[:, 2:] * focal + np.array(SIZE) / 2


def mask_of(reader, move):
    m = np.zeros(reader.size[::-1], bool)
    m.ravel()[reader.footprint(reader.pieces(move))[0]] = True
    return m


ANGLES = [(68, 8), (48, 82), (32, -14), (47, 40)]


@pytest.mark.parametrize("angle", ANGLES)
def test_camera_is_recovered_from_four_corners(angle):
    c = corners(*angle)
    camera = Camera(c, SIZE)
    assert camera.K[0, 0] == pytest.approx(1067, rel=.02)
    assert np.allclose(camera([(-4, -4, 0), (4, 4, 0)]), c[[0, 2]], atol=1)


@pytest.mark.parametrize("angle", ANGLES)
def test_every_move_is_the_best_match_for_its_own_change(angle):
    reader = Reader(corners(*angle), SIZE, 5)
    for san in MOVES:
        move = reader.board.parse_san(san)
        assert reader.candidates(mask_of(reader, move))[0][1] == move, san
        reader.accept(move)


def test_waits_for_a_still_board_before_naming_the_move():
    reader = Reader(corners(68, 8), SIZE, 5)
    before = np.full((*SIZE[::-1], 3), 120, np.uint8)
    e4 = reader.board.parse_san("e4")
    after = before.copy()
    mask = cv2.resize(mask_of(reader, e4).astype(np.uint8), SIZE, interpolation=cv2.INTER_NEAREST) > 0
    after[mask] = (40, 90, 220)
    assert [reader.feed(before)[0] for _ in range(3)][-1] == STILL
    assert reader.feed(after)[0] == MOVING
    results = [reader.feed(after) for _ in range(3)]
    assert (MOVED, [e4]) in [r[:2] for r in results]
    assert results[-1][0] == STILL


def test_scripted_game_ends_with_pieces_on_the_right_squares():
    game, board = Game(1), chess.Board()
    for m in game.moves:
        board.push_uci(m["uci"])
    on_board = {(round(x + 3.5), round(y + 3.5))
                for x, y, _ in (game.position(i, game.duration) for i in range(32)) if abs(x) < 4.5}
    assert on_board == {(chess.square_file(s), chess.square_rank(s)) for s in board.piece_map()}


def test_reads_two_quick_moves_seen_as_one_change():
    reader = Reader(corners(47, 40), SIZE, 5)
    for san in MOVES[:6]:
        move = reader.board.parse_san(san)
        reader.candidates(mask_of(reader, move))
        reader.accept(move)
    one = reader.board.parse_san(MOVES[6])
    changed = mask_of(reader, one)
    reader.board.push(one)
    two = reader.board.parse_san(MOVES[7])
    changed |= mask_of(reader, two)
    reader.board.pop()
    assert reader.two_moves(changed, reader.candidates(changed))[0][1:] == (one, two)


def test_half_finished_capture_is_not_a_move():
    reader = Reader(corners(47, 40), SIZE, 5)
    for san in ("e4", "d5"):
        reader.board.push_san(san)
    take = reader.board.parse_san("exd5")

    def changed(*squares):
        flat = np.zeros(reader.size[0] * reader.size[1], np.float32)
        for s in squares:
            flat[reader.shape(s, chess.PAWN)] = 1
        return flat.reshape(reader.size[::-1])

    # only the captured pawn is gone; the capturing one has not moved yet
    assert reader.least_touched(changed(chess.D5), take) < reader.TOUCHED
    assert reader.least_touched(changed(chess.D5, chess.E4), take) == 1


def test_a_knocked_camera_is_lined_up_again():
    reader = Reader(corners(68, 8), SIZE, 5)
    noise = np.random.default_rng(0).integers(0, 255, (45, 80, 3), np.uint8)
    before = cv2.resize(noise, SIZE, interpolation=cv2.INTER_CUBIC)
    after = cv2.warpAffine(before, np.float32([[1, .004, 9], [-.004, 1, -7]]), SIZE, borderMode=cv2.BORDER_REFLECT)
    for _ in range(3):
        reader.feed(before)
    states = [reader.feed(after)[0] for _ in range(5)]
    assert states[0] == MOVING and states[-1] == STILL
    assert not reader.board.move_stack
