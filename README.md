# The Anomaly & Ruins Collection

A procedural Minecraft Bedrock horror add-on with five custom entities, three
world-generation structures, synthesized audio, and a Script API encounter
engine. It targets Bedrock 1.21.50+ and declares the stable
`@minecraft/server` 1.16.0 module.

## Build

From the repository root, run:

```sh
python3 build_addon.py
```

The standard-library builder creates `BP/`, `RP/`, and
`The_Anomaly_Collection.mcaddon`. It also copies the archive into `docs/` so
the GitHub Pages site can provide the download. Running it again refreshes the
generated files and archive.

The builder creates little-endian `.mcstructure` files, entity PNGs, and
procedural mono WAV sound assets. To customize textures, replace files in
`RP/textures/entity/`. To replace a sound, retain its filename and replace the
corresponding WAV in `RP/sounds/anomaly/`; mappings are in
`RP/sounds/sound_definitions.json`.

## Import and use

Open `The_Anomaly_Collection.mcaddon` with Minecraft Bedrock. Enable both
**The Anomaly & Ruins Collection BP** and **The Anomaly & Ruins Collection RP**
in the world settings. Enable cheats to use the encounter command and camera
shake. The shrine and watchtower generate on the surface; the vault generates
underground around Y=-20. Natural encounters are supported by the Boiled
Watcher and Crypt Stalker spawn rules; the remaining entities are activated by
their weather or structure triggers.

Use `/scriptevent horror:trigger_event <fog|boiled|replica|crypt|threshold|all>`
to force an encounter. The Threshold Entity requires a nearby liminal vault.
For manual testing, place one with:

```text
/structure load anomaly:liminal_backroom_vault ~ -20 ~
```

The Script API implements view-ray detection for the Boiled Watcher, weather
encounters, marker-based structure proximity effects, audio, corrupted
actionbar/chat messages, and a Crypt Stalker jumpscare.

## GitHub Pages

The ready-to-publish showcase is in [`docs/`](./docs/). In repository **Settings
→ Pages**, select **Deploy from a branch**, choose `main` and `/docs`, then
save. The build script copies the downloadable archive into that folder. To
embed a trailer, set the `data-youtube-trailer` attribute on the `<html>`
element in `docs/index.html` to its 11-character YouTube video ID. The three
SVG stills in `docs/assets/` can be replaced with screenshots.

## Previous pack

The original Hollow Stalker add-on remains in `HollowStalker_BP/` and
`HollowStalker_RP/`. Its separate instructions and assets are unchanged.
