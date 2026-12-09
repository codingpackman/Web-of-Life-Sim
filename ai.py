import random
import math
import config
import world as world_mod
import math

class AnimalAI:
    def __init__(self, species, parents=None):
        self.species = species
        # Weights for different stimuli
        if parents and len(parents) == 2 and parents[0] and parents[1]:
            # Genetic crossover: average of parents + small mutation
            self.weights = {}
            all_keys = set(parents[0].ai.weights.keys()) | set(parents[1].ai.weights.keys())
            for key in all_keys:
                w0 = parents[0].ai.weights.get(key, 1.0)
                w1 = parents[1].ai.weights.get(key, 1.0)
                avg = (w0 + w1) / 2.0
                mutation = random.uniform(0.9, 1.1)
                self.weights[key] = avg * mutation
        else:
            self.weights = {
                'food': random.uniform(0.5, 1.5),
                'water': random.uniform(0.5, 1.5),
                'predator': random.uniform(-2.0, -1.0),
                'prey': random.uniform(1.0, 2.0),
                'friend': random.uniform(0.0, 0.5),
                'separation': random.uniform(0.5, 1.5),
                'alignment': random.uniform(0.5, 1.5),
                'cohesion': random.uniform(0.5, 1.5),
                'burrow': random.uniform(1.0, 2.0) if species == 'rabbit' else 0.0
            }
        self.memory_map = {} # grid-based spatial memory: {'danger_day': 0, 'danger_night': 0, 'food': 0, 'water': 0}
        self.grid_size = 50

        # Generational Memory Transfer
        if parents and len(parents) == 2 and parents[0] and parents[1]:
            parent_maps = [parents[0].ai.memory_map, parents[1].ai.memory_map]
            for p_map in parent_maps:
                for key, val in p_map.items():
                    if key not in self.memory_map:
                        self.memory_map[key] = {'danger_day': 0.0, 'danger_night': 0.0, 'food': 0.0, 'water': 0.0}
                    self.memory_map[key]['danger_day'] += val['danger_day'] * 0.25
                    self.memory_map[key]['danger_night'] += val['danger_night'] * 0.25
                    self.memory_map[key]['food'] += val['food'] * 0.25
                    self.memory_map[key]['water'] += val['water'] * 0.25

    def get_grid_key(self, x, y):
        return (int(x // self.grid_size), int(y // self.grid_size))

    def update_memory(self, x, y, value_change, stimulus_type='danger', is_night=False):
        key = self.get_grid_key(x, y)
        if key not in self.memory_map:
            self.memory_map[key] = {'danger_day': 0.0, 'danger_night': 0.0, 'food': 0.0, 'water': 0.0}


        # Learn from experience (Machine Learning lite)
        # Handle temporal splitting
        real_stimulus = 'danger_night' if stimulus_type == 'danger' and is_night else ('danger_day' if stimulus_type == 'danger' else stimulus_type)
        self.memory_map[key][real_stimulus] = min(
            25.0,
            self.memory_map[key][real_stimulus] + value_change,
        )

        if stimulus_type == 'danger' and value_change > 0:
            self.weights['predator'] = max(
                -4.5,
                self.weights['predator'] * 1.01,
            )
        elif stimulus_type == 'food' and value_change > 0:
            self.weights['food'] = min(4.5, self.weights['food'] * 1.01)

    def decay_memory(self, factor=0.99):
        if not self.memory_map:
            return
        to_del = []
        for key, mem in self.memory_map.items():
            mem['danger_day'] *= factor
            mem['danger_night'] *= factor
            mem['food'] *= factor
            mem['water'] *= factor
            if (
                mem['danger_day'] < 0.01
                and mem['danger_night'] < 0.01
                and mem['food'] < 0.01
                and mem['water'] < 0.01
            ):
                to_del.append(key)
        for key in to_del:
            del self.memory_map[key]

    def get_location_memory(self, x, y):
        key = self.get_grid_key(x, y)
        return self.memory_map.get(key, {'danger_day': 0.0, 'danger_night': 0.0, 'food': 0.0, 'water': 0.0})

    @staticmethod
    def _eff_detect_range(entity, world, target, base_range, dist=None):
        """Scale detection distance by elevation asymmetry (farther downhill, shorter uphill, wider when flying high)."""
        if dist is not None and not getattr(entity, 'flying', False):
            if dist <= base_range * 0.32 or dist >= base_range * 1.65:
                return base_range
        if not hasattr(world, 'elevation_vision_mult'):
            return base_range
        v_elev = world.get_entity_elevation(entity)
        t_elev = world.get_entity_elevation(target) if target is not None else v_elev
        mult = world.elevation_vision_mult(v_elev, target.x if target is not None else entity.x, target.y if target is not None else entity.y, t_elev)
        if getattr(entity, 'flying', False):
            g_e = world.get_land_elevation(entity.x, entity.y)
            mult *= (1.0 + max(0.0, v_elev - g_e) * float(getattr(config, 'BIRD_VISION_PER_ELEV_MULT', 0.18)))
        return base_range * mult

    def _npc_cliff_avoid(self, entity, world, fx, fy):
        """Keep NPCs from walking into >=2 cliff walls or falling off >=2 cliff drops (unless small prey fleeing/dehydrated)."""
        if entity.is_player or getattr(entity, 'flying', False) or getattr(entity, 'underground_mode', False) or entity.species == 'fish' or getattr(entity, 'in_cave', None) is not None:
            return fx, fy
        if (fx == 0.0 and fy == 0.0) or not hasattr(world, 'get_land_elevation'):
            return fx, fy
        cliff_mask = getattr(world, 'has_cliff_mask', None)
        if cliff_mask is not None:
            cs = world.elev_cell_size
            col = max(0, min(world.elev_cols - 1, int(entity.x // cs)))
            row = max(0, min(world.elev_rows - 1, int(entity.y // cs)))
            if not cliff_mask[row][col]:
                return fx, fy
        mag = math.hypot(fx, fy)
        if mag <= 1e-6:
            return fx, fy
        ux, uy = fx / mag, fy / mag
        cur_e = world.get_land_elevation(entity.x, entity.y)
        min_cliff = int(getattr(config, 'ELEV_CLIFF_JUMP_MIN', 2))
        probe = 28.0
        px = min(max(8.0, entity.x + ux * probe), config.SCREEN_WIDTH - 8.0)
        py = min(max(8.0, entity.y + uy * probe), config.SCREEN_HEIGHT - 8.0)
        next_e = world.get_land_elevation(px, py)
        allow_drop_small = (entity.species in ('rabbit', 'squirrel', 'snake') and entity.state in ("FLEEING", "DEHYDRATED", "STARVING"))
        too_high_up = (next_e - cur_e >= min_cliff)
        dangerous_drop = (cur_e - next_e >= min_cliff and not allow_drop_small)
        if not too_high_up and not dangerous_drop:
            return fx, fy
        # Steer consistently along safest tangential/slope heading (use previous velocity to avoid oscillation)
        vx_p = getattr(entity, 'vx', 0.0)
        vy_p = getattr(entity, 'vy', 0.0)
        best = None
        best_score = -1e9
        for ang_off in (0.78, -0.78, 1.48, -1.48, 2.25, -2.25, 3.14):
            ca, sa = math.cos(ang_off), math.sin(ang_off)
            rx = ux * ca - uy * sa
            ry = ux * sa + uy * ca
            tx = min(max(8.0, entity.x + rx * probe), config.SCREEN_WIDTH - 8.0)
            ty = min(max(8.0, entity.y + ry * probe), config.SCREEN_HEIGHT - 8.0)
            te = world.get_land_elevation(tx, ty)
            if (te - cur_e < min_cliff) and not (cur_e - te >= min_cliff and not allow_drop_small):
                sc = (rx * ux + ry * uy) * 0.6 + (rx * vx_p + ry * vy_p) * 0.5
                if sc > best_score:
                    best_score = sc
                    best = (rx, ry)
        if best is not None:
            return best
        return -ux, -uy

    @staticmethod
    def _are_deer_family(a, b):
        a_parents = getattr(a, 'parents', None) or []
        b_parents = getattr(b, 'parents', None) or []
        return (
            b in a_parents
            or a in b_parents
            or any(parent in b_parents for parent in a_parents)
            or getattr(a, 'mate', None) is b
            or getattr(b, 'mate', None) is a
            or any(getattr(parent, 'mate', None) is b for parent in a_parents)
            or any(getattr(parent, 'mate', None) is a for parent in b_parents)
        )

    @staticmethod
    def _is_wolf_prey(entity):
        if entity.species in ['rabbit', 'deer']:
            return True
        if entity.species == 'squirrel':
            return (
                getattr(entity, 'in_tree', None) is None
                and not getattr(entity, 'is_hidden', False)
            )
        if entity.species == 'beaver':
            return (
                not getattr(entity, 'is_hidden', False)
                and not getattr(entity, 'underwater', False)
                and not getattr(entity, 'in_dam', False)
            )
        if entity.species == 'fox':
            return (
                not getattr(entity, 'in_burrow', False)
                and not getattr(entity, 'is_hidden', False)
            )
        return (
            entity.species in ('sparrow', 'vulture')
            and not getattr(entity, 'flying', False)
            and getattr(entity, 'in_tree', None) is None
        )

    def _calculate_sparrow_force(self, entity, world, animals):
        if entity.is_stationary():
            return 0.0, 0.0

        if not getattr(entity, 'flying', False):
            if getattr(entity, 'is_hopping', False):
                return math.cos(entity.ground_heading), math.sin(entity.ground_heading)
            return 0.0, 0.0

        entity.flight_wave_phase += 0.11
        mob_target = getattr(entity, 'mob_target', None)
        if mob_target is not None and not getattr(mob_target, 'dead', True) and getattr(entity, 'mob_timer', 0) > 0:
            target = (mob_target.x, mob_target.y)
        else:
            target = getattr(entity, 'flight_target', None)
        dist = 0.0

        if target is not None:
            dx = target[0] - entity.x
            dy = target[1] - entity.y
            dist = math.hypot(dx, dy)
            target_angle = math.atan2(dy, dx) if dist > 0 else entity.flight_heading

            taper = min(1.0, max(0.0, (dist - 30.0) / 140.0))
            curve_offset = taper * (
                entity.flight_arc_sign * 0.42
                + math.sin(entity.flight_wave_phase) * 0.28
            )
            if entity.state == "FLEEING":
                curve_offset *= 0.45

            desired_angle = target_angle + curve_offset

            if entity.state == "SOCIALIZING" and getattr(entity, 'social_partners', None):
                partner_vx, partner_vy = 0.0, 0.0
                partner_count = 0
                for partner in entity.social_partners:
                    if not partner.dead and getattr(partner, 'flying', False):
                        pdx = partner.x - entity.x
                        pdy = partner.y - entity.y
                        pdist = math.hypot(pdx, pdy)
                        if 0 < pdist < 220:
                            if pdist < 22:
                                partner_vx -= pdx / pdist * 0.4
                                partner_vy -= pdy / pdist * 0.4
                            else:
                                partner_vx += pdx / pdist * 0.25
                                partner_vy += pdy / pdist * 0.25
                            partner_count += 1
                if partner_count > 0:
                    bx = math.cos(desired_angle) + partner_vx / partner_count
                    by = math.sin(desired_angle) + partner_vy / partner_count
                    if bx != 0 or by != 0:
                        desired_angle = math.atan2(by, bx)

        elif entity.state == "FLEEING" and getattr(entity, 'flee_direction', None) is not None:
            flee_dx, flee_dy = entity.flee_direction
            base_angle = math.atan2(flee_dy, flee_dx)
            desired_angle = base_angle + 0.25 * math.sin(entity.flight_wave_phase * 1.6)
        else:
            desired_angle = entity.flight_heading + math.sin(entity.flight_wave_phase * 0.5) * 0.08

        edge_margin = 85.0
        bx, by = 0.0, 0.0
        if entity.x < edge_margin:
            bx += (edge_margin - entity.x) / edge_margin
        elif entity.x > config.SCREEN_WIDTH - edge_margin:
            bx -= (entity.x - (config.SCREEN_WIDTH - edge_margin)) / edge_margin
        if entity.y < edge_margin:
            by += (edge_margin - entity.y) / edge_margin
        elif entity.y > config.SCREEN_HEIGHT - edge_margin:
            by -= (entity.y - (config.SCREEN_HEIGHT - edge_margin)) / edge_margin
        if bx != 0.0 or by != 0.0:
            blend_x = math.cos(desired_angle) + bx * 1.8
            blend_y = math.sin(desired_angle) + by * 1.8
            desired_angle = math.atan2(blend_y, blend_x)

        if target is not None:
            if dist < 25:
                max_turn = math.radians(45.0)
            elif dist < 50:
                max_turn = math.radians(24.0)
            elif dist < 90 or entity.state == "FLEEING":
                max_turn = math.radians(14.0)
            else:
                max_turn = math.radians(8.0)
        elif entity.state == "FLEEING":
            max_turn = math.radians(14.0)
        else:
            max_turn = math.radians(8.0)

        angle_delta = (desired_angle - entity.flight_heading + math.pi) % math.tau - math.pi
        entity.flight_heading += max(-max_turn, min(max_turn, angle_delta))
        return math.cos(entity.flight_heading), math.sin(entity.flight_heading)

    @staticmethod
    def _has_edible_plant_near(target, world):
        tx, ty = target
        plants = world.plant_hash.get_nearby(tx, ty) if hasattr(world, 'plant_hash') else (world.trees + world.bushes)
        for plant in plants:
            if not plant.dead and plant.food_count > 0:
                if (plant.x - tx) ** 2 + (plant.y - ty) ** 2 <= (plant.radius + 20) ** 2:
                    return True
        return False

    @staticmethod
    def _one_way_tunnel_step(entity, burrow, animals, attract_pt=None):
        """Move along dug burrow corridors obeying one-way thin-tunnel movement until room/dead end."""
        nodes = getattr(burrow, 'dug_nodes', ())
        edges = getattr(burrow, 'dug_edges', ())
        if not nodes:
            return (0.0, 0.0)
        adj = {i: [] for i in range(len(nodes))}
        idx_map = {pt: i for i, pt in enumerate(nodes)}
        for ax, ay, bx, by in edges:
            ia = idx_map.get((ax, ay))
            ib = idx_map.get((bx, by))
            if ia is None:
                ia = min(range(len(nodes)), key=lambda idx: (nodes[idx][0] - ax) ** 2 + (nodes[idx][1] - ay) ** 2)
            if ib is None:
                ib = min(range(len(nodes)), key=lambda idx: (nodes[idx][0] - bx) ** 2 + (nodes[idx][1] - by) ** 2)
            if ia != ib:
                adj[ia].append(ib)
                adj[ib].append(ia)
        cur_idx = min(range(len(nodes)), key=lambda idx: (nodes[idx][0] - entity.x) ** 2 + (nodes[idx][1] - entity.y) ** 2)
        nbrs = adj.get(cur_idx, [])
        if not nbrs:
            return (0.0, 0.0)
        tx, ty = getattr(entity, 'tunnel_dir', None) or (0.0, 0.0)
        can_turn = burrow.can_turn_around(entity.x, entity.y, tx, ty) if (tx != 0.0 or ty != 0.0) else True
        best_pt = None
        best_score = -1e18
        for ni in nbrs:
            px, py = nodes[ni]
            dx, dy = px - entity.x, py - entity.y
            d = math.hypot(dx, dy)
            if d < 2.0:
                continue
            ux, uy = dx / d, dy / d
            if not can_turn and (ux * tx + uy * ty) < -0.15:
                continue
            score = 0.0
            if attract_pt is not None:
                adx, ady = attract_pt[0] - entity.x, attract_pt[1] - entity.y
                ad = max(1.0, math.hypot(adx, ady))
                score += (ux * (adx / ad) + uy * (ady / ad)) * 2.0
            if tx != 0.0 or ty != 0.0:
                score += (ux * tx + uy * ty) * 0.8
            score += random.uniform(-0.15, 0.15)
            if score > best_score:
                best_score = score
                best_pt = (px, py)
        if best_pt is None:
            ni = random.choice(nbrs)
            best_pt = nodes[ni]
        dx, dy = best_pt[0] - entity.x, best_pt[1] - entity.y
        d = math.hypot(dx, dy)
        if d > 1e-3:
            entity.tunnel_dir = (dx / d, dy / d)
            return entity.tunnel_dir
        return (0.0, 0.0)

    def _calculate_snake_force(self, entity, world, animals):
        if entity.state == "LUNGING" and getattr(entity, 'lunge_target', None) is not None:
            dx = entity.lunge_target[0] - entity.x
            dy = entity.lunge_target[1] - entity.y
            dist = math.hypot(dx, dy)
            if dist > 3.0:
                return dx / dist, dy / dist
            return 0.0, 0.0

        if getattr(entity, 'underground_mode', False) and getattr(entity, 'intruding_burrow', None) is not None:
            rb = entity.intruding_burrow
            attract = None
            if getattr(entity, '_npc_raid_timer', 0) <= 0 and getattr(rb, 'entrances', None):
                ent = rb.nearest_entrance(entity.x, entity.y, include_blocked=False)
                if ent is not None:
                    attract = (ent.x, ent.y)
            return self._one_way_tunnel_step(entity, rb, animals, attract_pt=attract)

        if entity.is_stationary():
            return 0.0, 0.0

        target = None
        if entity.state == "FLEEING" and getattr(entity, 'flee_cover_pos', None) is not None:
            target = entity.flee_cover_pos
        elif entity.state == "DRINKING" and getattr(entity, 'water_target', None) is not None:
            target = entity.water_target
        elif entity.state == "RETURNING_TO_DEN" and getattr(entity, 'home_den', None) is not None:
            target = (entity.home_den.x, entity.home_den.y)
        elif getattr(entity, 'sunbathe_pos', None) is not None and entity.state in {"ROAMING", "SUNBATHING"} and getattr(entity, '_wants_sunbathe_now', False):
            target = entity.sunbathe_pos
        elif getattr(entity, 'cover_pos', None) is not None:
            target = entity.cover_pos

        if target is not None:
            dx = target[0] - entity.x
            dy = target[1] - entity.y
            dist = math.hypot(dx, dy)
            if dist > 1e-3:
                return dx / dist, dy / dist
            return 0.0, 0.0

        entity.roam_timer -= 1
        if entity.roam_timer <= 0:
            entity.roam_direction = random.uniform(0, math.tau)
            entity.roam_timer = random.randint(90, 180)
        return math.cos(entity.roam_direction), math.sin(entity.roam_direction)

    def _calculate_hawk_force(self, entity, world, animals):
        if getattr(entity, 'dive_target', None):
            dx = entity.dive_target.x - entity.x
            dy = entity.dive_target.y - entity.y
            dist_sq = dx**2 + dy**2
            if dist_sq > 0:
                dist = math.sqrt(dist_sq)
                target_fx = dx / dist
                target_fy = dy / dist

                mag_v = math.sqrt(entity.vx**2 + entity.vy**2)
                if mag_v > 0:
                    current_fx = entity.vx / mag_v
                    current_fy = entity.vy / mag_v
                else:
                    current_fx, current_fy = target_fx, target_fy

                current_angle = math.atan2(current_fy, current_fx)
                target_angle = math.atan2(target_fy, target_fx)
                angle_delta = (target_angle - current_angle + math.pi) % math.tau - math.pi
                max_turn = math.radians(config.HAWK_DIVE_TURN_RATE_DEGREES)
                angle = current_angle + max(-max_turn, min(max_turn, angle_delta))
                entity.flight_heading = angle
                return math.cos(angle), math.sin(angle)

        if entity.is_stationary() or not getattr(entity, 'flying', False):
            return 0.0, 0.0

        entity.flight_wave_phase += 0.07
        target = getattr(entity, 'flight_target', None)
        dist = 0.0

        if (
            entity.flight_goal == "circle_tree"
            and getattr(entity, 'hunt_tree', None) is not None
            and not entity.hunt_tree.dead
        ):
            tree = entity.hunt_tree
            dx = entity.x - tree.x
            dy = entity.y - tree.y
            d = math.hypot(dx, dy)
            r = getattr(entity, 'circle_radius', config.HAWK_CIRCLE_RADIUS)
            direction = getattr(entity, 'circle_direction', 1)
            if d > 1e-3:
                radial_angle = math.atan2(dy, dx)
                tangent_angle = radial_angle + direction * (math.pi / 2.0)
                radial_error = max(-1.0, min(1.0, (d - r) / 55.0))
                desired_x = math.cos(tangent_angle) - math.cos(radial_angle) * radial_error * 0.9
                desired_y = math.sin(tangent_angle) - math.sin(radial_angle) * radial_error * 0.9
                desired_angle = math.atan2(desired_y, desired_x)
            else:
                desired_angle = entity.flight_heading
        elif target is not None:
            dx = target[0] - entity.x
            dy = target[1] - entity.y
            dist = math.hypot(dx, dy)
            target_angle = math.atan2(dy, dx) if dist > 0 else entity.flight_heading
            taper = min(1.0, max(0.0, (dist - 40.0) / 140.0))
            curve_offset = taper * (
                entity.flight_arc_sign * 0.25
                + math.sin(entity.flight_wave_phase) * 0.15
            )
            desired_angle = target_angle + curve_offset
        elif (
            entity.state == "SOCIALIZING"
            and getattr(entity, 'social_partner', None) is not None
            and not entity.social_partner.dead
        ):
            partner = entity.social_partner
            pdx = partner.x - entity.x
            pdy = partner.y - entity.y
            pdist = math.hypot(pdx, pdy)
            if pdist > 35:
                desired_angle = math.atan2(pdy, pdx) + math.sin(entity.flight_wave_phase) * 0.15
            else:
                desired_angle = entity.flight_heading + math.sin(entity.flight_wave_phase * 0.6) * 0.08
        else:
            desired_angle = entity.flight_heading + math.sin(entity.flight_wave_phase * 0.45) * 0.06

        edge_margin = 110.0
        bx, by = 0.0, 0.0
        if entity.x < edge_margin:
            bx += (edge_margin - entity.x) / edge_margin
        elif entity.x > config.SCREEN_WIDTH - edge_margin:
            bx -= (entity.x - (config.SCREEN_WIDTH - edge_margin)) / edge_margin
        if entity.y < edge_margin:
            by += (edge_margin - entity.y) / edge_margin
        elif entity.y > config.SCREEN_HEIGHT - edge_margin:
            by -= (entity.y - (config.SCREEN_HEIGHT - edge_margin)) / edge_margin
        if bx != 0.0 or by != 0.0:
            blend_x = math.cos(desired_angle) + bx * 2.0
            blend_y = math.sin(desired_angle) + by * 2.0
            desired_angle = math.atan2(blend_y, blend_x)

        if target is not None:
            if dist < 25:
                max_turn = math.radians(45.0)
            elif dist < 50:
                max_turn = math.radians(24.0)
            elif dist < 100:
                max_turn = math.radians(12.0)
            else:
                max_turn = math.radians(7.0)
        else:
            max_turn = math.radians(7.0)

        angle_delta = (desired_angle - entity.flight_heading + math.pi) % math.tau - math.pi
        entity.flight_heading += max(-max_turn, min(max_turn, angle_delta))
        return math.cos(entity.flight_heading), math.sin(entity.flight_heading)

    def _calculate_fish_force(self, entity, world, animals):
        if entity.is_stationary() or getattr(entity, 'jump_timer', 0) > 0 or entity.state == "JUMPING":
            return 0.0, 0.0

        entity.swim_phase += 0.14 if entity.state in ("FLEEING", "MIGRATING_UP") else 0.045
        river = world.river
        ry_top, ry_bot = river.bounds_at(entity.x)
        bank_pad = entity.radius + 10
        min_y = ry_top + bank_pad
        max_y = ry_bot - bank_pad
        if min_y > max_y:
            min_y = max_y = river.center_y

        desired_angle = entity.swim_heading
        max_turn = math.radians(4.0)

        if entity.state == "SEEKING_ROCK" and getattr(entity, 'rest_rock', None) is not None:
            rk = entity.rest_rock
            tx = rk.x + rk.radius + 4.5
            ty = rk.y
            dx, dy = tx - entity.x, ty - entity.y
            dist = math.hypot(dx, dy)
            desired_angle = math.atan2(dy, dx) if dist > 1e-3 else entity.swim_heading
            max_turn = math.radians(18.0)
        elif (
            entity.state == "GRAZING"
            and getattr(entity, 'graze_target', None) is not None
            and not entity.graze_target.dead
            and entity.graze_target.food_count > 0
        ):
            gt = entity.graze_target
            dx, dy = gt.x - entity.x, gt.y - entity.y
            dist = math.hypot(dx, dy)
            desired_angle = math.atan2(dy, dx) if dist > 1e-3 else entity.swim_heading
            max_turn = math.radians(14.0)
        elif entity.state == "MIGRATING_UP":
            if river.is_rapid(entity.x) and getattr(entity, 'stamina', 100.0) < getattr(entity, 'max_stamina', 65.0) * 0.35:
                rk = river.nearest_rock_in_rapid(entity.x, entity.y, 160.0)
                if rk is not None:
                    dx, dy = (rk.x + rk.radius + 4.5) - entity.x, rk.y - entity.y
                    dist = math.hypot(dx, dy)
                    desired_angle = math.atan2(dy, dx) if dist > 1e-3 else entity.swim_heading
                    max_turn = math.radians(14.0)
                else:
                    tx = max(getattr(river, 'left_pond_end_x', 380.0) * 0.45, entity.x - 180.0)
                    desired_angle = math.atan2(river.center_y - entity.y, tx - entity.x) + math.sin(entity.swim_phase) * 0.12
                    max_turn = math.radians(10.0)
            else:
                tx = max(getattr(river, 'left_pond_end_x', 380.0) * 0.45, entity.x - 180.0)
                l_t, l_b = river.bounds_at(tx)
                ty = (l_t + l_b) * 0.5
                desired_angle = math.atan2(ty - entity.y, tx - entity.x) + math.sin(entity.swim_phase) * 0.14
                max_turn = math.radians(9.0)
        elif entity.state == "MIGRATING_DOWN":
            tx = min(config.SCREEN_WIDTH - 60.0, entity.x + 220.0)
            l_t, l_b = river.bounds_at(tx)
            ty = (l_t + l_b) * 0.5
            desired_angle = math.atan2(ty - entity.y, tx - entity.x) + math.sin(entity.swim_phase) * 0.14
            max_turn = math.radians(8.0)
        elif entity.state == "FLEEING" and getattr(entity, 'escape_waypoints', None):
            wx, wy = entity.escape_waypoints[0]
            dx = wx - entity.x
            dy = wy - entity.y
            dist = math.hypot(dx, dy)
            target_angle = math.atan2(dy, dx) if dist > 1e-3 else entity.swim_heading
            desired_angle = target_angle + math.sin(entity.swim_phase * 2.2) * 0.14
            max_turn = math.radians(24.0 if dist < 30 else 16.0)
        elif (
            entity.state == "FERTILIZING"
            and getattr(entity, 'fertilize_target', None) is not None
            and not entity.fertilize_target.dead
            and len(entity.fertilize_target.parents) < 2
        ):
            egg = entity.fertilize_target
            dx = egg.x - entity.x
            dy = egg.y - entity.y
            dist = math.hypot(dx, dy)
            desired_angle = math.atan2(dy, dx) if dist > 1e-3 else entity.swim_heading
            max_turn = math.radians(22.0 if dist < 25 else 10.0)
        else:
            target = getattr(entity, 'cruise_target', None)
            has_lakes = getattr(river, 'has_end_lakes', False)
            mig_ph = getattr(entity, 'migration_phase', 'SUMMER_LAKE')
            summer_lo_x = 55.0
            if has_lakes and mig_ph != "WINTER_POND":
                rapid_end_x = max(
                    (
                        d.x + config.BEAVER_DAM_DOWNSTREAM_RAPID_LEN
                        for d in river.dams
                        if not getattr(d, 'dead', False) and d.effective_strength() > 0.25
                    ),
                    default=0.0,
                )
                summer_lo_x = min(
                    config.SCREEN_WIDTH - 90.0,
                    max(55.0, river.right_lake_start_x - 165.0, rapid_end_x + 36.0),
                )
            ct = getattr(entity, 'cruise_timer', 0) - 1
            entity.cruise_timer = ct
            t_invalid = target is None or ct <= 0
            if not t_invalid:
                t_top, t_bot = river.bounds_at(target[0])
                t_min_y = min(river.center_y, t_top + bank_pad)
                t_max_y = max(river.center_y, t_bot - bank_pad)
                t_invalid = (
                    math.hypot(target[0] - entity.x, target[1] - entity.y) <= 22
                    or not (35 <= target[0] <= config.SCREEN_WIDTH - 35 and t_min_y <= target[1] <= t_max_y)
                    or (has_lakes and mig_ph == "SUMMER_LAKE" and (river.is_rapid(target[0]) or target[0] < summer_lo_x - 10.0))
                )
            if t_invalid:
                if has_lakes:
                    if mig_ph == "WINTER_POND":
                        tx = random.uniform(35.0, max(55.0, river.left_pond_end_x - 24.0))
                    else:
                        tx = random.uniform(summer_lo_x, config.SCREEN_WIDTH - 28.0)
                else:
                    dir_x = 1.0 if math.cos(entity.swim_heading) >= 0.0 else -1.0
                    if entity.x < 160:
                        dir_x = 1.0
                    elif entity.x > config.SCREEN_WIDTH - 160:
                        dir_x = -1.0
                    elif random.random() < 0.25:
                        dir_x = -dir_x
                    tx = max(45.0, min(config.SCREEN_WIDTH - 45.0, entity.x + dir_x * random.uniform(120.0, 320.0)))
                    if world.season == "winter" and river.is_rapid(tx):
                        safe_xs = [x_c for x_c in (65.0, config.SCREEN_WIDTH * 0.5, config.SCREEN_WIDTH - 65.0) if not river.is_rapid(x_c)]
                        if safe_xs:
                            tx = min(safe_xs, key=lambda sx: abs(sx - entity.x))
                t_top, t_bot = river.bounds_at(tx)
                t_min_y = min(river.center_y, t_top + bank_pad)
                t_max_y = max(river.center_y, t_bot - bank_pad)
                ty = random.uniform(t_min_y, t_max_y)
                entity.cruise_target = (tx, ty)
                entity.cruise_timer = random.randint(150, 260)
                target = entity.cruise_target

            dx = target[0] - entity.x
            dy = target[1] - entity.y
            dist = math.hypot(dx, dy)
            target_angle = math.atan2(dy, dx) if dist > 1e-3 else entity.swim_heading
            desired_angle = target_angle + math.sin(entity.swim_phase) * 0.20
            max_turn = math.radians(4.0)

            sep_x, sep_y = 0.0, 0.0
            fish_pool = getattr(world, 'fish_list', animals)
            ex, ey = entity.x, entity.y
            for other in fish_pool:
                if other is entity or other.dead or other.species != 'fish':
                    continue
                odx = ex - other.x
                if abs(odx) >= 18.0:
                    continue
                ody = ey - other.y
                if abs(ody) >= 18.0:
                    continue
                d_sq = odx * odx + ody * ody
                if 0.0 < d_sq < 324.0:
                    odist = math.sqrt(d_sq)
                    w = (18.0 - odist) / 18.0 * 0.6
                    sep_x += (odx / odist) * w
                    sep_y += (ody / odist) * w
            if sep_x != 0.0 or sep_y != 0.0:
                bx = math.cos(desired_angle) + sep_x
                by = math.sin(desired_angle) + sep_y
                if bx != 0.0 or by != 0.0:
                    desired_angle = math.atan2(by, bx)

        # Smooth bank & horizontal boundary containment (with ahead-x funneling across the dam)
        bx, by = 0.0, 0.0
        bank_buffer = 14.0
        look_x = max(0.0, min(config.SCREEN_WIDTH, entity.x + math.cos(desired_angle) * 35.0))
        l_top, l_bot = river.bounds_at(look_x)
        eff_top = max(ry_top, l_top)
        eff_bot = min(ry_bot, l_bot)
        safe_top = eff_top + entity.radius + bank_buffer
        safe_bottom = eff_bot - entity.radius - bank_buffer
        if safe_top > safe_bottom:
            by += (river.center_y - entity.y) * 0.2
        else:
            if entity.y < safe_top:
                by += ((safe_top - entity.y) / bank_buffer) * 2.2
            elif entity.y > safe_bottom:
                by -= ((entity.y - safe_bottom) / bank_buffer) * 2.2
        margin_x = 45.0
        if entity.x < margin_x:
            bx += ((margin_x - entity.x) / margin_x) * 2.2
        elif entity.x > config.SCREEN_WIDTH - margin_x:
            bx -= ((entity.x - (config.SCREEN_WIDTH - margin_x)) / margin_x) * 2.2
        if bx != 0.0 or by != 0.0:
            blend_x = math.cos(desired_angle) + bx
            blend_y = math.sin(desired_angle) + by
            if blend_x != 0.0 or blend_y != 0.0:
                desired_angle = math.atan2(blend_y, blend_x)

        angle_delta = (desired_angle - entity.swim_heading + math.pi) % math.tau - math.pi
        entity.swim_heading += max(-max_turn, min(max_turn, angle_delta))
        return math.cos(entity.swim_heading), math.sin(entity.swim_heading)

    def _calculate_vulture_force(self, entity, world, animals):
        if entity.is_stationary() or not getattr(entity, 'flying', False):
            return 0.0, 0.0

        entity.flight_wave_phase += 0.045
        target = getattr(entity, 'flight_target', None)
        dist = 0.0

        if (
            entity.flight_goal == "circle_carcass"
            and getattr(entity, 'target_carcass', None) is not None
            and not entity.target_carcass.dead
        ):
            carcass = entity.target_carcass
            dx = entity.x - carcass.x
            dy = entity.y - carcass.y
            d = math.hypot(dx, dy)
            r = getattr(entity, 'circle_radius', config.VULTURE_CIRCLE_RADIUS)
            direction = getattr(entity, 'circle_direction', 1)
            if d > 1e-3:
                radial_angle = math.atan2(dy, dx)
                tangent_angle = radial_angle + direction * (math.pi / 2.0)
                radial_error = max(-1.0, min(1.0, (d - r) / 45.0))
                desired_x = math.cos(tangent_angle) - math.cos(radial_angle) * radial_error * 0.9
                desired_y = math.sin(tangent_angle) - math.sin(radial_angle) * radial_error * 0.9
                desired_angle = math.atan2(desired_y, desired_x)
            else:
                desired_angle = entity.flight_heading
        elif entity.state == "FLEEING" and getattr(entity, 'flee_direction', None) is not None:
            fdx, fdy = entity.flee_direction
            desired_angle = math.atan2(fdy, fdx) + math.sin(entity.flight_wave_phase) * 0.12
        elif target is not None:
            dx = target[0] - entity.x
            dy = target[1] - entity.y
            dist = math.hypot(dx, dy)
            target_angle = math.atan2(dy, dx) if dist > 0 else entity.flight_heading
            taper = min(1.0, max(0.0, (dist - 45.0) / 160.0))
            curve_offset = taper * (
                entity.flight_arc_sign * 0.14
                + math.sin(entity.flight_wave_phase) * 0.08
            )
            desired_angle = target_angle + curve_offset
        elif getattr(entity, 'patrol_target', None) is not None:
            px, py = entity.patrol_target
            dx = px - entity.x
            dy = py - entity.y
            target_angle = math.atan2(dy, dx) if (dx != 0 or dy != 0) else entity.flight_heading
            desired_angle = target_angle + math.sin(entity.flight_wave_phase * 0.35) * 0.15
        else:
            desired_angle = entity.flight_heading + math.sin(entity.flight_wave_phase * 0.25) * 0.008

        if target is None and entity.flight_goal != "circle_carcass":
            edge_margin = 100.0
            blend_w = 2.0
        else:
            edge_margin = 14.0
            blend_w = 0.6
        bx, by = 0.0, 0.0
        if entity.x < edge_margin:
            bx += (edge_margin - entity.x) / edge_margin
        elif entity.x > config.SCREEN_WIDTH - edge_margin:
            bx -= (entity.x - (config.SCREEN_WIDTH - edge_margin)) / edge_margin
        if entity.y < edge_margin:
            by += (edge_margin - entity.y) / edge_margin
        elif entity.y > config.SCREEN_HEIGHT - edge_margin:
            by -= (entity.y - (config.SCREEN_HEIGHT - edge_margin)) / edge_margin
        if bx != 0.0 or by != 0.0:
            blend_x = math.cos(desired_angle) + bx * blend_w
            blend_y = math.sin(desired_angle) + by * blend_w
            desired_angle = math.atan2(blend_y, blend_x)

        if target is not None:
            if dist < 35:
                max_turn = math.radians(45.0)
            elif dist < 90:
                max_turn = math.radians(20.0)
            else:
                max_turn = math.radians(10.0)
        elif entity.state == "FLEEING":
            max_turn = math.radians(16.0)
        else:
            max_turn = math.radians(8.5)

        angle_delta = (desired_angle - entity.flight_heading + math.pi) % math.tau - math.pi
        entity.flight_heading += max(-max_turn, min(max_turn, angle_delta))
        return math.cos(entity.flight_heading), math.sin(entity.flight_heading)

    def _calculate_squirrel_force(self, entity, world, animals):
        if entity.state == "TREE_LUNGING":
            return 0.0, 0.0
        if getattr(entity, 'underground_mode', False) and getattr(entity, 'intruding_burrow', None) is not None:
            rb = entity.intruding_burrow
            food_rms = [r for r in rb.get_rooms('food') if r.food_stored > 0]
            if food_rms and getattr(entity, 'carried_food', 0) < config.SQUIRREL_MAX_CARRIED_FOOD:
                path = rb.find_tunnel_path(entity.x, entity.y, food_rms[0].x, food_rms[0].y)
                tx, ty = path[0]
                if len(path) > 1 and math.hypot(tx - entity.x, ty - entity.y) < 8.0:
                    tx, ty = path[1]
                dx, dy = tx - entity.x, ty - entity.y
                d = math.hypot(dx, dy)
                return (dx / d, dy / d) if d > 1e-3 else (0.0, 0.0)
            ent = rb.nearest_entrance(entity.x, entity.y, include_blocked=False)
            if ent is not None:
                path = rb.find_tunnel_path(entity.x, entity.y, ent.x, ent.y)
                tx, ty = path[0]
                dx, dy = tx - entity.x, ty - entity.y
                d = math.hypot(dx, dy)
                return (dx / d, dy / d) if d > 1e-3 else (0.0, 0.0)
            return 0.0, 0.0
        if entity.is_stationary():
            return 0.0, 0.0

        fx, fy = 0.0, 0.0
        target = None
        if entity.state == "FLEEING":
            if getattr(entity, 'flee_tree', None) is not None and not entity.flee_tree.dead:
                target = (entity.flee_tree.x, entity.flee_tree.y)
            elif getattr(entity, 'flee_direction', None) is not None:
                fx += entity.flee_direction[0] * 3.0
                fy += entity.flee_direction[1] * 3.0
        elif entity.state == "DEFENDING_CACHE" and getattr(entity, 'defend_target', None) is not None and not entity.defend_target.dead:
            target = (entity.defend_target.x, entity.defend_target.y)
        elif entity.state == "FOLLOWING_TARGET" and getattr(entity, 'following_target', None) is not None and not entity.following_target.dead:
            ft = entity.following_target
            dx_f, dy_f = ft.x - entity.x, ft.y - entity.y
            if math.hypot(dx_f, dy_f) > 38.0:
                target = (ft.x, ft.y)
        elif entity.state == "BUILDING_DREY" and getattr(entity, '_drey_build_target', None) is not None and not getattr(entity._drey_build_target, 'dead', True):
            dt = entity._drey_build_target
            target = (dt.x, dt.y)
        elif entity.state == "CACHING_FOOD" and getattr(entity, 'home_cache_tree', None) is not None and not entity.home_cache_tree.dead:
            target = (entity.home_cache_tree.x, entity.home_cache_tree.y)
        elif entity.state == "STEALING" and getattr(entity, 'steal_target', None) is not None and not getattr(entity.steal_target, 'dead', False):
            st = entity.steal_target
            if hasattr(st, 'nearest_entrance'):
                ent = st.nearest_entrance(entity.x, entity.y, include_blocked=False)
                target = (ent.x, ent.y) if ent is not None else (st.x, st.y)
            else:
                target = (st.x, st.y)
        elif entity.state == "DRINKING" and getattr(entity, 'water_target', None) is not None:
            target = entity.water_target
        elif entity.state == "SLEEPING":
            sleep_tree = getattr(entity, 'preferred_tree', None)
            if sleep_tree is not None and not sleep_tree.dead:
                target = (sleep_tree.x, sleep_tree.y)
        elif entity.state == "MATING" and getattr(entity, 'mate_target', None) is not None and not entity.mate_target.dead:
            target = (entity.mate_target.x, entity.mate_target.y)
        elif entity.state == "WANDERING" and getattr(entity, 'wander_target', None) is not None:
            target = entity.wander_target
        elif entity.state == "SOCIALIZING" and getattr(entity, 'social_partner', None) is not None and not entity.social_partner.dead:
            partner = entity.social_partner
            dx = partner.x - entity.x
            dy = partner.y - entity.y
            dist = math.hypot(dx, dy)
            if dist > 45:
                fx += (dx / dist) * 1.4
                fy += (dy / dist) * 1.4
            elif 0 < dist < 14:
                fx -= (dx / dist) * 1.2
                fy -= (dy / dist) * 1.2
            else:
                # Playful orbit / scamper together
                angle = math.atan2(dy, dx) + math.pi * 0.5
                fx += math.cos(angle) * 1.0
                fy += math.sin(angle) * 1.0
        elif getattr(entity, 'forage_target', None) is not None and not getattr(entity.forage_target, 'dead', True):
            target = (entity.forage_target.x, entity.forage_target.y)

        if target is not None:
            dx = target[0] - entity.x
            dy = target[1] - entity.y
            dist = math.hypot(dx, dy)
            if dist > 2.0:
                target_w = 3.0 if entity.state == "DRINKING" else 2.2
                fx += (dx / dist) * target_w
                fy += (dy / dist) * target_w

        # Keep squirrels off water unless actively drinking
        if entity.state != "DRINKING" and world.in_water(entity.x + fx * 6.0, entity.y + fy * 6.0):
            river_mid = world.river.y + world.river.h / 2.0
            fy += -2.5 if entity.y < river_mid else 2.5

        margin = entity.radius + 16
        if entity.x < margin:
            fx += (margin - entity.x) / margin * 2.5
        elif entity.x > config.SCREEN_WIDTH - margin:
            fx -= (entity.x - (config.SCREEN_WIDTH - margin)) / margin * 2.5
        if entity.y < margin:
            fy += (margin - entity.y) / margin * 2.5
        elif entity.y > config.SCREEN_HEIGHT - margin:
            fy -= (entity.y - (config.SCREEN_HEIGHT - margin)) / margin * 2.5

        entity.roam_timer -= 1
        if entity.roam_timer <= 0:
            entity.roam_direction = random.uniform(0, math.tau)
            entity.roam_timer = random.randint(80, 160)
        if entity.state == "FLEEING":
            roam_w = 0.15
        elif entity.state == "DRINKING":
            roam_w = 0.08
        elif entity.state == "WANDERING":
            roam_w = 0.65
        elif target is not None:
            roam_w = 0.45
        else:
            roam_w = 1.0
        fx += math.cos(entity.roam_direction) * roam_w
        fy += math.sin(entity.roam_direction) * roam_w

        mag = math.hypot(fx, fy)
        if mag > 1e-6:
            return fx / mag, fy / mag
        return 0.0, 0.0

    def _calculate_beaver_force(self, entity, world, animals):
        if entity.is_stationary():
            return 0.0, 0.0

        fx, fy = 0.0, 0.0
        dam = getattr(entity, 'home_dam', None)
        if getattr(entity, 'in_dam', False) and dam is not None:
            wp = getattr(entity, '_dam_wander_pt', (dam.x, dam.y))
            dx, dy = wp[0] - entity.x, wp[1] - entity.y
            d = math.hypot(dx, dy)
            if d > 2.5:
                return (dx / d) * 0.35, (dy / d) * 0.35
            return 0.0, 0.0

        if getattr(entity, 'underwater', False):
            # Swim underwater inside the river (toward dam underwater entrance if nearby/fleeing to dam, else away from threat)
            river = world.river
            tx, ty = entity.x, river.center_y
            if dam is not None and dam.stage == "complete" and getattr(entity, 'dam_reenter_cooldown', 0) <= 0 and (entity.flee_mode == "dam" or abs(dam.x - entity.x) < 220):
                tx, ty = dam.nearest_underwater_entrance(entity.x, entity.y)
            elif getattr(entity, 'flee_direction', None) is not None:
                away_x = 1.0 if entity.flee_direction[0] >= 0 else -1.0
                tx = max(40.0, min(config.SCREEN_WIDTH - 40.0, entity.x + away_x * 160.0))
                ry_top, ry_bot = river.bounds_at(tx)
                ty = min(max(river.center_y, ry_top + entity.radius + 8), ry_bot - entity.radius - 8)
            dx, dy = tx - entity.x, ty - entity.y
            dist = math.hypot(dx, dy)
            if dist > 2.0:
                fx += (dx / dist) * 2.5
                fy += (dy / dist) * 2.5
            # Keep underwater beavers cleanly within current/ahead river banks
            ry_top, ry_bot = river.bounds_at(entity.x)
            look_x = max(0.0, min(config.SCREEN_WIDTH, entity.x + (1.0 if fx >= 0 else -1.0) * 30.0))
            l_top, l_bot = river.bounds_at(look_x)
            safe_top = max(ry_top, l_top) + entity.radius + 6
            safe_bot = min(ry_bot, l_bot) - entity.radius - 6
            if safe_top <= safe_bot:
                if entity.y < safe_top:
                    fy += ((safe_top - entity.y) / 10.0) * 2.5
                elif entity.y > safe_bot:
                    fy -= ((entity.y - safe_bot) / 10.0) * 2.5
            else:
                fy += (river.center_y - entity.y) * 0.25
            mag = math.hypot(fx, fy)
            return (fx / mag, fy / mag) if mag > 1e-6 else (0.0, 0.0)

        target = None
        if entity.state == "FLEEING":
            if getattr(entity, 'flee_mode', None) == "dam" and dam is not None and dam.stage == "complete":
                target = dam.nearest_underwater_entrance(entity.x, entity.y)
            elif getattr(entity, 'water_target', None) is not None:
                target = entity.water_target
            elif getattr(entity, 'flee_direction', None) is not None:
                fx += entity.flee_direction[0] * 3.0
                fy += entity.flee_direction[1] * 3.0
        elif entity.state == "DRINKING" and getattr(entity, 'water_target', None) is not None:
            target = entity.water_target
        elif entity.state == "SLEEPING" and dam is not None and dam.stage == "complete":
            target = dam.nearest_underwater_entrance(entity.x, entity.y)
        elif entity.state == "WINTER_DAM" and dam is not None and dam.stage == "complete":
            wp = getattr(entity, 'winter_waypoint', None)
            if getattr(entity, 'winter_outing_timer', 0) > 0 and wp is not None:
                target = wp
            else:
                target = dam.nearest_underwater_entrance(entity.x, entity.y)
        elif entity.state == "EXPLORING" and getattr(entity, 'wander_target', None) is not None:
            target = entity.wander_target
        elif entity.state == "GATHERING_ROCKS":
            if getattr(entity, 'carried_pebbles', 0) > 0 and dam is not None:
                target = (dam.x, dam.y)
            elif getattr(entity, 'target_boulder', None) is not None and not getattr(entity.target_boulder, 'dead', False):
                target = (entity.target_boulder.x, entity.target_boulder.y)
        elif entity.state == "REINFORCING_DAM":
            if getattr(entity, 'carried_sticks', 0) > 0 and dam is not None:
                target = (dam.x, dam.y)
            elif getattr(entity, 'target_tree', None) is not None and not entity.target_tree.dead:
                target = (entity.target_tree.x, entity.target_tree.y)
        elif entity.state == "SOCIALIZING" and getattr(entity, 'social_partner', None) is not None and not entity.social_partner.dead:
            partner = entity.social_partner
            dx = partner.x - entity.x
            dy = partner.y - entity.y
            dist = math.hypot(dx, dy)
            if dist > 48:
                fx += (dx / dist) * 1.4
                fy += (dy / dist) * 1.4
            elif 0 < dist < 16:
                fx -= (dx / dist) * 1.2
                fy -= (dy / dist) * 1.2
            else:
                angle = math.atan2(dy, dx) + math.pi * 0.5
                fx += math.cos(angle) * 1.0
                fy += math.sin(angle) * 1.0
        elif getattr(entity, 'target_tree', None) is not None and not getattr(entity.target_tree, 'dead', True):
            target = (entity.target_tree.x, entity.target_tree.y)

        if target is not None:
            dx = target[0] - entity.x
            dy = target[1] - entity.y
            dist = math.hypot(dx, dy)
            if dist > 2.0:
                fx += (dx / dist) * 2.4
                fy += (dy / dist) * 2.4

        # Spread exposed beavers out so they do not clump together on land
        if not getattr(entity, 'in_dam', False) and not getattr(entity, 'underwater', False) and entity.state != "SOCIALIZING":
            for other in animals:
                if (
                    other is entity
                    or other.dead
                    or other.species != 'beaver'
                    or getattr(other, 'in_dam', False)
                    or getattr(other, 'underwater', False)
                ):
                    continue
                odx = entity.x - other.x
                ody = entity.y - other.y
                odist = math.hypot(odx, ody)
                if 0.0 < odist < 28.0:
                    push = ((28.0 - odist) / 28.0) * 1.4
                    fx += (odx / odist) * push
                    fy += (ody / odist) * push

        margin = entity.radius + 16
        if entity.x < margin:
            fx += (margin - entity.x) / margin * 2.5
        elif entity.x > config.SCREEN_WIDTH - margin:
            fx -= (entity.x - (config.SCREEN_WIDTH - margin)) / margin * 2.5
        if entity.y < margin:
            fy += (margin - entity.y) / margin * 2.5
        elif entity.y > config.SCREEN_HEIGHT - margin:
            fy -= (entity.y - (config.SCREEN_HEIGHT - margin)) / margin * 2.5

        entity.roam_timer -= 1
        if entity.roam_timer <= 0:
            entity.roam_direction = random.uniform(0, math.tau)
            entity.roam_timer = random.randint(80, 160)
        if entity.state in {"FLEEING", "REINFORCING_DAM", "WINTER_DAM"}:
            roam_w = 0.15
        elif entity.state == "EXPLORING":
            roam_w = 0.55
        elif target is not None:
            roam_w = 0.35
        else:
            roam_w = 0.60
        fx += math.cos(entity.roam_direction) * roam_w
        fy += math.sin(entity.roam_direction) * roam_w

        mag = math.hypot(fx, fy)
        if mag > 1e-6:
            return fx / mag, fy / mag
        return 0.0, 0.0

    def _calculate_fox_force(self, entity, world, animals):
        if getattr(entity, 'underground_mode', False) and getattr(entity, 'intruding_burrow', None) is not None:
            rb = entity.intruding_burrow
            attract = None
            if getattr(entity, '_npc_raid_timer', 0) <= 0 and getattr(rb, 'entrances', None):
                ent = rb.nearest_entrance(entity.x, entity.y, include_blocked=False)
                if ent is not None:
                    attract = (ent.x, ent.y)
            else:
                best_d = config.FOX_BURROW_VIBRATION_RANGE ** 2
                for a in animals:
                    if not a.dead and a.species == 'rabbit' and getattr(a, 'home_burrow', None) is rb:
                        d_sq = (a.x - entity.x) ** 2 + (a.y - entity.y) ** 2
                        if d_sq < best_d:
                            best_d = d_sq
                            attract = (a.x, a.y)
            return self._one_way_tunnel_step(entity, rb, animals, attract_pt=attract)
        if entity.is_stationary():
            return 0.0, 0.0

        if entity.state == "LEAPING" and getattr(entity, 'leap_target', None) is not None:
            dx = entity.leap_target[0] - entity.x
            dy = entity.leap_target[1] - entity.y
            dist = math.hypot(dx, dy)
            if dist > 2.0:
                return dx / dist, dy / dist
            return 0.0, 0.0

        fx, fy = 0.0, 0.0
        target = None
        burrow = getattr(entity, 'home_burrow', None)
        if burrow is not None and getattr(burrow, 'dead', False):
            burrow = None

        if entity.state == "FLEEING":
            if getattr(entity, 'flee_to_burrow', False) and burrow is not None:
                target = (burrow.x, burrow.y)
            elif getattr(entity, 'flee_direction', None) is not None:
                fx += entity.flee_direction[0] * 3.2
                fy += entity.flee_direction[1] * 3.2
        elif entity.state == "DRINKING" and getattr(entity, 'water_target', None) is not None:
            target = entity.water_target
        elif entity.state == "SHELTERING" and burrow is not None:
            target = (burrow.x, burrow.y)
        elif entity.state == "SLEEPING" and burrow is not None:
            target = (burrow.x, burrow.y)
        elif entity.state == "FEEDING_PUPS" and burrow is not None:
            target = (burrow.x, burrow.y)
        elif entity.state in {"STALKING", "HUNTING"} and getattr(entity, 'chase_target', None) is not None and not entity.chase_target.dead:
            prey = entity.chase_target
            d_prey = math.hypot(prey.x - entity.x, prey.y - entity.y)
            if entity.state == "STALKING" and getattr(entity, 'leap_cooldown', 0) > 0 and d_prey <= config.FOX_LEAP_RANGE + 14:
                # Hold/circle at leap distance rather than running into contact before leap recharges
                ang = math.atan2(entity.y - prey.y, entity.x - prey.x) + 0.45
                hold_r = config.FOX_LEAP_RANGE + 18
                target = (
                    max(entity.radius, min(config.SCREEN_WIDTH - entity.radius, prey.x + math.cos(ang) * hold_r)),
                    max(entity.radius, min(config.SCREEN_HEIGHT - entity.radius, prey.y + math.sin(ang) * hold_r)),
                )
            elif getattr(prey, 'species', None) == 'fish':
                ry_top, ry_bot = world.river.bounds_at(prey.x)
                bank_y = (ry_top - entity.radius - 3.0) if entity.y <= world.river.center_y else (ry_bot + entity.radius + 3.0)
                bank_y = max(entity.radius + 8.0, min(config.SCREEN_HEIGHT - entity.radius - 8.0, bank_y))
                leap_reach = entity.radius + prey.radius + config.FOX_LEAP_RANGE + 10.0
                if d_prey > leap_reach or (entity.state == "STALKING" and d_prey > config.FOX_LEAP_RANGE * 0.85):
                    tx = max(entity.radius, min(config.SCREEN_WIDTH - entity.radius, prey.x + prey.vx * 3.0))
                    target = (tx, bank_y)
                else:
                    target = (
                        max(entity.radius, min(config.SCREEN_WIDTH - entity.radius, prey.x + prey.vx * 5.0)),
                        max(entity.radius, min(config.SCREEN_HEIGHT - entity.radius, prey.y + prey.vy * 5.0)),
                    )
            else:
                lead = 4.0 if entity.state == "STALKING" else 7.0
                target = (
                    max(entity.radius, min(config.SCREEN_WIDTH - entity.radius, prey.x + prey.vx * lead)),
                    max(entity.radius, min(config.SCREEN_HEIGHT - entity.radius, prey.y + prey.vy * lead)),
                )
        elif entity.state == "WANDERING" and getattr(entity, 'search_target', None) is not None:
            target = entity.search_target
        elif entity.state == "FORAGING_LOW" and getattr(entity, 'forage_target', None) is not None and not getattr(entity.forage_target, 'dead', True):
            target = (entity.forage_target.x, entity.forage_target.y)
        elif entity.state == "MATING" and getattr(entity, 'mate_target', None) is not None and not entity.mate_target.dead:
            target = (entity.mate_target.x, entity.mate_target.y)
        elif entity.state == "SOCIALIZING" and getattr(entity, 'social_partner', None) is not None and not entity.social_partner.dead:
            partner = entity.social_partner
            dx = partner.x - entity.x
            dy = partner.y - entity.y
            dist = math.hypot(dx, dy)
            if dist > 48:
                fx += (dx / dist) * 1.4
                fy += (dy / dist) * 1.4
            elif 0 < dist < 18:
                fx -= (dx / dist) * 1.2
                fy -= (dy / dist) * 1.2
            else:
                angle = math.atan2(dy, dx) + math.pi * 0.5
                fx += math.cos(angle) * 1.0
                fy += math.sin(angle) * 1.0

        if target is not None:
            dx = target[0] - entity.x
            dy = target[1] - entity.y
            dist = math.hypot(dx, dy)
            if dist > 2.0:
                weight = 3.0 if entity.state == "FLEEING" else (2.8 if entity.state == "SHELTERING" else (2.6 if entity.state in {"STALKING", "HUNTING", "FEEDING_PUPS", "DRINKING"} else 2.2))
                fx += (dx / dist) * weight
                fy += (dy / dist) * weight

        # Passive wolf, active bear, snake, and aggressive-deer avoidance (suspended when critically thirsty while drinking)
        critically_thirsty_fox = (
            entity.state == "DRINKING"
            and entity.thirst < entity.max_thirst * config.FOX_VERY_THIRSTY_RATIO
        )
        if entity.state != "FLEEING" and not critically_thirsty_fox:
            rt = getattr(entity, 'retaliate_target', None)
            rt_active = (rt is not None and getattr(entity, 'retaliate_timer', 0) > 0)
            avoid_r = config.FOX_WOLF_AVOID_RANGE
            for other in animals:
                if other.dead or (rt_active and other is rt):
                    continue
                is_danger_pred = (
                    other.species == 'wolf'
                    or (other.species == 'bear' and getattr(other, 'state', '') not in {'SLEEPING', 'HIBERNATING'})
                )
                is_snake = (
                    other.species == 'snake'
                    and not getattr(other, 'is_hidden', False)
                    and not getattr(other, 'underwater', False)
                )
                is_agg_deer = (other.species == 'deer' and getattr(other, 'state', '') == 'AGGRESSIVE')
                if not (is_danger_pred or is_snake or is_agg_deer):
                    continue
                wdx = entity.x - other.x
                wdy = entity.y - other.y
                wdist = math.hypot(wdx, wdy)
                if wdist <= 0.0:
                    continue
                if is_danger_pred and wdist < avoid_r:
                    rep = ((avoid_r - wdist) / avoid_r) * 3.0
                    fx += (wdx / wdist) * rep
                    fy += (wdy / wdist) * rep
                elif is_snake and wdist < 70.0:
                    rep = ((70.0 - wdist) / 70.0) * 2.0
                    fx += (wdx / wdist) * rep
                    fy += (wdy / wdist) * rep
                elif is_agg_deer and wdist < 100.0:
                    rep = ((100.0 - wdist) / 100.0) * 2.2
                    fx += (wdx / wdist) * rep
                    fy += (wdy / wdist) * rep

        # Keep pups near maternal burrow
        if not entity.is_adult and burrow is not None and entity.state != "FLEEING":
            bdx = burrow.x - entity.x
            bdy = burrow.y - entity.y
            bdist = math.hypot(bdx, bdy)
            if bdist > config.FOX_PUP_HOME_RANGE * 0.75:
                pull = min(2.6, 0.8 + (bdist - config.FOX_PUP_HOME_RANGE * 0.75) / 45.0)
                fx += (bdx / bdist) * pull
                fy += (bdy / bdist) * pull

        # Avoid walking into river water unless drinking or actively leaping onto fish
        hunting_fish_in_leap = (
            entity.state == "LEAPING"
            and getattr(entity, 'leap_prey', None) is not None
            and getattr(entity.leap_prey, 'species', None) == 'fish'
        )
        if entity.state != "DRINKING" and not hunting_fish_in_leap and world.in_water(entity.x + fx * 6.0, entity.y + fy * 6.0):
            fy += -2.4 if entity.y < world.river.center_y else 2.4

        margin = entity.radius + 16
        if entity.x < margin:
            fx += (margin - entity.x) / margin * 2.5
        elif entity.x > config.SCREEN_WIDTH - margin:
            fx -= (entity.x - (config.SCREEN_WIDTH - margin)) / margin * 2.5
        if entity.y < margin:
            fy += (margin - entity.y) / margin * 2.5
        elif entity.y > config.SCREEN_HEIGHT - margin:
            fy -= (entity.y - (config.SCREEN_HEIGHT - margin)) / margin * 2.5

        entity.roam_timer -= 1
        if entity.roam_timer <= 0:
            entity.roam_direction = random.uniform(0, math.tau)
            entity.roam_timer = random.randint(90, 180)
        if entity.state in {"STALKING", "HUNTING", "FLEEING"}:
            roam_w = 0.08
        elif entity.state == "WANDERING" and getattr(entity, 'search_target', None) is not None:
            roam_w = 0.45
        elif target is not None:
            roam_w = 0.25
        else:
            roam_w = 0.90
        fx += math.cos(entity.roam_direction) * roam_w
        fy += math.sin(entity.roam_direction) * roam_w

        mag = math.hypot(fx, fy)
        if mag > 1e-6:
            return fx / mag, fy / mag
        return 0.0, 0.0

    def _calculate_bear_force(self, entity, world, animals):
        if entity.is_stationary():
            return 0.0, 0.0

        fx, fy = 0.0, 0.0
        target = None
        mating_close = False

        if entity.state == "FLEEING" and getattr(entity, 'flee_direction', None) is not None:
            fx += entity.flee_direction[0] * 3.5
            fy += entity.flee_direction[1] * 3.5
        elif entity.state == "DRINKING" and getattr(entity, 'water_target', None) is not None:
            target = entity.water_target
        elif entity.state == "HUNTING" and getattr(entity, 'chase_target', None) is not None and not entity.chase_target.dead:
            prey = entity.chase_target
            target = (
                max(entity.radius, min(config.SCREEN_WIDTH - entity.radius, prey.x + prey.vx * 4.0)),
                max(entity.radius, min(config.SCREEN_HEIGHT - entity.radius, prey.y + prey.vy * 4.0)),
            )
        elif entity.state == "FORAGING" and getattr(entity, 'forage_target', None) is not None and not getattr(entity.forage_target, 'dead', True):
            target = (entity.forage_target.x, entity.forage_target.y)
        elif entity.state == "MATING" and getattr(entity, 'mate_target', None) is not None and not entity.mate_target.dead:
            mate = entity.mate_target
            dx = mate.x - entity.x
            dy = mate.y - entity.y
            dist = math.hypot(dx, dy)
            touch_dist = (entity.radius + mate.radius) * 1.25 + 2.0
            if dist > touch_dist + 8.0:
                fx += (dx / dist) * 2.0
                fy += (dy / dist) * 2.0
            else:
                mating_close = True
                if dist < 1e-3:
                    fx += 1.0 if id(entity) > id(mate) else -1.0
                elif dist < touch_dist - 1.5:
                    rep = ((touch_dist - dist) / max(1.0, touch_dist)) * 3.0 + 0.7
                    fx -= (dx / dist) * rep
                    fy -= (dy / dist) * rep
                else:
                    tx, ty = -dy / dist, dx / dist
                    radial_pull = (dist - (touch_dist + 2.0)) * 0.08
                    fx += tx * 0.45 + (dx / dist) * radial_pull
                    fy += ty * 0.45 + (dy / dist) * radial_pull
        elif entity.state == "FOLLOWING_MOTHER" and getattr(entity, 'mother', None) is not None and not entity.mother.dead:
            mother = entity.mother
            dx = mother.x - entity.x
            dy = mother.y - entity.y
            dist = math.hypot(dx, dy)
            min_cub_sep = max(24.0, (entity.radius + mother.radius) * 1.20 + 2.0)
            if getattr(mother, 'is_player', False) and dist > 125.0:
                return (dx / dist, dy / dist)
            if dist > config.BEAR_CUB_FOLLOW_RANGE * 0.65:
                pull = 4.2 if getattr(mother, 'is_player', False) else 2.4
                fx += (dx / dist) * pull
                fy += (dy / dist) * pull
            elif 0 < dist < min_cub_sep:
                fx -= (dx / dist) * 0.9
                fy -= (dy / dist) * 0.9
        elif getattr(entity, 'search_target', None) is not None:
            target = entity.search_target

        if target is not None:
            dx = target[0] - entity.x
            dy = target[1] - entity.y
            dist = math.hypot(dx, dy)
            if dist > 2.0:
                weight = 2.9 if entity.state in {"HUNTING", "DRINKING"} else (2.4 if entity.state == "FORAGING" else 2.0)
                fx += (dx / dist) * weight
                fy += (dy / dist) * weight

        # Keep personal space so socializing/mating bears touch rather than walking onto each other
        wb_pool = getattr(world, 'wolf_and_bear', animals)
        for other in wb_pool:
            if other is entity or other.dead or other.species != 'bear':
                continue
            min_sep = (entity.radius + other.radius) * 1.20 + 2.0
            bdx = entity.x - other.x
            bdy = entity.y - other.y
            bdist = math.hypot(bdx, bdy)
            if bdist < min_sep:
                if bdist < 1e-3:
                    ux, uy = (1.0, 0.0) if id(entity) > id(other) else (-1.0, 0.0)
                else:
                    ux, uy = bdx / bdist, bdy / bdist
                rep = ((min_sep - bdist) / min_sep) * 3.5 + 0.6
                fx += ux * rep
                fy += uy * rep

        # Usually avoid picking fights with wolf packs unless starving or already hunting a wolf
        chase_t = getattr(entity, 'chase_target', None)
        chasing_wolf = (chase_t is not None and getattr(chase_t, 'species', None) == 'wolf')
        # Bears seek a nearby natural cave before/during winter hibernation
        if (
            entity.species == 'bear'
            and not entity.is_player
            and getattr(entity, 'in_cave', None) is None
            and (world.season == "winter" or (world.season == "fall" and world.season_tick > int(config.SEASON_LENGTH * 0.80)))
            and getattr(world, 'caves', None)
        ):
            best_c = min(world.caves, key=lambda cv: (cv.entrance_x - entity.x) ** 2 + (cv.entrance_y - entity.y) ** 2)
            dc_sq = (best_c.entrance_x - entity.x) ** 2 + (best_c.entrance_y - entity.y) ** 2
            if 18.0 ** 2 < dc_sq <= 560.0 ** 2:
                cd = math.sqrt(dc_sq)
                return ((best_c.entrance_x - entity.x) / cd, (best_c.entrance_y - entity.y) / cd)

        if not chasing_wolf and entity.hunger > entity.max_hunger * 0.28:
            avoid_r = config.BEAR_WOLF_AVOID_RANGE
            for other in wb_pool:
                if other.dead or other.species != 'wolf' or getattr(other, 'state', '') == 'SLEEPING':
                    continue
                eff_ar = self._eff_detect_range(entity, world, other, avoid_r)
                wdx = entity.x - other.x
                wdy = entity.y - other.y
                wdist = math.hypot(wdx, wdy)
                if 0.0 < wdist < eff_ar:
                    rep = ((eff_ar - wdist) / max(1.0, eff_ar)) * 2.2
                    fx += (wdx / wdist) * rep
                    fy += (wdy / wdist) * rep

        # Gently avoid dwelling in water unless drinking, hunting aquatic prey, or crossing toward a distant target
        hunting_aquatic = (
            entity.state == "HUNTING"
            and chase_t is not None
            and getattr(chase_t, 'species', None) in ('fish', 'beaver')
        )
        crossing_to_far_target = (
            target is not None
            and math.hypot(target[0] - entity.x, target[1] - entity.y) > 90.0
            and not world.in_water(target[0], target[1])
        )
        if (
            entity.state != "DRINKING"
            and not hunting_aquatic
            and not crossing_to_far_target
            and world.in_water(entity.x + fx * 6.0, entity.y + fy * 6.0)
        ):
            fy += -2.0 if entity.y < world.river.center_y else 2.0

        margin = entity.radius + 18
        if entity.x < margin:
            fx += (margin - entity.x) / margin * 2.5
        elif entity.x > config.SCREEN_WIDTH - margin:
            fx -= (entity.x - (config.SCREEN_WIDTH - margin)) / margin * 2.5
        if entity.y < margin:
            fy += (margin - entity.y) / margin * 2.5
        elif entity.y > config.SCREEN_HEIGHT - margin:
            fy -= (entity.y - (config.SCREEN_HEIGHT - margin)) / margin * 2.5

        entity.roam_timer -= 1
        if entity.roam_timer <= 0:
            entity.roam_direction = random.uniform(0, math.tau)
            entity.roam_timer = random.randint(90, 180)
        roam_w = 0.12 if (entity.state == "HUNTING" or mating_close) else (0.35 if target is not None else 0.85)
        fx += math.cos(entity.roam_direction) * roam_w
        fy += math.sin(entity.roam_direction) * roam_w

        mag = math.hypot(fx, fy)
        if mag > 1e-6:
            return fx / mag, fy / mag
        return 0.0, 0.0

    def _npc_contested_steer_adjust(self, entity, world, fx, fy):
        """Lightweight NPC steering toward salt licks / shed antlers when fatigued, and fall river hunting pull."""
        if entity.is_player:
            return fx, fy
        sp = entity.species
        fat = entity.muscle_fatigue
        if fat <= 0.35 and (world.season != "fall" or sp not in ('wolf', 'fox', 'bear')):
            return fx, fy
        if entity.state in {"FLEEING", "DRINKING", "SLEEPING", "HIBERNATING", "DIVING", "LUNGING", "LEAPING"}:
            return fx, fy
        if getattr(entity, 'underground_mode', False) or getattr(entity, 'in_dam', False) or getattr(entity, 'in_tree', None) is not None or getattr(entity, 'flying', False):
            return fx, fy
        if fat > 0.35:
            best_pt = None
            best_d2 = 340.0 ** 2
            if entity.species in ('rabbit', 'deer', 'wolf', 'bear', 'beaver'):
                for sl in getattr(world, 'salt_licks', ()):
                    if getattr(sl, 'dead', False):
                        continue
                    d2 = (sl.x - entity.x) ** 2 + (sl.y - entity.y) ** 2
                    if d2 < best_d2:
                        best_d2 = d2
                        best_pt = (sl.x, sl.y)
            if entity.species in ('wolf', 'rabbit', 'fox', 'squirrel', 'beaver'):
                for ant in getattr(world, 'shed_antlers', ()):
                    if getattr(ant, 'dead', False) or getattr(ant, 'charges', 0) <= 0:
                        continue
                    d2 = (ant.x - entity.x) ** 2 + (ant.y - entity.y) ** 2
                    if d2 <= (ant.radius + entity.radius + 14.0) ** 2:
                        if ant.gnaw_charge():
                            entity.muscle_fatigue = max(0.0, entity.muscle_fatigue - config.ANTLER_GNAW_FATIGUE_RECOVER)
                            entity.health = min(entity.max_health, entity.health + config.ANTLER_GNAW_HEALTH_RECOVER)
                        return 0.0, 0.0
                    if d2 < best_d2:
                        best_d2 = d2
                        best_pt = (ant.x, ant.y)
            if best_pt is not None:
                dx = best_pt[0] - entity.x
                dy = best_pt[1] - entity.y
                d = math.hypot(dx, dy)
                if d > 6.0:
                    nx, ny = fx * 0.5 + (dx / d) * 1.15, fy * 0.5 + (dy / d) * 1.15
                    mag = math.hypot(nx, ny)
                    if mag > 1e-6:
                        return nx / mag, ny / mag

        if (
            getattr(world, 'season', 'spring') == "fall"
            and entity.species in ('wolf', 'fox', 'bear')
            and getattr(entity, 'chase_target', None) is None
            and entity.state in {"SEARCHING_FOOD", "WANDERING", "STALKING", "FORAGING"}
            and getattr(world, 'river', None) is not None
            and (getattr(entity, 'hunger', 100.0) < getattr(entity, 'max_hunger', 100.0) * 0.85 or entity.species == 'bear')
        ):
            ty_r, by_r = world.river.bounds_at(entity.x)
            ry = 0.5 * (ty_r + by_r)
            dy = ry - entity.y
            if abs(dy) > 38.0 and abs(dy) < 280.0:
                nx, ny = fx, fy + (0.45 if dy > 0 else -0.45)
                mag = math.hypot(nx, ny)
                if mag > 1e-6:
                    return nx / mag, ny / mag

        return fx, fy

    def calculate_force(self, entity, world, animals):
        fx, fy = self._calculate_force_dispatch(entity, world, animals)
        fx, fy = self._npc_contested_steer_adjust(entity, world, fx, fy)
        return self._npc_cliff_avoid(entity, world, fx, fy)

    def _calculate_force_dispatch(self, entity, world, animals):
        fx, fy = 0.0, 0.0

        if entity.species == 'sparrow':
            return self._calculate_sparrow_force(entity, world, animals)
        if entity.species == 'hawk':
            return self._calculate_hawk_force(entity, world, animals)
        if entity.species == 'vulture':
            return self._calculate_vulture_force(entity, world, animals)
        if entity.species == 'snake':
            return self._calculate_snake_force(entity, world, animals)
        if entity.species == 'fish':
            return self._calculate_fish_force(entity, world, animals)
        if entity.species == 'squirrel':
            return self._calculate_squirrel_force(entity, world, animals)
        if entity.species == 'beaver':
            return self._calculate_beaver_force(entity, world, animals)
        if entity.species == 'fox':
            return self._calculate_fox_force(entity, world, animals)
        if entity.species == 'bear':
            return self._calculate_bear_force(entity, world, animals)

        if entity.species == 'rabbit':
            burrow = getattr(entity, 'home_burrow', None)
            if entity.state == "DIGGING_BURROW" and burrow is not None:
                if getattr(entity, 'underground_mode', False):
                    return 0.0, 0.0
                ent = burrow.nearest_entrance(entity.x, entity.y, include_blocked=False)
                bx = ent.x if ent is not None else burrow.x
                by = ent.y if ent is not None else burrow.y
                dx, dy = bx - entity.x, by - entity.y
                dist = math.hypot(dx, dy)
                return (dx / dist, dy / dist) if dist > 1e-4 else (0.0, 0.0)
            if burrow is not None and getattr(entity, 'underground_mode', False):
                goal_pt = None
                thirsty_exit = (
                    entity.state in ("EXITING_BURROW", "DEHYDRATED", "FLEEING")
                    or (entity.thirst / max(1.0, entity.max_thirst)) < 0.42
                )
                if thirsty_exit:
                    ent = burrow.nearest_entrance(entity.x, entity.y, include_blocked=False)
                    if ent is not None:
                        goal_pt = (ent.x, ent.y)
                if goal_pt is None and getattr(burrow, 'intruder_alert_tick', 0) > world.total_tick and entity.is_adult:
                    intrs = burrow.get_active_non_predator_intruders()
                    if intrs:
                        goal_pt = (intrs[0].x, intrs[0].y)
                if goal_pt is None and entity.carried_food > 0:
                    f_rms = [r for r in burrow.get_rooms('food') if r.food_stored < r.max_food]
                    if f_rms:
                        goal_pt = (f_rms[0].x, f_rms[0].y)
                if goal_pt is None and entity.state in ("RETURNING_TO_BURROW", "SLEEPING", "WINTER_HIDING"):
                    s_rms = burrow.get_rooms('sleep')
                    if s_rms:
                        goal_pt = (s_rms[0].x, s_rms[0].y)
                if goal_pt is None:
                    ent = burrow.nearest_entrance(entity.x, entity.y, include_blocked=False)
                    if ent is not None:
                        goal_pt = (ent.x, ent.y)
                if goal_pt is not None:
                    if math.hypot(goal_pt[0] - entity.x, goal_pt[1] - entity.y) <= 8.0:
                        return 0.0, 0.0
                    ug_wp = getattr(entity, '_ug_path_wp', None)
                    ug_goal = getattr(entity, '_ug_path_goal', None)
                    ug_tick = getattr(entity, '_ug_path_tick', -99)
                    if (
                        ug_wp is not None
                        and ug_goal is not None
                        and (world.total_tick - ug_tick) < 8
                        and (ug_goal[0] - goal_pt[0]) ** 2 + (ug_goal[1] - goal_pt[1]) ** 2 <= 36.0
                        and (ug_wp[0] - entity.x) ** 2 + (ug_wp[1] - entity.y) ** 2 > 100.0
                    ):
                        tx, ty = ug_wp
                    else:
                        path = burrow.find_tunnel_path(entity.x, entity.y, goal_pt[0], goal_pt[1])
                        tx, ty = path[0]
                        if len(path) > 1 and math.hypot(tx - entity.x, ty - entity.y) < 8.0:
                            tx, ty = path[1]
                        entity._ug_path_wp = (tx, ty)
                        entity._ug_path_goal = goal_pt
                        entity._ug_path_tick = world.total_tick
                    dx, dy = tx - entity.x, ty - entity.y
                    d = math.hypot(dx, dy)
                    return (dx / d, dy / d) if d > 1e-3 else (0.0, 0.0)
                return 0.0, 0.0
            if getattr(entity, '_maint_target_ent', None) is not None and entity.state not in ("FLEEING", "STARVING", "DEHYDRATED"):
                em = entity._maint_target_ent
                dx, dy = em.x - entity.x, em.y - entity.y
                d = math.hypot(dx, dy)
                if d > 6.0:
                    return dx / d, dy / d
                return 0.0, 0.0
            if entity.state in ["RETURNING_TO_BURROW", "SLEEPING", "WINTER_HIDING"]:
                if burrow is None:
                    entity.state = "FORAGING"
                elif entity.state == "RETURNING_TO_BURROW":
                    ent = burrow.nearest_entrance(entity.x, entity.y, include_blocked=False)
                    bx = ent.x if ent is not None else burrow.x
                    by = ent.y if ent is not None else burrow.y
                    dx = bx - entity.x
                    dy = by - entity.y
                    distance = math.hypot(dx, dy)
                    if distance <= (ent.radius if ent is not None else burrow.radius) + entity.radius:
                        entity.state = "WINTER_HIDING" if world.season == "winter" else "SLEEPING"
                        return 0.0, 0.0
                    return dx / distance, dy / distance
                else:
                    return 0.0, 0.0

        if entity.species in ('deer', 'wolf') and getattr(entity, 'state', None) == "SLEEPING":
            return 0.0, 0.0

        if entity.species == 'wolf' and getattr(entity, 'state', None) == "FLEEING":
            fdir = getattr(entity, 'flee_direction', None)
            if fdir is not None:
                return fdir[0], fdir[1]

        if entity.species == 'wolf' and getattr(entity, 'state', None) == "GATHERING_TO_SLEEP":
            pack = getattr(entity, 'pack', None)
            if pack is not None:
                cx, cy = pack.centroid()
                dx, dy = cx - entity.x, cy - entity.y
                dist = math.hypot(dx, dy)
                if dist > 0:
                    return dx / dist, dy / dist
            return 0.0, 0.0

        if entity.species == 'wolf' and getattr(entity, 'state', None) == "LUNGING":
            lunge_target = getattr(entity, 'lunge_target', None)
            if lunge_target is not None:
                dx = lunge_target[0] - entity.x
                dy = lunge_target[1] - entity.y
                dist = math.hypot(dx, dy)
                if dist > 3.0:
                    return dx / dist, dy / dist
            return 0.0, 0.0

        # Survival Overrides (Critical Thresholds)
        hunger_ratio = entity.hunger / entity.max_hunger
        thirst_ratio = entity.thirst / entity.max_thirst

        if thirst_ratio < 0.35 or (entity.state == "DEHYDRATED" and thirst_ratio < 0.78):
            entity.state = "DEHYDRATED"
            if entity.species == 'wolf':
                entity.chase_target = None
        elif hunger_ratio < 0.25 or (entity.state == "STARVING" and hunger_ratio < 0.50):
            entity.state = "STARVING"
        elif entity.state in ["STARVING", "DEHYDRATED"]:
            entity.state = "FORAGING"

        # Dynamic weights based on FSM state
        current_food_weight = self.weights['food']
        current_predator_weight = self.weights['predator']
        current_water_weight = self.weights['water']
        herd_multiplier = 1.0

        if entity.state == "STARVING":
            current_food_weight *= 10.0
            herd_multiplier = 0.0
        elif entity.state == "DEHYDRATED":
            current_water_weight *= 10.0
            current_food_weight = 0.0
            herd_multiplier = 0.0

        # Protective Herding logic (Adult male deer overriding state for babies in own pack)
        if entity.species == 'deer' and entity.gender == 'male' and entity.is_adult and entity.state not in ["STARVING", "DEHYDRATED"]:
            baby_in_danger = False
            pack_members = getattr(getattr(entity, 'pack', None), 'members', [])
            wb_pool = getattr(world, 'wolf_and_bear', animals)
            for other in pack_members:
                if other is not entity and not other.is_adult and not other.dead:
                    odx = other.x - entity.x
                    ody = other.y - entity.y
                    if odx * odx + ody * ody < 22500:
                        # Check for wolf or active bear near baby
                        for wolf in wb_pool:
                            if not wolf.dead and (
                                wolf.species == 'wolf'
                                or (wolf.species == 'bear' and getattr(wolf, 'state', '') not in {'SLEEPING', 'HIBERNATING'})
                            ):
                                wdx = wolf.x - other.x
                                wdy = wolf.y - other.y
                                if wdx * wdx + wdy * wdy < 22500:
                                    baby_in_danger = True
                                    break
                        if baby_in_danger:
                            break
            if baby_in_danger:
                entity.state = "AGGRESSIVE"
            elif entity.state == "AGGRESSIVE" and getattr(getattr(entity, 'pack', None), 'group_order', None) != "STAND_GROUND":
                entity.state = "FORAGING"

        if entity.species == 'deer' and entity.state == "AGGRESSIVE":
            pk_d = getattr(entity, 'pack', None)
            stand_active = (
                pk_d is not None
                and getattr(pk_d, 'group_order', None) == "STAND_GROUND"
                and getattr(world, 'total_tick', 0) < getattr(pk_d, 'order_until_tick', 0)
            )
            wolf_close = any(
                not getattr(w, 'dead', True)
                and getattr(w, 'species', None) == 'wolf'
                and (w.x - entity.x) ** 2 + (w.y - entity.y) ** 2 <= 165.0 * 165.0
                for w in (getattr(world, 'wolf_and_bear', None) or animals)
            )
            if (not stand_active and not wolf_close) or entity.hunger < entity.max_hunger * 0.35 or entity.thirst < entity.max_thirst * 0.35:
                entity.state = "FORAGING"

        if getattr(entity, 'state', 'FORAGING') == 'FLEEING':
            current_food_weight = 0.0
            current_predator_weight *= 3.0

            flee_direction = getattr(entity, 'flee_direction', None)
            if flee_direction is not None and not getattr(entity, 'is_hidden', False):
                fx += flee_direction[0] * 4.0
                fy += flee_direction[1] * 4.0

            if entity.species == 'rabbit' and hasattr(entity, 'home_burrow') and entity.home_burrow:
                # Strong attraction to burrow while fleeing
                bdx = entity.home_burrow.x - entity.x
                bdy = entity.home_burrow.y - entity.y
                bdist = math.hypot(bdx, bdy)
                if bdist > 6:
                    fx += (bdx / bdist) * self.weights['burrow'] * 5.0
                    fy += (bdy / bdist) * self.weights['burrow'] * 5.0

        if getattr(entity, 'state', 'FORAGING') == 'HOARDING':
            current_food_weight *= 2.0
            if (
                entity.species == 'rabbit'
                and getattr(entity, 'home_burrow', None)
                and entity.carried_food > 0
                and entity.home_burrow.max_food > 0
                and (
                    entity.carried_food >= config.RABBIT_MAX_CARRIED_FOOD
                    or entity.home_burrow.food_stored + entity.carried_food >= entity.home_burrow.max_food
                )
                and entity.home_burrow.food_stored < entity.home_burrow.max_food
            ):
                current_food_weight = 0.0
                ent = entity.home_burrow.nearest_entrance(entity.x, entity.y, include_blocked=False)
                bx = ent.x if ent is not None else entity.home_burrow.x
                by = ent.y if ent is not None else entity.home_burrow.y
                bdx = bx - entity.x
                bdy = by - entity.y
                bdist = math.hypot(bdx, bdy)
                if bdist > 6:
                    fx += (bdx / bdist) * self.weights['burrow'] * 3.0
                    fy += (bdy / bdist) * self.weights['burrow'] * 3.0

        rabbit_thirsty = (entity.species == 'rabbit' and (entity.state == "DEHYDRATED" or thirst_ratio < 0.48))
        if entity.species == 'rabbit' and getattr(entity, 'home_burrow', None) and not rabbit_thirsty:
            bdx = entity.home_burrow.x - entity.x
            bdy = entity.home_burrow.y - entity.y
            bdist = math.hypot(bdx, bdy)
            if bdist > config.RABBIT_BURROW_RANGE:
                range_pressure = min(
                    2.5,
                    1.0 + (bdist - config.RABBIT_BURROW_RANGE) / 100,
                )
                fx += (bdx / bdist) * range_pressure
                fy += (bdy / bdist) * range_pressure

        if (
            entity.species == 'rabbit'
            and getattr(entity, 'home_burrow', None)
            and not rabbit_thirsty
            and entity.home_burrow.food_stored > 0
            and entity.hunger < entity.max_hunger
        ):
            bdx = entity.home_burrow.x - entity.x
            bdy = entity.home_burrow.y - entity.y
            bdist = math.hypot(bdx, bdy)
            if 6 < bdist < 350:
                fx += (bdx / bdist) * self.weights['burrow'] * 3.0
                fy += (bdy / bdist) * self.weights['burrow'] * 3.0

        deer_alpha_leader = None
        deer_emergency = False
        if (
            entity.species == 'deer'
            and not getattr(entity, 'is_player', False)
            and getattr(entity, 'pack', None) is not None
            and getattr(entity.pack, 'alpha', None) is not None
            and entity.pack.alpha is not entity
            and not getattr(entity.pack.alpha, 'dead', True)
        ):
            deer_alpha_leader = entity.pack.alpha
            deer_emergency = bool(
                entity.state in {"FLEEING", "STARVING", "DEHYDRATED", "AGGRESSIVE", "SLEEPING"}
                or entity.hunger < entity.max_hunger * config.DEER_REALLY_HUNGRY_RATIO
                or entity.thirst < entity.max_thirst * config.DEER_REALLY_THIRSTY_RATIO
                or getattr(entity, '_seeking_cold_shelter', False)
                or getattr(entity, 'retreat_timer', 0) > 0
                or getattr(entity, 'yielded_to_actor', None) is not None
                or getattr(entity, 'duel_opponent', None) is not None
                or getattr(entity, 'standoff_opponent', None) is not None
                or getattr(entity.pack, 'group_order', None) in ("RETREAT", "CONTEST_STANDOFF", "CONTEST_DUEL", "STAND_GROUND")
            )

        # 1. Food attraction
        if entity.species in ['rabbit', 'deer', 'sparrow'] and current_food_weight > 0:
            # Herbivores seek plants
            closest_plant = None
            best_score_sq = 90000.0
            plants_to_check = (
                world.plant_hash_300.get_nearby(entity.x, entity.y)
                if hasattr(world, 'plant_hash_300')
                else (world.trees + world.bushes)
            )
            ex, ey = entity.x, entity.y
            is_seed_eater = entity.species in ('rabbit', 'sparrow')
            season = world.season

            for plant in plants_to_check:
                if plant.dead:
                    continue
                if deer_alpha_leader is not None and not deer_emergency:
                    adx_p = plant.x - deer_alpha_leader.x
                    ady_p = plant.y - deer_alpha_leader.y
                    if adx_p * adx_p + ady_p * ady_p > (config.DEER_ALPHA_SIGHT_RADIUS * 0.90) ** 2:
                        continue
                dx = plant.x - ex
                dy = plant.y - ey
                d_sq = dx * dx + dy * dy
                if d_sq >= 90000.0:
                    continue
                if hasattr(plant, 'nut_offsets'):
                    has_leaves = plant.has_leaves(season)
                    has_food = (
                        plant.nut_count > 0
                        if is_seed_eater
                        else (
                            has_leaves
                            or (
                                entity.species == 'deer'
                                and (
                                    season == "winter"
                                    or (season == "fall" and entity.hunger < entity.max_hunger * 0.65)
                                )
                            )
                        )
                    )
                    w_p = 1.25 if is_seed_eater else (0.95 if has_leaves else 0.65)
                elif hasattr(plant, 'grass_blades'):
                    has_food = (
                        plant.food_count > 0
                        and (not is_seed_eater or (entity.species == 'rabbit' and entity.hunger < entity.max_hunger))
                    )
                    w_p = 0.85
                else:
                    has_food = plant.food_count > 0
                    w_p = 1.5
                if has_food:
                    score_sq = d_sq / (w_p * w_p)
                    if score_sq < best_score_sq:
                        best_score_sq = score_sq
                        closest_plant = plant

            if closest_plant is not None:
                min_dist = math.hypot(closest_plant.x - ex, closest_plant.y - ey)
                if min_dist >= getattr(closest_plant, 'radius', 14.0) * 0.65:
                    mult = max(0, (entity.max_hunger - entity.hunger) / entity.max_hunger)
                    if (
                        entity.species == 'rabbit'
                        and getattr(entity, 'home_burrow', None)
                        and entity.carried_food < config.RABBIT_MAX_CARRIED_FOOD
                        and entity.home_burrow.max_food > 0
                        and entity.home_burrow.food_stored + entity.carried_food < entity.home_burrow.max_food
                    ):
                        mult = max(mult, 1.0)
                    if entity.species == 'sparrow' and entity.hunger < entity.max_hunger * 0.9:
                        mult = max(mult, 1.0)
                    hunger_force = 4.0 if entity.species == 'sparrow' and mult > 0 else (3.0 if mult > 0.5 else 1.0)
                    fx += (closest_plant.x - entity.x) / min_dist * current_food_weight * mult * hunger_force
                    fy += (closest_plant.y - entity.y) / min_dist * current_food_weight * mult * hunger_force

        # 2. Water attraction
        water_mult = (entity.max_thirst - entity.thirst) / entity.max_thirst
        thirst_force = 4.5 if water_mult > 0.45 else 1.8

        if entity.species != 'fish' and entity.thirst < entity.max_thirst * 0.78:
            best_w = world.river.nearest_unfrozen_bank_point(entity.x, entity.y, world.season)
            best_w_dist = math.hypot(best_w[0] - entity.x, best_w[1] - entity.y)
            wh_range = 1800 if entity.state == "DEHYDRATED" else 420
            for wh in world.water_holes:
                if not wh.frozen:
                    dx = wh.x - entity.x
                    dy = wh.y - entity.y
                    dist = math.hypot(dx, dy)
                    if dist < wh_range and dist < best_w_dist:
                        best_w_dist = dist
                        best_w = (wh.x, wh.y)
            if best_w is not None and best_w_dist > 1.0:
                fx += ((best_w[0] - entity.x) / best_w_dist) * current_water_weight * water_mult * thirst_force
                fy += ((best_w[1] - entity.y) / best_w_dist) * current_water_weight * water_mult * thirst_force

        # System 2/3/4 steering overlays: territory contest, border chase, and winter shelter
        bc = getattr(entity, 'border_chase_target', None)
        if (
            bc is not None
            and not getattr(bc, 'dead', True)
            and getattr(world, 'total_tick', 0) < getattr(entity, 'border_chase_until_tick', 0)
            and entity.state not in {"STARVING", "DEHYDRATED", "FLEEING"}
        ):
            bdx, bdy = bc.x - entity.x, bc.y - entity.y
            bd = math.hypot(bdx, bdy)
            if bd > 18.0:
                fx += (bdx / bd) * 2.2
                fy += (bdy / bd) * 2.2

        tt = getattr(entity, 'territory_target', None)
        if tt is not None and entity.state not in {"SLEEPING", "FLEEING", "STARVING", "DEHYDRATED"}:
            tdx, tdy = tt[0] - entity.x, tt[1] - entity.y
            td = math.hypot(tdx, tdy)
            if td <= 26.0:
                entity.territory_target = None
            else:
                tt_w = 2.0 if (getattr(entity, 'pack', None) is not None and entity.pack.alpha is entity) else 1.4
                fx += (tdx / td) * tt_w
                fy += (tdy / td) * tt_w

        # Winter tree-shelter hysteresis: stay under evergreen pines / windbreaks until warmed up
        warmth_now = getattr(entity, 'warmth', 100.0)
        if world.season == "winter" or getattr(world, 'weather', 'clear') == "snow":
            cold_enter = 62.0 if getattr(world, 'weather', 'clear') == "snow" else 56.0
            if warmth_now < cold_enter:
                entity._seeking_cold_shelter = True
            elif warmth_now >= 72.0:
                entity._seeking_cold_shelter = False
        else:
            entity._seeking_cold_shelter = False

        if (
            getattr(entity, '_seeking_cold_shelter', False)
            and entity.species != 'fish'
            and entity.state not in {"FLEEING", "SLEEPING", "HIBERNATING", "DEHYDRATED", "STARVING"}
        ):
            best_sh = None
            best_sh_r = 16.0
            best_sh_d2 = float('inf')
            if hasattr(world, 'plant_hash_300'):
                for pl in world.plant_hash_300.get_nearby(entity.x, entity.y):
                    if hasattr(pl, 'tree_type') and pl.tree_type == 'pine' and not pl.dead:
                        d2 = (pl.x - entity.x) ** 2 + (pl.y - entity.y) ** 2
                        if d2 < 340.0 * 340.0 and d2 < best_sh_d2:
                            best_sh_d2 = d2
                            best_sh = (pl.x, pl.y)
                            best_sh_r = getattr(pl, 'radius', 16.0)
            if best_sh is None:
                scan_lim = (900.0 if config.WORLD_MODE == "large" else 550.0) ** 2
                fallback_tree = None
                fallback_r = 16.0
                fallback_d2 = scan_lim
                for tr in getattr(world, 'trees', ()):
                    if tr.dead:
                        continue
                    d2 = (tr.x - entity.x) ** 2 + (tr.y - entity.y) ** 2
                    if getattr(tr, 'tree_type', '') == 'pine':
                        if d2 < best_sh_d2 and d2 < scan_lim:
                            best_sh_d2 = d2
                            best_sh = (tr.x, tr.y)
                            best_sh_r = getattr(tr, 'radius', 16.0)
                    elif d2 < fallback_d2:
                        fallback_d2 = d2
                        fallback_tree = (tr.x, tr.y)
                        fallback_r = getattr(tr, 'radius', 16.0)
                if best_sh is None and fallback_tree is not None:
                    best_sh = fallback_tree
                    best_sh_d2 = fallback_d2
                    best_sh_r = fallback_r
                if best_sh is None:
                    for lg in getattr(world, 'fallen_logs', ()):
                        d2 = (lg.x - entity.x) ** 2 + (lg.y - entity.y) ** 2
                        if d2 < best_sh_d2 and d2 < scan_lim:
                            best_sh_d2 = d2
                            best_sh = (lg.x, lg.y)
                            best_sh_r = getattr(lg, 'radius', 14.0)
            if best_sh is not None:
                if best_sh_d2 <= (best_sh_r * 1.25) ** 2:
                    # Already sheltered under tree/log: hold position to warm up
                    fx *= 0.08
                    fy *= 0.08
                else:
                    sd = math.sqrt(best_sh_d2)
                    w_sh = 5.5 if warmth_now < 32.0 else 3.4
                    fx += ((best_sh[0] - entity.x) / sd) * w_sh
                    fy += ((best_sh[1] - entity.y) / sd) * w_sh

        # 3. Predators & Prey & Friends (including Boids)
        boids_neighbors = 0
        avg_vx, avg_vy = 0.0, 0.0
        center_x, center_y = 0.0, 0.0
        if entity.species == 'wolf' and getattr(entity, 'pack', None) is not None:
            social_neighbors = [
                other for other in entity.pack.members
                if other is not entity
                and not other.dead
                and getattr(other, 'state', None) != "SLEEPING"
                and math.hypot(other.x - entity.x, other.y - entity.y) < 450
            ]
        elif entity.species == 'wolf':
            social_neighbors = [
                other for other in animals
                if other is not entity
                and not other.dead
                and other.species == 'wolf'
                and math.hypot(other.x - entity.x, other.y - entity.y) < 200
            ][:3]
        elif entity.species == 'deer' and getattr(entity, 'pack', None) is not None:
            social_neighbors = [
                other for other in entity.pack.members
                if other is not entity
                and not other.dead
                and math.hypot(other.x - entity.x, other.y - entity.y) < 450
            ]
        elif entity.species == 'rabbit' and getattr(entity, 'pack', None) is not None:
            social_neighbors = [
                other for other in entity.pack.members
                if other is not entity
                and not other.dead
                and not getattr(other, 'is_hidden', False)
                and math.hypot(other.x - entity.x, other.y - entity.y) < 260
            ]
        else:
            social_neighbors = []

        boids_neighbors = len(social_neighbors)
        for other in social_neighbors:
            avg_vx += other.vx
            avg_vy += other.vy
            center_x += other.x
            center_y += other.y

        # Wolf Attention Span Logic, Pack Meat Sharing & Single Pack Target Coordination
        if entity.species == 'wolf' and entity.state not in {"SLEEPING", "GATHERING_TO_SLEEP", "DEHYDRATED", "LUNGING"}:
            pack = getattr(entity, 'pack', None)
            shared_carcass = getattr(pack, 'shared_carcass', None) if pack is not None else None
            if (
                shared_carcass is not None
                and (shared_carcass.dead or shared_carcass.nutrients <= 0)
            ):
                pack.shared_carcass = None
                shared_carcass = None

            if (
                entity.feeding_cooldown <= 0
                and entity.hunger < entity.max_hunger * 0.9
                and shared_carcass is not None
                and math.hypot(shared_carcass.x - entity.x, shared_carcass.y - entity.y) < 450
            ):
                entity.state = "FEEDING"
                entity.chase_target = None
                cdx = shared_carcass.x - entity.x
                cdy = shared_carcass.y - entity.y
                cdist = math.hypot(cdx, cdy)
                if cdist > 2.0:
                    return cdx / cdist, cdy / cdist
                return 0.0, 0.0

            # Keep pack locked onto a single shared target when active
            if pack is not None and pack.hunt_target is not None:
                ht = pack.hunt_target
                cx, cy = pack.centroid()
                ht_invalid = (
                    ht.dead
                    or getattr(ht, 'is_hidden', False)
                    or not self._is_wolf_prey(ht)
                    or (
                        math.hypot(ht.x - cx, ht.y - cy) > 420
                        and math.hypot(ht.x - entity.x, ht.y - entity.y) > 420
                    )
                )
                if ht_invalid:
                    pack.hunt_target = None

            assisting_pack_hunt = (
                pack is not None
                and pack.hunt_target is not None
                and getattr(pack.hunt_target, 'species', None) in ('deer', 'beaver')
                and getattr(entity, 'feeding_cooldown', 0) < config.PREDATOR_FULL_COOLDOWN * 0.6
                and getattr(entity, 'wander_timer', 0) <= 0
                and math.hypot(pack.hunt_target.x - entity.x, pack.hunt_target.y - entity.y) <= 340
            )

            if (
                (entity.hunger >= entity.max_hunger * 0.9 or getattr(entity, 'feeding_cooldown', 0) > 0)
                and not assisting_pack_hunt
            ):
                if entity.state not in {"STARVING", "DEHYDRATED"}:
                    entity.state = "WANDERING"
                entity.chase_target = None
            elif getattr(entity, 'wander_timer', 0) > 0:
                if entity.state not in {"STARVING", "DEHYDRATED"}:
                    entity.state = "WANDERING"
                entity.chase_target = None
            else:
                if entity.state not in {"STARVING", "DEHYDRATED"}:
                    entity.state = "HUNTING"

                if (
                    pack is not None
                    and pack.hunt_target is not None
                    and pack.hunt_target not in getattr(entity, 'ignored_prey', {})
                ):
                    if entity.chase_target is not pack.hunt_target:
                        entity.chase_target = pack.hunt_target
                        entity.chase_timer = 0
                elif (
                    not entity.chase_target
                    or entity.chase_target.dead
                    or getattr(entity.chase_target, 'is_hidden', False)
                    or not self._is_wolf_prey(entity.chase_target)
                    or entity.chase_target in getattr(entity, 'ignored_prey', {})
                ):
                    best_target = None
                    best_dist = float('inf')
                    for a in animals:
                        if (
                            self._is_wolf_prey(a)
                            and not a.dead
                            and not getattr(a, 'is_hidden', False)
                            and a not in getattr(entity, 'ignored_prey', {})
                        ):
                            d = math.hypot(a.x - entity.x, a.y - entity.y)
                            det_lim = 320.0 * (0.42 if (a.species in ('fox', 'wolf') and getattr(a, 'state', '') == 'STALKING') else 1.0)
                            if hasattr(a, 'is_concealed_in_grass') and a.is_concealed_in_grass(world):
                                det_lim *= config.GRASS_CONCEAL_DETECT_MULT
                            if d < det_lim and d < best_dist:
                                best_dist = d
                                best_target = a
                    if best_target:
                        entity.chase_target = best_target
                        entity.chase_timer = 0
                        if pack is not None:
                            pack.hunt_target = best_target
                            is_large = best_target.species in ('deer', 'beaver')
                            for mate in pack.members:
                                if (
                                    mate is not entity
                                    and not mate.dead
                                    and mate.state not in {"SLEEPING", "GATHERING_TO_SLEEP", "DEHYDRATED", "FEEDING", "LUNGING"}
                                    and best_target not in getattr(mate, 'ignored_prey', {})
                                    and (
                                        (mate.feeding_cooldown <= 0 and mate.hunger < mate.max_hunger * 0.9)
                                        or (is_large and mate.feeding_cooldown < config.PREDATOR_FULL_COOLDOWN * 0.6)
                                    )
                                ):
                                    mate.chase_target = best_target
                                    mate.chase_timer = 0

                if entity.chase_target:
                    entity.chase_timer += 1
                    wounded = entity.chase_target.health < entity.chase_target.max_health
                    max_chase = 900 if wounded else 660
                    if entity.chase_timer > max_chase:
                        if hasattr(entity, 'ignored_prey'):
                            entity.ignored_prey[entity.chase_target] = 1200 # Ignore for 20 seconds
                        if pack is not None and pack.hunt_target is entity.chase_target:
                            pack.hunt_target = None
                        entity.chase_target = None
                        entity.wander_timer = 300 # Wander for 5 seconds
                elif getattr(entity, 'track_follow_timer', 0) > 0:
                    entity.track_follow_timer -= 1
                elif hasattr(world, 'find_fresh_prey_track'):
                    tr = world.find_fresh_prey_track(entity.x, entity.y, ('deer', 'beaver'), 260.0 * config.WORLD_SCALE)
                    if tr is not None:
                        tx, ty, tdx, tdy = tr
                        # Head along track direction (or first toward track if far)
                        if math.hypot(tx - entity.x, ty - entity.y) > 45.0:
                            d = math.hypot(tx - entity.x, ty - entity.y)
                            entity.track_follow_dir = ((tx - entity.x) / d, (ty - entity.y) / d)
                        else:
                            entity.track_follow_dir = (tdx, tdy)
                        entity.track_follow_timer = 75

        if (
            entity.species == 'wolf'
            and entity.state not in {"WANDERING", "FEEDING", "LUNGING", "DEHYDRATED", "FLEEING"}
            and entity.chase_target is not None
            and not entity.chase_target.dead
        ):
            target = entity.chase_target
            target_x = target.x + target.vx * 10
            target_y = target.y + target.vy * 10
            raw_dist = math.hypot(target.x - entity.x, target.y - entity.y)
            if raw_dist > 420:
                if getattr(entity, 'pack', None) is not None and entity.pack.hunt_target is target:
                    entity.pack.hunt_target = None
                entity.chase_target = None
            else:
                steer_x, steer_y = target_x, target_y
                pack = getattr(entity, 'pack', None)
                if pack is not None and raw_dist > config.WOLF_LUNGE_RANGE * 0.95:
                    hunters = sorted(
                        [
                            m for m in pack.members
                            if not m.dead
                            and m.chase_target is target
                            and m.state not in {"SLEEPING", "GATHERING_TO_SLEEP", "WANDERING", "FEEDING"}
                        ],
                        key=id,
                    )
                    if len(hunters) >= 2 and entity in hunters:
                        idx = hunters.index(entity)
                        base_angle = math.atan2(hunters[0].y - target_y, hunters[0].x - target_x)
                        slot_angle = base_angle + idx * (math.tau / len(hunters))
                        taper = min(1.0, max(0.0, (raw_dist - config.WOLF_LUNGE_RANGE) / 110.0))
                        surround_r = 12.0 + (config.WOLF_SURROUND_RADIUS - 12.0) * taper
                        steer_x = target_x + math.cos(slot_angle) * surround_r
                        steer_y = target_y + math.sin(slot_angle) * surround_r
                pdx = steer_x - entity.x
                pdy = steer_y - entity.y
                pdist = math.hypot(pdx, pdy)
                if pdist > 0:
                    fx += (pdx / pdist) * self.weights['prey'] * 2.4
                    fy += (pdy / pdist) * self.weights['prey'] * 2.4
        elif (
            entity.species == 'wolf'
            and getattr(entity, 'howl_move_timer', 0) > 0
            and getattr(entity, 'howl_target', None) is not None
            and entity.state not in {"SLEEPING", "GATHERING_TO_SLEEP", "DEHYDRATED", "LUNGING"}
        ):
            hx, hy = entity.howl_target
            hdx, hdy = hx - entity.x, hy - entity.y
            hdist = math.hypot(hdx, hdy)
            if hdist > 28.0:
                fx += (hdx / hdist) * 2.2
                fy += (hdy / hdist) * 2.2
            else:
                entity.howl_move_timer = 0
        elif (
            entity.species == 'wolf'
            and entity.state == "HUNTING"
            and getattr(entity, 'track_follow_timer', 0) > 0
            and getattr(entity, 'track_follow_dir', None) is not None
        ):
            tdx, tdy = entity.track_follow_dir
            fx += tdx * self.weights['prey'] * 1.4
            fy += tdy * self.weights['prey'] * 1.4

        nearby_animals = (
            world.spatial_hash.get_nearby(entity.x, entity.y)
            if hasattr(world, 'spatial_hash')
            else animals
        )
        max_interact_dist = max(200, config.DEER_OTHER_HERD_SEPARATION_RANGE)
        max_interact_sq = max_interact_dist * max_interact_dist
        ex, ey = entity.x, entity.y
        for other in nearby_animals:
            if other is entity or other.dead or not hasattr(other, 'species'):
                continue
            dx = other.x - ex
            if abs(dx) >= max_interact_dist:
                continue
            dy = other.y - ey
            if abs(dy) >= max_interact_dist:
                continue
            d_sq = dx * dx + dy * dy
            if d_sq >= max_interact_sq:
                continue
            dist = math.sqrt(d_sq)

            if dist == 0 and other.species == entity.species and entity.species in ['rabbit', 'deer']:
                separation = self.weights['separation']
                if entity.species == 'rabbit':
                    separation *= 1.5
                fx += separation if id(entity) < id(other) else -separation

            if 0 < dist < max_interact_dist:
                if dist < 200 and entity.species == 'wolf' and (other.species in ['rabbit', 'deer'] or self._is_wolf_prey(other)):
                    # Wolf repelled by aggressive deer
                    if other.species == 'deer' and getattr(other, 'state', '') == 'AGGRESSIVE':
                        fx -= (dx / dist) * self.weights['prey'] * 2.0
                        fy -= (dy / dist) * self.weights['prey'] * 2.0
                elif (
                    dist < 200
                    and entity.species == 'snake'
                    and (
                        (other.species == 'fish' and getattr(other, 'underwater', False))
                        or (
                            not getattr(entity, 'climbing_tree', None)
                            and other.species == 'sparrow'
                            and not getattr(other, 'flying', False)
                            and getattr(other, 'in_tree', None) is None
                            and not getattr(other, 'is_hidden', False)
                        )
                    )
                    and entity.hunger < entity.max_hunger * 0.9
                ):
                    fx += (dx / dist) * self.weights['prey']
                    fy += (dy / dist) * self.weights['prey']
                elif (
                    entity.species in ['rabbit', 'deer']
                    and (
                        other.species == 'wolf'
                        or (other.species == 'bear' and getattr(other, 'state', '') not in {'SLEEPING', 'HIBERNATING'})
                        or (
                            entity.species == 'rabbit'
                            and other.species == 'snake'
                            and not getattr(other, 'is_hidden', False)
                            and not getattr(other, 'underwater', False)
                        )
                    )
                ):
                    pred_range = self._eff_detect_range(
                        entity, world, other,
                        (
                            160
                            if entity.state == "AGGRESSIVE"
                            else (
                                config.PREY_SNAKE_DETECTION_RANGE
                                if other.species == 'snake'
                                else config.PREY_PREDATOR_DETECTION_RANGE
                            )
                        ),
                        dist=dist,
                    )
                    if dist < pred_range:
                        # Predator
                        if entity.species == 'deer' and entity.state == "AGGRESSIVE":
                            ep_ag = getattr(entity, 'pack', None)
                            if getattr(ep_ag, 'group_order', None) == "STAND_GROUND":
                                # Hold herd line around Alpha; only front-rank (Alpha/Rank 2) steps gently toward close intruders
                                is_front = (ep_ag is not None and (ep_ag.alpha is entity or getattr(entity, 'group_rank', 99) <= 2))
                                if is_front and 38.0 < dist < 78.0:
                                    fx += (dx / dist) * abs(current_predator_weight) * 0.55
                                    fy += (dy / dist) * abs(current_predator_weight) * 0.55
                            elif 32.0 < dist < 95.0:
                                fx += (dx / dist) * abs(current_predator_weight) * 1.1
                                fy += (dy / dist) * abs(current_predator_weight) * 1.1
                        elif entity.state == "AGGRESSIVE":
                            fx += (dx / dist) * abs(current_predator_weight) * 2.0
                            fy += (dy / dist) * abs(current_predator_weight) * 2.0
                        else:
                            fx += (dx / dist) * current_predator_weight
                            fy += (dy / dist) * current_predator_weight
                            entity.ai.update_memory(entity.x, entity.y, 5, 'danger') # Negative association
                elif entity.species == 'sparrow' and other.species in ['hawk', 'snake', 'wolf']:
                    sp_eff = self._eff_detect_range(entity, world, other, 180, dist=dist)
                    if dist < sp_eff and not getattr(entity, 'is_hidden', False):
                        escape_weight = 4.0 if entity.flying else 2.0
                        fx -= (dx / dist) * escape_weight
                        fy -= (dy / dist) * escape_weight
                elif entity.species == other.species:
                    if entity.species == 'deer':
                        same_pack = (
                            getattr(entity, 'pack', None) is not None
                            and getattr(other, 'pack', None) is entity.pack
                        )
                        eligible_to_pair = False
                        if (
                            not same_pack
                            and getattr(entity, 'is_adult', False)
                            and getattr(other, 'is_adult', False)
                            and getattr(entity, 'mate', None) is None
                            and getattr(other, 'mate', None) is None
                            and entity.gender != other.gender
                            and getattr(entity, 'pack_leave_cooldown', 0) == 0
                            and getattr(other, 'pack_leave_cooldown', 0) == 0
                            and entity.state not in {"SLEEPING", "FLEEING", "AGGRESSIVE"}
                            and other.state not in {"SLEEPING", "FLEEING", "AGGRESSIVE"}
                            and getattr(entity, 'pack', None) is not None
                            and getattr(other, 'pack', None) is not None
                        ):
                            my_adults = sum(1 for m in entity.pack.members if not m.dead and m.is_adult)
                            other_adults = sum(1 for m in other.pack.members if not m.dead and m.is_adult)
                            eligible_to_pair = (
                                my_adults + other_adults <= config.DEER_MAX_PACK_ADULTS
                                and len(entity.pack.members) + len(other.pack.members) <= config.DEER_MAX_PACK_SIZE
                            )

                        if same_pack or eligible_to_pair:
                            if dist < 35:
                                separation = self.weights['separation'] * (1.0 - dist / 35)
                                fx -= (dx / dist) * separation
                                fy -= (dy / dist) * separation
                        elif dist < config.DEER_OTHER_HERD_SEPARATION_RANGE:
                            sep_strength = (
                                config.DEER_OTHER_HERD_SEPARATION_WEIGHT
                                * (1.0 - dist / config.DEER_OTHER_HERD_SEPARATION_RANGE)
                            )
                            if entity.state in {"STARVING", "DEHYDRATED", "FLEEING"}:
                                sep_strength *= 0.25
                            fx -= (dx / dist) * sep_strength
                            fy -= (dy / dist) * sep_strength
                    else:
                        if entity.species == 'wolf':
                            separation_range = (
                                24
                                if (getattr(entity, 'chase_target', None) is not None or entity.state == "FEEDING")
                                else config.WOLF_PACK_SEPARATION_RANGE
                            )
                        else:
                            separation_range = 35
                        if dist < separation_range:
                            separation = self.weights['separation']
                            if entity.species == 'rabbit':
                                separation *= 1.5
                                separation *= 1.0 - dist / separation_range
                            elif entity.species == 'wolf':
                                separation *= 1.0 - dist / separation_range
                            fx -= (dx / dist) * separation
                            fy -= (dy / dist) * separation

        if boids_neighbors > 0:
            avg_vx /= boids_neighbors
            avg_vy /= boids_neighbors
            center_x /= boids_neighbors
            center_y /= boids_neighbors

            eff_herd_mult = (
                herd_multiplier * 0.25
                if (entity.species == 'wolf' and getattr(entity, 'chase_target', None) is not None)
                else herd_multiplier
            )

            # Alignment
            if math.hypot(avg_vx, avg_vy) > 0:
                mag = math.hypot(avg_vx, avg_vy)
                social_weight = 0.2 if entity.species == 'deer' else 1.0
                fx += (avg_vx / mag) * self.weights['alignment'] * eff_herd_mult * social_weight
                fy += (avg_vy / mag) * self.weights['alignment'] * eff_herd_mult * social_weight

            # Cohesion
            cdx = center_x - entity.x
            cdy = center_y - entity.y
            cdist = math.hypot(cdx, cdy)
            if cdist > 0:
                social_weight = 0.2 if entity.species == 'deer' else (0.45 if entity.species == 'rabbit' else 1.0)
                if entity.species == 'deer' and cdist > 75:
                    social_weight = max(social_weight, min(2.0, (cdist - 75) / 60.0 + 0.8))
                elif entity.species == 'wolf' and cdist > 45:
                    social_weight = max(social_weight, min(2.6, (cdist - 45) / 40.0 + 1.1))
                fx += (cdx / cdist) * self.weights['cohesion'] * eff_herd_mult * social_weight
                fy += (cdy / cdist) * self.weights['cohesion'] * eff_herd_mult * social_weight

        # Active standoff / hierarchy duel / yielded retreat / Alpha group orders (never override starvation/dehydration)
        if entity.state not in {"STARVING", "DEHYDRATED"}:
            standoff_opp = getattr(entity, 'standoff_opponent', None)
            if standoff_opp is not None and not getattr(standoff_opp, 'dead', True) and getattr(entity, 'standoff_until_tick', 0) > world.total_tick:
                sdx, sdy = standoff_opp.x - entity.x, standoff_opp.y - entity.y
                sdist = math.hypot(sdx, sdy)
                target_sep = max(28.0, entity.radius + standoff_opp.radius + 14.0)
                if sdist > target_sep + 5.0 and sdist > 1e-4:
                    fx += (sdx / sdist) * 2.0
                    fy += (sdy / sdist) * 2.0
                elif 1e-4 < sdist < target_sep - 6.0:
                    fx -= (sdx / sdist) * 1.5
                    fy -= (sdy / sdist) * 1.5

            duel_opp = getattr(entity, 'duel_opponent', None)
            if duel_opp is not None and not getattr(duel_opp, 'dead', True):
                ddx, ddy = duel_opp.x - entity.x, duel_opp.y - entity.y
                ddist = math.hypot(ddx, ddy)
                if ddist > entity.radius + duel_opp.radius + 6.0:
                    fx += (ddx / ddist) * 2.8
                    fy += (ddy / ddist) * 2.8
                entity.aggressive_target = duel_opp
            yield_actor = getattr(entity, 'yielded_to_actor', None)
            if yield_actor is not None and not getattr(yield_actor, 'dead', True) and getattr(entity, 'yielded_until_tick', 0) > world.total_tick:
                ydx, ydy = entity.x - yield_actor.x, entity.y - yield_actor.y
                ydist = math.hypot(ydx, ydy)
                if 1e-4 < ydist < 220.0:
                    fx += (ydx / ydist) * 3.0
                    fy += (ydy / ydist) * 3.0

            epack = getattr(entity, 'pack', None)
            if epack is not None:
                active_duel = getattr(epack, 'active_duel', None)
                if active_duel is not None:
                    d_a, d_b = active_duel
                    if (
                        not getattr(d_a, 'dead', True)
                        and not getattr(d_b, 'dead', True)
                        and entity is not d_a
                        and entity is not d_b
                    ):
                        mx = (d_a.x + d_b.x) * 0.5
                        my = (d_a.y + d_b.y) * 0.5
                        spectators = [
                            m for m in epack.members
                            if m is not d_a and m is not d_b and not getattr(m, 'dead', True)
                        ]
                        try:
                            s_idx = spectators.index(entity)
                        except ValueError:
                            s_idx = 0
                        ring_ang = (2.0 * math.pi * s_idx) / max(1, len(spectators))
                        rx = mx + math.cos(ring_ang) * 62.0
                        ry = my + math.sin(ring_ang) * 62.0
                        rdx, rdy = rx - entity.x, ry - entity.y
                        rdist = math.hypot(rdx, rdy)
                        if rdist > 8.0:
                            fx += (rdx / rdist) * 2.3
                            fy += (rdy / rdist) * 2.3

            if epack is not None and getattr(epack, 'group_order', None) is not None and world.total_tick < getattr(epack, 'order_until_tick', 0):
                g_order = epack.group_order
                gtgt = getattr(epack, 'order_target', None)
                if g_order == "SURROUND_BARK" and gtgt is not None and not getattr(gtgt, 'dead', True):
                    if epack.alpha is not None and not epack.alpha.dead and entity is not epack.alpha:
                        adx, ady = epack.alpha.x - entity.x, epack.alpha.y - entity.y
                        ad = math.hypot(adx, ady)
                        if ad > 110.0:
                            fx += (adx / ad) * 2.6
                            fy += (ady / ad) * 2.6
                    ang_to = math.atan2(entity.y - gtgt.y, entity.x - gtgt.x) + 0.65
                    tx = gtgt.x + math.cos(ang_to) * 70.0
                    ty = gtgt.y + math.sin(ang_to) * 70.0
                    odx, ody = tx - entity.x, ty - entity.y
                    od = math.hypot(odx, ody)
                    if od > 4.0:
                        fx += (odx / od) * 2.5
                        fy += (ody / od) * 2.5
                elif g_order == "STAND_GROUND" and gtgt is not None and not getattr(gtgt, 'dead', True):
                    if epack.alpha is not None and not epack.alpha.dead and entity is not epack.alpha:
                        # Subordinates form defensive line behind Alpha so Alpha stands as first line of defense
                        bx, by = epack.alpha.x - gtgt.x, epack.alpha.y - gtgt.y
                        bd = math.hypot(bx, by)
                        ux, uy = (bx / bd, by / bd) if bd > 1e-4 else (-1.0, 0.0)
                        px, py = -uy, ux
                        non_alphas = [m for m in epack.members if m is not epack.alpha and not getattr(m, 'dead', True)]
                        try:
                            m_idx = non_alphas.index(entity)
                        except ValueError:
                            m_idx = 0
                        lat = (m_idx - (len(non_alphas) - 1) * 0.5) * 24.0
                        tx = epack.alpha.x + ux * 36.0 + px * lat
                        ty = epack.alpha.y + uy * 36.0 + py * lat
                        adx, ady = tx - entity.x, ty - entity.y
                        ad = math.hypot(adx, ady)
                        if ad > 6.0:
                            fx += (adx / ad) * 2.6
                            fy += (ady / ad) * 2.6
                elif g_order in ("CONTEST_STANDOFF", "CONTEST_DUEL", "CONTEST") and gtgt is not None and not getattr(gtgt, 'dead', True):
                    if epack.alpha is not None and not epack.alpha.dead and entity is not epack.alpha:
                        # Groupmates line up behind their Alpha facing the rival group
                        bx, by = epack.alpha.x - gtgt.x, epack.alpha.y - gtgt.y
                        bd = math.hypot(bx, by)
                        ux, uy = (bx / bd, by / bd) if bd > 1e-4 else (-1.0, 0.0)
                        px, py = -uy, ux
                        non_alphas = [m for m in epack.members if m is not epack.alpha and not getattr(m, 'dead', True)]
                        try:
                            m_idx = non_alphas.index(entity)
                        except ValueError:
                            m_idx = 0
                        lat = (m_idx - (len(non_alphas) - 1) * 0.5) * 26.0
                        tx = epack.alpha.x + ux * 38.0 + px * lat
                        ty = epack.alpha.y + uy * 38.0 + py * lat
                        cdx2, cdy2 = tx - entity.x, ty - entity.y
                        cd2 = math.hypot(cdx2, cdy2)
                        if cd2 > 6.0:
                            fx += (cdx2 / cd2) * 2.5
                            fy += (cdy2 / cd2) * 2.5
                    else:
                        cdx2, cdy2 = gtgt.x - entity.x, gtgt.y - entity.y
                        cd2 = math.hypot(cdx2, cdy2)
                        if cd2 > 36.0:
                            fx += (cdx2 / cd2) * 2.0
                            fy += (cdy2 / cd2) * 2.0
                elif g_order == "STALK_AMBUSH" and gtgt is not None and not getattr(gtgt, 'dead', True):
                    if epack.alpha is not None and not epack.alpha.dead and entity is not epack.alpha:
                        # Follow behind Alpha on stealth approach
                        bx, by = epack.alpha.x - gtgt.x, epack.alpha.y - gtgt.y
                        bd = math.hypot(bx, by)
                        ux, uy = (bx / bd, by / bd) if bd > 1e-4 else (-1.0, 0.0)
                        px, py = -uy, ux
                        non_alphas = [m for m in epack.members if m is not epack.alpha and not getattr(m, 'dead', True)]
                        try:
                            m_idx = non_alphas.index(entity)
                        except ValueError:
                            m_idx = 0
                        lat = (m_idx - (len(non_alphas) - 1) * 0.5) * 22.0
                        tx = epack.alpha.x + ux * 34.0 + px * lat
                        ty = epack.alpha.y + uy * 34.0 + py * lat
                        sdx2, sdy2 = tx - entity.x, ty - entity.y
                        sd2 = math.hypot(sdx2, sdy2)
                        if sd2 > 6.0:
                            fx += (sdx2 / sd2) * 2.2
                            fy += (sdy2 / sd2) * 2.2
                    else:
                        sdx2, sdy2 = gtgt.x - entity.x, gtgt.y - entity.y
                        sd2 = math.hypot(sdx2, sdy2)
                        if sd2 > entity.radius + gtgt.radius + 12.0 and sd2 > 1e-4:
                            fx += (sdx2 / sd2) * 2.4
                            fy += (sdy2 / sd2) * 2.4
                elif g_order == "CHASE_DOWN" and gtgt is not None and not getattr(gtgt, 'dead', True):
                    cdx2, cdy2 = gtgt.x - entity.x, gtgt.y - entity.y
                    cd2 = math.hypot(cdx2, cdy2)
                    if cd2 > entity.radius + gtgt.radius + 4.0 and cd2 > 1e-4:
                        fx += (cdx2 / cd2) * 2.8
                        fy += (cdy2 / cd2) * 2.8
                    entity.chase_target = gtgt
                elif g_order == "RECALL" and gtgt is not None:
                    rdx, rdy = gtgt.x - entity.x, gtgt.y - entity.y
                    rd = math.hypot(rdx, rdy)
                    if rd > 18.0:
                        fx += (rdx / rd) * 2.8
                        fy += (rdy / rd) * 2.8
                elif g_order in ("EVACUATE_BURROW", "RETREAT") and gtgt is not None:
                    edx, edy = entity.x - gtgt.x, entity.y - gtgt.y
                    ed = math.hypot(edx, edy)
                    if 1e-4 < ed < 240.0:
                        fx += (edx / ed) * 3.2
                        fy += (edy / ed) * 3.2

        # Keep young deer and wolf pups tethered closely to their living parents in the pack
        if (
            entity.species in ('deer', 'wolf')
            and not getattr(entity, 'is_adult', True)
            and getattr(entity, 'pack', None) is not None
        ):
            living_parents = [
                p for p in (getattr(entity, 'parents', None) or [])
                if p is not None and not getattr(p, 'dead', True) and p in entity.pack.members
            ]
            if living_parents:
                leader = next((p for p in living_parents if getattr(p, 'is_player', False)), living_parents[0])
                pdx = leader.x - entity.x
                pdy = leader.y - entity.y
                pdist = math.hypot(pdx, pdy)
                if getattr(leader, 'is_player', False):
                    if pdist > 110:
                        return ((pdx / pdist) * 4.5, (pdy / pdist) * 4.5)
                    if pdist > 30:
                        pull = min(5.5, 2.0 + (pdist - 30) / 28.0)
                        fx += (pdx / pdist) * pull
                        fy += (pdy / pdist) * pull
                elif pdist > 35:
                    pull = min(3.5, 1.5 + (pdist - 35) / 40.0)
                    fx += (pdx / pdist) * pull
                    fy += (pdy / pdist) * pull
        elif (
            entity.species in ('wolf', 'deer')
            and getattr(entity, 'pack', None) is not None
            and getattr(entity.pack, 'alpha', None) is not None
            and entity is not entity.pack.alpha
            and not getattr(entity, 'is_player', False)
            and getattr(entity, 'chase_target', None) is None
            and entity.state not in {"SLEEPING", "GATHERING_TO_SLEEP", "FEEDING", "STARVING", "DEHYDRATED", "FLEEING"}
        ):
            alpha_leader = entity.pack.alpha
            if not getattr(alpha_leader, 'dead', True):
                pdx = alpha_leader.x - entity.x
                pdy = alpha_leader.y - entity.y
                pdist = math.hypot(pdx, pdy)
                if entity.species == 'deer' and not deer_emergency:
                    if pdist > config.DEER_ALPHA_FOLLOW_DIST:
                        pull = min(6.5, 1.8 + (pdist - config.DEER_ALPHA_FOLLOW_DIST) / 22.0)
                        fx += (pdx / pdist) * pull
                        fy += (pdy / pdist) * pull
                    amag = math.hypot(getattr(alpha_leader, 'vx', 0.0), getattr(alpha_leader, 'vy', 0.0))
                    if amag > 0.15:
                        fx += (alpha_leader.vx / amag) * 0.95
                        fy += (alpha_leader.vy / amag) * 0.95
                elif pdist > 75.0:
                    pull = min(4.0, 1.4 + (pdist - 75.0) / 45.0)
                    fx += (pdx / pdist) * pull
                    fy += (pdy / pdist) * pull

        if entity.species == 'deer' and entity.state not in ["STARVING", "DEHYDRATED", "FLEEING", "AGGRESSIVE", "SLEEPING"]:
            pk_d = getattr(entity, 'pack', None)
            pack_members = getattr(pk_d, 'members', [])
            is_alpha_d = (pk_d is not None and getattr(pk_d, 'alpha', None) is entity)
            hungry_packmate = next(
                (
                    other for other in pack_members
                    if other is not entity
                    and not other.dead
                    and not (is_alpha_d and getattr(other, 'is_player', False))
                    and other._is_really_hungry_or_thirsty()
                ),
                None,
            )
            if hungry_packmate is not None and not (
                deer_alpha_leader is not None
                and not deer_emergency
                and math.hypot(hungry_packmate.x - deer_alpha_leader.x, hungry_packmate.y - deer_alpha_leader.y) > config.DEER_ALPHA_SIGHT_RADIUS * 0.90
            ):
                hdx = hungry_packmate.x - entity.x
                hdy = hungry_packmate.y - entity.y
                hdist = math.hypot(hdx, hdy)
                if hdist > 45:
                    fx += (hdx / hdist) * 1.4
                    fy += (hdy / hdist) * 1.4

            group_activities = [
                other for other in pack_members
                if other is not entity
                and not other.dead
                and not (is_alpha_d and getattr(other, 'is_player', False))
                and other.activity_timer > 0
                and other.activity_target is not None
                and other.current_activity in {"drinking", "eating"}
                and math.hypot(other.x - entity.x, other.y - entity.y) < 250
                and not (
                    deer_alpha_leader is not None
                    and not deer_emergency
                    and math.hypot(other.activity_target[0] - deer_alpha_leader.x, other.activity_target[1] - deer_alpha_leader.y) > config.DEER_ALPHA_SIGHT_RADIUS * 0.90
                )
                and (
                    (other.current_activity == "drinking" and entity.thirst < entity.max_thirst * 0.95)
                    or (
                        other.current_activity == "eating"
                        and entity.hunger < entity.max_hunger
                        and self._has_edible_plant_near(other.activity_target, world)
                    )
                )
            ]
            if group_activities:
                activity_leader = min(
                    group_activities,
                    key=lambda other: math.hypot(other.x - entity.x, other.y - entity.y),
                )
                target_x, target_y = activity_leader.activity_target
                adx, ady = target_x - entity.x, target_y - entity.y
                adist = math.hypot(adx, ady)
                if adist > 0:
                    fx += (adx / adist) * 2.0
                    fy += (ady / adist) * 2.0

        # Use the persistent roam direction for smooth movement; danger memory
        # has no directional information and should not become random steering.
        mem_vals = self.get_location_memory(entity.x, entity.y)
        if mem_vals['food'] > 0:
            # add small bias towards current center of grid, very rough
            grid_center_x = (entity.x // self.grid_size) * self.grid_size + self.grid_size / 2
            grid_center_y = (entity.y // self.grid_size) * self.grid_size + self.grid_size / 2
            dx, dy = grid_center_x - entity.x, grid_center_y - entity.y
            dist = math.hypot(dx, dy)
            if dist > 0:
                fx += (dx / dist) * mem_vals['food'] * 0.5
                fy += (dy / dist) * mem_vals['food'] * 0.5

        if entity.species == 'deer':
            wander_weight = getattr(entity, 'wanderlust_weight', 0.0)
            if deer_alpha_leader is not None and not deer_emergency:
                wander_weight *= 0.12
            if wander_weight > 0:
                # Use perlin-like noise or persistent random direction for wanderlust
                if not hasattr(entity, 'wander_dir_x') or random.random() < 0.02:
                    entity.wander_dir_x = random.uniform(-1, 1)
                    entity.wander_dir_y = random.uniform(-1, 1)

                # Normalize wander dir
                wdir_mag = math.hypot(entity.wander_dir_x, entity.wander_dir_y)
                if wdir_mag > 0:
                    entity.wander_dir_x /= wdir_mag
                    entity.wander_dir_y /= wdir_mag

                fx += entity.wander_dir_x * wander_weight
                fy += entity.wander_dir_y * wander_weight

        if entity.species == 'deer':
            margin = entity.radius + 80
            if entity.x < margin:
                fx += (margin - entity.x) / 80 * 6.0
                if math.cos(entity.roam_direction) < 0:
                    entity.roam_direction = math.atan2(
                        math.sin(entity.roam_direction),
                        abs(math.cos(entity.roam_direction)),
                    )
            elif entity.x > config.SCREEN_WIDTH - margin:
                fx -= (entity.x - (config.SCREEN_WIDTH - margin)) / 80 * 6.0
                if math.cos(entity.roam_direction) > 0:
                    entity.roam_direction = math.atan2(
                        math.sin(entity.roam_direction),
                        -abs(math.cos(entity.roam_direction)),
                    )
            if entity.y < margin:
                fy += (margin - entity.y) / 80 * 6.0
                if math.sin(entity.roam_direction) < 0:
                    entity.roam_direction = math.atan2(
                        abs(math.sin(entity.roam_direction)),
                        math.cos(entity.roam_direction),
                    )
            elif entity.y > config.SCREEN_HEIGHT - margin:
                fy -= (entity.y - (config.SCREEN_HEIGHT - margin)) / 80 * 6.0
                if math.sin(entity.roam_direction) > 0:
                    entity.roam_direction = math.atan2(
                        -abs(math.sin(entity.roam_direction)),
                        math.cos(entity.roam_direction),
                    )
        else:
            margin = entity.radius + 12
            if entity.x < margin:
                fx += (margin - entity.x) / margin * 2.0
                if math.cos(entity.roam_direction) < 0:
                    entity.roam_direction = math.atan2(
                        math.sin(entity.roam_direction),
                        abs(math.cos(entity.roam_direction)),
                    )
            elif entity.x > config.SCREEN_WIDTH - margin:
                fx -= (entity.x - (config.SCREEN_WIDTH - margin)) / margin * 2.0
                if math.cos(entity.roam_direction) > 0:
                    entity.roam_direction = math.atan2(
                        math.sin(entity.roam_direction),
                        -abs(math.cos(entity.roam_direction)),
                    )
            if entity.y < margin:
                fy += (margin - entity.y) / margin * 2.0
                if math.sin(entity.roam_direction) < 0:
                    entity.roam_direction = math.atan2(
                        abs(math.sin(entity.roam_direction)),
                        math.cos(entity.roam_direction),
                    )
            elif entity.y > config.SCREEN_HEIGHT - margin:
                fy -= (entity.y - (config.SCREEN_HEIGHT - margin)) / margin * 2.0
                if math.sin(entity.roam_direction) > 0:
                    entity.roam_direction = math.atan2(
                        -abs(math.sin(entity.roam_direction)),
                        math.cos(entity.roam_direction),
                    )

        # Keep animals exploring in a steady direction instead of relying on
        # tick-to-tick random jitter, which can be canceled by herd forces.
        entity.roam_timer -= 1
        if entity.roam_timer <= 0:
            entity.roam_direction = random.uniform(0, math.tau)
            entity.roam_timer = (
                random.randint(25, 60)
                if entity.species == 'fish'
                else random.randint(90, 180)
            )

        roam_weight = 0.8
        if entity.species in ['rabbit', 'deer'] and hunger_ratio > 0.8 and thirst_ratio > 0.8:
            roam_weight = 1.5
        if deer_alpha_leader is not None and not deer_emergency:
            roam_weight = 0.25
        if entity.state in ["STARVING", "DEHYDRATED", "FLEEING"]:
            roam_weight = 0.25
        if (
            entity.species == 'wolf'
            and getattr(entity, 'chase_target', None) is not None
            and entity.state not in {"WANDERING", "SLEEPING", "GATHERING_TO_SLEEP"}
        ):
            roam_weight = 0.1

        fx += math.cos(entity.roam_direction) * roam_weight
        fy += math.sin(entity.roam_direction) * roam_weight

        # Hot Summer daytime thermoregulation: seek leafy tree canopy shade, home burrow/log/dam, or unfrozen water
        if (
            world.season == "summer"
            and world.get_day_tick() < config.DAY_LENGTH
            and getattr(world, 'weather', 'clear') != "rain"
            and entity.species not in ('fish', 'snake')
            and getattr(entity, 'warmth', config.WARMTH_NEUTRAL) > 84.0
            and entity.state not in {"SLEEPING", "HIBERNATING", "FLEEING", "LUNGING", "LEAPING", "DIVING", "DEHYDRATED"}
            and not getattr(entity, 'is_hidden', False)
        ):
            cool_tgt = None
            cool_d2 = 340.0 * 340.0
            if hasattr(world, 'plant_hash'):
                for pl in world.plant_hash.get_nearby(entity.x, entity.y):
                    if hasattr(pl, 'tree_type') and not pl.dead and pl.has_leaves("summer"):
                        d2 = (pl.x - entity.x) ** 2 + (pl.y - entity.y) ** 2
                        if d2 < cool_d2:
                            cool_d2 = d2
                            cool_tgt = (pl.x, pl.y)
            hb = getattr(entity, 'home_burrow', None) or getattr(entity, 'home_dam', None)
            if hb is not None and not getattr(hb, 'dead', False):
                d2 = (hb.x - entity.x) ** 2 + (hb.y - entity.y) ** 2
                if d2 < cool_d2:
                    cool_d2 = d2
                    cool_tgt = (hb.x, hb.y)
            for wh in getattr(world, 'water_holes', ()):
                if not getattr(wh, 'frozen', False):
                    d2 = (wh.x - entity.x) ** 2 + (wh.y - entity.y) ** 2
                    if d2 < cool_d2:
                        cool_d2 = d2
                        cool_tgt = (wh.x, wh.y)
            if cool_tgt is None and hasattr(world, 'river'):
                ry_top, ry_bot = world.river.bounds_at(entity.x)
                cy_r = ry_top + 6.0 if abs(entity.y - ry_top) <= abs(entity.y - ry_bot) else ry_bot - 6.0
                if abs(entity.y - cy_r) <= 340.0:
                    cool_tgt = (entity.x, cy_r)
            if cool_tgt is not None:
                cdx, cdy = cool_tgt[0] - entity.x, cool_tgt[1] - entity.y
                cd = math.hypot(cdx, cdy)
                if cd > 8.0:
                    heat_w = 2.6 if getattr(entity, 'warmth', 72.0) >= config.WARMTH_OVERHEAT_THRESHOLD else 1.5
                    fx += (cdx / cd) * heat_w
                    fy += (cdy / cd) * heat_w

        # Non-emergency deer stay within sight of their herd Alpha while roaming
        if deer_alpha_leader is not None and not deer_emergency:
            adx = deer_alpha_leader.x - entity.x
            ady = deer_alpha_leader.y - entity.y
            adist = math.hypot(adx, ady)
            if adist > config.DEER_ALPHA_SIGHT_RADIUS:
                fx = fx * 0.15 + (adx / adist) * 6.5
                fy = fy * 0.15 + (ady / adist) * 6.5

        # Winter packed game trail bias: prefer lower snow resistance ahead
        if (
            world.season == "winter"
            and getattr(world, 'snow_depth', 0.0) > 0.30
            and entity.species not in ('fish', 'sparrow', 'hawk', 'vulture')
            and entity.state not in {"SLEEPING", "HIBERNATING", "LUNGING", "LEAPING"}
            and hasattr(world, 'get_snow_depth')
        ):
            mag_t = math.hypot(fx, fy)
            if mag_t > 0.15:
                ang_t = math.atan2(fy, fx)
                best_ang = ang_t
                best_depth = world.get_snow_depth(entity.x + math.cos(ang_t) * 55.0, entity.y + math.sin(ang_t) * 55.0)
                for offset in (-0.61, 0.61):
                    cand_a = ang_t + offset
                    d_cand = world.get_snow_depth(entity.x + math.cos(cand_a) * 55.0, entity.y + math.sin(cand_a) * 55.0)
                    if d_cand + 0.06 < best_depth:
                        best_depth = d_cand
                        best_ang = cand_a
                if best_ang != ang_t:
                    fx = math.cos(best_ang) * mag_t
                    fy = math.sin(best_ang) * mag_t

        # NPC Grazing hold: keep deer/rabbits stationed at grass/leaves briefly while grazing
        if (
            entity.species in ('deer', 'rabbit')
            and getattr(entity, '_graze_cd', 0) > 0
            and entity.hunger < entity.max_hunger * 0.90
            and entity.thirst >= entity.max_thirst * 0.55
            and entity.state not in {"FLEEING", "DEHYDRATED", "SLEEPING", "STARVING"}
        ):
            fx *= 0.12
            fy *= 0.12

        # Preserve small steering forces for prey so conflicting goals settle
        # smoothly instead of turning every tiny imbalance into a full-speed step.
        mag = math.hypot(fx, fy)
        if entity.species in ['rabbit', 'deer'] and mag < 0.15:
            return 0.0, 0.0

        if mag > 1.0 or (
            mag > 0.0 and entity.species not in ['rabbit', 'deer']
        ):
            fx /= mag
            fy /= mag

        return fx, fy
