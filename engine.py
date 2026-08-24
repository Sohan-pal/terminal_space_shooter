"""Game simulation.

Deliberately free of curses: `GameState.update()` takes an `Intent` for the
frame and mutates plain data. That makes the whole game runnable headless, which
is what `run_selftest()` exploits.

Two things are worth knowing before reading on:

* **Entities are multi-cell sprites anchored at their top-left cell.** A
  collision is an intersection of the sets of cells two sprites actually
  occupy, so the blank corners of a sprite never kill the player -- what you
  see on screen is exactly what collides.
* **Everything moves in cells per second and every timer counts down in
  seconds**, scaled by `self.dt`. Nothing is measured in frames, so the frame
  rate is purely a smoothness setting and can be changed without retuning.

Score-driven tuning lives in difficulty.py. The constants below are the ones
that stay fixed no matter how hard the game gets.
"""

import random
from dataclasses import dataclass
from typing import List, Optional

from difficulty import (
    ASTEROID_START,
    POINTS_PER_ENEMY,
    SCORE_CAP,
    SHOOT_START,
    get_difficulty,
)
from entities import (
    SPRITES_UNICODE,
    Asteroid,
    Bullet,
    Enemy,
    Explosion,
    Ship,
    Sprite,
    Star,
    cell,
)

DEFAULT_FPS = 30

STARTING_LIVES = 1  # crash = game over; raise this to give the player lives
SHIP_STEP = 1.0  # cells per keypress per axis (see _move_ship)
SHIP_ZONE_TOP = 0.55  # ship is confined to the bottom (1 - this) of the field
PLAYER_FIRE_SECONDS = 0.27  # gap between player shots (holding fire auto-repeats)
PLAYER_BULLET_SPEED = 24.0  # cells per second
ENEMY_BULLET_SPEED = 10.5
ENEMY_FIRE_JITTER = 1.33  # extra random delay so a wave never fires in unison
STAR_DENSITY = 0.018  # background stars per field cell
STAR_SPEEDS = (3.0, 5.25, 9.0)  # one per parallax layer, furthest first
BANNER_SECONDS = 2.0  # how long a phase-change banner stays on screen
BOOM_SECONDS = 0.30  # an enemy going up
BOOM_BIG_SECONDS = 0.80  # the player going up
SHAKE_SECONDS = 0.35  # screen shake after the ship is destroyed

# --- Collision geometry ------------------------------------------------------
# The ASCII and Unicode sprite sets are drawn differently but occupy identical
# cells, so one set can define the hitboxes for both and gameplay never depends
# on which art happens to be on screen. `_check_sprite_hitboxes` enforces that.
SHIP_SPRITE: Sprite = SPRITES_UNICODE["ship"]
ENEMY_SPRITE: Sprite = SPRITES_UNICODE["enemy"]
ASTEROID_SPRITE: Sprite = SPRITES_UNICODE["asteroid"]
BULLET_SPRITE: Sprite = SPRITES_UNICODE["player_bullet"]

# Guns sit on a sprite's centre column -- which for the ship is exactly its nose.
SHIP_NOSE_DX = SHIP_SPRITE.width // 2
ENEMY_MUZZLE_DX = ENEMY_SPRITE.width // 2


@dataclass
class Intent:
    """What the player asked for this frame. The only input the engine takes."""

    dx: int = 0
    dy: int = 0
    fire: bool = False


def _clamp(value: float, low: float, high: float) -> float:
    return low if value < low else high if value > high else value


def _occupied(entity, sprite: Sprite):
    """The set of terminal cells an entity's sprite covers right now."""
    left, top = cell(entity.x), cell(entity.y)
    return {(left + dx, top + dy) for dx, dy in sprite.cells}


def _overlap(a, a_sprite: Sprite, b, b_sprite: Sprite) -> bool:
    """True when two sprites share at least one occupied cell.

    Cell-exact rather than bounding-box: flying under the ship's swept wing is
    a near miss, exactly as it looks.
    """
    return not _occupied(a, a_sprite).isdisjoint(_occupied(b, b_sprite))


def _swept_cells(bullet: Bullet):
    """Every cell a bullet passed through this frame.

    Bullets are the only thing fast enough to cross more than one row per
    frame, so they are the only thing that could tunnel through a target. Using
    the whole swept column instead of just the current cell rules that out.
    """
    column = cell(bullet.x)
    low, high = sorted((cell(bullet.prev_y), cell(bullet.y)))
    return {(column, row) for row in range(low, high + 1)}


def _bullet_hit(bullet: Bullet, target, sprite: Sprite) -> bool:
    return not _swept_cells(bullet).isdisjoint(_occupied(target, sprite))


class GameState:
    """The whole world. Field coordinates run 0..width-1 and 0..height-1."""

    def __init__(
        self,
        width: int,
        height: int,
        fps: int = DEFAULT_FPS,
        rng: Optional[random.Random] = None,
    ):
        self.rng = rng if rng is not None else random.Random()
        self.width = max(1, width)
        self.height = max(1, height)
        self.fps = max(1, fps)
        self.dt = 1.0 / self.fps  # seconds of world time per update()
        self.high_score = 0  # survives reset(); only the player's best matters
        self.reset()

    # --- lifecycle -----------------------------------------------------------

    def reset(self) -> None:
        """Start a fresh run. Keeps the high score and the field dimensions."""
        self.score = 0
        self.lives = STARTING_LIVES
        self.game_over = False
        self.frame = 0
        self.difficulty = get_difficulty(0)
        self.phase = self.difficulty.phase_name
        self.banner = ""
        self.banner_timer = 0.0
        self.shake_timer = 0.0
        self.bullets: List[Bullet] = []
        self.enemies: List[Enemy] = []
        self.asteroids: List[Asteroid] = []
        self.explosions: List[Explosion] = []
        self.ship = Ship(x=self._ship_start_x(), y=self._max_y(SHIP_SPRITE))
        self.enemy_timer = self.difficulty.enemy_spawn_seconds
        self.asteroid_timer = self.difficulty.asteroid_spawn_seconds
        self.stars = [self._new_star(anywhere=True) for _ in range(self._star_count())]

    def resize(self, width: int, height: int) -> None:
        """Adapt to a resized terminal without ending the run."""
        self.width = max(1, width)
        self.height = max(1, height)
        self.ship.x = _clamp(self.ship.x, 0.0, self._max_x(SHIP_SPRITE))
        self.ship.y = _clamp(self.ship.y, self._ship_min_y(), self._max_y(SHIP_SPRITE))
        self.stars = [self._new_star(anywhere=True) for _ in range(self._star_count())]

    # --- per-frame update ----------------------------------------------------

    def update(self, intent: Intent) -> None:
        if self.game_over:
            # Keep decoration running so the death burst finishes playing and
            # the screen shake settles instead of freezing mid-jolt.
            self._tick_effects()
            return
        self.frame += 1
        self.difficulty = get_difficulty(self.score)
        self._check_phase()
        self._tick_effects()
        self._move_ship(intent)
        self._scroll_stars()
        self._spawn()
        self._move_hazards()
        self._enemy_fire()
        self._resolve_collisions()
        self._cull()

    # --- pieces of the update ------------------------------------------------

    def _tick_effects(self) -> None:
        """Age everything purely cosmetic. Safe to run after game over."""
        self.banner_timer = max(0.0, self.banner_timer - self.dt)
        self.shake_timer = max(0.0, self.shake_timer - self.dt)
        for boom in self.explosions:
            boom.timer -= self.dt
        self.explosions = [b for b in self.explosions if b.timer > 0.0]

    def _move_ship(self, intent: Intent) -> None:
        ship = self.ship
        ship.fire_cooldown = max(0.0, ship.fire_cooldown - self.dt)
        # The ship moves a whole cell per keypress rather than dt-scaled: arrow
        # response stays crisp, and it can never end up between two cells.
        ship.x = _clamp(ship.x + intent.dx * SHIP_STEP, 0.0, self._max_x(SHIP_SPRITE))
        ship.y = _clamp(
            ship.y + intent.dy * SHIP_STEP, self._ship_min_y(), self._max_y(SHIP_SPRITE)
        )
        if intent.fire and ship.fire_cooldown <= 0.0:
            ship.fire_cooldown = PLAYER_FIRE_SECONDS
            nose = ship.y - 1.0  # one row above the sprite's top row
            self.bullets.append(
                Bullet(
                    x=ship.x + SHIP_NOSE_DX,
                    y=nose,
                    prev_y=nose,
                    dy=-PLAYER_BULLET_SPEED,
                )
            )

    def _scroll_stars(self) -> None:
        for star in self.stars:
            star.y += star.speed * self.dt
            if star.y > self.height - 1:
                star.y = 0.0
                star.x = float(self.rng.randrange(self.width))

    def _spawn(self) -> None:
        d = self.difficulty
        # Clamping to the current interval matters: a spawner that was disabled
        # (interval = NEVER) or slow must pick up the new rate as soon as the
        # difficulty rises, rather than counting down from a stale value.
        self.enemy_timer = min(self.enemy_timer, d.enemy_spawn_seconds) - self.dt
        if self.enemy_timer <= 0.0:
            self.enemy_timer = d.enemy_spawn_seconds
            if len(self.enemies) < d.max_enemies:
                self.enemies.append(
                    Enemy(
                        x=self._spawn_x(ENEMY_SPRITE),
                        y=0.0,
                        dy=d.enemy_speed,
                        # Stagger first shots so a wave never fires in unison.
                        fire_cooldown=self.rng.uniform(
                            d.enemy_fire_seconds * 0.5, d.enemy_fire_seconds
                        ),
                    )
                )

        self.asteroid_timer = min(self.asteroid_timer, d.asteroid_spawn_seconds) - self.dt
        if self.asteroid_timer <= 0.0:
            self.asteroid_timer = d.asteroid_spawn_seconds
            if len(self.asteroids) < d.max_asteroids:
                self.asteroids.append(
                    Asteroid(
                        x=self._spawn_x(ASTEROID_SPRITE),
                        y=0.0,
                        dy=d.asteroid_speed,
                        dx=self.rng.choice((-1.8, 0.0, 1.8)),
                    )
                )

    def _move_hazards(self) -> None:
        for bullet in self.bullets:
            bullet.prev_y = bullet.y
            bullet.y += bullet.dy * self.dt
        for enemy in self.enemies:
            enemy.y += enemy.dy * self.dt
        rock_max_x = self._max_x(ASTEROID_SPRITE)
        for rock in self.asteroids:
            rock.y += rock.dy * self.dt
            rock.x += rock.dx * self.dt
            if rock.x < 0.0 or rock.x > rock_max_x:
                rock.dx = -rock.dx
                rock.x = _clamp(rock.x, 0.0, rock_max_x)

    def _enemy_fire(self) -> None:
        d = self.difficulty
        if not d.enemies_shoot:
            return
        for enemy in self.enemies:
            enemy.fire_cooldown -= self.dt
            if enemy.fire_cooldown <= 0.0:
                enemy.fire_cooldown = d.enemy_fire_seconds + self.rng.uniform(
                    0.0, ENEMY_FIRE_JITTER
                )
                muzzle = enemy.y + ENEMY_SPRITE.height  # just below the sprite
                self.bullets.append(
                    Bullet(
                        x=enemy.x + ENEMY_MUZZLE_DX,
                        y=muzzle,
                        prev_y=muzzle,
                        dy=ENEMY_BULLET_SPEED,
                        from_enemy=True,
                    )
                )

    def _resolve_collisions(self) -> None:
        # Player bullets destroy enemies and score points.
        spent_bullets = set()
        killed_enemies = set()
        for bi, bullet in enumerate(self.bullets):
            if bullet.from_enemy:
                continue
            for ei, enemy in enumerate(self.enemies):
                if ei in killed_enemies:
                    continue
                if _bullet_hit(bullet, enemy, ENEMY_SPRITE):
                    spent_bullets.add(bi)
                    killed_enemies.add(ei)
                    self.score += POINTS_PER_ENEMY
                    self._boom(enemy.x, enemy.y)
                    break
        if spent_bullets:
            self.bullets = [b for i, b in enumerate(self.bullets) if i not in spent_bullets]
        if killed_enemies:
            self.enemies = [e for i, e in enumerate(self.enemies) if i not in killed_enemies]

        # Anything touching the ship ends the run.
        for enemy in self.enemies:
            if _overlap(enemy, ENEMY_SPRITE, self.ship, SHIP_SPRITE):
                self._ship_destroyed()
                return
        for rock in self.asteroids:
            if _overlap(rock, ASTEROID_SPRITE, self.ship, SHIP_SPRITE):
                self._ship_destroyed()
                return
        for bullet in self.bullets:
            if bullet.from_enemy and _bullet_hit(bullet, self.ship, SHIP_SPRITE):
                self._ship_destroyed()
                return

    def _boom(self, x: float, y: float, big: bool = False) -> None:
        """Add an explosion. Sprites share the anchor of whatever they replace,
        so the burst lands exactly where the entity was."""
        seconds = BOOM_BIG_SECONDS if big else BOOM_SECONDS
        self.explosions.append(
            Explosion(x=x, y=y, timer=seconds, duration=seconds, big=big)
        )

    def _ship_destroyed(self) -> None:
        self._boom(self.ship.x, self.ship.y, big=True)
        self.shake_timer = SHAKE_SECONDS
        self.lives -= 1
        if self.lives <= 0:
            self.game_over = True
            self.high_score = max(self.high_score, self.score)
            return
        # Only reachable if STARTING_LIVES was raised: clear the screen of
        # threats and put the ship back so the player is not killed instantly.
        self.enemies.clear()
        self.asteroids.clear()
        self.bullets.clear()
        self.ship.x = self._ship_start_x()
        self.ship.y = self._max_y(SHIP_SPRITE)

    def _cull(self) -> None:
        limit = float(self.height)
        self.bullets = [b for b in self.bullets if -1.0 <= b.y <= limit]
        self.enemies = [e for e in self.enemies if e.y <= limit]
        self.asteroids = [a for a in self.asteroids if a.y <= limit]

    def _check_phase(self) -> None:
        name = self.difficulty.phase_name
        if name != self.phase:
            self.phase = name
            self.banner = name
            self.banner_timer = BANNER_SECONDS

    # --- small helpers -------------------------------------------------------

    def _max_x(self, sprite: Sprite) -> float:
        """Right-most anchor keeping a sprite in the field (0 if it cannot fit)."""
        return max(0.0, float(self.width - sprite.width))

    def _max_y(self, sprite: Sprite) -> float:
        return max(0.0, float(self.height - sprite.height))

    def _spawn_x(self, sprite: Sprite) -> float:
        """A random anchor along the top edge that keeps the sprite on screen.

        The max(1, ...) keeps randrange legal when the field is narrower than
        the sprite -- which really happens, on a very small terminal.
        """
        return float(self.rng.randrange(max(1, self.width - sprite.width + 1)))

    def _ship_start_x(self) -> float:
        return max(0.0, float((self.width - SHIP_SPRITE.width) // 2))

    def _ship_min_y(self) -> float:
        """Top of the ship's zone, never below the bottom it is clamped to."""
        return min(float(int(self.height * SHIP_ZONE_TOP)), self._max_y(SHIP_SPRITE))

    def _star_count(self) -> int:
        return max(6, int(self.width * self.height * STAR_DENSITY))

    def _new_star(self, anywhere: bool = False) -> Star:
        depth = self.rng.randrange(len(STAR_SPEEDS))
        return Star(
            x=float(self.rng.randrange(self.width)),
            y=self.rng.uniform(0.0, self.height - 1.0) if anywhere else 0.0,
            speed=STAR_SPEEDS[depth],
            depth=depth,
        )


# --- self-test ---------------------------------------------------------------
# Runs the simulation with no terminal attached. Plain asserts, no pytest.


def _fresh(width: int = 60, height: int = 20, seed: int = 7, fps: int = 30) -> GameState:
    return GameState(width, height, fps=fps, rng=random.Random(seed))


def _check_difficulty_curve() -> None:
    from difficulty import get_difficulty as gd

    assert not gd(0).enemies_shoot, "phase 1 must not shoot back"
    assert gd(0).max_asteroids == 0, "phase 1 must have no asteroids"
    assert gd(SHOOT_START).enemies_shoot, "enemies must shoot at SHOOT_START"
    assert gd(ASTEROID_START).max_asteroids > 0, "asteroids must appear at ASTEROID_START"

    # Harder over time: spawns get more frequent, enemies get faster.
    previous = gd(0)
    for score in range(0, SCORE_CAP + 1, 5):
        now = gd(score)
        assert now.enemy_spawn_seconds <= previous.enemy_spawn_seconds + 1e-9
        assert now.enemy_speed >= previous.enemy_speed - 1e-9
        assert now.max_enemies >= previous.max_enemies
        previous = now

    # The plateau: identical snapshots past the cap, forever.
    assert gd(SCORE_CAP) == gd(SCORE_CAP * 10) == gd(10 ** 6), "difficulty must clamp"


def _check_sprite_hitboxes() -> None:
    """The hitbox is the visible art, and both sprite sets agree on it."""
    from entities import SPRITES_ASCII

    for key in ("ship", "enemy", "asteroid", "player_bullet", "enemy_bullet"):
        uni, ascii_art = SPRITES_UNICODE[key], SPRITES_ASCII[key]
        assert uni.cells == ascii_art.cells, "%s: ASCII and Unicode hitboxes differ" % key
        assert (uni.width, uni.height) == (
            ascii_art.width,
            ascii_art.height,
        ), "%s: ASCII and Unicode sizes differ" % key

    assert (SHIP_SPRITE.width, SHIP_SPRITE.height) == (5, 2), "ship is not 5x2"
    assert (ENEMY_SPRITE.width, ENEMY_SPRITE.height) == (3, 2), "enemy is not 3x2"
    assert (ASTEROID_SPRITE.width, ASTEROID_SPRITE.height) == (4, 2), "asteroid is not 4x2"
    assert (SHIP_NOSE_DX, 0) in SHIP_SPRITE.cells, "the ship needs a nose to fire from"

    # A shot through a blank corner of the ship must miss. This is the whole
    # point of cell-exact collisions, so it is worth asserting directly.
    blanks = [dx for dx in range(SHIP_SPRITE.width) if (dx, 0) not in SHIP_SPRITE.cells]
    assert blanks, "the ship sprite has no blank corner to test"
    state = _fresh()
    state.bullets.append(
        Bullet(
            x=state.ship.x + blanks[0],
            y=state.ship.y,
            prev_y=state.ship.y,
            dy=0.0,
            from_enemy=True,
        )
    )
    state.update(Intent())
    assert not state.game_over, "a shot through empty space must not kill the ship"


def _check_frame_rate_independence() -> None:
    """One second of world time must play out the same at any frame rate."""
    for fps in (15, 30, 60, 120):
        state = GameState(60, 20, fps=fps, rng=random.Random(3))
        state.enemies.clear()
        rock = Asteroid(x=10.0, y=0.0, dy=6.0, dx=0.0)
        state.asteroids.append(rock)
        for _ in range(fps):  # exactly one second, however many frames that is
            state.update(Intent())
        assert abs(rock.y - 6.0) < 0.05, "asteroid drifted at %d fps: y=%.3f" % (fps, rock.y)


def _check_spawning_and_caps() -> None:
    for score in (0, ASTEROID_START, SCORE_CAP * 5):
        state = _fresh()
        state.score = score
        seen_enemy = False
        for _ in range(800):
            state.update(Intent())
            d = state.difficulty
            assert len(state.enemies) <= d.max_enemies, "enemy cap breached"
            assert len(state.asteroids) <= d.max_asteroids, "asteroid cap breached"
            seen_enemy = seen_enemy or bool(state.enemies)
            if state.game_over:  # keep the sim alive so we can keep counting
                state.reset()
                state.score = score
        assert seen_enemy, "enemies never spawned at score %d" % score


def _check_asteroids_switch_on() -> None:
    state = _fresh()
    state.score = 0
    for _ in range(200):  # well past the disabled spawner's countdown
        state.update(Intent())
        assert not state.asteroids, "asteroids appeared before the threshold"
        if state.game_over:
            state.reset()
    state.score = ASTEROID_START
    for _ in range(300):
        state.update(Intent())
        if state.asteroids:
            break
        if state.game_over:
            state.reset()
            state.score = ASTEROID_START
    assert state.asteroids, "asteroids never appeared after the threshold"


def _check_shooting_scores() -> None:
    state = _fresh()
    state.enemies.clear()
    # Line the enemy up under the ship's muzzle: the ship fires from its middle
    # column, so centre the (narrower) enemy on that column.
    target = Enemy(
        x=state.ship.x + SHIP_NOSE_DX - ENEMY_SPRITE.width // 2,
        y=state.ship.y - 5.0,
        dy=0.0,
    )
    state.enemies.append(target)
    for _ in range(60):
        state.update(Intent(fire=True))
        if target not in state.enemies:
            break
    assert target not in state.enemies, "a point-blank shot failed to kill"
    assert state.score >= POINTS_PER_ENEMY, "killing an enemy scored nothing"
    assert state.explosions, "a kill should leave an explosion behind"


def _check_collision_ends_game() -> None:
    state = _fresh()
    state.enemies.append(Enemy(x=state.ship.x, y=state.ship.y, dy=0.0))
    state.update(Intent())
    assert state.game_over, "colliding with an enemy must end the run"
    assert state.high_score == state.score, "high score not recorded on death"
    assert state.shake_timer > 0.0, "death should shake the screen"

    state = _fresh()
    state.asteroids.append(Asteroid(x=state.ship.x, y=state.ship.y, dy=0.0))
    state.update(Intent())
    assert state.game_over, "colliding with an asteroid must end the run"

    # An enemy shot straight down the ship's nose column.
    state = _fresh()
    nose_x = state.ship.x + SHIP_NOSE_DX
    state.bullets.append(
        Bullet(
            x=nose_x, y=state.ship.y, prev_y=state.ship.y - 1.0, dy=0.0, from_enemy=True
        )
    )
    state.update(Intent())
    assert state.game_over, "an enemy bullet must end the run"

    # The death animation has to keep playing once the run is over, or it would
    # freeze mid-jolt behind the game-over panel.
    shake_at_death = state.shake_timer
    for _ in range(3):
        state.update(Intent())
    assert state.shake_timer < shake_at_death, "effects froze after game over"


def _check_ship_stays_in_bounds() -> None:
    state = _fresh()
    for _ in range(200):  # hold up-left, then down-right, hard against the walls
        state.update(Intent(dx=-1, dy=-1))
    assert state.ship.x == 0.0
    assert state.ship.y == state._ship_min_y(), "ship left its zone going up"
    for _ in range(200):
        state.update(Intent(dx=1, dy=1))
        if state.game_over:
            break
    assert state.ship.x <= state._max_x(SHIP_SPRITE), "ship's wing left the field"
    assert state.ship.y <= state._max_y(SHIP_SPRITE), "ship's hull left the field"


def _check_random_play_is_stable() -> None:
    rng = random.Random(1234)
    state = GameState(60, 20, rng=rng)
    runs = 0
    for _ in range(4000):
        state.update(
            Intent(dx=rng.choice((-1, 0, 1)), dy=rng.choice((-1, 0, 1)), fire=rng.random() < 0.4)
        )
        for entity, sprite in [(e, ENEMY_SPRITE) for e in state.enemies] + [
            (a, ASTEROID_SPRITE) for a in state.asteroids
        ]:
            assert 0.0 <= entity.x <= state.width, "entity escaped sideways"
            assert entity.x <= state._max_x(sprite) + 1e-9, "sprite hung off the edge"
        if state.game_over:
            runs += 1
            state.reset()
    assert runs > 0, "random play never died -- the game is too easy to be real"
    # Resizes mid-flight must not blow up -- including to a field smaller than
    # the sprites themselves, which is where the spawn maths can go negative.
    for size in ((30, 12), (2, 2), (1, 1), (400, 400)):
        state.resize(*size)
        for _ in range(120):
            state.update(Intent(dx=1, dy=-1, fire=True))
            if state.game_over:
                state.reset()


def run_selftest() -> int:
    checks = (
        ("difficulty curve and plateau", _check_difficulty_curve),
        ("sprite hitboxes match the art", _check_sprite_hitboxes),
        ("speed is frame-rate independent", _check_frame_rate_independence),
        ("spawning and on-screen caps", _check_spawning_and_caps),
        ("asteroids gated by threshold", _check_asteroids_switch_on),
        ("shooting an enemy scores", _check_shooting_scores),
        ("collisions end the run", _check_collision_ends_game),
        ("ship stays inside its zone", _check_ship_stays_in_bounds),
        ("random play stays stable", _check_random_play_is_stable),
    )
    for name, check in checks:
        check()
        print("  ok  %s" % name)
    print("\n%d checks passed" % len(checks))
    return 0
