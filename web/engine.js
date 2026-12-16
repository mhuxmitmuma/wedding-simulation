// Loads the Python game engine (sim/) into the browser with Pyodide and hands back two
// calls: start(seed) and send(command). Both return what sim.game.apply returns:
// { ok, error, events, view }. The page never does game math itself.

export const PYODIDE_VERSION = "314.0.8";
export const PYODIDE_URL = `https://cdn.jsdelivr.net/pyodide/v${PYODIDE_VERSION}/full/`;

// The engine's own files. The terminal-only ones (cli.py, playtest.py) stay out.
// tests/test_web_files.py fails if a new sim file is missing here.
export const SIM_FILES = ["__init__.py", "models.py", "scenarios.py", "engine.py", "game.py"];

async function fetchText(url) {
  const res = await fetch(url, { cache: "no-cache" });
  if (!res.ok) throw new Error(`Couldn't load ${url} (${res.status}).`);
  return res.text();
}

export async function loadEngine({
  simURL = "../sim/",
  bridgeURL = "bridge.py",
  onStatus = () => {},
  loadPyodide = null,   // tests pass their own; the page loads it from the CDN
  readText = fetchText,
} = {}) {
  onStatus("Loading Python (a few seconds the first time)…");
  if (!loadPyodide) ({ loadPyodide } = await import(`${PYODIDE_URL}pyodide.mjs`));
  const py = await loadPyodide();

  onStatus("Loading the game rules…");
  const files = await Promise.all(SIM_FILES.map(f => readText(simURL + f)));
  const bridgeCode = await readText(bridgeURL);
  py.FS.mkdirTree("/game/sim");
  SIM_FILES.forEach((f, i) => py.FS.writeFile(`/game/sim/${f}`, files[i]));
  py.FS.writeFile("/game/bridge.py", bridgeCode);
  py.runPython("import sys; sys.path.insert(0, '/game')");
  const bridge = py.pyimport("bridge");

  return {
    start: seed => JSON.parse(bridge.start(seed)),
    send: command => JSON.parse(bridge.send(JSON.stringify(command))),
  };
}
