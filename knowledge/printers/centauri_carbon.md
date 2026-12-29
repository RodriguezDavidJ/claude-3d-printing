# Elegoo Centauri Carbon (CC1)

Quirks, remote control, maintenance and where to look things up. The Centauri Carbon 2 is a different machine with different error codes.

## Printing
- [unverified] Filament Load does not run automatically when a print starts. Run it from Prepare → Extruder → Load on the screen; skipping it gives a print with no extrusion.
- [unverified] Loading order: unload the old filament, feed the new filament through the runout sensor and gearbox by hand, then run Load to heat and purge.
- [unverified] Z offset drifts a little (reported 0.03–0.05 mm), and most owners tune it by hand. Elegoo's fix: print a 230×230×0.2 mm test slab, then adjust "Z-axis Deviation". ([Elegoo](https://wiki.elegoo.com/Centauri-carbon/tutorial-for-fine-tuning-after-automatic-re-leveling))
- [unverified] Elegoo's listed layer-shift causes: a loose 3010 fan (M3×6 screws), a sticking cutter or wiper arm, a deformed hotend, or over-tightened bottom-cover screws. ([Elegoo](https://wiki.elegoo.com/Centauri-carbon/centauri-carbon-layer-shifting))
- [unverified] Freezes or stopped prints: update the firmware, then restart and re-level. ([Elegoo](https://wiki.elegoo.com/Centauri-carbon/centauri-carbon-freezes-and-stops-during-printing))
- [unverified] The heat-break fan starts as soon as the nozzle heats. Error 702 is a heat-break fan fault. ([Elegoo](https://wiki.elegoo.com/Centauri-carbon/cooling-fan-noise))

## Remote control (tools/printers/centauri_carbon.py)
What the adapter can and can't do. Seen on one printer with firmware V1.1.29; newer firmware may differ.
- [unverified] Whether filament is loaded can't be read remotely. Ask the user.
- [unverified] A stop sent during prep (heating and bed levelling, the first ~10 minutes) is acknowledged but only takes effect after levelling. Use the printer's screen for an urgent stop.
- [unverified] The camera looks at the bed from the front, low down, and right after a power-on the bed sits below its view. If a snapshot doesn't show the bed, ask the user to look.
- [unverified] The camera has few connection slots and leaks them, so take snapshots occasionally, not in a loop. The printer accepts at most 5 WebSocket connections.
- [unverified] The light and temperatures can't be changed remotely during a print. The printer's clock may be wrong, so `history` gives order and duration, not dates.

## Maintenance
- [unverified] Every 3 months: clean and grease the X/Y/Z plain shafts and the Z lead screws, wiping off excess grease at the shaft ends. ([Elegoo](https://wiki.elegoo.com/Centauri-carbon/routine-maintenance))
- [unverified] Belts are spring-tensioned: loosen the two rear screws, move the head back and forth, retighten. ([Elegoo](https://wiki.elegoo.com/Centauri-carbon/how-to-adjust-the-belt-tensioner))
- [unverified] Firmware 1.4.x adds multi-colour support, purge G-code and a new UI, with freeze and Wi-Fi fixes. There's no documented rollback. After an update, try every `printer.py` command before relying on it: they were only tested on 1.1.29. ([OpenCentauri firmware archive](https://docs.opencentauri.cc/software/updates/))

## Where to look
- [practice] Official: [CC1 wiki hub](https://wiki.elegoo.com/en/Centauri-carbon) (manual, error codes, part swaps, maintenance) and [filament guides](https://wiki.elegoo.com/filaments-resins/filaments).
- [practice] Community: [OpenCentauri docs](https://docs.opencentauri.cc/) (hardware, firmware changelogs, mods), [known issues](https://printer-hub.com/posts/elegoo-centauri-carbon-known-issues) (third-party, mostly anecdotal) and [r/ElegooCentauriCarbon](https://www.reddit.com/r/ElegooCentauriCarbon/).
- [practice] ElegooSlicer is OrcaSlicer-based, so the [OrcaSlicer calibration guide](https://www.orcaslicer.com/wiki/guides/calibration_guide) applies. Per filament: temperature → max volumetric speed → pressure advance → flow → retraction.
