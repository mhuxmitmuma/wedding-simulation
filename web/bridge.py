"""Glue between the web page and sim.game, run inside the browser by Pyodide.

The page sends JSON strings and gets JSON strings back, so nothing but plain data crosses
between JavaScript and Python. All game rules stay in sim/; this file only holds the one
game in play.
"""
import json

from sim.game import new_game, apply, view

_state = None


def start(seed):
    """Start a new season and return its first view."""
    global _state
    _state = new_game(int(seed))
    return json.dumps(dict(ok=True, error=None, events=[], view=view(_state)))


def send(command_json):
    """Run one command (a JSON object) and return apply's result as JSON."""
    if _state is None:
        return json.dumps(dict(ok=False, error="No game started.", events=[], view=None))
    return json.dumps(apply(_state, json.loads(command_json)))
