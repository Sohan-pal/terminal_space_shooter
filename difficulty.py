"""Progressive difficulty -- the only place the ramp is defined.

Difficulty is a *pure function of the score*: `get_difficulty(score)` returns a
`Difficulty` snapshot that the engine reads each frame. The engine itself has no
idea the game gets harder, so balancing the whole game means editing the
numbers in this file and nothing else.

All rates here are in **real-world units** -- cells per second, and seconds
between events -- never per frame. That is what lets the frame rate be changed
freely without changing how the game plays.

Three properties keep it from ever becoming unplayable:

1. Everything interpolates between a gentle floor and a hard-but-fair ceiling.
2. `SHOOT_START` / `ASTEROID_START` gate the dangerous mechanics off entirely
   until the player has earned them.
3. `progress()` clamps at 1.0 once the score reaches `SCORE_CAP`, so past that
   point difficulty is frozen at maximum -- a plateau, not a runaway curve.
"""

from dataclasses import dataclass

# --- Thresholds --------------------------------------------------------------
SCORE_CAP = 200  # at/after this score, difficulty stays maxed forever
SHOOT_START = 50  # enemies begin firing back at this score
ASTEROID_START = 80  # dodge-only asteroids begin appearing at this score

POINTS_PER_ENEMY = 5  # so the thresholds above are 10 / 16 / 40 kills

# A spawn interval so large it never comes up -- used to disable a spawner.
NEVER = 1.0e9

# --- The curve, as (easy_value, hard_value) pairs ----------------------------
# Speeds are cells per second; "SECONDS" pairs are the gap between events, so
# smaller means more often. The ceilings are deliberately a little gentler than
# a straight port of the old numbers, because the sprites are now several cells
# wide -- a bigger hitbox with less room to dodge is harder at the same rate.
ENEMY_SPAWN_SECONDS = (3.0, 0.95)
ENEMY_SPEED = (4.5, 12.0)
MAX_ENEMIES = (3, 7)
ENEMY_FIRE_SECONDS = (6.0, 2.6)
ASTEROID_SPAWN_SECONDS = (4.67, 2.0)
ASTEROID_SPEED = (5.25, 10.0)
MAX_ASTEROIDS = (1, 3)


@dataclass(frozen=True)
class Difficulty:
    """Every knob the engine needs for one frame, already resolved."""

    enemy_spawn_seconds: float
    enemy_speed: float
    max_enemies: int
    enemies_shoot: bool
    enemy_fire_seconds: float
    asteroid_spawn_seconds: float
    asteroid_speed: float
    max_asteroids: int
    phase_name: str


def _lerp(pair, t: float) -> float:
    easy, hard = pair
    return easy + (hard - easy) * t


def _lerp_int(pair, t: float) -> int:
    return int(round(_lerp(pair, t)))


def progress(score: int) -> float:
    """0.0 at score 0, rising to 1.0 at SCORE_CAP, then clamped there forever."""
    return min(max(score, 0) / SCORE_CAP, 1.0)


def phase_name(score: int) -> str:
    """Human-readable phase for the HUD, tied to the thresholds above."""
    if score >= SCORE_CAP:
        return "PHASE MAX: HOLD ON"
    if score >= ASTEROID_START:
        return "PHASE 3: ASTEROID FIELD"
    if score >= SHOOT_START:
        return "PHASE 2: RETURN FIRE"
    return "PHASE 1: CRUISE"


def get_difficulty(score: int) -> Difficulty:
    t = progress(score)
    asteroids_on = score >= ASTEROID_START
    return Difficulty(
        enemy_spawn_seconds=_lerp(ENEMY_SPAWN_SECONDS, t),
        enemy_speed=_lerp(ENEMY_SPEED, t),
        max_enemies=_lerp_int(MAX_ENEMIES, t),
        enemies_shoot=score >= SHOOT_START,
        enemy_fire_seconds=_lerp(ENEMY_FIRE_SECONDS, t),
        asteroid_spawn_seconds=_lerp(ASTEROID_SPAWN_SECONDS, t) if asteroids_on else NEVER,
        asteroid_speed=_lerp(ASTEROID_SPEED, t),
        max_asteroids=_lerp_int(MAX_ASTEROIDS, t) if asteroids_on else 0,
        phase_name=phase_name(score),
    )
