import { system, world } from "@minecraft/server";

const STALKER_ID = "hollow:hollow_stalker";
const TICK_INTERVAL = 10;
const STARE_TICKS_TO_CHASE = 60;
const MAX_STALK_DISTANCE = 40;
const states = new Map();
const jumpscareCooldowns = new Map();
const reportedSoundErrors = new Set();

function distanceSquared(a, b) {
  const dx = a.x - b.x;
  const dy = a.y - b.y;
  const dz = a.z - b.z;
  return dx * dx + dy * dy + dz * dz;
}

function unitTo(from, to) {
  const dx = to.x - from.x;
  const dy = to.y - from.y;
  const dz = to.z - from.z;
  const length = Math.sqrt(dx * dx + dy * dy + dz * dz) || 1;
  return { x: dx / length, y: dy / length, z: dz / length };
}

function isLookingAt(player, target, maxDistance) {
  const direction = player.getViewDirection();
  const targetPoint = {
    x: target.location.x,
    y: target.location.y + 2,
    z: target.location.z
  };
  const targetDirection = unitTo(player.getHeadLocation(), targetPoint);
  const dot = direction.x * targetDirection.x
    + direction.y * targetDirection.y
    + direction.z * targetDirection.z;
  return dot > 0.94 && distanceSquared(player.location, target.location) <= maxDistance ** 2;
}

function transition(entity, state, nextState) {
  if (state.mode === nextState) return;

  const events = {
    stalking: "hollow:stalk",
    frozen: "hollow:freeze",
    chasing: "hollow:chase"
  };
  entity.triggerEvent(events[nextState]);
  state.mode = nextState;
}

function playSound(dimension, soundId, location, volume = 0.7, pitch = 1) {
  try {
    dimension.playSound(soundId, location, { volume, pitch });
  } catch (error) {
    if (!reportedSoundErrors.has(soundId)) {
      reportedSoundErrors.add(soundId);
      console.warn(`[Hollow Stalker] Could not play ${soundId}: ${error}`);
    }
  }
}

function nearbyBlockLocations(center, radius, verticalRadius) {
  const origin = {
    x: Math.floor(center.x),
    y: Math.floor(center.y),
    z: Math.floor(center.z)
  };
  const locations = [];
  for (let x = -radius; x <= radius; x += 1) {
    for (let y = -verticalRadius; y <= verticalRadius; y += 1) {
      for (let z = -radius; z <= radius; z += 1) {
        locations.push({ x: origin.x + x, y: origin.y + y, z: origin.z + z });
      }
    }
  }
  return locations;
}

function toggleNearbyDoor(dimension, location) {
  const block = dimension.getBlock(location);
  if (!block || !block.typeId.endsWith("_door")) return;
  if (block.permutation.getState("upper_block_bit") === true) return;

  const open = block.permutation.getState("open_bit");
  if (typeof open !== "boolean") return;

  const nextPermutation = block.permutation.withState("open_bit", !open);
  block.setPermutation(nextPermutation);
  const upper = dimension.getBlock({ x: location.x, y: location.y + 1, z: location.z });
  if (upper && upper.typeId === block.typeId) {
    upper.setPermutation(upper.permutation.withState("open_bit", !open));
  }
}

function stirNearbyDoors(player) {
  try {
    const doors = [];
    for (const location of nearbyBlockLocations(player.location, 3, 2)) {
      const block = player.dimension.getBlock(location);
      if (!block || !block.typeId.endsWith("_door")) continue;
      if (block.permutation.getState("upper_block_bit") === true) continue;
      if (typeof block.permutation.getState("open_bit") === "boolean") doors.push(location);
    }
    if (doors.length > 0) {
      toggleNearbyDoor(player.dimension, doors[Math.floor(Math.random() * doors.length)]);
    }
  } catch (error) {
    console.warn(`[Hollow Stalker] Could not manipulate a nearby door: ${error}`);
  }
}

function breakNearbyBlocks(entity) {
  for (const location of nearbyBlockLocations(entity.location, 2, 1)) {
    const block = entity.dimension.getBlock(location);
    if (!block) continue;

    const id = block.typeId;
    if (id.endsWith("_door") && !id.includes("iron")) {
      const upperBlock = block.permutation.getState("upper_block_bit") === true;
      const lowerLocation = upperBlock
        ? { x: location.x, y: location.y - 1, z: location.z }
        : location;
      const lower = entity.dimension.getBlock(lowerLocation);
      try {
        block.setType("minecraft:air");
        if (upperBlock && lower && lower.typeId === id) lower.setType("minecraft:air");
        if (!upperBlock) {
          const upper = entity.dimension.getBlock({ x: location.x, y: location.y + 1, z: location.z });
          if (upper && upper.typeId === id) upper.setType("minecraft:air");
        }
      } catch (error) {
        console.warn(`[Hollow Stalker] Could not break door ${id}: ${error}`);
      }
      continue;
    }

    if (id.endsWith("torch")) {
      try {
        block.setType("minecraft:air");
      } catch (error) {
        console.warn(`[Hollow Stalker] Could not break torch ${id}: ${error}`);
      }
    }
  }
}

function playFakeFootsteps(player) {
  const forward = player.getViewDirection();
  const behind = {
    x: player.location.x - forward.x * 1.6,
    y: player.location.y,
    z: player.location.z - forward.z * 1.6
  };
  playSound(player.dimension, "hollow.twitch_step", behind, 0.65, 0.8 + Math.random() * 0.4);
}

function triggerHallucination(player) {
  const roll = Math.random();
  if (roll < 0.4) {
    player.addEffect("darkness", 35, { amplifier: 0, showParticles: false });
  } else {
    player.addEffect("blindness", 25, { amplifier: 0, showParticles: false });
  }
  if (Math.random() < 0.35) stirNearbyDoors(player);
  if (Math.random() < 0.2) {
    world.sendMessage(`§8<unknown> ${["behind you", "I can see you", "don't look back"][Math.floor(Math.random() * 3)]}`);
  }
  if (Math.random() < 0.35) playFakeFootsteps(player);
}

function triggerJumpscare(player, entity) {
  const lastTrigger = jumpscareCooldowns.get(player.id) ?? -Infinity;
  if (system.currentTick - lastTrigger < 200) return;
  jumpscareCooldowns.set(player.id, system.currentTick);

  try {
    player.runCommand("camerashake add @s 0.8 1.2 rotational");
  } catch (error) {
    console.warn(`[Hollow Stalker] Camera shake command failed: ${error}`);
  }

  playSound(player.dimension, "hollow.jumpscare", player.location, 1, 0.8);
  player.addEffect("darkness", 100, { amplifier: 0, showParticles: false });
  player.addEffect("blindness", 80, { amplifier: 0, showParticles: false });
  player.addEffect("slowness", 50, { amplifier: 3, showParticles: false });
  player.applyDamage(12);
  entity.remove();
}

function createState(entity) {
  return {
    entity,
    mode: "stalking",
    stareTicks: 0,
    lastBlockBreakTick: -TICK_INTERVAL,
    chaseSoundPlayed: false
  };
}

function updateStalker(state, player, distance) {
  const { entity } = state;
  if (distance < 1.8) {
    triggerJumpscare(player, entity);
    return;
  }

  const looking = distance < 32 && isLookingAt(player, entity, 32);
  if (distance < 8) {
    transition(entity, state, "chasing");
  } else if (looking && state.mode !== "chasing") {
    state.stareTicks += TICK_INTERVAL;
    if (state.stareTicks >= STARE_TICKS_TO_CHASE) {
      transition(entity, state, "chasing");
    } else {
      transition(entity, state, "frozen");
    }
  } else if (state.mode !== "chasing") {
    state.stareTicks = 0;
    transition(entity, state, "stalking");
  }

  if (state.mode === "chasing") {
    if (system.currentTick - state.lastBlockBreakTick >= 20) {
      breakNearbyBlocks(entity);
      state.lastBlockBreakTick = system.currentTick;
    }
    if (!state.chaseSoundPlayed) {
      playSound(player.dimension, "hollow.chase", player.location, 0.8, 1);
      state.chaseSoundPlayed = true;
    }
  }
}

system.runInterval(() => {
  const targets = new Map();
  const activeIds = new Set();

  for (const player of world.getPlayers()) {
    const monsters = player.dimension.getEntities({
      type: STALKER_ID,
      location: player.location,
      maxDistance: MAX_STALK_DISTANCE + 8
    });

    for (const entity of monsters) {
      const id = entity.id;
      activeIds.add(id);
      const distance = Math.sqrt(distanceSquared(player.location, entity.location));
      const previous = targets.get(id);
      if (!previous || distance < previous.distance) {
        targets.set(id, { entity, player, distance });
      }
    }
  }

  for (const [id, target] of targets) {
    const state = states.get(id) ?? createState(target.entity);
    states.set(id, state);
    updateStalker(state, target.player, target.distance);
  }

  for (const id of states.keys()) {
    if (!activeIds.has(id) && Math.random() < 0.05) states.delete(id);
  }

  for (const player of world.getPlayers()) {
    const nearby = player.dimension.getEntities({
      type: STALKER_ID,
      location: player.location,
      maxDistance: MAX_STALK_DISTANCE
    });
    if (nearby.length === 0) continue;

    if (Math.random() < 0.025) {
      const soundId = Math.random() < 0.75 ? "hollow.ambient" : "hollow.laugh";
      playSound(player.dimension, soundId, player.location, 0.65, 0.85 + Math.random() * 0.3);
    }
    if (Math.random() < 0.035) triggerHallucination(player);
  }
}, TICK_INTERVAL);
