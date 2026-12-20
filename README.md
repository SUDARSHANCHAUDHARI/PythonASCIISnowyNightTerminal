# PythonASCIISnowyNightTerminal

**Web version:** https://snowynight-three.sudarshantechlabs.com

![License: MIT](https://img.shields.io/badge/license-MIT-green) ![Python 3](https://img.shields.io/badge/python-3-blue) ![Terminal](https://img.shields.io/badge/platform-terminal-lightgrey)

> A quiet city street on a snowy night, drawn in coloured ASCII letters right in your terminal. Snow falls past lit windows and warm street lamps, a black cat waits under a lamp, and now and then the night bus pulls in at the stop.

PythonASCIISnowyNightTerminal is the terminal version of the ASCII snowy night. Apartment blocks stand behind a far street, their windows switching on and off. In front there is a glass bus shelter, three street lamps that flicker now and then, a bare tree with snow on its branches, a railing and a footpath through deep drifts. Click the cat and it walks off, leaving paw prints, then comes back; click a lamp to switch it off or on. It is a single Python file with no dependencies, for anyone who wants a snowy evening in a terminal window.

## Screenshots

![PythonASCIISnowyNightTerminal screenshot 1](screenshots/screenshot-1.jpg)
![PythonASCIISnowyNightTerminal screenshot 2](screenshots/screenshot-2.jpg)
![PythonASCIISnowyNightTerminal screenshot 3](screenshots/screenshot-3.jpg)
![PythonASCIISnowyNightTerminal screenshot 4](screenshots/screenshot-4.jpg)
![PythonASCIISnowyNightTerminal screenshot 5](screenshots/screenshot-5.jpg)

## Overview

`snowy_night.py` runs the same seeded simulation as the three.js twin, [ThreeJSASCIISnowyNight](https://github.com/SUDARSHANCHAUDHARI/ThreeJSASCIISnowyNight), ported line for line, so the windows, the lamps, the cat, the bus and every snowflake come out the same in both. It paints the street with the same maths as the page's shader, one character per terminal cell, in 24-bit colour. The street does not scroll, so everything that never moves is worked out once per terminal size; each frame only adds the lamp light, the bus, the haze and the moving things.

## Features

- **Snow** in three strengths: light, steady (the default) and a blizzard with gusting wind, slanted streaks, twice the flakes and a thick haze. Flakes fall at different depths, and the ones near a lamp catch its warm light.
- **Windows** that switch on and off over time, in warm and cool light; a few flicker like a television or a failing bulb.
- **Street lamps**: three lamps with halos and warm pools on the snow that flicker on their own now and then. Click a lamp to switch it off or on.
- **The cat**: a black cat sits under the nearest lamp, flicking its tail. Click it and it walks off toward the street, leaving paw prints that fade, then comes back and sits down again.
- **The night bus** comes every 45 to 60 seconds, waits about 6 seconds at the shelter and drives off. Press `B` to call it now.
- A glass bus shelter with a snowy roof, bench and warm light; a bare tree with snow on its branches; a snowy railing; and a footpath with old footprints through the drifts.
- A status line such as `snowy night · steady snow · lamps 3/3 on · windows 28/69 lit · cat sitting · next bus in 17 s`.
- Follows the terminal size and starts the night again on resize, down to a 40 × 16 minimum.
- A snapshot mode (`--at`) that prints one plain-text frame and exits, with the size settable through `COLUMNS` and `LINES`.

## Usage

```sh
git clone https://github.com/SUDARSHANCHAUDHARI/PythonASCIISnowyNightTerminal.git
cd PythonASCIISnowyNightTerminal
python3 snowy_night.py
```

The street fills the terminal and follows it when you resize the window. Shrink the terminal font (`Cmd -`) for a more detailed street. Quit with `Q`, `Esc` or `Ctrl-C`; the terminal is restored on the way out.

## Keys

- Mouse click: send the cat for a walk, or switch a lamp off or on
- `W` light / steady / blizzard
- `B` call the bus
- `Space` pause and resume
- `R` restart the night
- `Q` or `Esc` quit

## Options

- `--snow {light,steady,blizzard}`: the starting snow (default `steady`).
- `--at T` prints one plain-text frame (no colour codes) at `T` seconds and exits. Handy for a quick look or a test:

  ```sh
  python3 snowy_night.py --at 20
  python3 snowy_night.py --snow blizzard --at 20
  ```

- The frame size follows the terminal. Set `COLUMNS` and `LINES` to pick a size, for example `COLUMNS=100 LINES=34 python3 snowy_night.py --at 20`. The smallest size is 40 × 16.

## Requirements

- Python 3, standard library only. Nothing to install.
- A terminal with truecolor (24-bit) support, such as iTerm2, Kitty, WezTerm or Windows Terminal.
- The keys and the mouse need a POSIX terminal (macOS or Linux). Elsewhere the night plays without controls.

## How It Works

- **Simulation.** `make_sim`, `step_sim` and `poke` are a line-for-line port of the three.js page's simulation: the same mulberry32 generator, integer hash and value noise, the same constants, the same order of steps and random draws, and the same drawing code. The view is 60 units tall and every part of the street stands at a fraction of its width; a terminal cell is treated as twice as tall as it is wide.
- **Static cells.** For each terminal size, `Canvas` works out once what the page's shader paints in every cell: the sky, buildings, tree line, far street, drifts, footpath and footprints, the shelter's warm pool, how much haze the cell takes, and how strongly each lamp lights it. The shelter, lamp posts, railing and tree are stamped into their cells once too.
- **Each frame.** `render()` adds each lamp's pool at its current brightness, the bus's headlights, and the haze; then draws the windows and the bus, the shelter and posts, the paw prints, lanterns and cat, the railing and tree, the snowflakes (blended by how much of the cell they cover) and the soft glow of the lamps, the shelter and the bus. Each cell's letter is picked by its brightest channel from ` .,:-~=+*vxo%#&W@`. At 160 × 48 a frame takes under 10 ms.
- **Timings.** Windows switch after 8 to 60 seconds; a lamp flickers on its own every 10 to 26 seconds; the cat stays away 10 to 18 seconds and its prints fade over 40; the bus comes after 18 to 28 seconds, then every 45 to 60.

## Tech Stack

- **Language**: Python 3, standard library only — no `pip install`, no `requirements.txt`
- **Rendering**: 24-bit ANSI escape codes, one character per terminal cell, chosen by brightness from ` .,:-~=+*vxo%#&W@`
- **Input**: `termios` and `tty` for cbreak-mode keys and SGR mouse reports, both optional — without them (Windows) the night plays without controls
- **Maths**: hash, value noise, street shading and drawing ported from the three.js twin's simulation and shader
- **Build**: none

## License

MIT © 2026 Sudarshan Kishor Chaudhari (SudarshanTechLabs) — see [LICENSE](LICENSE).

---

## About

I'm Sudarshan Kishor Chaudhari, a Senior Quality Engineer, Test Automation specialist, and AI systems builder based in Bangkok, Thailand.

I have 13+ years of experience in software quality engineering, working across SaaS, fintech, gaming, web, mobile, cloud, and digital signage platforms. My background combines hands-on test automation with QA leadership, test strategy, CI/CD, release quality, production investigation, and cross-platform validation.

Alongside my professional QA career, I run [SudarshanTechLabs](https://sudarshantechlabs.com/), my independent engineering and product lab where I design, build, test, and ship software across Android, web, AI, cybersecurity, developer tooling, and cross-platform applications.

### What I work on

- ⚙️ **Quality Engineering & Test Automation** — Playwright, Selenium, Cypress, Appium, API testing, automation frameworks, end-to-end testing, CI/CD, release gates, GitHub Actions, risk-based testing, and production validation
- 🤖 **AI Systems & Automation** — AI agents, multi-agent orchestration, MCP servers, AI-assisted QA, prompt tooling, developer workflows, automation systems, and Claude Code plugins
- 📱 **Mobile & Cross-Platform Applications** — Android applications built with Kotlin and Jetpack Compose, Google Play releases, automated build and publishing pipelines, and cross-platform development spanning iOS, web, Windows, and macOS
- 🌐 **Web Applications & Platforms** — Full-stack applications using Next.js, TypeScript, Firebase, Cloudflare, REST APIs, and modern web infrastructure
- 🛠️ **Developer Tooling & CLI Engineering** — Rust, Python, TypeScript, CLI utilities, multi-repository tooling, build automation, release tooling, and engineering productivity systems
- 🛡️ **Cybersecurity & Observability** — Threat detection, log analysis, security auditing, vulnerability assessment, monitoring, and security-focused developer tools
- 📺 **Digital Signage & Device Platforms** — Content validation, playback testing, device compatibility, production investigation, monitoring, and QA across diverse hardware and operating-system environments

My work sits at the intersection of quality engineering, automation, AI, and software development. I approach products with a QA mindset from the beginning: understanding failure modes, designing for testability, automating repetitive work, and building release confidence into the engineering process.

Through SudarshanTechLabs, I also build products and tools from idea to production, covering architecture, development, testing, CI/CD, release automation, monitoring, and ongoing maintenance.

🌐 [sudarshantechlabs.com](https://sudarshantechlabs.com/) · 💼 [LinkedIn](https://linkedin.com/in/sudarshan-chaudhari) · 🐙 [GitHub](https://github.com/SUDARSHANCHAUDHARI) · ✉️ [sunny.sudarshan@gmail.com](mailto:sunny.sudarshan@gmail.com)
