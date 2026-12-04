"""Stage 2 EnemyBoss2/EnemyTuteng hooks from the original enemy skins."""

from __future__ import annotations

from enemy_combat import stage_combat_profile
from monster_system import MigratedEnemy


class StageEnemyActions:
    """Replay skin action hooks after enemies advance, before removing corpses.

    ``update`` returns new enemies; the caller must extend its enemy list once.
    Create a new manager (or call ``clear``) when entering a new room.
    """

    def __init__(self):
        self._seen_attacks: dict[object, int] = {}
        self._dead_totems: set[object] = set()

    def clear(self):
        self._seen_attacks.clear()
        self._dead_totems.clear()

    @staticmethod
    def _change_defense(enemies, amount):
        # Enemy.All includes dying actors. This is a one-time arithmetic
        # change, not an aura, and the source does not clamp defense at zero.
        for enemy in enemies:
            enemy.defense = float(getattr(enemy, "defense", 0)) + amount

    @staticmethod
    def _attack_starts(enemy):
        events = getattr(enemy, "attack_events", None)
        if events is not None:
            for event in events:
                if event.get("start", False) and event.get("state") == "攻击3":
                    yield event
            return

        # Compatibility for callers that predate retained source-tick events.
        if (getattr(enemy, "state", None) == "攻击3"
                and not getattr(enemy, "is_dead", False)
                and not getattr(enemy, "is_removed", False)):
            yield {
                "serial": getattr(enemy, "attack_serial", 0),
                "source_x": enemy.rect.centerx,
                "root_y": enemy.rect.bottom,
                "facing": getattr(enemy, "facing", -1),
            }

    def update(self, enemies, difficulty="普通", world_width=None):
        """Return summoned totems and apply each original defense hook once.

        ``world_width`` mirrors the stage update interface. EnemyBoss2 sets
        the root to exactly boss.x +/- 60; the normal enemy movement tick
        applies world bounds afterward.
        """
        original_enemies = list(enemies)
        present = set(original_enemies)
        self._seen_attacks = {owner: serial for owner, serial in self._seen_attacks.items()
                              if owner in present}
        self._dead_totems.intersection_update(present)
        all_enemies = [enemy for enemy in original_enemies
                       if not getattr(enemy, "is_removed", False)]
        spawned = []

        for enemy in original_enemies:
            monster_id = getattr(enemy, "monster_id", None)
            if monster_id == 6:
                for event in self._attack_starts(enemy):
                    serial = int(event["serial"])
                    if serial <= self._seen_attacks.get(enemy, -1):
                        continue
                    profile = stage_combat_profile(100, difficulty)
                    if profile is None:
                        raise ValueError(f"Missing original totem combat profile: {difficulty}")
                    root_x = float(event.get("source_x", event.get("x", enemy.rect.centerx)))
                    root_x += 60 if event.get("facing", -1) > 0 else -60
                    root_y = float(event.get("root_y", enemy.rect.bottom))
                    totem = MigratedEnemy(root_x, name=profile["name"], monster_id=100,
                                          ground_y=root_y, source_profile=profile)
                    totem.x = root_x - totem.w / 2
                    totem.rect.x = round(totem.x)
                    spawned.append(totem)
                    all_enemies.append(totem)
                    self._change_defense(all_enemies, 20)
                    self._seen_attacks[enemy] = serial

            if (monster_id == 100 and enemy not in self._dead_totems
                    and (getattr(enemy, "is_dead", False)
                         or getattr(enemy, "state", None) == "死亡")):
                self._change_defense(all_enemies, -20)
                self._dead_totems.add(enemy)

        return spawned
