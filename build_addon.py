#!/usr/bin/env python3
"""Build The Anomaly & Ruins Collection using only Python's standard library."""

import gzip
import json
import math
import random
import shutil
import struct
import uuid
import wave
import zipfile
import zlib
from pathlib import Path


ROOT = Path(__file__).resolve().parent
BP = ROOT / "BP"
RP = ROOT / "RP"
DOCS = ROOT / "docs"
ARCHIVE = ROOT / "The_Anomaly_Collection.mcaddon"
BLOCK_VERSION = 18168865


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


class Tag:
    def __init__(self, kind, value):
        self.kind = kind
        self.value = value


def tag(kind, value):
    return Tag(kind, value)


def compound(value):
    return Tag(10, {name: as_tag(child) for name, child in value.items()})


def list_tag(element_kind, values):
    return Tag(9, (element_kind, [as_tag(value, element_kind) for value in values]))


def as_tag(value, expected_kind=None):
    if isinstance(value, Tag):
        return value
    if expected_kind is not None:
        return Tag(expected_kind, value)
    if isinstance(value, bool):
        return Tag(1, int(value))
    if isinstance(value, int):
        return Tag(3, value)
    if isinstance(value, float):
        return Tag(5, value)
    if isinstance(value, str):
        return Tag(8, value)
    if isinstance(value, dict):
        return compound(value)
    raise TypeError(f"Cannot encode NBT value {value!r}")


def nbt_string(value):
    encoded = value.encode("utf-8")
    if len(encoded) > 65535:
        raise ValueError("NBT strings cannot exceed 65535 UTF-8 bytes")
    return struct.pack("<H", len(encoded)) + encoded


def nbt_payload(value):
    kind, item = value.kind, value.value
    if kind == 1:
        return struct.pack("<b", item)
    if kind == 2:
        return struct.pack("<h", item)
    if kind == 3:
        return struct.pack("<i", item)
    if kind == 4:
        return struct.pack("<q", item)
    if kind == 5:
        return struct.pack("<f", item)
    if kind == 6:
        return struct.pack("<d", item)
    if kind == 7:
        return struct.pack("<i", len(item)) + bytes(item)
    if kind == 8:
        return nbt_string(item)
    if kind == 9:
        element_kind, values = item
        return bytes((element_kind,)) + struct.pack("<i", len(values)) + b"".join(
            nbt_payload(as_tag(child, element_kind)) for child in values
        )
    if kind == 10:
        encoded = bytearray()
        for name, child in item.items():
            encoded.append(child.kind)
            encoded.extend(nbt_string(name))
            encoded.extend(nbt_payload(child))
        encoded.append(0)
        return bytes(encoded)
    if kind == 11:
        return struct.pack("<i", len(item)) + b"".join(struct.pack("<i", child) for child in item)
    if kind == 12:
        return struct.pack("<i", len(item)) + b"".join(struct.pack("<q", child) for child in item)
    raise ValueError(f"Unsupported NBT tag kind {kind}")


def encode_nbt(root):
    if root.kind != 10:
        raise TypeError("An NBT document root must be a compound")
    # Bedrock structure files use little-endian, uncompressed NBT.
    return bytes((10,)) + nbt_string("") + nbt_payload(root)


class Structure:
    def __init__(self, width, height, depth):
        self.width = width
        self.height = height
        self.depth = depth
        self.blocks = ["minecraft:air"] * (width * height * depth)
        self.palette = [("minecraft:air", {})]
        self.palette_lookup = {json.dumps(self.palette[0], sort_keys=True): 0}
        self.position_data = {}

    def index(self, x, y, z):
        if not (0 <= x < self.width and 0 <= y < self.height and 0 <= z < self.depth):
            raise IndexError(f"Block position out of bounds: {(x, y, z)}")
        return x + z * self.width + y * self.width * self.depth

    def set(self, x, y, z, name, states=None):
        states = states or {}
        key = json.dumps((name, states), sort_keys=True)
        if key not in self.palette_lookup:
            self.palette_lookup[key] = len(self.palette)
            self.palette.append((name, states))
        self.blocks[self.index(x, y, z)] = name + "\0" + key

    def fill(self, x1, y1, z1, x2, y2, z2, name, states=None):
        for y in range(y1, y2 + 1):
            for z in range(z1, z2 + 1):
                for x in range(x1, x2 + 1):
                    self.set(x, y, z, name, states)

    def add_block_entity(self, x, y, z, data):
        self.position_data[str(self.index(x, y, z))] = {
            "block_entity_data": data
        }

    def to_nbt(self):
        primary = []
        for block in self.blocks:
            if block == "minecraft:air":
                primary.append(0)
            else:
                _, key = block.split("\0", 1)
                primary.append(self.palette_lookup[key])

        palette = [
            compound({
                "name": name,
                "states": states,
                "version": BLOCK_VERSION,
            })
            for name, states in self.palette
        ]
        position_data = {
            index: compound(value)
            for index, value in self.position_data.items()
        }
        return compound({
            "format_version": 1,
            "size": list_tag(3, [self.width, self.height, self.depth]),
            "structure": {
                "block_indices": list_tag(9, [
                    list_tag(3, primary),
                    list_tag(3, [-1] * len(primary)),
                ]),
                "entities": list_tag(10, []),
                "palette": {
                    "default": {
                        "block_palette": list_tag(10, palette),
                        "block_position_data": position_data,
                    }
                },
            },
            "structure_world_origin": list_tag(3, [0, 0, 0]),
        })

    def write(self, path):
        raw = encode_nbt(self.to_nbt())
        # Confirm the required standard-library gzip codec can safely round-trip the payload.
        if gzip.decompress(gzip.compress(raw, mtime=0)) != raw:
            raise RuntimeError("NBT compression round-trip failed")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        return raw


def make_shrine():
    s = Structure(17, 10, 17)
    s.fill(1, 0, 1, 15, 0, 15, "minecraft:mossy_cobblestone")
    s.fill(0, 0, 0, 16, 0, 0, "minecraft:cobblestone")
    s.fill(0, 0, 16, 16, 0, 16, "minecraft:cobblestone")
    s.fill(0, 0, 1, 0, 0, 15, "minecraft:cobblestone")
    s.fill(16, 0, 1, 16, 0, 15, "minecraft:cobblestone")

    for x, z in ((3, 3), (13, 3), (3, 13), (13, 13)):
        s.fill(x - 1, 1, z - 1, x + 1, 1, z + 1, "minecraft:stone_bricks")
        s.set(x, 2, z, "minecraft:polished_blackstone_bricks")
        s.set(x, 3, z, "minecraft:soul_lantern")
        s.set(x, 1, z, "minecraft:crying_obsidian")

    s.fill(5, 1, 5, 11, 1, 11, "minecraft:cracked_stone_bricks")
    s.fill(6, 2, 6, 10, 2, 10, "minecraft:crying_obsidian")
    s.fill(7, 3, 7, 9, 3, 9, "minecraft:polished_blackstone")
    s.set(8, 4, 8, "minecraft:crying_obsidian")
    s.set(8, 5, 8, "minecraft:sculk_catalyst")

    for x in range(2, 15):
        s.set(x, 1, 8, "minecraft:redstone_wire")
    for z in range(2, 15):
        s.set(8, 1, z, "minecraft:redstone_wire")

    # A 2x2 marker cluster lets the proximity script find the shrine efficiently.
    for x in (7, 8):
        for z in (7, 8):
            s.set(x, 1, z, "minecraft:sculk_sensor")

    s.set(2, 1, 8, "minecraft:chest", {"facing_direction": 2})
    chest_items = list_tag(10, [
        compound({"Slot": tag(1, 0), "Name": "minecraft:gold_ingot", "Count": tag(1, 5), "Damage": tag(2, 0)}),
        compound({"Slot": tag(1, 1), "Name": "minecraft:amethyst_shard", "Count": tag(1, 4), "Damage": tag(2, 0)}),
        compound({"Slot": tag(1, 2), "Name": "minecraft:echo_shard", "Count": tag(1, 1), "Damage": tag(2, 0)}),
    ])
    s.add_block_entity(2, 1, 8, {
        "id": "Chest",
        "x": 2,
        "y": 1,
        "z": 8,
        "Items": chest_items,
    })

    s.set(14, 1, 8, "minecraft:mob_spawner")
    s.add_block_entity(14, 1, 8, {
        "id": "MobSpawner",
        "EntityIdentifier": "anomaly:crypt_stalker",
        "x": 14,
        "y": 1,
        "z": 8,
        "Delay": tag(2, 80),
        "MinSpawnDelay": tag(2, 200),
        "MaxSpawnDelay": tag(2, 600),
        "SpawnCount": tag(2, 1),
        "SpawnRange": tag(2, 4),
        "RequiredPlayerRange": tag(2, 12),
        "MaxNearbyEntities": tag(2, 4),
    })
    return s


def make_watchtower():
    s = Structure(9, 18, 9)
    s.fill(0, 0, 0, 8, 0, 8, "minecraft:polished_deepslate")
    for y in range(1, 15):
        for x, z in ((0, 0), (0, 8), (8, 0), (8, 8)):
            s.set(x, y, z, "minecraft:spruce_log", {"pillar_axis": "y"})
    for y in (4, 8, 12):
        s.fill(1, y, 1, 7, y, 7, "minecraft:spruce_planks")
        for x, z in ((1, 1), (1, 7), (7, 1), (7, 7)):
            s.set(x, y, z, "minecraft:deepslate_bricks")

    # Missing planks make the landings look damaged rather than pristine.
    for x, z in ((3, 1), (4, 1), (2, 3), (6, 5), (4, 7), (5, 7)):
        s.set(x, 8, z, "minecraft:air")
    s.fill(1, 14, 1, 7, 14, 7, "minecraft:spruce_planks")
    s.fill(2, 15, 2, 6, 15, 6, "minecraft:dark_oak_planks")
    s.set(4, 13, 4, "minecraft:mob_spawner")
    s.add_block_entity(4, 13, 4, {
        "id": "MobSpawner",
        "EntityIdentifier": "anomaly:fog_phantom",
        "x": 4,
        "y": 13,
        "z": 4,
        "Delay": tag(2, 100),
        "MinSpawnDelay": tag(2, 240),
        "MaxSpawnDelay": tag(2, 700),
        "SpawnCount": tag(2, 1),
        "SpawnRange": tag(2, 5),
        "RequiredPlayerRange": tag(2, 14),
        "MaxNearbyEntities": tag(2, 3),
    })
    for y in range(1, 12):
        s.set(4, y, 0, "minecraft:ladder", {"facing_direction": 2})
    for y in range(9, 12):
        for x in range(2, 7):
            if x not in (4,):
                s.set(x, y, 0, "minecraft:iron_bars")
        s.set(4, y, 0, "minecraft:air")
    s.set(4, 12, 4, "minecraft:target")
    # Four unique targets identify the tower for the Script API proximity scan.
    for x, z in ((3, 3), (3, 4), (4, 3), (4, 4)):
        s.set(x, 12, z, "minecraft:target")
    return s


def make_vault():
    s = Structure(31, 9, 31)
    s.fill(0, 0, 0, 30, 0, 30, "minecraft:yellow_terracotta")
    s.fill(0, 8, 0, 30, 8, 30, "minecraft:yellow_terracotta")
    s.fill(0, 1, 0, 30, 7, 0, "minecraft:yellow_terracotta")
    s.fill(0, 1, 30, 30, 7, 30, "minecraft:yellow_terracotta")
    s.fill(0, 1, 1, 0, 7, 29, "minecraft:yellow_terracotta")
    s.fill(30, 1, 1, 30, 7, 29, "minecraft:yellow_terracotta")

    for x in (5, 10, 15, 20, 25):
        for z in range(2, 29):
            if z not in (4, 12, 21, 27):
                s.fill(x, 1, z, x, 6, z, "minecraft:yellow_terracotta")
    for z in (7, 14, 22):
        for x in range(2, 29):
            if x not in (3, 11, 18, 27):
                s.fill(x, 1, z, x, 6, z, "minecraft:yellow_terracotta")

    for x in (3, 8, 13, 18, 23, 28):
        for z in (3, 8, 13, 18, 23, 28):
            if (x + z) % 3 != 0:
                s.set(x, 7, z, "minecraft:sea_lantern")

    # The lodestone quad is a hidden system marker and a visible liminal altar.
    for x in (14, 15):
        for z in (14, 15):
            s.set(x, 1, z, "minecraft:lodestone")
    s.set(15, 2, 15, "minecraft:sculk_sensor")
    s.set(15, 1, 1, "minecraft:oak_door", {
        "direction": 0,
        "door_hinge_bit": False,
        "open_bit": False,
        "upper_block_bit": False,
    })
    s.set(15, 2, 1, "minecraft:oak_door", {
        "direction": 0,
        "door_hinge_bit": False,
        "open_bit": False,
        "upper_block_bit": True,
    })
    return s


def write_png(path, entity_key, seed):
    width, height = 64, 128
    palettes = {
        "fog_phantom": (7, 8, 11),
        "boiled_watcher": (104, 78, 66),
        "corrupted_replica": (39, 67, 111),
        "crypt_stalker": (34, 27, 29),
        "threshold_entity": (128, 113, 62),
    }
    base = palettes[entity_key]
    randomizer = random.Random(seed)
    rows = []
    for y in range(height):
        row = bytearray()
        for x in range(width):
            grain = randomizer.randrange(-8, 9)
            stripe = 10 if entity_key == "fog_phantom" and x % 9 == 0 else 0
            blood = entity_key == "crypt_stalker" and ((x * 7 + y * 11) % 97 < 3)
            if entity_key == "corrupted_replica":
                if 8 <= y <= 35:
                    color = (104 + grain, 72 + grain, 58 + grain)
                elif 36 <= y <= 75:
                    color = (37 + grain, 72 + grain, 135 + grain)
                elif 76 <= y <= 110:
                    color = (42 + grain, 36 + grain, 78 + grain)
                else:
                    color = tuple(c + grain for c in base)
            elif entity_key == "boiled_watcher" and 30 <= y <= 48:
                color = (base[0] + grain, base[1] + grain, base[2] + grain)
            else:
                color = tuple(c + grain + stripe for c in base)
            if blood:
                color = (132 + grain, 10, 16)
            if entity_key == "threshold_entity" and (x + y * 3) % 61 < 3:
                color = (49, 41, 28)
            row.extend((*(max(0, min(255, c)) for c in color), 255))
        rows.append(row)

    eye = (248, 248, 235, 255)
    if entity_key in ("crypt_stalker", "corrupted_replica"):
        eye = (255, 24, 28, 255)
    for left, top in ((32, 0), (36, 0)):
        for y in range(top, top + 3):
            for x in range(left, left + 4):
                offset = x * 4
                rows[y][offset:offset + 4] = bytes(eye)

    raw = b"".join(b"\0" + bytes(row) for row in rows)

    def png_chunk(chunk_type, data):
        body = chunk_type + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)

    png = b"\x89PNG\r\n\x1a\n"
    png += png_chunk(b"IHDR", struct.pack(">2I5B", width, height, 8, 6, 0, 0, 0))
    png += png_chunk(b"IDAT", zlib.compress(raw, 9))
    png += png_chunk(b"IEND", b"")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(png)


def write_wav(path, sound_kind, seed, duration):
    sample_rate = 22050
    frame_count = int(sample_rate * duration)
    randomizer = random.Random(seed)
    frames = bytearray()
    phase = 0.0
    for i in range(frame_count):
        t = i / sample_rate
        noise = randomizer.uniform(-1.0, 1.0)
        if sound_kind == "drone":
            frequency = 43 + 4 * math.sin(t * 0.7)
            phase += 2 * math.pi * frequency / sample_rate
            signal = 0.52 * math.sin(phase) + 0.2 * math.sin(phase * 1.49) + 0.12 * noise
            signal *= 0.55 + 0.45 * math.sin(math.pi * t / duration) ** 2
        elif sound_kind == "static":
            envelope = min(1.0, t * 20) * max(0.0, min(1.0, (duration - t) * 12))
            signal = noise * envelope * (0.25 + 0.75 * abs(math.sin(t * 38)))
        elif sound_kind == "shriek":
            sweep = 210 + 1250 * (t / duration) ** 1.4
            phase += 2 * math.pi * sweep / sample_rate
            envelope = min(1.0, t * 18) * max(0.0, min(1.0, (duration - t) * 5))
            signal = (0.62 * math.sin(phase) + 0.18 * math.sin(phase * 2.03) + 0.18 * noise) * envelope
        else:
            formant = math.sin(2 * math.pi * (390 + 40 * math.sin(t * 3)) * t)
            flutter = 0.25 + 0.75 * abs(math.sin(t * 19) * math.sin(t * 7))
            envelope = min(1.0, t * 4) * max(0.0, min(1.0, (duration - t) * 3))
            signal = noise * formant * flutter * envelope * 0.6
        sample = max(-1.0, min(1.0, signal * 0.65))
        frames.extend(struct.pack("<h", int(sample * 32767)))

    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(sample_rate)
        stream.writeframes(bytes(frames))


ENTITY_DATA = {
    "fog_phantom": {
        "name": "The Fog Phantom",
        "family": "fog_phantom",
        "health": 40,
        "damage": 10,
        "speed": 0.28,
        "chase_speed": 0.72,
        "height": 3.4,
        "width": 0.72,
        "movement": "stalk",
    },
    "boiled_watcher": {
        "name": "The Boiled Watcher",
        "family": "boiled_watcher",
        "health": 60,
        "damage": 12,
        "speed": 0.0,
        "chase_speed": 0.0,
        "height": 3.0,
        "width": 0.68,
        "movement": "watcher",
    },
    "corrupted_replica": {
        "name": "The Corrupted Replica",
        "family": "corrupted_replica",
        "health": 36,
        "damage": 9,
        "speed": 0.0,
        "chase_speed": 0.62,
        "height": 1.95,
        "width": 0.62,
        "movement": "replica",
    },
    "crypt_stalker": {
        "name": "The Crypt Stalker",
        "family": "crypt_stalker",
        "health": 48,
        "damage": 11,
        "speed": 0.30,
        "chase_speed": 0.68,
        "height": 2.25,
        "width": 0.62,
        "movement": "climber",
    },
    "threshold_entity": {
        "name": "The Threshold Entity",
        "family": "threshold_entity",
        "health": 50,
        "damage": 10,
        "speed": 0.32,
        "chase_speed": 0.82,
        "height": 2.8,
        "width": 0.66,
        "movement": "threshold",
    },
}


def target_behavior(radius, priority=1):
    return {
        "priority": priority,
        "must_see": False,
        "reselect_targets": True,
        "within_radius": radius,
        "entity_types": [{
            "filters": {
                "test": "is_family",
                "subject": "other",
                "value": "player",
            },
            "max_dist": radius,
        }],
    }


def behavior_definition(key, data):
    if data["movement"] == "replica":
        default_group = "anomaly:still"
    elif data["movement"] == "watcher":
        default_group = "anomaly:frozen"
    else:
        default_group = "anomaly:stalking"

    components = {
        "minecraft:type_family": {"family": ["anomaly", "monster", "mob", data["family"]]},
        "minecraft:health": {"value": data["health"], "max": data["health"]},
        "minecraft:attack": {"damage": data["damage"]},
        "minecraft:movement": {"value": data["speed"]},
        "minecraft:movement.basic": {},
        "minecraft:navigation.walk": {
            "can_pass_doors": True,
            "can_break_doors": True,
            "can_walk": True,
            "avoid_water": True,
        },
        "minecraft:physics": {},
        "minecraft:pushable": {"is_pushable": False, "is_pushable_by_piston": True},
        "minecraft:collision_box": {"width": data["width"], "height": data["height"]},
        "minecraft:follow_range": {"value": 48},
        "minecraft:break_blocks": {
            "breakable_blocks": [
                "minecraft:torch",
                "minecraft:wall_torch",
                "minecraft:glass",
                "minecraft:glass_pane",
                "minecraft:stained_glass",
                "minecraft:stained_glass_pane",
            ]
        },
        "minecraft:despawn": {"despawn_from_distance": {}},
        "minecraft:behavior.random_stroll": {"priority": 7, "speed_multiplier": 0.35},
        "minecraft:behavior.random_look_around": {"priority": 8},
    }
    if data["movement"] == "climber":
        components["minecraft:can_climb"] = {}
    if data["movement"] not in ("watcher", "replica"):
        components["minecraft:behavior.look_at_player"] = {
            "priority": 6,
            "look_distance": 32,
            "probability": 1.0,
        }

    groups = {
        "anomaly:stalking": {
            "minecraft:movement": {"value": data["speed"]},
            "minecraft:behavior.nearest_attackable_target": target_behavior(40, 2),
            "minecraft:behavior.move_towards_target": {
                "priority": 4,
                "speed_multiplier": 0.45,
                "within_radius": 12,
            },
        },
        "anomaly:frozen": {
            "minecraft:movement": {"value": 0.0},
        },
        "anomaly:still": {
            "minecraft:movement": {"value": 0.0},
        },
        "anomaly:chasing": {
            "minecraft:movement": {"value": data["chase_speed"]},
            "minecraft:behavior.nearest_attackable_target": target_behavior(48, 1),
            "minecraft:behavior.melee_attack": {
                "priority": 2,
                "speed_multiplier": 1.2,
                "track_target": True,
                "reach_multiplier": 1.4,
                "cooldown_time": 0.6,
            },
            "minecraft:behavior.break_door": {"priority": 3},
        },
    }

    events = {
        "minecraft:entity_spawned": {
            "add": {"component_groups": [default_group]},
        },
        "anomaly:stalk": {
            "remove": {"component_groups": ["anomaly:frozen", "anomaly:chasing", "anomaly:still"]},
            "add": {"component_groups": ["anomaly:stalking"]},
        },
        "anomaly:freeze": {
            "remove": {"component_groups": ["anomaly:stalking", "anomaly:chasing", "anomaly:still"]},
            "add": {"component_groups": ["anomaly:frozen"]},
        },
        "anomaly:chase": {
            "remove": {"component_groups": ["anomaly:stalking", "anomaly:frozen", "anomaly:still"]},
            "add": {"component_groups": ["anomaly:chasing"]},
        },
        "anomaly:reveal": {
            "remove": {"component_groups": ["anomaly:still", "anomaly:frozen", "anomaly:stalking"]},
            "add": {"component_groups": ["anomaly:chasing"]},
        },
    }
    if data["movement"] == "watcher":
        groups["anomaly:stalking"]["minecraft:movement"]["value"] = 0.0
        groups["anomaly:stalking"].pop("minecraft:behavior.move_towards_target", None)
        groups["anomaly:frozen"]["minecraft:movement"]["value"] = 0.0

    return {
        "format_version": "1.21.50",
        "minecraft:entity": {
            "description": {
                "identifier": f"anomaly:{key}",
                "is_spawnable": True,
                "is_summonable": True,
                "is_experimental": False,
                "spawn_egg": {
                    "base_color": "#090909",
                    "overlay_color": "#8a0303",
                },
                "properties": {
                    "anomaly:mode": {
                        "type": "int",
                        "client_sync": True,
                        "default": 0,
                        "range": [0, 3],
                    }
                },
            },
            "component_groups": groups,
            "components": components,
            "events": events,
        },
    }


def geometry_definition(key, data):
    tall = data["height"] > 2.6
    crawler = key == "crypt_stalker"
    torso_height = 18 if tall else 14
    leg_height = 20 if not crawler else 13
    head_size = [8, 10, 8] if key != "boiled_watcher" else [10, 12, 8]
    arm_length = 25 if tall else 19
    if crawler:
        arm_length = 22
    bones = [
        {"name": "root", "pivot": [0, 0, 0]},
        {
            "name": "body",
            "parent": "root",
            "pivot": [0, 24, 0],
            "cubes": [{"origin": [-5, 8, -3], "size": [10, torso_height, 6], "uv": [0, 0]}],
        },
        {
            "name": "head",
            "parent": "body",
            "pivot": [0, 28, 0],
            "cubes": [{"origin": [-head_size[0] / 2, 27, -4], "size": head_size, "uv": [0, 30]}],
        },
        {
            "name": "eyes",
            "parent": "head",
            "pivot": [0, 32, -4.01],
            "cubes": [
                {"origin": [-2.5, 31, -4.1], "size": [2, 1, 0.2], "uv": [32, 0]},
                {"origin": [0.5, 31, -4.1], "size": [2, 1, 0.2], "uv": [36, 0]},
            ],
        },
        {
            "name": "arm_left",
            "parent": "body",
            "pivot": [6, 27, 0],
            "cubes": [{"origin": [5, 27 - arm_length, -2], "size": [3, arm_length, 4], "uv": [28, 0]}],
        },
        {
            "name": "arm_right",
            "parent": "body",
            "pivot": [-6, 27, 0],
            "cubes": [{"origin": [-8, 27 - arm_length, -2], "size": [3, arm_length, 4], "uv": [42, 0]}],
        },
        {
            "name": "leg_left",
            "parent": "root",
            "pivot": [2.5, 9, 0],
            "cubes": [{"origin": [0.5, 9 - leg_height, -2], "size": [4, leg_height, 4], "uv": [0, 48]}],
        },
        {
            "name": "leg_right",
            "parent": "root",
            "pivot": [-2.5, 9, 0],
            "cubes": [{"origin": [-4.5, 9 - leg_height, -2], "size": [4, leg_height, 4], "uv": [16, 48]}],
        },
    ]
    return {
        "format_version": "1.12.0",
        "minecraft:geometry": [{
            "description": {
                "identifier": f"geometry.anomaly.{key}",
                "texture_width": 64,
                "texture_height": 128,
                "visible_bounds_width": 3,
                "visible_bounds_height": max(3.2, data["height"] + 0.8),
                "visible_bounds_offset": [0, 1.5, 0],
            },
            "bones": bones,
        }],
    }


def animation_definition(key):
    return {
        "format_version": "1.8.0",
        "animations": {
            f"animation.anomaly.{key}.twitch": {
                "loop": True,
                "animation_length": 1.2,
                "bones": {
                    "head": {
                        "rotation": {
                            "0.0": [0, 0, 0],
                            "0.18": [-5, 2, -4],
                            "0.27": [7, -2, 6],
                            "0.52": [-2, 0, -2],
                            "0.9": [1, 1, 3],
                            "1.2": [0, 0, 0],
                        }
                    },
                    "arm_left": {"rotation": ["math.sin(query.anim_time * 7) * 3", 0, -3]},
                    "arm_right": {"rotation": ["-math.sin(query.anim_time * 7) * 3", 0, 3]},
                },
            },
            f"animation.anomaly.{key}.crawl": {
                "loop": True,
                "animation_length": 0.6,
                "bones": {
                    "body": {
                        "rotation": [28 if key != "crypt_stalker" else 52, 0, 0],
                        "position": [0, "math.sin(query.anim_time * 24) * 1.4", 0],
                    },
                    "head": {
                        "rotation": ["-12 + math.sin(query.anim_time * 24) * 5", 0, "math.sin(query.anim_time * 24) * 4"]
                    },
                    "arm_left": {"rotation": ["math.sin(query.anim_time * 24) * 48", 0, -12]},
                    "arm_right": {"rotation": ["-math.sin(query.anim_time * 24) * 48", 0, 12]},
                    "leg_left": {"rotation": ["-math.sin(query.anim_time * 24) * 52", 0, 0]},
                    "leg_right": {"rotation": ["math.sin(query.anim_time * 24) * 52", 0, 0]},
                },
            },
            f"animation.anomaly.{key}.lunge": {
                "loop": True,
                "animation_length": 0.45,
                "bones": {
                    "body": {"position": [0, "math.sin(query.anim_time * 14) * 1.8", -3]},
                    "head": {"rotation": [-20, 0, 0]},
                    "arm_left": {"rotation": [-68, 0, -18]},
                    "arm_right": {"rotation": [-68, 0, 18]},
                },
            },
            f"animation.anomaly.{key}.frozen": {
                "loop": True,
                "bones": {
                    "head": {"rotation": [0, 0, 0]},
                    "body": {"rotation": [0, 0, 0]},
                    "arm_left": {"rotation": [0, 0, 0]},
                    "arm_right": {"rotation": [0, 0, 0]},
                    "leg_left": {"rotation": [0, 0, 0]},
                    "leg_right": {"rotation": [0, 0, 0]},
                },
            },
        },
    }


def client_entity_definition(key):
    return {
        "format_version": "1.10.0",
        "minecraft:client_entity": {
            "description": {
                "identifier": f"anomaly:{key}",
                "materials": {
                    "default": "entity_alphatest",
                    "eyes": "entity_emissive_alpha",
                },
                "textures": {"default": f"textures/entity/{key}"},
                "geometry": {"default": f"geometry.anomaly.{key}"},
                "animations": {
                    "twitch": f"animation.anomaly.{key}.twitch",
                    "crawl": f"animation.anomaly.{key}.crawl",
                    "lunge": f"animation.anomaly.{key}.lunge",
                    "frozen": f"animation.anomaly.{key}.frozen",
                    "behavior": "controller.animation.anomaly.behavior",
                },
                "scripts": {
                    "pre_animation": ["variable.mode = query.property('anomaly:mode');"],
                    "animate": ["behavior"],
                },
                "render_controllers": [
                    "controller.render.anomaly",
                    "controller.render.anomaly_eyes",
                ],
            },
        },
    }


def render_controllers():
    return {
        "format_version": "1.8.0",
        "render_controllers": {
            "controller.render.anomaly": {
                "geometry": "Geometry.default",
                "materials": [{"*": "Material.default"}],
                "textures": ["Texture.default"],
                "part_visibility": [{"eyes": False}],
            },
            "controller.render.anomaly_eyes": {
                "geometry": "Geometry.default",
                "materials": [{"*": "Material.eyes"}],
                "textures": ["Texture.default"],
                "ignore_lighting": True,
                "part_visibility": [{"*": False}, {"eyes": True}],
            },
        },
    }


def animation_controller():
    return {
        "format_version": "1.10.0",
        "animation_controllers": {
            "controller.animation.anomaly.behavior": {
                "initial_state": "stalking",
                "states": {
                    "stalking": {
                        "animations": ["twitch"],
                        "transitions": {
                            "frozen": "query.property('anomaly:mode') == 1",
                            "lunging": "query.property('anomaly:mode') == 2",
                            "scuttling": "query.is_moving",
                        },
                    },
                    "scuttling": {
                        "animations": ["crawl"],
                        "transitions": {
                            "frozen": "query.property('anomaly:mode') == 1",
                            "lunging": "query.property('anomaly:mode') == 2",
                            "stalking": "!query.is_moving",
                        },
                    },
                    "frozen": {
                        "animations": ["frozen"],
                        "transitions": {
                            "lunging": "query.property('anomaly:mode') == 2",
                            "stalking": "query.property('anomaly:mode') == 0",
                        },
                    },
                    "lunging": {
                        "animations": ["lunge", "twitch"],
                        "transitions": {
                            "frozen": "query.property('anomaly:mode') == 1",
                            "stalking": "query.property('anomaly:mode') == 0 && !query.is_moving",
                            "scuttling": "query.property('anomaly:mode') == 0 && query.is_moving",
                        },
                    },
                },
            },
        },
    }


def spawn_rule(key, surface=False, max_y=35):
    if surface:
        conditions = {
            "minecraft:spawns_on_surface": {},
            "minecraft:brightness_filter": {"min": 0, "max": 7, "adjust_for_weather": True},
            "minecraft:weight": {"default": 2},
            "minecraft:herd": {"min_size": 1, "max_size": 1},
            "minecraft:biome_filter": [
                {"test": "has_biome_tag", "operator": "==", "value": "overworld"}
            ],
        }
    else:
        conditions = {
            "minecraft:spawns_underground": {},
            "minecraft:height_filter": {"min": -64, "max": max_y},
            "minecraft:brightness_filter": {"min": 0, "max": 7, "adjust_for_weather": True},
            "minecraft:weight": {"default": 3},
            "minecraft:herd": {"min_size": 1, "max_size": 1},
            "minecraft:biome_filter": [
                {"test": "has_biome_tag", "operator": "==", "value": "overworld"}
            ],
        }
    return {
        "format_version": "1.8.0",
        "minecraft:spawn_rules": {
            "description": {
                "identifier": f"anomaly:{key}",
                "population_control": "monster",
            },
            "conditions": [conditions],
        },
    }


SCRIPT_SOURCE = r'''import { system, world, WeatherType } from "@minecraft/server";

const TYPES = {
  fog: "anomaly:fog_phantom",
  boiled: "anomaly:boiled_watcher",
  replica: "anomaly:corrupted_replica",
  crypt: "anomaly:crypt_stalker",
  threshold: "anomaly:threshold_entity"
};
const MARKERS = new Map([
  ["minecraft:sculk_sensor", "shrine"],
  ["minecraft:target", "watchtower"],
  ["minecraft:lodestone", "vault"]
]);
const stateByEntity = new Map();
const structureScanTick = new Map();
const scareCooldown = new Map();
let wetWeather = false;

const pick = (items) => items[Math.floor(Math.random() * items.length)];
const distanceSquared = (a, b) => {
  const dx = a.x - b.x;
  const dy = a.y - b.y;
  const dz = a.z - b.z;
  return dx * dx + dy * dy + dz * dz;
};

function play(dimension, sound, location, volume = 0.7, pitch = 1) {
  try {
    dimension.playSound(sound, location, { volume, pitch });
  } catch (error) {
    console.warn(`[Anomaly Collection] Sound ${sound} failed: ${error}`);
  }
}

function stateFor(entity) {
  let state = stateByEntity.get(entity.id);
  if (!state) {
    state = { observed: false, lastTeleport: 0, lastBreak: 0, lastMode: 0 };
    stateByEntity.set(entity.id, state);
  }
  return state;
}

function setMode(entity, state, mode) {
  if (state.lastMode === mode) return;
  entity.setProperty("anomaly:mode", mode);
  state.lastMode = mode;
}

function safeTrigger(entity, eventName) {
  try {
    entity.triggerEvent(eventName);
  } catch (error) {
    console.warn(`[Anomaly Collection] Could not trigger ${eventName}: ${error}`);
  }
}

function randomPositionNear(player, minDistance = 5, maxDistance = 11) {
  const angle = Math.random() * Math.PI * 2;
  const distance = minDistance + Math.random() * (maxDistance - minDistance);
  return {
    x: player.location.x + Math.cos(angle) * distance,
    y: player.location.y,
    z: player.location.z + Math.sin(angle) * distance
  };
}

function hasEntityNear(player, type, range) {
  return player.dimension.getEntities({
    type,
    location: player.location,
    maxDistance: range
  }).length > 0;
}

function spawnNear(player, type, distance = 7) {
  const pos = randomPositionNear(player, distance, distance + 4);
  const entity = player.dimension.spawnEntity(type, pos);
  if (type === TYPES.replica) entity.nameTag = "Steve";
  return entity;
}

function spawnThresholdInVault(player, marker) {
  const { x, y, z } = marker.location;
  return player.dimension.spawnEntity(TYPES.threshold, {
    x: x + Math.random() * 12 - 6,
    y,
    z: z + Math.random() * 12 - 6
  });
}

function nearestStructureMarker(player, radius = 25) {
  const currentTick = system.currentTick;
  const lastScan = structureScanTick.get(player.id) ?? -1000;
  if (currentTick - lastScan < 40) return null;
  structureScanTick.set(player.id, currentTick);

  const origin = {
    x: Math.floor(player.location.x),
    y: Math.floor(player.location.y),
    z: Math.floor(player.location.z)
  };
  let closest = null;
  try {
    for (const dy of [-16, -8, 0, 8, 16]) {
      for (let dx = -radius; dx <= radius; dx += 2) {
        for (let dz = -radius; dz <= radius; dz += 2) {
          const location = { x: origin.x + dx, y: origin.y + dy, z: origin.z + dz };
          const block = player.dimension.getBlock(location);
          if (!block) continue;
          const structure = MARKERS.get(block.typeId);
          if (!structure) continue;
          const distance = distanceSquared(player.location, {
            x: location.x + 0.5,
            y: location.y + 0.5,
            z: location.z + 0.5
          });
          if (distance <= radius * radius && (!closest || distance < closest.distance)) {
            closest = { structure, location, distance };
          }
        }
      }
    }
  } catch (error) {
    console.warn(`[Anomaly Collection] Structure proximity scan failed: ${error}`);
  }
  return closest;
}

function toggleNearbyDoor(player) {
  for (let attempt = 0; attempt < 18; attempt += 1) {
    const location = {
      x: Math.floor(player.location.x + (Math.random() * 10 - 5)),
      y: Math.floor(player.location.y + (Math.random() * 4 - 2)),
      z: Math.floor(player.location.z + (Math.random() * 10 - 5))
    };
    const block = player.dimension.getBlock(location);
    if (!block || !block.typeId.endsWith("_door")) continue;
    const open = block.permutation.getState("open_bit");
    if (typeof open !== "boolean") continue;
    block.setPermutation(block.permutation.withState("open_bit", !open));
    const upper = player.dimension.getBlock({ x: location.x, y: location.y + 1, z: location.z });
    if (upper && upper.typeId === block.typeId) {
      upper.setPermutation(upper.permutation.withState("open_bit", !open));
    }
    return;
  }
}

function extinguishTorch(player) {
  for (let attempt = 0; attempt < 18; attempt += 1) {
    const location = {
      x: Math.floor(player.location.x + (Math.random() * 12 - 6)),
      y: Math.floor(player.location.y + (Math.random() * 4 - 2)),
      z: Math.floor(player.location.z + (Math.random() * 12 - 6))
    };
    const block = player.dimension.getBlock(location);
    if (block && block.typeId.endsWith("torch")) {
      block.setType("minecraft:air");
      return;
    }
  }
}

function fakeFootsteps(player) {
  const look = player.getViewDirection();
  const behind = {
    x: player.location.x - look.x * 2.2,
    y: player.location.y,
    z: player.location.z - look.z * 2.2
  };
  play(player.dimension, "anomaly.whisper", behind, 0.38, 0.82 + Math.random() * 0.3);
}

function scarePlayer(player, source) {
  const last = scareCooldown.get(player.id) ?? -1000;
  if (system.currentTick - last < 120) return;
  scareCooldown.set(player.id, system.currentTick);
  try {
    player.runCommand("camerashake add @s 1.0 0.8 rotational");
  } catch (error) {
    console.warn(`[Anomaly Collection] Camera shake failed: ${error}`);
  }
  player.addEffect("blindness", 60, { amplifier: 0, showParticles: false });
  play(player.dimension, "anomaly.shriek", player.location, 1, 0.85);
  if (source && source.isValid) source.remove();
}

function handleBoiledWatcher(player, watchers, viewHits) {
  const seen = new Set(
    viewHits
      .filter((hit) => hit.entity.typeId === TYPES.boiled)
      .map((hit) => hit.entity.id)
  );
  for (const entity of watchers) {
    const state = stateFor(entity);
    if (seen.has(entity.id)) {
      if (!state.observed) {
        state.observed = true;
        state.lastTeleport = system.currentTick;
        setMode(entity, state, 1);
        safeTrigger(entity, "anomaly:freeze");
      }
      continue;
    }

    if (state.observed && system.currentTick - state.lastTeleport >= 10) {
      const directionX = entity.location.x - player.location.x;
      const directionZ = entity.location.z - player.location.z;
      const length = Math.sqrt(directionX * directionX + directionZ * directionZ) || 1;
      const gap = 3.5 + Math.random() * 2.5;
      entity.teleport({
        x: player.location.x + (directionX / length) * gap,
        y: player.location.y,
        z: player.location.z + (directionZ / length) * gap
      });
      state.observed = false;
      state.lastTeleport = system.currentTick;
      setMode(entity, state, 0);
      safeTrigger(entity, "anomaly:stalk");
      play(player.dimension, "anomaly.static", entity.location, 0.9, 0.8 + Math.random() * 0.4);
    }
  }
}

function spawnRainPhantom(player) {
  if (!wetWeather || Math.random() > 0.025 || hasEntityNear(player, TYPES.fog, 48)) return;
  spawnNear(player, TYPES.fog, 15);
  play(player.dimension, "anomaly.drone", player.location, 0.45, 0.9);
}

function nearbyHorror(player, marker) {
  if (!marker) return;
  const entityTypes = player.dimension.getEntities({
    location: player.location,
    maxDistance: 24
  });
  const replicas = entityTypes.some((entity) => entity.typeId === TYPES.replica);
  const crypts = entityTypes.some((entity) => entity.typeId === TYPES.crypt);
  const thresholds = entityTypes.some((entity) => entity.typeId === TYPES.threshold);

  if (marker.structure !== "vault" && !replicas && Math.random() < 0.025) {
    spawnNear(player, TYPES.replica, 8);
    world.sendMessage("§8[UNKNOWN SIGNAL] §7player data mismatch...");
  }
  if (marker.structure === "shrine" && !crypts && Math.random() < 0.08) {
    spawnNear(player, TYPES.crypt, 5);
  }
  if (marker.structure === "vault" && !thresholds) {
    spawnThresholdInVault(player, marker);
  }

  if (Math.random() < 0.12) {
    const messages = [
      "§4THE RUINS ARE LISTENING",
      "§8THE MAP HAS CHANGED",
      "§4DO NOT FOLLOW THE LIGHT",
      "§8YOUR FOOTSTEPS ARE NOT ALONE"
    ];
    player.onScreenDisplay.setActionBar(pick(messages));
  }
  if (Math.random() < 0.08) toggleNearbyDoor(player);
  if (Math.random() < 0.06) extinguishTorch(player);
  if (Math.random() < 0.06) fakeFootsteps(player);
  if (Math.random() < 0.025) {
    player.addEffect("darkness", 30, { amplifier: 0, showParticles: false });
    play(player.dimension, "anomaly.drone", player.location, 0.5, 0.8 + Math.random() * 0.3);
  }
}

function forceEncounter(player, request) {
  const key = request.trim().toLowerCase();
  const marker = nearestStructureMarker(player);
  const allowed = Object.keys(TYPES);
  if (key === "all") {
    for (const type of [TYPES.fog, TYPES.boiled, TYPES.replica, TYPES.crypt]) {
      spawnNear(player, type, 8);
    }
    if (marker && marker.structure === "vault") spawnThresholdInVault(player, marker);
    player.sendMessage("§4[ANOMALY] Encounter sequence forced.");
    return;
  }

  const id = TYPES[key];
  if (!id || !allowed.includes(key)) {
    player.sendMessage("§cUse: /scriptevent horror:trigger_event <fog|boiled|replica|crypt|threshold|all>");
    return;
  }
  if (key === "threshold" && (!marker || marker.structure !== "vault")) {
    player.sendMessage("§cThreshold Entity requires a nearby liminal vault. Place one with /structure load anomaly:liminal_backroom_vault ~ -20 ~");
    return;
  }
  if (key === "threshold") spawnThresholdInVault(player, marker);
  else spawnNear(player, id, 7);
  player.sendMessage(`§4[ANOMALY] ${key} encounter forced.`);
}

world.afterEvents.weatherChange.subscribe((event) => {
  wetWeather = event.newWeather === WeatherType.Rain || event.newWeather === WeatherType.Thunder;
});

world.afterEvents.scriptEventReceive.subscribe((event) => {
  if (event.id !== "horror:trigger_event") return;
  const player = event.sourceEntity && event.sourceEntity.typeId === "minecraft:player"
    ? event.sourceEntity
    : world.getPlayers()[0];
  if (player) forceEncounter(player, event.message || "all");
});

world.afterEvents.entityHurt.subscribe((event) => {
  const player = event.hurtEntity;
  const attacker = event.damageSource.damagingEntity;
  if (
    player.typeId === "minecraft:player"
    && attacker
    && attacker.typeId === TYPES.crypt
  ) {
    scarePlayer(player, null);
  }
});

system.runInterval(() => {
  for (const player of world.getPlayers()) {
    const nearby = player.dimension.getEntities({
      location: player.location,
      maxDistance: 48
    });
    const watchers = nearby.filter((entity) => entity.typeId === TYPES.boiled);
    const viewHits = player.getEntitiesFromViewDirection({ maxDistance: 64 });
    handleBoiledWatcher(player, watchers, viewHits);
    spawnRainPhantom(player);
    nearbyHorror(player, nearestStructureMarker(player));

    for (const entity of nearby) {
      if (
        entity.typeId === TYPES.fog
        || entity.typeId === TYPES.crypt
        || entity.typeId === TYPES.threshold
      ) {
        const state = stateFor(entity);
        const distance = distanceSquared(entity.location, player.location);
        if (distance < 64 && state.lastMode !== 2) {
          setMode(entity, state, 2);
          safeTrigger(entity, "anomaly:chase");
        } else if (distance > 100 && state.lastMode === 2) {
          setMode(entity, state, 0);
          safeTrigger(entity, "anomaly:stalk");
        }
      }
      if (entity.typeId !== TYPES.replica) continue;
      const state = stateFor(entity);
      if (state.lastMode < 2 && distanceSquared(entity.location, player.location) < 16) {
        state.lastMode = 2;
        entity.setProperty("anomaly:mode", 2);
        entity.nameTag = "";
        safeTrigger(entity, "anomaly:reveal");
        player.onScreenDisplay.setActionBar("§4THE COPY IS NOT YOUR FRIEND");
        play(player.dimension, "anomaly.static", entity.location, 0.9, 0.7);
      }
    }
  }
}, 40);
'''


def write_packs():
    BP.mkdir(parents=True, exist_ok=True)
    RP.mkdir(parents=True, exist_ok=True)
    bp_header = str(uuid.uuid5(uuid.NAMESPACE_DNS, "anomaly-ruins-collection-bp"))
    rp_header = str(uuid.uuid5(uuid.NAMESPACE_DNS, "anomaly-ruins-collection-rp"))
    bp_data_module = str(uuid.uuid5(uuid.NAMESPACE_DNS, "anomaly-ruins-collection-bp-data"))
    bp_script_module = str(uuid.uuid5(uuid.NAMESPACE_DNS, "anomaly-ruins-collection-bp-script"))
    rp_module = str(uuid.uuid5(uuid.NAMESPACE_DNS, "anomaly-ruins-collection-rp-resources"))

    write_json(BP / "manifest.json", {
        "format_version": 2,
        "header": {
            "name": "The Anomaly & Ruins Collection BP",
            "description": "Five hostile anomalies, three haunted structures, and the encounter engine.",
            "uuid": bp_header,
            "version": [1, 0, 0],
            "min_engine_version": [1, 21, 50],
        },
        "modules": [
            {"type": "data", "uuid": bp_data_module, "version": [1, 0, 0]},
            {
                "type": "script",
                "language": "javascript",
                "uuid": bp_script_module,
                "version": [1, 0, 0],
                "entry": "scripts/main.js",
            },
        ],
        "dependencies": [
            {"uuid": rp_header, "version": [1, 0, 0]},
            {"module_name": "@minecraft/server", "version": "1.16.0"},
        ],
    })
    write_json(RP / "manifest.json", {
        "format_version": 2,
        "header": {
            "name": "The Anomaly & Ruins Collection RP",
            "description": "Analog-horror entity skins, models, animations, and procedural sound.",
            "uuid": rp_header,
            "version": [1, 0, 0],
            "min_engine_version": [1, 21, 50],
        },
        "modules": [{"type": "resources", "uuid": rp_module, "version": [1, 0, 0]}],
    })

    for key, data in ENTITY_DATA.items():
        write_json(BP / "entities" / f"{key}.json", behavior_definition(key, data))
        write_json(RP / "entity" / f"{key}.entity.json", client_entity_definition(key))
        write_json(RP / "models" / "entity" / f"{key}.geo.json", geometry_definition(key, data))
        write_json(RP / "animations" / f"{key}.animation.json", animation_definition(key))
        write_png(RP / "textures" / "entity" / f"{key}.png", key, list(ENTITY_DATA).index(key) + 17)

    write_json(RP / "render_controllers" / "anomaly.render_controllers.json", render_controllers())
    write_json(RP / "animation_controllers" / "anomaly.animation_controllers.json", animation_controller())
    (BP / "scripts" / "main.js").parent.mkdir(parents=True, exist_ok=True)
    (BP / "scripts" / "main.js").write_text(SCRIPT_SOURCE, encoding="utf-8")

    write_json(BP / "spawn_rules" / "boiled_watcher.json", spawn_rule("boiled_watcher", max_y=96))
    write_json(BP / "spawn_rules" / "crypt_stalker.json", spawn_rule("crypt_stalker", max_y=34))

    structure_builders = {
        "cursed_shrine": make_shrine,
        "abandoned_watchtower": make_watchtower,
        "liminal_backroom_vault": make_vault,
    }
    for name, builder in structure_builders.items():
        builder().write(BP / "structures" / f"{name}.mcstructure")

    features = {
        "cursed_shrine": {
            "ground_level": 0,
            "constraints": {"grounded": {}},
            "pass": "surface_pass",
            "chance": {"numerator": 12, "denominator": 100},
            "height": "query.heightmap(variable.worldx, variable.worldz)",
        },
        "abandoned_watchtower": {
            "ground_level": 0,
            "constraints": {"grounded": {}, "leveled": {"max_steepness": 4}},
            "pass": "surface_pass",
            "chance": {"numerator": 8, "denominator": 100},
            "height": "query.heightmap(variable.worldx, variable.worldz)",
        },
        "liminal_backroom_vault": {
            "ground_level": 0,
            "constraints": {
                "block_intersection": {
                    "block_allowlist": [
                        "minecraft:air",
                        "minecraft:stone",
                        "minecraft:deepslate",
                        "minecraft:tuff",
                        "minecraft:gravel",
                        "minecraft:dirt",
                        "minecraft:dripstone_block",
                        "minecraft:granite",
                        "minecraft:diorite",
                        "minecraft:andesite",
                        "minecraft:calcite",
                    ]
                }
            },
            "pass": "underground_pass",
            "chance": {"numerator": 1, "denominator": 10},
            "height": -20,
        },
    }
    for name, config in features.items():
        feature_id = f"anomaly:{name}_feature"
        write_json(BP / "features" / f"{name}_feature.json", {
            "format_version": "1.13.0",
            "minecraft:structure_template_feature": {
                "description": {"identifier": feature_id},
                "structure_name": f"anomaly:{name}",
                "adjustment_radius": 4,
                "facing_direction": "random",
                "ground_level": config["ground_level"],
                "constraints": config["constraints"],
            },
        })
        write_json(BP / "feature_rules" / f"{name}_rule.json", {
            "format_version": "1.13.0",
            "minecraft:feature_rules": {
                "description": {
                    "identifier": f"anomaly:{name}_rule",
                    "places_feature": feature_id,
                },
                "conditions": {
                    "placement_pass": config["pass"],
                    "minecraft:biome_filter": [
                        {"test": "has_biome_tag", "operator": "==", "value": "overworld"}
                    ],
                },
                "distribution": {
                    "iterations": 1,
                    "scatter_chance": config["chance"],
                    "x": {"distribution": "uniform", "extent": [0, 15]},
                    "y": config["height"],
                    "z": {"distribution": "uniform", "extent": [0, 15]},
                },
            },
        })

    write_json(RP / "sounds" / "sound_definitions.json", {
        "format_version": "1.14.0",
        "sound_definitions": {
            "anomaly.drone": {
                "category": "ambient",
                "sounds": [{"name": "sounds/anomaly/cave_drone", "volume": 0.65}],
            },
            "anomaly.static": {
                "category": "hostile",
                "sounds": [{"name": "sounds/anomaly/static_burst", "volume": 0.75}],
            },
            "anomaly.shriek": {
                "category": "hostile",
                "sounds": [{"name": "sounds/anomaly/jumpscare_shriek", "volume": 1.0}],
            },
            "anomaly.whisper": {
                "category": "ambient",
                "sounds": [{"name": "sounds/anomaly/whisper", "volume": 0.6}],
            },
        },
    })
    write_wav(RP / "sounds" / "anomaly" / "cave_drone.wav", "drone", 101, 5.0)
    write_wav(RP / "sounds" / "anomaly" / "static_burst.wav", "static", 202, 0.7)
    write_wav(RP / "sounds" / "anomaly" / "jumpscare_shriek.wav", "shriek", 303, 1.8)
    write_wav(RP / "sounds" / "anomaly" / "whisper.wav", "whisper", 404, 3.2)


def package_addon():
    ARCHIVE.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(ARCHIVE, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as pack:
        for folder in (BP, RP):
            for path in sorted(folder.rglob("*")):
                if path.is_file():
                    pack.write(path, path.relative_to(ROOT).as_posix())
    DOCS.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ARCHIVE, DOCS / ARCHIVE.name)


def main():
    write_packs()
    package_addon()
    print(f"Built {BP.name}/ and {RP.name}/")
    print(f"Packaged {ARCHIVE.name} ({ARCHIVE.stat().st_size:,} bytes)")
    print(f"Copied website download to {DOCS / ARCHIVE.name}")


if __name__ == "__main__":
    main()
