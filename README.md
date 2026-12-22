# Chessee

**Turn a video of a real chess board into a list of moves, using only a camera.**

![The same simulated game filmed from six camera angles](docs/images/simulated-views.jpg)

Electronic boards record a game with sensors under every square. Chessee aims to do the same with a phone on a stand and the set you already own.

> **Status: early prototype.** The move reader works on simulated video (results below). It has not been tested on real footage yet, and there is no app to install.

## How it works

1. **Find the camera.** You mark the four corners of the board. From those, Chessee works out where the camera is and where a piece on any square would appear in the picture.
2. **Wait for a still board.** While a hand is reaching in, it only watches.
3. **Compare with the last position.** Moving a piece changes the picture where it left and where it landed.
4. **Match a legal move.** Each legal move predicts a different change. The best match wins, if it is clearly ahead.
5. **Ask when unsure.** One wrong move would spoil every move after it, so a close call is reported instead of guessed.

Games start from the normal starting position, so Chessee follows the pieces and never has to recognize one by its shape.

At every moment it reports one of four states:

| State | Meaning |
|---|---|
| `nothing moved` | The board matches the last known position |
| `someone moving` | There is movement over the board |
| `move made` | The board is still again and one legal move fits |
| `not sure` | No move fits clearly |

## The simulator

Filming and labelling test games by hand is slow, so `sim/` renders them in Blender. Each video shows a 20-move game (10 by each side) with captures and castling on both sides, along with:

- a wood set and a green and white tournament set
- six camera angles, from 68° down to 32° above the table
- hands reaching in, shadows, glare, drifting light and a slightly shaky camera

The correct moves are saved with each video, so the reader can be scored automatically.

## Results so far

One simulated game of 20 moves, seen from six angles. The reader was adjusted using two of the videos, then tested unchanged on the other four.

| View | Used for tuning | Read by itself | Wrong | Asked |
|---|---|---|---|---|
| Wood, high | yes | 20/20 | 0 | 0 |
| Green, corner | yes | 19/20 | 0 | 1 |
| Wood, side | no | 20/20 | 0 | 0 |
| Wood, low | no | 20/20 | 0 | 0 |
| Green, high | no | 20/20 | 0 | 0 |
| Green, low | no | 19/20 | 0 | 1 |

When the reader asks, the scorer answers with the correct move, as a person would.

**Limits of this test:** every video shows the same sequence of moves, the hands are simplified, and the reader was given the simulated pieces' heights. Changing those heights by 20% either way still gave no wrong moves and at most one question per video. Real sets, lighting and hands will be harder.

## Try it

Requires Python 3.11.

```sh
git clone https://github.com/aviamin/chessee.git
cd chessee
pip install -e ".[sim,dev]"
pytest
```

Render one picture of the simulated board, 3 seconds into the game:

```sh
python sim/render.py wood_low out --times 3
```

The GPU setup has only been tried on Windows with an AMD graphics chip.

## Project layout

| Path | Contents |
|---|---|
| `chessee/reader.py` | Camera geometry and the move reader |
| `sim/game.py` | The scripted game: where every piece and hand is over time |
| `sim/render.py` | The Blender scene and the camera views |
| `sim/encode.py` | Turns rendered frames into phone-like video |
| `sim/score.py` | Scores the reader against the correct moves |
| `tests/` | Automated tests |

## Roadmap

- [x] Simulator for test videos
- [x] Read a full simulated game from every angle
- [ ] Read real games filmed on a phone
- [ ] Live board and a move list to paste into an analysis board
- [ ] Find the board corners automatically

Chessee is meant for recording, reviewing and practice, not for getting help during a game.

## License

[MIT](LICENSE)
