# Chessee

**Turn a video of a real chess board into a list of moves, using only a camera.**

![Chessee reading a game: the video on the left, the live board and move list on the right](docs/images/web-app.jpg)

Electronic boards record a game with sensors under every square. Chessee aims to do the same with a phone on a stand and the set you already own.

> **Status: early prototype.** Chessee reads simulated games reliably (results below). It has had a first informal try with a phone and a real board, but its accuracy on real games has not been measured. There is no public website yet.

## Try it

### In the browser

Requires Node.js. The page reads moves live, on your device, from an example video, your own video or your camera. Mark the four corners of the board, then start from the normal starting position.

```sh
git clone https://github.com/aviamin/chessee.git
cd chessee/web
npm install
npm start
```

Then open http://localhost:8321.

For your own game:

1. Put the camera on a stand, high up and tilted, with the whole board in view. It has to stay still; a small knock is fine, handheld is not.
2. Set up the starting position and mark the four corners of the 64 squares.
3. Play, taking your hand away after each move. If Chessee asks about a move, pick the right one. You can keep playing while a question is open.

Phones only allow the camera on a secure (https) address, so to use one, reach the page through a tunnel such as `ngrok http 8321`. The video is processed on the phone and never uploaded.

### Python reader and simulator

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

## How it works

1. **Find the camera.** You mark the four corners of the board. From those, Chessee works out where the camera is and where a piece on any square would appear in the picture.
2. **Wait for a still board.** While a hand is reaching in, it only watches.
3. **Compare with the last position.** The new picture is lined up with the old one, in case the phone was knocked, and brightness changes are cancelled out. Moving a piece changes the picture where it left and where it landed.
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

![The same simulated game filmed from six camera angles](docs/images/simulated-views.jpg)

Filming and labelling test games by hand is slow, so `sim/` renders them in Blender. Each video shows a 20-move game (10 by each side), along with:

- a wood set and a green and white tournament set
- six camera angles, from 68° down to 32° above the table
- hands reaching in, shadows, glare, drifting light and a slightly shaky camera
- six "messy" videos with new games and angles, and the problems listed in the results below

The correct moves are saved with each video, so the reader can be scored automatically.

## Results so far

Twelve simulated videos of 20 moves each. The reader read **237 of 240 moves by itself, got none wrong**, and asked about the rest. The Python and browser versions get the same moves.

It was first adjusted using six of the videos and tested unchanged on the other six (235 of 240, none wrong). Two small fixes since then were made after looking at the final tests, so those no longer count as unseen.

| Video | Used for the first tuning | Read by itself | Wrong | Times asked |
|---|---|---|---|---|
| Wood, high | yes | 20/20 | 0 | 0 |
| Wood, side | no | 20/20 | 0 | 0 |
| Wood, low | no | 19/20 | 0 | 1 |
| Green, high | no | 20/20 | 0 | 0 |
| Green, corner | yes | 19/20 | 0 | 1 |
| Green, low | no | 19/20 | 0 | 1 |
| Messy 1: pieces close in color to the squares, slid, off-center | yes | 20/20 | 0 | 0 |
| Messy 2: fast play, en passant, promotion, exposure and focus jumps | yes | 20/20 | 0 | 0 |
| Messy 3: from Black's side, resting hands, nudged pieces | yes | 20/20 | 0 | 0 |
| Messy 4: camera knocked mid-game, exposure and focus jumps | yes | 20/20 | 0 | 1 |
| Final test 1: nearly all of the above at once | no | 20/20 | 0 | 0 |
| Final test 2: nearly all of the above at once | no | 20/20 | 0 | 0 |

When the reader asks, the scorer answers with the moves really played, as a person would. One of these questions was a false alarm, which only the Python version raises.

**Limits of this test:** it is all simulated. An earlier version of the reader had already been scored on the four plain videos not used for tuning. The hands are simplified, fast moves have no motion blur, and the reader was given the simulated pieces' heights. In the first round, with those heights 15% off, the six videos rechecked still had no wrong moves, but Final test 1 dropped to 16/20 with two questions. Real sets, lighting and hands may be harder.

## Project layout

| Path | Contents |
|---|---|
| `chessee/reader.py` | Camera geometry and the move reader |
| `web/` | The web page, with the reader rewritten in JavaScript |
| `sim/game.py` | The scripted game: where every piece and hand is over time |
| `sim/render.py` | The Blender scene and the camera views |
| `sim/encode.py` | Turns rendered frames into phone-like video |
| `sim/score.py` | Scores the reader against the correct moves |
| `tests/` | Automated tests |

## Roadmap

- [x] Simulator for test videos
- [x] Read a full simulated game from every angle
- [ ] Measure accuracy on real games
- [x] Live board and a move list to paste into an analysis board
- [x] Read from a live camera or your own video in the web page
- [ ] Find the board corners automatically

Chessee is meant for recording, reviewing and practice, not for getting help during a game.

## License

[MIT](LICENSE)
