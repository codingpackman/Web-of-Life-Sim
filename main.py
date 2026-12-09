import pygame
import sys
import os
import random
import math
import config
from world import World
from animals import Rabbit, Deer, Wolf, Fish, Snake, Sparrow, Hawk, Vulture, Squirrel, Beaver, Fox, Bear, HouseCat, BearCat, Pack
from world import Burrow, Nest, Carcass

class Simulator:
    def __init__(self, headless=False, world_mode=None, play_mode=None, player_species=None, player_gender=None, enable_house_cat=False):
        if headless:
            os.environ["SDL_VIDEODRIVER"] = "dummy"

        pygame.init()
        self.screen = pygame.display.set_mode((config.VIEW_WIDTH, config.VIEW_HEIGHT))
        pygame.display.set_caption("Ecosystem Simulator")
        self.clock = pygame.time.Clock()
        self.font = pygame.font.SysFont(None, 24)
        self.title_font = pygame.font.SysFont(None, 60, bold=True)
        self.heading_font = pygame.font.SysFont(None, 32, bold=True)
        self.small_font = pygame.font.SysFont(None, 20)

        self.running = True
        self.headless = headless

        if world_mode is not None:
            selected_mode = world_mode
            selected_play_mode = play_mode or "observer"
            selected_species = player_species or ("deer" if selected_play_mode == "player" else None)
            selected_gender = player_gender or "random"
            selected_house_cat = bool(enable_house_cat)
        elif headless:
            selected_mode = "base"
            selected_play_mode = play_mode or "observer"
            selected_species = player_species or ("deer" if selected_play_mode == "player" else None)
            selected_gender = player_gender or "random"
            selected_house_cat = bool(enable_house_cat)
        else:
            start_choice = self._run_start_screen()
            if start_choice is None:
                self.running = False
                return
            selected_mode = start_choice["world_mode"]
            selected_play_mode = start_choice["play_mode"]
            selected_species = start_choice["player_species"]
            selected_gender = start_choice["player_gender"]
            selected_house_cat = bool(start_choice.get("enable_house_cat", False))

        config.apply_world_mode(selected_mode)
        self.world_mode = config.WORLD_MODE
        self.is_large_world = (config.WORLD_MODE == "large")
        self.play_mode = selected_play_mode
        self.player_species = selected_species
        self.player_gender = selected_gender
        self.enable_house_cat = selected_house_cat
        self.house_cat = None
        self.player_animal = None
        self.observer_after_death = False
        self._player_toast = ("", 0)
        self._player_known_fawns = set()
        self._player_known_pack_kids = set()
        self._player_known_cubs = set()
        self._player_known_chicks = set()
        self._player_ticks_alive = 0
        self.sim_speed_scale = 1.0
        self._vision_masks = {}
        self._vision_polar_lut = {}
        self._player_hud_panel = None
        self._player_hud_size = None
        self._player_death_overlay = None
        self.render_zoom = 1.0
        self._bg_base_key = None
        self._bg_base_surf = None
        self._ground_tile_cache = {}

        self.camera_x = (config.SCREEN_WIDTH - config.VIEW_WIDTH) / 2.0 if self.is_large_world else 0.0
        self.camera_y = (config.SCREEN_HEIGHT - config.VIEW_HEIGHT) / 2.0 if self.is_large_world else 0.0
        self.dragging = False
        self.minimap_dragging = False
        self.drag_last_pos = (0, 0)
        self.minimap_rect = pygame.Rect(config.VIEW_WIDTH - 204, 14, 190, 112)
        self._dark_surface = pygame.Surface((config.VIEW_WIDTH, config.VIEW_HEIGHT))
        if pygame.display.get_surface() is not None:
            self._dark_surface = self._dark_surface.convert()
        self._biome_surfaces = {}
        self._bg_cache_key = None
        self._bg_cache_surf = None
        self._minimap_surfaces = {}
        self._minimap_frame = pygame.Surface(
            (self.minimap_rect.w + 8, self.minimap_rect.h + 44),
            pygame.SRCALPHA,
        )
        self._minimap_frame.fill((16, 22, 18, 175))
        self._minimap_biome_cache = (None, None)
        self._minimap_hint_surf = self.small_font.render(
            "Click & drag to pan", True, (192, 210, 196)
        )
        self._river_poly_cache_key = None
        self._river_poly_cache = None
        self._river_clear_lake_cache_key = None
        self._river_clear_lake_cache = None
        self._river_ice_cache_key = None
        self._river_ice_cache = None
        self._zoom_bg_cache_key = None
        self._zoom_bg_cache = None
        self._snow_veil_alpha = -1
        self._minimap_static_key = None
        self._minimap_static_surf = None
        self._vis_cached = False
        self._vis_w = float(config.VIEW_WIDTH)
        self._vis_h = float(config.VIEW_HEIGHT)
        self._ice_edge_cache = {}
        self._tree_canopy_cache = {}
        self._canopy_cache_season = None
        self._grass_cache = {}
        self._grass_cache_season = None
        self._player_in_tunnel = False
        self._player_in_burrow_shelter = False
        self._player_diving_water = False
        self._player_under_ice = False
        self._ui_line_cache = {}
        self._ui_panel_size = None
        self._ui_panel_surf = None
        self._group_tag_cache = {}

        self.world = World()
        self.world.spatial_hash = __import__('world').SpatialHash(cell_size=200)
        self.animals = []
        self._init_animals(
            config.INITIAL_RABBITS,
            config.INITIAL_DEER,
            0,
            0,
            0,
            0,
            0,
            num_squirrels=config.INITIAL_SQUIRRELS,
            num_beavers=config.INITIAL_BEAVERS,
        )
        self.initial_herbivore_season_active = True
        self.later_animal_counts = (
            config.INITIAL_WOLVES,
            config.INITIAL_FISH,
            config.SNAKE_DEN_COUNT * config.SNAKE_INITIAL_PER_DEN,
            config.INITIAL_SPARROWS,
            config.INITIAL_HAWKS,
            config.INITIAL_VULTURES,
            config.INITIAL_FOXES,
            config.INITIAL_BEARS,
        )
        for animal in self.animals:
            if animal.species in ['rabbit', 'deer', 'squirrel', 'beaver']:
                adult_age = min(animal.lifespan * 0.2, config.SEASON_LENGTH * 2)
                animal.is_adult = True
                if hasattr(animal, 'was_adult'):
                    animal.was_adult = True
                animal.age = random.randint(int(adult_age) + 1, int(animal.lifespan * 0.50))

        if self.play_mode == "player":
            if self.player_species == "deer":
                self._spawn_player_deer(self.player_gender)
            elif self.player_species == "rabbit":
                self._spawn_player_rabbit(self.player_gender)
            elif self.player_species == "wolf":
                self._spawn_player_wolf(self.player_gender)
            elif self.player_species == "fox":
                self._spawn_player_fox(self.player_gender)
            elif self.player_species == "bear":
                self._spawn_player_bear(self.player_gender)
            elif self.player_species in ("sparrow", "hawk", "vulture"):
                self._spawn_player_bird(self.player_species, self.player_gender)
            elif self.player_species == "snake":
                self._spawn_player_snake(self.player_gender)
            elif self.player_species == "fish":
                self._spawn_player_fish(self.player_gender)
            elif self.player_species == "squirrel":
                self._spawn_player_squirrel(self.player_gender)
            elif self.player_species == "beaver":
                self._spawn_player_beaver(self.player_gender)
            self._center_camera_on_player()

        if self.enable_house_cat:
            self._spawn_house_cat()

    def _spawn_house_cat(self):
        """Spawn a single invincible fat fluffy house cat on dry land."""
        anchor_x = self.player_animal.x if self.player_animal is not None else config.SCREEN_WIDTH * 0.5
        anchor_y = self.player_animal.y if self.player_animal is not None else config.SCREEN_HEIGHT * 0.5
        cx, cy = anchor_x, anchor_y
        for attempt in range(80):
            if self.player_animal is not None and attempt < 40:
                ang = random.uniform(0, math.tau)
                dist = random.uniform(110.0, 200.0)
                cand_x = max(70.0, min(config.SCREEN_WIDTH - 70.0, anchor_x + math.cos(ang) * dist))
                cand_y = max(70.0, min(config.SCREEN_HEIGHT - 70.0, anchor_y + math.sin(ang) * dist))
            else:
                spread = min(config.SCREEN_WIDTH * 0.35, 480.0)
                cand_x = max(70.0, min(config.SCREEN_WIDTH - 70.0, anchor_x + random.uniform(-spread, spread)))
                cand_y = max(70.0, min(config.SCREEN_HEIGHT - 70.0, anchor_y + random.uniform(-spread, spread)))
            if not self.world.in_water(cand_x, cand_y):
                cx, cy = cand_x, cand_y
                break
        cat = HouseCat(cx, cy)
        self.animals.append(cat)
        self.house_cat = cat

    def _spawn_player_deer(self, gender_choice="random"):
        """Spawn the player-controlled adult deer on dry land and ensure opposite-sex mates exist."""
        cx = config.SCREEN_WIDTH * 0.5
        cy = config.SCREEN_HEIGHT * 0.5
        px, py = cx, cy
        for attempt in range(80):
            spread = 220 if attempt < 40 else min(config.SCREEN_WIDTH * 0.35, 500)
            cand_x = max(80.0, min(config.SCREEN_WIDTH - 80.0, cx + random.uniform(-spread, spread)))
            cand_y = max(80.0, min(config.SCREEN_HEIGHT - 80.0, cy + random.uniform(-spread, spread)))
            if not self.world.in_water(cand_x, cand_y):
                px, py = cand_x, cand_y
                break

        player = Deer(px, py)
        player.is_player = True
        player.is_adult = True
        player.was_adult = True
        adult_age = min(player.lifespan * 0.2, config.SEASON_LENGTH * 2)
        player.age = int(adult_age) + 2
        if gender_choice in ("male", "female"):
            player.gender = gender_choice
        else:
            player.gender = random.choice(["male", "female"])
        Pack('deer', [player])
        self.animals.append(player)
        self.player_animal = player

        opp_gender = "male" if player.gender == "female" else "female"
        wild_deer = [a for a in self.animals if a is not player and a.species == 'deer']
        opp_count = sum(1 for a in wild_deer if a.gender == opp_gender)
        if opp_count < 4:
            for a in wild_deer:
                if a.gender != opp_gender and a.mate is None:
                    a.gender = opp_gender
                    opp_count += 1
                    if opp_count >= 4:
                        break

    def _spawn_player_rabbit(self, gender_choice="random"):
        """Spawn the player-controlled adult rabbit on dry land and seed nearby female burrows for males."""
        cx = config.SCREEN_WIDTH * 0.5
        cy = config.SCREEN_HEIGHT * 0.5
        px, py = cx, cy
        for attempt in range(80):
            spread = 220 if attempt < 40 else min(config.SCREEN_WIDTH * 0.35, 500)
            cand_x = max(80.0, min(config.SCREEN_WIDTH - 80.0, cx + random.uniform(-spread, spread)))
            cand_y = max(80.0, min(config.SCREEN_HEIGHT - 80.0, cy + random.uniform(-spread, spread)))
            if self.world.in_water(cand_x, cand_y):
                continue
            if any(math.hypot(cand_x - d.x, cand_y - d.y) < d.radius + 35 for d in getattr(self.world, 'snake_dens', [])):
                continue
            px, py = cand_x, cand_y
            break

        player = Rabbit(px, py)
        player.is_player = True
        player.is_adult = True
        adult_age = min(player.lifespan * 0.2, config.SEASON_LENGTH * 2)
        player.age = int(adult_age) + 2
        if gender_choice in ("male", "female"):
            player.gender = gender_choice
        else:
            player.gender = random.choice(["male", "female"])
        self.animals.append(player)
        self.player_animal = player

        opp_gender = "male" if player.gender == "female" else "female"
        wild_rabbits = [a for a in self.animals if a is not player and a.species == 'rabbit']
        opp_count = sum(1 for a in wild_rabbits if a.gender == opp_gender)
        if opp_count < 6:
            for a in wild_rabbits:
                if a.gender != opp_gender and getattr(a, 'home_burrow', None) is None:
                    a.gender = opp_gender
                    opp_count += 1
                    if opp_count >= 6:
                        break

        # If playing as a male rabbit, make sure at least 2 nearby female rabbits have unclaimed burrows
        if player.gender == "male":
            unclaimed_female_burrows = sum(
                1 for b in self.world.burrows
                if b.get_female() is not None and b.get_male() is None
            )
            if unclaimed_female_burrows < 2:
                needed_u = 2 - unclaimed_female_burrows
                fem_candidates = [
                    a for a in self.animals
                    if a is not player and a.species == 'rabbit' and a.gender == "female"
                    and a.is_adult and a.home_burrow is None
                ]
                created = 0
                for fem in fem_candidates:
                    if created >= needed_u:
                        break
                    bx, by = None, None
                    for _ in range(40):
                        ang = random.uniform(0, math.tau)
                        dist = random.uniform(120.0, 260.0)
                        cx_b = max(70.0, min(config.SCREEN_WIDTH - 70.0, px + math.cos(ang) * dist))
                        cy_b = max(70.0, min(config.SCREEN_HEIGHT - 70.0, py + math.sin(ang) * dist))
                        if self.world.in_water(cx_b, cy_b):
                            continue
                        if any(math.hypot(cx_b - d.x, cy_b - d.y) < d.radius + 30 for d in getattr(self.world, 'snake_dens', [])):
                            continue
                        if any(math.hypot(cx_b - ob.x, cy_b - ob.y) < 40 for ob in self.world.burrows):
                            continue
                        bx, by = cx_b, cy_b
                        break
                    if bx is not None:
                        fem.x, fem.y = bx, by
                        b = Burrow(bx, by)
                        self.world.burrows.append(b)
                        fem.home_burrow = b
                        b.owner_female = fem
                        b.add_occupant(fem)
                        w_pack = Pack('rabbit', [fem])
                        b.warren = w_pack
                        w_pack.home_burrow = b
                        created += 1
                while created < needed_u:
                    bx, by = None, None
                    for _ in range(40):
                        ang = random.uniform(0, math.tau)
                        dist = random.uniform(120.0, 260.0)
                        cx_b = max(70.0, min(config.SCREEN_WIDTH - 70.0, px + math.cos(ang) * dist))
                        cy_b = max(70.0, min(config.SCREEN_HEIGHT - 70.0, py + math.sin(ang) * dist))
                        if self.world.in_water(cx_b, cy_b):
                            continue
                        if any(math.hypot(cx_b - d.x, cy_b - d.y) < d.radius + 30 for d in getattr(self.world, 'snake_dens', [])):
                            continue
                        if any(math.hypot(cx_b - ob.x, cy_b - ob.y) < 40 for ob in self.world.burrows):
                            continue
                        bx, by = cx_b, cy_b
                        break
                    if bx is None:
                        break
                    fem = Rabbit(bx, by)
                    fem.gender = "female"
                    fem.is_adult = True
                    self.animals.append(fem)
                    b = Burrow(bx, by)
                    self.world.burrows.append(b)
                    fem.home_burrow = b
                    b.owner_female = fem
                    b.add_occupant(fem)
                    w_pack = Pack('rabbit', [fem])
                    b.warren = w_pack
                    w_pack.home_burrow = b
                    created += 1

    def _find_dry_spawn_near_center(self, spread=220.0, min_edge=80.0):
        cx = config.SCREEN_WIDTH * 0.5
        cy = config.SCREEN_HEIGHT * 0.5
        for attempt in range(80):
            s = spread if attempt < 40 else min(config.SCREEN_WIDTH * 0.35, 500.0)
            cand_x = max(min_edge, min(config.SCREEN_WIDTH - min_edge, cx + random.uniform(-s, s)))
            cand_y = max(min_edge, min(config.SCREEN_HEIGHT - min_edge, cy + random.uniform(-s, s)))
            if not self.world.in_water(cand_x, cand_y):
                return (cand_x, cand_y)
        return (cx, cy)

    def _spawn_player_wolf(self, gender_choice="random"):
        """Spawn the player-controlled adult wolf and nearby adult wolves for pack & breeding."""
        px, py = self._find_dry_spawn_near_center(spread=240.0, min_edge=75.0)
        player = Wolf(px, py)
        player.is_player = True
        player.is_adult = True
        player.was_adult = True
        adult_age = min(player.lifespan * 0.2, config.SEASON_LENGTH * 2)
        player.age = int(adult_age) + 2
        player.gender = gender_choice if gender_choice in ("male", "female") else random.choice(["male", "female"])
        Pack('wolf', [player])
        self.animals.append(player)
        self.player_animal = player

        opp_gender = "male" if player.gender == "female" else "female"
        wild_wolves = [a for a in self.animals if a is not player and a.species == 'wolf']
        needed = max(0, 3 - len(wild_wolves))
        for idx in range(needed):
            ang = random.uniform(0, math.tau)
            dist = random.uniform(110.0, 230.0)
            wx = max(60.0, min(config.SCREEN_WIDTH - 60.0, px + math.cos(ang) * dist))
            wy = max(60.0, min(config.SCREEN_HEIGHT - 60.0, py + math.sin(ang) * dist))
            if self.world.in_water(wx, wy):
                wx, wy = px, py
            w = Wolf(wx, wy)
            w.is_adult = True
            w.was_adult = True
            w.age = int(adult_age) + 10
            w.gender = opp_gender if idx < 2 else player.gender
            self.animals.append(w)
        # Reduce deferred summer wolf spawns so total stays balanced
        lc = list(self.later_animal_counts)
        lc[0] = max(0, lc[0] - needed)
        self.later_animal_counts = tuple(lc)

    def _spawn_player_fox(self, gender_choice="random"):
        """Spawn the player-controlled adult fox and nearby adult foxes for breeding."""
        px, py = self._find_dry_spawn_near_center(spread=230.0, min_edge=75.0)
        player = Fox(px, py)
        player.is_player = True
        player.is_adult = True
        player.was_adult = True
        player.age = config.FOX_PUP_GROWTH_TICKS + 20
        player.gender = gender_choice if gender_choice in ("male", "female") else random.choice(["male", "female"])
        self.animals.append(player)
        self.player_animal = player

        opp_gender = "male" if player.gender == "female" else "female"
        wild_foxes = [a for a in self.animals if a is not player and a.species == 'fox']
        needed = max(0, 3 - len(wild_foxes))
        for idx in range(needed):
            ang = random.uniform(0, math.tau)
            dist = random.uniform(110.0, 230.0)
            fx = max(60.0, min(config.SCREEN_WIDTH - 60.0, px + math.cos(ang) * dist))
            fy = max(60.0, min(config.SCREEN_HEIGHT - 60.0, py + math.sin(ang) * dist))
            if self.world.in_water(fx, fy):
                fx, fy = px, py
            f = Fox(fx, fy)
            f.is_adult = True
            f.was_adult = True
            f.age = config.FOX_PUP_GROWTH_TICKS + 30
            f.gender = opp_gender if idx < 2 else player.gender
            self.animals.append(f)
        lc = list(self.later_animal_counts)
        lc[6] = max(0, lc[6] - needed)
        self.later_animal_counts = tuple(lc)

    def _spawn_player_bear(self, gender_choice="random"):
        """Spawn the player-controlled adult bear and nearby adult bears for breeding."""
        px, py = self._find_dry_spawn_near_center(spread=240.0, min_edge=80.0)
        player = Bear(px, py)
        player.is_player = True
        player.is_adult = True
        player.was_adult = True
        player.age = config.BEAR_CUB_GROWTH_TICKS + 20
        player.current_season = self.world.season
        player.last_season = self.world.season
        player.gender = gender_choice if gender_choice in ("male", "female") else random.choice(["male", "female"])
        self.animals.append(player)
        self.player_animal = player

        opp_gender = "male" if player.gender == "female" else "female"
        wild_bears = [a for a in self.animals if a is not player and a.species == 'bear']
        needed = max(0, 2 - len(wild_bears))
        for idx in range(needed):
            ang = random.uniform(0, math.tau)
            dist = random.uniform(130.0, 250.0)
            bx = max(70.0, min(config.SCREEN_WIDTH - 70.0, px + math.cos(ang) * dist))
            by = max(70.0, min(config.SCREEN_HEIGHT - 70.0, py + math.sin(ang) * dist))
            if self.world.in_water(bx, by):
                bx, by = px, py
            b = Bear(bx, by)
            b.is_adult = True
            b.was_adult = True
            b.age = config.BEAR_CUB_GROWTH_TICKS + 30
            b.current_season = self.world.season
            b.last_season = self.world.season
            b.gender = opp_gender if idx == 0 else player.gender
            self.animals.append(b)
        lc = list(self.later_animal_counts)
        lc[7] = max(0, lc[7] - needed)
        self.later_animal_counts = tuple(lc)

    def _spawn_player_bird(self, species, gender_choice="random"):
        """Spawn the player-controlled adult Sparrow, Hawk, or Vulture with nearby trees, mates, and nests."""
        cls_map = {'sparrow': Sparrow, 'hawk': Hawk, 'vulture': Vulture}
        bird_cls = cls_map[species]
        cx_map = config.SCREEN_WIDTH * 0.5
        cy_map = config.SCREEN_HEIGHT * 0.5
        dry_trees = [
            t for t in self.world.trees
            if not t.dead and not self.world.in_water(t.x, t.y)
        ]
        if dry_trees:
            home_tree = min(dry_trees, key=lambda t: (t.x - cx_map) ** 2 + (t.y - cy_map) ** 2)
            px = max(60.0, min(config.SCREEN_WIDTH - 60.0, home_tree.x + home_tree.radius + 14.0))
            py = max(60.0, min(config.SCREEN_HEIGHT - 60.0, home_tree.y))
            if self.world.in_water(px, py):
                px, py = home_tree.x, home_tree.y
        else:
            px, py = self._find_dry_spawn_near_center(spread=220.0, min_edge=75.0)

        player = bird_cls(px, py, start_flying=False)
        player.is_player = True
        player.is_adult = True
        if hasattr(player, 'was_adult'):
            player.was_adult = True
        player.age = config.SEASON_LENGTH + 20
        player.gender = gender_choice if gender_choice in ("male", "female") else random.choice(["male", "female"])
        player.flying = False
        player.in_tree = None
        player.perch_position = None
        player.is_hidden = False
        player.state = "GROUND_WANDERING" if species == 'sparrow' else "RESTING"
        self.animals.append(player)
        self.player_animal = player

        opp_gender = "male" if player.gender == "female" else "female"
        target_count = 4 if species == 'sparrow' else 2
        wild_same = [a for a in self.animals if a is not player and a.species == species]
        needed = max(0, target_count - len(wild_same))
        spawned_mates = []
        for idx in range(needed):
            ang = random.uniform(0, math.tau)
            dist = random.uniform(95.0, 220.0)
            bx = max(55.0, min(config.SCREEN_WIDTH - 55.0, px + math.cos(ang) * dist))
            by = max(55.0, min(config.SCREEN_HEIGHT - 55.0, py + math.sin(ang) * dist))
            b = bird_cls(bx, by, start_flying=True)
            b.is_adult = True
            b.age = config.SEASON_LENGTH + 30
            b.gender = opp_gender if idx < max(1, needed - 1) else player.gender
            self.animals.append(b)
            if b.gender == opp_gender:
                spawned_mates.append(b)

        # For male birds, ensure open female nests exist in nearby trees for Spring/Summer mating
        if player.gender == "male" and self.world.season in ("spring", "summer"):
            used_trees = {n.tree for n in self.world.nests if getattr(n, 'tree', None) is not None}
            near_trees = sorted(
                (t for t in self.world.trees if not t.dead and t not in used_trees),
                key=lambda t: (t.x - px) ** 2 + (t.y - py) ** 2,
            )
            females = [a for a in self.animals if a is not player and a.species == species and a.gender == "female" and a.home_nest is None]
            for fem, tree in zip(females, near_trees[:2]):
                nest = Nest(tree, species=species, owner_female=fem)
                self.world.nests.append(nest)
                fem.home_nest = nest
                fem.flying = False
                fem.in_tree = tree
                fem.perch_position = (tree.x, tree.y)
                fem.x, fem.y = tree.x, tree.y
                fem.state = "GUARDING_NEST" if species == 'sparrow' else "RESTING"

        if species == 'vulture' and not self.world.carcasses:
            cx_c = max(60.0, min(config.SCREEN_WIDTH - 60.0, px + 55.0))
            cy_c = max(60.0, min(config.SCREEN_HEIGHT - 60.0, py))
            if not self.world.in_water(cx_c, cy_c):
                self.world.carcasses.append(Carcass(cx_c, cy_c, "rabbit"))

        idx_map = {'sparrow': 3, 'hawk': 4, 'vulture': 5}
        lc = list(self.later_animal_counts)
        li = idx_map[species]
        lc[li] = max(0, lc[li] - needed)
        self.later_animal_counts = tuple(lc)

    def _spawn_player_snake(self, gender_choice="random"):
        """Spawn player adult snake near a snake den with opposite-gender mates sharing the den."""
        dens = getattr(self.world, 'snake_dens', [])
        if dens:
            cx_m, cy_m = config.SCREEN_WIDTH * 0.5, config.SCREEN_HEIGHT * 0.5
            den = min(dens, key=lambda d: (d.x - cx_m) ** 2 + (d.y - cy_m) ** 2)
            px = max(55.0, min(config.SCREEN_WIDTH - 55.0, den.x + den.radius + 14.0))
            py = max(55.0, min(config.SCREEN_HEIGHT - 55.0, den.y))
            if self.world.in_water(px, py):
                px, py = float(den.x), float(den.y)
        else:
            den = None
            px, py = self._find_dry_spawn_near_center(spread=220.0, min_edge=70.0)

        player = Snake(px, py, home_den=den)
        player.is_player = True
        player.is_adult = True
        player.age = config.SEASON_LENGTH + 20
        player.gender = gender_choice if gender_choice in ("male", "female") else random.choice(["male", "female"])
        self.animals.append(player)
        self.player_animal = player

        opp_gender = "male" if player.gender == "female" else "female"
        wild_snakes = [a for a in self.animals if a is not player and a.species == 'snake']
        needed = max(0, 3 - len(wild_snakes))
        for idx in range(needed):
            ang = random.uniform(0, math.tau)
            dist = random.uniform(25.0, 120.0)
            sx = max(45.0, min(config.SCREEN_WIDTH - 45.0, (den.x if den else px) + math.cos(ang) * dist))
            sy = max(45.0, min(config.SCREEN_HEIGHT - 45.0, (den.y if den else py) + math.sin(ang) * dist))
            s = Snake(sx, sy, home_den=den)
            s.is_adult = True
            s.age = config.SEASON_LENGTH + 20
            s.gender = opp_gender if idx < 2 else player.gender
            self.animals.append(s)
        lc = list(self.later_animal_counts)
        lc[2] = max(0, lc[2] - needed)
        self.later_animal_counts = tuple(lc)

    def _spawn_player_fish(self, gender_choice="random"):
        """Spawn player adult fish in the right ocean/lake on large map, or river center on base map."""
        rv = self.world.river
        if getattr(rv, 'has_end_lakes', False):
            px = random.uniform(max(80.0, rv.right_lake_start_x - 80.0), config.SCREEN_WIDTH - 48.0)
        else:
            px = config.SCREEN_WIDTH * 0.5
        ry_top, ry_bot = rv.bounds_at(px)
        py = (ry_top + ry_bot) * 0.5
        player = Fish(px, py)
        player.is_player = True
        player.is_adult = True
        player.age = config.SEASON_LENGTH + 20
        player.gender = gender_choice if gender_choice in ("male", "female") else random.choice(["male", "female"])
        self.animals.append(player)
        self.player_animal = player

        wild_fish = [a for a in self.animals if a is not player and a.species == 'fish']
        needed = max(0, 4 - len(wild_fish))
        for idx in range(needed):
            if getattr(rv, 'has_end_lakes', False):
                fx = random.uniform(max(60.0, rv.right_lake_start_x - 160.0), config.SCREEN_WIDTH - 36.0)
            else:
                fx = max(60.0, min(config.SCREEN_WIDTH - 60.0, px + random.uniform(-180.0, 180.0)))
            ft, fb = rv.bounds_at(fx)
            fy = random.uniform(ft + 10.0, max(ft + 11.0, fb - 10.0))
            f = Fish(fx, fy)
            f.is_adult = True
            f.age = config.SEASON_LENGTH + 20
            f.gender = "male" if idx % 2 == 0 else "female"
            self.animals.append(f)
        lc = list(self.later_animal_counts)
        lc[1] = max(0, lc[1] - needed)
        self.later_animal_counts = tuple(lc)

    def _spawn_player_squirrel(self, gender_choice="random"):
        """Spawn player adult squirrel on dry land near trees and opposite-gender mates."""
        cx_m, cy_m = config.SCREEN_WIDTH * 0.5, config.SCREEN_HEIGHT * 0.5
        dry_trees = [t for t in self.world.trees if not t.dead and not self.world.in_water(t.x, t.y)]
        if dry_trees:
            tr = min(dry_trees, key=lambda t: (t.x - cx_m) ** 2 + (t.y - cy_m) ** 2)
            px = max(55.0, min(config.SCREEN_WIDTH - 55.0, tr.x + tr.radius + 14.0))
            py = max(55.0, min(config.SCREEN_HEIGHT - 55.0, tr.y))
            if self.world.in_water(px, py):
                px, py = float(tr.x), float(tr.y)
        else:
            px, py = self._find_dry_spawn_near_center(spread=220.0, min_edge=70.0)

        player = Squirrel(px, py)
        player.is_player = True
        player.is_adult = True
        player.age = config.SEASON_LENGTH + 20
        player.gender = gender_choice if gender_choice in ("male", "female") else random.choice(["male", "female"])
        self.animals.append(player)
        self.player_animal = player

        opp_gender = "male" if player.gender == "female" else "female"
        wild_sq = [a for a in self.animals if a is not player and a.species == 'squirrel']
        opp_count = sum(1 for a in wild_sq if a.gender == opp_gender and a.is_adult)
        if opp_count < 3:
            for a in wild_sq:
                if a.gender != opp_gender and a.is_adult:
                    a.gender = opp_gender
                    opp_count += 1
                    if opp_count >= 3:
                        break
        # Pull two opposite-gender squirrels within comfortable foraging range
        mates = [a for a in wild_sq if a.gender == opp_gender and a.is_adult]
        for idx, m in enumerate(mates[:2]):
            mx = max(55.0, min(config.SCREEN_WIDTH - 55.0, px + (90.0 if idx == 0 else -110.0)))
            my = max(55.0, min(config.SCREEN_HEIGHT - 55.0, py + (40.0 if idx == 0 else -50.0)))
            if not self.world.in_water(mx, my):
                m.x, m.y = mx, my

    def _spawn_player_beaver(self, gender_choice="random"):
        """Spawn player adult beaver inside their dam or with colony 0 in the river to found a spring dam."""
        dam = getattr(self.world, 'beaver_dam', None)
        wild_bv = [a for a in self.animals if a.species == 'beaver']
        col0 = [a for a in wild_bv if getattr(a, 'colony_id', 0) == 0]
        if dam is not None:
            px, py = float(dam.x), float(dam.y)
        elif col0:
            px = sum(a.x for a in col0) / len(col0)
            ry_top, ry_bot = self.world.river.bounds_at(px)
            py = (ry_top + ry_bot) * 0.5
        else:
            px = config.SCREEN_WIDTH * 0.5
            ry_top, ry_bot = self.world.river.bounds_at(px)
            py = (ry_top + ry_bot) * 0.5
        player = Beaver(px, py, home_dam=dam, colony_id=0, is_colony_leader=True)
        player.is_player = True
        player.is_adult = True
        player.age = config.SEASON_LENGTH + 20
        player.gender = gender_choice if gender_choice in ("male", "female") else random.choice(["male", "female"])
        if dam is not None:
            player._enter_dam(dam)
            player.state = "HIDING_IN_DAM"
        self.animals.append(player)
        self.player_animal = player

        opp_gender = "male" if player.gender == "female" else "female"
        wild_col0 = [a for a in col0 if a is not player]
        opp_count = sum(1 for a in wild_col0 if a.gender == opp_gender and a.is_adult)
        if opp_count < 2:
            for a in wild_col0:
                if a.gender != opp_gender and a.is_adult:
                    a.gender = opp_gender
                    opp_count += 1
                    if opp_count >= 2:
                        break
        for a in wild_col0:
            if a.home_dam is None and dam is not None:
                a.home_dam = dam
        # Place an opposite-gender adult beaver nearby or inside dam as co-leader for founding & winter mating
        mates = [a for a in wild_col0 if a.gender == opp_gender and a.is_adult]
        if mates:
            m = mates[0]
            m.is_colony_leader = True
            if dam is not None:
                m.home_dam = dam
                m._enter_dam(dam)
                m.state = "HIDING_IN_DAM"
            else:
                mx = max(80.0, min(config.SCREEN_WIDTH - 80.0, px + 36.0))
                mt, mb = self.world.river.bounds_at(mx)
                m.x, m.y = mx, (mt + mb) * 0.5

    def is_player_view(self):
        return (
            self.play_mode == "player"
            and self.player_animal is not None
            and not self.observer_after_death
        )

    def _get_player_zoom(self):
        if not self.is_player_view():
            return 1.0
        sp = getattr(self.player_animal, 'species', 'deer')
        if sp == 'rabbit':
            return config.PLAYER_VIEW_ZOOM_RABBIT
        if sp == 'wolf':
            return config.PLAYER_VIEW_ZOOM_WOLF
        if sp == 'fox':
            return config.PLAYER_VIEW_ZOOM_FOX
        if sp == 'bear':
            return config.PLAYER_VIEW_ZOOM_BEAR
        if sp == 'sparrow':
            return config.PLAYER_VIEW_ZOOM_SPARROW
        if sp == 'hawk':
            return config.PLAYER_VIEW_ZOOM_HAWK
        if sp == 'vulture':
            return config.PLAYER_VIEW_ZOOM_VULTURE
        if sp == 'snake':
            return config.PLAYER_VIEW_ZOOM_SNAKE
        if sp == 'fish':
            return config.PLAYER_VIEW_ZOOM_FISH
        if sp == 'squirrel':
            return config.PLAYER_VIEW_ZOOM_SQUIRREL
        if sp == 'beaver':
            return config.PLAYER_VIEW_ZOOM_BEAVER
        return config.PLAYER_VIEW_ZOOM_DEER

    def _active_view_size(self):
        zoom = self._get_player_zoom()
        if zoom <= 1.0:
            return (float(config.VIEW_WIDTH), float(config.VIEW_HEIGHT))
        return (config.VIEW_WIDTH / zoom, config.VIEW_HEIGHT / zoom)

    def _center_camera_on_player(self):
        if self.player_animal is not None:
            z = self._get_player_zoom()
            vw = config.VIEW_WIDTH / z
            vh = config.VIEW_HEIGHT / z
            self.camera_x = self.player_animal.x - vw * 0.5
            self.camera_y = self.player_animal.y - vh * 0.5
            self._clamp_camera(vw, vh)
        else:
            self.camera_x = 0.0
            self.camera_y = 0.0

    def _w2s(self, wx, wy):
        z = self.render_zoom
        return ((wx - self.camera_x) * z, (wy - self.camera_y) * z)

    def _w2si(self, wx, wy):
        z = self.render_zoom
        return (int(round((wx - self.camera_x) * z)), int(round((wy - self.camera_y) * z)))

    def _run_start_screen(self):
        """Show startup selection menu for Play Mode (Observer / Player) and World Size."""
        selected_play_mode = "observer"
        selected_species = config.PLAYABLE_SPECIES[0][0]
        selected_gender = "random"
        enable_house_cat = False

        panel_w, panel_h = 976, 182
        panel_x = (config.VIEW_WIDTH - panel_w) // 2
        panel_y = 190
        mode_panel = pygame.Rect(panel_x, panel_y, panel_w, panel_h)
        obs_check_rect = pygame.Rect(panel_x + 28, panel_y + 18, 220, 36)
        plr_check_rect = pygame.Rect(panel_x + 266, panel_y + 18, 230, 36)
        cat_check_rect = pygame.Rect(panel_x + 516, panel_y + 18, 260, 36)

        species_rects = []
        row1_keys = ("deer", "rabbit", "wolf", "fox", "bear")
        row2_left_keys = ("sparrow", "hawk", "vulture")
        row2_right_keys = ("snake", "fish", "squirrel", "beaver")
        labels_by_key = dict(config.PLAYABLE_SPECIES)
        sx_cur = panel_x + 112
        for sp_key in row1_keys:
            species_rects.append((sp_key, labels_by_key[sp_key], pygame.Rect(sx_cur, panel_y + 72, 88, 34)))
            sx_cur += 98
        bx_cur = panel_x + 112
        for sp_key in row2_left_keys:
            species_rects.append((sp_key, labels_by_key[sp_key], pygame.Rect(bx_cur, panel_y + 112, 88, 34)))
            bx_cur += 98
        mx_cur = panel_x + 490
        for sp_key in row2_right_keys:
            species_rects.append((sp_key, labels_by_key[sp_key], pygame.Rect(mx_cur, panel_y + 112, 88, 34)))
            mx_cur += 98

        gender_options = [("random", "Random"), ("female", "Female"), ("male", "Male")]
        gender_rects = []
        gx_cur = panel_x + 686
        for g_key, g_label in gender_options:
            gender_rects.append((g_key, g_label, pygame.Rect(gx_cur, panel_y + 72, 78, 34)))
            gx_cur += 86

        card_w, card_h = 460, 276
        gap = 56
        total_w = card_w * 2 + gap
        start_x = (config.VIEW_WIDTH - total_w) // 2
        card_y = 388
        base_rect = pygame.Rect(start_x, card_y, card_w, card_h)
        large_rect = pygame.Rect(start_x + card_w + gap, card_y, card_w, card_h)

        cards = [
            (
                "base",
                base_rect,
                "Base World",
                "1x Map (1450 x 850)",
                (44, 108, 62),
                (92, 190, 114),
                [
                    "Classic single-screen ecosystem",
                    "Standard day length & hunger rates",
                    "Balanced mixed oak & pine woodland",
                    "Quick sessions & tight habitats",
                ],
            ),
            (
                "large",
                large_rect,
                "Large World",
                "9x Map (4350 x 2550)",
                (38, 88, 96),
                (96, 198, 212),
                [
                    "Expansive 9x world with camera follow/pan",
                    "Dense forests & larger animal populations",
                    "Longer days & slower hunger/thirst rates",
                    "5 Biomes: Oak, Pine, Mixed, Grasslands & Swamp",
                ],
            ),
        ]

        def make_choice(world_mode):
            return {
                "world_mode": world_mode,
                "play_mode": selected_play_mode,
                "player_species": selected_species if selected_play_mode == "player" else None,
                "player_gender": selected_gender,
                "enable_house_cat": enable_house_cat,
            }

        while True:
            mouse_pos = pygame.mouse.get_pos()
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    return None
                if event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_ESCAPE:
                        return None
                    if event.key == pygame.K_TAB:
                        selected_play_mode = "player" if selected_play_mode == "observer" else "observer"
                    elif event.key == pygame.K_o:
                        selected_play_mode = "observer"
                    elif event.key == pygame.K_p:
                        selected_play_mode = "player"
                    elif event.key == pygame.K_c:
                        enable_house_cat = not enable_house_cat
                    elif event.key in (pygame.K_1, pygame.K_KP1):
                        return make_choice("base")
                    elif event.key in (pygame.K_2, pygame.K_KP2):
                        return make_choice("large")
                if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                    if obs_check_rect.collidepoint(event.pos):
                        selected_play_mode = "observer"
                    elif plr_check_rect.collidepoint(event.pos):
                        selected_play_mode = "player"
                    elif cat_check_rect.collidepoint(event.pos):
                        enable_house_cat = not enable_house_cat
                    elif selected_play_mode == "player":
                        for sp_key, _, sp_rect in species_rects:
                            if sp_rect.collidepoint(event.pos):
                                selected_species = sp_key
                        for g_key, _, g_rect in gender_rects:
                            if g_rect.collidepoint(event.pos):
                                selected_gender = g_key
                    if base_rect.collidepoint(event.pos):
                        return make_choice("base")
                    if large_rect.collidepoint(event.pos):
                        return make_choice("large")

            # Woodland backdrop
            self.screen.fill((20, 36, 26))
            pygame.draw.ellipse(self.screen, (26, 48, 33), (-160, 480, 950, 520))
            pygame.draw.ellipse(self.screen, (22, 42, 30), (540, 460, 1080, 540))
            pygame.draw.rect(self.screen, (36, 74, 134), (0, 690, config.VIEW_WIDTH, 42))

            # Title & subtitle
            title_surf = self.title_font.render("Web of Life Simulator", True, (238, 246, 232))
            self.screen.blit(title_surf, title_surf.get_rect(center=(config.VIEW_WIDTH // 2, 92)))

            sub_surf = self.heading_font.render("Choose your role and world size", True, (186, 212, 188))
            self.screen.blit(sub_surf, sub_surf.get_rect(center=(config.VIEW_WIDTH // 2, 146)))

            # Mode & Animal Selection Panel
            pygame.draw.rect(self.screen, (12, 20, 15), mode_panel.move(3, 4), border_radius=12)
            pygame.draw.rect(self.screen, (30, 54, 38), mode_panel, border_radius=12)
            pygame.draw.rect(self.screen, (88, 154, 104), mode_panel, 2, border_radius=12)

            for m_key, m_rect, m_title, m_desc in (
                ("observer", obs_check_rect, "Observer", "Watch the whole world"),
                ("player", plr_check_rect, "Player", "Play as an animal"),
            ):
                active = (selected_play_mode == m_key)
                hovered = m_rect.collidepoint(mouse_pos)
                bg = (52, 110, 68) if active else ((40, 74, 50) if hovered else (24, 44, 31))
                bd = (170, 238, 166) if active else (74, 118, 86)
                pygame.draw.rect(self.screen, bg, m_rect, border_radius=8)
                pygame.draw.rect(self.screen, bd, m_rect, 2, border_radius=8)

                box = pygame.Rect(m_rect.x + 10, m_rect.y + 8, 20, 20)
                pygame.draw.rect(self.screen, (20, 32, 24), box, border_radius=4)
                pygame.draw.rect(self.screen, (200, 238, 198), box, 2, border_radius=4)
                if active:
                    pygame.draw.line(self.screen, (140, 244, 150), (box.x + 4, box.y + 10), (box.x + 8, box.y + 15), 3)
                    pygame.draw.line(self.screen, (140, 244, 150), (box.x + 8, box.y + 15), (box.x + 16, box.y + 5), 3)

                lbl_s = self.font.render(m_title, True, (242, 248, 238))
                self.screen.blit(lbl_s, (box.right + 10, m_rect.y + 9))
                desc_s = self.small_font.render(m_desc, True, (182, 212, 186))
                if m_key == "player":
                    self.screen.blit(desc_s, (m_rect.x + 110, m_rect.y + 11))
                else:
                    self.screen.blit(desc_s, (m_rect.x + 114, m_rect.y + 11))

            # Fat Fluffy House Cat Toggle Checkbox
            cat_hov = cat_check_rect.collidepoint(mouse_pos)
            cat_bg = (98, 72, 42) if enable_house_cat else ((56, 68, 48) if cat_hov else (24, 44, 31))
            cat_bd = (248, 204, 128) if enable_house_cat else (86, 116, 86)
            pygame.draw.rect(self.screen, cat_bg, cat_check_rect, border_radius=8)
            pygame.draw.rect(self.screen, cat_bd, cat_check_rect, 2, border_radius=8)
            cbox = pygame.Rect(cat_check_rect.x + 10, cat_check_rect.y + 8, 20, 20)
            pygame.draw.rect(self.screen, (28, 24, 18), cbox, border_radius=4)
            pygame.draw.rect(self.screen, (244, 208, 144), cbox, 2, border_radius=4)
            if enable_house_cat:
                pygame.draw.line(self.screen, (252, 214, 120), (cbox.x + 4, cbox.y + 10), (cbox.x + 8, cbox.y + 15), 3)
                pygame.draw.line(self.screen, (252, 214, 120), (cbox.x + 8, cbox.y + 15), (cbox.x + 16, cbox.y + 5), 3)
            cat_lbl = self.font.render("Fluffy Cat", True, (250, 240, 218))
            self.screen.blit(cat_lbl, (cbox.right + 10, cat_check_rect.y + 9))
            cat_desc = self.small_font.render("Invincible + Bear-Cats [C]", True, (226, 198, 152))
            self.screen.blit(cat_desc, (cat_check_rect.x + 124, cat_check_rect.y + 11))

            if selected_play_mode == "player":
                a_lbl = self.font.render("Animal:", True, (214, 234, 214))
                self.screen.blit(a_lbl, (panel_x + 32, panel_y + 79))
                b_lbl = self.font.render("Birds:", True, (214, 234, 214))
                self.screen.blit(b_lbl, (panel_x + 32, panel_y + 119))
                m_lbl = self.font.render("More:", True, (214, 234, 214))
                self.screen.blit(m_lbl, (panel_x + 422, panel_y + 119))
                for sp_key, sp_label, sp_rect in species_rects:
                    sel = (selected_species == sp_key)
                    hov = sp_rect.collidepoint(mouse_pos)
                    c_bg = (68, 134, 82) if sel else ((48, 88, 58) if hov else (26, 48, 34))
                    c_bd = (232, 244, 184) if sel else (82, 126, 92)
                    pygame.draw.rect(self.screen, c_bg, sp_rect, border_radius=8)
                    pygame.draw.rect(self.screen, c_bd, sp_rect, 2, border_radius=8)
                    sp_s = self.font.render(sp_label, True, (244, 250, 242))
                    self.screen.blit(sp_s, sp_s.get_rect(center=sp_rect.center))

                g_lbl = self.font.render("Gender:", True, (214, 234, 214))
                self.screen.blit(g_lbl, (panel_x + 616, panel_y + 79))
                for g_key, g_label, g_rect in gender_rects:
                    sel = (selected_gender == g_key)
                    hov = g_rect.collidepoint(mouse_pos)
                    c_bg = (68, 114, 134) if sel else ((44, 76, 88) if hov else (26, 46, 52))
                    c_bd = (196, 236, 248) if sel else (78, 116, 128)
                    pygame.draw.rect(self.screen, c_bg, g_rect, border_radius=8)
                    pygame.draw.rect(self.screen, c_bd, g_rect, 2, border_radius=8)
                    g_s = self.font.render(g_label, True, (242, 248, 252))
                    self.screen.blit(g_s, g_s.get_rect(center=g_rect.center))

                sp_tips = {
                    "deer": "Deer: [WASD] Move | [Space] Sprint | [Q] Eat/Drink | [R] Rest | [E] Mate (Fall)",
                    "rabbit": "Rabbit: [WASD] Move | [Space] Sprint | [Q] Forage/Carry | [B] Burrow | [R] Sleep Night | [E] Mate",
                    "wolf": "Wolf: [WASD] Move | [Space] Sprint | [Q] Lunge/Eat Meat | [R] Sleep | [E] Mate/Pack (Fall)",
                    "fox": "Fox: [WASD] Move | [Shift] Sneak | [Shift+Hold Q] Charged Pounce | [B] Spring Den | [R] Sleep | [E] Mate",
                    "bear": "Bear: [WASD] Move | [Space] Sprint | [Q] Lunge/Eat/Drink | [R] Sleep | [E] Mate (Fall)",
                    "sparrow": "Sparrow: [WASD] Move | [Space] Fly / Land in Tree | [Q] Eat/Carry Ground Berries | [E] Nest/Eggs | [R] Sleep Night",
                    "hawk": "Hawk: [WASD] Move | [Space] Fly / Land in Tree | [Q] Dive Attack / Eat Meat | [E] Nest/Eggs | [R] Sleep Night",
                    "vulture": "Vulture: [WASD] Move | [Space] Fly / Land in Tree | [Q] Eat Meat/Bones | [E] Nest/Eggs | [R] Sleep Night",
                    "snake": "Snake: [WASD] Move/Look | [Space] Hide in Cover | [Q] Lunge/Drink | [E] Winter Den Breed | [R] Sleep Night / Skip Winter",
                    "fish": "Fish: [WASD] Swim in River | [Space] Dive Underwater | [R] Rest in Spot (Watch for Predators!)",
                    "squirrel": "Squirrel: [WASD] Move | [Space] Sprint | [C] Climb Tree (Safe!) | [Q] Eat/Drink | [E] Mate (Fall/Win) | [R] Tree Sleep",
                    "beaver": "Beaver: [WASD] Move | [Space] Sprint / Dive (Water) | [Q] Gnaw Wood & Repair Dam | [B] Enter Dam | [R] Dam Sleep | [E] Winter Mate",
                }
                tip_s = self.small_font.render(
                    sp_tips.get(selected_species, "WASD | Space | Q | B | R | E"),
                    True, (186, 218, 188)
                )
                self.screen.blit(tip_s, (panel_x + 32, panel_y + 154))
            else:
                obs_hint = self.font.render(
                    "Observer Mode: Full map visibility, population counters, and free camera control.",
                    True, (188, 214, 192)
                )
                self.screen.blit(obs_hint, (panel_x + 32, panel_y + 80))

            # World Option Cards
            sp_name = dict(config.PLAYABLE_SPECIES).get(selected_species, "Animal")
            role_tag = f"Play as {sp_name}" if selected_play_mode == "player" else "Observer"
            for idx, (mode_key, rect, name, subtitle, fill_c, accent_c, bullets) in enumerate(cards):
                hovered = rect.collidepoint(mouse_pos)
                card_bg = self._shade(fill_c, 16 if hovered else 0)
                border_c = (244, 248, 224) if hovered else accent_c
                pygame.draw.rect(self.screen, (10, 18, 14), rect.move(4, 6), border_radius=14)
                pygame.draw.rect(self.screen, card_bg, rect, border_radius=14)
                pygame.draw.rect(self.screen, border_c, rect, 3 if hovered else 2, border_radius=14)

                # Accent banner bar
                banner = pygame.Rect(rect.x + 18, rect.y + 16, rect.w - 36, 58)
                pygame.draw.rect(self.screen, self._shade(fill_c, -12), banner, border_radius=10)
                name_surf = self.heading_font.render(name, True, (246, 250, 242))
                self.screen.blit(name_surf, (banner.x + 14, banner.y + 6))
                tag_surf = self.small_font.render(subtitle, True, accent_c)
                self.screen.blit(tag_surf, (banner.x + 14, banner.y + 34))

                y_line = rect.y + 92
                for bullet in bullets:
                    pygame.draw.circle(self.screen, accent_c, (rect.x + 28, y_line + 8), 4)
                    b_surf = self.font.render(bullet, True, (226, 238, 226))
                    self.screen.blit(b_surf, (rect.x + 42, y_line))
                    y_line += 32

                btn_rect = pygame.Rect(rect.x + 86, rect.bottom - 54, rect.w - 172, 38)
                btn_c = accent_c if hovered else self._shade(accent_c, -28)
                pygame.draw.rect(self.screen, btn_c, btn_rect, border_radius=8)
                lbl = f"Start {name} ({role_tag}) [{idx + 1}]"
                btn_surf = self.font.render(lbl, True, (18, 28, 20))
                self.screen.blit(btn_surf, btn_surf.get_rect(center=btn_rect.center))

            hint_surf = self.small_font.render(
                "Role: [Tab]   |   Fluffy Cat: [C]   |   Launch: Click a card or press [1] / [2]   |   [Esc] quit",
                True, (164, 186, 168),
            )
            self.screen.blit(hint_surf, hint_surf.get_rect(center=(config.VIEW_WIDTH // 2, 680)))

            pygame.display.flip()
            self.clock.tick(60)

    def _clamp_camera(self, vw=None, vh=None):
        if vw is None or vh is None:
            vw, vh = self._active_view_size()
        max_x = max(0.0, float(config.SCREEN_WIDTH - vw))
        max_y = max(0.0, float(config.SCREEN_HEIGHT - vh))
        self.camera_x = max(0.0, min(max_x, self.camera_x))
        self.camera_y = max(0.0, min(max_y, self.camera_y))

    def _is_visible(self, x, y, margin=60.0):
        if self._vis_cached:
            sx = x - self.camera_x
            sy = y - self.camera_y
            return (
                -margin <= sx <= self._vis_w + margin
                and -margin <= sy <= self._vis_h + margin
            )
        vw, vh = self._active_view_size()
        sx = x - self.camera_x
        sy = y - self.camera_y
        return (
            -margin <= sx <= vw + margin
            and -margin <= sy <= vh + margin
        )

    def _pan_to_minimap_pos(self, mx, my):
        rx = (mx - self.minimap_rect.x) / max(1, self.minimap_rect.w)
        ry = (my - self.minimap_rect.y) / max(1, self.minimap_rect.h)
        self.camera_x = rx * config.SCREEN_WIDTH - config.VIEW_WIDTH / 2.0
        self.camera_y = ry * config.SCREEN_HEIGHT - config.VIEW_HEIGHT / 2.0
        self._clamp_camera()

    def _get_biome_surface(self, season):
        """Build and cache a smooth distance-blended biome surface (no pixel blocks)."""
        cached = self._biome_surfaces.get(season)
        if cached is not None:
            return cached

        scale_div = 20
        surf_w = max(1, (config.SCREEN_WIDTH + scale_div - 1) // scale_div)
        surf_h = max(1, (config.SCREEN_HEIGHT + scale_div - 1) // scale_div)
        surf = pygame.Surface((surf_w, surf_h))
        palettes = {
            "spring": {
                "grassland": (96, 174, 68),
                "oak_forest": (54, 134, 52),
                "pine_forest": (34, 102, 58),
                "mixed_forest": (46, 120, 56),
                "swamp": (56, 98, 68),
                "hilly_forest": (48, 118, 62),
                "hilly_grassland": (108, 176, 78),
                "mountain": (132, 138, 132),
                "mountain_forest": (58, 104, 74),
            },
            "summer": {
                "grassland": (146, 206, 98),
                "oak_forest": (92, 168, 84),
                "pine_forest": (64, 136, 88),
                "mixed_forest": (80, 154, 88),
                "swamp": (72, 114, 78),
                "hilly_forest": (82, 156, 94),
                "hilly_grassland": (152, 204, 108),
                "mountain": (144, 148, 142),
                "mountain_forest": (78, 132, 98),
            },
            "fall": {
                "grassland": (202, 186, 76),
                "oak_forest": (176, 136, 54),
                "pine_forest": (106, 128, 62),
                "mixed_forest": (148, 138, 58),
                "swamp": (96, 102, 58),
                "hilly_forest": (142, 130, 66),
                "hilly_grassland": (196, 178, 84),
                "mountain": (142, 138, 132),
                "mountain_forest": (112, 124, 74),
            },
            "winter": {
                "grassland": (242, 247, 250),
                "oak_forest": (224, 232, 236),
                "pine_forest": (202, 218, 214),
                "mixed_forest": (214, 226, 226),
                "swamp": (186, 202, 196),
                "hilly_forest": (218, 228, 232),
                "hilly_grassland": (238, 244, 248),
                "mountain": (232, 238, 244),
                "mountain_forest": (210, 222, 226),
            },
        }
        pal = palettes.get(season, palettes["spring"])
        seeds = getattr(self.world, 'biome_seeds', None)
        if not seeds:
            surf.fill(self.world.get_bg_color())
            if pygame.display.get_surface() is not None:
                surf = surf.convert()
            self._biome_surfaces[season] = surf
            return surf

        p1, p2, p3, p4 = getattr(self.world, 'biome_warp_phases', (0.0, 0.0, 0.0, 0.0))
        px_arr = pygame.PixelArray(surf)
        half_div = scale_div * 0.5
        sin_fn = math.sin
        cos_fn = math.cos
        for py in range(surf_h):
            cy = py * scale_div + half_div
            sy_w = sin_fn(cy * 0.0045 + p1) * 95.0
            for px in range(surf_w):
                cx = px * scale_div + half_div
                wx = cx + sy_w + cos_fn((cx + cy) * 0.0022 + p2) * 55.0
                wy = cy + cos_fn(cx * 0.0042 + p3) * 95.0 + sin_fn((cx - cy) * 0.0024 + p4) * 55.0

                d1_sq = 1e18
                d2_sq = 1e18
                b1 = "mixed_forest"
                b2 = "mixed_forest"
                for sx_seed, sy_seed, sb in seeds:
                    dx = sx_seed - wx
                    dy = sy_seed - wy
                    dsq = dx * dx + dy * dy
                    if dsq < d1_sq:
                        d2_sq, b2 = d1_sq, b1
                        d1_sq, b1 = dsq, sb
                    elif dsq < d2_sq:
                        d2_sq, b2 = dsq, sb

                c1 = pal.get(b1, pal["mixed_forest"])
                if b1 != b2:
                    d1 = math.sqrt(d1_sq)
                    d2 = math.sqrt(d2_sq)
                    t = 0.5 - (d2 - d1) / 320.0
                    if t > 0.0:
                        if t > 0.5:
                            t = 0.5
                        c2 = pal.get(b2, pal["mixed_forest"])
                        inv = 1.0 - t
                        r_col = int(c1[0] * inv + c2[0] * t)
                        g_col = int(c1[1] * inv + c2[1] * t)
                        b_col = int(c1[2] * inv + c2[2] * t)
                        px_arr[px, py] = (r_col << 16) | (g_col << 8) | b_col
                        continue
                px_arr[px, py] = (c1[0] << 16) | (c1[1] << 8) | c1[2]
        del px_arr
        if pygame.display.get_surface() is not None:
            surf = surf.convert()
        self._biome_surfaces[season] = surf
        return surf

    def _bake_ground_mottling(self, surface, season):
        """Stamp soft organic terrain mottling onto the base ground surface."""
        rng = random.Random(104729 + sum(ord(ch) for ch in season))
        w, h = surface.get_size()
        is_large = self.is_large_world and getattr(self.world, 'biomes_enabled', False)
        patch_count = 900 if is_large else 120
        winter = (season == "winter")

        for _ in range(patch_count):
            px = rng.randint(0, w - 1)
            py = rng.randint(0, h - 1)
            biome = self.world.get_biome(px, py) if is_large else "mixed_forest"
            rx = rng.randint(24, 68)
            ry = rng.randint(18, 52)
            base_c = surface.get_at((px, py))[:3]
            delta = rng.choice((-10, -7, 7, 10))
            if biome == "swamp" and not winter and rng.random() < 0.45:
                col = self._shade(base_c, -14)
            else:
                col = self._shade(base_c, delta)
            pygame.draw.ellipse(surface, col, (px - rx // 2, py - ry // 2, rx, ry))

    def _bake_ground_details(self, surface, season):
        """Stamp crisp 1:1 micro-details onto the cached Observer ground surface."""
        rng = random.Random(204729 + sum(ord(ch) for ch in season))
        w, h = surface.get_size()
        is_large = self.is_large_world and getattr(self.world, 'biomes_enabled', False)
        detail_count = 2400 if is_large else 320
        winter = (season == "winter")

        flower_colors = ((246, 238, 160), (244, 246, 240), (218, 198, 240))
        leaf_colors = ((196, 102, 42), (212, 162, 52), (164, 68, 36))
        for _ in range(detail_count):
            px = rng.randint(4, w - 5)
            py = rng.randint(4, h - 5)
            biome = self.world.get_biome(px, py) if is_large else "mixed_forest"
            base_c = surface.get_at((px, py))[:3]

            if biome == "grassland":
                tuft_c = self._shade(base_c, -20 if not winter else -14)
                pygame.draw.line(surface, tuft_c, (px, py), (px - 2, py - 5), 1)
                pygame.draw.line(surface, tuft_c, (px + 2, py), (px + 3, py - 4), 1)
                if season in ("spring", "summer") and rng.random() < 0.24:
                    pygame.draw.circle(surface, rng.choice(flower_colors), (px + 1, py - 2), 1)
            elif biome == "swamp":
                if not winter and rng.random() < 0.35:
                    pygame.draw.ellipse(surface, self._shade(base_c, -18), (px - 6, py - 3, 12, 6))
                else:
                    sedge_c = self._shade(base_c, -22)
                    pygame.draw.line(surface, sedge_c, (px, py), (px - 2, py - 6), 1)
                    pygame.draw.line(surface, sedge_c, (px + 2, py), (px + 2, py - 5), 1)
            elif biome == "pine_forest":
                needle_c = self._shade(base_c, -18)
                pygame.draw.line(surface, needle_c, (px - 2, py), (px + 2, py + 2), 1)
                if rng.random() < 0.16:
                    pygame.draw.circle(surface, (116, 114, 108), (px + 3, py - 2), 2)
            else:
                if season == "fall" and rng.random() < 0.45:
                    pygame.draw.circle(surface, rng.choice(leaf_colors), (px, py), rng.randint(1, 2))
                else:
                    moss_c = self._shade(base_c, -16 if rng.random() < 0.6 else 14)
                    pygame.draw.circle(surface, moss_c, (px, py), rng.randint(1, 2))

    def _get_ground_tile_items(self, season, tx, ty):
        """Generate deterministic ground flora/leaf/pebble details for a 120x120 world tile."""
        key = (season, tx, ty)
        cached = self._ground_tile_cache.get(key)
        if cached is not None:
            return cached
        tile_sz = 120
        x0 = tx * tile_sz
        y0 = ty * tile_sz
        rng = random.Random(304729 ^ (tx * 73856093) ^ (ty * 19349663) ^ sum(ord(ch) for ch in season))
        is_large = self.is_large_world and getattr(self.world, 'biomes_enabled', False)
        winter = (season == "winter")
        base_w, base_h = self._bg_base_surf.get_size()
        flower_colors = ((246, 238, 160), (244, 246, 240), (218, 198, 240))
        leaf_colors = ((196, 102, 42), (212, 162, 52), (164, 68, 36))
        items = []
        for _ in range(6):
            wx = x0 + rng.randint(8, tile_sz - 8)
            wy = y0 + rng.randint(8, tile_sz - 8)
            if wx < 4 or wy < 4 or wx >= base_w - 4 or wy >= base_h - 4:
                continue
            biome = self.world.get_biome(wx, wy) if is_large else "mixed_forest"
            base_c = self._bg_base_surf.get_at((wx, wy))[:3]
            if biome == "grassland":
                tuft_c = self._shade(base_c, -22 if not winter else -14)
                tip_c = self._shade(base_c, 16 if not winter else 8)
                has_flower = (season in ("spring", "summer") and rng.random() < 0.28)
                f_col = rng.choice(flower_colors) if has_flower else None
                items.append(("tuft", float(wx), float(wy), tuft_c, tip_c, f_col))
            elif biome == "swamp":
                if not winter and rng.random() < 0.35:
                    items.append(("puddle", float(wx), float(wy), self._shade(base_c, -18), None, None))
                else:
                    items.append(("sedge", float(wx), float(wy), self._shade(base_c, -24), self._shade(base_c, -8), None))
            elif biome == "pine_forest":
                has_pebble = (rng.random() < 0.22)
                items.append(("pine", float(wx), float(wy), self._shade(base_c, -20), (118, 116, 110) if has_pebble else None, None))
            else:
                if season == "fall" and rng.random() < 0.50:
                    items.append(("leaf", float(wx), float(wy), rng.choice(leaf_colors), rng.uniform(1.8, 3.0), None))
                else:
                    moss_c = self._shade(base_c, -18 if rng.random() < 0.6 else 16)
                    items.append(("moss", float(wx), float(wy), moss_c, rng.uniform(1.6, 2.8), None))
        self._ground_tile_cache[key] = items
        return items

    def _draw_zoomed_ground_details(self, season):
        """Draw crisp native-resolution ground blades, flowers, leaves, and pebbles when zoomed in."""
        z = self.render_zoom
        vw, vh = self._active_view_size()
        tile_sz = 120
        tx0 = max(0, int(self.camera_x // tile_sz))
        ty0 = max(0, int(self.camera_y // tile_sz))
        tx1 = int((self.camera_x + vw) // tile_sz)
        ty1 = int((self.camera_y + vh) // tile_sz)
        screen = self.screen
        draw_line = pygame.draw.line
        draw_circle = pygame.draw.circle
        draw_ellipse = pygame.draw.ellipse
        lw = max(1, int(round(1.1 * z)))
        for ty in range(ty0, ty1 + 1):
            for tx in range(tx0, tx1 + 1):
                for kind, wx, wy, c1, c2, c3 in self._get_ground_tile_items(season, tx, ty):
                    sx = int(round((wx - self.camera_x) * z))
                    sy = int(round((wy - self.camera_y) * z))
                    if kind == "tuft":
                        draw_line(screen, c1, (sx, sy), (sx - int(round(2.4 * z)), sy - int(round(5.4 * z))), lw)
                        draw_line(screen, c2, (sx + int(round(2.0 * z)), sy), (sx + int(round(3.4 * z)), sy - int(round(4.6 * z))), lw)
                        if c3 is not None:
                            draw_circle(screen, c3, (sx + int(round(1.2 * z)), sy - int(round(2.4 * z))), max(2, int(round(1.5 * z))))
                    elif kind == "sedge":
                        draw_line(screen, c1, (sx, sy), (sx - int(round(2.2 * z)), sy - int(round(6.2 * z))), lw)
                        draw_line(screen, c2, (sx + int(round(2.2 * z)), sy), (sx + int(round(2.6 * z)), sy - int(round(5.0 * z))), lw)
                    elif kind == "puddle":
                        pw = max(6, int(round(12 * z)))
                        ph = max(4, int(round(6 * z)))
                        draw_ellipse(screen, c1, (sx - pw // 2, sy - ph // 2, pw, ph))
                    elif kind == "pine":
                        draw_line(screen, c1, (sx - int(round(2.6 * z)), sy), (sx + int(round(2.6 * z)), sy + int(round(2.0 * z))), lw)
                        draw_line(screen, c1, (sx - int(round(1.6 * z)), sy + int(round(2.2 * z))), (sx + int(round(2.0 * z)), sy - int(round(1.0 * z))), lw)
                        if c2 is not None:
                            draw_circle(screen, c2, (sx + int(round(3.5 * z)), sy - int(round(2.0 * z))), max(2, int(round(1.9 * z))))
                    elif kind == "leaf":
                        lr = max(2, int(round(c2 * z)))
                        draw_ellipse(screen, c1, (sx - lr, sy - max(2, lr // 2), lr * 2, max(3, int(round(lr * 1.3)))))
                    else:
                        mr = max(2, int(round(c2 * z)))
                        draw_circle(screen, c1, (sx, sy), mr)

    def _draw_biome_background(self):
        season = self.world.season
        if getattr(self.world, '_elevation_dirty_chunks', None):
            self._bg_base_key = None
            self._zoom_bg_cache = None
        if self._bg_base_key != season or self._bg_base_surf is None or self._bg_cache_surf is None:
            if self.is_large_world and getattr(self.world, 'biomes_enabled', False):
                biome_surf = self._get_biome_surface(season)
                base_bg = pygame.transform.smoothscale(
                    biome_surf, (config.SCREEN_WIDTH, config.SCREEN_HEIGHT)
                )
            else:
                base_bg = pygame.Surface((config.VIEW_WIDTH, config.VIEW_HEIGHT))
                base_bg.fill(self.world.get_bg_color())
            self._bake_ground_mottling(base_bg, season)
            if hasattr(self.world, 'render_elevation_onto'):
                self.world.render_elevation_onto(base_bg, season)
            obs_bg = base_bg.copy()
            self._bake_ground_details(obs_bg, season)
            if pygame.display.get_surface() is not None:
                base_bg = base_bg.convert()
                obs_bg = obs_bg.convert()
            self._bg_base_key = season
            self._bg_base_surf = base_bg
            self._bg_cache_key = season
            self._bg_cache_surf = obs_bg
            self._ground_tile_cache.clear()

        sw, sh = self.screen.get_size()
        z = self.render_zoom
        if z <= 1.01:
            vx = max(0, min(config.SCREEN_WIDTH - sw, int(round(self.camera_x))))
            vy = max(0, min(config.SCREEN_HEIGHT - sh, int(round(self.camera_y))))
            self.screen.blit(
                self._bg_cache_surf,
                (0, 0),
                area=pygame.Rect(vx, vy, sw, sh),
            )
            return

        bg_w, bg_h = self._bg_base_surf.get_size()
        src_w = min(bg_w, int(math.ceil(sw / z)) + 1)
        src_h = min(bg_h, int(math.ceil(sh / z)) + 1)
        vx = max(0, min(bg_w - src_w, int(math.floor(self.camera_x))))
        vy = max(0, min(bg_h - src_h, int(math.floor(self.camera_y))))
        dst_w = max(sw, int(round(src_w * z)))
        dst_h = max(sh, int(round(src_h * z)))
        zk = (season, vx, vy, src_w, src_h, dst_w, dst_h)
        if zk != self._zoom_bg_cache_key or self._zoom_bg_cache is None:
            sub = self._bg_base_surf.subsurface(pygame.Rect(vx, vy, src_w, src_h))
            self._zoom_bg_cache = pygame.transform.scale(sub, (dst_w, dst_h))
            self._zoom_bg_cache_key = zk
        off_x = int(round((vx - self.camera_x) * z))
        off_y = int(round((vy - self.camera_y) * z))
        self.screen.blit(self._zoom_bg_cache, (off_x, off_y))
        self._draw_zoomed_ground_details(season)

    def _stagger_later_animal_age(self, animal):
        animal.age = random.randint(0, int(animal.lifespan * 0.45))
        if animal.species in ('sparrow', 'hawk', 'vulture'):
            if animal.age >= config.SEASON_LENGTH:
                animal.is_adult = True
        else:
            adult_age = min(animal.lifespan * 0.2, config.SEASON_LENGTH * 2)
            if animal.age > adult_age:
                animal.is_adult = True
                if hasattr(animal, 'was_adult'):
                    animal.was_adult = True

    def _init_animals(self, num_rabbits, num_deer, num_wolves, num_fish, num_snakes, num_sparrows, num_hawks, num_vultures=0, num_squirrels=0, num_beavers=0, num_foxes=0, num_bears=0, stagger_later=False):
        # Spawn rabbits in burrow warrens (max 4) plus lone rabbits
        r_idx = 0
        while r_idx < num_rabbits:
            rem = num_rabbits - r_idx
            make_warren = (rem >= 2 and random.random() < 0.72)
            if make_warren:
                w_size = min(rem, random.randint(2, config.RABBIT_WARREN_MAX_SIZE))
                ax = ry = None
                for _ in range(30):
                    cx_r = random.randint(80, max(90, config.SCREEN_WIDTH - 80))
                    cy_r = random.randint(80, max(90, config.SCREEN_HEIGHT - 80))
                    if not self.world.in_water(cx_r, cy_r):
                        if not any(math.hypot(cx_r - d.x, cy_r - d.y) < d.radius + 30 for d in getattr(self.world, 'snake_dens', ())):
                            if not any(math.hypot(cx_r - ob.x, cy_r - ob.y) < 55 for ob in self.world.burrows):
                                ax, ry = cx_r, cy_r
                                break
                if ax is not None:
                    b = Burrow(ax, ry)
                    self.world.burrows.append(b)
                    warren = Pack('rabbit')
                    b.warren = warren
                    warren.home_burrow = b
                    for j in range(w_size):
                        rx = max(20, min(config.SCREEN_WIDTH - 20, ax + random.randint(-28, 28)))
                        ry_j = max(20, min(config.SCREEN_HEIGHT - 20, ry + random.randint(-28, 28)))
                        if self.world.in_water(rx, ry_j):
                            rx, ry_j = ax, ry
                        rab = Rabbit(rx, ry_j)
                        rab.gender = "female" if j % 2 == 0 else "male"
                        rab.home_burrow = b
                        b.add_occupant(rab)
                        if rab.gender == "female" and b.owner_female is None:
                            b.owner_female = rab
                        elif rab.gender == "male" and b.owner_male is None:
                            b.owner_male = rab
                        warren.add_member(rab)
                        if stagger_later:
                            self._stagger_later_animal_age(rab)
                        self.animals.append(rab)
                    r_idx += w_size
                    continue
            x = random.randint(20, max(30, config.SCREEN_WIDTH - 20))
            y = random.randint(20, max(30, config.SCREEN_HEIGHT - 20))
            if not self.world.in_water(x, y):
                rab = Rabbit(x, y)
                rab.gender = "female" if r_idx % 2 == 0 else "male"
                if stagger_later:
                    self._stagger_later_animal_age(rab)
                self.animals.append(rab)
            r_idx += 1

        # Spawn deer in herds (max 6) plus ~20% lone deer
        d_idx = 0
        while d_idx < num_deer:
            rem = num_deer - d_idx
            if rem >= 2 and random.random() < 0.80:
                h_size = min(rem, random.randint(2, config.DEER_MAX_PACK_SIZE))
                ax, ay = config.SCREEN_WIDTH * 0.5, config.SCREEN_HEIGHT * 0.5
                for _ in range(30):
                    cx_d = random.randint(80, max(90, config.SCREEN_WIDTH - 80))
                    cy_d = random.randint(80, max(90, config.SCREEN_HEIGHT - 80))
                    if not self.world.in_water(cx_d, cy_d):
                        ax, ay = cx_d, cy_d
                        break
                herd = Pack('deer')
                for j in range(h_size):
                    dx_d = max(20, min(config.SCREEN_WIDTH - 20, ax + random.randint(-42, 42)))
                    dy_d = max(20, min(config.SCREEN_HEIGHT - 20, ay + random.randint(-42, 42)))
                    if self.world.in_water(dx_d, dy_d):
                        dx_d, dy_d = ax, ay
                    deer = Deer(dx_d, dy_d, pack=herd)
                    deer.gender = "female" if j % 2 == 0 else "male"
                    if stagger_later:
                        self._stagger_later_animal_age(deer)
                    self.animals.append(deer)
                d_idx += h_size
            else:
                x = random.randint(20, max(30, config.SCREEN_WIDTH - 20))
                y = random.randint(20, max(30, config.SCREEN_HEIGHT - 20))
                if not self.world.in_water(x, y):
                    deer = Deer(x, y, lone=True)
                    deer.gender = "female" if d_idx % 2 == 0 else "male"
                    if stagger_later:
                        self._stagger_later_animal_age(deer)
                    self.animals.append(deer)
                d_idx += 1

        for idx in range(num_squirrels):
            x = random.randint(0, config.SCREEN_WIDTH)
            y = random.randint(0, config.SCREEN_HEIGHT)
            if not self.world.in_water(x, y):
                squirrel = Squirrel(x, y)
                squirrel.gender = "female" if idx % 2 == 0 else "male"
                self.animals.append(squirrel)

        col_size = max(2, config.BEAVER_COLONY_START_SIZE)
        num_colonies = max(1, (num_beavers + col_size - 1) // col_size) if num_beavers > 0 else 0
        colony_leaders = {}
        for idx in range(num_beavers):
            c_idx = min(num_colonies - 1, idx // col_size)
            member_i = idx % col_size
            cx = config.SCREEN_WIDTH * ((c_idx + 1) / (num_colonies + 1))
            cx = max(140.0, min(config.SCREEN_WIDTH - 140.0, cx))
            x = max(50.0, min(config.SCREEN_WIDTH - 50.0, cx + random.uniform(-110.0, 110.0)))
            ry_top, ry_bot = self.world.river.bounds_at(x)
            y = random.uniform(ry_top + 8, ry_bot - 8)
            gender = "female" if member_i % 2 == 0 else "male"
            leader_set = colony_leaders.setdefault(c_idx, set())
            is_leader = gender not in leader_set
            if is_leader:
                leader_set.add(gender)
            beaver = Beaver(x, y, home_dam=None, colony_id=c_idx, is_colony_leader=is_leader)
            beaver.gender = gender
            self.animals.append(beaver)

        # Spawn wolves in packs (max 5); in large world with >=8 wolves, guarantee 2 well-separated packs of 4
        w_idx = 0
        if self.is_large_world and num_wolves >= 8:
            pack_anchors = []
            for p_num, p_size in enumerate((4, 4)):
                wolf_pack = Pack('wolf')
                anchor_x, anchor_y = (
                    config.SCREEN_WIDTH * (0.28 if p_num == 0 else 0.72),
                    config.SCREEN_HEIGHT * (0.26 if p_num == 0 else 0.72),
                )
                for _ in range(60):
                    ax = random.randint(150, max(160, config.SCREEN_WIDTH - 150))
                    ay = random.randint(100, max(110, config.SCREEN_HEIGHT - 100))
                    if self.world.in_water(ax, ay):
                        continue
                    if any(math.hypot(ax - px_a, ay - py_a) < 600.0 for px_a, py_a in pack_anchors):
                        continue
                    anchor_x, anchor_y = ax, ay
                    break
                pack_anchors.append((anchor_x, anchor_y))
                for j in range(p_size):
                    x = max(20, min(config.SCREEN_WIDTH - 20, anchor_x + random.randint(-45, 45)))
                    y = max(20, min(config.SCREEN_HEIGHT - 20, anchor_y + random.randint(-45, 45)))
                    if self.world.in_water(x, y):
                        x, y = anchor_x, anchor_y
                    wolf = Wolf(x, y, pack=wolf_pack)
                    wolf.gender = "female" if j % 2 == 0 else "male"
                    if stagger_later:
                        self._stagger_later_animal_age(wolf)
                    self.animals.append(wolf)
                w_idx += p_size
        while w_idx < num_wolves:
            rem = num_wolves - w_idx
            if w_idx == 0 or (rem >= 2 and random.random() < 0.80):
                p_size = min(rem, random.randint(min(2, rem), min(config.WOLF_MAX_PACK_SIZE, rem)))
                wolf_pack = Pack('wolf')
                anchor_x, anchor_y = config.SCREEN_WIDTH // 2, config.SCREEN_HEIGHT // 4
                for _ in range(40):
                    ax = random.randint(150, max(160, config.SCREEN_WIDTH - 150))
                    ay = random.randint(100, max(110, config.SCREEN_HEIGHT - 100))
                    if not self.world.in_water(ax, ay):
                        anchor_x, anchor_y = ax, ay
                        break
                for j in range(p_size):
                    x = max(20, min(config.SCREEN_WIDTH - 20, anchor_x + random.randint(-45, 45)))
                    y = max(20, min(config.SCREEN_HEIGHT - 20, anchor_y + random.randint(-45, 45)))
                    if self.world.in_water(x, y):
                        x, y = anchor_x, anchor_y
                    wolf = Wolf(x, y, pack=wolf_pack)
                    wolf.gender = "female" if j % 2 == 0 else "male"
                    if stagger_later:
                        self._stagger_later_animal_age(wolf)
                    self.animals.append(wolf)
                w_idx += p_size
            else:
                x = random.randint(60, max(70, config.SCREEN_WIDTH - 60))
                y = random.randint(60, max(70, config.SCREEN_HEIGHT - 60))
                if self.world.in_water(x, y):
                    x, y = config.SCREEN_WIDTH // 2, config.SCREEN_HEIGHT // 4
                wolf = Wolf(x, y, lone=True)
                wolf.gender = "female" if w_idx % 2 == 0 else "male"
                if stagger_later:
                    self._stagger_later_animal_age(wolf)
                self.animals.append(wolf)
                w_idx += 1

        has_lakes = getattr(self.world.river, 'has_end_lakes', False)
        fish_x_lo = int(max(30, self.world.river.right_lake_start_x - 180)) if has_lakes else 25
        fish_x_hi = config.SCREEN_WIDTH - 25
        for idx in range(num_fish):
            x = random.randint(fish_x_lo, fish_x_hi)
            ry_top, ry_bot = self.world.river.bounds_at(x)
            y = random.randint(int(ry_top) + 8, max(int(ry_top) + 9, int(ry_bot) - 8))
            fish = Fish(x, y)
            fish.gender = "female" if idx % 2 == 0 else "male"
            if stagger_later:
                self._stagger_later_animal_age(fish)
            self.animals.append(fish)

        dens = getattr(self.world, 'snake_dens', [])
        for idx in range(num_snakes):
            if dens:
                den = dens[idx % len(dens)]
                x = max(20, min(config.SCREEN_WIDTH - 20, den.x + random.randint(-12, 12)))
                y = max(20, min(config.SCREEN_HEIGHT - 20, den.y + random.randint(-12, 12)))
                if self.world.in_water(x, y):
                    x, y = den.x, den.y
                snake = Snake(x, y, home_den=den)
            else:
                x = random.randint(0, config.SCREEN_WIDTH)
                y = random.randint(0, config.SCREEN_HEIGHT)
                if self.world.in_water(x, y):
                    continue
                snake = Snake(x, y)
            snake.gender = "female" if idx % 2 == 0 else "male"
            snake.ticks_since_meal = random.randint(0, int(config.SNAKE_YEAR_TICKS * 0.75))
            if stagger_later:
                self._stagger_later_animal_age(snake)
            self.animals.append(snake)

        for idx in range(num_sparrows):
            x = random.randint(0, config.SCREEN_WIDTH)
            y = random.randint(0, config.SCREEN_HEIGHT)
            sparrow = Sparrow(x, y)
            sparrow.gender = "female" if idx % 2 == 0 else "male"
            if stagger_later:
                self._stagger_later_animal_age(sparrow)
            self.animals.append(sparrow)

        for idx in range(num_hawks):
            x = random.randint(0, config.SCREEN_WIDTH)
            y = random.randint(0, config.SCREEN_HEIGHT)
            hawk = Hawk(x, y)
            hawk.gender = "female" if idx % 2 == 0 else "male"
            if stagger_later:
                self._stagger_later_animal_age(hawk)
            self.animals.append(hawk)

        for idx in range(num_vultures):
            x = random.randint(0, config.SCREEN_WIDTH)
            y = random.randint(0, config.SCREEN_HEIGHT)
            vulture = Vulture(x, y)
            vulture.gender = "female" if idx % 2 == 0 else "male"
            if stagger_later:
                self._stagger_later_animal_age(vulture)
            self.animals.append(vulture)

        for idx in range(num_foxes):
            for _ in range(25):
                x = random.randint(45, config.SCREEN_WIDTH - 45)
                y = random.randint(45, config.SCREEN_HEIGHT - 45)
                if not self.world.in_water(x, y):
                    break
            fox = Fox(x, y)
            fox.gender = "female" if idx % 2 == 0 else "male"
            fox.is_adult = True
            fox.was_adult = True
            fox.age = random.randint(config.FOX_PUP_GROWTH_TICKS + 1, int(fox.lifespan * 0.45))
            fox.hunger = fox.max_hunger * random.uniform(0.76, 0.92)
            self.animals.append(fox)

        for idx in range(num_bears):
            for _ in range(25):
                x = random.randint(60, config.SCREEN_WIDTH - 60)
                y = random.randint(60, config.SCREEN_HEIGHT - 60)
                if not self.world.in_water(x, y):
                    break
            bear = Bear(x, y)
            bear.gender = "female" if idx % 2 == 0 else "male"
            bear.is_adult = True
            bear.was_adult = True
            bear.age = random.randint(config.BEAR_CUB_GROWTH_TICKS + 1, int(bear.lifespan * 0.40))
            bear.hunger = bear.max_hunger * random.uniform(0.65, 0.85)
            bear.current_season = self.world.season
            bear.last_season = self.world.season
            self.animals.append(bear)

    def update(self):
        previous_season = self.world.season
        self.world.update()
        if (
            self.initial_herbivore_season_active
            and previous_season == "spring"
            and self.world.season == "summer"
        ):
            wolves, fish, snakes, sparrows, hawks, vultures, foxes, bears = self.later_animal_counts
            self._init_animals(0, 0, wolves, fish, snakes, sparrows, hawks, num_vultures=vultures, num_foxes=foxes, num_bears=bears, stagger_later=True)
            self.initial_herbivore_season_active = False

        self.world.spatial_hash.clear()
        for entity in self.animals:
            self.world.spatial_hash.insert(entity)
        self.world.rebuild_plant_hash_if_needed()
        self.world.rebuild_animal_indices(self.animals)

        hunt_sp = {'wolf', 'snake', 'hawk', 'fox', 'bear', 'bear_cat'}
        for animal in self.animals:
            animal.update(self.world, self.animals)
            if animal.species in hunt_sp:
                animal.hunt(self.animals, self.world)

        if hasattr(self.world, 'hatched_animals') and self.world.hatched_animals:
            self.animals.extend(self.world.hatched_animals)
            self.world.hatched_animals.clear()

        self.world.eggs = [e for e in self.world.eggs if not e.dead]
        self.animals = [a for a in self.animals if not a.dead]

        if self._player_toast[1] > 0:
            self._player_toast = (self._player_toast[0], self._player_toast[1] - 1)
        if getattr(self, 'house_cat', None) is not None:
            if getattr(self.house_cat, 'just_mated_with_bear', False):
                self.house_cat.just_mated_with_bear = False
                if self.is_player_view():
                    self._player_toast = ("The fluffy cat mated with a bear! A Bear-Cat was born!", 220)
            elif getattr(self.house_cat, 'just_got_self_conscious', False):
                self.house_cat.just_got_self_conscious = False
                if self.is_player_view():
                    self._player_toast = ("Everyone judged the 6.7x cat! It's slimming down...", 220)
        if self.player_animal is not None and not self.player_animal.dead:
            self._player_ticks_alive += 1
            p_cur = self.player_animal
            if getattr(p_cur, '_player_combat_toast', None):
                self._player_toast = (p_cur._player_combat_toast, 150)
                p_cur._player_combat_toast = None
            elif getattr(p_cur, '_newly_joined_packmate', False):
                p_cur._newly_joined_packmate = False
                self._player_toast = ("A surrounding wolf joined your pack!", 180)
            elif getattr(p_cur, '_just_den_disappeared', False):
                p_cur._just_den_disappeared = False
                self._player_toast = ("Your fox litter grew up! Your nursery burrow disappeared.", 210)
            elif getattr(p_cur, '_just_had_beaver_kits', 0):
                n_k = p_cur._just_had_beaver_kits
                p_cur._just_had_beaver_kits = 0
                self._player_toast = (f"Spring arrival! {n_k} beaver kit{'s' if n_k > 1 else ''} born at your dam!", 220)
            elif getattr(p_cur, '_just_finished_rest', False):
                p_cur._just_finished_rest = False
                self._player_toast = ("Fully rested!", 140)
            if p_cur.species == "deer" and p_cur.gender == "female" and getattr(p_cur, 'pack', None) is not None:
                cur_fawns = {
                    id(m): m for m in p_cur.pack.members
                    if m is not p_cur
                    and not m.dead
                    and not m.is_adult
                    and p_cur in (getattr(m, 'parents', None) or [])
                }
                for fid in cur_fawns:
                    if fid not in self._player_known_fawns:
                        self._player_toast = ("Your fawn was born! It will follow you until it grows up.", 240)
                for old_fid in self._player_known_fawns:
                    if old_fid not in cur_fawns:
                        self._player_toast = ("Your fawn grew up and set off on its own!", 220)
                self._player_known_fawns = set(cur_fawns.keys())
            elif p_cur.species == "wolf" and getattr(p_cur, 'pack', None) is not None:
                cur_pups = {
                    id(m): m for m in p_cur.pack.members
                    if m is not p_cur
                    and not m.dead
                    and not m.is_adult
                    and p_cur in (getattr(m, 'parents', None) or [])
                }
                for pid in cur_pups:
                    if pid not in self._player_known_pack_kids:
                        self._player_toast = ("A wolf pup was born into your family pack!", 240)
                for old_pid in self._player_known_pack_kids:
                    if old_pid not in cur_pups:
                        self._player_toast = ("Your wolf pup grew up and set off on its own!", 220)
                self._player_known_pack_kids = set(cur_pups.keys())
            elif p_cur.species == "bear" and p_cur.gender == "female":
                cur_cubs = {
                    id(c): c for c in getattr(p_cur, 'cubs', [])
                    if not c.dead and not c.is_adult
                }
                for cid in cur_cubs:
                    if cid not in self._player_known_cubs:
                        self._player_toast = ("Your bear cub was born! It will follow you until grown.", 240)
                for old_cid in self._player_known_cubs:
                    if old_cid not in cur_cubs:
                        self._player_toast = ("Your bear cub grew up!", 220)
                self._player_known_cubs = set(cur_cubs.keys())
            elif p_cur.species in ("sparrow", "hawk", "vulture"):
                if getattr(p_cur, '_just_laid_player_eggs', 0) > 0:
                    n_laid = p_cur._just_laid_player_eggs
                    p_cur._just_laid_player_eggs = 0
                    self._player_toast = (f"Laid {n_laid} egg{'s' if n_laid > 1 else ''}! Protect your home tree!", 220)
                hn = getattr(p_cur, 'home_nest', None)
                cur_chicks = {
                    id(c): c for c in getattr(hn, 'chicks', [])
                    if not c.dead and getattr(c, 'is_nestling', False)
                } if hn is not None else {}
                for cid in cur_chicks:
                    if cid not in self._player_known_chicks:
                        p_cur.player_offspring_count = getattr(p_cur, 'player_offspring_count', 0) + 1
                        self._player_toast = ("Your eggs hatched! Bring extra food to feed your chicks in the nest!", 240)
                for old_cid in self._player_known_chicks:
                    if old_cid not in cur_chicks:
                        self._player_toast = ("A chick grew up and left the nest!", 220)
                self._player_known_chicks = set(cur_chicks.keys())
            elif p_cur.species == "squirrel" and getattr(p_cur, '_just_had_squirrel_kids', 0) > 0:
                n_kids = p_cur._just_had_squirrel_kids
                p_cur._just_had_squirrel_kids = 0
                self._player_toast = (f"{n_kids} baby squirrels were born!", 220)

    def _get_vision_polar_lut(self, small_side):
        """Precompute normalized polar coordinates & angular ray indices per pixel once per mask resolution."""
        lut = self._vision_polar_lut.get(small_side)
        if lut is not None:
            return lut
        half = small_side * 0.5
        inv_half = 1.0 / half
        n_rays = 48
        ang_scale = n_rays / math.tau
        rows = []
        for py in range(small_side):
            dy = py + 0.5 - half
            dy2 = dy * dy
            row = []
            for px in range(small_side):
                dx = px + 0.5 - half
                r_u = math.sqrt(dx * dx + dy2) * inv_half
                ang = math.atan2(dy, dx)
                if ang < 0.0:
                    ang += math.tau
                pos = ang * ang_scale
                i0 = int(pos) % n_rays
                i1 = (i0 + 1) % n_rays
                f = pos - int(pos)
                row.append((r_u, i0, i1, f))
            rows.append(row)
        self._vision_polar_lut[small_side] = rows
        return rows

    def _draw_player_vision_mask(self, vis_inner, vis_outer, dark_t):
        """Apply smooth, directional elevation-aware radial fog-of-war centered on the player."""
        step = int(round(dark_t * 10))
        pa = self.player_animal
        sp = getattr(pa, 'species', 'deer')
        is_surface_smooth = (
            not getattr(pa, 'flying', False)
            and getattr(pa, 'in_tree', None) is None
            and getattr(pa, 'climbing_tree', None) is None
            and getattr(pa, 'in_cave', None) is None
            and not getattr(pa, 'underground_mode', False)
            and getattr(pa, 'on_cliff', None) is None
        )
        if is_surface_smooth and hasattr(self.world, 'get_smooth_elevation'):
            viewer_elev = self.world.get_smooth_elevation(pa.x, pa.y)
        elif hasattr(self.world, 'get_entity_elevation'):
            viewer_elev = self.world.get_entity_elevation(pa)
        else:
            viewer_elev = 0.0
        px_cell = int(pa.x // 16)
        py_cell = int(pa.y // 16)
        ve_key = int(round(viewer_elev * 4.0))
        z_cur = max(0.5, float(getattr(self, 'render_zoom', 1.0)))
        cache_key = (sp, step, vis_outer, round(z_cur, 2), px_cell, py_cell, ve_key)
        cached = self._vision_masks.get(cache_key)
        if cached is None:
            if len(self._vision_masks) >= 24:
                self._vision_masks.clear()
            n_rays = 48
            smooth_fn = getattr(self.world, 'get_smooth_elevation', None)
            if smooth_fn is not None and not getattr(pa, 'underground_mode', False):
                vis_world = vis_outer / z_cur
                base_wx, base_wy = float(pa.x), float(pa.y)
                raw_m = []
                for ri in range(n_rays):
                    ang = ri * (math.tau / n_rays)
                    ca, sa = math.cos(ang), math.sin(ang)
                    max_up = 0.0
                    sum_down = 0.0
                    for frac_r in (0.22, 0.42, 0.62, 0.82, 1.0):
                        sx_r = base_wx + ca * (vis_world * frac_r)
                        sy_r = base_wy + sa * (vis_world * frac_r)
                        s_e = smooth_fn(sx_r, sy_r)
                        diff = s_e - viewer_elev
                        if diff > max_up:
                            max_up = diff
                        elif diff < 0.0:
                            sum_down += -diff
                    avg_down = sum_down * 0.2
                    m_r = 1.0 - min(0.52, max_up * 0.22) + min(0.35, avg_down * 0.14)
                    raw_m.append(max(0.46, min(1.35, m_r)))
                # 3 passes of circular smoothing so elevation transitions never look boxy or jagged
                ray_mults = raw_m
                for _ in range(3):
                    ray_mults = [
                        0.25 * ray_mults[(i - 1) % n_rays] + 0.50 * ray_mults[i] + 0.25 * ray_mults[(i + 1) % n_rays]
                        for i in range(n_rays)
                    ]
            else:
                ray_mults = [1.0] * n_rays

            max_m = max(1.0, max(ray_mults))
            eff_max_r = int(math.ceil(vis_outer * max_m)) + 8
            side = eff_max_r * 2 + 2
            small_side = 128
            lut = self._get_vision_polar_lut(small_side)
            small = pygame.Surface((small_side, small_side), pygame.SRCALPHA)
            r_in_u = vis_inner / float(eff_max_r)
            r_out_u = vis_outer / float(eff_max_r)
            span_u = max(1e-4, r_out_u - r_in_u)
            inside_a = int(round(138 * (step / 10.0)))
            a_span = 255 - inside_a
            pix = pygame.PixelArray(small)
            map_rgba = small.map_rgb
            for py in range(small_side):
                row_lut = lut[py]
                for px in range(small_side):
                    r_u, i0, i1, frac = row_lut[px]
                    m_dir = ray_mults[i0] + (ray_mults[i1] - ray_mults[i0]) * frac
                    eff_r = r_u / m_dir
                    if eff_r <= r_in_u:
                        a = inside_a
                    elif eff_r >= r_out_u:
                        a = 255
                    else:
                        t = (eff_r - r_in_u) / span_u
                        t = t * t * (3.0 - 2.0 * t)
                        a = int(round(inside_a + a_span * t))
                    pix[px, py] = map_rgba((5, 9, 13, a))
            del pix
            mask = pygame.transform.smoothscale(small, (side, side))
            if pygame.display.get_surface() is not None:
                mask = mask.convert_alpha()
            cached = (mask, side)
            self._vision_masks[cache_key] = cached

        mask, side = cached
        px_s, py_s = self._w2si(self.player_animal.x, self.player_animal.y)
        mx = px_s - side // 2
        my = py_s - side // 2
        self.screen.blit(mask, (mx, my))

        fog_col = (5, 9, 13)
        vw, vh = self.screen.get_size()
        m_right = mx + side
        m_bot = my + side
        if my > 0:
            pygame.draw.rect(self.screen, fog_col, (0, 0, vw, min(vh, my)))
        if m_bot < vh:
            top_b = max(0, m_bot)
            pygame.draw.rect(self.screen, fog_col, (0, top_b, vw, vh - top_b))
        band_top = max(0, my)
        band_bot = min(vh, m_bot)
        if band_bot > band_top:
            if mx > 0:
                pygame.draw.rect(self.screen, fog_col, (0, band_top, min(vw, mx), band_bot - band_top))
            if m_right < vw:
                left_r = max(0, m_right)
                pygame.draw.rect(self.screen, fog_col, (left_r, band_top, vw - left_r, band_bot - band_top))

    def player_sleep_through_night(self):
        """Skip to right before morning while simulating the night across the whole map."""
        p = self.player_animal
        if p is None or p.dead or p.species not in ('rabbit', 'wolf', 'fox', 'bear', 'sparrow', 'hawk', 'vulture', 'snake', 'squirrel', 'beaver'):
            return (False, None)
        is_bird = p.species in ('sparrow', 'hawk', 'vulture')
        if p.species == 'rabbit' and getattr(p, 'in_log', None) is None:
            hb = getattr(p, 'home_burrow', None)
            if hb is None or not (getattr(p, 'is_hidden', False) or getattr(p, 'underground_mode', False)):
                return (False, "Hide inside your burrow Sleep room ([B] + [V]/[1]) or a fallen log to sleep!")
            if not hb.get_rooms('sleep'):
                return (False, "Carve & dedicate a Sleep room ([V] hold + [1]) to sleep inside your burrow!")
            rm_s = hb.room_at(p.x, p.y, margin=4.0)
            if rm_s is None or rm_s.purpose != 'sleep':
                return (False, "Move into a Sleep room ([V] + [1]) to sleep through the night!")
        if is_bird and (getattr(p, 'in_tree', None) is None or getattr(p, 'flying', False)):
            return (False, "Land in a tree [Space] to sleep through the night!")
        if p.species == 'squirrel' and getattr(p, 'in_tree', None) is None and not getattr(p, 'in_tree_cache', False):
            return (False, "Climb into a tree [C] (or cache [B]) to sleep through the night!")
        if p.species == 'beaver' and not getattr(p, 'in_dam', False):
            return (False, "Dive into a dam [Space]+[B] to sleep through the night!")
        day_tick = self.world.get_day_tick()
        if day_tick < config.DAY_LENGTH:
            return (False, "You can sleep through the night once night falls!")
        ticks_to_sim = (config.FULL_DAY_LENGTH - day_tick) - 40
        if ticks_to_sim <= 5:
            return (False, "Morning is already here!")

        start_h = p.hunger
        start_t = p.thirst
        had_reserves = (start_h > 0 and start_t > 0)
        was_in_log = bool(p.species in ('rabbit', 'fox') and getattr(p, 'in_log', None) is not None)
        was_burrowed = bool(
            (p.species == 'rabbit' and not was_in_log and getattr(p, 'home_burrow', None) is not None)
            or (p.species == 'fox' and getattr(p, 'in_burrow', False))
        )
        was_in_dam = bool(p.species == 'beaver' and getattr(p, 'in_dam', False))
        sleep_tree = getattr(p, 'in_tree', None) if (is_bird or p.species == 'squirrel') else None
        was_in_tree = bool((is_bird or p.species == 'squirrel') and sleep_tree is not None)
        was_snake_hidden = bool(p.species == 'snake' and getattr(p, 'is_hidden', False))
        p.is_hidden = bool(was_burrowed or was_in_log or was_in_dam or was_in_tree or was_snake_hidden)
        p.state = "SLEEPING"
        p.player_input = {'dx': 0.0, 'dy': 0.0, 'sprint': False, 'sneak': False, 'hold_q': False, 'hold_b': False, 'hold_v': False, 'hold_n': False}

        for step_i in range(ticks_to_sim):
            if was_in_tree and sleep_tree is not None and not sleep_tree.dead:
                if is_bird:
                    p.flying = False
                p.in_tree = sleep_tree
                if p.perch_position is not None:
                    p.x, p.y = p.perch_position
            if was_in_log and getattr(p, 'in_log', None) is not None:
                p.x, p.y = float(p.in_log.x), float(p.in_log.y)
            if was_in_dam:
                p.in_dam = True
                dam_p = getattr(p, 'home_dam', None) or getattr(self.world, 'beaver_dam', None)
                if dam_p is not None and hasattr(p, '_clamp_inside_dam'):
                    p._clamp_inside_dam(dam_p)
            if p.species == 'snake':
                p.warmth = max(45.0, getattr(p, 'warmth', 60.0))
            p.is_hidden = bool(was_burrowed or was_in_log or was_in_dam or was_in_tree or was_snake_hidden)
            p.state = "SLEEPING"
            if getattr(p, 'retaliate_timer', 0) > 0:
                p.retaliate_timer = 0
                p.retaliate_target = None
            self.update()
            if had_reserves and p.health <= 1.0:
                p.health = 1.0
            if p.dead:
                return (False, "You did not survive the night...")
            if (not self.headless) and step_i % 250 == 0:
                pygame.event.pump()
                pct = int(round((step_i / max(1, ticks_to_sim)) * 100))
                banner = self.font.render(f"Sleeping through the night... {pct}%", True, (240, 244, 250))
                bw, bh = banner.get_width() + 34, 42
                bx = (config.VIEW_WIDTH - bw) // 2
                by = (config.VIEW_HEIGHT - bh) // 2
                box = pygame.Surface((bw, bh), pygame.SRCALPHA)
                box.fill((12, 16, 24, 220))
                pygame.draw.rect(box, (140, 174, 224, 220), (0, 0, bw, bh), 2, border_radius=10)
                self.screen.blit(box, (bx, by))
                self.screen.blit(banner, banner.get_rect(center=(bx + bw // 2, by + bh // 2)))
                pygame.display.flip()

        drain_h = p.max_hunger * config.PLAYER_SLEEP_NIGHT_DRAIN_RATIO
        drain_t = p.max_thirst * config.PLAYER_SLEEP_NIGHT_DRAIN_RATIO
        p.hunger = max(0.0, start_h - drain_h)
        p.thirst = max(0.0, start_t - drain_t)
        if start_h > p.max_hunger * 0.15:
            p.hunger = max(5.0, p.hunger)
        if start_t > p.max_thirst * 0.15:
            p.thirst = max(5.0, p.thirst)
        p.stamina = p.max_stamina
        if hasattr(p, 'tiredness'):
            p.tiredness = config.PLAYER_MAX_TIREDNESS
            p.is_exhausted = False
        if was_burrowed or was_in_log:
            p.is_hidden = True
            p.state = "SLEEPING"
        elif was_in_dam:
            p.in_dam = True
            p.is_hidden = True
            p.state = "HIDING_IN_DAM"
        elif was_in_tree:
            if is_bird:
                p.flying = False
                p.state = "PERCHED"
                p.is_hidden = bool(sleep_tree.has_leaves(self.world.season)) if p.species == 'sparrow' else True
            else:
                p.state = "HIDING_IN_TREE"
                p.is_hidden = True
            p.in_tree = sleep_tree
        elif was_snake_hidden:
            p.is_hidden = True
            p.state = "HIDING"
        else:
            p.is_hidden = False
            p.state = "WANDERING" if p.species in ('wolf', 'fox') else ("ROAMING" if p.species == 'snake' else "SEARCHING_FOOD")
        return (True, "Slept through the night! Morning is almost here.")

    def player_skip_winter(self):
        """Hibernate inside a snake den to skip the winter season cleanly to Spring."""
        p = self.player_animal
        if p is None or p.dead or p.species != 'snake':
            return (False, None)
        if self.world.season != "winter":
            return (False, "Snakes hibernate in their den during Winter!")
        den = p.is_at_snake_den(self.world)
        if den is None:
            return (False, "Return to a snake den to hibernate and skip winter!")
        p.home_den = den
        p.cover_type = "den"
        p.cover_obj = den
        p.cover_pos = (float(den.x), float(den.y))
        p._enter_cover("den", den, (float(den.x), float(den.y)))
        p.state = "HIBERNATING"
        p.player_input = {'dx': 0.0, 'dy': 0.0, 'sprint': False, 'sneak': False, 'hold_q': False}

        start_h = p.hunger
        start_t = p.thirst
        had_reserves = (start_h > 0 and start_t > 0)
        total_est = max(1, config.SEASON_LENGTH - self.world.season_tick)
        step_i = 0
        while self.world.season == "winter" and not p.dead:
            p.cover_type = "den"
            p.cover_obj = den
            p.x, p.y = float(den.x), float(den.y)
            p.is_hidden = True
            p.state = "HIBERNATING"
            p.warmth = 70.0
            self.update()
            if had_reserves and p.health <= 1.0:
                p.health = 1.0
            if (not self.headless) and step_i % 350 == 0:
                pygame.event.pump()
                pct = min(99, int(round((step_i / total_est) * 100)))
                banner = self.font.render(f"Hibernating in snake den... {pct}%", True, (240, 244, 250))
                bw, bh = banner.get_width() + 34, 42
                bx = (config.VIEW_WIDTH - bw) // 2
                by = (config.VIEW_HEIGHT - bh) // 2
                box = pygame.Surface((bw, bh), pygame.SRCALPHA)
                box.fill((12, 16, 24, 220))
                pygame.draw.rect(box, (176, 134, 224, 220), (0, 0, bw, bh), 2, border_radius=10)
                self.screen.blit(box, (bx, by))
                self.screen.blit(banner, banner.get_rect(center=(bx + bw // 2, by + bh // 2)))
                pygame.display.flip()
            step_i += 1
            if step_i > config.SEASON_LENGTH * 2:
                break

        if p.dead:
            return (False, "Did not survive winter hibernation...")
        p.hunger = max(start_h * 0.65, min(p.max_hunger, start_h))
        p.thirst = max(start_t * 0.70, min(p.max_thirst, start_t))
        p.warmth = 75.0
        p.stamina = p.max_stamina
        p.tiredness = config.PLAYER_MAX_TIREDNESS
        p.is_exhausted = False
        p._leave_cover()
        p.cover_type = None
        p.cover_obj = None
        p.cover_pos = None
        p.state = "ROAMING"
        return (True, "Spring arrived! Woke up refreshed from winter hibernation.")

    def _is_player_sheltered_for_torpor(self):
        p = self.player_animal
        if p is None or p.dead:
            return (False, None)
        sp = p.species
        if getattr(p, 'in_cave', None) is not None:
            return (True, "cave")
        if sp == 'rabbit' and getattr(p, 'home_burrow', None) is not None and (getattr(p, 'is_hidden', False) or getattr(p, 'underground_mode', False)):
            rm_t = p.home_burrow.room_at(p.x, p.y, margin=4.0)
            if rm_t is not None and rm_t.purpose == 'sleep':
                return (True, "burrow")
        if getattr(p, 'in_log', None) is not None:
            return (True, "log")
        if sp == 'fox' and getattr(p, 'in_burrow', False) and getattr(p, 'home_burrow', None) is not None:
            return (True, "fox_burrow")
        if sp == 'beaver' and getattr(p, 'in_dam', False):
            return (True, "dam")
        if sp == 'snake' and getattr(p, 'cover_type', None) == 'den' and getattr(p, 'is_hidden', False):
            return (True, "den")
        if sp in ('sparrow', 'hawk', 'vulture', 'squirrel') and getattr(p, 'in_tree', None) is not None and not getattr(p, 'flying', False):
            if sp == 'squirrel' and hasattr(self.world, 'drey_on_tree'):
                cdrey = self.world.drey_on_tree(p.in_tree)
                if cdrey is not None and not getattr(cdrey, 'dead', False) and cdrey.is_complete:
                    return (True, "drey")
            if p.in_tree.has_leaves(self.world.season) or sp == 'squirrel':
                return (True, "tree")
        if sp == 'bear' and self.world.season == "winter":
            return (True, "bear_den")
        if getattr(p, '_under_pine_cached', False) and self.world.season == "winter":
            return (True, "pine")
        return (False, None)

    def _check_shelter_integrity_ok(self, shelter_kind):
        p = self.player_animal
        if shelter_kind == "burrow":
            b = getattr(p, 'home_burrow', None)
            return b is not None and not getattr(b, 'dead', False) and b.integrity >= 15.0
        if shelter_kind == "fox_burrow":
            fb = getattr(p, 'home_burrow', None)
            return fb is not None and not getattr(fb, 'dead', False) and getattr(fb, 'integrity', 100.0) >= 15.0
        if shelter_kind == "dam":
            d = getattr(p, 'home_dam', None) or getattr(self.world, 'beaver_dam', None)
            return d is not None and d.integrity >= 15.0
        if shelter_kind == "tree":
            tr = getattr(p, 'in_tree', None)
            return tr is not None and not getattr(tr, 'dead', True)
        if shelter_kind == "drey":
            tr = getattr(p, 'in_tree', None)
            cdrey = self.world.drey_on_tree(tr) if (tr is not None and hasattr(self.world, 'drey_on_tree')) else None
            return cdrey is not None and not getattr(cdrey, 'dead', False) and cdrey.is_complete
        return True

    def player_torpor_or_wait(self):
        """Handle [H] (or daytime winter [R]): Snake ambush wait or Winter Torpor/Storm Wait with auto-snapback."""
        p = self.player_animal
        if p is None or p.dead:
            return (False, None)

        # Non-winter hidden Snake ambush wait (snaps back immediately when prey or predator nears)
        if p.species == 'snake' and self.world.season != "winter" and getattr(p, 'is_hidden', False):
            prey_r2 = config.AMBUSH_WAIT_PREY_WAKE_RANGE ** 2
            pred_r2 = config.TORPOR_PREDATOR_WAKE_RANGE ** 2
            allowed_prey = ('rabbit', 'squirrel', 'fish', 'sparrow')
            for step_i in range(600):
                self.update()
                if p.dead:
                    return (False, "Did not survive ambush wait...")
                nearby = self.world.spatial_hash.get_nearby(p.x, p.y)
                for other in nearby:
                    if other is p or getattr(other, 'dead', True):
                        continue
                    d2 = (other.x - p.x) ** 2 + (other.y - p.y) ** 2
                    if other.species in allowed_prey and d2 <= prey_r2 and not getattr(other, 'is_hidden', False) and not getattr(other, 'flying', False):
                        return (True, f"Ambush alert! {other.species.capitalize()} entered strike range ([Q] lunge)!")
                    if other.species in ('wolf', 'fox', 'bear', 'hawk') and d2 <= pred_r2 and not getattr(other, 'is_hidden', False):
                        return (True, f"Danger! {other.species.capitalize()} approached your hiding spot!")
            return (True, "Waited quietly in ambush.")

        sheltered, s_kind = self._is_player_sheltered_for_torpor()
        if not sheltered:
            if p.species == 'snake':
                return (False, "Hide in grass/cover [Space] to ambush-wait [H], or enter a den for winter torpor!")
            return (False, "Enter shelter (burrow/log/dam/den/pine tree) to use Torpor / Storm Wait [H]!")
        if self.world.season != "winter" and getattr(self.world, 'weather', 'clear') != "snow":
            return (False, "Torpor / Storm Wait [H] is used during Winter or Snowstorms (use [R] at night).")

        pred_r2 = config.TORPOR_PREDATOR_WAKE_RANGE ** 2
        was_storm = (getattr(self.world, 'weather', 'clear') == "snow")
        max_ticks = 1400 if was_storm else (config.SEASON_LENGTH if p.species == 'bear' else config.FULL_DAY_LENGTH)
        prev_state = p.state
        p.state = "HIBERNATING" if p.species == 'bear' else "SLEEPING"
        p.player_input = {'dx': 0.0, 'dy': 0.0, 'sprint': False, 'sneak': False, 'hold_q': False, 'hold_b': False, 'hold_n': False}

        wake_reason = None
        for step_i in range(max_ticks):
            p.warmth = config.WARMTH_MAX
            p.tiredness = config.PLAYER_MAX_TIREDNESS
            p.is_exhausted = False
            if p.species == 'bear':
                p.state = "HIBERNATING"
                if getattr(p, 'fat_reserve', 0.0) > 1.0:
                    p.fat_reserve = max(0.0, p.fat_reserve - 0.12)
                    p.hunger = min(p.max_hunger, p.hunger + p.hunger_loss * 0.90)
            self.update()
            if p.dead:
                return (False, "Did not survive torpor...")
            if not self._check_shelter_integrity_ok(s_kind):
                wake_reason = "Shelter integrity failed — snapped awake!"
                break
            if (p.hunger < p.max_hunger * 0.14 and getattr(p, 'fat_reserve', 0.0) <= 1.0) or p.thirst < p.max_thirst * 0.14:
                wake_reason = "Severe hunger or thirst — woke up from torpor!"
                break
            nearby = self.world.spatial_hash.get_nearby(p.x, p.y)
            for other in nearby:
                if other is p or getattr(other, 'dead', True):
                    continue
                if other.species in ('wolf', 'fox', 'bear', 'bear_cat', 'hawk') and config.SPECIES_SIZE_TIER.get(other.species, 2) >= config.SPECIES_SIZE_TIER.get(p.species, 2):
                    if other.species == 'wolf' and p.species == 'wolf' and getattr(other, 'pack', None) is p.pack and p.pack is not None:
                        continue
                    if (other.x - p.x) ** 2 + (other.y - p.y) ** 2 <= pred_r2 and not getattr(other, 'is_hidden', False):
                        wake_reason = f"Snapped awake! {other.species.capitalize()} approached your shelter!"
                        break
            if wake_reason is not None:
                break
            if was_storm and getattr(self.world, 'weather', 'clear') != "snow" and step_i > 30:
                wake_reason = "The snowstorm cleared!"
                break
            if self.world.season == "spring":
                wake_reason = "Spring arrived! Ended winter torpor."
                break

        if wake_reason is None:
            wake_reason = "Finished torpor / storm wait."
        if p.species == 'bear' and p.state == "HIBERNATING":
            p.state = "SEARCHING_FOOD"
        elif s_kind in ("burrow", "fox_burrow", "log", "dam", "tree"):
            p.state = prev_state if prev_state not in ("HIBERNATING",) else "SLEEPING"
        return (True, wake_reason)

    def render(self):
        player_view = self.is_player_view()
        if player_view:
            self._center_camera_on_player()
            z = self._get_player_zoom()
        else:
            self._clamp_camera()
            z = 1.0
        self.render_zoom = z
        self._vis_w, self._vis_h = self._active_view_size()
        self._vis_cached = True

        self._draw_biome_background()

        day_tick = self.world.get_day_tick()
        day_length = config.DAY_LENGTH
        darkness = 0
        if day_tick > day_length:
            night_tick = day_tick - day_length
            half_night = day_length / 2
            if night_tick < half_night:
                darkness = min(150, int((night_tick / half_night) * 150))
            else:
                darkness = min(150, int(((day_length - night_tick) / half_night) * 150))

        if player_view:
            dark_t = min(1.0, max(0.0, darkness / 150.0))
            sp_p = self.player_animal.species
            if sp_p == 'rabbit':
                d_in, d_out = config.PLAYER_RABBIT_VISION_DAY_INNER, config.PLAYER_RABBIT_VISION_DAY_OUTER
                n_in, n_out = config.PLAYER_RABBIT_VISION_NIGHT_INNER, config.PLAYER_RABBIT_VISION_NIGHT_OUTER
            elif sp_p == 'wolf':
                d_in, d_out = config.PLAYER_WOLF_VISION_DAY_INNER, config.PLAYER_WOLF_VISION_DAY_OUTER
                n_in, n_out = config.PLAYER_WOLF_VISION_NIGHT_INNER, config.PLAYER_WOLF_VISION_NIGHT_OUTER
            elif sp_p == 'fox':
                d_in, d_out = config.PLAYER_FOX_VISION_DAY_INNER, config.PLAYER_FOX_VISION_DAY_OUTER
                n_in, n_out = config.PLAYER_FOX_VISION_NIGHT_INNER, config.PLAYER_FOX_VISION_NIGHT_OUTER
            elif sp_p == 'bear':
                d_in, d_out = config.PLAYER_BEAR_VISION_DAY_INNER, config.PLAYER_BEAR_VISION_DAY_OUTER
                n_in, n_out = config.PLAYER_BEAR_VISION_NIGHT_INNER, config.PLAYER_BEAR_VISION_NIGHT_OUTER
            elif sp_p == 'sparrow':
                d_in, d_out = config.PLAYER_SPARROW_VISION_DAY_INNER, config.PLAYER_SPARROW_VISION_DAY_OUTER
                n_in, n_out = config.PLAYER_SPARROW_VISION_NIGHT_INNER, config.PLAYER_SPARROW_VISION_NIGHT_OUTER
            elif sp_p == 'hawk':
                d_in, d_out = config.PLAYER_HAWK_VISION_DAY_INNER, config.PLAYER_HAWK_VISION_DAY_OUTER
                n_in, n_out = config.PLAYER_HAWK_VISION_NIGHT_INNER, config.PLAYER_HAWK_VISION_NIGHT_OUTER
            elif sp_p == 'vulture':
                d_in, d_out = config.PLAYER_VULTURE_VISION_DAY_INNER, config.PLAYER_VULTURE_VISION_DAY_OUTER
                n_in, n_out = config.PLAYER_VULTURE_VISION_NIGHT_INNER, config.PLAYER_VULTURE_VISION_NIGHT_OUTER
            elif sp_p == 'snake':
                d_in, d_out = config.PLAYER_SNAKE_VISION_DAY_INNER, config.PLAYER_SNAKE_VISION_DAY_OUTER
                n_in, n_out = config.PLAYER_SNAKE_VISION_NIGHT_INNER, config.PLAYER_SNAKE_VISION_NIGHT_OUTER
            elif sp_p == 'fish':
                d_in, d_out = config.PLAYER_FISH_VISION_DAY_INNER, config.PLAYER_FISH_VISION_DAY_OUTER
                n_in, n_out = config.PLAYER_FISH_VISION_NIGHT_INNER, config.PLAYER_FISH_VISION_NIGHT_OUTER
            elif sp_p == 'squirrel':
                d_in, d_out = config.PLAYER_SQUIRREL_VISION_DAY_INNER, config.PLAYER_SQUIRREL_VISION_DAY_OUTER
                n_in, n_out = config.PLAYER_SQUIRREL_VISION_NIGHT_INNER, config.PLAYER_SQUIRREL_VISION_NIGHT_OUTER
            elif sp_p == 'beaver':
                d_in, d_out = config.PLAYER_BEAVER_VISION_DAY_INNER, config.PLAYER_BEAVER_VISION_DAY_OUTER
                n_in, n_out = config.PLAYER_BEAVER_VISION_NIGHT_INNER, config.PLAYER_BEAVER_VISION_NIGHT_OUTER
            else:
                d_in, d_out = config.PLAYER_VISION_DAY_INNER, config.PLAYER_VISION_DAY_OUTER
                n_in, n_out = config.PLAYER_VISION_NIGHT_INNER, config.PLAYER_VISION_NIGHT_OUTER
            vis_inner = int(round(d_in * (1.0 - dark_t) + n_in * dark_t))
            vis_outer = int(round(d_out * (1.0 - dark_t) + n_out * dark_t))
            pa_vis = self.player_animal
            in_t_vis = getattr(pa_vis, 'in_tree', None) or getattr(pa_vis, 'climbing_tree', None)
            if in_t_vis is not None and getattr(in_t_vis, 'levels', 1) >= 2 and getattr(pa_vis, 'tree_level', 1) >= in_t_vis.levels:
                vis_inner = int(round(vis_inner * config.MEGA_TREE_SCOUT_VISION_MULT))
                vis_outer = int(round(vis_outer * config.MEGA_TREE_SCOUT_VISION_MULT))
            elif getattr(pa_vis, 'on_cliff', None) is not None and pa_vis.species in ('fox', 'wolf'):
                vis_inner = int(round(vis_inner * config.CLIFF_SCOUT_VISION_MULT))
                vis_outer = int(round(vis_outer * config.CLIFF_SCOUT_VISION_MULT))
            if getattr(pa_vis, 'flying', False) and hasattr(self.world, 'get_land_elevation'):
                f_h = max(0.0, getattr(pa_vis, 'flight_elevation', 1.0) - self.world.get_land_elevation(pa_vis.x, pa_vis.y))
                v_mult = 1.0 + f_h * float(getattr(config, 'BIRD_VISION_PER_ELEV_MULT', 0.18))
                vis_inner = int(round(vis_inner * v_mult))
                vis_outer = int(round(vis_outer * v_mult))
            elif hasattr(self.world, 'get_land_elevation'):
                g_e_vis = self.world.get_land_elevation(pa_vis.x, pa_vis.y)
                if g_e_vis >= 1:
                    vis_inner = int(round(vis_inner * (1.0 + 0.08 * g_e_vis)))
                    vis_outer = int(round(vis_outer * (1.0 + 0.08 * g_e_vis)))
            p_x, p_y = pa_vis.x, pa_vis.y
            vis_cull_sq = (vis_outer + 36) ** 2
        else:
            dark_t = 0.0
            vis_inner = vis_outer = 0
            p_x = p_y = 0.0
            vis_cull_sq = 0.0

        # Detect shelter / tunnel / diving / under-ice states before world-layer drawing
        if player_view and not self.player_animal.dead:
            pa = self.player_animal
            self._player_in_tunnel = bool(getattr(pa, 'underground_mode', False) and getattr(pa, 'active_burrow', None) is not None)
            self._player_in_burrow_shelter = bool(
                (pa.species == 'rabbit' and getattr(pa, 'is_hidden', False) and getattr(pa, 'in_log', None) is None)
                or (pa.species == 'fox' and getattr(pa, 'in_burrow', False))
                or (pa.species == 'beaver' and getattr(pa, 'in_dam', False))
                or (pa.species == 'snake' and getattr(pa, 'cover_type', None) == "den" and getattr(pa, 'is_hidden', False))
                or (pa.species == 'squirrel' and getattr(pa, 'in_tree_cache', False))
            )
            self._player_diving_water = bool(
                pa.species in ('fish', 'beaver') and getattr(pa, 'underwater', False)
            )
            self._player_under_ice = bool(
                ((pa.species == 'fish') or (pa.species == 'beaver' and getattr(pa, 'underwater', False)))
                and hasattr(self.world, 'is_frozen_water')
                and self.world.is_frozen_water(p_x, p_y)
            )
        else:
            self._player_in_tunnel = False
            self._player_in_burrow_shelter = False
            self._player_diving_water = False
            self._player_under_ice = False

        # Draw River & Beaver Dams
        self._draw_river()
        if not (self._player_in_tunnel or self._player_in_burrow_shelter):
            self._draw_packed_snow_trails()
        self._draw_boulders()
        p_dam = None
        if player_view and self.player_animal.species == 'beaver':
            p_dam = getattr(self.player_animal, 'home_dam', None)
            if p_dam is None or getattr(p_dam, 'dead', False):
                live_dams = [d for d in getattr(self.world, 'beaver_dams', ()) if not getattr(d, 'dead', False)]
                if live_dams:
                    p_dam = min(live_dams, key=lambda d: (d.x - p_x) ** 2 + (d.y - p_y) ** 2)
        if p_dam is not None and not self.player_animal.dead and self._is_visible(p_dam.x, p_dam.y, margin=90):
            dx_s, dy_s = self._w2si(p_dam.x, p_dam.y)
            dr_s = int(round(p_dam.radius * z))
            d_dist = math.hypot(p_dam.x - p_x, p_dam.y - p_y)
            d_margin = self.player_animal.radius + config.PLAYER_BEAVER_DAM_RANGE
            in_range = d_dist <= p_dam.radius + d_margin
            at_uw = hasattr(p_dam, 'at_underwater_entrance') and p_dam.at_underwater_entrance(p_x, p_y, margin=d_margin)
            stage = getattr(p_dam, 'stage', 'complete')
            if getattr(self.player_animal, 'in_dam', False):
                d_col, d_lbl = ((226, 214, 120), "Inside Dam [B] (Dive Exit)")
            elif stage == 'foundation' and in_range:
                d_col, d_lbl = ((176, 186, 200), "Place Rocks [Q]" if getattr(self.player_animal, 'carried_pebbles', 0) > 0 else f"Foundation ({p_dam.rocks_placed}/{p_dam.rocks_needed})")
            elif stage == 'building' and in_range:
                d_col, d_lbl = ((178, 224, 146), "Place Sticks [Q]" if getattr(self.player_animal, 'carried_sticks', 0) > 0 else f"Building ({p_dam.sticks_placed}/{p_dam.sticks_needed})")
            elif (getattr(self.player_animal, 'carried_sticks', 0) > 0 or getattr(self.player_animal, 'carried_pebbles', 0) > 0) and in_range:
                d_col, d_lbl = ((146, 238, 154), "Repair [Q]")
            elif stage == 'complete' and at_uw:
                d_col, d_lbl = ((134, 218, 248), "Enter Dam [B]" if getattr(self.player_animal, 'underwater', False) else "Dive [Space] + [B]")
            else:
                d_col, d_lbl = ((196, 174, 134), f"Dam ({int(round(p_dam.effective_strength() if hasattr(p_dam, 'effective_strength') else p_dam.integrity))}%)")
            pygame.draw.circle(self.screen, d_col, (dx_s, dy_s), dr_s + int(round(5 * z)), max(1, int(round(z))))
            d_tag = self.small_font.render(d_lbl, True, d_col)
            self.screen.blit(d_tag, d_tag.get_rect(center=(dx_s, dy_s + dr_s + 14)))

        # Draw Waterfalls & Natural Hillside Caves
        t_anim = getattr(self.world, 'total_tick', 0)
        for wf in getattr(self.world, 'waterfalls', ()):
            if not getattr(wf, 'dead', False) and self._is_visible(wf.x, wf.y, margin=45):
                wx_s, wy_s = self._w2si(wf.x, wf.y)
                w_len = max(10, int(round(18 * z)))
                w_wid = max(6, int(round(wf.width * z)))
                pygame.draw.line(self.screen, (112, 198, 242), (wx_s, wy_s - w_len // 2), (int(round(wx_s + wf.dx * w_len)), int(round(wy_s + wf.dy * w_len))), w_wid)
                for fi in range(3):
                    phase_f = ((t_anim * 0.14 + fi * 0.33) % 1.0)
                    fx_s = int(round(wx_s + (fi - 1) * 3 * z + wf.dx * w_len * phase_f))
                    fy_s = int(round(wy_s - w_len // 2 + wf.dy * w_len * phase_f))
                    pygame.draw.circle(self.screen, (236, 248, 255), (fx_s, fy_s), max(2, int(round(2.2 * z))))
                sp_r = max(4, int(round((5 + 2.5 * math.sin(t_anim * 0.18)) * z)))
                pygame.draw.circle(self.screen, (214, 242, 255), (int(round(wx_s + wf.dx * w_len)), int(round(wy_s + wf.dy * w_len))), sp_r, max(1, int(round(z))))

        for cv in getattr(self.world, 'caves', ()):
            if getattr(cv, 'dead', False) or not self._is_visible(cv.x, cv.y, margin=55):
                continue
            ex_s, ey_s = self._w2si(cv.entrance_x, cv.entrance_y)
            er_s = max(6, int(round(cv.entrance_radius * z)))
            pygame.draw.circle(self.screen, (72, 66, 62), (ex_s, ey_s), er_s + max(2, int(round(3 * z))))
            pygame.draw.circle(self.screen, (24, 20, 22), (ex_s, ey_s), er_s)
            if player_view and not self.player_animal.dead:
                if getattr(self.player_animal, 'in_cave', None) is cv:
                    cx_s, cy_s = self._w2si(cv.x, cv.y)
                    cr_s = max(14, int(round(cv.radius * z)))
                    pygame.draw.circle(self.screen, (48, 44, 42), (cx_s, cy_s), cr_s)
                    pygame.draw.circle(self.screen, (116, 108, 98), (cx_s, cy_s), cr_s, max(2, int(round(2 * z))))
                    ctag = self.small_font.render("Cave Shelter ([B] Exit)", True, (226, 224, 186))
                    self.screen.blit(ctag, ctag.get_rect(center=(cx_s, cy_s + cr_s + 12)))
                elif cv.entrance_at(p_x, p_y, margin=self.player_animal.radius + 26.0):
                    pygame.draw.circle(self.screen, (226, 214, 120), (ex_s, ey_s), er_s + max(2, int(round(4 * z))), max(1, int(round(z))))
                    ctag = self.small_font.render("Cave [B]", True, (242, 234, 158))
                    self.screen.blit(ctag, ctag.get_rect(center=(ex_s, ey_s + er_s + 12)))

        # Draw WaterHoles & Mountain Pools
        for wh in self.world.water_holes:
            if self._is_visible(wh.x, wh.y, margin=max(wh.w, wh.h) + 30):
                self._draw_water_hole(wh)
        for mp in getattr(self.world, 'mountain_pools', ()):
            if self._is_visible(mp.x, mp.y, margin=max(mp.w, mp.h) + 30):
                self._draw_water_hole(mp)

        # Draw Burrows
        p_burrow = getattr(self.player_animal, 'home_burrow', None) if player_view else None
        for b in self.world.burrows:
            if self._is_visible(b.x, b.y, margin=45):
                self._draw_rabbit_burrow(b)
                if player_view and self.player_animal.species == 'rabbit' and not self.player_animal.dead:
                    bx_s, by_s = self._w2si(b.x, b.y)
                    br_s = int(round(b.radius * z))
                    ring_w = max(1, int(round(z)))
                    if b is p_burrow:
                        for ent in getattr(b, 'entrances', (b,)):
                            if self._is_visible(ent.x, ent.y, margin=36):
                                ex_s, ey_s = self._w2si(ent.x, ent.y)
                                er_s = int(round(ent.radius * z))
                                pygame.draw.circle(self.screen, (226, 214, 120), (ex_s, ey_s), er_s + int(round(5 * z)), ring_w)
                        b_lbl = "Underground [V]/[B]" if getattr(self.player_animal, 'underground_mode', False) else ("Inside [B]/[V]" if self.player_animal.is_hidden else "Home ([B]/Hold [B])")
                        b_tag = self.small_font.render(b_lbl, True, (242, 234, 158))
                        self.screen.blit(b_tag, b_tag.get_rect(center=(bx_s, by_s + br_s + 14)))
                    elif (
                        self.player_animal.gender == "male"
                        and p_burrow is None
                        and b.get_female() is not None
                        and b.get_male() is None
                        and math.hypot(b.x - p_x, b.y - p_y) <= vis_outer
                    ):
                        in_claim = math.hypot(b.x - p_x, b.y - p_y) <= b.radius + self.player_animal.radius + config.PLAYER_BURROW_INTERACT_RANGE
                        c_col = (255, 224, 110) if in_claim else (255, 175, 210)
                        pygame.draw.circle(self.screen, c_col, (bx_s, by_s), br_s + int(round(4 * z)), ring_w)
                        c_txt = "Claim [B]" if in_claim else "Female Burrow"
                        c_tag = self.small_font.render(c_txt, True, c_col)
                        self.screen.blit(c_tag, c_tag.get_rect(center=(bx_s, by_s + br_s + 14)))

        # Draw Snake Dens
        p_snake_den = (
            getattr(self.player_animal, 'home_den', None)
            if (player_view and self.player_animal.species == 'snake')
            else None
        )
        for d in getattr(self.world, 'snake_dens', []):
            if self._is_visible(d.x, d.y, margin=45):
                self._draw_snake_den(d)
                if player_view and self.player_animal.species == 'snake' and not self.player_animal.dead:
                    if (d is p_snake_den or self.world.season == "winter") and math.hypot(d.x - p_x, d.y - p_y) <= vis_outer:
                        dx_s, dy_s = self._w2si(d.x, d.y)
                        dr_s = int(round(d.radius * z))
                        d_col = (196, 152, 240) if self.world.season == "winter" else (188, 224, 170)
                        pygame.draw.circle(self.screen, d_col, (dx_s, dy_s), dr_s + int(round(5 * z)), max(1, int(round(z))))
                        d_txt = "Den [E] Breed / [R] Winter" if self.world.season == "winter" else "Snake Den"
                        d_tag = self.small_font.render(d_txt, True, d_col)
                        self.screen.blit(d_tag, d_tag.get_rect(center=(dx_s, dy_s + dr_s + 14)))

        # Draw Fox Burrows
        p_fox_den = getattr(self.player_animal, 'home_burrow', None) if (player_view and self.player_animal.species == 'fox') else None
        for fb in getattr(self.world, 'fox_burrows', []):
            if not getattr(fb, 'dead', False) and self._is_visible(fb.x, fb.y, margin=45):
                self._draw_fox_burrow(fb)
                if player_view and fb is p_fox_den and not self.player_animal.dead:
                    fbx_s, fby_s = self._w2si(fb.x, fb.y)
                    fbr_s = int(round(fb.radius * z))
                    pygame.draw.circle(self.screen, (242, 214, 128), (fbx_s, fby_s), fbr_s + int(round(5 * z)), max(1, int(round(z))))
                    d_lbl = "Inside [B]" if getattr(self.player_animal, 'in_burrow', False) else f"Den ({fb.food_stored}/{fb.max_food})"
                    d_tag = self.small_font.render(d_lbl, True, (248, 232, 168))
                    self.screen.blit(d_tag, d_tag.get_rect(center=(fbx_s, fby_s + fbr_s + 14)))

        # Draw Fallen Logs
        for log in getattr(self.world, 'fallen_logs', ()):
            if self._is_visible(log.x, log.y, margin=int(log.length) + 20):
                self._draw_fallen_log(log)
                if (
                    player_view
                    and not self.player_animal.dead
                    and self.player_animal.species in ('rabbit', 'fox')
                    and math.hypot(log.x - p_x, log.y - p_y) <= log.radius + self.player_animal.radius + config.FALLEN_LOG_INTERACT_RANGE
                ):
                    lx_s, ly_s = self._w2si(log.x, log.y)
                    pygame.draw.circle(self.screen, (226, 214, 120), (lx_s, ly_s), int(round((log.radius + 5) * z)), max(1, int(round(z))))
                    l_lbl = "Exit Log [B]" if getattr(self.player_animal, 'in_log', None) is log else "Hide/Sleep [B]"
                    l_tag = self.small_font.render(l_lbl, True, (242, 234, 158))
                    self.screen.blit(l_tag, l_tag.get_rect(center=(lx_s, ly_s + int(round((log.radius + 10) * z)))))

        # Draw Mud & Snow Footprint Tracks (hidden when underground in a burrow)
        if not (self._player_in_tunnel or self._player_in_burrow_shelter):
            self._draw_tracks()

        # Draw Tall Grass Patches
        for gp in getattr(self.world, 'grass_patches', ()):
            if self._is_visible(gp.x, gp.y, margin=36):
                self._draw_grass_patch(gp)

        # Draw Salt Mineral Licks & Sun-Baked Cliff Ledges
        for sl in getattr(self.world, 'salt_licks', ()):
            if not getattr(sl, 'dead', False) and self._is_visible(sl.x, sl.y, margin=42):
                self._draw_salt_lick(sl)
        for cl in getattr(self.world, 'cliff_ledges', ()):
            if not getattr(cl, 'dead', False) and self._is_visible(cl.x, cl.y, margin=56):
                self._draw_cliff_ledge(cl)

        # Draw Bushes & Berries
        for bush in self.world.bushes:
            if self._is_visible(bush.x, bush.y, margin=55):
                self._draw_bush(bush)

        # Visible Trees (2-pass: ground trunks/nuts below ground animals; canopy above ground animals)
        visible_trees = [t for t in self.world.trees if self._is_visible(t.x, t.y, margin=65)]
        for tree in visible_trees:
            self._draw_tree_ground(tree)

        # Territory markers sit cleanly atop trunks, boulders, burrows & dens without being covered
        self._draw_territory_marks()

        # Draw Rare Ground Items: Shed Antlers, Shed Fur, Honey Scraps
        for ant in getattr(self.world, 'shed_antlers', ()):
            if not getattr(ant, 'dead', False) and self._is_visible(ant.x, ant.y, margin=26):
                self._draw_shed_antler(ant)
        for fur in getattr(self.world, 'shed_furs', ()):
            if not getattr(fur, 'dead', False) and self._is_visible(fur.x, fur.y, margin=26):
                self._draw_shed_fur(fur)
        for hs in getattr(self.world, 'honey_scraps', ()):
            if not getattr(hs, 'dead', False) and self._is_visible(hs.x, hs.y, margin=22):
                self._draw_honey_scrap(hs)

        # Draw Carcasses & Bones before animals
        for c in self.world.carcasses:
            if not c.dead and self._is_visible(c.x, c.y, margin=30):
                cx, cy = self._w2si(c.x, c.y)
                if getattr(c, 'is_bones', False):
                    r = max(3, int(round((c.radius * 0.5) * z)))
                    lw = max(2, int(round(2 * z)))
                    pygame.draw.line(self.screen, (232, 228, 212), (cx - r, cy - r), (cx + r, cy + r), lw)
                    pygame.draw.line(self.screen, (232, 228, 212), (cx - r, cy + r), (cx + r, cy - r), lw)
                    pygame.draw.circle(self.screen, (245, 242, 230), (cx, cy), max(2, r // 2))
                else:
                    pygame.draw.circle(self.screen, (150, 45, 45), (cx, cy), max(3, int(round((c.radius * 0.5) * z))))
                    pygame.draw.circle(self.screen, (190, 75, 65), (cx, cy), max(2, int(round((c.radius / 3.0) * z))))

        p_bird_nest = (
            getattr(self.player_animal, 'home_nest', None)
            if (player_view and self.player_animal.species in ('sparrow', 'hawk', 'vulture'))
            else None
        )
        p_bird_alt = (
            getattr(
                self.player_animal,
                'altitude',
                1.0 if getattr(self.player_animal, 'flying', False) else (config.BIRD_TREE_ALTITUDE if getattr(self.player_animal, 'in_tree', None) is not None else 0.0),
            )
            if (player_view and self.player_animal.species in ('sparrow', 'hawk', 'vulture'))
            else 0.0
        )
        p_is_flying_bird = bool(
            player_view
            and self.player_animal.species in ('sparrow', 'hawk', 'vulture')
            and getattr(self.player_animal, 'flying', False)
        )

        # Render ground/water animals below tree canopies; high-flying birds cannot see ground prey under canopies or tall grass
        vis_margin_fn = lambda a: max(65, int(getattr(a, 'radius', 10) * 2.2))
        visible_animals = [a for a in self.animals if self._is_visible(a.x, a.y, margin=vis_margin_fn(a))]
        canopy_obscures_ground = p_is_flying_bird and p_bird_alt >= 0.70

        def _bird_alt_val(ent):
            return getattr(
                ent,
                'altitude',
                1.0 if getattr(ent, 'flying', False) else (config.BIRD_TREE_ALTITUDE if getattr(ent, 'in_tree', None) is not None else 0.0),
            )

        for a in visible_animals:
            if a.species in ('sparrow', 'hawk', 'vulture'):
                if _bird_alt_val(a) >= 0.46 or getattr(a, 'in_tree', None) is not None:
                    continue
            elif getattr(a, 'in_tree', None) is not None or getattr(a, 'climbing_tree', None) is not None:
                continue
            if canopy_obscures_ground and a is not self.player_animal:
                if self.world.is_under_tree_canopy(a.x, a.y):
                    continue
                if hasattr(a, 'is_concealed_in_grass') and a.is_concealed_in_grass(self.world):
                    continue
            self._render_animal_entity(a, player_view, p_x, p_y, vis_outer, vis_cull_sq, p_bird_nest, p_dam, z)

        # Draw Tree Canopies (smoothly turns opaque when rising high above canopies, translucent on ground/in-tree)
        if player_view and self.player_animal.species in ('sparrow', 'hawk', 'vulture'):
            if p_bird_alt <= 0.50:
                canopy_alpha = 115 if getattr(self.player_animal, 'in_tree', None) is not None else 105
            elif p_bird_alt >= 0.80:
                canopy_alpha = 255
            else:
                t_a = (p_bird_alt - 0.50) / 0.30
                canopy_alpha = int(round(115 + (255 - 115) * t_a))
        elif player_view:
            canopy_alpha = 115 if getattr(self.player_animal, 'in_tree', None) is not None else 105
        else:
            canopy_alpha = 215
        for tree in visible_trees:
            self._draw_tree_canopy(tree, alpha=canopy_alpha)

        # Draw tree-perched animals, nests, and eggs above the canopy layer
        for a in visible_animals:
            if a.species in ('sparrow', 'hawk', 'vulture'):
                alt_a = _bird_alt_val(a)
                if not (0.46 <= alt_a < 0.60 or (not getattr(a, 'flying', False) and getattr(a, 'in_tree', None) is not None)):
                    continue
            else:
                if getattr(a, 'in_tree', None) is None and getattr(a, 'climbing_tree', None) is None:
                    continue
            self._render_animal_entity(a, player_view, p_x, p_y, vis_outer, vis_cull_sq, p_bird_nest, p_dam, z)

        for nest in self.world.nests:
            if getattr(nest, 'dead', False) or not self._is_visible(nest.x, nest.y, margin=30):
                continue
            nx, ny = self._w2si(nest.x, nest.y)
            is_raptor_n = getattr(nest, 'species', '') in ('hawk', 'vulture')
            nw = max(12, int(round((22 if is_raptor_n else 18) * z)))
            nh = max(6, int(round((10 if is_raptor_n else 8) * z)))
            ny_top = ny - int(round(11 * z))
            nest_rect = pygame.Rect(nx - nw // 2, ny_top, nw, nh)
            lw = max(2, int(round(2 * z)))
            is_comp = getattr(nest, 'is_complete', True)
            n_peb = getattr(nest, 'pebbles', 0)
            n_mud = getattr(nest, 'mud', 0)
            n_grs = getattr(nest, 'grass', 0)
            n_thr = getattr(nest, 'thorns', 0)
            n_ant = getattr(nest, 'antler_lock_ticks', 0) > 0
            n_fur = getattr(nest, 'fur_ticks', 0) > 0
            cy_n = ny_top + nh // 2
            seed_n = (id(nest) % 97) * 0.17
            p1 = max(1, int(round(z)))
            draw_line = pygame.draw.line
            # Soft shadow beneath woven cup
            pygame.draw.ellipse(self.screen, (34, 24, 14), (nx - nw // 2 + p1, ny_top + p1, nw, nh))
            # Outer woven crisscrossing bark twigs
            n_twigs = 10 if is_comp else 6
            twig_Cols = ((84, 54, 26), (118, 82, 42), (68, 42, 20))
            for tw_i in range(n_twigs):
                ang_t = seed_n + tw_i * (math.tau / n_twigs)
                t_a = ang_t - 0.55
                t_b = ang_t + 0.55
                tx0 = nx + int(round(math.cos(t_a) * (nw * 0.54)))
                ty0 = cy_n + int(round(math.sin(t_a) * (nh * 0.54)))
                tx1 = nx + int(round(math.cos(t_b) * (nw * 0.62)))
                ty1 = cy_n + int(round(math.sin(t_b) * (nh * 0.62)))
                draw_line(self.screen, twig_Cols[tw_i % 3], (tx0, ty0), (tx1, ty1), max(1, int(round(1.6 * z))))
            n_col = (104, 70, 36) if is_comp else (142, 104, 58)
            pygame.draw.ellipse(self.screen, n_col, nest_rect, lw if not is_comp else 0)
            if is_comp:
                rim_col = (224, 214, 186) if n_ant else ((94, 70, 44) if n_mud >= 3 else (74, 46, 22))
                pygame.draw.ellipse(self.screen, rim_col, nest_rect, lw + (1 if (n_mud >= 6 or n_ant) else 0))
                # Dark recessed nest bowl hollow + fine inner twig strands
                hw = max(6, int(round(nw * 0.66)))
                hh = max(3, int(round(nh * 0.58)))
                pygame.draw.ellipse(self.screen, (44, 28, 16), (nx - hw // 2, cy_n - hh // 2 + p1 // 2, hw, hh))
            if n_ant and is_comp:
                for sign in (-1, 1):
                    ax0 = nx + sign * int(round(nw * 0.16))
                    ax1 = nx + sign * int(round(nw * 0.46))
                    draw_line(self.screen, (226, 216, 190), (ax0, cy_n), (ax1, cy_n - p1 * 2), max(1, int(round(1.5 * z))))
            if n_fur and is_comp:
                iw = max(6, int(round((nw - 4) * 0.68)))
                ih = max(3, int(round((nh - 2) * 0.60)))
                pygame.draw.ellipse(self.screen, (236, 224, 202), (nx - iw // 2, cy_n - ih // 2, iw, ih))
            elif n_grs >= 1 and is_comp:
                gr_f = min(1.0, n_grs / float(config.NEST_DREY_MAX_GRASS))
                iw = max(5, int(round((nw - 4) * (0.42 + 0.45 * gr_f))))
                ih = max(3, int(round((nh - 2) * (0.40 + 0.42 * gr_f))))
                pygame.draw.ellipse(self.screen, (112, 152, 62), (nx - iw // 2, cy_n - ih // 2, iw, ih))
                for gi in range(min(4, max(2, n_grs // 2))):
                    ga = seed_n + gi * 1.4
                    gx = nx + int(round(math.cos(ga) * iw * 0.32))
                    gy = cy_n + int(round(math.sin(ga) * ih * 0.30))
                    draw_line(self.screen, (148, 182, 84), (gx, gy), (gx + int(round(math.cos(ga) * 3 * z)), gy - p1), 1)
            if n_thr >= 1:
                sp_l = max(2, int(round(3.2 * z)))
                for ti in range(min(5, n_thr)):
                    ang = -math.pi * 0.8 + ti * (math.tau / 5.0)
                    tx0 = nx + int(round(math.cos(ang) * nw * 0.46))
                    ty0 = cy_n + int(round(math.sin(ang) * nh * 0.46))
                    draw_line(self.screen, (152, 42, 56), (tx0, ty0), (tx0 + int(round(math.cos(ang) * sp_l)), ty0 + int(round(math.sin(ang) * sp_l))), p1)
            if n_peb >= 1:
                peb_vis = min(6, (n_peb + 1) // 2)
                pr = max(1, int(round(1.6 * z)))
                for pi in range(peb_vis):
                    ang = -math.pi * 0.15 + math.pi * 1.3 * (pi / max(1, peb_vis - 1 if peb_vis > 1 else 1))
                    px_p = nx + int(round(math.cos(ang) * (nw * 0.44)))
                    py_p = cy_n + int(round(math.sin(ang) * (nh * 0.48)))
                    pygame.draw.circle(self.screen, (156, 164, 174), (px_p, py_p), pr)
            if not is_comp:
                s_tag = self.small_font.render(f"{nest.sticks_placed}/{nest.sticks_needed}", True, (240, 224, 174))
                self.screen.blit(s_tag, s_tag.get_rect(center=(nx, ny - int(round(20 * z)))))
            else:
                n_int = getattr(nest, 'integrity', 100.0)
                n_max = max(1.0, getattr(nest, 'max_integrity', 100.0))
                if n_int < n_max * 0.96:
                    bw = max(16, int(round(20 * z)))
                    bx = nx - bw // 2
                    by = ny - int(round(18 * z))
                    pygame.draw.rect(self.screen, (36, 24, 16), (bx, by, bw, max(3, int(round(3 * z)))))
                    frac = max(0.0, min(1.0, n_int / n_max))
                    pygame.draw.rect(self.screen, (124, 212, 104) if frac > 0.4 else (228, 86, 72), (bx, by, max(2, int(round(bw * frac))), max(3, int(round(3 * z)))))
            if (
                player_view
                and self.player_animal.species in ('sparrow', 'hawk', 'vulture')
                and not self.player_animal.dead
                and math.hypot(nest.x - p_x, nest.y - p_y) <= vis_outer
            ):
                if nest is p_bird_nest:
                    pygame.draw.circle(
                        self.screen, (242, 214, 128), (nx, ny - int(round(7 * z))),
                        max(10, int(round(13 * z))), max(1, int(round(z))),
                    )
                    n_eggs = sum(1 for e in self.world.eggs if not e.dead and getattr(e, 'nest', None) is nest)
                    n_chicks = sum(1 for c in getattr(nest, 'chicks', ()) if not getattr(c, 'dead', True) and getattr(c, 'is_nestling', False))
                    upg = []
                    if n_peb > 0:
                        upg.append(f"Rk{n_peb}")
                    if n_mud > 0:
                        upg.append(f"Md{n_mud}")
                    if n_grs > 0:
                        upg.append(f"Gr{n_grs}")
                    upg_str = f" [{' '.join(upg)}]" if upg else ""
                    if not is_comp:
                        n_lbl = f"Building ({nest.sticks_placed}/{nest.sticks_needed}) [N]"
                    elif n_chicks > 0:
                        n_lbl = f"Nest ({n_chicks} chicks){upg_str}"
                    elif n_eggs > 0:
                        n_lbl = f"Nest ({n_eggs} eggs){upg_str}"
                    else:
                        n_lbl = f"Home Nest [E]{upg_str}"
                    n_tag = self.small_font.render(n_lbl, True, (248, 234, 168))
                    self.screen.blit(n_tag, n_tag.get_rect(center=(nx, ny - int(round(26 * z)))))
                elif (
                    nest.species == self.player_animal.species
                    and self.world.season in ("spring", "summer")
                    and not nest.eggs_laid_this_season
                    and (not is_comp or (self.player_animal.gender == "male" and (nest.owner_male is None or getattr(nest.owner_male, 'dead', True))))
                ):
                    pygame.draw.circle(
                        self.screen, (255, 175, 210), (nx, ny - int(round(7 * z))),
                        max(10, int(round(12 * z))), max(1, int(round(z))),
                    )
                    lbl_n = f"Help Nest ({nest.sticks_placed}/{nest.sticks_needed}) [N]" if not is_comp else f"{nest.species.capitalize()} Nest [E]"
                    n_tag = self.small_font.render(lbl_n, True, (255, 188, 218))
                    self.screen.blit(n_tag, n_tag.get_rect(center=(nx, ny - int(round(26 * z)))))

        for drey in getattr(self.world, 'squirrel_dreys', ()):
            self._draw_squirrel_drey(drey, player_view, p_x, p_y, vis_outer, z)

        for hv in getattr(self.world, 'beehives', ()):
            if not getattr(hv, 'dead', False) and self._is_visible(hv.x, hv.y, margin=30):
                self._draw_beehive(hv)

        # Draw Eggs
        egg_offsets = {}
        for egg in self.world.eggs:
            if player_view and egg.species == 'fish' and getattr(self.player_animal, 'species', None) != 'fish':
                continue
            if not self._is_visible(egg.x, egg.y, margin=25):
                continue
            key = (int(egg.x), int(egg.y))
            if key not in egg_offsets:
                egg_offsets[key] = 0
            offset = egg_offsets[key]
            ox = (math.cos(offset * math.pi / 2) * (offset * 2)) if offset > 0 else 0.0
            oy = (math.sin(offset * math.pi / 2) * (offset * 2)) if offset > 0 else 0.0
            egg_offsets[key] += 1
            ex, ey = self._w2si(egg.x + ox, egg.y + oy)
            tree_off = int(round(9 * z))
            if egg.species == 'fish':
                if len(egg.parents) >= 2:
                    pygame.draw.circle(self.screen, (255, 185, 45), (ex, ey), max(3, int(round(3 * z))))
                    pygame.draw.circle(self.screen, (230, 110, 0), (ex, ey), max(1, int(round(z))))
                else:
                    pygame.draw.circle(self.screen, (255, 130, 0), (ex, ey), max(2, int(round(2 * z))))
            elif egg.species == 'sparrow':
                pygame.draw.circle(self.screen, (200, 220, 255), (ex, ey - tree_off), max(2, int(round(2 * z))))
            elif egg.species == 'hawk':
                pygame.draw.circle(self.screen, (240, 225, 195), (ex, ey - tree_off), max(3, int(round(3 * z))))
            elif egg.species == 'vulture':
                pygame.draw.circle(self.screen, (225, 232, 215), (ex, ey - tree_off), max(3, int(round(3 * z))))
            elif egg.species == 'snake':
                pygame.draw.circle(self.screen, (200, 200, 200), (ex, ey), max(2, int(round(2 * z))))

        # Pass 3 Animals: Flying/rising/landing birds drawn over canopies & nests
        for a in visible_animals:
            if a.species not in ('sparrow', 'hawk', 'vulture'):
                continue
            if _bird_alt_val(a) < 0.60 or (not getattr(a, 'flying', False) and getattr(a, 'in_tree', None) is not None):
                continue
            self._render_animal_entity(a, player_view, p_x, p_y, vis_outer, vis_cull_sq, p_bird_nest, p_dam, z)

        # Underground burrow network visualization (rabbit/fox/snake/squirrel), corner-LOS & digging progress bar
        if player_view and not self.player_animal.dead:
            p_active_b = getattr(self.player_animal, 'active_burrow', None)
            if getattr(self.player_animal, 'underground_mode', False) and p_active_b is not None:
                self._draw_underground_burrow(p_active_b, z, p_x, p_y, vis_outer, vis_cull_sq, p_bird_nest, p_dam)
            dig_p = max(getattr(self.player_animal, 'dig_progress', 0.0), getattr(self.player_animal, 'room_dig_progress', 0.0))
            if dig_p > 0.01:
                px_s, py_s = self._w2si(self.player_animal.x, self.player_animal.y)
                bw = 38
                pygame.draw.rect(self.screen, (36, 24, 14), (px_s - bw // 2, py_s - 22, bw, 6))
                pygame.draw.rect(self.screen, (242, 204, 88), (px_s - bw // 2, py_s - 22, max(2, int(round(bw * min(1.0, dig_p)))), 6))
            gather_p = getattr(self.player_animal, 'gather_progress', 0.0)
            if gather_p > 0.01:
                px_s, py_s = self._w2si(self.player_animal.x, self.player_animal.y)
                mtype_g = getattr(self.player_animal, 'gather_material_type', None) or 'material'
                col_map = {
                    'stick': (194, 142, 78),
                    'pebble': (176, 184, 194),
                    'mud': (138, 98, 60),
                    'grass': (122, 206, 94),
                }
                bw = 42
                by_g = py_s - 24
                pygame.draw.rect(self.screen, (28, 22, 16), (px_s - bw // 2, by_g, bw, 6))
                pygame.draw.rect(self.screen, col_map.get(mtype_g, (214, 196, 112)), (px_s - bw // 2, by_g, max(2, int(round(bw * min(1.0, gather_p)))), 6))
                g_tag = self.small_font.render(f"Gathering {mtype_g}...", True, (242, 242, 228))
                self.screen.blit(g_tag, g_tag.get_rect(center=(px_s, by_g - 9)))
            b_climb_p = getattr(self.player_animal, 'bear_climb_progress', 0.0)
            if b_climb_p > 0.01:
                px_s, py_s = self._w2si(self.player_animal.x, self.player_animal.y)
                bw = 46
                by_c = py_s - 28
                pygame.draw.rect(self.screen, (28, 20, 14), (px_s - bw // 2, by_c, bw, 6))
                pygame.draw.rect(self.screen, (236, 178, 56), (px_s - bw // 2, by_c, max(2, int(round(bw * min(1.0, b_climb_p)))), 6))
                c_tag = self.small_font.render(f"Climbing Tree... {int(round(b_climb_p * 100))}%", True, (248, 228, 168))
                self.screen.blit(c_tag, c_tag.get_rect(center=(px_s, by_c - 9)))
            m_climb_p = getattr(self.player_animal, 'tree_climb_progress', 0.0)
            if m_climb_p > 0.01:
                px_s, py_s = self._w2si(self.player_animal.x, self.player_animal.y)
                bw = 38
                by_c = py_s - 24
                pygame.draw.rect(self.screen, (24, 34, 24), (px_s - bw // 2, by_c, bw, 5))
                pygame.draw.rect(self.screen, (142, 222, 134), (px_s - bw // 2, by_c, max(2, int(round(bw * min(1.0, m_climb_p)))), 5))
            gnaw_p = getattr(self.player_animal, 'gnaw_progress', 0.0)
            if gnaw_p > 0.01:
                px_s, py_s = self._w2si(self.player_animal.x, self.player_animal.y)
                bw = 40
                by_g2 = py_s - 24
                pygame.draw.rect(self.screen, (34, 28, 22), (px_s - bw // 2, by_g2, bw, 5))
                pygame.draw.rect(self.screen, (232, 222, 188), (px_s - bw // 2, by_g2, max(2, int(round(bw * min(1.0, gnaw_p)))), 5))

        # Acoustic cues, sneaking fox rustles, weather overlay, vision mask, & HUD
        self._draw_sound_events(player_view)
        if (
            player_view
            and not self.player_animal.dead
            and not self._player_in_burrow_shelter
            and not self._player_diving_water
            and self.player_animal.species == 'fox'
            and self.player_animal.state == "STALKING"
        ):
            self._draw_fox_hearing_rustles(p_x, p_y)
        self._draw_weather_overlay()
        if self._player_in_tunnel or self._player_in_burrow_shelter:
            vw, vh = self.screen.get_size()
            if not hasattr(self, '_shelter_tint') or self._shelter_tint.get_size() != (vw, vh):
                self._shelter_tint = pygame.Surface((vw, vh))
            self._shelter_tint.fill((46, 32, 18))
            self._shelter_tint.set_alpha(86 if self._player_in_tunnel else 68)
            self.screen.blit(self._shelter_tint, (0, 0))
        elif self._player_diving_water or self._player_under_ice:
            vw, vh = self.screen.get_size()
            if not hasattr(self, '_shelter_tint') or self._shelter_tint.get_size() != (vw, vh):
                self._shelter_tint = pygame.Surface((vw, vh))
            if self._player_diving_water:
                self._shelter_tint.fill((18, 66, 98))
                self._shelter_tint.set_alpha(72)
            else:
                self._shelter_tint.fill((176, 218, 242))
                self._shelter_tint.set_alpha(44)
            self.screen.blit(self._shelter_tint, (0, 0))

        if player_view:
            self._draw_player_vision_mask(int(round(vis_inner * z)), int(round(vis_outer * z)), dark_t)
            edge_home = (
                p_burrow if self.player_animal.species == 'rabbit'
                else (p_fox_den if self.player_animal.species == 'fox'
                      else (p_bird_nest if self.player_animal.species in ('sparrow', 'hawk', 'vulture')
                            else (p_snake_den if (self.player_animal.species == 'snake' and self.world.season == "winter")
                                  else (p_dam if self.player_animal.species == 'beaver' else None))))
            )
            if not self.player_animal.dead and edge_home is not None and not getattr(edge_home, 'dead', False):
                vw, vh = self.screen.get_size()
                bsx, bsy = self._w2s(edge_home.x, edge_home.y)
                if bsx < 0 or bsx > vw or bsy < 0 or bsy > vh:
                    ang = math.atan2(bsy - vh * 0.5, bsx - vw * 0.5)
                    ex = max(28, min(vw - 28, int(round(vw * 0.5 + math.cos(ang) * (vw * 0.44)))))
                    ey = max(28, min(vh - 28, int(round(vh * 0.5 + math.sin(ang) * (vh * 0.44)))))
                    pygame.draw.circle(self.screen, (112, 74, 38), (ex, ey), 7)
                    pygame.draw.circle(self.screen, (236, 220, 140), (ex, ey), 5)
        elif darkness > 0:
            self._dark_surface.set_alpha(darkness)
            self._dark_surface.fill((0, 0, 0))
            self.screen.blit(self._dark_surface, (0, 0))

        self._vis_cached = False
        self.render_zoom = 1.0
        self.draw_ui()
        pygame.display.flip()

    def _render_animal_entity(self, a, player_view, p_x, p_y, vis_outer, vis_cull_sq, p_bird_nest, p_dam, z):
        """Render a single animal sprite, carry items, mate tags, and hearts."""
        if True:
            if player_view and a is not self.player_animal:
                # Underwater diving & rabbit underground tunneling isolate visibility completely
                if getattr(self, '_player_diving_water', False) or getattr(self, '_player_in_tunnel', False):
                    return
                # Winter frozen river ice separates surface view from fish under the ice
                a_under_ice = (a.species == 'fish' and hasattr(self.world, 'is_frozen_water') and self.world.is_frozen_water(a.x, a.y))
                p_under_ice = getattr(self, '_player_under_ice', False)
                a_diving_beaver = (a.species == 'beaver' and getattr(a, 'underwater', False))
                p_diving_beaver = (self.player_animal.species == 'beaver' and getattr(self.player_animal, 'underwater', False))
                if a_under_ice and not (p_under_ice or p_diving_beaver):
                    return
                if p_under_ice and not (a_under_ice or a_diving_beaver):
                    return
                # Inside a burrow, dam, or snake den: see ONLY animals sharing that exact shelter
                if getattr(self, '_player_in_burrow_shelter', False):
                    pa = self.player_animal
                    same_shelter = (
                        (pa.species == 'rabbit' and a.species == 'rabbit' and getattr(a, 'is_hidden', False) and getattr(a, 'in_log', None) is None and getattr(a, 'home_burrow', None) is getattr(pa, 'home_burrow', None))
                        or (pa.species == 'fox' and a.species == 'fox' and getattr(a, 'in_burrow', False) and getattr(a, 'home_burrow', None) is getattr(pa, 'home_burrow', None))
                        or (pa.species == 'beaver' and a.species == 'beaver' and getattr(a, 'in_dam', False) and getattr(a, 'home_dam', None) is p_dam)
                        or (pa.species == 'snake' and a.species == 'snake' and getattr(a, 'is_hidden', False) and getattr(a, 'cover_obj', None) is getattr(pa, 'cover_obj', None))
                        or (pa.species == 'squirrel' and a.species == 'squirrel' and getattr(a, 'in_tree_cache', False) and getattr(a, 'in_tree', None) is getattr(pa, 'in_tree', None))
                    )
                    if not same_shelter:
                        return
                own_nest_chick = (
                    self.player_animal.species in ('sparrow', 'hawk', 'vulture')
                    and getattr(a, 'is_nestling', False)
                    and p_bird_nest is not None
                    and getattr(a, 'home_nest', None) is p_bird_nest
                )
                same_tree_entity = (
                    self.player_animal.species in ('sparrow', 'hawk', 'vulture', 'squirrel')
                    and getattr(self.player_animal, 'in_tree', None) is not None
                    and not getattr(self.player_animal, 'flying', False)
                    and not getattr(self.player_animal, 'in_tree_cache', False)
                    and not getattr(a, 'in_tree_cache', False)
                    and (
                        getattr(a, 'in_tree', None) is self.player_animal.in_tree
                        or getattr(a, 'climbing_tree', None) is self.player_animal.in_tree
                    )
                )
                same_dam_beaver = (
                    self.player_animal.species == 'beaver'
                    and getattr(self.player_animal, 'in_dam', False)
                    and getattr(a, 'in_dam', False)
                    and getattr(a, 'home_dam', None) is p_dam
                )
                if (
                    not own_nest_chick
                    and not same_tree_entity
                    and not same_dam_beaver
                    and not getattr(self, '_player_in_burrow_shelter', False)
                    and (
                        getattr(a, 'is_hidden', False)
                        or getattr(a, 'underwater', False)
                        or getattr(a, 'in_burrow', False)
                        or getattr(a, 'in_dam', False)
                        or getattr(a, 'in_tree_cache', False)
                        or getattr(a, 'in_log', None) is not None
                    )
                ):
                    return
                dx_p = a.x - p_x
                dy_p = a.y - p_y
                eff_cull_sq = (
                    (vis_outer + 36 + a.radius) ** 2
                    if a.species == 'house_cat'
                    else vis_cull_sq
                )
                if dx_p * dx_p + dy_p * dy_p > eff_cull_sq:
                    return
            color = config.C_RABBIT
            if a.species == 'deer': color = config.C_DEER
            elif a.species == 'wolf': color = config.C_WOLF
            elif a.species == 'fish': color = config.C_FISH
            elif a.species == 'snake': color = config.C_SNAKE
            elif a.species == 'sparrow': color = config.C_SPARROW
            elif a.species == 'hawk': color = config.C_HAWK
            elif a.species == 'vulture': color = config.C_VULTURE
            elif a.species == 'squirrel': color = config.C_SQUIRREL
            elif a.species == 'beaver': color = config.C_BEAVER
            elif a.species == 'fox': color = config.C_FOX
            elif a.species == 'bear': color = config.C_BEAR
            elif a.species == 'house_cat': color = config.C_HOUSE_CAT
            elif a.species == 'bear_cat': color = config.C_BEAR_CAT

            if getattr(a, 'is_hidden', False):
                if a.species == 'rabbit':
                    color = (max(0, color[0] - 80), max(0, color[1] - 80), max(0, color[2] - 80))
                elif a.species == 'fish' and getattr(a, 'underwater', False):
                    color = (max(0, color[0] - 40), max(0, color[1] - 40), min(255, color[2] + 40))
                elif a.species == 'beaver' and getattr(a, 'underwater', False):
                    color = (max(0, color[0] - 45), max(0, color[1] - 25), min(255, color[2] + 55))
                elif a.species == 'snake':
                    if getattr(a, 'underwater', False):
                        color = (max(0, color[0] - 45), max(0, color[1] - 20), min(255, color[2] + 55))
                    else:
                        color = (max(0, color[0] - 55), max(0, color[1] - 25), max(0, color[2] - 55))
                elif a.species == 'sparrow' and getattr(a, 'state', None) == 'SLEEPING':
                    color = (max(0, color[0] - 50), max(0, color[1] - 35), max(0, color[2] - 15))
                elif a.species == 'hawk' and getattr(a, 'state', None) == 'SLEEPING':
                    color = (max(0, color[0] - 80), color[1], color[2])
                elif a.species == 'vulture' and getattr(a, 'state', None) == 'SLEEPING':
                    color = (max(0, color[0] - 25), max(0, color[1] - 20), max(0, color[2] - 15))
                elif a.species == 'squirrel':
                    color = (max(0, color[0] - 55), max(0, color[1] - 30), max(0, color[2] - 15))
                elif a.species == 'beaver':
                    color = (max(0, color[0] - 48), max(0, color[1] - 34), max(0, color[2] - 20))
                elif a.species == 'fox':
                    color = (max(0, color[0] - 65), max(0, color[1] - 38), max(0, color[2] - 12))
                elif a.species not in ['sparrow', 'hawk', 'vulture', 'squirrel', 'beaver', 'fox']:
                    return

            if getattr(a, 'climbing_tree', None) is not None:
                # Make slightly transparent or just darker to indicate climbing
                color = (max(0, color[0] - 30), max(0, color[1] - 30), max(0, color[2] - 30))
            elif a.species in ('deer', 'wolf', 'fox') and getattr(a, 'state', None) == 'SLEEPING':
                color = (max(0, color[0] - 45), max(0, color[1] - 45), max(0, color[2] - 45))
            elif a.species == 'bear' and getattr(a, 'state', None) in ('SLEEPING', 'HIBERNATING'):
                color = (max(0, color[0] - 38), max(0, color[1] - 30), max(0, color[2] - 20))
            elif a.species == 'fox' and getattr(a, 'state', None) == 'STALKING':
                color = (max(0, color[0] - 25), max(0, color[1] - 18), max(0, color[2] - 5))
            elif a.species == 'fox' and getattr(a, 'state', None) == 'LEAPING':
                color = (min(255, color[0] + 25), min(255, color[1] + 25), min(255, color[2] + 15))
            elif a.species == 'fish' and getattr(a, 'state', None) == 'SLEEPING':
                color = (max(0, color[0] - 55), max(0, color[1] - 40), color[2])

            # draw baby indicator
            radius = a.radius if a.is_adult else a.radius * 0.6
            if a.species == 'fox' and getattr(a, 'state', None) == 'LEAPING':
                radius *= 1.35
            if a.species in ('sparrow', 'squirrel') and not a.is_adult:
                radius = max(2, radius)
            elif a.species in ('hawk', 'vulture') and not a.is_adult:
                radius = max(3, radius)
            elif a.species in ('bear', 'bear_cat') and not a.is_adult:
                radius = max(5, radius)

            sx, sy = self._w2s(a.x, a.y)
            draw_r = radius * z
            if player_view and a is self.player_animal:
                if getattr(a, 'state', None) in ("SLEEPING", "HIBERNATING"):
                    ring_col = (164, 176, 244)
                elif a.species == 'fox' and getattr(a, 'state', None) == "STALKING":
                    ring_col = (138, 230, 172)
                elif a.species == 'snake' and getattr(a, 'is_hidden', False):
                    ring_col = (128, 228, 176)
                elif a.species == 'fish' and getattr(a, 'underwater', False):
                    ring_col = (104, 212, 248)
                elif a.species == 'squirrel' and getattr(a, 'in_tree', None) is not None:
                    ring_col = (140, 236, 148)
                elif getattr(a, 'state', None) in ("LUNGING", "LEAPING", "DIVING"):
                    ring_col = (255, 164, 96)
                elif a.species in ('sparrow', 'hawk', 'vulture') and getattr(a, 'flying', False):
                    ring_col = (136, 212, 250)
                else:
                    ring_col = (246, 236, 150)
                pygame.draw.circle(self.screen, ring_col, (int(round(sx)), int(round(sy))), int(round(draw_r + 5 * z)), max(2, int(round(2 * z))))
            elif (
                player_view
                and not self.player_animal.dead
                and a.species == self.player_animal.species
                and a.is_adult
                and a.gender != self.player_animal.gender
                and (
                    self.world.season == "fall"
                    or (self.player_animal.species in ('fox', 'squirrel') and self.world.season == "winter")
                    or (self.player_animal.species == 'snake' and self.world.season == "winter")
                    or (self.player_animal.species in ('sparrow', 'hawk', 'vulture') and self.world.season in ("spring", "summer"))
                )
            ):
                opp_col = (255, 165, 205) if a.gender == "female" else (130, 205, 255)
                pygame.draw.circle(self.screen, opp_col, (int(round(sx)), int(round(sy))), int(round(draw_r + 4 * z)), max(2, int(round(2 * z))))

            if a.species == 'snake':
                self._draw_snake(a, color)
            elif a.species in ('sparrow', 'hawk', 'vulture'):
                self._draw_bird(a, color, draw_r)
            elif a.species == 'rabbit':
                self._draw_rabbit(a, color, draw_r)
            elif a.species == 'deer':
                self._draw_deer(a, color, draw_r)
            elif a.species in ('wolf', 'fox'):
                self._draw_canid(a, color, draw_r)
            elif a.species == 'fish':
                self._draw_fish(a, color, draw_r)
            elif a.species == 'beaver':
                self._draw_beaver(a, color, draw_r)
            elif a.species == 'squirrel':
                self._draw_squirrel(a, color, draw_r)
            elif a.species == 'bear':
                self._draw_bear(a, color, draw_r)
            elif a.species == 'house_cat':
                self._draw_house_cat(a, color, draw_r)
            elif a.species == 'bear_cat':
                self._draw_bear_cat(a, color, draw_r)
            elif getattr(a, 'flying', False):
                # Make it larger and slightly transparent to look like it's in the air
                fly_r = draw_r * 1.5
                fly_surface = pygame.Surface((max(2, int(fly_r * 2)), max(2, int(fly_r * 2))), pygame.SRCALPHA)
                pygame.draw.circle(fly_surface, (*color, 200), (int(fly_r), int(fly_r)), max(1, int(fly_r)))
                self.screen.blit(fly_surface, (int(sx - fly_r), int(sy - fly_r)))
            else:
                pygame.draw.circle(self.screen, color, (int(round(sx)), int(round(sy))), max(1, int(round(draw_r))))

            if a.species == 'sparrow' and getattr(a, 'carried_berries', 0) > 0:
                item_r = max(2, int(round(2 * z)))
                for i in range(a.carried_berries):
                    bx = int(round(sx + (i - 1) * 3 * z))
                    by = int(round(sy - max(3.0, draw_r) - 2 * z))
                    pygame.draw.circle(self.screen, config.C_BERRY, (bx, by), item_r)
            elif a.species in ('hawk', 'vulture') and getattr(a, 'carried_food', 0) > 0:
                pygame.draw.circle(self.screen, (200, 40, 40), (int(round(sx)), int(round(sy - max(4.0, draw_r) - 3 * z))), max(2, int(round(2 * z))))
            elif a.species == 'beaver' and getattr(a, 'carried_sticks', 0) > 0:
                pygame.draw.circle(self.screen, (92, 58, 28), (int(round(sx)), int(round(sy - max(4.0, draw_r) - 3 * z))), max(2, int(round(2 * z))))
            elif a.species == 'fox' and getattr(a, 'carried_food', 0) > 0:
                pygame.draw.circle(self.screen, (190, 75, 65), (int(round(sx)), int(round(sy - max(4.0, draw_r) - 3 * z))), max(2, int(round(2 * z))))
            elif a.species == 'rabbit' and getattr(a, 'carried_food', 0) > 0:
                items = getattr(a, 'carried_food_items', ())
                for i in range(a.carried_food):
                    it = items[i] if i < len(items) else 'berry'
                    bx = int(round(sx + (i - (a.carried_food - 1) * 0.5) * 4.5 * z))
                    by = int(round(sy - max(3.0, draw_r) - 4 * z))
                    if it == 'berry':
                        self._draw_berry_at(bx, by)
                    else:
                        self._draw_nut_at(bx, by, 'oak')

            if getattr(a, 'breed_heart_timer', 0) > 0:
                self._draw_breeding_hearts(a, sx, sy, draw_r)
            if getattr(a, 'judging_cat_timer', 0) > 0 and not (player_view and a is self.player_animal):
                j_tag = self.small_font.render("...", True, (248, 224, 152))
                self.screen.blit(j_tag, j_tag.get_rect(center=(int(round(sx)), int(round(sy - max(5.0, draw_r) - 10)))))

            if player_view and not self.player_animal.dead and a is self.player_animal:
                if getattr(a, 'grapple_partner', None) is not None and a.grapple_role == 'defender':
                    g_pct = max(0.0, min(1.0, getattr(a, 'grapple_progress', 0.0)))
                    gw = max(36, int(round(38 * z)))
                    gh = max(5, int(round(5 * z)))
                    gx = int(round(sx - gw * 0.5))
                    gy = int(round(sy - draw_r - 18))
                    pygame.draw.rect(self.screen, (36, 18, 18), (gx, gy, gw, gh), border_radius=2)
                    pygame.draw.rect(self.screen, (255, 196, 68), (gx, gy, max(2, int(round(gw * g_pct))), gh), border_radius=2)
                    g_lbl = self.small_font.render("MASH [F]!", True, (255, 224, 110))
                    self.screen.blit(g_lbl, g_lbl.get_rect(center=(int(round(sx)), gy - 10)))
                elif a.state == "SLEEPING":
                    z_bob = int(round(math.sin(self.world.season_tick * 0.12) * 3))
                    z_surf = self.small_font.render("Zzz", True, (192, 206, 250))
                    self.screen.blit(z_surf, z_surf.get_rect(center=(int(round(sx + 10 * z)), int(round(sy - draw_r - 14 + z_bob)))))
                elif getattr(a, 'posture_timer', 0) > 0:
                    p_surf = self.small_font.render("POSTURE!", True, (255, 196, 86))
                    self.screen.blit(p_surf, p_surf.get_rect(center=(int(round(sx)), int(round(sy - draw_r - 16)))))
                elif getattr(a, 'submit_timer', 0) > 0:
                    s_surf = self.small_font.render("YIELD", True, (162, 214, 255))
                    self.screen.blit(s_surf, s_surf.get_rect(center=(int(round(sx)), int(round(sy - draw_r - 16)))))
                elif a.species == 'fox' and getattr(a, 'player_pounce_charge', 0.0) > 0.02:
                    charge = a.player_pounce_charge
                    hx, hy = a._player_heading_vec()
                    aim_len = draw_r + (18.0 + 36.0 * charge) * z
                    ax0 = int(round(sx + hx * (draw_r + 4.0)))
                    ay0 = int(round(sy + hy * (draw_r + 4.0)))
                    ax1 = int(round(sx + hx * aim_len))
                    ay1 = int(round(sy + hy * aim_len))
                    c_col = (255, int(round(220 - 90 * charge)), 80)
                    pygame.draw.line(self.screen, c_col, (ax0, ay0), (ax1, ay1), max(2, int(round(3 * z))))
                    pygame.draw.circle(self.screen, c_col, (ax1, ay1), max(3, int(round(4 * z))))
                    bar_w = int(round(34 * z))
                    bar_h = max(4, int(round(4 * z)))
                    bx_c = int(round(sx - bar_w * 0.5))
                    by_c = int(round(sy - draw_r - 16))
                    pygame.draw.rect(self.screen, (28, 32, 30), (bx_c, by_c, bar_w, bar_h), border_radius=2)
                    pygame.draw.rect(self.screen, c_col, (bx_c, by_c, max(2, int(round(bar_w * charge))), bar_h), border_radius=2)
                elif a.species == 'snake' and getattr(a, 'is_hidden', False) and a.state not in ("SLEEPING", "HIBERNATING"):
                    hx, hy = a._player_heading_vec()
                    ax0 = int(round(sx + hx * (draw_r + 3.0)))
                    ay0 = int(round(sy + hy * (draw_r + 3.0)))
                    ax1 = int(round(sx + hx * (draw_r + 22.0 * z)))
                    ay1 = int(round(sy + hy * (draw_r + 22.0 * z)))
                    pygame.draw.line(self.screen, (242, 234, 120), (ax0, ay0), (ax1, ay1), max(2, int(round(2 * z))))
                    pygame.draw.circle(self.screen, (242, 234, 120), (ax1, ay1), max(2, int(round(3 * z))))
            if player_view and not self.player_animal.dead and a is not self.player_animal:
                if getattr(a, 'stun_timer', 0) > 0:
                    st_tag = self.small_font.render("* STUN *", True, (255, 232, 92))
                    self.screen.blit(st_tag, st_tag.get_rect(center=(int(round(sx)), int(round(sy - draw_r - 22)))))
                elif (
                    getattr(a, 'retaliate_target', None) is self.player_animal
                    or getattr(a, 'bear_aggressor', None) is self.player_animal
                ):
                    r_tag = self.small_font.render("!", True, (255, 110, 96))
                    self.screen.blit(r_tag, r_tag.get_rect(center=(int(round(sx)), int(round(sy - draw_r - 22)))))
                if a.species == 'deer' and self.player_animal.species == 'deer':
                    if not a.is_adult and self.player_animal in (getattr(a, 'parents', None) or []):
                        tag = self.small_font.render("Fawn", True, (242, 236, 175))
                        self.screen.blit(tag, tag.get_rect(center=(int(round(sx)), int(round(sy - draw_r - 12)))))
                    elif self.world.season == "fall" and a.is_adult and a.gender != self.player_animal.gender:
                        dist_m = math.hypot(a.x - p_x, a.y - p_y)
                        if dist_m <= vis_outer:
                            if self.player_animal.gender == "female":
                                elig = (not self.player_animal.pregnant) and (not self.player_animal._dependent_children_in_pack())
                                already = (self.player_animal.pregnant and self.player_animal.mate is a)
                            else:
                                elig = (not getattr(a, 'pregnant', False)) and (not a._dependent_children_in_pack())
                                already = (getattr(a, 'pregnant', False) and getattr(a, 'mate', None) is self.player_animal)
                            if already:
                                lbl_t, lbl_c = ("Mated", (150, 240, 160))
                            elif elig and dist_m <= config.PLAYER_MATE_RANGE:
                                lbl_t, lbl_c = ("Mate [E]", (255, 224, 110))
                            else:
                                lbl_t = "Female" if a.gender == "female" else "Male"
                                lbl_c = (255, 175, 210) if a.gender == "female" else (150, 215, 255)
                            tag = self.small_font.render(lbl_t, True, lbl_c)
                            self.screen.blit(tag, tag.get_rect(center=(int(round(sx)), int(round(sy - draw_r - 13)))))
                elif a.species == 'rabbit' and self.player_animal.species == 'rabbit' and self.world.season == "fall":
                    if a.is_adult and a.gender != self.player_animal.gender and math.hypot(a.x - p_x, a.y - p_y) <= vis_outer:
                        pb = getattr(self.player_animal, 'home_burrow', None)
                        is_burrow_mate = (pb is not None and (pb.get_male() is a or pb.get_female() is a))
                        if is_burrow_mate:
                            already = (
                                self.player_animal.pregnant if self.player_animal.gender == "female"
                                else getattr(a, 'pregnant', False)
                            )
                            can_mate = (not already) and (self.player_animal.find_nearby_mate(self.world, self.animals) is a)
                            if already:
                                lbl_t, lbl_c = ("Mated", (150, 240, 160))
                            elif can_mate:
                                lbl_t, lbl_c = ("Mate [E]", (255, 224, 110))
                            else:
                                lbl_t, lbl_c = ("Burrow Mate", (226, 214, 148))
                            tag = self.small_font.render(lbl_t, True, lbl_c)
                            self.screen.blit(tag, tag.get_rect(center=(int(round(sx)), int(round(sy - draw_r - 13)))))
                elif a.species == 'wolf' and self.player_animal.species == 'wolf':
                    in_my_pack = (getattr(self.player_animal, 'pack', None) is not None and getattr(a, 'pack', None) is self.player_animal.pack)
                    if not a.is_adult and self.player_animal in (getattr(a, 'parents', None) or []):
                        tag = self.small_font.render("Pup", True, (242, 236, 175))
                        self.screen.blit(tag, tag.get_rect(center=(int(round(sx)), int(round(sy - draw_r - 12)))))
                    elif self.world.season == "fall" and a.is_adult and a.gender != self.player_animal.gender and math.hypot(a.x - p_x, a.y - p_y) <= vis_outer:
                        already = (
                            self.player_animal.pregnant if self.player_animal.gender == "female"
                            else getattr(a, 'pregnant', False)
                        ) and (self.player_animal.mate is a or getattr(a, 'mate', None) is self.player_animal)
                        dist_m = math.hypot(a.x - p_x, a.y - p_y)
                        elig = (self.player_animal.find_nearby_mate(self.world, [a]) is a)
                        if already:
                            lbl_t, lbl_c = ("Mated", (150, 240, 160))
                        elif elig and dist_m <= config.PLAYER_MATE_RANGE:
                            lbl_t, lbl_c = ("Mate [E]", (255, 224, 110))
                        else:
                            lbl_t = "Pack" if in_my_pack else ("Female" if a.gender == "female" else "Male")
                            lbl_c = (176, 232, 190) if in_my_pack else ((255, 175, 210) if a.gender == "female" else (150, 215, 255))
                        tag = self.small_font.render(lbl_t, True, lbl_c)
                        self.screen.blit(tag, tag.get_rect(center=(int(round(sx)), int(round(sy - draw_r - 13)))))
                    elif in_my_pack:
                        tag = self.small_font.render("Pack", True, (176, 232, 190))
                        self.screen.blit(tag, tag.get_rect(center=(int(round(sx)), int(round(sy - draw_r - 12)))))
                elif a.species == 'fox' and self.player_animal.species == 'fox':
                    if not a.is_adult and a in getattr(self.player_animal, 'pups', []):
                        tag = self.small_font.render("Pup", True, (242, 236, 175))
                        self.screen.blit(tag, tag.get_rect(center=(int(round(sx)), int(round(sy - draw_r - 12)))))
                    elif self.world.season in ("fall", "winter") and a.is_adult and a.gender != self.player_animal.gender and math.hypot(a.x - p_x, a.y - p_y) <= vis_outer:
                        already = (
                            self.player_animal.pregnant if self.player_animal.gender == "female"
                            else getattr(a, 'pregnant', False)
                        ) and (self.player_animal.mate is a or getattr(a, 'mate', None) is self.player_animal)
                        dist_m = math.hypot(a.x - p_x, a.y - p_y)
                        if already:
                            lbl_t, lbl_c = ("Mated", (150, 240, 160))
                        elif dist_m <= config.PLAYER_MATE_RANGE and not (self.player_animal.gender == "female" and self.player_animal.pregnant) and not (self.player_animal.gender == "male" and getattr(a, 'pregnant', False)):
                            lbl_t, lbl_c = ("Mate [E]", (255, 224, 110))
                        else:
                            lbl_t = "Female" if a.gender == "female" else "Male"
                            lbl_c = (255, 175, 210) if a.gender == "female" else (150, 215, 255)
                        tag = self.small_font.render(lbl_t, True, lbl_c)
                        self.screen.blit(tag, tag.get_rect(center=(int(round(sx)), int(round(sy - draw_r - 13)))))
                elif a.species == 'bear' and self.player_animal.species == 'bear':
                    if not a.is_adult and a in getattr(self.player_animal, 'cubs', []):
                        tag = self.small_font.render("Cub", True, (242, 236, 175))
                        self.screen.blit(tag, tag.get_rect(center=(int(round(sx)), int(round(sy - draw_r - 12)))))
                    elif self.world.season == "fall" and a.is_adult and a.gender != self.player_animal.gender and math.hypot(a.x - p_x, a.y - p_y) <= vis_outer:
                        already = (
                            self.player_animal.pregnant if self.player_animal.gender == "female"
                            else getattr(a, 'pregnant', False)
                        ) and (self.player_animal.mate is a or getattr(a, 'mate', None) is self.player_animal)
                        dist_m = math.hypot(a.x - p_x, a.y - p_y)
                        if already:
                            lbl_t, lbl_c = ("Mated", (150, 240, 160))
                        elif self.player_animal.find_nearby_mate(self.world, [a]) is a and dist_m <= config.PLAYER_MATE_RANGE + 15.0:
                            lbl_t, lbl_c = ("Mate [E]", (255, 224, 110))
                        else:
                            lbl_t = "Female" if a.gender == "female" else "Male"
                            lbl_c = (255, 175, 210) if a.gender == "female" else (150, 215, 255)
                        tag = self.small_font.render(lbl_t, True, lbl_c)
                        self.screen.blit(tag, tag.get_rect(center=(int(round(sx)), int(round(sy - draw_r - 13)))))
                elif a.species in ('sparrow', 'hawk', 'vulture') and a.species == self.player_animal.species:
                    if getattr(a, 'is_nestling', False) and p_bird_nest is not None and getattr(a, 'home_nest', None) is p_bird_nest:
                        tag = self.small_font.render("Chick", True, (242, 236, 175))
                        self.screen.blit(tag, tag.get_rect(center=(int(round(sx)), int(round(sy - draw_r - 12)))))
                    elif not a.is_adult:
                        pass
                    elif self.world.season in ("spring", "summer") and a.gender != self.player_animal.gender and math.hypot(a.x - p_x, a.y - p_y) <= vis_outer:
                        lbl_t = "Female" if a.gender == "female" else "Male"
                        lbl_c = (255, 175, 210) if a.gender == "female" else (150, 215, 255)
                        tag = self.small_font.render(lbl_t, True, lbl_c)
                        self.screen.blit(tag, tag.get_rect(center=(int(round(sx)), int(round(sy - draw_r - 13)))))
                elif a.species == 'squirrel' and self.player_animal.species == 'squirrel':
                    if not a.is_adult and self.player_animal in (getattr(a, 'parents', None) or []):
                        tag = self.small_font.render("Baby", True, (242, 236, 175))
                        self.screen.blit(tag, tag.get_rect(center=(int(round(sx)), int(round(sy - draw_r - 12)))))
                    elif self.world.season in ("fall", "winter") and a.is_adult and a.gender != self.player_animal.gender and math.hypot(a.x - p_x, a.y - p_y) <= vis_outer:
                        already = (
                            self.player_animal.pregnant if self.player_animal.gender == "female"
                            else getattr(a, 'pregnant', False)
                        ) and (self.player_animal.mate is a or getattr(a, 'mate', None) is self.player_animal)
                        dist_m = math.hypot(a.x - p_x, a.y - p_y)
                        if already:
                            lbl_t, lbl_c = ("Mated", (150, 240, 160))
                        elif dist_m <= config.PLAYER_MATE_RANGE and self.player_animal.in_tree is None:
                            lbl_t, lbl_c = ("Mate [E]", (255, 224, 110))
                        else:
                            lbl_t = "Female" if a.gender == "female" else "Male"
                            lbl_c = (255, 175, 210) if a.gender == "female" else (150, 215, 255)
                        tag = self.small_font.render(lbl_t, True, lbl_c)
                        self.screen.blit(tag, tag.get_rect(center=(int(round(sx)), int(round(sy - draw_r - 13)))))
                elif a.species == 'beaver' and self.player_animal.species == 'beaver':
                    if not a.is_adult and self.player_animal in (getattr(a, 'parents', None) or []):
                        tag = self.small_font.render("Kit", True, (242, 236, 175))
                        self.screen.blit(tag, tag.get_rect(center=(int(round(sx)), int(round(sy - draw_r - 12)))))
                    elif self.world.season == "winter" and a.is_adult and a.gender != self.player_animal.gender and math.hypot(a.x - p_x, a.y - p_y) <= vis_outer:
                        already = (
                            self.player_animal.pregnant if self.player_animal.gender == "female"
                            else getattr(a, 'pregnant', False)
                        ) and (self.player_animal.mate is a or getattr(a, 'mate', None) is self.player_animal)
                        if already:
                            lbl_t, lbl_c = ("Mated", (150, 240, 160))
                        elif self.player_animal.in_dam and self.player_animal.state == "SLEEPING" and a.in_dam:
                            lbl_t, lbl_c = ("Mate [E]", (255, 224, 110))
                        else:
                            lbl_t = "Female" if a.gender == "female" else "Male"
                            lbl_c = (255, 175, 210) if a.gender == "female" else (150, 215, 255)
                        tag = self.small_font.render(lbl_t, True, lbl_c)
                        self.screen.blit(tag, tag.get_rect(center=(int(round(sx)), int(round(sy - draw_r - 13)))))
            if (
                player_view
                and not self.player_animal.dead
                and getattr(self.player_animal, 'pack', None) is not None
                and getattr(a, 'pack', None) is self.player_animal.pack
            ):
                p_pk = self.player_animal.pack
                rk = getattr(a, 'group_rank', 1)
                is_alpha_m = (p_pk.alpha is a or rk == 1)
                g_name = getattr(p_pk, 'group_name', f"{a.species.capitalize()} Group")
                tag_surf = self._get_group_member_tag_surface(g_name, rk, is_alpha_m)
                if a is self.player_animal:
                    has_top = (
                        (getattr(a, 'grapple_partner', None) is not None and getattr(a, 'grapple_role', None) == 'defender')
                        or a.state == "SLEEPING"
                        or getattr(a, 'posture_timer', 0) > 0
                        or getattr(a, 'submit_timer', 0) > 0
                        or (a.species == 'fox' and getattr(a, 'player_pounce_charge', 0.0) > 0.02)
                    )
                else:
                    has_top = (
                        getattr(a, 'stun_timer', 0) > 0
                        or getattr(a, 'retaliate_target', None) is self.player_animal
                        or getattr(a, 'bear_aggressor', None) is self.player_animal
                        or getattr(a, 'judging_cat_timer', 0) > 0
                        or (not a.is_adult and self.player_animal in (getattr(a, 'parents', None) or []))
                        or a.species == 'wolf'
                        or (self.world.season == "fall" and a.is_adult and a.gender != self.player_animal.gender)
                    )
                tag_bottom_y = int(round(sy - max(5.0, draw_r) - (26 if has_top else 10)))
                self.screen.blit(tag_surf, tag_surf.get_rect(midbottom=(int(round(sx)), tag_bottom_y)))

    def _get_group_member_tag_surface(self, group_name, rank, is_alpha):
        """Return cached translucent two-line badge with group name and pecking-order rank."""
        key = (str(group_name), int(rank), bool(is_alpha))
        cached = self._group_tag_cache.get(key)
        if cached is not None:
            return cached
        if len(self._group_tag_cache) >= 128:
            self._group_tag_cache.clear()
        name_col = (250, 232, 158) if is_alpha else (212, 240, 216)
        rank_txt = "#1 Alpha" if is_alpha else f"Rank #{int(rank)}"
        rank_col = (255, 214, 92) if is_alpha else (196, 228, 250)
        name_s = self.small_font.render(str(group_name), True, name_col)
        rank_s = self.small_font.render(rank_txt, True, rank_col)
        w = max(name_s.get_width(), rank_s.get_width()) + 12
        h = name_s.get_height() + rank_s.get_height() + 5
        pill = pygame.Surface((w, h), pygame.SRCALPHA)
        pill.fill((10, 16, 12, 176))
        border_col = (228, 194, 96, 210) if is_alpha else (128, 176, 142, 195)
        pygame.draw.rect(pill, border_col, (0, 0, w, h), 1, border_radius=5)
        pill.blit(name_s, name_s.get_rect(centerx=w // 2, top=2))
        pill.blit(rank_s, rank_s.get_rect(centerx=w // 2, top=2 + name_s.get_height()))
        self._group_tag_cache[key] = pill
        return pill

    def _draw_snake(self, snake, color):
        """Draw a snake as a slithering squiggly body oriented along its heading."""
        speed = math.hypot(snake.vx, snake.vy)
        moving = speed > 0.05
        if moving:
            heading = math.atan2(snake.vy, snake.vx)
            snake._render_heading = heading
        else:
            heading = getattr(snake, '_render_heading', getattr(snake, 'roam_direction', 0.0))

        z = self.render_zoom
        chonk = self._chonk_factor(snake)
        fullness = max(0.0, min(1.0, (chonk - 0.65) / 0.80))
        base_t = (3.0 if snake.is_adult else 2.0) * z
        if snake.is_adult:
            body_len, amp = 16.0 * z, 3.2 * z
        else:
            body_len, amp = 10.0 * z, 2.2 * z
        thickness = max(2 if snake.is_adult else 1, int(round(base_t * (0.65 + 0.55 * fullness))))
        if getattr(snake, 'state', None) == 'LUNGING':
            body_len *= 1.25
            amp *= 0.45

        phase = (snake.tick_count * 0.25 if moving else 0.0) + getattr(snake, 'tick_offset', 0)
        fx, fy = math.cos(heading), math.sin(heading)
        px, py = -fy, fx
        cx, cy = self._w2s(snake.x, snake.y)
        n_seg = 14 if z > 1.05 else 6
        pts = []
        for i in range(n_seg + 1):
            t = i / float(n_seg)
            back = (t - 0.2) * body_len
            wave = math.sin(t * math.tau * 1.15 - phase) * amp * (0.25 + 0.75 * t)
            pts.append((int(round(cx - fx * back + px * wave)), int(round(cy - fy * back + py * wave))))

        pygame.draw.lines(self.screen, color, False, pts, thickness)
        if z > 1.05:
            pattern_c = self._shade(color, -26)
            dot_r = max(1, int(round(thickness * 0.34)))
            for pt in pts[2:-1:2]:
                pygame.draw.circle(self.screen, pattern_c, pt, dot_r)
        if fullness > 0.35:
            mid_r = max(1, int(round((base_t * 1.15) * (0.45 + 0.70 * fullness))))
            side_r = max(1, int(round(mid_r * 0.82)))
            mid_idx = n_seg // 2
            pygame.draw.circle(self.screen, color, pts[mid_idx], mid_r)
            pygame.draw.circle(self.screen, color, pts[max(1, mid_idx - 1)], side_r)
            pygame.draw.circle(self.screen, color, pts[min(n_seg - 1, mid_idx + 1)], side_r)
        head_r = max(2, int(round(base_t - 0.5 * z)))
        pygame.draw.circle(self.screen, color, pts[0], head_r)
        if z > 1.05:
            hx, hy = pts[0]
            for sign in (-1, 1):
                ex, ey = self._local_pt(hx, hy, fx, fy, px, py, head_r * 0.25, sign * head_r * 0.55)
                pygame.draw.circle(self.screen, (220, 195, 70), (ex, ey), max(1, int(round(0.9 * z))))
            t_base = self._local_pt(hx, hy, fx, fy, px, py, head_r * 0.9, 0)
            t_tip = self._local_pt(hx, hy, fx, fy, px, py, head_r * 1.9, 0)
            pygame.draw.line(self.screen, (210, 62, 72), t_base, t_tip, max(1, int(round(0.9 * z))))

    @staticmethod
    def _chonk_factor(animal):
        """Return width multiplier based on fullness (hunger + stored bear fat)."""
        max_h = getattr(animal, 'max_hunger', 100.0)
        if max_h <= 0:
            return 1.0
        total_energy = getattr(animal, 'hunger', max_h) + getattr(animal, 'fat_reserve', 0.0)
        max_full = 1.35 if getattr(animal, 'species', None) == 'bear' else 1.0
        fullness = max(0.0, min(max_full, total_energy / max_h))
        return 0.65 + 0.80 * fullness

    @staticmethod
    def _shade(color, delta, alpha=None):
        """Shift RGB channels by delta, clamped to 0..255, with optional alpha."""
        rgb = (
            max(0, min(255, int(color[0] + delta))),
            max(0, min(255, int(color[1] + delta))),
            max(0, min(255, int(color[2] + delta))),
        )
        return (*rgb, alpha) if alpha is not None else rgb

    @staticmethod
    def _animal_heading(animal):
        """Return facing angle in radians and remember last non-zero velocity heading."""
        vx = getattr(animal, 'vx', 0.0)
        vy = getattr(animal, 'vy', 0.0)
        if math.hypot(vx, vy) > 0.05:
            heading = math.atan2(vy, vx)
            animal._render_heading = heading
            return heading
        if getattr(animal, 'flying', False) and hasattr(animal, 'flight_heading'):
            return animal.flight_heading
        if animal.species == 'fish' and hasattr(animal, 'swim_heading'):
            return animal.swim_heading
        return getattr(animal, '_render_heading', getattr(animal, 'roam_direction', 0.0))

    @staticmethod
    def _local_pt(cx, cy, fx, fy, px, py, fwd, side):
        """Convert (forward, lateral) offset into integer screen coordinates."""
        return (int(round(cx + fx * fwd + px * side)), int(round(cy + fy * fwd + py * side)))

    _OVAL_UNIT_8 = tuple(
        (math.cos(i * (math.tau / 8.0)), math.sin(i * (math.tau / 8.0)))
        for i in range(8)
    )
    _OVAL_UNIT_20 = tuple(
        (math.cos(i * (math.tau / 20.0)), math.sin(i * (math.tau / 20.0)))
        for i in range(20)
    )

    def _draw_oriented_oval(self, surface, color, cx, cy, fx, fy, px, py,
                            fwd_off, side_off, rx, ry, steps=10):
        """Draw an ellipse centered at (fwd_off, side_off) oriented along (fx, fy)."""
        rx = max(1.5, rx)
        ry = max(1.5, ry)
        unit = self._OVAL_UNIT_20 if self.render_zoom > 1.05 else self._OVAL_UNIT_8
        pts = [
            (
                int(round(cx + fx * (fwd_off + cu * rx) + px * (side_off + su * ry))),
                int(round(cy + fy * (fwd_off + cu * rx) + py * (side_off + su * ry))),
            )
            for cu, su in unit
        ]
        pygame.draw.polygon(surface, color, pts)

    def _draw_rabbit(self, a, color, r):
        """Draw a rabbit with oval body, light fluffy tail, head, and two ears."""
        heading = self._animal_heading(a)
        fx, fy = math.cos(heading), math.sin(heading)
        px, py = -fy, fx
        r = max(2.2, float(r))
        cx, cy = self._w2s(a.x, a.y)
        chonk = self._chonk_factor(a)

        # Fluffy light tail behind body
        tail_pt = self._local_pt(cx, cy, fx, fy, px, py, -r * 1.15, 0)
        pygame.draw.circle(self.screen, self._shade(color, 45), tail_pt, max(1, int(round(r * 0.48))))

        # Plump oval body
        self._draw_oriented_oval(self.screen, color, cx, cy, fx, fy, px, py,
                                 -r * 0.08, 0, r * 1.1 * (1.0 + (chonk - 1.0) * 0.18), r * 0.85 * chonk)
        if r >= 8.5:
            self._draw_oriented_oval(self.screen, self._shade(color, 18), cx, cy, fx, fy, px, py,
                                     -r * 0.02, 0, r * 0.68, r * 0.46 * chonk)

        # Head forward
        head_pt = self._local_pt(cx, cy, fx, fy, px, py, r * 0.82, 0)
        head_r = max(2, int(round(r * 0.62)))
        pygame.draw.circle(self.screen, self._shade(color, 8), head_pt, head_r)

        # Two elongated ears swept slightly back/out
        ear_color = self._shade(color, -18)
        inner_color = (225, 165, 175)
        inner_w = max(1, int(round(r * 0.16)))
        for sign in (-1, 1):
            ear_pts = [
                self._local_pt(cx, cy, fx, fy, px, py, r * 0.72, sign * r * 0.25),
                self._local_pt(cx, cy, fx, fy, px, py, r * 0.22, sign * r * 0.85),
                self._local_pt(cx, cy, fx, fy, px, py, -r * 0.15, sign * r * 0.55),
                self._local_pt(cx, cy, fx, fy, px, py, r * 0.45, sign * r * 0.15),
            ]
            pygame.draw.polygon(self.screen, ear_color, ear_pts)
            e0 = self._local_pt(cx, cy, fx, fy, px, py, r * 0.58, sign * r * 0.30)
            e1 = self._local_pt(cx, cy, fx, fy, px, py, r * 0.08, sign * r * 0.68)
            pygame.draw.line(self.screen, inner_color, e0, e1, inner_w)
            if r >= 8.5:
                eye_pt = self._local_pt(cx, cy, fx, fy, px, py, r * 0.96, sign * r * 0.28)
                eye_r = max(1, int(round(r * 0.14)))
                pygame.draw.circle(self.screen, (22, 18, 18), eye_pt, eye_r)
                if eye_r >= 2:
                    pygame.draw.circle(self.screen, (250, 248, 248), (eye_pt[0] - 1, eye_pt[1] - 1), 1)
        if r >= 8.5:
            nose_pt = self._local_pt(cx, cy, fx, fy, px, py, r * 1.38, 0)
            pygame.draw.circle(self.screen, (232, 146, 158), nose_pt, max(1, int(round(r * 0.14))))

    def _draw_deer(self, a, color, r):
        """Draw a deer with tail, head/ears, and branching antlers for adult males."""
        heading = self._animal_heading(a)
        fx, fy = math.cos(heading), math.sin(heading)
        px, py = -fy, fx
        r = max(3.5, float(r))
        cx, cy = self._w2s(a.x, a.y)
        chonk = self._chonk_factor(a)

        # Short white-ish tail behind
        tail_pts = [
            self._local_pt(cx, cy, fx, fy, px, py, -r * 1.05, -r * 0.22),
            self._local_pt(cx, cy, fx, fy, px, py, -r * 1.55, 0),
            self._local_pt(cx, cy, fx, fy, px, py, -r * 1.05, r * 0.22),
        ]
        pygame.draw.polygon(self.screen, (238, 232, 220), tail_pts)

        # Elongated body
        self._draw_oriented_oval(self.screen, color, cx, cy, fx, fy, px, py,
                                 -r * 0.05, 0, r * 1.25 * (1.0 + (chonk - 1.0) * 0.15), r * 0.78 * chonk)
        if r >= 11.0:
            self._draw_oriented_oval(self.screen, self._shade(color, 16), cx, cy, fx, fy, px, py,
                                     -r * 0.02, 0, r * 0.78, r * 0.40 * chonk)
            if not a.is_adult:
                spot_c = (242, 232, 210)
                spot_r = max(1, int(round(r * 0.12)))
                for f_off, s_off in ((-0.45, -0.32), (-0.15, 0.30), (0.15, -0.28), (-0.52, 0.24)):
                    pygame.draw.circle(self.screen, spot_c, self._local_pt(cx, cy, fx, fy, px, py, r * f_off, r * s_off), spot_r)

        # Neck + head
        neck_pt = self._local_pt(cx, cy, fx, fy, px, py, r * 0.95, 0)
        head_pt = self._local_pt(cx, cy, fx, fy, px, py, r * 1.32, 0)
        nose_pt = self._local_pt(cx, cy, fx, fy, px, py, r * 1.68, 0)
        pygame.draw.line(self.screen, self._shade(color, -6), neck_pt, head_pt, max(3, int(round(r * 0.72))))
        pygame.draw.circle(self.screen, self._shade(color, 10), head_pt, max(2, int(round(r * 0.52))))
        pygame.draw.circle(self.screen, (36, 26, 22) if r >= 11.0 else self._shade(color, 4), nose_pt, max(1, int(round(r * 0.22))))

        # Side ears
        ear_c = self._shade(color, -22)
        for sign in (-1, 1):
            eb = self._local_pt(cx, cy, fx, fy, px, py, r * 1.15, sign * r * 0.35)
            et = self._local_pt(cx, cy, fx, fy, px, py, r * 0.92, sign * r * 0.85)
            pygame.draw.line(self.screen, ear_c, eb, et, max(1, int(round(r * 0.22))))
            if r >= 11.0:
                eye_pt = self._local_pt(cx, cy, fx, fy, px, py, r * 1.36, sign * r * 0.28)
                eye_r = max(1, int(round(r * 0.12)))
                pygame.draw.circle(self.screen, (22, 16, 14), eye_pt, eye_r)
                if eye_r >= 2:
                    pygame.draw.circle(self.screen, (250, 248, 248), (eye_pt[0] - 1, eye_pt[1] - 1), 1)

        # Branching antlers on adult males only (with winter->spring shed & regrowth)
        if a.is_adult and a.gender == 'male' and getattr(a, 'has_antlers', True):
            g_scale = max(0.35, min(1.0, getattr(a, 'antler_growth', 1.0)))
            antler_c = (212, 194, 158)
            beam_w = max(1, int(round(r * 0.20 * (0.7 + 0.3 * g_scale))))
            tine_w = max(1, int(round(r * 0.13)))
            for sign in (-1, 1):
                base = self._local_pt(cx, cy, fx, fy, px, py, r * 1.22, sign * r * 0.25)
                mid = self._local_pt(cx, cy, fx, fy, px, py, r * (1.22 - 0.17 * g_scale), sign * r * (0.25 + 0.63 * g_scale))
                tip = self._local_pt(cx, cy, fx, fy, px, py, r * (1.22 + 0.06 * g_scale), sign * r * (0.25 + 1.07 * g_scale))
                tine1 = self._local_pt(cx, cy, fx, fy, px, py, r * (1.22 + 0.26 * g_scale), sign * r * (0.25 + 0.47 * g_scale))
                tine2 = self._local_pt(cx, cy, fx, fy, px, py, r * (1.22 - 0.37 * g_scale), sign * r * (0.25 + 0.90 * g_scale))
                pygame.draw.line(self.screen, antler_c, base, mid, beam_w)
                pygame.draw.line(self.screen, antler_c, mid, tip, beam_w)
                pygame.draw.line(self.screen, antler_c, mid, tine1, tine_w)
                if g_scale >= 0.6:
                    pygame.draw.line(self.screen, antler_c, mid, tine2, tine_w)

    def _draw_canid(self, a, color, r):
        """Draw a wolf or fox with torso, bushy tail, pointed snout, and ears."""
        heading = self._animal_heading(a)
        fx, fy = math.cos(heading), math.sin(heading)
        px, py = -fy, fx
        r = max(2.8, float(r))
        cx, cy = self._w2s(a.x, a.y)
        chonk = self._chonk_factor(a)
        is_fox = (a.species == 'fox')

        # Bushy trailing tail (white tip for foxes, dark tip for wolves)
        tail_mid = self._local_pt(cx, cy, fx, fy, px, py, -r * 1.45, 0)
        tail_tip = self._local_pt(cx, cy, fx, fy, px, py, -r * (2.05 if is_fox else 1.85), 0)
        self._draw_oriented_oval(self.screen, self._shade(color, -12), cx, cy, fx, fy, px, py,
                                 -r * 1.45, 0, r * 0.65, r * (0.40 if is_fox else 0.30))
        tip_color = (242, 238, 228) if is_fox else self._shade(color, -40)
        pygame.draw.circle(self.screen, tip_color, tail_tip, max(1, int(round(r * (0.34 if is_fox else 0.24)))))
        pygame.draw.circle(self.screen, self._shade(color, -15), tail_mid, max(1, int(round(r * 0.28))))

        # Athletic torso
        self._draw_oriented_oval(self.screen, color, cx, cy, fx, fy, px, py,
                                 -r * 0.05, 0, r * 1.18 * (1.0 + (chonk - 1.0) * 0.15), r * 0.72 * chonk)
        if r >= 9.5:
            self._draw_oriented_oval(self.screen, self._shade(color, -16 if not is_fox else 16), cx, cy, fx, fy, px, py,
                                     r * 0.12, 0, r * 0.68, r * 0.38 * chonk)

        # Head + pointed snout
        head_pt = self._local_pt(cx, cy, fx, fy, px, py, r * 0.92, 0)
        pygame.draw.circle(self.screen, self._shade(color, 10), head_pt, max(2, int(round(r * 0.56))))
        snout_pts = [
            self._local_pt(cx, cy, fx, fy, px, py, r * 1.02, -r * 0.32),
            self._local_pt(cx, cy, fx, fy, px, py, r * 1.62, 0),
            self._local_pt(cx, cy, fx, fy, px, py, r * 1.02, r * 0.32),
        ]
        pygame.draw.polygon(self.screen, self._shade(color, 16), snout_pts)
        nose_pt = self._local_pt(cx, cy, fx, fy, px, py, r * 1.60, 0)
        pygame.draw.circle(self.screen, (25, 22, 22), nose_pt, max(1, int(round(r * 0.18))))

        # Pointed triangular ears
        ear_color = self._shade(color, -38) if is_fox else self._shade(color, -25)
        for sign in (-1, 1):
            ear_pts = [
                self._local_pt(cx, cy, fx, fy, px, py, r * 0.98, sign * r * 0.22),
                self._local_pt(cx, cy, fx, fy, px, py, r * 0.62, sign * r * 0.72),
                self._local_pt(cx, cy, fx, fy, px, py, r * 0.58, sign * r * 0.26),
            ]
            pygame.draw.polygon(self.screen, ear_color, ear_pts)
            if r >= 9.5:
                eye_pt = self._local_pt(cx, cy, fx, fy, px, py, r * 1.12, sign * r * 0.24)
                pygame.draw.circle(self.screen, (218, 178, 62), eye_pt, max(1, int(round(r * 0.12))))
                pygame.draw.circle(self.screen, (20, 18, 16), eye_pt, max(1, int(round(r * 0.06))))

    def _draw_fish(self, a, color, r):
        """Draw an elongated carp / trout / salmon with fusiform body, dorsal/pelvic/pectoral fins, forked tail, and species accents."""
        heading = self._animal_heading(a)
        fx, fy = math.cos(heading), math.sin(heading)
        px, py = -fy, fx
        z = self.render_zoom
        r = max(2.4, float(r))
        cx, cy = self._w2s(a.x, a.y)
        jump_t = getattr(a, 'jump_timer', 0)
        if jump_t > 0:
            j_alt = float(getattr(a, 'jump_altitude', 0.5))
            pygame.draw.ellipse(
                self.screen,
                (28, 56, 118),
                pygame.Rect(int(round(cx - r * 1.25)), int(round(cy - r * 0.42)), max(4, int(round(r * 2.5))), max(3, int(round(r * 0.85)))),
            )
            pygame.draw.ellipse(
                self.screen,
                (212, 238, 255),
                pygame.Rect(int(round(cx - r * 1.55)), int(round(cy - r * 0.58)), max(5, int(round(r * 3.1))), max(4, int(round(r * 1.16)))),
                max(1, int(round(z))),
            )
            cy -= j_alt * 15.0 * z
            r *= (1.0 + 0.36 * j_alt)
        chonk = self._chonk_factor(a)
        fin_out = max(0.9, chonk)
        wag = math.sin(getattr(a, 'swim_phase', getattr(a, 'tick_count', 0) * 0.2)) * r * 0.24
        is_uw = getattr(a, 'underwater', False)
        is_adult = getattr(a, 'is_adult', True)
        variant = getattr(a, 'fish_variant', 'carp')
        mig_ph = getattr(a, 'migration_phase', '')
        spawning = is_adult and (mig_ph in ("MIGRATING_UP", "WINTER_POND") or getattr(a, 'state', '') in ("MIGRATING_UP", "FERTILIZING"))

        if is_uw:
            body_col = (72, 108, 134)
            back_col = (44, 72, 98)
            stripe_col = (94, 134, 158)
            fin_col = (58, 92, 118)
            head_col = (46, 76, 102)
        elif spawning:
            if variant == 'carp':
                body_col = (164, 128, 56)
                back_col = (98, 72, 28)
                stripe_col = (198, 154, 68)
                fin_col = (138, 102, 42)
                head_col = (86, 66, 28)
            else:
                body_col = (168, 72, 56)
                back_col = (94, 42, 34)
                stripe_col = (206, 98, 72)
                fin_col = (118, 56, 44)
                head_col = (52, 84, 58)
        elif not is_adult:
            body_col = (138, 162, 156)
            back_col = (64, 92, 74)
            stripe_col = (176, 194, 186)
            fin_col = (112, 126, 104)
            head_col = (72, 98, 78)
        elif variant == 'carp':
            body_col = (176, 138, 66)
            back_col = (88, 70, 32)
            stripe_col = (212, 174, 88)
            fin_col = (152, 104, 46)
            head_col = (96, 74, 34)
        elif variant == 'salmon':
            body_col = (164, 184, 198)
            back_col = (46, 76, 102)
            stripe_col = (196, 214, 226)
            fin_col = (114, 132, 148)
            head_col = (52, 82, 104)
        else:  # rainbow/brook trout
            body_col = (152, 174, 174)
            back_col = (52, 84, 62)
            stripe_col = (190, 114, 124)
            fin_col = (118, 126, 98)
            head_col = (62, 94, 70)

        w_mult = 1.12 if variant == 'carp' else 0.96
        w_mid = r * 0.33 * w_mult * (0.85 + 0.15 * chonk)
        w_sh = r * 0.37 * w_mult * (0.85 + 0.15 * chonk)
        w_belly = r * 0.25 * w_mult * chonk
        w_ped = r * 0.105

        # Pectoral side fins behind gill plate + smaller pelvic fins further back
        for sign in (-1, 1):
            pect = [
                self._local_pt(cx, cy, fx, fy, px, py, r * 0.50, sign * w_sh * 0.85),
                self._local_pt(cx, cy, fx, fy, px, py, -r * 0.10, sign * (w_sh + r * 0.42 * fin_out)),
                self._local_pt(cx, cy, fx, fy, px, py, -r * 0.18, sign * w_sh * 0.72),
            ]
            pygame.draw.polygon(self.screen, fin_col, pect)
            if r >= 4.5:
                pelv = [
                    self._local_pt(cx, cy, fx, fy, px, py, -r * 0.42, sign * w_belly * 0.78),
                    self._local_pt(cx, cy, fx, fy, px, py, -r * 0.76, sign * (w_belly + r * 0.22)),
                    self._local_pt(cx, cy, fx, fy, px, py, -r * 0.80, sign * w_belly * 0.52),
                ]
                pygame.draw.polygon(self.screen, self._shade(fin_col, -12), pelv)

        # Broad lunate / forked caudal tail fin
        tail_pts = [
            self._local_pt(cx, cy, fx, fy, px, py, -r * 1.32, -w_ped + wag * 0.45),
            self._local_pt(cx, cy, fx, fy, px, py, -r * 2.06, -r * 0.58 + wag),
            self._local_pt(cx, cy, fx, fy, px, py, -r * 1.72, wag),
            self._local_pt(cx, cy, fx, fy, px, py, -r * 2.06, r * 0.58 + wag),
            self._local_pt(cx, cy, fx, fy, px, py, -r * 1.32, w_ped + wag * 0.45),
        ]
        pygame.draw.polygon(self.screen, fin_col, tail_pts)

        # Elongated tapered body (longer carp/salmonid silhouette)
        body_pts = [
            self._local_pt(cx, cy, fx, fy, px, py, r * 1.42, 0.0),
            self._local_pt(cx, cy, fx, fy, px, py, r * 1.04, -w_sh * 0.72),
            self._local_pt(cx, cy, fx, fy, px, py, r * 0.44, -w_sh),
            self._local_pt(cx, cy, fx, fy, px, py, -r * 0.18, -w_mid),
            self._local_pt(cx, cy, fx, fy, px, py, -r * 0.82, -w_belly * 0.72 + wag * 0.15),
            self._local_pt(cx, cy, fx, fy, px, py, -r * 1.36, -w_ped + wag * 0.42),
            self._local_pt(cx, cy, fx, fy, px, py, -r * 1.36, w_ped + wag * 0.42),
            self._local_pt(cx, cy, fx, fy, px, py, -r * 0.82, w_belly * 0.72 + wag * 0.15),
            self._local_pt(cx, cy, fx, fy, px, py, -r * 0.18, w_mid),
            self._local_pt(cx, cy, fx, fy, px, py, r * 0.44, w_sh),
            self._local_pt(cx, cy, fx, fy, px, py, r * 1.04, w_sh * 0.72),
        ]
        pygame.draw.polygon(self.screen, body_col, body_pts)

        # Head / gill cap shading + darker dorsal back & lateral stripe
        head_pts = [
            body_pts[0],
            body_pts[1],
            self._local_pt(cx, cy, fx, fy, px, py, r * 0.64, -w_sh * 0.90),
            self._local_pt(cx, cy, fx, fy, px, py, r * 0.54, 0.0),
            self._local_pt(cx, cy, fx, fy, px, py, r * 0.64, w_sh * 0.90),
            body_pts[10],
        ]
        pygame.draw.polygon(self.screen, head_col, head_pts)
        self._draw_oriented_oval(self.screen, back_col, cx, cy, fx, fy, px, py,
                                 -r * 0.16, 0.0, r * 0.96, w_mid * 0.56)
        if not is_uw:
            p_l0 = self._local_pt(cx, cy, fx, fy, px, py, r * 0.42, 0.0)
            p_l1 = self._local_pt(cx, cy, fx, fy, px, py, -r * 1.12, wag * 0.32)
            pygame.draw.line(self.screen, stripe_col, p_l0, p_l1, max(1, int(round(r * 0.14))))

        # Longer carp dorsal crest or salmonid dorsal + adipose fin
        d_fin = [
            self._local_pt(cx, cy, fx, fy, px, py, r * (0.24 if variant == 'carp' else 0.14), -r * 0.04),
            self._local_pt(cx, cy, fx, fy, px, py, -r * (0.22 if variant == 'carp' else 0.28), -r * (0.22 if variant == 'carp' else 0.18) + wag * 0.08),
            self._local_pt(cx, cy, fx, fy, px, py, -r * (0.58 if variant == 'carp' else 0.46), r * 0.03 + wag * 0.10),
        ]
        pygame.draw.polygon(self.screen, fin_col, d_fin)
        if r >= 4.2 and variant != 'carp':
            ad_p = self._local_pt(cx, cy, fx, fy, px, py, -r * 0.94, wag * 0.28)
            pygame.draw.circle(self.screen, self._shade(fin_col, -16), ad_p, max(1, int(round(r * 0.10))))

        # Twin carp whisker barbels, gill operculum line, scales/parr/spots, and eyes
        if r >= 4.2 and variant == 'carp' and not is_uw:
            barb_col = self._shade(fin_col, -18)
            for sign in (-1, 1):
                b0 = self._local_pt(cx, cy, fx, fy, px, py, r * 1.32, sign * w_sh * 0.22)
                b1 = self._local_pt(cx, cy, fx, fy, px, py, r * 1.48, sign * w_sh * 0.48)
                pygame.draw.line(self.screen, barb_col, b0, b1, max(1, int(round(z * 0.8))))
        if r >= 4.5:
            g0 = self._local_pt(cx, cy, fx, fy, px, py, r * 0.62, -w_sh * 0.72)
            g1 = self._local_pt(cx, cy, fx, fy, px, py, r * 0.50, 0.0)
            g2 = self._local_pt(cx, cy, fx, fy, px, py, r * 0.62, w_sh * 0.72)
            pygame.draw.lines(self.screen, self._shade(head_col, -32), False, [g0, g1, g2], max(1, int(round(z * 0.9))))
            for sign in (-1, 1):
                eye_pt = self._local_pt(cx, cy, fx, fy, px, py, r * 1.04, sign * w_sh * 0.46)
                pygame.draw.circle(self.screen, (226, 232, 224), eye_pt, max(1, int(round(r * 0.12))))
                pygame.draw.circle(self.screen, (18, 22, 26), eye_pt, max(1, int(round(r * 0.07))))
        if r >= 5.5 and not is_uw:
            if not is_adult:
                for p_off in (0.16, -0.26, -0.68):
                    pa_l = self._local_pt(cx, cy, fx, fy, px, py, r * p_off, -w_mid * 0.55)
                    pa_r = self._local_pt(cx, cy, fx, fy, px, py, r * p_off, w_mid * 0.55)
                    pygame.draw.line(self.screen, self._shade(back_col, -18), pa_l, pa_r, max(1, int(round(r * 0.10))))
            elif variant == 'carp':
                scale_col = self._shade(body_col, -28)
                for s_off in (0.28, -0.10, -0.48, -0.86):
                    sc_l = self._local_pt(cx, cy, fx, fy, px, py, r * s_off, -w_mid * 0.42)
                    sc_m = self._local_pt(cx, cy, fx, fy, px, py, r * (s_off - 0.10), 0.0)
                    sc_r = self._local_pt(cx, cy, fx, fy, px, py, r * s_off, w_mid * 0.42)
                    pygame.draw.lines(self.screen, scale_col, False, [sc_l, sc_m, sc_r], 1)
            else:
                spot_col = self._shade(back_col, -28)
                for sx_o, sy_o in ((0.22, -0.14), (-0.10, 0.12), (-0.44, -0.10), (-0.78, 0.08)):
                    sp_pt = self._local_pt(cx, cy, fx, fy, px, py, r * sx_o, r * sy_o + wag * 0.14)
                    pygame.draw.circle(self.screen, spot_col, sp_pt, max(1, int(round(r * 0.06))))

    def _draw_bird(self, a, color, r):
        """Draw sparrow/hawk/vulture with wings when flying and a bird body when landed."""
        heading = self._animal_heading(a)
        fx, fy = math.cos(heading), math.sin(heading)
        px, py = -fy, fx
        r = max(2.2, float(r))
        chonk = self._chonk_factor(a)
        is_flying = getattr(a, 'flying', False)
        alt = float(getattr(a, 'altitude', 1.0 if is_flying else (config.BIRD_TREE_ALTITUDE if getattr(a, 'in_tree', None) is not None else 0.0)))
        in_air_anim = is_flying or getattr(a, 'flight_phase', '') in ('rising', 'landing', 'diving', 'pulling_up')

        if in_air_anim or is_flying:
            viewer_e = 0.0
            if self.is_player_view() and self.player_animal is not None and not self.player_animal.dead and hasattr(self.world, 'get_entity_elevation'):
                viewer_e = self.world.get_entity_elevation(self.player_animal)
            bird_e = self.world.get_entity_elevation(a) if hasattr(self.world, 'get_entity_elevation') else (1.0 if is_flying else 0.0)
            rel_e = max(0.0, bird_e - viewer_e)
            elev_scale = 1.0 + 0.14 * min(4.0, rel_e)
            r_air = r * (1.0 + 0.40 * alt) * elev_scale
            half = max(14, int(math.ceil(r_air * 3.8)))
            surf = pygame.Surface((half * 2, half * 2), pygame.SRCALPHA)
            alpha = max(95, min(225, int(round(225 - 32.0 * min(4.0, rel_e)))))
            cx = cy = float(half)
            # Soft translucent ground shadow below airborne birds whose offset shrinks cleanly as they land
            if alt > 0.05:
                z = self.render_zoom
                gsx, gsy = self._w2s(a.x, a.y)
                sh_off_x = alt * 13.0 * z
                sh_off_y = alt * 17.0 * z
                sh_rx = max(3, int(round(r * 1.45)))
                sh_ry = max(2, int(round(r * 0.72)))
                sh_surf = pygame.Surface((sh_rx * 2 + 2, sh_ry * 2 + 2), pygame.SRCALPHA)
                pygame.draw.ellipse(sh_surf, (16, 22, 16, int(min(70, round(68 * alt)))), (1, 1, sh_rx * 2, sh_ry * 2))
                self.screen.blit(sh_surf, (int(round(gsx + sh_off_x - sh_rx - 1)), int(round(gsy + sh_off_y - sh_ry - 1))))
            wing_c = self._shade(color, -18, alpha)
            body_c = self._shade(color, 6, alpha)
            tail_c = self._shade(color, -30, alpha)

            if a.species == 'sparrow':
                span, wing_root, wing_tip_back = r_air * 2.15, r_air * 0.45, -r_air * 0.55
            else:
                span, wing_root, wing_tip_back = r_air * 2.85, r_air * 0.55, -r_air * 0.75

            flap = math.sin(getattr(a, 'tick_count', 0) * 0.38 + getattr(a, 'tick_offset', 0)) * (r_air * 0.25)

            # Outstretched left & right wings
            for sign in (-1, 1):
                wing_pts = [
                    self._local_pt(cx, cy, fx, fy, px, py, wing_root, sign * r_air * 0.18),
                    self._local_pt(cx, cy, fx, fy, px, py, wing_root * 0.55 + flap * 0.4, sign * span),
                    self._local_pt(cx, cy, fx, fy, px, py, wing_tip_back + flap, sign * (span * 0.88)),
                    self._local_pt(cx, cy, fx, fy, px, py, -r_air * 0.35, sign * r_air * 0.22),
                ]
                pygame.draw.polygon(surf, wing_c, wing_pts)

            # Fanned tail
            tail_pts = [
                self._local_pt(cx, cy, fx, fy, px, py, -r_air * 0.55, 0),
                self._local_pt(cx, cy, fx, fy, px, py, -r_air * 1.50, -r_air * 0.52),
                self._local_pt(cx, cy, fx, fy, px, py, -r_air * 1.50, r_air * 0.52),
            ]
            pygame.draw.polygon(surf, tail_c, tail_pts)

            # Slender torso & head
            self._draw_oriented_oval(surf, body_c, cx, cy, fx, fy, px, py,
                                     r_air * 0.05, 0, r_air * 0.95 * (1.0 + (chonk - 1.0) * 0.16), r_air * 0.56 * chonk)
            head_c = (210, 140, 140, alpha) if a.species == 'vulture' else self._shade(color, 15, alpha)
            head_pt = self._local_pt(cx, cy, fx, fy, px, py, r_air * 0.82, 0)
            pygame.draw.circle(surf, head_c, head_pt, max(2, int(round(r_air * 0.36))))

            # Pointed beak
            beak_pts = [
                self._local_pt(cx, cy, fx, fy, px, py, r_air * 1.02, -r_air * 0.16),
                self._local_pt(cx, cy, fx, fy, px, py, r_air * 1.48, 0),
                self._local_pt(cx, cy, fx, fy, px, py, r_air * 1.02, r_air * 0.16),
            ]
            pygame.draw.polygon(surf, (220, 175, 65, alpha), beak_pts)
            sx, sy = self._w2s(a.x, a.y)
            self.screen.blit(surf, (int(round(sx - half)), int(round(sy - half))))
            return

        # Landed bird: teardrop/oval body, tail feathers, folded wing contours, head, and beak
        cx, cy = self._w2s(a.x, a.y)
        tail_pts = [
            self._local_pt(cx, cy, fx, fy, px, py, -r * 0.65, -r * 0.22),
            self._local_pt(cx, cy, fx, fy, px, py, -r * 1.55, -r * 0.36),
            self._local_pt(cx, cy, fx, fy, px, py, -r * 1.55, r * 0.36),
            self._local_pt(cx, cy, fx, fy, px, py, -r * 0.65, r * 0.22),
        ]
        pygame.draw.polygon(self.screen, self._shade(color, -32), tail_pts)

        # Main bird body
        self._draw_oriented_oval(self.screen, color, cx, cy, fx, fy, px, py,
                                 -r * 0.05, 0, r * 1.05 * (1.0 + (chonk - 1.0) * 0.15), r * 0.65 * chonk)

        # Folded wings tucked at sides
        wing_c = self._shade(color, -24)
        for sign in (-1, 1):
            self._draw_oriented_oval(self.screen, wing_c, cx, cy, fx, fy, px, py,
                                     -r * 0.18, sign * r * 0.42 * chonk, r * 0.68, r * 0.24)

        # Head + beak
        head_c = (210, 140, 140) if a.species == 'vulture' else self._shade(color, 16)
        head_pt = self._local_pt(cx, cy, fx, fy, px, py, r * 0.85, 0)
        pygame.draw.circle(self.screen, head_c, head_pt, max(2, int(round(r * 0.46))))
        beak_pts = [
            self._local_pt(cx, cy, fx, fy, px, py, r * 1.08, -r * 0.20),
            self._local_pt(cx, cy, fx, fy, px, py, r * 1.58, 0),
            self._local_pt(cx, cy, fx, fy, px, py, r * 1.08, r * 0.20),
        ]
        pygame.draw.polygon(self.screen, (220, 175, 65), beak_pts)
        if r >= 7.5:
            for sign in (-1, 1):
                eye_pt = self._local_pt(cx, cy, fx, fy, px, py, r * 0.96, sign * r * 0.24)
                pygame.draw.circle(self.screen, (20, 18, 16), eye_pt, max(1, int(round(r * 0.11))))

    def _draw_beaver(self, a, color, r):
        """Draw a beaver with a wide flat paddle tail, plump body, and round head."""
        heading = self._animal_heading(a)
        fx, fy = math.cos(heading), math.sin(heading)
        px, py = -fy, fx
        r = max(2.8, float(r))
        cx, cy = self._w2s(a.x, a.y)
        chonk = self._chonk_factor(a)

        # Wide flat dark paddle tail behind body
        self._draw_oriented_oval(self.screen, (48, 38, 34), cx, cy, fx, fy, px, py,
                                 -r * 1.45, 0, r * 0.72, r * 0.48)
        if r >= 9.0:
            t0 = self._local_pt(cx, cy, fx, fy, px, py, -r * 1.85, 0)
            t1 = self._local_pt(cx, cy, fx, fy, px, py, -r * 1.05, 0)
            pygame.draw.line(self.screen, (68, 54, 48), t0, t1, 1)

        # Plump body
        self._draw_oriented_oval(self.screen, color, cx, cy, fx, fy, px, py,
                                 -r * 0.05, 0, r * 1.12 * (1.0 + (chonk - 1.0) * 0.18), r * 0.88 * chonk)

        # Distinct head + small dark nose + tiny ears
        head_pt = self._local_pt(cx, cy, fx, fy, px, py, r * 0.90, 0)
        nose_pt = self._local_pt(cx, cy, fx, fy, px, py, r * 1.38, 0)
        pygame.draw.circle(self.screen, self._shade(color, 12), head_pt, max(2, int(round(r * 0.58))))
        pygame.draw.circle(self.screen, (35, 25, 22), nose_pt, max(1, int(round(r * 0.22))))
        for sign in (-1, 1):
            ear_pt = self._local_pt(cx, cy, fx, fy, px, py, r * 0.72, sign * r * 0.42)
            pygame.draw.circle(self.screen, self._shade(color, -25), ear_pt, max(1, int(round(r * 0.18))))
            if r >= 9.0:
                eye_pt = self._local_pt(cx, cy, fx, fy, px, py, r * 1.06, sign * r * 0.24)
                pygame.draw.circle(self.screen, (20, 16, 14), eye_pt, max(1, int(round(r * 0.12))))

    def _draw_squirrel(self, a, color, r):
        """Draw a squirrel with a large bushy tail, slender body, head, and small ears."""
        heading = self._animal_heading(a)
        fx, fy = math.cos(heading), math.sin(heading)
        px, py = -fy, fx
        r = max(2.2, float(r))
        cx, cy = self._w2s(a.x, a.y)
        chonk = self._chonk_factor(a)

        # Large fluffy bushy tail trailing behind (slightly curved)
        self._draw_oriented_oval(self.screen, self._shade(color, 18), cx, cy, fx, fy, px, py,
                                 -r * 1.40, r * 0.12, r * 0.85, r * 0.58)
        tail_tip = self._local_pt(cx, cy, fx, fy, px, py, -r * 1.95, r * 0.22)
        pygame.draw.circle(self.screen, self._shade(color, 28), tail_tip, max(1, int(round(r * 0.42))))

        # Body
        self._draw_oriented_oval(self.screen, color, cx, cy, fx, fy, px, py,
                                 0.0, 0, r * 0.98 * (1.0 + (chonk - 1.0) * 0.18), r * 0.70 * chonk)

        # Head + small rounded ears + nose
        head_pt = self._local_pt(cx, cy, fx, fy, px, py, r * 0.85, 0)
        pygame.draw.circle(self.screen, self._shade(color, 12), head_pt, max(2, int(round(r * 0.55))))
        for sign in (-1, 1):
            ear_pt = self._local_pt(cx, cy, fx, fy, px, py, r * 0.70, sign * r * 0.38)
            pygame.draw.circle(self.screen, self._shade(color, -20), ear_pt, max(1, int(round(r * 0.22))))
            if r >= 7.5:
                eye_pt = self._local_pt(cx, cy, fx, fy, px, py, r * 1.02, sign * r * 0.24)
                pygame.draw.circle(self.screen, (20, 16, 14), eye_pt, max(1, int(round(r * 0.12))))
        nose_pt = self._local_pt(cx, cy, fx, fy, px, py, r * 1.32, 0)
        pygame.draw.circle(self.screen, (40, 28, 22), nose_pt, max(1, int(round(r * 0.16))))

    def _draw_river(self):
        """Draw river with shoreline banks, multi-dam lakes/rapids, depth shading, current, and localized winter ice."""
        dams = [d for d in getattr(self.world, 'beaver_dams', ()) if not getattr(d, 'dead', False)]
        cam_x = self.camera_x
        cam_y = self.camera_y
        z = self.render_zoom
        vw_w, vh_w = self._active_view_size()
        max_half_h = getattr(
            self.world.river,
            'max_half_height',
            max(self.world.river.h * 0.5, config.RIVER_UPSTREAM_HEIGHT * 0.65),
        )
        y_min = float(self.world.river.center_y) - max_half_h - 25.0
        y_max = float(self.world.river.center_y) + max_half_h + 25.0
        if y_max < cam_y or y_min > cam_y + vh_w:
            return

        winter = (self.world.season == "winter")
        bank_color = (218, 228, 236) if winter else (156, 134, 96)
        shallow_color = (78, 138, 232)
        mid_color = config.C_RIVER
        deep_color = (44, 78, 186)
        ripple_color = (140, 192, 248)
        view_left = cam_x - 30.0
        view_right = cam_x + vw_w + 30.0
        sample_step = 20 if z > 1.05 else 36

        def _wave(x):
            return math.sin(x * 0.028) * 3.5 + math.sin(x * 0.071) * 1.5

        def _build_poly_sampled(x0, x1, pad):
            cx0 = max(float(x0), view_left)
            cx1 = min(float(x1), view_right)
            if cx1 <= cx0:
                return None
            ix0 = int(math.floor(cx0))
            ix1 = int(math.ceil(cx1))
            if ix1 <= ix0:
                return None
            xs = list(range(ix0, ix1, sample_step))
            if not xs or xs[-1] != ix1:
                xs.append(ix1)
            if len(xs) < 2:
                return None
            top_pts = []
            bot_pts = []
            bounds_fn = self.world.river.bounds_at
            for x in xs:
                ty, by = bounds_fn(x)
                t = ty - pad
                b = by + pad
                if b <= t + 2:
                    mid = (ty + by) * 0.5
                    t, b = mid - 1, mid + 1
                wv = _wave(x)
                sx_s = int(round((x - cam_x) * z))
                top_pts.append((sx_s, int(round((t + wv - cam_y) * z))))
                bot_pts.append((sx_s, int(round((b + wv - cam_y) * z))))
            bot_pts.reverse()
            pts = top_pts + bot_pts
            return pts if len(pts) >= 3 else None

        def _draw_ripples_sampled(x0, x1):
            cx0 = max(float(x0), view_left)
            cx1 = min(float(x1), view_right)
            if cx1 <= cx0 + 20:
                return
            flow = (self.world.season_tick * 0.65) % 90.0
            ripple_w = max(1, int(round(z * 0.9)))
            bounds_fn = self.world.river.bounds_at
            for row in range(3):
                frac = (row + 1) / 4.0
                phase = (row * 37 + flow) % 90.0
                first_k = int((cx0 - phase) // 90.0)
                start_x = first_k * 90 + int(phase)
                if start_x < cx0:
                    start_x += 90
                for sx in range(start_x, int(cx1) - 18, 90):
                    if any(abs(sx - d.x) < 18.0 for d in dams):
                        continue
                    ty, by = bounds_fn(sx)
                    span_h = by - ty
                    if span_h < 18 or (row == 2 and span_h < 75):
                        continue
                    ry = ty + span_h * frac
                    y_wave = ry + _wave(sx) * 0.6
                    pygame.draw.line(
                        self.screen,
                        ripple_color,
                        (int(round((sx - cam_x) * z)), int(round((y_wave - cam_y) * z))),
                        (int(round((min(cx1 - 4.0, sx + 20.0) - cam_x) * z)), int(round((y_wave - cam_y) * z))),
                        ripple_w,
                    )

        lut_ver = getattr(self.world.river, '_lut_version', 0)
        poly_key = (
            winter,
            int(round(cam_x)),
            int(round(cam_y)),
            round(z, 2),
            lut_ver,
            round(getattr(self.world, 'river_swell', 0.0), 2),
        )
        if poly_key != self._river_poly_cache_key or self._river_poly_cache is None:
            polys = []
            for color, pad in ((bank_color, 5), (shallow_color, 0), (mid_color, -4), (deep_color, -13)):
                pts = _build_poly_sampled(0, config.SCREEN_WIDTH, pad)
                if pts:
                    polys.append((color, pts))
            self._river_poly_cache_key = poly_key
            self._river_poly_cache = polys
        for color, pts in self._river_poly_cache:
            if len(pts) >= 3:
                pygame.draw.polygon(self.screen, color, pts)

        # Swaying underwater seagrass beds
        sway_t = self.world.total_tick * 0.06
        blade_w = max(1, int(round(1.6 * z)))
        col_sg = (46, 152, 86) if not winter else (38, 118, 72)
        draw_line = pygame.draw.line
        screen = self.screen
        sin_fn = math.sin
        w2si = self._w2si
        is_vis = self._is_visible
        for sg in getattr(self.world, 'seagrass_patches', ()):
            if sg.dead or sg.food_count <= 0 or not is_vis(sg.x, sg.y, margin=30):
                continue
            sg_sx, sg_sy = w2si(sg.x, sg.y)
            shown = max(2, int(round(len(sg.blades) * (sg.food_count / max(1, sg.max_food)))))
            for ox, oy, bh, ph in sg.blades[:shown]:
                bx_s = sg_sx + int(ox * z)
                by_s = sg_sy + int(oy * z)
                tip_x = bx_s + int(sin_fn(sway_t + ph) * 3.2 * z)
                tip_y = by_s - int(bh * z)
                draw_line(screen, col_sg, (bx_s, by_s), (tip_x, tip_y), blade_w)

        # Small calm clear lake pool AFTER (upstream left of) each active beaver dam (alpha-feathered & cached)
        l_up = float(getattr(config, 'BEAVER_DAM_UPSTREAM_LAKE_LEN', 265.0))
        left_pond_x = float(getattr(self.world.river, 'left_pond_end_x', 20.0)) if getattr(self.world.river, 'has_end_lakes', False) else 20.0
        glint_color = (132, 198, 246) if not winter else (154, 206, 242)
        if poly_key != self._river_clear_lake_cache_key or self._river_clear_lake_cache is None:
            lake_surfs = []
            layers = (
                (0.96, 13.0, (56, 114, 206, 64) if not winter else (66, 116, 194, 58)),
                (0.76, 18.0, (64, 134, 216, 86) if not winter else (74, 130, 202, 76)),
                (0.52, 24.0, (82, 158, 228, 72) if not winter else (92, 150, 214, 62)),
            )
            bounds_fn = self.world.river.bounds_at
            has_disp = pygame.display.get_surface() is not None
            for d in dams:
                if d.effective_strength() <= 0.25:
                    continue
                lx0 = max(left_pond_x + 6.0, d.x - l_up)
                lx1 = d.x - 4.0
                cx0 = max(lx0, view_left)
                cx1 = min(lx1, view_right)
                if cx1 <= cx0 + 14.0:
                    continue
                ix0 = int(math.floor(cx0))
                ix1 = int(math.ceil(cx1))
                xs = list(range(ix0, ix1, sample_step))
                if not xs or xs[-1] != ix1:
                    xs.append(ix1)
                if len(xs) < 2:
                    continue
                span_w = max(1.0, lx1 - lx0)
                min_sx = int(round((xs[0] - cam_x) * z)) - 2
                max_sx = int(round((xs[-1] - cam_x) * z)) + 2
                bounds_xy = [(x, bounds_fn(x), _wave(x)) for x in xs]
                min_sy = min(int(round((ty + wv - cam_y) * z)) for _, (ty, _), wv in bounds_xy) - 2
                max_sy = max(int(round((by + wv - cam_y) * z)) for _, (_, by), wv in bounds_xy) + 2
                sw_l = max(4, max_sx - min_sx)
                sh_l = max(4, max_sy - min_sy)
                l_surf = pygame.Surface((sw_l, sh_l), pygame.SRCALPHA)
                for width_scale, inset_pad, col_rgba in layers:
                    top_p = []
                    bot_p = []
                    for x, (ty, by), wv in bounds_xy:
                        u = max(0.0, min(1.0, (x - lx0) / span_w))
                        # Soft taper to zero at upstream merge (u=0) and gentle rounded curve just before dam wall (u=1)
                        env = (math.sin(math.pi * min(1.0, u * 0.92)) ** 0.65)
                        half_span = max(2.0, (by - ty) * 0.5 - inset_pad) * width_scale * env
                        mid_y = (ty + by) * 0.5 + wv
                        sx_l = int(round((x - cam_x) * z)) - min_sx
                        top_p.append((sx_l, int(round((mid_y - half_span - cam_y) * z)) - min_sy))
                        bot_p.append((sx_l, int(round((mid_y + half_span - cam_y) * z)) - min_sy))
                    poly_l = top_p + list(reversed(bot_p))
                    if len(poly_l) >= 3:
                        pygame.draw.polygon(l_surf, col_rgba, poly_l)
                if has_disp:
                    l_surf = l_surf.convert_alpha()
                lake_surfs.append((min_sx, min_sy, l_surf))
            self._river_clear_lake_cache = lake_surfs
            self._river_clear_lake_cache_key = poly_key
        for bx_l, by_l, l_surf in self._river_clear_lake_cache:
            self.screen.blit(l_surf, (bx_l, by_l))
        for d in dams:
            if d.effective_strength() > 0.25:
                lx0 = max(left_pond_x + 28.0, d.x - l_up + 24.0)
                lx1 = d.x - 16.0
                gx0 = max(lx0, view_left)
                gx1 = min(lx1, view_right)
                if gx1 > gx0 + 18.0:
                    gw = max(1, int(round(1.0 * z)))
                    sx = int(gx0 + ((self.world.season_tick * 0.22) % 68.0))
                    while sx < gx1 - 14.0:
                        ty, by = self.world.river.bounds_at(sx)
                        gy = ty + (by - ty) * (0.40 if (sx // 68) % 2 == 0 else 0.60)
                        pygame.draw.line(self.screen, glint_color, self._w2si(sx, gy), self._w2si(sx + 9.0, gy), gw)
                        sx += 68

        # Rapid whitewater streaks strictly BEFORE (downstream right of) beaver dams + RiverRocks
        if dams or getattr(self.world.river, 'river_rocks', None):
            right_lim = (self.world.river.right_lake_start_x - 20.0) if getattr(self.world.river, 'has_end_lakes', False) else (config.SCREEN_WIDTH - 20.0)
            rapid_spans = []
            for d in dams:
                if d.effective_strength() > 0.25:
                    rx0 = d.x + 8.0
                    rx1 = min(right_lim, d.x + config.BEAVER_DAM_DOWNSTREAM_RAPID_LEN)
                    for od in dams:
                        if od is not d and od.effective_strength() > 0.25 and od.x > d.x:
                            rx1 = min(rx1, od.x - l_up - 4.0)
                    if rx1 > rx0 + 12.0:
                        rapid_spans.append((rx0, rx1))
            foam_w = max(1, int(round(1.3 * z)))
            flow_r = (self.world.season_tick * 1.45) % 44.0
            for rx0, rx1 in rapid_spans:
                cx0 = max(float(rx0), view_left)
                cx1 = min(float(rx1), view_right)
                if cx1 <= cx0 + 12.0:
                    continue
                for row in range(3):
                    frac = (row + 1) / 4.0
                    sx = int(cx0 + ((row * 19 + flow_r) % 44.0))
                    while sx < cx1 - 12.0:
                        ty, by = self.world.river.bounds_at(sx)
                        ry = ty + (by - ty) * frac + math.sin(sx * 0.12 + row) * 2.5
                        p_a = self._w2si(sx, ry)
                        p_b = self._w2si(min(cx1 - 4.0, sx + 14.0), ry)
                        pygame.draw.line(self.screen, (214, 236, 255), p_a, p_b, foam_w)
                        sx += 44
            for rk in getattr(self.world.river, 'river_rocks', ()):
                if not self._is_visible(rk.x, rk.y, margin=30):
                    continue
                rx_s, ry_s = self._w2si(rk.x, rk.y)
                rr_s = max(4, int(round(rk.radius * z)))
                # Subtle calm eddy pocket on downstream (right) side
                pygame.draw.ellipse(
                    self.screen,
                    (46, 88, 178),
                    pygame.Rect(rx_s, ry_s - rr_s, max(6, int(round(rr_s * 1.65))), max(4, int(round(rr_s * 1.5)))),
                )
                pygame.draw.circle(self.screen, (94, 98, 104), (rx_s, ry_s), rr_s)
                pygame.draw.circle(self.screen, (134, 138, 144), (rx_s - max(1, rr_s // 4), ry_s - max(1, rr_s // 4)), max(2, int(round(rr_s * 0.65))))
                # Upstream whitewater crest on left edge of rock
                pygame.draw.arc(
                    self.screen,
                    (222, 240, 255),
                    pygame.Rect(rx_s - rr_s - 2, ry_s - rr_s, rr_s * 2, rr_s * 2),
                    2.2,
                    4.1,
                    max(1, int(round(1.5 * z))),
                )

        _draw_ripples_sampled(0, config.SCREEN_WIDTH)

        for dam in dams:
            if self._is_visible(dam.x, dam.y, margin=140):
                up_top, up_bot = self.world.river.bounds_at(max(0.0, dam.x - 24.0))
                down_top, down_bot = self.world.river.bounds_at(min(float(config.SCREEN_WIDTH), dam.x + 24.0))
                self._draw_beaver_dam(dam, up_top, up_bot, down_top, down_bot)

        # In Winter, render localized river ice zones while keeping dam areas & open stretches flowing!
        if winter:
            lw_ice = max(1, int(round(z)))
            lw_shelf = max(2, int(round(2.4 * z)))
            if poly_key != self._river_ice_cache_key or self._river_ice_cache is None:
                raw_ice = sorted(getattr(self.world.river, 'ice_zones', ()))
                frozen_spans = []
                for iz0, iz1 in raw_ice:
                    pieces = [(float(iz0), float(iz1))]
                    for dam in dams:
                        cut0, cut1 = dam.x - 42.0, dam.x + 42.0
                        next_pieces = []
                        for a0, a1 in pieces:
                            if a1 <= cut0 or a0 >= cut1:
                                next_pieces.append((a0, a1))
                            else:
                                if a0 < cut0 - 8.0:
                                    next_pieces.append((a0, cut0))
                                if a1 > cut1 + 8.0:
                                    next_pieces.append((cut1, a1))
                        pieces = next_pieces
                    for a0, a1 in pieces:
                        if a1 - a0 > 12.0:
                            frozen_spans.append((a0, a1))
                glint_step = 96
                cached_spans = []
                for sx0, sx1 in frozen_spans:
                    if sx1 < view_left or sx0 > view_right:
                        continue
                    ice_pts = _build_poly_sampled(sx0, sx1, -1)
                    sheen_pts = _build_poly_sampled(sx0 + 3.0, sx1 - 3.0, -6) if ice_pts else None
                    core_pts = _build_poly_sampled(sx0 + 6.0, sx1 - 6.0, -13) if ice_pts else None
                    glints_hi = []
                    glints_lo = []
                    vis0 = max(sx0 + 18.0, view_left)
                    vis1 = min(sx1 - 18.0, view_right)
                    if vis1 > vis0 + 16.0:
                        gx_start = int(vis0 // glint_step) * glint_step + 24
                        for gx in range(gx_start, int(vis1), glint_step):
                            ty, by = self.world.river.bounds_at(gx)
                            span_h = max(14.0, by - ty)
                            gy_mid = (ty + by) * 0.5 + _wave(gx) * 0.45
                            g_off = ((gx // glint_step) % 3 - 1) * (span_h * 0.18)
                            glints_hi.append((self._w2si(gx - 14.0, gy_mid + g_off - span_h * 0.14), self._w2si(gx + 14.0, gy_mid + g_off + span_h * 0.14)))
                            glints_lo.append((self._w2si(gx - 6.0, gy_mid - g_off * 0.5 + 8.0), self._w2si(gx + 10.0, gy_mid - g_off * 0.5 - 6.0)))
                    cached_spans.append((sx0, sx1, ice_pts, sheen_pts, core_pts, glints_hi, glints_lo))
                self._river_ice_cache = cached_spans
                self._river_ice_cache_key = poly_key

            for sx0, sx1, ice_pts, sheen_pts, core_pts, glints_hi, glints_lo in self._river_ice_cache:
                if ice_pts and len(ice_pts) >= 3:
                    pygame.draw.polygon(self.screen, (194, 226, 242), ice_pts)
                    if sheen_pts and len(sheen_pts) >= 3:
                        pygame.draw.polygon(self.screen, (216, 238, 250), sheen_pts)
                    if core_pts and len(core_pts) >= 3:
                        pygame.draw.polygon(self.screen, (232, 246, 254), core_pts)
                    n_half = len(ice_pts) // 2
                    if n_half >= 2:
                        pygame.draw.lines(self.screen, (240, 248, 254), False, ice_pts[:n_half], lw_shelf)
                        pygame.draw.lines(self.screen, (234, 244, 252), False, ice_pts[n_half:], lw_shelf)
                for p_a, p_b in glints_hi:
                    pygame.draw.line(self.screen, (242, 250, 255), p_a, p_b, lw_ice)
                for p_c, p_d in glints_lo:
                    pygame.draw.line(self.screen, (158, 200, 224), p_c, p_d, lw_ice)

                # Smooth feathered jagged ice shelves transitioning into open river water
                for edge_x, dir_sign in ((sx0, -1), (sx1, 1)):
                    if edge_x <= 4.0 or edge_x >= config.SCREEN_WIDTH - 4.0:
                        continue
                    if edge_x + 42.0 < view_left or edge_x - 42.0 > view_right:
                        continue
                    ty_e, by_e = self.world.river.bounds_at(edge_x)
                    h_e = max(14.0, by_e - ty_e)
                    h_px = max(12, int(round(h_e * z)))
                    w_px = max(18, int(round(36.0 * z)))
                    cache_k = (round(z, 2), h_px, dir_sign)
                    edge_surf = self._ice_edge_cache.get(cache_k)
                    if edge_surf is None:
                        if len(self._ice_edge_cache) > 24:
                            self._ice_edge_cache.clear()
                        edge_surf = pygame.Surface((w_px, h_px), pygame.SRCALPHA)
                        n_teeth = 7
                        for layer, (reach_f, col_rgba) in enumerate((
                            (0.95, (186, 222, 240, 118)),
                            (0.68, (206, 234, 248, 172)),
                            (0.42, (226, 244, 253, 224)),
                        )):
                            poly = []
                            x_base = 0 if dir_sign > 0 else w_px
                            poly.append((x_base, 0))
                            for ti in range(n_teeth + 1):
                                frac_y = ti / n_teeth
                                py_e = int(round(frac_y * h_px))
                                bank_taper = 1.15 if (ti <= 1 or ti >= n_teeth - 1) else (0.58 + 0.35 * ((ti + layer) % 2))
                                dx_e = int(round(w_px * reach_f * bank_taper))
                                px_e = x_base + dir_sign * dx_e
                                poly.append((max(0, min(w_px, px_e)), py_e))
                            poly.append((x_base, h_px))
                            if len(poly) >= 3:
                                pygame.draw.polygon(edge_surf, col_rgba, poly)
                        for ci in range(4):
                            cy_c = int(round(h_px * (0.18 + ci * 0.21)))
                            cx_c = int(round((w_px * (0.62 + (ci % 2) * 0.22)) if dir_sign > 0 else (w_px * (0.38 - (ci % 2) * 0.22))))
                            cr_w = max(4, int(round((7 - (ci % 2) * 2) * z)))
                            cr_h = max(3, int(round((5 - (ci % 2)) * z)))
                            pygame.draw.ellipse(edge_surf, (214, 238, 250, 195), (cx_c - cr_w // 2, cy_c - cr_h // 2, cr_w, cr_h))
                        if pygame.display.get_surface() is not None:
                            edge_surf = edge_surf.convert_alpha()
                        self._ice_edge_cache[cache_k] = edge_surf

                    bx_s, by_s = self._w2si(edge_x, ty_e + _wave(edge_x) * 0.65)
                    blit_x = bx_s if dir_sign > 0 else (bx_s - w_px)
                    self.screen.blit(edge_surf, (blit_x, by_s))

    def _draw_packed_snow_trails(self):
        """Draw continuous connected walking trails across winter snow (viewport-culled)."""
        if getattr(self.world, 'snow_depth', 0.0) < 0.12:
            return
        z = self.render_zoom
        now = getattr(self.world, 'total_tick', 0)
        decay_span = max(1, config.PACKED_TRAIL_DECAY_TICKS)
        vw_w, vh_w = self._active_view_size()
        view_l = self.camera_x - 70.0
        view_r = self.camera_x + vw_w + 70.0
        view_t = self.camera_y - 70.0
        view_b = self.camera_y + vh_w + 70.0

        # 1. Connect adjacent packed cells softly
        segs = getattr(self.world, 'snow_trail_segments', None)
        overrides = getattr(self.world, 'snow_cell_overrides', None)
        cell = config.SNOW_GRID_CELL_SIZE
        cam_x = self.camera_x
        cam_y = self.camera_y
        inv_decay = 1.0 / decay_span
        if overrides and not segs:
            c0 = max(0, int(cam_x // cell))
            c1 = int((cam_x + vw_w) // cell) + 1
            r0 = max(0, int(cam_y // cell))
            r1 = int((cam_y + vh_w) // cell) + 1
            active_cells = {}
            if len(overrides) < (c1 - c0 + 1) * (r1 - r0 + 1):
                for (cx, cy), entry in overrides.items():
                    if c0 <= cx <= c1 and r0 <= cy <= r1:
                        age = max(0, now - entry[1])
                        if age < decay_span and entry[0] * (1.0 - age * inv_decay) >= 0.08:
                            active_cells[(cx, cy)] = (
                                int(((cx + 0.5) * cell - cam_x) * z),
                                int(((cy + 0.5) * cell - cam_y) * z),
                            )
            else:
                for cy in range(r0, r1 + 1):
                    for cx in range(c0, c1 + 1):
                        entry = overrides.get((cx, cy))
                        if entry is None:
                            continue
                        age = max(0, now - entry[1])
                        if age >= decay_span or entry[0] * (1.0 - age * inv_decay) < 0.08:
                            continue
                        active_cells[(cx, cy)] = (
                            int(((cx + 0.5) * cell - cam_x) * z),
                            int(((cy + 0.5) * cell - cam_y) * z),
                        )
            bridge_w = max(5, int(11.0 * z))
            for (cx, cy), p0 in active_cells.items():
                drawn_link = False
                for nkey in ((cx + 1, cy), (cx, cy + 1)):
                    p1 = active_cells.get(nkey)
                    if p1 is not None:
                        pygame.draw.line(self.screen, (214, 224, 234), p0, p1, bridge_w)
                        drawn_link = True
                if not drawn_link:
                    rw = max(5, int(14.0 * z))
                    rh = max(4, int(10.0 * z))
                    pygame.draw.ellipse(self.screen, (218, 228, 238), (p0[0] - rw // 2, p0[1] - rh // 2, rw, rh))

        # 2. Connected continuous path segments emitted by walking animals
        if not segs:
            return
        draw_line = pygame.draw.line
        screen = self.screen
        for x0, y0, x1, y1, created_tick, width in segs:
            age = now - created_tick
            if age >= decay_span:
                continue
            if age < 0:
                age = 0
            if (x0 < view_l and x1 < view_l) or (x0 > view_r and x1 > view_r) or (y0 < view_t and y1 < view_t) or (y0 > view_b and y1 > view_b):
                continue
            age_frac = 1.0 - (age * inv_decay)
            p0 = (int((x0 - cam_x) * z), int((y0 - cam_y) * z))
            p1 = (int((x1 - cam_x) * z), int((y1 - cam_y) * z))
            w_out = max(4, int(width * z * (0.65 + 0.35 * age_frac)))
            fade = 1.0 - age_frac
            c_out = (int(206 + 26 * fade), int(218 + 20 * fade), int(230 + 14 * fade))
            draw_line(screen, c_out, p0, p1, w_out)

    def _draw_boulders(self):
        """Render viewport-culled boulder / sunning rock landmarks & pebble hints for beavers."""
        boulders = getattr(self.world, 'boulders', None)
        if not boulders:
            return
        z = self.render_zoom
        winter = (self.world.season == "winter")
        p_beaver = (self.is_player_view() and self.player_animal is not None and not self.player_animal.dead and self.player_animal.species == 'beaver')
        for b in boulders:
            if not self._is_visible(b.x, b.y, margin=36):
                continue
            sx, sy = self._w2si(b.x, b.y)
            pts = [(sx + int(round(ox * z)), sy + int(round(oy * z))) for ox, oy in b.polygon_offsets]
            if len(pts) >= 3:
                pygame.draw.polygon(self.screen, (112, 114, 118), pts)
                pygame.draw.polygon(self.screen, (152, 154, 158), pts, max(1, int(round(z))))
            if winter and self.world.snow_depth >= 0.15:
                pygame.draw.ellipse(self.screen, (238, 246, 252), (sx - int(round(b.radius * 0.45 * z)), sy - int(round(b.radius * 0.55 * z)), max(4, int(round(b.radius * 0.85 * z))), max(3, int(round(b.radius * 0.4 * z)))))
            if p_beaver and getattr(b, 'pebbles', 0) > 0:
                if math.hypot(b.x - self.player_animal.x, b.y - self.player_animal.y) <= b.radius + self.player_animal.radius + 45.0:
                    lbl = self.small_font.render(f"Pebbles ({b.pebbles}) [Q]", True, (226, 232, 238))
                    self.screen.blit(lbl, lbl.get_rect(center=(sx, sy + int(round((b.radius + 10) * z)))))

    def _draw_territory_marks(self):
        """Render faint group territory polygon for player plus species-distinct landmark markers."""
        z = self.render_zoom
        now = getattr(self.world, 'total_tick', 0)
        player_view = self.is_player_view()
        p = self.player_animal if player_view else None
        if p is not None and not getattr(p, 'dead', True) and hasattr(self.world, 'get_group_territory_polygon'):
            cache_k = (id(p), now // 30)
            if getattr(self, '_terr_poly_key', None) != cache_k:
                self._terr_poly_key = cache_k
                self._terr_poly_pts = self.world.get_group_territory_polygon(p)
            poly = getattr(self, '_terr_poly_pts', None)
            if poly and len(poly) >= 3:
                vw, vh = self.screen.get_size()
                s_pts = [self._w2si(wx, wy) for wx, wy in poly]
                xs = [pt[0] for pt in s_pts]
                ys = [pt[1] for pt in s_pts]
                min_x = max(0, min(xs) - 3)
                max_x = min(vw, max(xs) + 3)
                min_y = max(0, min(ys) - 3)
                max_y = min(vh, max(ys) + 3)
                bw = max_x - min_x
                bh = max_y - min_y
                if bw > 4 and bh > 4:
                    if not hasattr(self, '_terr_poly_surf') or self._terr_poly_surf.get_size() != (vw, vh):
                        self._terr_poly_surf = pygame.Surface((vw, vh), pygame.SRCALPHA)
                    prev_clip = getattr(self, '_terr_prev_rect', None)
                    if prev_clip is not None:
                        self._terr_poly_surf.fill((0, 0, 0, 0), prev_clip)
                    cur_rect = pygame.Rect(min_x, min_y, bw, bh)
                    self._terr_poly_surf.fill((0, 0, 0, 0), cur_rect)
                    pygame.draw.polygon(self._terr_poly_surf, (132, 224, 152, 24), s_pts)
                    pygame.draw.polygon(self._terr_poly_surf, (152, 236, 168, 72), s_pts, max(1, int(round(1.6 * z))))
                    self._terr_prev_rect = cur_rect
                    self.screen.blit(self._terr_poly_surf, cur_rect.topleft, cur_rect)

        marks = getattr(self.world, 'territory_marks', None)
        if not marks:
            return
        p_owner = self.world.territory_owner_id(p) if p is not None else None
        p1 = max(1, int(round(z)))
        p2 = max(2, int(round(2.0 * z)))
        p3 = max(2, int(round(3.0 * z)))
        p4 = max(3, int(round(4.0 * z)))
        p5 = max(3, int(round(5.0 * z)))

        for m in marks:
            if not m.is_active(now):
                continue
            if not self._is_visible(m.x, m.y, margin=int(m.radius) + 20):
                continue
            sx, sy = self._w2si(m.x, m.y)
            sp = m.species
            is_own = (p_owner is not None and m.owner_id == p_owner)
            is_same_sp = (p is not None and sp == p.species)

            # Circle territory markers ONLY in Observer view or when playing that same species
            if (not player_view) or is_same_sp:
                col = (108, 214, 132) if is_own else ((236, 128, 92) if is_same_sp else (182, 186, 148))
                ring_r = max(6, int(round(16 * z)))
                pygame.draw.circle(self.screen, col, (sx, sy), ring_r, max(1, int(round(1.2 * z))))

            # Offset icon slightly onto trunk/rock face so tree/rock markers read clearly
            iy = sy - p4 if m.landmark_type in ('tree', 'nest_tree') else (sy - p2 if m.landmark_type == 'boulder' else sy)

            if sp == 'rabbit':
                # Dark pellet cluster + pale fur rub
                pygame.draw.circle(self.screen, (72, 46, 26), (sx - p2, iy + p1), max(2, int(round(1.8 * z))))
                pygame.draw.circle(self.screen, (62, 38, 20), (sx + p2, iy - p1), max(2, int(round(1.7 * z))))
                pygame.draw.circle(self.screen, (84, 54, 32), (sx + p1, iy + p3), max(2, int(round(1.6 * z))))
                pygame.draw.circle(self.screen, (232, 224, 212), (sx - p3, iy - p2), max(1, int(round(1.3 * z))))
            elif sp == 'bear':
                # Bold 3 parallel claw gouges
                for g in (-p3, 0, p3):
                    pygame.draw.line(self.screen, (48, 28, 14), (sx - p4 + g, iy - p4), (sx + p3 + g, iy + p4), max(2, int(round(2.1 * z))))
                    pygame.draw.line(self.screen, (186, 148, 102), (sx - p3 + g, iy - p3), (sx + p2 + g, iy + p3), max(1, int(round(0.9 * z))))
            elif sp == 'deer':
                # Stripped pale wood rub + vertical antler tine scratch
                pygame.draw.ellipse(self.screen, (214, 186, 134), (sx - p4, iy - p5, p4 * 2, p5 * 2))
                pygame.draw.line(self.screen, (118, 82, 42), (sx - p1, iy - p4), (sx + p1, iy + p4), max(1, int(round(1.3 * z))))
                pygame.draw.line(self.screen, (118, 82, 42), (sx + p2, iy - p2), (sx - p1, iy + p1), p1)
            elif sp == 'wolf':
                # Twin paw-scrape trenches + silver-grey fur tuft
                pygame.draw.line(self.screen, (64, 46, 30), (sx - p5, iy + p1), (sx - p1, iy + p4), p2)
                pygame.draw.line(self.screen, (64, 46, 30), (sx + p1, iy + p1), (sx + p5, iy + p4), p2)
                pygame.draw.circle(self.screen, (206, 212, 220), (sx, iy - p2), p3)
                pygame.draw.line(self.screen, (140, 148, 158), (sx - p2, iy - p3), (sx + p2, iy - p1), p1)
            elif sp == 'fox':
                # Sandy russet scrape + orange-and-white fur tuft
                pygame.draw.ellipse(self.screen, (166, 98, 46), (sx - p5, iy, p5 * 2, p4 + p1))
                pygame.draw.circle(self.screen, (226, 114, 34), (sx - p1, iy - p2), p3)
                pygame.draw.circle(self.screen, (246, 240, 232), (sx + p2, iy - p2), max(1, p2))
            elif sp == 'beaver':
                # Compact mud mound topped with two crossed pale chewed twigs
                pygame.draw.ellipse(self.screen, (96, 62, 34), (sx - p5, iy - p2, p5 * 2, p4 + p2))
                pygame.draw.line(self.screen, (214, 182, 126), (sx - p5, iy - p3), (sx + p5, iy + p2), p2)
                pygame.draw.line(self.screen, (198, 162, 108), (sx + p5, iy - p3), (sx - p5, iy + p2), p2)
            elif sp == 'squirrel':
                # Gnawed bark mark + bright golden cached nut
                pygame.draw.circle(self.screen, (124, 78, 38), (sx - p2, iy + p1), p3)
                pygame.draw.circle(self.screen, (228, 178, 56), (sx + p2, iy - p1), max(2, p3))
                pygame.draw.arc(self.screen, (92, 54, 24), pygame.Rect(sx - p1, iy - p4, p5, p3), 0.2, 2.9, p1)
            elif sp == 'hawk':
                # Chalk-whitewash streak + rufous feather quill
                pygame.draw.line(self.screen, (244, 246, 248), (sx - p2, iy - p4), (sx, iy + p4), p2)
                pygame.draw.line(self.screen, (182, 66, 44), (sx + p1, iy - p4), (sx + p4, iy + p2), p2)
                pygame.draw.circle(self.screen, (248, 240, 224), (sx + p1, iy - p4), max(1, int(round(1.3 * z))))
            elif sp == 'snake':
                # Pale coiled shed-skin ribbon
                pts = [(sx - p5, iy + p2), (sx - p2, iy - p3), (sx + p1, iy + p2), (sx + p5, iy - p2)]
                pygame.draw.lines(self.screen, (206, 218, 194), False, pts, p2)
                pygame.draw.lines(self.screen, (132, 148, 122), False, pts, p1)
            else:
                pygame.draw.circle(self.screen, (132, 92, 54), (sx, iy), p3)

    def _get_cached_grass_surface(self, gp, season, z, ratio, is_flat, fdx, fdy):
        """Return a cached SRCALPHA grass tuft surface with lush seasonal stalks and zero opaque background."""
        if self._grass_cache_season != season or len(self._grass_cache) > 160:
            self._grass_cache.clear()
            self._grass_cache_season = season
        r_bucket = max(14, int(round(gp.radius / 3.0) * 3))
        z_bucket = round(z, 1)
        ratio_bucket = int(round(ratio * 4.0))
        var_idx = getattr(gp, 'visual_seed', 0) % 4
        if is_flat:
            ang_bucket = int(round((math.atan2(fdy, fdx) % math.tau) / (math.tau / 8.0))) % 8
        else:
            ang_bucket = -1
        key = (season, r_bucket, z_bucket, ratio_bucket, ang_bucket, var_idx)
        cached = self._grass_cache.get(key)
        if cached is not None:
            return cached

        r = float(r_bucket) * z_bucket
        half = max(18, int(math.ceil(r * 1.45)) + 6)
        side = half * 2
        surf = pygame.Surface((side, side), pygame.SRCALPHA)
        cx, cy = half, half
        rng = random.Random(7919 + var_idx * 97 + r_bucket * 13)

        if season == "fall":
            pal = ((138, 108, 34), (178, 136, 44), (214, 168, 56))
            tip_seed_col = (232, 198, 96)
        elif season == "winter":
            pal = ((134, 138, 118), (168, 170, 148), (218, 224, 228))
            tip_seed_col = (236, 242, 246)
        elif season == "spring":
            pal = ((44, 118, 38), (74, 152, 48), (124, 184, 72))
            tip_seed_col = (196, 206, 98)
        else:
            pal = ((62, 134, 42), (104, 164, 52), (166, 186, 68))
            tip_seed_col = (214, 196, 92)

        count = max(14, int(round((22 if r_bucket >= 22 else 18) * (0.35 + 0.65 * (ratio_bucket / 4.0)))))
        height_scale = (0.48 + 0.52 * (ratio_bucket / 4.0)) * z_bucket
        stalk_w = max(1, int(round(1.9 * z_bucket)))
        tip_w = max(1, int(round(1.1 * z_bucket)))
        min_bh = max(3, int(round(3.5 * z_bucket)))
        f_ang = ang_bucket * (math.tau / 8.0) if ang_bucket >= 0 else 0.0
        cos_f, sin_f = math.cos(f_ang), math.sin(f_ang)
        perp_x, perp_y = -sin_f, cos_f

        blades = []
        for idx in range(count):
            ang_b = idx * (math.tau / count) + rng.uniform(-0.28, 0.28)
            dist_b = r * rng.uniform(0.10, 0.90)
            ox_b = math.cos(ang_b) * dist_b
            oy_b = math.sin(ang_b) * dist_b * 0.80
            bx = cx + int(round(ox_b))
            by = cy + int(round(oy_b))
            bh = rng.randint(9, 17)
            lean = rng.randint(-5, 5)
            blades.append((by, bx, bh, lean, idx, ox_b, oy_b))
        blades.sort()  # back-to-front depth layering

        for by, bx, bh, lean, idx, ox_b, oy_b in blades:
            if is_flat:
                # Part grass blades outward left & right from the walked-through path centerline
                lat = ox_b * perp_x + oy_b * perp_y
                side = 1.0 if lat > 0.6 else (-1.0 if lat < -0.6 else (1.0 if (idx & 1) else -1.0))
                gap_shift = 2.6 * z_bucket
                bpx = bx + int(round(perp_x * side * gap_shift))
                bpy = by + int(round(perp_y * side * gap_shift * 0.78))
                reach = max(min_bh, bh * height_scale * 0.92)
                out_dx = perp_x * side * 0.90 + cos_f * 0.24
                out_dy = perp_y * side * 0.76 + sin_f * 0.20
                mid_x = bpx + int(round(out_dx * reach * 0.48))
                mid_y = bpy + int(round(out_dy * reach * 0.42 - 1.4 * z_bucket))
                tip_x = bpx + int(round(out_dx * reach))
                tip_y = bpy + int(round(out_dy * reach * 0.82 - 0.6 * z_bucket))
                stalk_c = self._shade(pal[idx % 3], -18)
                tip_c = self._shade(pal[(idx + 1) % 3], -10)
                pygame.draw.line(surf, (*stalk_c, 232), (bpx, bpy), (mid_x, mid_y), stalk_w)
                pygame.draw.line(surf, (*tip_c, 236), (mid_x, mid_y), (tip_x, tip_y), tip_w)
            else:
                h_px = max(min_bh, int(round(bh * height_scale)))
                mid_x = bx + int(round(lean * height_scale * 0.35))
                mid_y = by - int(round(h_px * 0.55))
                tip_x = bx + int(round(lean * height_scale * 1.15))
                tip_y = by - h_px
                stalk_c = pal[idx % 3]
                tip_c = pal[(idx + 1) % 3] if idx % 4 != 0 else pal[2]
                pygame.draw.line(surf, (*stalk_c, 232), (bx, by), (mid_x, mid_y), stalk_w)
                pygame.draw.line(surf, (*tip_c, 236), (mid_x, mid_y), (tip_x, tip_y), tip_w)
            if (not is_flat) and (idx % 5 == 0) and ratio_bucket >= 2:
                pygame.draw.circle(surf, (*tip_seed_col, 225), (tip_x, tip_y), max(1, int(round(1.3 * z_bucket))))

        if pygame.display.get_surface() is not None:
            surf = surf.convert_alpha()
        self._grass_cache[key] = (surf, half)
        return (surf, half)

    def _draw_grass_patch(self, gp):
        """Draw a tall meadow/fall grass tuft, using cached transparent sprites without green backgrounds."""
        z = self.render_zoom
        cx, cy = self._w2si(gp.x, gp.y)
        season = self.world.season
        is_flat = hasattr(gp, 'is_flattened') and gp.is_flattened(self.world)
        ratio = max(0.0, min(1.0, gp.food_count / max(1, gp.max_food)))
        fdx = getattr(gp, 'flatten_dx', 1.0)
        fdy = getattr(gp, 'flatten_dy', 0.0)
        surf, half = self._get_cached_grass_surface(gp, season, z, ratio, is_flat, fdx, fdy)
        self.screen.blit(surf, (cx - half, cy - half))

    def _draw_water_hole(self, wh):
        """Draw a regular or swamp watering hole with banks, depth gradient, lily pads, or ice."""
        z = self.render_zoom
        winter = (self.world.season == "winter")
        is_swamp = getattr(wh, 'is_swamp', False)
        cx, cy = self._w2si(wh.x, wh.y)
        w, h = int(round(wh.w * z)), int(round(wh.h * z))
        lw1 = max(1, int(round(z * 0.9)))

        if is_swamp:
            bank_color = (188, 204, 198) if winter else (88, 92, 58)
            pad_b = int(round(12 * z))
            pygame.draw.ellipse(self.screen, bank_color, (cx - (w + pad_b) // 2, cy - (h + pad_b) // 2, w + pad_b, h + pad_b))
            if wh.frozen:
                pygame.draw.ellipse(self.screen, (166, 204, 194), (cx - w // 2, cy - h // 2, w, h))
                iw, ih = max(12, int(w * 0.65)), max(12, int(h * 0.60))
                sh_off = int(round(2 * z))
                pygame.draw.ellipse(self.screen, (200, 224, 216), (cx - iw // 2 - sh_off, cy - ih // 2 - sh_off, iw, ih))
                crack_c = (128, 166, 156)
                pygame.draw.line(self.screen, crack_c, (cx - w // 4, cy - h // 5), (cx + w // 6, cy + h // 6), lw1)
                pygame.draw.line(self.screen, crack_c, (cx + w // 12, cy - h // 4), (cx - w // 10, cy + h // 4), lw1)
            else:
                pygame.draw.ellipse(self.screen, (54, 114, 86), (cx - w // 2, cy - h // 2, w, h))
                dw, dh = max(12, int(w * 0.70)), max(12, int(h * 0.68))
                pygame.draw.ellipse(self.screen, (32, 76, 62), (cx - dw // 2, cy - dh // 2, dw, dh))
                for ox, oy, pr, _notch, has_flower in getattr(wh, 'lily_pads', ()):
                    px = cx + int(round(ox * z))
                    py = cy + int(round(oy * z))
                    prs = max(2, int(round(pr * z)))
                    pygame.draw.circle(self.screen, (48, 134, 62), (px, py), prs)
                    pygame.draw.circle(self.screen, (72, 162, 78), (px - max(1, int(round(z))), py - max(1, int(round(z)))), max(2, int(round((pr - 2) * z))))
                    if has_flower and not winter:
                        flower_c = (246, 204, 216) if self.world.season != "fall" else (238, 222, 178)
                        pygame.draw.circle(self.screen, flower_c, (px + max(1, int(round(z))), py - max(1, int(round(z)))), max(2, int(round(2 * z))))
            reed_c = (152, 154, 122) if winter else (64, 110, 44)
            reed_w = max(2, int(round(2 * z)))
            for rx, ry, rh, lean in getattr(wh, 'reeds', ()):
                bx = cx + int(round(rx * z))
                by = cy + int(round(ry * z))
                tip_x = bx + int(round(lean * z))
                tip_y = by - int(round(rh * z))
                pygame.draw.line(self.screen, reed_c, (bx, by), (tip_x, tip_y), reed_w)
                if not winter:
                    pygame.draw.circle(self.screen, (96, 64, 34), (tip_x, tip_y), max(1, int(round(1.4 * z))))
            return

        bank_color = (215, 226, 234) if winter else (154, 134, 98)

        # Bank rim
        pad_b = int(round(10 * z))
        pygame.draw.ellipse(self.screen, bank_color, (cx - (w + pad_b) // 2, cy - (h + pad_b) // 2, w + pad_b, h + pad_b))
        if wh.frozen:
            pygame.draw.ellipse(self.screen, config.C_FROZEN_WATER, (cx - w // 2, cy - h // 2, w, h))
            iw, ih = max(12, int(w * 0.65)), max(12, int(h * 0.60))
            sh_off = int(round(2 * z))
            pygame.draw.ellipse(self.screen, (215, 246, 250), (cx - iw // 2 - sh_off, cy - ih // 2 - sh_off, iw, ih))
            crack_c = (140, 200, 212)
            pygame.draw.line(self.screen, crack_c, (cx - w // 4, cy - h // 5), (cx + w // 6, cy + h // 6), lw1)
            pygame.draw.line(self.screen, crack_c, (cx + w // 12, cy - h // 4), (cx - w // 10, cy + h // 4), lw1)
            pygame.draw.line(self.screen, crack_c, (cx - w // 6, cy + h // 12), (cx + w // 4, cy - h // 10), lw1)
        else:
            pygame.draw.ellipse(self.screen, (56, 186, 238), (cx - w // 2, cy - h // 2, w, h))
            dw, dh = max(12, int(w * 0.68)), max(12, int(h * 0.68))
            pygame.draw.ellipse(self.screen, (22, 132, 208), (cx - dw // 2, cy - dh // 2, dw, dh))
            sheen_w, sheen_h = max(8, w // 3), max(5, h // 5)
            sh_o = int(round(4 * z))
            pygame.draw.arc(
                self.screen,
                (150, 224, 252),
                pygame.Rect(cx - sheen_w // 2 - sh_o, cy - sheen_h // 2 - sh_o, sheen_w, sheen_h),
                0.3,
                2.7,
                lw1,
            )
            pygame.draw.arc(
                self.screen,
                (150, 224, 252),
                pygame.Rect(cx - sheen_w // 3 + int(round(5 * z)), cy + int(round(2 * z)), max(6, sheen_w // 2), max(4, sheen_h // 2)),
                3.4,
                5.9,
                lw1,
            )

    def _draw_salt_lick(self, lick):
        """Draw a pale crystalline natural salt mineral lick."""
        z = self.render_zoom
        cx, cy = self._w2si(lick.x, lick.y)
        r = max(6, int(round(lick.radius * z)))
        pygame.draw.ellipse(self.screen, (154, 148, 138), (cx - r, cy - int(r * 0.65), r * 2, int(r * 1.3)))
        pygame.draw.ellipse(self.screen, (226, 232, 236), (cx - int(r * 0.78), cy - int(r * 0.48), int(r * 1.56), int(r * 0.96)))
        p2 = max(2, int(round(2.5 * z)))
        pygame.draw.circle(self.screen, (248, 250, 252), (cx - r // 3, cy - r // 6), p2)
        pygame.draw.circle(self.screen, (212, 224, 234), (cx + r // 4, cy + r // 8), max(1, p2 - 1))

    def _draw_cliff_ledge(self, cliff):
        """Draw a sun-baked rocky cliff ledge with layered elevation ridges."""
        z = self.render_zoom
        cx, cy = self._w2si(cliff.x, cliff.y)
        rx = max(10, int(round(cliff.radius * 1.15 * z)))
        ry = max(8, int(round(cliff.radius * 0.85 * z)))
        p2 = max(2, int(round(2 * z)))
        pygame.draw.ellipse(self.screen, (68, 60, 52), (cx - rx - p2, cy - ry + p2, (rx + p2) * 2, (ry + p2) * 2))
        pygame.draw.ellipse(self.screen, (118, 108, 96), (cx - rx, cy - ry, rx * 2, ry * 2))
        pygame.draw.ellipse(self.screen, (168, 152, 128), (cx - int(rx * 0.76), cy - int(ry * 0.76) - p2, int(rx * 1.52), int(ry * 1.38)))
        pygame.draw.ellipse(self.screen, (204, 186, 150), (cx - int(rx * 0.45), cy - int(ry * 0.45) - p2 * 2, int(rx * 0.90), int(ry * 0.80)))

    def _draw_beehive(self, hive):
        """Draw a hanging golden-amber beehive comb visible from below canopy."""
        z = self.render_zoom
        hx, hy = self._w2si(hive.x, hive.y)
        r = max(4, int(round(getattr(hive, 'radius', 7.0) * z)))
        lw = max(1, int(round(z)))
        pygame.draw.ellipse(self.screen, (194, 134, 24), (hx - r, hy - int(r * 1.15), r * 2, int(r * 2.2)))
        pygame.draw.line(self.screen, (118, 72, 14), (hx - r + 1, hy - r // 3), (hx + r - 1, hy - r // 3), lw)
        pygame.draw.line(self.screen, (118, 72, 14), (hx - r + 1, hy + r // 3), (hx + r - 1, hy + r // 3), lw)
        pygame.draw.circle(self.screen, (244, 198, 64), (hx - max(1, r // 3), hy - max(1, r // 2)), max(1, r // 3))

    def _draw_honey_scrap(self, hs):
        """Draw fallen honey and comb larvae droplets on ground."""
        z = self.render_zoom
        cx, cy = self._w2si(hs.x, hs.y)
        r = max(3, int(round(4.5 * z)))
        pygame.draw.circle(self.screen, (216, 154, 28), (cx, cy), r)
        pygame.draw.circle(self.screen, (248, 214, 78), (cx - max(1, r // 3), cy - max(1, r // 3)), max(1, r // 2))

    def _draw_shed_antler(self, ant):
        """Draw a dropped branched buck antler on ground."""
        z = self.render_zoom
        cx, cy = self._w2si(ant.x, ant.y)
        p3 = max(2, int(round(3.5 * z)))
        p6 = max(4, int(round(6.5 * z)))
        w = max(2, int(round(1.8 * z)))
        col = (224, 210, 180)
        pygame.draw.line(self.screen, col, (cx - p6, cy + p3), (cx + p6, cy - p3), w)
        pygame.draw.line(self.screen, col, (cx - p3 // 2, cy + 1), (cx - p3, cy - p6 // 2), max(1, w - 1))
        pygame.draw.line(self.screen, col, (cx + p3 // 2, cy - 1), (cx + p3, cy - p6), max(1, w - 1))

    def _draw_shed_fur(self, fur):
        """Draw a soft pale tuft of shed winter fur."""
        z = self.render_zoom
        cx, cy = self._w2si(fur.x, fur.y)
        r = max(3, int(round(4.0 * z)))
        pygame.draw.circle(self.screen, (228, 222, 210), (cx, cy), r)
        pygame.draw.circle(self.screen, (246, 242, 234), (cx - max(1, r // 3), cy - max(1, r // 3)), max(2, r - 1))

    def _draw_bush(self, bush):
        """Draw a multi-lobed leafy shrub (or dense thorny bramble thicket) and berries (cached)."""
        z = self.render_zoom
        cx, cy = self._w2si(bush.x, bush.y)
        season = self.world.season
        is_bram = bush.is_bramble
        cache_key = (season, round(z, 2), bush.food_count, is_bram)
        cached = getattr(bush, '_surf_cache', None)
        if cached is not None and cached[0] == cache_key:
            _, surf, pad = cached
            self.screen.blit(surf, (cx - pad, cy - pad))
            return

        r = max(4, int(round(bush.radius * z)))
        pad = max(14, int(round(r * 1.7)) + 10)
        size = pad * 2 + 1
        surf = pygame.Surface((size, size), pygame.SRCALPHA)
        scx = pad
        scy = pad

        if is_bram:
            c_dark, c_mid, c_light = (58, 28, 44), (84, 46, 62), (108, 66, 82)
        elif season == "fall":
            c_dark, c_mid, c_light = (108, 96, 28), (144, 126, 36), (176, 152, 54)
        elif season == "winter":
            c_dark, c_mid, c_light = (72, 92, 68), (104, 126, 98), (142, 162, 136)
        else:
            c_dark, c_mid, c_light = (64, 102, 24), (98, 142, 34), (132, 174, 52)

        lobes = getattr(bush, 'lobe_offsets', None)
        if not lobes:
            lobes = [
                (int(math.cos(i * math.tau / 6.0) * bush.radius * 0.45), int(math.sin(i * math.tau / 6.0) * bush.radius * 0.45), 0.5)
                for i in range(6)
            ]

        for ox, oy, scale in lobes:
            pygame.draw.circle(surf, c_dark, (scx + int(round(ox * z)), scy + int(round(oy * z))), max(4, int(round(r * scale * 1.1))))
        pygame.draw.circle(surf, c_mid, (scx, scy), max(6, int(round(r * 0.76))))
        for ox, oy, scale in lobes:
            pygame.draw.circle(surf, c_mid, (scx + int(round(ox * 0.85 * z)), scy + int(round(oy * 0.85 * z))), max(4, int(round(r * scale * 0.85))))
        pygame.draw.circle(surf, c_light, (scx - max(2, r // 5), scy - max(2, r // 5)), max(4, int(round(r * 0.42))))

        if is_bram:
            sp_len = max(3, int(round(4.5 * z)))
            lw_t = max(1, int(round(1.4 * z)))
            for i in range(8):
                ang = i * (math.tau / 8.0) + 0.2
                sx0 = scx + int(round(math.cos(ang) * r * 0.85))
                sy0 = scy + int(round(math.sin(ang) * r * 0.85))
                sx1 = scx + int(round(math.cos(ang) * (r * 0.85 + sp_len)))
                sy1 = scy + int(round(math.sin(ang) * (r * 0.85 + sp_len)))
                pygame.draw.line(surf, (166, 98, 114), (sx0, sy0), (sx1, sy1), lw_t)

        if season == "winter":
            snow_r = max(3, int(round(3 * z)))
            for ox, oy, _ in lobes[::2]:
                pygame.draw.circle(surf, (236, 244, 248), (scx + int(round((ox * 0.5 - 2) * z)), scy + int(round((oy * 0.5 - 3) * z))), snow_r)

        # Plump shaded berries
        for i in range(bush.food_count):
            if i < len(bush.berry_offsets):
                ox, oy = bush.berry_offsets[i]
                bx = scx + int(round(ox * z))
                by = scy + int(round(oy * z))
                self._draw_berry_at(bx, by, surf)

        bush._surf_cache = (cache_key, surf, pad)
        self.screen.blit(surf, (cx - pad, cy - pad))

    def _draw_berry_at(self, bx, by, target_surf=None):
        """Draw a shaded plump berry."""
        surf = self.screen if target_surf is None else target_surf
        z = self.render_zoom
        r_out = max(3, int(round(3 * z)))
        r_mid = max(2, int(round(2 * z)))
        r_hi = max(1, int(round(1.0 * z)))
        hi_off = max(1, int(round(1.1 * z)))
        pygame.draw.circle(surf, (92, 10, 96), (bx, by), r_out)
        pygame.draw.circle(surf, (156, 24, 152), (bx, by), r_mid)
        pygame.draw.circle(surf, (235, 170, 235), (bx - hi_off, by - hi_off), r_hi)

    def _draw_nut_at(self, nx, ny, tree_type='oak'):
        """Draw an oak acorn or pine nut/cone at ground or burrow coordinates (cached)."""
        z = self.render_zoom
        cache = getattr(self, '_nut_sprite_cache', None)
        if cache is None:
            cache = {}
            self._nut_sprite_cache = cache
        key = (tree_type, round(z, 2))
        entry = cache.get(key)
        if entry is None:
            pad = max(6, int(round(5 * z)) + 2)
            size = pad * 2 + 1
            surf = pygame.Surface((size, size), pygame.SRCALPHA)
            if tree_type == 'pine':
                w = max(6, int(round(6 * z)))
                h = max(4, int(round(4 * z)))
                pygame.draw.ellipse(surf, (116, 74, 38), (pad - w // 2, pad - h // 2, w, h))
                pygame.draw.circle(surf, (178, 138, 86), (pad - max(1, int(round(z))), pad), max(1, int(round(z))))
            else:
                w1, h1 = max(5, int(round(5 * z))), max(5, int(round(5 * z)))
                w2, h2 = max(6, int(round(6 * z))), max(3, int(round(3 * z)))
                pygame.draw.ellipse(surf, (168, 106, 46), (pad - w1 // 2, pad - h1 // 2, w1, h1))
                pygame.draw.ellipse(surf, (92, 54, 24), (pad - w2 // 2, pad - int(round(3 * z)), w2, h2))
                pygame.draw.circle(surf, (214, 166, 104), (pad - max(1, int(round(z))), pad), max(1, int(round(z))))
            entry = (surf, pad)
            cache[key] = entry
        surf, pad = entry
        self.screen.blit(surf, (nx - pad, ny - pad))

    def _draw_stored_food_item(self, x, y, item_type):
        """Draw stored berries, oak acorns, pine nuts, or meat outside a den."""
        z = self.render_zoom
        ix, iy = int(round(x)), int(round(y))
        if item_type == 'berry':
            self._draw_berry_at(ix, iy)
        elif item_type == 'oak_nut':
            self._draw_nut_at(ix, iy, 'oak')
        elif item_type == 'pine_nut':
            self._draw_nut_at(ix, iy, 'pine')
        else:
            w1, h1 = max(6, int(round(6 * z))), max(5, int(round(5 * z)))
            w2, h2 = max(4, int(round(4 * z))), max(3, int(round(3 * z)))
            pygame.draw.ellipse(self.screen, (156, 38, 38), (ix - w1 // 2, iy - h1 // 2, w1, h1))
            pygame.draw.ellipse(self.screen, (206, 84, 72), (ix - w2 // 2, iy - h2 // 2, w2, h2))
            pygame.draw.circle(self.screen, (238, 224, 206), (ix + max(1, int(round(z))), iy - max(1, int(round(z)))), max(1, int(round(z))))

    def _draw_nut(self, tree, ox, oy):
        """Draw a ground oak acorn or pine nut/cone."""
        nx, ny = self._w2si(tree.x + ox, tree.y + oy)
        self._draw_nut_at(nx, ny, getattr(tree, 'tree_type', 'oak'))

    def _draw_rabbit_burrow(self, b):
        """Draw visible entrance mounds, camouflaged moundless exit holes, winter snowdrifts, and health bars."""
        z = self.render_zoom
        season = self.world.season
        p3 = int(round(3 * z))
        p4 = int(round(4 * z))
        p1 = max(1, int(round(z)))
        is_owner = (
            self.is_player_view()
            and self.player_animal is not None
            and not self.player_animal.dead
            and getattr(self.player_animal, 'home_burrow', None) is b
        )

        for ent in getattr(b, 'entrances', (b,)):
            if not self._is_visible(ent.x, ent.y, margin=36):
                continue
            cx, cy = self._w2si(ent.x, ent.y)
            is_exit = getattr(ent, 'is_exit_hole', False)
            is_slope = getattr(ent, 'is_slope_entrance', False)
            snow_blocked = hasattr(ent, 'is_snow_blocked') and ent.is_snow_blocked()

            if is_slope:
                sr_h = max(5, int(round(ent.radius * z)))
                pygame.draw.arc(self.screen, (118, 86, 54), pygame.Rect(cx - sr_h - p2, cy - sr_h - p2, (sr_h + p2) * 2, (sr_h + p2) * 2), 0.1, 3.04, max(2, p2))
                pygame.draw.circle(self.screen, (42, 26, 14), (cx, cy), sr_h)
            elif is_exit:
                # Moundless exit hole: subtle small grass-rimmed crevice, hard to spot on the surface
                er = max(2, int(round(ent.radius * 0.72 * z)))
                pygame.draw.circle(self.screen, (46, 56, 30), (cx, cy), er + p1)
                pygame.draw.circle(self.screen, (24, 14, 8), (cx, cy), er)
                if is_owner:
                    pygame.draw.circle(self.screen, (192, 184, 108), (cx, cy), er + p3, max(1, p1))
            else:
                r = max(4, int(round(ent.radius * z)))
                pygame.draw.circle(self.screen, (134, 86, 46), (cx, cy), r + p4)
                pygame.draw.circle(self.screen, (172, 118, 70), (cx - p1, cy - p1), r + p1)
                if season == "winter":
                    pygame.draw.arc(
                        self.screen,
                        (236, 244, 248),
                        pygame.Rect(cx - r - p3, cy - r - p3, (r + p3) * 2, (r + p3) * 2),
                        0.4,
                        2.8,
                        max(2, int(round(2 * z))),
                    )
                fleck_r = max(1, int(round(z)))
                pygame.draw.circle(self.screen, (108, 70, 38), (cx - r - p1, cy + int(round(2 * z))), fleck_r)
                pygame.draw.circle(self.screen, (186, 138, 92), (cx + r, cy - p3), fleck_r)
                pygame.draw.circle(self.screen, (86, 50, 24), (cx, cy), max(4, r - p1))
                pygame.draw.circle(self.screen, (38, 20, 10), (cx + p1, cy + p1), max(3, r - p3))

            if snow_blocked:
                sr = max(4, int(round((ent.radius * (0.9 if is_exit else 1.15)) * z)))
                pygame.draw.circle(self.screen, (238, 246, 252), (cx, cy), sr)
                pygame.draw.circle(self.screen, (196, 214, 228), (cx, cy), sr, max(1, p1))

            int_val = getattr(ent, 'integrity', 100.0)
            int_max = max(1.0, getattr(ent, 'max_integrity', 100.0))
            if int_val < int_max * 0.96 and not is_exit:
                r = max(4, int(round(ent.radius * z)))
                bw = max(14, int(round(18 * z)))
                bh = max(3, int(round(3 * z)))
                bx = cx - bw // 2
                by = cy - r - int(round(9 * z))
                pygame.draw.rect(self.screen, (36, 24, 16), (bx, by, bw, bh))
                frac = max(0.0, min(1.0, int_val / int_max))
                b_col = (118, 212, 98) if frac > 0.5 else ((232, 186, 62) if frac > 0.25 else (228, 78, 72))
                pygame.draw.rect(self.screen, b_col, (bx, by, max(2, int(round(bw * frac))), bh))

        # Only draw legacy exterior food if burrow has no underground rooms yet
        if not getattr(b, 'rooms', None):
            stored_items = getattr(b, 'stored_items', ())
            for i in range(b.food_stored):
                if i < len(b.food_offsets):
                    ox, oy = b.food_offsets[i]
                    item_type = stored_items[i] if i < len(stored_items) else 'berry'
                    sx_f, sy_f = self._w2s(b.x + ox, b.y + oy)
                    self._draw_stored_food_item(sx_f, sy_f, item_type)

    def _draw_fallen_log(self, log):
        """Draw a hollow fallen timber log with bark ribs, moss tufts, and dark shelter opening."""
        z = self.render_zoom
        cx, cy = self._w2si(log.x, log.y)
        half_len = (log.length * 0.5) * z
        rad = max(5, int(round((log.radius * 0.72) * z)))
        fx, fy = math.cos(log.angle), math.sin(log.angle)
        p1 = (int(round(cx - fx * half_len)), int(round(cy - fy * half_len)))
        p2 = (int(round(cx + fx * half_len)), int(round(cy + fy * half_len)))
        pygame.draw.line(self.screen, (88, 56, 32), p1, p2, rad * 2)
        pygame.draw.line(self.screen, (118, 78, 46), (p1[0], p1[1] - max(1, rad // 3)), (p2[0], p2[1] - max(1, rad // 3)), max(2, rad))
        # Hollow dark interior at both ends & green moss highlights
        pygame.draw.circle(self.screen, (132, 92, 54), p1, rad)
        pygame.draw.circle(self.screen, (34, 20, 12), p1, max(3, int(round(rad * 0.62))))
        pygame.draw.circle(self.screen, (132, 92, 54), p2, rad)
        pygame.draw.circle(self.screen, (34, 20, 12), p2, max(3, int(round(rad * 0.62))))
        if self.world.season == "winter":
            pygame.draw.circle(self.screen, (236, 244, 250), (cx, cy - rad // 2), max(2, rad // 2))
        else:
            pygame.draw.circle(self.screen, (62, 124, 48), (cx - int(round(fx * half_len * 0.35)), cy - rad // 2), max(2, rad // 2))

    def _draw_underground_burrow(self, p_burrow, z, p_x, p_y, vis_outer, vis_cull_sq, p_bird_nest, p_dam):
        """Render dug tunnels, single-purpose rooms, entrance shafts, fox vibrations & corner-LOS animals."""
        vw_w, vh_w = self._active_view_size()
        view_l = self.camera_x - 50.0
        view_r = self.camera_x + vw_w + 50.0
        view_t = self.camera_y - 50.0
        view_b = self.camera_y + vh_w + 50.0
        p1 = max(1, int(round(z)))

        dug_edges = getattr(p_burrow, 'dug_edges', ())
        dug_nodes = getattr(p_burrow, 'dug_nodes', ())
        pa = self.player_animal
        is_foreign = (pa is not None and p_burrow is not getattr(pa, 'home_burrow', None))
        disc = None
        if is_foreign:
            disc = pa.discovered_burrow_cells.get(id(p_burrow)) if hasattr(pa, 'discovered_burrow_cells') else None
            if disc is None and hasattr(pa, 'update_burrow_discovery'):
                disc = pa.update_burrow_discovery(p_burrow)

        w_rim = max(8, int(round(13 * z)))
        w_wall = max(6, int(round(10 * z)))
        w_floor = max(4, int(round(6.5 * z)))
        w_core = max(2, int(round(3.0 * z)))
        root_w = max(1, int(round(1.1 * z)))

        vis_edges = [
            (sx0, sy0, sx1, sy1)
            for ei, (sx0, sy0, sx1, sy1) in enumerate(dug_edges)
            if (disc is None or ei in disc['edges'])
            and not ((sx0 < view_l and sx1 < view_l) or (sx0 > view_r and sx1 > view_r) or (sy0 < view_t and sy1 < view_t) or (sy0 > view_b and sy1 > view_b))
        ]

        # Pass 1: Outer dark soil cut-out & soil-tinted earthen walls
        get_soil = getattr(self.world, 'get_soil_type', None)
        for sx0, sy0, sx1, sy1 in vis_edges:
            p0 = self._w2si(sx0, sy0)
            p1_pt = self._w2si(sx1, sy1)
            pygame.draw.line(self.screen, (46, 28, 14), p0, p1_pt, w_rim)
            pygame.draw.circle(self.screen, (46, 28, 14), p0, max(4, w_rim // 2))
            pygame.draw.circle(self.screen, (46, 28, 14), p1_pt, max(4, w_rim // 2))

        for sx0, sy0, sx1, sy1 in vis_edges:
            p0 = self._w2si(sx0, sy0)
            p1_pt = self._w2si(sx1, sy1)
            soil_t = get_soil((sx0 + sx1) * 0.5, (sy0 + sy1) * 0.5) if get_soil is not None else 'clay'
            wall_col = (104, 82, 48) if soil_t == 'sand' else (88, 54, 28)
            pygame.draw.line(self.screen, wall_col, p0, p1_pt, w_wall)
            pygame.draw.circle(self.screen, wall_col, p0, max(3, w_wall // 2))
            pygame.draw.circle(self.screen, wall_col, p1_pt, max(3, w_wall // 2))

        # Pass 2: Sand vs Clay tunnel floor & lit center trail
        for sx0, sy0, sx1, sy1 in vis_edges:
            p0 = self._w2si(sx0, sy0)
            p1_pt = self._w2si(sx1, sy1)
            soil_t = get_soil((sx0 + sx1) * 0.5, (sy0 + sy1) * 0.5) if get_soil is not None else 'clay'
            floor_col = (166, 134, 82) if soil_t == 'sand' else (138, 92, 54)
            core_col = (192, 162, 108) if soil_t == 'sand' else (164, 114, 70)
            pygame.draw.line(self.screen, floor_col, p0, p1_pt, w_floor)
            pygame.draw.circle(self.screen, floor_col, p0, max(2, w_floor // 2))
            pygame.draw.circle(self.screen, floor_col, p1_pt, max(2, w_floor // 2))
            pygame.draw.line(self.screen, core_col, p0, p1_pt, w_core)

        # Pass 3: Junction nodes with pebbles & root accents (filtered by foreign discovery)
        cham_r_out = max(5, int(round(7.5 * z)))
        cham_r_in = max(3, int(round(4.8 * z)))
        peb_r = max(1, int(round(1.3 * z)))
        for idx, (nx_d, ny_d) in enumerate(dug_nodes):
            if disc is not None and idx not in disc['nodes']:
                continue
            if not self._is_visible(nx_d, ny_d, margin=28):
                continue
            cx_n, cy_n = self._w2si(nx_d, ny_d)
            pygame.draw.circle(self.screen, (72, 44, 22), (cx_n, cy_n), cham_r_out)
            pygame.draw.circle(self.screen, (154, 108, 62), (cx_n, cy_n), cham_r_in)
            ang_p = (idx * 2.17) % math.tau
            px_p = cx_n + int(round(math.cos(ang_p) * cham_r_out * 0.72))
            py_p = cy_n + int(round(math.sin(ang_p) * cham_r_out * 0.72))
            pygame.draw.circle(self.screen, (108, 86, 64), (px_p, py_p), peb_r)
            if (idx % 2) == 0:
                rx_e = cx_n - int(round(math.cos(ang_p + 0.8) * cham_r_out * 1.15))
                ry_e = cy_n - int(round(math.sin(ang_p + 0.8) * cham_r_out * 1.15))
                pygame.draw.line(self.screen, (66, 42, 20), (cx_n, cy_n), (rx_e, ry_e), root_w)

        # Defense decoy tunnel markers & deep (-2) shaft markers for owning warren
        if not is_foreign:
            for dtx, dty in getattr(p_burrow, 'decoy_tips', ()):
                if self._is_visible(dtx, dty, margin=28):
                    dsx, dsy = self._w2si(dtx, dty)
                    pygame.draw.circle(self.screen, (218, 166, 86), (dsx, dsy), max(3, int(round(4.5 * z))), p1)
            for dnx, dny in getattr(p_burrow, 'deep_nodes', ()):
                if self._is_visible(dnx, dny, margin=28):
                    dsx, dsy = self._w2si(dnx, dny)
                    dr_sh = max(5, int(round(6.5 * z)))
                    pygame.draw.circle(self.screen, (42, 68, 92) if p_burrow.is_depth_flooded(-2, self.world) else (32, 24, 18), (dsx, dsy), dr_sh)
                    pygame.draw.circle(self.screen, (124, 188, 232), (dsx, dsy), dr_sh, p1)

        # Pass 4: Single-purpose rooms with soil tint & upgrade visuals
        rooms = getattr(p_burrow, 'rooms', ())
        is_fox_den = hasattr(p_burrow, 'pup_count') or type(p_burrow).__name__ == 'FoxBurrow'
        for ri, rm in enumerate(rooms):
            if disc is not None and ri not in disc['rooms']:
                continue
            if not self._is_visible(rm.x, rm.y, margin=45):
                continue
            rx_s, ry_s = self._w2si(rm.x, rm.y)
            rr_s = max(8, int(round(rm.radius * z)))
            rm_soil = getattr(rm, 'soil_type', 'clay')
            base_fill = (170, 138, 88) if rm_soil == 'sand' else (148, 104, 62)
            pygame.draw.circle(self.screen, (54, 32, 16), (rx_s, ry_s), rr_s + max(2, int(round(3 * z))))
            if getattr(rm, 'mud_reinforcement', 0.0) >= 0.25:
                pygame.draw.circle(self.screen, (108, 86, 62), (rx_s, ry_s), rr_s + max(2, int(round(2 * z))), max(2, int(round(2.5 * z))))
            pygame.draw.circle(self.screen, base_fill, (rx_s, ry_s), rr_s)
            purp = getattr(rm, 'purpose', None)
            if purp == 'sleep':
                pygame.draw.circle(self.screen, (214, 186, 98), (rx_s, ry_s), max(5, int(round(rr_s * 0.68))))
                pygame.draw.circle(self.screen, (242, 218, 128), (rx_s, ry_s), max(5, int(round(rr_s * 0.68))), p1)
                lbl = "Sleep"
                tag_col = (248, 236, 174)
            elif purp == 'food':
                pygame.draw.circle(self.screen, (124, 86, 48), (rx_s, ry_s), max(5, int(round(rr_s * 0.72))))
                if getattr(rm, 'dampness', 0.0) >= 0.35:
                    pygame.draw.circle(self.screen, (92, 146, 206), (rx_s, ry_s), max(4, int(round(rr_s * 0.78))), p1)
                items = getattr(rm, 'stored_items', ())
                for fi, it in enumerate(items[:rm.max_food]):
                    ang_f = fi * (math.tau / max(1, min(rm.max_food, len(items))))
                    fx_w = rm.x + math.cos(ang_f) * (rm.radius * 0.42)
                    fy_w = rm.y + math.sin(ang_f) * (rm.radius * 0.42)
                    sx_f, sy_f = self._w2s(fx_w, fy_w)
                    self._draw_stored_food_item(sx_f, sy_f, it)
                lbl = f"Food {len(items)}/{rm.max_food}"
                tag_col = (212, 242, 182)
            elif purp == 'nursery':
                pygame.draw.circle(self.screen, (228, 198, 184), (rx_s, ry_s), max(5, int(round(rr_s * 0.68))))
                pygame.draw.circle(self.screen, (244, 176, 196), (rx_s, ry_s), max(5, int(round(rr_s * 0.68))), p1)
                lbl = "Nursery"
                tag_col = (252, 206, 222)
            else:
                pygame.draw.circle(self.screen, (210, 190, 134), (rx_s, ry_s), rr_s, p1)
                lbl = "[1]Sleep [3]Nursery" if is_fox_den else "[1]Sleep [2]Food [3]Nursery"
                tag_col = (244, 234, 178)
            if getattr(rm, 'insulation', 0.0) >= 0.25 or getattr(rm, 'wall_lining', 0.0) >= 0.25:
                pygame.draw.circle(self.screen, (216, 202, 112), (rx_s, ry_s), max(4, int(round(rr_s * 0.86))), p1)
            extras = []
            rm_d = getattr(rm, 'depth_level', -1)
            if rm_d <= -2:
                extras.append("L-2")
            if getattr(rm, 'is_flooded', False):
                pygame.draw.circle(self.screen, (64, 134, 212), (rx_s, ry_s), max(5, int(round(rr_s * 0.90))), max(2, p1 + 1))
                extras.append("FLOODED")
            if getattr(rm, 'mud_reinforcement', 0.0) >= 0.30:
                extras.append("Mud")
            if purp == 'food':
                if getattr(rm, 'wall_lining', 0.0) >= 0.30:
                    extras.append("Lined")
                elif getattr(rm, 'dampness', 0.0) >= 0.35:
                    extras.append("Damp")
            elif getattr(rm, 'insulation', 0.0) >= 0.30:
                extras.append("Warm")
            if getattr(rm, 'structural_integrity', 100.0) < 55.0:
                extras.append(f"{int(rm.structural_integrity)}%")
            if extras:
                lbl = f"{lbl} ({'/'.join(extras)})"
            tag = self.small_font.render(lbl, True, tag_col)
            self.screen.blit(tag, tag.get_rect(center=(rx_s, ry_s + rr_s + int(round(10 * z)))))

        # Pass 5: Entrance shafts inside the underground view (filtered by foreign discovery)
        for hi, ent in enumerate(getattr(p_burrow, 'entrances', (p_burrow,))):
            if disc is not None and hi not in disc['holes']:
                continue
            if not self._is_visible(ent.x, ent.y, margin=36):
                continue
            ex_s, ey_s = self._w2si(ent.x, ent.y)
            er_s = max(5, int(round(ent.radius * z)))
            col_e = (186, 224, 134) if getattr(ent, 'is_exit_hole', False) else (234, 204, 122)
            pygame.draw.circle(self.screen, (36, 22, 12), (ex_s, ey_s), er_s)
            pygame.draw.circle(self.screen, col_e, (ex_s, ey_s), er_s, p1)
            if hasattr(ent, 'is_snow_blocked') and ent.is_snow_blocked():
                st = self.small_font.render("Snowed!", True, (226, 242, 255))
                self.screen.blit(st, st.get_rect(center=(ex_s, ey_s - er_s - 8)))

        # Pass 6: Fox vibration rings (hear hidden rabbits through walls without corner LOS)
        has_los_fn = getattr(p_burrow, 'has_underground_los', None)
        if pa.species == 'fox' and not is_fox_den:
            pulse = 0.5 + 0.5 * math.sin((getattr(self.world, 'total_tick', 0)) * 0.22)
            vib_sq = config.FOX_BURROW_VIBRATION_RANGE ** 2
            for a in self.animals:
                if getattr(a, 'dead', True) or a is pa or a.species != 'rabbit':
                    continue
                in_same = (getattr(a, 'active_burrow', None) is p_burrow) or (getattr(a, 'is_hidden', False) and getattr(a, 'home_burrow', None) is p_burrow)
                if not in_same:
                    continue
                if (a.x - p_x) ** 2 + (a.y - p_y) ** 2 > vib_sq:
                    continue
                if has_los_fn is not None and has_los_fn(p_x, p_y, a.x, a.y):
                    continue
                ax_s, ay_s = self._w2si(a.x, a.y)
                vr = max(6, int(round((8 + pulse * 8) * z)))
                pygame.draw.circle(self.screen, (244, 174, 68), (ax_s, ay_s), vr, max(1, p1))
                pygame.draw.circle(self.screen, (248, 214, 118), (ax_s, ay_s), max(4, vr // 2), max(1, p1))

        # Pass 7: Underground animals strictly filtered by corner line-of-sight!
        self._player_in_tunnel = False
        old_shelter = self._player_in_burrow_shelter
        self._player_in_burrow_shelter = False
        for a in self.animals:
            if getattr(a, 'dead', True) or a is pa:
                continue
            in_same = (
                getattr(a, 'active_burrow', None) is p_burrow
                or (a.species == 'rabbit' and getattr(a, 'is_hidden', False) and getattr(a, 'in_log', None) is None and getattr(a, 'home_burrow', None) is p_burrow)
                or (a.species == 'fox' and getattr(a, 'in_burrow', False) and getattr(a, 'home_burrow', None) is p_burrow)
            )
            if not in_same:
                continue
            if has_los_fn is not None and not has_los_fn(p_x, p_y, a.x, a.y):
                continue
            self._render_animal_entity(a, False, p_x, p_y, vis_outer, vis_cull_sq, p_bird_nest, p_dam, z)
        self._render_animal_entity(pa, False, p_x, p_y, vis_outer, vis_cull_sq, p_bird_nest, p_dam, z)
        self._player_in_tunnel = True
        self._player_in_burrow_shelter = old_shelter

        px_s, py_s = self._w2si(pa.x, pa.y)
        pygame.draw.circle(self.screen, (246, 222, 126), (px_s, py_s), max(6, int(round(9 * z))), 2)

    def _draw_tracks(self):
        """Draw species-distinct mud and snow footprints (or blood droplets)."""
        tracks = getattr(self.world, 'tracks', None)
        if not tracks:
            return
        z = self.render_zoom
        now_t = getattr(self.world, 'total_tick', 0)
        life = max(1, config.TRACK_LIFETIME_TICKS)
        dot_r = max(1, int(round(1.6 * z)))
        lw1 = max(1, int(round(1.1 * z)))
        lw2 = max(2, int(round(2.0 * z)))
        cam_x = self.camera_x
        cam_y = self.camera_y
        vw_w = self._vis_w if self._vis_cached else self._active_view_size()[0]
        vh_w = self._vis_h if self._vis_cached else self._active_view_size()[1]
        v_x0, v_x1 = cam_x - 16.0, cam_x + vw_w + 16.0
        v_y0, v_y1 = cam_y - 16.0, cam_y + vh_w + 16.0
        lite_tracks = (z <= 1.05)
        for tr in tracks:
            tx_w, ty_w = tr.x, tr.y
            if not (v_x0 <= tx_w <= v_x1 and v_y0 <= ty_w <= v_y1):
                continue
            age_frac = max(0.0, min(1.0, 1.0 - (now_t - tr.created_tick) / life))
            if age_frac <= 0.05:
                continue
            sx = (tx_w - cam_x) * z
            sy = (ty_w - cam_y) * z
            fx, fy = tr.dx, tr.dy
            px, py = -fy, fx
            if getattr(tr, 'is_blood', False):
                b_col = (
                    int(186 * age_frac + 110 * (1.0 - age_frac)),
                    int(26 * age_frac + 60 * (1.0 - age_frac)),
                    int(34 * age_frac + 60 * (1.0 - age_frac)),
                )
                pygame.draw.circle(self.screen, b_col, (int(sx), int(sy)), max(2, dot_r))
                continue
            sp = tr.species
            if tr.is_snow:
                base = (146, 164, 184)
            elif sp in ('wolf', 'bear'):
                base = (62, 42, 28)
            else:
                base = (84, 58, 38)
            inv_a = 1.0 - age_frac
            col = (
                int(base[0] * age_frac + 115 * inv_a),
                int(base[1] * age_frac + 115 * inv_a),
                int(base[2] * age_frac + 95 * inv_a),
            )
            if lite_tracks:
                if sp == 'deer':
                    h_b = (int(sx - fx * 1.2), int(sy - fy * 1.2))
                    h_f = (int(sx + fx * 3.0), int(sy + fy * 3.0))
                    pygame.draw.line(self.screen, col, h_b, h_f, lw2)
                elif sp in ('wolf', 'bear', 'fox'):
                    pygame.draw.circle(self.screen, col, (int(sx - fx * 1.2), int(sy - fy * 1.2)), max(1, int(1.6 * z if sp != 'bear' else 2.2 * z)))
                    pygame.draw.circle(self.screen, col, (int(sx + fx * 2.4), int(sy + fy * 2.4)), max(1, int(1.2 * z)))
                else:
                    pygame.draw.circle(self.screen, col, (int(sx + px * 1.8), int(sy + py * 1.8)), dot_r)
                    pygame.draw.circle(self.screen, col, (int(sx - px * 1.8 - fx * 1.2), int(sy - py * 1.8 - fy * 1.2)), dot_r)
                continue

            if sp == 'deer':
                # Split cloven hoof wedges + tiny rear dewclaw dots
                for sgn in (-1, 1):
                    h_front = self._local_pt(sx, sy, fx, fy, px, py, 3.2 * z, sgn * 1.1 * z)
                    h_back = self._local_pt(sx, sy, fx, fy, px, py, -1.2 * z, sgn * 1.7 * z)
                    pygame.draw.line(self.screen, col, h_back, h_front, lw2)
                    dew = self._local_pt(sx, sy, fx, fy, px, py, -3.4 * z, sgn * 1.5 * z)
                    pygame.draw.circle(self.screen, col, dew, max(1, int(round(0.9 * z))))
            elif sp == 'wolf':
                # Large canine heel pad + 4 fanned toe pads
                heel = self._local_pt(sx, sy, fx, fy, px, py, -1.6 * z, 0.0)
                pygame.draw.circle(self.screen, col, heel, max(2, int(round(2.1 * z))))
                for tx_o, ty_o in ((2.6, -2.0), (3.5, -0.7), (3.5, 0.7), (2.6, 2.0)):
                    tp = self._local_pt(sx, sy, fx, fy, px, py, tx_o * z, ty_o * z)
                    pygame.draw.circle(self.screen, col, tp, max(1, int(round(1.15 * z))))
            elif sp == 'fox':
                # Trim narrow oval canine pad + tight forward toes
                heel = self._local_pt(sx, sy, fx, fy, px, py, -1.2 * z, 0.0)
                pygame.draw.circle(self.screen, col, heel, max(1, int(round(1.4 * z))))
                for tx_o, ty_o in ((1.8, -1.4), (2.8, -0.5), (2.8, 0.5), (1.8, 1.4)):
                    tp = self._local_pt(sx, sy, fx, fy, px, py, tx_o * z, ty_o * z)
                    pygame.draw.circle(self.screen, col, tp, max(1, int(round(0.9 * z))))
            elif sp == 'bear':
                # Broad wide palm + 5 arc-arranged toes & claws
                palm_l = self._local_pt(sx, sy, fx, fy, px, py, -1.8 * z, -2.1 * z)
                palm_r = self._local_pt(sx, sy, fx, fy, px, py, -1.8 * z, 2.1 * z)
                pygame.draw.line(self.screen, col, palm_l, palm_r, max(3, int(round(3.6 * z))))
                for tx_o, ty_o in ((1.8, -3.4), (2.6, -1.7), (2.9, 0.0), (2.6, 1.7), (1.8, 3.4)):
                    tp = self._local_pt(sx, sy, fx, fy, px, py, tx_o * z, ty_o * z)
                    cl = self._local_pt(sx, sy, fx, fy, px, py, (tx_o + 1.5) * z, ty_o * z)
                    pygame.draw.circle(self.screen, col, tp, max(1, int(round(1.25 * z))))
                    pygame.draw.line(self.screen, col, tp, cl, lw1)
            elif sp == 'beaver':
                # Webbed fanned hind foot + broad flat tail-drag mark behind
                heel = self._local_pt(sx, sy, fx, fy, px, py, -1.0 * z, 0.0)
                web_l = self._local_pt(sx, sy, fx, fy, px, py, 2.8 * z, -2.8 * z)
                web_r = self._local_pt(sx, sy, fx, fy, px, py, 2.8 * z, 2.8 * z)
                pygame.draw.polygon(self.screen, col, [heel, web_l, web_r])
                t0 = self._local_pt(sx, sy, fx, fy, px, py, -3.2 * z, 0.0)
                t1 = self._local_pt(sx, sy, fx, fy, px, py, -6.2 * z, 0.0)
                pygame.draw.line(self.screen, col, t0, t1, max(2, int(round(2.4 * z))))
            elif sp == 'rabbit':
                # Classic bounding Y-shape: 2 elongated hind prints forward + 2 small fore-prints staggered behind
                for sgn in (-1, 1):
                    hb = self._local_pt(sx, sy, fx, fy, px, py, 0.5 * z, sgn * 1.9 * z)
                    hf = self._local_pt(sx, sy, fx, fy, px, py, 3.6 * z, sgn * 2.1 * z)
                    pygame.draw.line(self.screen, col, hb, hf, max(1, int(round(1.5 * z))))
                f1 = self._local_pt(sx, sy, fx, fy, px, py, -1.8 * z, -0.7 * z)
                f2 = self._local_pt(sx, sy, fx, fy, px, py, -3.2 * z, 0.7 * z)
                pygame.draw.circle(self.screen, col, f1, max(1, int(round(1.0 * z))))
                pygame.draw.circle(self.screen, col, f2, max(1, int(round(1.0 * z))))
            elif sp == 'squirrel':
                # Tiny splayed 4-dot bounding cluster
                for tx_o, ty_o in ((1.6, -2.0), (1.6, 2.0), (-1.4, -0.9), (-1.4, 0.9)):
                    pt = self._local_pt(sx, sy, fx, fy, px, py, tx_o * z, ty_o * z)
                    pygame.draw.circle(self.screen, col, pt, max(1, int(round(0.9 * z))))
            else:
                p1 = (int(round(sx + px * 2.4 * z)), int(round(sy + py * 2.4 * z)))
                p2 = (int(round(sx - px * 2.4 * z - fx * 1.6 * z)), int(round(sy - py * 2.4 * z - fy * 1.6 * z)))
                pygame.draw.circle(self.screen, col, p1, dot_r)
                pygame.draw.circle(self.screen, col, p2, dot_r)

    def _draw_snake_den(self, d):
        """Draw a rocky snake den crevice ringed by layered stones, moss, or frost."""
        z = self.render_zoom
        cx, cy = self._w2si(d.x, d.y)
        r = max(5, int(round(d.radius * z)))
        season = self.world.season

        # Recessed earthen stone base without green backdrop
        p2 = int(round(2 * z))
        p3 = int(round(3 * z))
        p4 = int(round(4 * z))
        pygame.draw.circle(self.screen, (66, 54, 42), (cx, cy), r + p2)
        pygame.draw.circle(self.screen, (32, 24, 18), (cx, cy), max(5, r - p3))

        rocks = getattr(d, 'rock_offsets', None)
        if not rocks:
            rocks = [
                (int(math.cos(i * math.tau / 6.0) * d.radius * 0.82), int(math.sin(i * math.tau / 6.0) * d.radius * 0.82), 8, 6, 0)
                for i in range(6)
            ]

        p1 = max(1, int(round(z)))
        for idx, (ox, oy, rw, rh, delta) in enumerate(rocks):
            rock_c = self._shade((118, 114, 106), delta)
            top_c = self._shade(rock_c, 26)
            rx = cx + int(round(ox * z))
            ry = cy + int(round(oy * z))
            rws = max(4, int(round(rw * z)))
            rhs = max(3, int(round(rh * z)))
            pygame.draw.ellipse(self.screen, rock_c, (rx - rws // 2, ry - rhs // 2, rws, rhs))
            pygame.draw.ellipse(self.screen, top_c, (rx - rws // 3 - p1, ry - rhs // 3 - p1, max(3, rws // 2), max(2, rhs // 2)))
            if season == "winter" and idx % 2 == 0:
                pygame.draw.circle(self.screen, (236, 244, 248), (rx - p1, ry - p2), max(2, int(round(2 * z))))
            elif season != "winter" and idx % 2 == 1:
                pygame.draw.circle(self.screen, (68, 104, 48), (rx + p1, ry + p1), max(2, int(round(2 * z))))

        # Keep center cave crevice crisp inside the stone ring
        pygame.draw.ellipse(self.screen, (24, 18, 14), (cx - max(4, r // 2), cy - max(3, r // 3), max(8, r), max(6, int(round(r * 0.72)))))

    def _draw_fox_burrow(self, fb):
        """Draw a fox den with red-clay dirt apron, arched root mound, tunnel, and stored food."""
        z = self.render_zoom
        cx, cy = self._w2si(fb.x, fb.y)
        r = max(5, int(round(fb.radius * z)))
        season = self.world.season

        # Kicked-out sandy red-clay apron without green backdrop
        p1 = max(1, int(round(z)))
        p2 = int(round(2 * z))
        p3 = int(round(3 * z))
        p4 = int(round(4 * z))
        p5 = int(round(5 * z))
        p6 = int(round(6 * z))
        pygame.draw.ellipse(self.screen, (154, 88, 44), (cx - r - p2, cy - p1, (r + p3) * 2, r + p6))
        pygame.draw.ellipse(self.screen, (184, 118, 66), (cx - r + p1, cy + p2, max(6, r * 2 - p2), max(5, r)))

        # Arched den mound + subtle twigs/roots
        pygame.draw.circle(self.screen, config.C_FOX_BURROW, (cx, cy - p1), r + p3)
        pygame.draw.circle(self.screen, (152, 82, 38), (cx - p1, cy - p2), r + p1)
        twig_w = max(1, int(round(z * 0.9)))
        pygame.draw.line(self.screen, (72, 42, 22), (cx - r, cy - p3), (cx - r // 3, cy - r + p1), twig_w)
        pygame.draw.line(self.screen, (72, 42, 22), (cx + r, cy - p2), (cx + r // 3, cy - r + p1), twig_w)
        if season == "winter":
            pygame.draw.arc(
                self.screen,
                (236, 244, 248),
                pygame.Rect(cx - r - p2, cy - r - p3, (r + p2) * 2, (r + p2) * 2),
                0.35,
                2.8,
                max(2, int(round(2 * z))),
            )

        # Arched dark tunnel mouth
        pygame.draw.circle(self.screen, (58, 28, 12), (cx, cy), max(4, r // 2 + p2))
        pygame.draw.circle(self.screen, (26, 12, 6), (cx, cy + p1), max(3, r // 2))
        if hasattr(fb, 'is_snow_blocked') and fb.is_snow_blocked():
            pygame.draw.circle(self.screen, (238, 246, 252), (cx, cy), max(5, r))
            pygame.draw.circle(self.screen, (196, 214, 228), (cx, cy), max(5, r), max(1, p1))
        int_val = getattr(fb, 'integrity', 100.0)
        int_max = max(1.0, getattr(fb, 'max_integrity', 100.0))
        if int_val < int_max * 0.96:
            bw = max(14, int(round(18 * z)))
            bh = max(3, int(round(3 * z)))
            bx = cx - bw // 2
            by = cy - r - int(round(9 * z))
            pygame.draw.rect(self.screen, (36, 24, 16), (bx, by, bw, bh))
            frac = max(0.0, min(1.0, int_val / int_max))
            b_col = (118, 212, 98) if frac > 0.5 else ((232, 186, 62) if frac > 0.25 else (228, 78, 72))
            pygame.draw.rect(self.screen, b_col, (bx, by, max(2, int(round(bw * frac))), bh))

        stored_items = getattr(fb, 'stored_items', ())
        for i in range(fb.food_stored):
            if i < len(fb.food_offsets):
                ox, oy = fb.food_offsets[i]
                item_type = stored_items[i] if i < len(stored_items) else 'meat'
                sx_f, sy_f = self._w2s(fb.x + ox, fb.y + oy)
                self._draw_stored_food_item(sx_f, sy_f, item_type)

        fb_int = getattr(fb, 'integrity', 100.0)
        fb_max = max(1.0, getattr(fb, 'max_integrity', 100.0))
        if fb_int < fb_max * 0.96:
            bw = max(16, int(round(20 * z)))
            bh = max(3, int(round(3 * z)))
            bx = cx - bw // 2
            by = cy - r - int(round(10 * z))
            pygame.draw.rect(self.screen, (36, 24, 16), (bx, by, bw, bh))
            frac = max(0.0, min(1.0, fb_int / fb_max))
            b_col = (118, 212, 98) if frac > 0.5 else ((232, 186, 62) if frac > 0.25 else (228, 78, 72))
            pygame.draw.rect(self.screen, b_col, (bx, by, max(2, int(round(bw * frac))), bh))

    def _draw_sound_events(self, player_view):
        """Draw visual ripples for sparrow alarm chirps & wolf howls, plus player wolf howl pointers."""
        z = self.render_zoom
        now_t = getattr(self.world, 'total_tick', 0)
        for ev in getattr(self.world, 'sound_events', ()):
            age = now_t - ev.created_tick
            if age < 0 or age >= ev.duration:
                continue
            frac = age / max(1, ev.duration)
            if not self._is_visible(ev.x, ev.y, margin=int(ev.radius * 0.5) + 40):
                continue
            sx, sy = self._w2si(ev.x, ev.y)
            max_rip = 95.0 if ev.kind in ('wolf_bark', 'rabbit_alarm') else (140.0 if ev.kind == 'sparrow_alarm' else min(460.0, ev.radius * 0.65))
            rad = max(6, int(round((14 + frac * max_rip) * z)))
            default_col = (248, 198, 76) if ev.kind == 'sparrow_alarm' else ((246, 152, 92) if ev.kind == 'wolf_bark' else ((218, 190, 128) if ev.kind == 'rabbit_alarm' else (136, 194, 246)))
            col = getattr(ev, 'color', None) or default_col
            pygame.draw.circle(self.screen, col, (sx, sy), rad, max(1, int(round(1.6 * z))))
            if ev.kind == 'wolf_howl' and getattr(ev, 'signature', None) and age < 90:
                sig_s = self.small_font.render(ev.signature, True, col)
                self.screen.blit(sig_s, sig_s.get_rect(center=(sx, sy - min(40, int(rad * 0.35)) - 10)))

        if player_view and self.player_animal is not None and not self.player_animal.dead and self.player_animal.species == 'wolf':
            vw, vh = self.screen.get_size()
            cx, cy = vw * 0.5, vh * 0.5
            for hx, hy, exp_t in getattr(self.player_animal, 'heard_howls', ()):
                if exp_t <= now_t:
                    continue
                ang = math.atan2(hy - self.player_animal.y, hx - self.player_animal.x)
                dist_ring = min(vw, vh) * 0.30
                px = int(round(cx + math.cos(ang) * dist_ring))
                py = int(round(cy + math.sin(ang) * dist_ring))
                tip = (int(round(px + math.cos(ang) * 14)), int(round(py + math.sin(ang) * 14)))
                left = (int(round(px + math.cos(ang + 2.4) * 9)), int(round(py + math.sin(ang + 2.4) * 9)))
                right = (int(round(px + math.cos(ang - 2.4) * 9)), int(round(py + math.sin(ang - 2.4) * 9)))
                pygame.draw.polygon(self.screen, (148, 210, 255), [tip, left, right])

    def _draw_fox_hearing_rustles(self, p_x, p_y):
        """Show rustling foliage cues when a crouching/sneaking player fox hears hidden prey nearby."""
        z = self.render_zoom
        tick = getattr(self.world, 'total_tick', 0)
        hear_r = config.FOX_HEARING_RANGE
        hear_sq = hear_r * hear_r
        phase = (tick % 36) / 36.0
        drawn_spots = set()
        for a in self.animals:
            if a is self.player_animal or a.dead:
                continue
            if a.species not in ('rabbit', 'squirrel', 'sparrow', 'snake', 'fox'):
                continue
            dx = a.x - p_x
            dy = a.y - p_y
            if dx * dx + dy * dy > hear_sq:
                continue
            in_log = getattr(a, 'in_log', None) is not None
            in_grass = hasattr(a, 'is_concealed_in_grass') and a.is_concealed_in_grass(self.world)
            in_cover = getattr(a, 'is_hidden', False) and not getattr(a, 'in_burrow', False)
            in_bush = any(
                not b.dead and (b.x - a.x) ** 2 + (b.y - a.y) ** 2 <= (b.radius + 8) ** 2
                for b in self.world.plant_hash.get_nearby(a.x, a.y)
                if hasattr(b, 'berry_offsets')
            )
            if not (in_log or in_grass or in_cover or in_bush):
                continue
            key = (int(a.x // 14), int(a.y // 14))
            if key in drawn_spots:
                continue
            drawn_spots.add(key)
            sx, sy = self._w2si(a.x, a.y)
            r_wave = max(8, int(round((10 + phase * 14) * z)))
            pygame.draw.circle(self.screen, (250, 224, 118), (sx, sy), r_wave, max(1, int(round(1.5 * z))))
            shake = int(round(math.sin(tick * 0.45) * 4 * z))
            pygame.draw.line(self.screen, (242, 236, 154), (sx - 8 + shake, sy - 6), (sx + 6 + shake, sy - 10), max(1, int(round(1.5 * z))))

    def _draw_weather_overlay(self):
        """Render lightweight procedural rain streaks, winter snow particles, snow cover sheen, and mud accents."""
        weather = getattr(self.world, 'weather', 'clear')
        snow_depth = getattr(self.world, 'snow_depth', 0.0)
        vw, vh = self.screen.get_size()
        tick = getattr(self.world, 'total_tick', 0)

        if self.world.season != "winter" and (weather == "snow" or snow_depth > 0.12):
            if not hasattr(self, '_snow_veil') or self._snow_veil.get_size() != (vw, vh):
                sv = pygame.Surface((vw, vh))
                sv.fill((236, 244, 252))
                if pygame.display.get_surface() is not None:
                    sv = sv.convert()
                self._snow_veil = sv
                self._snow_veil_alpha = -1
            alpha = int(min(72, round(snow_depth * 62)))
            if alpha > 4:
                if self._snow_veil_alpha != alpha:
                    self._snow_veil.set_alpha(alpha)
                    self._snow_veil_alpha = alpha
                self.screen.blit(self._snow_veil, (0, 0))

        if weather == "rain":
            rain_col = (146, 188, 234)
            step = 78
            off_y = (tick * 13) % vh
            off_x = (tick * 4) % step
            for rx in range(-off_x, vw + step, step):
                row_shift = ((rx * 29) % 53)
                for k in range(0, vh + 120, 125):
                    ry = (k + off_y + row_shift) % vh
                    pygame.draw.line(self.screen, rain_col, (rx, ry), (rx - 6, ry + 14), 1)
        elif weather == "snow":
            snow_col = (242, 248, 255)
            step = 86
            off_y = (tick * 3) % vh
            draw_rect = pygame.draw.rect
            screen = self.screen
            for rx in range(20, vw, step):
                sway = int(math.sin(tick * 0.05 + rx * 0.03) * 10)
                row_shift = (rx * 37) % 71
                sx_f = rx + sway
                for k in range(0, vh + 110, 110):
                    ry = (k + off_y + row_shift) % vh
                    draw_rect(screen, snow_col, (sx_f, ry, 3, 3))

    def _draw_beaver_dam(self, dam, up_top, up_bot, down_top, down_bot):
        """Draw beaver dam foundation stones, timber stages, lodge dome, underwater entrances & interior residents."""
        z = self.render_zoom
        cam_x = self.camera_x
        cam_y = self.camera_y
        dam_x = int(round((dam.x - cam_x) * z))
        dam_y = (dam.y - cam_y) * z
        up_top_s = (up_top - cam_y) * z
        up_bot_s = (up_bot - cam_y) * z
        down_top_s = (down_top - cam_y) * z
        down_bot_s = (down_bot - cam_y) * z
        season = self.world.season
        half_w = max(6, int(round((dam.width * 0.5) * z)))
        dam_top = int(round(min(up_top_s, down_top_s) - 4 * z))
        dam_bot = int(round(max(up_bot_s, down_bot_s) + 4 * z))
        dam_h = max(10, dam_bot - dam_top)
        p1 = max(1, int(round(z)))
        p2 = int(round(2 * z))
        stage = getattr(dam, 'stage', 'complete')

        # Stage 1: Riverbed rock foundation
        rocks_placed = getattr(dam, 'rocks_placed', getattr(dam, 'rocks_needed', 8))
        rocks_needed = max(1, getattr(dam, 'rocks_needed', 8))
        rock_frac = min(1.0, rocks_placed / rocks_needed)
        stone_step = max(6, int(round(9 * z)))
        n_stones = max(1, int(round((dam_h / stone_step) * rock_frac)))
        for idx in range(n_stones):
            sy = dam_top + p2 + idx * stone_step
            sx = dam_x - half_w + ((idx * 5) % max(3, half_w))
            sr = max(2, int(round((3.5 + (idx % 2) * 1.2) * z)))
            col_s = (132, 134, 140) if idx % 2 == 0 else (106, 108, 114)
            pygame.draw.circle(self.screen, col_s, (sx, sy), sr)
            pygame.draw.circle(self.screen, (166, 168, 174), (sx - p1, sy - p1), max(1, sr // 2))

        if stage == 'foundation':
            pygame.draw.rect(
                self.screen,
                (170, 174, 182),
                pygame.Rect(dam_x - half_w, dam_top, half_w * 2, dam_h),
                max(1, p1),
                border_radius=max(3, int(round(3 * z))),
            )
            lbl = self.small_font.render(f"Dam Rocks {rocks_placed}/{rocks_needed}", True, (226, 232, 238))
            self.screen.blit(lbl, lbl.get_rect(center=(dam_x, dam_top - int(round(10 * z)))))
            return

        # Stage 2/3: Timber & mud wall
        sticks_placed = getattr(dam, 'sticks_placed', getattr(dam, 'sticks_needed', 12))
        sticks_needed = max(1, getattr(dam, 'sticks_needed', 12))
        stick_frac = 1.0 if stage == 'complete' else min(1.0, sticks_placed / sticks_needed)
        wall_h = max(8, int(round(dam_h * (0.28 + 0.72 * stick_frac))))
        wall_top = dam_top + (dam_h - wall_h) // 2

        if stage == 'complete':
            # Animated spillway foam ripples downstream of complete dam
            foam_shift = (self.world.season_tick * 0.45) % 8.0
            foam_x = dam_x + half_w + int(round((4 + foam_shift * 0.5) * z))
            foam_len = int(round(11 * z))
            foam_w = max(2, int(round(2 * z)))
            for offset_y in (-14, -6, 2, 10, 18):
                fy = int(round(dam_y + offset_y * z))
                if down_top_s + 3 * z <= fy <= down_bot_s - 3 * z:
                    pygame.draw.line(self.screen, (205, 228, 248), (foam_x, fy), (foam_x + foam_len, fy), foam_w)

        pygame.draw.rect(
            self.screen,
            (38, 66, 148),
            pygame.Rect(dam_x - half_w - p2, wall_top + p1, half_w * 2 + int(round(5 * z)), wall_h),
            border_radius=max(4, int(round(4 * z))),
        )
        mud_color = (76, 48, 24) if not dam.is_weak() else (112, 76, 44)
        pygame.draw.rect(
            self.screen,
            mud_color,
            pygame.Rect(dam_x - half_w, wall_top, half_w * 2, wall_h),
            border_radius=max(3, int(round(3 * z))),
        )

        log_tones = ((108, 70, 36), (88, 56, 28), (124, 84, 46))
        log_step = max(5, int(round(7 * z)))
        log_w = max(2, int(round(3 * z)))
        tilt_px = int(round(3 * z))
        for idx, log_y in enumerate(range(wall_top + int(round(3 * z)), wall_top + wall_h - p2, log_step)):
            col = log_tones[idx % len(log_tones)]
            tilt = tilt_px if idx % 2 == 0 else -tilt_px
            x0, x1 = dam_x - half_w - p1, dam_x + half_w + p1
            pygame.draw.line(self.screen, col, (x0, log_y), (x1, log_y + tilt), log_w)
            cut_pt = (x0, log_y) if idx % 2 == 0 else (x1, log_y + tilt)
            pygame.draw.circle(self.screen, (184, 144, 96), cut_pt, max(1, int(round(z))))

        if dam.is_weak() and stage == 'complete':
            seep_step = max(10, int(round(16 * z)))
            for sy in range(wall_top + int(round(8 * z)), wall_top + wall_h - int(round(6 * z)), seep_step):
                pygame.draw.line(self.screen, (78, 148, 232), (dam_x - half_w + p1, sy), (dam_x + half_w + int(round(3 * z)), sy + p2), max(1, int(round(z * 0.9))))

        # Woven center lodge chamber
        lx, ly = dam_x, int(round(dam_y))
        lr = max(6, int(round(dam.radius * (0.72 if stage == 'building' else 1.0) * z)))
        pygame.draw.circle(self.screen, (38, 66, 148), (lx + p2, ly + p2), lr + p2)
        pygame.draw.circle(self.screen, (92, 58, 30), (lx, ly), lr)

        twigs = getattr(dam, 'lodge_twigs', None) or [(i * math.tau / 10.0, 0.9) for i in range(10)]
        twig_w = max(2, int(round(2 * z)))
        for idx, (ang, len_ratio) in enumerate(twigs):
            ex = int(round(lx + math.cos(ang) * lr * len_ratio))
            ey = int(round(ly + math.sin(ang) * lr * len_ratio))
            pygame.draw.line(self.screen, log_tones[idx % len(log_tones)], (lx, ly), (ex, ey), twig_w)

        pygame.draw.circle(self.screen, (122, 82, 46), (lx - p2, ly - p2), max(5, int(round(lr * 0.52))))
        if season == "winter":
            pygame.draw.arc(
                self.screen,
                (236, 244, 248),
                pygame.Rect(lx - lr + p2, ly - lr + p2, (lr - p2) * 2, (lr - p2) * 2),
                0.45,
                2.65,
                max(2, int(round(2 * z))),
            )

        if stage == 'building':
            lbl = self.small_font.render(f"Dam Sticks {sticks_placed}/{sticks_needed}", True, (242, 230, 184))
            self.screen.blit(lbl, lbl.get_rect(center=(lx, wall_top - int(round(10 * z)))))
            return

        # Upstream & downstream underwater tunnel entrances
        up_ex, up_ey = dam.upstream_entrance()
        dn_ex, dn_ey = dam.downstream_entrance()
        ent_r = max(4, int(round(5.5 * z)))
        for ex_w, ey_w in ((up_ex, up_ey), (dn_ex, dn_ey)):
            exs, eys = self._w2si(ex_w, ey_w)
            pygame.draw.circle(self.screen, (24, 52, 118), (exs, eys), ent_r)
            pygame.draw.circle(self.screen, (134, 212, 246), (exs, eys), ent_r, max(1, p1))
            pygame.draw.line(self.screen, (52, 34, 18), (exs, eys), (lx, ly), max(2, p2))

        # Interior chamber view + fellow dam residents when player beaver is inside this dam
        if (
            self.is_player_view()
            and self.player_animal is not None
            and not self.player_animal.dead
            and self.player_animal.species == 'beaver'
            and getattr(self.player_animal, 'in_dam', False)
            and getattr(self.player_animal, 'home_dam', None) is dam
        ):
            inner_r = max(8, int(round(lr * 0.90)))
            pygame.draw.circle(self.screen, (148, 108, 64), (lx, ly), inner_r)
            pygame.draw.circle(self.screen, (176, 134, 84), (lx, ly), max(6, int(round(inner_r * 0.78))))
            pygame.draw.circle(self.screen, (238, 214, 134), (lx, ly), inner_r + p1, max(1, p1))
            # Left (upstream) and right (downstream) underwater portal arcs inside chamber
            for p_ang_x in (-inner_r + 3, inner_r - 3):
                pygame.draw.circle(self.screen, (36, 78, 148), (lx + p_ang_x, ly), max(3, int(round(4.5 * z))))
            insiders = [
                a for a in self.animals
                if not getattr(a, 'dead', True) and a.species == 'beaver'
                and getattr(a, 'in_dam', False) and getattr(a, 'home_dam', None) is dam
            ]
            fem_n = sum(1 for a in insiders if a.gender == 'female')
            male_n = len(insiders) - fem_n
            res_s = self.small_font.render(f"In Chamber: {len(insiders)} ({fem_n}F/{male_n}M) | [WASD] Move  [B] Swim Out", True, (248, 236, 178))
            self.screen.blit(res_s, res_s.get_rect(center=(lx, ly - lr - int(round(12 * z)))))

        # Stored bark/stick cache next to lodge
        stick_vis = min(8, getattr(dam, 'food_stored', 0))
        for i in range(stick_vis):
            sx = lx - lr - int(round(5 * z)) + (i % 2) * p2
            sy = ly - int(round(7 * z)) + i * p2
            pygame.draw.line(self.screen, (132, 92, 52), (sx, sy), (sx + int(round(6 * z)), sy + p2), max(2, int(round(2 * z))))

    def _draw_squirrel_drey(self, drey, player_view, p_x, p_y, vis_outer, z):
        """Draw a realistic woven twig-and-leaf squirrel drey (basic or 10-stick enclosed dome) with upgrades."""
        if getattr(drey, 'dead', False) or getattr(drey.tree, 'dead', True):
            return
        if not self._is_visible(drey.x, drey.y, margin=34):
            return
        dx_s, dy_s = self._w2si(drey.x, drey.y)
        is_encl = bool(getattr(drey, 'is_enclosed', False))
        r_d = max(7, int(round((12.5 if is_encl else (9.5 if drey.is_complete else 7.5)) * z)))
        cy_d = dy_s - int(round(5 * z))
        p1 = max(1, int(round(z)))
        seed_d = (id(drey) % 97) * 0.21
        draw_line = pygame.draw.line
        # Soft drop shadow
        pygame.draw.ellipse(self.screen, (30, 22, 12), (dx_s - r_d + p1, cy_d - int(round(r_d * 0.72)) + p1 * 2, r_d * 2, int(round(r_d * 1.65))))
        # Outer woven bark twigs around dome
        n_dtw = 12 if is_encl else (8 if drey.is_complete else 5)
        twig_cols = ((82, 54, 26), (114, 78, 40), (64, 40, 18))
        for tw_i in range(n_dtw):
            ang_t = seed_d + tw_i * (math.tau / n_dtw)
            tx0 = dx_s + int(round(math.cos(ang_t - 0.65) * r_d * 0.96))
            ty0 = cy_d + int(round(math.sin(ang_t - 0.65) * r_d * 0.88))
            tx1 = dx_s + int(round(math.cos(ang_t + 0.65) * r_d * 1.18))
            ty1 = cy_d + int(round(math.sin(ang_t + 0.65) * r_d * 1.12))
            draw_line(self.screen, twig_cols[tw_i % 3], (tx0, ty0), (tx1, ty1), max(1, int(round(1.6 * z))))
        base_col = (102, 70, 34) if is_encl else ((118, 82, 44) if drey.is_complete else (146, 110, 68))
        pygame.draw.circle(self.screen, base_col, (dx_s, cy_d), r_d)
        pygame.draw.circle(self.screen, (58, 38, 16), (dx_s, cy_d), r_d, p1)
        # Woven exterior leaf clusters
        is_pine = getattr(drey.tree, 'tree_type', 'oak') == 'pine'
        leaf_ext = (52, 112, 52) if is_pine else ((152, 104, 38) if self.world.season == "fall" else (96, 134, 48))
        for li in range(5 if is_encl else 3):
            la = seed_d + li * (math.tau / 5.0)
            lx_p = dx_s + int(round(math.cos(la) * r_d * 0.56))
            ly_p = cy_d + int(round(math.sin(la) * r_d * 0.52))
            pygame.draw.circle(self.screen, leaf_ext, (lx_p, ly_p), max(2, int(round(r_d * 0.28))))
        d_peb = getattr(drey, 'pebbles', 0)
        d_mud = getattr(drey, 'mud', 0)
        d_grs = getattr(drey, 'grass', 0)
        if d_mud >= 1:
            lw_m = max(2, min(4, 1 + d_mud // 3))
            pygame.draw.circle(self.screen, (96, 74, 52), (dx_s, cy_d), max(4, r_d - p1), lw_m)
        if getattr(drey, 'fur_ticks', 0) > 0:
            pygame.draw.circle(self.screen, (236, 224, 202), (dx_s, cy_d), max(3, int(round(r_d * 0.44))))
        elif d_grs >= 1:
            gr_frac = min(1.0, d_grs / float(config.NEST_DREY_MAX_GRASS))
            leaf_col = (54, 122, 56) if is_pine else (118, 152, 58)
            pygame.draw.circle(self.screen, leaf_col, (dx_s, cy_d - p1), max(3, int(round(r_d * (0.32 + 0.30 * gr_frac)))))
        # Side dark entrance hole (when enclosed) or inner nest cup shadow
        if is_encl:
            hx_d = dx_s + int(round(r_d * 0.34))
            hy_d = cy_d + p1
            pygame.draw.circle(self.screen, (24, 14, 6), (hx_d, hy_d), max(2, int(round(r_d * 0.28))))
        elif drey.is_complete:
            pygame.draw.circle(self.screen, (42, 26, 12), (dx_s, cy_d), max(3, int(round(r_d * 0.40))))
        if getattr(drey, 'thorns', 0) >= 1:
            sp_d = max(2, int(round(3.0 * z)))
            for ti in range(min(5, drey.thorns)):
                ang = seed_d + ti * (math.tau / 5.0)
                tx0 = dx_s + int(round(math.cos(ang) * r_d * 0.88))
                ty0 = cy_d + int(round(math.sin(ang) * r_d * 0.88))
                draw_line(self.screen, (152, 42, 56), (tx0, ty0), (tx0 + int(round(math.cos(ang) * sp_d)), ty0 + int(round(math.sin(ang) * sp_d))), p1)
        if d_peb >= 1:
            peb_vis = min(6, (d_peb + 1) // 2)
            pr = max(1, int(round(1.6 * z)))
            for pi in range(peb_vis):
                ang = pi * (math.tau / float(peb_vis))
                pygame.draw.circle(self.screen, (158, 166, 176), (dx_s + int(round(math.cos(ang) * r_d * 0.85)), cy_d + int(round(math.sin(ang) * r_d * 0.85))), pr)
        show_tag = (not player_view) or (
            self.player_animal is not None
            and not self.player_animal.dead
            and self.player_animal.species == 'squirrel'
            and math.hypot(drey.x - p_x, drey.y - p_y) <= vis_outer
            and (drey.is_owner(self.player_animal) or getattr(self.player_animal, 'in_tree', None) is drey.tree)
        )
        if show_tag:
            is_own = (self.player_animal is not None and drey.is_owner(self.player_animal))
            if not drey.is_complete:
                lbl = f"Drey {drey.sticks_placed}/{drey.sticks_needed}"
            elif getattr(drey, 'is_fake', False) and (is_own or not player_view):
                lbl = "Fake Drey"
            else:
                tags = []
                if is_encl:
                    tags.append("Enclosed")
                if d_peb > 0:
                    tags.append(f"Rk{d_peb}")
                if d_mud > 0:
                    tags.append(f"Md{d_mud}")
                if d_grs > 0:
                    tags.append(f"Gr{d_grs}")
                if getattr(drey, 'thorns', 0) > 0:
                    tags.append(f"Th{drey.thorns}")
                if getattr(drey, 'fur_ticks', 0) > 0:
                    tags.append("Fur")
                base_lbl = f"Drey {drey.sticks_placed}/{drey.max_sticks}" if drey.sticks_placed < drey.max_sticks else "Drey"
                lbl = f"{base_lbl} ({'/'.join(tags)})" if tags else base_lbl
            col_t = (242, 234, 164) if is_encl else ((212, 236, 178) if not getattr(drey, 'is_fake', False) else (238, 178, 128))
            dt = self.small_font.render(lbl, True, col_t)
            self.screen.blit(dt, dt.get_rect(center=(dx_s, dy_s - int(round(20 * z)))))

    def _draw_tree(self, tree):
        """Legacy helper calling both ground and canopy passes."""
        self._draw_tree_ground(tree)
        self._draw_tree_canopy(tree, alpha=255)

    def _draw_tree_ground(self, tree):
        """Draw ground nuts, trunk base, and beaver gnaw notch before ground animals."""
        z = self.render_zoom
        cx, cy = self._w2si(tree.x, tree.y)
        n_count = tree.nut_count
        if n_count > 0:
            offs = tree.nut_offsets
            t_type = tree.tree_type
            lim_n = min(n_count, len(offs))
            for i in range(lim_n):
                ox, oy = offs[i]
                self._draw_nut_at(cx + int(round(ox * z)), cy + int(round(oy * z)), t_type)
        r = float(tree.radius) * z
        trunk_r = max(4, int(round(r * 0.38)))
        pygame.draw.circle(self.screen, (58, 36, 20), (cx + max(1, int(round(z))), cy + max(1, int(round(z)))), trunk_r)
        pygame.draw.circle(self.screen, (88, 56, 32), (cx, cy), trunk_r)
        gnaw = tree.beaver_gnaw
        if gnaw > 0.08:
            notch_r = max(2, int(round((4 + gnaw * 5) * z)))
            pygame.draw.circle(self.screen, (194, 154, 102), (int(round(cx + r - 3 * z)), cy), notch_r)
        if tree.has_squirrel_cache:
            pa = self.player_animal
            is_sq_player = (self.is_player_view() and pa is not None and not pa.dead and pa.species == 'squirrel')
            cache_visible = (not is_sq_player) or (getattr(pa, 'in_tree', None) is tree) or (hasattr(tree, 'is_cache_known_by') and tree.is_cache_known_by(pa))
            if cache_visible:
                hx = cx - max(2, int(round(trunk_r * 0.35)))
                hy = cy + max(2, int(round(trunk_r * 0.25)))
                hr = max(3, int(round(4.2 * z)))
                pygame.draw.circle(self.screen, (54, 34, 16), (hx, hy), hr + 1)
                pygame.draw.circle(self.screen, (18, 10, 4), (hx, hy), hr)
                cf = getattr(tree, 'cached_food', ())
                for ci in range(min(6, len(cf))):
                    ang_c = ci * (math.tau / 6.0)
                    nx_c = hx + int(round(math.cos(ang_c) * (hr * 0.55)))
                    ny_c = hy + int(round(math.sin(ang_c) * (hr * 0.55)))
                    pygame.draw.circle(self.screen, (212, 168, 92), (nx_c, ny_c), max(1, int(round(1.2 * z))))
                if (
                    is_sq_player
                    and (
                        getattr(pa, 'in_tree', None) is tree
                        or math.hypot(tree.x - pa.x, tree.y - pa.y) <= tree.radius + 45.0
                    )
                ):
                    is_own_c = tree.is_cache_owner(pa) if hasattr(tree, 'is_cache_owner') else False
                    in_c = getattr(pa, 'in_tree_cache', False) and getattr(pa, 'in_tree', None) is tree
                    is_decoy = getattr(tree, 'cache_is_decoy', False)
                    c_col = (248, 224, 128) if in_c else ((238, 176, 114) if is_decoy else ((166, 232, 134) if is_own_c else (238, 148, 96)))
                    pygame.draw.circle(self.screen, c_col, (hx, hy), hr + max(2, int(round(2.5 * z))), max(1, int(round(z))))
                    if is_decoy:
                        c_txt = "Decoy Cache"
                    elif in_c:
                        dry_t = "Lined" if getattr(tree, 'cache_wall_lining', 0.0) >= 0.30 else ("Damp" if getattr(tree, 'cache_dampness', 0.0) >= 0.35 else "Unlined")
                        c_txt = f"Inside Cache ({len(cf)}/{config.SQUIRREL_TREE_CACHE_MAX_FOOD}, {dry_t})"
                    else:
                        c_txt = f"Cache {len(cf)}/{config.SQUIRREL_TREE_CACHE_MAX_FOOD}"
                    ct = self.small_font.render(c_txt, True, c_col)
                    self.screen.blit(ct, ct.get_rect(center=(cx, cy + trunk_r + int(round(12 * z)))))

    def _get_cached_canopy_surface(self, tree, season, z, alpha):
        """Return a cached SRCALPHA surface for opaque or translucent tree canopies."""
        if self._canopy_cache_season != season or len(self._tree_canopy_cache) > 160:
            self._tree_canopy_cache.clear()
            self._canopy_cache_season = season
        t_type = getattr(tree, 'tree_type', 'oak')
        has_fol = tree.food_count > 0
        r_bucket = max(12, int(round(tree.radius / 2.0) * 2))
        z_bucket = round(z, 1)
        var_idx = getattr(tree, 'visual_seed', 0) % 4
        tint_key = getattr(tree, 'fall_tint', (206, 118, 36)) if (season == "fall" and t_type == 'oak') else None
        a_bucket = max(60, min(255, int(round(alpha / 10.0) * 10)))
        is_mega = tree.is_mega
        is_multi = getattr(tree, 'levels', 1) >= 2
        p_cur = self.player_animal if (is_multi and self.is_player_view()) else None
        mega_lvl = (
            getattr(p_cur, 'tree_level', 1)
            if (p_cur is not None and (getattr(p_cur, 'in_tree', None) is tree or getattr(p_cur, 'climbing_tree', None) is tree))
            else 0
        )
        key = (t_type, season, has_fol, r_bucket, z_bucket, var_idx, tint_key, a_bucket, is_multi, mega_lvl)
        cached = self._tree_canopy_cache.get(key)
        if cached is not None:
            return cached

        r = float(r_bucket) * z_bucket
        half = max(12, int(math.ceil(r * 1.35)) + 4)
        side = half * 2
        surf = pygame.Surface((side, side), pygame.SRCALPHA)
        cx, cy = half, half
        base_rot = (var_idx * 0.65)
        if t_type == 'pine':
            if has_fol:
                palettes = ((16, 68, 34), (24, 96, 46), (42, 128, 62))
            else:
                palettes = ((92, 76, 48), (112, 92, 58), (132, 108, 70))
            tiers = (
                (10, r * 1.24, r * 0.68, base_rot, palettes[0]),
                (8, r * 0.88, r * 0.48, base_rot + 0.22, palettes[1]),
                (6, r * 0.52, r * 0.28, base_rot + 0.48, palettes[2]),
            )
            snow_r = max(2, int(round(2 * z_bucket)))
            for points, outer_r, inner_r, rot, col in tiers:
                poly = []
                total = points * 2
                for i in range(total):
                    ang = rot + (i / total) * math.tau
                    rad = outer_r if i % 2 == 0 else inner_r
                    poly.append((int(round(cx + math.cos(ang) * rad)), int(round(cy + math.sin(ang) * rad))))
                pygame.draw.polygon(surf, (*col, a_bucket), poly)
                if season == "winter" and points in (8, 6):
                    for i in range(0, total, 2):
                        if i % 4 == 0:
                            pygame.draw.circle(surf, (236, 245, 250, a_bucket), poly[i], snow_r)
        else:
            if season == "fall":
                mid_c = tint_key or (206, 118, 36)
                dark_c = self._shade(mid_c, -42)
                light_c = self._shade(mid_c, 34)
            elif season == "spring":
                dark_c, mid_c, light_c = (28, 106, 36), (48, 146, 54), (82, 182, 82)
            else:
                dark_c, mid_c, light_c = (16, 78, 22), (28, 112, 34), (58, 148, 56)
            lobes = []
            for i in range(6):
                ang = base_rot + i * (math.tau / 6.0)
                dist = r * (0.48 if i % 2 == 0 else 0.58)
                lobes.append((int(round(cx + math.cos(ang) * dist)), int(round(cy + math.sin(ang) * dist))))
            for lx, ly in lobes:
                pygame.draw.circle(surf, (*dark_c, a_bucket), (lx, ly), max(5, int(round(r * 0.62))))
            pygame.draw.circle(surf, (*mid_c, a_bucket), (cx, cy), max(6, int(round(r * 0.82))))
            for lx, ly in lobes:
                pygame.draw.circle(surf, (*mid_c, a_bucket), ((cx + lx) // 2, (cy + ly) // 2), max(4, int(round(r * 0.52))))
            pygame.draw.circle(surf, (*light_c, a_bucket), (cx - max(2, int(r * 0.25)), cy - max(2, int(r * 0.25))), max(4, int(round(r * 0.45))))
            if z_bucket > 1.05:
                hi2_c = self._shade(light_c, 16)
                pygame.draw.circle(surf, (*hi2_c, a_bucket), (cx - max(2, int(r * 0.34)), cy - max(2, int(r * 0.34))), max(3, int(round(r * 0.22))))

        if is_mega:
            # Keep ancient mega-tree inner core opaque & tint outer elevation ring by climbed level
            core_col = (24, 92, 42) if t_type == 'pine' else ((184, 108, 32) if season == 'fall' else (28, 108, 36))
            pygame.draw.circle(surf, (*core_col, 255), (cx, cy), max(8, int(round(r * 0.56))))
            ring_cols = {
                1: (238, 178, 72, 138),
                2: (102, 224, 176, 138),
                3: (248, 232, 118, 165),
            }
            out_col = ring_cols.get(mega_lvl, (152, 212, 136, 95))
            pygame.draw.circle(surf, out_col, (cx, cy), max(10, int(round(r * 1.12))), max(3, int(round(5 * z_bucket))))
            pygame.draw.circle(surf, (*core_col, 255), (cx, cy), max(6, int(round(r * 0.42))))
        elif is_multi:
            out_col = (242, 224, 118, 145) if mega_lvl >= 2 else ((218, 168, 74, 130) if mega_lvl == 1 else (142, 204, 128, 78))
            pygame.draw.circle(surf, out_col, (cx, cy), max(8, int(round(r * 1.08))), max(2, int(round(3 * z_bucket))))

        if pygame.display.get_surface() is not None:
            surf = surf.convert_alpha()
        self._tree_canopy_cache[key] = (surf, half)
        return (surf, half)

    def _draw_tree_canopy(self, tree, alpha=255):
        """Draw the leafy pine/oak canopy layer (cached) or bare winter oak branches above ground animals."""
        z = self.render_zoom
        cx, cy = self._w2si(tree.x, tree.y)
        r = float(tree.radius) * z
        season = self.world.season
        if tree.tree_type == 'pine' or tree.has_leaves(season):
            surf, half = self._get_cached_canopy_surface(tree, season, z, alpha)
            self.screen.blit(surf, (cx - half, cy - half))
        else:
            b_key = round(r, 1)
            b_cached = getattr(tree, '_bare_offsets', None)
            if b_cached is not None and b_cached[0] == b_key:
                branches = b_cached[1]
            else:
                base_ang = getattr(tree, 'canopy_angle', 0.0)
                b_list = []
                for i in range(5):
                    ang = base_ang + i * (math.tau / 5.0)
                    ca, sa = math.cos(ang), math.sin(ang)
                    mx = int(round(ca * r * 0.62))
                    my = int(round(sa * r * 0.62))
                    ex = int(round(ca * r * 1.04))
                    ey = int(round(sa * r * 1.04))
                    t1x = mx + int(round(math.cos(ang - 0.42) * r * 0.52))
                    t1y = my + int(round(math.sin(ang - 0.42) * r * 0.52))
                    t2x = mx + int(round(math.cos(ang + 0.42) * r * 0.52))
                    t2y = my + int(round(math.sin(ang + 0.42) * r * 0.52))
                    b_list.append((mx, my, ex, ey, t1x, t1y, t2x, t2y))
                branches = tuple(b_list)
                tree._bare_offsets = (b_key, branches)

            trunk_c = (82, 54, 32)
            branch_c = (98, 66, 38)
            w_trunk = max(3, int(round(3 * z)))
            w_branch = max(2, int(round(2 * z)))
            w_twig = max(1, int(round(1.1 * z)))
            p1 = max(1, int(round(z)))
            draw_line = pygame.draw.line
            screen = self.screen
            is_winter = (season == "winter")
            c_center = (cx, cy)
            for mx, my, ex, ey, t1x, t1y, t2x, t2y in branches:
                mid_pt = (cx + mx, cy + my)
                draw_line(screen, trunk_c, c_center, mid_pt, w_trunk)
                draw_line(screen, branch_c, mid_pt, (cx + ex, cy + ey), w_branch)
                draw_line(screen, branch_c, mid_pt, (cx + t1x, cy + t1y), w_twig)
                draw_line(screen, branch_c, mid_pt, (cx + t2x, cy + t2y), w_twig)
                if is_winter:
                    draw_line(screen, (232, 240, 246), (cx, cy - p1), (cx + mx, cy + my - p1), w_twig)

    def _draw_bear(self, a, color, r):
        """Draw a heavy-bodied bear with stubby tail, broad head, muzzle, and rounded ears."""
        heading = self._animal_heading(a)
        fx, fy = math.cos(heading), math.sin(heading)
        px, py = -fy, fx
        r = max(4.0, float(r))
        cx, cy = self._w2s(a.x, a.y)
        chonk = self._chonk_factor(a)

        # Stubby rounded bear tail behind
        tail_pt = self._local_pt(cx, cy, fx, fy, px, py, -r * 1.18, 0)
        pygame.draw.circle(self.screen, self._shade(color, -18), tail_pt, max(2, int(round(r * 0.28))))

        # Heavy broad torso & dark shoulder saddle
        self._draw_oriented_oval(self.screen, color, cx, cy, fx, fy, px, py,
                                 -r * 0.05, 0, r * 1.20 * (1.0 + (chonk - 1.0) * 0.16), r * 0.90 * chonk)
        self._draw_oriented_oval(self.screen, self._shade(color, -16), cx, cy, fx, fy, px, py,
                                 r * 0.28, 0, r * 0.45, r * 0.62 * min(1.15, chonk))

        # Broad rounded head, tan muzzle, and dark nose
        head_pt = self._local_pt(cx, cy, fx, fy, px, py, r * 0.92, 0)
        muzzle_pt = self._local_pt(cx, cy, fx, fy, px, py, r * 1.32, 0)
        nose_pt = self._local_pt(cx, cy, fx, fy, px, py, r * 1.54, 0)
        pygame.draw.circle(self.screen, self._shade(color, 8), head_pt, max(3, int(round(r * 0.58))))
        pygame.draw.circle(self.screen, self._shade(color, 34), muzzle_pt, max(2, int(round(r * 0.30))))
        pygame.draw.circle(self.screen, (28, 18, 14), nose_pt, max(1, int(round(r * 0.16))))

        # Two rounded bear ears
        ear_outer = self._shade(color, -22)
        ear_inner = self._shade(color, 18)
        for sign in (-1, 1):
            ear_pt = self._local_pt(cx, cy, fx, fy, px, py, r * 0.76, sign * r * 0.56)
            pygame.draw.circle(self.screen, ear_outer, ear_pt, max(2, int(round(r * 0.24))))
            pygame.draw.circle(self.screen, ear_inner, ear_pt, max(1, int(round(r * 0.12))))
            if r >= 13.0:
                eye_pt = self._local_pt(cx, cy, fx, fy, px, py, r * 1.14, sign * r * 0.22)
                pygame.draw.circle(self.screen, (22, 16, 14), eye_pt, max(1, int(round(r * 0.09))))

    def _draw_house_cat(self, a, color, r):
        """Draw the invincible fluffy ginger house cat from tiny skinny (0.4x) up to ginormous (6.7x)."""
        heading = self._animal_heading(a)
        fx, fy = math.cos(heading), math.sin(heading)
        px, py = -fy, fx
        z = self.render_zoom
        base_r = max(5.0, float(getattr(a, 'base_radius', 10.0))) * z
        fat = max(0.35, float(getattr(a, 'fat_scale', 1.0)))
        if fat >= 1.0:
            body_len = base_r * 1.24 * (1.0 + (fat - 1.0) * 0.85)
            body_wid = base_r * 1.18 * (1.0 + (fat - 1.0) * 1.08)
            head_r = base_r * (1.0 + (fat - 1.0) * 0.25)
        else:
            body_len = base_r * 1.24 * (0.55 + 0.45 * fat)
            body_wid = base_r * 1.18 * (0.18 + 0.82 * fat)
            head_r = base_r * (0.48 + 0.52 * fat)
        cx, cy = self._w2s(a.x, a.y)

        # Fluffy swaying plumed tail behind
        sway = math.sin(a.tick_count * 0.10) * 0.22
        tail_root = self._local_pt(cx, cy, fx, fy, px, py, -body_len * 0.88, 0)
        tail_mid = self._local_pt(cx, cy, fx, fy, px, py, -body_len * 0.88 - head_r * 0.45, sway * head_r * 0.9)
        tail_tip = self._local_pt(cx, cy, fx, fy, px, py, -body_len * 0.88 - head_r * 0.98, sway * head_r * 1.65)
        pygame.draw.line(self.screen, self._shade(color, -18), tail_root, tail_mid, max(2, int(round(head_r * 0.48))))
        pygame.draw.line(self.screen, self._shade(color, 10), tail_mid, tail_tip, max(2, int(round(head_r * 0.54))))
        pygame.draw.circle(self.screen, (250, 238, 216), tail_tip, max(1, int(round(head_r * 0.30))))

        # Scalloped fluffy fur puffs & scaled torso orb (tiny skinny <-> ginormous)
        puff_c = self._shade(color, 14)
        puff_count = 16 if fat > 3.2 else (12 if fat > 1.8 else (6 if fat < 0.75 else 8))
        puff_r = max(1, int(round(min(head_r * 0.65, body_wid * 0.34))))
        for ang_i in range(puff_count):
            ang = ang_i * (math.tau / puff_count)
            p_pt = self._local_pt(
                cx, cy, fx, fy, px, py,
                math.cos(ang) * body_len * 0.82 - body_len * 0.06,
                math.sin(ang) * body_wid * 0.88,
            )
            pygame.draw.circle(self.screen, puff_c, p_pt, puff_r)

        self._draw_oriented_oval(
            self.screen, color, cx, cy, fx, fy, px, py,
            -body_len * 0.06, 0, max(2.0, body_len), max(2.0, body_wid),
        )
        # Soft cream belly/chest fluff + ginger tabby back stripes
        self._draw_oriented_oval(
            self.screen, (248, 236, 214), cx, cy, fx, fy, px, py,
            body_len * 0.24, 0, max(1.5, body_len * 0.48), max(1.5, body_wid * 0.62),
        )
        stripe_c = self._shade(color, -38)
        stripe_w = max(1, int(round((2 + (fat - 1.0) * 0.45) * z)))
        for frac in (-0.42, -0.10, 0.22):
            off = body_len * frac
            half_span = body_wid * 0.62 * math.sqrt(max(0.1, 1.0 - frac * frac))
            s0 = self._local_pt(cx, cy, fx, fy, px, py, off, -half_span)
            s1 = self._local_pt(cx, cy, fx, fy, px, py, off, half_span)
            pygame.draw.line(self.screen, stripe_c, s0, s1, stripe_w)

        # Round fluffy head perched at the front
        head_x = body_len * 0.78
        head_pt = self._local_pt(cx, cy, fx, fy, px, py, head_x, 0)
        pygame.draw.circle(self.screen, self._shade(color, 10), head_pt, max(3, int(round(head_r * 0.66))))
        for sign in (-1, 1):
            cheek_pt = self._local_pt(cx, cy, fx, fy, px, py, head_x, sign * head_r * 0.46)
            pygame.draw.circle(self.screen, (250, 238, 218), cheek_pt, max(1, int(round(head_r * 0.30))))

        # Pointed triangular cat ears with pink inner ears
        for sign in (-1, 1):
            e_base1 = self._local_pt(cx, cy, fx, fy, px, py, head_x - head_r * 0.24, sign * head_r * 0.28)
            e_base2 = self._local_pt(cx, cy, fx, fy, px, py, head_x + head_r * 0.06, sign * head_r * 0.48)
            e_tip = self._local_pt(cx, cy, fx, fy, px, py, head_x - head_r * 0.26, sign * head_r * 0.86)
            pygame.draw.polygon(self.screen, self._shade(color, -22), [e_base1, e_base2, e_tip])
            in_tip = self._local_pt(cx, cy, fx, fy, px, py, head_x - head_r * 0.20, sign * head_r * 0.72)
            pygame.draw.polygon(self.screen, (242, 162, 178), [e_base1, e_base2, in_tip])

        # Bright green cat eyes, pink nose & whiskers
        whisk_w = max(1, int(round(z * 0.85)))
        for sign in (-1, 1):
            eye_pt = self._local_pt(cx, cy, fx, fy, px, py, head_x + head_r * 0.28, sign * head_r * 0.24)
            eye_r = max(1, int(round(head_r * 0.16)))
            pygame.draw.circle(self.screen, (92, 208, 104), eye_pt, eye_r)
            pygame.draw.circle(self.screen, (18, 22, 18), eye_pt, max(1, eye_r // 2))
            for w_off in (-0.12, 0.12):
                w0 = self._local_pt(cx, cy, fx, fy, px, py, head_x + head_r * 0.36, sign * head_r * 0.24)
                w1 = self._local_pt(cx, cy, fx, fy, px, py, head_x + head_r * (0.40 + w_off), sign * head_r * 0.78)
                pygame.draw.line(self.screen, (252, 248, 240), w0, w1, whisk_w)
        nose_pt = self._local_pt(cx, cy, fx, fy, px, py, head_x + head_r * 0.50, 0)
        pygame.draw.circle(self.screen, (242, 134, 152), nose_pt, max(1, int(round(head_r * 0.15))))

        # Self-conscious sweat drop when slimming down after being judged
        if getattr(a, 'self_conscious', False):
            sdx = head_pt[0] + max(4, int(round(head_r * 0.65)))
            sdy = head_pt[1] - max(4, int(round(head_r * 0.55)))
            dr = max(3, int(round(3 * z)))
            pygame.draw.circle(self.screen, (124, 206, 250), (sdx, sdy), dr)
            pygame.draw.polygon(self.screen, (124, 206, 250), [(sdx - dr, sdy), (sdx + dr, sdy), (sdx, sdy - int(round(5 * z)))])

    def _draw_bear_cat(self, a, color, r):
        """Draw a hybrid Bear-Cat: fluffy chonky bear body with striped cat tail, tufted ears, and whiskers."""
        heading = self._animal_heading(a)
        fx, fy = math.cos(heading), math.sin(heading)
        px, py = -fy, fx
        r = max(4.0, float(r))
        cx, cy = self._w2s(a.x, a.y)

        # Thick fluffy striped cat-bear tail behind
        tail_root = self._local_pt(cx, cy, fx, fy, px, py, -r * 1.05, 0)
        tail_tip = self._local_pt(cx, cy, fx, fy, px, py, -r * 1.78, math.sin(a.tick_count * 0.08) * r * 0.45)
        pygame.draw.line(self.screen, self._shade(color, -20), tail_root, tail_tip, max(3, int(round(r * 0.44))))
        pygame.draw.circle(self.screen, (238, 210, 172), tail_tip, max(2, int(round(r * 0.24))))

        # Fluffy chonky hybrid torso with ginger-brown shoulder saddle and tabby markings
        for ang_i in range(6):
            ang = ang_i * (math.tau / 6.0)
            p_pt = self._local_pt(cx, cy, fx, fy, px, py, math.cos(ang) * r * 0.90, math.sin(ang) * r * 0.95)
            pygame.draw.circle(self.screen, self._shade(color, 12), p_pt, max(2, int(round(r * 0.36))))
        self._draw_oriented_oval(self.screen, color, cx, cy, fx, fy, px, py, -r * 0.04, 0, r * 1.22, r * 1.04)
        self._draw_oriented_oval(self.screen, (238, 214, 178), cx, cy, fx, fy, px, py, r * 0.34, 0, r * 0.46, r * 0.58)
        stripe_w = max(2, int(round(r * 0.16)))
        for off in (-r * 0.45, 0.0):
            s0 = self._local_pt(cx, cy, fx, fy, px, py, off, -r * 0.64)
            s1 = self._local_pt(cx, cy, fx, fy, px, py, off, r * 0.64)
            pygame.draw.line(self.screen, self._shade(color, -34), s0, s1, stripe_w)

        # Broad hybrid bear-cat head, muzzle, nose, green-gold eyes & whiskers
        head_pt = self._local_pt(cx, cy, fx, fy, px, py, r * 0.90, 0)
        muzzle_pt = self._local_pt(cx, cy, fx, fy, px, py, r * 1.28, 0)
        nose_pt = self._local_pt(cx, cy, fx, fy, px, py, r * 1.46, 0)
        pygame.draw.circle(self.screen, self._shade(color, 10), head_pt, max(3, int(round(r * 0.60))))
        pygame.draw.circle(self.screen, (238, 210, 170), muzzle_pt, max(2, int(round(r * 0.30))))
        pygame.draw.circle(self.screen, (186, 84, 106), nose_pt, max(1, int(round(r * 0.16))))

        whisk_w = max(1, int(round(r * 0.08)))
        for sign in (-1, 1):
            # Rounded bear ear base + pointed cat ear tuft
            e_pt = self._local_pt(cx, cy, fx, fy, px, py, r * 0.76, sign * r * 0.56)
            e_tip = self._local_pt(cx, cy, fx, fy, px, py, r * 0.64, sign * r * 0.86)
            pygame.draw.circle(self.screen, self._shade(color, -22), e_pt, max(2, int(round(r * 0.25))))
            pygame.draw.polygon(self.screen, self._shade(color, -18), [
                self._local_pt(cx, cy, fx, fy, px, py, r * 0.64, sign * r * 0.44),
                self._local_pt(cx, cy, fx, fy, px, py, r * 0.90, sign * r * 0.52),
                e_tip,
            ])
            pygame.draw.circle(self.screen, (236, 162, 174), e_pt, max(1, int(round(r * 0.12))))
            eye_pt = self._local_pt(cx, cy, fx, fy, px, py, r * 1.14, sign * r * 0.23)
            eye_r = max(1, int(round(r * 0.14)))
            pygame.draw.circle(self.screen, (218, 198, 76), eye_pt, eye_r)
            if eye_r >= 2:
                pygame.draw.circle(self.screen, (18, 20, 16), eye_pt, max(1, eye_r // 2))
            w0 = self._local_pt(cx, cy, fx, fy, px, py, r * 1.24, sign * r * 0.26)
            w1 = self._local_pt(cx, cy, fx, fy, px, py, r * 1.26, sign * r * 0.74)
            pygame.draw.line(self.screen, (246, 240, 228), w0, w1, whisk_w)

    def _draw_breeding_hearts(self, a, sx, sy, radius):
        """Draw bright-red hearts floating and swaying upward around a breeding animal."""
        z = self.render_zoom
        dur = max(1, int(getattr(a, 'breed_heart_duration', 150)))
        elapsed = max(0, dur - int(getattr(a, 'breed_heart_timer', 0)))
        spread_x = max(7.0 * z, float(radius) * 0.95)
        hr = max(3, int(round(3 * z)))
        for i, base_ox in enumerate((-spread_x, 0.0, spread_x)):
            phase = ((elapsed + i * 18) % 54) / 54.0
            sway = math.sin(phase * math.tau + i * 1.4) * 4.2 * z
            hx = int(round(sx + base_ox + sway))
            hy = int(round(sy - max(4.0 * z, float(radius)) * 0.7 - phase * 26.0 * z))
            pygame.draw.circle(self.screen, (226, 28, 46), (hx - hr, hy), hr)
            pygame.draw.circle(self.screen, (226, 28, 46), (hx + hr, hy), hr)
            pygame.draw.polygon(
                self.screen,
                (226, 28, 46),
                [(hx - hr * 2, hy + max(1, hr // 3)), (hx + hr * 2, hy + max(1, hr // 3)), (hx, hy + hr * 2 + max(2, int(round(2 * z))))],
            )
            pygame.draw.circle(self.screen, (255, 138, 150), (hx - hr, hy - max(1, hr // 3)), max(1, hr // 3))

    def _draw_minimap(self):
        """Draw Large World biome minimap with river, dam, trees, and camera viewport box."""
        r = self.minimap_rect
        self.screen.blit(self._minimap_frame, (r.x - 4, r.y - 4))

        season = self.world.season
        dams = [d for d in getattr(self.world, 'beaver_dams', ()) if not getattr(d, 'dead', False)]
        sx = r.w / max(1, config.SCREEN_WIDTH)
        sy = r.h / max(1, config.SCREEN_HEIGHT)
        mk_key = (season, getattr(self.world.river, '_lut_version', 0), len(self.world.trees), len(dams))
        if mk_key != self._minimap_static_key or self._minimap_static_surf is None:
            mini = self._minimap_surfaces.get(season)
            if mini is None:
                biome_surf = self._get_biome_surface(season)
                mini = pygame.transform.smoothscale(biome_surf, (r.w, r.h))
                if pygame.display.get_surface() is not None:
                    mini = mini.convert()
                self._minimap_surfaces[season] = mini
            m_comp = mini.copy()
            if dams:
                n_seg = 24
                top_pts = []
                bot_pts = []
                for si in range(n_seg + 1):
                    wx = (si / n_seg) * config.SCREEN_WIDTH
                    ty, by = self.world.river.bounds_at(wx)
                    px_m = int(round(wx * sx))
                    top_pts.append((px_m, int(round(ty * sy))))
                    bot_pts.append((px_m, int(round(by * sy))))
                poly = top_pts + list(reversed(bot_pts))
                if len(poly) >= 3:
                    pygame.draw.polygon(m_comp, config.C_RIVER, poly)
                for d in dams:
                    dx_m = int(round(d.x * sx))
                    dy_m = int(round(d.y * sy))
                    col_d = (186, 138, 72) if getattr(d, 'stage', 'complete') == 'complete' else (164, 168, 174)
                    pygame.draw.circle(m_comp, col_d, (dx_m, dy_m), 3)
            else:
                ry = int(round(self.world.river.y * sy))
                rh = max(2, int(round(self.world.river.h * sy)))
                pygame.draw.rect(m_comp, config.C_RIVER, (0, ry, r.w, rh))
            for wh in self.world.water_holes:
                wx = int(round(wh.x * sx))
                wy = int(round(wh.y * sy))
                wh_col = (58, 140, 114) if getattr(wh, 'is_swamp', False) else (110, 210, 250)
                pygame.draw.circle(m_comp, wh_col, (wx, wy), 2)
            for tree in self.world.trees:
                tx = int(round(tree.x * sx))
                ty = int(round(tree.y * sy))
                t_col = (20, 74, 34) if getattr(tree, 'tree_type', 'oak') == 'pine' else (48, 114, 40)
                pygame.draw.circle(m_comp, t_col, (tx, ty), 1)
            self._minimap_static_surf = m_comp
            self._minimap_static_key = mk_key
        self.screen.blit(self._minimap_static_surf, r.topleft)

        # Viewport rectangle
        vx = int(round(r.x + self.camera_x * sx))
        vy = int(round(r.y + self.camera_y * sy))
        vw = max(6, int(round(config.VIEW_WIDTH * sx)))
        vh = max(6, int(round(config.VIEW_HEIGHT * sy)))
        pygame.draw.rect(self.screen, (255, 255, 255), (vx, vy, vw, vh), 2)
        pygame.draw.rect(self.screen, (210, 224, 212), r, 1)

        biome_labels = {
            "oak_forest": "Oak Forest",
            "pine_forest": "Pine Forest",
            "mixed_forest": "Mixed Forest",
            "grassland": "Grasslands",
            "swamp": "Swamp",
        }
        center_b = self.world.get_biome(
            self.camera_x + config.VIEW_WIDTH * 0.5,
            self.camera_y + config.VIEW_HEIGHT * 0.5,
        )
        b_text = biome_labels.get(center_b, "Wilderness")
        if b_text != self._minimap_biome_cache[0] or self._minimap_biome_cache[1] is None:
            self._minimap_biome_cache = (
                b_text,
                self.small_font.render(f"Biome: {b_text}", True, (240, 248, 240)),
            )
        self.screen.blit(self._minimap_biome_cache[1], (r.x, r.bottom + 4))
        self.screen.blit(self._minimap_hint_surf, (r.x, r.bottom + 21))

    def _draw_player_ui(self):
        """Draw stats HUD, contextual prompts, controls hint, and death screen in Player Mode."""
        p = self.player_animal
        if p is None:
            return

        extra_rows = 2 if p.species in ('rabbit', 'fox', 'sparrow', 'hawk', 'vulture', 'snake', 'beaver') else 1
        base_hud_h = 198 if (p.species == 'fish' and not getattr(self.world.river, 'has_end_lakes', False)) else 250
        panel_h = base_hud_h + extra_rows * 19
        if self._player_hud_panel is None or self._player_hud_size != (294, panel_h):
            self._player_hud_size = (294, panel_h)
            self._player_hud_panel = pygame.Surface((294, panel_h), pygame.SRCALPHA)
            self._player_hud_panel.fill((14, 20, 16, 208))
            pygame.draw.rect(self._player_hud_panel, (92, 146, 102, 220), (0, 0, 294, panel_h), 2, border_radius=10)
        self.screen.blit(self._player_hud_panel, (12, 12))

        season_s = self.world.season.capitalize()
        time_s = self.world.get_time_of_day().capitalize()
        day_n = self.world.get_day_number()
        year_n = getattr(self.world, 'year', 1)
        g_label = p.gender.capitalize()
        sp_title = p.species.capitalize()
        header = self.font.render(f"{sp_title} ({g_label})", True, (242, 248, 226))
        self.screen.blit(header, (24, 20))

        # Top-of-screen Year banner (shifts cleanly below transient action toasts)
        year_banner_txt = f"Year {year_n}  |  {season_s} Day {day_n}/{config.DAYS_PER_SEASON} - {time_s}"
        yb_surf = self.font.render(year_banner_txt, True, (242, 248, 228))
        yb_w = yb_surf.get_width() + 24
        yb_h = 28
        yb_y = 54 if (self._player_toast[1] > 0 and self._player_toast[0]) else 12
        yb_x = max(314, (config.VIEW_WIDTH - yb_w) // 2)
        yb_box = pygame.Surface((yb_w, yb_h), pygame.SRCALPHA)
        yb_box.fill((14, 20, 16, 204))
        pygame.draw.rect(yb_box, (112, 168, 122, 215), (0, 0, yb_w, yb_h), 1, border_radius=8)
        self.screen.blit(yb_box, (yb_x, yb_y))
        self.screen.blit(yb_surf, yb_surf.get_rect(center=(yb_x + yb_w // 2, yb_y + yb_h // 2)))

        # Top-of-screen Hierarchy & Combat HUD pill: Intimidation, Group Standing, Rank, Damage Stage
        intim_val = int(round(p.compute_intimidation(self.world))) if hasattr(p, 'compute_intimidation') else 0
        top_parts = [f"Intimidation: {intim_val}"]
        if p.species in config.GROUP_SPECIES:
            stand_val = int(round(getattr(p, 'group_standing', 0.0)))
            top_parts.append(f"Group Standing: {stand_val}")
            if p.pack is not None:
                p.pack.prune_dead()
                rk = getattr(p, 'group_rank', 1)
                role_s = "Alpha" if p.pack.alpha is p or rk == 1 else f"Rank #{rk}"
                g_nm = getattr(p.pack, 'group_name', 'Group')
                top_parts.append(f"{g_nm}: {role_s} ({len(p.pack.members)}/{p.pack.max_size})")
            else:
                if getattr(p, 'lone_ticks', 0) >= config.LONE_ALPHA_FOUND_TICKS:
                    top_parts.append("Lone ([P] Found Group)")
                else:
                    pct_l = int(round(100.0 * getattr(p, 'lone_ticks', 0) / max(1, config.LONE_ALPHA_FOUND_TICKS)))
                    top_parts.append(f"Lone ({pct_l}%)")
        dmg_st = getattr(p, 'damage_stage', 'healthy')
        if dmg_st == "frenzy":
            top_parts.append("FRENZY (1.5x Recovery)")
        elif dmg_st == "weakened":
            top_parts.append("POST-ADRENALINE WEAKENED")
        elif dmg_st == "critical":
            top_parts.append("CRITICAL (<40% HP)")
        if getattr(p, 'is_grazing', False):
            top_parts.append("Grazing...")
        if getattr(p, 'intruding_burrow', None) is not None:
            top_parts.append("RAIDING RABBIT BURROW")
        hier_txt = "  |  ".join(top_parts)
        hb_col = (248, 128, 108) if dmg_st in ("frenzy", "critical") else ((246, 198, 110) if dmg_st == "weakened" else (228, 240, 214))
        hb_surf = self.small_font.render(hier_txt, True, hb_col)
        hb_w = hb_surf.get_width() + 22
        hb_h = 22
        hb_y = yb_y + yb_h + 5
        hb_x = max(314, (config.VIEW_WIDTH - hb_w) // 2)
        hb_box = pygame.Surface((hb_w, hb_h), pygame.SRCALPHA)
        hb_box.fill((14, 20, 16, 204))
        pygame.draw.rect(hb_box, (148, 186, 132, 215), (0, 0, hb_w, hb_h), 1, border_radius=7)
        self.screen.blit(hb_box, (hb_x, hb_y))
        self.screen.blit(hb_surf, hb_surf.get_rect(center=(hb_x + hb_w // 2, hb_y + hb_h // 2)))

        biome_labels = {
            "oak_forest": "Oak Forest",
            "pine_forest": "Pine Forest",
            "mixed_forest": "Mixed Forest",
            "grassland": "Grasslands",
            "swamp": "Swamp",
        }
        loc_text = f"Year {year_n} | {season_s} Day {day_n}/{config.DAYS_PER_SEASON} - {time_s}"
        if getattr(self.world, 'weather', 'clear') != 'clear':
            loc_text += f" | {self.world.weather.capitalize()}"
        elif getattr(self.world, 'river_swell', 0.0) > 0.25:
            loc_text += " | High Water"
        if self.is_large_world and getattr(self.world, 'biomes_enabled', False):
            b_name = biome_labels.get(self.world.get_biome(p.x, p.y), "")
            if b_name:
                loc_text += f" | {b_name}"
        loc_surf = self.small_font.render(loc_text, True, (182, 214, 186))
        self.screen.blit(loc_surf, (24, 42))

        max_tired = config.DEER_MAX_TIREDNESS if p.species == 'deer' else config.PLAYER_MAX_TIREDNESS
        tired_val = max(0.0, max_tired - getattr(p, 'tiredness', max_tired))
        tired_frac = tired_val / max(1e-6, max_tired)
        if getattr(p, 'is_exhausted', False) or tired_frac >= 0.85:
            tired_col = (224, 92, 92)
        elif tired_frac >= 0.60:
            tired_col = (228, 174, 72)
        else:
            tired_col = (152, 168, 232)

        warm_v = getattr(p, 'warmth', config.WARMTH_NEUTRAL)
        if warm_v > config.WARMTH_OVERHEAT_THRESHOLD and p.species != 'snake':
            warm_c = (238, 96, 62)
        elif warm_v > config.WARMTH_HOT_THRESHOLD and p.species != 'snake':
            warm_c = (244, 148, 58)
        elif warm_v > config.WARMTH_COLD_THRESHOLD:
            warm_c = (242, 176, 66) if p.species == 'snake' else (136, 206, 118)
        elif warm_v > config.WARMTH_FREEZE_THRESHOLD:
            warm_c = (112, 184, 244)
        else:
            warm_c = (82, 134, 255)

        if p.species == 'fish':
            if p.underwater:
                dive_lbl, dive_val, dive_mx, dive_col = ("Underwater", p.underwater_timer, config.FISH_DIVE_DURATION, (86, 212, 248))
            elif p.dive_cooldown > 0:
                dive_lbl, dive_val, dive_mx, dive_col = ("Dive Ready", config.FISH_DIVE_COOLDOWN - p.dive_cooldown, config.FISH_DIVE_COOLDOWN, (186, 152, 82))
            else:
                dive_lbl, dive_val, dive_mx, dive_col = ("Dive Ready", 1.0, 1.0, (112, 224, 154))
            if getattr(self.world.river, 'has_end_lakes', False):
                bars = [
                    ("Health", p.health, p.max_health, (216, 74, 74)),
                    ("Hunger", p.hunger, p.max_hunger, (226, 164, 58)),
                    ("Stamina", p.stamina, p.max_stamina, (112, 214, 124) if not getattr(p, 'sprint_exhausted', False) else (188, 128, 72)),
                    (dive_lbl, dive_val, dive_mx, dive_col),
                    ("Warmth", warm_v, config.WARMTH_MAX, warm_c),
                    ("Tiredness", tired_val, max_tired, tired_col),
                ]
            else:
                bars = [
                    ("Health", p.health, p.max_health, (216, 74, 74)),
                    (dive_lbl, dive_val, dive_mx, dive_col),
                    ("Warmth", warm_v, config.WARMTH_MAX, warm_c),
                    ("Tiredness", tired_val, max_tired, tired_col),
                ]
        elif p.species == 'snake':
            warm_c = (242, 168, 56) if warm_v > config.PLAYER_SNAKE_COLD_THRESHOLD else (96, 174, 242)
            bars = [
                ("Health", p.health, p.max_health, (216, 74, 74)),
                ("Hunger", p.hunger, p.max_hunger, (226, 164, 58)),
                ("Thirst", p.thirst, p.max_thirst, (76, 168, 232)),
                ("Warmth", warm_v, config.PLAYER_SNAKE_MAX_WARMTH, warm_c),
                ("Tiredness", tired_val, max_tired, tired_col),
            ]
        else:
            bars = [
                ("Health", p.health, p.max_health, (216, 74, 74)),
                ("Hunger", p.hunger, p.max_hunger, (226, 164, 58)),
                ("Thirst", p.thirst, p.max_thirst, (76, 168, 232)),
                ("Stamina", p.stamina, p.max_stamina, (112, 214, 124) if not p.sprint_exhausted else (188, 128, 72)),
                ("Warmth", warm_v, config.WARMTH_MAX, warm_c),
                ("Tiredness", tired_val, max_tired, tired_col),
            ]

        by = 66
        for name, val, mx, col in bars:
            frac = max(0.0, min(1.0, val / max(1e-6, mx)))
            lbl = self.small_font.render(name, True, (226, 236, 226))
            self.screen.blit(lbl, (24, by + 2))
            bx, bw, bh = 100, 128, 12
            pygame.draw.rect(self.screen, (34, 44, 38), (bx, by + 3, bw, bh), border_radius=4)
            if frac > 0:
                pygame.draw.rect(self.screen, col, (bx, by + 3, max(3, int(round(bw * frac))), bh), border_radius=4)
            pygame.draw.rect(self.screen, (108, 130, 114), (bx, by + 3, bw, bh), 1, border_radius=4)
            pct = int(round(frac * 100))
            val_s = self.small_font.render(f"{pct}%", True, (214, 226, 214))
            self.screen.blit(val_s, (bx + bw + 8, by + 1))
            by += 26

        status_parts = []
        if p.species == 'rabbit':
            b = getattr(p, 'home_burrow', None)
            hold_s = self.small_font.render(
                f"Food:{getattr(p, 'carried_food', 0)}/{config.RABBIT_MAX_CARRIED_FOOD} | Mud:{getattr(p, 'carried_mud', 0)}/{config.MATERIAL_MAX_CARRY} | Grass:{getattr(p, 'carried_bedding', 0)}/{config.MATERIAL_MAX_CARRY}",
                True, (224, 236, 214),
            )
            self.screen.blit(hold_s, (24, by + 2))
            if b is not None and not getattr(b, 'dead', False):
                mate_obj = b.get_male() if p.gender == "female" else b.get_female()
                mate_str = "Mate: Yes" if mate_obj is not None else "Mate: None"
                n_sl = len(b.get_rooms('sleep')) if hasattr(b, 'get_rooms') else 0
                n_fd = len(b.get_rooms('food')) if hasattr(b, 'get_rooms') else 0
                n_nu = len(b.get_rooms('nursery')) if hasattr(b, 'get_rooms') else 0
                bur_txt = f"Holes:{len(getattr(b, 'entrances', (b,)))} HP:{int(round(b.integrity))}% | Food:{b.food_stored}/{b.max_food} | Rooms S:{n_sl} F:{n_fd} N:{n_nu} | {mate_str}"
            elif getattr(p, 'dig_progress', 0.0) > 0.01:
                bur_txt = f"Digging burrow... {int(round(p.dig_progress * 100))}%"
            else:
                bur_txt = "No burrow (Hold [B] dig / [B] log)" if p.gender == "female" else "No burrow ([B] claim or log)"
            bur_s = self.small_font.render(bur_txt, True, (198, 224, 198))
            self.screen.blit(bur_s, (24, by + 21))
            if not p.dead and getattr(p, 'underground_mode', False):
                dig_tag = "Dig ON" if getattr(p, 'dig_mode_v', False) else "Move"
                soil_tag = self.world.get_soil_type(p.x, p.y).capitalize() if hasattr(self.world, 'get_soil_type') else "Clay"
                status_parts.append(f"Underground ({dig_tag}, {soil_tag}) | [V] Dig  [1/2/3] Room  [N] Mud/Grass  [Shift] Sprint")
            elif not p.dead and getattr(p, 'in_log', None) is not None:
                status_parts.append("Sleeping in Fallen Log")
            elif not p.dead and p.is_hidden:
                status_parts.append("In burrow ([V] tunnel)")
            elif getattr(p, 'is_exhausted', False):
                status_parts.append("Exhausted! Sleep")
            if p.sprint_exhausted:
                status_parts.append("Out of breath")
            if p.pregnant:
                status_parts.append("Expecting kits (Spring)")
            elif self.world.season == "fall" and not p.dead and b is not None:
                status_parts.append("Fall: Mate [E]")
            if not status_parts:
                status_parts.append(f"Offspring: {getattr(p, 'player_offspring_count', 0)}")
            stat_y = by + 40
        elif p.species == 'fox':
            fb = getattr(p, 'home_burrow', None)
            if getattr(p, 'in_log', None) is not None:
                den_txt = "Safe in Fallen Log ([B] / [R])"
            elif fb is not None and not getattr(fb, 'dead', False):
                live_pups = [pup for pup in getattr(p, 'pups', []) if not pup.dead and not pup.is_adult]
                den_txt = f"Den {int(round(fb.integrity))}% | Food:{fb.food_stored}/{fb.max_food} | Pups:{len(live_pups)}"
            elif getattr(p, 'dig_progress', 0.0) > 0.01:
                den_txt = f"Digging fox den... {int(round(p.dig_progress * 100))}%"
            else:
                den_txt = "No Den (Hold [B] Dig / Log [B])"
            row1 = self.small_font.render(
                f"Food:{getattr(p, 'carried_food', 0)}/{config.FOX_MAX_CARRIED_FOOD} | Mud:{getattr(p, 'carried_mud', 0)}/{config.MATERIAL_MAX_CARRY} | Grass:{getattr(p, 'carried_bedding', 0)}/{config.MATERIAL_MAX_CARRY} | {'Crouched' if p.state == 'STALKING' else 'Normal'}",
                True, (224, 236, 214),
            )
            self.screen.blit(row1, (24, by + 2))
            row2 = self.small_font.render(den_txt, True, (198, 224, 198))
            self.screen.blit(row2, (24, by + 21))
            if not p.dead and getattr(p, 'in_log', None) is not None:
                status_parts.append("Sleeping in fallen log")
            elif not p.dead and getattr(p, 'underground_mode', False):
                if getattr(p, 'intruding_burrow', None) is not None:
                    status_parts.append("Hunting in Rabbit Burrow (Vibrations!)")
                else:
                    soil_tag = self.world.get_soil_type(p.x, p.y).capitalize() if hasattr(self.world, 'get_soil_type') else "Clay"
                    status_parts.append(f"In Fox Den ({soil_tag}) ([V] Dig / [1]Sleep [3]Nursery / [N] Mud/Grass)")
            elif not p.dead and getattr(p, 'in_burrow', False):
                status_parts.append("In burrow den ([B] Exit)")
            elif not p.dead and p.state == "SLEEPING":
                status_parts.append("Sleeping in place")
            elif getattr(p, 'is_exhausted', False):
                status_parts.append("Exhausted! Log [B] / [R]")
            if p.pregnant:
                status_parts.append("Expecting litter (Spring [B])")
            elif self.world.season in ("fall", "winter") and not p.dead:
                status_parts.append("Breed [E]")
            if not status_parts:
                status_parts.append(f"Offspring: {getattr(p, 'player_offspring_count', 0)}")
            stat_y = by + 40
        elif p.species == 'wolf':
            pack_members = [m for m in getattr(getattr(p, 'pack', None), 'members', []) if not m.dead]
            pup_count = sum(1 for m in pack_members if not m.is_adult)
            howl_tag = "Howl Ready [H]" if getattr(p, 'howl_cooldown', 0) <= 0 else f"Howl {int(math.ceil(p.howl_cooldown / 60.0))}s"
            pk_s = self.small_font.render(f"Pack: {len(pack_members)} ({pup_count} pups) | {howl_tag}", True, (206, 230, 206))
            self.screen.blit(pk_s, (24, by + 2))
            if not p.dead and p.state == "SLEEPING":
                status_parts.append("Sleeping in place")
            elif getattr(p, 'is_exhausted', False):
                status_parts.append("Exhausted! [R] Sleep")
            if p.pregnant:
                status_parts.append("Expecting pups (Spring)")
            elif self.world.season == "fall" and not p.dead:
                status_parts.append("Fall: Mate [E]")
            if not status_parts:
                status_parts.append(f"Offspring: {getattr(p, 'player_offspring_count', 0)}")
            stat_y = by + 22
        elif p.species == 'bear':
            live_cubs = [c for c in getattr(p, 'cubs', []) if not c.dead and not c.is_adult]
            fat_pct = int(round((getattr(p, 'fat_reserve', 0.0) / max(1.0, config.BEAR_MAX_FAT)) * 100))
            b_s = self.small_font.render(f"Cubs: {len(live_cubs)} | Fall Fat: {fat_pct}%", True, (206, 230, 206))
            self.screen.blit(b_s, (24, by + 2))
            if not p.dead and p.state == "SLEEPING":
                status_parts.append("Sleeping in place")
            elif getattr(p, 'is_exhausted', False):
                status_parts.append("Exhausted! [R] Sleep")
            if p.pregnant:
                status_parts.append("Expecting cub (Spring)")
            elif self.world.season == "fall" and not p.dead:
                status_parts.append("Fall: Mate [E]")
            if not status_parts:
                status_parts.append(f"Offspring: {getattr(p, 'player_offspring_count', 0)}")
            stat_y = by + 22
        elif p.species in ('sparrow', 'hawk', 'vulture'):
            max_carry = config.SPARROW_MAX_CARRIED_BERRIES if p.species == 'sparrow' else (config.HAWK_MAX_CARRIED_FOOD if p.species == 'hawk' else config.VULTURE_MAX_CARRIED_FOOD)
            cur_carry = getattr(p, 'carried_berries', 0) if p.species == 'sparrow' else getattr(p, 'carried_food', 0)
            mode_str = "Flying" if getattr(p, 'flying', False) else ("Sleeping (Tree)" if p.state == "SLEEPING" else ("In Tree" if getattr(p, 'in_tree', None) is not None else "On Ground"))
            mat_tot = p._nest_material_total() if hasattr(p, '_nest_material_total') else getattr(p, 'carried_sticks', 0)
            row1 = self.small_font.render(
                f"{mode_str} | Food:{cur_carry}/{max_carry} | Bag({mat_tot}/{config.NEST_DREY_MAX_CARRY_TOTAL}): Stk:{getattr(p, 'carried_sticks', 0)} Rk:{getattr(p, 'carried_pebbles', 0)} Md:{getattr(p, 'carried_mud', 0)} Gr:{getattr(p, 'carried_bedding', 0)}",
                True, (224, 236, 214),
            )
            self.screen.blit(row1, (24, by + 2))

            hn = getattr(p, 'home_nest', None)
            if hn is not None and not getattr(hn, 'dead', False) and not getattr(hn, 'is_anchor_dead', False):
                live_chicks = [c for c in getattr(hn, 'chicks', ()) if not getattr(c, 'dead', True) and getattr(c, 'is_nestling', False)]
                egg_cnt = sum(1 for e in self.world.eggs if not e.dead and getattr(e, 'nest', None) is hn)
                upg_tag = f"Rk:{hn.pebbles}/10 Md:{hn.mud}/10 Gr:{hn.grass}/10"
                if getattr(hn, 'thorns', 0) > 0:
                    upg_tag += f" Th:{hn.thorns}/5"
                if getattr(hn, 'antler_lock_ticks', 0) > 0:
                    upg_tag += " AntLock"
                if getattr(hn, 'fur_ticks', 0) > 0:
                    upg_tag += " Fur"
                if not getattr(hn, 'is_complete', True):
                    nest_txt = f"Nest sticks: {hn.sticks_placed}/{hn.sticks_needed} ([N] build)"
                elif live_chicks:
                    min_h_pct = int(round(min(c.hunger / max(1.0, c.max_hunger) for c in live_chicks) * 100))
                    nest_txt = f"Nest {hn.sticks_placed}/{hn.sticks_needed} ({len(live_chicks)} chicks {min_h_pct}%) | {upg_tag}"
                elif egg_cnt > 0:
                    nest_txt = f"Nest {hn.sticks_placed}/{hn.sticks_needed} ({egg_cnt} eggs) | {upg_tag}"
                else:
                    nest_txt = f"Nest {hn.sticks_placed}/{hn.sticks_needed} | {upg_tag}"
            else:
                nest_txt = "No nest — hold [N] (~1s) near trees for sticks, then [N] in tree/cliff"
            row2 = self.small_font.render(nest_txt, True, (198, 224, 198))
            self.screen.blit(row2, (24, by + 21))

            if p.species == 'hawk' and getattr(p, 'player_dive_timer', 0) > 0:
                status_parts.append("DIVING!")
            elif getattr(p, 'is_exhausted', False):
                status_parts.append("Exhausted! Sleep in tree")
            if p.sprint_exhausted:
                status_parts.append("Out of flight stamina")
            if not status_parts:
                status_parts.append(f"Offspring: {getattr(p, 'player_offspring_count', 0)}")
            stat_y = by + 40
        elif p.species == 'snake':
            cov_lbl = p.cover_type.capitalize() if getattr(p, 'is_hidden', False) and getattr(p, 'cover_type', None) else "Exposed"
            sun_pct = int(round(min(1.0, getattr(p, 'sunbathe_ticks_today', 0) / max(1, config.SNAKE_MIN_SUNBATHE_TICKS)) * 100))
            row1 = self.small_font.render(f"Cover: {cov_lbl} | Daily Sun: {sun_pct}%", True, (224, 236, 214))
            self.screen.blit(row1, (24, by + 2))
            if self.world.season == "winter":
                den_txt = "Winter: Breed [E] / Skip [R] in den"
            else:
                den_txt = "Warm in sun ([Space] hide, [Q] lunge)" if getattr(p, 'warmth', 100.0) > config.PLAYER_SNAKE_COLD_THRESHOLD else "COLD! Sunbathe in daytime sun!"
            row2 = self.small_font.render(den_txt, True, (198, 224, 198) if getattr(p, 'warmth', 100.0) > config.PLAYER_SNAKE_COLD_THRESHOLD else (255, 194, 128))
            self.screen.blit(row2, (24, by + 21))
            if p.state == "SLEEPING":
                status_parts.append("Sleeping")
            elif getattr(p, 'is_hidden', False):
                status_parts.append("Aim [WASD] & [Q] Lunge")
            elif getattr(p, 'is_exhausted', False):
                status_parts.append("Exhausted! [R] Sleep")
            if not status_parts:
                status_parts.append(f"Offspring: {getattr(p, 'player_offspring_count', 0)}")
            stat_y = by + 40
        elif p.species == 'fish':
            rv = self.world.river
            if getattr(rv, 'has_end_lakes', False):
                if getattr(p, 'jump_timer', 0) > 0:
                    loc_f = "Airborne Jump!"
                elif getattr(p, 'underwater', False):
                    loc_f = "Deep Dive (Safe!)"
                elif rv.is_in_left_pond(p.x):
                    loc_f = "Spawning Pond (Safe Ice)" if self.world.season == "winter" else "Spawning Pond"
                elif rv.is_in_right_lake(p.x):
                    loc_f = "Ocean Lake (Summer Home)"
                elif getattr(p, 'is_behind_rock', False):
                    loc_f = "Behind Rock (Recover Stamina!)"
                elif rv.is_rapid(p.x):
                    loc_f = "Rough Rapids (No Dive!)"
                elif rv.water_depth_type(p.x) == 'deep':
                    loc_f = "Deep Pool (Easy Graze/Dive)"
                else:
                    loc_f = "River Channel"
                f_s = self.small_font.render(f"Water: {loc_f}", True, (198, 228, 246))
                self.screen.blit(f_s, (24, by + 2))
                if getattr(p, 'sprint_exhausted', False):
                    status_parts.append("Low stamina — rest behind rock/deep water")
                elif self.world.season == "winter":
                    status_parts.append("Winter: Reach Left Pond & Breed [E]" if not rv.is_in_left_pond(p.x) else "Winter Pond: Breed [E]!")
                elif self.world.season == "fall":
                    status_parts.append("Fall: Migrate Left <- to Pond before Winter")
                elif self.world.season == "summer":
                    status_parts.append("Summer: Ocean Lake (Migrate in Fall)")
                else:
                    status_parts.append("Spring: Swim Right -> to Ocean Lake")
            else:
                mode_f = "Underwater (Safe!)" if getattr(p, 'underwater', False) else ("Sleeping (Watch out!)" if p.state == "SLEEPING" else "Swimming in River")
                f_s = self.small_font.render(f"State: {mode_f}", True, (198, 228, 246))
                self.screen.blit(f_s, (24, by + 2))
                if getattr(p, 'underwater', False):
                    status_parts.append("Hidden from predators")
                elif p.dive_cooldown > 0:
                    status_parts.append("Dive cooling down")
                elif p.state == "SLEEPING":
                    status_parts.append("Watch for predators!")
                if not status_parts:
                    status_parts.append("No eating needed")
            stat_y = by + 22
        elif p.species == 'squirrel':
            if getattr(p, 'underground_mode', False):
                loc_s = "In Rabbit Burrow (Sneak Steal!)"
            elif getattr(p, 'in_tree_cache', False):
                tr_c = getattr(p, 'in_tree', None)
                c_n = len(getattr(tr_c, 'cached_food', ())) if tr_c is not None else 0
                loc_s = f"Inside Tree Cache ({c_n}/{config.SQUIRREL_TREE_CACHE_MAX_FOOD})"
            elif getattr(p, 'in_tree', None) is not None:
                d_here = self.world.drey_on_tree(p.in_tree) if hasattr(self.world, 'drey_on_tree') else None
                loc_s = "In Tree Drey!" if (d_here is not None and d_here.is_complete) else "Safe in Tree!"
            else:
                loc_s = "On Ground"
            mat_tot = p._nest_material_total() if hasattr(p, '_nest_material_total') else getattr(p, 'carried_sticks', 0)
            sq_s = self.small_font.render(
                f"{loc_s} | Food:{getattr(p, 'carried_food', 0)}/{config.SQUIRREL_MAX_CARRIED_FOOD} | Bag({mat_tot}/{config.NEST_DREY_MAX_CARRY_TOTAL}): Stk:{getattr(p, 'carried_sticks', 0)} Rk:{getattr(p, 'carried_pebbles', 0)} Md:{getattr(p, 'carried_mud', 0)} Gr:{getattr(p, 'carried_bedding', 0)}",
                True, (206, 234, 204),
            )
            self.screen.blit(sq_s, (24, by + 2))
            hd = getattr(p, 'home_drey', None)
            if hd is not None and not getattr(hd, 'dead', False) and not getattr(hd.tree, 'dead', True):
                encl_str = " (Enclosed!)" if getattr(hd, 'is_enclosed', False) else (" (15=Enclosed)" if hd.is_complete else "")
                drey_txt = f"Drey {hd.sticks_placed}/{hd.max_sticks}{encl_str} | Rk:{hd.pebbles}/10 Md:{hd.mud}/10 Gr:{hd.grass}/10"
            else:
                drey_txt = "No drey — hold [N] (~1s) near trees for sticks, then [N] in tree"
            row2_sq = self.small_font.render(drey_txt, True, (192, 224, 188))
            self.screen.blit(row2_sq, (24, by + 21))
            if not p.dead and p.state == "SLEEPING":
                status_parts.append("Sleeping in tree")
            elif getattr(p, 'is_exhausted', False):
                status_parts.append("Exhausted! [C] Tree + [R]")
            if p.pregnant:
                status_parts.append("Expecting babies (Spring)")
            elif self.world.season in ("fall", "winter") and not p.dead:
                status_parts.append("Fall/Win: Mate [E]")
            if not status_parts:
                status_parts.append(f"Offspring: {getattr(p, 'player_offspring_count', 0)}")
            stat_y = by + 40
        elif p.species == 'beaver':
            dam = getattr(p, 'home_dam', None) or min((d for d in getattr(self.world, 'beaver_dams', ()) if not d.dead), key=lambda d: (d.x - p.x) ** 2 + (d.y - p.y) ** 2, default=None)
            if getattr(p, 'in_dam', False):
                loc_s = "Sleeping in Dam" if p.state == "SLEEPING" else "Inside Dam Chamber"
            elif getattr(p, 'underwater', False):
                loc_s = "Underwater"
            elif self.world.in_water(p.x, p.y):
                loc_s = "Swimming"
            else:
                loc_s = "On Land"
            bv_r1 = self.small_font.render(
                f"Rocks: {getattr(p, 'carried_pebbles', 0)}/{config.BEAVER_MAX_CARRIED_PEBBLES} | Wood: {getattr(p, 'carried_sticks', 0)}/{config.BEAVER_MAX_CARRIED_STICKS} | {loc_s}",
                True, (224, 236, 214),
            )
            self.screen.blit(bv_r1, (24, by + 2))
            if dam is not None:
                st = getattr(dam, 'stage', 'complete')
                if st == 'foundation':
                    dam_txt = f"Dam Foundation: Rocks {dam.rocks_placed}/{dam.rocks_needed}"
                elif st == 'building':
                    dam_txt = f"Building Dam: Sticks {dam.sticks_placed}/{dam.sticks_needed}"
                else:
                    dam_pct = int(round((dam.integrity / max(1.0, dam.max_integrity)) * 100))
                    ins_n = sum(1 for a in self.animals if not getattr(a, 'dead', True) and a.species == 'beaver' and getattr(a, 'in_dam', False) and getattr(a, 'home_dam', None) is dam)
                    insul_pct = int(round(getattr(dam, 'chamber_insulation', 0.0) * 100))
                    dam_txt = f"Dam:{dam_pct}% | Bark:{dam.food_stored}/{dam.max_food} | Warm:{insul_pct}% | Inside:{ins_n}"
            else:
                dam_txt = "No dam yet ([B] in Spring near river center to start)"
            bv_r2 = self.small_font.render(dam_txt, True, (198, 224, 198))
            self.screen.blit(bv_r2, (24, by + 21))
            if not p.dead and getattr(p, 'underwater', False):
                status_parts.append(f"Underwater (Breath {int(round(getattr(p, 'dive_breath', 100.0)))}%)")
            elif not p.dead and getattr(p, 'dive_breath', 100.0) < 99.0:
                status_parts.append(f"Breath {int(round(getattr(p, 'dive_breath', 100.0)))}%")
            elif not p.dead and p.state == "SLEEPING":
                status_parts.append("Winter Mate [E]" if self.world.season == "winter" else "Sleeping in dam")
            elif getattr(p, 'is_exhausted', False):
                status_parts.append("Exhausted! [B] Dam + [R]")
            if p.pregnant:
                status_parts.append("Expecting kits (Spring)")
            elif self.world.season == "winter" and not p.dead and not status_parts:
                status_parts.append("Winter: Sleep in Dam + [E]")
            if not status_parts:
                status_parts.append(f"Offspring: {getattr(p, 'player_offspring_count', 0)}")
            stat_y = by + 40
        else:
            if not p.dead and p.state == "SLEEPING":
                status_parts.append("Resting in place")
            elif getattr(p, 'is_exhausted', False):
                status_parts.append("Exhausted! [R] Sleep")
            if p.sprint_exhausted:
                status_parts.append("Out of breath")
            if p.pregnant:
                status_parts.append("Expecting fawn (Spring)")
            fawns = p._dependent_children_in_pack() if not p.dead else []
            if fawns:
                status_parts.append(f"Fawn following ({len(fawns)})")
            elif self.world.season == "fall" and not p.dead and not p.pregnant:
                status_parts.append("Mating season [E]")
            if not status_parts:
                status_parts.append(f"Offspring: {getattr(p, 'player_offspring_count', 0)}")
            stat_y = by + 16
        if p.species != 'snake' and getattr(p, 'warmth', config.WARMTH_NEUTRAL) > config.WARMTH_HOT_THRESHOLD:
            status_parts.append("Hot! Seek shade or water")
        elif p.species not in ('snake', 'fish') and getattr(p, 'warmth', config.WARMTH_NEUTRAL) <= config.WARMTH_COLD_THRESHOLD:
            status_parts.append("Cold! Seek shelter")
        if getattr(p, 'bleed_timer', 0) > 0:
            status_parts.append("Bleeding! (Rest in shelter)")
        if getattr(p, '_territory_status', 'neutral') == 'own':
            status_parts.append("Home Territory")
        elif getattr(p, '_territory_status', 'neutral') == 'rival':
            status_parts.append("Rival Territory")
        stat_surf = self.small_font.render(" | ".join(status_parts), True, (238, 224, 160))
        self.screen.blit(stat_surf, (24, stat_y))

        # Contextual interaction prompt when alive
        if not p.dead:
            prompts = []
            is_night = (self.world.get_day_tick() >= config.DAY_LENGTH)
            if p.species == 'rabbit':
                b = getattr(p, 'home_burrow', None)
                if getattr(p, 'underground_mode', False):
                    ab = getattr(p, 'active_burrow', b)
                    if ab is not None:
                        rm = ab.room_at(p.x, p.y) if hasattr(ab, 'room_at') else None
                        if rm is not None and rm.purpose is None:
                            prompts.append("[1] Sleep Room  [2] Food Room  [3] Nursery Room")
                        elif rm is not None and rm.purpose == 'food':
                            if p.carried_food > 0 and rm.food_stored < rm.max_food:
                                prompts.append(f"[Q] Store Food ({rm.food_stored}/{rm.max_food})")
                            elif rm.food_stored > 0 and p.hunger < p.max_hunger - 0.5:
                                prompts.append(f"[Q] Eat Food ({rm.food_stored}/{rm.max_food})")
                        if is_night:
                            prompts.append("[R] Sleep (Sleep Room)")
                        if ab.entrance_at(p.x, p.y, margin=p.radius + 14.0) is not None:
                            prompts.append("[B] Surface")
                        else:
                            prompts.append("Hold [B] Dig Exit Hole")
                        prompts.append(f"[U]/[J] Depth L{getattr(p, 'burrow_depth', -1)} | [V] Dig | [N] Mud/Grass | [Shift] Sprint")
                elif p.is_hidden and b is not None:
                    if b.food_stored > 0 and p.hunger < p.max_hunger - 0.5:
                        prompts.append(f"[Q] Eat Stored Food ({b.food_stored}/{b.max_food})")
                    if is_night:
                        prompts.append("[R] Sleep Until Morning")
                    mate_cand = p.find_nearby_mate(self.world, self.animals)
                    if mate_cand is not None:
                        prompts.append("[E] Mate")
                    prompts.append("[B] Exit Burrow")
                else:
                    edible, ed_label, carry_type = p.find_nearby_edible(self.world)
                    if edible is not None:
                        if p.hunger < p.max_hunger - 0.5:
                            prompts.append(f"[Q] Eat {ed_label}")
                        elif carry_type is not None and p.carried_food < config.RABBIT_MAX_CARRIED_FOOD:
                            prompts.append(f"[Q] Pick Up {ed_label}")
                    if p.is_near_water(self.world):
                        prompts.append("[Q] Drink Water")
                    if p.is_at_own_burrow():
                        prompts.append("[B] Enter Burrow / Hold [B] Repair & Unblock Snow")
                    elif b is None:
                        if self.world.find_nearby_fallen_log(p.x, p.y) is not None:
                            prompts.append("[B] Hide in Log")
                        if p.gender == "female":
                            prompts.append("Hold [B] Dig Burrow")
                        elif p.find_claimable_burrow(self.world) is not None:
                            prompts.append("[B] Claim Burrow")
                    mate_cand = p.find_nearby_mate(self.world, self.animals)
                    if mate_cand is not None:
                        prompts.append("[E] Mate")
            elif p.species in ('wolf', 'fox', 'bear'):
                if p.species == 'fox' and getattr(p, 'underground_mode', False):
                    ab = getattr(p, 'active_burrow', None)
                    if getattr(p, 'intruding_burrow', None) is not None:
                        prompts.append("[Q] Bite Rabbit  |  [B] Exit at Hole")
                    elif ab is not None:
                        rm = ab.room_at(p.x, p.y) if hasattr(ab, 'room_at') else None
                        if rm is not None and rm.purpose is None:
                            prompts.append("[1] Sleep Room  [3] Nursery Room")
                        prompts.append("[V] Dig / Hold [V] Room  |  [N] Mud/Grass  |  [B] Exit")
                elif p.species == 'fox' and getattr(p, 'in_burrow', False) and getattr(p, 'intruding_burrow', None) is not None:
                    prompts.append("[Q] Attack Rabbits Inside  |  [B] Exit Rabbit Burrow")
                elif p.species == 'fox' and getattr(p, 'in_burrow', False) and getattr(p, 'home_burrow', None) is not None:
                    fb = p.home_burrow
                    if fb.food_stored > 0 and p.hunger < p.max_hunger - 0.5:
                        prompts.append(f"[Q] Eat Den Food ({fb.food_stored}/{fb.max_food})")
                    if is_night:
                        prompts.append("[R] Sleep Until Morning")
                    prompts.append("[B] Exit Den")
                elif p.state == "SLEEPING":
                    prompts.append("[R] or [WASD] Wake Up")
                else:
                    if p.find_nearby_carcass(self.world, margin=18.0) is not None:
                        if p.hunger < p.max_hunger - 0.5 or (p.species == 'bear' and self.world.season == "fall" and p.fat_reserve < config.BEAR_MAX_FAT):
                            prompts.append("[Q] Eat Meat")
                        elif p.species == 'fox' and getattr(p, 'home_burrow', None) is not None and p.carried_food < config.FOX_MAX_CARRIED_FOOD:
                            prompts.append("[Q] Carry Meat for Den")
                    if p.is_near_water(self.world) and p.thirst < p.max_thirst - 0.5:
                        prompts.append("[Q] Drink Water")
                    if p.species == 'fox':
                        fb = getattr(p, 'home_burrow', None)
                        if fb is not None and not getattr(fb, 'dead', False) and math.hypot(p.x - fb.x, p.y - fb.y) <= fb.radius + p.radius + config.PLAYER_BURROW_INTERACT_RANGE:
                            prompts.append("[B] Enter Den / Hold [B] Repair & Unblock")
                        elif any(b.entrance_at(p.x, p.y, margin=p.radius + config.PLAYER_BURROW_INTERACT_RANGE) is not None for b in getattr(self.world, 'burrows', ()) if not getattr(b, 'dead', False)):
                            prompts.append("[B] Crawl Into Rabbit Burrow")
                        elif fb is None:
                            prompts.append("Hold [B] Dig Fox Den")
                        if p.state == "STALKING":
                            prompts.append("Hold [Q] Charge Pounce")
                        else:
                            prompts.append("[Shift+Q] Charged Pounce  |  [Q] Quick Bite")
                    elif p.species == 'wolf':
                        prompts.append("[G] Lunge  |  [Shift+G] Sneak Ambush  |  [Y] Scratch  |  [Z] Bark")
                    else:
                        prompts.append("[Q] Lunge Attack")
                    mate_cand = p.find_nearby_mate(self.world, self.animals)
                    if mate_cand is not None:
                        prompts.append("[E] Mate")
                    if is_night:
                        prompts.append("[R] Sleep Night")
            elif p.species in ('sparrow', 'hawk', 'vulture'):
                in_tree = getattr(p, 'in_tree', None)
                hn = getattr(p, 'home_nest', None)
                if getattr(p, 'flying', False):
                    over_tree = p._find_tree_under_player(self.world)
                    f_el = int(round(getattr(p, 'flight_elevation', 1.0)))
                    prompts.append(f"Elev {f_el} ([U] Up / [J] Down) | " + ("[Space] Land in Tree" if over_tree is not None else "[Space] Land"))
                    if p.species == 'hawk':
                        prompts.append("[Q] Dive Attack")
                    if p.gender == "male" and self.world.season in ("spring", "summer"):
                        def _n_anc(nr):
                            return nr.tree if getattr(nr, 'tree', None) is not None else getattr(nr, 'cliff_ledge', None)
                        near_open = any(
                            n.species == p.species and not getattr(n, 'is_anchor_dead', False)
                            and _n_anc(n) is not None
                            and not n.eggs_laid_this_season
                            and (n.owner_male is None or n.owner_male is p)
                            and math.hypot(_n_anc(n).x - p.x, _n_anc(n).y - p.y) <= _n_anc(n).radius + 32.0
                            for n in self.world.nests
                        )
                        if near_open:
                            prompts.append("[E] Mate & Lay Eggs")
                elif in_tree is not None or (getattr(p, 'on_cliff', None) is not None and p.species in ('hawk', 'vulture')):
                    if p.state == "SLEEPING":
                        prompts.append("[R] Wake Up")
                        prompts.append("[Space] Fly")
                    else:
                        prompts.append("[Space] Take Off")
                        if in_tree is not None and getattr(in_tree, 'levels', 1) >= 2:
                            prompts.append(f"[C]/[Shift+C] Tree L{getattr(p, 'tree_level', 1)}/{in_tree.levels}")
                        has_intruder = in_tree is not None and any(
                            a is not p and not getattr(a, 'dead', True)
                            and ((a.species == 'snake' and getattr(a, 'climbing_tree', None) is in_tree)
                                 or (a.species == 'hawk' and getattr(a, 'in_tree', None) is in_tree and not getattr(a, 'flying', False)
                                     and (hn is None or (a is not hn.owner_male and a is not hn.owner_female))))
                            for a in self.animals
                        )
                        at_home_n = hn is not None and (
                            (in_tree is not None and in_tree is hn.tree)
                            or (in_tree is None and getattr(p, 'on_cliff', None) is getattr(hn, 'cliff_ledge', None) and getattr(hn, 'cliff_ledge', None) is not None)
                        )
                        if has_intruder:
                            prompts.append("[Q] Defend Nest Tree")
                        elif at_home_n:
                            cur_carry = getattr(p, 'carried_berries', 0) if p.species == 'sparrow' else getattr(p, 'carried_food', 0)
                            live_chicks = p._bird_live_chicks()
                            if live_chicks and cur_carry > 0:
                                prompts.append(f"[Q] Feed Chicks ({cur_carry})")
                        mat_tot = p._nest_material_total() if hasattr(p, '_nest_material_total') else getattr(p, 'carried_sticks', 0)
                        if mat_tot > 0:
                            prompts.append("[N] Build / Upgrade Nest")
                        if self.world.season in ("spring", "summer"):
                            if at_home_n and getattr(hn, 'is_complete', True) and not hn.eggs_laid_this_season:
                                prompts.append("[E] Mate & Lay Eggs")
                            elif p.gender == "male":
                                open_nest = next(
                                    (
                                        n for n in self.world.nests
                                        if n.species == p.species and getattr(n, 'is_complete', True) and not n.eggs_laid_this_season
                                        and ((in_tree is not None and n.tree is in_tree) or (in_tree is None and getattr(n, 'cliff_ledge', None) is getattr(p, 'on_cliff', None)))
                                    ),
                                    None,
                                )
                                if open_nest is not None:
                                    prompts.append("[E] Mate & Lay Eggs")
                        if is_night:
                            prompts.append("[R] Sleep Night")
                else:
                    prompts.append("[Space] Fly")
                    mat_tot = p._nest_material_total() if hasattr(p, '_nest_material_total') else getattr(p, 'carried_sticks', 0)
                    if mat_tot < config.NEST_DREY_MAX_CARRY_TOTAL:
                        prompts.append(f"Hold [N] (~1s) Gather Stk/Rk/Md/Grs ({mat_tot}/{config.NEST_DREY_MAX_CARRY_TOTAL})")
                    if p.species == 'sparrow':
                        prompts.append("[Q] Eat / Carry Berries or Nuts")
                    elif p.species == 'vulture':
                        if p.find_nearby_carcass(self.world, margin=20.0, allow_bones=True) is not None:
                            prompts.append("[Q] Eat / Carry Meat or Bones")
                    elif p.species == 'hawk':
                        if p.find_nearby_carcass(self.world, margin=18.0) is not None:
                            prompts.append("[Q] Eat / Carry Meat")
                    if p.is_near_water(self.world) and p.thirst < p.max_thirst - 0.5:
                        prompts.append("[Q] Drink Water")
            elif p.species == 'snake':
                if getattr(p, 'underground_mode', False):
                    prompts.append("[Q] Strike in Tunnel  |  [B] Exit at Hole")
                elif p.is_hidden:
                    prompts.append("Aim [WASD] & [Q] Lunge Out")
                    prompts.append("[Space] Leave Hiding Spot")
                else:
                    if any(b.entrance_at(p.x, p.y, margin=p.radius + config.PLAYER_BURROW_INTERACT_RANGE) is not None for b in getattr(self.world, 'burrows', ()) if not getattr(b, 'dead', False)):
                        prompts.append("[B] Enter Rabbit Burrow")
                    if p._find_nearby_hiding_spot(self.world) is not None:
                        prompts.append("[Space] Hide in Spot")
                    if p.is_near_water(self.world) and p.thirst < p.max_thirst - 0.5:
                        prompts.append("[Q] Drink / Lunge")
                    else:
                        prompts.append("[Q] Lunge Attack")
                if self.world.season == "winter" and p.is_at_snake_den(self.world) is not None:
                    if not p.bred_this_winter:
                        prompts.append("[E] Breed in Den")
                    prompts.append("[R] Hibernate / Skip Winter")
                elif is_night:
                    prompts.append("[R] Sleep Night")
            elif p.species == 'fish':
                if getattr(self.world.river, 'has_end_lakes', False):
                    in_rap = self.world.river.is_rapid(p.x)
                    if getattr(p, 'underwater', False):
                        prompts.append("Deep Underwater Dive (Safe)")
                    elif in_rap:
                        prompts.append("Rapids: No Dive — [G] Jump or Rock Eddy")
                    elif p.dive_cooldown <= 0:
                        prompts.append("[Space] Dive Underwater")
                    if getattr(p, 'jump_cooldown', 0) <= 0 and getattr(p, 'stamina', 0.0) >= config.FISH_JUMP_STAMINA_COST:
                        prompts.append("[G] Jump Out of Water")
                    if any(not sg.dead and sg.food_count > 0 and math.hypot(sg.x - p.x, sg.y - p.y) <= sg.radius + p.radius + 16.0 for sg in getattr(self.world, 'seagrass_patches', ())):
                        prompts.append("[Q] Graze Seagrass")
                    if self.world.season == "winter" and self.world.river.is_in_left_pond(p.x):
                        prompts.append("[E] Spawn / Fertilize Eggs")
                else:
                    if getattr(p, 'underwater', False):
                        prompts.append("Diving Underwater (Safe)")
                    elif p.dive_cooldown <= 0:
                        prompts.append("[Space] Dive Underwater")
                if p.state == "SLEEPING":
                    prompts.append("[R] or [WASD] Wake Up")
                else:
                    prompts.append("[R] Rest in Spot")
            elif p.species == 'squirrel':
                if getattr(p, 'underground_mode', False):
                    prompts.append("[Q] Steal Food  |  [Shift] Tunnel Sprint  |  [B] Exit at Hole")
                elif getattr(p, 'in_tree_cache', False):
                    tr_c = getattr(p, 'in_tree', None)
                    c_n = len(getattr(tr_c, 'cached_food', ())) if tr_c is not None else 0
                    prompts.append(f"[Q] Store/Take ({c_n}/{config.SQUIRREL_TREE_CACHE_MAX_FOOD})  |  [N] Line Walls  |  [B] Exit")
                    if is_night:
                        prompts.append("[R] Sleep Night")
                elif getattr(p, 'in_tree', None) is not None:
                    tr_c = p.in_tree
                    if getattr(tr_c, 'has_squirrel_cache', False):
                        if tr_c.is_cache_owner(p) and getattr(p, 'carried_food', 0) > 0 and len(tr_c.cached_food) < tr_c.cache_max_food:
                            prompts.append(f"[Q] Stash in Cache ({len(tr_c.cached_food)}/{tr_c.cache_max_food})  |  [B] Enter Cache")
                        else:
                            prompts.append("[B] Enter Tree Cache  |  [Q] Store/Steal Food")
                    else:
                        d_lbl = "Hold [B] Dig Decoy Cache" if (getattr(p, 'home_cache_tree', None) is not None and not getattr(p.home_cache_tree, 'dead', True)) else "Hold [B] Dig Tree Cache"
                        prompts.append(d_lbl)
                    prompts.append(f"[N] Build/Upgrade Drey ({config.SQUIRREL_DREY_MAX_STICKS} Stk = Enclosed)  |  [G] Lunge")
                    if getattr(tr_c, 'is_mega', False):
                        cur_lv = getattr(p, 'tree_level', 1)
                        if cur_lv >= tr_c.levels:
                            prompts.append(f"Mega L{cur_lv}/{tr_c.levels}: [Shift+C] Down  |  [G] Jump Off")
                        else:
                            prompts.append(f"Mega L{cur_lv}/{tr_c.levels}: [C] Climb Up  |  [Shift+C] Down")
                    else:
                        prompts.append("[C] Climb Down")
                    if is_night:
                        prompts.append("[R] Sleep Night")
                else:
                    if any(not getattr(tr, 'dead', True) and math.hypot(tr.x - p.x, tr.y - p.y) <= tr.radius + p.radius + config.PLAYER_SQUIRREL_TREE_CLIMB_RANGE for tr in self.world.trees):
                        prompts.append("[C] Climb Tree")
                    mat_tot = p._nest_material_total() if hasattr(p, '_nest_material_total') else getattr(p, 'carried_sticks', 0)
                    if mat_tot < config.NEST_DREY_MAX_CARRY_TOTAL:
                        prompts.append(f"Hold [N] (~1s) Gather Stk/Rk/Md/Grs ({mat_tot}/{config.NEST_DREY_MAX_CARRY_TOTAL})")
                    if any(b.entrance_at(p.x, p.y, margin=p.radius + config.PLAYER_BURROW_INTERACT_RANGE) is not None for b in getattr(self.world, 'burrows', ()) if not getattr(b, 'dead', False)):
                        prompts.append("[B] Sneak Into Burrow")
                    if getattr(p, 'hunger', 0) >= p.max_hunger * config.SQUIRREL_CARRY_HUNGER_RATIO and getattr(p, 'carried_food', 0) < config.SQUIRREL_MAX_CARRIED_FOOD:
                        prompts.append("[Q] Pick Up Nut/Berry (Stash)  |  [Y] Bite")
                    else:
                        prompts.append("[Q] Eat / [Shift+Q] Carry Food  |  [Y] Bite")
                    if p.is_near_water(self.world) and p.thirst < p.max_thirst - 0.5:
                        prompts.append("[Q] Drink Water")
                    if p.find_nearby_mate(self.world, self.animals) is not None:
                        prompts.append("[E] Mate")
            elif p.species == 'beaver':
                dam = getattr(p, 'home_dam', None) or min((d for d in getattr(self.world, 'beaver_dams', ()) if not d.dead), key=lambda d: (d.x - p.x) ** 2 + (d.y - p.y) ** 2, default=None)
                if getattr(p, 'in_dam', False):
                    if (getattr(p, 'carried_sticks', 0) > 0 or getattr(p, 'carried_pebbles', 0) > 0) and dam is not None:
                        prompts.append("[Q] Repair Dam")
                    elif dam is not None and dam.food_stored > 0 and p.hunger < p.max_hunger - 0.5:
                        prompts.append(f"[Q] Eat Bark ({dam.food_stored}/{dam.max_food})")
                    if self.world.season == "winter":
                        prompts.append("[E] Mate in Dam")
                    if is_night:
                        prompts.append("[R] Sleep Until Morning")
                    prompts.append("[B] Dive Exit Dam")
                else:
                    d_margin = p.radius + config.PLAYER_BEAVER_DAM_RANGE
                    if dam is not None:
                        in_range = math.hypot(dam.x - p.x, dam.y - p.y) <= dam.radius + d_margin
                        st = getattr(dam, 'stage', 'complete')
                        if in_range:
                            if st == 'foundation' and getattr(p, 'carried_pebbles', 0) > 0:
                                prompts.append(f"[Q] Lay Rocks ({dam.rocks_placed}/{dam.rocks_needed})")
                            elif st == 'building' and getattr(p, 'carried_sticks', 0) > 0:
                                prompts.append(f"[Q] Add Sticks ({dam.sticks_placed}/{dam.sticks_needed})")
                            elif getattr(p, 'carried_sticks', 0) > 0 or getattr(p, 'carried_pebbles', 0) > 0:
                                prompts.append("[Q] Repair Dam")
                        if st == 'complete' and dam.at_underwater_entrance(p.x, p.y, margin=d_margin):
                            prompts.append("[B] Enter Dam" if getattr(p, 'underwater', False) else "[Space] Dive to Enter Dam [B]")
                    elif self.world.season == "spring" and self.world.in_water(p.x, p.y):
                        prompts.append("[B] Pick Dam Site Here")
                    if getattr(p, 'underwater', False):
                        prompts.append("[Space] Surface")
                    elif self.world.in_water(p.x, p.y):
                        prompts.append("[Space] Dive Underwater")
                    if not getattr(p, 'underwater', False):
                        if any(not getattr(b, 'dead', False) and getattr(b, 'pebbles', 0) > 0 and math.hypot(b.x - p.x, b.y - p.y) <= b.radius + p.radius + config.PLAYER_EAT_MARGIN for b in getattr(self.world, 'boulders', ())):
                            prompts.append("[Q] Gather Pebbles")
                        else:
                            prompts.append("[Q] Gather Sticks / Bark")
                        if p.is_near_water(self.world) and p.thirst < p.max_thirst - 0.5:
                            prompts.append("[Q] Drink Water")
            else:
                if p.state == "SLEEPING":
                    prompts.append("[R] or [WASD] Wake Up")
                else:
                    edible, ed_label = p.find_nearby_edible(self.world)
                    if edible is not None:
                        prompts.append(f"[Q] Eat {ed_label}")
                    if p.is_near_water(self.world):
                        prompts.append("[Q] Drink Water")
                    mate_cand = p.find_nearby_mate(self.world, self.animals)
                    if mate_cand is not None:
                        prompts.append("[E] Mate")
                    if p.tiredness <= config.DEER_TIRED_THRESHOLD:
                        prompts.append("[R] Sleep / Rest")
            if prompts:
                p_text = "   |   ".join(prompts)
                p_surf = self.font.render(p_text, True, (248, 246, 210))
                pw, ph = p_surf.get_width() + 28, 32
                pr = pygame.Rect((config.VIEW_WIDTH - pw) // 2, config.VIEW_HEIGHT - 74, pw, ph)
                pill = pygame.Surface((pw, ph), pygame.SRCALPHA)
                pill.fill((22, 34, 24, 210))
                pygame.draw.rect(pill, (224, 212, 118, 230), (0, 0, pw, ph), 2, border_radius=10)
                self.screen.blit(pill, pr.topleft)
                self.screen.blit(p_surf, p_surf.get_rect(center=pr.center))

        if self._player_toast[1] > 0 and self._player_toast[0]:
            t_surf = self.font.render(self._player_toast[0], True, (250, 248, 234))
            tw, th = t_surf.get_width() + 28, 34
            tr = pygame.Rect((config.VIEW_WIDTH - tw) // 2, 18, tw, th)
            toast_box = pygame.Surface((tw, th), pygame.SRCALPHA)
            toast_box.fill((24, 38, 28, 215))
            pygame.draw.rect(toast_box, (148, 216, 152, 220), (0, 0, tw, th), 2, border_radius=10)
            self.screen.blit(toast_box, tr.topleft)
            self.screen.blit(t_surf, t_surf.get_rect(center=tr.center))

        # Bottom controls legend
        if p.species == 'rabbit':
            ctrl_text = "[WASD] Move  |  [Space] Sprint  |  [Q] Forage/Room Food  |  [G] Stomp  [Y] Bite  [H] Alarm  |  Hold [B] Dig/Exit Hole/Unblock  |  [V]/Hold [V] Tunnel/Room  [1/2/3] Dedicate"
        elif p.species == 'fox':
            ctrl_text = "[WASD] Move  |  [Space] Sprint  |  [Shift] Crouch  |  [Q] Bite  |  Hold [B] Dig Den / [B] Raid Burrow  |  [V]/Hold [V] Den Room [1/3]  |  [R] Sleep  [E] Breed"
        elif p.species == 'wolf':
            ctrl_text = "[WASD] Move  |  [Space] Sprint  |  [Q] Eat Meat/Drink  |  [G] Lunge  [Shift+G] Ambush  [Y] Scratch  [Z] Bark  |  [H] Howl  |  [E] Mate"
        elif p.species == 'bear':
            ctrl_text = "[WASD] Move  |  [Space] Sprint  |  [Q] Lunge / Eat / Drink  |  [R] Sleep Night  |  [E] Mate (Fall)  |  [Esc] Quit"
        elif p.species == 'sparrow':
            ctrl_text = "[WASD] Move  |  [Space] Fly / Land  |  [Q] Berries/Nuts / Defend  |  [N] Sticks/Nest  |  [E] Lay Eggs  |  [R] Sleep Night"
        elif p.species == 'hawk':
            ctrl_text = "[WASD] Move  |  [Space] Fly / Land  |  [Q] Dive / Meat  |  [N] Sticks/Nest  |  [E] Lay Eggs  |  [R] Sleep Night"
        elif p.species == 'vulture':
            ctrl_text = "[WASD] Move  |  [Space] Fly / Land  |  [Q] Meat/Bones / Defend  |  [N] Sticks/Nest  |  [E] Lay Eggs  |  [R] Sleep Night"
        elif p.species == 'snake':
            ctrl_text = "[WASD] Move / Aim  |  [Space] Hide Cover  |  [B] Raid Burrow  |  [Q] Lunge / Drink  |  [E] Winter Den Breed  |  [R] Sleep / Skip Winter"
        elif p.species == 'fish':
            if getattr(self.world.river, 'has_end_lakes', False):
                ctrl_text = "[WASD] Swim  |  [G] Jump Water  |  [Q] Graze Seagrass  |  [Space] Dive  |  [R] Rest  |  [E] Winter Pond Breed"
            else:
                ctrl_text = "[WASD] Swim in River  |  [Space] Dive (Evade Predators)  |  [R] Sleep in Spot (Watch Out!)  |  [Esc] Quit"
        elif p.species == 'squirrel':
            ctrl_text = "[WASD] Move  |  [Space] Sprint  |  [C] Climb Tree  |  Hold [B] Dig Cache / [B] Enter Cache & Burrow  |  [G] Tree Lunge  |  [Q] Food/Cache  [Y] Bite"
        elif p.species == 'beaver':
            ctrl_text = "[WASD] Move  |  [Space] Sprint/Dive  |  [Q] Pebbles/Sticks/Dam  |  [B] Start/Dive Dam  |  [R] Sleep (In Dam)  |  [E] Winter Mate"
        elif p.species == 'deer':
            ctrl_text = "[WASD] Move  |  [Space] Sprint  |  [Q] Eat / Drink  |  [G] Headbutt  [Y] Kick  |  [R] Sleep  |  [E] Mate (Fall)"
        else:
            ctrl_text = "[WASD] Move  |  [Space] Sprint  |  [Q] Eat / Drink  |  [R] Sleep  |  [E] Mate (Fall)  |  [Esc] Quit"
        c_extra = "  |  [F] Juke  [T] Territory  [Z] Group Posture  [C] Threaten  [X] Yield  [P] Found  [L] Leave"
        c_surf = self.small_font.render(ctrl_text + c_extra, True, (220, 232, 222))
        cw = c_surf.get_width() + 24
        cr = pygame.Rect((config.VIEW_WIDTH - cw) // 2, config.VIEW_HEIGHT - 34, cw, 26)
        c_bg = pygame.Surface((cw, 26), pygame.SRCALPHA)
        c_bg.fill((12, 18, 14, 195))
        self.screen.blit(c_bg, cr.topleft)
        self.screen.blit(c_surf, c_surf.get_rect(center=cr.center))

        # Death / Game Over overlay
        if p.dead:
            if self._player_death_overlay is None:
                ov = pygame.Surface((460, 210), pygame.SRCALPHA)
                ov.fill((16, 12, 14, 228))
                pygame.draw.rect(ov, (206, 92, 92, 235), (0, 0, 460, 210), 2, border_radius=12)
                self._player_death_overlay = ov
            ox = (config.VIEW_WIDTH - 460) // 2
            oy = (config.VIEW_HEIGHT - 210) // 2
            self.screen.blit(self._player_death_overlay, (ox, oy))
            d_title = self.heading_font.render("You Died", True, (248, 142, 142))
            self.screen.blit(d_title, d_title.get_rect(center=(config.VIEW_WIDTH // 2, oy + 40)))
            cause = getattr(p, 'death_cause', None) or "unknown causes"
            days_survived = self._player_ticks_alive / max(1, config.FULL_DAY_LENGTH)
            d_cause = self.font.render(f"Cause: {cause}", True, (238, 226, 226))
            d_stats = self.font.render(
                f"Survived {days_survived:.1f} days  |  Offspring: {getattr(p, 'player_offspring_count', 0)}",
                True, (212, 218, 212)
            )
            d_opt = self.font.render("[O] Watch as Observer   |   [Esc] Quit", True, (186, 232, 188))
            self.screen.blit(d_cause, d_cause.get_rect(center=(config.VIEW_WIDTH // 2, oy + 86)))
            self.screen.blit(d_stats, d_stats.get_rect(center=(config.VIEW_WIDTH // 2, oy + 120)))
            self.screen.blit(d_opt, d_opt.get_rect(center=(config.VIEW_WIDTH // 2, oy + 168)))

    def draw_ui(self):
        if self.is_player_view():
            self._draw_player_ui()
            return

        counts = {
            'rabbit': 0, 'deer': 0, 'wolf': 0, 'bear': 0,
            'fish': 0, 'snake': 0, 'sparrow': 0, 'hawk': 0,
            'vulture': 0, 'squirrel': 0, 'beaver': 0, 'fox': 0,
            'house_cat': 0, 'bear_cat': 0,
        }
        for a in self.animals:
            sp = a.species
            if sp in counts:
                counts[sp] += 1
        dams = [d for d in getattr(self.world, 'beaver_dams', ()) if not getattr(d, 'dead', False)]
        dam_str = f" ({len(dams)} dam{'s' if len(dams) != 1 else ''})" if dams else " (0 dams)"

        time_of_day = self.world.get_time_of_day().capitalize()
        day_num = self.world.get_day_number()
        year_num = getattr(self.world, 'year', 1)
        mode_tag = "Large 9x" if self.is_large_world else "Base"
        ui_texts = [
            f"[{mode_tag}] Year {year_num} | {self.world.season.capitalize()} Day {day_num}/{config.DAYS_PER_SEASON} - {time_of_day} (Tick: {self.world.season_tick}/{config.SEASON_LENGTH})",
            f"Rabbits: {counts['rabbit']}",
            f"Squirrels: {counts['squirrel']}",
            f"Beavers: {counts['beaver']}{dam_str}",
            f"Deers: {counts['deer']}",
            f"Foxes: {counts['fox']}",
            f"Wolves: {counts['wolf']}",
            f"Bears: {counts['bear']}",
            f"Fish: {counts['fish']}",
            f"Snakes: {counts['snake']}",
            f"Sparrows: {counts['sparrow']}",
            f"Hawks: {counts['hawk']}",
            f"Vultures: {counts['vulture']}",
            f"Trees: {len(self.world.trees)} | Bushes: {len(self.world.bushes)}"
        ]
        if counts['house_cat'] > 0:
            cat_ref = self.house_cat
            if cat_ref is not None and not getattr(cat_ref, 'dead', False):
                mode = getattr(cat_ref, 'weight_mode', 'gaining')
                if mode == "max_hold":
                    phase_tag = "MAX! Judged"
                elif mode == "slimming":
                    phase_tag = "Slimming"
                elif mode == "skinny_hold":
                    phase_tag = "Tiny!"
                else:
                    phase_tag = f"Berries: {cat_ref.berries_eaten}"
                ui_texts.append(f"Fluffy Cat: {counts['house_cat']} (Size: {cat_ref.fat_scale:.1f}x, {phase_tag})")
            else:
                ui_texts.append(f"Fluffy Cat: {counts['house_cat']}")
        if counts['bear_cat'] > 0:
            ui_texts.append(f"Bear-Cats: {counts['bear_cat']}")

        line_surfs = []
        max_w = 0
        for idx, text in enumerate(ui_texts):
            cached = self._ui_line_cache.get(idx)
            if cached is None or cached[0] != text:
                surf = self.font.render(text, True, (0, 0, 0))
                self._ui_line_cache[idx] = (text, surf)
            else:
                surf = cached[1]
            line_surfs.append(surf)
            w = surf.get_width()
            if w > max_w:
                max_w = w

        if self.is_large_world:
            panel_size = (max_w + 18, len(ui_texts) * 25 + 12)
            if panel_size != self._ui_panel_size or self._ui_panel_surf is None:
                self._ui_panel_size = panel_size
                self._ui_panel_surf = pygame.Surface(panel_size, pygame.SRCALPHA)
                self._ui_panel_surf.fill((255, 255, 255, 148))
            self.screen.blit(self._ui_panel_surf, (4, 4))

        y_offset = 10
        for surf in line_surfs:
            self.screen.blit(surf, (10, y_offset))
            y_offset += 25

        if self.is_large_world:
            self._draw_minimap()

    def run(self, ticks=None):
        if not self.running:
            pygame.quit()
            return

        tick_count = 0
        while self.running:
            if ticks and tick_count >= ticks:
                break

            if not self.headless:
                player_view = self.is_player_view()
                for event in pygame.event.get():
                    if event.type == pygame.QUIT:
                        self.running = False
                    elif event.type == pygame.KEYDOWN:
                        if event.key == pygame.K_ESCAPE:
                            self.running = False
                        elif player_view and self.player_animal.dead:
                            if event.key == pygame.K_o:
                                self.observer_after_death = True
                        elif player_view:
                            if event.key == pygame.K_SPACE:
                                if self.player_animal.species in ('sparrow', 'hawk', 'vulture'):
                                    ok, msg = self.player_animal.player_toggle_flight(self.world)
                                    if msg:
                                        self._player_toast = (msg, 150)
                                elif self.player_animal.species == 'snake':
                                    ok, msg = self.player_animal.player_toggle_hide(self.world)
                                    if msg:
                                        self._player_toast = (msg, 150)
                                elif self.player_animal.species == 'fish':
                                    ok, msg = self.player_animal.player_dive(self.world)
                                    if msg:
                                        self._player_toast = (msg, 130)
                                elif (
                                    self.player_animal.species == 'beaver'
                                    and not getattr(self.player_animal, 'in_dam', False)
                                    and (getattr(self.player_animal, 'underwater', False) or self.world.in_water(self.player_animal.x, self.player_animal.y))
                                ):
                                    ok, msg = self.player_animal.player_dive(self.world)
                                    if msg:
                                        self._player_toast = (msg, 130)
                            elif event.key == pygame.K_c:
                                pa_c = self.player_animal
                                keys_now = pygame.key.get_pressed()
                                mega_down = bool(keys_now[pygame.K_LSHIFT] or keys_now[pygame.K_RSHIFT])
                                mega_t = getattr(pa_c, 'in_tree', None) or getattr(pa_c, 'climbing_tree', None)
                                if pa_c.species == 'bear':
                                    ok, msg = pa_c.player_toggle_tree_c(self.world)
                                elif (
                                    mega_t is not None
                                    and getattr(mega_t, 'levels', 1) >= 2
                                    and pa_c.species in ('squirrel', 'snake', 'sparrow', 'hawk', 'vulture')
                                ):
                                    cur_lv = getattr(pa_c, 'tree_level', 1)
                                    if mega_down:
                                        if cur_lv > 1:
                                            ok, msg = pa_c.step_mega_tree_climb(self.world, -1)
                                        elif pa_c.species == 'squirrel':
                                            ok, msg = pa_c.player_toggle_tree_c(self.world)
                                        elif pa_c.species == 'snake':
                                            pa_c._leave_cover()
                                            pa_c.cover_type = None
                                            pa_c.cover_obj = None
                                            pa_c.cover_pos = None
                                            pa_c.tree_level = 1
                                            pa_c.state = "ROAMING"
                                            ok, msg = True, "Climbed down from mega tree!"
                                        else:
                                            pa_c.in_tree = None
                                            pa_c.perch_position = None
                                            pa_c.is_hidden = False
                                            pa_c.tree_level = 1
                                            pa_c.state = "FORAGING"
                                            ok, msg = True, "Hopped down from mega tree!"
                                    else:
                                        ok, msg = pa_c.step_mega_tree_climb(self.world, 1)
                                elif pa_c.species == 'squirrel':
                                    ok, msg = pa_c.player_toggle_tree_c(self.world)
                                elif pa_c.species == 'snake' and mega_t is None and not getattr(pa_c, 'is_hidden', False):
                                    near_mt = next(
                                        (
                                            tr for tr in getattr(self.world, 'mega_trees', ())
                                            if not getattr(tr, 'dead', True)
                                            and math.hypot(tr.x - pa_c.x, tr.y - pa_c.y) <= tr.radius + pa_c.radius + config.PLAYER_SNAKE_COVER_RANGE
                                        ),
                                        None,
                                    )
                                    if near_mt is not None:
                                        pa_c.cover_type = "tree"
                                        pa_c.cover_obj = near_mt
                                        pa_c.cover_pos = (near_mt.x, near_mt.y)
                                        pa_c._enter_cover("tree", near_mt, pa_c.cover_pos)
                                        pa_c.state = "HIDING"
                                        ok, msg = True, "Climbed onto Mega Tree Level 1/3 ([C] Up | [Shift+C] Down)"
                                    else:
                                        ok, msg = pa_c.player_posture_external_c(self.world, self.animals)
                                else:
                                    ok, msg = pa_c.player_posture_external_c(self.world, self.animals)
                                if msg:
                                    self._player_toast = (msg, 150)
                            elif event.key in (pygame.K_u, pygame.K_PAGEUP, pygame.K_j, pygame.K_PAGEDOWN):
                                d_dir = 1 if event.key in (pygame.K_u, pygame.K_PAGEUP) else -1
                                pa_ej = self.player_animal
                                ok, msg = (False, None)
                                if pa_ej.species in ('sparrow', 'hawk', 'vulture') and hasattr(pa_ej, 'player_change_flight_elevation'):
                                    ok, msg = pa_ej.player_change_flight_elevation(self.world, d_dir)
                                elif pa_ej.species == 'rabbit' and getattr(pa_ej, 'underground_mode', False) and hasattr(pa_ej, 'player_change_burrow_depth'):
                                    ok, msg = pa_ej.player_change_burrow_depth(self.world, d_dir)
                                if msg:
                                    self._player_toast = (msg, 150)
                            elif event.key == pygame.K_b:
                                pa_b = self.player_animal
                                ok, msg = (False, None)
                                if hasattr(pa_b, 'player_burrow_action_b'):
                                    ok, msg = pa_b.player_burrow_action_b(self.world, self.animals)
                                if not ok and msg is None and hasattr(pa_b, 'player_toggle_cave_b'):
                                    ok, msg = pa_b.player_toggle_cave_b(self.world)
                                if msg:
                                    self._player_toast = (msg, 160)
                            elif event.key == pygame.K_f:
                                ok, msg = self.player_animal.player_juke_f(self.world)
                                if msg:
                                    self._player_toast = (msg, 140)
                            elif event.key == pygame.K_g:
                                keys_now = pygame.key.get_pressed()
                                if self.player_animal.species == 'deer':
                                    ok, msg = self.player_animal.player_headbutt_g(self.world, self.animals)
                                elif self.player_animal.species == 'wolf':
                                    self.player_animal.player_input['sneak'] = bool(keys_now[pygame.K_LSHIFT] or keys_now[pygame.K_RSHIFT])
                                    ok, msg = self.player_animal.player_lunge_g(self.world, self.animals)
                                elif self.player_animal.species == 'rabbit':
                                    ok, msg = self.player_animal.player_stomp_g(self.world, self.animals)
                                elif self.player_animal.species == 'squirrel':
                                    ok, msg = self.player_animal.player_lunge_g(self.world, self.animals)
                                elif self.player_animal.species == 'fish':
                                    ok, msg = self.player_animal.player_jump_g(self.world, self.animals)
                                else:
                                    ok, msg = self.player_animal.player_defensive_strike_g(self.world, self.animals)
                                if msg:
                                    self._player_toast = (msg, 150)
                            elif event.key == pygame.K_y:
                                ok, msg = self.player_animal.player_secondary_attack_y(self.world, self.animals)
                                if msg:
                                    self._player_toast = (msg, 150)
                            elif event.key == pygame.K_p:
                                ok, msg = self.player_animal.player_found_group_p(self.world, self.animals)
                                if msg:
                                    self._player_toast = (msg, 170)
                            elif event.key == pygame.K_l:
                                ok, msg = self.player_animal.player_leave_group_l(self.world, self.animals)
                                if msg:
                                    self._player_toast = (msg, 170)
                            elif event.key == pygame.K_t:
                                ok, msg = self.player_animal.player_mark_territory_t(self.world, self.animals)
                                if msg:
                                    self._player_toast = (msg, 160)
                            elif event.key == pygame.K_z:
                                ok, msg = self.player_animal.player_posture_z(self.world, self.animals)
                                if msg:
                                    self._player_toast = (msg, 150)
                            elif event.key == pygame.K_x:
                                ok, msg = self.player_animal.player_submit_x(self.world, self.animals)
                                if msg:
                                    self._player_toast = (msg, 150)
                            elif event.key == pygame.K_h:
                                is_sh, _ = self._is_player_sheltered_for_torpor()
                                is_snake_wait = (self.player_animal.species == 'snake' and self.world.season != "winter" and getattr(self.player_animal, 'is_hidden', False))
                                if self.player_animal.species == 'wolf' and not (is_sh and (self.world.season == "winter" or getattr(self.world, 'weather', '') == "snow")):
                                    ok, msg = self.player_animal.player_howl(self.world, self.animals)
                                elif self.player_animal.species == 'rabbit' and not is_sh:
                                    ok, msg = self.player_animal.player_rabbit_alarm_h(self.world, self.animals)
                                elif is_sh or is_snake_wait or self.player_animal.species == 'snake':
                                    ok, msg = self.player_torpor_or_wait()
                                else:
                                    ok, msg = self.player_animal.player_alert_call_g(self.world, self.animals)
                                if msg:
                                    self._player_toast = (msg, 180)
                            elif event.key == pygame.K_v and self.player_animal.species in ('rabbit', 'fox'):
                                ok, msg = self.player_animal.player_toggle_underground_v(self.world)
                                if msg:
                                    self._player_toast = (msg, 180)
                            elif (
                                event.key in (pygame.K_1, pygame.K_KP1, pygame.K_2, pygame.K_KP2, pygame.K_3, pygame.K_KP3)
                                and getattr(self.player_animal, 'underground_mode', False)
                                and hasattr(self.player_animal, 'player_dedicate_room')
                            ):
                                p_map = {
                                    pygame.K_1: 'sleep', pygame.K_KP1: 'sleep',
                                    pygame.K_2: 'food', pygame.K_KP2: 'food',
                                    pygame.K_3: 'nursery', pygame.K_KP3: 'nursery',
                                }
                                ok, msg = self.player_animal.player_dedicate_room(p_map[event.key], self.world)
                                if msg:
                                    self._player_toast = (msg, 180)
                            elif event.key == pygame.K_n and self.player_animal.species in ('sparrow', 'hawk', 'vulture'):
                                ok, msg = self.player_animal.player_bird_stick_n(self.world, self.animals)
                                if msg:
                                    self._player_toast = (msg, 160)
                            elif event.key == pygame.K_n and hasattr(self.player_animal, 'player_build_material_n'):
                                ok, msg = self.player_animal.player_build_material_n(self.world, self.animals)
                                if msg:
                                    self._player_toast = (msg, 170)
                            elif event.key == pygame.K_r:
                                is_sh, _ = self._is_player_sheltered_for_torpor()
                                if self.player_animal.species in ('deer', 'fish'):
                                    ok, msg = self.player_animal.player_toggle_sleep(self.world)
                                elif self.player_animal.species == 'snake' and self.world.season == "winter" and self.player_animal.is_at_snake_den(self.world) is not None:
                                    ok, msg = self.player_skip_winter()
                                elif is_sh and self.world.season == "winter" and self.world.get_day_tick() < config.DAY_LENGTH:
                                    ok, msg = self.player_torpor_or_wait()
                                else:
                                    ok, msg = self.player_sleep_through_night()
                                if msg:
                                    self._player_toast = (msg, 180)
                            elif event.key == pygame.K_q:
                                if self.player_animal.state == "SLEEPING" and not getattr(self.player_animal, 'is_hidden', False):
                                    self.player_animal.state = "PERCHED" if (self.player_animal.species in ('sparrow', 'hawk', 'vulture') and getattr(self.player_animal, 'in_tree', None) is not None) else "FORAGING"
                                keys_now = pygame.key.get_pressed()
                                is_fox_sneaking = (
                                    self.player_animal.species == 'fox'
                                    and bool(keys_now[pygame.K_LSHIFT] or keys_now[pygame.K_RSHIFT])
                                    and not getattr(self.player_animal, 'in_burrow', False)
                                )
                                if not is_fox_sneaking:
                                    ok, msg = self.player_animal.player_interact_q(self.world, self.animals)
                                    if msg:
                                        self._player_toast = (msg, 140)
                                    self.player_animal.player_action_cd = config.PLAYER_ACTION_COOLDOWN
                            elif event.key == pygame.K_e:
                                if self.player_animal.state == "SLEEPING" and not getattr(self.player_animal, 'is_hidden', False):
                                    self.player_animal.state = "PERCHED" if (self.player_animal.species in ('sparrow', 'hawk', 'vulture') and getattr(self.player_animal, 'in_tree', None) is not None) else "FORAGING"
                                ok, msg = self.player_animal.player_mate(self.world, self.animals)
                                if msg:
                                    self._player_toast = (msg, 180)
                    elif (not player_view) and self.is_large_world:
                        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                            if self.minimap_rect.collidepoint(event.pos):
                                self.minimap_dragging = True
                                self._pan_to_minimap_pos(*event.pos)
                            else:
                                self.dragging = True
                                self.drag_last_pos = event.pos
                        elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                            self.dragging = False
                            self.minimap_dragging = False
                        elif event.type == pygame.MOUSEMOTION:
                            if self.minimap_dragging:
                                self._pan_to_minimap_pos(*event.pos)
                            elif self.dragging:
                                mx, my = event.pos
                                lx, ly = self.drag_last_pos
                                self.camera_x -= (mx - lx)
                                self.camera_y -= (my - ly)
                                self._clamp_camera()
                                self.drag_last_pos = (mx, my)

                if player_view and not self.player_animal.dead:
                    keys = pygame.key.get_pressed()
                    dx = (-1.0 if (keys[pygame.K_a] or keys[pygame.K_LEFT]) else 0.0) + (
                        1.0 if (keys[pygame.K_d] or keys[pygame.K_RIGHT]) else 0.0
                    )
                    dy = (-1.0 if (keys[pygame.K_w] or keys[pygame.K_UP]) else 0.0) + (
                        1.0 if (keys[pygame.K_s] or keys[pygame.K_DOWN]) else 0.0
                    )
                    if dx != 0.0 or dy != 0.0:
                        if self.player_animal.species in ('sparrow', 'hawk', 'vulture') and getattr(self.player_animal, 'in_tree', None) is not None and not getattr(self.player_animal, 'flying', False):
                            if self.player_animal.state == "SLEEPING":
                                self.player_animal.state = "PERCHED"
                        elif self.player_animal.species == 'snake' and getattr(self.player_animal, 'is_hidden', False):
                            if self.player_animal.state == "SLEEPING":
                                self.player_animal.state = "HIDING"
                        elif self.player_animal.species == 'squirrel' and getattr(self.player_animal, 'in_tree', None) is not None:
                            if self.player_animal.state == "SLEEPING":
                                self.player_animal.state = "HIDING_IN_CACHE" if getattr(self.player_animal, 'in_tree_cache', False) else "HIDING_IN_TREE"
                        elif self.player_animal.species == 'beaver' and (
                            getattr(self.player_animal, 'in_dam', False)
                            or getattr(self.player_animal, 'underwater', False)
                        ):
                            if getattr(self.player_animal, 'underwater', False) and self.player_animal.state == "SLEEPING":
                                self.player_animal.state = "DIVING"
                            elif getattr(self.player_animal, 'in_dam', False) and self.player_animal.state == "SLEEPING":
                                self.player_animal.state = "HIDING_IN_DAM"
                        elif getattr(self.player_animal, 'underground_mode', False):
                            pass
                        elif self.player_animal.species == 'fish':
                            if self.player_animal.state == "SLEEPING":
                                self.player_animal.state = "CALM"
                        else:
                            if self.player_animal.state == "SLEEPING":
                                self.player_animal.state = "FORAGING"
                            if getattr(self.player_animal, 'in_log', None) is not None and hasattr(self.player_animal, 'exit_fallen_log'):
                                self.player_animal.exit_fallen_log()
                            if getattr(self.player_animal, 'in_burrow', False) and hasattr(self.player_animal, '_leave_burrow'):
                                self.player_animal._leave_burrow(self.world)
                            if getattr(self.player_animal, 'is_hidden', False):
                                self.player_animal.is_hidden = False
                    self.player_animal.player_input = {
                        'dx': dx,
                        'dy': dy,
                        'sprint': bool(keys[pygame.K_SPACE]),
                        'sneak': bool(keys[pygame.K_LSHIFT] or keys[pygame.K_RSHIFT]),
                        'hold_q': bool(keys[pygame.K_q]),
                        'hold_b': bool(keys[pygame.K_b]),
                        'hold_v': bool(keys[pygame.K_v]),
                        'hold_n': bool(keys[pygame.K_n]),
                    }
                    if keys[pygame.K_q] and self.player_animal.species in ('deer', 'rabbit') and self.player_animal.player_action_cd <= 0:
                        ok, msg = self.player_animal.player_interact_q(self.world, self.animals)
                        if ok and msg:
                            self._player_toast = (msg, 140)
                        self.player_animal.player_action_cd = config.PLAYER_ACTION_COOLDOWN
                elif (not player_view) and self.is_large_world:
                    keys = pygame.key.get_pressed()
                    pan_spd = 14.0
                    if keys[pygame.K_LEFT] or keys[pygame.K_a]:
                        self.camera_x -= pan_spd
                    if keys[pygame.K_RIGHT] or keys[pygame.K_d]:
                        self.camera_x += pan_spd
                    if keys[pygame.K_UP] or keys[pygame.K_w]:
                        self.camera_y -= pan_spd
                    if keys[pygame.K_DOWN] or keys[pygame.K_s]:
                        self.camera_y += pan_spd
                    self._clamp_camera()

            self.update()
            if not self.headless:
                self.render()
                frame_ms = self.clock.tick(config.FPS)
                target_ms = 1000.0 / max(1, config.FPS)
                if frame_ms <= 250:
                    raw_scale = max(1.0, min(2.2, frame_ms / target_ms))
                    self.sim_speed_scale = self.sim_speed_scale * 0.75 + raw_scale * 0.25
                self.world.sim_speed_scale = self.sim_speed_scale
            else:
                self.world.sim_speed_scale = 1.0

            tick_count += 1

        pygame.quit()

if __name__ == "__main__":
    sim = Simulator()
    sim.run()
