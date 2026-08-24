"""Entities and sprite tables for the terminal space shooter.

Positions are floats so movement can be smoother than one cell per frame; the
renderer rounds them to terminal cells with `cell()`. Nothing here imports
curses -- these are plain data holders shared by the engine and the renderer.

Sprites are multi-cell. A `Sprite` carries its rows of art *and* the set of
offsets its non-blank characters occupy, and that set is the hitbox. So what you
see is exactly what collides: the blank corners of a sprite like "  A  " neither
kill the player nor paint over the stars behind them.

An entity's `x, y` is the position of its sprite's **top-left** cell.
"""

from dataclasses import dataclass
from typing import FrozenSet, Tuple


def cell(value: float) -> int:
    """Round a field coordinate to the terminal cell it occupies.

    Both the engine (collisions) and the renderer (drawing) go through this so
    that "the sprites overlap on screen" and "the engine says they collided"
    can never disagree.
    """
    return int(round(value))


@dataclass(frozen=True)
class Sprite:
    """Multi-cell art plus the hitbox its non-blank characters imply."""

    rows: Tuple[str, ...]
    width: int
    height: int
    cells: FrozenSet[Tuple[int, int]]  # (dx, dy) offsets that are not blank


def make_sprite(*rows: str) -> Sprite:
    """Build a Sprite from its rows, deriving both size and hitbox from the art."""
    return Sprite(
        rows=tuple(rows),
        width=max(len(row) for row in rows),
        height=len(rows),
        cells=frozenset(
            (dx, dy)
            for dy, row in enumerate(rows)
            for dx, char in enumerate(row)
            if char != " "
        ),
    )


@dataclass
class Ship:
    """The player. The engine confines it to the lower part of the field."""

    x: float
    y: float
    fire_cooldown: float = 0.0


@dataclass
class Bullet:
    """A shot. `dy` is negative for the player's, positive for the enemies'.

    `prev_y` is the row this bullet occupied last frame, which lets collisions
    be swept: a fast bullet must not tunnel through a target between frames.
    """

    x: float
    y: float
    dy: float
    prev_y: float
    from_enemy: bool = False


@dataclass
class Enemy:
    """A descending ship. Shootable for points, and lethal to touch."""

    x: float
    y: float
    dy: float
    fire_cooldown: float = 0.0


@dataclass
class Asteroid:
    """Debris. Cannot be shot -- it has to be dodged."""

    x: float
    y: float
    dy: float
    dx: float = 0.0


@dataclass
class Star:
    """Background decoration. `depth` 0 is furthest away and scrolls slowest,
    which is what gives the starfield its parallax."""

    x: float
    y: float
    speed: float
    depth: int = 0


@dataclass
class Explosion:
    """Short-lived debris animation. Decorative: it never collides.

    `timer` counts down to zero in seconds; the renderer turns the fraction
    elapsed into one of three animation stages.
    """

    x: float
    y: float
    timer: float
    duration: float
    big: bool = False  # the player's ship going up, rather than an enemy


# --- Sprite tables -----------------------------------------------------------
# The renderer picks one at startup and falls back to ASCII if the terminal
# cannot encode the box-drawing characters. Entity keys hold `Sprite`s; the
# chrome keys ("h", "v", corners, "arrows", "star*", "legend*") hold plain
# strings, because they are drawn as text rather than blitted.

SPRITES_UNICODE = {
    # Wide interceptor: single-cell nose, swept wings, solid hull.
    "ship": make_sprite(
        "  ▲  ",
        "◣▄█▄◢",
    ),
    # Bug invader: hunched body with side arms.
    "enemy": make_sprite(
        "▐▀▌",
        "▝▄▘",
    ),
    "asteroid": make_sprite(
        "▗▓▓▖",
        "▝▓▓▘",
    ),
    "player_bullet": make_sprite("|"),
    "enemy_bullet": make_sprite("!"),
    # Explosion stages, brightest first: flash -> flying shards -> sparks.
    "boom": (
        make_sprite("▄█▄", "▀█▀"),
        make_sprite("◤ ◥", "◣ ◢"),
        make_sprite(" · ", "· ·"),
    ),
    "boom_big": (
        make_sprite("▗▄█▄▖", "▝▀█▀▘"),
        make_sprite("◤▘ ▝◥", "◣▖ ▗◢"),
        make_sprite("·   ·", "  ·  "),
    ),
    # Starfield, furthest to nearest -- three glyphs for three parallax layers.
    "stars": ("·", "•", "*"),
    "h": "─",
    "v": "│",
    "tl": "┌",
    "tr": "┐",
    "bl": "└",
    "br": "┘",
    "arrows": "←→↑↓",
    # One-character stand-ins, for prose and for the encoding probe. Sprites
    # are multi-row, so they cannot be dropped into a sentence or an addstr.
    "legend_ship": "▲",
    "legend_enemy": "▼",
}

SPRITES_ASCII = {
    # Same occupied cells as the Unicode ship, so the two sets play identically
    # and only *look* different. `run_selftest` enforces that.
    "ship": make_sprite(
        "  ^  ",
        "<###>",
    ),
    "enemy": make_sprite(
        "vVv",
        "\\_/",
    ),
    "asteroid": make_sprite(
        "[##]",
        "[##]",
    ),
    "player_bullet": make_sprite("|"),
    "enemy_bullet": make_sprite("!"),
    "boom": (
        make_sprite("/#\\", "\\#/"),
        make_sprite("*.*", ".*."),
        make_sprite(" . ", ". ."),
    ),
    "boom_big": (
        make_sprite("/###\\", "\\###/"),
        make_sprite("* . *", ". * ."),
        make_sprite(".   .", "  .  "),
    ),
    "stars": (".", "+", "*"),
    "h": "-",
    "v": "|",
    "tl": "+",
    "tr": "+",
    "bl": "+",
    "br": "+",
    "arrows": "ARROWS",
    "legend_ship": "A",
    "legend_enemy": "V",
}

# Every distinctive glyph the Unicode set needs. `render` writes these one at a
# time to decide whether the terminal can cope, so a font that has "▲" but not
# "◣" still falls back to ASCII instead of drawing a broken ship.
UNICODE_PROBE = "▲◣▄█◢▐▀▌▝▘▓▗▖◤◥•·─│┌┐└┘←"
