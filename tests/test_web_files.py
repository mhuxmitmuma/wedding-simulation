"""The browser loads the engine file by file (web/engine.js SIM_FILES). Catch a new engine
module that the list forgets, and check the bridge round-trips plain JSON."""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TERMINAL_ONLY = {"cli.py", "playtest.py"}


def test_engine_js_lists_every_sim_file():
    listed = set(re.search(r"SIM_FILES = \[(.*?)\]", (ROOT / "web/engine.js").read_text()).group(1)
                 .replace('"', "").replace(" ", "").split(","))
    on_disk = {p.name for p in (ROOT / "sim").glob("*.py")} - TERMINAL_ONLY
    assert listed == on_disk


def test_bridge_round_trip():
    sys.path.insert(0, str(ROOT / "web"))
    import bridge
    first = json.loads(bridge.start(5))
    assert first["ok"] and first["view"]["week"] == 1
    bad = json.loads(bridge.send(json.dumps({"type": "nope"})))
    assert not bad["ok"] and bad["error"]
    played = json.loads(bridge.send(json.dumps({"type": "end_week"})))
    assert played["ok"] and played["view"]["week"] == 2
