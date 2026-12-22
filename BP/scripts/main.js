import { system, world, WeatherType } from "@minecraft/server";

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
