# Space Shooter

A retro space shooter that runs in your terminal. Shoot the descending ships for
points and do not crash into anything. One life, no continues.

The game starts gentle and gets harder as your score climbs — then **stops**
getting harder, so a good run stays playable instead of turning into noise.

```
 SCORE 120     BEST 260     [======    ]           PHASE 3: ASTEROID FIELD
┌──────────────────────────────────────────────────────────────────────────┐
│           ·              ▐▀▌                     ·          ▗▓▓▖         │
│                                 ·                           ▝▓▓▘         │
│    ·             !         ▝▄▘             •                             │
│                          |                    ·        ▄█▄               │
│         ·                          *                    ▀█▀              │
│                            ▲                        ·                    │
│                          ◣▄█▄◢         •                                 │
└──────────────────────────────────────────────────────────────────────────┘
```

## Play

```bash
./play
```

Or equivalently:

```bash
python3 game.py
```

No installation and no dependencies — it uses only the Python standard library.

## Controls

| Key | Action |
| --- | --- |
| Arrow keys, or `WASD` | Move up / down / left / right |
| `Space` | Fire (hold to keep firing) |
| `P` or `Esc` | Pause / resume |
| `R` | Restart, after you die |
| `Q` | Quit (also `Esc` from the title or game-over screen) |

Your ship is confined to the lower part of the field. Enemies are worth 5 points
each. Asteroids cannot be shot — dodge them.

## Sprites

Everything is a small multi-cell sprite, and **what you see is exactly what
collides**: the blank cells around the ship's nose are not part of its hitbox, so
a shot that visibly misses really does miss.

| | Sprite | ASCII fallback | Notes |
| --- | --- | --- | --- |
| Your ship | <code>&nbsp;&nbsp;▲&nbsp;&nbsp;</code><br><code>◣▄█▄◢</code> | <code>&nbsp;&nbsp;^&nbsp;&nbsp;</code><br><code>&lt;###&gt;</code> | Cyan, 5x2 |
| Enemy | <code>▐▀▌</code><br><code>▝▄▘</code> | <code>vVv</code><br><code>\\_/</code> | Red, 3x2, 5 points |
| Asteroid | <code>▗▓▓▖</code><br><code>▝▓▓▘</code> | <code>[##]</code><br><code>[##]</code> | Grey, 4x2, unshootable |
| Bullets | `|` yours, `!` theirs | same | 1 cell |
| Stars | `·` `•` `*` | `.` `+` `*` | Three parallax layers, far to near |

Kills pop a small burst, and losing your ship sets off a bigger one plus a brief
screen shake. Both sprite sets have identical hitboxes, so `--ascii` plays exactly
the same as the Unicode version.

## The difficulty ramp

Difficulty is a pure function of your score, and it plateaus:

| Score | What changes |
| --- | --- |
| 0 | **Phase 1 — Cruise.** Slow, sparse enemies. Nothing shoots back. |
| 50 | **Phase 2 — Return fire.** Enemies start shooting. |
| 80 | **Phase 3 — Asteroid field.** Unshootable asteroids drift in. |
| 200 | **Phase Max.** Everything is at maximum and stays there, forever. |

The bar in the HUD shows how close you are to that plateau.

## Tuning

All balance lives in [`difficulty.py`](difficulty.py) as named constants — the
thresholds above, and an `(easy, hard)` pair for every knob that scales. To make
the game harder, faster, or longer, edit the numbers there; nothing else needs to
change.

Frame rate is `TARGET_FPS` in [`game.py`](game.py) — the game runs at **30 FPS**.
Because every speed is defined in cells-per-second and scaled by the frame time,
`TARGET_FPS` is purely a smoothness knob: raising or lowering it changes how fluid
the motion looks, not how fast the game actually plays. Ship speed, fire rate and
how much of the field the ship may use are the constants at the top of
[`engine.py`](engine.py).

## Layout

| File | Role |
| --- | --- |
| [`game.py`](game.py) | Entry point: terminal setup, frame clock, keys → intent |
| [`engine.py`](engine.py) | The simulation. No curses, so it runs headless |
| [`difficulty.py`](difficulty.py) | The whole difficulty ramp, as one pure function |
| [`entities.py`](entities.py) | Ship / enemy / bullet / asteroid data and sprites |
| [`render.py`](render.py) | All drawing. The only module that touches curses |

The engine deliberately knows nothing about curses, which is what lets the whole
game be tested without a terminal:

```bash
python3 game.py --selftest
```

## Requirements

Python 3.7+ and a terminal at least 36x14 (the sprites are two rows tall and the
ship is five cells wide, so the field needs a little more room than before).
Tested on macOS with the system Python 3.9.

The game is built natively on `curses`, which ships with Python on **macOS and
Linux** — so on those systems there is nothing to install. Just run it.

### Windows

`curses` is *not* bundled with Python on Windows, so Windows players need to add
it once before the game will run. Open a terminal (Command Prompt or PowerShell)
and run:

```bash
pip install windows-curses
```

If `pip` isn't recognized, use:

```bash
python -m pip install windows-curses
```

That's a one-time setup. After it finishes, start the game the normal way:

```bash
python game.py
```

### If the graphics look garbled

If the box-drawing characters show up as garbage on any platform, force the
plain-ASCII sprite set:

```bash
python3 game.py --ascii
```

## License

Released under the [MIT License](LICENSE) — free to use, modify, and share.
