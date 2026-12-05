# PythonASCIISnowyNightTerminal Repository Instructions

## Scope

PythonASCIISnowyNightTerminal is a single Python 3 script, `snowy_night.py`, that draws a snowy city street at night in the terminal with 24-bit ANSI colour. It uses the standard library only and has no build step. Do not add third-party packages, a framework, a backend or analytics unless the project owner explicitly asks.

## Behavior contracts

- Standard library only. `termios` and `tty` are optional: without them (non-POSIX) the night plays without keyboard or mouse controls.
- The simulation (from `TAU` down to `emit_dynamic`) is a line-for-line port of the `SIM-START` ... `SIM-END` block in the three.js page (`ThreeJSASCIISnowyNight/index.html`): same constants, same mulberry32 `Rng`, same `hash2` and `vnoise`, same step order, the same order of random draws and the same emitters, so the same seed gives the same windows, lamps, cat, bus, tree and snowflakes in both. Keep the two in step.
- The view is `WORLD_H` = 60 units tall with y up from the bottom edge, and as wide as the terminal's shape allows; a terminal cell counts as twice as tall as it is wide. Everything in `layout(W)` stands at a fraction of the width, so a resize starts the night again.
- Snow: `light`, `steady` (default) or `blizzard` (`SNOW` = flakes, wind, haze). Wind and haze ease toward the new mode; a blizzard adds gusts and streaks.
- Windows switch after 8-60 s each. A lit lamp flickers on its own every 10-26 s. A left click is `poke`: the sitting cat (within `CAT_HIT` = 4.5 units of its middle; it is drawn `CAT_SIZE` = 2.8 times its base size) walks off along `route` leaving paw prints, stays away 10-18 s and comes back; otherwise a click on a lamp switches it off or on. Prints fade over `PRINT_LIFE` = 40 s.
- The night bus comes after 18-28 s, then every 45-60 s: 7 s in, 6 s at the stop, 6 s out. `B` calls it now unless it is already there.
- Rendering ports the page's street shader (`street`). Everything that never moves is computed once per terminal size in `Canvas`: each cell's colour (with the shelter's warm pool), its haze weight, each lamp's pool term where it is above 0.004, and the shelter, lamp posts, railing and tree stamped into cells. Each frame adds the lamp pools at their current level, the bus headlights (ground cells only), the haze, then layers 0 (windows, bus), 1 (static stamp), 2 (prints, lanterns, cat), 3 (static stamp), 4 (snowflakes, blended by the share of the cell they cover) and 5 (additive glow).
- The glyph comes from the brightest channel over the 17-glyph ramp ` .,:-~=+*vxo%#&W@`, the same rule as the ASCII koi pond.
- `--at T` runs the night from 0 to T seconds in 1/30 s steps and prints one plain-text frame (no escape codes) plus the status line, sized to the terminal (`COLUMNS` and `LINES` win), and exits 0. `--snow` sets the start.
- The live view needs at least 40 × 16; below that it shows "Make the terminal at least 40x16." instead of drawing.
- On every exit (`Q`, `Esc`, Ctrl+C or an error) the terminal is restored: input mode, mouse reporting off, cursor shown, alternate screen left.
- Change the look only when the project owner asks, one part at a time.

## Verification

Byte-compile the script and print snapshots before committing:

```sh
python3 -m py_compile snowy_night.py
COLUMNS=100 LINES=34 python3 snowy_night.py --at 20                    # exit 0: 33 rows of 100 characters, then "snowy night · steady snow · lamps 3/3 on · windows N/59 lit · cat sitting · next bus in 1 s ..."
COLUMNS=100 LINES=34 python3 snowy_night.py --snow blizzard --at 20    # exit 0: the blizzard, "snowy night · blizzard snow · ..."
COLUMNS=30 LINES=10 python3 snowy_night.py --at 1                      # exit 0: "Make the terminal at least 40x16."
```

`py_compile` writes `__pycache__/`, which Git ignores. If the simulation changes, make the same change in the three.js page and compare the two: build `make_sim(aspect, seed, snow)` here and `makeSim(aspect, seed, snow)` there for each snow mode and a few aspects and seeds, step both at 1/30 s with a click on the cat, clicks on a lamp, a called bus and a snow change on the way, and compare the cat, bus, lamps, windows, flakes, prints, wind, haze, the emitted points (static and moving) and the status text: the numbers must agree to about 1e-12 and the strings exactly.

A frame must render well under 100 ms at 160 × 48. The live view, colours, keys and mouse only show in a real terminal, so ask the owner to run `python3 snowy_night.py` and confirm. Do not use screenshots or recordings unless the project owner explicitly authorizes that exact action in the current request.

## Repository safety

- Use `SUDARSHANCHAUDHARI <sunny.sudarshan@gmail.com>` for Git operations.
- Stage files explicitly; do not use `git add .`.
- Never commit `.env*`, credentials, private keys, host-local state, or generated caches.
- This repository is **public**: the project owner approved public visibility on 2026-12-05. Everything committed here is world-readable, so never add anything that should not be.
- Do not add GitHub Actions workflows.
