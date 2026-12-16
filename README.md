# Wedding Simulation

A wedding-planning business sim. The rules live in Python (`sim/`); every tuning number is
in `sim/scenarios.py`.

## Play in the browser

The web page runs the Python engine inside the browser with [Pyodide](https://pyodide.org),
so there is no game server.

**Locally** (from the repo root):

    python -m http.server 8000

then open <http://localhost:8000/web/>. The page has to come from a web address like this:
double-clicking `web/index.html` won't load the engine. Edits to `sim/` show up on reload.
The first load downloads Pyodide (a few megabytes) from the jsDelivr CDN, so it needs internet.

**Online**: every merge to main runs the tests and publishes the game to GitHub Pages
(`.github/workflows/pages.yml`). One-time setup: Settings > Pages > Source: GitHub Actions. The empty `.nojekyll` file keeps
GitHub's Jekyll step from hiding `sim/__init__.py` (Jekyll drops files starting with `_`).

## Play in the terminal

    python -m sim.cli

## Files

- `sim/game.py`: the one doorway, `apply(state, command)`, used by both the web page and the terminal.
- `web/index.html`, `web/app.js`, `web/style.css`: the game screen, with a "This week" tab and a Gantt tab. The Gantt data (worked weeks, forecast, critical path, slack) is built by `sim/game.py` `gantt_view` and `sim/engine.py` `forecast` / `critical_path`.
- `web/engine.js`, `web/bridge.py`: load the engine into the browser and pass commands as JSON.
- `web/mockup/`: the static design mockup the game screen was built from.
- `python -m sim.playtest`: bots play many seasons to check balance.
- `python -m pytest`: tests.
