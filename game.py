#!/usr/bin/env python3
"""Retro terminal space shooter -- entry point.

Owns the terminal, the frame clock, and the translation from keypresses into an
`Intent`. Everything else is delegated: engine.py simulates, render.py draws.

    python3 game.py             play
    python3 game.py --ascii     force ASCII sprites
    python3 game.py --selftest  run the headless engine checks and exit
"""

import curses
import sys
import time

import engine
import render
from engine import GameState, Intent

TARGET_FPS = 30  # smoothness only: all game speeds are in real seconds now
FRAME_SECONDS = 1.0 / TARGET_FPS
MAX_KEYS_PER_FRAME = 64  # drain guard, in case input arrives faster than we loop

TITLE, PLAYING, PAUSED, OVER = "title", "playing", "paused", "over"

QUIT_KEYS = (ord("q"), ord("Q"))
ESC = 27
PAUSE_KEYS = (ord("p"), ord("P"))
LEFT_KEYS = (curses.KEY_LEFT, ord("a"), ord("A"), ord("h"))
RIGHT_KEYS = (curses.KEY_RIGHT, ord("d"), ord("D"), ord("l"))
UP_KEYS = (curses.KEY_UP, ord("w"), ord("W"), ord("k"))
DOWN_KEYS = (curses.KEY_DOWN, ord("s"), ord("S"), ord("j"))
FIRE_KEYS = (ord(" "),)


def read_keys(stdscr):
    """Drain every key buffered since the last frame.

    Draining rather than reading one key per frame is what makes held-down
    arrows feel smooth: a burst of terminal key-repeats collapses into a single
    one-cell move for this frame instead of queueing up a backlog.
    """
    keys = []
    for _ in range(MAX_KEYS_PER_FRAME):
        key = stdscr.getch()
        if key == -1:
            break
        keys.append(key)
    return keys


def to_intent(keys):
    """Collapse a frame's keys into one movement/fire intent."""
    intent = Intent()
    for key in keys:
        if key in LEFT_KEYS:
            intent.dx = -1
        elif key in RIGHT_KEYS:
            intent.dx = 1
        elif key in UP_KEYS:
            intent.dy = -1
        elif key in DOWN_KEYS:
            intent.dy = 1
        elif key in FIRE_KEYS:
            intent.fire = True
    return intent


def main(stdscr) -> int:
    render.setup(stdscr)
    if "--ascii" in sys.argv:
        render.SPRITES = render.SPRITES_ASCII

    size = stdscr.getmaxyx()
    state = GameState(*render.field_size(stdscr), fps=TARGET_FPS)
    mode = TITLE
    next_frame = time.monotonic()

    while True:
        keys = read_keys(stdscr)

        if any(key in QUIT_KEYS for key in keys):
            return 0

        # React to a resized terminal without ending the run.
        if stdscr.getmaxyx() != size:
            size = stdscr.getmaxyx()
            state.resize(*render.field_size(stdscr))
            stdscr.clear()

        if render.too_small(stdscr):
            render.draw_small_warning(stdscr)
            next_frame = _wait(next_frame)
            continue

        # Esc pauses rather than quits during play. With nodelay() set, a slow
        # arrow-key escape sequence can arrive split, surfacing as a lone 27 --
        # quitting a live run on that would be maddening.
        pause_pressed = any(key in PAUSE_KEYS for key in keys) or (
            ESC in keys and mode in (PLAYING, PAUSED)
        )
        if ESC in keys and mode in (TITLE, OVER):
            return 0

        if mode == TITLE:
            if keys:
                state.reset()
                mode = PLAYING
                render.draw(stdscr, state)
            else:
                render.draw_title(stdscr)

        elif mode == PLAYING:
            if pause_pressed:
                mode = PAUSED
                render.draw(stdscr, state, paused=True)
            else:
                state.update(to_intent(keys))
                if state.game_over:
                    mode = OVER
                render.draw(stdscr, state, show_game_over=state.game_over)

        elif mode == PAUSED:
            if pause_pressed:
                mode = PLAYING
            render.draw(stdscr, state, paused=(mode == PAUSED))

        elif mode == OVER:
            if any(key in (ord("r"), ord("R")) for key in keys):
                state.reset()
                mode = PLAYING
                stdscr.clear()
                render.draw(stdscr, state)
            else:
                render.draw(stdscr, state, show_game_over=True)

        next_frame = _wait(next_frame)


def _wait(next_frame: float) -> float:
    """Hold a fixed timestep; resync if we ever fall behind."""
    next_frame += FRAME_SECONDS
    remaining = next_frame - time.monotonic()
    if remaining > 0:
        time.sleep(remaining)
        return next_frame
    return time.monotonic()


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(engine.run_selftest())
    try:
        sys.exit(curses.wrapper(main))
    except KeyboardInterrupt:
        sys.exit(0)
