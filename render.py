"""All curses drawing lives here. The engine never imports this module.

Layout of the terminal:

    row 0            HUD (score, high score, phase)
    row 1            top border
    rows 2..H-3      the play field  (field height = H - 4)
    row H-2          bottom border
    row H-1          left blank

The last screen row is deliberately unused: curses cannot write the final cell
of the screen, so putting the bottom border there would clip its corner.

Field coordinates are translated to screen cells by `_screen()`. Field contents
are drawn through `_blit()`, which paints a multi-row sprite while leaving its
blank cells alone -- so the starfield shows through the gaps in a sprite -- and
clips everything to the inside of the border, so no sprite (or screen shake) can
ever scribble on the frame.
"""

import curses

from difficulty import ASTEROID_START, SCORE_CAP, SHOOT_START
from entities import SPRITES_ASCII, SPRITES_UNICODE, UNICODE_PROBE, cell

X_OFFSET = 1
Y_OFFSET = 2
CHROME_ROWS = 4  # HUD + two border rows + the unusable last row
MIN_WIDTH = 36  # room for the HUD and a five-cell-wide ship
MIN_HEIGHT = 14  # sprites are two rows tall, so the field needs some depth

# Color pair ids.
C_SHIP = 1
C_ENEMY = 2
C_BULLET = 3
C_ASTEROID = 4
C_STAR = 5
C_HUD = 6
C_ALERT = 7

# Where the field is nudged on each step of a screen shake. Small on purpose:
# one cell reads as impact, more reads as a bug.
SHAKE_PATTERN = ((1, 0), (-1, 1), (0, -1), (-1, 0), (1, 1), (0, 1))

SPRITES = SPRITES_UNICODE  # swapped for ASCII by setup() if the terminal can't cope


def setup(stdscr) -> None:
    """Configure curses for a game loop and pick a sprite set."""
    global SPRITES
    curses.curs_set(0)
    stdscr.nodelay(True)
    stdscr.keypad(True)
    try:
        curses.start_color()
        curses.use_default_colors()
        for pair, fg in (
            (C_SHIP, curses.COLOR_CYAN),
            (C_ENEMY, curses.COLOR_RED),
            (C_BULLET, curses.COLOR_YELLOW),
            (C_ASTEROID, curses.COLOR_WHITE),
            (C_STAR, curses.COLOR_BLUE),
            (C_HUD, curses.COLOR_GREEN),
            (C_ALERT, curses.COLOR_MAGENTA),
        ):
            curses.init_pair(pair, fg, -1)
    except curses.error:
        pass  # monochrome terminal: attributes just become no-ops

    if not _can_draw_unicode(stdscr):
        SPRITES = SPRITES_ASCII


def _can_draw_unicode(stdscr) -> bool:
    """Probe once, off-screen, whether the fancy glyphs are encodable.

    Every distinctive character is tried, one cell at a time. A font that has
    "▲" but not "◣" has to fall back to ASCII rather than draw a broken ship,
    and the sprites are multi-row now, so they cannot be passed to addstr.
    """
    try:
        for char in UNICODE_PROBE:
            stdscr.addstr(0, 0, char)
        stdscr.erase()
        return True
    except Exception:
        stdscr.erase()
        return False


def field_size(stdscr):
    """Field dimensions for the current terminal, as (width, height)."""
    height, width = stdscr.getmaxyx()
    return max(1, width - 2), max(1, height - CHROME_ROWS)


def too_small(stdscr) -> bool:
    height, width = stdscr.getmaxyx()
    return width < MIN_WIDTH or height < MIN_HEIGHT


def _put(stdscr, y: int, x: int, text: str, attr: int = 0) -> None:
    """addstr that never raises. Clipped writes are simply dropped."""
    if y < 0 or x < 0:
        return
    height, width = stdscr.getmaxyx()
    if y >= height or x >= width:
        return
    text = text[: width - x]
    # Writing the very last cell of the screen scrolls/errors on most curses
    # builds, so trim it off.
    if y == height - 1 and x + len(text) >= width:
        text = text[: width - x - 1]
    if not text:
        return
    try:
        stdscr.addstr(y, x, text, attr)
    except curses.error:
        pass


def _put_in(stdscr, box, y: int, x: int, text: str, attr: int = 0) -> None:
    """`_put`, additionally clipped to a (top, left, bottom, right) box.

    Field contents go through this so that a wide sprite near the edge -- or a
    screen shake -- is trimmed at the border instead of painting over it.
    """
    top, left, bottom, right = box
    if y < top or y > bottom:
        return
    if x < left:
        text = text[left - x :]
        x = left
    if x + len(text) - 1 > right:
        text = text[: right - x + 1]
    if text:
        _put(stdscr, y, x, text, attr)


def _blit(stdscr, box, y: int, x: int, sprite, attr: int = 0) -> None:
    """Draw a multi-row sprite, leaving its blank cells untouched.

    Blanks are skipped rather than painted as spaces, so stars show through the
    gaps around the ship's nose instead of being punched out by them. Each row
    is emitted as runs of adjacent non-blank characters.
    """
    for dy, row in enumerate(sprite.rows):
        start = None
        for dx in range(len(row) + 1):
            solid = dx < len(row) and row[dx] != " "
            if solid and start is None:
                start = dx
            elif not solid and start is not None:
                _put_in(stdscr, box, y + dy, x + start, row[start:dx], attr)
                start = None


def _screen(field_x: float, field_y: float, off_x: int = 0, off_y: int = 0):
    return Y_OFFSET + cell(field_y) + off_y, X_OFFSET + cell(field_x) + off_x


def _centered(stdscr, y: int, text: str, attr: int = 0) -> None:
    _, width = stdscr.getmaxyx()
    _put(stdscr, y, max(0, (width - len(text)) // 2), text, attr)


def draw_small_warning(stdscr) -> None:
    stdscr.erase()
    height, _ = stdscr.getmaxyx()
    _centered(stdscr, height // 2 - 1, "Terminal too small", curses.A_BOLD)
    _centered(stdscr, height // 2, "Need at least %dx%d" % (MIN_WIDTH, MIN_HEIGHT))
    _centered(stdscr, height // 2 + 1, "Resize, or press Q to quit")
    stdscr.refresh()


def draw_title(stdscr) -> None:
    stdscr.erase()
    height, _ = stdscr.getmaxyx()
    top = max(1, height // 2 - 6)
    banner = (
        "  ___ ___  _   ___ ___ ",
        " / __| _ \\/_\\ / __| __|",
        " \\__ \\  _/ _ \\ (__| _| ",
        " |___/_|/_/ \\_\\___|___|",
    )
    for i, line in enumerate(banner):
        _centered(stdscr, top + i, line, curses.color_pair(C_SHIP) | curses.A_BOLD)
    _centered(stdscr, top + 5, "S H O O T E R", curses.color_pair(C_HUD) | curses.A_BOLD)

    arrows = SPRITES["arrows"]
    rows = (
        ("", 0),
        ("%s  or  WASD   move" % arrows, curses.A_NORMAL),
        ("SPACE          fire", curses.A_NORMAL),
        ("P  pause       Q  quit", curses.A_NORMAL),
        ("", 0),
        # The sprites are multi-row, so prose uses the one-character stand-in.
        ("Shoot %s for points. Do not crash." % SPRITES["legend_enemy"], curses.A_DIM),
        ("They shoot back at %d. Asteroids at %d." % (SHOOT_START, ASTEROID_START), curses.A_DIM),
        ("", 0),
        ("Press any key to launch", curses.A_BOLD | curses.A_BLINK),
    )
    for i, (line, attr) in enumerate(rows):
        if line:
            _centered(stdscr, top + 7 + i, line, attr)
    stdscr.refresh()


def _field_box(stdscr, state):
    """The inside of the border, in screen coordinates, as (t, l, b, r).

    Intersected with the real terminal, because the field can briefly be larger
    than the screen after a resize.
    """
    height, width = stdscr.getmaxyx()
    return (
        Y_OFFSET,
        X_OFFSET,
        min(Y_OFFSET + state.height, Y_OFFSET + height - CHROME_ROWS) - 1,
        min(X_OFFSET + state.width, width - 1) - 1,
    )


def _shake_offset(state):
    """One-cell nudge while the ship's death is still ringing, else nothing.

    Driven by the shake timer rather than the frame counter: the frame counter
    stops advancing at game over, which is exactly when the shake happens.
    """
    if getattr(state, "shake_timer", 0.0) <= 0.0:
        return 0, 0
    step = int(state.shake_timer / max(state.dt, 1e-9))
    return SHAKE_PATTERN[step % len(SHAKE_PATTERN)]


def draw(stdscr, state, paused: bool = False, show_game_over: bool = False) -> None:
    """Draw one complete frame, overlays included, with a single refresh.

    Overlays are composited before the refresh on purpose: refreshing once for
    the field and again for a panel makes the panel flicker at this frame rate.
    """
    stdscr.erase()
    _draw_border(stdscr)
    _draw_hud(stdscr, state)

    box = _field_box(stdscr, state)
    ox, oy = _shake_offset(state)
    stars = SPRITES["stars"]
    star_attrs = (curses.A_DIM, curses.A_NORMAL, curses.A_BOLD)

    # Three parallax layers: the nearest stars are brightest and scroll fastest.
    for star in state.stars:
        layer = min(star.depth, len(stars) - 1)
        y, x = _screen(star.x, star.y, ox, oy)
        _put_in(stdscr, box, y, x, stars[layer], curses.color_pair(C_STAR) | star_attrs[layer])

    for rock in state.asteroids:
        y, x = _screen(rock.x, rock.y, ox, oy)
        _blit(stdscr, box, y, x, SPRITES["asteroid"], curses.color_pair(C_ASTEROID) | curses.A_BOLD)

    for enemy in state.enemies:
        y, x = _screen(enemy.x, enemy.y, ox, oy)
        _blit(stdscr, box, y, x, SPRITES["enemy"], curses.color_pair(C_ENEMY) | curses.A_BOLD)

    for bullet in state.bullets:
        y, x = _screen(bullet.x, bullet.y, ox, oy)
        if bullet.from_enemy:
            _blit(stdscr, box, y, x, SPRITES["enemy_bullet"], curses.color_pair(C_ENEMY))
        else:
            _blit(
                stdscr, box, y, x,
                SPRITES["player_bullet"],
                curses.color_pair(C_BULLET) | curses.A_BOLD,
            )

    # A destroyed ship is gone: its explosion stands in for it.
    if not state.game_over:
        y, x = _screen(state.ship.x, state.ship.y, ox, oy)
        _blit(stdscr, box, y, x, SPRITES["ship"], curses.color_pair(C_SHIP) | curses.A_BOLD)

    for boom in getattr(state, "explosions", ()):
        y, x = _screen(boom.x, boom.y, ox, oy)
        _blit(stdscr, box, y, x, *_boom_art(boom))

    if state.banner_timer > 0 and state.banner:
        _centered(
            stdscr,
            Y_OFFSET + state.height // 3,
            "  %s  " % state.banner,
            curses.color_pair(C_ALERT) | curses.A_BOLD | curses.A_REVERSE,
        )

    if paused:
        mid = Y_OFFSET + state.height // 2
        _centered(stdscr, mid, "  PAUSED  ", curses.A_REVERSE | curses.A_BOLD)
        _centered(stdscr, mid + 1, "P to resume", curses.A_DIM)

    if show_game_over:
        draw_game_over_panel(stdscr, state)

    stdscr.refresh()


def _boom_art(boom):
    """Pick an explosion sprite and attribute for how far along the burst is."""
    stages = SPRITES["boom_big"] if boom.big else SPRITES["boom"]
    elapsed = 1.0 - max(0.0, boom.timer) / max(boom.duration, 1e-9)
    index = min(len(stages) - 1, max(0, int(elapsed * len(stages))))
    attr = curses.color_pair(C_ENEMY if boom.big else C_BULLET)
    if index == 0:
        attr |= curses.A_BOLD
    elif index == len(stages) - 1:
        attr |= curses.A_DIM
    return stages[index], attr


def draw_game_over_panel(stdscr, state) -> None:
    """Paint the end-of-run panel. Does not refresh -- `draw()` owns that."""
    height, width = stdscr.getmaxyx()
    mid = height // 2
    box_w = min(width - 4, 34)
    left = max(0, (width - box_w) // 2)

    for row in range(mid - 3, mid + 4):
        _put(stdscr, row, left, " " * box_w, curses.A_REVERSE)

    _centered(stdscr, mid - 2, "SHIP DESTROYED", curses.A_REVERSE | curses.A_BOLD)
    _centered(stdscr, mid - 1, "score  %d" % state.score, curses.A_REVERSE)
    best = "best   %d" % max(state.score, state.high_score)
    if state.score >= state.high_score and state.score > 0:
        best += "  NEW!"
    _centered(stdscr, mid, best, curses.A_REVERSE)
    _centered(stdscr, mid + 1, state.phase, curses.A_REVERSE | curses.A_DIM)
    _centered(stdscr, mid + 3, "R restart    Q quit", curses.A_REVERSE | curses.A_BOLD)


def _draw_border(stdscr) -> None:
    height, width = stdscr.getmaxyx()
    inner = max(0, width - 2)
    top = Y_OFFSET - 1
    bottom = Y_OFFSET + (height - CHROME_ROWS)
    dim = curses.color_pair(C_HUD) | curses.A_DIM

    _put(stdscr, top, 0, SPRITES["tl"] + SPRITES["h"] * inner + SPRITES["tr"], dim)
    _put(stdscr, bottom, 0, SPRITES["bl"] + SPRITES["h"] * inner + SPRITES["br"], dim)
    for row in range(top + 1, bottom):
        _put(stdscr, row, 0, SPRITES["v"], dim)
        _put(stdscr, row, width - 1, SPRITES["v"], dim)


def _draw_hud(stdscr, state) -> None:
    """One line: score, best, a ramp-progress bar, and the current phase.

    Pieces are added left to right and each is skipped when it would not fit,
    so the HUD degrades gracefully on a narrow terminal instead of overlapping.
    """
    _, width = stdscr.getmaxyx()
    hud = curses.color_pair(C_HUD)

    _put(stdscr, 0, 1, "SCORE %-6d" % state.score, hud | curses.A_BOLD)
    if width > 28:
        # Show the live maximum, so BEST never reads lower than SCORE mid-run.
        _put(stdscr, 0, 15, "BEST %-6d" % max(state.score, state.high_score), hud)

    # Right-aligned phase label.
    label = state.phase
    phase_left = width - len(label) - 2
    if phase_left > 28:
        _put(stdscr, 0, phase_left, label, curses.color_pair(C_ALERT) | curses.A_BOLD)

    # Progress toward the difficulty plateau, only if it fits between the two.
    filled = int(min(state.score / SCORE_CAP, 1.0) * 10)
    bar = "[" + "=" * filled + " " * (10 - filled) + "]"
    if phase_left - 28 > len(bar) + 1:
        _put(stdscr, 0, 28, bar, hud | curses.A_DIM)
