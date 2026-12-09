import pygame
import random
from collections import deque
import config
from math import cos, sin, sqrt, tau, hypot, pi, atan2


class SpatialHash:
    def __init__(self, cell_size=150):
        self.cell_size = cell_size
        self.grid = {}

    def _get_cell_coords(self, x, y):
        return int(x // self.cell_size), int(y // self.cell_size)

    def insert(self, entity):
        cs = self.cell_size
        cell = (int(entity.x // cs), int(entity.y // cs))
        bucket = self.grid.get(cell)
        if bucket is None:
            self.grid[cell] = [entity]
        else:
            bucket.append(entity)

    def clear(self):
        self.grid.clear()

    def get_nearby(self, x, y):
        cs = self.cell_size
        cx = int(x // cs)
        cy = int(y // cs)
        xm = cx - 1
        xp = cx + 1
        ym = cy - 1
        yp = cy + 1
        g_get = self.grid.get
        res = []
        ext = res.extend
        for k in ((xm, ym), (xm, cy), (xm, yp), (cx, ym), (cx, cy), (cx, yp), (xp, ym), (xp, cy), (xp, yp)):
            b = g_get(k)
            if b:
                ext(b)
        return res

class Plant:
    def __init__(self, x, y, max_food, nutrient):
        self.x = x
        self.y = y
        self.max_food = max_food
        self.food_count = max_food
        self.nutrient = nutrient
        self.age = 0
        self.dead = False

    def grow(self, multiplier=1.0):
        growth = int(5 * multiplier)
        self.food_count = min(self.max_food, self.food_count + growth)

    def eat(self):
        if self.food_count > 0:
            self.food_count -= 1
            return self.nutrient
        return 0

    def update(self, world):
        self.age += 1
        if self.age > self.max_age:
            self.dead = True



class Tree(Plant):
    def __init__(self, x, y, tree_type=None, radius=None, is_mega=False, mega_species=None, is_tall=False):
        max_leaves = config.TREE_MAX_LEAVES * (2 if is_mega else 1)
        super().__init__(x, y, max_leaves, config.TREE_LEAF_NUTRIENT)
        self.is_mega = bool(is_mega)
        self.is_tall = (not self.is_mega) and bool(is_tall)
        if mega_species in ('mega_oak', 'mega_spruce'):
            self.mega_species = mega_species
            self.tree_type = 'oak' if mega_species == 'mega_oak' else 'pine'
        else:
            self.tree_type = tree_type if tree_type in ("pine", "oak") else random.choice(("pine", "oak"))
            self.mega_species = ('mega_oak' if self.tree_type == 'oak' else 'mega_spruce') if self.is_mega else None
        self.levels = config.MEGA_TREE_LEVELS if self.is_mega else (config.TALL_TREE_LEVELS if self.is_tall else 1)
        self.beehive = None
        if self.is_mega:
            self.radius = int(radius) if radius is not None else config.MEGA_TREE_RADIUS
            self.max_age = config.PLANT_MAX_AGE * 5.0
            self.max_nuts = config.TREE_MAX_NUTS + 6
        elif self.is_tall:
            self.radius = int(radius) if radius is not None else config.TALL_TREE_RADIUS
            self.max_age = config.PLANT_MAX_AGE * 2.0
            self.max_nuts = config.TREE_MAX_NUTS + 2
        else:
            self.radius = int(radius) if radius is not None else 15
            self.max_age = config.PLANT_MAX_AGE * random.uniform(0.8, 1.2)
            self.max_nuts = config.TREE_MAX_NUTS
        self.visual_seed = random.randint(0, 100000)
        self.fall_tint = random.choice((
            (214, 146, 36),
            (198, 96, 34),
            (178, 66, 32),
            (218, 174, 48),
        ))
        self.canopy_angle = random.uniform(0, tau)
        self._nut_batches = [self.nut_drop_for_season("spring")]
        self._nut_count = self._nut_batches[0]
        self.beaver_gnaw = 0.0
        self.felled_by_beaver = False
        self.has_squirrel_cache = False
        self.cache_is_decoy = False
        self.cache_owner = None
        self.cache_owner_id = None
        self.cache_known_by = set()
        self.cached_food = []
        self.cached_freshness = []
        self.cache_max_food = config.SQUIRREL_TREE_CACHE_MAX_FOOD
        self.cache_dampness = 0.0
        self.cache_wall_lining = 0.0
        self.cache_occupants = []
        self.nut_offsets = [
            (
                int(round(cos(i * (tau / config.TREE_MAX_NUTS) + random.uniform(-0.18, 0.18)) * random.uniform(self.radius * 0.85, self.radius * 1.35))),
                int(round(sin(i * (tau / config.TREE_MAX_NUTS) + random.uniform(-0.18, 0.18)) * random.uniform(self.radius * 0.85, self.radius * 1.35))),
            )
            for i in range(config.TREE_MAX_NUTS)
        ]

    def has_leaves(self, season):
        if self.dead or self.food_count <= 0:
            return False
        if self.tree_type == "oak" and season == "winter":
            return False
        return True

    def nut_drop_for_season(self, season):
        if self.tree_type == "pine":
            return config.PINE_NUTS_FALL if season == "fall" else config.PINE_NUTS_REGULAR
        if season == "fall":
            return config.OAK_NUTS_FALL
        if season == "winter":
            return config.OAK_NUTS_WINTER
        return config.OAK_NUTS_REGULAR

    @property
    def cached_nuts(self):
        return len(self.cached_food)

    @cached_nuts.setter
    def cached_nuts(self, value):
        target = max(0, min(self.cache_max_food, int(value)))
        while len(self.cached_food) < target:
            self.cached_food.append('oak_nut' if self.tree_type == 'oak' else 'pine_nut')
        if len(self.cached_food) > target:
            del self.cached_food[target:]
        if target > 0 and not self.has_squirrel_cache:
            self.has_squirrel_cache = True

    def create_squirrel_cache(self, owner, is_decoy=False):
        """Carve a squirrel cache (or decoy cache) hollow in this tree."""
        self.has_squirrel_cache = True
        self.cache_is_decoy = bool(is_decoy)
        self.cache_owner = owner
        self.cache_owner_id = id(owner) if owner is not None else None
        if owner is not None:
            self.cache_known_by.add(id(owner))
        return True

    def discover_cache(self, squirrel):
        if squirrel is not None and self.has_squirrel_cache:
            self.cache_known_by.add(id(squirrel))

    def is_cache_known_by(self, squirrel):
        if squirrel is None or not self.has_squirrel_cache:
            return False
        return self.is_cache_owner(squirrel) or (id(squirrel) in self.cache_known_by)

    def line_cache_walls(self, amount=0.35):
        self.cache_wall_lining = min(1.0, self.cache_wall_lining + float(amount))
        self.cache_dampness = max(0.0, self.cache_dampness - float(amount) * 0.85)
        for i in range(len(self.cached_freshness)):
            self.cached_freshness[i] = min(1.0, self.cached_freshness[i] + 0.15)
        return True

    def store_cache_food(self, item_type='oak_nut', amount=1):
        if not self.has_squirrel_cache or self.cache_is_decoy:
            return 0
        space = max(0, self.cache_max_food - len(self.cached_food))
        added = min(max(0, int(amount)), space)
        for _ in range(added):
            self.cached_food.append(item_type)
            self.cached_freshness.append(1.0)
        return added

    def take_cache_food(self):
        if not self.cached_food:
            return None
        if self.cached_freshness:
            self.cached_freshness.pop(0)
        return self.cached_food.pop(0)

    def is_cache_owner(self, squirrel):
        if squirrel is None or not self.has_squirrel_cache:
            return False
        if self.cache_owner is squirrel:
            return True
        return self.cache_owner_id is not None and self.cache_owner_id == id(squirrel)

    @property
    def nut_count(self):
        return self._nut_count

    @nut_count.setter
    def nut_count(self, value):
        clamped = max(0, min(self.max_nuts, int(value)))
        self._nut_batches = [clamped] if clamped > 0 else []
        self._nut_count = clamped

    def grow_nuts(self, season=None, amount=None):
        if self.dead:
            return
        if amount is None:
            gain = 0 if self.food_count <= 0 else self.nut_drop_for_season(season or "spring")
        else:
            gain = max(0, int(amount))
        self._nut_batches.append(gain)
        lifetime = max(1, int(getattr(config, 'TREE_NUT_LIFETIME_DAYS', 2)))
        self._nut_batches = self._nut_batches[-lifetime:]
        total = sum(self._nut_batches)
        excess = total - self.max_nuts
        idx = 0
        while excess > 0 and idx < len(self._nut_batches):
            take = min(self._nut_batches[idx], excess)
            self._nut_batches[idx] -= take
            excess -= take
            total -= take
            idx += 1
        self._nut_count = total

    def nut_nutrient(self, season="spring"):
        if self.is_mega and season in ("summer", "fall"):
            return config.MEGA_ACORN_NUTRIENT
        return config.TREE_NUT_NUTRIENT

    def eat_nut(self, season="spring"):
        for i, count in enumerate(self._nut_batches):
            if count > 0:
                self._nut_batches[i] = count - 1
                self._nut_count -= 1
                return self.nut_nutrient(season)
        return 0

    def gnaw_by_beaver(self, world, amount=None):
        """Consume bark/heartwood nutrients from this tree; fells the tree in fall once fully gnawed."""
        if self.dead:
            return (0.0, False)
        step = config.BEAVER_GNAW_PER_BITE if amount is None else max(0.0, float(amount))
        self.beaver_gnaw += step
        if self.is_mega:
            self.beaver_gnaw = min(0.5, self.beaver_gnaw)
            return (config.BEAVER_BARK_NUTRIENT, False)
        if world.season != "fall":
            # Gnaw gradually through the year without felling until fall
            self.beaver_gnaw = min(0.95, self.beaver_gnaw)
        nutrients = (
            config.BEAVER_HEARTWOOD_NUTRIENT
            if self.beaver_gnaw >= 0.70
            else config.BEAVER_BARK_NUTRIENT
        )
        if world.season == "fall" and self.beaver_gnaw >= 1.0 and not world.tree_has_active_brood(self):
            self.beaver_gnaw = 1.0
            self.dead = True
            self.felled_by_beaver = True
            return (config.BEAVER_HEARTWOOD_NUTRIENT, True)
        return (nutrients, False)

    def update(self, world):
        # Trees only die at the start of spring so foliage/nests never vanish mid-season
        self.age += 1
        if self.has_squirrel_cache and not self.cache_is_decoy and not self.dead:
            weather = getattr(world, 'weather', 'clear')
            damp_gain = config.CACHE_DAMP_RAIN_RATE if weather == "rain" else config.CACHE_DAMP_BASE_RATE
            eff_gain = damp_gain * (1.0 - 0.85 * self.cache_wall_lining)
            if weather == "rain" or self.cache_wall_lining < 0.85:
                self.cache_dampness = min(1.0, max(0.0, self.cache_dampness + eff_gain - 0.0005 * self.cache_wall_lining))
            elif self.cache_wall_lining >= 0.85:
                self.cache_dampness = max(0.0, self.cache_dampness - 0.0012)
            if self.cached_food:
                while len(self.cached_freshness) < len(self.cached_food):
                    self.cached_freshness.append(1.0)
                spoil_rate = config.CACHE_SPOIL_BASE_RATE * (0.25 + 2.8 * self.cache_dampness) * (1.0 - 0.82 * self.cache_wall_lining)
                kept_items = []
                kept_fresh = []
                for it, fr in zip(self.cached_food, self.cached_freshness):
                    n_fr = fr - spoil_rate
                    if n_fr > 0.0:
                        kept_items.append(it)
                        kept_fresh.append(n_fr)
                self.cached_food = kept_items
                self.cached_freshness = kept_fresh

class Bush(Plant):
    def __init__(self, x, y, is_bramble=False):
        self.is_bramble = bool(is_bramble)
        max_f = config.BUSH_MAX_BERRIES + (4 if self.is_bramble else 0)
        nut_v = config.BRAMBLE_BERRY_NUTRIENT if self.is_bramble else config.BERRY_NUTRIENT
        super().__init__(x, y, max_f, nut_v)
        self.radius = config.BRAMBLE_RADIUS if self.is_bramble else 20
        self.max_age = config.PLANT_MAX_AGE * (4.0 if self.is_bramble else random.uniform(0.8, 1.2))
        self.visual_seed = random.randint(0, 100000)
        self.lobe_offsets = [
            (
                int(round(cos(i * (tau / 6.0) + random.uniform(-0.35, 0.35)) * random.uniform(self.radius * 0.28, self.radius * 0.56))),
                int(round(sin(i * (tau / 6.0) + random.uniform(-0.35, 0.35)) * random.uniform(self.radius * 0.28, self.radius * 0.56))),
                random.uniform(0.42, 0.58),
            )
            for i in range(6)
        ]
        self.berry_offsets = [(int(self.radius * 0.6 * random.uniform(-1, 1)), int(self.radius * 0.6 * random.uniform(-1, 1))) for _ in range(max_f)]

class GrassPatch(Plant):
    """Perennial tall meadow grass that feeds herbivores, conceals small animals, and records flattened trails."""

    def __init__(self, x, y, radius=None):
        super().__init__(x, y, config.GRASS_MAX_FOOD, config.GRASS_NUTRIENT)
        self.radius = int(radius) if radius is not None else 18
        self.max_age = config.PLANT_MAX_AGE * 10
        self.visual_seed = random.randint(0, 100000)
        self.flattened_at_tick = -1
        self.flattened_until_tick = 0
        self.flatten_dx = 1.0
        self.flatten_dy = 0.0
        blade_count = 24 if self.radius >= 22 else 18
        self.grass_blades = [
            (
                int(round(cos(i * (tau / blade_count) + random.uniform(-0.35, 0.35)) * random.uniform(1.5, self.radius * 0.90))),
                int(round(sin(i * (tau / blade_count) + random.uniform(-0.35, 0.35)) * random.uniform(1.5, self.radius * 0.78))),
                random.randint(9, 17),
                random.randint(-5, 5),
                random.randint(-22, 22),
            )
            for i in range(blade_count)
        ]

    def flatten(self, dx, dy, world_tick):
        mag = hypot(dx, dy)
        if mag > 1e-4:
            self.flatten_dx = dx / mag
            self.flatten_dy = dy / mag
        self.flattened_at_tick = int(world_tick)
        self.flattened_until_tick = int(world_tick + config.FULL_DAY_LENGTH * 0.5)

    def is_flattened(self, world):
        return (
            self.flattened_until_tick > getattr(world, 'total_tick', 0)
            and self.flattened_at_tick > getattr(world, 'grass_pop_tick', -1)
        )

    def regrow(self, season):
        if season in ("spring", "summer"):
            self.food_count = min(self.max_food, self.food_count + 2)
        elif season == "fall":
            self.food_count = min(self.max_food, self.food_count + 1)
        elif season == "winter":
            self.food_count = min(self.food_count, 2)

    def update(self, world):
        self.age += 1


class FallenLog:
    """Hollow fallen log providing shelter and sleep cover for ground prey and foxes."""

    def __init__(self, x, y, length=None, angle=None):
        self.x = float(x)
        self.y = float(y)
        self.length = float(random.randint(38, 56) if length is None else length)
        self.radius = max(10.0, self.length * 0.28)
        self.angle = random.uniform(-0.75, 0.75) if angle is None else float(angle)
        self.occupants = []
        self.visual_seed = random.randint(0, 100000)

    def is_near(self, x, y, margin=0.0):
        lim = self.radius + margin
        return (self.x - x) ** 2 + (self.y - y) ** 2 <= lim * lim

    def add_occupant(self, occupant):
        if occupant not in self.occupants:
            self.occupants.append(occupant)

    def remove_occupant(self, occupant):
        if occupant in self.occupants:
            self.occupants.remove(occupant)


class Track:
    """Lightweight muddy, snow, or blood droplet track emitted by moving animals."""

    __slots__ = ('x', 'y', 'dx', 'dy', 'species', 'created_tick', 'is_snow', 'is_blood')

    def __init__(self, x, y, dx, dy, species, created_tick, is_snow=False, is_blood=False):
        self.x = float(x)
        self.y = float(y)
        self.dx = float(dx)
        self.dy = float(dy)
        self.species = species
        self.created_tick = int(created_tick)
        self.is_snow = bool(is_snow)
        self.is_blood = bool(is_blood)


class SoundEvent:
    """Short-lived spatial acoustic call (alarm chirp, wolf howl, posture, submit, alert)."""

    __slots__ = ('x', 'y', 'kind', 'species', 'source', 'radius', 'created_tick', 'duration', 'pack_id', 'signature', 'color')

    def __init__(self, x, y, kind, species, source, radius, created_tick, duration, pack_id=None, signature=None, color=None):
        self.x = float(x)
        self.y = float(y)
        self.kind = kind
        self.species = species
        self.source = source
        self.radius = float(radius)
        self.created_tick = int(created_tick)
        self.duration = int(duration)
        self.pack_id = pack_id
        self.signature = signature
        self.color = color


class Boulder:
    """Physical rock/sunning-rock landmark used for territory marking, snake basking, and beaver pebbles."""

    def __init__(self, x, y, radius=None):
        self.x = float(x)
        self.y = float(y)
        self.radius = float(random.randint(12, 19) if radius is None else radius)
        self.visual_seed = random.randint(0, 100000)
        self.is_sunning_rock = True
        self.dead = False
        self.max_pebbles = 60
        self.pebbles = self.max_pebbles
        self.polygon_offsets = [
            (
                int(round(cos(i * (tau / 7.0) + random.uniform(-0.18, 0.18)) * self.radius * random.uniform(0.76, 1.08))),
                int(round(sin(i * (tau / 7.0) + random.uniform(-0.18, 0.18)) * self.radius * random.uniform(0.66, 0.96))),
            )
            for i in range(7)
        ]

    def take_pebble(self, amount=1):
        """Harvest loose river-lining pebbles from this boulder without destroying the rock."""
        taken = min(self.pebbles, max(0, int(amount)))
        self.pebbles -= taken
        return taken

    def replenish(self):
        """Replenish loose pebbles on season changes so stones remain gatherable over years."""
        self.pebbles = min(self.max_pebbles, self.pebbles + 15)


class SaltLick:
    """High-value natural mineral salt lick that restores sprint muscle fatigue and health."""

    def __init__(self, x, y, radius=None):
        self.x = float(x)
        self.y = float(y)
        self.radius = float(config.SALT_LICK_RADIUS if radius is None else radius)
        self.dead = False
        self.visual_seed = random.randint(0, 100000)
        self.polygon_offsets = [
            (
                int(round(cos(i * (tau / 7.0) + random.uniform(-0.18, 0.18)) * self.radius * random.uniform(0.68, 1.02))),
                int(round(sin(i * (tau / 7.0) + random.uniform(-0.18, 0.18)) * self.radius * random.uniform(0.54, 0.88))),
            )
            for i in range(7)
        ]


class CliffLedge:
    """Sun-baked elevated rock ledge: snake basking boost, predator scouting, raptor cliff nests, impassable to small prey."""

    def __init__(self, x, y, radius=None):
        self.x = float(x)
        self.y = float(y)
        self.radius = float(config.CLIFF_LEDGE_RADIUS if radius is None else radius)
        self.dead = False
        self.max_pebbles = 80
        self.pebbles = self.max_pebbles
        self.visual_seed = random.randint(0, 100000)
        self.polygon_offsets = [
            (
                int(round(cos(i * (tau / 8.0) + random.uniform(-0.14, 0.14)) * self.radius * random.uniform(0.80, 1.06))),
                int(round(sin(i * (tau / 8.0) + random.uniform(-0.14, 0.14)) * self.radius * random.uniform(0.64, 0.92))),
            )
            for i in range(8)
        ]

    def contains(self, x, y, margin=0.0):
        lim = self.radius + float(margin)
        return (x - self.x) ** 2 + (y - self.y) ** 2 <= lim * lim

    def take_pebble(self, amount=1):
        taken = min(self.pebbles, max(0, int(amount)))
        self.pebbles -= taken
        return taken

    def replenish(self):
        self.pebbles = min(self.max_pebbles, self.pebbles + 20)


class Beehive:
    """Rare tree beehive: stings co-nesting animals; bears slowly climb 10s to harvest for full hunger + 50% thirst."""

    def __init__(self, tree):
        self.tree = tree
        self.x = float(tree.x)
        self.y = float(tree.y)
        self.dead = False
        self.visual_seed = random.randint(0, 100000)
        tree.beehive = self


class HoneyScrap:
    """Dropped honey & larvae scraps under a raided beehive tree eaten by foxes, squirrels, sparrows, and rabbits."""

    def __init__(self, x, y, created_tick=0, charges=None):
        self.x = float(x)
        self.y = float(y)
        self.created_tick = int(created_tick)
        self.charges = int(config.HONEY_SCRAP_MAX_CHARGES if charges is None else charges)
        self.radius = 9.0
        self.dead = False

    def eat_scrap(self):
        if self.dead or self.charges <= 0:
            return 0.0
        self.charges -= 1
        if self.charges <= 0:
            self.dead = True
        return float(config.HONEY_SCRAP_NUTRIENT)

    def update(self, world):
        if self.dead:
            return
        if (world.total_tick - self.created_tick) >= config.FULL_DAY_LENGTH:
            self.dead = True


class ShedAntler:
    """Buck antler shed at end of winter; lasts 2 seasons; gnawed for fatigue/health or used by raptors to lock nest decay."""

    def __init__(self, x, y, created_tick=0, charges=4):
        self.x = float(x)
        self.y = float(y)
        self.created_tick = int(created_tick)
        self.charges = int(charges)
        self.radius = 8.0
        self.dead = False

    def gnaw_charge(self):
        if self.dead or self.charges <= 0:
            return False
        self.charges -= 1
        if self.charges <= 0:
            self.dead = True
        return True

    def take_whole(self):
        if self.dead:
            return False
        self.dead = True
        return True

    def update(self, world):
        if self.dead:
            return
        if (world.total_tick - self.created_tick) >= config.SHED_ANTLER_LIFETIME_SEASONS * config.SEASON_LENGTH:
            self.dead = True


class ShedFur:
    """Rare shed fur from deer/bear spring molts or wolf/bear grapples; grants 1 full season of perfect nest heating & mud/grass lock."""

    def __init__(self, x, y, source_species='deer', created_tick=0):
        self.x = float(x)
        self.y = float(y)
        self.source_species = source_species
        self.created_tick = int(created_tick)
        self.radius = 7.0
        self.dead = False

    def take(self):
        if self.dead:
            return False
        self.dead = True
        return True

    def update(self, world):
        if self.dead:
            return
        if (world.total_tick - self.created_tick) >= 2 * config.SEASON_LENGTH:
            self.dead = True


class TerritoryMark:
    """Lazy-decaying territorial claim anchored to a physical landmark or ground scrape."""

    __slots__ = (
        'x', 'y', 'owner_id', 'species', 'landmark_type', 'created_tick',
        'expires_tick', 'landmark_obj', 'owner_ref', 'pack_id', 'radius',
    )

    def __init__(self, x, y, owner_id, species, landmark_type, created_tick, expires_tick, landmark_obj=None, owner_ref=None, pack_id=None, radius=None):
        self.x = float(x)
        self.y = float(y)
        self.owner_id = owner_id
        self.species = species
        self.landmark_type = landmark_type
        self.created_tick = int(created_tick)
        self.expires_tick = int(expires_tick)
        self.landmark_obj = landmark_obj
        self.owner_ref = owner_ref
        self.pack_id = pack_id
        self.radius = float(radius if radius is not None else config.TERRITORY_RADIUS.get(species, 150.0))

    def is_active(self, total_tick):
        if total_tick >= self.expires_tick:
            return False
        if self.owner_ref is not None and getattr(self.owner_ref, 'dead', False):
            # Pack marks stay active while at least one packmate lives
            if self.pack_id is not None and getattr(self.owner_ref, 'pack', None) is not None:
                return any(not getattr(m, 'dead', True) for m in self.owner_ref.pack.members)
            return False
        if self.landmark_obj is not None and getattr(self.landmark_obj, 'dead', False):
            return False
        return True


class WaterHole:
    def __init__(self, x, y, w, h, is_swamp=False):
        self.x = x
        self.y = y
        self.w = w
        self.h = h
        self.frozen = False
        self.is_swamp = is_swamp
        self.visual_seed = random.randint(0, 100000)
        if is_swamp:
            pad_count = random.randint(3, 5)
            self.lily_pads = [
                (
                    int(round(random.uniform(-w * 0.28, w * 0.28))),
                    int(round(random.uniform(-h * 0.26, h * 0.26))),
                    random.randint(4, 7),
                    random.uniform(0.0, tau),
                    random.random() < 0.45,
                )
                for _ in range(pad_count)
            ]
            reed_count = random.randint(5, 8)
            self.reeds = [
                (
                    int(round(cos(ang := random.uniform(0.0, tau)) * (w * 0.46 + random.uniform(-2, 4)))),
                    int(round(sin(ang) * (h * 0.46 + random.uniform(-2, 4)))),
                    random.randint(7, 12),
                    random.randint(-3, 3),
                )
                for _ in range(reed_count)
            ]
        else:
            self.lily_pads = ()
            self.reeds = ()

class BurrowEntrance:
    """Single surface entrance, hidden exit hole, or slope-side entrance in a linked burrow network."""

    def __init__(self, x, y, integrity=None, is_exit_hole=False, soil_type='clay', is_slope_entrance=False, slope_dir=(0.0, 1.0)):
        self.x = float(x)
        self.y = float(y)
        self.is_exit_hole = bool(is_exit_hole)
        self.is_slope_entrance = bool(is_slope_entrance)
        self.slope_dir = slope_dir
        self.soil_type = soil_type if soil_type in ('sand', 'clay') else 'clay'
        self.radius = config.BURROW_EXIT_HOLE_RADIUS if self.is_exit_hole else config.BURROW_RADIUS
        self.max_integrity = config.BURROW_MAX_INTEGRITY
        self.integrity = self.max_integrity if integrity is None else float(integrity)
        self.mud_reinforcement = 0.0
        self.snow_covered = 0.0
        self.visual_seed = random.randint(0, 100000)

    def is_snow_blocked(self):
        return self.snow_covered >= config.BURROW_SNOW_BLOCK_THRESHOLD

    def clear_snow(self, amount=None):
        step = config.BURROW_REDIG_PER_TICK if amount is None else float(amount)
        self.snow_covered = max(0.0, self.snow_covered - step)
        return not self.is_snow_blocked()


def _seg_point_dist_sq(x0, y0, x1, y1, px, py):
    vx, vy = x1 - x0, y1 - y0
    len_sq = vx * vx + vy * vy
    if len_sq <= 1e-6:
        return (px - x0) ** 2 + (py - y0) ** 2
    t = max(0.0, min(1.0, ((px - x0) * vx + (py - y0) * vy) / len_sq))
    cx, cy = x0 + vx * t, y0 + vy * t
    return (px - cx) ** 2 + (py - cy) ** 2


def _check_room_placement(fx, fy, rad, rooms, entrances, dug_nodes, dug_edges, max_rooms, depth_level=-1):
    """Ensure a new underground room does not overlap same-depth rooms, holes, or unrelated tunnels."""
    if len(rooms) >= max_rooms:
        return False
    for r in rooms:
        if getattr(r, 'depth_level', -1) != depth_level:
            continue
        min_sep = r.radius + rad + 10.0
        if (r.x - fx) ** 2 + (r.y - fy) ** 2 < min_sep * min_sep:
            return False
    if depth_level == -1:
        for e in entrances:
            min_e = e.radius + rad + 8.0
            if (e.x - fx) ** 2 + (e.y - fy) ** 2 < min_e * min_e:
                return False
    # Identify the up to 3 stem segments leading into (fx, fy) from the nearest dug node so the
    # room's own approach tunnel is allowed while any unrelated/crossing tunnel rejects placement.
    stem_indices = set()
    if dug_nodes and dug_edges:
        cur_pt = min(dug_nodes, key=lambda pt: (pt[0] - fx) ** 2 + (pt[1] - fy) ** 2)
        if (cur_pt[0] - fx) ** 2 + (cur_pt[1] - fy) ** 2 <= (rad + 16.0) ** 2:
            for _ in range(3):
                cur_d2 = (cur_pt[0] - fx) ** 2 + (cur_pt[1] - fy) ** 2
                best_idx = None
                best_other = None
                best_d2 = cur_d2
                for ei, (ex0, ey0, ex1, ey1) in enumerate(dug_edges):
                    if ei in stem_indices:
                        continue
                    if (ex0 - cur_pt[0]) ** 2 + (ey0 - cur_pt[1]) ** 2 < 2.0:
                        other = (ex1, ey1)
                    elif (ex1 - cur_pt[0]) ** 2 + (ey1 - cur_pt[1]) ** 2 < 2.0:
                        other = (ex0, ey0)
                    else:
                        continue
                    od2 = (other[0] - fx) ** 2 + (other[1] - fy) ** 2
                    if od2 > best_d2:
                        best_d2 = od2
                        best_idx = ei
                        best_other = other
                if best_idx is None:
                    break
                stem_indices.add(best_idx)
                cur_pt = best_other
    clear_r_sq = (rad + 7.5) ** 2
    for ei, (ex0, ey0, ex1, ey1) in enumerate(dug_edges):
        if ei in stem_indices:
            continue
        if _seg_point_dist_sq(ex0, ey0, ex1, ey1, fx, fy) < clear_r_sq:
            return False
    return True


class BurrowRoom:
    """Large single-purpose underground chamber: 'sleep', 'food', or 'nursery' at shallow (-1) or deep (-2) level."""

    def __init__(self, x, y, purpose=None, radius=None, soil_type='clay', depth_level=-1):
        self.x = float(x)
        self.y = float(y)
        self.radius = float(config.BURROW_ROOM_RADIUS if radius is None else radius)
        self.purpose = purpose if purpose in ('sleep', 'food', 'nursery') else None
        self.soil_type = soil_type if soil_type in ('sand', 'clay') else 'clay'
        self.depth_level = -2 if int(depth_level) <= -2 else -1
        self.is_flooded = False
        self.structural_integrity = 100.0
        self.max_structural_integrity = 100.0
        self.mud_reinforcement = 0.0
        self.insulation = 0.0
        self.dampness = 0.0
        self.wall_lining = 0.0
        self.fur_ticks = 0
        self.max_food = config.BURROW_FOOD_ROOM_MAX_FOOD
        self.stored_items = []
        self.stored_freshness = []
        count = max(1, self.max_food)
        base_ang = random.uniform(0.0, tau)
        self.food_offsets = [
            (
                int(round(cos(base_ang + i * (tau / count)) * self.radius * 0.48)),
                int(round(sin(base_ang + i * (tau / count)) * self.radius * 0.48)),
            )
            for i in range(count)
        ]

    @property
    def food_stored(self):
        return len(self.stored_items)

    def set_purpose(self, purpose):
        """Assign a single permanent purpose ('sleep', 'food', or 'nursery') if not yet dedicated."""
        if self.purpose is not None or purpose not in ('sleep', 'food', 'nursery'):
            return False
        self.purpose = purpose
        return True

    def contains(self, x, y, margin=0.0):
        lim = self.radius + margin
        return (self.x - x) ** 2 + (self.y - y) ** 2 <= lim * lim

    def apply_mud(self, amount=0.35):
        self.mud_reinforcement = min(1.0, self.mud_reinforcement + float(amount))
        self.structural_integrity = min(self.max_structural_integrity, self.structural_integrity + 28.0)
        return True

    def apply_bedding(self, amount=0.35):
        if self.purpose == 'food':
            self.wall_lining = min(1.0, self.wall_lining + float(amount))
            self.dampness = max(0.0, self.dampness - float(amount) * 0.85)
            for i in range(len(self.stored_freshness)):
                self.stored_freshness[i] = min(1.0, self.stored_freshness[i] + 0.15)
        else:
            self.insulation = min(1.0, self.insulation + float(amount))
        return True

    def apply_fur(self, ticks=None):
        """Apply luxury shed fur: perfect winter heating & locks mud/grass decay for a full season."""
        self.fur_ticks = int(config.SEASON_LENGTH if ticks is None else ticks)
        self.insulation = 1.0
        return True

    def store_food(self, item_type='berry', amount=1):
        if self.purpose != 'food':
            return 0
        space = max(0, self.max_food - len(self.stored_items))
        added = min(max(0, int(amount)), space)
        for _ in range(added):
            self.stored_items.append(item_type)
            self.stored_freshness.append(1.0)
        return added

    def take_food(self):
        if self.purpose != 'food' or not self.stored_items:
            return None
        if self.stored_freshness:
            self.stored_freshness.pop(0)
        return self.stored_items.pop(0)

    def update_room(self, world, burrow_lowest_depth=-1):
        """Update structural integrity (soil/rain/mud), rain flooding, and food spoilage; return True if caved in."""
        weather = getattr(world, 'weather', 'clear')
        season = getattr(world, 'season', 'spring')
        snow_depth = getattr(world, 'snow_depth', 0.0)
        snow_melting = (season == "spring" and weather != "snow" and snow_depth > 0.005)
        self.is_flooded = (weather == "rain" and self.depth_level <= burrow_lowest_depth)
        soil_mult = config.SOIL_RAIN_DECAY_MULT.get(self.soil_type, 1.0)
        w_mult = 1.0
        if weather == "rain":
            w_mult *= config.ROOM_STRUCTURAL_RAIN_MULT * soil_mult
        elif snow_melting:
            w_mult *= config.ROOM_STRUCTURAL_SNOWMELT_MULT * soil_mult
        elif self.soil_type == 'sand':
            w_mult *= 1.35
        mud_guard = max(0.18, 1.0 - 0.78 * self.mud_reinforcement)
        if getattr(self, 'fur_ticks', 0) > 0:
            self.fur_ticks -= 1
            self.insulation = 1.0
        else:
            self.structural_integrity = max(0.0, self.structural_integrity - config.ROOM_STRUCTURAL_DECAY_BASE * w_mult * mud_guard)

        if self.purpose == 'food':
            damp_gain = config.CACHE_DAMP_RAIN_RATE if (weather == "rain" or self.is_flooded) else config.CACHE_DAMP_BASE_RATE
            if self.soil_type == 'sand':
                damp_gain *= 1.35
            eff_gain = damp_gain * (1.0 - 0.85 * self.wall_lining)
            if weather == "rain" or self.wall_lining < 0.85:
                self.dampness = min(1.0, max(0.0, self.dampness + eff_gain - 0.0005 * self.wall_lining))
            elif self.wall_lining >= 0.85:
                self.dampness = max(0.0, self.dampness - 0.0012)
            if self.stored_items:
                while len(self.stored_freshness) < len(self.stored_items):
                    self.stored_freshness.append(1.0)
                deep_mult = config.BURROW_DEEP_SPOIL_MULT if (self.depth_level <= -2 and not self.is_flooded) else 1.0
                spoil_rate = config.CACHE_SPOIL_BASE_RATE * (0.25 + 2.8 * self.dampness) * (1.0 - 0.82 * self.wall_lining) * deep_mult
                kept_items = []
                kept_fresh = []
                for it, fr in zip(self.stored_items, self.stored_freshness):
                    n_fr = fr - spoil_rate
                    if n_fr > 0.0:
                        kept_items.append(it)
                        kept_fresh.append(n_fr)
                self.stored_items = kept_items
                self.stored_freshness = kept_fresh

        return self.structural_integrity <= 0.0


class Burrow:
    def __init__(self, x, y, base_elevation=0):
        self.x = float(x)
        self.y = float(y)
        self.base_elevation = int(base_elevation)
        self.radius = config.BURROW_RADIUS
        self.owner_male = None
        self.owner_female = None
        self.warren = None
        self.max_occupants = config.BURROW_MAX_OCCUPANTS
        self.occupants = []
        self.intruders = []
        self.non_predator_intruders = []
        self.compromised_until_tick = 0
        self.compromised_by_predator = False
        self.intruder_alert_tick = 0
        self.rooms = []
        self.recent_cave_ins = []
        self.decoy_tips = []
        self.deep_nodes = []
        self.flooded_depth = None
        self.active_dig_task = None
        self._active_digger = None
        self._dig_retry_tick = 0
        self.visual_seed = random.randint(0, 100000)
        self.dead = False
        self.entrances = [BurrowEntrance(self.x, self.y, config.BURROW_MAX_INTEGRITY, is_exit_hole=False)]
        self.tunnel_segments = []
        self.dug_nodes = [(self.x, self.y)]
        self.dug_edges = []
        count = max(1, config.BURROW_FOOD_ROOM_MAX_FOOD)
        base_ang = random.uniform(0, tau)
        self.food_offsets = [
            (
                int(round(cos(base_ang + i * (tau / count) + random.uniform(-0.18, 0.18)) * random.uniform(self.radius + 3, self.radius + 8))),
                int(round(sin(base_ang + i * (tau / count) + random.uniform(-0.18, 0.18)) * random.uniform(self.radius + 3, self.radius + 8))),
            )
            for i in range(count)
        ]

    @property
    def food_stored(self):
        return sum(r.food_stored for r in self.rooms if r.purpose == 'food')

    @property
    def stored_items(self):
        items = []
        for r in self.rooms:
            if r.purpose == 'food':
                items.extend(r.stored_items)
        return items

    @property
    def max_food(self):
        food_rooms = [r for r in self.rooms if r.purpose == 'food']
        return sum(r.max_food for r in food_rooms)

    @property
    def integrity(self):
        if not self.entrances:
            return 0.0
        return max(e.integrity for e in self.entrances)

    def nearest_entrance(self, x, y, include_blocked=True, prefer_exit=False):
        cands = self.entrances if include_blocked else [e for e in self.entrances if not e.is_snow_blocked()]
        if not cands:
            cands = self.entrances
        if not cands:
            return None
        if prefer_exit:
            exits = [e for e in cands if e.is_exit_hole]
            if exits:
                cands = exits
        return min(cands, key=lambda e: (e.x - x) ** 2 + (e.y - y) ** 2)

    def entrance_at(self, x, y, margin=0.0):
        for e in self.entrances:
            lim = e.radius + margin
            if (e.x - x) ** 2 + (e.y - y) ** 2 <= lim * lim:
                return e
        return None

    def get_rooms(self, purpose=None):
        if purpose is None:
            return list(self.rooms)
        return [r for r in self.rooms if r.purpose == purpose]

    def room_at(self, x, y, margin=0.0, depth_level=None):
        for r in self.rooms:
            if depth_level is not None and getattr(r, 'depth_level', -1) != depth_level:
                continue
            if r.contains(x, y, margin=margin):
                return r
        return None

    def can_place_room(self, x, y, radius=None, depth_level=-1):
        rad = float(config.BURROW_ROOM_RADIUS if radius is None else radius)
        return _check_room_placement(
            float(x), float(y), rad, self.rooms, self.entrances, self.dug_nodes, self.dug_edges, config.BURROW_MAX_ROOMS, depth_level=depth_level
        )

    def _point_hits_room(self, x, y, margin=6.0, depth_level=None):
        for r in self.rooms:
            if depth_level is not None and getattr(r, 'depth_level', -1) != depth_level:
                continue
            if r.contains(x, y, margin=margin):
                return True
        return False

    def add_room(self, x, y, purpose=None, radius=None, world=None, soil_type=None, depth_level=-1):
        rad = float(config.BURROW_ROOM_RADIUS if radius is None else radius)
        fx, fy = float(x), float(y)
        d_lvl = -2 if int(depth_level) <= -2 else -1
        if not self.can_place_room(fx, fy, rad, depth_level=d_lvl):
            return None
        st = soil_type if soil_type in ('sand', 'clay') else (world.get_soil_type(fx, fy) if world is not None else 'clay')
        room = BurrowRoom(fx, fy, purpose=purpose, radius=rad, soil_type=st, depth_level=d_lvl)
        if self.dug_nodes:
            nx, ny = min(self.dug_nodes, key=lambda pt: (pt[0] - fx) ** 2 + (pt[1] - fy) ** 2)
            if 4.0 < (nx - fx) ** 2 + (ny - fy) ** 2 <= (rad + 22.0) ** 2:
                self.dug_edges.append((nx, ny, fx, fy))
        self.dug_nodes.append((fx, fy))
        if d_lvl <= -2:
            self.add_deep_section(fx, fy)
        self.rooms.append(room)
        return room

    def lowest_depth(self):
        if self.deep_nodes or any(getattr(r, 'depth_level', -1) <= -2 for r in self.rooms):
            return -2
        return -1

    def add_deep_section(self, x, y):
        """Record a -2 deep shaft/sump node inside the burrow network."""
        fx, fy = float(x), float(y)
        if not any((nx - fx) ** 2 + (ny - fy) ** 2 <= 10.0 ** 2 for nx, ny in self.deep_nodes):
            self.deep_nodes.append((fx, fy))
        return True

    def has_deep_at(self, x, y, margin=20.0):
        m_sq = margin * margin
        for nx, ny in self.deep_nodes:
            if (nx - x) ** 2 + (ny - y) ** 2 <= m_sq:
                return True
        for rm in self.rooms:
            if getattr(rm, 'depth_level', -1) <= -2 and rm.contains(x, y, margin=margin * 0.5):
                return True
        return False

    def is_depth_flooded(self, depth_level, world=None):
        if world is not None and getattr(world, 'weather', 'clear') != 'rain':
            return False
        return self.flooded_depth is not None and depth_level <= self.flooded_depth

    def check_slope_exit(self, x, y, depth_level, world):
        """Open a hillside slope-side entrance if digging at -1 out from elevated ground into lower slope."""
        if world is None or depth_level != -1 or getattr(self, 'base_elevation', 0) < 1:
            return None
        if len(self.entrances) >= config.BURROW_MAX_ENTRANCES or world.in_water(x, y):
            return None
        terr_e = world.get_land_elevation(x, y)
        if terr_e < self.base_elevation:
            if any((e.x - x) ** 2 + (e.y - y) ** 2 < 34.0 ** 2 for e in self.entrances):
                return None
            soil = world.get_soil_type(x, y) if hasattr(world, 'get_soil_type') else 'clay'
            return self.add_entrance(x, y, is_exit_hole=False, soil_type=soil, is_slope_entrance=True)
        return None

    def is_dug(self, x, y, margin=None):
        """Return True if (x, y) lies inside already-dug tunnel nodes/edges, rooms, or an entrance."""
        lim = 8.5 if margin is None else float(margin)
        lim_sq = lim * lim
        ent_lim_sq = max(lim, 11.0) ** 2
        for ent in self.entrances:
            if (ent.x - x) ** 2 + (ent.y - y) ** 2 <= ent_lim_sq:
                return True
        for room in self.rooms:
            if room.contains(x, y, margin=1.5):
                return True
        for nx, ny in self.dug_nodes:
            if (nx - x) ** 2 + (ny - y) ** 2 <= lim_sq:
                return True
        for x0, y0, x1, y1 in self.dug_edges:
            vx, vy = x1 - x0, y1 - y0
            len_sq = vx * vx + vy * vy
            if len_sq > 1e-6:
                t = max(0.0, min(1.0, ((x - x0) * vx + (y - y0) * vy) / len_sq))
                px, py = x0 + vx * t, y0 + vy * t
                if (px - x) ** 2 + (py - y) ** 2 <= lim_sq:
                    return True
        return False

    def has_underground_los(self, x0, y0, x1, y1):
        """Return True only if a straight line between (x0, y0) and (x1, y1) stays inside dug space (no corners)."""
        dist = hypot(x1 - x0, y1 - y0)
        if dist <= 16.0:
            return True
        steps = max(2, int(dist // 5.5) + 1)
        for i in range(1, steps):
            t = i / steps
            px = x0 + (x1 - x0) * t
            py = y0 + (y1 - y0) * t
            if not self.is_dug(px, py, margin=9.5):
                return False
        return True

    def can_turn_around(self, x, y, ux, uy):
        """Return True if at a room, entrance hub, or dead end where thin-tunnel animals can reverse."""
        if self.room_at(x, y, margin=2.0) is not None:
            return True
        if self.entrance_at(x, y, margin=8.0) is not None:
            return True
        mag = hypot(ux, uy)
        if mag <= 1e-6:
            return True
        fx, fy = ux / mag, uy / mag
        for ang_deg in (0.0, -35.0, 35.0, -65.0, 65.0):
            rad = ang_deg * (pi / 180.0)
            ca, sa = cos(rad), sin(rad)
            rx = fx * ca - fy * sa
            ry = fx * sa + fy * ca
            if self.is_dug(x + rx * 10.5, y + ry * 10.5, margin=8.5):
                return False
        return True

    def find_tunnel_path(self, x0, y0, x1, y1):
        """Find a waypoint path along dug_nodes/dug_edges from (x0, y0) to (x1, y1)."""
        if not self.dug_nodes:
            return [(float(x1), float(y1))]
        if self.has_underground_los(x0, y0, x1, y1):
            return [(float(x1), float(y1))]
        nodes = self.dug_nodes
        adj = {i: [] for i in range(len(nodes))}
        idx_map = {pt: i for i, pt in enumerate(nodes)}
        for ax, ay, bx, by in self.dug_edges:
            ia = idx_map.get((ax, ay))
            ib = idx_map.get((bx, by))
            if ia is None:
                ia = min(range(len(nodes)), key=lambda idx: (nodes[idx][0] - ax) ** 2 + (nodes[idx][1] - ay) ** 2)
            if ib is None:
                ib = min(range(len(nodes)), key=lambda idx: (nodes[idx][0] - bx) ** 2 + (nodes[idx][1] - by) ** 2)
            if ia != ib:
                adj[ia].append(ib)
                adj[ib].append(ia)
        start = min(range(len(nodes)), key=lambda idx: (nodes[idx][0] - x0) ** 2 + (nodes[idx][1] - y0) ** 2)
        goal = min(range(len(nodes)), key=lambda idx: (nodes[idx][0] - x1) ** 2 + (nodes[idx][1] - y1) ** 2)
        if start == goal:
            return [nodes[goal], (float(x1), float(y1))]
        q = deque([start])
        parent = {start: None}
        while q:
            cur = q.popleft()
            if cur == goal:
                break
            for nxt in adj.get(cur, ()):
                if nxt not in parent:
                    parent[nxt] = cur
                    q.append(nxt)
        if goal not in parent:
            return [(float(x1), float(y1))]
        path = []
        cur = goal
        while cur is not None:
            path.append(nodes[cur])
            cur = parent[cur]
        path.reverse()
        path.append((float(x1), float(y1)))
        return path

    def record_dug_point(self, x, y):
        """Save newly excavated tunnel coordinates so re-traversal requires no digging/stamina."""
        fx, fy = float(x), float(y)
        if not self.dug_nodes:
            self.dug_nodes.append((fx, fy))
            return True
        nearest_x, nearest_y = min(self.dug_nodes, key=lambda pt: (pt[0] - fx) ** 2 + (pt[1] - fy) ** 2)
        dist = hypot(nearest_x - fx, nearest_y - fy)
        if dist >= config.BURROW_TUNNEL_NODE_SPACING and len(self.dug_nodes) < 220:
            self.dug_nodes.append((fx, fy))
            self.dug_edges.append((nearest_x, nearest_y, fx, fy))
            return True
        return False

    def add_entrance(self, x, y, from_x=None, from_y=None, is_exit_hole=True, soil_type='clay', is_slope_entrance=False, slope_dir=(0.0, 1.0)):
        if len(self.entrances) >= config.BURROW_MAX_ENTRANCES:
            return None
        ent = BurrowEntrance(
            x, y, config.BURROW_MAX_INTEGRITY,
            is_exit_hole=is_exit_hole, soil_type=soil_type,
            is_slope_entrance=is_slope_entrance, slope_dir=slope_dir,
        )
        self.entrances.append(ent)
        if self.dug_nodes:
            nx, ny = min(self.dug_nodes, key=lambda pt: (pt[0] - ent.x) ** 2 + (pt[1] - ent.y) ** 2)
            d2 = (nx - ent.x) ** 2 + (ny - ent.y) ** 2
            if 4.0 < d2 <= 28.0 ** 2:
                self.dug_edges.append((nx, ny, ent.x, ent.y))
        self.dug_nodes.append((ent.x, ent.y))
        return ent

    def _carve_bent_branch(self, world, start_pt, angle, total_dist):
        """Carve a 2-segment bent tunnel branch avoiding water and existing rooms."""
        sx, sy = start_pt
        mid_d = total_dist * 0.52
        bend = angle + random.choice((-0.55, 0.55))
        mx = min(max(sx + cos(angle) * mid_d, 35.0), config.SCREEN_WIDTH - 35.0)
        my = min(max(sy + sin(angle) * mid_d, 35.0), config.SCREEN_HEIGHT - 35.0)
        ex = min(max(mx + cos(bend) * (total_dist * 0.52), 35.0), config.SCREEN_WIDTH - 35.0)
        ey = min(max(my + sin(bend) * (total_dist * 0.52), 35.0), config.SCREEN_HEIGHT - 35.0)
        if world.in_water(mx, my) or world.in_water(ex, ey):
            return None
        for frac in (0.35, 0.65, 1.0):
            cx1 = sx + (mx - sx) * frac
            cy1 = sy + (my - sy) * frac
            cx2 = mx + (ex - mx) * frac
            cy2 = my + (ey - my) * frac
            if self._point_hits_room(cx1, cy1, margin=5.0) or self._point_hits_room(cx2, cy2, margin=5.0):
                return None
        for p0, p1 in (((sx, sy), (mx, my)), ((mx, my), (ex, ey))):
            seg_d = hypot(p1[0] - p0[0], p1[1] - p0[1])
            steps = max(2, int(seg_d // config.BURROW_TUNNEL_NODE_SPACING))
            prev = min(self.dug_nodes, key=lambda pt: (pt[0] - p0[0]) ** 2 + (pt[1] - p0[1]) ** 2)
            for s_i in range(1, steps + 1):
                t = s_i / steps
                nx = p0[0] + (p1[0] - p0[0]) * t
                ny = p0[1] + (p1[1] - p0[1]) * t
                if (nx - prev[0]) ** 2 + (ny - prev[1]) ** 2 >= 36.0:
                    self.dug_nodes.append((nx, ny))
                    self.dug_edges.append((prev[0], prev[1], nx, ny))
                    prev = (nx, ny)
        return (ex, ey)

    def needs_npc_digging(self, season="spring"):
        if self.dead:
            return False
        if not self.get_rooms('sleep') or not self.get_rooms('food'):
            return True
        if any(getattr(r, 'is_flooded', False) for r in self.get_rooms('sleep')) and len(self.rooms) < config.BURROW_MAX_ROOMS:
            if all(getattr(r, 'is_flooded', False) or r.depth_level <= -2 for r in self.get_rooms('sleep')):
                return True
        if not self.deep_nodes:
            return True
        if season == "spring" and not self.get_rooms('nursery'):
            return True
        if len(self.decoy_tips) < 2:
            return True
        exit_count = sum(1 for e in self.entrances if getattr(e, 'is_exit_hole', False))
        return exit_count < 3 and len(self.entrances) < config.BURROW_MAX_ENTRANCES

    def _plan_next_dig_task(self, world):
        season = getattr(world, 'season', 'spring')
        sleep_rooms = self.get_rooms('sleep')
        if not sleep_rooms or (len(self.rooms) < config.BURROW_MAX_ROOMS and all(getattr(r, 'is_flooded', False) for r in sleep_rooms)):
            goal = ('room', 'sleep')
        elif not self.get_rooms('food'):
            goal = ('room', 'food')
        elif not self.deep_nodes:
            goal = ('deep_sump', None)
        elif season == "spring" and not self.get_rooms('nursery'):
            goal = ('room', 'nursery')
        elif len(self.decoy_tips) < 2:
            goal = ('decoy', None)
        elif sum(1 for e in self.entrances if getattr(e, 'is_exit_hole', False)) < 3 and len(self.entrances) < config.BURROW_MAX_ENTRANCES:
            goal = ('exit', None)
        else:
            return None

        kind, purpose = goal
        ang_map = {'sleep': 0.0, 'food': 2.15, 'nursery': 4.25}
        for attempt in range(18):
            if kind == 'room':
                start_pt = (self.x, self.y)
                base_a = (self.visual_seed % 628) * 0.01 + ang_map.get(purpose, 0.0)
                ang = base_a + (0.0 if attempt == 0 else (attempt / 18.0) * tau + random.uniform(-0.15, 0.15))
                total_dist = random.uniform(62.0, 96.0)
            elif kind == 'decoy':
                start_pt = (self.x, self.y)
                ang = (attempt / 18.0) * tau + random.uniform(-0.15, 0.15)
                total_dist = random.uniform(38.0, 56.0)
            elif kind == 'deep_sump':
                start_pt = (self.x, self.y)
                ang = (attempt / 18.0) * tau + random.uniform(-0.15, 0.15)
                total_dist = random.uniform(30.0, 52.0)
            else:
                start_pt = random.choice(self.dug_nodes) if self.dug_nodes else (self.x, self.y)
                ang = (attempt / 18.0) * tau + random.uniform(-0.15, 0.15)
                total_dist = random.uniform(60.0, 94.0)
            sx, sy = start_pt
            mid_d = total_dist * 0.52
            bend = ang + random.choice((-0.55, 0.55))
            mx = min(max(sx + cos(ang) * mid_d, 40.0), config.SCREEN_WIDTH - 40.0)
            my = min(max(sy + sin(ang) * mid_d, 40.0), config.SCREEN_HEIGHT - 40.0)
            ex = min(max(mx + cos(bend) * (total_dist * 0.52), 40.0), config.SCREEN_WIDTH - 40.0)
            ey = min(max(my + sin(bend) * (total_dist * 0.52), 40.0), config.SCREEN_HEIGHT - 40.0)
            if hypot(ex - self.x, ey - self.y) > config.BURROW_TUNNEL_MAX_RANGE - 10.0:
                continue
            if world.in_water(mx, my) or world.in_water(ex, ey):
                continue
            if any(
                self._point_hits_room(sx + (mx - sx) * f, sy + (my - sy) * f, margin=5.0)
                or self._point_hits_room(mx + (ex - mx) * f, my + (ey - my) * f, margin=5.0)
                for f in (0.35, 0.70, 1.0)
            ):
                continue
            if kind == 'room':
                if not self.can_place_room(ex, ey):
                    continue
                if any(_seg_point_dist_sq(ex0, ey0, ex1, ey1, ex, ey) < (config.BURROW_ROOM_RADIUS + 6.0) ** 2 for ex0, ey0, ex1, ey1 in self.dug_edges):
                    continue
                return {'kind': 'room', 'purpose': purpose, 'waypoints': [(mx, my), (ex, ey)], 'wp_idx': 0, 'carve_ticks': 0}
            elif kind == 'decoy':
                if any((ex - dt[0]) ** 2 + (ey - dt[1]) ** 2 < 24.0 ** 2 for dt in self.decoy_tips):
                    continue
                if any((ex - e.x) ** 2 + (ey - e.y) ** 2 < 20.0 ** 2 for e in self.entrances):
                    continue
                return {'kind': 'decoy', 'purpose': None, 'waypoints': [(mx, my), (ex, ey)], 'wp_idx': 0, 'carve_ticks': 0}
            elif kind == 'deep_sump':
                return {'kind': 'deep_sump', 'purpose': None, 'waypoints': [(mx, my), (ex, ey)], 'wp_idx': 0, 'carve_ticks': 0}
            else:
                if any((ex - e.x) ** 2 + (ey - e.y) ** 2 < config.BURROW_ENTRANCE_MIN_SPACING ** 2 for e in self.entrances):
                    continue
                if any((ex - ob.x) ** 2 + (ey - ob.y) ** 2 < 34.0 ** 2 for ob in world.burrows if ob is not self):
                    continue
                return {'kind': 'exit', 'purpose': None, 'waypoints': [(mx, my), (ex, ey)], 'wp_idx': 0, 'carve_ticks': 0}
        return None

    def step_npc_dig(self, rabbit, world):
        """Advance physical incremental digging by an NPC rabbit; returns True while actively digging."""
        if self.dead:
            return False
        if self.active_dig_task is None:
            if world.total_tick < getattr(self, '_dig_retry_tick', 0):
                return False
            task = self._plan_next_dig_task(world)
            if task is None:
                self._dig_retry_tick = world.total_tick + 90
                return False
            self.active_dig_task = task
        task = self.active_dig_task
        wps = task['waypoints']
        idx = task['wp_idx']
        rabbit.underground_mode = True
        rabbit.active_burrow = self
        rabbit.is_hidden = True
        soil = world.get_soil_type(rabbit.x, rabbit.y) if hasattr(world, 'get_soil_type') else 'clay'
        soil_spd = config.SOIL_DIG_SPEED_MULT.get(soil, 1.0)
        if idx < len(wps):
            tx, ty = wps[idx]
            dx, dy = tx - rabbit.x, ty - rabbit.y
            dist = hypot(dx, dy)
            step_spd = max(0.65, rabbit.base_speed * config.BURROW_TUNNEL_NEW_SPEED_MULT * 1.45 * soil_spd)
            if dist <= step_spd + 1.5:
                rabbit.x, rabbit.y = float(tx), float(ty)
                self.record_dug_point(rabbit.x, rabbit.y)
                task['wp_idx'] += 1
            else:
                ux, uy = dx / dist, dy / dist
                nx, ny = rabbit.x + ux * step_spd, rabbit.y + uy * step_spd
                if world.in_water(nx, ny):
                    self.active_dig_task = None
                    return False
                rabbit.x, rabbit.y = nx, ny
                rabbit.vx, rabbit.vy = ux * step_spd, uy * step_spd
                rabbit._render_heading = atan2(uy, ux)
                self.record_dug_point(rabbit.x, rabbit.y)
            return True
        if task['kind'] == 'decoy':
            self.decoy_tips.append((float(wps[-1][0]), float(wps[-1][1])))
            self.active_dig_task = None
            return self.needs_npc_digging(getattr(world, 'season', 'spring'))
        if task['kind'] == 'deep_sump':
            tx, ty = wps[-1]
            self.add_deep_section(tx, ty)
            self.active_dig_task = None
            return self.needs_npc_digging(getattr(world, 'season', 'spring'))
        task['carve_ticks'] += 1
        needed = (config.BURROW_ROOM_CARVE_TICKS // 2) if task['kind'] == 'room' else (config.BURROW_DIG_TICKS // 2)
        if task['carve_ticks'] >= needed:
            tx, ty = wps[-1]
            if task['kind'] == 'room':
                self.add_room(tx, ty, purpose=task['purpose'], world=world)
            else:
                st = world.get_soil_type(tx, ty) if hasattr(world, 'get_soil_type') else 'clay'
                self.add_entrance(tx, ty, is_exit_hole=True, soil_type=st)
                self.check_slope_exit(tx, ty, -1, world)
            self.active_dig_task = None
            return self.needs_npc_digging(getattr(world, 'season', 'spring'))
        return True

    def build_npc_warren_network(self, world, include_nursery=False):
        """Construct an NPC warren network with a main entrance, non-overlapping rooms, and exit holes."""
        base_ang = random.uniform(0.0, tau)
        specs = [('sleep', 0.0), ('food', 2.15)]
        if include_nursery:
            specs.append(('nursery', 4.25))
        for purp, ang_off in specs:
            if self.get_rooms(purp):
                continue
            for attempt in range(12):
                ang = base_ang + ang_off + (0.0 if attempt == 0 else random.uniform(-0.85, 0.85))
                pt = self._carve_bent_branch(world, (self.x, self.y), ang, random.uniform(62.0, 96.0))
                if pt is not None and self.add_room(pt[0], pt[1], purpose=purp) is not None:
                    break
        target_exits = random.randint(3, 5)
        attempts = 0
        while sum(1 for e in self.entrances if e.is_exit_hole) < target_exits and attempts < 14 and len(self.entrances) < config.BURROW_MAX_ENTRANCES:
            attempts += 1
            anchor = random.choice(self.dug_nodes)
            ang = random.uniform(0.0, tau)
            pt = self._carve_bent_branch(world, anchor, ang, random.uniform(60.0, 96.0))
            if pt is None:
                continue
            if any((pt[0] - e.x) ** 2 + (pt[1] - e.y) ** 2 < config.BURROW_ENTRANCE_MIN_SPACING ** 2 for e in self.entrances):
                continue
            if any((pt[0] - ob.x) ** 2 + (pt[1] - ob.y) ** 2 < 34.0 ** 2 for ob in world.burrows if ob is not self):
                continue
            self.add_entrance(pt[0], pt[1], anchor[0], anchor[1], is_exit_hole=True)
        for idx in range(12):
            if len(self.decoy_tips) >= 2:
                break
            ang_d = (idx / 12.0) * tau + random.uniform(-0.15, 0.15)
            pt = self._carve_bent_branch(world, (self.x, self.y), ang_d, random.uniform(36.0, 56.0))
            if pt is not None and all((pt[0] - e.x) ** 2 + (pt[1] - e.y) ** 2 >= 20.0 ** 2 for e in self.entrances):
                self.decoy_tips.append((float(pt[0]), float(pt[1])))

    def repair_entrance(self, entrance=None, amount=None):
        target = entrance or (self.entrances[0] if self.entrances else None)
        if target is None:
            return False
        gain = config.BURROW_REPAIR_PER_TICK if amount is None else float(amount)
        target.integrity = min(target.max_integrity, target.integrity + gain)
        target.clear_snow(config.BURROW_REDIG_PER_TICK)
        return True

    def update(self, world):
        if self.dead:
            return
        weather = getattr(world, 'weather', 'clear')
        season = getattr(world, 'season', 'spring')
        snow_depth = getattr(world, 'snow_depth', 0.0)
        snow_melting = (season == "spring" and weather != "snow" and snow_depth > 0.005)
        mult = 1.0
        if weather == "rain":
            mult *= config.BURROW_RAIN_DECAY_MULT
        if snow_melting:
            mult *= config.BURROW_SNOWMELT_DECAY_MULT
        decay = config.BURROW_DECAY_PER_TICK * mult
        surviving = []
        for e in self.entrances:
            if hasattr(world, 'get_soil_type'):
                e.soil_type = world.get_soil_type(e.x, e.y)
            soil_m = config.SOIL_RAIN_DECAY_MULT.get(e.soil_type, 1.0) if (weather == "rain" or snow_melting) else 1.0
            mud_g = max(0.25, 1.0 - 0.70 * getattr(e, 'mud_reinforcement', 0.0))
            e.integrity = max(0.0, e.integrity - decay * soil_m * mud_g)
            if weather == "snow":
                e.snow_covered = min(1.0, e.snow_covered + config.BURROW_SNOW_PILE_RATE)
            elif season == "winter" and snow_depth > 0.45:
                e.snow_covered = min(1.0, e.snow_covered + config.BURROW_SNOW_PILE_RATE * 0.25)
            elif weather == "rain" or snow_melting or season != "winter":
                e.snow_covered = max(0.0, e.snow_covered - 0.004)
            if e.integrity > 0.0:
                surviving.append(e)
        if len(surviving) != len(self.entrances):
            self.entrances = surviving
            if not self.entrances:
                self.dead = True
                self.tunnel_segments.clear()
                self.dug_nodes.clear()
                self.dug_edges.clear()
                self.rooms.clear()
                return
            self.x = float(self.entrances[0].x)
            self.y = float(self.entrances[0].y)

        self.recent_cave_ins.clear()
        low_d = self.lowest_depth()
        self.flooded_depth = low_d if weather == "rain" else None
        kept_rooms = []
        for rm in self.rooms:
            if hasattr(rm, 'update_room') and rm.update_room(world, burrow_lowest_depth=low_d):
                self.recent_cave_ins.append((rm.x, rm.y, rm.radius, rm.purpose))
            else:
                kept_rooms.append(rm)
        if len(kept_rooms) != len(self.rooms):
            self.rooms = kept_rooms

    def store_food(self, item_type='berry', amount=1, room=None):
        """Store food exclusively in 'food' purpose rooms (max 6 per food room)."""
        if room is not None:
            if room in self.rooms and room.purpose == 'food':
                return room.store_food(item_type=item_type, amount=amount)
            return 0
        remaining = max(0, int(amount))
        added_total = 0
        for r in self.rooms:
            if r.purpose == 'food' and remaining > 0:
                added = r.store_food(item_type=item_type, amount=remaining)
                added_total += added
                remaining -= added
        return added_total

    def take_food(self, room=None):
        if room is not None:
            if room in self.rooms and room.purpose == 'food' and room.food_stored > 0:
                return room.take_food()
            return None
        for r in self.rooms:
            if r.purpose == 'food' and r.food_stored > 0:
                return r.take_food()
        return None

    def get_male(self):
        return self.owner_male if self.owner_male and not getattr(self.owner_male, 'dead', True) else None

    def get_female(self):
        return self.owner_female if self.owner_female and not getattr(self.owner_female, 'dead', True) else None

    def add_occupant(self, occupant):
        if occupant not in self.occupants:
            self.occupants.append(occupant)

    def remove_occupant(self, occupant):
        if occupant in self.occupants:
            self.occupants.remove(occupant)

    def add_intruder(self, predator, world_tick=0, duration=480):
        if predator is None or getattr(predator, 'dead', True):
            return
        if predator not in self.intruders:
            self.intruders.append(predator)
        self.compromised_by_predator = True
        self.compromised_until_tick = max(self.compromised_until_tick, int(world_tick) + duration)

    def remove_intruder(self, predator):
        if predator in self.intruders:
            self.intruders.remove(predator)
        if not self.intruders:
            self.compromised_by_predator = False

    def get_active_intruders(self, world_tick=None):
        self.intruders = [
            p for p in self.intruders
            if not getattr(p, 'dead', True) and getattr(p, 'intruding_burrow', None) is self
        ]
        if not self.intruders:
            self.compromised_by_predator = False
        return self.intruders

    def add_non_predator_intruder(self, intruder, world_tick=0):
        if intruder is None or getattr(intruder, 'dead', True):
            return
        if intruder not in self.non_predator_intruders:
            self.non_predator_intruders.append(intruder)
        self.intruder_alert_tick = max(self.intruder_alert_tick, int(world_tick) + 220)

    def remove_non_predator_intruder(self, intruder):
        if intruder in self.non_predator_intruders:
            self.non_predator_intruders.remove(intruder)

    def get_active_non_predator_intruders(self):
        self.non_predator_intruders = [
            p for p in self.non_predator_intruders
            if not getattr(p, 'dead', True) and getattr(p, 'intruding_burrow', None) is self
        ]
        return self.non_predator_intruders

    def is_compromised(self, world_tick=0):
        return bool(self.get_active_intruders(world_tick)) or (int(world_tick) < self.compromised_until_tick)

    def transfer_to_warren(self, new_warren):
        """Transfer burrow ownership from its previous warren/owners to new_warren."""
        old_w = getattr(self, 'warren', None)
        if old_w is not None and old_w is not new_warren:
            if getattr(old_w, 'home_burrow', None) is self:
                old_w.home_burrow = None
            for m in list(getattr(old_w, 'members', ())):
                if getattr(m, 'home_burrow', None) is self:
                    m.home_burrow = None
                    m.current_entrance = None
                    m.is_hidden = False
                    m.underground_mode = False
        for old_own in (self.owner_female, self.owner_male):
            if old_own is not None and getattr(old_own, 'home_burrow', None) is self and (new_warren is None or old_own not in new_warren.members):
                old_own.home_burrow = None
                old_own.current_entrance = None
                old_own.is_hidden = False
                old_own.underground_mode = False
        self.occupants = [o for o in self.occupants if new_warren is not None and o in new_warren.members]
        self.owner_female = None
        self.owner_male = None
        self.warren = new_warren
        if new_warren is not None:
            new_warren.home_burrow = self
            for m in getattr(new_warren, 'members', ()):
                if not getattr(m, 'dead', True):
                    m.home_burrow = self
                    m.current_entrance = self.entrances[0] if self.entrances else None
                    if m.gender == "female" and self.owner_female is None:
                        self.owner_female = m
                    elif m.gender == "male" and self.owner_male is None:
                        self.owner_male = m
                    self.add_occupant(m)


class SnakeDen:
    def __init__(self, x, y):
        self.x = x
        self.y = y
        self.radius = config.SNAKE_DEN_RADIUS
        self.occupants = []
        self.eggs_laid_this_winter = False
        self.visual_seed = random.randint(0, 100000)
        base_ang = random.uniform(0, tau)
        self.rock_offsets = [
            (
                int(round(cos(base_ang + i * (tau / 6.0) + random.uniform(-0.22, 0.22)) * random.uniform(self.radius * 0.65, self.radius * 1.05))),
                int(round(sin(base_ang + i * (tau / 6.0) + random.uniform(-0.22, 0.22)) * random.uniform(self.radius * 0.65, self.radius * 1.05))),
                random.randint(6, 10),
                random.randint(5, 8),
                random.randint(-14, 16),
            )
            for i in range(6)
        ]


class BeaverDam:
    """River dam built from riverbed pebbles and tree sticks, with a central chamber and underwater entrances."""

    def __init__(self, x, y, stage="foundation", colony_id=None, initial_water_level=None):
        self.x = float(x)
        self.y = float(y)
        self.width = config.BEAVER_DAM_WIDTH
        self.radius = config.BEAVER_DAM_CHAMBER_RADIUS
        self.stage = stage if stage in ("foundation", "building", "complete") else "foundation"
        self.colony_id = colony_id
        self.rocks_needed = config.BEAVER_DAM_ROCKS_REQUIRED
        self.rocks_placed = self.rocks_needed if self.stage in ("building", "complete") else 0
        self.sticks_needed = config.BEAVER_DAM_STICKS_REQUIRED
        self.sticks_placed = self.sticks_needed if self.stage == "complete" else 0
        self.max_integrity = config.BEAVER_DAM_MAX_INTEGRITY
        self.rock_integrity = self.max_integrity if self.stage == "complete" else 0.0
        self.stick_integrity = self.max_integrity if self.stage == "complete" else 0.0
        self.integrity = self.max_integrity if self.stage == "complete" else 0.0
        self.water_level_progress = (
            float(initial_water_level)
            if initial_water_level is not None
            else (0.15 if self.stage == "complete" else 0.0)
        )
        self.food_stored = 6 if self.stage == "complete" else 0
        self.max_food = config.BEAVER_DAM_MAX_FOOD
        self.chamber_insulation = 0.0
        self.occupants = []
        self.dead = False
        self._river = None
        self.visual_seed = random.randint(0, 100000)
        self.lodge_twigs = [
            (i * (tau / 10.0) + random.uniform(-0.18, 0.18), random.uniform(0.62, 1.08))
            for i in range(10)
        ]

    def upstream_entrance(self):
        return (max(20.0, self.x - config.BEAVER_DAM_ENTRANCE_OFFSET), float(self.y))

    def downstream_entrance(self):
        return (min(config.SCREEN_WIDTH - 20.0, self.x + config.BEAVER_DAM_ENTRANCE_OFFSET), float(self.y))

    def nearest_underwater_entrance(self, x, y):
        up = self.upstream_entrance()
        dn = self.downstream_entrance()
        return up if (up[0] - x) ** 2 + (up[1] - y) ** 2 <= (dn[0] - x) ** 2 + (dn[1] - y) ** 2 else dn

    def at_underwater_entrance(self, x, y, margin=18.0):
        for ex, ey in (self.upstream_entrance(), self.downstream_entrance()):
            if (ex - x) ** 2 + (ey - y) ** 2 <= margin * margin:
                return True
        return False

    def _sync_integrity(self):
        if self.stage != "complete":
            return
        self.integrity = min(
            self.max_integrity,
            max(0.0, min(self.rock_integrity, self.stick_integrity) * 0.5 + (self.rock_integrity + self.stick_integrity) * 0.25),
        )

    def _mark_river_dirty(self):
        rv = getattr(self, '_river', None)
        if rv is not None:
            rv._lut_dirty = True

    def add_rocks(self, count=1):
        count = max(1, int(count))
        if self.stage == "foundation":
            self.rocks_placed = min(self.rocks_needed, self.rocks_placed + count)
            if self.rocks_placed >= self.rocks_needed:
                self.stage = "building"
                self._mark_river_dirty()
            return True
        if self.stage == "building":
            self.rock_integrity = min(self.max_integrity, self.rock_integrity + config.BEAVER_DAM_ROCK_REPAIR * count)
            return True
        self.rock_integrity = min(self.max_integrity, self.rock_integrity + config.BEAVER_DAM_ROCK_REPAIR * count)
        self._sync_integrity()
        self._mark_river_dirty()
        return True

    def add_sticks(self, count=1):
        count = max(1, int(count))
        if self.stage == "foundation":
            return False
        if self.stage == "building":
            self.sticks_placed = min(self.sticks_needed, self.sticks_placed + count)
            if self.sticks_placed >= self.sticks_needed:
                self.stage = "complete"
                self.rock_integrity = self.max_integrity
                self.stick_integrity = self.max_integrity
                self.integrity = self.max_integrity
                self.food_stored = min(self.max_food, max(self.food_stored, 4))
                self._mark_river_dirty()
            return True
        self.stick_integrity = min(self.max_integrity, self.stick_integrity + config.BEAVER_DAM_STICK_REPAIR * count)
        self.food_stored = min(self.max_food, self.food_stored + count)
        self._sync_integrity()
        self._mark_river_dirty()
        return True

    def reinforce(self, sticks=1):
        return self.add_sticks(sticks)

    def needs_rocks(self):
        if self.stage == "foundation":
            return True
        if self.stage != "complete":
            return False
        return self.rock_integrity < self.max_integrity * config.BEAVER_DAM_ROUTINE_REPAIR_RATIO and self.rock_integrity <= self.stick_integrity

    def needs_sticks(self):
        if self.stage == "building":
            return True
        if self.stage != "complete":
            return False
        return self.stick_integrity < self.max_integrity * config.BEAVER_DAM_ROUTINE_REPAIR_RATIO

    def effective_strength(self):
        return float(max(0.0, min(1.0, self.water_level_progress)))

    def update(self, season, weather="clear", river_swell=0.0, snow_melting=False):
        if self.stage == "foundation":
            target_w = 0.0
        elif self.stage == "building":
            target_w = 0.15 * (self.sticks_placed / max(1, self.sticks_needed))
        else:
            target_w = min(1.0, max(0.0, self.integrity / max(1.0, self.max_integrity * 0.5)))

        prev_wl = self.water_level_progress
        if self.water_level_progress < target_w:
            self.water_level_progress = min(target_w, self.water_level_progress + config.BEAVER_DAM_WATER_FILL_RATE)
        elif self.water_level_progress > target_w:
            self.water_level_progress = max(target_w, self.water_level_progress - config.BEAVER_DAM_WATER_DRAIN_RATE)
        if self.water_level_progress != prev_wl:
            self._mark_river_dirty()

        if self.stage != "complete":
            return
        decay = (
            config.BEAVER_DAM_DECAY_PER_TICK
            * (0.55 if season == "winter" else 1.0)
            * (config.BEAVER_DAM_RAIN_DECAY_MULT if weather == "rain" else 1.0)
            * (config.BEAVER_DAM_SNOWMELT_DECAY_MULT if (season == "spring" and snow_melting) else 1.0)
            * (1.0 + float(river_swell) * 1.1)
        )
        self.stick_integrity = max(0.0, self.stick_integrity - decay)
        self.rock_integrity = max(0.0, self.rock_integrity - decay * 0.70)
        self._sync_integrity()
        if self.integrity <= 0.0:
            if self.rock_integrity <= 0.0:
                self.stage = "foundation"
                self.rocks_placed = max(0, self.rocks_needed // 2)
                self.sticks_placed = 0
            else:
                self.stage = "building"
                self.sticks_placed = max(0, self.sticks_needed // 2)

    def eat_stored(self):
        if self.food_stored > 0:
            self.food_stored -= 1
            return config.BEAVER_BARK_NUTRIENT
        return 0

    def apply_bedding(self, amount=0.35):
        self.chamber_insulation = min(1.0, self.chamber_insulation + float(amount))
        return True

    def is_weak(self):
        return self.stage == "complete" and self.integrity < self.max_integrity * config.BEAVER_DAM_EMERGENCY_RATIO

    def needs_maintenance(self):
        if self.stage in ("foundation", "building"):
            return True
        return self.integrity < self.max_integrity * config.BEAVER_DAM_ROUTINE_REPAIR_RATIO


class FoxBurrow:
    """Simpler fox den with 1 entrance and a diggable tunnel leading to 1 sleep or nursery chamber."""

    def __init__(self, x, y, owner_female=None):
        self.x = float(x)
        self.y = float(y)
        self.radius = config.FOX_BURROW_RADIUS
        self.owner_female = owner_female
        self.pups = []
        self.occupants = []
        self.food_stored = 0
        self.stored_items = []
        self.max_food = config.FOX_BURROW_MAX_FOOD
        self.max_integrity = config.BURROW_MAX_INTEGRITY
        self.integrity = self.max_integrity
        self.dead = False
        self._river = None
        self.visual_seed = random.randint(0, 100000)
        self.entrances = [BurrowEntrance(self.x, self.y, self.max_integrity, is_exit_hole=False)]
        self.dug_nodes = [(self.x, self.y)]
        self.dug_edges = []
        self.tunnel_segments = []
        self.rooms = []
        self.recent_cave_ins = []
        count = max(1, config.FOX_BURROW_MAX_FOOD)
        base_ang = random.uniform(0.15, tau * 0.45)
        self.food_offsets = [
            (
                int(round(cos(base_ang + i * (tau / count) + random.uniform(-0.15, 0.15)) * random.uniform(self.radius + 3, self.radius + 9))),
                int(round(sin(base_ang + i * (tau / count) + random.uniform(-0.15, 0.15)) * random.uniform(self.radius + 3, self.radius + 9))),
            )
            for i in range(config.FOX_BURROW_MAX_FOOD)
        ]

    def nearest_entrance(self, x, y, include_blocked=True, prefer_exit=False):
        return self.entrances[0] if self.entrances else None

    def entrance_at(self, x, y, margin=0.0):
        for e in self.entrances:
            lim = e.radius + margin
            if (e.x - x) ** 2 + (e.y - y) ** 2 <= lim * lim:
                return e
        return None

    def get_rooms(self, purpose=None):
        if purpose is None:
            return list(self.rooms)
        return [r for r in self.rooms if r.purpose == purpose]

    def room_at(self, x, y, margin=0.0):
        for r in self.rooms:
            if r.contains(x, y, margin=margin):
                return r
        return None

    def can_place_room(self, x, y, radius=None):
        rad = float(config.BURROW_ROOM_RADIUS if radius is None else radius)
        return _check_room_placement(
            float(x), float(y), rad, self.rooms, self.entrances, self.dug_nodes, self.dug_edges, config.FOX_BURROW_MAX_ROOMS
        )

    def add_room(self, x, y, purpose=None, radius=None, world=None, soil_type=None):
        rad = float(config.BURROW_ROOM_RADIUS if radius is None else radius)
        fx, fy = float(x), float(y)
        if not self.can_place_room(fx, fy, rad):
            return None
        st = soil_type if soil_type in ('sand', 'clay') else (world.get_soil_type(fx, fy) if world is not None else 'clay')
        room = BurrowRoom(fx, fy, purpose=purpose, radius=rad, soil_type=st)
        if self.dug_nodes:
            nx, ny = min(self.dug_nodes, key=lambda pt: (pt[0] - fx) ** 2 + (pt[1] - fy) ** 2)
            if 4.0 < (nx - fx) ** 2 + (ny - fy) ** 2 <= (rad + 22.0) ** 2:
                self.dug_edges.append((nx, ny, fx, fy))
        self.dug_nodes.append((fx, fy))
        self.rooms.append(room)
        return room

    def is_dug(self, x, y, margin=None):
        lim = 9.0 if margin is None else float(margin)
        lim_sq = lim * lim
        for e in self.entrances:
            if (e.x - x) ** 2 + (e.y - y) ** 2 <= max(lim, 12.0) ** 2:
                return True
        for r in self.rooms:
            if r.contains(x, y, margin=1.5):
                return True
        for nx, ny in self.dug_nodes:
            if (nx - x) ** 2 + (ny - y) ** 2 <= lim_sq:
                return True
        for x0, y0, x1, y1 in self.dug_edges:
            vx, vy = x1 - x0, y1 - y0
            len_sq = vx * vx + vy * vy
            if len_sq > 1e-6:
                t = max(0.0, min(1.0, ((x - x0) * vx + (y - y0) * vy) / len_sq))
                px, py = x0 + vx * t, y0 + vy * t
                if (px - x) ** 2 + (py - y) ** 2 <= lim_sq:
                    return True
        return False

    def has_underground_los(self, x0, y0, x1, y1):
        dist = hypot(x1 - x0, y1 - y0)
        if dist <= 18.0:
            return True
        steps = max(2, int(dist // 5.5) + 1)
        for i in range(1, steps):
            t = i / steps
            px = x0 + (x1 - x0) * t
            py = y0 + (y1 - y0) * t
            if not self.is_dug(px, py, margin=10.0):
                return False
        return True

    def record_dug_point(self, x, y):
        fx, fy = float(x), float(y)
        if not self.dug_nodes:
            self.dug_nodes.append((fx, fy))
            return True
        nearest_x, nearest_y = min(self.dug_nodes, key=lambda pt: (pt[0] - fx) ** 2 + (pt[1] - fy) ** 2)
        if hypot(nearest_x - fx, nearest_y - fy) >= config.BURROW_TUNNEL_NODE_SPACING and len(self.dug_nodes) < 40:
            self.dug_nodes.append((fx, fy))
            self.dug_edges.append((nearest_x, nearest_y, fx, fy))
            return True
        return False

    def build_simple_den(self, world, is_nursery=False):
        """Build a simple fox den: 1 short tunnel into 1 large sleep or nursery room."""
        if self.rooms:
            return
        for _ in range(10):
            ang = random.uniform(0.0, tau)
            dist = random.uniform(44.0, 62.0)
            rx = min(max(self.x + cos(ang) * dist, 45.0), config.SCREEN_WIDTH - 45.0)
            ry = min(max(self.y + sin(ang) * dist, 45.0), config.SCREEN_HEIGHT - 45.0)
            if world.in_water(rx, ry):
                continue
            mid_x = (self.x + rx) * 0.5
            mid_y = (self.y + ry) * 0.5
            self.dug_nodes.append((mid_x, mid_y))
            self.dug_edges.append((self.x, self.y, mid_x, mid_y))
            if self.add_room(rx, ry, purpose='nursery' if is_nursery else 'sleep', world=world) is not None:
                return
            self.dug_edges.pop()
            self.dug_nodes.pop()

    def repair(self, amount=None):
        gain = config.BURROW_REPAIR_PER_TICK if amount is None else float(amount)
        self.integrity = min(self.max_integrity, self.integrity + gain)
        if self.entrances:
            self.entrances[0].integrity = self.integrity
            self.entrances[0].clear_snow(config.BURROW_REDIG_PER_TICK)

    def update(self, world):
        if self.dead:
            return
        weather = getattr(world, 'weather', 'clear')
        season = getattr(world, 'season', 'spring')
        snow_depth = getattr(world, 'snow_depth', 0.0)
        snow_melting = (season == "spring" and weather != "snow" and snow_depth > 0.005)
        mult = 1.0
        if weather == "rain":
            mult *= config.BURROW_RAIN_DECAY_MULT * 0.85
        if snow_melting:
            mult *= config.BURROW_SNOWMELT_DECAY_MULT * 0.85
        decay = config.FOX_BURROW_DECAY_PER_TICK * mult
        if self.entrances and hasattr(world, 'get_soil_type'):
            self.entrances[0].soil_type = world.get_soil_type(self.x, self.y)
            soil_m = config.SOIL_RAIN_DECAY_MULT.get(self.entrances[0].soil_type, 1.0) if (weather == "rain" or snow_melting) else 1.0
            mud_g = max(0.25, 1.0 - 0.70 * getattr(self.entrances[0], 'mud_reinforcement', 0.0))
            decay *= soil_m * mud_g
        self.integrity = max(0.0, self.integrity - decay)
        if self.entrances:
            ent = self.entrances[0]
            ent.integrity = self.integrity
            if weather == "snow":
                ent.snow_covered = min(1.0, ent.snow_covered + config.BURROW_SNOW_PILE_RATE)
            elif season == "winter" and snow_depth > 0.45:
                ent.snow_covered = min(1.0, ent.snow_covered + config.BURROW_SNOW_PILE_RATE * 0.25)
            elif weather == "rain" or snow_melting or season != "winter":
                ent.snow_covered = max(0.0, ent.snow_covered - 0.004)
        self.recent_cave_ins.clear()
        kept_rooms = []
        for rm in self.rooms:
            if hasattr(rm, 'update_room') and rm.update_room(world, burrow_lowest_depth=-1):
                self.recent_cave_ins.append((rm.x, rm.y, rm.radius, rm.purpose))
            else:
                kept_rooms.append(rm)
        if len(kept_rooms) != len(self.rooms):
            self.rooms = kept_rooms
        if self.integrity <= 0.0:
            self.dead = True

    def store_food(self, amount=1, item_type='meat'):
        space = max(0, self.max_food - self.food_stored)
        added = min(max(1, int(amount)), space)
        for _ in range(added):
            self.stored_items.append(item_type)
        self.food_stored = min(self.max_food, self.food_stored + added)

    def eat_stored(self):
        if self.food_stored > 0:
            self.food_stored -= 1
            if self.stored_items:
                self.stored_items.pop(0)
            return config.FOX_PUP_MEAL_NUTRIENT
        return 0


def _decay_nest_or_drey_resources(obj, world, keep_min_sticks=0.0):
    """Shared over-time decay for Nest and SquirrelDrey across sticks, pebbles, mud, and grass."""
    antler_locked = getattr(obj, 'antler_lock_ticks', 0) > 0
    fur_locked = getattr(obj, 'fur_ticks', 0) > 0
    if antler_locked:
        obj.antler_lock_ticks -= 1
    if fur_locked:
        obj.fur_ticks -= 1
    if antler_locked:
        obj.integrity = 100.0 * min(1.0, obj.sticks_float / float(max(1, obj.sticks_needed)))
        return

    season_ticks = float(max(1, config.SEASON_LENGTH))
    weather = getattr(world, 'weather', 'clear')
    season = getattr(world, 'season', 'spring')
    is_rain = (weather == "rain")
    is_winter_cold = (season == "winter" or weather == "snow")

    p_ratio = min(1.0, max(0.0, obj.pebbles_float / float(config.NEST_DREY_MAX_PEBBLES)))
    mud_ratio = min(1.0, max(0.0, obj.mud_float / float(config.NEST_DREY_MAX_MUD)))
    stone_mult = 1.0 / (1.0 + config.NEST_DREY_PEBBLE_STABILITY_K * p_ratio)
    rain_mult = (1.0 + config.NEST_DREY_RAIN_EXTRA_DRAIN * (1.0 - mud_ratio)) if is_rain else 1.0

    # Baseline calibration: 0 pebbles in clear weather collapses in ~1 season; 10 pebbles lasts ~1 year (4 seasons)
    stick_decay = (float(obj.sticks_needed) / season_ticks) * stone_mult * rain_mult
    pebble_decay = (0.75 * float(config.NEST_DREY_MAX_PEBBLES) / season_ticks) * stone_mult * rain_mult
    mud_decay = (float(config.NEST_DREY_MAX_MUD) / (1.4 * season_ticks)) * stone_mult * (1.6 if is_rain else 1.0)
    grass_decay = (float(config.NEST_DREY_MAX_GRASS) / (1.5 * season_ticks)) * stone_mult * (1.35 if is_winter_cold else 1.0)

    obj.sticks_float = max(keep_min_sticks, obj.sticks_float - stick_decay)
    obj.pebbles_float = max(0.0, obj.pebbles_float - pebble_decay)
    if not fur_locked:
        obj.mud_float = max(0.0, obj.mud_float - mud_decay)
        obj.grass_float = max(0.0, obj.grass_float - grass_decay)
    obj.integrity = 100.0 * min(1.0, obj.sticks_float / float(max(1, obj.sticks_needed)))
    if obj.sticks_float <= 0.0:
        obj.dead = True


class SquirrelDrey:
    """Squirrel canopy stick-nest (drey) up to 15 sticks (enclosed) with pebble stability, mud rain-shielding, grass insulation, thorns & fur."""

    def __init__(self, tree, owner=None, is_fake=False, initial_sticks=0, tree_level=1):
        self.tree = tree
        self.x = float(tree.x)
        self.y = float(tree.y)
        self.tree_level = max(1, min(getattr(tree, 'levels', 1), int(tree_level)))
        self.owner = owner
        self.owner_id = id(owner) if owner is not None else None
        self.is_fake = bool(is_fake)
        self.sticks_needed = config.SQUIRREL_FAKE_DREY_STICKS_REQUIRED if self.is_fake else config.SQUIRREL_DREY_STICKS_REQUIRED
        self.max_sticks = self.sticks_needed if self.is_fake else config.SQUIRREL_DREY_MAX_STICKS
        self.sticks_float = float(max(0, min(self.max_sticks, initial_sticks)))
        self.is_complete = (self.sticks_float >= self.sticks_needed - 1e-6)
        self.pebbles_float = 0.0
        self.mud_float = 0.0
        self.grass_float = 0.0
        self.thorns = 0
        self.antler_lock_ticks = 0
        self.fur_ticks = 0
        self.max_integrity = 100.0
        self.integrity = 100.0 * min(1.0, max(0.2, self.sticks_float / float(max(1, self.sticks_needed))))
        self.occupants = []
        self.dead = False

    @property
    def sticks_placed(self):
        if self.sticks_float <= 0.0:
            return 0
        return min(self.max_sticks, max(1, int(round(self.sticks_float))))

    @sticks_placed.setter
    def sticks_placed(self, val):
        self.sticks_float = float(max(0.0, min(float(self.max_sticks), float(val))))
        if self.sticks_float >= self.sticks_needed - 1e-6:
            self.is_complete = True

    @property
    def pebbles(self):
        return min(config.NEST_DREY_MAX_PEBBLES, max(0, int(round(self.pebbles_float))))

    @pebbles.setter
    def pebbles(self, val):
        self.pebbles_float = float(max(0.0, min(float(config.NEST_DREY_MAX_PEBBLES), float(val))))

    @property
    def mud(self):
        return min(config.NEST_DREY_MAX_MUD, max(0, int(round(self.mud_float))))

    @mud.setter
    def mud(self, val):
        self.mud_float = float(max(0.0, min(float(config.NEST_DREY_MAX_MUD), float(val))))

    @property
    def grass(self):
        return min(config.NEST_DREY_MAX_GRASS, max(0, int(round(self.grass_float))))

    @grass.setter
    def grass(self, val):
        self.grass_float = float(max(0.0, min(float(config.NEST_DREY_MAX_GRASS), float(val))))

    @property
    def is_enclosed(self):
        return (not self.is_fake) and (self.sticks_float >= float(config.SQUIRREL_DREY_MAX_STICKS) - 0.5)

    @property
    def mud_lining(self):
        return min(1.0, max(0.0, self.mud_float / float(config.NEST_DREY_MAX_MUD)))

    @mud_lining.setter
    def mud_lining(self, val):
        self.mud_float = max(0.0, min(1.0, float(val))) * float(config.NEST_DREY_MAX_MUD)

    @property
    def leaf_seal(self):
        return min(1.0, max(0.0, self.grass_float / float(config.NEST_DREY_MAX_GRASS)))

    @leaf_seal.setter
    def leaf_seal(self, val):
        self.grass_float = max(0.0, min(1.0, float(val))) * float(config.NEST_DREY_MAX_GRASS)

    def is_owner(self, sq):
        if sq is None:
            return False
        if self.owner is sq:
            return True
        return self.owner_id is not None and self.owner_id == id(sq)

    def add_stick(self, count=1):
        gain = max(1.0, float(count))
        if self.sticks_float >= float(self.max_sticks) - 1e-4:
            return False
        self.sticks_float = min(float(self.max_sticks), self.sticks_float + gain)
        if self.sticks_float >= self.sticks_needed - 1e-6:
            self.is_complete = True
        self.integrity = 100.0 * min(1.0, self.sticks_float / float(max(1, self.sticks_needed)))
        return True

    def add_pebble(self, count=1):
        gain = max(1.0, float(count))
        if self.pebbles_float >= float(config.NEST_DREY_MAX_PEBBLES) - 1e-4:
            return False
        self.pebbles_float = min(float(config.NEST_DREY_MAX_PEBBLES), self.pebbles_float + gain)
        return True

    def add_mud(self, amount=1):
        amt = float(amount)
        gain = amt * float(config.NEST_DREY_MAX_MUD) if 0.0 < amt < 1.0 else max(1.0, amt)
        if self.mud_float >= float(config.NEST_DREY_MAX_MUD) - 1e-4:
            return False
        self.mud_float = min(float(config.NEST_DREY_MAX_MUD), self.mud_float + gain)
        return True

    def add_grass(self, amount=1):
        amt = float(amount)
        gain = amt * float(config.NEST_DREY_MAX_GRASS) if 0.0 < amt < 1.0 else max(1.0, amt)
        if self.grass_float >= float(config.NEST_DREY_MAX_GRASS) - 1e-4:
            return False
        self.grass_float = min(float(config.NEST_DREY_MAX_GRASS), self.grass_float + gain)
        return True

    def add_leaves(self, amount=1):
        return self.add_grass(amount)

    def add_thorn(self, count=1):
        if self.thorns >= config.NEST_DREY_MAX_THORNS:
            return False
        self.thorns = min(config.NEST_DREY_MAX_THORNS, self.thorns + max(1, int(count)))
        return True

    def add_fur(self, ticks=None):
        self.fur_ticks = int(config.SEASON_LENGTH if ticks is None else ticks)
        return True

    def apply_thorn_raid_penalty(self, raider):
        """Hurt and slow raiding predators/thieves if drey has bramble thorns."""
        if self.thorns <= 0 or raider is None or getattr(raider, 'dead', True):
            return False
        raider.health = max(4.0, raider.health - config.NEST_THORN_RAID_DAMAGE)
        raider.slow_timer = max(getattr(raider, 'slow_timer', 0), config.NEST_THORN_SLOW_TICKS)
        self.thorns = max(0, self.thorns - 1)
        if getattr(raider, 'is_player', False):
            raider._player_combat_toast = "Bramble thorns cut & slowed you!"
        return True

    def update(self, world):
        if self.dead or self.tree is None or getattr(self.tree, 'dead', True):
            self.dead = True
            return
        if not self.is_complete:
            return
        _decay_nest_or_drey_resources(self, world, keep_min_sticks=0.0)


class Carcass:
    def __init__(self, x, y, species):
        self.x = x
        self.y = y
        self.species = species
        if species == 'deer':
            self.nutrients, self.bone_nutrients, self.radius = 700, 220, 12
        elif species == 'rabbit':
            self.nutrients, self.bone_nutrients, self.radius = 280, 100, 6
        elif species == 'squirrel':
            self.nutrients, self.bone_nutrients, self.radius = 220, 90, 5
        elif species == 'beaver':
            self.nutrients, self.bone_nutrients, self.radius = 360, 130, 8
        elif species == 'fox':
            self.nutrients, self.bone_nutrients, self.radius = 220, 90, 6
        elif species == 'wolf':
            self.nutrients, self.bone_nutrients, self.radius = 150, 120, 8
        elif species == 'bear':
            self.nutrients, self.bone_nutrients, self.radius = 900, 300, 14
        else:
            self.nutrients, self.bone_nutrients, self.radius = 80, 60, 5
        self.max_nutrients = self.nutrients
        self.max_bone_nutrients = self.bone_nutrients
        self.is_bones = False
        self.dead = False

    def update(self):
        if not self.is_bones:
            self.nutrients -= 0.05 / config.TIME_SCALE
            if self.nutrients <= 0:
                self.nutrients = 0
                self.is_bones = True
        else:
            self.bone_nutrients -= 0.015 / config.TIME_SCALE
            if self.bone_nutrients <= 0:
                self.bone_nutrients = 0
                self.dead = True

    def eat(self, amount):
        if self.is_bones or self.nutrients <= 0:
            return 0
        eaten = min(amount, self.nutrients)
        self.nutrients -= eaten
        if self.nutrients <= 0:
            self.nutrients = 0
            self.is_bones = True
        return eaten

    def eat_scavenge(self, amount):
        if not self.is_bones and self.nutrients > 0:
            eaten = min(amount, self.nutrients)
            self.nutrients -= eaten
            if self.nutrients <= 0:
                self.nutrients = 0
                self.is_bones = True
            return eaten, False
        if self.is_bones and self.bone_nutrients > 0:
            eaten = min(amount, self.bone_nutrients)
            self.bone_nutrients -= eaten
            if self.bone_nutrients <= 0:
                self.bone_nutrients = 0
                self.dead = True
            return eaten * config.VULTURE_BONE_NUTRIENT_RATIO, True
        return 0.0, self.is_bones

class Nest:
    def __init__(self, tree, species=None, owner_female=None, owner_male=None, complete=True, tree_level=1, cliff_ledge=None):
        self.tree = tree
        self.cliff_ledge = cliff_ledge
        anchor = tree if tree is not None else cliff_ledge
        self.x = float(anchor.x) if anchor is not None else 0.0
        self.y = float(anchor.y) if anchor is not None else 0.0
        self.tree_level = max(1, min(getattr(tree, 'levels', 1) if tree is not None else 1, int(tree_level)))
        self.species = species
        self.owner_female = owner_female
        self.owner_male = owner_male
        self.occupants = []
        self.chicks = []
        self.eggs_laid_this_season = False
        if species == 'sparrow':
            self.sticks_needed = config.SPARROW_NEST_STICKS_REQUIRED
        elif species in ('hawk', 'vulture'):
            self.sticks_needed = config.RAPTOR_NEST_STICKS_REQUIRED
        else:
            self.sticks_needed = config.NEST_STICKS_REQUIRED
        self.max_sticks = self.sticks_needed
        self.sticks_float = float(self.sticks_needed) if complete else 1.0
        self._completed_once = bool(complete)
        self.pebbles_float = 0.0
        self.mud_float = 0.0
        self.grass_float = 0.0
        self.thorns = 0
        self.antler_lock_ticks = 0
        self.fur_ticks = 0
        self.max_integrity = config.NEST_MAX_INTEGRITY
        self.integrity = 100.0 * min(1.0, self.sticks_float / float(max(1, self.sticks_needed)))
        self.eggs_hatched = False
        self.dead = False

    @property
    def is_anchor_dead(self):
        if self.tree is not None:
            return bool(getattr(self.tree, 'dead', True))
        if self.cliff_ledge is not None:
            return bool(getattr(self.cliff_ledge, 'dead', True))
        return True

    @property
    def is_complete(self):
        return self._completed_once or (self.sticks_float >= float(self.sticks_needed) - 1e-6)

    @property
    def sticks_placed(self):
        if self.sticks_float <= 0.0:
            return 0
        return min(self.max_sticks, max(1, int(round(self.sticks_float))))

    @sticks_placed.setter
    def sticks_placed(self, val):
        self.sticks_float = float(max(0.0, min(float(self.max_sticks), float(val))))
        if self.sticks_float >= float(self.sticks_needed) - 1e-6:
            self._completed_once = True

    @property
    def pebbles(self):
        return min(config.NEST_DREY_MAX_PEBBLES, max(0, int(round(self.pebbles_float))))

    @pebbles.setter
    def pebbles(self, val):
        self.pebbles_float = float(max(0.0, min(float(config.NEST_DREY_MAX_PEBBLES), float(val))))

    @property
    def mud(self):
        return min(config.NEST_DREY_MAX_MUD, max(0, int(round(self.mud_float))))

    @mud.setter
    def mud(self, val):
        self.mud_float = float(max(0.0, min(float(config.NEST_DREY_MAX_MUD), float(val))))

    @property
    def grass(self):
        return min(config.NEST_DREY_MAX_GRASS, max(0, int(round(self.grass_float))))

    @grass.setter
    def grass(self, val):
        self.grass_float = float(max(0.0, min(float(config.NEST_DREY_MAX_GRASS), float(val))))

    @property
    def mud_lining(self):
        return min(1.0, max(0.0, self.mud_float / float(config.NEST_DREY_MAX_MUD)))

    @property
    def grass_insulation(self):
        return min(1.0, max(0.0, self.grass_float / float(config.NEST_DREY_MAX_GRASS)))

    def add_stick(self, count=1):
        gain = max(1.0, float(count))
        if self.sticks_float >= float(self.max_sticks) - 1e-4:
            return False
        self.sticks_float = min(float(self.max_sticks), self.sticks_float + gain)
        if self.sticks_float >= float(self.sticks_needed) - 1e-6:
            self._completed_once = True
        self.integrity = 100.0 * min(1.0, self.sticks_float / float(max(1, self.sticks_needed)))
        return True

    def add_pebble(self, count=1):
        gain = max(1.0, float(count))
        if self.pebbles_float >= float(config.NEST_DREY_MAX_PEBBLES) - 1e-4:
            return False
        self.pebbles_float = min(float(config.NEST_DREY_MAX_PEBBLES), self.pebbles_float + gain)
        return True

    def add_mud(self, amount=1):
        amt = float(amount)
        gain = amt * float(config.NEST_DREY_MAX_MUD) if 0.0 < amt < 1.0 else max(1.0, amt)
        if self.mud_float >= float(config.NEST_DREY_MAX_MUD) - 1e-4:
            return False
        self.mud_float = min(float(config.NEST_DREY_MAX_MUD), self.mud_float + gain)
        return True

    def add_grass(self, amount=1):
        amt = float(amount)
        gain = amt * float(config.NEST_DREY_MAX_GRASS) if 0.0 < amt < 1.0 else max(1.0, amt)
        if self.grass_float >= float(config.NEST_DREY_MAX_GRASS) - 1e-4:
            return False
        self.grass_float = min(float(config.NEST_DREY_MAX_GRASS), self.grass_float + gain)
        return True

    def add_thorn(self, count=1):
        if self.thorns >= config.NEST_DREY_MAX_THORNS:
            return False
        self.thorns = min(config.NEST_DREY_MAX_THORNS, self.thorns + max(1, int(count)))
        return True

    def add_antler(self, ticks=None):
        """Raptor antler reinforcement: stops ALL nest resource decay for an entire season."""
        self.antler_lock_ticks = int(config.SEASON_LENGTH if ticks is None else ticks)
        return True

    def add_fur(self, ticks=None):
        """Luxury fur lining: perfect heating & stops mud/grass loss for an entire season."""
        self.fur_ticks = int(config.SEASON_LENGTH if ticks is None else ticks)
        return True

    def apply_thorn_raid_penalty(self, raider):
        """Hurt and slow raiding predators/thieves if nest has bramble thorns."""
        if self.thorns <= 0 or raider is None or getattr(raider, 'dead', True):
            return False
        raider.health = max(4.0, raider.health - config.NEST_THORN_RAID_DAMAGE)
        raider.slow_timer = max(getattr(raider, 'slow_timer', 0), config.NEST_THORN_SLOW_TICKS)
        self.thorns = max(0, self.thorns - 1)
        if getattr(raider, 'is_player', False):
            raider._player_combat_toast = "Bramble thorns cut & slowed you!"
        return True

    def update(self, world, active_brood_nests=None):
        if self.dead or self.is_anchor_dead:
            self.dead = True
            return
        if not self.is_complete:
            return
        if active_brood_nests is not None:
            has_brood = (self in active_brood_nests) or any(
                not getattr(c, 'dead', True) and getattr(c, 'is_nestling', False)
                for c in self.chicks
            )
        else:
            has_brood = any(
                not getattr(c, 'dead', True) and getattr(c, 'is_nestling', False)
                for c in self.chicks
            ) or any(
                not getattr(e, 'dead', True) and getattr(e, 'nest', None) is self
                for e in getattr(world, 'eggs', ())
            )
        _decay_nest_or_drey_resources(self, world, keep_min_sticks=(0.25 if has_brood else 0.0))

class Egg:
    def __init__(self, x, y, species, parents, nest=None, hatch_timer=None, home_den=None):
        self.x = x
        self.y = y
        self.species = species
        self.parents = parents
        self.nest = nest
        self.home_den = home_den
        self.hatch_timer = config.SEASON_LENGTH if hatch_timer is None else hatch_timer
        self.dead = False

    def update(self):
        self.hatch_timer -= 1
        if self.hatch_timer <= 0:
            self.dead = True

class RiverRock:
    """Submerged boulder in river rapids creating a small calm leeward eddy where fish recover stamina."""
    def __init__(self, x, y, radius=6.0):
        self.x = float(x)
        self.y = float(y)
        self.radius = float(radius)

    def eddy_contains(self, px, py):
        return (
            (self.x + 1.0) <= px <= (self.x + self.radius + 10.5)
            and abs(py - self.y) <= (self.radius + 3.2)
        )


class SeagrassPatch:
    """Aquatic seagrass cluster grazed by migrating fish in lakes, deep pools, and calm river stretches."""
    def __init__(self, x, y, radius=13.0, max_food=None):
        self.x = float(x)
        self.y = float(y)
        self.radius = float(radius)
        self.max_food = int(max_food if max_food is not None else config.FISH_SEAGRASS_MAX_FOOD)
        self.food_count = self.max_food
        self.regrow_timer = 0
        self.dead = False
        self.blades = [
            (
                random.uniform(-self.radius * 0.72, self.radius * 0.72),
                random.uniform(-self.radius * 0.55, self.radius * 0.55),
                random.uniform(6.5, 11.5),
                random.uniform(0.0, tau),
            )
            for _ in range(7)
        ]

    def eat(self):
        if self.food_count > 0:
            self.food_count -= 1
            return config.FISH_SEAGRASS_NUTRIENT
        return 0.0

    def update(self, season):
        if self.food_count >= self.max_food or season == "winter":
            return
        rate = 1.25 if season in ("spring", "summer") else 0.72
        self.regrow_timer += rate
        if self.regrow_timer >= config.FISH_SEAGRASS_REGROW_TICKS:
            self.regrow_timer = 0.0
            self.food_count = min(self.max_food, self.food_count + 1)


class River:
    def __init__(self, y, h):
        self.x = 0
        self.y = y
        self.w = config.SCREEN_WIDTH
        self.h = h
        self.center_y = y + h / 2.0
        self.dams = []
        self._swell = 0.0
        self._lut_step = 8
        self._lut_key = None
        self._lut_version = 0
        self._lut_dirty = True
        self._bounds_lut = []
        self._clear_lake_spans = ()
        self._rapid_spans = ()
        self._dam_open_spans = ()
        self._dam_wall_spans = ()
        self._winter_open_pts = None
        self._min_y = float(y)
        self._max_y = float(y + h)
        self.has_end_lakes = (config.WORLD_MODE == "large")
        self.left_pond_end_x = float(config.FISH_LEFT_POND_LEN) if self.has_end_lakes else 0.0
        self.right_lake_start_x = float(self.w - config.FISH_RIGHT_LAKE_LEN) if self.has_end_lakes else float(self.w)
        self.max_half_height = max(
            self.h * 0.5,
            config.RIVER_UPSTREAM_HEIGHT * 0.65,
            (config.FISH_RIGHT_LAKE_HEIGHT * 0.56 if self.has_end_lakes else 0.0),
        )
        self.river_rocks = []
        self._dam_rock_ids = set()

        self.rapid_zones = []

        # Localized winter river ice patches + full frozen left spawning pond on large map
        ice_count = 3 if self.w > 2000 else 2
        ice_half = 115.0 if self.w > 2000 else 105.0
        self.ice_zones = []
        if self.has_end_lakes:
            self.ice_zones.append((0.0, self.left_pond_end_x))
        for idx in range(ice_count):
            if self.has_end_lakes:
                span_l = self.left_pond_end_x + 110.0
                span_r = self.right_lake_start_x - 110.0
                cx = span_l + (span_r - span_l) * ((idx + 0.5) / ice_count)
                x0 = max(span_l, cx - ice_half)
                x1 = min(span_r, cx + ice_half)
            else:
                cx = self.w * ((idx + 0.5) / ice_count)
                x0 = max(25.0, cx - ice_half)
                x1 = min(self.w - 25.0, cx + ice_half)
            if x1 - x0 >= 40.0:
                self.ice_zones.append((x0, x1))
        self._rebuild_bounds_lut()

    @property
    def swell(self):
        return self._swell

    @swell.setter
    def swell(self, val):
        if val != self._swell:
            self._swell = val
            self._lut_dirty = True

    def _scatter_rocks_in_span(self, x0, x1, count=4):
        if x1 <= x0 + 20.0:
            return
        lane_offsets = (-16.0, 12.0, -8.0, 16.0)
        for i in range(count):
            frac = (i + 0.5) / max(1, count)
            rx = x0 + (x1 - x0) * frac + random.uniform(-10.0, 10.0)
            ry = self.center_y + lane_offsets[i % len(lane_offsets)] + random.uniform(-4.0, 4.0)
            rad = random.uniform(5.2, 7.0)
            self.river_rocks.append(RiverRock(rx, ry, radius=rad))

    def ensure_rocks_for_dam(self, dam):
        """Place resting boulders inside a completed beaver dam's downstream rapids on large map."""
        if not self.has_end_lakes or dam is None or getattr(dam, 'dead', False) or getattr(dam, 'stage', '') != 'complete':
            return
        did = id(dam)
        if did in self._dam_rock_ids:
            return
        self._dam_rock_ids.add(did)
        span0 = dam.x + 30.0
        span1 = min(self.right_lake_start_x - 36.0, dam.x + config.BEAVER_DAM_DOWNSTREAM_RAPID_LEN - 18.0)
        self._scatter_rocks_in_span(span0, span1, count=4)

    def is_in_left_pond(self, x):
        return bool(self.has_end_lakes and x <= self.left_pond_end_x)

    def is_in_right_lake(self, x):
        return bool(self.has_end_lakes and x >= self.right_lake_start_x)

    def is_behind_rock(self, x, y):
        for r in self.river_rocks:
            if r.eddy_contains(x, y):
                return r
        return None

    def nearest_rock_in_rapid(self, x, y, max_dist=190.0):
        best = None
        best_score = 1e18
        m2 = max_dist * max_dist
        for r in self.river_rocks:
            dx = r.x - x
            dy = r.y - y
            d2 = dx * dx + dy * dy
            if d2 <= m2:
                # Prefer rocks near current rapid span or slightly ahead upstream
                score = d2 * (0.75 if r.x <= x + 35.0 else 1.15)
                if score < best_score:
                    best_score = score
                    best = r
        return best

    @property
    def dam(self):
        return self.dams[0] if self.dams else None

    @dam.setter
    def dam(self, value):
        if value is None:
            self.dams = []
        elif value not in self.dams:
            value._river = self
            self.dams = [value]
        self._lut_dirty = True

    def sync_lut(self, force=False):
        if force:
            self._lut_dirty = True
        if self._lut_dirty or not self._bounds_lut:
            self._rebuild_bounds_lut()

    def is_clear_lake_after_dam(self, x):
        if self._lut_dirty:
            self._rebuild_bounds_lut()
        if not self._clear_lake_spans:
            return False
        if self.has_end_lakes and (x <= self.left_pond_end_x or x >= self.right_lake_start_x):
            return False
        for x0, x1 in self._clear_lake_spans:
            if x0 <= x <= x1:
                return True
        return False

    def is_rapid(self, x):
        if self._lut_dirty:
            self._rebuild_bounds_lut()
        if not self._rapid_spans:
            return False
        if self.has_end_lakes and (x <= self.left_pond_end_x or x >= self.right_lake_start_x):
            return False
        for x0, x1 in self._clear_lake_spans:
            if x0 <= x <= x1:
                return False
        for x0, x1 in self._rapid_spans:
            if x0 < x <= x1:
                return True
        return False

    def water_depth_type(self, x):
        if self.is_rapid(x):
            return 'rapid'
        if self.is_in_left_pond(x) or self.is_in_right_lake(x) or self.is_clear_lake_after_dam(x):
            return 'deep'
        if self.height_at(x) >= self.h * 1.15:
            return 'deep'
        return 'normal'

    def stream_current_at(self, x, y):
        """Return rightward downstream current push on any map (0 in end-lakes, dam walls, or behind rocks)."""
        if self.has_end_lakes and (x <= self.left_pond_end_x or x >= self.right_lake_start_x):
            return 0.0
        if self.is_behind_rock(x, y) is not None:
            return 0.0
        for x0, x1 in self._dam_wall_spans:
            if x0 < x < x1:
                return 0.0
        if self.is_rapid(x):
            return config.FISH_RAPID_CURRENT_PUSH * 1.15
        if self.is_clear_lake_after_dam(x):
            return config.FISH_NORMAL_CURRENT_PUSH * 0.28
        if self.water_depth_type(x) == 'deep':
            return config.FISH_NORMAL_CURRENT_PUSH * 0.45
        return config.FISH_NORMAL_CURRENT_PUSH

    def _ensure_winter_open_pts(self):
        if self._winter_open_pts is not None:
            return self._winter_open_pts
        cand_xs = []
        for x0, x1 in self._dam_open_spans:
            mid = (x0 + x1) * 0.5
            for off in (-24.0, 24.0):
                dx = min(max(mid + off, 30.0), float(self.w) - 30.0)
                if not self.is_frozen_at(dx, "winter"):
                    cand_xs.append(dx)
        ice_spans = sorted((max(30.0, float(x0)), min(float(self.w) - 30.0, float(x1))) for x0, x1 in self.ice_zones if x1 > 30.0 and x0 < self.w - 30.0)
        cursor = 30.0
        for ix0, ix1 in ice_spans:
            if ix0 > cursor + 8.0:
                cand_xs.append(cursor + 6.0)
                cand_xs.append((cursor + ix0) * 0.5)
                cand_xs.append(ix0 - 6.0)
            cursor = max(cursor, ix1)
        if float(self.w) - 30.0 > cursor + 8.0:
            cand_xs.append(cursor + 6.0)
            cand_xs.append((cursor + float(self.w) - 30.0) * 0.5)
            cand_xs.append(float(self.w) - 36.0)
        if self.has_end_lakes:
            cand_xs.append(min(float(self.w) - 30.0, self.right_lake_start_x + 30.0))
        pts = []
        for rx in cand_xs:
            if self.is_frozen_at(rx, "winter"):
                continue
            rt, rb = self.bounds_at(rx)
            rmid = (rt + rb) * 0.5
            pts.append((rx, max(20.0, min(rt + 6.0, rmid))))
            pts.append((rx, min(float(config.SCREEN_HEIGHT) - 20.0, max(rb - 6.0, rmid))))
        self._winter_open_pts = tuple(pts)
        return self._winter_open_pts

    def nearest_unfrozen_bank_point(self, x, y, season="spring"):
        """Return the closest unfrozen river bank drinking point to (x, y)."""
        cx = min(max(float(x), 30.0), float(self.w) - 30.0)
        ry_top, ry_bot = self.bounds_at(cx)
        mid_y = (ry_top + ry_bot) * 0.5
        if season != "winter" or not self.is_frozen_at(cx, season):
            if y <= mid_y:
                return (cx, max(20.0, min(ry_top + 6.0, mid_y)))
            return (cx, min(float(config.SCREEN_HEIGHT) - 20.0, max(ry_bot - 6.0, mid_y)))

        pts = self._ensure_winter_open_pts()
        if pts:
            best_pt = None
            best_d2 = float('inf')
            for rx, by in pts:
                d2 = (rx - x) * (rx - x) + (by - y) * (by - y)
                if d2 < best_d2:
                    best_d2 = d2
                    best_pt = (rx, by)
            if best_pt is not None:
                return best_pt
        return (cx, max(20.0, min(ry_top + 6.0, mid_y)) if y <= mid_y else min(float(config.SCREEN_HEIGHT) - 20.0, max(ry_bot - 6.0, mid_y)))

    def current_push_at(self, x, y):
        """Return rightward downstream current push at (x, y) on large map; 0 on base map for classic fish."""
        if not self.has_end_lakes:
            return 0.0
        return self.stream_current_at(x, y)

    def is_frozen_at(self, x, season):
        if season != "winter":
            return False
        if self._lut_dirty:
            self._rebuild_bounds_lut()
        if self.has_end_lakes:
            if x <= self.left_pond_end_x:
                return True
            if x >= self.right_lake_start_x:
                return False
        if self.is_rapid(x):
            return False
        for x0, x1 in self._dam_open_spans:
            if x0 < x < x1:
                return False
        for x0, x1 in self.ice_zones:
            if x0 <= x <= x1:
                return True
        return False

    def _rebuild_bounds_lut(self):
        self._lut_dirty = False
        swell = max(0.0, self._swell)
        l_up = max(60.0, float(getattr(config, 'BEAVER_DAM_UPSTREAM_LAKE_LEN', 265.0)))
        l_dn = max(50.0, float(getattr(config, 'BEAVER_DAM_DOWNSTREAM_RAPID_LEN', 185.0)))
        active_dams = []
        clear_spans = []
        rapid_spans = []
        open_spans = []
        wall_spans = []
        sig_list = []
        w_lim = float(self.w)
        for d in self.dams:
            d._river = self
            if getattr(d, 'dead', False):
                continue
            wall_spans.append((d.x - 28.0, d.x + 28.0))
            eff = d.effective_strength()
            if eff > 0.001:
                sig_list.append((int(round(d.x)), round(eff, 3)))
                if eff > 0.01:
                    active_dams.append((d.x, eff))
                if eff > 0.05:
                    open_spans.append((d.x - 68.0, d.x + 68.0))
                if eff > 0.25:
                    clear_spans.append((max(0.0, d.x - l_up), d.x))
                    rapid_spans.append((d.x, min(w_lim, d.x + l_dn)))
        self._clear_lake_spans = tuple(clear_spans)
        self._rapid_spans = tuple(rapid_spans)
        self._dam_open_spans = tuple(open_spans)
        self._dam_wall_spans = tuple(wall_spans)
        self._winter_open_pts = None

        key = (round(swell, 3), tuple(sig_list), self.h, self.center_y, self.w, self.has_end_lakes)
        if key == self._lut_key and self._bounds_lut:
            return
        self._lut_key = key
        self._lut_version += 1
        flood_mult = 1.0 + swell * config.RIVER_FLOOD_MAX_EXTRA
        step = self._lut_step
        n_pts = int(self.w // step) + 2
        lut = []
        max_h_cap = max(self.h * 2.4, config.FISH_RIGHT_LAKE_HEIGHT * 1.15 if self.has_end_lakes else self.h * 2.4)
        min_y = 1e9
        max_y = -1e9
        for i in range(n_pts):
            sx = min(float(self.w), i * step)
            h_delta = 0.0
            if self.has_end_lakes:
                if sx <= self.left_pond_end_x:
                    u = sx / max(1.0, self.left_pond_end_x)
                    pond_prof = max(0.0, sin(pi * (0.12 + 0.88 * u))) ** 0.7
                    h_delta += (config.FISH_LEFT_POND_HEIGHT - self.h) * pond_prof
                elif sx >= self.right_lake_start_x:
                    v = (sx - self.right_lake_start_x) / max(1.0, self.w - self.right_lake_start_x)
                    lake_prof = 0.5 * (1.0 - cos(pi * v))
                    h_delta += (config.FISH_RIGHT_LAKE_HEIGHT - self.h) * lake_prof
            for dx_dam, strength in active_dams:
                dx = sx - dx_dam
                if -l_up <= dx <= 0.0:
                    u = (-dx) / l_up
                    profile = 0.5 * (1.0 + cos(pi * u))
                    h_delta += (config.RIVER_UPSTREAM_HEIGHT - self.h) * strength * profile
                elif 0.0 < dx <= l_dn:
                    v = dx / l_dn
                    profile = 0.5 * (1.0 + cos(pi * v))
                    h_delta += (config.RIVER_DOWNSTREAM_HEIGHT - self.h) * strength * profile
            eff_h = max(34.0, min(max_h_cap, (self.h + h_delta) * flood_mult))
            top = max(8.0, self.center_y - eff_h * 0.5)
            bot = min(float(config.SCREEN_HEIGHT - 8.0), self.center_y + eff_h * 0.5)
            if top < min_y:
                min_y = top
            if bot > max_y:
                max_y = bot
            lut.append((top, bot))
        self._bounds_lut = lut
        self._min_y = min_y - 1.0
        self._max_y = max_y + 1.0
        self._inv_lut_step = 1.0 / self._lut_step
        self._lut_last = len(lut) - 1
        self._wf = float(self.w)

    def bounds_at(self, x):
        if self._lut_dirty or not self._bounds_lut:
            self._rebuild_bounds_lut()
        lut = self._bounds_lut
        if not lut:
            return (self.y, self.y + self.h)
        if x <= 0.0:
            return lut[0]
        if x >= self._wf:
            return lut[-1]
        pos = x * self._inv_lut_step
        idx = int(pos)
        if idx >= self._lut_last:
            return lut[-1]
        frac = pos - idx
        t0, b0 = lut[idx]
        t1, b1 = lut[idx + 1]
        return (t0 + (t1 - t0) * frac, b0 + (b1 - b0) * frac)

    def height_at(self, x):
        top, bot = self.bounds_at(x)
        return bot - top


class Cave:
    """Natural hillside cave chamber excavated inside elevated slopes; shelters animals & hibernating bears."""

    def __init__(self, x, y, entrance_x, entrance_y, elevation=1, slope_dir=(0.0, 1.0)):
        self.x = float(x)
        self.y = float(y)
        self.entrance_x = float(entrance_x)
        self.entrance_y = float(entrance_y)
        self.elevation = int(elevation)
        self.slope_dir = slope_dir
        self.radius = float(config.CAVE_CHAMBER_RADIUS)
        self.entrance_radius = float(config.CAVE_ENTRANCE_RADIUS)
        self.occupants = []
        self.dead = False
        self.visual_seed = random.randint(0, 100000)

    def contains(self, px, py, margin=0.0):
        lim = self.radius + margin
        return (self.x - px) ** 2 + (self.y - py) ** 2 <= lim * lim

    def entrance_at(self, px, py, margin=0.0):
        lim = self.entrance_radius + margin
        return (self.entrance_x - px) ** 2 + (self.entrance_y - py) ** 2 <= lim * lim

    def add_occupant(self, animal):
        if animal not in self.occupants:
            self.occupants.append(animal)

    def remove_occupant(self, animal):
        if animal in self.occupants:
            self.occupants.remove(animal)


class Waterfall:
    """Waterfall segment formed where a mountain stream plunges down a cliff drop of >= 2 elevation tiers."""

    def __init__(self, x, y, top_elev, bot_elev, dx=0.0, dy=1.0):
        self.x = float(x)
        self.y = float(y)
        self.top_elev = int(top_elev)
        self.bot_elev = int(bot_elev)
        self.dx = float(dx)
        self.dy = float(dy)
        self.width = 14.0
        self.dead = False


class MountainStream:
    """Narrow high-ground stream flowing downhill from a mountain pool toward low ground / river."""

    def __init__(self, points, width=11.0, waterfalls=None):
        self.points = list(points)  # [(x, y, elev), ...]
        self.width = float(width)
        self.waterfalls = list(waterfalls) if waterfalls else []
        self.dead = False

    def nearest_point(self, px, py):
        if not self.points:
            return None
        best = min(self.points, key=lambda pt: (pt[0] - px) ** 2 + (pt[1] - py) ** 2)
        return (best[0], best[1])

    def contains(self, px, py, margin=0.0):
        lim_sq = (self.width * 0.5 + margin) ** 2
        return any((pt[0] - px) ** 2 + (pt[1] - py) ** 2 <= lim_sq for pt in self.points)


class World:
    BIOME_TYPES = (
        "oak_forest", "pine_forest", "mixed_forest", "grassland", "swamp",
        "hilly_forest", "hilly_grassland", "mountain", "mountain_forest",
    )

    def __init__(self):
        self.year = 1
        self.season = "spring"
        self.season_tick = 0
        self.initial_season = True
        self.trees = []
        self.bushes = []
        self.grass_patches = []
        self.water_holes = []
        self.mountain_pools = []
        self._water_hole_boxes = None
        self._landmark_cells = {}
        self._landmark_cell_sig = -1
        self.burrows = []
        self.snake_dens = []
        self.fox_burrows = []
        self.carcasses = []
        self.nests = []
        self.squirrel_dreys = []
        self.eggs = []
        self.seagrass_patches = []
        self._dam_seagrass_ids = set()
        self.river = River(config.SCREEN_HEIGHT // 2 - config.RIVER_HEIGHT // 2, config.RIVER_HEIGHT)
        self.beaver_dams = []
        self.river.dams = self.beaver_dams

        self.total_tick = 0
        self.sim_speed_scale = 1.0
        self.grass_pop_tick = -1
        self.fallen_logs = []
        self.boulders = []
        self.salt_licks = []
        self.cliff_ledges = []
        self.bramble_thickets = []
        self.mega_trees = []
        self.beehives = []
        self.honey_scraps = []
        self.shed_antlers = []
        self.shed_furs = []
        self.territory_marks = []
        self.landmark_hash = SpatialHash(cell_size=180)
        self._landmark_hash_dirty = False
        self.snow_cell_overrides = {}
        self.snow_trail_segments = deque(maxlen=420)
        self.forest_clearings = []
        self.tracks = deque(maxlen=config.MAX_TRACKS)
        self.track_hash = SpatialHash(cell_size=120)
        self.sound_events = []
        self.weather = "clear"
        self.weather_timer = 0
        self.weather_cooldown = int(0.65 * config.FULL_DAY_LENGTH)
        self.mud_timer = 0
        self.snow_depth = 0.0
        self.river_swell = 0.0

        self.seeds = []
        self.plant_hash = SpatialHash(cell_size=80)
        self.plant_hash_300 = SpatialHash(cell_size=300)
        self._plant_hash_signature = None
        self.predators_for_prey = []
        self.wolf_and_bear = []
        self.fish_threats = []
        self.fish_list = []
        self.snakes_list = []
        self.max_fat_cat = None
        self.world_mode = config.WORLD_MODE
        self.biomes_enabled = (config.WORLD_MODE == "large")
        self.biome_cell_size = 50
        self.biome_cols = 0
        self.biome_rows = 0
        self.biome_grid = None
        self.biome_seeds = []
        self.biome_warp_phases = (0.0, 0.0, 0.0, 0.0)
        self.tall_trees = []
        self.caves = []
        self.mountain_streams = []
        self.waterfalls = []
        self.elev_cell_size = int(getattr(config, 'ELEVATION_GRID_CELL_SIZE', 50))
        self.elev_cols = 0
        self.elev_rows = 0
        self.terrain_height = []
        self._elevation_contours = {}
        self._elevation_chunk_cache = {}
        self._elevation_dirty_chunks = set()
        self._elev_chunk_size = 512
        self._elev_seed = random.randint(1, 999999)
        if self.biomes_enabled:
            self._init_biomes()

        self._init_elevation_grid()
        self._init_water_holes(config.WATER_HOLE_COUNT, config.SWAMP_WATER_HOLE_COUNT)
        self._init_mountain_streams(int(getattr(config, 'INITIAL_MOUNTAIN_STREAMS', 1)))
        self._init_plants(config.INITIAL_TREES, config.INITIAL_BUSHES)
        self._init_snake_dens(config.SNAKE_DEN_COUNT)
        self._init_fallen_logs(config.INITIAL_FALLEN_LOGS)
        self._init_boulders(config.INITIAL_BOULDERS)
        self._init_high_value_areas()
        self._init_caves(int(getattr(config, 'INITIAL_CAVES', 2)))
        if self.world_mode == "large":
            self._init_seagrass()
        self.rebuild_plant_hash_if_needed()

    def _init_seagrass(self):
        """Scatter edible seagrass beds across the right ocean/lake, left pond, and calm river stretches."""
        self.seagrass_patches.clear()
        rv = self.river
        def _add_at(sx):
            ty, by = rv.bounds_at(sx)
            pad = min(18.0, max(6.0, (by - ty) * 0.18))
            if by - pad <= ty + pad:
                sy = rv.center_y
            else:
                sy = random.uniform(ty + pad, by - pad)
            self.seagrass_patches.append(SeagrassPatch(sx, sy))

        # Right ocean/lake & lower river (summer fish home)
        for _ in range(26):
            _add_at(random.uniform(max(40.0, rv.right_lake_start_x - 220.0), config.SCREEN_WIDTH - 26.0))
        # Left spawning pond
        for _ in range(14):
            _add_at(random.uniform(28.0, max(60.0, rv.left_pond_end_x - 24.0)))
        # Calm mid-river resting pools (skip rapids)
        placed = 0
        for _ in range(90):
            if placed >= 26:
                break
            sx = random.uniform(rv.left_pond_end_x + 40.0, rv.right_lake_start_x - 240.0)
            if not rv.is_rapid(sx):
                _add_at(sx)
                placed += 1

    def nearest_seagrass(self, x, y, max_dist=260.0):
        best = None
        best_d2 = max_dist * max_dist
        for sg in self.seagrass_patches:
            if not sg.dead and sg.food_count > 0:
                d2 = (sg.x - x) ** 2 + (sg.y - y) ** 2
                if d2 <= best_d2:
                    best_d2 = d2
                    best = sg
        return best

    @property
    def beaver_dam(self):
        return self.beaver_dams[0] if self.beaver_dams else None

    @beaver_dam.setter
    def beaver_dam(self, value):
        if value is None:
            self.beaver_dams.clear()
        elif value not in self.beaver_dams:
            self.beaver_dams.append(value)
        self.river.dams = self.beaver_dams

    def add_beaver_dam(self, dam):
        if dam is not None and dam not in self.beaver_dams:
            dam._river = self.river
            self.beaver_dams.append(dam)
            self.river.dams = self.beaver_dams
            self.river.sync_lut(force=True)
        return dam

    def is_valid_dam_x(self, x):
        margin = (self.river.left_pond_end_x + 150.0) if getattr(self.river, 'has_end_lakes', False) else 140.0
        right_lim = (self.river.right_lake_start_x - 180.0) if getattr(self.river, 'has_end_lakes', False) else (config.SCREEN_WIDTH - 140.0)
        if x < margin or x > right_lim:
            return False
        min_sp = float(getattr(config, 'BEAVER_DAM_MIN_SPACING', 480.0))
        if getattr(self.river, 'has_end_lakes', False):
            min_sp = max(
                min_sp,
                float(getattr(config, 'BEAVER_DAM_UPSTREAM_LAKE_LEN', 265.0))
                + float(getattr(config, 'BEAVER_DAM_DOWNSTREAM_RAPID_LEN', 185.0))
                + 25.0,
            )
        for d in self.beaver_dams:
            if not getattr(d, 'dead', False) and abs(d.x - x) < min_sp:
                return False
        return True

    def find_valid_dam_x(self, preferred_x=None):
        left_lim = (self.river.left_pond_end_x + 150.0) if getattr(self.river, 'has_end_lakes', False) else 160.0
        right_lim = (self.river.right_lake_start_x - 180.0) if getattr(self.river, 'has_end_lakes', False) else (config.SCREEN_WIDTH - 160.0)
        if right_lim <= left_lim:
            return None
        if preferred_x is not None:
            cx = min(max(float(preferred_x), left_lim), right_lim)
            if self.is_valid_dam_x(cx):
                return cx
            for step in range(40, int(config.SCREEN_WIDTH), 45):
                for sgn in (-1.0, 1.0):
                    cand = cx + sgn * step
                    if self.is_valid_dam_x(cand):
                        return cand
        for _ in range(36):
            cand = random.uniform(left_lim, right_lim)
            if self.is_valid_dam_x(cand):
                return cand
        return None

    def rebuild_plant_hash_if_needed(self):
        """Rebuild stationary plant spatial indices only when plant counts or season change."""
        sig = (len(self.trees), len(self.bushes), len(self.grass_patches), self.season)
        if sig == self._plant_hash_signature:
            return
        self.plant_hash.clear()
        self.plant_hash_300.clear()
        for t in self.trees:
            if not t.dead:
                self.plant_hash.insert(t)
                self.plant_hash_300.insert(t)
        for b in self.bushes:
            if not b.dead:
                self.plant_hash.insert(b)
                self.plant_hash_300.insert(b)
        for g in self.grass_patches:
            if not g.dead:
                self.plant_hash.insert(g)
                self.plant_hash_300.insert(g)
        self._plant_hash_signature = sig

    def rebuild_animal_indices(self, animals):
        """Build lightweight per-tick species buckets to eliminate full-list threat scans."""
        predators = []
        wolf_bear = []
        f_threats = []
        fishes = []
        snakes = []
        squirrels = []
        max_fat_cat = None
        for a in animals:
            if a.dead:
                continue
            sp = a.species
            if sp == 'squirrel':
                squirrels.append(a)
            elif sp == 'house_cat':
                if getattr(a, 'is_at_max_size', False):
                    max_fat_cat = a
            elif sp == 'bear_cat' and getattr(a, 'is_adult', False):
                predators.append(a)
                wolf_bear.append(a)
                f_threats.append(a)
            elif sp == 'fish':
                fishes.append(a)
            elif sp == 'wolf':
                predators.append(a)
                wolf_bear.append(a)
            elif sp == 'bear':
                predators.append(a)
                wolf_bear.append(a)
                f_threats.append(a)
            elif sp == 'snake':
                predators.append(a)
                f_threats.append(a)
                snakes.append(a)
            elif sp in ('fox', 'hawk'):
                predators.append(a)
                f_threats.append(a)
        self.predators_for_prey = predators
        self.wolf_and_bear = wolf_bear
        self.fish_threats = f_threats
        self.fish_list = fishes
        self.snakes_list = snakes
        self.squirrels_list = squirrels
        self.max_fat_cat = max_fat_cat

    def _init_biomes(self):
        """Generate organic biome regions: forests, grasslands, swamp, uncommon hills, and rare mountains."""
        cell = self.biome_cell_size
        self.biome_cols = int(config.SCREEN_WIDTH // cell) + 1
        self.biome_rows = int(config.SCREEN_HEIGHT // cell) + 1

        # Stratified 4x4 grid of 16 seeds: 11 standard + 3 uncommon hilly + 2 rare mountain (outer bands)
        outer_pool = [
            "oak_forest", "pine_forest", "grassland", "swamp",
            "hilly_forest", "hilly_grassland", "mountain_forest", "mountain",
        ]
        inner_pool = [
            "oak_forest", "pine_forest", "mixed_forest", "hilly_forest",
            "grassland", "grassland", "swamp", "swamp",
        ]
        random.shuffle(outer_pool)
        random.shuffle(inner_pool)
        seeds = []
        cell_w = config.SCREEN_WIDTH / 4.0
        cell_h = config.SCREEN_HEIGHT / 4.0
        o_i = 0
        i_i = 0
        for gy in range(4):
            for gx in range(4):
                sx = (gx + random.uniform(0.22, 0.78)) * cell_w
                sy = (gy + random.uniform(0.22, 0.78)) * cell_h
                if gy in (0, 3):
                    b_name = outer_pool[o_i]
                    o_i += 1
                else:
                    b_name = inner_pool[i_i]
                    i_i += 1
                seeds.append((sx, sy, b_name))
        self.biome_seeds = seeds

        p1, p2, p3, p4 = [random.uniform(0.0, tau) for _ in range(4)]
        self.biome_warp_phases = (p1, p2, p3, p4)
        grid = []
        for r in range(self.biome_rows):
            cy = (r + 0.5) * cell
            row_vals = []
            for c in range(self.biome_cols):
                cx = (c + 0.5) * cell
                wx = cx + sin(cy * 0.0045 + p1) * 95.0 + cos((cx + cy) * 0.0022 + p2) * 55.0
                wy = cy + cos(cx * 0.0042 + p3) * 95.0 + sin((cx - cy) * 0.0024 + p4) * 55.0
                best_biome = min(
                    seeds,
                    key=lambda s: (s[0] - wx) ** 2 + (s[1] - wy) ** 2,
                )[2]
                row_vals.append(best_biome)
            grid.append(row_vals)
        self.biome_grid = grid

    def get_biome(self, x, y):
        if not self.biomes_enabled or self.biome_grid is None:
            return None
        col = max(0, min(self.biome_cols - 1, int(x // self.biome_cell_size)))
        row = max(0, min(self.biome_rows - 1, int(y // self.biome_cell_size)))
        return self.biome_grid[row][col]

    def allowed_tree_types_at(self, x, y):
        biome = self.get_biome(x, y)
        if biome == "oak_forest":
            return ("oak",)
        if biome == "pine_forest":
            return ("pine",)
        if biome == "mountain_forest":
            return ("pine", "oak")
        if biome in ("grassland", "hilly_grassland", "mountain"):
            return ()
        return ("oak", "pine")

    def _can_place_plant(self, x, y, existing, min_spacing):
        if not (0 <= x <= config.SCREEN_WIDTH and 0 <= y <= config.SCREEN_HEIGHT):
            return False
        if self.in_water(x, y):
            return False
        min_sq = min_spacing * min_spacing
        return all((p.x - x) ** 2 + (p.y - y) ** 2 >= min_sq for p in existing)

    def _spawn_plant_spaced(self, plant_cls, container, min_spacing, margin=20, stagger_age=False, required_biome=None, **plant_kwargs):
        attempts = 120 if (required_biome is not None or self.biomes_enabled) else 20
        for _ in range(attempts):
            x = random.randint(margin, config.SCREEN_WIDTH - margin)
            y = random.randint(margin, config.SCREEN_HEIGHT - margin)
            if required_biome is not None and self.get_biome(x, y) != required_biome:
                continue
            kwargs = dict(plant_kwargs)
            if plant_cls is Tree:
                allowed = self.allowed_tree_types_at(x, y)
                if not allowed:
                    continue
                t_type = kwargs.get('tree_type')
                if t_type is None:
                    kwargs['tree_type'] = random.choice(allowed)
                elif t_type not in allowed:
                    continue
            if self._can_place_plant(x, y, container, min_spacing):
                plant = plant_cls(x, y, **kwargs)
                if stagger_age:
                    plant.age = random.randint(0, int(plant.max_age * 0.50))
                container.append(plant)
                return plant
        return None

    def _in_forest_clearing(self, x, y):
        return any((cx - x) ** 2 + (cy - y) ** 2 <= cr * cr for cx, cy, cr in getattr(self, 'forest_clearings', ()))

    def _init_plants(self, num_trees, num_bushes):
        if not self.biomes_enabled:
            for i in range(num_trees):
                t_type = "pine" if i % 2 == 0 else "oak"
                tr_rad = random.randint(17, 23)
                self._spawn_plant_spaced(Tree, self.trees, min_spacing=22, margin=0, stagger_age=True, tree_type=t_type, radius=tr_rad)
            for _ in range(num_bushes):
                self._spawn_plant_spaced(Bush, self.bushes, min_spacing=22, margin=0, stagger_age=True)
            # Base world meadow grass patches clustered naturally into dense meadows for hiding & paths
            anchors = []
            for _ in range(3):
                for _a in range(30):
                    ax = random.randint(120, config.SCREEN_WIDTH - 120)
                    ay = random.randint(90, config.SCREEN_HEIGHT - 90)
                    if not self.in_water(ax, ay):
                        anchors.append((ax, ay))
                        break
            for gi in range(config.INITIAL_GRASS_PATCHES):
                placed = None
                if anchors and gi < int(config.INITIAL_GRASS_PATCHES * 0.85):
                    ax, ay = anchors[gi % len(anchors)]
                    for _ in range(30):
                        gx = int(ax + random.uniform(-125, 125))
                        gy = int(ay + random.uniform(-95, 95))
                        if self._can_place_plant(gx, gy, self.grass_patches, min_spacing=14):
                            gp = GrassPatch(gx, gy, radius=random.randint(20, 28))
                            self.grass_patches.append(gp)
                            placed = gp
                            break
                if placed is None:
                    self._spawn_plant_spaced(GrassPatch, self.grass_patches, min_spacing=12, margin=20, radius=random.randint(20, 27))
            return

        # Carve natural open clearings inside forest biomes so dense forests still have glades
        self.forest_clearings = []
        forest_biomes = ("oak_forest", "pine_forest", "mixed_forest", "hilly_forest", "mountain_forest")
        for fb in ("oak_forest", "pine_forest", "mixed_forest"):
            for _ in range(50):
                cx = random.randint(180, config.SCREEN_WIDTH - 180)
                cy = random.randint(150, config.SCREEN_HEIGHT - 150)
                if self.get_biome(cx, cy) == fb and not self.in_water(cx, cy):
                    self.forest_clearings.append((cx, cy, random.randint(105, 145)))
                    break

        swamp_tree_quota = min(18, max(8, num_trees // 14))
        forest_tree_count = max(0, num_trees - swamp_tree_quota)

        for i in range(swamp_tree_quota):
            t_type = "pine" if i % 2 == 0 else "oak"
            placed = self._spawn_plant_spaced(
                Tree, self.trees, min_spacing=70, margin=25, stagger_age=True,
                required_biome="swamp", tree_type=t_type, radius=random.randint(16, 22),
            )
            if placed is None:
                self._spawn_plant_spaced(
                    Tree, self.trees, min_spacing=42, margin=20, stagger_age=True,
                    required_biome="swamp", tree_type=t_type, radius=random.randint(16, 22),
                )

        spawn_forest_pool = ("oak_forest", "pine_forest", "mixed_forest", "oak_forest", "pine_forest", "mixed_forest", "hilly_forest", "mountain_forest")
        for i in range(forest_tree_count):
            target_biome = spawn_forest_pool[i % len(spawn_forest_pool)]
            if target_biome == "oak_forest":
                t_type = "oak"
            elif target_biome in ("pine_forest", "mountain_forest"):
                t_type = "pine"
            else:
                t_type = "pine" if (i // 3) % 2 == 0 else "oak"
            tr_rad = random.randint(20, 30)
            placed = None
            for _attempt in range(3):
                cand = self._spawn_plant_spaced(
                    Tree, self.trees, min_spacing=20 if _attempt == 0 else 17, margin=20, stagger_age=True,
                    required_biome=target_biome if _attempt < 2 else forest_biomes[(i + 1) % 3],
                    tree_type=t_type, radius=tr_rad,
                )
                if cand is not None:
                    if self._in_forest_clearing(cand.x, cand.y) and random.random() < 0.88:
                        self.trees.pop()
                        continue
                    placed = cand
                    break
            if placed is None:
                self._spawn_plant_spaced(
                    Tree, self.trees, min_spacing=17, margin=20, stagger_age=True,
                    required_biome=forest_biomes[(i + 1) % 3], radius=tr_rad,
                )

        bush_biomes = (
            "grassland", "hilly_grassland", "grassland",
            "oak_forest", "pine_forest", "mixed_forest", "hilly_forest", "swamp",
        )
        for i in range(num_bushes):
            target_biome = bush_biomes[i % len(bush_biomes)]
            placed = self._spawn_plant_spaced(
                Bush, self.bushes, min_spacing=22, margin=20, stagger_age=True,
                required_biome=target_biome,
            )
            if placed is None:
                self._spawn_plant_spaced(
                    Bush, self.bushes, min_spacing=20, margin=20, stagger_age=True,
                )

        # Dense tall grassland blanket (common & hilly grasslands)
        grass_biomes = ("grassland", "grassland", "grassland", "hilly_grassland")
        for gi in range(config.INITIAL_GRASS_PATCHES):
            gr_rad = random.randint(22, 30)
            req_g = grass_biomes[gi % len(grass_biomes)]
            placed = self._spawn_plant_spaced(
                GrassPatch, self.grass_patches, min_spacing=14, margin=20, stagger_age=False,
                required_biome=req_g, radius=gr_rad,
            )
            if placed is None:
                self._spawn_plant_spaced(
                    GrassPatch, self.grass_patches, min_spacing=11, margin=18, stagger_age=False,
                    required_biome="grassland", radius=gr_rad,
                )

    def _init_water_holes(self, num_holes, num_swamp_holes=0):
        max_river_half = max(
            config.RIVER_HEIGHT,
            config.RIVER_UPSTREAM_HEIGHT,
            config.RIVER_DOWNSTREAM_HEIGHT,
        ) / 2.0
        river_top = self.river.center_y - max_river_half
        river_bot = self.river.center_y + max_river_half
        bank_gap = 24

        def _place_hole(is_swamp, prefer_non_swamp, idx):
            if is_swamp:
                w = random.randint(52, 114)
                h = random.randint(48, 108)
            else:
                w = random.randint(40, 80)
                h = random.randint(40, 80)
            placed = None
            attempts = 260 if is_swamp else 160
            for attempt in range(attempts):
                x = random.randint(w // 2 + 30, config.SCREEN_WIDTH - w // 2 - 30)
                y = random.randint(h // 2 + 30, config.SCREEN_HEIGHT - h // 2 - 30)
                if not ((y + h / 2.0 + bank_gap <= river_top) or (y - h / 2.0 - bank_gap >= river_bot)):
                    continue
                if self.biomes_enabled:
                    b = self.get_biome(x, y)
                    if is_swamp and b != "swamp" and attempt < 220:
                        continue
                    if prefer_non_swamp and b == "swamp" and attempt < 110:
                        continue
                gap_pad = 6 if is_swamp else 20
                if any(
                    abs(x - other.x) <= (w + other.w) / 2.0 + gap_pad and abs(y - other.y) <= (h + other.h) / 2.0 + gap_pad
                    for other in self.water_holes
                ):
                    continue
                placed = (x, y)
                break
            if placed is None:
                x = random.randint(w // 2 + 30, config.SCREEN_WIDTH - w // 2 - 30)
                if idx % 2 == 0:
                    y = int(max(h // 2 + 35, river_top - h / 2.0 - bank_gap - 20))
                else:
                    y = int(min(config.SCREEN_HEIGHT - h // 2 - 35, river_bot + h / 2.0 + bank_gap + 20))
                placed = (x, y)
            self.water_holes.append(WaterHole(placed[0], placed[1], w, h, is_swamp=is_swamp))

        for idx in range(num_swamp_holes):
            _place_hole(True, False, idx)
        for idx in range(num_holes):
            _place_hole(False, self.biomes_enabled and num_swamp_holes > 0, idx)
        self._water_hole_boxes = [
            (wh, wh.x - wh.w // 2, wh.x + wh.w // 2, wh.y - wh.h // 2, wh.y + wh.h // 2)
            for wh in self.water_holes
        ]

    def _init_snake_dens(self, num_dens):
        margin = 120
        for _ in range(num_dens):
            best_pos = None
            for _attempt in range(120):
                x = random.randint(margin, config.SCREEN_WIDTH - margin)
                y = random.randint(margin, config.SCREEN_HEIGHT - margin)
                if self.in_water(x, y):
                    continue
                if any((d.x - x) ** 2 + (d.y - y) ** 2 < 350 ** 2 for d in self.snake_dens):
                    continue
                if any((b.x - x) ** 2 + (b.y - y) ** 2 < (b.radius + config.SNAKE_DEN_RADIUS + 20) ** 2 for b in self.burrows):
                    continue
                # Prefer sites within 260 px of river or a water hole on early attempts
                if _attempt < 80:
                    ry_top, ry_bot = self.river.bounds_at(x)
                    river_dist = (
                        ry_top - y
                        if y < ry_top
                        else (y - ry_bot if y > ry_bot else 0)
                    )
                    wh_dist = min(
                        (sqrt(max(0, abs(x - wh.x) - wh.w / 2) ** 2 + max(0, abs(y - wh.y) - wh.h / 2) ** 2) for wh in self.water_holes),
                        default=river_dist,
                    )
                    if min(river_dist, wh_dist) > 260:
                        continue
                best_pos = (x, y)
                break
            if best_pos is None:
                best_pos = (
                    config.SCREEN_WIDTH // 3 if not self.snake_dens else (2 * config.SCREEN_WIDTH) // 3,
                    config.SCREEN_HEIGHT // 4,
                )
            self.snake_dens.append(SnakeDen(best_pos[0], best_pos[1]))

    def _init_fallen_logs(self, num_logs):
        """Place hollow fallen logs across wooded areas for ground shelter and fox/rabbit sleeping."""
        margin = 65
        forest_biomes = ("oak_forest", "pine_forest", "mixed_forest")
        for i in range(num_logs):
            for attempt in range(80):
                x = random.randint(margin, config.SCREEN_WIDTH - margin)
                y = random.randint(margin, config.SCREEN_HEIGHT - margin)
                if self.in_water(x, y):
                    continue
                if self.biomes_enabled and attempt < 60:
                    if self.get_biome(x, y) not in forest_biomes:
                        continue
                if any((l.x - x) ** 2 + (l.y - y) ** 2 < 110 ** 2 for l in self.fallen_logs):
                    continue
                if any((d.x - x) ** 2 + (d.y - y) ** 2 < 45 ** 2 for d in self.snake_dens):
                    continue
                self.fallen_logs.append(FallenLog(x, y))
                break

    def _init_boulders(self, num_boulders):
        """Place physical boulders / sunning rocks on dry ground across biomes."""
        margin = 55
        for _ in range(num_boulders):
            for _attempt in range(50):
                x = random.randint(margin, config.SCREEN_WIDTH - margin)
                y = random.randint(margin, config.SCREEN_HEIGHT - margin)
                if self.in_river(x, y) or self.in_water(x, y):
                    continue
                if any((b.x - x) ** 2 + (b.y - y) ** 2 < 120 ** 2 for b in self.boulders):
                    continue
                if any((l.x - x) ** 2 + (l.y - y) ** 2 < 42 ** 2 for l in self.fallen_logs):
                    continue
                self.boulders.append(Boulder(x, y))
                break

    def _init_high_value_areas(self):
        """Spawn rare contested landmarks: mega trees, salt licks, cliff ledges, bramble thickets, and beehives."""
        margin = 85

        def _pick_site(min_dist_items, min_dist_sq):
            for _ in range(90):
                x = random.randint(margin, config.SCREEN_WIDTH - margin)
                y = random.randint(margin, config.SCREEN_HEIGHT - margin)
                if self.in_river(x, y) or self.in_water(x, y):
                    continue
                if any((o.x - x) ** 2 + (o.y - y) ** 2 < min_dist_sq for o in min_dist_items):
                    continue
                return (float(x), float(y))
            for _ in range(40):
                x = random.randint(margin, config.SCREEN_WIDTH - margin)
                y = random.randint(margin, config.SCREEN_HEIGHT - margin)
                if not self.in_water(x, y) and not self.in_river(x, y):
                    return (float(x), float(y))
            return (float(margin + 40), float(margin + 40))

        # 1. Ancient Mega Oak & Spruce trees (2 small, 9 large) & Rare 2-Level Tall Trees (4 small, 16 large)
        n_mega = int(getattr(config, 'INITIAL_MEGA_TREES', 2))
        for i in range(n_mega):
            mx, my = _pick_site(self.mega_trees, 240.0 * 240.0)
            mspec = 'mega_oak' if i % 2 == 0 else 'mega_spruce'
            mt = Tree(mx, my, is_mega=True, mega_species=mspec, radius=config.MEGA_TREE_RADIUS)
            self.mega_trees.append(mt)
            self.trees.append(mt)

        n_tall = int(getattr(config, 'INITIAL_TALL_TREES', 4))
        for i in range(n_tall):
            tx_t, ty_t = _pick_site(self.mega_trees + self.tall_trees, 150.0 * 150.0)
            t_spec = 'oak' if i % 2 == 0 else 'pine'
            tt = Tree(tx_t, ty_t, tree_type=t_spec, is_tall=True, radius=config.TALL_TREE_RADIUS)
            self.tall_trees.append(tt)
            self.trees.append(tt)

        # 2. Natural Salt Mineral Licks
        n_licks = int(getattr(config, 'INITIAL_SALT_LICKS', 2))
        for _ in range(n_licks):
            lx, ly = _pick_site(self.salt_licks + self.cliff_ledges, 260.0 * 260.0)
            self.salt_licks.append(SaltLick(lx, ly))

        # 3. Sun-Baked Cliff Ledges
        n_cliffs = int(getattr(config, 'INITIAL_CLIFF_LEDGES', 2))
        for _ in range(n_cliffs):
            cx, cy = _pick_site(self.cliff_ledges + self.salt_licks, 260.0 * 260.0)
            self.cliff_ledges.append(CliffLedge(cx, cy))

        # 4. Dense Bramble Berry Thickets (2 small, 9 large)
        n_bramble = int(getattr(config, 'INITIAL_BRAMBLE_THICKETS', 2))
        for _ in range(n_bramble):
            bx, by = _pick_site(self.bramble_thickets + self.cliff_ledges, 210.0 * 210.0)
            bb = Bush(bx, by, is_bramble=True)
            self.bramble_thickets.append(bb)
            self.bushes.append(bb)

        # 5. Rare Tree Beehives (4 small, 20 large)
        self.replenish_beehives()

    def replenish_beehives(self):
        """Ensure active beehive count reaches target quota (4 small, 20 large) every spring."""
        self.beehives[:] = [h for h in self.beehives if not getattr(h, 'dead', False) and h.tree is not None and not h.tree.dead]
        target = int(getattr(config, 'INITIAL_BEEHIVES', 4))
        need = max(0, target - len(self.beehives))
        if need <= 0:
            return
        candidates = [
            t for t in self.trees
            if not getattr(t, 'dead', True) and getattr(t, 'beehive', None) is None
        ]
        if not candidates:
            return
        random.shuffle(candidates)
        for tr in candidates[:need]:
            self.beehives.append(Beehive(tr))

    def get_snow_depth(self, x, y):
        """Return effective snow depth at (x, y), factoring in lazy-decayed packed game trails."""
        base = self.snow_depth
        if base <= 0.005:
            return 0.0
        overrides = self.snow_cell_overrides
        if not overrides:
            return base
        cell_size = config.SNOW_GRID_CELL_SIZE
        entry = overrides.get((int(x // cell_size), int(y // cell_size)))
        if entry is None:
            return base
        reduction, packed_tick = entry
        age = self.total_tick - packed_tick
        decay_span = config.PACKED_TRAIL_DECAY_TICKS
        if age >= decay_span:
            return base
        if age < 0:
            age = 0
        eff_reduction = reduction * (1.0 - age / max(1, decay_span))
        res = base - eff_reduction
        return res if res > 0.0 else 0.0

    def pack_snow_trail(self, x, y, weight=0.14):
        """Compact snow in a coarse spatial cell along walking routes."""
        if self.snow_depth < 0.12:
            return
        cell_size = config.SNOW_GRID_CELL_SIZE
        key = (int(x // cell_size), int(y // cell_size))
        entry = self.snow_cell_overrides.get(key)
        now = self.total_tick
        if entry is None:
            self.snow_cell_overrides[key] = [min(config.PACKED_TRAIL_MAX_REDUCTION, weight), now]
            return
        old_red, packed_tick = entry
        decay_span = max(1, config.PACKED_TRAIL_DECAY_TICKS)
        age = max(0, now - packed_tick)
        rem = old_red * max(0.0, 1.0 - age / decay_span)
        entry[0] = min(config.PACKED_TRAIL_MAX_REDUCTION, rem + weight)
        entry[1] = now

    def record_snow_path_segment(self, x0, y0, x1, y1, width=8.0):
        """Record a continuous snow trail segment connecting consecutive stepped positions."""
        if self.snow_depth < 0.12:
            return
        dist = hypot(x1 - x0, y1 - y0)
        if dist < 4.0 or dist > 68.0:
            return
        self.snow_trail_segments.append((float(x0), float(y0), float(x1), float(y1), self.total_tick, float(width)))
        self.pack_snow_trail(x1, y1, weight=0.10)
        if dist > 20.0:
            self.pack_snow_trail((x0 + x1) * 0.5, (y0 + y1) * 0.5, weight=0.06)

    @staticmethod
    def territory_owner_id(animal):
        if animal is None:
            return None
        if getattr(animal, 'species', None) in config.GROUP_SPECIES and getattr(animal, 'pack', None) is not None:
            return f"pack:{getattr(animal.pack, 'pack_id', id(animal.pack))}"
        return f"animal:{id(animal)}"

    def _rebuild_landmark_hash(self):
        self.landmark_hash.clear()
        now = self.total_tick
        for m in self.territory_marks:
            if m.is_active(now):
                self.landmark_hash.insert(m)
        self._landmark_hash_dirty = False

    def claim_territory(self, animal, x, y, landmark_type, landmark_obj=None):
        """Claim or refresh a territorial mark; returns (mark, displaced_rival_mark)."""
        sp = getattr(animal, 'species', None)
        if sp not in config.TERRITORIAL_SPECIES:
            return (None, None)
        if self.in_water(x, y) or (hasattr(self, 'in_river') and self.in_river(x, y)):
            return (None, None)
        owner_id = self.territory_owner_id(animal)
        pack_id = getattr(animal.pack, 'pack_id', None) if (sp in config.GROUP_SPECIES and getattr(animal, 'pack', None) is not None) else None
        now = self.total_tick
        expires = now + config.TERRITORY_MARK_LIFETIME_TICKS

        displaced = None
        kept = []
        same_owner_marks = []
        for m in self.territory_marks:
            if not m.is_active(now):
                continue
            if m.species == sp and ((m.x - x) ** 2 + (m.y - y) ** 2 <= 42.0 * 42.0 or (landmark_obj is not None and m.landmark_obj is landmark_obj)):
                if m.owner_id != owner_id and displaced is None:
                    displaced = m
                continue
            kept.append(m)
            if m.owner_id == owner_id:
                same_owner_marks.append(m)

        max_marks = config.TERRITORY_MAX_MARKS.get(sp, 3)
        if len(same_owner_marks) >= max_marks:
            same_owner_marks.sort(key=lambda mk: mk.created_tick)
            to_drop = set(id(mk) for mk in same_owner_marks[:len(same_owner_marks) - max_marks + 1])
            kept = [mk for mk in kept if id(mk) not in to_drop]

        mark = TerritoryMark(
            x, y, owner_id, sp, landmark_type, now, expires,
            landmark_obj=landmark_obj, owner_ref=animal, pack_id=pack_id,
        )
        kept.append(mark)
        self.territory_marks = kept
        self._rebuild_landmark_hash()
        return (mark, displaced)

    def get_territory_status(self, animal):
        """Query nearby 3x3 territory grid cells and return ('own'|'rival'|'neutral', mark)."""
        if self._landmark_hash_dirty:
            self._rebuild_landmark_hash()
        sp = getattr(animal, 'species', None)
        if sp not in config.TERRITORIAL_SPECIES or not self.territory_marks:
            return ('neutral', None)
        owner_id = self.territory_owner_id(animal)
        now = self.total_tick
        own_best = None
        own_d2 = 1e18
        rival_best = None
        rival_d2 = 1e18
        ax, ay = animal.x, animal.y
        for m in self.landmark_hash.get_nearby(ax, ay):
            if m.species != sp or not m.is_active(now):
                continue
            d2 = (m.x - ax) ** 2 + (m.y - ay) ** 2
            if d2 <= m.radius * m.radius:
                if m.owner_id == owner_id:
                    if d2 < own_d2:
                        own_d2 = d2
                        own_best = m
                else:
                    if d2 < rival_d2:
                        rival_d2 = d2
                        rival_best = m
        if own_best is not None:
            return ('own', own_best)
        if rival_best is not None:
            return ('rival', rival_best)
        return ('neutral', None)

    def _sweep_lazy_state(self):
        """Low-frequency (60-tick) cleanup for expired territory marks and snow trail cells."""
        now = self.total_tick
        if self.territory_marks:
            alive = [m for m in self.territory_marks if m.is_active(now)]
            if len(alive) != len(self.territory_marks):
                self.territory_marks = alive
                self._landmark_hash_dirty = True
        if self._landmark_hash_dirty:
            self._rebuild_landmark_hash()
        if self.snow_cell_overrides:
            decay_span = max(1, config.PACKED_TRAIL_DECAY_TICKS)
            if self.snow_depth <= 0.005:
                self.snow_cell_overrides.clear()
            else:
                expired = [k for k, v in self.snow_cell_overrides.items() if (now - v[1]) >= decay_span]
                for k in expired:
                    del self.snow_cell_overrides[k]
        if getattr(self, 'snow_trail_segments', None):
            decay_span = max(1, config.PACKED_TRAIL_DECAY_TICKS)
            if self.snow_depth <= 0.005:
                self.snow_trail_segments.clear()
            else:
                while self.snow_trail_segments and (now - self.snow_trail_segments[0][4]) >= decay_span:
                    self.snow_trail_segments.popleft()

    def is_under_tree_canopy(self, x, y):
        """Return True when (x, y) lies beneath a living leafy tree canopy."""
        nearby = self.plant_hash.get_nearby(x, y)
        season = self.season
        for plant in nearby:
            if not hasattr(plant, 'nut_offsets') or plant.dead:
                continue
            if not plant.has_leaves(season):
                continue
            rad = plant.radius * 1.12
            if (plant.x - x) ** 2 + (plant.y - y) ** 2 <= rad * rad:
                return True
        return False

    def get_standing_grass_at(self, x, y):
        """Return a standing (unflattened) tall GrassPatch covering (x, y), or None."""
        nearby = self.plant_hash.get_nearby(x, y)
        min_food = config.GRASS_HIDE_MIN_FOOD
        for plant in nearby:
            if not hasattr(plant, 'grass_blades') or plant.dead or plant.food_count < min_food:
                continue
            if plant.is_flattened(self):
                continue
            if (plant.x - x) ** 2 + (plant.y - y) ** 2 <= plant.radius * plant.radius:
                return plant
        return None

    def find_nearby_fallen_log(self, x, y, margin=None):
        m = config.FALLEN_LOG_INTERACT_RANGE if margin is None else margin
        best = None
        best_sq = 1e18
        for log in self.fallen_logs:
            lim = log.radius + m
            d_sq = (log.x - x) ** 2 + (log.y - y) ** 2
            if d_sq <= lim * lim and d_sq < best_sq:
                best_sq = d_sq
                best = log
        return best

    def get_soil_type(self, x, y):
        """Return 'sand' (fast to dig, weaker in rain) near water/swamps or sandy pockets, else 'clay'."""
        if self.get_biome(x, y) == "swamp":
            return 'sand'
        ry_top, ry_bot = self.river.bounds_at(x)
        if (ry_top - 65.0) <= y <= (ry_bot + 65.0):
            return 'sand'
        for wh, x0, x1, y0, y1 in getattr(self, '_water_hole_boxes', ()):
            if (x0 - 55.0) <= x <= (x1 + 55.0) and (y0 - 55.0) <= y <= (y1 + 55.0):
                return 'sand'
        if (sin(x * 0.009) + cos(y * 0.011)) < -0.15:
            return 'sand'
        return 'clay'

    def drey_on_tree(self, tree, level=None):
        for d in self.squirrel_dreys:
            if not getattr(d, 'dead', False) and d.tree is tree:
                if level is None or getattr(d, 'tree_level', 1) == level:
                    return d
        return None

    def nest_on_tree(self, tree, species=None, level=None):
        for n in self.nests:
            if not getattr(n, 'dead', False) and n.tree is tree:
                if (species is None or n.species == species) and (level is None or getattr(n, 'tree_level', 1) == level):
                    return n
        return None

    def nest_on_cliff(self, cliff, species=None):
        for n in self.nests:
            if not getattr(n, 'dead', False) and getattr(n, 'cliff_ledge', None) is cliff:
                if species is None or n.species == species:
                    return n
        return None

    def get_group_territory_polygon(self, animal):
        """Return convex hull polygon [(x, y), ...] enclosing the animal/group's active territory marks."""
        if animal is None:
            return []
        sp = getattr(animal, 'species', None)
        if sp not in config.TERRITORIAL_SPECIES or not self.territory_marks:
            return []
        owner_id = self.territory_owner_id(animal)
        now = self.total_tick
        pts = []
        w_lim = float(config.SCREEN_WIDTH - 4)
        h_lim = float(config.SCREEN_HEIGHT - 4)
        for m in self.territory_marks:
            if m.species == sp and m.owner_id == owner_id and m.is_active(now):
                r = max(36.0, float(m.radius))
                for k in range(8):
                    ang = k * (tau / 8.0)
                    pts.append((
                        min(max(4.0, m.x + cos(ang) * r), w_lim),
                        min(max(4.0, m.y + sin(ang) * r), h_lim),
                    ))
        if len(pts) < 3:
            return []
        pts = sorted(set((round(x, 1), round(y, 1)) for x, y in pts))
        if len(pts) < 3:
            return []

        def _cross(o, a, b):
            return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

        lower = []
        for p in pts:
            while len(lower) >= 2 and _cross(lower[-2], lower[-1], p) <= 0:
                lower.pop()
            lower.append(p)
        upper = []
        for p in reversed(pts):
            while len(upper) >= 2 and _cross(upper[-2], upper[-1], p) <= 0:
                upper.pop()
            upper.append(p)
        return lower[:-1] + upper[:-1]

    def is_muddy(self, x, y):
        """Return True when ground at (x, y) is muddy from swamp/wetlands, banks, or recent rain."""
        if self.in_water(x, y):
            return False
        if self.weather == "rain":
            return True
        biome = self.get_biome(x, y)
        if biome == "swamp":
            return True
        if self.mud_timer > 0 and biome in ("oak_forest", "pine_forest", "mixed_forest", None):
            return True
        ry_top, ry_bot = self.river.bounds_at(x)
        if (ry_top - 22.0 <= y <= ry_top) or (ry_bot <= y <= ry_bot + 22.0):
            return True
        for wh, x0, x1, y0, y1 in getattr(self, '_water_hole_boxes', ()):
            if not wh.frozen and (x0 - 20.0) <= x <= (x1 + 20.0) and (y0 - 20.0) <= y <= (y1 + 20.0):
                return True
        return False

    def start_weather(self, kind, duration=None):
        """Start rain or snow storm immediately and apply immediate hydrological/track effects."""
        self.weather = kind
        if kind == "rain":
            self.weather_timer = config.WEATHER_RAIN_DURATION if duration is None else int(duration)
            self.grass_pop_tick = self.total_tick
            self.tracks.clear()
            self.track_hash.clear()
            self.mud_timer = max(self.mud_timer, int(0.45 * config.FULL_DAY_LENGTH))
        elif kind == "snow":
            self.weather_timer = config.WEATHER_SNOW_DURATION if duration is None else int(duration)
        else:
            self.weather = "clear"
            self.weather_timer = 0

    def _update_weather(self):
        if self.mud_timer > 0:
            self.mud_timer -= 1

        if self.weather != "clear":
            self.weather_timer -= 1
            if self.weather == "rain":
                self.grass_pop_tick = self.total_tick
                if self.tracks:
                    self.tracks.clear()
                    self.track_hash.clear()
                self.mud_timer = max(self.mud_timer, int(0.45 * config.FULL_DAY_LENGTH))
                if self.snow_depth > 0.0:
                    self.snow_depth = max(0.0, self.snow_depth - 0.004)
            elif self.weather == "snow":
                self.snow_depth = min(1.0, self.snow_depth + (1.0 / max(120, config.WEATHER_SNOW_DURATION * 0.7)))
            if self.weather_timer <= 0:
                self.weather = "clear"
                self.weather_cooldown = random.randint(int(0.8 * config.FULL_DAY_LENGTH), int(1.8 * config.FULL_DAY_LENGTH))
        else:
            self.weather_cooldown -= 1
            if self.weather_cooldown <= 0:
                if self.season == "spring":
                    if random.random() < 0.65:
                        self.start_weather("rain")
                    else:
                        self.weather_cooldown = int(0.6 * config.FULL_DAY_LENGTH)
                elif self.season == "winter":
                    roll = random.random()
                    if roll < 0.50:
                        self.start_weather("snow")
                    elif roll < 0.72:
                        self.start_weather("rain")
                    else:
                        self.weather_cooldown = int(0.6 * config.FULL_DAY_LENGTH)
                else:
                    self.weather_cooldown = int(0.8 * config.FULL_DAY_LENGTH)

        # Snowmelt in Spring (or warming), and river swell during rain or Spring snowmelt
        snow_melting = (self.season != "winter" and self.weather != "snow" and self.snow_depth > 0.005)
        if snow_melting:
            melt_rate = 0.0012 if self.season == "spring" else 0.0025
            self.snow_depth = max(0.0, self.snow_depth - melt_rate)

        if self.weather == "rain" or (self.season == "spring" and snow_melting):
            self.river_swell = min(1.0, self.river_swell + 0.0045)
        else:
            self.river_swell = max(0.0, self.river_swell - 0.003)
        self.river.swell = self.river_swell

    def add_track(self, x, y, dx, dy, species, is_snow=False, is_blood=False):
        """Record a bounded footprint or blood track into the deque and spatial hash."""
        if self.weather == "rain" and not is_blood:
            return None
        mag = hypot(dx, dy)
        ndx, ndy = (dx / mag, dy / mag) if mag > 1e-4 else (1.0, 0.0)
        tr = Track(x, y, ndx, ndy, species, self.total_tick, is_snow=is_snow, is_blood=is_blood)
        self.tracks.append(tr)
        self.track_hash.insert(tr)
        return tr

    def _prune_tracks(self):
        if not self.tracks:
            self.track_hash.clear()
            return
        cutoff = self.total_tick - config.TRACK_LIFETIME_TICKS
        while self.tracks and self.tracks[0].created_tick < cutoff:
            self.tracks.popleft()
        self.track_hash.clear()
        for tr in self.tracks:
            self.track_hash.insert(tr)

    def find_fresh_prey_track(self, x, y, prey_species, radius):
        """Return newest (tx, ty, dx, dy) from fresh footprints or flattened grass within radius."""
        r_sq = radius * radius
        best_tick = -1
        best_res = None
        cutoff = self.total_tick - config.TRACK_LIFETIME_TICKS
        for tr in self.track_hash.get_nearby(x, y):
            if tr.created_tick < cutoff or tr.species not in prey_species:
                continue
            d_sq = (tr.x - x) ** 2 + (tr.y - y) ** 2
            if d_sq <= r_sq and tr.created_tick > best_tick:
                best_tick = tr.created_tick
                best_res = (tr.x, tr.y, tr.dx, tr.dy)
        # Flattened tall grass also reveals recent passage of large prey
        if ('deer' in prey_species) or ('beaver' in prey_species):
            for gp in self.plant_hash_300.get_nearby(x, y):
                if not hasattr(gp, 'grass_blades') or gp.dead or not gp.is_flattened(self):
                    continue
                d_sq = (gp.x - x) ** 2 + (gp.y - y) ** 2
                if d_sq <= r_sq and gp.flattened_at_tick > best_tick:
                    best_tick = gp.flattened_at_tick
                    best_res = (gp.x, gp.y, gp.flatten_dx, gp.flatten_dy)
        return best_res

    def emit_sound(self, x, y, kind, species, source=None, radius=220.0, duration=90, pack_id=None, signature=None, color=None):
        """Broadcast a short-lived acoustic cue (alarm, wolf pack howl, posture, submit, alert)."""
        if len(self.sound_events) >= 24:
            self.sound_events.pop(0)
        ev = SoundEvent(
            x, y, kind, species, source, radius, self.total_tick, duration,
            pack_id=pack_id, signature=signature, color=color,
        )
        self.sound_events.append(ev)
        return ev

    def get_day_tick(self):
        return self.season_tick % config.FULL_DAY_LENGTH

    def get_day_number(self):
        return (self.season_tick // config.FULL_DAY_LENGTH) + 1

    def get_time_of_day(self):
        day_tick = self.get_day_tick()
        if day_tick < config.MORNING_LENGTH:
            return "morning"
        if day_tick < config.DAY_LENGTH:
            return "afternoon"
        return "night"

    def _get_species_nest_on_tree(self, tree, species):
        if tree is None or tree.dead:
            return None
        for nest in self.nests:
            if nest.species != species or nest.tree is not tree:
                continue
            has_living_female = (
                nest.owner_female is not None
                and not getattr(nest.owner_female, 'dead', True)
            )
            has_living_chicks = any(
                not getattr(chick, 'dead', True) for chick in nest.chicks
            )
            has_active_eggs = any(
                not egg.dead and getattr(egg, 'nest', None) is nest
                for egg in self.eggs
            )
            if has_living_female or has_living_chicks or has_active_eggs:
                return nest
        return None

    def get_sparrow_nest_on_tree(self, tree):
        return self._get_species_nest_on_tree(tree, 'sparrow')

    def is_tree_claimed_by_female_sparrow(self, tree):
        return self.get_sparrow_nest_on_tree(tree) is not None

    def get_hawk_nest_on_tree(self, tree):
        return self._get_species_nest_on_tree(tree, 'hawk')

    def is_tree_claimed_by_female_hawk(self, tree):
        return self.get_hawk_nest_on_tree(tree) is not None

    def get_vulture_nest_on_tree(self, tree):
        return self._get_species_nest_on_tree(tree, 'vulture')

    def is_tree_claimed_by_female_vulture(self, tree):
        return self.get_vulture_nest_on_tree(tree) is not None

    def tree_has_active_brood(self, tree):
        if tree is None:
            return False
        for nest in self.nests:
            if nest.tree is not tree:
                continue
            if any(not getattr(chick, 'dead', True) for chick in nest.chicks):
                return True
            if any(
                not egg.dead and getattr(egg, 'nest', None) is nest
                for egg in self.eggs
            ):
                return True
        return False

    def is_drinkable_water(self, x, y):
        if self.in_water(x, y):
            return True
        for mp in getattr(self, 'mountain_pools', ()):
            if not getattr(mp, 'frozen', False) and (mp.x - mp.w // 2) <= x <= (mp.x + mp.w // 2) and (mp.y - mp.h // 2) <= y <= (mp.y + mp.h // 2):
                return True
        for st in getattr(self, 'mountain_streams', ()):
            if not getattr(st, 'dead', False) and st.contains(x, y, margin=6.0):
                return True
        return False

    # -----------------------------------------------------------------
    # Advanced Elevation Architecture, Biomes, Caves, Streams & Terrain Renderer
    # -----------------------------------------------------------------

    def _init_elevation_grid(self):
        """Build integer terrain_height grid (0..3) aligned cleanly with biomes & safe river channel."""
        cs = max(25, int(getattr(config, 'ELEVATION_GRID_CELL_SIZE', 50)))
        self.elev_cell_size = cs
        cols = int(config.SCREEN_WIDTH // cs) + 1
        rows = int(config.SCREEN_HEIGHT // cs) + 1
        self.elev_cols = cols
        self.elev_rows = rows
        grid = [[0] * cols for _ in range(rows)]
        ph1 = (self._elev_seed % 628) * 0.01
        ph2 = ((self._elev_seed // 13) % 628) * 0.01
        rv_mid = self.river.center_y
        rv_half_buf = max(config.RIVER_HEIGHT, getattr(config, 'RIVER_UPSTREAM_HEIGHT', 158)) * 0.5 + 80.0
        if getattr(self.river, 'has_end_lakes', False):
            rv_half_buf = max(rv_half_buf, getattr(config, 'FISH_RIGHT_LAKE_HEIGHT', 600) * 0.5 + 45.0)

        if self.biomes_enabled:
            for r in range(rows):
                cy = (r + 0.5) * cs
                if abs(cy - rv_mid) <= rv_half_buf:
                    continue
                for c in range(cols):
                    cx = (c + 0.5) * cs
                    b = self.get_biome(cx, cy)
                    wave = 0.5 + 0.5 * sin(cx * 0.0085 + ph1) * cos(cy * 0.0095 + ph2)
                    detail = 0.5 + 0.5 * cos((cx - cy) * 0.014 + ph1 * 1.7)
                    if b in ("mountain", "mountain_forest"):
                        h_val = 2 if wave > 0.28 else 1
                        if wave > 0.62 and detail > 0.45:
                            h_val = 3
                        grid[r][c] = h_val
                    elif b in ("hilly_forest", "hilly_grassland"):
                        if wave > 0.28:
                            grid[r][c] = 2 if (wave > 0.80 and detail > 0.68) else 1
                    elif b in ("oak_forest", "pine_forest", "mixed_forest", "grassland"):
                        # Scattered gentle rolling small hills across lowlands (always smooth 1-tier)
                        rolling = 0.5 + 0.28 * sin(cx * 0.0072 + ph1 * 1.3) * cos(cy * 0.0078 + ph2 * 0.8) + 0.22 * cos((cx + cy) * 0.011 + ph2)
                        if rolling > 0.68:
                            grid[r][c] = 1
        else:
            # Base map: main hill massif, cliff ridge, plus 2 gentle small rolling hills
            for r in range(rows):
                cy = (r + 0.5) * cs
                if abs(cy - rv_mid) <= 95.0:
                    continue
                for c in range(cols):
                    cx = (c + 0.5) * cs
                    d_hill = hypot((cx - config.SCREEN_WIDTH * 0.22) / 205.0, (cy - config.SCREEN_HEIGHT * 0.20) / 115.0)
                    d_mesa = hypot((cx - config.SCREEN_WIDTH * 0.76) / 180.0, (cy - config.SCREEN_HEIGHT * 0.80) / 105.0)
                    d_sm1 = hypot((cx - config.SCREEN_WIDTH * 0.74) / 155.0, (cy - config.SCREEN_HEIGHT * 0.23) / 95.0)
                    d_sm2 = hypot((cx - config.SCREEN_WIDTH * 0.25) / 150.0, (cy - config.SCREEN_HEIGHT * 0.79) / 92.0)
                    if d_hill < 0.92:
                        grid[r][c] = 2 if d_hill < 0.42 else 1
                    elif d_mesa < 0.85:
                        grid[r][c] = 2 if (cy < config.SCREEN_HEIGHT * 0.83 and d_mesa < 0.58) else 1
                    elif d_sm1 < 0.92 or d_sm2 < 0.92:
                        grid[r][c] = 1

        self.terrain_height = grid
        has_cliff = [[False] * cols for _ in range(rows)]
        min_cliff = int(getattr(config, 'ELEV_CLIFF_JUMP_MIN', 2))
        for rr in range(rows):
            for cc in range(cols):
                h0 = grid[rr][cc]
                adj_cliff = False
                for dr in (-1, 0, 1):
                    nr = rr + dr
                    if nr < 0 or nr >= rows:
                        continue
                    row_n = grid[nr]
                    for dc in (-1, 0, 1):
                        nc = cc + dc
                        if 0 <= nc < cols and abs(row_n[nc] - h0) >= min_cliff:
                            adj_cliff = True
                            break
                    if adj_cliff:
                        break
                has_cliff[rr][cc] = adj_cliff
        self.has_cliff_mask = has_cliff
        self._elevation_contours = {}
        self._elevation_chunk_cache = {}
        self._elevation_dirty_chunks = set()
        self._build_all_elevation_contours()

    def get_land_elevation(self, x, y):
        """Return integer land elevation (0..3) at world coordinates (x, y)."""
        if not self.terrain_height:
            return 0
        cs = self.elev_cell_size
        col = max(0, min(self.elev_cols - 1, int(x // cs)))
        row = max(0, min(self.elev_rows - 1, int(y // cs)))
        return self.terrain_height[row][col]

    def get_smooth_elevation(self, x, y):
        """Return smoothly bilinearly interpolated land elevation (0.0..3.0) with no square grid steps."""
        th = self.terrain_height
        if not th:
            return 0.0
        cs = self.elev_cell_size
        fx = max(0.0, min(float(self.elev_cols - 1), float(x) / cs - 0.5))
        fy = max(0.0, min(float(self.elev_rows - 1), float(y) / cs - 0.5))
        c0 = int(fx)
        r0 = int(fy)
        c1 = min(self.elev_cols - 1, c0 + 1)
        r1 = min(self.elev_rows - 1, r0 + 1)
        tx = fx - c0
        ty = fy - r0
        row0 = th[r0]
        row1 = th[r1]
        h0 = row0[c0] + (row0[c1] - row0[c0]) * tx
        h1 = row1[c0] + (row1[c1] - row1[c0]) * tx
        return h0 + (h1 - h0) * ty

    def get_terrain_elevation(self, x, y):
        """Return full terrain elevation (-2..3): -2 deep lakes/river pools, -1 shallow river/pools, 0..3 land."""
        rv = self.river
        if rv._min_y <= y <= rv._max_y:
            ry_top, ry_bot = rv.bounds_at(x)
            if ry_top <= y <= ry_bot:
                return -2 if rv.water_depth_type(x) == 'deep' else -1
        for wh, x0, x1, y0, y1 in (self._water_hole_boxes or ()):
            if x0 <= x <= x1 and y0 <= y <= y1:
                if (wh.w * wh.h) >= 7200:
                    return -2
                return -1
        return self.get_land_elevation(x, y)

    def get_entity_elevation(self, entity):
        """Return effective elevation (-2..5) of an animal or entity considering tunnels, trees, rocks, and flight."""
        if entity is None:
            return 0.0
        x = float(getattr(entity, 'x', 0.0))
        y = float(getattr(entity, 'y', 0.0))
        sp = getattr(entity, 'species', None)
        if sp == 'fish' or getattr(entity, 'underwater', False):
            return float(self.get_terrain_elevation(x, y))
        if getattr(entity, 'underground_mode', False) and getattr(entity, 'active_burrow', None) is not None:
            b = entity.active_burrow
            base_e = getattr(b, 'base_elevation', self.get_land_elevation(b.x, b.y))
            d_off = getattr(entity, 'burrow_depth', -1)
            return float(max(config.ELEVATION_MIN, base_e + d_off))
        if getattr(entity, 'in_burrow', False) and getattr(entity, 'home_burrow', None) is not None:
            hb = entity.home_burrow
            base_e = getattr(hb, 'base_elevation', self.get_land_elevation(hb.x, hb.y))
            return float(max(config.ELEVATION_MIN, base_e - 1))
        if getattr(entity, 'flying', False):
            fe = getattr(entity, 'flight_elevation', None)
            if fe is not None:
                return float(max(config.ELEVATION_MIN, min(config.ELEVATION_MAX, fe)))
            return float(min(config.ELEVATION_MAX, self.get_land_elevation(x, y) + 1.0))
        in_t = getattr(entity, 'in_tree', None) or getattr(entity, 'climbing_tree', None)
        if in_t is not None:
            t_lvl = max(1, int(getattr(entity, 'tree_level', getattr(in_t, 'levels', 1))))
            return float(min(config.ELEVATION_MAX, self.get_land_elevation(in_t.x, in_t.y) + t_lvl))
        if getattr(entity, 'on_cliff', None) is not None or getattr(entity, 'sunning_rock', None) is not None:
            return float(min(config.ELEVATION_MAX, self.get_land_elevation(x, y) + 1))
        if getattr(entity, 'in_cave', None) is not None:
            return float(getattr(entity.in_cave, 'elevation', self.get_land_elevation(x, y)))
        return float(self.get_land_elevation(x, y))

    def elevation_vision_mult(self, viewer_elev, target_x, target_y, target_elev=None):
        """Return vision multiplier (>1 looking downhill, <1 looking toward higher ground)."""
        t_elev = self.get_land_elevation(target_x, target_y) if target_elev is None else float(target_elev)
        diff = t_elev - float(viewer_elev)
        if diff > 0.15:
            return max(0.32, 1.0 - diff * float(getattr(config, 'ELEV_VISION_UPHILL_PENALTY', 0.28)))
        if diff < -0.15:
            return min(1.65, 1.0 + (-diff) * float(getattr(config, 'ELEV_VISION_DOWNHILL_BONUS', 0.22)))
        return 1.0

    def _init_caves(self, count):
        """Place natural enterable caves along elevated slope faces (9 on large map, 2 on base)."""
        self.caves = []
        if not self.terrain_height or count <= 0:
            return
        cs = self.elev_cell_size
        candidates = []
        for r in range(1, self.elev_rows - 1):
            for c in range(1, self.elev_cols - 1):
                h = self.terrain_height[r][c]
                if h < 1:
                    continue
                for dr, dc in ((1, 0), (0, 1), (0, -1), (-1, 0)):
                    nh = self.terrain_height[r + dr][c + dc]
                    if nh < h:
                        cx = (c + 0.5) * cs
                        cy = (r + 0.5) * cs
                        ex = cx + dc * cs * 0.42
                        ey = cy + dr * cs * 0.42
                        if self.in_river(ex, ey) or self.in_water(ex, ey):
                            continue
                        candidates.append((h - nh == 1, cx, cy, ex, ey, h, (float(dc), float(dr))))
                        break
        # Prefer gentle slope mouths first, then cliff-foot caves
        candidates.sort(key=lambda item: (0 if item[0] else 1, ((item[1] * 31 + item[2] * 17 + self._elev_seed) % 997)))
        min_sep = 240.0 if self.biomes_enabled else 160.0
        min_sep_sq = min_sep * min_sep
        for _slope_pref, cx, cy, ex, ey, elev, sdir in candidates:
            if len(self.caves) >= count:
                break
            if any((cv.x - cx) ** 2 + (cv.y - cy) ** 2 < min_sep_sq for cv in self.caves):
                continue
            self.caves.append(Cave(cx, cy, ex, ey, elevation=elev, slope_dir=sdir))

    def _init_mountain_streams(self, count):
        """Generate mountain spring pools, downhill streams, and cliff waterfalls on elevated terrain."""
        self.mountain_streams = []
        self.waterfalls = []
        if not self.terrain_height or count <= 0:
            return
        cs = self.elev_cell_size
        sources = []
        for r in range(2, self.elev_rows - 2):
            for c in range(2, self.elev_cols - 2):
                h = self.terrain_height[r][c]
                if h >= 2:
                    cx, cy = (c + 0.5) * cs, (r + 0.5) * cs
                    if not self.in_river(cx, cy) and not self.in_water(cx, cy):
                        sources.append((h, r, c))
        if not sources:
            for r in range(2, self.elev_rows - 2):
                for c in range(2, self.elev_cols - 2):
                    h = self.terrain_height[r][c]
                    if h >= 1:
                        cx, cy = (c + 0.5) * cs, (r + 0.5) * cs
                        if not self.in_river(cx, cy) and not self.in_water(cx, cy):
                            sources.append((h, r, c))
        sources.sort(key=lambda item: (-item[0], ((item[2] * 53 + item[1] * 97 + self._elev_seed) % 1009)))
        min_sp_sq = (220.0 if self.biomes_enabled else 140.0) ** 2
        picked_origins = []
        for _h, sr, sc in sources:
            if len(self.mountain_streams) >= count:
                break
            sx, sy = (sc + 0.5) * cs, (sr + 0.5) * cs
            if any((ox - sx) ** 2 + (oy - sy) ** 2 < min_sp_sq for ox, oy in picked_origins):
                continue
            # Trace steepest descent downhill to elevation 0 (or river)
            pts = [(sx, sy, self.terrain_height[sr][sc])]
            wfalls = []
            visited = {(sr, sc)}
            cr, cc = sr, sc
            for _step in range(18):
                cur_h = self.terrain_height[cr][cc]
                if cur_h <= 0:
                    break
                best_nb = None
                best_nh = cur_h
                for dr, dc in ((1, 0), (0, 1), (0, -1), (-1, 0), (1, 1), (1, -1)):
                    nr, nc = cr + dr, cc + dc
                    if 0 <= nr < self.elev_rows and 0 <= nc < self.elev_cols and (nr, nc) not in visited:
                        nh = self.terrain_height[nr][nc]
                        if nh < best_nh or (best_nb is None and nh <= cur_h):
                            best_nh = nh
                            best_nb = (nr, nc)
                if best_nb is None:
                    break
                nr, nc = best_nb
                visited.add((nr, nc))
                px = (nc + 0.5) * cs + (((nr * 37 + nc * 19) % 15) - 7)
                py = (nr + 0.5) * cs + (((nr * 13 + nc * 41) % 15) - 7)
                if cur_h - best_nh >= config.ELEV_CLIFF_JUMP_MIN:
                    prev_x, prev_y, _ = pts[-1]
                    d_len = max(1.0, hypot(px - prev_x, py - prev_y))
                    wf = Waterfall(
                        (prev_x + px) * 0.5, (prev_y + py) * 0.5,
                        cur_h, best_nh, (px - prev_x) / d_len, (py - prev_y) / d_len,
                    )
                    wfalls.append(wf)
                    self.waterfalls.append(wf)
                pts.append((px, py, best_nh))
                cr, cc = nr, nc
                if best_nh <= 0:
                    break
            if len(pts) >= 2:
                picked_origins.append((sx, sy))
                # Create small clear spring pool at top of mountain stream so mountain wildlife can drink
                pool = WaterHole(int(round(sx)), int(round(sy)), random.randint(36, 48), random.randint(36, 48), is_swamp=False)
                self.mountain_pools.append(pool)
                ms = MountainStream(pts, width=11.0, waterfalls=wfalls)
                self.mountain_streams.append(ms)
        self._water_hole_boxes = [
            (wh, wh.x - wh.w // 2, wh.x + wh.w // 2, wh.y - wh.h // 2, wh.y + wh.h // 2)
            for wh in self.water_holes
        ]

    # -----------------------------------------------------------------
    # Hand-Illustrated Elevation Contour Extraction & Cached Surface Rendering
    # -----------------------------------------------------------------

    def _build_all_elevation_contours(self):
        self._elevation_contours = {}
        for tier in (1, 2, 3):
            self._elevation_contours[tier] = self._extract_elevation_contours(tier)

    def _extract_elevation_contours(self, tier):
        """Extract organically smoothed closed Marching Squares contour polygons for height >= tier."""
        rows, cols, cs = self.elev_rows, self.elev_cols, float(self.elev_cell_size)
        if rows <= 0 or cols <= 0:
            return []
        th = self.terrain_height

        def _val(vr, vc):
            # Sample cell corners padded with 0 outside map bounds so all plateaus form closed loops
            if 0 <= vr < rows and 0 <= vc < cols:
                return 1 if th[vr][vc] >= tier else 0
            return 0

        segs = {}
        # March over expanded cell grid (-1..rows-1, -1..cols-1) so boundary plateaus wrap cleanly
        for r in range(-1, rows):
            y_t = r * cs
            y_b = (r + 1) * cs
            y_m = (r + 0.5) * cs
            for c in range(-1, cols):
                tl = _val(r, c)
                tr = _val(r, c + 1)
                br = _val(r + 1, c + 1)
                bl = _val(r + 1, c)
                code = (tl << 3) | (tr << 2) | (br << 1) | bl
                if code == 0 or code == 15:
                    continue
                x_l = c * cs
                x_r = (c + 1) * cs
                x_m = (c + 0.5) * cs
                top = (x_m, y_t)
                right = (x_r, y_m)
                bottom = (x_m, y_b)
                left = (x_l, y_m)
                # Clockwise winding around higher ground (interior always on RIGHT of p0->p1)
                if code == 1:
                    pairs = ((left, bottom),)
                elif code == 2:
                    pairs = ((bottom, right),)
                elif code == 3:
                    pairs = ((left, right),)
                elif code == 4:
                    pairs = ((right, top),)
                elif code == 5:
                    pairs = ((right, top), (left, bottom))
                elif code == 6:
                    pairs = ((bottom, top),)
                elif code == 7:
                    pairs = ((left, top),)
                elif code == 8:
                    pairs = ((top, left),)
                elif code == 9:
                    pairs = ((top, bottom),)
                elif code == 10:
                    pairs = ((top, left), (bottom, right))
                elif code == 11:
                    pairs = ((top, right),)
                elif code == 12:
                    pairs = ((right, left),)
                elif code == 13:
                    pairs = ((right, bottom),)
                elif code == 14:
                    pairs = ((bottom, left),)
                else:
                    pairs = ()
                for p0, p1 in pairs:
                    k0 = (round(p0[0], 1), round(p0[1], 1))
                    k1 = (round(p1[0], 1), round(p1[1], 1))
                    if k0 != k1:
                        segs.setdefault(k0, []).append(k1)

        # Stitch directed segments into closed loops
        loops = []
        while segs:
            start = next(iter(segs))
            loop = [start]
            cur = start
            for _ in range(8000):
                nxts = segs.get(cur)
                if not nxts:
                    break
                nxt = nxts.pop(0)
                if not nxts:
                    del segs[cur]
                if nxt == start:
                    break
                loop.append(nxt)
                cur = nxt
            if len(loop) >= 3:
                loops.append(self._smooth_contour_loop(loop, tier, cs))
        return loops

    def _smooth_contour_loop(self, loop, tier, cs):
        """Subdivide + apply deterministic organic midpoint noise + Chaikin smooth so hills never snap to grid angles."""
        n = len(loop)
        seed_base = self._elev_seed + tier * 7919
        sub = []
        amp = cs * 0.14
        max_w = float(config.SCREEN_WIDTH)
        max_h = float(config.SCREEN_HEIGHT)
        for i in range(n):
            p0 = loop[i]
            p1 = loop[(i + 1) % n]
            sub.append(p0)
            mx = 0.5 * (p0[0] + p1[0])
            my = 0.5 * (p0[1] + p1[1])
            dx = p1[0] - p0[0]
            dy = p1[1] - p0[1]
            L = hypot(dx, dy)
            if L > 4.0:
                h_hash = sin(mx * 0.043 + my * 0.037 + seed_base) * 43758.5453
                frac = (h_hash - int(h_hash))
                off = (frac * 2.0 - 1.0) * amp
                nx, ny = dy / L, -dx / L
                mx += nx * off
                my += ny * off
            sub.append((mx, my))

        # Two Chaikin passes for smooth organic curves
        pts = sub
        for _ in range(2):
            m = len(pts)
            nxt = []
            for i in range(m):
                a = pts[i]
                b = pts[(i + 1) % m]
                p_q = (0.75 * a[0] + 0.25 * b[0], 0.75 * a[1] + 0.25 * b[1])
                p_r = (0.25 * a[0] + 0.75 * b[0], 0.25 * a[1] + 0.75 * b[1])
                nxt.append((max(0.0, min(max_w, p_q[0])), max(0.0, min(max_h, p_q[1]))))
                nxt.append((max(0.0, min(max_w, p_r[0])), max(0.0, min(max_h, p_r[1]))))
            pts = nxt

        # Precompute bounding box + edge classification (gap == 1 slope vs gap >= 2 cliff)
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        edges = []
        m = len(pts)
        for i in range(m):
            a = pts[i]
            b = pts[(i + 1) % m]
            dx = b[0] - a[0]
            dy = b[1] - a[1]
            L = hypot(dx, dy)
            if L < 1.5:
                continue
            nx, ny = dy / L, -dx / L  # outward downhill normal
            mx, my = 0.5 * (a[0] + b[0]), 0.5 * (a[1] + b[1])
            low_h = self.get_land_elevation(mx + nx * 18.0, my + ny * 18.0)
            gap = max(1, tier - low_h)
            edges.append((a[0], a[1], b[0], b[1], nx, ny, gap))
        return {
            'points': pts,
            'bbox': (min(xs), min(ys), max(xs), max(ys)),
            'edges': edges,
        }

    def invalidate_elevation_chunk(self, x, y, radius=64.0):
        """Mark cached elevation terrain chunks around (x, y) dirty for selective local redraw."""
        cs = self._elev_chunk_size
        cx0 = max(0, int((x - radius) // cs))
        cx1 = int((x + radius) // cs)
        cy0 = max(0, int((y - radius) // cs))
        cy1 = int((y + radius) // cs)
        for cx in range(cx0, cx1 + 1):
            for cy in range(cy0, cy1 + 1):
                self._elevation_dirty_chunks.add((cx, cy))
                for season in ("spring", "summer", "fall", "winter"):
                    self._elevation_chunk_cache.pop((season, cx, cy), None)

    def _get_or_build_elevation_chunk(self, season, cx, cy):
        """Render or return cached 512x512 hand-illustrated terrain elevation chunk for (season, cx, cy)."""
        key = (season, cx, cy)
        cached = self._elevation_chunk_cache.get(key)
        if cached is not None and (cx, cy) not in self._elevation_dirty_chunks:
            return cached
        self._elevation_dirty_chunks.discard((cx, cy))

        cs = self._elev_chunk_size
        ox = cx * cs
        oy = cy * cs
        w = min(cs, max(1, config.SCREEN_WIDTH - ox))
        h = min(cs, max(1, config.SCREEN_HEIGHT - oy))
        surf = pygame.Surface((w, h), pygame.SRCALPHA)

        margin = 52.0
        bx0, by0, bx1, by1 = ox - margin, oy - margin, ox + w + margin, oy + h + margin
        tier_pal = getattr(config, 'ELEV_TIER_COLORS', {}).get(season, {})
        wisp_col = getattr(config, 'ELEV_SLOPE_WISP_COLOR', (74, 82, 62, 72))
        dash_col = getattr(config, 'ELEV_SLOPE_DASH_COLOR', (56, 64, 44, 112))
        sun_rgb = getattr(config, 'ELEV_HILL_SUN_COLOR', (242, 236, 198))
        shd_rgb = getattr(config, 'ELEV_HILL_SHADE_COLOR', (34, 46, 36))
        c_sun_col = getattr(config, 'ELEV_CONTOUR_SUN_COLOR', (232, 226, 192, 115))
        c_shd_col = getattr(config, 'ELEV_CONTOUR_SHADE_COLOR', (44, 54, 42, 125))
        hach_col = getattr(config, 'ELEV_HACHURE_COLOR', (46, 56, 42, 138))
        rim_col = getattr(config, 'ELEV_CLIFF_TOP_RIM', (232, 222, 198, 215))
        rock_l = getattr(config, 'ELEV_CLIFF_ROCK_LIGHT', (146, 136, 122, 238))
        rock_m = getattr(config, 'ELEV_CLIFF_ROCK_MID', (108, 100, 90, 242))
        rock_d = getattr(config, 'ELEV_CLIFF_ROCK_DARK', (72, 66, 62, 246))
        crack_col = getattr(config, 'ELEV_CLIFF_CRACK', (36, 32, 30, 210))
        sh_col = getattr(config, 'ELEV_CLIFF_SHADOW', (14, 18, 14))

        for tier in (1, 2, 3):
            loops = self._elevation_contours.get(tier, ())
            fill_col = tier_pal.get(tier, (128, 134, 118, 60))
            for item in loops:
                lx0, ly0, lx1, ly1 = item['bbox']
                if lx1 < bx0 or lx0 > bx1 or ly1 < by0 or ly0 > by1:
                    continue
                edges = item['edges']
                pts_local = [(int(round(px - ox)), int(round(py - oy))) for px, py in item['points']]

                # 1. Directional NW hillshading + soft alpha-feathered slope skirt (1-tier transitions, NO hard border)
                for sk_dist, alpha_scale in ((20.0, 0.26), (12.0, 0.42), (6.0, 0.58)):
                    w_sk = max(5, int(round(sk_dist * 0.72)))
                    a_sk = max(12, int(round(fill_col[3] * alpha_scale)))
                    for ax, ay, bx, by, nx, ny, gap in edges:
                        if gap == 1:
                            lit = (-0.707 * nx) + (-0.707 * ny)
                            if lit > 0.10:
                                t_l = min(0.32, lit * 0.30)
                                sk_c = (
                                    int(fill_col[0] * (1.0 - t_l) + sun_rgb[0] * t_l),
                                    int(fill_col[1] * (1.0 - t_l) + sun_rgb[1] * t_l),
                                    int(fill_col[2] * (1.0 - t_l) + sun_rgb[2] * t_l),
                                    a_sk,
                                )
                            elif lit < -0.10:
                                t_l = min(0.36, (-lit) * 0.34)
                                sk_c = (
                                    int(fill_col[0] * (1.0 - t_l) + shd_rgb[0] * t_l),
                                    int(fill_col[1] * (1.0 - t_l) + shd_rgb[1] * t_l),
                                    int(fill_col[2] * (1.0 - t_l) + shd_rgb[2] * t_l),
                                    a_sk,
                                )
                            else:
                                sk_c = (fill_col[0], fill_col[1], fill_col[2], a_sk)
                            p0 = (int(round(ax + nx * sk_dist * 0.5 - ox)), int(round(ay + ny * sk_dist * 0.5 - oy)))
                            p1 = (int(round(bx + nx * sk_dist * 0.5 - ox)), int(round(by + ny * sk_dist * 0.5 - oy)))
                            pygame.draw.line(surf, sk_c, p0, p1, w_sk)

                # 2. Layered anti-aliased plateau fill
                if len(pts_local) >= 3:
                    pygame.draw.polygon(surf, fill_col, pts_local)

                # 3. Directional contour highlight/shadow + uphill rim & downhill hachure ticks
                for idx_e, (ax, ay, bx, by, nx, ny, gap) in enumerate(edges):
                    if gap != 1:
                        continue
                    lit = (-0.707 * nx) + (-0.707 * ny)
                    p0_c = (int(round(ax - ox)), int(round(ay - oy)))
                    p1_c = (int(round(bx - ox)), int(round(by - oy)))
                    c_line = c_sun_col if lit > 0.12 else (c_shd_col if lit < -0.12 else wisp_col)
                    pygame.draw.line(surf, c_line, p0_c, p1_c, 1)
                    if lit > 0.18:
                        hi0 = (int(round(ax - nx * 4.5 - ox)), int(round(ay - ny * 4.5 - oy)))
                        hi1 = (int(round(bx - nx * 4.5 - ox)), int(round(by - ny * 4.5 - oy)))
                        pygame.draw.line(surf, c_sun_col, hi0, hi1, 2)
                    if idx_e % 2 == 0:
                        wi0 = (int(round(ax - nx * 7.0 - ox)), int(round(ay - ny * 7.0 - oy)))
                        wi1 = (int(round(bx - nx * 7.0 - ox)), int(round(by - ny * 7.0 - oy)))
                        pygame.draw.line(surf, wisp_col, wi0, wi1, 1)
                    if idx_e % 2 == 0:
                        mx = 0.5 * (ax + bx) - ox
                        my = 0.5 * (ay + by) - oy
                        # Tapered downhill hachure tick: thicker root on high ground, thin tail downhill
                        pygame.draw.line(
                            surf, hach_col,
                            (int(round(mx)), int(round(my))),
                            (int(round(mx + nx * 6.0)), int(round(my + ny * 6.0))),
                            2,
                        )
                        pygame.draw.line(
                            surf, dash_col,
                            (int(round(mx + nx * 5.0)), int(round(my + ny * 5.0))),
                            (int(round(mx + nx * 11.5)), int(round(my + ny * 11.5))),
                            1,
                        )

                # 4. Extruded 2.5D cliff faces (2+ tier drops): cast shadow, jagged rock facets, cracks & sunlit top rim
                for idx_e, (ax, ay, bx, by, nx, ny, gap) in enumerate(edges):
                    if gap < 2:
                        continue
                    wall_h = 16.0 + 6.0 * min(2, gap - 2)
                    ex_dx = nx * 6.0
                    ex_dy = max(wall_h * 0.75, ny * wall_h)
                    # Ground cast shadow extending below cliff foot
                    sh_poly = [
                        (int(round(ax + ex_dx - ox)), int(round(ay + ex_dy - oy))),
                        (int(round(bx + ex_dx - ox)), int(round(by + ex_dy - oy))),
                        (int(round(bx + ex_dx * 1.8 - ox)), int(round(by + ex_dy + 13.0 - oy))),
                        (int(round(ax + ex_dx * 1.8 - ox)), int(round(ay + ex_dy + 13.0 - oy))),
                    ]
                    pygame.draw.polygon(surf, (*sh_col, 46), sh_poly)
                    # Extruded rocky body with overlapping faceted stone tones
                    base_col = rock_m if (idx_e % 2 == 0) else rock_d
                    mid_x = 0.5 * (ax + bx)
                    mid_y = 0.5 * (ay + by)
                    jag = ((int(mid_x * 13 + mid_y * 7) % 7) - 3) * 1.2
                    wall_poly = [
                        (int(round(ax - ox)), int(round(ay - oy))),
                        (int(round(bx - ox)), int(round(by - oy))),
                        (int(round(bx + ex_dx - ox)), int(round(by + ex_dy - oy))),
                        (int(round(mid_x + ex_dx + jag - ox)), int(round(mid_y + ex_dy + 2.0 - oy))),
                        (int(round(ax + ex_dx - ox)), int(round(ay + ex_dy - oy))),
                    ]
                    pygame.draw.polygon(surf, base_col, wall_poly)
                    # Lighter angled rock facet overlay
                    facet_poly = [
                        (int(round(ax - ox)), int(round(ay - oy))),
                        (int(round(mid_x - ox)), int(round(mid_y - oy))),
                        (int(round(mid_x + ex_dx * 0.7 - ox)), int(round(mid_y + ex_dy * 0.72 - oy))),
                        (int(round(ax + ex_dx * 0.85 - ox)), int(round(ay + ex_dy * 0.58 - oy))),
                    ]
                    pygame.draw.polygon(surf, rock_l, facet_poly)
                    # Irregular crack striation down the cliff wall
                    c_start = (int(round(mid_x - ox)), int(round(mid_y + 1.0 - oy)))
                    c_mid = (int(round(mid_x + ex_dx * 0.45 + jag * 0.5 - ox)), int(round(mid_y + ex_dy * 0.5 - oy)))
                    c_end = (int(round(mid_x + ex_dx * 0.9 - ox)), int(round(mid_y + ex_dy * 0.95 - oy)))
                    pygame.draw.lines(surf, crack_col, False, [c_start, c_mid, c_end], 1)
                    # Thin bright sunlit ridge highlight along top cliff lip
                    pygame.draw.line(
                        surf, rim_col,
                        (int(round(ax - ox)), int(round(ay - oy))),
                        (int(round(bx - ox)), int(round(by - oy))),
                        2,
                    )

        # Draw static mountain stream channels directly into chunk cache
        stream_col = (162, 212, 228, 175) if season == "winter" else (48, 152, 224, 195)
        bank_col = (64, 96, 78, 110)
        for st in getattr(self, 'mountain_streams', ()):
            if getattr(st, 'dead', False) or len(st.points) < 2:
                continue
            pts_s = [(int(round(pt[0] - ox)), int(round(pt[1] - oy))) for pt in st.points]
            if any(-30 <= px <= w + 30 and -30 <= py <= h + 30 for px, py in pts_s):
                w_st = max(4, int(round(st.width)))
                pygame.draw.lines(surf, bank_col, False, pts_s, w_st + 4)
                pygame.draw.lines(surf, stream_col, False, pts_s, w_st)

        if pygame.display.get_surface() is not None:
            surf = surf.convert_alpha()
        self._elevation_chunk_cache[key] = surf
        return surf

    def render_elevation_onto(self, surface, season):
        """Blit all cached static terrain elevation chunks for `season` onto full-map surface."""
        if not self.terrain_height or surface is None:
            return
        cs = self._elev_chunk_size
        n_cx = (config.SCREEN_WIDTH + cs - 1) // cs
        n_cy = (config.SCREEN_HEIGHT + cs - 1) // cs
        for cy in range(n_cy):
            oy = cy * cs
            for cx in range(n_cx):
                chunk = self._get_or_build_elevation_chunk(season, cx, cy)
                surface.blit(chunk, (cx * cs, oy))
    def in_river(self, x, y):
        """Return True whenever (x, y) is inside the river channel (even under winter surface ice)."""
        ry_top, ry_bot = self.river.bounds_at(x)
        return ry_top <= y <= ry_bot

    def is_frozen_water(self, x, y):
        """Return True in winter when (x, y) is walkable ice over calm river or a frozen water hole."""
        rv = self.river
        if rv._min_y <= y <= rv._max_y:
            ry_top, ry_bot = rv.bounds_at(x)
            if ry_top <= y <= ry_bot:
                return self.season == "winter" and rv.is_frozen_at(x, self.season)
        boxes = getattr(self, '_water_hole_boxes', None)
        if boxes is not None and len(boxes) == len(self.water_holes):
            for wh, x0, x1, y0, y1 in boxes:
                if wh.frozen and x0 <= x <= x1 and y0 <= y <= y1:
                    return True
            return False
        for wh in self.water_holes:
            if wh.frozen and (wh.x - wh.w // 2) <= x <= (wh.x + wh.w // 2) and (wh.y - wh.h // 2) <= y <= (wh.y + wh.h // 2):
                return True
        return False

    def _rebuild_landmark_cells(self):
        self._landmark_cell_sig = (len(self.cliff_ledges), len(self.salt_licks), len(self.bramble_thickets))
        cells = {}
        cs = 150.0
        for slot, seq in ((0, self.cliff_ledges), (1, self.salt_licks), (2, self.bramble_thickets)):
            for lm in seq:
                if lm.dead:
                    continue
                pad = lm.radius + 36.0
                cx0 = int((lm.x - pad) // cs)
                cx1 = int((lm.x + pad) // cs)
                cy0 = int((lm.y - pad) // cs)
                cy1 = int((lm.y + pad) // cs)
                for cx in range(cx0, cx1 + 1):
                    for cy in range(cy0, cy1 + 1):
                        key = (cx, cy)
                        bucket = cells.get(key)
                        if bucket is None:
                            bucket = ([], [], [])
                            cells[key] = bucket
                        bucket[slot].append(lm)
        self._landmark_cells = cells

    def in_water(self, x, y):
        """Return True for liquid (unfrozen) river rapids, liquid river stretches, and unfrozen ponds."""
        rv = self.river
        if rv._min_y <= y <= rv._max_y:
            ry_top, ry_bot = rv.bounds_at(x)
            if ry_top <= y <= ry_bot:
                return not rv.is_frozen_at(x, self.season)
        boxes = self._water_hole_boxes
        if boxes is not None and len(boxes) == len(self.water_holes):
            for wh, x0, x1, y0, y1 in boxes:
                if not wh.frozen and x0 <= x <= x1 and y0 <= y <= y1:
                    return True
            return False
        for wh in self.water_holes:
            if not wh.frozen:
                if (wh.x - wh.w//2) <= x <= (wh.x + wh.w//2) and (wh.y - wh.h//2) <= y <= (wh.y + wh.h//2):
                    return True
        return False

    def update(self):
        self.river.sync_lut(force=True)
        self.total_tick += 1
        self.season_tick += 1
        season_length = (
            config.INITIAL_HERBIVORE_SEASON_TICKS
            if self.initial_season
            else config.SEASON_LENGTH
        )
        if self.season_tick >= season_length:
            self.season_tick = 0
            self._advance_season()
            self.initial_season = False
        elif self.season_tick % config.FULL_DAY_LENGTH == 0:
            for tree in self.trees:
                if not tree.dead:
                    tree.grow_nuts(self.season, amount=0)
            for g in self.grass_patches:
                g.regrow(self.season)

        self._update_weather()
        if self.sound_events:
            now_t = self.total_tick
            self.sound_events = [ev for ev in self.sound_events if (now_t - ev.created_tick) < ev.duration]
        if self.total_tick % 30 == 0:
            self._prune_tracks()
        if self.total_tick % 60 == 0:
            self._sweep_lazy_state()

        snow_melting = (self.season == "spring" and self.weather != "snow" and self.snow_depth > 0.005)
        for dam in self.beaver_dams:
            dam.update(self.season, self.weather, self.river_swell, snow_melting=snow_melting)
            if dam.stage == "complete" and getattr(self.river, 'has_end_lakes', False):
                self.river.ensure_rocks_for_dam(dam)
                did = id(dam)
                if did not in self._dam_seagrass_ids:
                    self._dam_seagrass_ids.add(did)
                    for _ in range(3):
                        sx = max(self.river.left_pond_end_x + 40.0, dam.x - random.uniform(38.0, 180.0))
                        ty, by = self.river.bounds_at(sx)
                        sy = random.uniform(ty + 14.0, max(ty + 15.0, by - 14.0))
                        self.seagrass_patches.append(SeagrassPatch(sx, sy))
        self.beaver_dams[:] = [d for d in self.beaver_dams if not getattr(d, 'dead', False)]
        self.river.sync_lut(force=True)
        for sg in self.seagrass_patches:
            sg.update(self.season)

        for burrow in self.burrows:
            burrow.update(self)
        for fburrow in self.fox_burrows:
            fburrow.update(self)
        if self.nests:
            active_brood_nests = {
                e.nest for e in self.eggs
                if not getattr(e, 'dead', True) and getattr(e, 'nest', None) is not None
            }
            for nest in self.nests:
                nest.update(self, active_brood_nests=active_brood_nests)
        if self.nests:
            kept_n = []
            for nest in self.nests:
                if getattr(nest, 'dead', False):
                    if nest.owner_female and getattr(nest.owner_female, 'home_nest', None) is nest:
                        nest.owner_female.home_nest = None
                    if nest.owner_male and getattr(nest.owner_male, 'home_nest', None) is nest:
                        nest.owner_male.home_nest = None
                else:
                    kept_n.append(nest)
            self.nests[:] = kept_n
        for drey in self.squirrel_dreys:
            drey.update(self)
        if self.squirrel_dreys:
            kept_d = []
            for d in self.squirrel_dreys:
                if getattr(d, 'dead', False):
                    own = getattr(d, 'owner', None)
                    if own is not None and getattr(own, 'home_drey', None) is d:
                        own.home_drey = None
                else:
                    kept_d.append(d)
            self.squirrel_dreys[:] = kept_d

        for hs in self.honey_scraps:
            hs.update(self)
        if self.honey_scraps:
            self.honey_scraps[:] = [hs for hs in self.honey_scraps if not hs.dead]
        for ant in self.shed_antlers:
            ant.update(self)
        if self.shed_antlers:
            self.shed_antlers[:] = [a for a in self.shed_antlers if not a.dead]
        for sf in self.shed_furs:
            sf.update(self)
        if self.shed_furs:
            self.shed_furs[:] = [f for f in self.shed_furs if not f.dead]
        if self.beehives:
            for bh in self.beehives:
                if bh.tree is None or getattr(bh.tree, 'dead', True):
                    bh.dead = True
            for bh in self.beehives:
                if bh.dead and bh.tree is not None and getattr(bh.tree, 'beehive', None) is bh:
                    bh.tree.beehive = None
            self.beehives[:] = [h for h in self.beehives if not h.dead]

        # Update plants
        for tree in self.trees:
            tree.update(self)
        for bush in self.bushes:
            bush.update(self)
        for carcass in self.carcasses:
            carcass.update()
        for egg in self.eggs:
            egg.update()
            if egg.dead and egg.species == 'fish' and len(egg.parents) < 2:
                if egg.parents:
                    egg.parents[0].pregnant = False
            elif egg.dead and len(egg.parents) == 2:
                import animals
                if egg.species == 'fish':
                    baby = animals.Fish(egg.x, egg.y, parents=egg.parents)
                    egg.parents[0].pregnant = False
                elif egg.species == 'snake':
                    inferred_den = getattr(egg, 'home_den', None)
                    if inferred_den is None and egg.parents:
                        inferred_den = getattr(egg.parents[0], 'home_den', None)
                    baby = animals.Snake(egg.x, egg.y, parents=egg.parents, home_den=inferred_den)
                elif egg.species == 'sparrow':
                    if getattr(egg, 'nest', None) is not None:
                        egg.nest.eggs_hatched = True
                    baby = animals.Sparrow(
                        egg.x,
                        egg.y,
                        parents=egg.parents,
                        start_flying=False,
                        nest=getattr(egg, 'nest', None),
                    )
                elif egg.species == 'hawk':
                    if getattr(egg, 'nest', None) is not None:
                        egg.nest.eggs_hatched = True
                    baby = animals.Hawk(
                        egg.x,
                        egg.y,
                        parents=egg.parents,
                        start_flying=False,
                        nest=getattr(egg, 'nest', None),
                    )
                elif egg.species == 'vulture':
                    if getattr(egg, 'nest', None) is not None:
                        egg.nest.eggs_hatched = True
                    baby = animals.Vulture(
                        egg.x,
                        egg.y,
                        parents=egg.parents,
                        start_flying=False,
                        nest=getattr(egg, 'nest', None),
                    )
                else:
                    continue
                baby.mutate()
                for parent in egg.parents:
                    if getattr(parent, 'gender', None) == 'female':
                        parent.pregnant = False
                if not hasattr(self, 'hatched_animals'):
                    self.hatched_animals = []
                self.hatched_animals.append(baby)


        self.trees = [t for t in self.trees if not t.dead]
        self.mega_trees = [t for t in self.mega_trees if not t.dead]
        self.carcasses = [c for c in self.carcasses if not c.dead]
        self.bushes = [b for b in self.bushes if not b.dead]
        self.bramble_thickets = [b for b in self.bramble_thickets if not b.dead]
        self.burrows = [b for b in self.burrows if not getattr(b, 'dead', False)]
        self.nests = [n for n in self.nests if not getattr(n, 'dead', False) and not getattr(n, 'is_anchor_dead', False)]
        self.fox_burrows = [b for b in self.fox_burrows if not b.dead]

        # Cleanup ghost eggs in trees that died
        valid_nests = set(self.nests)
        valid_nest_coords = set((n.x, n.y) for n in self.nests)
        kept_eggs = []
        for e in self.eggs:
            if e.species in ['sparrow', 'hawk', 'vulture']:
                egg_valid = (
                    (e.nest in valid_nests)
                    if getattr(e, 'nest', None) is not None
                    else ((e.x, e.y) in valid_nest_coords)
                )
                if not egg_valid:
                    for parent in e.parents:
                        if getattr(parent, 'gender', None) == 'female':
                            parent.pregnant = False
                    continue
            kept_eggs.append(e)
        self.eggs = kept_eggs

    def _advance_season(self):
        seasons = ["summer", "fall", "winter", "spring"]
        curr_idx = seasons.index(self.season)
        self.season = seasons[(curr_idx + 1) % 4]

        if self.season == "summer":
            for bush in self.bushes:
                bush.food_count = min(
                    bush.max_food,
                    bush.food_count + config.BUSH_SUMMER_GROWTH,
                )
            for g in self.grass_patches:
                g.regrow(self.season)

        elif self.season == "fall":
            # Trees plant seeds based on remaining leaves
            for tree in self.trees:
                num_seeds = tree.food_count // config.TREE_SEED_LEAF_INTERVAL
                for _ in range(num_seeds):
                    ox = random.randint(-60, 60)
                    oy = random.randint(-60, 60)
                    self.seeds.append(("tree", tree.x + ox, tree.y + oy, tree.tree_type))
            for bush in self.bushes:
                bush.food_count = min(
                    bush.max_food,
                    bush.food_count + config.BUSH_FALL_GROWTH,
                )
            for g in self.grass_patches:
                g.regrow(self.season)

        elif self.season == "winter":
            # Winter begins snow-free; snow depth rises once a blizzard triggers
            self.snow_depth = 0.0
            self.weather = "clear"
            self.weather_timer = 0
            self.weather_cooldown = random.randint(int(0.25 * config.FULL_DAY_LENGTH), int(0.65 * config.FULL_DAY_LENGTH))
            self.snow_cell_overrides.clear()
            if hasattr(self, 'snow_trail_segments'):
                self.snow_trail_segments.clear()
            # Most water holes freeze into walkable ice, leaving a few open watering pockets + river rapids
            open_left = min(2, len(self.water_holes))
            unfrozen_indices = set(random.sample(range(len(self.water_holes)), open_left)) if open_left > 0 else set()
            for idx_wh, wh in enumerate(self.water_holes):
                if idx_wh in unfrozen_indices:
                    wh.frozen = False
                elif random.random() < 0.72:
                    wh.frozen = True
            # Lower winter berry availability while preventing total mid-winter starvation
            for bush in self.bushes:
                if bush.food_count > config.BUSH_WINTER_MAX_BERRIES:
                    bush.food_count = config.BUSH_WINTER_MAX_BERRIES
                elif bush.food_count < config.BUSH_WINTER_MIN_BERRIES:
                    bush.food_count = config.BUSH_WINTER_MIN_BERRIES
            for g in self.grass_patches:
                g.regrow(self.season)

        elif self.season == "spring":
            self.year += 1
            # Trees that lost all leaves or reached max age die at the start of spring once no eggs/chicks depend on them
            for tree in self.trees:
                if (tree.food_count <= 0 or tree.age > tree.max_age) and not self.tree_has_active_brood(tree):
                    tree.dead = True
            self.trees = [t for t in self.trees if not t.dead]

            for den in self.snake_dens:
                den.eggs_laid_this_winter = False
            for b in self.boulders:
                if not getattr(b, 'dead', False) and hasattr(b, 'replenish'):
                    b.replenish()
            for cliff in getattr(self, 'cliff_ledges', ()):
                if not getattr(cliff, 'dead', False) and hasattr(cliff, 'replenish'):
                    cliff.replenish()
            self.replenish_beehives()

            # Prune dead/orphaned nests while preserving active sparrow, hawk & vulture nests across seasons
            active_egg_nests = {
                e.nest for e in self.eggs
                if e.species in ('sparrow', 'hawk', 'vulture') and not e.dead and getattr(e, 'nest', None) is not None
            }
            kept_nests = []
            for nest in self.nests:
                if getattr(nest, 'dead', False) or getattr(nest, 'is_anchor_dead', False):
                    if nest.owner_female and getattr(nest.owner_female, 'home_nest', None) is nest:
                        nest.owner_female.home_nest = None
                    if nest.owner_male and getattr(nest.owner_male, 'home_nest', None) is nest:
                        nest.owner_male.home_nest = None
                    continue
                has_live_chicks = any(not getattr(c, 'dead', True) for c in nest.chicks)
                if nest.species in ('sparrow', 'hawk', 'vulture'):
                    has_living_owner = (
                        (nest.owner_female is not None and not getattr(nest.owner_female, 'dead', True))
                        or (nest.owner_male is not None and not getattr(nest.owner_male, 'dead', True))
                    )
                    if has_living_owner or nest in active_egg_nests or has_live_chicks:
                        nest.eggs_laid_this_season = False
                        nest.eggs_hatched = False
                        kept_nests.append(nest)
                    else:
                        if nest.owner_female and getattr(nest.owner_female, 'home_nest', None) is nest:
                            nest.owner_female.home_nest = None
                        if nest.owner_male and getattr(nest.owner_male, 'home_nest', None) is nest:
                            nest.owner_male.home_nest = None
                else:
                    kept_nests.append(nest)
            self.nests = kept_nests

            # Seeds grow with carrying-capacity regulation to keep plant counts moderate and steady
            swamp_trees_count = sum(1 for t in self.trees if self.get_biome(t.x, t.y) == "swamp") if self.biomes_enabled else 0
            random.shuffle(self.seeds)
            for seed in self.seeds:
                seed_type, sx, sy = seed[:3]
                tree_type = seed[3] if len(seed) > 3 else None
                if seed_type == "tree":
                    if len(self.trees) >= config.MAX_TREES:
                        continue
                    if len(self.trees) >= config.TARGET_TREES and random.random() > 0.25:
                        continue
                    seed_biome = self.get_biome(sx, sy)
                    if seed_biome == "swamp" and swamp_trees_count >= config.SWAMP_MAX_TREES:
                        continue
                    if self.biomes_enabled and self._in_forest_clearing(sx, sy):
                        continue
                    allowed = self.allowed_tree_types_at(sx, sy)
                    if not allowed:
                        continue
                    if tree_type is not None and tree_type not in allowed:
                        continue
                    if tree_type is None:
                        tree_type = random.choice(allowed)
                    if self._can_place_plant(sx, sy, self.trees, min_spacing=20):
                        tr_rad = random.randint(20, 30) if seed_biome in ("oak_forest", "pine_forest", "mixed_forest") else random.randint(17, 23)
                        self.trees.append(Tree(sx, sy, tree_type=tree_type, radius=tr_rad))
                        if seed_biome == "swamp":
                            swamp_trees_count += 1
                elif seed_type == "bush":
                    if len(self.bushes) >= config.MAX_BUSHES:
                        continue
                    if len(self.bushes) >= config.TARGET_BUSHES and random.random() > 0.25:
                        continue
                    if self._can_place_plant(sx, sy, self.bushes, min_spacing=22):
                        self.bushes.append(Bush(sx, sy))
            self.seeds.clear()

            # Natural regrowth floor safeguard when an established plant biome drops low
            if 5 <= len(self.trees) < int(config.TARGET_TREES * 0.80):
                for _ in range(min(6, config.TARGET_TREES - len(self.trees))):
                    self._spawn_plant_spaced(Tree, self.trees, min_spacing=24)
            if 5 <= len(self.bushes) < int(config.TARGET_BUSHES * 0.80):
                for _ in range(min(8, config.TARGET_BUSHES - len(self.bushes))):
                    self._spawn_plant_spaced(Bush, self.bushes, min_spacing=22)

            # Unfreeze water & replenish boulder pebbles
            for wh in self.water_holes:
                wh.frozen = False
            for boulder in self.boulders:
                if hasattr(boulder, 'max_pebbles'):
                    boulder.pebbles = boulder.max_pebbles

            # Plants grow food based on age (older grow more)
            for tree in self.trees:
                tree.grow(1.0 + (tree.age / config.PLANT_MAX_AGE))
            for bush in self.bushes:
                bush.grow(1.0 + (bush.age / config.PLANT_MAX_AGE))
            for g in self.grass_patches:
                g.regrow(self.season)

        for tree in self.trees:
            if not tree.dead:
                tree.grow_nuts(self.season)

    def get_bg_color(self):
        if self.season == "summer": return config.C_BG_SUMMER
        elif self.season == "fall": return config.C_BG_FALL
        elif self.season == "winter": return config.C_BG_WINTER
        else: return config.C_BG_SPRING
