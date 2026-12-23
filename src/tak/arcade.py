# @author Daniel McCoy Stephenson
"""High scores and achievements for a tak game played on arcade.

Stephenson-Software RFC 0014 section 2. A game reports to the boards and
achievements it declared (in the gateway's ``config/play/boards.yaml``):

    from tak import arcade

    arcade.submitScore("most-money", 12450)   # returns None; never raises
    arcade.unlock("first-catch")              # idempotent; never raises
    arcade.reached("level-2")                 # a milestone; never raises

All three calls are fire-and-forget. They never raise into the game and never wait
for the network:

- Under Pyodide, game-worker.js installs a ``takArcade`` global that posts the
  request to the page (postMessage is synchronous from the Worker's side, so
  this works while Python is mid-call, the same way ``syncSaves`` does). The
  page side, ``/tak/arcade.js`` (loaded by boot.js on the first request), sends
  it to arcade-social at https://api.play.danielstephenson.dev from the main
  thread, with the player's sign-in cookie. It does nothing when the page is
  not a ``https://<slug>.play.danielstephenson.dev`` game page, when the player
  is not signed in, or when the service is unreachable (one retry, then the
  request is dropped: a lost score is acceptable, a stalled game is not).
- Anywhere else (the console and HTTP front-ends, tests) all three are no-ops,
  so a game calls them unconditionally.

A milestone goes to the page only, never to the service: arcade adds one to the
game's total for the day if the gateway's ``config/arcade/milestones.json``
lists it, signed in or not, and nothing says who reached it. ``unlock`` does
the same with the achievement's id, so don't call both for one thing.

The client does not filter scores: it sends every submission and the service
keeps each player's best. Scores are reported by the player's own browser and
can be forged; the service labels every board "not verified".
"""

import json
import math
import re

from tak.saves.browser import getJsModule

# Board and achievement ids, as arcade-social declares them. These two read the
# same as arcade.js's. Apply them with fullmatch: Python's $ also matches before
# a final newline, which JavaScript's does not.
ID_PATTERN = re.compile(r"^[a-z][a-z0-9-]{1,30}$")
# An optional opaque tag for a run, stored only in the service's log.
RUN_PATTERN = re.compile(r"^[A-Za-z0-9._:-]{1,64}$")


def _isId(value):
    return isinstance(value, str) and ID_PATTERN.fullmatch(value) is not None


def _isFiniteNumber(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:  # an int too large for a float
        return False


def _post(request):
    """Hand one request to the page; True if it was handed over."""
    js = getJsModule()
    if js is None:
        return False
    takArcade = getattr(js, "takArcade", None)
    if takArcade is None:
        return False
    try:
        # A JSON string, so nothing depends on how Pyodide converts a dict.
        takArcade(json.dumps(request))
        return True
    except Exception:
        return False


def submitScore(board, value, run=None):
    """Report ``value`` on ``board`` for the signed-in player, if any.

    ``board`` is a declared board id; ``value`` a finite int or float (the
    service checks it against the board's limits). ``run`` is an optional tag
    for the run, 1-64 of ``A-Za-z0-9._:-``. Anything malformed is ignored.
    Returns None and never raises.
    """
    try:
        if not _isId(board) or not _isFiniteNumber(value):
            return None
        request = {"kind": "score", "board": board, "value": value}
        if run is not None:
            if not isinstance(run, str) or RUN_PATTERN.fullmatch(run) is None:
                return None
            request["run"] = run
        _post(request)
    except Exception:
        pass
    return None


def unlock(achievementId, earlier=False):
    """Unlock a declared achievement for the signed-in player, if any.

    Idempotent: unlocking one the player already holds changes nothing. Pass
    ``earlier=True`` for what a save had already earned when it was loaded: the
    player is credited as usual, but it is not counted as a milestone reached
    today. Returns None and never raises.
    """
    try:
        if _isId(achievementId):
            message = {"kind": "unlock", "achievement": achievementId}
            if earlier:
                message["earlier"] = True
            _post(message)
    except Exception:
        pass
    return None


def reached(milestone):
    """Tell arcade the player got to ``milestone``, a declared milestone id.

    For a game without an achievement at that point. Repeats are fine: arcade
    counts each milestone once per visit. Returns None and never raises.
    """
    try:
        if _isId(milestone):
            _post({"kind": "reached", "milestone": milestone})
    except Exception:
        pass
    return None
